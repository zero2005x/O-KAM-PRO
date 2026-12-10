# Hi3861L Acceptance Gate Validation（2026-10-24）

> 對應 [`HI3861L_ACCEPTANCE_2026-10-24.md`](HI3861L_ACCEPTANCE_2026-10-24.md) 的 P0-A。
> 本紀錄只證明工具與布局閘門；不是實機 trace。

## 0. 環境

| 項目 | 值 |
|---|---|
| Python | 3.14.7 |
| Capstone | 5.0.7 |
| code slice | `research/firmware/analysis/hi3861_code.bin` |
| code SHA-256 | `e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7` |
| firmware | `9390bee2aefeda95653c621cf8b650b7388e55c084a7ad362e76c0a5a77319c3` |
| encoder | `023518f571e323a16fe5d773e26e09866b4eed43f4fb0c1618d3283582ff57c5` |
| hichannel.ko | `49b0351904c6eb469652f28e7b96384a3dbbdca99d412aa9090d7bf7e9ef8441` |

## 1. 命令與退出碼

```text
python3 research/firmware/hi3861l_static.py
  exit 0
  checks: 32, all bool true

python3 research/firmware/hi3861l_static.py --force-check-failure \
    --csv /tmp/forced.csv --json /tmp/forced.json
  exit 1
  (deliberate gate test; proves checks are not ignored)

python3 research/firmware/hi3861l_memmap.py
  exit 0
  chosen base=0x40d3c0
  accepted candidates: only 0x40d3c0

python3 research/firmware/hi3861l_memmap.py --force-check-failure \
    --json /tmp/forced-mem.json
  exit 1
  (deliberate gate test)

python3 research/firmware/hichannel_static.py
  exit 0
  identity_ok=True

python3 -m py_compile research/firmware/*.py
  exit 0
```

`hi3861l_static.py` 現在 `--force-check-failure` 會把 `forced_failure=False` 放入 checks，最後 `return 0 if all(checks.values()) else 1`；因此正常資料 rc=0、刻意失敗 rc=1。

## 1.1 原始 binary 只讀

```text
sha256sum firmware_48.101.170.15.bin encoder > before
python3 research/firmware/hi3861l_static.py
sha256sum firmware_48.101.170.15.bin encoder > after
diff -u before after   # exit 0, no output
```

`checks.input_hashes_unchanged` 也是 true；`hi3861l_static.py` 不再寫回 `FW`/`ENCODER` 路徑。

## 2. 本次修正

1. **xref scanner 顯式座標**
   - `load_base=0x40d3c0` 傳入 `md.disasm(code, load_base)`；AUIPC 使用 runtime PC。
   - target 以 runtime 座標表示；支援 flash 與 RAM alias：
     - `mcu_strings_flash` `[0x492dc0,0x493e10]`
     - `descriptor_flash` `[0x4a0934,0x4a0c1c]`
     - `descriptor_ram_alias` `[0x0dfe94,0x0e017c]`
   - hits 區分 `form` / `read` / `deref`，並保留 `image_offset`。
   - 不再把單獨的 `lui/auipc` 當成完整位址命中；避免 `lui 0xe0` 之類的假陽性。
2. **完整 bool 聚合與退出碼**
   - MIPS 5 個具名 bool、RISC-V 12 個具名 bool 全部納入 checks。
   - `hits` 仍保留為觀察欄位，**不**混入 bool 聚合。
   - `input_hashes_unchanged` 也納入 checks。
   - `--force-check-failure` 驗證非零退出。
3. **memmap accepted 收緊**
   - 納入 `mtvec_base` / `mtvec_mode`。
   - 納入 copy3→copy4→BSS4 連續性。
   - 納入所有 copy 的完整 dest 範圍與 copy1/3/4 的完整 source 範圍。
   - copy2 外部來源以 `copy2_external_assumption` 明列，不混入 image source 檢查。
   - `iterations=None` 表示 unknown；不再用 `1` 冒充已解出。
4. **附近 base 反例**
   - `0x40d3bc`、`0x40d3c4`、`0x40d400` 全部 `accepted=False`，原因是 layout 不連續，不是「base 必須等於常數」。
5. **原始 binary 只讀**
   - `hi3861l_static.py` 不再把 `firmware`/`encoder` 寫回來源路徑；只輸出 `analysis/` 下的衍生檔。
   - `input_hashes_unchanged=True`。

## 3. 測試觀察

```text
mips_addiu_24: True
mips_addiu_minus1_signed: True
mips_ori_ffff_zero_extended: True
mips_plain_24: True
mips_delay_override_unknown: True

riscv_positive_auipc_addi_lw: True
riscv_compressed_lui_c_addi_lw: True
riscv_negative_wrong_range: True
riscv_register_overwrite_no_stale_read: True
riscv_branch_clears_state: True
riscv_gp_relative: True
riscv_compressed_c_li_c_addi: True
riscv_compressed_c_mv: True
riscv_compressed_c_add: True
riscv_nonzero_load_base_auipc: True
riscv_absolute_ram_table_read: True
riscv_pointer_deref_unknown: True
```

`mcu_xref` 在 descriptor flash/RAM alias 上仍是 **0 target hits**；另有 174 個 `deref_unknown`（無可驗證 target），沒有混入 hits。這是 negative observation。原因是線性掃描遇到 HiSilicon 48-bit `l.li` 會 desync，且 descriptor 表由獨立 62×12 bytes parser 讀出。**不能**把 0 hits 當成沒有 dispatcher。

## 4. 基線差異

| 項目 | 舊 | 新 |
|---|---|---|
| scanner 解碼 PC | image 0 | `load_base`（預設 0x40d3c0） |
| scanner target | 舊 `0x85a00..0x86a50` | runtime flash strings + descriptor flash + RAM alias |
| hits | 只記 target | `form/read/deref`，含 image_offset |
| 失敗退出 | 固定 0 | 全部 bool checks 失敗即 1；`--force-check-failure` 可驗證 |
| memmap accepted | 未含連續性/mtvec | 完整 layout 條件 |
| 原始 binary | 可能被重寫 | 只讀，前後 SHA 不變 |

## 5. 已知限制

- `l.li`/`ldmia` 等自訂指令未在 scanner 中完整解碼；descriptor table 是獨立 parser 的結果。
- `0x4a0934` 表的 dispatcher（索引、名稱比對、間接呼叫）仍未定位。
- version handler 的 `a0/type` 仍是推論；payload bytes 常數與 len 已有靜態證據。
- 本紀錄沒有實機 RAM/ROM 或 netlink/SDIO trace。

## 6. 產物

- [`hi3861l_static.py`](../research/firmware/hi3861l_static.py)
- [`hi3861l_memmap.py`](../research/firmware/hi3861l_memmap.py)
- [`hi3861l_static.json`](../research/firmware/hi3861l_static.json)
- [`hi3861l_memmap.json`](../research/firmware/hi3861l_memmap.json)
- [`hi3861l_commands.csv`](../research/firmware/hi3861l_commands.csv)
