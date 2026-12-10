# Payload roundtrip 成果驗收（2026-10-26）

**原成果不原樣通過；修正後有條件通過L2，仍未完成端到端實機證明。**
正常G0x40/type1的條件式相容結果可保留，但原成果把本地wrapper writer漏掉，
又把range equality寫成same_bytes，需要實質修正。

## 發現與修正

1. **[P1]「wrapper writer在外部、需另取得」不成立。**
   同檔`hcc_structure_conversion`成功mode0分支：0x6310讀skb+0xa4，
   **0x6314寫wrapper+0**，0x631c寫wrapper+8=skb，0x6320寫len，0x6324寫mode0。
   本地allocator鏈由g_bus_ops+4→hcc_alloc_unc_buf→g_hcc_bus_opt+0x18→
   hcc_adapt_alloc_unc_buf→conversion連通。
   0xbfa0在oal_sdio_init_module直接寫ctx+0xc；不需呼叫exported transfer_register。
   原來只找named caller，漏掉R_MIPS_32 section-symbol+addend：
   `.data+0x118`→.text+0x1cfc；`.data+0x138`→.text+0x63e4。
   新增hi3861l_wrapper_identity.py解析並保存證據；constructor後至parser仍需不變性證明。

2. **[P1] `same_bytes`未比較bytes，且app與length可矛盾。**
   舊app參數只轉hex保存；即使app只有4B、length=48，模型仍照length算。
   現先強制len(app)==length，建立合成stream、放入header與app，再按sink range切片比較。
   正常version/wakeup/reset的合成sink bytes等於app；padding0xcc明確標為人造。
   field超長案例改為真的48B輸入。這是本機合成對照，沒有冒充runtime。

3. **[P2] instruction mutation證據仍不完整。**
   舊preclear直接用固定0x9f mask，沒有依0x48d138實際bytes運算；
   舊host advance只看mnemonic等於addu，換錯destination register仍可能通過。
   現preclear執行0x48d132..13e的現有算術slice，host使用25個完整instruction word契約。
   若host契約失敗，case標unknown-host-instruction-contract，不留下compatible成功標籤。

4. **[P2] MCU／host位址與logical／physical界線混用。**
   wrapper.header=skb.data是同一host位址空間的身分；它不能再與MCU numeric H直接畫等號。
   現改為跨端byte-stream origin對應假設。
   field48/netbuf96案例的node span是0x80，舊表寫0x70不對。
   合成backing128B容得下sink[64,112)，只是超過logical netbuf len96；
   因此改稱conditional-length-exceeds-netbuf，撤回conditional-overread標籤。
   未證physical allocation/caller invariant/producer可達性，不宣稱漏洞。

5. **[P2] 反例不等於實際send模式。**
   G0x18、G0x80、略過preclear、任意opt8與縮短netbuf的案例，均有獨立的可達性前提。
   正常send success slice本身就清bits5/6，不能把「未清」獨立算術例子報成已可達故障。
   G0x24有setter值，但完整call mode及生效時間仍需證據。

## 可接受的最終結論

- MCU header、host欄位解析與短／正常分支：L2。
- 本地成功mode0 wrapper writer與ops初始化接線：L2，已不再是外部缺口。
- G0x40/type1：在copy／ADMA／transport及pointer-lifetime條件下，合成起點、長度和bytes相容。
- constructor之後的wrapper/skb不變性、SG destination／length、跨端傳輸bytes對應：仍需後續。
- runtime/wire：本輪未執行。

## 驗證與檔案

基線175 tests / OK，新增10項後 **185 tests / OK**。
完整runner **21 runs、9 forced failures（均rc1）**，四個原始binary SHA前後一致。
[validation.json](../research/firmware/acceptance_roundtrip_review_20261026/validation.json)。

[獨立Capstone wrapper/ops反組譯](../research/firmware/acceptance_roundtrip_review_20261026/local_wrapper_capstone.asm)。
本輪只讀本地binary，沒有網路取樣、實機、ROM dump或target code執行。

新增wrapper evidence helper；修正roundtrip model/tests，matrix schema v2，更新相關文件及交接。
修正前文件與matrix保存在acceptance_roundtrip_review_20261026的.before快照；
原acceptance_payload_roundtrip驗證保留為歷史。

[完整修正後成果](HI3861L_PAYLOAD_ROUNDTRIP.md)；
[接手修正Prompt](HI3861L_ROUNDTRIP_CORRECTION_PROMPT_2026-10-26.md)。


## Lifetime/SG後續驗收（2026-10-26）

已接受SG局部欄位與多entry來源；但固定register的SW陰性掃描不足以消除alias/callee
生命週期假設，原消除主張撤回。a2=0是read selector，非entry count；
失敗target、delay words、完整load roles與empty evidence fail-closed已修正。
基線200→210 tests，詳見[最新驗收](HI3861L_LIFETIME_ACCEPTANCE_2026-10-26.md)與
[接手修正Prompt](HI3861L_ALIAS_CORRECTION_PROMPT_2026-10-26.md)。
