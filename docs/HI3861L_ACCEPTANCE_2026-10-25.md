# Hi3861L B/C 驗收與修正（2026-10-25）

## 結論

**修正後通過 L2 驗收。** B 已找到本映像的 dispatcher，並將 descriptor、entry.index、handler 間接呼叫連起；C 的版本應用層 buffer 靜態為 `18 0a 68 a6`、len=4。這些結論保留明列的 ROM/compiler helper ABI 假設；沒有 runtime capture、RAM dump 或完整 wire frame。

本輪範圍：T5，MODE=static；讀取 docs/AGENT_HANDOFF.md 後核對使用者成果與 bytes，依「不滿意就修正」直接修改分析器、回歸測試、機器產物與當前文件。未讀取私人憑證，未連裝置、未送命令、未刷寫。

## 最重要的更正：撤回上一輪錯位表格

我上一輪接受的 `{name_ptr,handler_ptr,mcu_id}` / `mcu_id=index+1` 是錯的。當時獨立解析使用同一個錯誤起點，雖然 bytes、數量、名稱都能對上，仍未以使用者指令驗證欄位邊界。

本輪 dispatcher 的實際使用證明：

| 項目 | 目前結果 |
|---|---|
| descriptor flash | [0x4a0930,0x4a0c18) |
| descriptor RAM | [0xdfe90,0xe0178)，startup copy4靜態alias |
| entry | 12 bytes，{u32 index; u32 name_ptr; u32 handler_ptr} |
| records | index 0..61，最後61為cmd_unknown_func/null |
| dispatcher | runtime0x41c93e / image0xf57e |
| table base | 0x41c942：l.li s2,0xdfe90 |
| name load | 0x41c954：lw a0,4(s2) |
| handler load | 0x41ca0e：lw a5,8(s2) |
| type/index | 0x41ca12：lbu a0,0(s2) |
| indirect call | 0x41ca16：c.jalr a5 |
| version handler | runtime0x41be02 / image0xea42，entry24→a0=24 |

原0x4a0934起點的第三個word是下一筆index；尾端0並非sentinel id。歷史驗收與prompt已加上「被取代」告示，保留審計歷程。

## 不滿意之處與已完成修正

| 問題 | 影響 | 修正 |
|---|---|---|
| 主static parser/JSON/CSV仍用錯位layout | 每次重跑繼續產生錯誤mcu_id | 共用dispatcher.parse_table；起點image0x93570；欄位改mcu_index；重生JSON/CSV |
| +0x54被解讀為84-byte prefix | 把pointer field誤當inline payload offset | 明確改為目的指標 `*(object+0x54)`；撤回prefix長度推論，更新schema與文件 |
| push/pop rcount mask為0x1f | sp16 bit8混入count，奇數sp16解碼錯誤 | 改0xf，rcount=0標reserved/unknown；多個count/sp16反例 |
| CFG漏c.beqz/c.bnez | match/null分支缺少target/fallthrough | 補入分塊與successors；dispatcher現為93 instructions / 29 blocks |
| response摘要與部分checks手填 | 有效opcode改變後仍可能報相同payload | 校驗關鍵解碼指令與send target；版本bytes由已驗證immediate/index形成 |
| 把0x421836/0x422432/0x424ae4稱ROM | 不必要地要求實機ROM採集 | 更正為image0x14476/0x15072/0x17724，優先本機靜態研究 |
| 窄xref負面結果被過度解釋 | 可能誤排除其他caller或表 | 限定為code slice、JAL/l.li與raw-word pattern，不作全程式排除 |
| helper語義/ABI隱含假設 | 將條件模型表述為無條件閉環 | JSON與文件明列length/compare、save/restore、logging stack假設 |

+0x54的判斷重點：`lw`取出欄位值作目的指標，與`addi`形成object+0x54地址是兩件事。尚未還原allocation/headroom，不能由offset推出prefix。完整wire frame仍未證，理由是下游組裝與傳輸尚未閉環，不是已發現84-byte header。

## 版本、喚醒、reset的界線

- version：entry24→a0=24；store到sp+8，sh形成0a68，sb形成a6；send len4。四個48-bit slots按固定commit的LLI規格解碼為log字串載入。
- wakeup：entry20；application buffer為14+dynamic reason，len2。reason helper與post-adjust helper在映像內，可繼續分析。
- reset：entry31；status==1的send路徑為1f+flag_low8，len2；flag helper也在映像內。
- 名稱helper的精確ROM實作仍未知。index38的host/MCU名稱分歧與null handler成立；「host→default61」是以length/bounded bytewise compare為假設的查找模型。
- save/restore co-routines需遵循推定compiler ABI，logging不覆寫caller-owned buffer；目前尚無ROM實作或runtime trace直接驗證這些假設。
- `0x492000`不是此dispatcher載入的命令表；其全域用途仍未知。

## 驗證證據

執行：

```bash
python3 research/firmware/validate_hi3861l_acceptance.py
```

[validation.json](../research/firmware/acceptance_20261025/validation.json) 保存完整命令、stdout/stderr、expected及actual exit code：

