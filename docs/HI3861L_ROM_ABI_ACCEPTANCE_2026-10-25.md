# Hi3861L ROM ABI 成果驗收（2026-10-25）

原成果不原樣通過；完成下列修正後，**有條件通過 L2 靜態／公開來源對照**。
SDIO 結構與 register 對照值得保留；精確 ROM 名稱、callback event dispatch、target SDK build、wire/runtime 仍未證。

## 必要修正

1. **撤回錯誤 helper 排除。** Pinned `libsdio.a:sdio_slave_flash.o` 的
   `.rela.text.hi_sdio_write_extendinfo+0x28` 是 `memcpy_s`，呼叫前只有明確 a0–a3 設定。
   原報告沒有保存支持「此 SDK caller 使用第五參數 checksum」的 prototype/body 證據。
   因此 5-vs-4 args 排除理由不成立；0x3fb822 恢復 memcpy_s 候選，0x3fb8e0 未定。
   沒有 target ROM bytes/map，尚不能把候選升級為 exact symbol。
   原報告將 0x48d0fc 稱 zero 也不對：它實際 call 0x3fb822，是 input buffer 的 copy-like call。

2. **修正精確坐標。** 0x490e28 才是 limit64；0x490e32 才是 blt；
   credit flag load 是 0x490e5c，commreg flag load 是 0x490e70，extend base load 是 0x490e9a。
   原文多個地址落在 32/48-bit 指令中間。matrix v2 現保存 23 個 register/branch 指令錨點。

3. **收斂強匹配驗證。** 舊 body_match 只檢查 target 的 offset 集合，沒有要求來源 body 或 relocation 成立。
   現另要求 pinned source function fingerprint、5 個重要 symbol relocation 與 23 個 target 錨點。
   source 函式的完整 instructions/relocs 存入 matrix。
   改 count64 為32（仍保留原欄位 offsets）或換掉 memcpy_s relocation，都會失敗。
   此檢查是特定已審查函式的 fingerprint，不是完整語義等價證明。

4. **分開來源已證與 target 候選。** SDK struct/slot/prototype/ADMA entry 是來源事實；
   target 兩張 7-slot 表從當前 bytes 重建，事件名稱仍以 0x3f29de 為 registration API 的候選成立為條件。
   A5 ADMA layout 改為 source-only；A6 改為 source prototype / target candidate。
   不再用表長與 header 排序就宣稱 target ROM 事件 dispatch 已證。

5. **修復 parser 與來源閘門。** ELF 函式切片原本忽略 st_value；現從符號在 section 的 offset 切片。
   C struct parser 原本默默跳過不支援欄位；現 fail closed，並支持數字陣列長度。
   source manifest 原本可移除全部 files 仍通過 hash check；現獨立釘住檔案清單與 SHA。
   這是 parser 完整性修正，沒有變更原始 SDK 或 target bytes。

6. **釐清容量與實際寫入。** comm_reg[64] / register block64 是容量；
   目前 count=N&~3，inclusive loop 寫 floor(count/4)+1 words。
   N32 是36 bytes，不能稱每次固定64-byte copy。

## 接受的成果

- hi_sdio_extendfunc offsets 及 sizeof0x58；來源與 target 欄位強匹配。
- 0x490e20 與 hi_sdio_write_extendinfo 的強行為匹配。
- 0x11b5a0 / 0x11b800 的 global 名稱強對應，但沒有 target symbol table。
- 0x4034013c / 0x40340140 與 SDIO FUN1 credit / extend constants 相符。
- ROM helper API family 有合理候選，沒有 exact address-map 證明。

## 來源驗證與測試

基線 **114 tests / OK**；新增8個有意義反例／證據測試後 **122 tests / OK**。
完整 acceptance runner：17 runs、7 forced failures 全如預期 rc=1；原始 firmware/code/encoder SHA 不變。
詳細 stdout/stderr、命令、輸入前後 SHA 見
[validation.json](../research/firmware/acceptance_rom_abi_review_20261025/validation.json)。

本輪以指定 immutable commit 的 raw URL，重取三個 revision 各四檔，共12檔，SHA 全符合原表。
[逐項來源紀錄](../research/firmware/acceptance_rom_abi_review_20261025/upstream_version_probe.json)。
這驗證 revision 檔案內容；本輪沒有獨立驗證 tag-ref 指向關係。
三個 revision 相同也不能證明 target build，或所有中間 revision 都未變。
Web reader 無法取得 Gitee 頁面，已改由 Python 唯讀 HTTPS 核對官方 repo raw 檔。

原始 license 檔為 Apache-2.0 聲明，第三方條款另見 NOTICE；本輪沒有新增 SDK 快照。

變更：ROM ABI matrix/parser/tests、來源說明、三份先前文件的錯誤排除敘述、交接入口；
新增本驗收與下一輪 Prompt。原114測試驗證保留，不覆蓋歷史紀錄。

## 下一輪研究

優先 **T4 host SDIO extend-register consumer**：本地有符號的 hichannel.ko 可獨立核對
MCU length byte、count、總長與 host 的讀取／拆包路徑，不需 target ROM dump 或實機。
先取得另一端對同一欄位的解析證據，比繼續依未知 ROM 名稱擴圖更有研究價值。
若 module 沒有讀取該 register block，也應交付否定或缺口結論及調用邊界。

完整可交付 Prompt：[HI3861L_SDIO_HOST_NEXT_PROMPT_2026-10-25.md](HI3861L_SDIO_HOST_NEXT_PROMPT_2026-10-25.md)。


## Host SDIO follow-up（2026-10-26 驗收修正）

Host指令支持offset0x30/0x50讀取、block+0x10 byte<<5、zero/64與block+8比較。
CPU offset+0x100映射仍為候選；total相等仍需非空列表，空列表回-22。
HCC strip僅在old_len>=header_len發生，短路徑不advance但仍讀field12。
修正後154 tests，詳見[host驗收](HI3861L_HOST_ACCEPTANCE_2026-10-26.md)與
[最新host文件](HI3861L_SDIO_HOST_CONSUMER.md)。
