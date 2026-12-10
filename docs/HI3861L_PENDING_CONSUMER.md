> **2026-10-25驗收修正：** count byte以little-endian四個打包為一個u32；32筆0x60 span會寫八個0x03030303與一個0。copy失敗時後續stores跳過；G保護與ownership保留假設。詳見[驗收報告](HI3861L_PENDING_ACCEPTANCE_2026-10-25.md)。

# Hi3861L pending consumer：0xeb2b0 → 0xebd00 → 0x490e20

> 對象：BMW1 門鈴，fw `48.101.170.15`，Hi3861L RISC-V code slice  
> 範圍：純本機靜態；沒有連線相機、沒有執行 MCU、沒有 RAM/ROM dump  
> 證據等級：**L2（static + reproducible）**；runtime observed = 空  
> 分析程式：[`hi3861l_pending_consumer.py`](../research/firmware/hi3861l_pending_consumer.py)  
> 機器證據：[`pending_consumer_evidence.json`](../research/firmware/pending_consumer_evidence.json)  
> 最小反組譯：[`pending_consumer_disassembly.asm`](../research/firmware/pending_consumer_disassembly.asm)  
> 回歸測試：[`test_hi3861l_pending_consumer.py`](../research/firmware/tests/test_hi3861l_pending_consumer.py)  
> 已驗收基線：[`HI3861L_SEND_ACCEPTANCE_2026-10-25.md`](HI3861L_SEND_ACCEPTANCE_2026-10-25.md)

---

## 0. 結論

`0xeb2b0` 的 pending consumer 已在本機 code slice 內閉環：

```text
0xeb2b0 sentinel（0x48dd3c）
  -> append 0x48d31a
  -> task 0x48e0a8 wait 0xec7ec
  -> consumer 0x48da66
       pop 0x48d394（0x48dae8, a0=0xeb2b0）
       span 0x48d412（讀 node+4，總和後 align 0x20）
       table 0xebd00（+0 count、+4 total、entry +8 span、+0xc node）
       descriptor s1（+8 total、+0x11 counts、+0x51=1、+0x54=count&~3）
  -> submit 0x490e20
       0x11b5a0  descriptor copy（0x58 bytes）
       0x11b830  total span
       0x40340140.. count words（MMIO-like）
       0x4034013c  pointer write **skipped**（s1+0x10 == 0）
```

**node+4 是數值 padded span**，本輪已用 consumer 的 `0x48d412` 再次驗證：

```text
node+4 = align_up(L + G_pointer, 32)
consumer span = align_up(node+4, 32) = node+4
L4/G40 -> 0x60
L2/G40 -> 0x60
L4/G24 -> 0x40
```

`node+0`（header pointer H）在 CPU consumer/span/submit 路徑中**沒有被 dereference**；consumer 只把 node pointer 放到 table+0xc。是否由 DMA/硬體讀 `node+0`，仍未證。

**最後已證 CPU 站點**是 `0x490e20` 對 `0x40340140..`、`0x11b830`、`0x11b5a0` 的寫入。**沒有 wire capture**；`0x48d296` 的 table pump 是 completion/callback-like，不是已證送出。

---

## 1. 座標與輸入

| 輸入 | SHA-256 |
|---|---|
| `research/firmware/analysis/hi3861_code.bin` | `e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7` |
| `research/firmware/rootfs_extract/usr/bin/encoder` | `023518f571e323a16fe5d773e26e09866b4eed43f4fb0c1618d3283582ff57c5` |

```text
runtime = 0x40d3c0 + image offset
```

image 不能線性轉成壓縮 raw offset。本文所有位址若無註明皆為 runtime；JSON 另存 bytes 與 image offset。

---

## 2. Container 與 sentinel

`0x48dcb8` 由 `0x48d1ac` 呼叫，初始化 channel table 與兩個 sentinel：

```asm
48dcb8  ...                  ; save
48dcc4  l.li s0, 0xeb250
48dccc  c.sw a1, 0(s0)       ; channel table = 0xe0bbc
48dcce  addi a3, 0, 0x108
48dcd8  l.li a0, 0xebd00
48dce0  jal memset           ; table 0xebd00, 0x108 bytes
...
48dd3c  l.li a5, 0xeb2b0
48dd42  c.sw a5, 4(a5)       ; head.prev = head
48dd44  c.sw a5, 0(a5)       ; head.next = head
48dd46  sw zero, 8(a5)       ; count = 0
48dd4a  l.li a5, 0xeb2a4
48dd50  c.sw a5, 4(a5)
48dd52  c.sw a5, 0(a5)
48dd54  sw zero, 8(a5)
```

