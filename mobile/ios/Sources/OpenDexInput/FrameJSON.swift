extension OpenDexInput {
    /// The game must supply the epoch associated with the caller's current input lease.
    /// Neither frame contents nor frame arrival grant ownership.
    public func consumeJSON(_ json: String, ownerEpoch: Int64, nowMs: Int64,
                            deadlineMs: Int64? = nil) -> InputBatch {
        let gate = poll(ownerEpoch: ownerEpoch, nowMs: nowMs)
        guard gate.status == .ready else { return gate }
        guard json.utf8.count <= 8192 else { return invalidJSON(ownerEpoch: ownerEpoch) }
        do {
            var reader = FrameReader(bytes: Array(json.utf8))
            let frame = try reader.frame()
            return consume(frame, nowMs: nowMs, deadlineMs: deadlineMs)
        } catch {
            return invalidJSON(ownerEpoch: ownerEpoch)
        }
    }
}

/// Deliberately narrow JSON grammar. Reject duplicates before a decoder can
/// overwrite them. No arbitrary JSON values, recursive containers or strings.
private struct FrameReader {
    private enum Failure: Error { case invalid }
    let bytes: [UInt8]
    private var offset = 0

    init(bytes: [UInt8]) { self.bytes = bytes }

    private var peek: UInt8? { offset < bytes.count ? bytes[offset] : nil }

    private mutating func whitespace() {
        while let c = peek, c == 32 || c == 9 || c == 10 || c == 13 { offset += 1 }
    }

    private mutating func eat(_ c: UInt8) -> Bool {
        guard peek == c else { return false }
        offset += 1
        return true
    }

    private mutating func token(_ c: UInt8) throws {
        whitespace()
        guard eat(c) else { throw Failure.invalid }
    }

    private mutating func key() throws -> String {
        try token(34) // "
        let start = offset
        while let c = peek, (97...122).contains(c) { offset += 1 }
        let name = String(decoding: bytes[start..<offset], as: UTF8.self)
        guard eat(34) else { throw Failure.invalid }
        try token(58) // :
        return name
    }

    private mutating func digits() throws {
        let start = offset
        while let c = peek, (48...57).contains(c) { offset += 1 }
        guard offset > start else { throw Failure.invalid }
    }

    private mutating func number(decimal: Bool) throws -> String {
        whitespace()
        let start = offset
        _ = eat(45) // minus
        if !eat(48) { try digits() }
        if decimal {
            if eat(46) { try digits() }
            if eat(69) || eat(101) {
                if !eat(43) { _ = eat(45) }
                try digits()
            }
        }
        guard offset - start <= 64 else { throw Failure.invalid }
        return String(decoding: bytes[start..<offset], as: UTF8.self)
    }

    private mutating func integer() throws -> Int64 {
        guard let result = Int64(try number(decimal: false)) else { throw Failure.invalid }
        return result
    }

    private mutating func coordinate() throws -> Double {
        guard let result = Double(try number(decimal: true)), result.isFinite
        else { throw Failure.invalid }
        return result
    }

    private mutating func contact() throws -> Contact {
        var id, pointer: Int64?
        var x, y: Double?
        try token(123) // {
        for n in 0..<4 {
            if n != 0 { try token(44) }
            switch try key() {
            case "id" where id == nil: id = try integer()
            case "pointer" where pointer == nil: pointer = try integer()
            case "x" where x == nil: x = try coordinate()
            case "y" where y == nil: y = try coordinate()
            default: throw Failure.invalid
            }
        }
        try token(125) // }
        guard let id, (1...10).contains(id), let pointer, let x, let y
        else { throw Failure.invalid }
        return Contact(id: Int(id), x: x, y: y, pointer: pointer)
    }

    private mutating func contacts() throws -> [Contact] {
        try token(91) // [
        whitespace()
        if eat(93) { return [] }
        var result = [Contact]()
        while result.count < 10 {
            result.append(try contact())
            whitespace()
            if eat(93) { return result }
            try token(44)
        }
        throw Failure.invalid
    }

    mutating func frame() throws -> TouchFrame {
        var epoch, seq: Int64?
        var active: [Contact]?
        try token(123)
        for n in 0..<3 {
            if n != 0 { try token(44) }
            switch try key() {
            case "epoch" where epoch == nil: epoch = try integer()
            case "seq" where seq == nil: seq = try integer()
            case "active" where active == nil: active = try contacts()
            default: throw Failure.invalid
            }
        }
        try token(125)
        whitespace()
        guard offset == bytes.count, let epoch, let seq, let active else { throw Failure.invalid }
        return TouchFrame(epoch: epoch, seq: seq, active: active)
    }
}
