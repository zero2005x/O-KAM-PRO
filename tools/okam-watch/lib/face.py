#!/usr/bin/env python3
"""Face detection, quality gating and embedding.

Stack: OpenCV YuNet (detector) + SFace (embedder), both from `opencv_zoo`.
Chosen over the InsightFace `buffalo_*` models because the licences are clean
(MIT / Apache-2.0) *and* they benchmarked faster on this class of CPU --
see docs/FACE_WATCHLIST_FEASIBILITY.md section 5.

The quality gate matters more than the model here. Every measurement that
follows comes from the deployment reality: cloud event thumbnails contain
20-28 px faces, and a detector simply produces nothing below roughly 45 px.
A face that reaches the matcher without passing the gate produces a confident
wrong answer, which is worse than no answer at all.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

# --------------------------------------------------------------------------
# Measurement-derived defaults. See docs/FACE_WATCHLIST_FEASIBILITY.md 5.2.1.
# --------------------------------------------------------------------------
#: Below this width the detector starts missing faces entirely (measured
#: 0/1 at 36 px, 1/1 at 45 px for YuNet). Anything narrower is not merely
#: low-confidence, it is unreliable.
DEFAULT_MIN_FACE_PX = 48

#: Variance of the Laplacian on the aligned 112x112 crop. Motion blur and
#: severe JPEG compression both collapse this. Tuned on the project's own
#: camera samples rather than a generic benchmark.
DEFAULT_MIN_SHARPNESS = 40.0

#: Absolute yaw proxy (see `_pose_proxy`). 0 = frontal, 1 = full profile.
#: ArcFace/SFace-class embedders degrade sharply past ~40 degrees, so the gate
#: rejects only what is genuinely unusable; the *match* threshold is the real
#: security control, and the two are deliberately independent.
#:
#: Calibrated against measured values, not guessed:
#:   0.02  biden.jpg            (frontal)
#:   0.07  obama.jpg            (frontal)
#:   0.14  astronaut.png        (frontal)
#:   0.18-0.20  two_people.jpg  (frontal, two faces)
#:   0.52  obama2.jpg           (three-quarter turn, verified by eye, ~35-40 deg)
#: A threshold of 0.38 was tried first and wrongly rejected the 35-40 degree
#: case, which is still usable. 0.55 keeps every frontal sample well clear of
#: the line while rejecting true profiles. At a doorbell people are frequently
#: mid-turn, so erring permissive here costs recall only; the match threshold
#: is what protects precision.
DEFAULT_MAX_YAW = 0.55

#: Detector confidence floor.
DEFAULT_MIN_SCORE = 0.60


@dataclass
class Quality:
    """Why a face was accepted or rejected."""

    width_px: int
    sharpness: float
    yaw: float
    score: float
    ok: bool
    reasons: list[str] = field(default_factory=list)
    #: Detection shape and placement look like a face. False means the box is
    #: clipped by the frame edge or is implausibly large for the picture.
    #:
    #: This is deliberately NOT part of `ok`. Measured on the project's own
    #: corpora: requiring the box to sit inside the frame rejects 134 of 798
    #: cloud detections -- good -- but it also rejects 3 of the 13 door-camera
    #: faces the user independently annotated, which were merely clipped by
    #: 1-19 px at the top edge. A rule that costs a quarter of the real faces to
    #: remove two thirds of the false ones is not a filter, it is a trade.
    #:
    #: So the shape is reported instead of enforced: a false positive on a
    #: pillar or a helmet becomes visible in the event's reasons, and the
    #: thresholds that decide admission stay where they are. The signal that
    #: actually separates the two populations is the detector's confidence --
    #: pillars score 0.50-0.77, real faces 0.65-0.91 -- which is `min_score`.
    plausible: bool = True

    def as_dict(self) -> dict:
        return {
            "width_px": self.width_px,
            "sharpness": round(self.sharpness, 1),
            "yaw": round(self.yaw, 3),
            "score": round(self.score, 3),
            "ok": self.ok,
            "plausible": self.plausible,
            "reasons": self.reasons,
        }


@dataclass
class Face:
    """One detected face, optionally with an embedding."""

    box: tuple[int, int, int, int]  # x, y, w, h in source-image pixels
    score: float
    landmarks: np.ndarray  # (5, 2) float32
    quality: Quality | None = None
    embedding: np.ndarray | None = None
    aligned: np.ndarray | None = None

    @property
    def width(self) -> int:
        return self.box[2]

    def as_dict(self) -> dict:
        return {
            "box": list(self.box),
            "score": round(self.score, 3),
            "quality": self.quality.as_dict() if self.quality else None,
            "has_embedding": self.embedding is not None,
        }


def _pose_proxy(landmarks: np.ndarray) -> float:
    """Cheap yaw estimate from the 5-point landmarks.

    YuNet returns right-eye, left-eye, nose, right-mouth, left-mouth. When the
    head turns, the nose slides toward the far eye in image space. Normalising
    that offset by the inter-ocular distance gives a scale-free proxy that is
    ~0 for a frontal face and approaches +/-1 in full profile.

    This is deliberately not a real head-pose solve: it needs no extra model,
    costs microseconds, and is only used to reject the worst cases.
    """
    right_eye, left_eye, nose = landmarks[0], landmarks[1], landmarks[2]
    iod = float(np.linalg.norm(left_eye - right_eye))
    if iod < 1e-3:
        return 1.0
    eye_mid = (right_eye + left_eye) / 2.0
    # Horizontal offset only; vertical (pitch) is a separate failure mode we
    # do not attempt to gate on, because a downward glance is common at a
    # doorbell and does not by itself destroy the embedding.
    return abs(float(nose[0] - eye_mid[0])) / (iod / 2.0)


def _shape_ok(box: tuple[int, int, int, int], frame_w: int,
              frame_h: int) -> tuple[bool, str]:
    """Does this detection box look like a face in a picture this size?

    Returns (plausible, reason). Never used to reject on its own -- callers
    decide -- but it is what turns "the detector fired on the pillar again"
    from an invisible false positive into a line in the event's reasons.

    Two tells, both measured rather than guessed:

    * the box leaves the frame, so part of the "face" was never photographed.
      A real face can be clipped by a few pixels when someone stands right at
      the lens, which is why this alone is not a rejection.
    * the box is most of the frame's height. The pillar detections run 295-344
      px tall inside a 1,296 px frame at the resolution that matters, but the
      same false positive on a 640x360 cloud thumbnail covers 300+ of 360 px.
      A face that fills the picture is a detection covering an object, not a
      person standing in a corridor.
    """
    x, y, w, h = box
    if w <= 0 or h <= 0:
        return False, "degenerate box"
    problems = []
    if x < 0 or y < 0 or x + w > frame_w or y + h > frame_h:
        problems.append("box clipped by the frame edge")
    # 0.85, not 0.9: the pillar detection on a 640x360 thumbnail is 323 px of
    # 360, which is 0.897 -- one pixel short of a 0.9 line. A threshold that
    # misses the case it was written for by one pixel is not a threshold.
    # Measured: no real face in either corpus exceeds 0.55 of the frame height.
    if h >= frame_h * 0.85:
        problems.append(f"box covers {100*h/frame_h:.0f}% of the frame height")
    if not problems:
        return True, ""
    return False, "implausible detection (" + "; ".join(problems) + ")"


def _sharpness(aligned_gray: np.ndarray) -> float:
    """Variance of the Laplacian on the 112x112 aligned grayscale crop."""
    return float(cv2.Laplacian(aligned_gray, cv2.CV_64F).var())


class FaceEngine:
    """Detector + quality gate + embedder, held together so the ONNX sessions
    are created once and reused across events."""

    def __init__(
        self,
        detector_model: str | Path,
        recognizer_model: str | Path,
        *,
        min_face_px: int = DEFAULT_MIN_FACE_PX,
        min_sharpness: float = DEFAULT_MIN_SHARPNESS,
        max_yaw: float = DEFAULT_MAX_YAW,
        min_score: float = DEFAULT_MIN_SCORE,
        det_score_threshold: float = 0.5,
        det_nms_threshold: float = 0.3,
        det_top_k: int = 5000,
    ) -> None:
        self.detector = cv2.FaceDetectorYN.create(
            str(detector_model), "", (320, 320),
            det_score_threshold, det_nms_threshold, det_top_k,
        )
        self.recognizer = cv2.FaceRecognizerSF.create(str(recognizer_model), "")
        self.min_face_px = min_face_px
        self.min_sharpness = min_sharpness
        self.max_yaw = max_yaw
        self.min_score = min_score
        self._input_size = (0, 0)

    # -- detection ---------------------------------------------------------
    def _set_size(self, width: int, height: int) -> None:
        if self._input_size != (width, height):
            self.detector.setInputSize((width, height))
            self._input_size = (width, height)

    def detect(self, image: np.ndarray) -> list[Face]:
        """Detect faces. Returns every detection; quality gating is separate
        so callers can log rejects instead of silently dropping them."""
        h, w = image.shape[:2]
        self._set_size(w, h)
        _, raw = self.detector.detect(image)
        if raw is None:
            return []

        faces: list[Face] = []
        for row in raw:
            x, y, bw, bh = (int(round(v)) for v in row[:4])
            score = float(row[14])
            landmarks = row[4:14].reshape(5, 2).astype(np.float32)
            faces.append(Face((x, y, bw, bh), score, landmarks))
        return faces

    # -- alignment ---------------------------------------------------------
    def align(self, image: np.ndarray, face: Face) -> np.ndarray:
        """Return the 112x112 aligned crop that SFace expects."""
        return self.recognizer.alignCrop(image, np.concatenate(
            [np.array(face.box, dtype=np.float32), face.landmarks.reshape(-1)]
        ))

    # -- quality -----------------------------------------------------------
    def assess(self, image: np.ndarray, face: Face) -> Quality:
        aligned = self.align(image, face)
        gray = cv2.cvtColor(aligned, cv2.COLOR_BGR2GRAY)

        width_px = face.width
        sharpness = _sharpness(gray)
        yaw = _pose_proxy(face.landmarks)

        reasons: list[str] = []
        if face.score < self.min_score:
            reasons.append(f"low detector score {face.score:.2f}")
        if width_px < self.min_face_px:
            reasons.append(f"face too small ({width_px}px < {self.min_face_px}px)")
        if sharpness < self.min_sharpness:
            reasons.append(f"too blurry ({sharpness:.0f} < {self.min_sharpness:.0f})")
        if yaw > self.max_yaw:
            reasons.append(f"pose too extreme (yaw {yaw:.2f} > {self.max_yaw:.2f})")

        plausible, shape_reason = _shape_ok(face.box, image.shape[1],
                                            image.shape[0])
        q = Quality(width_px=width_px, sharpness=sharpness, yaw=yaw,
                    score=face.score, ok=not reasons, reasons=reasons,
                    plausible=plausible)
        if shape_reason:
            # Reported, not enforced -- see the note on `Quality.plausible`.
            q.reasons.append(shape_reason)
        face.quality = q
        face.aligned = aligned
        return q

    # -- embedding ---------------------------------------------------------
    def embed_aligned(self, aligned: np.ndarray) -> np.ndarray:
        """Embed an already-aligned 112x112 crop.

        This is what makes re-deriving a stored template exact rather than
        approximate. The crop is the very array the original embedding was
        computed from, so this repeats the same arithmetic on the same pixels;
        re-running the *detector* over a tight crop could land on a different
        box, align to a different 112x112, and quietly produce a different
        template for the same photo.
        """
        vec = self.recognizer.feature(aligned).astype(np.float32).reshape(-1)
        return normalize(vec)

    def sharpness_of(self, aligned: np.ndarray) -> float:
        """The gate's sharpness measure, on an aligned crop."""
        return _sharpness(cv2.cvtColor(aligned, cv2.COLOR_BGR2GRAY))

    def embed(self, image: np.ndarray, face: Face) -> np.ndarray:
        aligned = face.aligned if face.aligned is not None else self.align(image, face)
        vec = self.recognizer.feature(aligned).astype(np.float32).reshape(-1)
        face.embedding = normalize(vec)
        return face.embedding

    # -- convenience -------------------------------------------------------
    def process(
        self,
        image: np.ndarray,
        *,
        embed_rejected: bool = False,
    ) -> list[Face]:
        """Detect, assess, and embed the faces that pass the gate.

        Rejected faces are returned with `quality.ok == False` and no
        embedding, so the caller can report *why* nothing matched.
        """
        faces = self.detect(image)
        for face in faces:
            ok = self.assess(image, face).ok
            if ok or embed_rejected:
                self.embed(image, face)
        return faces


