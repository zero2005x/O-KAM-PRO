# O-KAM Pro 替代 App：從零到一的開發全記錄

> 本文記錄 `android-project/`（`com.okampro.replace`）如何從逆向工程開始、
> 逐步建置出一個可獨立連線、即時串流、SD 回放/下載、雙向語音的 Android App。
> 所有敏感的裝置 UID、P2P 密碼、簽章值在此一律以遮罩表示（`AAC1-****`），
> 文中只給「取得方法」與「檔案位置」，不印出實際值。

---

## 1. 這個 App 是如何從無到有寫出來的

### 1.1 第一階段：逆向工程（取得協議知識）

**(1) 從已 root 的手機拉出官方 APK**

官方 App 為 `com.okampro.oksmart` v3.0.35（Flutter 架構）。透過 ADB 從裝置拉出
分割式 APK，存放於 `research/apk/original/`：

```
base.apk                     （主要程式 + resources）
split_config.arm64_v8a.apk   （原生 .so 都在這裡）
split_config.xxhdpi.apk
split_config.zh.apk
```

**(2) JADX 反編譯**

用 `research/tools/jadx-1.5.6` 反編譯 `base.apk`，得到約 30,635 個檔案
（`research/decompiled/jadx/`）。最重要的發現：

- `com.vstarcam.JNIApi` —— 原生 P2P SDK 的 JNI 入口（18 個 native method）。
- `com.vstarcam.AppCrypto` —— 加密輔助（libOKSMARTJIAMI.so）。
- `com.vstarcam.app_p2p_api.AppP2PApiPlugin` —— Flutter 與 native 的橋接層，
  揭露了 MethodChannel 名稱（`app_p2p_api_channel`）與事件通道名稱。

**(3) 分析 Flutter 橋接層，還原呼叫序列**

從 `AppP2PApiPlugin` 的 decompile 結果，還原出官方 App 的完整呼叫順序：

```
create(uid, p2p密碼) → connect(ptr, 126, initString, 0) → login(ptr, "admin", 密碼)
→ writeCgi("livestream.cgi?streamid=10&substream=2&")
```

並發現關鍵事實：**JNI 沒有 read 方法**，回傳資料是透過
`commandListener(ptr, data, type)` 回呼推送的。

**(4) 分析 Dart AOT（libapp.so）**

Flutter 的 Dart 程式碼被 AOT 編譯成 `libapp.so`（約 52 MB）。用 `strings` 擷取出：

- 雲端 API 的完整端點清單（`api.eye4.cn`、`authentication.eye4.cn`…）。
- 攝影機的 300 條 CGI 指令（`livestream.cgi`、`get_record_file.cgi`、
  `record_fastplay.cgi`、`audiostream.cgi`…），存於 `research/analysis/dart/cgi_commands.txt`。

**(5) 利用手機上的離線快取（DioCache.db）**

官方 App 的 Dio HTTP 快取（`research/private/DioCache.db`）內有真實的 API 回應，
從中確認了「裝置清單」的欄位結構（`did`＝裝置 UID、`info.password`＝P2P 密碼、
`info.model`＝BMW1、`info.mode`＝18），以及門鈴事件清單的格式。

**(6) 交叉比對開源專案**

參考開源橋接專案 `oleandor/okam-ha-native`（`research/reference/`），其中
`src/okam_native/cs2.py` 是 CS2/PPPP UDP 傳輸協定的純 Python 實作、`account.py`
是雲端帳號流程、`wakeup.py` 是低功耗喚醒流程 —— 這些與 decompile 結果互相驗證。

**(7) 取得官方 Flutter SDK（取得喚醒簽章 key）**

喚醒服務（liteos-master）需要 HMAC-SHA1 簽章，其 AccessKey/secretKey 藏在官方
公開的 Flutter SDK 裡。從 vendor-artifacts.json 記錄的位址下載
`FlutterAppSDK_1772689345.zip`（約 41 MB），其中的
`device_wakeup_server.dart` 含有簽章 key 與完整喚醒協定。

