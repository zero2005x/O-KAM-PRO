# O-KAM Pro Replacer — Android / Kotlin

套件 `com.okampro.replace`，透過原廠 `libOKSMARTPPCS.so` 與自建 `NativeRead` 橋接控制相機。Cloud 照片流程與 HEVC 即時預覽已於 2026-09-05 在 Xiaomi Android 13 驗證並安裝。

功能狀態以 [PROJECT_STATUS](../docs/PROJECT_STATUS.md) 為準。SD 清單、SD 回放與 session 重開已於 **2026-09-19 對真相機驗證**（清單 52 頁／10,396 筆、當天 16 段；播放畫面帶 `2026-09-19 07:22:44` 烙印時間戳）。協定先在 Pi 端 Python/CS2 客戶端驗證，手機端隨後補上，兩者的差異見 [P2P SD 回放 §8](../docs/P2P_SD_PLAYBACK.md)。音訊、控制與本地 MP4 仍無本次實機驗收證據。

## 建置

目前設定：Gradle 8.9、AGP 8.5.2、Kotlin 2.0.21、compile/target SDK 34、min SDK 24、CMake 3.22.1，封裝 `arm64-v8a`。需要 Android SDK、NDK／CMake 及現有的原廠 native libraries；實際設定以 Gradle 檔案為準。SDK 路徑由 `local.properties` 指定，本機為 `/home/kali/android-sdk`。

本機自 2026-09-11 起是 WSL2 的 Kali Linux，建置在同一個樹內執行、不再經過 Windows。專案另內嵌 Temurin JDK 21.0.12.1+1（`tools/jdk21/current`）供 `build-and-test-download.sh` 等腳本使用；本機目前的 `JAVA_HOME` 指向 `~/jdk`（Temurin 17），下列實測就是在該環境下執行。在此目錄執行：

```bash
./gradlew --offline assembleDebug
./gradlew --offline :app:testDebugUnitTest
./gradlew --offline assembleRelease
```

要強制使用內嵌的 JDK 21，在前面加 `JAVA_HOME="$PWD/tools/jdk21/current"` 即可。

實測結果（2026-09-20）：`:app:testDebugUnitTest` **99 項全數通過**（11 個測試類別、0 失敗），`assembleDebug` 產出 `app/build/outputs/apk/debug/app-debug.apk`。單元測試只覆蓋純邏輯（分頁決策、日期選擇、回放重試、通道框架、Annex-B 判型、音訊重複抑制），不涵蓋與相機的互動。

APK：`app/build/outputs/apk/debug/app-debug.apk`；release 為 `app/build/outputs/apk/release/app-release-unsigned.apk`，經 `sign-release.sh` 簽章後輸出 `app-release-signed.apk`。這些路徑會被後續建置覆寫，歷史報告中的 SHA-256 不代表目前輸出。

> **Windows 時期的 workaround（保留供參考）**：若建置前出現 `Unable to establish loopback connection`，並包含 `UnixDomainSockets.connect`／`Invalid argument: connect`，當時的解法是以 `-Djdk.net.unixdomain.tmpdir=...` 指定 socket 暫存目錄。那是 Windows 版 JDK 的問題，Linux 建置未再遇到。

## 安裝與使用

> **WSL2：必須使用 `adb.exe`，且 APK 路徑要先轉成 Windows 形式。**
> 手機的 USB 由 Windows 擁有，發行版內的 `adb` 看不到裝置（實測 `adb.exe devices`
> 列出 2 台、`adb devices` 為空）。`adb.exe` 也無法解析 Linux 路徑，需用 `wslpath -w`
> 轉換。專案中的 `.sh` 腳本已自動處理這兩件事。

```bash
# WSL2（本專案目前環境）
ADB=/mnt/c/Users/*/AppData/Local/Android/Sdk/platform-tools/adb.exe
$ADB devices -l
$ADB -s <目標手機序號> install -r "$(wslpath -w app/build/outputs/apk/debug/app-debug.apk)"
```

