import json, sys
from pathlib import Path
sys.path.insert(0, "tools")
import okam_cloud_photos as ok

cfg = json.loads(Path("research/private/okam_cloud_photos.conf").read_text())
G = "https://gateway.eye4.cn"
st, b = ok._req(f"{ok.API}/user/summary", "POST",
                body=f"name={cfg['user']}&oemid=VSTC", form=True)
userid = json.loads(b)["userid"]

print("  不帶 token，試各登入形式：")
tries = [
    ("POST /user/login form", "POST", "/user/login",
     f"name={cfg['user']}&password={ok.md5(cfg['password'])}&oemid=VSTC", True, {}),
    ("POST /user/login json", "POST", "/user/login",
     {"userid": userid, "password": ok.md5(cfg["password"]), "oemid": "VSTC"}, False, {}),
    ("POST /user/login/auto", "POST", "/user/login/auto",
     {"userid": userid, "password": ok.md5(cfg["password"])}, False, {"language": "zh_FT"}),
    ("GET /login/token", "GET",
     f"/login/token?userid={userid}&password={ok.md5(cfg['password'])}&type=PC",
     None, False, {}),
]
for label, method, path, body, form, extra in tries:
    try:
        h = {**ok.CLIENT, **extra}
        st, b = ok._req(G + path, method, headers=h, body=body, form=form)
        print(f"  {label:24} HTTP {st}: {b.decode('utf-8','replace')[:170]}")
    except Exception as exc:
        print(f"  {label:24} {type(exc).__name__}: {str(exc)[:80]}")
