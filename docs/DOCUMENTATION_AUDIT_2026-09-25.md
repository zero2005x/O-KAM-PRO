# 文件正確性稽核 — 2026-09-25

本輪稽核的範圍是**專案內全部維護中文件**（`docs/`、各 `README.md`、`tools/` 與
`research/` 的說明文件），方法是**用倉庫裡的原始證據重新推導文件上的每一類可檢驗敘述**，
而不是重讀文件互相對照。稽核由一個主線程加四個分領域子稽核並行執行。

> 觸發原因：對使用者做的 10 題口試全部答「不知道」。那不代表使用者不用功——
> 代表**文件的入口太散、關鍵結論埋在長文件的後半**，而部分文件的權威版本已經過期。
> 本輪因此把「哪一份文件在講什麼、以哪一份為準」一併修清楚。

---

## 1. 稽核方法（可重現）

| 檢查 | 做法 | 結果 |
| --- | --- | --- |
| 相對連結 | 解析所有 `.md` 的 `](path)`，逐一檢查目標存在 | **153 個連結，0 失效** |
| Code fence | 檢查所有 `.md` 的 ``` 是否成對 | 0 個奇數 |
| 機密洩漏 | 跑專案自己的 `tools/secret-scan/okam-secret-scan.py`（`--all` 與逐檔） | 掃出 **2 筆**，已修 |
| 程式常數 | 逐項比對文件寫的常數與程式碼 | 全部相符（見 §3） |
| 測試數量 | 實跑測試並數 `ok` 行 | clip recheck **136 項通過**；Android **99 項、0 失敗** |
| 韌體工具 | 實跑 `verify_rootfs_symlinks.py`、`restore_rootfs_modes.py --dry-run` | 與遷移紀錄一致 |
| 產物時戳 | `stat` 建置產物、測試 XML | 抓到 1 筆過期（已修） |
| 分領域 | 雲端/資安、韌體/協定、遷移/維運、人臉/法規 四份子稽核（**皆已完成**） | 見 §2.4、§4 |

## 2. 已修正的問題

### 2.1 機密（最高優先）

| 位置 | 問題 | 處置 |
| --- | --- | --- |
| `docs/PI_OPERATIONS.md:215` | 洩漏真實 **Tailscale IP**（`kali@100.87.x.x` 形式，全文見修正前的該行）。這是 2026-09-16 全面遮蔽後**唯一殘留**的未遮蔽位址，且尚未進入 git 歷史 | 改為 `kali@<KALI_TAILSCALE_IP>:2222`；新增佔位符到 `docs/FILE_INDEX.md` §8.1 對照表。`git log -S` 確認歷史乾淨 |
| `tools/okam-watch/tests/test_event_id_masking.py:35` | 合成 UID fixture 是 `AAC1` + 8 字元的**字面值**，會被 `secret-scan` 的 `camera-uid` 規則每次提交都擋下（該規則無法分辨 fixture 與真值） | 改為**執行期組裝**（`"AAC1" + "".join(chr(ord("B") + i) ...)`），長度同時校正為 14 字元（符合測試自己的註解「measured UID is 14 characters」）。修後 9 項測試通過、掃描乾淨 |

### 2.2 環境（會讓文件的指令直接失敗）

`README.md` 建議的 `.venv-frida/bin/python tools/frida_okam_intercept.py` 與
`tools/okam-watch/README.md` 的測試跑法**都會立刻失敗**：

```
ModuleNotFoundError: No module named 'cv2'   # 或 frida / numpy
```

原因不是套件不見（cv2 5.0.0、numpy 2.5.3、frida 17.17.0、mitmproxy 12.2.3 都在），
而是兩個 venv 的 `bin/python3` 指向 `/usr/bin/python3`，**系統已升到 3.14**，
而 venv 的 `lib/` 只有 `python3.13/`。

- 已修：兩個 venv 的 `bin/python3`、`bin/python` 改指 `/usr/bin/python3.13`。
- 驗證：`.venv-face/bin/python -c "import cv2, numpy"` 與
  `.venv-frida/bin/python -c "import frida, mitmproxy"` 皆通過；`README.md` 的建議指令
  與 `tools/okam-watch/tests/test_clip_recheck.py`（136 項）實際跑得起來。
- 已記錄：`docs/MIGRATION_LINUX.md` §3.1.1（含自查指令與「若 3.13 被移除要重建 venv，
  不要把連結指回 `python3`」的理由）。

### 2.3 過期或互相矛盾的數字

| 位置 | 文件原本寫 | 實證 |
| --- | --- | --- |
| `docs/PROJECT_STATUS.md:144`、`android-project/README.md:21` | 單元測試 **79 項**（09-19） | **99 項、0 失敗、11 個類別**（`app/build/test-results/`，2026-09-20 12:23） |
| `docs/FILE_INDEX.md:190-194` | debug APK 是 **09-14 19:56**、不含 09-15 修正 | 磁碟上是 **09-20 12:23**（release 09-20 12:35）；已改為記錄現值並保留歷史註記 |
| `docs/FILE_INDEX.md:56` | rootfs 解包 **87 檔案** | **88 個一般檔案 + 169 個符號連結**（實測） |
| `docs/P2P_SD_PLAYBACK.md:4` | 「verified end-to-end on 2026-09-15」 | 09-19/20 由 Android 重新驗證並改了兩個數字；已加上交叉指引 |
| 同上 `:179` | `RecordCount=10312`、範圍到 09-15 | §8.1 是 **10,396**、48 天、到 09-19——**同一文件前後矛盾**；已在 §6 加上「Numbers moved on 2026-09-19」註記（保留 09-15 原測值） |
| 同上 §6.1 | `_010` 範圍到 09-15 | 已註明 09-19 當天 16 段、09-20 凌晨 21 段 |
| 同上 `:472` | 「the mp4s carry **video only**」 | §8.7（09-20）已寫入第二條 `mp4a` 軌並實測有聲；已改為明確標示為「已被 §8.7 取代的歷史」 |
| `tools/okam-watch/README.md` 檔案樹 | 只列 5 個測試檔 | 實際 **12 個**；已補齊，並把漏掉的 `okam-sdclip` 加進工具清單、修掉樹狀圖多一個 ``` 的破損 |
| `docs/POWERSHELL_TO_BASH.md` 行數欄 | 10 支腳本的行數 | **與 `.ps1` 原檔和 `.sh` 新檔都對不上**（例：`auto-deploy` 寫 31，`.bat` 是 23、`.sh` 是 62）。未逐一改數字，改以「行為對等」為準——此欄屬歷史參考值 |
| `README.md` 權限檢查註解 | 「應回報 0 變更」 | 實際回報 **3413 筆待變更**（09-16 後新增檔案未再正規化）。已改為說明成立條件與收斂指令 |

