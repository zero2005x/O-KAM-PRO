> **歷史紀錄，已被2026-10-25驗收取代。** 表起點晚4 bytes造成的 `mcu_id=index+1` 已撤回；請改讀 [本輪驗收](HI3861L_ACCEPTANCE_2026-10-25.md) 與 [新接手Prompt](HI3861L_NEXT_PROMPT_2026-10-25.md)。

# Hi3861L 後續研究接手 Prompts（2026-10-24）

選一段完整複製給 Agent。建議先完成 A，再以 A 的工具進行 B；C 可先做局部解碼，完整 type 結論依賴 B。各任務可在同一專案獨立接手；本檔不是要求自動建立或派送新聊天。

## Prompt A：修正靜態分析的可信度與驗收閘門

你接手 O-KAM-PRO 的 Hi3861L 本機靜態研究。請實作修正，並提供可重現證據。

工作目錄：Kali `/home/kali/O-KAM-PRO`；Windows 對應 `\\wsl$\kali-linux\home\kali\O-KAM-PRO`。先閱讀 `docs/HI3861L_ACCEPTANCE_2026-10-24.md`、`research/firmware/acceptance_20261024/audit.json` 及相關分析器；遵守實際存在的 AGENTS.md。工作樹已有大量修改，僅處理本任務檔案，保留原始材料。

目標：
1. 修正 `hi3861l_static.py` 的 xref scanner：解碼PC採顯式load_base；target range明確標座標；main傳正確base與gp。支援指定flash descriptor及其RAM別名作為搜尋目標，清楚區分位址形成、memory access與pointer dereference。
2. 將MIPS/RISC-V所有具名布林測試及必要checks納入失敗退出碼；hits等觀察欄位不要混進bool聚合。版本手填annotation與binary-derived資料分開。
3. 修正memmap：accepted納入相同完整條件，包含連續性、mtvec base/mode、整個source/dest範圍；明列copy2外部來源假設。未知值維持unknown，避免iterations=1被誤解為已解出。
4. 以反例測試0x40d3bc、0x40d3c4、0x40d400；目前summarize會接受它們，但chain不連續。不能只用「base必須等於常數」取代布局約束。
5. 加入非零base AUIPC、gp、RAM table讀取、寄存器覆寫與分支清除的有效測試。驗證刻意失敗時退出非零。
6. 避免現有static腳本把FW/encoder以相同bytes重寫；原始binary只讀。
7. 更新重現產物與四份Hi3861L文件中的過時說法，保留static observed / inferred / runtime observed的區分。

已驗證基線：code SHA-256為e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7；base工作假設0x40d3c0；gp0x11a9c0；descriptor image0x93574、flash0x4a0934、62×12。copy4把表複製到RAM0xdfe94，表內指標仍是flash值。

交付：程式修改、必要回歸測試、更新JSON/CSV與文件，並寫一份精簡驗證紀錄，列命令、版本、退出碼、輸入SHA、與基線的有意差異。完成條件是正常資料通過、反例和故意失敗確實被拒絕、原始binary雜湊不變。若48-bit語義仍未知，明確留下限制，不以skipdata零命中宣稱無引用。

範圍限本機靜態；不操作裝置、不送CGI/P2P/netlink/SDIO、不刷寫、不另建或發送其他聊天。

## Prompt B：從 RAM descriptor 找 MCU dispatcher

你接手 O-KAM-PRO 的Hi3861L dispatcher研究。目標是得到可審查的「命令解析→descriptor→handler間接呼叫」證據鏈，或精確界定仍缺的證據。

工作目錄Kali `/home/kali/O-KAM-PRO`。先讀 `docs/HI3861L_ACCEPTANCE_2026-10-24.md`、`docs/HI3861L_PROTOCOL.md`、`docs/HI3861L_MCU_MEMMAP.md` 與 `research/firmware/acceptance_20261024/audit.json`。若A的修正已存在先驗證；若未存在，先建立正確座標的最小分析工具，舊scanner的0命中不可作排除證據。

