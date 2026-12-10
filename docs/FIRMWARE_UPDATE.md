# 韌體更新機制研究（O-KAM Pro 官方 App → BMW1 相機）

> 研究對象：`com.okampro.oksmart` v3.0.35（Flutter AOT + JNI P2P SDK）
> 相機：BMW1 門鈴（mode 18），目前韌體 `48.101.170.15`
> 日期：2026-09-08　證據：官方 SDK PDF、libapp.so 字串、JADX 反編譯、線上實測

---

## 1. 結論摘要

官方 App 的韌體更新是「**雲端查版 → 下載 → 三選一投送 → 監控進度 → 重啟**」的流程：

```
① 讀目前版本      get_status.cgi (P2P/LAN) → sys_ver / app_version / is_upgrading
② 查最新版本      GET http://api4.eye4.cn:808/firmware/{目前版本}/cn   ← 已實測通過
                  新版 App 另有 POST /user/config/firmware/show（雲端帳號路徑）
③ 取得韌體檔案    http://{download_server}{download_file}，含 MD5 與 Size
④ 投送韌體（三種模式，依 getFirmwareUpdateMode 選擇）
   a. 相機自拉：   P2P CGI auto_download_file.cgi?server=&file=&type=&port=
   b. 手機本地伺服器：App 起 HttpServer，相機從手機 IP 下載（startServerForLocalDeviceUpgrade）
   c. P2P 二進位推送：client_send_binary_file(ptr, path, type) → JNIApi.sendBinaryFile
   （LAN 網頁模式另有 HTTP POST upgrade_firmware.cgi?next_url=rebootme.htm）
⑤ 監控進度        upgrade_progress / ipc_upgrade JSON；get_status.cgi is_upgrading
⑥ 重啟            reboot.cgi（LAN 版由 next_url=rebootme.htm 觸發）
```

**已實測驗證**：查版端點、下載 URL、MD5 全部可用（見 §3）。

---

## 2. 證據來源

| 來源 | 內容 |
| --- | --- |
| `research/analysis/sdk_docs/`（由 `FlutterAppSDK.zip` 解出） | 廠商官方 SDK 文件：`C系列cgi命令手册_v12_20231223.pdf`、`CGI Documentation0125.pdf`、`功能指令文档0125.pdf` |
| `research/analysis/dart/libapp.so` | App 主程式 Dart AOT，含 `firmware_manager.dart`、`system_update_logic.dart` 等類別與字串 |
| `research/decompiled/jadx/sources/com/vstarcam/` | `JNIApi.java`、`AppP2PApiPlugin.java`（MethodChannel → JNI 映射，不可混淆類別） |
| `android-project/.../jniLibs/arm64-v8a/libOKSMARTPPCS.so` | P2P 原生庫；`client_send_binary_file` 為真實導出符號 |
| 線上實測 | `api4.eye4.cn:808/firmware/*` 與 `doraemon.eye4cloud.com`（§3） |

關鍵靜態證據（libapp.so 字串表）：

```
/user/config/firmware/show        @0x74951c   新版雲端查版
/user/config/firmware/update      @0x81340a   新版雲端回報升級結果
http://api4.eye4.cn:808/firmware/ @0x44db4d   舊版查版主機
auto_download_file.cgi?server=    @0xa8d0f0   相機自拉 CGI
set_update_push_user.cgi          @0x42f6dc   推送用戶列表 CGI（與韌體無關，見 §5.5）
get_params.cgi? / sys_ver         @0x52127b / @0x65c460  版本查詢
startServerForLocalDeviceUpgrade  @0x3e4f59   手機本地 HTTP 伺服器投送模式
checkLocalDeviceFirmwareUpgradeUpgradeAndDownload @0x194c76
{"upgrade_progress":{"chn":      @0x8c03f6   升級進度 JSON
","filemd5": "                    @0x67ccf0   升級回報 body 的 md5 欄位
package:app_provider/manager/firmware_manager.dart @0x7d54b6
getFirmwareInfo / FirmwareInfo.fromJson / getFirmwareUpdateMode
```

---

## 3. 查版 API（已實測）

### 3.1 舊版路徑（SDK 標準，實測可用）

```
GET http://api4.eye4.cn:808/firmware/{currentVersion}/cn
```

`currentVersion` 來自相機 `get_status.cgi` 回傳的 `sys_ver`（系統韌體版本）。

實測（相機目前 `48.101.170.15`）：

```
$ curl "http://api4.eye4.cn:808/firmware/48.101.170.15/cn"
{"name":"48.101.170.15",
 "MD5":"35DC33EE673BE8AFC04006158213B14C",
 "en":"","zh":"1",
 "download_file":"/firmware_48.101.170.15_1679888120.bin",
 "Size":"7660872",
 "download_server":"doraemon.eye4cloud.com"}
```

