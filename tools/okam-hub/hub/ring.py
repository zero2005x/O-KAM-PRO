"""Single-pull RTSP ingest with a short ring buffer.

Why one pull: a camera that serves one P2P/RTSP client at a time (BMW1, and the
reCamera's single-client RTSP server under load) cannot be pulled by both the
recorder and the live publisher. The hub therefore opens exactly one RTSP
session per camera and:

  * writes 2 s MPEG-TS segments into ``state/ring/<camera>/`` (the pre-roll
    source for event clips), and
  * republishes the same packets to a local mediamtx, which is what phones
    play (WebRTC/HLS/RTSP).

If the camera drops, ffmpeg exits and this worker restarts it with a bounded
backoff. The worker never retries in a tight loop: the camera needs a rest
between sessions (see docs/AGENT_HANDOFF.md).
"""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from .config import Camera, Config


BACKOFF_START = 2.0
BACKOFF_MAX = 15.0
LOG_LIMIT = 5 * 1024 * 1024


@dataclass
class IngestState:
    running: bool = False
    pid: int | None = None
    reconnects: int = 0
    restarts: int = 0
    last_exit_code: int | None = None
    last_start: float | None = None
    last_exit: float | None = None
    last_error: str = ""
    paused: bool = False
    paused_reason: str = ""
    started_at: float | None = None
    thread_alive: bool = False
    extra: dict = field(default_factory=dict)


def ring_pattern(config: Config, camera_id: str) -> str:
    # MP4, not MPEG-TS: the static ffprobe build in this repo crash-loops on
    # TS (SIGSEGV on any remuxed TS), and MP4 segments are also what the clip
    # assembler and the phone players expect. Each segment is keyframe-aligned
    # by the segment muxer, so ``-c copy`` concat stays valid.
    return str(config.ring_dir / camera_id / "%Y%m%d-%H%M%S.mp4")


def ring_files(config: Config, camera_id: str) -> list[Path]:
    """All ring segments, oldest first. The name is the local start time."""
    directory = config.ring_dir / camera_id
    if not directory.is_dir():
        return []
    return sorted(directory.glob("*.mp4"), key=lambda p: p.name)


def completed_ring_files(config: Config, camera_id: str) -> list[Path]:
    """Ring segments that are closed.

    ffmpeg keeps exactly one segment open at a time (the newest), so dropping
    the newest file is enough to avoid reading a half-written segment -- no
    mtime heuristics that would also drop the last few seconds of post-roll.
    """
    files = ring_files(config, camera_id)
    return files[:-1] if files else []


def ring_bytes(config: Config, camera_id: str) -> int:
    total = 0
    for path in ring_files(config, camera_id):
        try:
            total += path.stat().st_size
        except FileNotFoundError:
            continue
    return total


def prune_ring(
    config: Config,
    camera_id: str,
    now: float | None = None,
    target_bytes: int | None = None,
) -> int:
    """Bound the ring by age and by bytes. Returns bytes freed.

    Byte-bounding matters because the ring is not part of ``quota_bytes``: a
    high-bitrate camera or a stalled sweeper must not be able to grow it
    without limit. The newest two segments are always kept so a trigger at the
    boundary still has footage.
    """
    now = time.time() if now is None else now
    keep = max(10, int(config.ring_seconds))
    freed = 0
    for path in ring_files(config, camera_id)[:-2]:
        try:
            if now - path.stat().st_mtime <= keep:
                continue
            size = path.stat().st_size
            path.unlink()
            freed += size
        except FileNotFoundError:
            continue

    cap = max(1, int(config.ring_max_bytes if target_bytes is None else target_bytes))
    files = ring_files(config, camera_id)
    total = 0
    sizes: list[tuple[Path, int]] = []
    for path in files:
        try:
            size = path.stat().st_size
        except FileNotFoundError:
            continue
        sizes.append((path, size))
        total += size
    while total > cap and len(sizes) > 2:
        path, size = sizes.pop(0)
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        else:
            freed += size
        total -= size
    return freed


