# reCamera 2002W：建置、燒錄與驗收

> 目標硬體：Seeed reCamera 2002W 8 GB（SG2002，OV5647，1 TOPS）。
> 目標系統：社群 **Linux 7.2** port（`djairjr/recamera-linux-kernel7`）。
> 這份文件是 [無雲端 AI 攝影機計畫](CLOUDFREE_CAMERA_PLAN.md) 的 M1/M2 執行細則。

---

## 0. 前置狀態（2026-10-24 22:20）

- upstream `recamera-linux-kernel7` **沒有 GitHub release / 預建 `sdcard.img`**，
  必須自己建置（Docker + 約 20 GB 磁碟 + 1 小時以上）。
- **本專案已經建置完成**：產物在開發機 `/mnt/c/okam-build/out/`，`sdcard.img`
  585 MiB、SHA-256 `7d0291a5…`，內容與雜湊見 §1.1。
- **硬體未購買**（使用者 2026-10-24 確認）；採購前置（64 GB 必要性、價格、庫存、PoE）見
  [STABLE_CAMERA_DELIVERY §3.2](STABLE_CAMERA_DELIVERY.md)。
- 本輪在 LAN（ping sweep／ARP／554/80/8080）
  與 USB 列舉也都沒有發現 SG2002 裝置，與「未購買」一致。
  所以本文件 §3 之後的開機、eMMC 安裝、72 h 驗收都還沒執行。
- hub 端的對應工作已完成並在 Pi 4 上驗證，見
  [STABLE_CAMERA_DELIVERY](STABLE_CAMERA_DELIVERY.md)。

目前環境：

| 機器 | Docker | sudo | 磁碟 | 結論 |
| --- | --- | --- | --- | --- |
| Kali（WSL2） | CLI 存在，但 WSL integration 未開 | 無 | 782 GB | 啟用 Docker Desktop WSL integration 後可建置 |
| Pi 4 | 無 | 無 | 15 GB | 不適合（磁碟/記憶體/無 Docker） |

### 0.1 三個可行做法

1. **啟用 Windows Docker Desktop 的 WSL integration（建議）**
   Docker Desktop → Settings → Resources → WSL Integration → 勾選 Kali → Apply & Restart。
   之後在 Kali `docker info` 應成功，再照 §1 建置。
2. **雲端 Linux VM**
   Ubuntu 24.04、4 vCPU / 8 GB / 40 GB，安裝 Docker，照 §1 建置，最後把
   `sdcard.img` 下載回來。適合不想動 Windows 設定的情況。
3. **另一台有 Docker 的 Linux 機器**
   任何 x86_64 或 aarch64 皆可；`container/run.sh` 會用對應的 toolchain image。

> 在建置成功前，**不要**先買周邊或改動 BMW1；硬體到貨也不能開機驗證 7.2。

---

## 1. 建置 Linux 7.2 映像

> ⚠️ **build tree 必須放在 case-sensitive 的 Linux 檔案系統（ext4）。**
> 2026-10-24 實測：把 tree 放在 Windows `C:`（NTFS/DrvFs）會在 ncurses terminfo
> 失敗（`.../terminfo/a/ansi: No such file or directory`），因為 `ansi`/`ANSI`
> 在 case-insensitive 檔案系統上撞名，且 symlink 行為不同。這不是 patch 一兩個
> 檔案能解的；請用 WSL ext4、雲端 VM，或 Docker named volume。

```bash
git clone --recurse-submodules https://github.com/djairjr/recamera-linux-kernel7.git
cd recamera-linux-kernel7

# Buildroot toolchain image，約 18 分鐘
docker build -t recamera-build:latest container/

# defconfig + 完整建置，第一次約 1 小時以上
container/run.sh make sg2002_recamera_emmc_defconfig
container/run.sh make all

ls -lh output/sg2002_recamera_emmc/images/sdcard.img
```

建置要點：

- `--recurse-submodules` 不可省；Buildroot 是 submodule。
- 第一次會下載大量原始碼；確保 20 GB 以上空間與穩定網路。
- 若 `docker build` 因記憶體被 OOM，把 Docker Desktop 記憶體調到 ≥ 6 GB。
- 建置產物 `sdcard.img` 就是 SD 卡映像；`recamera-update-*.rcu` 是 eMMC 更新包。

### 1.1 2026-10-24 實測建置結果

- 方法：Docker Desktop（Windows engine）＋ **named volume** `recamera-build-vol`；
  source 以 tar 串流進 volume，避開 C: 的 case-insensitive/symlink 問題。
