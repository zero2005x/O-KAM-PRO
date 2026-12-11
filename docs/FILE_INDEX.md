# 專案檔案總索引（FILE INDEX）

> 本文件依研究階段整理 O-KAM-PRO 專案的所有產出檔案,包含來源、用途與關聯。
> 最後更新:2026-09-16(對應回合:SD 通道 4 回放驗證 → 事件片段重判 → Pi 維運
> → 工作區的洩漏識別碼遮蔽與重建倉庫)
> 2026-12-11 新增:[`EXTERNAL_REFERENCES.md`](EXTERNAL_REFERENCES.md)(Hi3861L / T31Z / CB71 外部公開參考索引)。
> ⚠️ 敏感資料一律不列出內容;位置僅供本地參考(見 §8 隱私注意)。

---

## 1. 研究文件(docs/,主索引)

| 檔案 | 內容 |
| --- | --- |
| `docs/FILE_INDEX.md` | 本索引 |
| `docs/HOW_IT_WAS_BUILT.md` | 專案總歷程:如何從零打造替換 App、雲端端點/金鑰取得法、直播/回放取得法、金鑰失效時的重跑程序 |
| `docs/PROTOCOL.md` | P2P CS2/PPPP 協定、命令格式(0x0A01 幀)、登入/直播/回放流程 |
| `docs/CGI_REFERENCE.md` | CGI 指令總表、`trans_cmd_string.cgi` 命令族、JNI 通道語義 |
| `docs/JNI_BINDINGS.md` | `com.vstarcam.JNIApi` 18 個方法的位元組級綁定規格 |
| `docs/FIRMWARE_UPDATE.md` | **韌體更新機制**:查版 API(實測)、下載、三種投送模式、替換 App 實作建議、字串偏移表 |
| `docs/FIRMWARE_ANALYSIS.md` | **韌體分析與偵測原理**:解包方法、SoC 架構(T31Z/GC2063)、人物/移動偵測原理、download.cgi 協議、AP 模式實測、未解之謎 |
| `docs/CLOUD_PHOTO_DOWNLOAD.md` | 雲端快照/影片下載流程(OSS 簽名等) |
| `docs/CLOUD_PHOTO_UI.md` | 雲端相簿 UI 設計 |
| `docs/DECODER_RECOVERY.md` | H.264/H.265 解碼器崩潰恢復 |
| `docs/DOCUMENTATION_REVIEW.md` | 官方文件審閱筆記 |
| `docs/PROJECT_STATUS.md` | 專案狀態追蹤 |
| `docs/SECURITY_ANALYSIS.md` | 安全性分析 |
| `docs/TEAMS_WEBCAM.md` | **Teams 攝影機可行性研究**:RTSP 實測(否)、主碼流規格(2K H.265 15fps)、自建橋接路徑與替代方案 |
| `docs/CREATIVE_IDEAS.md` | **創意發想清單**:LLM 應門、自架 AI 服務、okam-cli、通知機器人、NVR、直播、自架 OTA/韌體改裝、隱私審計等 10 項 |
| `docs/UI_REDESIGN.md` | UI 重設計 |
| `docs/MIGRATION_LINUX.md` | **Windows → Kali Linux 遷移紀錄**:搬移驗證(四層)、Windows 執行環境移除與 Linux 替換、權限還原/重建、符號連結驗證、裝置節點與已知限制 |
| `docs/FACE_WATCHLIST_FEASIBILITY.md` | **人臉名單監控可行性研究**:實測證據(雲端影像不可辨識)、三個硬限制、297 筆事件分析、實測延遲與小臉失效點、模型授權、法規查證、已定案設計 |
| `docs/POWERSHELL_TO_BASH.md` | **PowerShell → bash 腳本對照表**:9 個 `.ps1` + 1 個 `.bat` 的 Linux 對等版本與行為差異 |
| `docs/APP_SECURITY_REVIEW.md` | **Android App 資安稽核**:硬編碼機密、元件暴露面、網路設定、日誌泄露、建置設定；含 R8 啟用前後對比與建置驗證 |
| `docs/APP_SIGNING.md` | **App 簽章**:目前用 debug key 簽章的事實與風險、兩把 debug keystore 只有一把能用的陷阱、`sign-release.sh` 用法、keystore 取用順序、換正式金鑰的代價 |
| `docs/RECOGNITION_MEASUREMENT.md` | **辨識率量測**:已完成的比例掃描(0.5–5.0 m 命中率)、冒名者相似度間隙、量測方法與其樂觀偏誤，以及待執行的真人實測協定 |
| `docs/SD_CARD_RECOVERY_FEASIBILITY.md` | **SD 卡還原人臉樣本可行性量測**(2026-09-25):10,249 段 5 分鐘連續錄影、時鐘對位 +8 h 已驗證、整段下載成功率約 1/6；**結論為不適合用來建立名單**——抽樣約 2,250 幀只找到約 2 張未戴口罩 |
| `docs/ENROLLMENT_RUNBOOK.md` | **當場入庫操作說明**(2026-09-25):網頁建人 → 門鈴前 1 分鐘補實拍 → 驗證；相機休息、watcher 取捨、8443 是 POS 的陷阱與已知踩雷 |
| `docs/NONFAMILY_CORPUS_FAR.md` | **非家人素材庫與誤認率量測**(2026-09-29):SD 卡素材的正確用途是**已知非家人**的測試集;實測四種 embedding 路徑(重新偵測只覆蓋 21%、112×112 覆蓋 100%)、空名單拒絕報 FAR、不建議名單支撐不住的門檻 |
| `docs/P2P_SD_PLAYBACK.md` | **P2P SD 卡回放:通道 4 協定**(2026-09-15 實機驗證)。`streamid=17`→`streamid=4&download=1` 命令序與裸檔名、通道 4 封包框(原始 HEVC Annex-B)、`offset` 被忽略、每次回放後約 50 秒恢復、三次一次空回放、SD 卡 10,312 筆清單與 `_100`／`_010` 兩種片段 |
| `docs/EVENT_CLIP_INTEGRATION.md` | **事件片段重判:設計與實作**。觸發條件、`clip_requests` 佇列、worker 流程、盲窗估算(524 秒)、observe／live 模式與觀察期判準。程式已完成,尚未對真相機執行 |
| `docs/PI_OPERATIONS.md` | **Pi 維運紀錄**:journald 由 volatile 改為持久化、73 分鐘內 6 次重開機與 `Undervoltage detected!`、回放吞吐量衰減的重新判讀 |
| `docs/CLOUD_VIDEO_UCS_RESEARCH.md` | **雲端影片(UCS)研究與移植評估**(2026-09-15 結案):本帳號未開通雲端存儲(`isOpen:false`／`没开通云存储`),`/UCS/video/*` 不會被呼叫;已建置的客戶端程式保留待開通 |
| `docs/FIRMWARE_CODE_EXEC_RESEARCH.md` | **自有門鈴上執行任意程式碼的可行性**:原廠升級機制不驗映像檔簽章,四條存取路徑中三條已實證可達;2026-09-13 靜態分析完成,尚未對裝置寫入 |
| `docs/EXTERNAL_REFERENCES.md` | **外部公開參考索引(2026-12-11)**:Hi3861L / Ingenic T31Z / VStarcam CB71 三個主要硬體零件在公開區域的 datasheet、模組原理圖與開源韌體(thingino/OpenIPC)資源,各自對應到本 repo 既有逆向文件;僅上游零件公開資料,CB71-V3 成品板原理圖未公開 |
| `docs/SECRET_SCRUB_LOG.md` | **機密清除與倉庫重建紀錄(2026-09-25)**:逐值清單(哪個值、在哪、怎麼處置)、判定為非機密的理由、第三方公開程式碼的例外範圍、一致性驗證結果、以及重建的不可逆取捨 |
| `docs/CGI_DOCMD_ROOT_RCE.md` | **相機端 root 命令執行(2026-09-25 實機驗證)**:`trans_cmd_string.cgi?cmd=4000&command=1&docmd=` → `vfork`+`execlp` 的 `/bin/sh -c`（uid 0;精確機制見該文 §1註）;含 `cmd` 分派表（15 個分支）、`${IFS}` 空白陷阱、`telnetd -l /bin/sh -p 2000` 免登入 shell、`download.cgi` 任意讀檔（P2P 走 channel 6、實測 32 B;2026-09-25 更正了「只在 LAN/HTTP 有效」的舊結論）;側證 `/addfs` 不是分割區（rootfs 內沒有該目錄）、SD 卡其實**有**掛載於 `/mnt/sda0`、rootfs 為 initramfs(改動不持久) |
| `docs/ADB_ANDROID_OKAMPRO_REPORT_2026-08-29.md` | **8/29 官方 App ADB 基線報告**(2026-09-16 由根目錄移入):裝置、權限、記憶體與 logcat 基線 |
| `docs/windows-venv-packages.txt` | 遷移前 Windows `.venv-frida` 的 51 個套件清單(含平台專屬 `mitmproxy-windows`、`pydivert`) |
| `docs/linux-venv-packages.txt` | 遷移後 Linux `.venv-frida` 的 48 個套件清單(`pip freeze` 輸出) |

