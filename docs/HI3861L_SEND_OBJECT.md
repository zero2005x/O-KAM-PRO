> **2026-10-25 send驗收修正：** object+0x0c是L+G，node+4是align_up(L+G,32)；原H+L是暫存器誤讀。header byte1高三位保留；同步copy是ROM helper假設。詳見[本輪驗收](HI3861L_SEND_ACCEPTANCE_2026-10-25.md)。

# Hi3861L send object、4-byte 本地 header 與 pending list

> 對象：BMW1 門鈴，fw `48.101.170.15`，Hi3861L RISC-V code slice  
> 範圍：純本機靜態；沒有連線相機、沒有送 SDIO/netlink、沒有執行 MCU、沒有 RAM/ROM dump  
> 證據等級：**L2（static + reproducible）**；runtime observed = 空  
> 分析程式：[`hi3861l_send_object.py`](../research/firmware/hi3861l_send_object.py)  
> 機器證據：[`send_object_evidence.json`](../research/firmware/send_object_evidence.json)  
> helper 證據：[`helper_evidence.json`](../research/firmware/helper_evidence.json)  
> 最小反組譯：[`send_object_disassembly.asm`](../research/firmware/send_object_disassembly.asm)  
> 回歸測試：[`test_hi3861l_send_object.py`](../research/firmware/tests/test_hi3861l_send_object.py)

---

## 0. 結論

三個查詢的 **application buffer**（version `18 0a 68 a6`、len 4；wakeup `14 <reason>`、len 2；reset `1f <flag_low8>`、len 2）在allocation/helper成功及queue條件成立的路徑上，本輪把下面這條靜態鏈接到 **4-byte 本地 header 已寫入、node 已 append 到 pending list、semaphore 已 give**：

```text
handler buffer + len
  -> 0x48d09e
  -> 0x46295e / 0x4836a4 / 0x483698 / 0x483606
       配置 object，buffer 大小 = len + 0x5f
       cursor = B + 0x40（再對齊 0x20）
  -> 0x4836c6 設定 write offset / length，回傳 cursor
  -> 0x3fb822(dst=*(object+0x54), len, src=buffer, len)
       複製 application bytes 到 payload pointer
  -> 0x48d408 讀 0xe0be0 的 G（靜態 image byte = 0x40）
       object+0x54 = payload - G  (header pointer)
       object+0x0c = G + old length = G + len
  -> 0x48cf8e 取得 free node（0xec7e0 free list，node 0x24 bytes）
  -> node+0 = header pointer, node+4 = align_up(object+0x0c,32),
     node+0x10 = object, node+0x14 = type 0
  -> 0x48dc24(node, len, options)
       queue path: 0x48d436 在 node+0 寫 4-byte header
                   0x48d31a append 到 list 0xeb2b0
                   0x48e092 give semaphore 0xec7ec
```

**已可確定**：

- payload 目的指標是 `*(u32*)(object+0x54)`，不是 `object+0x54` 這個欄位本身，也不是 84-byte inline prefix。
- application length `len` 由 handler 傳入，檢查 `1 <= len <= 0x5dc`，原樣傳給 copy 與 4-byte header。
- allocator 明確先加 `0x40` headroom（`0x4836a4`），再對齊 cursor；buffer 大小是 `len + 0x5f`。
- active header offset `G` 由 `0xe0be0` 讀取；靜態 image byte 是 `0x40`。header 起點是 `payload - G`，payload 是 `header + G`。
- 本輪看到 **4-byte header** 寫入 `node+0`（`0x48d436`），欄位可由 instruction bytes 重建。
- 本輪看到 node append 到 `0xeb2b0` 的 doubly-linked pending list，node links 是 `+0x1c/+0x20`，count 在 head `+8`；之後 give `0xec7ec` semaphore。
- 直接call發生在queue之前；若ROM helper依推定ABI成功同步複製len bytes，queue可使用object buffer。helper實作與copy成功未觀察，因此stack lifetime安全性是條件結論。node+0x10指向object可由bytes確認。

**仍未確定 / 不宣稱**：

