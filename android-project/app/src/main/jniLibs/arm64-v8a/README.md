# Vendor Native Libraries (`arm64-v8a`)

This directory intentionally **does not** include the proprietary vendor `.so` binaries from the official O-KAM Pro APK (`com.okampro.oksmart`).

To build an installable APK, extract the 4 required libraries from your own copy of `com.okampro.oksmart` v3.0.35 (versionCode 79) using:

```bash
cd android-project
./extract-vendor-libs.sh /path/to/com.okampro.oksmart-3.0.35.apk
```

Expected files and verified SHA-256 digests (`com.okampro.oksmart` v3.0.35):

| File | Size (bytes) | SHA-256 |
|---|---:|---|
| `libOKSMARTPPCS.so` | 726,664 | `dbff789940b9c2fbe8bf8077bfa2436a2c158410b5479bb7a968863e12d48c73` |
| `libOKSMARTJIAMI.so` | 23,744 | `cdf82e661be8e0946c422900b8dbd9943605c02f425e6b1a7a0565e141eca6ab` |
| `libOKSMARTSHENGYIN.so` | 97,232 | `08ae456e73995e0ca54dfc9afd37462b4a07e0dfb099f493a5fccadffe7c5687` |
| `libvp_log.so` | 13,440 | `fd31339444eb72588daf55c7c97c71945d366bb932720b7ef2d7a9a24866e72f` |

> Note: JVM unit tests (`./gradlew testDebugUnitTest`) and CMake (`read_glue`) do **not** require these `.so` binaries at compile time.
