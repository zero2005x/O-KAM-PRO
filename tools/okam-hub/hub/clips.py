"""Event clips cut out of the ring buffer.

A clip is assembled from the segments that ffmpeg already wrote, so an event
gets its pre-roll without a second RTSP session and without keeping the camera
busy. If the ring has no usable data (hub just started, ingest down, or the
camera only speaks a protocol without RTSP), callers fall back to the direct
ffmpeg recorder in :mod:`hub.recorder`.
"""

from __future__ import annotations

import json
import math
import shutil
from dataclasses import dataclass, field
from datetime import datetime
import subprocess
import tempfile
import time
from pathlib import Path

from .config import Camera, Config
from .recorder import RecorderError, _tail
from .ring import completed_ring_files


def _segment_starts(files: list[Path]) -> list[float] | None:
    starts: list[float] = []
    for path in files:
        try:
            starts.append(datetime.strptime(path.stem, "%Y%m%d-%H%M%S").timestamp())
        except ValueError:
            return None
    if any(b <= a for a, b in zip(starts, starts[1:])):
        return None
    return starts


def ring_window(
    config: Config,
    camera_id: str,
    center: float,
    pre: int,
    post: int,
    max_bytes: int | None = None,
) -> list[Path]:
    """Ring segments covering ``[center - pre, center + post]``.

    Selection is by segment start/end (parsed from the segment filename, with
    the newest segment's mtime as its end). Counting a fixed number of segments
    was wrong: it made the pre-roll shrink as the post-roll grew. If names are
    unusable (clock jump, collision), it falls back to a count-based window.

    The newest completed segment must be recent -- otherwise the ring is stale
    (ingest down) and handing back old footage as "this event" would be a lie.
    """
    files = completed_ring_files(config, camera_id)
    if not files:
        return []
    seg = max(1, config.ring_segment_seconds)
    newest_age = time.time() - files[-1].stat().st_mtime
    if newest_age > max(10.0, seg * 4.0):
        return []

    starts = _segment_starts(files)
    if starts is not None:
        selected = []
        for index, path in enumerate(files):
            try:
                end = (
                    starts[index + 1]
                    if index + 1 < len(starts)
                    else path.stat().st_mtime
                )
            except OSError:
                end = starts[index] + seg
            if end >= center - pre and starts[index] <= center + post:
                selected.append(path)
    else:
        need = max(1, pre + post)
        count = min(len(files), int(math.ceil(need / seg)) + 1)
        selected = files[-count:]
    if max_bytes and max_bytes > 0:
        # The temp copies and the resulting clip are bounded by the reservation.
        # If the requested window is bigger (long clip, high bitrate), keep the
        # newest segments -- post-roll and the trigger itself matter more than
        # the earliest pre-roll.
        total = 0
        trimmed: list[Path] = []
        for path in reversed(selected):
            try:
                size = path.stat().st_size
            except FileNotFoundError:
                continue
            if trimmed and total + size > max_bytes:
                break
            trimmed.append(path)
            total += size
        selected = list(reversed(trimmed))
    return selected


def _run(cmd: list[str], timeout: float) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        raise RecorderError(f"timeout after {timeout:.0f}s") from exc
    except FileNotFoundError as exc:
        raise RecorderError(f"executable not found: {cmd[0]}") from exc


def probe_media(config: Config, path: Path) -> dict:
    result = _run(
        [
            config.ffprobe, "-v", "error",
            "-show_entries", "format=duration,size:stream=codec_type,codec_name,width,height",
            "-of", "json", str(path),
        ],
        timeout=20,
    )
    if result.returncode != 0:
        raise RecorderError(_tail(result.stderr) or "ffprobe failed")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RecorderError("ffprobe returned invalid JSON") from exc


@dataclass
class ClipResult:
    path: Path
    bytes: int
    duration_s: float
    pre_seconds: float | None = None
    post_seconds: float | None = None
    gaps_s: list[float] = field(default_factory=list)


def _coverage(files: list[Path], center: float, seg: int) -> tuple[float | None, float | None, list[float]]:
    starts = _segment_starts(files)
    if starts is None:
        return None, None, []
    try:
        last_end = files[-1].stat().st_mtime
    except OSError:
        last_end = starts[-1] + seg
    gaps = [
        round(b - a - seg, 1)
        for a, b in zip(starts, starts[1:])
        if b - a - seg > 1.0
    ]
    return round(center - starts[0], 1), round(last_end - center, 1), gaps


