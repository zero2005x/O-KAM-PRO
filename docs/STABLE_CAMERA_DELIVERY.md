# 穩定攝影機交付：現況核實、契約、採購前置與未完成驗收（2026-10-25 更新）

> T8（替代 App／`tools/okam-hub`／現有主機與儲存）的交付主檔。
> 目的：回答「用現有設備完成區網獨立攝影系統，並以實測決定 reCamera＋hub
> 是否足以取代 BMW1」。
>
> **證據分類**（本文件每個結論都應落在其中一類）：
>
> | 標記 | 意義 |
> | --- | --- |
> | **事實** | 可重跑、有輸出／雜湊／檔案可查 |
> | **估算** | 依明示假設推算；假設改變結論就改變 |
> | **推論** | 由部分證據推得，未必窮盡所有路徑 |
> | **待確認** | 缺硬體或需人類決定，本輪無法回答 |
>
> 上一版把「LAN 沒看到相機」寫成「未到貨」、把 9 分鐘 soak 寫成穩定性證據、
> 把 37 事件／日當成容量保證；這些都已改寫。

---

## 0. 結論摘要

| 問題 | 答案 | 分類 |
| --- | --- | --- |
| hub 能否在區網獨立運作？ | 程式與主機端流程已可；相機腿仍待真相機 | 事實（hub）／待確認（相機） |
| 配額是硬上限嗎？ | **在明確定義的範圍內是**：已 admitted 事件保留＋預留 ≤ `quota_gb`；單片段 ≤ `max_clip_bytes`；ring 有獨立位元組上限；磁碟有 `min_free_bytes` 守門 | 事實（測試） |
| 會不會另開相機連線？ | **`ingest=true`（部署意圖）或 ingest 管理該相機時不會**；失敗會明確回報，不再靜默 direct fallback。`ingest=false` 的舊模式才 direct，且會標記 | 事實（程式＋測試＋Pi） |
| S3 掛掉會不會影響區網？ | 不會阻塞事件、查詢、播放、下載；上傳改背景佇列，健康檢查不碰網路 | 事實（測試＋Pi 黑洞） |
| 七天容量夠嗎？ | **取決於事件率與配額**：實際片長契約 15 s（模型用 18 s），6 GB 在 2.5 Mbps 下可持續 **158 事件／日**；2,880／日時只夠 **0.38 天**。6 GB 是可調參數 | 估算（假設已列） |
| reCamera＋hub 能取代 BMW1 嗎？ | **現在不能宣告**：無真相機、真手機、72 h、七天實跑 | 待確認 |
| reCamera 採購 | **未購買**；64 GB 兩個方案與價格已查（§3.2），待使用者選定與授權 | 事實＋待決定 |
| 72 小時驗收 | **未執行** | — |

一句話：**可由程式與本地測試確認的穩定性缺口，本輪已修掉並有回歸測試；
剩下的判準主要是採購、硬體與長時間實測。**

---

## 1. 現況核實

### 1.1 主機與網路（事實）

| 項目 | 值 |
| --- | --- |
| 開發機 | Kali（WSL2，Linux 6.6.87.2），6 vCPU／16 GB，`/dev/sdd` 1007 GB（剩 779 GB） |
| Pi 4 | `<PI_HOST>`，<PI_IP>，Debian 13，kernel 6.18.50+rpt-rpi-v8，4 GB |
| Pi 儲存 | microSD 29.7 GB，已用 12 GB，**可用 17 GB**；無 USB 磁碟 |
| Pi 權限／容器 | `command -v docker` 無；`sudo -n` 需要密碼（無 passwordless sudo） |
| Pi 既有服務 | `okam-watch` web 443／8444、run、clipworker 在跑；未修改 |
| 電源／溫度 | `vcgencmd get_throttled` = `0x0`（2026-10-24 22:00 取樣） |
| tailnet | kali `<TAILSCALE_IP>`、<PI_HOST> `<TAILSCALE_IP>`；手機節點離線 |

### 1.2 相機（事實＋推論＋待確認）

- **事實**：BMW1 在 <CAMERA_IP>、MAC `<DEVICE_MAC>`；本輪量測時
  554／80／443／8080 皆無回應；`okam-watch` 的 `events.db`／`captures` 到 21:00
  仍有寫入，代表喚醒→P2P→取像仍工作。
- **推論**：station mode 目前沒有可用的 LAN 取流路徑；先前 10 分鐘 LAN search
  廣播 0 回應也只覆蓋「睡眠時的 responder」這一條路徑。**這不是「所有路徑都
  不存在」的證明**——沒有改韌體、沒有窮盡其他模式。
