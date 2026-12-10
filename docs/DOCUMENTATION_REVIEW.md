# 文件重新審理 — 2026-09-05

依據目前原始碼、既有逆向紀錄、9/5 decoder 恢復與 Cloud 實機驗證，審理 11 份專案自有說明文件，並新增本紀錄與 PROJECT_STATUS。此次只改文件，未改程式行為、重建或重新安裝 APK。

> **2026-09-16 補記**：本文件保留 2026-09-05 的原文與當日判斷，不回溯改寫——那些判斷在
> 當日成立。其中四項已被 2026-09-15/16 的事實取代，見文末「2026-09-16 更正」；閱讀時
> 請以該節為準。

## 審理範圍

| 文件 | 修正結果 |
| --- | --- |
| [根目錄 README](../README.md) | 移除 Phase 1／clean-room 的不準確描述，補交付狀態、索引與私人資料範圍 |
| [Android README](../android-project/README.md) | 對齊建置設定、已驗證 JDK、安裝方式、Cloud 使用方式與 native reader 架構 |
| [PROTOCOL](PROTOCOL.md) | 區分 account/gateway token、修正事件路徑、NAL 分類與 refcount；限縮 LAN 測試結論 |
| [JNI_BINDINGS](JNI_BINDINGS.md) | 修正 command callback 與 media reader 的混淆、補 NativeRead glue 與 session ownership |
| [CGI_REFERENCE](CGI_REFERENCE.md) | 區分靜態候選與實測，撤回 one-GOP 即 SD 的說法；補目前 download=1／channel 工作但不宣稱驗收完成 |
| [CLOUD_PHOTO_DOWNLOAD](CLOUD_PHOTO_DOWNLOAD.md) | 改為可執行的成功交接，移除實際憑證，列出已撤回假設，保留 8.9／8.11／8.12 節號 |
| [CLOUD_PHOTO_UI](CLOUD_PHOTO_UI.md) | 對齊今天／指定日期直接查事件的操作，補 9/5 最終列表驗證 |
| [DECODER_RECOVERY](DECODER_RECOVERY.md) | 明確標註原 SHA-256 是較早恢復版本，不能當作後續 Cloud APK 的 hash |
| [README_intercept](../tools/README_intercept.md) | 標明 TLS hook 未成功、歷史 MITM 已清理；修正 CLI 沒有 --attach 參數 |
| [8/29 ADB 報告](ADB_ANDROID_OKAMPRO_REPORT_2026-08-29.md) | 保留當日測量，補官方 App 歷史適用範圍並遮蔽序號 |
| `adb-snapshot-20260829-1122/README.txt`（原始快照已自公開倉庫排除） | 保留原時間，補歷史／原始資料範圍並遮蔽序號 |
| [PROJECT_STATUS](PROJECT_STATUS.md) | 新增統一現況與後續驗收標準 |

第三方 JDK／套件授權文件、反編譯輸出與原始 ADB／攔截 log 不作為本次可改寫文件；也未逐份重審所有原始證據或對其全面去識別化。使用者附件保留原件，修訂後交接以專案內 CLOUD_PHOTO_DOWNLOAD 為準。

## 判定原則與主要結論

1. 功能有程式碼、命令有成功回覆、實際結果已驗證，是三個不同層級。Cloud 流程已實機完成，SD 歷史媒體匯出仍待證實。
2. 640×360 是已保存的事件 JPEG 尺寸；2304×1296 是即時解碼輸出。SurfaceView 截圖也不能直接稱為完整解析度原圖。
3. 本次 Cloud 授權是 API token → gateway auto login → gateway token。SDK demo key、wake HMAC 與舊的猜測路由不應混用。
4. 重啟恢復了當次系統 decoder 狀態，App 另修幀分類與生命週期。未查明 Zygote 記憶體差異來源，不能把重啟寫成 App 修補了系統。
5. 舊 CGI／LAN／TLS 實驗保留日期與證據限制，不把單次失敗推成所有韌體都不支援。

## 留給後續程式工作的事項

