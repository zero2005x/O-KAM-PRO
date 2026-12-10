"""Storage sizing for the event-clip model.

The first phase records events, not 24/7. That makes the seven-day requirement
a small, checkable number instead of a guess: bitrate x clip length x events per
day x 7. This module keeps the arithmetic in one place so the doc, the tests and
the deployment runbook cannot drift from each other.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path


def estimate(
    *,
    bitrate_kbps: float,
    clip_seconds: float,
    events_per_day: float,
    retention_days: int = 7,
    snapshot_bytes: int = 30_000,
    per_file_overhead: float = 0.03,
) -> dict:
    if bitrate_kbps <= 0 or clip_seconds <= 0:
        raise ValueError("bitrate and clip length must be positive")
    clip_bytes = bitrate_kbps * 1000 / 8 * clip_seconds
    per_event = (clip_bytes + snapshot_bytes) * (1 + per_file_overhead)
    per_day = per_event * events_per_day
    total = per_day * retention_days
    return {
        "bitrate_kbps": bitrate_kbps,
        "clip_seconds": clip_seconds,
        "events_per_day": events_per_day,
        "retention_days": retention_days,
        "snapshot_bytes": snapshot_bytes,
        "clip_bytes": int(clip_bytes),
        "bytes_per_event": int(per_event),
        "bytes_per_day": int(per_day),
        "bytes_total": int(total),
        "gib_per_day": round(per_day / 1024**3, 3),
        "gib_total": round(total / 1024**3, 3),
    }


def boundary(
    *,
    quota_bytes: int,
    bitrate_kbps: float,
    clip_seconds: float,
    retention_days: int = 7,
    snapshot_bytes: int = 30_000,
    per_file_overhead: float = 0.03,
) -> dict:
    """How many events a quota can hold, and the sustainable daily rate.

    This is the answer to "will 6 GB actually hold seven days?" for a *given*
    event rate. The rate is an assumption, not a measurement: a motion detector
    with a 30 s cooldown can emit up to 2,880 events/day, far above the 37/day
    the old watcher produced.
    """
    if quota_bytes <= 0:
        raise ValueError("quota must be positive")
    per = globals()["estimate"](
        bitrate_kbps=bitrate_kbps,
        clip_seconds=clip_seconds,
        events_per_day=1,
        retention_days=retention_days,
        snapshot_bytes=snapshot_bytes,
        per_file_overhead=per_file_overhead,
    )
    per_event = per["bytes_per_event"]
    max_events = int(quota_bytes // per_event)
    sustainable_per_day = max_events // max(1, retention_days)
    return {
        "quota_gib": round(quota_bytes / 1024**3, 3),
        "bytes_per_event": per_event,
        "max_events_retained": max_events,
        "sustainable_events_per_day": sustainable_per_day,
        "retention_days": retention_days,
        "bitrate_kbps": bitrate_kbps,
        "clip_seconds": clip_seconds,
    }


def stress_table(quota_bytes: int, retention_days: int = 7) -> list[dict]:
    """Sensitivity of the seven-day guarantee to rate, length and bitrate."""
    rows: list[dict] = []
    for bitrate in (500, 2500, 6000):
        for clip in (15, 18, 60):
            limit = boundary(
                quota_bytes=quota_bytes,
                bitrate_kbps=bitrate,
                clip_seconds=clip,
                retention_days=retention_days,
            )
            for rate in (37, 150, 500, 2880):
                daily_bytes = limit["bytes_per_event"] * rate
                days = round(quota_bytes / daily_bytes, 2) if daily_bytes else None
                rows.append(
                    {
                        "bitrate_kbps": bitrate,
                        "clip_seconds": clip,
                        "events_per_day": rate,
                        "bytes_per_day_gib": round(daily_bytes / 1024**3, 3),
                        "days_at_quota": days,
                        "fits_7_days": bool(days and days >= retention_days),
                    }
                )
    return rows


def measure_media(ffprobe: str, paths: list[Path]) -> dict:
    """Average video bitrate and duration over real recorded files."""
    bitrates: list[float] = []
    durations: list[float] = []
    sizes: list[int] = []
    for path in paths:
        result = subprocess.run(
            [
                ffprobe, "-v", "error",
                "-show_entries", "format=duration,size:stream=codec_type,bit_rate",
                "-of", "json", str(path),
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        if result.returncode != 0:
            continue
        data = json.loads(result.stdout or "{}")
        duration = float(data.get("format", {}).get("duration") or 0)
        size = int(data.get("format", {}).get("size") or 0)
        video_bitrate = None
        for stream in data.get("streams", []):
            if stream.get("codec_type") == "video" and stream.get("bit_rate"):
                video_bitrate = float(stream["bit_rate"]) / 1000
        if duration > 0 and size > 0:
            durations.append(duration)
            sizes.append(size)
            bitrates.append(video_bitrate if video_bitrate else size * 8 / duration / 1000)
    if not bitrates:
        raise ValueError("no measurable media")
    return {
        "files": len(bitrates),
        "mean_bitrate_kbps": round(sum(bitrates) / len(bitrates), 1),
        "min_bitrate_kbps": round(min(bitrates), 1),
        "max_bitrate_kbps": round(max(bitrates), 1),
        "mean_duration_s": round(sum(durations) / len(durations), 2),
        "total_bytes": sum(sizes),
    }
