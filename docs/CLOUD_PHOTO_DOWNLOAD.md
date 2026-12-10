# O-KAM Pro 雲端照片下載 — 已核實交接

更新：2026-09-05。本文取代早期交接中已被推翻的推測，保留關鍵歷史節號供既有程式註解查閱。實際帳密、UID、token 與簽名已移除；原始攔截資料留在私人研究目錄，不能直接公開。

## 1. 現在可以取得什麼

測試相機的事件 `cover` 是可下載的 **640×360 JPEG**。Android 已完成事件縮圖列表、點擊看圖與儲存原始 JPEG 至 `DCIM/O-KAM`；詳見 [Cloud UI 驗證](CLOUD_PHOTO_UI.md)。列表只縮小顯示，點開與儲存使用同一份照片。

本機查詢 `/push/fileid` 回傳空陣列，尚未證實另一條高解析歷史照片路徑；這不代表所有機型或服務方案都沒有原圖。即時串流已解出 2304×1296，不能據此宣稱已取得雲端事件的高解析原圖。SD 歷史影片仍需獨立驗證。

## 2. 可重現的授權與查詢流程

所有值使用使用者自己的帳號與裝置。API token 與 gateway token 是不同階段的憑證。

| 步驟 | 請求 | 結果 |
| --- | --- | --- |
| 1 | `POST https://api.eye4.cn/user/summary`，form `name=<account>&oemid=VSTC` | `userid` |
| 2 | `GET https://api.eye4.cn/login/token?userid=<userid>&password=<MD5(password)>&type=PC` | API `token` |
| 3 | `POST https://api-gateway-2.eye4cloud.com/user/login/auto`，JSON `{"language":"zh_FT"}` | `data.token`，即 gateway token |
| 4 | `POST https://api-gateway-2.eye4cloud.com/deviceEventMsg/log/findByTimeZone` | 事件列表與 `cover` |
| 5 | `GET <cover 的完整 HTTPS 簽名 URL>` | 原始 JPEG bytes |

第 3 步 headers：`token=<API token>`、`uid=<userid>`，另帶 `zone=Asia/Taipei`、`language=zh_FT`。第 4 步改用 `token=<gateway token>`、`uid=<userid>`，JSON：

```json
{"did":"<device UID>","date":"2026-09-05","timeZone":"Asia/Taipei"}
```

Gateway 共用 client headers（本次驗證組合）：

```text
client_mark: OKAMPRO
oemid: VSTC
client_version: 3.0.35
client_number: 79
client_type: 1
country_code: 158
User-Agent: Dart/3.3 (dart:io)
Content-Type: application/json
```

日期摘要可用同一 gateway 的 `POST /deviceEventMsg/summary/findByTimeZone/user`，JSON `{"timeZone":"Asia/Taipei"}`。目前 Android Cloud UI 直接查所選日期的事件，沒有依賴摘要 API 建立事件日曆。

## 3. 照片與錯誤處理

Android 優先讀事件 `cover`，空值時解析 `payload` 中的 cover。完整保留 URL query 的簽名與期限，不能自行改路徑、去 query 或把縮圖參數改成猜測的原圖端點。

觀察到部分 URL 期限約 30 天，這是樣本而非服務保證。URL 失效時重新查事件取得當下資料；無 cover、權限失敗與日期無事件需分別判讀。Android 對 HTTP／業務錯誤回報失敗，不再一律顯示成空列表。

App 驗證 JPEG、限制單張下載大小與並行數，保存原 bytes；不升頻、不重新壓縮。Android 10 以上使用 MediaStore pending row，成功後發布，失敗清理；Android 9 以下權限分支已實作但未實機測試。

## 4. Python 下載器

來源：[tools/okam_cloud_photos.py](../tools/okam_cloud_photos.py)。JSON 設定格式：

```json
{"user":"<account>","password":"<password>","did":"<device UID>"}
```

將私人設定放在 `research/private/okam_cloud_photos.conf`，從專案根目錄執行：

```text
python tools/okam_cloud_photos.py --config research/private/okam_cloud_photos.conf --date 2026-09-05 --out research/private/cloud_photos
```

參數優先序：CLI > `OKAM_USER`／`OKAM_PASSWORD`／`OKAM_DID` > 設定檔。`OKAM_CONFIG` 可改預設設定路徑。

`--config` 的預設值自 2026-09-13 起改為 `research/private/okam_cloud_photos.conf`（由
[tools/okam_creds.py](../tools/okam_creds.py) 提供），因此 `tools/` 底下不再保留任何
填好的憑證檔；`tools/okam_cloud_photos.conf.example` 只是欄位範本。

CLI 目前會輸出 user id，HTTP 錯誤也可能包含回應內容；其輸出不是已去識別化紀錄。CLI 僅讀外層 `cover`，沒有 Android 的 payload fallback；帳號 form 編碼與業務錯誤處理也應在擴充 CLI 時補驗證。

## 4.1 憑證一律走 tools/okam_creds.py（2026-09-13）

先前 `tools/` 下有 9 支臨時探測腳本把帳號、密碼或捕獲的 token 直接寫在原始碼裡
（`_test_*.py`、`_full_flow.py`、`_final_fullres*.py`）。它們雖然都被 `.gitignore`
的 `tools/_*.py` 規則擋住、也未曾進入任何 commit，但只要忽略規則一改或有人
`git add -f` 就會外洩。現已全部改為：

```python
from okam_creds import credentials
_c = credentials()
USER, PWD, DID = _c["user"], _c["password"], _c["did"]
```

