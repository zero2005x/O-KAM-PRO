# Android App 資安稽核 — 2026-09-12

稽核對象：`com.okampro.replace`（`android-project/`）。
範圍：硬編碼機密、元件暴露面、網路安全設定、憑證儲存、日誌泄露、建置設定。

> 本文件的「修正」全部**經過建置驗證**（`assembleDebug` 與 `assembleRelease` 皆通過），
> 但**未在實機上執行驗證** —— 靜態與建置層面的結論不等於執行期行為已驗證。

---

## 0. 摘要

| 嚴重性 | 數量 | 說明 |
| --- | --- | --- |
| 中 | 4 | R8 未啟用、硬編碼喚醒金鑰（Android **與 5 個 Python 檔案**）、網路設定例外無效 |
| 低 | 3 | 日誌過度詳細、指標位址外洩、喚醒節點未驗證 |
| 已修 | **8** | 六項來自靜態審閱 + 一項由實機測試發現（§5.3）+ Python 工具金鑰（§7，實際 5 個檔案） |
| 已知未修 | 3 | 見 §4，皆有明確理由 |

**驗證層級**：全部修正通過**建置**驗證（§3）；R8 的執行期行為通過**實機驗證**（§5）
—— 在目標手機上完成登入 → 喚醒 → 預覽，**0 次崩潰**；Python 工具的四種憑證解析
路徑逐一實測（§7.4）。

**未發現**（這與發現同樣重要）：TLS 驗證繞過、WebView、世界可讀寫檔案、
命令執行、主要工具中的硬編碼裝置序號、硬編碼預設密碼 `<VENDOR_DEFAULT_PW>`。

**已處置**：`tools/_*.py`（31 個逆向 scratch 腳本，其中 24 個含相機識別碼）
已加入 `.gitignore`，見 §7.5。

---

## 1. 修正項目

### 1.1 R8/混淆未啟用（中）

**原狀**：`build.gradle.kts` 宣告了 `proguardFiles(...)` 但 `isMinifyEnabled = false`，
且 `proguard-rules.pro` 內已有實質規則（`-keep class com.vstarcam.**`）—— 顯示原本
就打算啟用，只是沒開。

**影響**：APK 保留所有類別名、字串與死碼；硬編碼常數更容易被萃取。

**修正**：`isMinifyEnabled = true` + `isShrinkResources = true`。

**實測效果**：

| | debug | release |
| --- | --- | --- |
| dex 檔數 | 11 | **1** |
| dex 總大小 | 19.9 MB | **2.60 MB** |
| APK | 11.1 MB | **3.4 MB** |

**正確性驗證**（R8 最怕誤刪 JNI 類別）：

| 檢查 | 結果 |
| --- | --- |
| `com.vstarcam.JNIApi` 是否保留 | ✅ 保留 |
| `ClientCommandListener` / `ClientStateListener` | ✅ 保留 |
| manifest 宣告的 7 個元件類別 | ✅ 全部保留原名 |
| 自有類別是否被混淆 | ✅ 是（`LoginActivity` 引用數 15 → 1） |

### 1.2 硬編碼喚醒金鑰（中）

**原狀**：`WakeClient.kt` 內 `ACCESS_KEY` / `SECRET_KEY` 以字面值寫死。

**這不是本專案的機密** —— 它們是原廠 FlutterAppSDK 內的公開常數，每台 Eye4/O-KAM
裝置都相同；寫死於公開 SDK 的喚醒金鑰本身就是原廠的設計缺陷（見
[SECURITY_ANALYSIS.md](SECURITY_ANALYSIS.md)）。所以把它們當機密處理是演戲。

**真正的問題有三個**：
1. 本 repo 成為這些常數的**另一個散布點**；
2. 原廠若輪替，必須改程式碼；
3. 散落各處，無單一可稽核的位置。

**修正**：移至 `android-project/secrets.properties`（**已 gitignore**），
由 `buildConfigField` 注入。附 `secrets.properties.example` 說明來源。
缺檔時建置**明確失敗並附指示**，而不是靜默帶入錯誤值。

**驗證**：

| 檢查 | 結果 |
| --- | --- |
| `app/src/` 內出現金鑰次數 | **0** |
| BuildConfig 是否正確注入 | ✅ `WAKE_ACCESS_KEY` / `WAKE_SECRET_KEY` |
| 建置缺 secrets.properties 時 | ✅ 明確失敗（已測試錯誤訊息） |

> **這個修正不做什麼**：金鑰仍然在 APK 裡（App 必須要有才能運作），
> 也仍然在 `tools/okam-doorbell/okam-doorbell` 等 Python 工具裡。
> **2026-09-25 更正：這句「未修正」已過期**——那些工具現在都改走
> `tools/lib/wake_credentials.py`，見本文 §7（同文件 §4 的「✅ 已修」才是現況）。

### 1.3 網路安全設定有無效例外（中）

**原狀**：

```xml
<domain-config cleartextTrafficPermitted="true">
    <domain includeSubdomains="false"><CAMERA_AP_IP></domain>
    <domain includeSubdomains="true"><GATEWAY_IP></domain>
    <domain includeSubdomains="true"><LAN_RANGE_10></domain>
    <domain includeSubdomains="true"><LAN_RANGE_172></domain>
</domain-config>
```

**兩個問題**：

