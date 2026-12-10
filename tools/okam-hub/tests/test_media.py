"""Real-ffmpeg tests for the ring buffer, clip assembly and motion score.

These run the actual binaries (no mocks): a synthetic source is segmented into
MPEG-TS exactly like the ingest worker writes it, then the clip is cut from
those segments and validated with ffprobe.
"""

from __future__ import annotations

import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path

import pytest

from hub import clips, motion
from hub.config import Camera, Config

pytestmark = pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"),
    reason="ffmpeg/ffprobe not installed",
)


def make_config(tmp_path: Path, **overrides) -> Config:
    values = dict(
        data_dir=tmp_path / "state",
        api_token="t",
        cameras=(Camera(id="cam1", rtsp_url="rtsp://127.0.0.1:1/x"),),
        ring_segment_seconds=2,
        pre_seconds=2,
        post_seconds=2,
    )
    values.update(overrides)
    config = Config(**values)
    for directory in (config.ring_dir, config.clips_dir, config.snapshots_dir):
        directory.mkdir(parents=True, exist_ok=True)
    return config


def write_ring(
    tmp_path: Path,
    config: Config,
    *,
    seconds: int = 6,
    lavfi: str = "testsrc2=size=320x180:rate=15",
) -> list[Path]:
    work = tmp_path / "raw-segments"
    work.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", lavfi,
            "-t", str(seconds), "-c:v", "libx264", "-g", "15", "-pix_fmt", "yuv420p",
            "-f", "segment", "-segment_format", "mp4", "-segment_time", "2",
            "-reset_timestamps", "1",
            str(work / "seg%03d.mp4"),
        ],
        check=True,
    )
    directory = config.ring_dir / "cam1"
    directory.mkdir(parents=True, exist_ok=True)
    produced = sorted(work.glob("seg*.mp4"))
    # Names carry the segment start time; the mtime (renamed now) is what the
    # staleness check looks at, so the ring looks freshly written.
    base = int(time.time()) - 2 * len(produced)
    for index, path in enumerate(produced):
        stamp = datetime.fromtimestamp(base + index * 2).strftime("%Y%m%d-%H%M%S")
        path.rename(directory / f"{stamp}.mp4")
    return sorted(directory.glob("*.mp4"), key=lambda p: p.name)


def test_clip_is_cut_from_ring_with_pre_roll(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    files = write_ring(tmp_path, config)
    assert len(files) >= 3

    center = time.time() - 4  # leaves room for a real post-roll in the ring
    out = config.clips_dir / "cam1" / "evt_test.mp4"

    result = clips.clip_from_ring(
        config, config.cameras[0], out, center=center, pre=2, post=2, wait=False
    )

    assert out.exists() and out.stat().st_size > 1000
    assert result.pre_seconds is not None and result.pre_seconds >= 2
    assert result.post_seconds is not None and result.post_seconds >= 2
    info = clips.probe_media(config, out)
    duration = float(info["format"]["duration"])
    assert 2.0 <= duration <= 8.0, duration
    assert any(stream["codec_type"] == "video" for stream in info["streams"])

    snap = clips.snapshot_from_clip(config, out, config.snapshots_dir / "cam1" / "evt.jpg", at=1)
    assert snap.exists() and snap.stat().st_size > 500


def test_clip_fails_cleanly_on_empty_ring(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    with pytest.raises(clips.RecorderError):
        clips.clip_from_ring(
            config,
            config.cameras[0],
            config.clips_dir / "cam1" / "none.mp4",
            center=time.time(),
            pre=2,
            post=2,
            wait=False,
        )


def test_motion_score_separates_moving_and_static(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    moving = write_ring(tmp_path, config, seconds=4)
    moving_frames = motion.read_gray_frames(config, moving[0])
    assert motion.segment_score(moving_frames) > 6

    static_config = make_config(tmp_path / "static", ring_segment_seconds=2)
    static_files = write_ring(
        tmp_path / "static",
        static_config,
        seconds=4,
        lavfi="color=c=black:size=320x180:rate=15",
    )
    static_frames = motion.read_gray_frames(static_config, static_files[0])
    assert motion.segment_score(static_frames) < 1


def test_ring_window_includes_only_relevant_segments(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    files = write_ring(tmp_path, config, seconds=8)
    window = clips.ring_window(config, "cam1", center=time.time(), pre=2, post=2)
    names = [path.name for path in window]
    # The newest segment is still being written and must never be selected.
    assert files[-1].name not in names
    assert files[-2].name in names


def test_ring_window_refuses_stale_ring(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    files = write_ring(tmp_path, config, seconds=4)
    import os

    old = time.time() - 3600
    for path in files:
        os.utime(path, (old, old))
    assert clips.ring_window(config, "cam1", center=time.time(), pre=2, post=2) == []


def test_ring_window_respects_byte_budget(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    files = write_ring(tmp_path, config, seconds=8)
    all_sizes = [path.stat().st_size for path in files[:-1]]
    budget = sum(all_sizes[:1])

    window = clips.ring_window(
        config, "cam1", center=time.time(), pre=2, post=2, max_bytes=budget
    )
    # Never empty: the trigger and post-roll matter more than the oldest roll.
    assert 1 <= len(window) <= len(files) - 1
    assert sum(path.stat().st_size for path in window) <= max(budget, max(all_sizes))


def test_snapshot_refuses_a_stale_ring(tmp_path: Path) -> None:
    import os

    config = make_config(tmp_path)
    files = write_ring(tmp_path, config, seconds=4)
    old = time.time() - 3600
    for path in files:
        os.utime(path, (old, old))
    with pytest.raises(clips.RecorderError) as exc:
        clips.snapshot_from_ring(config, config.cameras[0], tmp_path / "snap.jpg")
    assert "stale" in str(exc.value)


def test_ring_window_covers_the_5_10_contract(tmp_path: Path) -> None:
    config = make_config(tmp_path, pre_seconds=5, post_seconds=10)
    files = write_ring(tmp_path, config, seconds=24)
    center = time.time() - 10.5

    window = clips.ring_window(config, "cam1", center, pre=5, post=10)
    pre, post, gaps = clips._coverage(window, center, 2)

    assert pre is not None and pre >= 5.0, pre
    assert post is not None and post >= 10.0, post
    assert gaps == []
