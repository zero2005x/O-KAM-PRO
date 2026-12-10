> **此任務已有成果並經驗收修正。** 新任務請使用[submit/completion接手Prompt](HI3861L_PENDING_NEXT_PROMPT_2026-10-25.md)，先讀[最新驗收](HI3861L_PENDING_ACCEPTANCE_2026-10-25.md)。

# Hi3861L pending consumer 接手 Prompt（2026-10-25）

完整複製以下內容給下一個Agent：

```text
TARGET: T5 Hi3861L；research/firmware/analysis/hi3861_code.bin
        SHA-256 e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7
QUESTION: 哪條本機可解碼的consumer路徑取走0xeb2b0 pending list的node，
          如何使用node+0與node+4，最後提交到哪個可證的callback/transport邊界？
MODE: static
LIMITS: 原始binary只讀，保留既有工作樹；不讀私人憑證、不連裝置、
        不送CGI/P2P/netlink/SDIO、不寫分區/刷寫、不另建或傳送聊天。
OUTPUT: docs/HI3861L_PENDING_CONSUMER.md
        research/firmware/pending_consumer_evidence.json
        可重跑分析程式、最小反組譯片段與有意義的mutation/反例測試。

先讀：
AGENTS.md、docs/AGENT_HANDOFF.md、
docs/HI3861L_SEND_ACCEPTANCE_2026-10-25.md、
docs/HI3861L_SEND_OBJECT.md及
research/firmware/acceptance_20261025_send/validation.json。
重跑：
python3 research/firmware/validate_hi3861l_acceptance.py
  --out-dir research/firmware/acceptance_pending_baseline
基線50 tests；預設Kali工作目錄/home/kali/O-KAM-PRO。

已驗收基線：
- load base0x40d3c0，gp0x11a9c0；image+0x140=body、
  image+0x3c0=nested，不能線性轉成壓縮raw offset。
- descriptor flash0x4a0930/RAM0xdfe90，{index,name_ptr,handler_ptr}；
  dispatcher0x41c93e。舊mcu_id=index+1已撤回。
- version application bytes=18 0a 68 a6、len4；
  wakeup/reset為type+dynamic值、len2。沒有runtime/wire capture。
- send0x48d09e配置object與容量L+0x5f；copy-like呼叫0x3fb822，
  dst=*(object+0x54)、a1=a3=L、a2=input。
  ROM helper是否成功同步copy仍是假設，回傳值未檢查。
- P=align_up(B+0x40,32)，H=P-G_pointer。
  0x48d12c c.add a0,a4：a0仍是G，不是H。
  object+0x0c=L+G_pointer。
  type0/flag0 constructor0x48cf8e產生：
    node+0=H
    node+4=align_up(L+G_pointer,32)
    node+0x10=object
    node+0x14=0
    node+0x18=0x48ce78
    links+0x1c/+0x20
  G=0x40時L4/L2的node+4都為0x60；不是H+L或payload-end pointer。
- header builder0x48d436：4-byte stores在H，payload在P。
  byte1高三位保留；send前置清bits5/6，仍保留bit7。
  raw_offset=(G_header-opt8-4)&0xff，只編碼低六位。
  G_pointer在0x48d10a讀，G_header在0x48d498另讀；不能未證就合併。
- queue0x48dc24：status==5且*(u8*)0xebcfc!=0才
  call header→0x48d31a append到0xeb2b0→0x48e092 semaphore-like call。
  append call site0x48dc84；return後0x48dc88。
- channel global0xeb250，已知初始化table0xe0bbc的+0x10指向0x48ce78。
  0x48d296 pump與pending list之間尚無閉環證據。
- free-list0xec7e0與pending0xeb2b0是不同對象。
- semaphore helper呼叫參數為*(0xec7ec),1，give/up identity仍推論。

工作順序：
1. 從pending container/sentinel的初始化、0xeb2b0地址形成、
   通用list pop/remove函式的caller及0xec7ec的wait-side反查consumer。
   同時檢查absolute l.li、AUIPC、GP、RAM copied pointer與間接傳遞。
   零xref只描述覆蓋過的方法，不證明consumer在ROM。
2. 追consumer的node+0/node+4/links與callback參數、返回值、重試、
   list ownership及釋放路徑。node+4先當數值padded span驗證，
   若consumer證據改變解讀，提供精確bytes與替代模型。
3. header與payload在成功copy假設下已共用backing buffer。
   不預設consumer必須再copy/合併；它可能直接提交H起的padded span、
   scatter/gather、DMA描述符或其他形式。逐一以實際指令判斷。
4. 追headroom setter0x48d3fe及observed caller0x48dbe2傳0x24的條件，
   找對0xe0be0的其他writer；檢查兩次G讀取間的鎖/排程保護。
   若無法證明穩定，保留G_pointer/G_header，列出受影響的地址公式。
5. 精確標記已證的最後一個buffer/len/callback站點。
   從本地header到transport/frame的轉換只有在看到bytes/descriptor/
   length更新後才升級為L2；static仍不等於wire capture。
6. 如需證明ROM copy ABI，可查相容公開供應商來源/符號，但記錄
   commit/工具SHA/版本與目標對應依據；多caller形狀不等於實作。
   完成本機consumer工作後才提出真正缺失的ROM或runtime artifact。

工具與驗收：
- 使用hi3861l_isa.py；未知opcode保留，條件分支保留taken/fallthrough。
- hi3861l_send_arithmetic.py是局部算術模型，不是完整emulator。
  ROM/save/restore/allocator/memset/copy及helper ABI假設須明列。
- mutation要觸及真實指令操作數、register、store寬度、len/rounding、
  branch/ownership；避免只比較手填摘要與手填期望。
- 所有必要checks控制非零退出；保存命令、版本、SHA、stdout/stderr。
- JSON與當前文件同步；有意schema更名要記錄。
- 原始firmware/code/encoder SHA不變。

完成判準：
至少把pending pop/removal、node的pointer/數值長度與實際consumer call
連到同一路徑，並附CFG/bytes/座標/條件。若到transport仍未閉環，
交付已覆蓋區間、unknown opcode/ROM斷點、競爭假設與最小所需artifact，
不要把未找到當成不存在，也不要為了結論自行連裝置採集。
回覆依序列：結論、精確座標、證據等級、未解、變更檔案與測試。
```
