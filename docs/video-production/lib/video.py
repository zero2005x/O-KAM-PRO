#!/usr/bin/env python3
"""Video assembly: stills -> segments -> one mp4 per video, with burned subtitles.

A scene's picture is a still, so every segment gets a small, deterministic
background drift (a slowly moving crop) before the fade. That keeps the frame
alive without inventing footage, and it costs one filter chain.

Subtitles are burned in with libass and the subtitles filter's `force_style`,
so the burned text is the same SRT file that ships beside the mp4.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from . import config as C

FFMPEG = "ffmpeg"
FFPROBE = "ffprobe"

# libass resolves fonts via fontconfig, and the two Noto Sans TC files in
# fonts/ are deliberately not installed system-wide. fontconfig needs an
# absolute directory, so the config is generated once per process with this
# checkout's real path; without it, burned subtitles fall back to a Latin face
# and every CJK character becomes an empty box.
_FONTCONF = C.OUT / "cache" / "fonts.conf"


def _ensure_fontconf() -> None:
    if _FONTCONF.exists() and str(C.FONTS) in _FONTCONF.read_text(encoding="utf-8"):
        return
    _FONTCONF.parent.mkdir(parents=True, exist_ok=True)
    _FONTCONF.write_text(
        '<?xml version="1.0"?>\n'
        '<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">\n'
        '<fontconfig>\n'
        '  <include ignore_missing="yes">/etc/fonts/fonts.conf</include>\n'
        f'  <dir>{C.FONTS}</dir>\n'
        '  <selectfont>\n'
        '    <rejectfont>\n'
        '      <pattern><patelt name="family"><string>Noto Sans TC</string></patelt></pattern>\n'
        '    </rejectfont>\n'
        '  </selectfont>\n'
        '</fontconfig>\n', encoding="utf-8")


_ensure_fontconf()
_ENV = dict(os.environ)
_ENV["FONTCONFIG_FILE"] = str(_FONTCONF)

# MarginV is kept small on purpose: the burned subtitle must sit below the
# scene's own content, and the `quiz`/`bullets` layouts put their last line
# around y=960. Both languages use the same face, because the Chinese version
# mixes CJK with Latin technical terms and the English version still shows CJK
# in the brand line and in quoted material.
# BorderStyle=4 is libass's opaque box: it guarantees contrast at 360 px wide
# without a heavy outline, and it is what the readability check measures.
# MarginV keeps the box inside the bottom safety band; the header carries every
# other piece of text, so nothing competes with the subtitle.
SUB_BOX_ALPHA = "&H26"          # ~15 % transparent, so the box is effectively opaque
SUB_STYLE_ZH = (
    "FontName=Noto Sans TC,FontSize=23,PrimaryColour=&H00FFFFFF,"
    "OutlineColour=&H00000000,BackColour=" + SUB_BOX_ALPHA + "000000,"
    "BorderStyle=4,Outline=0,Shadow=0,MarginV=26,MarginL=120,MarginR=120,"
    "Alignment=2,Spacing=0.4"
)
SUB_STYLE_EN = (
    "FontName=Noto Sans TC,FontSize=23,PrimaryColour=&H00FFFFFF,"
    "OutlineColour=&H00000000,BackColour=" + SUB_BOX_ALPHA + "000000,"
    "BorderStyle=4,Outline=0,Shadow=0,MarginV=26,MarginL=120,MarginR=120,"
    "Alignment=2,Spacing=0.2"
)


def _run(args: list[str]) -> None:
    p = subprocess.run(args, capture_output=True, text=True, env=_ENV)
    if p.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {' '.join(args[:8])}…\n{p.stderr[-2500:]}")


def escape_subs_path(p: Path) -> str:
    """The subtitles filter needs ':' and '\\' escaped even inside quotes."""
    s = p.as_posix()
    return s.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def segment_frames(png: Path, frames: int, out: Path, drift: float = 0.012,
                   preset: str = "veryfast") -> None:
    """Frame-exact variant. Frame counts are the timeline's source of truth."""
    frames = max(1, int(frames))
    # zoompan on a slightly upscaled still: drift is 1.2 % of the frame width
    z = f"1+{drift}*on/{frames}"
    vf = (f"scale={int(C.W * 1.06)}:-2,"
          f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
          f":d={frames}:s={C.W}x{C.H}:fps={C.FPS},format=yuv420p")
    _run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-loop", "1",
          "-i", str(png), "-frames:v", str(frames), "-r", str(C.FPS),
          "-vf", vf, "-c:v", "libx264", "-preset", preset, "-crf", "20",
          "-pix_fmt", "yuv420p", "-g", "60", "-movflags", "+faststart", str(out)])


def concat_segments(segs: list[Path], out: Path, work: Path,
                    total_frames: int | None = None) -> None:
    """Join the scene segments without re-encoding.

    The concat demuxer adds about one frame per junction because the segments'
    time bases differ, so the exact length is enforced explicitly: a film whose
    picture is one second longer than its timeline would drift out of step with
    its own subtitles and chapter marks.
    """
    lst = work / "segments.txt"
    lst.write_text("".join(f"file '{s.as_posix()}'\n" for s in segs))
    cmd = [FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "concat",
           "-safe", "0", "-i", str(lst), "-c", "copy"]
    if total_frames:
        cmd += ["-frames:v", str(int(total_frames))]
    _run(cmd + [str(out)])


