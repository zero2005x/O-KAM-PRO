package com.okampro.replace.media

/**
 * The audio half of the camera's replay stream.
 *
 * What the stream actually carries
 * --------------------------------
 * Measured on 2026-09-19/20 by reading channel 4 directly
 * (`research/private/sd_audio_dump.py`, frames kept in `/tmp/okam_audio`), a
 * replay of `20260919072244_010.mp4` is 84 records — 56 video and 26 audio —
 * and the audio records are told apart by the **record header's class byte**:
 *
 * ```
 * 55 aa 15 a8 | 09 04 …   audio
 * 55 aa 15 a8 | 10 04 …   video
 * ```
 *
 * byte 4 is `0x09` for audio and `0x10` for video, the same values the live
 * channel uses for its class byte. This is the authoritative discriminator; the
 * payload sniff ([VideoFrame.isVideo]) agrees with it but only by inference.
 *
 * The payloads are **raw AAC frames, no ADTS header** — the first attempt at
 * identifying them wrapped each payload in a synthetic ADTS header and asked
 * ffmpeg to decode it: `test_as-is.aac` decodes as `aac, 8000 Hz, mono` with no
 * decode errors, while stripping a guessed 3-byte prefix (`test_strip16_3.aac`)
 * produces "Number of bands exceeds limit", "channel element is not allocated"
 * and similar. 26 frames of 1024 samples at 8 kHz is 3.328 s, which is the
 * clip's length.
 *
 * The **first** audio record is not a frame. It begins `de 04 00 00` followed by
 * the ASCII string `libfaac 1.30`, and ffmpeg decodes it to nothing at all
 * ("No filtered frames for output stream"); the 25 records after it decode
 * cleanly to 3.1998 s. So it is the track's own header and is skipped.
 *
 * Why 8 kHz mono is a reasoned choice, not a guess
 * ------------------------------------------------
 * The ADTS test above *declares* 8000 Hz, which proves the payload is AAC but
 * not its rate. The rate comes from the cadence instead: 26 frames of 1024
 * samples have to cover the clip, and 8 kHz gives 128 ms per frame — a whole
 * number of frames filling the clip's length, which is how AAC-LC is recorded
 * on a device whose live audio path is 8 kHz G.711 (`support_g711a` in
 * `get_status.cgi`). Should the pitch ever sound wrong, this constant and
 * [ASC] are the only two places to change.
 */
object SdAudio {

    /** Sampling rate of the recorded track, in Hz. */
    const val SAMPLE_RATE = 8_000

    /** Mono. The camera's microphone is one channel, and the frames decode as one. */
    const val CHANNELS = 1

    /** AAC-LC frame size, in samples per channel. */
    const val FRAME_SAMPLES = 1_024

    /** Presentation length of one audio frame. */
    const val FRAME_US = 1_000_000L * FRAME_SAMPLES / SAMPLE_RATE

    /**
     * AudioSpecificConfig for AAC-LC, 8 kHz, mono: `audioObjectType=2`,
     * `samplingFrequencyIndex=11`, `channelConfiguration=1`, and a zeroed
     * GASpecificConfig. This is what a `mp4a` track carries in `csd-0`.
     */
    val ASC = byteArrayOf(0x15, 0x88.toByte())

    /**
     * True when [payload] is the track header rather than an AAC frame.
     *
     * The header names its encoder in plain ASCII at offset 4 (`libfaac 1.30`).
     * A frame is entropy-coded and does not read as text, so "an ASCII run where
     * the tag sits" is the test — and only the first audio record of a stream is
     * ever a header, which [VideoFrame] cannot know on its own.
     */
    fun isHeaderFrame(payload: ByteArray): Boolean {
        if (payload.size < 16) return false
        val tag = payload.copyOfRange(4, 16)
        return tag.all { it.toInt() in 0x20..0x7E }
    }
}
