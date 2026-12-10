from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from hub import recorder
from hub.api import create_app
from hub.config import Camera, Config

TOKEN = "test-token"


def make_config(tmp_path: Path, *, with_camera: bool = True) -> Config:
    cameras = (
        (Camera(id="cam1", rtsp_url="rtsp://127.0.0.1:1/nope"),) if with_camera else ()
    )
    return Config(data_dir=tmp_path / "state", api_token=TOKEN, cameras=cameras)


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(make_config(tmp_path)))


def auth() -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKEN}"}


def test_health_is_unauthenticated_and_reports_camera(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["auth_enabled"] is True
    assert body["cameras"][0]["id"] == "cam1"
    assert body["cameras"][0]["reachable"] is False
    assert "error" in body["cameras"][0]


def test_health_without_cameras(tmp_path: Path) -> None:
    client = TestClient(create_app(make_config(tmp_path, with_camera=False)))
    body = client.get("/health").json()
    assert body["cameras"] == []


def test_events_require_token(client: TestClient) -> None:
    assert client.get("/events").status_code == 401
    assert client.get("/events", headers={"Authorization": "Bearer wrong"}).status_code == 401


def test_event_lifecycle_without_media(client: TestClient) -> None:
    response = client.post(
        "/events",
        headers=auth(),
        json={"camera_id": "cam1", "kind": "person", "score": 0.91},
    )
    assert response.status_code == 201
    event = response.json()
    assert event["id"].startswith("evt_")
    assert event["kind"] == "person"
    assert event["clip_path"] is None
    assert event["meta"]["trigger"]["source"] == "api"
    assert "errors" not in event["meta"]

    listed = client.get("/events", headers=auth()).json()
    assert listed["count"] == 1
    assert listed["items"][0]["id"] == event["id"]

    assert client.get(f"/events/{event['id']}", headers=auth()).status_code == 200
    assert client.get(f"/events/{event['id']}/clip", headers=auth()).status_code == 404


def test_unknown_camera_is_404(client: TestClient) -> None:
    response = client.post(
        "/events",
        headers=auth(),
        json={"camera_id": "nope", "kind": "person"},
    )
    assert response.status_code == 404


def test_clip_is_served_from_disk(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_record(config, camera, out_path, seconds=None, timeout=None):
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(b"fake-mp4-bytes")
        return out_path

    monkeypatch.setattr(recorder, "record_clip", fake_record)
    response = client.post(
        "/events",
        headers=auth(),
        json={"camera_id": "cam1", "kind": "person", "record_clip": True, "upload": False},
    )
    assert response.status_code == 201
    event = response.json()
    assert event["clip_path"]

    clip = client.get(f"/events/{event['id']}/clip", headers=auth())
    assert clip.status_code == 200
    assert clip.content == b"fake-mp4-bytes"


def test_snapshot_is_served_from_disk(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_snapshot(config, camera, out_path, timeout=15.0):
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(b"fake-jpeg")
        return out_path

    monkeypatch.setattr(recorder, "snapshot", fake_snapshot)
    response = client.post(
        "/events",
        headers=auth(),
        json={"camera_id": "cam1", "kind": "person", "snapshot": True, "upload": False},
    )
    assert response.status_code == 201
    event = response.json()
    image = client.get(f"/events/{event['id']}/snapshot", headers=auth())
    assert image.status_code == 200
    assert image.content == b"fake-jpeg"


def test_clip_failure_keeps_event(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*args, **kwargs):
        raise recorder.RecorderError("camera offline")

    monkeypatch.setattr(recorder, "record_clip", boom)
    response = client.post(
        "/events",
        headers=auth(),
        json={"camera_id": "cam1", "kind": "person", "record_clip": True, "upload": False},
    )
    assert response.status_code == 201
    event = response.json()
    assert event["clip_path"] is None
    assert "clip: camera offline" in event["meta"]["errors"]


def test_segment_listing_and_name_validation(
    client: TestClient, tmp_path: Path
) -> None:
    directory = tmp_path / "state" / "segments" / "cam1"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "20261024-120000.mp4").write_bytes(b"segment")

    listed = client.get("/segments/cam1", headers=auth())
    assert listed.status_code == 200
    assert listed.json()["count"] == 1

    served = client.get("/segments/cam1/20261024-120000.mp4", headers=auth())
    assert served.status_code == 200
    assert served.content == b"segment"

    assert client.get("/segments/cam1/notmp4.txt", headers=auth()).status_code == 400
    assert client.get("/segments/cam1/..%2Fsecret.mp4", headers=auth()).status_code in (400, 404)
