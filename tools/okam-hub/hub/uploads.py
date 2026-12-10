"""Persistent SQLite-backed background uploads for S3/cloud destinations.

Local disk is the source of truth: an event is queryable, playable and
downloadable the moment its files land on the Pi, whether or not the cloud
object store is reachable.  Each media asset (snapshot and clip) is tracked
independently in SQLite ``upload_jobs`` so that:

  * a Pi reboot resumes every pending upload automatically;
  * if a photo succeeds and its video fails, only the video is retried;
  * retention protects local files while their cloud upload is still pending;
  * failures surface in ``/health`` and ``/storage`` without losing local files.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path

from .config import Config
from .db import Database
from .storage import Storage


class UploadQueue:
    def __init__(
        self,
        config: Config,
        storage: Storage,
        db: Database,
        *,
        size: int = 64,
        max_attempts: int = 2,
        retry_delay: float = 1.0,
    ):
        self.config = config
        self.storage = storage
        self.db = db
        self.max_size = max(1, size)
        self.max_attempts = max(1, max_attempts)
        self.retry_delay = max(0.05, retry_delay)
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._busy = threading.Lock()
        self._in_flight = 0
        self._thread: threading.Thread | None = None
        self.queued = 0
        self.uploaded = 0
        self.failed = 0
        self.dropped = 0
        self.last_error = ""
        self.last_ok: float | None = None

    @property
    def enabled(self) -> bool:
        return self.storage.enabled

    def start(self) -> "UploadQueue":
        if not self.storage.enabled:
            return self
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="hub-uploads", daemon=True)
        self._thread.start()
        self._wake.set()
        return self

    def submit(
        self,
        *,
        event_id: str,
        camera_id: str,
        clip: Path | None,
        snapshot: Path | None,
    ) -> bool:
        if not self.storage.enabled:
            return False
        submitted_any = False
        for media_type, path, suffix in (
            ("snapshot", snapshot, ".jpg"),
            ("clip", clip, ".mp4"),
        ):
            if path is None:
                continue
            key = self.storage.key(camera_id=camera_id, event_id=event_id, suffix=suffix)
            self.db.enqueue_upload(
                event_id=event_id,
                camera_id=camera_id,
                media_type=media_type,
                local_path=str(path),
                s3_key=key,
            )
            self.queued += 1
            submitted_any = True
        if submitted_any:
            self._wake.set()
        return submitted_any

    def retry_failed(self) -> int:
        count = self.db.requeue_failed_uploads()
        if count:
            self._wake.set()
        return count

    def _run(self) -> None:
        while not self._stop.is_set():
            now = time.time()
            jobs = self.db.due_uploads(now, limit=8)
            if not jobs:
                self._wake.wait(timeout=0.25)
                self._wake.clear()
                continue
            for job in jobs:
                if self._stop.is_set():
                    break
                with self._busy:
                    self._in_flight += 1
                try:
                    self._process(job)
                finally:
                    with self._busy:
                        self._in_flight -= 1

    def _process(self, job: dict) -> None:
        job_id = int(job["id"])
        event_id = str(job["event_id"])
        media_type = str(job["media_type"])
        path = Path(str(job["local_path"]))
        key = str(job["s3_key"])
        if not path.is_file():
            self.failed += 1
            self.last_error = f"missing local file: {path.name}"
            self.db.mark_upload_retry(
                job_id,
                attempts=int(job["attempts"]) + 1,
                error=self.last_error,
                next_retry_at=time.time(),
                failed=True,
            )
            return
        try:
            self.storage.upload(path, key)
            if media_type == "clip":
                self.db.update_upload(event_id, s3_clip_key=key)
            elif media_type == "snapshot":
                self.db.update_upload(event_id, s3_snapshot_key=key)
            self.db.mark_upload_done(job_id)
            self.uploaded += 1
            self.last_ok = time.time()
        except Exception as exc:  # noqa: BLE001 - uploads must not kill the worker
            attempts = int(job["attempts"]) + 1
            err = f"{type(exc).__name__}: {exc}"
            self.last_error = err
            exhausted = attempts >= self.max_attempts
            if exhausted:
                self.failed += 1
            backoff = self.retry_delay * (2 ** max(0, attempts - 1))
            self.db.mark_upload_retry(
                job_id,
                attempts=attempts,
                error=err,
                next_retry_at=time.time() + backoff,
                failed=exhausted,
            )

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout=6)

    def wait_idle(self, timeout: float = 15.0) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            counts = self.db.upload_counts()
            with self._busy:
                in_flight = self._in_flight
            if counts["pending"] == 0 and in_flight == 0:
                return True
            time.sleep(0.05)
        return False

    def status(self) -> dict:
        counts = self.db.upload_counts()
        return {
            "enabled": self.storage.enabled,
            "queued": counts["pending"],
            "pending": counts["pending"],
            "done": counts["done"],
            "submitted": self.queued,
            "uploaded": max(self.uploaded, counts["done"]),
            "failed": max(self.failed, counts["failed"]),
            "dropped": self.dropped,
            "last_error": self.last_error,
            "last_ok": self.last_ok,
        }
