> **2026-10-25驗收修正：** 兩張callback表改由stack stores重建；completion需保留null/default/missing-callback條件；reader負面結果只限已掃pattern；serializer補回tail。詳見[驗收](HI3861L_SUBMIT_ACCEPTANCE_2026-10-25.md)。

# Hi3861L submit 初始化、控制區與 completion 連接圖

> 對象：BMW1 門鈴，fw `48.101.170.15`，Hi3861L RISC-V code slice  
> 範圍：純本機靜態；沒有連線相機、沒有執行 MCU、沒有 RAM/ROM dump、沒有 wire capture  
> 證據等級：**L2（static + reproducible）**；runtime observed = 空  
> 分析程式：[`hi3861l_submit_completion.py`](../research/firmware/hi3861l_submit_completion.py)  
> 機器證據：[`submit_completion_evidence.json`](../research/firmware/submit_completion_evidence.json)  
> 最小反組譯：[`submit_completion_disassembly.asm`](../research/firmware/submit_completion_disassembly.asm)  
> 回歸測試：[`test_hi3861l_submit_completion.py`](../research/firmware/tests/test_hi3861l_submit_completion.py)  
> 已驗收基線：[`HI3861L_PENDING_ACCEPTANCE_2026-10-25.md`](HI3861L_PENDING_ACCEPTANCE_2026-10-25.md)、[`HI3861L_PENDING_CONSUMER.md`](HI3861L_PENDING_CONSUMER.md)

---

## 0. 結論

本輪建立了可審查的 **pending table → submit / serializer / completion** 連接圖。最重要的結論是：

1. **`0x490e20` 不讀 `0xebd00`。** 它只接收 consumer 給的 descriptor `s1`，copy 0x58 bytes 到 `0x11b5a0`，再寫 `0x11b830` total 與 `0x40340140..` packed counts。`0xebd00` 的 node/span 是由 **另外兩個 callback** 讀取：`0x48d5b2`（serializer）與 `0x48d296`（completion pump）。
2. **`0x48d5b2` 是已證的 CPU 路徑，會把 table entry 的 node+0/node+4 交給 `0x48d560 → 0x3f2b5e`。** `0x48d560` 讀 node+0（H）與 node+4（span），以 callback 提供的 destination/index 建立 descriptor-like entry。這是 table node 位址通往 CPU/transport 的已證 local path；但 callback 的觸發事件在 ROM，尚未證明。
3. **completion 的非null且callee正常返回路徑可接到 free pool：** `0x48d296` → channel+0x10（`0x48ce78`）→ type dispatch → `0x48dca4` append node 到 `0xec7e0` free list。pump 在callback正常返回後清table entry+0xc；channel/callback缺少時也會清entry，最後清 table count/total；沒有觀察到 lock 或 reentrancy guard。
4. **控制區沒有完整的 local init/read。** `0x11b5a0`/`0x11b800` 在 BSS1；已識別submit writer，其他定址方式的local reader未排除。`0x4034013c` 另有一個常數 `0x15` writer（`0x4832e4`），submit 的 pointer write 在目前 flag0 路徑被跳過。硬體/ROM 是否讀取這些位置，仍未證。
5. **沒有 wire frame**；最後已證 CPU 站點是 submit 的 control stores 與 callback/table 的 local data movement，不是已觀測的 DMA/SDIO 傳輸。

---

## 1. 座標與輸入

| 輸入 | SHA-256 |
|---|---|
| `research/firmware/analysis/hi3861_code.bin` | `e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7` |
| `research/firmware/rootfs_extract/usr/bin/encoder` | `023518f571e323a16fe5d773e26e09866b4eed43f4fb0c1618d3283582ff57c5` |

```text
runtime = 0x40d3c0 + image offset
```

下列 key sites 的 bytes/image 都保存在 `submit_completion_evidence.json.sites`；本文只列代表值。

---

## 2. 控制區初始化與 reader/writer

### 2.1 `0x11b5a0` / `0x11b800` / `0x11b830`

