# 外部公開參考索引（Hi3861L / Ingenic T31Z / CB71‑V3）

> 2026-12-11 新增並查證修訂。本頁彙整 BMW1 門鈴三個主要硬體對象（HiSilicon Hi3861L Wi‑Fi MCU、
> Ingenic T31Z 主 SoC、以及實機 PCB 絲印之 VStarcam `CB71-V3` 共用硬體板次）在**公開區域**可取得的
> 官方產品簡介／晶片手冊、模組參考原理圖與開源韌體社群資源，並對應到本 repo 既有的逆向文件。
>
> **定位**：這些是 *上游零件與同系硬體* 的公開參考，用來對照、交叉驗證本 repo 的靜態分析（L2），
> **不是** `CB71-V3` 成品板的原廠原理圖（後者未公開，見 §4）。引用這些外部資料時，證據等級仍依
> [`AGENT_HANDOFF.md`](AGENT_HANDOFF.md) §3 判定——外部手冊與社群筆記屬輔助對照參考，
> 不自動等同本機 bytes 或實機量測的結論。

---

## 0. 料號與證據來源對照

| 對象 / 板上標記 | 實際身分 | 證據來源與機型關係說明 |
|---|---|---|
| `CB71` / `CB71-V3` / `CB71-V3_WIFI_V1.0` | **VStarcam `CB71` 系列共用硬體板次** | **來源：實機拆解 PCB 絲印**（韌體 `firmware_48.101.170.15.bin`、`kernel_decomp.bin` 與 `encoder` 字串內均無 `CB71`，軟體層回報 `model="BMW1"`、`mode=18`）。O‑KAM Pro 是 VStarcam 的 App 品牌；市售零售版 **VStarcam CB71** 本身是室內迷你方塊電池相機（含 Wi‑Fi／DV 離線模式切換，無門鈴按鍵與叮噹配對），而 **BMW1 電池門鈴共用了 `CB71-V3` 主板／Wi‑Fi 子板硬體平台** |
| 綠色方形模組（帶 QR） | **HiSilicon Hi3861L**（`Hi3861LV100`）低功耗 Wi‑Fi MCU | **來源：實機拆解觀察 ＋ 韌體 `type=99` 容器標頭（L2）**；對應本 repo 目標 **T5**，走 SDIO 2.0 Slave ↔ `hichannel.ko` |
| 主 SoC | **Ingenic T31Z**（Zeratul 電池快啟平台，原廠核心分支代號 `Archon`） | **來源：韌體 uImage／核心／U‑Boot 環境字串（L2）**；對應本 repo 目標 **T2/T3/T4**，結合 MIPS XBurst‑1 主核心與內建 RISC‑V 協處理器 |

---

## 1. HiSilicon Hi3861L（Wi‑Fi MCU，目標 T5）

公開資料最完整的一顆。`Hi3861LV100` 規格要點：32 位元 RISC‑V（`rv32imc_zicsr`）、最高 160 MHz、
352 KB SRAM、288 KB ROM、2 MB 內嵌 Flash、供電 2.3–3.6 V、Ultra Deep Sleep 約 3–5 µA（@3.3 V）、
支援 IEEE 802.11b/g/n（STA/AP）與高速 SDIO 2.0 Slave（最高 50 MHz）。

> **連結說明**：安信可（`docs.ai-thinker.com`）改版為 VitePress 後，舊版 `/_media/*.pdf` 路徑均回傳
> HTML 空殼而無法直接下載 PDF，`/en/hi` 亦僅為空白佔位頁；下表已改用海思官網現存產品頁與經實測可取回
> 原檔之 Internet Archive（Wayback Machine）PDF 存檔。

