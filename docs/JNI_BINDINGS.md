# O-KAM Pro — Native SDK (JNI) Bindings

> Exact signatures recovered by JADX from `com.okampro.oksmart` v3.0.35 and
> verified against the exported symbols of `libOKSMARTPPCS.so`
> (`arm64-v8a`, `classes5.dex`).
>
> ⚠️ **v3.0.36 reworked the P2P connect path.** See §8 before swapping any
> vendor `.so`, in particular the copy the Raspberry Pi bridge loads.

---

## 1. Native Libraries

The inspected native split is `split_config.arm64_v8a.apk` (`lib/arm64-v8a/`).
The replacement packages arm64-v8a; this inspection does not establish which
other official distribution variants may exist.

| Library | Size | Loaded by | Purpose |
| --- | --- | --- | --- |
| `libOKSMARTPPCS.so` | ~710 KiB | `com.vstarcam.JNIApi` | CS2/PPPP P2P client + command/media channels |
| `libOKSMARTJIAMI.so` | ~23 KiB | `com.vstarcam.AppCrypto` | credential/device-key crypto helpers |
| `libOKSMARTSHENGYIN.so` | ~95 KiB | `AppDevicesPlugin` | SSID/password → audio WiFi provisioning |
| `libOKSMARTPLAY.so` | ~10.3 MiB | playback path | vendor playback; replacement uses MediaCodec |
| `libvp_log.so` | ~13 KiB | (loaded) | vendor logging shim |
| `libapp.so` | ~52 MiB | Flutter engine | Dart AOT snapshot (UI + cloud API logic) |

---

## 2. `com.vstarcam.JNIApi`

`System.loadLibrary("OKSMARTPPCS")`. JNI symbols follow the standard
`Java_com_vstarcam_JNIApi_<method>` convention (verified with `nm -D`), so a
replacement app can reuse the class verbatim (package + name + signatures must
match).

```java
package com.vstarcam;

public class JNIApi {
    static { System.loadLibrary("OKSMARTPPCS"); }

    public static native boolean init(
        ClientStateListener state, ClientCommandListener command, ClientReleaseListener release);

    public static native long   create(String uid, String p2pPassword);        // → device ptr
    public static native int    connect(long ptr, int connectType, String initString, int p2pType);
    public static native boolean login(long ptr, String user, String password);
    public static native int    write(long ptr, int channel, byte[] data, int length);
    public static native boolean writeCgi(long ptr, String cgi, int timeoutMs);
    public static native boolean writeCgiNVR(long ptr, String cgi, int timeoutMs);

    public static native int[]  checkBuffer(long ptr, int channel);
    public static native int[]  checkMode(long ptr);                            // [connected, mode]
    public static native boolean disconnect(long ptr);
    public static native void   destroy(long ptr);
    public static native boolean clientConnectBreak(long ptr);

    public static native boolean changeId(long ptr, String id);
    public static native boolean clientSetVuid(long ptr, String vuid);
    public static native int     clientDevInfo(long ptr, String a, String b);
    public static native boolean sendBinaryFile(long ptr, String path, int type);

    public static native void   release(long ptr);
    public static native void   retain(long ptr);
}
```

### Listener interfaces

```java
package com.vstarcam.app_p2p_api;

public interface ClientStateListener   { void stateListener(long ptr, int state); }
public interface ClientCommandListener { void commandListener(long ptr, byte[] data, int type); }
public interface ClientReleaseListener { void releaseListener(long ptr); }
```

- `stateListener` — connection state transitions (3 = online).
- `commandListener` — command responses. Do not assume its `type` is the media
  frame type or channel number. The replacement reads video using NativeRead.
- `releaseListener` — native requests the app to release a ptr; the official
  plugin answers with `JNIApi.release(ptr)`.

---

## 3. `com.vstarcam.AppCrypto`

`System.loadLibrary("OKSMARTJIAMI")`.