### 2.4 人臉／法規（子稽核，含 4 項 HIGH）

| 嚴重度 | 位置 | 問題 | 處置 |
| --- | --- | --- | --- |
| **HIGH** | `tools/okam-watch/README.md:684`、`docs/FACE_WATCHLIST_FEASIBILITY.md:431`、`research/tw-privacy/…REPORT.md:828` | **法律引用方向相反**：文件寫「法院已承認共用走廊有合理隱私期待」並把新北地院 114訴1029 列為**隱私**賠償案例。原始判決（`research/tw-privacy/raw/PCDV…1029…txt:182`）明言走廊、樓梯間「**自不存有可以合理期待之隱私權**」、隱私請求**駁回**；**NT$80,000 是噪音侵害住居安寧**，拆除是依**民法 767 中段、821**（共用部分） | 三處全部改寫：正確區分判決的三個部分（拆除=財產法、8 萬=噪音、隱私=駁回），並把推論改成更強的正確結論：**隱私權輸了、拆除照樣發生，而那條路徑不必證明隱私侵害**。根目錄 README（`:89`）的法律段一併改寫 |
| **HIGH** | `tools/okam-watch/README.md:673` | 「已知缺口」表說 Raspberry Pi 主碼流**未驗證**，同一份文件 :34 說兩平台**都已實測成功** | 改為「已驗證」，並指向同檔的實測段落 |
| **HIGH** | `README.md:84` | 說主碼流「在 amd64 開發機上不可用（橋接為 WIP 分支）、預期 aarch64 才通」 | 該敘述屬**已放棄的原生橋接時期**；純 Python 路徑在 amd64 與 Pi 4 都通。已改寫並指向工具說明 |
| **HIGH** | `tools/okam-watch/README.md:562` vs `:602` | 陌生人通知層級**同一份文件兩種說法**（每日彙總 vs 立即通知）；實作預設是**立即**（`config.example.json`、`lib/config.py`、`lib/rules.py`） | 流程圖改為與程式一致，並明寫與可行性研究設計表的**已知不一致**（以程式為準、如何改回彙總） |
| MEDIUM | `docs/FACE_CLUSTERING_CLOUD_PHOTOS.md:101,122,148` | ①多臉群跨度「數天到數週」但實際有 2 群是同日；②相似度直方圖 bin 重疊、合計 143（是「照片」不是 144 張「臉」）、且**特徵向量未提交故無法重算**；③說主碼流「需要 aarch64 橋接」且引用 4 m 為「已證明」 | 三處皆依 JSON 實測值改寫（12 群跨 2.0–21.2 天、2 群同日；直方圖加註記與可重算性警告；主碼流改為不需橋接、距離標明為幾何推算） |
| MEDIUM | `docs/FACE_WATCHLIST_FEASIBILITY.md` | ①「主碼流 3 m」與「4.0 m」自相矛盾；②端點名漏 `P` 後綴；③`14.63fps` 與引用的 `cli_test.mp4`（148 幀/9.827 s ≈ 15.1 fps）不符；④延遲「10-25 秒」未標示已被 2–55 s／59 s 的實測取代 | 四處皆修，並註明更正日期與依據 |
| MEDIUM | `research/lrfr-notes/*` | ①`39.84 → 70.61` 被配成「36% relative increase」，正確配對是 `39.84 → 54.30`（70.61 是**degradation+hallucination 融合**的另一列）；②`scface_all.txt` 被描述為「21 landmarks × 4,160 images」，實際是 **2,990 張、每張 4 個點（9 欄）**；③LFW 對照自稱 ≤0.3 pp 但 5 px 差 0.68 pp | 三處皆修並保留更正註記 |
| MEDIUM | `research/PAD_AND_REID_RESEARCH_REPORT.md` §B4、`research/face-bench/PAD_OPEN_WEIGHT_MODELS_2024-2026.md` | 標為 **[MEASURED]** 的 OSNet 延遲表與三個 PAD ONNX 檔，**在倉庫中沒有任何產物**（無腳本、無 JSON/log、無權重檔） | 加上「證據狀態」註記：環境可查，數字不可重算，引用前需補腳本與輸出 |

