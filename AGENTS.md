# O-KAM-PRO — Agent 入口

> **公開倉庫說明**：本公開版本已依 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) 移除私人憑證（`research/private/`）、原廠閉源 `.so`、原廠韌體二進位映像與實機拍攝媒體。欲重建本機完整分析環境或建置 APK，請先參考 [README.md](README.md) 與 `android-project/extract-vendor-libs.sh`。

本 repo 是自有 O-KAM Pro / BMW1 門鈴的授權逆向研究與替代 App。
**開始任何分析前，先讀 [`docs/AGENT_HANDOFF.md`](docs/AGENT_HANDOFF.md)**：它列出已分析的目標（T1–T8）、各目標的證據等級、可下達的工作與禁區。

三件事會直接影響成敗：

1. **先認目標**：原廠 App、相機韌體、`encoder`、kernel/module、Hi3861L、雲端，各有不同的證據等級；文件裡的舊結論不能取代目前的 bytes。
2. **預設只讀**：實機操作先確認相機在線與憑證；相機一次只服務一個 P2P 客戶端，回放後約 50 秒 recovery。燒錄或分區寫入要先取得人類明確指示。
3. **機密不落地**：`research/private/`、`research/analysis/.okam_test_creds.json`、UID／密碼／token 不進任何輸出。

要下指令時，用 `docs/AGENT_HANDOFF.md` §4 的格式：

```text
TARGET / QUESTION / MODE / LIMITS / OUTPUT
```
