package dev.opendex.input

import kotlin.math.min

/** Values carried in a complete frame. Positions are in 960 by 600 logical units. */
data class Contact(val id: Int, val x: Double, val y: Double, val pointer: Long)
data class TouchFrame(val epoch: Long, val seq: Long, val active: List<Contact>)

enum class Phase { DOWN, MOVE, UP, CANCEL }

/** x/y are in the game viewport's local unit system, with a top-left origin. */
data class GameTouch(
    val phase: Phase, val id: Int, val pointer: Long, val x: Double, val y: Double
)

enum class InputStatus {
    READY, APPLIED, PAUSED, DISCONNECTED, CANCELLED, EXPIRED,
    INACTIVE, BUSY, INVALID_EPOCH, EPOCH_MISMATCH, INVALID_CLOCK,
    OLD_SEQUENCE, SEQUENCE_GAP, INVALID_FRAME, INVALID_JSON, CONTACT_LIMIT
}

/** Apply all events, including CANCEL on errors, before the next game update. */
data class InputBatch internal constructor(
    val status: InputStatus, val epoch: Long, val lastAppliedSeq: Long,
    val events: List<GameTouch> = emptyList()
)

/** Aspect-fit conversion within a game content rectangle, excluding any insets. */
class GameViewport(
    width: Double, height: Double, left: Double = 0.0, top: Double = 0.0
) {
    private val scale = min(width / 960.0, height / 600.0)
    private val x0 = left + (width - 960.0 * scale) / 2.0
    private val y0 = top + (height - 600.0 * scale) / 2.0

    init {
        require(width.isFinite() && height.isFinite() && scale > 0.0)
        require(left.isFinite() && top.isFinite())
        require((left + width).isFinite() && (top + height).isFinite())
    }

    internal fun event(p: Contact, phase: Phase) = GameTouch(
        phase, p.id, p.pointer, x0 + p.x * scale, y0 + p.y * scale
    )
}

/**
 * One owner, one immutable viewport. Call on the game's serial update queue.
 * No system input, threads, clock access, storage or transport.
 */
