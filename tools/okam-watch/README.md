# okam-watch — 人臉名單監控與時段告警

在 O-KAM Pro 相機上實作「名單人員辨識 + 非允許時段告警 + 分級通知」。

設計依據與可行性論證見 [docs/FACE_WATCHLIST_FEASIBILITY.md](../../docs/FACE_WATCHLIST_FEASIBILITY.md)。


## 只通知陌生人，家人全天略過

預設 `rules.suppress_known_always: true`：確認為已註冊名單人員時，
白天及夜間都不推播，也不進每日摘要；既有排隊中的家人摘要也會略過。
`rules.notify_stranger_in_hours: true` 讓陌生人白天也立即通知（沿用冷卻時間）。
設定頁可切換「全天略過已確認家人」；關閉後恢復原本夜間任何人都告警的規則。

請先透過名單頁或 `enroll`，把你與每位家人的清晰人臉樣本加入名單。
名單中的所有人都視為可信家人；未註冊或未成功辨識者不會自動免通知。
同框有家人與陌生人時，會優先處理陌生人，避免被較大的家人人臉遮蔽。
無法辨認的臉會標為「身分不明」；低信心比對全天立即通知（沿用陌生人冷卻）。
品質不足的人臉依陌生人規則通知，建議保留白天陌生人通知開啟。未偵測到人臉的背影仍可能被忽略；目前沒有獨立的人形辨識管線。
真人辨識率與實機通知效果仍需日夜走動驗證，不能保證家人每次都會被認出。
本設定只影響 okam-watch 的人員通知，原廠 App 的推播需另外設定。

---

## 先讀這段：這個工具的核心限制

**整套功能能不能用，取決於「拿到的人臉有幾個像素」。** 這不是可以靠調參數解決的問題：

| 影像來源 | 解析度 | 1 m | 2 m | 3 m |
| --- | --- | --- | --- | --- |
| 雲端事件 cover | 640×360 | 53 px | 27 px | 18 px |
| `snapshot.cgi?res=0..3` | **640×360** | 53 px | 27 px | 18 px |
| **P2P 主碼流** | **2304×1296** | **192 px** | **96 px** | **64 px** |

雲端 cover 與 `snapshot.cgi` 是**同一個編碼器、同一個解析度**（量化表指紋一致）。

人臉偵測器（實測 YuNet）在 **45 px 以下完全失效**。所以：

- **640×360（雲端與 snapshot.cgi 皆同）不可用** —— 連偵測都辦不到（已實測否定）
- **只有主碼流能在 3 m 內工作，沒有任何替代路徑**

### 主碼流：可行（2026-09-12 實測，兩平台皆通過）

```
[OK  ] live main stream              2304x1296  frame decoded
best path      : live main stream
recognition up to ~4.0 m
```

> ⚠️ 上面那行 `recognition up to ~4.0 m` 是 `doctor` 印的，而**同一支工具緊接著就印了
> 它自己的保留條件**（`lib/capture.py`）：
>
> ```
> NOTE: distances are geometric estimates, not measured recognition
>       rates. Validate with a real person at the real distance.
> ```
>
> 它是**幾何推算**：假設人臉寬 16 cm、水平視角 110°（`ASSUMED_HFOV_DEG`，未實測）、
> 以及 48 px 的可用門檻。把這行當成「已量測的辨識距離」是誤讀。

**amd64（開發機）與 aarch64（Raspberry Pi 4）都成功取得 2304×1296。**
640×360 的幾何上限是 **1.1 m**、主碼流是 **4.0 m**——兩者都是同一個公式的輸出，
不是量測到的辨識率。真人實測的協定見 [辨識率量測](../../docs/RECOGNITION_MEASUREMENT.md)，
**尚未執行**。

#### 做法：純 Python 讀 channel 1，不用原生 helper

`okam_native.cs2` 內建純 Python 的 `read_video_frame()`（讀 channel 1、驗證
magic `55aa15a8`）。okam-watch 直接驅動它，把 elementary stream 依實際編碼
標示給 ffmpeg。**不需 vendor 函式庫、不需 libhybris。**

#### 原本為何失敗：原生 helper 只轉發 H.264

bridge 的 C helper (`hybris_connect.c` / `amd64_helper.py`) 是這樣寫的：

```c
if (header[4] == 0x10U || header[4] == 0x11U) {
    (*h265_frames)++;                          /* H.265：只計數 */
} else if (inspect_h264_payload(...)) {
    write_stdout(payload, length);             /* 只有 H.264 會轉發 */
}
```

**這台相機在每個試過的 substream 都送 H.265。** 在 Pi 上以可用的 libhybris
堆疊實測，helper 回報：

```json
{"connected":true,"connect_state":3,"authenticated":true,
 "h264_frames":0,"h265_frames":683}
```

連線、認證、串流全部成功，**683 個 H.265 幀送達但被丟棄**，所以 ffmpeg 收不到
任何東西、helper 判定失敗。

> 這表示 bridge 交接文件中「channel 1 不傳送影像幀」的說法，對這台相機而言是
> **誤判** —— 幀有送達，只是編碼是 H.265 而程式只轉發 H.264。

#### 兩個必須先滿足的條件

| 條件 | 說明 |
| --- | --- |
| **先喚醒** | 電池門鈴會休眠。不喚醒就串流，helper 的 `connect_state` 是非 ONLINE 的 7；先喚醒則為 3 且認證通過（實測） |
| **餵 `client_id` 而非虛擬 uid** | `resolve_client_id()` 轉換後的值才對。餵原始 uid 會得到非 ONLINE 狀態 |

#### libhybris 堆疊：已建置完成但不必要

本專案已在 Pi 4 上從零建置完整的 aarch64 原生堆疊（libhybris + AOSP bionic +
android stubs + 原廠 `.so`），probe 確認 11 個符號全部解析。**但純 Python 路徑
不需要它**，該堆疊目前僅作為診斷用途保留（`~/okam-out`）。

