"""Two local policies with application-level receipts. No desktop APIs."""
import math
from dataclasses import dataclass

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


def touch(surface):
    page, hands = surface.page, surface.hands
    stable = None
    for n in range(108):
        angle = n * .088
        points = {
            1: (235 + math.sin(angle) * 82, 362 - math.cos(angle) * 82),
            2: (725 + math.cos(angle * 1.6) * 72, 362 + math.sin(angle * 2) * 70),
        }
        if 24 <= n < 60:
            points[3] = (235, 117)
        if 24 <= n < 94:
            points[4] = (725, 117)
        hands.apply(points)
        sample = page.evaluate("window.probe()")
        ids = sample["ids"]
        mask = [i + 1 for i, cid in enumerate(ids) if cid is not None]
        if mask != list(points) or sample["count"] != len(points):
            raise RuntimeError("页面接收的触点组合不正确")
        if stable is not None and any(
            before is not None and after is not None and before != after
            for before, after in zip(stable, ids)
        ):
            raise RuntimeError("持续按压期间触点 ID 发生变化")
        stable = ids
        step = 0 if n < 24 else 1 if n < 60 else 2 if n < 94 else 3
        yield Tick(step, n * 96 / 108, f'{len(points)} 指按住 · ID ' + " / ".join(str(i) for i in ids if i), .082)
    hands.apply({})
    sample = page.evaluate("window.probe()")
    if (sample["count"] or sample["maxCount"] != 4 or
            sample["untrusted"] or sample["cancelled"]):
        raise RuntimeError("四指接收或释放校验未通过")
    yield Tick(3, 99, "触点已全部释放", .45)
    return "四指接收通过，持续触点未中断，残留 0"


POLICIES = {"desk": desk, "touch": touch}
