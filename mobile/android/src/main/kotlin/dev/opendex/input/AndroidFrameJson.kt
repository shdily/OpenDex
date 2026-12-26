package dev.opendex.input

import android.util.JsonReader
import android.util.JsonToken
import java.io.IOException
import java.io.StringReader

/** Android framework JSON support. The core in OpenDexInput.kt also accepts typed frames. */
fun OpenDexInput.consumeJson(
    json: String, ownerEpoch: Long, nowMs: Long, deadlineMs: Long? = null
): InputBatch {
    val gate = poll(ownerEpoch, nowMs)
    if (gate.status != InputStatus.READY) return gate
    if (json.length > 8192 || json.any { it.code > 127 || it == '\\' }) {
        return invalidJson(ownerEpoch)
    }
    val frame = try {
        JsonReader(StringReader(json)).use { reader ->
            reader.isLenient = false
            val result = reader.frame()
            require(reader.peek() == JsonToken.END_DOCUMENT)
            result
        }
    } catch (_: IOException) {
        return invalidJson(ownerEpoch)
    } catch (_: IllegalStateException) {
        return invalidJson(ownerEpoch)
    } catch (_: IllegalArgumentException) {
        return invalidJson(ownerEpoch)
    }
    return consume(frame, nowMs, deadlineMs)
}

private fun JsonReader.number(): String {
    require(peek() == JsonToken.NUMBER)
    return nextString().also { require(it.length <= 64) }
}

private fun JsonReader.integer(): Long = number().toLong()

private fun JsonReader.frame(): TouchFrame {
    var epoch: Long? = null
    var seq: Long? = null
    var active: List<Contact>? = null
    beginObject()
    while (hasNext()) {
        when (nextName()) {
            "epoch" -> { require(epoch == null); epoch = integer() }
            "seq" -> { require(seq == null); seq = integer() }
            "active" -> {
                require(active == null)
                val entries = mutableListOf<Contact>()
                beginArray()
                while (hasNext()) {
                    require(entries.size < 10)
                    entries.add(contact())
                }
                endArray()
                active = entries
            }
            else -> throw IllegalArgumentException("Unknown frame field")
        }
    }
    endObject()
    return TouchFrame(requireNotNull(epoch), requireNotNull(seq), requireNotNull(active))
}

private fun JsonReader.contact(): Contact {
    var id: Int? = null
    var pointer: Long? = null
    var x: Double? = null
    var y: Double? = null
    beginObject()
    while (hasNext()) {
        when (nextName()) {
            "id" -> { require(id == null); id = integer().also { require(it in 1L..10L) }.toInt() }
            "pointer" -> { require(pointer == null); pointer = integer() }
            "x" -> { require(x == null); x = number().toDouble() }
            "y" -> { require(y == null); y = number().toDouble() }
            else -> throw IllegalArgumentException("Unknown contact field")
        }
    }
    endObject()
    return Contact(requireNotNull(id), requireNotNull(x), requireNotNull(y), requireNotNull(pointer))
}
