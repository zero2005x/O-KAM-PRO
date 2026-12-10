# Hi3861L MCU Dispatcher：從 RAM descriptor 到 handler 呼叫

> 對象：BMW1 門鈴，fw `48.101.170.15`，Hi3861L RISC-V code slice
> 範圍：純本機靜態；沒有連線相機、沒有送 SDIO/netlink、沒有執行 MCU、沒有 RAM dump
> 證據等級：**L2（static + reproducible）**；不是 L3 實機 trace
> 分析程式：[`hi3861l_dispatcher.py`](../research/firmware/hi3861l_dispatcher.py)、[`hi3861l_isa.py`](../research/firmware/hi3861l_isa.py)
> 機器證據：[`dispatcher_evidence.json`](../research/firmware/dispatcher_evidence.json)
> 最小反組譯：[`dispatcher_disassembly.asm`](../research/firmware/dispatcher_disassembly.asm)

---

## 0. 一句話結論

**找到 dispatcher 了，而且同一條靜態路徑已連起「RAM 表基址 → entry 取用 → 名稱比對 → handler load → `c.jalr` → a0」。**

但有一個重要的座標修正：command descriptor 表真正起點是 **flash `0x4a0930` / RAM `0xdfe90`**，不是 `0x4a0934`；每筆是：

```text
{u32 index; u32 name_ptr; u32 handler_ptr}   // 12 bytes
```

因此 handler 收到的 `a0` 是 **entry 的 index**（版本查詢為 24），不是舊文件所稱的 `mcu_id`（25）。「`mcu_id = index + 1`」是欄位起點晚 4 bytes 造成的 off-by-one 讀法；那些值其實是下一筆的 index。

靜態觀察到的 key result：

| 項目 | 值 |
|---|---|
| dispatcher | `app_hi_channel_handler_cmd`，entry runtime `0x41c93e` / image `0xf57e` |
| 直接呼叫者 | `0x41ad84`（`hi_channel_rx_callback` 內的 direct `jal`） |
| 表基址 | RAM `0x0dfe90`，flash source `0x4a0930` |
| 表大小 | 62 entries × 12 bytes = `0x2e8` |
| RAM 表範圍 | `0x0dfe90..0x0e0178` |
| flash 表範圍 | `0x4a0930..0x4a0c18` |
| 版本 entry 24 | `index=24`、name `cmd_get_wifi_version`、handler `0x41be02` / image `0xea42` |
| 傳給 handler 的 `a0` | `24` |
| 間接呼叫 | `0x41ca16 c.jalr a5` |

這條鏈是 instruction-level static evidence。**沒有** RAM dump 或 runtime register trace，所以仍不能說「實機執行時 a0 一定是 24」；只能說在目前 load-base 與 startup-copy 模型下，靜態資料流唯一如此。

---

## 1. 輸入與可重現性

| 輸入 | SHA-256 | 用途 |
|---|---|---|
| `research/firmware/analysis/hi3861_code.bin` | `e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7` | RISC-V code slice |
| `research/firmware/rootfs_extract/usr/bin/encoder` | `023518f571e323a16fe5d773e26e09866b4eed43f4fb0c1618d3283582ff57c5` | host 名稱表 / 交叉核對 |

```bash
python3 research/firmware/hi3861l_isa.py --self-test
python3 research/firmware/hi3861l_dispatcher.py
python3 research/firmware/hi3861l_response.py
python3 -m unittest discover -s research/firmware/tests -v
```

本次重跑：

```text
code sha256: e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7
table: 62 entries, flash 0x4a0930..0x4a0c18, RAM 0xdfe90..0xe0178
dispatcher: 93 instructions, 29 blocks, unknown=0
caller(s): ['0x0041ad84']
null handlers: [21, 25, 38, 39, 40, 43, 61]
checks: all true
```

A 的座標修正（非零 base、`gp`、copy4、失敗退出）已重跑通過；但 A 的 `mcu_id_is_host_index_plus_1` 檢查建立在**錯位的 descriptor 讀法**上。本文件不修改歷史驗收，而是把這項新發現獨立列出。

本輪沒有把舊 scanner 的 `mcu xref hits: 0` 當成排除證據。dispatcher 是從 `l.li s2,0x0dfe90` 這個 code constant、以及 log string 的實際 xref 找到的；舊 scanner 的 0 hits 只描述它自己的線性掃描配置，不能用來證明 ROM 沒有 dispatcher。

---

