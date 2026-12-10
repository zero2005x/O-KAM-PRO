"""Retention, disk quota and automatic cleanup.

Two rules, in this order, and they never trade against each other:

1. **Age**: anything older than ``retention_days`` is deleted -- event rows,
   their clip/snapshot files, orphan files with no row, and continuous
   segments. Ring segments are a transient buffer and follow ``ring_seconds``.
2. **Quota**: if the retained data still exceeds ``quota_bytes``, the hub does
   *not* delete footage that has not expired. It reports ``over_quota`` and
   stops persisting new clips (``EventService`` asks :func:`can_write` first).

The point of rule 2 is that a 7-day policy and a quota can only both hold if
the quota is big enough. Shrinking the retention window silently would make
the "seven days" claim false.
"""

from __future__ import annotations

import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .config import Config
from .db import Database
from .ring import prune_ring, ring_files


def _walk_bytes(directory: Path) -> int:
    total = 0
    if not directory.is_dir():
        return 0
    for root, _dirs, files in os.walk(directory):
        for name in files:
            try:
                total += (Path(root) / name).stat().st_size
            except FileNotFoundError:
                continue
    return total


def _db_bytes(config: Config) -> int:
    total = 0
    for suffix in ("", "-wal", "-shm"):
        path = Path(str(config.db_path) + suffix)
        try:
            total += path.stat().st_size
        except FileNotFoundError:
            continue
    return total


def retained_usage(config: Config) -> dict:
    """Bytes covered by ``quota_bytes``.

    Scope decision: the quota covers *retained* data only -- event clips,
    snapshots, continuous segments and the database. The ring buffer is a
    transient operational buffer with its own byte cap (``ring_max_bytes``), and
    assembly temp files live under the data dir only for the duration of one
    clip. Both are still bounded, but they are not what "seven days of events"
    means, and mixing them into the quota made the limit look tighter or looser
    than it was.
    """
    items = {
        "clips": _walk_bytes(config.clips_dir),
        "snapshots": _walk_bytes(config.snapshots_dir),
        "segments": _walk_bytes(config.segments_dir),
        "database": _db_bytes(config),
    }
    items["total"] = sum(items.values())
    return items


def usage_breakdown(config: Config) -> dict:
    items = retained_usage(config)
    items["ring"] = _walk_bytes(config.ring_dir)
    items["temp"] = _walk_bytes(config.data_dir) - items["total"] - items["ring"]
    items["total"] = items["total"] + items["ring"]
    return items


def can_write(config: Config, extra_bytes: int = 0) -> tuple[bool, str]:
    """Legacy helper; :class:`hub.budget.StorageBudget` is the enforcement path."""
    used = retained_usage(config)["total"]
    if config.quota_bytes and used + extra_bytes > config.quota_bytes:
        return False, (
            f"quota exceeded: retained={used} quota={config.quota_bytes} "
            f"requested={extra_bytes}"
        )
    try:
        import shutil

        free = shutil.disk_usage(config.data_dir).free
    except OSError:
        free = 0
    if config.min_free_bytes and free - extra_bytes < config.min_free_bytes:
        return False, (
            f"disk reserve: free={free} min_free={config.min_free_bytes} "
            f"requested={extra_bytes}"
        )
    return True, ""


def _clean_temp_dirs(config: Config, now: float, report: dict) -> None:
    """Remove clip assembly dirs that were left behind by a crash."""
    if not config.data_dir.is_dir():
        return
    for path in config.data_dir.glob("clip-*"):
        if not path.is_dir():
            continue
        try:
            age = now - path.stat().st_mtime
            if age < 3600:
                continue
            import shutil

            size = _walk_bytes(path)
            shutil.rmtree(path, ignore_errors=True)
            report["temp_dirs_removed"] += 1
            report["freed_bytes"] += size
        except OSError as exc:
            report["errors"].append(f"temp {path.name}: {exc}")