- `object+0x0c` 在本路徑是 `L+G_pointer` 的數值span長度，與B無關；consumer如何使用尚未閉環。
- 本路徑constructor flag=0，所以 `node+4=align_up(L+G_pointer,32)`；不是payload end pointer，也不是純application length。
- queue path 的 `status == 5` 與 `0xebcfc` gate 的語義未證；只知道控制流。
- channel table `0xeb250 -> 0xe0bbc` 的 `+0x10 = 0x48ce78` 是 completion/free-like callback；不是已證的 on-wire send。
- 未追到把 4-byte header 與 payload 合成完整 wire frame 的 consumer；**完整 wire frame 不是 observed**。

---

## 1. 輸入與座標

| 輸入 | SHA-256 |
|---|---|
| `research/firmware/analysis/hi3861_code.bin` | `e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7` |
| `research/firmware/rootfs_extract/usr/bin/encoder` | `023518f571e323a16fe5d773e26e09866b4eed43f4fb0c1618d3283582ff57c5` |

```text
image offset = code slice offset
runtime      = 0x40d3c0 + image offset
```

本文件所有 `0x........` 若無特別註明，都是 runtime；JSON 同時記錄 `image` 與 `bytes`。image 不能線性換成壓縮 raw offset。

重跑：

```bash
python3 research/firmware/hi3861l_send_object.py
python3 -m unittest discover -s research/firmware/tests -v
```

---

## 2. Object 欄位表

`0x483606` 配置 object（0x80 bytes）與 buffer（大小 `s1`），zero 0x70 bytes，然後設定：

| offset | 寬度 | 名稱 | 證據 | 狀態 |
|---:|---:|---|---|---|
| `+0x0c` | 4 | `padded_span_length` | `0x4836da` 加 len；`0x48d12e` 改成 `G + old_object_0c`；`0x48cfd4` 複製到 node+4 | L2數值L+G；consumer語義待確認 |
| `+0x18` | 4 | `write_offset` | `0x483690` 清零；`0x4836bc` 加 0x40；`0x4836d8` 加 len | L2 |
| `+0x1c` | 4 | `capacity` | `0x483694` 存 buffer size；`0x4836dc` 比較 | L2 |
| `+0x50` | 4 | `base_pointer` | `0x483688` 存 malloc buffer | L2 |
| `+0x54` | 4 | `current_pointer` | `0x48368c` 存 buffer；`0x4836b4` 加 0x40；`0x48d0f4` 取 copy dest；`0x48d12a` 改成 payload-G | L2；角色會變 |
| `+0x58` | 4 | `total_size_candidate` | `0x483682` 存 `capacity+0x80` | unknown；未在本路徑使用 |
| `+0x60` | 4 | `state_flag` | `0x483686` 存 1 | unknown |
| `+0x64` | 4 | `owner_or_context` | `0x46297e` 清零；`0x48ce52` 使用 | unknown |

關鍵不是「`+0x54` 是 84-byte prefix」，而是：

```asm
48d0f4  6848        c.lw a0, 0x54(s0)   ; 欄位值 = payload pointer
48d0fc  ...         jal 0x3fb822        ; copy(dst=該指標, ...)
48d10c  7c48        c.lw a5, 0x54(s0)   ; payload pointer
48d110  898f        c.sub a5, a0        ; a0 = G_pointer; a4是base pointer
48d12a  7cc8        c.sw a5, 0x54(s0)   ; 變成 header pointer
```

`+0x54` 在 copy 前是 payload pointer，在 `0x48d12a` 後是 header pointer。把 field offset `0x54`（84）當成 prefix 長度是錯的；真正的 `0x40` 是 allocator 加在 pointer/offset 上的 headroom。

---

## 3. 配置：`len + 0x5f`、`0x40` headroom

呼叫鏈：

```text
0x48d0de  jal 0x46295e        ; alloc(len, 0)
0x46296e  a0 = len + 0x1f
0x462972  jal 0x4836a4        ; +0x40 headroom wrapper
0x4836a8  a0 += 0x40
0x4836ac  jal 0x483698
0x483698  jal 0x483606        ; object/buffer allocator
```

`0x483606` 的初始化：

```asm
483688  sw s2, 0x50(s0)       ; base = buffer
48368c  sw s2, 0x54(s0)       ; cursor = buffer
483690  sw zero, 0x18(s0)     ; offset = 0
483694  sw s1, 0x1c(s0)       ; capacity = buffer size
```

`0x4836a4` 在 allocator 回傳後：

```asm
4836b2  lw a5, 0x54(a0)
4836b4  addi a5, a5, 0x40
4836b8  sw a5, 0x54(a0)
4836ba  lw a5, 0x18(a0)
4836bc  addi a5, a5, 0x40
4836c0  sw a5, 0x18(a0)
```

