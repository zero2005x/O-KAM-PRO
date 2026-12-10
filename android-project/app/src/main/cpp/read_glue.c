#include <jni.h>
#include <dlfcn.h>

/* The official libOKSMARTPPCS.so exports client_read for reading a P2P channel,
 * but the com.vstarcam.JNIApi JNI surface does not wrap it. This tiny glue
 * exposes it so the Kotlin side can pull frames from live/playback/download
 * channels selected by the official player protocol.
 *
 *   int client_read(void* ptr, int channel, void* buf, int maxLen, int timeoutMs, int* received);
 */

typedef int (*client_read_fn)(void*, int, void*, int, int, int*);
typedef int (*client_get_iface_version_fn)(void*);

JNIEXPORT jint JNICALL
Java_com_okampro_replace_p2p_NativeRead_nativeRead(
    JNIEnv* env, jobject thiz, jlong ptr, jint channel, jbyteArray out, jint maxLen, jint timeoutMs) {
    static client_read_fn fn = NULL;
    if (fn == NULL) {
        void* handle = dlopen("libOKSMARTPPCS.so", RTLD_NOW | RTLD_GLOBAL);
        if (handle == NULL) return -102;
        fn = (client_read_fn) dlsym(handle, "client_read");
        if (fn == NULL) return -100;
    }

    /* Never let the caller ask client_read to write more than the array holds:
     * client_read fills the raw pointer with no length check of its own, so an
     * out-of-range maxLen would be a heap overflow. Clamp to the real length. */
    jsize arrLen = (*env)->GetArrayLength(env, out);
    if (maxLen > arrLen) maxLen = arrLen;
    if (maxLen < 0) maxLen = 0;

    jbyte* buf = (*env)->GetByteArrayElements(env, out, NULL);
    if (buf == NULL) return -101;

    int received = 0;
    int ret = fn((void*) (long) ptr, (int) channel, buf, (int) maxLen, (int) timeoutMs, &received);

    /* 0 = copy back so the caller observes the bytes we read. */
    (*env)->ReleaseByteArrayElements(env, out, buf, 0);

    /* client_read can return -3 (timeout) yet still deliver a partial read;
     * honour any bytes actually received first. */
    if (received > 0) return received;
    if (ret < 0) return ret;   /* error or timeout with no data */
    return 0;
}

JNIEXPORT jint JNICALL
Java_com_okampro_replace_p2p_NativeRead_nativeGetIfaceVersion(
    JNIEnv* env, jclass clazz, jlong ptr) {
    static client_get_iface_version_fn fn = NULL;
    if (fn == NULL) {
        void* handle = dlopen("libOKSMARTPPCS.so", RTLD_NOW | RTLD_GLOBAL);
        if (handle == NULL) return -102;
        fn = (client_get_iface_version_fn) dlsym(handle, "client_get_iface_version");
        if (fn == NULL) return -100;
    }
    return fn((void*) (long) ptr);
}
