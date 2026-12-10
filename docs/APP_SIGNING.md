# App 簽章（Android release）

> 本文記錄**目前實際的簽章狀態**、它為什麼是一個必須處理的風險、以及
> `android-project/sign-release.sh` 的用法與 keystore 取用方式。

---

## 1. 摘要：目前是什麼狀態

| 項目 | 現況 |
| --- | --- |
| 簽章方式 | **Android Debug 憑證**（`CN=Android Debug`） |
| 憑證 SHA-256 | `e5e4197221577137ab023428ba2a9b1d6ccc9db4ccaa5caaca6867398906df5c` |
| Keystore | `/mnt/c/Users/<WIN_USER>/.android/debug.keystore` |
| 別名／密碼 | `androiddebugkey` ／ `android`（公開的標準值） |
| Gradle signingConfig | **沒有**（`assembleRelease` 產出未簽章 APK） |
| 簽章腳本 | `android-project/sign-release.sh` |

也就是說：**這是一個用 debug key 簽的 release APK。**

這不是疏漏，而是一個已存在的約束 —— 手機上那個 App 就是用這把 key 簽的，
Android 不允許用不同 key 更新同一個 App。詳見 §4。

---

## 2. 為什麼簽章不是建置設定，而是獨立腳本

`app/build.gradle.kts` **刻意沒有** `signingConfig`。理由是：

> 簽章金鑰不是建置輸入，而是**已安裝 App 的身分**。

如果把 keystore 接進 Gradle：

1. 任何人跑 `./gradlew assembleRelease` 都會產出一個「看起來可以安裝、
   實際上會被 Android 拒絕」的 APK（如果金鑰不對）；
2. 密碼必須放在 Gradle 讀得到的地方；
3. 金鑰一旦混淆，錯誤要到**安裝時**才出現 —— 而那個錯誤
   （`INSTALL_FAILED_UPDATE_INCOMPATIBLE`）的復原方式是把 App 解除安裝，
   會連帶清掉 App 資料。

**這件事在本專案已經發生過一次。** 所以建置流程停在未簽章 APK，
由 `sign-release.sh` 套用身分，並且**在簽之前先比對裝置上的簽章者**。

---

## 3. 用法

```bash
# 1. 建置（產出未簽章 APK）
cd android-project && ./gradlew assembleRelease

# 2. 簽章（自動挑出與手機相符的金鑰）
./sign-release.sh

# 3. 安裝
adb install -r app/build/outputs/apk/release/app-release-signed.apk
```

輸出：`app/build/outputs/apk/release/app-release-signed.apk`

### 常用選項

| 選項 | 作用 |
| --- | --- |
| `--check-only` | 只說會用哪把金鑰、會不會相符，什麼都不寫 |
| `--no-device-check` | 不連裝置比對（沒有手機在身邊時） |
| `--ks <path>` | 指定 keystore |
| `--ks-alias <name>` | 指定別名 |
| `--ks-pass` / `--key-pass` | 指定密碼 |
| `--in` / `--out` | 自訂輸入與輸出路徑 |

### 它會做這四件事

1. **先找裝置** —— 找出**裝了 `com.okampro.replace` 的那台**
   （本機常同時接著第二台裝置，所以不是「第一台」而是「有裝的那台」）。
2. **讀出裝置上 App 的簽章者**，再從候選 keystore 中挑出**相符**的那把。
3. 對齊（AGP 產物通常已對齊，這裡是驗證而非重做）→ 簽章 → 驗證。
4. 印出憑證指紋，並明確說出**能不能就地更新**。

---

## 4. ⚠️ 兩個 debug keystore，只有一個能用

**這是本機最容易踩的坑。** 這台機器上有兩把 debug keystore：

| Keystore | SHA-256（前 32） | 來源 |
| --- | --- | --- |
| `~/.android/debug.keystore` | `0ead04d4964dd991eb53b0557c57a0ac` | 2026-08-31 **在 Linux 上第一次建置時自動產生** |
| `/mnt/c/Users/<WIN_USER>/.android/debug.keystore` | `e5e4197221577137ab023428ba2a9b1d` | Windows 時期（8/2），**手機上那個 App 就是這把簽的** |

用錯的那把，APK 會簽成功、驗證也會過，**但裝不上去**。

`sign-release.sh` 因此不按「第一個找到的」來挑，而是**回頭問裝置**：
讀出手機上 App 的簽章者，再挑相符的候選。找不到相符的就直接失敗並列出所有
候選，不會默默簽出一個不能裝的檔案。

> 若裝置不可用、又沒有明確設定金鑰，腳本會用第一個候選並**發出警告**。
> 這種情況下先跑 `--check-only` 確認。

---

## 5. Keystore 取用方式

解析順序（**先命中者勝**）：

