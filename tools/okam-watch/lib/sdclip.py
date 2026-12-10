"""SD-card replay over P2P: list recordings, pull a clip, decode frames.

Protocol is documented in `docs/P2P_SD_PLAYBACK.md`. In short: the vendor app
preambles with `livestream.cgi?streamid=17&`, starts a replay with
`livestream.cgi?streamid=4&filename=<name>&offset=<sec>&download=1&`, and the
elementary stream arrives on **P2P channel 4** — not channel 1, where the live
feed lives.

Two traps this module exists to close:

* `streamid=4` *without* `download=1` relays the **live** feed and ignores
  `filename`, while returning `result= 0;` and producing perfectly real
  2304x1296 frames. Nothing but the on-screen timestamp gives it away.
* the CS2 session has no reader thread, so a caller that merely waits never
  receives. Every read here goes through `read_exact`, which pumps the socket
  and keeps the camera's ACKs satisfied.
"""

from __future__ import annotations

import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

__all__ = ["Recording", "ReplayError", "SdReplay", "decode_frames", "list_recordings"]

#: P2P channel carrying the replayed file. The live feed uses channel 1.
CHANNEL = 4

#: Same framing magic as the video channel.
MAGIC = b"\x55\xaa\x15\xa8"

HEADER_BYTES = 32

#: Wall-clock cost per second of replayed video, measured. A 5 s clip needs
#: roughly 15 s of streaming. See docs/P2P_SD_PLAYBACK.md §4.
WALL_SECONDS_PER_VIDEO_SECOND = 3.0

#: Floor for a fetch budget, so a tiny clip is not cut off by jitter.
MIN_WALL_SECONDS = 12.0


class ReplayError(RuntimeError):
    """The camera refused or aborted a replay, or framing was not understood."""


@dataclass(frozen=True)
class Recording:
    name: str
    size: int
    index: int

    @property
    def day(self) -> str:
        return self.name[:8]


def _send(session, path: str) -> None:
    bridge = session._bridge
    bridge["write_command"](
        session.raw,
        bridge["make_cgi_request"](path, session.login.user, session.login.password),
    )


class SdReplay:
    """Replay and listing against one connected `CameraSession`."""

    def __init__(self, session, *, verbose: bool = False) -> None:
        self.session = session
        self.verbose = verbose
        self._replaying = False

    def _log(self, message: str) -> None:
        if self.verbose:
            import sys  # noqa: PLC0415

            print(f"[sdclip] {message}", file=sys.stderr, flush=True)

    # -- listing -----------------------------------------------------------
    def _page(self, index: int, page_size: int, tries: int) -> str:
        """One listing page, retried, or an empty string.

        A cold session answers with an empty body for the first two or three
        calls -- roughly seven seconds of warm-up on this hardware. An empty
        first answer is not an empty card.
        """
        for attempt in range(tries):
            try:
                body = self.session.cgi(
                    f"get_record_file.cgi?PageSize={page_size}&PageIndex={index}&",
                    timeout=25,
                )
            except Exception:  # noqa: BLE001 - a slow card is not a failure yet
                body = b""
            text = body.rstrip(b"\x00").decode("utf-8", "replace")
            if "record_name" in text:
                if attempt:
                    self._log(f"page {index} settled after {attempt + 1} attempts")
                return text
            time.sleep(3)
        return ""

    def recordings(
        self, *, pages: int | None = None, page_size: int = 200, tries: int = 12
    ) -> list[Recording]:
        """Recordings on the card, oldest first.

        The card holds far more than one page. This hardware reports
        `RecordCount` in the thousands over ~52 pages, ordered newest first, so
        a single-page reader sees only the newest few hundred and silently
        looks complete. `pages=None` reads every advertised page; ask for a
        prefix when only recent clips matter.
        """
        import re  # noqa: PLC0415

        found: dict[str, Recording] = {}
        index = 0
        total = None
        while True:
            text = self._page(index, page_size, tries)
            if not text:
                if index == 0:
                    self._log("listing never settled")
                break
            if total is None:
                advertised = re.search(r"var PageCount=(\d+)", text)
                total = int(advertised.group(1)) if advertised else 1
                if pages is not None:
                    total = min(total, pages)
                count = re.search(r"var RecordCount=(\d+)", text)
                self._log(
                    f"{count.group(1) if count else '?'} recordings "
                    f"across {total} page(s)"
                )
            pairs = re.findall(r'record_name\d+\[(\d+)\]="([^"]+)"', text)
            sizes = re.findall(r"record_size\d+\[\d+\]=(\d+)", text)
            if not pairs:
                break
            for position, (_slot, name) in enumerate(pairs):
                size = int(sizes[position]) if position < len(sizes) else 0
                found.setdefault(name, Recording(name, size, len(found)))
            index += 1
            if index >= total:
                break
        return sorted(found.values(), key=lambda r: r.name)

    # -- replay ------------------------------------------------------------
    def _read_packet(self, timeout: float) -> tuple[int, bytes]:
        header = self.session.raw.read_exact(CHANNEL, HEADER_BYTES, timeout=timeout)
        if header[:4] != MAGIC:
            raise ReplayError(f"channel {CHANNEL} framing is invalid: {header[:4].hex(' ')}")
        kind = int.from_bytes(header[4:8], "little")
        length = int.from_bytes(header[16:20], "little")
        payload = (
            self.session.raw.read_exact(CHANNEL, length, timeout=timeout) if length else b""
        )
        return kind, payload

    def stop(self) -> None:
        if not self._replaying:
            return
        self._replaying = False
        try:
            _send(self.session, "livestream.cgi?streamid=17&")
        except Exception:  # noqa: BLE001 - stopping is best-effort
            pass

    def fetch(
        self,
        name: str,
        *,
        seconds: float = 5.0,
        offset: int = 0,
        budget: float | None = None,
    ) -> bytes:
        """Return raw HEVC Annex-B for `seconds` of the recording `name`.

        `name` is the bare file name from `recordings()`. A leading slash or a
        date-directory prefix makes the camera stop acknowledging.
        """
        if name.startswith("/") or "/" in name:
            raise ReplayError(f"filename must be bare, got {name!r}")

        _send(self.session, "livestream.cgi?streamid=17&")
        self._replaying = True
        deadline_wall = time.monotonic() + (
            budget if budget is not None
            else max(MIN_WALL_SECONDS, seconds * WALL_SECONDS_PER_VIDEO_SECOND)
        )
        try:
            _send(
                self.session,
                f"livestream.cgi?streamid=4&filename={name}&offset={offset}&download=1&",
            )
            chunks: list[bytes] = []
            packets = 0
            while time.monotonic() < deadline_wall:
                remaining = deadline_wall - time.monotonic()
                try:
                    _kind, payload = self._read_packet(min(8.0, max(1.0, remaining)))
                except Exception as exc:  # noqa: BLE001
                    self._log(f"replay ended after {packets} packets: {type(exc).__name__}")
                    break
                if payload:
                    chunks.append(payload)
                packets += 1
            self._log(f"{packets} packets, {sum(len(c) for c in chunks)} bytes")
            return b"".join(chunks)
        finally:
            self.stop()

    def clip(
        self,
        name: str,
        destination: Path,
        *,
        seconds: float = 5.0,
        offset: int = 0,
    ) -> Path:
        """Fetch `name` and mux it to an MP4 at `destination`."""
        stream = self.fetch(name, seconds=seconds, offset=offset)
        if not stream:
            raise ReplayError(f"no media returned for {name}")
        decode_frames(stream, destination, fps=DEFAULT_FPS, reencode=True)
        return destination