class IngestManager:
    """Supervises one ffmpeg per enabled camera."""

    def __init__(self, config: Config):
        self.config = config
        self._workers: dict[str, "_Worker"] = {}
        self._prune_stop = threading.Event()
        self._prune_thread: threading.Thread | None = None

    def start_all(self) -> None:
        self._start_pruner()
        for camera in self.config.cameras:
            if camera.enabled:
                self.start(camera)

    def _start_pruner(self) -> None:
        """Keep the ring bounded between sweeps.

        The retention sweeper runs every ``sweep_interval`` (minutes in the
        deployment); relying on it alone lets the ring grow to
        ``ring_seconds + sweep_interval`` -- hundreds of segments. This prunes
        every few seconds instead.
        """
        if self._prune_thread is not None and self._prune_thread.is_alive():
            return
        interval = max(5.0, min(30.0, self.config.ring_seconds / 3.0))

        def loop() -> None:
            while not self._prune_stop.wait(interval):
                try:
                    free = shutil.disk_usage(self.config.data_dir).free
                except OSError:
                    free = None
                low_disk = bool(
                    free is not None
                    and self.config.min_free_bytes
                    and free < self.config.min_free_bytes
                )
                for camera in self.config.cameras:
                    try:
                        # Under disk pressure the transient ring is drained to
                        # its newest two segments before it is allowed to grow
                        # again.
                        prune_ring(
                            self.config,
                            camera.id,
                            target_bytes=0 if low_disk else None,
                        )
                    except OSError:
                        continue

        self._prune_stop.clear()
        self._prune_thread = threading.Thread(
            target=loop, name="hub-ring-pruner", daemon=True
        )
        self._prune_thread.start()

    def managed(self, camera_id: str) -> bool:
        """True while this camera is owned by an ingest worker (running or not)."""
        return camera_id in self._workers

    def start(self, camera: Camera) -> dict:
        self._start_pruner()
        worker = self._workers.get(camera.id)
        if worker is not None and worker.thread.is_alive():
            return worker.status()
        worker = _Worker(self.config, camera)
        self._workers[camera.id] = worker
        worker.start()
        return worker.status()

    def stop(self, camera_id: str) -> dict:
        worker = self._workers.pop(camera_id, None)
        if worker is None:
            return {"camera_id": camera_id, "stopped": False, "reason": "not running"}
        worker.stop()
        return {"camera_id": camera_id, "stopped": True}

    def stop_all(self) -> None:
        self._prune_stop.set()
        for camera_id in list(self._workers):
            self.stop(camera_id)

    def status(self) -> dict:
        return {camera_id: worker.status() for camera_id, worker in self._workers.items()}

    def running(self, camera_id: str) -> bool:
        worker = self._workers.get(camera_id)
        return bool(worker and worker.thread.is_alive() and worker.state.running)


