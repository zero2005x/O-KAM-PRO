# Hi3861L Kernel Bridge：`hichannel.ko` 的 netlink ↔ HCC/SDIO

> 對象：BMW1 門鈴，fw `48.101.170.15`
> 範圍：純本機靜態分析；沒有連線裝置、沒有送 netlink/CGI/P2P/SDIO 命令。
> 檔案：`research/firmware/rootfs_extract/lib/modules/3.10.14-Archon/hichannel.ko`（原廠模組未納入公開版）
> 重現：[`hichannel_static.py`](../research/firmware/hichannel_static.py) → [`hichannel_static.json`](../research/firmware/hichannel_static.json)

---

## 0. 身分與結論

| 項目 | 值 |
|---|---|
| 大小 | 110,149 bytes |
| SHA-256 | `49b0351904c6eb469652f28e7b96384a3dbbdca99d412aa9090d7bf7e9ef8441` |
| ELF | 32-bit LSB **ET_REL**、MIPS32、not stripped |
| `.text` | file `0x60..0xc430`，size `0xc3d0` |
| 符號 | `oal_netlink_init`、`oal_recieve_user_msg`、`oal_send_user_msg`、`hcc_tx_data_adapt`、`oal_sdio_transfer_list`、`oal_sdio_send_msg` 等 |

**已證實的橋接方向**：

```
encoder (userspace)
  → netlink (protocol 28)
  → hichannel.ko: oal_recieve_user_msg
  → hcc_tx_data_adapt: 加 64-byte HCC header
  → hcc_host_proc_tx_queue / oal_sdio_transfer_list
  → SDIO

SDIO
  → hcc_adapt_rx_data_process: 拆 64-byte HCC header
  → oal_send_user_msg: netlink type 28
  → encoder RX thread / callback
```

**未證實**：HCC 64-byte header 的全部欄位、SDIO 之後的 MCU descriptor dispatcher、MCU 端驗證。MCU descriptor table 與 handler 已定位，但執行鏈未閉環。**不要**把「host 有 netlink」當成「MCU 直接收到 netlink」。

---

## 1. ELF 與符號（ET_REL 的座標）

`hichannel.ko` 是 **ET_REL**，不是載入後的執行檔：

- `.text` 的 `st_value`／section offset 從 0 開始；本文件的 `0x1a50` 是 **.text section offset**，不是 runtime vaddr。
- 呼叫與資料引用需看 `.rel.text` / `.rel.data`；不能套 `encoder` 的 `+0x410000`。
- `.text` 檔案位置 = `0x60 + section_offset`。

關鍵函式（section offset）：

| 函式 | offset | 角色 |
|---|---:|---|
| `oal_recieve_user_msg` | `0x1480` | netlink input callback（user→kernel） |
| `oal_send_user_msg` | `0x174c` | kernel→user netlink unicast |
| `oal_netlink_init` | `0x1a50` | 建立 netlink socket、註冊 callback |
| `oal_netlink_deinit` | `0x1c00` | 拆除 |
| `hcc_tx_data_adapt` | `0x6624` | 加 64-byte HCC header、排 TX |
| `hcc_tx_hcc_hdr_init` | `0x6574` | HCC header 前 4 bytes 的同型初始化函式（此路徑是否呼叫未證） |
| `hcc_host_proc_tx_queue` | `0x263c` | TX queue → SDIO transfer |
| `oal_sdio_transfer_list` | `0x965c` | SDIO scatter-gather transfer |
| `oal_sdio_send_msg` | `0x8090` | SDIO doorbell（`sdio_writel`） |
| `hcc_adapt_rx_data_process` | `0x5da4` | SDIO RX → HCC header 解析 → netlink |
| `hcc_send_descr_control_data` | `0x23b4` | control descriptor 路徑 |

---

## 2. Netlink 註冊：protocol 28，callback 是 `oal_recieve_user_msg`

`oal_netlink_init`（0x1a50）的 relocation：

```text
0x1a70/0x1a80  init_net
0x1a74/0x1a88  __this_module
0x1a7c/0x1a8c  __netlink_kernel_create
0x1a78/0x1a94  .data + 0xf0        ; netlink_kernel_cfg
```

組譯（節錄）：

```asm
lui  a0, %hi(init_net)
lui  a2, %hi(__this_module)
lui  v0, %hi(__netlink_kernel_create)
addiu a1, zero, 0x1c          ; 28
addiu a3, ..., 0xf0           ; cfg = .data + 0xf0
jalr v0
```

- **protocol/unit = 28**（`0x1c`）。
- cfg 的 `input` 在 `.data + 0xf8`，內容是 **`0x1480` = `oal_recieve_user_msg`**（`.rel.data` 的 `R_MIPS_32 .text` + 0x1480）。
- `__netlink_kernel_create` 的回傳存在 `g_netlink_user`（`.bss + 0x10`）。

