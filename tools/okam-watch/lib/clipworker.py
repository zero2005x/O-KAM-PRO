#!/usr/bin/env python3
"""The event-clip recheck worker: replay the clip, judge it again, measure.

Design: `docs/EVENT_CLIP_INTEGRATION.md`. Protocol and its limits:
`docs/P2P_SD_PLAYBACK.md`. This module is the logic; the `okam-clipworker`
executable owns the config file, the logging and the service loop around it.

Three things in here are deliberate and easy to get wrong:

**Observe mode is an object, not a flag.** A replay rewrites nothing and
notifies nobody. Rather than trusting an `if mode == "live"` at each call site,
observe mode holds an `ObserveOnlyWriter` whose write methods raise: there is
no live writer in the process at all, so a later edit cannot reach one by
accident. What observe mode does write is the `clip_requests` row -- the whole
point of phase one is the data in it.

**The blind window.** During a replay the camera refuses connections, which
the watcher reports as "camera unreachable". `blind_until` is announced in
`meta` *before* the camera is touched and cleared on the way out, and the
watcher suppresses its alert while it is in the future.

**A `_100` segment is never a substitute for a missing `_010` clip.** `offset`
is ignored by this firmware, so a `_100` replay always starts at the head of a
five-minute segment -- a different moment, presented as if it were the event.
"""

from __future__ import annotations

import datetime as dt
import re
import statistics
import time
from dataclasses import dataclass, replace

from . import clipfetch, clipjudge, sdclip
from .config import CLIP_RECHECK_DEFAULTS, clip_recheck_config
from .gallery import DEFAULT_MATCH_MARGIN, Gallery
from .store import ClipRequest, EventStore, TERMINAL_CLIP_STATES

__all__ = [
    "ClipWorkerConfig", "CameraOps", "ObserveOnlyWriter", "LiveWriter",
    "CameraUnreachable", "RateLimiter", "parse_clip_time", "choose_clip",
    "clips_in_window", "process_request", "run_loop", "summarize",
    "render_summary",
]

#: The camera writes event clips as `<YYYYMMDDHHMMSS>_010.mp4`. The timestamp is
#: the clip's START; continuous segments are `_100` and are never used here.
CLIP_NAME_RE = re.compile(r"^(\d{4})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})_010\.mp4$")


def parse_clip_time(name: str) -> float | None:
    """Epoch seconds for an event-clip name, or None if it is not one.

    The stamp is the camera's local clock, so it is compared against
    `event_when` in this host's local timezone -- the same clock the watcher
    stamps events with.
    """
    match = CLIP_NAME_RE.match(name)
    if not match:
        return None
    year, month, day, hour, minute, second = (int(part) for part in match.groups())
    try:
        return dt.datetime(year, month, day, hour, minute, second).timestamp()
    except ValueError:
        return None


def choose_clip(recordings, event_when: float, slack: float):
    """The `_010` clip nearest `event_when`, within `slack` seconds, or None.

    Only event clips are considered. A `_100` segment head is not the event:
    `offset` is ignored by this firmware, so replaying one starts at a moment
    up to five minutes away and would be judged as though it were the event.
    When nothing is close enough the caller records `no_clip` -- that is data
    too (spec section 5), not a failure to paper over.
    """
    best = None
    best_key = None
    for recording in recordings:
        started = parse_clip_time(recording.name)
        if started is None:
            continue
        distance = abs(started - event_when)
        if distance > slack:
            continue
        key = (distance, started)
        if best_key is None or key < best_key:
            best, best_key = recording, key
    return best


def clips_in_window(recordings, start: float, end: float) -> list[str]:
    """Event-clip names whose timestamp falls inside [start, end]."""
    found = []
    for recording in recordings:
        started = parse_clip_time(recording.name)
        if started is not None and start <= started <= end:
            found.append(recording.name)
    return sorted(found)


@dataclass
class RateLimiter:
    """At most one replay per `min_interval` seconds.

    The limit exists because a replay is not free for anyone else: the camera
    refuses connections while it runs and needs about a minute afterwards
    (docs/P2P_SD_PLAYBACK.md 4.2), so a burst of rechecks would blind live
    monitoring exactly when the street is busy.
    """

    min_interval: float = 600.0

    def remaining(self, last_started_at: float | None, now: float | None = None) -> float:
        if last_started_at is None:
            return 0.0
        now = time.time() if now is None else now
        return max(0.0, self.min_interval - (now - last_started_at))

    def due(self, last_started_at: float | None, now: float | None = None) -> bool:
        return self.remaining(last_started_at, now) <= 0.0