```java
public static native String encrypt(String value, String key);
public static native String decrypt(String value, String key);
public static native String decryptOld(String value, String key);
public static native String deviceKey(String a, String b);
```

Used by the `app_devices/command` channel (`encrypt` / `decrypt` / `deviceKey` /
`decrypt_old`) for crypto helpers and device-specific key derivation. Observed P2P credential
handling is separate from the Cloud HTTP token exchange.

---

## 4. Flutter MethodChannel / EventChannel Map

Native plugin registration (Flutter engine `onAttachedToEngine`):

| Channel | Kind | Flutter method | JNI call |
| --- | --- | --- | --- |
| `app_p2p_api_channel` | Method | `client_create` | `JNIApi.create(uid, pwd)` → `long` |
| | | `client_destroy` | `JNIApi.destroy(ptr)` |
| | | `client_connect` | `JNIApi.connect(ptr, type, initString, p2pType)` |
| | | `client_login` | `JNIApi.login(ptr, user, pwd)` |
| | | `client_write` | `JNIApi.write(ptr, channel, bytes, len)` |
| | | `client_write_cig` | `JNIApi.writeCgi(ptr, cgi, timeout)` |
| | | `client_write_cig_nvr` | `JNIApi.writeCgiNVR(ptr, cgi, timeout)` |
| | | `client_disconnect` | `JNIApi.disconnect(ptr)` |
| | | `client_connect_break` | `JNIApi.clientConnectBreak(ptr)` |
| | | `client_check_buffer` | `JNIApi.checkBuffer(ptr, channel)` → `int[3]` |
| | | `client_check_mode` | `JNIApi.checkMode(ptr)` → `[bool, mode]` |
| | | `client_change_id` | `JNIApi.changeId(ptr, id)` |
| | | `client_setvuid` | `JNIApi.clientSetVuid(ptr, vuid)` |
| | | `client_dev_info` | `JNIApi.clientDevInfo(ptr, a, b)` |
| | | `client_send_binary_file` | `JNIApi.sendBinaryFile(ptr, path, type)` |
| `app_p2p_api_event_channel/connect` | Event | — | `stateListener(ptr, state)` → `[ptr, state]` |
| `app_p2p_api_event_channel/command` | Event | — | `commandListener(ptr, data, type)` → `[ptr, type, data]` |
| `app_devices/command` | Method | `encrypt`/`decrypt`/`deviceKey`/`decrypt_old` | `AppCrypto.*` |
| | | `playVoiceConfig`/`stopVoiceConfig` | `VoicePlayer` + `DataEncoder` (SSID→audio) |
| | | `android_ap` | HTTP GET `http://<CAMERA_AP_IP>:81/get_status.cgi?...` |
| `app_info` | Method | `get_app_info` | app metadata only |

`client_connect` argument unpacking (from `AppP2PApiPlugin`):

```java
long ptr      = getLong(args[0]);      // create() result
// args[1] is a boolean flag (ignored)
String init   = (String) args[2];      // getInitstring result
int connectType = args[3] != null ? (int) args[3] : 126;
int p2pType   = args[4] != null ? (int) args[4] : 0;
JNIApi.connect(ptr, connectType, init, p2pType);
```

---

## 5. Exported `client_*` C API (`libOKSMARTPPCS.so`)

The native SDK also exports a plain C API (used by the reference bridge's
`hybris_connect.c` against the same `.so`):

| Symbol | Signature (C) |
| --- | --- |
| `client_create` | `void* (const char* uid, const char* password)` |
| `client_connect` | `int (void*, int connectType, const char* initString, int p2pType)` |
| `client_login` | `bool (void*, const char* user, const char* password)` |
| `client_write_cgi` | `bool (void*, const char* cgi, int timeoutMs)` |
| `client_write` | `int (void*, int channel, const void*, int len)` |
| `client_read` | `int (void*, int channel, void*, int size, int timeoutMs, int* received)` |
| `client_command_read` | (channel-0 reader) |
| `client_check_buffer` | `int* (void*, int channel)` |
| `client_check_connect_mode` | `int* (void*)` |
| `client_disconnect` | `bool (void*)` |
| `client_destroy` | `void (void*)` |

