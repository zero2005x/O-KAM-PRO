# 韌體分析與物件/人物偵測原理（BMW1 門鈴，fw 48.101.170.15）

> 韌體檔：`research/firmware/firmware_48.101.170.15.bin`（7,660,872 bytes，MD5 `35dc33ee673be8afc04006158213b14c`，與官方伺服器一致）
> 解包產物：`kernel_decomp.bin`、`rootfs_decomp.bin`、`rootfs_extract/`、工具 `lzo_decomp.py`
> 日期：2026-09-08

---

## 1. 韌體取得與解包（方法可重現）

1. 查版 → `GET http://api4.eye4.cn:808/firmware/{目前版本}/cn`（見 `docs/FIRMWARE_UPDATE.md`）
2. 下載 → `http://doraemon.eye4cloud.com/firmware_48.101.170.15_1679888120.bin`（無認證，MD5 驗證 ✅）
3. 解包 → 自寫 `lzo_decomp.py`（ctypes 呼叫系統 liblzo2）解出核心與 rootfs

### 1.1 韌體格式（vendor 自訂包裝）

```
0x000000  主標頭（**2026-09-25 更正：分割區標頭鏈是 0x28→0x9c038→0x30e048→
0x6f2058→EOF 0x74e548，四筆的 zlib.crc32 全部與標頭相符**）：
  11223344          魔數
  04 00 00 00       標頭版本 = 4
  "48.101.170.15\0" 版本字串（16B）
  0x28              分割區標頭 #1 起點（type=1, offset=0x40000, size=0x9c000,
                    crc=0x96e65933）
  0x30: 00 c0 09 00  是 #1 的**大小** 0x9c000，不是「核心分割區偏移」
0x004000–0x09c000  u-boot 開機區（含環境變數、感光元件初始化碼、RISC-V 通訊碼）
0x09c038            kernel 分割區標頭 #2（type=2；**不是 0x9c030**——那裡是 16 個 0）
  0x9c03c: 00 00 0e 00（0xe0000 = 917,504，分割區大小）
  0x9c040: 00 20 27 00（0x272000 = 2,564,096 映像大小）| 72 7d 97 5f（CRC）
  0x9c048: uImage 標頭（64B）→ LZO(lzop) 壓縮的 vmlinux
0x30e000            rootfs 分割區（type=3）
  0x30e048: 03 00 00 00 | 00 00 36 00 | 00 40 3e 00（0x3e4000=4,079,616）
           | CRC | 57 33 3e 00（0x3e3357 = 壓縮後大小）| lzop 串流（magic 前 5B 被覆寫）
0x6f13af            rootfs 壓縮資料結束（0x30e058 + 0x3e3357）
0x6f13af–0x6f2058   零填充（0xca9 = 3,241 bytes）
0x6f2058           分割區標頭 #4（type=99, offset=0x1000000, size=378,080,
                   crc=0x1527db44）
0x6f2068–0x74e548  Hi3861L WiFi MCU 韌體容器（378,080 bytes）：
                   0x280 外標頭 + 0x140 內標頭 + 0x5c111 LZMA1 payload
                   + 15 bytes 填充；LZMA 解開為 613,968 bytes 的第二層
                   Hi3861L 容器（內含 RISC-V 韌體）
0x74e548           檔案結束
```

> **2026-10-24 更正（重要）**：舊版把 `0x6ce3b4–0x74e548` 寫成「尾段 524KB、疑為
> 加密的 system/param」。實際上 `0x6ce3b4` **還在 rootfs 壓縮串流內**（rootfs
> 資料到 `0x6f13af` 才結束），而且真正的分割區 #4 從 `0x6f2058` 開始，是
> **HiSilicon Hi3861L WiFi MCU 的韌體容器**，不是加密的 system/param。
> 其 `0x280` header 有名稱、長度、SHA-256（只覆蓋 header 前 0x180 bytes）與
> 零填充；body 才是高熵區。完整格式、61 條 host command、OTA 分派與未解問題見
> [Hi3861L WiFi 子系統](HI3861L_WIFI.md)。
>
> 舊「XOR 暴力無解」的敘述失效：範圍起點錯了，且把 rootfs 尾段、填充、結構化
> header 與高熵 body 混在一起；這不是「AES 太強」。

