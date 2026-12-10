# 專案現況 — 2026-09-15（環境遷移註記 2026-09-11）

本頁整理本次案件已完成的功能與證據範圍。裝置為 Xiaomi Android 13、測試相機 BMW1；結論不自動適用所有韌體與機型。

> **2026-09-11 環境遷移**：專案已由 Windows 搬移至 Kali Linux（WSL2）的 `~/O-KAM-PRO`，
> 並移除 Windows 執行環境（內嵌 JDK 與 Python venv）改用 Linux 對等版本。
> 上表的驗證結論**不受影響**——它們描述的是裝置與 App 行為，不是執行環境；
> 但下表所列的實機驗證都是在 Windows 環境下完成的，尚未在 Linux 環境重新建置與安裝
> （2026-09-15 已完成 Linux 建置，見下方待辦表）。
> 權限、符號連結與裝置節點的處置詳見 [遷移紀錄](MIGRATION_LINUX.md)。

> **2026-09-15 補充**：Linux 建置已實際執行（見下方待辦表），SD 歷史錄影回放已實機驗證
> （由 **Pi 端 Python/CS2 客戶端**完成；Android 端同一路徑的修正未上實機）。
> 同一輪也發現兩件事，兩者都會影響「已驗證」的效力：Pi 主機每 10–15 分鐘重開機
> （見本機維運紀錄），以及手機上安裝的 APK 早於 09-15 的原始碼修正
> （見「實機跑的不是修正後的建置」）。

> **2026-12-06：CloudIris 登入／雲端閘道失效修復、Python 工具同步與 Android 16 SD 回放全綠修補（L3 實機驗證完成）。**
> 對照實機上的原廠 O-KAM Pro **v3.0.43**（`versionCode=834`）與 live 雲端探測，確認先前 CloudIris 無法登入／查不到雲端事件源自兩項獨立原因，並於同一輪實機驗證中修復 Android 16 媒體解碼器的 SD 回放全綠問題：
>
> 1. **雲端閘道強制 `client_uuid` 與 `auth-center` JWT（L3 實測）**：Eye4 閘道已升級簽發 RS256 JWT（`iss: "auth-center"`、`kid: "at-key-2026-09"`、2 小時效期＋`refresh_token`），`POST /user/login/auto` 若缺漏 `client_uuid` Header 會回 `HTTP 200 {"msg":"参数不正确","code":10001}`。已在 `AppPreferences` 產生並持久化 `client_uuid`；`Eye4Api`、`CloudEventRepository`、`CloudVideoRepository` 全面帶入 `client_uuid`、改依 `/user/summary` 的 `dbArea` 動態選用 `https://api-gateway-{dbArea}.eye4cloud.com`，並預留解析 `access_token`／`refresh_token`／`expires_in`。同步補齊 `tools/check_cloud_endpoints.py`、`tools/okam_cloud_photos.py`、`tools/okam_cloud_events_all.py` 與 `tools/okam-watch/lib/cloudtrigger.py`（`check_cloud_endpoints.py` 實測 **5/5 OK**，含 `dbArea=2` 與 `jwt=yes`）。
> 2. **未勾選「記住登入」時被靜默踢回登入頁（L2＋L3 實測）**：`cbRemember` 預設未勾選，或 Keystore 降級時 `CredentialStore.save()` 會刪除磁碟密碼，導致 `DeviceListActivity.refresh()` 讀不到密碼立刻 `signOut()` 退回 `LoginActivity`。改由 `AppSession` 保存當次記憶體會話憑證、`AuthRepository` 暴露 `activeUsername`／`activePassword`（不強依賴磁碟 `EncryptedSharedPreferences`）。
> 3. **Android 16（API 36）`c2.mtk.hevc.decoder` SD 回放全綠修補（L3 實機視覺驗證）**：在 Android 16（`Redmi Note 11 Pro+ 5G` / `pissarropro`）實測 SD 回放時，硬體 HEVC 解碼器在首次解析位元流、將 `raw.pixel-format` 由 `34` 切換為 `271` 時，會沖刷丟棄 `INFO_OUTPUT_FORMAT_CHANGED` 之前已送入的所有影格（`flushed work; ignored`／`Discard frames from previous generation`）。即時串流 2 秒後有下一張 IDR 可自癒，但短 `_010` 事件片段只有開頭一張 IDR，導致後續 P-frame 殘差疊在全零 YUV 上呈現全綠 `(0, 92, 0)`（對比拉伸可見秒數殘影）。已於 `AnnexBFlags` 實作 HEVC SPS 解析度讀取與 `csd-0`/`csd-1` 擷取，並於 `H264SurfaceDecoder` 以實際解析度＋`csd-0` 初始化、在首次 `INFO_OUTPUT_FORMAT_CHANGED` 後重送開頭關鍵幀與緩衝影格（上限 32 幀）、改讀 `crop-*` 輸出真實解析度。
> 4. **實機 L3 驗證結果（2026-12-06，release 簽章建置，SHA-256 `e5e41972…`）**：
>    - 單元測試 **109/109 通過**（含 `AppPreferencesTest`、`Eye4ApiTest`、`ReplayCodecDetectionTest` 新增測試）；`okam-watch` 雲端單元測試全數通過。
>    - 未勾選記住登入 → 成功進入裝置清單（`remember=false encrypted=true`）；
>    - 勾選記住登入 → `am force-stop` → 冷重開自動靜默登入並進入裝置清單；
>    - 雲端事件查詢 → 持久化 `client_uuid`、`api-gateway-2` 認證成功（`hasAT=true hasRT=true`），載入當日 13 筆事件與 640×360 快照；
>    - 即時預覽 → 完整顯色，烙印時間戳 `2026-12-06 13:06:39`，狀態徽章正確顯示 **`即時 · 2304×1296`**；
>    - SD 卡歷史回放 → 掃描 64 頁／12,657 筆／126 天，點選 `20261206060723_010.mp4` 播放，畫面完整顯色且左上角烙印時間戳 **`2026-12-06 06:07:23`** 與檔名一致（手機牆鐘為 `13:07`）。