語義驗證（此端點依「版本世系」回傳該產品線最新版）：

| 輸入（目前版本） | 回應 |
| --- | --- |
| `48.101.170.15` | 同上（已是最新，回傳自己） |
| `48.101.170.14` | 回 `48.101.170.15`（有更新 → 觸發升級） |
| `0.0.0.0` | 回 `100.2.64.11`（其他產品線最新版，306,655 bytes） |
| `99.0.0.1` | `{"msg":"not found"}`（未知產品線） |

回應 schema（廠商 SDK 文件 §36）：

| 欄位 | 意義 |
| --- | --- |
| `name` | 最新版本號 |
| `MD5` | 韌體檔 MD5（大寫 hex） |
| `en` / `zh` | 更新說明（英文/中文，可為空；`zh":"1"` 表示有說明旗標） |
| `download_file` | 韌體檔路徑（接在 download_server 後） |
| `Size` | 檔案大小（字串，bytes） |
| `download_server` | 下載主機（`doraemon.ipcam.so` 或 `doraemon.eye4cloud.com`） |

### 3.2 韌體下載（已實測）

```
http://{download_server}{download_file}
例：http://doraemon.eye4cloud.com/firmware_48.101.170.15_1679888120.bin
```

- HTTP 200，`Content-Type: application/octet-stream`，走阿里雲 CDN（`x-oss-cdn-auth` 標頭）。
- 無需任何認證或簽名——**知道版本號即可下載韌體**。
- 已下載整份 7,660,872 bytes 至 `research/firmware/firmware_48.101.170.15.bin`，
  MD5 `35dc33ee673be8afc04006158213b14c` 與伺服器宣告完全一致 ✅

### 3.3 新版 App 的雲端路徑（v3.0.35 新增，未實測）

App AOT 中有 `POST /user/config/firmware/show`（查版）與
`POST /user/config/firmware/update`（升級後回報結果）兩個端點，掛在
`api.eye4.cn` 帳號 API 下（需登入 token）。相關類別/方法：

- `FirmwareInfo.fromJson` — 回應模型，欄位含 `firmwareVersion`、
  `firmwareNumber`、`firmwareLevel`、`hasupgrade`、`ipc_upgrade`、`resultupgrade`
- `getCheckServerFirmwareInfo` / `setCheckServerFirmwareInfo` /
  `deleteCheckServerFirmwareInfo` — 檢查結果快取（SharedPreferences，
  鍵前綴 `server_firmware_`）
- `versionNewversion` / `versionNewversion2` — 版本比對日誌
- `/user/config/firmware/update` 的 body 含 `fileName` 與 `filemd5`
  （AOT 字串 `","filemd5": "`）
- `saveNewMQTTFirmwareInfo` — 韌體資訊亦可由 **MQTT 推送**抵達 App

> 註：因手機目前離線，無法用官方帳號實測這兩個端點的請求格式；SDK 層級
> 的舊版查版 API（§3.1）已足以實作替換 App 的升級功能。

---

## 4. 投送韌體的三種模式

App 用 `getFirmwareUpdateMode` / `_firmwareUpdateMode` / `removeFirmwareUpdateMode`
選擇投送方式；`FirmwareUpgradeList` / `FirmwareLevelList` 是 v3.0.35 的
韌體清單 UI（含「發現新韌體」紅點邏輯）。

### 4.1 模式 A：相機自拉（SDK 標準做法）

P2P CGI（管理者權限，已登入的 P2P 會話內直接 `writeCgi`）：

```
auto_download_file.cgi?server={download_server}&file={download_file}
                       &type={0|1|2}[&port={port}][&loginuse=&loginpas=]
```

| 參數 | 說明 |
| --- | --- |
| `server` | 升級伺服器網域名（回應的 `download_server`） |
| `file` | 檔案路徑（回應的 `download_file`） |
| `type` | 韌體類型：1→界面韌體、2→系統韌體（SDK 範例用 `type=0`，舊版參數名 `resevered1~4`） |
| `port` | 伺服器埠，預設 80 |

相機收到後自行從 `http://{server}{file}` 下載並燒錄。

### 4.2 模式 B：手機本地 HTTP 伺服器

AOT 證據：`startServerForLocalDeviceUpgrade port:`、
`startServerForLocalDeviceUpgrade retry:`、`startLocalServer`、
`getLocalIpAddress`、`debug localServerFile:`、`LocalFile:`。

流程推斷（與模式 A 相同 CGI，只是 server 指向手機）：

1. App 先自行下載韌體到手機（`LocalFile`）；
2. 在手機上啟動 Dart `HttpServer` 伺服韌體檔；
3. 取手機 IP（`getLocalIpAddress`）；
4. 發 `auto_download_file.cgi?server={手機IP}&file=...&port={本地埠}&type=...`
   給相機，由相機從手機拉檔（適合相機可直達手機網段的情境）；
