#!/usr/bin/env python3
"""Produce a credential-safe inventory of O-KAM private app data.

The script never prints preference values or raw database cells. It reports
preference key names, SQLite schemas, row counts, cache URL origins/paths, and
JSON key shapes. Values for identifier- or credential-like keys are always
redacted.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any


SENSITIVE_KEY = re.compile(
    r"pass|pwd|token|secret|auth|cookie|session|email|phone|account|user|uid|did|"
    r"device.?id|camera.?id|mac|access.?key|refresh",
    re.IGNORECASE,
)
# Camera identifiers in this app are normally uppercase prefixes followed by a
# long alphanumeric suffix. Keep ordinary schema names such as request_date.
IDENTIFIER = re.compile(r"(?<![A-Z0-9])(?:[A-Z]{2,}[A-Z0-9]{8,}|\d{8,})(?![A-Z0-9])")
EMAIL = re.compile(r"(?i)\b[^\s@]+@[^\s@]+\.[^\s@]+\b")


def redact_text(value: str) -> str:
    value = EMAIL.sub("<redacted-email>", value)
    return IDENTIFIER.sub("<redacted-id>", value)


def digest(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()[:12]


def preference_inventory(path: Path) -> list[dict[str, Any]]:
    root = ET.parse(path).getroot()
    result: list[dict[str, Any]] = []
    for item in root:
        key = redact_text(item.attrib.get("name", "<unnamed>"))
        if "value" in item.attrib:
            raw = item.attrib["value"].encode("utf-8", "replace")
        else:
            raw = (item.text or "").encode("utf-8", "replace")
        result.append(
            {
                "key": key,
                "type": item.tag,
                "bytes": len(raw),
                "sha256_prefix": digest(raw),
            }
        )
    return result


def json_shape(value: Any, *, key: str = "", depth: int = 0) -> Any:
    if depth >= 6:
        return "<max-depth>"
    if isinstance(value, dict):
        return {
            redact_text(str(child_key)): (
                "<redacted>"
                if SENSITIVE_KEY.search(str(child_key))
                else json_shape(child, key=str(child_key), depth=depth + 1)
            )
            for child_key, child in sorted(value.items(), key=lambda entry: str(entry[0]))
        }
    if isinstance(value, list):
        samples = value[:2]
        return {
            "type": "list",
            "length": len(value),
            "samples": [json_shape(item, key=key, depth=depth + 1) for item in samples],
        }
    if isinstance(value, str):
        parsed = urllib.parse.urlsplit(value)
        if parsed.scheme in {"http", "https", "ws", "wss"} and parsed.hostname:
            return {"url": f"{parsed.scheme}://{parsed.hostname}{parsed.path}"}
        if SENSITIVE_KEY.search(key):
            return "<redacted>"
        return {"type": "string", "bytes": len(value.encode("utf-8"))}
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, (int, float)):
        return {"type": type(value).__name__}
    return {"type": type(value).__name__}


def safe_url(value: str) -> str | None:
    parsed = urllib.parse.urlsplit(value)
    if parsed.scheme not in {"http", "https", "ws", "wss"} or not parsed.hostname:
        return None
    return redact_text(f"{parsed.scheme}://{parsed.hostname}{parsed.path}")


def database_inventory(path: Path) -> dict[str, Any]:
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    tables = [
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        )
        if not row[0].startswith("sqlite_")
    ]
    result: dict[str, Any] = {}
    for table in tables:
        quoted = '"' + table.replace('"', '""') + '"'
        columns = [dict(row) for row in connection.execute(f"PRAGMA table_info({quoted})")]
        count = connection.execute(f"SELECT COUNT(*) FROM {quoted}").fetchone()[0]
        samples: list[dict[str, Any]] = []
        for row in connection.execute(f"SELECT * FROM {quoted} LIMIT 20"):
            sample: dict[str, Any] = {}
            for column, cell in zip(row.keys(), row):
                safe_column = redact_text(column)
                if cell is None or isinstance(cell, (int, float)):
                    sample[safe_column] = {"type": type(cell).__name__}
                    continue
                raw = cell if isinstance(cell, bytes) else str(cell).encode("utf-8", "replace")
                text = raw.decode("utf-8", "replace")
                url = safe_url(text)
                if url:
                    sample[safe_column] = {"url": url, "bytes": len(raw)}
                    continue
                try:
                    parsed_json = json.loads(text)
                except json.JSONDecodeError:
                    sample[safe_column] = {
                        "type": "blob" if isinstance(cell, bytes) else "string",
                        "bytes": len(raw),
                        "sha256_prefix": digest(raw),
                    }
                else:
                    sample[safe_column] = {
                        "type": "json",
                        "bytes": len(raw),
                        "shape": json_shape(parsed_json),
                    }
            samples.append(sample)
        result[redact_text(table)] = {
            "row_count": count,
            "columns": [
                {
                    "name": redact_text(str(column["name"])),
                    "type": column["type"],
                    "notnull": bool(column["notnull"]),
                    "pk": bool(column["pk"]),
                }
                for column in columns
            ],
            "samples": samples,
        }
    connection.close()
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preferences", type=Path, required=True)
    parser.add_argument("--database", type=Path, required=True)
    args = parser.parse_args()
    report = {
        "preferences": preference_inventory(args.preferences),
        "database": database_inventory(args.database),
    }
    print(json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
