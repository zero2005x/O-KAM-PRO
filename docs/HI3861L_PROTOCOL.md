> 2026-10-25 驗收更新：descriptor 為 flash `0x4a0930` / RAM `0xdfe90` 的 `{index,name_ptr,handler_ptr}`。舊 `mcu_id=index+1` 是錯位讀法；dispatcher/type 的 L2 證據見 [DISPATCHER](HI3861L_DISPATCHER.md)、[RESPONSE](HI3861L_RESPONSE_EVIDENCE.md) 與 [本輪驗收](HI3861L_ACCEPTANCE_2026-10-25.md)。

# Hi3861L Host↔MCU 協定（靜態分層）

> 對象：BMW1 門鈴，fw `48.101.170.15`
> 範圍：純靜態；沒有連線裝置、沒有送 CGI/P2P/SDIO。
> 搭配：[Hi3861L 靜態程式布局](HI3861L_STATIC_MAP.md)、[Hi3861L WiFi 子系統](HI3861L_WIFI.md)

---

## 0. 分層總覽

```
+-------------------------------------------------------------+
| host application (encoder)                                  |
|   hi_channel_send_dev_msg(cmd, payload, len)  0x4d2dac      |
|   RX callback 0x4d2598; jump table 0x72377c                 |
+-----------------------------+-------------------------------+
                              |
+-----------------------------v-------------------------------+
| host transport: netlink                                     |
|   socket(16,3,28); bind pid 0x44c; sendto/recvfrom           |
|   TX: [16-byte transport header][ASCII name + args]         |
|   RX: [16-byte transport header][type + fields]             |
+-----------------------------+-------------------------------+
                              |
+-----------------------------v-------------------------------+
| kernel bridge: hichannel.ko                                 |
|   netlink protocol 28; oal_recieve_user_msg / oal_send_user_msg |
|   64-byte HCC header; SDIO transfer list                    |
+-----------------------------+-------------------------------+
                              |
+-----------------------------v-------------------------------+
| Hi3861L MCU                                                 |
|   name table body 0x864e4; descriptor table 0x4a0930        |
|   handler map found; dispatcher NOT located                 |
+-------------------------------------------------------------+
```

本文件描述 host 命令層、userspace netlink 層，以及 **`hichannel.ko` kernel bridge**（protocol 28 ↔ 64-byte HCC ↔ SDIO）。MCU descriptor 與 handler 已定位；**dispatcher（索引表、比對名稱、呼叫 handler）仍是斷點**。

---

## 1. 命令層：index 與 ASCII 名稱

### 1.1 host 表

- file `0x4ba0bc`（vaddr `0x8ca0bc`）
- 61 筆 × 45 bytes：`char name[40]` + 5 bytes padding
- 範圍 `[0x4ba0bc, 0x4bab75)`
- `hi_channel_send_dev_msg` 以 `cmd * 45 + 0x8ca0bc` 取名稱；`cmd` 是 0..60。

### 1.2 MCU 表

- body `0x864e4`；62 個名稱（61 + `cmd_unknown_func`）。
- MCU load base `0x40d3c0`；這張表的 runtime 是 `0x493764`（見 [`HI3861L_MCU_MEMMAP.md`](HI3861L_MCU_MEMMAP.md)）。
- MCU descriptor 在 flash `0x4a0930` / RAM `0xdfe90`，index 0..61；sentinel 的 index 是61、handler=0。
- 前 61 筆中 **60 筆逐字相同**；index 38 不同：

```
38 host: cmd_3861l_check_sdio_trans
38 MCU : cmd_3861_check_sdio_trans
```

- 已追到的 kernel 複製路徑只複製 payload、不改名稱；但是否影響功能，仍需 dispatcher 或版本對應證據。
- 差異原因未知：可能是別名、前綴比對、特殊路徑、版本不一致，或 host 端字串根本沒被 MCU 使用。**不能**用人工別名隱藏。

### 1.3 command index → descriptor → handler（L2）

每筆為 `{u32 index; u32 name_ptr; u32 handler_ptr}`，前61筆與host index相同，最後index61為sentinel。
dispatcher runtime `0x41c93e`：表基址RAM `0xdfe90`、62筆、stride12；
`0x41ca0e lw a5,8(s2)`、`0x41ca12 lbu a0,0(s2)`、`0x41ca16 c.jalr a5`。
名稱helper的精確語義及save/restore ABI仍是顯式假設；未有RAM dump或runtime trace。
JSON/CSV使用 `mcu_index`，移除錯誤的 `mcu_id`。

---

## 2. Host 傳輸層（netlink）

### 2.1 Init

`0x4d3c80`：

