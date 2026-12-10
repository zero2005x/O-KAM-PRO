#!/usr/bin/env python3
"""YouTube metadata builder: titles, descriptions, chapters, tags.

Chapters come from the same scene boundaries that the video and the subtitles
use, so they cannot drift from the published file. Everything here is derived;
nothing is typed twice.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import build
from lib import config as C
from lib import scenes as S

FOOT = {
    "zh": (
        "── 範圍與限制 ──\n"
        "本片所有量測都在自有的一台受測門鈴、一支手機與一個雲端帳號上完成，"
        "不自動適用其他機型或韌體。片中所有數字都附日期與測試條件；"
        "尚未成立或尚未量測的部分，影片中有明確說明。\n\n"
        "本片不提供任何可直接操作的路徑、指令、參數、憑證、裝置位址或可識別資料；"
        "亦不教導如何控制不屬於自己的裝置。\n\n"
        "敘述性質：本片的合作敘述為事後整理，依 session log 與倉庫產物重建，"
        "非原始對話紀錄，未重現任何 prompt。片中所有畫面為重繪、圖解或合成，"
        "沒有人臉、住家影像、帳號或識別碼。\n\n"
        "字幕與素材：字幕以 SRT 隨片上傳。字型為 Noto Sans TC（SIL OFL 1.1）"
        "與 DejaVu Sans（Bitstream Vera 授權）。無第三方音樂、無第三方圖片。"
    ),
    "en": (
        "── Scope and limits ──\n"
        "Every measurement in this video was made on one owned doorbell, one phone and "
        "one cloud account. It does not automatically apply to other models or firmware. "
        "Each figure carries its date and test conditions, and the parts that are not yet "
        "established or not yet measured are stated explicitly.\n\n"
        "This video contains no operable path, command, parameter, credential, device "
        "address or identifying data, and it does not teach how to control a device that "
        "is not yours.\n\n"
        "Nature of the account: the collaboration narrative is a post-hoc reconstruction "
        "from session logs and repository artefacts, not an original dialogue record, and "
        "no prompt text is reproduced. Every visual is redrawn, diagrammatic or synthetic: "
        "no faces, homes, accounts or identifiers.\n\n"
        "Subtitles and assets: an SRT file is provided for upload. Fonts are Noto Sans TC "
        "(SIL OFL 1.1) and DejaVu Sans (Bitstream Vera licence). No third-party music or "
        "imagery is used."
    ),
}


def chapters(meta: dict, seq: list[C.Scene], lang: str) -> list[str]:
    out, seen = [], set()
    for sc in seq:
        if sc.sid == "title":
            continue
        label = meta["chapter_label"][lang] if sc.sid == "end" else sc.chapter
        if label in seen:
            continue
        seen.add(label)
        mm, ss = divmod(int(sc.start), 60)
        out.append(f"{mm}:{ss:02d} {label}")
    return out


def description(meta: dict, lang: str, ch: list[str], total: float) -> str:
    m = meta["youtube"][lang]
    lines = [m["hook"], ""]
    lines += m["paragraphs"]
    lines += ["", m["chapters_intro"], ""]
    lines += ch
    lines += ["", m["tags_line"], ""]
    lines += [" ".join("#" + t for t in m["hashtags"])]
    lines += ["", FOOT[lang]]
    return "\n".join(lines).strip() + "\n"


def main() -> int:
    out_dir = C.ART / "captions"
    out_dir.mkdir(parents=True, exist_ok=True)
    index = []
    for f in sorted(C.SCENES.glob("*.json")):
        meta, all_scenes = S.load(f)
        for lang in ("zh", "en"):
            # Chapter marks and the length come from the film itself, so a
            # description can never advertise a runtime the upload does not have.
            mp4 = C.FINAL / f"{meta['vid']}.{lang}.mp4"
            ch, total = [], 0.0
            man_path = C.BUILD / meta["vid"] / lang / "manifest.json"
            if mp4.exists() or man_path.exists():
                if man_path.exists():
                    man = json.loads(man_path.read_text(encoding="utf-8"))
                    total = man["total"]
                    # Same builder the film uses, so the description cannot
                    # disagree with the published chapters — including the rule
                    # that the first mark is 00:00 and every mark is at least
                    # ten seconds after the previous one.
                    seq = []
                    for sc in man["scenes"]:
                        seq.append(C.Scene(
                            sid=sc["sid"], chapter=sc["chapter"], narration=[],
                            visual={}, lang=lang, vid=meta["vid"],
                            start=sc["start"], dur=sc["dur"]))
                    ch = build.youtube_chapters(meta, seq, lang)
                if mp4.exists():
                    got = subprocess.run(
                        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
                         "-of", "default=nw=1:nk=1", str(mp4)],
                        capture_output=True, text=True).stdout.strip()
                    try:
                        total = float(got) if got else total
                    except ValueError:
                        pass
            else:
                seq = [C.Scene(sid="title", chapter=meta["chapter_label"][lang],
                               narration=[], visual={}, lang=lang, vid=meta["vid"])]
                seq += [s for s in all_scenes if s.lang == lang]
                seq.append(C.Scene(sid="end", chapter=meta["chapter_label"][lang],
                                   narration=[], visual={}, lang=lang, vid=meta["vid"]))
                t = 0.0
                for sc in seq:
                    sc.start = t
                    t += C.TITLE_HOLD if sc.sid == "title" \
                        else max(C.SCENE_MIN, S.estimated_duration(sc))
                ch = chapters(meta, seq, lang)
                total = t
            (out_dir / f"{meta['vid']}.{lang}.txt").write_text(
                description(meta, lang, ch, total), encoding="utf-8")
            index.append((meta["vid"], lang, meta["youtube"][lang]["title"], total, len(ch)))
    for vid, lang, title, total, nch in index:
        m, s2 = divmod(int(total), 60)
        print(f"{vid:14s} {lang}  {m}:{s2:02d}  chapters={nch}  {title}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