唯一的額外發現：`libvp_log.so` 的 P2P 日誌需要 Java 層呼叫 `setP2pLogFile`
才會輸出，所以原生路徑的失敗原因從日誌看不出來 —— 這也是改用純 Python 的
理由之一。

### Raspberry Pi 4 推論延遲（實測）

| 階段 | Pi 4 | i5-12500H |
| --- | --- | --- |
| YuNet 偵測 @640×360 | **60.9 ms** | 6.4 ms |
| YuNet 偵測 @2304×1296 | **830.7 ms** | 138 ms |

> ⚠️ **證據狀態（2026-09-25 文件稽核補註）：i5 那一欄可查，Pi 4 那一欄不可查。**
> i5 的數字與 `research/face-bench/results_latency.json` 一致；**Pi 4 的 60.9 / 830.7 ms
> 在倉庫裡沒有任何產物**（全樹 grep 只找到這張表），所以它是「執行者當時的觀測」，
> 不是可重現的基準。要引用請先補上量測腳本與輸出。

約慢 10 倍，符合 Pi 4 與 i5 的差距。**以一天 37 筆事件計，即使直接餵全解析度
也只需約 1 分鐘 CPU/日** —— Pi 4 足夠。

> 最佳化空間：先在縮圖上偵測（61 ms）、再從全解析度裁切該區域抽取特徵，
> 可省下約 13 倍。目前未實作，因為效益在這個事件量下不明顯。

### ⚠️ 相機不耐連續連線

實測：連續兩次 `doctor` 之後，相機連續拒絕 session 達 3.5 分鐘
（`camera did not establish a native P2P session`，4/4 嘗試失敗）。

橋接的交接文件也明載：*「相機的認證／啟動結果會隨狀態與快速重連而變化…請用
**休息過的相機、一次一個 session** 測試。」*

因此 `lib/session.py` 內建 **45 秒的最小連線間隔**（`MIN_SECONDS_BETWEEN_SESSIONS`）。
除錯時請耐心，短時間內反覆重連只會讓相機更久不回應。

## 隱私控制（2026-09-20 基線）

三項與個資有關的行為，都設定在 `config.json`，且都有測試釘住：

| 控制 | 設定 | 行為 |
| --- | --- | --- |
| 告警與摘要**不附人臉圖** | `notify.include_photo: false` | 立即警報與每日摘要都只送文字；照片留在 Pi 上、在登入之後 |
| captures **隨事件到期刪除** | 沿用 `retention_days`（14 天） | `purge` 刪除事件時一併刪除其檔案；`sweep_captures` 另外清掉**沒有任何事件指向**的孤兒檔 |
| 日誌**不寫完整相機 UID** | `mask_event_id()` | 事件 id 形如 `<kind>_<UID>-…`，寫入日誌時只留 UID 前 4 碼 |

**為什麼 `include_photo` 要寫兩次**：這個開關原本只作用在立即警報上，每日摘要仍然
每天附一張人臉出去——等於關了等於沒關。現在摘要也吃同一個開關，而且 `okam-watch digest`
的 dry run 會直接說 `photo withheld`，讓「設定有沒有生效」可以當場看見，不必真的送出去才知道。

**關於 captures 的準確說法**：實測 2026-09-20 的正式資料是 **48 個檔案、48 個都被事件指向、
0 個孤兒**，所以它並不是「無上限堆積」。真正的破口是**潛在的**：截圖先寫檔、事件列後寫入，
中間失敗就會留下永遠不會被刪的檔案，而先前的程式沒有任何機制處理它。

### ⚠️ 相機同時只服務一個客戶端，而讓路的是這一側

手機的 CloudIris App 也是同一個相機的 P2P 客戶端，而**相機一次只服務一個**。
2026-09-20 實測：watcher 握著相機時，手機連一個 CGI 都寫不出去（`writeCgi failed`）、
SD 清單讀不到；**把 watcher 停掉後，手機立刻恢復正常，其他什麼都沒改**。
反過來，手機在播放或下載時，這裡的連線也會被拒。

因為 watcher 是**雲端優先**（雲端事件日誌可用時根本不碰相機），讓路對它的代價很小；
不讓路的代價卻全落在人正在看的那支手機上。所以 `lib/session.py` 現在多了
**忙碌退避**：

* 連線被拒時啟動冷卻，**60 秒起、每次加倍、上限 300 秒**（`BUSY_BACKOFF_*`）。
* 冷卻期間的 `connect()` **立即失敗**（`CameraBusyError`），不再花四次嘗試、三分鐘
  去重新確認同一件事。
* 連線成功即歸零，相機閒著時一切照舊。
* `okam-watch run` 收到 `CameraBusyError` 時**等到冷卻結束**再說，而且**不發
  「相機失聯」告警**——相機忙著服務別人不是故障，警報要留給真的失聯。

單次連線的嘗試次數也從 4 次降為 2 次：在「一次一個 session」的相機上，連四次
快速重試只是把拒絕延長。

---

## 安裝

需要 `opencv-contrib-python`（YuNet/SFace）與 `numpy`：

```bash
python3 -m venv .venv-watch
.venv-watch/bin/pip install opencv-contrib-python numpy
```

模型（YuNet + SFace，**MIT / Apache-2.0**）由 `research/face-bench/` 取得：

```bash
.venv-face/bin/python ../../research/face-bench/bench_latency.py   # 會下載模型
```

> 刻意**不使用** InsightFace 的 `buffalo_*` 權重：那是「僅限非商業研究用途」的授權。
> YuNet + SFace 的授權乾淨，且在本機實測**更快**（28 ms vs 52 ms）。

---

## 設定

```bash
cp config.example.json config.json
$EDITOR config.json
```

`config.json` 已 gitignore。**相機憑證不要寫進設定檔**，改用環境變數或憑證檔：

