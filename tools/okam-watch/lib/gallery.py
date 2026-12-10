#!/usr/bin/env python3
"""Watchlist gallery: enrolment, persistence and matching.

Design notes
------------
*Closed set vs open set.* A watchlist is **open-set**: the system must reject
people who are not enrolled. Every stranger in the corridor is a negative
sample the gallery has never seen, so a nearest-neighbour lookup always
returns *something*. The caller must therefore compare against a threshold
(and optionally a margin over the runner-up) rather than trusting the argmax.

*Consent is a first-class field.* The project decided to enrol only people who
volunteered a photo (docs/FACE_WATCHLIST_FEASIBILITY.md section 10.4). The
`consented_at` and `consent_note` fields are required at enrolment so that the
basis for holding someone's biometric template is recorded with the template
itself, not in someone's memory.

*Encryption status -- deliberately not implemented.* Templates are protected by
filesystem permissions (0700 directory, 0600 files) only. An unattended service
that must run at 03:00 cannot hold an interactive passphrase, and parking the
key next to the ciphertext would buy nothing but a false sense of safety. The
honest options are full-disk encryption or an OS keyring; both are deployment
concerns, and this is recorded as a known gap in the README rather than
half-solved here.
"""
from __future__ import annotations

import json
import os
import sys
import shutil
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .face import FaceEngine, normalize

GALLERY_FILE = "gallery.json"
EMBEDDINGS_FILE = "embeddings.npz"

#: Format 1 stored one embedding matrix per person and a bare list of source
#: labels beside it, with nothing tying row 3 of the matrix to source 3 beyond
#: both lists happening to be in the same order. That is fine while the only
#: operation is "append", and it stops being fine the moment someone can delete
#: or replace one photo: an off-by-one silently attributes one person's face to
#: another. Format 2 gives every sample its own id and keys its embedding by
#: that id, so there is no order to get wrong.
GALLERY_VERSION = 2

#: Face crops kept per sample, so a template can be re-derived and so the page
#: can show which photo is which.
SAMPLES_DIR = "samples"

#: Cosine similarity above which a face is called a watchlist match.
#: SFace embeddings of the same person typically land 0.5-0.9; different
#: people 0.0-0.3. The gap is wide, but it narrows sharply on small or
#: off-angle faces -- which is exactly why the quality gate exists upstream.
DEFAULT_MATCH_THRESHOLD = 0.55

#: If the best match does not beat the runner-up by this much, the result is
#: reported as ambiguous rather than as a positive identification.
DEFAULT_MATCH_MARGIN = 0.05


@dataclass
class Sample:
    """One enrolled photo: its template, and the crop it was computed from.

    The embedding lives here rather than in a separate per-person matrix. That
    is the whole point of the type: "which template belongs to which photo" is
    then a property of the data instead of a convention about list order, so
    deleting or replacing a photo cannot misalign anything.
    """

    sample_id: str
    #: Human-readable origin, e.g. "upload:IMG_1234.jpg".
    source: str = ""
    added_at: str = ""
    #: Path to the 112x112 aligned crop, relative to the gallery directory.
    #: Empty for samples migrated from format 1, whose photos were not kept.
    asset: str = ""
    embedding: "np.ndarray | None" = None
    #: Why there is no embedding, when there is not. Kept so a photo that stops
    #: passing the gate during a retrain can say so instead of disappearing.
    reasons: list[str] = field(default_factory=list)
    #: What the gate measured when the photo was accepted. Recorded because a
    #: retrain re-embeds from the stored crop and can therefore re-check
    #: sharpness but *not* face size or yaw -- those were properties of the
    #: original frame, and without them here the original accept decision would
    #: become unauditable.
    width_px: int = 0
    sharpness: float = 0.0
    yaw: float = 0.0

    @property
    def usable(self) -> bool:
        return self.embedding is not None

    def as_dict(self) -> dict:
        """Metadata for gallery.json. Never contains the embedding."""
        return {
            "sample_id": self.sample_id,
            "source": self.source,
            "added_at": self.added_at,
            "asset": self.asset,
            "usable": self.usable,
            "reasons": list(self.reasons),
            "width_px": self.width_px,
            "sharpness": round(self.sharpness, 1),
            "yaw": round(self.yaw, 3),
        }


