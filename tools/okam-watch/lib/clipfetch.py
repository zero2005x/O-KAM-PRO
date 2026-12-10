#!/usr/bin/env python3
"""Open a camera session for SD replay, and fetch a clip with the retries the
hardware requires.

Split out of `okam-sdclip` so the clip worker uses the same connect-and-retry
path rather than a second implementation that would drift from it. The rules
encoded here are measured, not guessed (docs/P2P_SD_PLAYBACK.md 4.2 and 6.2):

* a battery camera that has been idle refuses the rendezvous outright, so a
  wake plus a pause is what makes it answer -- connection attempts alone are
  not enough;
* roughly one replay in three answers `result= 0;` and then sends nothing, so
  an empty replay is retryable and not evidence that a file is unplayable;
* the camera needs about fifty seconds after a replay before it acknowledges
  again, on the same session and on a fresh one, so each attempt gets its own
  session and the recovery pause sits between them.
"""
from __future__ import annotations

import time

from .sdclip import SdReplay

__all__ = ["connect", "replay_with_retry", "WAKE_PAUSE", "CONNECT_PAUSE",
           "RECOVERY_SECONDS"]

#: Pause after a wake packet before trying to connect.
WAKE_PAUSE = 9.0

#: Pause after a failed connection attempt.
CONNECT_PAUSE = 14.0

#: Measured recovery after a replay, before the camera acknowledges again.
RECOVERY_SECONDS = 50.0


def connect(config: dict, *, rounds: int = 6, log=None, wake_timeout: float = 12.0,
            wake_pause: float = WAKE_PAUSE, connect_pause: float = CONNECT_PAUSE,
            session_factory=None):
    """Connect to the camera, waking it first. Raises RuntimeError on failure.

    `session_factory` exists so a test can drive this without a camera; the
    default is the real `CameraSession`.
    """
    if session_factory is None:
        from .session import CameraSession  # noqa: PLC0415
        session_factory = CameraSession
    session = session_factory(config, verbose=False)
    for attempt in range(1, rounds + 1):
        try:
            session.wake(timeout=wake_timeout)
        except Exception as exc:  # noqa: BLE001 - a failed wake is not fatal
            if log:
                log(f"  wake {attempt}: {type(exc).__name__}")
        time.sleep(wake_pause)
        try:
            session.connect(attempts=1)
            if log:
                log(f"  connected via {session.connect_path}")
            return session
        except Exception as exc:  # noqa: BLE001
            if log:
                log(f"  connect {attempt}/{rounds} failed: {type(exc).__name__}")
            try:
                session.close()
            except Exception:  # noqa: BLE001
                pass
            time.sleep(connect_pause)
    raise RuntimeError("camera did not answer; it may still be recovering "
                       "from a replay")


def replay_with_retry(config: dict, name: str, *, seconds: float, offset: int = 0,
                      attempts: int = 3, recovery: float = RECOVERY_SECONDS,
                      connect_rounds: int = 6, log=None, sleeper=time.sleep,
                      session_factory=None, replay_factory=None) -> bytes:
    """Fetch a clip, reconnecting between tries. Empty bytes means all failed.

    Every attempt gets a fresh session: the camera refuses channel-0 writes on
    a session that has just replayed, so retrying on the poisoned one would
    fail for a reason that has nothing to do with the file.
    """
    if replay_factory is None:
        def replay_factory(session):
            return SdReplay(session, verbose=True)
    for attempt in range(1, attempts + 1):
        session = connect(config, rounds=connect_rounds, log=log,
                          session_factory=session_factory)
        try:
            stream = replay_factory(session).fetch(
                name, seconds=seconds, offset=offset
            )
        finally:
            session.close()
        if stream:
            return stream
        if attempt < attempts:
            if log:
                log(f"replay {attempt}/{attempts} returned nothing; waiting "
                    f"for recovery")
            sleeper(recovery)
    return b""
