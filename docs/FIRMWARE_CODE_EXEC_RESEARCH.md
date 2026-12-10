# 在 BMW1 門鈴上執行任意程式碼：可行性研究

> **範圍聲明**：本文只針對**自有裝置**（使用者購買的 BMW1 門鈴，fw 48.101.170.15）。
> 不涉及原廠雲端服務（api4.eye4.cn、doraemon.eye4cloud.com 等第三方基礎設施）的攻擊，
> 只使用它們公開提供、無認證即可取得的韌體檔案。目的是取得自有裝置的控制權
> （讀回自己的錄影、啟用 RTSP、延長可用年限），不是入侵他人的設備。

狀態：**2026-09-13 靜態分析完成，尚未對裝置做任何寫入**。結論是路徑存在且可行，
但需要先建立回復能力才能動韌體。

---

## 1. 結論

**可行，而且不需要新的漏洞** —— 原廠自己的升級機制就允許把未簽章的映像檔寫進
快閃記憶體。這不是記憶體損壞類的漏洞利用，是**設計上就沒有真實性檢查**。

四條存取路徑中，三條已實證可達：

| 路徑 | 狀態 | 需要實體接觸 |
| --- | --- | --- |
| P2P CGI 通道 | **已可用**（專案有完整配方） | 否 |
| AP 模式 HTTP (<CAMERA_AP_IP>:81) | **已實證**（且還原方式已驗證） | 按重置鍵 |
| UART 序列埠 | 由韌體確認開啟，尚未接線 | 是（拆機） |
| SD 卡自動升級 | 受阻 —— 原因**不是**讀卡（`sdtotal=0` 是回報層 bug，卡有掛載），真正阻礙待釐清 | 否 |

---

## 2. 為什麼可行：升級路徑沒有真實性檢查

### 2.1 `upgrade.sh` 用 `flashcp` 原樣寫入

`/usr/bin/upgrade.sh`（rootfs 內完整可見）：

```sh
if [ $1 == 1 ]; then PATH=/mnt/sda0; else PATH=/tmp; fi

if [ -f $PATH/upgrade_file_index_1 ]; then
    /sbin/flashcp -v $PATH/upgrade_file_index_1 /dev/mtd1   # tag
fi
if [ -f $PATH/upgrade_file_index_2 ]; then
    /sbin/flashcp -v $PATH/upgrade_file_index_2 /dev/mtd2   # uImage（核心）
fi
if [ -f $PATH/upgrade_file_index_3 ]; then
    /sbin/flashcp -v $PATH/upgrade_file_index_3 /dev/mtd3   # rootfs
fi
if [ -f $PATH/upgrade_file_index_4 ]; then
    /sbin/flashcp -v $PATH/upgrade_file_index_4 /dev/mtd4   # system
fi
```

`flashcp` 是原始快閃複製工具：它確認**寫入成功**，不確認**來源可信**。沒有簽章、
沒有雜湊、沒有版本檢查。`$1 == 1` 的分支就是「從 SD 卡升級」，這也是
`checkTfUpgradeFile` 那條路。

### 2.2 升級來源是可設定的

`usr/bin/encoder` 裡完整存在這組符號與字串：

```
setAutoUpgrade              SetManualAutoUpgradeStart   ← 觸發
setAutoUpgradeHost          AutoUpgradeHost %s          ← 指向哪裡
setAutoUpgradeFile          AutoUpgradeFile %s          ← 抓哪個檔
setAutoUpgradeVersion       AutoUpgradeVersion %s
CheckAutoUpgrade            enter auto upgrade ....
CgiAutoDownFileUpgrade      auto upgrade enter reboot....
CgiUpgradeFirmWare          upgrade_firmware.cgi
                            auto_download_file.cgi
```

CGI 參數名：`host`、`filename`、`upgrade_file`、`upgrade`。

也就是說：**設定主機 → 設定檔名 → 觸發**，裝置就會去你指定的伺服器下載映像檔
並燒進 mtd。這條路徑走的是 P2P CGI 通道 —— 也就是 App 用的同一條，而專案已經
有完整的純 Python 配方（見 `FIRMWARE_ANALYSIS.md` §6.2）。

### 2.3 唯一存在的檢查是 CRC，不是簽章

韌體包裝裡有 CRC 欄位（核心 `72 7d 97 5f`、rootfs 各一），`dual_config` 也有
`crc32 not valid!`。CRC 是**完整性**檢查，不是**真實性**檢查 —— 自己重打包時
重算即可。binary 裡確實有 `validate_checksum`、`Code Signing`、`chip_verify`、
`ecdsa-with-SHA1` 等字串，但沒有證據顯示它們套用在 rootfs 上（**這是待確認的
關鍵未知，見 §5**）。

### 2.4 而且格式已經完全逆向完成

`FIRMWARE_ANALYSIS.md` §1.1 已記載包裝格式（魔數 `11223344`、標頭版本 4、
分割區表、vendor 變體 lzop 的 big-endian `usize` 與被覆寫的 magic）、
`lzo_decomp.py` 是可重現的解壓器、rootfs 是 SVR4 cpio（87 個檔案）。
**能解開就意味著能重打包。**

---

## 3. 存取路徑

### 3.1 P2P CGI 通道（已可用，不需實體接觸）

專案已有配方：wake → resolve → connect → login（用相機自己的密碼）→ 送 CGI。
App 能送的每一條 CGI，我們都能送。所以 `setAutoUpgradeHost` 與
`SetManualAutoUpgradeStart` 都在射程內。

