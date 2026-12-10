package com.okampro.replace.p2p

import com.okampro.replace.media.ByteAccumulator

/**
 * One camera command response from P2P channel 0.
 *
 * Framing (see docs/PROTOCOL.md §6):
 *   header: <HHHH = magic(0x0A01) command(uint16 LE) length(uint16 LE) reserved(uint16)>
 */
data class CommandResponse(
    val commandId: Int,
    val payload: ByteArray,
)

class CommandAssembler {
    companion object {
        const val COMMAND_HEADER_BYTES = 8
        const val COMMAND_MAGIC = 0x0A01
        const val MAX_COMMAND_BYTES = 1024 * 1024
    }

    private val buffer = ByteAccumulator()

    fun append(data: ByteArray) = buffer.append(data)

    fun nextCommand(): CommandResponse? {
        while (buffer.available() >= COMMAND_HEADER_BYTES) {
            if (buffer.peekInt16LE(0) != COMMAND_MAGIC) {
                buffer.skip(1)
                continue
            }
            val commandId = buffer.peekInt16LE(2)
            val length = buffer.peekInt16LE(4)
            if (length > MAX_COMMAND_BYTES) {
                buffer.skip(1)
                continue
            }
            if (buffer.available() < COMMAND_HEADER_BYTES + length) return null
            val payload = buffer.peekBytes(COMMAND_HEADER_BYTES, length)
            buffer.skip(COMMAND_HEADER_BYTES + length)
            return CommandResponse(commandId, payload)
        }
        return null
    }
}