def normalize(vec: np.ndarray) -> np.ndarray:
    """L2-normalise so a dot product is the cosine similarity."""
    norm = float(np.linalg.norm(vec))
    if norm < 1e-9:
        return vec
    return (vec / norm).astype(np.float32)


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.dot(normalize(a), normalize(b)))


def crop_with_margin(
    image: np.ndarray, box: tuple[int, int, int, int], margin: float = 0.35
) -> np.ndarray:
    """Crop a face box with a margin, clamped to the image.

    Used to build the alert attachment: a full corridor frame at 640x360 tells
    a human nothing, whereas a 200 px face crop is immediately identifiable.
    """
    x, y, w, h = box
    mx, my = int(w * margin), int(h * margin)
    h_img, w_img = image.shape[:2]
    x0, y0 = max(0, x - mx), max(0, y - my)
    x1, y1 = min(w_img, x + w + mx), min(h_img, y + h + my)
    return image[y0:y1, x0:x1]


def upscale_for_display(image: np.ndarray, target_px: int = 240) -> np.ndarray:
    """Nearest-neighbour upscale for alert thumbnails.

    Only for human review. Never feed an upscaled crop to the embedder:
    interpolation cannot restore detail the sensor never captured, and the
    embedder would treat the invented pixels as evidence.
    """
    h, w = image.shape[:2]
    if min(h, w) == 0 or min(h, w) >= target_px:
        return image
    scale = target_px / min(h, w)
    return cv2.resize(image, (int(w * scale), int(h * scale)),
                      interpolation=cv2.INTER_NEAREST)