- **待確認**：reCamera 是否已購買／到貨。本輪在 LAN（ping sweep、ARP、
  554/80/8080 探測）與 USB 列舉都沒有發現 SG2002 裝置；「沒看到」不等於
  「沒買」，需使用者確認。

### 1.3 部署版本（事實）

| 元件 | 本輪之前 | 本輪之後 |
| --- | --- | --- |
| `tools/okam-hub` | M0（9 測試；無清理、無 UI、無 ingest） | M1.1（46 測試＋1 E2E；配額契約、單一連線、非同步上傳、UI） |
| Pi `~/okam-hub` | 15:21 留下、從未啟動的部署 | 已同步 M1.1＋mediamtx 1.21.2；正式 config 就緒、**未常駐**（相機 `enabled=false`） |

---

## 2. 文件矛盾（以實測為準）

| 文件說法 | 實測 | 處置 |
| --- | --- | --- |
| CLOUDFREE §6：建置阻塞、沒有 image | 同文件 §10 說完成；產物與雜湊存在 | 已改為「已建置；現在阻塞是採購與硬體驗收」 |
| AGENT_HANDOFF P5：建置未做、沒有 image | 映像、INSTALL 雜湊、kernel 字串都可查 | 已更新 |
| AGENT_HANDOFF T8：hub 未上 Pi | Pi 有檔案但沒有服務 | 已改寫為「部署就緒、未常駐」 |
| hub README：不做 retention、M0 手動 | 已實作到期清理與配額 | 已改寫 |
| 上一版本文件：37 事件／日、9 分鐘 soak、LAN 未見即未到貨 | 分別是估算、煙霧測試、待確認 | 本版分級改寫 |

---

## 3. reCamera：建置產物與採購前置

位置：`/mnt/c/okam-build/out/`（開發機，不進 repo）。

| 產物 | 大小 | SHA-256 |
| --- | --- | --- |
| `sdcard.img` | 613,416,960 B | `7d0291a5d56bf7ba0c06779e19b88dd725762fdf14e66b23cc96cc03c85f4dcf` |
| `boot.itb` | 4,830,367 B | `bc3222fe598d9b7524405d68b273ab59a13d852eb4a9cda4c71610f959f519be` |
| `VERSION` | `reCamera 7.2 2026-10-24T10:43:21Z` | — |

- INSTALL 分割區的 `SHA256SUMS`：`fip.bin`、`boot.itb`、`rootfs.ext4`、
  `uboot-env.bin`、`VERSION` **全部 OK**。
- `Image.gz`：`Linux version 7.2.0 … riscv64-buildroot-linux-musl … Buildroot
  2026.05.3 … GCC 15.3.0`。
- rootfs 有 `recamerad`（4.79 MB）、`recamera-yolo`、`emmc-install`、
  `/etc/init.d/S90recamerad`；`recamerad` 內含 RTSP 實作字串
  （`recamerad/src/rtsp.rs`、`RTSP/1.0`、`rtsp.kbps`、`rtsp_viewers`）。
- **未驗證（待硬體）**：能否開機、RTSP 實際 URL／密碼、OV5647 夜間、溫度、
  A/B 更新、SD 救援、eMMC 安裝。

### 3.2 採購前置（查詢日 2026-10-24；未下單）

**先修正原 BOM 的兩個問題**：

1. 原計畫的 **8 GB eMMC 不足以容納 kernel7 的 A/B 佈局**。上游文件記載
   eMMC 為 p2 ROOT_A 8 GiB、p3 ROOT_B 8 GiB、p4 DATA，且是在 **64 GB 機型**
   上驗證（`docs/emmc-layout.md`）。8 GB 機型放不下兩個 8 GiB 槽＋資料。
2. 原目標 **2002w 8 GB（$89.90）目前 Out of stock**（Seeed 商品頁，查詢當下）。

因此本階段只考慮 **64 GB** 機型。

| 方案 | 內容 | 官網單價 | 庫存 | 評價 |
| --- | --- | --- | --- | --- |
| **A（Wi‑Fi）** | reCamera 2002w 64GB（SKU 102991897） | **US$109.90** | 有 | 最快可驗；Wi‑Fi 5G＋100M Ethernet；USB‑C 5V 供電 |
| **B（PoE）** | 2002 64GB（US$99.90）＋ Base Board with PoE（US$29.90，SKU 100074316） | **US$129.80** | 有 | 門口單線 PoE；**PoE 標準未在官方文件寫明，下單前需向 Seeed 確認** |
| C（廣角） | reCamera 2002 HQ PoE 64GB（SKU 100018917） | US$119.90 | 有 | 93° DFOV/84° HFOV，但 **GC2053 未被 kernel7 驗證**（只驗 OV5647）→ 本階段不建議 |
| D（8GB） | 2002 8GB US$79.90＋PoE US$29.90 | US$109.80 | 有 | **不可用**：eMMC 容量不足 A/B |

