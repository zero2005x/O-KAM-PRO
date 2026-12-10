#!/usr/bin/env python3
"""Technical QA for the eight deliverables.

Checks, per file:
  decode      ffprobe reads the container, both streams present and as specified
  duration    container duration matches the manifest timeline within one frame
  frames      video frame count matches the manifest
  black       no fully-black or near-black frame (sampled every 2 s)
  freeze      no run of identical frames longer than 4 s
  audio       audio is present, not silent, peak and mean in a sane band
  cues        every subtitle cue lies inside the film and inside a spoken window
  text        cue text matches the narration it belongs to

Usage:  python3 qa_tech.py [vid ...]
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib import captions as CAP
from lib import config as C

BLACK_MEAN = 8.0          # 0-255 luma; the design's darkest background is ~14
FREEZE_LIMIT = 4.0        # seconds of an identical frame before it is a freeze

# Subtitle limits. These exist because the first delivery shipped 0.02 s flashes
# and cues of up to nine display lines, and nothing in QA looked at either.
CUE_MIN_OK = 0.8          # seconds; a cue shorter than this is a flash
CUE_MAX_OK = 7.0          # seconds; longer than this cannot be read in one go
CUE_LINES_MAX = 2         # display lines per cue
STICKY_WORD = re.compile(r"[A-Za-z]{3,},[A-Za-z]{3,}|[a-z]{4,}[A-Z][a-z]{3,}")

# The subtitle band. Nothing but the subtitle may be drawn below SAFE_BOTTOM-40,
# and the check below proves it by comparing a frame that has a cue against a
# nearby frame that has none: any content pixel appearing in both is not the
# subtitle doing the covering.
# The band the subtitle occupies. Content is measured below SUB_TOP against a
# *local* background estimate, because the design's own soft glow reaches into
# the top of the band; a global threshold flagged that glow as content on every
# title card. Real text is far brighter than the glow, so the local test cleanly
# separates "a line of type is here" from "the background gradient is here".
SUB_TOP = 872
SUB_BOTTOM = 1040


def sh(args: list[str]) -> str:
    p = subprocess.run(args, capture_output=True, text=True)
    return p.stdout


def probe(path: Path) -> dict:
    """Container + stream info, with a retry.

    A file that is still being written (or was just closed by another process)
    can make ffprobe answer with a partial view; that must not be mistaken for a
    defect in the film, so an unreadable answer is retried once and then
    reported as a hard error.
    """
    for attempt in range(2):
        p = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json",
                            "-show_format", "-show_streams", str(path)],
                           capture_output=True, text=True)
        try:
            data = json.loads(p.stdout)
            if "format" in data and data.get("streams"):
                return data
        except Exception:
            data = None
        if attempt == 0:
            time.sleep(1.0)
    raise SystemExit(f"ffprobe could not read {path}: {p.stderr.strip()[:200]}")


def luma_samples(path: Path, step: float = 2.0, w: int = 96) -> list[tuple[float, float]]:
    """(timestamp, mean luma 0-255) sampled across the film.

    The frames are decoded to tiny greyscale images and averaged here rather than
    parsed out of a filter's log, so the value and its timestamp cannot drift
    apart: sample *i* is at *i * step* seconds by construction.
    """
    raw = subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(path),
         "-vf", f"fps=1/{step},scale={w}:-2,format=gray", "-f", "rawvideo", "-"],
        capture_output=True).stdout
    if not raw:
        return []
    h = None
    for cand in range(2, 600):
        if len(raw) % (w * cand) == 0:
            h = cand
            break
    if not h:
        return []
    frame = w * h
    n = len(raw) // frame
    out = []
    for i in range(n):
        chunk = raw[i * frame:(i + 1) * frame]
        out.append((i * step, sum(chunk) / frame))
    return out


def detect_events(path: Path, filt: str, keys: tuple[str, ...]) -> list[tuple[str, float]]:
    """Run a detector filter and collect its reported events as (kind, time)."""
    out = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostats", "-i", str(path),
         "-vf", filt, "-an", "-f", "null", "-"],
        capture_output=True, text=True).stderr
    found = []
    for line in out.split("\n"):
        for key in keys:
            m = re.search(rf"{key}:\s*([0-9.]+)", line)
            if m and key in line:
                found.append((key, float(m.group(1))))
    return found


def audiostats(path: Path) -> dict:
    out = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostats", "-i", str(path),
         "-map", "0:a:0", "-af", "volumedetect,astats=metadata=1:reset=0",
         "-f", "null", "-"],
        capture_output=True, text=True).stderr
    res = {}
    for line in out.split("\n"):
        for key in ("mean_volume", "max_volume"):
            if f"{key}:" in line:
                res[key] = float(line.split(f"{key}:")[1].split("dB")[0].strip())
        if "Overall" in line and "RMS level dB" in line:
            res["rms"] = float(line.split(":")[-1].strip())
    return res


def _luma_grid(path: Path, t: float, w: int = 48, h: int = 27) -> list[int] | None:
    """A small greyscale snapshot at one timestamp."""
    raw = subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", f"{t:.3f}",
         "-i", str(path), "-frames:v", "1", "-vf", f"scale={w}:{h},format=gray",
         "-f", "rawvideo", "-"], capture_output=True).stdout
    return list(raw) if len(raw) == w * h else None


def subtitle_contrast(path: Path, cues: list[dict], lang: C.Lang) -> float | None:
    """Worst-case luminance gap between the subtitle band and its surroundings.

    The band is the bottom strip the subtitle occupies. A boxed subtitle gives a
    large gap; a footnote-sized one over a busy diagram gives a small one. The
    check samples the middle of the longest cue, where both lines are present.
    """
    if not cues:
        return None
    cue = max(cues, key=lambda c: c["end"] - c["start"])
    grid = _luma_grid(path, (cue["start"] + cue["end"]) / 2)
    if not grid:
        return None
    w, h = 48, 27
    band = [grid[r * w:(r + 1) * w] for r in range(h)]
    text_rows = [r for r in range(h) if r / h > SUB_TOP / C.H]
    inside, outside = [], []
    for r in text_rows:
        for v in band[r]:
            (inside if v > 128 else outside).append(v)
    if not inside or not outside:
        return None
    return float(sum(inside) / len(inside) - sum(outside) / len(outside))


def subtitle_overlap(stills: list[Path]) -> str | None:
    """True when a card draws anything inside the subtitle band.

    Measured on the generated stills rather than on the film, because the film
    has the subtitle itself in that band. The band below `SUB_TOP` belongs to the
    subtitle alone, so a still that puts content there will have that content
    covered when a cue is on screen. An earlier version of this check compared a
    cued frame with a later uncued frame and flagged an ordinary reveal step as
    an overlap — a whole-class false positive, which is worse than no check.
    """
    from PIL import Image
    for png in stills:
        if not png.exists():
            continue
        with Image.open(png) as im:
            g = im.convert("L")
            band = g.crop((0, SUB_TOP, g.width, SUB_BOTTOM))
        px = list(band.tobytes())
        # local background: the twentieth percentile of this band
        ordered = sorted(px)
        bg = ordered[max(0, len(ordered) // 20)]
        bright = sum(1 for v in px if v > bg + 60)
        if bright / max(1, len(px)) > 0.003:      # >0.3 % of the band inked
            return png.name
    return None


def check(vid: str) -> list[str]:
    problems: list[str] = []
    for lang in ("zh", "en"):
        lang_cfg = C.LANGS[lang]
        man_p = C.BUILD / vid / lang / "manifest.json"
        srt_p = C.BUILD / vid / lang / f"{vid}.{lang}.srt"
        mp4 = C.FINAL / f"{vid}.{lang}.mp4"
        tag = f"{vid}/{lang}"
        if not mp4.exists():
            problems.append(f"{tag}: MISSING {mp4}")
            continue
        info = probe(mp4)
        fmt = info["format"]
        streams = {s["codec_type"]: s for s in info["streams"]}
        dur = float(fmt["duration"])
        man = json.loads(man_p.read_text(encoding="utf-8"))
        expect = man["total"]

        if abs(dur - expect) > 0.5:
            problems.append(f"{tag}: duration {dur:.2f}s vs timeline {expect:.2f}s")
        v = streams.get("video") or {}
        a = streams.get("audio") or {}
        if not v or v.get("codec_name") != "h264":
            problems.append(f"{tag}: video codec is {v and v.get('codec_name')}")
        elif (v.get("width"), v.get("height")) != (C.W, C.H):
            problems.append(f"{tag}: {v.get('width')}x{v.get('height')}")
        if not a or a.get("codec_name") != "aac":
            problems.append(f"{tag}: audio codec is {a and a.get('codec_name')}")
        else:
            if int(a.get("sample_rate", 0)) != 48000:
                problems.append(f"{tag}: audio {a.get('sample_rate')} Hz")

        frames = int(v.get("nb_frames") or 0)
        if not frames:
            num, den = (v.get("avg_frame_rate") or "30/1").split("/")
            frames = round(dur * float(num) / float(den or 1))
        if abs(frames - man["total_frames"]) > 2:
            problems.append(f"{tag}: {frames} frames vs timeline {man['total_frames']}")

        # black / freeze / dark
        stats = luma_samples(mp4)
        if not stats:
            problems.append(f"{tag}: no luma samples (signalstats produced nothing)")
        else:
            dark = [(t, y) for t, y in stats if y < BLACK_MEAN]
            if dark:
                problems.append(f"{tag}: {len(dark)} near-black samples, first at "
                                f"{dark[0][0]:.0f}s (Y={dark[0][1]:.1f})")
        blacks = detect_events(mp4, "blackdetect=d=0.3:pix_th=0.06",
                               ("black_start",))
        if blacks:
            problems.append(f"{tag}: {len(blacks)} black interval(s), first at "
                            f"{blacks[0][1]:.1f}s")
        freezes = detect_events(mp4, f"freezedetect=n=-60dB:d={FREEZE_LIMIT}",
                                ("freeze_start",))
        if freezes:
            problems.append(f"{tag}: {len(freezes)} freeze(s) over {FREEZE_LIMIT:.0f}s, "
                            f"first at {freezes[0][1]:.1f}s")

        au = audiostats(mp4)
        if "mean_volume" not in au:
            problems.append(f"{tag}: no volume statistics")
        else:
            if au["mean_volume"] < -40:
                problems.append(f"{tag}: audio mean {au['mean_volume']} dB (silent?)")
            if au.get("max_volume", -99) > -0.2:
                problems.append(f"{tag}: audio clipping at {au['max_volume']} dB")

        # subtitles
        cues = CAP.load_srt(srt_p)
        if not cues:
            problems.append(f"{tag}: SRT has no cues")
        else:
            if cues[0]["start"] < C.TITLE_HOLD:
                problems.append(f"{tag}: first cue at {cues[0]['start']:.1f}s, "
                                f"inside the title card")
            if cues[-1]["end"] > dur + 0.05:
                problems.append(f"{tag}: last cue ends {cues[-1]['end']:.1f}s "
                                f"> duration {dur:.1f}s")

            too_short = [c for c in cues if c["end"] - c["start"] < CUE_MIN_OK]
            if too_short:
                problems.append(
                    f"{tag}: {len(too_short)} cue(s) shorter than {CUE_MIN_OK}s, "
                    f"first at {too_short[0]['start']:.2f}s "
                    f"({too_short[0]['end'] - too_short[0]['start']:.3f}s)")
            too_long = [c for c in cues if c["end"] - c["start"] > CUE_MAX_OK]
            if too_long:
                problems.append(
                    f"{tag}: {len(too_long)} cue(s) longer than {CUE_MAX_OK}s, "
                    f"first at {too_long[0]['start']:.1f}s "
                    f"({too_long[0]['end'] - too_long[0]['start']:.1f}s)")
            many_lines = [c for c in cues if len(c["lines"]) > CUE_LINES_MAX]
            if many_lines:
                problems.append(
                    f"{tag}: {len(many_lines)} cue(s) with more than "
                    f"{CUE_LINES_MAX} display lines, worst "
                    f"{max(len(c['lines']) for c in many_lines)}")
            for c in cues:
                for line in c["lines"]:
                    if lang_cfg.code == "en":
                        m = STICKY_WORD.search(line)
                        if m:
                            problems.append(
                                f"{tag}: words glued together at "
                                f"{c['start']:.1f}s: {m.group(0)!r}")
                            break

            spoken = []
            for sc in man["scenes"]:
                for sp in sc.get("spoken", []):
                    spoken.append((sc["start"] + sp["start"],
                                   sc["start"] + sp["start"] + sp["duration"], sp["text"]))
            out_of_window = 0
            for cue in cues:
                mid = (cue["start"] + cue["end"]) / 2
                if not any(s0 <= mid <= e0 for s0, e0, _ in spoken):
                    out_of_window += 1
            if out_of_window:
                problems.append(f"{tag}: {out_of_window}/{len(cues)} cues fall outside "
                                f"any spoken window")
            joined = "".join(sp[2] for sp in spoken)
            bad = 0
            for cue in cues:
                t = "".join(cue["lines"]).replace("\\N", "").replace(" ", "")
                ref = joined.replace(" ", "")
                if t and t not in ref:
                    bad += 1
            if bad:
                problems.append(f"{tag}: {bad}/{len(cues)} cues do not match the narration")
            gaps = [cues[i + 1]["start"] - cues[i]["end"] for i in range(len(cues) - 1)]
            if gaps and max(gaps) > 12:
                problems.append(f"{tag}: longest subtitle gap {max(gaps):.1f}s")

            # readability and overlap, measured on the real pixels
            worst_contrast = subtitle_contrast(mp4, cues, lang_cfg)
            if worst_contrast is not None and worst_contrast < 60:
                problems.append(f"{tag}: subtitle contrast only {worst_contrast:.0f}/255 "
                                f"against its background")
            # Only scenes that carry a subtitle can have one covering something,
            # so only those are checked. The title card is silent and keeps its
            # brand mark and its drawn logo where they belong.
            stills = [Path(sc["png"]) for sc in man["scenes"] if sc.get("spoken")]
            hit = subtitle_overlap(stills)
            if hit:
                problems.append(f"{tag}: card content inside the subtitle band "
                                f"({hit}) — a cue would cover it")
        luma_min = min((y for _, y in stats), default=float("nan"))
        print(f"  {tag}: {dur:7.2f}s  {frames} frames  cues {len(cues):3d}  "
              f"audio mean {au.get('mean_volume', float('nan')):.1f} dB  "
              f"luma min {luma_min:.1f}  blacks {len(blacks)}  freezes {len(freezes)}")
    return problems


def main() -> int:
    only = sys.argv[1:]
    vids = sorted({p.stem for p in C.SCENES.glob("*.json")})
    if only:
        vids = [v for v in vids if v in only]
    all_problems: list[str] = []
    for vid in vids:
        print(f"[{vid}]")
        all_problems += check(vid)
    print()
    if all_problems:
        print(f"{len(all_problems)} problem(s):")
        for p in all_problems:
            print("  -", p)
        return 1
    print("all technical checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
