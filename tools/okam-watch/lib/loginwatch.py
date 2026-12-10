#!/usr/bin/env python3
"""Login notifications: tell someone when an account is used, or attacked.

What gets sent, and why the rules differ
----------------------------------------
A successful login always notifies. It is low volume, and it is the message
that matters most: a login you did not perform is the earliest signal you get,
and it arrives before anything has been changed.

A failed login never notifies on its own. The throttle allows eight attempts
per address before a five-minute lockout, so a single scanner would otherwise
put eight messages per address in front of every admin, repeatedly -- and an
alert channel that cries wolf gets muted, taking the successful-login alerts
with it. Instead failures accumulate, and one message goes out when the count
crosses a threshold. During the lockout that follows, nothing more is sent.

The username field is attacker-controlled
-----------------------------------------
Whatever someone types into the username box reaches a notification body. That
makes this a notification-injection surface: a long string, a newline that
fakes a second message, or a payload aimed at whatever renders the alert. Names
are therefore sanitised and truncated here rather than trusted, and the raw
value never reaches the message.
"""
from __future__ import annotations

import datetime as dt
import re
import threading
import time
from dataclasses import dataclass, field

#: How many failures accumulate before one alert is sent.
DEFAULT_THRESHOLD = 5

#: How long a count survives without a new failure. Also how long the alert
#: stays quiet afterwards, so the lockout period does not produce a second.
DEFAULT_WINDOW_SECONDS = 900

#: Longest username echoed into a message. Real ones are short; anything longer
#: is either a typo or an attempt to fill the screen.
MAX_NAME_ECHO = 32

_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def safe_name(value, fallback: str = "(空)") -> str:
    """Make an attacker-supplied string safe to put in a message.

    Strips control characters -- a newline lets someone forge what looks like a
    separate line of the alert -- collapses whitespace, and truncates.

    This deliberately does NOT escape HTML, and the contract matters: the
    output is plain text for plain-text channels. Escaping here would turn a
    legitimate `&` in someone's name into `&amp;` in a Telegram message, which
    is wrong in the common case to guard against the rare one. Anything that
    renders this into HTML must escape it at that point -- `_esc()` in webui.py
    -- and there is a test that the status page does.

    So `<script>` survives this function intact and is inert everywhere it is
    actually used. It is the renderer's job, and only the renderer knows what
    it is rendering into.
    """
    if value is None:
        return fallback
    text = _CONTROL.sub(" ", str(value)).strip()
    text = re.sub(r"\s+", " ", text)
    if not text:
        return fallback
    if len(text) > MAX_NAME_ECHO:
        text = text[:MAX_NAME_ECHO] + f"…(+{len(text) - MAX_NAME_ECHO})"
    return text


@dataclass
class FailureState:
    count: int = 0
    first_at: float = 0.0
    last_at: float = 0.0
    names: dict[str, int] = field(default_factory=dict)
    alerted_at: float = 0.0


class LoginWatch:
    """Counts failures per address and per username, and decides when to speak.

    Both keys are kept because they catch different attacks. One address trying
    many usernames is a scanner; one username tried from many addresses is
    credential stuffing. Alerting on only one of them misses the other.
    """

    def __init__(self, *, threshold: int = DEFAULT_THRESHOLD,
                 window_seconds: int = DEFAULT_WINDOW_SECONDS) -> None:
        self.threshold = max(1, int(threshold))
        self.window = max(60, int(window_seconds))
        self._by_addr: dict[str, FailureState] = {}
        self._by_user: dict[str, FailureState] = {}
        self._lock = threading.Lock()

    # -- internals ---------------------------------------------------------
    def _bump(self, table: dict[str, FailureState], key: str,
              name: str, now: float) -> tuple[FailureState, bool]:
        """Add a failure. Returns (state, should_alert)."""
        state = table.get(key)
        if state is None or now - state.last_at > self.window:
            state = FailureState(first_at=now)
            table[key] = state
        state.count += 1
        state.last_at = now
        state.names[name] = state.names.get(name, 0) + 1
        should = (state.count >= self.threshold
                  and now - state.alerted_at > self.window)
        if should:
            state.alerted_at = now
        return state, should

    @staticmethod
    def _summarise(state: FailureState, window: int) -> str:
        names = ", ".join(f"{safe_name(n)}×{c}"
                          for n, c in sorted(state.names.items(),
                                             key=lambda kv: -kv[1])[:5])
        span = int(state.last_at - state.first_at)
        return f"{state.count} 次，{span} 秒內；帳號：{names}"

    # -- recording ---------------------------------------------------------
    def record_failure(self, username: str, addr: str,
                       now: float | None = None) -> dict | None:
        """Count a failed login. Returns an alert dict, or None.

        Returns at most one alert per window per key, so a sustained attack
        produces a steady trickle rather than a flood.
        """
        now = now if now is not None else time.time()
        name = safe_name(username)
        alerts = []
        with self._lock:
            addr_state, addr_fire = self._bump(self._by_addr, addr or "?", name, now)
            user_state, user_fire = self._bump(self._by_user,
                                               (username or "").lower() or "?",
                                               name, now)
        if addr_fire:
            alerts.append({
                "kind": "fail_addr", "key": addr or "?",
                "count": addr_state.count,
                "detail": f"來源位址 {safe_name(addr, '(未知)')} 連續失敗 "
                          f"{self._summarise(addr_state, self.window)}",
            })
        if user_fire:
            alerts.append({
                "kind": "fail_user", "key": (username or "").lower() or "?",
                "count": user_state.count,
                # safe_name here, not just inside _summarise: this line puts
                # the raw field into the message body, and a newline in it
                # splits the alert into what looks like two. The first version
                # sanitised the summary and left this one raw, so
                # "evil\n[okam-watch] 假的系統訊息" produced a forged line
                # that the injection test caught in the delivered email.
                "detail": f"帳號 {safe_name(username, '(空)')} 被連續嘗試 "
                          f"{self._summarise(user_state, self.window)}",
            })
        return alerts[0] if alerts else None

    def record_success(self, username: str, addr: str) -> None:
        """Clear the counters a successful login should clear.

        The address counter is cleared: whoever it was, they authenticated, so
        the address is not under attack. The per-username counter is cleared
        too -- otherwise a legitimate login after a few typos leaves a count
        sitting there that a later unrelated failure trips.
        """
        with self._lock:
            self._by_addr.pop(addr or "?", None)
            self._by_user.pop((username or "").lower() or "?", None)

    def snapshot(self) -> dict:
        """Counters, for the status page. Names are already sanitised."""
        with self._lock:
            return {
                "by_address": {k: {"count": v.count,
                                   "seconds_ago": int(time.time() - v.last_at)}
                               for k, v in sorted(self._by_addr.items())},
                "by_username": {k: {"count": v.count,
                                    "seconds_ago": int(time.time() - v.last_at)}
                                for k, v in sorted(self._by_user.items())},
                "threshold": self.threshold,
                "window_seconds": self.window,
            }


