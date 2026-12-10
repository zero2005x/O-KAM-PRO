# Hi3861L host SDIO consumer（2026-10-26 驗收修正版）

TARGET：T4 `research/firmware/rootfs_extract/lib/modules/3.10.14-Archon/hichannel.ko`，
SHA-256 `49b0351904c6eb469652f28e7b96384a3dbbdca99d412aa9090d7bf7e9ef8441`。
T5 code slice SHA-256 `e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7`。
MODE：static，沒有連裝置、送命令、dump、寫分區或執行 target code。

## 結論

**Host 的 block read、entry32-byte 單位、zero 終止、上限64與總長比較可接受為 L2；
跨端 address mapping、成功條件與 HCC 邊界須依以下修正。**

- `oal_sdio_do_isr` 呼叫 `sdio_memcpy_fromio(func,buf,0x30,0x50)` 是 L2。
- block `+0x10+i` 被解為 `byte<<5`，zero 停止；總長對齊後比對 block `+8`，是 L2。
- host offset 加 `0x100` 對應 CPU FUN1 offset 是雙端結構相符的**候選映射**；
  原報告以 credit/message 同名常數支持此對應，但沒有提供明確 bus/CPU translation 定義。
  因此不能將 CPU 覆蓋範圍當成純 host bytes 已證事實。
- **總長相等不等於函式成功。空列表最後回傳 -22。**
- **HCC header strip 以 netbuf length >= header_len 為條件**；短路徑不移動 data pointer，仍讀取 field12。

機器證據：[matrix v2](../research/firmware/sdio_host_consumer_evidence.json)。
完整驗收：[HI3861L_HOST_ACCEPTANCE_2026-10-26.md](HI3861L_HOST_ACCEPTANCE_2026-10-26.md)。

## 座標與 callsite

本 module 是 ELF32 LSB ET_REL / MIPS；`.text` file offset=0x60。
下列 address 均為 `.text` section offset，**不是 runtime VA**。

| 函式 | section offset | file offset | size |
|---|---:|---:|---:|
| oal_sdio_do_isr | 0xafb0 | 0xb010 | 0x258 |
| oal_sdio_build_rx_list | 0x9818 | 0x9878 | 0x448 |
| oal_sdio_get_credit | 0xad50 | 0xadb0 | 0x78 |
| oal_sdio_msg_irq | 0xa9e4 | 0xaa44 | 0x36c |
| oal_sdio_send_msg | 0x8090 | 0x80f0 | 0x224 |
| hcc_adapt_rx_data_process | 0x5da4 | 0x5e04 | 0x4e8 |
| hcc_transfer_rx_data_handler | 0x352c | 0x358c | 0x65c |

```asm
b068 lw    $5,0x348($16) ; destination buffer
b06c lw    $4,4($4)     ; function pointer/context
b070 lui   $2,%hi(sdio_memcpy_fromio)
b074 addiu $6,$0,0x30   ; a2 offset
b078 addiu $2,$2,%lo(sdio_memcpy_fromio)
b07c jalr  $2
b080 addiu $7,$0,0x50   ; delay slot, a3 length
```

HI16/LO16 均為 named symbol `sdio_memcpy_fromio`、addend0。
其他已確認站點：get_credit `0xad88` 讀 offset0x3c/4B；msg_irq `0xaa24`
讀0x28；send_msg `0x810c` 寫0x24。

候選 CPU 對應（以 host+0x100 假設成立為條件）：

| host function offset | CPU offset | 推定角色 |
|---:|---:|---|
| 0x30..0x7f | 0x130..0x17f | status/extend block |
| 0x38（block+8） | 0x138 | total，MCU writer 尚缺 |
| 0x3c | 0x13c | credit_info |
| 0x40（block+0x10） | 0x140 | comm_reg[0] |

MCU `hi_sdio_write_extendinfo` 把 total 寫到 RAM `g_sdio_info+0x30`，
沒有在已審查路徑中直接寫 CPU0x138；即使地址映射成立，total 發布路徑仍缺一段。

## Length 解碼與真正成功條件

指令錨點：0x9884 limit64；0x9894 lbu+0x10；0x989c shift5；
0x98a0 zero→0x992c；0x98b4 累加；0x991c index++；0x9920 limit branch。

```text
for i<64:
  b=block[0x10+i]
  if b==0: stop
  span=b<<5
  allocate and append entry (可能失敗；純數學模型假設成功)
  total+=span
aligned = align4(total) if total<512 else align512(total)
length_field_matches = aligned == u32le(block[8:12])
```

對齊完整控制流：0x992c sltiu512；0x9930 branch，delay slot0x9934 加3；
small 路徑到0x998c mask-4、0x9990 branch，**delay slot0x9994 做 AND**；
large 路徑0x9938 加511、0x993c mask-512、0x9940 AND；
0x9944 load block+8、0x9948 mismatch branch。
只列 add3/add511 常數會漏掉真正生效的 branch/delay-slot mask。

總長相等後，0x9950 load list.next；0x9954 與 sentinel XOR；0x9958 預設 v0=-22；
0x9980 `movn v0,zero,v1` 僅在 list 非空時改回0。
模型現在將 `total_matches` 與 `accepts` 分開，`accepts` 還要求非空。
這仍假設輸入 context 有效、初始列表為空、allocation/IRQ helpers 成功；沒有模擬全部錯誤恢復。

