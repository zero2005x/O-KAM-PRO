from __future__ import annotations

import pytest

from hub import capacity


def test_estimate_scales_linearly() -> None:
    one = capacity.estimate(
        bitrate_kbps=1000, clip_seconds=10, events_per_day=10, retention_days=7
    )
    two = capacity.estimate(
        bitrate_kbps=1000, clip_seconds=20, events_per_day=10, retention_days=7
    )
    assert two["bytes_per_event"] > one["bytes_per_event"]
    assert two["bytes_total"] == pytest.approx(one["bytes_total"] * 2, rel=0.2)


def test_estimate_matches_hand_computation() -> None:
    result = capacity.estimate(
        bitrate_kbps=800,
        clip_seconds=20,
        events_per_day=37,
        retention_days=7,
        snapshot_bytes=20_000,
        per_file_overhead=0.0,
    )
    # 800 kbit/s * 20 s = 16,000 kbit = 2,000,000 bytes per clip
    assert result["clip_bytes"] == 2_000_000
    assert result["bytes_per_event"] == 2_020_000
    assert result["bytes_total"] == 2_020_000 * 37 * 7


def test_estimate_rejects_nonsense() -> None:
    with pytest.raises(ValueError):
        capacity.estimate(bitrate_kbps=0, clip_seconds=10, events_per_day=1)


def test_quota_boundary_gives_a_sustainable_rate() -> None:
    limit = capacity.boundary(
        quota_bytes=6 * 1024**3, bitrate_kbps=2500, clip_seconds=20
    )
    assert limit["max_events_retained"] == pytest.approx(995, abs=2)
    assert limit["sustainable_events_per_day"] == pytest.approx(142, abs=1)
    assert limit["quota_gib"] == 6.0


def test_stress_table_refuses_to_call_a_motion_storm_ok() -> None:
    rows = capacity.stress_table(6 * 1024**3)
    normal = [
        row for row in rows
        if row["bitrate_kbps"] == 2500
        and row["clip_seconds"] == 18
        and row["events_per_day"] == 37
    ][0]
    storm = [
        row for row in rows
        if row["bitrate_kbps"] == 2500
        and row["clip_seconds"] == 18
        and row["events_per_day"] == 2880
    ][0]
    assert normal["fits_7_days"] is True
    assert storm["fits_7_days"] is False
    assert storm["days_at_quota"] < 1


def test_boundary_rejects_zero_quota() -> None:
    with pytest.raises(ValueError):
        capacity.boundary(quota_bytes=0, bitrate_kbps=1000, clip_seconds=10)
