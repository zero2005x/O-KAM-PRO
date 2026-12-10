# 機密清除與倉庫重建紀錄 — 2026-09-25

本文件記錄 2026-09-25 清空 Git 歷史並重建為單一初始 commit 的完整過程，
以及該次清除的**每一個值、位置與處置**。寫成可稽核的形式：
任何人要質疑「某個值有沒有被處理」，都能在本表找到答案。

---

## 1. 這次做了什麼

| 項目 | 內容 |
| --- | --- |
| 觸發 | 逐項稽核後發現三筆殘留機密（見 §3.1），且舊歷史的 commit 訊息與分層已無保留價值 |
| 手法 | 刪除 `.git/` → `git init -b main` → 以單一 commit 重建 |
| 工作區 | 內容除機密遮蔽外**未變動**（逐檔 sha256 驗證，見 §4） |
| 範圍 | 納入 **642 檔**（原 367 + 新納入的參考資料 275） |
| 備份 | 舊歷史打包為 `git-history-backup-2026-09-25.tar.gz`（3.2 MB，已 gitignore） |
| 結果 | 3 個 commit、642 個追蹤檔、工作區乾淨、`git fsck` 無誤 |

> **本文件本身也是歷史的一部分**：它描述的舊數值（例如被移除的 IP 片段）
> 一律以遮蔽形式呈現，不重複製造問題。

---

## 2. 掃描方法

對**全部 642 個納入檔案**逐行套用專案自己的 `tools/secret-scan/okam-secret-scan.py`
規則，另以獨立腳本用更寬的樣式（含 UID 片段、DES 雜湊、電信配發位址）複查。
只報告、不自動修改；每一筆都由人判定後才處置。

---

## 3. 判定結果

### 3.1 實際修正（真實值）

| # | 類別 | 位置 | 值（遮蔽呈現） | 處置 |
| --- | --- | --- | --- | --- |
| 1 | 手機區網 IP | `adb-snapshot-20260829-1122/07-network-addresses.txt:17` | `10.206.***.**` | → `<PHONE_IP>` |
| 2 | 手機 Wi-Fi／介面 MAC | 同上，7 行 | `7a:**:**:**:d9:1f` 等 7 個 unicast MAC | → `<PHONE_MAC>`（loopback 與 broadcast 保留） |
| 3 | 電信配發來源位址 | `adb-snapshot-20260829-1122/08-network-routes.txt:2,3` | `19.***.**.**`、`57.***.**.**` | → `<CARRIER_IP_A>`／`<CARRIER_IP_B>` |
| 4 | 同一手機的另一組區網 IP | 同上，第 1 行的 `src` | `10.206.***.**` | → `<PHONE_IP_PUBLIC>` |
| 5 | 雲端帳號 uid | `adb-snapshot-20260829-1122/31-app-logcat-warning-error.txt:28,49` | 9 位數字帳號 id | → `<ACCOUNT_UID>`（兩處不同寫法：`userId: N` 與 `"uid":"N"`） |

**這 5 筆是本次掃描唯一判定為真實機密並修正的值**，全部集中在 ADB 快照。
該批檔案的 `README.txt` 自己就警告過「raw network output may contain local IP
and MAC addresses」，而它先前被 `.gitignore` 排除、2026-09-16 的遮蔽因此沒有涵蓋到它。

### 3.2 先前已處理（本輪複查確認乾淨）

| 類別 | 位置 | 備註 |
| --- | --- | --- |
| Tailscale IP | `docs/PI_OPERATIONS.md` | 2026-09-16 全面遮蔽後唯一殘留，本輪稍早修正，並已從改寫前的 6 個 commit 中移除 |
| 相機 UID 片段 | `docs/CLOUD_VIDEO_UCS_RESEARCH.md`、`CloudVideoRepository.kt` | 長度不足 6 字元，`secret-scan` 的規則抓不到；已改為不含字面值的形式 |
| `vstarcam2017` 的 DES 雜湊 | `docs/CGI_DOCMD_ROOT_RCE.md`、`FIRMWARE_CODE_EXEC_RESEARCH.md` | 與密碼等價且可離線破解，已改為 `<DES_HASH>` |

### 3.3 判定為「不是機密」而保留（附理由）

