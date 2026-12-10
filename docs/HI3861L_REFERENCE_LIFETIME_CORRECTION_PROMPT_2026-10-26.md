# 接手Prompt：skb引用來源與release效果

複製以下內容給接手Agent。現有成果已修到ownership v2／roundtrip v7；本輪目的為驗證引用來源與縮小unknown邊界。

```text
TARGET: T4 research/firmware/rootfs_extract/lib/modules/3.10.14-Archon/hichannel.ko
        SHA-256 49b0351904c6eb469652f28e7b96384a3dbbdca99d412aa9090d7bf7e9ef8441
        T4 research/firmware/kernel_decomp.bin，5,328,828 bytes
        SHA-256 cff540ac59e0ed05a002172ad647746d0bceb3586a82ca8454c6a73e2a4bd6a5
        T5只作既有roundtrip regression，code SHA-256
        e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7
QUESTION: 正常mode0的S_new由誰持有有效引用？W_old eviction釋放一個skb引用時，
          W_new/S_new與backing可存活到parser，需要哪些可驗證前提？
          查核target consume_skb實作能移除哪個API假設，哪些reference/alias條件仍未知？
MODE: static
LIMITS: 原始binary只讀；可修helper/tests/evidence/docs，保留其他未提交工作。
        不連裝置、不送CGI/P2P/netlink/SDIO、不dump ROM、不寫分區、不執行target code。
        不讀research/private、憑證或tag blob，不輸出UID/密碼/token，不建立或傳送聊天。
        kernel函式定位須有格式、基址、指令／export或call證據；公開Linux僅標source-family對照。
OUTPUT: 更新docs/HI3861L_PAYLOAD_ROUNDTRIP.md、hi3861l_ownership.py、必要tests/evidence；
        新增reference provenance表與獨立validation目錄。能證明的移除對應假設，缺證則列unknown及最小物證。

先讀AGENTS.md與docs/AGENT_HANDOFF.md，再讀
  docs/HI3861L_OWNERSHIP_ACCEPTANCE_2026-10-26.md
  docs/HI3861L_PAYLOAD_ROUNDTRIP.md 的ownership及引用段落。
核對上述SHA，baseline見research/firmware/acceptance_ownership_review_20261026/validation.json
（258 tests / OK，27 runs，12 forced）。複用現有helpers及ownership_capstone.asm。

必須沿用的修正：
- 0x37bc是branch；0x3774定義W_old=node-0x18；0x37d0/37d4/37d8 callback收到W_old。
  W_new在0x36b8，W_cleanup在0x3a54；register重用不表示object相同。
- constructor 0x6348/4c/50綁W+0x14到local hcc_adapt_mem_free 0x56fc。
  mode0 0x57b8讀W+8、0x57c8 consume_skb、後續kfree W。
  mode1 data free在0x5800，nonnull後wrapper tail0x581c，null經0x57d8/57e8。
  callee-local release/return不等於caller不會繼續queue另一物件。
- 公開Linux v3.10 net/core/skbuff.c：consume_skb減少引用，最後引用才回收skb。
  S_old=S_new不能單獨判已失效；users未知或API未假設回unknown-skb-reference-lifetime。
  users=1/2僅在顯式source-family語義與isolated consume假設下分為last-release／retained。
  retained不支持metadata/data穩定與完整payload相容性。
- skb.users與backing dataref分開；S_old!=S_new不保證backing不共享。
  W_new≠W_old、fresh allocation、queue disjoint、callback／type／mode保存與serialization仍有條件。
- OwnedState/consume_effect是合成API effect fixture；instruction_contracts是局部指令契約。
  它們都不是target kernel執行或完整CFG／alias分析。
- cleanup_to_parser為假想重用注入，判incompatible-cleanup-reuse；真實failure分流另列。
- roundtrip正常須明列lifetime_assumed與ownership_assumed；same_bytes只比較合成stream。
  ROM copy/ADMA/transport及runtime G/opt仍有條件。

步驟與完成門檻：
1. 建立reference ledger：allocation、constructor、local list、handler queue、eviction、cleanup、
   parser各階段記錄W、S、backing identity，持有者與acquire/transfer/release。
   每列附section offset、實際指令／relocation、證據等級及未知條件。
   只有有來源的引用取得才能把users設成已知；model輸入與量測／bytes證據分欄。

2. 優先檢查本地allocation／queue caller及所有相關release站點；以符號／relocation為入口，
   補inlined atomic的資料流，找是否存在skb_get/clone或其他引用持有／移交。
   區分W wrapper、skb object users、backing dataref；全域counter或名稱相似不能替代users欄位證據。
   完成門檻是每個已列release edge的receiver、引用來源與作用域都有交代，缺證列unknown。

3. 在既有kernel_decomp.bin做有界定位，查consume_skb及必要callee的target實作。
   先確定binary格式、ISA／endianness、位址座標，再用export／符號表與call／bytes交叉核對。
   若沒有唯一定位，交付候選、排除依據與缺少的map／配置，不把公開v3.10強套成target。
   即使API一致，也只移除API實作假設；實際users、reference owner與concurrency需各自證據。

4. 若要縮小queue serialization條件，先列handler+0xfc所有可見writer與irq save/restore
   保護區段、其他上下文及未知callee。IRQ呼叫存在本身不是跨CPU／所有writer互斥證明。
   這是條件分支；引用來源尚未釐清時可保留serialization unknown，避免無界擴張。

5. 修模型時至少維持users=1、users=2、unknown、ABI未假設、同wrapper alias、不同skb
   共享backing、target改寫、cleanup重用與正常分離的區分。
   若未建backing模型，明列not-modeled並拒絕用pointer inequality判backing lifetime。
   引用存活或unknown都不能自動回conditional-compatible；需data／metadata保存證據。
   任何新增binary語義檢查加能改變行為的mutation；實際解碼branch、operand與relocation，
   避免手填target／startswith／空checks通過。CLI維持SHA gate；測試副本可明確bypass。

6. 更新canonical、evidence與handoff；每項撤回／保留假設附物證。
   重跑適用tests與完整runner到新目錄，保存命令/stdout/stderr、四input前後SHA，
   額外記錄kernel SHA前後一致。完成可為conditional／unknown，無需宣稱runtime或wire閉環。
```
