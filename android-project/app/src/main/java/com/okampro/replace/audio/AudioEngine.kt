package com.okampro.replace.audio

import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioRecord
import android.media.AudioTrack
import android.util.Log
import com.okampro.replace.p2p.NativeRead
import com.vstarcam.JNIApi
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Two-way intercom over the P2P audio channels:
 *  - downstream (listen): channel 2 G.711 µ-law -> AudioTrack
 *  - upstream (talk):    AudioRecord PCM -> G.711 µ-law -> channel 3
 */
class AudioEngine {

    companion object {
        private const val TAG = "AudioEngine"
        private const val SAMPLE_RATE = 8000

        /** The camera rejects audio activation while the link is busy; retry. */
        private const val ACTIVATE_ATTEMPTS = 3
        private const val ACTIVATE_RETRY_MS = 400L
        const val CHANNEL_LISTEN = 2
        const val CHANNEL_TALK = 3
    }

    private val running = AtomicBoolean(false)
    private val listening = AtomicBoolean(false)
    private val talking = AtomicBoolean(false)
    private var playThread: Thread? = null
    private var recordThread: Thread? = null
    private var track: AudioTrack? = null
    private var record: AudioRecord? = null

    /** True while downstream (camera -> phone speaker) audio is running. */
    val isListening: Boolean get() = listening.get()

    /** True while upstream (phone mic -> camera) audio is running. */
    val isTalking: Boolean get() = talking.get()

    fun start(ptr: Long) {
        if (!running.compareAndSet(false, true)) return
        listening.set(true)
        talking.set(true)
        activateAudio(ptr)
        startListen(ptr)
        startTalk(ptr)
        Log.i(TAG, "audio engine started (real mic + listen, ptr=$ptr)")
    }

    /**
     * Downstream listen, independently of talk.
     *
     * The control centre toggles the two directions separately, so each has its
     * own lifecycle: [running] stays set while either is active and only the
     * per-direction flag stops that direction''s thread.
     */
    fun enableListen(ptr: Long) {
        running.set(true)
        if (!listening.compareAndSet(false, true)) return
        activateAudio(ptr)
        startListen(ptr)
    }

    fun disableListen() {
        if (!listening.getAndSet(false)) return
        try { track?.stop(); track?.release() } catch (_: Exception) {}
        track = null
        Log.i(TAG, "listen stopped")
        if (!talking.get()) running.set(false)
    }

    /** Push-to-talk press: open the mic and stream it upstream on channel 3. */
    fun startPushToTalk(ptr: Long) {
        running.set(true)
        if (!talking.compareAndSet(false, true)) return
        activateAudio(ptr)
        startTalk(ptr)
    }

    /** Push-to-talk release: close the mic, leaving listen untouched. */
    fun stopPushToTalk() {
        if (!talking.getAndSet(false)) return
        try { record?.stop(); record?.release() } catch (_: Exception) {}
        record = null
        Log.i(TAG, "push-to-talk stopped")
        if (!listening.get()) running.set(false)
    }

    /** Enable the camera audio stream before reading/writing channels 2/3. */
    private fun activateAudio(ptr: Long): Boolean {
        repeat(ACTIVATE_ATTEMPTS) { attempt ->
            JNIApi.retain(ptr)
            if (JNIApi.writeCgi(ptr, "audiostream.cgi?streamid=1&adpcm_ver=1&", 5000)) {
                Log.i(TAG, "audiostream.cgi activate -> true (attempt ${attempt + 1})")
                return true
            }
            Log.w(TAG, "audiostream.cgi activate -> false (attempt ${attempt + 1})")
            try { Thread.sleep(ACTIVATE_RETRY_MS) } catch (_: InterruptedException) { return false }
        }
        Log.e(TAG, "audiostream.cgi activate failed after $ACTIVATE_ATTEMPTS attempts")
        return false
    }

