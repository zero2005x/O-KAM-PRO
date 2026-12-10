#!/usr/bin/env python3
"""Tests for the event-clip recheck: store, queue, worker, triggers.

Run:  .venv-face/bin/python tools/okam-watch/tests/test_clip_recheck.py

Why a test file for this
------------------------
Two properties here cannot be checked by running the thing against the real
camera, and both fail *silently* when they break:

* the migration of a database that already exists. The Pi's `events.db` is the
  one file in this project that cannot be regenerated, and `CREATE TABLE IF NOT
  EXISTS` does not add columns to a table that is already there. A migration
  that only works on a fresh database looks perfectly healthy here and leaves
  the Pi unable to record a single event;
* observe mode. The whole phase-one argument is "we measured the
  correspondence before letting a replay rewrite a verdict", and that claim is
  only true while nothing writes to `events` or sends a notification. A
  regression there would be invisible: the numbers would look fine and the
  events would have been quietly rewritten.

No framework: the project has none, and this follows the existing test scripts
(`check()` + a non-zero exit).

What is deliberately NOT tested here: any real camera contact. The P2P replay
path is `lib/sdclip.py` + `lib/clipfetch.py`, exercised by `okam-sdclip`, and
the network to the camera is a separate workstream.
"""
from __future__ import annotations

import importlib.util
import json
import os
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

from lib import clipjudge, clipworker                                   # noqa: E402
from lib.store import (CLIP_STATES, EventRecord, EventStore,             # noqa: E402
                       RECHECK_COLUMNS, TERMINAL_CLIP_STATES)
from lib.gallery import DEFAULT_MATCH_MARGIN, DEFAULT_MATCH_THRESHOLD    # noqa: E402

FAILURES: list[str] = []


def check(label: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  ok   {label}")
    else:
        print(f"  FAIL {label}" + (f"  — {detail}" if detail else ""))
        FAILURES.append(label)


def section(title: str) -> None:
    print()
    print(title)


# ---------------------------------------------------------------------------
# the schema as it shipped BEFORE the clip recheck existed (git HEAD of
# lib/store.py). Copied verbatim rather than reconstructed: the point of the
# test is a database written by the old code, and a "roughly similar" schema
# would test the wrong thing.
# ---------------------------------------------------------------------------
OLD_SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    seen_at       REAL    NOT NULL,
    local_time    TEXT    NOT NULL,
    identity      TEXT    NOT NULL,
    person_name   TEXT,
    similarity    REAL,
    action        TEXT    NOT NULL,
    reason        TEXT    NOT NULL,
    image_path    TEXT,
    frame_path    TEXT,
    notified      INTEGER NOT NULL DEFAULT 0,
    source        TEXT
);
CREATE INDEX IF NOT EXISTS idx_events_seen ON events(seen_at);
CREATE INDEX IF NOT EXISTS idx_events_pending ON events(notified, action);

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

SPEC_CLIP_COLUMNS = ["id", "event_id", "event_when", "state", "attempts",
                     "requested_at", "started_at", "finished_at", "reason",
                     "clip_name", "clip_delay_s", "outcome", "last_error"]