**lzop 串流的 vendor 變體**（與標準 lzop 不同處）：
- block 大小欄位 `usize` 是 **big-endian** 4 bytes（標準是 LE）
- 名稱欄位後有 **4 bytes 未知欄位**，之後才是第一個 block
- block = `[usize:4 BE][adler32_D:4][adler32_C:4][lzo1x 資料]`，**無 4-byte 對齊**
- rootfs 串流的 lzop magic `89 4c 5a 4f` 被 vendor 標頭覆寫（保留 `00 0d 0a 1a 0a` 尾 5B）

解壓結果：kernel 5,328,828 B（MIPS ELF，入口 0x803dd510）、rootfs 9,594,880 B
（SVR4 cpio，18,740 blocks → `rootfs_extract/`）。

---

## 2. 系統架構（實證）

### 2.1 SoC：Ingenic T31Z（代號 Zeratul / Archon）

| 證據 | 內容 |
| --- | --- |
| uImage 標頭 | arch=5 (MIPS)、os=5 (Linux)、`Linux-3.10.14-Archon`、load 0x80010000、LZO 壓縮、CRC 驗證通過 |
| 核心版本字串 | `Linux version 3.10.14-Archon (madong@vstarcam) (gcc version 4.7.2 (Ingenic r2.3.3 2016.12)) #2 PREEMPT Thu Aug 25 16:19:11 CST 2022` |
| u-boot env | `FWIFZRT_release_202212211028_madong_vstarcam;[VERSION];ver=CAMERA_SOC_T31Z_gc2063_4.7.2_V;`（ZRT = Zeratul；SDK 4.7.2） |
| rcS 啟動腳本 | `export SENSOR=gc2063`、`export SOC_TYPE=SOC_T31Z` |
| 核心 | `mxuv2`（MXU v2 SIMD 引擎）、`jz_i2c`、`/proc/jz/isp/isp-m0`、gc2063 驅動 |

- **T31Z = 君正 T31 低功耗變體**：MIPS XBurst1 核心，內建 **RISC-V 協處理器**
  （boot 區字串 `mailbox:%x will stop riscv`、`riscv set sensor`、`RISCV PARAM ADDR`）
- 記憶體：`mem=40M@0x0 rmem=24M@0x2800000`（64MB DDR，保留 24MB 給 ISP/編碼/AI）
- 感光元件：**GC2063**（GalaxyCore 2MP CMOS，2304×1296 輸出）
- 無 NPU：`nna` 字串皆為誤報 → **CNN 靠 MXU SIMD 在 CPU 上加速執行**

### 2.2 儲存佈局（8MB SPI NOR，u-boot mtdparts）

```
jz_sfc:256K(boot),640K(tag),2560K(kernel),4M(rootfs),384K(system),256K(param),8M@0(all)
```

| 分區 | 大小 | 內容 |
| --- | --- | --- |
| boot | 256K | u-boot（含 env：`init_vw=2304;init_vh=1296`、`kernel=2560K@0xe0000 rootfs=4M@0x360000`） |
| tag | 640K | 標籤/env/金鑰（`tag_env_info`、`tag_usr0_mtd.ko`、VUID/MAC） |
| kernel | 2560K | LZO 壓縮 vmlinux |
| rootfs | 4M | LZO 壓縮 cpio（`rootfs_camera.cpio`） |
| system | 384K | squashfs，掛載到 `/system`（www 網頁 + 提示音 wav） |
| param | 256K | jffs2，掛載到 /config（可寫設定） |

rcS 關鍵動作：`mount -t squashfs /dev/mtdblock4 /system`、zram swap 16MB、
`encoder >/dev/logdev`（**主程式**）。

### 2.3 軟體元件（rootfs cpio 內 87 個檔案）

```
usr/bin/encoder          5.2MB MIPS ELF（uClibc）＝ 主程式（P2P/CGI/錄影/AI 整合）
usr/bin/detect_sensor / switch_sensor / tag_generator / upgrade.sh / recovery
usr/lib/libmove_inf.so   移動偵測推論庫（IVSMove, MHI）
usr/lib/libaudioProcess.so / libagc / libhpf / libns / libiaac   音訊處理（回聲/AEC/降噪）
usr/lib/libzbar.so       QR code 解碼
usr/lib/libverify.so     （校驗/簽章）
usr/lib/libjzdl.so  → /addfs/lib/libjzdl.so           【symlink】君正深度學習推論框架
usr/lib/libpersonDet_inf.so → /addfs/lib/...           【symlink】人物偵測推論庫
usr/lib/libmxu_*.so（core/imgproc/objdetect/video/merge/contrib）→ /addfs/lib/
                                                        【symlink】MXU 加速的 OpenCV 移植
lib/modules/.../pir_drv.ko                             PIR 被動紅外驅動
lib/modules/.../squashfs.ko / jz_sfc.ko / exfat.ko / mmc_*.ko / tag_usr0_mtd.ko
```

