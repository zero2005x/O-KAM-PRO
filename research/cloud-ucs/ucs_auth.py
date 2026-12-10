import json, sys
from pathlib import Path
sys.path.insert(0, "tools")
import okam_cloud_photos as ok

cfg = json.loads(Path("research/private/okam_cloud_photos.conf").read_text())
G = "https://gateway.eye4.cn"

# 1. 用既有的 token 試（已知會失敗，作為對照）
uid, tok = ok.login(cfg["user"], cfg["password"])
h = {**ok.CLIENT, "token": tok, "uid": str(uid)}
st, b = ok._req(G + "/UCS/video/summaryl", "POST", headers=h, body={"did": cfg["did"]})
print(f"  用 api-gateway-2 的 token -> {b.decode('utf-8','replace')[:120]}")

# 2. 試 gateway.eye4.cn 自己的 login/auto
for path in ("/user/login/auto", "/user/login", "/login/auto"):
    try:
        h2 = {**ok.CLIENT, "token": tok, "uid": str(uid),
              "zone": "Asia/Taipei", "language": "zh_FT"}
        st, b = ok._req(G + path, "POST", headers=h2, body={"language": "zh_FT"})
        print(f"  POST {path:20} HTTP {st}: {b.decode('utf-8','replace')[:200]}")
    except Exception as exc:
        print(f"  POST {path:20} {type(exc).__name__}: {str(exc)[:90]}")