class OpenDexInput(
    private val viewport: GameViewport,
    private val leaseMs: Long = 1000L,
    val maxContacts: Int = 10
) {
    companion object {
        const val MAX_WIRE_INTEGER = 9_007_199_254_740_991L
        private const val MAX_LIFETIMES = 65536
    }

    init {
        require(leaseMs > 0L)
        require(maxContacts in 1..10)
    }

    private var epoch = -1L
    private var seq = 0L
    private var live = false
    private var renewedAt = 0L
    private var observedAt = 0L
    private val seen = mutableSetOf<Long>()
    private var held: Map<Int, Contact> = emptyMap()
    val activeCount: Int get() = held.size
    val isActive: Boolean get() = live

    private fun batch(status: InputStatus, events: List<GameTouch> = emptyList()) =
        InputBatch(status, epoch, seq, events)

    /** Only the trusted owner can authorize a new generation. Never call from JSON. */
    fun begin(newEpoch: Long, nowMs: Long): InputBatch {
        if (newEpoch !in 1L..MAX_WIRE_INTEGER || newEpoch <= epoch) {
            return batch(InputStatus.INVALID_EPOCH)
        }
        if (live) return batch(InputStatus.BUSY)
        if (nowMs < 0L) return batch(InputStatus.INVALID_CLOCK)
        epoch = newEpoch
        seq = 0L
        renewedAt = nowMs
        observedAt = nowMs
        live = true
        return batch(InputStatus.READY)
    }

    private fun rejectOwner(ownerEpoch: Long): InputBatch? = when {
        !live -> batch(InputStatus.INACTIVE)
        ownerEpoch != epoch -> batch(InputStatus.EPOCH_MISMATCH)
        else -> null
    }

    private fun revoke(why: InputStatus): InputBatch {
        val events = held.values.sortedBy { it.id }.map { viewport.event(it, Phase.CANCEL) }
        live = false
        held = emptyMap()
        seen.clear()
        return batch(why, events)
    }

    fun pause(ownerEpoch: Long) = rejectOwner(ownerEpoch) ?: revoke(InputStatus.PAUSED)
    fun disconnect(ownerEpoch: Long) = rejectOwner(ownerEpoch) ?: revoke(InputStatus.DISCONNECTED)
    fun cancel(ownerEpoch: Long) = rejectOwner(ownerEpoch) ?: revoke(InputStatus.CANCELLED)

    /** Call even when no frames arrive, using the same local monotonic clock as begin. */
    fun poll(ownerEpoch: Long, nowMs: Long): InputBatch {
        rejectOwner(ownerEpoch)?.let { return it }
        if (nowMs < observedAt) return revoke(InputStatus.INVALID_CLOCK)
        observedAt = nowMs
        if (nowMs - renewedAt >= leaseMs) return revoke(InputStatus.EXPIRED)
        return batch(InputStatus.READY)
    }

    /** Only an explicit local authorization heartbeat may renew the lease. */
    fun renew(ownerEpoch: Long, nowMs: Long): InputBatch {
        val result = poll(ownerEpoch, nowMs)
        if (result.status == InputStatus.READY) renewedAt = nowMs
        return result
    }

    internal fun invalidJson(ownerEpoch: Long): InputBatch =
        rejectOwner(ownerEpoch) ?: revoke(InputStatus.INVALID_JSON)

    /** deadlineMs is a local monotonic deadline assigned by the trusted scheduler. */
    fun consume(frame: TouchFrame, nowMs: Long, deadlineMs: Long? = null): InputBatch {
        val gate = poll(frame.epoch, nowMs)
        if (gate.status != InputStatus.READY) return gate
        if (frame.seq !in 1L..MAX_WIRE_INTEGER) return revoke(InputStatus.INVALID_FRAME)
        if (frame.seq <= seq) return batch(InputStatus.OLD_SEQUENCE)
        if (deadlineMs != null && nowMs >= deadlineMs) return revoke(InputStatus.EXPIRED)
        if (frame.seq != seq + 1L) return revoke(InputStatus.SEQUENCE_GAP)
        if (frame.active.size > 10) return revoke(InputStatus.INVALID_FRAME)
        if (frame.active.size > maxContacts) return revoke(InputStatus.CONTACT_LIMIT)

        // Validate the whole snapshot before committing any normal events.
        val next = mutableMapOf<Int, Contact>()
        val identifiers = mutableSetOf<Long>()
        for (p in frame.active) {
            val previous = held[p.id]
            if (p.id !in 1..10 || p.pointer !in 0L..MAX_WIRE_INTEGER ||
                !p.x.isFinite() || !p.y.isFinite() ||
                p.x < 0 || p.x >= 960 || p.y < 0 || p.y >= 600 ||
                next.containsKey(p.id) || !identifiers.add(p.pointer) ||
                (previous != null && previous.pointer != p.pointer) ||
                (previous == null && p.pointer in seen)) {
                return revoke(InputStatus.INVALID_FRAME)
            }
            next[p.id] = p
        }
        if (seen.size + next.keys.count { it !in held } > MAX_LIFETIMES) {
            return revoke(InputStatus.CONTACT_LIMIT)
        }

        val events = mutableListOf<GameTouch>()
        for (id in 1..10) {
            val old = held[id] ?: continue
            if (id !in next) events.add(viewport.event(old, Phase.UP))
        }
        for (id in 1..10) {
            val old = held[id] ?: continue
            val p = next[id] ?: continue
            if (p.x != old.x || p.y != old.y) events.add(viewport.event(p, Phase.MOVE))
        }
        for (id in 1..10) {
            val p = next[id] ?: continue
            if (id !in held) events.add(viewport.event(p, Phase.DOWN))
        }
        held = next
        seen.addAll(identifiers)
        seq = frame.seq
        return batch(InputStatus.APPLIED, events)
    }
}
