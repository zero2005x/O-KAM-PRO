# PowerShell → bash 腳本對照

> 2026-09-11 環境遷移時，為 9 個 `.ps1` 與 1 個 `.bat` 建立 bash 對等版本。
> 原檔**保留未刪除**（見 §4），僅新增 `.sh`。
> 所有 `.sh` 均以 `bash -n` 驗證語法通過。
>
> ⚠️ **2026-09-25 稽核更正三處**（原文有誤，勿再引用）：
> 1. 原提要寫「無任何實際 Windows 路徑賦值」——**不成立**。至少 11 支 `.sh`
>    （`android-project/{trace-sd-replay,verify-audio-final,verify-sd-download,`
>    `measure-sd-replay,verify-sd-ui-flow,verify-sd-replay-fix}.sh` 與
>    `research/cloud-ucs/{check-ready,restore-normal,watchdog,phone-attach,capture}.sh`）
>    仍把 `ADB` 直接指向 `/mnt/c/Users/…/adb.exe`。見下方 §3 與 §1.1。
> 2. 原提要寫「未建立對等版本：無」——**不成立**。`android-project/build-mvp.bat`
>    沒有 `build-mvp.sh`；`research/cloud-ucs/` 另有 4 支 `.ps1`
>    （`run-elevated`、`run-restore`、`setup-portproxy`、`restore-windows`）沒有對等 `.sh`。
> 3. 「行數」欄是**轉換當時**的量測，之後兩邊都改過，與現在的檔案對不上；本欄僅供
>    歷史參考，不要當成現值。

---

## 1. 對照表

| 原檔（Windows） | 新檔（Linux） | 行數 | 用途 |
| --- | --- | --- | --- |
| `tools/adb-collect-okampro.ps1` | `tools/adb-collect-okampro.sh` | 238 | ADB 基線蒐集：裝置資訊、套件、logcat、網路狀態的完整快照 |
| `android-project/build-and-test-download.ps1` | `android-project/build-and-test-download.sh` | 301 | 一鍵流程：建置含 SD `download=1` 修正的 App → 安裝 → 實機下載測試 |
| `android-project/run-sd-download-test.ps1` | `android-project/run-sd-download-test.sh` | 121 | 等待裝置 → 安裝 → 建立 P2P → 逐步下載 → 擷取 log、MP4 與截圖 |
| `android-project/run-4120-test.ps1` | `android-project/run-4120-test.sh` | 111 | `cmd=4120` SD 回放模式調查，可耐受 USB 斷線 |
| `android-project/run-product-verify.ps1` | `android-project/run-product-verify.sh` | 79 | 產品化驗證：登入錯誤路徑與截圖，可耐受 USB 斷線 |
| `android-project/run-netinfo.ps1` | `android-project/run-netinfo.sh` | 82 | netinfo 測試模式探針：安裝、認證、執行 netinfo activity、傾印 log |
| `android-project/run-final-verify.ps1` | `android-project/run-final-verify.sh` | 55 | 經產品流程重新啟動；以已存憑證自動登入並進入裝置列表 |
| `design/cloudiris/render-preview.ps1` | `design/cloudiris/render-preview.sh` | 89 | 將 `cloudiris-icon.svg` 算繪為 512×512 PNG 預覽 |
| `.github/modernize/java-upgrade/hooks/scripts/recordToolUse.ps1` | 同目錄 `recordToolUse.sh` | 30 | 記錄工具使用事件的掛鉤腳本 |
| `android-project/auto-deploy.bat` | `android-project/auto-deploy.sh` | 31 | 輪詢等待裝置上線後安裝 APK 並啟動 MainActivity |

**未建立對等版本**：`android-project/build-mvp.bat`（無 `build-mvp.sh`；Linux 建置改用
`./gradlew`，見 [Android README](../android-project/README.md)）與 `research/cloud-ucs/`
的 4 支 `.ps1`（`run-elevated`、`run-restore`、`setup-portproxy`、`restore-windows`；
其中只有語意不同的 `restore-normal.sh`）。其餘 Windows 腳本皆有 `.sh`。

### 既有但未列於上表的 `.sh`

