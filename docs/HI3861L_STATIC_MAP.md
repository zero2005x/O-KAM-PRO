> 2026-10-25 驗收更新：descriptor 為 flash `0x4a0930` / RAM `0xdfe90` 的 `{index,name_ptr,handler_ptr}`。舊 `mcu_id=index+1` 是錯位讀法；dispatcher/type 的 L2 證據見 [DISPATCHER](HI3861L_DISPATCHER.md)、[RESPONSE](HI3861L_RESPONSE_EVIDENCE.md) 與 [本輪驗收](HI3861L_ACCEPTANCE_2026-10-25.md)。

# Hi3861L 靜態程式布局與 SDIO 命令協定（G1）

> 對象：BMW1 門鈴，fw `48.101.170.15`
> 日期：2026-10-24
> 範圍：**純本機靜態**。沒有連線相機、沒有呼叫 CGI/P2P/SDIO、沒有觸發升級、沒有寫入裝置。
> 相關：[Hi3861L WiFi 子系統](HI3861L_WIFI.md)、[tag_usr0 與模型路徑](TAG_USR0_AND_MODEL_PATHS.md)

---

## 0. 本輪結論（先看這一段）

### 已證實

1. `type=99` 的 payload（partition `0x3c0`，`0x5c111` bytes）是 **LZMA1-alone**，解壓為 **613,968 bytes** 的第二層 Hi3861L 容器。
2. 第二層容器：header `0x280` + body `0x95bd0`；body `0x140` 之後是 **RISC-V 32-bit** 映像；reset vector 在 image offset `0`，跳到 startup `0x4e006`。
3. Startup 會設定 `mstatus/mie/mtvec`、`gp`、`sp`，清 BSS，並從 **image `0x943a0`**（runtime `0x4a1760`）複製 `0x6e8` bytes 到 **RAM `0x11d7e0`**；複製終點 image `0x94a88` 正好等於 body header 的 `+0x30`。
4. Host 命令表真正位置是 **`0x4ba0bc`（vaddr `0x8ca0bc`）**，共 **61 筆**、每筆 45 bytes；`hi_channel_send_dev_msg`（`0x4d2dac`）直接以 `cmd * 45 + 0x8ca0bc` 索引，**command value 就是 0..60 的索引**。GP 距離是 `0x8ca0bc - 0x8d91e0 = -0xf124 = -61,732`，**超出 signed 16-bit 範圍**；不是 GP-relative。
5. MCU body `0x864e4` 有同一組 61 個名稱，**60/61 逐字相同；index 38 不同**（host `cmd_3861l_check_sdio_trans`、MCU `cmd_3861_check_sdio_trans`），最後多一個 `cmd_unknown_func`（index 61）作為 sentinel。
6. Host RX callback `0x4d2598` 收到的是 strip 過 16-byte transport header 的 payload；`packet[0]`（0..57）查 `0x72377c` 的 58-entry jump table，已定位 14 個專屬 handler。
7. 三條查詢的 MCU handler 已由 descriptor table 定位：`cmd_get_wifi_version`（host/MCU index24 → image `0xea42`）、`cmd_get_wakeup_reason`（index20 → `0xe8ce`）、`cmd_get_reset_flag`（index31 → `0xeacc`）。

### 已修正的舊說法

- 「49 條命令表、`0x4ba2d8`、沒有 xref」→ 實際是 **61 條、`0x4ba0bc`、被 `hi_channel_send_dev_msg` 直接使用**。先前的 xref 掃描從 `0x8ca280` 開始，漏掉 `0x8ca0bc`。
- 「`0x4ba2d3` 前 5 bytes 是欄位前綴」→ 它們是前一個變數的尾端；表是 `name[40] + 5 bytes padding`。
- 「payload 是加密」→ 是 **LZMA 壓縮**；真正未知的是兩個 32-byte 欄位的語義，以及 MCU bootloader 的驗證策略。

### 仍未證實（不要當事實）

- 32-byte 欄位不是「已證明的 hash/HMAC/KDF」，只是「32 bytes 非零 + 224 bytes 零」的形狀。
- MCU load base 已由 RAM 範圍與 copy/BSS 連續性收斂到 **`0x40d3c0`**；`0x0`、`0x400000`、`0x410000` 均被排除（見 §3.3）。
- MCU 映像中沒有找到 bootloader/驗簽程式，**不能推論裝置不驗簽**。
- MCU 命令 handler 的完整對應尚未還原；`app_cmd_handler_*` 字串只是候選名稱。

