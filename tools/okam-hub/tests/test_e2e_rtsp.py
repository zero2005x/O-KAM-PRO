"""End-to-end: real mediamtx + real ffmpeg + hub ingest/motion/clip/API/UI.

Run explicitly (it takes ~1 minute and starts local servers):

    OKAM_HUB_E2E=1 .venv/bin/python -m pytest -q tests/test_e2e_rtsp.py

Topology mirrors the deployment: one publisher plays the role of the camera,
the hub pulls it exactly once, writes the ring and republishes to mediamtx,
which is where the phone's WebRTC/HLS view comes from.
"""

from __future__ import annotations

import os
import shutil
import signal
import socket
import subprocess
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from hub import recorder
from hub.api import create_app
from hub.config import Camera, Config

ROOT = Path(__file__).resolve().parents[1]
MEDIAMTX = ROOT / ".cache" / "bin" / "mediamtx"
TOKEN = "e2e-token"

pytestmark = pytest.mark.skipif(
    os.environ.get("OKAM_HUB_E2E") != "1"
    or not MEDIAMTX.exists()
    or not shutil.which("ffmpeg"),
    reason="set OKAM_HUB_E2E=1 and provide .cache/bin/mediamtx + ffmpeg",
)

RTSP_PORT = 18554
HLS_PORT = 18888
WEBRTC_PORT = 18889


def port_open(port: int, host: str = "127.0.0.1", timeout: float = 0.3) -> bool:
    with socket.socket() as sock:
        sock.settimeout(timeout)
        return sock.connect_ex((host, port)) == 0


def wait_for(predicate, timeout: float, interval: float = 0.5, label: str = ""):
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(interval)
    raise AssertionError(f"timed out waiting for {label or predicate}")


def start(cmd: list[str], cwd: Path, log: Path) -> subprocess.Popen:
    handle = log.open("wb")
    return subprocess.Popen(
        cmd, cwd=str(cwd), stdout=handle, stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL, start_new_session=True,
    )


