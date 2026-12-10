# `tag_usr0_mtd.ko`、PersonDet 模型路徑與升級驗證（G1 靜態）

> 對象：BMW1 門鈴，fw `48.101.170.15`
> 分析：2026-10-24，**G1 純靜態**；沒有連線實機、沒有寫入、沒有送任何命令。
> 相關文件：[Hi3861L WiFi 子系統](HI3861L_WIFI.md)、[韌體分析](FIRMWARE_ANALYSIS.md)

---

## 1. `tag_usr0_mtd.ko`（5,253 bytes，未 strip）

檔案：`research/firmware/rootfs_extract/lib/modules/3.10.14-Archon/tag_usr0_mtd.ko`

### 1.1 節點與生命週期

`tag_init`（file `0x230`）依序做：

1. `proc_mkdir("taguser", NULL)` → 建立 `/proc/taguser/`。
2. `proc_create_data("usr0", 0777, tag_user_proc_dir, &tag_user_proc_fops, NULL)`
   → 建立 **`/proc/taguser/usr0`**。
3. 失敗時 `printk("%s proc create %s failed\n", ...)`。

`tag_exit` 移除 `/proc/taguser/usr0` 與 `/proc/taguser/`。

`tag_user_proc_fops`（`.data` `0x450`）的 relocation 顯示：

| fops 偏移 | 符號 | 意義 |
|---|---|---|
| `+0x00` | `__this_module` | owner |
| `+0x04` | `seq_lseek` | llseek |
| `+0x08` | `tag_user_proc_read` | read |
| `+0x0c` | `.text`（`0x68`） | write（no-op） |
| `+0x2c` | `.text`（`0x1ec`） | open |
| `+0x34` | `.text`（`0x70`） | release |

### 1.2 各函式行為

- **`tag_user_proc_show`（`0x60`）**：`jr ra; move v0, zero` → 回 0，**不輸出任何 seq_file 內容**。
- **`tag_user_proc_write`（`0x68`）**：`jr ra; addiu v0, a2, 1` → 接受任意寫入長度，**實際不寫任何東西**。
- **`tag_user_proc_read`（`0xbc`）**：
  - 從 `.bss` 取出快取緩衝指標（`*(bss+0xc)`）與長度；
  - 用 `__copy_user`（reloc 在 `.text+0xc0`）把資料複製到 user buffer；
  - 回傳實際 copy 的長度。
- **`start_tag_usr0_init`（`0x14c`）**：
  - 檢查 `.bss+4` 的 initialized flag，已初始化就直接返回；
  - 設定 flag = 1；
  - `lui v0, 0xa380; addiu v0, 0x5000` → **`0xA3805000`**；
  - `vmalloc(0x1000)`（4 KB）配置緩衝；
  - `memcpy(buf, 0xA3805000, 0x1000)`；
  - 把 buffer 指標存到 `.bss+0xc`。
- **`tag_user_proc_open`（`0x1ec`）**：呼叫初始化路徑，之後 `single_open(file, tag_user_proc_show, NULL)`（reloc `.text+0x1b8`）。
- **`tag_user_proc_release`（`0x70`）**：
  - `vfree(*(bss+0xc))`（reloc `vfree`）；
  - `__iounmap(*(bss+8))`（reloc `__iounmap`）；
  - 清空指標。

### 1.2.1 行為重建（C 風格，非原碼）

```c
static void *g_tag_buf;      /* .bss+0x0c */
static void *g_tag_base;     /* .bss+0x08 */
static int   g_tag_inited;   /* .bss+0x04 */

static int start_tag_usr0_init(void) {
    if (g_tag_inited) return 0;
    g_tag_inited = 1;
    g_tag_base = (void *)0xA3805000;      /* KSEG1 -> phys 0x03805000 */
    g_tag_buf = vmalloc(0x1000);
    if (!g_tag_buf) return -ENOMEM;
    memcpy(g_tag_buf, g_tag_base, 0x1000);
    return 0;
}

static ssize_t tag_user_proc_read(struct file *f, char __user *to,
                                  size_t n, loff_t *off) {
    if (!g_tag_buf) return 0;
    if (__copy_user(to, g_tag_buf, n)) return -EFAULT;
    return n;
}

static ssize_t tag_user_proc_write(struct file *f, const char __user *from,
                                   size_t n, loff_t *off) {
    return n + 1;              /* 觀察到的回傳；實際不寫入 */
}

static int tag_user_proc_open(struct inode *i, struct file *f) {
    start_tag_usr0_init();
    return single_open(f, tag_user_proc_show, NULL);
}

static int tag_user_proc_release(struct inode *i, struct file *f) {
    vfree(g_tag_buf);
    __iounmap(g_tag_base);
    g_tag_buf = NULL;
    return 0;
}

static int tag_init(void) {
    tag_user_proc_dir = proc_mkdir("taguser", NULL);
    if (!tag_user_proc_dir) return -ENOMEM;
    if (!proc_create_data("usr0", 0777, tag_user_proc_dir,
                          &tag_user_proc_fops, NULL))
        return -ENOMEM;
    return 0;
}
```