因此：

```text
buffer size = (len + 0x1f) + 0x40 = len + 0x5f
cursor      = align_up(buffer + 0x40, 0x20)
offset      = cursor - buffer             (B 對齊時是 0x40)
payload cap = buffer size - offset        (B 對齊時 nominal = len + 0x1f)
```

若 buffer 不是 32-byte 對齊，`0x46295e` 會把 pad 加到 `+0x54/+0x18`；JSON 的 symbolic model 以 B 32-byte 對齊為明列假設，文件公式則保留 `pad`。

---

## 4. Copy：`0x3fb822(dst, dst_max, src, count)`

`0x48d09e` 在 copy 前的參數：

```text
a0 = *(u32*)(object+0x54)     ; payload destination
a1 = len
a2 = original input buffer
a3 = len
```

呼叫：

```asm
48d0f4  6848        c.lw a0, 0x54(s0)
48d0f6  a686        c.mv a3, s1
48d0f8  4e86        c.mv a2, s3
48d0fa  a685        c.mv a1, s1
48d0fc  efe066f2    jal 0x3fb822
```

`0x3fb822`在code slice之外，實作未取得。參數形狀支持 **4-argument bounded-copy-like** 假設；歷史527 call sites計數未由本分析器重現，不能用該數字證實全部caller ABI：

```text
copy(dst, dst_max, src, count)
```

在 send 路徑 `dst_max == count == len`；其他 caller 有 `a1 != a3` 的例子（例如 `0x40d7f4`），因此不是單純的 3-argument `memcpy`。精確 symbol/ABI 仍是推論，不是已反組譯的 ROM。

copy 回傳值在 `0x48d100` 後沒有被使用；`0x48d10a` 呼叫的是 `0x48d408`（headroom getter），所以不要把 `0x48d10c` 的 `a0` 當成 copy 回傳。

---

## 5. Header：`G`、4 bytes、payload 在 `header + G`

`0x48d408`：

```asm
48d408  9f07e00b0e00  l.li a5, 0xe0be0
48d40e  8823          c.lbu a0, 0(a5)
48d410  8280          c.jr ra
```

靜態 image 的 byte 是 `0x40`（copy4 source `0x4a1680` / image `0x942c0`）。setter `0x48d3fe` 只觀測到一個 caller `0x48dbe2`，傳 `0x24`；其條件未解。因此公式保留 `G` 變數，不把 runtime G 寫死。

`0x48d10c..0x48d12e`：

```text
P = *(u32*)(object+0x54)   ; copy 後的 payload pointer
G_pointer = *(u8*)0xe0be0  # first read at0x48d10a
G = G_pointer
H = P - G_pointer                  ; header pointer
*(u32*)(object+0x54) = H
*(u32*)(object+0x0c) = G_pointer + old_object_0c = G_pointer + len
```

`0x48d436` 在 `node+0 = H` 寫 4 bytes：

| byte | bits | 意義 | 來源 |
|---:|---|---|---|
| 0 | 0-3 | `options[4] & 0xf` | `0x48d474/0x48d47e` |
| 0 | 4-6 | `options[0] & 7` | `0x48d45c/0x48d472` |
| 0 | 7 | `(G - options[8] - 4) & 1` | `0x48d4a8/0x48d4bc` |
| 1 | 0-4 | `(G - options[8] - 4) >> 1` 的 5 bits | `0x48d4a0/0x48d4c4` |
| 2 | 0-3 | sequence low nibble（`0xebcfd`） | `0x48d480/0x48d496` |
| 2 | 4-7 | `len & 0xf` | `0x48d482/0x48d496` |
| 3 | 0-7 | `len >> 4`（12-bit length 的高 8 bits） | `0x48d486/0x48d488` |

等價公式：

```text
G_header = second read at0x48d498
offset = (G_header - options[8] - 4) & 0xff
encoded_offset = offset & 0x3f           # only six bits are stored
header[0] = ((options[0]&7)<<4) | (options[4]&0xf) | ((offset&1)<<7)
header[1] = (old_header[1]&0xe0) | ((offset>>1)&0x1f)
header[2] = ((len&0xf)<<4) | (seq&0xf)
header[3] = (len>>4)&0xff
payload = H + G_pointer
# H+4+encoded_offset+options[8] matches payload only if G_pointer==G_header
# and raw offset fits six bits without truncation.
```

