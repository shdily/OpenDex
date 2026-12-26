# OpenDex 社区招募文案

[项目首页](../README.md) · [单页邀请函](invitation.html) · [参与指南](../CONTRIBUTING.md)

## 开发者社区长帖

### 当 Agent 在点「保存」，我的鼠标该放哪儿？

用过能操作电脑的 Agent，你可能遇到过这个尴尬时刻。它刚把鼠标挪到按钮上，你顺手切回编辑器，两边的工作一起乱了。

我在做 **OpenDex**。我想让你可以放心继续写代码，把另一份工作交给一个有独立输入环境的 Agent。进度留在小窗里，想知道结果就开口问，想接手就自己来。

第一版选了两个很不一样的任务。

一个很普通，填一张工单。把优先级改成高，写好复现记录，勾选测试组。点完保存，还要回头读一遍页面实际保存了什么。

另一个只有 **1.6 秒**。两根手指移动和瞄准，另外两根按住蓄力和闪避。到第 1 秒，只松开蓄力。

这时我想问 Agent 一句。

> 刚才第三指抬起来的时候，左摇杆断了吗？

这个问题难在两张截图可能看起来完全正常。哪怕左摇杆在中间断开又重新按下，最后留下的也还是三个触点。要答得准，就得去看页面收到的每一次按下和抬起。如果还想知道角色有没有停，就得请游戏引擎一起给出证据。

**我们想找第一批愿意把这些细节做对的人。**

- 做 Agent 框架的朋友，来接一次用户能随时叫停的任务。
- 做游戏或移动端的朋友，来帮我们分清手指断触、摇杆归零和角色停步。
- 做语音、产品或交互的朋友，来想想「先别停」和「停了还能继续吗」应该怎么处理。
- 如果你只是被 Agent 抢过一次鼠标，也欢迎把经过写下来。我们想把这些经历变成下一批验收场景。

OpenDex 正在筹备开源。0.2 Alpha 源码包含独立浏览器里的两个内置场景、离线中文短句、Python 接口和 Android、iOS 应用内输入库。这一版尚未编译或实测，暂未接入真实网站、第三方游戏或原生桌面应用。

**想加入，直接在这条消息下回复你最想解决的一个问题。** 愿意一起做的话，再带上你熟悉的平台或工具。第一份贡献可以只有三句话。

## 开发者群短帖

你有没有为了让 Agent 干活，先把自己的鼠标让给它？

我在做 **OpenDex**，给 Agent 一个独立浏览器，把进度放进小窗。你可以用中文短句追问、接管或叫停。最有意思的例子是四指操作，松开第三指后，怎么证明另外三指没断过？

项目正在筹备开源，已有 Python、Kotlin 和 Swift 初版源码，尚未实测。想找做 Agent、语音、游戏输入和跨平台工具的朋友一起打磨。**直接回复你最想解决的一个问题，或者讲讲 Agent 上次怎么打断了你的工作。**

## English community post

### Why should your agent get the only mouse?

I’m building **OpenDex** so you can keep working while an agent clicks and types in a separate browser. A small panel shows progress and lets you take over. You can also ask a question or stop a task with a short Mandarin command.

One of our first challenges lasts just 1.6 seconds. Hold two virtual joysticks and two buttons, then lift only the third finger. Did the left joystick lose contact for a single frame? Two screenshots can miss it. The page’s pointer events can tell us more. To find out whether the character actually stopped, we need the game engine’s help.

We’re looking for early contributors who work on agent tools, speech interfaces, accessibility, or game input. The alpha source includes two local browser scenarios, a Python client, and in-app Kotlin and Swift input libraries. This version hasn’t been built or tested yet. We’re preparing for an open-source release.

**Reply with one moment when you had to take the mouse back from an agent.** Tell us what you were doing and what you wish the agent had done instead. That’s enough to start a conversation.
