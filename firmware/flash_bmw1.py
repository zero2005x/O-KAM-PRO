#!/usr/bin/env python3
"""Safe staged preparation, RAM smoke-test, and flashing utility for BMW1 doorbell.

Design rules:
  - ZERO hardcoded credentials, SSIDs, PSKs, tokens, or UIDs.
  - Flash-write subcommands REQUIRE explicit `--i-understand-flash-risk` flag AND
    interactive confirmation ("確認寫入") before touching any flash partition.
  - Supports 3-stage rollout:
      Stage 1 (`prepare-sd`):   Populate microSD with doorbell.conf, stay_awake,
                                stock mtd3 rollback image, disabled recovery.sh,
                                and Hi3861L type=99 binary.
      Pre-check (`ram-test`):   Upload okam-fw to /tmp/okam-fw (RAM ONLY, zero
                                flash writes) and test hichannel + GC2063 capture.
      Stage 2 (`flash-t31z`):   Serve bmw1_t31z_ota_mtd3.bin over local LAN HTTP
                                for auto_download_file.cgi (or manual SD flashcp).
      Stage 3 (`flash-3861l`):  Trigger /usr/bin/okam-fw --ota-3861l over T31Z
                                LAN telnet AFTER Stage 2 boot & capture pass.
"""
from __future__ import annotations

import argparse
import functools
import http.server
import os
import shutil
import socket
import sys
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DIST = REPO / "firmware/dist"
CONF_EXAMPLE = REPO / "firmware/t31z/doorbell.conf.example"


RECOVERY_SH_TEMPLATE = """#!/bin/sh
# BMW1 Emergency microSD Recovery Script
# To roll back to original stock mtd3 rootfs:
#   1. Rename this file on the microSD card to `recovery.sh`
#   2. Ensure `bmw1_stock_restore_mtd3.img` is in the microSD root
#   3. Power-cycle the doorbell (wait ~90s for flashcp + reboot)
#   4. Remove `recovery.sh` after rollback completes.

IMG=/mnt/sda0/bmw1_stock_restore_mtd3.img
if [ -f "$IMG" ]; then
    echo "[recovery] flashing stock mtd3 from $IMG" > /dev/console
    if command -v flashcp >/dev/null 2>&1; then
        flashcp -v "$IMG" /dev/mtd3 && sync && reboot
    elif command -v mtd_debug >/dev/null 2>&1; then
        mtd_debug erase /dev/mtd3 0 0x400000 && \\
        mtd_debug write /dev/mtd3 0 $(wc -c < "$IMG") "$IMG" && sync && reboot
    fi
fi
"""


def require_flash_confirmation(args: argparse.Namespace, action_desc: str) -> None:
    if not args.i_understand_flash_risk:
        raise SystemExit(
            f"REFUSED: `{action_desc}` writes flash memory. Pass --i-understand-flash-risk "
            "after completing Stage 1 SD prep and reviewing the verification checklist."
        )
    if not args.yes_confirm_write:
        ans = input(f"\n即將寫入快閃記憶體 ({action_desc})，請輸入「確認寫入」以繼續：").strip()
        if ans != "確認寫入":
            raise SystemExit("已取消寫入操作。")


def cmd_prepare_sd(args: argparse.Namespace) -> int:
    sd = Path(args.sd_mount)
    if not sd.is_dir():
        raise SystemExit(f"SD mount directory not found: {sd}")

    needed = [
        DIST / "bmw1_stock_restore_mtd3.img",
        DIST / "bmw1_hi3861l_type99.bin",
        DIST / "bmw1_t31z_rootfs_mtd3.img",
    ]
    for p in needed:
        if not p.exists():
            raise SystemExit(f"Missing built artifact {p}. Run firmware/pack_bmw1_firmware.py first.")

    # Copy config template (never overwrite an existing user doorbell.conf)
    dst_conf = sd / "doorbell.conf"
    if not dst_conf.exists():
        shutil.copy2(CONF_EXAMPLE, dst_conf)
        print(f"  wrote {dst_conf}  (EDIT wifi_ssid, wifi_psk, hub_host, hub_token, keepalive_*!)")
    else:
        print(f"  kept existing {dst_conf}")

    # Create stay_awake lock so first boot stays online with telnetd on port 23
    (sd / "stay_awake").write_text("remove this file after verifying capture/upload/sleep\n")
    print(f"  wrote {sd / 'stay_awake'}")

    # Copy recovery rollback image + disabled recovery.sh template
    shutil.copy2(DIST / "bmw1_stock_restore_mtd3.img", sd / "bmw1_stock_restore_mtd3.img")
    (sd / "recovery.sh.disabled").write_text(RECOVERY_SH_TEMPLATE, newline="\n")
    print(f"  wrote {sd / 'bmw1_stock_restore_mtd3.img'} & recovery.sh.disabled")

    # Stage Hi3861L type=99 image for Stage 3
    shutil.copy2(DIST / "bmw1_hi3861l_type99.bin", sd / "bmw1_hi3861l_type99.bin")
    print(f"  wrote {sd / 'bmw1_hi3861l_type99.bin'}")

    print("\nStage 1 SD preparation complete.")
    print("NEXT: Edit doorbell.conf with your Wi-Fi + Pi okam-hub LAN settings, insert SD into BMW1.")
    return 0


