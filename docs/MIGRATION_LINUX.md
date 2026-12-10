# Windows → Kali Linux 遷移紀錄

> 本文件記錄 O-KAM-PRO 由 Windows (`C:\Users\<WIN_USER>\Documents\codebase\O-KAM-PRO`)
> 搬移到 Kali Linux (`~/O-KAM-PRO`) 的完整過程、驗證方法與已知限制。
> 最後更新：2026-09-16（建置狀態更正，見 §3.2、§7）

---

## 1. 環境

| 項目 | 值 |
| --- | --- |
| 主機 | WSL2 (`6.6.87.2-microsoft-standard-WSL2`)，Kali GNU/Linux Rolling（遷移當時 2026.2；2026-09-25 實查 `/etc/os-release` 為 **2026.3**，rolling 版本會持續前進） |
| Windows 掛載點 | `/mnt/c`（9p，`uid=1000,gid=1000`，**不保留 NTFS ACL／Unix 模式**） |
| 來源 | `/mnt/c/Users/<WIN_USER>/Documents/codebase/O-KAM-PRO` |
| 目的 | `/home/kali/O-KAM-PRO` |

WSL2 讓 Windows 磁碟以原生路徑出現，因此不需要網路傳輸或中間壓縮檔；代價是 9p
對大量小檔案的讀取延遲很高。

---

## 2. 搬移與驗證

使用 `rsync -a`。**來源目錄依使用者決定保留，未刪除。**

### 2.1 四層驗證

單靠 rsync 自己的回報不足以證明完整性，因此另外做了三層獨立比對：

| # | 方法 | 結果 |
| --- | --- | --- |
| 1 | rsync 統計 | `regular files transferred: 37,708`、`deleted: 0`、exit 0 |
| 2 | `rsync -ain --size-only` 重新掃描來源 | **差異 0 筆**（排除遺漏與截斷） |
| 3 | 84 個 ≥1 MiB 檔案逐檔 md5 | **全數一致**（涵蓋 2.57 GB 中的絕大部分位元組） |
| 4 | 全樹 37,708 檔 md5 manifest diff | **`RESULT=IDENTICAL`** |

第 4 項是決定性證據：兩側每一個檔案內容完全相同。

> **方法註記**：初次抽樣小檔案時使用了 `find -size -1M`。GNU find 的 `-size`
> 會將檔案大小**向上取整**，因此 `-1M` 實際只匹配到 0 位元組的檔案（135 個），
> 而非預期的 37,489 個。該次抽樣因此不具代表性，已由第 4 項全樹比對取代。

### 2.2 搬移後規模

| 項目 | 數量 |
| --- | --- |
| 移入檔案 | 37,708 |
| 目錄 | 4,229 |
| 符號連結 | 169 |

---

## 3. Windows 執行環境移除與 Linux 替換

### 3.1 Python 虛擬環境

