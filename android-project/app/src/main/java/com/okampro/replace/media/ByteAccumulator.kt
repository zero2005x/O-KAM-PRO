package com.okampro.replace.media

/**
 * A growable, resyncable byte buffer used to reassemble length-prefixed
 * protocol records from arbitrarily chunked channel data.
 */
internal class ByteAccumulator {
    private var buffer = ByteArray(4096)
    private var size = 0
    private var readPos = 0

    fun append(data: ByteArray) {
        ensureCapacity(size + data.size)
        System.arraycopy(data, 0, buffer, size, data.size)
        size += data.size
    }

    fun available(): Int = size - readPos

    /** Drop every unread byte and return how many bytes were discarded. */
    fun clear(): Int {
        val dropped = available()
        readPos = 0
        size = 0
        return dropped
    }

    fun peekByte(offset: Int): Int = buffer[readPos + offset].toInt() and 0xFF

    fun peekInt16LE(offset: Int): Int =
        peekByte(offset) or (peekByte(offset + 1) shl 8)

    fun peekInt32LE(offset: Int): Int =
        peekByte(offset) or
            (peekByte(offset + 1) shl 8) or
            (peekByte(offset + 2) shl 16) or
            (peekByte(offset + 3) shl 24)

    fun peekBytes(offset: Int, length: Int): ByteArray =
        buffer.copyOfRange(readPos + offset, readPos + offset + length)

    fun skip(count: Int) {
        readPos += count
        compact()
    }

    private fun ensureCapacity(required: Int) {
        if (required <= buffer.size) return
        var next = buffer.size
        while (next < required) next = next shl 1
        buffer = buffer.copyOf(next)
    }

    private fun compact() {
        if (readPos == 0) return
        if (readPos == size) {
            readPos = 0
            size = 0
            return
        }
        System.arraycopy(buffer, readPos, buffer, 0, size - readPos)
        size -= readPos
        readPos = 0
    }
}