### 1.2 第二階段：建置 Kotlin App（`android-project/`）

**工具鏈**：JDK 21（Temurin）+ Gradle 8.9 + AGP 8.5.2 + Kotlin 2.0.21 +
compileSdk 34 + **NDK 26.1.10909125** + CMake（全部使用本機已快取的版本）。

> 2026-09-25 更正：原文寫「NDK 27d」，但本機 `~/android-sdk/ndk/` 只有
> `26.1.10909125`，建置產物自己記的也是它
> （`app/build/intermediates/cxx/*/logs/arm64-v8a/build_model.json`），
> 而 `app/build.gradle.kts` **沒有**釘 `ndkVersion`（沿用 SDK 預設／既有快取）。

模組結構：

| 模組 | 職責 |
| --- | --- |
| `com.vstarcam.*`（Java） | 與官方 SDK **逐字元一致**的 JNI 綁定（包名、類名、方法簽名都必須相同，因為 `.so` 用 `Java_com_vstarcam_JNIApi_<method>` 慣例解析） |
| `cloud/` | `Eye4Api`（帳號/裝置清單）、`P2PDirectory`（getInitstring + vuid 解析）、`WakeClient`（喚醒） |
| `p2p/` | `P2PClient`（工作階段包裝）、`NativeRead` + `read_glue.c`（NDK 呼叫 C 符號 `client_read`） |
| `media/` | `VideoFrameAssembler`（32 位元組影格重組）、`H264SurfaceDecoder`（H.264/H.265 自動偵測的 MediaCodec）、`Mp4RecordMuxer`（MediaMuxer 封裝 MP4）、`SnapshotHelper`（PixelCopy 快照） |
| `telemetry/` `sdcard/` `audio/` `service/` | 遙測、SD 索引、G.711 語音、前景服務+WakeLock |
| `jniLibs/arm64-v8a/` | `libOKSMARTPPCS.so`、`libOKSMARTJIAMI.so`、`libOKSMARTSHENGYIN.so`、`libvp_log.so`、`libread_glue.so` |

### 1.3 第三階段：實機除錯（逐一解決的關鍵問題）

從編譯成功到畫面出現，中間踩過的坑（每一項都有對應的修復）：

1. **getInitstring 請求格式錯誤** — 官方要 `{"uid":["AAC1"]}`，我誤送 `[["AAC1"]]`。
2. **虛擬 UID 需先解析** — 雲端給的是虛擬 UID（`AAC1...`），P2P 傳輸要用
   `vuid.eye4.cn` 解析出的傳輸 UID（`VSTK...`）。
3. **缺 libvp_log.so** — `libOKSMARTPPCS.so` 在 dlopen 時依賴它。
4. **commandListener 的 type 是「指令 ID」** — 不是通道號（登入回應 = 0x6001）。
5. **native 參考計數（retain/release）** — 少了 `retain()` 會讓 `release()` 提早
   銷毀互斥鎖，造成 SIGABRT「destroyed mutex」。
6. **client_read 的部分讀取** — 回傳 -3（逾時）的同時可能已讀到資料，必須先取
   `received` 位元組。
7. **編碼是 H.265 不是 H.264** — 影格類型 0x10/0x11 是 HEVC，解碼器改用
   `video/hevc`（自動偵測）。
8. **讀取執行緒 stop/start 競態** — 會弄丟第一個關鍵影格（SPS/PPS）。
9. **onVideoFrame 路由競態** — `surfaceDestroyed` 與 `onResume` 的先後順序會清掉
   回呼。
10. **RECORD_AUDIO 是 runtime 權限** — 需 root 授權（`su -c pm grant`）。

---

## 2. 雲端的端點與 Key 是怎麼取得的

### 2.1 端點的來源（三條管道交叉確認）