`.venv-frida/` 原本是 **Windows 版 venv**（`Scripts\`、`python.exe`、`pyvenv.cfg`
指向 `C:\...\Python312`）。檔案雖完整搬入，但在 Linux 上完全無法使用。

- **移除**：`.venv-frida/`（227 MB，Windows 版）
- **建立**：同名 Linux venv（Python 3.13），安裝對等套件

| 套件 | Windows | Linux |
| --- | --- | --- |
| `frida` | 17.17.0 | 17.17.0 |
| `frida-tools` | 14.10.4 | 14.10.4 |
| `mitmproxy` | 12.2.3 | 12.2.3 |
| `flask` | 3.1.3 | 3.1.3 |
| `ldap3` | 2.9.1 | 2.9.1 |
| 平台後端 | `mitmproxy-windows` 0.12.11 | `mitmproxy-linux` 0.12.11 |
| `pydivert` | 2.1.0 | **無對應套件** |

- 總套件數 51 → 48。
- `pydivert` 是 Windows 專屬（WinDivert 驅動），**沒有 Linux 對等套件**，因此不安裝。
  它只用於 Windows 的透明代理攔截；Linux 端的對應能力由
  `mitmproxy-linux-redirector` 提供（隨 `mitmproxy-linux` 一併安裝）。
- `pip freeze` 已存為 `docs/linux-venv-packages.txt`；Windows 版清單存為
  `docs/windows-venv-packages.txt` 以供比對。

驗證：

```
frida 17.17.0 / mitmproxy 12.2.3 / flask 3.1.3 / ldap3 2.9.1
```

#### 3.1.1 venv 綁定 Python 3.13，不是「系統 python3」（2026-09-25 修復）

兩個 venv 的 `bin/python3` 原本都指向 `/usr/bin/python3`。**這是會靜默失效的**：
Kali 的 `python3` 已升到 **3.14**，而 venv 的 `lib/` 只有 `python3.13/`
（`pyvenv.cfg` 記的是 `version = 3.13.12`）。一旦系統換版，任何照文件執行的
指令——`README.md` 的 `.venv-frida/bin/python tools/frida_okam_intercept.py`、
`tools/okam-watch/README.md` 的測試跑法——都會以

```
ModuleNotFoundError: No module named 'cv2'   # 或 frida / numpy
```

失敗，而套件其實**一直都在**（cv2 5.0.0、numpy 2.5.3、frida 17.17.0、mitmproxy 12.2.3）。
症狀看起來像「環境沒裝好」，實際上是直譯器換了人。

修法（把連結釘在版號上，不跟著 `python3` 浮動）：

```bash
for v in .venv-face .venv-frida; do
  ln -sfn /usr/bin/python3.13 "$v/bin/python3"
  ln -sfn /usr/bin/python3.13 "$v/bin/python"