1. **它根本沒作用。** Network Security Config 比對的是**主機名**；`<GATEWAY_IP>`
   是單一 IP 字面值，`includeSubdomains` 對 IP 沒有意義。它從未放行註解宣稱的網段。
   而且相機的 LAN 位址由 DHCP 決定，任何靜態清單都無法預測。
2. **它也不需要。** 相機是透過 **P2P 專有傳輸**與 LAN 的 **RTSP** 存取的 ——
   **兩者都不是 HTTP**，不受本檔管轄。App 內唯一的 raw socket（`WakeClient`）
   說的是長度前綴的二進位協定，也不是 HTTP。

App 內**全部** HTTP 客戶端（`cloud/` 套件）都只連 HTTPS 端點。

**修正**：移除整個例外區塊，只留 `base-config cleartextTrafficPermitted="false"`。
設定因此**更嚴格**，同時移除了錯誤的註解。

### 1.4 日誌泄露指標位址與過度詳細的協定內容（低）

**原狀**：`P2PClient` 多處記錄 `ptr=$ptr`（原生指標位址，ASLR 相關），
以及每次 CGI 的完整 ASCII（160 字元）與 hex（64 位元組）。

**影響評估**：這些 CGI **不含密碼**（裝置密碼走 JNI login，不進 query string），
只有 `name=admin` 這個公開預設使用者名稱與 SD 卡檔名。所以**不是憑證泄露**，
但指標位址與檔名不該出現在出貨建置的 logcat。

**修正**：
- 新增 `ptrLabel()`：debug 保留完整值（協定研究需要），release 輸出 `0x***`
- 詳細 ASCII/hex dump 以 `BuildConfig.DEBUG` 包覆

> **這項修正第一次做得不完整**，`RX raw` 那條漏了（它由 `rawRxBudget` 計數器控制，
> 不是 debug 旗標）。是**實機 logcat** 抓出來的，見 §5.3。

### 1.5 喚醒節點位址未經驗證（低）

**原狀**：`WakeClient` 直接連線伺服器回傳的 `node_ip`，沒有任何檢查。

**風險**：喚醒回應未經認證，而簽章用的 HMAC 金鑰是公開 SDK 常數，
所以被篡改的回應並非天方夜譚。被動過的 `node_ip` 可以讓手機去探測自己所在的網路。

**修正**：新增 `isPublicNode()`，拒絕 loopback、RFC1918、link-local、multicast、
CGNAT（100.64/10，`isSiteLocalAddress` 未涵蓋）與 IPv6 unique-local（fc00::/7）。

### 1.6 啟動圖示資源型別不符（建置時發現）

啟用 `shrinkResources` 後建置失敗，暴露出一個**既有缺陷**：

```
values/cloudiris.xml: Unexpected resource reference type; expected @mipmap/
<item name="ic_launcher" type="mipmap">@drawable/ic_cloudiris_legacy</item>
```

Android 要求資源別名的型別必須一致 —— mipmap 別名不能指向 drawable。
API 24-25 的啟動圖示路徑因此是壞的。

**修正**：把 legacy 向量圖移到標準位置 `mipmap-anydpi/ic_launcher.xml`
（`-v26` 與 `-v33` 會自動覆蓋），別名整個移除。
這正是 `design/cloudiris/README.md` 原本描述的意圖。

> 這個缺陷是被**建置驗證**找出來的，不是靜態閱讀。若只做原始碼審閱不會發現。

#### 1.6.1 後續：在真的 API 24 與 25 上驗證（2026-09-13）

修正之後仍然只有「資源型別合法」的靜態證據 —— `mipmap-anydpi` 裡放的是
`<vector>`，而 vector 當啟動圖示在 API 26 以前到底行不行，一直沒人實測。
補上了：x86_64 模擬器（無 KVM，走軟體模擬），Android 7.0（API 24）與
7.1.1（API 25），安裝的是 **release** APK（R8 + `shrinkResources` 之後，
不是 debug 版），但把 `lib/` 移除後重新簽章 —— 本 App 只帶 `arm64-v8a`
原生庫，x86_64 模擬器否則裝不上；圖示路徑不涉及原生庫，所以這個替換不影響
結論。

驗證方式不是「截圖看起來有圖」，而是讓裝置自己走 launcher 走的同一段程式：
用 `AssetManager.addAssetPath()` 掛上 APK、`Resources.getIdentifier()` 取得
`mipmap/ic_launcher`、`getDrawable()` 之後畫進 Bitmap 並統計像素。

| | API 24（7.0） | API 25（7.1.1） |
| --- | --- | --- |
| 解析到的資源 | `0x7f100000` | `0x7f100000` |
| Drawable 類別 | `android.graphics.drawable.VectorDrawable` | 同左 |
| intrinsic 尺寸 | 283×283 | 283×283 |
| 不透明像素 | 36864 / 36864 | 36864 / 36864 |
| 相異顏色數 | 123 | 123 |

`VectorDrawable` 是 **framework 原生類別**（不是 support library 的
`VectorDrawableCompat`），代表 API 24 的 platform 自己就吃得下這個檔案。
全部像素不透明且 123 種顏色，代表畫的是真的圖而不是空白點陣圖。
API 25 的結果同時證明 `mipmap-anydpi-v26` 的 `<adaptive-icon>` **有被正確
排除** —— 若被選中，API 25 沒有 `AdaptiveIconDrawable` 這個類別，inflate
會直接拋例外。

