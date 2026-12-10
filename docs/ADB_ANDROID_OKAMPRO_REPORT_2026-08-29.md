# Android 與 O-KAM-PRO ADB 蒐集報告

> 2026-09-05 文件審理註：本報告記錄 8/29 官方 App 的基線，並非目前替代 App 的狀態；當時未見 crash 不否定 9/5 的 decoder 崩潰。保留原量測時間與結果，現況見 [PROJECT_STATUS](PROJECT_STATUS.md)。

蒐集時間：2026-08-29 11:16–11:22（Asia/Taipei）  
蒐集方式：已授權的 USB ADB，唯讀查詢  
ADB serial：`<device-serial>`  
O-KAM-PRO package：`com.okampro.oksmart`

## 摘要

- 裝置為 Xiaomi／Redmi `21091116UG`，Android 13（SDK 33），安全性修補層級為 2025-03-01。
- SELinux 為 Enforcing、資料為檔案式加密；`ro.secure=1`、`ro.debuggable=0`。Verified Boot 狀態為 `orange`，通常表示 bootloader 處於解鎖或非標準驗證開機狀態；這不等同於已取得 root。
- O-KAM-PRO 版本為 `3.0.35`（versionCode 79），從 Google Play 安裝，首次安裝／最後更新時間皆為 2026-08-03 21:46:07。
- App 當時正在前景執行，主程序 PID 6333，總 PSS 約 312 MiB，圖形記憶體約 120 MiB。
  （2026-09-25 更正：原文寫 288／92 MiB。**快照裡唯一的原始 meminfo**
  `adb-snapshot-20260829-1122/24-app-meminfo.txt` 記的是 `TOTAL PSS: 319261`、
  `Graphics: 122692`，約 311.8／119.8 MiB。該快照的蒐集時間（11:25:54）
  在本報告敘述的 11:16–11:22 之後，所以兩者本就不會相同——**以快照為準**。）
- App 已取得精確／粗略位置、相機及 Bluetooth 掃描／連線／廣播權限；通知、麥克風、電話狀態、聯絡人、媒體音訊與傳統儲存權限未授予。
- 最近的 PID 範圍警告／錯誤樣本只有大量 `gralloc4: Empty SMPTE 2094-40 data`，未看到 Java crash 或 FATAL EXCEPTION。歷史退出資訊則以背景低記憶體回收及 MIUI 清理為主。

## Android 裝置

| 項目 | 結果 |
|---|---|
| 製造商／品牌 | Xiaomi／Redmi |
| Model／device | `21091116UG`／`pissarropro` |
| Product | `pissarropro_global` |
| Android／SDK | Android 13／SDK 33 |
| 安全修補 | 2025-03-01 |
| Build fingerprint | `Redmi/pissarropro_global/pissarropro:13/TP1A.220624.014/V816.0.18.0.TKTMIXM:user/release-keys` |
| Kernel | Linux 4.14.186，aarch64 |
| SoC | MediaTek `MT6877V/TZA`（hardware `mt6877`） |
| ABI | `arm64-v8a, armeabi-v7a, armeabi` |
| GPU | ARM Mali-G68 MC4，OpenGL ES 3.2 |
| 螢幕 | 1080 × 2400，440 dpi |
| 語系／時區 | `zh-TW`／`Asia/Taipei` |
| 已安裝套件 | 484 個；其中第三方套件 163 個 |

### 記憶體、儲存與電池

- RAM：總計約 7.31 GiB；蒐集當下可用約 **1.87 GiB**（`03-meminfo-device.txt`：
  `MemAvailable=1,958,308 kB`；2026-09-25 更正，原文寫 1.97 GiB）。
