"""Transport-independent driver for a cooperative game embedded in a trusted app.

The host supplies a single authorized, bounded-latency endpoint. No discovery,
port listener, adb, accessibility service, shell, or implicit network fallback.
"""
from collections.abc import Callable
from dataclasses import dataclass
import threading
from time import monotonic
from typing import Protocol

from .motion import Frame, portable_frames


@dataclass(frozen=True)
class Receipt:
    """Construct only after the game consumed the entire event batch."""
    epoch: int
    seq: int
    active: frozenset[int]  # role IDs in the game, not OS pointer numbers
    accepted: bool
    # Set only when the game's ordered event log verified the overlap interval.
    retained_verified: bool | None = None


class Endpoint(Protocol):
    """All methods must be bound by the host to the same authorized target.

    Each call must finish by its deadline, expressed on the driver's monotonic
    clock. Implement the game-side lease expiry independently of this driver.
    """
    def begin(self, epoch: int, deadline: float) -> bool: ...
    def renew(self, epoch: int, deadline: float) -> bool: ...
    def deliver(self, frame: Frame, deadline: float) -> Receipt: ...
    def cancel(self, epoch: int, deadline: float) -> bool: ...


@dataclass(frozen=True)
class Outcome:
    epoch: int
    acknowledged: int
    state: str
    released: bool
    retained_verified: bool | None


class GameDriver:
    """One game per instance. Calls are serialized and replays never retry unknown writes."""

    def __init__(self, endpoint: Endpoint, authorized: Callable[[int], bool]):
        self._endpoint = endpoint
        self._authorized = authorized
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._epoch = 0
        self._active = False
        self._isolated = False

    def stop(self, epoch: int) -> bool:
        with self._lock:
            if not self._active or type(epoch) is not int or epoch != self._epoch:
                return False
            self._stop.set()
            return True

    def play(self, epoch: int, speed: float = 1.) -> Outcome:
        """Drive one full gesture on a background thread owned by the host.

        No host callback runs while the lock is held. The app must continue to
        poll its own watchdog if this process, transport or callback is lost.
        """
        plan = list(portable_frames(speed, epoch))
        with self._lock:
            if self._active or self._isolated or epoch <= self._epoch:
                raise RuntimeError("BUSY_OR_REVOKED")
            self._epoch = epoch
            self._active = True
            self._stop.clear()
        state, count, verified, released = "not_authorized", 0, None, True
        try:
            if self._authorized(epoch) is True and not self._stop.is_set():
                # A lost begin response may already have installed a lease.
                released = False
                deadline = monotonic() + .25
                if self._endpoint.begin(epoch, deadline) is not True or monotonic() >= deadline:
                    state = "begin_unconfirmed"
                else:
                    state, count, verified = self._send(plan, epoch, speed)
        except Exception:
            state = "result_unknown"
        finally:
            if not released:
                try:
                    deadline = monotonic()+1.5
                    released = self._endpoint.cancel(epoch, deadline) is True and monotonic() < deadline
                except Exception:
                    released = False
            with self._lock:
                self._isolated = not released
                self._active = False
                if self._stop.is_set() and state in ("applied", "verified"):
                    state = "stopped"
        return Outcome(epoch, count, state if released else "isolated", released, verified)

    def _send(self, plan, epoch, speed):
        start = monotonic()
        renew_at = start + .25
        count, verified = 0, None
        for ms, frame in plan:
            due = start + ms / 1000
            if self._stop.wait(max(0, due-monotonic())):
                return "stopped", count, verified
            try:
                if self._authorized(epoch) is not True:
                    return "revoked", count, verified
                now = monotonic()
                if now >= renew_at:
                    deadline = min(now + .15, due + .04)
                    if (now >= deadline or self._endpoint.renew(epoch, deadline) is not True
                            or monotonic() >= deadline):
                        return "lease_lost", count, verified
                    renew_at = now+.25
                    if self._authorized(epoch) is not True:
                        return "revoked", count, verified
            except Exception:
                return "result_unknown", count, verified
            if self._stop.is_set():
                return "stopped", count, verified
            # Do not burst a backlog of overdue contacts into the game.
            if monotonic() >= due + .04:
                return "missed_deadline", count, verified
            expected = frozenset(p["id"] for p in frame["active"])
            seq = frame["seq"]
            deadline = due+.08
            try:
                receipt = self._endpoint.deliver(frame, deadline)
            except Exception:
                return "result_unknown", count, verified
            if (monotonic() >= deadline or not isinstance(receipt, Receipt)
                    or type(receipt.epoch) is not int or receipt.epoch != epoch
                    or type(receipt.seq) is not int or receipt.seq != seq
                    or receipt.accepted is not True or type(receipt.active) is not frozenset
                    or any(type(role) is not int for role in receipt.active)
                    or receipt.active != expected
                    or type(receipt.retained_verified) not in (bool, type(None))):
                return "result_unknown", count, verified
            count += 1
            if receipt.retained_verified is False:
                return "contact_interrupted", count, False
            if ms*speed >= 1400 and receipt.retained_verified is True:
                verified = True
        return ("verified" if verified else "applied"), count, verified