- `0xeb2b0` 是 pending list sentinel：`next/prev` 在 head `+0/+4`，count 在 `+8`。
- `0xeb2a4` 是另一個 list；consumer 前的 `0x48d9c0` 處理它，**不是** pending `0xeb2b0`。
- table `0xebd00` 也在此清零，大小 `0x108 = 8 + 32*8`，對應最多 32 個 8-byte entries。

Append `0x48d31a`：

```text
node+0x1c = head.next
node+0x20 = head.next.prev
link next/prev
head.count += 1
```

Pop `0x48d394`：

```text
link = head.next
if link == head: empty
node = link - 0x1c
unlink link
head.count -= 1
return node
```

consumer 在 `0x48dae8` 用 `a0=0xeb2b0` 呼叫 `0x48d394`，取回 node pointer。

---

## 3. Wait side / task entry

`0x48e026` 建立 wait task：

```text
0x48e040  l.li a0, 0xec7ec
0x48e046  jal 0x3f4c2c        ; semaphore create-like
0x48e064  l.li a2, 0x48e0a8   ; task entry
0x48e072  jal 0x3f56a0        ; task create-like
```

task entry `0x48e0a8`：

```asm
48e0b6  l.li s0, 0xec7ec
48e0be  lw a0, 0(s0)
48e0c0  li a4, 5
48e0c2  li a3, -1
48e0c4  addi4spn a2, sp, 0x18
48e0c6  li a1, 1
48e0c8  jal 0x3f4d40          ; semaphore wait/down-like
48e0cc  jal 0x48d9c0          ; other queue 0xeb2a4
48e0d0  sw a0, 0xc(sp)
48e0d2  jal 0x48da66          ; pending consumer 0xeb2b0
48e0d6  lw a0, 0xc(sp)
48e0d8  li a5, 1
48e0da  bne a0, a5, 0x48e0be
48e0de  jal 0x48e092          ; semaphore give/up-like
48e0e2  j 0x48e0be
```

因此 pending consumer 的 caller 是 wait task `0x48e0a8`，不是 `0x48d296` pump：

- `0xec7ec` 是 wait/give 的 semaphore object。
- `0x3f4d40` 是 ROM wait-like helper；精確 API 名未證。
- `0x48d9c0` 先處理 `0xeb2a4`（另一個 list），再呼叫 pending consumer。
- consumer 結束後才回到 wait loop；`0x48e092` 是 give-like。

---

## 4. Consumer `0x48da66`

### 4.1 入口與前置

```text
0x48da76  jal 0x3f3032        ; descriptor get-like -> s1
0x48da7c  jal 0x3f50d2        ; lock/get-like -> s4
0x48da84  jal 0x3f2fce        ; status helper -> sp+4
0x48da88..0x48da9e            ; stack status checks
0x48daa2  l.li s7, 0xeb2b0
0x48daa8  lw a4, 8(s7)        ; pending count
0x48daac  bnez a4, 0x48dac2
```

若 pending count 為 0，直接 unlock/return；若 stack status 不符，也跳過 drain。

### 4.2 Drain + table

```asm
48dac2  addi4spn a0, sp, 4
48dac4  sb a5, 5(sp)
48dac8  jal 0x3f3000         ; status-update-like，a0=sp+4，精確ABI未證
48dacc  li a3, 0x58
48dad0  li a2, 0
48dad2  li a1, 0x58
48dad6  mv a0, s1
48dad8  jal 0x3fb8e0         ; memset(descriptor,0,0x58)
48dadc  li s0, 0             ; total span
48dade  li s2, 0             ; entry count
48dae0  l.li s5, 0xebd00     ; table
48dae6  mv a0, s7
48dae8  jal 0x48d394         ; pop 0xeb2b0
48daec  mv s6, a0            ; node
48daee  beqz a0, 0x48db18    ; empty
48daf0  li a1, 0x20
48daf4  jal 0x48d412         ; span(node,32)
48daf8  slli a5, s2, 3
48dafc  add a5, s5
48dafe  sw s6, 0xc(a5)       ; table entry +0xc = node
48db02  sw a0, 8(a5)         ; table entry +8 = span
48db04  add s0, a0           ; total += span
48db06  add a5, s1, s2
48db0a  srli a0, 5
48db0c  sb a0, 17(a5)        ; descriptor +0x11+i = span>>5
48db0e  addi s2, 1
48db10  li a5, 0x20
48db14  bne s2, a5, 0x48dae6 ; max 32
```

