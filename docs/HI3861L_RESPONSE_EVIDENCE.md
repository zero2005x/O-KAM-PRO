# Hi3861L 回應資料流：版本、喚醒、reset flag

> 對象：BMW1 門鈴，fw `48.101.170.15`，Hi3861L RISC-V code slice
> 範圍：純本機靜態；沒有連線相機、沒有送 SDIO/netlink、沒有執行 MCU、沒有 RAM/ROM dump
> 證據等級：**L2（static + reproducible）**；runtime observed = **空**
> 分析程式：[`hi3861l_response.py`](../research/firmware/hi3861l_response.py)、[`hi3861l_isa.py`](../research/firmware/hi3861l_isa.py)
> 機器證據：[`response_evidence.json`](../research/firmware/response_evidence.json)
> 解碼樣本：[`response_samples.json`](../research/firmware/response_samples.json)
> payload schema：[`hi3861l_response_schema.json`](../research/firmware/hi3861l_response_schema.json)
> 反組譯：[`response_disassembly.asm`](../research/firmware/response_disassembly.asm)

---

## 0. 結論

### 版本查詢

`cmd_get_wifi_version` 的 descriptor entry 24：

```text
index       24        (descriptor +0)
name_ptr    0x493914  "cmd_get_wifi_version"
handler     0x41be02  -> image 0xea42
```

dispatcher 在 `0x41ca12` 用 `lbu a0,0(s2)` 載入 entry 的 **index byte**，所以 handler 入口的 `a0` 靜態為 **24**。版本 handler 把這個值存到 `sp+8`，接著建立：

```text
sp+8  = 24      (type / descriptor index)
sp+9  = 0x0a    (major 10)
sp+10 = 0x68    (minor 104)
sp+11 = 0xa6    (patch 166)
```

所以**應用層 4-byte payload** 是：

```text
18 0a 68 a6      # type=24, 10, 104, 166；len=4
```

這是 instruction-level static construction；不是實機收到的封包。**type=24 不再是推論**，它來自 dispatcher 的 index 欄位；但「完整 wire frame」仍未證，因為尚未追完下游frame組裝，且沒有runtime capture；`*(object+0x54)`只是指標欄位。

原本停在 image `0xea68` 的四個 48-bit slots 已用有來源的 Huawei `l.li` 規格解開；它們是：

```text
ea68  l.li a0, 0x493320   # module path log string
ea76  l.li a7, 0x493320   # module path log string
ea98  l.li a3, 0x493064   # "app_cmd_get_system_version"
eaa2  l.li a0, 0x4931ac   # "version:[%d.%d.%d]" format
```

它們是 logging 字串載入，不是 payload 語義；版本常數與 len=4 仍由臨近 store/`c.li` 決定。這解除了「48-bit 會改變四 byte 結論」的疑慮，但沒有把 log 字串誤當成 wire bytes。

### 喚醒 / reset

| handler | index | buffer | len | 狀態 |
|---|---:|---|---:|---|
| `cmd_get_wakeup_reason` | 20 | `[0x14, reason]` | 2 | type/len 已證；reason 值 dynamic，來源鏈大部分已解 |
| `cmd_get_reset_flag` | 31 | `[0x1f, flag_low8]` | 2 | type/len 已證；flag 值 dynamic，只存低 byte |

兩者都呼叫同一個 send wrapper `0x41b900`，再進入 `0x48d09e`。**沒有**假設 host 的預期 type 就是 MCU 已證；type 20/31 也是由 descriptor index 得來。

---

## 1. 輸入、座標、可重現性

| 輸入 | SHA-256 |
|---|---|
| `research/firmware/analysis/hi3861_code.bin` | `e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7` |
| `research/firmware/rootfs_extract/usr/bin/encoder` | `023518f571e323a16fe5d773e26e09866b4eed43f4fb0c1618d3283582ff57c5` |

```text
image offset  = code slice offset
body offset   = image + 0x140
nested offset = image + 0x3c0
runtime       = 0x40d3c0 + image offset
```

image offset **不能**線性換成壓縮 raw offset。這一輪只讀 `hi3861_code.bin` 與 encoder，沒有寫入原始 binary。