---

## 2.1 裝置端產物(research/device-artifacts/,不進版控)

2026-09-25 位置收納時自**專案根目錄**移入。它們是「針對某台裝置的部署產物」,
不是專案層級檔案,但也不屬於已封存的韌體分析:

| 檔案 | 大小 | 說明 |
| --- | --- | --- |
| `frida-server-17.17.0-android-arm64` | 52 MB | 手機端 frida-server(第三方預編譯) |
| `apatch_patched_11224_0.13.3_uyhc.img` | 129 MB | APatch 修補映像 |

`.gitignore` 以 `research/device-artifacts/` 排除整個目錄,同時保留裸名
`frida-server-*` 與 `apatch_patched_*.img`,因此有人把它們放回根目錄時仍會被忽略。

## 2.2 韌體檔案(research/firmware/)

| 檔案 | 大小 | 說明 |
| --- | --- | --- |
| `firmware_48.101.170.15.bin` | 7.66 MB | 官方韌體(從 doraemon.eye4cloud.com 下載,MD5 驗證) |
| `kernel_decomp.bin` | 5.33 MB | LZO 解壓後的 vmlinux(MIPS ELF,Linux-3.10.14-Archon) |
| `rootfs_decomp.bin` | 9.59 MB | LZO 解壓後的 cpio 封存 |
| `rootfs_extract/` | — | **完整解包的 rootfs**(88 個一般檔案、169 個符號連結:encoder 主程式、AI 函式庫、啟動腳本) |
| `rootfs_extract/enc_strings.txt` | — | encoder 二進位字串清單(所有分析的字串證據來源) |
| `live/` | — | 實機下載輸出(`mls_test.wav` = download.cgi 的 20B ack 樣本) |