限制：相機會睡，且不耐連續連線（本日實測 3 個事件有 2 個連不上）。升級流程
中途斷線的後果未知。

### 3.2 AP 模式 HTTP（已實證，可完全還原）

長按重置鍵至藍綠交替 → 相機廣播開放熱點 `@MC-<UID 前 7 位>` → 連上後
web server 在 `<CAMERA_AP_IP>:81`，Basic auth `admin/<VENDOR_DEFAULT_PW>`（原廠預設）。

`FIRMWARE_ANALYSIS.md` §6.3 記載已實測並成功還原（`set_users.cgi` +
`set_wifi.cgi` 恢復原密碼與 SSID，相機回網、P2P 以原密碼登入成功）。
這是**已有來回驗證**的路徑。

### 3.3 UART 序列埠（最可靠，需拆機）

`/etc/inittab`：

```
console::respawn:/sbin/getty -L console 115200 vt100
```

而且 `/etc/shadow` 裡 **root 是空密碼**：

```
root::10933:0:99999:7:::
default::10933:0:99999:7:::
```

`/etc/passwd` 只有一個帳號 `vstarcam2017`（uid 0），雜湊 `<DES_HASH>`（值已遮蔽）
（DES crypt）—— 用完整 rockyou（1434 萬）跑 john **未命中**（9.4M pwd/s，
1 秒跑完），所以那是廠商自訂字串，不是常見密碼。但 `root` 的空密碼條目、
以及 busybox 內建 `telnetd`，讓序列埠成為取得 shell 最直接的路。

**這條路也是唯一的救援路徑** —— 見 §4。

### 3.4 SD 卡自動升級（受阻）

`checkTfUpgradeFile` + `upgrade.sh` 的 `/mnt/sda0` 分支是設計好的 SD 升級路。
但相機回報 `sdtotal=0`／`record_sd_status=0`，當時判讀為「讀不到卡」。

> ⚠️ **2026-09-25 更正：那不是「讀不到卡」，是回報層的 bug。**
> `research/firmware/live/okam_root_proof_2026-09-25.txt:41-45` 的 `/proc/mounts`
> 顯示卡片正常掛在 `/dev/mmcblk0p1 → /mnt/sda0`，而專案也已列出卡上
> 10,312／10,396 筆錄影（`docs/PROJECT_STATUS.md`）。`get_status.cgi` 的
> `sdtotal`／`record_sd_status` 欄位不可用來判斷卡在不在。
> 也就是說：**這條路徑不因「讀不到卡」而受阻**，真正的阻礙是別的東西。
`/addfs`（模型檔所在）也可能就在 SD 上 —— 這與未解之謎是同一件事。

---

## 4. 風險：可能變磚，而且救援路徑尚未建立

**這是最需要說清楚的一點。**

* mtd2 是核心、mtd3 是 rootfs。燒進壞的映像檔 = 門鈴不開機。
* 救援需要 UART 或 bootloader 的復原模式。**電池門鈴不好拆**，UART 測試點未必
  引出，而且它靠電池／門鈴按鍵供電，接線時容易斷電。
* SPI NOR 只有 8MB，映像檔必須**精確符合**分割區大小。
* **好消息**：原始韌體 `firmware_48.101.170.15.bin` 已在手（MD5 驗證過），
  所以只要能碰到燒錄路徑，原廠 rootfs 永遠可以還原。

> **鐵則：先確認救援路徑，再寫任何東西進快閃。**

---

## 5. 關鍵未知

1. **T31Z 的 secure boot 是否 fuse？** 若 boot ROM 驗證 U-Boot 與核心簽章，
   改過的核心不會開機。但 **rootfs（mtd3）通常不驗簽** —— 這是為什麼最安全的
   第一步是只改 rootfs，完全不動 bootloader 與核心。
2. **`upgrade_firmware.cgi` 是否需要通過認證／有無額外檢查？**
   （`filename [%s] check fail` 這行字串顯示至少有一個檔名檢查。）
3. **升級流程中斷的後果** —— 半寫入的 mtd3 是什麼狀態。
4. **`validate_checksum` 套用在誰身上** —— 需要反組譯 `CgiUpgradeFirmWare`
   確認。

---

## 5b. 第 0 階段結果（2026-09-13 完成）

### 5b.1 反組譯：升級路徑上沒有認證，也沒有真實性檢查

CGI 分派表（.rodata，每條目 = 名稱 32B + 處理器 4B + 回應 ID 2B + 旗標 2B，
`vaddr = 檔案偏移 + 0x400000`）共 **75 條**。相關的：

| CGI | 處理器 | 回應 ID |
| --- | --- | --- |
| `upgrade_firmware.cgi` | `0x004b6824` | `0x6030` |
| `upgrade_htmls.cgi` | `0x004b67b4` | `0x602f` |
| `auto_download_file.cgi` | `0x004b68e0` | `0x60b3` |
| `set_iperf_test.cgi` | `0x004bd1a0` | `0x7116` |
| `trans_cmd_string.cgi` | `0x004bc654` | `0x60d1` |

`upgrade_firmware.cgi` 的處理程式（`0x4b6824`，定義在 `cgisetparam.c`）**全部的
邏輯**是：

```c
if (*(char *)0x921518) {                  /* 睡眠旗標 */
    log_error("cgisetparam.c", "CgiUpgradeFirmWare", 3522, 0,
              "\n------ERROR! Device already enter sleep mode! Do not upgrade!------\n");
    return 0;
}
sub_4a0ecc();
return sub_4a3960(a0, a1, a2, 0);
```