| 位址 | 類別 | local 證據 | 結論 |
|---|---|---|---|
| `0x11b5a0` | BSS1 | 只有 `0x490e42 l.li a0,0x11b5a0`，copy 0x58 bytes | submit 的 descriptor snapshot destination；**未由目前pattern建立其他reader** |
| `0x11b800` | BSS1 | 只有 `0x490e54 l.li a4,0x11b800`；`0x490e5a sw a5,0x30(a4)` | 只作 `+0x30` base；**未由目前pattern建立其他reader** |
| `0x11b830` | BSS1+0x30 | 沒有 exact literal/GP ref；只有上述 `+0x30` store | total 的 write-only local view |

`0x11b5a0` 與 `0x11b800` 都落在 BSS1 `0x11a9c0..0x11d7b4`，由啟動 BSS clear 覆蓋（`hi3861l_memmap.json` 的 `chosen.bss_clears`）；這是 **layout + startup model**，不是 runtime 觀察。

Submit 的 copy：

```asm
490e3a  addi a3, zero, 0x58
490e3e  addi a1, zero, 0x58
490e42  l.li a0, 0x11b5a0
490e48  jal 0x3fb822
```

bytes：`93068005`、`93058005`、`1f05a0b51100`、`efa0b69d`；image `0x83a7a/0x83a7e/0x83a82/0x83a88`。  
`0x3fb822` 是 ROM copy-like；copy success/synchronous byte copy 是假設，未觀察。

exact l.li、halfword-aligned raw u32與signed12可表示的GP text掃描只提供候選，不能排除LUI/AUIPC形成的pointer、alias/indirect access或ROM reader。`0x11b5a0`/`0x11b800` 的硬體消費路徑仍是缺口。

### 2.2 `0x4034013c`、`0x40340140`

`0x4034013c` 有兩個 local writer：

```asm
4832e4  l.li a5, 0x4034013c
4832ea  c.li a4, 0x15
4832ec  c.sw a4, 0(a5)
```

bytes：`9f073c013440`、`5547`、`98c3`；image `0x75f24/0x75f2a/0x75f2c`。  
這個 writer 位於 `0x483246`；`0x483246` 先經過數個 ROM 呼叫/錯誤檢查，成功後才寫 `0x15`；caller 是 `0x487048`。這是「常數 command/control-like writer」，不是已證的 descriptor base 初始化。

另一個 writer 只在 submit flag `s1+0x10 == 1`：

```asm
490e66  lw a4, 0xc(s0)
490e68  l.li a5, 0x4034013c
490e6e  sw a4, 0(a5)
```

bytes：`5844`、`9f073c013440`、`98c3`；image `0x83aa6/0x83aa8/0x83aae`。  
目前 consumer descriptor `+0x10 == 0`，所以這條 pointer store **不執行**。

`0x40340140` 只有 submit 的 count loop：

```asm
490e9a  l.li a4, 0x40340140
490e90  sw a2, 0(a3)
```

bytes：`1f0740013440`、`90c2`；image `0x83ada/0x83ad0`。未由目前pattern建立其他init/reader。

**結論：** `0x4034013c` 同時有常數 `0x15` writer 與條件式 pointer writer；不能直接命名為 DMA base/descriptor register。`0x40340140` 只有 packed count writes；硬體語義未證。

---

## 3. Callback 表與註冊

`0x48dcb8` 在第一個 init 建立 7-entry callback table：

| slot | callback | role（依 local code） | store site |
|---:|---|---|---|
| `sp+0x00` | `0x48d5b2` | serializer `0xebd00` | `0x48dd70` |
| `sp+0x04` | `0x48d296` | completion pump `0xebd00` | `0x48dd68` |
| `sp+0x08` | `0x48d20c` | log/error-like | `0x48dd90` |
| `sp+0x0c` | `0x48d7e0` | serializer `0xebae4` | `0x48dd78` |
| `sp+0x10` | `0x48d946` | counter/status-like | `0x48dd80` |
| `sp+0x14` | `0x48db96` | event/status setter（G） | `0x48dd88` |
| `sp+0x18` | `0x48d21e` | channel+0x1c callback | `0x48dd9a` |

`0x48dd92 a0=sp`；`0x48dd9c jal 0x3f29de`。bytes：`0a85`、`ef4036c4`；image `0x809d2/0x809dc`。

第二個 init `0x48dde2` 在 `sp+0x10` 建同一順序的 7 entries，`0x48de2c jal 0x3f29de`；bytes `ef4036bb`，image `0x80a6c`。兩張表的 callback 位址完全相同（`callback_slots_same` check）。