```bash
export OKAM_CAMERA_UID='<你的裝置 UID>'
export OKAM_CAMERA_PWD='<你的裝置密碼>'
export OKAM_WAKE_KEY='<喚醒金鑰>'
export OKAM_WAKE_SECRET='<喚醒密鑰>'
```

---

## 使用

### 1. 先跑 doctor（這一條是生死線）

```bash
.venv-face/bin/python okam-watch doctor
```

它會逐一嘗試 `snapshot.cgi?res=0..3` 與主碼流，回報**實際可用的最佳解析度**與
**對應的可辨識距離**。若這裡拿不到 640 寬以上，後續都不用談。

### 2. 建立名單

```bash
.venv-face/bin/python okam-watch enroll \
    --name "家人A" \
    --image ~/photos/a1.jpg --image ~/photos/a2.jpg \
    --consented-at "2026-09-12" \
    --consent "本人同意提供照片供居家安全辨識使用"
```

- `--consented-at` 是**必填**：生物特徵範本的持有依據必須與範本一起記錄。
- 入庫用的品質閘門與即時流量**完全相同**。用美照入庫、再用 50 px 的走廊截圖比對，
  是自製名單最常見的失敗原因。
- 建議每人 3-5 張、涵蓋不同光線與角度。
- 入庫後注意 `similarity_to_existing`：過低代表可能是不同人，或分佈差異過大。

```bash
.venv-face/bin/python okam-watch gallery          # 檢視與稽核
.venv-face/bin/python okam-watch gallery --remove <person_id>
```

### 3. 測試單次循環（預設不發送）

```bash
.venv-face/bin/python okam-watch once             # 觀測模式
.venv-face/bin/python okam-watch once --notify    # 真的發送
```

會印出每個階段：偵測數、可用數、比對結果、規則判定。

### 4. 常駐

```bash
.venv-face/bin/python okam-watch run --dry-run    # 先觀察一段時間
.venv-face/bin/python okam-watch run              # 正式
```

### 其他

```bash
.venv-face/bin/python okam-watch explain          # 顯示目前生效的規則
.venv-face/bin/python okam-watch digest           # 預覽待寄彙總（不發送）
.venv-face/bin/python okam-watch digest --send    # 真的寄出
```

### 5. 網頁介面與帳號

```bash
.venv-face/bin/python okam-watch web          # 預設 0.0.0.0:8787
```

網頁分成**看**與**改**兩層，兩層各自獨立把關：

| | 看（GET） | 改（POST） |
| --- | --- | --- |
| 條件 | 該帳號有對應能力 | 有對應能力 **且** 來源在家庭網路上 |
| 外部連線 | 可 | 拒絕，只能檢視 |

外部連線只能看是刻意的：把「僅限內網」寫成一項能力的話，只要有人勾錯
一格，整個網際網路就能改你的告警規則。`needed` 表把每個頁面對應的能力
寫在一處；**表上沒有的頁面不是檢查很弱，是根本沒有檢查**，所以
`tests/test_users_page.py` 會驗證每個導覽頁都在表上。

#### 能力（10 項）

角色（role）只是**標籤**，真正決定存取的是能力清單，可在網頁上逐項勾選。
預設組合見 `okam-watch user roles`：`admin`（全部）、`viewer`（4 項唯讀）、
`operator`（唯讀 + 入庫 + 撤回同意）、`auditor`（看不到臉）。

改版時若某項能力被改名，帳號上不認識的能力名**會保留**，不會靜默失效。

#### 兩步驗證與登入碼

支援 TOTP（Google Authenticator 等）、備用碼、記住的裝置，以及把一次性
登入碼寄到 Email 或 Telegram。這三件事在設計上值得說明：

- **`/mfa` 不設能力限制。** 那是使用者管理自己第二因素的地方；要求某項
  能力才能保護自己的帳號，會正好鎖住最需要保護的人。
- **關閉兩步驗證要重新輸入密碼**，並清掉秘密、備用碼與記住的裝置。
- **一個 Email 只能屬於一個帳號。** 兩個帳號共用一個信箱，等於互看對方
  的登入碼。這條寫在 `AccountStore.set_email`，所以 CLI 也擋。

#### 帳號管理頁（`/users`）

需要 `accounts.manage`。可以新增帳號、逐項調整能力、重設密碼、設定
Email、重設兩步驗證、停用／啟用、移除。四條規則：

1. **重設密碼後對方下次登入必須自己改。** 管理員知道這組密碼，所以它不能
   變成永久密碼。
2. **重設兩步驗證會通知本人並留下稽核。** 拿掉第二因素正是最不該安靜發生
   的事 —— 如果管理員不是受託做的，本人是唯一能察覺的人。
3. **最後一個能管理帳號的人不能被降權或移除。** 否則沒有人能再新增或重設
   任何帳號。
4. **不能停用或移除自己。** 那會當場結束自己的 session，只留下半套狀態。

改 Email 也算資安事件：那是登入碼的投遞管道，改它等於改道，因此一樣通知
與記錄（新舊位址都記，位址不是憑證）。

**稽核涵蓋兩條路徑。** 網頁的每一次變更都會寫入稽核，CLI 也是 ——
CLI 曾經完全不寫，於是 `user add evil --admin`、用完 `user remove evil`
在稽核頁上不留痕跡：有 SSH 的人就能無聲地改帳號。`tests/test_cli_audit.py`
用一張動作表要求每個會改變狀態的動作都留下紀錄，這樣以後新增動作漏寫會
讓測試變紅，而不是靜靜地放行。

CLI 對應指令：

```bash
okam-watch user list                      # 含 2fa 狀態與 Email，看得出誰還沒設
okam-watch user add carol --admin --generate
okam-watch user caps carol --role operator
okam-watch user email carol carol@example.com   # 或 --clear
okam-watch user passwd carol --generate
okam-watch user show carol
```