- `sdcard.img`：**585 MiB（613,416,960 bytes）**，
  SHA-256 `7d0291a5d56bf7ba0c06779e19b88dd725762fdf14e66b23cc96cc03c85f4dcf`。
- Kernel：`Linux version 7.2.0 ... Buildroot 2026.05.3 ... GCC 15.3.0`
  （由 image 內的 `Image.gz` 解出，不是檔名推測）。
- `VERSION`：`reCamera 7.2 2026-10-24T10:43:21Z`。
- 分區：p1 boot 64 MiB FAT32、p2 rootfs 200 MiB ext4、p3 install 320 MiB FAT32。
- eMMC 更新包：`recamera-update-7.2-2026-10-24T10-43-21Z.rcu`（27 MiB）。
- 產物位置（開發機）：`/mnt/c/okam-build/out/`。
- **額外驗證（2026-10-24 22:00）**：
  - p3（INSTALL，FAT32）內的 `SHA256SUMS` 對 `fip.bin`、`boot.itb`、
    `rootfs.ext4`、`uboot-env.bin`、`VERSION` 全部 `OK`。
  - `Image.gz` 的內核字串為 `Linux version 7.2.0 … riscv64-buildroot-linux-musl …`
    `Buildroot 2026.05.3`、`GCC 15.3.0`，與文件一致。
  - rootfs 內有 `recamerad`（4.79 MB）、`recamera-yolo`、`recamera-vicap`、
    `recamera-events`、`emmc-install`、`/etc/init.d/S90recamerad`、
    `S41bt-hci`、`S45usbnet`、`S00timestamp`。
  - `recamerad` 內含 RTSP 實作（`recamerad/src/rtsp.rs`、`RTSP/1.0`、
    `rtsp.kbps`、`rtsp.gop`、`rtsp_viewers`）。
  - 這些都是**靜態**證據（L2）；能否開機、RTSP 實際 URL/密碼、夜間與溫度，
    仍要等硬體。

## 2. 寫入 SD 卡

先在 Linux 確認裝置，**不要猜 `/dev/sdX`**：

```bash
lsblk -o NAME,SIZE,MODEL,TRAN
```

確認是那張 SD 卡後：

```bash
pkexec bash "$PWD/scripts/write-sd-image.sh" \
  "$PWD/output/sg2002_recamera_emmc/images/sdcard.img" /dev/sdX
```

若在 WSL：

- WSL 預設看不到 SD 讀卡機；用 Windows 的 **Raspberry Pi Imager / balenaEtcher**
  直接把 `sdcard.img` 寫到卡上最簡單。
- 或用 `usbipd-win` 把讀卡機 attach 進 WSL，再用上面的命令。
- 寫入後 Windows 可能提示「格式化」；**不要格式化**。

## 3. 第一次開機（SD 卡）

1. 插卡、接 USB-C 5 V/1 A（或 PoE splitter 的 5 V 輸出）。
2. 相機的 boot ROM 會**優先從 SD 卡開機**；這就是救援路徑。
3. 取得 IP：
   - USB-C 網路（NCM）：`<GATEWAY_IP>`
   - 或路由器 DHCP 清單（主機名 `recamera`）
   - 或 `arp-scan --localnet`
4. 連線：

   ```bash
   ssh recamera@<GATEWAY_IP>       # 密碼 recamera
   # 或 ssh recamera@<LAN IP>
   ```

5. **先改密碼**（System 頁或 `passwd`），再繼續。
6. 安裝到 eMMC（會清掉原廠系統）：

   ```bash
   su                              # 同一個密碼
   emmc-install                    # 先看它要做什麼
   emmc-install --yes
   ```

7. 關機、拔 SD 卡、重開；此時從 eMMC 的 A/B 槽開機。

> 想保留原廠系統：在 `emmc-install` 前，先從 Seeed 下載原廠 recovery image，
> 或先用 SD 卡跑 7.2 驗證，確認沒問題再裝 eMMC。

## 4. 基本設定

### 4.1 網路

- 有線：base board 的 RJ45（100 Mbps），接 PoE splitter 的 data 埠。
- Wi-Fi：`/etc/wpa_supplicant.conf` 或 `wpa_cli`；**建議 5 GHz**。
  kernel7 port 已知 2.4 GHz channel 5–7 會被 SDIO 干擾；文件已把 SDIO 降到 37.5 MHz，
  但仍建議避開。
- 路由器給固定 DHCP 保留；相機放在隔離 VLAN，**不給 WAN**。

### 4.2 時間