### 2.5 其他

- `tools/okam-watch/README.md` 的 Pi 4 延遲表（60.9／830.7 ms）：i5 那欄可查、**Pi 4 那欄無產物**，已加註記。
- `docs/FACE_WATCHLIST_FEASIBILITY.md` 認可距離與 README 的「1 m」／「1.1 m」為同一數值的不同四捨五入，已統一說明。
- `tools/normalize_permissions.py`：`SECRET_MARKERS` 補上 `creds`，讓 `research/analysis/.okam_test_creds.json` 維持 **0600**（原本會被降為 0644）。

## 3. 實測確認為「正確」的部分（避免過度修正）

- **測試數**：`test_clip_recheck.py` 的 **136 項**精確無誤（實跑 136 個 `ok`、0 失敗）。
- **Android 單元測試**：99 項、0 失敗（XML 逐檔加總）。
- **韌體工具**：符號連結 archive/on-disk 各 169、0 遺失、0 目標不符；分類 ok 152／absolute 15／dangling 2；`restore_rootfs_modes.py --dry-run` 回報 **0 變更**（296 已正確、49 裝置節點需 root 而跳過）。
- **檔案大小**：7.66／5.33／9.59 **MB 是十進位**（7,660,872／5,328,828／9,594,880 bytes），不是錯。
- **程式常數**：`CHANNEL_SD_REPLAY=4`、`RECOVERY_MS=45_000`、`LISTING_TIMEOUT_MS=20_000`、`MIN_TRANSFER_BYTES_PER_SEC=8_000`、`MAX_LISTING_PAGES=200`、`WALL_SECONDS_PER_VIDEO_SECOND=3.0`、`MIN_WALL_SECONDS=12.0`、`SdAudio.ASC=0x15 0x88`、`REPLAY_CLASS_AUDIO=0x09`、`REPLAY_CLASS_VIDEO=0x10`——**每一項都與文件相符**。
- **`VideoFrame.isVideo`**：程式碼確實要求 payload 內有 Annex-B NAL，與 §8.4 描述一致。
- **secret-scan**：21/21 fixture 行為符合預期；修正後已追蹤 321 檔與 47 個變更檔**全數乾淨**。
- **根目錄 README 的動線**：`web_search` 未使用；所有相對連結有效。

