# 攔截 O-KAM Pro 雲端影片請求 — 設定與操作手冊

> **2026-09-15 結案：這個帳號沒有開通雲端存儲（`isOpen: false`），所以
> `/UCS/video/*` 不會被呼叫。** 下面的工具與流程仍然有效，但**先讀
> `docs/CLOUD_VIDEO_UCS_RESEARCH.md` §2.6 的第 0 步** —— 一個 `basicInfo`
> 請求就能判定要不要做攔截，不必先投入工具。

> 目的：抓下原廠 App 開啟「雲端影片／雲端儲存」頁時對 `region.eye4cloud.com`
> 的 `/UCS/video/*` 請求，解出目前未知的**請求參數**（見
> `docs/CLOUD_VIDEO_UCS_RESEARCH.md` §3）。

---

## 0. 為什麼是這條路

`tools/README_intercept.md` 已經記載：

* **Flutter BoringSSL TLS hook 失敗** —— 多次符號／pattern 掃描都沒成功，
  「不可當可靠 HTTP 取得方式」。**不要再試同一組掃描。**
* **Root／系統 CA 的 MITM 曾成功** —— 確認過 cloud 真實 host、token 交換與
  cover。「是歷史環境，已清理」。

所以走**系統 CA + 代理**這條，而手機有 Magisk root，這是可行的前提。

---

## 1. 已經準備好的部分（本機，已完成）

| 項目 | 狀態 |
| --- | --- |
| mitmproxy | 12.2.3，已在 WSL 的 `0.0.0.0:8081` 執行中 |
| Addon | `/tmp/mitm-ucs/addon.py`，全部請求寫入 `flows.jsonl`，`/UCS/` 與 `region` 另即時印出 |
| **CA** | **沿用 `~/.mitmproxy/` 那份（2026-09-05 產生，效期到 2036）** |
| 手機安裝檔 | `research/cloud-ucs/mitmproxy-ca.crt`（DER，825 bytes） |

**CA 為什麼要沿用舊的**：`~/.mitmproxy/mitmproxy-ca-cert.pem` 與專案裡
`research/analysis/c8750f0d.0` **位元組完全相同**，而那份是 2026-09-05 那次
成功 MITM 用的。新產生一份的 `subject_hash_old` 也會是 `c8750f0d`（同一個
subject），檔名相同但金鑰不同 —— 那會**覆蓋**手機上可能還留著的舊憑證，而且
不被信任。所以 `mitmdump` 用預設 confdir 啟動，不指定 `--set confdir`。

CA 指紋（SHA-256）：

```
22:C9:D0:EB:5D:B2:65:61:9D:ED:C7:44:FA:DE:80:0B:58:AA:43:B3:F3:3A:CA:5A:9F:CB:21:DE:CA:FA:5E:23
```

---

## 2. 待辦：Windows 轉 port（需要系統管理員）

### 為什麼是 8081 而不是 8080

**Windows 上已經有 Apache（`httpd`）監聽 `0.0.0.0:8080`。** portproxy 的
`connectaddress` 是 `127.0.0.1`，所以一條 8080 的規則會**打到 Apache，不是
WSL 的 mitmproxy** —— 這是我第一次設定時踩到的坑，症狀是「TCP 測得通、
HTTP 也回 200，但 mitmdump 完全沒看到請求」。

8081 空閒，而且走 WSL-localhost 路徑不依賴 WSL 的 IP（那個每次重啟 WSL 都會變）。

### 為什麼需要

* mitmproxy 在 WSL（`<WSL_IP>`），**手機連不到 WSL 的 NAT 位址**
* 上次的環境是用 Windows portproxy 導到 `127.0.0.1:8080`，再靠 **WSL2 的
  localhost 轉發**進 WSL。那個機制現在還在，但規則綁的是**舊的家用 IP
  `<OLD_LAN_IP>`**，而這台機器已經換到 `<CAMPUS_IP>`（校園網路）