`0x48d412`（span helper）：

```asm
48d412  c.lbu a3, 21(a0)     ; node+0x15 = block count (constructor sets 1)
48d414  li a4, 0
48d416  addi a0, 4           ; node+4
48d418  li a5, 0
48d41a  blt a4, a3, 0x48d42c
48d41e  addi a0, a1, -1      ; a1=0x20
48d422  add a0, a5
48d424  neg a1, a1
48d428  and a0, a1           ; align_up(sum, 0x20)
48d42a  c.jr ra
48d42c  c.lw a2, 0(a0)       ; entry length at node+4
48d42e  addi a4, 1
48d430  addi a0, 8
48d432  add a5, a2
48d434  j 0x48d41a
```

因此 current type0/flag0 path：

```text
node+0x15 = 1
span = align_up(*(u32*)(node+4), 0x20)
```

`node+4` 已是 `align_up(L+G_pointer,32)`，所以 span 就是 `node+4`：

| L / G | node+4 | span |
|---|---:|---:|
| L4 / 0x40 | 0x60 | 0x60 |
| L2 / 0x40 | 0x60 | 0x60 |
| L4 / 0x24 | 0x40 | 0x40 |

### 4.3 Table 與 descriptor

`0xebd00`：

| offset | 內容 |
|---:|---|
| `+0x00` | entry count（s2；最大 32） |
| `+0x04` | total span（s0） |
| `+8+8*i` | span (i) |
| `+0xc+8*i` | node pointer (i) |

`0x48db18` 之後：

```asm
48db18  andi a5, s2, -4
48db1c  sw a5, 0x54(s1)      ; descriptor count = N & ~3
48db1e  sw s0, 4(s5)         ; table total
48db22  li a5, 1
48db24  sb a5, 0x51(s1)      ; descriptor flag = 1
48db28  sw s2, 0(s5)         ; table count = N
48db2c  li a5, 0x1ff
48db30  bltu a5, s0, 0x48db48
48db34  addi s0, s0, 3
48db36  andi s0, s0, -4      ; align4
48db38  sw s0, 8(s1)         ; descriptor total
48db3a  mv a0, s1
48db3c  jal 0x490e20         ; submit
48db40  lw a0, 8(s1)
48db42  jal 0x3f2af0         ; ROM post helper
48db46  j 0x48daae           ; unlock/return
48db48  addi s0, s0, 0x1ff
48db4c  andi s0, s0, -0x200  ; align512
48db50  j 0x48db38
```

Descriptor `s1`（由 `0x3f3032` 取得）：

| offset | 值 |
|---:|---|
| `+0x08` | total span（4/512 aligned） |
| `+0x0c` | **consumer 沒寫；memset 後為 0** |
| `+0x10` | **memset 後為 0；consumer 沒寫** |
| `+0x11+i` | span_i >> 5 |
| `+0x51` | 1 |
| `+0x54` | N & ~3 |

### 4.4 Ownership / return

- pop 後 node 從 pending list 移除；consumer **沒有 free、沒有 relink**。
- table+0xc存的是node地址，不是node[0]。指標保存已證；排他ownership、callback時序與失敗復原未閉環。
- `0x48db3c` 的 `0x490e20` 回傳值**沒有被檢查**；consumer 直接 `a0=*(s1+8)` 呼叫 `0x3f2af0`。
- 因此 submit 失敗時的 rollback/retry 未證；沒有看到把 node 放回 pending list。

---

## 5. Submit `0x490e20` 與 transport 邊界

`0x490e20`：