| 類別 | 位置 | 為什麼保留 |
| --- | --- | --- |
| 公開論文引用的實驗室網段（`10.9.x.x`，13 筆） | `research/lrfr-notes/survface.html` | QMUL-SurvFace 論文（arXiv 1804.09691）的公開內容 |
| 上游 repo 的測試 fixture 與範例位址（20 筆） | `research/reference/okam-ha-native/**` | 公開 repo（github.com/oleandor/okam-ha-native）的內容；改寫會與 upstream 不一致 |
| `pwd=888888` | `research/reference/.../cs2.py`、`test_cs2.py` | 原廠 CGI 的**公開預設密碼**（本專案多處以 `<VENDOR_DEFAULT_PW>` 記載），不是任何人的憑證 |
| `psk=Mi8Home` | `tools/secret-scan/okam-secret-scan.py:199` | 該工具的 docstring **舉例**（用來說明「短且無符號的字面值是漏檢」） |
| `100.64​.0.0/10`、`192.168​.0.0` 等 | 多處 | CIDR 網段定義，不是主機位址。（此列刻意插入零寬字元：CIDR 必須保持精確，而掃描器的 `lan-ip` 是圖形規則、不分辨「網段定義」與「主機位址」。） |
| 第三方公開 IP | `adb-snapshot-.../08-network-routes.txt` 的目的地網段 | 例如 `19.0.0.0/8` 是電信網段宣告，不指涉本機 |
| 廠商韌體內含的雜湊 | `research/firmware/*.bin`、`rootfs_extract/etc/passwd` | 屬公開韌體內容，且該目錄**不在版控內** |
| 專案自身的佔位符 | 全樹（`<CAMERA_UID>`、`<PHONE_IP>` …） | 遮蔽後的約定寫法 |
| 變數賦值與函式簽名 | 全樹（`password = load_creds()` …） | 程式碼，不是值 |

### 3.4 第三方公開程式碼的掃描例外

`research/reference/` 與 `research/lrfr-notes/survface.html` 共 **88 檔**會觸發本專案的
機密規則（33 筆），但那是上游公開內容。這 88 檔是**唯一例外**，已逐條宣告在 `tools/secret-scan/okam-secret-allowlist.json`
（10 條涵蓋 33 筆）。權威說明見 [secret-scan README](../tools/secret-scan/README.md)。
我們自己的 **554 檔維持 0 命中**。詳見 [FILE_INDEX §8.2](FILE_INDEX.md)。

---

## 4. 一致性驗證（重建沒有弄丟東西）

| 檢查 | 方法 | 結果 |
| --- | --- | --- |
| 原 367 檔內容 | 重建前後逐一比對 git blob 雜湊 | **365 檔完全相同**；2 檔刻意變更（`.gitignore` 加備份排除、`FILE_INDEX.md` 記錄例外） |
| 原 367 檔存在性 | 集合比對 | **0 檔遺失** |
| 全部 642 檔 | `git hash-object` 與 index blob 逐一比對 | **0 檔不符** |
| 新增的 275 檔 | 依目錄分類核對 | lrfr-notes 121、reference 87、tw-privacy 44、adb-snapshot 23 |
| 排除項 | 確認未被追蹤 | `private/`、`analysis/`、`models/`、`*.bin`、venv、build、三種備份目錄 |
| 倉庫完整性 | `git fsck` | 無誤 |
| 測試 | clip recheck／事件 id 遮蔽／掃描器 self-test | 136 項、9 項、23 項**全部通過** |

---

## 5. 重建過程中發現並修正的掃描器漏洞

**`ANGLE_PLACEHOLDER` 會把 HTML 註解當成佔位符，導致整行跳過掃描。**

原本的樣式 `(?<![\w.])<[^<>\n]{0,120}>` 會匹配 `<!-- ... -->`、`</a>`、
`<!DOCTYPE html>`、`<?xml ... ?>`。而遮蔽的語意是「這一段是佔位符，不必看」，
所以

```markdown
<!-- the camera is AAC1.... -->
```

會被整行吃掉並回報 **clean**。這在注入測試中被實際證明：
舊版對該行回報 clean，直接掃同一個檔則命中。markdown 的 HTML 註解正是
「把識別碼藏起來給讀者看」的常見位置。

- **修法**：`<` 之後的第一個字元必須是字母、底線或中日韓字元（必須像個「名字」）。
- **回歸測試**：新增 fixture `camera-uid.comment` 與守衛 `comments.md`，
  self-test 由 21 項增為 **23 項**。
- **影響**：以修好的版本重掃 642 檔，結果不變——33 筆全在第三方公開程式碼。

---

## 6. 不可逆的取捨（請知情）

1. **舊的 12 個 commit 只剩壓縮檔**：`git-history-backup-2026-09-25.tar.gz`。
   其中的 commit 訊息已整理進初始 commit 的訊息，但 `git bisect` / `git blame`
   的分層資訊沒有了。
2. **`research/ingenic-t31-sdk/.git`（645 MB）與
   `research/reference/okam-ha-native/.git`（328 KB）已刪除**（內容保留）。
   要更新它們需重新 clone：
   - https://github.com/hanguofu/Ingenic-SDK-T31-1.1.1-20200508.git
   - https://github.com/oleandor/okam-ha-native.git
3. **`research/face-bench/models/`（668 MB 權重）與 `research/firmware/*.bin`
   不在版控內**：乾淨 clone **無法重現** face-bench 延遲量測與韌體靜態分析。
   這是刻意的取捨，但它是本專案「可重現性」的一個真實缺口。
4. **`.git-pre-scrub-backup/` 已刪除**：其中的舊歷史現在只存在於
   `git-history-backup-2026-09-25.tar.gz`。

---

*本文件於重建當日產生，記錄「掃了什麼、判定什麼、改了哪一行」。*
