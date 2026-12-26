"""In-memory routing for voice events and typed commands. No device or model I/O.

The caller supplies the current task epoch and performs authorization again
before dispatch. A recognized intent is a proposal, never an action receipt.
Use numbered turns for asynchronous transcripts. Untagged events are for an
ordered, single-stream transport only.
"""
import re
import threading
import unicodedata


# Match complete utterances. A keyword in a question, quotation, negation or
# compound instruction must not accidentally dispatch part of that instruction.
_WORDS = {
    "start_touch": (
        "开始四指测试|启动四指测试|四指测试|测试四指操作|开始多指测试|测试多指控制|"
        "跑四指测试|运行四指测试|跑四指测试,先别提交报告|跑四指测试先别提交报告|"
        "start touch|start touch test|start four finger test|"
        "start four-finger test|run the four-finger test|run four finger test"
    ),
    "start_desk": (
        "开始工单任务|开始填写工单|分派工单|填写工单|启动键鼠测试|开始键鼠测试|"
        "开始处理工单|运行工单任务|start desk|start desk task|start desk test|"
        "start ticket task|fill out the ticket|start keyboard and mouse test"
    ),
    "start": "开始|开始任务|启动任务|开始吧|再来一次|重新运行|再跑一遍|start|start task|start the task|run again|restart",
    "pause": "暂停|暂停一下|暂停任务|先暂停|等一下|等一等|pause|pause task|pause the task|hold on",
    "resume": "继续|继续任务|继续执行|继续吧|恢复任务|resume|continue|resume task|resume the task",
    "stop": "停止|停止任务|停止操作|停止执行|结束任务|停下来|立即停止|stop|stop task|stop the task|stop now",
    "half_speed": (
        "慢一点|慢一半|速度减半|调到半速|改成半速|减到半速|半速运行|改成原来一半|"
        "改成原来的一半|慢一点,改成原来一半|慢一点,改成原来的一半|"
        "慢一半,只重测第三指|慢一半只重测第三指|慢一半,再测这个|慢一半再测这个|慢一半再试|"
        "half speed|slow down|slow down to half speed|set speed to half|halve the speed"
    ),
    "status": (
        "进度|进度怎么样|现在到哪了|现在到哪一步了|现在到哪儿了|现在进度怎么样|"
        "跑到哪了|等等,跑到哪了|等等跑到哪了|查看进度|完成了吗|现在什么状态|现在怎么样|你在做什么|任务进度|"
        "status|progress|show progress|task status|what's the status|how far along are you|are you done"
    ),
    "evidence": (
        "证据|查看证据|显示证据|查看回执|第三指抬起时左摇杆断了吗|左摇杆断了吗|"
        "刚才第三指抬起来的时候,左摇杆断了吗|刚才第三指抬起来的时候左摇杆断了吗|"
        "松开第三指时,左摇杆断了吗|松开第三指时左摇杆断了吗|第三指松开时左摇杆断了吗|"
        "移动速度有没有归零|移动有中断吗|刚才断了吗|第三指松开时,移动有中断吗|第三指松开时移动有中断吗|"
        "evidence|show evidence|show the evidence|show me the evidence|did the left joystick disconnect"
    ),
    "takeover": "接管|接管任务|我要接管|我来接管|我来操作|人工接管|take over|take control|let me take over",
    "return_agent": (
        "交还|交还控制权|交还给智能体|交还给agent|交还agent|交给agent|让agent继续|"
        "还给agent|return to agent|return to the agent|give control back to the agent|hand back to agent"
    ),
    "help": "帮助|你能做什么|怎么用|有哪些任务|有哪些指令|help|what can you do|list commands",
    "disconnect": "关闭语音|结束对话|断开语音|结束语音|关闭麦克风|disconnect|disconnect voice|turn off the microphone|stop listening",
}

_REPLIES = {
    "start_touch": "请求开始四指测试。",
    "start_desk": "请求开始工单任务。",
    "start": "请求运行当前任务。",
    "pause": "请求暂停任务。",
    "resume": "请求继续任务。",
    "stop": "请求停止当前任务。",
    "half_speed": "请求将运行速度设为半速。",
    "status": "正在查询任务进度。",
    "evidence": "正在查询操作回执。",
    "takeover": "请求由你接管操作。",
    "return_agent": "请求将控制权交还给 Agent。",
    "help": "可以说“开始四指测试”“现在到哪了”“暂停一下”“继续任务”或“停止任务”。",
    "disconnect": "请求关闭语音，任务状态保持不变。",
}

_INTENTS = {word: intent for intent, words in _WORDS.items() for word in words.split("|")}
_READ_ONLY = {"status", "evidence", "help"}
_UNCLEAR = "指令不明确。请一次只说一个操作，或输入“帮助”。"
_STOP_QUESTIONS = (
    "停止以后还能恢复吗", "停止以后能恢复吗", "停止后还能恢复吗",
    "如果我说停止会怎么样", "停止以后……还能恢复吗", "can i resume after stopping",
)


def windows_phrases() -> list[str]:
    """Whole Mandarin phrases for the constrained Windows recognition backend."""
    return sorted(word for word in (*_INTENTS, *_STOP_QUESTIONS)
                  if re.fullmatch(r"[\u4e00-\u9fff]+", word))


