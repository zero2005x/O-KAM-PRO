"""Configuration loading for okam-hub.

The hub is deliberately config-file first: a single TOML file describes the
cameras and the S3 target, and environment variables override the secrets so a
systemd unit can keep them out of the file.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Camera:
    id: str
    rtsp_url: str = ""
    enabled: bool = True
    push_only: bool = False


@dataclass(frozen=True)
class Config:
    data_dir: Path
    api_token: str = ""
    cameras: tuple[Camera, ...] = ()
    s3_endpoint: str = ""
    s3_bucket: str = ""
    s3_access_key: str = ""
    s3_secret_key: str = ""
    s3_region: str = "us-east-1"
    s3_prefix: str = "okam"
    live_base_url: str = ""
    public_base_url: str = ""
    ffmpeg: str = "ffmpeg"
    ffprobe: str = "ffprobe"
    clip_seconds: int = 15
    segment_seconds: int = 60
    retention_days: int = 7
    debug: bool = False
    # --- M1: single-pull ingest, ring buffer, event clips, storage policy ----
    ingest: bool = False
    ring_segment_seconds: int = 2
    ring_seconds: int = 90
    pre_seconds: int = 5
    post_seconds: int = 10
    motion_enabled: bool = False
    motion_threshold: float = 6.0
    motion_cooldown: int = 30
    detect_interval: float = 2.0
    live_publish_base: str = ""
    quota_bytes: int = 0
    sweep_interval: int = 60
    max_clip_bytes: int = 64 * 1024 * 1024
    clip_reserve_bytes: int = 64 * 1024 * 1024
    min_free_bytes: int = 512 * 1024 * 1024
    ring_max_bytes: int = 256 * 1024 * 1024
    # --- M2: battery doorbell push ingest & LAN Hi3861L keepalive/wake -------
    keepalive_host: str = "0.0.0.0"
    keepalive_port: int = 0
    keepalive_token: str = ""

    @property
    def db_path(self) -> Path:
        return self.data_dir / "hub.sqlite3"

    @property
    def clips_dir(self) -> Path:
        return self.data_dir / "clips"

    @property
    def snapshots_dir(self) -> Path:
        return self.data_dir / "snapshots"

    @property
    def segments_dir(self) -> Path:
        return self.data_dir / "segments"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def ring_dir(self) -> Path:
        return self.data_dir / "ring"

    def publish_url(self, camera_id: str) -> str | None:
        if not self.live_publish_base:
            return None
        return f"{self.live_publish_base.rstrip('/')}/{camera_id}"

    def camera(self, camera_id: str) -> Camera | None:
        for camera in self.cameras:
            if camera.id == camera_id:
                return camera
        return None


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def load_config(path: str | Path) -> Config:
    path = Path(path).expanduser().resolve()
    with path.open("rb") as handle:
        raw = tomllib.load(handle)

    base = path.parent
    hub = raw.get("hub", {})
    data_dir = Path(hub.get("data_dir", "state")).expanduser()
    if not data_dir.is_absolute():
        data_dir = base / data_dir

    cameras = tuple(
        Camera(
            id=str(item["id"]),
            rtsp_url=str(item.get("rtsp_url", "")),
            enabled=bool(item.get("enabled", True)),
            push_only=bool(item.get("push_only", not item.get("rtsp_url"))),
        )
        for item in raw.get("cameras", [])
    )

    # A single-camera override is convenient for smoke tests and for the Pi,
    # where the RTSP URL and password live in the environment.
    rtsp_override = _env("OKAM_HUB_RTSP")
    if rtsp_override:
        cameras = (Camera(id=_env("OKAM_HUB_CAMERA_ID", "door"), rtsp_url=rtsp_override),)

    s3 = raw.get("s3", {})
    return Config(
        data_dir=data_dir,
        api_token=_env("OKAM_HUB_TOKEN", str(hub.get("api_token", ""))),
        cameras=cameras,
        s3_endpoint=_env("OKAM_HUB_S3_ENDPOINT", str(s3.get("endpoint", ""))),
        s3_bucket=_env("OKAM_HUB_S3_BUCKET", str(s3.get("bucket", ""))),
        s3_access_key=_env("OKAM_HUB_S3_ACCESS_KEY", str(s3.get("access_key", ""))),
        s3_secret_key=_env("OKAM_HUB_S3_SECRET_KEY", str(s3.get("secret_key", ""))),
        s3_region=_env("OKAM_HUB_S3_REGION", str(s3.get("region", "us-east-1"))),
        s3_prefix=_env("OKAM_HUB_S3_PREFIX", str(s3.get("prefix", "okam"))).strip("/"),
        live_base_url=_env("OKAM_HUB_LIVE_BASE", str(hub.get("live_base_url", ""))),
        public_base_url=_env("OKAM_HUB_PUBLIC_BASE", str(hub.get("public_base_url", ""))),
        ffmpeg=_env("OKAM_HUB_FFMPEG", str(hub.get("ffmpeg", "ffmpeg"))),
        ffprobe=_env("OKAM_HUB_FFPROBE", str(hub.get("ffprobe", "ffprobe"))),
        clip_seconds=int(_env("OKAM_HUB_CLIP_SECONDS", str(hub.get("clip_seconds", 15)))),
        segment_seconds=int(_env("OKAM_HUB_SEGMENT_SECONDS", str(hub.get("segment_seconds", 60)))),
        retention_days=int(_env("OKAM_HUB_RETENTION_DAYS", str(hub.get("retention_days", 7)))),
        debug=bool(hub.get("debug", False)),
        ingest=bool(hub.get("ingest", False)),
        ring_segment_seconds=int(_env("OKAM_HUB_RING_SEGMENT_SECONDS", str(hub.get("ring_segment_seconds", 2)))),
        ring_seconds=int(_env("OKAM_HUB_RING_SECONDS", str(hub.get("ring_seconds", 90)))),
        pre_seconds=int(_env("OKAM_HUB_PRE_SECONDS", str(hub.get("pre_seconds", 5)))),
        post_seconds=int(_env("OKAM_HUB_POST_SECONDS", str(hub.get("post_seconds", 10)))),
        motion_enabled=bool(hub.get("motion_enabled", False)),
        motion_threshold=float(_env("OKAM_HUB_MOTION_THRESHOLD", str(hub.get("motion_threshold", 6.0)))),
        motion_cooldown=int(_env("OKAM_HUB_MOTION_COOLDOWN", str(hub.get("motion_cooldown", 30)))),
        detect_interval=float(_env("OKAM_HUB_DETECT_INTERVAL", str(hub.get("detect_interval", 2.0)))),
        live_publish_base=_env("OKAM_HUB_PUBLISH", str(hub.get("live_publish_base", ""))),
        quota_bytes=_quota_bytes(hub, _env("OKAM_HUB_QUOTA_GB", "")),
        sweep_interval=int(_env("OKAM_HUB_SWEEP_INTERVAL", str(hub.get("sweep_interval", 60)))),
        max_clip_bytes=max(
            1, int(_env("OKAM_HUB_MAX_CLIP_BYTES", str(hub.get("max_clip_bytes", 64 * 1024 * 1024))))
        ),
        clip_reserve_bytes=max(
            1,
            int(
                _env(
                    "OKAM_HUB_CLIP_RESERVE_BYTES",
                    str(hub.get("clip_reserve_bytes", 64 * 1024 * 1024)),
                )
            ),
        ),
        min_free_bytes=max(
            0, int(_env("OKAM_HUB_MIN_FREE_BYTES", str(hub.get("min_free_bytes", 512 * 1024 * 1024))))
        ),
        ring_max_bytes=max(
            1, int(_env("OKAM_HUB_RING_MAX_BYTES", str(hub.get("ring_max_bytes", 256 * 1024 * 1024))))
        ),
        keepalive_host=_env("OKAM_HUB_KEEPALIVE_HOST", str(hub.get("keepalive_host", "0.0.0.0"))),
        keepalive_port=max(
            0, int(_env("OKAM_HUB_KEEPALIVE_PORT", str(hub.get("keepalive_port", 0))))
        ),
        keepalive_token=_env("OKAM_HUB_KEEPALIVE_TOKEN", str(hub.get("keepalive_token", ""))),
    )


def _quota_bytes(hub: dict, env: str) -> int:
    """Quota is configured in gigabytes but enforced in bytes."""
    if env:
        return max(0, int(float(env) * 1024**3))
    if "quota_gb" in hub:
        return max(0, int(float(hub["quota_gb"]) * 1024**3))
    return max(0, int(hub.get("quota_bytes", 0)))