> **共同的 Telegram 通道。** 登入碼的 Telegram 通知只有一個 `chat_id`，所以
> 所有帳號的登入碼都落在同一個對話裡。要分開就必須為每個帳號設定 Email ——
> `user list` 的 `(not set)` 就是在指出這件事。

### 6. 名單照片管理（`/gallery`）

名單頁上每個人都有自己的照片格：看得到每一張、加照片、刪掉某一張、換掉某一張，
以及重新訓練。

#### 「重新訓練」在這裡是什麼意思

**這個專案沒有訓練。** SFace 是固定的預訓練模型，比對是對同一個人的所有模板取
最大相似度。所謂重新訓練，是**從保留的照片裁切重算這個人的模板** ——
重跑偵測結果的取特徵與清晰度檢查。

它做得到與做不到的事，差別很重要：

| | 能不能 |
| --- | --- |
| 重新取特徵 | ✅ **完全相同**。存下的是當初算特徵的那個 112×112 對齊裁切，所以在同樣的像素上做同樣的運算，不是重新偵測（重新偵測可能落在不同的框，悄悄產生不同的模板） |
| 重新檢查清晰度 | ✅ 閘門本來就是在對齊裁切上量的 |
| 重新檢查臉部大小與角度 | ❌ 那兩項來自原始畫面，而原圖沒有留。所以入庫時就把它們記在每一張上，讓當初的判定仍然可以事後查核 |

#### 存的是什麼

**存對齊後的人臉裁切，不是原始照片。** 理由有兩個：裁切正是模板的來源，所以
重算是精確的；而且它不含背景、旁人與 EXIF，112×112 也小得多。

> **同意範圍。** 同意紀錄寫的是「臉部用於門口辨別」。留下人臉裁切比只留特徵向量
> 更進一步 —— 這是以資料控制者身分要決定的事，介面不會替你決定。撤回同意**不會**
> 刪除照片（那是「停止比對」，紀錄與照片都留著）；要真正刪掉用
> `okam-watch gallery --purge <id>`，它會連同裁切與縮圖一起刪。

#### 資料格式

`gallery.json` 是 version 2：每個人在 `samples[]` 裡有每一張照片的紀錄
（來源、時間、裁切路徑、狀態、當初量到的尺寸與清晰度），特徵則放在
`embeddings.npz`，**以 `sample_id` 為鍵**。

這是刻意的。version 1 每個人存一個矩陣，旁邊一個平行的來源清單，兩者只因為
「順序一樣」而對應。那只在「只能往後加」的時候安全；一旦可以刪除或取代某一張，
差一格就會把一個人的臉算成另一個人的，而且**不會有任何東西看起來壞掉** ——
只是比對變差，或別人被認出來。所以特徵掛在樣本上：這個問題在格式裡不存在。

version 1 的名單在第一次載入時自動遷移，**不會丟掉任何模板**。舊模板沒有裁切
（當初就沒留），因此重新訓練時原樣保留，介面會寫明有幾張是這樣。

#### 一條規則

刪光一個人的照片，**人還在名單上，只是不再匹配任何人**，同意紀錄原封不動。
停止比對要用「撤回同意」，那是另一件事。

### 7. HTTPS（瀏覽器說「不安全」時）

Chrome 對**任何 HTTP 頁面**都顯示這個標籤，它不是偵測到問題。但在這個介面上
明文的後果比一般網站重，因為：

* 登入時**密碼是明文送出的**；
* **session cookie 有效期 12 小時**（MFA 待驗證 cookie 1 小時），抓到就能用，
  **不需要密碼、不需要 TOTP**；
* 而且用偷來的 cookie 從內網進來的人，`is_remote()` 會判定他是內網 ——
  所以他**不只能看，還能改設定、管理帳號**。內網規則擋的是外面來的人，
  不是內網裡的人。

實際威脅是「**知道 WiFi 密碼的人**」。

#### 做法：自己的 CA

```bash
tools/okam-watch/make-tls-cert.sh                    # 產生到 ~/okam-watch/tls
tools/okam-watch/make-tls-cert.sh --force            # 只重簽伺服器憑證
```

然後在 `config.json`：

```json
"web": { "host": "0.0.0.0", "port": 443,
         "tls": { "cert": "/home/pi/okam-watch/tls/server.crt",
                  "key":  "/home/pi/okam-watch/tls/server.key" } }
```

`deploy-pi.sh` 產生的 service unit 已含 `AmbientCapabilities=CAP_NET_BIND_SERVICE`，
所以非 root 的服務可以綁 443。之後網址是 **`https://raspberrypi.local`**，不用打埠號。

**為什麼是自己的 CA 而不是自簽憑證**：單純的自簽憑證會得到和沒有憑證一樣的
攔截頁面，什麼都沒解決。重點在 CA —— 把 `ca.crt` 在每台裝置裝一次，之後**這把
CA 簽的每一張憑證都受信任**，包括到期後重簽的那張。這就是為什麼重新簽發不需要
在裝置上重裝任何東西。

伺服器憑證簽 **825 天**，不是更長：Apple 對使用者安裝根憑證簽發的 TLS 憑證上限
就是 825 天（mkcert 用同一個數字）。簽更長會在 Android 與桌面 Chrome 正常、
在 iPhone 上失敗 —— 那是最糟的失敗方式，因為它在你好不容易測試過的那台機器上
看起來沒事。CA 本身不是 TLS 憑證，簽 10 年。

#### 裝置端安裝（每台一次）

`ca.crt` 是**公開憑證**，可以隨意複製；`ca.key` 不是，它留在 Pi 上（0600）。

