#!/usr/bin/env python3
"""Length check from the text alone: no network, no rendering.

Used before synthesis to keep every version inside its target window, and by
`make docs` to refresh production-plan.md. See evidence-matrix.md for the
speech-rate measurement this relies on.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib import config as C
from lib import scenes as S

TARGETS = {
    "01-research": (8.0, 9.0),
    "02-everyday": (5.0, 8.0),
    "03-technical": (8.0, 9.0),
    "04-teaching": (8.0, 10.0),
}


def main() -> int:
    bad = 0
    print(f"{'video':14s} {'lang':5s} {'scenes':>6s} {'chars':>6s} {'est':>8s}  target")
    for f in sorted(C.SCENES.glob("*.json")):
        meta, all_scenes = S.load(f)
        lo, hi = TARGETS.get(meta["vid"], (0, 999))
        for lang in ("zh", "en"):
            seq = [s for s in all_scenes if s.lang == lang]
            chars = sum(len(x) for s in seq for x in s.narration)
            total = C.TITLE_HOLD + C.SCENE_MIN
            for s in seq:
                total += max(C.SCENE_MIN, S.estimated_duration(s))
            m = total / 60
            flag = "" if lo <= m <= hi else "  <-- OUT OF RANGE"
            if flag:
                bad += 1
            print(f"{meta['vid']:14s} {lang:5s} {len(seq):6d} {chars:6d} "
                  f"{m:6.2f}min  {lo:.0f}-{hi:.0f}{flag}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
