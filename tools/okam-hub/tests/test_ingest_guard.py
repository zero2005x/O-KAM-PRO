"""Ingest must not start a writer when the filesystem reserve is gone."""

from __future__ import annotations

import time
from pathlib import Path

from hub.config import Camera, Config
from hub.ring import _Worker


def test_worker_pauses_on_low_disk(tmp_path: Path, monkeypatch) -> None:
    config = Config(
        data_dir=tmp_path / "state",
        cameras=(Camera(id="cam1", rtsp_url="rtsp://127.0.0.1:1/x"),),
        ingest=True,
        min_free_bytes=100,
        ring_seconds=10,
    )
    (config.ring_dir / "cam1").mkdir(parents=True, exist_ok=True)

    class Usage:
        free = 1
        total = 100
        used = 99

    monkeypatch.setattr("hub.ring.shutil.disk_usage", lambda _path: Usage)
    worker = _Worker(config, config.cameras[0])
    worker.start()
    try:
        for _ in range(40):
            if worker.state.paused:
                break
            time.sleep(0.05)
        assert worker.state.paused is True
        assert "disk guard" in worker.state.paused_reason
        assert worker.state.pid is None
    finally:
        worker.stop()