另外在 API 24 上以 `adb screencap` 目視確認 Settings → App info 顯示出完整
的 CloudIris 標誌。

#### 1.6.2 後來還是改成了 PNG，而且圖案也換了（2026-09-13 稍晚）

上表證明 vector **在這台機器的 framework 上**可行，但後來的檢查發現它其實有
兩個問題，都不是「framework 支不支援」：

**問題一：launcher 未必懂 vector。** API 24/25 的第三方 launcher 若把圖示轉成
`BitmapDrawable`（`((BitmapDrawable) icon).getBitmap()`），拿到 `VectorDrawable`
會失敗，結果通常是空白或預設圖示。這正是 Android Studio 從不把 vector 放進
legacy 欄位的原因。

**問題二：它填滿整個方形。** legacy launcher **不做遮罩**，全出血的方塊排在
其他 App 有造型的圖示旁邊會像一塊磚。這一條是 lint 在資源變成點陣圖之後才
檢查到的（`IconLauncherShape`）。

問題二解釋了為什麼**來源是設計檔而不是 VectorDrawable**：

| | 背景 | 用途 |
| --- | --- | --- |
| `design/cloudiris/cloudiris-icon.svg` | `<rect rx="24">` 圓角 | legacy |
| `app/src/main/res/drawable/ic_cloudiris_foreground.xml` + `@color/cloudiris_background` | 全出血 | adaptive（由 launcher 遮罩） |

兩者是同一個 108×108 座標系、同樣的 6 條路徑，差別只在背景。VectorDrawable
把圓角換成了 `M0,0H108V108H0Z`，因為 adaptive icon 的背景層**必須**全出血
—— 也就是說它本來就是為另一個欄位做的，拿來當 legacy 是用錯了資產。

現在的外觀：

```
mipmap-{m,h,xh,xxh,xxxh}dpi/ic_launcher.png     API 24-25，圓角方形
                                                （2026-09-25 更正：原文寫成
                                                {m,xh,xh,xxh,xxxh}，重複 xh、漏 h）
mipmap-anydpi-v26/ic_launcher.xml               API 26+，adaptive
mipmap-anydpi-v33/ic_launcher.xml               API 33+，adaptive + mono
```

**`mipmap-anydpi/` 必須真的不存在**：資源解析中 `anydpi` 勝過特定密度，留著
就會繼續選到 vector，PNG 永遠不會被用到。原本那個 VectorDrawable 已從 `res/`
與 repo 移除，因為它在兩個欄位都沒有位置。

**`android:roundIcon` 也移除了。** 它原本與 `android:icon` 指向同一個資源，
而那正是它最不該做的事：等於告訴顯示圓圖示的 launcher「這是我的圓圖示」，
然後給它一個方的。adaptive icon 本來就由 launcher 遮罩，API 26+ 沒什麼好宣告；
API 25 想要圓的 launcher 會自己對 `android:icon` 套遮罩。

PNG 由 `android-project/tools/make-legacy-icons.py` 從設計 SVG 產生，用
chromium 而非 ImageMagick（後者內建的 SVG 渲染器不處理橢圓弧 `A`，而這個
標誌幾乎都是弧線）。腳本自己驗證兩個實際發生過的錯誤：尺寸不對、以及不透明
比例不在 90–99% 之間（>99% 是全出血方塊，<90% 是圖畫得比畫布小）。

重新驗證（同一支裝置端程式，release APK）：

| | API 24 | API 25 |
| --- | --- | --- |
| Drawable 類別 | `BitmapDrawable` | `BitmapDrawable` |
| 不透明像素 | 34968 / 36864（94.9%，圓角透明） | 同左 |
| 相異顏色 | 3052 | 同左 |

**OEM launcher**：Xiaomi 21091116UG（MIUI / Android 13）的 `com.miui.home`
在最近使用畫面正確繪出圖示與標籤「雲瞳 CloudIris」。這驗證的是 API 33 的
adaptive 路徑；**API 24/25 的 OEM launcher 仍然沒有裝置可測**，但該路徑現在
是 `BitmapDrawable` 且自帶圓角，兩個失效模式都已消除。

> 仍未涵蓋：API 24/25 上的 OEM launcher（無此裝置）。

### 1.7 `java.util.Base64` 讓 API 24-25 直接崩潰（2026-09-13 發現）

`minSdk = 24`，但 `WakeClient.kt` 用了 `java.util.Base64` —— 那是 **API 26**
才有的類別。在 Android 7.0/7.1 上，喚醒相機的那一行會拋
`NoClassDefFoundError`：

```kotlin
val signature = Base64.getEncoder().encodeToString(mac.doFinal(...))
```

而且它**不會被接住**：`wake()` 的 `catch (e: Exception)` 接不到
`NoClassDefFoundError`，因為那是 `Error` 不是 `Exception`。使用者按下喚醒，
App 直接崩潰，而不是回報喚醒失敗。`MainActivity` 是從 coroutine 呼叫它的，
未捕捉的 `Error` 會往上冒到 scope 的 handler。

**修正**：改用 `android.util.Base64`（API 1 起就有），
`Base64.NO_WRAP` 對應 `java.util.Base64.getEncoder()` 的標準字母表、含補位、
不換行。

**等價性有驗證，不是「應該一樣」**：以 `WakeClient.sign()` 的相同建構方式
（鍵排序後 `key+value` 串接、HMAC-SHA1）算出簽章，在本機以
`java.util.Base64` 計算、在 API 24 與 API 25 裝置上以 `android.util.Base64`
計算，兩者逐位元組相同：

