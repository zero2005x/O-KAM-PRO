import json, sys
from pathlib import Path
sys.path.insert(0, "tools")
import okam_cloud_photos as ok

cfg = json.loads(Path("research/private/okam_cloud_photos.conf").read_text())
G = "https://gateway.eye4.cn"

# 先拿 api.eye4.cn 的 token（工具的 login 內部就是這樣）
st, b = ok._req(f"{ok.API}/user/summary", "POST",
                body=f"name={cfg['user']}&oemid=VSTC", form=True)
userid = json.loads(b)["userid"]
st, b = ok._req(f"{ok.API}/login/token?userid={userid}"
                f"&password={ok.md5(cfg['password'])}&type=PC")
tok1 = json.loads(b)["token"]
print(f"  已取得 api.eye4.cn 的 token（前 8 碼 {tok1[:8]}…）\n")

for body in (
    {"userid": userid, "token": tok1, "language": "zh_FT"},
    {"userid": userid, "password": ok.md5(cfg["password"]), "type": "PC"},
    {"userid": userid, "token": tok1, "password": ok.md5(cfg["password"]), "type": "PC"},
):
    try:
        st, b = ok._req(G + "/login/auto", "POST",
                        headers={**ok.CLIENT, "language": "zh_FT"}, body=body)
        print(f"  body={list(body.keys())}")
        print(f"    HTTP {st}: {b.decode('utf-8','replace')[:220]}\n")
    except Exception as exc:
        print(f"  {type(exc).__name__}: {str(exc)[:100]}\n")
