# Hi3861L MCU → host payload roundtrip（2026-10-26 驗收修正版）

TARGET：T5 code SHA-256 `e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7`；
T4 hichannel.ko SHA-256 `49b0351904c6eb469652f28e7b96384a3dbbdca99d412aa9090d7bf7e9ef8441`。
MODE：static，沒有裝置連線、命令、ROM dump、寫入或target code執行。

## 結論

**G_pointer=G_header=0x40、type1的合成相容性可保留，但不能說端到端實機已閉合。**
原報告將wrapper writer列為外部缺口不成立：同一份module內已有完整mode0 constructor。
原`same_bytes`只是range equality布林運算，沒有搬移或比較application bytes；修正版才建立合成buffer比較。

必須分開三件事：

1. **本地L2：** 成功mode0 constructor初始化 `wrapper[0]=skb.data`、`wrapper[8]=skb`、`wrapper[4]=skb.len`。
2. **合成模型：** 在聲明的transfer條件下，host stream offset64對應MCU application offset64，sink bytes與輸入相同。
3. **lifetime/SG驗收修正：** 本地constructor與SG欄位讀取成立；後續固定register的sw掃描是0，但不覆蓋alias、sb/sh或callee寫入，**不能消除constructor後不變性假設**。Parser還會更新skb長度／data。a2=0是讀取方向selector，不是entry count。callback inventory已修正：W+0x14在constructor綁到local hcc_adapt_mem_free；eviction callback收到W_old，非W[0]。Type1/mode0在parser入口排除兩個callback，但入口前保存與queue ownership仍有條件。W_new/W_old/W_cleanup的ownership已分欄；W_old destructor會release一個S_old引用並free W_old（API效果仍有ABI條件）；W_old/W_new分離、backing與callback保存、queue disjoint仍未證。S_old=S_new本身不代表S_new失效。

MCU `H_mcu` 與host `D_host` 屬不同位址空間，**不主張數值相等**。
模型的0只代表byte-stream origin。需要的是host offset0的bytes對應MCU從H_mcu開始的bytes。

## 本地wrapper writer與ops接線

下列host座標為ET_REL `.text` section offset；file offset另加0x60，不是runtime VA。

```text
hcc_adapt_init(0x6988)
  a0 = .data+0x120 = g_hcc_bus_opt
  -> hcc_host_init
     handler+0x3b0 = g_hcc_bus_opt              [0x4330]
     oal_sdio_init(..., .data+0x114=g_bus_ops)  [0x41a8 / delay0x41ac]
       -> oal_sdio_init_module
          ctx+0x0c = g_bus_ops                  [0xbfa0]

oal_sdio_build_rx_list
  a1=0                                         [0x9898, allocator mode0]
  call *(ctx+0x0c+4)                           [0x98a8/ac/b0]
  .data+0x118 -> hcc_alloc_unc_buf(0x1cfc)
  -> g_hcc_host_handler->+0x3b0->+0x18
  .data+0x138 -> hcc_adapt_alloc_unc_buf(0x63e4)
  -> __netdev_alloc_skb / skb_put(span)
  -> hcc_structure_conversion(skb,mode=0)       [0x6444 / delay0x6448]
```

資料指標是 **R_MIPS_32 section-symbol + addend**，不是named function relocation：
`.data+0x118` raw0x1cfc與`.data+0x138` raw0x63e4都指向.text內函式。
只搜尋`oal_sdio_transfer_register`的named caller會漏掉上述初始化；
`0xbfa0`直接寫ops欄位，不需要呼叫那個exported setter。

constructor的成功mode0分支：

```asm
6310 lw v0,0xa4(s2) ; s2=skb
6314 sw v0,0(s0)    ; s0=wrapper, wrapper.header=skb.data
6318 lw v0,0x50(s2)
631c sw s2,8(s0)    ; wrapper.netbuf=skb
6320 sw v0,4(s0)    ; wrapper.length=skb.len
6324 sw zero,0xc(s0); wrapper.mode=0
```

mode1走0x63ac等另一分支，不套用mode0身分。
證據：[wrapper helper](../research/firmware/hi3861l_wrapper_identity.py)；
[獨立Capstone](../research/firmware/acceptance_roundtrip_review_20261026/local_wrapper_capstone.asm)。
helper保存8個函式fingerprint、32個指令word與relocation解析，並執行6條constructor load/store。
這是審查過的窄範圍證據，不是通用MIPS emulator或跨全部路徑的不變性證明。