done
```

自查（兩行都應印出 3.13.x）：

```bash
.venv-face/bin/python  -c "import sys, cv2; print(sys.version.split()[0], cv2.__version__)"
.venv-frida/bin/python -c "import sys, frida; print(sys.version.split()[0], frida.__version__)"
```

> 若 `python3.13` 哪天被移除，正確做法是**重建 venv** 並重裝
> `docs/linux-venv-packages.txt` 與 `.venv-face` 的清單，不是把連結指回
> `python3`——那會讓它在下次系統升級時再壞一次，而且這次不會有人注意到。

### 3.2 JDK

`android-project/tools/jdk21/` 原本內嵌 **Windows 版 Temurin JDK 21**（`bin/*.exe`
與 `*.dll`，330 MB）。

- **移除**：`jdk-21.0.12.1+1/`（Windows 版）
- **建立**：Linux x64 版 Temurin JDK，**版本完全相同**：`21.0.12.1+1-LTS`
- 額外建立穩定符號連結 `android-project/tools/jdk21/current`，供腳本引用而不綁定
  版本目錄名稱。

驗證：`./current/bin/java -version` 回報 `Temurin-21.0.12.1+1`，且
`file` 確認為 `ELF 64-bit LSB pie executable`（非 PE）。

進一步以 Gradle 實測（`JAVA_HOME=.../jdk21/current ./gradlew --version`）：

```
Gradle 8.9
Launcher JVM:  21.0.12.1 (Eclipse Adoptium 21.0.12.1+1-LTS)
Daemon JVM:    /home/kali/O-KAM-PRO/android-project/tools/jdk21/jdk-21.0.12.1+1
OS:            Linux 6.6.87.2-microsoft-standard-WSL2 amd64
```

daemon 正確採用內嵌的 Linux JDK，且 `local.properties` 修正後 SDK 路徑指向
`/home/kali/android-sdk`。**這證明替換後的建置鏈可用**。

> **2026-09-16 更正**：本節原本接續「實際建置 APK 尚未執行（見 §7）」。那句話在寫下
> 的當日（2026-09-11）是事實，但兩天後就不成立了：Linux 上的實際建置自 2026-09-13/14
> 起持續執行，debug APK 建於 2026-09-14 19:56，release APK 於 2026-09-15 23:57 產出、
> 2026-09-16 00:04 簽章。建置鏈不只可用，已產出成品；§7 的對應列同步更正。

> 系統另有 `/usr/bin/java`（OpenJDK 25）與 `~/jdk`（Temurin 17）。專案內嵌的
> JDK 21 維持內嵌，以確保 Android Gradle 建置的可重現性。

### 3.3 PowerShell／批次腳本

9 個 `.ps1` 與 1 個 `.bat` 已產生 bash 對等版本（同名、`.sh` 結尾、置於原目錄）。
原 `.ps1`／`.bat` **保留未刪除**，以保存來源履歷；它們不會在 Linux 上執行。

對照表見 [POWERSHELL_TO_BASH.md](POWERSHELL_TO_BASH.md)。

同時修正了原腳本內寫死的 Windows 路徑（`C:\Users\<WIN_USER>\...`、
Android SDK 路徑），改為從腳本自身位置推導專案根目錄。

> **但 `adb.exe` 本身必須保留。** 我最初把 3 個既有腳本的 `adb.exe` 改成原生
> `adb`，那是錯的 —— 見 §3.5。

### 3.5 WSL2 的裝置存取：必須使用 `adb.exe`

**這是本專案在 WSL2 下最容易踩錯的一點。**

手機插在 Windows 上時，USB 裝置由 Windows 擁有。WSL2 的 Linux 使用者空間**看不到
它**。2026-09-11 在本機實測：

```console
$ /mnt/c/Users/<WIN_USER>/AppData/Local/Android/Sdk/platform-tools/adb.exe devices
List of devices attached
<GLASSES_SERIAL>       device product:glasses        model:RG_glasses   device:glasses
<SERIAL>       device product:pissarropro_global model:21091116UG device:pissarropro

$ adb devices          # 發行版內的 Linux adb
List of devices attached
                       # ← 空的
```

**結論：在本環境下，所有裝置操作都要走 Windows 的 `adb.exe`（經 WSL interop）。**

#### 3.5.1 腳本已自動處理

所有 `.sh` 現在內建同一段解析邏輯（`ADB client selection` 區塊）：

```
ADB 未設定
  ├─ 偵測到 WSL（WSL_DISTRO_NAME / WSL_INTEROP，或 /proc/version 含 microsoft|wsl）
  │    └─ 依序尋找 /mnt/c/Users/*/AppData/Local/Android/Sdk/platform-tools/adb.exe
  │       /mnt/c/Android/Sdk/... /mnt/c/platform-tools/... → 找到就用
  └─ 否則（或找不到）→ 用 PATH 上的 adb
```

可用環境變數強制覆寫：

```bash
ADB=adb ./android-project/run-product-verify.sh    # 強制原生（usbipd-win 情境）
ADB=/usr/bin/adb tools/adb-collect-okampro.sh      # 明確指定路徑（2026-09-25 從根目錄移入 tools/）
```

Python 工具用 `OKAM_ADB` 覆寫。`tools/frida_okam_intercept.py` 的 `_adb_path()`
同步改為 WSL 下優先 `adb.exe`，並已端到端實測（見 §3.5.3）。

#### 3.5.2 本地路徑必須轉換

`adb.exe` 是 Windows 程式，**無法解析 Linux 路徑**。所以任何傳給它的本地檔案路徑
都要先轉成 Windows 形式。腳本改用 `adbpath()` 輔助函式處理：

```bash
adbpath() {
  case "$ADB" in
    *.exe) wslpath -w "$1" ;;
    *)     printf '%s\n' "$1" ;;
  esac
}
```

實際效果：

```
adbpath("/home/kali/O-KAM-PRO/android-project/app/build/outputs/apk/debug/app-debug.apk")
  → \\wsl.localhost\kali-linux\home\kali\O-KAM-PRO\android-project\app\build\outputs\apk\debug\app-debug.apk