所以：**userspace `socket(16,3,28)` 對上 kernel 的 netlink unit 28；input callback 是 `oal_recieve_user_msg`。**

---

## 3. User → kernel：16-byte header 的實際處理

`oal_recieve_user_msg`（0x1480）讀 `skb`：

```text
skb->len  at +0x50
skb->data at +0xa4
```

流程：

1. `skb->len < 0x11` → 丟棄。
2. `data[0]` 是 u32 total length。
3. `payload_len = data[0] - 0x10`；若 `payload_len >= 0x5dd` → 丟棄。
4. `data[0xc]` 是 u32 **pid**；寫入 `g_netlink_user + 4`（`sw a0,0x14(.bss)`）。
5. `oal_netbuf_alloc(payload_len)`，`memcpy_s(new_skb->data, payload_len, data + 0x10, payload_len)`。
6. 呼叫 `hcc_tx_data_adapt(new_skb, payload_len < 0x181, 1)`。

**實際讀取的欄位**：

| offset | 用途 | 證據 |
|---:|---|---|
| `+0x00` | u32 total length；只用來算 `payload_len = len-0x10` | `0x14bc`, `0x14c4` |
| `+0x04..+0x0b` | **沒有讀取** | 0x1480–0x1660 無 load |
| `+0x0c` | u32 pid（0x44c） | `0x14c0`, `0x14d0` |
| `+0x10` | ASCII name + args | `0x1590` memcpy |

所以：

- 不是「kernel 解析 type/flags/seq」；這個 callback 只看長度與 pid。
- userspace 的 `+0x04..+0x0b` 未初始化，在此路徑**沒有被使用**（不等於其他 kernel 路徑不用）。
- 16-byte header 在 kernel 被 **strip**，ASCII payload 原樣進入 HCC TX。

---

## 4. Kernel → user：`oal_send_user_msg`

`oal_send_user_msg`（0x174c）：

```text
if (!data || !len || len >= 0x5dd) error;
alloc_skb((len + 0x13) & ~3);       ; 16-byte nlmsghdr + payload + 4-byte align
hdr = __nlmsg_put(skb, 0, 0, 0x1c, len, 0);
if (!hdr) error;
memcpy_s(hdr + 0x10, *(u32 *)hdr - 0x10, data, len);
netlink_unicast(g_netlink_user, skb, pid, 0x40);
```

relocation 證據：

```text
0x179c/0x17b0  __alloc_skb
0x17e4/0x17fc  __nlmsg_put
0x1818/0x1820  memcpy_s
0x1838/0x1840  netlink_unicast
```

