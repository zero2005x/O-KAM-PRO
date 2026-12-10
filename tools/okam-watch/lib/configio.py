#!/usr/bin/env python3
"""Safe writes to config.json, with validation.

Why not just `json.dump`
------------------------
The config is the only thing standing between a mistyped number and a service
that either never alerts or alerts constantly, and it is edited from a web form
by people who are not going to read the code. Three things follow:

* **Validate before writing.** A `match_threshold` of 5.5 (a plausible typo for
  0.55) makes every stranger a confirmed match. A `forbidden_window` of "25:00"
  makes the night rule never fire. Both are silent.
* **Write atomically.** A crash between truncate and write leaves an empty
  config, and the service then runs on defaults that nobody chose.
* **Keep a backup.** The previous file is copied aside first, because the most
  likely call for it is "it worked before I changed that".

Validation is deliberately narrow: it rejects what is certainly wrong and warns
about what is merely consequential. It does not try to decide whether 0.55 or
0.62 is the better threshold -- that depends on the corridor, and the project
already measured how to find out (`okam-watch protocol`).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import shutil
from pathlib import Path

TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")

#: Rules the interface may change, with their type and bounds. Anything not in
#: here is left alone: the interface should not be able to rewrite a path or
#: point the service at a different credentials file.
RULE_SPEC: dict[str, tuple] = {
    "forbidden_window":   ("window", None, None),
    "match_threshold":    ("float", 0.30, 0.95),
    "low_confidence_band": ("float", 0.0, 0.30),
    "cooldown_seconds":   ("int", 0, 86400),
    "notify_known_in_hours":   ("bool", None, None),
    "suppress_known_always":   ("bool", None, None),
    "notify_stranger_in_hours": ("bool", None, None),
}

TOP_SPEC: dict[str, tuple] = {
    "poll_seconds":  ("int", 5, 3600),
    "digest_hour":   ("int", 0, 23),
    "retention_days": ("int", 1, 3650),
    "unreachable_after_failures": ("int", 1, 100),
}

CLOUD_SPEC: dict[str, tuple] = {
    "enabled":            ("bool", None, None),
    "timezone":           ("str", None, None),
    "freshness_seconds":  ("int", 10, 3600),
    "cloud_fallback_after": ("int", 1, 100),
}

NOTIFY_TOP_SPEC: dict[str, tuple] = {
    "include_photo": ("bool", None, None),
}


class ConfigError(ValueError):
    """Anything the caller should show the user rather than log."""


def _coerce(name: str, value, spec: tuple):
    kind, low, high = spec
    if kind == "bool":
        if isinstance(value, bool):
            return value
        text = str(value).strip().lower()
        if text in ("true", "1", "on", "yes"):
            return True
        if text in ("false", "0", "off", "no", ""):
            return False
        raise ConfigError(f"{name}: expected true/false, got {value!r}")
    if kind == "int":
        try:
            number = int(str(value).strip())
        except (TypeError, ValueError):
            raise ConfigError(f"{name}: expected a whole number, got {value!r}") from None
        if low is not None and not (low <= number <= high):
            raise ConfigError(f"{name}: {number} is outside {low}..{high}")
        return number
    if kind == "float":
        try:
            number = float(str(value).strip())
        except (TypeError, ValueError):
            raise ConfigError(f"{name}: expected a number, got {value!r}") from None
        if low is not None and not (low <= number <= high):
            raise ConfigError(f"{name}: {number} is outside {low}..{high}")
        return round(number, 4)
    if kind == "window":
        if isinstance(value, (list, tuple)) and len(value) == 2:
            start, end = str(value[0]).strip(), str(value[1]).strip()
        elif isinstance(value, str):
            parts = re.split(r"[\s,\-–]+", value.strip())
            if len(parts) != 2:
                raise ConfigError(
                    f"{name}: expected two times like 23:00-06:00, got {value!r}")
            start, end = parts
        else:
            raise ConfigError(f"{name}: expected two times, got {value!r}")
        for label, text in (("start", start), ("end", end)):
            if not TIME_RE.match(text):
                raise ConfigError(
                    f"{name}: {label} {text!r} is not a 24-hour HH:MM time")
        return [start, end]
    if kind == "str":
        return str(value).strip()
    raise ConfigError(f"{name}: unsupported kind {kind}")


#: Top-level sections the interface may touch, as {section: label}. Anything
#: else in a patch is REJECTED rather than ignored. The first version ignored
#: unknown sections, which meant a request to change `paths.store` came back
#: "saved" while changing nothing -- the caller believes it worked, and the
#: mistake surfaces later as a service reading the old path.
EDITABLE_SECTIONS = {"rules": "rules", "cloud": "cloud"}
EDITABLE_SPECIAL = {"_top", "_notify"}


def validate_patch(patch: dict) -> dict:
    """Check a partial settings update and return the coerced values.

    Raises ConfigError with a message meant to be shown to whoever typed it.
    """
    if not isinstance(patch, dict):
        raise ConfigError("expected an object of settings")
    unknown = [k for k in patch
               if k not in EDITABLE_SECTIONS and k not in EDITABLE_SPECIAL]
    if unknown:
        raise ConfigError(
            "these settings cannot be changed from the interface: "
            + ", ".join(sorted(unknown))
            + "  (paths and credentials are deliberately not editable here)")

    out: dict = {}
    for section, spec, label in (("rules", RULE_SPEC, "rules"),
                                 ("cloud", CLOUD_SPEC, "cloud")):
        incoming = patch.get(section)
        if not isinstance(incoming, dict):
            continue
        clean = {}
        for key, value in incoming.items():
            if key.startswith("_"):
                continue
            if key not in spec:
                raise ConfigError(f"{label}.{key} is not editable from here")
            clean[key] = _coerce(f"{label}.{key}", value, spec[key])
        out[section] = clean

    for key, value in (patch.get("_top") or {}).items():
        if key not in TOP_SPEC:
            raise ConfigError(f"{key} is not editable from here")
        out.setdefault("_top", {})[key] = _coerce(key, value, TOP_SPEC[key])

    for key, value in (patch.get("_notify") or {}).items():
        if key not in NOTIFY_TOP_SPEC:
            raise ConfigError(f"notify.{key} is not editable from here")
        out.setdefault("_notify", {})[key] = _coerce(f"notify.{key}",
                                                     value, NOTIFY_TOP_SPEC[key])
    return out


def warnings_for(before: dict, after: dict) -> list[str]:
    """Consequences worth saying out loud before the change is saved.

    Not errors. A threshold of 0.9 is a legitimate thing to want; it is also
    the setting that makes the system miss people, and whoever moved it should
    have that in front of them rather than discover it at the door.
    """
    notes: list[str] = []
    b_rules = (before.get("rules") or {})
    a_rules = (after.get("rules") or {})

    old_t = b_rules.get("match_threshold")
    new_t = a_rules.get("match_threshold", old_t)
    if new_t is not None and old_t is not None and abs(new_t - old_t) > 1e-9:
        if new_t > old_t:
            notes.append(
                f"辨識門檻從 {old_t} 提高到 {new_t}：陌生人誤認成自己人的機會降低，"
                f"但自己人沒被認出來的機會上升。實測間隙是 0.94–0.97（命中）對 "
                f"0.06–0.13（冒名），所以 0.55–0.90 之間都還算安全。")
        else:
            notes.append(
                f"辨識門檻從 {old_t} 降低到 {new_t}：自己人更容易被認出，"
                f"但陌生人被誤認為自己人的風險上升。")

    old_w = b_rules.get("forbidden_window")
    new_w = a_rules.get("forbidden_window", old_w)
    if new_w is not None and old_w is not None and list(new_w) != list(old_w):
        notes.append(
            f"禁止時段從 {old_w[0]}-{old_w[1]} 改為 {new_w[0]}-{new_w[1]}："
            f"這段時間內未被全天略過規則排除的人員會立即通知。")

    b_str = b_rules.get("notify_stranger_in_hours", True)
    a_str = a_rules.get("notify_stranger_in_hours", b_str)
    if bool(a_str) != bool(b_str):
        if a_str:
            notes.append("白天陌生人也會立即通知。名單越空，通知越多 —— "
                         "實測鄰居每天約 37 筆，冷卻會壓到每 30 分鐘一則。")
        else:
            notes.append("白天陌生人改為只進摘要，不再立即通知。")

    old_f = ((before.get("cloud") or {}).get("freshness_seconds"))
    new_f = ((after.get("cloud") or {}).get("freshness_seconds", old_f))
    if new_f is not None and old_f is not None and new_f != old_f:
        if new_f < old_f:
            notes.append(
                f"取像時限從 {old_f} 秒縮短到 {new_f} 秒：更多事件會因為"
                f"「來不及取像」而被記錄為未取得影像。")

    new_enabled = (after.get("cloud") or {}).get("enabled")
    if new_enabled is False:
        notes.append("關閉雲端觸發後，服務每一輪都會喚醒相機。"
                     "相機是電池供電且連續使用後會拒絕連線 —— 這會很快耗光它。")
    return notes


class ConfigFile:
    """Read, validate and write config.json without ever truncating it."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def read(self) -> dict:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ConfigError(f"cannot read {self.path}: {exc}") from None

    def write(self, doc: dict) -> Path:
        """Atomic write, with the previous version copied aside first."""
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = self.path.with_name(f"{self.path.name}.bak-{stamp}")
        if self.path.is_file():
            shutil.copy2(self.path, backup)
            os.chmod(backup, 0o600)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n",
                       encoding="utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(self.path)
        return backup

    def apply(self, patch: dict, *, actor: str) -> tuple[dict, list[str], Path]:
        """Validate, warn, write. Returns (new_doc, warnings, backup_path).

        `actor` is accepted so the caller cannot forget that this is an
        attributed change; the audit entry itself is written by the caller,
        which knows the request context.
        """
        clean = validate_patch(patch)
        before = self.read()
        after = json.loads(json.dumps(before))     # deep copy

        for section in ("rules", "cloud"):
            if section in clean:
                target = after.setdefault(section, {})
                for key, value in clean[section].items():
                    target[key] = value
        for key, value in (clean.get("_top") or {}).items():
            after[key] = value
        for key, value in (clean.get("_notify") or {}).items():
            after.setdefault("notify", {})[key] = value

        notes = warnings_for(before, after)
        backup = self.write(after)
        return after, notes, backup
