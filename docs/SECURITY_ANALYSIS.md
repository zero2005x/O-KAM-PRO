# 原廠 O-KAM Pro 雲端與相機連線之資安風險分析 — 2026-09-08

本頁整理逆向過程中已驗證的原廠架構安全問題。結論全部來自 [PROTOCOL.md](PROTOCOL.md)
與採集物證，非推測；適用範圍為受測之 v3.0.35 App、BMW1 相機與 Eye4 雲端，
不自動涵蓋其他機型或韌體。

**一句話總結**：原廠安全模型是「以雲端帳號為唯一閘門，門後全是明文、
弱雜湊與共享金鑰」——典型的舊世代 IPC 廠架構。

---

## 高風險

### 1. 密碼以裸 MD5 傳輸（無鹽）

- 證據：[PROTOCOL.md §2.2/§2.3](PROTOCOL.md)
  `GET /login/token?password=<md5(password)>`、
  `GET /PC/device/show?pwd=<md5(password)>`。
- 文件原文自註：「protocol requirement, not a security feature」。
- 影響：MD5 無鹽可彩虹表還原；HTTPS 僅擋中間人，伺服器端與各處 log
  均留有弱雜湊。帳號密碼強度形同虛設。

### 2. 裝置列舉 API 直接回吐 P2P 明文憑證

- 證據：[PROTOCOL.md §2.3](PROTOCOL.md)：`/user/device/Lists` 回應中
  `info.password` 即為 `JNIApi.create/login` 用的 P2P 密碼。
- 影響：雲端帳號一旦失守 = 名下所有相機的即時畫面與控制權全部失守。
  本專案替代 App 能直接取用該欄位，正說明攻擊者也能走同一條路。

### 3. 預設密碼 `<VENDOR_DEFAULT_PW>` 且指令層自帶備援帳密

- 證據：[PROTOCOL.md §6.1](PROTOCOL.md)：每條 CGI 指令尾巴固定接
  `&user=admin&pwd=<VENDOR_DEFAULT_PW>&`；§8 列「Common initial password: <VENDOR_DEFAULT_PW>」；
  歷史 probe 亦嘗試過預設／空密碼。
- 影響：使用者未改密碼的裝置近乎裸奔。

---

## 中風險

### 4. P2P「加密」為自製 XOR + shuffle，非標準密碼學

- 證據：[PROTOCOL.md §5.3](PROTOCOL.md)：session key 由 init string 推導，
  逐 byte 以位置相關 shuffle 表 XOR。開源 `cs2.py` 能以純 Python 完整
  重現線路格式，即為混淆而非加密的直接證明。
- 影響：任何可觀察 UDP 流量的人（含 relay 營運方）都有機會還原內容。

### 5. 喚醒服務 HMAC 金鑰寫死在公開 SDK

- 證據：[HOW_IT_WAS_BUILT.md §(7)](HOW_IT_WAS_BUILT.md)：
  AccessKey/secretKey 取自任何人皆可下載的
  `FlutterAppSDK_1772689345.zip`（`device_wakeup_server.dart`）。
- 影響：HMAC-SHA1 的 key 是共享祕密，任何人都能對
  `liteos-master.eye4.cn` 上任意 did 簽出合法 wakeup 請求；
  金鑰亦無法輪換（需所有用戶更新 SDK）。

### 6. 事件照片為簽名 OSS URL，外洩即公開

- 證據：[PROTOCOL.md §2.4](PROTOCOL.md)：cover URL 帶
  `OSSAccessKeyId + Expires + Signature`，有效期限內免任何身分驗證。
- 影響：URL 會殘留在 log、快取與分享行為中；原始文件亦自註
  「keep it private」。

---

## 較低但值得記錄

| # | 議題 | 證據 |
|---|------|------|
| 7 | UDP P2P 無法走 TLS；directory/relay 為廠商永久信任點，理論上可見全部流量（僅 XOR 保護） | [PROTOCOL.md §5.5](PROTOCOL.md) |
| 8 | AP 配網模式存在明文 HTTP 模板 `http://<CAMERA_AP_IP>:81/get_status.cgi?loginuse=admin&loginpas=<pwd>`；station 模式 probe 未見開放 port（好消息）。**2026-09-25 更正：原文寫「AP 模式未實測」已過期**——AP 模式已於 2026-09-08 實測（含還原），見 [FIRMWARE_ANALYSIS](FIRMWARE_ANALYSIS.md) §6.3 與 [FIRMWARE_CODE_EXEC_RESEARCH](FIRMWARE_CODE_EXEC_RESEARCH.md) §2 | [PROTOCOL.md §6.3/§7.0](PROTOCOL.md) |
| 9 | `vuid.eye4.cn?vuid=<virtual-uid>` 無鑑權即可把虛擬 UID 換成傳輸 UID，UID 近似半公開識別子 | [PROTOCOL.md §3.2](PROTOCOL.md) |

---

## 對使用者的實務建議

1. 改掉相機預設密碼（<VENDOR_DEFAULT_PW>）。
2. 雲端帳號使用獨立高強度密碼——它是唯一閘門。
3. 事件照片 URL 不外流、不出現在公開 log。
4. 接受「廠商基礎設施（directory/relay/雲端）看得到你的影像」此前提，
   高敏感度場景不宜使用此架構。

## 與本專案的界線

本分析描述**原廠**架構的固有問題；替代 App（雲瞳 CloudIris）沿用相同的
憑證與傳輸路徑，並未增加或減少這些風險。替代 App 自身不保存額外祕密，
金鑰與密碼均沿用官方取得流程。