| 管道 | 內容 |
| --- | --- |
| `libapp.so` 的 `strings` | 完整端點路徑字串（Dart 程式碼內嵌） |
| `DioCache.db`（手機離線快取） | 真實請求/回應結構（裝置清單、事件清單） |
| 開源專案 `okam-ha-native` | 可實際運作的請求範例（互相驗證） |

### 2.2 Key 的分類與來源

| Key | 類型 | 來源 | 取得方式 |
| --- | --- | --- | --- |
| 裝置 UID（`did`） | 每台裝置固定 | 雲端裝置清單 | 登入後呼叫 `PC/device/show` 或讀 `DioCache.db` |
| P2P 密碼（`info.password`） | 每台裝置固定 | 雲端裝置清單 | 同上（回應欄位 `password`） |
| init string（97 字元） | 動態（按 UID 前 4 碼分群） | `authentication.eye4.cn/getInitstring` | 每次連線時 POST 取得，無需存檔 |
| 喚醒簽章 AccessKey / secretKey | 官方 SDK 內嵌（公開） | FlutterAppSDK 的 `device_wakeup_server.dart` | grep `secretKey =` / `AccessKey =` |
| 登入 token | 動態 | `api.eye4.cn/login/token` | 每次登入時取得 |

### 2.3 端點清單（摘要，完整版見 `docs/PROTOCOL.md`）

```
api.eye4.cn              POST /user/summary          → 帳號 ID
api.eye4.cn              GET  /login/token           → token（密碼送 MD5）
api.eye4.cn              GET  /PC/device/show        → 裝置清單（UID + P2P 密碼）
authentication.eye4.cn   POST /getInitstring         → P2P init string
vuid.eye4.cn             GET  ?vuid=<虛擬UID>        → 傳輸 UID
liteos-master.eye4.cn    TCP 32320 / 12320           → 喚醒（HMAC-SHA1 簽章）
d013-2.oss-cn-hongkong.aliyuncs.com                  → 事件縮圖（簽名 URL）
```

---

## 3. 攝影機的即時畫面是如何取得

### 3.1 完整流程（每步都在實機驗證過）

```
1. 喚醒      WakeClient → liteos-master.eye4.cn:32320
             （getDeviceInfo → register → toDevice(cmd=wakeup) → getStatus）
             → 門鈴回報 "activation"（清醒）
2. 解析 UID   vuid.eye4.cn?vuid=<虛擬UID> → 傳輸 UID（VSTK...）
3. 目錄      POST getInitstring {"uid":["<前4碼>"]} → 97 字元 init string
4. 建立       JNIApi.create(傳輸UID, P2P密碼) → ptr
5. 連線       JNIApi.connect(ptr, 126, initString, 0) → state=3（上線）
             （底層是 CS2/PPPP UDP：目錄查詢 → NAT 打洞 → Relay 中繼）
6. 登入       JNIApi.login(ptr, "admin", P2P密碼) → 回應 0x6001, result=0
7. 開流       writeCgi("livestream.cgi?streamid=10&substream=2&")
             → 回應 0x6037, result=0（Relay 路徑）
8. 收流       client_read(ptr, 通道1) → 32 位元組表頭 + H.265 Annex-B
9. 解碼       MediaCodec "video/hevc" → SurfaceView（2304×1296）
```

### 3.2 影格格式（通道 1）

```
offset 0  : magic 0x55 0xAA 0x15 0xA8
offset 4  : 影格類型（0x10/0x11 = H.265；其他 = H.264）
offset 16 : 承載長度（little-endian u32）
承載     : Annex-B NAL（00 00 01 ...）
```

### 3.3 解碼

`H264SurfaceDecoder` 依影格類型自動選 `video/hevc` 或 `video/avc`，
並從串流中抽取 VPS/SPS/PPS（HEVC）或 SPS/PPS（AVC）作為 codec config。
實測輸出：**2304×1296 @ 約 15 fps**，TTFF（從開流到首影格）約 2 秒。

---

## 4. 攝影機的存儲影片是如何取得