## 4. 後三份子稽核（雲端/資安、韌體/協定、遷移/維運）的發現

### 4.1 雲端與資安（`CLOUD_*`、`APP_*`、`SECURITY_ANALYSIS`）

| 嚴重度 | 位置 | 問題 | 處置 |
| --- | --- | --- | --- |
| **HIGH（機密）** | `docs/CLOUD_VIDEO_UCS_RESEARCH.md:194` + `cloud/CloudVideoRepository.kt:36` | 引用的錯誤字串裡留著**真實相機 UID 的前 6 碼**。`secret-scan` 的 `camera-uid` 規則要求 `AAC1` 後再接 ≥6 字元，所以它在 2026-09-16 的全面遮蔽中**漏掉**了 | 兩處都改為 `<CAMERA_UID>`，並註記規則為何漏抓 |
| MEDIUM | `CLOUD_VIDEO_UCS_RESEARCH.md` | ①payload 欄位清單多列了 `fileid`（297 筆快取事件裡沒有這個鍵；它是 `/push/fileid` 的請求欄位）；②「同一個人彼此只有 0.27」與被引用的文件**方向相反**（該文件是 0.85–0.90）；③「118 筆快取」與實際 10 列不符；④探測腳本被寫成「`/tmp/ucs_*.py` 未提交」，實際已提交在 `research/cloud-ucs/` | 四處皆修，並同步修掉 `.kt` 裡複製的欄位清單 |
| MEDIUM | `APP_SECURITY_REVIEW.md` | ①建置驗證的 `export JAVA_HOME=…` 寫在 `cd` 之前，實際會讓 `gradlew` 以 `JAVA_HOME is set to an invalid directory` 中止；②「Python 工具金鑰**未修正**」與「legacy 圖示待確認」兩個待辦，同文件 §4/§7 已標 ✅ 完成 | 三處皆修（指令改為 `cd` 後以 `$PWD` 指定，兩個待辦改為已完成並指出依據） |
| LOW | `APP_SECURITY_REVIEW.md`、`FILE_INDEX.md`、`SECURITY_ANALYSIS.md` | mipmap 密度清單重複 `xh` 漏 `h`；`make-legacy-icons.py` 路徑少 `android-project/`；`SECURITY_ANALYSIS` 說「AP 模式未實測」但別處已實測 | 皆已更正 |
| LOW | `CLOUD_VIDEO_UCS_RESEARCH.md` | 引用的 commit `6246c1f` 在重建後的倉庫無法解析（只存在於 `.git-pre-scrub-backup/`）；「七台主機」的表其實有 8 列 | 已加註 |

