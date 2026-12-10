import json, sys, datetime as dt
from pathlib import Path
sys.path.insert(0, "tools")
import okam_cloud_photos as ok

cfg = json.loads(Path("research/private/okam_cloud_photos.conf").read_text())
uid, tok = ok.login(cfg["user"], cfg["password"])
did = cfg["did"]
h = {**ok.CLIENT, "token": tok, "uid": str(uid)}
today = dt.date.today().isoformat()

HOSTS = ["https://video.eye4.cn", "https://api.eye4.cn",
         "https://api-gateway-1.eye4cloud.com", "https://gateway.eye4.cn"]
PATHS = ["/UCS/video/summaryl", "/UCS/video/timelines", "/UCS/cover/list"]

for host in HOSTS:
    print(f"=== {host} ===")
    for p in PATHS:
        try:
            st, b = ok._req(host + p, "POST", headers=h,
                            body={"did": did, "date": today})
            print(f"  {p:24} HTTP {st}: {b.decode('utf-8','replace')[:180]}")
        except Exception as exc:
            print(f"  {p:24} {type(exc).__name__}: {str(exc)[:100]}")
    print()
