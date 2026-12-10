> 此工作已有成果並驗收修正；舊callback座標與W[0]參數身分已撤回。先讀[驗收](HI3861L_ALIAS_ACCEPTANCE_2026-10-26.md)，後續使用[ownership修正Prompt](HI3861L_OWNERSHIP_CORRECTION_PROMPT_2026-10-26.md)。

# 接手修正Prompt：證明或收斂host alias／callee保存條件

完整複製以下內容：

```text
TARGET: T4 research/firmware/rootfs_extract/lib/modules/3.10.14-Archon/hichannel.ko
        SHA-256 49b0351904c6eb469652f28e7b96384a3dbbdca99d412aa9090d7bf7e9ef8441
        T5 research/firmware/analysis/hi3861_code.bin
        SHA-256 e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7
QUESTION: 修正host lifetime主張：在成功mode0 RX路徑，constructor的wrapper.header=skb.data、
          wrapper.length=span是否能經alias、callee及queue分支保存至SG與parser入口？
          若不能證明，精確指出哪個alias/call把狀態變成unknown，並保留對應條件。
MODE: static
LIMITS: 原始binary只讀；可修改分析工具、測試、canonical文件，保留未提交修改。
        不連裝置、不送CGI/P2P/netlink/SDIO、不dump ROM、不寫分區、不執行target code。
        不讀research/private、憑證或tag blob，不輸出UID/密碼/token，不另建或傳送聊天。
OUTPUT: 更新docs/HI3861L_PAYLOAD_ROUNDTRIP.md、research/firmware/host_lifetime_evidence.json、
        payload_roundtrip_evidence.json；必要的alias/callee分析helper、反例測試與獨立validation目錄。
        允許「局部成立、其餘unknown」；不要求湊出完整wire或不變性證明。

先讀：AGENTS.md、docs/AGENT_HANDOFF.md、HI3861L_LIFETIME_ACCEPTANCE_2026-10-26.md、
HI3861L_PAYLOAD_ROUNDTRIP.md。核對input SHA並重跑baseline到新目錄；基線210 tests。
複用hi3861l_wrapper_identity.py、hi3861l_host_lifetime.py及reviewed_capstone.asm。

已驗收的事實與撤回項：
- mode0 writer在本module 0x6314；ops table接線也在本地，外部writer缺口已撤回。
- 首SG entry從wrapper+0/+4取destination/length；後續entry用0x9524/9534，
  0x9584/88/8c前進list，0x9590 reload累加total。source model已實測1/2/31/32 entries。
- a2=0是read operation selector，不是entry count；MMC本地算術0→bit31=0/flags0x200，
  1→bit31=1/flags0x100，與upstream Linux v3.10對照相符；exact target ABI仍未證。
- 目前store掃描只覆蓋指定register為base的SW到0/4/8。它不處理alias、SB/SH、callee寫入，
  因而「0 stores，所以host lifetime假設消除」不通過驗收。
- Parser會strip並寫skb+0x50/+0xa4；目標是在parser入口建立正確前置條件，
  不是證明parser之後所有欄位永遠不變。
- failure target現從0x3644解碼；SG roles、delay words、HI/LO type/call register與
  空evidence fail-closed均已修正。完整函式fingerprint只是exact-image契約，不是不變性定理。
- same_bytes已是materialized synthetic frame切片比較；MCU與host位址空間不同。
  跨端ROM copy/ADMA、transport origin、kernel API/DMA與alignment仍有條件。

工作步驟與完成門檻：
1. 定義要保存的object和區間：wrapper W、skb S、W[0/4/8/12]、S[0x50/0xa4]，
   以及constructor出口、SG入口、queue前後、parser入口四個checkpoint。
   逐checkpoint輸出已知alias、欄位值來源及unknown理由，不能只輸出總結布林。

2. 對以下成功mode0路徑做有界forward def-use/alias分析：
   build_rx_list → hcc_transfer_rx_data_handler → transfer_list/sglist/scatt →
   queue/scheduler → hcc_transfer_rx_handler / hcc_adapt_rx_data_process。
   核對真正的call edges，按實際流程排列，不能把符號名稱排列當call graph。
   MIPS處理branch delay slot、register copies、stack spill/reload、call clobber；
   SW/SB/SH與間接memory write都要判斷是否可能落入tracked區間。
   branch無法判定則合併狀態；未知alias不得當作不相關。

3. 為每個能接觸tracked pointer的callee建立效果摘要：reads/writes/escapes/frees；
   local callee由bytes給證據，external kernel API效果明列ABI假設。
   不需擴大成全kernel研究；unknown callee就終止該路徑的無條件證明，
   交付精確callsite、pointer argument、被污染欄位及最小缺失物證。
   中斷／並行／callback table可能改動若未覆蓋，明列額外保存條件。

4. 反例至少包含copy wrapper到另一register再store、SB/SH覆寫pointer的一部分、
   stack reload alias、unknown call可改寫、queue branch改道，以及合法不相關store。
   反例應真的改變alias/effect狀態；不能只依SHA或整個函式fingerprint不同就算語義測試通過。
   CLI繼續強制原始SHA；測試可用isolated instruction slices或明確hash bypass。

5. 將可證保存條件接回roundtrip；未解者保留explicit assumption，不設定預設true冒充來源已證。
   報告應明確列哪些checkpoint為L2、哪些因unknown effect僅為conditional。
   重跑適用測試，保存命令/stdout/stderr與firmware/MCU/encoder/hichannel四input前後SHA。
   完成門檻是每個checkpoint與所有已列call effects有交代，不是一定要宣稱「已閉環」。
```