```

共 14 處受影響（7 個 `install -r`、5 個 `pull` 的本地輸出、以及對應的變體）。
原生 adb 時 `adbpath()` 是 no-op，所以同一份腳本兩種模式都能跑。

Windows 端程式確實讀得到該路徑（唯讀實測）：

```console
$ cmd.exe /c "if exist $(wslpath -w /home/kali/O-KAM-PRO/.../app-debug.apk) (echo APK_EXISTS)"
APK_EXISTS
```

#### 3.5.3 端到端驗證

用專案 venv 呼叫 `tools/frida_okam_intercept.py` 的 `adb_pid()`，確認整條鏈路
（Python → `adb.exe` → 裝置 → PID）真的通：

| 查詢 | 結果 |
| --- | --- |
| `adb_pid("<SERIAL>", "com.android.systemui")` | `2322` ✅ |
| `adb_pid("<SERIAL>", "com.okampro.replace")` | `28295` ✅（替換 App 正在執行） |
| `adb_pid("<SERIAL>", "com.okampro.oksmart")` | `None`（官方 App 未執行） |

#### 3.5.4 Frida 的額外限制

`frida.get_usb_device()` 走 libusb，**在 WSL2 下同樣看不到掛在 Windows 的裝置**，
即使 `adb.exe devices` 已列出它。這是已記錄的限制，不是設定錯誤。可行做法：

1. 用 **usbipd-win** 把裝置接進發行版，之後原生 USB 與原生 adb 都能用
   （此時請 `ADB=adb`）。
2. 保留手機上的 frida-server，改走 TCP：
   `adb.exe forward tcp:27042 tcp:27042`，再以 `--device 127.0.0.1:27042` 指定
   （需要 WSL2 mirrored networking，或改用 Windows 主機 IP）。
3. 直接在 Windows 上跑 Frida 工具。

詳見 `tools/frida_okam_intercept.py` 中 `pick_device()` 的說明。

### 3.6 其他周邊的 Windows 依賴

另外掃出幾處仍指向 Windows 的設定與程式碼。這些不在原本的清單上，但同屬
「Windows 執行環境」，一併處置：

| 位置 | 問題 | 處置 |
| --- | --- | --- |
| `android-project/local.properties` | `sdk.dir=C:/Users/<WIN_USER>/AppData/Local/Android/Sdk` | 改為 `sdk.dir=/home/kali/android-sdk`。**這是硬阻斷點**：不修則 Linux 上任何 Gradle 建置都會失敗。 |
| `tools/frida_okam_intercept.py` | `adb` 探索只找 `%LOCALAPPDATA%\...\adb.exe` | 改為 WSL 下優先 `adb.exe`（見 §3.5.1），可用 `OKAM_ADB` 覆寫 |
| `tools/okam-doorbell` | TTS 預設 `provider: "windows"`，呼叫 `powershell.exe` 的 SAPI | 預設改為 `"auto"`：優先 `espeak-ng`，其次 WSL interop，再次 OpenAI API |
| `tools/okam-cli`、`tools/okam-doorbell` | `ffmpeg` 後備指向 `/mnt/c/ffmpeg/bin/ffmpeg.exe` | 程式**原本就已優先使用 PATH 上的原生 `ffmpeg`**；補裝原生 ffmpeg 後即不再走 Windows 路徑 |

`tools/okam-doorbell/okam-doorbell` 的 TTS 解析邏輯：

```
tts.provider = "auto"（新預設）
  ├─ 找得到 espeak-ng / espeak  → 用原生引擎
  ├─ 找得到 powershell.exe      → 用 WSL interop 的 Windows SAPI
  ├─ 有 API key                 → 用 OpenAI TTS
  └─ 皆無                       → 明確報錯並列出三種安裝選項
