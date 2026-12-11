# 外部公開參考索引（Hi3861L / Ingenic T31Z / CB71）

> 2026-12-11 新增。本頁彙整 BMW1 門鈴三個主要硬體零件（HiSilicon Hi3861L Wi‑Fi MCU、
> Ingenic T31Z 主 SoC、VStarcam CB71 機型）在**公開區域**可取得的 datasheet、模組原理圖與
> 開源韌體社群資源，並對應到本 repo 既有的逆向文件。
>
> **定位**：這些是 *上游零件* 的公開參考，用來對照、交叉驗證本 repo 的靜態分析（L2），
> **不是** CB71-V3 成品板的原廠原理圖（後者未公開，見 §4）。引用這些外部資料時，證據等級
> 仍依 [`AGENT_HANDOFF.md`](AGENT_HANDOFF.md) §3 判定——外部 datasheet 是 L1/L2 參考，
> 不自動等同本機 bytes 的結論。

---

## 0. 料號對照

| 板上標記 | 實際身分 | 說明 |
|---|---|---|
| `CB71` / `CB71-V3` / `CB71-V3_WIFI_V1.0` | **VStarcam CB71** 機型的硬體版次 | O-KAM Pro 是 VStarcam 的 App 品牌；CB71 是其電池相機/門鈴機型 |
| 綠色方形模組（帶 QR） | **HiSilicon Hi3861L** Wi‑Fi MCU | 對應本 repo 目標 **T5**；SDIO slave ↔ `hichannel.ko` |
| 主 SoC | **Ingenic T31Z**（Zeratul 平台） | 對應本 repo 目標 **T2/T3/T4**；MIPS XBurst‑1 + RISC‑V Lite |

---

## 1. HiSilicon Hi3861L（Wi‑Fi MCU，目標 T5）

公開資料最完整的一顆。規格要點：32 位元 RISC‑V、160 MHz、352 KB SRAM、288 KB ROM、
2 MB flash、供電 2.3–3.6 V、Ultra Deep Sleep 約 3–5 µA、支援 STA/AP 與 SDIO slave。

| 資源 | 連結 | 類型 | 對應本 repo |
|---|---|---|---|
| Hi3861LV100 官方產品簡介 | https://docs.ai-thinker.com/_media/wiki/hi3861lv100_%E4%BA%A7%E5%93%81%E7%AE%80%E4%BB%8B.pdf | 官方 datasheet | [`HI3861L_WIFI.md`](HI3861L_WIFI.md)、[`HI3861L_MCU_MEMMAP.md`](HI3861L_MCU_MEMMAP.md) |
| Ai‑Thinker Hi‑12FL 模組規格書（**含模組原理圖＋應用電路圖** §5.1/5.2） | https://docs.ai-thinker.com/_media/hi-12fl_v1.0-specification.pdf | 模組 schematic | 供電/天線/去耦參考 |
| Ai‑Thinker Hi‑07S‑Kit 規格書（PWRON/供電腳位） | https://docs.ai-thinker.com/_media/esp32/docs/hi-07s_kit_v1.1.0_specification-20211025.pdf | 模組 kit | 開機 enable 腳位對照 |
| Ai‑Thinker Hi 系列模組總覽 / AT 指令 | https://docs.ai-thinker.com/en/hi | 模組文件 | — |
| LB‑LINK BL‑M3861LT1（同晶片模組，腳位對照） | https://m.made-in-china.com/product/LB-LINK-3861LT1-1T1R-802-11b-g-n-WIFI4-IOT-Module-2073632965.html | 模組規格 | 腳位交叉比對 |
| 傳智教育 / FN‑LINK Hi3861 IoT WiFi 模組 datasheet | https://atta.szlcsc.com/upload/public/pdf/source/20211216/94857BF6205EB3D9D8F131449F828C29.pdf | 模組 datasheet | — |
| `koendv/hi3861_notes`（JTAG/openocd、block diagram、RISC‑V 偵測） | https://github.com/koendv/hi3861_notes | 逆向筆記 | [`HI3861L_STATIC_MAP.md`](HI3861L_STATIC_MAP.md)、[`HI3861L_PROTOCOL.md`](HI3861L_PROTOCOL.md) |
| OpenHarmony Hi3861 開發板文件 | https://gitcode.com/openharmony/docs/blob/master/en/device-dev/quick-start/quickstart-appendix-hi3861.md | SDK 文件 | 本 repo 已用 OpenHarmony 3.2 SDK 當 ROM ABI 對照 |
| cnx‑software：Ai‑Thinker Hi 系列概述 | https://www.cnx-software.com/2022/03/09/ai-thinker-hi-series-wifi-modules-support-harmonyos/ | 媒體 | — |

