"""Hard-ish quota enforcement with in-flight reservations.

The previous check was "used + 32 MiB < quota" immediately before writing. Two
concurrent events, or one clip bigger than the reserve, could still cross the
limit, and the ring/database/temp files were not part of any decision.

Scope (documented, tested):

  * ``quota_bytes`` covers **retained** data: clips, snapshots, continuous
    segments and the database. This is what "seven days of events" means.
  * the ring is a transient buffer with its own byte cap (``ring_max_bytes``);
  * temp assembly dirs are bounded by the per-clip cap and cleaned on failure;
  * an independent filesystem guard refuses writes when free space would drop
    below ``min_free_bytes``.

Every event takes a reservation *before* touching the disk and releases it
after the clip/snapshot/DB row exist. Reservations are serialized by one lock,
so ``retained + reserved + request <= quota`` holds for all in-flight writers.
"""

from __future__ import annotations

import shutil
import threading
import time

from .config import Config
from . import retention


class BudgetError(RuntimeError):
    def __init__(self, reason: str, detail: str):
        super().__init__(detail)
        self.reason = reason
        self.detail = detail


class Reservation:
    def __init__(self, budget: "StorageBudget", amount: int, label: str):
        self.budget = budget
        self.amount = amount
        self.label = label
        self._released = False

    def release(self, actual: int | None = None) -> None:
        if self._released:
            return
        self._released = True
        self.budget.release(self.amount, actual=actual)

    def __enter__(self) -> "Reservation":
        return self

    def __exit__(self, *exc) -> None:
        self.release()


class StorageBudget:
    def __init__(self, config: Config):
        self.config = config
        self._lock = threading.Lock()
        self._reserved = 0
        self._denied = 0
        self._last_denied: dict | None = None

    # -- accounting ------------------------------------------------------
    def _retained(self) -> int:
        return retention.retained_usage(self.config)["total"]

    def acquire(self, amount: int, *, label: str = "") -> Reservation:
        amount = max(0, int(amount))
        with self._lock:
            retained = self._retained()
            try:
                free = shutil.disk_usage(self.config.data_dir).free
            except OSError:
                free = 0
            quota = self.config.quota_bytes
            if quota and retained + self._reserved + amount > quota:
                detail = (
                    f"quota exceeded: retained={retained} reserved={self._reserved} "
                    f"quota={quota} requested={amount}"
                )
                self._deny("quota", detail)
                raise BudgetError("quota", detail)
            min_free = self.config.min_free_bytes
            if min_free and free - amount < min_free:
                detail = (
                    f"disk reserve: free={free} min_free={min_free} "
                    f"requested={amount}"
                )
                self._deny("disk", detail)
                raise BudgetError("disk", detail)
            self._reserved += amount
        return Reservation(self, amount, label)

    def release(self, amount: int, *, actual: int | None = None) -> None:
        with self._lock:
            self._reserved = max(0, self._reserved - max(0, int(amount)))
            if actual is not None:
                self._last_actual = int(actual)

    def _deny(self, reason: str, detail: str) -> None:
        self._denied += 1
        self._last_denied = {
            "at": time.time(),
            "reason": reason,
            "detail": detail,
        }

    def status(self) -> dict:
        retained = retention.retained_usage(self.config)
        try:
            disk = shutil.disk_usage(self.config.data_dir)
        except OSError:
            disk = None
        with self._lock:
            reserved = self._reserved
        quota = self.config.quota_bytes
        allowance = max(self.config.max_clip_bytes, 1)
        headroom = max(0, quota - retained["total"] - reserved) if quota else None
        if quota and retained["total"] > quota:
            state = "over_quota"
        elif quota and (retained["total"] + reserved + allowance) > quota:
            state = "low_headroom"
        elif disk and disk.free < self.config.min_free_bytes + allowance:
            state = "low_disk"
        else:
            state = "ok"
        return {
            "state": state,
            "scope": "retained:clips+snapshots+segments+database",
            "retained_bytes": retained["total"],
            "usage": retained,
            "reserved_bytes": reserved,
            "quota_bytes": quota,
            "headroom_bytes": headroom,
            "clip_allowance_bytes": allowance,
            "disk_free_bytes": disk.free if disk else None,
            "disk_total_bytes": disk.total if disk else None,
            "min_free_bytes": self.config.min_free_bytes,
            "ring_bytes": retention._walk_bytes(self.config.ring_dir),  # noqa: SLF001
            "ring_max_bytes": self.config.ring_max_bytes,
            "denied": self._denied,
            "last_denied": self._last_denied,
        }
