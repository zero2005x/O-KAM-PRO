"""RTSP ingest: probe, snapshots, event clips and continuous segments.

All work is done by ffmpeg/ffprobe subprocesses. `-c copy` is the default for
clips because the camera already sends H.264/H.265; a transcode fallback keeps
the endpoint useful when the container/codec combination is not MP4-friendly.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
from pathlib import Path

from .config import Camera, Config


class RecorderError(RuntimeError):
    pass


def _run(cmd: list[str], timeout: float) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise RecorderError(f"timeout after {timeout:.0f}s: {' '.join(cmd[:6])}...") from exc
    except FileNotFoundError as exc:
        raise RecorderError(f"executable not found: {cmd[0]}") from exc


def _tail(text: str, limit: int = 400) -> str:
    text = (text or "").strip().replace("\n", " | ")
    return text[-limit:]


def probe(config: Config, camera: Camera, timeout: float = 6.0) -> dict:
    cmd = [
        config.ffprobe,
        "-v", "error",
        "-rtsp_transport", "tcp",
        "-select_streams", "v:0",
        "-show_entries", "stream=codec_name,width,height,r_frame_rate",
        "-of", "json",
        "-i", camera.rtsp_url,
    ]
    result = _run(cmd, timeout)
    if result.returncode != 0:
        raise RecorderError(_tail(result.stderr) or "ffprobe failed")
    try:
        streams = json.loads(result.stdout).get("streams") or []
    except json.JSONDecodeError as exc:
        raise RecorderError("ffprobe returned invalid JSON") from exc
    if not streams:
        raise RecorderError("no video stream")
    return streams[0]


def snapshot(config: Config, camera: Camera, out_path: Path, timeout: float = 15.0) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        config.ffmpeg,
        "-hide_banner", "-loglevel", "error", "-y",
        "-rtsp_transport", "tcp",
        "-i", camera.rtsp_url,
        "-frames:v", "1",
        "-q:v", "2",
        str(out_path),
    ]
    result = _run(cmd, timeout)
    if result.returncode != 0 or not out_path.exists() or out_path.stat().st_size == 0:
        raise RecorderError(_tail(result.stderr) or "snapshot failed")
    return out_path


def record_clip(
    config: Config,
    camera: Camera,
    out_path: Path,
    seconds: int | None = None,
    timeout: float | None = None,
) -> Path:
    seconds = max(1, int(seconds or config.clip_seconds))
    timeout = timeout or (seconds + 30)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    copy_cmd = [
        config.ffmpeg,
        "-hide_banner", "-loglevel", "error", "-y",
        "-rtsp_transport", "tcp",
        "-i", camera.rtsp_url,
        "-t", str(seconds),
        "-c", "copy",
        "-fs", str(config.max_clip_bytes),
        "-movflags", "+faststart",
        str(out_path),
    ]
    result = _run(copy_cmd, timeout)
    if result.returncode == 0 and out_path.exists() and out_path.stat().st_size > 0:
        if config.max_clip_bytes and out_path.stat().st_size > config.max_clip_bytes:
            out_path.unlink(missing_ok=True)
            raise RecorderError(
                f"clip exceeds max_clip_bytes ({config.max_clip_bytes})"
            )
        return out_path

    # Some cameras produce streams that `-c copy` cannot place in MP4 (odd
    # time bases, missing parameter sets at the cut point). Transcode instead.
    transcode_cmd = [
        config.ffmpeg,
        "-hide_banner", "-loglevel", "error", "-y",
        "-rtsp_transport", "tcp",
        "-i", camera.rtsp_url,
        "-t", str(seconds),
        "-c:v", "libx264",
        "-preset", "ultrafast",
        "-crf", "23",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-fs", str(config.max_clip_bytes),
        "-movflags", "+faststart",
        str(out_path),
    ]
    result = _run(transcode_cmd, timeout)
    if result.returncode != 0 or not out_path.exists() or out_path.stat().st_size == 0:
        out_path.unlink(missing_ok=True)
        raise RecorderError(
            _tail(result.stderr) or "record failed (copy and transcode)"
        )
    if config.max_clip_bytes and out_path.stat().st_size > config.max_clip_bytes:
        out_path.unlink(missing_ok=True)
        raise RecorderError(
            f"clip exceeds max_clip_bytes ({config.max_clip_bytes})"
        )
    return out_path


class SegmenterManager:
    """Continuous recording into 1-minute MP4 segments, one process per camera."""

    def __init__(self) -> None:
        self._processes: dict[str, subprocess.Popen] = {}

    def start(self, config: Config, camera: Camera, seconds: int | None = None) -> dict:
        if camera.id in self._processes and self._processes[camera.id].poll() is None:
            raise RecorderError(f"already recording: {camera.id}")
        seconds = max(5, int(seconds or config.segment_seconds))
        out_dir = config.segments_dir / camera.id
        out_dir.mkdir(parents=True, exist_ok=True)
        log_path = config.logs_dir / f"segment-{camera.id}.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log = log_path.open("ab")
        cmd = [
            config.ffmpeg,
            "-hide_banner", "-loglevel", "warning",
            "-rtsp_transport", "tcp",
            "-i", camera.rtsp_url,
            "-c", "copy",
            "-f", "segment",
            "-segment_format", "mp4",
            "-segment_time", str(seconds),
            "-reset_timestamps", "1",
            "-strftime", "1",
            "-movflags", "+faststart",
            str(out_dir / "%Y%m%d-%H%M%S.mp4"),
        ]
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=log,
                start_new_session=True,
            )
        finally:
            log.close()
        self._processes[camera.id] = proc
        return {"camera_id": camera.id, "pid": proc.pid, "segment_seconds": seconds}

    def stop(self, camera_id: str) -> dict:
        proc = self._processes.pop(camera_id, None)
        if proc is None:
            raise RecorderError(f"not recording: {camera_id}")
        if proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGINT)
            except ProcessLookupError:
                pass
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        return {"camera_id": camera_id, "stopped": True}

    def status(self) -> dict:
        return {
            camera_id: {
                "pid": proc.pid,
                "running": proc.poll() is None,
            }
            for camera_id, proc in self._processes.items()
        }

    def stop_all(self) -> None:
        for camera_id in list(self._processes):
            try:
                self.stop(camera_id)
            except RecorderError:
                pass