> 重要：**AI 相關函式庫（jzdl、personDet_inf、mxu_*）全部是 `/addfs/lib/` 的符號連結**，
> `/addfs` 不在這份 .bin 韌體檔內。.bin 含 boot/tag/kernel/rootfs 與分割區 #4 的
> **Hi3861L WiFi 韌體容器**（LZMA1 payload → nested container）；system/param 不在
> 這份 .bin，尾段也不是「加密的 system/param」。

---

## 3. 物件／人物偵測原理（核心章節）

### 3.1 事件流程總覽（門鈴場景）

```
[低功耗待機] ──PIR 感應（pir_drv.ko）──▶ 喚醒 RISC-V/MIPS
     │
     ▼
[ISP 出幀] GC2063 → FrameSource → 綁定 OSD ch1 + IVS ch2
     │
     ├─▶ 移動偵測（libmove_inf.so, MHI）：粗篩「畫面有變化」
     │
     ├─▶ 人物偵測（libpersonDet_inf.so, CNN）：精判「是人」
     │       └─ bounding box + TrackTargetPerson 追蹤
     │
     ▼
[事件決策] PersonDet Start PushToServerTypePir ──▶ 推播到手機 + 雲端/SD 錄影
            Wait person exit ──▶ 人物離開計時
            No person det must sleep ──▶ 回低功耗睡眠（電池門鈴節能）
```

App 端對應設定：`support_PeopleDetection`、`support_humanoidFrame`、
`support_humanDetect`、`support_motionArea`（get_status.cgi 回報能力）、
`HumanoidDetection set to %d`、`Set Pir mode:%d time:%d humanDetection:%d`。

### 3.2 人物偵測（人形偵測）：MXU 加速 CNN

編碼證據（`encoder` 字串）：

```
sample_ivs_human_detect_get_result_start / _process   ← 君正 SDK 範例整合進主程式
sample_ivs_persondet_start                            ← SDK persondet 範例
pensondet/src/persondet.c                             ← SDK 原始碼路徑（保留原 SDK 錯字）
PersonDet_Init / PersonDet_DeInit / PersonDet_GetResult / PersonDet_DrawBox
personnum[%d] / #### BB[3] ...(%d,%d) w:%d, h:%d      ← 輸出人數 + 框座標
TrackTargetPerson                                     ← 人物追蹤
Wait person exit: %d / PersonDet SaveTime             ← 離開計時（防止反覆觸發）
HumanJpegDataLen                                      ← 人形框 JPEG（上傳雲端用）
```

推論框架證據（`encoder` 匯入的 C++ 符號）：

```
jzdl::Net::load_model(FILE*)       ← 載入 ncnn 格式模型（.param）
jzdl::Net::load_param_bin(FILE*)   ← 載入 ncnn 權重（.bin）
jzdl::Net::forward_layer / jzdl::Layer / jzdl::Blob / jzdl::Mat<T>
jzdl::Extractor / layer_registry_entry / custom_layer_to_index
```

**原理**：
1. **jzdl 是君正把 ncnn 移植到 T31 的推論框架**（類別結構 Net/Layer/Blob/Mat/Extractor
   與 ncnn 完全相同），卷積等算子用 **MXU v2 SIMD 指令集**在 MIPS 核心上加速；
2. 人物偵測模型是 **ncnn 格式的小型 CNN**（`.param` 文字檔 + `.bin` 權重檔），
   存放在 `/addfs` 分割區（libpersonDet_inf.so 內部路徑，不在 .bin 中）；
3. 輸入為 ISP 輸出的 YUV/灰階幀（FrameSource ch2 → IVS），CNN 輸出
   **多個 bounding box + 信心分數**，經閾值/NMS 後得到 `personnum` 與框座標；
4. `TrackTargetPerson` 對框做跨幀追蹤；`Wait person exit` 在人物離開後繼續計時，
   避免頻繁重觸發；最終把**人形框區域裁切成 JPEG（HumanJpegDataLen）上傳雲端**，
   供 App 推播縮圖與雲端 AI 二次辨識。