## 2. 座標與 startup 後稀疏 RAM 模型

### 2.1 座標

```text
image offset  = code slice offset
body offset   = image + 0x140
nested offset = image + 0x3c0
runtime       = 0x40d3c0 + image offset
```

image offset **不能**線性換算成壓縮 raw file offset；原始 `.bin` 的 LZMA payload 在 file `0x6f2428`，不是 image。

### 2.2 copy4

由 startup 的 `lw/sw` 迴圈（image `0x4e23e..0x4e268`）重跑得到：

| 欄位 | 值 |
|---|---:|
| source runtime | `0x4a0900` |
| dest runtime | `0x0dfe60` |
| size | `0x0e60` |
| end runtime | `0x0e0cc0` |
| iterations | 920 |

startup 迴圈語義是 `lw; sw; addi +4; addi +4; blt`，`lw/sw` 在尾端比較之前，故至少執行一次；這裡是靜態推算，不是執行 trace。

### 2.3 稀疏 RAM segments

| RAM range | 來源 | 狀態 |
|---|---|---|
| `0x0dfe60..0x0e0cc0` | copy4 ← image `0x4a0900..0x4a1760` | 有 bytes，靜態模型 |
| `0x0dfe90..0x0e0178` | 其中 descriptor 子區 | 有 bytes |
| `0x0e0cc0..0x0ed9a0` | BSS4 clear | 靜態模型為 zero |
| `0x11a9c0..0x11d7b4` | BSS1 clear | 靜態模型為 zero |
| `0x0dc000..0x0dc400` | BSS3 clear | 靜態模型為 zero |
| `0x0dc400..0x0dfe60` | copy3 ← image `0x49cea0..0x4a0900` | 有 bytes |

重點：

- 表在 RAM，但**表內指標仍是 flash absolute**（例如 name `0x00493914`、handler `0x0041be02`）。copy4 是逐字複製，沒有重定位。
- descriptor 的 flash source 不是 `0x4a0934`，而是 `0x4a0930`：

```text
0x4a0900 + (0x0dfe90 - 0x0dfe60) = 0x4a0930
```

- `0x0dfe90` 在 copy4 範圍內；整個 62×12 表都在 copy4 內，尾端 `0x0e0178` 仍小於 copy4 end `0x0e0cc0`。

**這是靜態推導，不是 RAM dump。** 這一輪沒有讀實機 RAM；若需升級為 runtime observed，最小樣本見 §10。

---

## 3. Descriptor 表：真正的 layout

### 3.1 開頭 bytes

flash `0x4a0930` 起：

```text
4a0930: 00 00 00 00  64 37 49 00  0c b9 41 00
4a093c: 01 00 00 00  70 37 49 00  e6 c1 41 00
4a0948: 02 00 00 00  7c 37 49 00  54 ae 41 00
```

以第一筆為例：

```text
entry 0:
  +0 0x00000000  index = 0
  +4 0x00493764  name_ptr -> "cmd_get_mac"
  +8 0x0041b90c  handler_ptr
```

這不是 `{name,handler,mcu_id}`。若從 `0x4a0934` 讀：

```text
0x00493764  "cmd_get_mac"
0x0041b90c  handler
0x00000001  next entry's index  <- 被舊 parser 當成 mcu_id=1
```

所以舊表的「前 61 筆 id=index+1」不是另一個欄位，而是**下一筆的 index**。最後一筆舊讀法的 `id=0` 是 `0x4a0c18` 的四個 zero padding bytes，已經在真正的表範圍之外。

有人可以把同一段 bytes 重新切成本文件所稱的舊 layout（`{name,handler,next_index}`，起點 `0x4a0934`）。但這樣切的話，dispatcher 的 `base=0xdfe90` 就必須被解釋成「entry-4」，而 `lbu a0,0(s2)` 會讀到**前一筆的 last field**，不是任何 entry 的欄位；`lw a5,8(s2)` 也會從舊 entry 的 +4（handler）讀，而不是舊 layout 的 +8（id）。新 layout 的 `+0/+4/+8` 與 code 的 index/name/handler 存取完全對齊，且 62 筆的 index 剛好是 0..61。因此本文件採新 layout；舊 layout 只能當成 byte-shift 的替代讀法，不是 dispatcher 實際使用的結構。

### 3.2 幾何

