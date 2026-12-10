# Wrapper lifetime / SG成果驗收（2026-10-26）

**局部L2通過；原「成功mode0已消除host lifetime假設」主張不通過。**
已修正驗收工具與文件，正常roundtrip保留conditional；沒有實機／wire或不變性閉環宣稱。

## 必須修正的發現

1. **[P1] 陰性pattern scan被升格為生命週期證明。**
   stores僅找指定register為base的SW到0/4/8，沒有追alias、SB/SH、callee或callback副作用。
   這甚至不是所列函式內的完整alias證明，不能憑結果0移除lifetime_stable假設。
   Parser還會寫skb+0x50/+0xa4；「parser只讀」不精確。
   現在canonical與matrix明列保存條件，區分local讀寫事實及unknown alias/callee。

2. **[P1] 驗收存在fail-open與手填成功。**
   wi.analyze失敗時原helper用checks={}，all(empty)讓wrapper_identity_local變True。
   failure target固定填0x3a18，改branch immediate仍可能通過。
   delay_slots只檢查字串有沒有值，完全沒核對指令。
   現分別fail closed、從指令解碼target、核對call/delay實際words與HI16/LO16/call operands。

3. **[P2] SG只核對offset。**
   原destination/length即使改opcode、base或value register，offset不變仍被當已證。
   現檢查完整load角色，加入first/subsequent-entry的instruction-backed source walk，
   對1/2/31/32 entries驗證實際destination、length與reload累加total。
   第二entry load改壞會改變合成結果；不只是SHA或固定布林assert。
   physical page、DMA及kernel execution不在模型內。

4. **[P2] a2=0不是entry count。**
   本地傳遞到MMC request的R/W bit31與data flags，selector0→0/0x200，selector1→1/0x100。
   與Linux v3.10的[READ/WRITE flags](https://raw.githubusercontent.com/torvalds/linux/v3.10/include/linux/mmc/core.h)
   及[CMD53 R/W bit](https://raw.githubusercontent.com/torvalds/linux/v3.10/include/linux/mmc/sdio.h)對上。
   正常0應稱read selector；entry count來自list+8及loop。Exact target kernel ABI仍未證。

5. **[P2] 模型true flag不是來源證明。**
   sg_destination_matches、transfer_success、queue_reaches_parser等布林反例能測decision分類，
   但不能證明實際SG與queue作用。現補具體source walk與完整函式契約，
   並明確保留alias/callee保存前提，不再宣稱已由這些flag消除假設。

## 接受的成果

mode0 constructor、skb_put call參數、SG首／後續entry來源、padding控制流、MMC call站點，
以及實際failure branch target均有可重跑L2證據。
G0x40/type1合成bytes相容性仍是有條件模型；跨端ROM/ADMA/transport、
目標kernel ABI、alias／callback保存及runtime仍未驗證。

## 驗證

基線200 tests / OK；新增10項後 **210 tests / OK**。
完整runner23 runs、10 forced failures均rc1；firmware/MCU/encoder/hichannel四input SHA前後一致。
[命令、stdout/stderr及SHA](../research/firmware/acceptance_lifetime_review_20261026/validation.json)。
新增反例包括branch target、SG opcode/register、delay參數、空evidence、relocation type、
多entry來源、MMC direction flags及roundtrip契約失敗後不得留下compatible。
[獨立Capstone](../research/firmware/acceptance_lifetime_review_20261026/reviewed_capstone.asm)。

更新host lifetime helper/tests、roundtrip matrix v4、lifetime matrix v2與交接文件；
原200-test validation及.before快照保留。
本輪僅本地static與官方Linux header來源對照；未連裝置、未dump ROM、未執行target code。

後續不是直接改宣稱「已閉環」，而是做alias/callee摘要，或明確交付unknown邊界。
[接手修正Prompt](HI3861L_ALIAS_CORRECTION_PROMPT_2026-10-26.md)。

## Alias/callee後續驗收（2026-10-26）

保守結論保留，但callback身分與工具已修正：0x37bc是branch，0x37d4才call，
參數是dequeued W_old；W+0x14在constructor綁到local hcc_adapt_mem_free。
Type1/mode0的parser入口guard排除兩個callback；入口前保存與queue ownership仍有條件。
Synthetic alias tests已改為instruction slices，partial writes／unknown值語義已修正。
基線220→230 tests；見[最新驗收](HI3861L_ALIAS_ACCEPTANCE_2026-10-26.md)與
[ownership修正Prompt](HI3861L_OWNERSHIP_CORRECTION_PROMPT_2026-10-26.md)。
