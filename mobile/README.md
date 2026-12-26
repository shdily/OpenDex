# OpenDex 移动端输入库

本目录提供 Android Kotlin 源码和 iOS Swift Package，供自有应用、内部测试版本或明确授权的游戏引擎集成。两端使用相同的完整帧协议，输出给游戏自己的输入映射层。没有跨应用事件注入，没有设备连接、网络、存储、录音、录屏或后台运行权限。**仅源码静态审阅，未编译，未运行，未测试。**

## 集成范围

| 入口 | 交给应用的内容 |
| --- | --- |
| [Android 核心](android/src/main/kotlin/dev/opendex/input/OpenDexInput.kt) | 纯 Kotlin 的触点状态机、视口和事件批次 |
| [Android JSON](android/src/main/kotlin/dev/opendex/input/AndroidFrameJson.kt) | 使用 Android 自带的 JsonReader 读取一帧，接收前检查输入许可 |
| [Swift Package](ios/Package.swift) | Swift 5.9 源码，目标 iOS 13+ 与 macOS 11+。包含 [触点核心](ios/Sources/OpenDexInput/Input.swift) 和 [JSON 解析](ios/Sources/OpenDexInput/FrameJSON.swift) |

每台授权设备的每个游戏目标使用一个独立实例。上层负责认证、绑定会话和任务、传送数据、授权续租、记录引擎回执。输入库不接触系统输入队列。真实设备可用性取决于游戏是否接入这套映射，不能用本库控制未接入的第三方应用。

## 帧约定

单次传入一个完整的 JSON 对象。下面两帧属于同一个代次。第一帧同时按住四个控件，第二帧仅抬起第三指，同时移动左摇杆。示例只有接触变化，不携带手势计划或时钟。

```json
{"epoch":8,"seq":1,"active":[{"id":1,"x":235,"y":362,"pointer":21},{"id":2,"x":725,"y":362,"pointer":22},{"id":3,"x":235,"y":117,"pointer":23},{"id":4,"x":725,"y":117,"pointer":24}]}
```

```json
{"epoch":8,"seq":2,"active":[{"id":1,"x":295,"y":322,"pointer":21},{"id":2,"x":725,"y":362,"pointer":22},{"id":4,"x":725,"y":117,"pointer":24}]}
```

- 每帧最多 8,192 字节。字段名使用所示 ASCII 字面量，不接受别名、重复字段、额外字段、字符串数字、转义字段名或多个连续对象。
- `epoch` 由可信控制器指定，从正整数开始。每次新许可严格递增，`seq` 每代从 1 开始连续递增。合法整数最大为 9,007,199,254,740,991。序号、代次、角色与接触编号均使用十进制整数。
- `active` 是完整的在按集合，缺席表示正常抬起。空集合正常抬起所有手指，可能触发蓄力释放。发生暂停、停止或交接时，调用撤权方法产生取消事件，不要用空帧代替。
- `id` 为 1 至 10 的手指角色。每个角色每帧最多出现一次。`pointer` 是本代内一次持续接触的非负唯一编号，按住期间不变，松开后不可复用。同一角色重新按下要换编号。它不是设备的原生系统指针。
- 坐标使用左上角原点的 960 × 600 逻辑平面，横纵坐标分别满足 0 ≤ x < 960 和 0 ≤ y < 600。视口按较小轴比例等比居中，外部传入已扣除安全区的内容矩形，输出坐标的单位由该矩形决定。旋转、布局或缩放变化时先取消旧输入，再使用新视口和新代次。更换实例时上层仍须保留代次高水位。
- 主机若另带计划时间或传输信封，接入层负责调度，仅把完整帧对象交给这里的解析器。不要用帧内数据或播放时间给自己续租。

## Android 接入

将 `android/src/main/kotlin` 作为自有应用模块的源目录，或将其下的 `dev/opendex/input` 包引入已有 Kotlin 模块。JSON 扩展依赖 Android 平台类型。无须增加 Android 权限。以下片段以游戏线程上的单个接入对象说明调用顺序。

```kotlin
import android.os.SystemClock
import dev.opendex.input.*

class GameInputAdapter(
    bounds: GameViewport,
    private val deliver: (GameTouch) -> Unit
) {
    private val driver = OpenDexInput(bounds, maxContacts = 4)
    private var owner = -1L
    private fun apply(batch: InputBatch): InputStatus {
        // 包括失败和超时携带的 CANCEL，按批次原序交给游戏。
        batch.events.forEach(deliver)
        return batch.status
    }

    fun authorize(epoch: Long): InputStatus {
        val result = driver.begin(epoch, SystemClock.elapsedRealtime())
        if (result.status == InputStatus.READY) owner = epoch
        return apply(result)
    }

    fun receive(frame: String, sourceEpoch: Long, deadlineMs: Long): InputBatch {
        val batch = driver.consumeJson(frame, sourceEpoch, SystemClock.elapsedRealtime(), deadlineMs)
        apply(batch)
        return batch
    }

    fun update() = apply(driver.poll(owner, SystemClock.elapsedRealtime()))
    fun heartbeat(epoch: Long) = apply(driver.renew(epoch, SystemClock.elapsedRealtime()))
    fun backgrounded() = apply(driver.pause(owner))
    fun disconnected() = apply(driver.disconnect(owner))
    fun stop() = apply(driver.cancel(owner))
}
```

## iOS 接入

