"""Translate a desired set of contacts into Chromium input events."""
from math import isfinite

Point = tuple[float, float]


class Contacts:
    def __init__(self, cdp, width: int, height: int):
        self.cdp = cdp
        self.width, self.height = width, height
        self.active: dict[int, Point] = {}

    def _send(self, event: str, points: dict[int, Point]):
        self.cdp.send("Input.dispatchTouchEvent", {
            "type": event,
            "touchPoints": [
                {"id": i, "x": x, "y": y, "radiusX": 6, "radiusY": 6}
                for i, (x, y) in sorted(points.items())
            ],
        })

    def apply(self, target: dict[int, Point]):
        """Validate the whole frame before emitting anything. One writer per page."""
        for i, (x, y) in target.items():
            if type(i) is not int or not 0 <= i < 10:
                raise ValueError("Touch ID must be an integer from 0 through 9")
            if not (isfinite(x) and isfinite(y) and 0 <= x < self.width and 0 <= y < self.height):
                raise ValueError("Touch outside viewport")
        old = self.active
        # On Chromium, touchEnd with explicit IDs releases just those IDs.
        ended = {i: old[i] for i in old.keys() - target.keys()}
        moved = {i: p for i, p in target.items() if i in old and p != old[i]}
        started = {i: target[i] for i in target.keys() - old.keys()}
        for kind, diff in (("touchEnd", ended), ("touchMove", moved), ("touchStart", started)):
            if diff:
                self._send(kind, diff)
        self.active = dict(target)

    def cancel(self):
        if self.active:
            self._send("touchCancel", {})
            self.active.clear()