### 2.1 解包/探針工具(同目錄)

| 檔案 | 說明 |
| --- | --- |
| `lzo_decomp.py` | **vendor-lzop 解壓器**(ctypes 呼叫 liblzo2;處理 BE usize、無對齊、剝離 magic 的變體) |
| `live_probe.py` | **純 Python 實機 P2P 探針**:喚醒→目錄解析→直連(prefer_relay=False)→登入→CGI→0x55BB/0x55AA 串流重組 |
| `apmode_extract.sh` | AP 模式抓取腳本 v0(首版,SSID 假設錯誤) |
| `ap_grab.sh` | AP 抓取 v1(連接+多路徑探測) |
| `ap_grab2.sh` | AP 抓取 v2(Basic auth 靜態抓檔+download.cgi+還原) |
| `ap_grab3.sh` | **AP 抓取 v3(最終版)**:webroot 探測+get_log/get_status+透傳探測+還原(set_users/set_wifi) |
| `getpsk.sh` | 從手機 WifiConfigStore.xml 提取 <WIFI_SSID> 密碼的小工具(只印長度) |
| `restore_rootfs_modes.py` | **cpio 權限還原器**:解析 newc 封存(`rootfs_decomp.bin`)的 `st_mode`,還原 `rootfs_extract/` 的原廠權限。冪等,重跑回報 0 變更 |
| `verify_rootfs_symlinks.py` | **符號連結驗證器**:將 169 個連結逐項比對 cpio,分類為 `ok`／`absolute`(分割區外)／`dangling`(原廠即缺);`--markdown` 輸出完整報告 |

> 這兩個工具是 2026-09-11 環境遷移時新增的,用來把「權限攤平」與「連結損壞」
> 兩個現象從猜測提升為可驗證的結論。詳見 [遷移紀錄](MIGRATION_LINUX.md)。

---

## 3. 研究證據與分析產物(research/analysis/)

| 檔案/目錄 | 說明 |
| --- | --- |
| `dart/` | **官方 App 的 Dart AOT 分析產物**:`libapp.so`(54.8MB)、`cgi_commands.txt`(300 條 CGI)、`strings_dump.txt`(字串偏移表) |
| `sdk_docs/` | **廠商官方 SDK 文件**(自 FlutterAppSDK.zip 解出,PDF→TXT):C 系列 CGI 手冊 v12、CGI Documentation、功能指令文檔、app_p2p_api.dart |
| `FlutterAppSDK.zip` | 廠商公開 Flutter SDK(含 iOS/Android 庫與文件) |
| `decompiled/jadx/` | APK 的 JADX 反編譯(com.vstarcam 為 JNI 綁定來源) |
| `apk/original/` | 原始 APK |
| `dio_cache/` | 官方 App 的 Dio HTTP 快取(登入/裝置列表實際回應,UID 已注意遮蔽) |
| `intercept/` | MITM 會話記錄(官方 App 的 cgi.log/http log) |
| `*.pcap`(cloud_cap*.pcap、ev.pcap、s2.pcap、sni.pcap) | 雲端流量抓包 |
| `*.png` | 各階段測試截圖(UI 驗證用) |
| `lan_http_probe_log.txt` | LAN HTTP 探測記錄(相機 <CAMERA_IP>、port 81 關閉等) |
| `main_control_center_log.txt` | 控制中心測試日誌 |
| `mode_4120_playback_log.txt` | 回放命令 4120 掃描記錄 |
| `p2p_session_log.txt` | P2P 會話記錄(含 get_status 鍵清單) |
| `sd_offset_download_log.txt` | SD 偏移下載實驗 |
| `stepped_download_log.txt` | 步進下載實驗 |
| `phase2_*.txt` | 對講/回放階段測試 |
| `build_test_download.*` / `phone_download.mp4` | 下載測試輸出 |
| `decoder-crash/` | 解碼器崩潰樣本 |
| `native/` | 原生庫分析產物 |
| `.okam_test_creds.json` | **測試憑證(gitignored,勿洩漏)** |
| `c8750f0d.0` | mitmproxy CA 憑證 |

---

