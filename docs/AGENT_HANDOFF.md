# O-KAM-PRO — Agent Handoff（2026-10-24）

> 給其他 AI agent 的入口。先讀這頁，再依「深入」欄下鑽。
> 本頁只放：目標身分、已證實成果、驗證等級、可下達的工作、禁區。
> 這裡的「已證實」有分級（§3）；**不要把靜態結論寫成實機結論**。

---

## 0. 這是什麼

自有 **BMW1 電池門鈴**（Ingenic T31Z，Linux 3.10.14）的授權逆向研究，外加一個用原廠 P2P SDK 重寫的 Android App（`com.okampro.replace`，顯示名稱「雲瞳 CloudIris」）。

已拆到四層：

1. **原廠 App** `com.okampro.oksmart`（Flutter + JNI + P2P SDK）
2. **相機 Linux**：`encoder` 主程式、kernel 3.10.14、`hichannel.ko`、`tag_usr0_mtd.ko`
3. **Wi-Fi MCU**：HiSilicon **Hi3861L**（RISC-V）韌體容器、載入位址、61 條 host command
4. **Eye4 雲端**：帳號/裝置列舉、事件照片、OSS 簽名 URL、wake、P2P directory

相機端已取得 **uid 0**（原廠 CGI 後門，未燒錄）；Wi-Fi MCU 仍**沒有**對實機送過任何命令。

---

## 1. 目標清單（Identity）

| ID | 目標 | 版本 / 大小 / SHA-256（前 16） | 深入 |
|---|---|---|---|
| **T1** | 原廠 Android App | `com.okampro.oksmart` v3.0.35（versionCode 79）；`base.apk` 136,674,331 B，`bf712459ffa9aff7` | [PROTOCOL](PROTOCOL.md)、[JNI_BINDINGS](JNI_BINDINGS.md)、[CGI_REFERENCE](CGI_REFERENCE.md) |
| **T1b** | 原廠 App 差分 | v3.0.36（versionCode 80）；只做 entry-by-entry 差分，未完整反編譯 | [JNI_BINDINGS §8](JNI_BINDINGS.md) |
| **T2** | 相機韌體 | `firmware_48.101.170.15.bin` 7,660,872 B；MD5 `35dc33ee673be8afc04006158213b14c`；SHA-256 `9390bee2aefeda95` | [FIRMWARE_ANALYSIS](FIRMWARE_ANALYSIS.md)、[FIRMWARE_UPDATE](FIRMWARE_UPDATE.md) |
| **T3** | `encoder`（相機主程式） | 5,213,900 B；SHA-256 `023518f571e323a1` | [CGI_DOCMD_ROOT_RCE](CGI_DOCMD_ROOT_RCE.md)、[CGI_REFERENCE](CGI_REFERENCE.md) |
| **T4** | Linux 3.10.14 + 模組 | `kernel_decomp.bin` 5,328,828 B；`hichannel.ko` 110,149 B，SHA-256 `49b0351904c6eb46`；`tag_usr0_mtd.ko` 5,253 B | [HI3861L_KERNEL_BRIDGE](HI3861L_KERNEL_BRIDGE.md)、[TAG_USR0_AND_MODEL_PATHS](TAG_USR0_AND_MODEL_PATHS.md) |
| **T5** | Hi3861L Wi-Fi MCU | 容器 378,080 B → LZMA 377,105 B → nested 613,968 B；code slice 613,008 B，SHA-256 `e3b68afd01d2a39d` | [HI3861L_WIFI](HI3861L_WIFI.md)、[HI3861L_STATIC_MAP](HI3861L_STATIC_MAP.md)、[HI3861L_PROTOCOL](HI3861L_PROTOCOL.md)、[HI3861L_MCU_MEMMAP](HI3861L_MCU_MEMMAP.md) |
| **T6** | 原廠 native SDK | `libOKSMARTPPCS.so` 726,664 B，SHA-256 `dbff789940b9c2fb`；`libOKSMARTJIAMI.so`；`libOKSMARTSHENGYIN.so`；`libOKSMARTPLAY.so` 10,810,176 B；`libapp.so` 54,854,576 B | [JNI_BINDINGS](JNI_BINDINGS.md) |
| **T7** | Eye4 雲端服務 | `api.eye4.cn`、`api-gateway-2.eye4cloud.com`、`authentication.eye4.cn`、`vuid.eye4.cn`、`liteos-master.eye4.cn` | [PROTOCOL](PROTOCOL.md)、[SECURITY_ANALYSIS](SECURITY_ANALYSIS.md)、[CLOUD_PHOTO_DOWNLOAD](CLOUD_PHOTO_DOWNLOAD.md) |
| **T8** | 我方替代 App / 工具 | `com.okampro.replace`；`tools/okam-cli`、`okam-root`、`okam-watch`、`okam-hub` | [PROJECT_STATUS](PROJECT_STATUS.md)、[APP_SECURITY_REVIEW](APP_SECURITY_REVIEW.md) |

