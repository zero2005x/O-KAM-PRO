#!/usr/bin/env python3
"""Per-photo management: the sample record and the template must never drift.

Why this file exists
--------------------
Format 1 of the gallery stored one embedding matrix per person and a parallel
list of source labels. Row 3 of the matrix belonged to source 3 only because
both lists were in the same order. That is survivable while the only operation
is "append"; it is not survivable once a photo can be deleted or replaced,
because an off-by-one attributes one person's face to another and *nothing
observably breaks* -- the match simply gets worse, or someone else matches.

So the checks here are about identity, not counts: each synthetic sample is
given an embedding that is unique and recognisable, and after every operation
the test asks "which sample does this vector still belong to?".

Run:  .venv-face/bin/python tools/okam-watch/tests/test_gallery_samples.py
"""
import json
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from lib.gallery import Gallery, Person, Sample          # noqa: E402

FAILURES = []


def check(name, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}"
          + (f"  -- {detail}" if detail and not cond else ""))
    if not cond:
        FAILURES.append(name)


def vec(seed: int) -> np.ndarray:
    """A distinct, unit-length embedding for each seed."""
    rng = np.random.default_rng(seed)
    v = rng.normal(size=128).astype(np.float32)
    return v / np.linalg.norm(v)


def which_sample(person, vector, samples) -> str:
    """Which sample does this vector belong to? By similarity, not by index."""
    best, best_id = -2.0, "?"
    for s, v in zip(person.usable_samples, person.embeddings):
        sim = float(np.dot(v, vector))
        if sim > best:
            best, best_id = sim, s.sample_id
    return best_id


