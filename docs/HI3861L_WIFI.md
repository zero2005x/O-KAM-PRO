# Hi3861L WiFi 子系統（`type=99` 分割區）

> 對象：BMW1 門鈴，fw `48.101.170.15`
> 韌體：`research/firmware/firmware_48.101.170.15.bin`（MD5 `35dc33ee673be8afc04006158213b14c`）
> 分析：2026-10-24，**G1 純靜態**；沒有連線實機、沒有寫入任何分割區、沒有送任何 3861L 命令。
> 工具：`research/firmware/hi3861l_image.py`（唯讀解析器）、`radare2 6.0.5`、`readelf`。

---

## 1. 結論摘要

`type=99` 不是「加密的 system/param 映像」。它是 **HiSilicon Hi3861L 低功耗 WiFi MCU 的韌體容器**，由 T31Z 透過 SDIO 更新。證據鏈如下：

1. 分割區資料的 `0x280` bytes 標頭在 `+0x10` 直接寫著 **`Hi3861L`**。
2. `encoder` 內有完整的 3861L 更新路徑：`hi_3861L_update_process`、`hi_3861L_update_process_ota`、`hi_3861L_update_pthread`、`get_wifi_update_file_version`、`get_file_len`。
3. `encoder` 內有 61 條 host command 名稱表，包含 `cmd_exchange_to_uboot_sdio`、`cmd_3861l_check_sdio_trans`、`cmd_hi3861l_poweroff`。
4. `UpragdeFileDepackAndFlashcp` 的 type switch **明確有 `type==99` 分支**（`0x4305c8`，常數 `0x63`），呼叫 `0x4cd3a4`。
5. 升級資訊結構有 `tag_crc / uImage_crc / rootfs_crc / system_crc / hi3861l_crc` 五個欄位；`hi3861l_crc` 對應的就是這個分割區。

因此，`offset=0x1000000`（16 MB）超過 8 MB SPI NOR 並不矛盾：**它不是 mtd 位址，而是虛擬分割區，資料經 SDIO 送進 WiFi MCU。**

目前仍未閉環的是「32-byte hash 欄位的意義」與「3861L 端是否驗簽」：

- `0x280` 外標頭包含 **SHA-256(header 0x000..0x17f)**，不是公開金鑰簽章。
- 內標頭（`0x280..0x3bf`，320 bytes）的 `0x40..0x5f` 是 32 bytes hash、`0x60..0x13f` 是零填充；它**不是** RSA-2048 簽章（不是 256 bytes 隨機）。
- `0x3c0..0x5c4d0` 是 **377,105 bytes 的 LZMA1-alone 壓縮流**，解開為 **613,968 bytes** 的第二層 Hi3861L 容器；真正韌體在該容器的 body `0x140` 之後，是 **RISC-V 32-bit 代碼/資料**。
- host 端更新路徑**沒有** MD5/RSA/ECDSA 的直接呼叫；只有容器 CRC32、檔名版本比較、每包 1-byte XOR 檢查碼。

> 因此，「body 是加密的」這個舊推測不成立：它是 **LZMA 壓縮**，不是密文。剩下的真實未知是 32-byte hash 欄位（可能是 HMAC/簽章）與 3861L bootloader 的驗證策略。

---

## 2. 舊結論為什麼錯：`0x6ce3b4` 不是尾段起點

舊文件把 `0x6ce3b4–0x74e548` 當成「524 KB 高熵尾段」，並推測是加密的 system/param。實際的容器佈局是：

```
rootfs 資料起點        0x30e058
rootfs 壓縮長度        0x3e3357
rootfs 資料結束        0x6f13af
零填充                 0x6f13af .. 0x6f2058（0xca9 = 3,241 bytes）
分割區 #4 標頭         0x6f2058（16 bytes，type=99）
分割區 #4 資料         0x6f2068 .. 0x74e548（378,080 bytes）
檔案結束               0x74e548
```

