# 雲瞳 CloudIris

使用者選定：鏡頭結合雲朵、cyberpunk、電光青與霓虹紫。

- `cloudiris-icon.svg`：512×512 SVG 主圖示，深色圓角底。
- `cloudiris-mark.svg`：透明背景品牌圖案。
- 色彩：背景 #090E20、電光青 #28F2F0、霓虹紫 #BA64FF。

Android 使用相同 path 的 VectorDrawable，提供 API 26 adaptive icon、API 33
monochrome、API 31 系統啟動畫面、登入品牌圖與通知單色圖。

**API 24-25 的 legacy 圖示是 PNG，不是 vector**（2026-09-13 改）。原本是
`mipmap-anydpi/ic_launcher.xml`，實測在 API 24/25 上 framework 能正確繪製，
但那讓圖示取決於 launcher 也懂 vector；API 24/25 的第三方 launcher 若把圖示
轉成 `BitmapDrawable` 就會失敗。現在是五個密度的 PNG，由
`android-project/tools/make-legacy-icons.py` 從 **`design/cloudiris/cloudiris-icon.svg`**
產生（`make-legacy-icons.py:62`；該腳本的 docstring 也說明為何不用 VectorDrawable
當來源）—— **改圖示要改那個 SVG 再重跑腳本**，不要手改 PNG。

> 2026-09-25 更正：原文寫來源是 `android-project/tools/legacy-icon-vector.xml`，
> **該檔案不存在**（全樹找不到 `legacy-icon-vector*`）。

App 顯示名稱為「雲瞳 CloudIris」，套件仍為 com.okampro.replace，以保留既有更新與資料。功能圖示與空白狀態插圖未包含在本次品牌實作。

## 驗證 — 2026-09-05

Debug APK 編譯通過，17:47 以 install -r 更新 Xiaomi Android 13。APK badging 確認名稱與 adaptive icon；手機應用程式資訊頁實際顯示雲瞳 CloudIris 與新圖示。冷啟動成功並沿用既有登入。啟動畫面與通知資源已封裝，未另逐項實機截圖驗收；API 24 與主題單色圖示尚未另機測試。

`cloudiris-preview.png` 是 SVG 的本地向量渲染預覽；`render-preview.ps1`（Windows）
或 `render-preview.sh`（Linux，實測輸出 512×512、21,687 bytes）可重建。

圖示在 API 24/25 不會被遮罩成圓形或 squircle（那是 API 26+ 的 adaptive icon
行為），外觀與新系統不同 —— 預期行為，非缺陷。