## Producer與host欄位

MCU：0x48d10c載P；0x48d110得H=P-G_pointer；0x48d12a回存H。
node+4=align_up(L+G_pointer,32)，不是H+L。
header builder0x48d436的最終byte stores為0x48d4bc/4c4/496/488。

```text
raw=(G_header-opt8-4)&0xff
encoded=raw&0x3f
b0 low4=opt4 low4; b0 bits4..6=opt0 low3; b0 bit7=raw bit0
b1 low5=(raw>>1)&31; b1 high3保留舊值
b2 low4=seq low4; b2 high4=L low4; b3=(L>>4) low8
```

send0x48d132..13e讀寫byte1，以0x48d138的mask清bits5/6；修正版直接執行此指令slice，
沒有再用固定`prev[1]&=0x9f`取代。header builder仍由既有instruction arithmetic interpreter產生。

Host：type=(b0>>4)&7，header_len=64+((b1>>5)&3)，field12=(b2>>4)|(b3<<4)。
0x5e30/34判old_len是否足夠；normal才在0x5ef0..5f00advance data；
short不advance但仍取field12。type1 sink使用目前data與field12。
同一opcode若換錯destination register也不算相同語義；現在核對完整25個HCC word。

## 合成案例與限制

每個案例先要求`len(app)==declared_length`，再建立具體合成byte stream：
application複製到offsetG_pointer，header寫offset0，padding以**人造0xcc**填充。
依host模型算出sink range並切片，實際比較bytes。這仍是合成比較，不是runtime capture。
若transfer origin/copy/ADMA或wrapper關係未知，synthetic比較為unknown。

| 案例 | header | MCU app offset / host sink offset | 結果 |
|---|---|---|---|
| version180a68a6，G0x40 | 101e4000 | 64 / 64，L4 | conditional-compatible |
| wakeup/reset示例，G0x40 | 101e2000 | 64 / 64，L2 | conditional-compatible |
| G0x18 | 100a4000 | 24 / 0（short） | 前提內不相容；未見此setter值 |
| G0x24 | 10104000 | 36 / 64 | 前提內不相容；有setter值，但完整模式可達性待證 |
| G0x80 | 101e4000 | 128 / 64 | 算術反例；不代表send可達 |
| Gp0x40/Gh0x24 | 10104000 | 64 / 64 | range相同但getter/header metadata條件不自洽 |
| opt8=1 | 901d4000 | 64 / 64 | 合成相容；caller使用此option待證 |
| 舊byte1=0x60但略過preclear | 107e4000 | 64 / 67 | 獨立算術反例；不是已證send可達路徑 |
| field12=0x30，netbuf_len0x60 | 101e0003 | 64 / 64，L48 | 超過logical netbuf length，未證physical overread |

最後一例改成真的48-byte application；node span應為**0x80**，不是舊表0x70。
合成backing有128B，sink[64,112)仍在backing內，卻超過logical len96。
因此標`conditional-length-exceeds-netbuf`，不再稱`conditional-overread`。
實際capacity、SG copy與caller invariant未證時，不能從len欄位推論physical越界或漏洞。

`header_offset_consistent`是保守複合條件（getter相同、raw未截斷且encoded公式對上），
不是對所有wraparound／任意option值宣稱一般數學iff。

## 證據等級、驗證與後續

L2：兩端指令／relocation、local成功mode0 writer、指定register的直接sw陰性掃描、SG來源wrapper+0/+4與多entry算術、可重跑合成bytes比較。
條件式／L1：constructor後alias／callee與callback target保存條件、queue ownership、跨處理器stream、ROM copy/ADMA、實際kernel ABI／DMA與alignment。
L0：本輪沒有runtime/wire，也沒有對相機送命令。

矩陣：[roundtrip v7](../research/firmware/payload_roundtrip_evidence.json)、
[alias effects v2](../research/firmware/alias_effects_evidence.json)。
本輪基線247 tests，修正後258 tests；runner27 runs、12 forced failures均符合預期，四input SHA前後一致：
[validation](../research/firmware/acceptance_ownership_review_20261026/validation.json)。

