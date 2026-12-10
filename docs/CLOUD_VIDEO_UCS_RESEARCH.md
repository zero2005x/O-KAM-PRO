# O-KAM Pro 雲端影片（UCS）研究與移植評估

> **狀態：2026-09-15 結案。** 攔截成功，得到的不是請求參數，而是**這個帳號
> 沒有開通雲端存儲** —— 所以 `/UCS/video/*` 永遠不會被呼叫，前提不成立。
> 判定方法與原始證據見 §2.6。已寫好並建置驗證的客戶端程式碼保留在程式庫裡，
> 帳號開通後只需改 `UcsParams` 一個物件。

---

## 1. 問題陳述

使用者的觀察：「目前最新版的雲端空間不是存臨時照片，是存五秒影片」，
要求把 O-KAM Pro 的雲端影片功能移植到 CloudIris。

---

## 2. 已驗證的事實

### 2.1 事件 API 只回照片，沒有影片

CloudIris 目前用的是 `deviceEventMsg/log/findByTimeZone`。實測
**2026-09-12 ~ 09-14 共 86 筆事件**，事件頂層欄位固定為：

```
action, cover, d009_id, date, dz, payload, testserver, type, uid
```

`payload` 內層欄位固定為：

```
action, cover, did, electricity, time
```

> **2026-09-25 稽核更正**：原文的清單含 `fileid`，但**沒有任何事件 payload 有這個欄位**
> ——`DioCache.db` 的 297 筆快取事件，鍵就是上面這 5 個；`fileid` 是
> `/push/fileid` 的**請求**欄位（`tools/_test_pushfileid.py`），不是事件回傳的。
> 同樣的錯誤清單也複製到了 `android-project/app/src/main/java/com/okampro/replace/cloud/CloudVideoRepository.kt`，已一併更正。

**沒有 video / mp4 / duration / playUrl 之類的欄位。** `cover` 是一個阿里雲
OSS 的 JPG 簽名 URL（`d013-2.oss-cn-hongkong.aliyuncs.com`）。

**所以「雲端影片」不在這條 API 上** —— 它是另一個服務。

### 2.2 原廠 App 有完整的雲端影片子系統

`research/analysis/dart/libapp.so`（v3.0.35）的字串裡有整套符號：

```
CloudVideoManager / CloudVideoProvider / CloudVideoGroupModel / CloudVideoLogic
_AppCloudVideoPlayLogic / AppCloudVideoPlayState / CloudVideoDuration
requestCloudVideoSummaryExist / requestCloudVideoOneDay / hasMoreCloudVideo
downLoadCloudVideoM / saveMP4 / saveMP4File / upscaleMP4File / mp4File
CloudVideoAIRecognizeFeedbackLogic / CloudVideoFeedbackType / CloudVideoFeedbackItem
CloudStorageLogic / cloud_storage / _yun_ying_real_page_cloud_storage_count
/manager/cloud_video_manager.dart
/interface/I_cloud_video_provider
/app_cloud_video_play（Flutter 路由）
```

以及「雲端儲存方案」的概念（`cloud_not_open`、`check_joint_purchase`、
「O plano de armazenamento em nuvem atual está em período de teste」＝
雲端儲存方案試用中）。**這暗示影片功能與**付費方案**綁定。**

### 2.3 影片 API 的端點面

`libapp.so` 裡的路徑：

| 端點 | 推測用途 |
| --- | --- |
| `/UCS/cover`、`/UCS/cover/list`、`/UCS/cover/one` | 封面照片（新 API） |
| `/UCS/video/summaryl` | 某天有沒有影片（拼字可能真的是 `summaryl`） |
| `/UCS/video/timelines` | 時間軸／影片清單 |
| `/UCS/video/getURL` | 取得可播放的 URL |
| `/UCS/video/m3u8`、`/UCS/video/m3u8File` | HLS 播放清單 |
| `/UCS/video/del` | 刪除 |

**`m3u8` 的存在很重要**：影片是 **HLS** 形式播放的，不是單一 mp4。

### 2.4 主機：`region.eye4cloud.com`

對候選主機送出 `POST /UCS/video/summaryl` 的結果（**2026-09-25 更正**：原文寫「七台」，
下表實為 **8 列**；其中 `video.eye4.cn` 是另外單獨探測的 OSS bucket，不算在
「七個候選」內——`CloudVideoRepository.kt` 也是這樣分開處理的）：