`client_read` is not exposed by the original Java JNI class. The replacement
adds `NativeRead.nativeRead` and `read_glue.c` to call it, including media
channels. The command callback does not replace this reader. Reference constants:

```c
CONNECT_TYPE_NORMAL  126
CONNECT_STATE_ONLINE   3
COMMAND_CHANNEL        0
VIDEO_CHANNEL          1
LOGIN_RESPONSE     24577   // 0x6001
```

### Protocol packet builders (`create_*`)

The symbol table exposes the complete message-builder surface, which enumerates
the CS2/PPPP message vocabulary (see `PROTOCOL.md §5.4`):

```
create_Hello, create_HelloToAck, create_P2pRdy, create_P2pReq, create_PunchPkt,
create_LanSearch, create_LanSearchExt, create_LstReq,
create_RlyHello, create_RlyHelloAck, create_RlyPort, create_RlyPortAck, create_RlyPkt,
create_DevLgn, create_DevLvHB, create_DevSlpHB, create_DevWkUp, create_DevWkUpReq,
create_DevQuery, create_DevMax, create_DevUnreach, create_Drw, create_DrwAck,
create_MgmHello, create_MgmAdmin, create_MgmDevCtrl, create_MgmDevView,
create_MgmDevlistCtrl, create_MgmDevDetail, create_MgmMultiDevCtrl, ...
```

Plus four interface generations: `Connect_V1..V4`, `ConnectByServer_V1..V4`,
`CheckBuffer_V1..V4`, `CheckConnectMode_V1..V4`.

---

## 6. Session ownership and media reading

Resolve directory/init-string and virtual device ID/P2P credentials before
opening the session. The replacement centralizes ownership in `P2PClient`:
initialize → open → connect → login → await login response → start media reader
and stream. The owner stops streams and closes the session when no longer used.

