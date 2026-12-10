"""LAN-only TCP keepalive and remote wakeup server for the Hi3861L Wi-Fi MCU.

When the BMW1 doorbell's main T31Z Linux SoC is powered off in deep sleep, its
rewritten Hi3861L Wi-Fi coprocessor holds a single lightweight TCP socket open
to the home Raspberry Pi (never to any external cloud).

Line protocol (UTF-8 ASCII, max 256 bytes per line, ``\\n`` terminated):

  MCU -> Pi:  ``HI <camera_id> <battery_mv> <charging> <token>\\n``
  Pi  -> MCU: ``OK <unix_ts>\\n`` (or ``ERR auth\\n`` and close)

  MCU -> Pi:  ``PING [battery_mv] [charging]\\n``
  Pi  -> MCU: ``PONG <unix_ts>\\n``  (or ``WAKE <reason>\\n`` if a wake is queued)

  Pi  -> MCU (unsolicited at any time): ``WAKE <reason>\\n``
  MCU -> Pi (optional ack):             ``WAKING\\n``
"""

from __future__ import annotations

import secrets
import socket
import threading
import time
from dataclasses import dataclass, field
from typing import Any


MAX_LINE_BYTES = 256
SOCKET_READ_TIMEOUT = 1.0


@dataclass
class DeviceLink:
    camera_id: str
    sock: socket.socket
    peer: str
    connected_at: float
    last_seen: float
    battery_mv: int = 0
    charging: int = 0
    wakes_sent: int = 0
    lock: threading.Lock = field(default_factory=threading.Lock)


