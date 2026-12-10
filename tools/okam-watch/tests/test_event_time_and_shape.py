#!/usr/bin/env python3
"""Tests for the 2026-09-25 fixes: event time, shape plausibility, and the
detector-confidence separation.

Run:  .venv-face/bin/python tools/okam-watch/tests/test_event_time_and_shape.py

Why a test file for this
------------------------
All three defects were found by reading real data, and all three fail *silently*
when they regress:

* `record_missed` wrote `seen_at=time.time()` and `local_time=when`, so the two
  disagreed by however long the event had waited -- measured at 28,806 s (8
  hours) on this dataset. Nothing raised, nothing looked wrong; the row simply
  claimed a different moment than the rule engine had judged. The digest window
  and the retention sweep both read `seen_at`.
* `record_event` derived `local_time` from the capture moment, 20-60 s after the
  event, which is enough to file a 05:59:50 event on the 06:00 side of the
  forbidden window.
* a detection box can be clipped by the frame edge or cover the whole picture
  and still pass every existing threshold. That shape is now reported; if the
  reporting is dropped, the false positives become invisible again.
"""
from __future__ import annotations

import datetime as dt
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lib.face import _shape_ok  # noqa: E402
from lib.store import EventRecord, EventStore  # noqa: E402

FAILURES: list[str] = []


def check(label: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  ok   {label}")
    else:
        print(f"  FAIL {label}  {detail}")
        FAILURES.append(label)


# ---------------------------------------------------------------- shape ----

def test_shape_ok() -> None:
    print("\n[_shape_ok] detection shape plausibility")

    # a normal face in a 2304x1296 door frame
    ok, reason = _shape_ok((1305, 266, 152, 210), 2304, 1296)
    check("a normal face is plausible", ok, reason)
    check("and carries no reason", reason == "", reason)

    # someone standing at the lens: clipped by 1-19 px at the top
    ok, reason = _shape_ok((1980, -1, 228, 151), 2304, 1296)
    check("a face clipped by 1 px is still reported as not plausible", not ok)
    check("and says why", "clipped" in reason, reason)

    # the pillar on a 640x360 cloud thumbnail: 323 px tall inside 360
    ok, reason = _shape_ok((6, -14, 245, 323), 640, 360)
    check("the pillar box is not plausible", not ok, reason)
    # it is both clipped and oversized, and the reason lists both -- the point
    # is that the frame-height tell is among them
    check("and names the frame-height problem", "frame height" in reason, reason)
    check("and the clipping too", "clipped" in reason, reason)

    # a box that fills the picture without leaving it
    ok, reason = _shape_ok((0, 0, 300, 355), 640, 360)
    check("a box filling the frame height is not plausible", not ok, reason)

    # degenerate input must not raise
    ok, reason = _shape_ok((0, 0, 0, 0), 640, 360)
    check("a zero-size box is not plausible", not ok, reason)


# ----------------------------------------------------------- event time ----

def test_event_time_is_kept() -> None:
    print("\n[store] the event's own time reaches the row")

    with tempfile.TemporaryDirectory() as tmp:
        store = EventStore(Path(tmp) / "events.db")
        try:
            # an event that happened 8 hours before it was noticed
            happened = dt.datetime(2026, 9, 13, 19, 31, 48)
            before = dt.datetime.now()
            event_id = store.record_missed(happened, "2_UID-1-1-2")
            after = dt.datetime.now()

            row = None
            for r in store.recent(limit=5):
                if r.id == event_id:
                    row = r
            check("the missed event is stored", row is not None)
            if row is None:
                return

            check("event_at is the event's own time",
                  row.event_at is not None
                  and abs(row.event_at - happened.timestamp()) < 1.0,
                  f"got {row.event_at}, want {happened.timestamp()}")
            check("seen_at is the recording time",
                  before.timestamp() - 1 <= row.seen_at <= after.timestamp() + 1)
            check("local_time is derived from the event, not the recording",
                  row.local_time.startswith("2026-09-13T19:31"),
                  row.local_time)
            check("the two columns therefore disagree, as they should",
                  abs(row.seen_at - (row.event_at or 0)) > 60)
        finally:
            store.close()


def test_record_event_uses_event_time() -> None:
    print("\n[store] record_event keeps the event time when given one")

    with tempfile.TemporaryDirectory() as tmp:
        store = EventStore(Path(tmp) / "events.db")
        try:
            # 05:59:50 -- ten seconds before the forbidden window closes
            happened = dt.datetime(2026, 9, 14, 5, 59, 50)
            record = EventRecord(
                seen_at=happened.timestamp() + 50,   # captured 50 s later
                event_at=happened.timestamp(),
                local_time=happened.isoformat(timespec="seconds"),
                identity="unknown", action="ignore", reason="test",
            )
            event_id = store.record(record)
            row = next(r for r in store.recent(limit=5) if r.id == event_id)
            check("local_time is the event's 05:59:50",
                  row.local_time.startswith("2026-09-14T05:59:50"),
                  row.local_time)
            check("a naive 05:59:50 is inside the 23:00-06:00 window",
                  row.local_time[11:16] < "06:00", row.local_time)
            check("seen_at is 50 s later",
                  abs(row.seen_at - (row.event_at or 0) - 50) < 1.0,
                  f"seen_at-event_at={row.seen_at - (row.event_at or 0)}")
        finally:
            store.close()


def test_migration_adds_event_at() -> None:
    print("\n[store] the migration adds event_at to an existing database")

    import sqlite3
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "events.db"
        # a database from before the column existed
        conn = sqlite3.connect(db)
        conn.executescript("""
            CREATE TABLE events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                seen_at REAL NOT NULL,
                local_time TEXT NOT NULL,
                identity TEXT NOT NULL,
                person_name TEXT,
                similarity REAL,
                action TEXT NOT NULL,
                reason TEXT NOT NULL,
                image_path TEXT,
                frame_path TEXT,
                notified INTEGER NOT NULL DEFAULT 0,
                source TEXT
            );
            INSERT INTO events (seen_at, local_time, identity, action, reason)
            VALUES (1790000000, '2026-09-13T19:00:00', 'unknown', 'ignore', 'old row');
        """)
        conn.commit()
        conn.close()

        store = EventStore(db)
        try:
            rows = store.recent(limit=5)
            check("the old row survives the migration", len(rows) == 1)
            if rows:
                check("its event_at is NULL", rows[0].event_at is None,
                      str(rows[0].event_at))
                check("its local_time is untouched",
                      rows[0].local_time.startswith("2026-09-13T19:00"),
                      rows[0].local_time)
            # and a new row can carry one
            new_id = store.record(EventRecord(
                seen_at=1790000100, event_at=1790000050,
                local_time="2026-09-13T19:01:00",
                identity="unknown", action="ignore", reason="new"))
            fresh = next(r for r in store.recent(limit=5) if r.id == new_id)
            check("a new row carries event_at",
                  fresh.event_at is not None
                  and abs(fresh.event_at - 1790000050) < 1,
                  str(fresh.event_at))
        finally:
            store.close()


def main() -> int:
    test_shape_ok()
    test_event_time_is_kept()
    test_record_event_uses_event_time()
    test_migration_adds_event_at()
    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILED: " + ", ".join(FAILURES))
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