@dataclass
class ClipWorkerConfig:
    """`config["clip_recheck"]` with the spec's defaults filled in."""

    mode: str = "observe"
    min_interval: float = 600.0
    clip_slack: float = 90.0
    clip_wait: float = 120.0
    clip_recheck_band: float = 0.45
    fetch_seconds: float = 6.0
    fetch_attempts: int = 3
    recovery_seconds: float = 50.0
    compensation_wait: float = 90.0
    blind_extra: float = 60.0
    poll_seconds: float = 30.0
    clip_pages: int = 1
    frames: int = 12
    frame_step: int = 8
    requeue_after: float = 900.0

    @classmethod
    def from_config(cls, config: dict) -> "ClipWorkerConfig":
        raw = clip_recheck_config(config)

        def number(key: str) -> float:
            try:
                return float(raw.get(key, CLIP_RECHECK_DEFAULTS[key]))
            except (TypeError, ValueError):
                return float(CLIP_RECHECK_DEFAULTS[key])

        return cls(
            mode=str(raw.get("mode", "observe")).strip().lower() or "observe",
            min_interval=number("min_interval"),
            clip_slack=number("clip_slack"),
            clip_wait=number("clip_wait"),
            clip_recheck_band=number("clip_recheck_band"),
            fetch_seconds=number("fetch_seconds"),
            fetch_attempts=max(1, int(number("fetch_attempts"))),
            recovery_seconds=number("recovery_seconds"),
            compensation_wait=number("compensation_wait"),
            blind_extra=number("blind_extra"),
            poll_seconds=max(1.0, number("poll_seconds")),
            clip_pages=max(1, int(number("clip_pages"))),
            frames=max(1, int(number("frames"))),
            frame_step=max(1, int(number("frame_step"))),
            requeue_after=number("requeue_after"),
        )

    @property
    def live(self) -> bool:
        return self.mode == "live"

    @property
    def fetch_budget(self) -> float:
        """Wall seconds one replay attempt may take (protocol section 4)."""
        return max(sdclip.MIN_WALL_SECONDS,
                   self.fetch_seconds * sdclip.WALL_SECONDS_PER_VIDEO_SECOND)

    @property
    def expected_blind_seconds(self) -> float:
        """How long the camera is expected to be unavailable, worst case.

        Listing patience, every replay attempt plus its recovery pause, one
        more recovery pause before the closing listing, that listing's budget,
        and the configured grace. Announced before the first camera contact so
        the watcher stays quiet for the whole window instead of alerting
        halfway through it.
        """
        return (self.clip_wait
                + self.fetch_attempts * (self.fetch_budget + self.recovery_seconds)
                + self.recovery_seconds
                + max(0.0, self.compensation_wait)
                + self.blind_extra)


# ---------------------------------------------------------------------------
# writing the outcome
# ---------------------------------------------------------------------------
class ObserveModeViolation(RuntimeError):
    """Raised if anything in observe mode ever reaches for a live write."""


class CameraUnreachable(RuntimeError):
    """Raised when the camera never answered a single listing.

    Kept distinct from "no clip matched" on purpose. The share of `no_clip`
    requests is the measurement phase one uses to decide whether the camera
    writes clips for our events (spec section 5); a camera that was simply
    unreachable would inflate that share and make the camera look as though it
    never records anything, which is the opposite conclusion.
    """


class ObserveOnlyWriter:
    """The only writer observe mode constructs. Both write paths raise.

    This is the enforcement, not a comment about it: with no `LiveWriter`
    object in the process, an edit that removes the mode check somewhere else
    crashes loudly on the first request instead of silently rewriting an event
    or sending an alert from a mode that promises to do neither.
    """

    mode = "observe"

    def apply(self, *_args, **_kwargs):
        raise ObserveModeViolation(
            "observe mode must not rewrite events; "
            "set clip_recheck.mode = live to enable the rewrite path")

    def notify(self, *_args, **_kwargs):
        raise ObserveModeViolation(
            "observe mode must not notify; "
            "set clip_recheck.mode = live to enable notifications")