在 Xcode 中添加本地包 `mobile/ios`，将产品 `OpenDexInput` 链接到自有游戏目标。下例的 `now` 由游戏提供本地单调毫秒时钟。内容矩形可使用游戏视图内的点坐标。仅将生成的事件交给游戏逻辑，不构造系统 UITouch。

```swift
import OpenDexInput

final class GameInputAdapter {
    private let driver: OpenDexInput
    private let now: () -> Int64
    private let deliver: (GameTouch) -> Void
    private var owner: Int64 = -1

    init?(bounds: GameViewport, now: @escaping () -> Int64,
          deliver: @escaping (GameTouch) -> Void) {
        guard let input = OpenDexInput(viewport: bounds, maxContacts: 4) else { return nil }
        self.driver = input
        self.now = now
        self.deliver = deliver
    }

    private func apply(_ batch: InputBatch) -> InputStatus {
        batch.events.forEach(deliver)
        return batch.status
    }

    func authorize(_ epoch: Int64) -> InputStatus {
        let result = driver.begin(newEpoch: epoch, nowMs: now())
        if result.status == .ready { owner = epoch }
        return apply(result)
    }

    func receive(_ json: String, sourceEpoch: Int64, deadlineMs: Int64) -> InputBatch {
        let batch = driver.consumeJSON(json, ownerEpoch: sourceEpoch, nowMs: now(), deadlineMs: deadlineMs)
        _ = apply(batch)
        return batch
    }
    func update() -> InputStatus { apply(driver.poll(ownerEpoch: owner, nowMs: now())) }
    func heartbeat(_ epoch: Int64) -> InputStatus {
        apply(driver.renew(ownerEpoch: epoch, nowMs: now()))
    }
    func backgrounded() -> InputStatus { apply(driver.pause(ownerEpoch: owner)) }
    func disconnected() -> InputStatus { apply(driver.disconnect(ownerEpoch: owner)) }
    func stop() -> InputStatus { apply(driver.cancel(ownerEpoch: owner)) }
}
```

## 与 Python 调度器对接

[GameDriver](../opendex/game.py) 由宿主在工作线程调用。每个 `Endpoint` 只绑定一个经授权的游戏。应用自己提供传输、时钟转换和游戏回执。不要把解析帧的函数直接作为 `deliver`。

1. `begin` 在游戏线程调用授权方法。仅当本代获得 READY 且目标仍符合授权时返回真。随后 `renew` 才能续租。每次调用都要检查来源代次，延迟到达的旧会话消息不能改用当前代次。
2. `deliver` 将完整帧和源会话绑定的 `sourceEpoch` 送到游戏队列。调度器使用 Python 单调时钟的绝对秒数。游戏端 `deadlineMs` 使用游戏本机单调毫秒。跨进程或设备需要扣除传输、排队和时钟不确定性。不能直接传递另一设备的时钟值。无法确定剩余时间时拒绝并取消。只在游戏队列准备消费时读 `nowMs`，游戏应用事件前也要检查截止时间。省略可选的 `deadlineMs` 只适用于没有逐帧时限的本地调用。
3. 只有批次状态为 APPLIED 且游戏实际消费了所有事件，才能置 `accepted=True`。将 `batch.epoch` 和 `batch.lastAppliedSeq` 对应到 `Receipt.epoch` 和 `Receipt.seq`。`Receipt.active` 取游戏实际仍按住的角色编号集合，转成 Python 的 `frozenset[int]`。观察不到时报告失败，不能复制请求充当回执。
4. 仅在引擎事件记录证明第三指释放时其余三指连续、两个摇杆之后继续移动时，才设置 `retained_verified=True`。检测到中断返回假。没有证据保留 `None`。接触连续也不能推断角色移动速度。
5. `cancel` 必须以请求的代次调用 `driver.cancel`。旧代的撤权请求不得无条件调用示例里用于本地生命周期的 `stop()`。核对同代已撤权且引擎无残留后才返回真。即使收到 INACTIVE 也要核对。清理没有确认时调度器会冻结，需人工核对目标。

## 生命周期与故障

1. **授权**。显式检查目标归属和所需触点数量。将 `maxContacts` 设为游戏支持的并发量，范围 1–10。只有可信控制层可以调用 `authorize`。数据通道收到更高代次也不能自动获得授权。
2. **同步更新**。同一个串行游戏队列驱动所有方法，游戏在整个批次处理完后才更新逻辑。先按角色编号释放离开的触点，再移动保留触点，最后按下新增触点。不要把游戏回调重入输入库。
3. **看门时钟**。即使没有新数据，也在每次逻辑更新调用 `update`。示例默认租约 1,000 ms，建议每 250 ms 检查来自授权控制器的有效续租信号；缺失信号时不能自行调用 `heartbeat`。数据帧与本地更新均不续租。没有独立后台计时器，失联清理发生在下一次有效轮询、显式断联或输入检查。
4. **撤权**。游戏失焦、切入后台、切换目标或渲染队列暂停前，显式调用暂停或断开方法并消费所有取消事件。旧代次、重复或过时帧忽略；序号跳跃、同代无效帧、指针身份冲突、容量超限、时钟回退或到期使许可失效并取消仍按住的触点。每代最多 65,536 次接触。格式损坏必须绑定到正确的授权数据通道才能交给解析器，以免错误数据干扰其他会话。
5. **确认**。批次状态仅代表适配层处理结果。游戏消费完事件后，再报告引擎实际记录的触点、按钮状态与摇杆读数。若未收到确认，不能凭输入队列已空断言游戏已释放。恢复时重新观察布局并以新代次从已知起点建立按压，旧数据不得重放。
