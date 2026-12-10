# RX ownership成果驗收（2026-10-26）

**局部L2成果通過；原shared-skb反例與部分驗收器不通過，已直接修正。**
W_old/W_new分離只能列conditional，這個保守結論可保留。正常G0x40/type1仍是明列ownership與lifetime假設的合成相容性，沒有升級成L3。

## 驗收發現與修正

1. **[P1] S_old=S_new不代表consume後必定失效。**
   原報告與OwnedState把consume_skb一律當成回收skb。[官方Linux v3.10原始碼](https://raw.githubusercontent.com/torvalds/linux/v3.10/net/core/skbuff.c)的consume_skb有引用計數分支：最後引用才回收；users=2的單次consume後仍保留object。
   同檔__skb_clone與skb_release_data又區分object users與backing dataref，所以不同skb pointer也不保證不同backing。
   這是公開source-family反證與語義參照，不是target kernel ABI證明。現增加顯式users及reference_semantics_assumed；未提供則unknown。

2. **[P2] 多個語義檢查會放過實際錯指令。**
   我以記憶體副本、明確bypass SHA測試：0x3644目的地改成0x3a1c、mode1 0x57f0改load W+4、0x37d8 receiver多加一個register、0x3800 store值改零、0x6324 mode store改為非零，五個相關檢查原先全部仍true。
   原因包括手填target／字串startswith、遺漏rt與constructor mode驗證。現全部檢查實際words、分支目的地與完整register；consume_skb及kfree補HI16/LO16類型、symbol、零addend與call／tail register。
   [修正前](../research/firmware/acceptance_ownership_review_20261026/before_mutation_gaps.json)五項漏判；[修正後](../research/firmware/acceptance_ownership_review_20261026/after_mutation_gaps.json)全部拒絕。

3. **[P2] callee return、無sink與不安全使用混在一起。**
   原parser_reachable=false超出callee-local證據：0x37d4返回後caller可繼續queue W_new。現記錄作用域與caller continuation。
   cleanup_to_parser是測試注入；如果在free ABI假設下釋放同一wrapper後再使用，應判incompatible-cleanup-reuse，不能用no-sink-cleanup掩蓋錯誤重用，也不能宣稱真實CFG存在這條edge。

## 修正後可接受的結論

| 案例 | decision |
|---|---|
| 正常分離、所有明列假設 | conditional-compatible |
| W_old=W_new、target與API效果符合假設 | incompatible-wrapper-eviction |
| S_old=S_new、users／ABI未知 | unknown-skb-reference-lifetime |
| 相同skb、users=1、假設source-family語義 | incompatible-skb-last-reference |
| 相同skb、users=2、同一假設、isolated consume | conditional-shared-skb-retained |
| target被改寫 | unknown-destructor-target |
| cleanup後注入wrapper重用 | incompatible-cleanup-reuse |
| ownership假設關閉 | unknown-ownership |

引用保留只支持object在這個孤立步驟後存活；reference ownership、parser可修改metadata、其他consumer及backing alias仍未證。retained案例的conditional_compatible與same_bytes皆不會變true。
W_old receiver、三類wrapper assignment、constructor binding、mode0/mode1 call站點保留L2。mode1非null data free後tail在0x581c，null data分支經0x57d8/57e8；它們不能替代callee全CFG或API實作證明。

## 驗證與產物

基線247 tests / OK；修正後**258 tests / OK**。完整runner **27 runs**符合預期，含**12項forced failure均rc=1**；firmware、MCU、encoder、hichannel四input SHA前後一致。
[完整命令、stdout/stderr與SHA](../research/firmware/acceptance_ownership_review_20261026/validation.json)。

修改hi3861l_ownership.py、hi3861l_payload_roundtrip.py及相關tests；輸出ownership v2、roundtrip v7。
舊247-test成果與本輪before快照保留；新測試涵蓋users=1/2/unknown、ABI假設、target優先判定、cleanup重用、五項既有漏判與call／relocation變異。
[canonical](HI3861L_PAYLOAD_ROUNDTRIP.md)與[handoff](AGENT_HANDOFF.md)已同步。
本輪只有本地static分析及公開原始碼查核，沒有裝置操作、ROM dump或target code execution。

## 合理的下一步

先查reference provenance：S_new從allocation到queue／parser，到底由誰取得引用、在哪裡移交及釋放；把相同skb object、不同skb共享backing、不同wrapper三層分開。
以現有kernel_decomp.bin查核consume_skb實作可減少ABI不確定性，但不能自動證明引用數或queue concurrency。
Local module已有irq save/restore呼叫；它們的存在只支持局部保護候選，須對照所有同queue writer、執行環境與保護範圍才可升級serialization結論。
有足夠物證才移除一個對應假設，否則明確交付unknown即可；不用重跑header算術來充當新研究。

[可直接交給下一個Agent的修正／研究Prompt](HI3861L_REFERENCE_LIFETIME_CORRECTION_PROMPT_2026-10-26.md)。