class LiveWriter:
    """Live mode: rewrite the event's `recheck_*` columns, notify on a flip."""

    mode = "live"

    def __init__(self, store: EventStore, notifier, *, notify: bool = True,
                 suppress_known_always: bool = True) -> None:
        self.store = store
        self.notifier = notifier
        self.notify_enabled = notify
        self.suppress_known_always = suppress_known_always

    def apply(self, request: ClipRequest, *, event, report: dict,
              clip_name: str | None, clip_delay_s: float | None,
              flipped: bool, log=print) -> bool:
        fused = report["fused"]
        if event is None or event.id is None:
            log(f"request #{request.id}: event #{request.event_id} is gone; "
                f"nothing to rewrite")
            return False
        self.store.apply_recheck(
            event.id,
            identity=fused["identity"],
            person_name=fused["person_name"],
            similarity=fused["similarity"],
        )
        log(f"event #{event.id} rechecked: {event.identity}"
            f"{'/' + event.person_name if event.person_name else ''} -> "
            f"{fused['identity']}"
            f"{'/' + fused['person_name'] if fused['person_name'] else ''}")
        if not flipped:
            return False
        self.notify(request, event=event, report=report, clip_name=clip_name,
                    clip_delay_s=clip_delay_s, log=log)
        return True

    def notify(self, request: ClipRequest, *, event, report: dict,
               clip_name: str | None, clip_delay_s: float | None, log=print) -> None:
        fused = report["fused"]
        if self.suppress_known_always and fused["identity"] == "known":
            log("confirmed family member; recheck notification suppressed")
            return
        before = (f"{event.identity}"
                  f"{'/' + event.person_name if event.person_name else ''}")
        after = (f"{fused['identity']}"
                 f"{'/' + fused['person_name'] if fused['person_name'] else ''}")
        similarity = (f"{fused['similarity']:.3f}"
                      if fused["similarity"] is not None else "n/a")
        delay = (f"{clip_delay_s:+.1f}s" if clip_delay_s is not None else "unknown")
        gain = report.get("multi_frame_gain") or 0.0
        title = f"[okam-watch] 事件 #{event.id} 身分更正：{after}"
        body = (
            f"門鈴事件 #{event.id} 重播 SD 卡片段後的判定與即時判定不同。\n"
            f"即時判定：{before}\n"
            f"片段判定：{after}（相似度 {similarity}）\n"
            f"片段：{clip_name or '未記錄'}（事件後 {delay}）\n"
            f"取樣 {report['frames']} 張，其中 {report['frames_usable']} 張有可用人臉；"
            f"多張融合比最佳單張{'高' if gain > 0 else '低'} {abs(gain):.3f}\n"
            f"（此為 clip_recheck.mode=live 的更正通知）"
        )
        if not self.notify_enabled:
            log(f"NOTIFY DISABLED (--no-notify): would send {title!r}")
            return
        if self.notifier is None:
            log("no notification channel configured; identity flip not sent")
            return
        for result in self.notifier.send_immediate(title, body, None):
            log(f"notify {result.channel}: {'ok' if result.ok else 'FAIL'} "
                f"{result.detail}")


def _identity_key(identity, person_name):
    """Collapse an identity to what a "flip" is about: who, or nobody known.

    `unidentifiable_face`, `no_face`, `missed` and `unknown` all mean "we
    cannot name this person", and a change between them is a change in
    confidence, not an identity. Comparing the raw strings would notify for
    `unidentifiable_face -> unknown`, which is noise and would train the
    reader to ignore the one notification that matters.
    """
    identity = getattr(identity, "value", identity) or "unknown"
    if identity in ("known", "ambiguous") and person_name:
        return identity, person_name
    return "unknown", None


