> **歷史紀錄，已被2026-10-25驗收取代。** 表起點晚4 bytes造成的 `mcu_id=index+1` 已撤回；請改讀 [本輪驗收](HI3861L_ACCEPTANCE_2026-10-25.md) 與 [新接手Prompt](HI3861L_NEXT_PROMPT_2026-10-25.md)。

# Hi3861L 本輪成果驗收（2026-10-24）

> 後續 P0-A 修正與驗證紀錄見 [`HI3861L_VALIDATION_2026-10-24.md`](HI3861L_VALIDATION_2026-10-24.md)。本文保留當時的驗收狀態，不覆寫歷史。

## 結論

**有條件通過：容器、座標修正、startup 數值、命令 descriptor 與 host 索引對應可重現；工具驗收閘門及 MCU 執行鏈尚未通過完整驗收。**

驗收對象是使用者貼上的本輪 Hi3861L 成果，並非整個 Android、人臉辨識或其他研究分支。閱讀 README 與四份 Hi3861L 核心文件，檢查四個 Python 工具及原始 firmware / encoder / hichannel.ko；未連線相機、未送命令、未執行 MCU、未燒錄。

這次不是以 Git diff 歸因：工作樹有大量既存修改，相關研究檔案目前多為 untracked。未修改原有分析器及既有報告；原始工具在 /tmp 複本執行，輸出保存在本輪驗收目錄。完整性校驗涵蓋輸入 binaries 與四個 scripts，前後一致。

## 可重現結果

環境：Kali，Python 3.14.7、Capstone 5.0.7。驗收 runner：
`python3 research/firmware/audit_hi3861l_acceptance.py`

機器證據：[`audit.json`](../research/firmware/acceptance_20261024/audit.json)；三個工具重跑的 stdout/stderr/exit code 均在其中。另存三份 `reproduced_*.json`，其 /tmp 路徑是當次暫存位置，材料身分應依 SHA-256 核對。

| 項目 | 驗收結果 | 界線 |
|---|---|---|
| 容器與座標系 | 通過 | LZMA 解壓成功；image +0x3c0 = nested、+0x140 = body；不能線性換算回壓縮 raw offset |
| code slice | 通過 | 613,008 bytes；SHA-256 `e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7` |
| startup 數值 | 通過，限靜態解析 | base 0x40d3c0 → gp 0x11a9c0、sp 0x1195c0、mtvec 0xdc405 |
| copy3/copy4 | 通過，限已列出的迴圈 | 尾端比較，靜態推算 3,736 / 920 次；並非執行 trace |
| 四個已列基址 | 通過 | 0、0x400000、0x410000 被排除；0x40d3c0 滿足已檢查布局 |
| descriptor | 通過 | 獨立從 bytes 解出 62×12 bytes；前61筆 id=index+1；sentinel id=0 / handler=0 |
| index 38 | 通過 | 唯一名稱差異、mcu_id=39、handler=0；差異原因仍未知 |
| null handler | 通過 | 前61筆為 index 21、25、38、39、40、43，共6筆；含 sentinel 則7筆 |
| MIPS caller | 可重現，非全覆蓋 | 53 direct sites、43 indices；不是全部 callers |
| scanner 自測 | 可重現 | MIPS 5項布林、RISC-V 9項布林全部 true；不代表完整 ISA/CFG 正確 |
| kernel bridge | 部分通過 | 模組 SHA、ELF、符號與 relocation 重現；腳本只讀 readelf，未自動驗證整條指令語義 |
| 版本 10.104.166 / 4-byte payload | 有條件通過 | 可見常數、stack stores、len=4；48-bit 指令及完整跨呼叫資料流仍需獨立核對 |
| dispatcher / type=24 | 未通過，原成果已揭露缺口 | 尚無表索引到 indirect call 的完整鏈；type=24 仍是推論 |

模組 identity：110,149 bytes；SHA-256 `49b0351904c6eb469652f28e7b96384a3dbbdca99d412aa9090d7bf7e9ef8441`；重跑得到32 sections、620 symbols、2,934 relocations。這些是元資料結果，不等於證實全部 HCC/SDIO 行為。

## 發現與缺陷

### P1：正式 xref 輸出仍採舊座標，無法驗收修正後的負面結論

來源：`hi3861l_static.py:310,359,594`。

scanner 預設 `lo=0x85a00, hi=0x86a50`，實際 `md.disasm(code, 0)`，main 呼叫時也未傳 gp。本次重跑 JSON 的 range 確實仍是 `[0x85a00,0x86a50]`。因此「0 hits」只描述這個舊配置；不是 runtime `0x492dc0..0x493e10` 的可靠掃描結果，更未涵蓋 RAM descriptor。

應讓 load_base / gp / 目標座標顯式化，保存掃描配置與不可解碼區間；用非零基址 AUIPC 與 RAM 表讀取建立正反例。此缺陷不推翻已由原始 bytes 解析的 descriptor。

### P1：測試結果沒有完整控制驗收失敗

來源：`hi3861l_static.py:674..677,734..744,846`。

`checks.riscv_xref_tests` 只合併2個測試，忽略其餘壓縮/GP/覆寫等測試；main 最後固定 return 0。即使某個 check 失敗，也可能被 shell 當作成功。

`version_handler` 的版本與 payload 長度是手填摘要；`version_handler_0xea42` 只確認 descriptor 指標，並未測試版本常數或 stack payload。這次九項自測確實全 true，但閘門無法保證未來回歸會被攔下。

應將具名布林 assertions 全部納入 exit status，區分 annotation 與 binary-derived evidence；以刻意讓關鍵測試失敗的方式驗證非零退出。