### 指令（**以系統管理員身分**執行 PowerShell）

`research/cloud-ucs/setup-portproxy.ps1`：

```powershell
$win = (Get-NetIPAddress -AddressFamily IPv4 |
        Where-Object { $_.InterfaceAlias -eq 'Wi-Fi' }).IPAddress
netsh interface portproxy delete v4tov4 listenaddress=$win listenport=8081
netsh interface portproxy add    v4tov4 listenaddress=$win listenport=8081 `
                                        connectaddress=127.0.0.1 connectport=8081
New-NetFirewallRule -DisplayName "okam-ucs-mitm-8081" -Direction Inbound `
  -Action Allow -Protocol TCP -LocalPort 8081
netsh interface portproxy show v4tov4
```

`connectaddress` 用 `127.0.0.1` 而不是 WSL 的 IP，因為 WSL2 會自動把 Windows
的 localhost 連線轉進 WSL。這與上次成功的設定一致。

**還原**（做完之後）：

```powershell
netsh interface portproxy delete v4tov4 listenaddress=<IP> listenport=8081
Remove-NetFirewallRule -DisplayName "okam-ucs-mitm-8081"
```

---

## 3. 待辦：手機端（需要 root）

### 3.1 手機必須和這台電腦在同一個網路

這台電腦的 Wi-Fi 是 `<CAMPUS_IP>`（**校園網路**）。手機必須也在同一個網段。

**⚠️ 校園網路常有 client isolation（AP 隔離）** —— 那就完全連不通，不論設定
怎麼做。先確認：

```bash
# 手機連上同一個 Wi-Fi 後，從電腦 ping 手機
ping <手機IP>
```

不通就是被隔離了。替代方案：手機開熱點讓電腦連、或用一條 USB 網路共享。

### 3.2 安裝系統 CA

Android 7 以上，App 預設**不信任使用者安裝的憑證**（只有系統 CA 算數），
所以必須裝進系統憑證庫。用 Magisk 模組覆蓋：

```bash
ADB="/mnt/c/Users/<WIN_USER>/AppData/Local/Android/Sdk/platform-tools/adb.exe"
D="-s <SERIAL>"

# 1. 推送憑證
$ADB $D push research/cloud-ucs/mitmproxy-ca.crt /sdcard/mitmproxy-ca.crt

# 2. 建立 Magisk 模組（開機時把憑證疊到系統憑證庫）
$ADB $D shell su -c '
  MOD=/data/adb/modules/okam-mitm
  mkdir -p $MOD/system/etc/security/cacerts
  cp /sdcard/mitmproxy-ca.crt $MOD/system/etc/security/cacerts/c8750f0d.0
  chmod 644 $MOD/system/etc/security/cacerts/c8750f0d.0
  printf "id=okam-mitm\nname=OKAM MITM CA\nauthor=research\ndescription=mitmproxy CA for cloud video capture\nversion=1\nversionCode=1\n" > $MOD/module.prop
'

# 3. 重開機讓模組生效
$ADB $D reboot
```

**驗證安裝成功**：

```bash
$ADB $D shell su -c 'ls -lZ /system/etc/security/cacerts/c8750f0d.0'
# 應該看到檔案存在（或 Magisk 的 overlay）
```

**移除**（做完之後務必執行）：

```bash
$ADB $D shell su -c 'rm -rf /data/adb/modules/okam-mitm'
$ADB $D reboot
```

> 手機上留著一個能簽任何網域的 CA 是實質的風險。**做完就移除。**

### 3.3 設定代理

```bash
# 設定（重開機後會失效，這是好事）
$ADB $D shell settings put global http_proxy <CAMPUS_IP>:8081

# 確認
$ADB $D shell settings get global http_proxy

# 清除
$ADB $D shell settings put global http_proxy :0
```

---

## 3.4 已完成驗證

本機端到端測過（用真實的 UCS 請求走代理）：

