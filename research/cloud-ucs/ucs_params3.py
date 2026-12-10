import json, sys, datetime as dt, urllib.parse
from pathlib import Path
sys.path.insert(0, "tools")
import okam_cloud_photos as ok

cfg = json.loads(Path("research/private/okam_cloud_photos.conf").read_text())
uid, tok = ok.login(cfg["user"], cfg["password"])
h = {**ok.CLIENT, "token": tok, "uid": str(uid)}
G = "https://region.eye4cloud.com"
did, today = cfg["did"], dt.date.today().isoformat()

qs = urllib.parse.urlencode({"did": did, "uid": uid, "date": today,
                             "channel": 0, "timeZone": "Asia/Taipei"})
form = f"did={did}&uid={uid}&date={today}&channel=0&timeZone=Asia/Taipei"

print("  query string：")
for path in ("/UCS/video/summaryl", "/UCS/cover/list"):
    try:
        st, b = ok._req(G + path + "?" + qs, "GET", headers=h)
        print(f"    GET {path:22} -> {b.decode('utf-8','replace')[:150]}")
    except Exception as exc:
        print(f"    GET {path:22} -> {type(exc).__name__}: {str(exc)[:70]}")
print("  form body：")
for path in ("/UCS/video/summaryl", "/UCS/cover/list"):
    try:
        st, b = ok._req(G + path, "POST", headers=h, body=form, form=True)
        print(f"    POST {path:22} -> {b.decode('utf-8','replace')[:150]}")
    except Exception as exc:
        print(f"    POST {path:22} -> {type(exc).__name__}: {str(exc)[:70]}")
print("  POST 但 body 為 query 字串（非 form 編碼）：")
try:
    st, b = ok._req(G + "/UCS/cover/list", "POST", headers=h, body=qs)
    print(f"    -> {b.decode('utf-8','replace')[:150]}")
except Exception as exc:
    print(f"    -> {type(exc).__name__}: {str(exc)[:70]}")