> ⚠️ **2026-09-25 稽核更正：本節描述的協定已被實機驗證推翻，整節只能當歷史紀錄讀。**
> 這裡寫的是當時（09-08 前後）的推測路徑：`GetType=date` 取清單、
> `playback.cgi?streamid=10&…` 播放、影格走通道 1。實測結果是：
> `GetType=date&` 在這台韌體**回空**（只有分頁形式 `PageSize`/`PageIndex` 有效）、
> `playback.cgi?streamid=10&filepath=…` 回 `cgi="not support"`、
> **回放媒體走 P2P 通道 4**（不是通道 1），而**完整回放與下載已於 2026-09-15（Pi 端）
> 與 2026-09-19（Android 端）實機驗證**，一次可取回完整檔案（實測 561,523 bytes）——
> 下方「約一個 GOP（36 KB）後停頓、無法取回完整 4.14 MB」的已知限制**已不成立**。
>
> **正確協定與證據**：[P2P SD 回放：通道 4](P2P_SD_PLAYBACK.md)（§1 命令序、§3 封包框、
> §6 卡片內容、§8 Android 端）。以下保留原文，**不要照著實作**。

### 4.1 SD 卡索引（當時的推測寫法）

```
writeCgi("get_record_file.cgi?GetType=date&")
回應（key=value 文字）：
  record_name0[N] = 20260829155319_100.mp4   ← 檔名（時間戳_通道.mp4）
  record_size0[N] = 4143442                  ← 檔案大小（位元組）
```

相機**直接存 MP4**（不需 remux），檔名即時間戳（YYYYMMDDHHMMSS）。

### 4.2 播放（當時的推測寫法；實測為 `cgi="not support"`，見上方更正）

```
playback.cgi?streamid=10&filepath=<檔名>&status=1    （開始）
playback.cgi?status=0 / 1                            （暫停/續播）
playback.cgi?status=2&offset=<秒>                    （跳轉）
```

播放影格同樣走通道 1 → `VideoFrameAssembler` → 解碼器。

### 4.3 下載（當時的推測寫法；實際路徑見上方更正）

```
開始播放 → 收取 H.265 影格 → Mp4RecordMuxer（抽取 VPS/SPS/PPS 當 csd）
→ 累計位元組 → 完成條件（到達 record_size0 / 靜默 5 秒視為 EOS / 5 分鐘上限）
→ exportToGallery → /sdcard/DCIM/O-KAM/
```

> 已知限制：門鈴的 SD 播放串流會在約一個 GOP（約 36 KB）後停頓，
> 目前完成條件以「靜默判定 EOS」為主，輸出的 MP4 是有效的（ftyp/moov/mdat），
> 但尚無法一次取回完整的 ~4.14 MB。

---

## 5. 如果雲端切換 Key，如何再次跑腳本取得

### 5.1 Key 類型與更新方式對照表

| Key | 換了之後要怎麼做 |
| --- | --- |
| 喚醒簽章 AccessKey / secretKey | 重新下載官方 SDK → grep → 更新 `WakeClient.kt` |
| init string | **不需要更新**（每次連線動態取得） |
| 裝置 P2P 密碼 | 重新登入雲端 → 重新取得裝置清單 → 更新測試憑證檔 |
| 登入 token | **不需要更新**（每次登入動態取得） |
| P2P 協定加密表（_SHUFFLE/_DECODE_LOOKUP） | 需重反編譯新版 APK → 更新 `cs2.py`/native 端對應常數（最罕見） |

### 5.2 重新取得「喚醒簽章 key」的步驟

