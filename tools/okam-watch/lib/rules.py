#!/usr/bin/env python3
"""Time-window rules and notification tiering.

Implements the decisions recorded in docs/FACE_WATCHLIST_FEASIBILITY.md
section 10. The rules are deliberately simple, because the project's own event
data says they can afford to be: across 297 events over 8 days, the 23:00-06:00
window contained exactly **one** event. A fixed window captures essentially all
of the night-time anomaly without any need for a behavioural baseline, and it
has no cold-start problem.

The tiering exists for one reason: alarm fatigue. At ~37 events/day, an
immediate email per stranger would be ignored within a week, and an ignored
alert channel is worse than no alert channel. So only genuine night-time
anomalies interrupt; everything else accumulates into a daily digest.

Identity classification
-----------------------
    KNOWN      confirmed watchlist match (threshold + margin)
    AMBIGUOUS  matched, but the margin over the runner-up was too small,
               or the similarity sits in the low-confidence band
    UNKNOWN    nobody cleared the match threshold -> a stranger

AMBIGUOUS alerts as unidentified at any hour: only a confirmed family
match can suppress a presence notification.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from enum import Enum

#: Similarity band above the match threshold that is still treated as
#: uncertain. A face at 0.56 against a 0.55 threshold is technically a match
#: and practically a coin flip.
DEFAULT_LOW_CONFIDENCE_BAND = 0.08


class Identity(str, Enum):
    KNOWN = "known"
    AMBIGUOUS = "ambiguous"
    UNKNOWN = "unknown"


class Action(str, Enum):
    IMMEDIATE = "immediate"
    DIGEST = "digest"
    IGNORE = "ignore"


@dataclass
class Decision:
    action: Action
    identity: Identity
    reason: str
    person_name: str | None = None
    similarity: float | None = None

    def as_dict(self) -> dict:
        return {
            "action": self.action.value,
            "identity": self.identity.value,
            "reason": self.reason,
            "person_name": self.person_name,
            "similarity": round(self.similarity, 4) if self.similarity is not None else None,
        }


@dataclass
class Window:
    """A daily time window, optionally crossing midnight (23:00-06:00)."""

    start: str  # "HH:MM"
    end: str    # "HH:MM"

    def _minutes(self, text: str) -> int:
        hours, minutes = text.split(":")
        return int(hours) * 60 + int(minutes)

    def contains(self, when: dt.datetime) -> bool:
        now = when.hour * 60 + when.minute
        start, end = self._minutes(self.start), self._minutes(self.end)
        if start == end:
            return True  # degenerate window = always
        if start < end:
            return start <= now < end
        return now >= start or now < end  # wraps midnight

    def describe(self) -> str:
        return f"{self.start}-{self.end}"


@dataclass
class RuleConfig:
    forbidden: Window = field(default_factory=lambda: Window("23:00", "06:00"))
    match_threshold: float = 0.55
    low_confidence_band: float = DEFAULT_LOW_CONFIDENCE_BAND
    #: Seconds during which the same person is not alerted again. Guards the
    #: immediate path against a person loitering in frame.
    cooldown_seconds: int = 1800
    #: Notify on a confirmed watchlist member appearing during allowed hours.
    #: The project chose False: family coming home is the noisiest signal
    #: (the busiest hour held 51 events) and carries no security meaning.
    #: Used only when suppress_known_always is disabled.
    notify_known_in_hours: bool = False
    #: Confirmed family never notify, even during the forbidden window.
    suppress_known_always: bool = True
    #: Notify immediately on a stranger during ALLOWED hours, not just at
    #: night. Default True: "a stranger at the door" is the case the whole
    #: system exists for, and burying it in a daily digest makes the digest the
    #: only channel anyone reads. The cost is real and worth stating -- with an
    #: unenrolled neighbour generating most of the ~37 events/day, this is the
    #: setting that decides whether the alert channel survives contact with
    #: week two. `cooldown_seconds` bounds it to one alert per stranger burst.
    notify_stranger_in_hours: bool = True
    #: Immediate alerts outside the forbidden window at all.
    immediate_outside_window: bool = False


class RuleEngine:
    def __init__(self, config: RuleConfig | None = None) -> None:
        self.config = config or RuleConfig()
        self._last_alert: dict[str, float] = {}

    # -- classification ----------------------------------------------------
    def classify(self, similarity: float | None, margin: float | None) -> Identity:
        cfg = self.config
        if similarity is None or similarity < cfg.match_threshold:
            return Identity.UNKNOWN
        if margin is not None and margin < 0.05:
            return Identity.AMBIGUOUS
        if similarity < cfg.match_threshold + cfg.low_confidence_band:
            return Identity.AMBIGUOUS
        return Identity.KNOWN

    # -- decision ----------------------------------------------------------
    def _throttled(self, key: str, now_epoch: float | None) -> int | None:
        """Apply the per-identity cooldown. Returns remaining seconds, or None.

        A return value means "suppress"; None means "go ahead" (and the clock
        is started). The cooldown used to guard only the night path. It now
        guards every IMMEDIATE decision, because the daytime stranger rule was
        turned on and ~37 events/day concentrated around the same person would
        otherwise produce an alert per event.
        """
        if now_epoch is None:
            return None
        last = self._last_alert.get(key)
        if last is not None and now_epoch - last < self.config.cooldown_seconds:
            return int(self.config.cooldown_seconds - (now_epoch - last))
        self._last_alert[key] = now_epoch
        return None

    def decide(
        self,
        when: dt.datetime,
        *,
        similarity: float | None,
        margin: float | None,
        person_name: str | None,
        now_epoch: float | None = None,
    ) -> Decision:
        cfg = self.config
        identity = self.classify(similarity, margin)
        name = person_name if identity is not Identity.UNKNOWN else None

        # Keep the candidate name in the local record for review. The push
        # title labels ambiguous matches as unidentified, never as family.
        if identity is Identity.AMBIGUOUS and person_name:
            name = person_name

        if identity is Identity.KNOWN and cfg.suppress_known_always:
            return Decision(Action.IGNORE, identity,
                            "confirmed family member (notifications suppressed all day)",
                            name, similarity)

        # Uncertain matches never exempt a possible visitor. Alert at any
        # hour, sharing the stranger cooldown so uncertainty cannot spam.
        if identity is Identity.AMBIGUOUS:
            remaining = self._throttled("stranger", now_epoch)
            if remaining is not None:
                return Decision(Action.IGNORE, identity,
                                f"cooldown active for unidentified presence ({remaining}s remaining)",
                                name, similarity)
            return Decision(Action.IMMEDIATE, identity,
                            "身分不明：人臉比對信心不足，無法確認為家人",
                            name, similarity)

        night = cfg.forbidden.contains(when)

        if night:
            # Family suppression takes precedence above. Other presence
            # interrupts during the forbidden window.
            key = name or "stranger"
            remaining = self._throttled(key, now_epoch)
            if remaining is not None:
                return Decision(Action.IGNORE, identity,
                                f"cooldown active for {key} ({remaining}s remaining)",
                                name, similarity)
            return Decision(Action.IMMEDIATE, identity,
                            f"presence during forbidden window {cfg.forbidden.describe()}",
                            name, similarity)

        # Allowed hours.
        if identity is Identity.UNKNOWN:
            if not cfg.notify_stranger_in_hours:
                return Decision(Action.DIGEST, identity,
                                "stranger during allowed hours", None, similarity)
            # Strangers interrupt at any hour (the configured default). The
            # cooldown is shared by all strangers, so a person standing in
            # frame -- or the same unenrolled neighbour passing repeatedly --
            # produces one alert per cooldown, not one per event.
            remaining = self._throttled("stranger", now_epoch)
            if remaining is not None:
                return Decision(Action.IGNORE, identity,
                                f"cooldown active for stranger ({remaining}s remaining)",
                                None, similarity)
            return Decision(Action.IMMEDIATE, identity,
                            "stranger during allowed hours", None, similarity)

        # Known person, allowed hours.
        if cfg.notify_known_in_hours:
            return Decision(Action.DIGEST, identity,
                            "watchlist member during allowed hours", name, similarity)
        return Decision(Action.IGNORE, identity,
                        "watchlist member during allowed hours (not configured to notify)",
                        name, similarity)

    # -- calibration helper ------------------------------------------------
    def explain(self) -> dict:
        cfg = self.config
        return {
            "forbidden_window": cfg.forbidden.describe(),
            "match_threshold": cfg.match_threshold,
            "low_confidence_above": round(cfg.match_threshold + cfg.low_confidence_band, 3),
            "cooldown_seconds": cfg.cooldown_seconds,
            "notify_known_in_hours": cfg.notify_known_in_hours,
            "suppress_known_always": cfg.suppress_known_always,
            "notify_stranger_in_hours": cfg.notify_stranger_in_hours,
        }