send前置0x48d138/0x48d13c會先清byte1 bits5/6，仍保留bit7；header builder本身則保留高三位。

以下hex例子假設先前header byte1高三位為0、seq=0、兩次G相同，並且ROM zero/copy helpers依推定ABI成功。

對 version `len=4`、`seq=0`、`G=0x40`、options `[1,0,0]`（`seq` 實際來自 `0xebcfd`，第一次使用才是 0）：

```text
offset = 0x3c
header = 10 1e 40 00
payload = H + 0x40
```

對 wakeup `len=2`：

```text
header = 10 1e 20 00
payload = H + 0x40
```

若 G 以觀測到的 setter 改成 `0x24`（formula-only，沒有宣稱該路徑一定使用相同 options）：

```text
offset = 0x20
header = 10 10 40 00
payload = H + 0x24
```

**這個 4-byte header 是 node/pending queue 的本地 header；沒有證明它就是 on-wire header。** payload實際位置是H+G_pointer；header只編碼低六位offset，兩次G一致且offset可表示時才可由header還原位置。

---

## 6. Node 與 free list

`0x48cf8e` 取得 node：

```text
0x48cf98  jal 0x48dc92        ; pop free node
0x48dc96  l.li a0, 0xec7e0   ; free-list head
0x48dc9c  jal 0x48d394       ; pop
0x48cfa0  memset(node, 0, 0x24)
```

node 欄位：

| offset | 名稱 | 證據 |
|---:|---|---|
| `+0x00` | header pointer | `0x48cfd0`：`node[0]=object+0x54`；`0x48cfd2` store |
| `+0x04` | `padded_span_length` | `0x48cfd4`：`node[4]=object+0x0c`；`0x48cfde` store；flag=0 時 `0x48cfda` 做 `+0x1f & ~0x1f` |
| `+0x10` | object pointer | `0x48cfba` |
| `+0x14` | type byte = 0 | `0x48cfbc` |
| `+0x18` | completion callback `0x48ce78` | `0x48cfb4` |
| `+0x1c` | list next | `0x48d32e/0x48d338` |
| `+0x20` | list prev | `0x48d334` |

`node+4` 的精確語義未解：

```text
object+0x0c = G_pointer + len
node+4 = (G_pointer + len + 0x1f) & ~0x1f  # this call uses flag=0
```

這是header/payload span的數值長度候選，再加32-byte rounding；B改變不影響該值。consumer用途仍待確認，不能稱為payload-end pointer。header byte2/3編碼application length。

---

## 7. Queue / callback 路徑

`0x48d14e` 呼叫：

```text
0x48dc24(node, len, options)
```

`0x48dc24` 先：

```asm
48dc3c  jal 0x3f2fce          ; status/lock-like helper
48dc40  lw a4, 0x18(sp)       ; status
48dc42  li a5, 5
48dc48  bne a4, a5, 0xe       ; status != 5 -> 0x48dc56
48dc4c  l.li a5, 0xebcfc
48dc52  lbu a5, 0(a5)
48dc54  bnez a5, 0x22         ; flag != 0 -> 0x48dc76 (queue)
```

因此：

```text
queue path  = (status == 5) AND (*(u8*)0xebcfc != 0)
direct path = otherwise (or no queue flag)
```

`0x48dc76` queue path：

```asm
48dc76  mv a0, s1
48dc78  jal 0x48d436          ; 4-byte header
48dc7c  mv a1, s1
48dc7e  l.li a0, 0xeb2b0
48dc84  jal 0x48d31a          ; list append
48dc88  c.jal 0x48e092        ; semaphore give
```

list append `0x48d31a`：

```text
head = 0xeb2b0
node links = +0x1c / +0x20
count = *(u32*)(head+8)
```

semaphore `0x48e092`：

```text
a0 = *(u32*)0xec7ec
a1 = 1
call semaphore-give-like
```

direct path `0x48dc56`：

```text
channel = *(u32*)0xeb250
if channel != 0:
    fn = *(u32*)(channel+0x10)
    if fn != 0:
        fn(node)
```

channel table 來源：

```text
0x48d1ac  jal 0x48dcb8      ; a1 = 0xe0bbc
0x48dccc  sw a1, 0(s0)      ; *(0xeb250) = 0xe0bbc
```

