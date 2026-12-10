import json, sys, datetime as dt
from pathlib import Path
sys.path.insert(0, "tools")
import okam_cloud_photos as ok

cfg = json.loads(Path("research/private/okam_cloud_photos.conf").read_text())
uid, tok = ok.login(cfg["user"], cfg["password"])
h = {**ok.CLIENT, "token": tok, "uid": str(uid)}
G = "https://region.eye4cloud.com"
did = cfg["did"]
today = dt.date.today().isoformat()
yday = (dt.date.today() - dt.timedelta(days=1)).isoformat()

cands = [
    {},
    {"did": did},
    {"did": did, "date": today},
    {"did": did, "date": today, "channel": 0},
    {"did": did, "startTime": today, "endTime": today},
    {"did": did, "startTime": f"{today} 00:00:00", "endTime": f"{today} 23:59:59"},
    {"did": did, "startTime": f"{yday} 00:00:00", "endTime": f"{today} 23:59:59", "channel": 0},
    {"did": did, "date": today, "timeZone": "Asia/Taipei"},
]
for body in cands:
    try:
        st, b = ok._req(G + "/UCS/video/summaryl", "POST", headers=h, body=body)
        msg = b.decode("utf-8", "replace")[:200].replace("\n", " ")
        print(f"  {str(list(body.keys())):62} -> {msg}")
    except Exception as exc:
        print(f"  {str(list(body.keys())):62} -> {type(exc).__name__}")