| 項目 | 舊讀法 | 新讀法 |
|---|---|---|
| flash 起點 | `0x4a0934` | **`0x4a0930`** |
| flash 終點（exclusive） | `0x4a0c1c` | **`0x4a0c18`** |
| RAM 起點 | `0x0dfe94` | **`0x0dfe90`** |
| RAM 終點（exclusive） | `0x0e017c` | **`0x0e0178`** |
| 每筆欄位 | name, handler, next-index | **index, name, handler** |
| entry 24 的 a0 | 若拿第三欄會是 25 | **24** |

### 3.3 關鍵 entries

| index | flash | RAM | name | handler runtime | image | a0 to handler |
|---:|---:|---:|---|---:|---:|---:|
| 0 | `0x4a0930` | `0x0dfe90` | `cmd_get_mac` | `0x41b90c` | `0xe54c` | 0 |
| 20 | `0x4a0a20` | `0x0dff80` | `cmd_get_wakeup_reason` | `0x41bc8e` | `0xe8ce` | 20 |
| 24 | `0x4a0a50` | `0x0dffb0` | `cmd_get_wifi_version` | `0x41be02` | `0xea42` | 24 |
| 31 | `0x4a0aa4` | `0x0e0004` | `cmd_get_reset_flag` | `0x41be8c` | `0xeacc` | 31 |
| 38 | `0x4a0af8` | `0x0e0058` | `cmd_3861_check_sdio_trans` | `0x0` (null) | — | 38 |
| 61 | `0x4a0c0c` | `0x0e016c` | `cmd_unknown_func` | `0x0` (null) | — | 61 |

entry 24 的 raw bytes：

```text
18 00 00 00  14 39 49 00  02 be 41 00
index=24     name_ptr      handler_ptr
```

---

## 4. Dispatcher

### 4.1 身分與呼叫者

dispatcher entry 是 `0x41c93e` / image `0xf57e`。函式內的 log 使用：

```text
0x493158  "app_hi_channel_handler_cmd"
line 0x62c
```

因此以 `app_hi_channel_handler_cmd` 稱之（名稱由 log string 推得，不是 symbol table）。

direct `jal` xref 只有一個：

```text
0x41ad84  jal 0x41c93e
```

`0x41ad84` 位於一個使用 `hi_channel_rx_callback` log tag 的函式（由 `0x492dc4` 字串推得）。這只證明呼叫點；不把整個 RX parser 的參數都算已解。

### 4.2 表基址與迴圈

最小片段（完整 93 條見 asm）：

```asm
41c942  1f0990fe0d00  l.li s2, 0x0dfe90     ; RAM descriptor base
41c948  2a8a          c.mv s4, a0           ; input string
41c94a  2e8b          c.mv s6, a1           ; input length
41c94c  0144          c.li s0, 0            ; index
41c94e  ca84          c.mv s1, s2           ; table base
41c950  930ae003      addi s5, zero, 0x3e   ; 62 entries
41c954  03254900      lw a0, 4(s2)          ; name_ptr
41c958  efe07ddd      jal 0x3fb72e          ; length-like helper
41c95c  83254900      lw a1, 4(s2)          ; name_ptr again
41c960  aa89          c.mv s3, a0           ; name length
41c962  2a86          c.mv a2, a0
41c964  5285          c.mv a0, s4           ; input
41c966  efe07dde      jal 0x3fb74c          ; compare-like helper
41c96a  19c5          c.beqz a0, 0xe        ; zero -> match -> 0x41c978
41c96c  0504          c.addi s0, 1
41c96e  3109          c.addi s2, 0xc        ; stride 12
41c970  e31254ff      bne s0, s5, -0x1c     ; loop
```

`0x3fb72e` / `0x3fb74c` 在 ROM（`0x3b8000..0x400000`），不在 code slice。因為：

- 第一個 helper 的回傳值同時被當成 compare 長度與 `input + name_len` 的偏移；
- 第二個 helper 的回傳值只被 `beqz` 當成 match/no-match；

所以可安全描述為 **length-like** 與 **bounded compare-like**，但不能把它們硬寫成某個 libc symbol。精確 identity 仍是 L1。

### 4.3 entry 取用與 handler 呼叫

match 後：