重跑：

```bash
python3 research/firmware/hi3861l_isa.py --self-test
python3 research/firmware/hi3861l_response.py
python3 -m unittest discover -s research/firmware/tests -v
```

本次輸出：

```text
version type=24 bytes=180a68a6 len=4 send=0x41b900
wakeup type=20 len=2 send=0x41b900
reset  type=31 len=2 send=0x41b900
lli slots: ['0x0041be28', '0x0041be36', '0x0041be58', '0x0041be62']
checks: all true
```

---

## 2. 48-bit ISA：來源、版本、編碼、樣本

### 2.1 來源

目標不是標準 RV32IMC：它用了 Huawei/HiSilicon HCC 的 code-size extension。這一輪沒有找到可執行、可追溯的 vendor `hcc_riscv32` objdump 在本機；因此採用了 commit-pinned 的**編碼規格**，並用目標 bytes 逐一驗證，沒有套用近似語義。

| 項目 | 值 |
|---|---|
| repository | <https://github.com/riscvarchive/riscv-code-size-reduction> |
| commit | `cf3de021544e7c7458342b7161ae03f74abfe911` |
| LLI spec path | `existing_extensions/Huawei Custom Extension/riscv_LLI_extension.rst` |
| LLI spec SHA-256 | `5d856785344d70a266d46926c92559af584af01654dd55c42176ebc63aea76e6` |
| 16-bit load/store spec SHA-256 | `a2a2b3cbbf07d0696a83945cd48226a155445dbad13c4e5b789c8e2d6203b459` |
| push/pop spec SHA-256 | `cb7f5403c1eab9f0acaae302c581c819b57d9963db24105522b4a28de2528db5` |
| OpenHarmony SoC source context | `openharmony/device_soc_hisilicon` commit `7c1e2d5b35c090009bbe195f09337701c60af032`（SDK 原始碼；此 repo 不含 HCC 工具鏈 binary；不宣稱與 target 同版） |
| 本地 decoder | [`hi3861l_isa.py`](../research/firmware/hi3861l_isa.py)，SHA-256 由 `sha256sum` 重跑記錄 |

### 2.2 l.li 編碼

規格：

```text
bits 47:16 = imm[31:0]
bits 15:12 = 0000
bits 11:7  = rd
bits 6:0   = 0011111
length     = 48 bits
```

也就是 `opcode=0x1f`、`rd` 在 bits 11:7、upper 32 bits 是 immediate。`hi3861l_isa.py` 先檢查這 6 bytes 是否符合，再交給 Capstone 解其他指令；不會把 32-bit 指令誤認成 l.li。

### 2.3 四個 slot 的逐 byte 解碼

| image | runtime | bytes | 解碼 | target string |
|---:|---:|---|---|---|
| `0xea68` | `0x41be28` | `1f0520334900` | `l.li a0, 0x493320` | `app/veepai/src/app_hi_channel_cmd.c` |
| `0xea76` | `0x41be36` | `9f0820334900` | `l.li a7, 0x493320` | 同上 |
| `0xea98` | `0x41be58` | `9f0664304900` | `l.li a3, 0x493064` | `app_cmd_get_system_version` |
| `0xeaa2` | `0x41be62` | `1f05ac314900` | `l.li a0, 0x4931ac` | `\n%-20s:%04d [%s]version:[%d.%d.%d]\n` |

驗算（第一個）：

```text
bytes little-endian = 0x00493320051f
opcode  = 0x1f
rd      = (word >> 7) & 0x1f = 10 = a0
imm     = word >> 16 = 0x00493320
```

這四個原先的「48-bit slots 未解」現在都有 exact semantics；沒有剩下未解 opcode 在版本 handler 內。

### 2.4 其他 custom 16-bit 樣本

喚醒 handler 的 `0x41bcb6`：

```text
bytes 0021  ->  c.lbu s0, 0(a0)
```

這是 Huawei 的 16-bit load-byte-unsigned，佔用 C.FLD 的 encoding；Capstone 若只看標準 C 會誤判為 `c.fld`。本地 decoder 依規格先解 custom16，因此 `s0 = zero_extend(*(a0))`，後續 `sb s0,9(sp)` 才是 reason byte 的來源。