- `0x6ce3b4` 還在 rootfs 壓縮串流內（距离 rootfs 結束只有 12,283 bytes），所以它當然是高熵；那段**不是**獨立的加密分割區。
- 真正的分割區 #4 從 `0x6f2058` 開始，資料是 **`0x280` header + `0x5c260` body = 378,080 bytes**，而且 header 是結構化的。
- 舊的 XOR 暴力當然解不開：它把 rootfs 尾段、零填充、結構化 header 與高熵 body 混在一起；這不是「AES 太強」，是**起點與前提都錯了**。

> 文件更正：`docs/FIRMWARE_ANALYSIS.md` §1.1 與 §5.1 已同步改寫；`docs/FIRMWARE_CODE_EXEC_RESEARCH.md` §5b.7.1 的 type=99 註記也改為指向本文件。

---

## 3. 容器格式

### 3.1 分割區標頭（OTA 容器內，`0x6f2058`）

| 偏移 | 型別 | 值 | 說明 |
|---|---|---|---|
| `+0x00` | u32 | `99` | type；不是 mtd 分割區編號 |
| `+0x04` | u32 | `0x1000000` | 虛擬 offset；超過 8 MB flash，不是 mtd 位址 |
| `+0x08` | u32 | `378080` | 資料長度 |
| `+0x0c` | u32 | `0x1527db44` | `zlib.crc32` 覆蓋 378,080 bytes 資料 |

`0x4302a0` 先算 CRC、`0x4302f4` 比對；不符就 `b 0x430800` 直接返回，**不會碰到任何寫入點**。這與其他 type 相同。

### 3.2 外標頭（partition `0x000..0x27f`，640 bytes）

| 偏移 | 型別 | 值 / 內容 | 信心 |
|---|---|---|---|
| `+0x000` | u32 | `0x3c78961e` magic | 高（body 重複同一個 magic） |
| `+0x004` | u32 | `0` | 高 |
| `+0x008` | u32 | `0x280` header 長度 | 高（`0x280 + 0x5c260 = 378080`） |
| `+0x00c` | u32 | `0x5c260` body 長度 | 高 |
| `+0x010` | char[16] | `"Hi3861L"` | 高 |
| `+0x030` | u32 | `0x444200f0` 第二層 magic | 高 |
| `+0x034` | u32 | `0x5c4e0` = 378,080，整個 segment 長度 | 高 |
| `+0x038` | u32 | `0x120`（288） | 未定 |
| `+0x03c` | u32 | `0x3f0000`（4,128,768） | 未定；不是本層的解壓大小 |
| `+0x040..0x17f` | — | 全零 | 高 |
| `+0x180..0x19f` | u8[32] | `SHA-256(0x000..0x17f)` | **已驗證** |
| `+0x1a0..0x27f` | — | 全零 | 高 |

SHA-256 驗證：

```
field = bd7b72d10789daa310cbea256ca5fdd1feb0bd6abd48d4a67d3c7a5d67be6dcf
sha256(header[0x000:0x180]) = 同值  ✅
```

**這不是 RSA-2048 簽章。** 它是 32 bytes 的 SHA-256，後面接 224 bytes 零填充；只保護 header 的前 0x180 bytes，**不保護 body**。

### 3.2.1 內標頭（partition `0x280..0x3bf`，320 bytes = body `0x000..0x13f`）

| 偏移（partition） | 偏移（body） | 型別 | 值 | 說明 |
|---|---|---|---|---|
| `0x280` | `0x000` | u32 | `0x3c78961e` | magic |
| `0x288` | `0x008` | u32 | `0x3f0000` | 候選 image size |
| `0x28c` | `0x00c` | u32 | `1` | 版本 / image type |
| `0x2ac` | `0x02c` | u32 | `0x3c0` | **partition 相對的 payload offset** |
| `0x2b0` | `0x030` | u32 | `0x94a88` | 未定（候選 section offset） |
| `0x2b8` | `0x038` | u32 | `0x94e48` | 未定（候選 section offset） |
| `0x2bc` | `0x03c` | u32 | `0x1000` | 未定（候選 alignment） |
| `0x2c0..0x2df` | `0x040..0x05f` | u8[32] | `b8f7362f…e52c68` | 32-byte hash／簽章候選 |
| `0x2e0..0x3bf` | `0x060..0x13f` | — | 全零（224 bytes） | 填充 |

