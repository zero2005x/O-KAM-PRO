# 接手修正Prompt：RX wrapper ownership與local destructor

> 歷史Prompt：本輪工作已完成並再次驗收。接續工作請改用
> [skb reference lifetime Prompt](HI3861L_REFERENCE_LIFETIME_CORRECTION_PROMPT_2026-10-26.md)。
> 舊shared-skb必定失效判定已撤回，見[最新驗收](HI3861L_OWNERSHIP_ACCEPTANCE_2026-10-26.md)。

歷史內容：

```text
TARGET: T4 research/firmware/rootfs_extract/lib/modules/3.10.14-Archon/hichannel.ko
        SHA-256 49b0351904c6eb469652f28e7b96384a3dbbdca99d412aa9090d7bf7e9ef8441
        對照T5 hi3861_code.bin SHA-256
        e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7
QUESTION: 修正剩餘host lifetime條件：正常RX queue eviction中的W_old，是否與新收到的
          W_new及其skb分離？local destructor能否只釋放被丟棄／cleanup物件，
          保留送往type1 parser的W_new？若缺alias／concurrency條件，精確列出缺口。
MODE: static
LIMITS: 原始binary只讀；可修改分析helper、測試與canonical文件，保留未提交修改。
        不連裝置、不送CGI/P2P/netlink/SDIO、不dump ROM、不寫分區、不執行target code。
        不讀research/private、憑證或tag blob，不輸出UID/密碼/token，不另建或傳送聊天。
OUTPUT: 更新docs/HI3861L_PAYLOAD_ROUNDTRIP.md、相關alias/lifetime/roundtrip evidence；
        必要的ownership evidence/helper與指令反例測試，獨立validation目錄。
        可交付條件式ownership結論或unknown邊界；不要求湊出端到端wire閉環。

先讀AGENTS.md、docs/AGENT_HANDOFF.md、HI3861L_ALIAS_ACCEPTANCE_2026-10-26.md、
HI3861L_PAYLOAD_ROUNDTRIP.md；核對binary SHA。重跑baseline到新目錄，基線230 tests。
複用hi3861l_alias_effects.py、hi3861l_wrapper_identity.py及callback_capstone.asm。

必須沿用的修正：
- 0x37bc是beqz，不是call。0x3774把fp改為RX-list node-0x18；
  真正callback是0x37d0 load、0x37d4 jalr、delay0x37d8傳fp=W_old。
  不能沿用0x3708較早的header pointer身分，把它當W[0]／data buffer。
- W+0x14在constructor 0x6348/4c以section-symbol+0x56fc解析，0x6350寫入。
  0x56fc是本地hcc_adapt_mem_free。mode0讀W+8，非null時consume_skb，之後kfree(W)。
  callee不是一律unknown；target保存及kernel free效果才是條件。
- parser callback實際call0x5ddc/0x5ec8，分別由type>=3、W.mode!=0觸發。
  actual-instruction guard model已證：type1/mode0在parser入口排除兩者。
  0x5ec4不是short-buffer guard；short-buffer分支是0x5e30/34。
  此入口結論不證明constructor到入口一直保存type／mode／target。
- cleanup callback load0x3aa4、call0x3ab0、delay0x3ab4傳W_cleanup。
- AliasState現在執行具體MIPS指令slices並正確處理SB/SH寬度、alignment、spill/reload；
  unknown call使值unknown，不填DEADBEEF。這不是binary-wide CFG／alias分析。
  人工callee/checkpoint annotations不是自動分析結果。
- roundtrip須明列lifetime_assumed；legacy lifetime_stable不能繞過false假設。
  MCU H與host pointer是不同位址空間，same_bytes僅為合成stream切片比較。

步驟與完成門檻：
1. 為新建、pending temporary list、RX queue、evicted、cleanup、parser各階段建立物件狀態表。
   明確區分W_new/W_old/W_cleanup及各自S_new/S_old；逐次記錄register重新賦值，
   不因register同名就沿用舊object身分。

2. 從constructor成功出口追到hcc_transfer_rx_data_handler與queue/scheduler／parser。
   每次list pop/push、callback、ownership transfer都附section offset、指令及delay-slot作用。
   對0x3758..0x37d8特別建立pointer def-use鏈，找出W_old與W_new不等所需的
   list validity／fresh allocation／exclusive ownership前提；不要把前提藏成事實。

3. 以本地hcc_adapt_mem_free建立mode0/mode1/null的effect summary：
   哪個物件被consume/free、哪裡return、是否能再到parser。
   external consume_skb/kfree只列ABI效果；保留實際kernel ABI與concurrency條件。
   若W_old與W_new可alias或未知，直接把相關路徑降為conditional/unknown並列最小物證。

4. 反例須包括register先是header再被改為wrapper、錯誤list pop、W_old=W_new、
   shared skb、callback target改寫、cleanup後誤接parser、正常分離物件不被誤判。
   反例要改變ownership／effect狀態，不能只靠SHA或整個function fingerprint拒絕。
   CLI仍強制原始SHA；synthetic examples與binary-derived facts分欄。

5. 更新canonical與evidence，逐checkpoint列L2／conditional／unknown及保留前提。
   能移除哪個原假設就指出證據，不能移除就保留，不用全綠checks冒充不變性。
   重跑適用測試，保存命令/stdout/stderr與firmware/MCU/encoder/hichannel四input前後SHA。
   完成門檻為每個已列物件與release edge有交代；不要求證明整個kernel或runtime安全。
```
