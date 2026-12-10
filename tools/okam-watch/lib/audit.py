#!/usr/bin/env python3
"""Audit log: who changed what, and when.

Why this exists
---------------
The interface can now change the watchlist, the alert rules and the notification
channels, and it is used by more than one person, each with their own login. A
shared password would have made this pointless -- the point of per-person
accounts is precisely that a change can be attributed.

It also answers questions that come up later and cannot be reconstructed: when
did this person get added, who removed them, when did the night window change,
was anyone enrolled while a visitor was staying.

What is deliberately NOT recorded
---------------------------------
Secret values. A channel change is logged as "telegram token: replaced", never
with the token. An audit log is read by people and copied into bug reports; it
must not become the place credentials accumulate -- which is the exact failure
this project already fixed once, when wake keys were found inline in five
scripts.

Storage
-------
A table in the same SQLite file as the events. Not a separate log file: it
should be backed up, purged and protected exactly like the events, and a second
file is a second thing to forget.
"""
from __future__ import annotations

import datetime as dt
import json
import sqlite3
from dataclasses import dataclass

SCHEMA = """
CREATE TABLE IF NOT EXISTS audit (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    at         REAL    NOT NULL,        -- epoch seconds
    local_time TEXT    NOT NULL,
    actor      TEXT    NOT NULL,        -- account username, or "cli"
    ip         TEXT,                    -- where the change came from
    action     TEXT    NOT NULL,        -- enroll | withdraw | purge | rule | channel | account
    target     TEXT,                    -- person id, channel name, setting name
    detail     TEXT,                    -- human-readable, secrets already removed
    before     TEXT,                    -- JSON, secrets replaced with a marker
    after      TEXT
);
CREATE INDEX IF NOT EXISTS idx_audit_at ON audit(at);
"""

#: Field names whose values are never written to the log, at any level.
#:
#: `topic` is here because on ntfy.sh the topic name *is* the credential: it is
#: the only thing protecting the messages, and those messages carry the event
#: photo. `did` is the camera's device identifier, which this project treats as
#: not-for-commit for the same reason it treats the phone serial that way.
#:
#: Both were missed by the first version of this list, which a test caught by
#: scanning the resulting database for the values rather than reading the code.
SECRET_KEYS = ("token", "password", "secret", "pass", "webhook", "key",
               "topic", "did")

#: Written in place of a secret value.
REDACTED = "<redacted>"


def _scrub(value, depth: int = 0):
    """Replace anything secret-looking with a marker, recursively.

    Applied to both the before and after images. It runs on nested structures
    because the config nests: notify.telegram.token is three levels down from
    the dict a caller hands over.
    """
    if depth > 6:
        return "…"
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if any(word in str(k).lower() for word in SECRET_KEYS):
                # Preserve whether it was set: "was empty, now set" is the
                # useful fact about a credential, and it is not the value.
                out[k] = REDACTED if v else ""
            else:
                out[k] = _scrub(v, depth + 1)
        return out
    if isinstance(value, list):
        return [_scrub(v, depth + 1) for v in value]
    if isinstance(value, str) and len(value) > 200:
        return value[:200] + f"…(+{len(value) - 200})"
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    # Anything else -- Path, set, datetime, a dataclass -- is stringified.
    # `resolve_paths()` turns paths.* into pathlib.Path, and json.dumps then
    # refuses the whole document, which is how every audit entry in a test run
    # failed silently until the swallow was made loud. Coercing here means a
    # new type in the config can never take the audit log down with it.
    if isinstance(value, (list, tuple)):
        return [_scrub(v, depth + 1) for v in value]
    return str(value)


@dataclass
class AuditEntry:
    local_time: str
    actor: str
    action: str
    target: str = ""
    detail: str = ""
    ip: str = ""
    before: str = ""
    after: str = ""

    def as_dict(self) -> dict:
        return {"time": self.local_time, "actor": self.actor,
                "action": self.action, "target": self.target,
                "detail": self.detail, "ip": self.ip,
                "before": self.before, "after": self.after}


class AuditLog:
    """Append-only within its connection; rows are only ever added or purged."""

    def __init__(self, path: str) -> None:
        self.path = str(path)
        self._conn = sqlite3.connect(self.path)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "AuditLog":
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    # -- writing -----------------------------------------------------------
    def record(self, actor: str, action: str, *, target: str = "",
               detail: str = "", ip: str = "",
               before=None, after=None) -> int:
        now = dt.datetime.now()
        b = json.dumps(_scrub(before), ensure_ascii=False, sort_keys=True) if before is not None else ""
        a = json.dumps(_scrub(after), ensure_ascii=False, sort_keys=True) if after is not None else ""
        # The detail string is written by callers and is the easiest place for a
        # secret to slip in unnoticed, so it is checked as well.
        if any(word in detail.lower() for word in SECRET_KEYS) and "replaced" not in detail.lower():
            detail = detail + "  [contains a credential-related word; value not recorded]"
        cur = self._conn.execute(
            """INSERT INTO audit (at, local_time, actor, ip, action, target,
                                  detail, before, after)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (now.timestamp(), now.isoformat(timespec="seconds"), actor, ip,
             action, target, detail, b, a))
        self._conn.commit()
        return int(cur.lastrowid)

    # -- reading -----------------------------------------------------------
    def recent(self, limit: int = 200) -> list[AuditEntry]:
        rows = self._conn.execute(
            "SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [AuditEntry(local_time=r["local_time"], actor=r["actor"],
                           action=r["action"], target=r["target"] or "",
                           detail=r["detail"] or "", ip=r["ip"] or "",
                           before=r["before"] or "", after=r["after"] or "")
                for r in rows]

    def purge(self, retention_days: int) -> int:
        cutoff = (dt.datetime.now()
                  - dt.timedelta(days=retention_days)).timestamp()
        cur = self._conn.execute("DELETE FROM audit WHERE at < ?", (cutoff,))
        self._conn.commit()
        return cur.rowcount


def diff_settings(before: dict, after: dict, *, prefix: str = "") -> list[str]:
    """Human-readable list of what changed between two settings dicts.

    Used instead of dumping both blobs: "match_threshold: 0.55 -> 0.62" is what
    someone reads, and a JSON diff of the whole config is what they scroll past.
    """
    changes: list[str] = []
    for key in sorted(set(before) | set(after)):
        if key.startswith("_"):
            continue
        path = f"{prefix}{key}"
        b, a = before.get(key, "<unset>"), after.get(key, "<unset>")
        if isinstance(b, dict) and isinstance(a, dict):
            changes.extend(diff_settings(b, a, prefix=f"{path}."))
            continue
        if b == a:
            continue
        secret = any(word in path.lower() for word in SECRET_KEYS)
        if secret:
            changes.append(f"{path}: {'set' if b else 'empty'} -> "
                           f"{'set' if a else 'empty'}")
        else:
            changes.append(f"{path}: {b!r} -> {a!r}")
    return changes