| 資源 | 連結 | 類型 | 對應本 repo |
|---|---|---|---|
| Hi3861LV100 海思官方產品頁 | https://www.hisilicon.com/cn/products/connectivity/short-range-iot/wifi-nearlink-ble/hi3861lv100 | 官方產品頁 | [`HI3861L_WIFI.md`](HI3861L_WIFI.md)、[`HI3861L_MCU_MEMMAP.md`](HI3861L_MCU_MEMMAP.md) |
| Hi3861LV100 官方產品簡介（2 頁 PB，頁庫存檔；非完整暫存器手冊） | https://web.archive.org/web/20240616042900/https://docs.ai-thinker.com/_media/wiki/hi3861lv100_%E4%BA%A7%E5%93%81%E7%AE%80%E4%BB%8B.pdf | 官方 PB | 晶片規格 / 低功耗睡眠參數對照 |
| Ai‑Thinker Hi‑12FL 模組規格書 V1.0（搭載 `Hi3861LV100`；**p.13–14 §5.1/5.2 含模組原理圖＋應用電路圖**，頁庫存檔） | https://web.archive.org/web/20240201191102/https://docs.ai-thinker.com/_media/hi-12fl_v1.0-specification.pdf | 模組 schematic | 供電/天線/去耦與 `IO2`/`IO6`/`IO8` 上電啟動約束參考 |
| Ai‑Thinker Hi‑07S‑Kit 規格書 V1.1.0（搭載常規版 `Hi3861V100` 而非 `L` 版；含完整 IO/SDIO/JTAG 腳位複用表與系列型號對照，頁庫存檔） | https://web.archive.org/web/20240201190740/https://docs.ai-thinker.com/_media/esp32/docs/hi-07s_kit_v1.1.0_specification-20211025.pdf | 開發板規格 | 供電與腳位複用對照（睡眠功耗請以 `Hi3861LV100` 為準） |
| LB‑LINK BL‑M3861LT1（搭載 `Hi3861L` 同晶片模組，12×12 mm，官網產品頁） | https://www.lb-link.com/lo/M3861LT1-1T1R-802-11b-g-n-WiFi-IoT-Module-pd521916668.html | 模組規格 | 同晶片模組腳位與封裝交叉比對 |
| 傳智教育 Hi3861 IoT WiFi 開發模組規格書（立創商城 PDF；註：內文 p.2 寫 `Hi3861LV100`、p.4 規格表寫 `Hi3861V100`，前後矛盾） | https://atta.szlcsc.com/upload/public/pdf/source/20211216/94857BF6205EB3D9D8F131449F828C29.pdf | 模組 datasheet | 外圍腳位複用與封裝參考 |
| `koendv/hi3861_notes`（JTAG/OpenOCD、記憶體映射、`FLASH_BASE + 0xD3C0` 載入位址、RISC‑V 偵測） | https://github.com/koendv/hi3861_notes | 逆向筆記 | [`HI3861L_MCU_MEMMAP.md`](HI3861L_MCU_MEMMAP.md)、[`HI3861L_STATIC_MAP.md`](HI3861L_STATIC_MAP.md)、[`HI3861L_PROTOCOL.md`](HI3861L_PROTOCOL.md) |
| OpenHarmony Hi3861 開發板文件 | https://gitcode.com/openharmony/docs/blob/master/en/device-dev/quick-start/quickstart-appendix-hi3861.md | SDK 文件 | [`HI3861L_ROM_ABI_SOURCES.md`](HI3861L_ROM_ABI_SOURCES.md)（本 repo 以 OpenHarmony 3.2 SDK 對照 ROM/SDIO ABI） |
| cnx‑software：Ai‑Thinker Hi 系列概述（`Hi‑12F`/`12FL` 與 `Hi‑07S`/`07SL` 子型號差異） | https://www.cnx-software.com/2022/03/09/ai-thinker-hi-series-wifi-modules-support-harmonyos/ | 媒體 | 模組子型號（`V100` vs `LV100`）對照 |

> **注意**：這些模組是 *第三方參考設計*，不是 `CB71-V3` 的實際佈線；可用來對照供電、32.768 kHz、
> 上電配置腳（`IO2`/`IO6`/`IO8`）與 SDIO 線序，實際行為仍以本 repo [`HI3861L_WIFI.md`](HI3861L_WIFI.md)
> 及後續實機唯讀驗證為準。

---

## 2. Ingenic T31Z（主 SoC，目標 T2/T3/T4）