```
malloc(0xc)                         ; context
socket(0x10, 3, 0x1c)               ; AF_NETLINK=16, SOCK_RAW=3, 28
bind(fd, sockaddr_nl{family=0x10, pid=0x44c}, 12)
pthread_create(..., 0x4d37b0, ...)  ; RX thread
```

GOT 符號已核對：`socket`、`bind`、`pthread_create`。

### 2.2 TX（`0x4d39dc`）

```
pkt = malloc(len + 0x10)
memset(pkt, 0, 4)
*(u32 *)(pkt + 0x00) = len + 0x10
*(u32 *)(pkt + 0x0c) = 0x44c
memcpy(pkt + 0x10, buf, len)
sendto(fd, pkt, len + 0x10, 0, &sockaddr_nl, 12)
```

| offset | width | value | 證據 |
|---:|---:|---|---|
| `+0x00` | u32 | `len + 0x10` | `0x4d3b60..0x4d3b70` |
| `+0x04` | 8 bytes | **observed uninitialised** | 只 `memset(pkt,0,4)` |
| `+0x0c` | u32 | `0x44c`（nlmsg_pid） | `0x4d3b78`；kernel 讀為 pid |
| `+0x10` | len | ASCII name + args | `memcpy` `0x4d3b98` |

> `+0x04..+0x0b` 是 `nlmsg_type/flags/seq` 候選，但此 wrapper 沒有寫入；`hichannel.ko` 的 `oal_recieve_user_msg` 也只讀 `+0x0` 長度與 `+0xc` pid，**沒有讀取 `+0x04..+0x0b`**。不能假設它們是 0 或固定值。
>
> **沒有觀察到 application checksum**：`0x4d39dc` 只設定 `+0x0` 長度與 `+0x0c=0x44c`，沒有 CRC/XOR/MD5；`sendto` 長度就是 `len+0x10`，沒有額外 trailer。

### 2.3 RX thread（`0x4d37b0`）

```
recvfrom(fd, buf, 0x180, 0x100, ...)
if (len < 0x11) continue;
callback(buf + 0x10, len - 0x10)
```

因此 callback 的 `packet[0]` 是 **transport header 之後的第一個 byte**，即 RX payload 的 response type，不是 TX 的 ASCII 名稱。

### 2.4 非對稱

- TX payload：ASCII command name + optional args。
- RX payload：numeric type + fields。
- 這是 host 可證明的方向差異；MCU 端是否用同一套 header，尚未證明。

---

## 3. RX 命令層

`0x4d2598`：

```
type = pkt[0]
if (type >= 0x3a) default;
handler = jump_table[type];  // 0x72377c, 58 entries
handler(pkt, len);
```

- 14 個非 default type：0,1,3,6,13,20,23,24,31,35,38,45,51,57。
- 0..57 其餘 → `0x4d2d28`。
- **58..60 沒有 table entry**：table 只有 58 entries；`cmd_set_pir_type`、`cmd_set_charge_wakeup_time`、`cmd_set_reboot` 不應被描述為「default entry」，只能說超出表範圍。
- 注意：kernel→user 的 **netlink type 28** 是 transport type；callback 的 `packet[0]` 才是 **response type 0..57**，兩者不同。

已觀察欄位：

| type | handler | 欄位 | 目的地 |
|---:|---|---|---|
| 0 | `0x4d2604` | `pkt[1..?]`；MAC 路徑 | 未完全還原 |
| 1 | `0x4d2770` | `pkt[1:]` IP 字串 → `0x4cff34` | IP 狀態 |
| 6 | `0x4d2824` | `pkt[1:]` → `0x4d16e4` | hw state |
| 20 | `0x4d2848` | `pkt[1]=reason` | `0x8ca0b8` |
| 24 | `0x4d290c` | `pkt[1]=major, pkt[2]=minor, pkt[3]=patch` | `0x9647ec` → `*(0x8d1d44)+0x44` |
| 31 | `0x4d2a04` | `pkt[1]=reset_flag` | `0x8ca0b9` |
| 35 | `0x4d2a58` | 4-byte big-endian | sys time |
| 51 | `0x4d2c64` | device backup | 未完全還原 |

---

## 4. 三條雙向鏈（host + MCU dispatcher/handler；L2）

### 4.1 `cmd_get_wifi_version`