> 完整 SHA-256 與坐標系以各文件表格為準；上表只給前 16 碼避免誤抄。

---

## 2. 各目標成果

### T1 — 原廠 Android App（v3.0.35）

**已證實**

- App 架構：Flutter（Dart AOT）＋ JNI `com.vstarcam.JNIApi`（**18 個 native 方法**）＋ MethodChannel。
- 雲端 API：`/login/token`、`/PC/device/show`、`/user/device/Lists`、`/user/login/auto`；事件 gateway 與 OSS 簽名 cover。
- P2P：CS2/PPPP，UDP 32100，命令幀 `0x0A01`；session key 由 init string 推導，逐 byte XOR + shuffle（**混淆，不是標準密碼學**）。
- 已從 `libapp.so` 抽出 **300 條 CGI** 字串；與廠商 SDK 文件交叉比對。
- 資安問題：密碼裸 MD5、裝置列舉回傳 P2P 明文密碼、預設密碼、共享 wake key、OSS URL 外洩即公開。

**產出**：`docs/PROTOCOL.md`、`docs/JNI_BINDINGS.md`、`docs/CGI_REFERENCE.md`、`docs/SECURITY_ANALYSIS.md`；原始物證在 `research/analysis/{dart,native,intercept,pcap,dio_cache,sdk_docs,wake_sdk}/`。

**邊界**：`libapp.so` 只做字串/偏移萃取，**沒有 Dart 反編譯**；`libOKSMARTPLAY.so` 未深入（替代 App 改用 MediaCodec）。

### T1b — v3.0.35 → v3.0.36 差分

**已證實**

- 3 個程式庫大小改變：`libOKSMARTPPCS.so`（−7,344 B）、`libOKSMARTPLAY.so`（+4,128 B）、`libapp.so`（+1.32 MiB）。
- JNI surface **完全沒變**；C API 新增 `HLP2P_ConnectEX`、`HLP2P_Check_DevStateEX`、`HLP2P_SetAndroidNetId`、`android_setsocknetwork`。
- 12 個不變；3 個同大小但 hash 不同，判定為 build noise。

**邊界**：沒有證明 CS2/PPPP 線路協定改變；**Pi 上已验证的仍是 3.0.35，不要隨意換成 3.0.36**。

### T2 — 相機韌體（fw 48.101.170.15）

**已證實**

- 容器格式：4 個分割區標頭（CRC32）、u-boot、LZO kernel、vendor lzop rootfs、`type=99` Hi3861L。可完整重建 OTA 容器；兩個測試映像只差一行。
- 硬體：Ingenic **T31Z**（MIPS XBurst1 + RISC-V 協處理器）、64 MB DDR（40 M + 24 M reserved）、**GC2063** 2304×1296、8 MB SPI NOR。
- 分區：boot 256K / tag 640K / kernel 2560K / rootfs 4M / system 384K（squashfs）/ param 256K（jffs2）。
- rootfs：**88 個一般檔案、169 個符號連結**（原始 cpio 87 個；`enc_strings.txt` 是分析產物）；`encoder` 5.2 MB 是主程式。
- 偵測：MHI 移動偵測 + PIR + PersonDet（MXU SIMD，**沒有 NPU**）；雲端 AI 是另一條路。
- 升級：`upgrade.sh` 用 `flashcp` 原樣寫入，**沒有簽章/雜湊/版本真實性檢查**；四條路徑中 P2P CGI、AP 模式 HTTP、UART 三條可達，SD 自動升級受阻（原因不是讀卡）。
- **站點模式沒有 LAN HTTP、沒有 RTSP**：`encoder` 內 `RTSP` 字串數為 0，rootfs 找不到 `RTSP/1.0`／`DESCRIBE`。
- 檔案讀取 primitive：`download.cgi?path=<絕對路徑>&offset=0&`（P2P channel 6；本輪只實測 32 B，通道不穩）。

