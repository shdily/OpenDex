/// A complete snapshot, using logical coordinates in [0,960) × [0,600).
public struct Contact: Equatable, Sendable {
    public let id: Int
    public let x, y: Double
    public let pointer: Int64

    public init(id: Int, x: Double, y: Double, pointer: Int64) {
        self.id = id
        self.x = x
        self.y = y
        self.pointer = pointer
    }
}

public struct TouchFrame: Sendable {
    public let epoch, seq: Int64
    public let active: [Contact]

    public init(epoch: Int64, seq: Int64, active: [Contact]) {
        self.epoch = epoch
        self.seq = seq
        self.active = active
    }
}

public enum Phase: Equatable, Sendable {
    case down, move, up, cancel
}

/// Apply the complete batch to the game's own input map before a game update.
public struct GameTouch: Sendable {
    public let phase: Phase
    public let id: Int
    public let pointer: Int64
    public let x, y: Double
}

public enum InputStatus: Equatable, Sendable {
    case ready, applied, paused, disconnected, cancelled, expired
    case inactive, busy, invalidEpoch, epochMismatch, invalidClock
    case oldSequence, sequenceGap, invalidFrame, invalidJSON, contactLimit
}

public struct InputBatch: Sendable {
    public let status: InputStatus
    public let epoch, lastAppliedSeq: Int64
    public let events: [GameTouch]
}

/// Aspect-fit inside an existing content rectangle. Exclude safe-area insets first.
public struct GameViewport: Sendable {
    private let scale, x0, y0: Double

    public init?(width: Double, height: Double, left: Double = 0, top: Double = 0) {
        let s = min(width / 960, height / 600)
        guard width.isFinite, height.isFinite, s > 0,
              left.isFinite, top.isFinite, (left + width).isFinite, (top + height).isFinite
        else { return nil }
        scale = s
        x0 = left + (width - 960 * s) / 2
        y0 = top + (height - 600 * s) / 2
    }

    fileprivate func event(_ p: Contact, _ phase: Phase) -> GameTouch {
        GameTouch(phase: phase, id: p.id, pointer: p.pointer,
                  x: x0 + p.x * scale, y: y0 + p.y * scale)
    }
}

/// Use one instance per target on its serial game queue. No UIKit input synthesis.
/// The host supplies authorization, a monotonic clock and a periodic poll.
public final class OpenDexInput {
    public static let maxWireInteger: Int64 = 9_007_199_254_740_991
    private let viewport: GameViewport
    private let leaseMs: Int64
    public let maxContacts: Int
    private var epoch: Int64 = -1
    private var seq: Int64 = 0
    private var renewedAt: Int64 = 0
    private var observedAt: Int64 = 0
    private var seen = Set<Int64>()
    private var held = [Int: Contact]()
    public private(set) var isActive = false
    public var activeCount: Int { held.count }

    public init?(viewport: GameViewport, leaseMs: Int64 = 1000, maxContacts: Int = 10) {
        guard leaseMs > 0, (1...10).contains(maxContacts) else { return nil }
        self.viewport = viewport
        self.leaseMs = leaseMs
        self.maxContacts = maxContacts
    }

    private func batch(_ status: InputStatus, _ events: [GameTouch] = []) -> InputBatch {
        InputBatch(status: status, epoch: epoch, lastAppliedSeq: seq, events: events)
    }

    /// Accept a new generation only from the trusted game owner, never from the frame.
    public func begin(newEpoch: Int64, nowMs: Int64) -> InputBatch {
        guard newEpoch > 0, newEpoch > epoch, newEpoch <= Self.maxWireInteger
        else { return batch(.invalidEpoch) }
        guard !isActive else { return batch(.busy) }
        guard nowMs >= 0 else { return batch(.invalidClock) }
        epoch = newEpoch
        seq = 0
        renewedAt = nowMs
        observedAt = nowMs
        isActive = true
        return batch(.ready)
    }