> **2026-09-19：Android 端已上實機，並修好三個只有手機才會遇到的問題。**
> 手機（Xiaomi 21091116UG / Android 13）以本樹建置的 APK 對真相機驗證：SD 清單讀到
> **52 頁、10,396 筆、48 個日期**，2026-09-19 當天 **16 段**；點選錄影後畫面顯示的是
> **帶烙印時間戳的歷史畫面**（`2026-09-19 07:22:44`，與檔名一致），不是即時轉發。
> 過程發現並修正：
>
> 1. **相機每個 P2P session 只服務一次回放**（§4.2 的契約）。實測同一 session 的第 2–6 次
>    回放全部零位元組，而每個 session 的第一次都成功。App 過去整個生命週期只用一個
>    session，所以第二次之後的播放必定失敗。現在回放前會重開 session，重開後第二次
>    回放取回 **561,523 bytes** 並完成解碼。
> 2. **codec 嗅探讀錯會賠掉整段影片**：SD 回放是 HEVC，但舊判定只讀 payload 的第一個
>    byte，HEVC type 4（`0x08`）與 type 1（`0x02`）會讀成 AVC 的 PPS／slice，解碼器因此以
>    H.264 建立、下一幀才重建為 HEVC——重建丟掉參考幀，而 1 秒事件片段沒有第二個
>    key frame，畫面就停在上一段的末幀。現在改讀整個 payload 的 NAL 標頭，並要求 AVC
>    的結構性 NAL（SPS/PPS/IDR 且 `nal_ref_idc != 0`）才判為 AVC。
> 3. **「讀不到」不等於「卡是空的」**：相機在回放後約 50 秒內不回應 channel-0 寫入
>    （實測 `writeCgi failed`），舊版畫面會說「相機記憶卡上沒有錄影」——當時卡上有
>    10,396 個檔案。未讀到清單現在標記為 truncated，畫面據此要求重連後重試。
> 4. **全綠畫面**：回放串流在影片記錄之間交錯著**音訊記錄**（同為 32 byte 標頭，但
>    payload 完全不是 Annex-B）。即時通道靠標頭的 class byte 分辨，通道 4 的那個 byte
>    是記錄索引，所以舊規則「payload 非空即為影像」把音訊送進了 HEVC 解碼器，畫面就
>    變成「亮度正確、色度全失」的綠色。`VideoFrame.isVideo` 現在要求 payload 內真的
>    有 Annex-B NAL；同一段影片（`20260919072244_010.mp4`）修正後正常顯色（`rendered
>    frame #150`）。另外兩條路也會把綠色放上同一個畫面，一併關閉：解碼器在收到
>    VPS/SPS/PPS 之前不再顯示任何圖片（每個通道都一樣），以及選取片段後播放器只接受
>    通道 4 的記錄——即時畫面在 SD 畫面開啟當下還在排空，曾被當成「回放畫面」。
>
> 5. **下載的兩個獨立問題**：下載也是一次回放，卻沒有像播放那樣先重開 session，所以最常見的
>    「先看再存」會排在前一次回放的 recovery 之後而失敗；此外時間預算是用「影片長度 ×3」估算，
>    但真正要搬的是**檔案大小**（手機實測約 61 kB/s，Pi 端 CS2 只有 4.5 kB/s）。現在下載會
>    重開 session、依大小給預算、等待相機 recovery 後再試一次，並在等待時顯示進度。
>    實測：事件片段 56 幀／3.73 秒、5 分鐘片段 4,506 幀／300.4 秒，兩者都抽出 MP4 以 ffprobe
>    驗證，解碼幀烙印與檔名一致。
> 5b. **AAC 音軌已加入（2026-09-20 實機驗證）**：回放串流交錯的音訊記錄以 class byte
>    `0x09` 標記、payload 是裸 AAC（8 kHz 單聲道，第一筆是 `libfaac` 軌道標頭），現在寫入
>    第二條 `mp4a` 軌。兩道重複抑制缺一不可——位置比對，以及「音訊不得比它伴隨的影像更長」：
>    同一段 5.6 秒片段在三個階段分別是 **45.6 秒 → 32.0 秒 → 6.66 秒**。抽出的檔案為
>    `hevc 2304x1296` ＋ `aac (LC) 8000 Hz mono`，85 影像幀／5.667 秒、52 音訊幀／6.656 秒，
>    兩者解碼無誤，`volumedetect` 讀到 `mean_volume: -16.0 dB`（是真的聲音，不是靜音）。
> 6. **相機同時只服務一個 P2P 客戶端**：Pi 上的 `okam-watch` 在跑時，手機連一個 CGI 都寫不出去
>    （`writeCgi failed`）、SD 清單讀不到；把 Pi 端服務停掉後手機立刻正常。App 現在對
>    `state=8`（相機忙碌）會間隔 5 秒重試連線 3 次。
> 7. **解碼器的開場記錄現在會記錄 NAL 組成**（`record #1 flags=1 nals=VPS(32),SPS(33),PPS(34),IDR(19)`）：
>    「畫面不對」沒有其他線索，而沒收到 parameter sets 的解碼器會產生同樣的綠畫面。
>
> 另外，SD 畫面不再以「今天」為預設答案：相機清單是唯一知道哪些日期有錄影的來源，
> 查詢的日期沒有錄影時改顯示最新有錄影的那一天，並在畫面上說明。詳見
> [P2P SD 回放 §8](P2P_SD_PLAYBACK.md)。

