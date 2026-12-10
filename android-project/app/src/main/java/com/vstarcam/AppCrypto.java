package com.vstarcam;

/**
 * JNI binding to {@code libOKSMARTJIAMI.so}.
 */
public class AppCrypto {
    static {
        System.loadLibrary("OKSMARTJIAMI");
    }

    public static native String encrypt(String value, String key);

    public static native String decrypt(String value, String key);

    public static native String decryptOld(String value, String key);

    public static native String deviceKey(String a, String b);
}