- 這裡是 **32 bytes hash + 224 bytes 零**，不是 256 bytes 隨機簽章；所以「RSA-2048 簽章」的假設不成立。
- 這個 32-byte 欄位**不匹配** `SHA-256(inner[0x00:0x40])`、`SHA-256(inner[0x00:0x140])`、`SHA-256(body[0x140:])`、`SHA-256(body)`；可能是 HMAC、對稱金鑰派生值，或對其他序列的雜湊。**語義未定。**
- `0x2c = 0x3c0` 是關鍵：它是**相對 partition 起點**的 payload offset，不是相對 body 起點。這讓 `0x3c0 + 0x5c111 + 0x0f = 0x5c4e0` 完全閉合（見 §3.3）。

### 3.3 Payload、LZMA 與第二層容器

| partition 偏移 | 長度 | 內容 |
|---|---:|---|
| `0x000..0x27f` | 640 | 外標頭 |
| `0x280..0x3bf` | 320 | 內標頭（含 32-byte hash + 224 零） |
| `0x3c0..0x5c4d0` | `0x5c111` = 377,105 | **LZMA1-alone 壓縮流** |
| `0x5c4d1..0x5c4df` | 15 | 零填充；把分割區補到 32-byte 對齊 |
| 合計 `0x5c4e0` | 378,080 | `378080 = 11,815 × 32` |

LZMA 標頭（payload 前 13 bytes）：

```
6e 00 00 01 00 50 5e 09 00 00 00 00 00 00
│  └────┬────┘ └──────────┬──────────┘
props 0x6e  dict 0x10000   uncompressed size 613,968
```

- `lzma.decompress(payload, format=FORMAT_ALONE)` 成功，輸出 **613,968 bytes**。
- 解壓後的資料是**第二層 Hi3861L 容器**：

| nested 偏移 | 內容 |
|---|---|
| `0x000..0x27f` | 標頭：magic、`"Hi3861L"`、header `0x280`、body `0x95bd0`（613,328）、`0x180` SHA-256 **驗證通過** |
| `0x280..0x280+0x95bd0` | body（613,328 bytes） |
| body `0x000..0x13f` | body 標頭：image_size `0x3f0000`、version `2`、`0x2c=0x3c0`、`0x30=0x94a88`、`0x38=0x94e48`、`0x3c=0x1000`、`0x40` 32-byte hash + 224 零 |
| body `0x140..` | **RISC-V 32-bit 代碼/資料**；第一個 u32 `0x0064e06f`（JAL 候選），熵 7.262 |

- nested body 的 32-byte 欄位同樣不匹配測試過的 SHA-256 候選；語義未定。
- `r2 -a riscv` 在 body `0x140` 之後可解出合理的 RISC-V 指令（含壓縮指令），所以「RISC-V 韌體」不是猜測；但目前沒有做完整 disassembly 或 entry point 分析。

### 3.4 熵與結構量測

| 區域 | 大小 | 熵 | 觀察 |
|---|---:|---:|---|
| outer header `0x000..0x280` | 640 | — | 結構化；SHA-256 驗證通過 |
| inner header `0x280..0x3c0` | 320 | 1.15 | 32-byte hash + 224 零，不是隨機 |
| LZMA payload `0x3c0..0x5c4d1` | 377,105 | 7.999 | 壓縮流，不是密文 |
| trailer `0x5c4d1..0x5c4e0` | 15 | 0 | 零填充 |
| nested body header `0x140` | 320 | 1.3865 | 32-byte hash + 224 零 |
| nested body code `0x140..` | 613,008 | 7.262 | RISC-V 代碼/資料 |

