import sys, re, time
from pathlib import Path
# Runs ON THE PI: cd ~/okam-watch/okam-watch first, or set this path.
sys.path.insert(0, "/home/pi/okam-watch/okam-watch")
from lib.config import load_config, resolve_paths
from lib.session import CameraSession

PI = "<PI_IP>"
PROBE_FILE = "/okam-phase2-probe-does-not-exist.bin"
CGI = f"auto_download_file.cgi?server={PI}&file={PROBE_FILE}&type=2&port=8080&"

cfg = resolve_paths(load_config(Path("/home/pi/okam-watch/okam-watch/config.json")))
with CameraSession(cfg) as s:
    s.ensure()

    # 1. 先把目前的升級設定讀出來（才知道要還原成什麼）
    body = s.cgi("get_params.cgi?", timeout=20).rstrip(b"\x00").decode("utf-8", "replace")
    vals = {}
    for line in body.splitlines():
        m = re.match(r'\s*var\s+([A-Za-z0-9_]+)\s*=\s*(.*?);', line)
        if m:
            vals[m.group(1)] = m.group(2).strip().strip('"')
    keys = [k for k in vals if re.search(r"upgrade|auto|firmware|ver", k, re.I)]
    print(f"  get_params.cgi 共 {len(vals)} 個變數")
    print(f"  與升級相關的鍵（{len(keys)} 個）：")
    for k in sorted(keys):
        print(f"    {k:28} = {vals[k][:60]}")
    if not keys:
        print("    （沒有 —— 升級設定不在 get_params.cgi 裡）")

    # 2. 送探測指令
    print(f"\n  送出：{CGI[:100]}")
    raw = s.cgi(CGI, timeout=25)
    print(f"  回應：{raw.rstrip(chr(0).encode()).decode('utf-8','replace')[:200]!r}")

    # 3. 等相機來抓
    print("\n  等待相機發起 HTTP 請求（最多 45 秒）…")
    time.sleep(45)
print("  session 已關閉")