`0x3f29de` 是 ROM。local 只證：

- callback table pointer 在 `a0`；
- 7 個 function pointer 的順序；
- 註冊 call site（0x48dd9c / 0x48de2c）。

**未證：** event IDs、第二個 argument/handle、哪些硬體/協定事件會呼叫 slot0/1。`0x48d5b2` 與 `0x48d296` **未建立local direct caller完整清單**；因此「何時執行」仍是 ROM-dependent。

---

## 4. Serializer callback `0x48d5b2`

`0x48d5b2` 是 slot0；它讀 table `0xebd00`：

```asm
48d5c0  l.li s0, 0xebd00
48d5c8  lw a5, 0(s0)        ; count
48d5de  lw a4, 4(s0)        ; total
...
48d630  slli a5, s3, 3
48d636  lw a4, 0xc(a5)      ; node
48d63a  lw a2, 8(a5)        ; table span
48d63c  lw a3, 0xc(a5)      ; node
48d642  jal 0x48d560
```

如果 count==0，return 0。total 大於 `0x1ff` 時 align `0x200`，否則 align 4；padding 由 `0x48d614 -> 0x3f2b9c`，最後 `0x48d61c -> 0x3f2b86`，return `sp+8` 的 index。

`0x48d560`（entry helper）：

```asm
48d57c  c.lbu a5, 21(s0)    ; node+0x15 block count
48d582  lw a1, 0(s1)        ; index
48d58c  sw a5, 0(s1)        ; index++
48d58e  lw a3, 4(s2)        ; node+4 span
48d592  lw a2, 0(s2)        ; node+0 H
48d598  jal 0x3f2b5e        ; (dest=s4, index, H, span)
```

bytes：`5c38`、`8c40`、`9cc0`、`83264900`、`03260900`、`ef5066dc`；image `0x801bc/0x801c2/0x801c8/0x801ce/0x801d2/0x801d8`。

判讀：

- index **每個emitted block加1**，目前type0一個node一個block，並非一般情況每node只加1；這支持 `0x3f2b5e(dest,index,ptr,len)` 是 descriptor/list append-like，不是單純 `memcpy(dest,ptr,len)`。
- 傳入的 `a2` 是 table+8 span，但 `0x48d560` 的 normal path **重新讀 node+4** 當 descriptor length；table+8 只用於 total/padding。若 table span 與 node+4 不一致，descriptor 長度以 node+4 為準。
- `0x48d5b2` 不清 table；它只讀。
- callback 的 destination `a1` 由外部提供；實際caller/事件與destination/硬體用途未證。
- `0x3f2b5e`/`0x3f2b9c`/`0x3f2b86` 都是 ROM；精確 ABI/實作未取得。

`0x48d7e0`（slot3）使用 table `0xebae4`，同樣呼叫 `0x48d560`；它不是 `0xebd00` pending table。

---

## 5. Completion pump `0x48d296`

slot1，讀 `0xebd00`：

```asm
48d2a4  l.li s0, 0xebd00
48d2b8  lw a5, 0(s0)        ; count
48d2fe  lw a5, 0x10(a5)     ; channel+0x10
48d306  lw a0, 0xc(a4)      ; table entry node
48d308  c.jalr a5           ; callback(node)
48d30c  sw zero, 0xc(s2)    ; clear entry pointer
```

`0xeb250` channel table 的 `+0x10` 已知是 `0x48ce78`（copy4 data `0x4a166c`；raw `0x48ce78`）。

loop 結束：

```asm
48d2be  sw zero, 4(s0)      ; table total = 0
48d2c4  sw zero, 0(s0)      ; table count = 0
48d2c8  jal 0x3f2fce        ; status-like
48d2d2  jal 0x3f3000        ; status-update-like
48d2de  lw a5, 8(0xeb2b0)   ; pending count
48d2e0  jal 0x48e092        ; sem give-like if nonzero
```

bytes：`23220400`、`23200400`、`ef5076d0`、`ef50f6d2`、`ef00305b`；image `0x7fefe/0x7ff04/0x7ff08/0x7ff12/0x7ff20`。

`0x48ce78` completion callback：

