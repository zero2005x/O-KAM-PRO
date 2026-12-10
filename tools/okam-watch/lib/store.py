#!/usr/bin/env python3
"""Event store: what was seen, what was decided, and what still needs sending.

SQLite rather than JSONL because the digest needs a query ("everything since
the last digest that was not suppressed") and retention needs a delete, both
of which are one statement here and a rewrite-the-whole-file dance otherwise.

Retention is part of the design, not an afterthought. The project's own legal
review (docs/FACE_WATCHLIST_FEASIBILITY.md section 9.4) calls for keeping only
what is needed and for a bounded retention period; a home watchlist that
silently accumulates months of crops of passers-by is exactly the outcome the
"least intrusive means" test is meant to prevent.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    seen_at       REAL    NOT NULL,          -- epoch seconds (UTC)
    local_time    TEXT    NOT NULL,          -- ISO local time, for the digest
    identity      TEXT    NOT NULL,          -- known | ambiguous | unknown | missed
    person_name   TEXT,
    similarity    REAL,
    action        TEXT    NOT NULL,          -- immediate | digest | ignore
    reason        TEXT    NOT NULL,
    image_path    TEXT,                      -- crop on disk, if any
    frame_path    TEXT,                      -- full frame on disk, if any
    notified      INTEGER NOT NULL DEFAULT 0,
    source        TEXT                       -- snapshot | stream | cloud
);
CREATE INDEX IF NOT EXISTS idx_events_seen ON events(seen_at);
CREATE INDEX IF NOT EXISTS idx_events_pending ON events(notified, action);

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- Clip recheck queue (docs/EVENT_CLIP_INTEGRATION.md section 1). The watcher
-- only ever INSERTs here; a separate worker owns everything else.
CREATE TABLE IF NOT EXISTS clip_requests (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id     INTEGER,          -- events.id, when the event was recorded
    event_when   REAL    NOT NULL, -- epoch seconds, when the visitor was seen
    state        TEXT    NOT NULL, -- pending | running | done | failed | skipped
    attempts     INTEGER NOT NULL DEFAULT 0,
    requested_at REAL    NOT NULL,
    started_at   REAL,
    finished_at  REAL,
    reason       TEXT,             -- why it was queued
    clip_name    TEXT,             -- the _010 file that was used, if any
    clip_delay_s REAL,             -- event_when -> clip start time
    outcome      TEXT,             -- json: fused verdict, per-frame detail
    last_error   TEXT
);
CREATE INDEX IF NOT EXISTS idx_clip_requests_state
    ON clip_requests(state, requested_at);
"""

#: Columns added to `events` after the table first shipped. SQLite has no
#: `ADD COLUMN IF NOT EXISTS`, so each is applied only when `PRAGMA
#: table_info` says it is absent; `CREATE TABLE IF NOT EXISTS` cannot do this
#: because it leaves an existing table exactly as it was. The Pi's database is
#: the one file in this project that cannot be regenerated, so the migration
#: runs on every open and must be a no-op when there is nothing to do.
RECHECK_COLUMNS = (
    ("recheck_identity", "TEXT"),
    ("recheck_person_name", "TEXT"),
    ("recheck_similarity", "REAL"),
    ("recheck_at", "REAL"),
    #: When the event actually happened, as opposed to `seen_at`, which is when
    #: the Pi got around to recording it. The two differ by the whole capture
    #: path -- measured at 20-60 s, and 59 s on the one occasion it was timed --
    #: and an event at 05:59:50 that is recorded at 06:00:40 was being logged
    #: with the later time, so the 23:00-06:00 window was evaluated against the
    #: wrong side of its boundary. NULL for rows written before this column
    #: existed; readers fall back to `seen_at` for those.
    ("event_at", "REAL"),
)

#: A request is only ever in one of these. The last three are terminal.
CLIP_STATES = ("pending", "running", "done", "failed", "skipped")
TERMINAL_CLIP_STATES = ("done", "failed", "skipped")