- Swap：總計 6.00 GiB；可用約 **2.45 GiB**（`SwapFree=2,569,652 kB`；原文寫 2.13 GiB）。
- `/data`：226 GiB，已用 146 GiB，可用 79 GiB，使用率 65%。
- 電池：67%，系統回報 AC charging、health good、31.4°C。
- Wi-Fi 介面當時為 DOWN／NO-CARRIER；存在行動網路路由。報告刻意不列出 MAC 與 IP，原始蒐集檔分享前應再次檢查。

### 安全狀態

| 檢查 | 結果 |
|---|---|
| SELinux | `Enforcing` |
| Secure build | `ro.secure=1` |
| Debuggable build | `ro.debuggable=0` |
| Encryption | `encrypted`、`file` |
| Verified Boot | `orange` |

安全修補日期比蒐集日期早約 17 個月，若此手機處理攝影機、家庭網路或帳號資料，建議確認是否仍有可用的系統安全更新。

## O-KAM-PRO 套件

| 項目 | 結果 |
|---|---|
| Package | `com.okampro.oksmart` |
| UID | 10285（Android 顯示 `u0_a285`） |
| 版本 | 3.0.35（versionCode 79） |
| minSdk／targetSdk | 24／35 |
| 安裝來源 | Google Play：`com.android.vending` |
| 首次安裝 | 2026-08-03 21:46:07 |
| 最後更新 | 2026-08-03 21:46:07 |
| CPU ABI | `arm64-v8a` |
| APK 簽章格式 | v3 |
| 系統顯示的簽章 SHA-256 | `27:3C:B3:64:E1:36:4C:2F:8A:8B:31:1B:16:64:A1:79:38:67:30:A0:83:C9:C3:A8:C5:35:22:20:60:5C:62:CA` |
| Launcher Activity | `com.okampro.oksmart/.MainActivity` |
| App data | `/data/user/0/com.okampro.oksmart`（一般 ADB shell 無權讀取內容） |

### 安裝檔與大小

App 使用 Android App Bundle split APK：

- `base.apk`：130 MiB
- `split_config.arm64_v8a.apk`：30 MiB
- `split_config.xxhdpi.apk`：3.3 MiB
- `split_config.zh.apk`：736 KiB
- 安裝目錄檔案合計約 166 MiB；含解壓縮的 arm64 native libraries 約 79 MiB，`du` 可見總量約 245 MiB。

Package flags 包含 `ALLOW_BACKUP`、`ALLOW_CLEAR_USER_DATA` 與 `ALLOW_AUDIO_PLAYBACK_CAPTURE`。`ALLOW_BACKUP` 代表 manifest/package flag 允許備份，但 Android 新版仍可能受 data extraction rules、裝置政策及備份傳輸方式限制。

### App links 與入口

- 已驗證 App Link：`https://appLink.eye4.cn`，但目前使用者選擇狀態顯示為 Disabled。
- 自訂 URL scheme：`weipai.google`、`zalo-1606394438947548351`。
- 主入口：`.MainActivity`；蒐集時它是 top resumed activity。
- 套件中另可見 `.SplashAdActivity` 及 AnyThink debug action 的 Activity 註冊。

### 權限狀態

已授予的主要 runtime 權限：

- `ACCESS_FINE_LOCATION`、`ACCESS_COARSE_LOCATION`
- `CAMERA`
- `BLUETOOTH_SCAN`、`BLUETOOTH_CONNECT`、`BLUETOOTH_ADVERTISE`

未授予／被忽略的主要 runtime 或特殊權限：

- `POST_NOTIFICATIONS`
- `RECORD_AUDIO`
- `READ_PHONE_STATE`
- `READ_CONTACTS`、`WRITE_CONTACTS`
- `READ_MEDIA_AUDIO`
- `READ_EXTERNAL_STORAGE`、`WRITE_EXTERNAL_STORAGE`
- `SYSTEM_ALERT_WINDOW`

安裝時授予的能力還包含 Internet、網路／Wi-Fi 狀態與變更、開機完成廣播、前景服務、精確鬧鐘、喚醒鎖、全螢幕通知 intent、Google Advertising ID 與 Android AdServices attribution/topics。

