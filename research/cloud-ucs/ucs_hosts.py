import json, sys
from pathlib import Path
sys.path.insert(0, "tools")
import okam_cloud_photos as ok

cfg = json.loads(Path("research/private/okam_cloud_photos.conf").read_text())
uid, tok = ok.login(cfg["user"], cfg["password"])
h = {**ok.CLIENT, "token": tok, "uid": str(uid)}
HOSTS = ["https://api-gateway-1.eye4cloud.com", "https://api-gateway-2.eye4cloud.com",
         "https://region.eye4cloud.com", "https://appyy.eye4cloud.com",
         "https://api.eye4.cn", "https://iot-app-open-api.eye4.cn",
         "https://gateway.eye4.cn"]
for host in HOSTS:
    try:
        st, b = ok._req(host + "/UCS/video/summaryl", "POST", headers=h,
                        body={"did": cfg["did"]})
        msg = b.decode("utf-8", "replace")[:90].replace("\n", " ")
        known = "未知路由" not in msg and "Invalid Path" not in msg
        print(f"  {'★' if known else ' '} {host:42} {msg}")
    except Exception as exc:
        print(f"    {host:42} {type(exc).__name__}: {str(exc)[:60]}")