> **注意**：這些模組是 *參考設計*，不是 CB71 的實際佈線；可用來對照供電、32 KHz、SDIO 線序，
> 但實際 pinmux 以本 repo [`HI3861L_WIFI.md`](HI3861L_WIFI.md) 的 BMW1 SDIO/GPIO 約束為準。

---

## 2. Ingenic T31Z（主 SoC，目標 T2/T3/T4）

T31 結合 XBurst‑1 MIPS 與 RISC‑V「Lite」核心，H.264/H.265/MJPEG 最高 2592×1920，
支援 MIPI‑CSI 與 DVP，跑 Linux 3.10。T31Z/T31ZX 為電池相機/門鈴導向（含 <300 ms 快啟）。

| 資源 | 連結 | 類型 | 對應本 repo |
|---|---|---|---|
| T31 芯片手冊（中文） | https://whycan.com/files/members/11499/T31%E8%8A%AF%E7%89%87%E6%89%8B%E5%86%8C_20230423-2219.pdf | 晶片手冊 | [`FIRMWARE_ANALYSIS.md`](FIRMWARE_ANALYSIS.md) |
| T31‑INDUS 產品簡介（**標明開源硬體：原理圖/PCB/BOM**、快啟 <300 ms、電池門鈴場景） | https://datasheet.sic-components.com/T31-INDUS_PB.pdf | 參考設計 PB | 供電/boot 電路對照 |
| SNIPE 產品簡介（T31 周邊框圖：UART1/USBWIFI/MIPI/Reset/ADC） | https://datasheet.sic-components.com/SNIPE_PB.pdf | 參考設計 PB | [`FIRMWARE_CODE_EXEC_RESEARCH.md`](FIRMWARE_CODE_EXEC_RESEARCH.md)（UART） |
| cnx‑software：T31 架構（MIPS + RISC‑V Lite） | https://www.cnx-software.com/2020/04/26/ingenic-t31-ai-video-processor-combines-xburst-1-mips-and-risc-v-lite-cores/ | 媒體 | — |
| `opensensor/isp`：T31 開源 ISP 驅動（**明確排除 Zeratul 系列**） | https://github.com/opensensor/isp | 開源驅動 | [`TAG_USR0_AND_MODEL_PATHS.md`](TAG_USR0_AND_MODEL_PATHS.md)（Zeratul 快啟） |
| InnoPhase T31ZX + Talaria TWO 參考套件（不同 Wi‑Fi，不適用本機） | https://innophaseiot.com/adk/wifi-camera-adk | 參考套件 | 僅供 T31ZX 平台理解 |

> **關鍵限制**：本機 T31Z 屬 **Zeratul 平台**（thingino 代號 Archon）。開源 ISP/韌體對 Zeratul
> 電池機的支援弱於一般 T31 監視器，`opensensor/isp` 直接排除 Zeratul。規劃任何替代韌體前先讀
> [`CLOUDFREE_CAMERA_PLAN.md`](CLOUDFREE_CAMERA_PLAN.md) 與 [`RECAMERA_BRINGUP.md`](RECAMERA_BRINGUP.md)。

---

## 3. 開源 Ingenic 韌體社群（與「不開機 / 救磚」最相關）

thingino 與 OpenIPC 是針對 Ingenic SoC IP 相機的開源韌體社群，逆向出 T31 的 GPIO 對照、
U‑Boot、分割區佈局與**救援流程**——這對 8 MB SPI NOR 變磚的回復路徑直接相關。