`c.lbu` 的欄位：

```text
bits 15:13 = 001
uimm[0]    = bit12
uimm[4:3]  = bits11:10
rs1'       = bits9:7  (x8+)
uimm[2:1]  = bits6:5
rd'        = bits4:2  (x8+)
bits 1:0   = 00
```

---

## 3. 版本 handler：stack、stores、callees

### 3.1 入口與 stack frame

entry `0x41be02` / image `0xea42`：

```asm
41be02  efe23da4  jal t0, 0x3fa844        ; save helper (ROM)
41be06  37d41100  lui s0, 0x11d
41be0a  8327047c  lw a5, 0x7c0(s0)        ; 0x11d7c0 guard
41be0e  4111      c.addi sp, -0x10        ; local frame 16 bytes
41be10  2304a100  sb a0, 8(sp)            ; type/index 24
41be14  3ec6      c.swsp a5, 0xc(sp)      ; guard at sp+12
```

| 區域 | 位址 | 內容 |
|---|---|---|
| 傳入 a0 | `sp+8` | descriptor index 24 |
| type | `sp+8` | 24 |
| major | `sp+9` | 0x0a |
| minor | `sp+10` | 0x68 |
| patch | `sp+11` | 0xa6 |
| guard | `sp+12..15` | `*(0x11d7c0)` |
| frame | `sp..sp+15` | 16 bytes；save helper 可能另有 frame |

版本 handler 本身沒有 store `ra`/`s0`；它依賴 `0x3fa844` save helper。save helper 的實際 saved-register mask 在 ROM，**未證**。epilogue：

```asm
41be7e  6304f700  beq a4, a5, 8          ; guard ok -> skip fail
41be82  efa06db3  jal 0x3f61b8           ; stack_chk_fail
41be86  4101      c.addi sp, 0x10
41be88  6fe01d9e  j 0x3fa868             ; restore helper
```

### 3.2 store 與 buffer

```asm
41be16  9d67        c.lui a5, 7
41be18  9387a780    addi a5, a5, -0x7f6   ; 0x7000 - 0x7f6 = 0x680a
41be1c  a314f100    sh a5, 9(sp)          ; sp+9=0x0a, sp+10=0x68
41be24  930760fa    addi a5, zero, -0x5a  ; 0xa6
41be2e  a305f100    sb a5, 0xb(sp)        ; sp+11=0xa6
41be6c  9145        c.li a1, 4            ; len=4
41be6e  2800        c.addi4spn a0, sp, 8  ; buffer
41be70  eff01fa9    jal 0x41b900          ; send wrapper
```

buffer 的 4 bytes 是 `18 0a 68 a6`。這不是把 log 字串貼上去；log 用的 `l.li` 目標是 `.rodata`，buffer 是 stack。

### 3.3 logging 與 callee effects

版本 handler 有三個 logging 相關呼叫：

| 站點 | 目標 | 作用 | 證據等級 |
|---:|---:|---|---|
| `0x41be32` | `0x3fb794` | `strrchr(module,'/')`-like（slash 搜尋） | 行為推論；ROM 符號未證 |
| `0x41be44` | `0x3fb794` | 同一個 slash 搜尋，取 basename `a0+1` | 行為推論 |
| `0x41be68` | `0x3fa4ac` | log printf-like；fmt `0x4931ac` | 行為推論 |

實際 log 參數：

```text
a0 = format 0x4931ac
a1 = basename of module
a2 = 0x3f3 (line)
a3 = "app_cmd_get_system_version"
a4 = 10
a5 = 104
a6 = 166
```

因此 log 會出現 `version:[10.104.166]`。這與 command name `cmd_get_wifi_version` 不完全同名：handler 內部 log 說 `app_cmd_get_system_version`。這是**名稱/語義別名**的 observed mismatch；不影響 4-byte payload 的位元組，但影響用 log 反推命令名的可靠性。

Callee effects：