- `__nlmsg_put` 的 `type` 是 **`0x1c` = 28**（不是 0x44c）。
- `memcpy_s` 的目的地是 **`__nlmsg_put` 回傳指標 + 0x10`**，不是 `skb->data`；`len` 是 payload，`*(u32 *)hdr - 0x10` 是 header 後的容量。
- `netlink_unicast` 的 pid 來自 `g_netlink_user+4`，即 user→kernel 的 `data[0xc]`。
- `(len + 0x13) & ~3`：16-byte header + len + 最多 3 bytes padding；**4-byte 對齊**。
- 沒有觀察到 application checksum。

---

## 5. HCC TX：64-byte header

`hcc_tx_data_adapt`（0x6624）：

1. 檢查 `skb` 至少有 0x40 bytes 空間（資料欄位 offset `0xa0`/`0xa4`；兩者精確 tail/data 命名待確認）；不足則丟棄/記錄。
2. `skb_push(skb, 0x40)`（`skb_push` reloc 在 0x6708，`a1=0x40`）。
3. `hcc_host_get_handler()` 取得 handler table；`hcc_structure_conversion` 建立 descriptor。
4. **直接寫入** header 前 4 bytes（b0..b3）；`hcc_tx_hcc_hdr_init`（0x6574）是同型初始化函式，但此路徑沒有直接 `jal` 到它，是否內聯/其他 callback 尚未證。
5. 呼叫 `hcc_sched_transfer`（0x6830 / 0x68dc）。

`hcc_tx_data_adapt` 對 header 的寫入（節錄；與 `hcc_tx_hcc_hdr_init` 同型）：

```asm
; a0 = descriptor/handler struct, a1 = info
lw   v1, 4(a0)          ; end/tail field at +4
lw   v0, (a0)           ; buffer/data field at +0
addiu a0, v1, -0x40     ; payload_len
...
sb   b0, 0(v0)          ; type/queue bits
sb   b1, 1(v0)          ; header-length bits
sb   b2, 2(v0)          ; payload length low nibble
sb   b3, 3(v0)          ; payload length high byte
```

由 RX parser 反推的欄位（見 §7）：

| byte | 欄位 | 公式 |
|---:|---|---|
| `b0` | type / queue | `(b0 >> 4) & 7`；type 1 = user command、2 = control/其他、0 = WLAN data |
| `b1` | header length | `0x40 + ((b1 >> 5) & 3)` → 0x40..0x43 |
| `b2` | payload length low | `(b2 >> 4)`（4 bits） |
| `b3` | payload length high | `b3 << 4`（8 bits） |

`payload_len = (b2 >> 4) | (b3 << 4)`，12-bit，最大 0xfff。

- 其餘 60 bytes 的完整語義尚未還原；`hcc_tx_hcc_hdr_init` 有寫入 queue/長度/其他 bits。
- **沒有觀察到 checksum**；長度是 12-bit，超過由外層 `len < 0x5dd` 限制。

---

## 6. SDIO TX：queue → transfer list → doorbell

- `hcc_tx_data_adapt` → `hcc_sched_transfer` → TX thread / `hcc_host_proc_tx_queue`（0x263c）。
- `hcc_host_proc_tx_queue` 在 0x30a8 呼叫 **`oal_sdio_transfer_list`**（0x965c）。
- `oal_sdio_transfer_list` 對多個 buffer 走 `oal_sdio_tranfer_sglist_memory`（0x945c）。
- `oal_sdio_send_msg`（0x8090）不是資料傳輸，是 **doorbell**：

```asm
sdio_claim_host(func);
sdio_writel(func, 1 << queue, 0x24, &err);
sdio_release_host(func);
```

- 0x24 是 SDIO function 的 doorbell/queue register；`1 << queue` 表示通知哪個 TX queue。
- 真正的 header+payload 由 transfer list 寫入 SDIO；`oal_sdio_send_msg` 只負責喚醒。

---

## 7. SDIO RX：HCC header 解析 → netlink

`hcc_adapt_rx_data_process`（0x5da4）：

```text
data = skb->data
type = (data[0] >> 4) & 7
if (type >= 3) drop;
header_len = 0x40 + ((data[1] >> 5) & 3);
payload_len = (data[2] >> 4) | (data[3] << 4);
...
if (type == 1)
    oal_send_user_msg(data + header_len, payload_len);
```

> 注意：這裡的 **HCC type**（0/1/2）是 SDIO header 的 type，和 host RX 的 **response type 0..57** 是不同命名空間；不要混用。
- `type` 1 → user command（送 netlink，`oal_send_user_msg`）。
- `type` 2 → 另一條路徑（0x5fe0；control/其他，尚未完全還原）。
- `type` 0 → WLAN data 路徑（`wal_rx_data_proc` 0x0f0c，之後 kfree）；不是「丟棄」。
- 0x5f34 是 `oal_send_user_msg` 呼叫點；`a0 = skb->data`（已 advance 到 payload），`a1 = payload_len`。
- 這個 parser 只讀 header 前 4 bytes 的 type/length；其餘 60 bytes 不影響此路徑。
- `oal_send_user_msg` 再建立 **netlink type 28** 的訊息，送到 `g_netlink_user+4` 的 pid。

---

## 8. Control 路徑

`hcc_send_descr_control_data`（0x23b4）：

- `hcc_tx_assem_descr_get` 取得 descriptor；
- 把 4-byte control value 寫到 descriptor +0；
- 把 `data`/`len` 複製到 descriptor +4；
- `oal_sdio_transfer_list` 送出；
- `hcc_tx_assem_descr_put` 回收。

這與 user data 的 64-byte HCC header 不同；control 路徑的 descriptor 前 4 bytes 是 control value。

---

## 9. 版本查詢的端到端（含 MCU 斷點）

```
encoder 0x4c7110 (cmd 24, a1=a2=0)
  → hi_channel_send_dev_msg: "cmd_get_wifi_version" (20 bytes)
  → netlink TX: +0 len=0x24, +0xc pid=0x44c, +0x10 name
  → hichannel.ko oal_recieve_user_msg:
        len>=0x11, payload_len=20<0x5dd, pid=0x44c
        copy name to skb
  → hcc_tx_data_adapt:
        skb_push(0x40), HCC header type/len, queue
  → hcc_host_proc_tx_queue / oal_sdio_transfer_list → SDIO

  MCU descriptor table image 0x93574 (runtime 0x4a0934):
        entry 24: cmd_get_wifi_version, mcu_id 25,
                  handler runtime 0x41be02 (image 0xea42)
  MCU handler hardcodes version 10.104.166 and prepares 4 bytes
        [a0][0x0a][0x68][0xa6]; a0/type is inferred 24, not directly observed.
        The dispatcher call that supplies a0 is NOT LOCATED.

  SDIO RX → hcc_adapt_rx_data_process:
        HCC type=1; application payload starts with response type 24,
        then {major,minor,patch} (host expects at least 4 bytes;
        actual MCU payload length unproven)
  → oal_send_user_msg:
        netlink type 28, application payload >=4 bytes, unicast to pid 0x44c
  → encoder RX thread: recvfrom, strip 0x10
  → callback 0x4d2598: type 24 → 0x4d290c
  → "%d.%d.%d" at 0x9647ec; strcmp/strcpy to scm_version
