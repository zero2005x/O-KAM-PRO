import sys, time
from pathlib import Path
# Runs ON THE PI: cd ~/okam-watch/okam-watch first, or set this path.
sys.path.insert(0, "/home/pi/okam-watch/okam-watch")
from lib.config import load_config, resolve_paths
from lib.session import CameraSession

cfg = resolve_paths(load_config(Path("/home/pi/okam-watch/okam-watch/config.json")))
print("  還原：把升級來源指向相機自己（無法連線、不可能誤燒）")
with CameraSession(cfg) as s:
    s.ensure()
    try:
        raw = s.cgi("auto_download_file.cgi?server=127.0.0.1&file=/none&type=0&port=1&",
                    timeout=15)
        print(f"  回應：{raw.rstrip(chr(0).encode()).decode('utf-8','replace')[:120]!r}")
    except Exception as exc:
        print(f"  （未收到回應：{type(exc).__name__} —— 相機照慣例直接去做事了）")
    # 確認相機仍正常回應
    body = s.cgi("get_status.cgi?", timeout=15).rstrip(b"\x00").decode("utf-8","replace")
    import re
    vals = dict(re.findall(r'var\s+(\w+)\s*=\s*"?([^";]*)"?;', body))
    print(f"  相機狀態：電量 {vals.get('batteryRate','?')}%  "
          f"SD {vals.get('sdstatus','?')}  版本 {vals.get('soft_version','?')}")
