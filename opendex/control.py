"""Single-writer task authority. No target handles, credentials or transcripts in snapshots."""
from collections import OrderedDict, deque
from copy import deepcopy
from dataclasses import dataclass
import hashlib
import json
import math
import re
import secrets
import threading
import time

from .conversation import Conversation, parse_text
from .protocol import ACTIONS

IDLE = {"ready", "stopped", "failed", "completed"}
DRAINING = {"pausing", "stopping", "transferring", "resetting"}
TOKEN = re.compile(r"[a-zA-Z0-9_-]{8,96}")
INTENTS = {
    "start": "启动请求已受理。", "start_touch": "正在启动四指测试。",
    "start_desk": "正在启动工单任务。", "pause": "正在安全暂停。",
    "resume": "正在重新检查目标。", "stop": "已请求停止，等待确认。",
    "half_speed": "按半速重建四指操作。", "return_agent": "正在交还，将停在暂停状态。",
}


class Conflict(Exception):
    """Only return fixed reason codes across the boundary."""


@dataclass(frozen=True)
class Manual:
    epoch: int
    view: str
    action: str
    values: tuple
    expires: float
    version: int | None


def _integer(value, low=0):
    return type(value) is int and value >= low


def _position(x, y):
    if not all(type(v) in (int, float) and 0 <= v < n and math.isfinite(v)
               for v, n in ((x, 960), (y, 600))):
        raise Conflict("OUTSIDE_TARGET")
    return x, y


