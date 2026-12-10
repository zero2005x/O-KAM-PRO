#!/usr/bin/env python3
"""HTTPS on the interface, and the one mistake that breaks login silently.

`Secure` on the session cookie is required over TLS and fatal over plain http:
a browser never sends a Secure cookie to a private address over http, so the
login POST returns 303, the redirect arrives without a session, and the user is
back at the login form. That reads as "wrong password", not as "the server was
configured wrong", which is why it is worth a test rather than a comment.

The check is on the cookie the server actually sends, over each transport.

Run:  .venv-face/bin/python tools/okam-watch/tests/test_web_tls.py
"""
import http.cookiejar
import json
import os
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

FAILURES = []


def check(name, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}"
          + (f"  -- {detail}" if detail and not cond else ""))
    if not cond:
        FAILURES.append(name)


def boot(tmp, cert=None, key=None):
    from lib import webui
    from lib.config import load_config, resolve_paths
    cfg_path = tmp / "config.json"
    cfg_path.write_text(json.dumps({"paths": {
        "gallery": "state/gallery", "store": "state/events.db",
        "captures": "state/captures"}, "notify": {}}))
    config = resolve_paths(load_config(cfg_path))
    config["_config_path"] = str(cfg_path)
    ctx = webui.Ctx(config)
    server = webui.Server(("127.0.0.1", 0), webui.Handler, ctx)
    tls = {"cert": str(cert), "key": str(key)} if cert else None
    scheme = "http"
    if tls:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(tls["cert"], tls["key"])
        server.socket = context.wrap_socket(server.socket, server_side=True)
        ctx.tls = True
        scheme = "https"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"{scheme}://127.0.0.1:{server.server_address[1]}", ctx


def login(base, cafile=None, verify=True):
    """Log in, and report the Set-Cookie header the server sent."""
    ctx = None
    if base.startswith("https"):
        ctx = ssl.create_default_context(cafile=cafile)
        if not verify:
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(jar),
        urllib.request.HTTPSHandler(context=ctx) if ctx else urllib.request.HTTPHandler())
    seen = {}

    class Sniff(urllib.request.BaseHandler):
        def http_response(self, request, response):
            sc = response.headers.get("Set-Cookie")
            if sc:
                seen.setdefault("cookie", sc)
            return response
        https_response = http_response

    opener.add_handler(Sniff())
    _s, html = _get(opener, base + "/login")
    marker = 'name="csrf" value="'
    i = html.find(marker)
    token = html[i + len(marker):html.find('"', i + len(marker))] if i >= 0 else ""
    body = urllib.parse.urlencode({"username": "boss", "password": "boss-pass-12345",
                                   "csrf": token}).encode()
    try:
        with opener.open(urllib.request.Request(base + "/login", data=body), timeout=20) as r:
            final = r.status
            page = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        final, page = exc.code, exc.read().decode("utf-8", "replace")
    return seen.get("cookie", ""), final, page


def _get(opener, url):
    try:
        with opener.open(url, timeout=20) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")


def main() -> int:
    from lib import accounts as acc

    tmp = Path(tempfile.mkdtemp(prefix="okam-tls-"))
    try:
        (tmp / "state/gallery").mkdir(parents=True)
        store = acc.AccountStore(tmp / "state/accounts.json")
        store.add("boss", "boss-pass-12345", role="admin")
        store.save()

        # ---- plain http: no Secure, or the browser drops the cookie ------
        server, base, ctx = boot(tmp)
        check("沒有 TLS 時 ctx.tls 是 False", ctx.tls is False)
        cookie, status, page = login(base)
        check("plain http 登入成功", status == 200 and "登出" in page,
              f"{status} {page[:80]}")
        check("plain http 的 cookie 沒有 Secure", "Secure" not in cookie, cookie)
        check("plain http 的 cookie 仍有 HttpOnly 與 SameSite",
              "HttpOnly" in cookie and "SameSite=Lax" in cookie, cookie)
        server.shutdown()

        # ---- generate a certificate --------------------------------------
        tlsdir = tmp / "tls"
        result = subprocess.run(
            [ "bash", str(ROOT / "make-tls-cert.sh"),
             "--dir", str(tlsdir), "--name", "localhost", "--ip", "127.0.0.1"],
            capture_output=True, text=True, timeout=120)
        check("憑證產生成功", result.returncode == 0, result.stderr[-200:])
        check("CA 金鑰是 0600",
              (tlsdir / "ca.key").is_file() and
              oct((tlsdir / "ca.key").stat().st_mode)[-3:] == "600",
              oct((tlsdir / "ca.key").stat().st_mode)[-3:] if (tlsdir / "ca.key").is_file() else "missing")
        check("伺服器憑證存在", (tlsdir / "server.crt").is_file())
        check("SAN 含 DNS 與 IP",
              "DNS:localhost" in subprocess.run(
                  ["openssl", "x509", "-in", str(tlsdir / "server.crt"),
                   "-noout", "-ext", "subjectAltName"],
                  capture_output=True, text=True).stdout
              and "IP Address:127.0.0.1" in subprocess.run(
                  ["openssl", "x509", "-in", str(tlsdir / "server.crt"),
                   "-noout", "-ext", "subjectAltName"],
                  capture_output=True, text=True).stdout)

        # ---- re-issuing keeps the same CA ---------------------------------
        ca_before = (tlsdir / "ca.crt").read_bytes()
        subprocess.run([ "bash", str(ROOT / "make-tls-cert.sh"),
                        "--dir", str(tlsdir), "--name", "localhost",
                        "--ip", "127.0.0.1", "--force"],
                       capture_output=True, text=True, timeout=120)
        check("重新簽發後 CA 不變（裝置不必重裝）",
              (tlsdir / "ca.crt").read_bytes() == ca_before)

        # ---- https: Secure present, and the chain verifies ----------------
        server, base, ctx = boot(tmp, tlsdir / "server.crt", tlsdir / "server.key")
        check("有 TLS 時 ctx.tls 是 True", ctx.tls is True)
        cookie, status, page = login(base, cafile=str(tlsdir / "ca.crt"))
        check("https 登入成功且憑證鏈通過驗證",
              status == 200 and "登出" in page, f"{status} {page[:80]}")
        check("https 的 cookie 有 Secure", "Secure" in cookie, cookie)
        server.shutdown()

        # ---- a wrong CA must fail: proof the verification is real --------
        other = tmp / "other"
        subprocess.run([ "bash", str(ROOT / "make-tls-cert.sh"),
                        "--dir", str(other), "--name", "localhost",
                        "--ip", "127.0.0.1"],
                       capture_output=True, text=True, timeout=120)
        server, base, _ctx = boot(tmp, tlsdir / "server.crt", tlsdir / "server.key")
        failed = False
        try:
            login(base, cafile=str(other / "ca.crt"))
        except ssl.SSLCertVerificationError:
            failed = True
        except urllib.error.URLError as exc:
            failed = isinstance(exc.reason, ssl.SSLCertVerificationError)
        check("用別的 CA 驗證會失敗（證明驗證是真的）", failed)
        server.shutdown()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    if FAILURES:
        print(f"FAILED ({len(FAILURES)}): " + "; ".join(FAILURES))
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
