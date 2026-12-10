# Host SDIO 成果驗收（2026-10-26）

**原成果不原樣通過；完成修正後，有條件通過 L2。**
Host block read、byte<<5、zero與64上限、對齊及block+8比較具有可重現指令證據。
但 cross-end register mapping、成功條件與 HCC payload 邊界有過度敘述，原mutation測試也不足。

## 修正與依據

1. **空列表不是成功。** 原模型把 `aligned_total==total_field` 當完整accepts，
   因而全零與十進位raw20/40/60/80案例均標成功。
   實際 0x9950/54/58、0x9980 依 list.next 是否等於 sentinel 決定return：空列表回-22。
   現分開 `total_matches`、`accepts`、`modeled_return`，並列有效context、初始空列表、allocation成功等假設。
   mismatch只標不成功，未模擬cleanup全路徑，所以不捏造它的精確return code。

2. **Header strip 有條件。** 0x5e30 比較old_len<header_len，0x5e34在不短時跳到0x5ef0，
   才進行pointer advance；短路徑走0x5e3c直接解析field12，沒有advance。
   兩路都可到type1 sink。原文無條件 `data+header_len` 的敘述已修正。
   0x60減header所得空間是容量算術，不能當host已驗證payload上限。
   這不是實機漏洞結論；尚缺caller invariant／可達性。

3. **Mapping降為候選。** host0x30/0x50讀取是真實指令；但 `+0x100` 到CPU SDIO offset
   原本僅以同名credit/message/extend常數支持，沒有明確bus translation物證。
   因而「確實涵蓋CPU0x130..0x17f」改為以mapping成立為條件的推論。
   block+8是否對應MCU total仍是另一個未解問題，不能混成已驗證。

4. **修復解析器def-use與relocation。** 舊call_args遇到load覆寫a2仍保留舊literal；
   舊resolver即使call target register被覆寫仍會認作原API；HI/LO非零addend也可能誤認。
   現有窄範圍常數傳播、未知write清除、clobber/控制轉移失效、zero-addend限定與section篩選。
   relocation file offset改按.rel.text自己的entry index，避免其他section混入。
   陰性scan現在明列八函式與窗口限制，不宣稱全module沒有其他reader。

5. **檢查真實語義錨點。** `build_limit` 原為手填64，現在讀0x9884的immediate。
   保存25個length/list-return與25個HCC條件/strip/field的reviewed word fingerprints；
   包含small align4在branch delay slot 0x9994做AND。
   新mutation在允許測試hash bypass後，真的檢查shift、branch、offset、mask、limit錨點失敗，
   不再只因SHA不同就把語義測試當通過。CLI依舊強制原始SHA。
   原本4個SHA拒絕測試保留為input integrity，不再冒充解析器mutation覆蓋。

6. **補上驗收input。** runner原只比較firmware/code/encoder；現在也記錄本輪主目標hichannel.ko
   的before/after SHA。模型迴圈參數範圍與短輸入檢查亦已補上。

## 重現結果與產物

基線144 tests / OK；新增10項測試（含多個mutation subcases）後 **154 tests / OK**。
完整runner **19 runs、8 forced failures（均rc1）**；四個原始input SHA前後一致。
[完整命令、stdout/stderr與SHA](../research/firmware/acceptance_host_review_20261026/validation.json)。

獨立以Capstone重解三個核心函式，保存
[independent_capstone.asm](../research/firmware/acceptance_host_review_20261026/independent_capstone.asm)。
解析器／矩陣schema升至v2；詳細修正結論以
[HI3861L_SDIO_HOST_CONSUMER.md](HI3861L_SDIO_HOST_CONSUMER.md)為準。
本輪沒有網路取樣、實機、wire、ROM dump或target code執行。

變更範圍：host analyzer/tests/evidence、runner、host文件、相關交接／follow-up修正，
新增本驗收與下一輪Prompt；保留原144測試validation與before快照。

## 下一輪方向

**先做已定位MCU header producer → host netbuf pointer／type1 sink的靜態roundtrip。**
理由：host的資料指標與header指標不是只看同一函式就能視為同一基址，
目前已有MCU 0x48d436及host 0x5da4，適合以本地bytes檢查P/H/header欄位相容性。
這比在缺ROM bytes時繼續擴張total發布或硬體mapping假設更可操作。

交付可複製的[下一輪Prompt](HI3861L_PAYLOAD_ROUNDTRIP_NEXT_PROMPT_2026-10-26.md)。

## Payload roundtrip驗收修正（2026-10-26）

本輪roundtrip已驗收修正：local mode0 wrapper writer在hcc_structure_conversion 0x6314，
ops table也有本地初始化；外部wrapper缺口敘述撤回。MCU與host採不同位址空間的stream座標，
合成模型已materialize並比較bytes；logical len excess不等於physical overread。
修正後185 tests，見[驗收](HI3861L_ROUNDTRIP_ACCEPTANCE_2026-10-26.md)、
[成果](HI3861L_PAYLOAD_ROUNDTRIP.md)與[接手修正Prompt](HI3861L_ROUNDTRIP_CORRECTION_PROMPT_2026-10-26.md)。