| 功能／問題 | 狀態 | 證據與限制 |
| --- | --- | --- |
| 雲端登入與事件查詢 | 已實機驗證 | API token 交換 gateway token；9/4 查到 36 筆、9/5 查到 34 筆；是當次查詢值 |
| 雲端事件**全日期**批次下載 | 已完成並實測 | 2026-09-13：31 天、1528 筆，成功 1505 張、失敗 0；工具 `tools/okam_cloud_events_all.py` |
| 雲端事件的實質保存窗口 | 實測為 **30 天** | cover 簽名 = 事件時間 + 30 天且不重簽；過期後 403 為簽名失效，非風控。本次 23 筆在執行前數小時過期，無法補救 |
| Cloud 縮圖 → 看圖 → 儲存 | 已完成並重新安裝 | 保存原始 JPEG，實測 640×360、10,864 bytes；MediaStore `DCIM/O-KAM/`、pending=0 |
| 即時預覽 | 已實機驗證 | 硬體 HEVC 解碼輸出 2304×1296、持續渲染數百幀 |
| 預覽返回／背景恢復 | 短程回歸通過 | SD 瀏覽返回、Home 返回、重新進入相機；不是長時間穩定度測試 |
| 原生 decoder 崩潰 | 重啟後恢復 | 獨立 decoder probe 重現並在重啟後通過；Zygote 映射與磁碟差異來源仍未知 |
| SD 目錄、播放／下載程式 | 已實機驗證（Pi 2026-09-15；**Android 2026-09-19**） | `livestream.cgi?streamid=17&` 起頭、`streamid=4&filename=<bare>&offset=<sec>&download=1&` 取回，媒體走 **P2P 通道 4**；以解碼幀烙印的時間戳確認內容是歷史畫面。`offset` 被接受但**被忽略**，每次都從片段開頭重播。Android 端同日對真相機驗證：清單 52 頁／10,396 筆、當天 16 段，播放畫面帶 `2026-09-19 07:22:44` 烙印時間戳。實機驗證腳本 `android-project/verify-sd-ui-flow.sh`。詳見 [P2P SD 回放](P2P_SD_PLAYBACK.md) §8 |
| SD 卡內容盤點 | 已實測（2026-09-15；09-19 複核） | `RecordCount=10312`→**10396**、52 頁 × 200 筆，涵蓋 2026-08-03 → 09-19（48 個日期）；`_100` 是 5 分鐘連續片段，`_010` 是短事件片段。只讀 `PageIndex=0` 會剛好拿到 200 筆、看起來完全正常 |
| SD 回放的 session 契約 | 已實機量測（2026-09-19） | 同一 P2P session 的第 2–6 次回放全部零位元組、`result= 0;`；每個 session 的第一次回放成功。App 現在回放前重開 session（重開後取回 561,523 bytes） |
| 事件片段重判（clip recheck） | 程式已完成並測試，**未對實機執行** | watcher 判定不足時只 INSERT 一列，`okam-clipworker` 重播 `_010` 並多幀重判；136 項檢查通過。**事件↔片段對應性尚未量測**，故預設 observe 模式（只寫 `clip_requests`）。詳見 [事件片段重判](EVENT_CLIP_INTEGRATION.md) |
| 即時預覽的通道釋放與 reader | 已上實機（2026-09-19 建置） | `startStream` 先送 `streamid=17&`、`client_read` 狀態 0 不再視為致命、reader 結束時清除 running 旗標；本輪再修 session 交換前必須 join reader（交換後曾見所有通道 `status=-13`） |
| Raspberry Pi 主機穩定性 | 已發現，未修復 | 73 分鐘內 6 次重開機（19:19–20:32），其中一次日誌最後一行是 `Undervoltage detected!`；journald 已改為持久化 |
| 音訊、控制、本地 MP4、截圖 | 原始碼有相關實作 | 本次未逐項實機驗收；SurfaceView 截圖尺寸不等於完整感光元件解析度 |
| Android 9 以下照片儲存 | 已實作、未實機測試 | 舊版儲存權限與 MediaScanner 分支 |
| 雲端高解析歷史原圖／錄影 | 本帳號**未開通雲端存儲** | `basicInfo` 回 `isOpen:false`（`没开通云存储`），`/UCS/video/*` 因此永遠不會被呼叫；本機 `/push/fileid` 亦回空。原始證據 `research/cloud-ucs/evidence/cloud_service_api.json`，判讀見 [雲端影片研究](CLOUD_VIDEO_UCS_RESEARCH.md) §2.6 |