**未證實 / 未做**：沒有燒錄任何分割區；`system`（squashfs）與 `param`（jffs2）沒有解包；u-boot 只做到 env/字串/分割區層級，未逐函式反編譯。

### T3 — `encoder`

**已證實**

- `trans_cmd_string.cgi?cmd=4000&command=1&docmd=<命令>&` → 回呼 `0x4bbd58` → `0x4cda80`：`vfork()` + `execlp("/bin/sh","sh","-c",cmd)` + `waitpid`，**uid 0**。
- 15 個 `cmd` 分派分支；其他 13 個回呼沒有 shell。
- 實機：`id` 回 `uid=0(vstarcam2017)`；`telnetd -l /bin/sh -p 2000` 取得免登入 root shell；`download.cgi` 讀回 32 B。
- 同一支程式含 `type=99` OTA 分派（`0x4305c8` → `0x4cd3a4`）、61 條 Hi3861L host command 表、`/proc/taguser/usr0` 讀取、PersonDet wrapper。
- rootfs 是 **initramfs**，改動不持久；`/addfs` 不存在；SD 卡掛在 `/mnt/sda0`。

**邊界**：這是原廠除錯後門，不是記憶體漏洞；沒有燒錄、沒有改分區。

### T4 — Linux kernel / modules

**已證實**

- `hichannel.ko`：netlink protocol **28** ↔ **64-byte HCC header** ↔ SDIO 的雙向橋；符號 `oal_recieve_user_msg`、`oal_send_user_msg`、`hcc_tx_data_adapt`、`oal_sdio_transfer_list` 等。
- `tag_usr0_mtd.ko`：建立 `/proc/taguser/usr0`（mode **0777**），read 回傳 **4 KB**，來源是 KSEG1 `0xA3805000`（physical `0x03805000`，落在 `rmem` 保留區）；不是 OTP/eFuse，module 沒有呼叫 `mtd_read`。
- `encoder` 讀不到 `/proc/taguser/usr0` 時 fallback 到 `/proc/jz/taguser/usr0`，再失敗用 default param。

**未做**：vmlinux 沒有做核心漏洞審計；其他模組（squashfs、jz_sfc、exfat、mmc、pir_drv）只到「存在/用途」層級。

### T5 — Hi3861L Wi-Fi MCU

> 2026-10-25：dispatcher 0x41c93e已定位（L2）；descriptor修正為flash0x4a0930 /
> RAM0xdfe90，{index,name_ptr,handler_ptr}，type來自index。版本application buffer
> 靜態為180a68a6；沒有runtime/wire capture。先讀
> [本輪驗收](HI3861L_ACCEPTANCE_2026-10-25.md)與[接手Prompt](HI3861L_NEXT_PROMPT_2026-10-25.md)。
> 舊audit.json是歷史工具輸出，不代表舊layout正確；最新驗證在acceptance_20261025/validation.json。
> send算術與header更正：[最新驗收](HI3861L_SEND_ACCEPTANCE_2026-10-25.md)、[下一輪Prompt](HI3861L_SEND_NEXT_PROMPT_2026-10-25.md)。
> pending count打包與失敗路徑更正：[最新驗收](HI3861L_PENDING_ACCEPTANCE_2026-10-25.md)、[下一輪Prompt](HI3861L_PENDING_NEXT_PROMPT_2026-10-25.md)。
> callback/completion條件與reader界線更正：[最新驗收](HI3861L_SUBMIT_ACCEPTANCE_2026-10-25.md)、[下一輪Prompt](HI3861L_ROM_ABI_NEXT_PROMPT_2026-10-25.md)。
> ROM ABI 驗收修正：撤回5-vs-4 args helper排除；callback事件名有條件、ADMA layout為source-only。見[最新驗收](HI3861L_ROM_ABI_ACCEPTANCE_2026-10-25.md)、[host SDIO consumer](HI3861L_SDIO_HOST_CONSUMER.md)與[host接手Prompt](HI3861L_SDIO_HOST_NEXT_PROMPT_2026-10-25.md)。
> Host驗收修正：[驗收](HI3861L_HOST_ACCEPTANCE_2026-10-26.md)、[producer→host Prompt](HI3861L_PAYLOAD_ROUNDTRIP_NEXT_PROMPT_2026-10-26.md)。
> Roundtrip修正：[驗收](HI3861L_ROUNDTRIP_ACCEPTANCE_2026-10-26.md)、[接手修正Prompt](HI3861L_ROUNDTRIP_CORRECTION_PROMPT_2026-10-26.md)。
> Lifetime/SG驗收：[最新驗收](HI3861L_LIFETIME_ACCEPTANCE_2026-10-26.md)、[alias/callee修正Prompt](HI3861L_ALIAS_CORRECTION_PROMPT_2026-10-26.md)。
> Alias/callee驗收：[最新驗收](HI3861L_ALIAS_ACCEPTANCE_2026-10-26.md)、[ownership修正Prompt](HI3861L_OWNERSHIP_CORRECTION_PROMPT_2026-10-26.md)。
> Ownership／引用驗收：[最新驗收](HI3861L_OWNERSHIP_ACCEPTANCE_2026-10-26.md)、[reference lifetime接手Prompt](HI3861L_REFERENCE_LIFETIME_CORRECTION_PROMPT_2026-10-26.md)。
> send object、pending queue、submit/completion、ROM/SDK ABI：[SEND_OBJECT](HI3861L_SEND_OBJECT.md) → [PENDING_CONSUMER](HI3861L_PENDING_CONSUMER.md) → [SUBMIT_COMPLETION](HI3861L_SUBMIT_COMPLETION.md) → [ROM_ABI_SOURCES](HI3861L_ROM_ABI_SOURCES.md)。