以下 3 個是**原本就存在**的 bash 腳本（2026-08-29），原本寫死 `/mnt/c/.../adb.exe`，
本次改為**自動選擇**：預設 `ADB=adb`，偵測到 WSL（`WSL_DISTRO_NAME`／`WSL_INTEROP`
或 `/proc/version`）時才改用 Windows 的 `adb.exe`，並可用 `ADB=adb` 明確強制原生
（usbipd-win 情境）：

| 檔案 | 修正內容 |
| --- | --- |
| `android-project/run-live-test.sh` | `ADB` 由寫死 `/mnt/c/.../adb.exe` 改為「預設原生、WSL 下自動改用 adb.exe」；`BASE` 改由腳本位置推導 |
| `android-project/verify-app.sh` | 同上；`OUTDIR` 改由腳本位置推導 |
| `android-project/setup-wireless.sh` | 同上 |

> 2026-09-25 更正：原文寫「改為使用原生 `adb`」與「改為 `${ADB:-adb}`」，兩者都不精確
> ——`${ADB:-adb}` 這個字串在專案中不存在，而實際行為是「**WSL 下仍優先 adb.exe**」，
> 這與本文件 §3 的結論一致（把 adb.exe 全改成原生 adb 是錯的，已改回）。

---

## 2. 轉換原則

| PowerShell | bash |
| --- | --- |
| `Write-Host` / `Write-Output` | `echo` |
| `$LASTEXITCODE` / `$?` | `if ! cmd; then` 或明確捕捉退出碼 |
| `Start-Sleep -Seconds N` | `sleep N` |
| `Test-Path` | `[ -e ]` |
| `New-Item -ItemType Directory -Force` | `mkdir -p` |
| `Get-Content` | `cat` |
| `-match` | `[[ =~ ]]` |
| `Select-String` | `grep` |
| `foreach` / `for` / `while` | bash 對應迴圈 |

所有 `.sh` 均以 `#!/usr/bin/env bash` 開頭並設定 `set -euo pipefail`。

**路徑推導**：專案根目錄不再寫死，改由腳本自身位置推導：

```bash
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
```

---

## 3. 外部相依與可用性

| 指令 | 用途 | 本機狀態 |
| --- | --- | --- |
| `adb.exe`（Windows，經 interop） | **所有裝置操作** | ✅ `/mnt/c/Users/<WIN_USER>/AppData/Local/Android/Sdk/platform-tools/adb.exe`（v37.0.0） |
| `adb`（原生 Linux） | 僅在裝置以 usbipd-win 接進發行版時可用 | ⚠️ 存在但**看不到任何裝置**（已實測） |
| `wslpath` | 把本地路徑轉成 `adb.exe` 能讀的 Windows 形式 | ✅ `/usr/bin/wslpath` |
| `python3` | log 解析、憑證注入 | ✅ 3.13.12 |
| `curl` | 雲端 API | ✅ |
| `jq` | JSON 處理 | ✅ |
| `./gradlew` | 建置 | ✅ 專案內，以內嵌 Linux JDK 21 執行（已實測） |
| `rsvg-convert` | SVG 算繪（首選） | ⚠️ 未安裝 |
| `inkscape` | SVG 算繪（次選） | ⚠️ 未安裝 |
| `chromium` | SVG 算繪（後備） | ✅ 可用 |
| `firefox` | SVG 算繪（後備） | ✅ 可用 |
| `convert` / `magick` | SVG 算繪（末選） | ✅ 可用 |

`render-preview.sh` 內建**六段渲染器後備鏈**
（`rsvg-convert` → Inkscape → CairoSVG → Chromium → Firefox → ImageMagick），
因此即使前兩者缺席仍可運作。

### 3.1 ADB 用戶端：WSL2 下必須用 `adb.exe`

**這是 10 個腳本共用的關鍵設計。** 手機的 USB 由 Windows 擁有，發行版內的 Linux
`adb` 看不到它（2026-09-11 實測：`adb.exe devices` 列出 2 台，`adb devices` 為空）。
所以每個腳本開頭都有一段 `ADB client selection`：

