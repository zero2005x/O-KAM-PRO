#!/usr/bin/env python3
"""The camera is shared, and this watcher must be the one that yields.

The camera serves one P2P client at a time. Measured 2026-09-20: while this
watcher held the camera, the phone's CloudIris app could not write a single CGI
and could not list the SD card; stopping the watcher made the phone work with no
other change. The watcher is cloud-first -- it only touches the camera when the
cloud event log is unavailable -- so yielding costs it little, and retrying
inside the refusal window costs the phone everything.

What is checked here is the yielding itself: a refusal starts a growing cooldown
(60 s doubling to 300 s), a successful session resets it, and a connect during
the cooldown fails immediately instead of spending minutes on attempts.

Pure logic, no camera and no bridge: the cooldown is module state and `connect`
is only exercised up to the point where it would touch the network.
"""
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lib import session as session_mod  # noqa: E402
from lib.session import (  # noqa: E402
    BUSY_BACKOFF_MAX,
    BUSY_BACKOFF_START,
    CameraBusyError,
    SessionError,
    camera_busy_for,
    note_camera_ok,
    note_camera_refused,
    reset_backoff,
)


class BackoffTest(unittest.TestCase):

    def setUp(self):
        reset_backoff()

    def tearDown(self):
        reset_backoff()

    def test_a_rested_camera_is_not_held_back(self):
        self.assertEqual(0.0, camera_busy_for())

    def test_a_refusal_starts_the_cooldown(self):
        applied = note_camera_refused()

        self.assertEqual(BUSY_BACKOFF_START, applied)
        self.assertGreater(camera_busy_for(), BUSY_BACKOFF_START - 5)
        self.assertLessEqual(camera_busy_for(), BUSY_BACKOFF_START)

    def test_the_cooldown_grows_and_then_stops_growing(self):
        applied = [note_camera_refused() for _ in range(6)]

        self.assertEqual(
            [60.0, 120.0, 240.0, 300.0, 300.0, 300.0],
            applied,
            "each refusal doubles the wait, capped at BUSY_BACKOFF_MAX",
        )
        self.assertLessEqual(camera_busy_for(), BUSY_BACKOFF_MAX)

    def test_a_successful_session_resets_it(self):
        note_camera_refused()
        note_camera_refused()
        note_camera_ok()

        self.assertEqual(0.0, camera_busy_for())
        self.assertEqual(
            BUSY_BACKOFF_START,
            note_camera_refused(),
            "after a good session the first refusal waits the start value again",
        )

    def test_the_window_is_long_enough_to_matter(self):
        # The phone needs the camera for a listing, a replay or a download, and
        # the refusal window measured on this camera runs to several minutes. A
        # cooldown shorter than a minute would not give the phone room.
        self.assertGreaterEqual(BUSY_BACKOFF_START, 60.0)
        self.assertGreaterEqual(BUSY_BACKOFF_MAX, 240.0)


class ConnectBackoffTest(unittest.TestCase):
    """`connect` must refuse to try at all while the cooldown is running."""

    def setUp(self):
        reset_backoff()

    def tearDown(self):
        reset_backoff()

    def _session_without_bridge(self):
        """A CameraSession whose bridge is never touched."""
        obj = session_mod.CameraSession.__new__(session_mod.CameraSession)
        obj.config = {}
        obj.verbose = False
        obj.creds = None
        obj._session = None
        obj.connect_path = None
        obj._login = None
        obj._bridge = {}
        return obj

    def test_connect_during_the_cooldown_fails_fast(self):
        note_camera_refused()
        obj = self._session_without_bridge()

        started = time.time()
        with self.assertRaises(CameraBusyError):
            obj.connect()
        elapsed = time.time() - started

        self.assertLess(elapsed, 1.0, "no attempt, no throttle sleep, no waiting")
        self.assertGreater(camera_busy_for(), 0.0, "the window is still running")

    def test_a_busy_camera_is_a_kind_of_session_error(self):
        # Callers that only know SessionError still catch it -- but the run loop
        # catches CameraBusyError first so a busy camera is not alerted as an
        # outage.
        self.assertTrue(issubclass(CameraBusyError, SessionError))


if __name__ == "__main__":
    unittest.main(verbosity=2)