## 4. 敏感資料(research/private/,gitignored)

| 檔案 | 說明 |
| --- | --- |
| `DioCache.db` | 官方 App 的資料庫(含裝置/帳號資料) |
| `okam_preferences.xml` | 官方 App 偏好設定 |

> ⚠️ 這些檔案含真實憑證/識別碼,絕對不可提交或對外公開。

---

## 5. 參考資料(research/reference/、research/ingenic-t31-sdk/)

| 路徑 | 說明 |
| --- | --- |
| `research/reference/okam-ha-native/` | 開源 Home Assistant 橋接器(**純 Python CS2 客戶端 cs2.py、wakeup.py 的來源**;遵守其 CLAUDE.md 規範,未修改) |
| `research/ingenic-t31-sdk/` | 君正 T31 SDK(sparse clone):imp_ivs 移動偵測頭檔、IVS 範例、T31ZX 資料手冊 |

---

## 5.4 雲端端點檢查(tools/)

| 檔案 | 說明 |
| --- | --- |
| `check_cloud_endpoints.py` | **檢查我方 App 依賴的雲端端點是否還活著**。無帳號時走 reachability 模式:以無效輸入探測,再用「亂打路徑」的對照組判讀。原廠改版後、或登入開始失敗時先跑這支 |
| `okam_cloud_photos.py` | 雲端快照下載器(完整登入流程的參考實作) |
| `okam_cloud_events_all.py` | **雲端事件全日期批次下載器**。自動列出有事件的日期、續傳冪等、先讀 `Expires` 跳過已過期簽名;單一 session + 序列請求 + 退避。實測 31 天 1528 筆中成功 1505 張(見 `docs/CLOUD_PHOTO_DOWNLOAD.md` §9) |
| `okam_face_cluster.py` | **雲端事件照片的人物分群**。沿用 okam-watch 的偵測／品質閘門／SFace 特徵,以 cosine 凝聚式分群;輸出匿名 person_XX 資料夾、聯絡表與門檻掃描。實測 1505 張(640×360)僅 5.8%(嚴格)~9.5%(放寬)可歸類,限制與法律分析見 `docs/FACE_CLUSTERING_CLOUD_PHOTOS.md` |
| `okam_creds.py` | **共用憑證載入器**。帳密／裝置 UID／`client_uuid`／探測 token 一律由此讀取,優先序為傳入值 > 環境變數 `OKAM_*` > 設定檔(預設 `research/private/okam_cloud_photos.conf`)。所有 `_test_*.py` 等臨時腳本已改用本模組,原始碼不再含明文憑證 |
| `okam-root` | **相機 root 命令執行(2026-09-25)**。`exec`／`run`(取回輸出)／`read`(任意讀檔)／`shell [port]`(起 `telnetd -l /bin/sh`,預設 2000)／`exec-file`。自動把空白轉成 `${IFS}`(原始空白會被相機的 CGI 請求列截斷)。只用 P2P 憑證,不燒錄。原理與證據見 `docs/CGI_DOCMD_ROOT_RCE.md` |

---

## 5.5 終端機工具(tools/okam-cli/)

| 檔案 | 說明 |
| --- | --- |
| `okam` | **單檔 CLI**:wake/status/cgi/snapshot/live(錄 MP4)/listen/talk/firmware/download,基於純 Python P2P 客戶端 |
| `README.md` | 用法與限制 |

### 5.5b 通知機器人(tools/okam-bot/)

| 檔案 | 說明 |
| --- | --- |
| `okam-bot` | **事件通知機器人**:輪詢 alarm_status/警報日誌→快照→ntfy/Telegram/Discord 推播(媒體保活+斷線重連);ntfy 端到端實測通過 |
| `bot.json` | 設定範例 |

### 5.5c LLM 應門助理(tools/okam-doorbell/)

| 檔案 | 說明 |
| --- | --- |
| `okam-doorbell` | **LLM 應門**:事件→快照→視覺 LLM(openai_compat/ollama/mock)→TTS(windows System.Speech/openai/espeak)→門鈴喇叭播放→ntfy/Telegram 推播 |
| `doorbell.json` | 設定範例 |
| `README.md` | 用法與限制(保活 4.5 分鐘實測) |

### 5.5d 人臉名單監控(tools/okam-watch/)