**結論**：舊的「高熵 = 加密」推論不成立；payload 是 LZMA 壓縮。真正未知的是兩個 32-byte hash 欄位與 3861L bootloader 的驗簽策略，而不是「解不開的密文」。

## 4. OTA 分派與更新流程

### 4.1 `type=99` 在哪裡分支

`UpragdeFileDepackAndFlashcp`（`0x430018`）在 CRC 比對通過後（`0x430348`）依 `head.type` 分派：

```
0x430350  bne type,1 -> mtd1
0x4304e0  bne type,2 -> mtd2
0x430534  bne type,3 -> mtd3
0x4305d0  bne type,4 -> mtd4
0x4305c8  type == 0x63 (99) ?          ← 這裡
0x4305d8  ... log / 準備
0x430738  jal 0x4cd3a4                 ← hi_3861L_update_process_ota(data, size)
          a0 = g_pWebBuf + partition_offset
          a1 = partition_size
0x430764  type == 0 -> mtd0
```

重點：

- **type 99 不經過 mtd switch**，所以「0x430350 只有 mtd 0–4」與「type 99 存在」並不矛盾；它在 `0x4305c8` 單獨比較。
- 交給 3861L 的資料是**整個分割區資料**（含 `0x280` header），不是裸 body。
- 在那之前，容器 CRC32 已經驗過；但 CRC32 不是簽章。

### 4.2 `hi_3861L_update_process_ota`（`0x4cd3a4`）

字串 `hi_3861L_update_process_ota` 在 `0x7225e4`，函式在多處以此名字寫 log（例如 `0x4cd4ec`）。

行為（靜態）：

1. 初始化緩衝、取得某個鎖/狀態（`0x4d0f8c`）。
2. 設定 globals：`0x921b20 = 1`、`0x921b34 = 1`。
3. 進入狀態機，狀態由 `0x921b20` 驅動：
   - `0`：送起始包（`0x128(fp)` 緩衝，開頭 `0x5a 0x6b`）。
   - `1`：送資料（長度來自 `0x71c(fp)`，即傳入的 size）。
   - `2`：送結束/ACK（單 byte `0x04`）。
   - `3`：`wait 3861L update resp timeout`（`0x722454`）。
   - `4`：`3861L upgrade finish`（`0x72248c`）。
4. 迴圈每次 `sleep(0x2710)`（10 秒），最多 `0x1f4`（500）次；也就是最壞 ~5,000 秒的等待窗口（實務上會由 3861L 的回應提前推進）。
5. 封包由 `0x4cbd28` 組裝；`0x4cbca4` 計算 **1-byte XOR complement checksum**（不是 CRC，也不是加密雜湊）。

**沒有**直接呼叫 `mbedtls_md5`（`0x54761c`）、`vc_web_md5`（`0x513f90`）、或任何 RSA/ECDSA 符號。這不等於「絕對沒有驗簽」——間接呼叫/內嵌常式仍可能存在——但至少**更新路徑沒有明顯的公開金鑰驗證**。

### 4.3 檔案路徑：`hi_3861L_update_process`（`0x4cc13c`）

這是另一條路徑（檔案/TF 升級）：

- `opendir("/usr/bin/")`（字串 `0x722370`）。
- 對每個檔名檢查前綴 **`Hi3861L-`**（`0x7222e4`）。
- `get_wifi_update_file_version`（`0x4cbe14`）：
  - 複製最多 0x80 bytes；
  - `strstr(buf, "Hi3861L-")`，指標 +8；
  - `strchr(ptr, '-')`，截斷；
  - `memcpy(out, ptr, 0x14)` → 版本字串（最多 20 bytes）。
- `get_file_len`（`0x4cbf50`）：`fopen` / `fseek` / `ftell`。
- 取得 3861L 目前的 SCM version，與檔名版本比較：
  - `Not upgrade, file:%s curVER:%s scmVER:%s`
  - `Need upgrade, file:%s curVER:%s scmVER:%s`
- 需要升級時，分批讀檔並送封包：
  - `wait 3861L update resp timeout`
  - `update packert resend`
  - `3861L upgrade finish`