| 裝置 | 步驟 |
| --- | --- |
| Android / MIUI | 把 `ca.crt` 傳到手機 → 設定 → 密碼與安全性 → 隱私 → **安裝憑證** → **CA 憑證** → 選檔案。之後 Chrome 直接信任。**Android 會一直顯示「網路可能受到監控」的通知，這是安裝使用者 CA 的必然結果，移除憑證才會消失。** |
| iPhone / iPad | 用 AirDrop 或 Safari 下載 → 設定會出現「已下載描述檔」→ 安裝 → **然後還要**去 設定 → 一般 → 關於本機 → **憑證信任設定** → 把它設為開啟。少了最後一步不會生效。 |
| Windows / Chrome | 雙擊 `ca.crt` → 安裝憑證 → 本機電腦 → **受信任的根憑證授權單位**。Chrome 用系統信任庫，所以這樣就夠。 |
| 只想確認連得上 | `curl --cacert ca.crt https://raspberrypi.local/ -o /dev/null -w '%{http_code}\n'` |

用**名字**（`raspberrypi.local`）而不是 IP：avahi 已在 Pi 上跑，而且憑證不會因為
DHCP 換 IP 就失效。憑證的 SAN 同時含 `raspberrypi.local`、`raspberrypi` 與
`<PI_IP>`，所以兩個都通。

#### ⚠️ 不要改用反向代理或隧道

**在這台主機上終結 TLS 的代理會讓「僅限家庭網路」那層保護失效。** 請求會從
`127.0.0.1` 進來，`is_remote()` 判定為內網，於是任何從外面進來的人都能改設定
—— 而服務同時上了公開網際網路。那是最糟的組合。

要從外面用就用 **Tailscale**：它的 `100.64.0.0/10` 被明確列為 remote，所以
寫入仍然被擋住，這正是原本的設計意圖（在外面看得到，改設定要在家裡）。

### 8. 用主碼流補照片（`capture`）

```bash
okam-watch capture --person PersonA                 # 只報告，不入庫
okam-watch capture --person PersonA --enroll --out ~/captures/PersonA
okam-watch capture --seconds 40 --keep 8 --enroll --person PersonB
```

站在門鈴前自然移動，它會連續取樣主碼流、對每個時間點跑品質閘門，保留**最好的
幾張**（依 `臉寬 × 清晰度` 排序，每 `--min-gap` 秒最多留一張，避免六張同一個瞬間），
最後整批交給 `gallery.add_samples()` —— 也就是說入庫前會**再過一次閘門**。

#### 為什麼不用雲端事件快照

雲端相簿的事件快照是 **640×360**，而主碼流是 **2304×1296**（同一個人在同樣距離，
臉大 3.6 倍）。這不只是「小一點」：

| | 自己人之間的相似度 |
| --- | --- |
| 主碼流模板（名單上既有） | PersonB **0.723**、PersonC **0.657** |
| 640×360 事件快照 | PersonB **0.270**、PersonD **0.264** |

同一批 640×360 的照片，**同一個人**彼此只有 0.27。而且它們對「自己資料夾那個人」
的相似度是 0.15–0.39，全部低於 0.55 的比對門檻 —— 通過品質閘門，但特徵沒有代表性。
（配對是取**最大值**，所以加進去不會讓那個人變難認，只是沒有幫助。）

另外雲端事件的 OSS 簽名 URL **在事件後 30 天失效**，API 不會重簽，所以過期的
事件也無法重新以更高解析度取得。

#### 新的人要先建檔

`--person` 只接受已在名單上的人（名稱或 person_id）。新的人要走 `/enroll`，因為
那才會要求填同意紀錄。

### 9. 量測辨識率（`protocol` 與 `measure`）

這兩個不是服務的一部分，是**量測工具**：它們回答「這個走廊、這些距離下，
到底看不看得見、認不認得出來」，不參與告警。

```bash
# 引導式實測：帶著受試者走完各距離與角度，產出含門檻掃描的報告
.venv-face/bin/python protocol -c config.json --subject <person_id> --save-crops

# 不碰相機，先驗證設定與站點規劃
.venv-face/bin/python protocol -c config.json --subject <person_id> --dry-run

# 連續取樣：回答「接下來 N 分鐘看到什麼」
.venv-face/bin/python measure -c config.json --duration 60 --interval 3 --label "3.0m-正面"
```

| | `protocol` | `measure` |
| --- | --- | --- |
| 地面真值 | 引導式站點，每筆都有 | `--label` 整場固定 |
| 記錄內容 | 本人分數 **與** 冒名者分數 | 名單命中與否 |
| 輸出 | 逐站表格 + 門檻掃描（TAR/FAR） | 尺寸分布 + 拒絕原因 |
| 用途 | 決定門檻、回答「辨識率多少」 | 觀察、除錯 |

**執行前讀這三點：**

1. **相機要休息過。** 先跑 `okam-watch doctor`，不過就不要跑 —— 相機沒休息時
   跑只是浪費一次 session 額度。
2. **要量 FAR，名單至少兩人。** 只有受試者一人時沒有冒名者分數，
   門檻掃描的 FAR 欄位會是空的。
3. **一次跑完就好。** 預設 8 站 × 5 樣本約 4 分鐘的串流，不要連續跑第二次。

完整協定、判讀方式與同意要求見
[辨識率量測](../../docs/RECOGNITION_MEASUREMENT.md)。

---

### 10. 事件片段重判（`okam-clipworker`）

即時擷取判不出來時（退回 640x360、或偵測到臉但全部沒過品質閘門、或分數落在
0.45～0.55 之間），相機通常已經寫了一段 `_010` 事件短片。那段影片可以
2304x1296 回放數十張畫格，比一張即時畫格好得多——於是重判一次。

這件事由**另一個服務**做，看門狗只負責排隊：

```
okam-watch      判定不足 → clip_requests 插入一列（一個 INSERT，不碰相機）
okam-clipworker 取得最舊的 pending → 找回放 → 重判 → 寫回那一列
```