```
canonical = didTESTDID0001eventgetDeviceInfo
signature = JfuI47vbGckffgRRNPbJRlTJyNE=
```

**這個缺陷是被 lint 找出來的**（`NewApi`），不是靠閱讀。它也說明 §6 的
「lint 全項未執行」本身就是風險：這一條 lint 一跑就紅。
修正後 `NewApi` 數量為 0。

#### 1.7.1 修正後在實機上重跑（2026-09-13）

`android-project/sign-release.sh` 解析出的金鑰與裝置上的簽章者相符
（`e5e41972…`），所以是**就地升級、資料保留** —— 沒有重新登入，App 直接
用既有憑證連上相機。實機為 Android 13 / API 33 / arm64-v8a。

```
WakeClient: wake(did=AAC1-****)
WakeClient: wake status event=register  status=
WakeClient: wake status event=toDevice  status=sleep
WakeClient: wake status event=getStatus status=sleep
OKamPro  : wake status = null
```

**關鍵在於伺服器回了結構化的協定訊息。** 廠商的 `liteos-master` 若認為簽章
無效，不會回這些事件。所以 `android.util.Base64` + `NO_WRAP` 產生的簽章
**被真實伺服器接受** —— §1.7 的位元組等價性從「離線算出來一樣」升級為
「端到端可用」。

`wake status = null` 是因為拿到 status 之後等 node info 超過
`soTimeout=5000`（`Read timed out`）。這條路徑本來就是盡力而為：`wake()`
接住 `SocketTimeoutException`、回報失敗、繼續走 P2P，而 P2P 隨後連上並開始
串流。**與簽章無關**，而且可以證明無關 —— 在 API 33 上
`java.util.Base64` 與 `android.util.Base64` 產生完全相同的位元組，新舊程式
在這台手機上的行為必然一致。

| 檢查項 | 結果 |
| --- | --- |
| 就地升級、資料保留 | ✅ 無需重新登入 |
| 喚醒請求被廠商伺服器接受 | ✅ 回傳 register / toDevice / getStatus |
| 即時畫面 | ✅ 主碼流 2304×1296 |
| 截圖 | ✅ `DCIM/O-KAM/OKAM_20260913_135506.jpg`（87381 B） |
| 遙測 | ✅ `battery=100% fw=48.101.170.15`，SD 200777MB free |
| 串流穩定度 | ✅ `keep-alive: flowing=true` ×6、`flowing=false` ×0 |
| 崩潰 / ANR / dropbox | ✅ 0 / 0 / 0 |
| `NoClassDefFoundError`、`VerifyError` | ✅ 0 |
| 中斷連線 | ✅ `disconnected`，回到裝置清單，session 釋放 |
| 憑證外洩（§1.4） | ✅ logcat 中 wake 金鑰 0 次、密碼 0 次，`did` 仍為 `AAC1-` |

> `am start` 被拒（`not exported from uid 10368`）—— 這是**正確**的姿態，
> 不是缺陷：`MainActivity` 未匯出，只能從 launcher 進入。詳見 §1.2。

---

## 2. 未發現的問題（已主動檢查）

| 檢查項 | 結果 |
| --- | --- |
| TLS 驗證繞過（`TrustManager`、`HostnameVerifier`、`ALLOW_ALL`） | ✅ 未發現 |
| WebView / `setJavaScriptEnabled` / `addJavascriptInterface` | ✅ 完全未使用 |
| 世界可讀寫檔案（`MODE_WORLD_*`） | ✅ 未發現 |
| 命令執行（`Runtime.exec`、`ProcessBuilder`） | ✅ 未使用 |
| 硬編碼裝置序號 / UID | ✅ 未發現 |
| 硬編碼預設密碼 `<VENDOR_DEFAULT_PW>` | ✅ 未發現 |
| 硬編碼測試帳號 | ✅ 未發現 |
| 原生程式碼中的機密 | ✅ 未發現 |
| 明碼 HTTP 到公開網際網路 | ✅ 未發現 |
| 日誌直接輸出密碼 / token | ✅ 未發現 |

**元件暴露面**：manifest 中僅 `LoginActivity` 為 `exported="true"`，
其餘全部 `exported="false"`。`allowBackup="false"`。
`FwProbeActivity`（會轉發任意 CGI 到相機）與 `TestHarnessActivity` 已隔離在
**debug 來源集**，不會進入 release 建置 —— 且原始碼中有明確註解說明原因，
看得出來是先前已經修過的問題。

**憑證儲存**：`CredentialStore` 使用 `EncryptedSharedPreferences`（AES-256，
金鑰在 Android Keystore）。當 Keystore 初始化失敗時降級為**只存使用者名稱、
絕不存密碼** —— 降級是「你得重新輸入密碼」而不是「密碼以明文躺在磁碟上」。
這個設計是正確的。

---

## 3. 建置驗證

```bash
# JAVA_HOME 必須是絕對路徑或相對於「執行 gradlew 時」的目錄：
# 先 cd 再指定相對路徑會指向 android-project/android-project/…，
# gradlew 會以 "ERROR: JAVA_HOME is set to an invalid directory" 中止。
cd android-project
export JAVA_HOME="$PWD/tools/jdk21/current"
./gradlew :app:assembleDebug    # EXIT=0
./gradlew :app:assembleRelease  # EXIT=0（R8 + shrinkResources）
```

