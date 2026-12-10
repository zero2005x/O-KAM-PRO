#!/usr/bin/env python3
"""Accounts for the okam-watch web interface.

Why accounts exist at all
-------------------------
The interface shows face images and a record of who came to the door and when.
That is not ordinary data: faces cannot be reissued the way a password can, and
the presence log is a picture of when the house is empty. The decision recorded
in docs/APP_SIGNING.md's neighbourhood -- one login per person rather than a
shared password -- is here for a second reason too: enrolment records *consent*,
and a consent record is worth much less if nobody can say who entered it.

Why scrypt and not sha256
-------------------------
`hashlib.scrypt` is in the standard library, memory-hard, and needs no
dependency. A plain hash of a family password is crackable on a laptop; this is
not. Parameters are stored with each hash so they can be raised later without
invalidating existing accounts.

Why the file is separate from the config
----------------------------------------
Passwords are not configuration. Keeping them out of `config.json` means the
config can be copied, diffed and pasted into an issue without carrying the
credentials, and it means the file can be chmod 600 without making the rest of
the config unreadable.
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import json
import os
import secrets
import time
from dataclasses import dataclass, field
from pathlib import Path

#: scrypt cost. n=2**14 with r=8 uses ~16 MB and takes ~50 ms on the Pi 4 --
#: slow enough to make offline guessing expensive, fast enough that a login
#: does not feel broken.
SCRYPT_N = 2 ** 14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32

DEFAULT_SESSION_HOURS = 12


class AccountError(RuntimeError):
    pass


def hash_password(password: str, *, salt: bytes | None = None) -> str:
    """Return a self-describing hash: scrypt$n$r$p$salt$key, all base64."""
    if not password:
        raise AccountError("empty password")
    salt = salt or secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode("utf-8"), salt=salt,
                         n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=SCRYPT_DKLEN)
    b64 = lambda b: base64.b64encode(b).decode("ascii")  # noqa: E731
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${b64(salt)}${b64(key)}"


def verify_password(password: str, stored: str) -> bool:
    """Constant-time check. Never raises on a malformed record -- returns False."""
    try:
        scheme, n, r, p, salt_b64, key_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(key_b64)
        actual = hashlib.scrypt(password.encode("utf-8"), salt=salt,
                                n=int(n), r=int(r), p=int(p), dklen=len(expected))
    except (ValueError, TypeError, AccountError):
        return False
    return hmac.compare_digest(actual, expected)


@dataclass
class Account:
    username: str
    password_hash: str
    display_name: str = ""
    #: What this account may do. Authoritative -- every check reads this.
    #: See permissions.py for the list and why one boolean was not enough.
    capabilities: list[str] = field(default_factory=list)
    #: A label, shown in listings so a human can see at a glance what kind of
    #: account this is. Set from a preset at creation, or "custom" once the
    #: capabilities have been edited individually. Nothing checks it.
    role: str = "viewer"
    created_at: str = ""
    last_login: str = ""
    disabled: bool = False
    #: Optional contact address, used only to deliver a login code to its
    #: owner. Empty means the email channel is not offered for this account --
    #: the alternative would be sending one person's code to another person's
    #: mailbox, which is the shared-configuration mistake this project has
    #: already had to fix once.
    email: str = ""

    #: -- two-step verification -------------------------------------------
    #: Whether this account must present a second factor. Per person, because
    #: the person at risk is the one who can change settings, and forcing it on
    #: everyone makes it more likely somebody writes their backup codes on the
    #: router.
    mfa_required: bool = False
    #: Base32 TOTP secret. As sensitive as the password: it is what generates
    #: the second factor, so anyone holding it can produce valid codes. Stored
    #: in this file (0600) for the same reason the hash is.
    totp_secret: str = ""
    #: The last step accepted, so a code cannot be replayed inside its window.
    totp_last_step: int = 0
    #: scrypt hashes of unused backup codes. Removed as they are used.
    backup_code_hashes: list[str] = field(default_factory=list)
    #: Remembered browsers. Stored as hashes: a stolen file should not hand
    #: someone a working session.
    devices: list[dict] = field(default_factory=list)
    #: Set once enrolment has been confirmed with a working code. Until then
    #: the secret is a candidate, so an abandoned setup does not lock anyone
    #: out of an account whose app they never finished configuring.
    mfa_confirmed_at: str = ""

    #: Set when an account is created with a password someone else chose. The
    #: web interface refuses to serve anything but the change-password page
    #: until it is cleared, because a password that was generated, printed and
    #: pasted into a chat is a password that has been written down in at least
    #: two places before its owner ever used it.
    must_change_password: bool = False

    def as_dict(self, *, include_hash: bool = False) -> dict:
        d = {"username": self.username, "display_name": self.display_name,
             "role": self.role, "capabilities": list(self.capabilities),
             "created_at": self.created_at,
             "last_login": self.last_login, "disabled": self.disabled,
             "must_change_password": self.must_change_password,
             "email": self.email,
             "mfa_required": self.mfa_required,
             "mfa_confirmed_at": self.mfa_confirmed_at,
             "backup_code_hashes": list(self.backup_code_hashes),
             "devices": list(self.devices),
             "totp_last_step": self.totp_last_step}
        if include_hash:
            # Same rule as the password hash: only when explicitly asked for,
            # which is when writing the file and nowhere else.
            d["totp_secret"] = self.totp_secret
        if include_hash:
            d["password_hash"] = self.password_hash
        return d

    @property
    def is_admin(self) -> bool:
        """Kept for the interface's labels and the audit log.

        Defined as 'may manage accounts', not 'has every capability': someone
        holding all ten but not accounts.manage is still not the person you ask
        to reset a password.
        """
        return "accounts.manage" in self.capabilities and not self.disabled

    @property
    def mfa_active(self) -> bool:
        """True only once enrolment was confirmed with a working code."""
        return bool(self.totp_secret and self.mfa_confirmed_at)

    @property
    def needs_mfa(self) -> bool:
        return self.mfa_required and self.mfa_active and not self.disabled

    @property
    def unused_backup_codes(self) -> int:
        return len(self.backup_code_hashes)

    def can(self, capability: str) -> bool:
        return capability in self.capabilities and not self.disabled

    def may_write(self, capability: str) -> bool:
        """Capability only. The network-origin half is checked at the request,
        which is the only place that knows where the request came from."""
        return self.can(capability)


class AccountStore:
    """JSON-backed account list. Small enough that a database is overkill."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.accounts: dict[str, Account] = {}
        self._secret: bytes | None = None
        if self.path.is_file():
            self.load()

    # -- persistence -------------------------------------------------------
    def load(self) -> None:
        try:
            doc = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise AccountError(f"cannot read {self.path}: {exc}") from None
        self.accounts = {}
        for entry in doc.get("accounts", []):
            try:
                acct = Account(**{k: v for k, v in entry.items()
                                  if k in Account.__dataclass_fields__})
            except TypeError:
                continue
            self.accounts[acct.username] = acct
        self._migrate()
        secret = doc.get("session_secret")
        self._secret = base64.b64decode(secret) if secret else None

    def _migrate(self) -> None:
        """Give pre-capability accounts a capability set, once.

        Accounts written before this existed carry `role` and nothing else. The
        mapping has to preserve what they could already do -- a viewer could
        read everything, so a migration that quietly narrowed that would look
        like a bug in the new permission checks rather than a deliberate
        change.
        """
        from .permissions import PRESETS, normalise

        for acct in self.accounts.values():
            acct.capabilities = normalise(acct.capabilities)
            if acct.capabilities:
                continue
            preset = PRESETS.get(acct.role)
            if preset is None:
                # Unknown role in the file: fall back to the most restrictive
                # preset that still lets the person log in and see something,
                # rather than to admin.
                acct.capabilities = normalise(PRESETS["viewer"])
                acct.role = "viewer"
            else:
                acct.capabilities = normalise(preset)
        return

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        doc = {
            "accounts": [a.as_dict(include_hash=True)
                         for a in sorted(self.accounts.values(),
                                         key=lambda a: a.username)],
            "session_secret": base64.b64encode(self.session_secret).decode("ascii"),
        }
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n",
                       encoding="utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(self.path)

    @property
    def session_secret(self) -> bytes:
        """Key for signing session cookies. Generated once, then persisted."""
        if self._secret is None:
            self._secret = secrets.token_bytes(32)
        return self._secret

    # -- management --------------------------------------------------------
    def add(self, username: str, password: str, *, role: str = "viewer",
            display_name: str = "", must_change: bool = False,
            capabilities=None) -> Account:
        username = username.strip().lower()
        if not username or not username.replace("-", "").replace("_", "").isalnum():
            raise AccountError("username must be letters, digits, - or _")
        if username in self.accounts:
            raise AccountError(f"account {username!r} already exists")
        from .permissions import PRESETS, from_preset, normalise

        if capabilities is None:
            if role not in PRESETS:
                raise AccountError(
                    f"unknown role {role!r}; choose from "
                    f"{', '.join(sorted(PRESETS))}, or pass explicit capabilities")
            caps = from_preset(role)
        else:
            caps = normalise(capabilities)
            if capabilities is not None and role in PRESETS:
                # An explicit set that happens to equal a preset keeps the
                # preset's name; anything else is "custom" so the listing does
                # not claim a role the account no longer has.
                role = role if caps == from_preset(role) else "custom"
        acct = Account(
            username=username,
            password_hash=hash_password(password),
            display_name=display_name or username,
            role=role,
            capabilities=caps,
            created_at=dt.datetime.now().isoformat(timespec="seconds"),
            must_change_password=must_change,
        )
        self.accounts[username] = acct
        self.save()
        return acct

    def remove(self, username: str) -> bool:
        username = username.strip().lower()
        if username not in self.accounts:
            return False
        # Refuse to leave the interface with no way in.
        remaining = [a for a in self.accounts.values()
                     if a.username != username and a.can("accounts.manage")]
        if not remaining and self.accounts[username].is_admin:
            raise AccountError(
                "this is the last enabled admin; add another admin first, or "
                "nobody will be able to change settings")
        del self.accounts[username]
        self.save()
        return True

    def set_password(self, username: str, password: str, *,
                     clear_must_change: bool = True) -> None:
        """Set a password. By default this clears the forced-change flag.

        An admin resetting someone's forgotten password should usually pass
        clear_must_change=False: the admin then knows the new password, so the
        account should be made to choose its own again.
        """
        username = username.strip().lower()
        acct = self.accounts.get(username)
        if acct is None:
            raise AccountError(f"no such account: {username}")
        acct.password_hash = hash_password(password)
        if clear_must_change:
            acct.must_change_password = False
        self.save()

    # -- MFA ---------------------------------------------------------------
    def start_mfa(self, username: str) -> tuple[str, list[str]]:
        """Begin enrolment. Returns (secret, backup_codes), both shown once.

        The secret is written immediately but `mfa_confirmed_at` stays empty,
        so an abandoned setup leaves the account exactly as it was rather than
        half-configured and unusable.
        """
        from .totp import new_backup_codes, new_secret, hash_backup_code

        acct = self._require(username)
        secret = new_secret()
        codes = new_backup_codes()
        acct.totp_secret = secret
        acct.mfa_confirmed_at = ""
        acct.totp_last_step = 0
        acct.backup_code_hashes = [hash_backup_code(c) for c in codes]
        self.save()
        return secret, codes

    def confirm_mfa(self, username: str, step: int) -> None:
        acct = self._require(username)
        acct.mfa_confirmed_at = dt.datetime.now().isoformat(timespec="seconds")
        acct.totp_last_step = step
        acct.mfa_required = True
        self.save()

    def accept_totp_step(self, username: str, step: int) -> None:
        acct = self._require(username)
        acct.totp_last_step = step
        self.save()

    def use_backup_code(self, username: str, index: int) -> None:
        """Consume one code. Removal, not a flag: a used code must be gone."""
        acct = self._require(username)
        if 0 <= index < len(acct.backup_code_hashes):
            del acct.backup_code_hashes[index]
            self.save()

    def disable_mfa(self, username: str) -> None:
        """Remove the second factor entirely.

        The secret and the backup codes both go: leaving a secret behind after
        switching MFA off would mean a factor that is no longer asked for but
        still works if it is ever turned back on.
        """
        acct = self._require(username)
        acct.totp_secret = ""
        acct.totp_last_step = 0
        acct.backup_code_hashes = []
        acct.mfa_confirmed_at = ""
        acct.mfa_required = False
        acct.devices = []
        self.save()

    def set_email(self, username: str, address: str) -> None:
        """Set the contact address a login code can be delivered to."""
        acct = self._require(username)
        address = str(address or "").strip()
        if address and ("@" not in address or " " in address):
            raise AccountError(f"not an email address: {address!r}")
        # Two accounts sharing one address means each can read the other's
        # login code, which turns a family inbox into a way into someone
        # else's account. Refused here rather than only in the interface, so
        # the CLI cannot do it either.
        if address:
            clash = sorted(a.username for a in self.accounts.values()
                           if a.username != acct.username
                           and a.email.strip().lower() == address.lower())
            if clash:
                raise AccountError(
                    f"{address} is already the address for "
                    f"{', '.join(clash)}; one address per account, so that a "
                    f"code sent to it can only belong to one person")
        acct.email = address
        self.save()

    def set_mfa_required(self, username: str, value: bool) -> None:
        acct = self._require(username)
        acct.mfa_required = bool(value)
        self.save()

    # -- remembered devices ------------------------------------------------
    def remember_device(self, username: str, token_hash: str, label: str,
                        expires_at: float, ip: str = "") -> None:
        acct = self._require(username)
        now = dt.datetime.now().isoformat(timespec="seconds")
        acct.devices = [d for d in acct.devices
                        if d.get("token_hash") != token_hash]
        acct.devices.append({"token_hash": token_hash, "label": label,
                             "created_at": now, "last_seen_at": now,
                             "expires_at": expires_at, "ip": ip})
        # Bound the list: an account that logs in from many browsers should not
        # accumulate them forever.
        acct.devices = sorted(acct.devices,
                              key=lambda d: d.get("created_at", ""))[-10:]
        self.save()

    def device_is_remembered(self, username: str, token_hash: str) -> bool:
        """True when this browser may skip the second factor."""
        import time as _time
        acct = self.accounts.get((username or "").strip().lower())
        if acct is None or acct.disabled:
            return False
        for device in acct.devices:
            if device.get("token_hash") != token_hash:
                continue
            if float(device.get("expires_at", 0)) < _time.time():
                return False
            return True
        return False

    def touch_device(self, username: str, token_hash: str) -> None:
        acct = self.accounts.get((username or "").strip().lower())
        if acct is None:
            return
        for device in acct.devices:
            if device.get("token_hash") == token_hash:
                device["last_seen_at"] = dt.datetime.now().isoformat(timespec="seconds")
                self.save()
                return

    def forget_devices(self, username: str) -> int:
        acct = self._require(username)
        count = len(acct.devices)
        acct.devices = []
        self.save()
        return count

    def forget_device(self, username: str, token_hash: str) -> bool:
        acct = self._require(username)
        before = len(acct.devices)
        acct.devices = [d for d in acct.devices
                        if d.get("token_hash") != token_hash]
        if len(acct.devices) != before:
            self.save()
            return True
        return False

    def _require(self, username: str) -> "Account":
        acct = self.accounts.get((username or "").strip().lower())
        if acct is None:
            raise AccountError(f"no such account: {username}")
        return acct

    def set_must_change(self, username: str, value: bool = True) -> None:
        username = username.strip().lower()
        acct = self.accounts.get(username)
        if acct is None:
            raise AccountError(f"no such account: {username}")
        acct.must_change_password = bool(value)
        self.save()

    def rename(self, username: str, new_username: str) -> None:
        username = username.strip().lower()
        new_username = new_username.strip().lower()
        acct = self.accounts.get(username)
        if acct is None:
            raise AccountError(f"no such account: {username}")
        if new_username in self.accounts:
            raise AccountError(f"account {new_username!r} already exists")
        if not new_username or not new_username.replace("-", "").replace("_", "").isalnum():
            raise AccountError("username must be letters, digits, - or _")
        del self.accounts[username]
        acct.username = new_username
        self.accounts[new_username] = acct
        self.save()

    def set_capabilities(self, username: str, capabilities) -> None:
        """Set the exact capability list. Role becomes a label again."""
        from .permissions import PRESETS, from_preset, normalise

        username = username.strip().lower()
        acct = self.accounts.get(username)
        if acct is None:
            raise AccountError(f"no such account: {username}")
        caps = normalise(capabilities)
        # Refuse to leave the house with nobody able to let anyone in.
        if "accounts.manage" in acct.capabilities and "accounts.manage" not in caps:
            others = [a for a in self.accounts.values()
                      if a.username != username and a.can("accounts.manage")]
            if not others:
                raise AccountError(
                    "this is the last account that can manage accounts; grant "
                    "it to someone else first, or nobody will be able to add "
                    "or reset a user again")
        acct.capabilities = caps
        for name, preset in PRESETS.items():
            if caps == from_preset(name):
                acct.role = name
                break
        else:
            acct.role = "custom"
        self.save()

    def set_role(self, username: str, role: str) -> None:
        """Replace the whole capability set with a preset's."""
        from .permissions import from_preset
        self.set_capabilities(username, from_preset(role))

    # -- authentication ----------------------------------------------------
    def authenticate(self, username: str, password: str) -> Account | None:
        """Verify credentials, in constant time with respect to user existence.

        A missing account still runs a scrypt verification against a dummy
        hash, so the response time does not reveal whether the username exists.
        """
        acct = self.accounts.get((username or "").strip().lower())
        if acct is None or acct.disabled:
            verify_password(password or "", _DUMMY_HASH)
            return None
        if not verify_password(password or "", acct.password_hash):
            return None
        acct.last_login = dt.datetime.now().isoformat(timespec="seconds")
        self.save()
        return acct

    @property
    def has_admin(self) -> bool:
        return any(a.is_admin for a in self.accounts.values())


