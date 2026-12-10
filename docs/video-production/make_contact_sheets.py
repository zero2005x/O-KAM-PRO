#!/usr/bin/env python3
"""Per-film spot checks: contact sheets and frame grabs at named timestamps.

The review asked for a real look at the picture, not just the subtitle file:
"對每一支片至少檢查開頭、中段、結尾與最長字幕場景". This produces, for each of
the eight films:

  * a contact sheet of 12 evenly spaced frames, so a whole film can be reviewed
    at a glance for the things the automated checks cannot judge;
  * full-resolution grabs at five named points — the opening card, the first
    content scene, the middle, the scene with the longest subtitle cue, and the
    closing card — which is where a font, layout or overlay defect shows up.

Output: $OKAM_VIDEO_OUT/qa/<vid>.<lang>/{contact.png,grab-*.png}

    .venv-tts/bin/python make_contact_sheets.py [vid ...]
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib import captions as CAP
from lib import config as C
from lib import video as V


def grab(mp4: Path, t: float, out: Path) -> bool:
    # `-map 0:v:0` and an explicit `-f image2` are both required here: without
    # them this ffmpeg build answers rc=0 and writes a frame from the audio
    # stream's decoder, so every grab of one file came out byte-identical.
    p = subprocess.run(
        [V.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{t:.3f}",
         "-i", str(mp4), "-map", "0:v:0", "-frames:v", "1", "-f", "image2", str(out)],
        capture_output=True, text=True, env=V._ENV)
    return p.returncode == 0 and out.exists() and out.stat().st_size > 1000


def contact(mp4: Path, dur: float, out: Path, scene_starts: list[float],
            cols: int = 4, rows: int = 3) -> None:
    """One frame per scene where possible, so the sheet shows the whole film.

    Sampling evenly in time is not the same thing: a film whose opening scene is
    the longest fills the whole grid with that one card, which is exactly what
    the first version of this tool produced.
    """
    n = cols * rows
    if len(scene_starts) >= n:
        picks = [scene_starts[round(i * (len(scene_starts) - 1) / (n - 1))] + 2.0
                 for i in range(n)]
    else:
        step = dur / n
        picks = [i * step + step / 2 for i in range(n)]
    tmp = out.parent / "_frames"
    tmp.mkdir(exist_ok=True)
    for f in tmp.glob("f*.png"):
        f.unlink()
    for i, t in enumerate(picks):
        target = tmp / f"f{i:02d}.png"
        # A grab can fail (a seek at a slice boundary, a busy machine). Fall back
        # to a slightly earlier timestamp and check the file really appeared: a
        # missing frame makes ffmpeg's image2 demuxer restart the sequence, so
        # the sheet silently tiles the first scene twelve times, which is exactly
        # what it did before this check existed.
        if not grab(mp4, min(dur - 0.2, max(0.5, t)), target):
            if not grab(mp4, min(dur - 0.2, max(0.5, t - 1.0)), target):
                grab(mp4, min(dur - 0.2, max(0.5, t + 1.0)), target)
        if not target.exists():
            print(f"    ! could not grab a frame at {t:.1f}s of {mp4.name}")
    # tile with ffmpeg so no extra image dependency is introduced
    tiles = sorted(tmp.glob("f*.png"))
    if len(tiles) < cols * rows:
        print(f"    ! contact sheet incomplete for {mp4.name}: "
              f"{len(tiles)}/{cols * rows} frames")
    subprocess.run(
        [V.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i",
         str(tmp / "f%02d.png"), "-vf",
         f"scale=480:-2,tile={cols}x{rows}", "-frames:v", "1", str(out)],
        check=True, env=V._ENV)
    for t in tiles:
        t.unlink()
    tmp.rmdir()


def main() -> int:
    only = set(sys.argv[1:])
    base = C.OUT / "qa"
    base.mkdir(parents=True, exist_ok=True)
    index = []
    for f in sorted(C.SCENES.glob("*.json")):
        meta = json.loads(f.read_text(encoding="utf-8"))
        vid = meta["vid"]
        if only and vid not in only:
            continue
        for lang in ("zh", "en"):
            mp4 = C.FINAL / f"{vid}.{lang}.mp4"
            man_p = C.BUILD / vid / lang / "manifest.json"
            srt = C.BUILD / vid / lang / f"{vid}.{lang}.srt"
            if not (mp4.exists() and man_p.exists()):
                print(f"skip {vid}/{lang}: not built")
                continue
            man = json.loads(man_p.read_text(encoding="utf-8"))
            dur = float(V.probe(mp4)["format"]["duration"])
            out = base / f"{vid}.{lang}"
            out.mkdir(parents=True, exist_ok=True)

            cues = CAP.load_srt(srt) if srt.exists() else []
            longest = max(cues, key=lambda c: c["end"] - c["start"]) if cues else None
            scenes = man["scenes"]
            points = [
                ("00-opening", 1.0),
                ("01-first-scene", scenes[1]["start"] + scenes[1]["dur"] / 2),
                ("02-middle", dur / 2),
                ("03-longest-cue", ((longest["start"] + longest["end"]) / 2)
                 if longest else dur * 0.75),
                ("04-closing", max(0.0, dur - 2.0)),
            ]
            for name, t in points:
                grab(mp4, t, out / f"grab-{name}_{int(t):05d}s.png")
            contact(mp4, dur, out / "contact.png",
                    [sc["start"] for sc in scenes])
            index.append((vid, lang, dur, longest, out))
            print(f"  {vid}/{lang}: contact + {len(points)} grabs -> {out}")

    print("\n| film | duration | longest cue | grab timestamps |")
    print("| --- | --- | --- | --- |")
    for vid, lang, dur, longest, out in index:
        m, s = divmod(dur, 60)
        lc = (f"{longest['end'] - longest['start']:.1f}s at {longest['start']:.0f}s"
              if longest else "—")
        grabs = sorted(p.name for p in out.glob("grab-*.png"))
        times = ", ".join(g.split("_")[-1].replace("s.png", "") + "s" for g in grabs)
        print(f"| `{vid}.{lang}` | {int(m)}:{s:04.1f} | {lc} | {times} |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