### 4.2 韌體與協定（`CGI_*`、`PROTOCOL`、`JNI_BINDINGS`、`FIRMWARE_*`）

| 嚴重度 | 位置 | 問題 | 處置 |
| --- | --- | --- | --- |
| **HIGH** | `FIRMWARE_ANALYSIS.md` §6.2 | 「download.cgi 對任意路徑只盲回 ack、**檔案位元組永遠不會送出**、**只有 LAN/AP HTTP 有效**」——被 2026-09-25 的 root 實證推翻：P2P 路徑**確實送位元組**，走 **channel 6**（`stream magic on channel 6: bb 55 bb 55`、`download complete: 32 bytes`），靜態證據（`0x4ae624`/`0x4ae76c` magic、`fread 0x2710`、PPPP 通道引數 6）也一致；同文件 §6.3 自己還寫著 HTTP 版「亦回 0 bytes」 | 加了更正框並保留原文；`tools/okam-cli/README.md` 的同一舊結論也一併更正 |
| **HIGH** | `FIRMWARE_CODE_EXEC_RESEARCH.md` §5b.7 | 「`fsck_mount_mmc.sh` 的掛載被註解 → `/mnt/sda0` 不被覆蓋、是 RAM 目錄 → **這條路徑不需要 SD 卡**」——錯。`/proc/mounts` 顯示卡掛在 `/mnt/sda0`，而覆蓋它的正是 `encoder`（`sprintf(cmd,"mount -t vfat %s /mnt/sda0")` @`0x4458ac` + `system()` @`0x4458cc`）。**這對第 3 階段是安全前提** | 更正並標明「開跑前先確認卡在不在」 |
| MEDIUM | `CGI_DOCMD_ROOT_RCE.md` | ①CGI 表「78 條」實為 **75 條**；②vaddr `0x8b8da4` 實為 **`0x8c8da4`**（`.data` 不是 `+0x400000`）；③`cmd` 表漏列 **2105**（分派器共 15 個分支）；④「只有兩條路徑會走到 run_shell」實為第三處（`get_record_file.cgi` 內，非可注入）；⑤`/addfs/lib/libjzdl.so`「已取回」在倉庫中無產物（本輪實際展示的只有 32 B 的 `/tmp/okam_id`）；⑥「`system()`」實為 `vfork`+`execlp("/bin/sh","sh","-c")`（同文件 §2.4 本來就寫對，屬自我不一致）；⑦`/bin/telnetd` 實為 **`/sbin/telnetd`** | 七處皆修 |
| MEDIUM | `FIRMWARE_ANALYSIS.md` §6.1/§1.1 | ①CGI 表被寫成「`.rodata 0x4b921c`、每筆 40 B」——實為 `.data 0x4b8da4`（`0x4b921c` 是 download.cgi 那一筆）、每筆 **44 B**；②`0x30` 不是「核心分割區偏移」而是分割區 #1 的 **size**，kernel 標頭在 **`0x9c038`** 不是 `0x9c030`；③宣稱 `path` 會「拒絕含 `..` 的路徑」——**沒有這個檢查**（只有 `strlen ≥ 11` 與 `access(F_OK)`），屬安全相關事實 | 皆已更正（分割區鏈四筆 CRC 以 `zlib.crc32` 重驗相符） |
| MEDIUM | `FIRMWARE_CODE_EXEC_RESEARCH.md` | ①「SD 卡自動升級受阻於讀不到卡」——`sdtotal=0` 是回報層 bug；②§5b.5「仍未解」的兩項（`+0x54` CRC、`+0x50` 大小）已被同文件 §5b.7 解答；③`type=N` 格式列為關鍵未知（已解答＝容器） | 皆加註更正 |
| MEDIUM | `FIRMWARE_UPDATE.md` §5.4 | `0x30` 被當成「kernel 映像長度」、`0x38`/`0x3c` 被當成 header 欄位——實際上標頭只到 `0x38`，之後就是分割區 #1 的資料 | 已更正 |
| MEDIUM | `PROTOCOL.md` | ①`joyaiexception.net` 在 3.0.35／3.0.36 的 `libapp.so` 與兩份 `libOKSMARTPPCS.so` 中**皆 0 命中**；②§9 仍把 SD 歷史回放列為 open item（已於 09-15/09-19 結案） | 刪除該列並加註；open item 改為刪節線＋結案依據 |
| LOW | `JNI_BINDINGS.md`、`CGI_REFERENCE.md`、`PROTOCOL.md` | `libapp.so` 3.0.35 大小應為 54,854,576（非 54,854,968）；漂移表漏了 `libOKSMARTJIAMI.so`（同大小不同雜湊共 3 個，非 2 個）；`client_*` 清單漏 `client_get_iface_version`；`_SHUFFLE`/`_DECODE_LOOKUP` 是 256 B 與 54 B（非「各 128-byte」） | 皆已更正 |

