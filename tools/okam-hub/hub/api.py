"""FastAPI surface for okam-hub.

Design rules:
  * the token is required for every route that touches media or events;
    the phone UI uses a signed cookie because ``<video>``/``<img>`` cannot send
    an Authorization header;
  * `/health` is the only unauthenticated route and never returns credentials;
  * a failed clip or upload does not lose the event -- the error is recorded in
    `meta.errors` so the caller can retry or alert;
  * while ingest owns a camera, nothing else opens a second RTSP session to it
    (that is the whole point of the ring buffer).
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import shutil
import subprocess
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    RedirectResponse,
    Response,
)
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from . import recorder, retention, ui
from .budget import BudgetError, StorageBudget
from .config import Config
from .db import Database, utc_now
from .events import SNAPSHOT_CAP, DisabledCamera, EventService, UnknownCamera
from .keepalive import KeepaliveServer
from .motion import MotionDetector
from .ring import IngestManager
from .storage import Storage
from .uploads import UploadQueue

COOKIE_NAME = "hub_ui"
# Refuse to start a clip this far below the quota: a clip plus its snapshot must
# not be what pushes the disk over the ceiling.
CLIP_RESERVE_BYTES = 32 * 1024 * 1024


class EventIn(BaseModel):
    camera_id: str = Field(min_length=1, max_length=64)
    kind: str = Field(min_length=1, max_length=64)
    score: float | None = Field(default=None, ge=0.0, le=1.0)
    ts: str | None = None
    record_clip: bool = False
    clip_seconds: int | None = Field(default=None, ge=1, le=300)
    snapshot: bool = False
    upload: bool = True
    meta: dict[str, Any] = Field(default_factory=dict)


class SegmentIn(BaseModel):
    segment_seconds: int | None = Field(default=None, ge=5, le=3600)


class CameraToggle(BaseModel):
    enabled: bool = True


def _cookie_value(config: Config) -> str:
    if not config.api_token:
        return ""
    return hmac.new(
        config.api_token.encode("utf-8"), b"okam-hub-ui-v1", hashlib.sha256
    ).hexdigest()


def _cookie_ok(config: Config, value: str | None) -> bool:
    expected = _cookie_value(config)
    return bool(expected and value and secrets.compare_digest(value, expected))


def _bearer_ok(config: Config, credentials: HTTPAuthorizationCredentials | None) -> bool:
    return bool(
        credentials
        and config.api_token
        and secrets.compare_digest(credentials.credentials, config.api_token)
    )


def create_app(config: Config) -> FastAPI:
    config.data_dir.mkdir(parents=True, exist_ok=True)
    for directory in (
        config.clips_dir,
        config.snapshots_dir,
        config.segments_dir,
        config.logs_dir,
        config.ring_dir,
    ):
        directory.mkdir(parents=True, exist_ok=True)

    db = Database(config.db_path)
    db.init()
    storage = Storage(config)
    segments = recorder.SegmenterManager()
    ingest = IngestManager(config)
    budget = StorageBudget(config)
    uploads = UploadQueue(config, storage, db)
    keepalive = KeepaliveServer(
        host=config.keepalive_host,
        port=config.keepalive_port,
        token=config.keepalive_token or config.api_token,
    )
    service = EventService(
        config, db, storage, ingest, budget=budget, uploads=uploads
    )
    sweeper = retention.Sweeper(config, db)
    detectors: dict[str, MotionDetector] = {}
    bearer = HTTPBearer(auto_error=False)

    def motion_callback(camera_id: str, score: float, ts: float) -> None:
        service.create(
            {
                "camera_id": camera_id,
                "kind": "motion",
                "score": max(0.0, min(1.0, score / 255.0)),
                "record_clip": True,
                "snapshot": True,
                "upload": True,
                "meta": {"motion_score": round(score, 2)},
            },
            center=ts,
            source="motion",
        )

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        try:
            sweeper.run_once()
        except Exception:  # noqa: BLE001 - sweep is best effort at boot
            pass
        if config.sweep_interval:
            sweeper.start()
        uploads.start()
        keepalive.start()
        if config.ingest:
            ingest.start_all()
            if config.motion_enabled:
                for camera in config.cameras:
                    if camera.enabled and camera.rtsp_url:
                        detectors[camera.id] = MotionDetector(
                            config,
                            camera.id,
                            lambda score, ts, cid=camera.id: motion_callback(cid, score, ts),
                        ).start()
        yield
        for detector in detectors.values():
            detector.stop()
        ingest.stop_all()
        segments.stop_all()
        keepalive.stop()
        uploads.stop()
        sweeper.stop()

    app = FastAPI(
        title="okam-hub",
        version="0.2.0",
        docs_url="/docs" if config.debug else None,
        redoc_url=None,
        lifespan=lifespan,
    )
    app.state.config = config
    app.state.db = db
    app.state.storage = storage
    app.state.segments = segments
    app.state.ingest = ingest
    app.state.sweeper = sweeper
    app.state.detectors = detectors
    app.state.budget = budget
    app.state.uploads = uploads
    app.state.keepalive = keepalive

    def require_token(
        request: Request,
        credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    ) -> None:
        if not config.api_token:
            return
        if _bearer_ok(config, credentials):
            return
        if _cookie_ok(config, request.cookies.get(COOKIE_NAME)):
            return
        raise HTTPException(
            status_code=401,
            detail="invalid or missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    def ui_allowed(request: Request, credentials: HTTPAuthorizationCredentials | None) -> bool:
        if not config.api_token:
            return True
        if _bearer_ok(config, credentials):
            return True
        return _cookie_ok(config, request.cookies.get(COOKIE_NAME))

    def get_camera(camera_id: str):
        camera = config.camera(camera_id)
        if camera is None:
            raise HTTPException(status_code=404, detail=f"unknown camera: {camera_id}")
        if not camera.enabled:
            raise HTTPException(status_code=409, detail=f"camera disabled: {camera_id}")
        return camera

    def event_or_404(event_id: str) -> dict[str, Any]:
        event = db.get(event_id)
        if event is None:
            raise HTTPException(status_code=404, detail="unknown event")
        return event

    def storage_summary() -> dict[str, Any]:
        status = budget.status()
        last_sweep = None
        if isinstance(sweeper.last, dict):
            last_sweep = sweeper.last.get("at")
        since = datetime.fromtimestamp(
            time.time() - 86400, tz=timezone.utc
        ).isoformat(timespec="seconds")
        bytes_24h, count_24h = db.bytes_since(since)
        headroom = status["headroom_bytes"]
        days_to_quota = None
        if headroom is not None and bytes_24h > 0:
            days_to_quota = round(headroom / bytes_24h, 2)
        state = status["state"]
        return {
            "state": state,
            "used_bytes": status["retained_bytes"],
            "retained_bytes": status["retained_bytes"],
            "quota_bytes": status["quota_bytes"],
            "headroom_bytes": headroom,
            "reserved_bytes": status["reserved_bytes"],
            "clip_allowance_bytes": status["clip_allowance_bytes"],
            "clip_writable": state == "ok",
            "scope": status["scope"],
            "usage": status["usage"],
            "disk_free_bytes": status["disk_free_bytes"],
            "disk_total_bytes": status["disk_total_bytes"],
            "min_free_bytes": status["min_free_bytes"],
            "ring_bytes": status["ring_bytes"],
            "ring_max_bytes": status["ring_max_bytes"],
            "events": db.count(),
            "events_24h": count_24h,
            "bytes_24h": bytes_24h,
            "days_to_quota": days_to_quota,
            "oldest_event": db.oldest_ts(),
            "retention_days": config.retention_days,
            "last_sweep": last_sweep,
            "denied": status["denied"],
            "last_denied": status["last_denied"],
            "s3": storage.health(),
            "uploads": uploads.status(),
        }

    def camera_view() -> list[dict[str, Any]]:
        status = ingest.status()
        items: list[dict[str, Any]] = []
        for camera in config.cameras:
            item: dict[str, Any] = {
                "id": camera.id,
                "enabled": camera.enabled,
                "ingest": status.get(camera.id),
            }
            if camera.enabled:
                if camera.push_only or not camera.rtsp_url:
                    ka = keepalive.status(camera.id)
                    item.update(
                        reachable=bool(ka.get("connected")),
                        via="push",
                        keepalive=ka,
                    )
                elif config.ingest or ingest.managed(camera.id):
                    # Probing here would open a second session; the ingest
                    # worker is the authority on reachability -- including the
                    # window where ffmpeg is between restarts, or after an
                    # operator stopped ingest on a single-pull deployment.
                    state = status.get(camera.id) or {}
                    # "Reachable" means frames are arriving, not merely that a
                    # process exists: a reconnecting ffmpeg can sit on a dead
                    # path while the ring goes stale.
                    item.update(
                        reachable=bool(state.get("running") and state.get("ring_live")),
                        via="ingest",
                        ring_live=state.get("ring_live"),
                        ring_age_s=state.get("ring_age_s"),
                        error=state.get("last_error") or None,
                    )
                else:
                    try:
                        stream = recorder.probe(config, camera, timeout=4.0)
                        item.update(
                            reachable=True,
                            via="probe",
                            codec=stream.get("codec_name"),
                            width=stream.get("width"),
                            height=stream.get("height"),
                        )
                    except recorder.RecorderError as exc:
                        item.update(reachable=False, via="probe", error=str(exc))
            items.append(item)
        return items

    # -- unauthenticated ---------------------------------------------------
    @app.get("/health")
    def health() -> dict[str, Any]:
        disk = shutil.disk_usage(config.data_dir)
        return {
            "status": "ok",
            "version": app.version,
            "auth_enabled": bool(config.api_token),
            "cameras": camera_view(),
            "recordings": segments.status(),
            "s3": storage.health(),
            "disk": {
                "free_mb": disk.free // (1024 * 1024),
                "total_mb": disk.total // (1024 * 1024),
            },
            "storage": storage_summary(),
            "uploads": uploads.status(),
            "keepalive": keepalive.status(),
            "ingest": ingest.status(),
            "motion": {key: detector.status() for key, detector in detectors.items()},
            "sweep": sweeper.last,
        }

    # -- UI ----------------------------------------------------------------
    @app.post("/ui/login")
    def ui_login(
        token: str = Form(default=""),
        next_url: str = Form(default="/", alias="next"),
    ) -> Response:
        if config.api_token and not secrets.compare_digest(token, config.api_token):
            return HTMLResponse(ui.login_page("權杖不正確", next_url), status_code=401)
        target = next_url if next_url.startswith("/") and not next_url.startswith("//") else "/"
        response = RedirectResponse(target, status_code=303)
        if config.api_token:
            response.set_cookie(
                COOKIE_NAME,
                _cookie_value(config),
                max_age=30 * 24 * 3600,
                httponly=True,
                samesite="lax",
                path="/",
            )
        return response

    @app.get("/ui/login")
    def ui_login_page(next: str = "/") -> HTMLResponse:
        return HTMLResponse(ui.login_page(next_url=next))

    @app.get("/ui/logout")
    def ui_logout() -> Response:
        response = RedirectResponse("/ui/login", status_code=303)
        response.delete_cookie(COOKIE_NAME, path="/")
        return response

    @app.get("/", response_class=HTMLResponse)
    def home(
        request: Request,
        credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
        token: str | None = None,
    ) -> Response:
        if token and config.api_token and secrets.compare_digest(token, config.api_token):
            response = RedirectResponse("/", status_code=303)
            response.set_cookie(
                COOKIE_NAME,
                _cookie_value(config),
                max_age=30 * 24 * 3600,
                httponly=True,
                samesite="lax",
                path="/",
            )
            return response
        if not ui_allowed(request, credentials):
            return RedirectResponse("/ui/login?next=/", status_code=303)
        return HTMLResponse(
            ui.home_page(
                config,
                cameras=camera_view(),
                events=db.list(limit=12),
                storage=storage_summary(),
                health={"version": app.version},
            )
        )

    @app.get("/ui/events", response_class=HTMLResponse)
    def ui_events(
        request: Request,
        credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
        page: int = Query(default=1, ge=1, le=10000),
    ) -> Response:
        if not ui_allowed(request, credentials):
            return RedirectResponse("/ui/login?next=/ui/events", status_code=303)
        limit = 24
        events = db.list(limit=limit, offset=(page - 1) * limit)
        return HTMLResponse(
            ui.events_page(config, events, page=page, has_next=len(events) == limit)
        )

    @app.get("/ui/event/{event_id}", response_class=HTMLResponse)
    def ui_event(
        event_id: str,
        request: Request,
        credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    ) -> Response:
        if not ui_allowed(request, credentials):
            return RedirectResponse(
                f"/ui/login?next=/ui/event/{event_id}", status_code=303
            )
        return HTMLResponse(ui.event_page(config, event_or_404(event_id)))

    # -- JSON API ----------------------------------------------------------
    @app.get("/storage")
    def storage_state(_: None = Depends(require_token)) -> dict[str, Any]:
        return storage_summary()

    @app.post("/maintenance/sweep")
    def sweep_now(_: None = Depends(require_token)) -> dict[str, Any]:
        return sweeper.run_once()

    @app.post("/storage/s3-check")
    def s3_check(_: None = Depends(require_token)) -> dict[str, Any]:
        return storage.check()

    @app.post("/storage/retry-uploads")
    def retry_uploads(_: None = Depends(require_token)) -> dict[str, Any]:
        requeued = uploads.retry_failed()
        return {"requeued": requeued, "uploads": uploads.status()}

    @app.get("/cameras/{camera_id}/keepalive")
    def camera_keepalive(
        camera_id: str, _: None = Depends(require_token)
    ) -> dict[str, Any]:
        get_camera(camera_id)
        return keepalive.status(camera_id)

    @app.post("/cameras/{camera_id}/wake")
    def wake_camera(
        camera_id: str,
        reason: str = Query(default="manual", max_length=32),
        _: None = Depends(require_token),
    ) -> dict[str, Any]:
        get_camera(camera_id)
        return keepalive.wake(camera_id, reason=reason)

    @app.post("/ingest/events", status_code=201)
    async def ingest_event(
        camera_id: str = Form(..., min_length=1, max_length=64),
        kind: str = Form(default="doorbell", min_length=1, max_length=64),
        event_id: str = Form(default="", max_length=64),
        ts: str = Form(default=""),
        battery_pct: int | None = Form(default=None),
        charging: int | None = Form(default=None),
        wakeup_reason: int | None = Form(default=None),
        snapshot_sha256: str = Form(default=""),
        clip_sha256: str = Form(default=""),
        clip_codec: str = Form(default="mp4"),
        upload: bool = Form(default=True),
        snapshot: UploadFile | None = File(default=None),
        clip: UploadFile | None = File(default=None),
        _: None = Depends(require_token),
    ) -> Response:
        camera = get_camera(camera_id)
        raw_id = event_id.strip() or f"evt_{uuid4().hex[:16]}"
        if not re.fullmatch(r"[A-Za-z0-9._-]{3,64}", raw_id):
            raise HTTPException(status_code=400, detail="invalid event_id")

        snap_bytes = await snapshot.read() if snapshot is not None else None
        clip_bytes = await clip.read() if clip is not None else None
        if snap_bytes is not None and len(snap_bytes) == 0:
            snap_bytes = None
        if clip_bytes is not None and len(clip_bytes) == 0:
            clip_bytes = None

        if snap_bytes is not None and len(snap_bytes) > SNAPSHOT_CAP:
            raise HTTPException(status_code=413, detail="snapshot exceeds size limit")
        if clip_bytes is not None and len(clip_bytes) > config.max_clip_bytes:
            raise HTTPException(status_code=413, detail="clip exceeds max_clip_bytes")

        snap_digest = hashlib.sha256(snap_bytes).hexdigest() if snap_bytes is not None else None
        clip_digest = hashlib.sha256(clip_bytes).hexdigest() if clip_bytes is not None else None

        if snapshot_sha256.strip() and snap_digest is not None:
            if not secrets.compare_digest(snapshot_sha256.strip().lower(), snap_digest):
                raise HTTPException(status_code=400, detail="snapshot sha256 mismatch")
        if clip_sha256.strip() and clip_digest is not None:
            if not secrets.compare_digest(clip_sha256.strip().lower(), clip_digest):
                raise HTTPException(status_code=400, detail="clip sha256 mismatch")

        existing = db.get(raw_id)
        if existing is not None:
            prev_hashes = existing.get("meta", {}).get("hashes") or {}
            conflict = False
            if snap_digest and prev_hashes.get("snapshot_sha256") and prev_hashes["snapshot_sha256"] != snap_digest:
                conflict = True
            if clip_digest and prev_hashes.get("clip_sha256") and prev_hashes["clip_sha256"] != clip_digest:
                conflict = True
            if existing.get("camera_id") != camera.id:
                conflict = True
            if conflict:
                meta = dict(existing.get("meta") or {})
                conflicts = list(meta.get("conflicts") or [])
                conflicts.append({
                    "at": utc_now(),
                    "snapshot_sha256": snap_digest,
                    "clip_sha256": clip_digest,
                })
                meta["conflicts"] = conflicts
                db.update_meta(raw_id, meta)
                raise HTTPException(
                    status_code=409,
                    detail="event_id exists with different media content",
                )
            return JSONResponse(status_code=200, content=existing)

        needed = (len(snap_bytes) if snap_bytes else 0) + (len(clip_bytes) if clip_bytes else 0)
        reservation = None
        if needed > 0:
            try:
                reservation = budget.acquire(needed, label=f"ingest:{raw_id}")
            except BudgetError as exc:
                raise HTTPException(
                    status_code=507,
                    detail=f"storage {exc.reason}: {exc.detail}",
                ) from exc

        snap_path: Path | None = None
        clip_path: Path | None = None
        errors: list[str] = []
        try:
            if snap_bytes is not None:
                snap_dir = config.snapshots_dir / camera.id
                snap_dir.mkdir(parents=True, exist_ok=True)
                snap_path = snap_dir / f"{raw_id}.jpg"
                tmp_snap = snap_dir / f".{raw_id}.jpg.tmp"
                tmp_snap.write_bytes(snap_bytes)
                os.replace(tmp_snap, snap_path)

            if clip_bytes is not None:
                clip_dir = config.clips_dir / camera.id
                clip_dir.mkdir(parents=True, exist_ok=True)
                clip_path = clip_dir / f"{raw_id}.mp4"
                codec = clip_codec.strip().lower()
                if codec in ("h264", "hevc", "h265") and not _looks_like_mp4(clip_bytes):
                    ext = ".hevc" if codec in ("hevc", "h265") else ".h264"
                    raw_tmp = clip_dir / f".{raw_id}{ext}.tmp"
                    mp4_tmp = clip_dir / f".{raw_id}.mp4.tmp"
                    raw_tmp.write_bytes(clip_bytes)
                    in_fmt = "hevc" if codec in ("hevc", "h265") else "h264"
                    try:
                        remux = subprocess.run(
                            [
                                config.ffmpeg,
                                "-hide_banner",
                                "-loglevel",
                                "error",
                                "-y",
                                "-f",
                                in_fmt,
                                "-r",
                                "15",
                                "-i",
                                str(raw_tmp),
                                "-c:v",
                                "copy",
                                "-movflags",
                                "+faststart",
                                "-f",
                                "mp4",
                                str(mp4_tmp),
                            ],
                            capture_output=True,
                            text=True,
                            timeout=20,
                        )
                        if remux.returncode == 0 and mp4_tmp.is_file() and mp4_tmp.stat().st_size > 0:
                            os.replace(mp4_tmp, clip_path)
                        else:
                            errors.append(f"remux: {remux.stderr.strip() or 'failed'}")
                            os.replace(raw_tmp, clip_path)
                    except OSError as exc:
                        errors.append(f"remux: {exc}")
                        os.replace(raw_tmp, clip_path)
                    finally:
                        raw_tmp.unlink(missing_ok=True)
                        mp4_tmp.unlink(missing_ok=True)
                else:
                    tmp_clip = clip_dir / f".{raw_id}.mp4.tmp"
                    tmp_clip.write_bytes(clip_bytes)
                    os.replace(tmp_clip, clip_path)

            meta: dict[str, Any] = {
                "trigger": {"source": "device_push", "at": time.time()},
                "clip_source": "device_push" if clip_path else None,
                "snapshot_source": "device_push" if snap_path else None,
                "hashes": {
                    "snapshot_sha256": snap_digest,
                    "clip_sha256": clip_digest,
                },
                "bytes": (
                    (snap_path.stat().st_size if snap_path and snap_path.is_file() else 0)
                    + (clip_path.stat().st_size if clip_path and clip_path.is_file() else 0)
                ),
            }
            if battery_pct is not None:
                meta["battery_pct"] = battery_pct
            if charging is not None:
                meta["charging"] = bool(charging)
            if wakeup_reason is not None:
                meta["wakeup_reason"] = wakeup_reason
            if errors:
                meta["errors"] = errors

            if upload and storage.enabled and (snap_path is not None or clip_path is not None):
                queued = uploads.submit(
                    event_id=raw_id,
                    camera_id=camera.id,
                    clip=clip_path,
                    snapshot=snap_path,
                )
                meta["upload"] = "queued" if queued else "local_only"
            else:
                meta["upload"] = "local_only"

            record = db.insert(
                {
                    "id": raw_id,
                    "camera_id": camera.id,
                    "kind": kind,
                    "score": None,
                    "ts": ts.strip() or utc_now(),
                    "clip_path": str(clip_path) if clip_path else None,
                    "snapshot_path": str(snap_path) if snap_path else None,
                    "s3_clip_key": None,
                    "s3_snapshot_key": None,
                    "meta": meta,
                }
            )
            return JSONResponse(status_code=201, content=record)
        finally:
            if reservation is not None:
                reservation.release()

    @app.get("/cameras")
    def list_cameras(_: None = Depends(require_token)) -> dict[str, Any]:
        status = ingest.status()
        items = []
        for camera in config.cameras:
            live = None
            if config.live_base_url:
                base = config.live_base_url.rstrip("/")
                live = {
                    "webrtc": f"{base}/{camera.id}",
                    "whep": f"{base}/{camera.id}/whep",
                    "hls": f"{base}/{camera.id}/index.m3u8",
                }
            items.append(
                {
                    "id": camera.id,
                    "enabled": camera.enabled,
                    "live": live,
                    "ingest": status.get(camera.id),
                }
            )
        return {"items": items, "count": len(items)}

    @app.get("/live/{camera_id}")
    def live(camera_id: str, _: None = Depends(require_token)) -> dict[str, Any]:
        camera = get_camera(camera_id)
        base = config.live_base_url.rstrip("/") if config.live_base_url else ""
        return {
            "camera_id": camera.id,
            "rtsp": camera.rtsp_url,
            "webrtc": f"{base}/{camera.id}" if base else None,
            "whep": f"{base}/{camera.id}/whep" if base else None,
            "hls": f"{base}/{camera.id}/index.m3u8" if base else None,
        }

    @app.post("/events", status_code=201)
    def create_event(
        payload: EventIn,
        _: None = Depends(require_token),
    ) -> dict[str, Any]:
        try:
            return service.create(payload.model_dump())
        except UnknownCamera as exc:
            raise HTTPException(
                status_code=404, detail=f"unknown camera: {exc.args[0]}"
            ) from exc
        except DisabledCamera as exc:
            raise HTTPException(
                status_code=409, detail=f"camera disabled: {exc.args[0]}"
            ) from exc

    @app.get("/events")
    def list_events(
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0, le=100000),
        camera_id: str | None = None,
        kind: str | None = None,
        since: str | None = None,
        _: None = Depends(require_token),
    ) -> dict[str, Any]:
        items = db.list(
            limit=limit, offset=offset, camera_id=camera_id, kind=kind, since=since
        )
        return {"items": items, "count": len(items)}

    @app.get("/events/{event_id}")
    def get_event(event_id: str, _: None = Depends(require_token)) -> dict[str, Any]:
        return event_or_404(event_id)

    @app.get("/events/{event_id}/clip")
    def get_clip(
        event_id: str,
        download: int = Query(default=0, ge=0, le=1),
        _: None = Depends(require_token),
    ):
        return _media_response(
            event_or_404(event_id),
            "clip_path",
            "s3_clip_key",
            storage,
            download=bool(download),
        )

    @app.get("/events/{event_id}/snapshot")
    def get_snapshot(
        event_id: str,
        download: int = Query(default=0, ge=0, le=1),
        _: None = Depends(require_token),
    ):
        return _media_response(
            event_or_404(event_id),
            "snapshot_path",
            "s3_snapshot_key",
            storage,
            download=bool(download),
        )

    @app.post("/cameras/{camera_id}/record/start")
    def start_recording(
        camera_id: str,
        payload: SegmentIn | None = None,
        _: None = Depends(require_token),
    ) -> dict[str, Any]:
        camera = get_camera(camera_id)
        if config.ingest or ingest.managed(camera.id):
            # A single-pull deployment owns this camera even while ingest is
            # stopped or between restarts. Opening a second RTSP session there
            # fights the retry loop (or the operator's explicit stop).
            raise HTTPException(
                status_code=409,
                detail=(
                    "ingest owns this camera; continuous recording would be a "
                    "second RTSP client"
                ),
            )
        try:
            return segments.start(
                config, camera, payload.segment_seconds if payload else None
            )
        except recorder.RecorderError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/cameras/{camera_id}/record/stop")
    def stop_recording(camera_id: str, _: None = Depends(require_token)) -> dict[str, Any]:
        try:
            return segments.stop(camera_id)
        except recorder.RecorderError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/segments/{camera_id}")
    def list_segments(
        camera_id: str,
        limit: int = Query(default=50, ge=1, le=500),
        _: None = Depends(require_token),
    ) -> dict[str, Any]:
        camera = get_camera(camera_id)
        directory = config.segments_dir / camera.id
        files = sorted(
            directory.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True
        )
        items = [
            {
                "name": path.name,
                "bytes": path.stat().st_size,
                "mtime": datetime.fromtimestamp(
                    path.stat().st_mtime, tz=timezone.utc
                ).isoformat(timespec="seconds"),
            }
            for path in files[:limit]
        ]
        return {"camera_id": camera.id, "items": items, "count": len(items)}

    @app.get("/segments/{camera_id}/{name}")
    def get_segment(
        camera_id: str,
        name: str,
        _: None = Depends(require_token),
    ):
        camera = get_camera(camera_id)
        if "/" in name or "\\" in name or not name.endswith(".mp4"):
            raise HTTPException(status_code=400, detail="invalid segment name")
        path = config.segments_dir / camera.id / name
        if not path.is_file():
            raise HTTPException(status_code=404, detail="unknown segment")
        return FileResponse(path, media_type="video/mp4", filename=name)

    @app.post("/cameras/{camera_id}/ingest")
    def control_ingest(
        camera_id: str,
        payload: CameraToggle,
        _: None = Depends(require_token),
    ) -> dict[str, Any]:
        camera = get_camera(camera_id)
        if payload.enabled:
            ingest.start(camera)
        else:
            ingest.stop(camera.id)
        return {"camera_id": camera.id, "ingest": ingest.status().get(camera.id)}

    return app


def _looks_like_mp4(data: bytes) -> bool:
    return len(data) >= 12 and data[4:8] in (b"ftyp", b"moov", b"mdat", b"wide", b"free")


def _media_response(
    event: dict[str, Any],
    local_key: str,
    s3_key: str,
    storage: Storage,
    *,
    download: bool = False,
):
    local = event.get(local_key)
    if local:
        path = Path(local)
        if path.is_file():
            media_type = "video/mp4" if path.suffix.lower() == ".mp4" else "image/jpeg"
            filename = path.name if download else None
            return FileResponse(path, media_type=media_type, filename=filename)
    key = event.get(s3_key)
    if key and storage.enabled:
        return RedirectResponse(storage.presign(key), status_code=307)
    raise HTTPException(status_code=404, detail="media not available")