class _Worker:
    def __init__(self, config: Config, camera: Camera):
        self.config = config
        self.camera = camera
        self.state = IngestState()
        self._stop = threading.Event()
        self._proc: subprocess.Popen | None = None
        self._lock = threading.Lock()
        self.thread = threading.Thread(target=self._run, name=f"ingest-{camera.id}", daemon=True)

    # -- process ---------------------------------------------------------
    def build_command(self) -> list[str]:
        config = self.config
        pattern = ring_pattern(config, self.camera.id)
        Path(pattern).parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            config.ffmpeg,
            "-hide_banner", "-loglevel", "warning", "-nostdin",
            "-rtsp_transport", "tcp",
            "-i", self.camera.rtsp_url,
            # 1) pre-roll ring. Keyframe-aligned MP4 segments, no transcode.
            "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy",
            "-f", "segment", "-segment_format", "mp4",
            "-segment_time", str(max(1, config.ring_segment_seconds)),
            "-reset_timestamps", "1", "-strftime", "1",
            pattern,
        ]
        publish = config.publish_url(self.camera.id)
        if publish:
            # 2) the live copy phones play. Same packets, no transcode.
            cmd += [
                "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy",
                "-f", "rtsp", "-rtsp_transport", "tcp", publish,
            ]
        return cmd

    def _log_path(self) -> Path:
        return self.config.logs_dir / f"ingest-{self.camera.id}.log"

    def _open_log(self):
        self._log_path().parent.mkdir(parents=True, exist_ok=True)
        try:
            if self._log_path().stat().st_size > LOG_LIMIT:
                self._log_path().write_bytes(b"")
        except FileNotFoundError:
            pass
        return self._log_path().open("ab")

    def _tail_log(self, limit: int = 400) -> str:
        try:
            with self._log_path().open("rb") as handle:
                handle.seek(0, os.SEEK_END)
                size = handle.tell()
                handle.seek(max(0, size - limit * 4))
                text = handle.read().decode("utf-8", "replace").strip()
            return " | ".join(text.splitlines()[-3:])[-limit:]
        except OSError:
            return ""

    def _run(self) -> None:
        backoff = BACKOFF_START
        self.state.thread_alive = True
        self.state.started_at = time.time()
        while not self._stop.is_set():
            # Filesystem guard: never start another ingest writer when the disk
            # is already near the reserve. The ring is capped separately.
            try:
                free = shutil.disk_usage(self.config.data_dir).free
            except OSError:
                free = 0
            if self.config.min_free_bytes and free < self.config.min_free_bytes:
                self.state.running = False
                self.state.pid = None
                self.state.paused = True
                self.state.paused_reason = (
                    f"disk guard: free={free} < min_free={self.config.min_free_bytes}"
                )
                self.state.last_error = self.state.paused_reason
                self.state.last_exit = time.time()
                if self._stop.wait(backoff):
                    break
                backoff = min(BACKOFF_MAX, max(BACKOFF_START, backoff * 2))
                continue
            self.state.paused = False
            self.state.paused_reason = ""
            cmd = self.build_command()
            with self._open_log() as log:
                try:
                    proc = subprocess.Popen(
                        cmd,
                        stdout=subprocess.DEVNULL,
                        stderr=log,
                        stdin=subprocess.DEVNULL,
                        start_new_session=True,
                    )
                except FileNotFoundError:
                    self.state.last_error = f"executable not found: {cmd[0]}"
                    self.state.running = False
                    self.state.thread_alive = False
                    return
            with self._lock:
                self._proc = proc
            self.state.running = True
            self.state.pid = proc.pid
            self.state.last_start = time.time()
            code = proc.wait()
            with self._lock:
                self._proc = None
            self.state.running = False
            self.state.pid = None
            self.state.last_exit = time.time()
            self.state.last_exit_code = code
            self.state.last_error = self._tail_log()
            if self._stop.is_set():
                break
            if self.state.last_start is not None:
                ran = time.time() - self.state.last_start
                if ran > 60:
                    # A long run that ends is a real disconnect, not a bad
                    # start: restart immediately and count it as a reconnect.
                    self.state.reconnects += 1
                    backoff = BACKOFF_START
                else:
                    self.state.restarts += 1
            else:
                self.state.restarts += 1
            if self._stop.wait(backoff):
                break
            backoff = min(BACKOFF_MAX, max(BACKOFF_START, backoff * 2))
        self.state.thread_alive = False

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            proc = self._proc
        if proc is not None and proc.poll() is None:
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
        self.thread.join(timeout=5)

    def status(self) -> dict:
        files = ring_files(self.config, self.camera.id)
        total = 0
        newest_mtime = None
        for path in files:
            try:
                stat = path.stat()
            except FileNotFoundError:
                continue
            total += stat.st_size
            newest_mtime = stat.st_mtime if newest_mtime is None else max(newest_mtime, stat.st_mtime)
        ring_age = time.time() - newest_mtime if newest_mtime else None
        ring_live = bool(
            ring_age is not None
            and ring_age <= max(10.0, self.config.ring_segment_seconds * 4.0)
        )
        return {
            "camera_id": self.camera.id,
            "running": self.state.running,
            "pid": self.state.pid,
            "reconnects": self.state.reconnects,
            "restarts": self.state.restarts,
            "last_exit_code": self.state.last_exit_code,
            "last_error": self.state.last_error,
            "paused": self.state.paused,
            "paused_reason": self.state.paused_reason,
            "uptime_s": int(time.time() - self.state.last_start) if self.state.running and self.state.last_start else 0,
            "publish": self.config.publish_url(self.camera.id),
            "ring_segments": len(files),
            "ring_bytes": total,
            "ring_max_bytes": self.config.ring_max_bytes,
            "ring_age_s": round(ring_age, 1) if ring_age is not None else None,
            "ring_live": ring_live,
            "published": bool(self.config.publish_url(self.camera.id)),
            "ring_seconds": self.config.ring_seconds,
        }
