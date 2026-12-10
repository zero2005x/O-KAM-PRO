#!/usr/bin/env python3
"""Event detection: the camera's alarm status and alarm log.

Reuses the same two CGI endpoints `okam-doorbell` already polls, so both tools
agree on what counts as an event. Keeping one definition matters: a second,
subtly different notion of "event" between two tools watching the same camera
is a bug waiting to be diagnosed at 03:00.

The camera does the detection work itself. Its firmware runs a person-detection
CNN on the T31Z and raises the alarm; we only read the result. We deliberately
do not re-derive events from motion in the image, because that would double the
CPU cost and produce a second, disagreeing event stream.
"""

# ---------------------------------------------------------------------------
# CURRENTLY UNUSED (2026-09-13)
#
# `read_alarm_state` had exactly one caller: a line in the watch loop that
# logged `alarm_status=0 log_lines=0` on every capture. Nothing read the value,
# and producing it required connecting a whole extra P2P session before the
# stream opened its own -- seconds of delay against an event that had already
# happened, and double the load on the one resource this camera is short of.
# The call was removed for that reason.
#
# The module is kept because it is the working implementation of the alarm
# CGIs documented in docs/CGI_REFERENCE.md, and an alarm-driven trigger remains
# a reasonable thing to build. It is NOT part of the current pipeline: the
# watcher is driven by the cloud event log and does not read the alarm state.
# If you wire it back in, do it on a session you already have.
# ---------------------------------------------------------------------------

from __future__ import annotations

import re
from dataclasses import dataclass

#: From the firmware/docs: what alarm_status values mean.
ALARM_NAMES = {
    0: "none",
    1: "motion",
    2: "doorbell press",
    3: "sensor alarm",
}


@dataclass
class AlarmState:
    status: int
    name: str
    log_text: str
    log_lines: list[str]

    @property
    def raised(self) -> bool:
        return self.status > 0 or bool(self.log_lines)

    def new_lines_since(self, previous: str) -> list[str]:
        known = set(previous.splitlines())
        return [line for line in self.log_lines if line and line not in known]

    def as_dict(self) -> dict:
        return {
            "status": self.status,
            "name": self.name,
            "log_lines": len(self.log_lines),
        }


def read_status(session) -> dict[str, str]:
    """Parse `get_status.cgi` into a plain dict of its `var x=...;` fields."""
    text = session.cgi("get_status.cgi?").decode("latin1", "replace")
    fields: dict[str, str] = {}
    for match in re.finditer(r'var\s+(\w+)=("?)([^";]*)\2?;', text):
        fields[match.group(1)] = match.group(3)
    return fields


def read_alarmlog(session) -> str:
    """Return the camera's alarm log body (may be empty)."""
    text = session.cgi("get_alarmlog.cgi?").decode("latin1", "replace")
    match = re.search(r'log_text="(.*)"', text, re.S)
    return match.group(1) if match else ""


def read_alarm_state(session) -> tuple[int, str]:
    """Convenience: (alarm_status, alarm_log_text).

    Tolerates either CGI failing, because a camera that answers one endpoint
    but not the other is a normal, recoverable state -- treating it as fatal
    would take the watcher offline for a cosmetic firmware quirk.
    """
    status = 0
    try:
        fields = read_status(session)
        status = int(fields.get("alarm_status", 0) or 0)
    except Exception:  # noqa: BLE001
        status = 0

    log_text = ""
    try:
        log_text = read_alarmlog(session)
    except Exception:  # noqa: BLE001
        log_text = ""
    return status, log_text


def describe_alarm(status: int) -> str:
    return ALARM_NAMES.get(status, f"unknown({status})")