class Control:
    """A session is a capability boundary. Methods run under the same condition lock."""

    def __init__(self, *, shared=False):
        self.cv = threading.Condition()
        self.shared = shared
        self._agent_until = 0.
        self._grant_id = None
        self.session = secrets.token_urlsafe(16)
        self.task = 0
        self.version = self.percent = 0
        self.frame = ""
        self.step = -1
        self.epoch = 1
        self.scene = "touch"
        self.phase = "loading"
        self.speed = 1.0
        self.detail = "准备独立浏览器"
        self.owner = None
        self._claim = None
        self._owner_expiry = self._cleanup_deadline = self._hold_expiry = 0.
        self._manual = deque()
        self._manual_seq = 0
        self._calls = OrderedDict()
        self._evidence = deque(maxlen=16)
        self._touch_ms = None
        self._event_id = 0
        self._born = time.monotonic()
        self.conversation = Conversation()
        self._mic = None
        self._mic_expiry = 0.
        self.closing = False

    def _record(self, event, **values):
        self._event_id += 1
        self._evidence.append(dict(id=self._event_id, task=self.task, epoch=self.epoch,
                                   observed_ms=int((time.monotonic()-self._born)*1000),
                                   event=event, speed=self.speed, **values))
        return self._event_id

    def _transition(self, phase, detail, claim=None):
        self.epoch += 1
        self._touch_ms = None
        if phase in IDLE | {"loading", "transferring", "stopping", "isolated", "pausing"}:
            self._agent_until = 0.
        self.owner = None
        self._claim = claim
        self._hold_expiry = 0.
        if phase in ("loading", "starting", "resetting", "isolated"):
            self.frame = ""
            self.version += 1
            self.step, self.percent = -1, 0
        elif phase in ("stopping", "failed"):
            # The target is leaving the scene. Never present a held finger as current.
            self.frame = ""
            self.version += 1
        self._manual.clear()
        self._manual_seq = 0
        self.phase, self.detail = phase, detail
        self._cleanup_deadline = time.monotonic() + 1.5 if phase in DRAINING else 0
        self.cv.notify_all()

    def _watch(self):
        now = time.monotonic()
        if self._agent_until and now >= self._agent_until:
            self._agent_until = 0.
            self.epoch += 1
        if self._mic is not None and now >= self._mic_expiry:
            self.conversation.disconnect(self._mic)
            self._mic = None
        if self.phase == "manual" and (now >= self._owner_expiry or
                                       self._hold_expiry and now >= self._hold_expiry):
            self._transition("pausing", "接管窗口已离线，正在清理输入")
        if self.phase in DRAINING and now >= self._cleanup_deadline:
            self._transition("isolated", "停止未确认，当前环境已隔离。请退出服务后核对。")

    def _inspect(self, kind, topic=None):
        if kind == "evidence":
            last = next((entry for entry in reversed(self._evidence)
                         if not topic or entry["event"] == "touch.continuity"), None)
            if last is None:
                return "还没有应用确认的结果。"
            prefix = "最近的历史回执，" if last["epoch"] != self.epoch else ""
            return f"{prefix}任务 {last['task']}，第 {last['epoch']} 代，回执 E{last['id']}。{last['summary']}"
        return f"任务 {self.task}，进度百分之{self.percent}。{self.detail}"

    def _drive_intent(self, view, proposal, *, agent=False):
        intent = proposal["intent"]
        if intent in ("evidence", "status"):
            return {"reply": self._inspect(intent, proposal.get("topic"))}
        if intent in ("none", "help"):
            return {"reply": proposal["reply"]}
        if intent == "disconnect":
            self.conversation.disconnect(view)
            if self._mic == view:
                self._mic = None
            return {"reply": "语音已关闭。", "disconnect": True}
        if intent == "takeover":
            return {"reply": "请在要操作的窗口点击接管。"}
        if intent not in INTENTS:
            raise Conflict("UNSUPPORTED")
        self._command(view, intent, agent=agent)
        return {"accepted": intent, "reply": INTENTS[intent]}

    def _command(self, view, action, *, agent=False):
        phase = self.phase
        if phase == "isolated":
            raise Conflict("UNCONFIRMED")
        # A shared client receives at most one run of the selected local scene.
        # Only a direct panel command can grant access. Pause ends the grant.
        if self.shared and agent:
            if not self._agent_until:
                raise Conflict("APPROVAL_REQUIRED")
            if action.startswith("start_") and action != "start_" + self.scene:
                raise Conflict("SCENE_NOT_GRANTED")
        if self.shared and not agent and action in ("grant_agent", "revoke_agent"):
            if action == "grant_agent":
                if self._agent_until or phase not in IDLE | {"paused"}:
                    raise Conflict("INVALID_STATE")
                self._agent_until = time.monotonic() + 30
                self._grant_id = secrets.token_urlsafe(16)
                self.epoch += 1
                return
            if not self._agent_until:
                raise Conflict("INVALID_STATE")
            self._agent_until = 0.
            if phase in IDLE | {"paused"}:
                self.epoch += 1
                return
            action = "stop"
        if action == "stop" and phase == "stopping":
            return
        if action == "stop" and phase not in IDLE | {"loading"}:
            deadline = self._cleanup_deadline
            self._transition("stopping", "正在撤销操作权并释放所有输入")
            if deadline:
                self._cleanup_deadline = min(deadline, self._cleanup_deadline)
        elif action in ("touch", "desk") and phase in IDLE:
            self.scene, self.speed = action, 1.
            self._transition("loading", "准备场景")
        elif action in ("start", "start_touch", "start_desk") and phase in IDLE:
            if action != "start":
                self.scene = action.removeprefix("start_")
            self.task += 1
            self.speed = 1.
            self._transition("starting", "创建独立任务")
        elif action == "pause" and phase in ("running", "manual"):
            self._transition("pausing", "正在取消输入")
        elif action == "resume" and phase == "paused":
            self._transition("starting", "从安全起点重建内置任务")
        elif action == "half_speed" and self.scene == "touch" and phase in {"running", "paused", *IDLE}:
            self.speed = .5
            if phase in IDLE:
                self.task += 1
                self._transition("starting", "启动半速重测")
            elif phase == "paused":
                self._transition("paused", "半速已设置，等待继续")
            else:
                self._transition("resetting", "释放旧触点，准备半速重测")
        elif action == "takeover" and phase in ("paused", "running", "ready"):
            if phase == "ready":
                self.task += 1
            self._transition("transferring", "刷新画面，等待接管", view)
        elif action == "return_agent" and phase == "manual" and self.owner == view:
            self._transition("pausing", "正在交还，等待你确认继续")
        else:
            raise Conflict("INVALID_STATE")
        if self.shared:
            self._agent_until = float("inf") if agent and self.phase in ("starting", "resetting") else 0.

    def _queue_input(self, view, body):
        if self.phase != "manual" or self.owner != view:
            raise Conflict("LEASE_LOST")
        seq = body["seq"]
        if not _integer(seq, 1) or seq != self._manual_seq + 1 or len(self._manual) >= 24:
            self._transition("pausing", "输入乱序或积压，正在安全暂停")
            raise Conflict("OUT_OF_ORDER")
        data = body["data"]
        kind = body["action"]
        if kind == "tap" and self.scene == "desk" and isinstance(data, list) and len(data) == 2:
            if not _integer(body["version"]) or body["version"] != self.version:
                raise Conflict("STALE_FRAME")
            values = _position(*data)
        elif kind == "contacts" and self.scene == "touch" and isinstance(data, list) and len(data) <= 10:
            points = {}
            for item in data:
                if not isinstance(item, list) or len(item) != 3:
                    raise Conflict("INVALID_INPUT")
                i, x, y = item
                if not _integer(i) or i >= 10 or i in points:
                    raise Conflict("INVALID_INPUT")
                points[i] = _position(x, y)
            values = tuple(points.items())
        else:
            raise Conflict("INVALID_INPUT")
        self._manual_seq = seq
        self._hold_expiry = time.monotonic()+1. if kind == "contacts" and values else 0.
        self._manual.append(Manual(self.epoch, view, kind, values, time.monotonic()+.35,
                                   body.get("version")))
        self.cv.notify_all()

    def _route(self, view, body, agent):
        action = body["action"]
        required = {"action", "session", "task", "epoch", "call"}
        fields = {"say": {"text"}, "voice": {"event"}, "tap": {"seq", "data", "version"},
                  "contacts": {"seq", "data"}, "revoke_agent": {"grant_id"}}
        if set(body) != required | fields.get(action, set()):
            raise Conflict("INVALID_FIELDS")
        # Disconnect can only release the caller's own audio stream. A spoken
        # command may already have started a new task when the mic is closed.
        if action == "voice" and body["event"] == {"type": "close"} and not agent:
            if self._mic == view:
                self._mic = None
            return self.conversation.disconnect(view)
        # A grant may have gone from pending to running while the user was
        # clicking revoke. Withdraw only the exact grant the panel displayed.
        if action == "revoke_agent":
            if (agent or not self.shared or not self._agent_until
                    or not self._grant_id or body["grant_id"] != self._grant_id):
                raise Conflict("LEASE_LOST")
            self._command(view, action)
            return {"accepted": action}
        if not _integer(body["task"]) or body["task"] != self.task:
            raise Conflict("TASK_CHANGED")
        if (not _integer(body["epoch"], 1) or body["epoch"] > self.epoch or
                (body["epoch"] != self.epoch and (action != "stop" or agent))):
            raise Conflict("STALE_EPOCH")
        if agent and action not in ACTIONS:
            raise Conflict("UNSUPPORTED")
        if agent and self.phase == "manual" and action != "stop":
            raise Conflict("LEASE_LOST")
        if action == "say":
            return self._drive_intent(view, parse_text(body["text"]), agent=agent)
        if action == "mic_heartbeat":
            if self._mic != view:
                raise Conflict("LEASE_LOST")
            self._mic_expiry = time.monotonic() + 4
            return {"accepted": action}
        if action == "voice":
            event = body["event"]
            if not isinstance(event, dict) or event.get("type") not in ("open", "begin", "final"):
                raise Conflict("BAD_TURN")
            if event["type"] == "final":
                if (set(event) != {"type", "turn", "text", "confidence"}
                        or not _integer(event["turn"], 1)):
                    raise Conflict("BAD_TURN")
            elif set(event) != {"type"}:
                raise Conflict("BAD_TURN")
            result = self.conversation.feed(view, event, self.epoch)
            if not result["ok"]:
                return result
            if event["type"] == "open":
                self._mic, self._mic_expiry = view, time.monotonic()+4
            if event["type"] == "final":
                return self._drive_intent(view, result)
            return result
        if action in ("tap", "contacts"):
            try:
                self._queue_input(view, body)
            except Conflict:
                if self.phase == "manual" and self.owner == view:
                    self._transition("pausing", "输入不合法，正在释放触点")
                raise
        elif action == "heartbeat":
            if self.owner != view or self.phase != "manual":
                raise Conflict("LEASE_LOST")
            self._owner_expiry = time.monotonic()+1.
        elif action == "detach":
            self.detach(view)
        else:
            self._command(view, action, agent=agent)
        return {"accepted": action}

    def request(self, view, body, *, agent=False):
        """Reject conflicting replays. A receipt never transfers control to a caller."""
        if not isinstance(body, dict) or not isinstance(body.get("action"), str):
            raise Conflict("INVALID_REQUEST")
        key = body.get("call")
        if (not isinstance(key, str) or not TOKEN.fullmatch(key) or
                not isinstance(view, str) or not TOKEN.fullmatch(view)):
            raise Conflict("INVALID_ID")
        if body.get("session") != self.session:
            raise Conflict("SESSION_CHANGED")
        raw = json.dumps(body, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()
        if len(raw) > 4096:
            raise Conflict("INVALID_SIZE")
        digest = hashlib.sha256(raw).digest()
        with self.cv:
            self._watch()
            if self.closing:
                raise Conflict("CLOSED")
            identity = (view, agent, key)
            if identity in self._calls:
                old, result = self._calls[identity]
                if old != digest:
                    raise Conflict("ID_CONFLICT")
                return deepcopy(result)
            result = self._route(view, body, agent)
            ack = dict(result, epoch=self.epoch, task=self.task, phase=self.phase)
            self._calls[identity] = digest, deepcopy(ack)
            if len(self._calls) > 2048:
                self._calls.popitem(last=False)
            return ack

    def detach(self, view):
        with self.cv:
            if self._mic == view:
                self.conversation.disconnect(view)
                self._mic = None
            if view in (self._claim, self.owner) and self.phase in ("manual", "transferring"):
                self._transition("pausing", "接管窗口已关闭，正在释放输入")
