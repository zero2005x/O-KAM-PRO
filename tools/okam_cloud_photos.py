#!/usr/bin/env python3
"""
okam_cloud_photos.py — O-KAM Pro 雲端門鈴快照下載器（完整實測流程）

已實測打通（見 docs/CLOUD_PHOTO_DOWNLOAD.md §8.9–8.11）。完整流程：

  1. 登入 api.eye4.cn  (/user/summary + /login/token)          → api token
  2. 換 gateway token (api-gateway-2.eye4cloud.com /user/login/auto) → gateway token
  3. 列事件  (api-gateway-2.eye4cloud.com /deviceEventMsg/log/findByTimeZone)
            body {"did","date","timeZone":"Asia/Taipei"}       → d009_id + cover(縮圖)
  4. 下載 cover（640×360，阿里 OSS 簽名 URL，30 天有效）

重要結論：**雲端只有 640×360 縮圖快照**；更高解析度原圖在相機 SD 卡（走 P2P），
不在雲端。`/push/fileid`（換原圖 URL）實測回 `[]`（此裝置無雲端原圖）。

用法：
  python3 tools/okam_cloud_photos.py --user <email> --password <pwd> --date 2026-09-05 --out ./out
"""
import argparse, hashlib, json, os, ssl, sys, urllib.request, urllib.error, urllib.parse, uuid

try:                                      # 共用憑證載入器（tools/okam_creds.py）
    from okam_creds import DEFAULT_CONFIG as _DEFAULT_CONFIG
except ImportError:                       # 被當成套件匯入時的路徑後備
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from okam_creds import DEFAULT_CONFIG as _DEFAULT_CONFIG

API = "https://api.eye4.cn"
GW = "https://api-gateway-2.eye4cloud.com"
CLIENT = {
    "client_mark": "OKAMPRO", "oemid": "VSTC", "client_version": "3.0.35",
    "client_number": "79", "client_type": "1", "country_code": "158",
}
UA = "Dart/3.3 (dart:io)"


def _req(url, method="GET", headers=None, body=None, form=False, timeout=30):
    h = {"User-Agent": UA, "Accept": "application/json"}
    if headers:
        h.update(headers)
    data = None
    if body is not None:
        if isinstance(body, (dict, list)):
            data = json.dumps(body).encode(); h["Content-Type"] = "application/json"
        elif isinstance(body, str):
            data = body.encode()
            h["Content-Type"] = "application/x-www-form-urlencoded" if form else "application/json"
    r = urllib.request.Request(url, data=data, headers=h, method=method)
    ctx = ssl.create_default_context()
    try:
        with urllib.request.urlopen(r, timeout=timeout, context=ctx) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def md5(s):
    return hashlib.md5(s.encode()).hexdigest()


def _gateway_for_area(db_area):
    try:
        n = int(str(db_area).strip())
        if 1 <= n <= 9:
            return f"https://api-gateway-{n}.eye4cloud.com"
    except (TypeError, ValueError):
        pass
    return GW


def login(user, pwd, client_uuid=None):
    st, b = _req(f"{API}/user/summary", "POST",
                 body=urllib.parse.urlencode({"name": user, "oemid": "VSTC"}), form=True)
    if st != 200:
        raise RuntimeError(f"resolve user failed: {b.decode('utf-8','ignore')[:120]}")
    summary = json.loads(b)
    uid = summary["userid"]
    gw_origin = _gateway_for_area(summary.get("dbArea"))
    st, b = _req(f"{API}/login/token?userid={uid}&password={md5(pwd)}&type=PC")
    if st != 200:
        raise RuntimeError(f"login failed: {b.decode('utf-8','ignore')[:120]}")
    tok1 = json.loads(b)["token"]

    # gateway token（伺服器自 auth-center 升級後強制要求 client_uuid）
    cid = client_uuid or os.environ.get("OKAM_CLIENT_UUID") or str(uuid.uuid4())
    h2 = {**CLIENT, "token": tok1, "uid": str(uid), "client_uuid": cid,
          "zone": "Asia/Taipei", "language": "zh_FT"}
    st, b = _req(f"{gw_origin}/user/login/auto", "POST", headers=h2, body={"language": "zh_FT"})
    if st != 200:
        raise RuntimeError(f"auto-login failed: {b.decode('utf-8','ignore')[:120]}")
    doc = json.loads(b)
    if doc.get("code") not in (None, 0, 200):
        raise RuntimeError(f"auto-login rejected: code={doc.get('code')} msg={doc.get('msg')}")
    tok2 = doc["data"]["token"]
    return uid, tok2, gw_origin, cid