[最新驗收](HI3861L_OWNERSHIP_ACCEPTANCE_2026-10-26.md)；
[接手修正Prompt](HI3861L_REFERENCE_LIFETIME_CORRECTION_PROMPT_2026-10-26.md)。

---

## Lifetime / SG驗收修正版

**局部L2可接受；「已消除host lifetime假設」不通過。**

### 可直接支持的資料流

- 成功mode0：0x6314 wrapper+0=skb.data，0x631c wrapper+8=skb，0x6320 wrapper+4=skb.len。
- 0x6430的skb_put(span)及0x6444 conversion(...,0)有實際HI/LO/call/delay證據；
  skb初始len=0及kernel函式效果仍是ABI條件，constructor局部len來源可推得。
- SG首entry：0x94f0 `lw t0,-24(v0)`，0x9500 `lw t1,-20(v0)`，v0為list node=wrapper+24。
- 後續entry：0x9524 `lw t0,0(v1)`、0x9534 `lw t1,4(v1)`；
  0x9584/88/8c前進list，0x9590由current wrapper+4 reload累加total，0x9594決定繼續。
- 0x95c8 call transfer_scatt，delay0x95cc送a3=SG array；0x90fc call MMC builder，
  delay0x9100送a3；0x8da0 call mmc_wait_for_req。
- 0x3644實際decoded target=0x3a18。這支持特定failure分支進cleanup，並非完整callee/queue安全證明。

新增`sg_source_model`以合成wrapper/list memory執行上述load/addiu/addu，
測1/2/31/32 entries及混合長度，實際比較每entry destination/length與total。
它不執行physical page轉換、kernel DMA、allocation或所有error branches。

### Selector與request方向