#: The camera's main stream runs at roughly this rate; used to time the mux.
DEFAULT_FPS = 14.63

#: Fallback if the recorder's own value is unavailable.
FFMPEG = "ffmpeg"


def decode_frames(
    stream: bytes,
    destination: Path,
    *,
    fps: float = DEFAULT_FPS,
    reencode: bool = False,
    ffmpeg: str = FFMPEG,
) -> Path:
    """Mux raw HEVC into `destination`.

    The elementary stream carries no timestamps, so a frame rate must be
    supplied; without one ffmpeg emits "Timestamps are unset" and produces a
    file many players refuse to seek.
    """
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    command = [
        ffmpeg, "-loglevel", "error", "-y",
        "-fflags", "+genpts", "-r", str(fps), "-f", "hevc", "-i", "pipe:0",
    ]
    if reencode or destination.suffix.lower() != ".hevc":
        command += ["-c:v", "libx265", "-preset", "veryfast", "-tag:v", "hvc1"]
    else:
        command += ["-c", "copy"]
    command.append(str(destination))
    result = subprocess.run(command, input=stream, capture_output=True, check=False)
    if result.returncode != 0:
        raise ReplayError(
            f"ffmpeg failed: {result.stderr.decode('utf-8', 'replace').strip()[:200]}"
        )
    return destination


def grab_frames(
    stream: bytes,
    count: int,
    *,
    step: int = 8,
    ffmpeg: str = FFMPEG,
) -> list[bytes]:
    """Decode up to `count` JPEG frames, taking every `step`-th one.

    Recognition wants several looks at the same person, and a replayed clip is
    the only source that reliably contains more than one usable view. Sampling
    rather than taking a prefix also spreads the looks across the clip, which
    matters when someone turns their head mid-recording.

    `-vsync vfr` keeps ffmpeg from duplicating frames to restore a constant
    rate after `select` drops most of them.
    """
    if not stream or count <= 0:
        return []
    command = [
        ffmpeg, "-loglevel", "error", "-f", "hevc", "-i", "pipe:0",
        "-vf", f"select='not(mod(n\\,{max(1, step)}))'",
        "-vsync", "vfr", "-frames:v", str(count),
        "-f", "image2pipe", "-vcodec", "mjpeg", "pipe:1",
    ]
    result = subprocess.run(command, input=stream, capture_output=True, check=False)
    if result.returncode != 0:
        return []
    frames, cursor, data = [], 0, result.stdout
    while len(frames) < count:
        start = data.find(b"\xff\xd8\xff", cursor)
        if start < 0:
            break
        end = data.find(b"\xff\xd9", start)
        if end < 0:
            break
        frames.append(data[start : end + 2])
        cursor = end + 2
    return frames


def list_recordings(config: dict, *, verbose: bool = True) -> list[Recording]:
    """Convenience wrapper that owns its own session."""
    from .session import CameraSession  # noqa: PLC0415

    with CameraSession(config) as session:
        return SdReplay(session, verbose=verbose).recordings()