# ---------------------------------------------------------------------------
# the camera, behind one object so the logic can be tested without it
# ---------------------------------------------------------------------------
class CameraOps:
    """Every camera contact the worker makes."""

    def __init__(self, config: dict) -> None:
        self.config = config

    def _list(self, cfg: ClipWorkerConfig, log) -> list:
        session = clipfetch.connect(self.config, log=log)
        try:
            return sdclip.SdReplay(session).recordings(pages=cfg.clip_pages)
        finally:
            session.close()

    def find_clip(self, event_when: float, *, cfg: ClipWorkerConfig, log=print,
                  sleep=time.sleep):
        """List until a matching `_010` clip appears, or `clip_wait` runs out.

        The camera writes the clip *after* the event, so the first listing
        usually does not contain it; re-listing on the same session is cheap
        and is what the wait is for.

        Returns the chosen clip, or None when the camera listed successfully
        but has nothing near the event. Raises `CameraUnreachable` when no
        listing ever succeeded -- those are different facts and the summary
        counts them separately.
        """
        deadline = time.monotonic() + max(0.0, cfg.clip_wait)
        session, attempt, listings = None, 0, 0
        last_error: str | None = None
        try:
            while True:
                attempt += 1
                if session is None:
                    try:
                        session = clipfetch.connect(self.config, log=log)
                    except Exception as exc:  # noqa: BLE001
                        last_error = f"{type(exc).__name__}: {exc}"
                        log(f"listing {attempt}: camera did not answer "
                            f"({last_error})")
                        if time.monotonic() >= deadline:
                            break
                        sleep(min(10.0, max(1.0, deadline - time.monotonic())))
                        continue
                try:
                    recordings = sdclip.SdReplay(session).recordings(pages=cfg.clip_pages)
                    listings += 1
                except Exception as exc:  # noqa: BLE001
                    last_error = f"{type(exc).__name__}: {exc}"
                    log(f"listing {attempt} failed: {last_error}")
                    recordings = []
                    session.close()
                    session = None
                clip = choose_clip(recordings, event_when, cfg.clip_slack)
                if clip is not None:
                    started = parse_clip_time(clip.name)
                    log(f"clip {clip.name} is {started - event_when:+.1f}s from "
                        f"the event ({clip.size:,} B)")
                    return clip
                if not recordings:
                    log("listing returned nothing (a cold session lists empty "
                        "for the first few calls, so this is retried)")
                else:
                    log(f"listing {attempt}: {len(recordings)} recordings, none "
                        f"within {cfg.clip_slack:.0f}s of the event")
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                sleep(min(10.0, max(1.0, remaining)))
        finally:
            if session is not None:
                session.close()
        if listings == 0:
            raise CameraUnreachable(
                f"no listing succeeded within {cfg.clip_wait:.0f}s; "
                f"last error: {last_error or 'unknown'}")
        log(f"no _010 clip within {cfg.clip_slack:.0f}s of the event after "
            f"{listings} listing(s)")
        return None

    def fetch(self, name: str, *, cfg: ClipWorkerConfig, log=print) -> bytes:
        return clipfetch.replay_with_retry(
            self.config, name, seconds=cfg.fetch_seconds,
            attempts=cfg.fetch_attempts, recovery=cfg.recovery_seconds, log=log)

    def compensation_listing(self, *, cfg: ClipWorkerConfig, log=print,
                             sleep=time.sleep):
        """List once after recovery, to count clips written while blind.

        Best effort by construction: the camera has just been replayed and may
        not answer at all inside the budget. Returning None means "could not
        count", which is reported as such rather than as zero. The recovery
        pause comes first because a session opened before the camera is ready
        fails for a reason that has nothing to do with the listing.
        """
        if cfg.compensation_wait <= 0:
            return None
        log(f"waiting {cfg.recovery_seconds:.0f}s for the camera to recover "
            f"before counting the clips written while it was blind")
        sleep(max(0.0, cfg.recovery_seconds))
        deadline = time.monotonic() + cfg.compensation_wait
        while True:
            try:
                return self._list(cfg, log)
            except Exception as exc:  # noqa: BLE001
                log(f"compensation listing failed: {type(exc).__name__}: {exc}")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None
            sleep(min(10.0, max(1.0, remaining)))


# ---------------------------------------------------------------------------
# one request
# ---------------------------------------------------------------------------
def build_outcome(request: ClipRequest, event, report: dict, *,
                  cfg: ClipWorkerConfig, clip_name: str | None,
                  clip_delay_s: float | None, clip_size: int | None = None,
                  flip: bool, notified: bool) -> dict:
    live = None
    if event is not None:
        live = {
            "identity": event.identity,
            "person_name": event.person_name,
            "similarity": event.similarity,
            "action": event.action,
            "reason": event.reason,
        }
    return {
        "mode": cfg.mode,
        "request_id": request.id,
        "event_id": request.event_id,
        "event_when": request.event_when,
        "reason": request.reason,
        "clip": {
            "name": clip_name,
            "size": clip_size,
            "delay_s": round(float(clip_delay_s), 3) if clip_delay_s is not None else None,
        },
        "live": live,
        "fused": report["fused"],
        "best_single_frame": report["best_single_frame"],
        "multi_frame_gain": report.get("multi_frame_gain"),
        "frames": report["frames"],
        "frames_usable": report["frames_usable"],
        "faces": report["faces"],
        "people": report.get("people", []),
        # Computed in both modes: in observe mode this is the measurement, not
        # an action -- how often live mode *would* have rewritten the event.
        "identity_flip": bool(flip),
        "notified": bool(notified),
        "recorded_at": time.time(),
    }