## 影像尺寸的界線

Cloud 卡片、看圖與相簿儲存使用同一份事件 `cover` JPEG；在本機就是 640×360。卡片只是縮小顯示，點開可看完整 640×360，不會產生更多細節，也沒有放大重編碼。2304×1296 是即時串流解碼輸出，並非已找到相同事件的高解析歷史照片。

## 後續工作的驗收標準

SD 下載需確認畫面與指定歷史時段一致，驗證可播放、片長、時間戳與完整性；僅有 CGI `result=0`、收到幀或產生 MP4 檔均不足。繼續 SD 工作前先核對官方攔截中的參數與 channel，再用獨立可辨識的歷史畫面比對。

**這套標準已於 2026-09-15 滿足**（由 Pi 端 Python/CS2 客戶端）：以解碼幀烙印的時間戳確認畫面與指定的歷史時段一致（同一檔案在 `offset=0` 與 `offset=150` 取回的 JPEG 位元組完全相同，證明 offset 未被採用）。當初之所以要訂得這麼嚴，正是因為 `streamid=4` 不加 `download=1` 會靜默轉發即時畫面——`result= 0;` 與真實的 2304×1296 影格它都有，只有畫面內容能拆穿。

Cloud 本次需求已完成，詳見 [UI 驗證](CLOUD_PHOTO_UI.md)。建置與安裝方式見 [Android README](../android-project/README.md)。2026-09-05 的文件審理只修改文件，未重新建置或安裝 APK（Linux 建置是 09-13 之後的事，見下方待辦表）。