```

**原生 ffmpeg**：本機原先沒有 `ffmpeg`，因此這兩個工具會落到 Windows interop。
已安裝靜態建置版本至 `~/.local/bin/ffmpeg`（7.0.2，已在 PATH 上），
現在走原生路徑。

**尚未安裝**：`espeak-ng`。目前 `tts.provider=auto` 會解析為 `windows`
（因為 WSL interop 仍可用）。若要完全脫離 Windows，執行
`sudo apt install espeak-ng` 後即會自動改用原生引擎。

---

## 4. 權限

### 4.1 問題

經 9p 掛載讀入後，所有檔案都是 `0777` —— 連 `README.md` 都有執行位元，且群組與
其他人皆可寫入。

**根因**：NTFS 不儲存 Unix 模式位元。9p 掛載在讀取時合成出 `0777`，原始權限資訊
在掛載層就已經不存在。**這不是複製造成的損壞，來源端也沒有可還原的資訊。**

因此這個問題必須拆成兩半處理：有權威來源的部分「還原」，沒有的部分「重建」。

### 4.2 還原：`research/firmware/rootfs_extract/`

`rootfs_decomp.bin` 是 **newc 格式的 cpio 封存檔**，cpio 會記錄每個條目的
`st_mode`。這表示這一子樹的權限**可以精確還原，不需要猜測**。

- 工具：`research/firmware/restore_rootfs_modes.py`
- 解析 345 個條目；**125 個模式**與 cpio 不符並已還原
- 還原範例：

| 路徑 | 遷移後（錯） | 還原後（原廠實際值） |
| --- | --- | --- |
| `bin/busybox` | 0777 | 0775 |
| `etc/init.d/rcS` | 0777 | 0744 |
| `etc/shadow` | 0777 | 0764 |
| `lib/modules/logdev.ko` | 0777 | 0777（原廠確實如此） |
| `sbin/flashcp` | 0777 | 0775 |

還原後重跑為 **0 變更**，可重現。

> **實作註記**：newc 標頭的 13 個數值欄位是 **8 字元 ASCII 十六進位**，不是原生
> 二進位整數。以 `struct.unpack` 讀取會產生看似合理但全錯的結果。此陷阱已在
> 工具中註明。

### 4.3 重建：其餘檔案

專案其餘 3 萬多個檔案**沒有權威來源**可還原。`tools/normalize_permissions.py`
套用一套明確定義的 Linux 政策：

| 類別 | 模式 | 判定方式 |
| --- | --- | --- |
| 目錄 | 0755 | — |
| 一般檔案 | 0644 | — |
| 執行檔 | 0755 | ELF 檔頭、`#!` shebang、`.sh`／`.py`、或在 `bin/` 下 |
| 機密 | 0600 | `.pem`／`.key`／`.jks` 等副檔名或 `.env`、`id_rsa` 等固定名稱 |
| `private/` | 0700／0600 | 依 README 對 `research/private/` 的定義 |
| `.git` 內部 | 0755／0644 | 掛鉤為 0755 |

**這一段是「重建」而非「還原」**，不應被理解為原廠或原作者設定的權限。

啟發法經過兩次修正，值得記錄：

1. `.bin` 曾一度被列為可執行副檔名，會讓 `rootfs_decomp.bin`、
   `firmware_48.101.170.15.bin` 這類**資料檔**變成可執行。已移除；真正的執行檔
   由 ELF／shebang 判定，與副檔名無關。
2. 機密判定原本對檔名做關鍵字比對，誤將 14 個反編譯產物設為 0600，例如
   `PasswordToggleEndIconDelegate.java`、`dialog_wrong_password_ed_bg.9.png`
   （一張圖片）。已改為：原始碼／資源／建置產物副檔名一律不比對關鍵字，
   且 `.example`／`.template` 等樣板檔不視為機密。

### 4.4 保護機制

正規化器**不會覆蓋** cpio 權威清單中的路徑。保護是**逐路徑**而非整棵子樹，
因此在 `rootfs_extract/` 內、但不在 cpio 中的研究者產物（例如
`enc_strings.txt`）仍會被正確正規化，不會被留在 0777。