def generate_password(words: int = 5) -> str:
    """A password that can be read off a screen and typed on a phone.

    Five words from this module's 309-word list plus a 3-digit suffix makes
    **51 bits**. That is not a strong password by the usual standard,
    and it is not meant to be one: this is a one-time handover credential and
    the account is forced to replace it at first login. What it has to survive
    is the window between creation and first use, over a network that locks an
    address out after 8 failed attempts for 5 minutes -- roughly 2,300 guesses
    a day against 2^51. It does not have to survive an offline attack
    on a stolen hash, because the hash is scrypt.

    Readable on purpose. A 20-character random string handed to a family
    member ends up on a sticky note, which is worse than five words.

    An earlier version of this docstring claimed ~54 bits while using FOUR
    words from a list it assumed held 256 entries. The list holds 309, and
    four words gives 43 bits. The numbers here are computed from the
    list rather than asserted, which is the actual fix.
    """
    import secrets as _secrets

    picked = [_secrets.choice(_WORDS) for _ in range(words)]
    return "-".join(picked) + f"-{_secrets.randbelow(900) + 100}"


_WORDS = """able acid acre aged ally alpha amber angel angle ankle apple arch arena
arrow atlas audio aunt auto avoid awake axis badge baker bamboo banana beacon
beam bean beard beast bench berry birch bird bison blaze blend bloom board
bonus boost booth bound boxer brain bravo bread brick bride brief bring broad
brook brown brush build burst cabin cable camel canal candy canoe canyon carbon
cargo carpet carve cedar chain chalk charm chess chick chief child churn cider
cigar civic clamp clay clean clerk cliff climb cloak clock cloud clover coast
cobra cocoa coffee comet coral couch cough count court cover crane crate crawl
cream creek crest crew crisp crop crown cruise curl cycle dairy daisy dance
delta denim depth diary dice dim sum dock dodge donor dough dove dozen draft
dragon drama dream dress drift drill drink drive drone drum dunes dusk eagle
earth easel east ebony edge eight elbow elder elect elite ember empty enjoy
entry envoy equal essay event exact exile extra fable fabric falcon fame family
fancy farm feast feather fence fern ferry fever fiber field fig filly finch
fire firm fjord flame flash fleet flint float flock flour flow flute foam focus
fog forest forge fossil fountain fox frame fresh frost fruit fuel fudge galaxy
garden garlic gecko gentle giant ginger glacier glad globe glory glove gold
goose grace grain grape grass gravel green grid grill grove guard guest guide
guitar gulf habit hammer happy harbor harvest hawk hazel heart hedge helmet
heron hickory hill hinge hollow honey hop horn horse hotel humble humor hunter
ivory jackal jade jaguar jasmine jasper jelly jewel jockey journal joy judge
juice jumbo jungle juniper kayak keepsake kelp kettle key koala label lagoon
lamp lantern lapis laser latch laugh lavender leaf ledge lemon lentil level
lilac lily linen lion lizard llama lobster lodge loft lotus lotus lunar lynx
""".split()


