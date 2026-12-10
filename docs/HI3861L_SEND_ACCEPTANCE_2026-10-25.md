# Hi3861L send object 成果驗收與修正（2026-10-25）

## 結論

**原成果部分不通過；已直接修正，修正後有條件通過 L2。**
配置、指標欄位、header stores、queue分支及append的靜態證據可接受；
原本 `object+0x0c=H+len`、`node+4=H+len` 是錯誤暫存器解讀。
「確實同步複製」也超過現有證據：只能確認直接呼叫與參數，ROM helper的成功、同步與精確ABI仍是明示假設。

TARGET=T5；MODE=static。已先讀AGENT_HANDOFF；僅處理本機研究材料，未連裝置、未讀取私人憑證、未送命令、未寫分區。
這次驗收不以既存40項測試全綠作充分條件，而是另以局部指令算術驗證。

## 關鍵修正：a0是G，a5才是H

```asm
0x48d10a  c.jal 0x48d408       # a0=G_pointer
0x48d10c  c.lw a5,0x54(s0)    # a5=P
0x48d10e  c.lw a4,0x50(s0)    # a4=B
0x48d110  c.sub a5,a0          # a5=P-G=H；a0仍是G
0x48d128  c.lw a4,0xc(s0)     # a4=old length=L
0x48d12a  c.sw a5,0x54(s0)    # obj.pointer=H
0x48d12c  c.add a0,a4          # a0=G+L，不是H+L
0x48d12e  c.sw a0,0xc(s0)     # obj.length=G+L
```

本send路徑以type0/flag0呼叫node constructor，故：

```text
P = align_up(B+0x40,32)
H = P-G_pointer
object+0x0c = L+G_pointer
node+0 = H
node+4 = (L+G_pointer+31)&~31
```

| 條件（成功路徑） | object+0x0c | node+4 |
|---|---:|---:|
| L=4，G=0x40 | 0x44 | 0x60 |
| L=2，G=0x40 | 0x42 | 0x60 |
| L=4，G=0x24 | 0x28 | 0x40 |

node+4與buffer base B無關，可列為「數值padded span length」；consumer如何使用仍待確認。
若constructor flag非0則跳過rounding，但本send call傳0。
G=0x24列是公式例子，不代表已證實本查詢執行該setter路徑。

## 其他不通過項與修正

| 問題 | 已修正內容 |
|---|---|
| header byte1漏保留高三位 | 真實公式為(old_byte1&0xe0) \| ((offset>>1)&0x1f)；加入非零舊值測試 |
| 八位raw offset當成完整encoded offset | header只存低六位；加截斷反例，不能普遍宣稱H+4+encoded_offset=P |
| 把兩次getter值視為同一次 | 分為G_pointer（0x48d10a）與G_header（0x48d498）；相等是需證明的穩定性假設 |
| 同步copy被當成已證事實 | call/參數是L2；實際byte-copy成功、同步與ROM ABI保留為L1假設；copy回傳值未檢查 |
| 527 caller計數未可重現 | 明列該數字未由目前分析器重現，不拿來證明全部caller ABI |
| object+0x58稱buffer+0x80 | 指令形成的是capacity+0x80數值，非buffer pointer加0x80 |
| wakeup調整漏範圍guard | unsigned(reason-12)<=6，也就是12..18才呼叫post-adjust；該分支結果!=6才減10 |
| runtime採集被當作必要下一步 | 改為先研究本機pending consumer、wait-side、G setter與callback鏈 |

header builder本身保留byte1 bits5..7；send前置0x48d138/0x48d13c先清bits5/6，bit7仍可保留。
因此 `10 1e 40 00` 等hex例子須註明zeroed header、seq0、options與G條件，不能冒充固定實機frame。

G相等且raw offset可用六位表示時，才有：
`H+4+encoded_offset+options[8]=P`。
測試中的G=0x80是header函式的獨立反例，不表示整個send成功路徑可接受這個G；send還有H>=B的檢查。

## 證據等級與未解

