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

big = {
    "did": did, "uid": did, "vuid": did, "deviceId": did, "device_id": did,
    "date": today, "day": today, "time": today, "startTime": today, "endTime": today,
    "start_time": today, "end_time": today, "beginTime": today,
    "channel": 0, "chn": 0, "channelId": 0,
    "timeZone": "Asia/Taipei", "tz": "Asia/Taipei", "zone": "Asia/Taipei",
    "page": 1, "pageNum": 1, "pageSize": 20, "index": 0, "count": 20,
    "type": 0, "videoType": 0, "streamType": 0, "language": "zh_FT",
}
for path in ("/UCS/video/summaryl", "/UCS/cover/list", "/UCS/video/timelines"):
    try:
        st, b = ok._req(G + path, "POST", headers=h, body=big)
        print(f"  {path:24} -> {b.decode('utf-8','replace')[:180]}")
    except Exception as exc:
        print(f"  {path:24} -> {type(exc).__name__}: {str(exc)[:70]}")