```asm
41c978  b147          c.li a5, 0xc
41c97a  b307f402      mul a5, s0, a5       ; index * 12
41c97e  a697          c.add a5, s1         ; entry = base + index*12
41c980  9c47          c.lw a5, 8(a5)       ; handler = entry+8
41c982  b9e3          c.bnez a5, 0x46      ; null -> log/return; nonzero -> call path
...
41c9c8  b30b3b41      sub s7, s6, s3       ; args_len = input_len - name_len
41c9cc  814a          c.li s5, 0
41c9ce  63846901      beq s3, s6, 8        ; no args -> a1=0
41c9d2  b30a3a01      add s5, s4, s3       ; a1 = input + name_len
...
41ca0e  83278900      lw a5, 8(s2)         ; handler_ptr
41ca12  03450900      lbu a0, 0(s2)        ; a0 = index byte
41ca16  8297          c.jalr a5            ; handler(a0, a1, a2)
```

`0x41ca12` 到 `0x41ca16` 中間沒有其他指令，`a0` 不可能被別的 load 覆蓋。這是 a0 結論的核心。

### 4.4 三個 handler 的反向使用者

對三個已知 handler 位址做窄範圍 audit（direct JAL、`l.li` absolute、aligned raw u32）：

| handler | direct JAL | `l.li` absolute | aligned raw u32 | 判定 |
|---:|---|---|---|---|
| `0x41be02` (entry 24) | 無 | 無 | `0x4a0a58`（entry24 handler field） | 只由 descriptor 指向 |
| `0x41bc8e` (entry 20) | 無 | 無 | `0x4a0a28`（entry20 handler field） | 只由 descriptor 指向 |
| `0x41be8c` (entry 31) | 無 | 無 | `0x4a0aac`（entry31 handler field） | 只由 descriptor 指向 |

這不是 whole-program xref complete：只涵蓋 direct JAL、l.li absolute、aligned raw u32。但它至少排除了「有另一個 direct call 或第二張指標表直接指向 handler」的常見替代路徑；handler 的實際呼叫來源與 descriptor 的 `c.jalr` 一致。

### 4.5 a0 究竟是什麼？


| 候選 | 判斷 | 證據 |
|---|---|---|
| host index | **是** | `lbu a0,0(s2)`；entry+0 就是 0..61 的 index |
| `mcu_id` | 否 | 新 layout 沒有 `mcu_id` 欄位；舊的 25 是下一筆 index |
| `mcu_id - 1` | 否 | 沒有 subtract；且 entry 24 直接載入 24 |
| parser 參數/指標 | 否 | a0 是 zero-extended byte load，不是 a1/a2 或 input pointer |

版本查詢的 static model：

```text
entry 24 at RAM 0x0dffb0
  +0 0x00000018  -> a0 = 24
  +4 0x00493914  -> "cmd_get_wifi_version"
  +8 0x0041be02  -> handler
input "cmd_get_wifi_version" length = 20
name length = 20
=> a1 = 0 (no args), a2 = 0, a0 = 24
=> jalr 0x41be02
```

這不是執行結果，是依 instruction 語義做的 static data-flow model。分支假設只有「entry 24 的名稱比對命中」；其他 entry 的比較是 negative。

---

## 5. 名稱比對規則與 index 38

### 5.1 比對規則

- 第一個 helper 回傳 entry name 的長度 `L`（由後續 `input + L`、`input_len - L` 推得）。
- 第二個 helper 以 `(input, name, L)` 呼叫，回傳 0 代表 match。
- 這表示比對是 **bytewise、以 entry name 長度為界**；不是 hash，也不是先查 id 再比對。
- 若 helper 是 `strncmp` 或 `memcmp`，在這條路徑上的 match/no-match 對本節結論相同；精確 libc identity 未證。
- 沒有觀察到 alias table、大小寫轉換、前綴特例或 index 38 專用分支。

### 5.2 index 38

| 欄位 | 值 |
|---|---|
| host name | `cmd_3861l_check_sdio_trans`（26 bytes） |
| MCU name | `cmd_3861_check_sdio_trans`（25 bytes） |
| 第一個差異 | offset 8：host `l` (`0x6c`) vs MCU `_` (`0x5f`) |
| descriptor index | 38 |
| handler | `0x0` (null) |

兩條可能路徑：

1. host 送 `cmd_3861l_check_sdio_trans`：在 entry 38 的 25-byte 比較中，offset 8 已不同 → 不 match；跑完 62 筆後落到 default index 61（`cmd_unknown_func`），handler 也是 null → log null、return 0。
2. host 送 MCU 的 `cmd_3861_check_sdio_trans`：entry 38 match，但 handler null → 同一個 generic null branch，log null、return 0。

因此 **index 38 不是特殊 alias 路徑**；它同時是名稱不同、handler null。名稱不同的**原因**（版本漂移、別名、host 字串没被 MCU 使用）仍是 competing hypotheses，但在此 dispatcher 的實際分支下，兩者都不會呼叫 handler。