```text
# 原生 Linux（裝置已用 usbipd-win 接進發行版時）
adb devices -l
adb -s <目標手機序號> install -r app/build/outputs/apk/debug/app-debug.apk
```

多裝置連線時務必指定目標序號；`install -r` 保留既有 App 資料。登入、選相機，再進入 Cloud：預設查詢今天，也可選日期；點事件看圖，按「儲存到相簿」，照片位於 `DCIM/O-KAM`。照片實測 640×360，以實際解碼尺寸為準。

## 主要程式入口

`app/src/main/java/com/okampro/replace/`：

| 入口 | 責任 |
| --- | --- |
| `MainActivity.kt` | 即時畫面、幀佇列與生命週期恢復 |
| `cloud/Eye4Api.kt`、`cloud/CloudEventRepository.kt` | 帳號、gateway token、事件查詢 |
| `CloudEventsActivity.kt`、`CloudEventAdapter.kt` | 日期查詢、縮圖列表、看圖對話框 |
| `cloud/CloudPhotoStore.kt` | JPEG 下載／快取與相簿儲存 |
| `p2p/P2PClient.kt` | SDK session、refcount、媒體 reader 與 channel 選擇 |
| `p2p/CameraSessionConnector.kt` | 喚醒／解析／連線／登入；即時畫面與 SD 回放共用（回放需要未回放過的 session） |
| `media/` | AVC／HEVC 解碼、封裝、本地截圖等 |
| `sdcard/`、`PlaybackActivity.kt` | SD 目錄、播放／下載與回放重試 |
| `sdcard/SdPaging.kt`、`SdCardView.kt`、`SdReplayRetry.kt` | 純邏輯：分頁決策、日期選擇、空回放重試（可在 JVM 上測試） |

原始 JNI 類別在 `com/vstarcam/`；native 讀取橋接在 `app/src/main/cpp/`。視訊由 `NativeRead.nativeRead` 讀取，不能把 `commandListener` 的 type 當成視訊資料來源。

## 實機驗證腳本（SD 卡）

手機的 USB 連線會每隔幾分鐘掉一次（`offline` 或整台消失），所以每支腳本都經過 `lib/device-wait.sh` 等待裝置，而不是假設它在。

```bash
SERIAL=<序號> ./verify-sd-ui-flow.sh      # 走使用者流程：開 SD 畫面、點第 1 段、再點第 2 段，逐段存 screenshot
SERIAL=<序號> ./measure-sd-replay.sh 5    # 同一 session 連播 5 次，記錄通道 4 位元組數
SERIAL=<序號> ./trace-sd-replay.sh 4      # 每步存一份完整 trace 到 research/private/
```

`TestHarnessActivity`（僅 debug 建置、已 exported）可讓 ADB 直接餵 session 與播放請求。**`am start` 必須帶一個非預設 action**，否則 Android 會把 intent 交給目前最上層的 activity 而什麼都不做：

```bash
adb shell am start -a com.okampro.replace.PROBE -n com.okampro.replace/.TestHarnessActivity \
    --es uid <uid> --es pwd <pwd>                 # 建立 session
adb shell am start -a com.okampro.replace.PROBE -n com.okampro.replace/.TestHarnessActivity \
    --es play 20260919072244_010.mp4              # 直接要求播放某段錄影
```

## 驗證與限制

- [Cloud 照片驗證](../docs/CLOUD_PHOTO_UI.md)：事件、看圖、保存 JPEG 與 MediaStore 核對。
- [Decoder 調查](../docs/DECODER_RECOVERY.md)：獨立 instrumentation probe、幀分類與短程生命週期回歸。
- [SD 回放協定](../docs/P2P_SD_PLAYBACK.md)：2026-09-15 由 **Pi 端 Python/CS2 客戶端**實機驗證（解碼幀時間戳）；**2026-09-19 Android 端同一條路徑上實機**，並修好「每個 session 只服務一次回放」、HEVC 判型被誤判為 AVC、以及「讀不到」被顯示成「卡是空的」三個問題（§8）。
- 反組譯所見 CGI／JNI 符號並不保證本機支援；請區分字串證據、命令回應與實際媒體結果。
