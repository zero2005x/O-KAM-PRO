#!/usr/bin/env python3
"""okam-secret-scan.py — block the classes of secret that have actually leaked here.

Why this exists
---------------
Credentials reached this repository twice: once as a cloud account password, and
once as live cloud session credentials (`authkey` / `token` request headers)
together with the home Wi-Fi WPA2 key. The 2026-09-16 scrub removed them and the
repository was recreated, but cleaning up is treating the symptom: nothing
stopped the next paste. `docs/FILE_INDEX.md` §8.1 recorded exactly that gap.

What it catches
---------------
The classes that leaked, not "secrets" in the abstract:

* camera UIDs (`AAC1…`) and transport UIDs (`VSTK…`)
* cloud account uids and owner / mongo-style ids
* cloud session credentials — `authkey`, `token` and friends, as a header, a
  JSON field or a query parameter, plus bearer tokens and JWTs
* Wi-Fi PSK / WPA keys and SSIDs
* LAN / Wi-Fi / Tailscale IP addresses (RFC 1918 plus the RFC 6598 range
  Tailscale uses)
* MAC addresses
* phone and other device adb serials
* password literals (`password=`, `pwd=`, `passwd=`)

It does **not** print, log or store the value it matched. A finding names the
file, the line and the class; printing the secret into a terminal or a CI log is
the thing this tool exists to prevent.

What it deliberately does not fire on
-------------------------------------
The scrub's placeholders. Every identifier the scrub replaced is written as an
angle-bracket token — `<CAMERA_UID>`, `<SESSION_TOKEN>`, `<PI_TAILSCALE_IP>`,
`<WIFI_SSID>`, `@MC-<UID_PREFIX_7>`, … (`docs/FILE_INDEX.md` §8.1) — and this
scanner masks those spans before matching, so documentation that quotes them
passes. Template variables (`$PWD`, `${TOKEN}`, `{password}`, `%s`, `%VAR%`) and
redaction words (`changeme`, `xxxx`, `redacted`) are treated the same way: the
check exists to catch a value, never a name. A check people have to bypass with
`--no-verify` is worse than no check at all.

Usage
-----
    okam-secret-scan.py --staged        # what the next commit would write (default)
    okam-secret-scan.py --all           # every tracked file
    okam-secret-scan.py --files A B     # specific paths
    okam-secret-scan.py --self-test     # synthetic fixtures: catches X, passes Y

Exit status: 0 clean, 1 findings, 2 usage or environment error.

Bypass (deliberate, loud, documented)
-------------------------------------
`OKAM_SECRET_SCAN_ALLOW='reason'` lets a finding through and prints a banner
naming the reason and the number of findings that were not blocked. The default
is safe: with the variable unset nothing is skipped. `git commit --no-verify`
also skips the hook, but it leaves no trace in the commit output, which is why
the env var exists as the *documented* route.

Dependency-free: Python 3 standard library only, so the hook cannot fail for
environmental reasons.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

EXIT_CLEAN = 0
EXIT_FINDINGS = 1
EXIT_ERROR = 2

BYPASS_ENV = "OKAM_SECRET_SCAN_ALLOW"

#: Committed exceptions. A finding is allowed only when this file lists its
#: (path, rule) pair. Anything else fails the commit, so a bypass cannot be
#: ambient: loosening the gate requires writing a file that lands in history.
ALLOWLIST_PATH = "tools/secret-scan/okam-secret-allowlist.json"

#: The emergency escape hatch is bounded. `OKAM_SECRET_SCAN_ALLOW` on its own
#: does nothing; it also needs this file to say how many findings may pass.
#: Default is zero, i.e. the variable alone can never open the gate -- an
#: `export` left over in one shell must not silently approve a later commit.
BYPASS_BUDGET_PATH = "tools/secret-scan/okam-secret-bypass-budget.json"
BYPASS_AUDIT_DIR = ".okam-secret-scan"

#: Files larger than this are skipped: the listing index and the diff scan above
#: are about text, and a multi-megabyte file is a binary artefact.
MAX_BYTES = 8 * 1024 * 1024

# ---------------------------------------------------------------------------
# Masking: what counts as "not a value"
# ---------------------------------------------------------------------------
# A NUL is used as the mask so masked spans keep their length (findings still
# report the right column) and no rule can match inside them.
MASK_CHAR = "\x00"

#: The scrub's placeholder convention. Matches <CAMERA_UID>, <SESSION_TOKEN>,
#: <PI_TAILSCALE_IP>, <你的裝置密碼>, <bot token> and the <...> in
#: `set_wifi.cgi?ssid=<...>&`.
#:
#: The first character after `<` must be a letter, an underscore or a CJK
#: character -- i.e. it must look like a *name*. HTML/XML markup does not:
#: `<!-- ... -->`, `</a>`, `<!DOCTYPE html>`, `<?xml ... ?>`. That exclusion is
#: load-bearing, not cosmetic: masking a whole line as "a placeholder" hides
#: every secret on it, and `<!-- the camera is AAC1.... -->` is exactly where a
#: real identifier gets parked "for the reader". Measured 2026-09-25 -- the
#: unanchored form swallowed such a line whole and the scan reported clean.
ANGLE_PLACEHOLDER = re.compile(r"<[A-Za-z_\u4e00-\u9fff][^<>\n]{0,120}>")

#: Template variables: ${VAR}, $VAR, {password}, {cfg['password']}, %(name)s,
#: %s, %VAR%. A brace group containing ':' is excluded on purpose — that is a
#: JSON object, which must stay visible to the JSON rules.
TEMPLATE_VAR = re.compile(
    r"\$\{[^}\n]{0,120}\}"
    r"|\$[A-Za-z_][A-Za-z0-9_]*"
    r"|\{[^{}\n:]{0,120}\}"
    r"|%\([A-Za-z_][A-Za-z0-9_]*\)[sdrf]"
    r"|%[sdrf]"
    r"|%[A-Za-z_][A-Za-z0-9_]*%"
)

#: Whole values that are names, markers or nothing at all. These are the words
#: that appear on the right-hand side of `password =`, `token:` and friends when
#: the right-hand side is *code* or a template rather than a secret.
EXEMPT_VALUES = {
    "", "...", "..", ".", "-", "--", "?", "n/a", "na", "none", "null", "nil",
    "true", "false", "yes", "no", "on", "off", "empty", "unset", "unknown",
    "auto", "default", "value", "var", "env", "argv", "arg", "string", "str",
    "int", "bool", "bytes", "dict", "list", "obj", "object", "prompt", "input",
    "password", "passwd", "pwd", "token", "authkey", "secret", "key",
    "username", "user", "email", "ssid", "psk", "serial", "uid", "did", "xyz",
    "abcdef", "123456",  # base-10 counting and alphabet runs are placeholders
    "1234567890", "0123456789",
}

#: Counting runs that mark the end of a placeholder or a test fixture.
COUNTING_SUFFIX = re.compile(r"(?:12345678|1234567|123456|12345|1234|0123456789|9876543210)$")

#: Substrings that mark a value as a placeholder even when it is longer. Case
#: insensitive; `hunter2-not-a-real-password` in a test fixture is the shape
#: this is for.
EXEMPT_SUBSTRINGS = (
    "placeholder", "redacted", "changeme", "change-me", "changethis",
    "example", "dummy", "not-a-real", "notareal", "not_a_real", "test-only",
    "testonly", "fake-", "fake_", "sample", "your-", "your_", "insert-",
    "insert_", "fillme", "fill-me", "fill_in", "todo", "fixme", "xxxx", "****",
    "changeme",
)

#: Characters that mean the right-hand side is an expression rather than a
#: literal: calls, subscripts, quotes, operators, type annotations (`String?`),
#: comments, separators.
EXPRESSION_CHARS = set(" \t(){}[]$%<>=;,\"'`\\?")

#: A bare word, and a dotted attribute path. Both usually name code rather than
#: carry a value; [is_literal] tells the two cases apart.
BARE_WORD = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
ATTRIBUTE_PATH = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)+$")


def mask_line(line: str) -> str:
    """Blank out everything that is a name, a placeholder or an expression."""
    masked = list(line)

    def blank(match: re.Match) -> None:
        for i in range(match.start(), min(match.end(), len(masked))):
            masked[i] = MASK_CHAR

    for pattern in (ANGLE_PLACEHOLDER, TEMPLATE_VAR):
        for match in pattern.finditer(line):
            blank(match)
    return "".join(masked)


def _strip_quotes(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'`":
        return value[1:-1]
    return value


def is_placeholder(value: str) -> bool:
    """True when a captured value is a placeholder, not a secret."""
    raw = value.strip()
    lowered = raw.lower()
    if MASK_CHAR in raw:
        return True
    if lowered in EXEMPT_VALUES:
        return True
    if lowered.strip("\"'`") in EXEMPT_VALUES:
        return True
    if any(marker in lowered for marker in EXEMPT_SUBSTRINGS):
        return True
    # A value that ends in a counting run (`boss-pass-12345`, `…-123456`) is a
    # template or a test fixture. The exact values are in EXEMPT_VALUES; this
    # covers them as a suffix of a longer value, which is how they are written.
    if COUNTING_SUFFIX.search(lowered):
        return True
    # A run of x's, stars, dots or dashes is a redaction, not a value.
    if re.fullmatch(r"[xX*#.\-_]{2,}", raw):
        return True
    return False


def is_literal(value: str, minimum: int) -> bool:
    """True when `value` is a literal secret of at least `minimum` characters.

    Deliberately strict: the cost of a false positive on documentation is a
    bypassed hook, which is worse than the occasional near miss. Anything
    holding an operator or a bracket is an expression, and both `cfg.password`
    and a bare `currentPassword` name code rather than a value.

    An unquoted bare word is only accepted when it carries a digit or a symbol,
    because `password = devicePwd` is a reference while `psk=Mi8Home` is a
    value. The cost is a miss on a short digit-free literal such as
    `password=admin`; that is the trade this check makes on purpose.
    """
    raw = value.strip()
    quoted = len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'`"
    text = _strip_quotes(raw)
    if len(text) < minimum:
        return False
    if is_placeholder(text):
        return False
    if any(char in EXPRESSION_CHARS for char in text):
        return False
    if ATTRIBUTE_PATH.match(text):
        return False
    if BARE_WORD.match(text) and not quoted and not any(c.isdigit() for c in text):
        return False
    return True


def is_private_ipv4(text: str) -> bool:
    """RFC 1918 / RFC 6598 / link-local addresses: the LAN classes that leaked.

    Loopback, the unspecified address and multicast are not secrets and are used
    throughout the documentation, so they are excluded. A CIDR block such as
    `100.64.0.0/10` is a range definition rather than a host address; the caller
    checks for the slash before calling this.
    """
    try:
        octets = [int(part) for part in text.split(".")]
    except ValueError:
        return False
    if len(octets) != 4 or any(part > 255 for part in octets):
        return False
    a, b = octets[0], octets[1]
    if a == 10:
        return True                      # 10.0.0.0/8
    if a == 172 and 16 <= b <= 31:
        return True                      # 172.16.0.0/12
    if a == 192 and b == 168:
        return True                      # 192.168.0.0/16
    if a == 100 and 64 <= b <= 127:
        return True                      # 100.64.0.0/10 — Tailscale / RFC 6598
    if a == 169 and b == 254:
        return True                      # 169.254.0.0/16
    return False


# ---------------------------------------------------------------------------
# The rules
# ---------------------------------------------------------------------------
class Rule:
    """One class of secret.

    `pattern` must expose the candidate value as the group `value`; rules that
    flag a whole token (a MAC, an address, an id) expose it that way too, so
    every rule goes through the same "is this a placeholder?" gate.

    `generic` marks a rule that recognises a *shape* rather than a context. No
    rule is generic today — the shape-based serial rule was removed after it
    produced ten false positives and caught nothing — but the mechanism stays
    because it is what keeps a future shape rule from shouting over a context
    rule that already named the same value.
    """

    def __init__(
        self, name: str, why: str, pattern: str, minimum: int = 1, check=None, generic=False
    ):
        self.name = name
        self.why = why
        self.regex = re.compile(pattern)
        self.minimum = minimum
        self.check = check
        self.generic = generic

    def spans(self, masked: str) -> list:
        """Character spans of the values this rule recognises in `masked`."""
        found = []
        for match in self.regex.finditer(masked):
            value = match.group("value")
            if self.check is not None:
                ok = self.check(value, match, masked)
            else:
                ok = is_literal(value, self.minimum)
            if ok:
                found.append(match.span("value"))
        return found


def _ipv4_check(value: str, match: re.Match, masked: str) -> bool:
    end = match.end("value")
    if end < len(masked) and masked[end] == "/":
        return False                      # a CIDR block, not a host address
    return is_private_ipv4(value)


def _owner_id_check(value: str, match: re.Match, masked: str) -> bool:
    # A 24-character hex run is a mongo ObjectId. `\b` already keeps it out of
    # longer hashes (SHA-1 is 40, SHA-256 is 64), so only the all-same-character
    # cases need dropping.
    return len(set(value)) > 3


def _token_check(value: str, match: re.Match, masked: str) -> bool:
    return is_literal(value, 16)


RULES = [
    Rule(
        "camera-uid",
        "camera UID (did) — replaced by <CAMERA_UID> in the 2026-09-16 scrub",
        r"(?<![A-Za-z0-9])AAC1(?P<value>[A-Z0-9]{6,})(?![A-Za-z0-9])",
        minimum=6,
    ),
    Rule(
        "transport-uid",
        "P2P transport UID — replaced by <UID>/<CAMERA_UID> in the scrub",
        r"(?<![A-Za-z0-9])VSTK(?P<value>[A-Z0-9]{6,})(?![A-Za-z0-9])",
        minimum=6,
    ),
    Rule(
        "account-uid",
        "cloud account / admin uid — replaced by <ACCOUNT_UID>/<ADMIN_UID>",
        r"(?i)(?<![A-Za-z0-9_])(?:admin_uid|account_uid|userid|user_id|uid)"
        r"[\"']?\s*[:=]\s*[\"']?(?P<value>\d{6,})",
    ),
    Rule(
        "owner-id",
        "cloud owner id (mongo ObjectId) — replaced by <OWNER_ID>",
        r"(?<![0-9a-fA-F])(?P<value>[0-9a-f]{24})(?![0-9a-fA-F])",
        check=_owner_id_check,
    ),
    Rule(
        "cloud-session-credential",
        "cloud session credential (authkey / token / bearer) — replaced by "
        "<SESSION_TOKEN>",
        r"(?i)(?<![A-Za-z0-9_])(?:authkey|auth_key|authtoken|session_?token"
        r"|access_?token|api_?token|gateway_?token|gw_?token|refresh_?token"
        r"|x-auth-token|token)\s*[\"']?\s*[:=]\s*[\"']?(?P<value>[^\s\"',;)}\]]+)",
        check=_token_check,
    ),
    Rule(
        "cloud-session-credential",
        "bearer token in an Authorization header",
        r"(?i)\bbearer\s+(?P<value>[A-Za-z0-9._~+/=-]{16,})",
    ),
    Rule(
        "cloud-session-credential",
        "JSON Web Token (three base64url segments)",
        r"(?<![A-Za-z0-9_-])(?P<value>eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"
        r"\.[A-Za-z0-9_-]{8,})",
    ),
    Rule(
        "wifi-psk",
        "Wi-Fi PSK / WPA key — the home WPA2 key leaked here once",
        r"(?i)(?<![A-Za-z0-9_])(?:wpa_?psk|wpapsk|psk_?key|pre_?shared_?key"
        r"|wpa_?key|wpa_?passphrase|wifi_?psk|psk)\s*[\"']?\s*[:=]\s*"
        r"[\"']?(?P<value>[^\s\"',;)}\]]+)",
        minimum=8,
    ),
    Rule(
        "wifi-ssid",
        "Wi-Fi SSID — replaced by <WIFI_SSID>/<AP_SSID> in the scrub",
        r"(?i)(?<![A-Za-z0-9_])(?:wifi_?ssid|ap_?ssid|essid|ssid)\s*[\"']?\s*[:=]\s*"
        r"[\"']?(?P<value>[^\s\"',;)}\]]+)",
        minimum=4,
    ),
    Rule(
        "lan-ip",
        "LAN / Wi-Fi / Tailscale IP address — replaced by <CAMERA_IP>, <PI_IP>, "
        "<PI_TAILSCALE_IP>, <GATEWAY_IP>, …",
        r"(?<![\d.])(?P<value>(?:\d{1,3}\.){3}\d{1,3})(?![\d.])",
        check=_ipv4_check,
    ),
    Rule(
        "mac-address",
        "MAC address — replaced by <CAMERA_MAC> in the scrub",
        # Exactly six octets: a 32-octet SHA-256 fingerprint is a certificate
        # hash, not a MAC, and the documentation quotes one.
        r"(?<![0-9A-Fa-f:])(?P<value>(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2})"
        r"(?![0-9A-Fa-f:])",
        check=lambda value, match, masked: len(set(value.replace(":", "").lower())) > 2,
    ),
    Rule(
        "device-serial",
        "device adb serial — replaced by <SERIAL>/<GLASSES_SERIAL> in the scrub",
        r"(?i)(?<![A-Za-z0-9_])(?:android_serial|adb_serial|device_serial"
        r"|serial_?number|serial_?no|serialno|serial)\s*[\"']?\s*[:=]\s*"
        r"[\"']?(?P<value>[A-Za-z0-9._:-]{8,})",
        minimum=8,
    ),
    Rule(
        "device-serial",
        "adb serial passed to `adb -s`",
        r"(?i)\badb(?:\.exe)?\s+-s\s+[\"']?(?P<value>[A-Za-z0-9._:-]{8,})",
        minimum=8,
    ),
    # There is deliberately no "12+ uppercase alphanumerics" shape rule here.
    # It was tried and it fired on an uppercase MD5 digest, an uppercase SHA-256
    # digest, a base32 TOTP secret, SVG path data (`M0,12H24V0H12Z`), a
    # ScienceDirect PII and a government-site path segment — ten false positives
    # and not one serial. A serial is caught where it is used: `serial=`,
    # `ANDROID_SERIAL=`, `adb -s`. A bare serial in prose is a miss this check
    # accepts rather than one it papered over with noise.
    Rule(
        "password-literal",
        "password literal — the cloud account password leaked here once",
        # `pass` alone is not a key here: `"PASS: Annex-B flags…"` in a decoder
        # probe is a sentence, not a credential, and it was the one false
        # positive that made a key-based rule unusable.
        r"(?i)(?<![A-Za-z0-9_])(?:password|passwd|pwd|loginpass|loginpas"
        r"|device_?password|camera_?pwd|device_?pwd|wifi_?pwd|smtp_?password)"
        r"[\"']?\s*[:=]\s*[\"']?(?P<value>[^\s\"',;)}\]]+)",
        minimum=5,
    ),
]


# ---------------------------------------------------------------------------
# Scanning
# ---------------------------------------------------------------------------
class Finding:
    def __init__(self, path: str, line: int, cls: str, why: str):
        self.path = path
        self.line = line
        self.cls = cls
        self.why = why

    def render(self) -> str:
        return f"  {self.path}:{self.line}  [{self.cls}] {self.why}"


def _overlaps(span, spans) -> bool:
    return any(span[0] < other[1] and other[0] < span[1] for other in spans)


def scan_text(text: str, path: str) -> list:
    """Findings in `text`. The matched value is never kept, only its position."""
    findings = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        masked = mask_line(line)
        specific, generic = [], []
        for rule in RULES:
            spans = rule.spans(masked)
            if spans:
                (generic if rule.generic else specific).append((rule, spans))

        # A shape rule must not shadow a context rule on the same value: it only
        # speaks for the values no context rule claimed.
        claimed = [span for _rule, spans in specific for span in spans]
        reported = set()
        for rule, spans in specific + [
            (rule, [span for span in spans if not _overlaps(span, claimed)])
            for rule, spans in generic
        ]:
            if not spans or rule.name in reported:
                continue
            reported.add(rule.name)
            findings.append(Finding(path, number, rule.name, rule.why))
    return findings


def looks_binary(data: bytes) -> bool:
    return b"\x00" in data[:8192]


def scan_blob(data: bytes, path: str) -> list:
    if looks_binary(data):
        return []
    return scan_text(data.decode("utf-8", "replace"), path)


def scan_file(path: Path, display: str) -> list:
    try:
        if path.stat().st_size > MAX_BYTES:
            return []
        return scan_blob(path.read_bytes(), display)
    except OSError as exc:
        print(f"secret-scan: cannot read {display}: {exc}", file=sys.stderr)
        return []


# ---------------------------------------------------------------------------
# Repository access
# ---------------------------------------------------------------------------
class GitError(RuntimeError):
    pass


def git(*args: str, text: bool = False):
    result = subprocess.run(
        ["git", *args], capture_output=True, check=False,
        text=text, encoding="utf-8" if text else None,
    )
    if result.returncode != 0:
        detail = (result.stderr or b"").decode("utf-8", "replace") if not text else result.stderr
        raise GitError(f"git {' '.join(args)}: {detail.strip()}")
    return result.stdout


def repo_root() -> Path:
    return Path(git("rev-parse", "--show-toplevel", text=True).strip())


def staged_paths() -> list:
    """Paths staged for the next commit, added/copied/modified/renamed."""
    out = git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z").decode(
        "utf-8", "replace"
    )
    return [path for path in out.split("\x00") if path]


def tracked_paths() -> list:
    out = git("ls-files", "-z").decode("utf-8", "replace")
    return [path for path in out.split("\x00") if path]


def staged_blob(path: str) -> bytes:
    """The exact content the commit would write — not the working tree."""
    return git("show", f":{path}")


#: The scanner's own sources name every class it looks for, and the self-test
#: fixtures are secrets *on purpose*. Repository scans skip those exact paths —
#: an exclusion by resolved path, not by a pattern, so every other file is still
#: scanned. `--files` deliberately bypasses this list: running the scanner over
#: its own source is how the claim "it does not fire on itself" is checked.
SELF_EXCLUDED = ("tools/secret-scan/okam-secret-scan.py",)


def is_self_excluded(display: str) -> bool:
    return display.replace(os.sep, "/") in SELF_EXCLUDED


def scan_staged() -> tuple:
    findings, scanned, skipped = [], 0, []
    for path in staged_paths():
        if is_self_excluded(path):
            skipped.append(path)
            continue
        data = staged_blob(path)
        if looks_binary(data):
            skipped.append(path)
            continue
        findings += scan_blob(data, path)
        scanned += 1
    return findings, scanned, skipped


def scan_tracked() -> tuple:
    findings, scanned, skipped = [], 0, []
    for path in tracked_paths():
        if is_self_excluded(path):
            skipped.append(path)
            continue
        data = staged_blob(path)
        if looks_binary(data):
            skipped.append(path)
            continue
        findings += scan_blob(data, path)
        scanned += 1
    return findings, scanned, skipped


def scan_paths(paths: list) -> tuple:
    findings, skipped = [], []
    for raw in paths:
        path = Path(raw)
        if not path.is_file():
            skipped.append(raw)
            continue
        if path.stat().st_size > MAX_BYTES or looks_binary(path.read_bytes()[:8192]):
            skipped.append(raw)
            continue
        findings += scan_file(path, raw)
    return findings, len(paths) - len(skipped), skipped


# ---------------------------------------------------------------------------
# Self-test
# ---------------------------------------------------------------------------
#: Every synthetic value is assembled from parts instead of being written as one
#: literal. The scanner scans itself (`okam-secret-scan.py --files <this file>`) and
#: a whole literal secret here would be reported by its own rules; splitting the
#: values keeps this file clean by construction rather than by an exclusion
#: nobody can see. Marker: every value carries FIXTURE so no reader can mistake
#: it for a live credential.
FIXTURE = "FIXTURE"


def _fake_mac() -> str:
    return ":".join(["02", "1a", "2b", "3c", "4d", "5e"])


def _fake_ip(*octets: str) -> str:
    return ".".join(octets)


def _fake_uid() -> str:
    """Eleven digits, assembled: see the note above [FIXTURE]."""
    return "1" + "0" * 9 + "1"


def _fake_object_id() -> str:
    """Twenty-four hex characters, assembled for the same reason."""
    return "0123456789abcdef" + "01234567"


def self_test_fixtures() -> dict:
    """name -> (content, expected classes). An empty set means "must pass"."""
    session = FIXTURE + "TOKEN0123456789AB"
    return {
        # --- one catch case per leaked class -------------------------------
        "camera-uid.env": (f"CAMERA_DID=AAC1{FIXTURE}000001\n", {"camera-uid"}),
        # Regression (2026-09-25): a secret parked inside an HTML comment used
        # to be masked away as "an angle placeholder" and reported clean.
        # Markdown comments are exactly where an identifier gets tucked away.
        "camera-uid.comment": (
            f"<!-- the camera is AAC1{FIXTURE}000009 -->\n",
            {"camera-uid"},
        ),
        "transport-uid.env": (f"P2P_UID=VSTK{FIXTURE}000002\n", {"transport-uid"}),
        "account-uid.json": (
            '{"admin_uid": ' + _fake_uid() + "}\n",
            {"account-uid"},
        ),
        "owner-id.json": (
            '{"owner": "' + _fake_object_id() + '"}\n',
            {"owner-id"},
        ),
        "session-headers.txt": (
            f"authkey: {session}\n",
            {"cloud-session-credential"},
        ),
        "session.json": (
            f'{{"token": "{session}"}}\n',
            {"cloud-session-credential"},
        ),
        "session-bearer.txt": (
            f"Authorization: Bearer {session}\n",
            {"cloud-session-credential"},
        ),
        "wifi-psk.conf": (f"psk={FIXTURE}PSK88776655\n", {"wifi-psk"}),
        "wifi-ssid.conf": (f"ssid={FIXTURE}-NET-5G\n", {"wifi-ssid"}),
        "lan-ip.txt": (f"camera at {_fake_ip('192', '168', '99', '99')}\n", {"lan-ip"}),
        "tailscale-ip.txt": (
            f"pi at {_fake_ip('100', '101', '7', '7')}\n",
            {"lan-ip"},
        ),
        "mac.txt": (f"camera mac {_fake_mac()}\n", {"mac-address"}),
        "adb-serial.sh": (
            f"ANDROID_SERIAL={FIXTURE}SERIAL0001\n",
            {"device-serial"},
        ),
        "serial-token.txt": (
            f"serial: {FIXTURE}1234ABCD\n",
            {"device-serial"},
        ),
        "adb-s-device.sh": (
            f"adb -s {FIXTURE}1234ABCD install app.apk\n",
            {"device-serial"},
        ),
        "password.env": (f"password={FIXTURE}PASSWORD01\n", {"password-literal"}),
        "pwd.txt": (f"pwd={FIXTURE}PWD99887766\n", {"password-literal"}),
        # --- false-positive guards: legitimate content that must pass -------
        "placeholders.md": (
            "# Scrub placeholders (docs/FILE_INDEX.md 8.1)\n"
            "Camera UID `<CAMERA_UID>`, account `<ACCOUNT_UID>` / `<ADMIN_UID>`,\n"
            "owner `<OWNER_ID>`, device `<DEVICE_NAME>`, phone `<SERIAL>`,\n"
            "glasses `<GLASSES_SERIAL>`, camera AP `<CAMERA_AP_IP>`, phone\n"
            "`<PHONE_IP>`, Pi `<PI_IP>`, Tailscale `<PI_TAILSCALE_IP>`, gateway\n"
            "`<GATEWAY_IP>`, campus `<CAMPUS_IP>`, camera `<CAMERA_IP>`, MAC\n"
            "`<CAMERA_MAC>`, home SSID `<WIFI_SSID>`, AP `@MC-<UID_PREFIX_7>`,\n"
            "`<VENDOR_DEFAULT_PW>`, `<VENDOR_AP_PW>`, `<AP_SSID>`, session\n"
            "`<SESSION_TOKEN>`.\n"
            'config: {"wifi_ssid": "<WIFI_SSID>", "psk": "<VENDOR_AP_PW>"}\n'
            "camera at <CAMERA_IP>:8080, mac <CAMERA_MAC>\n",
            set(),
        ),
        "expressions.py": (
            "token = os.environ['OKAM_TOKEN']\n"
            "authkey = session.authkey\n"
            "password = cfg.get('password')\n"
            'headers = {**CLIENT, "token": tok, "uid": str(uid)}\n'
            'h = {"authkey": auth, "token": tok}\n'
            'payload = {"userid": userid, "password": md5(cfg["password"])}\n'
            'url = f"{API}/login/token?userid={uid}&password={pw}"\n'
            'url = f"/login/token?userid=0&password="\n'
            'sh = "ANDROID_SERIAL=xyz adb devices"\n'
            'cmd = ["admin_uid", str(uid)]\n'
            'psk = os.environ.get("OKAM_WIFI_PSK")\n'
            'ssid = cfg.get("ssid")\n'
            "pwd = $CAMERA_PWD\n"
            "password=${OKAM_PASSWORD}\n"
            'password = "%(password)s"\n'
            "host = %HOST%\n",
            set(),
        ),
        "template.json": (
            '{\n  "ssid": "your-ssid",\n  "psk": "changeme",\n'
            '  "token": "<SESSION_TOKEN>",\n  "password": "",\n'
            '  "authkey": "xxxx",\n  "owner": "redacted",\n'
            '  "serial": "TODO",\n  "admin_uid": null\n}\n',
            set(),
        ),
        # A comment containing only placeholders and prose must still pass --
        # the fix above must not turn ordinary HTML/markdown comments into hits.
        "comments.md": (
            "# Notes\n<!-- see docs/FILE_INDEX.md 8.1 for <CAMERA_UID> -->\n"
            "<!-- the identifier is <CAMERA_UID>, never a raw value -->\n"
            "<!DOCTYPE html>\n<?xml version=\"1.0\"?>\n",
            set(),
        ),
        "benign.txt": (
            "Temurin JDK 21.0.12.1+1, WSL2 6.6.87.2-microsoft-standard-WSL2\n"
            "netmask 255.255.255.0, listen 127.0.0.1:8787, bind 0.0.0.0\n"
            "Tailscale range 100.64.0.0/10 and 192.168.0.0/16 for the LAN\n"
            "documentation address 192.0.2.10 (RFC 5737)\n"
            "certificate SHA-256 fingerprint "
            "AB:CD:EF:01:23:45:67:89:AB:CD:EF:01:23:45:67:89:"
            "AB:CD:EF:01:23:45:67:89:AB:CD:EF:01:23:45:67:89\n"
            "keys named SHA256, WPA2PSK and HTTP404 are not secrets\n"
            "adb -s <SERIAL> install -r app-debug.apk\n"
            "url http://user=admin&pwd=%s&loginuse=admin\n"
            "the token header is documented in docs/PROTOCOL.md\n"
            "reply contains \"token\": \"...\" and \"authkey\": \"\"\n"
            "3.0.35 firmware, port 8080, camera did is AAC1-****\n",
            set(),
        ),
    }


def fixtures_failed(failures: list) -> int:
    """How many *fixture* checks failed (gate checks report separately)."""
    return sum(1 for f in failures if not f.startswith("gate:"))


def run_gate_self_test(directory: Path, verbose: bool) -> list:
    """Exercise the exception gate in a throwaway repository.

    Five properties, each of which was a real failure mode before 2026-09-25:

    1. an undeclared finding blocks;
    2. a declared (path, rule) pair passes;
    3. a *different* rule on a declared path still blocks -- an exception must not
       become a blanket pass for the whole file;
    4. the escape variable alone does nothing (an `export` left in a shell must
       not approve a later commit);
    5. with a declared budget it passes, is capped by it, and is logged.

    Run in a temporary repo so the real repository's allowlist is never touched.
    """
    import shutil
    import subprocess as sp

    failures: list = []
    sandbox = Path(tempfile.mkdtemp(prefix="okam-scan-gate-"))
    try:
        def run(args, env=None):
            base = {**os.environ, **(env or {})}
            base.pop(BYPASS_ENV, None)
            if env and BYPASS_ENV in env:
                base[BYPASS_ENV] = env[BYPASS_ENV]
            return sp.run([sys.executable, str(Path(__file__).resolve()), *args],
                          cwd=sandbox, capture_output=True, text=True, env=base)

        def write_allowlist(entries):
            (sandbox / "tools/secret-scan").mkdir(parents=True, exist_ok=True)
            (sandbox / ALLOWLIST_PATH).write_text(
                json.dumps({"entries": entries}), encoding="utf-8")

        def check(label: str, ok: bool, detail: str = ""):
            if ok:
                if verbose:
                    print(f"  gate: {label:<46} ok")
            else:
                failures.append(f"gate: {label}: {detail}")
                if verbose:
                    print(f"  gate: {label:<46} FAIL — {detail}")

        sp.run(["git", "init", "-q", "-b", "main"], cwd=sandbox, capture_output=True)
        sp.run(["git", "config", "user.email", "self-test@local"], cwd=sandbox,
               capture_output=True)
        sp.run(["git", "config", "user.name", "self-test"], cwd=sandbox,
               capture_output=True)
        uid = f"AAC1{FIXTURE}000001"
        (sandbox / "mine.txt").write_text(f"did={uid}\n", encoding="utf-8")
        (sandbox / "mine.txt").write_text(
            f"did={uid}\npassword={FIXTURE}PASSWORD01\n", encoding="utf-8")
        sp.run(["git", "add", "mine.txt"], cwd=sandbox, capture_output=True)

        # 1. undeclared -> blocked
        result = run(["--staged"])
        check("undeclared finding blocks", result.returncode == EXIT_FINDINGS,
              f"exit={result.returncode}")

        # 2/3. declaring (path, rule) covers only that rule
        write_allowlist([{"path": "mine.txt", "rule": "camera-uid",
                          "reason": "self-test declaration of a synthetic value"}])
        result = run(["--staged"])
        check("declared rule passes, other rule still blocks",
              result.returncode == EXIT_FINDINGS and "password-literal" in result.stderr,
              f"exit={result.returncode}")

        # 4. the escape variable alone must not open the gate
        result = run(["--staged"], env={BYPASS_ENV: "self-test reason"})
        check("escape variable alone cannot approve",
              result.returncode == EXIT_FINDINGS and "no\nbudget" not in result.stdout,
              f"exit={result.returncode}")

        # 5. with a declared budget it passes, and the use is logged
        (sandbox / BYPASS_BUDGET_PATH).write_text('{"budget": 1}', encoding="utf-8")
        result = run(["--staged"], env={BYPASS_ENV: "self-test reason"})
        log = sandbox / ".git/okam-secret-scan/bypass-audit.log"
        check("budgeted escape passes and is logged",
              result.returncode == EXIT_CLEAN and log.is_file() and "self-test reason" in log.read_text(),
              f"exit={result.returncode} log={log.is_file()}")
        shutil.rmtree(sandbox / "tools/secret-scan", ignore_errors=True)

        # 6. malformed allowlist fails closed with EXIT_ERROR, not "no exceptions"
        (sandbox / "tools/secret-scan").mkdir(parents=True, exist_ok=True)
        (sandbox / ALLOWLIST_PATH).write_text('{"entries": [{"path": "x"}]}', encoding="utf-8")
        result = run(["--staged"])
        check("malformed allowlist fails closed",
              result.returncode == EXIT_ERROR, f"exit={result.returncode}")

        # 7. unknown rule is rejected (a renamed rule must not silently exempt)
        write_allowlist([{"path": "mine.txt", "rule": "no-such-rule",
                          "reason": "a rule that does not exist in this scanner"}])
        result = run(["--staged"])
        check("unknown rule name fails closed",
              result.returncode == EXIT_ERROR, f"exit={result.returncode}")
    finally:
        shutil.rmtree(sandbox, ignore_errors=True)
    return failures


def run_self_test(verbose: bool = True) -> int:
    fixtures = self_test_fixtures()
    failures = []
    with tempfile.TemporaryDirectory(prefix="okam-secret-scan-") as tmp:
        directory = Path(tmp)
        for name, (content, expected) in sorted(fixtures.items()):
            path = directory / name
            path.write_text(content, encoding="utf-8")
            found = scan_text(content, name)
            classes = {finding.cls for finding in found}
            if classes == expected:
                verdict = "pass" if not expected else "caught " + ",".join(sorted(classes))
            else:
                verdict = (
                    "FAIL — expected "
                    + (",".join(sorted(expected)) if expected else "no finding")
                    + ", got "
                    + (",".join(sorted(classes)) if classes else "no finding")
                )
                failures.append(f"{name}: {verdict}")
            if verbose:
                print(f"  {name:<22} {verdict}")

        gate_failures = run_gate_self_test(directory, verbose)
        failures.extend(gate_failures)

    fixture_failures = fixtures_failed(failures)
    print()
    print(f"self-test: {len(fixtures) - fixture_failures}/{len(fixtures)} "
          f"fixtures behaved as expected")
    print(f"self-test: exception-gate checks "
          f"{'all passed' if not gate_failures else f'{len(gate_failures)} FAILED'}")
    if failures:
        for failure in failures:
            print(f"  {failure}", file=sys.stderr)
        return EXIT_FINDINGS
    return EXIT_CLEAN


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def load_allowlist() -> tuple:
    """(entries, errors). Missing file is not an error -- it means no exceptions."""
    path = Path(ALLOWLIST_PATH)
    if not path.is_file():
        return [], []
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [], [f"{ALLOWLIST_PATH}: {exc}"]
    if not isinstance(doc, dict):
        return [], [f"{ALLOWLIST_PATH}: top level must be an object"]
    entries = doc.get("entries")
    if not isinstance(entries, list):
        return [], [f"{ALLOWLIST_PATH}: 'entries' must be a list"]

    known = {rule.name for rule in RULES}
    errors, out = [], []
    for i, entry in enumerate(entries):
        where = f"{ALLOWLIST_PATH}: entries[{i}]"
        if not isinstance(entry, dict):
            errors.append(f"{where}: must be an object")
            continue
        missing = [k for k in ("path", "rule", "reason") if not entry.get(k)]
        if missing:
            errors.append(f"{where}: missing {', '.join(missing)}")
            continue
        rule = entry["rule"]
        if rule not in known:
            errors.append(f"{where}: unknown rule {rule!r} (the rule was renamed or removed)")
            continue
        reason = entry["reason"]
        if len(str(reason).strip()) < 20:
            errors.append(f"{where}: 'reason' must be a real sentence, not {reason!r}")
            continue
        out.append({
            "path": str(entry["path"]).replace(os.sep, "/"),
            "rule": rule,
            "lines": sorted(int(n) for n in entry.get("lines", [])),
            "reason": str(reason).strip(),
        })
    return out, errors


def audit_dir() -> Path:
    """Where bypass use is recorded. Kept inside .git so it never gets committed."""
    try:
        gitdir = Path(git("rev-parse", "--git-dir", text=True).strip())
    except (GitError, FileNotFoundError):
        gitdir = Path(".git")
    return gitdir / "okam-secret-scan"


def write_audit(record: dict) -> Path | None:
    """Append one JSON line per bypass. Returns the file, or None if unwritable."""
    directory = audit_dir()
    try:
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / "bypass-audit.log"
        with target.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        return target
    except OSError:
        return None


def bypass_budget() -> int:
    """How many findings the emergency variable may pass. 0 unless declared."""
    path = Path(BYPASS_BUDGET_PATH)
    if not path.is_file():
        return 0
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        return max(0, int(doc.get("budget", 0)))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return 0


def report(findings: list, scanned: int, skipped: list, source: str) -> int:
    if not findings:
        print(f"secret-scan: clean — {scanned} file(s) scanned in {source}")
        if skipped:
            print(f"secret-scan: {len(skipped)} path(s) skipped (binary, missing or self)")
        return EXIT_CLEAN

    entries, errors = load_allowlist()
    if errors:
        print(f"secret-scan: {ALLOWLIST_PATH} is not usable:", file=sys.stderr)
        for error in errors:
            print(f"  {error}", file=sys.stderr)
        print(
            "secret-scan: refusing to guess. A malformed exception list must fail "
            "closed, never fall back to 'no exceptions' or 'all exceptions'.",
            file=sys.stderr,
        )
        return EXIT_ERROR

    declared = {(entry["path"], entry["rule"]) for entry in entries}
    exempt, undeclared = [], []
    for finding in findings:
        (exempt if (finding.path, finding.cls) in declared else undeclared).append(finding)

    if exempt:
        print(
            f"secret-scan: {len(exempt)} finding(s) covered by {ALLOWLIST_PATH} "
            f"({len(declared)} declared exception(s)):",
            file=sys.stderr,
        )
        for entry in entries:
            hit = sum(1 for f in exempt if (f.path, f.cls) == (entry["path"], entry["rule"]))
            if hit:
                print(f"  [allowed] {entry['rule']:<24} {entry['path']} ({hit}) "
                      f"— {entry['reason']}", file=sys.stderr)

    if not undeclared:
        print(
            f"secret-scan: clean — {scanned} file(s) scanned in {source}"
            + (f", {len(exempt)} allowed by {ALLOWLIST_PATH}" if exempt else ""),
        )
        if skipped:
            print(f"secret-scan: {len(skipped)} path(s) skipped (binary, missing or self)")
        return EXIT_CLEAN

    print(f"secret-scan: {len(undeclared)} undeclared finding(s) in {source}", file=sys.stderr)
    for finding in undeclared:
        print(finding.render(), file=sys.stderr)
    print(
        "secret-scan: the matched values were deliberately NOT printed — open the "
        "lines above and replace each one with the matching placeholder from "
        "docs/FILE_INDEX.md §8.1",
        file=sys.stderr,
    )

    reason = os.environ.get(BYPASS_ENV, "").strip()
    budget = bypass_budget()
    if reason and budget and len(undeclared) <= budget:
        record = {
            "time": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "reason": reason,
            "findings": len(undeclared),
            "budget": budget,
            "source": source,
            "paths": sorted({f"{f.path}:{f.line}[{f.cls}]" for f in undeclared}),
        }
        target = write_audit(record)
        print(
            f"secret-scan: EMERGENCY BYPASS by {BYPASS_ENV}='{reason}' — "
            f"{len(undeclared)} of {budget} budgeted finding(s) NOT blocked. "
            f"This commit will contain them.",
            file=sys.stderr,
        )
        print(
            f"secret-scan: logged to {target}" if target
            else "secret-scan: WARNING — the audit log could not be written",
            file=sys.stderr,
        )
        return EXIT_CLEAN

    if reason and not budget:
        print(
            f"secret-scan: {BYPASS_ENV} is set but {BYPASS_BUDGET_PATH} declares no "
            f"budget, so the escape hatch stays shut. An exported variable alone must "
            f"not approve a commit.",
            file=sys.stderr,
        )
    elif reason and len(undeclared) > budget:
        print(
            f"secret-scan: {len(undeclared)} finding(s) exceed the declared budget of "
            f"{budget} in {BYPASS_BUDGET_PATH}; the escape hatch stays shut.",
            file=sys.stderr,
        )
    print(
        "secret-scan: commit blocked. Declare a real exception in "
        f"{ALLOWLIST_PATH} (path + rule + reason), or fix the lines.",
        file=sys.stderr,
    )
    return EXIT_FINDINGS


def explain() -> int:
    """Print the exception entries that current findings would need.

    Deliberately a *report*, not an editor: it never writes the allowlist. A tool
    that silently adds its own exceptions is how an exception list stops meaning
    anything.
    """
    try:
        findings, scanned, _skipped = scan_tracked()
    except (GitError, FileNotFoundError) as exc:
        print(f"secret-scan: {exc}", file=sys.stderr)
        return EXIT_ERROR

    entries, errors = load_allowlist()
    for error in errors:
        print(f"secret-scan: {ALLOWLIST_PATH}: {error}", file=sys.stderr)
    declared = {(e["path"], e["rule"]) for e in entries}

    needed, seen = [], set()
    for finding in sorted(findings, key=lambda f: (f.path, f.cls, f.line)):
        key = (finding.path, finding.cls)
        if key in seen:
            continue
        seen.add(key)
        needed.append(key)

    undeclared = [key for key in needed if key not in declared]
    stale = [e for e in entries if (e["path"], e["rule"]) not in seen]

    print(f"secret-scan: scanned {scanned} tracked file(s); "
          f"{len(findings)} finding(s) in {len(needed)} (path, rule) group(s)")
    if undeclared:
        print()
        print("  Undeclared — these need an entry, or a fix:")
        for path, rule in undeclared:
            lines = sorted(f.line for f in findings if (f.path, f.cls) == (path, rule))
            print(f"    {rule:<26} {path}  lines={lines}")
        print()
        print("  Paste into " + ALLOWLIST_PATH + " under \"entries\", then"
              " replace the reason:")
        print("  [")
        for i, (path, rule) in enumerate(undeclared):
            lines = sorted(f.line for f in findings if (f.path, f.cls) == (path, rule))
            comma = "," if i + 1 < len(undeclared) else ""
            print("    {")
            print(f'      "path": "{path}",')
            print(f'      "rule": "{rule}",')
            print(f'      "lines": {lines},')
            print('      "reason": "<why this is not a secret of ours>"')
            print(f"    }}{comma}")
        print("  ]")
    else:
        print("  Every finding is already declared.")
    if stale:
        print()
        print("  Stale — declared but nothing matches any more (drop them):")
        for entry in stale:
            print(f"    {entry['rule']:<26} {entry['path']}")
    return EXIT_CLEAN if not undeclared else EXIT_FINDINGS


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="okam-secret-scan.py",
        description="Block the secret classes that have actually leaked into this "
        "repository (docs/FILE_INDEX.md §8.1). Never prints the matched value.",
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--staged", action="store_true",
        help="scan what the next commit would write (default; used by hooks/pre-commit)",
    )
    group.add_argument("--all", action="store_true", help="scan every tracked file")
    group.add_argument("--files", nargs="+", metavar="PATH", help="scan specific paths")
    group.add_argument(
        "--explain", action="store_true",
        help="scan tracked files and print the exception entries to paste into "
        f"{ALLOWLIST_PATH}; also reports entries that no longer match anything",
    )
    group.add_argument(
        "--self-test", action="store_true",
        help="run the synthetic fixtures: one catch case per class, plus "
        "false-positive guards",
    )
    args = parser.parse_args(argv)

    if args.self_test:
        return run_self_test()

    if args.explain:
        return explain()

    try:
        if args.files:
            findings, scanned, skipped = scan_paths(args.files)
            source = f"{scanned} given path(s)"
        elif args.all:
            findings, scanned, skipped = scan_tracked()
            source = "tracked files"
        else:
            findings, scanned, skipped = scan_staged()
            source = "staged files"
    except GitError as exc:
        print(f"secret-scan: {exc}", file=sys.stderr)
        return EXIT_ERROR
    except FileNotFoundError:
        print("secret-scan: git not found on PATH", file=sys.stderr)
        return EXIT_ERROR

    return report(findings, scanned, skipped, source)


if __name__ == "__main__":
    sys.exit(main())