**已證實**

- `type=99` 不是加密的 system/param，是 **Hi3861L 韌體容器**；`offset=0x1000000` 是虛擬分割區，資料走 SDIO。
- LZMA1-alone：377,105 B → nested 613,968 B；RISC-V image 從 body `0x140` 開始，reset vector `j 0x4e006`。
- 載入基址 **`0x40d3c0`**；`gp=0x11a9c0`、`sp=0x1195c0`、`mtvec=0xdc405`；BSS clear、copy `0x6e8` B（image `0x943a0` → RAM `0x11d7e0`）。`0x0`、`0x400000`、`0x410000` 都被排除。
- Host 命令表：file `0x4ba0bc`（vaddr `0x8ca0bc`），**61 筆 × 45 B**，command value = index 0..60。
- MCU 名稱表：body `0x864e4`，**62 個名稱**（含 sentinel）；60/61 與 host 逐字相同，**index 38 不同**（`cmd_3861l_` vs `cmd_3861_`）。
- RX：`packet[0]`（0..57）查 **58-entry** jump table；已定位 **14 個 handler**；53 個 TX call site 全部解析。
- 三條已追溯的鏈：`cmd_get_wifi_version`（24）、`cmd_get_wakeup_reason`（20）、`cmd_get_reset_flag`（31）。
- send object：`object+0x50` base pointer、`object+0x54` 在 copy 時是 payload pointer、`0x48d12a` 後是 header pointer；allocator 明確加 `0x40` headroom；`0x48d436` 寫 4-byte 本地 header；node append 到 `0xeb2b0` pending list 並 give `0xec7ec` semaphore。完整 wire frame 未證。
- pending consumer：wait task `0x48e0a8` -> `0x48da66` -> pop `0x48d394` -> span `0x48d412`（node+4 數值）-> table `0xebd00` -> submit `0x490e20`；`node+0` 未被 CPU consumer dereference，submit 目前寫 `0x11b830`/`0x40340140..`，`0x4034013c` 因 flag 0 跳過。
- submit/completion：`0x490e20` 不讀 `0xebd00`；table 由 serializer `0x48d5b2`（node+0/node+4 -> ADMA helper）與 completion pump `0x48d296`（channel+0x10=`0x48ce78` -> free list `0xec7e0`）讀取。公開 OpenHarmony 3.2-Beta1 SDK 對上：`0x490e20`=`hi_sdio_write_extendinfo`、`0x11b5a0`=`g_extend_func_info`、`0x11b800`=`g_sdio_info`、`0x4034013c/140`=SDIO FUN1 credit/extend；ROM `0x3f...` helper 仍為候選，無 map。
- host SDIO：`oal_sdio_do_isr`讀function offset0x30/0x50；`build_rx_list`解block+0x10的byte<<5、zero/64及block+8比較（L2）。CPU offset+0x100映射是候選；空列表即使total相等仍回-22。HCC strip只在old_len>=header_len時發生；短路徑仍讀field12。見[host驗收](HI3861L_HOST_ACCEPTANCE_2026-10-26.md)。
- payload roundtrip：local mode0 writer、SG來源及MMC call為L2；callback binding已定位hcc_adapt_mem_free。0x3774取W_old、0x37d4接收dequeued W_old，不是header；destructor mode0 consume W_old+8、kfree W_old。W_old≠W_new、queue disjoint與data／metadata保存仍是ownership assumption。相同skb不能直接判失效：users／ABI未知回unknown，單次consume users=1/2分別為last-release／retained合成案例；不同skb也不保證backing獨立。retained未升級成payload compatible。parser入口type1/mode0排除0x5ddc/5ec8，但入口前保存未證。合成相容性非L3。見[canonical](HI3861L_PAYLOAD_ROUNDTRIP.md)。
- OTA 分派：`type==99` → `0x4cd3a4`；host 端只有容器 CRC32、檔名版本比較、每包 1-byte XOR，**沒有觀察到公開金鑰簽章**。