Use the existing retained operational wrappers rather than copying bare JNI
calls into Activities. `NativeRead.nativeRead` must not receive a retain per
frame; it does not trigger the release callback. See [refcount investigation](PROTOCOL.md#71-session-refcounting-crash-hazard).

Media framing: LE32 magic `0xA815AA55`, type at offset 4, length at offset 16,
32-byte header. Video types: `0x10/0x11` HEVC, `0x00/0x01/0x03` AVC; audio
`0x09` and timeline packets `0x63/0x64` require separate handling. Never classify
all non-HEVC packets as AVC.

That type table is the **live** channels'. The SD replay channel reuses the
header with a record index at offset 4 and zeroes at 8..15, so replay records are
classified from their Annex-B payload instead.

Channel selection is `P2PClient.mediaReadChannel`, passed as an ordinary
argument to the native `client_read`; the number is not baked into the prebuilt
library. Channel 1 carries the live feed, 2/3 the official player's timeline, and
**4 the replayed SD recording** — the reply to
`livestream.cgi?streamid=4&filename=<bare>&offset=<sec>&download=1&`. See
[P2P SD playback](P2P_SD_PLAYBACK.md) for the verified protocol, and
[current status](PROJECT_STATUS.md) for what is compiled versus proven.

---

## 7. Reuse in a Replacement App

1. Copy `libOKSMARTPPCS.so` (+ optional `libOKSMARTJIAMI.so`) into
   `app/src/main/jniLibs/arm64-v8a/`.
2. Recreate package `com.vstarcam` with the exact `JNIApi` class and the three
   listener interfaces above.
3. `System.loadLibrary("OKSMARTPPCS")` binds automatically via the standard JNI
   naming convention for the original methods. The replacement additionally
   needs its native read bridge to access `client_read`.
4. Keep all network/init work off the main thread; `create`/`destroy` are
   expected on a single thread in the official plugin.

---

## 8. Vendor version drift: 3.0.35 → 3.0.36

Everything above was recovered from **v3.0.35** (versionCode 79), which is the
build archived in `research/apk/original/`. On 2026-09-13 the copy installed on
the phone was pulled and found to be **v3.0.36** (versionCode 80) — newer than
anything this project had analysed.

Comparing the two arm64 splits entry by entry:

| Library | 3.0.35 | 3.0.36 | Verdict |
| --- | --- | --- | --- |
| `libOKSMARTPPCS.so` | 726,664 | 719,320 | **changed** (−7,344 B) |
| `libOKSMARTPLAY.so` | 10,810,176 | 10,814,304 | changed (+4,128 B) |
| `libapp.so` | 54,854,576 | 56,230,832 | changed (+1.32 MiB, Flutter UI) |
| `libvp_log.so`, `libyuv.so`, `libOKSMARTJIAMI.so` | — | same size | hash differs, **build noise** |
| 12 others | — | same size | unchanged |

> **2026-09-25 稽核更正**：`libapp.so` 3.0.35 的實際大小是 **54,854,576**（原文寫
> 54,854,968，多 392 B）；而「同大小但雜湊不同」的程式庫有**三個**，不是兩個
> ——`libOKSMARTJIAMI.so`（`cdf82e661be8` → `93b0615e422f`）也屬同類，
> 所以「其餘 13 個不變」應為 **12 個**。

The last row matters for method: `libvp_log.so` and `libyuv.so` have **identical
sizes but different hashes**, so a hash difference alone proves nothing about
behaviour. Only the size changes above are treated as real.

### What moved in `libOKSMARTPPCS.so`

The **JNI surface is unchanged** — no `Java_com_vstarcam_*` symbol differs, so
`JNIApi` and the replacement app's binding are unaffected. The C API changed:

| Added in 3.0.36 | Removed |
| --- | --- |
| `HLP2P_ConnectEX` / `hl_p2p_connect_ex` | `hl_p2p_connect_func` |
| `HLP2P_Check_DevStateEX` / `hl_p2p_check_dev_state_ex` | |
| `HLP2P_Check_Valid` / `hl_p2p_check_valid` | |
| `HLP2P_SetAndroidNetId` / `hl_p2p_set_android_netid` | |
| `VEEPAI_ConnectEX`, `VEEPAI_Check_DevStateEX`, `VEEPAI_SetAndroidNetId` | |
| `android_setsocknetwork` | |

The connect entry point was replaced by an extended variant, and the vendor
added Android **network binding** (`android_setsocknetwork`). That is the API
used to pin a socket to a chosen network — a plausible fix for multi-network
connectivity, which is the class of problem this project hit when the same host
has more than one route.

### Consequence: do not swap the Pi's copy casually

The Raspberry Pi bridge loads a vendor `libOKSMARTPPCS.so`, and there are now
**three distinct builds** in play:

| Build | Size | SHA-256 (first 16) | Where |
| --- | --- | --- | --- |
| 3.0.35 | 726,664 | `dbff789940b9c2fb` | Pi `~/okam-watch/vendor/`, `~/okam-build/vendor-libs/`, archived APK |
| **3.0.36** | 719,320 | `9ee28d60dcd7f8a3` | phone only; archived under `research/analysis/phone-apk-archive/` |
| official aarch64 | 687,912 | `10a18bd2a39dd4bb` | Pi `~/okam-watch/vendor-official/` |

**The verified-working Pi configuration uses 3.0.35.** The 3.0.36 library is
newer and its connect path is rewritten, so replacing the Pi's copy is an
untested change to the exact code path that was hardest to get working. If it
is ever tried, treat it as a new integration: keep the working copy, and
re-run `okam-watch doctor` plus a live capture before believing it.

The 3.0.35 → 3.0.36 comparison also does **not** establish that the CS2/PPPP
wire protocol changed; the string-level diff of the two libraries shows only
layout-shift artefacts, no changed protocol constants. What changed is the
vendor's local connect logic, not the protocol this project reimplemented.