> 這是依 disassembly 與 `.rel.text` 符號重建的行為，不是原碼。`tag_user_proc_show`
> 只 `return 0`；`single_open` 與自訂 `read` 並存是原廠寫法，實際 read 走
> `tag_user_proc_read`。`write` 回 `n+1` 是照指令 `addiu v0,a2,1` 記錄的。
> `release` 的 `__iounmap` 對象可能是另一個 `ioremap` 位址；目前只確認 reloc
> 符號是 `__iounmap`，尚未把每個指標完全對上。

### 1.3 `0xA3805000` 是什麼：保留 DDR，不是 OTP/eFuse

- `0xA3805000` 是 **MIPS KSEG1 位址**（`0xA0000000–0xBFFFFFFF` 為 uncached physical mapping），對應 **physical `0x03805000`**。
- 對照 `FIRMWARE_ANALYSIS.md` §2.1 的開機參數：
  - `mem=40M@0x0` → `0x00000000..0x02800000`
  - `rmem=24M@0x2800000` → `0x02800000..0x04000000`（共 64 MB DDR）
  - `0x03805000` = 56 MB + 20 KB，**正好落在 24 MB 的 `rmem` 保留區內**。
- 因此它是 **DDR RAM**，不是 SoC 的 OTP/eFuse/MMIO 控制器。`memcpy` 直接讀 KSEG1 是合法的 uncached 記憶體存取，不需要 `ioremap`。
- 最合理的架構解釋：T31Z（Zeratul）電池相機的快啟設計——Bootloader / RISC-V 在開機前把 SPI Flash 的 `tag` 分割區（或其中前 4 KB）預載到固定實體位址 `0x03805000`，Linux 與 `encoder` 再從 `/proc/taguser/usr0` 零延遲讀取感測器/環境參數。
- 模組名稱雖有 `_mtd`，但程式碼沒有呼叫 `mtd_read`/`mtd_write`；它讀的是 RAM 內的 tag 副本。`release` 的 `__iounmap` 因此可能是對另一個 `ioremap` 位址（或原廠殘留），不代表 `0xA3805000` 本身是 MMIO。

> 保留意見：`0x03805000` 的「由 Bootloader 預載」目前是依位址範圍與模組語義的**高信心推論**，尚未用 U-Boot/RISC-V 日誌直接證實；`rmem` 內也可能有其他固定資料。G2 可用 `dmesg`/`/proc/iomem` 進一步確認保留區名稱。

### 1.4 `encoder` 怎麼用它

`encoder` 內的字串：

```
/proc/taguser/usr0
open /proc/taguser/usr0 fail.
read /proc/taguser/usr0 fail.
read /proc/jz/taguser/usr0 fail.use default param
USR0tag_env_lock
USR0QuickStartParamWrite user0_update_data success !
/usr/bin/tag_env_info --set important bakeup "{%s}"
```

推論（高信心）：

1. `encoder` 開啟 `/proc/taguser/usr0`，讀 4 KB blob；
2. 從 blob 解析 tag/env 參數（`tag_env_info`、`USR0QuickStartParamWrite`）；
3. 讀不到時 fallback 到 `/proc/jz/taguser/usr0`，再失敗就用 default param；
4. `USR0tag_env_lock` 是同步用的鎖。

**沒有**觀察到 `encoder` 透過 `/dev/mtd1` 讀 tag；也就是說，runtime 的 tag 參數主要走 `/proc/taguser/usr0`，mtd1 是升級/燒錄時的另一條路。

資料格式：4 KB 原始 blob，沒有在 module 內解析；欄位語義在 `encoder`/`tag_env_info` 端。**不要把 blob 內容（VUID/MAC/金鑰）貼進 repo。**

---

## 2. PersonDet 模型路徑

### 2.1 `sample_ivs_persondet_start`（`0x418ee4`）

disassembly 顯示它只做 IVS 參數初始化：

- `0x4c(fp) = 0x280`（640）
- `0x50(fp) = 0x168`（360）
- `0x60(fp) = 4`、`0x64(fp) = 1`、`0x74(fp) = 6`、`0x84(fp) = 5`
- `malloc(0x30)` 兩次（兩組 ROI/錨點陣列）
- 失敗時 log `sample_ivs_persondet_start(0, 0) failed`（`0x32663c`）

**它不開模型檔**，只設定 640×360 與 ROI/錨點。

### 2.2 模型載入：找不到靜態路徑