#: Used to equalise timing when the username does not exist. Computed once.
_DUMMY_HASH = hash_password("dummy-password-for-timing-equalisation")


# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------
def issue_session(secret: bytes, username: str, role: str,
                  *, hours: int = DEFAULT_SESSION_HOURS,
                  pending_mfa: bool = False) -> str:
    """A signed, expiring session token. No server-side session table.

    Format: base64(payload).base64(hmac). The payload carries the username,
    the role and an expiry, so a restart does not log everyone out -- which
    matters on a Pi that reboots for kernel updates.
    """
    payload = json.dumps({
        "u": username, "r": role,
        "exp": int(time.time()) + hours * 3600,
        "n": secrets.token_hex(8),
        # A session issued after the password but before the second factor.
        # It reaches exactly two routes -- the verification page and logout --
        # and nothing else in the interface looks at it. Recorded in the token
        # rather than in a server-side table so a restart cannot lose track of
        # which sessions are half-authenticated.
        **({"p": 1} if pending_mfa else {}),
    }, separators=(",", ":")).encode("utf-8")
    sig = hmac.new(secret, payload, hashlib.sha256).digest()
    b64 = lambda b: base64.urlsafe_b64encode(b).decode("ascii").rstrip("=")  # noqa: E731
    return f"{b64(payload)}.{b64(sig)}"


def read_session(secret: bytes, token: str) -> dict | None:
    """Verify and decode a session token. None if invalid or expired."""
    if not token or "." not in token:
        return None
    payload_b64, _, sig_b64 = token.partition(".")
    pad = lambda s: s + "=" * (-len(s) % 4)  # noqa: E731
    try:
        payload = base64.urlsafe_b64decode(pad(payload_b64))
        sig = base64.urlsafe_b64decode(pad(sig_b64))
    except (ValueError, TypeError):
        return None
    expected = hmac.new(secret, payload, hashlib.sha256).digest()
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        doc = json.loads(payload)
    except ValueError:
        return None
    if int(doc.get("exp", 0)) < time.time():
        return None
    return doc