    private func rejectOwner(_ ownerEpoch: Int64) -> InputBatch? {
        guard isActive else { return batch(.inactive) }
        guard ownerEpoch == epoch else { return batch(.epochMismatch) }
        return nil
    }

    private func revoke(_ status: InputStatus) -> InputBatch {
        let events = held.values.sorted { $0.id < $1.id }.map { viewport.event($0, .cancel) }
        held.removeAll()
        seen.removeAll()
        isActive = false
        return batch(status, events)
    }

    public func pause(ownerEpoch: Int64) -> InputBatch {
        rejectOwner(ownerEpoch) ?? revoke(.paused)
    }

    public func disconnect(ownerEpoch: Int64) -> InputBatch {
        rejectOwner(ownerEpoch) ?? revoke(.disconnected)
    }

    public func cancel(ownerEpoch: Int64) -> InputBatch {
        rejectOwner(ownerEpoch) ?? revoke(.cancelled)
    }

    /// Run every update even when the frame source is silent.
    public func poll(ownerEpoch: Int64, nowMs: Int64) -> InputBatch {
        if let denied = rejectOwner(ownerEpoch) { return denied }
        guard nowMs >= observedAt else { return revoke(.invalidClock) }
        observedAt = nowMs
        guard nowMs - renewedAt < leaseMs else { return revoke(.expired) }
        return batch(.ready)
    }

    /// Renew only on a trusted authorization heartbeat. Data frames cannot renew.
    public func renew(ownerEpoch: Int64, nowMs: Int64) -> InputBatch {
        let result = poll(ownerEpoch: ownerEpoch, nowMs: nowMs)
        if result.status == .ready { renewedAt = nowMs }
        return result
    }

    func invalidJSON(ownerEpoch: Int64) -> InputBatch {
        rejectOwner(ownerEpoch) ?? revoke(.invalidJSON)
    }

    /// deadlineMs uses the same trusted local monotonic clock as nowMs.
    public func consume(_ frame: TouchFrame, nowMs: Int64, deadlineMs: Int64? = nil) -> InputBatch {
        let gate = poll(ownerEpoch: frame.epoch, nowMs: nowMs)
        guard gate.status == .ready else { return gate }
        guard (1...Self.maxWireInteger).contains(frame.seq) else { return revoke(.invalidFrame) }
        guard frame.seq > seq else { return batch(.oldSequence) }
        if let deadlineMs, nowMs >= deadlineMs { return revoke(.expired) }
        guard frame.seq == seq + 1 else { return revoke(.sequenceGap) }
        guard frame.active.count <= 10 else { return revoke(.invalidFrame) }
        guard frame.active.count <= maxContacts else { return revoke(.contactLimit) }

        var next = [Int: Contact]()
        var identifiers = Set<Int64>()
        for p in frame.active {
            guard (1...10).contains(p.id), (0...Self.maxWireInteger).contains(p.pointer),
                  p.x.isFinite, p.y.isFinite, p.x >= 0, p.x < 960, p.y >= 0, p.y < 600,
                  next[p.id] == nil, identifiers.insert(p.pointer).inserted
            else { return revoke(.invalidFrame) }
            if let old = held[p.id] {
                guard old.pointer == p.pointer else { return revoke(.invalidFrame) }
            } else if seen.contains(p.pointer) {
                return revoke(.invalidFrame)
            }
            next[p.id] = p
        }
        guard seen.count + next.keys.filter({ held[$0] == nil }).count <= 65_536
        else { return revoke(.contactLimit) }

        // Deterministic order, independent of dictionary or source-array ordering.
        var events = [GameTouch]()
        for id in 1...10 {
            if let old = held[id], next[id] == nil { events.append(viewport.event(old, .up)) }
        }
        for id in 1...10 {
            if let old = held[id], let p = next[id], p.x != old.x || p.y != old.y {
                events.append(viewport.event(p, .move))
            }
        }
        for id in 1...10 {
            if let p = next[id], held[id] == nil { events.append(viewport.event(p, .down)) }
        }
        held = next
        seen.formUnion(identifiers)
        seq = frame.seq
        return batch(.applied, events)
    }
}
