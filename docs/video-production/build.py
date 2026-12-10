#!/usr/bin/env python3
"""O-KAM Pro video set — build driver.

    python3 build.py list
    python3 build.py estimate                 # durations from the text, no network
    python3 build.py tts                      # synthesise + time the narration
    python3 build.py render                   # scene PNGs + thumbnails
    python3 build.py captions                 # SRT + YouTube chapter text
    python3 build.py assemble                 # mp4 (needs the other stages)
    python3 build.py all                      # everything, in order
    python3 build.py one <vid> [stages...]

Everything lands outside git under $OKAM_VIDEO_OUT (default ~/okam-video-out)
except the small text deliverables, the thumbnails and BUILD.md.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import captions as CAP
from lib import config as C
from lib import render as R
from lib import scenes as S
from lib import thumbnail as TH
from lib import tts as T
from lib import video as V
from lib.style import font_for
from lib import style as ST


# ---------------------------------------------------------------- helpers


def scene_files() -> list[Path]:
    return sorted(C.SCENES.glob("*.json"))


def load_video(path: Path):
    meta, scene_list = S.load(path)
    return meta, scene_list


def lang_scenes(all_scenes: list[C.Scene], lang: str) -> list[C.Scene]:
    return [s for s in all_scenes if s.lang == lang]


def title_scene(meta: dict, lang: str) -> C.Scene:
    spec = meta["title_card"][lang]
    return C.Scene(
        sid="title", chapter=meta["chapter_label"][lang], narration=[],
        visual={"kind": "title", **spec}, lang=lang, vid=meta["vid"],
        note="opening card, no narration",
    )


def end_scene(meta: dict, lang: str) -> C.Scene:
    spec = meta["end_card"][lang]
    return C.Scene(
        sid="end", chapter=meta["chapter_label"][lang], narration=[],
        visual={"kind": "end", **spec}, lang=lang, vid=meta["vid"],
        note="closing card, no narration",
    )


def clip_times(scene: C.Scene, steps: list[int]) -> list[tuple[int, float, float]]:
    """(reveal limit, start, duration) for each still of one scene.

    The spoken part of the scene is shared out in proportion to the words of the
    sentences each step covers, so a still changes when its sentence is being
    spoken rather than on a fixed cadence. The lead-in and the tail hold belong
    to the first and last still respectively, which keeps the scene's total
    length exactly what the timeline promised.
    """
    spoken = scene.audio_spoken or []
    body_start = spoken[0]["start"] if spoken else 0.0
    body_end = (spoken[-1]["start"] + spoken[-1]["duration"]) if spoken else scene.dur
    body_end = min(body_end, scene.dur)
    lead = max(0.0, body_start)
    tail = max(0.0, scene.dur - body_end)

    if not spoken or len(steps) == 1:
        return [(steps[0] if steps else 0, 0.0, scene.dur)]

    # distribute the sentences across the reveal steps, in order
    n = len(spoken)
    groups: list[list[int]] = [[] for _ in steps]
    for i in range(n):
        groups[min(len(steps) - 1, (i * len(steps)) // n)].append(i)

    weights = []
    for g in groups:
        w = sum(sum(len(ch) for ch in [sp["text"]]) for sp in (spoken[i] for i in g))
        weights.append(max(0.05, w))
    total_w = sum(weights)

    out: list[tuple[int, float, float]] = []
    cursor = 0.0
    for k, (limit, w) in enumerate(zip(steps, weights)):
        start = cursor
        dur = (body_end - body_start) * (w / total_w)
        if k == 0:
            start = 0.0
            dur += lead
        if k == len(steps) - 1:
            dur += tail
        out.append((limit, start, dur))
        cursor = start + dur
    # absorb rounding so the shots sum to the scene exactly
    drift = scene.dur - sum(d for _, _, d in out)
    if abs(drift) > 1e-6:
        limit, st, d = out[-1]
        out[-1] = (limit, st, d + drift)
    return out


def youtube_chapters(meta: dict, seq: list[C.Scene], lang: str) -> list[str]:
    """Chapter lines for the description.

    YouTube requires the first timestamp to be 00:00, at least three chapters,
    ascending order, and each chapter at least ten seconds long. The opening
    card is the first chapter, so the film's own opening is the 00:00 mark.
    """
    marks: list[tuple[float, str]] = []
    for sc in seq:
        label = meta["chapter_label"][lang] if sc.sid == "end" else sc.chapter
        if marks and marks[-1][1] == label:
            continue
        marks.append((sc.start, label))
    if not marks:
        return []
    # The title card carries the film's own opening chapter, not the closing
    # label: labelling the first second "Closing" was a real defect of the first
    # delivery, visible in all eight descriptions.
    opening = meta["opening_label"][lang]
    marks[0] = (0.0, opening)

    # enforce a ten-second minimum by absorbing a too-close mark into the next
    kept: list[tuple[float, str]] = []
    for i, (t, label) in enumerate(marks):
        if kept and (t - kept[-1][0]) < 10.0 and i != len(marks) - 1:
            continue
        kept.append((t, label))

    def ts(t: float) -> str:
        mm, ss = divmod(int(t), 60)
        return f"{mm:02d}:{ss:02d}"

    return [f"{ts(t)} {label}" for t, label in kept]


def load_audio(meta: dict, all_scenes: list[C.Scene]) -> None:
    """Attach the synthesised audio (duration + spoken timings) to the scenes.

    Required by anything that has to agree with the published timeline: the
    frame counts, the subtitles and the YouTube chapters all derive from it.
    """
    for lang in ("zh", "en"):
        p = C.BUILD / meta["vid"] / lang / "audio.json"
        if not p.exists():
            continue
        data = json.loads(p.read_text(encoding="utf-8"))
        by_sid = {s["sid"]: s for s in data["scenes"]}
        for sc in all_scenes:
            if sc.lang != lang:
                continue
            got = by_sid.get(sc.sid)
            if not got:
                continue
            sc.audio = got["audio"]
            sc.audio_spoken = got["audio"].get("spoken", [])
            sc.dur = got["dur"]


def timeline_for(meta: dict, all_scenes: list[C.Scene], lang: str,
                 use_audio: bool) -> list[C.Scene]:
    """Title card, the scenes, closing card — with frame-exact boundaries."""
    seq = [title_scene(meta, lang)] + lang_scenes(all_scenes, lang) + [end_scene(meta, lang)]
    frame_cursor = 0
    for i, sc in enumerate(seq):
        if sc.sid == "title":
            target = C.TITLE_HOLD
        elif sc.sid == "end":
            target = max(C.SCENE_MIN, sc.dur if sc.dur > 0 else C.SCENE_MIN)
        elif use_audio and sc.audio:
            target = max(C.SCENE_MIN, sc.audio["duration"] + C.SCENE_PAD)
        else:
            target = S.estimated_duration(sc)
        # Round the boundary, not the length, so the frames add up exactly.
        end_frame = frame_cursor + max(int(C.SCENE_MIN * C.FPS), round(target * C.FPS))
        sc.start = round(frame_cursor / C.FPS, 4)
        sc.dur = round((end_frame - frame_cursor) / C.FPS, 4)
        sc.frames = end_frame - frame_cursor
        frame_cursor = end_frame
    total = round(frame_cursor / C.FPS, 4)
    return seq


# ---------------------------------------------------------------- stages


def narration_hash(seq: list[C.Scene]) -> str:
    """Content hash of the narration, so a text edit cannot be missed.

    The first two passes of this pipeline keyed the tts stage on the *existence*
    of audio.json, which meant an edited script kept the old durations and the
    old audio: the rebuilt film looked fine and was simply the previous film.
    Hashing the narration makes that impossible.
    """
    import hashlib
    h = hashlib.sha256()
    h.update(f"calibration-v{T.CALIBRATION_VERSION}".encode())
    for sc in seq:
        h.update(sc.sid.encode())
        for sent in sc.narration:
            h.update(sent.encode("utf-8"))
            h.update(b"\x00")
    return h.hexdigest()


def stage_tts(meta: dict, all_scenes: list[C.Scene], force: bool) -> None:
    for lang in ("zh", "en"):
        seq = lang_scenes(all_scenes, lang)
        out = C.BUILD / meta["vid"] / lang / "audio.json"
        want = narration_hash(seq)
        if out.exists() and not force:
            try:
                have = json.loads(out.read_text(encoding="utf-8")).get("narration_hash")
            except Exception:
                have = None
            if have == want:
                print(f"  tts {meta['vid']}/{lang}: cached")
                continue
            print(f"  tts {meta['vid']}/{lang}: narration changed, re-synthesising")
        t0 = time.time()
        T.build_scenes(meta["vid"], lang, seq)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({
            "vid": meta["vid"], "lang": lang,
            "narration_hash": want,
            "scenes": [{"sid": s.sid, "dur": s.dur, "audio": s.audio} for s in seq],
        }, ensure_ascii=False, indent=1), encoding="utf-8")
        spoken = sum(s.audio["duration"] for s in seq)
        print(f"  tts {meta['vid']}/{lang}: {spoken:.1f}s spoken in {time.time() - t0:.0f}s")


def stage_prepare(meta: dict, all_scenes: list[C.Scene], force: bool = False) -> None:
    """Freeze the timeline: frame counts, per-scene PNG, audio and cue files.

    Idempotent and cheap to re-run: a scene whose PNG is already on disk with the
    same timeline is reused, so this stage can be called before any later stage
    without re-rendering the whole video.
    """
    load_audio(meta, all_scenes)
    for lang in ("zh", "en"):
        seq = timeline_for(meta, all_scenes, lang, use_audio=True)
        work = C.BUILD / meta["vid"] / lang
        work.mkdir(parents=True, exist_ok=True)
        manifest = {"vid": meta["vid"], "lang": lang,
                    "total": round(sum(s.frames for s in seq) / C.FPS, 4),
                    "total_frames": sum(s.frames for s in seq),
                    "scenes": []}
        previous = {}
        man_path = work / "manifest.json"
        if man_path.exists():
            try:
                old = json.loads(man_path.read_text(encoding="utf-8"))
                previous = {x["sid"]: x for x in old.get("scenes", [])}
            except Exception:
                previous = {}
        for sc in seq:
            # One still per reveal step: the card builds up while the narration
            # runs, instead of one picture holding for forty seconds.
            steps = R.reveal_steps(sc)
            clips = clip_times(sc, steps)
            shots = []
            for k, (limit, cstart, cdur) in enumerate(clips):
                png = work / f"{sc.sid}-r{k}.png"
                old = previous.get(sc.sid, {}).get("shots", [])
                stale = (force or not png.exists() or k >= len(old)
                         or abs(old[k].get("dur", -1) - cdur) > 0.02
                         or old[k].get("limit") != limit)
                if stale:
                    R.render_scene(sc, png, limit)
                shots.append({"limit": limit, "start": round(cstart, 4),
                              "dur": round(cdur, 4),
                              "frames": max(1, int(round(cdur * C.FPS))),
                              "png": str(png)})
            png = work / f"{sc.sid}.png"
            audio = None
            if sc.audio and sc.audio.get("path"):
                audio = Path(sc.audio["path"])
            manifest["scenes"].append({
                "sid": sc.sid, "chapter": sc.chapter, "start": sc.start,
                "dur": sc.dur, "frames": sc.frames, "png": str(png),
                "shots": shots,
                "audio": str(audio) if audio else None,
                "narration": sc.narration,
                "spoken": sc.audio_spoken if sc.audio else [],
                # the whole visual spec, not just its kind: the storyboard
                # generator reads the on-screen text from here, and keeping one
                # copy means the storyboard cannot describe a different screen
                # than the one that was rendered
                "visual": sc.visual,
                "note": sc.note,
            })
        man_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"  prepare {meta['vid']}/{lang}: {manifest['total']:.1f}s "
              f"({manifest['total_frames']} frames, {len(seq)} scenes)")


def stage_captions(meta: dict, all_scenes: list[C.Scene]) -> None:
    load_audio(meta, all_scenes)
    for lang in ("zh", "en"):
        seq = timeline_for(meta, all_scenes, lang, use_audio=True)
        work = C.BUILD / meta["vid"] / lang
        srt = work / f"{meta['vid']}.{lang}.srt"
        last = CAP.write_srt(seq, C.LANGS[lang], srt)
        cues = CAP.load_srt(srt)
        lines = youtube_chapters(meta, seq, lang)
        (work / "chapters.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"  captions {meta['vid']}/{lang}: {len(cues)} cues, "
              f"last ends {last:.1f}s, chapters {len(lines)} "
              f"(first {lines[0].split()[0]})")


def joined_ref(work: Path) -> Path:
    """The concatenated, subtitle-free picture that the slices are cut from."""
    return work / "video.mp4"


def srt_for(work: Path, meta: dict, lang: str) -> Path:
    return work / f"{meta['vid']}.{lang}.srt"


def stage_concat(meta: dict, all_scenes: list[C.Scene]) -> None:
    """Join the plain scene stills into the subtitle-free picture.

    Kept as its own stage because `stage_assemble` cuts subtitle slices out of
    this file: the picture has to exist before any slice can be burned.
    """
    load_audio(meta, all_scenes)
    for lang in ("zh", "en"):
        work = C.BUILD / meta["vid"] / lang
        man = json.loads((work / "manifest.json").read_text(encoding="utf-8"))
        segs: list[Path] = []
        for sc in man["scenes"]:
            seg = work / f"seg-{sc['sid']}.mp4"
            want = sc["frames"]
            png = Path(sc["png"])
            # prepare writes one still per reveal step; the base still is the
            # fully revealed card, which is what the subtitle-free master uses.
            if not png.exists():
                shots = sc.get("shots") or []
                if not shots:
                    raise RuntimeError(f"{meta['vid']}/{lang}/{sc['sid']}: no still")
                png.write_bytes(Path(shots[-1]["png"]).read_bytes())
            stale = not seg.exists() or V.frame_count(seg) != want \
                or seg.stat().st_mtime < png.stat().st_mtime
            if stale:
                V.segment_frames(png, want, seg, preset="ultrafast")
            segs.append(seg)
        joined = joined_ref(work)
        V.concat_segments(segs, joined, work, man["total_frames"])
        if not V.has_video(joined):
            raise RuntimeError(f"concatenated picture lost video: {joined}")
        print(f"  concat {meta['vid']}/{lang}: "
              f"{V.frame_count(joined)} frames -> {joined}")


def stage_assemble(meta: dict, all_scenes: list[C.Scene]) -> None:
    load_audio(meta, all_scenes)
    for lang in ("zh", "en"):
        work = C.BUILD / meta["vid"] / lang
        man = json.loads((work / "manifest.json").read_text(encoding="utf-8"))
        if not joined_ref(work).exists():
            stage_concat(meta, all_scenes)
        srt = srt_for(work, meta, lang)
        assert srt.exists(), f"missing srt for {meta['vid']}/{lang}"
        segs: list[Path] = []
        rebuilt = 0
        master = work / "video-subs.mp4"
        frame_cursor = 0
        cuts: list[tuple[Path, int, int]] = []
        for sc in man["scenes"]:
            shots = sc.get("shots") or [{"limit": 0, "dur": sc["dur"],
                                         "frames": sc["frames"], "png": sc["png"]}]
            for k, shot in enumerate(shots):
                clip = work / f"clip-{sc['sid']}-{k}.mp4"
                want = max(1, int(round(shot["dur"] * C.FPS)))
                cuts.append((clip, frame_cursor, want))
                frame_cursor += want

        # One burn for the whole picture, then frame-exact slices. Burning each
        # slice separately meant seeking first, and a seek rebases the timeline so
        # libass put every cue `start` seconds late.
        need_master = not master.exists() or master.stat().st_mtime < srt.stat().st_mtime
        if need_master:
            V.burn_master(joined_ref(work), srt, master, C.LANGS[lang],
                          man["total_frames"])
            for clip, _, _ in cuts:
                clip.unlink(missing_ok=True)
            rebuilt += 1
        if not V.has_video(master):
            raise RuntimeError(f"subtitle burn lost the picture: {master}")

        for clip, first, want in cuts:
            have = V.frame_count(clip) if clip.exists() else None
            if have != want or clip.stat().st_mtime < master.stat().st_mtime:
                V.slice_frames(master, first, want, clip)
                rebuilt += 1
        segs = [clip for clip, _, _ in cuts]

        film = work / "film.mp4"
        V.concat_segments(segs, film, work, man["total_frames"])
        if not V.has_video(film):
            raise RuntimeError(f"concatenated picture lost video: {film}")
        got = V.frame_count(film)
        # The joins can add or drop a frame at a boundary; more than two means
        # the timeline has drifted from the picture, which the subtitle file
        # depends on.
        if got is not None and abs(got - man["total_frames"]) > 2:
            raise RuntimeError(f"picture frame count drifted: {film} "
                               f"({got} vs {man['total_frames']})")
        # audio: one input per scene, trimmed to exactly that scene's window.
        # Cards without narration (title, end) get generated silence so every
        # scene contributes exactly one segment and the timeline stays closed.
        inputs, chains, labels = [], [], []
        gap = work / "silence.mp3"
        if not gap.exists():
            V._run([V.FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", "2",
                    "-c:a", "libmp3lame", "-b:a", "96k", str(gap)])
        for sc in man["scenes"]:
            p = sc["audio"] or str(gap)
            inputs += ["-i", p]
            idx = len(inputs) // 2 - 1
            chains.append(
                f"[{idx}:a]aresample=24000,aformat=channel_layouts=mono,"
                f"apad,atrim=0:{sc['dur']:.4f},asetpts=N/SR/TB[a{idx}]")
            labels.append(f"[a{idx}]")
        graph = ";".join(chains) + ";" + "".join(labels) + \
            f"concat=n={len(labels)}:v=0:a=1[cat];[cat]loudnorm=I=-16:TP=-1.5:LRA=11[aout]"

        audio = work / "narration.wav"
        V._run([V.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", *inputs,
                "-filter_complex", graph, "-map", "[aout]",
                "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2",
                "-t", f"{man['total']:.4f}", str(audio)])

        final = C.FINAL / f"{meta['vid']}.{lang}.mp4"
        V.mux(film, audio, final, man["total"])
        if not V.has_both(final):
            raise RuntimeError(f"final file is missing a stream: {final} "
                               f"(has {sorted(V.kinds(final))})")
        d = V.duration(final)
        print(f"  assemble {meta['vid']}/{lang}: {d:.2f}s -> {final}")


def stage_thumbs(meta: dict, all_scenes: list[C.Scene]) -> None:
    C.DIST_THUMBS.mkdir(parents=True, exist_ok=True)
    for lang in ("zh", "en"):
        out = C.DIST_THUMBS / f"{meta['vid']}.{lang}.png"
        TH.render(meta, lang, out)
        print(f"  thumbnail {out.name}")


# ---------------------------------------------------------------- main


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["list", "estimate", "tts", "prepare", "render",
                                      "captions", "concat", "assemble", "thumbs",
                                      "all", "one"])
    ap.add_argument("args", nargs="*")
    ap.add_argument("--force", action="store_true",
                    help="ignore the tts cache and re-render every scene PNG")
    ap.add_argument("--videos", default="", help="comma separated vid list")
    ns = ap.parse_args()

    C.out_dirs()
    C.DIST_FINAL.mkdir(parents=True, exist_ok=True)
    files = scene_files()
    if ns.videos:
        want = {v.strip() for v in ns.videos.split(",") if v.strip()}
        files = [f for f in files if f.stem in want]
    if ns.stage == "list":
        for f in files:
            meta, scenes = load_video(f)
            zh = lang_scenes(scenes, "zh")
            print(f"{meta['vid']:24s} {len(zh):2d} scenes  {meta['title']['zh']}")
        return 0

    if ns.stage == "one":
        vid = ns.args[0]
        stages = ns.args[1:] or ["tts", "prepare", "captions", "concat",
                                 "assemble", "thumbs"]
        files = [f for f in files if f.stem == vid]
        if not files:
            print(f"no scene file for {vid}", file=sys.stderr)
            return 2
    else:
        stages = ["tts", "prepare", "captions", "concat", "assemble", "thumbs"] \
            if ns.stage == "all" else [ns.stage]

    for f in files:
        meta, scenes = load_video(f)
        print(f"[{meta['vid']}] {meta['title']['zh']}")
        if "estimate" in stages:
            for lang in ("zh", "en"):
                seq = timeline_for(meta, scenes, lang, use_audio=False)
                print(f"  estimate {lang}: {sum(s.frames for s in seq) / C.FPS:.0f}s "
                      f"({len(seq)} scenes)")
            continue
        if "tts" in stages:
            stage_tts(meta, scenes, ns.force)
        if "prepare" in stages or "render" in stages:
            stage_prepare(meta, scenes, ns.force)
        if "captions" in stages:
            stage_captions(meta, scenes)
        if "concat" in stages:
            stage_concat(meta, scenes)
        if "assemble" in stages:
            stage_assemble(meta, scenes)
        if "thumbs" in stages:
            stage_thumbs(meta, scenes)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