### P2：memmap 的 accepted 與完整接受條件不同

來源：`hi3861l_memmap.py:132..168,208..227`。

`summarize.accepted` 未納入 copy3→copy4→BSS4 連續性與 mtvec 條件；連續性僅於 chosen 的 checks 計算。獨立重跑：

| base | summarize.accepted | copy3/copy4/BSS4 連續 |
|---|---|---|
| 0x40d3bc | true | false |
| 0x40d3c0 | true | true |
| 0x40d3c4 | true | false |
| 0x40d400 | true | false |

這些反例不是有效替代 base；它們證明 accepted 欄位定義較弱。文件應把「在既定布局假設下收斂」與「loader 實際執行映射已證明」分開。

另：source 檢查只驗來源起點，未驗整個複製範圍；copy2 被排除於 copy RAM/source 的綜合檢查，mtvec raw 值也未分離 mode bits。三個所謂獨立約束並非完全獨立：copy/BSS 數值共享同一份 startup 解碼；公開 RAM 範圍也參與接受判定，不能僅稱可有可無的交叉檢查。

### P2：文件仍混有舊結論與過強措辭

- `HI3861L_PROTOCOL.md:37` 仍稱 parser/handler 皆是斷點；handler 已有 descriptor 定位。
- 同檔 §1.3 仍以「未證明」描述 id 對應，未分清 descriptor id 已讀出與 dispatcher 如何使用 id 未知。
- 同檔約192行的「MCU response (host-observed)」並無本輪實測封包支持，應改為 host 靜態預期 / MCU 靜態構造。
- `HI3861L_MCU_MEMMAP.md` §11 仍優先尋找0x492000表的 dispatcher，並稱版本寫入點缺失，與新增62筆表及版本段落不一致。
- `HI3861L_STATIC_MAP.md` §4 的「handler 尚未還原」與 §4.1 的新增表需整併；函式入口映射與執行鏈應分開描述。

本次保留舊文件，讓後續 Agent 以具體修正任務處理，避免驗收時改動受驗對象。

## 新的高價值研究線索：copy4 的 RAM descriptor 別名

獨立計算，依目前 startup copy 語義：

```text
copy4 source [0x4a0900, 0x4a1760)
copy4 dest   [0x0dfe60, 0x0e0cc0)

descriptor flash [0x4a0934, 0x4a0c1c)  # 62*12=0x2e8
offset in copy4 = 0x34
descriptor RAM   [0x0dfe94, 0x0e017c)
```

整張表都在 copy4 範圍內。因此 dispatcher 可能引用 `0xdfe94` 或附近 RAM 基址，再以偏移取 entry，而非直接引用 `0x4a0934` 或名稱字串。這是由 bytes 與 startup 推導出的**應有 RAM 別名**，不是已取得 RAM dump，也不是已找到 dispatcher。

copy4 按字複製不會自動重定位指標；表中的 name_ptr / handler_ptr 仍保有 flash runtime 值。研究時要同時模型化「表在RAM」與「表內指標仍指flash」。

這條線比繼續掃0x493xxx字串或先假設 dispatcher 在 ROM 更優先。

## 版本 handler 的獨立檢查界線

原始連續 Capstone 解碼在 image `0xea68` 停止；分段結果存於 `version_handler_fragmented.asm`。48-bit slots 在 `0xea68,0xea76,0xea98,0xeaa2`，僅按指令長度模式跨過，未宣稱其語義已解碼。

可見 `0xea50: sb a0,8(sp)`、`0xea56..0xea5c` 形成0x680a並存到sp+9、`0xea64` 形成-90、`0xea6e` 存低byte到sp+11；後面可見10/104/166與len=4、buffer=sp+8。這與本輪描述相符，但仍需核對未知指令、呼叫保存規則與實際 callee，才可把全部資料流升級為獨立驗證。版本日誌值、buffer值、wire值要各自列證據。

## 後續研究排序

| 順序 | 研究 | 完成判準 |
|---|---|---|
| P0-A | 修正座標與驗收閘門 | 非零base、完整bool聚合、失敗退出、鄰近base反例、複製範圍與RAM別名測試通過 |
| P0-B | RAM/flash 雙映射找 dispatcher | 列出 table base 形成、stride/name比對、handler load、indirect call；每條有bytes及座標 |
| P1-C | type參數與三個查詢的回應 | 從handler入口到send的buffer/len/首byte來源可追，未知48-bit及callee均明列 |
| P2-D | SDK/工具鏈與index38語義 | 精確版本/commit與指令編碼來源；解釋null分支、名稱比對策略，或提交有覆蓋界線的未解證據 |
| 條件式 | ROM/loader證據 | 在修正解碼及雙映射搜索後仍有具體斷點，再列所缺位址、長度與預期用途 |

不建議把一般 dmesg/iomem 或重送 host 指令當成 MCU dispatcher 的替代證據；也不建議在未識別欄位用途前猜測32-byte hash/HMAC或提出重打包燒錄。

## 外部來源使用

已查看原成果引用的[第三方 hi3861_notes](https://github.com/koendv/hi3861_notes)，僅作來源追溯，未以它證實 BMW1 的 loader。後續可從 [OpenHarmony 官方 device_soc_hisilicon 原始碼](https://github.com/openharmony/device_soc_hisilicon) 追查相容SDK與工具鏈；這是研究入口，尚不是與本映像版本相同的證據。精確記憶體布局與48-bit語義應回到供應商來源、工具鏈及目標二進位，記錄commit與內容雜湊。

接手工作請使用 [AI Agent 接手 prompts](HI3861L_RESEARCH_PROMPTS_2026-10-24.md)。
