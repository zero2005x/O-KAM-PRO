# O-KAM Pro / BMW1 — 逆向研究、安全分析與本地優先替代方案

[English](README.md) · [繁體中文](README.zh-TW.md) · [完整文件索引](docs/README.md) · [安全與授權聲明](SECURITY.md) · [第三方聲明](THIRD_PARTY_NOTICES.md)

本專案針對自有 **O-KAM Pro / BMW1** 電池視訊門鈴（**Ingenic T31Z** MIPS Linux 3.10.14 ＋ **HiSilicon Hi3861L** RISC-V Wi-Fi MCU，韌體 `48.101.170.15`，官方 Android App `com.okampro.oksmart` v3.0.35）進行系統性的授權逆向工程，並提供開放原始碼的替代 App（**雲瞳 CloudIris**）、本地事件中心（`okam-hub`）、CLI 工具組與實驗性韌體改寫原始碼。

> [!IMPORTANT]
> **僅限自有裝置與授權研究。**
> 本專案所有研究均僅於自有硬體與自有帳號上進行，**未再散布**任何原廠閉源 `.so`、原廠韌體映像、外部受版權保護論文 PDF 或實機拍攝影像。使用任何工具（特別是 `tools/okam-root` 與 `firmware/`）前，請務必閱讀 [SECURITY.md](SECURITY.md)。

---

## 證據分級原則

本倉庫所有結論皆嚴格標註四級驗證程度，避免將靜態推論誤認為實機驗證：

| 等級 | 意義 | 範例 |
|---|---|---|
| **L3 實機驗證** | 對真相機／真手機執行並以實質內容（如畫面烙印時間戳、`id` 輸出）比對確認 | `docmd` uid 0、`telnetd` root shell、SD 通道 4 歷史回放、CloudIris 即時預覽與雲端縮圖下載 |
| **L2 靜態可重現** | 僅讀 bytes，但附可重跑腳本與精確 SHA-256／位址坐標 | 韌體容器拆解、`encoder` 位址、Hi3861L 載入基址與 61 命令表、`hichannel.ko`、JNI／P2P 協定 |
| **L1 推論／局部** | 有線索但尚未閉環驗證 | Hi3861L 兩個 32-byte hash 語義、MCU bootloader 驗簽、`/system` 未解包內容 |
| **L0 未執行** | 僅完成設計或離線建置，尚未於實機驗證 | 燒錄自製韌體分區、對實機 MCU 發送命令、72 小時長測 |

> **鐵律**：`result= 0;`、收到影格或產出 MP4 都**不足以**宣稱成功，必須比對實際內容（例如 `livestream.cgi?streamid=4` 漏掉 `download=1` 時會靜默回傳即時畫面卻仍回報 `result= 0;`）。

---

## 核心研究成果總覽

1. **官方 App、雲端與 P2P 協定（T1 / T6 / T7，L3/L2）**
   - `com.okampro.oksmart` v3.0.35 採 Flutter（Dart AOT）＋ `com.vstarcam.JNIApi`（18 個 native 方法）；從 `libapp.so` 萃取出 300+ 條 CGI 指令。
   - CS2/PPPP（UDP 32100）採 init string 推導之逐 byte XOR＋shuffle 混淆（非標準密碼學）；裝置列表 API 回傳明文 P2P 密碼；事件封面 OSS 簽名 URL 有效 30 天且取得連結即公開可讀。
   - 詳見：[PROTOCOL.md](docs/PROTOCOL.md)、[JNI_BINDINGS.md](docs/JNI_BINDINGS.md)、[CGI_REFERENCE.md](docs/CGI_REFERENCE.md)、[SECURITY_ANALYSIS.md](docs/SECURITY_ANALYSIS.md)、[CLOUD_PHOTO_DOWNLOAD.md](docs/CLOUD_PHOTO_DOWNLOAD.md)。

2. **零燒錄取得相機端 uid 0 Root（T3，L3）**
   - 原廠主程式 `encoder` 在 CGI 匯流排留有除錯後門：`trans_cmd_string.cgi?cmd=4000&command=1&docmd=<命令>&` 會直接以 `vfork()`＋`execlp("/bin/sh", "sh", "-c", cmd)` 以 **uid 0** 執行，並可啟動 RAM 內免登入 `telnetd` root shell；同機亦存在 `download.cgi`（P2P 通道 6）任意檔案讀取 primitive。
   - 詳見：[CGI_DOCMD_ROOT_RCE.md](docs/CGI_DOCMD_ROOT_RCE.md)、工具 [`tools/okam-root`](tools/okam-root)。

