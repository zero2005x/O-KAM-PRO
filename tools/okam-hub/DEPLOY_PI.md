# 部署 okam-hub 到 Pi 4（無 sudo）

> 目標：在 `<PI_HOST>`（<PI_IP>，Raspberry Pi 4 Model B Rev 1.2，4 GB）
> 以 user-level 跑 hub + mediamtx，不裝 Docker、不改系統套件、不動現有
> `okam-watch`（443/8444）。
>
> 本文件已按 2026-10-24 的實際部署與驗證改寫；舊版寫「尚未上 Pi」的段落已移除。
> 交付現況見 [STABLE_CAMERA_DELIVERY](../../docs/STABLE_CAMERA_DELIVERY.md)。

---

## 0. 目前的實際狀態（2026-10-24 22:20）

| 項目 | 值 |
| --- | --- |
| 主機 | `<PI_HOST>`，Debian 13，kernel 6.18.50+rpt-rpi-v8，aarch64 |
| Python | 3.13.5（`~/okam-hub/.venv`） |
| ffmpeg | 7.1.5-0+deb13u1+rpt2（segment / rtsp / hls / tee 都有） |
| hub | M1.1 已部署到 `~/okam-hub`，依賴已安裝；**正式服務尚未常駐** |
| mediamtx | v1.21.2 linux_arm64，`~/okam-hub/bin/mediamtx`<br>sha256 `f8676d0ed8f210453a722fdad76fe6e52cf764fdcf9930e8c7d242d02da57c2b` |
| 正式 config | `~/okam-hub/config.toml`（600）；相機 `door` 目前 `enabled = false`，等 reCamera |
| 儲存 | microSD 29.7 GB，可用 17 GB；`quota_gb = 6.0` |
| 既有服務 | `okam-watch`（web 443、8444、run、clipworker）未受影響 |

**為什麼還沒常駐**：reCamera 狀態待確認（本輪 LAN／USB 未發現），
`rtsp_url` 還是 placeholder。
現在開 ingest 只會讓 ffmpeg 每 2–15 秒重試並寫日誌；等相機到了再開。

---

## 1. 從開發機同步

```bash
cd /path/to/O-KAM-PRO
rsync -az --delete \
  --exclude .venv --exclude .cache --exclude state --exclude config.toml \
  --exclude __pycache__ --exclude .pytest_cache \
  tools/okam-hub/ pi@<PI_IP>:~/okam-hub/
```

`--delete` 只作用在 `~/okam-hub/`；`config.toml`、`state/`、`.venv/` 不會被動到。

## 2. 依賴

```bash
ssh pi@<PI_IP>
cd ~/okam-hub
python3 -m venv .venv
.venv/bin/pip install -q -r requirements.txt
.venv/bin/python -c 'import fastapi, boto3, multipart; print("deps ok")'
```

`python-multipart` 是登入表單需要的；漏掉時按 `/ui/login` 會出現
`Form data requires "python-multipart"`。

## 3. mediamtx（ARM64）

```bash
cd ~/okam-hub
mkdir -p bin
curl -fsSL -o /tmp/mediamtx.tgz \
  https://github.com/bluenviron/mediamtx/releases/download/v1.21.2/mediamtx_v1.21.2_linux_arm64.tar.gz
tar -xzf /tmp/mediamtx.tgz -C bin mediamtx
chmod +x bin/mediamtx
./bin/mediamtx --version
sha256sum bin/mediamtx
```

`mediamtx.yml`（與 hub 的 `live_publish_base` 對應；`door` 是 hub 轉推進來的路徑）：

```yaml
logLevel: warn
rtspAddress: 127.0.0.1:8554      # 只給本機轉推，不對 LAN 開 RTSP
hlsAddress: 0.0.0.0:8888
webrtcAddress: 0.0.0.0:8889
webrtcLocalUDPAddress: :8189
apiAddress: 127.0.0.1:9997
paths:
  door:
```

手機用 `http://<PI_IP>:8889/door`（WebRTC）或
`http://<PI_IP>:8888/door/index.m3u8`（HLS）。

