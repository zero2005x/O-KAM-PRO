#!/usr/bin/env python3
"""
okam_face_cluster.py — 把雲端事件照片依「出現的人」分群

把 1505 張雲端事件快照跑過專案既有的臉部管線（YuNet 偵測 → 品質閘門 →
SFace 特徵），再用 cosine 距離做凝聚式分群，輸出每位一個資料夾與聯絡表。

**這裡做的是「分群」不是「認人」**：輸出是 person_01、person_02 這種匿名叢集，
程式不接任何外部資料庫、也不會給出姓名。要把叢集對應到真實身分，
是另一件事，且需要當事人同意。

沿用而非重造：偵測器、對齊、品質閘門、相似度全部來自
`tools/okam-watch/lib/face.py`，門檻沿用該檔實測校準過的值。

量測到的現實（2026-09-13，本批 1505 張 640×360 雲端縮圖）：

    有臉的照片      733 / 1505 (48.7%)
    偵測到的臉      798
    臉寬中位數      43 px      ← 剛好卡在 48 px 閘門下
    通過 48px 閘門   342 張臉 (42.9%)

所以預設只分群「閘門全過」的 A 級臉；`--include-tier-b` 可納入
40–47 px 這種「只差尺寸」的 B 級臉，但那是低信度，報告會分開列。

用法：
  # 全流程（掃描 + 分群）
  ../../.venv-face/bin/python tools/okam_face_cluster.py \
      --photos research/private/cloud_photos \
      --out    research/private/face_clusters

  # 已有 faces.json，只想換門檻重新分群（秒級）
  ../../.venv-face/bin/python tools/okam_face_cluster.py --only cluster --threshold 0.60
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from collections import defaultdict

import numpy as np

TOOLS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(TOOLS, "okam-watch"))

from lib.face import FaceEngine, crop_with_margin, upscale_for_display  # noqa: E402

import cv2  # noqa: E402
from scipy.cluster.hierarchy import fcluster, linkage  # noqa: E402
from scipy.spatial.distance import squareform  # noqa: E402

DEFAULT_MODELS = os.path.join(TOOLS, "..", "research", "face-bench", "models")
WHOLE_PHOTO_MARGIN = 0.0


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


# --------------------------------------------------------------------------- #
# 階段 1：掃描（偵測 + 品質 + 嵌入）
# --------------------------------------------------------------------------- #

def scan(photos_dir: str, out_dir: str, models: str, args) -> dict:
    engine = FaceEngine(
        os.path.join(models, "yunet_2023mar.onnx"),
        os.path.join(models, "sface_2021dec.onnx"),
        min_face_px=args.min_face_px,
        min_sharpness=args.min_sharpness,
        max_yaw=args.max_yaw,
        min_score=args.min_score,
    )
    files = sorted(f for f in os.listdir(photos_dir) if f.lower().endswith(".jpg"))
    if args.limit:
        files = files[:args.limit]
    log(f"掃描 {len(files)} 張照片（{photos_dir}）")

    records, stats = [], defaultdict(int)
    t0 = time.time()
    for i, name in enumerate(files, 1):
        path = os.path.join(photos_dir, name)
        img = cv2.imread(path)
        if img is None:
            stats["unreadable"] += 1
            continue
        faces = engine.detect(img)
        if not faces:
            stats["no_face_photo"] += 1
            records.append({"photo": name, "faces": []})
            continue

        entry = {"photo": name, "faces": []}
        for f in faces:
            q = engine.assess(img, f)
            # 分級：A = 閘門全過；B = 只差尺寸且寬度仍有 tier_b_min_px
            if q.ok:
                tier = "A"
            else:
                size_only = all(r.startswith("face too small") for r in q.reasons)
                tier = "B" if (size_only and f.width >= args.tier_b_min_px) else None
            rec = {
                "box": list(f.box),
                "score": round(float(f.score), 4),
                "quality": q.as_dict(),
                "tier": tier,
            }
            if tier is not None:                      # 只有 A/B 才值得算特徵
                rec["embedding"] = [round(float(v), 6)
                                    for v in engine.embed(img, f)]
            entry["faces"].append(rec)
            stats[f"tier_{tier or 'rejected'}"] += 1
        records.append(entry)
        if i % 250 == 0:
            log(f"  ...{i}/{len(files)}  {time.time() - t0:.0f}s")

    data = {"photos_dir": os.path.abspath(photos_dir), "records": records,
            "stats": dict(stats), "elapsed_s": round(time.time() - t0, 1),
            "gate": {"min_face_px": args.min_face_px,
                     "min_sharpness": args.min_sharpness,
                     "max_yaw": args.max_yaw, "min_score": args.min_score}}
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "faces.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False)
    log(f"掃描完成 {data['elapsed_s']}s → {path}")
    log(f"  有臉 {sum(1 for r in records if r['faces'])}/{len(records)} 張｜"
        f"A 級 {stats['tier_A']}｜B 級 {stats['tier_B']}｜"
        f"未通過 {stats['tier_rejected']}｜無臉 {stats['no_face_photo']}")
    return data


# --------------------------------------------------------------------------- #
# 階段 2：分群
# --------------------------------------------------------------------------- #

def collect(data: dict, include_tier_b: bool):
    """回傳 (embeddings, meta) —— meta[i] = (photo, face_dict)。"""
    tiers = {"A", "B"} if include_tier_b else {"A"}
    vecs, meta = [], []
    for rec in data["records"]:
        for f in rec["faces"]:
            if f.get("tier") in tiers and f.get("embedding"):
                vecs.append(f["embedding"])
                meta.append((rec["photo"], f))
    return np.asarray(vecs, dtype=np.float32), meta


def cluster(vecs: np.ndarray, threshold: float, linkage_method: str) -> np.ndarray:
    """以 cosine 距離做凝聚式分群；回傳每筆的臉叢集編號（從 1 起）。"""
    if len(vecs) == 0:
        return np.zeros(0, dtype=int)
    if len(vecs) == 1:
        return np.ones(1, dtype=int)
    dist = 1.0 - (vecs @ vecs.T)                 # embeddings 已 L2 正規化
    np.fill_diagonal(dist, 0.0)
    dist = np.clip(dist, 0.0, 2.0)
    z = linkage(squareform(dist, checks=False), method=linkage_method)
    return fcluster(z, t=1.0 - threshold, criterion="distance")


def threshold_sweep(vecs: np.ndarray, thresholds, linkage_method: str) -> list[dict]:
    """同一批臉在不同門檻下的叢集數，用來看分群穩不穩定。"""
    out = []
    for t in thresholds:
        labels = cluster(vecs, t, linkage_method)
        sizes = np.bincount(labels)[1:] if len(labels) else np.array([])
        out.append({"threshold": t, "clusters": int(labels.max()) if len(labels) else 0,
                    "singletons": int((sizes == 1).sum()) if len(sizes) else 0,
                    "largest": int(sizes.max()) if len(sizes) else 0})
    return out


def make_contact_sheet(photos_dir: str, items: list[tuple[str, dict]],
                       out_path: str, cell: int = 160, cols: int = 6,
                       max_items: int = 36) -> None:
    """把同一個人的臉排成一張聯絡表，供人眼快速驗證分群品質。"""
    items = items[:max_items]
    if not items:
        return
    rows = (len(items) + cols - 1) // cols
    sheet = np.full((rows * cell, cols * cell, 3), 32, dtype=np.uint8)
    for idx, (photo, face) in enumerate(items):
        img = cv2.imread(os.path.join(photos_dir, photo))
        if img is None:
            continue
        crop = crop_with_margin(img, tuple(face["box"]), margin=0.45)
        crop = upscale_for_display(crop, target_px=cell - 24)   # 只為人眼檢視
        h, w = crop.shape[:2]
        if h > cell - 20 or w > cell - 20:
            s = min((cell - 20) / h, (cell - 20) / w)
            crop = cv2.resize(crop, (max(1, int(w * s)), max(1, int(h * s))))
        h, w = crop.shape[:2]
        r, c = divmod(idx, cols)
        y0, x0 = r * cell + 18, c * cell + (cell - w) // 2
        sheet[y0:y0 + h, x0:x0 + w] = crop
        label = f"{face['box'][2]}px q{face['quality']['score']:.2f}"
        cv2.putText(sheet, label, (c * cell + 4, r * cell + 13),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.36, (200, 200, 200), 1, cv2.LINE_AA)
    cv2.imwrite(out_path, sheet, [cv2.IMWRITE_JPEG_QUALITY, 88])


def run_cluster(data: dict, out_dir: str, args) -> dict:
    vecs, meta = collect(data, args.include_tier_b)
    if len(vecs) == 0:
        log("沒有可用的 A 級臉，無法分群（試 --include-tier-b 或放寬閘門）")
        return {}
    log(f"以 {len(vecs)} 張臉分群（threshold={args.threshold}, "
        f"{args.linkage} linkage, tier_b={args.include_tier_b}）")

    sweep = threshold_sweep(vecs, [0.45, 0.50, 0.55, 0.60, 0.65, 0.70], args.linkage)
    labels = cluster(vecs, args.threshold, args.linkage)
    n = int(labels.max())

    members = defaultdict(list)
    sims = defaultdict(list)
    for i, lab in enumerate(labels):
        members[int(lab)].append((meta[i][0], meta[i][1]))

    # 每人：照片集合、代表臉（與同叢集平均最相似者）、內部相似度
    people = []
    for lab, items in members.items():
        idxs = [i for i, l in enumerate(labels) if int(l) == lab]
        sub = vecs[idxs]
        centroid = sub.mean(axis=0)
        centroid /= (np.linalg.norm(centroid) + 1e-9)
        best = int(np.argmax(sub @ centroid))
        photos = sorted({p for p, _ in items})
        people.append({
            "cluster": lab,
            "faces": len(items),
            "photos": len(photos),
            "photo_names": photos,
            "representative": {"photo": items[best][0], "box": items[best][1]["box"],
                               "quality": items[best][1]["quality"],
                               "tier": items[best][1].get("tier")},
            "mean_similarity_to_centroid": round(float((sub @ centroid).mean()), 3),
            "min_similarity_to_centroid": round(float((sub @ centroid).min()), 3),
        })
    people.sort(key=lambda p: (-p["photos"], p["cluster"]))

    photos_dir = data["photos_dir"]
    by_person = os.path.join(out_dir, "by_person")
    sheets = os.path.join(out_dir, "contact_sheets")
    os.makedirs(by_person, exist_ok=True)
    os.makedirs(sheets, exist_ok=True)

    for rank, p in enumerate(people, 1):
        p["person"] = f"person_{rank:02d}"
        folder = os.path.join(by_person, p["person"])
        os.makedirs(folder, exist_ok=True)
        for photo in p["photo_names"]:
            src = os.path.join(photos_dir, photo)
            dst = os.path.join(folder, photo)
            if os.path.exists(dst):
                continue
            if args.link:
                try:
                    os.link(src, dst)
                    continue
                except OSError:
                    pass
            shutil.copy2(src, dst)
        items = [it for it in members[p["cluster"]]]
        make_contact_sheet(photos_dir, items,
                           os.path.join(sheets, f"{p['person']}.jpg"))
        face_crops = [it for it in items]
        make_contact_sheet(photos_dir, face_crops,
                           os.path.join(sheets, f"_face_{p['person']}.jpg"),
                           cell=120, cols=8, max_items=48)

    # 總覽：每位代表臉排成一張
    reps = [(p["representative"]["photo"],
             {"box": p["representative"]["box"],
              "quality": p["representative"].get("quality") or {"score": 0.0}})
            for p in people]
    if reps:
        make_contact_sheet(photos_dir, reps,
                           os.path.join(sheets, "_all_persons.jpg"),
                           cell=150, cols=8, max_items=64)

    # 未分群的照片
    clustered_photos = {ph for p in people for ph in p["photo_names"]}
    unclassified = [r["photo"] for r in data["records"]
                    if r["photo"] not in clustered_photos]

    result = {
        "generated": time.strftime("%Y-%m-%d %H:%M:%S"),
        "params": {"threshold": args.threshold, "linkage": args.linkage,
                   "include_tier_b": args.include_tier_b,
                   "gate": data.get("gate")},
        "totals": {"photos": len(data["records"]),
                   "faces_clustered": len(vecs),
                   "people": len(people),
                   "photos_with_person": len(clustered_photos),
                   "photos_unclassified": len(unclassified)},
        "threshold_sweep": sweep,
        "people": people,
        "unclassified_photos": unclassified,
    }
    with open(os.path.join(out_dir, "clusters.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    write_report(result, out_dir)
    log(f"分群完成：{len(people)} 人，涵蓋 {len(clustered_photos)} 張照片，"
        f"未分群 {len(unclassified)} 張 → {out_dir}")
    return result


def write_report(result: dict, out_dir: str) -> None:
    t = result["totals"]
    lines = [
        "# 雲端事件照片 — 依人物分群報告", "",
        f"產生時間：{result['generated']}", "",
        "> 這是**匿名分群**結果（person_01、person_02…），不是身分識別。",
        "> 程式未接任何外部資料庫，也不會輸出姓名。", "",
        "## 總計", "",
        "| 項目 | 數量 |", "| --- | --- |",
        f"| 照片總數 | {t['photos']} |",
        f"| 可用的臉（通過品質閘門） | {t['faces_clustered']} |",
        f"| **分出的不同人** | **{t['people']}** |",
        f"| 有歸類到人的照片 | {t['photos_with_person']} |",
        f"| 未分群照片（無臉／臉太小／太模糊／角度過大） | {t['photos_unclassified']} |",
        "", "## 門檻穩定性", "",
        "同一批臉在不同相似度門檻下的叢集數；數字變動平緩代表分群穩定，",
        "劇烈變動代表這批臉的品質撐不起那麼細的分辨。", "",
        "| 相似度門檻 | 叢集數 | 單張臉的叢集 | 最大叢集 |",
        "| --- | --- | --- | --- |",
    ]
    for s in result["threshold_sweep"]:
        lines.append(f"| {s['threshold']:.2f} | {s['clusters']} | "
                     f"{s['singletons']} | {s['largest']} |")
    lines += ["", "## 每個人", "",
              "| 人物 | 照片數 | 臉數 | 與中心平均相似度 | 最低相似度 |",
              "| --- | --- | --- | --- | --- |"]
    for p in result["people"]:
        lines.append(f"| {p['person']} | {p['photos']} | {p['faces']} | "
                     f"{p['mean_similarity_to_centroid']:.3f} | "
                     f"{p['min_similarity_to_centroid']:.3f} |")
    lines += ["", "## 怎麼看這份結果", "",
              "- 每人一個資料夾：`by_person/person_XX/`（照片原樣複製，未經修改）。",
              "- 每人一張聯絡表：`contact_sheets/person_XX.jpg`（臉部裁切放大，**只供人眼檢視**）。",
              "- 全部人的代表臉總覽：`contact_sheets/_all_persons.jpg`。",
              "- `clusters.json` 有完整的照片清單、代表臉座標與門檻掃描數據。",
              "",
              "**先看聯絡表再相信數字。** 分群正確與否要用眼睛驗證：同一個人的臉",
              "應該長得像，不同人應該明顯不同。若某一叢集混到別人，把 `--threshold`",
              "調高（例如 0.60）重跑；若同一個人被拆成好幾叢集，則調低。", ""]
    if result["params"]["include_tier_b"]:
        lines += ["> ⚠️ 本次執行了 `--include_tier_b`，納入了 40–47 px 的低信度臉，",
                  "> 誤分風險明顯較高。", ""]
    with open(os.path.join(out_dir, "report.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))


def main() -> int:
    ap = argparse.ArgumentParser(description="把雲端事件照片依出現的人分群（匿名）")
    ap.add_argument("--photos", default="research/private/cloud_photos")
    ap.add_argument("--out", default="research/private/face_clusters")
    ap.add_argument("--models", default=DEFAULT_MODELS)
    ap.add_argument("--only", choices=["scan", "cluster", "all"], default="all")
    ap.add_argument("--min-face-px", type=int, default=48,
                    help="A 級臉的最低寬度（沿用專案校準值 48）")
    ap.add_argument("--min-sharpness", type=float, default=40.0)
    ap.add_argument("--max-yaw", type=float, default=0.55)
    ap.add_argument("--min-score", type=float, default=0.60)
    ap.add_argument("--tier-b-min-px", type=int, default=40,
                    help="B 級（低信度）臉的最低寬度")
    ap.add_argument("--threshold", type=float, default=0.55,
                    help="同一人的 cosine 相似度門檻（沿用專案比對門檻 0.55）")
    ap.add_argument("--linkage", default="average",
                    choices=["average", "complete", "single"])
    ap.add_argument("--include-tier-b", action="store_true",
                    help="把 40–47px 的低信度臉也納入分群（提高涵蓋率、降低精確度）")
    ap.add_argument("--link", action="store_true",
                    help="用硬連結取代複製（省空間，但刪一份會影響另一份）")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    faces_json = os.path.join(args.out, "faces.json")
    if args.only == "cluster":
        if not os.path.isfile(faces_json):
            return print(f"找不到 {faces_json}，請先跑 --only scan") or 2
        with open(faces_json, encoding="utf-8") as fh:
            data = json.load(fh)
    else:
        data = scan(args.photos, args.out, args.models, args)

    if args.only == "scan":
        return 0
    run_cluster(data, args.out, args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