- `jzdl::Net::load_model` 在 **`0x606b20`**（`.dynsym`，符號未 strip）；
  `load_param` `0x60c5dc`、`load_param_bin` `0x60cf04`。
- **GOT 間接呼叫已找到**（這是 `-mabicalls` 的正確路徑）：
  - `.got` vaddr `0x8d11f0`；`GP = 0x8d91e0`。
  - `load_model` 的 GOT slot 在 **`0x8d1210`**（GP offset `-0x7fd0`）。
  - `encoder` 的 wrapper **`0x606c40`**：先用 GOT `0x8d1208`（`fopen`）開檔，再把檔案指標交給 `load_model`：
    ```
    0x606c58  lw a1, -0x7fd4(gp)      ; "rb"
    0x606c5c  lw t9, -0x7fd8(gp)      ; fopen
    0x606c78  jalr t9
    0x606c88  lw t9, -0x7fd0(gp)      ; 0x8d1210 -> 0x606b20 load_model
    0x606c94  bal load_model
    ```
  - 這個 wrapper 本身**沒有 `jal`/`bal` 呼叫者**；它的位址出現在 `.rodata` `0x46f968`（vtable/function pointer table），所以它是**虛擬呼叫或 table 呼叫**，不是直接呼叫。
  - wrapper 的 `a1`（檔案路徑）由呼叫者提供；呼叫者在哪個物件/哪個 vtable 條目，仍不在 `encoder` 的可靜態抵達範圍。
- 先前找到的 `0x4eb464` **不是** `.got`（vaddr `0x8fb464`，在 `.got` 之外）；`0x4c1210` 才是 GOT slot。
- `encoder` 內**沒有** `personDet.param`、`.bin`、`/addfs` 之類的模型路徑字串；只有 `personDet`、`PersonDet_Init`、`PersonDetInit` 等符號/日誌字串。
- `libpersonDet_inf.so` 是 dangling symlink → `/addfs/lib/libpersonDet_inf.so`；root shell 已證實 `/addfs` 不存在。

**結論**：

- 載入呼叫鏈已找到 **wrapper `0x606c40` → GOT `0x8d1210` → `load_model`**；但 wrapper 的路徑參數來自虛擬呼叫者，**不在 `encoder` 的可靜態抵達範圍**，所以仍然不知道它開哪個檔案。路徑很可能在缺失的 `libpersonDet_inf.so` 內，或由該 library 在 runtime 組出來。
- 這台機器上 `libpersonDet_inf.so` 不存在，所以「人形偵測是否真的初始化」高度可疑；`sample_ivs_persondet_start` 的失敗日誌存在，但失敗後的 fallback（只跑 MHI/PIR？）尚未由靜態分析證實。
- 下一步不是繼續在 `encoder` 裡找字串，而是：**(a)** 取得完整 T31 SDK 4.7.2 的 `libpersonDet_inf.so` 與 `PERSONDETV2` 範例比對；**(b)** G2 唯讀確認 `/usr/lib/libpersonDet_inf.so` 是否真的 dangling、`/system`/`/config` 有無模型檔。

---

## 3. `GetFileMd5` 與 `upgradeinfo`

### 3.1 `GetFileMd5`（`0x42c280`）

disassembly 確認它是檔案 MD5：

- `fopen`（`0x8819e0`）→ `fseek`/`ftell` → 0x400 bytes 分塊 `fread`（`0x8817b0`）；
- 呼叫 `0x429ab0` / `0x429b2c` / `0x429cdc`（MD5 init/update/final）；
- 日誌字串 `GetFileMd5`（`0x710718`）在 `0x42c2d8` 被引用。

**callers**：

- `jal 0x42c280`：**0 個**；
- `bal`（`bgezal`）`0x42c280`：**0 個**；
- `lui/addiu` 位址常數：**0 個**；
- `.got`（vaddr `0x8d11f0..0x8d1d3c`）內沒有 `0x42c280` 的 slot；
- GP-relative `lw` 掃描：**0 個**；
- 檔案內唯一的 4-byte 指標 `0x42c280` 在 `0x4c4244`，而該位置屬於 **`.pdr`（procedure descriptor table，`0x4c1d64..0x4f87e4`）**，是除錯/展開資訊，**不是載入的 GOT/資料**，不能當成呼叫證據。

**結論**：`GetFileMd5` 在**載入的靜態映像中沒有可證明的呼叫者**；它可能是 dead code、只在舊版/TF 升級路徑使用，或透過 runtime function pointer 呼叫（但沒有 GOT slot）。因此「MD5 與什麼比對」**仍無法從靜態確認**。目前可觀察到的升級檢查仍是：容器 CRC32 + 檔名版本 + 每包 XOR 檢查碼。

> 這也修正了「`0x4c4244` 是 GOT 表項」的推測：`.got` 只到 `0x8d1d3c`，`0x8d4244` 已經在 `.bss`/`.pdr` 範圍；把它當 GOT 會得到錯誤結論。