- `hi_3861L_update_pthread`（`0x4cd984`）用 `0x4d4e60` 建 thread，entry 是 `0x4cc13c`；`HiChannelLinkProc`（`0x4d33xx`）在 `0x4d3414` 呼叫它。

**版本比較是唯一的「新舊」判斷**；沒有檔案 MD5、沒有簽章。檔名本身就是版本來源。

`/mnt/sda0`（`0x722520`）也出現在這組字串中，可能是 TF 升級的來源目錄；`/usr/bin/` 與 `/mnt/sda0` 的實際優先序留待 G2 唯讀確認。

---

## 5. 61 條 host command 表（command value = index）

### 5.1 位置與結構（第三次更正）

舊假設是 `0x4ba300`、48 筆；第二次修正成 `0x4ba2d8`、49 筆。兩者都只看到表的**後半段**。真正的位置是：

- **表頭：`0x4ba0bc`（vaddr `0x8ca0bc`）**
  - `.data` 在第二個 LOAD segment，換算公式是 `vaddr = file_offset + 0x410000`。
- 每筆 **45 bytes**：`char name[40]` + **尾端 5 bytes**（全零）
- **共 61 筆**（index 0 `cmd_get_mac` … index 60 `cmd_set_reboot`）
- 結束於 `0x4bab75`；再往後是非字串資料。
- `0x4ba2d8` 是 **index 12**（`cmd_wifi_scan`），不是表頭；`0x4ba300` 是 index 13（`cmd_scan_result`）。

**這張表不是死資料，而是直接被 `hi_channel_send_dev_msg` 使用**：

```asm
0x004d2dac  addiu sp, sp, -0x618          ; hi_channel_send_dev_msg(cmd, payload, len)
0x004d2dbc  sw a0, 0x618(fp)              ; cmd
0x004d2dc0  sw a1, 0x61c(fp)              ; payload
0x004d2dc4  sw a2, 0x620(fp)              ; len
0x004d2e04  lui v0, 0x8d
0x004d2e08  addiu v0, v0, -0x5f44         ; 0x8ca0bc = command table base
0x004d2e0c  addu v0, v1, v0               ; v1 = cmd * 45
0x004d2e14  jal strlen
0x004d2e54  jal memcpy                    ; copy command name into packet
```

- `cmd` 是 **0..60 的索引**，不是另一個數字 ID。
- `hi_channel_send_dev_msg` 先用 `strlen` 取得名稱長度，複製名稱，再附加 payload（`a1`、`a2`），最後交給 `0x4d39dc` 封裝。
- 因此 host 與 MCU 之間的命令識別是**ASCII 名稱**，不是表索引的二進位值；索引只用來在 host 端查名稱。

### 5.2 完整清單（61 筆）

```
 0  cmd_get_mac
 1  cmd_get_ip
 2  cmd_set_filter
 3  cmd_update
 4  cmd_power_on
 5  cmd_power_off
 6  cmd_get_hw_state
 7  cmd_get_wifi_mode
 8  cmd_start_ap
 9  cmd_stop_ap
10  cmd_start_sta
11  cmd_stop_sta
12  cmd_wifi_scan
13  cmd_scan_result
14  cmd_wifi_connect
15  cmd_wifi_disconnect
16  cmd_get_wifi_connect_state
17  cmd_enter_deep_sleep
18  cmd_enter_udsleep
19  cmd_set_pir_mode
20  cmd_get_wakeup_reason
21  cmd_set_ap_ssid
22  cmd_system_reset
23  cmd_set_dsleep_param
24  cmd_get_wifi_version
25  cmd_resume_register
26  cmd_wait_network_sleep
27  cmd_set_hb_timeout_time
28  cmd_set_light_sleep_mode
29  cmd_hi3861l_poweroff
30  cmd_set_host_type
31  cmd_get_reset_flag
32  cmd_enter_dsleep_nowifi_mode
33  cmd_set_tuya_sleep_param
34  cmd_set_sys_time
35  cmd_get_sys_time
36  cmd_wait_ext_network_sleep
37  cmd_wifi_sleep_wakeup_test
38  cmd_3861l_check_sdio_trans
39  cmd_ipv6_support
40  cmd_set_sysreset_time
41  cmd_set_cmcc_sleep_param
42  cmd_close_keepa_conn
43  cmd_exchange_to_uboot_sdio
44  cmd_set_mac
45  cmd_set_wifi_get_enhanced_mode
46  cmd_set_wifi_set_enhanced_mode
47  cmd_set_alarm_plan
48  cmd_set_sleep_voltage
49  cmd_set_battery_factor
50  cmd_set_device_backup
51  cmd_get_device_backup
52  cmd_get_ip_v6
53  cmd_network_check
54  cmd_set_wifi_params
55  cmd_reset_pir
56  cmd_iperf_test
57  cmd_get_iperf_results
58  cmd_set_pir_type
59  cmd_set_charge_wakeup_time
60  cmd_set_reboot
```

