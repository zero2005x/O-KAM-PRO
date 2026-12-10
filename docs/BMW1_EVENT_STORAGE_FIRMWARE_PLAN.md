# BMW1 門鈴韌體改寫與事件雲端儲存遷移計畫

2026-12-06｜適用於自有 O-KAM Pro／BMW1，研究映像版本 `48.101.170.15`。本次以唯讀方式核對專案文件、韌體與程式碼。以下里程碑是待執行工作。

## 1. 要達成的結果

有人按門鈴或觸發 PIR（被動紅外線感應）時，BMW1 自己產生一張 JPEG 和一段可播放的短片。使用者可以指定保存在家中，或送往自己控制的雲端帳號。切換供應商應能在設定頁完成。指定目的地故障時，事件先保留在本地，外部連線維持原有的限制。

建議第一版沿用家中 Raspberry Pi 4 的 `okam-hub`，讓相機只連這台 Pi，由 Pi 上傳至私有的 AWS S3 臺北儲存桶。若相機本身必須直接連雲端，第 4 節另有相機直傳的設計。臺北是便於驗收資料落地區域的建議值，使用者可以指定其他區域。

### 今天就要停止新增外傳

可先在家用路由器把相機放入獨立的 IoT 網段，阻擋該網段所有 IPv4、IPv6 對外連線，並讓已建立的對外連線失效。只開給本地 Pi 和必要的本地 DHCP、DNS、校時服務。若無法立即確認隔離生效，暫時讓相機離線。同步檢查 Pi 與手機是否仍有會把新影像轉交原廠的工作。用無個資測試畫面驗證按鈴、PIR、睡醒及重開機後的狀態。

這會影響目前依賴 Eye4 的遠端喚醒、影像與推播。斷外網時 SD 錄影能否獨立運作，應以按鈴後讀回的新檔驗證。隔離規則應跨重啟持續生效，因為舊韌體重新連網後會否補送先前事件仍未知。原廠既有副本要另行處理，歷史下載連結到期只代表該連結失效。

## 2. 專案證據與尚缺的能力

| 項目 | 已知事實 | 對改寫的影響 |
|---|---|---|
| 事件照片（T7，L3 歷史實測） | 2026-09-13 的批次從 1,528 筆事件下載 1,505 張 640×360 JPEG。事件封面的下載端點屬阿里雲 OSS 香港區 `oss-cn-hongkong`。 | 即使影片方案未開通，照片也曾進入原廠雲端。資料只能定位這條封面讀取路徑，原始寫入端與其他副本所在地仍未知。 |
| 事件影片（T7／T8） | 2026-09-15 測試帳號的雲端錄影狀態為 `isOpen: false`。BMW1 的 SD 歷史影片已實機回放。 | SD、本機即時影像和原廠雲端影片是三份不同的證據。今天的訂閱與逐事件上傳狀態仍待量測。 |
| 媒體程式（T2／T3，L2 本輪核對） | 韌體 SHA-256 前 16 碼為 `9390bee2aefeda95`，`encoder` 為 `023518f571e323a1`。在後者的檔案位移 `0x30da30` 讀到 `HumanJpegDataLen`，`0x3139d0` 讀到 `AlarmRecordUploadToCloudServerProc`，並找到 `IMP_Encoder_GetStream`。 | 有拍照、取流與上傳工作的靜態線索。這些名稱無法單獨證明目前啟用哪些上傳，也沒有證據可把目的地直接改成 S3 或網路硬碟。 |
| 板子與區網（T2／T4／T5） | T31Z、GC2063、8 MiB SPI NOR、4 MiB rootfs 分區、64 MiB DDR（Linux 40 MiB、保留 24 MiB）。原廠站點模式的 RTSP 實測未提供服務。既有取流使用 Eye4 喚醒與 P2P。Hi3861L 管理低功耗 Wi-Fi，離線睡醒的完整行為待驗。 | 把 PIR 喚醒、回到睡眠、重連家中網路及取像列為相機端工作。以電池門鈴的事件推送為第一版，不預設可以全天拉流或取得事前畫面。 |
| T31 SDK（L2 本輪核對） | 現有 SDK 副本標為 1.1.1，有 `imp_encoder.h`、JPEG 與錄影範例。範例 Makefile 的 uClibc 設定引用 `libimp.a`、`libalog.a`，這份副本沒有 `lib/`。 | 先確認可合法使用且相容的函式庫、MIPS 工具鏈和 GC2063 板級設定。單靠這份 SDK 標頭尚不能產生已驗證可上機的錄影程式。 |
| 家中 Pi（T8，程式已核對） | hub 已有 SQLite 事件索引、JPEG／MP4 檔、背景 S3 上傳及播放介面。現有 `POST /events` 接受觸發參數，由 hub 取像。`UploadQueue` 是記憶體佇列，上傳工作失敗最多嘗試兩次。 | 要新增接收相機檔案的介面，以及重開機後可恢復的上傳紀錄。現有 RTSP 合成測試無法證明 BMW1 能走這條新路。 |

