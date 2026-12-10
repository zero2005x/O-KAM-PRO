> **此任務已有成果並經驗收修正。** 新任務請用[ROM ABI來源Prompt](HI3861L_ROM_ABI_NEXT_PROMPT_2026-10-25.md)，先讀[最新驗收](HI3861L_SUBMIT_ACCEPTANCE_2026-10-25.md)。

# Hi3861L submit初始化與completion接手 Prompt（2026-10-25）

完整複製以下內容給下一個Agent：

```text
TARGET: T5 Hi3861L；research/firmware/analysis/hi3861_code.bin
        SHA-256 e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7
QUESTION: 0x490e20使用的descriptor/控制區如何初始化，0xebd00的node地址
          透過哪條已證CPU/回呼路徑銜接submission與completion？
          哪個最後邊界仍缺ROM或硬體物證？
MODE: static
LIMITS: 原始binary只讀，保留既有工作樹；不讀私人憑證、不連裝置、
        不送CGI/P2P/netlink/SDIO、不刷寫或寫分區、不另建或傳送聊天。
OUTPUT: docs/HI3861L_SUBMIT_COMPLETION.md
        research/firmware/submit_completion_evidence.json
        可重跑分析器、必要mutation測試、最小asm與有條件的狀態/ownership模型。

先讀AGENTS.md、docs/AGENT_HANDOFF.md、
HI3861L_PENDING_ACCEPTANCE_2026-10-25.md、HI3861L_PENDING_CONSUMER.md，
及research/firmware/acceptance_pending_review_20261025/validation.json。
工作目錄Kali /home/kali/O-KAM-PRO。
重跑：
python3 research/firmware/validate_hi3861l_acceptance.py
  --out-dir research/firmware/acceptance_submit_completion_baseline
基線75 tests；缺依賴就記錄未執行項，不能拿舊JSON當成重跑。

已驗收事實：
- base0x40d3c0；image+0x140=body、image+0x3c0=nested。
  image不能線性換回壓縮raw offset。
- descriptor command表flash0x4a0930/RAM0xdfe90，
  {index,name_ptr,handler_ptr}；dispatcher0x41c93e。
- application version=18 0a 68 a6/len4；
  type20/type31+dynamic byte/len2。沒有runtime/wire capture。
- successful send模型：
  node+0=H=P-G_pointer；
  object+0x0c=L+G_pointer；
  node+4=align_up(L+G_pointer,32)；node+0x15=1。
  ROM allocator/memset/copy/save-restore ABI仍是假設。
- CPU鏈：
  sentinel0xeb2b0 init0x48dd3c → append0x48d31a
  → task0x48e0a8 → consumer0x48da66
  → pop0x48d394 at0x48dae8 → span0x48d412
  → table0xebd00 → submit0x490e20 at0x48db3c。
- table header8 bytes：+0 count、+4 total；
  每8-byte entry：+8+8*i span，+0xc+8*i node地址。
  table存node地址，不是node[0]的header pointer。
- consumer descriptor s1來自ROM0x3f3032，zero-init0x58；
  +8 total(align4/512)、+0xc=0、+0x10=0；
  +0x11+i=u8(span_i>>5)、+0x51=1、+0x54=N&~3。
- submit先檢count上限，再call copy-like0x3fb822(dst0x11b5a0,len0x58)。
  count>64在copy前退出；copy_result!=0返回-1且無後續stores。
  consumer忽略返回值，之後call0x3f2af0(total)；不能預設錯誤已復原或一定丟包。
- copy_result==0路徑：total非0才寫0x11b830；
  +0x10==1才寫0x4034013c（目前consumer路徑flag0所以跳過）；
  +0x51==1才寫0x40340140+4*i。
- count是bytes：
  consumer sb每筆一byte；submit lw四byte打包成LE u32。
  4筆span[0x20,0x40,0x60,0x80]→words[0x04030201,0]；
  32筆0x60→八個0x03030303加一個0。
  最後零值來自zero-init，尚未證明硬體terminator用途。
  迴圈由0x490ea0先到0x490e92 inclusive pre-test，
  非負count的word數floor((N&~3)/4)+1。
- completion/callback-like pump0x48d296讀table node地址，
  呼叫channel0xeb250的+0x10；已知table0xe0bbc+0x10=0x48ce78。
  觸發時序、exclusive ownership與硬體消費尚未證。
- G setter0x48d3fe；observed caller0x48dbe2由input bit20決定set0x24。
  0x48dc3c是status-like helper，不是已證lock。
  G_pointer/G_header相等及外部保護未證；沒有已觀測race。
  G_pointer=0x80在已知allocator布局會因H<B失敗，不能當可達漏洞。

依序研究：
1. 查0x11b5a0、0x11b800/0x11b830、0x4034013c/0x40340140的
   所有本機可證reader/writer、初始化及callback使用。
   同時看RAM copied pointers、GP/AUIPC、間接傳遞，保留搜尋覆蓋界線。
2. 從0x48dd62起的callback表與0x48dd9c→ROM0x3f29de註冊反查：
   哪些事件會呼叫0x48d296/0x48d5b2/0x48d7e0等callback？
   原始指標表與註冊參數可證，ROM裡實際調用若未取得就保留缺口。
3. 沿0x48d296→channel+0x10→0x48ce78→free-like鏈核對
   table/node清除時機、重入保護、pool回收、失敗/重試路徑。
   列明submit/ROM post helper/pump之間哪些是直接call，哪些只是合理時序假設。
4. 識別是否有另一條CPU路徑將node[0]的H或span table提交給硬體。
   不能因submit不直接讀0xebd00，就宣稱硬體一定讀該table；
   也不預設header/payload還需要合併。
5. 若使用相容供應商/OpenHarmony SDK原始碼或公開寄存器文件，
   記錄來源、commit、工具/檔案SHA及與target匹配的特徵。
   型號相近或地址相似不足以命名為確定DMA/SDIO寄存器。
6. 遇ROM descriptor-get/status/post-helper缺口時，
   完成本機所有可行核對，再給精確PC/範圍、受阻結論、替代假設
   與最小artifact提案；本輪不採集實機。

驗收：
- 每個register/pointer/byte/word/length結論附bytes、runtime與image座標。
- 明列ROM helper ABI、zero-init、copy成功與同步假設。
- 以真實load/store寬度、packed endian、branch/flags、ownership狀態
  的mutation和邊界反例測試；避免只比較手填摘要。
- 必要checks控制非零退出；保存輸入SHA、工具版本、命令與stdout/stderr。
- 更新機器產物與當前文件；欄位更名列出相容性差異。
- 只有證實CPU傳遞或硬體契約的部分才列L2；
  沒有runtime capture就保持runtime observed為空。

完成條件：
建立可審查的初始化→submit→completion連接圖，逐邊標direct / table /
ROM-dependent / inferred；或在具體ROM/硬體邊界停止並提交有覆蓋界線的缺口。
不以零xref或更多手填模型取代缺失證據。
回覆依序：結論、精確座標、證據等級、未解、變更檔案與測試。
```