| 項目 | 驗收結果 |
|---|---|
| object欄位與len+0x5f配置請求 | L2；實際allocator成功/對齊依helper ABI假設 |
| object+0x0c與node+4數值 | L2局部指令算術；已從bytes重新推導 |
| header stores/保留位元/sequence更新 | L2；動態初值未知，例子條件明列 |
| queue gate | L2控制流：status==5且0xebcfc!=0；狀態業務語義未知 |
| append 0xeb2b0 | L2 list操作；container/sentinel初始化與consumer未閉環 |
| 0x48e092 | call與參數已證；semaphore give/up命名仍是helper行為推論 |
| completion/free-like callback | 路徑與參數可追；精確釋放語義保留推論 |
| reason/reset getters | L2；dynamic值及writer語義未全解 |
| ROM copy實作與成功 | 未證；不能以函式名稱或caller數取代實作 |
| wire frame / runtime observed | 未證 / 空 |

在helper確為成功同步copy的假設下，header和payload已位於同一backing buffer的H與P；
後續consumer可能直接提交span，不一定需要再合併。下一輪不應預設必有另一個copy/concatenate。

## 程式與驗證

新增[`hi3861l_send_arithmetic.py`](../research/firmware/hi3861l_send_arithmetic.py)，只解釋已審核的局部成功路徑：
載入解碼指令、追蹤a0/a4/a5及memory stores；唯一call替代為明列的headroom getter回傳。
這是分析模型，不是執行MCU或模擬完整系統；不聲稱證明ROM/排程。

修正send analyzer、response的reason guard摘要、send tests、驗收runner，重生send/helper/response JSON與asm；
更新SEND_OBJECT、RESPONSE附錄及AGENT_HANDOFF的T5入口。
runner新增--out-dir，保留前輪驗收紀錄。

```bash
python3 research/firmware/validate_hi3861l_acceptance.py \
  --out-dir research/firmware/acceptance_20261025_send
```

[validation.json](../research/firmware/acceptance_20261025_send/validation.json)保存完整命令、stdout/stderr與退出碼：

- ISA self-test及五個analyzer正常rc=0。
- static/dispatcher/response/send的--force-check-failure均rc=1。
- **50 tests / OK**，其中send專項23項。
- 反例涵蓋G加法目的register、round mask、header保留mask、copy pointer/store、
  header store寬度、reset guard、reason範圍guard。
- firmware/code/encoder的前後SHA-256一致；code仍為
  `e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7`。

修改前send/helper證據已存入acceptance_20261025_send的*.before.json；
before/after SHA清單可供追溯。舊40項測試成功並不代表其H+L模型正確，該模型已明確撤回。

## 下一步

優先找0xeb2b0 container/sentinel的consumer、0xec7ec wait-side、node+4的數值用途，
並追0x48d3fe setter條件及G的兩次讀取間是否有保護。
本輪無需實機採集；真正缺失artifact先寫精確提案。

[下一輪可直接使用的Prompt](HI3861L_SEND_NEXT_PROMPT_2026-10-25.md)。


## 2026-10-25 pending consumer follow-up

`0xeb2b0` 的 consumer 已定位：wait task `0x48e0a8` -> `0x48da66` -> pop `0x48d394` -> span `0x48d412` -> table `0xebd00` -> submit `0x490e20`。
node+4 以數值 padded span 被使用；node+0 只作為 table entry 的 node pointer，CPU consumer 未 dereference。
submit 目前寫 `0x11b830` 與 `0x40340140..`；`0x4034013c` 因 `+0x10==0` 被跳過。硬體/wire 仍未證。
詳見 [HI3861L_PENDING_CONSUMER.md](HI3861L_PENDING_CONSUMER.md) 與 `acceptance_pending_consumer/validation.json`；歷史65 tests；最新pending驗收75 tests。

## Payload roundtrip驗收修正（2026-10-26）

本輪roundtrip已驗收修正：local mode0 wrapper writer在hcc_structure_conversion 0x6314，
ops table也有本地初始化；外部wrapper缺口敘述撤回。MCU與host採不同位址空間的stream座標，
合成模型已materialize並比較bytes；logical len excess不等於physical overread。
修正後185 tests，見[驗收](HI3861L_ROUNDTRIP_ACCEPTANCE_2026-10-26.md)、
[成果](HI3861L_PAYLOAD_ROUNDTRIP.md)與[接手修正Prompt](HI3861L_ROUNDTRIP_CORRECTION_PROMPT_2026-10-26.md)。