def process_request(store: EventStore, request: ClipRequest, *, config: dict,
                    cfg: ClipWorkerConfig, writer, camera: CameraOps, engine,
                    gallery_loader, rules, log=print, now: float | None = None,
                    sleep=time.sleep, judge_fn=None, frames_fn=None,
                    clock=time.time) -> dict:
    """Fetch the clip for one request, judge it, record what was found.

    Never raises for an expected failure: a camera that will not answer, a
    clip that never appears and a replay that returns nothing are all outcomes
    this feature exists to measure, and each one is recorded on the request.

    `judge_fn`/`frames_fn` default to the real judging path and `clock` to the
    wall clock; they exist so the observe/live write behaviour and the blind
    window can be tested without a camera, a model, or a real minute of
    waiting.
    """
    judge_fn = judge_fn or clipjudge.judge
    frames_fn = frames_fn or sdclip.grab_frames
    now = clock() if now is None else now
    blind_start = now
    blind_until = now + cfg.expected_blind_seconds
    store.set_blind_until(blind_until)
    log(f"request #{request.id}: event #{request.event_id} at "
        f"{_clock(request.event_when)} ({request.reason or 'no reason given'}); "
        f"camera announced blind until {_clock(blind_until)}")

    result = {"request_id": request.id, "state": "failed", "last_error": None}
    replayed = False
    try:
        try:
            clip = camera.find_clip(request.event_when, cfg=cfg, log=log,
                                    sleep=sleep)
        except CameraUnreachable as exc:
            # Not `no_clip`: the camera never answered, so nothing was learned
            # about whether it has a clip. Counting these together would make
            # the phase-one no_clip share meaningless.
            store.finish_clip_request(request.id, state="failed",
                                      last_error="camera_unreachable")
            log(f"request #{request.id}: camera_unreachable -- {exc}")
            return {**result, "last_error": "camera_unreachable"}
        if clip is None:
            store.finish_clip_request(request.id, state="failed",
                                      last_error="no_clip")
            log(f"request #{request.id}: no_clip -- the camera has no _010 clip "
                f"near this event")
            return {**result, "last_error": "no_clip"}

        clip_start = parse_clip_time(clip.name)
        clip_delay_s = clip_start - request.event_when
        replayed = True
        stream = camera.fetch(clip.name, cfg=cfg, log=log)
        if not stream:
            store.finish_clip_request(request.id, state="failed",
                                      clip_name=clip.name,
                                      clip_delay_s=clip_delay_s,
                                      last_error="no_media")
            log(f"request #{request.id}: no_media -- every replay of "
                f"{clip.name} returned nothing")
            return {**result, "last_error": "no_media"}

        frames = frames_fn(stream, cfg.frames, step=cfg.frame_step)
        log(f"request #{request.id}: {len(stream):,} B replayed, "
            f"{len(frames)} frame(s) decoded")
        if not frames:
            store.finish_clip_request(request.id, state="failed",
                                      clip_name=clip.name,
                                      clip_delay_s=clip_delay_s,
                                      last_error="no_frames")
            log(f"request #{request.id}: no_frames -- nothing decodable from "
                f"{clip.name}")
            return {**result, "last_error": "no_frames"}

        report, _sample = judge_fn(
            engine, gallery_loader(), frames,
            threshold=rules.config.match_threshold,
            margin=DEFAULT_MATCH_MARGIN,
            classify=rules.classify,
        )
        fused = report["fused"]
        log(f"request #{request.id}: fused {fused['identity']}"
            f"{'/' + fused['person_name'] if fused['person_name'] else ''} "
            f"(sim {fused['similarity']}, top3 {fused['similarity_top3']}, "
            f"{fused['frames_over_threshold']} frame(s) over threshold); "
            f"best single frame {report['best_single_frame']['identity']} "
            f"(sim {report['best_single_frame']['similarity']})")

        event = store.get_event(request.event_id) if request.event_id else None
        live_key = _identity_key(event.identity, event.person_name) if event else None
        flip = live_key is not None and live_key != _identity_key(
            fused["identity"], fused["person_name"])

        notified = False
        if writer.mode == "live":
            notified = writer.apply(request, event=event, report=report,
                                    clip_name=clip.name,
                                    clip_delay_s=clip_delay_s, flipped=flip,
                                    log=log)
        else:
            # Said out loud in the log, every time: "nothing happened" must not
            # be the only evidence that nothing happened.
            live_identity = event.identity if event else "?"
            log(f"request #{request.id}: observe mode -- wrote the "
                f"clip_requests row only; event #{request.event_id} untouched "
                f"and no notification sent"
                + (f" (live mode would have flagged an identity flip: "
                   f"{live_identity} -> {fused['identity']})" if flip else ""))
        outcome = build_outcome(request, event, report, cfg=cfg,
                                clip_name=clip.name, clip_delay_s=clip_delay_s,
                                clip_size=clip.size, flip=flip, notified=notified)
        store.finish_clip_request(request.id, state="done", clip_name=clip.name,
                                  clip_delay_s=clip_delay_s, outcome=outcome)
        log(f"request #{request.id}: done (clip {clip.name}, "
            f"{clip_delay_s:+.1f}s from the event)")
        return {**result, "state": "done", "outcome": outcome}
    except Exception as exc:  # noqa: BLE001 - one bad request must not stop the loop
        message = f"{type(exc).__name__}: {exc}"
        store.finish_clip_request(request.id, state="failed",
                                  last_error=message[:400])
        log(f"request #{request.id}: failed -- {message}")
        return {**result, "last_error": message}
    finally:
        # Compensation is for a window the camera actually spent replaying.
        # A request that never reached a replay (no_clip, or a failure during
        # listing) did not take the camera away, so there is nothing to count
        # and no reason to pay for another listing.
        if replayed:
            _report_blind_window(store, camera, cfg=cfg, blind_start=blind_start,
                                 log=log, sleep=sleep, clock=clock)
        store.set_blind_until(0.0)
        log(f"request #{request.id}: blind window cleared")