**未證實**：內層與 nested body 的兩個 **32-byte hash 欄位**語義；MCU bootloader 是否驗簽；61 條命令中哪些可從 CGI/P2P 觸發（含 `cmd_exchange_to_uboot_sdio`、`cmd_hi3861l_poweroff`、`cmd_set_mac` 等高影響命令）；pending list 的硬體/SDIO consumer（CPU consumer、completion pump 與 control writes 已定位；SDIO host/wire 未證；send 欄位數值已修正為 L+G 與 round32(L+G)）。

**可重現**：`research/firmware/hi3861l_image.py`、`hi3861l_static.py`、`hi3861l_memmap.py`、`hichannel_static.py`、`hi3861l_send_object.py`、`hi3861l_pending_consumer.py`、`hi3861l_submit_completion.py`、`hi3861l_rom_abi_sources.py`、`hi3861l_sdio_host_consumer.py`、`hi3861l_payload_roundtrip.py`、`hi3861l_wrapper_identity.py`、`hi3861l_host_lifetime.py`、`hi3861l_alias_effects.py`、`hi3861l_ownership.py`；輸出 `hi3861l_commands.csv`、`send_object_evidence.json`、`helper_evidence.json`、`pending_consumer_evidence.json`、`submit_completion_evidence.json`、`rom_abi_source_matrix.json`、`sdio_host_consumer_evidence.json`、`payload_roundtrip_evidence.json`、`host_lifetime_evidence.json`、`alias_effects_evidence.json`、`ownership_evidence.json`、`*.json`；最新[驗收](HI3861L_PAYLOAD_ROUNDTRIP.md)：`research/firmware/acceptance_ownership_review_20261026/validation.json`（258 tests，Capstone 5.0.7）。

### T6 — 原廠 native SDK

**已證實**：JNI 18 方法的位元組級簽名；`libOKSMARTPPCS.so` 提供 CS2/PPPP 連線、命令與 media channel；`libOKSMARTJIAMI.so` 是 `AppCrypto` 的 crypto helper；`libOKSMARTSHENGYIN.so` 是聲波配網；`libvp_log.so` 是 logging shim。

**邊界**：`libOKSMARTPLAY.so` 沒有完整還原；`libOKSMARTJIAMI.so` 只到用途/介面層級。3.0.35 / 3.0.36 / official aarch64 是三個不同 build。

### T7 — Eye4 雲端

**已證實**

- 帳號 → gateway token → 裝置列舉 → 事件列表 → OSS 簽名 cover 的完整流程。
- 事件 cover 的實質保存窗口 **30 天**（簽名 = 事件時間 + 30 天，不重簽）。
- 2026-09-13 全日期批次：31 天、1,528 筆，成功 **1,505** 張；23 筆在執行前已過期。
- 本帳號**未開通雲端存儲**（`isOpen:false`），`/UCS/video/*` 不會被呼叫。
- 8 條依賴路由仍存活；但 `/login/token`、`/PC/device/show`、`/user/login/auto` 在原廠 3.0.35/3.0.36 的 `libapp.so` 裡都找不到，屬於**淘汰路徑風險**。

**邊界**：只使用自己的帳號；沒有對原廠雲端做攻擊。

### T8 — 我方 App / 工具（不是逆向目標）