材料：
- `research/firmware/analysis/hi3861_code.bin`，SHA-256 e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7。
- load base工作假設0x40d3c0；image→body+0x140，image→nested+0x3c0；不能線性換算成壓縮raw offset。
- flash descriptor [0x4a0934,0x4a0c1c)，image0x93574，62筆，每筆{name_ptr,handler_ptr,mcu_id}各u32 LE。
- copy4 source [0x4a0900,0x4a1760) → RAM [0xdfe60,0xe0cc0)，故表的startup後RAM別名為[0xdfe94,0xe017c)。此為靜態推導，尚無RAM dump。
- gp0x11a9c0；表內指標保持flash絕對值。
- entry24：mcu_id25、handler runtime0x41be02/image0xea42；entry20→image0xe8ce；entry31→image0xeacc。
- index38名稱差異且handler null。sentinel index61 id0/handler0。

執行：
1. 建立startup後稀疏RAM模型，保留copy來源、目的與指標來源標註。
2. 搜尋flash與RAM表地址、表前後基址加偏移、常數62/12及索引乘法；從三個已知handler反向找直接/間接使用者。不要要求每個compiler都以固定乘法形狀產生stride12。
3. 從name_ptr讀取、strcmp/strncmp/hash候選、mcu_id讀取、handler load追到jalr；逐基本塊保留地址、bytes、分支條件、未知指令。
4. 沿a0資料流回答它是host index、mcu_id、mcu_id-1、parser參數或其他值；推論保留分支，不用host預期type倒推MCU已證。
5. 比較index38及其餘null handler的分支，取得名稱比對規則；查0x492000的67-entry表時先證明其用途，避免預設它是命令表。
6. 如受48-bit解碼阻礙，定位具體bytes與block，使用有來源的相容工具鏈或留作未解。

交付 `docs/HI3861L_DISPATCHER.md`、`research/firmware/dispatcher_evidence.json`、可重跑分析程式及最小反組譯片段。每項結論附image/runtime/RAM座標、輸入SHA與證據位置。成功門檻是同一路徑連起表基址、entry取用、handler呼叫與a0；若未達成，交付覆蓋範圍、解碼缺口、已排除假設與下一個所需artifact，不把沒有xref當作ROM存在證明。

限本機靜態，不連線或寫入裝置；保留既有修改，原始binary只讀，不另建或發送聊天。

## Prompt C：獨立核對版本回應、48-bit ISA與三個查詢

你接手O-KAM-PRO的Hi3861L回應資料流驗證。工作目錄Kali `/home/kali/O-KAM-PRO`。

先讀 `docs/HI3861L_ACCEPTANCE_2026-10-24.md`、`docs/HI3861L_PROTOCOL.md`、`research/firmware/acceptance_20261024/version_handler_fragmented.asm`，並核對原始code SHA-256 e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7。

目標：
1. 核對image0xea42/runtime0x41be02的版本handler。現有摘要聲稱[入口a0,10,104,166]、len4；其中type24是推論。原始Capstone在image0xea68停止。分段檔僅跨過0xea68、0xea76、0xea98、0xeaa2的48-bit slots，未解其語義。
2. 找到可追溯來源的HiSilicon相容ISA/objdump工具。優先官方OpenHarmony/供應商SDK原始碼與工具鏈，記錄repository、commit、工具SHA、版本、編碼規則及每個樣本的解碼。公開SDK可能版本不同，需以目標bytes驗證，不能套用近似語義。
3. 追蹤stack frame、register-save prologue/epilogue與所有callee effects；分別驗證log版本、send buffer四bytes與長度。寫出每個store及未知clobber的影響。
4. 識別image0xeab0的callee及其後續傳輸鏈；局部自建stub/符號執行只能列為模型假設，不能列為實機trace。
5. 分析wakeup image0xe8ce、reset image0xeacc的buffer/len/status回應。若B已定位dispatcher，銜接入口a0；否則保持type來源未解。
6. 對index38只按實際parser/null分支判斷，保留版本差異/別名等競爭假設。

交付 `docs/HI3861L_RESPONSE_EVIDENCE.md`、機器可讀payload schema、解碼樣本與必要回歸測試；分列observed bytes、decoded semantics、inferred protocol與runtime observed。若沒有相容工具鏈，明確提交待解opcode及其阻斷的結論，不宣稱完整四byte wire回應已證實。

原始材料只讀，範圍限本機靜態；外部資料僅讀取公開文件/原始碼。無裝置連線、無命令注入/刷寫。若最終確需RAM/ROM，先交付具體位址、長度、取樣目的及最小採集提案，這輪不執行採集。保留既有工作樹，不另建或發送聊天。