> 單一客戶端：mediamtx **不要**自己去拉相機。它只接收 hub 的轉推，
> 相機從頭到尾只有 hub 這一個 RTSP 客戶端。

## 4. 設定

```bash
cp config.example.toml config.toml
chmod 600 config.toml
```

相機到貨前後至少改這幾個：

```toml
[hub]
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
rtsp_url = "rtsp://recamera:<相機密碼>@<相機IP>:554/live"
enabled = true
```

`api_token` 只在檔案裡（600）；也可以放 `~/.config/okam-hub.env` 由
`EnvironmentFile` 載入。**不要**把 token 貼進 shell 歷史或文件。

## 5. 啟動與檢查

先用臨時埠與臨時 state 驗證，確認不影響正式資料：

```bash
cd ~/okam-hub
.venv/bin/python -m hub probe --config config.toml --camera door
.venv/bin/python -m hub serve --config config.toml --host 0.0.0.0 --port 8088
```

另一個終端：

```bash
curl -s http://127.0.0.1:8088/health | python3 -m json.tool | head -40
curl -s http://127.0.0.1:8088/storage | python3 -m json.tool
```

`/health` 應看到：

- `cameras[0].reachable = true`、`via = "ingest"`（ingest 開著時不會再開第二條）
- `ingest.door.running = true`、`ring_segments > 0`、`publish` 指向 mediamtx
- `storage.state = "ok"`、`quota_bytes = 6442450944`、`headroom_bytes` 足夠
- `ingest.door.ring_live = true`（不是只看 `running`）
- `storage.uploads` 在 S3 未設定時是 `enabled:false`；有設定時看 `queued/failed`
- `motion.door.errors = 0`

相機端的等價檢查（在 Pi 上）：

```bash
ffprobe -v error -rtsp_transport tcp \
  -show_entries stream=codec_name,width,height -of json \
  "rtsp://recamera:<pw>@<ip>:554/live"
# 以及 hub 轉推後、手機實際會打的那條：
ffprobe -v error -rtsp_transport tcp -show_entries stream=codec_name,width,height \
  -of json rtsp://127.0.0.1:8554/door
```

## 6. 手機

1. 同一個 LAN：開 `http://<PI_IP>:8088/?token=<api_token>`；
   第一次會換成 cookie 並轉到首頁。
2. 首頁應出現「即時影像」播放器（WHEP）、儲存狀態與最近事件。
3. `/ui/events` 可翻頁；點事件可播放與「下載片段」。
4. 從 tailnet：`http://<TAILSCALE_IP>:8088/?token=…`（或綁 tailnet IP）。

UI 的 cookie 是 `HMAC(api_token)`，不含 token 本身；登出會刪除。

## 7. 常駐（二選一，都不需要 root）

目前**沒有**啟用；確認相機流程後再開。

### 7a. user systemd（需要 `loginctl enable-linger pi`）

```ini
# ~/.config/systemd/user/okam-hub.service
[Unit]
Description=okam-hub
After=network-online.target
Wants=network-online.target

[Service]
WorkingDirectory=%h/okam-hub
EnvironmentFile=-%h/.config/okam-hub.env
ExecStart=%h/okam-hub/.venv/bin/python -m hub serve --config %h/okam-hub/config.toml --host 0.0.0.0 --port 8088
Restart=always
RestartSec=10
MemoryMax=400M

[Install]
WantedBy=default.target
```

`mediamtx` 另外一個 unit（`ExecStart=%h/okam-hub/bin/mediamtx %h/okam-hub/mediamtx.yml`），
或先用 crontab。

### 7b. crontab `@reboot`

```cron
@reboot cd /home/pi/okam-hub && setsid nohup bin/mediamtx mediamtx.yml >> state/mediamtx.log 2>&1 &
@reboot cd /home/pi/okam-hub && setsid nohup .venv/bin/python -m hub serve --config config.toml --host 0.0.0.0 --port 8088 >> state/hub.log 2>&1 &
```

重開後 `pgrep -af 'hub serve|mediamtx'` 確認。