- `strrchr`-like 與 log 呼叫會 clobber caller-saved registers；但 entry a0 已在 `sp+8`，不受影響。
- buffer 在 current frame `sp+8..11`，logging callee 的 frame 在 `sp` 以下，不覆蓋。
- send wrapper 可能 clobber a0-a7/t0-t6；handler 只用其回傳值做 `seqz`。
- guard 在 send 後才檢查；若 send 破壞 guard，會走 `0x3f61b8`。

`seqz a0,a0` 把 send 回傳 0 變成 1。**推論**這代表成功（send 回 0 = OK），但 wrapper 的回傳極性沒有獨立證明；不要把 `seqz` 直接寫成 wire status code。

### 3.4 send wrapper 與後續鏈

`0xeab0` 的 callee 是 `0x41b900` / image `0xe540`，不是 `0x48d09e` 本身：

```asm
41b900  efe25df4  jal t0, 0x3fa844     ; save helper
41b904  ef10a779  jal 0x48d09e         ; payload send
41b908  6fe01df6  j 0x3fa868           ; restore helper
```

`0x48d09e` 的 slice：

```asm
48d0ae  01c9        c.beqz a0, 0x10
48d0b0  9387f5ff    addi a5, a1, -1
48d0b4  1307b05d    addi a4, zero, 0x5db
48d0ba  637ff700    bgeu a4, a5, 0x1e    ; 接受 1 <= len <= 0x5dc（依比較推論）
48d0de  ef501d88    jal 0x46295e         ; allocation-like
48d0f0  ef606fdd    jal 0x4836c6         ; object setup-like
48d0fc  efe066f2    jal 0x3fb822         ; copy-like，dest=*(object+0x54)
48d14e  ef00702d    jal 0x48dc24         ; downstream send/queue-like
```

`0x48d0fc` 的參數是：

```text
a0 = *(object+0x54)
a1 = len
a2 = original buffer
a3 = len
```

這與「把payload交給由 `*(object+0x54)` 載入的目的指標」一致，但 callee 的精確 symbol/ABI 未證；不要直接把它寫成 `memcpy`。`lw`讀取的是位於object+0x54的指標；這不能推出payload內嵌偏移、headroom或任何prefix長度。因此：

> handler 的 4-byte application payload 是 observed/derived；  
> **完整 4-byte wire frame 不是 observed**。完整frame組裝與on-wire位置仍待追蹤。

`0x48dc24` 之後還有多層 function pointer/queue 行為，未在本輪完全還原；只列為 downstream send/queue-like，不宣稱 SDIO 時序。

---

## 4. 喚醒 handler

entry `0x41bc8e` / image `0xe8ce`。

### 4.1 路徑

```asm
41bca0  ef507039  jal 0x421836          ; get reason code (image 0x14476)
41bca4  7d15      c.addi a0, -1
41bca6  b947      c.li a5, 0xe
41bca8  0144      c.li s0, 0
41bcaa  63e7a700  bltu a5, a0, 0xe      ; accept only code-1 <= 14
41bcae  9f07302f4900 l.li a5, 0x492f30  ; reason table
41bcb4  3e95      c.add a0, a5
41bcb6  0021      c.lbu s0, 0(a0)       ; reason = table[code-1]
```

- `0x421836` 的回傳碼經 `-1` 後只在 `<= 14` 時查表；否則是 `s0=0`。
- `c.lbu` 的 semantic 已由 Huawei 16-bit 規格確認；reason 是 table byte。
- 後面 `0x424ae4` 的呼叫與 `s0 -= 10` 是 post-lookup adjustment；其映像內callee的回傳碼意義未完全解。

### 4.2 回應

```asm
41bd08  8945        c.li a1, 2
41bd0a  2800        c.addi4spn a0, sp, 8
41bd0c  23043101    sb s3, 8(sp)        ; index 20
41bd10  a3048100    sb s0, 9(sp)        ; reason
41bd14  eff0dfbe    jal 0x41b900        ; send wrapper
```

application payload：`14 <reason>`，len=2。`reason` 值 dynamic；目前不能從靜態 bytes 給出固定值。

---

## 5. reset flag handler

