#!/usr/bin/env python3
"""One open session, one live stream, frames on demand.

Extracted from `measure` when `protocol` needed the same thing. Keeping two
copies would have meant two places to keep in step for the wake/connect/start
sequence and -- more importantly -- for the continuous-drain rule below, which
was learned the hard way and is easy to reintroduce as a bug.

Why the stream is held open
---------------------------
A one-shot capture costs ~55 s end to end (wake, connect, start stream, wait
for a keyframe). That is fine for an event but useless for sampling, where a
sample should cost only the decode.

Why the drain must never stop
-----------------------------
Reading only at sample time does not work: the camera keeps sending between
samples, the channel buffer overflows, and the reader loses framing alignment
permanently (measured: 3 good samples, then "camera video framing is invalid"
forever). Every caller must keep reading `_read_frame_resync` continuously and
throw away what it does not need. `read_frame()` enforces that by contract, and
`protocol` relies on it to stay aligned while waiting for a human.
"""
from __future__ import annotations

import asyncio
import os
import subprocess
import time
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]

#: HEVC NAL types that begin a random-access point (VPS/SPS/PPS are 32-34, but
#: the camera signals keyframes as 16/17 in the bridge's frame_type field).
_KEYFRAME_TYPES = (0x10, 0x11)


class StreamError(RuntimeError):
    pass


class StreamSampler:
    """One open session, one live stream, frames on demand."""

    def __init__(self, config: dict, capturer) -> None:
        self.config = config
        self.capturer = capturer
        self.substream = capturer.substream
        #: Codec of the most recent frame; the camera emits HEVC in practice.
        self.codec = "hevc"
        self._session = None
        self._read_video_frame = None
        self._make_cgi = None
        self._write_command = None

    # -- lifecycle ---------------------------------------------------------
    def start(self) -> None:
        import sys as _sys

        bridge_src = Path(os.environ.get(
            "OKAM_BRIDGE_SRC",
            HERE.parents[1] / "research" / "reference" / "okam-ha-native"))
        src = str(bridge_src / "src")
        if src not in _sys.path:
            _sys.path.insert(0, src)
        from okam_native.cs2 import (  # noqa: PLC0415
            make_cgi_request, read_video_frame, write_command,
        )
        from okam_native.wakeup import WakeCredentials, wake_camera  # noqa: PLC0415

        creds = self.capturer.session.creds
        if creds.wake_access_key and creds.wake_secret_key:
            try:
                asyncio.run(wake_camera(
                    creds.uid,
                    WakeCredentials(creds.wake_access_key, creds.wake_secret_key),
                    timeout=12.0))
            except Exception:  # noqa: BLE001
                # A sleeping camera still accepts the session; waking is an
                # optimisation, not a precondition.
                pass

        from .session import CameraSession  # noqa: PLC0415

        self._session = CameraSession(self.config)
        self._session.ensure()
        session = self._session
        write_command(session.raw, make_cgi_request(
            f"livestream.cgi?streamid=10&substream={self.substream}&",
            session.login.user, session.login.password))
        self._read_video_frame = read_video_frame
        self._make_cgi = make_cgi_request
        self._write_command = write_command

    def stop(self) -> None:
        if self._session is None:
            return
        try:
            self._write_command(self._session.raw, self._make_cgi(
                "livestream.cgi?streamid=16&substream=0&",
                self._session.login.user, self._session.login.password))
        except Exception:  # noqa: BLE001
            pass
        self._session.close()
        self._session = None

    def __enter__(self) -> "StreamSampler":
        self.start()
        return self

    def __exit__(self, *exc) -> None:
        self.stop()

    # -- frame access ------------------------------------------------------
    @property
    def session(self):
        return self._session

    def read_frame(self, timeout: float = 1.0) -> tuple[bytes, int]:
        """Read one frame, resynchronising on the magic. Never skip this in a loop.

        Deliberately `Capturer._read_frame_resync` rather than
        `okam_native.cs2.read_video_frame`: the latter asserts the magic and
        raises "camera video framing is invalid" when alignment slips, which a
        long-lived session is guaranteed to hit. See its docstring for the
        measured failure (three samples, then permanent desync).
        """
        from .capture import Capturer  # noqa: PLC0415

        payload, frame_type = Capturer._read_frame_resync(self._session.raw, timeout)
        self.codec = "hevc" if frame_type in _KEYFRAME_TYPES else "h264"
        return payload, frame_type

    def keyframe(self, timeout: float = 20.0) -> tuple[bytes, int]:
        """Next random-access frame, skipping inter frames."""
        deadline = time.time() + timeout
        best: tuple[bytes, int] | None = None
        while time.time() < deadline:
            payload, frame_type = self.read_frame(
                timeout=min(10.0, max(1.0, deadline - time.time())))
            best = best or (payload, frame_type)
            if frame_type in _KEYFRAME_TYPES:
                if payload and 16 <= ((payload[0] >> 1) & 0x3F) <= 21:
                    return payload, frame_type
            elif payload and (payload[0] & 0x1F) == 5:
                return payload, frame_type
        if best is None:
            raise StreamError("no frame arrived within the timeout")
        return best


class FrameBuffer:
    """Bounded accumulator of the elementary stream, decodable to one JPEG.

    A decoder only needs one access unit, so old bytes are dropped rather than
    grown without limit (the camera produces ~1 MB/s at 2304x1296).
    """

    MAX_BYTES = 4 * 1024 * 1024
    KEEP_BYTES = 1024 * 1024

    def __init__(self) -> None:
        self._buf = bytearray()

    def add(self, payload: bytes) -> None:
        self._buf += payload
        if len(self._buf) > self.MAX_BYTES:
            del self._buf[:-self.KEEP_BYTES]

    def clear(self) -> None:
        self._buf.clear()

    def __len__(self) -> int:
        return len(self._buf)

    def decode_jpeg(self, ffmpeg: str, codec: str) -> bytes | None:
        """Attempt one JPEG decode of the accumulated elementary stream."""
        if len(self._buf) < 8192:
            return None
        try:
            proc = subprocess.run(
                [ffmpeg, "-hide_banner", "-loglevel", "error",
                 "-f", codec, "-i", "pipe:0", "-frames:v", "1",
                 "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "3", "pipe:1"],
                input=bytes(self._buf), capture_output=True, timeout=60,
            )
        except subprocess.TimeoutExpired:
            return None
        if proc.returncode == 0 and proc.stdout.startswith(b"\xff\xd8"):
            return proc.stdout
        return None