| 主機 | 回應 | 判讀 |
| --- | --- | --- |
| `api-gateway-1.eye4cloud.com` | `未知路由: /video/summaryl` | 路由不存在（`/UCS` 被剝掉） |
| `api-gateway-2.eye4cloud.com` | 同上 | 同上 |
| `api.eye4.cn` | `Invalid Path` | 同上 |
| `iot-app-open-api.eye4.cn` | `未知路由` | 同上 |
| `video.eye4.cn` | 阿里雲 OSS 的 XML 錯誤 | **是物件儲存，不是 API** |
| `appyy.eye4cloud.com` | HTTP 404 | 路由不存在 |
| **`region.eye4cloud.com`** | **`{"code":10001,"msg":"参数缺失"}`** | **★ 認得路由，且 token 通過認證** |
| `gateway.eye4.cn` | `登录超时，需要重新登录` | 認得路由，但要求**它自己發的** token |

**`region.eye4cloud.com` 是正確的主機** —— 它沒有說「未知路由」，也沒有說
「鑑權失敗」，而是進到了參數驗證。現有的 `api-gateway-2` token 在此有效。

### 2.5 認證機制已確認

對 `gateway.eye4.cn` 試各種擺法：

| 擺法 | 回應 |
| --- | --- |
| `token` header | `登录超时，需要重新登录` |
| `Authorization: Bearer …` | `鉴权失败` |
| `ucs-token: …` | `鉴权失败` |
| `access_token: …` | `鉴权失败` |
| 無 token | `鉴权失败` |
| token 放 query | `鉴权失败` |

**`token` header 是唯一被承認的機制**（其他一律「鑑權失敗」）。而
`region.eye4cloud.com` 接受 `api-gateway-2` 發的 token。

---

## 2.6 結案：服務未開通（2026-09-15 攔截成功）

在手機上裝系統 CA（綁定掛載）並把全域代理指向 mitmproxy 之後，按 App 的
「雲端」按鈕，抓到的是**開通狀態查詢**，不是影片清單：

```
POST https://order-api.eye4.cn/v3/cloudService/deviceArea
  REQ : {"did":"<CAMERA_UID>"}
  RESP: {"code":0,"msg":"success","data":"2"}

POST https://order-api.eye4.cn/v3/cloudService/basicInfo
  REQ : {"did":"<CAMERA_UID>","uid":"<ACCOUNT_UID>","type":"D015"}
  RESP: {"code":0,"msg":"success","data":{
          "isOpen": false,
          "msg": "没开通云存储",
          "deviceName": "<DEVICE_NAME>",
          "owner": "<OWNER_ID>",
          "admin_uid": "<ADMIN_UID>",
          "isD025": false}}
```

**`isOpen: false` / `没开通云存储`（未開通雲端存儲）。**

### 這解釋了先前所有的觀察

| 觀察 | 原因 |
| --- | --- |
| App 從不呼叫 `/UCS/video/*` | 沒有東西可以拿 |
| 抓到的全是廣告 SDK | mossturbo、Google Ads、Pangle、Shopee；那是 App 啟動時的正常流量 |
| 按「雲端」後沒有 `/UCS/` | App 先查 `basicInfo`，看到 `isOpen=false` 就走了別的路徑 |
| App 即時畫面時 `api.eye4.cn` 被呼叫 0 次 | 即時畫面走 P2P，不走 HTTPS，而且有快取工作階段 |

### 判定方法（一行）

要確認任何帳號是否有雲端影片，**不需要攔截** —— 這個端點只要一個 `did`：

```
POST https://order-api.eye4.cn/v3/cloudService/basicInfo
     {"did":"<裝置ID>","uid":"<帳號uid>","type":"D015"}

isOpen: false  ->  沒有服務，/UCS/video/* 不會被呼叫
isOpen: true   ->  有服務，可以接著解 §3 的請求參數
```

原始證據：`research/cloud-ucs/evidence/cloud_service_api.json`。

### 這條路要繼續的前提

**只有在原廠 App 裡訂閱（或開通試用）雲端存儲之後**，`isOpen` 才會變成 true。
那時候重跑一次攔截，把 `/UCS/video/timelines` 的請求主體讀出來，
`UcsParams`（見 `CloudVideoRepository.kt`）是唯一需要改的地方。