**唯一的守門是「裝置睡了就不准升級」** —— 電源安全檢查，不是認證、不是簽章。
後面 `sub_4a3960` 走的是通用 CGI 回應包裝（解析 `next_url`、輸出 `var result="ok";`）。

升級指令族的完整字串清單證明整條鏈存在且可設定（**2026-09-25 更正**：這些字串實際
橫跨 `0x7101c4`（`setAutoUpgrade`）–`0x710724`（`vp_upgread_brush_mtd`）；原文寫的
`0x7105b8`–`0x7106dc` 只涵蓋中間幾個）：

```
setAutoUpgrade / setForceUpgrade / setAutoUpgradeHost / setAutoUpgradeFile / setAutoUpgradeVersion
SetManualAutoUpgradeStart        ← 觸發
CheckAutoUpgrade
downloadfile / curlDownloadfile  ← 用 curl 下載
parseServerVersion / parseServisonJson
SetDownLoadFileFlag / SetUpgradeStatus
checkTfUpgradeFile / upgrade_from_sdcard / SD_CheckUpgradeFile
UpgradeFileCheck / UpgradeVersionCheck / GetFileMd5
UpragdeFileDepackAndFlashcp      ← 解包並 flashcp
vp_upgread_brush_mtd / vp_upgrade_flash_erase
```

`UpgradeFileCheck`（`0x42f8f8`）解析的是 HTTP multipart 主體（找
`Content-Transfer-Encoding: binary` 邊界）—— **格式與位移檢查，不是簽章**。
`GetFileMd5`（`0x42c280`）算檔案的 MD5（fopen + 0x400 分塊 fread + MD5 更新），
**比對對象尚未追出**（推測來自升級伺服器回傳的 JSON —— 若成立，則控制主機就
控制了預期值，MD5 不提供真實性；但這點**尚未證實**，見 §5 未知）。

### 5b.2 容器格式：完全破解並可重建

`research/firmware/` 新增三支工具，全部可重現：

| 工具 | 作用 |
| --- | --- |
| `cpio_patch.py` | 解析／修補 rootfs cpio（newc），未觸及的條目原樣複製 |
| `rootfs_pack.py` | 把 cpio 包成 vendor lzop 變體，並自我驗證 |
| `build_phase0_images.py` | 產出兩個第 0 階段映像檔 |

**為什麼是「修補」而不是「重打包」**：`rootfs_extract/` 是經由 9p（`/mnt/c`）
解出來的，權限全毀、mtime 是解壓時間（`restore_rootfs_modes.py` 就是為此而寫）。
用它 `cpio -o` 重建會得到錯誤的模式、時間、inode 與順序。修補原始封存則讓
未觸及的條目**位元組原樣通過**，也讓驗證變得有意義。

#### 真正的 block 格式（與標準 lzop 不同）

```
block = dst_len(u32 BE) + src_len(u32 BE) + adler32(解壓後)(u32 BE) + 壓縮資料(src_len)
終止符 = dst_len == 0
```

**`lzo_decomp.py` 並不讀那個長度欄位** —— 它把前 8 bytes 當成兩個可選 checksum
跳過，再用二分搜尋猜出壓縮長度。它能動，但是「搜尋」而非「解析」。
本階段在原始映像檔的 **37 個 block 上逐個驗證**：每個 `src_len` 欄位都與實際
消耗長度完全相等、每個 adler32 都相符 —— 格式至此確定。

#### 壓縮變體與大小

原廠用 **lzo1x_999**（work memory = 14 × 16384 × sizeof(short)）。第 1 個 block
的實測：`lzo1x_1` 174,935 / `lzo1x_1_15` 177,008 / **`lzo1x_999` 135,804**，
對照原廠 **135,734**（差 70 bytes，版本噪音）。**沒有任何東西驗證壓縮後的位元組**
—— 只要求解壓後正確且 adler32 相符。

#### flash 上的 magic

完整的 9 bytes magic `89 4c 5a 4f 00 0d 0a 1a 0a` 在核心分割區（`0x9c088`）與
u-boot 區多處都是完好的；**只有 rootfs 的前 4 bytes 被容器的長度欄位覆寫**
（`0x30e058` = `57 33 3e 00` = 0x3e3357 = 串流長度）。那是容器的人工產物，
不是 flash 佈局 —— 所以給 mtd3 的映像檔要寫**完整 magic**。

### 5b.3 兩道閘門都通過

```
閘門 1  cpio 解析器：無改動重建 9,594,880 bytes == 原始檔，位元組相同  PASS
閘門 2  重打包：壓縮後再解開 == 原 cpio，位元組相同，37 blocks         PASS
```

（閘門 1 第一次跑是 **FAIL**，少 288 bytes —— 原始 cpio 補齊到 512-byte 區塊邊界
（18,740 × 512），我停在 TRAILER 之後。補上區塊補齊才過。）

### 5b.4 產出：兩個映像檔，差異恰好一行

| 變體 | 大小 | vs 原廠 | 放入 4M mtd3 |
| --- | --- | --- | --- |
| `rootfs.marker.img` | 4,078,048 | +1,673 | ✓（餘 116,256） |
| `rootfs.telnetd.img` | 4,078,062 | +1,687 | ✓（餘 116,256） |

**逐條目比對本映像檔與原廠 cpio**（346 條 vs 346 條）：