MCU 端（nested body）在 **`0x864e4`** 有同一組名稱；前 61 筆中 **60 筆逐字相同，index 38 不同**（host `cmd_3861l_check_sdio_trans`、MCU `cmd_3861_check_sdio_trans`），最後多一個 **`cmd_unknown_func`（index 61）** 作為 sentinel。這交叉證明「ASCII 名稱 + 順序」不是 host 單方面的猜測，但不能說「完全一致」；index 38 的別名/版本差異尚未解。

### 5.3 命令值、TX/RX 與三條已追溯的鏈

- **TX**：`hi_channel_send_dev_msg(cmd_index, payload, len)`；`cmd_index` 0..60。
- **傳輸**：host `hi_channel` 是 **netlink client**（`socket(16,3,28)`、`bind` pid `0x44c`、`sendto`/`recvfrom`）；TX/RX 都有一個 16-byte transport header，RX thread 會先 strip `0x10` 再把 payload 交給 callback。
- **Kernel bridge**：`hichannel.ko` 以 `__netlink_kernel_create(..., 28, ...)` 註冊，callback `oal_recieve_user_msg`；TX 加 64-byte HCC header 後走 SDIO，RX 拆 HCC header 後用 `oal_send_user_msg`（netlink type 28）送回。詳見 [`HI3861L_KERNEL_BRIDGE.md`](HI3861L_KERNEL_BRIDGE.md)。
- **RX**：`0x4d2598` 是註冊給 `hi_channel_register_rx_cb` 的 callback；`packet[0]` 是 **RX payload 的 response type 0..57**，用 `0x72377c` 的 58-entry jump table 分派。
- **response type = command index** 在已檢查的案例成立；type 58..60 沒有專屬 handler（走 default `0x4d2d28`）。

| 命令 | TX index / direct call site | RX type / handler | 已觀察的 payload | 目的地 |
|---|---|---|---|---|
| `cmd_get_wifi_version` | 24 / `0x4c7110` | 24 / `0x4d290c` | `u8 major, u8 minor, u8 patch` | `"%d.%d.%d"` → `0x9647ec`；`strcmp` 後 `strcpy` 到 `*(0x8d1d44)+0x44`（scm_version） |
| `cmd_get_wakeup_reason` | 20 / `0x4c70d4` | 20 / `0x4d2848` | `u8 reason` | `0x8ca0b8`；非零時呼叫 `0x4ca838(1)` |
| `cmd_get_reset_flag` | 31 / `0x4c7298` | 31 / `0x4d2a04` | `u8 reset_flag` | `0x8ca0b9` |
| `cmd_get_hw_state` | 6 / `0x4d30f4`, `0x4d3394` | 6 / `0x4d2824` | `packet[1:]` | `0x4d16e4(packet+1)` |

完整 61 筆的呼叫點、handler、已知欄位與信心程度見
[`research/firmware/hi3861l_commands.csv`](../research/firmware/hi3861l_commands.csv)。

