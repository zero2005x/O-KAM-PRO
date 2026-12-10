# BMW1 門鈴作為 MS Teams 攝影機的可行性研究

> 日期:2026-09-08　對象:O-KAM Pro(BMW1 門鈴,Ingenic T31Z,韌體 48.101.170.15)

## 1. 結論(先講重點)

**不建議**把這台門鈴當 MS Teams 會議攝影機。三項硬傷:

1. **無標準取流介面**:無 USB、無可用的 RTSP 伺服器(見 §2)、無 ONVIF ——
   Teams 只能吃 UVC/DirectShow 裝置,與這台相機之間沒有任何直接相容層;
2. **串流規格不適合會議**:主碼流實測 **H.265 2K(2304×1296)@ ~15fps**,
   P2P 路徑延遲約 1-3 秒 —— 影像是「監控畫質」而非「視訊會議畫質」;
3. **電池門鈴的先天限制**:持續串流會快速耗電(實測電池 81%,設計為事件驅動
   串流)、閒置即休眠、鏡頭是門前廣角角度,不適合桌面人像取景。

**若仍要嘗試**,唯一可行路徑是「自建橋接」:純 Python P2P 客戶端(已驗證可行)
→ H.265 解碼 → OBS Virtual Camera / pyvirtualcam 虛擬鏡頭 → Teams。這是
可行的工程,但體驗受限於上述 fps/延遲/電力,只適合「玩票」不適合日常會議。
建議替代方案見 §5。

## 2. RTSP 能力實測(否)

| 測試 | 結果 |
| --- | --- |
| CGI 設定層 | `get_rtsp.cgi` 回 `rtspenable/rtspport(10554)/rtspuser/rtsppwd`;`set_rtsp.cgi?rtspenable=1&rtspport=554&` 回 `result="ok"` 且重讀確認已存 |
| 韌體層 | encoder 內**只有 RTSP 設定字串,完全沒有 RTSP 伺服器實作**(無 DESCRIBE/SETUP/RTP/RTCP/av0_ 等字串)→ 門鈴版韌體裁掉了 RTSP daemon |
| 埠掃描 | 啟用+重啟後,喚醒期間、甚至 P2P 直播進行中,554/10554 持續 closed |
| ONVIF | `onvifenable=0`,無 ONVIF 服務 |
| 官方 App | 無 RTSP 功能入口(`support_rtspTls` 旗標屬其他機型) |

→ **RTSP 路徑確定不通**。

## 3. 可用的替代取流路徑(自建)

這台相機**能輸出即時影音**,只是走私有 P2P 協定(我們已完全掌握):

| 項目 | 實測值 |
| --- | --- |
| 影像 | H.265(HEVC)2304×1296,主碼流 **14.63 fps**(60s 測 878 幀:I×12+P×866) |
| 音訊 | 雙向:P2P ch2(聽)/ch3(講),G.711 µ-law + ADPCM |
| 取流 | 純 Python CS2 客戶端(`tools/okam-cli/okam live`,從 Windows/Linux 皆可跑,直連模式已打通)。**2026-09-25 更正:**原文寫 `research/firmware/live_probe.py`,但該腳本只有 `cgi` 與 `download` 兩個模式,**不能取流** |
| 喚醒 | liteos 喚醒伺服器(已驗證);會話建立後相機保持清醒 |

橋接鏈:相機 →(CS2 UDP)→ Python 客戶端 →(HEVC 解碼,ffmpeg/pyav)→
虛擬鏡頭(pyvirtualcam + OBS Virtual Camera 驅動)→ Teams 選擇該虛擬鏡頭。

音訊另需 VB-Cable 虛擬音效卡 + G.711 解碼推送(雙向還需把麥克風送回 ch3)。

## 4. 為什麼體驗會差(量化)

| 因素 | 影響 |
| --- | --- |
| 15fps | Teams 正常 30fps;15fps 畫面頓挫感明顯,唇形不同步 |
| 1-3s 延遲 | 會議對話需 <300ms;P2P(含轉發路徑)最少 1s 起跳 |
| H.265 2K 解碼 | CPU 軟解負擔(無 GPU 硬解時) |
| 電池 | 連續串流估數小時耗盡(門鈴設計為事件串流,isCharge=0) |
| 取景 | 門前 130°+ 廣角、由上往下,人像變形,不適合桌面 |

## 5. 建議替代方案

1. **會議用**:買一支 USB 網路攝影機(或把手機當鏡頭:DroidCam / Iriun,
   手機連 USB/Wi-Fi 給 Teams 當 1080p30 鏡頭,零成本立即可用);
2. **監控用(現況)**:門鈴維持原用途,用替換 App(`com.okampro.replace`)
   即時監看與回放 —— 這正是它設計的場景;
3. **想玩 IP 攝影機上 Teams**:選同品牌「有 RTSP 實作」的室內插電機型
   (C 系列手冊明載 `rtsp://ip:port/av0_0` 主碼流),再用
   OBS(Media Source → rtsp://) → OBS Virtual Camera → Teams,
   全程免寫程式;
4. **真的要這台門鈴上 Teams(工程向)**:按 §3 橋接鏈實作,預期投入
   1-2 天,可達「15fps/延遲 1s+」的可用下限,電力撐數小時。

## 6. 檔案關聯

- 實測腳本:`tools/okam-cli/okam live`(取流);`research/firmware/live_probe.py`(喚醒/CGI/下載,無取流模式)。見上方 2026-09-25 更正
- 幀率量測:本文件 §3(60s 主碼流計數)
- RTSP 設定已還原為關閉(rtspenable=0,rtspport=10554)