```
marker : 差異 2 處，全部在 etc/init.d/rcS（filesize 欄位 + 內容）
         新增一行： echo "[okam-phase0] modified rootfs booted: $(date)" > /dev/logdev
telnetd: 差異 2 處，全部在 etc/init.d/rcS
         改一行：   #telnetd   ->   telnetd -l /bin/sh
```

**9.6 MB 的 cpio 裡其餘每個位元組都與原廠相同。** 這是「最小改動」可被檢驗的定義。

`telnetd` 那一行是**原廠自己寫的**（rcS 裡原本就有 `#telnetd`，被一個 `#` 關掉）。
另外 `usr/bin/.upgrade.sh.swp`（12,288 bytes 的 **vim 交換檔**）被原廠留在韌體裡。

### 5b.6 第 2 階段結果：下載路徑已證實，全程未燒錄（2026-09-13 完成）

**方法**：在 Pi（<PI_IP>，與相機同網段）開一台 HTTP 伺服器，**對所有請求
回 404**，然後送出模式 A 的指令：

```
auto_download_file.cgi?server=<PI_IP>&file=/okam-phase2-probe-does-not-exist.bin&type=2&port=8080&
```

**安全設計**：相機必須先**下載**才能燒錄。伺服器不提供任何檔案（一律 404），
所以即使相機真的照做，也**沒有東西可以燒**。這是刻意的 —— 這一階段要證明的是
「相機會不會去連我們指定的主機」，不是「能不能燒成功」。

**結果**：送出指令後 **4 秒**，伺服器收到（`research/firmware/phase2/observed_request.log`）：

```
2026-09-13T22:54:09  <CAMERA_IP>  GET /okam-phase2-probe-does-not-exist.bin  UA='(none)'
        Host: <PI_IP>
        Connection: close
```

**證實**：P2P CGI → 相機主動 HTTP GET 到我們指定的主機與路徑。整條鏈成立。

請求的形狀本身也是資訊：

* **沒有 User-Agent** —— 不是標準 curl（curl 一定會送 UA，除非被明確關掉）。
  文件裡有 `curlDownloadfile` 這個函式名，但實際請求極簡：只有 `Host` 與
  `Connection: close`。
* `Host:` **不含埠號**，雖然它連的是 8080（`port=` 參數是分開處理的）。
* 用 `Connection: close`，不是 keep-alive。

**沒有重試**：觀察期間（送出後約 1 分鐘、加上還原後）總共**只有 1 個請求**。
相機不會週期性地打這台伺服器。

**相機端回應的行為**：探測那次 CGI **沒有即時回覆**（P2P 通道 `CS2Timeout`），
因為相機直接去做下載了；還原那次（指向 `127.0.0.1:1`，連線立刻失敗）則**立即
回覆** `result= 0; var result="ok";`。所以這條 CGI 的回應時機取決於下載嘗試的
結果 —— 這本身是一個可觀察的訊號。

**收尾**：

* 探測伺服器已停止，8080 已關閉（已確認無行程、無監聽）。
* 升級來源已還原成**指向相機自己**：`auto_download_file.cgi?server=127.0.0.1&file=/none&type=0&port=1&`
  回 `result="ok"`。因為沒有 getter 可以讀回原值（19 個 `get_*` CGI 裡沒有升級
  設定的讀取介面），選擇一個**不可能誤燒**的中性值比猜原值安全。
* 相機健康確認：P2P 可登入（`direct-punch`）、電量 100%、SD 狀態正常。
  ping RTT 量到 3.6–690 ms 的抖動，那是電池門鈴的 WiFi 省電行為，不是損傷。

### 5b.7 格式問題已解：OTA 檔是**容器**，不是裸的分割區映像（2026-09-13 完成）

使用者的問題是「`type=N` 要什麼格式」。答案是**容器**。

#### 證據鏈

1. `auto_download_file.cgi` 的處理程式（`CgiAutoDownFileUpgrade`，`0x4b68e0`）
   依序解析 `server`、`file`、`type`、`port`，然後呼叫 `sub_42eaf0`。
2. `sub_42eaf0` 下載（**最多重試 3 次**）→ `UpgradeFileCheck(1)` → 燒錄 →
   **`unlink("/mnt/sda0/vp_ota_update.bin")`**。
3. **暫存路徑是 `/mnt/sda0/vp_ota_update.bin`**，而 `/mnt/sda0` 在 rootfs 裡
   是一個真實目錄（`40755`），且 `fsck_mount_mmc.sh` 裡的掛載指令**全部被註解
   掉了**（`research/firmware/rootfs_extract/usr/bin/fsck_mount_mmc.sh:5`）。

   > ⚠️ **2026-09-25 稽核更正：由上面兩點推出「所以 /mnt/sda0 從來不被覆蓋、
   > 是 RAM 上的可寫目錄、這條路徑不需要 SD 卡」是錯的。**
   > `research/firmware/live/okam_root_proof_2026-09-25.txt:41-45` 的
   > `/proc/mounts` 顯示 `/dev/mmcblk0p1 /mnt/sda0 vfat rw 0 0`——**插著卡就會
   > 被覆蓋**，而做覆蓋的是 `encoder` 自己：`sprintf(cmd,"mount -t vfat %s
   > /mnt/sda0")` 於 `0x4458ac–0x4458b8`，後接 `system()`（`jal 0x8821c0` →
   > GOT `0x898050`）於 `0x4458cc`。`fsck_mount_mmc.sh` 的指令被註解，只表示
   > **那支腳本**不掛載，不等於沒有別的程式掛載。
   >
   > **因此 OTA 暫存檔落在 SD 卡上，不是 RAM。** 這對第 3 階段（真的走 OTA
   > 投送）是安全相關的前提：**沒有卡時這條路徑的行為不同**，開跑前先確認卡在不在。
