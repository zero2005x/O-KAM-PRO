import json, sys
from pathlib import Path
sys.path.insert(0, "tools")
import okam_cloud_photos as ok

cfg = json.loads(Path("research/private/okam_cloud_photos.conf").read_text())
uid, tok = ok.login(cfg["user"], cfg["password"])
G = "https://gateway.eye4.cn"
print(f"  token 前 8 碼 {tok[:8]}…（api-gateway-2 發的）\n")

variants = [
    ("token header (現行)", {**ok.CLIENT, "token": tok, "uid": str(uid)}),
    ("Authorization Bearer", {**ok.CLIENT, "Authorization": f"Bearer {tok}", "uid": str(uid)}),
    ("ucs-token", {**ok.CLIENT, "ucs-token": tok, "uid": str(uid)}),
    ("access_token", {**ok.CLIENT, "access_token": tok, "uid": str(uid)}),
    ("無 token", {**ok.CLIENT, "uid": str(uid)}),
]
for label, h in variants:
    try:
        st, b = ok._req(G + "/UCS/video/summaryl", "POST", headers=h, body={"did": cfg["did"]})
        print(f"  {label:22} -> {b.decode('utf-8','replace')[:110]}")
    except Exception as exc:
        print(f"  {label:22} -> {type(exc).__name__}: {str(exc)[:70]}")

print()
# 試 query 參數攜帶 token
for label, path in (("token 在 query", f"/UCS/video/summaryl?token={tok}&uid={uid}"),
                    ("GET + token query", f"/UCS/video/summaryl?token={tok}&uid={uid}&did={cfg['did']}")):
    try:
        st, b = ok._req(G + path, "GET", headers={**ok.CLIENT})
        print(f"  {label:22} -> {b.decode('utf-8','replace')[:110]}")
    except Exception as exc:
        print(f"  {label:22} -> {type(exc).__name__}: {str(exc)[:70]}")
