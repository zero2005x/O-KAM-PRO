# okam-secret-scan.py — the pre-commit secret check

Credentials leaked into this repository twice: once as a cloud account password,
and once as live cloud session credentials (`authkey` / `token` request headers)
plus the home Wi-Fi WPA2 key. The scrub on 2026-09-16 removed them and the
repository was recreated, but nothing stopped the next paste —
`docs/FILE_INDEX.md` §8.1 recorded that gap as a standing todo. This is the fix.
Cleaning up was treating the symptom.

## Install

From the repository root, once per clone:

```bash
git config core.hooksPath hooks
```

That is the whole install: the hook is `hooks/pre-commit`, it is tracked, and it
runs `tools/secret-scan/okam-secret-scan.py --staged`. Undo with
`git config --unset core.hooksPath`.

Nothing is copied into `.git/hooks`, so the hook is versioned with the code and
a change to the rules arrives with `git pull` rather than waiting for everyone
to remember a manual step.

## Use it by hand or in CI

```bash
tools/secret-scan/okam-secret-scan.py --staged           # what the commit would write
tools/secret-scan/okam-secret-scan.py --all              # every tracked file
tools/secret-scan/okam-secret-scan.py --files a.py b.md # specific paths
tools/secret-scan/okam-secret-scan.py --self-test        # prove it still works
```

Exit status is `0` clean, `1` findings, `2` usage or environment error, so
`--all` drops straight into a CI step. `--all` reads the index/HEAD content of
each tracked file, which is what a fresh clone would see; `--files` reads the
paths you give it.

## What it catches

| Class | Shape it looks for |
| --- | --- |
| `camera-uid` | `AAC1…` device identifier |
| `transport-uid` | `VSTK…` P2P transport identifier |
| `account-uid` | `admin_uid` / `account_uid` / `userid` / `uid` with a 6+ digit value |
| `owner-id` | 24-hex mongo-style owner id |
| `cloud-session-credential` | `authkey` / `token` and friends as a header, JSON field or query parameter; `Bearer …`; a JWT |
| `wifi-psk` | `psk` / `wpa_psk` / `wpa_key` / `passphrase` with an 8+ character value |
| `wifi-ssid` | `ssid` / `wifi_ssid` / `ap_ssid` / `essid` with a value |
| `lan-ip` | RFC 1918 (`10/8`, `172.16/12`, `192.168/16`), RFC 6598 (`100.64/10`, Tailscale) and link-local addresses |
| `mac-address` | exactly six colon-separated octets |
| `device-serial` | `serial=` / `ANDROID_SERIAL=` / `adb -s <serial>` |
| `password-literal` | `password` / `passwd` / `pwd` / `device_pwd` … with a literal value |

A finding names the **file, the line and the class**. The matched value is never
printed, never logged and never stored — printing a secret into a terminal or a
CI log is the thing this tool exists to prevent:

```
secret-scan: 1 finding(s) in staged files
  tools/example.py:12  [lan-ip] LAN / Wi-Fi / Tailscale IP address — replaced by …
```

## What it deliberately does not fire on

The scrub's placeholders. Every identifier the scrub replaced is an
angle-bracket token — `<CAMERA_UID>`, `<ACCOUNT_UID>`, `<OWNER_ID>`,
`<DEVICE_NAME>`, `<SERIAL>`, `<GLASSES_SERIAL>`, `<CAMERA_IP>`,
`<CAMERA_AP_IP>`, `<PHONE_IP>`, `<PI_IP>`, `<PI_TAILSCALE_IP>`, `<GATEWAY_IP>`,
`<CAMPUS_IP>`, `<CAMERA_MAC>`, `<WIFI_SSID>`, `@MC-<UID_PREFIX_7>`,
`<VENDOR_DEFAULT_PW>`, `<VENDOR_AP_PW>`, `<AP_SSID>`, `<SESSION_TOKEN>`
(`docs/FILE_INDEX.md` §8.1) — and the scanner masks those spans before matching.
Template variables (`$PWD`, `${TOKEN}`, `{password}`, `%s`, `%VAR%`), redaction
words (`changeme`, `xxxx`, `redacted`, `your-ssid`), counting-run suffixes
(`boss-pass-12345`) and code-shaped right-hand sides (`cfg.password`,
`currentPassword`, `String?`, `md5(cfg["password"])`) are treated the same way.

The check catches a *value*, never a key name. Documentation that discusses the
`authkey` header, or writes `password=` with nothing after it, passes — which
matters, because a check people have to bypass with `--no-verify` is worse than
no check at all.

Deliberate limits, so nobody trusts it further than it goes:

* **One line at a time.** A JSON credential split across lines is not caught.
* **Binary files are skipped** (a NUL byte in the first 8 KiB, or > 8 MiB).
* **A bare serial in prose is a miss.** A "12+ uppercase alphanumerics" shape
  rule was written, measured and removed: it fired on an uppercase MD5 digest, an
  uppercase SHA-256 digest, a base32 TOTP secret, SVG path data
  (`M0,12H24V0H12Z`), a ScienceDirect PII and a government path segment — ten
  false positives, zero serials. Serials are caught where they are used.
* **A short digit-free password literal is a miss** (`password=admin`): a bare
  word on the right-hand side is indistinguishable from a variable name.

## Exceptions and the escape hatch

**This section is the authoritative description.** `hooks/pre-commit`,
`hooks/install.sh`, `docs/FILE_INDEX.md §8.2` and `docs/SECRET_SCRUB_LOG.md`
point here rather than restating the mechanism — a bypass described in six places
is a bypass with six ways to get it wrong.

### 1. Real exceptions: `okam-secret-allowlist.json`

The only ordinary route. A finding passes when the committed allowlist names its
**file and rule**:

```json
{
  "entries": [
    {
      "path": "research/reference/okam-ha-native/tests/test_bridge.py",
      "rule": "cloud-session-credential",
      "lines": [61, 80],
      "reason": "vendored third-party public source, reproduced unmodified"
    }
  ]
}
```

Why it is shaped this way:

* **Loosening the gate requires writing a file that lands in history.** There is
  no ambient state that can approve a commit.
* **Pinned per (path, rule), not per path.** Adding a *different* class of secret
  to an already-exempt file still fails — the exemption cannot become a blanket
  pass for the whole file. `lines` is documentation only; it is not enforced,
  because line numbers drift and the rule pin is what carries the meaning.
* **Malformed or unknown content fails closed** (`EXIT_ERROR`). A stale rule name
  must not silently exempt everything; the scanner never falls back to
  "no exceptions" or "all exceptions".
* **Every allowed finding is printed on every run**, even when the result is
  clean, so the size of the exception set is visible instead of remembered.

```bash
# What would need declaring, and which entries have gone stale:
tools/secret-scan/okam-secret-scan.py --explain
```

`--explain` only prints; it never edits the allowlist. A tool that silently adds
its own exceptions is how an exception list stops meaning anything.

### 2. Emergency hatch: bounded, acknowledged, logged

```bash
cp tools/secret-scan/okam-secret-bypass-budget.json.example \
   tools/secret-scan/okam-secret-bypass-budget.json   # set "budget": N, arm it
OKAM_SECRET_SCAN_ALLOW='<reason>' git commit -m '…'
rm tools/secret-scan/okam-secret-bypass-budget.json   # disarm
```

* `OKAM_SECRET_SCAN_ALLOW` **on its own does nothing.** An `export` left over in
  a shell — or set by any process — must not approve a later commit. This was a
  real incident on 2026-09-25: a leftover variable passed an injected secret
  during a hook test.
* The budget file is **gitignored**: arming the hatch is a local act, and it must
  be impossible to loosen the gate by committing something.
* Findings above the declared budget are **not** passed.
* Every use appends to `.git/okam-secret-scan/bypass-audit.log` (inside `.git`,
  so it is never committed): timestamp, reason, count, budget, and the
  `path:line[rule]` list — **never the matched value**.

### 3. `git commit --no-verify`

Skips the hook entirely. It is git's own escape hatch, it is not reimplemented
here, and it leaves no trace in the commit output — which is precisely why it is
not the documented route.

## Self-test

```bash
tools/secret-scan/okam-secret-scan.py --self-test
```

Writes 23 synthetic fixtures to a temporary directory and asserts the verdict for
each: one catch case per leaked class above, and four false-positive guards
(the full placeholder set, expressions and variables, template values, and
benign look-alikes such as version strings, `127.0.0.1`, a `100.64.0.0/10` range,
an RFC 5737 documentation address, a colon-separated SHA-256 fingerprint,
`user=admin`, and `adb -s <SERIAL>`). Exit status is non-zero if any fixture
stops behaving, so a rule change that breaks the check is caught immediately.

The same run also exercises the **exception gate** in a throwaway repository
(six checks): an undeclared finding blocks; a declared `(path, rule)` passes while
a *different* rule on that path still blocks; the escape variable alone cannot
approve; with a declared budget it passes **and is logged**; a malformed
allowlist fails closed; an unknown rule name fails closed.

Every fixture value is assembled from parts rather than written as one literal,
because the scanner is scanned by itself:

```bash
tools/secret-scan/okam-secret-scan.py --files tools/secret-scan/okam-secret-scan.py
```

That must be clean, and it is part of how "the check does not fire on its own
source" is verified rather than assumed. Repository scans additionally skip this
one path by exact name (`SELF_EXCLUDED` in the scanner), which is belt and
braces: the source passes on its own merits.