4. 燒錄本體是 `UpragdeFileDepackAndFlashcp`（**`0x430018`，原始碼檔名
   `brushFlash.c`**）。它複製 **16 bytes**、把讀取位移加 16，並印出：

   ```
   type [%d], offset [%d], size [%d], crc [%d]
   ```

   所以檔案裡是 **16 bytes 的分割區標頭**，不是裸映像。

#### 容器格式（兩個分割區都驗證過）

```
16-byte 標頭：
  type    u32   2 = kernel, 3 = rootfs
  offset  u32   flash 位址（kernel 0xe0000、rootfs 0x360000）
  size    u32   align_up(資料長度, 4096)
  crc     u32   zlib.crc32 覆蓋「正好 size bytes」= 資料 + 零填充
緊接著就是 size bytes 的資料（尾端補零）
```

**在原廠映像檔上驗證通過**：

| 分割區 | 標頭位置 | type | offset | size | crc | 重算 |
| --- | --- | --- | --- | --- | --- | --- |
| kernel | `0x9c038` | 2 | `0xe0000` | 2,564,096 | `0x5f977d72` | ★ 相符 |
| rootfs | `0x30e048` | 3 | `0x360000` | 4,079,616 | `0x184afbc9` | ★ 相符 |

* `offset` 與 u-boot 的 `mtdparts` 完全對應（`kernel=2560K@0xe0000`、
  `rootfs=4M@0x360000`），所以它是**目的地**，不是檔案內位置。
* `size` 是 **4096 對齊**：rootfs 資料 4,076,379 → 4,079,616（996 × 4096）；
  kernel 2,564,096（626 × 4096）。
* **CRC 覆蓋的是「已補齊」的資料**，不是原始長度 —— 這是我先前一直算不出來的
  原因：我拿未補齊的長度去算。
* rootfs 的資料開頭是 **u32 串流長度**（4,076,375）**加 lzop magic 的後 5 bytes**
  —— 容器把 magic 的前 4 bytes（`89 4c 5a 4f`）換成長度。這就是為什麼
  `lzo_decomp.py` 一直是用「指向 `0d 0a 1a 0a`」的起始位移被呼叫的。
* 佈局是**循序**的：kernel 資料結束的位置（`0x9c048 + 0x272000 = 0x30e048`）
  正好是 rootfs 標頭的起點。
* encoder 裡那 5 處 `11 22 33 44` 是**巧合**（`0x73e009` 是
  `11 22 33 44 55 66 77` 的測試樣式），不是容器 magic 的檢查。

#### 對第 3 階段的影響

| 路徑 | 要的格式 | 產出 |
| --- | --- | --- |
| 網路（`auto_download_file.cgi`） | **容器** | `ota_telnetd.bin`（4,079,632 bytes）✓ |
| SD 卡（`upgrade.sh`） | **裸分割區映像** | `rootfs.telnetd.img`（4,078,062 bytes）✓ |

新增工具 `research/firmware/ota_container.py`：把裸串流包成容器，並自我驗證。
產出的標頭 `type=3 offset=0x360000 size=4,079,616` 與原廠**完全相同**，
CRC 重算相符（值不同是預期的，因為壓縮位元組不同）。

#### 5b.7.1 容器佈局完全確定（含 40 bytes 與讀取位移）

後續反組譯把剩下的問題全部解掉，而且發現 `ota_container.py` 第一版**是錯的**。

**容器是循序的，上層標頭的第一個分割區標頭就在 `+0x28`：**

```
+0x00000  0x28       上層標頭：magic 11 22 33 44、標頭版本 4、版本字串在 +8
+0x00028  0x10       分割區標頭 #1  type=1  offset=0x0040000 size=  638,976
+0x00038  638,976    資料（boot/tag 區）
+0x09c038 0x10       分割區標頭 #2  type=2  offset=0x00e0000 size=2,564,096
+0x09c048 2,564,096  資料（kernel）
+0x030e048 0x10      分割區標頭 #3  type=3  offset=0x0360000 size=4,079,616
+0x030e058 4,079,616 資料（rootfs）
+0x06f2058 0x10      分割區標頭 #4  type=99 offset=0x1000000 size=  378,080
+0x06f2068 378,080   資料（Hi3861L WiFi MCU 韌體容器；LZMA1 payload → nested container，不是 system/param）
+0x074e548 = 檔案結尾（7,660,872 bytes）—— 零剩餘
```

**四個分割區的 CRC 全部重算相符**，而且循序掃描恰好走到檔案結尾、一個 byte
都不剩。這把先前的「未知」全部解掉：上層 `+0x34` 不是什麼未知 checksum，**它
就是分割區 #1 的 crc 欄位**（`0x96e65933`）；`+0x30` 的 `0x9c000` 也不是
「第一個分割區的位置」，而是分割區 #1 的 **size**。

**那 40 bytes（`0x28`）的用途**：`UpragdeFileDepackAndFlashcp` 從
`g_pWebBuf + g_pWebUpgradeStartOffset` 複製 `0x28` bytes 到堆疊，然後把
`+0x08` 當成**版本字串**傳進 `log("ver [%s]", ...)` —— 與原廠 `.bin` 的
版本字串位置完全一致。