## 8. 保存、配額與清理（M1.1 契約）

範圍：`quota_gb` 只涵蓋**保留資料**（片段＋截圖＋連續分段＋DB）。ring 是暫存，
另有 `ring_max_bytes`；組裝暫存以 `clip_reserve_bytes` 為上限。

- 每 `sweep_interval` 秒跑一次 `retention.sweep`：刪 `retention_days` 以前的事件、
  片段、截圖與連續分段；清掉孤兒檔與崩潰遺留的 `clip-*`；修剪 ring；
  `wal_checkpoint(TRUNCATE)`（新 DB 另有 incremental auto-vacuum）。
- 每事件寫入前先預留，`retained + reserved + request ≤ quota`；併發事件由單鎖
  序列化。片段有 `max_clip_bytes` 硬上限（ffmpeg `-fs`），失敗即刪。
- 剩餘空間低於 `min_free_bytes` 時拒寫；ingest 在不足時不啟動並標記 `paused`。
- 手動立即清理與容量估算：

```bash
.venv/bin/python -m hub sweep --config config.toml
.venv/bin/python -m hub capacity --media '<實測片段>'   --clip-seconds 18 --events-per-day 37 --quota-gb 6 --stress
```

- **6 GB 的邊界**：片長契約 5+10 s、實際 15–21 s；18 s 模型下 2.5 Mbps 可持續
  **158 事件／日**；移動偵測 30 秒冷卻最壞 2,880／日，6 GB 只夠 0.38 天。37 事件／日是舊 watcher 的
  量級，不是保證。事件率超標時先停下調整（提高 quota、加 USB SSD、
  用相機原生事件），**不得縮短片長或延長 cooldown 造成漏事件**。

## 8.1 S3／上傳

- 上傳是非同步佇列：`POST /events` 回應 `meta.upload=queued`，不等待 S3。
- `/health` 只回 S3 快取（`ok` 可能是 `null`）；要探測用
  `POST /storage/s3-check`（短逾時，失敗約 3–7 秒）。
- S3 掛掉時事件、查詢、播放、下載仍在本機；失敗計數在 `/storage.uploads`，
  本機檔不會被刪。

## 9. 疑難排解

| 症狀 | 先檢查 |
| --- | --- |
| `/health` 200 但 `reachable:false` | `ingest.door.last_error`；`ffprobe` 能否直接開相機 |
| `POST /events` 201 但 clip null | `meta.errors`；ring 是否有段（`ring_segments`）；相機是否斷線 |
| 片段比 `clip_seconds` 長 | 正常：以完整 ring 段為準（2 秒一段、要求 6 秒會得到 8 秒） |
| `storage.state=over_quota` | 提高 `quota_gb` 或處理事件率；**不要**直接刪檔或降七天 |
| `storage.state=low_disk` | 清其他資料或加大磁碟；hub 已停止新片段 |
| 上傳一直 `failed` | 用 `/storage/s3-check` 看憑證/端點；本機流程不受影響 |
| 事件 201 但 clip/snapshot null | 看 `meta.skipped`（quota/disk）或 `errors`（ring stale） |
| `reachable:false` 但 `running:true` | 看 `ring_live`／`ring_age_s`；畫面可能已斷 |
| UI 登入出現 `Form data requires...` | 安裝 `python-multipart` |
| 手機看不到即時 | mediamtx 是否在跑；`/cameras` 的 `whep` 是否為 `http://<PI_IP>:8889/door/whep` |
| 兩個客戶端互踢 | 確認 mediamtx 沒有 `source: rtsp://…相機…`；只讓 hub 拉 |
| shutdown 很慢 | ingest 會對 ffmpeg 送 SIGINT 並等 8 秒，屬正常 |

## 10. 遠端

Pi 已在 tailnet（`<TAILSCALE_IP>`）。只綁 tailnet：

```bash
.venv/bin/python -m hub serve --config config.toml --host <TAILSCALE_IP> --port 8088
```

**不要**開 public funnel 或 router port forward 到 hub。
