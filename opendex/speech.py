"""Lazy Windows-only, in-memory speech bridge. Never opens an audio device."""
import base64
import io
import json
import os
import queue
import subprocess
import sys
import threading
import wave
from pathlib import Path

from .conversation import parse_text, windows_phrases


class SpeechUnavailable(RuntimeError):
    pass


def read_replies(pipe, responses):
    try:
        for line in pipe:
            responses.put(line)
    finally:
        responses.put(None)


class Speech:
    def __init__(self):
        self.lock = threading.RLock()
        self.process = None

    def _send(self, **message):
        self.process.stdin.write(json.dumps(message).encode("ascii") + b"\n")
        self.process.stdin.flush()
        line = self.responses.get(timeout=10)
        if not line:
            raise SpeechUnavailable("请检查 Windows 简体中文语音识别器和语音包")
        return json.loads(line.decode("utf-8"))

    def call(self, op, **payload):
        if sys.platform != "win32":
            raise SpeechUnavailable("本地语音需要 Windows 简体中文组件，仍可输入文字")
        with self.lock:
            try:
                if self.process is None or self.process.poll() is not None:
                    self.close()
                    script = Path(__file__).with_name("speech.ps1").read_text(encoding="utf-8")
                    # Never select a powershell.exe from the current directory.
                    system_root = Path(os.environ.get("SystemRoot", "C:/Windows"))
                    if not system_root.is_absolute():
                        raise SpeechUnavailable("无法定位本地 Windows 语音服务")
                    shell = system_root / "System32/WindowsPowerShell/v1.0/powershell.exe"
                    self.process = subprocess.Popen(
                        [str(shell), "-NoProfile", "-NonInteractive", "-Command", script],
                        stdout=subprocess.PIPE, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL,
                        creationflags=subprocess.CREATE_NO_WINDOW,
                    )
                    self.responses = queue.Queue()
                    self.reader = threading.Thread(target=read_replies,
                                                   args=(self.process.stdout, self.responses), daemon=True)
                    self.reader.start()
                    self._send(op="init", words=windows_phrases())
                if op == "init":
                    return {"ready": True}
                result = self._send(op=op, **payload)
                if op == "speak":
                    stream = io.BytesIO()
                    with wave.open(stream, "wb") as wav:
                        wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                        wav.writeframes(base64.b64decode(result["pcm"]))
                    return {"wav": base64.b64encode(stream.getvalue()).decode()}
                return result
            except (OSError, queue.Empty, ValueError, SpeechUnavailable) as exc:
                self.close()
                raise SpeechUnavailable("本地语音不可用，请检查 Windows 中文语音组件") from exc

    def transcribe(self, pcm):
        result = self.call("listen", pcm=base64.b64encode(pcm).decode())
        text, score = result.get("text", ""), result.get("confidence")
        if type(score) not in (int, float) or not .70 <= score <= 1:
            return ""
        return text if parse_text(text)["ok"] else ""

    def close(self):
        with self.lock:
            child, self.process = self.process, None
            if child is not None:
                child.stdin.close()
                try:
                    child.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
                self.reader.join(timeout=1)
                child.stdout.close()