```
ADB 未設定
  ├─ 偵測到 WSL → 依序尋找 /mnt/c/Users/*/AppData/Local/Android/Sdk/platform-tools/adb.exe
  │                /mnt/c/Android/Sdk/... /mnt/c/platform-tools/... → 找到就用
  └─ 否則 → 用 PATH 上的 adb
```

覆寫方式：`ADB=adb ./script.sh`（強制原生）或 `ADB=/usr/bin/adb ./script.sh`。

同時每個腳本都帶一個 `adbpath()` 輔助函式，因為 `adb.exe` 是 Windows 程式、
**無法解析 Linux 路徑**：

```bash
adbpath() {
  case "$ADB" in
    *.exe) wslpath -w "$1" ;;
    *)     printf '%s\n' "$1" ;;
  esac
}
```

共 14 處使用（`install -r`、`pull` 的本地輸出路徑）。原生 adb 模式下它是 no-op。

> 我在轉換時原本把所有 `adb.exe` 改成原生 `adb`，那是**錯的**，已全部改回。
> 詳見 [遷移紀錄 §3.5](MIGRATION_LINUX.md)。

---

## 4. 注意事項

1. **原 `.ps1`／`.bat` 保留但不可執行。** 它們無法在 Linux 上運行，僅作為來源履歷
   與行為比對的參考。若要清理，可安全刪除全部 `.ps1` 與 `auto-deploy.bat`、
   `gradlew.bat`、`jadx.bat`。
2. **行為等價性已做唯讀驗證，但未實機驗證。** 已確認：語法（`bash -n`、ShellCheck）、
   adb 指令序列 7/7 一致、路徑推導深度正確、兩個純本地腳本在沙箱實測通過。
   **仍未做**：在真實裝置上與原 PowerShell 版本並跑比對輸出。詳見 §6。
3. **裝置序號已不再寫死。** 原版把序號硬編碼在每個腳本裡；現在統一由
   `android-project/lib/device.sh` 解析（順序：`$SERIAL` → `$ANDROID_SERIAL` →
   自動偵測唯一處於 `device` 狀態的裝置）。理由是序號屬於裝置識別碼，本專案
   的規則不得提交；順帶也讓換手機時不必再改腳本。只有一台裝置時行為與原本
   完全相同。`.ps1` 有對等的 `lib/device.ps1`。
4. **`recordToolUse.sh` 的輸出路徑**與原 PowerShell 版相同，為相對於當前工作目錄
   的路徑；這點在兩版之間沒有改變。
5. **憑證處理**：`run-live-test.sh` 等腳本從 gitignored 的
   `research/analysis/.okam_test_creds.json` 讀取測試憑證且不列印內容，此行為
   在轉換後維持不變。

---

## 5. 驗證方式

```bash
cd ~/O-KAM-PRO

# 語法檢查全部腳本
for f in $(find . -name '*.sh' -not -path './.venv-frida/*'); do
  bash -n "$f" || echo "FAIL: $f"
done

# 確認沒有殘留的實際 Windows 路徑（註解提及不算）
grep -rnE '^(ADB|BASE|OUT|OUTDIR|APK)=.*(/mnt/c|C:)' --include='*.sh' . || echo "無殘留"
```

---

## 6. 唯讀驗證結果（2026-09-11）

在不安裝、不 force-stop、不改動裝置與專案檔案的前提下完成下列驗證。

### 6.1 靜態分析

