#!/usr/bin/env bash
# Linux port of render-preview.ps1: rasterises cloudiris-icon.svg to
# cloudiris-preview.png (512x512) next to this script.
#
# WINDOWS-ONLY DEPENDENCY WARNING
#   The original script used the Windows-only WPF renderer
#   (PresentationCore/WindowsBase: DrawingVisual, ScaleTransform,
#   RenderTargetBitmap, PngBitmapEncoder). No Linux equivalent of that exact
#   pipeline is bundled with the project, so this port rasterises the SVG with
#   the first available generic renderer and warns on stderr:
#     rsvg-convert -> Inkscape -> CairoSVG -> Chromium -> Firefox -> ImageMagick
#   Output is visually equivalent for this icon but not byte-identical: the WPF
#   version drew only the <path> elements (forcing round stroke caps/joins),
#   while a generic renderer honours every SVG element and attribute. The final
#   ImageMagick fallback uses ImageMagick's own SVG renderer, which is known to
#   drop stroke-only paths -- it is used only when nothing better exists and
#   says so on stderr.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SVG="$SCRIPT_DIR/cloudiris-icon.svg"
OUT="$SCRIPT_DIR/cloudiris-preview.png"

echo "WARNING: render-preview.ps1 used the Windows-only WPF renderer (PresentationCore/WindowsBase)." >&2
echo "WARNING: rendering '$SVG' with a generic SVG renderer instead; output may differ slightly." >&2

if [ ! -e "$SVG" ]; then
  echo "svg not found: $SVG" >&2
  exit 1
fi

rendered=0

if [ "$rendered" -eq 0 ] && command -v rsvg-convert >/dev/null 2>&1; then
  if rsvg-convert -w 512 -h 512 -o "$OUT" "$SVG"; then rendered=1; fi
fi

if [ "$rendered" -eq 0 ] && command -v inkscape >/dev/null 2>&1; then
  if inkscape "$SVG" -w 512 -h 512 -o "$OUT"; then rendered=1; fi
fi

if [ "$rendered" -eq 0 ] && python3 -c 'import cairosvg' >/dev/null 2>&1; then
  if python3 -c 'import cairosvg, sys; cairosvg.svg2png(url=sys.argv[1], write_to=sys.argv[2], output_width=512, output_height=512)' "$SVG" "$OUT"; then
    rendered=1
  fi
fi

if [ "$rendered" -eq 0 ]; then
  for browser in chromium chromium-browser google-chrome google-chrome-stable; do
    if command -v "$browser" >/dev/null 2>&1; then
      profile_dir="$(mktemp -d)"
      if "$browser" --headless --disable-gpu --no-sandbox --hide-scrollbars \
            --force-device-scale-factor=1 --window-size=512,512 \
            --user-data-dir="$profile_dir" --screenshot="$OUT" "file://$SVG" >/dev/null 2>&1; then
        rendered=1
      fi
      rm -rf "$profile_dir"
      if [ "$rendered" -eq 1 ]; then break; fi
    fi
  done
fi

if [ "$rendered" -eq 0 ]; then
  for browser in firefox firefox-esr; do
    if command -v "$browser" >/dev/null 2>&1; then
      if "$browser" --headless --screenshot "$OUT" --window-size=512,512 "file://$SVG" >/dev/null 2>&1; then
        rendered=1
        break
      fi
    fi
  done
fi

if [ "$rendered" -eq 0 ] && command -v magick >/dev/null 2>&1; then
  echo "WARNING: falling back to ImageMagick's built-in SVG renderer; stroke-only paths may be dropped." >&2
  if magick -background none "$SVG" -resize '512x512!' "$OUT"; then rendered=1; fi
fi

if [ "$rendered" -eq 0 ] && command -v convert >/dev/null 2>&1; then
  echo "WARNING: falling back to ImageMagick's built-in SVG renderer; stroke-only paths may be dropped." >&2
  if convert -background none "$SVG" -resize '512x512!' "$OUT"; then rendered=1; fi
fi

if [ "$rendered" -ne 1 ] || [ ! -s "$OUT" ]; then
  echo "ERROR: no working SVG renderer found (tried rsvg-convert, inkscape, cairosvg, chromium, firefox, magick, convert)." >&2
  exit 1
fi

echo "wrote $OUT"
