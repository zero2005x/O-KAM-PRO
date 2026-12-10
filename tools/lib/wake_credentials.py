#!/usr/bin/env python3
"""Vendor SDK wake credentials, resolved without hardcoding them in tools.

Why this exists
---------------
Several tools need the Eye4/O-KAM wake constants to rouse a sleeping camera.
They used to carry the two strings inline. Those strings are **not this
project's secrets** -- they ship inside the vendor's own FlutterAppSDK, are
identical for every device, and their presence there is the actual defect
(documented in docs/SECURITY_ANALYSIS.md). Treating them as secrets would be
theatre.

Keeping them out of the source tree is still worth doing, for three reasons:

  1. this repository stops being an additional distribution point for them;
  2. a rotation on the vendor side can be absorbed without editing code;
  3. there is one auditable place to look, shared with the Android build.

Resolution order
----------------
  1. explicit arguments
  2. environment: ``OKAM_WAKE_KEY`` / ``OKAM_WAKE_SECRET``
  3. a properties file: ``$OKAM_SECRETS_FILE``, else
     ``android-project/secrets.properties`` -- **the same file the Android
     build reads**, so the two never drift apart
  4. a SystemExit naming all three options

Nothing here is logged. A missing value fails loudly rather than silently
waking nothing.

Usage
-----
    from lib.wake_credentials import load_wake_credentials
    from okam_native.wakeup import WakeCredentials
    access_key, secret_key = load_wake_credentials()
    WAKE = WakeCredentials(access_key=access_key, secret_key=secret_key)

The lazily-built helper below exists for module-level constants, where the
credentials should not be demanded at import time:

    WAKE = lazy_wake_credentials()
"""
from __future__ import annotations

import os
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

DEFAULT_SECRETS_FILE = REPO / "android-project" / "secrets.properties"

_ENV_ACCESS = "OKAM_WAKE_KEY"
_ENV_SECRET = "OKAM_WAKE_SECRET"
_ENV_FILE = "OKAM_SECRETS_FILE"

_HELP = (
    "Vendor SDK wake credentials are not configured.\n"
    "Provide them in any one of these ways:\n"
    f"  - environment:      {_ENV_ACCESS}=... {_ENV_SECRET}=...\n"
    f"  - secrets file:     {DEFAULT_SECRETS_FILE}  (or set {_ENV_FILE})\n"
    "                      copy android-project/secrets.properties.example\n"
    "  - explicit args:    load_wake_credentials(access_key=..., secret_key=...)\n"
    "\n"
    "These are the vendor SDK's public wake constants, not this project's\n"
    "secrets; see docs/APP_SECURITY_REVIEW.md section 4 for why they are kept\n"
    "out of the source tree anyway."
)


def _parse_properties(path: Path) -> dict[str, str]:
    """Minimal java-properties reader: KEY=VALUE, # or ! comments."""
    values: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line[0] in "#!":
            continue
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip()
    return values


def _from_file(path: Path) -> tuple[str | None, str | None]:
    if not path.is_file():
        return None, None
    values = _parse_properties(path)
    return values.get("OKAM_WAKE_ACCESS_KEY"), values.get("OKAM_WAKE_SECRET_KEY")


def load_wake_credentials(
    access_key: str | None = None,
    secret_key: str | None = None,
) -> tuple[str, str]:
    """Return (access_key, secret_key) or raise SystemExit with instructions."""
    access = access_key or os.environ.get(_ENV_ACCESS) or None
    secret = secret_key or os.environ.get(_ENV_SECRET) or None
    if access and secret:
        return access, secret

    path = Path(os.environ.get(_ENV_FILE, DEFAULT_SECRETS_FILE)).expanduser()
    file_access, file_secret = _from_file(path)
    access = access or file_access
    secret = secret or file_secret
    if access and secret:
        return access, secret

    raise SystemExit(_HELP)


class _LazyWakeCredentials:
    """Stand-in for a module-level ``WakeCredentials`` constant.

    The tools build their wake object at import time. Resolving at import would
    turn a missing configuration into an import error before ``--help`` could
    print, which is a bad failure mode; resolving on first use keeps the script
    inspectable and still fails with the full explanation when it matters.
    """

    def __init__(self) -> None:
        self._resolved = None

    def _resolve(self):
        if self._resolved is None:
            self._resolved = load_wake_credentials()
        return self._resolved

    @property
    def access_key(self) -> str:
        return self._resolve()[0]

    @property
    def secret_key(self) -> str:
        return self._resolve()[1]

    def __repr__(self) -> str:  # never leak the values into a traceback
        return "<WakeCredentials (values hidden)>"


def lazy_wake_credentials() -> _LazyWakeCredentials:
    """Credentials object usable as a module-level constant."""
    return _LazyWakeCredentials()