> 模型檔（.param/.bin）未隨 .bin 韌體發布（在 /addfs），因此無法直接得知
> 網路結構（推測為 MobileNet-SSD 級別的小型偵測網路）與輸入解析度；
> 這是目前唯一未完全閉環的環節（見 §5）。

### 3.3 移動偵測：MHI（Motion History Image）

編碼證據（`libmove_inf.so` 符號）：

```
IVSMove::update_mhi(move_t*, move_param_output_t*, uchar*)   ← 更新運動歷史圖
IVSMove::light_detect_switch(bool, int, int)                 ← 光線突變抑制
MoveInterfaceInit / MoveInit / MoveSetParam / MoveGetParam
mxu::Mat / mxu::Rect / mxu::fastFree                          ← MXU 加速影像型別
```

SDK 頭檔（`include/imp/imp_ivs_move.h`，君正公開 SDK）：

```c
IMP_IVS_MoveParam {
  int sense[52];            /* 每個 ROI 的靈敏度 0-4（全景機 0-8）*/
  int skipFrameCnt;         /* 隔幀檢測個數 */
  IMPFrameInfo frameInfo;   /* 偵測幀的寬高 */
  IMPRect roiRect[52];      /* 最多 52 個偵測區域 */
  int roiRectCnt;           /* 啟用的區域數 0-51 */
}
IMP_IVS_MoveOutput { int retRoi[52]; }   /* 每區 0=無移動 1=有移動 */
```

**原理**（經典 MHI 演算法）：
1. 對相鄰幀（可隔幀，`skipFrameCnt`）做**幀差（frame differencing）**取得運動像素；
2. 把運動像素累積到一張**運動歷史圖 MHI**（新運動像素設高強度，舊的隨時間衰減）；
3. 對每個 ROI 統計 MHI 的運動能量，與該區**靈敏度閾值**比較 → `retRoi[]`；
4. `light_detect_switch` 偵測**全局亮度突變**（IR-cut 切換、開燈、閃光），
   抑制這類非真實運動造成的誤報；
5. 全部用 `mxu::Mat`（MXU 加速的 OpenCV 移植）執行 → 消耗 CPU 極少。

這對應 App 的「移動偵測區域設定」與 `alarm_motion_sensitivity` /
`motion_sensitivity` CGI 參數（`set_alarm.cgi?motion_armed=`）。

### 3.4 PIR 與低功耗

- `pir_drv.ko`（PIR = 被動紅外感測器）：硬體級偵測「溫血物體經過」，功耗極低，
  是電池門鈴的**喚醒源**；
- `Set Pir mode:%d time:%d humanDetection:%d`：PIR 模式、觸發時間窗、
  是否串聯人形確認；
- `No person det must sleep checkTimes=%d`：PIR 觸發後若 CNN 沒確認到人，
  回到睡眠——**PIR 粗觸發 + CNN 精確認**的雙級架構。

### 3.5 雲端 AI（與設備端偵測的區別）

App 的「AI 智慧服務」（付費）辨識**包裹、寵物、車輛、鳥類**——這些**不在相機上執行**：
- 設備端只做 PIR/移動/人形偵測，觸發後把快照（人形框 JPEG）上傳雲端；
- 雲端用伺服器模型分類（App 字串：`AIRecognize`、`getAIDetectData`、
  `requestAIRecognitionResult did:`、`AIDetectModel`、`getAiBirdDetect`、
  `setAIVehicleDetectionSensitivity`、`addAIRecognizeFeedback`）；
- 未開通雲存儲時無法用 AI 智慧服務（`You have not activated the Cloud Storage ...`）。

所以：**人物偵測 = 相機端 CNN（T31Z + MXU）；物件/寵物/車輛/鳥類辨識 = 雲端 AI**。

---

## 4. 與 App/API 的對應（研究閉環）