`0xe0bbc`（copy4 image `0x9429c`）的 words：

```text
+0x00 0x48cf82
+0x04 0x48cf6a
+0x08 0x48cf52
+0x0c 0x48cffa
+0x10 0x48ce78   <- direct path uses this
+0x14 0x48ced0
+0x18 0x48cec4
+0x1c 0x00000000
```

`0x48ce78` 依 node type 分派；type 0 走 `0x48cea8`：

```text
a0 = *(u32*)(node+0x10)   ; object
call 0x48ce52             ; completion/free-like
```

所以 direct path 是 **completion/free-like**，不是已證的送出；queue path 才是 append + semaphore 的 pending 路徑。兩者都沒有被追到 on-wire consumer。

### 7.1 已檢查但未閉環的鄰近路徑

- `0x48d296` 的 pump 會掃 `0xebd00` table，並呼叫 `0xeb250 -> +0x10`；本輪沒有找到它和 `0xeb2b0` pending list 的直接 link，因此不把兩者接在一起。
- `0x48dc92` / `0x48d394` 是從 `0xec7e0` free list pop node（node constructor 使用），不是 `0xeb2b0` pending list 的 consumer。
- `0x48d31a` 的 pending list 由哪個 worker 取用、取用後是否送 `0xe0bbc` table 的 callback，仍未證。

---

## 8. 三個查詢的實際 object 值

以 version `L=4`、`G=0x40`、`options=[1,0,0]`、`seq=0`：

| 階段 | 值 |
|---|---|
| handler buffer | `sp+8 = 18 0a 68 a6` |
| copy dest | `P = B+0x40`（B 對齊時） |
| header | `H = B` |
| header bytes | `10 1e 40 00` |
| node+0 | `B` |
| node+4 | `0x60`（align_up(0x40+4,32)） |
| payload | `B+0x40` |

wakeup `L=2`：

| 階段 | 值 |
|---|---|
| buffer | `[0x14, reason]` |
| header | `10 1e 20 00` |
| node+4 | `0x60`（align_up(0x40+2,32)） |
| payload | `B+0x40` |

reset `L=2`：

| 階段 | 值 |
|---|---|
| buffer | `[0x1f, flag_low8]` |
| header | `10 1e 20 00`（seq 依 `0xebcfd`） |
| payload | `B+0x40` |

**application payload 與 wire frame 已分開。** 上表是 static object layout，不是實機封包。

---

## 9. 已在 image 內的 helper

### 9.1 reason getter/setter

```asm
421836  l.li a5, 0xe1c14
42183c  c.lw a0, 0(a5)
42183e  c.jr ra
421840  l.li a5, 0xe1c14
421846  c.sw a0, 0(a5)
421848  c.jr ra
```

- `0x421836` 回傳 `*(u32*)0xe1c14`。
- `0x421840` 寫入 `*(u32*)0xe1c14 = a0`。
- setter 的直接 caller 是 `0x4239fc`；不把 reason 值硬寫成常數。

### 9.2 reset flag helper `0x422432`

```asm
422436  l.li a5, 0xe1c18
42243c  lbu s1, 0(a5)      ; status
422440  bne s1, a5(1), 0x52
422444  l.li a5, 0xe1c7c
42244a  lw a5, 4(a5)       ; flag = *(u32*)0xe1c80
422452  sw a5, 0(a0)       ; *out = flag
42248c  a0 = s1            ; return 1
422492  s1 = 0             ; status != 1 -> return 0
```

- status byte 在 `0xe1c18`；只有 `== 1` 才寫 flag 並回傳 1。
- flag 是 32-bit，位於 `0xe1c80`；handler 只 `sb` low byte 到 buffer。
- flag 的 writer 未完全追蹤，故值仍是 dynamic。

### 9.3 wakeup post-adjust `0x424ae4`

```text
mode = *(u32*)0xe30b0
if mode != 3: return *(u32*)0xe30ac
if mode == 3:
    call 0x4710c6 with stack options
    if return == 0: return 2 or 3 (based on *(sp))
    else: return 3
```

wakeup handler 在 reason lookup 後呼叫 `0x424ae4`；只有unsigned(reason-12)<=6（reason12..18）才呼叫；該分支回傳 `!=6` 時才 `reason-=10`。此 helper 的 business semantics 未解，但範圍分支與 `!=6` 條件已保存。

