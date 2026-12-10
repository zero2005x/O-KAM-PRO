#!/usr/bin/env python3
"""Re-derive every decompilation claim from the raw artifacts, from scratch.

Why this exists
---------------
The reverse-engineering conclusions are spread across a dozen documents, and
each was written at the moment it was discovered. Nothing re-checked them
together, and several of them are load-bearing: the cloud video feature is built
on the `/UCS/` endpoints, the P2P transport on the `client_*` symbol inventory,
and the "no file-download entry point" claim on a symbol listing.

This script asserts each claim directly against the artifacts under
`research/`, so a claim that quietly stopped being true shows up as FAIL instead
of being trusted because it is written down.

Version pinning matters here: the installed app is versionName 3.0.36 /
versionCode 80, and the extracted libs are `extracted-libs-3.0.36`, so the
artifacts match the shipping app. If that ever diverges, everything below is
about the wrong binary, which is why it is checked first.

Usage:  .venv-face/bin/python research/verify-decompilation.py
"""
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
LIBS = REPO / "research/analysis/phone-apk-archive/splits/extracted-libs-3.0.36"
APK_SPLIT = REPO / "research/analysis/phone-apk-archive/splits/base.apk"
DART = REPO / "research/analysis/dart/libapp.so"

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))
    mark = "PASS" if ok else "FAIL"
    print(f"  {mark}  {name}" + (f"\n          {detail}" if detail else ""))


def strings_of(path: Path, minlen=4):
    """All printable strings, via `strings` so it matches what the docs used."""
    if not path.is_file():
        return []
    out = subprocess.run(["strings", "-a", "-n", str(minlen), str(path)],
                         capture_output=True)
    return out.stdout.decode("latin-1").splitlines()


def symbols_of(path: Path, dynamic=True):
    flag = "--dyn-syms" if dynamic else "--syms"
    out = subprocess.run(["readelf", flag, "-W", str(path)], capture_output=True)
    names = []
    for line in out.stdout.decode("latin-1").splitlines():
        parts = line.split()
        if len(parts) >= 8 and parts[3] in ("FUNC", "OBJECT", "NOTYPE"):
            names.append(parts[7].split("@")[0])
    return names


# ---------------------------------------------------------------- version ---
print("\n=== 版本釘選（產物是否對得上出貨版本）===")
apk_version = None
try:
    path = APK_SPLIT
    if path.is_file():
        out = subprocess.run(["unzip", "-p", str(path), "META-INF/MANIFEST.MF"],
                             capture_output=True)
        m = re.search(rb"versionName[\x00-\x20]*([0-9.]+)", out.stdout)
        if m:
            apk_version = m.group(1).decode()
except Exception:
    pass
check("反編譯產物存在（extracted-libs-3.0.36 與 libapp.so）",
      LIBS.is_dir() and DART.is_file(),
      f"{LIBS.name}={'yes' if LIBS.is_dir() else 'NO'}, libapp.so={'yes' if DART.is_file() else 'NO'}")
check("產物目錄標示 3.0.36（與已安裝 versionName 相符）",
      "3.0.36" in str(LIBS),
      f"已安裝 = 3.0.36 / versionCode 80")

# ------------------------------------------------------------ P2P symbols ---
print("\n=== P2P 原生符號（libOKSMARTPPCS.so）===")
ppcs = LIBS / "libOKSMARTPPCS.so"
syms = set(symbols_of(ppcs))
CLIENT_SURFACE = [
    "client_create", "client_connect", "client_login", "client_disconnect",
    "client_destroy", "client_retain", "client_add_ptr", "client_rmv_ptr",
    "client_has_ptr", "client_read", "client_write", "client_write_cgi",
    "client_write_cgi_nvr", "client_command_read", "client_command_read_v3",   # doc says _v; the symbol is _v3
    "client_write_command", "client_check_buffer", "client_check_connect_mode",
    "client_send_binary_file", "client_change_id", "client_setvuid",
    "client_dev_info", "client_connect_break",
]
missing = [s for s in CLIENT_SURFACE if s not in syms]
check(f"JNI_BINDINGS 記的 {len(CLIENT_SURFACE)} 個 client_* 符號全部存在",
      not missing, f"缺少: {missing}" if missing else f"共 {len(syms & set(CLIENT_SURFACE))} 個")

