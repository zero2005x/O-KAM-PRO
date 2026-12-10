# okam — O-KAM Pro 門鈴終端機工具

把整個逆向研究成果打包成一支 CLI:喚醒、狀態、快照、直播/錄影、雙向語音、
韌體檢查、任意 CGI,全部從終端機完成,不需要官方 App。

```
okam wake                   只喚醒相機
okam status                 狀態與參數(機密欄位自動遮蔽)
okam cgi "get_rtsp.cgi?"    送任意 CGI(debug 用)
okam snapshot [--out F]     相機端 snapshot.cgi 直接出 JPEG(免 ffmpeg)
okam live                   直播統計(15fps 2K H.265)
okam live --record F.mp4 --seconds 30   錄 30 秒 MP4
okam live --raw F.hevc --frames 50      存原始 HEVC
okam listen --out F.wav --seconds 10    聽相機麥克風(G.711 -> WAV 8kHz)
okam talk --beep / --file F.wav         對相機說話(實驗性)
okam firmware               查最新韌體;--upgrade 觸發升級
okam download /path         實驗性:P2P download.cgi(blind-ack,見註)
```

## 環境

- Python ≥ 3.11(純標準庫 + 橋接器依賴)
- 橋接庫:自動使用 `<repo>/research/reference/okam-ha-native/src`,
  可用 `OKAM_BRIDGE_SRC` 覆寫
- 憑證:`OKAM_CREDS` 指向 `{"uid","pwd"}` JSON;預設
  `<repo>/research/analysis/.okam_test_creds.json`
- ffmpeg(只有 `--record` 需要):`OKAM_FFMPEG` → PATH → 常見 Windows 路徑
  (在 WSL 內會自動把輸出路徑轉成 Windows 路徑餵給 ffmpeg.exe)

## 範例

```bash
# 抓一張門前快照
python3 okam snapshot

# 錄 30 秒 MP4(直接封裝,不轉碼)
python3 okam live --record door.mp4 --seconds 30

# 看韌體是否有更新
python3 okam firmware

# 門鈴響兩秒測試音
python3 okam talk --beep
```

## 已知限制

- `listen`:音訊啟動 CGI 回應 ok,但 ch2 在無聲環境可能收不到封包(門鈴
  可能帶 VAD 門控);請在門鈴旁製造聲音再試。
- `download`:**2026-09-25 更正——舊說明「P2P 為 blind-ack、檔案串流不生效、
  需 AP 模式 HTTP」是錯的。** P2P 路徑確實會送檔案位元組,走 **channel 6**
  (實測 32 bytes;靜態證據見 `docs/FIRMWARE_ANALYSIS.md` §6 的更正框)。
  若這支工具仍取不到檔案,那是本工具的實作問題,不是相機限制;
  目前可用的讀檔工具是 `tools/okam-root read <絕對路徑> <輸出>`。
- 門鈴為電池設備:指令會先喚醒相機(約 5-30 秒),連續直播會耗電。

## 檔案

- `okam` — 單檔 CLI(無第三方 Python 依賴)
- 依賴的 CS2 客戶端:`research/reference/okam-ha-native/src/okam_native/`
