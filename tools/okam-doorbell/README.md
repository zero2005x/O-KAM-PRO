# okam-doorbell — LLM 應門助理

門鈴事件(按壓/人物偵測)→ 快照 → 視覺 LLM 生成應門話語 → TTS →
**門鈴喇叭直接說出來** → 推播摘要+照片到 ntfy/Telegram。

```
python3 okam-doorbell --config doorbell.json        # 常駐
python3 okam-doorbell --config doorbell.json --once # 單次測試(快照+LLM+TTS)
```

## 設定（先複製 `doorbell.example.json` 為 `doorbell.json`）

```json
{
  "poll_seconds": 15,
  "cooldown_seconds": 120,
  "save_dir": "doorbell_shots",
  "llm": {
    "provider": "openai_compat",     // openai_compat | ollama | mock
    "base_url": "https://api.openai.com/v1",
    "model": "gpt-4o-mini",
    "api_key": "sk-..."              // 或環境變數 OKAM_LLM_KEY
  },
  "tts": {
    "provider": "windows",           // windows | openai | espeak
    "voice": "auto"                  // windows: 自動挑中文語音
  },
  "notify": {
    "ntfy": {"topic": "okam-<自訂>"},
    "telegram": {"token": "", "chat_id": ""}
  }
}
```

## LLM 提供者

| provider | 說明 |
| --- | --- |
| `openai_compat` | OpenAI 相容 API(OpenAI/OpenRouter/本地 vLLM…),`base_url`+`model`+`api_key` |
| `ollama` | 本地 Ollama(`llava` 等視覺模型),`base_url` 預設 localhost:11434 |
| `mock` | 無金鑰測試:回固定話語(`"reply": "…"`) |

## TTS 提供者

| provider | 說明 |
| --- | --- |
| `windows` | **零設定**:呼叫 Windows PowerShell System.Speech(自動挑中文語音,需在 WSL/Windows 執行) |
| `openai` | OpenAI TTS API(`tts-1`,同一個 key) |
| `espeak` | 本地 espeak-ng(需自行安裝) |

## 依賴

- Python ≥ 3.11 + 橋接器(同 okam-cli,`OKAM_BRIDGE_SRC` 可覆寫)
- ffmpeg(播放時把 TTS 解碼成 8kHz PCM;`OKAM_FFMPEG` 或自動找)
- 憑證:`OKAM_CREDS` 或專案預設 JSON

## 已知限制

- **會話保活**:門鈴約 15 秒無媒體流就斷 P2P 會話;daemon 會持續拉
  substream=2 排空 ch1 保活(同官方直播模式),斷線自動 60 秒退避重連
- **電池**:保活 = 持續串流,電池門鈴 24/7 運行需插電或接受數小時續航
- **對話模式未實作**:ch2 收音在靜音環境收不到封包(疑 VAD 門控),
  目前為「單向應答」;雙向對話待 ch2 問題釐清
- 事件偵測靠輪詢 `alarm_status` + 警報日誌增量(約 15-30 秒延遲)

## 實測記錄(2026-09-09)

- `--once` 全管線通過:會話→快照→LLM(mock)→Windows 中文 TTS→WAV ✓
- 保活實測:會話維持 4.5 分鐘(無保活僅 ~15 秒)
- 完整事件流程(按門鈴→喇叭應答)待現場觸發驗證
