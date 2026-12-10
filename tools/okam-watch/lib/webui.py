#!/usr/bin/env python3
"""Local web interface for okam-watch.

Scope, and the decisions behind it
----------------------------------
This serves the gallery (face images), the event timeline, notification-channel
health and the active rules. Those are the four things the operator asked to be
able to see. It is written against the standard library only: the surface
displays biometric data, so every dependency would be another thing to trust,
and `http.server` is small enough to read in one sitting.

Access model
------------
Anyone authenticated may look. Changing anything requires **admin role** *and*
a request that arrived over the LAN. Remote access is expected over Tailscale
(100.64.0.0/10), and "can change the alert rules" is a far more dangerous thing
to expose there than "can see the door log" -- so the settings routes refuse
remote callers outright rather than relying on the role check alone.

The client's address is taken from the socket, never from X-Forwarded-For.
Tailscale does not add one and a header is attacker-controlled; treating it as
truth would let a remote caller claim to be local, which is precisely the
distinction this depends on.

What it deliberately does not do
--------------------------------
No TLS. Tailscale already encrypts the path it is reached over, and a
self-signed certificate on a LAN address trains people to click through
warnings. Anything that does need TLS belongs in front, not in here.

Threat notes
------------
* Directory traversal: media paths are resolved and then checked to be inside
  the captures directory. Checking the string is not enough.
* CSRF: every state-changing POST carries a token tied to the session.
* Login brute force: per-address attempt counter with a lockout.
* Cookie: HttpOnly + SameSite=Lax. Not Secure, because the LAN side is plain
  HTTP on a private address and a Secure cookie would simply never be sent.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import html
import http.cookies
import ipaddress
import json
import json
import mimetypes
import os
import re
import secrets
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .accounts import (AccountError, AccountStore, issue_session, read_session)
from .config import build_engine
from . import otpchannel, qr, totp
from .loginwatch import (LoginWatch, admin_recipients,  # noqa: F401
                         safe_name,
                         build_failure_message,
                         build_security_message,
                         build_success_message, owner_recipients)
from .gallery import Gallery
from .notify import Notifier
from .rules import Window
from .store import EventStore

#: Tailscale hands out addresses from the CGNAT range. A request from here did
#: not come from the LAN.
REMOTE_NETWORK = ipaddress.ip_network("100.64.0.0/10")

#: Upload caps for the enrolment form. Enforced against the body actually
#: received, and also against Content-Length before reading, because a header
#: and a body can disagree and the header is the cheaper one to check.
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_TOTAL_UPLOAD_BYTES = 40 * 1024 * 1024

#: Login attempts per address before a cool-off.
MAX_LOGIN_ATTEMPTS = 8
LOGIN_LOCKOUT_SECONDS = 300


def is_remote(addr: str) -> bool:
    """True when the request did not originate on the local network.

    Written as "prove it is local", not "prove it is Tailscale". The first
    version only tested for the Tailscale range, so a **public** address --
    which is exactly what a caller has if anything is ever port-forwarded --
    fell through as local and would have been allowed to change settings. The
    check that matters is whether the address is private at all; Tailscale is
    then remote because it is a separate network, not because it is special.

    Anything unparseable is remote. Being wrong in that direction costs a
    settings change that has to be made from the LAN; being wrong the other way
    hands the alert rules to whoever found the port.
    """
    try:
        ip = ipaddress.ip_address(addr)
    except ValueError:
        return True
    if ip.is_loopback or ip.is_link_local:
        return False
    if ip in REMOTE_NETWORK:
        return True
    return not ip.is_private


def _esc(value) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def csrf_token(secret: bytes, session: dict) -> str:
    """A token tied to this session, derived rather than stored.

    Derived from the session's own random nonce, so there is no server-side
    table to keep and a token from one session is useless in another. Signing
    it stops a caller inventing a session nonce that happens to match.

    This exists because the module docstring claimed CSRF protection before any
    was implemented. The change-password form is the first state-changing POST
    that carries a session, and it is exactly the kind that matters: a request
    forged from another page would otherwise let someone else's browser set the
    password on this account.
    """
    nonce = str(session.get("n", ""))
    return hmac.new(secret, f"csrf:{nonce}".encode(), hashlib.sha256).hexdigest()


def csrf_ok(secret: bytes, session: dict, supplied: str) -> bool:
    expected = csrf_token(secret, session)
    return bool(supplied) and hmac.compare_digest(supplied, expected)


class LoginThrottle:
    """Per-address attempt counter. In memory: a restart clears it, which is
    acceptable because a restart also drops the sessions being attacked."""

    def __init__(self) -> None:
        self._state: dict[str, tuple[int, float]] = {}
        self._lock = threading.Lock()

    def blocked(self, addr: str) -> int:
        with self._lock:
            record = self._state.get(addr)
            if not record:
                return 0
            count, until = record
            if count >= MAX_LOGIN_ATTEMPTS and until > time.time():
                return int(until - time.time())
            if until <= time.time():
                self._state.pop(addr, None)
            return 0

    def fail(self, addr: str) -> None:
        with self._lock:
            count, _ = self._state.get(addr, (0, 0.0))
            self._state[addr] = (count + 1, time.time() + LOGIN_LOCKOUT_SECONDS)

    def succeed(self, addr: str) -> None:
        with self._lock:
            self._state.pop(addr, None)


class Ctx:
    """Everything the handlers need, resolved once at startup."""

    def __init__(self, config: dict) -> None:
        self.config = config
        paths = config["paths"]
        self.captures = Path(paths["captures"])
        self.gallery_path = Path(paths["gallery"])
        self.store_path = Path(paths["store"])
        accounts_file = (config.get("web") or {}).get("accounts_file") \
            or (self.gallery_path.parent / "accounts.json")
        self.accounts_file = Path(accounts_file)
        self.accounts = AccountStore(self.accounts_file)
        self._accounts_mtime = self._accounts_stamp()
        self.throttle = LoginThrottle()
        #: Login notifications. Counters live in memory: a restart clears them,
        #: which is acceptable because a restart also drops the sessions being
        #: attacked, and because persisting them would mean the file grows
        #: without bound from something an attacker controls the rate of.
        watch_cfg = (config.get("web") or {}).get("login_alerts") or {}
        self.login_watch = LoginWatch(
            threshold=int(watch_cfg.get("threshold", 5)),
            window_seconds=int(watch_cfg.get("window_seconds", 900)))
        self.login_alerts_enabled = bool(watch_cfg.get("enabled", True))
        #: Enrolments started but not yet confirmed, keyed by username. In
        #: memory on purpose: nothing is committed until a working code has
        #: been entered, so a setup abandoned halfway leaves no trace and
        #: cannot lock anyone out.
        self.pending_enrolment: dict[str, tuple[str, list[str]]] = {}
        #: Login codes sent over Telegram or email, for accounts that opted in.
        self.codes = otpchannel.CodeStore()
        self.notifier = Notifier(config.get("notify", {}))
        rules = config.get("rules") or {}
        window = rules.get("forbidden_window", ["23:00", "06:00"])
        self.window = Window(window[0], window[1])
        self.rules = rules
        #: Kept so settings can be written back to the file they came from.
        self.config_path = config.get("_config_path") or ""
        #: Set by serve() when the socket is wrapped in TLS. Cookie flags and
        #: nothing else depend on it: a `Secure` cookie is simply dropped by
        #: the browser over http, which would make login appear to succeed and
        #: then bounce straight back to the login page.
        self.tls = False

    def _accounts_stamp(self) -> float:
        try:
            return self.accounts_file.stat().st_mtime
        except OSError:
            return 0.0

    def fresh_accounts(self) -> AccountStore:
        """The account list, re-read if the file changed underneath us.

        The store used to be loaded once at startup, so `okam-watch user add`
        on a running service appeared to do nothing: the account existed on
        disk, the CLI listed it, and the web process kept answering 401 from
        the copy it read at boot. Reloading on mtime is cheaper than getting
        the operator to remember a restart, and the failure it prevents is
        completely silent.
        """
        stamp = self._accounts_stamp()
        if stamp and stamp != self._accounts_mtime:
            try:
                self.accounts = AccountStore(self.accounts_file)
                self._accounts_mtime = stamp
            except AccountError:
                # A half-written file should not take the interface down. The
                # old copy stays in use until the next request.
                pass
        return self.accounts

    def notify_security(self, title: str, body: str) -> None:
        """Send a security notice, and never let it break the request.

        Called from the login path, where a notification failure -- a Telegram
        outage, a bad token -- must not stop someone signing in. Failures are
        printed rather than raised, so they show up in the journal.
        """
        if not self.login_alerts_enabled:
            return
        try:
            for result in self.notifier.send_immediate(title, body, None):
                if not result.ok and "not configured" not in result.detail:
                    print(f"WARNING: login alert via {result.channel} failed: "
                          f"{result.detail}", file=sys.stderr)
        except Exception as exc:  # noqa: BLE001
            print(f"WARNING: login alert raised {type(exc).__name__}: {exc}",
                  file=sys.stderr)

    def actor_for(self, session: dict) -> "Actor | None":
        """Build the Actor for a session, or None if the account is gone."""
        from .permissions import Actor
        acct = self.fresh_accounts().accounts.get(session.get("u", ""))
        if acct is None or acct.disabled:
            return None
        return Actor(username=acct.username,
                     capabilities=frozenset(acct.capabilities),
                     remote=bool(session.get("_remote")),
                     must_change_password=acct.must_change_password)

    def reload(self) -> None:
        """Re-read the config after a write, so the next page shows the new
        values without a restart."""
        try:
            from lib.config import load_config, resolve_paths
            fresh = resolve_paths(load_config(self.config_path))
            self.config = fresh
            self.notifier = Notifier(fresh.get("notify", {}))
            rules = fresh.get("rules") or {}
            w = rules.get("forbidden_window", ["23:00", "06:00"])
            self.window = Window(w[0], w[1])
            self.rules = rules
        except Exception:  # noqa: BLE001
            pass

    def gallery(self) -> Gallery:
        return Gallery.load(self.gallery_path)


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------
CSS = """
:root { color-scheme: dark; --bg:#12141a; --card:#1b1e26; --fg:#e6e8ee;
        --dim:#9aa1b1; --line:#2a2f3a; --accent:#4fd1c5; --warn:#f6ad55;
        --bad:#fc8181; --ok:#68d391; }
* { box-sizing: border-box; }
body { margin:0; background:var(--bg); color:var(--fg);
       font:15px/1.55 system-ui,-apple-system,"Noto Sans TC",sans-serif; }
header { display:flex; align-items:center; gap:18px; padding:14px 20px;
         border-bottom:1px solid var(--line); background:var(--card);
         position:sticky; top:0; z-index:5; flex-wrap:wrap; }
header h1 { font-size:16px; margin:0; font-weight:600; letter-spacing:.3px; }
header nav a { color:var(--dim); text-decoration:none; margin-right:14px; }
header nav a.on, header nav a:hover { color:var(--accent); }
header .who { margin-left:auto; color:var(--dim); font-size:13px; }
main { padding:22px; max-width:1150px; margin:0 auto; }
h2 { font-size:15px; color:var(--dim); font-weight:600; margin:26px 0 10px;
     text-transform:uppercase; letter-spacing:.8px; }
.card { background:var(--card); border:1px solid var(--line); border-radius:10px;
        padding:16px; margin-bottom:14px; }
.grid { display:grid; gap:14px; grid-template-columns:repeat(auto-fill,minmax(215px,1fr)); }
table { width:100%; border-collapse:collapse; font-size:14px; }
th,td { text-align:left; padding:8px 10px; border-bottom:1px solid var(--line); }
th { color:var(--dim); font-weight:600; font-size:12px; text-transform:uppercase;
     letter-spacing:.5px; }
.pill { display:inline-block; padding:2px 9px; border-radius:999px; font-size:12px;
        border:1px solid var(--line); }
.known{color:var(--ok);border-color:var(--ok)} .unknown{color:var(--warn);border-color:var(--warn)}
.ambiguous{color:var(--accent);border-color:var(--accent)} .missed{color:var(--dim)}
.bad{color:var(--bad);border-color:var(--bad)} .ok{color:var(--ok);border-color:var(--ok)}
.face { width:100%; aspect-ratio:1; object-fit:cover; border-radius:8px;
        background:#000; border:1px solid var(--line); }
.muted { color:var(--dim); font-size:13px; }
.banner { border-left:3px solid var(--warn); background:#241f16; padding:11px 14px;
          border-radius:6px; margin-bottom:16px; font-size:14px; }
.banner.bad { border-color:var(--bad); background:#251618; }
input,select,button { font:inherit; background:#0e1015; color:var(--fg);
        border:1px solid var(--line); border-radius:7px; padding:9px 11px; }
button { cursor:pointer; border-color:var(--accent); color:var(--accent); }
button:hover { background:#16302e; }
label { display:block; margin:12px 0 5px; color:var(--dim); font-size:13px; }
form { margin:0; }
.empty { color:var(--dim); padding:22px; text-align:center; }
"""

NAV = [("/", "事件"), ("/gallery", "名單"), ("/enroll", "新增人員"),
       ("/channels", "通道"), ("/settings", "設定"), ("/audit", "審計"),
       ("/health", "狀態"), ("/mfa", "我的帳號"),
       ("/users", "帳號管理")]


def page(ctx: Ctx, title: str, body: str, *, session: dict | None,
         active: str = "", actor=None) -> bytes:
    # Derive the actor when the caller did not pass one. Passing it explicitly
    # is better -- it avoids a second lookup and makes the dependency visible --
    # but a page rendered without it would show the full navigation, so the
    # fallback exists to make that mistake impossible rather than merely
    # unlikely. Six call sites were already missing it when this was added.
    if actor is None and session is not None and ctx is not None:
        try:
            actor = ctx.actor_for(session)
        except Exception:  # noqa: BLE001
            actor = None

    # A link to a page the account cannot open is worse than no link: it reads
    # as a broken interface rather than as a permission the account lacks.
    visible = set(actor.visible_nav()) if actor is not None else {h for h, _ in NAV}

    def nav_link(href: str, label: str) -> str:
        if href not in visible:
            return ""
        cls = ' class="on"' if href == active else ""
        return f'<a href="{href}"{cls}>{_esc(label)}</a>'

    nav = "".join(nav_link(href, label) for href, label in NAV)
    who = ""
    if session:
        who = (f'<span class="who">{_esc(session["u"])}'
               f'（{_esc(session["r"])}）'
               f' · <a href="/logout">登出</a></span>')
    remote = session and session.get("_remote")
    banner = ""
    if remote:
        banner = ('<div class="banner">你目前從外部網路連線，'
                  '僅能檢視。設定變更需要在家庭網路上操作。</div>')
    doc = f"""<!doctype html>
<html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_esc(title)} · okam-watch</title><style>{CSS}</style></head>
<body><header><h1>okam-watch</h1><nav>{nav}</nav>{who}</header>
<main>{banner}{body}</main></body></html>"""
    return doc.encode("utf-8")


def render_login(error: str = "", *, locked: int = 0, next_url: str = "/") -> bytes:
    if locked:
        notice = (f'<div class="banner bad">嘗試次數過多，請於 {locked} 秒後再試。</div>')
    elif error:
        notice = f'<div class="banner bad">{_esc(error)}</div>'
    else:
        notice = ""
    body = f"""{notice}
<div class="card" style="max-width:360px;margin:8vh auto">
<h2 style="margin-top:0">登入</h2>
<form method="post" action="/login">
<input type="hidden" name="next" value="{_esc(next_url)}">
<label for="u">帳號</label>
<input id="u" name="username" autocomplete="username" autofocus required
       style="width:100%">
<label for="p">密碼</label>
<input id="p" name="password" type="password" autocomplete="current-password"
       required style="width:100%">
<div style="margin-top:18px"><button type="submit">登入</button></div>
</form>
<p class="muted" style="margin-top:16px">還沒有帳號？在伺服器上執行
<code>okam-watch user add &lt;名稱&gt; --admin</code>。</p>
</div>"""
    doc = f"""<!doctype html>
<html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>登入 · okam-watch</title><style>{CSS}</style></head>
<body><main>{body}</main></body></html>"""
    return doc.encode("utf-8")


def render_change_password(session: dict, token: str, *,
                           error: str = "", forced: bool = True) -> bytes:
    notice = f'<div class="banner bad">{_esc(error)}</div>' if error else ""
    if forced:
        notice = ('<div class="banner">這是第一次登入。你手上的密碼是別人'
                  '產生並轉交的，請先換成只有你知道的密碼。</div>') + notice
    body = f"""{notice}
<div class="card" style="max-width:420px;margin:6vh auto">
<h2 style="margin-top:0">設定新密碼</h2>
<form method="post" action="/change-password">
<input type="hidden" name="csrf" value="{_esc(token)}">
<label for="c">目前的密碼</label>
<input id="c" name="current" type="password" autocomplete="current-password"
       required style="width:100%">
<label for="n">新密碼</label>
<input id="n" name="new" type="password" autocomplete="new-password"
       required minlength="10" style="width:100%">
<label for="n2">再輸入一次</label>
<input id="n2" name="confirm" type="password" autocomplete="new-password"
       required style="width:100%">
<p class="muted" style="font-size:12px;margin-top:10px">
至少 10 個字元。建議用一句只有你記得的短語，比複雜的短密碼更難猜。</p>
<div style="margin-top:16px"><button type="submit">變更並繼續</button></div>
</form></div>"""
    doc = f"""<!doctype html>
<html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>設定新密碼 · okam-watch</title><style>{CSS}</style></head>
<body><main>{body}</main></body></html>"""
    return doc.encode("utf-8")


def render_events(ctx: Ctx, session: dict, *, actor=None) -> bytes:
    with EventStore(ctx.store_path) as store:
        events = store.recent(limit=120)
    if not events:
        rows = ('<tr><td colspan="6" class="empty">還沒有事件。<br>'
                '服務偵測到人時，這裡會出現紀錄 —— 以及它會送出的通知內容。</td></tr>')
    else:
        rows = ""
        for e in events:
            identity = e.identity or "unknown"
            who = e.person_name or ("陌生人" if identity == "unknown" else
                                    "未取得影像" if identity == "missed" else "—")
            sim = f"{e.similarity:.3f}" if e.similarity is not None else "—"
            crop = ""
            if e.image_path:
                name = Path(e.image_path).name
                crop = (f'<a href="/media/{urllib.parse.quote(name)}" target="_blank">'
                        f'<img src="/media/{urllib.parse.quote(name)}" '
                        f'style="width:46px;height:46px;object-fit:cover;'
                        f'border-radius:6px" alt=""></a>')
            cls, label = _action_label(e)
            rows += (f'<tr><td>{_esc(e.local_time)}</td>'
                     f'<td>{crop}</td>'
                     f'<td><span class="pill {identity}">{_esc(who)}</span></td>'
                     f'<td>{_esc(sim)}</td>'
                     f'<td><span class="pill {cls}">{_esc(label)}</span></td>'
                     f'<td class="muted">{_esc(e.reason)}</td></tr>')
    body = f"""<h2>最近事件</h2>
<div class="card"><table>
<tr><th>時間</th><th></th><th>判定</th><th>相似度</th><th>通知</th><th>原因</th></tr>
{rows}</table></div>
<p class="muted">最多顯示 120 筆。完整紀錄在 <code>state/events.db</code>，
保存期限依 <code>retention_days</code> 清除。</p>

<h2>通知會長什麼樣</h2>
<div class="card">
<p class="muted" style="margin-top:0">實際送出時的格式。時段取決於判定當下，
所以同一種對象在白天與夜間的標題不同。</p>
<table>
<tr><th>情境</th><th>標題</th><th>內容與附件</th></tr>
<tr><td>夜間陌生人</td><td><code>夜間警報：陌生人</code></td>
<td class="muted">presence during forbidden window {_esc(ctx.window.describe())}<br>
<span style="font-size:12px">＋ 事件照片（<code>notify.include_photo</code> 可關閉）</span></td></tr>
<tr><td>夜間家人</td><td><code>夜間警報：&lt;名字&gt;</code></td>
<td class="muted">presence during forbidden window {_esc(ctx.window.describe())}</td></tr>
<tr><td>日間陌生人</td><td><code>日間警報：陌生人</code></td>
<td class="muted">stranger during allowed hours</td></tr>
<tr><td>有人但無法辨識</td><td><code>日間／夜間警報：陌生人</code></td>
<td class="muted">背對、遮臉或太遠，仍算未知出現</td></tr>
<tr><td>每日摘要 {_esc(str(ctx.rules.get("digest_hour", 8)))}:00</td>
<td><code>[okam-watch] YYYY-MM-DD 摘要：…</code></td>
<td class="muted">陌生人與待複核分組統計、未取得影像清單</td></tr>
</table>
<p class="muted" style="margin-top:12px">同一對象在
<code>cooldown_seconds</code>（{_esc(str(ctx.rules.get("cooldown_seconds", 1800)))} 秒）
內只通知一次，避免同一個人在鏡頭前走動時連續發送。</p></div>"""
    return page(ctx, "事件", body, session=session, active="/")


def _action_label(event) -> tuple[str, str]:
    """(css class, label) for what the rules decided about one event."""
    if event.identity == "missed":
        return "missed", "未取得影像"
    if event.action == "immediate":
        return ("ok", "已發送") if event.notified else ("bad", "應發送·未送出")
    if event.action == "digest":
        return "ambiguous", "併入摘要"
    return "missed", "不通知"


def _sample_grid(ctx: Ctx, person, token: str) -> str:
    """The photos behind one person's templates.

    Every sample is shown, including the ones that currently hold no template.
    A photo that fails the gate is not noise: it is the thing the operator
    needs to see in order to fix it, and hiding it would make "why does this
    person match so badly" unanswerable from the page.
    """
    if not person.samples:
        return ('<div class="muted" style="font-size:12px">'
                '沒有照片。這個人不會匹配到任何人。</div>')

    shots = ""
    for s in person.samples:
        pid = urllib.parse.quote(person.person_id)
        sid = urllib.parse.quote(s.sample_id)
        if s.asset:
            img = (f'<img class="face" style="width:84px;height:84px" '
                   f'src="/media/{urllib.parse.quote(s.asset)}" '
                   f'alt="{_esc(s.source)}" loading="lazy">')
        else:
            # Kept from the older format, whose photos were not stored. Saying
            # "no crop" is the honest label: the template is real and still
            # matches, it just cannot be re-derived or shown.
            img = ('<div class="face empty" style="width:84px;height:84px;'
                   'font-size:11px">無裁切</div>')
        if s.usable:
            badge = '<span class="pill ok" style="font-size:11px">可用</span>'
        else:
            badge = '<span class="pill bad" style="font-size:11px">未使用</span>'
        why = ("<br>".join(_esc(r) for r in s.reasons[:3])
               if s.reasons else "")
        stats = (f'{s.width_px}px' if s.width_px else "—")
        if s.sharpness:
            stats += f' · 清晰 {s.sharpness:.0f}'
        shots += f'''<div style="width:84px">
{img}
<div style="font-size:11px;margin-top:4px">{badge}</div>
<div class="muted" style="font-size:10px;overflow-wrap:anywhere"
     title="{_esc(s.source)}">{_esc(s.source[-18:] or "—")}</div>
<div class="muted" style="font-size:10px">{stats}</div>
{f'<div class="muted" style="font-size:10px;color:var(--bad)">{why}</div>' if why else ""}
<form method="post" action="/gallery/{pid}/photos/{sid}/delete"
      onsubmit="return confirm('刪除這張照片的樣本？\n這個人的其他照片不受影響。')">
<input type="hidden" name="csrf" value="{_esc(token)}">
<button type="submit" style="width:100%;margin-top:4px;padding:2px;
        font-size:11px;border-color:var(--bad);color:var(--bad)">刪除</button>
</form>
<form method="post" action="/gallery/{pid}/photos/{sid}/replace"
      enctype="multipart/form-data" style="margin-top:4px">
<input type="hidden" name="csrf" value="{_esc(token)}">
<input type="file" name="photo" accept="image/*" required
       style="width:100%;font-size:10px">
<button type="submit" style="width:100%;margin-top:3px;padding:2px;
        font-size:11px">換這張</button>
</form>
</div>'''

    usable = len(person.usable_samples)
    return f'''<div style="display:flex;flex-wrap:wrap;gap:10px;margin-top:10px">
{shots}
</div>
<div class="muted" style="font-size:12px;margin-top:8px">
{len(person.samples)} 張照片，其中 {usable} 張產生模板
{f"，{len(person.rejected_samples)} 張未使用" if person.rejected_samples else ""}
</div>'''


def _photo_section(ctx: Ctx, person, token: str) -> str:
    """The photo block for one person: the grid, upload, and retrain."""
    pid = urllib.parse.quote(person.person_id)
    n_nocrop = sum(1 for s in person.samples if not s.asset)
    note = ""
    if n_nocrop:
        note = (f'<div class="muted" style="font-size:11px;margin-top:6px">'
                f'有 {n_nocrop} 張沒有保留裁切（舊格式入庫），重新訓練時會'
                f'原樣保留，不會被丟掉。</div>')
    # Open by default. The stated reason to look at this page is to notice a
    # template that came out wrong, and a photo grid behind a click does not
    # get looked at -- which is the same failure as not having it.
    return f'''<details open style="margin-top:10px">
<summary class="muted" style="font-size:12px;cursor:pointer">照片與重新訓練</summary>
<div style="margin-top:8px">{_sample_grid(ctx, person, token)}{note}
<form method="post" action="/gallery/{pid}/photos/add"
      enctype="multipart/form-data" style="margin-top:10px">
<input type="hidden" name="csrf" value="{_esc(token)}">
<label class="muted" style="font-size:11px">加照片（可多選，每張都會過品質閘門）</label>
<input type="file" name="photo" accept="image/*" multiple required
       style="width:100%;margin-top:4px">
<button type="submit" style="width:100%;margin-top:6px">加入並重新訓練</button>
</form>
<form method="post" action="/gallery/{pid}/retrain" style="margin-top:6px">
<input type="hidden" name="csrf" value="{_esc(token)}">
<button type="submit" style="width:100%"
        title="從保留的裁切重算這個人的全部模板">重新訓練（全部重算）</button>
</form>
</div></details>'''


def render_gallery(ctx: Ctx, session: dict, token: str = "",
                   notice: str = "", error: str = "", actor=None) -> bytes:
    gallery = ctx.gallery()
    # _notice() already exists for exactly this; a second banner mechanism
    # would render the same sentence twice on the page.
    banner = (_notice(error) + _notice(notice) if not error
              else _notice(error).replace('class="banner"', 'class="banner bad"'))
    if not gallery.people:
        body = banner + f"""<h2>名單</h2>
<div class="card"><div class="empty">
名單是空的，因此目前<b>每個人都会被判定為陌生人</b>。<br><br>
<a href="/enroll" style="color:var(--accent)">→ 新增人員</a>
</div></div>"""
        return page(ctx, "名單", body, session=session, active="/gallery", actor=actor)

    cards = ""
    for p in sorted(gallery.people.values(), key=lambda x: x.name):
        withdrawn = bool(p.consent_withdrawn_at)
        crop_dir = ctx.captures.parent / "gallery" / "crops"
        candidate = crop_dir / f"{p.person_id}.jpg"
        # crops/, not gallery/: the file is written to <gallery>/crops/ and
        # _media resolves against <gallery>. Emitting "gallery/" here resolved
        # to <gallery>/gallery/ and every thumbnail on the page was a 404 --
        # which the first version of this test missed by checking that the URL
        # was emitted rather than that it returned an image.
        # Fall back to the first usable sample's crop: a card that says "no
        # thumbnail" while three photos sit directly below it is the interface
        # telling the operator something untrue.
        fallback = next((s for s in p.usable_samples if s.asset), None)
        if candidate.is_file():
            src = f"crops/{candidate.name}"
        elif fallback is not None:
            src = fallback.asset
        else:
            src = ""
        thumb = (f'<img class="face" src="/media/{urllib.parse.quote(src)}" '
                 f'alt="{_esc(p.name)}">'
                 if src else '<div class="face empty">無縮圖</div>')
        state = ('<span class="pill bad">已撤回同意</span>' if withdrawn
                 else '<span class="pill ok">同意有效</span>')
        action = (
            f'''<form method="post" action="/gallery/{_esc(p.person_id)}/restore"
                 style="margin-top:10px">
                 <input type="hidden" name="csrf" value="{_esc(token)}">
                 <button type="submit" style="width:100%">恢復比對</button></form>'''
            if withdrawn else
            f'''<form method="post" action="/gallery/{_esc(p.person_id)}/withdraw"
                 style="margin-top:10px">
                 <input type="hidden" name="csrf" value="{_esc(token)}">
                 <input name="reason" placeholder="撤回原因（選填）" style="width:100%">
                 <button type="submit" style="width:100%;margin-top:6px;
                 border-color:var(--warn);color:var(--warn)">撤回同意</button>
                 </form>''')
        cards += f'''<div class="card">{thumb}
<div style="margin-top:10px;font-weight:600">{_esc(p.name)}</div>
<div class="muted">{_esc(p.person_id)} · {len(p.embeddings)} 個樣本</div>
<div style="margin-top:8px">{state}</div>
<div class="muted" style="margin-top:8px;font-size:12px">
同意：{_esc(p.consent_method or "未記錄")}<br>
範圍：{_esc(p.consent_scope or "未記錄")}<br>
時間：{_esc(p.consented_at or "未記錄")}<br>
可撤回：{"是" if p.consent_revocable else "否"}　見證：{_esc(p.consent_witness or "—")}
{f"<br>撤回於：{_esc(p.consent_withdrawn_at)}" if withdrawn else ""}
</div>
<details style="margin-top:10px">
<summary class="muted" style="font-size:12px;cursor:pointer">編輯同意紀錄</summary>
<form method="post" action="/gallery/{_esc(p.person_id)}/consent"
      style="margin-top:8px">
<input type="hidden" name="csrf" value="{_esc(token)}">
<select name="consent_method" style="width:100%">
{_consent_options(p.consent_method)}
</select>
<input name="consent_scope" value="{_esc(p.consent_scope)}"
       placeholder="同意的範圍" style="width:100%;margin-top:6px">
<input name="consent_witness" value="{_esc(p.consent_witness)}"
       placeholder="見證人" style="width:100%;margin-top:6px">
<input name="consent_document" value="{_esc(p.consent_document)}"
       placeholder="同意書路徑" style="width:100%;margin-top:6px">
<input name="consent_note" value="{_esc(p.consent_note)}"
       placeholder="備註" style="width:100%;margin-top:6px">
<label style="display:flex;gap:8px;align-items:center;margin:8px 0 0">
<input type="checkbox" name="consent_revocable" value="1"
       {"checked" if p.consent_revocable else ""} style="width:auto">
<span class="muted" style="font-size:12px">對方被告知可撤回</span></label>
<button type="submit" style="width:100%;margin-top:8px">儲存同意紀錄</button>
</form></details>
{_photo_section(ctx, p, token)}
{action}</div>'''
    body = f'''{banner}
<h2>名單（{len(gallery.active)} 人可比對{", " + str(len(gallery.people) - len(gallery.active)) + " 人已撤回" if len(gallery.people) != len(gallery.active) else ""}）</h2>
<p class="muted"><a href="/enroll" style="color:var(--accent)">→ 新增人員</a></p>
{banner}
<div class="grid">{cards}</div>
<p class="muted">撤回同意的人<b>不再參與比對</b>，但紀錄保留 ——
「曾經同意、何時撤回」本身才是撤回被履行的證明。
要完全抹除（連同意紀錄一起）請在命令列用
<code>okam-watch gallery --purge &lt;id&gt;</code>。</p>'''
    return page(ctx, "名單", body, session=session, active="/gallery")


def _decode_uploads(parts) -> tuple[list, list[str]]:
    """Turn uploaded parts into (label, image) pairs.

    Every file is decoded, not trusted. A content-type header is a claim by the
    client; `cv2.imdecode` is the check. Without it, a file named .jpg that is
    not an image reaches the face engine and produces a stack trace instead of a
    sentence about the photo.
    """
    import cv2
    import numpy as np

    images, rejected = [], []
    for part in parts:
        if not part.data:
            rejected.append(f"{part.filename or '(unnamed)'}: 檔案是空的")
            continue
        if len(part.data) > MAX_UPLOAD_BYTES:
            rejected.append(f"{part.filename}: 超過 {MAX_UPLOAD_BYTES // 1048576} MB")
            continue
        buffer = np.frombuffer(part.data, dtype=np.uint8)
        image = cv2.imdecode(buffer, cv2.IMREAD_COLOR)
        if image is None:
            rejected.append(f"{part.filename or '(unnamed)'}: 不是可讀的圖片檔")
            continue
        # The client's filename is only ever a label, never a path. It arrives
        # from the network, and '../../etc/x' is a filename a browser will send.
        images.append((f"upload:{Path(part.filename).name or 'photo'}", image))
    return images, rejected


def _thumbnail_for(ctx: Ctx, engine, person, images) -> None:
    """One crop per person, so the gallery page can show a face.

    A list of names with no pictures defeats the point of looking at the page:
    the reason to look is to notice a template that came out blurry.
    """
    if person is None:
        return
    import cv2
    from lib.face import crop_with_margin, upscale_for_display

    dest = ctx.captures.parent / "gallery" / "crops"
    dest.mkdir(parents=True, exist_ok=True)
    for _, image in images:
        faces = [f for f in engine.process(image)
                 if f.quality and f.quality.ok and f.embedding is not None]
        if not faces:
            continue
        best = max(faces, key=lambda f: f.width)
        crop = upscale_for_display(crop_with_margin(image, best.box), 240)
        path = dest / f"{person.person_id}.jpg"
        cv2.imwrite(str(path), crop)
        os.chmod(path, 0o600)
        return


def _cap_label(capability: str) -> str:
    from .permissions import describe
    return describe(capability)


def _consent_options(current: str) -> str:
    labels = [("written", "書面"), ("verbal", "口頭"),
              ("digital", "數位（訊息往來）"), ("guardian", "法定代理人")]
    return "".join(
        f'<option value="{v}"{" selected" if v == current else ""}>{_esc(l)}</option>'
        for v, l in labels)


def render_health(ctx: Ctx, session: dict, *, actor=None) -> bytes:
    rows = ""
    for name, state in ctx.notifier.channel_status():
        ok = "not configured" not in state
        rows += (f'<tr><td>{_esc(name)}</td>'
                 f'<td><span class="pill {"ok" if ok else "bad"}">'
                 f'{"已設定" if ok else "未設定"}</span></td>'
                 f'<td class="muted">{_esc(state)}</td></tr>')
    r = ctx.rules
    body = f"""<h2>通知管道</h2>
<div class="card"><table>
<tr><th>管道</th><th>狀態</th><th>設定</th></tr>{rows}</table>
<p class="muted" style="margin-top:12px">至少要設定一個管道，否則服務只會記錄事件，
不會通知任何人。設定方式：<code>okam-watch setup</code></p></div>

<h2>目前生效的規則</h2>
<div class="card"><table>
<tr><th>項目</th><th>值</th></tr>
<tr><td>全天略過已確認家人</td><td>{_esc(r.get("suppress_known_always", True))}</td></tr>
<tr><td>禁止時段（套用家人略過規則）</td><td>{_esc(ctx.window.describe())}</td></tr>
<tr><td>陌生人白天是否通知</td><td>{_esc(r.get("notify_stranger_in_hours", True))}</td></tr>
<tr><td>已註冊者白天是否通知</td><td>{_esc(r.get("notify_known_in_hours", False))}</td></tr>
<tr><td>辨識門檻</td><td>{_esc(r.get("match_threshold", 0.55))}</td></tr>
<tr><td>低信心帶寬</td><td>{_esc(r.get("low_confidence_band", 0.08))}</td></tr>
<tr><td>同一對象冷卻秒數</td><td>{_esc(r.get("cooldown_seconds", 1800))}</td></tr>
</table>
<p class="muted" style="margin-top:12px">未知的畫面（沒偵測到臉）不會產生事件。
有人但無法辨識（背對、遮臉、太遠）仍算未知出現，適用陌生人規則。</p></div>

<h2>登入安全</h2>
<div class="card">{_login_security_html(ctx, actor)}</div>"""
    return page(ctx, "通道與規則", body, session=session, active="/health",
                actor=actor)


def _login_security_html(ctx: Ctx, actor) -> str:
    """Recent failed-login counters.

    Shown with the same care as the notification body: the keys are values
    somebody typed into the username box, so they go through `_esc` on the way
    into HTML. `safe_name` deliberately does not escape -- it produces plain
    text for plain-text channels -- so this is the point where that contract is
    honoured, and the contract exists precisely so the two are not confused.
    """
    from .loginwatch import safe_name
    snap = ctx.login_watch.snapshot()
    lines = [
        f'<p class="muted" style="margin-top:0">連續失敗 {snap["threshold"]} 次'
        f'會發一次通知；同一來源或帳號在 {snap["window_seconds"] // 60} 分鐘內'
        f'只通知一次。成功登入會清除計數。</p>'
    ]
    if not snap["by_address"] and not snap["by_username"]:
        lines.append('<p class="muted">目前沒有累積中的失敗嘗試。</p>')
        return "".join(lines)

    for title, table in (("來源位址", snap["by_address"]),
                         ("帳號", snap["by_username"])):
        if not table:
            continue
        rows = "".join(
            f'<tr><td>{_esc(safe_name(key))}</td><td>{v["count"]}</td>'
            f'<td class="muted">{v["seconds_ago"]} 秒前</td></tr>'
            for key, v in table.items())
        lines.append(f'<h3 style="font-size:13px;color:var(--dim)">{title}</h3>'
                     f'<table><tr><th>對象</th><th>次數</th><th>最近</th></tr>'
                     f'{rows}</table>')
    return "".join(lines)


# ---------------------------------------------------------------------------
# Request handling
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# Write-capable pages
#
# Everything below changes something. Three rules apply to all of it, and they
# are enforced in _write_guard() rather than repeated per handler:
#
#   * a valid session,
#   * the admin role,
#   * a request that arrived over the LAN.
#
# The last one is not redundant with the role. Tailscale reaches this service
# from anywhere, and "can rewrite the alert rules" is a much worse thing to
# leave reachable from a lost phone than "can see the door log".
# ---------------------------------------------------------------------------
def _field(label: str, name: str, value="", *, type_="text", hint="",
           attrs="") -> str:
    hint_html = f'<p class="muted" style="font-size:12px;margin:4px 0 0">{hint}</p>' if hint else ""
    return (f'<label for="{_esc(name)}">{_esc(label)}</label>'
            f'<input id="{_esc(name)}" name="{_esc(name)}" type="{_esc(type_)}" '
            f'value="{_esc(value)}" {attrs} style="width:100%">{hint_html}')


def _check(label: str, name: str, on: bool, hint: str = "") -> str:
    hint_html = f'<p class="muted" style="font-size:12px;margin:4px 0 0">{hint}</p>' if hint else ""
    return (f'<label style="display:flex;gap:9px;align-items:center;margin:14px 0 0">'
            f'<input type="checkbox" name="{_esc(name)}" value="1" '
            f'{"checked" if on else ""} style="width:auto">'
            f'<span>{_esc(label)}</span></label>{hint_html}')


def _notice(notice: str, warnings: list[str] | None = None) -> str:
    out = ""
    if notice:
        out += f'<div class="banner">{_esc(notice)}</div>'
    for w in (warnings or []):
        out += f'<div class="banner">{_esc(w)}</div>'
    return out


def render_settings(ctx: Ctx, session: dict, token: str, *,
                    notice: str = "", warnings: list[str] | None = None,
                    error: str = "") -> bytes:
    cfg = ctx.config
    r = cfg.get("rules") or {}
    c = cfg.get("cloud") or {}
    n = cfg.get("notify") or {}
    window = r.get("forbidden_window", ["23:00", "06:00"])
    err = f'<div class="banner bad">{_esc(error)}</div>' if error else ""

    body = f"""{err}{_notice(notice, warnings)}
<h2>告警規則</h2>
<form method="post" action="/settings">
<input type="hidden" name="csrf" value="{_esc(token)}">
<div class="card">
{_check("全天略過已確認家人", "suppress_known_always",
        r.get("suppress_known_always", True),
        "已確認為名單人員時，白天及夜間都不通知。需先加入你與家人的人臉樣本；無法確認身分時仍依告警規則處理。")}
{_field("禁止時段（套用家人略過規則）", "forbidden_window",
        f"{window[0]}-{window[1]}",
        hint="跨午夜可寫成 23:00-06:00。已開啟全天略過的家人仍不通知。")}
{_field("辨識門檻", "match_threshold", r.get("match_threshold", 0.55),
        hint="0.30–0.95。實測：命中 0.94–0.97、冒名 0.06–0.13，所以 0.55–0.90 之間都安全。調高會漏認自己人，調低會誤認陌生人。")}
{_field("低信心帶寬", "low_confidence_band", r.get("low_confidence_band", 0.08),
        hint="門檻加上這個值以內視為「身分不明」，仍立即通知，避免漏掉陌生人。")}
{_field("同一對象冷卻秒數", "cooldown_seconds", r.get("cooldown_seconds", 1800),
        hint="同一個人在這段時間內只通知一次。1800 = 30 分鐘。")}
{_check("白天陌生人也立即通知", "notify_stranger_in_hours",
        r.get("notify_stranger_in_hours", True),
        "關閉的話白天陌生人只進每日摘要。名單越空、通知越多。")}
{_check("白天名單人員也通知", "notify_known_in_hours",
        r.get("notify_known_in_hours", False),
        "僅在關閉「全天略過已確認家人」時生效。")}
</div>

<h2>服務節奏</h2>
<div class="card">
{_field("雲端輪詢間隔（秒）", "poll_seconds", cfg.get("poll_seconds", 15),
        hint="只查雲端事件日誌，不碰相機。15 秒是合理的。")}
{_field("每日摘要時間（0–23）", "digest_hour", cfg.get("digest_hour", 8))}
{_field("事件保存天數", "retention_days", cfg.get("retention_days", 14),
        hint="超過就從資料庫與磁碟刪除。")}
{_field("連續失敗幾次才發失聯通知", "unreachable_after_failures",
        cfg.get("unreachable_after_failures", 3),
        hint="之後每天最多一則，直到恢復。")}
</div>

<h2>雲端觸發</h2>
<div class="card">
{_check("啟用雲端事件觸發", "cloud_enabled", c.get("enabled", True),
        "關閉後每一輪都會喚醒相機。相機是電池供電且連續使用後會拒絕連線，關掉會很快耗光它。")}
{_field("取像時限（秒）", "cloud_freshness_seconds", c.get("freshness_seconds", 120),
        hint="事件超過這個秒數就無法補拍（相機只能拍現在），會被記錄成「未取得影像」。")}
{_field("雲端失敗幾次後改回直接輪詢相機", "cloud_fallback_after",
        c.get("cloud_fallback_after", 3))}
</div>

<h2>通知</h2>
<div class="card">
{_check("通知附上事件照片", "include_photo", n.get("include_photo", True),
        "照片是一張臉，而每個通道都是第三方。關掉仍會收到警報，只是沒有影像。")}
</div>

<div style="margin-top:20px;display:flex;gap:12px;align-items:center">
<button type="submit">儲存設定</button>
<span class="muted" style="font-size:12px">變更會寫入 config.json（先備份）。
監控服務會自動重載，不需要重啟。</span>
</div>
</form>"""
    return page(ctx, "設定", body, session=session, active="/settings")


def render_channels(ctx: Ctx, session: dict, token: str, *,
                    notice: str = "", error: str = "") -> bytes:
    """Channel configuration, with credentials that can be set but not read."""
    n = ctx.config.get("notify") or {}
    ntfy = n.get("ntfy") or {}
    tg = n.get("telegram") or {}
    em = n.get("email") or {}

    def state(value, label="已設定"):
        return (f'<span class="pill ok">{label}</span>' if value
                else '<span class="pill bad">未設定</span>')

    to_value = em.get("to") or []
    if isinstance(to_value, list):
        to_value = ", ".join(to_value)
    err = f'<div class="banner bad">{_esc(error)}</div>' if error else ""

    body = f"""{err}{_notice(notice)}
<p class="muted">憑證欄位是<b>只寫不讀</b>：可以設定或更換，但永遠不會顯示出來。
已設定的欄位留空表示保留原值。</p>

<h2>ntfy</h2>
<form method="post" action="/channels">
<input type="hidden" name="csrf" value="{_esc(token)}">
<div class="card">
<p style="margin-top:0">狀態：{state(ntfy.get("topic"))}</p>
{_field("伺服器", "ntfy_server", ntfy.get("server", "https://ntfy.sh"))}
{_field("Topic", "ntfy_topic", "", type_="password",
        hint="留空保留原值；填一個減號 - 可清除。ntfy.sh 的 topic 名稱就是唯一的保護 —— 訊息裡有臉部影像，請用隨機長字串。")}
</div>

<h2>Telegram</h2>
<div class="card">
<p style="margin-top:0">狀態：{state(tg.get("token") and tg.get("chat_id"))}</p>
{_field("Bot token", "telegram_token", "", type_="password",
        hint="留空保留原值；- 可清除。若 token 曾出現在任何對話或截圖中，用 @BotFather 的 /revoke 換掉。")}
{_field("Chat ID", "telegram_chat_id", tg.get("chat_id", ""),
        hint="先對 bot 傳一句話，再按下面的「測試」—— 找不到 chat_id 時測試會說明原因。")}
</div>

<h2>Email（SMTP）</h2>
<div class="card">
<p style="margin-top:0">狀態：{state(em.get("smtp_host") and to_value)}</p>
{_field("SMTP 主機", "email_smtp_host", em.get("smtp_host", ""))}
{_field("連接埠", "email_smtp_port", em.get("smtp_port", 587))}
{_field("加密", "email_smtp_security", em.get("smtp_security", "starttls"),
        hint="starttls（預設）／ssl（隱式 TLS，通常是 465）／none。選 none 必須明示 —— 伺服器沒提供 STARTTLS 時，客戶端不會把密碼用明文送出去。")}
{_field("帳號", "email_user", em.get("user", ""))}
{_field("密碼", "email_password", "", type_="password",
        hint="留空保留原值；- 可清除。")}
{_field("寄件者", "email_from", em.get("from", ""))}
{_field("收件者", "email_to", to_value, hint="多個用逗號分隔。")}
</div>

<div style="margin-top:20px;display:flex;gap:12px;flex-wrap:wrap">
<button type="submit">儲存通道設定</button>
<span class="muted" style="font-size:12px">儲存後會自動測試每個已設定的通道，
並把結果記進審計紀錄。</span>
</div>
</form>

<h2>目前狀態</h2>
<div class="card"><table>
<tr><th>通道</th><th>狀態</th><th>設定</th></tr>
""" + "".join(
        f'<tr><td>{_esc(name)}</td>'
        f'<td><span class="pill {"ok" if "not configured" not in st else "bad"}">'
        f'{"已設定" if "not configured" not in st else "未設定"}</span></td>'
        f'<td class="muted">{_esc(st)}</td></tr>'
        for name, st in ctx.notifier.channel_status()) + """
</table></div>"""
    return page(ctx, "通道", body, session=session, active="/channels")


def render_audit(ctx: Ctx, session: dict, *, actor=None) -> bytes:
    """Who changed what. Admin-only: it names people and their actions."""
    from lib.audit import AuditLog
    try:
        with AuditLog(ctx.store_path) as log:
            entries = log.recent(limit=200)
    except Exception:  # noqa: BLE001
        entries = []
    if not entries:
        rows = ('<tr><td colspan="5" class="empty">還沒有任何變更紀錄。'
                '設定、通道、名單的每一次改動都會記在這裡。</td></tr>')
    else:
        rows = ""
        for e in entries:
            before = after = ""
            if e.before or e.after:
                before = (f'<details><summary class="muted" style="font-size:12px">'
                          f'變更內容</summary><pre style="font-size:12px;'
                          f'white-space:pre-wrap">{_esc(e.before)}\n→\n'
                          f'{_esc(e.after)}</pre></details>')
            rows += (f'<tr><td>{_esc(e.local_time)}</td><td>{_esc(e.actor)}</td>'
                     f'<td><span class="pill">{_esc(e.action)}</span></td>'
                     f'<td>{_esc(e.target)}</td>'
                     f'<td class="muted">{_esc(e.detail)}{before}</td></tr>')
    body = f"""<h2>審計紀錄</h2>
<div class="card"><table>
<tr><th>時間</th><th>操作者</th><th>類別</th><th>對象</th><th>內容</th></tr>
{rows}</table></div>
<p class="muted">機密值（token、密碼、topic、相機 ID）永遠不會寫進這裡 ——
只會記錄「已設定／已清除」。日誌與事件資料庫共用同一個檔案，
所以備份與保存期限的處理方式一致。</p>"""
    return page(ctx, "審計", body, session=session, active="/audit")


def render_enroll(ctx: Ctx, session: dict, token: str, *,
                  notice: str = "", error: str = "", rejected=None) -> bytes:
    err = f'<div class="banner bad">{_esc(error)}</div>' if error else ""
    rejected_html = ""
    if rejected:
        items = "".join(f'<li>{_esc(r)}</li>' for r in rejected)
        rejected_html = (f'<div class="banner">有樣本未通過品質閘門，'
                         f'已排除：<ul style="margin:6px 0 0">{items}</ul></div>')
    body = f"""{err}{_esc(notice) and f'<div class="banner">{_esc(notice)}</div>'}
{rejected_html}
<form method="post" action="/enroll" enctype="multipart/form-data">
<input type="hidden" name="csrf" value="{_esc(token)}">
<div class="card">
<h2 style="margin-top:0">新增人員</h2>
{_field("姓名", "person_name", "", attrs="required")}
{_field("識別碼（留空自動產生）", "person_id", "")}
</div>

<div class="card">
<h2 style="margin-top:0">照片</h2>
<p class="muted" style="margin-top:0">可以一次選多張。每一張都會經過與即時偵測
<b>完全相同</b>的品質閘門 —— 用沙龍照入庫、再用 50 像素的走廊裁切比對，
是在比對兩個不同的分布，這也是自製名單最常失敗的地方。</p>
<input type="file" name="photos" accept="image/*" multiple required
       style="width:100%;padding:10px">
<p class="muted" style="font-size:12px;margin-top:8px">
多個角度最好。同一個鏡頭拍的效果優於其他來源，因為角度、光照與鏡頭畸變一致。</p>
</div>

<div class="card">
<h2 style="margin-top:0">同意紀錄</h2>
<p class="muted" style="margin-top:0">這是持有生物特徵範本的法律依據，必填。
<b>「同意被拍攝」不等於「同意被建立臉部範本」</b> —— 兩者是不同的授權。</p>
<label for="consent_method">方式</label>
<select id="consent_method" name="consent_method" style="width:100%">
<option value="written">書面</option>
<option value="verbal">口頭</option>
<option value="digital">數位（訊息往來）</option>
<option value="guardian">法定代理人</option>
</select>
{_field("同意的範圍（用對方的說法）", "consent_scope", "",
        attrs='required placeholder="例如：臉部辨識用於門口監控"')}
{_field("見證人（選填）", "consent_witness", "")}
{_field("同意書掃描檔路徑（選填）", "consent_document", "")}
{_field("備註（選填）", "consent_note", "")}
{_check("對方被告知可以隨時撤回", "consent_revocable", True,
        "沒有告知可撤回的同意，在這個用途上不算同意。")}
</div>

<div style="margin-top:18px"><button type="submit">入庫</button></div>
</form>"""
    return page(ctx, "新增人員", body, session=session, active="/enroll")


#: Name of the cookie that remembers a browser past the second factor.
DEVICE_COOKIE = "okam_device"


def render_mfa_verify(session: dict, token: str, *, error: str = "",
                      methods: list[str] | None = None,
                      remaining: int = 0,
                      next_url: str = "/",
                      send_wait: int = 0,
                      sent_to: str = "",
                      notice: str = "") -> bytes:
    methods = methods or ["totp"]
    err = f'<div class="banner bad">{_esc(error)}</div>' if error else ""
    note = f'<div class="banner">{_esc(notice)}</div>' if notice else ""

    options = ""
    if "backup" in methods:
        options += (f'<p class="muted" style="font-size:12px;margin-top:12px">'
                    f'還有 {remaining} 組備用碼。手機不在身邊時可以用一組，'
                    f'用過就失效。</p>')

    # Codes by Telegram or email. Offered after TOTP in the page, and labelled
    # with what they are: the code travels over the same channel as the
    # alerts, so it is a weaker factor and saying so is the point.
    sendable = [c for c in methods if c in otpchannel.CHANNELS]
    if sendable:
        buttons = " ".join(
            f'<button type="submit" name="channel" value="{_esc(c)}"'
            f'{" disabled" if send_wait else ""}>'
            f'{"寄到 Telegram" if c == "telegram" else "寄到 Email"}</button>'
            for c in sendable)
        wait_note = (f'<p class="muted" style="font-size:12px">{send_wait} 秒後'
                     f'可以再寄一次。</p>' if send_wait else "")
        options += f'''<hr style="border-color:var(--line);margin:18px 0">
<p class="muted" style="font-size:12px;margin-top:0">
驗證器不在身邊時，可以把一次性驗證碼寄到已設定的通道。
<b>這比 App 弱</b>：驗證碼經過的通道和警報相同，能讀警報的人就能讀到它。</p>
<form method="post" action="/mfa/send-code">
<input type="hidden" name="csrf" value="{_esc(token)}">
<div style="display:flex;gap:8px;flex-wrap:wrap">{buttons}</div></form>
{wait_note}'''
    body = f"""{err}
<div class="card" style="max-width:420px;margin:8vh auto">
<h2 style="margin-top:0">兩步驗證</h2>
<p class="muted" style="margin-top:0">請輸入驗證器 App 目前顯示的 6 位數。</p>
<form method="post" action="/mfa/verify">
<input type="hidden" name="csrf" value="{_esc(token)}">
<input type="hidden" name="next" value="{_esc(next_url)}">
<label for="code">驗證碼</label>
<input id="code" name="code" inputmode="numeric" autocomplete="one-time-code"
       autofocus required maxlength="16"
       style="width:100%;font-size:22px;letter-spacing:4px;text-align:center">
<div style="margin-top:16px">
<button type="submit" style="width:100%">驗證</button></div>
<label style="display:flex;gap:9px;align-items:center;margin-top:16px">
<input type="checkbox" name="remember" value="1" style="width:auto">
<span class="muted" style="font-size:13px">記住這台裝置 30 天</span></label>
</form>
{options}
<p class="muted" style="font-size:12px;margin-top:16px">
<a href="/logout" style="color:var(--dim)">取消並登出</a></p>
</div>"""
    doc = f"""<!doctype html>
<html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>兩步驗證 · okam-watch</title><style>{CSS}</style></head>
<body><main>{note}{body}</main></body></html>"""
    return doc.encode("utf-8")


def render_mfa_setup(ctx: Ctx, session: dict, token: str, *, secret: str,
                     codes: list[str], account: str, error: str = "",
                     notice: str = "") -> bytes:
    """The enrolment page: QR, manual secret, and the backup codes.

    The QR is inline SVG, not an image request: an enrolment page opened by a
    phone that is not on this network still renders.
    """
    uri = totp.provisioning_uri(secret, account)
    svg = qr.to_svg(uri)
    grouped = " ".join(secret[i:i + 4] for i in range(0, len(secret), 4))
    code_items = "".join(f"<li><code>{_esc(c)}</code></li>" for c in codes)
    err = f'<div class="banner bad">{_esc(error)}</div>' if error else ""
    note = f'<div class="banner">{_esc(notice)}</div>' if notice else ""
    body = f"""{err}{note}
<h2>設定兩步驗證</h2>
<div class="card" style="text-align:center">
<p class="muted" style="margin-top:0">用驗證器 App 掃描這個 QR，
或手動輸入下方的密鑰。</p>
<div style="background:#fff;display:inline-block;padding:8px;border-radius:8px">
{svg}</div>
<p class="muted" style="font-size:12px;margin-top:14px">無法掃描時手動輸入：</p>
<p><code style="font-size:15px;letter-spacing:1px">{_esc(grouped)}</code></p>
</div>

<form method="post" action="/mfa/confirm">
<input type="hidden" name="csrf" value="{_esc(token)}">
<div class="card">
<h2 style="margin-top:0">確認</h2>
<p class="muted" style="margin-top:0">輸入 App 顯示的 6 位數，確認設定成功。
沒確認之前，兩步驗證不會生效。</p>
<label for="code">驗證碼</label>
<input id="code" name="code" inputmode="numeric" autocomplete="one-time-code"
       required maxlength="6" autofocus
       style="width:100%;font-size:22px;letter-spacing:4px;text-align:center">
<div style="margin-top:16px"><button type="submit">確認並啟用</button></div>
</div></form>

<div class="card">
<h2 style="margin-top:0">備用碼</h2>
<p class="muted" style="margin-top:0">手機遺失時用這些碼登入，每組只能用一次。
<b>這是最後一次顯示</b>，請現在抄下來或印出來，不要存在這台裝置上。</p>
<ul style="columns:2;font-size:15px;line-height:1.9">{code_items}</ul>
</div>"""
    return page(ctx, "設定兩步驗證", body, session=session, active="/mfa")


def render_account(ctx: Ctx, session: dict, token: str, *, account,
                   notice: str = "", error: str = "") -> bytes:
    """Per-account security settings: MFA state and remembered devices."""
    err = f'<div class="banner bad">{_esc(error)}</div>' if error else ""
    note = f'<div class="banner">{_esc(notice)}</div>' if notice else ""

    if account.mfa_active:
        state = ('<span class="pill ok">已啟用</span>'
                 if account.needs_mfa else
                 '<span class="pill ambiguous">已設定但未強制</span>')
    else:
        state = '<span class="pill bad">未啟用</span>'

    devices = ""
    for d in account.devices:
        label = _esc(safe_name(d.get("label"), "(未知)"))
        seen = _esc(str(d.get("last_seen_at") or d.get("created_at") or "")[:19])
        expire = totp.expiry_text(float(d.get("expires_at", 0)))
        expired = float(d.get("expires_at", 0)) < __import__("time").time()
        devices += (f'<tr><td>{label}</td><td class="muted">{seen}</td>'
                    f'<td class="muted">{expire}'
                    f'{"（已過期）" if expired else ""}</td>'
                    f'<td><form method="post" action="/mfa/forget">'
                    f'<input type="hidden" name="csrf" value="{_esc(token)}">'
                    f'<input type="hidden" name="token" '
                    f'value="{_esc(d.get("token_hash",""))}">'
                    f'<button type="submit">移除</button></form></td></tr>')
    if not devices:
        devices = ('<tr><td colspan="4" class="empty">'
                   '沒有記住的裝置。每次登入都會要求驗證碼。</td></tr>')

    actions = (f'''<form method="post" action="/mfa/disable" style="margin-top:12px">
<input type="hidden" name="csrf" value="{_esc(token)}">
<label for="pw">輸入密碼以停用</label>
<input id="pw" name="password" type="password" required style="width:100%">
<button type="submit" style="margin-top:8px;border-color:var(--warn);
color:var(--warn)">停用兩步驗證</button></form>'''
               if account.mfa_active else
               f'''<form method="post" action="/mfa/start">
<input type="hidden" name="csrf" value="{_esc(token)}">
<button type="submit">設定兩步驗證</button></form>''')

    body = f"""{err}{note}
<h2>我的帳號</h2>
<div class="card">
<table>
<tr><th>項目</th><th>狀態</th></tr>
<tr><td>帳號</td><td>{_esc(account.username)}</td></tr>
<tr><td>角色</td><td>{_esc(account.role)}（{len(account.capabilities)} 項能力）</td></tr>
<tr><td>兩步驗證</td><td>{state}</td></tr>
<tr><td>備用碼</td><td>{account.unused_backup_codes} 組未使用</td></tr>
<tr><td>Email</td><td>{_esc(account.email) or '<span class="muted">未設定</span>'}</td></tr>
</table>
{actions}

<form method="post" action="/mfa/email" style="margin-top:18px;
      border-top:1px solid var(--line);padding-top:14px">
<input type="hidden" name="csrf" value="{_esc(token)}">
<label for="em">Email 位址</label>
<input id="em" name="email" type="email" value="{_esc(account.email)}"
       placeholder="you@example.com" style="width:100%">
<p class="muted" style="font-size:12px;margin-top:6px">
只在「把驗證碼寄到 Email」時使用，不會用於其他通知。
留空則不提供這個選項。**每個帳號各自的位址** —— 別人的驗證碼不該寄到你的信箱。</p>
<button type="submit" style="margin-top:8px">儲存 Email</button>
</form>
</div>

<h2>記住的裝置</h2>
<div class="card"><table>
<tr><th>裝置</th><th>最近使用</th><th>到期</th><th></th></tr>
{devices}</table>
<p class="muted" style="margin-top:12px">記住的裝置可以跳過驗證碼，
所以手機借人或遺失時，請把這裡清掉。
<a href="/mfa/sessions" style="color:var(--accent)">管理登入中的工作階段</a></p>
</div>"""
    return page(ctx, "我的帳號", body, session=session, active="/mfa")


def render_sessions(ctx: Ctx, session: dict, token: str) -> bytes:
    """Under construction, and honest about it."""
    body = """<h2>登入中的工作階段</h2>
<div class="card">
<p style="margin-top:0">工作階段用的是簽章式 cookie，沒有伺服器端的清單，
所以這裡無法列出或逐一撤銷。</p>
<p class="muted">目前能做的：</p>
<ul class="muted">
<li>移除記住的裝置，讓那個瀏覽器下次登入要重新驗證</li>
<li>更改密碼 —— 現有的工作階段會在下一次請求時失效，因為密碼變更會
    重新讀取帳號資料</li>
</ul>
<p class="muted" style="margin-top:12px">要一次登出所有裝置，更改密碼最快。</p>
</div>"""
    return page(ctx, "工作階段", body, session=session, active="/mfa")


def render_users(ctx: Ctx, session: dict, token: str, *, accounts: dict,
                 notice: str = "", error: str = "",
                 generated: tuple[str, str] | None = None) -> bytes:
    """The account list and every action on it.

    Reachable only with `accounts.manage`, and only from the LAN -- the write
    guard enforces both. That is deliberate: this page can hand someone every
    other capability, so it is the one page where a mistake is not contained.
    """
    from .permissions import CAPABILITIES

    err = f'<div class="banner bad">{_esc(error)}</div>' if error else ""
    note = f'<div class="banner">{_esc(notice)}</div>' if notice else ""

    # A generated password is shown once, in a banner, and never stored in a
    # form field where a refresh would resubmit it.
    generated_html = ""
    if generated:
        who, password = generated
        generated_html = (
            f'<div class="banner"><b>{_esc(who)} 的暫時密碼</b><br>'
            f'<code style="font-size:16px">{_esc(password)}</code><br>'
            f'只顯示這一次。對方第一次登入時必須更改。</div>')

    cards = ""
    for name in sorted(accounts):
        a = accounts[name]
        is_self = name == session.get("u")
        pills = []
        if a.disabled:
            pills.append('<span class="pill bad">已停用</span>')
        if a.needs_mfa:
            pills.append('<span class="pill ok">兩步驗證</span>')
        elif a.mfa_active:
            pills.append('<span class="pill ambiguous">兩步驗證（未強制）</span>')
        if a.must_change_password:
            pills.append('<span class="pill ambiguous">需改密碼</span>')
        if "accounts.manage" in a.capabilities:
            pills.append('<span class="pill ok">可管理帳號</span>')

        checks = "".join(
            f'<label style="display:flex;gap:7px;align-items:center;'
            f'font-size:13px;margin:3px 0">'
            f'<input type="checkbox" name="cap" value="{_esc(c)}"'
            f'{" checked" if c in a.capabilities else ""} style="width:auto">'
            f'<span>{_esc(CAPABILITIES[c])}</span></label>'
            for c in CAPABILITIES)

        cards += f'''<div class="card">
<div style="display:flex;align-items:baseline;gap:10px;flex-wrap:wrap">
<b style="font-size:16px">{_esc(a.username)}</b>
<span class="muted">{_esc(a.display_name or "")}</span>
{"<span class=\"pill ambiguous\">這是你自己</span>" if is_self else ""}
</div>
<div style="margin-top:8px">{' '.join(pills)}</div>
<table style="margin-top:10px">
<tr><td class="muted">角色</td><td>{_esc(a.role)}（{len(a.capabilities)} 項）</td></tr>
<tr><td class="muted">Email</td><td>{_esc(a.email) or "—"}</td></tr>
<tr><td class="muted">備用碼</td><td>{a.unused_backup_codes} 組</td></tr>
<tr><td class="muted">記住的裝置</td><td>{len(a.devices)} 台</td></tr>
<tr><td class="muted">最後登入</td><td>{_esc(a.last_login or "從未")}</td></tr>
</table>

<details style="margin-top:12px">
<summary class="muted" style="cursor:pointer;font-size:13px">權限</summary>
<form method="post" action="/users/{_esc(a.username)}/capabilities"
      style="margin-top:8px">
<input type="hidden" name="csrf" value="{_esc(token)}">
{checks}
<button type="submit" style="margin-top:10px">儲存權限</button>
</form></details>

<details style="margin-top:8px">
<summary class="muted" style="cursor:pointer;font-size:13px">重設密碼</summary>
<form method="post" action="/users/{_esc(a.username)}/password"
      style="margin-top:8px;display:flex;gap:8px;flex-wrap:wrap">
<input type="hidden" name="csrf" value="{_esc(token)}">
<input name="password" type="text" placeholder="留空則自動產生"
       style="flex:1;min-width:180px">
<button type="submit">重設</button>
</form>
<p class="muted" style="font-size:12px;margin-top:5px">
對方下次登入時必須更改。</p></details>

<details style="margin-top:8px">
<summary class="muted" style="cursor:pointer;font-size:13px">其他操作</summary>
<div style="margin-top:8px;display:flex;gap:8px;flex-wrap:wrap">
<form method="post" action="/users/{_esc(a.username)}/email">
<input type="hidden" name="csrf" value="{_esc(token)}">
<input name="email" type="email" value="{_esc(a.email)}" placeholder="Email"
       style="min-width:200px">
<button type="submit">設定 Email</button></form>

<form method="post" action="/users/{_esc(a.username)}/mfa-reset"
      onsubmit="return confirm('重設 {_esc(a.username)} 的兩步驗證？\n這會移除他的 TOTP 與所有備用碼，對方將只憑密碼登入，直到重新設定。')">
<input type="hidden" name="csrf" value="{_esc(token)}">
<button type="submit">重設兩步驗證</button></form>

<form method="post" action="/users/{_esc(a.username)}/toggle">
<input type="hidden" name="csrf" value="{_esc(token)}">
<button type="submit">{'啟用' if a.disabled else '停用'}</button></form>

<form method="post" action="/users/{_esc(a.username)}/remove"
      onsubmit="return confirm('永久移除 {_esc(a.username)}？')">
<input type="hidden" name="csrf" value="{_esc(token)}">
<button type="submit" style="border-color:var(--bad);color:var(--bad)">移除</button>
</form>
</div></details>
</div>'''

    body = f"""{err}{note}{generated_html}
<h2>帳號（{len(accounts)}）</h2>
<div class="card">
<h3 style="margin-top:0;font-size:14px">新增帳號</h3>
<form method="post" action="/users/create"
      style="display:flex;gap:8px;flex-wrap:wrap;align-items:flex-end">
<input type="hidden" name="csrf" value="{_esc(token)}">
<div style="flex:1;min-width:150px">
<label for="nu">帳號名稱</label>
<input id="nu" name="username" required pattern="[A-Za-z0-9_-]+"
       style="width:100%"></div>
<div style="flex:1;min-width:150px">
<label for="nd">顯示名稱（選填）</label>
<input id="nd" name="display_name" style="width:100%"></div>
<div style="flex:1;min-width:150px">
<label for="nr">角色預設</label>
<select id="nr" name="role" style="width:100%">
<option value="viewer">viewer — 只能看</option>
<option value="auditor">auditor — 只能看，且看不到臉</option>
<option value="operator">operator — 可看可入庫</option>
<option value="admin">admin — 全部</option>
</select></div>
<button type="submit">建立（自動產生密碼）</button>
</form>
<p class="muted" style="font-size:12px;margin-top:8px">
新帳號會拿到一組隨機密碼，第一次登入時必須更改。</p>
</div>
<div class="grid" style="grid-template-columns:1fr">{cards}</div>"""
    return page(ctx, "帳號管理", body, session=session, active="/users")


class Handler(BaseHTTPRequestHandler):
    server_version = "okam-watch"
    sys_version = ""
    ctx: Ctx = None          # set on the server subclass

    # -- helpers -----------------------------------------------------------
    def _audit(self, session: dict, action: str, *, target: str = "",
               detail: str = "", before=None, after=None) -> None:
        from lib.audit import AuditLog
        try:
            with AuditLog(self.ctx.store_path) as log:
                log.record(session.get("u", "?"), action, target=target,
                           detail=detail, ip=self.client_address[0],
                           before=before, after=after)
        except Exception as exc:  # noqa: BLE001
            # Never let a logging failure reject a change that already
            # happened: the config is written by this point, so raising here
            # would report failure for a successful change. It must still be
            # loud, though -- swallowing it silently is how the audit table
            # stayed empty through a whole test run without anyone noticing.
            import sys as _sys
            print(f"WARNING: audit entry not recorded: "
                  f"{type(exc).__name__}: {exc}", file=_sys.stderr)

    # -- per-photo management ---------------------------------------------
    def _gallery_photos(self, session: dict, person_id: str, action: str) -> None:
        """Add, delete, replace or re-derive the photos behind one person.

        Gated on `enroll`: this is the same act as enrolling someone, applied
        to a person who is already on the list. Keeping it a separate
        capability would mean every existing operator account silently loses
        the ability to fix a bad template, which is the maintenance the list
        needs most.
        """
        ok, _done, _actor = self._write_guard(session, "enroll")
        if not ok:
            return

        gallery = self.ctx.gallery()
        person = gallery.people.get(person_id)
        if person is None:
            return self._send(page(self.ctx, "找不到",
                                   '<div class="card">名單裡沒有這個人。</div>',
                                   session=session), status=404)

        wants_file = action == "photos/add" or action.endswith("/replace")
        if wants_file:
            form, error = self._read_upload()
            if error is not None:
                return error
        else:
            form = self._read_form()

        if not self._check_csrf(session, {"csrf": form.get("csrf", "")}):
            return self._send(page(self.ctx, "表單過期",
                                   '<div class="card">表單已過期，請回名單頁重試。</div>',
                                   session=session), status=400)

        def back(notice: str = "", error: str = "", status: int = 200):
            # A refusal is a bad request, matching /enroll: the response that
            # says "nothing was added" must not arrive as 200, or a client that
            # only looks at the status code concludes the photo was accepted.
            return self._send(render_gallery(
                self.ctx, session, self._csrf(session),
                notice=notice, error=error), status=status)

        # ---- add ---------------------------------------------------------
        if action == "photos/add":
            images = self._uploaded_images(form)
            if not images:
                return back(error="沒有讀到任何圖片。", status=400)
            engine = build_engine(self.ctx.config)
            result = gallery.add_samples(engine, person_id, images)
            if not result["accepted"]:
                reasons = "; ".join(
                    f"{r['source']}: {'、'.join(r['reasons'][:2]) or '沒有偵測到臉'}"
                    for r in result["rejected"][:3])
                return back(error=f"沒有任何照片通過品質閘門，未加入。{reasons}",
                            status=400)

            # Auto-retrain, as chosen: after an edit the whole person is
            # consistent with the current gate and model, not just the new
            # photo. It can reject an older sample -- that is shown, and the
            # crop is kept, so fixing the cause and retraining brings it back.
            after = gallery.retrain(engine, person_id)
            gallery.save()
            self._audit(session, "photos_added", target=person_id,
                        detail=f"{len(result['accepted'])} added, "
                               f"{len(result['rejected'])} rejected by the gate; "
                               f"retrained: {len(after['retrained'])} re-embedded, "
                               f"{len(after['rejected'])} now unused",
                        after={"samples": len(person.samples),
                               "templates": len(person.embeddings)})
            notice = (f"已加入 {len(result['accepted'])} 張，"
                      f"重新訓練後共 {len(person.embeddings)} 個模板。")
            if after["rejected"]:
                names = "、".join(x["source"][-16:] for x in after["rejected"][:3])
                notice += f"注意：{len(after['rejected'])} 張重算後未通過（{names}）。"
            return back(notice=notice)

        # ---- retrain the whole person ------------------------------------
        # Handled before the sample routes: a bare /retrain has one path
        # segment, so parsing it as "photos/<id>/<verb>" would fall through to
        # the unknown-action 404 -- which is exactly what it did.
        if action == "retrain":
            engine = build_engine(self.ctx.config)
            result = gallery.retrain(engine, person_id)
            gallery.save()
            self._audit(session, "retrained", target=person_id,
                        detail=f"{len(result['retrained'])} re-embedded, "
                               f"{len(result['rejected'])} rejected, "
                               f"{len(result['kept_without_crop'])} kept without a "
                               f"crop, {len(result['failed'])} failed",
                        after={"templates": len(person.embeddings)})
            notice = (f"重新訓練完成：{len(result['retrained'])} 張重算，"
                      f"目前 {len(person.embeddings)} 個模板。")
            if result["rejected"]:
                notice += f" {len(result['rejected'])} 張未通過品質閘門（已保留，未使用）。"
            if result["kept_without_crop"]:
                notice += (f" {len(result['kept_without_crop'])} 張沒有保留裁切，"
                           f"原樣保留。")
            if result["failed"]:
                notice += f" {len(result['failed'])} 張重算失敗（保留原模板）。"
            return back(notice=notice)

        # ---- the routes that name one sample -----------------------------
        parts = action.split("/")
        if len(parts) != 3 or parts[0] != "photos":
            return self._send(page(self.ctx, "不支援的操作",
                                   '<div class="card">沒有這個動作。</div>',
                                   session=session), status=404)
        sample_id, verb = parts[1], parts[2]
        sample = person.sample(sample_id)
        if sample is None:
            return self._send(page(self.ctx, "找不到照片",
                                   '<div class="card">這個人沒有這張照片。</div>',
                                   session=session), status=404)

        if verb == "delete":
            gallery.delete_sample(person_id, sample_id)
            gallery.save()
            self._audit(session, "photo_deleted", target=person_id,
                        detail=f"sample {sample_id} removed "
                               f"({sample.source or 'no source recorded'})",
                        after={"samples": len(person.samples),
                               "templates": len(person.embeddings)})
            notice = f"已刪除一張照片，剩下 {len(person.embeddings)} 個模板。"
            if not person.embeddings:
                notice += "這個人現在不會匹配到任何人（同意紀錄保留）。"
            return back(notice=notice)

        if verb == "replace":
            images = self._uploaded_images(form)
            if not images:
                return back(error="沒有讀到圖片。", status=400)
            engine = build_engine(self.ctx.config)
            label, image = images[0]
            outcome = gallery.replace_sample(engine, person_id, sample_id,
                                             label, image)
            if not outcome["replaced"]:
                reasons = "、".join(outcome["reasons"][:3]) or "沒有偵測到臉"
                return back(error=f"新照片沒有通過品質閘門，原本的樣本未變動。{reasons}",
                            status=400)
            after = gallery.retrain(engine, person_id)
            gallery.save()
            self._audit(session, "photo_replaced", target=person_id,
                        detail=f"sample {sample_id} replaced with {label}; "
                               f"retrained: {len(after['retrained'])} re-embedded",
                        after={"samples": len(person.samples),
                               "templates": len(person.embeddings)})
            notice = f"已換掉一張照片，目前 {len(person.embeddings)} 個模板。"
            if after["rejected"]:
                notice += f"注意：{len(after['rejected'])} 張重算後未通過。"
            return back(notice=notice)

        return self._send(page(self.ctx, "不支援的操作",
                               '<div class="card">沒有這個動作。</div>',
                               session=session), status=404)

    def _read_upload(self):
        """Parse a multipart body, or return a rendered error."""
        from lib.multipart import MultipartError, parse as parse_multipart
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_TOTAL_UPLOAD_BYTES:
            return None, self._send(page(
                self.ctx, "檔案太大",
                f'<div class="card">上傳總大小 {length} 超過 '
                f'{MAX_TOTAL_UPLOAD_BYTES // 1048576} MB 上限。</div>',
                session=self._session()), status=413)
        raw = self.rfile.read(length) if length else b""
        try:
            return parse_multipart(self.headers.get("Content-Type", ""), raw,
                                   max_bytes=MAX_TOTAL_UPLOAD_BYTES), None
        except MultipartError as exc:
            return None, self._send(page(
                self.ctx, "表單解析失敗",
                f'<div class="card">表單解析失敗：{_esc(str(exc))}</div>',
                session=self._session()), status=400)

    def _uploaded_images(self, form) -> list:
        """Decode uploaded files, reusing the enrolment decoder.

        Same function, same size caps and same "decode it rather than trust the
        content-type" rule as /enroll. A second decoder for the same job is how
        one of the two ends up without the cap.
        """
        images, _rejected = _decode_uploads(form.files("photo"))
        return images

    def handle_one_request(self):
        """Surface handler crashes instead of letting socketserver swallow them.

        The default prints a traceback to stderr and drops the connection, so
        the browser sees an empty reply and the operator sees nothing. In a
        DEBUG run the traceback goes into the response too, which is where
        anyone debugging this will actually look.
        """
        try:
            super().handle_one_request()
        except Exception:
            import traceback
            traceback.print_exc()
            try:
                self._send(b"internal error", status=500,
                           content_type="text/plain; charset=utf-8")
            except Exception:
                pass

    def log_message(self, fmt, *args):
        # Default logging writes to stderr unbuffered and includes the query
        # string. Keep it, but never log the session cookie.
        if self.path.startswith("/media/"):
            return
        super().log_message(fmt, *args)

    def _session(self) -> dict | None:
        raw = self.headers.get("Cookie")
        if not raw:
            return None
        try:
            jar = http.cookies.SimpleCookie(raw)
        except http.cookies.CookieError:
            return None
        morsel = jar.get("okam_session")
        if not morsel:
            return None
        doc = read_session(self.ctx.accounts.session_secret, morsel.value)
        if doc:
            doc["_remote"] = is_remote(self.client_address[0])
        return doc

    def _redirect(self, location: str, *, cookie: str | None = None) -> None:
        self.send_response(303)
        self.send_header("Location", location)
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _send(self, body: bytes, status: int = 200,
              content_type: str = "text/html; charset=utf-8",
              extra: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        # Nothing here should ever be framed, sniffed or cached.
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _require_login(self) -> dict | None:
        session = self._session()
        if session is None:
            self._redirect("/login")
            return None
        return session

    def _local_only(self, session: dict) -> bool:
        """Refuse anything state-changing that arrived from outside the LAN."""
        return not session.get("_remote")

    def _write_guard(self, session: dict, capability: str):
        """(ok, response_already_sent, actor). The conditions for a write.

        Two layers, checked separately and in this order: does this account hold
        the capability, and did the request arrive over the local network.
        Keeping them apart is deliberate -- making the LAN rule a capability
        would mean one mis-set checkbox lets the internet rewrite the alert
        rules.

        Collected here rather than repeated in each handler, because a handler
        that forgets one of them is a handler that quietly accepts the wrong
        writes.
        """
        actor = self.ctx.actor_for(session)
        if actor is None:
            self._redirect("/logout")
            return False, True, None
        if not actor.can(capability):
            self._send(page(self.ctx, "權限不足",
                            f'<div class="card">這個動作需要「'
                            f'{_esc(_cap_label(capability))}」權限。<br>'
                            f'<span class="muted">請管理員在帳號設定裡開啟。</span>'
                            f'</div>', session=session, actor=actor), status=403)
            return False, True, actor
        if actor.remote:
            self._send(page(self.ctx, "僅限家庭網路",
                            '<div class="card">你目前從外部網路連線，只能檢視。'
                            '設定變更需要在家裡的網路上操作。</div>',
                            session=session, actor=actor), status=403)
            return False, True, actor
        return True, False, actor

    def _on_login_success(self, acct, addr: str) -> None:
        """Tell the account owner and the admins that someone signed in.

        Deliberately includes the owner: the most useful security message this
        system sends is the one that arrives when it was not you.
        """
        title, body = build_success_message(acct.username, addr)
        self.ctx.notify_security(title, body)
        self._audit({"u": acct.username}, "login_ok",
                    target=acct.username, detail=f"from {addr}")

    def _on_login_failure(self, supplied: str, addr: str) -> None:
        alert = self.ctx.login_watch.record_failure(supplied, addr)
        if alert is None:
            return
        # The threshold is checked across every counter, so one message covers
        # whichever key tripped rather than one message per key.
        state = self.ctx.login_watch.snapshot()
        title, body = build_failure_message(
            [alert], state["threshold"], state["window_seconds"])
        self.ctx.notify_security(title, body)
        self._audit({"u": "(未登入)"}, "login_fail",
                    target=safe_name(supplied, "(空)"),
                    detail=alert["detail"])

    def _device_hash(self) -> str:
        raw = self.headers.get("Cookie") or ""
        try:
            jar = http.cookies.SimpleCookie(raw)
        except http.cookies.CookieError:
            return ""
        morsel = jar.get(DEVICE_COOKIE)
        return totp.hash_device_token(morsel.value) if morsel else ""

    def _set_device_cookie(self, token: str, days: int = 30) -> str:
        return (f"{DEVICE_COOKIE}={token}; Path=/; HttpOnly; SameSite=Lax; "
                f"Max-Age={days * 86400}{self._secure_suffix()}")

    def _secure_suffix(self) -> str:
        """`; Secure` when the connection is TLS, and nothing when it is not.

        Hardcoding `Secure` would be the classic own goal: over plain http the
        browser silently discards the cookie, so the login POST returns 303 and
        the next request is unauthenticated again -- which reads as a wrong
        password rather than as a broken configuration.
        """
        return "; Secure" if self.ctx.tls else ""

    def _csrf(self, session: dict) -> str:
        """The CSRF token for this session. One helper so every write page
        embeds the same thing the POST handlers verify."""
        return csrf_token(self.ctx.accounts.session_secret, session)

    def _check_csrf(self, session: dict, form: dict) -> bool:
        return csrf_ok(self.ctx.accounts.session_secret, session,
                       form.get("csrf", ""))

    # -- body parsing ------------------------------------------------------
    def _read_form(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > 64 * 1024:
            return {}
        raw = self.rfile.read(length).decode("utf-8", "replace")
        return {k: v[0] for k, v in urllib.parse.parse_qs(raw).items()}

    def _read_form_multi(self) -> dict:
        """Like _read_form, but keeps every value of a repeated field.

        The capabilities form submits one checkbox per capability, all named
        `cap`. Taking only the first would grant one capability out of ten and
        report success, which is the sort of silent truncation that looks like
        a permissions bug later.
        """
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > 64 * 1024:
            return {}
        raw = self.rfile.read(length).decode("utf-8", "replace")
        return {k: v for k, v in urllib.parse.parse_qs(raw).items()}

    # -- routes ------------------------------------------------------------
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/login":
            return self._send(render_login())
        if path == "/logout":
            return self._redirect("/login",
                                  cookie="okam_session=; Path=/; Max-Age=0; HttpOnly")
        if path.startswith("/media/"):
            return self._media(path[len("/media/"):])

        session = self._require_login()
        if session is None:
            return
        actor = self.ctx.actor_for(session)
        if actor is None:
            return self._redirect("/logout")
        # Read from the account, not the session: clearing the flag should take
        # effect on the next request, not the next login.
        # A half-authenticated session reaches the verification page and
        # logout, and nothing else. Checked before anything else so no route
        # can be reached with only a password.
        if session.get("p") and path not in ("/mfa/verify", "/logout"):
            return self._redirect("/mfa/verify")
        if actor.must_change_password and path != "/change-password":
            return self._redirect("/change-password")
        if actor.must_change_password:
            token = csrf_token(self.ctx.accounts.session_secret, session)
            return self._send(render_change_password(session, token, forced=True))

        # Reading needs a capability too. A page the account cannot open is
        # refused here rather than rendered with its content hidden, so the
        # check and the data are in the same place.
        # Every entry here is a page reachable only with that capability.
        # A route missing from this table is not a page with a weak check --
        # it is a page with no check at all, which is how the account roster
        # was briefly readable by a viewer. test_users_page.py asserts that
        # every navigable page appears below.
        needed = {"": "view.events", "/": "view.events",
                  "/gallery": "view.faces", "/health": "view.status",
                  "/settings": "settings.rules",
                  "/channels": "settings.channels", "/users": "accounts.manage",
                  "/enroll": "enroll", "/audit": "view.audit"}.get(path)
        if needed and not actor.can(needed):
            return self._send(page(self.ctx, "權限不足",
                                   f'<div class="card">你的帳號沒有「'
                                   f'{_esc(_cap_label(needed))}」權限。</div>',
                                   session=session, actor=actor), status=403)

        if path == "/":
            return self._send(render_events(self.ctx, session, actor=actor))
        if path == "/gallery":
            return self._send(render_gallery(
                self.ctx, session,
                csrf_token(self.ctx.accounts.session_secret, session), actor=actor))
        if path == "/health":
            return self._send(render_health(self.ctx, session, actor=actor))
        if path == "/mfa/verify":
            token = csrf_token(self.ctx.accounts.session_secret, session)
            acct = self.ctx.fresh_accounts().accounts.get(session["u"])
            methods = ["totp"] if (acct and acct.mfa_active) else []
            if acct and acct.unused_backup_codes:
                methods.append("backup")
            if acct:
                methods += otpchannel.available_channels(self.ctx.notifier, acct)
            return self._send(render_mfa_verify(
                session, token, methods=methods,
                remaining=acct.unused_backup_codes if acct else 0,
                send_wait=self.ctx.codes.can_send(session["u"])))
        if path == "/users":
            token = csrf_token(self.ctx.accounts.session_secret, session)
            return self._send(render_users(
                self.ctx, session, token,
                accounts=self.ctx.fresh_accounts().accounts))
        if path == "/mfa":
            acct = self.ctx.fresh_accounts().accounts.get(session["u"])
            token = csrf_token(self.ctx.accounts.session_secret, session)
            return self._send(render_account(self.ctx, session, token,
                                             account=acct))
        if path == "/mfa/setup":
            pending = self.ctx.pending_enrolment.get(session["u"])
            if not pending:
                return self._redirect("/mfa")
            token = csrf_token(self.ctx.accounts.session_secret, session)
            secret, codes = pending
            return self._send(render_mfa_setup(
                self.ctx, session, token, secret=secret, codes=codes,
                account=session["u"]))
        if path == "/mfa/sessions":
            token = csrf_token(self.ctx.accounts.session_secret, session)
            return self._send(render_sessions(self.ctx, session, token))
        if path == "/settings":
            # GET is allowed for everyone who may look; the POST is what the
            # write guard protects. A viewer should be able to see what the
            # rules are without being able to change them.
            token = csrf_token(self.ctx.accounts.session_secret, session)
            return self._send(render_settings(self.ctx, session, token))
        if path == "/channels":
            token = csrf_token(self.ctx.accounts.session_secret, session)
            return self._send(render_channels(self.ctx, session, token))
        if path == "/audit":
            return self._send(render_audit(self.ctx, session, actor=actor))
        if path == "/enroll":
            token = csrf_token(self.ctx.accounts.session_secret, session)
            return self._send(render_enroll(self.ctx, session, token))
        return self._send(page(self.ctx, "找不到", 
                               '<div class="card">沒有這個頁面。</div>',
                               session=session), status=404)

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        addr = self.client_address[0]

        if path == "/login":
            locked = self.ctx.throttle.blocked(addr)
            if locked:
                return self._send(render_login(locked=locked), status=429)
            form = self._read_form()
            supplied = form.get("username", "")
            acct = self.ctx.fresh_accounts().authenticate(
                supplied, form.get("password", ""))
            if acct is None:
                self.ctx.throttle.fail(addr)
                self._on_login_failure(supplied, addr)
                return self._send(render_login("帳號或密碼不正確"),
                                  status=401)
            self.ctx.throttle.succeed(addr)

            # Second factor, if this account needs one and this browser is not
            # already remembered. The password was right, so the login counters
            # are cleared either way -- someone who authenticated is not an
            # attacker, even if they still have a code to type.
            self.ctx.login_watch.record_success(acct.username, addr)
            device = self._device_hash()
            if acct.needs_mfa and not self.ctx.fresh_accounts().device_is_remembered(
                    acct.username, device):
                token = issue_session(self.ctx.accounts.session_secret,
                                      acct.username, acct.role, hours=1,
                                      pending_mfa=True)
                cookie = (f"okam_session={token}; Path=/; HttpOnly; SameSite=Lax; "
                          f"Max-Age=3600{self._secure_suffix()}")
                return self._redirect("/mfa/verify", cookie=cookie)

            self._on_login_success(acct, addr)
            token = issue_session(self.ctx.accounts.session_secret,
                                  acct.username, acct.role)
            # SameSite=Lax, HttpOnly, and Secure only when the connection is
            # TLS. It cannot be unconditional: over plain http to a private
            # address a Secure cookie is never sent, so login would appear to
            # succeed and the next request would be anonymous again -- which
            # reads as a wrong password rather than as a misconfiguration.
            cookie = (f"okam_session={token}; Path=/; HttpOnly; SameSite=Lax; "
                      f"Max-Age={12 * 3600}{self._secure_suffix()}")
            nxt = form.get("next") or "/"
            if not nxt.startswith("/") or nxt.startswith("//"):
                nxt = "/"
            return self._redirect(nxt, cookie=cookie)

        session = self._require_login()
        if session is None:
            return
        acct = self.ctx.fresh_accounts().accounts.get(session["u"])
        if acct is None or acct.disabled:
            return self._redirect("/logout")

        if path == "/enroll":
            ok, done, actor = self._write_guard(session, "enroll")
            if not ok:
                return
            from lib.multipart import MultipartError, parse as parse_multipart
            ctype = self.headers.get("Content-Type", "")
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_TOTAL_UPLOAD_BYTES:
                return self._send(render_enroll(
                    self.ctx, session, self._csrf(session),
                    error=f"上傳總大小 {length} 超過 "
                          f"{MAX_TOTAL_UPLOAD_BYTES // 1048576} MB 上限"), status=413)
            raw = self.rfile.read(length) if length else b""
            try:
                form = parse_multipart(ctype, raw, max_bytes=MAX_TOTAL_UPLOAD_BYTES)
            except MultipartError as exc:
                return self._send(render_enroll(
                    self.ctx, session, self._csrf(session),
                    error=f"表單解析失敗：{exc}"), status=400)
            if not self._check_csrf(session, {"csrf": form.get("csrf")}):
                return self._send(render_enroll(
                    self.ctx, session, self._csrf(session),
                    error="表單已過期，請重新送出。"), status=400)

            name = form.get("person_name", "").strip()
            scope = form.get("consent_scope", "").strip()
            if not name:
                return self._send(render_enroll(
                    self.ctx, session, self._csrf(session),
                    error="需要姓名。"), status=400)
            if not scope:
                return self._send(render_enroll(
                    self.ctx, session, self._csrf(session),
                    error="需要同意的範圍。這是持有生物特徵範本的法律依據，不能留空 —— "
                          "而且「同意被拍攝」不等於「同意被建立範本」。"), status=400)

            images, rejected = _decode_uploads(form.all_files())
            if not images:
                return self._send(render_enroll(
                    self.ctx, session, self._csrf(session),
                    error="沒有可用的照片。"
                          + ("　" + "；".join(rejected) if rejected else "")),
                    status=400)

            engine = build_engine(self.ctx.config)
            gallery = self.ctx.gallery()
            result = gallery.enroll(
                engine, images, name=name,
                consented_at=dt.datetime.now().isoformat(timespec="seconds"),
                consent_note=form.get("consent_note", ""),
                person_id=form.get("person_id", "").strip() or None)
            person = gallery.people.get(result.get("person_id"))
            if person is not None:
                person.consent_method = form.get("consent_method", "written")
                person.consent_scope = scope
                person.consent_witness = form.get("consent_witness", "")
                person.consent_document = form.get("consent_document", "")
                person.consent_revocable = form.get("consent_revocable") == "1"
            # Every rejected sample is reported with its reason. Enrolling from
            # a flattering photo and matching against a 50 px corridor crop
            # compares two different distributions, and the quality gate is the
            # only thing between the operator and that mistake.
            for item in result.get("rejected", []):
                rejected.append(f"{item.get('source')}: "
                                + "; ".join(item.get("reasons", [])[:2]))
            if not result.get("enrolled"):
                return self._send(render_enroll(
                    self.ctx, session, self._csrf(session),
                    error="沒有任何照片通過品質閘門，未入庫。", rejected=rejected),
                    status=400)

            gallery.save()
            _thumbnail_for(self.ctx, engine, person, images)
            self._audit(session, "enroll",
                        target=person.person_id if person else name,
                        detail=f"enrolled {name}: "
                               f"{len(result.get('accepted', []))} accepted, "
                               f"{len(rejected)} rejected",
                        after={"name": name,
                               "consent_method": person.consent_method,
                               "consent_scope": scope} if person else None)
            return self._send(render_enroll(
                self.ctx, session, self._csrf(session),
                notice=f"已入庫 {name}（{len(result.get('accepted', []))} 個樣本）",
                rejected=rejected))

        if path.startswith("/gallery/"):
            # Resolve the action before choosing a capability, and before
            # reading the body: the photo routes take multipart uploads and
            # cannot go through _read_form(), which assumes urlencoded. Matching
            # on the parsed action rather than on a path substring also keeps a
            # person whose id happens to be "photos" from being routed here.
            _, _, _rest = path.partition("/gallery/")
            _person_id, _, _action = _rest.partition("/")
            if _action == "retrain" or _action.startswith("photos/"):
                return self._gallery_photos(session, _person_id, _action)

            # Which capability depends on the action, resolved below.
            ok, done, actor = self._write_guard(
                session,
                "consent.edit" if path.endswith("/consent") else "consent.withdraw")
            if not ok:
                return
            form = self._read_form()
            if not self._check_csrf(session, form):
                return self._send(page(self.ctx, "表單過期",
                                       '<div class="card">表單已過期，請回名單頁重試。</div>',
                                       session=session), status=400)
            _, _, rest = path.partition("/gallery/")
            person_id, _, action = rest.partition("/")
            gallery = self.ctx.gallery()
            person = gallery.people.get(person_id)
            if person is None:
                return self._send(page(self.ctx, "找不到",
                                       '<div class="card">名單裡沒有這個人。</div>',
                                       session=session), status=404)
            if action == "withdraw":
                reason = form.get("reason", "").strip()
                gallery.withdraw(person_id, reason=reason)
                gallery.save()
                self._audit(session, "withdraw", target=person_id,
                            detail=reason or "consent withdrawn",
                            after={"consent_withdrawn_at": person.consent_withdrawn_at})
            elif action == "restore":
                gallery.restore(person_id)
                gallery.save()
                self._audit(session, "restore", target=person_id,
                            detail="withdrawal reversed")
            elif action == "consent":
                before = {"consent_method": person.consent_method,
                          "consent_scope": person.consent_scope,
                          "consent_witness": person.consent_witness,
                          "consent_revocable": person.consent_revocable}
                person.consent_method = form.get("consent_method", person.consent_method)
                person.consent_scope = form.get("consent_scope", person.consent_scope)
                person.consent_witness = form.get("consent_witness", person.consent_witness)
                person.consent_document = form.get("consent_document", person.consent_document)
                person.consent_note = form.get("consent_note", person.consent_note)
                person.consent_revocable = form.get("consent_revocable") == "1"
                gallery.save()
                self._audit(session, "consent", target=person_id,
                            detail="consent record edited", before=before,
                            after={"consent_method": person.consent_method,
                                   "consent_scope": person.consent_scope,
                                   "consent_witness": person.consent_witness,
                                   "consent_revocable": person.consent_revocable})
            else:
                return self._send(page(self.ctx, "不支援的操作",
                                       '<div class="card">沒有這個動作。</div>',
                                       session=session), status=404)
            return self._redirect("/gallery")


        if path == "/settings":
            ok, done, actor = self._write_guard(session, "settings.rules")
            if not ok:
                return
            form = self._read_form()
            if not self._check_csrf(session, form):
                return self._send(render_settings(
                    self.ctx, session, csrf_token(self.ctx.accounts.session_secret, session),
                    error="表單已過期，請重新送出。"), status=400)
            from lib.configio import ConfigError, ConfigFile
            patch = {
                "rules": {k: form[k] for k in (
                    "forbidden_window", "match_threshold", "low_confidence_band",
                    "cooldown_seconds") if k in form},
                "cloud": {k: form[k] for k in (
                    "freshness_seconds", "cloud_fallback_after") if k in form},
                "_top": {k: form[k] for k in (
                    "poll_seconds", "digest_hour", "retention_days",
                    "unreachable_after_failures") if k in form},
                "_notify": {"include_photo": form.get("include_photo") == "1"},
            }
            # Checkboxes that are absent mean "off": an unchecked box sends
            # nothing at all, so the absence has to be read as False rather
            # than as "leave it alone".
            patch["rules"]["notify_stranger_in_hours"] = \
                form.get("notify_stranger_in_hours") == "1"
            patch["rules"]["notify_known_in_hours"] = \
                form.get("notify_known_in_hours") == "1"
            patch["rules"]["suppress_known_always"] = \
                form.get("suppress_known_always") == "1"
            patch["cloud"]["enabled"] = form.get("cloud_enabled") == "1"
            try:
                cf = ConfigFile(self.ctx.config_path)
                after, notes, backup = cf.apply(patch, actor=session["u"])
            except ConfigError as exc:
                return self._send(render_settings(
                    self.ctx, session, csrf_token(self.ctx.accounts.session_secret, session),
                    error=str(exc)), status=400)
            self._audit(session, "rule", target="settings",
                        detail="; ".join(notes) or "settings updated",
                        before=self.ctx.config, after=after)
            self.ctx.reload()
            return self._send(render_settings(
                self.ctx, session, csrf_token(self.ctx.accounts.session_secret, session),
                notice=f"已儲存（備份：{backup.name}）", warnings=notes))

        if path == "/channels":
            ok, done, actor = self._write_guard(session, "settings.channels")
            if not ok:
                return
            form = self._read_form()
            if not self._check_csrf(session, form):
                return self._send(render_channels(
                    self.ctx, session, csrf_token(self.ctx.accounts.session_secret, session),
                    error="表單已過期，請重新送出。"), status=400)
            before = self.ctx.config
            after = json.loads(json.dumps(before))
            notify = after.setdefault("notify", {})
            problems: list[str] = []

            def fill(section, mapping):
                """Empty keeps the old value; a lone '-' clears it."""
                target = notify.setdefault(section, {})
                for field, value in mapping.items():
                    if value == "":
                        continue
                    if value == "-":
                        target[field] = ""
                    else:
                        target[field] = value

            fill("ntfy", {"server": form.get("ntfy_server", ""),
                          "topic": form.get("ntfy_topic", "")})
            fill("telegram", {"token": form.get("telegram_token", ""),
                              "chat_id": form.get("telegram_chat_id", "")})
            to_raw = form.get("email_to", "")
            fill("email", {"smtp_host": form.get("email_smtp_host", ""),
                           "smtp_port": form.get("email_smtp_port", ""),
                           "smtp_security": form.get("email_smtp_security", ""),
                           "user": form.get("email_user", ""),
                           "password": form.get("email_password", ""),
                           "from": form.get("email_from", "")})
            if to_raw:
                notify["email"]["to"] = ([] if to_raw == "-" else
                                         [x.strip() for x in to_raw.split(",") if x.strip()])

            from lib.configio import ConfigFile
            cf = ConfigFile(self.ctx.config_path)
            backup = cf.write(after)

            # Test with the new settings, before telling anyone it worked. A
            # channel that has never carried a message is a hope, not a
            # channel, and the person who just typed a token deserves to know
            # which of the two they have.
            from lib.notify import Notifier
            probe = Notifier(after.get("notify") or {}, dry_run=False)
            results = probe.send_immediate(
                "[okam-watch] 通道測試",
                "這則訊息來自網頁上的通道設定測試。", None)
            lines = [f"{r.channel}: {'成功' if r.ok else '失敗'}"
                     + (f"（{r.detail}）" if not r.ok else "")
                     for r in results if "not configured" not in r.detail]
            for r in results:
                if not r.ok and "not configured" not in r.detail:
                    problems.append(f"{r.channel} 失敗：{r.detail}")
            self._audit(session, "channel", target="notify",
                        detail="; ".join(lines) or "channels updated",
                        before=before, after=after)
            self.ctx.reload()
            return self._send(render_channels(
                self.ctx, session, csrf_token(self.ctx.accounts.session_secret, session),
                notice=f"已儲存（備份：{backup.name}）　測試結果："
                       + ("；".join(lines) or "沒有已設定的通道"),
                error="；".join(problems)))

        if path == "/mfa/send-code":
            form = self._read_form()
            if not self._check_csrf(session, form):
                return self._send(render_mfa_verify(
                    session, self._csrf(session),
                    error="表單已過期，請重新送出。"), status=400)
            username = session["u"]
            acct = self.ctx.fresh_accounts().accounts.get(username)
            if acct is None or acct.disabled:
                return self._redirect("/logout")

            channel = form.get("channel", "")
            wait = self.ctx.codes.can_send(username)
            if wait:
                return self._send(render_mfa_verify(
                    session, self._csrf(session), methods=["totp", channel],
                    remaining=acct.unused_backup_codes, send_wait=wait,
                    error=f"剛寄過一次，請等 {wait} 秒再要求新的驗證碼。"),
                    status=429)

            allowed = otpchannel.available_channels(self.ctx.notifier, acct)
            if channel not in allowed:
                return self._send(render_mfa_verify(
                    session, self._csrf(session), methods=["totp"],
                    remaining=acct.unused_backup_codes,
                    error=f"這個通道目前無法寄送（{channel}）。"), status=400)

            code, entry = self.ctx.codes.issue(username, channel,
                                               destination=acct.email)
            result = otpchannel.send_code(
                self.ctx.notifier, code, channel=channel, username=username,
                email_to=acct.email, ttl=self.ctx.codes.ttl)
            if not result.ok:
                # Drop it: the person would otherwise wait for a message that
                # was never sent while a valid code sat in memory.
                self.ctx.codes.mark_failed_send(username)
                self._audit(session, "mfa_code_send_failed", target=username,
                            detail=f"{channel}: {result.detail}")
                return self._send(render_mfa_verify(
                    session, self._csrf(session), methods=["totp"],
                    remaining=acct.unused_backup_codes,
                    error=f"寄送失敗（{channel}）：{result.detail}"), status=502)

            destination = acct.email if channel == "email" else "Telegram"
            self._audit(session, "mfa_code_sent", target=username,
                        detail=f"one-time code sent via {channel}")
            return self._send(render_mfa_verify(
                session, self._csrf(session), methods=["totp", "backup"] + allowed,
                remaining=acct.unused_backup_codes,
                send_wait=self.ctx.codes.can_send(username),
                notice=f"驗證碼已寄到 {destination}，"
                       f"{self.ctx.codes.ttl // 60} 分鐘內有效。"))

        if path == "/mfa/verify":
            form = self._read_form()
            if not self._check_csrf(session, form):
                return self._send(render_mfa_verify(
                    session, self._csrf(session),
                    error="表單已過期，請重新送出。"), status=400)
            username = session["u"]
            acct = self.ctx.fresh_accounts().accounts.get(username)
            if acct is None or acct.disabled:
                return self._redirect("/logout")

            code = "".join(form.get("code", "").split())
            store = self.ctx.fresh_accounts()

            # A code that was sent to a channel is only six digits, so it is
            # checked first: running TOTP's comparison over it is harmless, but
            # doing so would let a wrong channel code consume one of the three
            # attempts *and* leave the pending code alive, which is worse than
            # either behaviour on its own.
            used_channel = None
            if self.ctx.codes.snapshot().get(username):
                ok_channel, why, entry = self.ctx.codes.verify(username, code)
                if ok_channel:
                    verified = totp.VerifyResult(True, reason="channel")
                    used_channel = entry.channel if entry else "?"
                else:
                    verified = totp.VerifyResult(False, reason=why)
            else:
                verified = totp.verify(acct.totp_secret, code,
                                       last_step=acct.totp_last_step or None)

            # A backup code is the fallback when the phone is gone, so it is
            # tried only after the others fail -- and it is consumed on use,
            # which is what makes "one-time" true.
            used_backup = None
            if not verified.ok and used_channel is None:
                index = totp.verify_backup_code(code, acct.backup_code_hashes)
                if index is not None:
                    store.use_backup_code(username, index)
                    verified = totp.VerifyResult(True, reason="backup")
                    used_backup = index

            if not verified.ok:
                self.ctx.throttle.fail(addr)
                alert = self.ctx.login_watch.record_failure(username, addr)
                if alert is not None:
                    state = self.ctx.login_watch.snapshot()
                    title, body_text = build_failure_message(
                        [alert], state["threshold"], state["window_seconds"])
                    self.ctx.notify_security(title, body_text)
                self._audit(session, "mfa_failed", target=username,
                            detail=verified.reason)
                return self._send(render_mfa_verify(
                    session, self._csrf(session), error=verified.reason,
                    remaining=acct.unused_backup_codes), status=401)

            if used_backup is None and verified.step is not None:
                store.accept_totp_step(username, verified.step)

            cookie = None
            if form.get("remember") == "1" and used_backup is None \
                    and used_channel is None:
                raw = totp.new_device_token()
                store.remember_device(username, totp.hash_device_token(raw),
                                      totp.device_label(
                                          self.headers.get("User-Agent", "")),
                                      totp.default_expiry(30), addr)
                cookie = self._set_device_cookie(raw)

            if used_backup is not None:
                title, body_text = build_security_message(
                    "backup_code_used", username, addr=addr,
                    detail=f"剩餘 {max(0, acct.unused_backup_codes - 1)} 組備用碼")
                self.ctx.notify_security(title, body_text)
                self._audit(session, "backup_code_used", target=username,
                            detail=f"{acct.unused_backup_codes - 1} left")

            if used_channel:
                self._audit(session, "mfa_channel_code", target=username,
                            detail=f"signed in with a code sent via {used_channel}")
            self._on_login_success(acct, addr)
            token = issue_session(self.ctx.accounts.session_secret,
                                  username, acct.role)
            session_cookie = (f"okam_session={token}; Path=/; HttpOnly; "
                              f"SameSite=Lax; Max-Age={12 * 3600}"
                              f"{self._secure_suffix()}")
            self.send_response(303)
            self.send_header("Location", form.get("next") or "/")
            self.send_header("Set-Cookie", session_cookie)
            if cookie:
                self.send_header("Set-Cookie", cookie)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        if path == "/users/create":
            ok, done, _actor = self._write_guard(session, "accounts.manage")
            if not ok:
                return
            form = self._read_form()
            if not self._check_csrf(session, form):
                return self._send(page(self.ctx, "表單過期",
                                       '<div class="card">表單已過期，請重試。</div>',
                                       session=session), status=400)
            from .accounts import AccountError, generate_password
            store = self.ctx.fresh_accounts()
            name = form.get("username", "").strip().lower()
            password = generate_password()
            try:
                store.add(name, password, role=form.get("role", "viewer"),
                          display_name=form.get("display_name", ""),
                          must_change=True)
            except AccountError as exc:
                return self._send(render_users(
                    self.ctx, session, self._csrf(session), accounts=store.accounts,
                    error=str(exc)), status=400)
            self._audit(session, "account_created", target=name,
                        detail=f"role={form.get('role','viewer')}",
                        after={"username": name,
                               "capabilities": store.accounts[name].capabilities})
            return self._send(render_users(
                self.ctx, session, self._csrf(session), accounts=store.accounts,
                notice=f"已建立 {name}。", generated=(name, password)))

        if path.startswith("/users/"):
            ok, done, _actor = self._write_guard(session, "accounts.manage")
            if not ok:
                return
            form = self._read_form_multi()
            # CSRF lives in the same body, so it is read from the multi-value
            # parse as a list.
            if not self._check_csrf(session, {"csrf": (form.get("csrf") or [""])[0]}):
                return self._send(page(self.ctx, "表單過期",
                                       '<div class="card">表單已過期，請重試。</div>',
                                       session=session), status=400)

            _, _, rest = path.partition("/users/")
            target, _, action = rest.partition("/")
            store = self.ctx.fresh_accounts()
            from .accounts import AccountError, generate_password

            def one(key: str, default: str = "") -> str:
                value = form.get(key)
                if isinstance(value, list):
                    return value[0] if value else default
                return value if value is not None else default

            def back(notice="", error="", generated=None):
                return self._send(render_users(
                    self.ctx, session, self._csrf(session),
                    accounts=store.accounts, notice=notice, error=error,
                    generated=generated))

            if action == "capabilities":
                before = list(store.accounts[target].capabilities) \
                    if target in store.accounts else []
                chosen = form.get("cap") or []
                if isinstance(chosen, str):
                    chosen = [chosen]
                try:
                    store.set_capabilities(target, chosen)
                except AccountError as exc:
                    return back(error=str(exc))
                added = [c for c in chosen if c not in before]
                removed = [c for c in before if c not in chosen]
                self._audit(session, "capabilities_changed", target=target,
                            detail=f"+{len(added)} -{len(removed)}",
                            before={"capabilities": before},
                            after={"capabilities": list(chosen)})
                if "accounts.manage" in removed:
                    self.ctx.notify_security(*build_security_message(
                        "capabilities_changed", target, addr=addr,
                        detail="帳號管理權限已被移除"))
                return back(notice=f"{target} 的權限已更新。")

            if action == "password":
                raw = one("password").strip()
                password = raw or generate_password()
                try:
                    # clear_must_change=False: the admin chose this password,
                    # so the owner must pick their own before using it.
                    store.set_password(target, password, clear_must_change=False)
                except AccountError as exc:
                    return back(error=str(exc))
                self._audit(session, "password_reset", target=target,
                            detail="reset by an administrator; must change at "
                                   "next login")
                self.ctx.notify_security(*build_security_message(
                    "password_changed", target, addr=addr,
                    detail="由管理員重設，下次登入必須更改"))
                return back(notice=f"已重設 {target} 的密碼。",
                            generated=(target, password) if not raw else None)

            if action == "mfa-reset":
                if target not in store.accounts:
                    return back(error=f"找不到帳號 {target}")
                had = store.accounts[target].mfa_active
                store.disable_mfa(target)
                self._audit(session, "mfa_reset", target=target,
                            detail=f"administrator reset (was active={had})")
                # Tell the owner. Someone removing a second factor is exactly
                # the event that should not happen quietly, and if the admin
                # was not asked to do this, the owner is the only person who
                # can notice.
                self.ctx.notify_security(*build_security_message(
                    "mfa_reset", target, addr=addr,
                    detail="管理員重設了兩步驗證；所有備用碼與記住的裝置已清除"))
                return back(notice=f"已重設 {target} 的兩步驗證。"
                                   + ("已通知該帳號。" if had else ""))

            if action == "email":
                if target not in store.accounts:
                    return back(error=f"找不到帳號 {target}")
                before_email = store.accounts[target].email
                try:
                    store.set_email(target, one("email"))
                except AccountError as exc:
                    return back(error=str(exc))
                after_email = store.accounts[target].email
                if after_email == before_email:
                    return back(notice=f"{target} 的 Email 沒有變更。")
                # The address is where a login code is delivered, so changing
                # it redirects a security channel. Recorded in full (addresses
                # are not credentials, and the trail is useless without them)
                # and announced, because the person affected is the only one
                # who can say "I did not ask for that".
                self._audit(session, "email_set", target=target,
                            detail="contact address changed by an administrator",
                            before={"email": before_email},
                            after={"email": after_email})
                self.ctx.notify_security(*build_security_message(
                    "email_changed", target, addr=addr,
                    detail=f"由管理員改為 {after_email or '（清除）'}"))
                return back(notice=f"{target} 的 Email 已更新。")

            if action == "toggle":
                if target not in store.accounts:
                    return back(error=f"找不到帳號 {target}")
                if target == session.get("u"):
                    return back(error="不能停用自己的帳號。")
                acct = store.accounts[target]
                acct.disabled = not acct.disabled
                store.save()
                self._audit(session, "account_toggled", target=target,
                            detail="disabled" if acct.disabled else "enabled")
                return back(notice=f"{target} 已"
                                   f"{'停用' if acct.disabled else '啟用'}。")

            if action == "remove":
                if target == session.get("u"):
                    # Allowed in principle, but it ends the session that did
                    # it, and the confusing half-state is not worth it.
                    return back(error="不能移除自己的帳號。")
                try:
                    removed = store.remove(target)
                except AccountError as exc:
                    return back(error=str(exc))
                self._audit(session, "account_removed", target=target,
                            detail="removed" if removed else "no such account")
                return back(notice=f"已移除 {target}。" if removed
                                   else f"找不到帳號 {target}")

            return self._send(page(self.ctx, "不支援的操作",
                                   '<div class="card">沒有這個動作。</div>',
                                   session=session), status=404)

        if path == "/mfa/email":
            form = self._read_form()
            if not self._check_csrf(session, form):
                return self._send(page(self.ctx, "表單過期",
                                       '<div class="card">表單已過期，請重試。</div>',
                                       session=session), status=400)
            store = self.ctx.fresh_accounts()
            acct = store.accounts.get(session["u"])
            from .accounts import AccountError
            try:
                store.set_email(session["u"], form.get("email", ""))
            except AccountError as exc:
                return self._send(render_account(
                    self.ctx, session, self._csrf(session), account=acct,
                    error=str(exc)), status=400)
            self._audit(session, "email_set", target=session["u"],
                        detail="contact address updated")
            return self._send(render_account(
                self.ctx, session, self._csrf(session),
                account=store.accounts[session["u"]],
                notice="Email 已更新。"))

        if path in ("/mfa/start", "/mfa/confirm", "/mfa/disable", "/mfa/forget"):
            form = self._read_form()
            if not self._check_csrf(session, form):
                return self._send(page(self.ctx, "表單過期",
                                       '<div class="card">表單已過期，請重試。</div>',
                                       session=session), status=400)
            username = session["u"]
            store = self.ctx.fresh_accounts()
            acct = store.accounts.get(username)
            if acct is None or acct.disabled:
                return self._redirect("/logout")

            if path == "/mfa/start":
                secret, codes = store.start_mfa(username)
                self.ctx.pending_enrolment[username] = (secret, codes)
                self._audit(session, "mfa_started", target=username,
                            detail="enrolment started")
                return self._redirect("/mfa/setup")

            if path == "/mfa/confirm":
                pending = self.ctx.pending_enrolment.get(username)
                if not pending:
                    return self._redirect("/mfa")
                secret, codes = pending
                result = totp.verify(secret, form.get("code", ""))
                if not result.ok:
                    return self._send(render_mfa_setup(
                        self.ctx, session, self._csrf(session), secret=secret,
                        codes=codes, account=username,
                        error=f"{result.reason}。請確認 App 顯示的是同一個帳號，"
                              f"且手機時間是自動校正的。"), status=400)
                store.confirm_mfa(username, result.step)
                self.ctx.pending_enrolment.pop(username, None)
                self._audit(session, "mfa_enabled", target=username,
                            detail=f"{len(codes)} backup codes issued")
                title, body_text = build_security_message(
                    "mfa_enabled", username, addr=addr,
                    detail=f"已產生 {len(codes)} 組備用碼")
                self.ctx.notify_security(title, body_text)
                return self._send(render_account(
                    self.ctx, session, self._csrf(session),
                    account=store.accounts[username],
                    notice="兩步驗證已啟用。請確認備用碼已經保存下來。"))

            if path == "/mfa/disable":
                # Re-authenticate: turning off a second factor should not be
                # something an unattended browser can do.
                if store.authenticate(username, form.get("password", "")) is None:
                    return self._send(render_account(
                        self.ctx, session, self._csrf(session), account=acct,
                        error="密碼不正確，未停用。"), status=403)
                store.disable_mfa(username)
                self.ctx.pending_enrolment.pop(username, None)
                self._audit(session, "mfa_disabled", target=username,
                            detail="second factor removed")
                title, body_text = build_security_message(
                    "mfa_disabled", username, addr=addr)
                self.ctx.notify_security(title, body_text)
                return self._send(render_account(
                    self.ctx, session, self._csrf(session),
                    account=store.accounts[username],
                    notice="兩步驗證已停用，所有記住的裝置也一併清除。"))

            if path == "/mfa/forget":
                removed = store.forget_device(username, form.get("token", ""))
                self._audit(session, "device_forgotten", target=username,
                            detail="remembered device removed" if removed
                            else "no such device")
                return self._send(render_account(
                    self.ctx, session, self._csrf(session),
                    account=store.accounts[username],
                    notice="已移除該裝置。" if removed else "找不到該裝置。"))

        if path == "/change-password":
            form = self._read_form()
            token = csrf_token(self.ctx.accounts.session_secret, session)
            if not csrf_ok(self.ctx.accounts.session_secret, session,
                           form.get("csrf", "")):
                return self._send(render_change_password(
                    session, token, error="表單已過期，請重新送出。"), status=400)
            current = form.get("current", "")
            new = form.get("new", "")
            confirm = form.get("confirm", "")
            # Re-authenticate: a session left open on a shared phone should not
            # be enough to change the password.
            if self.ctx.fresh_accounts().authenticate(session["u"], current) is None:
                return self._send(render_change_password(
                    session, token, error="目前的密碼不正確。"), status=403)
            if new != confirm:
                return self._send(render_change_password(
                    session, token, error="兩次輸入的新密碼不同。"), status=400)
            if len(new) < 10:
                return self._send(render_change_password(
                    session, token, error="新密碼至少需要 10 個字元。"), status=400)
            if new == current:
                return self._send(render_change_password(
                    session, token, error="新密碼不能與目前相同。"), status=400)
            # fresh_accounts(), not ctx.accounts: writing through a copy that
            # was read at startup would save the whole document from that stale
            # snapshot, silently dropping any account added by the CLI since.
            self.ctx.fresh_accounts().set_password(session["u"], new)
            return self._redirect("/")

        if path != "/login":
            return self._send(page(self.ctx, "不支援的操作",
                                   '<div class="card">沒有這個動作。</div>',
                                   session=session), status=404)
        return self._send(page(self.ctx, "不支援的操作",
                               '<div class="card">沒有這個動作。</div>',
                               session=session), status=404)

    # -- media -------------------------------------------------------------
    def _media(self, rel: str) -> None:
        """Serve a crop, but only from inside the captures tree.

        The path is resolved and then checked, rather than pattern-matched:
        `..%2f..%2fetc%2fpasswd` and a symlink both defeat string checks, and
        resolve() plus a containment test does not care how the path was
        spelled.
        """
        session = self._session()
        if session is None:
            return self._send(b"login required", status=401,
                              content_type="text/plain; charset=utf-8")
        # The permission is checked HERE, not only where the <img> tag is
        # emitted. Hiding the tag while leaving the URL open is the classic way
        # an image permission turns out not to be a permission at all: anyone
        # who has seen one URL keeps it.
        actor = self.ctx.actor_for(session)
        if actor is None or not actor.can("view.faces"):
            return self._send(b"forbidden", status=403,
                              content_type="text/plain; charset=utf-8")
        rel = urllib.parse.unquote(rel)
        # gallery thumbnails live beside the captures dir, so both roots are
        # allowed -- each checked on its own.
        # gallery_path is named explicitly rather than assumed to be
        # captures.parent/gallery: sample crops live under it, and a config
        # that moved the gallery would otherwise serve 404s that look like a
        # missing file rather than a wrong root.
        roots = [self.ctx.captures, self.ctx.gallery_path,
                 self.ctx.captures.parent / "gallery"]
        for root in roots:
            try:
                candidate = (root / rel).resolve()
            except (OSError, RuntimeError):
                continue
            try:
                candidate.relative_to(root.resolve())
            except ValueError:
                continue
            if candidate.is_file():
                ctype = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
                try:
                    data = candidate.read_bytes()
                except OSError:
                    break
                return self._send(data, content_type=ctype)
        return self._send(b"not found", status=404,
                          content_type="text/plain; charset=utf-8")


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, addr, handler, ctx: Ctx):
        self.ctx = ctx
        handler.ctx = ctx
        super().__init__(addr, handler)


def _build_server(config: dict, ctx, host: str, port: int,
                  tls: dict | None):
    """One listening socket, TLS-wrapped when a cert is configured."""
    httpd = Server((host, port), Handler, ctx)
    scheme = "http"
    if tls and tls.get("cert") and tls.get("key"):
        import ssl
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        try:
            context.load_cert_chain(tls["cert"], tls["key"])
        except (OSError, ssl.SSLError) as exc:
            raise SystemExit(
                f"cannot load the TLS certificate\n"
                f"  cert: {tls['cert']}\n  key : {tls['key']}\n  {exc}\n"
                f"Create them with tools/okam-watch/make-tls-cert.sh") from None
        httpd.socket = context.wrap_socket(httpd.socket, server_side=True)
        ctx.tls = True
        scheme = "https"
    return httpd, scheme


def serve(config: dict, *, host: str = "0.0.0.0", port=8787,
          tls: dict | None = None) -> None:
    """Serve the interface, optionally over TLS, on one or more ports.

    `tls` is {"cert": path, "key": path}. The socket is wrapped rather than
    putting a reverse proxy in front, and that is deliberate: a proxy on this
    host would terminate the connection and every request would arrive from
    127.0.0.1, which `is_remote()` reads as "local". The LAN-only rule that
    guards every write would then be protecting nothing at all.

    `port` accepts a single number or an iterable. Multiple ports exist because
    this Pi already has another service on 8443 and its own proxy on 443, so
    the interface needs a second address without giving up the first -- and
    running two processes would mean two copies of the session state and two
    writers to the same config file. Each port gets its own listening socket
    and its own thread; `is_remote()` still sees the real client address on
    every one of them, which is the property the wrapping exists to keep.
    """
    ctx = Ctx(config)
    try:
        ports = [int(p) for p in port]
    except TypeError:
        ports = [int(port)]
    if not ports:
        raise SystemExit("no port to listen on")

    httpds = []
    for p in ports:
        httpd, scheme = _build_server(config, ctx, host, p, tls)
        print(f"okam-watch web on {scheme}://{host}:{p}/")
        httpds.append(httpd)

    n = len(ctx.accounts.accounts)
    print(f"  {n} account(s)")
    if n == 0:
        print("WARNING: no accounts yet — nobody can log in. Create one with:")
        print("         okam-watch user add <name> --admin")
    if not ctx.notifier.configured:
        print("WARNING: no notification channel configured; the service is "
              "observe-only. Run: okam-watch setup")

    if len(httpds) == 1:
        httpds[0].serve_forever()
        return
    import threading
    threads = [threading.Thread(target=h.serve_forever, daemon=True,
                                name=f"web-{p}")
               for h, p in zip(httpds, ports)]
    for t in threads:
        t.start()
    try:
        while True:
            for t in threads:
                t.join(timeout=3600)
    except KeyboardInterrupt:
        for h in httpds:
            h.shutdown()
