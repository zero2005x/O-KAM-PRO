#!/usr/bin/env python3
"""Scene loading, per-language visual resolution, and validation.

Pass-2 schema
-------------
Each scene carries one visual per language:

    "scene": {
      "sid": "five",
      "chapter": {"zh": "...", "en": "..."},
      "zh": ["...narration..."],
      "en": ["...narration..."],
      "visual": {
        "kind": "chain",
        "data": { "reveal": "auto" },       # layout only, language independent
        "zh": { "title": "...", "steps": [...] },
        "en": { "title": "...", "steps": [...] }
      }
    }

`data` carries layout tokens that never need translating; the renderer receives
`data` merged with one language block, so a scene may override a layout token per
language and everything a viewer reads lives inside a language block.

Validation refuses to load an English scene whose visual still contains CJK,
apart from an explicit allow-list. That check exists because the first delivery
shipped English narration over Chinese cards and nothing in the pipeline
noticed.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import config as C

REQUIRED = ("sid", "chapter", "zh", "en", "visual")
LANGS = ("zh", "en")

# CJK ranges, including the full-width punctuation block.
CJK = re.compile(r"[\u3400-\u9fff\u3000-\u303f\uff00-\uffef]")

# Deliberately allowed in English visuals: the project's own brand mark, which is
# the same on both language versions. Anything else must be a term the scene
# itself translates on screen, and must be listed here so the exception is
# visible in review rather than hidden in the code.
ALLOWED_EN_CJK = (
    "O-KAM Pro · 雲瞳 CloudIris",
)

# The placeholder used where a value would otherwise be shown. Deliberately
# shaped nothing like a real identifier, so it cannot be mistaken for one by a
# reader or by the privacy scan.
REDACTION_TOKEN = "‹redacted›"


class SceneError(ValueError):
    pass


def resolve(visual: dict, lang: str) -> dict:
    """The visual as the renderer needs it: layout merged with one language."""
    block = visual.get(lang)
    if not isinstance(block, dict) or not block:
        raise SceneError(f"visual has no {lang!r} block")
    out = {"kind": visual["kind"]}
    out.update(visual.get("data") or {})
    out.update(block)
    return out


def _untranslated(blob: str) -> list[str]:
    """CJK fragments in an English visual that are not an allowed exception."""
    hits: list[str] = []
    for m in CJK.finditer(blob):
        window = blob[max(0, m.start() - 30):m.start() + 30]
        if any(allowed in window for allowed in ALLOWED_EN_CJK):
            continue
        hits.append(window)
    return hits


def validate_visual(vid: str, sid: str, visual: dict) -> None:
    if "kind" not in visual:
        raise SceneError(f"{vid}/{sid}: visual has no kind")
    for lang in LANGS:
        block = visual.get(lang)
        if not isinstance(block, dict) or not block:
            raise SceneError(f"{vid}/{sid}: visual missing the {lang!r} block")
        if lang == "en":
            hits = _untranslated(json.dumps(block, ensure_ascii=False))
            if hits:
                raise SceneError(
                    f"{vid}/{sid}: English visual contains untranslated text "
                    f"({hits[0]!r}). Translate the card, or add the term to "
                    f"ALLOWED_EN_CJK in lib/scenes.py with its translation shown "
                    f"on screen.")


def load(path: Path) -> tuple[dict, list[C.Scene]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    for key in ("vid", "title", "topic", "youtube"):
        if key not in data:
            raise SceneError(f"{path.name}: missing {key!r}")
    vid = data["vid"]
    scenes: list[C.Scene] = []
    seen: set[str] = set()
    for i, raw in enumerate(data["scenes"]):
        for key in REQUIRED:
            if key not in raw:
                raise SceneError(f"{path.name}: scene {i} missing {key!r}")
        sid = raw["sid"]
        if sid in seen:
            raise SceneError(f"{path.name}: duplicate sid {sid!r}")
        seen.add(sid)
        validate_visual(vid, sid, raw["visual"])
        for lang in LANGS:
            if not isinstance(raw[lang], list) or not raw[lang]:
                raise SceneError(f"{path.name}: scene {sid} has no {lang} narration")
            if not (raw.get("chapter") or {}).get(lang):
                raise SceneError(f"{path.name}: scene {sid} has no {lang} chapter label")
            scenes.append(C.Scene(
                sid=sid,
                chapter=raw["chapter"][lang],
                narration=list(raw[lang]),
                visual=resolve(raw["visual"], lang),
                lang=lang,
                vid=vid,
                note=raw.get("note", ""),
            ))
    return data, scenes


def estimated_duration(scene: C.Scene) -> float:
    """Audio length estimate used to place scenes before synthesis runs.

    Mirrors what `tts.assemble_scene_audio` will actually produce: the spoken
    text, one inter-sentence pause per sentence, a fixed lead-in and tail, and
    the hold after the narration.
    """
    lang = C.LANGS[scene.lang]
    chars = sum(len(s) for s in scene.narration)
    spoken = chars * lang.cps
    if scene.narration:
        spoken += C.GAP_MEAN * len(scene.narration)   # inter-sentence pauses
    return spoken + C.LEAD_IN + C.TAIL_OUT + C.SCENE_PAD


def assign_timeline(scenes: list[C.Scene]) -> float:
    """Set scene.start / scene.dur and return the total length."""
    t = 0.0
    for sc in scenes:
        sc.start = round(t, 3)
        t += max(C.SCENE_MIN, sc.dur if sc.dur > 0 else estimated_duration(sc))
    return round(t, 3)
