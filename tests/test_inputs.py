import os
import unittest

if os.environ.get("OPENDEX_ENABLE_DEVICE_TESTS") != "1":
    raise unittest.SkipTest("Browser integration requires explicit opt-in")

from playwright.sync_api import sync_playwright

from opendex.browser import Surface, launch
from opendex.inputs import Contacts
from opendex.motion import frames
from opendex.tasks import NOTE, desk, touch


class FakeCDP:
    def __init__(self):
        self.calls = []

    def send(self, name, data):
        self.calls.append((name, data["type"], [p["id"] for p in data["touchPoints"]]))


class ContactTests(unittest.TestCase):
    def test_delta_and_release(self):
        cdp = FakeCDP()
        hands = Contacts(cdp, 100, 100)
        hands.apply({1: (10, 10), 2: (50, 20), 3: (25, 22)})
        hands.apply({1: (11, 10), 3: (25, 22), 4: (35, 10)})
        hands.apply(hands.active.copy())
        hands.cancel()
        hands.cancel()
        self.assertEqual([(kind, ids) for _, kind, ids in cdp.calls], [
            ("touchStart", [1, 2, 3]), ("touchEnd", [2]), ("touchMove", [1]),
            ("touchStart", [4]), ("touchCancel", []),
        ])
        self.assertEqual(hands.active, {})

    def test_validate_before_dispatch(self):
        cdp = FakeCDP()
        h = Contacts(cdp, 100, 100)
        h.apply({1: (2, 3)})
        for target in ({-1: (2, 2)}, {10: (2, 2)}, {2: (100, 0)},
                       {3: (4, float("nan"))}, {3: (0, -1)}):
            with self.assertRaises(ValueError):
                h.apply(target)
        self.assertEqual(len(cdp.calls), 1)
        self.assertEqual(h.active, {1: (2, 3)})


class BrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser, cls.engine = launch(cls.pw)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def surface(self, name):
        s = Surface(self.browser, name)
        self.addCleanup(s.close)
        return s

    def test_browser_receives_four_stable_ids(self):
        s = self.surface("touch")
        self.assertEqual(len(list(touch(s))), len(list(frames())))
        self.assertEqual(s.page.evaluate("probe().count"), 0)
        self.assertEqual(s.page.evaluate("probe().maxCount"), 4)

    def test_cancel_reaches_application(self):
        s = self.surface("touch")
        s.hands.apply({1: (235, 362), 2: (725, 362)})
        s.hands.cancel()
        self.assertEqual(s.page.evaluate("probe().cancelled"), 2)
        self.assertEqual(s.page.evaluate("probe().count"), 0)

    def test_independent_text_and_pointer_streams(self):
        a, b = self.surface("desk"), self.surface("desk")
        b.page.locator("#note").focus()
        for step in desk(a):
            if step.step == 1:
                b.page.keyboard.type("b")
        self.assertEqual(a.page.evaluate("receipt.priority"), "高")
        self.assertIsNone(b.page.evaluate("window.receipt"))
        self.assertEqual(b.page.locator("#note").input_value(), "b" * (10 + len(NOTE)))
        self.assertEqual(b.page.evaluate("document.activeElement.id"), "note")
