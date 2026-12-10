#!/usr/bin/env python3
"""One-time codes delivered over Telegram or email, as an alternative factor.

What this is, and what it is not
--------------------------------
It is a second factor. It is not as good a second factor as TOTP, and the
reason is worth stating plainly rather than buried: the code arrives over the
same channel as the alerts, so anyone who can read the alerts can read the
code. That is the definition of a factor that is not really independent. TOTP
lives in a separate device and is offered first; this exists for the case where
the phone with the authenticator is lost but the person can still reach their
Telegram or their mailbox.

Being honest about that is the point. If it were presented as equivalent,
someone choosing it would not know what they were choosing.

The properties that make a code safe to send
--------------------------------------------
* **Six digits, generated with `secrets`.** Six digits is 20 bits, which is
  only enough because the attempt count is capped at three and the code dies
  after five minutes. Both of those limits are enforced here, not assumed.
* **Stored as a hash.** Same reasoning as a password: a leaked file should not
  contain working codes.
* **Single use.** Consumed on success, like a backup code.
* **Constant-time comparison.** `hmac.compare_digest`.
* **Send rate limited.** Otherwise the send button is a way to make the bot
  spam someone, and Telegram will rate limit the bot account itself.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time
from dataclasses import dataclass, field

#: Digits in a code. Six is what every SMS-style flow uses and what people
#: expect; the attempt cap is what makes it sufficient.
CODE_DIGITS = 6

#: How long a code stays valid.
CODE_TTL_SECONDS = 300

#: Wrong guesses allowed before the code is discarded. Three guesses out of a
#: million is a 1-in-333,000 chance per code, and getting more requires asking
#: for a new one, which is itself rate limited.
MAX_ATTEMPTS = 3

#: Minimum seconds between sends to the same account. Without this, an attacker
#: who knows a password can use the login form to make the bot message someone
#: repeatedly -- and Telegram will eventually restrict the bot for it.
MIN_SECONDS_BETWEEN_SENDS = 60

#: Channels a code can go out on.
CHANNELS = ("telegram", "email")


@dataclass
class PendingCode:
    username: str
    channel: str
    code_hash: str
    expires_at: float
    attempts: int = 0
    sent_at: float = 0.0
    #: For display in the audit log -- never the code.
    destination: str = ""

    @property
    def expired(self) -> bool:
        return time.time() > self.expires_at

    @property
    def seconds_left(self) -> int:
        return max(0, int(self.expires_at - time.time()))


def _hash_code(username: str, code: str) -> str:
    """Salted with the username so two accounts with the same code do not
    produce the same hash, and peppered with a per-process value so the hashes
    in memory are not comparable across restarts."""
    material = f"{_PROCESS_PEPPER}:{username}:{code}".encode("utf-8")
    return hashlib.sha256(material).hexdigest()


#: Regenerated per process. These codes live for five minutes and never touch
#: disk, so there is nothing to persist and nothing to gain from a stable salt.
_PROCESS_PEPPER = secrets.token_hex(16)


def new_code() -> str:
    """A numeric code, zero-padded. `secrets`, never `random`."""
    return str(secrets.randbelow(10 ** CODE_DIGITS)).zfill(CODE_DIGITS)


@dataclass
class SendResult:
    ok: bool
    channel: str = ""
    detail: str = ""
    retry_after: int = 0


class CodeStore:
    """Pending codes, in memory.

    Not persisted on purpose. A code that outlives a restart is a code that
    outlives the session that asked for it, and the cost of a restart is that
    someone requests a new one.
    """

    def __init__(self, *, ttl: int = CODE_TTL_SECONDS,
                 max_attempts: int = MAX_ATTEMPTS,
                 min_interval: int = MIN_SECONDS_BETWEEN_SENDS) -> None:
        self.ttl = ttl
        self.max_attempts = max_attempts
        self.min_interval = min_interval
        self._pending: dict[str, PendingCode] = {}
        self._lock = threading.Lock()

    def _get(self, username: str) -> PendingCode | None:
        entry = self._pending.get(username)
        if entry is None:
            return None
        if entry.expired:
            del self._pending[username]
            return None
        return entry

    def can_send(self, username: str) -> int:
        """Seconds to wait before another send, or 0 if it may go now."""
        with self._lock:
            entry = self._get(username)
            if entry is None:
                return 0
            elapsed = time.time() - entry.sent_at
            if elapsed >= self.min_interval:
                return 0
            return int(self.min_interval - elapsed) + 1

    def issue(self, username: str, channel: str,
              destination: str = "") -> tuple[str, PendingCode]:
        """Create and remember a code. Returns it so the caller can send it."""
        code = new_code()
        entry = PendingCode(
            username=username, channel=channel, code_hash=_hash_code(username, code),
            expires_at=time.time() + self.ttl, sent_at=time.time(),
            destination=destination)
        with self._lock:
            self._pending[username] = entry
        return code, entry

    def mark_failed_send(self, username: str) -> None:
        """Drop a code whose delivery failed.

        Otherwise the person waits for a message that was never sent while a
        valid code sits in memory, and the next attempt is refused as a
        resend.
        """
        with self._lock:
            self._pending.pop(username, None)

    def verify(self, username: str, supplied: str) -> tuple[bool, str, PendingCode | None]:
        """(ok, reason, entry). Consumes the code on success."""
        text = "".join(str(supplied or "").split())
        with self._lock:
            entry = self._get(username)
            if entry is None:
                return False, "沒有進行中的驗證碼，請重新要求一組", None
            if not text.isdigit() or len(text) != CODE_DIGITS:
                return False, f"驗證碼應該是 {CODE_DIGITS} 位數", entry
            entry.attempts += 1
            if entry.attempts > self.max_attempts:
                del self._pending[username]
                return False, "嘗試次數過多，這組驗證碼已失效，請重新要求", None
            if not hmac.compare_digest(entry.code_hash, _hash_code(username, text)):
                left = self.max_attempts - entry.attempts
                return False, f"驗證碼不正確（還可以試 {max(0, left)} 次）", entry
            # Success: consume it. A one-time code that survives its use is not
            # one-time.
            del self._pending[username]
            return True, "ok", entry

    def cancel(self, username: str) -> None:
        with self._lock:
            self._pending.pop(username, None)

    def snapshot(self) -> dict:
        with self._lock:
            return {u: {"channel": e.channel, "seconds_left": e.seconds_left,
                        "attempts": e.attempts}
                    for u, e in self._pending.items()}


# ---------------------------------------------------------------------------
# Delivering a code
# ---------------------------------------------------------------------------
def send_code(notifier, code: str, *, channel: str, username: str,
              email_to: str = "", ttl: int = CODE_TTL_SECONDS) -> SendResult:
    """Deliver one code over one channel.

    The message says what it is for and what to do if it was not expected. A
    code arriving with no context is one people forward to whoever asks.
    """
    minutes = ttl // 60
    body = (
        f"你的 okam-watch 登入驗證碼是：\n\n"
        f"    {code}\n\n"
        f"{minutes} 分鐘內有效，只能使用一次。\n\n"
        f"如果不是你本人正在登入（帳號：{username}），"
        f"請忽略這則訊息，並考慮更改密碼。"
    )
    title = "okam-watch 登入驗證碼"

    if channel == "telegram":
        result = notifier._telegram(f"{title}\n\n{body}", None)
        return SendResult(result.ok, "telegram", result.detail)
    if channel == "email":
        if not email_to:
            return SendResult(False, "email", "這個帳號沒有設定 email 位址")
        result = notifier._smtp(title, body, None)
        return SendResult(result.ok, "email", result.detail)
    return SendResult(False, channel, f"不支援的通道：{channel}")


def available_channels(notifier, account) -> list[str]:
    """Which code channels this deployment can actually deliver on.

    Reported rather than assumed: offering a channel that cannot send produces
    a login page that promises a code and never delivers one.
    """
    status = dict(notifier.channel_status())
    out = []
    if "not configured" not in status.get("telegram", "not configured"):
        out.append("telegram")
    if "not configured" not in status.get("email", "not configured"):
        if getattr(account, "email", ""):
            out.append("email")
    return out
