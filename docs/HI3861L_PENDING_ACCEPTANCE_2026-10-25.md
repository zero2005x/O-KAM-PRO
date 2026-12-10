# Hi3861L pending consumer 驗收（2026-10-25）

## 結論

**CPU consumer鏈可接受；原數值模型與部分措辭不通過，已修正。修正後有條件通過L2。**
本輪確認wait task、pending pop、span/table建構可接到submit。
仍沒有runtime capture、實機RAM、已證DMA或wire frame。

TARGET=T5；MODE=static。已先讀AGENT_HANDOFF，只做本機研究，未連裝置、未讀私人憑證、未送命令或寫分區。
原成果65項測試能重跑成功，但它們沒有充分檢查多node的word內容，因此不能直接接受全部結論。

## 已驗收的進展與精確座標

```text
sentinel0xeb2b0 init 0x48dd3c
append0x48d31a → wait task0x48e0a8
  → consumer0x48da66
  → pop0x48d394 at0x48dae8（a0=0xeb2b0）
  → span0x48d412 at0x48daf4（a1=32）
  → table0xebd00（span_i,node_i）
  → submit0x490e20 at0x48db3c
```

- type0/flag0基線：node+4=align_up(L+G_pointer,32)，span helper再對齊，數值不變。
- descriptor由0x3f3032回傳，zero-init0x58的行為依ROM helper假設。
- consumer最多32筆，table為8+32×8 bytes；+0/+4存count/total，entry存span與node地址。
- submit在copy helper回傳0的路徑可寫0x11b830及0x40340140起的word。
- 此consumer建立的descriptor+0x10為0，故0x4034013c pointer store跳過。
- reviewed consumer/span/submit沒有顯式node[0] load。table+0xc存的是node地址，不是header pointer H；這不是排除所有CPU/ROM/硬體reader的證明。

## P1：count byte被誤當u32 word，已修正

consumer `0x48db0c c.sb a0,17(a5)` 每個node只存一個byte：
`descriptor[0x11+i]=u8(span_i>>5)`。

submit `0x490e86 lw a2,0x11(a3)` 一次讀四個bytes，
再於 `0x490e90` sw到 `0x40340140+4*i`。
原模型直接截取每筆span>>5的整數list，雖然對N=1碰巧正確，N>=2便可能錯。

| spans / N | 修正後實際word模型 |
|---|---|
| [0x60] / 1 | [0x00000003] |
| [0x20,0x40,0x60,0x80] / 4 | [0x04030201,0] |
| 五筆0x60 | [0x03030303,0x00000003] |
| 31筆0x60 | 七個0x03030303，最後0x00030303 |
| 32筆0x60 | 八個0x03030303，最後0 |

最後的零word來自zero-init假設下讀到未寫的descriptor bytes；
**尚未證明它是硬體terminator**。

迴圈亦非body-first do/while：0x490ea0先跳到0x490e92測試signed count>=offset。
對本consumer產生的非負count，offset從0以4遞增、包含等於count的情況，
所以word數仍是floor((N&~3)/4)+1。N=0的獨立descriptor模型也會讀一個零word；
這不證明正常pending流程必然提交空descriptor。

新增hi3861l_pending_arithmetic.py，從實際sb、lw、sw與branch指令建立descriptor及loop trace；
不是只比較手填摘要，也不是執行MCU或MMIO。

## P1：submit模型漏掉失敗閘門，已修正

- descriptor count>0x40：在copy前返回0x80001280，沒有後續stores。
- copy helper回傳非零：返回-1，沒有後續total/pointer/count stores。
- copy回傳0：才檢查total、flags並執行對應stores。
- consumer不檢查submit回傳值，直接把descriptor total交給0x3f2af0。
  這個ROM post helper是否復原狀態或啟動其他行為未知，不能據此宣稱一定丟包或洩漏。

新submit_model的copy_result為外部模型參數；
descriptor copy的目的/長度表示call請求，不等於已觀察成功複製。
模型限consumer衍生的非負count；負count不是這輪聲稱已驗證的輸入域。