5. 失敗會 retry（`startServerForLocalDeviceUpgrade retry:`）。

### 4.3 模式 C：P2P 二進位推送

MethodChannel `app_p2p_api_channel` 方法 `client_send_binary_file`：

```java
// AppP2PApiPlugin.java
final boolean z = JNIApi.sendBinaryFile(ptr, filePath, type);
```

```java
// JNIApi.java
public static native boolean sendBinaryFile(long j10, String str, int i10);
```

原生層（`libOKSMARTPPCS.so` 導出符號 `client_send_binary_file` @0x43fc4）：
- 依檔案大小分塊（chunk 邏輯在 0x44000–0x44710，呼叫 0x43828 的 P2P 封包發送器）；
- 進度經命令通道回報，JSON 形如：

```json
{"upgrade_progress":{"chn":...}}
```

App 側解析日誌：`upgrade_progress result.isSuccess`、`upgrade_progress ret:`、
`ipc_upgrade result.isSuccess`、`ipc_upgrade ret:`、`upgrade ret:`。

### 4.4 LAN 網頁模式（HTTP POST，附錄）

`C系列cgi命令手册` 第五節：只有兩個升級 CGI 用 HTTP POST
（`multipart/form-data`，欄位名 `file`）：

```
POST /upgrade_firmware.cgi?next_url=rebootme.htm    ← 升級設備系統韌體
POST /upgrade_htmls.cgi?next_url=rebootme.htm       ← 升級設備網頁介面
POST /upgrade_factory_params.cgi                    ← 升級出廠預設參數
```

- `next_url=rebootme.htm` 讓相機升級完後自動重啟；
- `upgrade_factory_params.cgi` 配合 `get_params.cgi` 回傳的 `params_md5` 使用
  （先 POST `www.bin` 參數檔，再呼叫此 CGI 通知燒錄）。

---

## 5. 進度監控、前置條件與收尾

### 5.1 進度/狀態

- `get_status.cgi` 回傳欄位：
  - `sys_ver` — 系統韌體版本號
  - `app_version` — 界面韌體版本號
  - `is_upgrading` — 1 正在升級 / 0 未在升級
- P2P 推送模式（§4.3）另有 `upgrade_progress` / `ipc_upgrade` JSON 進度。

### 5.2 升級完成

- 升級後重啟：`reboot.cgi`（P2P/LAN GET CGI）；LAN POST 模式用 `next_url=rebootme.htm`。
- App 端 `rebootDevice` 方法；`trans_cmd_string.cgi?cmd=4105&command=1&reboot_time=`
  是排程重啟（非韌體專用）。

### 5.3 UI 前置條件與提示（AOT 字串）

- 「升級約需 5-10 分鐘」（`Upgrade takes about 5-10 minutes,`）
- 「升級前請確認設備已充滿電」（`To ensure a smooth upgrade, please confirm that the device is fully charged`、`Please keep the battery fully charged before upgrading`）
- 「升級期間設備會離線，否則相機可能無法使用」（`,Otherwise, the camera may be unusable. (The camera will be offline during the upgrade process)`）
- 「升級中保持供電與網路正常」（`During the upgrade, please ensure that the power supply and network of the device work fine.`）
- 升級決策：`_checkFirmwareFormSever`（查伺服器）、`_checkFirmwareUpgrade`、
  `checkLocalDeviceFirmwareUpgradeUpgradeAndDownload`（本地裝置升級檢查+下載）、
  `_checkNvrUpgradeVersion`（NVR 專用）、`showFirmwareDialog`、`clickUpgradeFirmware`
- `rememberUpgrade` — 記住升級狀態（資料庫欄位，與 `_database@7420137605` 相鄰）
- NVR 分支另有 `upgradeBynvr`、`startUpgradeNVR`、`NVR upgradePercent:`、
  `AppNvrFwState`（本專案目標 BMW1 是 IPC，不適用）

### 5.4 韌體檔案格式（BMW1 `48.101.170.15`）

7,660,872 bytes，header（前 64 bytes）：

```
0x00  11 22 33 44        魔數 "11223344"
0x04  04 00 00 00        標頭版本 = 4 (LE)
0x08  "48.101.170.15\0"  版本字串（16 bytes，含結尾 null）
0x18  8 bytes 零
0x20  8 bytes 零
0x28  01 00 00 00        分割區標頭 #1：type=1 (u-boot)
0x2c  00 00 04 00        分割區 #1 的 offset = 0x40000 (LE)
0x30  00 c0 09 00        分割區 #1 的 **size** = 0x9c000 (LE)
0x34  33 59 e6 96        分割區 #1 的 CRC32 = 0x96e65933 (LE)
0x38  ──────────────────  此處**以上標頭結束**（上標頭只有 0x28 bytes）；
                         0x38 起是**分割區 #1 的資料**（boot/tag 區，多為 0xff）
0x40  0xff 填充…         整檔大部分為 0xff（flash erase 值），稀疏佈局
```