- `com.okampro.replace`：實機驗證即時 HEVC 2304×1296、Cloud 縮圖→看圖→儲存 640×360、SD 歷史回放（channel 4；52 頁 / 10,396 筆）、AAC 8 kHz 單聲道。
- 資安審查：4 中 / 3 低、8 已修、3 已知未修；R8 開啟後 dex 11→1、APK 11.1→3.4 MB；`assembleDebug/Release` 通過，99 項單元測試通過。
- `okam-root`：`exec` / `run` / `read` / `shell [port]` / `exec-file`；只用 P2P 憑證，不燒錄。
- `okam-cli`：`wake/status/cgi/snapshot/live/listen/talk/firmware/download`。
- `okam-watch`：人臉名單監控；主碼流可行，640×360 不可用（45 px 門檻）。
- `okam-hub`：**M1.1**（2026-10-24 第二輪）。單一 RTSP 客戶端取流 → 2 s MP4
  ring（秒數＋位元組上限）→ 轉推 mediamtx＋事件前滾＋移動偵測＋手機 UI。
  本輪補上三個契約：
  ① 配額：保留資料（片段/截圖/分段/DB）預留鎖＋`max_clip_bytes` 硬截斷＋
  `ring_max_bytes`＋`min_free_bytes`，併發 12 事件在 42.9 MB 配額下只放行 4 筆、
  其餘明確 `meta.skipped=quota`；
  ② 單一連線：ingest 管理相機時不 direct fallback，ring 過期連截圖都拒絕；
  ③ S3：背景佇列＋短逾時，`/health` 不碰網路；黑洞 S3 下事件/下載照常。
  50 個測試＋1 個 E2E 通過；Pi 4 上以 1080p25 合成來源驗證。
  **真手機、真相機、72 h 未驗收**；片長契約 5+10 s（實際 15–21 s，`clip_coverage` 記錄）；6 GB 在 2.5 Mbps/18 s 只可持續 158 事件/日，quota 可調。
  見 [STABLE_CAMERA_DELIVERY](STABLE_CAMERA_DELIVERY.md)。

---

## 3. 驗證等級（不要混用）

| 等級 | 意義 | 例子 |
|---|---|---|
| **L3 實機驗證** | 對真相機/真手機執行過，有輸出或畫面 | CGI `docmd` uid 0、`telnetd` shell、`download.cgi` 32 B、SD 回放、Cloud 下載、AP 模式、我方 App 功能 |
| **L2 靜態 + 可重現** | 只讀 bytes，但有腳本/雜湊可重跑 | 韌體解包、`encoder` offset、Hi3861L map/命令表、`hichannel.ko`、`tag_usr0`、JNI/協定 |
| **L1 推論 / 只讀過** | 有證據方向，但未閉環 | 32-byte hash 語義、MCU 驗簽、PersonDet 模型路徑、`/system` 內容、命令暴露面 |
| **L0 未做** | 沒有執行/沒有產物 | 燒錄分割區、對 MCU 送命令、3861L OTA、kernel exploit、真人辨識率、reCamera 建置 |

> 鐵律：`result= 0;`、收到幀、產生 MP4 都**不足以**宣稱成功；要有可辨識的內容比對。

---

## 4. 如何下指令（task contract）

給我最少這五項：

```text
TARGET:   T1..T8，或精確路徑（含 SHA-256）
QUESTION: 一個可回答的問題（不要「幫我分析一下」）
MODE:     static | live-readonly | live-active
LIMITS:   例如「只讀」「不動相機」「不改 docs 以外」「十分鐘內」
OUTPUT:   例如 docs/XXX.md、JSON、patch、口頭結論
```

我會回傳：

1. **結論**（一句話，先講能不能）
2. **精確坐標**（file offset / vaddr / 函式 / 命令 index）
3. **證據等級**（L3/L2/L1/L0）與**未解**
4. **變更的檔案**（若有）

### 現成例子

```text
TARGET: T5
QUESTION: cmd_exchange_to_uboot_sdio 是否可從 encoder 的 CGI 分派或 P2P 命令觸發？
MODE: static
LIMITS: 只讀 encoder / hi3861l_static.json；不要對相機送命令
OUTPUT: 回報 call path、offset、信心、還缺什麼
```

```text
TARGET: T2
QUESTION: 用唯讀 G2 清單確認 /usr/bin/Hi3861L-*、/proc/mtd、/sys/bus/sdio、/proc/taguser/usr0 是否存在
MODE: live-readonly
LIMITS: 只跑 cat/ls/dd 前 64 B；不讀 tag 內容、不寫 flash；一次 docmd 只做少量輸出
OUTPUT: research/firmware/live/g2_2026xxxx.txt
```

