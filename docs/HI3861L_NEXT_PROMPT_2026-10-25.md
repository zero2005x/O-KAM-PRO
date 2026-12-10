> **此任務已有成果並經後續驗收修正。** 新任務請使用[send consumer接手Prompt](HI3861L_SEND_NEXT_PROMPT_2026-10-25.md)，先讀[send驗收](HI3861L_SEND_ACCEPTANCE_2026-10-25.md)。

# Hi3861L 下一輪接手 Prompt（2026-10-25）

將以下內容完整交給AI Agent：

```text
TARGET: T5 Hi3861L，research/firmware/analysis/hi3861_code.bin
        SHA-256 e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7
QUESTION: 三個查詢交給send wrapper的2/4-byte application buffer，經0x48d09e與0x48dc24後如何配置、複製及排隊？哪些欄位可由本機bytes確定為payload指標/長度/headroom，哪些仍未知？
MODE: static
LIMITS: 只對本repo授權材料做本機靜態研究。原始binary只讀；不連線裝置、
        不送CGI/P2P/netlink/SDIO、不寫分區/刷寫、不讀出或輸出憑證。
        保留既有工作樹修改，不另建或傳送其他聊天。
OUTPUT: docs/HI3861L_SEND_OBJECT.md
        research/firmware/send_object_evidence.json
        可重跑的分析程式、必要反例測試與最小反組譯片段。
        若順帶分析helper，另存helper_evidence.json。

開始前：
1. 讀AGENTS.md及docs/AGENT_HANDOFF.md，確認T5/L2範圍。
2. 讀docs/HI3861L_ACCEPTANCE_2026-10-25.md、
   HI3861L_DISPATCHER.md、HI3861L_RESPONSE_EVIDENCE.md及
   research/firmware/acceptance_20261025/validation.json。
3. 執行python3 research/firmware/validate_hi3861l_acceptance.py。
   基線27 tests通過；若環境不足，明列未執行項，不以既有JSON取代重跑。

已驗收基線：
- load base工作模型0x40d3c0，gp0x11a9c0；image+0x140=body、
  image+0x3c0=nested。image不能線性換成壓縮raw offset。
- dispatcher runtime0x41c93e/image0xf57e；93 instructions、29 blocks。
- descriptor flash[0x4a0930,0x4a0c18)→RAM[0xdfe90,0xe0178)，
  62筆×12，{u32 index;u32 name_ptr;u32 handler_ptr}。
- 0x41ca0e取handler、0x41ca12取entry.index到a0、0x41ca16 c.jalr。
  舊0x4a0934與mcu_id=index+1是錯位讀法，已撤回。
- entry24→handler0x41be02/image0xea42，application buffer=18 0a 68 a6、
  len4；entry20→0x41bc8e，14+reason、len2；
  entry31→0x41be8c，1f+flag_low8、len2（status==1路徑）。
- 呼叫鏈0x41b900→0x48d09e→0x48dc24。
- 複製目的參數是從*(object+0x54)載入的指標。
  +0x54是pointer field，不能推出inline payload offset或84-byte prefix。
- 名稱length/compare、save/restore、logging helpers的精確ROM實作仍未知。
  既有L2資料流明列compiler ABI與stack不覆寫假設。
- runtime observed為空；不能將application buffer稱為已擷取的wire frame。

工作順序：
A. 從0x48d09e開始建立完整的局部CFG與object欄位表。
   追蹤0x46295e allocation-like、0x4836c6 setup-like、0x3fb822 copy-like
   的所有參數/回傳使用，以及+0x54 pointer如何被初始化。
   把欄位offset、載入的pointer、pointer指向的bytes分開記錄。
   每個推論列store/load/call的runtime與image位置、bytes、條件。
B. 追到0x48dc24及後續queue/indirect calls；把len和buffer pointer沿路對上。
   記錄指標表的來源與寫入者，必要時建立稀疏記憶體模型。
   只在有實際header寫入、pointer調整或複製證據時定義headroom/header。
C. 若需解reason/flag，先分析這些已在image內的函式：
   0x421836/image0x14476、0x422432/image0x15072、
   0x424ae4/image0x17724。不可因語義未知就標為ROM或要求實機dump。
   保存wakeup的範圍分支/post-adjust、reset的status==1條件。
D. 使用hi3861l_isa.py；未知opcode明列，不用skipdata零命中排除路徑。
   現有push/pop已修為rcount bits[7:4]、sp16 bits[12:8]；
   c.beqz/c.bnez需同時保留taken/fallthrough。
   自訂ISA以固定commit原始規格及target bytes核對，記錄工具/來源SHA。
E. 測試必須能拒絕具體錯誤：例如pointer load誤解為address add、
   store寬度/len/欄位offset改變、分支條件改變。
   不只測試手填摘要等於手填期望值；所有必要checks控制非零退出。

完成判準：
- 輸出可重跑的pointer/length/object欄位來源與CFG分支證據；
- 對application bytes到下游資料物件的每一步標記L2/假設/未知；
- 若尚未追到wire frame，明確止於已證最後一站；
- 更新因本輪證據改變的當前文件與JSON，保留歷史並標示取代；
- 正常、反例、故意失敗及輸入SHA檢查有完整紀錄。

若遇真正ROM或其他缺失：
交付具體PC、範圍、未知語義、受阻結論、最小所需artifact及替代假設。
先完成所有可做的本機工作。停止於採集提案，不執行裝置操作。
回覆先講結論，再列精確座標、證據等級、未解、變更檔案與測試。
```