### 4.5 裝置節點（無法修復項）

cpio 中有 **49 個裝置節點**（45 個字元裝置、4 個區塊裝置），例如
`dev/tty`、`dev/i2c-1`、`dev/ram0`。

- **無法建立**：`mknod` 需要 `CAP_MKNOD`（root），本環境 `sudo` 需要密碼。
- 它們在 Windows 上本來就無法表示，因此從未存在於解包樹中。
- 這對分析沒有影響：裝置節點不含資料，只是核心介面端點。
- 若日後需要完整重建，可在有 root 的環境執行：

  ```bash
  cd research/firmware && sudo cpio -idmv --no-absolute-filenames < rootfs_decomp.bin
  ```

---

## 5. 符號連結

初次檢查時 `find -xtype l` 回報 **17 個損壞連結**。經與 cpio 逐項比對後確認：
**沒有任何一個是在搬移中損壞的。**

- 工具：`research/firmware/verify_rootfs_symlinks.py`
- 169 個連結在封存與磁碟上：**0 遺失、0 多餘、0 目標不符**

分類結果：

| 判定 | 數量 | 意義 |
| --- | --- | --- |
| `ok` | 152 | 在解包樹內可正常解析 |
| `absolute` | 15 | 指向絕對裝置路徑，**設計上就不可能**在 Kali 上解析 |
| `dangling` | 2 | 相對目標不存在，**原廠出貨時就是如此** |
| `loop` | 0 | 無循環連結 |

### 15 個絕對路徑連結

這些只在**相機執行時**才有意義，因為那些路徑在裝置上是獨立掛載點：

| 目標前綴 | 數量 | 說明 |
| --- | --- | --- |
| `/addfs/lib/` | 8 | 獨立的 addfs 分割區（`libmxu_*`、`libjzdl`、`libpersonDet_inf` 等 AI 函式庫） |
| `/tmp/` | 3 | 執行時期的 tmpfs（`resolv.conf`、`udhcpd.conf`、`udhcpd.leases`） |
| `/system/lib/modules/` | 2 | 裝置上的模組目錄 |
| 鏈結至上述者 | 2 | `lib/modules/{lockd,sunrpc}.ko` 先指向 `3.10.14-Archon/`，再指向 `/system/...` |

其中 `/addfs/lib/` 那 8 個正是 `research/firmware/apmode_extract.sh` 當初設計要
經由 AP 模式 HTTP 介面抓取的目標。**它們「斷鏈」是預期行為，不是缺陷。**

### 2 個真正懸空的連結

| 路徑 | 目標 |
| --- | --- |
| `usr/lib/libzbar.so` | `libzbar.so.0.2.0` |
| `usr/lib/libverify.so` | `libverify.so_1.2.0` |

兩個目標**在 cpio 封存中同樣不存在**，且全樹搜尋也找不到。這是原廠打包時的
缺陷（函式庫本體未隨韌體出貨），本專案無從修復，僅記錄。

---

## 6. 可重現性

遷移後的修正都可重新執行且幂等：

```bash
cd ~/O-KAM-PRO

# 1. 從原廠 cpio 還原 rootfs 權限（權威來源）
python3 research/firmware/restore_rootfs_modes.py --dry-run   # 先看
python3 research/firmware/restore_rootfs_modes.py             # 套用

# 2. 正規化其餘檔案權限（重建）
python3 tools/normalize_permissions.py --dry-run
python3 tools/normalize_permissions.py

# 3. 驗證 169 個符號連結與 cpio 一致
python3 research/firmware/verify_rootfs_symlinks.py
python3 research/firmware/verify_rootfs_symlinks.py --markdown
```