### 4.3 遷移與維運（`MIGRATION_LINUX`、`POWERSHELL_TO_BASH`、`PI_OPERATIONS`、`DECODER_RECOVERY`、`ADB_*`）

| 嚴重度 | 位置 | 問題 | 處置 |
| --- | --- | --- | --- |
| **HIGH** | `HOW_IT_WAS_BUILT.md` §4 | 整節描述的 SD 取得協定**已被實機推翻**（`GetType=date` 回空、`playback.cgi` 回 `not support`、媒體走通道 4 而非通道 1、「一個 GOP 就停頓、取不回完整 4.14 MB」的限制已不成立） | 本節開頭加上更正框（指向 `P2P_SD_PLAYBACK.md`），三個小節標題標為「當時的推測寫法」 |
| **HIGH** | `MIGRATION_LINUX.md` §6 | 「三個工具重跑時都應回報 0 變更」對 `normalize_permissions.py` 不成立（實測 3413 筆待變更） | 更正並說明成因與收斂指令 |
| MEDIUM | `POWERSHELL_TO_BASH.md` | ①「無任何實際 Windows 路徑賦值」不成立（≥11 支 `.sh` 仍寫死 `/mnt/c/.../adb.exe`）；②「未建立對等版本：無」不成立（`build-mvp.bat` 與 4 支 `cloud-ucs/*.ps1` 沒有 `.sh`）；③「改為原生 `adb`／`${ADB:-adb}`」不精確（實際是「預設原生、WSL 下自動改用 adb.exe」） | 提要注意事項與三段更正 |
| MEDIUM | `HOW_IT_WAS_BUILT.md` | 「NDK 27d」實為 **26.1.10909125**（本機只有它，建置產物也記它，Gradle 未釘版本）；`docs/vendor-artifacts.json` 路徑實為 `research/reference/okam-ha-native/docs/`；Linux 上沒有可用的建置指令 | 皆已更正／補上 Linux 指引 |
| MEDIUM | `design/cloudiris/README.md` | legacy PNG 的來源被寫成不存在的 `android-project/tools/legacy-icon-vector.xml`（實際來源是 `design/cloudiris/cloudiris-icon.svg`） | 已更正 |
| MEDIUM | `DECODER_RECOVERY.md` | tombstone 的 `libstagefright.so + 0x1d3054` **無法核對**且落在該 `.so` 最後一個可執行位元組（`0x1d304f`）之外 4 bytes；`MediaCodec::initMediametrics` 實為 `0x1223d0`；倉庫中**沒有**任何 tombstone／log | 加註「無法從現有證據驗證」並列出可查證的部分 |
| MEDIUM | `ADB_ANDROID_OKAMPRO_REPORT_2026-08-29.md` | 記憶體表與唯一的原始快照不符（PSS 294,542 vs **319,261**；RSS 258,504 vs **339,552**；Swap PSS 119,818 vs **69,358**；Graphics 93,800 vs **122,692**；Native heap vs **22,348**；Activities 2 vs **1**；RAM 可用 1.97 vs **1.87** GiB；Swap 可用 2.13 vs **2.45** GiB） | 全部改回快照值並註明來源；另註明快照蒐集時間晚於報告敘述的時間窗 |
| MEDIUM | `TEAMS_WEBCAM.md`、`CREATIVE_IDEAS.md` | 把 `live_probe.py` 當成「取流」腳本引用，但該腳本只有 `cgi`／`download` 兩個模式，**不能取流** | 改指 `tools/okam-cli/okam live` 並加註更正 |
| MEDIUM | `PI_OPERATIONS.md` | 「相機 SD 卡健康」的判讀建立在 `sdtotal`／`record_sd_status` 這兩個**回報層 bug** 的欄位上（卡其實有掛載） | 已加註，改以 `/proc/mounts` 為準 |
| LOW | `PI_OPERATIONS.md`、`PROJECT_STATUS.md`、`FILE_INDEX.md`、`MIGRATION_LINUX.md` | 「90 分鐘內 6 次重開機」實為 **73 分鐘**（19:19:34→20:31:52）；`isCharge=1` 與其他回合的 `isCharge=0` 及 09-25 的電池供電敘述衝突；Kali 版本 2026.2 已前進到 **2026.3** | 四處時間數字、電源狀態、版本皆已更正 |