def _report_blind_window(store: EventStore, camera: CameraOps, *,
                         cfg: ClipWorkerConfig, blind_start: float, log=print,
                         sleep=time.sleep, clock=time.time) -> None:
    """Spec section 4 compensation: say what the blind window cost.

    The answer is not a hedge -- the event clips written during the window are
    themselves the record of what happened while the watcher could not look.
    """
    blind_end = clock()
    minutes = max(1.0, (blind_end - blind_start) / 60.0)
    try:
        recordings = camera.compensation_listing(cfg=cfg, log=log, sleep=sleep)
    except Exception as exc:  # noqa: BLE001 - compensation is never fatal
        log(f"compensation failed: {type(exc).__name__}: {exc}")
        recordings = None
    if recordings is None:
        log(f"monitoring was down for about {minutes:.0f} minute(s) "
            f"({_clock(blind_start)}-{_clock(blind_end)}); the camera did not "
            f"answer afterwards, so the clips written in that window could not "
            f"be counted")
        return
    names = clips_in_window(recordings, blind_start, blind_end)
    log(f"monitoring was down for about {minutes:.0f} minute(s) "
        f"({_clock(blind_start)}-{_clock(blind_end)}); {len(names)} event "
        f"clip(s) fall in that window"
        + (f": {', '.join(names)}" if names else ""))


def _clock(epoch: float) -> str:
    return dt.datetime.fromtimestamp(epoch).strftime("%H:%M:%S")


# ---------------------------------------------------------------------------
# the loop
# ---------------------------------------------------------------------------
def run_loop(config: dict, *, once: bool = False, force_observe: bool = False,
             notify: bool = True, log=print, sleep=time.sleep,
             camera: CameraOps | None = None, store: EventStore | None = None,
             engine=None, rules=None, writer=None,
             gallery_loader=None, judge_fn=None, frames_fn=None) -> int:
    """Claim and process requests until stopped (or once, for `--once`)."""
    from .config import build_engine, build_rules  # noqa: PLC0415

    cfg = ClipWorkerConfig.from_config(config)
    if force_observe and cfg.live:
        log("clip_recheck.mode=live overridden to observe by --observe")
        cfg = replace(cfg, mode="observe")
    if cfg.mode not in ("observe", "live"):
        log(f"unknown clip_recheck.mode={cfg.mode!r}; running in observe mode")
        cfg = replace(cfg, mode="observe")

    owns_store = store is None
    store = store or EventStore(config["paths"]["store"])
    try:
        requeued = store.requeue_stale_clip_requests(older_than=cfg.requeue_after)
        if requeued:
            log(f"requeued {requeued} request(s) left running by a previous "
                f"worker")
        engine = engine or build_engine(config)
        rules = rules or build_rules(config)
        if gallery_loader is None:
            gallery_path = config["paths"]["gallery"]
            gallery_loader = lambda: Gallery.load(gallery_path)  # noqa: E731
        camera = camera or CameraOps(config)
        if writer is None:
            if cfg.live:
                from .notify import Notifier  # noqa: PLC0415
                # notify=False constructs nothing at all: "--no-notify" must be
                # provably unable to deliver, not merely polite about it.
                notifier = Notifier(config.get("notify", {})) if notify else None
                writer = LiveWriter(
                    store, notifier, notify=notify,
                    suppress_known_always=(config.get("rules") or {}).get(
                        "suppress_known_always", True))
            else:
                writer = ObserveOnlyWriter()

        if cfg.expected_blind_seconds > cfg.min_interval:
            log(f"WARNING: the estimated blind window "
                f"({cfg.expected_blind_seconds:.0f}s) is longer than "
                f"min_interval ({cfg.min_interval:.0f}s); live monitoring is "
                f"blind for most of the time between rechecks")
        log(f"clip worker: mode={cfg.mode} min_interval={cfg.min_interval:.0f}s "
            f"slack={cfg.clip_slack:.0f}s wait={cfg.clip_wait:.0f}s "
            f"band={cfg.clip_recheck_band}")

        limiter = RateLimiter(cfg.min_interval)
        while True:
            remaining = limiter.remaining(store.last_clip_started_at())
            if remaining > 0:
                log(f"rate limit: next replay allowed in {remaining:.0f}s")
                if once:
                    return 0
                sleep(min(remaining, cfg.poll_seconds))
                continue
            if store.pending_clip_request_count() == 0:
                if once:
                    log("no pending clip requests")
                    return 0
                sleep(cfg.poll_seconds)
                continue
            request = store.claim_clip_request()
            if request is None:
                continue
            process_request(store, request, config=config, cfg=cfg,
                            writer=writer, camera=camera, engine=engine,
                            gallery_loader=gallery_loader, rules=rules,
                            log=log, sleep=sleep, judge_fn=judge_fn,
                            frames_fn=frames_fn)
            if once:
                return 0
    finally:
        if owns_store:
            store.close()


