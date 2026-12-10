"""Command line entry point: serve, probe, record, ingest, sweep."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import recorder, retention
from .api import create_app
from .config import load_config
from .db import Database
from .ring import IngestManager


def _camera(config, camera_id: str | None):
    if camera_id:
        camera = config.camera(camera_id)
        if camera is None:
            raise SystemExit(f"unknown camera: {camera_id}")
        return camera
    if not config.cameras:
        raise SystemExit("no cameras configured")
    return config.cameras[0]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="okam-hub")
    sub = parser.add_subparsers(dest="command", required=True)

    serve = sub.add_parser("serve", help="run the HTTP API")
    serve.add_argument("--config", required=True)
    serve.add_argument("--host", default="0.0.0.0")
    serve.add_argument("--port", type=int, default=8088)

    probe = sub.add_parser("probe", help="probe one camera and print JSON")
    probe.add_argument("--config", required=True)
    probe.add_argument("--camera")
    probe.add_argument("--timeout", type=float, default=6.0)

    record = sub.add_parser("record", help="record one clip and exit")
    record.add_argument("--config", required=True)
    record.add_argument("--camera")
    record.add_argument("--seconds", type=int, default=10)
    record.add_argument("--out", required=True)

    ingest = sub.add_parser("ingest", help="run the ring/live ingest supervisor")
    ingest.add_argument("--config", required=True)

    sweep = sub.add_parser("sweep", help="run retention/cleanup once and print JSON")
    sweep.add_argument("--config", required=True)

    capacity = sub.add_parser("capacity", help="size the seven-day retention target")
    capacity.add_argument("--media", nargs="*", default=[], help="measured clips to average")
    capacity.add_argument("--bitrate-kbps", type=float, default=None)
    capacity.add_argument("--clip-seconds", type=float, default=18.0,
                        help="actual clip length incl. ring segment rounding (contract 15 s)")
    capacity.add_argument("--events-per-day", type=float, default=37.0)
    capacity.add_argument("--retention-days", type=int, default=7)
    capacity.add_argument("--quota-gb", type=float, default=None)
    capacity.add_argument("--stress", action="store_true")

    args = parser.parse_args(argv)
    if args.command == "capacity":
        from .config import Config as _Config

        config = load_config(args.config) if getattr(args, "config", None) else _Config(data_dir=Path("."))
    else:
        config = load_config(args.config)

    if args.command == "serve":
        import uvicorn

        app = create_app(config)
        uvicorn.run(app, host=args.host, port=args.port, log_level="info")
        return 0

    if args.command == "capacity":
        from . import capacity as capacity_mod

        measurement = None
        bitrate = args.bitrate_kbps
        if args.media:
            measurement = capacity_mod.measure_media(
                config.ffprobe, [Path(item).expanduser() for item in args.media]
            )
            bitrate = measurement["mean_bitrate_kbps"]
        if bitrate is None:
            raise SystemExit("give --media or --bitrate-kbps")
        estimate = capacity_mod.estimate(
            bitrate_kbps=bitrate,
            clip_seconds=args.clip_seconds,
            events_per_day=args.events_per_day,
            retention_days=args.retention_days,
        )
        payload = {"measurement": measurement, "estimate": estimate}
        if args.quota_gb:
            quota_bytes = int(args.quota_gb * 1024**3)
            payload["boundary"] = capacity_mod.boundary(
                quota_bytes=quota_bytes,
                bitrate_kbps=bitrate,
                clip_seconds=args.clip_seconds,
                retention_days=args.retention_days,
            )
            if args.stress:
                payload["stress"] = capacity_mod.stress_table(
                    quota_bytes, retention_days=args.retention_days
                )
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    if args.command == "sweep":
        db = Database(config.db_path)
        db.init()
        print(json.dumps(retention.sweep(config, db), ensure_ascii=False, indent=2))
        return 0

    if args.command == "ingest":
        manager = IngestManager(config)
        manager.start_all()
        print(json.dumps(manager.status(), ensure_ascii=False), flush=True)
        try:
            while True:
                import time

                time.sleep(5)
        except KeyboardInterrupt:
            manager.stop_all()
            return 0

    if args.command == "probe":
        camera = _camera(config, args.camera)
        try:
            stream = recorder.probe(config, camera, timeout=args.timeout)
        except recorder.RecorderError as exc:
            print(json.dumps({"ok": False, "camera": camera.id, "error": str(exc)}, ensure_ascii=False))
            return 2
        print(json.dumps({"ok": True, "camera": camera.id, "stream": stream}, ensure_ascii=False))
        return 0

    if args.command == "record":
        camera = _camera(config, args.camera)
        out = Path(args.out).expanduser()
        try:
            path = recorder.record_clip(config, camera, out, args.seconds)
        except recorder.RecorderError as exc:
            print(json.dumps({"ok": False, "camera": camera.id, "error": str(exc)}, ensure_ascii=False))
            return 2
        print(json.dumps({"ok": True, "camera": camera.id, "path": str(path), "bytes": path.stat().st_size}))
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