| 檔案 | 說明 |
| --- | --- |
| `okam-watch` | **主程式**:名單人員辨識、非允許時段告警、分級通知與本地 Web UI |
| `okam-sdclip` | **SD 片段 CLI**:`list`(列錄影)／`get`(存成 MP4)／`analyse`(回放後多幀辨識並回報最佳單幀結果),走通道 4 協定 |
| `okam-clipworker` | **事件片段重判服務**:`run`(`--once`／`--observe`／`--no-notify`)與 `summary --days N [--json]`;由 systemd 單元 `okam-clipworker.service` 常駐,預設 observe 模式 |
| `lib/sdclip.py` | 通道 4 回放實作:命令序、封包框重組、截斷尾包處理、`grab_frames` 解碼 |
| `lib/clipfetch.py` | 連線與取得:喚醒後才連、空白回放重試、每次嘗試各自開 session、之間約 50 秒恢復 |
| `lib/clipjudge.py` | 多幀判定:逐幀偵測／品質閘門／比對後融合,並同時回報最佳單幀結果 |
| `lib/clipworker.py` | 佇列消費、盲窗(`blind_until` 公告與清除)、observe／live 寫入、補償性清單與觀察期報告 |
| `tests/test_clip_recheck.py` | 片段重判的 136 項檢查(欄位遷移、佇列競爭、速率限制、observe／live 寫入、盲窗) |
| `sd-list` | **SD 全頁清單**:逐頁走訪並重試空白頁,記錄哪些頁失敗,讓「卡上沒東西」與「讀不到」可區分 |
| `sd-scan` / `sd-pilot` | SD 片段掃描與先導流程 |
| `sd-fetch` | **整段下載**:一段一連線、`--budget 900`,並以**解碼後的時間跨度**驗證完整性(位元數與 `nb_frames` 都會騙人) |
| `sd-harvest` | 對已下載片段抽幀、偵測、裁切並記錄量測值。**不保留 embedding**,因此無法做門檻數學 |
| `clipharvest` | **非家人素材庫**(2026-09-29):抽幀→偵測→裁切→**算 embedding 並落地**至 `state/nonfamily/`。與名單分離,永不入庫;實測重新偵測存檔裁切只覆蓋 21%,故改用 112×112 + `embed_aligned`(覆蓋 100%) |
| `corpus-far` | **誤認率量測**(2026-09-29):對 `state/gallery/` 比對素材庫,輸出 FAR、門檻掃描、建議操作點。空名單時**拒絕報 FAR**;不建議名單支撐不住的門檻 |
| `sd-campaign` | **間隔驅動抓取**(2026-09-29):每次只做**一次**嘗試,失敗即退避(900→1500 s)。實測失敗嘗試成本 129 s、回放後恢復期 15–25 分鐘,故「重試到成功」的迴圈本身是問題;進度記錄於 `state/sd_campaign.json` |
| `sd-plan` | **選段**(2026-09-29):從 `sd-list` 的清單選出要抓的片段並寫出 campaign 佇列。以**天**為稀缺資源(第一版貪婪選法在 4 天內選了 14 段,等於把同一批常客當成族群),每天至多一段、最舊優先、偏好 3–8 MB 帶 |

---

## 6. 替換 App 程式碼(android-project/)

### 6.1 本回合新增/修改(2026-09-13 → 09-16:Linux 建置、SD 通道 4 回放、事件片段重判)

| 檔案 | 變更 |
| --- | --- |
| `app/src/main/java/com/okampro/replace/p2p/P2PClient.kt` | **修改**:`CHANNEL_DOWNLOAD = CHANNEL_SD_REPLAY(4)`,下載路徑改走通道 4;即時開始前先送 `livestream.cgi?streamid=17&` 釋放回放脈絡、`fullClose` 亦釋放;`client_read` 回 0(讀取成功但沒有資料)不再視為致命;reader 結束時清除 running 旗標 |
| `.../sdcard/SdMediaRepository.kt` | **修改**:`download=1` 命令以裸檔名重建;`queryAllPaged()` 逐頁列舉(舊版只讀 `PageIndex=0`);`startPlayback()` 與下載共用同一條路徑 |
| `.../media/VideoFrameAssembler.kt`、`.../media/VideoFrame.kt` | **修改**:通道 4 的零長度 metadata 封包跳過、截斷尾包視為串流結束;編碼由 Annex-B 內容判定(HEVC 為預設),不再依 record-index 位元組 |
| `.../sdcard/SdClipDownloader.kt` | **修改**:burst 迴圈以 `consumeEndOfStream()` 收尾;offset 步進降為 legacy fallback |
| `.../PlaybackActivity.kt`、`.../sdcard/ClipPlaybackMonitor.kt` | **修改/新增**:播放結束判定(串流結束訊號優先於時間預算),修掉「播完停在最後一格、看起來像卡住」 |
| `.../CloudVideoPlayerActivity.kt`、`.../cloud/CloudPlaybackDiagnostics.kt`、`.../media/H264SurfaceDecoder.kt`、`.../cloud/CloudFrameExtractor.kt` | **新增/修改**:雲端影片播放;失敗區分為「取回」或「解碼」階段,診斷邏輯抽離 Activity 以便在 JVM 測試 |
| `.../prefs/AppPreferences.kt`、`MainActivity.kt`、`AppSession.kt`、`DeviceSettingsActivity.kt`、`DeviceListActivity.kt` | **新增/修改**:「啟動即開即時畫面」偏好設定;相機 UID／顯示名稱由 `AppSession` 保存,憑證不再隨 intent extras 傳遞 |
| `app/src/test/.../{media/VideoFrameAssemblerChannelTest,p2p/P2PClientLiveChannelTest,prefs/AppPreferencesTest,cloud/CloudPlaybackDiagnosticsTest,sdcard/ClipPlaybackMonitorTest}.kt` | **新增**:純邏輯單元測試,2026-09-15 23:57 共 37 項全數通過(`app/build/test-results/`) |
| `app/src/test/.../{media/AudioBurstDedupTest,media/SdAudioTest,media/ReplayCodecDetectionTest,sdcard/SdCardViewTest,sdcard/SdPagingTest,sdcard/SdReplayRetryTest}.kt` | **新增(09-19→09-20)**:音訊重複抑制、AAC 軌道標頭、回放編碼判型、分頁列舉、日期選擇、空回放重試。**最新一次 `:app:testDebugUnitTest` 為 11 個類別、99 項全數通過、0 失敗(2026-09-20 12:23)** |
| `app/src/debug/{AndroidManifest.xml,java/.../FwProbeActivity.kt}` | **修改**:headless CGI 探針移出 main 來源集,只在 debug 建置 exported(先前 exported 進正式建置,等於讓任何已安裝 App 驅動相機) |
| `android-project/sign-release.sh`、`app/src/main/res/**`(CloudIris 圖示)、`android-project/tools/make-legacy-icons.py` | **新增/修改**:Linux 簽章腳本;API 24/25 啟動圖示修正(驗證見 `docs/APP_SECURITY_REVIEW.md` §1.6.1) |
| `app/build/outputs/apk/debug/app-debug.apk` | **建置產物(未追蹤)**:**目前這一份是 2026-09-20 12:23 產出**(含 09-19/09-20 的 SD 畫面、session 重開、音軌修正)。歷史註記:09-16 當時這一份是 09-14 19:56 的舊建置,09-15 的原始碼修正不在裡面,而 `auto-deploy.sh`／`run-*.sh` 安裝的就是它——「安裝路徑固定、產物會被後續建置覆寫」這個陷阱本身沒變,見 `docs/PROJECT_STATUS.md`「手機上的建置現在是哪一個」 |
| `app/build/outputs/apk/release/app-release-unsigned.apk`／`app-release-signed.apk` | **建置產物(未追蹤)**:09-15 23:57 產出、09-16 00:04 簽章(含 09-15 修正);**目前磁碟上是 2026-09-20 12:35 重新產出與簽章的版本** |