3. **SD 歷史錄影回放協定（T8，L3）**
   - 實機證實歷史回放走 P2P 通道 4，需以 `livestream.cgi?streamid=17&` 起頭並明確加上 `download=1`，搭配畫面時間戳驗證確認非即時串流。
   - 詳見：[P2P_SD_PLAYBACK.md](docs/P2P_SD_PLAYBACK.md)。

4. **Ingenic T31Z 韌體與 Linux 模組（T2 / T4，L2/L3）**
   - 拆解 `firmware_48.101.170.15.bin` 四分割區 CRC32 容器與 8 MiB SPI-NOR 配置；證實站點模式無 LAN HTTP 與 RTSP；`upgrade.sh` 直接呼叫 `flashcp` 無簽章驗證；`tag_usr0_mtd.ko` 以 `0777` 權限暴露保留記憶體 `/proc/taguser/usr0`。
   - 詳見：[FIRMWARE_ANALYSIS.md](docs/FIRMWARE_ANALYSIS.md)、[FIRMWARE_UPDATE.md](docs/FIRMWARE_UPDATE.md)、[TAG_USR0_AND_MODEL_PATHS.md](docs/TAG_USR0_AND_MODEL_PATHS.md)。

5. **Hi3861L Wi-Fi MCU 完整靜態逆向（T5，L2）**
   - 證實 OTA 內的 `type=99` 為 LZMA 壓縮的 Hi3861L RISC-V 韌體（載入基址 `0x40d3c0`）；完成 61 條 host 命令與 62 筆 MCU descriptor 對照（含 index 38 命名差異）、`hichannel.ko` netlink 28 ↔ 64-byte HCC ↔ SDIO 雙向橋接、ADMA submit/completion、OpenHarmony v3.2-Beta1 ABI 交叉比對與 payload 生命週期靜態驗證。
   - 詳見：[HI3861L_WIFI.md](docs/HI3861L_WIFI.md) → [HI3861L_STATIC_MAP.md](docs/HI3861L_STATIC_MAP.md) → [HI3861L_PROTOCOL.md](docs/HI3861L_PROTOCOL.md) → [HI3861L_KERNEL_BRIDGE.md](docs/HI3861L_KERNEL_BRIDGE.md) → [HI3861L_PAYLOAD_ROUNDTRIP.md](docs/HI3861L_PAYLOAD_ROUNDTRIP.md)。

6. **替代 App「雲瞳 CloudIris」、本地工具組與實驗性韌體（T8）**
   - **Android App (`android-project/`)**：Kotlin＋MediaCodec 實作 2304×1296 HEVC 即時預覽、雲端事件照片牆、SD 歷史回放與 R8 縮減；99 項 JVM 單元測試在無閉源 `.so` 狀態下即可通過。
   - **`tools/okam-cli` / `okam-root` / `okam-hub` / `okam-watch`**：涵蓋 P2P 命令行控制、區網單一取流＋硬碟配額＋背景 S3 上傳的事件中心，以及人臉名單辨識門檻（45 px）與法規合規研究。
   - **`firmware/`**：實驗性的 BMW1 無原廠雲自製韌體原始碼（T31Z C daemon ＋ Hi3861L 模組）。**尚未於實機建立硬體復原前切勿燒錄**，詳見 [`firmware/README.md`](firmware/README.md)。

---

## 目錄架構