品牌更新：App 顯示名稱已改為「雲瞳 CloudIris」，採鏡頭結合雲朵、電光青與霓虹紫；SVG 與 Android 圖示對應見 [設計原稿](../design/cloudiris/README.md)。

全介面更新：採用統一深色與低調青紫設計，Cloud 改為雙欄照片牆。詳見 [改版紀錄](UI_REDESIGN.md)。

資安評估：原廠雲端與 P2P 連線架構的已驗證安全隱患（裸 MD5 帳密、裝置列舉回吐 P2P 密碼、XOR 混淆加密、寫死於公開 SDK 的喚醒金鑰等），詳見 [資安風險分析](SECURITY_ANALYSIS.md)。

## SD 歷史回放是怎麼確認的（2026-09-15）

長期以來「歷史媒體匯出」被認為不通，原因是兩個互不相關的誤解，而兩者都會產生看起來很合理的 `result= 0;`：

1. 回覆其實走 **P2P 通道 4**，不是媒體通道 1；
2. CS2 session **沒有背景 reader**，只輪詢 `_channel_buffers` 的呼叫端永遠收不到東西，相機接著就不再回應。

正確順序是 `streamid=17&`（前導）→ `streamid=4&filename=<bare>&offset=<sec>&download=1&`（開始回放）→ `streamid=17&`（停止）。檔名必須是清單回傳的**裸檔名**，加日期目錄前綴會讓相機完全不回應。通道 4 的封包是 32 位元組標頭加原始 HEVC Annex-B，與影像通道同形；長度為 0 的是開頭的 metadata 封包，尾端封包經常在傳輸中被截斷，要當成串流結束而不是照 `len()` 硬切。

傳輸**不是即時、也不是快轉**：實測約 4.5 kB/s，主碼流下約「3 秒牆鐘換 1 秒影片」，5 秒片段要跑約 15 秒。再加上每次回放之後相機約 **50 秒**不再回應，且**約三次回放會有一次回零封包**——所以回放是昂貴且不可靠的操作，不能當成隨手可用的查詢。

## SD 卡的實際內容（2026-09-15）

10,312 筆錄影、52 頁（`PageSize=200`），涵蓋 2026-08-03 → 09-15，約六週。清單**新到舊排序、每頁 200 筆**，只讀 `PageIndex=0` 會剛好得到 200 筆、看起來完全健康——這個失敗不會自己現形（`SdReplay.recordings()` 現在預設走完所有頁）。

| 後綴 | 2026-09-15 數量 | 範圍 | 大小 | 意義 |
| --- | --- | --- | --- | --- |
| `_100` | 第 0 頁 137 筆，全卡約 10,200 筆 | 2026-08-03 → 09-08 22:51 | 3–13 MB | 5 分鐘連續片段 |
| `_010` | 63 筆 | 2026-09-08 23:32 → 09-15 12:34 | 66 KB – 1.3 MB | **短事件片段** |

