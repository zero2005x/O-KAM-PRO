"""Create events (with pre-roll clip, snapshot and upload) from any trigger.

Two entry points go through here:

  * ``POST /events`` -- the camera's own event signal, or a script/okam-watch;
  * :class:`hub.motion.MotionDetector` -- generic motion when the camera has no
    event channel.

Single-client contract
----------------------
When an ingest worker owns a camera (``ingest.managed(camera_id)``), this module
**never opens that camera**. The clip is cut from the ring and a snapshot is
decoded from the ring. If the ring cannot supply it, the event is still stored
and ``meta.errors`` says exactly that -- there is no silent ``direct`` fallback,
because the camera serves one client and the retrying supervisor already has it.

Direct recording exists only for deployments that explicitly run with
``ingest = false`` (the old M0 mode); it is marked in ``meta.clip_source``.

Quota contract
--------------
A reservation is taken before any disk write and released after the row exists.
A clip is hard-capped by ``max_clip_bytes`` (``-fs`` in ffmpeg plus a size
check). Refusals are recorded as ``meta.skipped`` (``quota`` / ``disk``); the
event itself is never lost.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any
from uuid import uuid4

from . import clips, recorder
from .budget import BudgetError, StorageBudget
from .config import Camera, Config
from .db import Database, utc_now
from .storage import Storage
from .uploads import UploadQueue

SNAPSHOT_RESERVE = 2 * 1024 * 1024
SNAPSHOT_CAP = 2 * 1024 * 1024


class UnknownCamera(KeyError):
    pass


class DisabledCamera(RuntimeError):
    pass


class EventService:
    def __init__(
        self,
        config: Config,
        db: Database,
        storage: Storage,
        ingest=None,
        *,
        budget: StorageBudget | None = None,
        uploads: UploadQueue | None = None,
    ):
        self.config = config
        self.db = db
        self.storage = storage
        self.ingest = ingest
        self.budget = budget or StorageBudget(config)
        self.uploads = uploads

    def camera(self, camera_id: str) -> Camera:
        camera = self.config.camera(camera_id)
        if camera is None:
            raise UnknownCamera(camera_id)
        if not camera.enabled:
            raise DisabledCamera(camera_id)
        return camera

    def _managed(self, camera: Camera) -> bool:
        """True when this deployment must never open a second camera session.

        The decision follows the deployment intent (``ingest = true``), not the
        momentary worker state: stopping/restarting ingest must not silently
        turn event handling into a direct recorder that competes for the single
        camera slot.
        """
        if self.config.ingest:
            return True
        return bool(self.ingest and self.ingest.managed(camera.id))

    def window(self, payload: dict) -> tuple[int, int]:
        pre = self.config.pre_seconds
        post = self.config.post_seconds
        total = payload.get("clip_seconds")
        if total:
            total = max(1, int(total))
            pre = min(pre, max(1, total // 3))
            post = max(1, total - pre)
        return pre, post

    def _reserve_amount(self, want_clip: bool) -> int:
        if want_clip:
            return max(
                self.config.clip_reserve_bytes,
                self.config.max_clip_bytes + SNAPSHOT_CAP,
            )
        return SNAPSHOT_RESERVE

    def create(
        self,
        payload: dict,
        *,
        center: float | None = None,
        source: str = "api",
    ) -> dict[str, Any]:
        camera = self.camera(str(payload["camera_id"]))
        event_id = f"evt_{uuid4().hex[:16]}"
        center = time.time() if center is None else center
        managed = self._managed(camera)
        errors: list[str] = []
        meta = dict(payload.get("meta") or {})
        meta["trigger"] = {"source": source, "at": center}
        meta["single_client"] = managed

        clip_path: Path | None = None
        snapshot_path: Path | None = None
        want_clip = bool(payload.get("record_clip"))
        want_snapshot = bool(payload.get("snapshot"))
        pre, post = self.window(payload)

        reservation = None
        if want_clip or want_snapshot:
            try:
                reservation = self.budget.acquire(
                    self._reserve_amount(want_clip), label=f"event:{event_id}"
                )
            except BudgetError as exc:
                errors.append(f"storage: {exc.detail}; media skipped")
                meta["skipped"] = exc.reason
                want_clip = False
                want_snapshot = False

        try:
            if want_clip:
                clip_path = self.config.clips_dir / camera.id / f"{event_id}.mp4"
                try:
                    if managed:
                        result = clips.clip_from_ring(
                            self.config,
                            camera,
                            clip_path,
                            center=center,
                            pre=pre,
                            post=post,
                        )
                        clip_path = result.path
                        meta["clip_source"] = "ring"
                        meta["clip_actual_seconds"] = result.duration_s
                        meta["clip_coverage"] = {
                            "requested_pre_s": pre,
                            "requested_post_s": post,
                            "actual_pre_s": result.pre_seconds,
                            "actual_post_s": result.post_seconds,
                            "gaps_s": result.gaps_s,
                        }
                    else:
                        recorder.record_clip(
                            self.config, camera, clip_path, pre + post
                        )
                        meta["clip_source"] = "direct"
                except (clips.RecorderError, recorder.RecorderError) as exc:
                    errors.append(f"clip: {exc}")
                    clip_path = None
                else:
                    meta["clip_seconds"] = round(pre + post, 1)

            if want_snapshot:
                snapshot_path = (
                    self.config.snapshots_dir / camera.id / f"{event_id}.jpg"
                )
                try:
                    if clip_path is not None:
                        clips.snapshot_from_clip(
                            self.config, clip_path, snapshot_path
                        )
                        meta["snapshot_source"] = "clip"
                    elif managed:
                        # Local decode -- still no second camera session.
                        clips.snapshot_from_ring(self.config, camera, snapshot_path)
                        meta["snapshot_source"] = "ring"
                    else:
                        recorder.snapshot(self.config, camera, snapshot_path)
                        meta["snapshot_source"] = "direct"
                except (clips.RecorderError, recorder.RecorderError) as exc:
                    errors.append(f"snapshot: {exc}")
                    snapshot_path = None

            if snapshot_path is not None:
                try:
                    if snapshot_path.stat().st_size > SNAPSHOT_CAP:
                        snapshot_path.unlink(missing_ok=True)
                        snapshot_path = None
                        errors.append("snapshot: exceeds snapshot cap")
                except OSError:
                    snapshot_path = None

            upload_requested = bool(payload.get("upload", True))
            if upload_requested and self.storage.enabled and (
                clip_path is not None or snapshot_path is not None
            ):
                if self.uploads is not None:
                    queued = self.uploads.submit(
                        event_id=event_id,
                        camera_id=camera.id,
                        clip=clip_path,
                        snapshot=snapshot_path,
                    )
                    meta["upload"] = "queued" if queued else "dropped_local_only"
                else:
                    try:
                        if clip_path is not None:
                            self.storage.upload(
                                clip_path,
                                self.storage.key(
                                    camera_id=camera.id,
                                    event_id=event_id,
                                    suffix=".mp4",
                                ),
                            )
                        if snapshot_path is not None:
                            self.storage.upload(
                                snapshot_path,
                                self.storage.key(
                                    camera_id=camera.id,
                                    event_id=event_id,
                                    suffix=".jpg",
                                ),
                            )
                        meta["upload"] = "done"
                    except Exception as exc:  # noqa: BLE001 - keep the row
                        errors.append(f"upload: {type(exc).__name__}: {exc}")
                        meta["upload"] = "failed_local_only"

            if errors:
                meta["errors"] = errors
            total_bytes = 0
            for path in (clip_path, snapshot_path):
                if path is not None:
                    try:
                        total_bytes += path.stat().st_size
                    except OSError:
                        continue
            meta["bytes"] = total_bytes

            return self.db.insert(
                {
                    "id": event_id,
                    "camera_id": camera.id,
                    "kind": str(payload.get("kind") or "unknown"),
                    "score": payload.get("score"),
                    "ts": payload.get("ts") or utc_now(),
                    "clip_path": str(clip_path) if clip_path else None,
                    "snapshot_path": str(snapshot_path) if snapshot_path else None,
                    "s3_clip_key": None,
                    "s3_snapshot_key": None,
                    "meta": meta,
                }
            )
        finally:
            if reservation is not None:
                reservation.release()