# ---------------------------------------------------------------------------
# Recipients and message building
# ---------------------------------------------------------------------------
def admin_recipients(store) -> list:
    """Accounts that should hear about security events on any account.

    `accounts.manage` rather than a new capability: whoever can add, remove and
    reset accounts is already the person who has to act on a suspicious login,
    and adding an eleventh capability for this alone would be a permission
    nobody thinks to grant.
    """
    return [a for a in store.accounts.values()
            if a.can("accounts.manage") and not a.disabled]


def owner_recipients(store, username: str) -> list:
    acct = store.accounts.get((username or "").strip().lower())
    return [acct] if acct is not None and not acct.disabled else []


def build_success_message(username: str, addr: str, *, when: dt.datetime | None = None,
                          agents: dict | None = None) -> tuple[str, str]:
    when = when or dt.datetime.now()
    name = safe_name(username)
    title = f"[okam-watch] 登入成功：{name}"
    if agents:
        new_device = agents.get("new_device")
        device_line = ("裝置：**首次見到這個瀏覽器**\n" if new_device
                       else f"裝置：{safe_name(agents.get('label'), '(未知)')}\n")
    else:
        device_line = ""
    body = (
        f"帳號：{name}\n"
        f"時間：{when:%Y-%m-%d %H:%M:%S}\n"
        f"來源：{safe_name(addr, '(未知)')}\n"
        f"{device_line}"
        "\n如果這不是你，請立刻更改密碼，並檢查審計紀錄。"
    )
    return title, body


def build_failure_message(alerts: list[dict], threshold: int,
                          window_seconds: int) -> tuple[str, str]:
    lines = "\n".join(f"- {a['detail']}" for a in alerts)
    title = f"[okam-watch] 登入失敗累積達 {threshold} 次"
    body = (
        f"有人在短時間內連續登入失敗。\n\n{lines}\n\n"
        f"同一來源在 {window_seconds // 60} 分鐘內只會通知一次，"
        f"所以這則訊息代表的是持續的嘗試，不是單一打錯密碼。\n\n"
        "若這不是你或家人，請考慮：\n"
        "  - 確認該帳號的密碼不是常見字串\n"
        "  - 檢查審計紀錄裡有沒有成功的登入\n"
        "  - 必要時停用該帳號（okam-watch user remove）"
    )
    return title, body


def build_security_message(event: str, username: str, *, addr: str = "",
                           detail: str = "") -> tuple[str, str]:
    """MFA changes, backup-code use, password changes."""
    labels = {
        "password_changed": "密碼已變更",
        "mfa_enabled": "已啟用兩步驗證",
        "mfa_disabled": "已停用兩步驗證",
        "mfa_failed": "兩步驗證失敗",
        "backup_code_used": "使用了備用碼",
        "mfa_reset": "兩步驗證被管理員重設",
        "account_created": "帳號被建立",
        "capabilities_changed": "權限被變更",
        "email_changed": "登入碼收件位址被變更",
    }
    name = safe_name(username)
    title = f"[okam-watch] {labels.get(event, event)}：{name}"
    body = (f"帳號：{name}\n"
            f"事件：{labels.get(event, event)}\n"
            f"時間：{dt.datetime.now():%Y-%m-%d %H:%M:%S}\n"
            + (f"來源：{safe_name(addr, '(未知)')}\n" if addr else "")
            + (f"說明：{detail}\n" if detail else "")
            + "\n如果不是你做的，請立刻更改密碼。")
    return title, body