T31 結合 XBurst‑1 MIPS 主核心與內建 RISC‑V 協處理器，H.264/H.265/MJPEG 最高 2592×1920，
支援 MIPI‑CSI 與 DVP，執行 Linux 3.10.14。T31Z/T31ZX 屬君正 **Zeratul** 電池相機／門鈴快啟平台
（含 <300 ms 冷啟動出幀；君正原廠對 T31 Zeratul SDK 分支代號為 **`Archon`**，即本機核心字串
`3.10.14-Archon`）。

| 資源 | 連結 | 類型 | 對應本 repo |
|---|---|---|---|
| Ingenic T31ZX Datasheet（英文官方資料手冊，30 頁，2020‑06‑30；原上傳檔名為中文 `T31芯片手册`） | https://whycan.com/files/members/11499/T31%E8%8A%AF%E7%89%87%E6%89%8B%E5%86%8C_20230423-2219.pdf | 官方晶片手冊 | [`FIRMWARE_ANALYSIS.md`](FIRMWARE_ANALYSIS.md) |
| Lumissil T31‑INDUS 開發套件簡介（2 頁 PB；快啟 <300 ms、電池門鈴電源架構方塊圖；文字宣稱提供開源硬體，但此 PDF 僅含方塊圖、未附原理圖檔） | https://datasheet.sic-components.com/T31-INDUS_PB.pdf | 參考設計 PB | 電池機供電 / 快啟架構方塊圖對照 |
| Lumissil SNIPE 開發套件簡介（2 頁 PB；T31 QFN 周邊方塊圖：UART1/USBWIFI/MIPI/Reset/ADC；同上僅含方塊圖，原理圖需另向廠商索取） | https://datasheet.sic-components.com/SNIPE_PB.pdf | 參考設計 PB | [`FIRMWARE_CODE_EXEC_RESEARCH.md`](FIRMWARE_CODE_EXEC_RESEARCH.md)（UART / 周邊介面） |
| cnx‑software：T31 架構（MIPS XBurst‑1 + RISC‑V Lite） | https://www.cnx-software.com/2020/04/26/ingenic-t31-ai-video-processor-combines-xburst-1-mips-and-risc-v-lite-cores/ | 媒體 | — |
| `opensensor/open-tx-isp`（原 `opensensor/isp`）：T 系列開源 TX‑ISP 核心驅動（針對常規長供電 T31 Linux 3.10.14，未涵蓋 Zeratul 快啟預載流程） | https://github.com/opensensor/open-tx-isp | 開源驅動 | [`TAG_USR0_AND_MODEL_PATHS.md`](TAG_USR0_AND_MODEL_PATHS.md)（對照本機 `rmem` 預載快啟差異） |
| Thingino Wiki：`Zeratul / Atlas / Tassadar`（君正電池機代號表，並明確解釋開源韌體為何**不支援**雙晶片電池機） | https://github.com/themactep/thingino-firmware/wiki/Zeratul-%E2%80%90-Atlas-%E2%80%90-Tassadar | 平台限制說明 | [`HI3861L_WIFI.md`](HI3861L_WIFI.md)、[`CLOUDFREE_CAMERA_PLAN.md`](CLOUDFREE_CAMERA_PLAN.md) |
| InnoPhase T31ZX + Talaria TWO 參考套件（頁庫存檔，原址已 404；不同 Wi‑Fi 方案，不適用本機） | https://web.archive.org/web/20250306111420/https://innophaseiot.com/adk/wifi-camera-adk/ | 參考套件（存檔） | 僅供 T31ZX + 外部低功耗 Wi‑Fi 雙晶片架構理解 |