0x3640的a2=0一路傳到MMC builder；0x8cd8保存selector，
0x8d10/14決定request bit31，0x8d5c/60/64決定data flags。
本機指令模型結果：selector0→bit31=0、flags0x200；selector1→bit31=1、flags0x100。
這與upstream Linux v3.10的[MMC_DATA_READ/WRITE](https://raw.githubusercontent.com/torvalds/linux/v3.10/include/linux/mmc/core.h)
及[CMD53 argument bit31](https://raw.githubusercontent.com/torvalds/linux/v3.10/include/linux/mmc/sdio.h)定義相符。
這是來源對照，不代表target kernel struct layout或實際DMA已驗證。
entry count另由list+8（0x9488）及loop計數取得；不能稱a2為count。

### 陰性掃描的實際覆蓋

`stores()`只找SW opcode、指定base register、offset0/4/8：

| function | register / start |
|---|---|
| build_rx_list | r17 / 0x98bc |
| transfer_rx_data_handler | r16 / 0x36b8 |
| transfer_rx_handler | r17 / 0x1f74 |
| adapt_rx_data_process | r4入口及r16 / 0x5e0c |

結果0只代表這些pattern沒有命中。其他register alias、SB/SH、間接指標、
callback、kernel API、副作用與不在列表內的函式都不在證明範圍。
列出更多函式於coverage，也不會自動把它們變成alias分析。
因此`post_constructor_alias_and_callback_preservation`現在明列為roundtrip假設。
Parser會在0x5efc/5f00、0x5e50或0x5f18寫skb+0x50/+0xa4，不能統稱parser只讀。

### Callback與callee驗收修正

舊`0x37bc`標示有兩個問題：它只是branch，而且此時fp的header pointer身分已被覆寫。
0x3774從RX list node減0x18得到W_old；0x37d0載callback、0x37d4 jalr，
delay0x37d8把W_old送入a0。W_old是否與當前新收W_new分離，仍需queue ownership條件。

| callback load | 實際call / delay | receiver | guard |
|---|---|---|---|
| 0x5dd8 | 0x5ddc / 0x5de0 | W_current | parser入口type>=3 |
| 0x5ec4 | 0x5ec8 / 0x5ecc | W_current | type<3且W.mode!=0；不是short-buffer guard |
| 0x37d0 | 0x37d4 / 0x37d8 | W_old | RX queue eviction，非header/data pointer |
| 0x3aa4 | 0x3ab0 / 0x3ab4 | W_cleanup | transfer failure cleanup |

Constructor0x6348/4c為.text section-symbol+0x56fc，0x6350寫W+0x14。
0x56fc是local `hcc_adapt_mem_free`：mode0於0x57b8讀W+8；非null時0x57c8呼叫consume_skb，
之後0x57e8 tail-call kfree(W)。這是local callsite/effect summary，kernel free語義仍為ABI條件。
若W+0x14保持constructor值，callee可定位；如果被改寫才是unknown target。

新增指令slice模型執行0x5dbc..0x5e0c的branch與delay：

- type1/mode0 →0x5e10 normal，兩個parser callback均不可達。
- type3/mode0 →0x5ddc callback。
- type1/mode1 →0x5ec8 callback。

這是**parser入口條件式**結論，不證明從constructor到入口一直保存mode／type／target。
不能把入口之後的guard當作入口前可能改寫物件的理由。

### Alias effect模型的適用範圍

舊AliasState用Python dict直接賦值，partial store會覆寫整個word，unknown call則填入虛構DEADBEEF；
這些不能當作指令語義驗證。修正版執行具體MIPS MOV/ADDIU/LW/SW/SB/SH/JALR slices：
register copy與stack spill/reload走實際encoded operands，SB/SH僅覆寫對應little-endian bytes；
不支援／未對齊存取fail closed；unknown call令tracked值為unknown，不虛構實際結果。

這些仍是**合成instruction slices**，不是對整個binary跑完CFG/alias分析。
callee_summaries及checkpoints明標為人工審查annotations；不能因摘要表與tests全綠就宣稱分析完整。

正常範例明列lifetime_assumed=true；關閉回unknown-wrapper-lifetime。
舊lifetime_stable=true不能再繞過lifetime_assumed=false；關閉stable時，輸出的有效assumption也保持一致。

[callback/guard證據](../research/firmware/alias_effects_evidence.json)、
[獨立Capstone](../research/firmware/acceptance_alias_review_20261026/callback_capstone.asm)。

### RX wrapper ownership（本輪）

物件狀態表：

| stage | wrapper | skb | 狀態 |
|---|---|---|---|
| new | W_new | S_new | constructor mode0：W0=S_new.data、W4=span、W8=S_new、W14=hcc_adapt_mem_free |
| pending temporary list | W_new | S_new | 本地RX list；尚未進handler queue |
| RX queue | W_new | S_new | 0x37f0..0x3804只寫W_new+0x18/+0x1c |
| evicted | W_old | S_old | 0x3758取handler list；0x3774 W_old=node-0x18 |
| cleanup | W_cleanup | S_cleanup | 0x3a54 W_cleanup=node-0x18；transfer error |
| parser | W_new | S_new | type1/mode0入口；parser之後寫S+0x50/+0xa4 |

精確指令：

```text
36b8 addiu $16,$3,-0x18       W_new
3758 lw   $3,0xfc($17)        W_old list head
3760 beq  $3,$4,0x3798        empty
3774 addiu $30,$3,-0x18       W_old
3780/84 lw next/prev
3790/94 unlink
37bc beqz $30,0x37dc
37d0 lw   $2,0x14($30)        W_old+0x14 target
37d4 jalr $2
37d8 addu $4,$30,$0           receiver W_old
37f0..3804 queue W_new+0x18/+0x1c
3644 error -> 0x3a18
3a54 addiu $16,$3,-0x18       W_cleanup
3aa4 lw   $2,0x14($16)
3ab0 jalr $2
3ab4 addu $4,$16,$0           receiver W_cleanup
```

Destructor binding：

```text
6348/634c .text section-symbol +0x56fc
6350 sw $2,0x14($16)
56fc hcc_adapt_mem_free
5714 lw W+0xc
mode0: 57b8 lw W+8; 57c8 consume_skb; 57d0/57e8 kfree(W)
mode1: 57f0 lw W+0; kfree(W+0); kfree(W)
other: kfree(W); null: return
```

W_old destructor在callee內呼叫`consume_skb(S_old)`後`kfree(W_old)`，隨後返回caller。
Caller可繼續將另一個W_new入queue；callee內沒有parser不等於全域parser不可達。
mode1的data free在0x5800；之後由0x581c tail free W；data為null時經0x57f8跳到0x57d8/57e8。

### skb引用與backing（ownership驗收更正）

公開[Linux v3.10 skbuff.c](https://raw.githubusercontent.com/torvalds/linux/v3.10/net/core/skbuff.c)
的`consume_skb`只在最後引用時回收skb；`users>1`的單次consume減少引用後直接返回。
這是source-family對照，尚未證明本機kernel實作／ABI及實際引用數。
`users`是skb object引用；`dataref`是backing引用。不同skb object也可共享backing，
所以`S_old != S_new`不能同時當成「data buffer不共享」的證明。

| 合成條件 | 判定 | 能支持的範圍 |
|---|---|---|
| W_old=W_new、target保存、free ABI假設成立 | incompatible-wrapper-eviction | wrapper回收後不能安全使用；不宣稱機器控制流不可達 |
| S_old=S_new、users未知或引用API語義未假設 | unknown-skb-reference-lifetime | 不知道單次consume後是否仍live |
| S_old=S_new、users=1、明列source-family語義假設 | incompatible-skb-last-reference | skb object最後引用釋放；backing不一定同時回收 |
| S_old=S_new、users=2、同一語義假設且無其他consumer | conditional-shared-skb-retained | object仍live；不支持payload相容或metadata穩定 |
| callback target改寫 | unknown-destructor-target | 原destructor效果不能沿用 |
| cleanup後注入同一wrapper送parser | incompatible-cleanup-reuse | 假想重用已回收wrapper；不是本檔CFG有此edge的證據 |
| 真實transfer-error分流的模型案例 | no-sink-transfer-failure | 與cleanup誤用注入分開 |
| parser type>=3或mode!=0 | different-parser-guard | 只約束parser入口 |
| ownership未假設 | unknown-ownership | 無法主張安全分離 |

`OwnedState`及`consume_effect`是isolated API effect的合成fixture，沒有執行destructor、kernel或完整CFG。
引用數是明列輸入；預設不假設API語義。users=1分支中的users_after=0只表示邏輯剩餘引用，
不是宣稱source會先向即將回收的object寫入零。
即使users=2仍live，模型也不會產生conditional-compatible或same_bytes=true。

正常分離案例保留`lifetime_assumed=true`及`ownership_assumed=true`：

- W_new為fresh allocation，queue前不在handler+0xfc；W_old與W_new不同。
- 本地RX list與handler queue disjoint，W_old先unlink再callback，mutation有足夠serialization。
- S_new及backing在parser前存活；其他alias、destructor side effect與callee未破壞data／metadata。
- W+0x14保持constructor綁定，type/mode保持至parser入口。
- consume_skb/kfree、kernel/MMC及跨端transport符合聲明的假設。

本地list程式仍不能直接證明以上ownership、引用或concurrency條件。
[ownership helper](../research/firmware/hi3861l_ownership.py)、
[ownership v2](../research/firmware/ownership_evidence.json)、
[獨立指令與relocation](../research/firmware/acceptance_ownership_review_20261026/ownership_capstone.asm)。

### 驗收工具修正

- wrapper evidence發生error或checks為空時fail closed，撤回all(empty)=True造成的假通過。
- failure target從branch immediate解碼，非手填0x3a18；ownership helper現也採此檢查。
- ownership helper以實際word檢查mode0/mode1、constructor、queue store值及receiver完整register；named API檢查HI16/LO16/call。
- SG load檢查opcode、base及destination register，非只看offset。
- delay slot保存實際call/delay words；named call檢查HI16/LO16 type、symbol及call register。
- 追加8個reviewed function fingerprints作精確image契約，**不是不變性定理**。
- 同opcode換register、branch換target、delay參數改壞、relocation type錯誤、
  第二entry load改壞，都會在SHA bypass後失敗；matrix不再保留compatible標籤。

[host_lifetime_evidence v2](../research/firmware/host_lifetime_evidence.json)、
[alias_effects_evidence](../research/firmware/alias_effects_evidence.json)、
[ownership_evidence](../research/firmware/ownership_evidence.json)、
[roundtrip evidence v6](../research/firmware/payload_roundtrip_evidence.json)、
[獨立Capstone](../research/firmware/acceptance_lifetime_review_20261026/reviewed_capstone.asm)。

完整驗收與剩餘修正：[驗收](HI3861L_LIFETIME_ACCEPTANCE_2026-10-26.md)、
[alias/callee Prompt](HI3861L_OWNERSHIP_CORRECTION_PROMPT_2026-10-26.md)。