@dataclass
class EventRecord:
    seen_at: float
    local_time: str
    identity: str
    action: str
    reason: str
    person_name: str | None = None
    similarity: float | None = None
    image_path: str | None = None
    frame_path: str | None = None
    source: str | None = None
    #: When the event happened, epoch seconds. Distinct from `seen_at` (when
    #: the Pi recorded it) by the whole capture path: the camera wakes, the
    #: stream starts and a frame is decoded, measured at 20-60 s and 59 s on
    #: the one occasion it was timed. `local_time` is derived from THIS, because
    #: the forbidden-window rules must be evaluated against the moment the
    #: doorbell fired, not the moment a picture of it finally existed.
    event_at: float | None = None
    #: Whether a notification actually went out for this event. Surfaced so the
    #: web page can tell "the rules said alert" from "an alert was delivered" --
    #: the two differ whenever every configured channel fails.
    notified: bool = False
    id: int | None = None
    #: Written only by the clip worker in live mode (spec section 3 step 4).
    #: Observe mode must leave these NULL, which is what makes "observe wrote
    #: nothing but the queue" a property the database can be checked for.
    recheck_identity: str | None = None
    recheck_person_name: str | None = None
    recheck_similarity: float | None = None
    recheck_at: float | None = None


@dataclass
class ClipRequest:
    """One row of `clip_requests`: a queued, running or finished recheck."""

    event_when: float
    state: str
    requested_at: float
    event_id: int | None = None
    attempts: int = 0
    started_at: float | None = None
    finished_at: float | None = None
    reason: str | None = None
    clip_name: str | None = None
    clip_delay_s: float | None = None
    outcome: dict | None = None
    last_error: str | None = None
    id: int | None = None


def _row_to_clip(row: sqlite3.Row) -> ClipRequest:
    outcome = row["outcome"]
    if outcome:
        try:
            outcome = json.loads(outcome)
        except (TypeError, ValueError):
            # A truncated or hand-edited row must not take the summary down.
            outcome = {"_unparseable": str(row["outcome"])[:200]}
    else:
        outcome = None
    return ClipRequest(
        id=row["id"], event_id=row["event_id"], event_when=row["event_when"],
        state=row["state"], attempts=row["attempts"],
        requested_at=row["requested_at"], started_at=row["started_at"],
        finished_at=row["finished_at"], reason=row["reason"],
        clip_name=row["clip_name"], clip_delay_s=row["clip_delay_s"],
        outcome=outcome, last_error=row["last_error"],
    )


class EventStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.path), timeout=15.0)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(SCHEMA)
        self._conn.commit()
        self._migrate_events()
        #: Rows removed from `clip_requests` by the last `purge()`. Kept beside
        #: the events count because `purge` already has a caller that treats
        #: its return value as "events deleted", and changing that meaning
        #: would silently change the retention log line.
        self.last_purged_clip_requests = 0
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    def _migrate_events(self) -> None:
        """Add the post-hoc `recheck_*` columns, once, idempotently."""
        existing = {row["name"] for row in
                    self._conn.execute("PRAGMA table_info(events)")}
        added = [name for name, _kind in RECHECK_COLUMNS if name not in existing]
        for name, kind in RECHECK_COLUMNS:
            if name in existing:
                continue
            self._conn.execute(f"ALTER TABLE events ADD COLUMN {name} {kind}")
        if added:
            self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "EventStore":
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    # -- writes ------------------------------------------------------------
    def record(self, event: EventRecord) -> int:
        cur = self._conn.execute(
            """INSERT INTO events
               (seen_at, event_at, local_time, identity, person_name, similarity,
                action, reason, image_path, frame_path, source)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (event.seen_at, event.event_at, event.local_time, event.identity,
             event.person_name, event.similarity, event.action, event.reason,
             event.image_path, event.frame_path, event.source),
        )
        self._conn.commit()
        event.id = int(cur.lastrowid)
        return event.id

    def record_missed(self, when, event_id: str) -> int:
        """Record a cloud event that happened but can no longer be verified.

        The camera can only photograph *now*. An event buffered while the
        service was down -- or one a slow poll delivered too late -- has nobody
        left in front of it, so waking the camera would attach a fresh frame to
        a stale event and report it as if it had just happened.

        Those are recorded rather than dropped. "The doorbell fired at 03:40
        and we have no picture of it" is information the digest reader needs;
        a silent gap looks like nothing happened.

        `when` is the event's own time and it must reach BOTH columns. This
        used to pass `time.time()` as `seen_at` while putting `when` in
        `local_time`, so the two disagreed by however long the event had been
        waiting -- measured at up to 8 hours on this dataset, which is far
        outside anything the capture path can explain. Every query that
        substitutes `seen_at` for the event time (the digest window, the
        retention sweep, the ordering) then saw a different moment than the
        rule engine had judged.
        """
        when_dt = when or dt.datetime.now()
        # A naive datetime is local time, which is what `.timestamp()` assumes.
        when_epoch = when_dt.timestamp()
        return self.record(EventRecord(
            seen_at=time.time(),
            event_at=when_epoch,
            local_time=when_dt.isoformat(timespec="seconds"),
            identity="missed",
            # digest, not ignore: a missed event must not wake anyone, but it
            # must reach the summary. `pending_digest` selects on
            # action='digest', so "ignore" would have dropped these silently --
            # which is exactly the silent gap this record exists to prevent.
            action="digest",
            reason=f"cloud event {event_id} arrived too late to photograph",
            source="cloud",
        ))

    def mark_notified(self, ids: list[int]) -> None:
        if not ids:
            return
        self._conn.executemany(
            "UPDATE events SET notified = 1 WHERE id = ?", [(i,) for i in ids]
        )
        self._conn.commit()

    def apply_recheck(self, event_id: int, *, identity: str, person_name,
                      similarity, at: float | None = None) -> bool:
        """Write the clip recheck verdict onto an event (live mode only).

        Deliberately one statement, and deliberately separate from
        `finish_clip_request`: observe mode calls one and never the other, so
        "did the rewrite path run?" is answerable by looking at the columns.
        """
        cur = self._conn.execute(
            """UPDATE events
                  SET recheck_identity = ?, recheck_person_name = ?,
                      recheck_similarity = ?, recheck_at = ?
                WHERE id = ?""",
            (identity, person_name, similarity,
             time.time() if at is None else at, event_id),
        )
        self._conn.commit()
        return cur.rowcount == 1

    # -- clip requests -----------------------------------------------------
    def enqueue_clip_request(self, event_when: float, *, event_id: int | None = None,
                             reason: str = "", requested_at: float | None = None) -> int:
        """Queue one recheck. ONE INSERT, no camera contact, no waiting.

        This is the whole of the watcher's involvement in the feature (spec
        section 2); anything slower here would sit inside the poll loop and
        delay the next event.
        """
        cur = self._conn.execute(
            """INSERT INTO clip_requests
               (event_id, event_when, state, requested_at, reason)
               VALUES (?, ?, 'pending', ?, ?)""",
            (event_id, float(event_when),
             time.time() if requested_at is None else requested_at, reason),
        )
        self._conn.commit()
        return int(cur.lastrowid)

    def claim_clip_request(self, *, now: float | None = None) -> ClipRequest | None:
        """Take the oldest pending request, atomically, or return None.

        Compare-and-swap rather than SELECT-then-UPDATE: the conditional
        UPDATE is the atomic step, and only the caller whose UPDATE changed a
        row owns the request. A second worker -- or a restarted service whose
        previous process is still finishing a cycle -- cannot take the same
        row twice, which matters because the row is a claim on the camera.
        """
        now = time.time() if now is None else now
        while True:
            row = self._conn.execute(
                """SELECT * FROM clip_requests WHERE state = 'pending'
                   ORDER BY requested_at ASC, id ASC LIMIT 1"""
            ).fetchone()
            if row is None:
                return None
            cur = self._conn.execute(
                """UPDATE clip_requests
                      SET state = 'running', started_at = ?, attempts = attempts + 1
                    WHERE id = ? AND state = 'pending'""",
                (now, row["id"]),
            )
            self._conn.commit()
            if cur.rowcount == 1:
                claimed = _row_to_clip(row)
                claimed.state = "running"
                claimed.started_at = now
                claimed.attempts += 1
                return claimed
            # Lost the race; the winner owns this row. Try the next pending one.

    def finish_clip_request(self, request_id: int, *, state: str,
                            clip_name: str | None = None,
                            clip_delay_s: float | None = None,
                            outcome: dict | None = None,
                            last_error: str | None = None,
                            finished_at: float | None = None) -> bool:
        """Mark a claim finished. `state` must be terminal.

        `clip_name`/`clip_delay_s`/`outcome` use COALESCE so a later failure
        cannot erase what an earlier attempt already measured. `last_error` is
        written as given, so a success genuinely clears it.
        """
        if state not in TERMINAL_CLIP_STATES:
            raise ValueError(
                f"finish_clip_request state must be one of "
                f"{TERMINAL_CLIP_STATES}, got {state!r}")
        payload = (json.dumps(outcome, ensure_ascii=False, sort_keys=True)
                   if outcome is not None else None)
        cur = self._conn.execute(
            """UPDATE clip_requests
                  SET state = ?, finished_at = ?,
                      clip_name = COALESCE(?, clip_name),
                      clip_delay_s = COALESCE(?, clip_delay_s),
                      outcome = COALESCE(?, outcome),
                      last_error = ?
                WHERE id = ?""",
            (state, time.time() if finished_at is None else finished_at,
             clip_name, clip_delay_s, payload, last_error, request_id),
        )
        self._conn.commit()
        return cur.rowcount == 1

    def requeue_stale_clip_requests(self, *, older_than: float = 900.0,
                                    now: float | None = None) -> int:
        """Return rows stuck in `running` to `pending`.

        A worker killed mid-fetch (systemd restart, power cut) leaves its claim
        `running` forever, and nothing would ever look at it again. Called at
        worker startup; the attempt count is deliberately not reset, because
        the camera cost of that attempt was real.
        """
        now = time.time() if now is None else now
        cur = self._conn.execute(
            """UPDATE clip_requests
                  SET state = 'pending', started_at = NULL,
                      last_error = 'interrupted before finish; requeued'
                WHERE state = 'running'
                  AND (started_at IS NULL OR started_at < ?)""",
            (now - older_than,),
        )
        self._conn.commit()
        return cur.rowcount

    # -- reads -------------------------------------------------------------
    def pending_digest(self, limit: int = 500) -> list[EventRecord]:
        rows = self._conn.execute(
            """SELECT * FROM events
               WHERE notified = 0 AND action = 'digest'
               ORDER BY seen_at ASC LIMIT ?""",
            (limit,),
        ).fetchall()
        return [_row_to_event(r) for r in rows]

    def counts_since(self, since_epoch: float) -> dict:
        rows = self._conn.execute(
            """SELECT identity, action, COUNT(*) AS n FROM events
               WHERE seen_at >= ? GROUP BY identity, action""",
            (since_epoch,),
        ).fetchall()
        return {f"{r['identity']}/{r['action']}": r["n"] for r in rows}

    def recent(self, limit: int = 20) -> list[EventRecord]:
        rows = self._conn.execute(
            "SELECT * FROM events ORDER BY seen_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [_row_to_event(r) for r in rows]

    def get_event(self, event_id: int) -> EventRecord | None:
        row = self._conn.execute(
            "SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
        return _row_to_event(row) if row else None

    def clip_requests(self, *, since: float | None = None,
                      states: tuple[str, ...] | list[str] | None = None,
                      limit: int | None = None) -> list[ClipRequest]:
        """Rows for the observation report, oldest first."""
        where, params = [], []
        if since is not None:
            where.append("requested_at >= ?")
            params.append(since)
        if states:
            where.append("state IN (" + ",".join("?" * len(states)) + ")")
            params.extend(states)
        sql = "SELECT * FROM clip_requests"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY requested_at ASC, id ASC"
        if limit is not None:
            sql += " LIMIT ?"
            params.append(limit)
        return [_row_to_clip(r) for r in self._conn.execute(sql, params)]

    def clip_request_counts(self, *, since: float | None = None) -> dict[str, int]:
        sql = "SELECT state, COUNT(*) AS n FROM clip_requests"
        params: list = []
        if since is not None:
            sql += " WHERE requested_at >= ?"
            params.append(since)
        sql += " GROUP BY state"
        return {r["state"]: r["n"] for r in self._conn.execute(sql, params)}

    def pending_clip_request_count(self) -> int:
        row = self._conn.execute(
            "SELECT COUNT(*) AS n FROM clip_requests WHERE state = 'pending'"
        ).fetchone()
        return int(row["n"])

    def last_clip_started_at(self) -> float | None:
        """When the most recent fetch started, or None. Drives the rate limit."""
        row = self._conn.execute(
            "SELECT MAX(started_at) AS t FROM clip_requests").fetchone()
        return row["t"]

    # -- maintenance -------------------------------------------------------
    def purge(self, retention_days: int) -> int:
        """Delete events older than the retention window, and their files.

        `clip_requests` is purged with the same cutoff, and this is a decision
        rather than an oversight. A recheck row holds the fused verdict, the
        per-frame detail and the person's name when one was recognised --
        derived personal data about the same visitor as the event it points at.
        The project keeps events for `retention_days` because that is what the
        legal review (docs/FACE_WATCHLIST_FEASIBILITY.md 9.4) allows, and a
        queue of verdicts that outlives the events would quietly break exactly
        that bound. It also stops the table growing one row per inadequate
        event forever. Pending rows are not exempt: an event older than the
        window has no clip left worth fetching.

        The count of removed requests is left on `last_purged_clip_requests`
        rather than folded into the return value, which callers already read
        as "events deleted".
        """
        cutoff = time.time() - retention_days * 86400
        rows = self._conn.execute(
            "SELECT id, image_path, frame_path FROM events WHERE seen_at < ?",
            (cutoff,),
        ).fetchall()
        for row in rows:
            for key in ("image_path", "frame_path"):
                if row[key]:
                    try:
                        Path(row[key]).unlink(missing_ok=True)
                    except OSError:
                        pass
        self._conn.execute("DELETE FROM events WHERE seen_at < ?", (cutoff,))
        removed = self._conn.execute(
            "DELETE FROM clip_requests WHERE event_when < ?", (cutoff,))
        self.last_purged_clip_requests = removed.rowcount
        self._conn.commit()
        return len(rows)

    def sweep_captures(self, captures_dir: Path, retention_days: int) -> int:
        """Delete capture files that no event points at and that are past retention.

        `purge` deletes the files belonging to the events it removes, which is
        not the same as emptying the directory. A capture is written before the
        event row exists, so a run that fails between the two -- or an event
        dropped for any other reason -- leaves a JPEG that nothing references
        and nothing will ever delete. Measured 2026-09-20: 48 files in
        `state/captures` and no mechanism that could ever remove the
        unreferenced ones, on a directory whose whole content is photographs of
        people.

        The age check uses the file's own mtime rather than the event's
        timestamp, because for an orphan there is no event to ask: the file is
        all there is. Retention matches the event window, so the two cannot
        disagree about how long a visitor's photograph may stay.
        """
        cutoff = time.time() - retention_days * 86400
        referenced: set[str] = set()
        for row in self._conn.execute(
                "SELECT image_path, frame_path FROM events"):
            for value in (row["image_path"], row["frame_path"]):
                if value:
                    referenced.add(Path(value).name)

        removed = 0
        for path in sorted(captures_dir.glob("*")):
            if not path.is_file() or path.name in referenced:
                continue
            try:
                if path.stat().st_mtime >= cutoff:
                    continue
                path.unlink()
                removed += 1
            except OSError:
                # A file that cannot be removed is worth a retry tomorrow, not
                # a crashed maintenance pass.
                continue
        return removed

    # -- meta --------------------------------------------------------------
    def set_meta(self, key: str, value) -> None:
        self._conn.execute(
            "INSERT INTO meta(key, value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value)),
        )
        self._conn.commit()

    def get_meta(self, key: str, default=None):
        row = self._conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return json.loads(row["value"]) if row else default

    # `blind_until` is the one piece of coordination between the clip worker
    # and the watcher (spec section 4). It lives in `meta`, which already
    # existed, so a worker crash cannot leave the watcher permanently silent:
    # the value is an absolute epoch time and simply expires.
    def set_blind_until(self, epoch: float) -> None:
        """Announce that the camera is expected to be busy until `epoch`.

        The worker sets this BEFORE it opens a replay session, so the watcher
        does not read the replay's connection refusals as a dead camera, and
        clears it (0.0) on the way out.
        """
        self.set_meta("blind_until", float(epoch))

    def get_blind_until(self) -> float:
        """Epoch seconds, or 0.0 when no blind window is recorded."""
        try:
            return float(self.get_meta("blind_until", 0.0) or 0.0)
        except (TypeError, ValueError):
            return 0.0

    def blind_window_open(self, *, now: float | None = None) -> bool:
        return self.get_blind_until() > (time.time() if now is None else now)


def _row_to_event(row: sqlite3.Row) -> EventRecord:
    keys = row.keys()  # defensive: a row read before migration lacks the columns

    def optional(name):
        return row[name] if name in keys else None

    return EventRecord(
        id=row["id"], seen_at=row["seen_at"], local_time=row["local_time"],
        identity=row["identity"], person_name=row["person_name"],
        similarity=row["similarity"], action=row["action"], reason=row["reason"],
        image_path=row["image_path"], frame_path=row["frame_path"],
        source=row["source"], notified=bool(row["notified"]),
        # NULL for rows written before the column existed. Readers that need
        # "when did this happen" fall back to `seen_at`, which for those rows
        # is the same moment `local_time` was derived from.
        event_at=optional("event_at"),
        recheck_identity=optional("recheck_identity"),
        recheck_person_name=optional("recheck_person_name"),
        recheck_similarity=optional("recheck_similarity"),
        recheck_at=optional("recheck_at"),
    )
