# 無雲端 AI 攝影機：架構、採購與驗收計畫

> 決策日期：2026-10-24
> 範圍：自有住宅的門口與室內攝影機；不含原廠雲端服務的攻擊。
> 前身：BMW1 門鈴（Ingenic T31Z，Linux 3.10.14）與 `okam-watch`。

---

## 1. 決策摘要

| 項目 | 決定 | 理由 |
| --- | --- | --- |
| 相機 | **Seeed reCamera 2002W 8GB + 社群 Linux 7.2 port** | 目前唯一有公開實作證據、相機 SoC 本身跑 Linux 7.x 的開源硬體 |
| 主機 | **先用手上 Pi 4（4 GB）驗證**；不足再換 x86 + iGPU/NPU | 先證明管線，不急著買算力 |
| 儲存 | **S3 相容**（Cloudflare R2 / Backblaze B2 / 自架 MinIO） | 與 App 解耦、可換供應商、可只開 egress |
| 遠端 | **Tailscale**（不開 inbound port） | 既有 Pi 已在用；App 走 tailnet |
| App | **只連主機**，不直連相機、不經 vendor SDK | 直連相機就必須保留 vendor P2P/雲，等於沒去雲端化 |
| BMW1 | **退役**；LAN 直連實驗列為可選 | 靜態上沒有 LAN HTTP/RTSP，取流全靠 P2P + eye4 wake |

**一句話架構**：

```
[reCamera 2002W] ──RTSP/WebRTC/MQTT──> [Pi 4 hub] ──S3──> [R2/B2/MinIO]
        │                                  │
        └── 隔離 VLAN，無 WAN 出口           └── [App]（LAN / Tailscale）
```

相機永遠拿不到 WAN；主機是唯一出口；App 只信任主機。

---

## 2. 為什麼不繼續用 BMW1

已在 `docs/FIRMWARE_ANALYSIS.md`、`docs/CGI_DOCMD_ROOT_RCE.md`、`docs/PROTOCOL.md` 建立的事實：

- 相機是 Ingenic T31Z、Linux 3.10.14、8 MB SPI NOR、64 MB DDR、GC2063、2304×1296。
- Station mode **沒有 LAN HTTP、沒有 RTSP**：`encoder` 內 `RTSP` 字串數為 0，整個 rootfs 找不到
  `RTSP/1.0`／`DESCRIBE`；`rtspenable`／`rtspport` 只是設定欄位名，沒有伺服器實作。
- 主機端取流是 `wake`（eye4 雲端 wake key）→ `connect`；沒有 wake 時 helper 回 state 7。
- 也就是說：**不改韌體就沒有可用的本地取流路徑**。

vendor SDK 確實有 LAN 搜尋（`P2P_NodesLanSearch`、`P2P_ConnectByIP`、
`bEnableLanSearch`、UDP broadcast），所以「完全本地 P2P」在 SDK 層存在；但目前的
Python bridge 沒接這條路，且相機會睡。這件事列為 §9 的可選實驗，不阻擋新硬體。

---

## 3. 選定硬體：reCamera 2002W 的真實限制