| App/CGI 觀察 | 韌體實作 |
| --- | --- |
| get_status: `support_PeopleDetection` / `support_humanoidFrame` / `support_humanDetect` | libpersonDet_inf.so + sample_ivs_human_detect |
| get_status: `support_motionArea` | IMP_IVS move，52 ROI |
| `set_alarm.cgi?motion_armed=` / `alarm_motion_sensitivity` | MoveSetParam（sense[]、roiRect[]） |
| `trans_cmd_string.cgi?cmd=2137`（煙感/人形使能，C 系列手冊） | 透傳命令 → encoder 的 HumanoidDetection 開關 |
| 門鈴推播 `PersonDet Start PushToServerTypePir` | P2P 警報推播 + 雲端錄影觸發 |
| App 韌體頁 `firmwareVersion`（AppDoorbellHealth FirmwareVersionLogic） | get_status.cgi `sys_ver` |
| 升級 `auto_download_file.cgi`（見 FIRMWARE_UPDATE.md） | upgrade.sh / recovery / `/mnt/sda0/vp_ota_update.bin` |

---

## 5. 未解之謎與後續方向

1. **Hi3861L WiFi MCU 韌體容器（`type=99`，378,080 bytes）**：不是加密的
   system/param，而是第二顆 WiFi SoC（HiSilicon Hi3861L）的韌體。已解出
   `0x280` 外標頭、`0x140` 內標頭、OTA 分派（`0x4305c8` type==99 →
   `0x4cd3a4`），以及 `0x3c0` 起的 **LZMA1-alone payload**（377,105 bytes，
   解開 613,968 bytes 的第二層 Hi3861L 容器；真正 RISC-V 韌體在 nested
   body `0x140` 之後）。**仍未解**的是內層/nested 兩個 32-byte hash 欄位的
   語義，以及 3861L 端是否驗簽。詳見
   [Hi3861L WiFi 子系統](HI3861L_WIFI.md)。
2. **/addfs 分割區內容**（jzdl + personDet_inf + mxu_* 實體 + **CNN 模型檔
   .param/.bin**）不在韌體 .bin 中——已找到實機檔案讀取原語 `download.cgi`
   （見 §6）；root shell 另已證實這台機器**沒有 `/addfs`**，所以模型可能
   編譯進 `encoder`、位於 `/system`/`/config`，或這台根本未啟用人形。
3. 拿到模型後可進一步：確定網路結構/輸入解析度/NMS 閾值，甚至在替換 App 或
   其他平台上重現同款人物偵測。

---

## 6. 實機檔案讀取原語：download.cgi（2026-09-08 新增）

### 6.1 發現途徑

`encoder` 的 CGI 分派表（**`.data` 檔案位移 `0x4b8da4` = vaddr `0x8c8da4`**，
每條目 = 名稱 32B + 處理器位址 4B + 回應指令 ID 2B + 旗標 2B + 序號 4B = **44 B**）
中 `download.cgi` 的處理器為 `CgiFileDownLoad`（0x4ae88c）。MIPS 反組譯（capstone）確認：

> **2026-09-25 稽核更正**：原文寫「`.rodata` `0x4b921c`，每條目 40 B」——三處都錯。
> 表在 **`.data`**；`0x4b921c` 不是表頭而是 **`download.cgi` 那一筆**（第 26 筆），
> 表頭是 `0x4b8da4`；而每筆是 **44 bytes**（多了尾端 4 bytes 序號），用 40-byte
> 步長會立刻錯位（`get_params.cgi` 會落在 `0x4b8dcc` 而不是 `0x4b8dd0`）。
> 正確的 44-byte 版在 [相機 root 命令執行](CGI_DOCMD_ROOT_RCE.md) §2.1。

- 參數：**`path`**（檔案路徑，`strlen ≥ 11`；**沒有** `..` 檢查——見下方更正）與
  **`offset`**（位元組偏移，支援續傳）
- 變數 `FileDownLoadPth`（0x921934）、進行中旗標 0x9219b4/0x9219bc

> ⚠️ **2026-09-25 稽核更正：`download.cgi` 對 `path` 沒有做 `..` 檢查，任何時候
> 都不要假設它有。** `strlen ≥ 11` 已驗證（`sltiu $v0,$v0,0xb` 於 `0x4ae99c`），
> 但 `CgiFileDownLoad`（`0x4ae88c–0x4aea8c`）、thread wrapper `0x4d4e60` 與回呼
> `0x4ae08c` **都沒有** `strstr`／`..` 比對；`0x4ae9b4` 的檢查是
> `access(path, F_OK)`（PLT `0x881f30`）。這是安全相關的事實：它讀的是**任意
> 絕對路徑**，而防護只有長度與存在性。
- 回應指令 ID = **0x60a1**（成功回 `result= 0;\r\n`，失敗回
  `File [%s] Not Find`）
