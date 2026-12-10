#!/usr/bin/env python3
"""
frida_okam_intercept.py — intercept the OFFICIAL O-KAM Pro app.

Attaches Frida to `com.okampro.oksmart` and captures, in plaintext, two planes
that are otherwise unreadable on the wire:

  B) SD-video / P2P plane  -> hooks in libOKSMARTPPCS.so (via agents/p2p.js):
       * every CGI the app sends (the exact SD-clip download command sequence)
       * the decrypted inbound media/command bytes (rip the clip the app pulls)

  A) Cloud-photo / HTTPS plane -> BoringSSL hooks in libflutter.so (agents/tls.js):
       * full request head (request line + headers) -> the Eye4 token/Authorization
       * response bodies -> carved JPEGs + JSON URL bodies (the full-res `cloudurl`)

This is a research/interception harness for the user's OWN camera, account, and
rooted device. Findings feed the clean-room client in ../android-project.

Usage (from the repo root, with a Python venv that has frida-tools installed and
frida-server running as root on the phone):

    python tools/frida_okam_intercept.py                 # attach (default)
    python tools/frida_okam_intercept.py --spawn         # launch under Frida
    python tools/frida_okam_intercept.py --device <id>   # pick a specific adb device

Then, in the official app, perform the action you want to capture (open a person
event and Save the photo / open an SD clip and Download it). Press Enter here to
stop; artifacts land under research/analysis/intercept/session_<timestamp>/.
"""

import argparse
import datetime as _dt
import gzip
import json
import os
import re
import sys
import time

try:
    import frida
except ImportError:
    sys.exit("frida not installed. In your venv run:  pip install frida-tools\n"
             "(use a Python 3.12 venv; 3.14 wheels may not exist yet)")

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AGENTS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agents")
DEFAULT_OUT = os.path.join(REPO_ROOT, "research", "analysis", "intercept")

# 32-byte media frame header from PROTOCOL.md §7:
#   offset 0 : magic 0x55 0xAA 0x15 0xA8  (LE u32 = 0xA815AA55)
#   offset 4 : frame type (0x10/0x11 = H.265, else H.264)
#   offset 16: payload length (LE u32)
FRAME_MAGIC = b"\x55\xAA\x15\xA8"
FRAME_HEADER_LEN = 32


def _le32(b, off):
    return b[off] | (b[off + 1] << 8) | (b[off + 2] << 16) | (b[off + 3] << 24)


class MediaAssembler:
    """Scans a growing byte stream for O-KAM media frames and writes the raw
    Annex-B payloads to one elementary-stream file. Also keeps the untouched
    inbound bytes so nothing is lost if the framing assumption is wrong."""

    def __init__(self, out_dir):
        self.out_dir = out_dir
        self.buf = bytearray()
        self.codec = None          # 'h264' | 'h265'
        self.vfile = None
        self.frames = 0
        self.raw = open(os.path.join(out_dir, "inbound_raw.bin"), "ab")

    def _ensure_vfile(self, frame_type):
        if self.vfile is not None:
            return
        self.codec = "h265" if frame_type in (0x10, 0x11) else "h264"
        self.vfile = open(os.path.join(self.out_dir, "video." + self.codec), "ab")

    def feed(self, data):
        self.raw.write(data)
        self.buf += data
        while True:
            i = self.buf.find(FRAME_MAGIC)
            if i < 0:
                # keep only a small tail that might hold a split magic
                if len(self.buf) > 4:
                    del self.buf[:-3]
                return
            if i > 0:
                del self.buf[:i]          # drop non-frame bytes before the magic
            if len(self.buf) < FRAME_HEADER_LEN:
                return                    # need the full header
            frame_type = self.buf[4]
            plen = _le32(self.buf, 16)
            if plen <= 0 or plen > (16 << 20):
                # implausible length -> treat this magic as noise, skip 4 bytes
                del self.buf[:4]
                continue
            total = FRAME_HEADER_LEN + plen
            if len(self.buf) < total:
                return                    # wait for the rest of the payload
            payload = bytes(self.buf[FRAME_HEADER_LEN:total])
            self._ensure_vfile(frame_type)
            self.vfile.write(payload)
            self.vfile.flush()
            self.frames += 1
            del self.buf[:total]

    def close(self):
        for f in (self.raw, self.vfile):
            try:
                if f:
                    f.close()
            except Exception:
                pass


