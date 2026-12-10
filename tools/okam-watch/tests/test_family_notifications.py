"""Family suppression across rule, multi-face, digest and recheck paths."""
import datetime as dt
import runpy
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from lib.rules import Action, Identity, RuleConfig, RuleEngine
from lib.config import build_rules
from lib.configio import validate_patch
from lib.clipworker import LiveWriter
WATCH = runpy.run_path(str(ROOT / "okam-watch"), run_name="family_test")

class FamilyNotifications(unittest.TestCase):
    def decide(self, hour, similarity=.95, **kwargs):
        return RuleEngine(RuleConfig(**kwargs)).decide(
            dt.datetime(2026, 10, 26, hour), similarity=similarity,
            margin=.5, person_name="Family", now_epoch=100)

    def test_family_ignored_every_hour_even_with_legacy_daytime_flag(self):
        for hour in range(24):
            with self.subTest(hour=hour):
                result = self.decide(hour, notify_known_in_hours=True)
                self.assertEqual(result.action, Action.IGNORE)
                self.assertEqual(result.identity, Identity.KNOWN)

    def test_strangers_still_alert_day_and_night(self):
        for hour in (3, 12):
            self.assertEqual(self.decide(hour, similarity=.1).action, Action.IMMEDIATE)

    def test_uncertain_family_is_not_silently_exempted(self):
        self.assertEqual(self.decide(12, similarity=.58).action, Action.IMMEDIATE)
        self.assertEqual(self.decide(3, similarity=.58).action, Action.IMMEDIATE)

    def test_uncertain_presence_shares_stranger_cooldown(self):
        rules = RuleEngine()
        when = dt.datetime(2026, 10, 26, 12)
        first = rules.decide(when, similarity=.58, margin=.5,
                             person_name="Family", now_epoch=100)
        repeated = rules.decide(when, similarity=.58, margin=.5,
                                person_name="Family", now_epoch=101)
        self.assertEqual(first.action, Action.IMMEDIATE)
        self.assertEqual(repeated.action, Action.IGNORE)

    def test_uncertain_title_does_not_claim_family_identity(self):
        decision = self.decide(12, similarity=.58)
        self.assertEqual(WATCH["presence_label"]({}, decision), "身分不明")
        unknown = self.decide(12, similarity=.1)
        self.assertEqual(WATCH["presence_label"](
            {"identity": "unidentifiable_face"}, unknown), "身分不明")
        self.assertEqual(WATCH["presence_label"](
            {"identity": "unknown"}, unknown), "陌生人")

    def test_legacy_mode_remains_available(self):
        self.assertEqual(self.decide(3, suppress_known_always=False).action, Action.IMMEDIATE)

    def test_settings_validation_and_loading(self):
        for enabled in (True, False):
            config = validate_patch({"rules": {"suppress_known_always": enabled}})
            self.assertEqual(build_rules(config).config.suppress_known_always, enabled)
        self.assertTrue(build_rules({}).config.suppress_known_always)

    def analyse(self, faces):
        engine = NS(process=lambda image: faces)
        gallery = NS(match=lambda emb, **kw: NS(similarity=.95, margin=.5, name="Family")
                     if emb == "family" else None, active=[])
        return WATCH["analyse"](engine, gallery, RuleEngine(), None,
                                dt.datetime(2026, 10, 26, 12), now_epoch=100)

    def face(self, name, width, usable=True):
        return NS(width=width, embedding=name if usable else None,
                  quality=NS(ok=usable, reasons=[] if usable else ["blurred"]))

    def test_small_stranger_beside_large_family_alerts(self):
        for reverse in (False, True):
            faces = [self.face("family", 200), self.face("stranger", 50)]
            result = self.analyse(faces[::-1] if reverse else faces)
            self.assertEqual(result["decision"].action, Action.IMMEDIATE)
            self.assertEqual(result["identity"], "unknown")

    def test_family_plus_unusable_face_is_not_exempted(self):
        result = self.analyse([self.face("family", 200), self.face("other", 50, False)])
        self.assertEqual(result["decision"].action, Action.IMMEDIATE)

    def test_family_only_and_empty_frame_do_not_alert(self):
        for faces in ([], [self.face("family", 100)],
                      [self.face("family", 100), self.face("family", 50)]):
            self.assertEqual(self.analyse(faces)["decision"].action, Action.IGNORE)

    def test_old_family_digest_is_not_sent(self):
        store, notifier = Mock(), Mock()
        store.pending_digest.return_value = [NS(id=1, identity="known")]
        WATCH["_send_digest"]({}, store, notifier, dry_run=False)
        notifier.send_digest.assert_not_called()
        store.mark_notified.assert_called_once_with([1])

    def test_digest_dry_run_does_not_mutate(self):
        store, notifier = Mock(), Mock()
        store.pending_digest.return_value = [NS(id=1, identity="known")]
        WATCH["_send_digest"]({}, store, notifier, dry_run=True)
        store.mark_notified.assert_not_called()
        notifier.send_digest.assert_not_called()

    def test_recheck_does_not_notify_confirmed_family(self):
        notifier = Mock()
        writer = LiveWriter(Mock(), notifier)
        writer.notify(NS(), event=NS(), report={"fused": {"identity": "known"}},
                      clip_name=None, clip_delay_s=None, log=lambda text: None)
        notifier.send_immediate.assert_not_called()

if __name__ == "__main__":
    unittest.main()
