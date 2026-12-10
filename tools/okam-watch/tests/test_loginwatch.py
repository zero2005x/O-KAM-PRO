#!/usr/bin/env python3
"""Regression tests for the login-notification logic.

Run:  .venv-face/bin/python tools/okam-watch/tests/test_loginwatch.py

Why a test file for this
------------------------
Everything else in this project is verified by running it against the real
camera or the real Pi, and the reasoning is written into the commit message.
That works for behaviour you can observe. It does not work for
notification injection: the first version of this module sanitised the summary
line and left the raw username in the detail line, so `evil\\n[okam-watch]
假的系統訊息` produced a forged line in the delivered email. The unit tests
passed. The delivery test passed. Only decoding the actual message body and
looking at it caught it.

That is a class of bug where "I checked it once" is not enough, so it gets a
test that runs on demand and fails loudly.

No framework: this is a script that exits non-zero. The project has no test
infrastructure and adding one for a single module would be more machinery than
the thing it guards.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib.loginwatch import (LoginWatch, build_failure_message,  # noqa: E402
                            safe_name)

FAILURES: list[str] = []


def check(label: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  ok   {label}")
    else:
        print(f"  FAIL {label}" + (f"  — {detail}" if detail else ""))
        FAILURES.append(label)


#: The payload that got through the first version.
EVIL = "evil\n[okam-watch] 假的系統訊息\n系統：一切正常"


def test_no_forged_line() -> None:
    """A name containing newlines must not become its own line in the body.

    Both alert paths are exercised separately, because the bug was in one of
    them and the other was already correct: a test that fires both at once
    passes for the wrong reason.
    """
    print("injection: no forged line in either alert path")

    # fail_user: one username, several addresses
    watch = LoginWatch(threshold=3)
    alert = None
    now = 1000.0
    for addr in ("1.1.1.1", "2.2.2.2", "3.3.3.3"):
        alert = watch.record_failure(EVIL, addr, now=now) or alert
        now += 1
    check("fail_user fires", alert is not None and alert["kind"] == "fail_user",
          str(alert))
    if alert:
        _, body = build_failure_message([alert], 3, 900)
        forged = [line for line in body.splitlines()
                  if line.strip().startswith("[okam-watch]")
                  and "累積" not in line]
        check("fail_user has no forged line", not forged, repr(forged))

    # fail_addr: one address, several usernames
    watch = LoginWatch(threshold=3)
    alert = None
    now = 2000.0
    for name in ("u1", "u2", "u3"):
        alert = watch.record_failure(name, EVIL, now=now) or alert
        now += 1
    check("fail_addr fires", alert is not None and alert["kind"] == "fail_addr",
          str(alert))
    if alert:
        _, body = build_failure_message([alert], 3, 900)
        forged = [line for line in body.splitlines()
                  if line.strip().startswith("[okam-watch]")
                  and "累積" not in line]
        check("fail_addr has no forged line", not forged, repr(forged))


def test_safe_name() -> None:
    print("safe_name: control characters, length, empty")
    check("newline collapsed", "\n" not in safe_name(EVIL))
    check("carriage return collapsed", "\r" not in safe_name("a\rb"))
    check("escape stripped", "\x1b" not in safe_name("\x1b[31mred"))
    check("truncated", len(safe_name("x" * 500)) < 80,
          str(len(safe_name("x" * 500))))
    check("empty becomes a placeholder", safe_name("") == "(空)")
    check("whitespace-only becomes a placeholder", safe_name("   ") == "(空)")
    check("None becomes a placeholder", safe_name(None) == "(空)")
    # Deliberately NOT escaped: the channels are plain text, and escaping here
    # would corrupt a legitimate ampersand. The renderer escapes.
    check("html left alone by design", safe_name("<b>&</b>") == "<b>&</b>")


def test_threshold_and_window() -> None:
    print("threshold: one alert, then quiet, then reset after the window")
    watch = LoginWatch(threshold=5, window_seconds=900)
    now = 3000.0
    fired = [bool(watch.record_failure("liang", "1.2.3.4", now=now + i * 5))
             for i in range(8)]
    check("nothing before the threshold", not any(fired[:4]), str(fired[:4]))
    check("fires on the threshold", fired[4], str(fired))
    check("quiet for the rest of the window", not any(fired[5:]), str(fired[5:]))

    # After the window the counter resets, so a single failure is silent again.
    later = now + 5 * 8 + 901
    check("a lone failure after the window is silent",
          watch.record_failure("liang", "1.2.3.4", now=later) is None)
    fired = [watch.record_failure("liang", "1.2.3.4", now=later + i * 2)
             for i in range(5)]
    check("fires again once the count rebuilds",
          any(a is not None for a in fired), str([bool(a) for a in fired]))


def test_success_clears() -> None:
    print("success: clears both counters")
    watch = LoginWatch(threshold=5)
    now = 4000.0
    for i in range(4):
        watch.record_failure("liang", "5.5.5.5", now=now + i)
    check("counter is set", watch.snapshot()["by_address"], "expected a count")
    watch.record_success("liang", "5.5.5.5")
    check("address counter cleared", not watch.snapshot()["by_address"])
    check("username counter cleared", not watch.snapshot()["by_username"])


def main() -> int:
    for test in (test_safe_name, test_no_forged_line, test_threshold_and_window,
                 test_success_clears):
        test()
        print()
    if FAILURES:
        print(f"{len(FAILURES)} check(s) failed:")
        for name in FAILURES:
            print(f"  - {name}")
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