L3 表示專案曾對實機或自有帳號取得結果，L2 表示可從現有檔案重現。照片與影片的歷史結果均不代表本次有連上相機。[專案交接](AGENT_HANDOFF.md) · [事件照片](CLOUD_PHOTO_DOWNLOAD.md) · [影片方案與香港端點](CLOUD_VIDEO_UCS_RESEARCH.md) · [SD 回放](P2P_SD_PLAYBACK.md) · [站點模式 RTSP 實測](CGI_REFERENCE.md) · [阿里雲區域表](https://www.alibabacloud.com/help/en/oss/user-guide/regions-and-endpoints)

硬體、SDK 與 hub 的核對位置見 [韌體研究](FIRMWARE_ANALYSIS.md)、`research/ingenic-t31-sdk/samples/libimp-samples/Makefile`（第三方 SDK 未納入公開版）、[hub 事件入口](../tools/okam-hub/hub/api.py)、[S3 儲存實作](../tools/okam-hub/hub/storage.py) 和 [背景上傳佇列](../tools/okam-hub/hub/uploads.py)。

## 3. 改寫哪一層

| 元件 | 第一版的工作 | 驗收時看什麼 |
|---|---|---|
| BMW1 的 Linux 使用者空間 | 以自有程式管理按鈴／PIR 事件，透過相容的 Ingenic IMP 媒體介面產生 JPEG 與硬體編碼影片，先寫 SD。原型階段量測由觸發到首張可用畫面的延遲。 | 喚醒、取像、保存、回睡四步能在封鎖 WAN 的環境完成。短片有可解碼首幀、正確時長與時間戳。若需音訊，另驗音畫同步。 |
| 系統啟動與 Wi-Fi | 第一版沿用既有開機、核心、感光元件驅動與 Hi3861L，逐項查驗開機時對原廠 `encoder` 的依賴。正式映像以自有事件服務接管取像、錄影和網路工作。 | 在原廠雲服務無法連線的情況下，冷開機、配網後重連、PIR／按鈴喚醒、校時與休眠均可重現。以路由器觀測含 Wi-Fi MCU 在內的整台裝置。 |
| 相機到 Pi | 新增區網 HTTPS 媒體接收端，相機以每台獨立身分上傳。以同一事件識別碼配對 JPEG、短片、觸發類型與校驗碼。Pi 驗證並完成持久化後才回執；回執遺失可重送。 | 斷電、半檔、重送、同名異內容各有明確結果。重送完整相同檔案只產生一份有效紀錄，衝突檔保留告警。 |
| Pi 到雲端 | SQLite 分別記錄照片與影片的待傳、完成、失敗狀態。重啟可續傳或安全重送。配置本地保留期、配額和空間告警，雲端確認之前保護待傳資料。 | 雲端故障時仍可本地播放。恢復後兩種媒體各自完成；配額用盡時顯示明確的未錄／未傳數，不能顯示為成功。 |
| CloudIris／手機 | 事件列表、縮圖、回放皆從 Pi 取得；需遠端觀看時透過自家 VPN 存取。通知只帶事件識別碼，開圖時再取回內容。 | 停用手機端原廠事件來源後，仍能看到同一筆新事件的照片與短片。 |

第一版以按鈴與 PIR 為觸發來源。先測實際喚醒延遲與每次事件耗電，再決定是否加入人物偵測或事前錄影。Pi 上持續 RTSP 錄影的前滾成績不能直接套用到睡眠中的 BMW1。[既有 hub 實測條件](STABLE_CAMERA_DELIVERY.md)

## 4. 可選的雲端目的地

每台相機只啟用使用者選定的一個目的地，另提供「僅本地」。雲端不可達時保留待傳檔。供應商、帳號、儲存區域及跨區複寫設定分別核對。

| 目的地 | 第一版怎麼接 | 如何確認位置與權限 |
|---|---|---|
| **Amazon S3** | 沿用 hub 的 boto3 上傳，指定私有 bucket 與固定前綴。 | 建議臺北 `ap-east-2`。以 bucket 實際區域、複寫設定和測試物件為準。設定封鎖公開存取及最小必要權限。[區域端點](https://docs.aws.amazon.com/general/latest/gr/s3.html) · [S3 安全設定](https://docs.aws.amazon.com/AmazonS3/latest/userguide/security-best-practices.html) |
| **Microsoft OneDrive** | 新增 Microsoft Graph 上傳，優先使用應用程式專屬資料夾及使用者授權，雲端授權由 Pi 管理。 | 以實際帳號驗證授權範圍、容量及回讀。組織帳號可由管理員查 OneDrive 資料位置；個人帳號若無法取得所在地承諾，保留為便利選項。[App Folder](https://learn.microsoft.com/en-us/graph/onedrive-sharepoint-appfolder) · [組織資料位置](https://learn.microsoft.com/en-us/microsoft-365/enterprise/m365-dr-data-location?view=o365-worldwide) |
| **Google Drive** | 新增 Drive API 上傳，使用 `drive.file`、應用程式建立的事件資料夾及可續傳上傳。 | 在同一授權範圍內回讀驗證。組織帳號可依 Workspace 版本與管理政策確認所在地；一般個人 Drive 的資料夾選擇不足以驗收指定國家。[上傳](https://developers.google.com/workspace/drive/api/guides/manage-uploads) · [OAuth 範圍](https://developers.google.com/workspace/drive/api/guides/api-specific-auth) · [Workspace 資料區域](https://knowledge.workspace.google.com/admin/compliance/choose-a-geographic-location-for-your-data) |
| **Google Cloud Storage** | 若指定要 Google 的臺灣機房，使用 Cloud Storage 單區 bucket，新增對應的上傳實作。 | 臺灣區為 `asia-east1`。建立後查核 bucket 位置與額外備份目的地。[Bucket 位置](https://docs.cloud.google.com/storage/docs/locations) |

**相機直接上雲的版本。** 先做 S3。Pi 核准事件後，分別為該事件的 JPEG 與影片簽發只允許寫入指定物件、有效數分鐘的 HTTPS PUT URL。由相機直接把媒體送到臺北 S3，Pi 再確認物件與校驗碼。預簽 URL 在到期前可重用，重試必須沿用事件識別碼並檢查內容。相機不必保存 AWS 長效金鑰。此模式的網路規則需明確放行指定 S3 端點，其他 WAN 目的地繼續拒絕。[S3 預簽上傳](https://docs.aws.amazon.com/AmazonS3/latest/userguide/using-presigned-url.html)

OneDrive 直傳可由 Pi 建立 Graph upload session，再讓相機使用限時上傳網址。Google Drive 可由 Pi 取得使用者授權並建立 resumable session，先用測試檔驗證相機接手所需的授權、端點、續傳及過期處理。三種直傳都需實測時鐘、TLS 憑證驗證、RAM 峰值、每事件耗電與目的地限制；長效授權留在 Pi，且授權網址不進日誌。若用戶端無法維持這些條件，採 Pi 代傳仍可達成指定雲端的目標。[Graph upload session](https://learn.microsoft.com/en-us/graph/api/driveitem-createuploadsession?view=graph-rest-1.0) · [Drive 可續傳上傳](https://developers.google.com/workspace/drive/api/guides/manage-uploads)

若還希望移除家中 Pi，可把配發短期上傳權限的小型服務部署到自選的雲端區域。資料直接由相機送進指定儲存端；設備校時、離線 SD 佇列、憑證更新與上傳重試都要由相機承擔。此版本須另驗斷網與電池表現。

## 5. 里程碑與決策點

| 順序 | 交付物 | 往下一階段的條件 |
|---|---|---|
| 0．隔離與基線 | 隔離規則、網段出口計數、既有韌體按鈴／PIR／SD 功能表。測試使用無個資場景。 | 確認相機所有對外路徑都受控，記下哪些原廠功能因封網失效。測試中不必重新放行原廠雲。 |
| 1．先讓資料走通 | 在電腦模擬一台相機，將 JPEG 與短片送到 Pi；新增媒體接收、持久上傳佇列。先用本地測試儲存，再以自有目標帳號送一組合成檔。 | 重開 Pi、撤銷授權、恢復連線後可補傳。手機可讀回照片與影片，檔案大小、SHA-256 與來源相符。 |
| 2．證明能自行取像 | 核對工具鏈、函式庫、板級感光元件與低功耗驅動。取得正確依賴後，在相容開發板或已驗證的非持久啟動環境測最小程式。區分開發板成績與 BMW1 成績。 | 能由同一個事件產生有效 JPEG 和可播放短片。若 ABI 或板級 Wi-Fi／喚醒仍不相容，先交付可重現缺口與 Pi 原型，保留既有隔離。 |
| 3．製作映像與建立復原能力 | 離線建置可重現的 rootfs，記錄相依元件、映像大小與雜湊，核對自有服務的啟動順序、看門狗、SD 掛載及校時。壓縮後須符合該板 4 MiB 分區限制，並保留格式與對齊所需空間。同時為同板號備機建立獨立於 Linux 開機的復原路徑，核對原廠映像及該板必要還原資料。 | 復原演練及任何分區寫入另取得明確授權。實際回復到原廠版本，驗證按鈴、取像、SD 與睡眠後，才安排在備機測自製映像。專案目前沒有完成這項演練。 |
| 4．BMW1 實機與長測 | 在隔離網段用實機測改寫後的事件流程，第一輪採 Pi 代傳至 S3。通過後再加入所選的 OneDrive、Google Drive 或相機直傳模式。 | 完成下列 72 小時驗收，分清哪些測項屬於哪台板、哪一版韌體及哪個目的地。 |

復原判斷依據見 [專案交接 §6–7](AGENT_HANDOFF.md) 與 [既有韌體復原評估 §4](FIRMWARE_CODE_EXEC_RESEARCH.md)。專案已有另一款 reCamera 的映像，其開機與硬體結果不能代替 BMW1 驗收。

### 建議驗收門檻

- **原廠雲端外傳。** 在受控網路連續觀測至少 72 小時，涵蓋冷開機、按鈴、PIR、睡眠／喚醒、路由器重啟及斷網復線。Pi 代傳模式下，相機成功建立的 WAN 連線應為零；直傳模式只有選定供應商可成功。分別記下遭阻擋的原廠嘗試、成功對外連線及位元組總數。檢查 Pi 的事件服務與手機也沒有把新媒體送回原廠。
- **資料完整。** 受控測試至少按鈴 10 次、觸發 PIR 10 次，刻意錯開冷卻時間，逐筆核對觸發、照片、可解碼的影片、雲端回讀與手機播放。以同一組檔案驗 SHA-256，分列漏件及原因。
- **離線與故障。** 分別模擬 Pi 離線、雲端離線、上傳中斷、重新開機及儲存空間不足。在預留容量內，恢復後每筆各有一張照片及一段短片；照片成功、影片失敗可單獨補傳。空間耗盡時可查到遺失或跳過的事件。
- **門鈴功能與電池。** 相同條件量測原廠與新韌體的待機耗電、每事件耗電、觸發到首幀及回到休眠所需時間；記錄漏拍、低光與連續按鈴結果。電池續航及事前錄影能力以實測報告呈現。

## 6. 可同時展開的兩項開發工作

### 相機韌體

```text
TARGET: T2 韌體 9390bee2aefeda95、T3 encoder 023518f571e323a1、research/ingenic-t31-sdk
QUESTION: 現有 SDK 與哪些已取得的媒體函式庫匹配，最小 GC2063 拍照及錄影片段能否完成交叉連結？
MODE: static
LIMITS: 離線核對標頭、庫版本、MIPS ABI、感光元件設定及映像容量，不接觸實機
OUTPUT: 依賴清單、可重現的建置結果、仍缺元件與下一項板級驗證
```

### 事件儲存

```text
TARGET: T8 tools/okam-hub；介面依 T2／T3 的 JPEG 與短片需求設計
QUESTION: 能否由模擬相機交出同一事件的照片和短片，經 Pi 重啟後仍完整送達指定儲存端？
MODE: static
LIMITS: 本地開發、合成媒體及本地測試儲存；相機、原廠雲端與個人帳號均保持離線
OUTPUT: 媒體接收介面、可復原的 SQLite 上傳狀態、成對檔案與雜湊的故障重試測試報告
```