**分割區標頭的讀取位移**：第一個在 `start + 0x28`，之後循序（每次加 16 + size）。
`start` 就是 `g_pWebUpgradeStartOffset`（`0x8dfdc8`），而它**只有兩個寫入點、
都在 `UpgradeFileCheck` 內**。

**`UpgradeFileCheck` 到底檢查什麼**：它是**為 HTTP multipart 上傳設計的**，
不是為下載路徑：

1. `strstr(g_pWebBuf, "Content-Transfer-Encoding: binary")`
2. 找到時：`g_pWebUpgradeStartOffset = (marker - base) + 0x25` —— 二進位資料的起點
3. 另外讀取資料前 `0x20` bytes 的標頭區，在其中找 `\r\n` 解析出**版本字串**
   （對應 `ver [%s], up_mainver [%d-%d]`、`UpgradeVer [%d] subver [%d]`）

**下載路徑的檔案裡沒有那個 multipart 標記**，所以 `UpgradeFileCheck` 不會改動
`start`，它保持 0 —— 這是正確的，因為下載的檔案就是從 offset 0 開始的容器。
`sub_42cc10("/mnt/sda0/vp_ota_update.bin", 0, 0)` 把檔案讀進 `g_pWebBuf`
（`g_pWebBuf` 的寫入點之一就在 `sub_42eaf0` 內），之後走的是同一套燒錄機制。

**結論**：`auto_download_file.cgi` 的 OTA 檔 =
`[0x28 上層標頭][16 bytes 分割區標頭][size bytes 資料]`，CRC 為
`zlib.crc32` 覆蓋**已補齊**的 `size` bytes。

`ota_container.py` 第一版把分割區標頭放在 offset 0（循序但沒有上層標頭），
**那是錯的**；已改成正確佈局並重新驗證。

#### 5b.7.2 UpgradeVersionCheck：只是產品線標記，不是版本比較

`UpgradeVersionCheck` 在 **`0x42f810`**，全文 58 條指令，可以完整讀出：

```c
int UpgradeVersionCheck(char *ver) {
    int expect[4] = {-1, 0x30, 0x65, 0xaa};        /* -1, 48, 101, 170 */
    int v[4];
    sscanf(ver, "%d.%d.%d.%d", &v[0], &v[1], &v[2], &v[3]);
    log("brushFlash.c", "UpgradeVersionCheck", 0x658, 0,
        "upgradeVer [%s], up_mainver [%d-%d]", ver, v[2], expect[3]);
    if (v[2] != expect[3])                          /* 第三個分量必須 == 0xaa */
        return -1;
    return 0;
}
```

實測它的行為（把邏輯照抄成 Python 驗證）：

| 版本字串 | 結果 |
| --- | --- |
| `48.101.170.15`（這台相機） | 通過 |
| `48.101.171.0` | **拒絕**（第三分量 171 ≠ 170） |
| `48.100.170.15` | 通過 |
| `1.2.170.3` | **通過** —— 只有第三個分量有意義 |
| `0.0.0.0` | 拒絕 |

**所以它不是版本新舊比較，是產品線標記檢查**（第三分量 == 170 = 0xaa）。
推論：**降級不會被這個檢查擋下**，任何 `x.y.170.z` 都通過。`expect` 陣列的
其他元素（-1、48、101）在程式碼裡**沒有被比對** —— 只有 `expect[3]` 用到。

#### 它在下載路徑上

`UpgradeVersionCheck` 的兩個呼叫點之一是 **`0x42fccc`，位於
`UpgradeFileCheck`（`0x42f8f8`）之內**。而 `sub_42eaf0` 要求
`UpgradeFileCheck(1) == 1` 才繼續燒錄。所以：

```
auto_download_file.cgi → sub_42eaf0 → UpgradeFileCheck(1)
                                        └→ UpgradeVersionCheck(verstr)
                                     → UpragdeFileDepackAndFlashcp
```

**下載路徑確實會經過版本檢查。** 我的容器版本字串是 `48.101.170.15`
（直接沿用原廠），通過 ✓。

（另一個呼叫點 `0x42c788` 在 `0x42c42c` 函式內，屬於 SD 卡那條路徑。）

#### 5b.7.4 CRC 比對在寫入之前（安全性確認）

這決定了「故意算錯 CRC」能不能當探測手法。答案是**可以** —— 比對在寫入之前，
而且不符時走的是無條件分支直接返回。

`UpragdeFileDepackAndFlashcp`（`0x430018`）每一輪迴圈（每個分割區標頭）：

```
0x4302a0  jal 0x42b9ec                    ← 計算資料的 CRC
0x4302a8  fp[0x38] = v0                   ← 存起來
0x4302e4  log("crc[%d] head.crc[%d]", 計算值, head.crc)
0x4302ec  v1 = fp[0x7c]                   ← head.crc
0x4302f0  v0 = fp[0x38]                   ← 計算值
0x4302f4  beq  $v1, $v0, 0x430348         ★ 相符 → 進入分派
0x4302fc  log(..., 等級 3 = 錯誤)
0x43033c  v0 = -1
0x430340  b    0x430800                   ★ 不符 → 直接跳走
0x430348  v1 = fp[0x70]（head.type）      ← 相符才到這裡
0x430350  bne  $v1, 1, 0x43043c           → type 1 → /dev/mtd1
0x4304e0  bne  $v1, 2, 0x4304d8           → type 2 → /dev/mtd2
0x430534  bne  $v1, 3, 0x43052c           → type 3 → /dev/mtd3
0x4305d0  bne  $v1, 4, 0x430764           → type 4 → /dev/mtd4
                                            → type 0 → /dev/mtd0
```

