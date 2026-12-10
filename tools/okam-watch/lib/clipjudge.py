#!/usr/bin/env python3
"""Judge the people in a replayed SD clip.

Shared by `okam-sdclip analyse` and the clip worker. Both replay a recording,
decode a spread of frames and ask the same question -- who is in it and how
sure are we -- so the detection, quality gate and matching path lives here once
instead of in two scripts that would drift apart.

The fused verdict is always reported NEXT TO the best single-frame verdict.
That gap is the measurement the whole event-clip feature rests on: a face that
is turned away, motion blurred or half-occluded in the best frame is often
clean two frames later, and a per-frame decision throws that away. It is also
the number that says whether the feature is worth anything, so it is never
collapsed into one figure.
"""
from __future__ import annotations

from pathlib import Path

import cv2  # noqa: PLC0415
import numpy as np

from .face import crop_with_margin, upscale_for_display
from .gallery import DEFAULT_MATCH_MARGIN, DEFAULT_MATCH_THRESHOLD, Gallery

__all__ = [
    "decode", "observations", "rank", "verdict", "best_single_frame",
    "save_crops", "judge",
]


def decode(jpeg: bytes) -> np.ndarray | None:
    return cv2.imdecode(np.frombuffer(jpeg, dtype=np.uint8), cv2.IMREAD_COLOR)


def observations(engine, frames: list[bytes],
                 *, embed_rejected: bool = False) -> tuple[list[dict], int, bool]:
    """Every usable face in every frame.

    Returns `(found, usable_frames, any_face)`. `any_face` is deliberately part
    of the answer rather than recomputed by the caller: detection is the
    expensive part, and the difference between "nobody passed the quality
    gate" and "there was nobody in frame" is the difference between the
    watcher's `unidentifiable_face` and `no_face`.
    """
    found: list[dict] = []
    usable_frames = 0
    any_face = False
    for index, jpeg in enumerate(frames):
        image = decode(jpeg)
        if image is None:
            continue
        faces = engine.process(image, embed_rejected=embed_rejected)
        any_face = any_face or bool(faces)
        usable = False
        for face in faces:
            if face.embedding is None:
                continue
            usable = True
            found.append({
                "frame": index,
                "image": image,
                "face": face,
                "embedding": face.embedding,
                "quality": face.quality,
            })
        usable_frames += 1 if usable else 0
    return found, usable_frames, any_face


def rank(gallery: Gallery, found: list[dict],
         threshold: float = DEFAULT_MATCH_THRESHOLD) -> list[dict]:
    """Score every enrolled person across every observation.

    Both aggregations are reported because they fail differently. `best` is
    robust to a person being visible in only one frame; `top3` is steadier when
    a single frame happens to be flattering. Disagreement between them is worth
    seeing rather than hiding behind one number.
    """
    if not found:
        return []
    rows = []
    for person in gallery.active:
        scored = sorted(
            (person.similarity(item["embedding"]) for item in found), reverse=True
        )
        head = scored[:3]
        rows.append({
            "person": person,
            "best": scored[0],
            "top3": sum(head) / len(head),
            "frames": sum(1 for s in scored if s >= threshold),
            "sample": max(found, key=lambda i: person.similarity(i["embedding"])),
        })
    rows.sort(key=lambda row: row["best"], reverse=True)
    return rows


def verdict(rows: list[dict], threshold: float = DEFAULT_MATCH_THRESHOLD,
            margin: float = DEFAULT_MATCH_MARGIN) -> tuple[dict | None, str]:
    if not rows:
        return None, "no enrolled people"
    best = rows[0]
    if best["best"] < threshold:
        return None, f"below threshold ({best['best']:.3f} < {threshold:.2f})"
    runner_up = rows[1]["best"] if len(rows) > 1 else -1.0
    delta = best["best"] - runner_up
    if delta < margin:
        return None, f"ambiguous (margin {delta:.3f} < {margin:.2f})"
    return best, f"confirmed (margin {delta:.3f})"


def best_single_frame(engine, gallery: Gallery, frames: list[bytes],
                      *, threshold: float = DEFAULT_MATCH_THRESHOLD,
                      margin: float = DEFAULT_MATCH_MARGIN) -> dict | None:
    """The strongest verdict any one frame supports.

    This is the baseline the fused result must beat. It reproduces what the
    live watcher does, but with the replayed segment's pixels rather than the
    live stream's.
    """
    best: dict | None = None
    for index, jpeg in enumerate(frames):
        image = decode(jpeg)
        if image is None:
            continue
        for face in engine.process(image):
            if face.embedding is None:
                continue
            match = gallery.match(face.embedding, threshold=threshold, margin=margin)
            similarity = match.similarity if match else max(
                (p.similarity(face.embedding) for p in gallery.active), default=-1.0
            )
            if best is None or similarity > best["similarity"]:
                best = {
                    "frame": index, "similarity": similarity,
                    "match": match, "face": face, "image": image,
                    "name": match.name if match else "",
                }
    return best


def save_crops(found: list[dict], directory: Path, limit: int = 12) -> int:
    directory.mkdir(parents=True, exist_ok=True)
    saved = 0
    for item in sorted(
        found, key=lambda i: (i["quality"].sharpness if i["quality"] else 0), reverse=True
    )[:limit]:
        crop = crop_with_margin(item["image"], item["face"].box)
        if crop is None or crop.size == 0:
            continue
        path = directory / f"frame{item['frame']:03d}_face{saved:02d}.jpg"
        cv2.imwrite(str(path), upscale_for_display(crop))
        saved += 1
    return saved