---

## 1. 材料、雜湊與座標系

### 1.1 材料

| 材料 | 路徑 | 大小 | SHA-256 |
|---|---|---:|---|
| 原始韌體 | `research/firmware/firmware_48.101.170.15.bin` | 7,660,872 | `9390bee2aefeda95653c621cf8b650b7388e55c084a7ad362e76c0a5a77319c3` |
| `encoder` | `research/firmware/rootfs_extract/usr/bin/encoder` | 5,213,900 | `023518f571e323a16fe5d773e26e09866b4eed43f4fb0c1618d3283582ff57c5` |
| type=99 partition data | file `0x6f2068` | 378,080 | `3d9aeec7942c22b89e6de1a2b8e593b0625b77f5c16aecff2d1f5dab42a7404f` |
| LZMA payload | partition `0x3c0` | 377,105 | `adda008066f593d9a0976ca6fbb02e92d860b6e0360080d296741b8583fedc96` |
| nested container | 解壓後 | 613,968 | `36a057d27227bbabf19c36b5ba1e62ab0068195fe47dc6d6b513602d7ef62c3d` |
| nested body | nested `0x280` | 613,328 | `b21bfc3f46cd72914f09e72742e144226ed6b954b9e4d82c9c9eb09e7172d71e` |
| RISC-V code slice | body `0x140` | 613,008 | `e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7` |

### 1.2 座標系（每個位址都要標明）

| 座標 | 定義 | 範例 |
|---|---|---|
| **file offset** | `.bin`/`encoder` 的 byte offset；只對壓縮 payload 或 host 檔有效，**不能**從 image 線性換算 | host 表 file `0x4ba0bc`；payload file `0x6f2428` |
| **partition offset** | type=99 資料起點（file `0x6f2068`）算起 | payload `0x3c0` |
| **body offset** | nested body 起點（nested `0x280`）算起 | MCU 命令表 `0x864e4` |
| **nested offset** | 解壓後 nested 容器 | `image_offset + 0x3c0` |
| **image offset** | body `0x140` 算起；runtime = `0x40d3c0 + image_offset` | reset vector `0`、startup `0x4e006` |
| **vaddr** | `encoder` ELF program header 的虛擬位址；`.data`/`.got` 是 `file + 0x410000` | host 表 vaddr `0x8ca0bc` |

> 先前把 `file + 0x400000` 套到 `.data` 是錯的；`.data` 必須用 `+0x410000`。`encoder` 的兩個 LOAD 要分開看 **file-backed** 與 **memory**：
>
> - LOAD#1：file `0x000000..0x482230` → vaddr `0x00400000..0x00882230`；`p_filesz = p_memsz = 0x482230`。
> - LOAD#2：file `0x482230..0x4c1d40` → vaddr `0x00892230..0x008d1d40`；`p_filesz = 0x3fb10`，`p_memsz = 0xd6614`，所以 **memory** 延伸到 `0x00968844`（`.bss` 在此）。
>
> 因此 `.data`/`.got` 的 file→vaddr 是 `+0x410000`，但 `p_memsz` 不能用 `p_filesz` 代替。

---

## 2. 容器布局（重新驗證）

```
partition 0x000..0x27f   outer header                 640
partition 0x280..0x3bf   inner header                 320
partition 0x3c0..0x5c4d0 LZMA1-alone payload          0x5c111 = 377,105
partition 0x5c4d1..0x5c4df trailer (15 zero bytes)     15
partition 0x5c4e0        total                        378,080 = 11,815 * 32
```

LZMA header：`6e 00 00 01 00 50 5e 09 00 00 00 00 00 00`
（props `0x6e`、dict `0x10000`、uncompressed size `613,968`）。

解壓後：

```
nested 0x000..0x27f   header 0x280; "Hi3861L"; SHA-256 at 0x180 (verified)
nested 0x280..        body 0x95bd0 = 613,328
body   0x000..0x13f   body header 0x140
body   0x140..        RISC-V image (candidate image offset 0)
```

外層與 nested header 的 SHA-256 都只覆蓋 `0x000..0x17f`，不是簽章。

---

## 3. RISC-V 映像布局

### 3.1 Image 起點：body `0x140`，不是 `0x3c0`