> **2026-09-25 稽核更正**：原文把 `export JAVA_HOME=android-project/tools/jdk21/current`
> 寫在 `cd android-project` **之前**，那會在 `cd` 之後失效（`gradlew:130` 直接中止）。
> 上為實際可執行的形式，與 [Android README](../android-project/README.md) 一致。

---

## 4. 已知未修項目（附理由）

| 項目 | 狀態 | 理由 |
| --- | --- | --- |
| `androidx.security:security-crypto:1.1.0-alpha06` | **未動** | 這是安全關鍵路徑上的 **alpha** 版依賴，上游長期未進 stable。但它是目前 `EncryptedSharedPreferences` 的唯一來源，替換等於重寫憑證儲存（改用 Keystore + 自行加解密），屬獨立工作。現有程式碼已妥善處理其初始化失敗路徑。**建議追蹤**。 |
| 金鑰仍在 Python 工具中 | ✅ **已修**（見 §7） | 三輪掃描共找到 **5 個**檔案硬編碼喚醒金鑰，已全部改為共用解析器。 |
| 未實施憑證綁定（pinning） | **未動** | 所有雲端連線為 HTTPS 且使用系統信任鏈，已可接受。Pinning 會增加憑證輪替時的維護負擔，對本專案的威脅模型收益有限。 |
| 喚醒金鑰仍在 APK 內 | **無解** | App 必須持有才能喚醒相機。把金鑰移出原始碼降低的是「散布」與「輪替」成本，不是萃取成本。**根本問題在原廠設計**（金鑰寫死於公開 SDK），已記錄於 SECURITY_ANALYSIS.md。 |

---

## 5. 實機驗證（2026-09-12）

**目標**：確認 R8 沒有破壞執行期行為。這是靜態審閱無法回答的問題。

### 5.1 安裝

| 步驟 | 結果 |
| --- | --- |
| `adb install -r app-release-signed.apk`（Kali debug keystore） | ❌ `INSTALL_FAILED_UPDATE_INCOMPATIBLE` |
| 原因 | App 首次安裝於 **08-29**，但本機 debug keystore 建於 **08-31** —— 原本是用 **Windows 端**的 keystore 簽的 |
| 改用 `C:\Users\<WIN_USER>\.android\debug.keystore` 重簽 | ✅ `Success`，**資料就地保留** |
| 安裝後 `pkgFlags` | `[ HAS_CODE ALLOW_CLEAR_USER_DATA ]` —— **已無 `DEBUGGABLE`**，確認是 release 建置 |
| 連線方式 | USB 的 `<SERIAL>` 為 offline；改用 **`<PHONE_IP>:5555`**（`ro.serialno` 確認為同一台） |

### 5.2 流程驗證

登入 → 喚醒 → 預覽，全程 **0 次崩潰**。

| 階段 | 證據 |
| --- | --- |
| 登入 | 啟動 `LoginActivity` 後自動前進至 `DeviceListActivity`（已存憑證生效），相機 `AAC1...CCKH` 正確列出 |
| 喚醒 + P2P | `client_connect result:1` → `connect(type=126) -> state=3`（ONLINE） |
| 認證 | `login(ptr=0x***, user=admin) -> sent=true` |
| 啟動直播 | `writeCgi("livestream.cgi?streamid=10&substream=2&") -> true` |
| 影像送達 | `RX ... channel=1 len=45513`（45 KB 幀） |
| 解碼 | `H264Decoder: creating decoder mime=video/hevc` → `c2.mtk.hevc.decoder`（**MediaTek 硬體解碼**） |
| 輸出 | `output format: 2304×1296`，`rendered frame #150` |
| 渲染 | `BufferQueueProducer fps=14.91`（符合相機 14.63 fps 規格） |
| 遙測 | UI 顯示「電量 93% · 充電中」→ `DeviceTelemetry` 的 CGI 解析正常 |

畫面經截圖確認：即時影像、`即時：2304×1296` 標示、全部按鈕與卡片、CloudIris 深色主題、
**啟動圖示**（§1.6 修正的資源）皆正常。

> **R8 最可能破壞的兩處都通過了**：view binding（整個 UI）與 JNI 邊界
> （`com.vstarcam.*` 的 18 個原生方法）。manifest 元件的類別名也被正確保留。

### 5.3 實機抓到靜態審閱漏掉的問題

**`RX raw` 的 hex 傾印在 release 仍然輸出。** 我當初只把 `TX raw` 關進
`BuildConfig.DEBUG`，`RX raw` 則由 `rawRxBudget` 計數器控制，**不是** debug 旗標 ——
靜態閱讀時我把它當成已受控。實機 logcat 直接顯示 `channel=1 len=45513 hex=55 aa 15 a8 …`。

已修正（加上 `BuildConfig.DEBUG &&`），重新建置、安裝、重跑，確認歸零。

**這是本次唯一由實機測試發現、靜態審閱未能發現的缺陷。**

### 5.4 修正後的執行期驗證

| 檢查 | 結果 |
| --- | --- |
| `FATAL EXCEPTION` 次數 | **0** |
| `RX raw` hex 傾印行數 | **0** |
| 指標位址泄露（`ptr=0x<數字>`） | **0**（只出現 `0x***`） |
| 喚醒金鑰出現在 logcat | **0** |