[tools/okam_creds.py](../tools/okam_creds.py) 的解析優先序為
**呼叫端傳入值 > 環境變數（`OKAM_USER`／`OKAM_PASSWORD`／`OKAM_DID`／`OKAM_UID`／
`OKAM_CLIENT_UUID`／`OKAM_TOKENS`）> 設定檔**；裝置 `client_uuid`、`uid` 與探測用
`tokens` 也一併改由設定檔提供，不再出現在程式碼中。`python3 tools/okam_creds.py`
可自我檢查目前解析到的來源（輸出已遮罩）。

現存唯一保有明文密碼的位置是 `research/private/`（設定檔，以及作為原始證據的
`FlutterSharedPreferences.xml` 手機 dump），該目錄已被 `.gitignore` 排除。

## 5. 已撤回或限縮的舊假設

| 舊說法 | 本次判定 |
| --- | --- |
| `findByTimeZoneP` 是事件端點 | 已驗證路徑沒有尾端 `P`；字串擷取不能當完整路由證據 |
| API token 可直接查 gateway 事件 | 需先 `/user/login/auto` 換取 gateway token |
| SDK demo AccessKey／SecretKey 是 Cloud HTTP 必要條件 | 不是本次成功流程的授權；wake TCP 的 HMAC 是另一條協定 |
| `gateway.eye4.cn` 回授權錯誤即代表路由已確認 | 不成立；成功流量的 origin 為 `api-gateway-2.eye4cloud.com` |
| UCS／Qiniu 字串證實高解析歷史原圖存在 | 靜態字串不足以證實本機服務可用 |
| 所有 signed cover 都有約 30 天有效期 | 僅部分觀察樣本，不能保證 |
| Flutter TLS 掃描已可攔截 | 本次 build 多次掃描未成功；曾成功的是 MITM 路徑 |

## 8.9 Gateway token 的確認

成功查詢所需的是 `uid` 與第二階段 gateway token，不是只帶原始 API token。對應實作為 `Eye4Api.autoLogin` 與 `CloudEventRepository`。不要重走猜測 AccessKey 的舊路。

## 8.11 完整成功流程與交付

帳號解析 → API token → gateway auto login → 指定日期事件 → signed cover JPEG。Python 已能下載；2026-09-05 Android 已完成列表、看圖、相簿儲存並實機驗證。下一步若研究更高解析歷史內容，應另立證據鏈，不能把 Cloud 640×360 交付誤記為未完成。

## 8.12 Flutter TLS 與歷史攔截

當時 `libflutter.so` 的符號與記憶體布局使 BoringSSL pattern hook 未成功；「壓縮／延遲載入引擎」只是解釋候選。曾使用手機 root／系統 CA、反向代理與路由重導進行 MITM，取得上述真實 HTTP 流量。交接時已清理當次 MITM／Frida 設定，不應假設現在仍在運行。

重新調查才需要重建攔截環境；既有 Cloud 功能直接使用已驗證 API 即可。工具能力與限制見 [README_intercept](../tools/README_intercept.md)。

## 9. 全日期批次下載與 30 天簽名期限（2026-09-13 實測）

工具：[tools/okam_cloud_events_all.py](../tools/okam_cloud_events_all.py)。先問
`/deviceEventMsg/summary/findByTimeZone/user` 取有事件的日期，再逐日列事件、逐張下載，
不需自行猜日期範圍。

```text
python tools/okam_cloud_events_all.py --config research/private/okam_cloud_photos.conf \
    --out research/private/cloud_photos
```

本次執行結果：**31 個日期、1528 筆事件，成功 1505 張、失敗 0**，輸出 19 MB，
紀錄在輸出路徑的 `manifest.json`（含每筆的 `d009_id` → 檔名對照）。重跑為冪等，
只補缺少的檔案。

### 9.1 cover 簽名 = 事件時間 + 30 天，而且不會重簽（重要）

這是先前文件沒記錄、但會直接決定「抓得到／抓不到」的限制：

- 阿里 OSS 簽名 URL 的 `Expires` 精確等於**事件發生時間 + 30 天**，
  不是「查詢時間 + N 天」。同一天的事件整天共用同一個到期點。
- 事件 API 之後**只會回同一條已死的 URL**；重新查詢不會重新簽發。
  實測 2026-08-14 的事件在 2026-09-13 10:09 過期後重查，`Expires` 與原值相同。
- OSS 回的是 `403 AccessDenied / Request has expired`——這是**簽名過期**，
  不是被風控、不是帳號被擋。把它當成「被官方抓到」會誤判。
- `/push/fileid` 對已過期事件仍回 `[]`，與 §5 一致：本機沒有雲端原圖可換。

因此雲端事件的**實質保存窗口只有 30 天**。本次有 23 筆（2026-08-14 當天較早的時段）
在執行前數小時剛過期，無法補救；其餘 1505 筆都在窗口內。想要完整留存，
必須**在事件發生後 30 天內**執行下載，建議排程每週跑一次。

### 9.2 先讀 Expires 再決定要不要打

下載器會先解析 URL 的 `Expires`，已過期者直接記入 `manifest.json` 的 `expired`
區塊並跳過，不發出註定 403 的請求。這同時避免把「簽名過期」誤計成連續失敗而
觸發斷路器（第一版就是這樣在 2026-08-14 連 8 次 403 後整批停止）。

### 9.3 請求禮儀

全程單一 session（整輪只登入一次，token 真的過期才重登）、序列請求、
API 間隔 1.5 秒／圖片 0.8 秒、429 與 5xx 指數退避並尊重 `Retry-After`、
連續失敗 8 次即停止。本次 1540 次請求、0 次重試。這是避免把自家帳號打成
風控目標、也是對廠商伺服器的基本禮貌；**不是**反偵測機制，專案也不提供
代理輪替、指紋偽裝或繞過驗證這類規避手段。