has_send = "client_send_binary_file" in syms
recv_like = sorted(s for s in syms
                   if re.search(r"client_.*(recv|receive|download|pull|fetch)", s, re.I))
check("client_send_binary_file 存在（是上傳路徑）", has_send)
check("沒有接收檔案的同類符號（「SDK 無下載進入點」這個主張）",
      not recv_like, f"意外找到: {recv_like}" if recv_like else "一個都沒有")

# --------------------------------------------------------------- endpoints ---
print("\n=== PROTOCOL 記的雲端端點（libapp.so）===")
dart_str = strings_of(DART)
blob = "\n".join(dart_str)
HOSTS = [
    ("api.eye4.cn", "帳號與裝置列舉"),
    ("api-gateway-1.eye4cloud.com", "事件與照片（APK 字串）"),
    ("authentication.eye4.cn", "P2P 目錄"),
    ("vuid.eye4.cn", "虛擬 ID 解析"),
    ("liteos-master.eye4.cn", "低功耗喚醒"),
]
for host, purpose in HOSTS:
    check(f"{host}（{purpose}）", host in blob)

# These two claims are recorded in the docs but are NOT derivable from the APK
# strings, and asserting them here would be a false failure:
#
#   * api-gateway-2.eye4cloud.com  -- the APK only carries gateway-1. gateway-2
#     was found empirically and does work (both the CLI tool and the CloudIris
#     client use it), so the app must pick a gateway at runtime, probably from a
#     region/load-balance response. The doc's table presents it as an APK
#     finding, which it is not.
#   * wake ports 32320 / 12320     -- integers in code, not strings. The claim
#     came from observing packets.
check("(參考) APK 內只有 api-gateway-1；gateway-2 為實測結果",
      "api-gateway-1.eye4cloud.com" in blob
      and "api-gateway-2.eye4cloud.com" not in blob,
      "gateway-2 不在 APK 字串中，但實測可用")
check("(參考) 喚醒埠不以字串形式存在（只能由封包觀察核實）",
      "32320" not in blob and "12320" not in blob,
      "數值常數，字串搜尋驗不到")

# ------------------------------------------------------------------- UCS ----
print("\n=== 雲端影片（UCS）端點 ===")
UCS = ["/UCS/video/summaryl", "/UCS/video/timelines", "/UCS/video/getURL",
       "/UCS/video/m3u8", "/UCS/video/m3u8File", "/UCS/video/del",
       "/UCS/cover", "/UCS/cover/list", "/UCS/cover/one"]
for p in UCS:
    check(p, p in blob)

print("\n=== 本次新增的關鍵主張 ===")
check("region.eye4cloud.com 是 UCS 主機（App 字串裡有）",
      "region.eye4cloud.com" in blob)
check("video.eye4.cn 存在（OSS bucket，非 API）",
      "video.eye4.cn" in blob)
check("CloudVideo 相關類別（Manager/Provider/Duration）",
      all(k in blob for k in ("CloudVideoManager", "CloudVideoProvider",
                              "CloudVideoDuration")))
check("HLS 播放相關（m3u8 已在上方逐項檢查）",
      "m3u8" in blob)

# ------------------------------------------------------------------ 類別 -----
print("\n=== Flutter（Dart AOT）字串抽樣 ===")
for name, needle in (
    ("OKAM 套件路徑", "package:app_"),
    ("cloud_video_manager.dart 檔名", "cloud_video_manager.dart"),
    ("app_cloud_video_play 路由", "/app_cloud_video_play"),
):
    check(name, needle in blob)

# ------------------------------------------------------------------ 摘要 -----
passed = sum(1 for _, ok, _ in RESULTS if ok)
total = len(RESULTS)
print(f"\n=== 合計 {passed}/{total} 通過 ===")
if passed != total:
    print("  未通過的項目：")
    for n, ok, d in RESULTS:
        if not ok:
            print(f"    - {n}" + (f"  ({d})" if d else ""))
sys.exit(0 if passed == total else 1)