- 檔案串流協定（回呼 0x4AE08C 反組譯）：
  - 每包 **0x20 位元組標頭 + payload**，經 `PPPP_Write(session, 6, …)`
    （**通道 6**）
  - 起始包：`0x55BB55BB | total_chunks | auth_flag | chunk_index=0 | name_len | 檔名`
  - 資料包：`0x55AA55AA | total_chunks | 0 | chunk_index | chunk_len | 資料`
  - 每塊 10,000 bytes（0x2710），檔名由回應中的名稱欄位提供

### 6.2 純 Python P2P 存取配方（已實測成功）

從 WSL/任意主機直接控制相機（借用 okam-ha-native 橋接器的純 Python CS2
客戶端 `cs2.py`，標準庫即可執行）：

```
1. wake    : wake_camera(did, WakeCredentials)  → liteos 喚醒（回 activation）
2. resolve : resolve_client_id(虛擬UID) → VSTK 傳輸 UID
3. service : get_service_parameter(傳輸UID)
4. connect : CS2Session(uid, service, prefer_relay=False).connect()
             ← 關鍵：相機一直發 F1 42 直連就緒，必須 prefer_relay=False
               接受 direct-accept；prefer_relay=True 會 decline 210 次
               readiness 且 relay 路徑（F1 84）永遠不完成
5. login   : authenticate_camera() → candidate=0（雲端枚舉的 P2P 密碼）✓
6. CGI     : write_command(make_cgi_request("download.cgi?path=…&offset=0&"))
             → ch0 收到 0x60a1 ack = result= 0
```

實測記錄（`research/firmware/live_probe.py`）：get_log.cgi 回
`result= 0; var log_text="";`（日誌為空）；download.cgi 對任意路徑
（含 `/tmp/this_file_does_not_exist_xyz.bin`）一律先回 `result= 0;` ——
**ack 本身不帶資料**：檔案存在性檢查與串流都在非同步回呼
（0x4AE08C）中執行，而該回呼查詢的 session 表（0x93C550，索引 = auth
flag，每項 0x14E8 bytes）。

> ⚠️ **2026-09-25 稽核更正：以下「P2P 收不到位元組、只有 LAN/AP HTTP 有效」
> 的結論是錯的，請勿再引用。**
> `research/firmware/live/okam_root_proof_2026-09-25.txt:23-25` 保留了成功案例：
>
> ```
> $ python3 research/firmware/live_probe.py download /tmp/okam_id okam_id.txt
>    | stream magic on channel 6: bb 55 bb 55
>    | download complete: 32 bytes
> $ cat okam_id.txt
> uid=0(vstarcam2017) gid=0(root)
> ```
>
> 檔案位元組確實經 **P2P channel 6** 送出（0x20 位元組標頭，magic
> `0x55BB55BB`／`0x55AA55AA`，靜態位置 0x4ae624／0x4ae76c，`fread` 大小 0x2710
> 於 0x4ae72c，PPPP 寫入通道引數 6 於 0x4ae480／0x4ae6f0）。同一份文件 §6.3
> 也自己寫著 HTTP 版 download.cgi「亦回 0 bytes」——所以「P2P 不行、只有 HTTP
> 行」兩個方向都不成立。
> **現行正確用法**：`tools/okam-root read <絕對路徑> <本機輸出>`，見
> [相機 root 命令執行](CGI_DOCMD_ROOT_RCE.md) §1。相同舊結論的殘留也出現在
> `tools/okam-cli/README.md`，已一併標註。

### 6.4 模型結構與解析度（不依賴模型檔的二進位分析）

即使模型檔（personDet.param/.bin，位於 /addfs）尚未取到，
`encoder` 二進位已足以確定偵測器的架構與解析度：

1. **偵測幀解析度 = 640×360**：`sample_ivs_persondet_start`
   （0x418ee4）初始化 IVS 參數結構時寫入 `0x280=640`（寬）與
   `0x168=360`（高），並配置 6+5 組 ROI/錨點矩形（含 `+0x141=+321`
   的中心偏移常數）。