# ---------------------------------------------------------------------------
# the observation report -- what phase one exists to produce
# ---------------------------------------------------------------------------
def _percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, int(round(fraction * (len(ordered) - 1))))
    return ordered[index]


def _delay_buckets(delays: list[float], slack: float) -> dict[str, int]:
    """Non-overlapping buckets, so the counts always add up to n.

    The edges stop at `slack` rather than being fixed: with a slack of 30 the
    60 s edge is not a bucket boundary at all, and keeping it would have made
    one measurement fall into two buckets.
    """
    cuts = [cut for cut in sorted({0.0, 15.0, 30.0, 60.0, float(slack)})
            if cut <= slack]
    edges = [(-1e9, 0.0, "<0 (clip started before the event)")]
    for low, high in zip(cuts, cuts[1:]):
        label = f"{low:.0f}-{high:.0f}s"
        if high == slack:
            label += " (within slack)"
        edges.append((low, high, label))
    edges.append((max(0.0, slack), 1e9, f">{slack:.0f}s (beyond slack)"))
    counts = {}
    for low, high, label in edges:
        counts[label] = sum(1 for d in delays if low <= d < high)
    return counts


def summarize(store: EventStore, *, since: float | None = None,
              slack: float = 90.0) -> dict:
    """The three numbers spec section 5 says decide whether live mode is safe.

    The distribution of `clip_delay_s`, the share of `no_clip` failures, and
    how often the fused verdict differs from the live one. Everything else in
    here is context for those.
    """
    rows = store.clip_requests(since=since)
    finished = [r for r in rows if r.state in TERMINAL_CLIP_STATES]
    done = [r for r in rows if r.state == "done"]
    no_clip = [r for r in rows if r.last_error == "no_clip"]
    other_errors: dict[str, int] = {}
    for row in rows:
        if row.last_error and row.last_error != "no_clip":
            key = row.last_error.split(":")[0][:60]
            other_errors[key] = other_errors.get(key, 0) + 1

    delays = [float(r.clip_delay_s) for r in done if r.clip_delay_s is not None]
    flips = [r for r in rows if (r.outcome or {}).get("identity_flip")]
    judged = [r for r in rows if (r.outcome or {}).get("fused")]
    gains = [float((r.outcome or {}).get("multi_frame_gain"))
             for r in judged
             if (r.outcome or {}).get("multi_frame_gain") is not None]
    fused_confirmed = [r for r in judged
                       if ((r.outcome or {}).get("fused") or {}).get("confirmed")]
    fused_no_face = [r for r in judged
                     if ((r.outcome or {}).get("fused") or {}).get("identity")
                     in ("no_face",)]

    def share(numerator: int, denominator: int) -> float | None:
        return round(numerator / denominator, 4) if denominator else None

    return {
        "requests": len(rows),
        "states": dict(store.clip_request_counts(since=since)),
        "finished": len(finished),
        "judged": len(judged),
        "no_clip": len(no_clip),
        "no_clip_share_of_finished": share(len(no_clip), len(finished)),
        "no_clip_share_of_all": share(len(no_clip), len(rows)),
        "other_errors": other_errors,
        "clip_delay_s": {
            "n": len(delays),
            "min": round(min(delays), 3) if delays else None,
            "p50": _percentile(delays, 0.5),
            "p90": _percentile(delays, 0.9),
            "max": round(max(delays), 3) if delays else None,
            # A clip that starts before the event is the normal case (the clip
            # covers the moment, the event fires inside it); a large negative
            # or a large positive is a clock/trigger question worth seeing.
            "before_event": sum(1 for d in delays if d < 0),
            "after_event": sum(1 for d in delays if d >= 0),
            "buckets": _delay_buckets(delays, slack),
        },
        "identity": {
            "judged": len(judged),
            "fused_differs_from_live": len(flips),
            "fused_differs_share": share(len(flips), len(judged)),
            "fused_confirmed": len(fused_confirmed),
            "fused_no_face": len(fused_no_face),
            "examples": [
                {
                    "request_id": r.id,
                    "event_id": r.event_id,
                    "live": ((r.outcome or {}).get("live") or {}).get("identity"),
                    "fused": ((r.outcome or {}).get("fused") or {}).get("identity"),
                    "fused_person": ((r.outcome or {}).get("fused") or {}).get("person_name"),
                    "similarity": ((r.outcome or {}).get("fused") or {}).get("similarity"),
                    "delay_s": r.clip_delay_s,
                }
                for r in flips[:8]
            ],
        },
        "multi_frame_gain": {
            "n": len(gains),
            "median": round(statistics.median(gains), 4) if gains else None,
            "improved": sum(1 for g in gains if g > 0.01),
            "worse": sum(1 for g in gains if g < -0.01),
        },
    }


