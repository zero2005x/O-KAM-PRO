#!/usr/bin/env python3
"""Live P2P probe for the O-KAM Pro doorbell — pulls files via download.cgi.

Uses the pure-Python CS2 client from the okam-ha-native reference bridge.
Credentials come from research/analysis/.okam_test_creds.json (gitignored);
nothing secret is printed. Outputs land in research/firmware/live/.

Usage:
  python3 live_probe.py cgi "get_log.cgi?"
  python3 live_probe.py download /addfs/lib/libjzdl.so out_jzdl.bin
"""
import asyncio
import json
import os
import struct
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
BRIDGE = os.path.join(HERE, "..", "reference", "okam-ha-native", "src")
sys.path.insert(0, BRIDGE)

# Shared tool helpers (tools/lib): they resolve the vendor SDK wake constants
# without this file hardcoding them, reading the same file the Android build
# does. See tools/lib/wake_credentials.py.
TOOLS_LIB = os.path.join(REPO, "tools")
if TOOLS_LIB not in sys.path:
    sys.path.insert(0, TOOLS_LIB)

from lib.wake_credentials import lazy_wake_credentials  # noqa: E402
from okam_native.cs2 import (  # noqa: E402
    CS2Session,
    CS2Timeout,
    authenticate_camera,
    make_cgi_request,
    read_command,
    write_command,
)
from okam_native.p2p import get_service_parameter, resolve_client_id  # noqa: E402
from okam_native.wakeup import wake_camera  # noqa: E402

CREDS = os.path.join(HERE, "..", "analysis", ".okam_test_creds.json")
OUTDIR = os.path.join(HERE, "live")

# Resolved on first use rather than at import, so a missing configuration does
# not turn a syntax check or `--help` into an import error.
WAKE_CREDENTIALS = lazy_wake_credentials()


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def load_creds() -> tuple[str, str]:
    with open(CREDS) as fh:
        creds = json.load(fh)
    return creds["uid"], creds["pwd"]


def wake_device(did: str) -> None:
    result = asyncio.run(wake_camera(did, WAKE_CREDENTIALS, timeout=12.0))
    log(f"wake: requested={result.requested} states={result.states} "
        f"servers={result.responsive_servers}")


def open_session(virtual_uid: str, device_password: str):
    log("resolving transport id…")
    transport_uid = resolve_client_id(virtual_uid)
    log("fetching service parameter…")
    service = get_service_parameter(transport_uid)
    # The camera keeps offering direct readiness (F1 42); accept the direct
    # session. Direct sessions carry commands/CGI fine — media streaming is
    # not needed for file download.
    session = CS2Session(transport_uid, service, prefer_relay=False)
    last_error: Exception | None = None
    for attempt in range(1, 5):
        log(f"connecting (CS2 UDP) attempt {attempt}/4…")
        try:
            session.connect(timeout=55.0)
            log(f"connected via {session.connect_path}")
            return session
        except Exception as error:  # noqa: BLE001
            last_error = error
            log(f"connect attempt {attempt} failed: {error}")
            log(f"connect counters: {dict(sorted(session.counters.items()))}")
            session.close()
            session = CS2Session(transport_uid, service, prefer_relay=False)
            time.sleep(20)
    raise RuntimeError(f"P2P session never established: {last_error}")