> **關鍵限制**：本機 T31Z 屬君正 **Zeratul 平台**（君正原廠產品線代號：`T20=Immortal`、`T31=Archon`、
> `T32=Tassadar`、`T41=Atlas`）。如上表 Thingino Wiki `Zeratul / Atlas / Tassadar` 專頁所述，電池相機採用
> **「主 SoC + 外部電源管理／Wi‑Fi MCU」雙晶片架構**——主 SoC 不自控電源，若刷入通用開源韌體而缺乏與外部
> MCU（在本機即 **Hi3861L** 與其 61 條私有 SDIO 命令）的通訊實作，便無法正常休眠、喚醒或避免被外部 MCU 斷電。
> 規劃任何無雲端替代方案前先讀 [`CLOUDFREE_CAMERA_PLAN.md`](CLOUDFREE_CAMERA_PLAN.md) 與
> [`RECAMERA_BRINGUP.md`](RECAMERA_BRINGUP.md)。

---

## 3. 開源 Ingenic 韌體社群（與「不開機 / 救磚」最相關）

thingino 與 OpenIPC 是針對 Ingenic SoC IP 相機的開源韌體社群，整理了 T31 的 GPIO 對照、
U‑Boot 操作、分割區備份與**硬體救援流程**——這對 8 MB SPI NOR 變磚的回復路徑直接相關。

| 資源 | 連結 | 用途 | 對應本 repo |
|---|---|---|---|
| thingino 官網 / repo | https://thingino.com · https://github.com/themactep/thingino-firmware | 開源韌體 | [`FIRMWARE_CODE_EXEC_RESEARCH.md`](FIRMWARE_CODE_EXEC_RESEARCH.md) |
| thingino wiki（T31 GPIOs、U‑Boot Cheatsheet、Unbricking、Ingenic USB Cloner） | https://github.com/themactep/thingino-firmware/wiki | GPIO/U‑Boot | pinmux / boot 對照 |
| thingino 安裝與救援總覽（CH341A 燒錄夾、Ingenic USB Cloner、SD `autoupdate-full.bin`、U‑Boot `sf probe`/`sf erase`/`sf write` 與 Linux 端 `flashcp`） | https://github.com/themactep/thingino-firmware/wiki/Installation:-General | **救磚路徑** | [`FIRMWARE_CODE_EXEC_RESEARCH.md`](FIRMWARE_CODE_EXEC_RESEARCH.md) §4「先確認救援路徑再寫 flash」 |
| OpenIPC firmware | https://github.com/OpenIPC/firmware | 開源韌體 | — |
| OpenIPC（Xiaomi MJSXJ03HL / T31N 實例）：UART 進 U‑Boot 以 `sf read` + `mmc write` 將整顆 flash 備份至 SD 卡 | https://github.com/OpenIPC/device-mjsxj03hl/blob/master/Manual_en.md | **備份/救磚** | [`FIRMWARE_UPDATE.md`](FIRMWARE_UPDATE.md) |
| OpenIPC 官方 Wiki FAQ：8 MB flash 的 U‑Boot `sf probe` / `sf erase` 與 Linux shell 下 `flashcp` / `flash_eraseall` 指令範例 | https://github.com/OpenIPC/wiki/blob/master/en/faq.md | **指令對照** | 分區操作語法對照（勿直接套用其位址，見下註） |
| `gtxaspec/ingenic-u-boot-xburst1`（原 `u-boot-ingenic`，XBurst‑1 T 系列 U‑Boot） | https://github.com/gtxaspec/ingenic-u-boot-xburst1 | U‑Boot | — |
| `gtxaspec/wz_mini_hacks`（T31 SD 側載與改機參考） | https://github.com/gtxaspec/wz_mini_hacks | T31 hack | — |
| `opensensor/openimp` / `Lu-Fi/openimp` wiki（開源 Ingenic 媒體堆疊，涵蓋 T31） | https://github.com/opensensor/openimp/wiki · https://github.com/Lu-Fi/openimp/wiki | 開源 media | [`CLOUDFREE_CAMERA_PLAN.md`](CLOUDFREE_CAMERA_PLAN.md) |
| GitHub `ingenic` topic | https://github.com/topics/ingenic | 索引 | — |

