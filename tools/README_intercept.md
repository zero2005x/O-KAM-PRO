# O-KAM Pro 攔截工具 — 適用範圍

更新：2026-09-05。`frida_okam_intercept.py` 載入 P2P 與 TLS agents；載入成功或印出「hooks live」不等於兩者都取得資料。

| 路徑 | 現有證據 |
| --- | --- |
| P2P／JNI CGI 與媒體攔截 | 曾取得官方 CGI，供 SD 參數與 channel 研究；媒體仍需核對歷史來源 |
| Flutter BoringSSL TLS hook | 此官方 build 的多次符號／pattern 掃描未成功，不可當可靠 HTTP 取得方式 |
| Root／系統 CA 的 MITM | 曾成功確認 Cloud 真實 host、token 交換與 cover；是歷史環境，已清理 |

Cloud 照片已有可用下載器與 Android UI，請先看 [Cloud 交接](../docs/CLOUD_PHOTO_DOWNLOAD.md)。無須為一般下載重新做 TLS hook。

## 工具操作

需有可配對的主機 Frida 與手機 frida-server、ADB 目標裝置與官方 App。這份文件描述工具，不宣稱目前手機已具備 root 或服務正在執行。

官方 App 已開啟時預設 attach：

```text
python tools/frida_okam_intercept.py --device <目標手機序號> --seconds 60
```

要由 Frida 啟動 App 才加 `--spawn`。工具沒有 `--attach` 參數。可用 `--package` 指定套件（預設 `com.okampro.oksmart`）、`--out` 指定輸出；預設輸出在 `research/analysis/intercept`。不傳 `--seconds` 或設 0 時等待 Enter／Ctrl+C。

開始後只操作待調查功能，結束檢查實際輸出。P2P `result=0` 不保證指定檔案播放成功；收到 JPEG／視訊也不保證是高解析原圖或歷史片段。需以影像內容、時間、channel 與檔案完整性驗證。

## 限制與證據保存

不要因沒有 TLS 資料就重複同一組 BoringSSL 掃描。若 API 行為已改變，再依當下引擎與手機狀態選擇調查方法；本文件不把舊 MITM 環境視為可直接重用的安裝指令。

攔截輸出可能包含密碼、UID、token、完整簽名 URL 與私人影像；原始資料保留於私人研究區，分享時另做去識別化。清理僅針對本次調查建立的程序、代理與路由，不應任意修改手機既有系統設定。
