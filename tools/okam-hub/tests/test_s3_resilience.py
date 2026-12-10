"""S3 outages must not block or break the LAN flow."""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from hub.api import create_app
from hub.config import Camera, Config

TOKEN = "s3-token"


class FakeStorage:
    enabled = True

    def __init__(self, *, sleep: float = 0.0, fail: bool = False):
        self.sleep = sleep
        self.fail = fail
        self.uploaded: list[str] = []
        self.checks = 0

    def key(self, *, camera_id: str, event_id: str, suffix: str) -> str:
        return f"okam/{camera_id}/{event_id}{suffix}"

    def upload(self, path: Path, key: str) -> str:
        time.sleep(self.sleep)
        if self.fail:
            raise RuntimeError("object store unreachable")
        self.uploaded.append(key)
        return key

    def health(self) -> dict:
        # Deliberately does not touch the network.
        return {"enabled": True, "ok": None, "detail": "cached"}

    def check(self) -> dict:
        self.checks += 1
        return {"enabled": True, "ok": True, "checks": self.checks}

    def presign(self, key: str, expires: int = 3600) -> str:
        return f"http://s3.invalid/{key}"


def make_app(tmp_path: Path, storage: FakeStorage):
    config = Config(
        data_dir=tmp_path / "state",
        api_token=TOKEN,
        cameras=(Camera(id="cam1", rtsp_url="rtsp://127.0.0.1:1/x"),),
        sweep_interval=3600,
        s3_bucket="okam-media",
    )
    return config, create_app(config)


def fake_clip(config, camera, out_path, seconds=None, timeout=None):
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(b"fake-clip-bytes" * 100)
    return out_path


def test_slow_upload_does_not_block_event_or_health(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    storage = FakeStorage(sleep=2.5)
    monkeypatch.setattr("hub.api.Storage", lambda config: storage)
    monkeypatch.setattr("hub.recorder.record_clip", fake_clip)
    config, app = make_app(tmp_path, storage)

    started = time.time()
    with TestClient(app) as client:
        auth = {"Authorization": f"Bearer {TOKEN}"}
        response = client.post(
            "/events",
            headers=auth,
            json={"camera_id": "cam1", "kind": "person", "record_clip": True},
        )
        elapsed = time.time() - started
        assert response.status_code == 201
        event = response.json()
        assert elapsed < 1.0, f"event waited {elapsed:.2f}s for S3"
        assert event["clip_path"] and Path(event["clip_path"]).exists()
        assert event["meta"]["upload"] == "queued"

        # Local playback works while the upload is still sleeping.
        clip = client.get(f"/events/{event['id']}/clip", headers=auth)
        assert clip.status_code == 200

        health_started = time.time()
        health = client.get("/health")
        assert health.status_code == 200
        assert time.time() - health_started < 1.0
        assert health.json()["s3"]["ok"] is None  # cached, never probed

        assert app.state.uploads.wait_idle(12)
        waited = client.get(f"/events/{event['id']}", headers=auth).json()
        assert waited["s3_clip_key"]

        storage_state = client.get("/storage", headers=auth).json()
        assert storage_state["uploads"]["uploaded"] >= 1
        assert storage_state["s3"]["ok"] is None


def test_upload_failure_keeps_local_event_downloadable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    storage = FakeStorage(fail=True)
    monkeypatch.setattr("hub.api.Storage", lambda config: storage)
    monkeypatch.setattr("hub.recorder.record_clip", fake_clip)
    config, app = make_app(tmp_path, storage)

    with TestClient(app) as client:
        auth = {"Authorization": f"Bearer {TOKEN}"}
        response = client.post(
            "/events",
            headers=auth,
            json={"camera_id": "cam1", "kind": "person", "record_clip": True},
        )
        assert response.status_code == 201
        event = response.json()
        assert event["meta"]["upload"] == "queued"
        assert app.state.uploads.wait_idle(12)

        clip = client.get(f"/events/{event['id']}/clip", headers=auth)
        assert clip.status_code == 200
        assert clip.content

        state = client.get("/storage", headers=auth).json()
        assert state["uploads"]["failed"] >= 1
        assert "unreachable" in state["uploads"]["last_error"]
        # The event row was not lost and no S3 key was invented.
        assert state["events"] >= 1
        assert client.get(f"/events/{event['id']}", headers=auth).json()["s3_clip_key"] is None


def test_s3_check_is_explicit_and_health_never_calls_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    storage = FakeStorage()
    monkeypatch.setattr("hub.api.Storage", lambda config: storage)
    config, app = make_app(tmp_path, storage)

    with TestClient(app) as client:
        auth = {"Authorization": f"Bearer {TOKEN}"}
        assert client.get("/health").status_code == 200
        assert storage.checks == 0

        checked = client.post("/storage/s3-check", headers=auth)
        assert checked.status_code == 200
        assert checked.json()["ok"] is True
        assert storage.checks == 1