> 仍未解：`cmd_get_wifi_connect_state`（16）在此 build 沒有找到直接 caller；部分命令（power_on/off、get_wifi_mode、enter_udsleep、resume_register、set_tuya_sleep_param、ipv6_support、set_sysreset_time、set_cmcc_sleep_param、close_keepa_conn、exchange_to_uboot_sdio、set_mac、set_sleep_voltage、get_ip_v6、set_wifi_params、get_iperf_results、set_charge_wakeup_time）也沒有找到 `a0` 立即數呼叫點，可能由別的路徑/版本使用。

## 6. 安全相關觀察

1. **第二條韌體通道**：`type=99` 讓 OTA 容器可以更新 WiFi MCU。host 端的真實性檢查只有：
   - 容器 CRC32（完整性，不是真實性）；
   - 檔名版本比較（`Hi3861L-<version>` vs SCM version）；
   - 每包 1-byte XOR 檢查碼（錯誤偵測，不是密碼學）。

   **沒有**觀察到公開金鑰簽章或 MD5 驗證。
2. **3861L 端是否驗簽仍是未知**：外層 header 只有 SHA-256(header)；內層與 nested body 各有一個 32-byte hash 欄位（語義未定）；payload 已確認是 **LZMA 壓縮**，不是密文，真正韌體是 nested body `0x140` 之後的 RISC-V code。如果 3861L bootloader 只驗 CRC 或完全不驗，則這是一條可寫入 WiFi MCU 的未簽章路徑。
3. **高影響命令**：`cmd_exchange_to_uboot_sdio`（把 WiFi MCU 切到 U-Boot）、`cmd_hi3861l_poweroff`、`cmd_set_mac`、`cmd_set_device_backup`、`cmd_set_reboot`。目前**不知道**這些命令是否可從 CGI/P2P 觸發；在 G1 階段**不要**對實機送出。
4. **身分綁定**：`encoder` 有 `Hi3861L vuid = %s, vlicense = %s`、`set device id to 3861L`、`clear device id to 3861L` 等字串；VUID/license 可能同時存在主機與 WiFi MCU。這是「換 WiFi 模組後裝置身分」的關鍵，但尚未反編譯。

---

## 7. 未解問題（給 G2 / 後續）

1. **內層 `0x40..0x5f` 的 32-byte hash 是什麼？** 它是 32 bytes hash + 224 bytes 零，不是 RSA-2048 簽章；不匹配測試過的 `SHA-256(inner[0:0x40])`、`SHA-256(inner)`、`SHA-256(body[0x140:])`、`SHA-256(body)`。可能是 HMAC、KDF 輸出，或對其他序列的雜湊。
2. **nested body 的 32-byte hash 是什麼？** 同樣是 32 bytes + 224 零，不匹配測試過的 SHA-256 候選；它可能是 RISC-V 韌體的 HMAC/簽章，但尚未證明。
3. **3861L bootloader 驗什麼？** 外層 header SHA-256 只覆蓋 header；內層/nested hash 的語義未定。若 3861L 要求簽章，簽章可能在這些 32-byte 欄位或 RISC-V code 尾端。需要 3861L bootloader 或開機日誌才能確認。
4. **61 條命令的暴露面**：命令值已確認為 0..60 的索引；尚未確認哪些可從 CGI/P2P 到達。
5. **`/usr/bin/Hi3861L-*` 與 `/mnt/sda0` 的實際內容**：G2 唯讀 `ls` / `find` 確認；不要讀取或提交金鑰。
6. ~~`record_length=0x5c111` 與 body 大小的 625-byte 差距~~ **已解**：`0x3c0` 是 partition-relative payload offset；`0x3c0 + 0x5c111 + 0xf = 0x5c4e0`，15 bytes 是零填充/32-byte 對齊。

---

## 8. G2 唯讀檢查清單（尚未執行）

在短暫喚醒窗口內，只做讀取：