- `node+0x14` type dispatch（0/1/2/3/default）。
- null node於0x48ce78直接return，沒有pool append。非null type0..3各呼叫不同resource-like helper，正常返回才到0x48ce98→0x48dca4；未知type跳過resource helper，直接append node。
- `0x48dca4` 把 node append 到 free list `0xec7e0`（`0x48dcaa l.li a0,0xec7e0`、`0x48dcb0 -> 0x48d31a`）。
- pump 在 callback 返回後才清 entry；callback return value 沒有檢查。
- 受審local blocks未建立完整lock/refcount/reentrancy保護；外層鎖或ROM事件序列化未排除，未證實可重入漏洞。

---

## 6. 兩條 table reader 與 ownership

| 路徑 | table | node 使用 | 清除 table | 觸發 |
|---|---|---|---|---|
| serializer `0x48d5b2` | `0xebd00` | node+0/node+4 → `0x3f2b5e` | 否 | slot0 callback；事件 ROM |
| completion `0x48d296` | `0xebd00` | node pointer → `0x48ce78` → free | entry+0xc，最後 count/total | slot1 callback；事件 ROM |
| direct submit `0x490e20` | **不讀** | 只讀 descriptor `s1` | 否 | consumer 直接 call |
| other serializer `0x48d7e0` | `0xebae4` | node-like +0xc/+0x10 → `0x48d560` | 否 | slot3 callback |

Ownership 狀態（conditional）：

```text
pending 0xeb2b0
  -> consumer pop: node removed, table+0xc = node; no free/relink
  -> submit: descriptor snapshot; table unchanged; return ignored
  -> serializer callback: reads table; passes node+0/4; no clear
  -> completion pump: callback frees object/node; clears entry; count/total=0
```

失敗路徑：

- `0x490e20` count>0x40 → return `0x80001280`，copy 前退出。
- copy helper 回傳非 0 → return `-1`，total/pointer/count stores 全部跳過。
- consumer 忽略 return，仍以 total 呼叫 `0x3f2af0`；沒有 relink/free/retry。
- completion callback return 未檢查，entry 仍會被清；callback 失敗/重入行為未證。

因此「submit 失敗一定丟包」或「completion 一定成功」都不成立；只知道 **控制流與 local stores**。

---

## 7. 連接圖：區分call、資料讀取與未知觸發

```mermaid
flowchart TD
 P[pending 0xeb2b0] -->|pop| C[consumer 0x48da66]
 C -->|stores| T[table 0xebd00]
 C -->|descriptor參數| S[submit 0x490e20]
 S -->|copy請求與成功後stores| R[控制區]
 T -.資料讀取.-> Z[serializer 0x48d5b2]
 Z -->|direct call ABI未知| A[ROM 0x3f2b5e]
 T -.資料讀取.-> M[pump 0x48d296]
 M -->|channel及callback非null| F[completion 0x48ce78]
 F -->|node非null且helper返回| Q[pool 0xec7e0]
 G[外部registration-like helper] -.pointer已傳入 觸發未證.-> Z
 G -.pointer已傳入 觸發未證.-> M
 R -.硬體reader未知.-> H[hardware未證]
```

submit接descriptor參數，不把「table沒有顯式direct read」畫成一條執行邊。
JSON v3使用統一node IDs；每條edge的兩端都在nodes清單，negative observations另列。
局部callback模型僅解釋已知指令和分支，不執行ROM；helper正常返回及compiler ABI是顯式假設。

---

## 8. 證據等級

| 項目 | 等級 |
|---|---|
| control region local refs/writers | L2 static |
| callback table order + registration calls | L2 static |
| serializer table/node+0/node+4 path | L2 static |
| pump → callback → free list | L2 static control flow |
| submit descriptor snapshot/stores | L2 static |
| submit/copy success + synchronous copy | 假設（ROM helper 未實作） |
| `0x3f2b5e` descriptor/list ABI | inferred |
| `0x3f29de` event registration/trigger | ROM-dependent |
| hardware reads 0x11b5a0/0x40340140 | inferred / unknown |
| wire frame / runtime | **空** |

`0x3f3032`（descriptor get）、`0x3f2af0`（post）、`0x3f2b5e/0x3f2b86/0x3f2b9c`、`0x3f29de`、`0x3f4d40` 都是 ROM；本輪沒有它們的 bytes，沒有命名其 API。