> ⚠️ **2026-09-25 稽核更正：三個工具裡只有兩個重跑會回報 0 變更。**
> `restore_rootfs_modes.py --dry-run` → **0 變更**（296 已正確、49 裝置節點需 root 而跳過）；
> `verify_rootfs_symlinks.py` → **0 遺失／0 多餘／0 目標不符**；
> 但 `tools/normalize_permissions.py --dry-run` 目前回報 **3413 筆待變更**
> （已正確 85861、cpio 保護 296、錯誤 0）。原因不是樹被弄壞，而是**09-16 之後新增的
> 檔案（測試、工具、建置產物）沒有再跑過一次正規化**。要收斂就執行
> `python3 tools/normalize_permissions.py`（不帶 `--dry-run`），跑完再確認回報 0。
>
> **補充（2026-09-25 實測）：0 變更的「保鮮期」只到下一次 commit 為止。**
> 實際執行後追蹤檔 367 個權限全部正確、`--dry-run` 回報 0；但**只要再 commit，
> 就會出現新的一批待變更**——因為 git 把自己的物件檔建成 `0444`，而本工具的政策
> 是 `0644`（`[git-file]`）。剛提交完的那次實測是 149 筆，**全部在 `.git/objects/`**，
> 沒有一個是使用者的檔案。所以：
>
> * 要驗證的是**追蹤檔**：`git ls-files` 逐檔比對為 0 不符，這才是「樹是乾淨的」；
> * `.git/objects` 的 `0444` 是 git 的正常行為，**不必也不該**為了讓 `--dry-run`
>   歸零而反覆 chmod（那只會在每次提交後重來一次）。

---

## 7. 已知限制與未竟事項

| 項目 | 狀態 |
| --- | --- |
| **WSL2 裝置存取** | **必須用 `adb.exe`**。Linux `adb` 看不到掛在 Windows 的 USB 裝置（已實測）。所有 `.sh` 已自動處理，可用 `ADB=adb` 覆寫。詳見 §3.5。 |
| **Frida USB 列舉** | `frida.get_usb_device()` 在 WSL2 下**看不到裝置**，即使 `adb.exe` 已列出。需用 usbipd-win、TCP 遠端，或在 Windows 上執行。詳見 §3.5.4。 |
| **`adb.exe` 的路徑參數** | Windows 程式無法解析 Linux 路徑。已加 `adbpath()` 轉換 14 處；自行新增 adb 呼叫時需比照處理。 |
| 49 個裝置節點 | **無法建立**（需 root）。不影響分析。 |
| 2 個原廠懸空連結 | **無法修復**，原廠即缺。 |
| `pydivert` 透明代理 | **無 Linux 對等套件**；Linux 端改用 `mitmproxy-linux-redirector`。 |
| 非 rootfs 檔案的權限 | **重建值，非原值**。NTFS 從未儲存這些資訊。 |
| 原 `.ps1`／`.bat` 腳本 | 保留但**在 Linux 上不可執行**；請改用對應的 `.sh`。 |
| `espeak-ng` | **未安裝**。`tts.provider=auto` 目前解析為 `windows`（走 WSL interop）。`sudo apt install espeak-ng` 即可切換為原生。 |
| `android-project/app/build/`、`app/.cxx/` | **已於 Linux 重建**（2026-09-14 起）：debug APK 建於 09-14 19:56；release APK 於 09-15 23:57 產出、09-16 00:04 簽章；單元測試同日通過。`app/build/` 的產物已是 Linux 建置結果，不再含 Windows 時期產物。`app/.cxx/` 的 CMake 快取未逐一核對是否仍留有舊路徑。 |
| `research/reference/okam-ha-native/` | 第三方參考庫，內含少量 Windows 路徑；未修改以保持與上游一致。 |
| Windows 來源目錄 | **已不存在**（使用者自行刪除，非遷移程序所為）。原路徑 `C:\Users\<WIN_USER>\Documents\codebase\O-KAM-PRO` 已空；資源回收筒亦無。Linux 這份是唯一留存，先前已用 md5 manifest 對 cpio 封存驗證一致。詳見 §9。 |
| Windows 路徑掃描 | 已掃描全樹；`research/decompiled/` 與 `app/.cxx/` 內的同類字串属反編譯／建置產物，不處理。 |