def stop(proc: subprocess.Popen | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    try:
        os.killpg(proc.pid, signal.SIGINT)
        proc.wait(timeout=8)
    except (ProcessLookupError, subprocess.TimeoutExpired):
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def test_hub_end_to_end_with_real_rtsp(tmp_path: Path) -> None:
    run = tmp_path / "run"
    run.mkdir()
    mtx_config = run / "mediamtx.yml"
    mtx_config.write_text(
        f"""logLevel: warn
rtspAddress: 127.0.0.1:{RTSP_PORT}
rtmpAddress: 127.0.0.1:11935
hlsAddress: 127.0.0.1:{HLS_PORT}
webrtcAddress: 127.0.0.1:{WEBRTC_PORT}
webrtcLocalUDPAddress: 127.0.0.1:18189
srtAddress: 127.0.0.1:18890
apiAddress: 127.0.0.1:19997
paths:
  source:
  cam1:
""",
        encoding="utf-8",
    )

    publisher_cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-re",
        "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=15",
        "-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency",
        "-g", "15", "-pix_fmt", "yuv420p", "-an",
        "-f", "rtsp", "-rtsp_transport", "tcp", f"rtsp://127.0.0.1:{RTSP_PORT}/source",
    ]

    mtx = pub = None
    try:
        mtx = start([str(MEDIAMTX), str(mtx_config)], run, run / "mediamtx.log")
        wait_for(lambda: port_open(RTSP_PORT), 15, label="mediamtx rtsp")
        pub = start(publisher_cmd, run, run / "publisher.log")
        time.sleep(2)

        config = Config(
            data_dir=run / "state",
            api_token=TOKEN,
            cameras=(
                Camera(id="cam1", rtsp_url=f"rtsp://127.0.0.1:{RTSP_PORT}/source"),
            ),
            ingest=True,
            live_publish_base=f"rtsp://127.0.0.1:{RTSP_PORT}",
            live_base_url=f"http://127.0.0.1:{WEBRTC_PORT}",
            ring_segment_seconds=2,
            ring_seconds=30,
            pre_seconds=2,
            post_seconds=3,
            motion_enabled=True,
            motion_threshold=3.0,
            motion_cooldown=10,
            detect_interval=1.0,
            sweep_interval=0,
            retention_days=7,
        )

        with TestClient(create_app(config)) as client:
            auth = {"Authorization": f"Bearer {TOKEN}"}

            segments = wait_for(
                lambda: len(list((config.ring_dir / "cam1").glob("*.mp4"))) >= 3,
                40,
                label="ring segments",
            )
            assert segments

            health = client.get("/health").json()
            assert health["ingest"]["cam1"]["running"] is True
            assert health["ingest"]["cam1"]["ring_live"] is True
            assert health["cameras"][0]["reachable"] is True
            assert health["ingest"]["cam1"]["publish"].endswith("/cam1")

            # The republished live path is what a phone plays.
            live = wait_for(
                lambda: _probe(config, client),
                20,
                label="republished live stream",
            )
            assert live["codec_name"] == "h264"
            assert live["width"] == 640 and live["height"] == 360

            # External event signal -> pre-roll clip from the ring.
            response = client.post(
                "/events",
                headers=auth,
                json={
                    "camera_id": "cam1",
                    "kind": "doorbell",
                    "score": 0.9,
                    "record_clip": True,
                    "clip_seconds": 4,
                    "snapshot": True,
                    "upload": False,
                },
            )
            assert response.status_code == 201, response.text
            event = response.json()
            assert event["clip_path"], event
            assert event["meta"]["clip_source"] == "ring", event["meta"]
            assert 3.0 <= event["meta"]["clip_actual_seconds"] <= 14.0
            coverage = event["meta"]["clip_coverage"]
            assert coverage["actual_pre_s"] is not None and coverage["actual_pre_s"] >= 1.0
            assert coverage["actual_post_s"] is not None and coverage["actual_post_s"] >= 3.0
            clip = Path(event["clip_path"])
            assert clip.exists() and clip.stat().st_size > 2000
            info = _probe_file(config, clip)
            assert 2.0 <= float(info["format"]["duration"]) <= 10.0
            assert Path(event["snapshot_path"]).exists()

            served = client.get(f"/events/{event['id']}/clip", headers=auth)
            assert served.status_code == 200
            assert served.headers["content-type"].startswith("video/mp4")
            download = client.get(
                f"/events/{event['id']}/clip?download=1", headers=auth
            )
            assert "attachment" in download.headers.get("content-disposition", "")

            # Phone UI: cookie login, event page, thumbnail.
            login = client.post(
                "/ui/login", data={"token": TOKEN, "next": "/"},
                follow_redirects=False,
            )
            assert login.status_code == 303
            page = client.get(f"/ui/event/{event['id']}")
            assert page.status_code == 200
            assert "<video" in page.text
            thumb = client.get(f"/events/{event['id']}/snapshot")
            assert thumb.status_code == 200

            # Generic motion triggers its own event (no camera event channel).
            motion = wait_for(
                lambda: client.get(
                    "/events?kind=motion", headers=auth
                ).json()["items"],
                45,
                label="motion-triggered event",
            )
            assert motion[0]["clip_path"], motion[0]

            # Camera/network loss: mediamtx dies, ingest must keep retrying.
            before = health["ingest"]["cam1"]["restarts"] + health["ingest"]["cam1"]["reconnects"]
            stop(mtx)
            mtx = None
            wait_for(
                lambda: client.get("/health").json()["ingest"]["cam1"]["running"] is False,
                40,
                label="ingest detects loss",
            )
            mtx = start([str(MEDIAMTX), str(mtx_config)], run, run / "mediamtx2.log")
            wait_for(lambda: port_open(RTSP_PORT), 20, label="mediamtx back")
            pub = start(publisher_cmd, run, run / "publisher2.log")
            wait_for(
                lambda: _ingest_counters(client)["restarts"] > before,
                40,
                label="ingest restart after outage",
            )
            resumed = wait_for(
                lambda: client.get("/health").json()["ingest"]["cam1"]["running"] is True,
                40,
                label="ingest resumed",
            )
            assert resumed
    finally:
        stop(pub)
        stop(mtx)


def _probe(config: Config, client: TestClient) -> dict:
    try:
        return recorder.probe(config, config.cameras[0], timeout=5.0)
    except recorder.RecorderError:
        return {}


def _probe_file(config: Config, path: Path) -> dict:
    from hub import clips

    return clips.probe_media(config, path)


def _ingest_counters(client: TestClient) -> dict:
    return client.get("/health").json()["ingest"]["cam1"]
