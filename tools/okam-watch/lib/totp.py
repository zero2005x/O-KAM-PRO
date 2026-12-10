#!/usr/bin/env python3
"""TOTP (RFC 6238) and one-time backup codes.

Why TOTP and not a code by Telegram or email
--------------------------------------------
A code delivered over the same channel as the alerts is not a second factor:
whoever reads the alerts reads the code. TOTP lives in a separate device, works
with no network, and needs no HTTPS -- which matters here, because the
interface is plain HTTP on a LAN address and WebAuthn is therefore unavailable.

Implemented against the standard library. `hmac` and `hashlib` are all RFC 6238
needs, and pyotp would be a dependency carried by a device that may never see
the internet again.

What is deliberately strict
---------------------------
* **Replay.** A code stays valid for its whole 30-second window, so one seen
  over a shoulder or read from a log can be used twice. The last accepted step
  is remembered per account and a code from that step or earlier is refused.
* **Skew.** One step either side, not more. The Pi's clock was measured at
  +0.10 s against the workstation; a wider window would buy nothing and cost
  security.
* **Comparison.** `hmac.compare_digest`, not `==`. A timing side channel on a
  6-digit code is a real thing.

Backup codes are stored as scrypt hashes, because that is what they are: a
password that works once.
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import secrets
import struct
import time
from dataclasses import dataclass

#: RFC 6238 defaults, and what every authenticator app assumes.
DIGITS = 6
PERIOD = 30

#: How many steps either side of "now" are accepted. One step is the usual
#: allowance for a clock that is a few seconds out and a human typing slowly.
SKEW_STEPS = 1

#: Backup codes: how many, and how long. 10 characters from a 32-symbol
#: alphabet is 50 bits, against an attack that needs online access, is rate
#: limited, and gets one use per code.
BACKUP_CODE_COUNT = 10
BACKUP_CODE_LENGTH = 10
_BACKUP_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # no I O 0 1


# ---------------------------------------------------------------------------
# Secrets
# ---------------------------------------------------------------------------
def new_secret(length: int = 20) -> str:
    """A base32 secret, no padding. 20 bytes is what RFC 4226 recommends and
    what every authenticator app accepts without complaint."""
    return base64.b32encode(secrets.token_bytes(length)).decode("ascii").rstrip("=")


def normalise_secret(secret: str) -> str:
    """Accept what a human typed: spaces, lowercase, missing padding."""
    text = "".join(str(secret).split()).upper().replace("-", "")
    return text.rstrip("=")


def _decode_secret(secret: str) -> bytes:
    text = normalise_secret(secret)
    padding = "=" * (-len(text) % 8)
    try:
        return base64.b32decode(text + padding, casefold=True)
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"not a base32 secret: {exc}") from None


# ---------------------------------------------------------------------------
# Codes
# ---------------------------------------------------------------------------
def code_at(secret: str, *, at: float | None = None, step: int | None = None,
            digits: int = DIGITS, period: int = PERIOD) -> str:
    """The TOTP code for a given moment (or step). Used by the verifier and
    by the tests; the interface never needs to generate one."""
    key = _decode_secret(secret)
    if step is None:
        at = time.time() if at is None else at
        step = int(at // period)
    digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    truncated = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(truncated % (10 ** digits)).zfill(digits)


def current_step(*, at: float | None = None, period: int = PERIOD) -> int:
    return int((time.time() if at is None else at) // period)


def seconds_remaining(*, at: float | None = None, period: int = PERIOD) -> int:
    """How long the current code is still good for. Shown to the operator,
    because a code that expires mid-typing looks like a wrong code."""
    now = time.time() if at is None else at
    return period - int(now % period)


def current_code(secret: str, *, at: float | None = None) -> str:
    """The code for right now. Only used by tests -- the service verifies,
    it does not generate."""
    return code_at(secret, at=at)


@dataclass
class VerifyResult:
    ok: bool
    step: int | None = None
    reason: str = ""
    #: True when the code was accepted but the clock is at the edge of the
    #: window, which is worth telling the operator about before it becomes a
    #: lockout.
    used_skew: bool = False


def verify(secret: str, supplied: str, *, last_step: int | None = None,
           at: float | None = None, digits: int = DIGITS,
           period: int = PERIOD, skew: int = SKEW_STEPS) -> VerifyResult:
    """Check a code, refusing a replay of the previously accepted step.

    `last_step` is what the caller stored from the previous successful
    verification for this account. Without it a code is valid for its whole
    window every time it is presented.
    """
    text = "".join(str(supplied or "").split())
    if not text:
        return VerifyResult(False, reason="沒有輸入驗證碼")
    if not text.isdigit():
        return VerifyResult(False, reason="驗證碼只能是數字")
    if len(text) != digits:
        return VerifyResult(False, reason=f"驗證碼應該是 {digits} 位數")
    try:
        _decode_secret(secret)
    except ValueError as exc:
        return VerifyResult(False, reason=str(exc))

    now_step = current_step(at=at, period=period)
    for delta in range(-skew, skew + 1):
        step = now_step + delta
        if step < 0:
            continue
        expected = code_at(secret, step=step, digits=digits, period=period)
        if not hmac.compare_digest(expected, text):
            continue
        if last_step is not None and step <= last_step:
            return VerifyResult(
                False, step=step,
                reason="這個驗證碼已經用過了，請等 App 顯示下一個")
        return VerifyResult(True, step=step, used_skew=delta != 0)
    return VerifyResult(False, reason="驗證碼不正確")


# ---------------------------------------------------------------------------
# otpauth URI and QR
# ---------------------------------------------------------------------------
def provisioning_uri(secret: str, account: str, *,
                     issuer: str = "okam-watch", digits: int = DIGITS,
                     period: int = PERIOD) -> str:
    """The URI an authenticator app expects, per the Key URI Format.

    Label and issuer are percent-encoded: an account name with a space or a
    non-ASCII character in it otherwise produces a URI some apps reject, and
    the failure looks like a wrong secret rather than a malformed string.
    """
    from urllib.parse import quote

    label = quote(f"{issuer}:{account}", safe="")
    params = (f"secret={normalise_secret(secret)}&issuer={quote(issuer, safe='')}"
              f"&algorithm=SHA1&digits={digits}&period={period}")
    return f"otpauth://totp/{label}?{params}"


# ---------------------------------------------------------------------------
# Backup codes
# ---------------------------------------------------------------------------
def new_backup_codes(count: int = BACKUP_CODE_COUNT) -> list[str]:
    """Readable one-time codes. Ambiguous characters are left out.

    I, O, 0 and 1 are excluded: these get read off a screen and typed, often
    under some pressure, and a wrong character is indistinguishable from a
    wrong code.
    """
    out = []
    while len(out) < count:
        code = "".join(secrets.choice(_BACKUP_ALPHABET)
                       for _ in range(BACKUP_CODE_LENGTH))
        if code not in out:
            out.append(code)
    return out


def normalise_backup_code(code: str) -> str:
    return "".join(str(code or "").split()).upper().replace("-", "")


def hash_backup_code(code: str) -> str:
    """Same treatment as a password. These are passwords that work once."""
    from .accounts import hash_password
    return hash_password(normalise_backup_code(code))


def verify_backup_code(supplied: str, hashes: list[str]) -> int | None:
    """Return the index of the matching unused code, or None.

    Every hash is checked even after a match, so the time taken does not reveal
    which position matched -- or, when nothing matches, that nothing did.
    """
    from .accounts import verify_password
    candidate = normalise_backup_code(supplied)
    if not candidate:
        return None
    found = None
    for index, stored in enumerate(hashes):
        if verify_password(candidate, stored) and found is None:
            found = index
    return found


# ---------------------------------------------------------------------------
# Remembered devices
# ---------------------------------------------------------------------------
def new_device_token() -> str:
    return secrets.token_urlsafe(32)


def hash_device_token(token: str) -> str:
    """SHA-256, not scrypt.

    A device token is 256 bits of randomness that we generated, so there is no
    guessing to slow down -- unlike a password or a backup code, which a human
    chose from a small space. scrypt here would cost ~50 ms on the Pi for every
    request carrying a cookie, to defend against an attack that does not exist.
    """
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@dataclass
class Device:
    label: str
    token_hash: str
    created_at: str
    expires_at: float
    last_seen_at: str = ""
    ip: str = ""

    @property
    def expired(self) -> bool:
        return time.time() > self.expires_at

    @property
    def expires_in_days(self) -> int:
        return max(0, int((self.expires_at - time.time()) // 86400))

    def as_dict(self, *, include_hash: bool = False) -> dict:
        d = {"label": self.label, "created_at": self.created_at,
             "expires_at": self.expires_at, "last_seen_at": self.last_seen_at,
             "ip": self.ip}
        if include_hash:
            d["token_hash"] = self.token_hash
        return d


def device_label(user_agent: str) -> str:
    """A short human label from a User-Agent. Only ever displayed as text."""
    text = str(user_agent or "")
    for needle, name in (("iPhone", "iPhone"), ("iPad", "iPad"),
                         ("Android", "Android"), ("Windows", "Windows"),
                         ("Macintosh", "Mac"), ("Linux", "Linux"),
                         ("Firefox", "Firefox"), ("Edg/", "Edge"),
                         ("Chrome", "Chrome"), ("Safari", "Safari")):
        if needle in text:
            for other, other_name in (("Firefox", "Firefox"), ("Edg/", "Edge"),
                                      ("Chrome", "Chrome"),
                                      ("Safari", "Safari")):
                if other in text and other != needle:
                    return f"{name} · {other_name}"
            return name
    return "未知裝置"


def default_expiry(days: int = 30) -> float:
    return time.time() + days * 86400


def expiry_text(expires_at: float) -> str:
    return dt.datetime.fromtimestamp(expires_at).strftime("%Y-%m-%d")