### 3.2 `upgradeinfo` 的實際儲存

`0x433e80` / `0x433f20` 這組函式：

- 使用 key 字串 **`UpgradeInfoKey`**（`0x710df4`）讀寫 **0x54 bytes** 的 blob；
- 透過 `0x4dc8e0`（NVS get）與 `vc_nvs_set_blob`（`0x310e90`/`0x310eb8` 日誌）存取；
- blob 內含五個 CRC 欄位：`tag_crc / uImage_crc / rootfs_crc / system_crc / hi3861l_crc`（`0x710e3c`）；
- `/system/param/upgradeinfo.ini`（`0x710e1c`）出現在日誌/標籤中，但**不是直接 `fopen` 的路徑**；實際儲存是 NVS blob（很可能落在 param 分區）。

`tag_crc / uImage_crc / ...` 的比對與寫入在 `0x433f20` 之後；這決定「升級狀態能否被偽造」與「重複升級是否被跳過」。目前只確認欄位與 NVS 機制，尚未逐欄位還原所有比較條件。

---

## 4. G2 唯讀實機採集

### 4.1 單一唯讀命令（metadata + 小檔）

在 root shell（`nc <CAMERA_IP> 2000`）貼上：

```sh
sh -c 'echo "=== id"; id; echo "=== uname"; uname -a; echo "=== mtd"; cat /proc/mtd; echo "=== mounts"; cat /proc/mounts; echo "=== sdio"; ls -l /sys/bus/sdio/devices 2>/dev/null; echo "=== modules"; cat /proc/modules; echo "=== 3861-files"; ls -l /usr/bin/Hi3861L-* /mnt/sda0/Hi3861L-* 2>/dev/null; echo "=== ai-libs"; ls -l /usr/lib/libverify* /usr/lib/libjzdl* /usr/lib/libpersonDet* 2>/dev/null; echo "=== addfs"; ls -ld /addfs 2>/dev/null; echo "=== upgradeinfo"; cat /system/param/upgradeinfo.ini 2>/dev/null; echo "=== tag-head"; dd if=/proc/taguser/usr0 bs=64 count=1 2>/dev/null | busybox wc -c; echo "=== iomem"; cat /proc/iomem 2>/dev/null | busybox head -80; echo "=== dmesg"; dmesg | busybox tail -200' 2>&1
```

全部是 `cat`/`ls`/`dd`（只讀 `/proc/taguser/usr0` 的前 64 bytes 只為確認長度，不輸出內容）。

> 若不想碰 tag blob，把 `tag-head` 那行拿掉；`dd` 讀 `/proc` 不會寫入，但仍會觸發 module 的 read 路徑。

### 4.2 `/system` 的完整 dump（需另一條通道）

rootfs 內**沒有** `base64`、`gzip`、`xxd` 的 applet 連結（只有 `tar`、`tftp`、`dd`）。因此不能在單行裡把 384 KB squashfs 安全地轉成文字。建議二選一：

1. **TFTP 拉回**（相機 → 你的主機；唯讀 device）：
   ```sh
   dd if=/dev/mtdblock4 of=/tmp/system.img bs=4096 count=96
   tftp -p -l /tmp/system.img -r system.img <HOST_IP>
   ```
   先在主機開 TFTP server；這種方式會寫 `/tmp`（RAM），不碰 flash。
2. **用專案既有的 `download.cgi` 讀回**：`tools/okam-root read /tmp/system.img ...`，但此通道不穩定（見 root 文件 §4.2）。

> 不要在 `docmd` 裡直接 `cat /dev/mtdblock4`：`docmd` 緩衝只有 128 bytes，且輸出會經過 CGI 字串處理，二進位會被破壞。

---

## 5. 待辦（依價值排序）

1. 取得完整 T31 SDK 4.7.2 的 `libpersonDet_inf.so` / `PERSONDETV2` 範例，比對 hash/字串；這比繼續反編譯 `encoder` 更可能直接解掉模型問題。
2. G2 唯讀確認 `/usr/bin/Hi3861L-*`、`/mnt/sda0`、`/sys/bus/sdio`、`/proc/taguser/usr0` 的實際存在與大小。
3. 命令值已確認為 0..60 的索引；下一步是 MCU 端 handler 對應與 CGI/P2P 暴露面。
4. 反編譯 `0x433f20` 之後的 `upgradeinfo` 比較邏輯，確認五個 CRC 的使用條件。
5. 以 `readelf -r` + `r2` 對 `.rel.text` 做完整 relocation 套用，产出 `tag_usr0_mtd.ko` 的乾淨 pseudocode（目前的行為描述已足以回答節點/位址/介面，但呼叫目標仍以 reloc 符號為準）。
