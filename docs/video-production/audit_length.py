#!/usr/bin/env python3
"""Exact length from the synthesised audio: no estimation.

Reads each video's audio.json and reports the real timeline, so a version that
will not fit its target window is caught before anything is rendered.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib import config as C

TARGETS = {"01-research": (8.0, 9.0), "02-everyday": (5.0, 8.0),
           "03-technical": (8.0, 9.0), "04-teaching": (8.0, 10.0)}


def main() -> int:
    bad = 0
    for f in sorted(C.SCENES.glob("*.json")):
        meta = json.loads(f.read_text(encoding="utf-8"))
        vid = meta["vid"]
        lo, hi = TARGETS.get(vid, (0, 999))
        print(f"[{vid}] target {lo:.0f}-{hi:.0f} min")
        for lang in ("zh", "en"):
            p = C.BUILD / vid / lang / "audio.json"
            if not p.exists():
                print(f"  {lang}: no audio yet")
                continue
            a = json.loads(p.read_text(encoding="utf-8"))
            spoken = sum(s["audio"]["duration"] for s in a["scenes"])
            n = len(a["scenes"])
            total = C.TITLE_HOLD + C.SCENE_MIN + sum(
                max(C.SCENE_MIN, s["audio"]["duration"] + C.SCENE_PAD) for s in a["scenes"])
            m = total / 60
            flag = "" if lo <= m <= hi else "   <-- OUT OF RANGE"
            if flag:
                bad += 1
            need = ""
            if m > hi:
                over = total - hi * 60
                need = f"  cut ~{over:.0f}s (~{over / C.LANGS[lang].cps:.0f} chars)"
            print(f"  {lang}: spoken {spoken:6.1f}s  scenes {n}  total {total:6.1f}s "
                  f"= {m:5.2f} min{flag}{need}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