**外部相容 SDK：** 本機 workspace 沒有找到 OpenHarmony/Hi3861 SDK 或 register header；本輪沒有抓取外部來源，因此不把 `0x4034013c`/`0x40340140` 命名為 DMA/SDIO 寄存器。若未來使用，必須記錄 commit、檔案 SHA 與 target 特徵比對。

---

## 9. 未解與最小 artifact

未解：

- `0x48d5b2`/`0x48d296` 的 event ID、callback argument、觸發時序；`0x3f29de` ROM dispatcher 未取得。
- `0x3f2b5e` 是 descriptor append、DMA list add、或其他格式？目前只能由 index 每次 +1 及四個 args 推論。
- `0x11b5a0`/`0x11b800`/`0x11b830` 的reader；目前方法未建立，其他CPU定址/ROM/hardware路徑未排除。
- `0x4034013c` 的常數 `0x15` writer 與條件 pointer writer 是否是同一種 register/命令；未證。
- pump 與 serializer 的 exclusive ownership、重入、double callback/free；沒有 lock 證據。
- submit 失敗後 stale `0x11b5a0`/`0x11b830` 是否被硬體讀取；未證。
- wire frame/DMA completion 時序。

優先補證據的方向：以公開相容SDK/ROM symbol map核對0x3f29de、
0x3f2b5e/0x3f2b86/0x3f2b9c、0x3f3032/0x3f2af0的ABI與版本對應。
先做來源/版本矩陣與target anchors，再提出最小缺失artifact；
未有對應物證前維持API名稱與硬體時序未知。這輪不採集實機。

下一輪請使用[ROM ABI接手Prompt](HI3861L_ROM_ABI_NEXT_PROMPT_2026-10-25.md)。

---

## 10. 重跑與測試

```bash
python3 research/firmware/hi3861l_submit_completion.py
python3 -m unittest discover -s research/firmware/tests -v
python3 research/firmware/validate_hi3861l_acceptance.py \
  --out-dir research/firmware/acceptance_submit_completion
```

驗收後 **100 tests / OK**（baseline75 + submit/completion25）。Mutation 會拒絕：

- serializer 把 node+0 當 span、node+4 當 header；
- table entry +8/+0xc 讀錯；
- pump 清錯 base；
- completion free target 改掉；
- callback slot0 改到別的位置；
- submit copy target 改掉；
- `0x4034013c` 常數 `0x15` 改成 `0x16`；
- `--force-check-failure` 仍回傳 1。

原始 firmware/code/encoder SHA 前後不變；validation 記錄 15 runs、6個forced failure、100 tests。


## 2026-10-25 驗收補充

兩張callback表均以各自的l.li/c.swsp/c.mv或c.addi4spn重建，trace在JSON；
第二張不再由第一張的手填清單複製。serializer範圍補至0x48d650（exclusive），
包含0x48d64c的restore-tail jump。normal index每block加1；
special sentinel node0xebac0路徑保留獨立處理，不宣稱一般ROM helper格式已證。

缺少channel或callback時，0x48d308被跳過但0x48d30c仍清table entry；
因此清entry不等於resource已被free。callback正常返回、resource helper實際效果及全域互斥均保留假設。


## 2026-10-25 ROM ABI 來源 follow-up

公開 OpenHarmony 3.2-Beta1 Hi3861 SDK 對上本圖的多個關鍵點：`0x490e20`=`hi_sdio_write_extendinfo`，`0x11b5a0`=`g_extend_func_info`，`0x11b800`=`g_sdio_info`，`0x4034013c/140`=SDIO FUN1 credit/extend；callback 7 slots 與 `hi_sdio_intcallback` 同序。`0x3f29de`/`0x3f2b5e`/`0x3f2b86`/`0x3f2b9c`/`0x3f2af0`/`0x3f3032` 仍是候選，因為沒有 ROM map/bytes；舊版以 5-vs-4 args 排除 `memcpy_s`/`memset_s` 的結論已撤回：SDK caller 的 `memcpy_s` relocation 同樣只見 a0–a3 設定；`0x3fb822` 恢復候選、`0x3fb8e0` 未定。callback 事件名稱依 ROM registration 候選成立，尚無 target dispatch 證據。本輪修正後 122 tests，詳見 [HI3861L_ROM_ABI_SOURCES.md](HI3861L_ROM_ABI_SOURCES.md)。
