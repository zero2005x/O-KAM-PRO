#!/usr/bin/env python3
"""check_cloud_endpoints — do the endpoints the replacement app uses still work?

Why this exists
---------------
`android-project` depends on a handful of Eye4 cloud endpoints. Those are not
this project's to control, and the vendor's own app has already moved on: the
three legacy calls below do not appear in v3.0.36's `libapp.so` at all, because
the vendor replaced them with newer flows (`/auth/getToken`, `/device/bindUser`).

Absence from the vendor's Dart snapshot does **not** mean the server dropped
them -- the server and the app version independently. The only way to know is
to call them, which is what this does. Run it after a vendor app update, or
whenever the app's cloud features start misbehaving, and it will say which
endpoint is actually dead rather than leaving it to guesswork.

It is read-only: login, device list, and one event-count call. It never writes,
binds, deletes or downloads.

Two modes
---------
Without credentials it runs a **reachability** probe: each route is called with
deliberately invalid input and the *response body* is compared against a
known-bad-path control. This distinguishes "the route is gone" from "the route
is there and rejected my input", which the status code alone does not:

    /user/summary     404 {"msg":"User does not exist"}   <- route is alive
    /xyzzy            404 {"msg":"Invalid Path"}          <- route is gone

Both are 404. Only the message separates them. That control is why the
reachability mode can say anything useful without an account.

With credentials it additionally completes the whole flow and reports what each
call actually returns.

What each endpoint is for
-------------------------
  /user/summary                        -> numeric user id        (Eye4Api.resolveUserId)
  /login/token                         -> api token             (Eye4Api.loginToken)
  /user/login/auto        (gateway)    -> gateway token         (Eye4Api.autoLogin)
  /PC/device/show                      -> device list           (Eye4Api.listDevices)
  /deviceEventMsg/summary/...          -> per-day event counts  (CloudEventRepository)

Credentials resolve the same way as okam_cloud_photos.py:
CLI > environment (OKAM_USER / OKAM_PASSWORD) > config file.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

API = "https://api.eye4.cn"
GW = "https://api-gateway-2.eye4cloud.com"
AUTH = "https://authentication.eye4.cn"
VUID = "https://vuid.eye4.cn"
WAKE = "https://liteos-master.eye4.cn"

HOSTS = {"api": API, "gw": GW, "auth": AUTH, "vuid": VUID, "wake": WAKE}

CLIENT = {
    "User-Agent": "okhttp/4.12.0",
    "appid": "okam",
    "oemid": "VSTC",
    "lang": "zh_TW",
}

#: Gateway headers required by `api-gateway-*.eye4cloud.com` (`/user/login/auto`
#: and event queries). Since the auth-center JWT rollout, `/user/login/auto`
#: also requires `client_uuid` or it returns HTTP 200 {"code":10001,"msg":"参数不正确"}.
GW_CLIENT = {
    "User-Agent": "Dart/3.3 (dart:io)",
    "Accept": "application/json",
    "client_mark": "OKAMPRO",
    "oemid": "VSTC",
    "client_version": "3.0.35",
    "client_number": "79",
    "client_type": "1",
    "country_code": "158",
}


def _gateway_for_area(db_area) -> str:
    try:
        n = int(str(db_area).strip())
        if 1 <= n <= 9:
            return f"https://api-gateway-{n}.eye4cloud.com"
    except (TypeError, ValueError):
        pass
    return GW

_CTX = ssl.create_default_context()


def _req(url, method="GET", headers=None, body=None, form=False, timeout=30):
    h = dict(CLIENT)
    if headers:
        h.update(headers)
    data = None
    if body is not None:
        data = body.encode() if isinstance(body, str) else body
        h["Content-Type"] = (
            "application/x-www-form-urlencoded" if form else "application/json")
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_CTX) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except Exception as e:  # noqa: BLE001
        return 0, str(e).encode()


def _md5(value: str) -> str:
    return hashlib.md5(value.encode()).hexdigest()


def _jpeg_or_json(body: bytes):
    try:
        return json.loads(body)
    except Exception:  # noqa: BLE001
        return None


class Result:
    def __init__(self) -> None:
        self.rows: list[tuple[str, str, str]] = []

    def add(self, name: str, ok: bool, detail: str) -> None:
        self.rows.append((name, "OK" if ok else "FAIL", detail))

    @property
    def failed(self) -> int:
        return sum(1 for _, s, _ in self.rows if s == "FAIL")


#: The vendor's own "no such route" message. Everything else is an
#: application-level answer, which means the route exists.
NO_ROUTE_MARKER = "Invalid Path"

#: Routes the replacement app depends on, each probed with input that cannot
#: succeed. The point is the answer's *shape*, not its status.
REACHABILITY = [
    ("POST /user/summary",        "api", "POST", "/user/summary",
     "name=nobody@invalid.invalid&oemid=VSTC", True, {}),
    ("GET  /login/token",         "api", "GET",
     "/login/token?userid=0&password=x&type=PC", None, False, {}),
    ("GET  /PC/device/show",      "api", "GET", "/PC/device/show", None, False, {}),
    ("POST /user/login/auto",     "gw",  "POST", "/user/login/auto", "", False, {}),
    ("GET  /deviceEventMsg/summary", "gw", "GET",
     "/deviceEventMsg/summary/findByTimeZone/user"
     "?date=2026-01-01&timeZone=Asia/Taipei&page=1&pageSize=1", None, False, {}),
    # These three are not part of the account flow but the app cannot work
    # without them: the P2P service parameter, virtual-UID resolution, and the
    # battery-camera wake service.
    ("POST /getInitstring",       "auth", "POST", "/getInitstring",
     '{"uid":["ZZZZ"]}', False, {}),
    ("GET  /?vuid=",              "vuid", "GET", "/?vuid=ZZZZ0000ZZZZ", None, False, {}),
    ("GET  / (wake service)",     "wake", "GET", "/", None, False, {}),
]


def reachability() -> Result:
    """Probe each route without credentials, using a control to interpret 404s."""
    r = Result()

    # Control first: what does this server say for a path that cannot exist?
    st, body = _req(f"{API}/definitely/not/a/route/xyzzy")
    control = _jpeg_or_json(body) or {}
    control_msg = control.get("msg", "") if isinstance(control, dict) else ""
    control_gone = NO_ROUTE_MARKER.lower() in control_msg.lower()
    r.add("control: bogus path", control_gone,
          f"http={st} msg={control_msg or body[:40]!r}")
    if not control_gone:
        r.add("reachability probe", False,
              "control did not return the expected 'no such route' answer; "
              "refusing to interpret the rest")
        return r

    for name, host, method, path, body, form, headers in REACHABILITY:
        st, resp = _req(f"{HOSTS[host]}{path}", method,
                        headers=headers, body=body, form=form)
        doc = _jpeg_or_json(resp) or {}
        msg = doc.get("msg", "") if isinstance(doc, dict) else ""
        gone = NO_ROUTE_MARKER.lower() in str(msg).lower()
        r.add(name, not gone and st != 0,
              f"http={st} {'ROUTE GONE' if gone else 'route alive'} "
              f"({msg or resp[:36].decode('utf-8', 'ignore')!r})")
    return r


def check(args) -> Result:
    r = Result()
    client_uuid = args.client_uuid or str(uuid.uuid4())

    # 1. /user/summary -> numeric user id + regional dbArea
    t0 = time.time()
    st, b = _req(f"{API}/user/summary", "POST",
                 body=f"name={urllib.parse.quote(args.user)}&oemid=VSTC", form=True)
    ms = int((time.time() - t0) * 1000)
    doc = _jpeg_or_json(b)
    uid = None
    db_area = None
    if isinstance(doc, dict):
        uid = doc.get("userid") or doc.get("data", {}).get("userid") \
            if isinstance(doc.get("data"), dict) else doc.get("userid")
        db_area = doc.get("dbArea")
    gw_origin = _gateway_for_area(db_area)
    r.add("POST /user/summary", bool(uid),
          f"http={st} {ms}ms uid={'yes' if uid else 'no'} dbArea={db_area if db_area is not None else '-'}")
    if not uid:
        return r  # nothing else can run without a user id

    # 2. /login/token -> api token
    t0 = time.time()
    st, b = _req(f"{API}/login/token?userid={uid}&password={_md5(args.password)}&type=PC")
    ms = int((time.time() - t0) * 1000)
    doc = _jpeg_or_json(b)
    tok = doc.get("token") if isinstance(doc, dict) else None
    r.add("GET  /login/token", bool(tok), f"http={st} {ms}ms token={'yes' if tok else 'no'}")
    if not tok:
        return r

    # 3. gateway /user/login/auto -> gateway token (+ auth-center JWT)
    hdr = {
        **GW_CLIENT,
        "token": tok,
        "uid": str(uid),
        "client_uuid": client_uuid,
        "zone": args.tz,
        "language": "zh_FT",
    }
    t0 = time.time()
    st, b = _req(f"{gw_origin}/user/login/auto", "POST", headers=hdr,
                 body=json.dumps({"language": "zh_FT"}))
    ms = int((time.time() - t0) * 1000)
    doc = _jpeg_or_json(b)
    gw = None
    has_jwt = False
    if isinstance(doc, dict):
        data = doc.get("data")
        if isinstance(data, dict):
            gw = data.get("token")
            has_jwt = bool(data.get("access_token"))
        else:
            gw = doc.get("token")
    r.add("POST /user/login/auto", bool(gw),
          f"http={st} {ms}ms token={'yes' if gw else 'no'} jwt={'yes' if has_jwt else 'no'}")
    if not gw:
        return r

    ghdr = {**GW_CLIENT, "token": gw, "uid": str(uid), "client_uuid": client_uuid}

    # 4. /PC/device/show -> device list (classic Eye4Api.listDevices route)
    t0 = time.time()
    st, b = _req(f"{API}/PC/device/show?userid={uid}&pwd={_md5(args.password)}")
    ms = int((time.time() - t0) * 1000)
    doc = _jpeg_or_json(b)
    devices = None
    if isinstance(doc, list):
        devices = doc
    elif isinstance(doc, dict):
        payload = doc.get("data") if isinstance(doc.get("data"), (list, dict)) else doc
        if isinstance(payload, list):
            devices = payload
        elif isinstance(payload, dict):
            devices = payload.get("list") or payload.get("device")
    found = len(devices) if isinstance(devices, list) else 0
    r.add("GET  /PC/device/show", st == 200 and isinstance(devices, list),
          f"http={st} {ms}ms devices={found}")

    # 5. event count summary (gateway host, as the app uses it)
    t0 = time.time()
    st, b = _req(
        f"{gw_origin}/deviceEventMsg/summary/findByTimeZone/user",
        "POST",
        headers=ghdr,
        body=json.dumps({"timeZone": args.tz}))
    ms = int((time.time() - t0) * 1000)
    doc = _jpeg_or_json(b)
    biz_ok = isinstance(doc, dict) and doc.get("code") in (None, 0, 200)
    r.add("POST /deviceEventMsg/summary/...", st == 200 and biz_ok,
          f"http={st} {ms}ms shape={'json' if doc is not None else 'non-json'}")

    return r


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--user", help="Eye4 account. Priority: --user > OKAM_USER > config")
    ap.add_argument("--password", help="Priority: --password > OKAM_PASSWORD > config")
    ap.add_argument("--client-uuid", help="Priority: --client-uuid > OKAM_CLIENT_UUID > config > random UUIDv4")
    ap.add_argument("--date", default="", help="YYYY-MM-DD for the event summary (default: today)")
    ap.add_argument("--tz", default="Asia/Taipei")
    ap.add_argument("--config", default=os.environ.get("OKAM_CONFIG", "okam_cloud_photos.conf"))
    ap.add_argument("--json", action="store_true", help="emit machine-readable output")
    args = ap.parse_args()

    cfg = {}
    if os.path.isfile(args.config):
        try:
            cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            cfg = {}
    args.user = args.user or os.environ.get("OKAM_USER") or cfg.get("user")
    args.password = args.password or os.environ.get("OKAM_PASSWORD") or cfg.get("password")
    args.client_uuid = args.client_uuid or os.environ.get("OKAM_CLIENT_UUID") or cfg.get("client_uuid")

    if not (args.user and args.password):
        # No account: still worth running, because "is the route still there"
        # is the question that matters after a vendor update, and it does not
        # need one.
        mode = "reachability (no credentials)"
        res = reachability()
    else:
        mode = "full flow (with credentials)"
        res = check(args)

    if args.json:
        print(json.dumps({"results": [
            {"endpoint": n, "status": s, "detail": d} for n, s, d in res.rows]},
            ensure_ascii=False, indent=2))
    else:
        print(f"Endpoint health for the replacement app's cloud flow -- {mode}")
        print("=" * 66)
        for name, status, detail in res.rows:
            print(f"  [{status:4}] {name:38} {detail}")
        print()
        if res.failed:
            print(f"{res.failed} endpoint(s) FAILED.")
            print("The replacement app's cloud features that depend on them will not work.")
            print("Compare against docs/PROTOCOL.md 2.6.1 for what the vendor moved to.")
            print("In reachability mode, 'ROUTE GONE' means the server no longer serves it.")
        else:
            print("All endpoints the replacement app uses responded.")
    return 1 if res.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
