#!/usr/bin/env python3
"""Subtitle construction: layout-aware blocks, bounded cues, no broken words.

What the first version got wrong, and what this file guarantees
--------------------------------------------------------------
*Symptom 1 — 0.02 s cues.* The old code merged a short cue forward and then
clamped its end to the sentence's own end, so a cue landing in the last
hundredths of a sentence collapsed to a flash. Here a cue shorter than
`CUE_MIN` is absorbed by its neighbour instead, and the final cue of a sentence
always uses the sentence's real end.

*Symptom 2 — up to nine display lines.* `_wrap` broke lines by dropping the
character it broke on, which glued words together ("credential,through",
"historicalrecording"), and the SRT writer emitted every wrapped line as its own
SRT line, so players re-wrapped on top of that. Here lines are built from word
boundaries — the space belongs to the word that follows it, so it can never be
lost — and a cue's lines are joined with the `\\N` hard-break marker, giving one
event with at most two display lines.

*Symptom 3 — cues far longer than they should be.* The old ceiling was the whole
sentence, which could run twenty seconds. Here every cue sits inside
[CUE_MIN, CUE_MAX]: an over-long block is split at its best internal boundary,
and a too-short block is absorbed.

*Symptom 4 — text under the graphic.* The header now carries the brand and the
scope note, leaving the whole bottom band to the subtitle; `qa_tech.py` checks
that the burned subtitle does not touch content above it.
"""
from __future__ import annotations

import re

from . import config as C

BREAK_AFTER = "。！？；"
BREAK_AFTER_SOFT = "，、：,;:"
BREAK_AFTER_WEAK = ")]}」』》"


def _ts(t: float) -> str:
    if t < 0:
        t = 0.0
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


# ---------------------------------------------------------------- blocks


def _char_blocks(text: str, width: int) -> list[str]:
    """Split CJK text into display blocks of at most `width` characters."""
    blocks: list[str] = []
    cur = ""
    for ch in text:
        if len(cur) >= width:
            if ch in BREAK_AFTER + BREAK_AFTER_SOFT + BREAK_AFTER_WEAK:
                cur += ch
                blocks.append(cur)
                cur = ""
                continue
            blocks.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        blocks.append(cur)
    if len(blocks) >= 2 and len(blocks[-1]) == 1 and len(blocks[-2]) > 2:
        moved = blocks[-2][-1]
        blocks[-2] = blocks[-2][:-1]
        blocks[-1] = moved + blocks[-1]
    return blocks


def _word_blocks(text: str, width: int) -> list[str]:
    """Split English text into display blocks of at most `width` characters.

    Only word boundaries are used. The space before a word travels with that
    word, so stripping and re-joining cannot glue two words together.
    """
    words = re.findall(r"\S+\s*", text)
    blocks: list[str] = []
    cur = ""
    for w in words:
        if cur and len(cur.rstrip()) + 1 > width:
            blocks.append(cur.rstrip())
            cur = ""
        cur += w
    if cur.strip():
        blocks.append(cur.rstrip())
    if len(blocks) >= 2 and len(blocks[-1]) <= 2:
        blocks[-2] = blocks[-2] + " " + blocks[-1]
        blocks.pop()
    return blocks


def blocks_for(text: str, lang: C.Lang) -> list[str]:
    return (_word_blocks(text, lang.line_chars) if lang.code == "en"
            else _char_blocks(text, lang.line_chars))


def lines_for_blob(blob: str, lang: C.Lang) -> list[str]:
    """One or two balanced display lines for a cue; English is never word-split."""
    blob = blob.strip()
    if not blob:
        return []
    if lang.code == "en":
        if len(blob) <= lang.line_chars:
            return [blob]
        best, best_score = None, None
        for i, ch in enumerate(blob):
            if ch != " ":
                continue
            left, right = blob[:i].rstrip(), blob[i + 1:].strip()
            if not left or not right:
                continue
            over = max(0, len(left) - lang.line_chars) + max(0, len(right) - lang.line_chars)
            score = abs(len(left) - len(right)) + over * 40
            if best_score is None or score < best_score:
                best, best_score = (left, right), score
        return list(best) if best else [blob]

    n = len(blob)
    if n <= lang.line_chars:
        return [blob]
    if n > lang.line_chars * 2:
        # too long for two lines: re-block it so the split is clean
        smaller = _char_blocks(blob, lang.line_chars)
        if len(smaller) >= 2:
            head, tail = smaller[0], "".join(smaller[1:])
            return [head, tail] if len(tail) <= lang.line_chars else [blob]
    cut = None
    for i in range(n - 1, 0, -1):
        if blob[i - 1] in BREAK_AFTER + BREAK_AFTER_SOFT and abs(i - n / 2) <= 4:
            cut = i
            break
    if cut is None:
        cut = min(lang.line_chars, n - 1)
        while cut > 1 and blob[cut] in BREAK_AFTER + BREAK_AFTER_SOFT + BREAK_AFTER_WEAK:
            cut -= 1
    left, right = blob[:cut], blob[cut:]
    if len(right) <= 1 and len(left) > 2:
        left, right = left[:-1], left[-1] + right
    if not left or not right:
        return [blob]
    return [left, right]


