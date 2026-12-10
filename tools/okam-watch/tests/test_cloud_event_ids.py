#!/usr/bin/env python3
"""Every cloud event must get its own id, or the watcher sees none of them.

Why this file exists
--------------------
`new_events()` dedupes on `event_id`, and the first poll of a process primes
`_seen` with every id in that poll. If the ids collide, `_seen` holds one entry
and **every later event is dropped as already seen**.

That is what happened. `_event_id` searched for `_id`, `id`, `eventId`, `msgId`,
`fileId`, `key` -- none of which this API returns -- and then hashed `time`,
`eventTime`, `createTime`, `did`, `type`, `pic`, of which only `type` exists and
is the constant "doorbell". So the whole day hashed to one value, the watcher
recorded zero events while polling every 15 seconds, and an empty event table
looks exactly like a quiet street. The user asked "can it detect strangers and
notify?" and the honest answer was no, with nothing in the logs to say why.

The fixtures below are trimmed from a real response (2026-09-13), keeping the
field names the API actually uses.

Run:  .venv-face/bin/python tools/okam-watch/tests/test_cloud_event_ids.py
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import datetime as dt                                   # noqa: E402

from lib.cloudtrigger import CloudEvent, CloudEventSource   # noqa: E402

FAILURES = []


def check(name, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}"
          + (f"  -- {detail}" if detail and not cond else ""))
    if not cond:
        FAILURES.append(name)


def real_event(ts: int, d009: str, cover: str) -> dict:
    """One event shaped the way the cloud actually sends them."""
    return {
        "action": "100",
        "cover": cover,
        "d009_id": d009,
        "date": ts,
        "dz": "100",
        "payload": ('{"electricity":"100","fileid":"%s",'
                    '"did":"<CAMERA_UID>"}' % d009),
        "testserver": "0",
        "type": "doorbell",
        "uid": "<CAMERA_UID>",
    }


def main() -> int:
    src = CloudEventSource({"cloud": {"enabled": True}})
    when = None

    a = real_event(1789295985, "2_AAC-1-1789295985-0600515260",
                   "https://x/AAC_20260913183944.jpg?OSSAccessKeyId=k")
    b = real_event(1789296000, "2_AAC-1-1789296000-0600515261",
                   "https://x/AAC_20260913184000.jpg?OSSAccessKeyId=k")

    check("不同事件得到不同 id",
          src._event_id(a, when) != src._event_id(b, when),
          f"{src._event_id(a, when)!r} == {src._event_id(b, when)!r}")
    check("同一事件重複呼叫得到同一個 id（否則會重複處理）",
          src._event_id(a, when) == src._event_id(a, when))
    check("優先用雲端自己的 d009_id",
          src._event_id(a, when) == "2_AAC-1-1789295985-0600515260",
          src._event_id(a, when))

    # payload 裡也有 fileid；沒有頂層 d009_id 時要能從裡面取
    inner = {k: v for k, v in a.items() if k != "d009_id"}
    inner["payload"] = '{"fileid":"from-payload-123"}'
    check("頂層沒有 id 時會讀 payload 的 fileid",
          src._event_id(inner, when) == "from-payload-123",
          src._event_id(inner, when))

    # 連 payload 都沒有：fallback 必須靠 date 之類「真的存在」的欄位區分
    bare_a = {"type": "doorbell", "date": 1789295985, "uid": "AAC"}
    bare_b = {"type": "doorbell", "date": 1789296000, "uid": "AAC"}
    check("沒有 id 時 fallback 也能區分不同時間",
          src._event_id(bare_a, when) != src._event_id(bare_b, when),
          f"{src._event_id(bare_a, when)!r} == {src._event_id(bare_b, when)!r}")

    # 只有常數欄位時無從區分 —— 這是舊版的情況，確認它不會靜默
    same_a = {"type": "doorbell"}
    same_b = {"type": "doorbell"}
    check("完全沒有可區分欄位時兩者相同（已知極限）",
          src._event_id(same_a, when) == src._event_id(same_b, when))
    check("那種情況會有 date/uid 可用（真實事件都有）",
          "date" in a and "uid" in a)

    # 端到端：連續兩次輪詢要能吐出第二批事件
    def ev(raw):
        return CloudEvent(event_id=src._event_id(raw, when),
                          when=dt.datetime.fromtimestamp(int(raw["date"])),
                          did=raw["uid"], raw=raw, when_known=True,
                          kind=raw["type"])

    poll1 = [ev(real_event(1000, "e1", "c1")), ev(real_event(1001, "e2", "c2"))]
    poll2 = poll1 + [ev(real_event(1002, "e3", "c3"))]
    src.fetch = lambda date=None: list(poll1)
    check("第一次輪詢只定位游標，不回報事件", src.new_events() == [])
    src.fetch = lambda date=None: list(poll2)
    fresh = src.new_events()
    check("第二次輪詢回報新事件", [e.event_id for e in fresh] == ["e3"],
          str([e.event_id for e in fresh]))
    check("已看過的不會重複回報", src.new_events() == [])

    # 登入必須送出 client_uuid 並依 dbArea 選取對應 gateway
    login_calls = []

    def fake_req(url, method="GET", headers=None, body=None, form=False, timeout=25.0):
        login_calls.append((url, method, dict(headers or {}), body))
        if url.endswith("/user/summary"):
            return 200, b'{"userid": 123456, "dbArea": 3}'
        if "/login/token?" in url:
            return 200, b'{"token": "api-tok"}'
        if url.endswith("/user/login/auto"):
            return 200, b'{"code": 200, "data": {"token": "gw-tok", "access_token": "jwt"}}'
        return 404, b"{}"

    login_src = CloudEventSource({
        "cloud": {
            "enabled": True,
            "user": "demo@example.invalid",
            "password": "pw",
            "did": "TEST0000000000",
        }
    })
    login_src._req = fake_req
    login_src.login()
    auto_call = next((c for c in login_calls if c[0].endswith("/user/login/auto")), None)
    check("login 依 dbArea=3 呼叫 api-gateway-3",
          auto_call is not None and auto_call[0] == "https://api-gateway-3.eye4cloud.com/user/login/auto",
          str(auto_call[0] if auto_call else None))
    check("login 呼叫 /user/login/auto 時必帶 client_uuid",
          auto_call is not None and len(auto_call[2].get("client_uuid", "")) == 36,
          str(auto_call[2].get("client_uuid") if auto_call else None))
    check("login 成功取得 gateway token",
          login_src._token == "gw-tok",
          str(login_src._token))

    print()
    if FAILURES:
        print(f"FAILED ({len(FAILURES)}): " + "; ".join(FAILURES))
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