## 5. 尚未結案（交由下一輪或需要實機）

1. **兩份文件的「無證據」清單很長，本輪沒有逐一補證據**：`MIGRATION_LINUX` 的四層搬移驗證統計、Windows venv／JDK 大小、scrub 前的計數；`PI_OPERATIONS` 幾乎所有 Pi 主機端細節（journald drop-in、`--list-boots` 表、`Undervoltage` 那行、吞吐量數字、帳號模型、備份單元）；`APP_SECURITY_REVIEW` 的裝置 logcat／截圖；`PAD_AND_REID` 的 OSNet 延遲；`PAD_OPEN_WEIGHT_MODELS` 的三個 ONNX 檔。這些**不是錯，而是無法從倉庫重現**——已在各處加上「證據狀態」註記，要變成可稽核就得把腳本與輸出一起提交。
2. ~~**`tools/normalize_permissions.py` 的 3413 筆待變更**~~ **已於 2026-09-25 執行完畢**：
   3413 → **0**，且重跑冪等。git 追蹤到的 22 筆全部是 `100644 → 100755`（帶 shebang 的
   腳本與工具加回執行位），**沒有任何檔案被降權**（`.okam_test_creds.json` 與
   `research/private/` 下的憑證仍為 0600／0700）。
   **後續注意**：只要再 commit，就會再出現一批待變更——那是 git 自己新建的
   `.git/objects` 檔（git 建成 `0444`，政策要 `0644`），剛提交後實測 149 筆
   **全在 `.git/` 內**。驗證「樹是乾淨的」要看**追蹤檔**（367 個逐檔比對 0 不符），
   不要為了讓 `--dry-run` 歸零而反覆 chmod。詳見
   [遷移紀錄 §6](MIGRATION_LINUX.md)。
3. **`docs/POWERSHELL_TO_BASH.md` 的行數欄**：10 支腳本的數字與兩邊檔案都對不上，本輪未逐一重建（屬歷史參考值）。若要精確，需以「轉換當時」的版本重算。
4. **事件片段重判（observe 模式）**仍未對真相機執行——這是**功能缺口**，不是文件錯誤。
5. **Pi 電源穩定後重測 SD 回放吞吐量**：既有數據跨了重開機，不能歸因給相機。
6. **`docs/MIGRATION_LINUX.md:376` 的重解包指令會把樹解到 `research/firmware/` 而非 `rootfs_extract/`**（本輪已記錄，未改指令，因為改法取決於要覆蓋還是並排重建）。
7. **`android-project/app/run-final-verify.sh`** 是重複副本且 `PROJECT_ROOT` 會解成 `android-project/android-project/…`（永遠不存在）——本輪記錄未刪。

---

*本文件由文件稽核產生，記錄「查了什麼、用什麼證據、改了哪一行」。*