class StubEngine:
    """Just enough engine for the sample bookkeeping; no ONNX, no images."""
    min_sharpness = 40.0

    def __init__(self, sharpness=120.0):
        self.sharpness = sharpness

    def embed_aligned(self, aligned):
        # Deterministic from the crop's content, so a re-run is reproducible
        # and two different crops give two different vectors.
        return np.asarray(aligned, dtype=np.float32).reshape(-1)[:128] / 255.0

    def sharpness_of(self, aligned):
        return self.sharpness


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="okam-gallery-"))
    gpath = tmp / "gallery"
    try:
        g = Gallery(gpath)
        g.people["p1"] = Person(person_id="p1", name="甲", consented_at="2026-09-01")
        p = g.people["p1"]
        for i in range(4):
            s = Sample(sample_id=f"s{i}", source=f"upload:p{i}.jpg",
                       added_at="2026-09-01T10:00:00", embedding=vec(i))
            p.samples.append(s)
        g.people["p2"] = Person(person_id="p2", name="乙", consented_at="2026-09-01")
        g.people["p2"].samples.append(
            Sample(sample_id="t0", source="upload:q.jpg",
                   added_at="2026-09-01T10:00:00", embedding=vec(99)))
        g.save()

        # ---- round trip keeps identity, not just counts -------------------
        g2 = Gallery.load(gpath)
        p2 = g2.people["p1"]
        check("重新載入後樣本數不變", len(p2.samples) == 4, str(len(p2.samples)))
        check("重新載入後模板數不變", len(p2.embeddings) == 4, str(len(p2.embeddings)))
        for i in range(4):
            check(f"第 {i} 張仍屬於 s{i}",
                  which_sample(p2, vec(i), p2.samples) == f"s{i}",
                  which_sample(p2, vec(i), p2.samples))
        check("樣本 id 有寫進 gallery.json",
              "sample_id" in (gpath / "gallery.json").read_text())

        # ---- delete the middle one, identity of the rest must survive -----
        ok = g2.delete_sample("p1", "s1")
        check("刪除回報成功", ok)
        check("刪除後少一張", len(g2.people["p1"].samples) == 3)
        check("刪除後少一個模板", len(g2.people["p1"].embeddings) == 3)
        check("s1 真的不見了",
              g2.people["p1"].sample("s1") is None)
        for i in (0, 2, 3):
            check(f"刪除 s1 後 vec({i}) 仍屬於 s{i}",
                  which_sample(g2.people["p1"], vec(i), g2.people["p1"].samples) == f"s{i}",
                  which_sample(g2.people["p1"], vec(i), g2.people["p1"].samples))
        g2.save()
        g3 = Gallery.load(gpath)
        for i in (0, 2, 3):
            check(f"存檔再載入後 vec({i}) 仍屬於 s{i}",
                  which_sample(g3.people["p1"], vec(i), g3.people["p1"].samples) == f"s{i}")

        # ---- deleting the last photo leaves the person, matching nothing --
        for sid in ("s0", "s2", "s3"):
            g3.delete_sample("p1", sid)
        check("刪光後人還在", "p1" in g3.people)
        check("刪光後模板為 0", len(g3.people["p1"].embeddings) == 0)
        check("刪光後 matrix 是空的",
              g3.people["p1"].matrix().size == 0)
        check("刪光的人不會匹配到別人",
              g3.match(vec(2)) is None or g3.match(vec(2)).person_id != "p1")
        check("同意紀錄沒有被刪光動作帶走",
              g3.people["p1"].consented_at == "2026-09-01")

        # ---- a person with no usable samples cannot match ----------------
        check("沒有模板的人相似度是 -1",
              g3.people["p1"].similarity(vec(0)) == -1.0)

        # ---- retrain re-embeds only what has a crop -----------------------
        g3.people["p1"].samples.append(
            Sample(sample_id="withcrop", source="upload:c.jpg",
                   added_at="2026-09-01T11:00:00", asset="samples/p1/withcrop.jpg"))
        (gpath / "samples/p1").mkdir(parents=True, exist_ok=True)
        crop = np.full((112, 112, 3), 7, dtype=np.uint8)
        import cv2
        cv2.imwrite(str(gpath / "samples/p1/withcrop.jpg"), crop)
        g3.people["p1"].samples.append(
            Sample(sample_id="nocrop", source="upload:n.jpg",
                   added_at="2026-09-01T11:00:00"))
        engine = StubEngine()

        r = g3.retrain(engine, "p1")
        check("重算處理了有裁切的那張",
              [x["sample_id"] for x in r["retrained"]] == ["withcrop"],
              str(r["retrained"]))
        check("沒有裁切的被保留而非丟棄",
              [x["sample_id"] for x in r["kept_without_crop"]] == ["nocrop"],
              str(r["kept_without_crop"]))
        check("重算後模板數 = 1（只有可重算的那張）",
              len(g3.people["p1"].embeddings) == 1,
              str(len(g3.people["p1"].embeddings)))
        check("重算後 withcrop 有模板", g3.people["p1"].sample("withcrop").usable)
        check("重算後 nocrop 沒有模板", not g3.people["p1"].sample("nocrop").usable)
        check("沒有裁切的那張有說明理由",
              "crop" in " ".join(g3.people["p1"].sample("nocrop").reasons
                                 + [x["reason"] for x in r["kept_without_crop"]]),
              str(r["kept_without_crop"]))

        # ---- retrain that rejects: kept, visible, not matching -----------
        g3.people["p1"].sample("withcrop").embedding = vec(5)
        strict = StubEngine(sharpness=1.0)      # below min_sharpness
        r2 = g3.retrain(strict, "p1")
        s = g3.people["p1"].sample("withcrop")
        check("重算被拒時樣本仍留著", s is not None)
        check("重算被拒時不再有模板", not s.usable)
        check("重算被拒時記下理由", s.reasons and "blurry" in s.reasons[0], str(s.reasons))
        check("被拒的那張出現在報告裡",
              [x["sample_id"] for x in r2["rejected"]] == ["withcrop"])

        # ---- purging a person takes their photos with them ---------------
        # A purge that deletes the templates but leaves the face crops answers
        # "delete my data" by keeping the photographs. This went unnoticed
        # until a live test left a samples/<person_id>/ directory behind.
        import cv2 as _cv2
        gp = tmp / "purge"
        gp.mkdir()
        (gp / "crops").mkdir()
        (gp / "samples" / "p9").mkdir(parents=True)
        gg = Gallery(gp)
        gg.people["p9"] = Person(person_id="p9", name="待刪", consented_at="2026-09-01")
        s = Sample(sample_id="x1", source="upload:x.jpg", added_at="2026-09-01T10:00:00",
                   asset="samples/p9/x1.jpg", embedding=vec(42))
        gg.people["p9"].samples.append(s)
        _cv2.imwrite(str(gp / "samples/p9/x1.jpg"), np.full((112, 112, 3), 9, dtype=np.uint8))
        _cv2.imwrite(str(gp / "crops/p9.jpg"), np.full((64, 64, 3), 9, dtype=np.uint8))
        gg.save()
        check("清除前裁切存在", (gp / "samples/p9/x1.jpg").is_file())
        check("清除前縮圖存在", (gp / "crops/p9.jpg").is_file())
        check("清除回報成功", gg.purge("p9"))
        check("清除後人不在名單", "p9" not in gg.people)
        check("清除後裁切檔已刪除", not (gp / "samples/p9/x1.jpg").is_file())
        check("清除後裁切目錄已刪除", not (gp / "samples/p9").is_dir())
        check("清除後縮圖已刪除", not (gp / "crops/p9.jpg").is_file())
        gg.save()
        gg2 = Gallery.load(gp)
        check("清除後存檔再載入也沒有人", "p9" not in gg2.people)
        check("清除後 npz 沒有殘留向量",
              not any("x1" in k for k in
                      (np.load(gp / "embeddings.npz").files
                       if (gp / "embeddings.npz").is_file() else [])))

        # ---- format 1 migration ------------------------------------------
        old = tmp / "v1"
        old.mkdir()
        (old / "gallery.json").write_text(json.dumps({
            "version": 1,
            "people": [{
                "person_id": "legacy", "name": "舊資料",
                "consented_at": "2026-08-01", "consent_note": "",
                "created_at": "2026-08-01T09:00:00",
                "sources": ["upload:a.jpg", "upload:b.jpg", "upload:c.jpg"],
                "consent_method": "written", "consent_scope": "臉部用於門口辨別",
                "consent_revocable": True, "consent_witness": "",
                "consent_document": "", "consent_withdrawn_at": "",
                "templates": 2,
            }],
        }, ensure_ascii=False), encoding="utf-8")
        np.savez(old / "embeddings.npz", legacy=np.vstack([vec(11), vec(12)]))

        gv = Gallery.load(old)
        lp = gv.people["legacy"]
        # Three labels, two matrices. All three labels survive -- the third as
        # a rejected sample, because "a photo was submitted and produced no
        # template" is a fact about the record, not noise to be dropped.
        check("v1 遷移：三個標籤都留著", len(lp.samples) == 3, str(len(lp.samples)))
        check("v1 遷移：兩個可用模板", len(lp.usable_samples) == 2,
              str(len(lp.usable_samples)))
        check("v1 遷移：模板數正確", len(lp.embeddings) == 2)
        check("v1 遷移：來源標籤對上了",
              [s.source for s in lp.samples]
              == ["upload:a.jpg", "upload:b.jpg", "upload:c.jpg"],
              str([s.source for s in lp.samples]))
        check("v1 遷移：有第三個標籤但沒有模板，記為 rejected",
              len(lp.samples) == 3 and not lp.samples[2].usable,
              str([(s.source, s.usable) for s in lp.samples]))
        check("v1 遷移：沒有裁切（照片本來就沒留）",
              all(s.asset == "" for s in lp.samples))
        check("v1 遷移：同意範圍沒有遺失",
              lp.consent_scope == "臉部用於門口辨別")
        for i, seed in enumerate((11, 12)):
            check(f"v1 遷移：vec({seed}) 仍屬於第 {i} 張",
                  which_sample(lp, vec(seed), lp.samples) == lp.samples[i].sample_id)
        gv.save()
        gv2 = Gallery.load(old)
        check("v1 存成 v2 後版本號是 2",
              json.loads((old / "gallery.json").read_text())["version"] == 2)
        check("v1 存成 v2 後模板還在", len(gv2.people["legacy"].embeddings) == 2)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    if FAILURES:
        print(f"FAILED ({len(FAILURES)}): " + "; ".join(FAILURES))
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