class TlsReassembler:
    """Per-SSL* plaintext reassembly.

    Two goals on the A (cloud HTTPS) plane:
      * capture the FULL request head (headers carry the Eye4 token/Authorization)
      * capture JSON response bodies (they carry the full-res `cloudurl`) in
        addition to carving JPEG photos out of image responses.

    Buffers per SSL* and parses content-length framed messages; falls back to
    raw JPEG scanning when framing is absent (chunked/close-delimited)."""

    JPEG_SOI = b"\xFF\xD8\xFF"
    JPEG_EOI = b"\xFF\xD9"

    def __init__(self, out_dir, log):
        self.out_dir = out_dir
        self.photos_dir = os.path.join(out_dir, "photos")
        os.makedirs(self.photos_dir, exist_ok=True)
        self.req = {}                     # ssl -> bytearray (request stream)
        self.resp = {}                    # ssl -> bytearray (response stream)
        self.req_log = open(os.path.join(out_dir, "http_requests.log"), "a", encoding="utf-8")
        self.resp_log = open(os.path.join(out_dir, "http_responses.log"), "a", encoding="utf-8")
        self.photo_n = 0
        self._log = log

    # --- framing helpers -------------------------------------------------- #
    @staticmethod
    def _header_end(buf):
        i = buf.find(b"\r\n\r\n")
        if i >= 0:
            return i + 4
        i = buf.find(b"\n\n")
        if i >= 0:
            return i + 2
        return -1

    @staticmethod
    def _content_length(head):
        m = re.search(rb"(?i)content-length:\s*(\d+)", head)
        return int(m.group(1)) if m else 0

    @staticmethod
    def _content_encoding(head):
        m = re.search(rb"(?i)content-encoding:\s*([a-z]+)", head)
        return m.group(1).decode("latin-1") if m else ""

    def _split(self, buf):
        """Return (head, body, complete)."""
        he = self._header_end(buf)
        if he < 0:
            return b"", b"", False
        head = bytes(buf[:he])
        cl = self._content_length(head)
        if cl > 0:
            if len(buf) < he + cl:
                return head, b"", False
            return head, bytes(buf[he:he + cl]), True
        # No content-length: treat head-only as a complete message (GET/HEAD),
        # and let callers decide whether trailing bytes are a body.
        return head, b"", True

    # --- outbound (requests) --------------------------------------------- #
    def on_out(self, ssl, data):
        buf = self.req.setdefault(ssl, bytearray())
        buf += data
        while True:
            head, body, complete = self._split(buf)
            if not complete:
                break
            consumed = len(head)
            if body:
                consumed += len(body)
            self._log_request(head + body)
            del buf[:consumed]

    def _log_request(self, raw):
        text = raw.decode("latin-1", "replace")
        self.req_log.write("\n=== HTTP REQUEST ===\n%s\n" % text)
        self.req_log.flush()
        first = text.split("\r\n", 1)[0] if "\r\n" in text else text.split("\n", 1)[0]
        self._log("REQ %s" % first[:160])
        for line in text.split("\n"):
            low = line.lower()
            if any(k in low for k in ("token", "authorization", "userid", "cookie")):
                self._log("AUTH %s" % line.strip()[:220])

    # --- inbound (responses) ---------------------------------------------- #
    def on_in(self, ssl, data):
        buf = self.resp.setdefault(ssl, bytearray())
        buf += data
        head, body, complete = self._split(buf)
        if complete:
            if body:
                self._carve_jpegs_from(bytearray(body))
                self._log_response(head, body)
            del buf[:len(head) + len(body)]
            return
        # framing unknown (chunked / close-delimited): keep scanning for JPEGs
        self._carve_jpegs_from(buf)

    def _carve_jpegs_from(self, buf):
        while True:
            s = buf.find(self.JPEG_SOI)
            if s < 0:
                if len(buf) > 3:
                    del buf[:-3]
                return
            e = buf.find(self.JPEG_EOI, s + 3)
            if e < 0:
                if s > 0:
                    del buf[:s]           # keep from SOI onward, wait for EOI
                return
            jpeg = bytes(buf[s:e + 2])
            self.photo_n += 1
            path = os.path.join(self.photos_dir, "img_%03d.jpg" % self.photo_n)
            with open(path, "wb") as f:
                f.write(jpeg)
            self._log("PHOTO carved -> %s (%d bytes)" % (os.path.basename(path), len(jpeg)))
            del buf[:e + 2]

    def _log_response(self, head, body):
        payload = body
        if self._content_encoding(head) == "gzip":
            try:
                payload = gzip.decompress(body)
            except Exception:
                payload = body
        # Log only interesting bodies: JSON with a URL field, or any text that
        # mentions cloud storage / images / the OSS host.
        low = payload.lower()
        if not any(k in low for k in
                   (b"aliyuncs", b"oss-cn", b"cloudurl", b'"url"', b"http")):
            return
        self.resp_log.write("\n=== HTTP RESPONSE ===\n")
        self.resp_log.write(head.decode("latin-1", "replace"))
        self.resp_log.write("\n")
        try:
            self.resp_log.write(payload.decode("utf-8", "replace"))
        except Exception:
            self.resp_log.write(repr(payload[:4000]))
        self.resp_log.write("\n")
        self.resp_log.flush()
        self._log("RESP body logged (%d bytes)" % len(payload))

    def close(self):
        for f in (self.req_log, self.resp_log):
            try:
                f.close()
            except Exception:
                pass