| 合成案例 | total / aligned | length field 相等 | 模型成功 |
|---|---|---|---|
| 1×span0x60 | 0x60 / 0x60 | yes | yes，依模型假設 |
| 4×span0x60 | 0x180 / 0x180 | yes | yes，依模型假設 |
| 31×span0x60 | 0xba0 / 0xc00 | yes | yes，依模型假設 |
| 32×span0x60 | 0xc00 / 0xc00 | yes | yes，依模型假設 |
| [0x20,0x40,0x60,0x80] | 0x140 / 0x140 | yes | yes，依模型假設 |
| 全零 + total0 | 0 / 0 | yes | **no，-22** |
| 64個非零 | 上限64 | 可相等 | 非空時依模型假設成功；不要求第65個zero |
| 第一項zero、後有非零 | 第一項即停止 | 可相等 | 初始空列表仍回-22 |
| 一項但 total 不符 | 不符 | no | 未模擬 mismatch cleanup，不宣稱完整return code |

原報告的 raw `[20,40,60,80]` 是**十進位**，編碼 `00 01 01 02`，
首zero使解碼為空；不是另一案例 `[0x20,0x40,0x60,0x80]`。
32-byte 對齊只是可還原的必要條件：非零byte可表達32..8160；8192會截成0。
上述 raw 範例不表示合法 producer 會送這種資料，現有 producer 是 align_up32。

Host 沒有在這個 loop 使用 MCU descriptor 的 count byte；它從zero或64推得entry數。
不代表所有其他路徑都不讀count/flag。

## HCC payload 的條件路徑

欄位：type=(b0>>4)&7，header_len=0x40+((b1>>5)&3)，field12=(b2>>4)|(b3<<4)。
這些是 host 欄位算術；不代表整體已確認 buffer 邊界安全。

```text
0x5e20: old_len = netbuf+0x50
0x5e30: short = old_len < header_len
0x5e34: if !short -> 0x5ef0
normal: data += header_len; length -= header_len  (0x5ef0..0x5f00)
        parse field12 and overwrite length      (0x5f04..0x5f18)
short:  skip data advance; parse field12         (0x5e3c..0x5e50)
type1:  call oal_send_user_msg(data,field12)      (0x5f3c, delay-slot load a0)
```

因此只有 normal strip 路徑能寫作 `oal_send_user_msg(old_data+header_len,field12)`。
short 路徑沿用原data pointer；已審查片段沒有證明 `header_len+field12<=transport_span` 的拒絕檢查。
本輪不據此宣稱可利用漏洞，因為仍缺 caller invariant、allocation、producer 可達性。
type0 走 wal_rx_data_proc；其他type另有sink，不能互套type1語義。
`span0x60` 扣header只剩0x1d..0x20是**容量算術**，不是host強制的payload長度上限。

MCU 已有 header builder `0x48d436`，不能把「本 module 沒有 MCU producer」誤寫成全專案未定位。
接下來需串 wrapper header pointer、netbuf data pointer 與 MCU H/P，才能確認真正 application 起點。

## 工具、測試與覆蓋

修正版保存25個 length/list return word錨點、25個HCC branch/strip/field錨點。
Capstone獨立disassembly：
[independent_capstone.asm](../research/firmware/acceptance_host_review_20261026/independent_capstone.asm)。
解析器是窄範圍fingerprint及本機算術模型，不是通用MIPS emulator或形式等價證明。

修正 indirect-call register clobber、非零addend、參數常數被load覆寫仍殘留的問題；
relocation依section篩選。call解析只涵蓋24-byte named HI/LO window；args只涵蓋32-byte直線窗口。
scan只列八個函式，不含全部alias/indirect或其他函式；`direct_extend_hits=[]` 是範圍內陰性結果。

原mutation只測SHA拒絕；新增可測試的hash bypass（CLI仍強制SHA），
現在能確認shift、limit、zero branch、total field、mask、loop branch、HCC gate改壞後，語義錨點也會失敗。

基線144 tests；修正後154 tests。完整runner19 runs、8 forced failures；
firmware、MCU、encoder、**hichannel.ko** 四個input SHA前後一致。
[驗證紀錄](../research/firmware/acceptance_host_review_20261026/validation.json)。

下一輪：[producer→host payload Prompt](HI3861L_PAYLOAD_ROUNDTRIP_NEXT_PROMPT_2026-10-26.md)。

## Payload roundtrip驗收修正（2026-10-26）

本輪roundtrip已驗收修正：local mode0 wrapper writer在hcc_structure_conversion 0x6314，
ops table也有本地初始化；外部wrapper缺口敘述撤回。MCU與host採不同位址空間的stream座標，
合成模型已materialize並比較bytes；logical len excess不等於physical overread。
修正後185 tests，見[驗收](HI3861L_ROUNDTRIP_ACCEPTANCE_2026-10-26.md)、
[成果](HI3861L_PAYLOAD_ROUNDTRIP.md)與[接手修正Prompt](HI3861L_ROUNDTRIP_CORRECTION_PROMPT_2026-10-26.md)。