def make_old_database(path: Path, *, events: int = 2) -> list[int]:
    """A database exactly as the pre-clip-recheck code would have left it."""
    conn = sqlite3.connect(str(path))
    conn.executescript(OLD_SCHEMA)
    ids = []
    now = time.time()
    for index in range(events):
        cur = conn.execute(
            """INSERT INTO events
               (seen_at, local_time, identity, person_name, similarity, action,
                reason, notified, source)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (now - index * 60, "2026-09-15T12:00:00", "unidentifiable_face",
             None, None, "digest", "faces found, none usable", 0, "snapshot"))
        ids.append(int(cur.lastrowid))
    conn.execute("INSERT INTO meta(key, value) VALUES('blind_until', '0.0')")
    conn.commit()
    conn.close()
    return ids


def table_columns(conn, table: str) -> list[str]:
    return [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]


# ---------------------------------------------------------------------------
def test_migration(tmp: Path) -> None:
    section("store: migration of a pre-existing (old-schema) database")
    path = tmp / "old_schema.db"
    ids = make_old_database(path, events=2)

    with EventStore(path) as store:
        check("old database opens without error", True)
        conn = store._conn
        columns = table_columns(conn, "events")
        for name, _kind in RECHECK_COLUMNS:
            check(f"events gained {name}", name in columns)
        check("old rows survive the migration",
              [row["id"] for row in conn.execute(
                  "SELECT id FROM events ORDER BY id")] == ids)
        old = store.get_event(ids[0])
        check("an old row reads back with the new fields NULL",
              old is not None and old.recheck_identity is None
              and old.recheck_at is None and old.identity == "unidentifiable_face",
              repr(old))
        check("blind_until from the old database is still readable",
              store.get_blind_until() == 0.0)

        clip_columns = table_columns(conn, "clip_requests")
        check("clip_requests was created",
              clip_columns == SPEC_CLIP_COLUMNS,
              f"{clip_columns} != {SPEC_CLIP_COLUMNS}")
        index_sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='index' "
            "AND name='idx_clip_requests_state'").fetchone()
        check("idx_clip_requests_state exists on (state, requested_at)",
              index_sql is not None and "state" in index_sql["sql"]
              and "requested_at" in index_sql["sql"],
              index_sql["sql"] if index_sql else "missing")

        # The 'pending | running | done | failed | skipped' comment in the spec
        # is documentation; this asserts the states the code actually uses.
        check("the documented state vocabulary matches the code",
              set(CLIP_STATES) == {"pending", "running", "done", "failed", "skipped"}
              and set(TERMINAL_CLIP_STATES) == {"done", "failed", "skipped"})

    # Re-open: the migration must be a no-op, not a second ALTER.
    with EventStore(path) as store:
        columns = table_columns(store._conn, "events")
        check("re-opening the migrated database adds nothing twice",
              columns.count("recheck_at") == 1
              and columns.count("recheck_identity") == 1)
        eid = store.record(EventRecord(
            seen_at=time.time(), local_time="now", identity="known",
            action="ignore", reason="after migration"))
        check("the migrated database still records events", eid > 0)
        store.apply_recheck(eid, identity="unknown", person_name=None,
                            similarity=0.42)
        row = store.get_event(eid)
        check("the migrated database accepts recheck writes",
              row.recheck_identity == "unknown"
              and row.recheck_similarity == 0.42 and row.recheck_at is not None)

    # A fresh database and an old one must end up at the same shape.
    fresh = tmp / "fresh.db"
    with EventStore(fresh) as store:
        fresh_columns = table_columns(store._conn, "events")
    with EventStore(path) as store:
        migrated_columns = table_columns(store._conn, "events")
    check("migrated and fresh databases have identical event columns",
          fresh_columns == migrated_columns,
          f"{fresh_columns} != {migrated_columns}")


def test_purge(tmp: Path) -> None:
    section("store: purge keeps its old contract and clears the queue")
    path = tmp / "purge.db"
    with EventStore(path) as store:
        now = time.time()
        old = store.record(EventRecord(
            seen_at=now - 40 * 86400, local_time="old", identity="unknown",
            action="ignore", reason="old"))
        fresh = store.record(EventRecord(
            seen_at=now, local_time="new", identity="unknown",
            action="ignore", reason="new"))
        store.enqueue_clip_request(now - 40 * 86400, event_id=old, reason="old")
        store.enqueue_clip_request(now, event_id=fresh, reason="new")

        removed = store.purge(14)
        check("purge still returns the number of events removed", removed == 1,
              str(removed))
        check("the old clip request was purged with its event",
              store.last_purged_clip_requests == 1,
              str(store.last_purged_clip_requests))
        remaining = store.clip_requests()
        check("the recent clip request survived",
              len(remaining) == 1 and remaining[0].event_id == fresh,
              str([(r.id, r.event_id) for r in remaining]))
        check("the purged event is gone but the recent one is not",
              store.get_event(old) is None and store.get_event(fresh) is not None)


def test_queue(tmp: Path) -> None:
    section("store: enqueue / claim / finish / rate-limit inputs")
    path = tmp / "queue.db"
    with EventStore(path) as store:
        first = store.enqueue_clip_request(1000.0, event_id=1, reason="a",
                                           requested_at=10.0)
        second = store.enqueue_clip_request(2000.0, event_id=2, reason="b",
                                            requested_at=20.0)
        check("enqueue returns the new row id", first == 1 and second == 2,
              f"{first}, {second}")
        check("both requests are pending",
              store.pending_clip_request_count() == 2)
        check("counts group by state",
              store.clip_request_counts() == {"pending": 2},
              str(store.clip_request_counts()))

        claimed = store.claim_clip_request(now=100.0)
        check("claim takes the OLDEST pending row",
              claimed is not None and claimed.id == first, repr(claimed))
        check("claim marks it running and counts the attempt",
              claimed.state == "running" and claimed.attempts == 1
              and claimed.started_at == 100.0)
        check("claiming sets the rate-limit clock",
              store.last_clip_started_at() == 100.0)

        again = store.claim_clip_request(now=101.0)
        check("the next claim takes the next row",
              again is not None and again.id == second)
        check("nothing left to claim", store.claim_clip_request() is None)

        ok = store.finish_clip_request(
            first, state="done", clip_name="20260915120000_010.mp4",
            clip_delay_s=4.25, outcome={"fused": {"identity": "known"}},
            finished_at=120.0)
        check("finish returns True for a real row", ok is True)
        row = [r for r in store.clip_requests() if r.id == first][0]
        check("finish stores clip name, delay and the json outcome",
              row.state == "done" and row.clip_name == "20260915120000_010.mp4"
              and row.clip_delay_s == 4.25
              and row.outcome == {"fused": {"identity": "known"}}
              and row.finished_at == 120.0, repr(row))
        check("outcome is stored as json text",
              json.loads(store._conn.execute(
                  "SELECT outcome FROM clip_requests WHERE id = ?",
                  (first,)).fetchone()["outcome"])["fused"]["identity"] == "known")
        try:
            store.finish_clip_request(second, state="pending")
            check("finish refuses a non-terminal state", False, "no ValueError")
        except ValueError:
            check("finish refuses a non-terminal state", True)

        check("finish on a missing row is False, not an exception",
              store.finish_clip_request(999, state="failed") is False)

        # A worker killed mid-fetch leaves `running` behind; startup requeues it.
        check("a fresh running row is left alone by the stale sweep",
              store.requeue_stale_clip_requests(older_than=900, now=200.0) == 0)
        check("a stale running row goes back to pending",
              store.requeue_stale_clip_requests(older_than=10, now=500.0) == 1)
        second_row = [r for r in store.clip_requests() if r.id == second][0]
        check("the requeued row is pending and keeps its attempt count",
              second_row.state == "pending" and second_row.attempts == 1
              and second_row.started_at is None, repr(second_row))

        # The rate limiter reads last_clip_started_at and is pure arithmetic.
        limiter = clipworker.RateLimiter(min_interval=600)
        check("first ever fetch is due", limiter.due(None, now=1000.0))
        check("not due 599s after the last start",
              not limiter.due(100.0, now=699.0)
              and limiter.remaining(100.0, now=699.0) == 1.0)
        check("due exactly at the interval",
              limiter.due(100.0, now=700.0)
              and limiter.remaining(100.0, now=700.0) == 0.0)
        check("due once the interval has passed", limiter.due(100.0, now=900.0))


def test_blind_until(tmp: Path) -> None:
    section("store: blind_until in meta")
    path = tmp / "blind.db"
    with EventStore(path) as store:
        check("unset blind_until reads as 0.0", store.get_blind_until() == 0.0)
        check("no blind window is open", not store.blind_window_open())
        store.set_blind_until(2000.0)
        check("a future blind_until is open",
              store.get_blind_until() == 2000.0
              and store.blind_window_open(now=1000.0))
        check("an elapsed blind_until is closed",
              not store.blind_window_open(now=2001.0))
        store.set_blind_until(0.0)
        check("clearing it closes the window",
              store.get_blind_until() == 0.0 and not store.blind_window_open())
        check("it is stored in the existing meta table",
              store.get_meta("blind_until") == 0.0)


# ---------------------------------------------------------------------------
def test_buckets() -> None:
    section("worker: delay buckets partition the sample")
    delays = [-20.0, -1.0, 0.0, 5.0, 20.0, 45.0, 89.0, 91.0, 400.0]
    for slack in (30.0, 90.0, 600.0):
        buckets = clipworker._delay_buckets(delays, slack)
        # The buckets span -inf..inf, so a sum equal to n proves every delay
        # was counted exactly once (a double count would exceed n).
        check(f"slack={slack:.0f}: bucket counts add up to the sample size",
              sum(buckets.values()) == len(delays),
              f"{sum(buckets.values())} != {len(delays)}: {buckets}")
        check(f"slack={slack:.0f}: the before-the-event clips are their own bucket",
              buckets["<0 (clip started before the event)"] == 2, str(buckets))


def test_clip_matching() -> None:
    section("worker: which clip belongs to the event")
    from lib.sdclip import Recording

    def rec(name, size=1000):
        return Recording(name=name, size=size, index=0)

    def stamp(epoch):
        import datetime as dt
        return dt.datetime.fromtimestamp(epoch).strftime("%Y%m%d%H%M%S")

    event = 1_800_000_000.0
    check("a well-formed event-clip name parses to its own timestamp",
          clipworker.parse_clip_time(stamp(event) + "_010.mp4") == event)
    check("a _100 segment is not an event clip",
          clipworker.parse_clip_time(stamp(event) + "_100.mp4") is None)
    check("garbage and paths are rejected",
          clipworker.parse_clip_time("not-a-clip.mp4") is None
          and clipworker.parse_clip_time("20260908/" + stamp(event) + "_010.mp4") is None)

    listing = [
        rec(stamp(event + 300) + "_010.mp4"),   # far outside the slack
        rec(stamp(event + 2) + "_100.mp4"),     # nearest in time, but a segment
        rec(stamp(event + 25) + "_010.mp4"),
        rec(stamp(event - 10) + "_010.mp4"),
        rec(stamp(event + 400) + "_100.mp4"),
    ]
    chosen = clipworker.choose_clip(listing, event, slack=90.0)
    check("the nearest _010 within slack wins, and _100 is never used",
          chosen is not None and chosen.name == stamp(event - 10) + "_010.mp4",
          chosen.name if chosen else "None")
    check("a tie on distance prefers the earlier clip",
          clipworker.choose_clip(
              [rec(stamp(event + 10) + "_010.mp4"),
               rec(stamp(event - 10) + "_010.mp4")], event, 90.0).name
          == stamp(event - 10) + "_010.mp4")
    check("exactly at the slack boundary is accepted",
          clipworker.choose_clip(
              [rec(stamp(event + 90) + "_010.mp4")], event, 90.0) is not None)
    check("one second beyond the slack is not",
          clipworker.choose_clip(
              [rec(stamp(event + 91) + "_010.mp4")], event, 90.0) is None)
    check("an empty listing chooses nothing",
          clipworker.choose_clip([], event, 90.0) is None)

    window = clipworker.clips_in_window(listing, event - 60, event + 60)
    check("the blind-window count only sees event clips inside the window",
          window == sorted([stamp(event - 10) + "_010.mp4",
                            stamp(event + 25) + "_010.mp4"]), str(window))


def test_judging() -> None:
    section("clipjudge: fused vs best-single verdicts (no camera, no model)")
    original_decode = clipjudge.decode
    # Frames pass through as their own bytes: the fake engine keys off them and
    # `judge` calls process() once for the observations and once for the
    # best-single-frame baseline.
    clipjudge.decode = lambda jpeg: jpeg
    try:
        class Face:
            def __init__(self, embedding, width=80, sharpness=50.0):
                self.embedding = embedding
                self.width = width
                self.box = (0, 0, width, width)
                self.quality = type("Q", (), {"ok": True, "sharpness": sharpness})()

        class Rejected:
            embedding = None
            width = 40
            box = (0, 0, 40, 40)
            quality = type("Q", (), {"ok": False, "sharpness": 5.0,
                                     "reasons": ["pose too extreme"]})()

        class Person:
            def __init__(self, person_id, name, score):
                self.person_id = person_id
                self.name = name
                self.score = score

            def similarity(self, _embedding):
                return self.score

        class Gallery:
            def __init__(self, people):
                self.active = people

            def match(self, _embedding, threshold=DEFAULT_MATCH_THRESHOLD,
                      margin=DEFAULT_MATCH_MARGIN):
                if not self.active:
                    return None
                best = max(self.active, key=lambda p: p.score)
                if best.score < threshold:
                    return None
                return type("M", (), {"name": best.name,
                                      "similarity": best.score,
                                      "margin": 1.0})()

        class Engine:
            def __init__(self, faces_by_frame):
                self.faces_by_frame = faces_by_frame

            def process(self, image, embed_rejected=False):
                return list(self.faces_by_frame.get(image, []))

        frames = [b"f1", b"f2"]
        known = lambda sim, margin: "known" if sim and sim >= 0.55 else "unknown"  # noqa: E731

        engine = Engine({b"f1": [Face("e1")], b"f2": []})
        report, sample = clipjudge.judge(
            engine, Gallery([Person("p1", "Alice", 0.80)]), frames,
            classify=known)
        check("a person visible in one frame fuses to known",
              report["fused"]["identity"] == "known"
              and report["fused"]["person_name"] == "Alice"
              and report["fused"]["confirmed"] is True, json.dumps(report))
        check("the best single frame is reported next to the fused verdict",
              report["best_single_frame"]["identity"] == "known"
              and report["best_single_frame"]["similarity"] == 0.80)
        check("the fused-versus-single gap is recorded",
              report["multi_frame_gain"] == 0.0)
        check("the sample face is returned separately, not inside the report",
              sample is not None and "image" in sample
              and "sample" not in json.dumps(report))

        engine = Engine({b"f1": [Rejected()], b"f2": [Rejected()]})
        report, _ = clipjudge.judge(engine, Gallery([Person("p1", "Alice", 0.80)]),
                                    [b"f1", b"f2"],
                                    classify=lambda sim, margin: "unknown")
        check("faces that all fail the gate read as unidentifiable_face",
              report["fused"]["identity"] == "unidentifiable_face",
              json.dumps(report["fused"]))

        engine = Engine({})
        report, _ = clipjudge.judge(engine, Gallery([Person("p1", "Alice", 0.80)]),
                                    [b"f1", b"f2"],
                                    classify=lambda sim, margin: "unknown")
        check("an empty clip reads as no_face",
              report["fused"]["identity"] == "no_face",
              json.dumps(report["fused"]))

        engine = Engine({b"f1": [Face("e1")], b"f2": []})
        report, _ = clipjudge.judge(engine, Gallery([]), [b"f1", b"f2"],
                                    classify=lambda sim, margin: "unknown")
        check("with nobody enrolled there is no identity to compare",
              report["fused"]["identity"] == "unknown"
              and report["fused"]["person_name"] is None)
    finally:
        clipjudge.decode = original_decode


# ---------------------------------------------------------------------------
# the observe / live split. This is the part that must not regress silently.
# ---------------------------------------------------------------------------
class FakeCamera:
    def __init__(self, *, clip=None, stream=b"stream", compensation=None,
                 unreachable=False):
        self.clip = clip
        self.stream = stream
        self.compensation = compensation if compensation is not None else []
        self.unreachable = unreachable
        self.fetches = 0
        self.compensations = 0

    def find_clip(self, event_when, *, cfg, log=print, sleep=time.sleep):
        if self.unreachable:
            raise clipworker.CameraUnreachable("no listing succeeded within 120s")
        return self.clip

    def fetch(self, name, *, cfg, log=print):
        self.fetches += 1
        return self.stream

    def compensation_listing(self, *, cfg, log=print, sleep=time.sleep):
        self.compensations += 1
        return self.compensation


class FakeNotifier:
    def __init__(self):
        self.sent = []

    def send_immediate(self, title, message, image):
        self.sent.append({"title": title, "message": message, "image": image})
        return [type("R", (), {"channel": "fake", "ok": True, "detail": ""})()]


class FakeRules:
    config = type("Cfg", (), {"match_threshold": 0.55})()

    @staticmethod
    def classify(similarity, margin):
        if similarity is None or similarity < 0.55:
            return "unknown"
        return "known"


def judge_report(identity, name=None, similarity=None, single=None):
    def judge(engine, gallery, frames, *, threshold, margin, classify):
        return ({
            "frames": len(frames),
            "frames_usable": len(frames),
            "faces": 1,
            "fused": {"identity": identity, "person_name": name,
                      "similarity": similarity, "similarity_top3": similarity,
                      "frames_over_threshold": 1, "margin": 0.2,
                      "confirmed": identity == "known", "reason": "test"},
            "best_single_frame": single or {"identity": identity,
                                            "person_name": name,
                                            "similarity": similarity,
                                            "frame": 0},
            "multi_frame_gain": 0.05,
            "people": [],
        }, None)
    return judge


def prepare(tmp: Path, *, suffix: str, identity="unidentifiable_face",
            person_name=None, claim=True):
    """A store with one event and (by default) one claimed request."""
    store = EventStore(tmp / f"{suffix}.db")
    event_id = store.record(EventRecord(
        seen_at=time.time(), local_time="now", identity=identity,
        person_name=person_name, similarity=None, action="digest",
        reason="faces found, none usable", source="snapshot"))
    request_id = store.enqueue_clip_request(time.time() - 30, event_id=event_id,
                                            reason="faces_not_usable")
    if not claim:
        # Leave it pending: run_loop does its own claiming, and a request that
        # is already claimed would hit the rate limiter instead.
        return store, event_id, None
    request = store.claim_clip_request()
    return store, event_id, request


def clip_name_for(event_when: float) -> str:
    import datetime as dt
    return dt.datetime.fromtimestamp(event_when + 4).strftime("%Y%m%d%H%M%S") + "_010.mp4"


def test_observe_mode(tmp: Path) -> None:
    section("worker: observe mode writes the queue and NOTHING else")
    store, event_id, request = prepare(tmp, suffix="observe")
    try:
        from lib.sdclip import Recording
        name = clip_name_for(request.event_when)
        camera = FakeCamera(clip=Recording(name=name, size=1234, index=0))
        logs: list[str] = []
        cfg = clipworker.ClipWorkerConfig(compensation_wait=0.0)

        result = clipworker.process_request(
            store, request, config={}, cfg=cfg,
            writer=clipworker.ObserveOnlyWriter(), camera=camera, engine=None,
            gallery_loader=lambda: None, rules=FakeRules(), log=logs.append,
            judge_fn=judge_report("known", "Alice", 0.81),
            frames_fn=lambda stream, count, step=8: [b"f1", b"f2"],
        )

        row = store.clip_requests()[0]
        check("observe: the request is marked done", row.state == "done",
              repr(row))
        check("observe: clip name, delay and outcome were measured and stored",
              row.clip_name == name and abs(row.clip_delay_s - 4.0) < 1.0
              and row.outcome["fused"]["identity"] == "known",
              json.dumps(row.outcome, default=str))
        check("observe: the flip that live mode would have made is recorded",
              row.outcome["identity_flip"] is True
              and row.outcome["notified"] is False)
        check("observe: the mode is recorded in the outcome",
              row.outcome["mode"] == "observe")

        event = store.get_event(event_id)
        check("observe: the event's identity is untouched",
              event.identity == "unidentifiable_face"
              and event.person_name is None)
        raw = store._conn.execute(
            "SELECT recheck_identity, recheck_person_name, recheck_similarity, "
            "recheck_at FROM events WHERE id = ?", (event_id,)).fetchone()
        check("observe: every recheck_* column is still NULL",
              all(raw[key] is None for key in raw.keys()), dict(raw))
        check("observe: the log says out loud that only the queue was written",
              any("observe mode" in line and "no notification sent" in line
                  for line in logs),
              "\n".join(logs[-6:]))
        check("observe: the blind window was announced and then cleared",
              store.get_blind_until() == 0.0)
        check("observe: processing did not raise", result["state"] == "done")
    finally:
        store.close()


def test_observe_enforcement(tmp: Path) -> None:
    section("worker: observe mode is enforced by the object, not a flag")
    writer = clipworker.ObserveOnlyWriter()
    for method, args in (("apply", ()), ("notify", ())):
        try:
            getattr(writer, method)(*args)
            check(f"ObserveOnlyWriter.{method} raises", False, "no exception")
        except clipworker.ObserveModeViolation:
            check(f"ObserveOnlyWriter.{method} raises", True)
        except Exception as exc:  # noqa: BLE001
            check(f"ObserveOnlyWriter.{method} raises", False, repr(exc))

    # run_loop with mode=observe must never even construct a notifier: there is
    # no code path from observe mode to a delivery attempt.
    import lib.notify as notify_module
    original = notify_module.Notifier

    class ExplodingNotifier:
        def __init__(self, *_args, **_kwargs):
            raise AssertionError("observe mode constructed a Notifier")

    notify_module.Notifier = ExplodingNotifier
    store, event_id, _request = prepare(tmp, suffix="observe_loop", claim=False)
    try:
        from lib.sdclip import Recording
        camera = FakeCamera(clip=Recording(
            name=clip_name_for(time.time()), size=1, index=0))
        logs: list[str] = []
        code = clipworker.run_loop(
            {"paths": {"store": str(store.path)}, "clip_recheck": {"mode": "observe"}},
            once=True, log=logs.append, sleep=lambda _s: None, store=store,
            camera=camera, engine=object(), rules=FakeRules(),
            gallery_loader=lambda: None,
            judge_fn=judge_report("known", "Alice", 0.81),
            frames_fn=lambda stream, count, step=8: [b"f1"],
        )
        check("run_loop in observe mode processes one request", code == 0
              and store.clip_requests()[0].state == "done",
              store.clip_requests()[0].state)
        check("run_loop in observe mode never builds a notifier", True)
        event = store.get_event(event_id)
        check("run_loop in observe mode left the event alone",
              event.recheck_identity is None and event.recheck_at is None)
    except AssertionError as exc:
        check("run_loop in observe mode never builds a notifier", False, str(exc))
    finally:
        notify_module.Notifier = original
        store.close()


def test_live_mode(tmp: Path) -> None:
    section("worker: live mode rewrites the event and notifies only on a flip")
    from lib.sdclip import Recording

    # 1. a real flip: unidentifiable -> known/Alice
    store, event_id, request = prepare(tmp, suffix="live_flip")
    notifier = FakeNotifier()
    try:
        cfg = clipworker.ClipWorkerConfig(mode="live", compensation_wait=0.0)
        camera = FakeCamera(clip=Recording(
            name=clip_name_for(request.event_when), size=1, index=0))
        clipworker.process_request(
            store, request, config={}, cfg=cfg,
            writer=clipworker.LiveWriter(store, notifier, suppress_known_always=False), camera=camera,
            engine=None, gallery_loader=lambda: None, rules=FakeRules(),
            log=lambda _m: None,
            judge_fn=judge_report("known", "Alice", 0.81),
            frames_fn=lambda stream, count, step=8: [b"f1"],
        )
        event = store.get_event(event_id)
        check("live: the event's recheck columns are written",
              event.recheck_identity == "known"
              and event.recheck_person_name == "Alice"
              and event.recheck_similarity == 0.81
              and event.recheck_at is not None, repr(event))
        check("live: the original identity columns are not rewritten",
              event.identity == "unidentifiable_face")
        check("live: an identity flip sends exactly one notification",
              len(notifier.sent) == 1, str(len(notifier.sent)))
        check("live: the notification names the change",
              notifier.sent and "Alice" in notifier.sent[0]["title"])
    finally:
        store.close()

    # 2. no flip: the fused verdict agrees with what the event already says
    store, event_id, request = prepare(tmp, suffix="live_same",
                                       identity="known", person_name="Alice")
    notifier = FakeNotifier()
    try:
        cfg = clipworker.ClipWorkerConfig(mode="live", compensation_wait=0.0)
        camera = FakeCamera(clip=Recording(
            name=clip_name_for(request.event_when), size=1, index=0))
        clipworker.process_request(
            store, request, config={}, cfg=cfg,
            writer=clipworker.LiveWriter(store, notifier, suppress_known_always=False), camera=camera,
            engine=None, gallery_loader=lambda: None, rules=FakeRules(),
            log=lambda _m: None,
            judge_fn=judge_report("known", "Alice", 0.81),
            frames_fn=lambda stream, count, step=8: [b"f1"],
        )
        check("live: an agreeing verdict rewrites the columns",
              store.get_event(event_id).recheck_identity == "known")
        check("live: an agreeing verdict sends nothing", notifier.sent == [],
              str(notifier.sent))
    finally:
        store.close()

    # 3. a disagreement that is not an identity flip: unknown -> unidentifiable
    store, event_id, request = prepare(tmp, suffix="live_noise",
                                       identity="no_face")
    notifier = FakeNotifier()
    try:
        cfg = clipworker.ClipWorkerConfig(mode="live", compensation_wait=0.0)
        camera = FakeCamera(clip=Recording(
            name=clip_name_for(request.event_when), size=1, index=0))
        clipworker.process_request(
            store, request, config={}, cfg=cfg,
            writer=clipworker.LiveWriter(store, notifier, suppress_known_always=False), camera=camera,
            engine=None, gallery_loader=lambda: None, rules=FakeRules(),
            log=lambda _m: None,
            judge_fn=judge_report("unidentifiable_face"),
            frames_fn=lambda stream, count, step=8: [b"f1"],
        )
        check("live: 'still cannot name them' is not treated as a flip",
              notifier.sent == [] and store.clip_requests()[0].outcome["identity_flip"] is False,
              str(notifier.sent))
    finally:
        store.close()

    # 4. --no-notify: the rewrite still happens, delivery is skipped
    import lib.notify as notify_module
    original = notify_module.Notifier

    class ExplodingNotifier:
        def __init__(self, *_args, **_kwargs):
            raise AssertionError("notifier constructed despite --no-notify")

    notify_module.Notifier = ExplodingNotifier
    store, event_id, _request = prepare(tmp, suffix="live_nonotify", claim=False)
    logs: list[str] = []
    try:
        camera = FakeCamera(clip=Recording(
            name=clip_name_for(time.time()), size=1, index=0))
        clipworker.run_loop(
            {"paths": {"store": str(store.path)},
             "rules": {"suppress_known_always": False},
             "clip_recheck": {"mode": "live", "compensation_wait": 0}},
            once=True, notify=False, log=logs.append, sleep=lambda _s: None,
            store=store, camera=camera, engine=object(), rules=FakeRules(),
            gallery_loader=lambda: None,
            judge_fn=judge_report("known", "Alice", 0.81),
            frames_fn=lambda stream, count, step=8: [b"f1"],
        )
        check("live --no-notify still rewrites the event",
              store.get_event(event_id).recheck_identity == "known",
              repr(store.get_event(event_id)))
        check("live --no-notify says it would have notified",
              any("NOTIFY DISABLED" in line for line in logs),
              "\n".join(logs[-8:]))
    except AssertionError as exc:
        check("live --no-notify constructs no notifier", False, str(exc))
    finally:
        notify_module.Notifier = original
        store.close()


def test_failure_paths(tmp: Path) -> None:
    section("worker: no_clip / no_media are recorded, and touch nothing")
    for suffix, camera, expected in (
        ("no_clip", FakeCamera(clip=None), "no_clip"),
        ("no_media", FakeCamera(clip=None), "no_media"),
    ):
        store, event_id, request = prepare(tmp, suffix=suffix)
        try:
            from lib.sdclip import Recording
            if expected == "no_media":
                camera = FakeCamera(clip=Recording(
                    name=clip_name_for(request.event_when), size=1, index=0),
                    stream=b"")
            cfg = clipworker.ClipWorkerConfig(compensation_wait=0.0)
            clipworker.process_request(
                store, request, config={}, cfg=cfg,
                writer=clipworker.ObserveOnlyWriter(), camera=camera,
                engine=None, gallery_loader=lambda: None, rules=FakeRules(),
                log=lambda _m: None,
                judge_fn=judge_report("known", "Alice", 0.81),
                frames_fn=lambda stream, count, step=8: [b"f1"],
            )
            row = store.clip_requests()[0]
            check(f"{expected}: the request is marked failed with that reason",
                  row.state == "failed" and row.last_error == expected,
                  f"{row.state}/{row.last_error}")
            event = store.get_event(event_id)
            check(f"{expected}: the event is untouched",
                  event.recheck_at is None and event.identity == "unidentifiable_face")
            if expected == "no_clip":
                check("no_clip: never replayed, so no compensation listing is paid for",
                      camera.compensations == 0 and camera.fetches == 0,
                      f"{camera.compensations}/{camera.fetches}")
            else:
                check("no_media: a replay was attempted, so compensation runs",
                      camera.compensations == 1 and camera.fetches == 1,
                      f"{camera.compensations}/{camera.fetches}")
        finally:
            store.close()

    # A camera that never answered is NOT the same as a camera with no clip:
    # the first says nothing about whether clips exist, and counting it as
    # no_clip would corrupt the phase-one share.
    store, event_id, request = prepare(tmp, suffix="unreachable")
    try:
        cfg = clipworker.ClipWorkerConfig(compensation_wait=0.0)
        result = clipworker.process_request(
            store, request, config={}, cfg=cfg,
            writer=clipworker.ObserveOnlyWriter(),
            camera=FakeCamera(unreachable=True), engine=None,
            gallery_loader=lambda: None, rules=FakeRules(), log=lambda _m: None,
            judge_fn=judge_report("unknown"),
            frames_fn=lambda stream, count, step=8: [b"f1"],
        )
        row = store.clip_requests()[0]
        check("an unreachable camera is recorded as camera_unreachable, not no_clip",
              row.last_error == "camera_unreachable"
              and result["last_error"] == "camera_unreachable", repr(row))
        report = clipworker.summarize(store)
        check("the summary counts it outside the no_clip share",
              report["no_clip"] == 0
              and report["other_errors"].get("camera_unreachable") == 1,
              json.dumps(report["other_errors"]))
    finally:
        store.close()

    # An unexpected exception is contained: the request fails, the loop lives.
    store, event_id, request = prepare(tmp, suffix="boom")
    try:
        from lib.sdclip import Recording
        camera = FakeCamera(clip=Recording(
            name=clip_name_for(request.event_when), size=1, index=0))

        def exploding_judge(*_args, **_kwargs):
            raise RuntimeError("engine fell over")

        cfg = clipworker.ClipWorkerConfig(compensation_wait=0.0)
        result = clipworker.process_request(
            store, request, config={}, cfg=cfg,
            writer=clipworker.ObserveOnlyWriter(), camera=camera, engine=None,
            gallery_loader=lambda: None, rules=FakeRules(), log=lambda _m: None,
            judge_fn=exploding_judge,
            frames_fn=lambda stream, count, step=8: [b"f1"],
        )
        row = store.clip_requests()[0]
        check("an unexpected error fails the request, not the worker",
              row.state == "failed" and "engine fell over" in (row.last_error or ""),
              repr(row))
        check("the failure is reported back to the loop",
              result["state"] == "failed")
        check("the blind window is cleared even on failure",
              store.get_blind_until() == 0.0)
    finally:
        store.close()


def test_compensation(tmp: Path) -> None:
    section("worker: blind-window compensation counts event clips in the window")
    from lib.sdclip import Recording
    import datetime as dt

    store, event_id, request = prepare(tmp, suffix="compensation")
    try:
        def stamp(epoch):
            return dt.datetime.fromtimestamp(epoch).strftime("%Y%m%d%H%M%S")

        # A clock the fake camera advances while "fetching", so the blind
        # window is a real interval rather than the few milliseconds a test
        # would otherwise take.
        clock = {"t": 1_800_000_000.0}

        class AdvancingCamera(FakeCamera):
            def fetch(self, name, *, cfg, log=print):
                clock["t"] += 240.0
                return b"stream"

        camera = AdvancingCamera(
            clip=Recording(name=clip_name_for(request.event_when), size=1, index=0),
            compensation=[
                # written during the blind window: must be counted
                Recording(name=stamp(clock["t"] + 120) + "_010.mp4", size=1, index=0),
                # from a day earlier: must not be
                Recording(name=stamp(clock["t"] - 86400) + "_010.mp4", size=1, index=0),
            ])
        logs: list[str] = []
        cfg = clipworker.ClipWorkerConfig(compensation_wait=30.0)
        clipworker.process_request(
            store, request, config={}, cfg=cfg,
            writer=clipworker.ObserveOnlyWriter(), camera=camera, engine=None,
            gallery_loader=lambda: None, rules=FakeRules(), log=logs.append,
            judge_fn=judge_report("known", "Alice", 0.81),
            frames_fn=lambda stream, count, step=8: [b"f1"],
            sleep=lambda _s: None, clock=lambda: clock["t"],
        )
        check("compensation reports the window and the clip count",
              any("monitoring was down for about" in line
                  and "1 event clip(s) fall in that window" in line
                  for line in logs), "\n".join(logs[-8:]))
    finally:
        store.close()


def test_summary(tmp: Path) -> None:
    section("worker: the phase-one observation summary")
    store, event_id, request = prepare(tmp, suffix="summary")
    try:
        from lib.sdclip import Recording
        cfg = clipworker.ClipWorkerConfig(compensation_wait=0.0)
        camera = FakeCamera(clip=Recording(
            name=clip_name_for(request.event_when), size=1, index=0))
        clipworker.process_request(
            store, request, config={}, cfg=cfg,
            writer=clipworker.ObserveOnlyWriter(), camera=camera, engine=None,
            gallery_loader=lambda: None, rules=FakeRules(), log=lambda _m: None,
            judge_fn=judge_report("known", "Alice", 0.81),
            frames_fn=lambda stream, count, step=8: [b"f1"],
        )
        # and one no_clip failure
        request2 = store.claim_clip_request()
        if request2 is None:
            store.enqueue_clip_request(time.time(), event_id=event_id, reason="b")
            request2 = store.claim_clip_request()
        clipworker.process_request(
            store, request2, config={}, cfg=cfg,
            writer=clipworker.ObserveOnlyWriter(), camera=FakeCamera(clip=None),
            engine=None, gallery_loader=lambda: None, rules=FakeRules(),
            log=lambda _m: None, judge_fn=judge_report("unknown"),
            frames_fn=lambda stream, count, step=8: [b"f1"],
        )

        report = clipworker.summarize(store, slack=90.0)
        check("summary counts states", report["states"].get("done") == 1
              and report["states"].get("failed") == 1, str(report["states"]))
        check("summary reports the no_clip share",
              report["no_clip"] == 1
              and report["no_clip_share_of_finished"] == 0.5,
              str(report["no_clip_share_of_finished"]))
        check("summary reports the clip delay distribution",
              report["clip_delay_s"]["n"] == 1
              and abs(report["clip_delay_s"]["p50"] - 4.0) < 1.0,
              json.dumps(report["clip_delay_s"]))
        check("summary reports how often the fused verdict differed",
              report["identity"]["fused_differs_from_live"] == 1
              and report["identity"]["fused_differs_share"] == 1.0,
              json.dumps(report["identity"]))
        text = clipworker.render_summary(report, slack=90.0)
        check("the rendered report answers the spec's three questions",
              "1. clip delay" in text and "2. fused vs live" in text
              and "3. did fusing" in text)
        # And it must not tell the operator to switch to live on this sample.
        check("the report refuses to recommend live mode from one measurement",
              "no judged requests yet" not in text and "heuristic" in text,
              text[-400:])
    finally:
        store.close()


# ---------------------------------------------------------------------------
# the watcher side: trigger conditions and blind-window suppression
# ---------------------------------------------------------------------------
def load_watcher():
    """Import the `okam-watch` script (a dashed filename) as a module."""
    spec = importlib.util.spec_from_loader("okam_watch_script", loader=None)
    module = importlib.util.module_from_spec(spec)
    module.__dict__["__file__"] = str(ROOT / "okam-watch")
    module.__dict__["__name__"] = "okam_watch_script"
    exec(compile((ROOT / "okam-watch").read_text(encoding="utf-8"),
                 "okam-watch", "exec"), module.__dict__)
    return module


def test_watcher_triggers(tmp: Path) -> None:
    section("watcher: the three enqueue triggers, and only those")
    watcher = load_watcher()
    rules = type("R", (), {"config": type("Cfg", (), {"match_threshold": 0.55})()})()

    def capture(width, height, source="stream"):
        return type("C", (), {"width": width, "height": height,
                              "source": source})()

    def result(detected, usable, similarity=None, reasons=()):
        return {"detected": detected, "usable": usable,
                "best_similarity": similarity,
                "rejected_reasons": list(reasons)}

    cases = [
        ("snapshot too small queues",
         capture(640, 360, "snapshot"), result(0, 0), True, "small_capture"),
        ("a full-size stream capture does not queue on size",
         capture(2304, 1296), result(0, 0), False, None),
        ("detected but unusable queues",
         capture(2304, 1296), result(2, 0, reasons=["pose too extreme"]),
         True, "faces_not_usable"),
        ("similarity inside the band queues",
         capture(2304, 1296), result(1, 1, 0.50), True, "similarity_band"),
        ("similarity below the band does not",
         capture(2304, 1296), result(1, 1, 0.20), False, None),
        ("a confident match does not queue",
         capture(2304, 1296), result(1, 1, 0.80), False, None),
        ("exactly at the band edge queues",
         capture(2304, 1296), result(1, 1, 0.45), True, "similarity_band"),
        ("exactly at the match threshold does not queue",
         capture(2304, 1296), result(1, 1, 0.55), False, None),
        ("an empty frame does not queue",
         capture(2304, 1296), result(0, 0), False, None),
        ("no faces, no similarity, no queue",
         capture(2304, 1296), result(0, 0, None), False, None),
    ]
    for label, cap, res, want, prefix in cases:
        reason = watcher._clip_recheck_reason(
            {"clip_recheck": {"clip_recheck_band": 0.45}}, cap, res, rules,
            inadequate=(cap.source.startswith("snapshot")
                        and cap.width < watcher.INADEQUATE_WIDTH))
        if want:
            check(label, reason is not None and reason.startswith(prefix),
                  f"{reason!r} not startswith {prefix!r}")
        else:
            check(label, reason is None, repr(reason))

    check("the default band is the spec's 0.45",
          watcher.clip_recheck_config({})["clip_recheck_band"] == 0.45)


def test_analyse_best_similarity() -> None:
    section("watcher: analyse exposes the raw best similarity for the band")
    watcher = load_watcher()
    import datetime as dt
    from lib.rules import Action, Decision, Identity

    class Face:
        embedding = "embedding"
        width = 90
        box = (0, 0, 90, 90)
        quality = type("Q", (), {"ok": True, "sharpness": 50.0,
                                 "width_px": 90, "reasons": []})()

    class Engine:
        def process(self, _image, embed_rejected=False):
            return [Face()]

    class Person:
        def __init__(self, score):
            self.score = score

        def similarity(self, _embedding):
            return self.score

    class Gallery:
        def __init__(self, score):
            self.active = [Person(score)]

        def match(self, _embedding, threshold=DEFAULT_MATCH_THRESHOLD):
            # Below the threshold, exactly like the real one.
            return None

    class Rules(FakeRules):
        @staticmethod
        def decide(*_args, **_kwargs):
            return Decision(Action.DIGEST, Identity.UNKNOWN, "test")

    when = dt.datetime.now()
    result = watcher.analyse(Engine(), Gallery(0.50), Rules(), None, when,
                             now_epoch=time.time())
    check("analyse reports the below-threshold similarity, not just 'no match'",
          result["best_similarity"] == 0.50, json.dumps(result["best_similarity"]))
    check("the band trigger fires on the real analyse result",
          watcher._clip_recheck_reason({}, type("C", (), {"width": 2304})(),
                                       result, Rules(), inadequate=False)
          is not None)
    result = watcher.analyse(Engine(), Gallery(0.80), Rules(), None, when,
                             now_epoch=time.time())
    check("a confident match still reports its similarity",
          result["best_similarity"] == 0.80 and result["match"] is None)

    class EmptyGallery(Gallery):
        def __init__(self):
            self.active = []

    result = watcher.analyse(Engine(), EmptyGallery(), Rules(), None, when,
                             now_epoch=time.time())
    check("an empty gallery does not crash the similarity probe",
          result["best_similarity"] is None)


def test_poll_once_enqueues(tmp: Path) -> None:
    section("watcher: _poll_once queues one row, and only for recheckable events")
    watcher = load_watcher()
    from lib.rules import Action, Decision, Identity

    class FakeSession:
        connected = False

        def close(self):
            pass

    class FakeCapture:
        def __init__(self, width, height, source):
            self.width, self.height, self.source = width, height, source
            self.jpeg = b"\xff\xd8\xff\xd9"
            self.image = None
            self.elapsed_s = 0.01

    class FakeEngine:
        def process(self, _image, embed_rejected=False):
            return []

    def run_case(suffix, capture, detected, usable, similarity, match=None):
        store = EventStore(tmp / f"poll_{suffix}.db")
        config = {"paths": {"captures": str(tmp / f"caps_{suffix}")}}
        calls = []
        original = store.enqueue_clip_request

        def spy(*args, **kwargs):
            calls.append((args, kwargs))
            return original(*args, **kwargs)

        store.enqueue_clip_request = spy
        result = {
            "detected": detected, "usable": usable,
            "rejected_reasons": [] if usable else ["pose too extreme"],
            "identity": "known" if match else ("no_face" if not detected
                                               else "unidentifiable_face"),
            "match": match, "best_similarity": similarity,
            "decision": Decision(Action.DIGEST, Identity.UNKNOWN,
                                 "test decision"),
            "best_face": None,
        }
        watcher.Capturer = lambda _session, _config: type(
            "C", (), {"best": lambda self, choose=None: capture})()
        watcher.CameraSession = lambda _config: FakeSession()
        watcher.analyse = lambda *_a, **_k: result
        logs: list[str] = []
        watcher.log = logs.append
        watcher._poll_once(config, FakeEngine(), None, FakeRules(), store,
                           FakeNotifier(), do_notify=False, label="test")
        rows = store.clip_requests()
        store.close()
        return calls, rows, logs

    calls, rows, logs = run_case("small", FakeCapture(640, 360, "snapshot"),
                                 detected=0, usable=0, similarity=None)
    check("a 640x360 snapshot event queues exactly one request",
          len(calls) == 1 and len(rows) == 1, f"{len(calls)} calls, {len(rows)} rows")
    check("the queued reason is the inadequate capture",
          rows and rows[0].reason == "small_capture:640x360",
          rows[0].reason if rows else "no row")
    check("the request points at the recorded event",
          rows and rows[0].event_id is not None and rows[0].event_when > 0)
    check("the queue row starts pending",
          rows and rows[0].state == "pending" and rows[0].attempts == 0)
    check("the enqueue was announced in the log",
          any("clip recheck queued" in line for line in logs), "\n".join(logs))

    match = type("M", (), {"similarity": 0.80, "margin": 0.30,
                           "name": "Alice", "confirmed": True})()
    calls, rows, _ = run_case("confident", FakeCapture(2304, 1296, "stream"),
                              detected=1, usable=1, similarity=0.80, match=match)
    check("a confident match queues nothing",
          calls == [] and rows == [], f"{len(calls)} calls, {len(rows)} rows")

    calls, rows, _ = run_case("empty", FakeCapture(2304, 1296, "stream"),
                              detected=0, usable=0, similarity=None)
    check("an empty frame queues nothing", calls == [] and rows == [])

    calls, rows, _ = run_case("band", FakeCapture(2304, 1296, "stream"),
                              detected=1, usable=1, similarity=0.50)
    check("a face in the similarity band queues",
          len(calls) == 1 and rows and rows[0].reason.startswith("similarity_band"),
          rows[0].reason if rows else "no row")

    calls, rows, _ = run_case("unusable", FakeCapture(2304, 1296, "stream"),
                              detected=2, usable=0, similarity=None)
    check("faces that all failed the gate queue",
          len(calls) == 1 and rows and rows[0].reason.startswith("faces_not_usable"),
          rows[0].reason if rows else "no row")


def test_watcher_blind_suppression(tmp: Path) -> None:
    section("watcher: unreachable alerts are suppressed during a clip replay")
    watcher = load_watcher()
    from lib.notify import ReachabilityAlert

    class Notifier:
        def __init__(self):
            self.sent = []

        def send_immediate(self, title, message, image):
            self.sent.append(title)
            return [type("R", (), {"channel": "fake", "ok": True, "detail": ""})()]

    path = tmp / "blind_alert.db"
    with EventStore(path) as store:
        notifier = Notifier()
        reach = ReachabilityAlert(consecutive_failures=1)

        store.set_blind_until(time.time() + 300)
        watcher._maybe_alert_unreachable(reach, notifier,
                                         {"camera_poll_seconds": 30},
                                         RuntimeError("camera did not acknowledge"),
                                         dry_run=False, store=store)
        check("no alert while blind_until is in the future",
              notifier.sent == [], str(notifier.sent))
        # `consecutive_failures` is the configured threshold; `_streak` is the
        # run of real failures. A suppressed failure must not count as one, or
        # an outage that starts inside the blind window would alert the moment
        # the window closes without three honest failures behind it.
        check("the suppressed failure does not advance the outage streak",
              reach._streak == 0, str(reach._streak))

        store.set_blind_until(0.0)
        watcher._maybe_alert_unreachable(reach, notifier,
                                         {"camera_poll_seconds": 30},
                                         RuntimeError("camera did not acknowledge"),
                                         dry_run=False, store=store)
        check("the alert still fires once the blind window is over",
              len(notifier.sent) == 1, str(notifier.sent))

        # No store at all (older call sites) must not crash or suppress.
        notifier2 = Notifier()
        reach2 = ReachabilityAlert(consecutive_failures=1)
        watcher._maybe_alert_unreachable(reach2, notifier2, {},
                                         RuntimeError("x"), dry_run=False)
        check("a missing store neither crashes nor suppresses",
              len(notifier2.sent) == 1)


# ---------------------------------------------------------------------------
def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="okam-clip-recheck-"))
    try:
        test_migration(tmp)
        test_purge(tmp)
        test_queue(tmp)
        test_blind_until(tmp)
        test_clip_matching()
        test_buckets()
        test_judging()
        test_observe_mode(tmp)
        test_observe_enforcement(tmp)
        test_live_mode(tmp)
        test_failure_paths(tmp)
        test_compensation(tmp)
        test_summary(tmp)
        test_watcher_triggers(tmp)
        test_analyse_best_similarity()
        test_poll_once_enqueues(tmp)
        test_watcher_blind_suppression(tmp)
    finally:
        for child in tmp.rglob("*"):
            if child.is_file():
                os.chmod(child, 0o600)
    print()
    if FAILURES:
        print(f"FAILED ({len(FAILURES)}): " + "; ".join(FAILURES))
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
