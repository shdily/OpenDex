"""No physical audio input: replace getUserMedia before loading the view."""
import os
from pathlib import Path
import sys
import threading
import unittest

if os.environ.get("OPENDEX_ENABLE_DEVICE_TESTS") != "1":
    raise unittest.SkipTest("Voice integration requires explicit opt-in")

from playwright.sync_api import sync_playwright

from opendex.browser import launch
from opendex.dialogue import recognize, reply
from opendex.runtime import Runtime
from opendex.server import LocalServer
from opendex.speech import Speech


class DialogTests(unittest.TestCase):
    def test_low_confidence_and_unknown_audio(self):
        self.assertEqual(recognize("开始四指测试", .4), "")
        self.assertEqual(recognize("删除文件", .99), "")
        self.assertEqual(recognize("暂 停 一 下", .9), "暂停一下")
        self.assertNotIn("accepted", reply(None, "不要开始四指测试", 5))


# Never use real devices in tests. A Web Audio destination provides a virtual stream.
FAKE_AUDIO = """
let fakeContext, fakeSource;
Object.defineProperty(navigator.mediaDevices, 'getUserMedia', {value:async()=>{
  window.called=(window.called||0)+1;
  fakeContext=new AudioContext({sampleRate:16000});
  await fakeContext.resume();
  fakeSource=fakeContext.createMediaStreamDestination();
  window.track=fakeSource.stream.getAudioTracks()[0];
  return fakeSource.stream;
}});
window.say=async wav=>{
  const bytes=Uint8Array.from(atob(wav),c=>c.charCodeAt(0));
  const buffer=await fakeContext.decodeAudioData(bytes.buffer);
  const source=fakeContext.createBufferSource();
  source.buffer=buffer;
  source.connect(fakeSource);source.start();
};
"""


class InterfaceTests(unittest.TestCase):
    def setUp(self):
        runtime = Runtime(pace=1)
        self.server = LocalServer(runtime)
        self.addCleanup(runtime.close)
        self.addCleanup(self.server.server_close)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)
        pw = sync_playwright().start()
        self.addCleanup(pw.stop)
        self.browser, _ = launch(pw)
        self.addCleanup(self.browser.close)
        self.ctx = self.browser.new_context(viewport={"width": 1366, "height": 850})
        # Block physical device permissions even if the stub were ever to fail.
        self.ctx.grant_permissions([], origin=self.server.origin)
        self.ctx.add_init_script(FAKE_AUDIO)
        self.page = self.ctx.new_page()
        self.page.set_default_timeout(12000)
        self.page.goto(self.server.entry)
        self.page.locator("body[data-phase=ready] #frame").wait_for()
        self.assertFalse(self.page.evaluate("!!window.called"))
        self.assertTrue(self.page.evaluate("!!window.say"))

    def text(self, msg):
        self.page.locator("#utterance").fill(msg)
        self.page.locator("#utterance").press("Enter")

    def test_text_dialogue(self):
        r = self.server.runtime
        initial = r.epoch
        self.text("开始四指测试")
        self.page.locator("body[data-phase=running] #task", has_text="四指").wait_for()
        self.assertNotIn("accepted", reply(r, "停止任务", initial))
        self.assertNotIn("accepted", reply(r, "开始填写工单", r.epoch))
        self.text("暂停一下")
        self.page.locator("body[data-phase=paused]").wait_for()
        self.text("现在到哪了？")
        self.page.locator("#answer", has_text="进度百分之").wait_for()
        self.text("继续吧")
        self.page.locator("body[data-phase=running]").wait_for()
        self.text("停止任务")
        self.page.locator("body[data-phase=stopped]").wait_for()
        self.assertFalse(self.page.evaluate("!!window.called"))

    @unittest.skipUnless(sys.platform == "win32" and os.getenv("OPENDEX_TEST_SPEECH"),
                         "opt-in test with Windows zh-CN speech components")
    def test_synthetic_conversation(self):
        p = self.page
        errors = []
        p.on("pageerror", lambda e: errors.append(str(e)))
        synth = Speech()
        self.addCleanup(synth.close)
        p.locator("#continuous").check()
        p.locator("#talk").click()
        p.locator("#micState", has_text="正在听").wait_for()
        self.assertEqual(p.evaluate("window.called"), 1)

        def say(words):
            audio = synth.call("speak", text=words)
            p.evaluate("wav=>window.say(wav)", audio["wav"])

        say("开始四指测试")
        p.locator("body[data-phase=running] #task", has_text="四指").wait_for()
        p.locator("#micState", has_text="正在听").wait_for()
        say("暂停一下")
        p.locator("#micState", has_text="收音中").wait_for()
        p.locator("body[data-phase=paused]").wait_for()
        say("现在到哪了")
        p.locator("#answer", has_text="进度百分之").wait_for()
        if os.getenv("OPENDEX_SHOTS"):
            out = Path(os.environ["OPENDEX_SHOTS"])
            out.mkdir(parents=True,exist_ok=True)
            p.screenshot(path=out / "voice.png",full_page=True)
        say("继续任务")
        p.locator("body[data-phase=running]").wait_for()
        say("停止任务")
        p.locator("body[data-phase=stopped]").wait_for()
        p.locator("#talk").click()
        self.assertEqual(p.evaluate("window.track.readyState"), "ended")
        self.assertEqual(errors, [])