相機在 2026-09-08 22:51 之後停止連續錄影，此後只寫事件片段；66 KB 的 `_010` 約為 4 秒影片，也就是 App 播放的那種「五秒片段」。兩種片段用同一道命令回放，都已用解碼幀的時間戳各自驗證過。

## 事件片段重判（event-clip recheck）

即時判定不足時（擷取降到 640×360，或偵測到人臉但全部過不了品質閘門），相機通常已經寫了一段涵蓋該時刻的 `_010` 片段；那段片段能以 2304×1296 重播數十幀，是比單張即時畫面好得多的輸入。作法是：watcher 只對 `clip_requests` 插入一列（單一 INSERT，不碰相機），由獨立的 `okam-clipworker` 服務取最舊的待辦、找回放、重判、記錄。

**這一版預設是 observe 模式**：只寫佇列，不改事件、不發通知。原因是**事件與片段的對應性從未被量測**——watcher 的觸發條件與相機的移動偵測是兩套不同系統，可能不一致、可能延遲、可能根本沒有片段。先收集 `clip_delay_s` 分布、`no_clip` 佔比與「多幀判定 vs 即時判定」的差異，資料支持之後才切到 live。程式已完成並通過 136 項檢查，**但從未對真相機跑過**。

回放期間相機不接受連線，watcher 會把它讀成「相機失聯」而告警，所以 worker 事前在 `meta` 寫入 `blind_until`。這個盲窗以**最壞情況**估算為 **524 秒 ≈ 8.7 分鐘**，比 `min_interval`（600 秒）的大部分還長——刻意保守，因為中途過期的盲窗會產生正是 §4 要防的那種假告警。推導見 [設計文件](EVENT_CLIP_INTEGRATION.md) §4。

## Raspberry Pi 主機（okam-watch 的執行環境）

`okam-watch` 跑在 Raspberry Pi 上。這一輪發現它**每 10–15 分鐘重開機**：journald 改為持久化之後，73 分鐘內記錄到 6 次開機（19:19–20:32），其中一次的最後一行是 `Undervoltage detected!`。同一份紀錄也解釋了為何開機時間戳彼此矛盾——RTC 在每次斷電後重置，NTP 還沒校正就寫下第一批日誌。

這件事的意義不只是硬體：detached job 留下 0 byte 日誌、擷取幀消失、worker 行程無聲消失、SD 回放「間歇性」只收到 81／6／0 個封包——**這些症狀原本全被當成軟體 bug**，實際上主機正在動作中途死亡，而證據隨每一次重開機被清掉（Raspberry Pi OS 預設 journald 為 volatile）。因此「跨重開機測到的回放吞吐量」不能歸因給相機；要等主機穩定後重量。

## 環境遷移後的待辦

| 項目 | 狀態 |
| --- | --- |
| 在 Linux 重新建置 APK | **已完成**。Android SDK 位於 `/home/kali/android-sdk`；2026-09-20 再建置 debug APK（含 AAC 音軌與 SD 畫面修正），單元測試 **99 項全數通過**（11 個測試類別、0 失敗，`app/build/test-results/`） |
| Linux venv 的 Frida 攔截流程實測 | 未執行。工具已安裝並可載入，但未對裝置重跑 |
| 原 Windows 腳本 → `.sh` 的行為等價驗證 | 語法檢查通過；未逐一實機執行比對 |
| 把 09-15 的修正建置並安裝到手機 | **已完成（2026-09-19）**。以手機既有簽章金鑰（Windows debug keystore）重簽 debug APK 後就地更新，SD 清單、播放與 session 重開皆對真相機驗證 |

### 手機上的建置現在是哪一個（2026-09-19）

原先是這樣：`auto-deploy.sh` 與 `run-*.sh` 一律安裝 `app/build/outputs/apk/debug/app-debug.apk`，而該檔的建置時間是 **2026-09-14 19:56**，09-15 的修正原始碼 mtime 是 **09-15 13:25–22:57**——那些修正當時只存在於工作區，**沒有進到手機上的 APK**。實機上跑的是 09-16 00:04 簽章的 release 建置，它含 09-15 的通道修正，但不含 09-16 的 `PageCount` 列舉修正。

