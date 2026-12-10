#!/usr/bin/env python3
"""P2P session bootstrap against the camera.

Reuses the `okam_native` CS2/PPPP client that already drives `okam-doorbell`,
rather than reimplementing the transport.

Credentials are **never** stored in this file. They come from, in order:
  1. an explicit config value,
  2. the environment (`OKAM_CAMERA_UID` / `OKAM_CAMERA_PWD`),
  3. a credentials JSON file (default: research/analysis/.okam_test_creds.json,
     which is gitignored).
The wake keys follow the same rule; they are read from config and are not
committed.

Architecture caveat (important)
-------------------------------
The bundled `okam_native` checkout is the **amd64 WIP branch**, whose own
hand-off notes record that after transport, `channel 1` does not deliver video
frames on amd64. Channel-0 CGI traffic (including `snapshot.cgi`) works. So on
this development host the reliable image path is the CGI snapshot; the
full-resolution stream path is expected to work only on **aarch64** (the
Raspberry Pi this project is deploying to), where the proven official ARM64
transport is used. `capture.probe()` reports what actually works on the host
it runs on instead of assuming either way.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]

DEFAULT_BRIDGE_SRC = REPO / "research" / "reference" / "okam-ha-native" / "src"
DEFAULT_CREDS = REPO / "research" / "analysis" / ".okam_test_creds.json"

#: Minimum seconds between consecutive connection attempts to the camera.
#: Measured the hard way: two `doctor` runs back to back left the camera
#: refusing sessions for several minutes ("camera did not establish a native
#: P2P session", 4/4 attempts over 3.5 min). The bundled bridge's own notes say
#: the same thing -- results vary with camera state and rapid reconnects, so
#: test with a rested camera, one session at a time. The device is battery
#: powered and has a small number of session slots.
MIN_SECONDS_BETWEEN_SESSIONS = 45.0
_last_session_end: float = 0.0

#: Backoff after the camera refuses a session, in seconds.
#:
#: The camera serves **one P2P client at a time**, and a refusal almost always
#: means another client holds it -- measured 2026-09-20: while the phone's
#: CloudIris app held the camera, this watcher's connects were refused and the
#: phone could not write a single CGI either; stopping the watcher made the
#: phone work immediately. The watcher is cloud-first, so its camera use is rare
#: and giving way costs it little; what it must not do is retry every minute
#: while the phone is trying to list or download, because the camera answers a
#: busy client with silence and neither side makes progress.
#:
#: Growing, not fixed: the refusal window measured up to several minutes, and a
#: fixed minute-long retry is what starves the phone. Reset on a successful
#: session, so a quiet camera is used at full speed again.
BUSY_BACKOFF_START = 60.0
BUSY_BACKOFF_MAX = 300.0
_busy_until: float = 0.0
_busy_backoff: float = BUSY_BACKOFF_START


class SessionError(RuntimeError):
    pass


class CameraBusyError(SessionError):
    """The camera refused a session because it is serving someone else.

    Distinct from an unreachable camera: an outage deserves an alert, a busy
    camera deserves patience. The run loop treats this one as "skip this cycle".
    """


def camera_busy_for() -> float:
    """Seconds the camera is left alone for, 0 when it may be used now."""
    return max(0.0, _busy_until - time.time())


def note_camera_refused() -> float:
    """Record that the camera refused a session; return the new backoff."""
    global _busy_until, _busy_backoff
    _busy_until = time.time() + _busy_backoff
    applied = _busy_backoff
    _busy_backoff = min(_busy_backoff * 2, BUSY_BACKOFF_MAX)
    return applied


def note_camera_ok() -> None:
    """Record a successful session, returning the backoff to its start."""
    global _busy_until, _busy_backoff
    _busy_until = 0.0
    _busy_backoff = BUSY_BACKOFF_START


def reset_backoff() -> None:
    """Forget the cooldown entirely. Used by tests."""
    global _busy_until, _busy_backoff
    _busy_until = 0.0
    _busy_backoff = BUSY_BACKOFF_START


@dataclass
class Credentials:
    uid: str
    pwd: str
    wake_access_key: str = ""
    wake_secret_key: str = ""


def _creds_path(cfg: dict, config: dict) -> Path:
    """Resolve `camera.creds_file`, honouring the config's own directory.

    `config.load_config()` records the config's directory as `_base` and
    documents that relative paths resolve against it, but that was only wired
    up for the `paths` section. The shipped `config.json` uses
    `../../research/analysis/.okam_test_creds.json`, which is written relative
    to the config file -- so resolving it against the process CWD silently
    produced `/home/research/...` and a spurious "no camera credentials" error
    for anyone running the CLI from the project root.
    """
    raw = cfg.get("creds_file") or os.environ.get("OKAM_CREDS")
    if not raw:
        return DEFAULT_CREDS
    path = Path(raw).expanduser()
    if path.is_absolute():
        return path
    base = Path(config.get("_base") or REPO)
    return (base / path).resolve()


def _wake_keys(cfg: dict) -> tuple[str, str]:
    """Wake keys: config -> environment -> the shared secrets resolver.

    The shared resolver (`tools/lib/wake_credentials.py`) is what every other
    tool in this repo uses; it knows about `OKAM_WAKE_KEY`/`OKAM_WAKE_SECRET`,
    `$OKAM_SECRETS_FILE` and `android-project/secrets.properties`. Without this
    fallback the operator had to copy credentials into `config.json` by hand.
    """
    access = cfg.get("wake_access_key") or os.environ.get("OKAM_WAKE_KEY", "")
    secret = cfg.get("wake_secret_key") or os.environ.get("OKAM_WAKE_SECRET", "")
    if access and secret:
        return access, secret

    lib = REPO / "tools" / "lib"
    if lib.is_dir() and str(lib) not in sys.path:
        sys.path.insert(0, str(lib))
    try:
        from wake_credentials import load_wake_credentials
    except ImportError:
        return access, secret
    try:
        file_access, file_secret = load_wake_credentials()
    except SystemExit:
        # No secrets anywhere; the caller gets whatever config/env supplied and
        # the failure surfaces later, at the point wake is actually needed.
        return access, secret
    return access or file_access, secret or file_secret


def load_credentials(config: dict | None = None) -> Credentials:
    """Resolve camera credentials without ever hard-coding them here."""
    config = config or {}
    cfg = config.get("camera", {}) or {}

    uid = cfg.get("uid") or os.environ.get("OKAM_CAMERA_UID")
    pwd = cfg.get("pwd") or os.environ.get("OKAM_CAMERA_PWD")

    if not (uid and pwd):
        path = _creds_path(cfg, config)
        if path.is_file():
            data = json.loads(path.read_text(encoding="utf-8"))
            uid = uid or data.get("uid")
            pwd = pwd or data.get("pwd")
            cfg.setdefault("model", data.get("model"))

    if not (uid and pwd):
        raise SessionError(
            "no camera credentials. Set camera.uid/camera.pwd in the config, "
            "OKAM_CAMERA_UID/OKAM_CAMERA_PWD in the environment, or provide a "
            f"credentials file (tried {_creds_path(cfg, config)})."
        )

    access, secret = _wake_keys(cfg)
    return Credentials(
        uid=uid,
        pwd=pwd,
        wake_access_key=access,
        wake_secret_key=secret,
    )


def _throttle() -> None:
    """Space out sessions so the camera is not hammered into refusing them."""
    global _last_session_end
    if _last_session_end:
        wait = MIN_SECONDS_BETWEEN_SESSIONS - (time.time() - _last_session_end)
        if wait > 0:
            time.sleep(wait)


class CameraSession:
    """Thin wrapper adding reconnect and a `cgi()` helper on top of CS2Session."""

    def __init__(self, config: dict | None = None, *, verbose: bool = True) -> None:
        self.config = config or {}
        self.verbose = verbose
        self.creds = load_credentials(config)
        self._session = None
        self.connect_path: str | None = None
        self._login = None
        self._bridge = self._import_bridge()

    # -- bridge ------------------------------------------------------------
    def _import_bridge(self):
        src = Path(os.environ.get("OKAM_BRIDGE_SRC", DEFAULT_BRIDGE_SRC))
        if not src.is_dir():
            raise SessionError(f"okam_native bridge not found at {src}")
        if str(src) not in sys.path:
            sys.path.insert(0, str(src))
        try:
            from okam_native.cs2 import (  # noqa: PLC0415
                CS2Session, authenticate_camera, make_cgi_request,
                read_command, write_command,
            )
            from okam_native.p2p import get_service_parameter, resolve_client_id  # noqa: PLC0415
            from okam_native.wakeup import WakeCredentials, wake_camera  # noqa: PLC0415
        except ImportError as exc:
            raise SessionError(f"cannot import okam_native: {exc}") from exc

        return {
            "CS2Session": CS2Session,
            "authenticate_camera": authenticate_camera,
            "make_cgi_request": make_cgi_request,
            "read_command": read_command,
            "write_command": write_command,
            "get_service_parameter": get_service_parameter,
            "resolve_client_id": resolve_client_id,
            "WakeCredentials": WakeCredentials,
            "wake_camera": wake_camera,
        }

    def _log(self, message: str) -> None:
        if self.verbose:
            print(f"[{time.strftime('%H:%M:%S')}] {message}", flush=True)

    # -- lifecycle ---------------------------------------------------------
    def wake(self, timeout: float = 12.0) -> None:
        if not (self.creds.wake_access_key and self.creds.wake_secret_key):
            self._log("wake keys not configured; skipping wake (device may be asleep)")
            return
        wake = self._bridge["WakeCredentials"](
            access_key=self.creds.wake_access_key,
            secret_key=self.creds.wake_secret_key,
        )
        asyncio.run(self._bridge["wake_camera"](self.creds.uid, wake, timeout=timeout))

    def connect(self, *, attempts: int = 2, timeout: float = 55.0,
                respect_backoff: bool = True) -> None:
        _throttle()
        if respect_backoff:
            waiting = camera_busy_for()
            if waiting > 0:
                # Someone else -- in practice the phone app -- is holding the
                # camera. Do not spend four attempts and three minutes finding
                # that out again; the caller can come back when the window ends.
                raise CameraBusyError(
                    f"camera is busy with another client; {waiting:.0f}s of backoff left"
                )
        bridge = self._bridge
        transport = bridge["resolve_client_id"](self.creds.uid)
        service = bridge["get_service_parameter"](transport)

        last: Exception | None = None
        for attempt in range(1, attempts + 1):
            session = bridge["CS2Session"](transport, service, prefer_relay=False)
            try:
                session.connect(timeout=timeout)
                login = bridge["authenticate_camera"](session, self.creds.pwd)
                self._session = session
                self._login = login
                self.connect_path = getattr(session, "connect_path", None)
                note_camera_ok()
                self._log(f"connected via {self.connect_path}, login result={login.result}")
                return
            except Exception as exc:  # noqa: BLE001 - transport raises broadly
                last = exc
                try:
                    session.close()
                except Exception:  # noqa: BLE001
                    pass
                self._log(f"connect attempt {attempt}/{attempts} failed: {type(exc).__name__}")
                if attempt < attempts:
                    time.sleep(15)
        # Every attempt was refused. Start the cooldown here rather than letting
        # the caller's loop decide, so the next caller anywhere in this process
        # also waits -- the phone is one client whatever this process is doing.
        applied = note_camera_refused()
        raise CameraBusyError(
            f"cannot reach camera after {attempts} attempts: {last} "
            f"(leaving it alone for {applied:.0f}s)"
        )

    def ensure(self) -> None:
        if self._session is None:
            self.wake()
            self.connect()

    @property
    def connected(self) -> bool:
        """True when a P2P session is established.

        Distinct from having credentials: `__init__` resolves those without
        touching the network, so a caller can hold a session object purely to
        hand the credentials to something else -- which is what the capture
        path does, because the stream opens its own connection.
        """
        return self._session is not None

    def close(self) -> None:
        global _last_session_end
        if self._session is not None:
            try:
                self._session.close()
            finally:
                self._session = None
        _last_session_end = time.time()

    def __enter__(self) -> "CameraSession":
        self.ensure()
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    # -- CGI ---------------------------------------------------------------
    def cgi(self, path: str, *, timeout: float = 10.0, user: str = "admin") -> bytes:
        """Send one CGI request and return the first response payload."""
        if self._session is None:
            raise SessionError("not connected")
        bridge = self._bridge
        pwd = self._login.password if self._login is not None else self.creds.pwd
        bridge["write_command"](self._session, bridge["make_cgi_request"](path, user, pwd))
        _command, payload = bridge["read_command"](self._session, timeout=timeout)
        return payload

    # -- raw transport (for stream capture) --------------------------------
    @property
    def raw(self):
        return self._session

    @property
    def login(self):
        return self._login
