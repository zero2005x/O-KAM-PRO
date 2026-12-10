package com.vstarcam;

import com.vstarcam.app_p2p_api.ClientCommandListener;
import com.vstarcam.app_p2p_api.ClientReleaseListener;
import com.vstarcam.app_p2p_api.ClientStateListener;

/**
 * JNI binding to {@code libOKSMARTPPCS.so}.
 *
 * <p>This class mirrors the official {@code com.vstarcam.JNIApi} exactly. The
 * native library resolves its JNI entry points with the standard
 * {@code Java_com_vstarcam_JNIApi_<method>} convention, so the package, class
 * name and every signature below must match the SDK byte for byte.
 */
public class JNIApi {
    static {
        System.loadLibrary("OKSMARTPPCS");
    }

    public static native boolean init(
            ClientStateListener stateListener,
            ClientCommandListener commandListener,
            ClientReleaseListener releaseListener);

    public static native long create(String uid, String p2pPassword);

    public static native int connect(long ptr, int connectType, String initString, int p2pType);

    public static native boolean login(long ptr, String user, String password);

    public static native int write(long ptr, int channel, byte[] data, int length);

    public static native boolean writeCgi(long ptr, String cgi, int timeoutMs);

    public static native boolean writeCgiNVR(long ptr, String cgi, int timeoutMs);

    public static native int[] checkBuffer(long ptr, int channel);

    public static native int[] checkMode(long ptr);

    public static native boolean disconnect(long ptr);

    public static native void destroy(long ptr);

    public static native boolean clientConnectBreak(long ptr);

    public static native boolean changeId(long ptr, String id);

    public static native boolean clientSetVuid(long ptr, String vuid);

    public static native int clientDevInfo(long ptr, String a, String b);

    public static native boolean sendBinaryFile(long ptr, String path, int type);

    public static native void release(long ptr);

    public static native void retain(long ptr);
}