`0x430800` 是**函式的返回路徑**（`move $sp,$fp` / `lw $ra` / `jr $ra`），所以
不符時不做任何事就返回 -1。

**五個寫入點（`jal 0x42bbd0`）全部在閘門之後**：

| 位址 | 裝置 |
| --- | --- |
| `0x4303c4` | `/dev/mtd1` |
| `0x4304b8` | `/dev/mtd2` |
| `0x43050c` | `/dev/mtd3` |
| `0x4305a8` | `/dev/mtd4` |
| `0x4307cc` | `/dev/mtd0` |

而不符路徑是**單一無條件分支** `b 0x430800`，直接跳過這五個寫入點，中間不執行
任何指令。**所以故意算錯 CRC 不可能觸發任何寫入。**

順帶一個安全相關的發現：**有分支會寫 `/dev/mtd0`（bootloader）**。任何探測都
應該用 `type=3`（→ `/dev/mtd3`，rootfs），絕不能用 0 或未預期的值。

#### 5b.7.3 最後一個未知也解掉了：版本字串確實來自 +0x08

原本以為需要對裝置做差分探測才能回答「版本字串從哪裡被讀出來」。**不需要 ——
控制流本身就給了答案。**

關鍵是 `UpgradeFileCheck` 把**自己的第一個參數**存在 `fp+0x10b8`：

```
0x42f8f8  addiu $sp, $sp, -0x10b8
0x42f908  sw    $a0, 0x10b8($fp)          ← 參數存這裡
...
0x42fcb4  lw    $v0, 0x10b8($fp)          ← 讀回參數
0x42fcb8  beqz  $v0, 0x42ffc0             ← 參數 == 0 就「跳過」版本檢查
0x42fccc  jal   0x42f810                  ← UpgradeVersionCheck(fp+0x58)
```

而 `sub_42eaf0` 的呼叫是：

```
0x42ebf8  addiu $a0, $zero, 1
0x42ebfc  jal   0x42f8f8                  ← UpgradeFileCheck(1)
```

**參數 = 1 ≠ 0 → 下載路徑確實會執行版本檢查。** 先前擔心的「說不定只在上傳
路徑才檢查」不成立。

版本字串的來源：

```
0x42fc44  v1 = *(0x8dfdbc)                ← g_pWebBuf
0x42fc4c  v0 = fp[0x30]                   ← start
0x42fc50  v0 = v1 + v0
0x42fc60  a2 = 0x28
0x42fc64  memcpy(fp+0x50, g_pWebBuf + start, 0x28)   ← 讀 40 bytes
0x42fc70  start += 0x28
0x42fc8c  v1 = fp + 0x50
0x42fc90  v1 = v1 + 8                     ← 版本字串 = 40-byte 區塊的 +0x08
0x42fc94  → log("ver [%s]", …)
0x42fcc4  → UpgradeVersionCheck(同一個位址)
```

而 `start` 對下載路徑是 **0**：`UpgradeFileCheck` 只在找到 multipart 標記
（`Content-Transfer-Encoding: binary`）時才更新 `g_pWebUpgradeStartOffset`，
下載的容器裡沒有那個標記。分割區標頭則由
`UpragdeFileDepackAndFlashcp` 從 `start + 0x28` 讀 —— **正是容器佈局
（§5b.7.1）的位置**。

**結論：`ota_container.py` 產出的佈局是對的** —— 40-byte 上層標頭（版本字串
在 +0x08）、16-byte 分割區標頭在 +0x28、資料接在後面，`start` 為 0。

#### 那還需要差分探測嗎

**對「格式是否正確」這個問題，不需要了** —— 靜態分析已經回答。

探測仍有價值的，是靜態分析**原理上無法**回答的那些：

* 升級**中斷**的後果（半寫入的 mtd3 是什麼狀態）—— 需要真的寫入才知道，
  而且必須先有 UART 救援能力
* ~~`UpragdeFileDepackAndFlashcp` 的 CRC 比對在寫入之前還是之後~~ ——
  **已確認在寫入之前，見 §5b.7.4。故意算錯 CRC 是安全的探測手法。**
* T31Z 是否 fuse secure boot

設計上的一個約束：**裝置沒有暴露任何升級狀態的 CGI**。實測 `get_status.cgi`、
`get_params.cgi`、`get_param_config.cgi`（回空的 `param_config=""`）、
`get_misc.cgi`、`get_factory_extra.cgi` 都沒有升級相關欄位，所以「讀回狀態」
這條路不存在。外部可觀測的只有：HTTP 請求本身、CGI 回應時機、以及**裝置是否
重啟** —— 而重啟正是「燒錄成功」的訊號，也就是說**重啟必須被當成安全設計失敗，
而不是量測結果**。這讓差分探測的可用訊號比預期窄得多。

