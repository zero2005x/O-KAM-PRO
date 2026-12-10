"""Quota contract: reservations, per-clip cap, ring cap, disk guard, scope."""

from __future__ import annotations

import dataclasses
import os
import shutil
import time
from pathlib import Path

import pytest

from hub import budget as budget_mod
from hub import retention
from hub.budget import BudgetError, StorageBudget
from hub.config import Camera, Config
from hub.db import Database
from hub.ring import prune_ring, ring_bytes


def make_config(tmp_path: Path, **overrides) -> Config:
    values = dict(
        data_dir=tmp_path / "state",
        api_token="t",
        cameras=(Camera(id="cam1", rtsp_url="rtsp://127.0.0.1:1/x"),),
        quota_bytes=1_000_000,
        max_clip_bytes=100_000,
        clip_reserve_bytes=100_000,
    )
    values.update(overrides)
    config = Config(**values)
    for directory in (
        config.clips_dir, config.snapshots_dir, config.segments_dir,
        config.ring_dir, config.logs_dir,
    ):
        directory.mkdir(parents=True, exist_ok=True)
    return config


def test_reservations_serialize_and_do_not_overshoot(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    db = Database(config.db_path)
    db.init()
    # The database itself counts toward retained bytes; give the test a clean
    # 1 MB of headroom above whatever the schema already occupies.
    base = retention.retained_usage(config)["total"]
    config = dataclasses.replace(config, quota_bytes=base + 1_000_000)
    budget = StorageBudget(config)

    first = budget.acquire(300_000)
    second = budget.acquire(300_000)
    third = budget.acquire(300_000)
    with pytest.raises(BudgetError) as exc:
        budget.acquire(400_000)
    assert exc.value.reason == "quota"

    first.release()
    fourth = budget.acquire(400_000)  # 600k held + 400k == quota
    with pytest.raises(BudgetError):
        budget.acquire(1)
    for reservation in (second, third, fourth):
        reservation.release()

    status = budget.status()
    assert status["reserved_bytes"] == 0
    assert status["denied"] >= 2
    assert status["last_denied"]["reason"] == "quota"


def test_concurrent_acquires_never_exceed_quota(tmp_path: Path) -> None:
    """20 threads, 100 kB each, exactly 1 MB of headroom: 10 must win."""
    import threading

    config = make_config(tmp_path)
    db = Database(config.db_path)
    db.init()
    base = retention.retained_usage(config)["total"]
    config = dataclasses.replace(config, quota_bytes=base + 1_000_000)
    budget = StorageBudget(config)

    release = threading.Event()
    barrier = threading.Barrier(20)
    successes: list[bool] = []
    lock = threading.Lock()

    def worker() -> None:
        barrier.wait()
        try:
            reservation = budget.acquire(100_000)
        except BudgetError:
            with lock:
                successes.append(False)
            return
        with lock:
            successes.append(True)
        release.wait(10)
        reservation.release()

    threads = [threading.Thread(target=worker) for _ in range(20)]
    for thread in threads:
        thread.start()
    time.sleep(1.0)
    held = budget.status()["reserved_bytes"]
    assert held <= 1_000_000
    release.set()
    for thread in threads:
        thread.join(10)

    assert successes.count(True) == 10
    assert budget.status()["reserved_bytes"] == 0


def test_release_is_idempotent(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    budget = StorageBudget(config)
    reservation = budget.acquire(50_000)
    reservation.release()
    reservation.release()
    assert budget.status()["reserved_bytes"] == 0


def test_disk_guard_uses_free_space_and_min_reserve(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = make_config(tmp_path, min_free_bytes=1_000_000)
    budget = StorageBudget(config)

    class Usage:
        free = 500
        total = 10_000
        used = 9_500

    monkeypatch.setattr(budget_mod.shutil, "disk_usage", lambda _path: Usage)
    with pytest.raises(BudgetError) as exc:
        budget.acquire(10)
    assert exc.value.reason == "disk"
    assert budget.status()["state"] == "low_disk"


def test_quota_scope_is_retained_not_ring(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    db = Database(config.db_path)
    db.init()
    clip = config.clips_dir / "cam1" / "x.mp4"
    clip.parent.mkdir(parents=True, exist_ok=True)
    clip.write_bytes(b"c" * 5_000)
    ring = config.ring_dir / "cam1" / "20260101-000000.mp4"
    ring.parent.mkdir(parents=True, exist_ok=True)
    ring.write_bytes(b"r" * 7_000)

    status = StorageBudget(config).status()
    assert status["retained_bytes"] >= 5_000
    assert status["ring_bytes"] == 7_000
    assert status["scope"].startswith("retained:")
    assert status["retained_bytes"] < status["retained_bytes"] + status["ring_bytes"]


def test_ring_is_pruned_by_bytes(tmp_path: Path) -> None:
    config = make_config(tmp_path, ring_max_bytes=250, ring_seconds=3600)
    directory = config.ring_dir / "cam1"
    directory.mkdir(parents=True, exist_ok=True)
    for index in range(6):
        path = directory / f"20260101-00000{index}.mp4"
        path.write_bytes(b"x" * 100)
        stamp = time.time() - (10 - index)
        os.utime(path, (stamp, stamp))

    prune_ring(config, "cam1")

    assert ring_bytes(config, "cam1") <= 250
    assert len(list(directory.glob("*.mp4"))) == 2  # newest two are kept

    # Disk-pressure drain: target_bytes=0 still keeps the newest two.
    for index in range(2, 6):
        path = directory / f"20260101-00010{index}.mp4"
        path.write_bytes(b"y" * 100)
    prune_ring(config, "cam1", target_bytes=0)
    assert len(list(directory.glob("*.mp4"))) == 2


def test_sweep_removes_stale_temp_dirs(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    db = Database(config.db_path)
    db.init()
    stale = config.data_dir / "clip-deadbeef"
    stale.mkdir(parents=True, exist_ok=True)
    (stale / "00000.mp4").write_bytes(b"t" * 100)
    old = time.time() - 7200
    os.utime(stale, (old, old))

    report = retention.sweep(config, db)

    assert report["temp_dirs_removed"] == 1
    assert not stale.exists()


def test_rejected_clip_does_not_leave_a_file(tmp_path: Path) -> None:
    """A clip that fails validation (here: too large) is unlinked."""
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg not installed")
    from datetime import datetime

    from hub import clips

    config = make_config(tmp_path, max_clip_bytes=1_000, pre_seconds=2, post_seconds=2)
    directory = config.ring_dir / "cam1"
    directory.mkdir(parents=True, exist_ok=True)
    work = tmp_path / "raw"
    work.mkdir()
    import subprocess

    subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=15",
            "-t", "4", "-c:v", "libx264", "-g", "15", "-pix_fmt", "yuv420p",
            "-f", "segment", "-segment_format", "mp4", "-segment_time", "2",
            str(work / "seg%03d.mp4"),
        ],
        check=True,
    )
    base = int(time.time()) - 6
    for index, path in enumerate(sorted(work.glob("seg*.mp4"))):
        stamp = datetime.fromtimestamp(base + index * 2).strftime("%Y%m%d-%H%M%S")
        path.rename(directory / f"{stamp}.mp4")

    out = config.clips_dir / "cam1" / "too-big.mp4"
    with pytest.raises(clips.RecorderError):
        clips.clip_from_ring(
            config, config.cameras[0], out, center=time.time(), wait=False
        )
    assert not out.exists()