**§1.4 與 §1.2 的修正在實機上確認生效。**

### 5.5 未涵蓋

| 項目 | 說明 |
| --- | --- |
| 雲端相簿、SD 下載、對講 | 未逐一走完；本次驗證的是 R8 風險最高的路徑（UI + JNI + 解碼） |
| ~~API 24-25 的 legacy 圖示~~ | ✅ **已驗證**（§1.6.1）。API 24 與 25 模擬器上，release APK 的 `mipmap/ic_launcher` 解析為 framework 原生 `VectorDrawable` 並完整繪製。 |
| ~~OEM launcher 的圖示處理~~ | ✅ **已測**（§1.6.2）。實機 MIUI 正確繪出；API 24/25 的 OEM launcher 無裝置，但已改為 `BitmapDrawable` 消除該失效模式。 |
| 喚醒節點驗證（§1.5） | 本次喚醒成功，代表未誤擋正常節點；但**未測試惡意節點的拒絕行為** |
| 長時間穩定度 | 僅短暫操作，非長時間壓力測試 |

---

## 6. 未驗證事項

| 項目 | 狀態 |
| --- | --- |
| ~~**實機執行**~~ | ✅ **已完成**（§5）。在 `<SERIAL>` 上實測登入 → 喚醒 → 預覽，0 次崩潰。**§1.7 的 Base64 修正後又重跑一次**（§1.7.1）：就地升級、喚醒、主碼流 2304×1296、截圖、遙測，0 崩潰。 |
| ~~相機喚醒流程~~ | ✅ **已驗證成功**（§5.2）。但**只證明未誤擋正常節點**，未測試對惡意節點的拒絕行為。 |
| ~~圖示顯示（API 24-25）~~ | ✅ **已驗證**（§1.6.1、§1.6.2）。API 24/25 模擬器，release APK。legacy 欄位已由 vector 改為密度 PNG，裝置端解析為 `BitmapDrawable`（§1.6.2）。 |
| ~~OEM launcher~~ | ✅ **部分驗證**。MIUI（`com.miui.home`）在實機上正確繪出圖示，但那是 API 33 的 adaptive 路徑；API 24/25 的 OEM launcher 無裝置可測，不過 legacy 已是 `BitmapDrawable`，失效模式已消除。 |
| ~~`java.util.Base64` 在 API 24-25~~ | ✅ **已修**（§1.7）。原本會 `NoClassDefFoundError` 崩潰，且 `catch (Exception)` 接不到。等價性已在裝置上逐位元組驗證。 |
| ~~lint 全項~~ | ✅ **已處理**（123 項 → 0）。`./gradlew lint` 通過。真缺陷修掉（wakelock 無逾時、`clipToOutline` 只在 API 31+ 生效、未使用的 `READ_MEDIA_*`、`java.util.Base64`、備份／裝置移轉規則、15 個死資源等），其餘 6 類寫進 `app/lint.xml` 並逐條註明理由 —— 不是 baseline。詳見 §6.1。 |
| 雲端相簿 / SD 下載 / 對講 | ⚠️ **未走完**。本次只驗證 R8 風險最高的路徑（UI + JNI + 解碼）。 |
| 長時間穩定度 | ⚠️ **未測**。僅短暫操作，非壓力測試。 |
| `security-crypto` alpha 的執行期行為 | ⚠️ **未特別測**。登入流程顯示憑證讀寫正常，但未測試 Keystore 失敗的降級路徑。 |

### 6.1 lint：123 項 → 0（2026-09-13）

`./gradlew lint` 原本 **6 errors / 117 warnings**，而且因為 errors 而中斷，
等於沒有人會去看它。現在 **0**，指令通過。

#### 修掉的真缺陷

| 檢查項 | 問題 | 修法 |
| --- | --- | --- |
| `UnsafeOptInUsageError` ×6 | media3 的 `@UnstableApi` 未標註，lint error | `@OptIn(UnstableApi::class)` 於 `RtspPlayerActivity`；刻意選擇而非抑制 —— 若 media3 改簽名，這個檔案會編不過 |
| `WakelockTimeout` | `acquire()` 無逾時。`onDestroy` 會釋放，但這個 service 存在的理由就是 MIUI 會殺背景程式 —— 被殺就沒有 `onDestroy`，CPU 會一直醒著 | 15 分鐘逾時 + 5 分鐘續期（`acquire(timeout)` 於已持有的鎖上是重設逾時，不是第二次上鎖） |
| `UnusedAttribute` | `android:clipToOutline` 的 **XML 屬性**是 API 31+（方法才是 API 21+），所以 API 24-30 上圓角根本沒生效，而且沒有任何提示 | 改在程式裡 `binding.streamContainer.clipToOutline = true` |
| `ScopedStorage` | `WRITE_EXTERNAL_STORAGE` 宣告到 API 32，但 `CloudPhotoStore` 只在 `SDK_INT < 29` 走 File 路徑，29+ 走 MediaStore | `maxSdkVersion="28"` |
| `SelectedPhotoAccess` ×2 | 宣告 `READ_MEDIA_IMAGES` / `READ_MEDIA_VIDEO` | **直接移除**：原始碼中沒有任何 MediaStore 查詢、`openInputStream` 或選圖 intent，只有 insert（寫入不需要讀取權限）。少兩個權限，Android 14 的部分授權狀態也一併不存在 |
| `DataExtractionRules` | `allowBackup="false"` 在 Android 12+ **不阻止裝置間移轉**，而憑證庫含 `okam_prefs`（加密失效時的明文備援，同一組密碼） | 新增 `dataExtractionRules` + `fullBackupContent`，兩個通道都排除全部 |
| `UnusedResources` ×15 | 4 個 drawable、2 個與 `ci_accent`/`ci_purple` 同值的顏色、9 個字串，全部零引用 | 刪除 |
| `UseCompatTextViewDrawableXml` ×3 | — | 改用 `app:drawableTopCompat` / `drawableEndCompat` |
| `Autofill` / `LabelFor` / `TextFields` | `etDate` 是隱藏的狀態保存欄位（日期由 `DatePickerDialog` 選） | `importantForAutofill="no"`（真的修正）＋ 局部 `tools:ignore="LabelFor"` 附理由；`inputType` 由 `number` 改為 `date` |
| `Overdraw` ×8 | 根 layout 重複畫了主題 `windowBackground` 已經畫過的底色 | 移除 7 個重複底色；RTSP 的黑色改由 `Theme.CloudIris.Rtsp` 提供 |

