package com.okampro.replace.audio

/** G.711 µ-law (PCMU) and A-law (PCMA) codec, standard for telephony audio. */
object G711 {

    // µ-law encode table (from 16-bit linear PCM).
    private val MU_LAW_ENCODE = IntArray(256) { segEnd(it) }

    private fun segEnd(v: Int): Int {
        var value = v
        var mask = 0x7F
        var segment = 0
        while (segment < 8) {
            if (value <= mask) break
            value = value shr 1
            mask = mask shr 1
            segment++
        }
        val encoded = (segment shl 4) or (value and 0x0F)
        return encoded xor 0x7F
    }

    private val MU_LAW_DECODE = ShortArray(256) { muLawToLinear(it) }

    private fun muLawToLinear(ulaw: Int): Short {
        val u = ulaw.inv() and 0xFF
        val segment = (u and 0x70) shr 4
        var mantissa = u and 0x0F
        mantissa = (mantissa shl 1) + 1
        mantissa = mantissa shl (segment + 2)
        val sign = if (ulaw and 0x80 == 0) 1 else -1
        val linear = sign * mantissa
        return linear.toShort()
    }

    /** PCM16 → µ-law bytes. */
    fun encodeMuLaw(pcm: ShortArray): ByteArray = ByteArray(pcm.size) { MU_LAW_ENCODE[((pcm[it].toInt() shr 8) and 0xFF)].toByte() }

    /** µ-law bytes → PCM16. */
    fun decodeMuLaw(ulaw: ByteArray): ShortArray = ShortArray(ulaw.size) { MU_LAW_DECODE[ulaw[it].toInt() and 0xFF] }
}