class Recorder:
    def __init__(self, out_dir):
        self.out_dir = out_dir
        os.makedirs(out_dir, exist_ok=True)
        self.media_dir = os.path.join(out_dir, "media")
        os.makedirs(self.media_dir, exist_ok=True)
        self.jsonl = open(os.path.join(out_dir, "session.jsonl"), "a", encoding="utf-8")
        self.cgi_log = open(os.path.join(out_dir, "cgi.log"), "a", encoding="utf-8")
        self.cgi_resp_log = open(os.path.join(out_dir, "cgi_responses.log"), "a", encoding="utf-8")
        self.media = MediaAssembler(self.media_dir)
        self.tls = TlsReassembler(out_dir, self._console)
        self.counts = {}

    def _console(self, line):
        print("  " + line)

    def _bump(self, key):
        self.counts[key] = self.counts.get(key, 0) + 1

    def _record_json(self, meta, extra=None):
        rec = dict(meta)
        if extra:
            rec.update(extra)
        rec["wall"] = _dt.datetime.now().isoformat(timespec="milliseconds")
        self.jsonl.write(json.dumps(rec, ensure_ascii=False) + "\n")
        self.jsonl.flush()

    @staticmethod
    def _looks_texty(data):
        if not data:
            return False
        sample = data[:256]
        printable = sum(1 for c in sample if 9 <= c <= 13 or 32 <= c <= 126)
        return printable / len(sample) > 0.85

    def on_message(self, message, data):
        if message.get("type") == "error":
            print("[agent error] " + message.get("stack", message.get("description", "?")))
            return
        if message.get("type") != "send":
            return
        meta = message.get("payload") or {}
        kind = meta.get("kind")
        self._bump("%s.%s" % (meta.get("agent"), kind))

        if kind == "log":
            lvl = meta.get("level", "info")
            print("[%s/%s] %s" % (meta.get("agent"), lvl, meta.get("text")))
            self._record_json(meta)
            return

        if kind == "cgi":
            cgi = meta.get("cgi", "")
            stamp = _dt.datetime.now().strftime("%H:%M:%S")
            line = "[%s %-24s] %s" % (stamp, meta.get("source", "?"), cgi)
            print("[CGI] " + cgi)
            self.cgi_log.write(line + "\n")
            self.cgi_log.flush()
            self._record_json(meta)
            return

        if kind == "lifecycle":
            self._record_json(meta)
            print("[p2p] %s(%s)" % (meta.get("method"), ", ".join(meta.get("args", []))))
            return

        if kind == "inbound":
            if data:
                # texty inbound on the P2P plane = a CGI response document
                if self._looks_texty(data):
                    try:
                        text = data.decode("latin-1", "replace").strip()
                    except Exception:
                        text = repr(data[:200])
                    self.cgi_resp_log.write(
                        "[%s %s type=%s] %s\n" % (
                            _dt.datetime.now().strftime("%H:%M:%S"),
                            meta.get("source", "?"), meta.get("type"), text))
                    self.cgi_resp_log.flush()
                self.media.feed(data)
            self._record_json(meta, {"bytes": len(data) if data else 0})
            return

        if kind == "outbound":
            self._record_json(meta, {"bytes": len(data) if data else 0})
            return

        if kind == "tls_out":
            if data:
                self.tls.on_out(meta.get("ssl"), data)
            self._record_json(meta, {"bytes": len(data) if data else 0})
            return

        if kind == "tls_in":
            if data:
                self.tls.on_in(meta.get("ssl"), data)
            self._record_json(meta, {"bytes": len(data) if data else 0})
            return

        self._record_json(meta)

    def summary(self):
        print("\n=== capture summary ===")
        for k in sorted(self.counts):
            print("  %-28s %d" % (k, self.counts[k]))
        print("  media frames written:      %d (%s)" % (
            self.media.frames, self.media.codec or "n/a"))
        print("  photos carved:             %d" % self.tls.photo_n)
        print("  http requests  -> http_requests.log  (incl. token/Authorization headers)")
        print("  http responses -> http_responses.log (incl. cloud photo JSON URLs)")
        print("  output dir: %s" % self.out_dir)
        if self.media.frames and self.media.codec:
            vf = os.path.join(self.media_dir, "video." + self.media.codec)
            print("  mux with:   ffmpeg -f %s -i \"%s\" -c copy out.mp4"
                  % (self.media.codec, vf))

    def close(self):
        self.media.close()
        self.tls.close()
        for f in (self.jsonl, self.cgi_log, self.cgi_resp_log):
            try:
                f.close()
            except Exception:
                pass