> **救援環境與分割區差異注意**：
> 1. **U‑Boot shell vs. Linux shell**：不開機／停在 U‑Boot 時，SPI NOR 操作指令是 `sf probe 0`、`sf read`、
>    `sf erase`、`sf write`、`fatload mmc 0:1`；而 `flashcp` 與 `flash_eraseall` 操作 `/dev/mtd*` 是**已進入
>    Linux shell 後**的 `mtd-utils` 指令，在 U‑Boot 下不存在。
> 2. **切勿照抄 OpenIPC 的擦除偏移**：OpenIPC FAQ 中的 `sf erase 0x750000 0xb0000` 僅適用於已刷入 OpenIPC
>    分割區表的機器；本機原廠 `mtdparts` 為 `256K(boot),640K(tag),2560K(kernel),4M(rootfs),384K(system),256K(param)`
>    （見 [`FIRMWARE_ANALYSIS.md`](FIRMWARE_ANALYSIS.md) §2.2），`0x750000..0x800000` 會橫跨 `rootfs` 尾端、
>    `system`（`0x760000`）與 `param`（`0x7c0000`）。
> 3. **鐵則不變**：thingino/OpenIPC 的 **UART 115200 serial console + U‑Boot 救援**慣例與本 repo
>    [`FIRMWARE_CODE_EXEC_RESEARCH.md`](FIRMWARE_CODE_EXEC_RESEARCH.md) §3.3 記的 `getty -L console 115200` 一致；
>    必須先能進 U‑Boot、完成整顆 8 MB flash 備份並確立救援能力，才可寫任何資料進 flash
>    （[`AGENT_HANDOFF.md`](AGENT_HANDOFF.md) §7 禁區）。

---

## 4. VStarcam CB71（共用 `CB71‑V3` 板次的市售機型）

| 資源 | 連結 | 類型 |
|---|---|---|
| VStarcam CB71 官方產品規格頁（迷你電池相機、Wi‑Fi + DV 雙模式、PIR、145° 廣角） | https://shop2.vstarcam.com/product-cb71-smart-1080p-mini-battery-ip-camera-123.html | 官方產品頁 |
| VStarcam CB71 使用手冊（ASIN `B0D69CLJRF`；註：站點設有反爬蟲保護，需以一般瀏覽器開啟） | https://manuals.plus/asin/B0D69CLJRF | 使用手冊 |
| VStarcam 官方頻道 CB71 實測/展示（YouTube） | https://www.youtube.com/watch?v=U1uSboEpEdI · https://www.youtube.com/watch?v=SleYqpAaYsk · https://www.youtube.com/watch?v=ZEcPAPpn-TY | 官方影片 |

> **成品板原理圖/Gerber/BOM：查無公開。** 市售 CB71 為室內迷你方塊電池相機，BMW1 則是共用 `CB71-V3`
> 板次的電池門鈴（外加門鈴按鍵／叮噹配對等周邊）；兩者均屬封閉硬體產品，板級佈線與韌體行為只能以本 repo
> 的逆向與實測證據（[`FIRMWARE_ANALYSIS.md`](FIRMWARE_ANALYSIS.md)、[`PROTOCOL.md`](PROTOCOL.md)、
> [`SECURITY_ANALYSIS.md`](SECURITY_ANALYSIS.md)）為準。

---

## 5. 一句話總括

Hi3861L 與 T31Z 有官方產品頁／晶片手冊、第三方模組原理圖與開源社群（thingino/OpenIPC）的雙晶片限制說明及
救磚流程可資對照；`CB71-V3` 成品板本身無公開原理圖，它是 VStarcam CB71 與 BMW1 門鈴共用的硬體平台，
上游零件公開資料可用於交叉驗證本 repo 的 L2 靜態分析，而「不開機」硬體救援則可參考 §3 的 UART + U‑Boot
（`sf probe`/`sf read`/`sf write`）、CH341A 與 Ingenic USB Cloner 流程。

> 收錄原則：只放公開可查核的來源（原廠失效路徑改附頁庫存檔）；外部連結內容可能隨時間變動，引用時以擷取當下為準，
> 證據等級仍依 [`AGENT_HANDOFF.md`](AGENT_HANDOFF.md) §3。相關全文件索引見 [`FILE_INDEX.md`](FILE_INDEX.md)。