#### 刻意不修，寫進 `app/lint.xml`

不是 baseline。baseline 以指紋記錄「那天看到這些」並永久靜音，沒有人會回頭
看，也沒有寫下理由。`lint.xml` 每一條都是帶理由的決定：

| 項目 | 數量 | 理由 |
| --- | --- | --- |
| `HardcodedText` + `SetTextI18n` | 49 + 17 | 單一語言（中文）的個人用 App，沒有第二語系也沒有翻譯流程。抽成資源只會給每個畫面多加一層間接。**代價：新增的硬編字串不會再被警告** —— 這正是它帶註解而非折進 baseline 的原因 |
| `GradleDependency` | 11 | 刻意的版本鎖。`compileSdk` 是 34，而 media3 1.4.1 是最後一條支援 34 的線；升級路徑是 compileSdk 35 遷移，不是改版號 |
| `ChromeOsAbiSupport` | 1 | 廠商 SDK 只有 arm64-v8a（`abiFilters` 也如此），x86_64 建出來的原生碼不能跑 |
| `NotifyDataSetChanged` | 1 | 每次查詢完成呼叫一次，不是每筆 |
| `UseCompoundDrawables` | 1 | 靜態列的外觀建議，改與不改畫出來一樣 |

### 建議下一步

1. ~~處理 media3 `UnsafeOptInUsageError`，讓 `./gradlew lint` 能過。~~
   ✅ 已完成。下一步是維持它綠：lint 現在是 0，任何新增的紅都是新問題。
2. ~~在 API 24-25 的裝置或模擬器上確認 legacy 圖示顯示。~~
   **2026-09-25 更正：已完成**，見本文 §1.6.1 與 §7 的 API 24-25 圖示驗證。
3. ~~把 §4 的 Python 工具金鑰硬編碼一併修正（同一套做法）。~~
   **2026-09-25 更正：已完成**（§7.2–§7.4；四個工具都改用
   `tools/lib/wake_credentials.py`，缺憑證時以 SystemExit 明確失敗）。


---

## 7. Python 工具的金鑰硬編碼修正（2026-09-12）

承 §4。把 Android 端同一套做法套用到 Python 工具。

### 7.1 影響範圍：比原先記錄的多兩個

初步掃描（模式 `tools/okam-*/okam-*`）找到 3 個檔案。改用完整掃描後發現**第 4 個**：

| # | 檔案 | 性質 | 如何找到 |
| --- | --- | --- | --- |
| 1 | `tools/okam-doorbell/okam-doorbell` | `WAKE = WakeCredentials(access_key="…", secret_key="…")` | 初次掃描 |
| 2 | `tools/okam-bot/okam-bot` | 同上 | 初次掃描 |
| 3 | `tools/_test_keys.py` | **不同性質**：暴力測試候選金鑰配對的腳本 | 初次掃描 |
| 4 | **`tools/okam-cli/okam`** | 同上（1） | **第二次掃描** |
| 5 | **`research/firmware/live_probe.py`** | 同上（1） | **第三次掃描** |

**實際是 3 個，找到 5 個。** 兩次漏找的原因不同：

- **第 4 個**漏在「猜檔名模式」：初次用 `tools/okam-*/okam-*`，而該檔名是 `okam`，
  不符 `okam-*`。
- **第 5 個**漏在「猜目錄」：修正範圍被我預設為 `tools/`，而它在 `research/firmware/`。

> 教訓：**用內容掃描，不要用檔名模式或目錄假設。** 前兩次掃描都給了看起來完整的答案。
> 第三次改成 `grep -rl <字面值>` 掃全專案才找齊。

### 7.2 設計：三個工具共用一個解析器，且與 Android 共用同一個檔案

新增 `tools/lib/wake_credentials.py`。解析順序：

```
1. 顯式參數        load_wake_credentials(access_key=…, secret_key=…)
2. 環境變數        OKAM_WAKE_KEY / OKAM_WAKE_SECRET
3. 屬性檔          $OKAM_SECRETS_FILE，否則 android-project/secrets.properties
                   ← 與 Android 建置讀同一個檔，兩邊不會漂移
4. 明確失敗        附三種設定方式的指示
```