### 6.2 既有核心模組(參考)

| 路徑 | 說明 |
| --- | --- |
| `.../com/vstarcam/JNIApi.java`、`AppCrypto.java`、`app_p2p_api/*` | 位元組級 JNI 綁定 |
| `.../replace/p2p/P2PClient.kt` | P2P 會話包裝(queryCgi/通道管理/retain) |
| `.../replace/cloud/Eye4Api.kt`、`P2PDirectory.kt`、`WakeClient.kt` | 雲端 API 與喚醒 |
| `.../replace/media/` | H.264/H.265 解碼、幀組裝、MP4 封裝 |
| `.../replace/sdcard/SdMediaRepository.kt` | SD 索引/回放/下載 |
| `.../replace/audio/AudioEngine.kt`、`G711.kt` | 雙向語音 |
| `app/src/main/cpp/read_glue.c`、`CMakeLists.txt` | NDK glue(client_read 導出) |
| `app/src/main/jniLibs/arm64-v8a/` | 原生庫(libOKSMARTPPCS.so 等) |
| `build-mvp.bat`、`auto-deploy.bat`、`run-live-test.sh`、`setup-wireless.sh`、`verify-app.sh` | 建置/部署/測試腳本 |

---

## 7. 研究階段對照(對話 → 檔案)

| 階段 | 主要產出 |
| --- | --- |
| ① 韌體更新機制 | `docs/FIRMWARE_UPDATE.md`、`research/firmware/firmware_48.101.170.15.bin` |
| ② 韌體解包 | `lzo_decomp.py`、`kernel_decomp.bin`、`rootfs_decomp.bin`、`rootfs_extract/` |
| ③ 偵測原理 | `docs/FIRMWARE_ANALYSIS.md` §1-5、`enc_strings.txt`、jzdl 符號清單 |
| ④ 實機 P2P 檔案讀取 | `live_probe.py`、`FwProbeActivity.kt`(現位於 debug 來源集)、download.cgi 協議(§6.1) |
| ⑤ AP 模式擷取 | `ap_grab3.sh`、`getpsk.sh`、AP 實測記錄(§6.3) |
| ⑥ App 修復 | `MainActivity.kt`(探活重連)、當時部署的 app-debug.apk |
| ⑦ SD 通道 4 回放與事件片段重判 | `docs/P2P_SD_PLAYBACK.md`、`tools/okam-watch/lib/sdclip.py`、`okam-sdclip`、`docs/EVENT_CLIP_INTEGRATION.md`、`lib/clipworker.py`、`okam-clipworker`、`docs/PI_OPERATIONS.md` |

---

## 8. 隱私注意

- **永不輸出/提交**:相機 UID(`AAC1…`)、傳輸 UID(`VSTK…`)、P2P 密碼、Wi-Fi
  密碼、雲端 token、APatch SuperKey。文件中一律遮蔽(`AAC1-****` 形式)。
