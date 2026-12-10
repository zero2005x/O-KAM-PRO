"""Retention: age-based deletion, quota reporting, no premature deletion."""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from hub import retention
from hub.config import Camera, Config
from hub.db import Database


def make_config(tmp_path: Path, **overrides) -> Config:
    values = dict(
        data_dir=tmp_path / "state",
        api_token="t",
        cameras=(Camera(id="cam1", rtsp_url="rtsp://127.0.0.1:1/x"),),
        retention_days=7,
    )
    values.update(overrides)
    config = Config(**values)
    for directory in (
        config.clips_dir, config.snapshots_dir, config.segments_dir,
        config.ring_dir, config.logs_dir,
    ):
        directory.mkdir(parents=True, exist_ok=True)
    return config


def insert_event(db: Database, tmp_path: Path, event_id: str, age_days: float) -> tuple[Path, Path]:
    state = tmp_path / "state"
    clip = state / "clips" / "cam1" / f"{event_id}.mp4"
    snap = state / "snapshots" / "cam1" / f"{event_id}.jpg"
    clip.parent.mkdir(parents=True, exist_ok=True)
    snap.parent.mkdir(parents=True, exist_ok=True)
    clip.write_bytes(b"x" * 100)
    snap.write_bytes(b"y" * 50)
    ts = datetime.now(timezone.utc) - timedelta(days=age_days)
    db.insert(
        {
            "id": event_id,
            "camera_id": "cam1",
            "kind": "motion",
            "ts": ts.isoformat(timespec="seconds"),
            "clip_path": str(clip),
            "snapshot_path": str(snap),
        }
    )
    return clip, snap


def test_expired_events_are_deleted_with_their_files(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    db = Database(config.db_path)
    db.init()
    old_clip, old_snap = insert_event(db, tmp_path, "evt_old", 8)
    new_clip, new_snap = insert_event(db, tmp_path, "evt_new", 1)

    report = retention.sweep(config, db)

    assert report["expired_events"] == 1
    assert db.get("evt_old") is None
    assert not old_clip.exists() and not old_snap.exists()
    assert db.get("evt_new") is not None
    assert new_clip.exists() and new_snap.exists()


def test_orphan_files_are_removed_but_not_fresh_ones(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    db = Database(config.db_path)
    db.init()
    orphan_old = config.clips_dir / "cam1" / "orphan-old.mp4"
    orphan_new = config.clips_dir / "cam1" / "orphan-new.mp4"
    for path in (orphan_old, orphan_new):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"z" * 10)
    old = time.time() - 7200
    import os

    os.utime(orphan_old, (old, old))

    report = retention.sweep(config, db)

    assert report["orphan_files"] >= 1
    assert not orphan_old.exists()
    assert orphan_new.exists()


def test_quota_never_deletes_unexpired_data(tmp_path: Path) -> None:
    config = make_config(tmp_path, quota_bytes=10)
    db = Database(config.db_path)
    db.init()
    clip, snap = insert_event(db, tmp_path, "evt_keep", 1)

    report = retention.sweep(config, db)

    assert report["over_quota"] is True
    assert report["usage_bytes"] > 10
    assert db.get("evt_keep") is not None
    assert clip.exists() and snap.exists()

    allowed, reason = retention.can_write(config)
    assert allowed is False
    assert "quota" in reason


def test_can_write_allows_without_quota(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    db = Database(config.db_path)
    db.init()
    insert_event(db, tmp_path, "evt_1", 1)
    assert retention.can_write(config) == (True, "")


def test_bytes_since_sums_meta_bytes(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    db = Database(config.db_path)
    db.init()
    now = datetime.now(timezone.utc)
    db.insert(
        {"id": "evt_a", "camera_id": "cam1", "kind": "motion",
         "ts": now.isoformat(timespec="seconds"), "meta": {"bytes": 1000}}
    )
    db.insert(
        {"id": "evt_b", "camera_id": "cam1", "kind": "motion",
         "ts": (now - timedelta(days=2)).isoformat(timespec="seconds"),
         "meta": {"bytes": 5000}}
    )
    since = (now - timedelta(days=1)).isoformat(timespec="seconds")
    assert db.bytes_since(since) == (1000, 1)


def test_ring_segments_expire_by_ring_seconds(tmp_path: Path) -> None:
    config = make_config(tmp_path, ring_seconds=10)
    db = Database(config.db_path)
    db.init()
    directory = config.ring_dir / "cam1"
    directory.mkdir(parents=True, exist_ok=True)
    names = ["20260101-000000.mp4", "20260101-000002.mp4", "20260101-000004.mp4"]
    paths = []
    for index, name in enumerate(names):
        path = directory / name
        path.write_bytes(b"t" * 10)
        stamp = time.time() - 3600 + index
        import os

        os.utime(path, (stamp, stamp))
        paths.append(path)

    report = retention.sweep(config, db)

    assert report["ring_freed_bytes"] > 0
    assert len(list(directory.glob("*.mp4"))) == 2  # newest two are always kept