def probe_download(path: str, out_name: str, max_seconds: float = 60.0) -> None:
    virtual_uid, device_password = load_creds()
    wake_device(virtual_uid)
    session = open_session(virtual_uid, device_password)
    login = authenticate_camera(session, device_password)
    log(f"authenticated (candidate={login.candidate}, result={login.result})")
    user, password = login.user, login.password

    cgi = f"download.cgi?path={path}&offset=0&"
    write_command(session, make_cgi_request(cgi, user, password))
    log(f"sent: {cgi}")

    command, payload = read_command(session, timeout=10.0)
    log(f"ch0 ack: command 0x{command:04x} payload={payload!r}")

    # The camera streams the file with 0x20-byte packet headers:
    #   0x55BB55BB = start packet (total chunks + filename)
    #   0x55AA55AA = data packet (chunk index + chunk length + payload)
    # Probe every P2P channel for the stream magic, then drain it.
    file_bytes = bytearray()
    deadline = time.monotonic() + max_seconds
    stream_channel: int | None = None
    header = b""
    while time.monotonic() < deadline and stream_channel is None:
        for channel in range(8):
            try:
                probe = session.read_exact(channel, 4, timeout=0.5)
                if probe[:2] in (b"\xbb\x55", b"\xaa\x55"):
                    log(f"stream magic on channel {channel}: {probe.hex(' ')}")
                    stream_channel = channel
                    header = probe
                    break
            except CS2Timeout:
                continue
    if stream_channel is None:
        log("no download stream appeared on any channel")
        session.close()
        return
    while time.monotonic() < deadline:
        remaining = deadline - time.monotonic()
        try:
            if len(header) < 0x20:
                header += session.read_exact(
                    stream_channel, 0x20 - len(header), timeout=min(3.0, remaining)
                )
                if len(header) < 0x20:
                    continue
            magic, total_chunks = struct.unpack("<II", header[:8])
            _auth = struct.unpack("<I", header[8:12])[0]
            chunk_index, field_len = struct.unpack("<II", header[12:20])
            if magic == 0x55BB55BB:
                name = session.read_exact(
                    stream_channel, field_len, timeout=min(3.0, remaining)
                )
                log(
                    f"ch{stream_channel} start: total_chunks={total_chunks} "
                    f"auth={_auth} name={name[:60]!r}"
                )
                header = b""
                continue
            if magic == 0x55AA55AA:
                data = session.read_exact(
                    stream_channel, field_len, timeout=min(3.0, remaining)
                )
                file_bytes += data
                if chunk_index == 0 or chunk_index % 20 == 0:
                    log(
                        f"ch{stream_channel} chunk {chunk_index}/{total_chunks} "
                        f"len={field_len} accum={len(file_bytes)}"
                    )
                if total_chunks and chunk_index + 1 >= total_chunks:
                    log(f"download complete: {len(file_bytes)} bytes")
                    break
                header = b""
                continue
            log(f"unexpected magic {magic:#x} — resync one byte")
            header = header[1:]
        except CS2Timeout:
            continue
        except Exception as error:  # noqa: BLE001
            log(f"read loop: {error.__class__.__name__}: {error}")
            break
    log(f"done: file_bytes={len(file_bytes)}")
    if file_bytes:
        os.makedirs(OUTDIR, exist_ok=True)
        dest = os.path.join(OUTDIR, out_name)
        with open(dest, "wb") as fh:
            fh.write(file_bytes)
        log(f"saved {len(file_bytes)} bytes -> {dest}")
        log(f"head hex: {file_bytes[:32].hex(' ')}")
    session.close()


def probe_cgi(cgi: str, max_seconds: float = 20.0) -> None:
    virtual_uid, device_password = load_creds()
    wake_device(virtual_uid)
    session = open_session(virtual_uid, device_password)
    login = authenticate_camera(session, device_password)
    log(f"authenticated (candidate={login.candidate}, result={login.result})")
    write_command(session, make_cgi_request(cgi, login.user, login.password))
    log(f"sent: {cgi}")
    deadline = time.monotonic() + max_seconds
    collected = bytearray()
    while time.monotonic() < deadline:
        try:
            command, payload = read_command(
                session, timeout=min(1.5, deadline - time.monotonic())
            )
        except Exception as error:  # noqa: BLE001
            log(f"read: {error.__class__.__name__}: {error}")
            break
        collected += payload
        log(f"command 0x{command:04x} len={len(payload)}")
        if command not in (0x6001,):
            break
    text = collected.decode("latin1", "replace")
    log(f"total text {len(text)} chars:")
    for line in text.splitlines()[:40]:
        print("   | " + line[:160])
    session.close()


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "cgi":
        probe_cgi(sys.argv[2])
    elif mode == "download":
        probe_download(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "out.bin")
    else:
        print("usage: live_probe.py cgi <cgi> | live_probe.py download <path> [out]")
        sys.exit(2)