```
POST https://region.eye4cloud.com/UCS/video/summaryl
  req_body : {"did": "<CAMERA_UID>", "date": "2026-09-14"}
  resp_body: {"code":10001,"msg":"参数缺失"}
  有 token : True
```

攔截器抓到請求主體、標頭（含 token）與回應 —— **這正是需要從手機取得的東西**。

## 4. 抓取流程

1. 確認 `mitmdump` 在跑：`pgrep -x mitmdump`
2. 手機端：CA 已裝（§3.2）、代理已設（§3.3）
3. **開啟原廠 App**（`com.okampro.oksmart`），登入
4. **打開「雲端影片／雲端儲存」頁面，播放一段影片**
5. 觀察 mitmdump 的即時輸出 —— `/UCS/` 相關的會以 `>>>` / `<<<` 印出
6. 停止：`pkill -x mitmdump`（或清除代理後讓它繼續跑）

抓完的資料在 `/tmp/mitm-ucs/flows.jsonl`，每行一筆：

```json
{"t":"…","method":"POST","url":"https://region.eye4cloud.com/UCS/video/timelines",
 "status":200,"req_headers":{…},"req_body":"{…}","resp_body":"{…}"}
```

### 要看的重點

* `req_body` —— **這就是目前未知的請求參數**
* `req_headers` 裡的 `token`（比對與 `api-gateway` 的是否同一個）
* `/UCS/video/getURL` 的回應 —— 簽名 URL 的形式與效期
* `/UCS/video/m3u8` 的回應 —— HLS 清單結構
* `/UCS/cover/list` 的請求 —— 照片新 API 的參數（可與舊的事件 API 對照）

---

## 5. 如果抓不到

| 症狀 | 原因 | 處理 |
| --- | --- | --- |
| 手機完全連不上代理 | 校園網路 AP 隔離 | 改用手機熱點或 USB 共享 |
| 連得上但 App 的請求全部 TLS 失敗 | CA 沒裝進系統憑證庫 | 檢查 §3.2 的 Magisk 模組 |
| 只有部分請求失敗 | App 對該網域做了 **certificate pinning** | 見下 |
| App 根本沒發出 `/UCS/` 請求 | **帳號沒有雲端儲存方案** | 先用 App 的 UI 確認頁面有東西可播 |
| 頁面顯示「未開啟」 | 同上 | 同上 |

**關於 pinning**：`tools/README_intercept.md` 記載系統 CA MITM 曾成功取得
cloud host 與 token，所以至少 `api-gateway` 與事件 API 沒有 pinning。但
`/UCS/` 是較新的服務，**不能假設它也沒有**。若只有 `/UCS/` 失敗而其他成功，
那就是 pinning —— 那條路要另外處理（Frida unpinning），而本文件的 BoringSSL
hook 路線已被證明不可靠。

---

## 6. 安全與隱私

* `flows.jsonl` 會包含**帳號 token、UID、完整簽名 URL，以及私人影像的 URL**。
  比照 `tools/README_intercept.md` 的規定：**原始資料留在私人研究區**，
  分享時去識別化。
* 這個 session 稍早我曾用 `head` 印出 `research/private/okam_cloud_photos.conf`，
  **把帳號密碼顯示在輸出裡**。這是我的疏失。之後只讀欄位名，不印值。
* 環境清理只做這次建立的東西（Magisk 模組、代理設定、portproxy、防火牆規則），
  **不要動手機既有的系統設定**。

---

## 7. 檔案

| 檔案 | 說明 |
| --- | --- |
| `research/cloud-ucs/setup-portproxy.ps1` | Windows 端（需管理員） |
| `research/cloud-ucs/mitmproxy-ca.crt` | 手機要裝的 CA（DER） |
| `/tmp/mitm-ucs/addon.py` | mitmproxy addon（記錄用） |
| `/tmp/mitm-ucs/flows.jsonl` | 抓到的流量 |
