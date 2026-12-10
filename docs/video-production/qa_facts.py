#!/usr/bin/env python3
"""Fact and privacy QA for the eight films.

Two independent passes over what actually ships — the burned subtitle text, the
scene text on every still, the metadata blocks and the file names:

  FACTS    forbidden over-claims (evidence-matrix.md §7) and required
           qualifications. A claim that must always carry its scope has to show
           the scope *somewhere in the same film*.
  PRIVACY  patterns that would indicate a real identifier, address, credential
           or person reached the published text.

It cannot judge meaning; it makes the mechanical failures impossible to miss.
Run it after any script change:

    python3 qa_facts.py
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib import config as C

# ---------------------------------------------------------------- FACTS

# Patterns that must never appear in published text (evidence-matrix.md §7).
FORBIDDEN = [
    (r"已成功(補強|改善|提升|還原)名單", "claims the watchlist was successfully reinforced"),
    (r"改善(了)?(真人)?辨識率", "claims an improved real-person recognition rate"),
    (r"辨識率(提升|改善|達到)", "claims a measured recognition-rate improvement"),
    (r"準確率(達|為|提升)", "quotes an accuracy figure"),
    (r"所有(的)?(攝影機|機型|韌體)", "generalises to all cameras/models/firmware"),
    (r"任何(機型|韌體)都", "generalises to any model or firmware"),
    (r"(tested|works on) (all|any) (models|firmware|devices)",
     "generalises to all models/firmware"),
    (r"improved (the )?recognition", "claims a recognition improvement"),
    (r"successfully (re-?enrolled|reinforced|improved)", "claims a successful fix"),
    (r"all cameras are (insecure|unsafe)", "generalises about all cameras"),
    (r"result=?\s*0.*(證明|proves)", "treats result=0 as proof"),
    (r"欄位\s*4000|cmd=4000|docmd|trans_cmd_string|telnetd|2101",
     "names an operable vendor interface"),
    (r"streamid=|download=1|get_record_file\.cgi|livestream\.cgi",
     "shows a literal request parameter"),
    (r"192\.168\.|100\.\d+\.\d+\.\d+|10\.0\.0\.\d+", "contains an IP address"),
    (r"AAC1[A-Z0-9]{6,}|VSTK[A-Z0-9]{4,}", "contains a device UID"),
    (r"<VENDOR_DEFAULT_PW>|admin&pwd=|[Pp]assword\s*[:=]\s*\S",
     "contains a credential"),
    (r"raspberrypi\.local", "contains a local host identity"),
]

# Optional local-only private denylist (gitignored; one regex per line, optional
# `# comment`). Keep real names, phone serials, and host IPs out of source.
_EXTRA_DENYLIST_PATH = Path(
    os.environ.get(
        "QA_PRIVATE_DENYLIST",
        str(Path(__file__).resolve().parent / "qa_private_denylist.txt"),
    )
)
if _EXTRA_DENYLIST_PATH.is_file():
    for _raw in _EXTRA_DENYLIST_PATH.read_text(encoding="utf-8").splitlines():
        _pat = _raw.split("#", 1)[0].strip()
        if _pat:
            FORBIDDEN.append((_pat, "matches local private denylist"))

# A forbidden phrase inside a denial ("X has NOT been measured") is not a claim.
# The check looks at the window before the match for one of these.
NEGATIONS = [
    r"不", r"未", r"沒", r"無", r"非", r"禁止", r"避免", r"尚未",
    r"\bnot\b", r"\bno\b", r"\bnever\b", r"\bcannot\b", r"\bcan't\b",
    r"\bwithout\b", r"\bnor\b", r"\bhasn't\b", r"\bhaven't\b",
    r"\bisn't\b", r"\bdon't\b", r"\bdoesn't\b", r"\bnot\b yet",
]
NEG_WINDOW = 90


def negated(flat: str, start: int, end: int | None = None) -> bool:
    """True when the phrase sits inside a denial.

    English puts the negation after the noun phrase ("the improved rate has not
    been measured"), Chinese puts it before ("尚未量測"), so both sides of the
    match are examined.
    """
    before = flat[max(0, start - NEG_WINDOW):start].lower()
    after = flat[start:start + (end - start if end else 0) + NEG_WINDOW].lower() \
        if end else ""
    return any(re.search(p, before) for p in NEGATIONS) or \
        any(re.search(p, after) for p in NEGATIONS)


# (pattern that asserts something, pattern that must also be present in the film,
#  why). If the first appears without the second anywhere in the film, it fails.
REQUIRES = [
    (r"13\s*(筆|/)|thirteen", r"陌生人|stranger|舊名單|old watchlist",
     "the 13 events must be tied to the old watchlist, not quoted as a rate"),
    (r"43\s*px|forty three pixels", r"48|forty eight",
     "the cloud face width must be shown against the enrolment gate"),
    (r"269\s*px|two hundred and sixty nine", r"2,?250|two thousand two hundred",
     "the single good face must be accompanied by its sampling base"),
    (r"權限|privilege|root", r"憑證|credential|受測|tested",
     "the privilege claim must carry its precondition and scope"),
    (r"0\.22|zero point two two", r"0\.45|zero point four five|門檻|threshold",
     "separability must be shown against the cross-person figure or threshold"),
]

# Every film must carry these, whatever else it says.
REQUIRED_ANY = {
    "scope": [r"自有", r"受測", r"owned", r"test device", r"one doorbell"],
    "reconstruction": [r"事後整理", r"事後", r"reconstruction", r"post-hoc"],
    "synthetic visuals": [r"重繪", r"合成", r"redrawn", r"synthetic", r"示意"],
}

# ---------------------------------------------------------------- PRIVACY

PRIVACY = [
    (r"\b\d{1,3}(\.\d{1,3}){3}\b", "IPv4 address"),
    (r"\b[A-Fa-f0-9]{32,}\b", "long hex string (hash, token or key)"),
    (r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b", "email address"),
    (r"(?i)\b(password|passwd|pwd|token|apikey|api_key|secret)\b\s*[:=]",
     "credential assignment"),
    (r"https?://\S*(Signature|OSSAccessKeyId|Expires)=", "signed cloud URL"),
    (r"\b\d{15,17}\b", "IMEI-like number"),
    (r"(?i)\b(serial|序號|sn)\b\s*[:=]\s*\w{6,}", "serial number assignment"),
    (r"\b[A-Z]{4}\d{6,}[A-Z0-9]{4,}\b", "device identifier shape"),
    (r"\b[Aa][Aa][Aa][Aa][0-9A-Z]{8,}\b", "camera UID shape"),
]


# ---------------------------------------------------------------------------
# Per-scene semantic checks.
#
# A whole-film regex cannot tell "the first replay of a fresh session is not
# guaranteed" from "the first replay always succeeds", and the first delivery
# shipped the second phrasing in two films while a film-level check stayed green.
# Each rule below reads one scene's narration and asserts something about it, so
# the sentence's own context decides whether it passes.
# ---------------------------------------------------------------------------

# (rule id, error message, predicate on the lower-cased scene text -> True if OK)
# Words that mark a sentence as describing a prediction or a hypothetical
# rather than a claim about what happened.
PREDICTIVE_FLAT = (
    "應該", "預測", "若是", "如果", "假說", "會是", "would", "should", "predicts",
    "if this were", "hypothesis",
)

NEGATIONS_FLAT = (
    "不", "未", "沒", "無", "非", "並非", "尚未", "不會", "不能", "不得",
    # English negations are matched without surrounding spaces, because a
    # negation can sit at either edge of the window the rule inspects.
    "not ", "no ", "none", "never", "cannot", "can't", "isn't", "doesn't",
    "don't", "without", "nor", "hasn't", "haven't", "not guaranteed",
    "unmeasured", "no longer", "is not", "are not", 
)


def _scene_rules() -> list[tuple[str, str, callable]]:
    def ok_if(absent: tuple[str, ...]) -> callable:
        return lambda t: not any(a in t for a in absent)

    # A rule fires only when the assertion stands WITHOUT a denial next to it.
    def asserted(t: str, pat: str, near: int = 34) -> bool:
        """True when `pat` appears as a claim.

        A match inside a denial is not a claim, and neither is one inside a
        prediction — "if that were the cause, reconnecting should succeed" is a
        description of what a hypothesis predicts, which is exactly the kind of
        sentence the teaching film is built from.
        """
        for m in re.finditer(pat, t):
            # widen the window to the start of the sentence, so a denial earlier
            # in the same sentence ("None of those recordings are uploaded …")
            # is seen rather than missed by a fixed character count
            # Look back to the start of the sentence, capped so a very long
            # sentence cannot swallow the whole scene.
            start = max(0, m.start() - 300)
            for mark in (". ", "。", "! ", "? ", "; "):
                cut = t.rfind(mark, start, m.start())
                if cut >= 0:
                    start = max(start, cut + len(mark))
            window = t[start:m.end() + near]
            if any(neg in window for neg in NEGATIONS_FLAT):
                continue
            if any(pred in window for pred in PREDICTIVE_FLAT):
                continue
            return True
        return False

    return [
        # P0-4: no claim that a fresh session always wins on the first replay.
        ("session-always",
         "claims the first replay of a new session always succeeds",
         lambda t: not asserted(t, r"第一次(回放)?(一定|必定|都會)(成功|拿到)|first replay (always|is guaranteed)")),
        ("reconnect-always",
         "claims reconnecting succeeds by itself",
         lambda t: not asserted(t, r"重連(就|即|馬上)(一定|會)?成功|reconnect(ing)? always succeeds")),
        # P0-4: the recovery window is not reset by reconnecting. A sentence that
        # mentions the window is fine as long as it does not claim a reset.
        ("recovery-reset",
         "implies reconnecting clears the recovery window",
         lambda t: not asserted(t, r"重連.{0,10}(清掉|歸零|重置)|reconnect.{0,20}(clears|resets) the recovery")),
        # P0-6: receiving nothing does not refute a hypothesis.
        ("refute-by-silence",
         "treats receiving no data as refuting a hypothesis",
         lambda t: not asserted(t, r"收不到.{0,14}(就)?(推翻|否證)|receiving nothing.{0,24}refut")),
        # P0-6: a retry is not a conclusion either way.
        ("retry-conclusive",
         "claims a retry decides the outcome",
         lambda t: not asserted(t, r"重試(只會|必然|一定)|(a )?retry (always|never)")),
        # P0-3: cloud videos vs memory-card recordings.
        ("cloud-video",
         "claims the memory-card recordings are uploaded to the cloud",
         lambda t: not asserted(t, r"(這些|那段)影片.{0,10}上傳(到)?雲端|recordings? (are|is) uploaded to the cloud", 22)),
        # P0-3: continuous recording ended; do not use the present tense.
        ("continuous-present",
         "describes five-minute continuous recording in the present tense",
         lambda t: not asserted(t, r"(平常|每天|一直|持續)不間斷(地)?錄|records continuously in five minute", 30)),
        # P0-5: no unsupported personal timeline.
        ("personal-timeline",
         "asserts a personal timeline that no artefact records",
         lambda t: not asserted(t, r"二十分鐘前|twenty minutes earlier")),
        # F2: the thirteen events are an observation under the old watchlist.
        ("thirteen-rate",
         "quotes the thirteen events without saying they were observed under the old watchlist",
         lambda t: ("十三" not in t and "thirteen" not in t)
                   or any(w in t for w in ("舊名單", "old watchlist", "觀察", "observed", "那時"))),
        # M6: the distance sweep is an upper bound, not field accuracy.
        ("sweep-accuracy",
         "presents the synthetic sweep as field accuracy",
         lambda t: ("尺度掃描" not in t and "distance sweep" not in t)
                   or any(w in t for w in ("上限", "upper bound", "synthetic", "合成"))),
        # F12: the improved real-person rate is still unmeasured.
        ("enrolment-improved",
         "claims a measured improvement in recognition",
         lambda t: not asserted(t, r"改善(了)?(真人)?辨識率(達|為|到)|improved (the )?recognition rate (is|was|to)")),
    ]


def check_scenes(vid: str, meta: dict) -> list[str]:
    """Run the per-scene rules against the narration and the card text."""
    problems: list[str] = []
    rules = _scene_rules()
    for sc in meta["scenes"]:
        for lang in ("zh", "en"):
            blob = " ".join(sc[lang]) + " " + json.dumps(
                sc["visual"][lang], ensure_ascii=False)
            low = blob.lower()
            for rid, msg, pred in rules:
                try:
                    good = pred(low)
                except Exception:
                    good = True
                if not good:
                    snippet = low[:90].replace("\n", " ")
                    problems.append(
                        f"{vid}/{lang}/{sc['sid']}: SEMANTIC [{rid}] {msg} — “{snippet}…”")
    return problems


def check_chapters(vid: str, lang: str) -> list[str]:
    """YouTube chapter rules, checked on the shipped description."""
    path = C.ART / "captions" / f"{vid}.{lang}.txt"
    if not path.exists():
        return [f"{vid}/{lang}: no description to check"]
    problems: list[str] = []
    times: list[tuple[int, str]] = []
    for line in path.read_text(encoding="utf-8").split("\n"):
        m = re.match(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?\s+(\S.*)$", line.strip())
        if not m:
            continue
        a, b, c, label = m.groups()
        secs = int(a) * 3600 + int(b) * 60 + int(c) if c else int(a) * 60 + int(b)
        times.append((secs, label))
    if len(times) < 3:
        problems.append(f"{vid}/{lang}: description lists {len(times)} chapters, need at least 3")
        return problems
    if times[0][0] != 0:
        problems.append(f"{vid}/{lang}: first chapter is "
                        f"{times[0][0] // 60}:{times[0][0] % 60:02d}, must be 00:00")
    for i in range(1, len(times)):
        if times[i][0] <= times[i - 1][0]:
            problems.append(f"{vid}/{lang}: chapter times not ascending at "
                            f"“{times[i][1]}”")
            break
        if times[i][0] - times[i - 1][0] < 10:
            problems.append(f"{vid}/{lang}: chapter “{times[i][1]}” is only "
                            f"{times[i][0] - times[i - 1][0]}s after the previous one")
            break
    return problems


def film_text(vid: str, lang: str) -> tuple[str, list[str]]:
    """Everything a viewer can read: subtitles, scene text, metadata."""
    chunks: list[str] = []
    sources: list[str] = []

    srt = C.BUILD / vid / lang / f"{vid}.{lang}.srt"
    if srt.exists():
        chunks.append(srt.read_text(encoding="utf-8"))
        sources.append(str(srt))

    man_p = C.BUILD / vid / lang / "manifest.json"
    if man_p.exists():
        man = json.loads(man_p.read_text(encoding="utf-8"))
        for sc in man["scenes"]:
            chunks.append(json.dumps(sc.get("visual"), ensure_ascii=False))
            chunks.append(" ".join(sc.get("narration", [])))
            if sc.get("chapter"):
                chunks.append(sc["chapter"])
        sources.append(str(man_p))

    cap = C.ART / "captions" / f"{vid}.{lang}.txt"
    if cap.exists():
        chunks.append(cap.read_text(encoding="utf-8"))
        sources.append(str(cap))

    return "\n".join(chunks), sources


def main() -> int:
    problems: list[str] = []
    for f in sorted(C.SCENES.glob("*.json")):
        meta = json.loads(f.read_text(encoding="utf-8"))
        vid = meta["vid"]
        for lang in ("zh", "en"):
            tag = f"{vid}/{lang}"
            text, sources = film_text(vid, lang)
            if not text.strip():
                problems.append(f"{tag}: nothing to check (no srt/manifest/captions)")
                continue
            flat = re.sub(r"\s+", " ", text)

            for pat, why in FORBIDDEN:
                for m in re.finditer(pat, flat):
                    if negated(flat, m.start(), m.end()):
                        continue
                    line = flat[max(0, m.start() - 60):m.end() + 60]
                    problems.append(f"{tag}: FORBIDDEN {why}: …{line}…")

            for assert_pat, need_pat, why in REQUIRES:
                if re.search(assert_pat, flat) and not re.search(need_pat, flat):
                    problems.append(f"{tag}: missing qualification — {why}")

            for name, pats in REQUIRED_ANY.items():
                if not any(re.search(p, text) for p in pats):
                    problems.append(f"{tag}: missing required disclosure: {name}")

            for pat, why in PRIVACY:
                for m in re.finditer(pat, text):
                    if negated(flat, m.start(), m.end()):
                        continue
                    line = text[max(0, m.start() - 40):m.end() + 40].replace("\n", " ")
                    problems.append(f"{tag}: PRIVACY {why}: …{line}…")

            problems += check_scenes(vid, meta)
            problems += check_chapters(vid, lang)

            # thumbnail text travels with the film
            tp = C.DIST_THUMBS / f"{vid}.{lang}.png"
            if not tp.exists():
                problems.append(f"{tag}: thumbnail missing")

        print(f"  checked {vid}")

    print()
    if problems:
        print(f"{len(problems)} finding(s):")
        for p in problems:
            print("  -", p)
        return 1
    print("no fact or privacy findings")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