```bash
# 1) 重新下載官方 Flutter SDK（若 vendor 更新了 zip，先查 research/reference/okam-ha-native/docs/vendor-artifacts.json 或向 vendor 索取新網址）
#    註：本機是 Kali Linux，`build-mvp.bat` 不能執行；Linux 建置請用 android-project/README.md 的 ./gradlew 指令。
curl -o FlutterAppSDK.zip "https://doraemon-hongkong.camera666.com/FlutterAppSDK_1772689345.zip"

# 2) 解壓縮並找出簽章 key
unzip -o -j FlutterAppSDK.zip "FlutterAppSDK/flutter-sdk-demo/lib/device_wakeup_server.dart" -d wake_sdk/
grep -nE "secretKey|AccessKey" wake_sdk/device_wakeup_server.dart
#   第 27 行：var secretKey = '...'
#   第 28 行：data['AccessKey'] = '...'

# 3) 更新到 App 原始碼
#   android-project/app/src/main/java/com/okampro/replace/cloud/WakeClient.kt
#   → ACCESS_KEY 與 SECRET_KEY 兩個常數

# 4) 重新編譯安裝
cd android-project && cmd.exe /c "build-mvp.bat"
```

### 5.3 重新取得「裝置憑證（UID / P2P 密碼）」的步驟

裝置憑證存放在兩個地方，任選其一：

```bash
# 方式 A：從手機的離線快取重新抽取（需先 root 拉取最新 DioCache.db）
python3 - <<'EOF'
import sqlite3, json
db = sqlite3.connect('research/private/DioCache.db')
cur = db.cursor()
cur.execute("SELECT content FROM cache_dio WHERE subKey='B459923E248440EDE07B91CF204CFD1B'")
arr = json.loads(cur.fetchone()[0])
d = arr[0]
with open('research/analysis/.okam_test_creds.json', 'w') as f:
    json.dump({'uid': d['did'], 'pwd': d['info']['password'], 'model': d['info']['model']}, f)
print('已更新憑證檔（uid 前4碼:', d['did'][:4], '）')
EOF

# 方式 B：直接呼叫雲端 API（需要帳號 email/密碼）
#   POST /user/summary → userid
#   GET  /PC/device/show?userid=<id>&pwd=<md5(密碼)> → 裝置清單（did + password）
```

測試 App 讀的是 `research/analysis/.okam_test_creds.json`（gitignored），
更換憑證後重跑即可：

```bash
# 重新部署並以新憑證啟動（UID/密碼由腳本自動帶入，不會印出）
adb shell am force-stop com.okampro.replace
adb shell am start -n com.okampro.replace/.MainActivity \
    --es uid "$(python3 -c "import json;print(json.load(open('research/analysis/.okam_test_creds.json'))['uid'])")" \
    --es pwd "$(python3 -c "import json;print(json.load(open('research/analysis/.okam_test_creds.json'))['pwd'])")"
```

### 5.4 其他注意事項

- **P2P 目錄（getInitstring）若回傳格式改變**（例如欄位改名、回傳 null）：
  重新用 `strings libapp.so | grep eye4` 檢查新版 App 的端點，再更新
  `P2PDirectory.kt`。
- **CGI 指令集改變**：重新跑
  `strings libapp.so | grep -iE "\.cgi"`，更新 `docs/CGI_REFERENCE.md`。
- **Native SDK（libOKSMARTPPCS.so）升級**：從新版 APK 重新抽取 `.so` 到
  `jniLibs/arm64-v8a/`，並用 `nm -D` 比對 JNI 符號是否仍一致。

---

## 附錄：專案中的輔助腳本

| 腳本 | 用途 |
| --- | --- |
| `android-project/build-mvp.bat` | 一鍵編譯（自動設定 JAVA_HOME 與 Gradle） |
| `android-project/run-live-test.sh` | 無人值守：安裝 → 注入憑證 → 啟動 → 截 logcat/螢幕 |
| `research/analysis/.okam_test_creds.json` | 測試用裝置憑證（gitignored，勿提交） |
| `research/analysis/dart/cgi_commands.txt` | 300 條 CGI 指令全集 |
| `research/analysis/dart/libapp.so` | Dart AOT（字串分析來源） |
| `docs/PROTOCOL.md` `docs/JNI_BINDINGS.md` `docs/CGI_REFERENCE.md` | 完整協定文件 |