- 沒有 RTC 電池；斷電後從 1970 起。
- `/data` 會保存最後時間，開機後 NTP 校正；TLS/MQTT 憑證要等時間正確。
- 內網可跑自己的 NTP，或允許到 pool.ntp.org（這是相機唯一需要的 WAN，若你允許）。

### 4.3 帳號與服務

- 改 `recamera` 密碼；SSH 只開在 LAN/VLAN。
- 不需要的服務關掉（Bluetooth、未使用的 web 功能）。
- 更新一律用 System 頁的 `.rcu`，走 A/B，不直接 dd eMMC。

## 5. 驗收（M1）

| 項目 | 命令 / 方法 | 通過條件 |
| --- | --- | --- |
| RTSP | `ffprobe -v error -rtsp_transport tcp -show_entries stream=codec_name,width,height -of json rtsp://recamera:<pw>@<ip>:554/live` | 有 h264/h265、1280×720 或 1920×1080 |
| Web UI | 瀏覽器開 `http://<ip>` | 可登入、可看即時 |
| NPU | 上傳 YOLOv8/11 `.cvimodel` + `.json`，開 detection | 有框、fps 合理（detect ~25） |
| 串流 + 推論 | 同時開 RTSP 與 detection | 不 crash、不掉流 |
| 溫度 | `cat /sys/class/thermal/thermal_zone0/temp` | 室溫下 < 70°C；72 h 無 throttle |
| 記憶體 | `free -m`、`cat /proc/meminfo` | 可用 > 50 MB；無 OOM |
| 連續 | 72 h RTSP + detection | 無 watchdog reboot、無 I/O error |
| A/B 更新 | 上傳 `.rcu` → Reboot into new version | 新槽啟動、確認；失敗三次自動回退 |
| 斷電 | 拔電 10 s 再上電 | 自動回來、時間由 NTP 校正 |
| 功耗 | USB-C 電流表 | 5 V 下 < 1 A（含 Wi-Fi） |

### 5.1 已知限制（驗收時要記錄，不是 bug）

- 只有 OV5647 被驗證；其他 sensor 要自己 port。
- 沒有 IR；只有 4 顆 0.3 W 白光。
- 65° FOV；門口構圖要實測。
- 7.2 不是 7.3；port 是 2026-10-21 才公開的單人專案。
- 無 RTC；開機後時間才會正確。

## 6. 戶外化（M2）

1. **外殼**：IP65 ABS 100×68×50 mm、透明 PC 窗、cable gland、乾燥劑、Gore 閥。
   鏡頭貼近視窗，四周黑色泡棉遮光；**先關掉板載白光 LED**，避免窗面反射。
2. **供電**：802.3af PoE splitter → 5 V/2.4 A USB-C + 100 M data；PoE 交換器接 UPS。
3. **補光**：10 W 暖白 LED 投光燈 + MQTT 智慧插座，由 hub 的 person 事件觸發。
   先確認 OV5647 模組是否有 IR-cut；若有，IR 投光燈無效。
4. **散熱**：裝屋簷/遮蔭、白色外殼、金屬背板；夏天量測盒內溫度。
5. **安裝**：門側上方 2.0–2.5 m，向下 20–30°，對準接近路徑；security torx 螺絲。

### 6.1 7 天 soak

- 每天：白天/夜晚各一次人臉與人形測試；記錄 fps、溫度、RSS。
- 一次斷網 10 分鐘、一次斷電、一次下雨/灑水。
- 通過條件：無進水、無過熱、無 reboot、事件不丟、A/B 仍可更新。
- 不合格：改用 **reCamera HQ PoE**（93°、M12、PoE、-20~50°C），
  但要把 GC2053 port 到 7.2（sensor driver + DT + ISP tuning）。

## 7. 回滾

| 情況 | 做法 |
| --- | --- |
| 7.2 開不了機 | 插 SD 卡（boot ROM 優先從 SD 開機），重新安裝 |
| eMMC 更新失敗 | U-Boot 三次未確認會自動回上一個槽 |
| 想回原廠 | 用 Seeed 原廠 recovery image 寫 SD/eMMC |
| 完全變磚 | UART 115200（底板 tx/rx/gnd）＋ 原廠 fip；不要先拆 eMMC |

## 8. 安全

- 相機 VLAN 無 WAN；只允許到 hub 的 RTSP/WebRTC/MQTT。
- 改預設密碼；SSH key-only（若可行）。
- 不把相機 web UI 曝露到公網；需要遠端就透過 hub / Tailscale。
- 保留 `sdcard.img`、`recamera-update-*.rcu` 與原廠映像的 SHA-256。
