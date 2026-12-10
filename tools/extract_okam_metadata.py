#!/usr/bin/env python3
"""Extract non-secret device capabilities from O-KAM's Dio cache."""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import urllib.parse
from collections import Counter
from pathlib import Path
from typing import Any


IDENTIFIER = re.compile(r"(?<![A-Z0-9])(?:[A-Z]{2,}[A-Z0-9]{8,}|\d{8,})(?![A-Z0-9])")
SAFE_KEYS = {
    "model",
    "mode",
    "role",
    "type",
    "action",
    "dz",
    "cWakeup",
    "online",
    "status",
    "firmware",
    "firmwareVersion",
    "fw_version",
    "version",
    "product",
    "deviceType",
}


def redact(value: str) -> str:
    return IDENTIFIER.sub("<redacted-id>", value)


def walk(value: Any, *, safe_values: dict[str, Counter[str]], urls: Counter[str]) -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            if key in SAFE_KEYS and isinstance(child, (str, int, float, bool)):
                rendered = redact(str(child))
                if len(rendered) <= 128:
                    safe_values[key][rendered] += 1
            walk(child, safe_values=safe_values, urls=urls)
        return
    if isinstance(value, list):
        for child in value:
            walk(child, safe_values=safe_values, urls=urls)
        return
    if isinstance(value, str):
        parsed = urllib.parse.urlsplit(value)
        if parsed.scheme in {"http", "https", "ws", "wss"} and parsed.hostname:
            urls[redact(f"{parsed.scheme}://{parsed.hostname}{parsed.path}")] += 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    args = parser.parse_args()
    connection = sqlite3.connect(f"file:{args.database}?mode=ro", uri=True)
    safe_values: dict[str, Counter[str]] = {key: Counter() for key in sorted(SAFE_KEYS)}
    urls: Counter[str] = Counter()
    decoded = 0
    for (content,) in connection.execute("SELECT content FROM cache_dio"):
        raw = content if isinstance(content, bytes) else str(content).encode("utf-8", "replace")
        try:
            value = json.loads(raw.decode("utf-8"))
        except (UnicodeError, json.JSONDecodeError):
            continue
        decoded += 1
        walk(value, safe_values=safe_values, urls=urls)
    connection.close()
    report = {
        "decoded_cache_entries": decoded,
        "safe_values": {
            key: dict(counter.most_common()) for key, counter in safe_values.items() if counter
        },
        "url_origins": dict(Counter(urllib.parse.urlsplit(url).hostname for url in urls)),
        "url_paths": dict(urls.most_common(20)),
    }
    print(json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