2. **INT8 量化 MobileNet-SSD 風格偵測器**：jzdl（君正 ncnn 移植，
   靜態鏈入 encoder、符號未完全 strip）的層級清單
   （`readelf --dyn-syms` + c++filt）：
   - 骨幹：`QuantizationConvolution(V2/V3)` + `QuantizationConvolution1x1`
     + `QuantizationConvolutionDepthWiseV2`（深度可分離卷積）
     + `QuantizationShortcut`（殘差捷徑，MobileNetV2 倒殘差塊特徵）
     + `QuantizationPooling(V2/V3)`（maxpool）
   - 特徵融合：`QuantizationPaddingConcat` / `QuantizationConcat`
   - 輸出頭：`QuantizationConvolutionLastV2/V3`、
     `QuantizationConvolution1x1LastV2/V3` → `FullyConnected` → `Softmax`
   - 量化層：`QuantizationOp` / `DequantizationOp` / `Biasusescale`
     （int8 權重 + scale/bias）
   - 啟動：`ReLU`、`Serelu`（SE 塊）、`Softmax`
   - 載入：`Net::load_param` / `load_param_bin` / `load_model`（ncnn
     .param/.bin 格式），MXU v2 SIMD 加速
3. 這與 Ingenic ISVP-T31 SDK 的 `PERSONDETV2/ivs_personDet` 範例
   （person_detect.cpp 編譯進 encoder）一致：640×360 輸入 →
   量化 MobileNet 特徵抽取 → SSD 頭輸出人框（含 `TrackTargetPerson`
   追蹤與 `Wait person exit` 計時）。

### 6.3 下一步（取得 /addfs 位元組）

`android-project` 已加入 `FwProbeActivity`（headless CGI 探針，已部署至手機）：
- `adb shell am start -n com.okampro.replace/.FwProbeActivity --es path "/addfs/lib/libpersonDet_inf.so" --es save persondet.bin`
- 送 download.cgi 後輪詢所有通道 0-7 的 client_read，收集 command 響應
  與原始串流，並依 0x55BB/0x55AA 標頭重組檔案 → 存 app filesDir

**AP 模式實測（2026-09-08，已實證可完全還原）**：
1. 長按重置鍵至藍綠交替 → 相機進入配置模式，廣播開放熱點
   **`@MC-<UID 前 7 位>`**（如 `@MC-<UID_PREFIX_7>`，BSSID = 相機 MAC+1）；
2. 連上後 web server 在 <CAMERA_AP_IP>:81，Basic auth `admin/<VENDOR_DEFAULT_PW>`（原廠）；
3. 實測結果：
   - 靜態路徑（/addfs/*、/system/*、/etc/*、/mls.wav、/index.htm）全部 404
     → webroot 不是 `/`，/addfs 無法經靜態檔服務取得；
   - download.cgi 經 HTTP 亦回 0 bytes（串流回呼查詢的 session 表
     0x93C550 在 HTTP/P2P 路徑皆未綁定 → 恆失敗，日誌開機即清無法佐證）；
   - 還原成功：`set_users.cgi?user3=admin&pwd3=<原密碼>&` +
     `set_wifi.cgi?ssid=<WIFI_SSID>&…&wpa_psk=<psk>&enable=1&`（均回 result="ok"），
     相機回網、P2P 以原始密碼登入成功（candidate=0）；
4. **/addfs 未竟之謎**：mtdparts 沒有 addfs 分割區 → /addfs 可能是 SD 卡
   掛載點（門鈴 sdstatus=0 未插卡）或執行期組裝目錄；取得其位元組的
   下一候選：透傳 2135（舊版為「文件下載地址封裝成 json」）、
   trans_cmd 2201（實測有 120B 人臉配置回應）、或插入 SD 卡觀察掛載。

---

## 6. 產物清單

| 檔案 | 說明 |
| --- | --- |
| `research/firmware/firmware_48.101.170.15.bin` | 官方韌體（MD5 驗證） |
| `research/firmware/lzo_decomp.py` | vendor-lzop 解壓器（可重現） |
| `research/firmware/kernel_decomp.bin` | 解壓後 vmlinux（5.3MB MIPS ELF） |
| `research/firmware/rootfs_decomp.bin` | 解壓後 cpio（9.6MB） |
| `research/firmware/rootfs_extract/` | 完整 rootfs（87 檔案，含 encoder、AI 函式庫、啟動腳本） |
| `research/firmware/enc_strings.txt` | encoder 字串清單（分析用） |
| `research/ingenic-t31-sdk/` | 君正 T31 SDK（sparse clone，含 imp_ivs 移動偵測頭檔與範例） |