def sweep(config: Config, db: Database, *, now: float | None = None) -> dict:
    """Delete expired data and report the resulting storage state."""
    now = time.time() if now is None else now
    cutoff_dt = datetime.fromtimestamp(now, tz=timezone.utc) - timedelta(
        days=max(1, config.retention_days)
    )
    cutoff = cutoff_dt.isoformat(timespec="seconds")

    report = {
        "at": datetime.fromtimestamp(now, tz=timezone.utc).isoformat(timespec="seconds"),
        "cutoff": cutoff,
        "retention_days": config.retention_days,
        "expired_events": 0,
        "deleted_files": 0,
        "freed_bytes": 0,
        "orphan_files": 0,
        "temp_dirs_removed": 0,
        "ring_freed_bytes": 0,
        "errors": [],
    }

    for event in db.expired_before(cutoff):
        if db.has_pending_uploads(event["id"]):
            report.setdefault("protected_pending_uploads", 0)
            report["protected_pending_uploads"] += 1
            continue
        for key in ("clip_path", "snapshot_path"):
            raw = event.get(key)
            if not raw:
                continue
            path = Path(raw)
            try:
                size = path.stat().st_size
                path.unlink()
                report["deleted_files"] += 1
                report["freed_bytes"] += size
            except FileNotFoundError:
                pass
            except OSError as exc:
                report["errors"].append(f"{path.name}: {exc}")
        db.delete(event["id"])
        report["expired_events"] += 1

    referenced = db.referenced_media()
    orphan_grace = 3600
    for directory in (config.clips_dir, config.snapshots_dir):
        if not directory.is_dir():
            continue
        for path in directory.rglob("*"):
            if not path.is_file():
                continue
            if str(path) in referenced:
                continue
            try:
                age = now - path.stat().st_mtime
                if age < orphan_grace:
                    continue
                size = path.stat().st_size
                path.unlink()
                report["orphan_files"] += 1
                report["freed_bytes"] += size
            except FileNotFoundError:
                continue
            except OSError as exc:
                report["errors"].append(f"{path.name}: {exc}")

    # Continuous segments are retained data too; the same cutoff applies.
    if config.segments_dir.is_dir():
        for path in config.segments_dir.rglob("*.mp4"):
            try:
                if now - path.stat().st_mtime <= (config.retention_days * 86400):
                    continue
                size = path.stat().st_size
                path.unlink()
                report["deleted_files"] += 1
                report["freed_bytes"] += size
            except FileNotFoundError:
                continue
            except OSError as exc:
                report["errors"].append(f"{path.name}: {exc}")

    _clean_temp_dirs(config, now, report)

    for camera in config.cameras:
        report["ring_freed_bytes"] += prune_ring(config, camera.id, now)

    # Bound the WAL and hand freed pages back when the database is in
    # incremental auto-vacuum mode (set on new databases).
    try:
        with db._connect() as conn:  # noqa: SLF001 - same module family
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            conn.execute("PRAGMA incremental_vacuum(64)")
    except Exception as exc:  # noqa: BLE001 - cleanup must not fail the sweep
        report["errors"].append(f"db maintenance: {type(exc).__name__}: {exc}")

    retained = retained_usage(config)
    ring = _walk_bytes(config.ring_dir)
    over = bool(config.quota_bytes and retained["total"] > config.quota_bytes)
    report.update(
        usage_bytes=retained["total"] + ring,
        retained_bytes=retained["total"],
        ring_bytes=ring,
        usage=retained,
        quota_bytes=config.quota_bytes,
        over_quota=over,
        events=db.count(),
        ring_segments=sum(len(ring_files(config, camera.id)) for camera in config.cameras),
    )
    return report


class Sweeper:
    """Runs :func:`sweep` on a timer in a background thread."""

    def __init__(self, config: Config, db: Database):
        self.config = config
        self.db = db
        self.last: dict | None = None
        self._stop = None

    def run_once(self) -> dict:
        self.last = sweep(self.config, self.db)
        return self.last

    def start(self):
        import threading

        self._stop = threading.Event()

        def loop() -> None:
            while not self._stop.wait(max(10, self.config.sweep_interval)):
                try:
                    self.run_once()
                except Exception as exc:  # noqa: BLE001 - a sweep must not kill the API
                    self.last = {"error": f"{type(exc).__name__}: {exc}"}

        thread = threading.Thread(target=loop, name="hub-sweeper", daemon=True)
        thread.start()
        return thread

    def stop(self) -> None:
        if self._stop is not None:
            self._stop.set()
