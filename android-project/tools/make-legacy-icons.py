#!/usr/bin/env python3
"""Generate the legacy (pre-API-26) launcher PNGs from the design SVG.

Why this exists
---------------
The legacy icon used to be a VectorDrawable in `mipmap-anydpi/`. That was
verified working on API 24 and 25 -- the platform inflates it to a native
`android.graphics.drawable.VectorDrawable` and draws every pixel -- but it had
two faults that only showed up once something looked closely:

1. It left the icon depending on the *launcher* also handling a vector. A
   launcher on those releases that does `((BitmapDrawable) icon).getBitmap()`
   throws, and the user sees a blank or default icon. Android Studio has always
   emitted PNGs for the legacy slot for that reason.
2. It filled the canvas edge to edge. Legacy launchers do not mask icons, so a
   full-bleed square next to everyone else's shaped icons looks like a tile.
   Lint says so once the asset is a bitmap: `IconLauncherShape`.

Fault 2 is why the source here is `design/cloudiris/cloudiris-icon.svg` and not
the VectorDrawable. The design SVG draws the background as a rounded rectangle
(`<rect ... rx="24"/>`) in the same 108x108 coordinate system; the
VectorDrawable replaced that with `M0,0H108V108H0Z` because an adaptive icon's
background layer *must* be full-bleed -- it gets masked by the launcher. So the
two assets are for two different slots, and the vector was the wrong one for
this slot.

Layout this produces
--------------------
    mipmap-{m,h,xh,xxh,xxxh}dpi/ic_launcher.png   API 24-25, rounded square
    mipmap-anydpi-v26/ic_launcher.xml              API 26+, adaptive
    mipmap-anydpi-v33/ic_launcher.xml              API 33+, adaptive + mono

`mipmap-anydpi/` must not exist: `anydpi` outranks a specific density in
resource resolution, so a vector left there would keep being selected on
API 24-25 and these PNGs would never be used.

Rendering
---------
Chromium rather than ImageMagick: ImageMagick's built-in MSVG renderer does not
handle elliptical arcs (`A` commands), and the mark is mostly arcs. The result
is checked on device by re-running the app_process probe, which reports the
drawable class and pixel statistics.

Usage
-----
    android-project/tools/make-legacy-icons.py            # write the PNGs
    android-project/tools/make-legacy-icons.py --check     # say what it would do
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent                       # android-project/
ROOT = PROJECT.parent                       # repository root
SOURCE = ROOT / "design/cloudiris/cloudiris-icon.svg"
RES = PROJECT / "app/src/main/res"

#: Legacy launcher icon is 48dp; one PNG per density bucket.
DENSITIES = {
    "mdpi": 48,
    "hdpi": 72,
    "xhdpi": 96,
    "xxhdpi": 144,
    "xxxhdpi": 192,
}

#: The rounded corners cut this fraction of the canvas. rx=24 on a 108 canvas
#: removes (4 - pi) * 24^2 / 108^2 = 4.2%. The window is wide enough to allow
#: anti-aliasing differences and narrow enough to catch both mistakes that
#: actually happened: a full-bleed square (1.0) and artwork rendered smaller
#: than the canvas (much less).
OPAQUE_RANGE = (0.90, 0.99)


def find_chromium() -> str:
    for name in ("chromium", "chromium-browser", "google-chrome",
                 "google-chrome-stable"):
        found = shutil.which(name)
        if found:
            return found
    raise SystemExit(
        "no chromium on PATH. It is used because ImageMagick's SVG renderer "
        "mishandles the elliptical arcs in this mark; install chromium, or "
        "rasterise the SVG with another standards-compliant renderer and put "
        "the PNGs in app/src/main/res/mipmap-*dpi/ic_launcher.png by hand.")


def render(chromium: str, svg_text: str, out: Path, size: int) -> None:
    """Rasterise at exactly `size` px.

    width/height on the <svg> element are rewritten per size and the viewBox is
    left alone, so the renderer scales. Leaving the intrinsic 108x108 in place
    made chromium paint at 108x108 whatever the window was: at 192px the icon
    sat in a quarter of the canvas, and at 48px it silently cropped the top-left
    corner instead of scaling down. Both look plausible in a file listing.
    """
    scaled = re.sub(r'(<svg[^>]*?)width="[^"]*"', rf'\1width="{size}"',
                    svg_text, count=1)
    scaled = re.sub(r'(<svg[^>]*?)height="[^"]*"', rf'\1height="{size}"',
                    scaled, count=1)

    with tempfile.TemporaryDirectory() as tmp:
        svg = Path(tmp) / f"icon-{size}.svg"
        svg.write_text(scaled, encoding="utf-8")
        # --default-background-color=00000000 keeps the corners transparent;
        # without it chromium paints white and the rounded corners, which are
        # the whole point, come out as white notches on a dark launcher.
        cmd = [
            chromium, "--headless=new", "--disable-gpu", "--no-sandbox",
            "--hide-scrollbars", "--force-device-scale-factor=1",
            "--default-background-color=00000000",
            f"--window-size={size},{size}",
            f"--screenshot={out}",
            svg.resolve().as_uri(),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)

    if not out.is_file():
        raise SystemExit(
            f"chromium produced no PNG at {size}px\n"
            f"  stdout: {result.stdout[-400:]}\n  stderr: {result.stderr[-400:]}")
    check(out, size)


def check(path: Path, size: int) -> None:
    """Refuse a PNG that is the wrong size, or wrong in either known way."""
    try:
        from PIL import Image
    except ImportError:
        return
    with Image.open(path) as im:
        if im.size != (size, size):
            raise SystemExit(f"{path} is {im.size}, expected {(size, size)}")
        alpha = im.convert("RGBA").getchannel("A")
        opaque = sum(1 for px in alpha.get_flattened_data() if px >= 200)
    fraction = opaque / (size * size)
    low, high = OPAQUE_RANGE

    if fraction > high:
        raise SystemExit(
            f"{path}: {fraction:.1%} of the canvas is opaque. A legacy launcher "
            f"does not mask, so anything near 100% is a full-bleed square that "
            f"reads as a tile next to other apps' icons -- this is the mistake "
            f"the VectorDrawable made.")
    if fraction < low:
        raise SystemExit(
            f"{path}: only {fraction:.1%} of the canvas is opaque. The artwork "
            f"was rendered smaller than the canvas and would sit in a margin.")


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true",
                    help="report what would be written, change nothing")
    args = ap.parse_args()

    if not SOURCE.is_file():
        raise SystemExit(
            f"{SOURCE} is missing. It is the source of truth for the legacy "
            f"icon -- the rounded background in it is the difference between a "
            f"legacy icon and a tile.")

    svg_text = SOURCE.read_text(encoding="utf-8")
    if 'rx=' not in svg_text:
        raise SystemExit(
            f"{SOURCE} has no rounded background (no rx= on the background "
            f"rect). A legacy launcher does not mask the icon, so a square "
            f"background is the one thing this asset must not have.")
    chromium = find_chromium()

    print(f"source : {SOURCE.relative_to(ROOT)}")
    print(f"render : {chromium}")
    for bucket, size in DENSITIES.items():
        target = RES / f"mipmap-{bucket}" / "ic_launcher.png"
        print(f"  {bucket:8} {size:>3}px -> {target.relative_to(PROJECT)}")
        if args.check:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        render(chromium, svg_text, target, size)

    if args.check:
        print("\n--check: nothing written.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
