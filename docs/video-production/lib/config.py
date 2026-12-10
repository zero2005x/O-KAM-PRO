#!/usr/bin/env python3
"""Configuration, paths, brand tokens and language profile for the video build.

Central place for everything that must stay identical between the eight renders.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

# ---------------------------------------------------------------- paths

HERE = Path(__file__).resolve().parent.parent          # docs/video-production
REPO = HERE.parent.parent                              # repo root

# Large generated artefacts must not go into git. Override with OKAM_VIDEO_OUT.
OUT = Path(os.environ.get("OKAM_VIDEO_OUT", str(Path.home() / "okam-video-out"))).resolve()

BUILD = OUT / "build"          # per-video scene PNGs, audio, manifests
FINAL = OUT / "final"          # the eight deliverables (mp4 + srt)
CACHE = OUT / "cache"          # tts cache (content addressed)

# Small deliverables that must live with the documentation, in the repo.
ART = HERE                     # docs/video-production
DIST = ART / "dist"            # absolute paths recorded in BUILD.md / release checklist
DIST_FINAL = DIST / "final"    # symlink-free mirrors of the eight mp4 + srt
DIST_THUMBS = ART / "thumbnails"

SCENES = HERE / "scenes"
FONTS = HERE / "fonts"

W, H = 1920, 1080
FPS = 30

# ---------------------------------------------------------------- brand

BG_TOP = (9, 14, 26)
BG_BOTTOM = (14, 20, 38)
INK = (232, 240, 250)
INK_DIM = (150, 168, 194)
INK_FAINT = (104, 122, 150)
CYAN = (34, 226, 216)
PURPLE = (150, 92, 240)
AMBER = (240, 176, 74)
RED = (232, 92, 96)
GREEN = (78, 202, 138)
CARD = (20, 28, 48)
CARD_LINE = (40, 54, 84)
WHITE = (255, 255, 255)

FONT_TC = {400: FONTS / "NotoSansTC-400.ttf", 700: FONTS / "NotoSansTC-700.ttf"}
FONT_LATIN = {
    400: Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    700: Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
}
FONT_MONO = {
    400: Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"),
    700: Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"),
}

BRAND = "O-KAM Pro  ·  雲瞳 CloudIris"
DISCLAIMER_ZH = "自有受測裝置 · 單一門鈴 × 單一手機 · 非通用結論"
DISCLAIMER_EN = "Own test device only · one doorbell × one phone · not a general result"

# ---------------------------------------------------------------- languages


@dataclass(frozen=True)
class Lang:
    code: str            # zh / en
    label: str           # 繁體中文 / English
    voice: str
    rate: str
    font_key: str        # historical label; both languages render with the TC face
    disclaimer: str
    cps: float           # characters per second, measured 2026-09-26 (see notes)
    cue_chars: int       # target characters per subtitle cue
    line_chars: int      # max characters per subtitle line
    suffix: str

    def srt_name(self, vid: str) -> str:
        return f"{vid}.{self.code}.srt"


ZH = Lang(
    code="zh",
    label="繁體中文",
    voice="zh-TW-HsiaoChenNeural",
    rate="-4%",
    font_key="tc",
    disclaimer=DISCLAIMER_ZH,
    # measured 2026-09-26 on this script's own sentences: 144 chars -> 32.90 s
    cps=0.2285,
    cue_chars=16,
    line_chars=13,
    suffix="zh",
)

EN = Lang(
    code="en",
    label="English",
    voice="en-US-AriaNeural",
    rate="-4%",
    font_key="latin",
    disclaimer=DISCLAIMER_EN,
    # measured 2026-09-26 on this script's own sentences: 406 chars -> 30.00 s
    cps=0.0739,
    cue_chars=40,
    line_chars=34,
    suffix="en",
)

LANGS = {"zh": ZH, "en": EN}

# ---------------------------------------------------------------- timing

GAP_MEAN = 0.34        # mean inter-sentence pause measured 2026-09-26
CUE_MIN = 0.9          # shortest cue that may stand on its own, in seconds
CUE_MAX = 7.0          # longest cue; anything longer is split at a boundary
FOOTER_TOP = 0          # set below: the header carries brand + scope, so the
                        # whole bottom band belongs to the subtitle
SUB_SAFE_BOTTOM = 1040  # px; below this nothing may be drawn except the subtitle
SUB_SAFE_TOP = 872      # px; no scene content may be drawn below this line
LEAD_IN = 0.7          # silence before the first spoken sentence of a scene
TAIL_OUT = 1.1         # silence after the last spoken sentence of a scene
SCENE_MIN = 3.6        # shortest a scene may stay on screen
SCENE_PAD = 1.6        # extra hold after narration ends, before the next scene
TITLE_HOLD = 3.8       # the opening title card, no narration


@dataclass
class Scene:
    """One scene of one language version."""

    sid: str
    chapter: str
    narration: list[str]
    visual: dict
    lang: str
    vid: str = ""
    note: str = ""
    audio: dict = field(default_factory=dict)          # filled by tts.py
    audio_spoken: list[dict] = field(default_factory=list)
    start: float = 0.0
    dur: float = 0.0
    frames: int = 0


def out_dirs() -> None:
    for d in (OUT, BUILD, FINAL, CACHE, CACHE / "tts", CACHE / "anchor"):
        d.mkdir(parents=True, exist_ok=True)