```asm
490e20  c.beqz a0, 0x82       ; null -> error path
490e26  c.lw s1, 0x54(a0)     ; count
490e28  li a4, 0x40
490e32  blt a4, s1, 0x4a      ; count > 0x40 -> error
490e36  mv a2, a0
490e38  mv s0, a0
490e3a  li a3, 0x58
490e3e  li a1, 0x58
490e42  l.li a0, 0x11b5a0
490e48  jal 0x3fb822         ; copy descriptor 0x58 bytes
490e4c  li a5, -1
490e4e  bnez a0, 0x490e7c    ; copy fail -> return -1
490e50  lw a5, 8(s0)         ; total
490e52  beqz a5, 0x490e5c
490e54  l.li a4, 0x11b800
490e5a  sw a5, 0x30(a4)      ; 0x11b830 = total
490e5c  lb a4, 0x10(s0)
490e60  li a5, 1
490e62  bne a4, a5, 0x490e70 ; flag !=1 -> skip pointer
490e66  lw a4, 0xc(s0)
490e68  l.li a5, 0x4034013c
490e6e  sw a4, 0(a5)
490e70  lb a4, 0x51(s0)
490e74  li a5, 1
490e76  beq a4, a5, 0x490e98 ; flag==1 -> copy counts
490e7a  li a5, 0
490e7c  mv a0, a5
490e7e  j 0x3fa868
490e82  add a3, s0, a5
490e86  lw a2, 0x11(a3)
490e8a  add a3, a5, a4
490e8e  addi a5, 4
490e90  sw a2, 0(a3)
490e92  bge s1, a5, 0x490e82
490e96  j 0x490e7a
490e98  li a5, 0
490e9a  l.li a4, 0x40340140
490ea0  j 0x490e92
```

Current consumer path：

- `s1+0x10 == 0`（memset 後沒寫）→ **`0x4034013c` pointer store 不執行**。
- `s1+0x51 == 1` → count copy 執行。
- `s1+0x54 = N & ~3`；`0x490e82..0x490e92` 由0x490ea0先跳到0x490e92做inclusive pre-test，非body-first；對非負count會寫 `floor((N&~3)/4)+1` 個u32 words。
- 寫入 `0x40340140..` 的是 `*(u32*)(s1+0x11+4*i)`（span>>5）。
- 寫入 `0x11b830` 的是 total span。
- descriptor 先被 copy 到 `0x11b5a0`（0x58 bytes）。

因此本輪最後可證的 CPU 邊界是：

```text
0x490e20 copy 0x11b5a0
          store 0x11b830 (total)
          store 0x40340140+4*i (counts)
```

`0x4034013c` / `0x40340140` 是 MMIO-like 位址；硬體語義、DMA 或 wire frame 未證。

### Count byte與u32的驗收更正

consumer 0x48db0c是sb，descriptor+0x11+i存u8(span_i>>5)；
submit 0x490e86是lw，從descriptor+0x11+4*i一次讀四個bytes，再sw到0x40340140+4*i。
這些是little-endian packed words，不是一筆span對應一個MMIO word：

| node spans | count bytes | 寫入words |
|---|---|---|
| [0x60] | 03 | [0x00000003] |
| [0x20,0x40,0x60,0x80] | 01 02 03 04 | [0x04030201,0] |
| 32筆0x60 | 32個03 | 八個0x03030303，最後一個0 |

零值來自本路徑descriptor zero-init假設；未證明它是硬體terminator。
copy結果非零時返回-1，後續stores全部跳過；count>64於copy前返回0x80001280。
consumer忽略該返回值，外部post helper是否復原未知。指令與參數可證，不等於硬體已執行傳輸。

wait helper參數僅能列為：a0=handle，a1=1，a2=sp+0x18，a3=-1，a4=5；
精確API、timeout和參數語義未證。append與pop在孤立無交錯情況都操作sentinel.prev端，
對這一對操作是LIFO；系統完整callback順序仍未證。

### 5.1 `0x48d296` pump 不是 submit

`0x48d296` 掃 table `0xebd00`：

```text
count = *(u32*)0xebd00
for i < count:
    node = *(u32*)(0xebd00 + 8*i + 0xc)
    fn = *(u32*)(channel+0x10)
    fn(node)
    clear table entry +0xc
```

它呼叫的是 channel `+0x10 = 0x48ce78`（completion/free-like），不是 `0x490e20`；也沒有讀 node+0/node+4。table 的 span 在這個 pump 中未使用，因此它是 completion pump，不是已證的 submit path。

