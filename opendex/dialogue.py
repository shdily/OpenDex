"""Compatibility helpers for trusted in-process 0.1 text callers.

New integrations should bind session, task, epoch and their own stable call ID
using Control.request. These helpers do not expose a second action dispatcher.
"""
import re
import secrets

from .control import Conflict
from .conversation import parse_text


def recognize(text, confidence):
    if (type(confidence) not in (int, float) or not .70 <= confidence <= 1
            or not parse_text(text)["ok"]):
        return ""
    return re.sub(r"\s", "", text) if re.search(r"[\u4e00-\u9fff]", text) else text.strip()


def reply(runtime, text, epoch):
    proposal = parse_text(text)
    if not proposal["ok"] or proposal["intent"] == "help":
        return {"reply": proposal["reply"]}
    state = runtime.snapshot()
    try:
        return runtime.request("legacy-text", {
            "session": state["session"], "task": state["task"], "epoch": epoch,
            "call": secrets.token_urlsafe(16), "action": "say", "text": text,
        }, agent=True)
    except Conflict:
        return {"reply": "当前状态或控制权已变化，未执行这条指令。"}
