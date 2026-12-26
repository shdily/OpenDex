"""OpenDex JSON Lines v1. The caller owns its process, pipes and I/O timeout."""
from dataclasses import dataclass
import json
import secrets
import threading
from typing import BinaryIO

PROTOCOL = "opendex/1"
ACTIONS = ("start", "start_desk", "start_touch", "pause", "resume", "half_speed", "stop", "say")


def _object(pairs):
    obj = {}
    for key, val in pairs:
        if key in obj:
            raise ValueError("Duplicate field")
        obj[key] = val
    return obj


def _invalid_number(_):
    raise ValueError("Non-finite JSON number")


def decode(raw: bytes) -> dict:
    obj = json.loads(raw.decode("utf-8"), object_pairs_hook=_object, parse_constant=_invalid_number)
    if not isinstance(obj, dict):
        raise ValueError("Object required")
    return obj


@dataclass(frozen=True)
class Command:
    """Bind at the time of observation. Never rebind on a conflict or timeout."""
    session: str
    task: int
    epoch: int
    action: str
    call: str
    text: str | None = None

    @classmethod
    def bind(cls, state: dict, action: str, text: str | None = None):
        if action not in ACTIONS or (action == "say") != (text is not None):
            raise ValueError("Unsupported command or fields")
        return cls(state["session"], state["task"], state["epoch"], action,
                   secrets.token_urlsafe(16), text)

    def payload(self) -> dict:
        obj = dict(session=self.session, task=self.task, epoch=self.epoch,
                   action=self.action, call=self.call)
        if self.text is not None:
            obj["text"] = self.text
        return obj


class AgentClient:
    """Read the handshake once. One outstanding command at a time per pipe pair."""

    def __init__(self, reader: BinaryIO, writer: BinaryIO):
        self._reader, self._writer = reader, writer
        self._lock = threading.Lock()
        self._usable = True
        hello = self._read()
        if hello.get("protocol") != PROTOCOL:
            raise ValueError("Unsupported OpenDex version")
        self.capabilities = hello["capabilities"]
        self.initial = hello["state"]

    def _read(self) -> dict:
        line = self._reader.readline(65537)
        if len(line) > 65536 or not line.endswith(b"\n"):
            raise ConnectionError("Lost or oversized OpenDex response")
        return decode(line)

    def _exchange(self, obj: dict) -> dict:
        raw = json.dumps(obj, ensure_ascii=False, allow_nan=False).encode("utf-8") + b"\n"
        if len(raw) > 4096:
            raise ValueError("Oversized command")
        with self._lock:
            if not self._usable:
                raise ConnectionError("OpenDex pipe is no longer synchronized")
            self._usable = False
            if self._writer.write(raw) != len(raw):
                raise ConnectionError("Incomplete write, outcome unknown")
            self._writer.flush()
            response = self._read()
            self._usable = True
            return response

    def observe(self) -> dict:
        return self._exchange({"action": "state"})["state"]

    def submit(self, command: Command) -> dict:
        if command.session != self.initial["session"]:
            raise ValueError("Different OpenDex session")
        return self._exchange(command.payload())
