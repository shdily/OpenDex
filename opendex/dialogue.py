"""Small, explicit dialogue vocabulary. All state comes from the live session."""
import re

from .runtime import Conflict

PHRASES = {
    "desk": "开始工单任务 开始填写工单 分派工单 帮我填写工单 启动键鼠测试 开始键鼠测试 开始处理工单",
    "touch": "开始四指测试 帮我开始四指测试 测试四指操作 启动四指测试 开始多指测试 测试多指控制",
    "start": "启动任务 开始任务 开始吧 再来一次 重新运行 再跑一遍",
    "pause": "暂停一下 暂停任务 先暂停 暂停 等一下 等一等",
    "resume": "继续任务 继续执行 继续吧 继续 恢复任务",
    "stop": "停止任务 停止操作 停止执行 结束任务 停下来 立即停止",
    "status": "现在到哪了 现在到哪一步了 现在到哪儿了 进度怎么样 现在进度怎么样 查看进度 完成了吗 现在什么状态 你在做什么 任务进度",
    "next": "下一步是什么 接下来做什么 下一步呢",
    "help": "你能做什么 怎么用 有哪些任务 有哪些指令 帮助",
    "disconnect": "关闭语音 结束对话 断开语音 结束语音",
}
VOCAB = {word: intent for intent, words in PHRASES.items() for word in words.split()}
NAMES = {"desk": "工单任务", "touch": "四指测试"}
UNSURE = "没听清，请再说一次。"
HELP = "可以说，开始四指测试，开始填写工单，暂停一下，继续任务，停止任务，或者，现在到哪了。"


def recognize(text, confidence):
    text = re.sub(r"\s", "", text)
    return text if confidence >= .70 and text in VOCAB else ""


def report(state):
    name, phase = NAMES[state["scene"]], state["phase"]
    if phase in ("running", "paused"):
        action = "正在运行" if phase == "running" else "已暂停"
        step = state["steps"][max(0, state["step"])]
        return f"{name}{action}，当前是{step}，进度百分之{state['percent']}。"
    if phase == "completed":
        return name + "已完成。" + state["detail"] + "。"
    return name + {"ready": "已就绪。", "failed": "失败，请查看面板。",
                   "stopped": "已停止。", "stopping": "正在停止。", "pausing": "正在暂停。"
                   }.get(phase, "正在准备。")


def reply(runtime, text, epoch):
    word = re.sub(r"[\s，。？！,.!?]", "", text)
    intent = VOCAB.get(word)
    if not intent:
        return {"reply": UNSURE if not word else "这条指令还不支持。" + HELP}
    if intent == "disconnect":
        return {"reply": "语音已关闭。", "disconnect": True}
    if intent == "help":
        return {"reply": HELP}
    state = runtime.snapshot(after=runtime.version)
    if intent == "status":
        return {"reply": report(state)}
    if intent == "next":
        i = state["step"] + 1
        if state["phase"] in ("ready", "running", "paused") and i < len(state["steps"]):
            return {"reply": "下一步是" + state["steps"][i] + "。"}
        return {"reply": report(state)}
    scene = intent if intent in NAMES else state["scene"]
    action = "start" if intent in NAMES else intent
    try:
        runtime.command(action, epoch, scene if action == "start" else None)
    except Conflict:
        if epoch != runtime.epoch:
            return {"reply": "任务已经切换，刚才的指令已取消。"}
        if action == "start" and state["phase"] in ("running", "paused"):
            return {"reply": "还有任务在执行，请先说停止任务。"}
        return {"reply": "当前无法执行这条指令。" + report(state)}
    message = {
        "start": "正在启动" + NAMES[scene] + "。",
        "pause": "已请求暂停。", "resume": "已继续。", "stop": "正在停止任务。",
    }
    return {"reply": message[action], "accepted": action}