    private fun startListen(ptr: Long) {
        val minBuf = AudioTrack.getMinBufferSize(SAMPLE_RATE, AudioFormat.CHANNEL_OUT_MONO, AudioFormat.ENCODING_PCM_16BIT)
        track = AudioTrack(
            AudioManager.STREAM_MUSIC, SAMPLE_RATE, AudioFormat.CHANNEL_OUT_MONO,
            AudioFormat.ENCODING_PCM_16BIT, minBuf, AudioTrack.MODE_STREAM,
        ).apply { play() }
        playThread = Thread({
            val buf = ByteArray(2048)
            Log.i(TAG, "listen thread started (channel=$CHANNEL_LISTEN)")
            while (running.get() && listening.get() && ptr != 0L) {
                val n = NativeRead.nativeRead(ptr, CHANNEL_LISTEN, buf, buf.size, 500)
                if (n > 0) {
                    val pcm = G711.decodeMuLaw(buf.copyOf(n))
                    track?.write(pcm, 0, pcm.size)
                } else if (n < 0 && n != -3) {
                    Log.w(TAG, "listen read ended: status=$n (channel $CHANNEL_LISTEN not open?)")
                    break
                }
            }
            Log.i(TAG, "listen thread stopped")
        }, "p2p-audio-listen").apply { isDaemon = true; start() }
    }

    private fun startTalk(ptr: Long) {
        val minBuf = AudioRecord.getMinBufferSize(SAMPLE_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
        record = AudioRecord(
            android.media.MediaRecorder.AudioSource.MIC, SAMPLE_RATE,
            AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, minBuf,
        ).apply { startRecording() }
        recordThread = Thread({
            val pcm = ShortArray(320)
            Log.i(TAG, "talk thread started (channel=$CHANNEL_TALK)")
            while (running.get() && talking.get() && ptr != 0L) {
                val read = record?.read(pcm, 0, pcm.size, android.media.AudioRecord.READ_BLOCKING) ?: 0
                if (read > 0) {
                    val ulaw = G711.encodeMuLaw(pcm.copyOf(read))
                    JNIApi.retain(ptr)
                    JNIApi.write(ptr, CHANNEL_TALK, ulaw, ulaw.size)
                }
            }
            Log.i(TAG, "talk thread stopped")
        }, "p2p-audio-talk").apply { isDaemon = true; start() }
    }

    /**
     * Headless test path: listen on channel 2 + inject a 1 kHz sine wave on
     * channel 3 (no microphone), so the full upstream G.711 path is exercised.
     */
    fun startTest(ptr: Long) {
        if (!running.compareAndSet(false, true)) return
        listening.set(true)
        talking.set(true)
        activateAudio(ptr)
        startListen(ptr)
        startSineWaveTalk(ptr)
        Log.i(TAG, "audio TEST started (listen ch2 + 1kHz sine ch3)")
    }

    private fun startSineWaveTalk(ptr: Long) {
        recordThread = Thread({
            val pcm = ShortArray(160) // 20 ms @ 8 kHz
            var phase = 0.0
            Log.i(TAG, "sine talk thread started (1kHz, channel=$CHANNEL_TALK)")
            while (running.get() && talking.get() && ptr != 0L) {
                for (i in pcm.indices) {
                    pcm[i] = (Math.sin(phase) * 8000).toInt().toShort()
                    phase += 2.0 * Math.PI * 1000.0 / SAMPLE_RATE
                }
                val ulaw = G711.encodeMuLaw(pcm)
                JNIApi.retain(ptr)
                JNIApi.write(ptr, CHANNEL_TALK, ulaw, ulaw.size)
                try { Thread.sleep(20) } catch (_: InterruptedException) { break }
            }
            Log.i(TAG, "sine talk thread stopped")
        }, "p2p-audio-sine").apply { isDaemon = true; start() }
    }

    fun stop() {
        listening.set(false)
        talking.set(false)
        if (!running.getAndSet(false)) return
        try { track?.stop(); track?.release() } catch (_: Exception) {}
        try { record?.stop(); record?.release() } catch (_: Exception) {}
        track = null
        record = null
        Log.i(TAG, "audio engine stopped")
    }
}
