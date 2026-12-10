"""S3-compatible object storage.

The hub talks to any S3 endpoint (MinIO, Cloudflare R2, Backblaze B2) through
boto3. When no bucket is configured the hub still works locally: uploads are
skipped and the API serves files from disk.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from .config import Config


_CONTENT_TYPES = {
    ".mp4": "video/mp4",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".json": "application/json",
}


class Storage:
    def __init__(self, config: Config):
        self.config = config
        self.enabled = bool(config.s3_bucket)
        self._client: Any = None
        if self.enabled:
            try:
                import boto3
            except ImportError as exc:  # pragma: no cover - install-time problem
                raise RuntimeError("boto3 is required when s3.bucket is set") from exc
            # Short timeouts and a single attempt: a slow or unreachable S3
            # must never hold an event or a health request hostage. Retries are
            # done by the upload queue, not inside the request path.
            from botocore.config import Config as BotoConfig

            self._client = boto3.client(
                "s3",
                endpoint_url=config.s3_endpoint or None,
                aws_access_key_id=config.s3_access_key or None,
                aws_secret_access_key=config.s3_secret_key or None,
                region_name=config.s3_region,
                config=BotoConfig(
                    connect_timeout=3,
                    read_timeout=5,
                    retries={"max_attempts": 1},
                ),
            )
        self.last_ok: bool | None = None
        self.last_error: str = ""
        self.last_check: float | None = None
        self.last_upload: float | None = None

    def key(self, *, camera_id: str, event_id: str, suffix: str) -> str:
        prefix = f"{self.config.s3_prefix}/" if self.config.s3_prefix else ""
        return f"{prefix}{camera_id}/{event_id}{suffix}"

    def upload(self, path: Path, key: str) -> str:
        if not self.enabled:
            raise RuntimeError("storage is not configured")
        content_type = _CONTENT_TYPES.get(path.suffix.lower(), "application/octet-stream")
        self._client.upload_file(
            str(path),
            self.config.s3_bucket,
            key,
            ExtraArgs={"ContentType": content_type},
        )
        self.last_ok = True
        self.last_error = ""
        self.last_upload = time.time()
        return key

    def presign(self, key: str, expires: int = 3600) -> str:
        return self._client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.config.s3_bucket, "Key": key},
            ExpiresIn=expires,
        )

    def health(self) -> dict[str, Any]:
        """Cached state only -- never touches the network.

        ``/health`` is unauthenticated and used on the LAN while the uplink is
        down; a synchronous head_bucket there turned one slow object store into
        a hung camera UI.
        """
        if not self.enabled:
            return {"enabled": False, "ok": None, "detail": "s3.bucket is empty"}
        return {
            "enabled": True,
            "ok": self.last_ok,
            "bucket": self.config.s3_bucket,
            "last_error": self.last_error,
            "last_check": self.last_check,
            "last_upload": self.last_upload,
            "detail": "cached; POST /storage/s3-check to probe",
        }

    def check(self) -> dict[str, Any]:
        """Explicit probe with the short boto timeouts (max ~8 s)."""
        if not self.enabled:
            return {"enabled": False, "ok": None, "detail": "s3.bucket is empty"}
        try:
            self._client.head_bucket(Bucket=self.config.s3_bucket)
            self.last_ok = True
            self.last_error = ""
        except Exception as exc:  # noqa: BLE001 - health must not raise
            self.last_ok = False
            self.last_error = f"{type(exc).__name__}: {exc}"
        self.last_check = time.time()
        return {
            "enabled": True,
            "ok": self.last_ok,
            "bucket": self.config.s3_bucket,
            "last_error": self.last_error,
            "last_check": self.last_check,
        }
