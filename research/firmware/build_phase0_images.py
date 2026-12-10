#!/usr/bin/env python3
"""Build the Phase 0 rootfs images: one inert marker, one with the vendor's own telnetd.

Both variants change exactly one line of `etc/init.d/rcS`. Everything else in the
archive is copied through byte-for-byte by `cpio_patch.py`, so the only bytes that
differ from the vendor's image are the ones named here -- which is what makes the
result reviewable before it is ever flashed.

Variant A (marker)
    Appends one line that writes a timestamped marker to /dev/logdev. /dev/logdev
    is the console log device, so the marker appears on the UART console (Phase 1).
    This variant opens no port and changes no behaviour; it exists to answer "did
    our image actually boot" without adding anything that could be exploited.

Variant B (telnetd)
    Uncomments the `#telnetd` line the vendor left in rcS, and gives it
    `-l /bin/sh` so it lands in a root shell directly. This is the useful payload
    and also the whole point of the exercise -- it is a root shell with no
    password on port 23, so only flash it on a network you control, and treat
    "telnetd is listening" as a temporary state rather than a feature.

Usage
-----
    ./build_phase0_images.py                 # writes both images into /tmp/phase0
    ./build_phase0_images.py --outdir DIR
"""
import argparse
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

CPIO = HERE / "rootfs_decomp.bin"
RCS = "etc/init.d/rcS"

MARKER_LINE = ('echo "[okam-phase0] modified rootfs booted: $(date)" > /dev/logdev')
#: The vendor's own line, disabled by one character.
TELNET_OLD = "#telnetd"
TELNET_NEW = "telnetd -l /bin/sh"


def rcS(data: bytes) -> str:
    return data.decode("latin1")


def variant_marker(text: str) -> str:
    if MARKER_LINE in text:
        raise SystemExit("marker already present")
    # Insert before the final `bootup_timer all_done` so the marker lands after
    # everything the vendor considered boot complete, but still inside the script.
    lines = text.splitlines()
    for i in range(len(lines) - 1, -1, -1):
        if "bootup_timer all_done" in lines[i]:
            lines.insert(i, "")
            lines.insert(i + 1, MARKER_LINE)
            return "\n".join(lines) + "\n"
    raise SystemExit("could not find the bootup_timer anchor in rcS")


def variant_telnetd(text: str) -> str:
    if TELNET_OLD not in text:
        raise SystemExit(f"{TELNET_OLD!r} not found in rcS -- vendor line changed?")
    return text.replace(TELNET_OLD, TELNET_NEW, 1)


def build(name: str, new_rcs: str, outdir: Path) -> dict:
    tmp_rcs = outdir / f"rcS.{name}"
    tmp_cpio = outdir / f"rootfs.{name}.cpio"
    tmp_img = outdir / f"rootfs.{name}.img"
    tmp_rcs.write_text(new_rcs, encoding="latin1")

    r = subprocess.run([sys.executable, str(HERE / "cpio_patch.py"), str(CPIO),
                        "--replace", RCS, "--with", str(tmp_rcs),
                        "--out", str(tmp_cpio)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout, r.stderr)
        raise SystemExit(f"cpio_patch failed for {name}")
    added = [l for l in r.stdout.splitlines() if "new archive" in l]

    r = subprocess.run([sys.executable, str(HERE / "rootfs_pack.py"), str(tmp_cpio),
                        str(tmp_img), "--verify"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout, r.stderr)
        raise SystemExit(f"rootfs_pack failed for {name}")

    ok = "PASS" in r.stdout
    stream = [l.strip() for l in r.stdout.splitlines() if l.strip().startswith("stream")]
    detail = [l.strip() for l in r.stdout.splitlines() if "verify" in l]
    return {"name": name, "img": tmp_img, "cpio": tmp_cpio,
            "size": tmp_img.stat().st_size, "ok": ok,
            "cpio_note": added[0].strip() if added else "",
            "stream": stream[0] if stream else "", "verify": detail[0] if detail else ""}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", default="/tmp/phase0")
    a = ap.parse_args()
    outdir = Path(a.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    orig = next(e.data for e in __import__("cpio_patch").parse(CPIO.read_bytes())
                if e.name == RCS)
    text = rcS(orig)
    print(f"  stock rcS: {len(orig)} bytes, {len(text.splitlines())} lines")
    print(f"  the vendor's disabled line is present: {TELNET_OLD in text}")
    print()

    results = [build("marker", variant_marker(text), outdir),
               build("telnetd", variant_telnetd(text), outdir)]

    # Partition budget: mtd3 is 4M and upgrade.sh writes the file raw to it.
    MTD3 = 4 * 1024 * 1024
    stock_stream = 4076375
    print(f"  {'variant':10} {'image':>12} {'vs stock':>10} {'fits mtd3':>10}  verify")
    print("  " + "-" * 62)
    for r in results:
        delta = r["size"] - stock_stream
        print(f"  {r['name']:10} {r['size']:>12,} {delta:>+10,} "
              f"{'yes' if r['size'] <= MTD3 else 'NO':>10}  {'PASS' if r['ok'] else 'FAIL'}")
        print(f"             {r['stream']}")
        print(f"             {r['verify']}")
    print(f"\n  mtd3 partition: {MTD3:,} bytes, headroom "
          f"{MTD3 - results[0]['size']:,} bytes")
    print(f"  files: {outdir}/rootfs.marker.img  {outdir}/rootfs.telnetd.img")
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