entry `0x41be8c` / image `0xeacc`。

```asm
41bea0  ef602059  jal 0x422432        ; get flag into sp+4 (image 0x15072)
41bea4  0547      c.li a4, 1
41bea8  6310e502  bne a0, a4, 0x20    ; only status==1 reaches send
41beac  0145      c.li a0, 0
41beae  ef602010  jal 0x421fb0        ; additional call (semantics unproven)
41beb2  9247      c.lwsp a5, 4(sp)    ; flag
41beb4  8945      c.li a1, 2
41beb6  2800      c.addi4spn a0, sp, 8
41beb8  a304f100  sb a5, 9(sp)        ; low byte of flag
41bebc  23049100  sb s1, 8(sp)        ; index 31
41bec0  eff01fa4  jal 0x41b900        ; send wrapper
```

application payload：`1f <flag_low8>`，len=2。

- 只有 `0x422432` 回傳 1 才走 send 路徑；其他值直接 return 0。
- flag 是 32-bit load，但 `sb` 只存 low byte；host 端 schema 只能收 u8。這是 observed truncation，不是推論。
- `0x421fb0` 的用途未證；不要把它當成 flag 的唯一來源。

---

## 6. 三個回應的 type 來源

這一節是 C 與 B 的接點。

dispatcher `0x41ca12`：

```asm
41ca0e  83278900  lw a5, 8(s2)    ; handler
41ca12  03450900  lbu a0, 0(s2)   ; index byte
41ca16  8297      c.jalr a5
```

descriptor layout（已由 B 修正）：

```text
{u32 index; u32 name_ptr; u32 handler_ptr}
```

因此：

| command | descriptor | a0 | handler | handler 內 store |
|---|---:|---:|---:|---|
| `cmd_get_wifi_version` | 24 | 24 | `0x41be02` | `sb a0,8(sp)` at `0x41be10` |
| `cmd_get_wakeup_reason` | 20 | 20 | `0x41bc8e` | `sb s3,8(sp)` at `0x41bd0c` |
| `cmd_get_reset_flag` | 31 | 31 | `0x41be8c` | `sb s1,8(sp)` at `0x41bebc` |

所以 type 24/20/31 不是「host 期待」倒推，而是 descriptor index 的 instruction-level 結果。仍有兩個限制：

1. 沒有 runtime register snapshot；a0 是 static data-flow。
2. send path的+0x54是指標欄位，不能當作prefix長度；application payload 與 wire frame 要分開。

---

## 7. 分層證據

### 7.1 observed bytes（image bytes / constants）

- `1f0520334900`、`9f0820334900`、`9f0664304900`、`1f05ac314900` 四個 l.li slots。
- `2947` / `93078006` / `1308600a`：0x0a / 0x68 / 0xa6。
- `a314f100`（sh 0x680a,9(sp)）、`a305f100`（sb 0xa6,11(sp)）、`2304a100`（sb a0,8(sp)）。
- `9145`（len=4）、`2800`（a0=sp+8）、`eff01fa9`（jal 0x41b900）。
- 喚醒 `8945`（len=2）、`23043101`/`a3048100`（buffer stores）。
- reset `8945`、`a304f100`/`23049100`。
- 以上都是 code slice 的 raw bytes；不是 runtime capture。

### 7.2 decoded semantics（instruction-level）

- l.li 的 rd/imm 與 target string。
- 版本 buffer `[24,10,104,166]`；len 4；send wrapper `0x41b900`。
- 喚醒 `[20, reason]`；len 2。
- reset `[31, flag_low8]`；len 2。
- send wrapper → `0x48d09e`；0x48d09e 的 bounds/copy-like/0x48dc24。

### 7.3 inferred protocol（host expectation，非 live）

- host RX callback 把 `packet[0]` 當 response type；type 24 handler 把 `packet[1..3]` 當 major/minor/patch，格式化 `%d.%d.%d`。
- type 20 的 `packet[1]` 當 wakeup reason。
- type 31 的 `packet[1]` 當 reset flag。
- 這些是 host 端靜態 parser 的 expectation；不是實機封包。

### 7.4 runtime observed

