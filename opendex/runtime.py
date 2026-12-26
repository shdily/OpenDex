"""Single-owner worker. A viewer can disappear without affecting the task."""
import base64
import threading
import traceback

from playwright.sync_api import sync_playwright

from .browser import Surface, launch
from .tasks import POLICIES, STEPS


class Conflict(Exception):
    pass


class Runtime:
    def __init__(self, pace=1.0):
        self.pace = pace
        self.cv = threading.Condition()
        self.closing = False
        self.phase = "loading"
        self.scene = "desk"
        self.epoch = 1
        self.version = 0
        self.frame = ""
        self.engine = ""
        self.detail = "启动独立浏览器"
        self.step = -1
        self.percent = 0
        self.thread = threading.Thread(target=self._work, name="opendex-worker", daemon=True)
        self.thread.start()

    def snapshot(self, after=-1):
        with self.cv:
            state = dict(epoch=self.epoch, scene=self.scene, phase=self.phase,
                         step=self.step, steps=STEPS[self.scene], detail=self.detail,
                         percent=self.percent, version=self.version, engine=self.engine)
            if after != self.version:
                state["frame"] = self.frame
            return state

    def command(self, action, epoch, scene=None):
        with self.cv:
            if type(epoch) is not int or epoch != self.epoch:
                raise Conflict("会话已更新，请刷新状态")
            if action in ("start", *POLICIES) and self.phase in {"ready", "stopped", "completed", "failed"}:
                if scene is not None:
                    if scene not in POLICIES or action != "start":
                        raise Conflict("未知任务")
                    self.scene = scene
                if action in POLICIES:
                    self.scene = action
                self.epoch += 1
                self.phase = "starting" if action == "start" else "loading"
                self.step, self.percent = -1, 0
                self.detail = "准备独立会话"
                self.frame = ""
                self.version += 1
            elif action == "pause" and self.phase == "running":
                self.phase = "pausing"
            elif action == "resume" and self.phase == "paused":
                self.phase = "running"
            elif action == "stop" and self.phase in {"starting", "running", "pausing", "paused"}:
                self.phase = "stopping"
            else:
                raise Conflict("当前状态不接受该命令")
            self.cv.notify_all()

    def close(self):
        with self.cv:
            self.closing = True
            self.cv.notify_all()
        self.thread.join(timeout=20)

    def _publish(self, image):
        self.frame = base64.b64encode(image).decode("ascii")
        self.version += 1

    def _drive(self, surface):
        policy = POLICIES[self.scene](surface)
        while True:
            with self.cv:
                if self.phase == "pausing":
                    self.phase = "paused"
                self.cv.wait_for(lambda: self.phase != "paused" or self.closing)
                if self.closing or self.phase == "stopping":
                    return None
            try:
                tick = next(policy)
            except StopIteration as done:
                return done.value
            image = surface.snapshot()
            with self.cv:
                self._publish(image)
                self.step, self.percent, self.detail = tick.step, int(tick.progress), tick.detail
                self.cv.wait_for(lambda: self.phase != "running" or self.closing,
                                 timeout=tick.delay * self.pace)

    def _session(self, browser):
        surface = Surface(browser, self.scene)
        try:
            image = surface.snapshot()
            with self.cv:
                self._publish(image)
                if self.phase == "loading":
                    self.phase, self.detail = "ready", "独立会话已就绪"
                    return "preview"
                if self.phase == "stopping" or self.closing:
                    return None
                self.phase, self.detail = "running", "开始执行"
            return self._drive(surface)
        finally:
            surface.close()

    def _work(self):
        with sync_playwright() as pw:
            browser = None
            try:
                while True:
                    with self.cv:
                        self.cv.wait_for(lambda: self.closing or self.phase in {"starting", "loading", "stopping"})
                        if self.closing:
                            break
                        if self.phase == "stopping":
                            self.phase, self.detail = "stopped", "任务已停止"
                            continue
                    try:
                        if browser is None or not browser.is_connected():
                            browser, self.engine = launch(pw)
                        outcome = self._session(browser)
                        with self.cv:
                            # The preview may have been superseded while its context closed.
                            if outcome == "preview":
                                continue
                            if self.phase == "stopping" or outcome is None:
                                self.phase, self.detail = "stopped", "任务已停止，输入会话已关闭"
                            else:
                                self.phase, self.detail = "completed", outcome
                                self.step, self.percent = len(STEPS[self.scene]), 100
                    except Exception as exc:
                        traceback.print_exc()
                        with self.cv:
                            self.phase = "failed"
                            self.detail = str(exc).splitlines()[0][:130] if isinstance(exc, RuntimeError) else "执行失败，请查看终端日志"
            finally:
                if browser is not None:
                    browser.close()
