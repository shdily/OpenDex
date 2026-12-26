"""Two local policies with application-level receipts. No desktop APIs."""
from .motion import STEP_MS, frames
from dataclasses import dataclass
from math import isfinite

STEPS = {
    "desk": ["设置工单优先级", "输入复现记录", "选择输入测试组", "保存并核对结果"],
    "touch": ["双指按住摇杆", "加入蓄力与闪避", "单独抬起第三指", "释放并核对触点"],
}
NOTE = "双指保持移动和瞄准，再按住蓄力与闪避。松开蓄力后，两个摇杆应保持原方向。"


@dataclass(frozen=True)
class Tick:
    step: int
    progress: float
    detail: str
    delay: float = .1
    due_ms: int | None = None
    proof: dict | None = None
    sample: dict | None = None


def desk(surface):
    page = surface.page
    x, y = 690, 145

    def aim(selector, step, start, end, message):
        nonlocal x, y
        box = page.locator(selector).bounding_box()
        dx = box["x"] + box["width"] / 2 - x
        dy = box["y"] + box["height"] / 2 - y
        for n in range(1, 11):
            page.mouse.move(x + dx * n / 10, y + dy * n / 10)
            yield Tick(step, start + (end - start) * n / 10, message, .055)
        x, y = x + dx, y + dy
        page.mouse.click(x, y)

    yield from aim("#high", 0, 0, 16, "选择高优先级")
    yield Tick(0, 22, "已选中高优先级", .7)
    yield from aim("#note", 1, 23, 32, "定位复现记录")
    for index, char in enumerate(NOTE, 1):
        page.keyboard.insert_text(char)
        yield Tick(1, 32 + 28 * index / len(NOTE), f"已输入 {index} / {len(NOTE)} 字", .095)
    yield from aim("#check", 2, 61, 73, "选择同步对象")
    yield Tick(2, 78, "已勾选输入测试组", .75)
    yield from aim("#save", 3, 80, 94, "保存本地工单")
    yield Tick(3, 97, "读取应用回执", .55)
    if page.evaluate("window.receipt") != {"priority": "高", "note": NOTE, "checked": True}:
        raise RuntimeError("工单保存内容与预期不一致")
    return "DX-128 已保存，三个字段核对通过"


def touch(surface, speed=1.0):
    """Drive the browser. Only DOM pointer events can verify contact continuity."""
    page, hands = surface.page, surface.hands
    previous = {}
    moved_after_release = set()
    release = None
    last_time = -1
    for at, points in frames(speed):
        hands.apply(points)
        packet = page.evaluate("() => ({...window.probe(), events:window.takeEvents()})")
        current = {i+1: p for i, p in enumerate(packet["ids"]) if p is not None}
        if (current.keys() != points.keys() or packet["count"] != len(current)
                or len(set(current.values())) != len(current) or packet["cancelled"]
                or packet["untrusted"]):
            raise RuntimeError("应用实际触点不匹配")
        if any(previous[k] != current[k] for k in current.keys() & previous.keys()):
            raise RuntimeError("持续触点被替换")
        # Keep only observed pad positions, never substitute planned coordinates.
        observed = packet["positions"]
        if len(observed) != 4 or any((p is not None) != (i in current)
                                     for i, p in enumerate(observed, 1)):
            raise RuntimeError("触点位置缺失")
        for xy in observed:
            if xy is not None:
                x, y = xy
                if not (isfinite(x) and isfinite(y) and 0 <= x < 960 and 0 <= y < 600):
                    raise RuntimeError("触点位置异常")
        downs, ups = [], []
        for event in packet["events"]:
            if not event["trusted"] or event["at"] < last_time:
                raise RuntimeError("事件来源或顺序无效")
            last_time = event["at"]
            match event["type"]:
                case "pointerdown":
                    downs.append(event["id"])
                case "pointerup":
                    ups.append(event["id"])
                case "pointermove":
                    if release and at * speed < 1400:
                        moved_after_release.add(event["id"])
                case _:
                    raise RuntimeError("触点意外取消")
        if (sorted(ups) != sorted(previous[k] for k in previous.keys()-current.keys())
                or sorted(downs) != sorted(current[k] for k in current.keys()-previous.keys())):
            raise RuntimeError("发现短暂断触或事件缺失")
        script_ms = at * speed
        if script_ms == 1000:
            release = {"source": "target.pointer_events", "released": previous[3],
                       "retained": [current[k] for k in (1, 2, 4)], "at_ms": at,
                       "game_state": "unobserved"}
        proof = None
        if script_ms == 1400:
            if not release or not {current[1], current[2]}.issubset(moved_after_release):
                raise RuntimeError("抬指后的移动证据不足")
            proof = dict(release, summary="第三指释放，其他触点连续。未观测游戏速度。")
        step = sum(script_ms >= threshold for threshold in (400, 1000, 1400))
        previous = current
        yield Tick(step, min(99, script_ms/16), f"{len(current)} 指按住 · {at} ms",
                   delay=0, due_ms=at+STEP_MS if points else at, proof=proof,
                   sample={"ms": at, "positions": observed, "ids": packet["ids"]})
    if previous or not release or packet["maxCount"] != 4 or packet["count"]:
        raise RuntimeError("触点结束证据不足")
    return "第三指释放，其他触点连续。残留 0，未观测游戏速度。"