```
host caller 0x4c7110
  a0=24, a1=0, a2=0
  → hi_channel_send_dev_msg
  → name "cmd_get_wifi_version" (no NUL copied)
  → netlink TX [16-byte header]["cmd_get_wifi_version"]  (name 20 bytes, len=0x24)
      24 00 00 00 ?? ?? ?? ?? ?? ?? ?? ?? 4c 04 00 00
      63 6d 64 5f 67 65 74 5f 77 69 66 69 5f 76 65 72 73 69 6f 6e
      (?? = this wrapper does not initialise +0x04..+0x0b)

MCU descriptor table image 0x93570 (flash 0x4a0930 / RAM 0xdfe90), 62 entries:
  entry 24: name_ptr=0x493914 "cmd_get_wifi_version"
            handler_ptr=0x41be02 -> image 0xea42
            index=24
  (entry index 24 -> a0=24 via 0x41ca12)

MCU handler image 0xea42:
  logs app_cmd_get_system_version
  hardcodes version 10.104.166 (0x0a,0x68,0xa6)
  builds 4 bytes at sp+8: [a0][0x0a][0x68][0xa6]
  calls send with len=4
  dispatcher loads entry.index into a0: type24 is L2 static data-flow.
  Application buffer = 18 0a 68 a6 under documented helper ABI assumptions; no live capture.

MCU response (host static expectation / MCU static construction;
not a live capture)
  application payload: [type=24][major=10][minor=104][patch=166]
  (host expects at least 4 bytes; MCU handler prepares exactly 4)
  → host 0x4d290c
  → format "%d.%d.%d" at 0x9647ec
  → strcmp(*(0x8d1d44)+0x44, 0x9647ec)
      (0x8817c0 -> GOT 0x897dd0 = strcmp)
  → if nonzero strcpy
      (0x881a00 -> GOT 0x897e60 = strcpy)
  → 0x433a50(0)
```

### 4.2 `cmd_get_wakeup_reason`

```
host 0x4c70d4: a0=20, a1=0, a2=0
→ name "cmd_get_wakeup_reason"  (21 bytes, len=0x25)

MCU descriptor entry 20: index 20, handler image 0xe8ce (runtime 0x41bc8e)
(L2 application buffer type+dynamic value, len=2; see RESPONSE_EVIDENCE)

response type 20: pkt[1]=reason
→ host 0x4d2848
→ 0x8ca0b8
→ if nonzero: 0x4ca838(1)
```

### 4.3 `cmd_get_reset_flag`

```
host 0x4c7298: a0=31, a1=0, a2=0
→ name "cmd_get_reset_flag"  (18 bytes, len=0x22)

MCU descriptor entry 31: index 31, handler image 0xeacc (runtime 0x41be8c)
(L2 application buffer type+dynamic value, len=2; see RESPONSE_EVIDENCE)

response type 31: pkt[1]=reset_flag
→ host 0x4d2a04
→ 0x8ca0b9
```

> 這三條鏈的 host TX/RX 與 MCU handler 位址已 observed；dispatcher及a0/index已在L2定位；helper語義、下游wire framing與runtime仍未閉環。

---

## 5. 未解與下一步

| 缺口 | 具體問題 |
|---|---|
| MCU dispatcher | 已定位0x41c93e；待確認ROM名稱helper的精確語義與ABI。 |
| index 38 | MCU 是否用嚴格 `strcmp`？差異是別名還是版本問題？entry 38 的 handler 是 null。 |
| MCU response a0 | 已由entry.index靜態追至a0與sp+8；runtime register未觀察。 |
| transport header | `+0x04..+0x0b` 的 type/flags/seq 是否被 netlink core/其他路徑使用？`oal_recieve_user_msg` 不讀。 |
| checksum | TX/RX 是否還有長度/checksum 欄位？目前未見 |
| SDIO | kernel bridge 已定位；SDIO host controller 的實際時序與 MCU dispatcher已L2定位，wire framing仍待追蹤 |

下一步應優先：

1. dispatcher已由custom ISA解碼定位；舊scanner覆蓋紀錄如下，不能取代新證據：工具已用 `auipc+addi+lw` 正例與錯範圍反例驗證；對 MCU 的 225,740 條指令做 AUIPC+ADDI、AUIPC+LW、LUI+ADDI、LUI+LW、ADD 掃描，字串範圍仍是 **0 個命中**。這是「這些簡單位址形成方式沒命中」的負面結果，**不是**「沒有 parser」的證明。
2. 從 MCU 的 `cmd_id:%d cmd:%s result:%d` 日誌反推 parser。
3. 用 host 的 `0x4d39dc`/`0x4d37b0` 交叉驗證 transport header 欄位。

目前不需要 G2：`dmesg`/`iomem` 不能補 MCU dispatcher 或 netlink header 欄位。startup memory map 見 [`HI3861L_MCU_MEMMAP.md`](HI3861L_MCU_MEMMAP.md)。