**空。** 本輪沒有：
- 連線相機；
- 送任何 CGI/P2P/SDIO；
- 讀 MCU RAM/ROM；
- 執行 Frida/OpenOCD/JTAG；
- 取得 netlink/SDIO trace。

因此不能寫「MCU 回傳 `18 0a 68 a6`」；只能寫「在目前 static model 下，handler 會把這 4 bytes 交給 send wrapper」。

---

## 8. Payload schema 與 samples

### 8.1 schema

[`hi3861l_response_schema.json`](../research/firmware/hi3861l_response_schema.json) 是 decoded application payload 的 JSON Schema，不是完整 wire schema。它明確標示：

```json
"x-common": {
  "wire_caveat": "The send path copies the application buffer into an object at +0x54 ... This schema covers the 2/4 application bytes, not a full transport frame."
}
```

三個 variants：

| variant | type | len | 必要欄位 |
|---|---:|---:|---|
| `wifi_version` | 24 | 4 | major/minor/patch |
| `wakeup_reason` | 20 | 2 | reason (u8) |
| `reset_flag` | 31 | 2 | reset_flag (u8) |

版本 variant 的 `const` 是 target-specific observed constants（10/104/166），不是通用 Hi3861L 規格。

### 8.2 samples

[`response_samples.json`](../research/firmware/response_samples.json) 內：

```json
{
  "id": "wifi_version_24",
  "application_bytes_hex": "180a68a6",
  "length": 4,
  "complete_wire_frame": false
}
```

喚醒/reset 的 sample 只給 prefix `14`/`1f` 與 dynamic `null`，避免捏造 reason/flag 值。

### 8.3 必要回歸測試

[`tests/test_hi3861l_response.py`](../research/firmware/tests/test_hi3861l_response.py)：

- 四個 l.li slot 的 bytes/rd/imm；
- `c.lbu` 欄位；
- version buffer 4 bytes / len 4 / send target；
- wakeup/reset type/len/send target；
- dispatcher 的 a0=index、entry24、index38 null；
- 兩個 analyzer 的正常 exit 0 與 `--force-check-failure` 非零；
- 原始 code/encoder SHA 不變。

2026-10-25驗收後27 tests全過；包含指令mutation、push欄位與compressed branch回歸。

---

## 9. 未解與下一個 artifact

| 缺口 | 影響 | 下一步 |
|---|---|---|
| 沒有 RAM dump | 表 alias 與 a0 仍是靜態推導 | 取 `0x0dfe90` 長度 `0x2e8`（前後各 0x10） |
| 沒有 runtime trace | a0/a1/a2 不是實機觀察 | 在 `0x41ca16` / `0x41be02` 取 register snapshot |
| ROM helper identity | `0x3fb72e`/`0x3fb74c`/`0x3fa4ac` 等 symbol 未證 | 取 ROM `0x3b8000..0x400000` 的具體片段（見下） |
| send prefix | 完整 wire frame 未證 | 取 `0x48d09e` object layout 或 runtime send buffer |
| wakeup reason mapping | reason 值 dynamic；0x421836 回傳碼意義未全解 | 取 `0x421836` 回傳與 `0x492f30` table 的 runtime 值 |
| reset flag source | flag 值 dynamic；0x422432 的 status 意義未全解 | 取 `0x422432` 回傳與 sp+4 |
| index38 名稱差異原因 | 只知 parser/null 行為，不知版本/別名原因 | 需要 host/MCU 版本對應或 vendor source |

### 最小 ROM 採集提案（本輪不執行）

| 位址 | 長度 | 目的 |
|---|---:|---|
| `0x3fa844` | 64 | save helper 的 saved-register mask |
| `0x3fa868` | 64 | restore helper |
| `0x3fb72e` | 64 | dispatcher 的 length-like helper |
| `0x3fb74c` | 64 | dispatcher 的 bounded compare-like helper |
| `0x3fb794` | 64 | 版本 log 的 slash 搜尋 helper |
| `0x3fa4ac` | 64 | log helper ABI |

這些只是提案；沒有它們，本文件仍保留 L2 結論與明確邊界。

---