規格（[Seeed Wiki](https://wiki.seeedstudio.com/cn/recamera_2002_series_hardware_and_specs/)）：

| 項目 | 數值 |
| --- | --- |
| SoC | Sophgo SG2002：C906@1 GHz + C906@700 MHz + 8051 MCU |
| NPU | 1 TOPS @ INT8 |
| RAM | 256 MB |
| 感測器 | OV5647、5 MP、1/4"、F2.8、3.46 mm、**65° FOV** |
| 影像 | 1080p30；靜態 2592×1944 |
| 儲存 | **64 GB eMMC**（8 GB 版放不下 kernel7 A/B）＋ microSD |
| 網路 | 100 Mbps Ethernet；Wi-Fi 2.4/5 GHz + BT（2002W） |
| 供電 | **USB-C 5 V 1 A** |
| 尺寸 | 40 × 40 × 36.5 mm |
| 補光 | 4 × 0.3 W **白光** LED |
| 音訊 | 板載麥克風、外接喇叭 |
| 其他 | UART 115200 測試點、user key、3 顆指示燈 |

軟體（[kernel7 port](https://github.com/djairjr/recamera-linux-kernel7)、
[論壇](https://forum.seeedstudio.com/t/recamera-os-kernel-linux-7-2/295923)）：

- **Linux 7.2** + 22 個 patch、Buildroot 2026.05.3、musl、GCC 15.3。
- Sophgo multimedia stack（ISP、VPSS、H.264/JPEG、NPU）從 5.10 port 到 7.2。
- NPU：YOLOv8/11 detect ~25 fps、pose ~17 fps、segment ~12 fps（開著 RTSP 串流時）。
- `recamerad`：網頁、WebRTC、RTSP、MJPEG、MQTT + Home Assistant discovery、LLM/VLM。
- eMMC A/B（各 8 GiB）＋ `/data`；SD 卡安裝／救援；更新失敗自動回退。
- 實測：~29% CPU、7–17 MB RSS、ION 26–36/48 MB、約 164 MB RAM 可用。

### 3.1 它不能做的事（必須接受或補償）

1. **不是戶外機**：沒有 IP 等級、沒有防水接頭、沒有加熱/散熱設計。
2. **沒有 IR**：只有 4 顆 0.3 W 白光；且 OV5647 模組可能帶 IR-cut，加 IR 補光不一定有效。
3. **視角只有 65°**：門口若需要 120° 以上，這個鏡頭不夠；2002W 的鏡頭是固定式，不易換。
4. **沒有 PoE**：USB-C 5 V 1 A；戶外要嘛拉 USB 線，要嘛用 PoE splitter。
5. **1 TOPS / 256 MB**：只適合一個小模型（person/pose/animal）；打架、火災時序模型、VLM 要放主機。
6. **port 很新**：2026-10-21 才公開的單人專案；7.2 不是 7.3；目前只驗證 OV5647。
7. **沒有 RTC 電池**：斷電後時間從 1970 起；TLS/MQTT 憑證會失敗，靠 `/data` 還原與 NTP。

### 3.2 替代方案（若不接受上述限制）

| 方案 | 優點 | 代價 |
| --- | --- | --- |
| **reCamera HQ PoE** | PoE 802.3af、M12 可換鏡、93° DFOV/84° HFOV、GC2053 1/2.9"、-20~50°C | kernel7 port 目前只驗證 OV5647；GC2053 要自己補 sensor driver + DT + ISP tuning |
| **reCamera Pro** | RV1126B 4×A53、**3 TOPS**、4K、6 軸 IMU、聲音模型、RTSP/MQTT/HTTP | **不是 Linux 7**（官方 Linux；實驗 Debian 13） |
| **Raspberry Pi 5 + CM3 + mainline 7.3** | 7.x、可換鏡、PoE/IR 容易、生態成熟 | 相機堆疊（libcamera/PiSP）在 7.x 還要驗證；體積/功耗較大 |

**本計畫先用 2002W 驗證 Linux 7.2 + NPU + RTSP + 主機管線**；戶外長期可靠性由 M2 的
7 天實測決定。若 M2 不合格，改用 HQ PoE（補 GC2053）或 Pro（放棄相機端 Linux 7）。

---

## 4. 戶外化工程

2002W 要裝在門口，必須補齊四件事：**外殼、供電、補光、散熱**。

### 4.1 外殼

- IP65 ABS 盒，約 100 × 68 × 50 mm，透明 PC 上蓋；鏡頭貼近視窗，四周用黑色泡棉遮光，
  避免 4 顆白光 LED 在視窗上形成反射。
- 底部 cable gland（M12/M16）＋ 滴水彎；盒內放乾燥劑與 Gore 透氣閥。
- 白色或淺色外殼、裝在屋簷/遮蔭處；不要正面曝曬。
- 被動防盜：security torx 螺絲、裝高於 2.2 m、線材走管。

### 4.2 供電與網路

- **PoE 802.3af splitter → 5 V/2.4 A USB-C + 100 Mbps data**；PoE 交換器或 injector 供電。
- 2002W 的 RJ45 接 splitter 的 data 埠，USB-C 接 5 V；一條戶外 Cat5e/6 進屋。
- 若 Wi-Fi 5 GHz 在門口訊號良好，可只用 USB-C 供電；但戶外 2.4 GHz 干擾與下雨衰減要實測。
- 建議 PoE 交換器接 UPS；相機端不要熱插拔 USB-C。

### 4.3 補光

- 先用外部 **10 W 暖白 LED 投光燈**，由主機在 person 事件時透過 MQTT 智慧插座開啟；
  2002W 的 0.3 W 白光只適合近距離補光，不適合庭院。
- 若 OV5647 模組確認有 IR-cut，**不要買 IR 投光燈**（紅外會被濾掉）；改用白光。
- 路燈/門燈可當常亮光源；把「夜間是否夠亮」列入 M2 驗收。

### 4.4 散熱與可靠性

- 5 V × 1 A = 5 W 全負載；密閉盒在夏日陽光下可能超過 60°C。
- 裝遮蔭、白色外殼、金屬背板導熱、Gore 閥；必要時加 5 V 小風扇（會進塵，不建議）。
- kernel7 有 thermal driver（hot 85°C / critical 110°C）與 DDR 溫度補償；用
  `/sys/class/thermal/thermal_zone0/temp` 記錄 7 天。
- 7 天 soak：RTSP 連續、NPU 連續、每天重開一次、斷網/斷電各一次，確認 A/B 回退。

### 4.5 視角

- 65° FOV 在 2.5 m 處約涵蓋 2.9 m 寬；在 1.5 m 處約 1.7 m。
- 門口建議裝在門側上方 2.0–2.5 m，向下 20–30°，對準接近路徑；不要期待它能同時看到
  地面包裹與整條走廊。
- 若視角不足，M2 直接改 HQ PoE（93°、M12 可換鏡），不要勉強用 2002W。

---

## 5. 系統架構

```
                    ┌─────────────────────────────┐
                    │  reCamera 2002W (Linux 7.2) │
                    │  YOLO on NPU / RTSP / MQTT  │
                    └──────────┬──────────────────┘
                               │ 隔離 VLAN，預設路由黑洞
                    ┌──────────▼──────────────────┐
                    │  Pi 4 hub                    │
                    │  - RTSP ingest / 錄影         │
                    │  - 事件 API / SQLite          │
                    │  - 人臉辨識（既有 YuNet/SFace）│
                    │  - S3 上傳                    │
                    │  - MQTT / WebRTC 代理         │
                    └───────┬──────────────┬───────┘
                            │              │
                  ┌─────────▼────┐   ┌─────▼──────────┐
                  │ R2/B2/MinIO  │   │ App（LAN/Tailscale）│
                  └──────────────┘   └────────────────┘
```

### 5.1 網路

- 相機接 isolated VLAN（或獨立 SSID）：
  - 只允許到 hub 的 RTSP/WebRTC/MQTT 埠；
  - 不給 default gateway，或 firewall drop 所有 WAN；
  - 不設 DNS，或只給內部 DNS。
- hub 是唯一有 S3 egress 的機器；App 只到 hub。
- 遠端用 Tailscale；不開 router port forward。

### 5.2 串流

- 相機 `rtsp://recamera:<password>@<ip>:554/live`（kernel7 預設）。
- hub 用 `mediamtx` 轉 WebRTC/HLS 給 App；錄影用 `ffmpeg -c copy` 分段。
- 事件 clip：由 hub 對 RTSP 取 10 s（`-t 10 -c copy`），必要時轉碼。

### 5.3 事件與 AI 分工

| 事件 | 主要訊號 | 方法 | 執行位置 | 難度 | 備註 |
| --- | --- | --- | --- | --- | --- |
| 陌生人 | 人臉 + 人形 | YuNet/SFace + YOLO person | 主機（人臉）＋相機（人形） | 中 | 需家人名單；沿用 `okam-watch` 的量測方法 |
| 火災/煙 | 火焰/煙霧 | 自訓 YOLO + 時序確認 | 相機（初篩）＋主機 | 高 | 誤報高；加煙霧感測器 |
| 水災 | 水面線 | 分割 + 參考線/homography | 主機 | 中 | 反光/夜間難；加漏水感測器 |
| 地震 | 加速度 | MEMS 加速度計（USB/I2C）或手機 | 主機 | 中 | **相機無法偵測**；P 波/S 波 |
| 嬰兒哭 | 音訊 | YAMNet/AST/BC-ResNet | 主機 | 中 | 需連續音訊；麥克風距離 |
| 長輩爬高 | 姿態 | YOLO pose + 區域/高度規則 | 相機/主機 | 中 | 單目尺度歧義；需校正 |
| 打架 | 時序動作 | X3D/VideoMAE/骨架序列 | 主機或雲端 GPU | 高 | 算力大、誤報高、隱私敏感 |
| 野生動物 | 動物類別 | YOLO 自訓 | 相機 | 中 | 台灣物種需自建資料集 |

**原則**：相機只跑「單幀、小模型、低延遲」；主機跑「多幀、時序、需要身分或音訊」；
地震/水災/煙霧用專用感測器，不靠影像硬撐。

---

## 6. 里程碑與驗收

### M0：主機管線（無相機，現在做）

- `tools/okam-hub/`：RTSP ingest → 錄影 → SQLite 事件 → S3 上傳 → API。
- 用合成 RTSP（ffmpeg testsrc）+ 本機 MinIO 驗證。
- 驗收：
  - `POST /events` 取 10 s clip，本地檔與 S3 物件都存在；
  - `GET /events` 列出；`GET /events/{id}/clip` 可下載；
  - `GET /health` 回報相機可達、磁碟、S3；
  - 相機離線時事件仍建立（201），錯誤記在 `meta.errors`，不 crash；
  - Pi 4 上 user-level 可跑，RSS < 300 MB。

### M1：相機 bring-up（硬體到貨）

- 依 [reCamera 建置與驗收](RECAMERA_BRINGUP.md)：Docker build（20 GB、~1 h）→ SD 卡 →
  開機 → `emmc-install`。
- **建置已完成（2026-10-24）**：upstream 沒有 prebuilt image，但本機用 Docker Desktop
  ＋ ext4 named volume 建出 `sdcard.img`（585 MiB），雜湊與內容見
  [RECAMERA_BRINGUP §1.1](RECAMERA_BRINGUP.md)。**現在唯一阻塞是硬體狀態待確認**
  （本輪 LAN／USB 未發現，需使用者確認是否已購買／到貨）。
  （本節舊版寫「卡 Docker／沒有 image」，已過期。）
- 驗收：RTSP 可看、NPU YOLO 可跑、Ethernet/Wi-Fi 可用、A/B 更新與回退可用、
  72 h 連續不過熱、斷電後可自動回來。
- 保留原廠 eMMC 映像與 SD 救援卡。

### M2：戶外化（外殼/PoE/補光）

- 依 [reCamera 建置與驗收 §6](RECAMERA_BRINGUP.md)：IP65 外殼、PoE splitter、暖白投光燈。
- 7 天 soak：白天/夜晚/下雨（或灑水）/斷網/斷電。
- 驗收：夜間人臉可辨（或明確接受不可辨）、無進水、溫度 < 70°C、無 watchdog reboot。
- Go/No-Go：不合格就換 HQ PoE 或 Pro，不硬撐。

### M3：App

- Android `com.okampro.replace` 改為只連 hub API；移除 vendor SDK 依賴。
- 驗收：LAN 與 Tailscale 各看一次直播、事件列表、clip 回放、推播。

### M4：AI 事件

- 先做「人形 + 陌生人 + 長輩爬高」（已有臉部基礎）。
- 再做「火災/煙」自訓模型與「嬰兒哭」音訊。
- 地震/水災先接感測器，不承諾影像偵測。

---

## 7. 採購清單（BOM）

| 類別 | 規格 | 數量 | 備註 |
| --- | --- | --- | --- |
| 相機 | Seeed reCamera 2002w **64 GB** | 1 | 8 GB 版不足 A/B；2002w 8GB 缺貨。價格見交付文件 §3.2 |
| 救援卡 | microSD 32 GB（A1/A2） | 1 | 安裝與救援 |
| PoE | 802.3af splitter → 5 V/2.4 A USB-C + 100 M data | 1 | 確認有 data passthrough |
| PoE | 802.3af injector 或 PoE 交換器 | 1 | 交換器優先，接 UPS |
| 外殼 | IP65 ABS 100×68×50 mm、透明 PC 蓋、cable gland | 1 | 加乾燥劑/Gore 閥 |
| 補光 | 10 W 暖白 LED 投光燈 + MQTT 智慧插座 | 1 | 先確認 OV5647 是否有 IR-cut |
| 線材 | Cat5e/6 戶外線、USB-C 短線 | 1 套 | 滴水彎 |
| 安裝 | 不鏽鋼支架、security torx 螺絲 | 1 套 | 高於 2.2 m |
| 工具 | USB-TTL 3.3 V（UART）、三用電表 | 1 套 | 救援與量測 |

> 價格、庫存與運費見 [STABLE_CAMERA_DELIVERY §3.2](STABLE_CAMERA_DELIVERY.md)（2026-10-24 查詢）。本表只固定規格與數量；未下單。

---

## 8. 風險與回滾

| 風險 | 機率 | 影響 | 對策 |
| --- | --- | --- | --- |
| kernel7 port 不穩/不再維護 | 中 | 高 | 先 72 h + 7 天 soak；保留原廠映像與 SD 救援；必要時回 5.10 |
| 戶外過熱/進水 | 中 | 高 | 遮蔭、IP65、Gore 閥、7 天實測；不合格換 HQ PoE |
| 65° 視角不足 | 高 | 中 | 調位置；不合格換 HQ PoE（93°、M12） |
| 夜間不可用 | 高 | 中 | 外部暖白投光燈；確認 IR-cut；必要時換 Pro/其他 |
| 1 TOPS 不足 | 中 | 中 | 相機只跑單模型；時序/LLM 放主機 |
| Pi 4 算力不足 | 中 | 中 | 先驗證管線；必要時 x86 + iGPU/NPU |
| 單人專案供應/停產 | 中 | 中 | 先買 1 台；不大量採購 |
| 法律/隱私 | 中 | 高 | 既有 `docs/FACE_WATCHLIST_FEASIBILITY.md`、`research/tw-privacy/`；門口對準與同意書 |

**回滾**：BMW1 不動、不燒；新相機用 SD 卡啟動，eMMC 安裝前先備份原廠映像；
hub 與 App 都可獨立停用，不影響現有 `okam-watch`。

---

## 9. BMW1 LAN 直連實驗（已執行，negative result）

目的：回答「原廠 P2P 是否能在沒有 eye4 的情況下，只靠 LAN 取流」。

### 9.1 原定步驟

1. 路由器找到相機（MAC 前綴 `B4:61:E9`，Sichuan AI-Link），設 DHCP 保留。
2. 用「家長控制/存取控制/防火牆」**只封相機的 WAN**，保留 LAN。
3. 從 Pi `ping <camera>` 應通；Pi 對外網路仍正常。
4. 觸發相機（走過/按門鈴）讓它醒著。
5. 在 Pi 跑單次 capture（`okam-watch` 或 `capture.py`），看 log 是否出現
   `direct-accept`／`direct-punch` 並取到幀。
6. 完成後解除封鎖；相機若失聯，拔電重開。

### 9.2 2026-10-24 實測結果

- 相機在 LAN 上（`<CAMERA_IP>`，MAC `<DEVICE_MAC>`），但 ping
  **638–665 ms、33 % 丟包**。
- `okam-root` 的雲端 wake + P2P connect 連續 **4/4 失敗**
  （`camera did not establish a native P2P session`）。
- Ghidra 反編譯 `P2P_NodesLanSearch(char *out, uint timeout_ms)`：
  對每個介面廣播、只接受 **`F1 41`** 回覆；請求封包 128 bytes，
  offset 2 固定 `7d 6c`，offset 4 是介面/broadcast IP。
- 依此格式在 Pi 上跑 **10 分鐘連續廣播**（`/tmp/lanprobe.log`，每 0.4 s 一輪，
  涵蓋 `<LAN_BROADCAST>:32100`、`255.255.255.255:32100`、`<CAMERA_IP>:32100`）：
  **`done replies= 0`**。

**結論**：相機端確實有 LAN search responder，但它只在 **SoC 醒著**時執行；
這台電池門鈴的喚醒路徑仍依賴 eye4 雲端，沒有雲端 wake 就不會為了 LAN 搜尋而醒。
因此 **BMW1 不適合作為無雲端方案**，退役為對照組，不再投入逆向成本。
（若日後要救，唯一方向是改韌體讓 SoC 常醒或加本地 wake daemon，成本高於換硬體。）

### 9.3 保留價值

- `P2P_NodesLanSearch` 的行為與封包格式已記錄，未來若要研究其他 Eye4 機型可重用。
- BMW1 的 root、CGI、SD 回放與人臉資料仍可作為對照，但不再擋新硬體。


---

## 10. 待確認（2026-10-24 22:20 更新）

- **2002W 採購**：§9 的 negative result 已排除 BMW1，但**尚未購買**；需先在 2002w 64GB 與 2002 64GB＋PoE 底板間選定（見交付文件 §3.2），再下單。
  採購狀態**待使用者確認**（本輪 LAN／USB 未發現實機）；hub 驗證因此只能用
  合成／錄製來源。
- **kernel7 建置**：已完成（2026-10-24）。C: 的 NTFS build 失敗後改用 Docker
  named volume；`sdcard.img` 585 MiB、kernel `7.2.0`、SHA-256
  `7d0291a5…`，詳見 [RECAMERA_BRINGUP §1.1](RECAMERA_BRINGUP.md)。
  INSTALL 分割區的 `SHA256SUMS` 已逐檔驗證通過，`recamerad` 內含 RTSP 實作。
- **hub**：M1 已在 Pi 4 上以真實 ffmpeg/mediamtx 驗證（單拉、ring、事件前滾、
  手機 UI、七天清理、配額）；進度與未完成項見
  [STABLE_CAMERA_DELIVERY](STABLE_CAMERA_DELIVERY.md)。
- 2002W 到貨後，OV5647 模組是否帶 IR-cut（決定夜視方案）。
- 門口實際安裝位置、高度、遮蔭、PoE 走線。
- 是否需要雙向語音（WebRTC audio）與門鈴按鈕（2002W 的 user key 可當按鈕）。