def clip_from_ring(
    config: Config,
    camera: Camera,
    out_path: Path,
    *,
    center: float | None = None,
    pre: int | None = None,
    post: int | None = None,
    wait: bool = True,
    max_bytes: int | None = None,
) -> ClipResult:
    """Cut ``pre``/``post`` seconds around ``center`` out of the ring.

    ``center`` is a unix timestamp; by default it is *now*, which is what an
    external trigger wants: the caller gets footage from before the trigger.
    """
    center = time.time() if center is None else center
    pre = config.pre_seconds if pre is None else pre
    post = config.post_seconds if post is None else post
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if wait:
        # Fail fast when there is nothing to wait for: an event must not block
        # for the whole post-roll just to discover that ingest is down.
        available = completed_ring_files(config, camera.id)
        if not available:
            raise RecorderError("ring buffer is empty (ingest not running?)")
        newest_age = time.time() - available[-1].stat().st_mtime
        if newest_age > max(10.0, config.ring_segment_seconds * 4.0):
            raise RecorderError(
                f"ring is stale ({newest_age:.0f}s since the last segment)"
            )
        deadline = center + post + config.ring_segment_seconds + 2.0
        while time.time() < deadline:
            time.sleep(min(0.5, deadline - time.time()))

    if max_bytes is None:
        max_bytes = max(1, config.clip_reserve_bytes - 2 * 1024 * 1024)
    segments = ring_window(config, camera.id, center, pre, post, max_bytes=max_bytes)
    if not segments:
        raise RecorderError("ring buffer is empty (ingest not running?)")

    work = Path(tempfile.mkdtemp(prefix="clip-", dir=str(config.data_dir)))
    try:
        concat_list = work / "concat.txt"
        lines: list[str] = []
        for index, segment in enumerate(segments):
            target = work / f"{index:05d}{segment.suffix}"
            # Copy first: ffmpeg keeps writing the ring while we read it.
            shutil.copyfile(segment, target)
            lines.append(f"file '{target}'")
        concat_list.write_text("\n".join(lines) + "\n", encoding="utf-8")

        copy_cmd = [
            config.ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "concat", "-safe", "0", "-i", str(concat_list),
            "-c", "copy", "-fs", str(config.max_clip_bytes),
            "-movflags", "+faststart", str(out_path),
        ]
        result = _run(copy_cmd, timeout=max(30, post + pre + 30))
        if result.returncode != 0 or not out_path.exists() or out_path.stat().st_size == 0:
            transcode_cmd = [
                config.ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                "-f", "concat", "-safe", "0", "-i", str(concat_list),
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
                "-pix_fmt", "yuv420p", "-c:a", "aac",
                "-fs", str(config.max_clip_bytes),
                "-movflags", "+faststart", str(out_path),
            ]
            result = _run(transcode_cmd, timeout=max(60, (pre + post) * 4 + 60))
            if result.returncode != 0 or not out_path.exists() or out_path.stat().st_size == 0:
                raise RecorderError(
                    _tail(result.stderr) or "ring concat failed (copy and transcode)"
                )

        try:
            info = probe_media(config, out_path)
            duration = float(info.get("format", {}).get("duration") or 0)
            has_video = any(
                stream.get("codec_type") == "video" for stream in info.get("streams", [])
            )
            if not has_video or duration < 0.5:
                raise RecorderError(
                    f"clip has no usable video (duration={duration:.2f}s)"
                )
            size = out_path.stat().st_size
            if config.max_clip_bytes and size > config.max_clip_bytes:
                raise RecorderError(
                    f"clip exceeds max_clip_bytes ({size} > {config.max_clip_bytes})"
                )
            pre_cov, post_cov, gaps = _coverage(
                segments, center, max(1, config.ring_segment_seconds)
            )
            return ClipResult(
                path=out_path,
                bytes=size,
                duration_s=round(duration, 2),
                pre_seconds=pre_cov,
                post_seconds=post_cov,
                gaps_s=gaps,
            )
        except RecorderError:
            # A rejected/truncated clip must not linger as an orphan file.
            out_path.unlink(missing_ok=True)
            raise
    finally:
        shutil.rmtree(work, ignore_errors=True)


def snapshot_from_ring(config: Config, camera: Camera, out_path: Path) -> Path:
    """Grab a frame from the newest closed ring segment.

    This exists so a snapshot never needs a second RTSP session: decode a local
    file instead. It is the fallback when a clip could not be assembled.
    """
    files = completed_ring_files(config, camera.id)
    if not files:
        raise RecorderError("ring buffer is empty (ingest not running?)")
    source = files[-1]
    newest_age = time.time() - source.stat().st_mtime
    if newest_age > max(10.0, config.ring_segment_seconds * 4.0):
        # A stale frame would be presented as "this event"; better to have no
        # snapshot and an explicit error.
        raise RecorderError(f"ring is stale ({newest_age:.0f}s since last segment)")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    result = _run(
        [
            config.ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-sseof", "-1", "-i", str(source), "-frames:v", "1",
            "-vf", "scale=640:-2", "-q:v", "3", str(out_path),
        ],
        timeout=30,
    )
    if result.returncode != 0 or not out_path.exists() or out_path.stat().st_size == 0:
        result = _run(
            [
                config.ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                "-i", str(source), "-frames:v", "1", "-vf", "scale=640:-2",
                "-q:v", "3", str(out_path),
            ],
            timeout=30,
        )
    if result.returncode != 0 or not out_path.exists() or out_path.stat().st_size == 0:
        raise RecorderError(_tail(result.stderr) or "snapshot from ring failed")
    return out_path


def snapshot_from_clip(
    config: Config, clip: Path, out_path: Path, *, at: int | None = None
) -> Path:
    """Grab one frame from a clip (default: the trigger point)."""
    at = config.pre_seconds if at is None else at
    out_path.parent.mkdir(parents=True, exist_ok=True)
    result = _run(
        [
            config.ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-ss", str(max(0, at)), "-i", str(clip),
            "-frames:v", "1", "-vf", "scale=640:-2", "-q:v", "3", str(out_path),
        ],
        timeout=30,
    )
    if result.returncode != 0 or not out_path.exists() or out_path.stat().st_size == 0:
        # ``-ss`` before the trigger can miss on very short clips; retry at 0.
        result = _run(
            [
                config.ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                "-i", str(clip), "-frames:v", "1", "-vf", "scale=640:-2",
                "-q:v", "3", str(out_path),
            ],
            timeout=30,
        )
    if result.returncode != 0 or not out_path.exists() or out_path.stat().st_size == 0:
        raise RecorderError(_tail(result.stderr) or "snapshot failed")
    return out_path
