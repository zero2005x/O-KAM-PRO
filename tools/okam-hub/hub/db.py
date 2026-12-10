"""SQLite event storage.

One connection per operation keeps this safe under FastAPI's threadpool without
a global lock. WAL is enabled once at init so readers do not block the writer.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id           TEXT PRIMARY KEY,
    camera_id    TEXT NOT NULL,
    kind         TEXT NOT NULL,
    score        REAL,
    ts           TEXT NOT NULL,
    clip_path    TEXT,
    snapshot_path TEXT,
    s3_clip_key  TEXT,
    s3_snapshot_key TEXT,
    meta         TEXT,
    created_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts DESC);
CREATE INDEX IF NOT EXISTS idx_events_camera ON events(camera_id, ts DESC);
CREATE INDEX IF NOT EXISTS idx_events_kind ON events(kind, ts DESC);
CREATE TABLE IF NOT EXISTS upload_jobs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id      TEXT NOT NULL,
    camera_id     TEXT NOT NULL,
    media_type    TEXT NOT NULL,
    local_path    TEXT NOT NULL,
    s3_key        TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'pending',
    attempts      INTEGER NOT NULL DEFAULT 0,
    last_error    TEXT NOT NULL DEFAULT '',
    next_retry_at REAL NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL,
    UNIQUE(event_id, media_type)
);
CREATE INDEX IF NOT EXISTS idx_upload_jobs_status ON upload_jobs(status, next_retry_at);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)

    def init(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.path) as conn:
            # Incremental auto-vacuum lets the sweeper hand freed pages back
            # instead of letting the file grow forever. It only takes effect
            # for databases created from now on; existing files keep working
            # and are still bounded by retention.
            conn.execute("PRAGMA auto_vacuum=INCREMENTAL")
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def insert(self, event: dict[str, Any]) -> dict[str, Any]:
        record = {
            "id": event["id"],
            "camera_id": event["camera_id"],
            "kind": event["kind"],
            "score": event.get("score"),
            "ts": event.get("ts") or utc_now(),
            "clip_path": event.get("clip_path"),
            "snapshot_path": event.get("snapshot_path"),
            "s3_clip_key": event.get("s3_clip_key"),
            "s3_snapshot_key": event.get("s3_snapshot_key"),
            "meta": json.dumps(event.get("meta") or {}, ensure_ascii=False),
            "created_at": utc_now(),
        }
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO events
                  (id, camera_id, kind, score, ts, clip_path, snapshot_path,
                   s3_clip_key, s3_snapshot_key, meta, created_at)
                VALUES
                  (:id, :camera_id, :kind, :score, :ts, :clip_path, :snapshot_path,
                   :s3_clip_key, :s3_snapshot_key, :meta, :created_at)
                """,
                record,
            )
        return self.get(record["id"])  # type: ignore[return-value]

    def get(self, event_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
        return self._row(row) if row else None

    def list(
        self,
        *,
        limit: int = 50,
        camera_id: str | None = None,
        kind: str | None = None,
        since: str | None = None,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if camera_id:
            clauses.append("camera_id = ?")
            params.append(camera_id)
        if kind:
            clauses.append("kind = ?")
            params.append(kind)
        if since:
            clauses.append("ts >= ?")
            params.append(since)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(max(1, min(limit, 200)))
        params.append(max(0, int(offset)))
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM events {where} "
                "ORDER BY ts DESC, created_at DESC LIMIT ? OFFSET ?",
                params,
            ).fetchall()
        return [self._row(row) for row in rows]

    def delete(self, event_id: str) -> dict[str, Any] | None:
        event = self.get(event_id)
        if event is None:
            return None
        with self._connect() as conn:
            conn.execute("DELETE FROM events WHERE id = ?", (event_id,))
        return event

    def expired_before(self, ts: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM events WHERE ts < ? ORDER BY ts ASC", (ts,)
            ).fetchall()
        return [self._row(row) for row in rows]

    def referenced_media(self) -> set[str]:
        paths: set[str] = set()
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT clip_path, snapshot_path FROM events "
                "WHERE clip_path IS NOT NULL OR snapshot_path IS NOT NULL"
            ).fetchall()
        for row in rows:
            for value in row:
                if value:
                    paths.add(str(value))
        return paths

    def bytes_since(self, ts: str) -> tuple[int, int]:
        """(bytes, events) for events newer than ``ts``.

        Sizes live in ``meta.bytes`` (clip + snapshot). SQLite's JSON1 is built
        in on the supported Pythons; if it is missing the caller gets (0, count)
        rather than a wrong number.
        """
        with self._connect() as conn:
            try:
                row = conn.execute(
                    "SELECT COALESCE(SUM(CAST(json_extract(meta, '$.bytes') AS INTEGER)), 0),"
                    " COUNT(*) FROM events WHERE ts >= ?",
                    (ts,),
                ).fetchone()
                return int(row[0] or 0), int(row[1] or 0)
            except sqlite3.OperationalError:
                row = conn.execute(
                    "SELECT COUNT(*) FROM events WHERE ts >= ?", (ts,)
                ).fetchone()
                return 0, int(row[0] or 0)

    def count_since(self, ts: str) -> int:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) FROM events WHERE ts >= ?", (ts,)
            ).fetchone()
        return int(row[0]) if row else 0

    def oldest_ts(self) -> str | None:
        with self._connect() as conn:
            row = conn.execute("SELECT MIN(ts) FROM events").fetchone()
        return row[0] if row and row[0] else None

    def count(self) -> int:
        with self._connect() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM events").fetchone()[0])

    def update_upload(
        self,
        event_id: str,
        *,
        s3_clip_key: str | None = None,
        s3_snapshot_key: str | None = None,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE events SET s3_clip_key = COALESCE(?, s3_clip_key), "
                "s3_snapshot_key = COALESCE(?, s3_snapshot_key) WHERE id = ?",
                (s3_clip_key, s3_snapshot_key, event_id),
            )

    def update_meta(self, event_id: str, meta: dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE events SET meta = ? WHERE id = ?",
                (json.dumps(meta, ensure_ascii=False), event_id),
            )

    def enqueue_upload(
        self,
        *,
        event_id: str,
        camera_id: str,
        media_type: str,
        local_path: str,
        s3_key: str,
    ) -> int:
        now = utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO upload_jobs
                  (event_id, camera_id, media_type, local_path, s3_key,
                   status, attempts, last_error, next_retry_at, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 'pending', 0, '', 0, ?, ?)
                ON CONFLICT(event_id, media_type) DO UPDATE SET
                  local_path = excluded.local_path,
                  s3_key = excluded.s3_key,
                  status = CASE WHEN upload_jobs.status = 'done' THEN 'done' ELSE 'pending' END,
                  next_retry_at = CASE WHEN upload_jobs.status = 'done' THEN upload_jobs.next_retry_at ELSE 0 END,
                  updated_at = excluded.updated_at
                """,
                (event_id, camera_id, media_type, local_path, s3_key, now, now),
            )
            row = conn.execute(
                "SELECT id FROM upload_jobs WHERE event_id = ? AND media_type = ?",
                (event_id, media_type),
            ).fetchone()
            return int(row[0])

    def due_uploads(self, now_ts: float, limit: int = 16) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM upload_jobs WHERE status = 'pending' AND next_retry_at <= ? "
                "ORDER BY next_retry_at ASC, id ASC LIMIT ?",
                (now_ts, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def mark_upload_done(self, job_id: int) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE upload_jobs SET status = 'done', last_error = '', updated_at = ? WHERE id = ?",
                (utc_now(), job_id),
            )

    def mark_upload_retry(
        self,
        job_id: int,
        *,
        attempts: int,
        error: str,
        next_retry_at: float,
        failed: bool = False,
    ) -> None:
        status = "failed" if failed else "pending"
        with self._connect() as conn:
            conn.execute(
                "UPDATE upload_jobs SET status = ?, attempts = ?, last_error = ?, "
                "next_retry_at = ?, updated_at = ? WHERE id = ?",
                (status, attempts, error, next_retry_at, utc_now(), job_id),
            )

    def requeue_failed_uploads(self) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE upload_jobs SET status = 'pending', attempts = 0, next_retry_at = 0, "
                "updated_at = ? WHERE status = 'failed'",
                (utc_now(),),
            )
            return int(cur.rowcount or 0)

    def upload_counts(self) -> dict[str, int]:
        counts = {"pending": 0, "done": 0, "failed": 0}
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT status, COUNT(*) FROM upload_jobs GROUP BY status"
            ).fetchall()
        for status, count in rows:
            if status in counts:
                counts[status] = int(count)
        return counts

    def has_pending_uploads(self, event_id: str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM upload_jobs WHERE event_id = ? AND status IN ('pending', 'failed') LIMIT 1",
                (event_id,),
            ).fetchone()
        return row is not None

    @staticmethod
    def _row(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        try:
            item["meta"] = json.loads(item.get("meta") or "{}")
        except json.JSONDecodeError:
            item["meta"] = {"_raw": item.get("meta")}
        return item