**這一階段沒有證明什麼**：沒有證明一個**有效**的映像檔會被接受並燒錄。那需要
> **2026-09-25 更正：這個「關鍵未知」已經被同一份文件的 §5b.7 解答了**
> （`type=N` 要的是**完整容器**，而且 `+0x54` 的 CRC32 也已算出＝`0x184afbc9`）。
> 原文保留如下，但**不要**再把它當成待釐清項。
>
> 第 3 階段。而且還有一個關鍵未知：`type=N` 要的檔案格式是什麼 —— 是像
> `upgrade.sh` 的 `upgrade_file_index_N` 那樣的**單一分割區映像檔**（那麼
> `rootfs.telnetd.img` 可能可以直接用），還是完整的 `.bin` 容器（那需要先解出
> `+0x54` 的 CRC32）。兩種都要在第 3 階段前釐清。（**已解答：見 §5b.7——容器。**）

**工具**（`research/firmware/phase2/`）：`probe_server.py`（記錄並 404）、
`send_probe.py`（送探測指令）、`restore.py`（還原並確認相機健康）、
`observed_request.log`（原始證據）。

### 5b.5 當時的未解項（**多數已由 §5b.7/§5b.7.1 解答——2026-09-25 更正**）

> ⚠️ 本節原本標題是「仍未解」，但下列兩項在**同一份文件的後續小節**已經解掉，
> 留著會讓人以為還是未知。實際狀態：
> * 容器 `+0x54` 的 CRC32（`0x184afbc9`）：**已解**。對齊後補齊的 partition data 做
>   `zlib.crc32` 即得 `0x184afbc9`（其餘三筆 `0x96e65933`／`0x5f977d72`／
>   `0x1527db44` 同樣相符）；見 §5b.7。
> * 容器 `+0x50` 的 `0x3e4000`（4,079,616）：**已解**，那是 rootfs 分割區的
>   **大小**欄位（同節）。
>
> 以下兩項維持未解：
* `GetFileMd5` 的比對對象。
* 升級中斷的後果。

---

## 6. 建議的研究順序（每一步都有閘門）

### 第 0 階段：靜態（零風險，可在任何機器上做）

- 反組譯 `CgiUpgradeFirmWare` 與 `CheckAutoUpgrade`，確認驗證邏輯與參數
- 確認 rootfs 是否驗簽、`validate_checksum` 的對象
- 用 `rootfs_extract/` 重打包一個**只加一個檔案**的 rootfs（例如把
  `telnetd` 加進 rcS），並用 `lzo_decomp.py` 反向驗證能解回同樣內容
- 產出：一個可重現的打包腳本 + 一個「最小改動」映像檔

**閘門**：重打包→解包能還原出位元組相同的內容。做不到就不往下走。

### 第 1 階段：建立救援能力（拆機）

- 找到 UART 測試點，確認 115200 有 console、能打斷 U-Boot
- 確認能從 UART 進入復原（tftp / 序列埠傳輸 / 短路進入燒錄模式）

**閘門**：能從 UART 讀到開機日誌並進入 U-Boot 提示字元。
**沒有通過這道閘門之前，不要燒任何東西。**

### 第 2 階段：不燒錄地驗證升級路徑

- 在區網跑一台 HTTP server，用 `setAutoUpgradeHost` 指向它
- 設一個**無害**的檔名，觸發升級，**只觀察自己的 server log**
- 目的：證明「裝置會去指定主機抓檔」這件事成立，而不讓它真的燒

**閘門**：server log 出現來自相機的請求。

### 第 3 階段：燒錄（只有前三階段都通過才做）

- 只燒 mtd3（rootfs），不動 mtd1/mtd2/mtd4
- 第一次的改動要最小且可觀測（例如開機時啟動 `telnetd`）
- 事前把原廠 rootfs 準備好，隨時可回燒

---

## 7. 拿到程式碼執行之後可以做什麼

這才是這件事的價值 —— 目前卡住的每一件事都會鬆開：

* **讀回 SD 錄影**：`download.cgi` 的位元組傳輸之所以是 blind ack，是因為串流
  回呼查詢的 session 表在 P2P/HTTP 路徑下未綁定。有 shell 就能直接從
  `/dev/mmcblk0` 讀，或自己開一個服務把檔案送出來。
* **啟用 RTSP**：`encoder` 用的是君正 T31 SDK，SDK 本身有 RTSP 範例。
* **查清 SD 卡自動升級為何受阻**：`sdtotal=0` 已確認是**回報層 bug**（卡實際掛在
  `/mnt/sda0`），所以要用 shell 直接看 `/proc/mounts`、`dmesg` 與 `upgrade.sh` 的
  實際分支，而不是再從 `get_status.cgi` 猜。
* **取得 `/addfs` 的位元組**（personDet 模型檔），那是目前唯一取不到的檔案。
* **主碼流取像自動化**：不必再靠雲端事件觸發，可以在裝置端直接錄。

---

## 8. 附帶發現（與本題無關但值得記錄）

* `usr/bin/encoder` 內含字串 `VSTC<VENDOR_DEFAULT_PW>ECNYM` —— 看起來是從 `<VENDOR_DEFAULT_PW>`
  （原廠 AP 模式密碼）衍生的金鑰，可能與 P2P 密碼推導有關。
* busybox 內建 **`telnetd`**、`wget`、`devmem`（可直接讀寫實體記憶體）、
  `flashcp`、`flash_eraseall`。
* `encoder` 會執行 `fw_printenv > /tmp/fw_printenv.txt` —— U-Boot 環境變數
  有被讀取，若可寫則又是一條持久化路徑。
* 除錯介面 `set_iperf_test.cgi`、`set_test_hardware.cgi`、`set_debug_*.cgi`
  等未逐一檢查，這類介面常直接把參數拼進命令列。