| 路徑 | 說明 |
|---|---|
| [`android-project/`](android-project/) | 「雲瞳 CloudIris」Kotlin 替代 App、CMake `read_glue` 與 99 項 JVM 單元測試（不含原廠 `.so`） |
| [`tools/okam-cli/`](tools/okam-cli/) | Python CLI：`wake / status / cgi / snapshot / live / listen / talk / firmware / download` |
| [`tools/okam-root`](tools/okam-root) | 透過原廠 CGI 後門取得 RAM 內暫時性 root shell 與讀檔工具（僅限自有裝置） |
| [`tools/okam-hub/`](tools/okam-hub/) | 本地優先事件中心：單一連線取流、2 秒 MP4 環形緩衝、硬碟配額鎖、網頁介面、背景 S3 上傳 |
| [`tools/okam-watch/`](tools/okam-watch/) | 人臉名單監控與誤認率（FAR）評估工具組（含 `clipharvest`、`corpus-far`） |
| [`tools/secret-scan/`](tools/secret-scan/) | 機密與個資防洩漏掃描器（`okam-secret-scan.py`）與 23 組回歸測試 |
| [`firmware/`](firmware/) | 實驗性 BMW1 韌體改寫原始碼（`t31z/`、`hi3861l/`、OTA 打包與燒錄腳本；不含原廠衍生映像） |
| [`research/`](research/) | 可重現的靜態分析腳本（Hi3861L、韌體、雲端）與原創隱私／人臉文獻報告 |
| [`docs/`](docs/) | 完整技術報告、研究過程記錄與科普影片製作管線（`docs/video-production/`），總目錄見 [docs/README.md](docs/README.md) |
| [`design/cloudiris/`](design/cloudiris/) | CloudIris 原創 SVG 圖示與視覺設計 |
| [`hooks/`](hooks/) | Git `pre-commit` 防洩漏檢查掛鉤 |

---

## 快速開始

### 1. 啟用機密掃描掛鉤

```bash
./hooks/install.sh
python3 tools/secret-scan/okam-secret-scan.py --self-test
python3 tools/secret-scan/okam-secret-scan.py --all
```

### 2. 建置與測試 Android 替代 App（CloudIris）

不需原廠閉源 `.so` 即可執行全部 JVM 單元測試：

```bash
cd android-project
OKAM_WAKE_ACCESS_KEY=test-placeholder OKAM_WAKE_SECRET_KEY=test-placeholder \
  ./gradlew testDebugUnitTest
```

若要打包可安裝於自有手機的 APK：

1. 自備授權取得的官方 `com.okampro.oksmart` v3.0.35（versionCode 79）`arm64-v8a` APK。
2. 執行提取與 SHA-256 校驗腳本：
   ```bash
   cd android-project
   ./extract-vendor-libs.sh /path/to/com.okampro.oksmart-3.0.35.apk
   ```
3. 複製 `secrets.properties.example` 為 `secrets.properties`（已 gitignore）並依樣板說明填入常數。
4. 建置 APK：
   ```bash
   ./gradlew assembleDebug
   ```

詳見 [`android-project/README.md`](android-project/README.md) 與 [`docs/APP_SIGNING.md`](docs/APP_SIGNING.md)。

### 3. 執行 Python 工具組測試

所有工具皆透過 `tools/okam_creds.py` 讀取 `OKAM_*` 環境變數或未進版控的設定檔，不將帳密寫入程式碼。

```bash
# okam-hub 單元測試
cd tools/okam-hub
pip install -r requirements.txt pytest httpx
pytest -q -k "not test_e2e_rtsp"

# okam-watch 單元測試（需 numpy、opencv-python-headless）
cd ../okam-watch
for f in tests/test_*.py; do python3 "$f"; done
```

---

## 法律與隱私合規提醒（針對 `okam-watch` 與共用空間攝影機）

在集合住宅共用走廊或梯間架設攝影機或進行人臉辨識，於不同司法管轄區均涉及高度隱私權、個資法與公寓大廈共用部分財產權風險。本倉庫收錄了針對台灣地院判決（包含隱私期待與民法第 767／821 條共用部分拆除見解）的法規查證報告：

- [台灣私人監控與人臉辨識法源報告](research/tw-privacy/TAIWAN_PRIVATE_SURVEILLANCE_FACIAL_RECOGNITION_REPORT.md)
- [人臉名單監控可行性與法規分析](docs/FACE_WATCHLIST_FEASIBILITY.md)

實務部署前請務必確認空間權屬、取得相關當事人之明確書面同意並遵守當地法規。

---

## 授權條款

本倉庫之原創程式碼、腳本、設計圖與技術文件以 **[MIT License](LICENSE)** 釋出。未納入散布之原廠二進位、第三方開源參考與論文資料保留各自原授權，詳見 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