```sh
id; uname -a
cat /proc/mtd
cat /proc/mounts
ls -l /sys/bus/sdio/devices 2>/dev/null
cat /proc/modules
dmesg | tail -200
ls -l /usr/bin/Hi3861L-* /mnt/sda0/Hi3861L-* 2>/dev/null
ls -l /usr/lib/libverify* /usr/lib/libjzdl* /usr/lib/libpersonDet* 2>/dev/null
ls -ld /addfs 2>/dev/null
cat /system/param/upgradeinfo.ini 2>/dev/null
```

`/system`（mtd4）的完整 dump 另外用 `dd` 拉回；不要在同一個 `docmd` 裡做大量輸出。

---

## 9. 重現方式

```bash
# 解析 type=99（自動辨識 0x6f2058 的 16-byte 分割區標頭）
python3 research/firmware/hi3861l_image.py

# 輸出 JSON、LZMA payload、解壓後 nested 容器
python3 research/firmware/hi3861l_image.py --json /tmp/hi3861l.json \
    --extract-payload /tmp/hi3861l.lzma \
    --extract-nested /tmp/hi3861l.nested

# 常數與函式位址
r2 -q -e scr.color=0 -c 's 0x4305c8; pd 40; q' \
    research/firmware/rootfs_extract/usr/bin/encoder
r2 -q -e scr.color=0 -c 's 0x4cd3a4; pd 120; q' \
    research/firmware/rootfs_extract/usr/bin/encoder
```

### 關鍵位址

| 位址 | 意義 |
|---|---|
| `0x430018` | `UpragdeFileDepackAndFlashcp` |
| `0x4305c8` | `type == 99` 比較 |
| `0x430738` | 呼叫 `0x4cd3a4`（type 99 handler） |
| `0x4cd3a4` | `hi_3861L_update_process_ota` |
| `0x4cc13c` | `hi_3861L_update_process`（檔案/TF 路徑） |
| `0x4cd984` | `hi_3861L_update_pthread` |
| `0x4cbe14` | `get_wifi_update_file_version` |
| `0x4cbf50` | `get_file_len` |
| `0x4cbca4` | 1-byte XOR complement checksum |
| `0x4cbd28` | 封包組裝 |
| `0x4d2dac` | `hi_channel_send_dev_msg(cmd,payload,len)`；`cmd*45 + 0x8ca0bc` |
| `0x4d39dc` | netlink TX：16-byte header + payload，`sendto` |
| `0x4d3c80` | `hi_channel_init`：`socket(16,3,28)`、`bind`、建立 RX thread |
| `0x4d37b0` | netlink RX thread：`recvfrom` 後 strip `0x10` |
| `0x4d2598` | RX callback；`packet[0]` 查 `0x72377c` |
| `0x72377c` | RX jump table（58 entries） |
| `0x4ba0bc` | 61 筆 command 表第一筆（vaddr `0x8ca0bc`） |
| `0x4bab75` | command 表結束 |
| `0x6f2058` | 分割區 #4 標頭（type=99） |
| `0x6f2068` | 分割區 #4 資料起點（外標頭 `0x280`） |
| `0x6f22e8` | 內標頭起點（partition `0x280`） |
| `0x6f2428` | LZMA payload 起點（partition `0x3c0`） |
| `0x74e539` | 15-byte trailer（partition `0x5c4d1`） |

---

## 10. 參考

- [韌體分析](FIRMWARE_ANALYSIS.md)
- [任意程式碼執行研究](FIRMWARE_CODE_EXEC_RESEARCH.md)
- [相機 root 命令執行](CGI_DOCMD_ROOT_RCE.md)
- [Hi3861L 靜態程式布局](HI3861L_STATIC_MAP.md)
- [Hi3861L Host↔MCU 協定](HI3861L_PROTOCOL.md)
- [Hi3861L Kernel Bridge](HI3861L_KERNEL_BRIDGE.md)
- `research/firmware/hi3861l_image.py`
- `research/firmware/firmware_48.101.170.15.bin`
- `research/firmware/rootfs_extract/usr/bin/encoder`
