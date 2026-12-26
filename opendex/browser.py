"""Isolated, short-lived browser targets. Never attach to an existing profile."""
import os
import sys
from pathlib import Path

from playwright.sync_api import Error

from .inputs import Contacts

WIDTH, HEIGHT = 960, 600
SCENES = Path(__file__).parent / "scenes"


def launch(playwright):
    override = os.getenv("OPENDEX_BROWSER")
    if override and override not in {"chromium", "msedge", "chrome"}:
        raise ValueError("OPENDEX_BROWSER 只接受 chromium、msedge 或 chrome")
    order = ["chromium", "msedge", "chrome"] if sys.platform == "win32" else ["chromium", "chrome"]
    for name in ([override] if override else order):
        try:
            return playwright.chromium.launch(
                headless=True, channel=None if name == "chromium" else name, timeout=12000,
                chromium_sandbox=True,
            ), name
        except Error as exc:
            reason = exc
    raise RuntimeError("无法启动浏览器，请运行 python -m playwright install chromium") from reason


class Surface:
    def __init__(self, browser, scene):
        if scene not in ("desk", "touch"):
            raise ValueError("Unknown scene")
        self.context = browser.new_context(
            viewport={"width": WIDTH, "height": HEIGHT}, has_touch=True,
            accept_downloads=False, service_workers="block", locale="zh-CN",
            offline=True, permissions=[],
        )
        try:
            self.context.route("**/*", lambda route: route.abort())
            self.page = self.context.new_page()
            self.page.set_default_timeout(1200)
            html = (SCENES / f"{scene}.html").read_text(encoding="utf-8")
            if scene == "touch":
                # set_content has no file base. Embed only the packaged renderer.
                # The target keeps its deny-all network policy.
                field = (SCENES.parent / "web" / "field.js").read_text(encoding="utf-8")
                html = html.replace('<script src="../web/field.js"></script>',
                                    "<script>" + field + "</script>")
            self.page.set_content(html)
            self.hands = Contacts(self.context.new_cdp_session(self.page), WIDTH, HEIGHT)
        except Exception:
            self.context.close()
            raise

    def snapshot(self):
        return self.page.screenshot(type="jpeg", quality=82, timeout=1200)

    def release(self, scene):
        self.hands.cancel()
        if scene == "touch" and self.page.evaluate("window.probe().count") != 0:
            raise RuntimeError("应用没有确认触点清空")

    def close(self):
        try:
            self.hands.cancel()
        finally:
            self.context.close()