```

**已證實**：encoder→kernel→HCC→SDIO、SDIO→HCC→netlink→encoder，以及 MCU descriptor entry 24 → handler image `0xea42`。
**未證實**：索引 descriptor table 的 dispatcher、handler 的 a0/type 參數、index 38 的匹配語義。

---

## 10. 對七個問題的回答

1. **是否註冊 netlink protocol 28？** 是。`__netlink_kernel_create(&init_net, 28, &__this_module, &cfg)`；callback `oal_recieve_user_msg`（0x1480）。
2. **userspace 16-byte header 如何處理？** `oal_recieve_user_msg` 讀 `+0x0` 長度、`+0xc` pid；strip `0x10`；`+0x4..+0xb` 未讀。
3. **type/flags/seq/pid、長度有哪些讀取？** 只讀 length、pid；type/flags/seq 沒有讀取。長度檢查 `>=0x11`、`payload_len<0x5dd`。
4. **ASCII 名稱與 args 是否原樣傳遞？** 是；kernel 只加 64-byte HCC header，沒有名稱轉換。`hcc_tx_data_adapt` 只 prepend header。
5. **HCC/SDIO 新增哪些 header/長度/對齊/校驗？** 64-byte HCC header（type/b1 header len/b2-b3 payload len）；SDIO transfer list；netlink outbound 4-byte 對齊；**沒有觀察到 checksum**。
6. **RX 如何拆包？** 64-byte HCC header → type 1 → `data+header_len`、`payload_len` → `oal_send_user_msg` → netlink type 28。
7. **哪些在 module 之外？** SDIO host controller 的實際匯流排時序、MCU descriptor dispatcher、MCU 端驗證；module 只到 transfer list/doorbell。

---

## 11. 重現

```bash
python3 research/firmware/hichannel_static.py
# -> research/firmware/hichannel_static.json
```

腳本只做 `readelf -h/-S/-s/-r` 的解析，不執行 module；輸出 32 sections、620 symbols、2,934 relocations、14 個關鍵 symbol / 51 筆關鍵 relocation，並驗證 `.data+0xf8` 的 netlink cfg input 是 `0x1480`（`oal_recieve_user_msg`）。

## 12. 缺口與下一步

- MCU descriptor table 與 handler 已定位（`HI3861L_STATIC_MAP.md` §4.1）；索引/呼叫該表的 dispatcher 仍未定位。
- index 38：host `cmd_3861l_check_sdio_trans` vs MCU `cmd_3861_check_sdio_trans`；MCU descriptor entry 38 的 handler 是 null；已追到的 kernel bridge **不做名稱比對**。是否為版本差異/別名仍未證。
- HCC header 其餘 60 bytes：尚未逐欄還原。
- SDIO 之後的 MCU 驗證：未見 bootloader/verify code；不能推論不驗簽。

目前不需要 G2：kernel bridge 與 host framing 已可由靜態檔案回答；G2 只能補 tag/rmem/SDIO 裝置枚舉，不能補 MCU dispatcher。

## 13. Host SDIO consumer（2026-10-26 驗收修正）

`oal_sdio_do_isr`在0xb07c呼叫`sdio_memcpy_fromio(func,buf,0x30,0x50)`。
`oal_sdio_build_rx_list`由block+0x10+i取byte，解span=byte<<5，zero/64終止，
align4/512後比對block+8。相等後仍檢查list非空；空列表return-22。
Host offset+0x100映射CPU FUN1仍是候選，不能只由同名常數當作bus mapping已證。

§6的type1 `data+header_len`描述正常strip路徑；完整控制流還有短buffer分支：
0x5e30/34只在old_len>=header_len時advance；短路徑保留data pointer，仍讀field12。
已審查片段未證payload-fit拒絕；不由此宣稱可利用漏洞。
MCU header builder0x48d436已定位，後續需核對host wrapper/header/data pointer。

詳見[host consumer](HI3861L_SDIO_HOST_CONSUMER.md)、[驗收](HI3861L_HOST_ACCEPTANCE_2026-10-26.md)。
