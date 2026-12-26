"""Local 16 kHz mono PCM16 recognition. No recorder, network or model installer."""
from __future__ import annotations

import base64
import json
import math
import stat
import sys
import threading
from pathlib import Path


class VoiceUnavailable(RuntimeError):
    """Sanitized message suitable for the control panel."""


def _kind(path: Path) -> int:
    # Python 3.11 on Windows can report a junction as a directory. Reject
    # reparse points as well as ordinary symlinks before descending.
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or (
        getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    ):
        raise VoiceUnavailable("本地模型目录不能包含链接或目录联接。")
    if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
        raise VoiceUnavailable("本地模型只能包含普通文件与目录。")
    return info.st_mode


def _local_model() -> Path | None:
    base = Path(__file__).resolve().parent.parent
    model = base / "models" / "zh-cn"
    for directory in (model.parent, model):
        try:
            mode = _kind(directory)
        except FileNotFoundError:
            return None
        if not stat.S_ISDIR(mode) or directory.resolve(strict=True) != directory:
            raise VoiceUnavailable("请检查项目内 models/zh-cn 目录。")
    pending = [model]
    while pending:
        for entry in pending.pop().iterdir():
            if stat.S_ISDIR(_kind(entry)):
                pending.append(entry)
    return model


def _confidence(value) -> float:
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 1:
        return 0.0
    return float(value)


def _recognize(recognizer, pcm: bytes) -> tuple[str, float]:
    # A fresh recognizer per utterance prevents transcripts crossing turns.
    # Keep every segment so that an endpoint cannot strip a leading negation.
    recognizer.SetWords(True)
    chunks = []
    for start in range(0, len(pcm), 4000):
        if recognizer.AcceptWaveform(pcm[start:start + 4000]):
            chunks.append(json.loads(recognizer.Result()))
    chunks.append(json.loads(recognizer.FinalResult()))
    phrases = []
    confidence = 1.0
    for chunk in chunks:
        text = chunk.get("text", "").strip()
        if not text:
            continue
        words = chunk.get("result")
        if not words:
            return "", 0.0
        phrases.append(text)
        for word in words:
            confidence = min(confidence, _confidence(word.get("conf")))
    return (" ".join(phrases), confidence) if phrases else ("", 0.0)


class OfflineVoice:
    """One recognizer backend per service, serialized across active views."""

    def __init__(self):
        self._lock = threading.RLock()
        self._model = self._recognizer = self._windows = None
        self._engine = ""

    def warmup(self) -> str:
        with self._lock:
            if self._engine:
                return self._engine
            try:
                path = _local_model()
                if path is not None:
                    try:
                        from vosk import KaldiRecognizer, Model, SetLogLevel
                    except ImportError:
                        raise VoiceUnavailable("请安装可选的本地 Vosk 依赖，或使用文字指令。") from None
                    SetLogLevel(-1)
                    # Passing a path explicitly avoids Vosk's model-name and
                    # language lookup paths, which can download resources.
                    self._model = Model(model_path=str(path))
                    self._recognizer = KaldiRecognizer
                    self._engine = "Vosk · zh-CN"
                elif sys.platform == "win32":
                    from .speech import Speech
                    self._windows = Speech()
                    self._windows.call("init")
                    self._engine = "Windows · zh-CN"
                else:
                    raise VoiceUnavailable("未找到 models/zh-cn 离线模型，可继续使用文字指令。")
                return self._engine
            except VoiceUnavailable:
                self.close()
                raise
            except Exception:
                self.close()
                raise VoiceUnavailable("本机语音初始化失败，请检查离线模型或中文语音组件。") from None

    def hear(self, pcm: bytes) -> tuple[str, float]:
        if type(pcm) is not bytes or len(pcm) % 2 or not 3200 <= len(pcm) <= 224000:
            raise VoiceUnavailable("需要 0.1 至 7 秒的单声道 16 kHz PCM16 音频。")
        with self._lock:
            self.warmup()
            try:
                if self._windows is not None:
                    result = self._windows.call("listen", pcm=base64.b64encode(pcm).decode("ascii"))
                    text = result.get("text", "").strip()
                    confidence = _confidence(result.get("confidence"))
                else:
                    text, confidence = _recognize(self._recognizer(self._model, 16000), pcm)
                if not text or len(text) > 512:
                    return "", 0.0
                return text, confidence
            except Exception:
                self.close()
                raise VoiceUnavailable("本地识别失败，未执行语音请求。") from None

    def close(self) -> None:
        with self._lock:
            windows = self._windows
            self._windows = self._model = self._recognizer = None
            self._engine = ""
            if windows is not None:
                try:
                    windows.close()
                except Exception:
                    raise VoiceUnavailable("本地语音服务关闭未确认。") from None