- body `0x140` 的第一個 u32 是 `0x0064e06f`，Capstone 解為 `j 0x4e006`（reset vector）。
- body `0x3c0` 的 code 看起來像**函式中間**（`c.beqz a5,-0xae`、使用未初始化暫存器），不適合作為 entry。
- body header 的 `+0x2c=0x3c0`、`+0x30=0x94a88`、`+0x38=0x94e48`、`+0x3c=0x1000` 較像**子區塊/ flash layout 描述**，不足以推翻 reset vector 在 `0x140` 的證據。
- 因此本輪採 **image 起點 = body `0x140`**；body `0x3c0` 仍標為「候選子區塊起點」，不是已證明的 entry。

### 3.2 Reset 與 startup

| image offset | body offset | 內容 |
|---:|---:|---|
| `0x000` | `0x140` | `j 0x4e006`；後面是 0，像 vector table |
| `0x4e006` | `0x4e146` | startup：`csrwi mstatus,0`、`csrwi mie,0`、`csrci mstatus,8`、`csrw mtvec,t0` |
| `0x4e01c` | `0x4e15c` | `mtvec = 0x0dc405`（base `0x40d3c0` + `auipc 0xffc81 + 0x32 + 1`） |
| `0x4e024` | `0x4e164` | `auipc gp,0xffcbf; addi gp,0x5dc` → `gp = 0x11a9c0` |
| `0x4e02c` | `0x4e16c` | `auipc sp,0xffcbe; addi sp,0x1d4` → `sp = 0x1195c0` |
| `0x4e15c` | `0x4e29c` | BSS clear loop（`gp` 到 `t1`） |
| `0x4e174` | `0x4e2b4` | 第二段 BSS clear |
| `0x4e190` | `0x4e2d0` | data copy：image source `0x943a0`（runtime `0x4a1760`）、dest `0x11d7e0`、size `0x6e8` |
| `0x4e1b6` | `0x4e2f6` | 第三段 BSS clear |

**Data copy 的算術（base `0x40d3c0`）**：

```
image source = 0x943a0  -> runtime 0x4a1760
size         = 0x6e8
image end    = 0x94a88   <-- 等於 body header +0x30
runtime dest = 0x11d7e0
```

這是 **image/flash → RAM** 的初始化複製；來源在 runtime image 內，目的在 RAM。

### 3.3 載入基址候選

