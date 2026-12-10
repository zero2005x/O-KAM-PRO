# okam-hub — 無雲端 RTSP 錄影、事件 API 與手機介面（M1.1）

這個目錄是 [無雲端 AI 攝影機計畫](../../docs/CLOUDFREE_CAMERA_PLAN.md) 的主機端：
一台 Pi 4 對相機只拉**一條** RTSP，寫入短環形緩衝、轉推給 mediamtx 做直播，
事件發生時從緩衝切出「觸發前＋觸發後」的片段，並負責七天保存、配額與清理。

實測現況、契約與未完成驗收見
[STABLE_CAMERA_DELIVERY](../../docs/STABLE_CAMERA_DELIVERY.md)。

## 它做什麼

- **單一客戶端取流**：相機同時只服務一個 P2P/RTSP 客戶端；hub 只拉一次，
  直播由同一條流的第二個輸出轉推，不讓錄影與手機互踢。
- **環形緩衝**：2 秒一段的 MP4（keyframe 對齊）保存在 `state/ring/<cam>/`，
  同時受秒數與位元組上限（`ring_seconds`、`ring_max_bytes`）限制。
- **事件片段**：`POST /events`（相機原生事件、okam-watch、門鈴）或內建移動偵測
  觸發時，從 ring 切出 `pre_seconds + post_seconds` 的片段並抓一張縮圖。
- **單一連線契約**：`ingest=true`（或 ingest 管理相機）時，含 ffmpeg 重啟與
  操作者停止 ingest 的空窗，**不會**另開連線；
  ring 空或過期就明確失敗，不靜默改走 direct。`ingest=false` 的舊模式才會
  direct，並在 `meta.clip_source` 標記。
- **配額（有範圍的硬上限）**：`quota_gb` 管保留資料（片段＋截圖＋分段＋DB）；
  事件寫入前先預留（單鎖序列化），單片段受 `max_clip_bytes` 硬截斷，
  ring 另有上限，磁碟剩餘低於 `min_free_bytes` 時拒寫。
  配額不足時**不刪未到期資料**，而是拒絕新片段並回報。
- **上傳不阻塞**：S3 上傳走背景佇列（短逾時、上限重試）；S3 掛掉或很慢時，
  事件、查詢、播放、下載仍在本機完成。
- **手機介面**：`/` 即時（WebRTC/WHEP，Safari 可走 HLS）、`/ui/events` 列表、
  `/ui/event/{id}` 播放與下載。cookie 認證，因為 `<video>`／`<img>` 不能帶 header。

## 它不做什麼

- 不做 AI 推論（人臉／人形；`okam-watch` 仍獨立運作）。
- 不做 WebRTC 伺服器；直播由 mediamtx 提供，hub 只轉推與回傳 URL。
- 不改 Android App；App 目前仍走 vendor P2P。
- 預設不是 24/7 連續錄影（見下方容量：6 GB 撐不住移動偵測風暴）。

## 架構

```
 camera ──RTSP(1 client)──> hub ingest ffmpeg
                              ├─ 2 s MP4 ring（秒數＋位元組上限）
                              └─ republish ──> mediamtx ──WebRTC/HLS──> 手機
                                                   │
 hub API/UI ── 事件、片段、下載、配額 ─────────────┘
```

## 快速開始（開發機，無相機）

```bash
cd tools/okam-hub
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest -q                                  # 50 passed, 1 skipped
OKAM_HUB_E2E=1 .venv/bin/python -m pytest -q tests/test_e2e_rtsp.py   # 1 passed, ~32 s
```

E2E 需要 `.cache/bin/mediamtx`（`scripts/smoke-test.sh` 會下載），
會起自己的 mediamtx／ffmpeg，使用 18554/18888/18889 等測試埠。

## 設定

複製 `config.example.toml` 為 `config.toml`（gitignored），至少設定：

```toml
[hub]
data_dir = "/home/pi/okam-hub/state"
api_token = "用 openssl rand -hex 32 產生"
live_base_url = "http://<PI_IP>:8889"
live_publish_base = "rtsp://127.0.0.1:8554"
ingest = true
motion_enabled = true
retention_days = 7
quota_gb = 6.0
max_clip_bytes = 67108864
clip_reserve_bytes = 67108864
ring_max_bytes = 268435456
min_free_bytes = 536870912

[[cameras]]
id = "door"
rtsp_url = "rtsp://recamera:<password>@<ip>:554/live"
enabled = true
```

密鑰也可用環境變數覆蓋：`OKAM_HUB_TOKEN`、`OKAM_HUB_S3_*`、`OKAM_HUB_RTSP`
（單相機覆蓋）、`OKAM_HUB_QUOTA_GB`、`OKAM_HUB_MAX_CLIP_BYTES` 等。

### 與保存／容量有關的鍵

| 鍵 | 預設 | 說明 |
| --- | --- | --- |
| `retention_days` | 7 | 事件、片段、截圖、連續分段的保存天數 |
| `quota_gb` | 0（無上限） | **保留資料**上限（片段＋截圖＋分段＋DB）；不含 ring |
| `max_clip_bytes` | 64 MiB | 單一片段硬上限；ffmpeg `-fs` 寫入中截斷，失敗即刪 |
| `clip_reserve_bytes` | 64 MiB | 每事件寫入前預留；保證 `retained+reserved+request ≤ quota` |
| `ring_seconds` | 90 | ring 時間上限（暫存） |
| `ring_max_bytes` | 256 MiB | ring 位元組上限（保留最新兩段） |
| `min_free_bytes` | 512 MiB | 檔案系統剩餘低於此值時拒絕新片段；ingest 不啟動 |
| `pre_seconds` / `post_seconds` | 5 / 10 | 事件片段前滾／後滾 |
| `motion_enabled` | false | 用 ring 做一般移動偵測（不需要第二條 RTSP） |
| `motion_threshold` | 6.0 | 160×90 灰階、2 fps 的平均像素差門檻（0–255） |
| `motion_cooldown` | 30 | 兩次移動事件的間隔秒數 |
| `sweep_interval` | 60 | 清理排程秒數（ring 另有每 5–30 秒的修剪） |