```text
TARGET: T6
QUESTION: 把 P2P_NodesLanSearch 的 128-byte 請求/ F1 41 回覆格式整理成可重用的 Python 探測器
MODE: static
LIMITS: 只產生程式與註解，不連相機
OUTPUT: tools/lanprobe.py + 一段 docs 更新
```

---

## 5. 工具與環境（2026-10-24 實測）

| 工具 | 狀態 |
|---|---|
| Ghidra **12.1.4** headless（REA `open_binary` / `analyze_function` / `xrefs` / decompile） | 可用；session 是 ephemeral，註解不會存回原檔 |
| radare2 **6.0.5**、rabin2、objdump、readelf | 可用 |
| Capstone **5.0.7**（Python） | 可用 |
| JADX headless MCP jar | `/home/kali/tools/jadx-headless-mcp-0.7.1-all.jar` |
| Android SDK / Gradle / JDK 21 | `/home/kali/android-sdk`；可建置 `android-project/` |
| adb | 原生 `/home/kali/android-sdk/platform-tools/adb`；WSL2 下手機優先用 `adb.exe`（`/mnt/c/Users/<WIN_USER>/platform-tools/adb.exe`） |
| Frida **17.17.0** | `.venv-frida/bin/`（CLI 不在 PATH） |
| ffmpeg / ffprobe | `~/.local/bin` |
| Docker | 建置時用 Docker Desktop + ext4 named volume 完成 reCamera 映像；Kali 端 docker CLI 仍未接（不影響已完成建置） |
| 沒有 | IDA、Hopper、Binary Ninja、apktool（PATH 內） |

憑證：`tools/okam_creds.py`（`OKAM_*` 環境變數 > `research/private/okam_cloud_photos.conf`）；P2P 密碼在 `research/analysis/.okam_test_creds.json`。**任何輸出都不得印出真值。**

---

## 6. 目前工作佇列（優先序）

| 優先 | 工作 | 狀態 | 入口 |
|---|---|---|---|
| **P0** | Hi3861L **G2 唯讀**：`/proc/mtd`、`/sys/bus/sdio`、`/proc/modules`、`/usr/bin/Hi3861L-*`、`/system/param/upgradeinfo.ini`、`/proc/taguser/usr0` | **未執行**。相機仍會被 okam-watch 喚醒（2026-10-24 21:00 仍有事件），但本輪沒有跑 G2 清單 | [HI3861L_WIFI §8](HI3861L_WIFI.md) |
| **P1** | 兩個 **32-byte hash** 的語義、MCU bootloader 驗簽 | 未解；需要 MCU bootloader/開機日誌或更多樣本 | [HI3861L_WIFI §7](HI3861L_WIFI.md) |
| **P2** | 61 條命令的 **CGI/P2P 暴露面**（哪些能觸發） | 未解；純靜態可先做 | [HI3861L_PROTOCOL §5](HI3861L_PROTOCOL.md) |
| **P3** | PersonDet 模型路徑（`libpersonDet_inf.so` dangling、`/addfs` 不存在） | 未解；需 `/system` dump 或 T31 SDK 4.7.2 | [TAG_USR0_AND_MODEL_PATHS §2](TAG_USR0_AND_MODEL_PATHS.md) |
| **P4** | `/system`（mtd4 squashfs）與 `/config`（jffs2）內容、web UI | 未做；需唯讀 dump | [TAG_USR0 §4.2](TAG_USR0_AND_MODEL_PATHS.md) |
| **P5** | reCamera 2002W 驗收（Linux 7.2 映像**已建置**） | `sdcard.img` 585 MiB、SHA-256 `7d0291a5…`；INSTALL 分割區 SHA256SUMS 全數通過；kernel 7.2.0、`recamerad` 內含 RTSP。**未購買**（2026-10-24 確認；64 GB 為必需，採購方案見交付文件 §3.2），開機/RTSP/72 h 未做 | [RECAMERA_BRINGUP](RECAMERA_BRINGUP.md)、[STABLE_CAMERA_DELIVERY](STABLE_CAMERA_DELIVERY.md) |
| **P6** | 真人辨識率、事件片段 observe 模式 | 未做；協定已寫 | [RECOGNITION_MEASUREMENT](RECOGNITION_MEASUREMENT.md)、[EVENT_CLIP_INTEGRATION](EVENT_CLIP_INTEGRATION.md) |
| **P7** | 燒錄自製韌體 | **不要做**；沒有回復能力 | [FIRMWARE_CODE_EXEC_RESEARCH §4](FIRMWARE_CODE_EXEC_RESEARCH.md) |

