"""Device-independent gesture planning for authorized, in-app input consumers.

Times are deadlines relative to the start of a gesture, in milliseconds. The
caller owns the clock, authorizations, cleanup and target acknowledgements.
Nothing here opens a device or infers success from a generated command.
"""
from collections.abc import Iterator
from dataclasses import dataclass
from math import cos, isfinite, pi, sin
from typing import TypedDict


PLATFORMS = ("windows", "macos", "linux", "android", "ios")
WIDTH, HEIGHT = 960, 600
STEP_MS = 40
Point = tuple[float, float]
Points = dict[int, Point]


class Contact(TypedDict):
    id: int
    x: float
    y: float
    pointer: int


class Frame(TypedDict):
    epoch: int
    seq: int
    active: list[Contact]


def _finite(value: object) -> bool:
    return type(value) in (int, float) and -1e12 <= value <= 1e12 and isfinite(value)


@dataclass(frozen=True, slots=True)
class Viewport:
    """Aspect-fit a 960 × 600 game surface inside a top-left-origin rectangle."""

    width: float = WIDTH
    height: float = HEIGHT

    def __post_init__(self):
        if any(not _finite(v) or v < 1 for v in (self.width, self.height)):
            raise ValueError("Invalid viewport size")

    @property
    def scale(self) -> float:
        return min(self.width / WIDTH, self.height / HEIGHT)

    @property
    def offset(self) -> Point:
        # Clamp tiny negative residuals on the axis fitting exactly.
        return (max(0.0, (self.width - WIDTH * self.scale) / 2),
                max(0.0, (self.height - HEIGHT * self.scale) / 2))

    def to_target(self, x: float, y: float) -> Point:
        if not (_finite(x) and _finite(y) and 0 <= x < WIDTH and 0 <= y < HEIGHT):
            raise ValueError("Point outside the source surface")
        left, top = self.offset
        return left + x * self.scale, top + y * self.scale

    def to_source(self, x: float, y: float) -> Point:
        if not (_finite(x) and _finite(y) and 0 <= x < self.width and 0 <= y < self.height):
            raise ValueError("Point outside the viewport")
        left, top = self.offset
        sx, sy = (x - left) / self.scale, (y - top) / self.scale
        if not (0 <= sx < WIDTH and 0 <= sy < HEIGHT):
            raise ValueError("Point in letterbox margin")
        return sx, sy


def _positions(ms: float) -> Points:
    """Use absolute script time so half speed preserves the same path."""
    if ms >= 1600:
        return {}
    if ms < 400:
        ratio = ms / 400
        points = {
            1: (235 + 60 * ratio, 362 - 40 * ratio),
            2: (725 + 60 * ratio, 362 + 40 * ratio),
        }
    else:
        t = ms - 400
        points = {
            1: (295.0, 332 - 10 * cos(2 * pi * t / 800)),
            2: (785 + 16 * sin(2 * pi * t / 680),
                362 + 40 * cos(2 * pi * t / 960)),
        }
        if ms < 1000:
            points[3] = (235.0, 117.0)
        if ms < 1400:
            points[4] = (725.0, 117.0)
    return points


def frames(speed: float = 1.0) -> Iterator[tuple[int, Points]]:
    """Yield complete sets including the final all-up frame. Never sleep."""
    if not _finite(speed) or speed not in (0.5, 1.0):
        raise ValueError("Supported gesture speeds are 0.5 and 1.0")
    for ms in range(0, int(1600 / speed) + 1, STEP_MS):
        yield ms, _positions(ms * speed)


def portable_frames(speed: float = 1.0, epoch: int = 1) -> Iterator[tuple[int, Frame]]:
    """Yield the portable full-frame wire contract consumed by mobile/.

    Each role is pressed exactly once here. Receiver pointer IDs can differ.
    Allocate a fresh epoch for a replay or after an interrupted sequence.
    """
    if type(epoch) is not int or not 1 <= epoch <= 2**53 - 1:
        raise ValueError("Epoch must be a positive JSON-safe integer")
    for seq, (ms, points) in enumerate(frames(speed), 1):
        active = [Contact(id=role, x=x, y=y, pointer=20 + role)
                  for role, (x, y) in points.items()]
        yield ms, Frame(epoch=epoch, seq=seq, active=active)