## API

| 方法 | 路徑 | 認證 | 說明 |
| --- | --- | --- | --- |
| GET | `/health` | 否 | 相機（`ring_live`／`ring_age_s`）、ingest、motion、S3 快取、配額、清理 |
| GET | `/`、`/ui/events`、`/ui/event/{id}` | cookie | 手機即時／列表／播放與下載 |
| POST | `/ui/login` | 表單 | 以 `api_token` 換 cookie；`GET /?token=` 亦可 |
| GET | `/storage` | 是 | 配額範圍、retained/reserved/headroom、ring、24 h 速率（`meta.bytes` 加總）、上傳佇列 |
| POST | `/storage/s3-check` | 是 | 明確探測 S3（短逾時）；`/health` 不會呼叫 |
| POST | `/maintenance/sweep` | 是 | 立即跑一次到期清理並回報 |
| GET | `/cameras`、`/live/{id}` | 是 | 相機清單與 RTSP／WHEP／HLS URL |
| POST | `/events` | 是 | 建立事件；可錄片段、截圖、排入上傳 |
| GET | `/events`、`/events/{id}` | 是 | 列表（`limit`、`offset`、`since`、`kind`）與單筆 |
| GET | `/events/{id}/clip`、`/snapshot` | 是 | 本地檔或 S3 presigned；`?download=1` 強制下載 |
| POST | `/cameras/{id}/ingest` | 是 | 開／關 ingest（`{"enabled": true}`） |
| POST | `/cameras/{id}/record/start`、`/stop` | 是 | 連續分段；`ingest=true` 或 ingest 管理相機時回 409 |
| GET | `/segments/{id}`、`/segments/{id}/{name}` | 是 | 連續分段清單與下載 |

`POST /events` 範例：

```bash
curl -X POST http://127.0.0.1:8088/events \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"camera_id":"door","kind":"person","score":0.93,
       "record_clip":true,"clip_seconds":10,"snapshot":true,"upload":true}'
```

- 上傳是非同步：回應的 `meta.upload` 是 `queued`，之後 `GET /events/{id}`
  才可能出現 `s3_*_key`；`/storage.uploads` 有排隊／成功／失敗／丟棄計數。
- 失敗或配額不足時事件仍建立（`201`），錯誤在 `meta.errors`，
  配額跳過在 `meta.skipped`（`quota`／`disk`）。
- `clip_seconds` 是最小值；`meta.clip_actual_seconds` 是 ffprobe 的實際長度
  （ring 段邊界／預留上限都可能讓它更長或更短）。

## 容量

事件式錄影的七天需求（18 s 模型、37 事件／日、含截圖與 3% 開銷）：

| 來源 | 七天 |
| --- | --- |
| BMW1 實測 572 kbps（全體平均） | 0.33 GiB |
| BMW1 事件片段平均 730 kbps | 0.42 GiB |
| BMW1 最壞 860 kbps | 0.49 GiB |
| reCamera 1080p @1.5 Mbps | 0.85 GiB |
| reCamera 1080p @2.5 Mbps（18 s 實際片長） | 1.41 GiB |
| reCamera 1080p @6 Mbps | 3.36 GiB |

**但 37 事件／日是假設，不是新系統的實測值。** 片長契約是前 5 s／後 10 s，
ring 分段造成實際 15–21 s；容量用 18 s。6 GB 配額在 2.5 Mbps／18 s 下可持續
**158 事件／日**；移動偵測 30 秒冷卻最壞 2,880／日時只夠 **0.38 天**。
6 GB 是可調參數；不足時提高 quota 或加儲存，不要改片長／cooldown。

```bash
.venv/bin/python -m hub capacity --media /path/to/*.mp4 \
  --clip-seconds 18 --events-per-day 37 --quota-gb 6 --stress
```

## 部署

見 [DEPLOY_PI](DEPLOY_PI.md)：Pi 4 以 user-level 執行，mediamtx ARM64 負責
WebRTC/HLS，hub 只拉相機一次。**不要把相機接到公網**；遠端用 Tailscale。

## 安全

- `api_token` 必填；空字串只為本機測試，會讓 `/events` 無認證。
- S3 密鑰用環境變數或 `chmod 600` 的環境檔，不要進 git。
- `/live/{id}` 會回傳含密碼的 RTSP URL，只給已認證的呼叫端。
- 相機應在隔離 VLAN，無 WAN；hub 是唯一有 S3 egress 的機器。
- LAN UI 走 HTTP（token 在區網明文）；遠端一律 Tailscale，不開 port forward。

## 測試

```bash
.venv/bin/python -m pytest -q
```

單元測試不需要 ffmpeg／mediamtx；`tests/test_media.py` 需要 ffmpeg，
`tests/test_e2e_rtsp.py` 需要 mediamtx 且要 `OKAM_HUB_E2E=1`。