---

## 6. `node+0` / `node+4` 的實際用途

| node 欄位 | CPU consumer 使用 | 結論 |
|---|---|---|
| `+0x00` H | table+0xc存node地址；受審consumer/span/submit無顯式node[0] load | L2：table 存放 node pointer；硬體是否讀 H 未證 |
| `+0x04` padded span | `0x48d412` 讀取、求和、align 0x20；table+8 / descriptor count | L2：數值 span |
| `+0x10` object | pop 後保留；completion callback 使用 | L2 欄位，consumer 不讀 |
| `+0x14` type | 不在 consumer path | 既有 constructor 證據 |
| `+0x1c/+0x20` links | pop 使用 | L2 |
| `+0x15` block count | `0x48d412` 讀取（current=1） | L2 |

`node+0` **不是** consumer 的直接讀取對象；consumer 只把它所在的 node pointer 放進 table。若硬體以 table entry 的 node pointer 再讀 node+0，這是合理但未在本 slice 證明的模型。

---

## 7. G setter / 兩次讀取

`0x48d408` getter、`0x48d3fe` setter：

```asm
48d3fe  l.li a5, 0xe0be0
48d404  c.sb a0, 0(a5)
48d406  c.jr ra
48d408  l.li a5, 0xe0be0
48d40e  c.lbu a0, 0(a5)
48d410  c.jr ra
```

- 靜態 image byte 是 `0x40`。
- `0x48d3fe` 只找到一個 caller：`0x48dbe2`，由 `0x48dbd6 slli a5,a0,0xb` 的 sign 決定；條件等價於 **input bit 20 == 1**，此時 set `0x24`。
- l.li/raw scan 只找到 getter/setter 兩個 ref；**zero-xref 只描述這個掃描覆蓋，不證明沒有其他 writer**。
- 兩次讀取：`G_pointer` 在 `0x48d10a`，`G_header` 在 `0x48d498`。
- 尚未證明兩次讀取間的snapshot或保護。0x48dc3c是status-like helper，不能稱為已證lock；外層鎖/排程保護也尚未排除。
- header raw offset 只取低 6 bits：

```text
raw = (G_header - opt8 - 4) & 0xff
encoded = raw & 0x3f
payload_from_header = H + 4 + encoded + opt8
actual_payload = H + G_pointer
```

只有 `G_pointer == G_header` 且 raw offset < 0x40 時，兩者才對上。`G=0x80` 會 truncate 成 `0x3c`，actual payload 與 header 不一致；`G_pointer=0x40 / G_header=0x24` 也不一致。這只是分離G讀取的算術反例，非已證實可達漏洞或race。G_pointer=0x80在已知allocator布局下還會因H<B而於0x48d112走失敗路徑。

---

## 8. 證據等級與未解

| 項目 | 等級 |
|---|---|
| sentinel `0xeb2b0` init / append / pop | L2 static |
| wait task `0x48e0a8` / semaphore 0xec7ec | call/args L2；wait/give identity inferred |
| consumer `0x48da66` / pop / span / table | L2 static |
| node+4 numeric span | L2 static（base 修正後） |
| node+0 not CPU-dereferenced | L2 negative observation（此 slice） |
| submit `0x490e20` MMIO writes | L2 static addresses/values；hardware semantics unknown |
| descriptor `s1` source `0x3f3032` | inferred ROM helper |
| table 0xebd00 hardware consumption | unknown |
| `0x48d296` completion pump | L2 control flow；completion semantics inferred |
| G setter condition | L2 local arithmetic；race not observed |
| wire frame / runtime observed | **未證 / 空** |

未解：

- `s1` descriptor object 的真正配置者與 `+0xc`/`+0x10` 的用途；consumer 只確認 memset 後 `+0x10=0`。
- `0x4034013c`/`0x40340140` 的硬體暫存器語義、DMA 是否讀 `0xebd00`、是否產生 wire frame。
- `0x48d9c0` 的 `0xeb2a4` queue 與 completion pump 的完整時序。
- submit 失敗時 consumer 不做 rollback/relink；實際錯誤路徑未證。
- `0x3f3032`/`0x3f50d2`/`0x3f2fce`/`0x3f2af0` 的 ROM ABI 名稱。

---

## 9. 重跑與測試