```bash
.venv-face/bin/python okam-clipworker run --once     # 跑一輪（除錯用）
.venv-face/bin/python okam-clipworker run            # 常駐（systemd）
.venv-face/bin/python okam-clipworker summary --days 7   # 觀察期報告
```

**預設是 `observe` 模式，只寫 `clip_requests`，不改事件、不發通知。**
原因寫在 [設計文件](../../docs/EVENT_CLIP_INTEGRATION.md) §5：看門狗的觸發條件
和相機的移動偵測是兩套系統，沒人量過兩者對不對得上。先收一週的資料
（`clip_delay_s` 分布、`no_clip` 比例、融合判定與即時判定不同的比例），
再決定要不要把 `clip_recheck.mode` 改成 `live`。

回放期間相機會拒絕連線，所以 worker 會在動手前把 `meta.blind_until` 寫成
「預計結束時間」，看門狗在那之前不發「相機失聯」告警（並在日誌寫明原因）；
結束時清除，並回報那段盲窗內有幾段事件短片。一次回放最久十分鐘一次
（`min_interval`），這是為了不讓重判把即時監控弄瞎。

---

## 判定邏輯

```
事件
  │
  ├─ 是否在禁止時窗（預設 23:00-06:00）？
  │     └─ 是 → 【即時通知】任何人（含名單與陌生人），受同人 30 分鐘冷卻
  │
  └─ 允許時段
        ├─ 陌生人        → 立即通知（`notify_stranger_in_hours=true`，預設）
        ├─ 低信心（接近門檻）→ 立即通知「身分不明」（沿用冷卻）
        └─ 名單人員      → 忽略（預設；家人回家是最吵且無安全意義的訊號）
```

> ⚠️ **與可行性研究的設計決定不一致（以程式為準）。**
> [可行性研究](../../docs/FACE_WATCHLIST_FEASIBILITY.md) 的設計表列的是「非名單（陌生人）
> 出現 → **每日彙總，不即時**」，但實作與 `config.example.json` 的預設是
> **立即通知**（`notify_stranger_in_hours: true`，見 §三段帶與 `lib/rules.py`）。
> 這是有意的產品選擇——門鈴的用途就是「有人來」——但兩份文件必須一起讀才不會誤解，
> 要改成彙總請把 `notify_stranger_in_hours` 設為 `false`。

**為什麼是固定時窗而不是統計基準**：專案自己的 297 筆事件中，23:00-06:00 只有
**1 筆**。一條固定時窗就涵蓋了幾乎所有夜間異常，而且沒有冷啟動問題。

**閾值方向**：安全上真正危險的錯誤是「陌生人被誤判成名單人員」（會抑制告警），
所以 `match_threshold` 偏嚴。寧可讓家人偶爾落入陌生人而進彙總。

### 取像：多框擇優，不是第一張

`_collect_and_decode` 會在同一次連線內收**最多 4 張**畫面（額外的框有自己 **2 秒**
預算，從第一張落地起算），交給 watcher 用同一個臉部引擎挑選：

1. 有**通過品質閘門**的臉 → 取其中「臉寬 × 清晰度」最大的
2. 都沒有 → 取最大的一張臉，**這樣事件記錄的是真正的拒絕原因**
   （`pose too extreme`），而不是「no face detected」—— 兩者是完全不同的句子

挑選邏輯由呼叫端以 `choose=` 注入，`lib/capture.py` 不知道引擎的存在。

**為什麼不是第一張**：一個人在門前幾秒內會轉頭、前傾、直起身，解碼器落在哪一瞬間
決定了特徵好不好。實測同一個人：第一張 0.463（低於門檻，被算成陌生人），
多框擇優後的那張 0.584。日誌會寫出它是怎麼選的：

```
picked frame 9,961 (gate-passing face) out of 3
```

**兩個輪詢間隔是分開的**：`poll_seconds`（預設 5）管雲端事件日誌（便宜的 HTTPS
呼叫），`camera_poll_seconds`（預設 30）只在雲端失敗而退回喚醒相機時使用。兩者
共用一個間隔的話，「改成每 5 秒輪詢」會在雲端出問題時變成「每 5 秒喚醒一次電池
門鈴」。

### 三段帶：0.55 / 0.63

```
相似度
  < 0.55          陌生人              → 立即通知（notify_stranger_in_hours）
  0.55 – 0.63     配對成功、信心不足   → 每日彙總，標記「需要人工檢視」
  > 0.63          確認的名單人員       → 忽略（notify_known_in_hours=false）
```

`low_confidence_band`（預設 0.08）就是中間那段的寬度，所以上界是
`match_threshold + low_confidence_band` = 0.63。

**中間那段不是理論上的禮貌，而是真實門鈴畫面實際落點。** 實測三次同一個人
站在同一台相機前：

| 情境 | 臉寬 | yaw | 清晰 | 比對結果 |
| --- | --- | --- | --- | --- |
| 路過 | 217px | 0.81 | 175 | **錯的人** 0.252 |
| 貼著鏡頭往下看 | 151px | 0.58 | 1441 | 對的人 0.463（**低於門檻**） |
| 站遠 1–1.5 m、正面 | 105px | **0.15** | 95 | 對的人 **0.584**（進彙總） |

三次的臉都夠大、兩次清晰度極高（1441、95），**決定分數的是姿態不是畫質**：
正面那張臉最小（105px）反而分數最高，因為鼻子水平偏移只有 −3.6px，而貼著鏡頭
那張偏移 +17.2px（俯視）。閘門在上表第二列拒絕它是**正確的** —— 那個特徵本來
就過不了比對門檻，放行只會讓它變成另一種失敗。

> **對照組很重要**：`RECOGNITION_MEASUREMENT.md` 的比例掃描量到本人 0.94–0.97，
> 那是在受控協定下、把主碼流影像縮小後得到的。真實門口畫面是 0.25–0.58。
> 兩者不矛盾 —— 差別在姿態與光線，而門鈴鏡頭裝得低，人多半是低頭或側身被拍。
> 這正是中間那段存在的理由：**「認出來了但不敢確定」需要一個去處**，而不是
> 被硬塞進「陌生人」（誤報）或「自己人」（漏報）。