2026-09-19 已補上：以本樹重新建置，並用**手機上既有 App 的同一把簽章金鑰**（`/mnt/c/Users/<user>/.android/debug.keystore`，SHA-256 `e5e41972…`；本機 Linux 的 `~/.android/debug.keystore` 是另一把，直接安裝會 `INSTALL_FAILED_UPDATE_INCOMPATIBLE`）簽章後 `pm install -r`，因此 App 資料與登入狀態都保留。

流程是先在 debug 建置上以 `TestHarnessActivity` 做可重複的協定量測，確認修正成立後，再以 `./gradlew assembleRelease` + `sign-release.sh` 產生與手機同簽章的 release APK 安裝為最終狀態（`pkgFlags` 無 `DEBUGGABLE`，即非 debug 建置）。release 建置上實測 SD 畫面：清單可讀、點選後畫面顯示 `播放中 · 20260919083409` 與該段錄影的畫面。事件片段重判（observe 模式）仍未對真相機跑過。

---

## 原廠 App 更新（3.0.35 → 3.0.36）對本專案的影響

**結論：不需要跟著改。** 但有一個潛在風險值得追蹤。

手機上的原廠 App 在 2026-09-13 被發現已是 **3.0.36**，比本專案分析過的 3.0.35 新
（差異詳見 [JNI_BINDINGS §8](JNI_BINDINGS.md) 與 [PROTOCOL §2.6.1](PROTOCOL.md)）。
逐項核對我方的依賴：

| 我方依賴 | 3.0.36 的變化 | 影響 |
| --- | --- | --- |
| 打包的 `libOKSMARTPPCS.so`（3.0.35） | 原廠換成新版，連線路徑重寫 | **無**。JNI 介面完全沒變，而 App 是走 JNI |
| 帳號流程 5 條端點 | — | **無**。實測全部存活 |
| P2P 目錄、VUID、喚醒服務 | — | **無**。實測全部存活 |
| 喚醒金鑰 | **未更換**（同一檔案仍在 3.0.36） | **無** |
| 原廠移除的 `/device/v3/share/*` | 移除 | **無**。我方從未使用共享功能 |

### 已實測（2026-09-13）

`tools/check_cloud_endpoints.py` 以**不需要帳號**的方式探測我方依賴的每一條路由：
用無效輸入呼叫，再把回應訊息與「亂打路徑」的對照組比較。

> 這裡有個容易誤判的地方：`/user/summary` 對無效帳號回 **HTTP 404**
> `{"msg":"User does not exist"}`，而亂打的路徑也回 **404**
> `{"msg":"Invalid Path"}`。**狀態碼分不出來，只有訊息分得出來。**
> 工具因此在解讀其餘結果前，會先確認對照組符合預期。

結果：8 條路由（含對照組）全部存活，五個主機的 DNS 也都正常。

### ⚠️ 潛在風險：我方用的是原廠已經不用的舊端點（2026-12-06 補充校正）

> **2026-12-06 校正**：重新檢視 v3.0.43 `libapp.so` 確認 `/auth/getToken`、`/auth/refreshToken`
> 屬於 `app_joyinside`（JoyAI 服務），並非 O-KAM 帳號登入路由；O-KAM 自身仍使用 `api.eye4.cn` 與
> `api-gateway-{dbArea}.eye4cloud.com`，只是後端於 2026 年底上線 `auth-center` RS256 JWT，
> 並在 `POST /user/login/auto` 強制要求 `client_uuid` Header（詳見 [PROTOCOL §2.6.2](PROTOCOL.md)）。
>
> 經典端點（`/user/summary`、`/login/token`、`/PC/device/show`、`/user/login/auto`）於
> 2026-12-06 實測仍全部可用，但未來若後端停用舊 `data.token` 而全面改用 `Authorization: Bearer <access_token>`，
> CloudIris 已預先在 `Eye4Api` 解析 `access_token`／`refresh_token`／`expires_in`，屆時可直接銜接。
> 若某天登入再次失敗，**先跑 `tools/check_cloud_endpoints.py`**（需帶入或由其自動產生 `client_uuid`），
> 它會直接指出是哪一條路由或欄位發生漂移。