營運限制：Pi 在 2026-10-24 22:00 的 `vcgencmd get_throttled` 是 `0x0`（當時沒有
降壓事件），但舊紀錄曾每 10–15 分鐘重開機；長測仍要換足瓦電源並記錄。相機**同時只服務一個 P2P 客戶端**；每次回放後約 **50 秒**不再回應；電池機每次操作要喚醒 5–30 秒。

---

## 7. 禁區與邊界

- **只對自有裝置**；不對 `api4.eye4.cn`、`doraemon.eye4cloud.com` 等第三方基礎設施做攻擊。
- **不要燒錄/寫分割區**，除非人類明確要求且先建立回復能力（目前沒有）。
- **不要對實機送高影響 3861L 命令**：`cmd_exchange_to_uboot_sdio`、`cmd_hi3861l_poweroff`、`cmd_set_mac`、`cmd_set_reboot` 等；可達性未知。
- **不要外流** `research/private/`、`.okam_test_creds.json`、`tag_usr0` blob、任何 UID/密碼/token。
- **不要把 L2 寫成 L3**；不要把 `result=0` 當成功；不要用「檔案存在」推論「功能已啟用」。
- 工作樹在 2026-10-24 有**未提交**的 Hi3861L 文件與腳本；不要假設 `git log` 是最新狀態。

---

## 8. 文件地圖

| 你要找 | 先讀 |
|---|---|
| App / 雲端 / P2P / CGI | [PROTOCOL](PROTOCOL.md)、[JNI_BINDINGS](JNI_BINDINGS.md)、[CGI_REFERENCE](CGI_REFERENCE.md)、[SECURITY_ANALYSIS](SECURITY_ANALYSIS.md) |
| 韌體解包 / 硬體 / 偵測 | [FIRMWARE_ANALYSIS](FIRMWARE_ANALYSIS.md)、[FIRMWARE_UPDATE](FIRMWARE_UPDATE.md) |
| 任意命令執行 / 讀檔 | [CGI_DOCMD_ROOT_RCE](CGI_DOCMD_ROOT_RCE.md) |
| 升級 / 未簽章映像 | [FIRMWARE_CODE_EXEC_RESEARCH](FIRMWARE_CODE_EXEC_RESEARCH.md) |
| Hi3861L | [HI3861L_WIFI](HI3861L_WIFI.md) → [STATIC_MAP](HI3861L_STATIC_MAP.md) → [PROTOCOL](HI3861L_PROTOCOL.md) → [KERNEL_BRIDGE](HI3861L_KERNEL_BRIDGE.md) → [MCU_MEMMAP](HI3861L_MCU_MEMMAP.md) → [SEND_OBJECT](HI3861L_SEND_OBJECT.md) → [PENDING_CONSUMER](HI3861L_PENDING_CONSUMER.md) |
| tag / 模型 | [TAG_USR0_AND_MODEL_PATHS](TAG_USR0_AND_MODEL_PATHS.md) |
| 替代 App / SD 回放 | [PROJECT_STATUS](PROJECT_STATUS.md)、[P2P_SD_PLAYBACK](P2P_SD_PLAYBACK.md)、[APP_SECURITY_REVIEW](APP_SECURITY_REVIEW.md) |
| 無雲端新硬體 | [CLOUDFREE_CAMERA_PLAN](CLOUDFREE_CAMERA_PLAN.md)、[RECAMERA_BRINGUP](RECAMERA_BRINGUP.md) |
| 人臉 / 素材 / FAR | [FACE_WATCHLIST_FEASIBILITY](FACE_WATCHLIST_FEASIBILITY.md)、[NONFAMILY_CORPUS_FAR](NONFAMILY_CORPUS_FAR.md) |
| 攝影機交付／hub 現況 | [STABLE_CAMERA_DELIVERY](STABLE_CAMERA_DELIVERY.md)（2026-10-24；現況核實、驗收、未完成項） |
| 全部檔案 | [FILE_INDEX](FILE_INDEX.md)（2026-09-16 版；10-24 新文件未列入） |