```bash
python3 research/firmware/hi3861l_pending_consumer.py
python3 -m unittest discover -s research/firmware/tests -v
python3 research/firmware/validate_hi3861l_acceptance.py \
  --out-dir research/firmware/acceptance_pending_consumer
```

本輪修正後 75 tests / OK（baseline50 + pending25）；submit/completion follow-up 後為 90 tests，ROM/SDK 來源 follow-up 後為 114 tests，host SDIO follow-up 後為 144 tests。Mutation 會拒絕：

- span helper 改讀 node+0（`0x48d416`）；
- table node pointer store `+0xc` 改成 `+8`（`0x48dafe`）；
- pop node base `link-0x1c` 改成 `link-0xc`（`0x48d3aa`）；
- consumer limit 32 改成 16（`0x48db10`）；
- sentinel link 改錯（`0x48dd42`）；
- submit MMIO base 改 `0x40340144`（`0x490e9a`）；
- `--force-check-failure` 仍回傳 1。

原始 firmware/code/encoder SHA 前後不變。

---

## 10. 下一步：先追本機初始化與completion連接

先追0x11b5a0/0x11b800 descriptor與控制區的初始化、reader和writer，
以及0x48dd62之後的callback註冊、0x48d296 pump觸發與清table時機。
區分CPU table保存node、submit只讀descriptor、硬體是否消費二者。不要預設DMA已讀0xebd00，
也不要求另一次header/payload合併。

遇ROM/硬體語義缺口，先查既有binary及相容公開SDK；若仍未閉環，
列精確位址、缺失ABI、阻斷結論及最小artifact提案，本輪不實機採集。
[下一輪Prompt](HI3861L_PENDING_NEXT_PROMPT_2026-10-25.md)定義具體任務。


## 2026-10-25 submit/completion 追加

`0x490e20` 不讀 `0xebd00`；table 的 node/span 由 callback `0x48d5b2`（serializer）與 `0x48d296`（completion pump）讀取。serializer 經 `0x48d560` 把 node+0/node+4 交給 ROM `0x3f2b5e`；pump 經 channel+0x10=`0x48ce78` 進入 type dispatch，最後 `0x48dca4` 把 node append 回 free list `0xec7e0`。控制區 `0x11b5a0`/`0x11b800` 只有 submit local writes，沒有 local reader；`0x4034013c` 另有常數 `0x15` writer。詳細與缺口見 [HI3861L_SUBMIT_COMPLETION.md](HI3861L_SUBMIT_COMPLETION.md)。


## 2026-10-25 ROM/SDK 來源 follow-up

公開 OpenHarmony `OpenHarmony-v3.2-Beta1`（commit `18aff8b7b1cad5023cc1b5ef09096dccf82b80c5`）的 Hi3861 SDK 對上：`0x490e20`=`hi_sdio_write_extendinfo`、`0x11b5a0`=`g_extend_func_info`、`0x11b800`=`g_sdio_info`、`0x4034013c/140`=SDIO FUN1 credit/extend。callback table 7 slots 與 `hi_sdio_intcallback` 同序；`0x3f29de`、`0x3f2b5e`、`0x3f2b86`、`0x3f2b9c`、`0x3f2af0`、`0x3f3032` 是 ROM API 候選，尚無 map。舊版以 5-vs-4 args 排除 `memcpy_s`/`memset_s` 的結論已撤回：SDK caller 的 `memcpy_s` relocation 同樣只見 a0–a3 設定；`0x3fb822` 恢復候選、`0x3fb8e0` 未定。callback 事件名稱依 ROM registration 候選成立，尚無 target dispatch 證據。詳見 [HI3861L_ROM_ABI_SOURCES.md](HI3861L_ROM_ABI_SOURCES.md)。


## Host SDIO follow-up（2026-10-26 驗收修正）

Host指令支持offset0x30/0x50讀取、block+0x10 byte<<5、zero/64與block+8比較。
CPU offset+0x100映射仍為候選；total相等仍需非空列表，空列表回-22。
HCC strip僅在old_len>=header_len發生，短路徑不advance但仍讀field12。
修正後154 tests，詳見[host驗收](HI3861L_HOST_ACCEPTANCE_2026-10-26.md)與
[最新host文件](HI3861L_SDIO_HOST_CONSUMER.md)。