### 檢討：這個問題應該更早問

App 字串裡有 `cloud_not_open`、`check_joint_purchase`、以及「雲端儲存方案試用中」
的文案 —— 那些就是「服務可能未開通」的線索，§2.2 也記了「暗示與付費方案綁定」，
但只當成一句附註就過去了。

**一個 `{"did":...}` 的查詢就能回答的問題，花了五輪攔截才問到**，而其中三輪
敗在 adb/USB 穩定性、一輪敗在 App 在設代理前就開著、一輪敗在過濾器把廣告
流量當成目標。**先確認服務存不存在，再投入工具與時間** —— 這與專案裡其他
「先驗證硬體前提，再寫功能」的教訓是同一條。

---

## 3. 請求參數（服務開通後才需要解）

`region.eye4cloud.com` 對所有嘗試都回 `{"code":10001,"msg":"参数缺失"}`。

試過但**都不夠**的組合（JSON body、query string、form 三種攜帶方式都試過）：

```
did, uid, vuid, deviceId, device_id,
date, day, time, startTime, endTime, start_time, end_time, beginTime,
channel, chn, channelId, timeZone, tz, zone,
page, pageNum, pageSize, index, count,
type, videoType, streamType, language
```

一次全部塞進去仍然回「參數缺失」，所以缺少的是**不在這份清單裡的名字**。

已排除的方向：

* **不是攜帶方式的問題** —— 送非 JSON 時 API 明說
  `Unexpected token 'd', "did=<CAMERA_UID>"... is not valid JSON`，證明它收 JSON。
  （2026-09-25 稽核更正：這裡原本留著真實相機 UID 的開頭數碼。`secret-scan` 的
  `camera-uid` 規則要求 `AAC1` 後再接 6 個以上英數字才命中，**長度不足的片段不會
  被偵測到**，所以它在 2026-09-16 的全面遮蔽中漏掉，也說明了為什麼本專案的原則是
  「UID 一律寫成 `AAC1-****-****`」而不是只遮一半。）
* **不是認證的問題** —— 見 §2.4，token 有效。
* **不是主機的問題** —— 見 §2.4。
* **Dart AOT 不保留欄位名** —— 從 `CloudVideoGroupModel`、
  `CloudVideoDuration`、`requestCloudVideoOneDay` 附近撈不出可用字串。
* **手機從未呼叫過 `/UCS/`** —— `DioCache.db` 的快取表（**10 列**，內含 297 筆事件）
  裡沒有任何 `/UCS/` 請求（先前以為有 2 筆，細看是 base64 簽章裡的巧合字母）。所以沒有現成的
  請求範例可抄。（2026-09-25 稽核更正：原文寫「118 筆快取」，與該檔實際的 10 列不符。）

---

## 4. 為什麼這條路值得繼續

影片是 **HLS（m3u8）**，而且 `getURL` 與 `m3u8File` 分開 —— 這代表
「取得播放清單」與「取得串流位址」是兩個步驟，通常是為了**簽名 URL 有時效**。

若這條 API 打通，CloudIris 能得到的比現在多很多：

* 現在的封面是 **640×360 的 JPG**（`docs/FACE_CLUSTERING_CLOUD_PHOTOS.md`
  記載，對人臉辨識的**涵蓋率**極低——同一批 1505 張只有 5.8%（嚴格）～9.5%
  （放寬）能歸類）

  > ⚠️ **2026-09-25 稽核更正**：原文寫「同一個人彼此只有 0.27」，與被引用的文件
  > **方向相反**——該文件記載的是多臉群**內部**相似度 **0.85–0.90**（主碼流上
  > 同一人 0.94–0.97），0.27 這個數字在整個 `docs/` 與 `research/*.md` 都找不到。
  > 640×360 的真正限制是**可歸類比例低**，不是「同一人相似度低」。
* 5 秒影片若能解出影格，即使解析度一樣，**多帧可挑**仍比單張封面好
* 若影片解析度高於封面（很可能，因為是 HLS 串流），那會是目前為止
  **唯一能從雲端取得高解析度畫面的途徑**

---

## 5. 為什麼結案當時沒有把實作接上（實作已於同日落地）