### 是否通知熟人

`notify_known_in_hours=false`（預設）的理由是噪音：家人回家是這套系統最常見的
訊號，最忙的一小時有 51 筆事件，而它沒有安全意義。**禁止時窗內熟人仍然會即時
通知** —— 半夜有人進門正是「不該出現在這時刻」的情況，身分不改變這件事。

要打開的話建議同時把 `cooldown_seconds`（預設 1800）調長，否則一個下午會被
同一個人灌滿。

### 一個實務限制：停留的人才抓得到

相機是電池門鈴，會睡。事件要走完 相機→雲端→輪詢→喚醒→連線→開串流 才拿得到
畫面，而相機的串流啟動時間實測在 **2 秒到 55 秒之間跳動**（同一條未改動的路徑
量到 2.13s 與 54.66s 各一次）。成功辨識那次，事件到畫面隔了 59 秒。

所以：**停留的訪客（快遞、客人）抓得到，路過的人抓不到。** 這不是可以靠調參數
解決的問題 —— 相機只能拍「現在」。要抓路過的人只能常開串流（電池成本）或相機
端錄影後回放（SD 卡回放見 §10）。

**品質閘門的門檻是實測校準的，不是猜的**：

| 參數 | 值 | 依據 |
| --- | --- | --- |
| `max_yaw` | 0.55 | 正面臉實測 0.02-0.20；35-40° 側轉 0.52。曾用 0.38 而誤殺可用臉。**真實門口畫面驗證了這條線的位置**：yaw 0.58 → 特徵 0.463（過不了比對），yaw 0.15 → 0.584（過得了）。閘門與比對門檻彼此一致 |
| `min_face_px` | 48 | YuNet 在 36 px 偵測不到、45 px 可偵測 |
| `min_sharpness` | 40 | 112×112 對齊裁切的 Laplacian 變異數 |

---

## 已知缺口（未實作，非疏漏）

| 項目 | 狀態 | 說明 |
| --- | --- | --- |
| **Email 通知** | 未實作 | 專案決定先驗證 ntfy/Telegram。彙總文字已產生好，加 SMTP 是傳輸層改動 |
| **生物特徵範本加密** | 未實作 | 目前僅靠 0700 目錄 + 0600 檔案。無人值守服務無法持有互動式密碼，把金鑰放在密文旁只會製造虛假安全感。正解是 LUKS 或 OS keyring，屬部署層問題 |
| **反欺騙（PAD）** | 未實作 | 有人拿照片就能騙過系統。需多幀或多模型；單張 640×360 更難以防禦 |
| **法律前置條件** | 未完成 | 見下節 |
| **Raspberry Pi 上的主碼流** | **已驗證** | 2026-09-12 實測：amd64 與 aarch64（Raspberry Pi 4）都以純 Python 路徑取得 2304×1296（見上方「主碼流：可行」）。**不需要** vendor 函式庫或 libhybris |

---

## ⚠️ 法律前置條件（優先於所有技術工作）

法務部函釋 `法律字第10203502790號` 確認：自然人為**個人或家庭活動目的**（含保障居家
權益）**不適用個資法**。人臉**不是**個資法第 6 條的特種個資。

**但第 51 條的豁免救不了民事責任。** 台灣法院實務：

> **共用走廊／樓梯間在隱私權上多被認為「沒有合理的隱私期待」，攝影機仍會被判拆除。**
> —— 新北地院 114訴1029：法院明言公寓大廈走廊、樓梯間屬共用部分，「**自不存有可以合理
> 期待之隱私權**」，**隱私權請求駁回**；同判決命拆除是依**民法第 767 條中段、第 821 條
> （未經其他共有人同意占用共用部分）**，而該案賠的 **NT$80,000 是噪音侵害住居安寧**
> （同案原告Ａ０４因鄰居長期彈琴、吹笛而獲慰撫金），**不是隱私賠償**。
> —— 士林地院 114訴1489（**命拆除** + 各賠 NT$10,000；以比例原則認定「只錄音即可」）

**⚠️ 這裡有個容易弄反的重點：隱私權輸了，拆除照樣發生，而且理由更硬。**
「走廊沒有隱私期待」不等於「可以裝」——它只讓**隱私權**這條請求不成立。真正讓攝影機
被拆掉的是**共用部分的財產法**：未經區分所有權人同意就在共用牆面施工，請求拆除**不需要**
證明隱私受侵害。本專案的要求因此是**兩條都要滿足**：

1. **財產法**：安裝位置與牆面權屬要有授權依據（見下方第 3 點）；
2. **隱私／個資法**：即使走廊被認定為「非私密」，24/7 系統性辨識仍可能落入其他評價
   （比例原則、住居安寧、個資法第 19 條的特定目的），且**鄰居的同意可以撤回**。

**使用前必須確認：**

1. 相機拍攝的走廊是**專有部分**（自家室內）還是**共用部分**？
2. 視野內是否包含鄰居的門、或可識別鄰居出入的區域？
3. 相機是否裝在**共用部分的牆面**？（若是，需區分所有權人會議授權）

**若答案是「共用走廊」或「拍得到鄰居」：先調整鏡頭角度或加數位遮罩，再談功能。**

其他要求：名單僅含自願提供者、通知只寄給自己、不公開發布辨識結果、
設定保存期限（`retention_days`）。

> 本節為法源整理，**不是法律意見**。完整查證見
> [research/tw-privacy/](../../research/tw-privacy/TAIWAN_PRIVATE_SURVEILLANCE_FACIAL_RECOGNITION_REPORT.md)。

---

## 實測數據（本機，i5-12500H / WSL2 6 核）

