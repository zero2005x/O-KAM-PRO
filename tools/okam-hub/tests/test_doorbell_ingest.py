"""Tests for battery doorbell push ingest, persistent SQLite uploads, and LAN keepalive."""

from __future__ import annotations

import hashlib
import socket
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from hub import retention
from hub.api import create_app
from hub.config import Camera, Config

TOKEN = "doorbell-test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


class ToggleStorage:
    enabled = True

    def __init__(self, *, fail_suffix: str | None = None, fail_all: bool = False):
        self.fail_suffix = fail_suffix
        self.fail_all = fail_all
        self.uploaded: dict[str, bytes] = {}

    def key(self, *, camera_id: str, event_id: str, suffix: str) -> str:
        return f"okam/{camera_id}/{event_id}{suffix}"

    def upload(self, path: Path, key: str) -> str:
        if self.fail_all or (self.fail_suffix and key.endswith(self.fail_suffix)):
            raise RuntimeError(f"simulated failure on {key}")
        self.uploaded[key] = path.read_bytes()
        return key

    def health(self) -> dict:
        return {"enabled": True, "ok": None, "detail": "cached"}

    def check(self) -> dict:
        return {"enabled": True, "ok": not self.fail_all}

    def presign(self, key: str, expires: int = 3600) -> str:
        return f"http://s3.invalid/{key}"


def make_config(tmp_path: Path, *, keepalive_port: int = 0, s3_bucket: str = "") -> Config:
    return Config(
        data_dir=tmp_path / "state",
        api_token=TOKEN,
        cameras=(Camera(id="bmw1", rtsp_url="", push_only=True),),
        sweep_interval=3600,
        s3_bucket=s3_bucket,
        keepalive_host="127.0.0.1",
        keepalive_port=keepalive_port,
    )


def test_ingest_paired_media_sha256_idempotency_and_conflict(tmp_path: Path) -> None:
    app = create_app(make_config(tmp_path))
    jpeg = b"\xff\xd8\xff\xe0" + b"JPEGDATA" * 20 + b"\xff\xd9"
    mp4 = b"\x00\x00\x00\x18ftypisom" + b"\x00" * 64
    jpeg_sha = hashlib.sha256(jpeg).hexdigest()
    mp4_sha = hashlib.sha256(mp4).hexdigest()

    with TestClient(app) as client:
        # Bad SHA-256 must be rejected
        bad = client.post(
            "/ingest/events",
            headers=AUTH,
            data={
                "camera_id": "bmw1",
                "event_id": "evt_bmw1_bad",
                "kind": "doorbell",
                "snapshot_sha256": "0" * 64,
            },
            files={"snapshot": ("snap.jpg", jpeg, "image/jpeg")},
        )
        assert bad.status_code == 400
        assert client.get("/events/evt_bmw1_bad", headers=AUTH).status_code == 404

        # Valid paired upload succeeds
        res = client.post(
            "/ingest/events",
            headers=AUTH,
            data={
                "camera_id": "bmw1",
                "event_id": "evt_bmw1_001",
                "kind": "doorbell",
                "battery_pct": "92",
                "charging": "0",
                "wakeup_reason": "2",
                "snapshot_sha256": jpeg_sha,
                "clip_sha256": mp4_sha,
            },
            files={
                "snapshot": ("snap.jpg", jpeg, "image/jpeg"),
                "clip": ("clip.mp4", mp4, "video/mp4"),
            },
        )
        assert res.status_code == 201
        evt = res.json()
        assert evt["id"] == "evt_bmw1_001"
        assert evt["meta"]["battery_pct"] == 92
        assert evt["meta"]["hashes"]["snapshot_sha256"] == jpeg_sha
        assert evt["meta"]["hashes"]["clip_sha256"] == mp4_sha

        assert client.get("/events/evt_bmw1_001/snapshot", headers=AUTH).content == jpeg
        assert client.get("/events/evt_bmw1_001/clip", headers=AUTH).content == mp4

        # Exact retry is idempotent (200 OK, still 1 row)
        retry = client.post(
            "/ingest/events",
            headers=AUTH,
            data={
                "camera_id": "bmw1",
                "event_id": "evt_bmw1_001",
                "kind": "doorbell",
                "snapshot_sha256": jpeg_sha,
                "clip_sha256": mp4_sha,
            },
            files={
                "snapshot": ("snap.jpg", jpeg, "image/jpeg"),
                "clip": ("clip.mp4", mp4, "video/mp4"),
            },
        )
        assert retry.status_code == 200
        assert client.get("/events", headers=AUTH).json()["count"] == 1

        # Same event_id with different content returns 409 Conflict and records conflict alert
        other_jpeg = b"\xff\xd8\xff\xe0DIFF\xff\xd9"
        conflict = client.post(
            "/ingest/events",
            headers=AUTH,
            data={"camera_id": "bmw1", "event_id": "evt_bmw1_001", "kind": "doorbell"},
            files={"snapshot": ("snap.jpg", other_jpeg, "image/jpeg")},
        )
        assert conflict.status_code == 409
        after = client.get("/events/evt_bmw1_001", headers=AUTH).json()
        assert len(after["meta"]["conflicts"]) == 1