def _describe_row(row: dict | None) -> tuple[str | None, float | None]:
    if row is None:
        return None, None
    person = row["person"]
    return (person.name or person.person_id), row["best"]


def pick_sample(found: list[dict]) -> dict | None:
    """The single observation most worth looking at, for an alert image."""
    if not found:
        return None
    return max(found, key=lambda item: (
        item["face"].width * (item["quality"].sharpness if item["quality"] else 0.0),
        item["face"].width,
    ))


def judge(engine, gallery: Gallery, frames: list[bytes], *,
          threshold: float = DEFAULT_MATCH_THRESHOLD,
          margin: float = DEFAULT_MATCH_MARGIN,
          classify=None, people_limit: int = 6) -> tuple[dict, dict | None]:
    """The worker's answer for one clip: fused, best-single, and the gap.

    Returns `(report, sample)`. `report` is JSON-serialisable and is what gets
    stored; `sample` is the best face observation (image and face objects) for
    a caller that wants to attach a crop, and is deliberately kept out of the
    report so a numpy array can never reach `json.dumps`.

    `classify` is the watcher's own `RuleEngine.classify`, injected rather than
    reimplemented so the fused identity is expressed in exactly the vocabulary
    the live event used (`known` / `ambiguous` / `unknown`). Comparing a fused
    verdict to a live one is only meaningful if both were named the same way.
    """
    if classify is None:
        classify = _default_classify(threshold, margin)

    found, usable_frames, any_face = observations(engine, frames)
    rows = rank(gallery, found, threshold)
    fused_row, why = verdict(rows, threshold, margin)
    single = best_single_frame(engine, gallery, frames,
                               threshold=threshold, margin=margin)

    if rows:
        best_row = rows[0]
        runner_up = rows[1]["best"] if len(rows) > 1 else -1.0
        fused_margin = best_row["best"] - runner_up if len(rows) > 1 else None
        fused_identity = _identity_name(classify(best_row["best"], fused_margin))
        fused_name, fused_similarity = _describe_row(best_row)
        # Mirrors `rules.decide`: an unknown gets no name, an ambiguous keeps
        # the name it might be so the reader knows which template to question.
        if fused_identity == "unknown":
            fused_name = None
        top3 = best_row["top3"]
        frames_over = best_row["frames"]
    elif found:
        # Faces passed the gate but there is nobody enrolled to compare with.
        fused_identity, fused_name, fused_similarity = "unknown", None, None
        fused_margin = top3 = None
        frames_over = 0
    elif any_face:
        # Faces present, every one rejected by the quality gate: presence is
        # real, identity is not -- the same sentence `analyse` produces live.
        fused_identity, fused_name, fused_similarity = "unidentifiable_face", None, None
        fused_margin = top3 = None
        frames_over = 0
    else:
        fused_identity, fused_name, fused_similarity = "no_face", None, None
        fused_margin = top3 = None
        frames_over = 0

    if single is None:
        single_verdict = {
            "identity": "unidentifiable_face" if any_face else "no_face",
            "person_name": None, "similarity": None, "frame": None,
        }
    else:
        match = single["match"]
        identity = _identity_name(classify(
            match.similarity if match else single["similarity"],
            match.margin if match else None,
        ))
        single_verdict = {
            "identity": identity,
            "person_name": (match.name if match and identity != "unknown" else None),
            "similarity": round(float(single["similarity"]), 4),
            "frame": single["frame"],
        }
        if single_verdict["person_name"] is None and single.get("name"):
            single_verdict["person_name"] = single["name"]

    gap = None
    if fused_similarity is not None and single_verdict["similarity"] is not None:
        gap = round(float(fused_similarity) - float(single_verdict["similarity"]), 4)

    report = {
        "frames": len(frames),
        "frames_usable": usable_frames,
        "faces": len(found),
        "fused": {
            "identity": fused_identity,
            "person_name": fused_name,
            "similarity": (round(float(fused_similarity), 4)
                           if fused_similarity is not None else None),
            "similarity_top3": round(float(top3), 4) if top3 is not None else None,
            "frames_over_threshold": frames_over,
            "margin": round(float(fused_margin), 4) if fused_margin is not None else None,
            "confirmed": fused_row is not None,
            "reason": why,
        },
        "best_single_frame": single_verdict,
        "multi_frame_gain": gap,
        "people": [
            {
                "person_id": row["person"].person_id,
                "name": row["person"].name or row["person"].person_id,
                "best": round(float(row["best"]), 4),
                "top3": round(float(row["top3"]), 4),
                "frames_over_threshold": row["frames"],
            }
            for row in rows[:people_limit]
        ],
    }
    return report, pick_sample(found)


def _identity_name(identity) -> str:
    """`Identity` enum or plain string -> the stored vocabulary."""
    return getattr(identity, "value", identity)


def _default_classify(threshold: float, margin: float):
    """Same shape as the watcher's `RuleConfig` classification, without rules.

    Only used when a caller does not inject the real one (the worker always
    does). Kept here so `judge` cannot silently return a different identity
    vocabulary when it is called from a test or a one-off script.
    """
    def classify(similarity: float | None, delta: float | None):
        if similarity is None or similarity < threshold:
            return "unknown"
        if delta is not None and delta < margin:
            return "ambiguous"
        return "known"
    return classify