- ISA self-test、static、memmap、dispatcher、response：rc=0。
- static、dispatcher、response的 --force-check-failure：rc=1。
- unittest discover：**27 tests / OK**（send-object follow-up 追加前；追加後 40）。
- mutation測試：改version store寬度、wakeup len、dispatcher index欄位時拒絕產生原結論。
- compressed branch及push/pop欄位反例通過。
- firmware、code、encoder前後SHA-256一致。code仍為 `e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7`。

公開ISA規格已取回並核對三份SHA，存於驗收目錄。它們來自[固定commit的Huawei extension原始文件](https://github.com/riscvarchive/riscv-code-size-reduction/tree/cf3de021544e7c7458342b7161ae03f74abfe911/existing_extensions/Huawei%20Custom%20Extension)。不是vendor objdump，也不宣稱規格庫與目標SDK同版；LLI及load/store樣本由目標bytes支持。

## 變更與相容性

程式：hi3861l_static.py、hi3861l_isa.py、hi3861l_dispatcher.py、hi3861l_response.py；
新增test_hi3861l_acceptance.py與validate_hi3861l_acceptance.py；原GateTests的response asm改為暫存輸出。
重生static/dispatcher/response JSON、CSV、samples、asm，更新response schema。
當前protocol/static map/memmap/dispatcher/response文件與AGENT_HANDOFF的T5入口同步修正；
2026-10-24驗收/prompt保留但標為歷史。

**有意的相容性變更：CSV/JSON的mcu_id改為mcu_index。** 消費者應按新欄位讀取；舊欄位不能保留成貌似有效的別名。

## 下一步（本輪 follow-up 前的歷史紀錄）

優先從本機bytes追send object的指標來源、allocation/headroom、copy-like返回值、0x48dc24之後queue/function-pointer，並分析三個映像內helper。
這輪不需要runtime採集；若最終仍遇ROM斷點，再提出具體位址/長度/假設與採集用途，由人類決定。

可直接交給其他Agent：[下一輪Prompt](HI3861L_NEXT_PROMPT_2026-10-25.md)。

## 2026-10-25 send-object follow-up

本輪在同一個 T5/L2 邊界內補上 send object 與 pending queue 的靜態證據；沒有 runtime、沒有 RAM dump、沒有連線。

已新增：

- [HI3861L_SEND_OBJECT.md](HI3861L_SEND_OBJECT.md)
- `research/firmware/send_object_evidence.json`
- `research/firmware/helper_evidence.json`
- `research/firmware/hi3861l_send_object.py`
- `research/firmware/send_object_disassembly.asm`
- `research/firmware/tests/test_hi3861l_send_object.py`

主要結果：

- `object+0x50` 是 base buffer、`object+0x54` 在 copy 前是 payload pointer；copy 目的為 `*(object+0x54)`，不是 `+0x54` 這個欄位 offset。
- allocator 先加 `0x40` headroom，buffer size 為 `len+0x5f`；`0x48d12a` 再把 pointer 改成 `payload - G`，G 由 `0xe0be0` 讀取（靜態 image byte `0x40`）。
- `0x48d436` 在 `node+0` 寫 4-byte 本地 header；version len4/seq0 為 `10 1e 40 00`，wakeup len2 為 `10 1e 20 00`。
- queue path 條件為 `status == 5 && *(u8*)0xebcfc != 0`；`0x48d31a` append 到 `0xeb2b0`，`0x48e092` give `0xec7ec` semaphore。
- `0x48d1ac` 把 `0xe0bbc` 註冊到 `0xeb250`；table `+0x10` 是 `0x48ce78`（type0 completion/free-like），不是已證 on-wire send。
- `0x421836` 是 `*(u32*)0xe1c14` getter；`0x422432` 只在 `0xe1c18 == 1` 時把 `*(u32*)0xe1c80` 寫到 out；`0x424ae4` 的 mode/回傳分支已保存。

**未證**：`object+0x0c`/`node+4` 的型別、`status == 5`/`0xebcfc` 的語義、pending list consumer、完整 wire frame。最後已證站是 header 寫入、list append、semaphore give。

驗證：`python3 research/firmware/validate_hi3861l_acceptance.py` 重新執行，`success=true`、inputs unchanged；`unittest discover` 為 **40 tests / OK**（原 27 + 本輪 13）。`hi3861l_send_object.py --force-check-failure` 回傳 1。validation.json 已包含新 analyzer 的正常與故意失敗紀錄。

## 2026-10-25 pending consumer follow-up

`0xeb2b0` 的 CPU consumer 已定位（wait task `0x48e0a8` -> `0x48da66` -> pop `0x48d394` -> span `0x48d412` -> table `0xebd00` -> submit `0x490e20`）。node+4 以數值 padded span 使用；node+0 只作為 table entry 的 node pointer，CPU consumer 未 dereference。submit 目前寫 `0x11b830` 與 `0x40340140..`；`0x4034013c` 因 `+0x10==0` 被跳過。硬體/wire 仍未證。

證據與 65 tests 見 [HI3861L_PENDING_CONSUMER.md](HI3861L_PENDING_CONSUMER.md)、`acceptance_pending_consumer/validation.json`。