def test_persistent_upload_queue_survives_restart_and_partial_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    storage = ToggleStorage(fail_suffix=".mp4")
    monkeypatch.setattr("hub.api.Storage", lambda config: storage)

    jpeg = b"\xff\xd8\xff\xe0PHOTO\xff\xd9"
    mp4 = b"\x00\x00\x00\x18ftypisom" + b"\x11" * 32

    cfg = make_config(tmp_path, s3_bucket="my-taipei-bucket")
    app1 = create_app(cfg)
    app1.state.uploads.retry_delay = 0.05

    with TestClient(app1) as c1:
        res = c1.post(
            "/ingest/events",
            headers=AUTH,
            data={"camera_id": "bmw1", "event_id": "evt_restart_1", "kind": "pir"},
            files={
                "snapshot": ("snap.jpg", jpeg, "image/jpeg"),
                "clip": ("clip.mp4", mp4, "video/mp4"),
            },
        )
        assert res.status_code == 201
        assert app1.state.uploads.wait_idle(5.0)
        # Photo succeeded, video failed -> tracked independently!
        evt = c1.get("/events/evt_restart_1", headers=AUTH).json()
        assert evt["s3_snapshot_key"] == "okam/bmw1/evt_restart_1.jpg"
        assert evt["s3_clip_key"] is None
        assert "okam/bmw1/evt_restart_1.jpg" in storage.uploaded
        assert "okam/bmw1/evt_restart_1.mp4" not in storage.uploaded

        # Retention must NOT delete expired event while clip upload is still unconfirmed
        report = retention.sweep(cfg, app1.state.db, now=time.time() + 30 * 86400)
        assert report.get("protected_pending_uploads", 0) >= 1
        assert c1.get("/events/evt_restart_1", headers=AUTH).status_code == 200

    # Simulate Pi restart + cloud recovery: new create_app on same SQLite DB
    storage.fail_suffix = None
    app2 = create_app(cfg)
    app2.state.uploads.retry_delay = 0.05
    with TestClient(app2) as c2:
        requeued = c2.post("/storage/retry-uploads", headers=AUTH)
        assert requeued.status_code == 200
        assert requeued.json()["requeued"] == 1
        assert app2.state.uploads.wait_idle(5.0)
        evt2 = c2.get("/events/evt_restart_1", headers=AUTH).json()
        assert evt2["s3_snapshot_key"] == "okam/bmw1/evt_restart_1.jpg"
        assert evt2["s3_clip_key"] == "okam/bmw1/evt_restart_1.mp4"
        assert storage.uploaded["okam/bmw1/evt_restart_1.mp4"] == mp4


def test_lan_hi3861l_keepalive_and_remote_wake(tmp_path: Path) -> None:
    # Find a free ephemeral port
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    app = create_app(make_config(tmp_path, keepalive_port=port))
    with TestClient(app) as client:
        with socket.create_connection(("127.0.0.1", port), timeout=3.0) as mcu:
            mcu.settimeout(3.0)
            mcu.sendall(f"HI bmw1 4120 1 {TOKEN}\n".encode())
            line = mcu.recv(128).decode()
            assert line.startswith("OK ")

            # Heartbeat
            mcu.sendall(b"PING 4105 0\n")
            pong = mcu.recv(128).decode()
            assert pong.startswith("PONG ")

            ka = client.get("/cameras/bmw1/keepalive", headers=AUTH).json()
            assert ka["connected"] is True
            assert ka["battery_mv"] == 4105
            assert ka["charging"] is False

            # Health reports push camera reachable via keepalive
            health = client.get("/health").json()
            assert health["cameras"][0]["via"] == "push"
            assert health["cameras"][0]["reachable"] is True

            # Trigger remote wake from Pi API -> MCU immediately receives WAKE
            w = client.post("/cameras/bmw1/wake?reason=live_view", headers=AUTH)
            assert w.status_code == 200
            assert w.json()["sent"] is True
            wake_line = mcu.recv(128).decode().strip()
            assert wake_line == "WAKE live_view"
