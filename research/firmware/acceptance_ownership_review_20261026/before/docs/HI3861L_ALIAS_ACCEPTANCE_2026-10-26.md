# Alias / callee成果驗收（2026-10-26）

**保守結論接受；原callback身分與模型證據不原樣通過，已修正。**
「尚未消除host lifetime假設」正確，但不能靠錯誤callsite、錯誤receiver與手填effects支持它。

## 核心發現與修正

1. **[P1] 0x37bc不是callback，fp也不是header pointer。**
   0x37bc為beqz；真正call0x37d4，load0x37d0，delay0x37d8傳fp。
   fp在0x3774已由RX-list node-0x18改為W_old，不能沿用0x3708早先的header pointer身分。
   現分開load/call/delay/receiver，W_old與W_new不混用。

2. **[P1] W+0x14已有本地constructor綁定，不能一律稱unknown。**
   0x6348/4c relocation解析為.text+0x56fc，0x6350寫W+0x14；symbol是hcc_adapt_mem_free。
   mode0分支讀W+8，非null時call consume_skb，再tail kfree(W)。
   所以這是有條件可定位的local destructor，而非任意unknown writer。
   仍需證明callback pointer保存、queue ownership，以及external kernel free ABI。

3. **[P2] Parser callback guard分類錯誤。**
   0x5dd8 load由type>=3觸發，0x5ec4 load由W.mode!=0觸發；後者不是short-buffer分支。
   新的actual-instruction guard model支持type1/mode0入口排除這兩個call。
   這只約束入口後路徑，不能替代constructor至入口的保存證明。

4. **[P2] AliasState只是手動dict改寫，沒有驗證MIPS效果。**
   partial store原本改整個word；unknown call填DEADBEEF；測試只是驗證手填賦值。
   現改為實際encoded instruction-slice executor，支持register copy、spill/reload、
   SW/SB/SH的little-endian寬度與alignment，unknown call使值unknown，不虛構結果。
   unsupported／unaligned存取fail closed。這仍非binary-wide CFG/alias analysis。
   人工callee/checkpoint表明確標註來源層級。

5. **[P2] Legacy flag可繞過明列假設。**
   lifetime_stable=true、lifetime_assumed=false原可產生compatible但同時宣稱未假設保存。
   現拒絕矛盾輸入，並使preserved_assumption反映有效條件。

## 接受與未解

接受local constructor/destructor binding、精確callsite與receiver、parser-entry guard、
SG局部讀取及有前提的合成roundtrip。
未解集中為W_old／W_new／W_cleanup的ownership、callback pointer保存、queue併發、
kernel ABI、跨端ROM copy/ADMA/transport與runtime；不宣稱L3或完整不變性。

## 驗證

基線220 tests / OK；新增10項後 **230 tests / OK**。
runner25 runs、11 forced failures（均rc1）；firmware/MCU/encoder/hichannel四input SHA前後一致。
[validation](../research/firmware/acceptance_alias_review_20261026/validation.json)、
[callback獨立Capstone](../research/firmware/acceptance_alias_review_20261026/callback_capstone.asm)。

matrix：alias v2／roundtrip v5。新增反例涉及guard branch mutation、callback座標、
W_old receiver、partial byte寬度、spill/reload、unknown值、legacy假設矛盾及unsupported指令。
保留原220-test validation與.before物證；本輪未連裝置或取得runtime/wire。

[Canonical成果](HI3861L_PAYLOAD_ROUNDTRIP.md)；
[接手修正Prompt](HI3861L_OWNERSHIP_CORRECTION_PROMPT_2026-10-26.md)。

## RX ownership 後續修正（2026-10-26）

W_new（0x36b8）、W_old（0x3758→0x3774）、W_cleanup（0x3a54）已分欄；W_old destructor 0x37d0/0x37d4/0x37d8 的receiver是W_old。constructor 0x6348/4c/50綁local `hcc_adapt_mem_free`；mode0 0x57b8/57c8/57d0 consume S_old、kfree W_old，不進parser。W_old≠W_new、S_old≠S_new、queue disjoint與callback target保存仍是明列ownership assumption；W_old alias/shared skb回incompatible，ownership關閉回unknown。基線230→**247 tests / OK**，runner27 runs、12 forced。詳見 [canonical](HI3861L_PAYLOAD_ROUNDTRIP.md) 與 [ownership evidence](../research/firmware/ownership_evidence.json)。