> **後註（2026-09-15）**：本節寫於 2026-09-14 的決定；同日稍後仍以「第一階段」
> 把 UCS 客戶端與播放器放進程式庫（commit `6246c1f`，見文首狀態；**2026-09-25 註**：
該 commit 在目前倉庫中**無法解析**——2026-09-16 重建倉庫後歷史只剩 5 個 commit，
它只存在於未追蹤的 `.git-pre-scrub-backup/`。功能本身在树上，只是雜湊查不到）。程式碼已建置
> 驗證，但**服務未開通前無法端到端驗證**，所以沒有任何畫面接上它 ——
> `CloudVideoPlayerActivity` 目前是宣告在 manifest、沒有任何呼叫者的死碼。
> 本節留下的理由因此仍然成立，只是不再是「沒有實作」。

**必要條件不成立，而且現在知道不成立的原因更深**：不是請求格式沒解出來，
是**這個帳號沒有雲端存儲服務**（§2.6）。在服務不存在的前提下，任何實作都
無法驗證 —— 連一次成功的請求都發不出來。

在這種情況下寫一個影片播放器，等於：

1. 猜一個請求格式 → 猜錯就是一段永遠不會成功的程式碼
2. 猜一個回應格式 → 解析器對不上真實資料
3. 加一個 UI → 使用者看到的是「一直轉圈」或「沒有影片」，而無法分辨是
   「帳號沒有方案」、「參數猜錯」還是「真的沒有影片」

這正是這個專案一路走來反覆出現的失敗形狀：**看起來在跑、其實什麼都沒做**。
（同一個 session 稍早就修掉三個這種：雲端事件 ID 碰撞、相機憑證缺失、
網頁入庫的人 watcher 看不到。）所以這次選擇**不重蹈**。

---

## 6. 打通的方法（下一步）

### 第 0 步（新）：先確認服務存不存在

**不要先做攔截。** 一個請求就能回答，見 §2.6：

```
POST https://order-api.eye4.cn/v3/cloudService/basicInfo
     {"did":"<裝置ID>","uid":"<帳號uid>","type":"D015"}
```

`isOpen: false` 就停下來 —— 後面的工具與時間都會白費（本次的代價：五輪攔截）。

`isOpen: true` 才繼續。

### 然後：攔截流量 專案已經有攔截工具
（`research/analysis/intercept/`），而且先前就是用這個方法拿到 P2P 協定。

步驟：

1. 手機（`<SERIAL>`）設好代理，指向攔截主機
2. 用原廠 App 打開**雲端影片／雲端儲存頁**，播放一段
3. 抓下 `region.eye4cloud.com` 的 `/UCS/*` 請求與回應
4. 從中讀出：完整請求（欄位名、值）、回應結構、`getURL` 的簽名 URL 形式
5. 用 `tools/okam_cloud_photos.py` 的登入流程照抄實作，先寫成獨立腳本驗證
6. 驗證通過後才移植進 CloudIris

**前提**：帳號要有能看影片的方案。若帳號沒有雲端儲存訂閱，App 可能根本不會
發出 `/UCS/video/*` 請求（只會顯示「未開啟」）—— 那時候要先用 App 的 UI 確認
「雲端影片」頁面實際上有東西可播。§2.2 提到的試用期字串暗示可能有試用額度。

**另一條路**：先確認 `region.eye4cloud.com` 的參數驗證是否有更詳細的錯誤訊息
（例如故意送一個型別錯誤的值，看它是否指出欄位名）。這次沒試到這一步。

---

## 7. 產物

| 檔案 | 說明 |
| --- | --- |
| 本文件 | 端點面、主機判定、認證機制、已排除方向、下一步 |
| `research/cloud-ucs/ucs_*.py`（**已提交**） | 這輪的探測腳本（`ucs_auth*.py`、`ucs_probe*.py`、`ucs_params*.py`、`ucs_hosts.py`、`ucs_login.py`）。2026-09-25 更正：原文寫「`/tmp/ucs_*.py`（未提交）」，實際檔案在倉庫內且已被 git 追蹤 |

**本輪研究沒有修改任何 CloudIris 程式碼**；客戶端與播放器是同日稍後另一個
commit（`6246c1f`）落地的，見 §5 後註。