def load_agent(session, recorder, name):
    path = os.path.join(AGENTS_DIR, name)
    with open(path, "r", encoding="utf-8") as f:
        source = f.read()
    script = session.create_script(source)
    script.on("message", recorder.on_message)
    script.load()
    return script


def pick_device(device_id):
    """Resolve the Frida device.

    WSL2 CAVEAT: frida enumerates USB through libusb, which inside a WSL2 distro
    cannot see a phone attached to Windows -- the same reason the adb client here
    must be adb.exe. `frida.get_usb_device()` therefore fails under WSL2 even
    when `adb.exe devices` lists the phone.

    Two ways around it:
      1. Attach the phone to the distro with usbipd-win, then native USB works.
      2. Keep frida-server on the phone and reach it over TCP:
             adb.exe forward tcp:27042 tcp:27042
         then pass an explicit address, e.g. --device 127.0.0.1:27042 (this
         requires WSL2 mirrored networking, or use the Windows host IP).
    """
    if device_id:
        return frida.get_device(device_id, timeout=10)
    return frida.get_usb_device(timeout=10)


def _in_wsl():
    if os.environ.get("WSL_DISTRO_NAME") or os.environ.get("WSL_INTEROP"):
        return True
    try:
        with open("/proc/version", "r", encoding="utf-8", errors="replace") as fh:
            probe = fh.read().lower()
    except OSError:
        return False
    return "microsoft" in probe or "wsl" in probe