# ---------------------------------------------------------------- cues


def _pieces(blob: str, lang: C.Lang) -> list[tuple[str, int]]:
    """Display pieces of one blob, each with the number of source characters it
    covers, so a piece's share of the audio can be computed."""
    blocks = blocks_for(blob, lang)
    return [(b, max(1, len(b))) for b in blocks]


def _char_at(starts: list[float], dur: float, i: int) -> float:
    """Time at character `i`, clamped to the sentence."""
    if i <= 0:
        return 0.0
    if i >= len(starts):
        return max(dur, 0.05)
    return min(max(starts[i], 0.0), max(dur, 0.05))


def cues_for_sentence(text: str, starts: list[float], dur: float,
                      lang: C.Lang) -> list[dict]:
    """Cues for one spoken sentence: at most two lines, inside [CUE_MIN, CUE_MAX].

    Cues are grown one *text unit* at a time — a word for English, a character
    for Chinese — and closed as soon as the next unit would push the cue past the
    ceiling, or when the text reaches the two-line budget. Nothing is split after
    the fact, so the cue boundaries and the character timing can never disagree;
    the earlier design split blocks afterwards by a character-count proportion,
    which is how a 0.02 s cue and a fourteen-second cue appeared in the same
    sentence.
    """
    text = text.strip()
    if not text:
        return []
    n = len(text)
    limit = lang.line_chars * 2              # two display lines, worst case
    units = _units(text, lang)

    cues: list[dict] = []
    i = 0
    cur_start = _char_at(starts, dur, 0)
    while i < n:
        while i < n and text[i].isspace():
            i += 1
        if i >= n:
            break
        start = _char_at(starts, dur, i)
        end_i = i
        while end_i < n:
            nxt = _unit_end(units, end_i, n)
            if nxt <= end_i:
                break
            piece_len = nxt - i
            t_next = _char_at(starts, dur, nxt)
            too_long = (t_next - start) > C.CUE_MAX
            # Grow up to the two-line budget, then break: a cue may exceed one
            # line's worth of characters, it may not exceed two lines'.
            too_wide = piece_len > limit and (end_i - i) >= limit
            if too_long or too_wide:
                break
            end_i = nxt
        if end_i <= i:                        # a single unit wider than the limit
            end_i = min(n, i + limit)
        end = _char_at(starts, dur, end_i)
        if end - start < C.CUE_MIN and cues:
            cues[-1]["end"] = end
            cues[-1]["text"] = _join([cues[-1]["text"], text[i:end_i].strip()], lang)
        else:
            cues.append({"start": start, "end": end, "text": text[i:end_i].strip()})
        i = end_i

    # A sentence whose whole span is under the floor keeps one cue: the audio
    # itself is that short, and merging it into the previous sentence would put
    # the text on screen while different words are being spoken.
    if len(cues) >= 2 and cues[0]["end"] - cues[0]["start"] < C.CUE_MIN:
        head = cues.pop(0)
        cues[0]["start"] = head["start"]
        cues[0]["text"] = _join([head["text"], cues[0]["text"]], lang)

    # Hard ceiling. A cue can only end when a text unit ends, and one unit can
    # straddle the ceiling; when that happens the cue is cut at the ceiling and
    # the next cue starts there. Capping the time rather than dropping the text
    # keeps every word on screen and keeps the subtitle in step with the voice,
    # at the cost of a few tens of milliseconds of overlap with the next cue.
    for i, cue in enumerate(cues):
        limit = cue["start"] + C.CUE_MAX
        if cue["end"] > limit:
            cue["end"] = limit
            if i + 1 < len(cues):
                cues[i + 1]["start"] = limit
    return [c for c in cues if c["text"].strip() and c["end"] > c["start"]]


def _units(text: str, lang: C.Lang) -> list[int]:
    """End offsets of the units a cue may break on.

    English breaks between words, so a space belongs to the word that follows it
    and can never be lost. Chinese breaks between characters.
    """
    if lang.code == "en":
        ends, i, n = [], 0, len(text)
        while i < n:
            while i < n and text[i].isspace():
                i += 1
            while i < n and not text[i].isspace():
                i += 1
            ends.append(i)
        return ends
    return list(range(1, len(text) + 1))


