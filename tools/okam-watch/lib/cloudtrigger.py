#!/usr/bin/env python3
"""Cloud event trigger: learn that something happened without touching the camera.

Why the trigger and the identification are separate
--------------------------------------------------
The camera is a battery doorbell with a small number of session slots, and this
project measured what happens when it is polled hard: back-to-back sessions
leave it refusing connections for minutes ("camera did not establish a native
P2P session", 4/4 attempts). An identification needs the 2304x1296 main stream
-- that is the only resolution where faces are large enough to recognise, and
`snapshot.cgi` is pinned at 640x360 for every `res` value. So a poll that opens
a session costs ~55 s of camera wake time and drains the battery.

The cloud event log, by contrast, is an ordinary HTTPS call to a server that is
already awake. It can be polled every minute for nothing. It cannot identify
anyone -- the cover image is the full wide-angle frame at 640x360, where a face
is 20-28 px against a 64 px floor -- but it does not need to. Its whole job is
to answer "is it worth waking the camera?", and at that it is free.

    poll cloud (cheap, always)  ->  new event?  ->  wake camera + main stream
                                                ->  identify -> decide -> notify

Two things this module is careful about
---------------------------------------
**Event time, not now.** An event carries the time it happened. Decisions use
that timestamp, so an event at 03:00 belongs to the forbidden window even if it
is processed at 03:00:20. Using `now` would quietly move late-night events into
daylight whenever a poll was delayed.

**Freshness.** The camera can only photograph *now*. An event older than
`freshness_seconds` -- anything buffered while the service was down, for
instance -- cannot be verified by waking the camera, because the person has
gone. Those are reported as `stale` and recorded without a capture rather than
being silently dropped or pretending a fresh frame belongs to them.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass, field
from pathlib import Path

API = "https://api.eye4.cn"
GW = "https://api-gateway-2.eye4cloud.com"


def _gateway_for_area(db_area) -> str:
    try:
        n = int(str(db_area).strip())
        if 1 <= n <= 9:
            return f"https://api-gateway-{n}.eye4cloud.com"
    except (TypeError, ValueError):
        pass
    return GW

#: These are the values `tools/okam_cloud_photos.py` verified against the live
#: service, not invented ones. The gateway rejects a request that omits
#: `client_mark`/`client_version`/`client_number`/`client_type`/`country_code`
#: with {"msg":"参数不正确","code":10001} -- which reads like a credentials
#: problem and is not one. An earlier version of this file made up its own
#: headers and failed exactly that way, after login had already succeeded.
#:
#: client_version/client_number still say 3.0.35 (79) while the vendor app is on
#: 3.0.36 (80). These are the values measured to work; changing them is a
#: separate experiment, not a tidying exercise.
CLIENT = {
    "client_mark": "OKAMPRO",
    "oemid": "VSTC",
    "client_version": "3.0.35",
    "client_number": "79",
    "client_type": "1",
    "country_code": "158",
}

#: The official client is Dart and some endpoints behave differently otherwise.
USER_AGENT = "Dart/3.3 (dart:io)"

#: Tokens are long-lived but not eternal. Re-login well before expiry rather
#: than discovering it as a failed poll at 03:00.
TOKEN_TTL_SECONDS = 6 * 3600

DEFAULT_TZ = "Asia/Taipei"

#: Characters of the device UID kept when an event id is written down.
UID_PREFIX = 4

#: Shortest field treated as a device UID. Measured UIDs on this account are 14
#: characters; the floor exists so an id from a firmware that puts something
#: else in that position passes through untouched instead of being rewritten
#: into a lie. Masking too little is a cosmetic problem, masking the wrong
#: field loses the only record of what happened.
MIN_UID_LEN = 12


class CloudError(RuntimeError):
    pass


def mask_event_id(event_id: str) -> str:
    """The event id with the device UID cut down to a recognisable prefix.

    The cloud builds these as ``<kind>_<UID>-<channel>-<start>-<end>``, so an
    event id is also a device identifier -- the same one this project scrubs out
    of its documentation. The journal is written down too, and it is persistent:
    a scan on 2026-09-20 found the full UID in **39 log lines over two days**,
    put there by the two log calls that announce an event.

    Masking keeps what the log is for: the first four characters still tie a
    line to a device when several are enrolled, and the trailing timestamps
    still order the events. It drops what the log has no use for.

    Anything that does not match the shape is returned unchanged rather than
    mangled -- an id from a future firmware is not a reason to lose the line.
    """
    kind, sep, rest = event_id.partition("_")
    if not sep:
        return event_id
    uid, dash, tail = rest.partition("-")
    if not dash or len(uid) < MIN_UID_LEN:
        return event_id
    return f"{kind}_{uid[:UID_PREFIX]}-****-{tail}"


@dataclass
class CloudEvent:
    """One event from the cloud log, normalised."""

    event_id: str
    when: dt.datetime
    did: str
    raw: dict = field(default_factory=dict)
    #: False when no timestamp could be parsed and `when` is a stand-in. Kept
    #: explicit because the alternative -- silently substituting `now` -- makes
    #: every event look brand new, which defeats the freshness check and would
    #: have the service photograph whatever is in front of the camera now and
    #: file it under an event from hours ago.
    when_known: bool = True
    #: Vendor event kind: "doorbell", "motion", "person", ... Worth surfacing --
    #: a doorbell press is a much stronger signal than a motion blip.
    kind: str = ""

    @property
    def age_seconds(self) -> float:
        return (dt.datetime.now() - self.when).total_seconds()

    def is_fresh(self, freshness_seconds: float) -> bool:
        if not self.when_known:
            return False
        age = self.age_seconds
        # A clock skew of a few seconds is normal; a negative age is not an
        # error worth failing on, but it should not count as infinitely fresh.
        return -60 <= age <= freshness_seconds


class CloudEventSource:
    """Reads the vendor's cloud event log. Never contacts the camera."""

    def __init__(self, config: dict) -> None:
        cfg = (config or {}).get("cloud", {}) or {}
        self.enabled = bool(cfg.get("enabled", True))
        self.did = cfg.get("did") or ""
        self.timezone = cfg.get("timezone", DEFAULT_TZ)
        self.freshness_seconds = float(cfg.get("freshness_seconds", 120))
        self._creds_file = cfg.get("creds_file") or "okam_cloud_photos.conf"
        self._user = cfg.get("user") or ""
        self._password = cfg.get("password") or ""
        self._client_uuid = cfg.get("client_uuid") or os.environ.get("OKAM_CLIENT_UUID") or ""
        self._gw = GW

        self._uid: str | None = None
        self._token: str | None = None
        self._token_at: float = 0.0
        self._seen: set[str] = set()
        #: True once a poll has succeeded, so the watermark is set from
        #: real data rather than from an empty set.
        self._primed = False
        #: How many polls have seen one id for every event. Reported at 1, 10,
        #: 100 rather than every 15s, so the log shows it without drowning.
        self._id_collisions = 0
        self._ctx = ssl.create_default_context()

    # -- credentials -------------------------------------------------------
    def _creds_path(self) -> Path:
        """Resolve the credentials file against the project root.

        Not the CWD. This is the same trap that made `okam-watch doctor` report
        "no camera credentials" while the file sat there untouched: a relative
        path in a config means "relative to the project", not "relative to
        wherever the operator happened to be standing".
        """
        import os
        raw = os.environ.get("OKAM_CONFIG") or self._creds_file
        path = Path(raw).expanduser()
        if path.is_absolute():
            return path
        # tools/okam-watch/lib/cloudtrigger.py -> the project root is parents[3]
        root = Path(__file__).resolve().parents[3]
        candidate = root / path
        return candidate if candidate.is_file() else path

    def _load_creds(self) -> None:
        if self._user and self._password and self.did:
            return
        path = self._creds_path()
        if not path.is_file():
            raise CloudError(
                f"no cloud credentials: set cloud.user/cloud.password in the "
                f"config, OKAM_USER/OKAM_PASSWORD in the environment, or create "
                f"{path} (see tools/okam_cloud_photos.conf.example)")
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise CloudError(f"cannot read {path}: {exc}") from None
        self._user = self._user or data.get("user", "")
        self._password = self._password or data.get("password", "")
        self.did = self.did or data.get("did", "")
        self._client_uuid = self._client_uuid or data.get("client_uuid", "")
        if not (self._user and self._password):
            raise CloudError(f"{path} has no user/password")
        if not self.did:
            raise CloudError(
                f"no camera id: set cloud.did in the config, or \"did\" in {path}")

    # -- transport ---------------------------------------------------------
    def _req(self, url: str, method: str = "GET", headers: dict | None = None,
             body=None, form: bool = False, timeout: float = 25.0):
        h = {"User-Agent": USER_AGENT, "Accept": "application/json", **CLIENT}
        if headers:
            h.update(headers)
        data = None
        if body is not None:
            if isinstance(body, dict):
                if form:
                    data = urllib.parse.urlencode(body).encode()
                    h["Content-Type"] = "application/x-www-form-urlencoded"
                else:
                    data = json.dumps(body).encode()
                    h["Content-Type"] = "application/json"
            else:
                data = body.encode() if isinstance(body, str) else body
                h["Content-Type"] = ("application/x-www-form-urlencoded" if form
                                     else "application/json")
        req = urllib.request.Request(url, data=data, headers=h, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=self._ctx) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()
        except (urllib.error.URLError, OSError) as exc:
            raise CloudError(f"{type(exc).__name__}: {exc}") from None

    # -- login -------------------------------------------------------------
    def login(self) -> None:
        """Resolve the user id and obtain a gateway token."""
        self._load_creds()
        st, b = self._req(f"{API}/user/summary", "POST",
                          body={"name": self._user, "oemid": "VSTC"}, form=True)
        if st != 200:
            raise CloudError(f"resolve user failed (HTTP {st}): "
                             f"{b.decode('utf-8', 'ignore')[:120]}")
        try:
            summary = json.loads(b)
            uid = summary["userid"]
            self._gw = _gateway_for_area(summary.get("dbArea"))
        except (ValueError, KeyError) as exc:
            raise CloudError(f"unexpected /user/summary response: {exc}") from None

        digest = hashlib.md5(self._password.encode()).hexdigest()
        st, b = self._req(f"{API}/login/token?userid={uid}&password={digest}&type=PC")
        if st != 200:
            raise CloudError(f"login failed (HTTP {st}): "
                             f"{b.decode('utf-8', 'ignore')[:120]}")
        try:
            token1 = json.loads(b)["token"]
        except (ValueError, KeyError) as exc:
            raise CloudError(f"unexpected /login/token response: {exc}") from None

        if not self._client_uuid:
            self._client_uuid = str(uuid.uuid4())

        st, b = self._req(
            f"{self._gw}/user/login/auto", "POST",
            headers={**CLIENT, "token": token1, "uid": str(uid),
                     "client_uuid": self._client_uuid,
                     "zone": self.timezone, "language": "zh_FT"},
            body={"language": "zh_FT"})
        if st != 200:
            raise CloudError(f"gateway login failed (HTTP {st}): "
                             f"{b.decode('utf-8', 'ignore')[:120]}")
        try:
            doc = json.loads(b)
            if doc.get("code") not in (None, 0, 200):
                raise CloudError(
                    f"gateway login rejected (code {doc.get('code')}): "
                    f"{doc.get('msg') or ''}")
            token2 = doc["data"]["token"]
        except (ValueError, KeyError, TypeError) as exc:
            raise CloudError(f"unexpected /user/login/auto response: {exc}") from None

        self._uid, self._token, self._token_at = str(uid), token2, time.time()

    def _ensure_token(self) -> None:
        if not self._token or (time.time() - self._token_at) > TOKEN_TTL_SECONDS:
            self.login()

    # -- events ------------------------------------------------------------
    @staticmethod
    def _parse_when(raw: dict) -> dt.datetime | None:
        """Pull a timestamp out of an event, in any of the shapes seen.

        The vendor returns several: an epoch under `time`/`eventTime`/`createTime`,
        and a formatted string. Anything unparseable is rejected rather than
        defaulted to `now`, because a wrong timestamp silently reclassifies an
        event into or out of the forbidden window.
        """
        # `date` is the field the vendor actually sends (a 10-digit epoch),
        # confirmed against payload.time in the same response. The others are
        # kept because this schema is not documented and has changed before.
        for key in ("date", "time", "eventTime", "createTime", "timestamp", "ts"):
            value = raw.get(key)
            if value is None:
                continue
            if isinstance(value, (int, float)) or (isinstance(value, str) and value.isdigit()):
                number = float(value)
                if number > 1e11:      # milliseconds
                    number /= 1000.0
                try:
                    return dt.datetime.fromtimestamp(number)
                except (OverflowError, OSError, ValueError):
                    continue
            if isinstance(value, str):
                text = value.strip().replace("T", " ")
                # The vendor uses both "2026-09-13 08:04:39" and
                # "2026-09-13T08:04:39Z". %z has to be in the format list:
                # normalising "Z" to "+0000" and then matching a format without
                # %z fails, because strptime requires the whole string to match.
                for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M:%S.%f",
                            "%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M:%S",
                            "%Y-%m-%d %H:%M:%S%z", "%Y-%m-%d %H:%M:%S.%f%z"):
                    try:
                        parsed = dt.datetime.strptime(
                            text[:32].replace("Z", "+0000"), fmt)
                    except ValueError:
                        continue
                    # Stay naive-local: the rest of the project compares
                    # against dt.datetime.now() and the configured window is
                    # local wall-clock.
                    if parsed.tzinfo is not None:
                        parsed = parsed.astimezone().replace(tzinfo=None)
                    return parsed
        return None

    def _event_id(self, raw: dict, when: dt.datetime | None) -> str:
        """A value that is different for every event, or the watcher sees none.

        This is not a detail. `new_events()` dedupes on this id, and the first
        poll primes `_seen` with every id it can see. When the id was the same
        for all events, `_seen` held one entry and **every event was filtered
        out as already seen** -- the watcher polled the cloud forever, recorded
        nothing, notified nobody, and never said so. An empty event table looks
        exactly like a quiet street.

        The cloud's own id is `d009_id` (the same string appears inside
        `payload` as `fileid`). The keys searched before it were `_id`, `id`,
        `eventId`, `msgId`, `fileId`, `key` -- none of which this API returns,
        so the search always fell through to the hash below.
        """
        for key in ("d009_id", "fileid", "fileId", "_id", "id", "eventId",
                    "msgId", "key"):
            value = raw.get(key)
            if value:
                return str(value)
        payload = raw.get("payload")
        if isinstance(payload, str):
            try:
                inner = json.loads(payload)
            except ValueError:
                inner = {}
            if isinstance(inner, dict):
                for key in ("fileid", "fileId", "id"):
                    if inner.get(key):
                        return str(inner[key])

        # No id at all: derive one from fields that actually appear, so two
        # events never collide. `date` is this API's timestamp field and is
        # different for every event; the previous list named fields this API
        # does not send, which left only the constant `type` and produced one
        # id for the whole day.
        blob = json.dumps({k: raw.get(k) for k in
                           ("date", "time", "eventTime", "createTime", "uid", "did",
                            "cover", "pic", "type", "action")
                           if raw.get(k) is not None}, sort_keys=True)
        if blob.strip() in ("{}", ""):
            blob = (when.isoformat() if when else "") + str(raw)[:200]
        return hashlib.sha256(blob.encode()).hexdigest()[:24]

    def fetch(self, date: str | None = None) -> list[CloudEvent]:
        """Every event the cloud reports for `date` (default: today)."""
        if not self.enabled:
            return []
        self._ensure_token()
        day = date or dt.date.today().isoformat()
        st, b = self._req(
            f"{self._gw}/deviceEventMsg/log/findByTimeZone", "POST",
            headers={**CLIENT, "token": self._token, "uid": self._uid,
                     "client_uuid": self._client_uuid},
            body={"did": self.did, "date": day, "timeZone": self.timezone})
        if st != 200:
            raise CloudError(f"event list failed (HTTP {st}): "
                             f"{b.decode('utf-8', 'ignore')[:120]}")
        try:
            payload = json.loads(b).get("data") or []
        except ValueError as exc:
            raise CloudError(f"event list was not JSON: {exc}") from None
        if isinstance(payload, dict):
            payload = payload.get("list") or payload.get("rows") or []

        events: list[CloudEvent] = []
        for raw in payload:
            if not isinstance(raw, dict):
                continue
            when = self._parse_when(raw)
            if when is None:
                payload_doc = raw.get("payload")
                if isinstance(payload_doc, str):
                    try:
                        when = self._parse_when(json.loads(payload_doc))
                    except ValueError:
                        when = None
            events.append(CloudEvent(
                event_id=self._event_id(raw, when),
                when=when or dt.datetime.now(),
                did=str(raw.get("did") or raw.get("uid") or self.did),
                raw=raw,
                when_known=when is not None,
                kind=str(raw.get("type") or ""),
            ))
        return events

    def new_events(self, date: str | None = None) -> list[CloudEvent]:
        """Events not seen before, oldest first.

        A guard worth keeping: if every event in a poll shares one id, the
        dedupe below can only ever let one through per process, and the symptom
        is silence rather than an error. It is checked and reported instead.

        The first successful poll of a process primes the watermark and returns
        nothing: otherwise a restart would treat the whole day's history as new
        and try to photograph all of it. The flag is separate from `_seen`
        being empty because an empty *first* result is normal -- a quiet
        morning -- and treating the next poll as the priming one would drop
        whatever happened in between.
        """
        events = self.fetch(date)
        events.sort(key=lambda e: e.when)

        # A poll whose events all share one id cannot be deduped: after priming,
        # every one of them looks like something already handled. That state is
        # indistinguishable from a street where nobody walks, so it is reported
        # rather than absorbed. It happened for real: `_event_id` hashed a field
        # list that named nothing this API sends, so the whole day hashed to one
        # value and the watcher recorded zero events while polling every 15s.
        if len(events) > 1:
            ids = {e.event_id for e in events}
            self._id_collisions += 1 if len(ids) == 1 else 0
            if len(ids) == 1 and self._id_collisions in (1, 10, 100):
                print(f"WARNING: all {len(events)} cloud events share one id "
                      f"({next(iter(ids))!r}); dedupe cannot work and events will "
                      f"be missed. See CloudEventSource._event_id.",
                      file=sys.stderr)

        if not self._primed:
            self._primed = True
            self._seen = {e.event_id for e in events}
            return []

        fresh: list[CloudEvent] = []
        for event in events:
            if event.event_id in self._seen:
                continue
            self._seen.add(event.event_id)
            fresh.append(event)
        return fresh

    @property
    def seen_count(self) -> int:
        return len(self._seen)

    def ready(self) -> tuple[bool, str]:
        """(usable, explanation). Resolves credentials before answering.

        The camera id lives in the gitignored credentials file, not in the
        config, so a caller that checks `did` directly concludes the trigger is
        unusable while it is in fact fine. That mistake made the run loop warn
        "no cloud.did configured" on a machine where the trigger worked.
        """
        if not self.enabled:
            return False, "cloud trigger disabled in the config"
        try:
            self._load_creds()
        except CloudError as exc:
            return False, str(exc)
        if not self.did:
            return False, "no camera id available"
        return True, f"did=<{len(self.did)} chars>"