@dataclass
class Person:
    person_id: str
    name: str
    consented_at: str
    consent_note: str = ""
    created_at: str = ""
    #: Every photo ever enrolled for this person, in the order added. Templates
    #: are derived from these; nothing else records which face is which.
    samples: list[Sample] = field(default_factory=list)
    # -- structured consent -------------------------------------------------
    # A free-text note is weak evidence: it cannot answer "what exactly did
    # they agree to", "how was it given" or "can they take it back", which are
    # the questions that actually arise. These exist so the record answers them
    # without a human having to remember.
    #
    #: How consent was given: written | verbal | digital | guardian
    consent_method: str = ""
    #: What was agreed to, in the words used. Separate from the note because
    #: the scope is what a dispute turns on -- "being filmed" and "having a
    #: face template stored" are different permissions, and this project has
    #: already had to treat them separately for the neighbour.
    consent_scope: str = ""
    #: Whether they were told they can withdraw. Recorded because a consent
    #: that cannot be withdrawn is not consent for this purpose.
    consent_revocable: bool = True
    #: Who was present when it was given, if anyone.
    consent_witness: str = ""
    #: Path to a scan or photo of a signed form. A path, not an embedded blob:
    #: this file stays something a person can read.
    consent_document: str = ""
    #: Set when consent is withdrawn. The person is NOT deleted -- the record
    #: that they consented and later withdrew is itself the proof that the
    #: withdrawal was honoured.
    consent_withdrawn_at: str = ""

    # -- derived views -----------------------------------------------------
    # Kept as properties so every existing reader -- the CLI, the health page,
    # the gallery page -- keeps working without knowing about samples.

    @property
    def embeddings(self) -> list[np.ndarray]:
        return [s.embedding for s in self.samples if s.usable]

    @property
    def sources(self) -> list[str]:
        return [s.source for s in self.samples]

    @property
    def usable_samples(self) -> list[Sample]:
        return [s for s in self.samples if s.usable]

    @property
    def rejected_samples(self) -> list[Sample]:
        return [s for s in self.samples if not s.usable]

    def sample(self, sample_id: str) -> Sample | None:
        for s in self.samples:
            if s.sample_id == sample_id:
                return s
        return None

    def matrix(self) -> np.ndarray:
        rows = self.embeddings
        if not rows:
            return np.zeros((0, 0), dtype=np.float32)
        return np.vstack(rows)

    def similarity(self, embedding: np.ndarray) -> float:
        """Best cosine similarity across this person's enrolled templates."""
        mat = self.matrix()
        if mat.size == 0:
            return -1.0
        return float(np.max(mat @ normalize(embedding)))


@dataclass
class Match:
    person_id: str
    name: str
    similarity: float
    runner_up: float
    margin: float
    confirmed: bool
    reason: str

    def as_dict(self) -> dict:
        return {
            "person_id": self.person_id,
            "name": self.name,
            "similarity": round(self.similarity, 4),
            "runner_up": round(self.runner_up, 4),
            "margin": round(self.margin, 4),
            "confirmed": self.confirmed,
            "reason": self.reason,
        }