def render_summary(report: dict, *, slack: float = 90.0) -> str:
    """Human-readable report; the spec's three questions come first."""
    lines: list[str] = []
    add = lines.append
    add("clip recheck -- observation summary")
    add("=" * 62)
    add(f"requests            : {report['requests']} "
        f"{report['states'] or ''}")
    add(f"judged (a clip came) : {report['judged']}")
    share = report["no_clip_share_of_finished"]
    add(f"no_clip              : {report['no_clip']}"
        + (f"  ({share * 100:.0f}% of finished)" if share is not None else ""))
    if report["other_errors"]:
        add(f"other failures       : {report['other_errors']}")
    add("")
    delays = report["clip_delay_s"]
    add("1. clip delay, event -> clip start (the correspondence assumption)")
    if not delays["n"]:
        add("   no measured delays yet")
    else:
        add(f"   n={delays['n']}  min={delays['min']:+.1f}s  "
            f"p50={delays['p50']:+.1f}s  p90={delays['p90']:+.1f}s  "
            f"max={delays['max']:+.1f}s")
        add(f"   clip started before the event: {delays['before_event']}   "
            f"after: {delays['after_event']}")
        for label, count in delays["buckets"].items():
            if count:
                add(f"     {label:38} {count}")
    add("")
    identity = report["identity"]
    add("2. fused vs live verdict (would live mode have changed anything?)")
    if not identity["judged"]:
        add("   nothing judged yet")
    else:
        diff = identity["fused_differs_share"]
        add(f"   judged={identity['judged']}  "
            f"fused differs={identity['fused_differs_from_live']}"
            + (f" ({diff * 100:.0f}%)" if diff is not None else ""))
        add(f"   fused confirmed an identity: {identity['fused_confirmed']}   "
            f"fused found nobody: {identity['fused_no_face']}")
        for example in identity["examples"]:
            add(f"     #{example['request_id']} event {example['event_id']}: "
                f"{example['live']} -> {example['fused']}"
                f"{'/' + example['fused_person'] if example['fused_person'] else ''}"
                f"  sim={example['similarity']}  delay={example['delay_s']}")
    add("")
    gain = report["multi_frame_gain"]
    add("3. did fusing across frames beat the best single frame?")
    add(f"   n={gain['n']}  median gain={gain['median']}  "
        f"improved={gain['improved']}  worse={gain['worse']}")
    add("")
    add("Read this before switching clip_recheck.mode to live:")
    if not identity["judged"]:
        add("   no judged requests yet -- there is nothing to justify a rewrite.")
    elif share is not None and share > 0.5:
        add(f"   {share * 100:.0f}% of finished requests found no clip at all: the")
        add("   camera is not writing clips for these events, so a live rewrite")
        add("   would mostly have nothing to rewrite.")
    else:
        add(f"   {identity['judged']} clip(s) judged, median delay "
            f"{delays['p50']:+.1f}s. This is a heuristic on small numbers --")
        add("   read the examples above before turning on a path that")
        add("   overwrites verdicts the watcher already made.")
        if delays["p50"] is not None and abs(delays["p50"]) > 60:
            add("   NOTE: the median delay is large; check that the camera and")
            add("   this host agree on the time before trusting the match.")
    return "\n".join(lines)


def observation_lines(config: dict, *, days: float = 7.0) -> tuple[dict, str]:
    """Convenience for the CLI: open the store, summarize, render."""
    cfg = ClipWorkerConfig.from_config(config)
    since = time.time() - days * 86400 if days else None
    store = EventStore(config["paths"]["store"])
    try:
        report = summarize(store, since=since, slack=cfg.clip_slack)
    finally:
        store.close()
    return report, render_summary(report, slack=cfg.clip_slack)