以 runtime PC 重算 AUIPC，並用 Hi3861 RAM 範圍（`0x000d8000..0x0011e000`；見 [hi3861_notes](https://github.com/koendv/hi3861_notes)，僅作交叉檢查）與 copy/BSS 目的檢查：

| 候選 | gp | sp | copy3 | copy4 | 評價 |
|---|---:|---:|---:|---:|---|
| `0x0` | `0xffd0d600` | `0xffd0c200` | `-0x409960` | `-0x40c560` | 排除：gp/sp 不在 RAM；copy3/4 負 |
| `0x400000` | `0x10d600` | `0x10c200` | `-0x9960` | `-0xc560` | 排除：copy3 dest 低於 RAM 起點；copy3/4 負 |
| `0x410000` | `0x11d600` | `0x11c200` | `0x66a0` | `0x3aa0` | 排除：BSS1/copy1 超過 RAM end |
| **`0x40d3c0`** | **`0x11a9c0`** | **`0x1195c0`** | **`0x3a60`** | **`0xe60`** | **接受：全部在 RAM，copy3/4 正，layout 連續** |

> `0x40d3bc`、`0x40d3c4`、`0x40d400` 也被明確排除：它們的 copy3/copy4/BSS4 不連續，即使 `summarize` 的其他條件看似成立。
>
> 先前 base 0 的「`gp=0xffd0d600` 自洽」是循環論證：先用 base 0 算 AUIPC，再用結果證明 base 0。改成 base `0x40d3c0` 後，`gp/sp/mtvec` 都落在 RAM，且 copy3→copy4→BSS4 連續。
>
> 細節與逐段證據見 [`HI3861L_MCU_MEMMAP.md`](HI3861L_MCU_MEMMAP.md)。

### 3.4 ISA、端序與工具

- **RV32、little-endian**；同時有 16-bit 壓縮指令（`c.*`）與 32-bit 指令。
- 使用 privileged CSR：`mstatus`、`mie`、`mtvec`、`pmpaddr0..4`、`pmpcfg3`，表示這是 machine-mode 啟動碼，不只是應用層片段。
- Capstone 5.0.7 與 Ghidra 12.1.4（`RISCV:LE:32:default`）都能解出合理指令；Ghidra auto-analysis 只 recovered **89 個 function**，**不是完整函式表**。
- Ghidra 的 function 位址範圍約 `0x5308..0x93384`；startup `0x4e006` 未被 Ghidra 建為 function，是由 Capstone 手動確認。

### 3.5 程式/字串區域

| body offset | image offset | 內容 |
|---:|---:|---|
| `0x85cc4..0x85ecf` | `0x85b84..0x85d8f` | `app_cmd_handler_*` 名稱（19 個） |
| `0x85b30` | `0x859f0` | `hi channel sdio error[%d]:%d` |
| `0x85d80` | `0x85c40` | `app_hi_channel_cmd_init` |
| `0x86348` | `0x86208` | `cmd_id:%d cmd:%s result:%d` |
| `0x864e4..0x869f0` | `0x863a4..0x868b0` | 61 個 `cmd_*` 名稱 + `cmd_unknown_func` |

這區是 **MCU 命令層**的強候選；但 Ghidra 沒有建立字串 xref，且本輪用 Capstone 線性掃了 **225,740** 條指令（此數字受 HiSilicon `l.li`/`ldmia` 等自訂指令造成的 desync 影響，僅供量級參考），涵蓋 `AUIPC+ADDI`、`AUIPC+LW`、`LUI+ADDI`、`LUI+LW`、`ADD`，含 16/32-bit，**0 個命中**字串範圍。掃描器已用 `auipc+addi+lw` 正例（命中 0x8004）與錯範圍反例（0 命中）驗證；所以這是「這些簡單 PC-relative/absolute 載入在字串範圍沒有命中」的負面結果，不是「沒有 parser」的證明；名稱可能經由指標表、相對 offset、startup 複製到 RAM，或尚未解碼的區塊存取。

| 類別 | 結果 |
|---|---|
| 候選 | body `0x85cc4..0x86a20`（`app_cmd_handler_*`、`cmd_*`、`cmd_id` log） |
| 未命中（negative observation，不是已排除） | 直接 `AUIPC+ADDI/LW`、`LUI+ADDI/LW`、絕對 32-bit 指標、GOT（bare-metal 無 GOT）在目前解碼流中 0 命中 |
| 仍可能 | 16/32-bit 指標表、名稱 hash、startup 複製到 RAM 的資料、未解碼/desync 區塊 |

---

## 4. MCU 命令詞彙與 host 的對應

- Host：`encoder` file `0x4ba0bc`，61 筆、45 bytes/筆。
- MCU：body `0x864e4`，62 個名稱（61 + `cmd_unknown_func`），**60/61 逐字相同；index 38 不同**：
  `cmd_3861l_check_sdio_trans`（host） vs `cmd_3861_check_sdio_trans`（MCU）。
- 這不是巧合：兩邊都用 ASCII 名稱，MCU 端日誌 `cmd_id:%d cmd:%s result:%d` 也顯示它解析名稱與 id。

`cmd_id` 在 MCU 端可能是 0..61 的索引；host 端 `cmd` 參數就是 0..60。兩邊的對應已由**順序**與**名稱**交叉證實；descriptor與dispatcher已在L2定位，詳見下節。

### 4.1 MCU command descriptor table（新）

MCU flash `0x4a0930`（image `0x93570`）→ RAM `0xdfe90`，62×12 bytes：

```c
struct { u32 index; u32 name_ptr; u32 handler_ptr; };
```

index為0..61；entry24→handler image0xea42、entry20→0xe8ce、entry31→0xeacc。
null indices為21、25、38、39、40、43、61；index38名稱與host不同。
dispatcher 0x41c93e經名稱helper、stride12取entry，再於0x41ca12把index載入a0，
0x41ca16呼叫handler。詳見DISPATCHER；helper ABI/字串比對語義保留假設。
原 `mcu_id=index+1` 是起點晚4 bytes而讀到下一筆index，已撤回。

---

## 5. Host 收送路徑：netlink 橋接，不是直接 SDIO

### 5.1 傳輸層：`socket(16,3,28)` + `sendto` / `recvfrom`

Host 的 `hi_channel` 是 **netlink client**，不是直接對 SDIO 節點讀寫：

- `0x4d3c80`（`hi_channel_init`）：
  - `malloc(0xc)` 配置 context；
  - `socket(0x10, 3, 0x1c)` = `socket(AF_NETLINK=16, SOCK_RAW=3, 28)`；
  - `bind(fd, sockaddr_nl{family=0x10, pid=0x44c}, 12)`；
  - `pthread_create(..., 0x4d37b0, ...)` 建立 RX thread。
- `0x4d39dc`（TX）：
  - `malloc(len + 0x10)`；
  - `memset(pkt, 0, 4)`；
  - `*(u32 *)(pkt + 0x0) = len + 0x10`；
  - `*(u32 *)(pkt + 0xc) = 0x44c`（nlmsg_pid）；
  - `memcpy(pkt + 0x10, buf, len)`；
  - `sendto(fd, pkt, len + 0x10, 0, &sockaddr_nl, 12)`。
- `0x4d37b0`（RX thread）：
  - `recvfrom(fd, buf, 0x180, 0x100, ...)`；
  - `len < 0x11` → error/continue；
  - `callback(buf + 0x10, len - 0x10)`。

因此：

```
netlink message = [16-byte header][payload]
TX payload      = ASCII command name + optional args
RX payload      = numeric response type + fields
```

- `callback` 的 `packet[0]` 是 **RX payload 的第一個 byte**（response type），不是 TX 的 ASCII 名稱。
- TX 的 16-byte header 中，`+0x0 = len+0x10`、`+0xc = 0x44c`（nlmsg_pid）；`+0x4..+0xb` 在這個 wrapper 內**沒有初始化**（只 `memset` 4 bytes）。`hichannel.ko` 的 `oal_recieve_user_msg` 不讀取 type/flags/seq；這可能是 kernel netlink 核心或驅動不使用它們，也可能是原廠 bug。**不能假設它們是 0 或固定值**。
- `socket`/`bind`/`sendto`/`recvfrom` 的 GOT 符號已核對；kernel 端由 [`hichannel.ko`](HI3861L_KERNEL_BRIDGE.md) 接續：`oal_recieve_user_msg`（protocol 28）→ `hcc_tx_data_adapt`（64-byte HCC）→ `oal_sdio_transfer_list`；反向 `hcc_adapt_rx_data_process` → `oal_send_user_msg`。
- **沒有觀察到 application checksum**：`0x4d39dc` 只設定長度與 `0x44c`，沒有 CRC/XOR/MD5；`sendto` 長度就是 `len+0x10`。

### 5.2 命令層：`0x4d2dac`

```c
/* 0x4d2dac */
int hi_channel_send_dev_msg(int cmd, const void *payload, int len) {
    char buf[0x5dc];
    memset(buf, 0, 0x5dc);
    const char *name = (const char *)(0x8ca0bc + cmd * 45);
    int n = strlen(name);
    memcpy(buf, name, n);
    if (payload && len) {
        memcpy(buf + n, payload, len);
        n += len;
    }
    return packet_send(buf, n);   /* 0x4d39dc */
}
```

- `0x4d2e04..0x4d2e14`：`lui 0x8d; addiu -0x5f44` = `0x8ca0bc`；`cmd * 45`；`strlen`。
- `cmd == 3` 或 `6` 時跳過某個 log（`0x4d2e64`、`0x4d2e74`）。
- 命令名稱與 payload 之間**沒有額外 NUL/分隔符**：`strlen` 的長度只用來複製名稱，payload 直接接在名稱後面；wire 上是否以 NUL 結尾取決於名稱本身的結尾（表內每筆 name 都有 NUL，但複製時只複製 `strlen` bytes，**不包含 NUL**）。
- 這一點很重要：MCU 端若用 `strcmp`/`strncmp` 解析，它必須自己知道名稱長度或找到分隔；dispatcher已定位；ROM helper的精確比對語義仍是顯式假設。descriptor table 與 handler 已定位（§4.1）。

### 5.3 收：`0x4d2598`

```c
/* callback registered at 0x4d3360 via hi_channel_register_rx_cb(0x4d2598) */
void rx_cb(uint8_t *pkt, int len) {   /* pkt = netlink payload after 0x10 */
    if (!pkt || !len) return;
    uint8_t type = pkt[0];
    if (type >= 0x3a) { /* default/error path 0x4d2d28 */ return; }
    handler = ((void **)0x72377c)[type];
    handler(pkt, len);
}
```

- `0x4d25d8`: `sltiu v0, type, 0x3a`（58）。
- `0x4d25f0`: jump table base `0x72377c`。
- 58 entries；14 個非 default handler（0,1,3,6,13,20,23,24,31,35,38,45,51,57），其餘走 `0x4d2d28`。

### 5.4 三條已追溯的命令鏈

| 命令 | TX | RX | 已觀察欄位 | 去處 |
|---|---|---|---|---|
| `cmd_get_wifi_version`（24） | `0x4c7110`，`a1=a2=0` | type 24，`0x4d290c` | `pkt[1]=major`、`pkt[2]=minor`、`pkt[3]=patch` | MCU descriptor entry 24 → handler image `0xea42`；handler 準備 `[24][10][104][166]`（version `10.104.166`；type byte 為推論）。host 格式化到 `0x9647ec`，`strcmp`/`strcpy` 到 `*(0x8d1d44)+0x44`，呼叫 `0x433a50(0)` |
| `cmd_get_wakeup_reason`（20） | `0x4c70d4`，`a1=a2=0` | type 20，`0x4d2848` | `pkt[1]=reason` | `0x8ca0b8`；非零時 `0x4ca838(1)`；log `wakeup[%d]` |
| `cmd_get_reset_flag`（31） | `0x4c7298`，`a1=a2=0` | type 31，`0x4d2a04` | `pkt[1]=reset_flag` | `0x8ca0b9`；log `g_hi3861l_resetflag[%d]` |

補充：`cmd_get_hw_state`（6）由 `0x4d30f4`/`0x4d3394` 送出，RX type 6 handler `0x4d2824` 呼叫 `0x4d16e4(pkt+1)`；payload 長度/欄位尚未完全還原。

完整 61 筆見 [`research/firmware/hi3861l_commands.csv`](../research/firmware/hi3861l_commands.csv)。

**Caller 掃描的邊界**：

- `JAL` 35,961、`BAL/BGEZAL` 1,241、`BLTZ` 3,276（**不是 call，已排除**）、`BLTZAL` 100、`BGEZ` 2,212、`JALR` 3,903（未解析目標）。
- 到 `0x4d2dac` 的 **direct JAL/BAL** 是 53 個；這不是「全部 callers」。
- 掃描器檢查 delay slot、最近的 a0 寫入、basic-block barrier；未解析的 indirect call 仍保留在 JSON。

### 5.5 index 38 的名稱差異（未解）

逐字比較 61 筆：

```
index 38 host: cmd_3861l_check_sdio_trans
index 38 MCU : cmd_3861_check_sdio_trans
```

- Host caller `0x4c7cc0` 送 index 38，payload 是 1 byte `1`。
- RX type 38 的 handler 是 `0x4d2ba0`。
- 已追到的 kernel 複製路徑只複製 payload、不改名稱，也不做名稱比對；但是否影響功能，仍需 MCU dispatcher 或版本對應證據。
- MCU descriptor entry 38 的 handler 是 **null**；即使名稱匹配，表上也沒有可呼叫的 handler。
- 若 MCU 用嚴格 `strcmp` 比對，這個名稱不會匹配；但 MCU 也可能有別名、前綴比對、特殊路徑，或這是版本差異。
- 本輪沒有定位到 MCU 名稱解析器，因此**不能判定**是哪一種；不要用人工別名把差異隱藏。

---

## 6. SDIO、更新與驗證的邊界

### 6.1 已看到

- MCU 字串：`hi channel sdio error[%d]:%d`、`app_hi_channel_cmd_init`、`cmd_id:%d cmd:%s result:%d`。
- Host：`hi_channel_send_dev_msg`、`hi_channel_register_rx_cb`（`0x4d3944`，callback 存在 `*(0x921bf4)+8`）、`packet_send`（`0x4d39dc`）。
- Kernel：`hichannel.ko` 的 `oal_recieve_user_msg`（protocol 28）、`hcc_tx_data_adapt`（64-byte HCC header）、`oal_sdio_transfer_list`、`hcc_adapt_rx_data_process`、`oal_send_user_msg`。詳見 [`HI3861L_KERNEL_BRIDGE.md`](HI3861L_KERNEL_BRIDGE.md)。
- `cmd_update`（index 3）的 caller 在 `0x4cbdf4`，把 `fp+0x20`、長度 `fp+0x18` 送給 `hi_channel_send_dev_msg(3, ...)`；這與 `hi_3861L_update_process*` 的位址相鄰，是 OTA 資料入口的強候選。

### 6.2 尚未看到

- 沒有在 MCU 映像中定位到 bootloader 或簽章驗證函式；這可能是因為：
  - bootloader 不在這個 nested image；
  - 驗證在 ROM/硬體；
  - 或字串/xref 尚未解析。
- 因此**不能**說「MCU 不驗簽」。Host 端只觀察到 CRC32、版本比較、1-byte XOR；這是 host 的事實，不是 MCU 的結論。
- `cmd_update` 的 payload 格式、每個 chunk 的 header/checksum、MCU 端寫入流程，尚未還原。
- kernel bridge 只看到 **64-byte HCC header + SDIO transfer list**；HCC 其餘 60 bytes、SDIO host controller 時序、MCU dispatcher已L2定位，wire framing仍待追蹤。

---

## 7. 證據分類

本輪 JSON 的 `provenance` 明確分三類：

- `binary_derived`：容器/LZMA、兩張名稱表、MCU 62-entry descriptor table、TX 掃描、RX jump table、netlink framing、`hichannel.ko` 的 64-byte HCC/SDIO 橋接。
- `manual_annotations`：RX 欄位名稱、命令鏈 caller 位址、version handler 的 `a0/type` 推論。`gp/sp`/BSS/copy 已由 `hi3861l_memmap.py` 從 startup 重新計算，不再是人工常數。
- `assumptions`：MCU 以 ASCII 名稱解析、netlink header `+0x04..+0x0b` 的語義、`0x492000` 指標表用途未定、dispatcher 0x41c93e的helper ABI仍待獨立核對。

### 已驗證（可直接引用）

- 容器/LZMA/nested 的 offset、長度、SHA-256。
- Host 表 61 筆、base `0x4ba0bc`、`cmd*45` 索引、`hi_channel_send_dev_msg` 使用它。
- MCU 表 62 個名稱；前 61 筆中 **60 筆逐字相同，index 38 不同**（見 §5.5）。
- RX jump table 58 entries（0..57）、14 個 handler；index 58..60 **沒有 table entry**，CSV 標為 `out_of_range`，不是 `default`。
- MCU descriptor image `0x93570` / flash `0x4a0930`，62 entries，`{index,name_ptr,handler_ptr}`。entry24 → a0=24 → handler image0xea42；dispatcher 0x41c93e已定位（L2）。
- Startup 的 reset vector、`gp=0x11a9c0`、`sp=0x1195c0`、`mtvec=0x0dc405`、BSS clear、data copy 的位址與大小；load base `0x40d3c0` 由 RAM 範圍與 copy/BSS 連續性支持。見 [`HI3861L_MCU_MEMMAP.md`](HI3861L_MCU_MEMMAP.md)。

### 推論（有證據，但未閉環）

- Image load base `0x40d3c0`（kernel 載入位址；公開 boot 流程與內部 layout 一致）。
- `0x3c0` 是子區塊/函式，不是 entry。
- `app_cmd_handler_*` 所在區域是 MCU 命令層。
- `cmd_update` 是 OTA 資料入口。

### 未知（不要命名）

- 兩個 32-byte 欄位的語義（只知形狀：32 bytes 非零 + 224 bytes 零）。
- MCU dispatcher 如何用 descriptor entry 選 handler；simple xref 0 命中，不能當作不存在。
- MCU bootloader 的驗證策略。
- `cmd_get_wifi_connect_state` 等沒有直接 JAL/BAL 的命令是否用於其他版本/路徑；**53 個是 direct call sites，不是全部 callers**。
- `0x4d39dc` 的 16-byte netlink header 中 `+0x4..+0xb` 的語義（此 wrapper 未初始化）。

---

## 8. 重現方式

```bash
# 1) 容器/LZMA/nested
python3 research/firmware/hi3861l_image.py --json research/firmware/analysis/hi.json \
  --extract-payload research/firmware/analysis/hi3861_payload.lzma \
  --extract-nested research/firmware/analysis/hi3861_nested.bin

# 2) 命令表/CSV/JSON（會重新產生 analysis/ 下的 body/code）
python3 research/firmware/hi3861l_static.py

# 3) MCU startup memory map
python3 research/firmware/hi3861l_memmap.py

# 4) kernel bridge metadata / relocations
python3 research/firmware/hichannel_static.py

# 5) Ghidra（可選；需要可寫的 user.home）
mkdir -p research/firmware/analysis/ghidra_project research/firmware/analysis/ghidra_home
JAVA_TOOL_OPTIONS="-Duser.home=$PWD/research/firmware/analysis/ghidra_home" \
  /home/kali/tools/ghidra_12.1.4_PUBLIC/support/analyzeHeadless \
  research/firmware/analysis/ghidra_project hi3861 \
  -import research/firmware/analysis/hi3861_code.bin \
  -processor RISCV:LE:32:default -loader BinaryLoader -loader-baseAddr 0x0 \
  -scriptPath research/firmware/analysis/ghidra_scripts -postScript DumpRiscvInfo.java
```

回歸檢查（`hi3861l_static.py` 的 `checks`）目前全部為 true：

- `mips_resolver_tests`（含 delay slot 覆寫、ADDIU signed、ORI zero-extend）
- `riscv_xref_tests`（`auipc+addi+lw`、`lui+c.addi+lw`、`c.li/c.mv/c.add`、gp-relative 正例；錯範圍／覆寫／branch clobber 反例）
- `mcu_descriptor_62`
- `version_handler_0xea42`
- `mcu_index_equals_host_index`
- `name_diff_is_single_index_38`
- `tx_index_0_maps_to_0x4c705c`
- `tx_index_24_maps_to_0x4c7110`
- `host_table_delta_0x410000`
- `bltz_is_not_a_call`
- `copy3_copy4_at_least_one` / `copy3_copy4_bss4_contiguous`（memmap）
- `no_unresolved_direct_sites`

產物：

- `research/firmware/analysis/hi3861_payload.lzma`
- `research/firmware/analysis/hi3861_nested.bin`
- `research/firmware/analysis/hi3861_body.bin`
- `research/firmware/analysis/hi3861_code.bin`
- `research/firmware/hi3861l_commands.csv`
- `research/firmware/hi3861l_static.json`
- `research/firmware/analysis/ghidra_dump.txt`（89 functions + 207 strings）
- [`HI3861L_PROTOCOL.md`](HI3861L_PROTOCOL.md)（分層協定）
- [`HI3861L_KERNEL_BRIDGE.md`](HI3861L_KERNEL_BRIDGE.md)（kernel bridge）
- [`HI3861L_MCU_MEMMAP.md`](HI3861L_MCU_MEMMAP.md)（startup memory map）
- `research/firmware/hichannel_static.json`（module metadata/relocations）
- `research/firmware/hi3861l_memmap.json`（startup/BSS/copy map）

---

## 9. 下一輪 G2 的最小採證（只在真的要驗證下列假設時）

| 資料 | 驗證哪個假設 | 風險 |
|---|---|---|
| `cat /proc/iomem` | `0x03805000` 是否在保留 DDR 區，區塊名稱 | 唯讀 |
| `dmesg` 開機段 | tag 是否由 bootloader 預載、3861L/SDIO 初始化 | 唯讀 |
| `ls -l /usr/bin/Hi3861L-*`、`/mnt/sda0` | 更新檔是否存在、版本格式 | 唯讀 |
| `/sys/bus/sdio/devices` | 3861L 是否以 SDIO 裝置出現、vendor/device id | 唯讀 |
| `/proc/taguser/usr0` 長度（不輸出內容） | tag blob 是否 4 KB | 唯讀 |

不需要在 G2 送任何 `cmd_*`；本輪的協定表已足以用靜態方式對照。若未来要驗證 command 24/20/31 的實際回應，應另外設計只讀查詢，且避開 `cmd_update`、`cmd_exchange_to_uboot_sdio`、`cmd_hi3861l_poweroff`、`cmd_set_reboot`。

---

## 10. 檔案

- [`HI3861L_WIFI.md`](HI3861L_WIFI.md)：容器、OTA 分派、61 命令表、三條鏈
- [`TAG_USR0_AND_MODEL_PATHS.md`](TAG_USR0_AND_MODEL_PATHS.md)：tag/rmem、PersonDet、GetFileMd5
- [`hi3861l_image.py`](../research/firmware/hi3861l_image.py)：容器/LZMA 解析
- [`hi3861l_static.py`](../research/firmware/hi3861l_static.py)：命令表/CSV/JSON
- [`hi3861l_commands.csv`](../research/firmware/hi3861l_commands.csv)：61 筆命令
- [`hi3861l_static.json`](../research/firmware/hi3861l_static.json)：完整結構化結果
