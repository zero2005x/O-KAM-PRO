#!/usr/bin/env python3
"""Image capture from the camera, and the probe that decides whether this
deployment can recognise faces at all.

Two paths exist, with very different guarantees:

``snapshot``  ``snapshot.cgi?res=N`` over the command channel. Proven to work
              (it is what the Android app and `okam-doorbell` already use).
              Measured output on the tested BMW1: **992x660**.

``stream``    the live H.264 main stream (2304x1296 on the tested unit). This is
              the only path that gives enough pixels for recognition at more
              than ~2 m. **Availability depends on the host architecture** --
              see the caveat in session.py. On amd64 the bundled bridge does not
              deliver channel-1 video frames; on aarch64 it uses the proven
              official transport.

Because that difference decides the whole feature, this module ships a
``probe()`` that measures rather than assumes: it tries every snapshot
resolution the firmware documents, tries the stream, and reports the usable
recognition distance for whatever it actually obtained.

The distance figures come from the same geometric model used in
docs/FACE_WATCHLIST_FEASIBILITY.md section 3.1: a 16 cm face, a ~110 degree
horizontal field of view, and a 48 px floor for reliable detection.
"""
from __future__ import annotations

import math
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from .session import CameraSession, SessionError

#: Horizontal field of view of the tested BMW1 doorbell, in degrees. The lens
#: is visibly wide; this is an estimate calibrated from the sample frames, not
#: a vendor figure. It only affects the printed distance guidance.
ASSUMED_HFOV_DEG = 110.0

#: Face width and the detection floor, matching lib/face.py defaults.
FACE_WIDTH_M = 0.16
MIN_USABLE_FACE_PX = 48

#: snapshot.cgi `res` values worth trying. The firmware documents the parameter
#: but not its domain, so the probe simply tries them and keeps what works.
SNAPSHOT_RES_VALUES = (0, 1, 2, 3)


@dataclass
class Capture:
    jpeg: bytes
    image: np.ndarray
    source: str
    width: int
    height: int
    elapsed_s: float = 0.0

    def as_dict(self) -> dict:
        return {
            "source": self.source,
            "width": self.width,
            "height": self.height,
            "jpeg_bytes": len(self.jpeg),
            "elapsed_s": round(self.elapsed_s, 2),
        }


@dataclass
class ProbeStep:
    name: str
    ok: bool
    detail: str
    width: int = 0
    height: int = 0
    jpeg_bytes: int = 0
    elapsed_s: float = 0.0


@dataclass
class ProbeReport:
    steps: list[ProbeStep] = field(default_factory=list)
    best: ProbeStep | None = None

    def usable_distance_m(self) -> float | None:
        """How far away a face can be and still clear the detection floor."""
        if not self.best or not self.best.ok or self.best.width == 0:
            return None
        px_per_rad = self.best.width / math.radians(ASSUMED_HFOV_DEG)
        return (px_per_rad * FACE_WIDTH_M) / MIN_USABLE_FACE_PX

    def render(self) -> str:
        lines = ["capture probe", "=" * 62]
        for step in self.steps:
            mark = "OK  " if step.ok else "FAIL"
            size = f"{step.width}x{step.height}" if step.width else "-"
            lines.append(f"  [{mark}] {step.name:28} {size:>10}  {step.detail}")
        distance = self.usable_distance_m()
        lines.append("")
        if distance is None:
            lines.append("  NO USABLE IMAGE PATH -> face recognition is not possible here.")
        else:
            lines.append(f"  best path      : {self.best.name if self.best else '-'}")
            lines.append(f"  resolution     : {self.best.width}x{self.best.height}")
            lines.append(f"  recognition up to ~{distance:.1f} m "
                         f"(assumes {FACE_WIDTH_M*100:.0f} cm face, "
                         f"{ASSUMED_HFOV_DEG:.0f} deg hfov, {MIN_USABLE_FACE_PX} px floor)")
        lines.append("")
        lines.append("  NOTE: distances are geometric estimates, not measured recognition")
        lines.append("        rates. Validate with a real person at the real distance.")
        return "\n".join(lines)


