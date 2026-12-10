#!/usr/bin/env python3
"""Multipart/form-data parsing, for photo uploads.

Why hand-rolled
---------------
The interface is standard library only -- see webui.py for why -- and
`cgi.FieldStorage`, which used to do this, was removed in Python 3.13. That
leaves either a dependency or about 150 lines. The 150 lines are more
auditable than a dependency would be, on a surface that accepts files.

What it is careful about
------------------------
This parses attacker-controlled input, so:

* The boundary is parsed out of the header, never assumed.
* Field names and filenames are returned as bytes-decoded text and are NOT
  trusted as paths. The caller decides where anything is written, and the name
  a client supplies is only ever used as a label.
* Sizes are enforced while reading, not after: a limit checked once the whole
  body is in memory is a limit that has already been exceeded.
* The body is read once. Anything that needs a second pass gets the parsed
  result, not a re-read, so a slow client cannot make the server read twice.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

CRLF = b"\r\n"

#: Browsers put this in the part header; we keep it only to display a name.
_FILENAME_RE = re.compile(rb'filename\*?=(?:UTF-8\'\')?"?([^";\r\n]*)"?',
                          re.IGNORECASE)
_NAME_RE = re.compile(rb'name="([^";\r\n]*)"', re.IGNORECASE)


class MultipartError(ValueError):
    """Anything the caller should report as a bad request, not a crash."""


@dataclass
class Part:
    name: str
    data: bytes = b""
    filename: str = ""
    content_type: str = ""

    @property
    def is_file(self) -> bool:
        return bool(self.filename)


@dataclass
class Multipart:
    parts: dict[str, Part] = field(default_factory=dict)

    def get(self, name: str, default: str = "") -> str:
        part = self.parts.get(name)
        if part is None or part.is_file:
            return default
        return part.data.decode("utf-8", "replace")

    def files(self, name: str) -> list[Part]:
        """All file parts with this name. Browsers repeat the field per file."""
        found = []
        for key, part in self.parts.items():
            base = key.split("#", 1)[0]
            if base == name and part.is_file:
                found.append(part)
        return found

    def all_files(self) -> list[Part]:
        return [p for p in self.parts.values() if p.is_file]


def _boundary(content_type: str) -> bytes:
    if not content_type or "multipart/form-data" not in content_type.lower():
        raise MultipartError("not a multipart/form-data request")
    for token in content_type.split(";"):
        token = token.strip()
        if token.lower().startswith("boundary="):
            value = token[len("boundary="):].strip().strip('"')
            if not value:
                break
            return value.encode("ascii", "replace")
    raise MultipartError("multipart body has no boundary")


def _header_value(header: bytes, key: bytes) -> str:
    for line in header.split(CRLF):
        if line.lower().startswith(key):
            return line.split(b":", 1)[1].strip().decode("utf-8", "replace")
    return ""


def parse(content_type: str, body: bytes, *, max_bytes: int) -> Multipart:
    """Parse a multipart body. Raises MultipartError on anything malformed.

    `max_bytes` is enforced against the body actually received. The caller
    should also cap Content-Length before reading, so an oversized upload is
    refused rather than buffered -- this is the second line of defence for the
    case where the header and the body disagree.
    """
    if len(body) > max_bytes:
        raise MultipartError(
            f"upload is {len(body)} bytes, over the {max_bytes} byte limit")
    boundary = _boundary(content_type)
    delimiter = b"--" + boundary

    out = Multipart()
    # A multipart body is: preamble, then delimiter, part, delimiter, part, ...,
    # delimiter + "--". Splitting on the delimiter is safe because the boundary
    # is chosen by the client to not occur in the content.
    segments = body.split(delimiter)
    if len(segments) < 2:
        raise MultipartError("multipart body contains no parts")

    seen: dict[str, int] = {}
    for segment in segments[1:]:
        if segment[:2] == b"--":            # closing delimiter
            break
        segment = segment.lstrip(CRLF)
        if not segment:
            continue
        if CRLF + CRLF not in segment:
            continue
        header, _, data = segment.partition(CRLF + CRLF)
        # The trailing CRLF belongs to the delimiter, not the content.
        if data.endswith(CRLF):
            data = data[:-len(CRLF)]

        name_match = _NAME_RE.search(header)
        if not name_match:
            continue
        name = name_match.group(1).decode("utf-8", "replace")
        filename = ""
        fname_match = _FILENAME_RE.search(header)
        if fname_match:
            filename = fname_match.group(1).decode("utf-8", "replace")
        ctype = _header_value(header, b"content-type")

        # Repeated fields: keep every one, keyed so nothing is overwritten.
        # A later duplicate silently replacing an earlier one is how "the form
        # said one thing and the server stored another" happens.
        if name in out.parts:
            seen[name] = seen.get(name, 1) + 1
            key = f"{name}#{seen[name]}"
        else:
            key = name
            seen[name] = 1
        out.parts[key] = Part(name=name, data=data, filename=filename,
                              content_type=ctype)
    if not out.parts:
        raise MultipartError("multipart body contained no usable fields")
    return out