| 階段 | 中位數 |
| --- | --- |
| YuNet 偵測 @640×360 | 6.4 ms |
| SFace 抽取 | 21.3 ms |
| **端到端／事件** | **52 ms** |
| cosine 比對 vs 100 人 | 0.01 ms |

一天 37 筆事件約需 **2 秒 CPU**。**CPU 不是瓶頸，影像解析度與電池才是。**

### 辨識率（比例掃描，已完成）

真實走廊背景、主碼流 2304×1296、同一張註冊照，逐距離縮放查詢臉：

| 距離 | 查詢臉寬 | cosine | 結果 |
| --- | --- | --- | --- |
| 0.5 m | 384 px | 0.969 | 命中 |
| 1.0 m | 192 px | 0.970 | 命中 |
| 1.5 m | 128 px | 0.954 | 命中 |
| 2.0 m | 96 px | 0.941 | 命中 |
| 2.5 m | 76 px | 0.962 | 命中 |
| 3.0 m | 64 px | 0.959 | 命中 |
| 4.0 m | 48 px | 0.941 | 命中 |
| 5.0 m | 38 px | — | **拒絕**（`face too small (42px < 48px)`） |

冒名者相似度 0.061–0.127，與命中者的間隙 **0.843–0.893**（門檻 0.55 落在間隙中）。

> ⚠️ **這是樂觀上限**：清晰、正面、無動態模糊、且查詢臉與註冊照同源再縮放。
> **真人實測尚未執行**。完整方法、偏誤說明與待執行的實測協定見
> [辨識率量測](../../docs/RECOGNITION_MEASUREMENT.md)。

重現指令：`tools/okam-watch/scale-sweep`；連續擷取量測：`tools/okam-watch/measure`；
引導式實測：`tools/okam-watch/protocol`。

---

## 檔案結構

```
okam-watch
├── okam-watch          # CLI 與服務主程式
├── okam-clipworker     # 事件片段重判服務（只排隊的是上面那支）
├── okam-sdclip         # SD 片段 CLI：list / get / analyse（通道 4 協定，見 §SD）
├── measure             # 連續取樣量測
├── protocol            # 引導式辨識率實測（逐站、含門檻掃描）
├── scale-sweep         # 合成比例掃描（已完成，見上表）
├── config.example.json
├── deploy-pi.sh        # 同步到 Pi 並安裝 systemd 服務
├── make-tls-cert.sh    # 自己的 CA + 伺服器憑證（給 HTTPS 用）
├── tests/
│   ├── test_totp_qr.py       # TOTP 標準測試向量 + QR 與獨立實作比對
│   ├── test_cli_audit.py     # CLI 的每一個變更動作都必須留下稽核
│   ├── test_loginwatch.py    # 登入告警訊息（含注入嘗試）
│   ├── test_users_page.py    # 帳號管理頁：真的開伺服器、真的送表單
│   ├── test_capture_retention.py   # 擷取幀的保存期限與清理
│   ├── test_cloud_event_ids.py     # 雲端事件 id 的解析與去重
│   ├── test_event_id_masking.py    # 事件 id 進日誌前必須遮蔽相機 UID
│   ├── test_gallery_photos_page.py # 名單照片頁
│   ├── test_gallery_samples.py     # 樣本入庫與持久化
│   ├── test_session_backoff.py     # 相機忙碌（state=8）時的連線退避
│   ├── test_web_tls.py             # 自簽 TLS 的 web 服務
│   └── test_clip_recheck.py  # 片段重判：遷移、佇列、速率限制、observe/live（136 項）
└── lib/
    ├── accounts.py     # 帳號、密碼雜湊、session、能力、MFA 資料
    ├── alarm.py        # 事件讀取（get_status.cgi / get_alarmlog.cgi）
    ├── audit.py        # 變更稽核（憑證值永不入庫）
    ├── capture.py      # 取像（snapshot / stream）+ doctor 探測
    ├── clipfetch.py    # 相機連線與回放重試（okam-sdclip 與 worker 共用）
    ├── clipjudge.py    # 回放畫格的偵測／比對／多框融合
    ├── clipworker.py   # 片段重判：佇列消費、盲窗、觀察期報告
    ├── cloudtrigger.py # 雲端事件觸發（取代 P2P 輪詢）
    ├── configio.py     # 設定寫回：驗證、原子寫入、備份
    ├── face.py         # 偵測 + 品質閘門 + 特徵抽取
    ├── gallery.py      # 名單：入庫、比對、持久化
    ├── loginwatch.py   # 登入成功／失敗／資安事件的通知文字
    ├── multipart.py    # 上傳解析（3.13 移除 cgi 後自己寫）
    ├── notify.py       # 分級通知（即時 / 彙總）
    ├── otpchannel.py   # 一次性登入碼（Email / Telegram），含節流
    ├── permissions.py  # 10 項能力、角色預設、導覽對應
    ├── qr.py           # QR 產生（自己寫，無額外依賴）
    ├── rules.py        # 時段規則與身分分類
    ├── sdclip.py       # SD 卡回放協定（channel 4，見 docs/P2P_SD_PLAYBACK.md）
    ├── session.py      # P2P 連線啟動與憑證解析
    ├── store.py        # SQLite 事件儲存、clip_requests 佇列與保存期限
    ├── stream.py       # 單一 session / 單一串流，隨取隨用（measure 與 protocol 共用）
    ├── totp.py         # TOTP（RFC 6238）、備用碼、記住的裝置
    └── webui.py        # 網頁介面（標準庫 ThreadingHTTPServer）
```

狀態目錄（`state/gallery/`）：

```
gallery.json      每人一筆，含 samples[]（每張照片的來源、裁切、狀態）
embeddings.npz    以 sample_id 為鍵的 128 維特徵
samples/<pid>/    每張照片的 112x112 對齊裁切
crops/<pid>.jpg   名單頁每個人代表臉（入庫時產生）
```
