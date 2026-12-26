[![OpenDex · 你用你的鼠标，Agent 用它的。四个独立触点分别负责移动、瞄准、蓄力和闪避。](docs/cover.svg)](docs/invitation.html)

# OpenDex
## English overview

OpenDex is an early MIT-licensed local input prototype for computer-use agents. It explores isolated browser tasks, multi-touch plans and human oversight.

![Offline OpenDex workbench showing a four-pointer plan](docs/offline-workbench.png)

Offline illustration at 1.00s: three contacts remain after one lifts. It is not a real-device validation. Version 0.2.0a1 has been statically reviewed; builds, runtime behavior and platform compatibility remain unverified.

To try the offline illustration, download the repository and open `opendex/web/index.html` in a browser. It does not connect to the service, record audio or generate task receipts.

The source describes a local control panel and an isolated browser path with a built-in ticket lab. A shared-mode JSON Lines interface is intended for one-round authorization, status and receipts; Kotlin and Swift mobile input sources are included. These are prototype design details, not validated integrations.

In the illustration, drag the timeline from 0.40s to 1.00s to see a contact lift. Switch to half speed to compare when it happens.

[Architecture](docs/architecture.md) | [Feature guide](docs/features.md) | [Usage](docs/usage.md) | [Contributing](CONTRIBUTING.md) (guides in Chinese)

## 中文介绍

你正准备在编辑器里点「重命名」，Agent 也正准备点表单上的「保存」。如果你们共用一个光标，谁该先松手？

OpenDex 是一套给 Computer Use Agent 用的本地输入工具。它把任务放进独立浏览器，让 Agent 在自己的页面里点击、打字、同时按住多个触点。你可以把进度留在小窗里，用一句话追问结果，或者接过这一轮操作。

[离线工作台图解](opendex/web/index.html) · [功能详解](docs/features.md) · [接入自己的 Agent](docs/usage.md#共享会话) · [加入项目](CONTRIBUTING.md) · [单页邀请函](docs/invitation.html)

> **0.2.0a1 · 招募首批共建者**
>
> 当前提供两个内置场景、中文短句控制和移动端输入库源码。此版仅做静态审阅，尚未编译或运行验证。

**先看第 1 秒。** 下载仓库，直接用浏览器打开 [opendex/web/index.html](opendex/web/index.html)。把时间线从 0.40 秒拖到 1.00 秒，看看哪个触点消失了。再切到半速，找出同一个动作的新时刻。

这里展示五个计划节点。切到「键鼠工单」，可以逐步查看 Agent 要填哪些字段。离线图解无需安装依赖，不连接服务、不收音，也不生成任务回执。实际操作需要[本机面板的私有链接](docs/usage.md#桌面准备)。

## 我们为什么从四根手指做起

想象一款双摇杆游戏。左拇指控制移动，右拇指控制瞄准，两根食指分别按住蓄力和闪避。现在松开蓄力。

**假如角色停了一帧，问题出在哪儿？**

看两张截图，松手前有四个触点，松手后有三个。一切似乎正常。可如果左摇杆中途松开又按下，截图可能恰好漏掉那一瞬间。

OpenDex 的四指场景会读取页面收到的按下、移动、抬起和取消事件，逐个核对留下来的指针。于是你可以这样追问。

| 你说 | OpenDex 要核对什么 |
| --- | --- |
| 「开始四指测试」 | 两个摇杆先移动，蓄力和闪避随后加入，四个触点各有自己的编号 |
| 「刚才第三指抬起来的时候，左摇杆断了吗？」 | 找出对应的触控回执，检查其他触点是否连续、两个摇杆之后是否还有移动事件 |
| 「慢一半，只重测第三指」 | 重建完整的四指配合，把第三指的释放时刻从第 1 秒移到第 2 秒，再查同一个问题 |

在本机面板的「回执」里选「查看触点轨迹」，画面会定位到第三指抬起的那一刻。用方向键来回看，比较另外三个指针的编号。这里重绘的是页面收到的触点，想知道角色有没有停，还得读取游戏引擎记录的那一帧速度。**我们正在找愿意一起补上这段证据的游戏开发者。**

## 你还可以怎样用 OpenDex

- **边写代码，边让 Agent 处理工单。** 内置工单把优先级、复现记录和测试组保存在页面内存里。执行器逐项读回，方便你看清「点了保存」和「保存了什么」之间的差别。
- **在它回答时插句话。** 「如果我说停止会怎么样」是提问，「停止任务」才会请求停下。可以一直用文字，也可以主动开启离线中文识别和本地播报。
- **把自己的 Agent 接进来。** 共享模式下，你在面板上选定场景、授权一轮。Agent 通过标准输入输出读取进度和回执。你接管后，它要等你重新授权。

## 从你关心的地方开始

| 我想…… | 入口 | 当前范围 |
| --- | --- | --- |
| 看看后台小窗怎么用 | [桌面准备](docs/usage.md#桌面准备) | 面向 Windows、macOS、Linux 的独立浏览器路径，限内置页面 |
| 让已有的 Agent 发出第一条命令 | [Python 客户端](opendex/protocol.py) · [协议示例](docs/usage.md#管道契约) | JSON Lines、单轮授权、状态查询和动作回执 |
| 看一段四指操作是怎么排出来的 | [动作规划](opendex/motion.py) · [时间线](docs/features.md#四指动作时间线) | 常速、半速、完整触点帧和五个平台的应用内事件格式 |
| 给自己的游戏接入触控 | [Android 与 iOS 接入指南](mobile/README.md) | Kotlin 源码和 Swift Package，游戏提供传输与引擎回执 |

如果你已经有 Python 3.11 或更新版本，可以在源码目录用这条命令查看半速动作计划。它只向终端输出逐帧数据，无需浏览器、麦克风、模型或手机。

```sh
python -m opendex --frames --speed 0.5 --epoch 8
```

想看控制面板，请继续读[完整使用指南](docs/usage.md)。当前尚未接入任意网站、原生桌面应用、开放域语音模型或手机远程控制。各平台兼容性仍待验证。

## 上一次，你为什么拿回了鼠标？

也许 Agent 曾把字打进你的聊天框。也许你问了一句「停了还能继续吗」，它却真的停了。也许一个断触问题让你反复看了半小时录像。

**这些经历都可以成为 OpenDex 的下一个验收场景。** 把当时在做什么、哪一步出了错、你希望看到什么证据写成三句话，直接回复邀请你的人。愿意动手的朋友，可以从[第一份贡献清单](CONTRIBUTING.md)挑一个问题。

[功能详解](docs/features.md) · [参与指南](CONTRIBUTING.md) · [社区招募文案](docs/community-post.md)

## 设计资料

以下文档记录目标设计和历史工作。当前实现范围以[功能详解](docs/features.md)和[使用指南](docs/usage.md)为准。

- **离线阅读**　[切换五个情境，阅读九章规格](docs/review.html) · [早期语音设计稿](docs/voice-preview.png)
- **产品与交互**　[产品定义](docs/design.md) · [界面规格](docs/interaction.md) · [语音设计](docs/voice.md)
- **工程设计**　[系统架构](docs/architecture.md) · [控制协议](docs/control.md) · [多指协作](docs/motion.md)
- **验证与计划**　[验收矩阵](docs/acceptance.md) · [开发计划](docs/roadmap.md) · [0.1 原型记录](docs/validation.md)

项目已开源，采用 [MIT 许可证](LICENSE)。
