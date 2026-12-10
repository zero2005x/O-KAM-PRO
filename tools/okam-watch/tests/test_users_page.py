#!/usr/bin/env python3
"""End-to-end test for the account-management page.

Boots the real HTTP server against a throwaway state directory and drives the
real forms with the real CSRF token. Calling the handler functions directly
would have missed the four times a route landed in the wrong handler, so the
test goes over the socket.
"""
import http.cookiejar
import json
import os
import shutil
import sys
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
# Only tools/okam-watch goes on the path: inserting the parent too would put
# the unrelated tools/lib package ahead of okam-watch's own lib.
sys.path.insert(0, ROOT)

FAILURES = []


def _capability_count():
    """How many capabilities exist, taken from the code rather than typed."""
    import re
    src = (Path(__file__).resolve().parents[1] / "lib" / "permissions.py")
    body = src.read_text(encoding="utf-8").split("CAPABILITIES", 1)[1]
    return len(re.findall(r'^\s{4}"', body.split("}", 1)[0], re.M))


CAPABILITY_COUNT = ()  # placeholder, filled in main()


def check(name, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  -- {detail}" if detail and not cond else ""))
    if not cond:
        FAILURES.append(name)


def _code_for(secret, at=None):
    """The TOTP code for a moment, so the test can confirm an enrolment.

    Pinned to one timestamp: generating at one instant and verifying at
    another can straddle a 30-second step and fail for no reason.
    """
    from lib import totp
    import time
    return totp.code_at(secret, at=time.time() if at is None else at)


class Client:
    def __init__(self, base):
        self.base = base
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar))

    def get(self, path):
        try:
            with self.opener.open(self.base + path, timeout=10) as r:
                return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode("utf-8", "replace")

    def post(self, path, fields):
        body = urllib.parse.urlencode(fields, doseq=True).encode()
        req = urllib.request.Request(self.base + path, data=body)
        try:
            with self.opener.open(req, timeout=10) as r:
                return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode("utf-8", "replace")

    def csrf(self, path):
        """Scrape the CSRF token out of a page the way a browser would."""
        _status, html = self.get(path)
        marker = 'name="csrf" value="'
        i = html.find(marker)
        if i < 0:
            return ""
        return html[i + len(marker):html.find('"', i + len(marker))]

    def login(self, user, password, code=None):
        token = self.csrf("/login")
        status, html = self.post("/login", {"username": user,
                                            "password": password,
                                            "csrf": token})
        if status == 200 and "驗證碼" in html:
            token = self.csrf("/mfa/verify")
            status, html = self.post("/mfa/verify", {"code": code or "",
                                                     "csrf": token})
        return status, html


