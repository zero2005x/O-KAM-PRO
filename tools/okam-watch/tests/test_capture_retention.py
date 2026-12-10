#!/usr/bin/env python3
"""A visitor's photograph must not stay on the card forever by accident.

`EventStore.purge` deletes the capture files belonging to the events it removes.
That is not the same as emptying the directory: a capture is written *before*
the event row exists, so a run that fails in between leaves a JPEG that nothing
references and nothing will ever delete. Measured on the Pi on 2026-09-20: 48
files in `state/captures`, no mechanism that could remove an unreferenced one,
and the directory holds photographs of people.

These tests pin both halves: the referenced files go with their events, and the
orphans go on their own age. Nothing else in the project deletes them.
"""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lib.store import EventRecord, EventStore  # noqa: E402

RETENTION_DAYS = 14
OLD_DAYS = RETENTION_DAYS + 1


class CaptureRetentionTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.captures = base / "captures"
        self.captures.mkdir()
        self.store = EventStore(base / "events.db")

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def _capture(self, name: str, age_days: float) -> Path:
        path = self.captures / name
        path.write_bytes(b"\xff\xd8\xff\xe0jpeg")
        stamp = time.time() - age_days * 86400
        os.utime(path, (stamp, stamp))
        return path

    def _event(self, *, image: Path | None = None, frame: Path | None = None,
               age_days: float = 0.0) -> int:
        return self.store.record(EventRecord(
            seen_at=time.time() - age_days * 86400,
            local_time="2026-09-20 10:00:00",
            identity="stranger",
            action="alert",
            reason="test",
            image_path=str(image) if image else None,
            frame_path=str(frame) if frame else None,
        ))

    # -- the sweep ---------------------------------------------------------
    def test_old_orphan_is_removed(self):
        orphan = self._capture("orphan-old.jpg", OLD_DAYS)

        removed = self.store.sweep_captures(self.captures, RETENTION_DAYS)

        self.assertEqual(1, removed)
        self.assertFalse(orphan.exists())

    def test_recent_orphan_is_kept(self):
        # Within the window it is still evidence of something that happened
        # recently, even if the event row that should point at it is missing.
        recent = self._capture("orphan-recent.jpg", 1)

        removed = self.store.sweep_captures(self.captures, RETENTION_DAYS)

        self.assertEqual(0, removed)
        self.assertTrue(recent.exists())

    def test_referenced_file_survives_the_sweep(self):
        # `purge` owns referenced files, `sweep_captures` owns orphans. If the
        # sweep also took referenced ones, a file could be deleted while its
        # event is still inside the retention window and still on the web page.
        kept = self._capture("referenced-old.jpg", OLD_DAYS)
        self._event(image=kept, age_days=OLD_DAYS)

        removed = self.store.sweep_captures(self.captures, RETENTION_DAYS)

        self.assertEqual(0, removed)
        self.assertTrue(kept.exists())

    def test_frame_path_is_referenced_too(self):
        # Events can hold two images; a sweep that only knew about `image_path`
        # would delete the frame of every live event.
        frame = self._capture("frame-old.jpg", OLD_DAYS)
        self._event(frame=frame, age_days=OLD_DAYS)

        self.assertEqual(0, self.store.sweep_captures(self.captures, RETENTION_DAYS))
        self.assertTrue(frame.exists())

    def test_subdirectories_are_left_alone(self):
        # `captures` is a flat directory today. If a subdirectory ever appears,
        # removing it is a decision for whoever creates it, not for a sweeper
        # matching "*".
        nested = self.captures / "sub"
        nested.mkdir()
        (nested / "x.jpg").write_bytes(b"jpeg")

        self.assertEqual(0, self.store.sweep_captures(self.captures, RETENTION_DAYS))
        self.assertTrue((nested / "x.jpg").exists())

    # -- purge -------------------------------------------------------------
    def test_purge_removes_the_files_of_purged_events(self):
        old = self._capture("event-old.jpg", OLD_DAYS)
        self._event(image=old, age_days=OLD_DAYS)

        purged = self.store.purge(RETENTION_DAYS)

        self.assertEqual(1, purged)
        self.assertFalse(old.exists(), "the file of a purged event must go with it")

    def test_purge_leaves_events_inside_the_window(self):
        fresh = self._capture("event-fresh.jpg", 1)
        self._event(image=fresh, age_days=1)

        purged = self.store.purge(RETENTION_DAYS)

        self.assertEqual(0, purged)
        self.assertTrue(fresh.exists())

    def test_sweep_after_purge_leaves_nothing_behind(self):
        # The real sequence in the run loop: purge, then sweep.
        old_event = self._capture("a.jpg", OLD_DAYS)
        old_orphan = self._capture("b.jpg", OLD_DAYS)
        recent = self._capture("c.jpg", 0.5)
        self._event(image=old_event, age_days=OLD_DAYS)
        self._event(image=recent, age_days=0.5)

        self.store.purge(RETENTION_DAYS)
        self.store.sweep_captures(self.captures, RETENTION_DAYS)

        remaining = sorted(p.name for p in self.captures.iterdir())
        self.assertEqual(["c.jpg"], remaining)
        self.assertFalse(old_orphan.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