- 敏感檔案位置:`research/analysis/.okam_test_creds.json`、
  `research/private/`(均應在 .gitignore 中)。
- 官方 SDK 公開常數(喚醒 AccessKey/SecretKey)屬公開資訊,但文件仍遮蔽處理。

### 8.1 2026-09-16 洩漏識別碼全面遮蔽(重建倉庫之前)

事後稽核發現真實識別碼不只存在於 git 歷史,也仍留在工作區檔案裡。**清歷史不會
清檔案**,所以 2026-09-16 先就地遮蔽工作區,再重建倉庫。已遮蔽的類別:

| 類別 | 佔位符 |
| --- | --- |
| 相機 UID(`did`) | `<CAMERA_UID>` |
| 雲端帳號 uid／admin_uid | `<ACCOUNT_UID>`／`<ADMIN_UID>` |
| 雲端 owner(mongo id) | `<OWNER_ID>` |
| 裝置暱稱 | `<DEVICE_NAME>` |
| 手機 adb 序號／AR 眼鏡序號 | `<SERIAL>`／`<GLASSES_SERIAL>` |
| 區網 IP(相機/AP/手機/Pi/Tailscale/閘道/校園) | `<CAMERA_IP>`、`<CAMERA_AP_IP>`、`<PHONE_IP>`、`<PI_IP>`、`<PI_TAILSCALE_IP>`、`<KALI_TAILSCALE_IP>`、`<GATEWAY_IP>`、`<CAMPUS_IP>` |
| 相機 Wi-Fi MAC | `<CAMERA_MAC>` |
| 家用 Wi-Fi SSID／相機 AP SSID | `<WIFI_SSID>`／`@MC-<UID_PREFIX_7>` |
| 原廠預設／AP 帳密 | `<VENDOR_DEFAULT_PW>`、`<VENDOR_AP_PW>`、`<AP_SSID>` |
| 攔截到的雲端 session token(`authkey`/`token`) | `<SESSION_TOKEN>` |

同一個識別碼在所有檔案使用同一個佔位符,交叉參照仍然讀得通。`research/firmware/`
的探針腳本改用變數或引號包住佔位符,`bash -n` 仍全數通過。

> ✅ **2026-09-16 已完成:pre-commit 檢查已加入。** 原本的待辦是對的——遮蔽是一次性
> 的人工動作,沒有東西阻止下一個人在文件、測試 fixture 或 `config.example.json` 裡再
> 貼一次真值。現在 `hooks/pre-commit` 會在提交前掃描**已進索引的內容**,由
> `tools/secret-scan/okam-secret-scan.py` 判定;安裝一行:
> `git config core.hooksPath hooks`(或執行 `hooks/install.sh`,後者會一併確認掛鉤可
> 執行並跑自我測試——git 對不可執行的掛鉤只印一行 hint 就照常提交)。
> 命中時只印**檔名、行號與類別**,不印出比對到的值。涵蓋類別、誤判排除、自我測試與
> 繞過方式見 `tools/secret-scan/README.md`。
>
> 與原提要的一處差異:提要中的「15+ 字元裝置序號樣式」沒有實作成純形狀規則。實測
> 「12+ 大寫英數」這個形狀在大寫 MD5、大寫 SHA-256、base32 TOTP 秘密、SVG 路徑資料、
> ScienceDirect PII 與政府網站路徑片段上全部誤判,十次命中沒有一個是序號,因此改為
> 只認上下文(`serial=`／`ANDROID_SERIAL=`／`adb -s`)。代價是散文裡的裸序號不會被抓
> 到,已記在該工具的 README。

### 8.2 `secret-scan` 對「第三方公開程式碼」的處置(2026-09-25)

2026-09-25 重建倉庫時,有五類參考資料首次納入版控
(`research/reference/`、`research/lrfr-notes/`、`research/tw-privacy/`、
`adb-snapshot-*/`、`design/cloudiris/`)。其中**別人已公開發布的程式碼**
會觸發本專案的機密規則,但改寫它們是錯的:

| 路徑 | 規則 | 為什麼不遮 |
| --- | --- | --- |
| `research/reference/okam-ha-native/**`（87 檔） | `lan-ip`、`cloud-session-credential`、`password-literal` | 上游公開 repo（https://github.com/oleandor/okam-ha-native）的單元測試 fixture 與 `pwd=888888`（原廠 CGI 公開預設值）。改寫會使本目錄與 upstream 不一致,也使 §5「遵守其 CLAUDE.md 規範,未修改」失效 |
| `research/lrfr-notes/survface.html` | `lan-ip` | 公開論文（QMUL-SurvFace, arXiv 1804.09691）引用的實驗室網段 |

**這 88 個檔案的例外宣告在 `tools/secret-scan/okam-secret-allowlist.json`**
(以 `(檔案, 規則)` 為粒度、附理由、隨 repo 版控)。機制、緊急通道與稽核的
**權威說明在 [secret-scan README](../tools/secret-scan/README.md)**,本節不重述。

