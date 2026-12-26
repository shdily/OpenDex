import json
import os
from pathlib import Path
import threading
import time
import unittest
from urllib.error import HTTPError
from urllib.request import Request, build_opener, ProxyHandler

if os.environ.get("OPENDEX_ENABLE_DEVICE_TESTS") != "1":
    raise unittest.SkipTest("Loopback and browser integration require explicit opt-in")

from playwright.sync_api import sync_playwright

from opendex.browser import launch
from opendex.runtime import Runtime
from opendex.server import LocalServer


class LabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runtime = Runtime(pace=.18)
        cls.server = LocalServer(cls.runtime)
        cls.origin = cls.server.origin
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.pw = sync_playwright().start()
        cls.browser, _ = launch(cls.pw)
        cls.http = build_opener(ProxyHandler({}))

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.server.shutdown()
        cls.server.server_close()
        cls.runtime.close()
        assert not cls.runtime.thread.is_alive()

    def request(self, path, data=None, **headers):
        headers = {"Origin": self.origin, "Content-Type": "application/json",
                   "Authorization": "Bearer " + self.server.token,
                   "X-OpenDex-View": "lab-observer", **headers}
        try:
            req = Request(self.origin + path, data, headers)
            with self.http.open(req, timeout=4) as response:
                return response.status, json.load(response)
        except HTTPError as e:
            return e.code, json.load(e)

    def test_http_boundaries(self):
        state = self.runtime.snapshot()
        scope = {key: state[key] for key in ("session", "epoch", "task")}
        def payload(action, **values):
            return json.dumps({**scope, "action": action, "call": "boundary-1", **values}).encode()
        body = payload("start")
        for path, headers, raw, status in (
            ("/api/state", {"Host": "example.org"}, None, 403),
            ("/api/state", {"Authorization": ""}, None, 403),
            ("/api/control", {"Origin": "https://example.org"}, body, 403),
            ("/api/control", {"Content-Type": "text/plain"}, body, 400),
            ("/api/control", {}, payload("shell"), 409),
            ("/api/control", {}, payload("start", epoch=-1), 409),
            ("/api/state?after=no", {}, None, 400),
            ("/../docs/architecture.md", {}, None, 404),
        ):
            self.assertEqual(self.request(path, raw, **headers)[0], status)
        self.assertEqual(self.request("/api/state")[0], 200)

    def screenshot(self, page, name):
        if os.getenv("OPENDEX_SHOTS"):
            folder = Path(os.environ["OPENDEX_SHOTS"])
            folder.mkdir(exist_ok=True, parents=True)
            page.screenshot(path=folder / (name + ".png"), full_page=True)

    def test_two_viewers_pause_stop_and_detach(self):
        ctx = self.browser.new_context(viewport={"width": 1366, "height": 830})
        self.addCleanup(ctx.close)
        errors = []
        ctx.on("page", lambda p: p.on("pageerror", lambda e: errors.append(str(e))))
        panel = ctx.new_page()
        panel.set_default_timeout(12000)
        panel.goto(self.server.entry)
        panel.locator("body[data-phase=ready] #frame").wait_for()
        self.screenshot(panel, "desktop")
        with panel.expect_popup() as opened:
            panel.locator("#mini").click()
        mini = opened.value
        mini.set_default_timeout(12000)
        mini.locator("body.compact #frame").wait_for()
        panel.locator("body[data-phase=ready] #task", has_text="四指").wait_for()
        panel.locator("#primary").click()
        mini.locator("#detail", has_text="4 指按住").wait_for()
        mini.locator("#primary").click()
        for p in (panel, mini):
            p.locator("body[data-phase=paused]").wait_for()
        state = self.runtime.snapshot()
        self.assertGreater(state["percent"], 0)
        self.screenshot(mini, "mini")
        self.screenshot(panel, "touch")
        panel.set_viewport_size({"width": 390, "height": 844})
        self.screenshot(panel, "mobile")
        self.assertLessEqual(panel.locator("body").evaluate("el=>el.scrollWidth"), 390)
        time.sleep(.25)
        self.assertNotIn("frame", self.runtime.snapshot(state["version"], picture=True))
        self.assertEqual(self.runtime.snapshot()["percent"], state["percent"])
        panel.locator("#primary").click()
        mini.locator("body[data-phase=running]").wait_for()
        mini.locator("#stop").click()
        panel.locator("body[data-phase=stopped]").wait_for()
        self.assertEqual(self.runtime.snapshot()["phase"], "stopped")
        panel.locator("[data-scene=desk]").click()
        panel.locator("body[data-phase=ready] #task", has_text="工单").wait_for()
        panel.locator("#primary").click()
        panel.locator("body[data-phase=running]").wait_for()
        epoch = self.runtime.epoch
        mini.close()
        panel.close()
        self.assertFalse(ctx.pages)
        deadline = time.monotonic() + 25
        while self.runtime.phase == "running" and time.monotonic() < deadline:
            time.sleep(.1)
        self.assertEqual(self.runtime.phase, "completed", self.runtime.detail)
        # A brand-new observer sees the completed task, with the original epoch.
        back = ctx.new_page()
        back.goto(self.server.entry)
        back.locator("body[data-phase=completed] #detail", has_text="DX-128").wait_for(timeout=5000)
        self.assertEqual(self.runtime.epoch, epoch)
        self.assertEqual(self.runtime.percent, 100)
        self.screenshot(back, "done")
        self.assertEqual(errors, [])
