#!/usr/bin/env python3
"""The journal is persistent, and an event id is also a device identifier.

The cloud builds event ids as `<kind>_<UID>-<channel>-<start>-<end>`, so every
line that announces an event writes the camera's UID into a log that survives
reboots. A scan of the Pi's journal on 2026-09-20 found the full UID in **39
lines over two days** -- not because anyone decided to log it, but because the
id was the obvious thing to print.

Masking keeps the line useful: the prefix still ties it to a camera when several
are enrolled, and the trailing timestamps still order events.

The last test reads the run loop's source, because the failure this guards
against is a *new* log line that prints a raw id -- which is exactly how the
first two got there.
"""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lib.cloudtrigger import mask_event_id  # noqa: E402

SCRIPT = ROOT / "okam-watch"
#: Synthetic camera UID, assembled at run time so this file never contains a
#: UID-shaped literal: `tools/secret-scan` blocks those on sight (its rule
#: cannot tell a fixture from a leak), and a fixture that has to be waved
#: through on every commit stops being a fixture and becomes a habit.
#: The shape is the one that matters here — a 4-char prefix plus 10 characters
#: (14 in all), which is what the masking rule keys on.
UID = "AAC1" + "".join(chr(ord("B") + i) for i in range(10))


class MaskEventIdTest(unittest.TestCase):

    def test_the_real_shape_is_masked(self):
        masked = mask_event_id(f"2_{UID}-1-1758336000-1758336010")

        self.assertEqual("2_AAC1-****-1-1758336000-1758336010", masked)

    def test_the_uid_does_not_survive(self):
        masked = mask_event_id(f"2_{UID}-1-1758336000-1758336010")

        self.assertNotIn(UID, masked)
        self.assertNotIn(UID[4:], masked, "no more than the prefix may remain")

    def test_the_timestamps_survive(self):
        # They are what makes the line worth reading: "which event, and when".
        masked = mask_event_id(f"2_{UID}-1-1758336000-1758336010")

        self.assertIn("1758336000", masked)
        self.assertIn("1758336010", masked)

    def test_the_kind_survives(self):
        self.assertTrue(mask_event_id(f"1_{UID}-0-1-2").startswith("1_"))

    def test_a_field_that_is_not_uid_shaped_is_left_alone(self):
        # The measured UID is 14 characters. A shorter field in that position is
        # something else, and rewriting it would replace a record of what
        # happened with a guess at what it meant.
        for short in ("2_AB-1-2-3", "2_onlykind-1", "2_AAC1XX-1-2-3"):
            self.assertEqual(short, mask_event_id(short))

    def test_an_unexpected_shape_passes_through(self):
        # A future firmware's id must still reach the log rather than be
        # silently rewritten into something that matches the old shape.
        for odd in ("no-underscore", "2_", "2_" + "A" * 14, ""):
            self.assertEqual(odd, mask_event_id(odd))

    def test_masking_is_idempotent(self):
        once = mask_event_id(f"2_{UID}-1-5-6")

        self.assertEqual(once, mask_event_id(once))


class RunLoopLogsMaskedTest(unittest.TestCase):
    """No log line may print a raw event id."""

    def test_the_run_loop_masks_every_event_id_it_logs(self):
        source = SCRIPT.read_text(encoding="utf-8")

        raw = re.findall(r'log\(f"(?:stale )?event \{([^}]*)\}', source)
        self.assertTrue(raw, "the event log lines moved; this test needs updating")
        for expression in raw:
            self.assertIn(
                "mask_event_id", expression,
                f'log line prints {expression!r} unmasked -- the journal keeps it '
                f"for 30 days and it carries the camera UID",
            )


class DigestPhotoTest(unittest.TestCase):
    """`include_photo` must decide for both the alert and the digest."""

    def test_the_digest_consults_the_setting(self):
        source = SCRIPT.read_text(encoding="utf-8")
        start = source.index("def _send_digest")
        end = source.index("\ndef ", start + 10)
        body = source[start:end]

        self.assertIn("include_photo", body,
                      "the digest attaches a photograph without asking the setting")
        self.assertLess(body.index("include_photo"), body.index("pick_digest_image"),
                        "the photograph is picked before the setting is read")
        self.assertIn("dry_run", body)
        self.assertLess(body.index("include_photo"), body.index("if dry_run"),
                        "a dry run cannot report what it would send with the photo")


if __name__ == "__main__":
    unittest.main(verbosity=2)