def burn_master(video: Path, srt: Path, out: Path, lang: C.Lang,
                frames: int | None = None, preset: str = "veryfast") -> None:
    """Burn the SRT into the whole picture, once, with no timeline offset.

    Two earlier designs burned each reveal slice separately, seeking into the
    picture first. Both were wrong for the same reason: `-ss` rebases the output
    timestamps to zero, so libass renders every cue `start` seconds too late —
    a cue belonging at 216 s appeared at 116 s in a slice that began at 100 s.
    Burning the whole film in one pass keeps the subtitle timeline identical to
    the film timeline, and the slices are then cut from it without re-encoding.
    """
    style = SUB_STYLE_ZH if lang.code == "zh" else SUB_STYLE_EN
    vf = f"subtitles='{escape_subs_path(srt)}':force_style='{style}'"
    cmd = [FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", str(video),
           "-vf", vf]
    if frames:
        cmd += ["-frames:v", str(int(frames))]
    cmd += ["-c:v", "libx264", "-preset", preset, "-crf", "20",
            "-pix_fmt", "yuv420p", "-profile:v", "high", "-level", "4.1",
            "-g", "30", "-keyint_min", "15", "-sc_threshold", "0",
            "-movflags", "+faststart", str(out)]
    _run(cmd)


def slice_frames(master: Path, first: int, count: int, out: Path) -> None:
    """Write one frame-exact slice of the master.

    `select` filters on frame numbers, so the slice is exact however the
    container's keyframe index behaves; `-ss` on this material was measured
    returning a frame from a completely different part of the film. One process
    per slice is deliberate: batching every slice of a film into a single ffmpeg
    call produced zero-byte files at around 160 outputs, and a film has more
    slices than that.
    """
    last = first + count - 1
    out.parent.mkdir(parents=True, exist_ok=True)
    # `select` alone, with `-vsync 0` so the encoder keeps every selected frame.
    # Two additions that look harmless both lose frames on this material:
    # `-frames:v` truncated 114 frames to 96, and `setpts=N/FRAME_RATE/TB`
    # re-timed them into duplicates that the muxer dropped. Measured, not guessed:
    # select 114 → select+setpts 96 → select+setpts+limit 96.
    _run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", str(master),
          "-vf", f"select='between(n\\,{first}\\,{last})'",
          "-vsync", "0", "-an", "-c:v", "libx264",
          "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
          "-profile:v", "high", "-level", "4.1",
          "-g", "30", "-sc_threshold", "0", "-movflags", "+faststart",
          "-f", "mp4", str(out)])
    if not out.exists() or out.stat().st_size == 0:
        raise RuntimeError(f"slice produced no data: {out}")


def burn_subs(video: Path, srt: Path, out: Path, lang: C.Lang,
              frames: int | None = None, preset: str = "veryfast") -> None:
    """Burn the shipping SRT into the picture, once.

    Doing this before the mux means the picture is encoded exactly once, which is
    both faster and cleaner than decode-encode-copy on the final step. `frames`
    pins the output to the timeline's frame count, so the re-encode cannot add or
    drop a frame and push the picture out of step with the subtitles.
    """
    style = SUB_STYLE_ZH if lang.code == "zh" else SUB_STYLE_EN
    vf = f"subtitles='{escape_subs_path(srt)}':force_style='{style}'"
    cmd = [FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", str(video),
           "-vf", vf]
    if frames:
        cmd += ["-frames:v", str(int(frames))]
    cmd += ["-c:v", "libx264", "-preset", preset, "-crf", "20",
            "-pix_fmt", "yuv420p", "-profile:v", "high", "-level", "4.1",
            "-g", "60", "-keyint_min", "30", "-sc_threshold", "0",
            "-movflags", "+faststart", str(out)]
    _run(cmd)


def mux(video: Path, audio: Path, out: Path, total: float) -> None:
    """Attach the narration: encode audio once, copy the picture through."""
    _run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
          "-i", str(video), "-i", str(audio),
          "-map", "0:v:0", "-map", "1:a:0",
          "-c:v", "copy",
          "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2",
          "-t", f"{total:.3f}", "-movflags", "+faststart", str(out)])


def poster(png: Path, out: Path) -> None:
    _run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", str(png),
          "-frames:v", "1", "-c:v", "png", str(out)])


def probe(path: Path) -> dict:
    import json
    p = subprocess.run(
        [FFPROBE, "-v", "error", "-print_format", "json", "-show_format",
         "-show_streams", str(path)], capture_output=True, text=True, check=True)
    return json.loads(p.stdout)


def duration(path: Path) -> float:
    return float(probe(path)["format"]["duration"])


def kinds(path: Path) -> set[str]:
    """The set of stream types the file actually carries."""
    p = subprocess.run(
        [FFPROBE, "-v", "error", "-show_entries", "stream=codec_type",
         "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    return {line.strip() for line in p.stdout.split("\n") if line.strip()}


def has_video(path: Path) -> bool:
    """True when the file carries a picture.

    A mux that silently loses the video produces a file that still plays as
    audio and still has a plausible size, so this is checked explicitly rather
    than inferred from an exit status.
    """
    return "video" in kinds(path)


def has_both(path: Path) -> bool:
    return {"video", "audio"} <= kinds(path)


def frame_count(path: Path) -> int | None:
    """Decoded frame count, or None when the container does not report one."""
    p = subprocess.run(
        [FFPROBE, "-v", "error", "-select_streams", "v:0", "-count_frames",
         "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, env=_ENV)
    out = p.stdout.strip()
    return int(out) if out.isdigit() else None