---

## 6. 其他 null handlers

新 layout 下 null handler 共 7 筆（含 sentinel）：

| index | name | handler |
|---:|---|---:|
| 21 | `cmd_set_ap_ssid` | 0 |
| 25 | `cmd_resume_register` | 0 |
| 38 | `cmd_3861_check_sdio_trans` | 0 |
| 39 | `cmd_ipv6_support` | 0 |
| 40 | `cmd_set_sysreset_time` | 0 |
| 43 | `cmd_exchange_to_uboot_sdio` | 0 |
| 61 | `cmd_unknown_func` | 0 |

null 分支在 `0x41c982 c.bnez a5,0x46`：

- handler 非 0 → 跳到 call path `0x41c9c8`；
- handler 0 → fallthrough 到 `0x41c984`，log `cmd:%s handler: is null`，`s3=0`，return 0；
- 沒有第二層 table、沒有 fallback 到別名 handler。

---

## 7. `0x492000` 的 67-entry 表

`0x492000` / image `0x84c40` 有 67 個 4-byte 值。全部指向 code space（image `0x77f2..0x9cf0`），有多個重複；不是 name pointer table，也不是此 dispatcher 的命令表。

本輪可說的：

- dispatcher 的 `l.li` 目標是 `0x0dfe90`，不是 `0x492000`。
- 對 `0x492000..0x49210c` 掃 `l.li` 絕對值與 raw 32-bit word，**沒有**直接絕對引用；但這不是完整 xref（AUIPC/GP/relative 未全解），所以不能說「ROM 一定沒用它」。
- 它的實際用途未證；暫稱「67 個 code pointer 的未知表」，不預設是 command table。

---

## 8. 已證 / 未證

### 已證（static, instruction-level）

- copy4 將 flash `0x4a0930..0x4a0c18` 複製到 RAM `0x0dfe90..0x0e0178`（在既定 startup 模型下）。
- dispatcher 以 `l.li s2,0x0dfe90` 取得表基址，stride 12，count 62。
- 每筆 layout 是 `{index,name_ptr,handler_ptr}`；62 筆的 index 欄位等於 0..61。
- match 後 `lw a5,8(s2)` 取 handler，`lbu a0,0(s2)` 取 index，`c.jalr a5` 呼叫。
- entry 24 的 handler 是 `0x41be02` / image `0xea42`；entry 20 → `0xe8ce`；entry 31 → `0xeacc`。
- entry 24 的 a0 靜態為 24；a1=0、a2=0（無參數 query）。
- index 38 名稱在 offset 8 不同，handler null；兩條路徑都不呼叫 handler。
- `0x492000` 不是此 dispatcher 的命令表（但用途未知）。

### 未證 / 仍缺

- 沒有 RAM dump：表 alias 是 startup-copy 模型，不是實機讀值。
- 沒有 runtime register trace：a0/a1/a2 是靜態資料流，不是實機觀察。
- ROM helper `0x3fb72e` / `0x3fb74c` 的精確 libc identity（length / bounded compare）未證。
- `0x492000` 表的用途未證。
- `0x41ad84` 呼叫者的完整參數整形（RX parser 前半）未完全還原；只證 direct call site。
- 沒有證明 handler 內部行為；版本/喚醒/reset 見 [`HI3861L_RESPONSE_EVIDENCE.md`](HI3861L_RESPONSE_EVIDENCE.md)。

---

## 9. 最小反組譯片段（直接可審）

```asm
; table base and loop
41c942  1f0990fe0d00  l.li s2, 0x0dfe90
41c950  930ae003      addi s5, zero, 0x3e
41c954  03254900      lw a0, 4(s2)
41c958  efe07ddd      jal 0x3fb72e
41c95c  83254900      lw a1, 4(s2)
41c966  efe07dde      jal 0x3fb74c
41c96a  19c5          c.beqz a0, 0xe
41c96e  3109          c.addi s2, 0xc
41c970  e31254ff      bne s0, s5, -0x1c

; matched entry / handler
41c978  b147          c.li a5, 0xc
41c97a  b307f402      mul a5, s0, a5
41c97e  a697          c.add a5, s1
41c980  9c47          c.lw a5, 8(a5)
41c982  b9e3          c.bnez a5, 0x46

; call site
41ca0e  83278900      lw a5, 8(s2)
41ca12  03450900      lbu a0, 0(s2)
41ca16  8297          c.jalr a5
```