App Ops 顯示，精確位置與 Wi-Fi scan 在蒐集前約 8–9 分鐘有使用紀錄；相機約 25 天前使用過；剪貼簿讀／寫在前景模式約 20 天前有紀錄。這些紀錄只能表示系統記錄到相應 operation，不能單獨證明資料用途或上傳行為。

### 程序與記憶體快照

| 指標 | 結果 |
|---|---|
> **2026-09-25 稽核更正：本表數字已改回快照的原始值。**
> 唯一留存的原證是 `adb-snapshot-20260829-1122/24-app-meminfo.txt`，其
> `TOTAL PSS/RSS/SWAP PSS` 與 `Graphics`／`Native Heap`／`Activities` 各行即為下表。
> 原表的數字（294,542／258,504／119,818／93,800／22,220／2）在倉庫中找不到對應來源。

| PID／狀態 | 6333／前景、resumed |
| Total PSS | **319,261 KiB**（約 311.8 MiB） |
| Total RSS | **339,552 KiB**（約 331.6 MiB） |
| Swap PSS | **69,358 KiB**（約 67.7 MiB） |
| Graphics | **122,692 KiB**（約 119.8 MiB） |
| Native heap | **22,348 KiB** private dirty |
| WebView | 1 個 |
| Activities | **1 個** |

`dumpsys meminfo` 可見的資料庫名稱包括：

- `androidx.work.workdb`
- `secmtp.db`
- `com.google.android.datatransport.events`
- `DioCache.db`
- `event_logs.db`
- `secmtp_myoffer`

ADB 只回報名稱與記憶體／頁面統計，沒有讀取資料庫內容。

### SDK／服務線索

由 PackageManager 註冊的 ContentProvider、Service 與 Receiver 名稱，可確認套件內包含或整合下列元件：

- Flutter／AndroidX WorkManager
- Firebase Messaging、Firebase Init、Google DataTransport
- Google Mobile Ads
- Meta Audience Network、IronSource、Vungle、Bigo Ads、AnyThink／Tramini／SecMTP
- Huawei ML Kit／AGConnect
- Aliyun SLS producer
- Zalo SDK、WeChat／Fluwx 分享相關 provider
- 本機通知、背景音訊與 media notification 元件

這只能證明元件存在於目前安裝包並已註冊，不能單憑套件清單判定它們在這次 session 中都有執行或傳輸資料。

### 歷史退出與近期 logcat

- `ApplicationExitInfo` 可見的 15 筆 O-KAM-PRO 主程序退出中，12 筆原因是 `LOW_MEMORY`，3 筆是 MIUI `OneKeyClean`／`SwipeUpClean`。
- 另有一筆 WebView sandbox 程序被 `SwipeUpClean` 清除。
- 可見紀錄沒有 `CRASH` 或 `ANR` reason；這不代表更舊紀錄或其他 log buffer 絕對沒有異常。
- 最近 300 筆 warning/error 等級、限定目前 PID 的 logcat 幾乎全是 `gralloc4: Empty SMPTE 2094-40 data`。這較像 GPU／HDR metadata 的重複驅動訊息，樣本中未見 Java stack trace。

## 蒐集邊界

本次沒有：

- root、解鎖或繞過 Android app sandbox；
- 讀取 O-KAM-PRO 私有資料庫、SharedPreferences、token、帳密或使用者內容；
- 清除 logcat、停止 App、變更權限或設定；
- 拉出 APK 或產生完整 bugreport。

若要重跑相同蒐集，可執行：

```powershell
.\tools\adb-collect-okampro.ps1
```

若同時連接多台裝置：

```powershell
.\adb-collect-okampro.ps1 -Serial <device-serial>
```

腳本會建立時間戳記資料夾並保存原始文字輸出。網路輸出可能含 IP/MAC，logcat 也可能含環境識別資訊，分享前請先檢查或遮罩。