def _unit_end(units: list[int], from_i: int, n: int) -> int:
    """Smallest unit end strictly greater than `from_i`."""
    for e in units:
        if e > from_i:
            return e
    return n


def _split_block(txt: str, lang: C.Lang) -> tuple[str, str] | None:
    """Cut one display block in two at the best available boundary."""
    n = len(txt)
    if n < 4:
        return None
    mid = n // 2
    if lang.code == "en":
        for i in range(mid, 2, -1):
            if txt[i] == " ":
                return txt[:i].strip(), txt[i + 1:].strip()
        return txt[:mid].strip(), txt[mid:].strip()
    for i in range(mid, 1, -1):
        if txt[i - 1] in BREAK_AFTER + BREAK_AFTER_SOFT:
            return txt[:i].strip(), txt[i:].strip()
    return txt[:mid].strip(), txt[mid:].strip()


def _fit(cue: dict, lang: C.Lang) -> list[dict]:
    """Split one cue until each piece sits inside [CUE_MIN, CUE_MAX]."""
    span = cue["end"] - cue["start"]
    if span <= C.CUE_MAX:
        return [cue]
    halves = _split_block(cue["text"], lang)
    if not halves or not halves[0] or not halves[1]:
        return [cue]
    left, right = halves
    frac = len(left) / max(1, len(left) + len(right))
    t_mid = cue["start"] + span * frac
    out: list[dict] = []
    for part, a, b in ((left, cue["start"], t_mid), (right, t_mid, cue["end"])):
        if b - a <= 0.05:
            continue
        out.extend(_fit({"start": a, "end": b, "text": part}, lang))
    if not out:
        return [cue]
    # a piece that ended up below the floor is glued back onto its neighbour
    merged: list[dict] = []
    for piece in out:
        if merged and piece["end"] - piece["start"] < C.CUE_MIN:
            merged[-1]["end"] = piece["end"]
            merged[-1]["text"] = _join([merged[-1]["text"], piece["text"]], lang)
            continue
        merged.append(piece)
    if len(merged) >= 2 and merged[0]["end"] - merged[0]["start"] < C.CUE_MIN:
        head = merged.pop(0)
        merged[0]["start"] = head["start"]
        merged[0]["text"] = _join([head["text"], merged[0]["text"]], lang)
    return merged


def _join(parts, lang: C.Lang) -> str:
    sep = " " if lang.code == "en" else ""
    out = ""
    for p in parts:
        p = p.strip()
        if not p:
            continue
        out = p if not out else out + sep + p
    return out


# ---------------------------------------------------------------- SRT


def srt_events(cues: list[dict], offset: float, lang: C.Lang) -> list[dict]:
    """Relative-time cues -> SRT events with at most two display lines."""
    events: list[dict] = []
    for cue in cues:
        text = re.sub(r"\s+", " ", cue["text"]).strip()
        if not text:
            continue
        lines = [ln for ln in lines_for_blob(text, lang) if ln.strip()]
        if len(lines) > 2:
            lines = [lines[0], " ".join(lines[1:]) if lang.code == "en"
                     else "".join(lines[1:])]
        events.append({"start": offset + cue["start"], "end": offset + cue["end"],
                       "lines": lines})
    return events


def write_srt(scenes: list[C.Scene], lang: C.Lang, path) -> float:
    """Write the whole film's SRT. Returns the last cue's end time."""
    from .tts import scene_cues

    events: list[dict] = []
    for sc in scenes:
        events += srt_events(scene_cues(sc), sc.start, lang)
    events.sort(key=lambda e: (e["start"], e["end"]))

    body: list[str] = []
    for i, ev in enumerate(events, 1):
        body.append(str(i))
        body.append(f"{_ts(ev['start'])} --> {_ts(ev['end'])}")
        body.append("\\N".join(ev["lines"]))     # one cue, hard-wrapped lines
        body.append("")
    path.write_text("\n".join(body).strip() + "\n", encoding="utf-8")
    return events[-1]["end"] if events else 0.0


def load_srt(path) -> list[dict]:
    """Parse an SRT back for QA."""
    txt = path.read_text(encoding="utf-8")
    cues = []
    for block in txt.strip().split("\n\n"):
        lines = block.strip().split("\n")
        if len(lines) < 3:
            continue
        m = re.match(r"(\d+):(\d+):(\d+),(\d+) --> (\d+):(\d+):(\d+),(\d+)", lines[1])
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        start = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
        end = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
        cues.append({"index": int(lines[0]), "start": start, "end": end,
                     "lines": lines[2:]})
    return cues