| 順序 | 來源 | 說明 |
| --- | --- | --- |
| 1 | `--ks` / `--ks-alias` / `--ks-pass` / `--key-pass` | 命令列，最高優先 |
| 2 | `android-project/signing.properties` | 已 gitignore；範本見 `signing.properties.example` |
| 3 | `OKAM_KEYSTORE` / `OKAM_KS_ALIAS` / `OKAM_KS_PASS` / `OKAM_KEY_PASS` | 環境變數 |
| 4 | 自動偵測 `debug.keystore` | `~/.android/` 與 `/mnt/c/Users/*/.android/` |

`signing.properties` 的內容是**金鑰的位置**，不是金鑰本身：

```properties
keystore = /home/kali/.android/okam-release.jks
ks_alias = okam
ks_pass  = <store password>
key_pass = <key password>
```

```bash
cp android-project/signing.properties.example android-project/signing.properties
chmod 600 android-project/signing.properties      # 內含密碼
```

`signing.properties` 已列在 `.gitignore`；`signing.properties.example` 是進版控的範本。

---

## 6. ⚠️ 風險：金鑰只有一份，而且在 Windows 分割區上

**這是目前最該處理的問題。**

更新手機上那個 App 的唯一金鑰，只存在於
`/mnt/c/Users/<WIN_USER>/.android/debug.keystore`。而：

- `/mnt/c` 是 Windows 分割區 —— 重灌 Windows 或清掉使用者設定就沒了；
- 它是 **debug keystore**，密碼是公開的 `android`，任何拿到檔案的人都能簽；
- 9p 掛載讓它顯示為 `0777`（這是 WSL2 的已知現象，不是真實權限）。

**遺失的後果**：無法再更新手機上的 App，只能解除安裝後重裝，App 資料一併失去。

### 建議處置

1. **備份那把 keystore**，存到本專案之外的安全位置
   （至少兩份，其中一份離線）。
2. **考慮換成正式金鑰。** 但這是一個**有代價的決定**：
   換金鑰 = 必須先解除安裝手機上的 App = **App 資料會消失**。
   所以要在「還不介意清掉 App 資料」的時候做，而不是等到有真實設定之後。
3. 若決定換：產生金鑰、寫進 `signing.properties`、跑一次
   `adb uninstall com.okampro.replace` 再安裝。**這個順序不能顛倒。**

> 產正式金鑰的指令（`keytool`）與注意事項見 §7。

---

## 7. 產生正式金鑰（若決定更換）

```bash
keytool -genkeypair -v \
  -keystore ~/.android/okam-release.jks \
  -alias okam \
  -keyalg RSA -keysize 4096 -validity 10000 \
  -storetype PKCS12
```

- **有效期設長**：keystore 過期後就無法再用同一身分簽章。10000 天（約 27 年）
  是常見選擇。Google Play 要求至少到 2033 年。
- **兩個密碼分開設**，並存進密碼管理器。
- **備份 `.jks` 檔本身**，不是只備份密碼 —— 檔案沒了，密碼也沒有用。
- 別把 `.jks` 放進 repo：`.gitignore` 已涵蓋 `*.jks` 與 `*.keystore`。

---

## 8. 驗證簽章（不靠腳本）

```bash
# 這份 APK 是誰簽的
apksigner verify --print-certs app-release-signed.apk

# 手機上那個 App 是誰簽的
adb shell pm path com.okampro.replace        # 取得路徑
adb pull <path> /tmp/installed.apk
apksigner verify --print-certs /tmp/installed.apk
```

兩者的 **SHA-256 必須相同**，否則無法就地更新。

在 WSL2 上沒有原生 `apksigner` 時，可用 SDK 裡的 jar：

```bash
java -jar "$ANDROID_HOME/build-tools/<ver>/lib/apksigner.jar" verify --print-certs <apk>
```

`sign-release.sh` 會自己找原生 `apksigner`、SDK jar，或 Windows SDK 的 jar。

---

## 9. 可重現性（已實測）

這個流程是**逐位元組可重現**的：

```
./gradlew assembleRelease   →  app-release-unsigned.apk   md5 500f062f…
./sign-release.sh           →  app-release-signed.apk     md5 517ae404…
手機上實際安裝的那份                                        md5 517ae404…
```

`classes.dex`、`resources.arsc`、`AndroidManifest.xml` 與 5 個原生函式庫
在重建前後**完全相同**；簽章後的 APK 與手機上的那份**逐位元組相同**。
所以「簽章流程沒有被正確記錄」這件事本身，並未造成任何產物遺失。

---

## 10. 相關文件

- [JNI 綁定](JNI_BINDINGS.md) — 原生函式庫與原廠 App 版本差異
- [App 資安稽核](APP_SECURITY_REVIEW.md) — 建置設定與 R8
- [Windows → Linux 遷移](MIGRATION_LINUX.md) — 為何 `adb.exe` 是必要的
