from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from hub.api import create_app
from hub.config import Camera, Config

TOKEN = "ui-token"


def make_client(tmp_path: Path) -> TestClient:
    config = Config(
        data_dir=tmp_path / "state",
        api_token=TOKEN,
        cameras=(Camera(id="cam1", rtsp_url="rtsp://127.0.0.1:1/x"),),
        live_base_url="http://hub.local:8889",
    )
    return TestClient(create_app(config))


def test_ui_redirects_to_login_without_cookie(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"].startswith("/ui/login")
    assert client.get("/ui/events", follow_redirects=False).status_code == 303


def test_login_rejects_wrong_token_and_accepts_right_one(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    assert client.get("/ui/login").status_code == 200

    bad = client.post(
        "/ui/login", data={"token": "nope", "next": "/"}, follow_redirects=False
    )
    assert bad.status_code == 401

    good = client.post(
        "/ui/login", data={"token": TOKEN, "next": "/"}, follow_redirects=False
    )
    assert good.status_code == 303
    assert "hub_ui" in good.headers.get("set-cookie", "")

    home = client.get("/")
    assert home.status_code == 200
    assert "即時影像" in home.text
    assert "儲存" in home.text
    # The WHEP endpoint of the configured camera is embedded in the page.
    assert "/cam1/whep" in home.text

    # Cookie also authorises media routes (a <video> tag cannot send headers).
    assert client.get("/events", follow_redirects=False).status_code == 200

    client.get("/ui/logout", follow_redirects=False)
    assert client.get("/", follow_redirects=False).status_code == 303


def test_token_query_sets_cookie_once(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    response = client.get(f"/?token={TOKEN}", follow_redirects=False)
    assert response.status_code == 303
    assert "hub_ui" in response.headers.get("set-cookie", "")
    assert client.get("/").status_code == 200


def test_storage_endpoint_requires_token(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    assert client.get("/storage").status_code == 401
    body = client.get("/storage", headers={"Authorization": f"Bearer {TOKEN}"}).json()
    assert body["state"] == "ok"
    assert body["retention_days"] == 7
    assert body["quota_bytes"] == 0
