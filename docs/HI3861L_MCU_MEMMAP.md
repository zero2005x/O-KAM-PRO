> 2026-10-25 驗收更新：descriptor 為 flash `0x4a0930` / RAM `0xdfe90` 的 `{index,name_ptr,handler_ptr}`。舊 `mcu_id=index+1` 是錯位讀法；dispatcher/type 的 L2 證據見 [DISPATCHER](HI3861L_DISPATCHER.md)、[RESPONSE](HI3861L_RESPONSE_EVIDENCE.md) 與 [本輪驗收](HI3861L_ACCEPTANCE_2026-10-25.md)。

# Hi3861L MCU Runtime Memory Map（load base 0x40d3c0）

> 對象：BMW1 門鈴，fw `48.101.170.15`
> 範圍：純本機靜態；不執行 MCU、不連線裝置。
> 重現：[`hi3861l_memmap.py`](../research/firmware/hi3861l_memmap.py) → [`hi3861l_memmap.json`](../research/firmware/hi3861l_memmap.json)

---

## 0. 結論

本輪把 MCU 載入基址從 `0x0` 改為 **`0x40d3c0`**。這不是從 base 0 的 `auipc` 結果反推，而是用三個獨立約束：

1. Hi3861 RAM 範圍（`0x000d8000..0x0011e000`）；
2. startup 的 BSS/copy 目的必須落在 RAM；
3. copy3→copy4→BSS4 的位址必須連續。

只有 **`0x40d3c0`** 同時滿足；`0x0`、`0x400000`、`0x410000` 都被排除。

| 項目 | base `0x40d3c0` |
|---|---:|
| `gp` | `0x0011a9c0` |
| `sp` | `0x001195c0` |
| `mtvec` | `0x000dc405` |
| copy1 | image `0x943a0` → RAM `0x0011d7e0`，`0x6e8` bytes |
| BSS1 | `0x0011a9c0..0x0011d7b4` |