class KeepaliveServer:
    def __init__(self, *, host: str = "0.0.0.0", port: int = 0, token: str = ""):
        self.host = host
        self.port = port
        self.token = token
        self._srv: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._devices: dict[str, DeviceLink] = {}
        self._pending_wakes: dict[str, str] = {}
        self.bound_port: int = 0

    @property
    def enabled(self) -> bool:
        return self.port > 0 or self.bound_port > 0

    def start(self) -> "KeepaliveServer":
        if self.port <= 0:
            return self
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((self.host, self.port))
        srv.listen(16)
        srv.settimeout(0.5)
        self._srv = srv
        self.bound_port = int(srv.getsockname()[1])
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._accept_loop, name="hub-keepalive", daemon=True
        )
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        if self._srv is not None:
            try:
                self._srv.close()
            except OSError:
                pass
            self._srv = None
        with self._lock:
            links = list(self._devices.values())
            self._devices.clear()
        for link in links:
            try:
                link.sock.close()
            except OSError:
                pass
        if self._thread is not None:
            self._thread.join(timeout=3)
            self._thread = None

    def _accept_loop(self) -> None:
        assert self._srv is not None
        while not self._stop.is_set():
            try:
                conn, addr = self._srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            peer = f"{addr[0]}:{addr[1]}"
            t = threading.Thread(
                target=self._handle_client,
                args=(conn, peer),
                name=f"hub-ka-{addr[0]}",
                daemon=True,
            )
            t.start()

    def _send_line(self, sock: socket.socket, line: str) -> bool:
        try:
            sock.sendall((line.rstrip("\r\n") + "\n").encode("ascii"))
            return True
        except OSError:
            return False

    def _handle_client(self, conn: socket.socket, peer: str) -> None:
        conn.settimeout(SOCKET_READ_TIMEOUT)
        buf = bytearray()
        link: DeviceLink | None = None
        try:
            while not self._stop.is_set():
                try:
                    chunk = conn.recv(256)
                except socket.timeout:
                    continue
                except OSError:
                    break
                if not chunk:
                    break
                buf.extend(chunk)
                if len(buf) > MAX_LINE_BYTES * 4:
                    break
                while b"\n" in buf:
                    idx = buf.index(b"\n")
                    raw = bytes(buf[:idx]).strip()
                    del buf[: idx + 1]
                    if not raw:
                        continue
                    line = raw.decode("ascii", "replace")
                    if link is None:
                        link = self._handle_hello(conn, peer, line)
                        if link is None:
                            return
                    else:
                        self._handle_msg(link, line)
        finally:
            if link is not None:
                with self._lock:
                    if self._devices.get(link.camera_id) is link:
                        self._devices.pop(link.camera_id, None)
            try:
                conn.close()
            except OSError:
                pass

    def _handle_hello(self, conn: socket.socket, peer: str, line: str) -> DeviceLink | None:
        parts = line.split()
        if len(parts) < 2 or parts[0] != "HI":
            self._send_line(conn, "ERR protocol")
            return None
        camera_id = parts[1][:64]
        battery_mv = int(parts[2]) if len(parts) >= 3 and parts[2].isdigit() else 0
        charging = int(parts[3]) if len(parts) >= 4 and parts[3].isdigit() else 0
        provided_token = parts[4] if len(parts) >= 5 else ""
        if self.token and not secrets.compare_digest(provided_token, self.token):
            self._send_line(conn, "ERR auth")
            return None
        now = time.time()
        link = DeviceLink(
            camera_id=camera_id,
            sock=conn,
            peer=peer,
            connected_at=now,
            last_seen=now,
            battery_mv=battery_mv,
            charging=charging,
        )
        with self._lock:
            old = self._devices.get(camera_id)
            self._devices[camera_id] = link
            pending = self._pending_wakes.pop(camera_id, None)
        if old is not None and old.sock is not conn:
            try:
                old.sock.close()
            except OSError:
                pass
        if not self._send_line(conn, f"OK {int(now)}"):
            return None
        if pending:
            with link.lock:
                if self._send_line(conn, f"WAKE {pending}"):
                    link.wakes_sent += 1
        return link

    def _handle_msg(self, link: DeviceLink, line: str) -> None:
        parts = line.split()
        if not parts:
            return
        cmd = parts[0].upper()
        now = time.time()
        link.last_seen = now
        if cmd == "PING":
            if len(parts) >= 2 and parts[1].isdigit():
                link.battery_mv = int(parts[1])
            if len(parts) >= 3 and parts[2].isdigit():
                link.charging = int(parts[2])
            with self._lock:
                pending = self._pending_wakes.pop(link.camera_id, None)
            with link.lock:
                if pending:
                    if self._send_line(link.sock, f"WAKE {pending}"):
                        link.wakes_sent += 1
                else:
                    self._send_line(link.sock, f"PONG {int(now)}")
        elif cmd == "WAKING":
            pass

    def wake(self, camera_id: str, reason: str = "manual") -> dict[str, Any]:
        safe_reason = "".join(c for c in reason if c.isalnum() or c in "_-")[:32] or "manual"
        with self._lock:
            link = self._devices.get(camera_id)
        if link is None:
            with self._lock:
                self._pending_wakes[camera_id] = safe_reason
            return {
                "camera_id": camera_id,
                "connected": False,
                "sent": False,
                "queued": True,
                "reason": safe_reason,
            }
        with link.lock:
            ok = self._send_line(link.sock, f"WAKE {safe_reason}")
            if ok:
                link.wakes_sent += 1
        if not ok:
            with self._lock:
                self._pending_wakes[camera_id] = safe_reason
        return {
            "camera_id": camera_id,
            "connected": ok,
            "sent": ok,
            "queued": not ok,
            "reason": safe_reason,
        }

    def status(self, camera_id: str | None = None) -> dict[str, Any]:
        now = time.time()
        with self._lock:
            if camera_id is not None:
                link = self._devices.get(camera_id)
                if link is None:
                    return {
                        "camera_id": camera_id,
                        "connected": False,
                        "pending_wake": self._pending_wakes.get(camera_id),
                    }
                return {
                    "camera_id": camera_id,
                    "connected": True,
                    "peer": link.peer,
                    "battery_mv": link.battery_mv,
                    "charging": bool(link.charging),
                    "age_s": round(max(0.0, now - link.last_seen), 1),
                    "wakes_sent": link.wakes_sent,
                }
            devices = {
                cid: {
                    "connected": True,
                    "peer": link.peer,
                    "battery_mv": link.battery_mv,
                    "charging": bool(link.charging),
                    "age_s": round(max(0.0, now - link.last_seen), 1),
                    "wakes_sent": link.wakes_sent,
                }
                for cid, link in self._devices.items()
            }
        return {
            "enabled": self.enabled,
            "port": self.bound_port or self.port,
            "devices": devices,
        }
