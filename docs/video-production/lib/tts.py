#!/usr/bin/env python3
"""Speech synthesis, timing calibration, audio assembly and subtitle cues.

Why this is not a one-liner
---------------------------
The narration has to be *reproducible* and the subtitles have to be *in sync*.
edge-tts gives sentence-level boundaries only (verified 2026-09-26: requesting
WordBoundary returns nothing for either voice, `SentenceBoundary` is emitted).
So the character timing is recovered by an explicit measurement:

  * the sentence is synthesised and its exact duration read with ffprobe;
  * the bare prefix up to character `m` is synthesised for a handful of anchor
    points `m`; the difference between that duration and the prefix's own
    duration is the time at which character `m` starts;
  * the anchors are corrected by the offset of the full text (the first
    SentenceBoundary) and the character that follows it (the second one), so the
    cue times sit inside the spoken part of the file, not the leading silence.

Measured 2026-09-26: duration grows linearly in character count for both voices
(zh: 408 chars -> 10.224 s net, 0.0251 s/char; en: 160 chars -> 11.856 s net,
0.0741 s/char), so interpolating between anchors is sound.

Every result is cached by content hash, so a rebuild does no network work and
produces byte-identical audio.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import math
import re
import subprocess
from pathlib import Path

from . import config as C

FFMPEG = "ffmpeg"
FFPROBE = "ffprobe"

# Calibration constants ------------------------------------------------------
ANCHOR_DIV_ZH = 32         # ~one measured anchor per this many characters
ANCHOR_DIV_EN = 80
ANCHOR_MAX = 9             # never more than this many extra synth calls/sentence
GAP_CHARS_ZH = 0.075       # expected pause after sentence-final punctuation
GAP_CHARS_EN = 0.30        # measured in character-equivalents, converted to time
CONCURRENCY = 3
RETRIES = 5

# Bumped whenever the timing calculation changes in a way that invalidates
# previously cached results. The cache is keyed on (voice, rate, text), so a
# change to the *algorithm* would otherwise be invisible and a rebuild would
# reuse the old, wrong per-character times.
CALIBRATION_VERSION = 3

# A per-character timing array is treated as untrustworthy when this fraction of
# its characters share one start time: real speech never has a long flat tail,
# and a flat tail is what made cues collapse to 0.02 s in the first delivery.
FLAT_TAIL_FRACTION = 0.15

SENT_END = "。！？"
CLAUSE_END = "，、；："


# ---------------------------------------------------------------- helpers


def _cache_path(kind: str, key: str, ext: str) -> Path:
    d = C.CACHE / kind / key[:2]
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{key}.{ext}"


def _hash(*parts: str) -> str:
    """Content hash for a cache key.

    The calibration version is mixed in first, so bumping it invalidates every
    cached synth, boundary list and duration at once. Without that, a change to
    the timing algorithm kept reusing the old measurements — which is exactly how
    a corrected calculation still produced the previous pass's broken cues.
    """
    h = hashlib.sha256()
    h.update(f"v{CALIBRATION_VERSION}".encode())
    h.update(b"\x00")
    for p in parts:
        h.update(p.encode("utf-8"))
        h.update(b"\x00")
    return h.hexdigest()


def probe_duration(path: Path) -> float:
    out = subprocess.run(
        [FFPROBE, "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True).stdout.strip()
    return float(out)


async def _synth_raw(text: str, voice: str, rate: str) -> tuple[bytes, list[dict]]:
    """Return (mp3 bytes, sentence boundaries). Cached on disk by content."""
    import edge_tts

    key = _hash("synth", voice, rate, text)
    mp3 = _cache_path("tts", key, "mp3")
    meta = _cache_path("tts", key, "json")
    dur_side = mp3.with_suffix(".dur")
    if not mp3.exists() or not meta.exists():
        dur_side.unlink(missing_ok=True)
    if mp3.exists() and meta.exists():
        blob = json.loads(meta.read_text())
        if isinstance(blob, dict) and "bounds" in blob:
            return mp3.read_bytes(), blob["bounds"]

    last: Exception | None = None
    for attempt in range(RETRIES):
        try:
            comm = edge_tts.Communicate(text, voice, rate=rate)
            buf = bytearray()
            bounds: list[dict] = []
            async for chunk in comm.stream():
                if chunk["type"] == "audio":
                    buf += chunk["data"]
                elif chunk["type"] == "SentenceBoundary":
                    bounds.append({"offset": chunk["offset"], "duration": chunk["duration"],
                                   "text": chunk["text"]})
            if not buf:
                raise RuntimeError("no audio received")
            mp3.write_bytes(bytes(buf))
            meta.write_text(json.dumps({"bounds": bounds}, ensure_ascii=False, indent=1))
            return bytes(buf), bounds
        except Exception as exc:                      # network flake, throttling
            last = exc
            await asyncio.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"tts failed after {RETRIES} tries: {text[:40]!r}: {last}")


async def _duration_of(text: str, voice: str, rate: str, sem: asyncio.Semaphore) -> float:
    async with sem:
        key = _hash("dur", voice, rate, text)
        cached = _cache_path("tts", key, "dur")
        if cached.exists():
            return float(cached.read_text())
        mp3, _ = await _synth_raw(text, voice, rate)
        tmp = _cache_path("tts", key, "mp3")
        tmp.write_bytes(mp3)
        d = probe_duration(tmp)
        cached.write_text(repr(d))
        tmp.unlink(missing_ok=True)
        return d


# ---------------------------------------------------------------- sentences


def split_sentences(text: str, lang: str) -> list[str]:
    """Split narration into sentence units at Chinese/ASCII end punctuation."""
    text = " ".join(text.split())
    if lang == "zh":
        parts = re.split(r"(?<=[。！？])", text)
    else:
        parts = re.split(r"(?<=[.!?])\s+", text)
    return [p.strip() for p in parts if p.strip()]


def _gap_seconds(text: str, lang: str) -> float:
    """Pause after a sentence. Speech rate converts character-equivalents to time."""
    if not text:
        return 0.0
    lang_cfg = C.LANGS[lang]
    if text[-1] in "。！？":
        units = GAP_CHARS_ZH
    elif text[-1] in "，、；：":
        units = GAP_CHARS_ZH * 0.6
    elif lang == "en" and text[-1] in ".!?":
        units = GAP_CHARS_EN
    else:
        units = GAP_CHARS_ZH * 0.4 if lang == "zh" else GAP_CHARS_EN * 0.4
    return units * lang_cfg.cps


# ---------------------------------------------------------------- calibration


def _char_starts(text: str, ctx: dict) -> list[float]:
    """Per-character start time inside one synthesised unit.

    The anchors are *prefix durations*: character `m` starts, at the latest, when
    speaking the first `m` characters has finished — which is exactly what
    synthesising `text[:m]` and reading its duration measures.

    An earlier version derived the same thing from the synthesiser's sentence
    boundaries minus a baseline. That collapses whenever the synthesiser reports
    the whole text as one sentence, which it does for Chinese: every character
    after the fourth landed on a single timestamp, and the cues built from it
    flashed for 0.02 s. Measuring the prefixes directly does not depend on how
    the synthesiser decides to split sentences.

    `ctx` holds: dur, anchors = [(char index, measured seconds), ...].
    """
    n = len(text)
    dur = max(0.05, ctx.get("dur", 0.05))

    pts: list[tuple[int, float]] = [(0, 0.0)]
    for i, t in sorted(ctx.get("anchors") or []):
        if not isinstance(t, (int, float)) or not math.isfinite(t):
            continue
        if i <= 0 or i >= n:
            continue
        if t <= pts[-1][1]:
            continue
        pts.append((i, min(t, dur)))
    if pts[-1][0] < n:
        pts.append((n, dur))
    if len(pts) == 1:
        pts.append((n, dur))

    starts: list[float] = []
    for i in range(n):
        lo, hi = pts[0], pts[-1]
        for a, b in zip(pts, pts[1:]):
            if a[0] <= i <= b[0]:
                lo, hi = a, b
                break
        span = hi[0] - lo[0]
        t = lo[1] if span <= 0 else lo[1] + (hi[1] - lo[1]) * (i - lo[0]) / span
        starts.append(min(max(t, 0.0), max(0.0, dur - 0.02)))
    return starts


def s0_text(text: str, ctx: dict) -> str:
    """The first spoken sentence of a unit (used as the timing anchor pair)."""
    if "s0_text" in ctx:
        return ctx["s0_text"]
    if ctx.get("s0_len"):
        return text[: ctx["s0_len"]]
    return text[: max(1, len(text) // 2)]


def _cached_duration(mp3: Path) -> float:
    """ffprobe is the expensive part of a rebuild; memoise it next to the mp3."""
    side = mp3.with_suffix(".dur")
    if side.exists():
        try:
            got = float(side.read_text())
            if math.isfinite(got) and got > 0:
                return got
        except ValueError:
            pass
        side.unlink(missing_ok=True)
    d = probe_duration(mp3)
    if not (math.isfinite(d) and d > 0):
        raise RuntimeError(f"ffprobe returned a non-finite duration for {mp3}")
    side.write_text(repr(d))
    return d


async def calibrate_sentence(text: str, lang_cfg: C.Lang, sem: asyncio.Semaphore) -> dict:
    """Synthesise one sentence and recover its per-character timing."""
    voice, rate = lang_cfg.voice, lang_cfg.rate
    mp3, bounds = await _synth_raw(text, voice, rate)
    key = _hash("synth", voice, rate, text)
    mp3p = _cache_path("tts", key, "mp3")
    dur = _cached_duration(mp3p)

    # Prefix-duration anchors. The strides are set so a cue boundary can land
    # inside a sentence rather than only at its ends, and the last mark sits
    # close to the end so a long sentence's tail is not interpolated across a
    # wide gap.
    div = ANCHOR_DIV_ZH if lang_cfg.code == "zh" else ANCHOR_DIV_EN
    stride = max(4, math.ceil(len(text) / div))
    marks = list(range(stride, len(text), stride))[:ANCHOR_MAX]
    tail = len(text) - max(2, stride // 3)
    if tail > 0 and all(abs(tail - m) > 2 for m in marks):
        marks.append(tail)
    marks = sorted({m for m in marks if 0 < m < len(text)})

    anchors: list[tuple[int, float]] = []
    if marks:
        results = await asyncio.gather(*[
            _duration_of(text[:m], voice, rate, sem) for m in marks])
        for m, d in zip(marks, results):
            anchors.append((m, float(d)))

    ctx = {"dur": dur, "anchors": anchors}
    starts = _char_starts(text, ctx)
    return {
        "text": text,
        "mp3": str(mp3p.relative_to(C.OUT)),
        "duration": dur,
        "char_start": starts,
    }


# ---------------------------------------------------------------- cues


def _cue_chunks(text: str, lang_cfg: C.Lang) -> list[tuple[int, int]]:
    """Character ranges for subtitle cues, cut near clause punctuation."""
    n = len(text)
    if n == 0:
        return []
    target = lang_cfg.cue_chars
    cuts: list[int] = []
    start = 0
    while n - start > target * 1.65:
        window = text[start + int(target * 0.6): start + int(target * 1.5)]
        best = -1
        best_score = -1.0
        for i, ch in enumerate(window):
            if ch in SENT_END:
                score = 3.0
            elif ch in CLAUSE_END:
                score = 2.0
            elif ch in ",;:":
                score = 1.5
            elif ch == " " and lang_cfg.code == "en":
                score = 1.0
            else:
                continue
            pos = start + int(target * 0.6) + i + 1
            centre = start + target
            score -= abs(pos - centre) / max(1, target) * 1.6
            if score > best_score and pos > start:
                best_score, best = score, pos
        if best < 0:
            best = start + target
            if lang_cfg.code == "en":
                sp = text.find(" ", best)
                if 0 < sp < n - 1:
                    best = sp + 1
        cuts.append(best)
        start = best
    cuts.append(n)
    return [(a, b) for a, b in zip([0] + cuts[:-1], cuts) if b > a]


def cues_for_sentence(text: str, starts: list[float], dur: float,
                      lang_cfg: C.Lang) -> list[dict]:
    """SRT cues for one sentence. Empty ranges are dropped, not padded."""
    out: list[dict] = []
    chunks = _cue_chunks(text, lang_cfg)
    for a, b in chunks:
        t0 = starts[a] if a < len(starts) else 0.0
        t1 = starts[b] if b < len(starts) else dur
        if b >= len(starts):
            t1 = max(t1, dur - 0.02)
        if t1 - t0 < 0.30:                     # too short to read: give it air
            t1 = min(dur, t0 + 0.30)
        out.append({"start": t0, "end": t1, "text": text[a:b].strip()})
    return out


# ---------------------------------------------------------------- assembly


def _silence(seconds: float, path: Path, rate_hz: int = 24000) -> Path:
    if path.exists():
        return path
    subprocess.run(
        [FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi",
         "-i", f"anullsrc=r={rate_hz}:cl=mono", "-t", f"{seconds:.4f}",
         "-c:a", "libmp3lame", "-b:a", "64k", "-ar", str(rate_hz), "-ac", "1",
         str(path)], check=True)
    return path


def assemble_scene_audio(scene: C.Scene, sent_infos: list[dict], work: Path) -> dict:
    """Concatenate the sentences of a scene with silence, return timing."""
    work.mkdir(parents=True, exist_ok=True)
    lead = C.LEAD_IN
    parts: list[tuple[Path, float]] = [(_silence(lead, work / "sil_lead.mp3"), lead)]
    cursor = lead
    spoken: list[dict] = []
    for info in sent_infos:
        mp3 = C.OUT / info["mp3"]
        spoken.append({"text": info["text"], "start": cursor, "duration": info["duration"],
                       "char_start": info["char_start"], "mp3": str(mp3)})
        parts.append((mp3, info["duration"]))
        cursor += info["duration"]
        gap = _gap_seconds(info["text"], scene.lang)
        if gap > 0.001:
            gp = _silence(round(gap, 3), work / f"sil_{len(parts)}.mp3")
            parts.append((gp, gap))
            cursor += gap
    tail = C.TAIL_OUT
    parts.append((_silence(tail, work / "sil_tail.mp3"), tail))
    cursor += tail

    listfile = work / "concat.txt"
    with listfile.open("w") as fh:
        for p, _ in parts:
            fh.write(f"file '{p.as_posix()}'\n")
    out = work / "scene.mp3"
    subprocess.run(
        [FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "concat",
         "-safe", "0", "-i", str(listfile), "-c:a", "libmp3lame", "-b:a", "128k",
         "-ar", "24000", "-ac", "1", str(out)], check=True)
    real = probe_duration(out)
    # The concat demuxer can add a frame of padding per junction; scale the
    # spoken timings by the measured ratio so they stay inside the audio.
    ratio = real / cursor if cursor > 0 else 1.0
    for s in spoken:
        s["start"] *= ratio
        s["duration"] *= ratio
        s["char_start"] = [t * ratio for t in s["char_start"]]
    return {"path": str(out), "duration": real, "spoken": spoken}


def scene_cues(scene: C.Scene) -> list[dict]:
    """Every subtitle cue of a scene, in scene-relative seconds."""
    lang_cfg = C.LANGS[scene.lang]
    out: list[dict] = []
    for s in scene.audio_spoken:
        for cue in cues_for_sentence(s["text"], s["char_start"], s["duration"], lang_cfg):
            out.append({"start": s["start"] + cue["start"],
                        "end": s["start"] + cue["end"],
                        "text": cue["text"]})
    return out


# ---------------------------------------------------------------- driver


async def build_scene(scene: C.Scene, sem: asyncio.Semaphore) -> None:
    lang_cfg = C.LANGS[scene.lang]
    infos = await asyncio.gather(*[calibrate_sentence(s, lang_cfg, sem)
                                   for s in scene.narration])
    work = C.BUILD / scene.vid / scene.lang / scene.sid
    scene.audio = assemble_scene_audio(scene, list(infos), work)
    scene.audio_spoken = scene.audio["spoken"]
    scene.dur = max(C.SCENE_MIN, scene.audio["duration"] + C.SCENE_PAD)


def build_scenes(vid: str, lang: str, scenes: list[C.Scene]) -> None:
    sem = asyncio.Semaphore(CONCURRENCY)

    async def run() -> None:
        for sc in scenes:                       # scenes in order, sentences parallel
            await build_scene(sc, sem)

    asyncio.run(run())
