"""Single-client contract: no second camera session behind the supervisor."""

from __future__ import annotations

from pathlib import Path

import pytest

from hub import clips
from hub.budget import StorageBudget
from hub.config import Camera, Config
from hub.db import Database
from hub.events import EventService
from hub.storage import Storage


class FakeIngest:
    def __init__(self, managed: bool = True):
        self._managed = managed

    def managed(self, camera_id: str) -> bool:
        return self._managed

    def running(self, camera_id: str) -> bool:
        # Deliberately reports False: "managed but between restarts" must still
        # forbid a second RTSP session.
        return False


def make_service(tmp_path: Path, ingest) -> EventService:
    config = Config(
        data_dir=tmp_path / "state",
        api_token="t",
        cameras=(Camera(id="cam1", rtsp_url="rtsp://127.0.0.1:1/x"),),
        ingest=ingest is not None,
        max_clip_bytes=1024 * 1024,
        clip_reserve_bytes=1024 * 1024,
    )
    for directory in (
        config.clips_dir, config.snapshots_dir, config.segments_dir,
        config.ring_dir, config.logs_dir,
    ):
        directory.mkdir(parents=True, exist_ok=True)
    db = Database(config.db_path)
    db.init()
    storage = Storage(config)  # disabled: S3 is irrelevant to this contract
    return EventService(config, db, storage, ingest, budget=StorageBudget(config))


def fail(*args, **kwargs):  # pragma: no cover - only reached on contract breach
    raise AssertionError("a second camera session was opened")


def test_managed_camera_never_falls_back_to_direct(tmp_path: Path, monkeypatch) -> None:
    service = make_service(tmp_path, FakeIngest(managed=True))
    monkeypatch.setattr("hub.events.recorder.record_clip", fail)
    monkeypatch.setattr("hub.events.recorder.snapshot", fail)

    event = service.create(
        {
            "camera_id": "cam1",
            "kind": "doorbell",
            "record_clip": True,
            "snapshot": True,
            "upload": False,
        }
    )

    assert event["clip_path"] is None
    assert event["snapshot_path"] is None
    assert event["meta"]["single_client"] is True
    assert "clip_source" not in event["meta"]
    errors = " | ".join(event["meta"]["errors"])
    assert "ring buffer is empty" in errors
    assert "direct" not in errors
    # Reservation was released even though the clip failed.
    assert service.budget.status()["reserved_bytes"] == 0


def test_snapshot_can_come_from_ring_without_a_camera_session(
    tmp_path: Path, monkeypatch
) -> None:
    service = make_service(tmp_path, FakeIngest(managed=True))

    def no_clip(*args, **kwargs):
        raise clips.RecorderError("ring stale")

    def snapshot_from_ring(config, camera, out_path):
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(b"jpeg-from-ring")
        return out_path

    monkeypatch.setattr("hub.events.clips.clip_from_ring", no_clip)
    monkeypatch.setattr("hub.events.clips.snapshot_from_ring", snapshot_from_ring)
    monkeypatch.setattr("hub.events.recorder.snapshot", fail)

    event = service.create(
        {"camera_id": "cam1", "kind": "motion", "snapshot": True, "upload": False}
    )

    assert event["snapshot_path"]
    assert Path(event["snapshot_path"]).read_bytes() == b"jpeg-from-ring"
    assert event["meta"]["snapshot_source"] == "ring"
    assert "errors" not in event["meta"]


def test_stopped_worker_still_counts_as_single_client(tmp_path: Path, monkeypatch) -> None:
    service = make_service(tmp_path, FakeIngest(managed=False))
    monkeypatch.setattr("hub.events.recorder.record_clip", fail)
    monkeypatch.setattr("hub.events.recorder.snapshot", fail)

    event = service.create(
        {"camera_id": "cam1", "kind": "person", "record_clip": True, "snapshot": True}
    )

    assert event["clip_path"] is None and event["snapshot_path"] is None
    assert event["meta"]["single_client"] is True
    assert "ring buffer is empty" in " | ".join(event["meta"]["errors"])


def test_legacy_mode_explicitly_uses_direct(tmp_path: Path, monkeypatch) -> None:
    service = make_service(tmp_path, ingest=None)

    def fake_clip(config, camera, out_path, seconds=None):
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(b"direct-clip")
        return out_path

    def fake_snapshot(config, camera, out_path, timeout=15.0):
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(b"direct-jpeg")
        return out_path

    def fake_snapshot_from_clip(config, clip, out_path, at=None):
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(b"jpeg-from-clip")
        return out_path

    monkeypatch.setattr("hub.events.recorder.record_clip", fake_clip)
    monkeypatch.setattr("hub.events.recorder.snapshot", fake_snapshot)
    monkeypatch.setattr("hub.events.clips.snapshot_from_clip", fake_snapshot_from_clip)

    event = service.create(
        {
            "camera_id": "cam1",
            "kind": "person",
            "record_clip": True,
            "snapshot": True,
            "upload": False,
        }
    )

    assert event["meta"]["clip_source"] == "direct"
    assert event["meta"]["single_client"] is False
    assert event["meta"]["snapshot_source"] == "clip"


def test_quota_refusal_keeps_event_and_skips_media(tmp_path: Path, monkeypatch) -> None:
    import dataclasses

    from hub import retention

    service = make_service(tmp_path, FakeIngest(managed=True))
    base = retention.retained_usage(service.config)["total"]
    service.config = dataclasses.replace(service.config, quota_bytes=base + 10)
    service.budget = StorageBudget(service.config)
    monkeypatch.setattr("hub.events.recorder.record_clip", fail)

    event = service.create(
        {"camera_id": "cam1", "kind": "person", "record_clip": True}
    )

    assert event["clip_path"] is None
    assert event["meta"]["skipped"] == "quota"
    assert event["meta"]["bytes"] == 0
    assert service.budget.status()["denied"] == 1