def _result(reply="", intent="none", *, ok=True, **metadata):
    return {"ok": ok, "intent": intent, "reply": reply, **metadata}


def parse_text(text: str) -> dict:
    """Return an allowlisted proposal without retaining or echoing input."""
    if not isinstance(text, str) or len(text) > 512:
        return _result(_UNCLEAR, ok=False)
    phrase = unicodedata.normalize("NFKC", text).casefold().replace("’", "'")
    phrase = " ".join(phrase.split())
    question = "?" in phrase
    phrase = phrase.rstrip(".。!?").strip()
    # Transcription often inserts spaces around Chinese words and "Agent".
    if re.search(r"[\u4e00-\u9fff]", phrase):
        phrase = phrase.replace(" ", "")
    phrase = re.sub(r"^(?:请帮我|麻烦帮我|请|帮我|麻烦|please\b)[, ]*", "", phrase)
    if phrase in _STOP_QUESTIONS or phrase.replace("......", "……") in _STOP_QUESTIONS:
        return _result("停止会结束本轮。暂停会释放输入，继续时从内置场景起点重建。", "help")
    intent = _INTENTS.get(phrase)
    if intent is None or (question and intent not in _READ_ONLY):
        return _result(_UNCLEAR, ok=False)
    if intent == "evidence" and phrase not in ("证据", "查看证据", "显示证据", "查看回执",
                                                "evidence", "show evidence", "show the evidence",
                                                "show me the evidence"):
        return _result(_REPLIES[intent], intent, topic="touch")
    return _result(_REPLIES[intent], intent)


class Conversation:
    """One microphone owner and one active utterance per conversation."""

    def __init__(self):
        self._lock = threading.RLock()
        self._owner = None
        self._epoch = None
        self._turn = None
        self._sequence = 0
        self._recording = False
        self._playing = False

    def snapshot(self) -> dict:
        """Export indicators only. No window IDs, audio or utterances."""
        with self._lock:
            return {
                "connected": self._owner is not None,
                "listening": self._owner is not None,
                "recording": self._recording,
                "playing": self._playing,
                "turn": self._turn,
            }

    def disconnect(self, view):
        """Release only the caller's microphone. Never stop the task."""
        with self._lock:
            if self._owner is None or self._owner != view:
                return _result("当前窗口未持有麦克风。", ok=False)
            self._owner = self._turn = self._epoch = None
            self._recording = self._playing = False
            return _result("语音已关闭，任务状态保持不变。")

    def feed(self, view: str, event: dict, epoch: int) -> dict:
        """Route one event. A final consumes its turn even if unclear."""
        if (not isinstance(view, str) or not view.strip() or len(view) > 256
                or not isinstance(event, dict) or type(epoch) is not int or epoch < 0):
            return _result("无效的语音事件。", ok=False)
        kind = event.get("type")
        if kind not in ("open", "close", "begin", "partial", "final", "play", "end_play"):
            return _result("未知的语音事件。", ok=False)
        with self._lock:
            if kind == "close":
                return self.disconnect(view)
            if self._owner is None and kind == "open":
                self._owner, self._epoch = view, epoch
            if self._owner != view:
                message = "请先开启语音。" if self._owner is None else "另一窗口正在听，请先在那里关闭语音。"
                return _result(message, ok=False)
            if epoch < self._epoch:
                return _result("任务已更新，旧指令已忽略。", ok=False)
            if epoch != self._epoch:
                self._epoch = epoch
                self._recording = self._playing = False
                if kind not in ("open", "begin"):
                    return _result("任务已更新，请重新说一次。", ok=False)
            if kind == "open":
                return _result("语音已开启。", turn=self._turn)

            turn = event.get("turn", self._sequence + 1 if kind == "begin" else self._turn)
            if "turn" in event and (type(turn) is not int or turn < 0):
                return _result("无效的对话轮次。", ok=False)
            if kind == "begin":
                if self._turn is not None and turn <= self._turn:
                    return _result("已忽略重复或过期的轮次。", ok=False)
                interrupted = self._playing
                self._playing, self._recording = False, True
                self._turn, self._sequence = turn, max(turn, self._sequence)
                return _result(turn=turn, interrupted=interrupted)

            if turn != self._turn:
                return _result("该轮对话已过期。", ok=False)
            if kind in ("play", "end_play"):
                if self._recording:
                    return _result("正在收音，已忽略播报。", ok=False)
                self._playing = kind == "play"
                return _result(turn=turn)
            if not self._recording:
                return _result("没有正在等待的语句。", ok=False)
            text = event.get("text")
            if kind == "partial":
                if not isinstance(text, str) or len(text) > 512:
                    return _result(_UNCLEAR, ok=False)
                return _result(turn=turn)

            self._recording = False
            confidence = event.get("confidence")
            if type(confidence) not in (int, float) or not .70 <= confidence <= 1:
                return _result("没听清，请再说一次。", ok=False, turn=turn)
            result = parse_text(text)
            if result["intent"] == "disconnect":
                result["reply"] = self.disconnect(view)["reply"]
            result["turn"] = turn
            return result
