# Hi3861L ROM ABI 來源核對（驗收修正版，2026-10-25）

TARGET：T5，`research/firmware/analysis/hi3861_code.bin`，SHA-256
`e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7`。
MODE：static；本輪沒有連裝置或執行 SDK/target code。

## 結論與證據界線

公開 SDK 支持 SDIO 結構、register 常數與函式行為的強匹配，修正後有條件通過 L2。
`0x490e20` 與 `hi_sdio_write_extendinfo` 的欄位、條件、copy 及 register 行為高度一致；
`0x11b5a0` / `0x11b800` 可給予 `g_extend_func_info` / `g_sdio_info` 的強匹配標籤。
這些是來源對照命名，不代表取得 target symbol table 或 target 精確 SDK build。

**撤回舊版「SDK 5 args、target 4 args，所以排除 memcpy_s/memset_s」。**
Pinned `sdio_slave_flash.o` 的 `.rela.text.hi_sdio_write_extendinfo+0x28`
明確連到 `memcpy_s`，而呼叫前只見 a0–a3 設定，沒有 a4 設定。
這與 target `0x490e36..0x490e48` 的四個明確參數相容。
`0x3fb822` 恢復為 `memcpy_s` 候選；`0x3fb8e0` 保持未知，不能靠四參數排除。
參數設定的數量也不等於完整 prototype 證明。

另更正：`0x48d0fc` 呼叫 **`0x3fb822` copy-like helper**，不是 zero/memset；
該點參數為 destination、L、input、L。

## 來源、版本與重現

