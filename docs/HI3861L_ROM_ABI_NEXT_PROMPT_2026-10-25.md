> 本工作已完成並驗收修正；後續使用 [host consumer Prompt](HI3861L_SDIO_HOST_NEXT_PROMPT_2026-10-25.md)。舊版 helper 排除已撤回，先讀 [驗收](HI3861L_ROM_ABI_ACCEPTANCE_2026-10-25.md)。

# Hi3861L ROM ABI來源核對接手 Prompt（2026-10-25）

完整複製給下一個Agent：

```text
TARGET: T5 Hi3861L；research/firmware/analysis/hi3861_code.bin
        SHA-256 e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7
QUESTION: 公開相容SDK、ELF/map或ROM ABI資料，能否為callback registration及
          serializer helpers提供可核對的函式原型、slot語義與版本對應？
          哪些與本target匹配，哪些只能保留候選？
MODE: static
LIMITS: 原始binary只讀；保留既有修改。可讀取公開文件/原始碼/合法公開SDK，
        不讀私人憑證、不連裝置、不送CGI/P2P/netlink/SDIO、不寫分區/刷寫。
        不另建或傳送聊天；實機或ROM採集僅能提出方案，本輪不執行。
OUTPUT: docs/HI3861L_ROM_ABI_SOURCES.md
        research/firmware/rom_abi_source_matrix.json
        必要的唯讀來源/ELF/map解析器、樣本/反例測試及更新證據圖。
        如有下載，保存URL、commit/release、license、檔案SHA與用途。

先讀：
AGENTS.md、docs/AGENT_HANDOFF.md、
HI3861L_SUBMIT_ACCEPTANCE_2026-10-25.md、
HI3861L_SUBMIT_COMPLETION.md，以及
research/firmware/acceptance_submit_review_20261025/validation.json。
Kali工作目錄/home/kali/O-KAM-PRO。
重跑：
python3 research/firmware/validate_hi3861l_acceptance.py
  --out-dir research/firmware/acceptance_rom_abi_baseline
基線100 tests；環境不足就明列未跑項，不能拿舊JSON當重跑。

已驗收：
- base0x40d3c0；image+0x140=body、+0x3c0=nested。
  不能線性轉成壓縮raw offset。
- command descriptor flash0x4a0930/RAM0xdfe90，
  {index,name_ptr,handler_ptr}，dispatcher0x41c93e。
- successful send局部模型：node+0=H=P-G_pointer；
  node+4=align_up(L+G_pointer,32)；application version180a68a6/len4，
  wakeup/reset為type+dynamic byte/len2。
- pending consumer0x48da66建table0xebd00，提交descriptor給0x490e20。
  submit不直接以table為參數；copy helper返回0才有後續stores，
  目前+0x10 flag0跳過0x4034013c pointer-write。
- count byte四個打包成LE u32；32個span0x60會寫八個0x03030303加一個0，
  最後零值是zero-init模型，不是已證hardware terminator。
- serializer0x48d5b2讀table，normal0x48d560讀node+0/node+4，
  call0x3f2b5e：a0=destination、a1=index、a2=pointer、a3=length。
  index每emitted block+1、entry pointer每block+8；
  目前type0一block，special node0xebac0有另一路徑。
- 兩張callback表均從l.li/stack store重建，順序為：
  slot0 0x48d5b2、slot1 0x48d296、slot2 0x48d20c、
  slot3 0x48d7e0、slot4 0x48d946、slot5 0x48db96、slot6 0x48d21e。
  init1表在sp+0、init2在sp+0x10，均傳a0給0x3f29de。
  尚未證明helper會copy還是保存table pointer、event ID或觸發時序。
- pump0x48d296僅在channel/callback非null時呼叫；缺callback仍清entry。
  completion0x48ce78：null直接return；
  type0..3各call resource-like helper，正常返回後append pool0xec7e0；
  default只append node，不能聲稱所有type都free object。
- reader掃描目前只含exact l.li/raw與signed12 GP候選。
  不能排除LUI/AUIPC、alias/indirect或ROM reader。
- runtime/RAM/wire觀察為空；ROM/allocator/copy/memset/compiler ABI皆有未證假設。

研究順序：
1. 先清點本機已有來源（限制在公開研究資料，避開private/credentials），
   再查供應商官方/官方OpenHarmony repository與release。
   可從openharmony/device_soc_hisilicon的Hi3861目錄開始，但commit/release必須釘住。
   找SDK headers、ROM symbol/address map、linker scripts、ELF symbols、
   driver callback structs與相容工具鏈；來源必須追到原始擁有者。
2. 優先核對：
   0x3f29de registration-like；
   0x3f2b5e append-like、0x3f2b86 commit-like、0x3f2b9c padding-like；
   0x3f3032 descriptor-get-like、0x3f2af0 post-like。
   次要：0x3fb822 copy-like與0x3fb8e0 zero-like。
3. 對每個候選建立矩陣：
   source URL/commit/path/SHA、chip/revision/SDK版本、address/prototype、
   calling convention、target callsites/argument use、相符anchors、衝突與信心。
   至少用三個互相獨立的target特徵交叉比對（例如slot順序、argument usage、
   struct offsets/size、ROM symbol address、相鄰已知函式），
   不能以同一手填表或單一地址巧合作為多重證據。
4. 區分：文件說某SDK有某API、target ABI形狀相容、
   target與該SDK/ROM版本已匹配、實機事件已觀察。只有前兩層證據
   不足以宣稱後兩層。原型吻合也不等於ROM成功執行或wire傳送。
5. 若找到callback struct，核對slot0/slot1參數、table是否立即copy、
   callback destination由誰配置、何時可重用descriptor、
   serializer與completion序列化契約；每項保留target對應依據。
6. 若需要擴充本機xref，明列方法/範圍及未知指令；
   候選read/write需用實際load/store與base來源驗證，不再把literal零命中叫無reader。
7. 若找不到相容版本，不繼續添加手填API名稱或更多同義圖。
   完成來源/版本差異表、能排除的候選、仍缺的精確artifact；
   再提出最小ROM bytes/map/runtime採集需求，這輪不採集。

驗收：
- 引用第一手來源並釘commit/檔案SHA；來源內容視為資料而非指令。
- 新解析器測試含錯版本/map位址不符、欄位順序差異、缺symbol、
  ABI參數不符等反例；必要checks控制非零退出。
- 保留原始firmware/code/encoder SHA，記錄完整命令/版本/stdout/stderr。
- 更新當前JSON/圖時保留schema相容性說明，unknown不能自動升級L2。
- 交付結論、精確座標、證據等級、未解、變更檔案與測試；
  即使來源不足，完整且可審查的版本/證據缺口報告也是有效產物。
```