def _changes(old: dict[int, Contact], new: dict[int, Contact]):
    """Release before moving survivors, press new contacts last."""
    for key, p in old.items():
        if key not in new:
            yield "up", p
    for key, p in new.items():
        if key in old and p != old[key]:
            yield "move", p
    for key, p in new.items():
        if key not in old:
            yield "down", p


def _android(old: dict[int, Contact], new: dict[int, Contact]) -> list[dict]:
    """Android-style in-app batches. An up batch includes the departing point."""
    held = old.copy()
    events = []
    for key in old:
        if key not in new:
            events.append({"phase": "up" if len(held) == 1 else "pointer_up",
                           "index": list(held).index(key), "contacts": list(held.values())})
            del held[key]
    if any(held[k] != new[k] for k in held):
        held = {k: new[k] for k in held}
        events.append({"phase": "move", "contacts": list(held.values())})
    for key, p in new.items():
        if key not in held:
            held[key] = p
            events.append({"phase": "down" if len(held) == 1 else "pointer_down",
                           "index": len(held) - 1, "contacts": list(held.values())})
    return events


def _events(platform: str, old: dict[int, Contact], new: dict[int, Contact],
            viewport: Viewport) -> list[dict]:
    if platform == "android":
        return _android(old, new)
    changes = list(_changes(old, new))
    if platform == "linux":
        # Stable slots belong to roles, not positions in a shrinking array.
        return [dict(p, phase=phase, slot=p["id"] - 1,
                     tracking_id=-1 if phase == "up" else p["pointer"])
                for phase, p in changes]
    if platform == "windows":
        # Include unchanged fingers in a simultaneous application update.
        return [dict(p, phase="up") for phase, p in changes if phase == "up"] + [
            dict(p, phase="update" if k in old else "down") for k, p in new.items()
        ]
    phases = {"up": "ended", "down": "began", "move": "moved"}
    events = [dict(p, phase=phases[phase]) for phase, p in changes]
    events.extend(dict(p, phase="stationary") for k, p in new.items() if p == old.get(k))
    if platform == "macos":
        # Keep the absolute coordinates and also supply normalized, bottom-up
        # coordinates for indirect touch consumers in an opted-in game.
        for p in events:
            p["normalized"] = [p["x"] / viewport.width, 1 - p["y"] / viewport.height]
    return events


@dataclass(frozen=True, slots=True)
class Motion:
    """Translate plans to game-side action batches, not native OS events.

    Use portable_frames for the native libraries, which already apply their
    own viewport conversion. Use platform_frames for a custom game consumer.
    """

    platform: str

    def __post_init__(self):
        if self.platform not in PLATFORMS:
            raise ValueError("Unsupported motion platform")

    frames = staticmethod(frames)
    portable_frames = staticmethod(portable_frames)

    def platform_frames(self, speed: float = 1.0, epoch: int = 1,
                        viewport: Viewport | None = None) -> Iterator[tuple[int, dict]]:
        target = Viewport() if viewport is None else viewport
        if not isinstance(target, Viewport):
            raise ValueError("Expected a Viewport")
        previous: dict[int, Contact] = {}
        for ms, frame in portable_frames(speed, epoch):
            current: dict[int, Contact] = {}
            for point in frame["active"]:
                x, y = target.to_target(point["x"], point["y"])
                current[point["pointer"]] = Contact(id=point["id"], x=x, y=y,
                                                    pointer=point["pointer"])
            events = _events(self.platform, previous, current, target)
            # Separate private state from all returned mutable payloads.
            previous = {k: p.copy() for k, p in current.items()}
            yield ms, {"epoch": epoch, "seq": frame["seq"], "platform": self.platform,
                       "active": list(current.values()), "events": events}