- 公開 repo：<https://gitee.com/openharmony/device_soc_hisilicon>
- Pinned commit：`18aff8b7b1cad5023cc1b5ef09096dccf82b80c5`，報告 tag `OpenHarmony-v3.2-Beta1`。
- Header：[hi_sdio_device.h](https://gitee.com/openharmony/device_soc_hisilicon/blob/18aff8b7b1cad5023cc1b5ef09096dccf82b80c5/hi3861v100/sdk_liteos/include/hi_sdio_device.h)
- Register header：[sdio_device.h](https://gitee.com/openharmony/device_soc_hisilicon/blob/18aff8b7b1cad5023cc1b5ef09096dccf82b80c5/hi3861v100/sdk_liteos/platform/drivers/sdio/sdio_device.h)
- Snapshot：[source_manifest.json](../research/firmware/rom_abi_sources/openharmony-v3.2-beta1/source_manifest.json)。包含完整 SHA、大小與來源資訊；解析器另有獨立 pinned hash/inventory，空 manifest 不再通過。
- Header 的授權聲明為 Apache-2.0；保存的 LICENSE 檔是聲明，不是完整授權全文；第三方條款另見 NOTICE。
- 舊版矩陣的三 tag 比較是手填表，舊 `version_comparison_consistent` 只驗證表內一致性，沒有取回 git object。
  本輪網路核對紀錄另存 `acceptance_rom_abi_review_20261025/upstream_version_probe.json`；以該紀錄的逐項結果為準。
  immutable commit 檔案相同也不能證明 target build 相同，亦不能由三個樣本推論所有中間版本均未變更。

| 檔案 | SHA-256 |
|---|---|
| hi_sdio_device.h | `020b1fa8628d1cb1ef851bcb89b3808c8dbc11279aa37454b3847b24f26aa7bd` |
| sdio_device.h | `605d6f92981da3492d169b2417a9b2113a3e6b09cc206c8252f5fdcb1972a0a6` |
| libsdio.a | `f6a9800765c14ffcf94795846be97e0411c37824c3db105d53d1ce3801f1b779` |
| libbsp_base.o | `62df2ac63be1ea647ee28b4b99ee38e51e08b455c8ebc14d9e3991640456a565` |

## 結構與 target 錨點

`hi_sdio_extendfunc`：

| field | offset |
|---|---:|
| int_stat / msg_stat | 0x00 / 0x04 |
| xfer_count / credit_info | 0x08 / 0x0c |
| credit_isvalid | 0x10 |
| comm_reg[64] | 0x11..0x50 |
| commreg_isvalid | 0x51 |
| valid_commreg_cnt | 0x54 |
| sizeof | 0x58 |

SDK body 是 relocatable code；`g_extend_func_info` relocation 在 +0x18/+0x24，
`memcpy_s` 在 +0x28，`g_sdio_info` 在 +0x38/+0x3c。
原解析器只檢查 target offset 集合就宣稱 strong body match，漏掉來源與控制流核對。
修正版保存來源完整指令、relocation，另核對來源函式 fingerprint 與 target 23 個具 register/branch 的指令錨點。
這是窄範圍、可審查 fingerprint，沒有宣稱通用語義等價。

| target site | 實際指令/意義 |
|---|---|
| 0x490e26 | `c.lw s1,0x54(a0)` |
| 0x490e28 | `addi a4,zero,0x40`；**不是舊報告 0x490e2a c.li** |
| 0x490e32 | `blt a4,s1,+0x4a`；**不是舊報告 0x490e2e** |
| 0x490e3a/3e/42/48 | a3=a1=0x58，a0=0x11b5a0，call 0x3fb822 |
| 0x490e50/54/5a | load xfer_count，base=0x11b800，store +0x30 |
| 0x490e5c/62/66/68/6e | credit_isvalid==1 才寫 credit_info 到 0x4034013c |
| 0x490e70/76 | commreg_isvalid==1 才進入 extend loop |
| 0x490e86/90/92/9a | +0x11 取 word、store word、inclusive loop，base=0x40340140 |

舊報告也把 `0x490e5e/74/88` 當作指令起點；實際是 `0x490e5c/70/9a`。
精確坐標以 matrix v2 的指令錨點與 disassembly 為準。

## Register 與寫入長度

SDK：base `0x40340000`、credit offset `0x13c`、extend offset `0x140`、extend block 長度 64。
因此 `0x4034013c/140` 的 SDIO FUN1 credit/extend 常數匹配成立。
這描述 register 角色，不是 target DMA engine 實作或 host 已讀取的證明。

目前 consumer：credit_isvalid=0，跳過 credit write；commreg_isvalid=1，進入 extend loop。
**64 是來源陣列/block 容量，不是本路徑每次固定寫 64 bytes。**
count=`N & ~3`，非負值實際寫 `floor(count/4)+1` 個 word；N=32 時寫 9 words =36 bytes。
最後零 word 來自 descriptor 初始化，硬體 terminator 語義未證。

## Callback slots 與 ROM 候選

兩張 target table 現從 instruction stores 重建，不依賴舊 evidence JSON。
來源 `hi_sdio_intcallback` 的順序與 arity：

| slot | target | SDK slot | args |
|---:|---|---|---:|
| 0 | 0x48d5b2 | rdstart_callback | 2 |
| 1 | 0x48d296 | rdover_callback | 0 |
| 2 | 0x48d20c | rderr_callback | 0 |
| 3 | 0x48d7e0 | wrstart_callback | 2 |
| 4 | 0x48d946 | wrover_callback | 0 |
| 5 | 0x48db96 | processmsg_callback | 1 |
| 6 | 0x48d21e | soft_rst_callback | 0 |

表形狀與位置對應是 L2；**target slot 的 SDK 事件名稱取決於 0x3f29de 的候選身分成立**。
不能因 header 順序與表長相同就宣稱 ROM event dispatch 已證。
SDK registration body 逐欄 copy 到 g_chan_callback；target ROM 是否相同仍未知。

| address | API 候選 | 身分界線 |
|---|---|---|
| 0x3f29de | hi_sdio_register_callback | table/呼叫形狀相容，無 target body/map |
| 0x3f2b5e | hi_sdio_set_admatable | 4 明確參數 dest/index/ptr/len，相容 |
| 0x3f2b86 | hi_sdio_complete_send | 2 明確參數，相容 |
| 0x3f2b9c | hi_sdio_set_pad_admatab | 3 明確參數，相容 |
| 0x3f2af0 | hi_sdio_send_data | total 一參數，相容 |
| 0x3f3032 | hi_sdio_get_extend_info | 回傳 descriptor pointer，相容 |
| 0x3fb822 | memcpy_s | SDK caller relocation 與 target setup 強支持候選，尚無 target body/map |
| 0x3fb8e0 | memset_s 或其他 zero-like helper | 未定；四參數不足以排除 |

SDK `hi_sdio_admatable` 是 8-byte entry；SDK helper 寫 param=0x21、len、address。
這是 **source-only 實作證據**；target serializer 建立 ADMA table 的命名仍依候選 helper 成立。
`0x490e20` 寫 extend info，`0x48d5b2` 的 a1 是另一個 table destination；兩者目的地不同。

## 未解與驗證

缺 target ROM bytes/map、精確 build、ROM table copy 與 dispatch、callback 互斥/重用、SDIO host/wire。
下一輪先研究本地 T4 `hichannel.ko` 的 host consumer，見
[接手 Prompt](HI3861L_SDIO_HOST_NEXT_PROMPT_2026-10-25.md)。

矩陣 schema v2；source-only、conditional mapping、candidate、strong fingerprint 分開。
舊 `acceptance_rom_abi/validation.json`（114 tests）保留為歷史。
修正後結果：[validation.json](../research/firmware/acceptance_rom_abi_review_20261025/validation.json)，
122 tests、17 runs、7 forced failures、原始 firmware/code/encoder SHA 不變。

```bash
python3 research/firmware/hi3861l_rom_abi_sources.py
python3 research/firmware/validate_hi3861l_acceptance.py --out-dir research/firmware/acceptance_rom_abi_review_20261025
```