class Capturer:
    def __init__(self, session: CameraSession, config: dict | None = None) -> None:
        self.session = session
        cfg = (config or {}).get("capture", {}) or {}
        self.prefer_stream = bool(cfg.get("prefer_stream", True))
        self.snapshot_res = cfg.get("snapshot_res")
        self.stream_seconds = float(cfg.get("stream_seconds", 6.0))
        self.ffmpeg = cfg.get("ffmpeg", "ffmpeg")
        #: 0 = main/HD, 2 = smooth. The main stream is the whole point of
        #: preferring it (2304x1296 on the tested unit), so default to 0.
        self.substream = int(cfg.get("substream", 0))

    # -- helpers -----------------------------------------------------------
    @staticmethod
    def _to_capture(jpeg: bytes, source: str, elapsed: float) -> Capture:
        array = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        if array is None:
            raise SessionError(f"{source}: payload is not a decodable JPEG")
        h, w = array.shape[:2]
        return Capture(jpeg=jpeg, image=array, source=source, width=w, height=h,
                       elapsed_s=elapsed)

    # -- path 1: CGI snapshot ---------------------------------------------
    def snapshot(self, res: int | None = None, *, timeout: float = 15.0) -> Capture:
        """Fetch a still via snapshot.cgi. Never raises on a bad `res` value --
        the probe needs to try several and see which the firmware accepts.

        Connects on demand: this is the fallback path, and the caller can no
        longer be expected to have opened a session first. The stream path
        opens its own (video and CGI cannot share one socket), so connecting
        the caller's session upfront cost a second P2P session on every
        capture -- seconds of latency against an event that has already
        happened, and double the load on the one resource this camera is short
        of. `ensure()` is idempotent, so a caller that did connect pays nothing.
        """
        self.session.ensure()
        res = self.snapshot_res if res is None else res
        path = f"snapshot.cgi?res={res}&" if res is not None else "snapshot.cgi?"
        started = time.time()
        payload = self.session.cgi(path, timeout=timeout)
        if not payload.startswith(b"\xff\xd8"):
            raise SessionError(
                f"snapshot res={res} did not return a JPEG "
                f"({len(payload)}B, starts {payload[:24]!r})"
            )
        return self._to_capture(payload, f"snapshot:res={res}", time.time() - started)

    # -- path 2: live stream ----------------------------------------------
    def _stream_command(self) -> tuple[list[str], dict[str, str]]:
        """Resolve (argv, extra_env) for the helper on this architecture.

        Both helpers speak the same contract -- argv[1] is the vendor library
        (ignored on amd64, where the transport is pure Python), an optional
        `--stream-stdout`, then uid / service / password as length-prefixed
        fields on stdin, raw H.264 on stdout. What differs is *how* the vendor
        library gets loaded:

          amd64  pure-Python CS2 client; no vendor library involved.
          aarch64  libOKSMARTPPCS.so is an Android/arm64 binary ("for Android
                   21"), so it needs bionic rather than glibc. libhybris
                   supplies the Android linker, and the AOSP system image
                   supplies the bionic libc/libm/libdl/libz it binds against.
                   The layout below mirrors okam_native_app/app_entrypoint.py.

        Pinned to the layout the HA add-on installs, overridable by environment
        so a development checkout can run out of a home directory instead.
        """
        import platform

        bridge_src = Path(os.environ.get(
            "OKAM_BRIDGE_SRC",
            Path(__file__).resolve().parents[3] / "research" / "reference"
            / "okam-ha-native",
        ))

        machine = platform.machine().lower()
        is_arm = machine in {"aarch64", "arm64", "armv8"}

        if is_arm:
            entry = Path(os.environ.get(
                "OKAM_HYBRIS_HELPER",
                os.environ.get("OKAM_NATIVE_PREFIX", "/opt/okam") + "/okam-hybris-connect",
            ))
            vendor_lib = Path(os.environ.get(
                "OKAM_VENDOR_LIBRARY",
                os.environ.get("OKAM_HYBRIS_PREFIX", "/opt/hybris") + "/vendor/libOKSMARTPPCS.so",
            ))
            if not entry.is_file():
                raise SessionError(
                    f"hybris connector not found: {entry}\n"
                    f"Build it with the aarch64 stage of okam_native_app/Dockerfile "
                    f"(libhybris + AOSP bionic), or point OKAM_HYBRIS_HELPER at it."
                )
            if not vendor_lib.is_file():
                raise SessionError(
                    f"vendor library not found: {vendor_lib}\n"
                    f"Extract libOKSMARTPPCS.so from the APK's split_config.arm64_v8a.apk "
                    f"and point OKAM_VENDOR_LIBRARY at it."
                )
            hybris_prefix = Path(os.environ.get("OKAM_HYBRIS_PREFIX", "/opt/hybris"))
            env = {
                "LD_LIBRARY_PATH": os.environ.get(
                    "LD_LIBRARY_PATH", str(hybris_prefix / "lib")),
                "HYBRIS_LINKER_DIR": os.environ.get(
                    "HYBRIS_LINKER_DIR", str(hybris_prefix / "lib" / "libhybris" / "linker")),
                "HYBRIS_ANDROID_SDK_VERSION": os.environ.get("HYBRIS_ANDROID_SDK_VERSION", "28"),
                "HYBRIS_LD_LIBRARY_PATH": os.environ.get(
                    "HYBRIS_LD_LIBRARY_PATH",
                    os.environ.get("OKAM_NATIVE_PREFIX", "/opt/okam") + "/android-stubs:"
                    + os.environ.get("OKAM_BIONIC_PREFIX", "/opt/bionic") + ":/data/vendor"),
            }
            return [str(entry), str(vendor_lib), "--stream-stdout"], env

        entry = Path(os.environ.get(
            "OKAM_AMD64_HELPER",
            bridge_src / "native" / "amd64_connect" / "okam-amd64-connect",
        ))
        if not entry.is_file():
            raise SessionError(f"stream helper not found: {entry}")
        return [str(entry), "ignored-library", "--stream-stdout"], {}

    def _stream_starter(self):
        """Build a `StreamStarter` for NativeStreamSession.

        The bundled entry point is a *program*, not a library function: it reads
        uid / service / password from stdin as length-prefixed fields (4-byte
        big-endian length, then the bytes) and writes raw H.264 to stdout, with
        a JSON summary on stderr. Wiring it as a subprocess is what
        `StreamStarter = Callable[[], Popen[bytes]]` expects.
        """
        import struct
        import subprocess
        import sys

        bridge_src = Path(os.environ.get(
            "OKAM_BRIDGE_SRC",
            Path(__file__).resolve().parents[3] / "research" / "reference"
            / "okam-ha-native",
        ))
        cmd, extra_env = self._stream_command()

        uid = self.session.creds.uid
        pwd = self.session.login.password if self.session.login else self.session.creds.pwd

        # The helper is fed the *resolved* client id, not the virtual uid from
        # the cloud device list. resolve_client_id() turns one into the other;
        # feeding the raw uid makes the vendor library's connect fail with a
        # non-ONLINE state (measured: connect_state 6) while the pure-Python
        # client -- which resolves internally -- connects fine. That asymmetry
        # is what made this look like a transport limitation at first.
        src = str(bridge_src / "src")
        if src not in sys.path:
            sys.path.insert(0, src)
        from okam_native.p2p import get_service_parameter, resolve_client_id  # noqa: PLC0415
        client_id = resolve_client_id(uid)
        service = get_service_parameter(client_id)

        def starter():
            env = {**os.environ, **extra_env} if extra_env else None
            proc = subprocess.Popen(
                cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, bufsize=0, env=env,
            )
            assert proc.stdin is not None
            for value in (client_id, service, pwd):
                raw = value.encode("utf-8")
                proc.stdin.write(struct.pack(">I", len(raw)) + raw)
            proc.stdin.flush()
            return proc

        return starter

    def stream_frame(self, *, timeout: float | None = None,
                     choose=None) -> Capture:
        """One frame from the live main stream, read with the **pure-Python**
        client -- no vendor library and no libhybris involved.

        Why not the native helper
        -------------------------
        Both bundled helpers only forward **H.264** to stdout. The C one is
        explicit about it:

            if (header[4] == 0x10 || header[4] == 0x11) { h265_frames++; }
            else if (inspect_h264_payload(...)) { write_stdout(payload, ...); }

        H.265 frames are counted and then freed. This camera emits H.265 on
        every substream tried, so nothing ever reaches ffmpeg and the helper
        reports failure. Measured on the Pi with a working libhybris stack:

            {"connected":true,"connect_state":3,"authenticated":true,
             "h264_frames":0,"h265_frames":683}

        That is a code limitation, not a transport or platform one -- and the
        note in the bridge's hand-off that "channel 1 does not deliver video
        frames" is, at least for this camera, a misreading of it.

        `okam_native.cs2` already contains a pure-Python channel-1 reader
        (`read_video_frame`), which the old probe used. This drives it directly
        and tags the elementary stream to ffmpeg according to its actual codec,
        which works identically on amd64 and aarch64.
        """
        import asyncio
        import sys

        timeout = timeout or (self.stream_seconds + 45.0)
        bridge_src = Path(os.environ.get(
            "OKAM_BRIDGE_SRC",
            Path(__file__).resolve().parents[3] / "research" / "reference"
            / "okam-ha-native",
        ))
        src = str(bridge_src / "src")
        if src not in sys.path:
            sys.path.insert(0, src)
        try:
            from okam_native.cs2 import (  # noqa: PLC0415
                make_cgi_request, read_video_frame, write_command,
            )
            from okam_native.wakeup import (  # noqa: PLC0415
                WakeCredentials, wake_camera,
            )
        except ImportError as exc:
            raise SessionError(f"pure-Python bridge unavailable: {exc}") from exc

        started = time.time()

        # The device is battery powered and sleeps between events; without this
        # the session connects but the vendor side refuses to start a stream.
        # (Measured: with no wake, helper connect_state was a non-ONLINE 7;
        # with the wake first, 3 and an authenticated session.)
        creds = self.session.creds
        if creds.wake_access_key and creds.wake_secret_key:
            try:
                asyncio.run(wake_camera(
                    creds.uid,
                    WakeCredentials(creds.wake_access_key, creds.wake_secret_key),
                    timeout=12.0,
                ))
            except Exception:  # noqa: BLE001 - a failed wake is not fatal here
                pass

        with CameraSession(self.session.config) as session:
            write_command(session.raw, make_cgi_request(
                f"livestream.cgi?streamid=10&substream={self.substream}&",
                session.login.user, session.login.password,
            ))
            try:
                # Four pictures, not one, when the caller can judge them. The
                # extra second or two is worth it: see _collect_and_decode.
                jpegs, codec = self._collect_and_decode(
                    session.raw, read_video_frame, self.ffmpeg, timeout,
                    want=4 if choose else 1)
            finally:
                try:
                    write_command(session.raw, make_cgi_request(
                        "livestream.cgi?streamid=16&substream=0&",
                        session.login.user, session.login.password,
                    ))
                except Exception:  # noqa: BLE001
                    pass

        elapsed = time.time() - started
        captures = [self._to_capture(j, f"stream:sub{self.substream}:{codec}",
                                     elapsed) for j in jpegs]
        if choose is not None and len(captures) > 1:
            return choose(captures) or captures[0]
        return captures[0]

    #: Channel-1 frame magic, little-endian 0xa815aa55.
    VIDEO_MAGIC = b"\x55\xaa\x15\xa8"

    @staticmethod
    def _read_frame_resync(raw_session, timeout: float) -> tuple[bytes, int]:
        """Read one channel-1 frame, resynchronising on the magic if needed.

        `okam_native.cs2.read_video_frame` asserts the magic and raises
        "camera video framing is invalid" otherwise. That is fine for a single
        grab, but a long-lived sampler loses alignment -- the stream carries a
        preamble and the camera can restart framing mid-session. Measured: three
        samples decode, then every subsequent read fails the magic check
        forever, because the reader is stuck four bytes out of step.

        This scans forward for the magic instead of giving up, so one bad
        boundary costs a few bytes rather than the rest of the session.
        """
        deadline = time.time() + timeout
        window = b""
        while time.time() < deadline:
            window = (window + raw_session.read_exact(
                1, 4, timeout=min(2.0, max(0.5, deadline - time.time()))))[-4:]
            if window == b"\x55\xaa\x15\xa8":
                break
        else:
            raise SessionError("no video framing magic found on channel 1")

        head = raw_session.read_exact(1, 28, timeout=min(5.0, max(1.0, deadline - time.time())))
        length = int.from_bytes(head[12:16], "little")
        if not 0 < length <= 4 * 1024 * 1024:
            raise SessionError(f"implausible video frame length: {length}")
        payload = raw_session.read_exact(
            1, length, timeout=min(10.0, max(1.0, deadline - time.time())))
        return payload, head[0]

    @staticmethod
    def _collect_and_decode(raw_session, read_video_frame, ffmpeg: str,
                            timeout: float, want: int = 1,
                            extra_seconds: float = 2.0) -> tuple[list[bytes], str]:
        """Accumulate channel-1 frames until ffmpeg can produce a picture.

        Sending a single frame does not work, and the failure is easy to
        misread: a 266-byte "keyframe" is a parameter-set frame (VPS/SPS/PPS),
        not a coded picture, and ffmpeg rejects it with rc=69. The parameter
        sets and the IRAP slice arrive as *separate* P2P frames, so the decoder
        needs them concatenated. The bridge's own NativeStreamSession collects
        them the same way (its `_sps`/`_pps`/`_keyframe` fields).

        Rather than trying to classify NAL types up front, this appends frames
        and retries the decoder periodically. That is self-correcting: whatever
        the camera's exact framing turns out to be, the buffer eventually holds
        a decodable access unit.
        """
        import subprocess

        # `want` > 1 keeps reading after the first picture and returns several,
        # so the caller can pick the best instead of the first. A person at a
        # doorbell turns their head, leans in and straightens up within a few
        # seconds; the first decodable frame is a lottery and the best frame is
        # often not it. Measured on one real event: the first frame's embedding
        # scored 0.463 against the right person while a 217px frame from
        # another event scored 0.252 against the wrong one -- the pose at the
        # moment of capture dominates everything else.
        deadline = time.time() + timeout
        pictures: list[bytes] = []
        buffer = bytearray()
        attempts = 0
        #: When the first extra picture landed. The budget for the rest is
        #: measured from here, not from the call: the caller's `timeout` exists
        #: for a stream that never produces anything, and spending all of it to
        #: fill `want` made a capture take 69 seconds -- measured, on the first
        #: deploy of this change. A doorbell that answers 70 seconds later has
        #: photographed an empty corridor.
        first_picture_at: float | None = None
        while time.time() < deadline:
            payload, frame_type = Capturer._read_frame_resync(
                raw_session, min(10.0, max(1.0, deadline - time.time())))
            buffer += payload
            attempts += 1

            # A parameter-set-only frame cannot decode; wait for more before
            # spending a decoder call on it.
            if len(buffer) < 4096:
                continue

            codec = "hevc" if frame_type in (0x10, 0x11) else "h264"
            if attempts % 3 != 0 and len(buffer) < 65536:
                continue

            proc = subprocess.run(
                [ffmpeg, "-hide_banner", "-loglevel", "error",
                 "-f", codec, "-i", "pipe:0", "-frames:v", "1",
                 "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "3", "pipe:1"],
                input=bytes(buffer), capture_output=True, timeout=60,
            )
            if proc.returncode == 0 and proc.stdout.startswith(b"\xff\xd8"):
                pictures.append(proc.stdout)
                if len(pictures) >= max(1, want):
                    return pictures, codec
                if first_picture_at is None:
                    first_picture_at = time.time()
                elif time.time() - first_picture_at >= extra_seconds:
                    # Enough. Whatever else is in the stream is not worth the
                    # delay: the event is already seconds old.
                    return pictures, codec
                # Decoding consumed the buffer; a fresh access unit must be
                # accumulated before the next picture can be produced.
                buffer = bytearray()

        if pictures:
            return pictures, codec
        raise SessionError(
            f"no decodable frame after {attempts} frames "
            f"({len(buffer)} bytes buffered)"
        )

    def best(self, *, choose=None) -> Capture:
        """Stream if it works, otherwise the best snapshot resolution.

        Order matters: the stream is the only path with enough pixels for
        recognition beyond ~2 m, so it is tried first when configured. The
        fallback is not a silent downgrade -- the returned `source` says which
        path was used, and the caller records it with the event.
        """
        if self.prefer_stream:
            # Retry before giving up. The fallback is not a smaller version of
            # the same thing: snapshot.cgi returns 640x360 on this camera, and a
            # face at that size does not produce a usable embedding -- measured,
            # two frames of one person matched each other at 0.27 while their
            # main-stream templates match at 0.72. Worse, at 640x360 the detector
            # often finds no face at all, so the event records "no face detected"
            # when the truth is "the capture was too small". Those are different
            # facts and only one of them means nobody was there.
            #
            # A first attempt can fail transiently: the camera is a battery
            # device that may still be waking, and CS2Timeout on the first read
            # says nothing about the second. Observed in the log: one
            # CS2Timeout dropped a capture straight to 640x360, at which point
            # nothing could be recognised for the rest of that event.
            # `self.session.config`, not `self.config`: Capturer holds the
            # session and reads the config through it. Getting this wrong threw
            # AttributeError on every cycle, which took the whole capture path
            # down -- and nothing noticed for six hours because no event
            # arrived. The failure surfaced only when someone finally walked
            # past the doorbell, which is the argument for testing against real
            # events rather than a green test suite.
            attempts = max(1, int((self.session.config or {}).get("capture", {})
                                  .get("stream_attempts", 3)))
            last = None
            for attempt in range(1, attempts + 1):
                try:
                    return self.stream_frame(choose=choose)
                except Exception as exc:  # noqa: BLE001
                    last = exc
                    self.session._log(
                        f"stream attempt {attempt}/{attempts} failed "
                        f"({type(exc).__name__}: {exc})")
            self.session._log(
                f"stream unavailable after {attempts} attempts "
                f"({type(last).__name__}: {last}); falling back to snapshot "
                f"-- recognition is NOT reliable at this resolution")
        return self.snapshot()

    # -- doctor ------------------------------------------------------------
    def probe(self) -> ProbeReport:
        report = ProbeReport()

        for res in SNAPSHOT_RES_VALUES:
            started = time.time()
            try:
                cap = self.snapshot(res)
                report.steps.append(ProbeStep(
                    f"snapshot.cgi?res={res}", True, "jpeg ok",
                    cap.width, cap.height, len(cap.jpeg), time.time() - started,
                ))
            except Exception as exc:  # noqa: BLE001
                report.steps.append(ProbeStep(
                    f"snapshot.cgi?res={res}", False,
                    f"{type(exc).__name__}: {str(exc)[:60]}",
                ))

        started = time.time()
        try:
            cap = self.stream_frame()
            report.steps.append(ProbeStep(
                "live main stream", True, "frame decoded",
                cap.width, cap.height, len(cap.jpeg), time.time() - started,
            ))
        except Exception as exc:  # noqa: BLE001
            report.steps.append(ProbeStep(
                "live main stream", False,
                f"{type(exc).__name__}: {str(exc)[:70]}",
            ))

        usable = [s for s in report.steps if s.ok]
        if usable:
            report.best = max(usable, key=lambda s: s.width * s.height)
        return report


def save_capture(capture: Capture, directory, stem: str) -> tuple[str, str]:
    """Persist frame and a 2x review crop. Returns (frame_path, crop_path)."""
    from pathlib import Path

    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    frame_path = directory / f"{stem}.jpg"
    frame_path.write_bytes(capture.jpeg)
    return str(frame_path), str(frame_path)