> **2026-09-25 稽核更正**：原文把 `0x30` 當成「kernel 映像長度」、把 `0x38`/`0x3c`
> 當成「第二 checksum／-1 哨兵」。實際上 `0x28–0x37` 是**分割區標頭 #1**
> （type／offset／size／crc 各 4 bytes），`0x38` 之後**已經不是標頭**，而是
> 分割區 #1 的資料。整條標頭鏈是 `0x28`→`0x9c038`→`0x30e048`→`0x6f2058`，
> 四筆 CRC 全部以 `zlib.crc32` 驗證相符；細節見
> [在自有門鈴上執行任意程式碼](FIRMWARE_CODE_EXEC_RESEARCH.md) §5b.7。

檔內可見 `kernel`、`rootfs`、`squashfs`、`jffs2`、`Linux` 字串——典型
IPC SoC 全系統映像（kernel + rootfs 打包），payload 非明碼 squashfs
（可能是分區打包/加密，非本文件範圍）。

### 5.5 釐清：`set_update_push_user.cgi` 與韌體無關

官方手冊定義此 CGI 為「**通知攝像機更新推送用戶列表**」（push 服務用戶名單），
語法 `/set_update_push_user.cgi?[&loginuse=&loginpas=]`。雖然名字像韌體更新，
但它屬於推播（alarm push）機制，不參與韌體升級流程。

---

## 6. 替換 App 實作建議（com.okampro.replace）

以現有 P2P 會話（`P2PClient.queryCgi()`）即可完成整套升級，不需新原生程式碼：

```
1. 查目前版本
   queryCgi("get_status.cgi?") → 解析 sys_ver、app_version、is_upgrading

2. 查最新版本
   GET http://api4.eye4.cn:808/firmware/{sys_ver}/cn
   → name / MD5 / download_file / Size / download_server
   （比對 name != sys_ver 才需要升級）

3. 下載韌體到手機
   GET http://{download_server}{download_file} → 本機檔案
   驗證 MD5(檔).uppercase == MD5 欄位

4. 投送（依相機能力三選一）
   a. 最簡單：queryCgi("auto_download_file.cgi?server={download_server}" +
      "&file={download_file}&type=2&")
      → 相機自拉 + 燒錄（相機需可出網到 doraemon.eye4cloud.com）
   b. 手機本地伺服器：NanoHttpd/自建 Socket 伺服韌體，
      queryCgi("auto_download_file.cgi?server={手機IP}&file=/firmware_xxx.bin" +
      "&type=2&port={本地埠}&")
   c. P2P 推送：JNIApi.sendBinaryFile(sessionPtr, 本機路徑, type)
      （type 依官方語義：1 界面韌體 / 2 系統韌體；需先 retain(ptr)，
      並接 commandListener 收 upgrade_progress JSON）

5. 輪詢進度
   queryCgi("get_status.cgi?") → is_upgrading == 0 表示結束
   （升級中相機會離線，P2P 可能斷線重連）

6. 完成後確認版本
   sys_ver == 新版本號即成功；必要時 queryCgi("reboot.cgi?")
```

**安全註記**：查版/下載無認證（知道版本號即可）；CGI 走 P2P 會話
（已 `client_login`，管理者權限）。這是與官方 App 完全相同的互動面。

---

## 7. 附錄：關鍵字串偏移表（libapp.so）

| 偏移 | 字串 |
| --- | --- |
| 0x42f6dc | `set_update_push_user.cgi?` |
| 0x44db4d | `http://api4.eye4.cn:808/firmware/` |
| 0x74951c | `/user/config/firmware/show` |
| 0x81340a | `/user/config/firmware/update` |
| 0xa8d0f0 | `auto_download_file.cgi?server=` |
| 0x52127b | `get_params.cgi?` |
| 0x65c460 | `sys_ver` |
| 0x3e4f59 | `startServerForLocalDeviceUpgrade port:` |
| 0x490f74 | `startServerForLocalDeviceUpgrade retry:` |
| 0x8c03f6 | `{"upgrade_progress":{"chn":` |
| 0x67ccf0 | `,"filemd5": "` |
| 0x7d54b6 | `package:app_provider/manager/firmware_manager.dart` |
| 0x4a0717 / 0x7bca75 | `FirmwareInfo` / `FirmwareInfo.fromJson` |
| 0x863aa8 | `package:app_ui/app_pages/app_device_setting/widgets/system_update/system_update_logic.dart` |
