# Hi3861L submit/completion 驗收（2026-10-25）

## 結論

**本輪找到serializer讀取node+0/node+4的進展成立；原測試與部分completion/reader敘述需修正。已修正後有條件通過L2。**

本輪沒有證明ROM事件觸發、helper完整ABI、resource實際釋放、DMA或wire時序。
TARGET=T5、MODE=static；先讀AGENT_HANDOFF，只處理本機研究，未連裝置、未讀私人憑證、未送命令或刷寫。

## 保留的有效成果

| 項目 | 精確證據與界線 |
|---|---|
| serializer callback body | runtime0x48d5b2讀0xebd00 table；呼叫0x48d560 |
| normal serializer entry | 0x48d58e讀node+4到a3，0x48d592讀node+0到a2，0x48d598 call0x3f2b5e |
| callback tables | init1在sp+0、init2在sp+0x10，各7筆；call0x3f29de |
| completion body | pump0x48d296條件呼叫channel+0x10；已知初始channel表對應0x48ce78 |
| pool path | 非null node、callee正常返回的路徑，0x48ce98→0x48dca4→append0xec7e0 |
| control writer | 0x4832e4形成0x4034013c；0x4832ea設0x15；0x4832ec store |
| submit | 已驗收的descriptor copy請求與成功後total/count stores仍成立；目前pointer-write flag0而跳過 |

這是「callback body在已知前提下會做什麼」的L2證據，不是已證它必於某個DMA事件執行。
table讀取、call edge、pointer註冊與實際觸發時序必須分開。

## P1：第二張callback表的測試原本是自我比較

原callback_graph把同一份手填slots複製給兩張table，再比較相等，不能驗證init2 bytes。
本輪改用局部指令算術：

- init1：0x48dd62..0x48dd9c，讀l.li/c.swsp/c.mv的實際結果。
- init2：0x48ddf0形成a0=sp+0x10；0x48ddf4..0x48de2c重建7筆。
- 每個slot都有已寫入的四bytes，缺任何byte或值不符即拒絕。
- 兩張表均重建為：
  0x48d5b2、0x48d296、0x48d20c、0x48d7e0、0x48d946、0x48db96、0x48d21e。

新mutation分別改init2的l.li值與store offset，確實被拒絕；
不再只檢查第一張的anchors。

## P1：completion被過度概括，已修正

| 路徑 | 從bytes可證的行為 |
|---|---|
| node==0 | 0x48ce78跳到0x48cec2直接return；沒有pool append |
| type0 | call0x48ce52，再在正常返回後call0x48dca4 |
| type1/2/3 | 各有不同resource-like callee，正常返回再append node |
| 未知type | 跳過resource helper，直接append node；不能說每個type都free object |
| pump channel==0或callback==0 | 跳過0x48d308，但仍執行0x48d30c清table entry |
| callback已呼叫且正常返回 | 返回後清entry；回傳值未用於判斷是否清除 |

所以「entry被清」不能當作object已free的證據。
resource helper實際效果、正常返回與compiler ABI是模型假設；
未建立外層互斥、ROM事件序列化或double-callback安全性，也未證實漏洞。

新增hi3861l_callback_paths.py只解釋局部指令與分支，外部call記錄參數而不執行。
JSON保存null/default/type0及missing-channel/callback的path traces。

## P2：reader搜尋界線、serializer範圍與圖已修正

1. refs只掃exact l.li、halfword-aligned raw u32，以及可用signed12表達的GP text。
   原先把GP正位移上限用0x1000判斷不正確，改為[-0x800,0x7ff]。
   LUI/AUIPC形成的位址、別名、間接存取、ROM與其他binary不在完整覆蓋內。
   因此改寫「沒有local reader」為「目前pattern未建立其他reader；未排除其他定址」。
2. serializer原範圍止於0x48d64c，漏掉該處的restore-tail jump。
   exclusive end修為0x48d650；0x48d650是下一個函式入口。
3. index在0x48d588加1，0x48d596的block pointer加8。
   一般規則是每emitted block加1；目前type0只有一block，所以才等於每node加1。
   node==0xebac0的special分支保留獨立條件，未假設與normal完全同義。
4. 圖的edge端點原與nodes字串不一致，並將「table→submit沒有direct read」畫成edge。
   新v3採統一node IDs、consumer→submit descriptor call，
   negative observations另列；registration只標pointer已傳入、invocation未知。

## 驗證

```bash
python3 research/firmware/validate_hi3861l_acceptance.py \
  --out-dir research/firmware/acceptance_submit_review_20261025
```

[validation.json](../research/firmware/acceptance_submit_review_20261025/validation.json)：

- ISA self-test及七個analyzer正常rc=0。
- 六個force-check-failure均rc=1。
- **100 tests / OK**；submit/completion專項25項。
- 新增init2 table mutation、null/default/type0路徑、missing callback清entry、
  per-block index、restore tail與graph端點完整性反例。
- firmware/code/encoder前後SHA一致。
- code SHA仍為 `e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7`。

原90項測試也能重跑，但沒有涵蓋這些條件與表格來源；不能以全綠取代證據審查。

## 變更與相容性

修改hi3861l_submit_completion.py、hi3861l_send_arithmetic.py、
tests/test_hi3861l_submit_completion.py；新增hi3861l_callback_paths.py。
重生submit_completion JSON/asm；修正SUBMIT_COMPLETION、相關pending附錄與AGENT_HANDOFF。
原JSON/asm與validation已保存在acceptance_submit_review_20261025的before檔。

機器schema升為submit_completion_evidence.v3：
graph改canonical IDs，callback表新增instruction construction trace，
completion新增有條件path結果，reader資料新增not_covered與direct_gp_eligible。
消費者應按新欄位與條件解讀。

## 下一步

現有code slice已能說明主要callback body，但ROM helper仍沒有實作。
優先從公開供應商/OpenHarmony SDK、ELF/map與ABI來源補證；
建立版本/來源/target anchors矩陣，再判斷哪些API可命名。
沒有匹配物證就保持unknown，不以相似地址、七個slot或函式名稱推導事件與DMA。

[下一輪ROM ABI接手Prompt](HI3861L_ROM_ABI_NEXT_PROMPT_2026-10-25.md)。


## 2026-10-25 ROM/SDK 來源 follow-up

公開 OpenHarmony `OpenHarmony-v3.2-Beta1` Hi3861 SDK 已對上 `hi_sdio_intcallback` 7 slots、`hi_sdio_extendfunc` offsets、`hi_sdio_write_extendinfo` body 與 SDIO FUN1 register offsets。`0x3f29de`/`0x3f2b5e`/`0x3f2b86`/`0x3f2b9c`/`0x3f2af0`/`0x3f3032` 仍是無 ROM map 的候選；舊版以 5-vs-4 args 排除 `memcpy_s`/`memset_s` 的結論已撤回：SDK caller 的 `memcpy_s` relocation 同樣只見 a0–a3 設定；`0x3fb822` 恢復候選、`0x3fb8e0` 未定。callback 事件名稱依 ROM registration 候選成立，尚無 target dispatch 證據。本輪修正後 122 tests，見 [HI3861L_ROM_ABI_SOURCES.md](HI3861L_ROM_ABI_SOURCES.md)。