| 檢查 | 工具 | 結果 |
| --- | --- | --- |
| 語法 | `bash -n` | 13/13 通過 |
| 靜態分析 | ShellCheck 0.10.0 (`-S warning`) | 6 個腳本零警告；其餘僅為良性警告（見 6.5） |
| Windows 路徑殘留 | `grep` | 所有 `.sh` 的變數賦值皆無 `C:\` 或 `/mnt/c` |

### 6.2 行為等價性：adb 指令序列比對

以程式化方式抽取每對 `.ps1`／`.sh` 的 adb 子命令鏈並比對：

| 腳本 | 結果 |
| --- | --- |
| `adb-collect-okampro` | ✅ IDENTICAL |
| `build-and-test-download` | ✅ IDENTICAL |
| `run-4120-test` | ✅ IDENTICAL |
| `run-final-verify` | ✅ IDENTICAL |
| `run-netinfo` | ✅ IDENTICAL |
| `run-product-verify` | ✅ IDENTICAL |
| `run-sd-download-test` | ✅ IDENTICAL |

7/7 的裝置操作序列完全一致。

### 6.3 路徑推導深度

將每個腳本複製到**鏡射目錄結構的沙箱**，擷取前置變數區塊後實際執行，驗證
`SCRIPT_DIR` 與 `PROJECT_ROOT` 的解析：

| 腳本位置 | 深度 | 結果 |
| --- | --- | --- |
| 專案根（`tools/adb-collect-okampro.sh`） | 0 | ✅ `PROJECT_ROOT = SCRIPT_DIR/..`（2026-09-25 移入 tools/ 後改為上推一層，輸出仍寫到專案根的 `adb-snapshot-*/`） |
| `android-project/`（10 個） | 1 | ✅ `PROJECT_ROOT` = 專案根 |
| `design/cloudiris/`（`render-preview.sh`） | 2 | ✅ `SCRIPT_DIR` = `design/cloudiris` |

`setup-wireless.sh` 不在此表：它只發 adb 指令、**完全不碰檔案路徑**，因此不需要
路徑推導（已確認）。

> 驗證過程中我的探針本身有過兩個 bug（`probe.sh` 放錯目錄導致 `BASH_SOURCE`
> 解析錯誤，以及 `printf` 用雙引號導致外層 shell 提早展開變數），兩者都會產生
> 假的失敗結果。修正後才得到上表。記錄於此以免日後重蹈。

### 6.4 沙箱執行測試

| 腳本 | 測試方式 | 結果 |
| --- | --- | --- |
| `render-preview.sh` | 複製腳本與 SVG 至暫存目錄執行 | ✅ 產出 512×512 PNG（21,687 bytes） |
| `recordToolUse.sh` | 7 個 stdin 情境，CWD 設為暫存目錄 | ✅ 7/7 正確 |

`recordToolUse.sh` 情境涵蓋：

| 輸入 | 預期 | 結果 |
| --- | --- | --- |
| `run_in_terminal` + `session_id` | 寫入 | ✅ |
| `appmod-*` | 寫入 | ✅ |
| `RUN_IN_TERMINAL`（大小寫） | 寫入 | ✅ 保留原版 `-match` 的大小寫不敏感語意 |
| 其他工具 | 跳過 | ✅ exit 0 |
| 缺 `tool_name` | 跳過 | ✅ exit 0 |
| 缺 `session_id` | 跳過 | ✅ exit 0 |
| 空輸入 | 跳過 | ✅ exit 0 |

兩項測試都在暫存目錄執行，確認**專案檔案未被寫入**。

### 6.5 ShellCheck 警告判讀

| 警告 | 出現處 | 判定 |
| --- | --- | --- |
| `rc appears unused` (SC2034) | `run-final-verify`、`run-netinfo`、`run-product-verify` | **非缺陷。** 原版 `Try-Cmd` 本來就不檢查退出碼，只以 `-notmatch "device (offline\|not found)"` 判斷。bash 版的 `rc=0 … \|\| rc=$?` 是為了讓 `set -e` 不中止，對應原版的 `$ErrorActionPreference = "Continue"`，屬刻意的 `set -e` 護欄。 |
| `j appears unused` (SC2034) | `build-and-test-download.sh:87` | 迴圈計數器未在迴圈內使用，原版亦然。無害。 |
| `PROJECT_ROOT appears unused` (SC2034) | `tools/adb-collect-okampro.sh:6` | 已於 2026-09-25 修正：移入 `tools/` 後 `PROJECT_ROOT` 改由上推一層推導，並實際用於輸出目錄，此警告已消失。 |
| `wait_device references arguments, but none are ever passed` (SC2120) | `run-product-verify.sh:13` | 函式有預設值 `t=900`，同時存在 `wait_device`（用預設）與 `wait_device 300`（顯式）兩種呼叫。**刻意設計**。 |
| `i appears unused` (SC2034) | `run-live-test.sh:29` | 原版即有的重試迴圈計數器。無害。 |

### 6.6 已知的行為差異

1. **`render-preview.sh` 的輸出並非位元組相同。** 原版使用 Windows 專屬 WPF 渲染器
   （`PresentationCore`／`WindowsBase`），Linux 無對等管線，故改用通用渲染器。實測
   沙箱輸出 21,687 bytes，專案既有（Windows 時期產生）的 PNG 為 21,943 bytes。
   腳本會在主控輸出警告。**視覺上等價，但不是同一份位元。**
2. **裝置其實是連著的 —— 先前的「無裝置」結論是錯的。** 本次確認最初用原生 `adb`
   查詢，得到空清單而判斷「沒有裝置連接」。改用 `adb.exe` 後發現**有 2 台裝置**：

   | 序號 | 機型 |
   | --- | --- |
   | `<GLASSES_SERIAL>` | `RG_glasses` |
   | `<SERIAL>` | `21091116UG`（`pissarropro`，本專案的目標手機） |

   > 目標手機的序號以 `<SERIAL>` 取代：它是裝置識別碼，依本專案規則不得提交。
   > 另一台（`RG_glasses`）是第三方裝置，與本專案無關，保留作為「當時確實有
   > 兩台裝置」這項結論的證據。

   這正是 §3.1 的成因。**但仍未在裝置上執行任何流程**：本次是唯讀確認，不做安裝、
   force-stop 或推檔。裝置可見 ≠ 流程已驗證。
3. **`adb` 會自動啟動 server。** 唯讀查詢 `adb devices` 會啟動 adb daemon
   （Linux 端 `adb -L tcp:5037 fork-server server`，Windows 端另有一個）；這是 adb
   固有行為，非腳本副作用。

### 6.7 未納入本次驗證

| 項目 | 原因 |
| --- | --- |
| 在裝置上執行任一流程 | 本次為唯讀確認，不做安裝／force-stop／推檔 |
| `adb-collect-okampro.sh` 完整執行 | 會寫入 `adb-snapshot-*/` 目錄，非唯讀 |
| 原 PowerShell 與 bash 並跑輸出比對 | 需要 Windows 上以 PowerShell 重跑同一流程 |
| `adbpath()` 實際餵給 `adb.exe install` | 屬裝置寫入操作；僅驗證到路徑轉換正確、且 Windows 端讀得到該路徑 |

### 6.8 附帶發現與處置

1. **`.gitignore` 缺 Python 快取與虛擬環境 → 已補上。** 原規則只有 `.gradle/`、
   `**/build/`、`local.properties`，沒有 `__pycache__/`、`*.pyc`、`.venv-frida/`。
   已於 2026-09-11 補齊，並加入憑證樣式、`adb-snapshot-*/`、廠商韌體 blob 與
   編輯器雜項。規則以暫存 git repo 雙向驗證：11 項該忽略的全數命中、
   10 項該追蹤的未誤傷。詳見專案根 `.gitignore` 的註解。
2. **殘留的舊 `.pyc` → 已刪除。** `tools/__pycache__/frida_okam_intercept.cpython-312.pyc`
   （2026-09-01）與 `cpython-314.pyc`（2026-08-31）來自 Windows 時期，Python 版本與
   本機（3.13）不符，永遠不會被載入。

   > **過程註記**：這兩個檔案應該用逐一驗證的方式刪除，但實際上是被稍早一條
   > `rm -rf tools/__pycache__` 一併移除的（該目錄當時僅剩這兩個檔，結果相同，
   > 但手法比我原先規劃的粗糙）。此處如實記錄。
3. **驗證副產品已清除。** 語法檢查曾產生 6 個 `.cpython-313.pyc`，已刪除並移除隨之
   空掉的 `tools/okam-cli/__pycache__`、`tools/okam-doorbell/__pycache__`。
4. **`research/firmware/__pycache__/`、`research/reference/**/__pycache__/` 仍有舊
   `.pyc`。** 那是 9/8 之前既有的檔案（Python 3.13，版本相符），非本次產生，未動；
   現已被新的 `.gitignore` 涵蓋。