def main():
    from lib import accounts as acc
    from lib import webui
    from lib.config import load_config, resolve_paths

    from lib.permissions import from_preset as _fp
    global from_preset, CAPABILITY_COUNT
    from_preset = _fp
    CAPABILITY_COUNT = (0,) * _capability_count()

    # ---- every navigable page must be behind a read check ---------------
    # The account roster shipped once with a route but no entry in the
    # `needed` table, which made it readable by any logged-in viewer. The
    # table is a dict lookup, so a missing key fails open.
    from lib.permissions import NAV_FOR
    src = (Path(__file__).resolve().parents[1] / "lib" / "webui.py").read_text(
        encoding="utf-8")
    needed_src = src.split("needed = {", 1)[1].split("}.get(path)", 1)[0]
    for nav_path in NAV_FOR:
        # /mfa is deliberately ungated: it is where a person manages their own
        # second factor, and requiring a capability to protect your own
        # account would lock out exactly the accounts that need it most.
        if nav_path in ("", "/", "/mfa"):
            continue
        check(f"{nav_path} 有讀取權限檢查", f'"{nav_path}"' in needed_src,
              "在 needed 表中找不到")

    tmp = tempfile.mkdtemp(prefix="okam-users-test-")
    try:
        config_path = os.path.join(tmp, "config.json")
        with open(config_path, "w") as fh:
            json.dump({"paths": {"gallery": "state/gallery",
                                 "store": "state/events.db",
                                 "captures": "state/captures"},
                       "notify": {}}, fh)
        # A stand-in for ntfy, so "the owner is notified" is checked by
        # receiving the message rather than by trusting the call site.
        received = []
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        class Sink(BaseHTTPRequestHandler):
            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                self.rfile.read(n)
                received.append({"title": urllib.parse.unquote(
                    self.headers.get("Title") or ""),
                    "message": urllib.parse.unquote(
                        self.headers.get("Message") or "")})
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"ok")

            def log_message(self, *_a):
                pass

        sink = ThreadingHTTPServer(("127.0.0.1", 0), Sink)
        threading.Thread(target=sink.serve_forever, daemon=True).start()
        sink_url = f"http://127.0.0.1:{sink.server_address[1]}"

        config = resolve_paths(load_config(Path(config_path)))
        config["notify"] = {"ntfy": {"server": sink_url, "topic": "test-topic"}}
        config["_config_path"] = config_path
        os.makedirs(os.path.join(tmp, "state", "gallery", "crops"),
                    exist_ok=True)
        accounts_path = os.path.join(tmp, "state", "accounts.json")

        # Seed two accounts directly at the store level.
        store = acc.AccountStore(accounts_path)
        store.add("boss", "boss-pass-12345", role="admin")
        store.add("kid", "kid-pass-12345", role="viewer")
        store.save()

        ctx = webui.Ctx(config)
        server = webui.Server(("127.0.0.1", 0), webui.Handler, ctx)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{port}"
        print(f"  server on {base}")

        # ---- a non-manager must not reach the page ------------------------
        kid = Client(base)
        kid.login("kid", "kid-pass-12345")
        status, html = kid.get("/users")
        check("viewer 被擋在 /users 外", status == 403, f"status={status}")
        check("viewer 看不到新增表單", "/users/create" not in html)
        check("viewer 看不到其他人的 email 欄位", 'name="email"' not in html)

        kid_token = kid.csrf("/settings")
        status, _ = kid.post("/users/create",
                             {"username": "sneaky", "role": "admin",
                              "csrf": kid_token})
        check("viewer 不能建立帳號", status == 403, f"status={status}")
        store = acc.AccountStore(accounts_path)
        check("viewer 的嘗試沒有留下帳號", "sneaky" not in store.accounts)

        # ---- the manager can --------------------------------------------
        boss = Client(base)
        status, html = boss.login("boss", "boss-pass-12345")
        check("boss 登入成功", status == 200 and "登出" in html, f"status={status}")
        status, html = boss.get("/users")
        check("boss 開得了 /users", status == 200, f"status={status}")
        check("列出兩個帳號", "boss" in html and "kid" in html)
        check("有新增表單", 'action="/users/create"' in html)
        listed = html.count('action="/users/') - html.count("/capabilities")
        n_caps = len(CAPABILITY_COUNT)
        check("每個帳號一組核取方塊",
              html.count('name="cap"') == n_caps * 2,
              f"count={html.count('name=\"cap\"')}, accounts=2, caps={n_caps}")

        token = boss.csrf("/users")

        # ---- create ------------------------------------------------------
        status, html = boss.post("/users/create",
                                 {"username": "Newbie", "role": "operator",
                                  "display_name": "新同學", "csrf": token})
        check("建立帳號成功", status == 200 and "已建立 newbie" in html,
              f"status={status}")
        store = acc.AccountStore(accounts_path)
        check("帳號真的存在", "newbie" in store.accounts)
        check("帳號名稱被正規化為小寫", "Newbie" not in store.accounts)
        newbie = store.accounts["newbie"]
        check("新帳號必須改密碼", newbie.must_change_password)
        from lib.permissions import from_preset
        check("operator 拿到 operator 預設的權限",
              sorted(newbie.capabilities) == from_preset("operator"),
              f"{sorted(newbie.capabilities)} != {from_preset('operator')}")
        check("暫時密碼顯示在頁面上", "暫時密碼" in html)
        # The generated password must appear exactly once and be usable.
        import re
        m = re.search(r"font-size:16px\">([^<]+)</code>", html)
        check("抓得到顯示的暫時密碼", bool(m))
        temp_password = m.group(1) if m else ""

        # ---- the temporary password works and forces a change -------------
        nb = Client(base)
        status, html = nb.login("newbie", temp_password)
        check("新帳號可用暫時密碼登入", status == 200, f"status={status}")
        check("登入後被要求改密碼", "change-password" in html or "更改密碼" in html,
              html[:200])

        # ---- capabilities ------------------------------------------------
        token = boss.csrf("/users")
        caps = ["view.faces", "view.events", "manage.gallery"]
        fields = [("csrf", token)] + [("cap", c) for c in caps]
        status, html = boss.post("/users/kid/capabilities", fields)
        check("儲存權限回 200", status == 200, f"status={status}")
        store = acc.AccountStore(accounts_path)
        check("三項權限全部寫入（不是只寫第一項）",
              sorted(store.accounts["kid"].capabilities) == sorted(caps),
              str(store.accounts["kid"].capabilities))
        check("頁面回報已更新", "權限已更新" in html)

        # ---- the last manager cannot be demoted --------------------------
        token = boss.csrf("/users")
        fields = [("csrf", token)] + [("cap", c) for c in ["view.faces"]]
        status, html = boss.post("/users/boss/capabilities", fields)
        store = acc.AccountStore(accounts_path)
        check("最後一個管理者不能被降權",
              "accounts.manage" in store.accounts["boss"].capabilities,
              str(store.accounts["boss"].capabilities))
        check("降權失敗有說明原因", "最後" in html or "last" in html, html[:300])

        # ---- the last manager cannot be removed --------------------------
        token = boss.csrf("/users")
        status, html = boss.post("/users/boss/remove", {"csrf": token})
        store = acc.AccountStore(accounts_path)
        check("不能移除自己", "boss" in store.accounts)
        token = boss.csrf("/users")
        status, html = boss.post("/users/kid/remove", {"csrf": token})
        store = acc.AccountStore(accounts_path)
        check("可以移除別人", "kid" not in store.accounts, f"status={status}")

        # ---- admin password reset forces a change ------------------------
        token = boss.csrf("/users")
        status, html = boss.post("/users/newbie/password",
                                 {"password": "", "csrf": token})
        check("重設密碼成功", status == 200 and "已重設" in html, f"status={status}")
        store = acc.AccountStore(accounts_path)
        check("管理員重設後仍須改密碼", store.accounts["newbie"].must_change_password)

        # ---- data survives a reload from disk ----------------------------
        fresh = acc.AccountStore(accounts_path)
        check("重讀檔案後帳號仍在", "boss" in fresh.accounts
              and "newbie" in fresh.accounts)

        # ---- CSRF is enforced -------------------------------------------
        status, html = boss.post("/users/newbie/capabilities",
                                 [("csrf", "bogus"), ("cap", "view.faces")])
        check("錯誤的 CSRF 被拒絕", status == 400, f"status={status}")

        # ---- removing one's own account is refused -----------------------
        token = boss.csrf("/users")
        status, html = boss.post("/users/boss/toggle", {"csrf": token})
        check("不能停用自己", "不能停用" in html, html[:300])
        store = acc.AccountStore(accounts_path)
        check("自己仍是啟用狀態", not store.accounts["boss"].disabled)

        # ---- disabling someone else works and blocks their login ---------
        token = boss.csrf("/users")
        status, html = boss.post("/users/newbie/toggle", {"csrf": token})
        store = acc.AccountStore(accounts_path)
        check("可以停用別人", store.accounts["newbie"].disabled, f"status={status}")
        blocked = Client(base)
        # A disabled account must not get in even with the right password.
        store.set_password("newbie", "known-pass-99999", clear_must_change=True)
        status, html = blocked.login("newbie", "known-pass-99999")
        check("停用的帳號無法登入", "登出" not in html, f"status={status}")

        # ---- setting an email --------------------------------------------
        token = boss.csrf("/users")
        status, html = boss.post("/users/newbie/email",
                                 {"email": "newbie@example.com", "csrf": token})
        store = acc.AccountStore(accounts_path)
        check("Email 寫入成功",
              store.accounts["newbie"].email == "newbie@example.com",
              store.accounts["newbie"].email)
        token = boss.csrf("/users")
        status, html = boss.post("/users/newbie/email",
                                 {"email": "not-an-address", "csrf": token})
        store = acc.AccountStore(accounts_path)
        check("不合法 Email 被拒絕",
              store.accounts["newbie"].email == "newbie@example.com",
              store.accounts["newbie"].email)

        # ---- two accounts may not share one address ----------------------
        token = boss.csrf("/users")
        boss.post("/users/boss/email",
                  {"email": "newbie@example.com", "csrf": token})
        store = acc.AccountStore(accounts_path)
        check("重複的 Email 被拒絕",
              store.accounts["boss"].email != "newbie@example.com",
              store.accounts["boss"].email)
        check("原本的 Email 沒有被動到",
              store.accounts["newbie"].email == "newbie@example.com")

        # ---- a changed address is announced -------------------------------
        token = boss.csrf("/users")
        before_n = len(received)
        boss.post("/users/boss/email", {"email": "boss@example.com",
                                        "csrf": token})
        check("改 Email 有通知", len(received) > before_n, f"{len(received)}")
        conn0 = None

        # ---- resetting someone's MFA must tell that person ----------------
        store = acc.AccountStore(accounts_path)
        secret, _codes = store.start_mfa("newbie")
        from lib import totp as _totp
        import time as _time
        _now = _time.time()
        result = _totp.verify(secret, _code_for(secret, _now), at=_now)
        check("自我測試：產生的驗證碼可用", result.ok, result.reason)
        store.confirm_mfa("newbie", result.step)
        check("newbie 的兩步驗證已啟用",
              acc.AccountStore(accounts_path).accounts["newbie"].mfa_active)

        before_n = len(received)
        token = boss.csrf("/users")
        status, html = boss.post("/users/newbie/mfa-reset", {"csrf": token})
        check("重設兩步驗證回 200", status == 200, f"status={status}")
        reset = acc.AccountStore(accounts_path).accounts["newbie"]
        check("秘密已清除", not reset.totp_secret)
        check("備用碼已清除", not reset.backup_code_hashes)
        check("記住的裝置已清除", not reset.devices)
        check("強制兩步驗證已關閉", not reset.mfa_required)
        new_msgs = received[before_n:]
        check("重設兩步驗證有通知", len(new_msgs) > 0, f"{len(received)} messages")
        if new_msgs:
            check("通知對象是帳號本人", "newbie" in new_msgs[0]["title"],
                  new_msgs[0]["title"])
            check("通知內容說明是重設", "重設" in new_msgs[0]["title"],
                  new_msgs[0]["title"])

        # ---- removing someone's account-management right also notifies ----
        token = boss.csrf("/users")
        status, html = boss.post("/users/create",
                                 {"username": "deputy", "role": "admin",
                                  "csrf": token})
        store = acc.AccountStore(accounts_path)
        check("第二位管理者已建立", store.accounts["deputy"].can("accounts.manage"))
        before_n = len(received)
        token = boss.csrf("/users")
        # Grant the caretaker only what a viewer has, taking the keys away.
        fields = [("csrf", token)] + [("cap", c) for c in from_preset("viewer")]
        boss.post("/users/deputy/capabilities", fields)
        store = acc.AccountStore(accounts_path)
        check("副管理員已被降權", not store.accounts["deputy"].can("accounts.manage"))
        check("降權有通知", len(received) > before_n, f"{len(received)}")
        # Now boss is the only manager again, and must stay one.
        token = boss.csrf("/users")
        boss.post("/users/deputy/remove", {"csrf": token})

        # ---- audit trail -------------------------------------------------
        import sqlite3
        conn = sqlite3.connect(os.path.join(tmp, "state", "events.db"))
        conn.row_factory = sqlite3.Row
        rows = [dict(r) for r in conn.execute("SELECT * FROM audit")]
        conn.close()
        actions = [r.get("action") for r in rows]
        for want in ("account_created", "capabilities_changed", "password_reset",
                     "account_toggled", "account_removed"):
            check(f"稽核記錄有 {want}", want in actions, str(actions))
        blob = json.dumps(rows, ensure_ascii=False)
        check("稽核沒有記錄密碼", bool(temp_password) and temp_password not in blob)
        check("稽核沒有記錄 CSRF", token not in blob)
        check("稽核記錄了操作者", any(r.get("actor") == "boss" for r in rows),
              str([r.get("actor") for r in rows]))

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
