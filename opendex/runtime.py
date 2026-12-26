"""One target-owning thread, independent from UI, voice processing and model latency."""
import base64
from collections import deque
from copy import deepcopy
import math
import threading
import time

from .control import Control, Conflict, DRAINING
from .tasks import STEPS, desk, touch


class Runtime(Control):
    def __init__(self, pace=1., *, shared=False):
        super().__init__(shared=shared)
        self.pace = pace
        self.engine = self.frame = ""
        self.version = self.percent = 0
        self.step = -1
        self._observed = 0.
        self._image_at = 0.
        # Bounded, panel-only contact data from the built-in automated touch scene.
        self._traces = deque(maxlen=4)
        self.thread = threading.Thread(target=self._work, name="opendex-target", daemon=True)
        self.thread.start()

    def snapshot(self, after=-1, *, view=None, picture=False):
        with self.cv:
            self._watch()
            now = time.monotonic()
            mine = view is not None and self.owner == view
            state = dict(session=self.session, task=self.task, epoch=self.epoch,
                         phase=self.phase, scene=self.scene, speed=self.speed,
                         step=self.step, steps=STEPS[self.scene].copy(),
                         percent=self.percent, detail=self.detail, engine=self.engine,
                         version=self.version, manual=mine, seq=self._manual_seq if mine else 0,
                         shared=self.shared, agent_granted=bool(self._agent_until),
                         mic="off" if not self._mic else "mine" if self._mic == view else "other",
                         evidence=deepcopy(list(self._evidence)))
            if picture:
                state["touch_ms"] = self._touch_ms
                retained = {event["id"] for event in self._evidence}
                state["traces"] = [t["id"] for t in self._traces if t["id"] in retained]
                if self._agent_until:
                    state["grant_id"] = self._grant_id
                    if math.isfinite(self._agent_until):
                        state["grant_seconds"] = max(0, math.ceil(self._agent_until - now))
                self._observed = now
                if after != self.version:
                    state["frame"] = self.frame
            return state

    def trace(self, event_id):
        """Observing a trace cannot renew input or microphone ownership."""
        with self.cv:
            if self.closing or not any(e["id"] == event_id for e in self._evidence):
                return None
            return deepcopy(next((t for t in self._traces if t["id"] == event_id), None))

    def close(self):
        with self.cv:
            self.closing = True
            self._transition("stopping", "正在退出")
        self.thread.join(timeout=16)

    def _capture(self, surface, epoch, force=False):
        now = time.monotonic()
        with self.cv:
            if not force and (now-self._observed > 1.5 or now-self._image_at < .16):
                return
        frame = base64.b64encode(surface.snapshot()).decode("ascii")
        with self.cv:
            if self.epoch == epoch:
                self.frame = frame
                self.version += 1
                self._image_at = time.monotonic()

    def _prepare(self, browser, epoch, phase, scene):
        from .browser import Surface
        with self.cv:
            if self.epoch != epoch:
                return None
            self.frame = ""
            self.version += 1
            self.step, self.percent = -1, 0
        surface = Surface(browser, scene)
        try:
            self._capture(surface, epoch, True)
            with self.cv:
                if self.epoch == epoch:
                    if phase == "loading":
                        self.phase, self.detail = "ready", "独立会话已就绪"
                    else:
                        self.phase, self.detail = "running", "开始执行"
            return surface
        except Exception:
            surface.close()
            raise

    def _drive(self, surface, epoch, scene, speed):
        steps = desk(surface) if scene == "desk" else touch(surface, speed)
        samples = []
        start = time.monotonic()
        due = start
        while True:
            with self.cv:
                while self.epoch == epoch and not self.closing and time.monotonic() < due:
                    self.cv.wait(max(0, due-time.monotonic()))
                if self.epoch != epoch or self.closing:
                    return
            # A single in-flight browser operation can finish after a revoke.
            # The target owner must drain it before reporting a new writer.
            if scene == "touch" and time.monotonic() - due > .25:
                raise RuntimeError("触控调度超时")
            try:
                tick = next(steps)
            except StopIteration as done:
                surface.release(scene)
                self._capture(surface, epoch, True)
                with self.cv:
                    if self.epoch == epoch:
                        if scene == "desk":
                            self._record("desk.saved", source="target.form", summary=done.value)
                        self._agent_until = 0.
                        self.phase, self.detail = "completed", done.value
                        self.step, self.percent = len(STEPS[scene]), 100
                return
            with self.cv:
                if self.epoch != epoch:
                    return
                self.step, self.percent = tick.step, int(tick.progress)
                self.detail = tick.detail
                if tick.sample is not None:
                    samples.append(tick.sample)
                    self._touch_ms = tick.sample["ms"]
                if tick.proof:
                    event_id = self._record("touch.continuity", **tick.proof)
                    # Further validated samples of this generation may extend the
                    # trace to all-up. A stop before then leaves a shorter record.
                    self._traces.append(dict(id=event_id, task=self.task, epoch=epoch,
                                             speed=speed, release_ms=tick.proof["at_ms"],
                                             samples=samples))
            if tick.due_ms is not None:
                due = start + tick.due_ms * .001
            else:
                due = time.monotonic() + tick.delay * self.pace
            if due-time.monotonic() > .018:
                self._capture(surface, epoch)

    def _drain(self, surface, epoch, phase, scene):
        if surface:
            surface.release(scene)
            if phase in ("transferring", "pausing"):
                self._capture(surface, epoch, True)
        with self.cv:
            self._watch()
            if self.epoch != epoch:
                return
            if phase == "transferring" and surface and self._claim:
                self.phase, self.detail = "manual", "已接管，操作仅作用于独立页面"
                self.owner, self._claim = self._claim, None
                self._owner_expiry = time.monotonic()+1.
            elif phase == "resetting":
                self.phase, self.detail = "starting", "从双摇杆按下处重新开始"
            elif phase == "pausing" and surface:
                self.phase, self.detail = "paused", "已释放输入，继续将从场景起点重建"
            elif phase == "stopping":
                self.phase, self.detail = "stopped", "已停止，输入已释放"
            else:
                self.phase, self.detail = "failed", "目标不可用，未授予操作权"
            self._cleanup_deadline = 0.

    def _human(self, surface, epoch):
        with self.cv:
            self._watch()
            if self.epoch != epoch:
                return
            if not self._manual:
                self.cv.wait(.1)
                return
            item = self._manual.popleft()
            if (item.epoch != epoch or item.view != self.owner or time.monotonic() >= item.expires
                    or item.version is not None and item.version != self.version):
                self._transition("pausing", "人工输入已过期")
                return
        if item.action == "contacts":
            surface.hands.apply(dict(item.values))
        else:
            surface.page.mouse.click(*item.values)
        with self.cv:
            refresh = item.action == "tap" or not self._manual
        self._capture(surface, epoch, refresh)

    def _loop(self, pw):
        from .browser import launch
        browser = surface = None
        try:
            while True:
                with self.cv:
                    self._watch()
                    if self.closing:
                        return
                    phase, epoch, scene, speed = self.phase, self.epoch, self.scene, self.speed
                    if phase == "isolated":
                        return
                    if phase not in DRAINING | {"loading", "starting", "manual", "running"}:
                        self.cv.wait(.3)
                        continue
                try:
                    if phase in ("loading", "starting"):
                        if surface:
                            surface.close()
                            surface = None
                        if not browser or not browser.is_connected():
                            browser, self.engine = launch(pw)
                        surface = self._prepare(browser, epoch, phase, scene)
                    elif phase in DRAINING:
                        self._drain(surface, epoch, phase, scene)
                    elif phase == "manual":
                        self._human(surface, epoch)
                    else:
                        self._drive(surface, epoch, scene, speed)
                except Exception:
                    # On a broken target, only confirmed destruction is safe.
                    if surface:
                        surface.close()
                        surface = None
                    with self.cv:
                        self._watch()
                        if self.phase == "isolated":
                            return
                        if self.phase == "stopping":
                            self._agent_until = 0.
                            self.phase, self.detail = "stopped", "目标实例已关闭"
                        elif self.epoch == epoch:
                            self._record("error", summary="操作或应用回执异常，未判定为通过。")
                            self._transition("failed", "操作未获验证，目标已关闭。请检查浏览器环境和应用回执。")
        finally:
            try:
                if surface:
                    surface.close()
            finally:
                if browser:
                    browser.close()

    def _work(self):
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as pw:
                self._loop(pw)
        except Exception:
            with self.cv:
                self._transition("isolated", "执行器不可用或清理未确认。请检查 Playwright 和独立浏览器。")