> **對先前的更正（2026-09-16）**：本表「`android-project/app/build/`、`app/.cxx/`」
> 一列原本寫「內含 Windows 時期建置產物與 CMake 快取……建議在 Linux 重建」。該列在
> 2026-09-11 寫下時正確，但 Linux 建置自 2026-09-13/14 起就已執行，且 09-14 的 debug
> 與 09-15 23:57／09-16 00:04 的 release 產出（含簽章）都已落在同一樹內，所以
> 「建議重建」當時已經做完。已改為現況；`app/.cxx/` 是否仍有殘留路徑未逐一核對，
> 這是目前唯一未確認的部分。

> **對先前的更正**：本文件初版曾把「改用原生 Linux `adb`」列為修正成果，那是**錯誤的
> 判斷**。在同一台機器上實測後確認，原生 `adb` 看不到任何裝置。3 個既有腳本與
> `tools/frida_okam_intercept.py` 已全部改回以 `adb.exe` 為預設。

---

## 8. 相關文件

- [PowerShell → bash 對照表](POWERSHELL_TO_BASH.md)
- [專案現況](PROJECT_STATUS.md)
- [檔案總索引](FILE_INDEX.md)
- [韌體分析](FIRMWARE_ANALYSIS.md)

> 目標手機的序號以 `<SERIAL>` 取代：裝置識別碼依本專案規則不得提交（見 `research/reference/okam-ha-native/CLAUDE.md`）。

---

## 9. 版本控制（2026-09-13 建立）

### 9.1 為什麼是全新的歷史

**這個專案原本的 git 歷史沒有救回來。** 來源目錄由使用者自行刪除，且不在資源回收筒內；
`/mnt/c` 上也沒有其他副本。因此本次是 `git init` 一個全新的歷史，而不是延續舊的。

頂層沒有任何備份可還原。若舊歷史曾推送到遠端，從遠端取回即可；否則它就是沒了。

> 附帶說明一個容易誤判的線索：`.github/` 目錄**不是** GitHub Actions 的證據。
> 它是 VS Code「Java 升級」擴充的產物（`recordToolUse.sh` 等），只是沿用了那個路徑。

### 9.2 第一次 commit 前移除的內容

git 歷史不是發現機密的好地方，因此 commit 前先掃描了 248 個待提交檔案：

| 移除項 | 出現位置 | 處置 |
| --- | --- | --- |
| 相機虛擬 UID | Kotlin 註解的舉例、可行性研究引用的雲端照片檔名 | 改為 `<virtual-uid>`／`<UID>` |
| 手機序號 | 11 個 `.sh`、6 個 `.ps1`、1 個 `.bat`、4 份文件 | 改由 `android-project/lib/device.{sh,ps1}` 解析 |

序號解析順序為 `$SERIAL` → `$ANDROID_SERIAL` → 自動偵測唯一處於 `device` 狀態的裝置。
**只有一台裝置時行為與原本完全相同**，換手機時也不必再改腳本。

### 9.3 排除的大型第三方素材

第一輪盤點是 702 個檔案、996 MB。其中 994 MB 是兩項可重新取得的二進位：

| 路徑 | 大小 | 排除理由 |
| --- | --- | --- |
| `research/ingenic-t31-sdk/` | 648 MB | 第三方 clone，自帶 638 MB `.git`；與 `research/reference/` 同性質 |
| `android-project/tools/jdk21/` | 346 MB | Temurin JDK 21.0.12.1+1 linux-x64；可重新下載，且提交等同再散布 |

排除後追蹤 248 個檔案、3.7 MB，`.git` 為 3.5 MB。

> 若整包忽略 `research/ingenic-t31-sdk/`，就同時避開了**嵌套 `.git` 的陷阱**：
> `git add` 會把含 `.git` 的目錄變成 gitlink，而在沒有 `.gitmodules` 的情況下，
> 那是一個任何 clone 都無法解析的 submodule 條目。