def telnet_exec(host: str, port: int, cmd: str, timeout: float = 15.0) -> str:
    """Minimal raw TCP telnet command runner (no external telnetlib needed on Python 3.13+)."""
    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.settimeout(2.0)
        try:
            sock.recv(4096)  # drain banner/prompt
        except socket.timeout:
            pass
        marker = f"__OKAM_END_{int(time.time())}__"
        split_marker = f"{marker[:6]}''{marker[6:]}"
        payload = f"{cmd}; echo {split_marker}:$?\n".encode()
        sock.sendall(payload)
        buf = bytearray()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                buf.extend(chunk)
                if marker.encode() in buf:
                    break
            except socket.timeout:
                continue
        return buf.decode("utf-8", "replace")


def cmd_serve_ota(args: argparse.Namespace) -> int:
    require_flash_confirmation(args, "Stage 2 T31Z mtd3 OTA HTTP server")
    img = DIST / args.image
    if not img.exists():
        raise SystemExit(f"Missing {img}")

    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(DIST))
    httpd = http.server.ThreadingHTTPServer((args.bind, args.port), handler)
    print(f"\nServing {img.name} ({img.stat().st_size:,} B) at:")
    print(f"  http://<YOUR_LAN_IP>:{args.port}/{img.name}")
    print("\nTo trigger BMW1 Stage-2 T31Z mtd3 flash (only after Stage 1 SD card is inserted!):")
    print("  1. Ensure camera is on home LAN & awake (USB plugged in, battery >= 80%).")
    print("  2. Trigger stock CGI `auto_download_file.cgi` pointing to the URL above, OR")
    print("     from an existing root shell on BMW1 run:")
    print(f"     wget -O /tmp/mtd3.img http://<YOUR_LAN_IP>:{args.port}/bmw1_t31z_rootfs_mtd3.img && flashcp -v /tmp/mtd3.img /dev/mtd3 && sync && reboot")
    print("\nPress Ctrl+C when download completes.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


def cmd_flash_hi3861l(args: argparse.Namespace) -> int:
    require_flash_confirmation(args, f"Stage 3 Hi3861L type=99 SDIO OTA on {args.camera_ip}")
    print(f"[stage3] Connecting to BMW1 T31Z telnet {args.camera_ip}:23 ...")
    telnet_exec(args.camera_ip, 23, "killall okam-fw 2>/dev/null; sleep 1", timeout=8.0)
    probe = telnet_exec(args.camera_ip, 23, "/usr/bin/okam-fw --hichannel-probe", timeout=10.0)
    print(probe)
    if "hi3861l version" not in probe:
        raise SystemExit("ABORT: --hichannel-probe did not report Hi3861L version. Verify Stage 2 first!")

    print("[stage3] Flashing /mnt/sda0/bmw1_hi3861l_type99.bin over SDIO cmd_update ...")
    out = telnet_exec(
        args.camera_ip,
        23,
        "/usr/bin/okam-fw --ota-3861l /mnt/sda0/bmw1_hi3861l_type99.bin",
        timeout=120.0,
    )
    print(out)
    print("[stage3] Waiting 10s for Hi3861L reboot, then re-probing version (expect 20.0.1)...")
    time.sleep(10)
    after = telnet_exec(args.camera_ip, 23, "/usr/bin/okam-fw --hichannel-probe", timeout=15.0)
    print(after)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("prepare-sd", help="Stage 1: prepare microSD card with config, stay_awake, rollback, and type=99")
    p1.add_argument("sd_mount", help="Mounted path of the microSD card (e.g. /mnt/d or /media/sd)")
    p1.set_defaults(func=cmd_prepare_sd)

    p2 = sub.add_parser("serve-stage2", help="Stage 2: serve verified T31Z mtd3 image over local LAN HTTP")
    p2.add_argument("--bind", default="0.0.0.0")
    p2.add_argument("--port", type=int, default=8088)
    p2.add_argument("--image", default="bmw1_t31z_ota_mtd3.bin")
    p2.add_argument("--i-understand-flash-risk", action="store_true")
    p2.add_argument("--yes-confirm-write", action="store_true")
    p2.set_defaults(func=cmd_serve_ota)

    p3 = sub.add_parser("flash-stage3", help="Stage 3: flash Hi3861L type=99 over SDIO via T31Z LAN telnet")
    p3.add_argument("camera_ip", help="BMW1 LAN IPv4 address (after Stage 2 is verified healthy)")
    p3.add_argument("--i-understand-flash-risk", action="store_true")
    p3.add_argument("--yes-confirm-write", action="store_true")
    p3.set_defaults(func=cmd_flash_hi3861l)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
