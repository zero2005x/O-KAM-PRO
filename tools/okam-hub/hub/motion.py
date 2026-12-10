"""Cheap generic motion detection on top of the ring buffer.

The hub does not open a second RTSP session to look for motion: every couple of
seconds it decodes the newest *closed* ring segment at 2 fps / 160x90 greyscale
and compares consecutive frames. That keeps the camera at one client and costs
a fraction of a core on a Pi 4.

This is a fallback trigger. Cameras that already emit events (the reCamera can
publish MQTT/its own detection; okam-watch already detects for BMW1) should
POST /events instead, which carries a real event signal.
"""

from __future__ import annotations

import subprocess
import threading
import time

from .config import Config
from .ring import completed_ring_files

WIDTH = 160
HEIGHT = 90
FPS = 2


class MotionError(RuntimeError):
    pass


def read_gray_frames(config: Config, path, timeout: float = 20.0) -> list[bytes]:
    cmd = [
        config.ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin",
        "-i", str(path),
        "-vf", f"fps={FPS},scale={WIDTH}:{HEIGHT}",
        "-pix_fmt", "gray", "-f", "rawvideo", "-",
    ]
    try:
        result = subprocess.run(
            cmd, capture_output=True, timeout=timeout, check=False
        )
    except subprocess.TimeoutExpired as exc:
        raise MotionError(f"timeout decoding {path}") from exc
    except FileNotFoundError as exc:
        raise MotionError(f"executable not found: {cmd[0]}") from exc
    if result.returncode != 0:
        tail = result.stderr.decode("utf-8", "replace").strip().splitlines()[-2:]
        raise MotionError(" | ".join(tail) or "ffmpeg decode failed")
    raw = result.stdout
    size = WIDTH * HEIGHT
    return [raw[offset:offset + size] for offset in range(0, len(raw) - size + 1, size)]


def frame_difference(a: bytes, b: bytes) -> float:
    """Mean absolute pixel difference, 0..255."""
    if len(a) != len(b) or not a:
        return 0.0
    total = 0
    for index in range(len(a)):
        total += abs(a[index] - b[index])
    return total / len(a)


def segment_score(frames: list[bytes]) -> float:
    if len(frames) < 2:
        return 0.0
    return max(frame_difference(a, b) for a, b in zip(frames, frames[1:]))


class MotionDetector:
    """Watches closed ring segments and calls ``on_motion(score, ts)``."""

    def __init__(self, config: Config, camera_id: str, on_motion):
        self.config = config
        self.camera_id = camera_id
        self.on_motion = on_motion
        self.last_file: str | None = None
        self.last_score = 0.0
        self.last_trigger: float | None = None
        self.samples = 0
        self.errors = 0
        self.last_error = ""
        self._stop = threading.Event()
        self.thread: threading.Thread | None = None

    def step(self) -> float | None:
        files = completed_ring_files(self.config, self.camera_id)
        if not files:
            return None
        newest = files[-1]
        if newest.name == self.last_file:
            return None
        self.last_file = newest.name
        try:
            frames = read_gray_frames(self.config, newest)
        except MotionError as exc:
            self.errors += 1
            self.last_error = str(exc)
            return None
        score = segment_score(frames)
        self.samples += 1
        self.last_score = score
        now = time.time()
        if score >= self.config.motion_threshold:
            if (
                self.last_trigger is None
                or now - self.last_trigger >= self.config.motion_cooldown
            ):
                self.last_trigger = now
                try:
                    self.on_motion(score, now)
                except Exception as exc:  # noqa: BLE001 - detector must survive
                    self.last_error = f"on_motion: {type(exc).__name__}: {exc}"
        return score

    def start(self) -> "MotionDetector":
        self._stop.clear()
        self.thread = threading.Thread(
            target=self._run, name=f"motion-{self.camera_id}", daemon=True
        )
        self.thread.start()
        return self

    def _run(self) -> None:
        while not self._stop.wait(max(0.5, self.config.detect_interval)):
            try:
                self.step()
            except Exception as exc:  # noqa: BLE001
                self.errors += 1
                self.last_error = f"{type(exc).__name__}: {exc}"

    def stop(self) -> None:
        self._stop.set()
        if self.thread is not None:
            self.thread.join(timeout=5)

    def status(self) -> dict:
        return {
            "camera_id": self.camera_id,
            "enabled": True,
            "threshold": self.config.motion_threshold,
            "cooldown": self.config.motion_cooldown,
            "last_segment": self.last_file,
            "last_score": round(self.last_score, 2),
            "last_trigger": self.last_trigger,
            "samples": self.samples,
            "errors": self.errors,
            "last_error": self.last_error,
        }