## P2：證據界線與資料來源更正

| 原說法 | 修正後 |
|---|---|
| queue lock從0x48dc3c開始 | 這是status-like helper call，不能稱已證lock；外層保護未排除 |
| G equality沒有保護 | 保護/穩定性尚未證明；沒有runtime race |
| G=0x80是可達L2危害 | 僅header算術反例；已知allocator布局下G_pointer=0x80還會因H<B走失敗 |
| table取得node所有權 | L2只證明地址保存與pump讀取；排他ownership/完成時序未閉環 |
| 0x48dac8為unlock | a0=sp+4，較適合保留status-update-like；critical-exit-like call在0x48dab0→0x3f50de |
| wait helper timeout=5 | 只列a0=handle,a1=1,a2=sp+0x18,a3=-1,a4=5；API與timeout含義未知 |

setter bit20的局部判斷成立，已將0x48dbda sign branch也納入mutation-sensitive anchors。
兩次G讀取可能不同只是競爭假設，不能寫成已證實race或漏洞。

append-before-sentinel與pop-sentinel.prev在孤立無交錯情況是LIFO；
整體排程、硬體與callback完成順序尚未證實。
consumer_model的輸入rows是pop順序，不能無條件當成enqueue順序。

## 驗證與變更

```bash
python3 research/firmware/validate_hi3861l_acceptance.py \
  --out-dir research/firmware/acceptance_pending_review_20261025
```

[validation.json](../research/firmware/acceptance_pending_review_20261025/validation.json)：

- ISA self-test與六個analyzer正常rc=0。
- static/dispatcher/response/send/pending五個force-failure均rc=1。
- **75 tests / OK**，pending專項25項。
- 新增partial-group/zero padding、四byte混合打包、u8截斷、limit/copy失敗、
  pre-test先於body、load寬度、loop step、copy失敗branch及setter sign branch反例。
- firmware/code/encoder前後SHA一致；code仍為
  `e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7`。

修改pending analyzer、pending tests；新增pending_arithmetic；
局部算術工具增加add/c.li支援；重生pending JSON/asm。
同步更正PENDING_CONSUMER、SEND附錄與AGENT_HANDOFF入口。
原pending JSON/asm與驗收記錄已保存於acceptance_pending_review_20261025的before檔。

有意的機器欄位變更：descriptor的offset_0x11_count_words改為
**offset_0x11_count_bytes**；submit_words現在才是真正little-endian u32值。
新增失敗path/return_value與instruction trace，消費者應使用修正後schema欄位。

## 下一步

先從本機追0x11b5a0/0x11b800控制區、descriptor來源、callback註冊與completion pump觸發，
釐清CPU table如何銜接硬體端以及何時清除/回收。MMIO位址暫稱MMIO-like，不直接命名為DMA/SDIO寄存器。
若需外部SDK或ROM物證，先列精確來源與可比對依據；實機採集仍只提案。

[下一輪Agent Prompt](HI3861L_PENDING_NEXT_PROMPT_2026-10-25.md)。


## 2026-10-25 submit/completion follow-up

已把 table reader 分成 serializer `0x48d5b2`（node+0/node+4 -> `0x3f2b5e`）與 completion pump `0x48d296`（channel+0x10 -> `0x48ce78` -> free list `0xec7e0`）。`0x490e20` 不讀 `0xebd00`；控制區reader搜尋仍受pattern限制，其他定址/indirect reader未排除，`0x4034013c` 另有常數 `0x15` writer。callback 觸發與 ROM ABI 仍是缺口。詳見 [HI3861L_SUBMIT_COMPLETION.md](HI3861L_SUBMIT_COMPLETION.md)；ROM/SDK 來源 follow-up 後 114 tests；host SDIO驗收修正後目前154 tests，見 [HI3861L_SDIO_HOST_CONSUMER.md](HI3861L_SDIO_HOST_CONSUMER.md)。