## 10. 產物

| 檔案 | 內容 |
|---|---|
| [`hi3861l_response.py`](../research/firmware/hi3861l_response.py) | 可重跑：三個 handler、l.li/16-bit decode、stack stores、send chain、JSON/asm |
| [`hi3861l_isa.py`](../research/firmware/hi3861l_isa.py) | Huawei extension decoder + regression vectors |
| [`response_evidence.json`](../research/firmware/response_evidence.json) | 完整機器證據、layers、checks、limitations |
| [`response_samples.json`](../research/firmware/response_samples.json) | 解碼樣本 |
| [`hi3861l_response_schema.json`](../research/firmware/hi3861l_response_schema.json) | machine-readable payload schema |
| [`response_disassembly.asm`](../research/firmware/response_disassembly.asm) | 最小反組譯（含 48-bit 註解） |
| [`tests/test_hi3861l_response.py`](../research/firmware/tests/test_hi3861l_response.py) | 回歸測試 |

### 與舊文件的差異

- [`HI3861L_PROTOCOL.md`](HI3861L_PROTOCOL.md) §4.1 的 type 24 仍是「inferred」；本文件將其列為descriptor-index的L2靜態資料流（helper ABI假設見下），但**不是** runtime observed。
- [`HI3861L_MCU_MEMMAP.md`](HI3861L_MCU_MEMMAP.md) §9 的「dispatcher a0/type 未定位」已由 [`HI3861L_DISPATCHER.md`](HI3861L_DISPATCHER.md) 補上；其 descriptor 起點需用 0x4a0930 修正。
- 舊文件中的「MCU response (host-observed)」若指沒有 capture 的段落，應降級為 host static expectation；本文件沒有把它寫成 live capture。


## 2026-10-25 驗收更正與假設

- +0x54是pointer field；撤回84-byte prefix推論。完整wire frame仍未證。
- 0x421836（image0x14476）、0x422432（image0x15072）、0x424ae4（image0x17724）
  都在本code slice；其語義未解不等於它們在ROM。下一輪優先做這些本機函式。
- ROM save/restore co-routine、length/compare、logging helper的精確實作未取得。
  本輪L2資料流依賴它們遵循推定的compiler ABI、保留callee-saved及傳入參數，
  logging不覆寫caller-owned stack buffer。這是明列的假設，並非已反組譯ROM。
- 以instruction bytes支持buffer位置/常數/len及handler call；新增mutation測試
  會拒絕改變store寬度、len或entry欄位後仍輸出原結論的行為。
- 歷史19項測試數與22個blocks已由本輪結果更新；驗收與接手任務見
  [HI3861L_ACCEPTANCE_2026-10-25](HI3861L_ACCEPTANCE_2026-10-25.md)。

## 2026-10-25 send-object 追加（不改變版本 bytes）

本輪把 handler 之後的 object/queue 再往下一層，細節見
[HI3861L_SEND_OBJECT.md](HI3861L_SEND_OBJECT.md)、
`send_object_evidence.json`、`helper_evidence.json`。

要保留的三個修正：

1. `*(object+0x54)` 是 copy 的 payload 目的指標；`0x54` 是欄位 offset，不是 84-byte prefix。
2. allocator 明確加 `0x40` headroom；`0x48d12a` 把 `object+0x54` 從 payload pointer 改成 `payload - G` 的 header pointer。`G` 由 `0xe0be0` 讀取，靜態 image byte 為 `0x40`。
3. `0x48d436` 在 header pointer 寫 4-byte 本地 header；version len4 為 `10 1e 40 00`，payload 在 header + `G`。這是 pending queue header，不是已證 on-wire frame。

`0x48dc24` 只有在 `status == 5 && *(u8*)0xebcfc != 0` 時走 queue path：`0x48d436` header、`0x48d31a` append `0xeb2b0`、`0x48e092` give `0xec7ec`。其他情況走 `0xeb250 -> 0xe0bbc +0x10 = 0x48ce78` 的 completion/free-like callback。`object+0x0c`=L+G、`node+4`=align_up(L+G,32)；consumer仍未解；沒有完整 wire frame。