def list_events(uid, tok, did, date, gw_origin=GW, client_uuid=None):
    h = {**CLIENT, "token": tok, "uid": str(uid)}
    if client_uuid:
        h["client_uuid"] = client_uuid
    st, b = _req(f"{gw_origin}/deviceEventMsg/log/findByTimeZone", "POST", headers=h,
                 body={"did": did, "date": date, "timeZone": "Asia/Taipei"})
    if st != 200:
        raise RuntimeError(f"list events failed: {b.decode('utf-8','ignore')[:120]}")
    j = json.loads(b)
    return j.get("data", [])


def download(url, dest, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    ctx = ssl.create_default_context()
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
        data = r.read()
    with open(dest, "wb") as f:
        f.write(data)
    return len(data)


def load_config(path):
    """載入 JSON 設定檔；不存在則回空 dict。"""
    if not os.path.isfile(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, dict) else {}


def _resolve(arg_val, env_name, cfg, key):
    """優先序：CLI 參數 > 環境變數 > 設定檔。"""
    if arg_val:
        return arg_val
    if os.environ.get(env_name):
        return os.environ[env_name]
    return cfg.get(key)


def main():
    ap = argparse.ArgumentParser(
        description="O-KAM Pro 雲端快照下載器。帳密/UID 建議用環境變數或設定檔，勿寫死在命令列。")
    ap.add_argument("--user", help="Eye4 帳號（email）。優先序：--user > OKAM_USER > 設定檔")
    ap.add_argument("--password", help="Eye4 密碼。優先序：--password > OKAM_PASSWORD > 設定檔")
    ap.add_argument("--did", help="相機 UID。優先序：--did > OKAM_DID > 設定檔")
    ap.add_argument("--client-uuid", help="client_uuid Header（預設讀 OKAM_CLIENT_UUID / 設定檔 / 隨機 UUIDv4）")
    ap.add_argument("--config", default=os.environ.get("OKAM_CONFIG", _DEFAULT_CONFIG),
                    help=f"JSON 設定檔路徑（預設 {_DEFAULT_CONFIG}，可用 OKAM_CONFIG 覆蓋）")
    ap.add_argument("--date", required=True, help="YYYY-MM-DD")
    ap.add_argument("--out", default="cloud_photos")
    args = ap.parse_args()

    cfg = load_config(args.config)
    user = _resolve(args.user, "OKAM_USER", cfg, "user")
    password = _resolve(args.password, "OKAM_PASSWORD", cfg, "password")
    did = _resolve(args.did, "OKAM_DID", cfg, "did")
    client_uuid = _resolve(args.client_uuid, "OKAM_CLIENT_UUID", cfg, "client_uuid")
    if not user or not password:
        sys.exit("缺少帳號/密碼：請用 --user/--password、環境變數 OKAM_USER/OKAM_PASSWORD，"
                 "或設定檔（見 --config，格式 {\"user\":...,\"password\":...,\"did\":...}）")
    if not did:
        sys.exit("缺少相機 UID：請用 --did、環境變數 OKAM_DID，或設定檔的 \"did\" 欄位")

    uid, tok, gw_origin, cid = login(user, password, client_uuid=client_uuid)
    print(f"[*] 登入成功 uid={uid}")
    evs = list_events(uid, tok, did, args.date, gw_origin=gw_origin, client_uuid=cid)
    print(f"[*] {args.date} 共 {len(evs)} 張快照")
    os.makedirs(args.out, exist_ok=True)
    ok = fail = 0
    for i, e in enumerate(evs, 1):
        cover = e.get("cover", "")
        if not cover:
            continue
        ts = e.get("date", 0)
        name = f"{args.date}_{ts}_{i:03d}.jpg"
        dest = os.path.join(args.out, name)
        try:
            n = download(cover, dest)
            print(f"  [{i}/{len(evs)}] {name}  {n} bytes")
            ok += 1
        except Exception as ex:
            print(f"  [{i}/{len(evs)}] 失敗 {name}: {ex}")
            fail += 1
    print(f"[*] 完成：成功 {ok}，失敗 {fail}，輸出目錄 {args.out}")


if __name__ == "__main__":
    main()
