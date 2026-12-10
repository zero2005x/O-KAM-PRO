"""Probe the /UCS/video/* endpoints to learn their request/response shape."""
import json, sys, datetime as dt
from pathlib import Path
sys.path.insert(0, "tools")
import okam_cloud_photos as ok

cfg = json.loads(Path("research/private/okam_cloud_photos.conf").read_text())
uid, tok = ok.login(cfg["user"], cfg["password"])
did = cfg["did"]
h = {**ok.CLIENT, "token": tok, "uid": str(uid)}
today = dt.date.today().isoformat()

print("  用今天的日期試各端點（只印回應前 300 字元）\n")
paths = ["/UCS/video/summaryl", "/UCS/video/timelines", "/UCS/video/summary",
         "/UCS/video/getURL", "/UCS/video/m3u8"]
bodies = [
    {"did": did, "date": today},
    {"did": did, "date": today, "channel": 0},
    {"did": did, "startTime": today, "endTime": today},
]
for p in paths:
    for body in bodies[:1]:
        for base in ("https://api-gateway-2.eye4cloud.com",):
            try:
                st, b = ok._req(base + p, "POST", headers=h, body=body)
                txt = b.decode("utf-8", "replace")[:300]
                print(f"  POST {p}  body={list(body.keys())}")
                print(f"    HTTP {st}: {txt}")
            except Exception as exc:
                print(f"  POST {p}: {type(exc).__name__}: {exc}")
        print()
