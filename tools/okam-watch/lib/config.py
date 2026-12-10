#!/usr/bin/env python3
"""Configuration loading and object construction shared by the okam-watch CLIs.

These lived inside the `okam-watch` script until `measure` needed them too;
duplicating them would have meant two places to keep in step for things like
the model paths and the face-gate defaults.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = HERE / "config.json"


def load_config(path: Path | None = None) -> dict:
    path = Path(path or os.environ.get("OKAM_WATCH_CONFIG", DEFAULT_CONFIG))
    if not path.is_file():
        raise SystemExit(
            f"config not found: {path}\n"
            f"Copy {HERE / 'config.example.json'} to {path} and edit it."
        )
    config = json.loads(path.read_text(encoding="utf-8"))
    # Relative paths in the config resolve against the config's own directory,
    # so the checkout can be moved without editing them.
    config["_base"] = str(path.parent)
    return config


def resolve_paths(config: dict) -> dict:
    paths = config.setdefault("paths", {})
    base = Path(config.get("_base", HERE))
    for key, default in (
        ("gallery", "state/gallery"),
        ("store", "state/events.db"),
        ("captures", "state/captures"),
        # HERE is tools/okam-watch, so two levels up is the project root.
        ("models", "../../research/face-bench/models"),
    ):
        value = Path(paths.get(key, default)).expanduser()
        paths[key] = value if value.is_absolute() else (base / value).resolve()
    return config


def build_engine(config: dict):
    """Construct the detector + embedder from the configured model paths."""
    from .face import FaceEngine

    models = Path(config["paths"]["models"])
    face_cfg = config.get("face", {}) or {}
    detector = models / face_cfg.get("detector_model", "yunet_2023mar.onnx")
    recognizer = models / face_cfg.get("recognizer_model", "sface_2021dec.onnx")
    for model in (detector, recognizer):
        if not model.is_file():
            raise SystemExit(
                f"model missing: {model}\n"
                f"Run research/face-bench/bench_latency.py once, or point "
                f"paths.models at a directory containing the ONNX files."
            )
    return FaceEngine(
        detector, recognizer,
        min_face_px=face_cfg.get("min_face_px", 48),
        min_sharpness=face_cfg.get("min_sharpness", 40.0),
        max_yaw=face_cfg.get("max_yaw", 0.55),
        min_score=face_cfg.get("min_score", 0.60),
    )


def build_rules(config: dict):
    from .rules import RuleConfig, RuleEngine, Window

    cfg = config.get("rules", {}) or {}
    forbidden = cfg.get("forbidden_window", ["23:00", "06:00"])
    return RuleEngine(RuleConfig(
        forbidden=Window(forbidden[0], forbidden[1]),
        match_threshold=cfg.get("match_threshold", 0.55),
        low_confidence_band=cfg.get("low_confidence_band", 0.08),
        cooldown_seconds=cfg.get("cooldown_seconds", 1800),
        notify_known_in_hours=cfg.get("notify_known_in_hours", False),
        suppress_known_always=cfg.get("suppress_known_always", True),
        notify_stranger_in_hours=cfg.get("notify_stranger_in_hours", True),
    ))


#: Defaults for the event-clip recheck (docs/EVENT_CLIP_INTEGRATION.md).
#: Every key is optional in config.json and read through `clip_recheck_config`,
#: so a config file written before this feature existed still loads and simply
#: runs in observe mode. The three values the spec fixes by name --
#: `min_interval`, `clip_slack`, `clip_wait`, `clip_recheck_band`, `mode` --
#: are here rather than in the worker so the watcher and the worker cannot
#: disagree about the band that decides whether an event is worth a replay.
CLIP_RECHECK_DEFAULTS = {
    # observe: measure the correspondence only, write nothing but the queue.
    # live:    also rewrite the event's recheck_* columns and notify on a flip.
    # Observe is the default deliberately -- the correspondence between the
    # watcher's trigger and the camera's clips is unverified (spec section 5).
    "mode": "observe",
    # At most one replay per this many seconds: a replay blinds live
    # monitoring for minutes (docs/P2P_SD_PLAYBACK.md 4.2).
    "min_interval": 600.0,
    # How far the clip's start may be from the event and still be its clip.
    "clip_slack": 90.0,
    # How long to keep re-listing while the camera writes the clip. The camera
    # writes it AFTER the event, so the first listing often does not have it.
    "clip_wait": 120.0,
    # A usable face whose best similarity is in [band, match_threshold) is
    # worth a second look; above it the live verdict was confident.
    "clip_recheck_band": 0.45,
    # Video seconds to replay. A _010 clip is about four to five seconds.
    "fetch_seconds": 6.0,
    # Replays are intermittent: roughly one attempt in three returns zero
    # packets, so retry is normal (docs/P2P_SD_PLAYBACK.md 6.2).
    "fetch_attempts": 3,
    # Measured recovery before the camera acknowledges again (~51 s), applied
    # between replay attempts and once more before the closing clip listing.
    "recovery_seconds": 50.0,
    # Budget for the post-replay listing that counts clips written while the
    # watcher was blind (spec section 4, "compensation").
    "compensation_wait": 90.0,
    # Grace added to the announced blind window beyond the estimated cost.
    "blind_extra": 60.0,
    # Sleep when there is nothing to claim or the rate limit is active.
    "poll_seconds": 30.0,
    # Listing pages to read; page 0 is the newest end of the card.
    "clip_pages": 1,
    # Frames to decode from the replayed clip, and how far apart to take them.
    "frames": 12,
    "frame_step": 8,
    # A `running` row older than this is treated as abandoned by a dead worker.
    "requeue_after": 900.0,
}


def clip_recheck_config(config: dict) -> dict:
    """The `clip_recheck` section with defaults filled in."""
    merged = dict(CLIP_RECHECK_DEFAULTS)
    section = config.get("clip_recheck") or {}
    if not isinstance(section, dict):
        return merged
    merged.update(section)
    return merged