---

## 10. 證據等級與最後一站

本輪 CFG 覆蓋（reachable，無 unknown opcode）：

| function | instructions | blocks |
|---|---:|---:|
| send `0x48d09e..0x48d15c` | 67 | 24 |
| core allocator `0x483606..0x483698` | 45 | 13 |
| header `0x48d436..0x48d4c8` | 55 | 10 |
| queue `0x48dc24..0x48dc92` | 38 | 14 |

| 項目 | 等級 |
|---|---|
| object 欄位 offset `+0x50/+0x54/+0x18/+0x1c` | L2 static |
| allocator `0x40` headroom / `len+0x5f` | L2 static |
| copy dest `*(object+0x54)` / len | L2 static |
| 4-byte header bytes/formula | L2 static |
| queue condition / list append / sem | L2 static control flow |
| helper reason/reset | L2 static |
| copy helper 精確 ABI | inferred（ROM） |
| object+0x0c / node+4 | L2數值為L+G / round32(L+G)；consumer語義待確認 |
| queue status 5 / gate 語義 | unknown |
| 完整 wire frame | **not observed** |

最後已證站：

```text
0x48d436 寫完 4-byte header
0x48d31a append node 到 0xeb2b0
0x48e092 give 0xec7ec
```

沒有把後續 consumer 的 header/payload 合併或 SDIO 傳輸算進來。

---

## 11. 重跑與反例

```bash
python3 research/firmware/hi3861l_send_object.py
python3 -m unittest discover -s research/firmware/tests -v
python3 research/firmware/validate_hi3861l_acceptance.py
```

回歸測試會拒絕：

- `0x48d0f4` 的 `+0x54` 改成 `+0x4c`；
- `0x48d12a` 的 store 改成 `+0x4c`；
- `0x48d488` 的 `c.sb` 改成 `sw`；
- `0x422440` 的 `status == 1` 分支位移改掉；
- `--force-check-failure` 仍然回傳 1。

send驗收修正後 **50 tests / OK**（send專項23項）；新增a0/a5 register trace、base不變性、rounding、header高位保留、offset截斷與mutation。輸入 firmware/code/encoder SHA 前後不變。

---

## 12. 下一步：先完成本機consumer研究

先從0xeb2b0 container/sentinel、0xec7ec wait-side及0xeb250 channel callbacks找pending consumer。
列出pop/worker/function-pointer實際路徑，追node+4是否作數值傳輸span長度；
檢查G_pointer與G_header間是否可能由0x48d3fe setter改變。這些仍可用本機bytes研究。

若本機覆蓋後仍遇真正ROM/硬體斷點，才提交精確PC、長度、採集目的與替代假設；
本輪不採集。0x48dc84是append的call site，返回後位址是0x48dc88；
任何未來觀察提案須區分call前、call後與函式entry。

新接手任務見[下一輪Prompt](HI3861L_SEND_NEXT_PROMPT_2026-10-25.md)。


## 2026-10-25 pending consumer

`0xeb2b0` 的 consumer 已在同一 code slice 內接到 wait task；它 pop 後用 `0x48d412` 讀 `node+4` 的數值 padded span，建立 `0xebd00` table，最後呼叫 `0x490e20`。
`node+0` 只作為 table entry 的 node pointer 被保存，consumer/span/submit 不直接 dereference；`node+4` 才是 span。
`0x490e20` 目前路徑寫 `0x11b830` total 與 `0x40340140..` counts；因 descriptor `+0x10==0`，`0x4034013c` pointer write 被跳過。完整證據見 [HI3861L_PENDING_CONSUMER.md](HI3861L_PENDING_CONSUMER.md)。

## Payload roundtrip驗收修正（2026-10-26）

本輪roundtrip已驗收修正：local mode0 wrapper writer在hcc_structure_conversion 0x6314，
ops table也有本地初始化；外部wrapper缺口敘述撤回。MCU與host採不同位址空間的stream座標，
合成模型已materialize並比較bytes；logical len excess不等於physical overread。
修正後185 tests，見[驗收](HI3861L_ROUNDTRIP_ACCEPTANCE_2026-10-26.md)、
[成果](HI3861L_PAYLOAD_ROUNDTRIP.md)與[接手修正Prompt](HI3861L_ROUNDTRIP_CORRECTION_PROMPT_2026-10-26.md)。