> 價格與庫存為 Seeed 官網商品頁在 2026-10-24 23:5x（Asia/Taipei）抓取；
> USD、未含運費與稅。庫存會變，下單前需重查。
>
> 來源：
> [2002w 64GB](https://www.seeedstudio.com/reCamera-2002w-64GB-p-6249.html)、
> [2002 64GB](https://www.seeedstudio.com/reCamera-2002-64GB-p-6252.html)、
> [2002 8GB](https://www.seeedstudio.com/reCamera-2002-8GB-p-6251.html)、
> [2002w 8GB（缺貨）](https://www.seeedstudio.com/reCamera-2002w-8GB-p-6250.html)、
> [PoE 底板](https://www.seeedstudio.com/reCamera-2002-Base-Board-PoE-p-6559.html)、
> [HQ PoE](https://www.seeedstudio.com/reCamera-2002-HQ-PoE-64GB-p-6557.html)。

**周邊（台灣 PChome，TWD，2026-10-24；未含運費）**

| 項目 | 價格 | 來源 | 備註 |
| --- | --- | --- | --- |
| SanDisk High Endurance 32GB microSD | NT$899 | [PChome DGAG0H-A9009Y5YZ](https://24h.pchome.com.tw/prod/DGAG0H-A9009Y5YZ) | 安裝／救援卡；非錄影儲存 |
| USB‑C 5V/2A 電源 | NT$190 | [PChome DYBA1M-A900K6713](https://24h.pchome.com.tw/prod/DYBA1M-A900K6713) | 方案 A 室內／桌上 |
| 5 埠 802.3af PoE switch | NT$1,580 | [PChome QAAB61-A9008UGSA](https://24h.pchome.com.tw/prod/QAAB61-A9008UGSA) | 方案 B；**先確認相機 PoE 標準** |
| USB‑TTL 3.3V、IP65 殼、暖白投光燈 | 待報價 | 本地電子材料行 | 救援／戶外／夜間用，非下單阻塞 |

**總費用（未含運費、關稅、5% 營業稅；匯率 1 USD = 32.587 TWD，[open.er-api 2026-10-24](https://open.er-api.com/v6/latest/USD)）**

| 方案 | 相機 | 周邊 | 小計 |
| --- | --- | --- | --- |
| A | NT$3,581 | 899＋190 | **約 NT$4,670** |
| B | NT$4,230 | 899＋1,580 | **約 NT$6,709** |
| C | NT$3,907 | 899＋1,580 | 約 NT$6,386（軟體風險） |

- **運費**：Seeed 商品頁沒有台灣運費；結帳依倉庫／重量計算。官網「US 倉 $50 以下
  免 UNIUNI 運費」**只限美國**。PChome 依賣場，未計。
- **稅**：台灣進口完稅價 > NT$2,000 課 5% 營業稅；關稅依稅則。上表未含。
- **不在本次採購**：門鈴按鈕、人臉/AI、S3、離線備份（後續事項）。

### 3.3 與使用場景的適配缺口

| 項目 | 已查核事實 | 缺口／對策 |
| --- | --- | --- |
| eMMC | kernel7 A/B 8 GiB×2＋DATA，64 GB 機型驗證 | 只能買 64 GB；8 GB 方案淘汰 |
| 視角 | 2002/2002w：65° FOV、3.46 mm、畸變 <1% | 門口若需 >65°，只能拉遠／抬高，或改 HQ（但感測器未支援） |
| 夜間 | 4×0.3 W **白光**補光，無 IR；IR‑cut 未知 | 需外接暖白投光燈或接受白光；到貨後實拍確認 |
| 防護 | 2002 官方規格頁**未列 IP 等級**；HQ 規格書操作溫度欄位顯示 20–50°C（PDF 擷取可能有負號遺漏，待官方頁面確認） | 視為室內／有遮蔭；IP65 殼＋散熱＋實測 |
| 供電 | 5V/1A USB‑C；PoE 底板可選 | PoE 標準未載明；先向 Seeed 確認，否則用 USB‑C |
| 網路 | 100M Ethernet；2002w 另有 Wi‑Fi 2.4/5G | kernel7 文件記載轉接線可能降 10 Mbps（仍夠 2.5 Mbps 流） |
| 時間 | 無 RTC 電池 | 依賴 NTP；開機時間正確前 TLS/MQTT 會失敗 |
| 救援 | SD 卡優先開機＝救援路徑；eMMC A/B 三次未確認自動回退；UART 115200（來源：kernel7 README；Seeed 商品頁未列救援） | 先只從 SD 跑，**不裝 eMMC**；保留原廠 eMMC；備 USB‑TTL |
| 系統 | Linux 7.2 社群 port、單一維護者、非 LTS | 先 SD 驗收，再決定是否裝 eMMC |
| 單一客戶端 | BMW1 P2P 一次一客戶端；reCamera 的 RTSP 由 hub 單拉 | 本契約只約束 **hub→相機**；手機一律經 hub，不直連相機 |

---

## 4. hub 契約

### 4.1 單拉架構

```
 camera ──RTSP(1 client)──> hub ingest ffmpeg
                              ├─ 2 s MP4 ring（ring_seconds + ring_max_bytes）
                              └─ republish ──> mediamtx ──WebRTC/HLS──> 手機
```

相機只被拉一次；直播由同一個 ffmpeg 的第二輸出轉推。連續錄影 API 在
`ingest=true` 或 ingest 管理相機時回 409（含 ffmpeg 重啟／操作者停止的空窗）。

這個「唯一客戶端」只約束 **hub→新相機的來源連線**：手機看的是 mediamtx／hub，
不直連相機；BMW1 既有的 okam-watch／P2P 過渡服務不受此契約影響。

### 4.2 配額契約（明確定義）

**範圍**：`quota_gb` 只涵蓋「保留資料」——事件片段、截圖、連續分段、資料庫。
ring 是暫存，另有 `ring_max_bytes`；片段組裝的暫存目錄以單次預留為上限。

**保證**（有測試與 Pi 實測）：

1. 每個事件在碰磁碟前先取得預留；預留由單一鎖序列化。
   `retained + reserved + request ≤ quota` 對所有 admitted 寫入成立。
2. 單一片段硬上限 `max_clip_bytes`：ffmpeg `-fs` 於寫入中截斷，寫完再檢查；
   不合格的片段會刪除，不留孤兒。
3. ring 同時受 `ring_seconds` 與 `ring_max_bytes` 限制（保留最新兩段）。
4. 檔案系統剩餘 < `min_free_bytes` 時拒絕新片段；ingest 在剩餘不足時**不啟動**
   （`paused` 狀態）。
5. 到期清理只刪 `retention_days` 以前的資料；配額不足時**不刪未到期資料**，
   而是拒絕新片段（事件仍建立，`meta.skipped=quota|disk`）。
6. 崩潰遺留的 `clip-*` 暫存目錄由 sweep 清掉；資料庫在 sweep 時
   `wal_checkpoint(TRUNCATE)`，新資料庫啟用 incremental auto-vacuum。

**非保證**（必須明說）：

- 不是檔案系統 quota；其他程序（okam-watch、系統日誌）仍可能吃掉磁碟，
  `min_free_bytes` 是保護不是絕對保證。
- 停電／核心崩潰可能留下半個檔案或暫存目錄，於下一次 sweep 清掉。
- 資料庫既有檔案不會自動縮小（只停止成長）；需要時手動 `VACUUM`。

### 4.3 單一相機連線契約

`ingest=true`（部署意圖）或 `ingest.managed(camera_id)` 為真時（含 ffmpeg
正在重啟、或操作者剛停止 ingest 的空窗）：

- 事件片段只從 ring 切；ring 空或過期就**明確失敗**，錯誤寫入 `meta.errors`；
  片段契約為觸發前 5 s／後 10 s，`meta.clip_coverage` 記錄實際覆蓋（§6.1）；
- 截圖只從片段或 ring 解碼（本機檔案），ring 過期同樣失敗；
- `/health` 不再對該相機 `ffprobe`；
- 不會出現 direct fallback。

也就是說，契約綁在「這個部署是不是單拉」而不是「此刻有沒有 worker」；
停止 ingest 不會讓事件處理偷偷變成 direct。
`ingest=false`（舊 M0 模式）才允許 direct，且 `meta.clip_source=direct` 明示。
操作者手動工具（`hub probe`／`hub record`）仍會建立連線，屬刻意操作，不在此契約。

「可達」的定義也改了：`reachable` = 程序在跑 **且** ring 有新資料
（`ring_live`），避免「ffmpeg 活著但畫面已死」被當成正常。

### 4.4 上傳與離線

- 事件先落地，再排入背景上傳佇列；POST 不等 S3。
- boto3 連線／讀取逾時 3 s／5 s、單次嘗試；重試由上傳佇列做（最多 2 次）。
- `/health` 只回快取狀態，不碰網路；`POST /storage/s3-check` 才做明確探測。
- 佇列滿或上傳失敗：本機檔案與事件列保留，`/storage.uploads` 回報
  `dropped`／`failed`／`last_error`；下載與播放照常。

---

## 5. 四項優先交付

| # | 交付 | 狀態 | 證據等級 |
| --- | --- | --- | --- |
| 1 | 手機看即時影像 | hub 單拉→mediamtx→WHEP；Pi 上 1080p25 直播、WHEP 201、Chromium 150 實際出畫面 | L3（合成來源；真手機未測） |
| 2 | 事件觸發錄影 | 外部 `POST /events`＋ring 移動偵測；前滾片段；ingest 管理時不再另開連線 | L3（合成來源） |
| 3 | 查找／播放／下載 | UI 列表、事件頁、`?download=1`；S3 黑洞時仍可下載 | L3（合成來源） |
| 4 | 七天保存＋上限＋清理 | 到期刪除、配額預留、單檔上限、ring 上限、磁碟守門、DB/暫存維護 | L3（加速時間＋併發實測） |

「合成來源」= 1080p25 2.5 Mbps H.264 經 mediamtx 發布；**不是真相機**。

---

## 6. 容量：15 秒契約、18 秒模型、可調配額

### 6.1 片長契約（事實；含容差定義）

- 驗收要求：觸發前 **5 s**、後 **10 s**。
- ring 分段 `ring_segment_seconds=2`（keyframe 對齊），片段只能以段邊界切：
  - 實際 `pre` **5–7 s**、`post` **10–12 s**、總長 **15–21 s**。
  - `meta.clip_coverage` 記錄 `actual_pre_s`／`actual_post_s`／`gaps_s`；
    `clip_actual_seconds` 是 ffprobe 的實際長度。
  - **通過門檻**：`actual_pre_s >= 5.0`、`actual_post_s >= 10.0`（wall-clock
    量測容忍 ±1 s）、`gaps_s == []`（不得有 >1 s 的段缺口）、總長 15–21 s。
- **容量模型用 18 s**（15 s 契約 ＋ 一個 2 s 段的餘裕），不是 20 s。
  20 s 只保留為壓力上限；舊版用 20 s 當預設已修正。
- `clip_seconds` 設定值改為 15（要求的最小值）；API 若指定 `clip_seconds`，
  仍以 `pre`/`post` 重新分配，回報以 coverage 為準。

### 6.2 量測（事實）

樣本：`research/private/*.mp4`（BMW1 實機錄製，未輸出畫面）：

| 指標 | 值 |
| --- | --- |
| 檔案數 | 4（3 段短片段＋1 段 300 s 靜止畫面） |
| 影像 bitrate | 96.5–860.5 kbps；全體平均 572；事件片段（≤60 s）平均 730.5 |
| 長度 | 3.7／6.7／45.6／300.4 s |

### 6.3 七天需求（估算；18 s／37 事件／日）

| bitrate | 每天 | 七天 |
| --- | --- | --- |
| BMW1 全體平均 572 kbps | 48 MiB | **0.33 GiB** |
| BMW1 事件片段平均 730 kbps | 61 MiB | **0.42 GiB** |
| reCamera 1.5 Mbps | 124 MiB | **0.85 GiB** |
| reCamera 2.5 Mbps | 206 MiB | **1.41 GiB** |
| reCamera 6 Mbps | 492 MiB | **3.36 GiB** |

> 37 事件／日仍是**假設**（舊 watcher 量級），不是新系統實測值。

### 6.4 6 GB 邊界（估算；`hub capacity --quota-gb 6`）

| bitrate | 片長 | 可保留事件數 | 七天可持續（事件／日） |
| --- | --- | --- | --- |
| 0.5 Mbps | 18 s | 5,415 | 773 |
| 2.5 Mbps | 18 s | 1,106 | **158** |
| 6 Mbps | 18 s | 462 | 66 |
| 2.5 Mbps | 60 s | 333 | 47 |
| 6 Mbps | 60 s | 138 | 19 |

實際可撐天數（2.5 Mbps／18 s）：

| 事件率 | 每天 | 6 GB 可撐 |
| --- | --- | --- |
| 37／日 | 0.201 GiB | 29.9 天 |
| 158／日 | 0.857 GiB | **7.0 天** |
| 500／日 | 2.71 GiB | 2.2 天 |
| 2,880／日（30 s 冷卻最壞） | 15.6 GiB | **0.38 天** |

### 6.5 磁碟預算與配額選項（不是固定 6 GB）

Pi 可用 17 GB；hub 需要的總空間不只是 quota：

```
需求 ≈ quota（保留資料，含 DB；reserved 已計入 quota 判斷）
      + ring_max_bytes（暫存，0.25 GiB）
      + 單片段預留（0.06 GiB）
      + min_free_bytes（0.5 GiB）
      + 其他（OS、okam-watch、日誌；約 0.1–1 GiB）
```

| quota | 粗估總需求 | 17 GB 下的評價 |
| --- | --- | --- |
| 6 GB | 約 6.9 GB | 保守；2.5 Mbps 可持續 158／日 |
| 8 GB | 約 8.9 GB | **建議起點**；可持續約 210／日 |
| 10 GB | 約 10.9 GB | 可持續約 263／日 |
| 12 GB | 約 12.9 GB | 上限附近；需監控其他用量 |
| 14 GB | 約 14.9 GB | 不建議（留給系統的餘量不足） |

若七天需求超過目前 quota，**優先**：

1. **提高 quota** 到 8／10／12 GB（不需採購，受限於 17 GB 可用）；
2. **加 USB SSD**（Pi 4 USB3；容量與價格待報價），把 quota 提到 50 GB 以上；
3. 改用相機原生事件降低事件率（不改變片長與前後覆蓋）；
4. 降 camera bitrate（品質折衷，需使用者決定）；
5. 外接 NAS／網路儲存（目前 hub 只支援本機路徑，屬後續工作）。

**不得**用延長 cooldown 或縮短片長來「符合 6 GB」；那會漏事件或缺少關鍵畫面。

---

## 7. 測試與證據

### 7.1 自動化（隔離資料＋合成來源）

```bash
cd tools/okam-hub
.venv/bin/python -m pytest -q        # 50 passed, 1 skipped
OKAM_HUB_E2E=1 .venv/bin/python -m pytest -q tests/test_e2e_rtsp.py   # 1 passed, ~32 s
```

新增／強化的回歸：

| 檔案 | 覆蓋 |
| --- | --- |
| `test_budget.py` | 併發預留（20 執行緒只 10 個通過）、預留幂等、磁碟守門、配額範圍、ring 位元組上限、暫存清理、超大小片段刪除 |
| `test_ingest_guard.py` | 磁碟不足時 ingest 不啟動、標記 `paused` |
| `test_single_client.py` | `ingest=true` 或 managed 時 direct 函式呼叫即失敗（含 worker 已停止）；截圖可由 ring；legacy 才 direct；配額拒絕保留事件 |
| `test_s3_resilience.py` | 慢上傳不阻塞事件／health、失敗保留下載、`s3-check` 才探測 |
| `test_capacity.py` | 6 GB 邊界、最壞事件率不合格、零配額拒絕 |
| `test_media.py` | ring 位元組裁剪、過期 ring 截圖拒絕、5/10 s 覆蓋契約（pre/post/gaps） |
| `test_e2e_rtsp.py` | 真 mediamtx＋ffmpeg：單拉、轉推、前滾、上傳佇列、UI、移動偵測、斷線重啟、`ring_live` |

### 7.2 Pi 4 實機（合成來源，事實）

| 驗證 | 結果 |
| --- | --- |
| 併發 12 事件、quota 42,949,672 B、預留 10,485,760 B | **4 片段**（各 ~2.47 MB、7.2 s；舊 count 窗，片長以新時間窗列為準）、**8 筆 quota 跳過**、無 5xx；retained 10.2 MB ≤ quota、reserved 0；ring 4.9 MB ≤ 8 MB 上限 |
| S3 黑洞（`192.0.2.1:9000`） | 事件 201／clip+snapshot、`upload=queued`；`/health` **0.01 s**；片段下載 200（2,433,902 B）；`POST /storage/s3-check` **6.68 s** 後 `ConnectTimeout`；8 s 後 uploads `failed=2`、本機檔仍在 |
| ingest 中斷後的事件 | clip 與 snapshot 皆 `null`、`single_client=true`、錯誤 `ring is stale (15s)`；**修正前 snapshot 會回傳過期畫面，已改為拒絕** |
| 直播／UI | 1080p25、WHEP 201 + 1,831 B answer、Chromium 實際出畫面、`ring_live` 正確 |
| 片長契約（新時間窗） | 事件 pre 5.4 s／post 11.1 s、gaps 空、總長 16.0 s、5.02 MB；`clip_coverage` 有記錄 |
| 到期清理 | 8 天前事件＋1.21 MB 片段被刪；其餘全在 7 天內 |
| 配額拒絕（單元＋Pi 併發） | 事件 201、片段 `null`、`meta.skipped=quota`、未刪未到期 |
| 9 分鐘 soak | 全程 `running=true`、`motion_errors=0`、清理每分鐘成功；**只是煙霧測試** |

版本一致性：`hub/*.py + tests/*.py` 的逐檔 SHA-256 聚合在本機與 Pi 相同（`a48fc8f7…`，2026-10-25 00:10）。hardening A–C 在時間窗變更前取得；E（新片長契約）與受影響的 28 個測試在變更後於 Pi 重跑。

### 7.3 證據位置

`research/hub/verification/2026-10-24/`：

| 檔案 | 內容 |
| --- | --- |
| `environment.txt` | 主機、kernel、ffmpeg、mediamtx、Python 版本／雜湊 |
| `pi-verification.txt` | 直播、WHEP、前滾、重連、清理、配額（第一輪） |
| `hardening-verification.txt` | 併發配額、S3 黑洞、ingest 中斷（本輪） |
| `storage.json` | 量測與估算 |
| `test-summary.txt` | pytest／E2E 摘要 |
| `phone-ui-chromium.png` | Chromium 經 WHEP 播放的截圖 |

---

## 8. 驗收狀態與長測計畫（單一版本）

### 8.1 對照

| 驗收項 | 狀態 |
| --- | --- |
| 72 h 無非預期重開／免人工 | **未執行** |
| 網路中斷自動重連（≤60 s） | 程式與合成來源已驗；**實體斷網未測** |
| 三流程真手機＋真相機 | **未完成**（手機離線、相機待確認） |
| 事件與片段對應（畫面／時間／片長） | 片長／編碼／下載已驗；真人畫面未驗 |
| 原廠服務不可用時區網功能 | **未完成**（需 reCamera） |
| 磁碟上限與到期清理不誤刪 | 通過（加速時間＋Pi 併發） |
| 七天容量估算與清理 | 通過（估算＋壓力表）；**未跑滿七天** |

### 8.2 分階段驗收（4／5 是否合併待使用者決定）

**階段 1：到貨、備份與救援準備**

- 核對型號（64 GB）、SKU、序號；只寫 SD 卡並從 SD 開機，**不執行 `emmc-install`**，
  保留原廠 eMMC 作為回復。
- 備份 `sdcard.img`、設定與 SHA-256；確認救援路徑：SD 優先開機、eMMC A/B 三次
  未確認回退、UART 115200 接法（USB‑TTL 3.3V）。
- 通過：SD 可開機、USB NCM/SSH 可進、原廠 eMMC 未動、救援演練 15 分鐘內完成。

**階段 2：真相機／真手機三流程短測**

- 事件案例 **40 個**：走過 10、停留 10 s 10、送貨放置 10、**無事件對照 10**。
- 門鈴案例：**硬體輸入確認後才加入**；未確認前不列入，也不假設 BMW1 門鈴有 LAN 訊號。
- 每案檢查：手機經 hub 的即時影像、事件片段、歷史列表／播放／下載。
- 片長契約：要求 pre 5 s／post 10 s；`actual_pre_s >= 5.0`、`actual_post_s >= 10.0`、
  `gaps_s == []`、總長 15–21 s（wall-clock 量測容忍 ±1 s）。
- 通過：三流程各 10 次成功、至少 10 筆人工核對時間戳／片長／畫面、對照時段 0 事件。

**階段 3：計畫性斷網／斷電**

- 相機斷線 10 分鐘、WAN／S3 中斷 30 分鐘、相機斷電重開。
- 這些是**故障測試**，恢復時間另計；非預期故障或需人工救援＝此階段失敗。
- 通過：網路恢復 **60 s 內** `ring_live=true` 並持續寫入；S3 中斷不影響本機
  事件／查詢／播放／下載；重開後自動恢復。

**階段 4：72 小時穩定度**

- 每小時記錄：`ring_live`／`ring_age_s`、retained／reserved／denied、`get_throttled`、
  溫度、RSS、磁碟。
- 通過：無非預期重開、無需人工恢復、無事件遺失、無未到期誤刪。

**階段 5：七天保存實跑**

- 先用階段 2 的實測事件率與 bitrate 算七天需求（§6.3）；超過 quota 先依 §6.5 調整
  （提高 quota／加儲存），**不得**改片長或 cooldown。
- 通過：滿七天、最舊事件仍在、到期後才刪、容量未超、清理正確。

**合併**：4 與 5 可合併成「七天內含 72 h 觀察」，但必須事先指定 72 h 的起訖與
判定點；目前**待使用者決定**，不得預設已合併。

---

## 9. 是否足以取代 BMW1

**現在不能宣告。** 判斷依據：

支持（事實）：

1. hub 在 Pi 4 上可獨立運作，四項流程與新契約都有測試與實機（合成來源）證據。
2. 配額、單一連線、S3 離線三個先前缺口已修並有回歸。
3. reCamera 映像建置完成、內容與雜湊可查，`recamerad` 具 RTSP。

阻擋（待確認）：

1. reCamera **未購買**（已確認）；需先選定 64 GB 方案並下單，才能做開機／RTSP／夜間／溫度／A/B 驗收。
2. 無真手機、無真相機、無 72 h／七天、無實體斷網。
3. 事件率與容量邊界（§6）尚未用真實事件量校準；6 GB 對移動偵測風暴不足，但 quota 可調。
4. 門鈴硬體輸入未確認。

---

## 10. 風險與未解

| 項目 | 影響 | 對策 |
| --- | --- | --- |
| 移動偵測事件率過高 | 6 GB 在 2.5 Mbps／18 s 只夠 158／日 | 相機原生事件、提高 quota、加 USB SSD；**不縮短片長、不延長 cooldown** |
| SD 卡磨損／壞卡 | 錄影中斷、資料遺失 | 監控 `dmesg`／SMART 不可得；備份 DB、必要時換高耐久卡 |
| 停電 | 半檔、DB WAL 未收 | 下次 sweep 清暫存；建議 UPS |
| Pi 曾 undervoltage | 長測重開 | 足瓦電源；記錄 `get_throttled` |
| reCamera port 單人維護 | 風險 | 72 h＋七天 soak；保留原廠映像與 SD 救援 |
| 相機來源連線 | hub 對新相機只拉一條；手機不直連 | 由 ingest 契約約束；BMW1 的 P2P 單客戶端限制另計 |
| 外部程序吃磁碟 | 突破 quota 觀感 | `min_free_bytes`＋監控；quota 只管 hub 保留資料 |
| 快照／片段時戳 | 事件對應錯誤 | `clip_actual_seconds`、`ring_live`、過期即拒絕 |

---

## 11. 到貨後 runbook（數字引用 §8.2）

1. 使用者選定採購方案（A/B/C）並授權下單；**本輪未下單**。
2. 收貨核對 64 GB 型號與 SKU；只寫 SD 卡、從 SD 開機，不裝 eMMC。
3. 連線改密碼、確認 NTP；`ffprobe rtsp://recamera:<pw>@<ip>:554/live` 記錄
   codec／解析度／bitrate。
4. 現場確認：視角（65°）、夜間（白光／外接燈）、供電（PoE 標準或 USB‑C）、
   IP65 殼與散熱；必要時調整安裝位置。
5. 設定 `config.toml`：`ingest=true`、`pre_seconds=5`、`post_seconds=10`、
   `quota_gb` 依 §6.5（建議 8–10 GB）、`ring_max_bytes`、`max_clip_bytes`、
   `min_free_bytes`。
6. 依 §8.2 階段 2 跑 40 個事件與三流程；門鈴案例等硬體輸入確認。
7. 依 §8.2 階段 3 做計畫性斷網／斷電，恢復時間另計。
8. 依 §8.2 階段 4 跑 72 h；再依階段 5 跑七天（是否合併待決）。
9. 兩階段都通過才談 BMW1 退役；否則維持 BMW1 過渡。

---

## 12. 仍需人類決策（最少項目）

1. **採購方案與授權**：A（2002w 64GB，US$109.90）或 B（2002 64GB＋PoE 底板，
   US$129.80）或 C（HQ PoE，US$119.90，軟體未支援）；是否下單、何時下單。
2. **PoE 標準**：官方文件未寫明 802.3af/at；向 Seeed 確認，否則先用 USB‑C 供電。
3. **安裝條件**：門口位置／高度、65° 是否夠用、夜間照明（白光或外接暖白燈）、
   IP65 殼與散熱。
4. **配額目標**：6／8／10／12 GB（§6.5）；以及事件率超過可持續值時的優先順序
   （提高 quota／加 USB SSD／相機原生事件／降 bitrate）。**不得降七天或改片長。**
5. **長測安排**：72 h 與七天合併或分開、起訖時間、期間 hub 為相機唯一來源
   （手機 App 暫停直連）。
6. 門鈴按鈕、人臉／AI、S3 供應商、離線備份：後續事項，不阻塞本階段。

---

## 13. 變更檔案（本輪）

- `tools/okam-hub/hub/{budget,uploads}.py`（新增）
- `tools/okam-hub/hub/{events,api,config,ring,clips,recorder,retention,storage,db,capacity}.py`
- `tools/okam-hub/tests/{test_budget,test_single_client,test_s3_resilience,test_ingest_guard}.py`（新增）
- `tools/okam-hub/tests/{test_capacity,test_media,test_e2e_rtsp}.py`、`scripts/smoke-test.sh`
- `tools/okam-hub/{README.md,DEPLOY_PI.md,config.example.toml}`
- `docs/STABLE_CAMERA_DELIVERY.md`（本文件；含採購前置與 5+10 s 契約）、`docs/AGENT_HANDOFF.md`
- `research/hub/verification/2026-10-24/`（hardening＋片長覆蓋證據）
- Pi：`~/okam-hub/` M1.1（未常駐）