| 資源 | 連結 | 用途 | 對應本 repo |
|---|---|---|---|
| thingino 官網 / repo | https://thingino.com · https://github.com/themactep/thingino-firmware | 開源韌體 | [`FIRMWARE_CODE_EXEC_RESEARCH.md`](FIRMWARE_CODE_EXEC_RESEARCH.md) |
| thingino wiki（T31 GPIOs、U‑Boot Cheatsheet、Zeratul/Atlas/Tassadar） | https://github.com/themactep/thingino-firmware/wiki | GPIO/U‑Boot | pinmux / boot 對照 |
| thingino 安裝與救援（Ingenic USB Cloner、SD autoupdate‑full.bin、U‑Boot `flashcp /dev/mtd0`） | https://github-wiki-see.page/m/themactep/thingino-firmware/wiki/Installation%3A-General | **救磚路徑** | §4「先確認救援路徑再寫 flash」 |
| OpenIPC firmware | https://github.com/OpenIPC/firmware | 開源韌體 | — |
| OpenIPC：先將原廠韌體從 flash 讀進 RAM 保存 + U‑Boot 救援 | https://github.com/OpenIPC/device-mjsxj03hl/blob/master/Manual_en.md | **備份/救磚** | [`FIRMWARE_UPDATE.md`](FIRMWARE_UPDATE.md) |
| OpenIPC FAQ：8 MB flash 專用 U‑Boot 救援指令（`sf probe` / `flashcp` / `flash_eraseall`） | https://github.com/JohnDGodwin/openipc-wiki/blob/master/en/faq.md | **救磚指令** | 分區佈局對照 |
| `gtxaspec/u-boot-ingenic` | https://github.com/gtxaspec/u-boot-ingenic | U‑Boot | — |
| `gtxaspec/wz_mini_hacks`（T31） | https://github.com/gtxaspec/wz_mini_hacks | T31 hack | — |
| `Lu-Fi/openimp` / `opensensor/openimp` wiki（開源媒體堆疊，涵蓋 T31） | https://github.com/Lu-Fi/openimp/wiki | 開源 media | [`CLOUDFREE_CAMERA_PLAN.md`](CLOUDFREE_CAMERA_PLAN.md) |
| GitHub `ingenic` topic（含「某廠商 Smart Doorbell IPC SDK」） | https://github.com/topics/ingenic | 索引 | — |

> thingino/OpenIPC 的 **UART 115200 serial console + U‑Boot 救援**慣例，與本 repo
> [`FIRMWARE_CODE_EXEC_RESEARCH.md`](FIRMWARE_CODE_EXEC_RESEARCH.md) §3.3 記的 `getty -L console 115200`
> 完全一致。**鐵則不變**：先能進 U‑Boot、確立救援能力，再寫任何東西進 flash
> （[`AGENT_HANDOFF.md`](AGENT_HANDOFF.md) §7 禁區）。

---

## 4. VStarcam CB71（成品機型）

| 資源 | 連結 | 類型 |
|---|---|---|
| VStarcam CB71 使用手冊（3MP、內建電池、AI 移動偵測、TF + 雲端、雙向語音） | https://manuals.plus/asin/B0D69CLJRF | 使用手冊 |
| CB71 電池相機實測/開箱（YouTube） | https://www.youtube.com/watch?v=U1uSboEpEdI · https://www.youtube.com/watch?v=SleYqpAaYsk · https://www.youtube.com/watch?v=ZEcPAPpn-TY | 影片 |

> **成品板原理圖/Gerber/BOM：查無公開。** CB71-V3 是封閉產品，板級佈線只能靠本 repo 的逆向
> （[`FIRMWARE_ANALYSIS.md`](FIRMWARE_ANALYSIS.md)、[`PROTOCOL.md`](PROTOCOL.md)、[`SECURITY_ANALYSIS.md`](SECURITY_ANALYSIS.md)）。
> §1/§2 的上游零件公開資料足以把供電、boot、SDIO 幾條線路對起來，但實際 net 以本機 bytes 為準。

---

## 5. 一句話總括

Hi3861L 與 T31Z 有官方 datasheet、模組原理圖與開源社群的板級逆向可用；CB71-V3 成品板本身沒有
公開原理圖，但它就是 VStarcam CB71 的硬體，上游零件的公開資料足以交叉驗證本 repo 的分析。
對「不開機」的救援，§3 的 thingino/OpenIPC U‑Boot 流程與 Ingenic USB Cloner 是現成的公開參考。

> 收錄原則：只放公開、可直連的來源；外部連結內容可能隨時間變動，引用時以擷取當下為準，
> 證據等級仍依 [`AGENT_HANDOFF.md`](AGENT_HANDOFF.md) §3。相關全文件索引見 [`FILE_INDEX.md`](FILE_INDEX.md)。