**與 Android 共用同一個 `secrets.properties`** 是關鍵：金鑰只存在一個地方，
不會出現「App 改了、Python 沒改」的情況。

**惰性解析**：`WAKE = lazy_wake_credentials()` 而非在 import 時解析。
理由：這些工具在模組層建立 `WAKE` 常數，若在 import 時解析，缺少設定會讓
`--help` 直接變成 import error —— 那是最糟的失敗模式。改為首次使用才解析，
`--help` 仍可運作，真正需要時才給出完整說明。

相容性已確認：`wake_camera()` 只做 `credentials.access_key` / `.secret_key`
屬性存取，無 `isinstance` 檢查、無 `dataclasses.asdict/replace`，因此 duck typing 可行。

### 7.3 `_test_keys.py` 的處理方式不同

它不是「使用」金鑰，而是**測試哪一組金鑰有效**的探測腳本 —— 候選清單就是它的用途。
所以不能用同一招。改為：

- 候選清單由外部提供：`OKAM_KEY_CANDIDATES` 環境變數或 `--candidates <file>`
- **裝置識別碼**也一併外部化：`--did` 或 `OKAM_CAMERA_DID`
- 查詢日期改為 `--date`（原本寫死）
- 缺少輸入時明確失敗，且**不發出任何網路請求**
- 順帶修掉 `urllib.error` 未顯式 import 的潛在問題

### 7.4 驗證

| 檢查 | 結果 |
| --- | --- |
| 喚醒金鑰字面值在 `tools/`、`research/`、`docs/`、`android-project/app/src/` 的殘留 | **0** |
| 其他原廠 SDK 候選金鑰字串 | **0** |
| 四個檔案 `py_compile` | ✅ 通過 |
| 三個工具的 `--help` | ✅ 正常（不要求憑證） |
| 解析器四種路徑（檔案／環境／參數／缺失） | ✅ 逐一實測 |
| 殘餘位置 | 僅 `android-project/secrets.properties`（已忽略）與建置產物（已忽略）；`research/firmware/` 的 4 個命中皆為廠商韌體二進位本體，字串本來就在裡面且已忽略 |
| 無憑證時的行為 | ✅ 明確失敗並列出三種設定方式 |
| `_test_keys.py` 缺參數時 | ✅ 明確失敗，**不發網路請求** |

### 7.5 `tools/_*.py`：31 個 scratch 腳本，24 個含相機識別碼

掃描過程中發現，`tools/` 下有 **31 個 `_` 開頭的研究腳本**，其中 **24 個**硬編碼了
相機識別碼或手機序號：

```
_dump_lf.py  _dump_lf2.py  _final_fullres.py  _final_fullres2.py  _full_flow.py
_hook_aes.py  _hook_appcrypto.py  _hook_appcrypto_spawn.py  _hook_conscrypt.py
_hook_spawn2..5.py  _probe_anchor.py  _probe_anchor2.py  _probe_appcrypto.py
_probe_eyesign.py  _probe_eyesign2.py  _probe_ssl2.py  _spawn_getenv.py
_spawn_proxy.py  _test_events2.py  _test_fileid.py  _test_log_params.py
```

這些是逆向期間的一次性探測腳本。依本專案自己的規則（`research/reference/okam-ha-native/CLAUDE.md`
的 Security 章節：「Never add or commit credentials, camera identifiers, …」），
這是不符規定的 —— 而 `tools/` **不在 `.gitignore` 內**，所以它們會被提交。

**決定（2026-09-12）：加入 `.gitignore`，依 `_` 前綴的既有慣例認定為 scratch。**

```gitignore
tools/_*.py
```

與 `research/private/`、`research/analysis/` 同一處理。理由：這些是逆向期間為了回答單一問題
而寫的一次性腳本（ad-hoc Frida hook、CGI 探針、金鑰探測），本來就不是要維護的程式碼，
而它們大量內嵌相機識別碼與手機序號。

**實施前的影響評估**（避免忽略後才發現問題）：

| 檢查 | 結果 |
| --- | --- |
| `tools/_*.py` 總數 | **31** |
| 其中含裝置識別碼 | 24 |
| 不含識別碼但同屬 scratch | 7（`_frida_*`、`_test_d004/gateway2/pushfileid` 等） |
| **是否有文件引用它們** | **無**。唯一的引用是本文件 §7.5 的清單本身，且為純文字非連結 |
| 是否有 markdown 連結指向 | **無** |
| `tools/` 其餘仍被追蹤的檔案 | 約 46 |

規則以暫存 git repo 雙向驗證：3 個 scratch 正確忽略、8 個一般檔案（含
`tools/lib/wake_credentials.py`、`tools/okam-cli/okam`、`research/firmware/live_probe.py`）
未被誤傷。

**刻意記錄的後果**：這些檔案現在未被追蹤，全新 clone 不會有它們。它們是研究歷程的一部分，
本機仍保留。若其中任何一個日後成為值得保留的工具，**去掉底線前綴重新命名即可自動被追蹤**。

> 附註：`_test_keys.py` 在 §7.3 已清理過（移除金鑰與裝置識別碼），但它仍符合 scratch 慣例，
> 因此一併忽略。該次清理的價值在於本機檔案本身乾淨，不在於版控。

> 目標手機的序號以 `<SERIAL>` 取代：裝置識別碼依本專案規則不得提交（見 `research/reference/okam-ha-native/CLAUDE.md`）。
