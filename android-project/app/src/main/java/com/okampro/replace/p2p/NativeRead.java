package com.okampro.replace.p2p;

/**
 * Native glue exposing the official SDK's {@code client_read} C symbol
 * (not wrapped by {@code com.vstarcam.JNIApi}) so the app can pull video
 * frames from the P2P channel.
 */
public final class NativeRead {
    static {
        System.loadLibrary("read_glue");
    }

    private NativeRead() {
    }

    /**
     * Read up to {@code maxLen} bytes from a P2P channel.
     *
     * @return bytes read (&gt; 0), 0 on timeout, or a negative status on error.
     */
    public static native int nativeRead(long ptr, int channel, byte[] out, int maxLen, int timeoutMs);

    /** Return the active P2P transport interface version, or a negative glue error. */
    public static native int nativeGetIfaceVersion(long ptr);
}