> `0x40d3c0` 也是公開 Hi3861 技術筆記中的 kernel 載入位址（`FLASH_BASE + 0xD3C0`）：[hi3861_notes](https://github.com/koendv/hi3861_notes)。這是第三方整理，不是官方 datasheet；本輪只用它做交叉檢查，主要證據是內部的 RAM/copy 約束。

---

## 1. 座標系（修正）

**解壓後 image offset 不能加固定值變成原始 `.bin` offset。** 原始韌體在 `0x6f2428` 是 LZMA header，不是 image。

正確座標：

| 座標 | 定義 | 轉換 |
|---|---|---|
| **raw file offset** | 原始 `.bin` | 只適用壓縮 payload，**不能**從 image 線性換算 |
| **compressed payload** | partition `0x3c0`，file `0x6f2428` | 377,105 bytes |
| **nested offset** | 解壓後 nested 容器 | `image_offset + 0x3c0` |
| **body offset** | nested body | `image_offset + 0x140` |
| **image offset** | RISC-V code slice | 0 = body `0x140` |
| **runtime** | 執行位址 | `load_base + image_offset` |

例子：

```text
image 0x0       -> nested 0x3c0 -> body 0x140 -> runtime 0x40d3c0
image 0x4e006   -> nested 0x4e3c6 -> body 0x4e146 -> runtime 0x45b3c6
image 0x863a4   -> nested 0x86764 -> body 0x864e4 -> runtime 0x493764
```

原始檔案 `0x6f2428` 是 **LZMA payload**，不是 image；兩者不是同一個座標系。

---

## 2. 載入基址候選比較

`hi3861l_memmap.py` 對每個 base 重新解 startup（AUIPC 使用 runtime PC），再檢查：

- `gp/sp/mtvec` 是否落在 RAM；
- copy/BSS 目的是否落在 RAM；
- copy1/3/4 的來源是否落在 image；
- copy3/copy4 的 signed size 是否為正。

| base | gp | sp | copy3 size | copy4 size | 結果 |
|---:|---:|---:|---:|---:|---|
| `0x0` | `0xffd0d600` | `0xffd0c200` | `-0x409960` | `-0x40c560` | 排除：gp/sp/mtvec 不在 RAM；copy3/4 負 |
| `0x400000` | `0x10d600` | `0x10c200` | `-0x9960` | `-0xc560` | 排除：copy3 dest `0xcf040` 低於 RAM 起點；copy3/4 負 |
| `0x410000` | `0x11d600` | `0x11c200` | `0x66a0` | `0x3aa0` | 排除：copy1 dest `0x120420`、BSS1 end `0x1203f4` 超過 RAM end `0x11e000` |
| **`0x40d3c0`** | **`0x11a9c0`** | **`0x1195c0`** | **`0x3a60`** | **`0xe60`** | **接受：所有 copy/BSS 在 RAM；copy3/4 正；layout 連續；mtvec base/mode 有效** |
| `0x40d3bc` | `0x11a9bc` | `0x1195bc` | `0x3a5c` | `0xe5c` | 排除：copy3/copy4/BSS4 不連續 |
| `0x40d3c4` | `0x11a9c4` | `0x1195c4` | `0x3a64` | `0xe64` | 排除：copy3/copy4/BSS4 不連續 |
| `0x40d400` | `0x11aa00` | `0x119600` | `0x3aa0` | `0xea0` | 排除：copy3/copy4/BSS4 不連續 |

### 為什麼 `0x410000` 看起來合理但仍被排除

它讓 copy3/copy4 的 signed size 變正（`0x66a0`/`0x3aa0`），但同時把 BSS1 和 copy1 推到 RAM 之外：

```text
BSS1   0x11d600..0x1203f4   (end > 0x11e000)
copy1  0x120420..0x120b08   (start > 0x11e000)
```

Hi3861 的 RAM 只到 `0x11e000`；因此 `0x410000` 不是有效 base。

### 為什麼 `0x400000` 也被排除

`0x400000` 讓 gp/sp 落在 RAM，但 copy3 的目的 `0xcf040` 低於 RAM 起點 `0xd8000`，且 copy3/copy4 的 signed size 仍是負值。它不是完整解。

---

## 3. Startup 值（base `0x40d3c0`）

### `gp` / `sp`

```asm
0x4e024  auipc gp, 0xffcbf
0x4e028  addi  gp, gp, 0x5dc
0x4e02c  auipc sp, 0xffcbe
0x4e030  addi  sp, sp, 0x1d4
```

以 runtime PC 計算：

```text
gp = 0x40d3c0 + 0x4e024 + 0xffcbf000 + 0x5dc = 0x11a9c0
sp = 0x40d3c0 + 0x4e02c + 0xffcbe000 + 0x1d4 = 0x1195c0
```

### `mtvec`

```asm
0x4e012  auipc t0, 0xffc81
0x4e016  addi  t0, t0, 0x32
0x4e01a  c.addi t0, 1
0x4e01c  csrw  mtvec, t0
```

```text
mtvec = 0x40d3c0 + 0x4e012 + 0xffc81000 + 0x32 + 1 = 0x0dc405
```

`0xdc405` 在 RAM 內，且剛好在 BSS3/copy3 區；可作為 RAM vector 的候選。

---

## 4. BSS clears（base `0x40d3c0`）

| # | start | end | size |
|---|---:|---:|---:|
| 1 | `0x11a9c0` | `0x11d7b4` | `0x2df4` |
| 2 | `0x11dee0` | `0x11dfb0` | `0xd0` |
| 3 | `0x0dc000` | `0x0dc400` | `0x400` |
| 4 | `0x0e0cc0` | `0x0ed9a0` | `0xcce0` |

全部落在 RAM `0x0d8000..0x11e000`。

---

## 5. Data copies（base `0x40d3c0`）

| label | source | dest | size | iterations | 狀態 |
|---|---|---:|---:|---:|---|
| copy1 | `0x4a1760` | `0x11d7e0` | `0x6e8` | 442 | executed |
| copy2 | `0x3fd7e0` | `0x11d7c0` | `0x8` | 2 | executed；source 在 image 外（低於 base） |
| copy3 | `0x49cea0` | `0x0dc400` | `0x3a60` | 3,736 | executed |
| copy4 | `0x4a0900` | `0x0dfe60` | `0xe60` | 920 | executed |

### 迴圈語義

copy3/copy4 的順序是：

```asm
lw
sw
addi t0,4
addi t1,4
blt t1,t2, -0xc
```

`lw/sw` 在尾端比較之前，所以 **至少執行一次**。本輪的 `iterations` 是：

- `signed_delta <= 0` → 1 次；
- 否則 `ceil(signed_delta / 4)`。

先前把 copy3/copy4 寫成「完全不執行」是錯的；已修正。

### 連續 layout

```text
BSS3     0x0dc000..0x0dc400
copy3    0x0dc400..0x0dfe60
copy4    0x0dfe60..0x0e0cc0
BSS4     0x0e0cc0..0x0ed9a0
```

以及：

```text
BSS1     0x11a9c0..0x11d7b4
copy1    0x11d7e0..0x11dec8
BSS2     0x11dee0..0x11dfb0
```

這個「copy3 終點 = copy4 起點、copy4 終點 = BSS4 起點」的連續性是 base `0x40d3c0` 的內部證據；其他候選無法同時對上。

---

## 6. Image ↔ runtime 映射

| 內容 | image | body | runtime（base `0x40d3c0`） |
|---|---:|---:|---:|
| reset vector | `0x0` | `0x140` | `0x40d3c0` |
| startup | `0x4e006` | `0x4e146` | `0x45b3c6` |
| `app_cmd_handler_*` | `0x85b84` | `0x85cc4` | `0x492f44` |
| `cmd_id:%d...` | `0x86208` | `0x86348` | `0x4935c8` |
| `cmd_*` 表 | `0x863a4` | `0x864e4` | `0x493764` |
| `cmd_unknown_func` | `0x868b0` | `0x869f0` | `0x493c70` |

字串區不在 copy1/copy2 的目的；若 image 以 `0x40d3c0` 執行，runtime 就是表中的 `0x493xxx`。

---

## 7. 新線索：`0x492000` 指標表與 `0x4a0930` 命令表

在 runtime `0x492000`（image `0x84c40`）有 **67 個 4-byte 絕對指標**，全部指向 image 內的 `0x78xx..0x9bxx` 區。例如：

```text
0x492000: 0x00414c78 -> image 0x78b8
0x492004: 0x00414c6a -> image 0x78aa
0x492008: 0x00414bd2 -> image 0x7812
...
0x49210c: 0x00416f22 -> image 0x9b62
```

- 這是目前最像 **handler/registration table** 的資料結構。
- 67 個 entry，比 61 個命令多 6 個；可能是 61 命令 + 6 個特殊 entry，也可能是別的表。
- 但真正已確認的是 flash `0x4a0930` / RAM `0xdfe90`（image `0x93570`）的 **command descriptor table**：62 entries × 12 bytes，格式 `{index, name_ptr, handler_ptr}`。
- entry 24 = `cmd_get_wifi_version`，`index=24`，handler runtime `0x41be02`（image `0xea42`）。
- entry 38 的 handler 是 null；且名稱是 `cmd_3861_check_sdio_trans`（少一個 `l`）。
- 這個表已足以定位三條查詢的 MCU handler；**dispatcher已定位為0x41c93e，a0由0x41ca12讀取entry.index**。

---

## 8. 命令引用狀態

用修正後的 scanner 對 runtime 字串區 `0x492dc0..0x493e10` 掃描（Capstone 線性；HiSilicon `l.li` 仍可能造成 desync）：

```text
hits = 0
```

但這不是「沒有引用」的結論：

- 掃描器現在已通過壓縮、GP、覆寫、branch clobber 測試；
- 字串區在 runtime `0x493xxx`，但直接 PC-relative/GP-relative 仍然 0；
- `0x492000` 指標表可能是間接引用來源；
- 尚未索引該表或做完整 CFG。

`cmd_get_wifi_version` 的 **MCU handler 已確認**（descriptor table entry 24 → image `0xea42`）；`app_hi_channel_cmd_init`／`cmd_id:%d...` 的程式引用仍未人工確認。

---

## 9. 版本查詢的斷點

```text
host/kernel: encoder → netlink 28 → hichannel.ko → 64-byte HCC → SDIO   [已證實]
MCU: descriptor table flash0x4a0930/RAM0xdfe90 entry 24 → handler image 0xea42          [已定位]
MCU: handler 硬編碼 version 10.104.166；準備 4-byte payload              [已定位]
MCU: dispatcher 0x41ca12載入index → 0x41ca16 c.jalr                   [L2，helper ABI假設]
host: netlink type 28 → callback → type 24 → 0x4d290c                   [已證實]
```

host預期至少4 bytes；MCU handler靜態len=4，完整wire frame及runtime未證。

---

## 10. 重現

```bash
python3 research/firmware/hi3861l_static.py   # 產生 analysis/hi3861_code.bin
python3 research/firmware/hi3861l_memmap.py --load-base 0x40d3c0
# 預設也會比較 0x0、0x400000、0x410000
```

輸出：

```text
chosen base=0x40d3c0 gp=0x11a9c0 sp=0x1195c0 mtvec=0xdc405
base=0x00000000 ... accepted=False
base=0x00400000 ... accepted=False
base=0x00410000 ... accepted=False
base=0x0040d3c0 ... accepted=True
base=0x0040d3bc ... accepted=False
base=0x0040d3c4 ... accepted=False
base=0x0040d400 ... accepted=False
```

---

## 11. 仍缺的 artifact

- dispatcher已定位；待獨立核對名稱helper與save/restore ABI。
- `0x492000` 67-entry 指標表的用途；目前不預設它是命令表。
- version type已靜態追至entry.index；未有runtime寄存器或wire capture。
- 若 image 不是以 `0x40d3c0` 執行，bootloader/loader 的 mapping 證據；目前公開 boot 流程與內部 layout 都支持此 base。