**2026-09-25 另修正掃描器本身的一個盲區**:`ANGLE_PLACEHOLDER` 原本會把
`<!-- ... -->` 等 HTML/XML 標記當成佔位符,而遮蔽是「整行跳過」,所以一行
`<!-- the camera is AAC1.... -->` 會被漏檢。已收緊為「`<` 後須為字母/底線/中日韓
字元」,並補上回歸 fixture(`camera-uid.comment`)與誤判守衛(`comments.md`),
self-test 21 → 23 項。

**我們自己的檔案必須維持 0 命中**。2026-09-25 重建時已逐一確認:
排除上述 88 檔後,其餘 554 檔掃描結果為 clean;過程中實際修掉的是
`adb-snapshot-*/` 裡手機自己的區網 IP、MAC、電信配發位址與雲端帳號 uid。

---

## 9. 未竟事項(供後續)

1. `/addfs` 位元組(模型檔 personDet.param/.bin + AI 函式庫實體):mtdparts 無
   addfs 分割區,疑為 SD 卡掛載點或執行期組裝目錄 → 試插 SD 卡觀察;
2. 透傳 2135(舊版「文件下載地址封裝成 json」)參數探測;
3. 透傳 2201(人臉)120B 回應深挖;
4. download.cgi 串流缺陷(session 表 0x93C550 綁定路徑)的完整逆向;
5. `.bin` 尾段 524KB 加密區(tag 金鑰)解密;
6. 事件片段重判尚未對真相機執行:先以 observe 模式量測事件↔片段的對應性
   (`clip_delay_s` 分布、`no_clip` 佔比、多幀與即時判定差異),再決定是否切到 live;
7. Pi 電源更換後重測 SD 回放吞吐量——舊數據跨了重開機,不能歸因給相機
   (見 `docs/PI_OPERATIONS.md`);
8. ~~列舉頁數的兩端不一致:`tools/okam-watch/lib/sdclip.py` 依公告的 `PageCount`
   走完所有頁,Android 的 `queryAllPaged()` 固定上限 51 頁(`idx 0..50`);同一張卡
   公告 52 頁,最舊一頁(實測為部分頁)可能永遠讀不到。待確認並對齊。~~
   **2026-09-16 已對齊。** Android 的 `queryAllPaged()` 改為解析回應公告的
   `PageCount`,走完剛好那麼多頁(與 `sdclip.py` 相同);`PageCount` 缺漏或為 0 時,
   改用 `RecordCount`／`PageSize` 推算,兩者都沒有時才退回「短頁即末頁」的舊規則。
   `SdPaging.MAX_LISTING_PAGES`(200,約為本卡 52 頁的四倍)只是防畸形或惡意回應的
   上界,觸及時會警告並把結果標為不完整,不會靜默截斷。純邏輯測試 15 項見
   `android-project/app/src/test/java/com/okampro/replace/sdcard/SdPagingTest.kt`。
   此修正經編譯與單元測試驗證,**未對相機實測**。

### 8.3 執行期狀態檔已移出版控(2026-09-25)

位置收納時掃描了所有被追蹤的「執行期狀態／快取／暫存」檔,只找到兩個候選,
其中一個判定為證據、予以保留:

| 檔案 | 判定 |
| --- | --- |
| `:memory:.ses`(根目錄) | **移出版控**。2026-09-13 由「把 SQLite 的 `:memory:` DSN 當成檔名」的工具寫出,內容只有毫秒時間戳與一個 session UUID,無可保留資訊。檔案留在磁碟,`.gitignore` 以 `:memory:.ses` 與 `*.ses` 排除。附帶理由:以冒號開頭的檔名會被 git 當成 pathspec magic,重建歷史時就因此讓 `git add` 失敗過一次。 |
| `research/firmware/phase2/observed_request.log` | **保留追蹤**。它是刻意的擷取證據——`FIRMWARE_CODE_EXEC_RESEARCH.md` §3 引用它證明「指令送出後 4 秒,相機主動連上我們的探測伺服器」,且內容已用 `<CAMERA_IP>`／`<PI_IP>` 遮蔽。log 不等於垃圾:判準是「它是否為某個結論的唯一證據」。 |

### 8.4 vendored 第三方 repo 的 `.github/` 已排除(2026-09-25)

`research/reference/okam-ha-native/.github/workflows/`(2 個 workflow 檔)在
2026-09-25 重建時隨 vendored 內容一起納入。它是**上游 repo 的 CI 設定**,留在
本專案會讓 GitHub 把這個 repo 當成有自己的 Actions——而本專案**沒有** CI。
因此該目錄已移出(內容保留在 `research/private/vendored-had-github/`,不進版控),
`FILE_INDEX` 在此記錄這個決定,而非靜默消失。

> 舊歷史已移到 `.git-pre-scrub-backup/`(未追蹤、已列入 `.gitignore`),確認新庫
> 無誤後可直接刪除。**2026-09-25 已刪除**,內容保留在 `git-history-backup-2026-09-25.tar.gz`。