- `SdMediaRepository.startDownload` 的註解宣稱 download=1 已證實歷史重播，證據強度高於本次完整影片驗收。歷史攔截檔確有 streamid=17 與 download=1，但仍需媒體內容與完整性核對。
- Python Cloud downloader 與 Android 的錯誤處理、payload fallback 尚未一致；CLI 也可能輸出 user id／回應內容，帳號 form 編碼需補驗證。此次未修改 CLI。
- `.gitignore` 未保證忽略根目錄預設設定與照片輸出，也不會遮蔽檔案內容。文件改用 `research/private/` 範例，未改動忽略規則或原始證據。
- 舊版 Android 儲存、音訊／控制／本地 MP4，以及長時間生命週期穩定度，沒有本次完整實機驗收證據。

## 文件檢查

已交叉核對 Gradle 設定、Cloud 儲存與查詢入口、媒體類型／channel、SD 啟動序列與工具 CLI 參數；並檢查維護文件的本地 Markdown 連結、code fence 配對、過時關鍵語與常見憑證格式。SHA-256 保留為歷史 APK 識別值。這些檢查不等同於原始研究資料的完整資安稽核。

---

## 2026-09-16 更正（保留 2026-09-05 原文）

本節不修改上面任何一句。上面是 2026-09-05 的判斷與當時的證據範圍；下列四項已被
2026-09-15/16 的事實取代，閱讀時以本節為準。

| 2026-09-05 的敘述（位置） | 2026-09-16 的事實 |
| --- | --- |
| 「SD 歷史媒體匯出仍待證實」（判定原則 1） | **已證實**。2026-09-15 由 **Pi 端 Python/CS2 客戶端**對真相機完成，且達到本文件自己訂的嚴格標準：以解碼幀烙印的時間戳確認畫面屬於指定歷史時段——同一檔案在 `offset=0` 與 `offset=150` 取回的 JPEG 位元組完全相同，證明 `offset` 未被採用。**Android 端同一條路徑的修正未上實機**，手機上的 APK 早於 09-15 的原始碼修正。詳見 [P2P SD 回放](P2P_SD_PLAYBACK.md)、[專案現況](PROJECT_STATUS.md)。 |
| 「`SdMediaRepository.startDownload` ……但仍需媒體內容與完整性核對」（留給後續程式工作 1） | 媒體內容已於 09-15 核對（同上）。片長與時間戳的「完整性」只對少數片段做過，未做全卡驗收；`startDownload` 的註解在 09-15 之後也已改寫，現在描述的是通道 4 的實測協定。 |
| [CGI_REFERENCE](CGI_REFERENCE.md) 一列「補目前 download=1／channel 工作但**不宣稱驗收完成**」（審理範圍表） | 該路徑已於 09-15 實機驗收完成，這一項不再是未驗收狀態；`CGI_REFERENCE` 其餘 CGI 結論不受影響。 |
| [Android README](../android-project/README.md) 一列「對齊建置設定、已驗證 JDK……」（審理範圍表） | 2026-09-11 的環境遷移與 09-13 起的 Linux 建置使該份 README 的建置段落過時（Windows／PowerShell 指令已不適用本機）。已於 2026-09-16 改為 WSL2／Linux 指令，並更正驗收範圍的措辭。 |

> **2026-09-25 續記**：本輪另做了一次**全專案文件正確性稽核**（用倉庫內的原始證據重新推導
> 文件上的可檢驗敘述），修掉 2 筆殘留機密、1 處**法律引用方向相反**、以及數十項過期或
> 互相矛盾的數字。完整清單、方法與「已確認正確」的清單見
> [2026-09-25 文件正確性稽核](DOCUMENTATION_AUDIT_2026-09-25.md)。本文件 09-05 與 09-16 的
> 內容**不因此變動**。

另外記錄一件不在 09-05 範圍內、2026-09-16 才發生的事：工作區機密已就地遮蔽、倉庫重建，
並新增提交前的機密掃描（`hooks/pre-commit` + `tools/secret-scan/`）。這是新機制，不是
對本文件任何結論的更正；範圍與佔位符對照見 [檔案總索引 §8.1](FILE_INDEX.md)。