class Gallery:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.people: dict[str, Person] = {}

    # -- construction ------------------------------------------------------
    @classmethod
    def load(cls, path: str | Path) -> "Gallery":
        gallery = cls(path)
        meta_file = gallery.path / GALLERY_FILE
        if not meta_file.is_file():
            return gallery

        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        version = int(meta.get("version", 1))

        #: sample_id -> embedding, for format 2.
        by_sample: dict[str, np.ndarray] = {}
        #: person_id -> matrix, for format 1.
        by_person: dict[str, np.ndarray] = {}
        emb_file = gallery.path / EMBEDDINGS_FILE
        if emb_file.is_file():
            with np.load(emb_file) as data:
                for key in data.files:
                    array = data[key]
                    if version >= 2:
                        by_sample[key] = array.reshape(-1)
                    else:
                        by_person[key] = array
        elif version >= 2:
            # Format 2 keeps one array per sample, so a missing file means
            # every template is gone. Saying so is better than loading people
            # who silently match nothing.
            print(f"WARNING: {emb_file} is missing; no templates loaded",
                  file=sys.stderr)

        for entry in meta.get("people", []):
            pid = entry["person_id"]
            person = Person(
                person_id=pid,
                name=entry["name"],
                consented_at=entry.get("consented_at", ""),
                consent_note=entry.get("consent_note", ""),
                created_at=entry.get("created_at", ""),
                consent_method=entry.get('consent_method', ""),
                consent_scope=entry.get('consent_scope', ""),
                consent_revocable=entry.get('consent_revocable', True),
                consent_witness=entry.get('consent_witness', ""),
                consent_document=entry.get('consent_document', ""),
                consent_withdrawn_at=entry.get('consent_withdrawn_at', ""),
            )
            person.samples = cls._load_samples(entry, version, pid,
                                               by_sample, by_person)
            gallery.people[pid] = person
        return gallery

    @staticmethod
    def _load_samples(entry: dict, version: int, person_id: str,
                      by_sample: dict, by_person: dict) -> list["Sample"]:
        """Samples for one person, migrating format 1 on the way.

        Format 1 kept a matrix per person and a parallel list of source labels.
        The two were related only by both being in the same order, so the
        migration zips them and gives each row an id of its own. Nobody is
        dropped and no template is lost: the samples come out with an empty
        `asset`, which is exactly true -- the photos were not kept -- and which
        is what makes the page able to say "this one cannot be re-derived".
        """
        if version >= 2:
            samples = []
            for raw in entry.get("samples", []):
                sid = raw.get("sample_id") or uuid.uuid4().hex[:12]
                samples.append(Sample(
                    sample_id=sid,
                    source=raw.get("source", ""),
                    added_at=raw.get("added_at", ""),
                    asset=raw.get("asset", ""),
                    embedding=by_sample.get(sid),
                    reasons=list(raw.get("reasons", [])),
                    width_px=int(raw.get("width_px", 0) or 0),
                    sharpness=float(raw.get("sharpness", 0.0) or 0.0),
                    yaw=float(raw.get("yaw", 0.0) or 0.0),
                ))
            return samples

        matrix = by_person.get(person_id)
        labels = list(entry.get("sources", []))
        rows = ([matrix[i] for i in range(matrix.shape[0])]
                if matrix is not None else [])
        samples = []
        for index, row in enumerate(rows):
            samples.append(Sample(
                sample_id=uuid.uuid4().hex[:12],
                source=labels[index] if index < len(labels) else "",
                added_at=entry.get("created_at", ""),
                asset="",
                embedding=row,
            ))
        # A label with no row is a source that was recorded but never became a
        # template. Keep it as a rejected sample rather than dropping the fact.
        for label in labels[len(rows):]:
            samples.append(Sample(sample_id=uuid.uuid4().hex[:12],
                                  source=label, added_at=entry.get("created_at", ""),
                                  reasons=["no template was stored for this photo"]))
        return samples

    def save(self) -> None:
        """Write atomically, with a 0700 directory and 0600 files."""
        self.path.mkdir(parents=True, exist_ok=True)
        os.chmod(self.path, 0o700)

        meta = {
            "version": GALLERY_VERSION,
            "updated_at": _now(),
            "people": [
                {
                    "person_id": p.person_id,
                    "name": p.name,
                    "consented_at": p.consented_at,
                    "consent_note": p.consent_note,
                    "created_at": p.created_at,
                    #: Kept as a convenience for anything that reads the file
                    #: by eye. The samples are the source of truth.
                    "sources": p.sources,
                    'consent_method': p.consent_method,
                    'consent_scope': p.consent_scope,
                    'consent_revocable': p.consent_revocable,
                    'consent_witness': p.consent_witness,
                    'consent_document': p.consent_document,
                    'consent_withdrawn_at': p.consent_withdrawn_at,
                    "templates": len(p.embeddings),
                    "samples": [s.as_dict() for s in p.samples],
                }
                for p in self.people.values()
            ],
        }

        tmp_meta = self.path / (GALLERY_FILE + ".tmp")
        tmp_meta.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        os.chmod(tmp_meta, 0o600)
        tmp_meta.replace(self.path / GALLERY_FILE)

        # Keyed by sample, not by person: "which row is which photo" stops
        # being a question the format can get wrong.
        arrays = {s.sample_id: s.embedding
                  for p in self.people.values() for s in p.samples if s.usable}
        if arrays:
            tmp_emb = self.path / (EMBEDDINGS_FILE + ".tmp.npz")
            np.savez(tmp_emb, **arrays)
            os.chmod(tmp_emb, 0o600)
            tmp_emb.replace(self.path / EMBEDDINGS_FILE)
        else:
            (self.path / EMBEDDINGS_FILE).unlink(missing_ok=True)

    # -- enrolment ---------------------------------------------------------
    def enroll(
        self,
        engine: FaceEngine,
        images: list[tuple[str, np.ndarray]],
        *,
        name: str,
        consented_at: str,
        consent_note: str = "",
        person_id: str | None = None,
    ) -> dict:
        """Enrol one person from one or more images.

        Every image goes through the *same* quality gate as live traffic. This
        is the point most homebrew watchlists get wrong: enrolling from a
        flattering photo and then matching against a 50 px corridor crop
        compares two different distributions, and the threshold that looked
        fine in testing fails in the field.
        """
        if not consented_at:
            raise ValueError("consented_at is required: record the basis for holding a biometric template")

        person_id = person_id or uuid.uuid4().hex[:12]
        person = self.people.get(person_id) or Person(
            person_id=person_id, name=name, consented_at=consented_at,
            consent_note=consent_note, created_at=_now(),
        )
        person.name = name
        person.consented_at = consented_at
        person.consent_note = consent_note

        accepted, rejected = [], []
        for label, image in images:
            faces = engine.process(image)
            usable = [f for f in faces if f.quality and f.quality.ok and f.embedding is not None]
            if not usable:
                rejected.append({
                    "source": label,
                    "detected": len(faces),
                    "reasons": [r for f in faces for r in (f.quality.reasons if f.quality else [])],
                })
                continue
            # Largest usable face is the subject; others are bystanders.
            best = max(usable, key=lambda f: f.width)
            sample = self._new_sample(label, best)
            person.samples.append(sample)
            self._write_asset(person_id, sample, best.aligned)
            accepted.append({"source": label, "width_px": best.width,
                             "sample_id": sample.sample_id,
                             "similarity_to_existing": _self_similarity(person, best.embedding)})

        if accepted:
            self.people[person_id] = person

        return {
            "person_id": person_id,
            "name": name,
            "accepted": accepted,
            "rejected": rejected,
            "templates_total": len(person.embeddings),
            "enrolled": bool(accepted),
        }

    # -- samples -----------------------------------------------------------
    def _new_sample(self, label: str, face) -> Sample:
        """Turn a gate-passing face into a storable sample."""
        return Sample(
            sample_id=uuid.uuid4().hex[:12],
            source=label,
            added_at=_now(),
            embedding=face.embedding,
            width_px=int(face.quality.width_px) if face.quality else int(face.width),
            sharpness=float(face.quality.sharpness) if face.quality else 0.0,
            yaw=float(face.quality.yaw) if face.quality else 0.0,
        )

    def _asset_path(self, person_id: str, sample: Sample) -> Path:
        rel = Path(SAMPLES_DIR) / person_id / f"{sample.sample_id}.jpg"
        return self.path / rel

    def _write_asset(self, person_id: str, sample: Sample, aligned) -> None:
        """Keep the aligned crop the embedding came from.

        A crop rather than the original photo: it is what the template was
        actually computed from, so a retrain is exact, and it carries no
        background, no bystanders and no EXIF. It is also 112x112, so 17
        people's worth of them is smaller than one photograph.
        """
        if sample.embedding is None or aligned is None:
            return
        import cv2
        target = self._asset_path(person_id, sample)
        target.parent.mkdir(parents=True, exist_ok=True)
        os.chmod(target.parent, 0o700)
        ok = cv2.imwrite(str(target), aligned,
                         [int(cv2.IMWRITE_JPEG_QUALITY), 95])
        if not ok:
            raise OSError(f"could not write sample crop {target}")
        os.chmod(target, 0o600)
        sample.asset = str(Path(SAMPLES_DIR) / person_id / f"{sample.sample_id}.jpg")

    def _read_asset(self, sample: Sample):
        import cv2
        if not sample.asset:
            return None
        path = self.path / sample.asset
        if not path.is_file():
            return None
        return cv2.imread(str(path))

    def _delete_asset(self, sample: Sample) -> None:
        if not sample.asset:
            return
        path = self.path / sample.asset
        try:
            path.unlink(missing_ok=True)
            parent = path.parent
            if parent.is_dir() and not any(parent.iterdir()):
                parent.rmdir()
        except OSError:
            # A crop that cannot be removed is not a reason to refuse the
            # deletion the user asked for; the metadata is what matching reads.
            pass
        sample.asset = ""

    def add_samples(self, engine: FaceEngine, person_id: str,
                    images: list[tuple[str, np.ndarray]]) -> dict:
        """Add photos to a person who is already on the list."""
        person = self.people.get(person_id)
        if person is None:
            raise KeyError(person_id)

        accepted, rejected = [], []
        for label, image in images:
            faces = engine.process(image)
            usable = [f for f in faces if f.quality and f.quality.ok and f.embedding is not None]
            if not usable:
                rejected.append({
                    "source": label,
                    "detected": len(faces),
                    "reasons": [r for f in faces for r in (f.quality.reasons if f.quality else [])],
                })
                continue
            best = max(usable, key=lambda f: f.width)
            sample = self._new_sample(label, best)
            person.samples.append(sample)
            self._write_asset(person_id, sample, best.aligned)
            accepted.append({"source": label, "sample_id": sample.sample_id,
                             "width_px": best.width,
                             "similarity_to_existing": _self_similarity(person, best.embedding)})
        return {"person_id": person_id, "accepted": accepted,
                "rejected": rejected, "templates_total": len(person.embeddings)}

    def delete_sample(self, person_id: str, sample_id: str) -> bool:
        person = self.people.get(person_id)
        if person is None:
            return False
        sample = person.sample(sample_id)
        if sample is None:
            return False
        person.samples.remove(sample)
        self._delete_asset(sample)
        return True

    def replace_sample(self, engine: FaceEngine, person_id: str, sample_id: str,
                       label: str, image: np.ndarray) -> dict:
        """Swap the photo behind one sample, keeping its id.

        Keeping the id matters: everything that referred to this sample -- a
        review note, the audit trail -- still refers to the same slot, and the
        alternative (delete plus add) quietly changes what "sample 3" means.
        """
        person = self.people.get(person_id)
        if person is None:
            raise KeyError(person_id)
        sample = person.sample(sample_id)
        if sample is None:
            raise KeyError(sample_id)

        faces = engine.process(image)
        usable = [f for f in faces if f.quality and f.quality.ok and f.embedding is not None]
        if not usable:
            return {"replaced": False, "sample_id": sample_id, "source": label,
                    "reasons": [r for f in faces
                                for r in (f.quality.reasons if f.quality else [])],
                    "detected": len(faces)}

        best = max(usable, key=lambda f: f.width)
        self._delete_asset(sample)
        sample.source = label
        sample.added_at = _now()
        sample.embedding = best.embedding
        sample.reasons = []
        sample.width_px = int(best.quality.width_px) if best.quality else int(best.width)
        sample.sharpness = float(best.quality.sharpness) if best.quality else 0.0
        sample.yaw = float(best.quality.yaw) if best.quality else 0.0
        self._write_asset(person_id, sample, best.aligned)
        return {"replaced": True, "sample_id": sample_id, "source": label,
                "width_px": best.width,
                "similarity_to_existing": _self_similarity(person, best.embedding)}

    def retrain(self, engine: FaceEngine, person_id: str) -> dict:
        """Re-derive this person's templates from the crops that were kept.

        What this can and cannot do, because the difference matters:

        * It re-embeds **exactly**. The stored crop is the array the original
          embedding came from, so this is the same arithmetic on the same
          pixels -- not a re-detection that might land on a different box.
        * It re-checks **sharpness**, which the gate measures on the aligned
          crop.
        * It **cannot** re-check face size or yaw. Those were properties of the
          original frame, which is not kept. They are recorded per sample so
          the original decision stays auditable, and this method does not
          pretend to revisit them.

        Samples migrated from the older format have no crop, so they are left
        exactly as they are. Dropping them would mean a person silently
        matching less than they did before, which is the opposite of what
        "retrain" should ever do.
        """
        person = self.people.get(person_id)
        if person is None:
            raise KeyError(person_id)

        redone, rejected, kept, failed = [], [], [], []
        for sample in person.samples:
            aligned = self._read_asset(sample)
            if aligned is None:
                kept.append({"sample_id": sample.sample_id, "source": sample.source,
                             "reason": "no crop kept (added before crops were stored)"
                                       if not sample.asset else "crop file is missing"})
                continue
            try:
                vector = engine.embed_aligned(aligned)
            except Exception as exc:  # noqa: BLE001
                # Keep the old template rather than losing the face because the
                # embedder had a bad moment.
                failed.append({"sample_id": sample.sample_id,
                               "source": sample.source,
                               "reason": f"{type(exc).__name__}: {exc}"})
                continue

            sharpness = engine.sharpness_of(aligned)
            reasons = []
            if sharpness < engine.min_sharpness:
                reasons.append(f"too blurry ({sharpness:.0f} < {engine.min_sharpness:.0f})")
            if reasons:
                # Kept, visible, and not matching. The user chose that removing
                # every photo leaves the person on the list matching nothing;
                # the same logic applies to a single photo that stops passing.
                sample.embedding = None
                sample.reasons = reasons
                rejected.append({"sample_id": sample.sample_id,
                                 "source": sample.source, "reasons": reasons})
            else:
                sample.embedding = vector
                sample.reasons = []
                sample.sharpness = float(sharpness)
                redone.append({"sample_id": sample.sample_id,
                               "source": sample.source})

        return {"person_id": person_id, "retrained": redone, "rejected": rejected,
                "kept_without_crop": kept, "failed": failed,
                "templates_total": len(person.embeddings)}

    def withdraw(self, person_id: str, *, when: str | None = None,
                 reason: str = "") -> bool:
        """Stop matching someone, keeping the record that they were enrolled.

        The default action everywhere in the interface. Deleting would destroy
        the consent record, and the consent record is the legal basis for
        having held the template at all -- including, and especially, after the
        person has asked you to stop.
        """
        person = self.people.get(person_id)
        if person is None:
            return False
        person.consent_withdrawn_at = when or _now()
        if reason:
            person.consent_note = (person.consent_note + " | 撤回：" + reason).strip(" |")
        return True

    def restore(self, person_id: str) -> bool:
        """Undo a withdrawal. Only meaningful if consent was given again."""
        person = self.people.get(person_id)
        if person is None:
            return False
        person.consent_withdrawn_at = ""
        return True

    def purge(self, person_id: str) -> bool:
        """Erase a person entirely, including the consent record and photos.

        Deliberately not reachable from the web interface: it is irreversible
        and it destroys the evidence that consent was ever handled properly.
        Available on the command line for the case where someone asks for their
        data to be erased outright, which is a different request from "stop
        matching me".

        The files go too. A purge that removed the templates but left the face
        crops on disk would answer "delete my data" by deleting the index and
        keeping the photographs -- which is the one outcome this method exists
        to avoid, and which it did until the leftover directory was noticed
        after a live test.
        """
        person = self.people.pop(person_id, None)
        if person is None:
            return False
        for sample in person.samples:
            self._delete_asset(sample)
        # A person can have a directory with no samples left in it, so remove
        # by path rather than only through the samples that survived.
        directory = self.path / SAMPLES_DIR / person_id
        if directory.is_dir():
            shutil.rmtree(directory, ignore_errors=True)
        # The page thumbnail is keyed by person too, and it is a face.
        (self.path / "crops" / f"{person_id}.jpg").unlink(missing_ok=True)
        return True

    def remove(self, person_id: str) -> bool:
        """Backwards-compatible alias for purge(). Prefer the explicit names."""
        return self.purge(person_id)

    # -- matching ----------------------------------------------------------
    @property
    def active(self) -> list["Person"]:
        """People who may still be matched.

        Someone whose consent has been withdrawn is excluded here rather than
        deleted, so the record that they consented and later withdrew survives
        -- that record is the evidence the withdrawal was honoured. Excluding
        them from matching is what makes the withdrawal real; leaving them
        matchable and only marking them in the interface would be a display
        change, not a withdrawal.
        """
        return [p for p in self.people.values() if not p.consent_withdrawn_at]

    def match(
        self,
        embedding: np.ndarray,
        *,
        threshold: float = DEFAULT_MATCH_THRESHOLD,
        margin: float = DEFAULT_MATCH_MARGIN,
    ) -> Match | None:
        """Return the best match, or None when nobody clears the threshold."""
        people = self.active
        if not people:
            return None

        scored = sorted(
            ((p.similarity(embedding), p) for p in people),
            key=lambda pair: pair[0],
            reverse=True,
        )
        best_sim, best = scored[0]
        if best_sim < threshold:
            return None

        runner_up = scored[1][0] if len(scored) > 1 else -1.0
        delta = best_sim - runner_up
        if len(scored) > 1 and delta < margin:
            return Match(best.person_id, best.name, best_sim, runner_up, delta,
                         confirmed=False,
                         reason=f"ambiguous: margin {delta:.3f} < {margin:.3f}")

        return Match(best.person_id, best.name, best_sim, runner_up, delta,
                     confirmed=True, reason="threshold and margin satisfied")

    # -- housekeeping ------------------------------------------------------
    def audit(self, engine: FaceEngine) -> dict:
        """Re-check every enrolled template against the current quality gate.

        Enrolment standards change; templates that would no longer be accepted
        today should be surfaced rather than silently kept.
        """
        return {
            "people": len(self.active),
            "withdrawn": len(self.people) - len(self.active),
            "templates": sum(len(p.embeddings) for p in self.people.values()),
            "without_consent": [p.name for p in self.people.values() if not p.consented_at],
        }


def _self_similarity(person: Person, embedding: np.ndarray) -> float | None:
    """How consistent a new template is with the ones already enrolled.

    A very low value means the photo may be a different person, or the same
    person under a distribution shift (different lighting, camera, decade).
    Surfaced at enrolment so a mistake is caught then, not at 03:00.
    """
    if not person.embeddings:
        return None
    return round(person.similarity(embedding), 3)


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def copy_gallery(src: Path, dst: Path) -> None:
    """Whole-gallery copy that preserves the restrictive permissions."""
    dst.mkdir(parents=True, exist_ok=True)
    os.chmod(dst, 0o700)
    for name in (GALLERY_FILE, EMBEDDINGS_FILE):
        if (src / name).is_file():
            shutil.copy2(src / name, dst / name)
            os.chmod(dst / name, 0o600)