def _adb_path():
    """Resolve the adb client.

    Under WSL2 a USB phone belongs to Windows: the Windows adb.exe sees it while
    the Linux adb inside the distro does not (measured 2026-09-11 -- adb.exe
    listed two devices, adb listed none). Prefer the Windows client there.
    Set OKAM_ADB to override either way (e.g. OKAM_ADB=adb when the device is
    attached to the distro with usbipd-win).
    """
    override = os.environ.get("OKAM_ADB")
    if override:
        return override

    import glob
    import shutil

    if _in_wsl():
        candidates = sorted(glob.glob(
            "/mnt/c/Users/*/AppData/Local/Android/Sdk/platform-tools/adb.exe"))
        candidates += ["/mnt/c/Android/Sdk/platform-tools/adb.exe",
                       "/mnt/c/platform-tools/adb.exe"]
        for p in candidates:
            if os.path.isfile(p):
                return p

    cand = shutil.which("adb")
    if cand:
        return cand

    home = os.path.expanduser("~")
    for p in (os.path.join(home, "android-sdk", "platform-tools", "adb"),
              os.path.join(home, "Android", "Sdk", "platform-tools", "adb"),
              "/usr/lib/android-sdk/platform-tools/adb"):
        if os.path.isfile(p):
            return p
    return "adb"


def adb_pid(device_id, package):
    """Resolve the app PID via adb, bypassing frida's app enumeration (which can
    fail with a 'system_server' scope error on some magisk builds)."""
    import subprocess
    cmd = [_adb_path()]
    if device_id:
        cmd += ["-s", device_id]
    cmd += ["shell", "pidof", package]
    try:
        out = subprocess.check_output(cmd, timeout=10).decode(errors="ignore").strip()
        return int(out.split()[0]) if out else None
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser(description="Intercept the official O-KAM Pro app with Frida.")
    ap.add_argument("--package", default="com.okampro.oksmart")
    ap.add_argument("--device", default=None, help="adb device id (default: first USB device)")
    ap.add_argument("--spawn", action="store_true", help="spawn the app under Frida instead of attaching")
    ap.add_argument("--out", default=None, help="output base dir (default: research/analysis/intercept)")
    ap.add_argument("--seconds", type=int, default=0,
                    help="capture for N seconds then stop (for unattended/background runs); "
                         "0 = wait for Enter (interactive)")
    args = ap.parse_args()

    out_base = args.out or DEFAULT_OUT
    session_dir = os.path.join(out_base, "session_" + _dt.datetime.now().strftime("%Y%m%d_%H%M%S"))
    recorder = Recorder(session_dir)

    try:
        device = pick_device(args.device)
    except Exception as e:
        sys.exit("no device: %s\nIs the phone connected and `adb devices` showing it?" % e)

    print("device: %s" % device)
    pid = None
    try:
        if args.spawn:
            print("spawning %s ..." % args.package)
            pid = device.spawn([args.package])
            session = device.attach(pid)
        else:
            print("attaching to %s ..." % args.package)
            pid = adb_pid(args.device, args.package)
            if pid:
                print("  resolved pid via adb: %d" % pid)
                session = device.attach(pid)
            else:
                # fall back to frida's own resolution (may fail on some builds)
                try:
                    proc = device.get_process(args.package)
                    session = device.attach(proc.pid)
                except Exception:
                    session = device.attach(args.package)
    except Exception as e:
        recorder.close()
        sys.exit("attach/spawn failed: %s\n"
                 "- is frida-server running as root on the phone?\n"
                 "- is the app running (for --attach) or installed (for --spawn)?" % e)

    scripts = []
    try:
        scripts.append(load_agent(session, recorder, "p2p.js"))
        scripts.append(load_agent(session, recorder, "tls.js"))
    except Exception as e:
        recorder.close()
        sys.exit("failed to load agent: %s" % e)

    if args.spawn and pid is not None:
        device.resume(pid)

    print("\nhooks live. In the official app, trigger the action to capture:")
    print("  * a person/motion event -> Save the photo   (A plane)")
    print("  * an SD clip            -> Download          (B plane)")
    if args.seconds > 0:
        print("capturing for %d s (or Ctrl+C to stop early)...\n" % args.seconds)
        try:
            time.sleep(args.seconds)
        except KeyboardInterrupt:
            pass
    else:
        print("Press Enter (or Ctrl+C) to stop.\n")
        try:
            input()
        except (KeyboardInterrupt, EOFError):
            pass

    for s in scripts:
        try:
            s.unload()
        except Exception:
            pass
    try:
        session.detach()
    except Exception:
        pass
    recorder.summary()
    recorder.close()


if __name__ == "__main__":
    main()