完整 93 條、bytes、分支與註解： [`dispatcher_disassembly.asm`](../research/firmware/dispatcher_disassembly.asm)。

---

## 10. 若要把 L2 升級成 runtime observed：最小採集提案（本輪不執行）

**A. RAM descriptor alias（最高價值）**

| 項目 | 值 |
|---|---|
| 位址 | `0x0dfe90` |
| 長度 | `0x2e8`（62×12） |
| 建議多讀 | 前後各 `0x10`，即 `0x0dfe80..0x0e0188` |
| 目的 | 確認 copy4 後表內容、index 欄位、name/handler pointer 與 flash 相同 |
| 預期 | entry24 `18 00 00 00 14 39 49 00 02 be 41 00` |

**B. guard / stack（可選）**

| 項目 | 值 |
|---|---|
| 位址 | `0x11d7c0` |
| 長度 | 4 |
| 目的 | 確認 handler stack guard 的靜態位址；不涉及 secret |

**C. runtime call trace（比 dump 更直接）**

在 `0x41ca16`（`c.jalr a5`）與 `0x41be02`（version entry）各取一次 register snapshot；最小欄位：`pc, a0, a1, a2, a5, s0, s2, sp`。這能直接驗證 a0=24、a5=0x41be02。

**D. ROM helper（若要解名稱比對精確 identity）**

| 位址 | 長度 | 目的 |
|---|---:|---|
| `0x3fb72e` | 64 | length-like helper |
| `0x3fb74c` | 64 | bounded compare-like helper |
| `0x3fa844` | 64 | save helper（實際保存的 registers） |
| `0x3fa868` | 64 | restore helper |
| `0x3fa4ac` | 64 | log helper ABI |

這些是**提案**，本輪沒有採集；沒有 RAM/ROM 也能保留目前的 L2 結論與明確缺口。

---

## 11. 產物

| 檔案 | 內容 |
|---|---|
| [`hi3861l_dispatcher.py`](../research/firmware/hi3861l_dispatcher.py) | 可重跑：startup model、table parse、dispatcher decode、a0 dataflow、JSON/asm |
| [`hi3861l_isa.py`](../research/firmware/hi3861l_isa.py) | `l.li` / `c.lbu` 等 Huawei extension decoder + self-test |
| [`dispatcher_evidence.json`](../research/firmware/dispatcher_evidence.json) | 機器證據：table、blocks、dataflow、checks、limitations |
| [`dispatcher_disassembly.asm`](../research/firmware/dispatcher_disassembly.asm) | 最小反組譯 |
| [`tests/test_hi3861l_response.py`](../research/firmware/tests/test_hi3861l_response.py) | regression tests（含 dispatcher gate） |

### 與舊文件的差異（必讀）

- [`HI3861L_MCU_MEMMAP.md`](HI3861L_MCU_MEMMAP.md) §7 的 `0x4a0934` descriptor 起點與 `mcu_id` 欄位，應以本文件的 `0x4a0930` / `{index,name,handler}` 為準。
- [`HI3861L_PROTOCOL.md`](HI3861L_PROTOCOL.md) §1.3 的「尚未證明 dispatcher」已由本文件補上；其 `entry 24 mcu_id=25` 是舊讀法。
- [`HI3861L_ACCEPTANCE_2026-10-24.md`](HI3861L_ACCEPTANCE_2026-10-24.md) 的 P0-B 缺口「尚無表索引到 indirect call 的完整鏈」在本輪已補；但仍是 static，不是 runtime。


## 2026-10-25 驗收補充

compressed條件分支現已納入basic-block target/fallthrough；block數以重新產生的
dispatcher_evidence.json為準。handler reference audit僅涵蓋指定pattern與code slice，
不能從負面搜尋推論不存在其他callers或表。名稱匹配模型依賴ROM helper具備推定的
length/bytewise bounded-compare語義；呼叫前後的s-register資料流依賴推定的compiler ABI。
原本0x4a0934的機器產物已在hi3861l_static.py / JSON / CSV同步修正，
CSV欄位mcu_id改為mcu_index，這是有意的schema修正。

## 2026-10-25 後續

handler 之後的 send object、4-byte 本地 header 與 pending list 已另文處理：
[HI3861L_SEND_OBJECT.md](HI3861L_SEND_OBJECT.md)。dispatcher 的 entry/index/handler 結論不變。
