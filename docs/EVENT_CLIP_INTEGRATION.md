# Event-clip recheck: design and rollout

Status: **built and tested, but never run against the real camera.** Everything
described below exists: the queue and its migration, the watcher's INSERT-only
hook, the worker, the systemd unit and the observation report, with 136 checks
passing in `tools/okam-watch/tests/test_clip_recheck.py`. What has *not*
happened is a single run against hardware, so the event↔clip correspondence the
whole feature rests on is still **unmeasured** — which is exactly why `mode`
defaults to `observe` and the rewrite path stays dark. Do not read
"implemented" as "proven": this document describes what the code does, not what
the camera has been observed to do.

## The idea

When the watcher cannot judge a visitor — the capture fell back to 640x360, or
faces were found and every one failed the quality gate — the camera has usually
written a short `_010` event clip covering that moment. Those clips replay over
P2P at full 2304x1296 across tens of frames, which is a far better input than
one live frame. So: notice the failure, fetch the clip, judge again.

Protocol and its limits: `docs/P2P_SD_PLAYBACK.md`. Read that first.

## Hard constraints this design exists to respect

1. **A replay blinds live monitoring.** 1–3 minutes to fetch, then ~51 s before
   the camera answers again. The watcher polls every 5–30 s. (The window the
   worker announces to the watcher is larger than one fetch, because it has to
   cover every retry — see §4.)
2. **Replay is intermittent.** Roughly one attempt in three returns zero
   packets. Retry is normal, not exceptional.
3. **`offset` is ignored**, so only a camera-written `_010` clip can land on the
   event. There is no way to seek into a `_100` segment.
4. **The event↔clip correspondence is unverified.** Nobody has measured the
   delay between an event and its clip, nor whether the watcher's trigger and
   the camera's motion threshold even agree. This is the assumption the whole
   feature rests on, which is why observation mode exists.

## Decisions taken

| Question | Decision |
| --- | --- |
| When to fetch | Only when the live judgement was *inadequate* — never for a confident verdict |
| Blind-window budget | At most one fetch per 10 minutes, plus a compensating notice afterwards |
| Result handling | Amend the event row; send a notification only when the identity flips |
| Architecture | Separate process + queue; the watcher only enqueues |

## 1. Queue — reuse the existing SQLite store

No new mechanism. `lib/store.py` gains one table:

```sql
CREATE TABLE IF NOT EXISTS clip_requests (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id     INTEGER,          -- events.id, when the event was recorded
    event_when   REAL    NOT NULL, -- epoch seconds, when the visitor was seen
    state        TEXT    NOT NULL, -- pending | running | done | failed | skipped
    attempts     INTEGER NOT NULL DEFAULT 0,
    requested_at REAL    NOT NULL,
    started_at   REAL,
    finished_at  REAL,
    reason       TEXT,             -- why it was queued
    clip_name    TEXT,             -- the _010 file that was used, if any
    clip_delay_s REAL,             -- event_when -> clip start time, the number we are measuring
    outcome      TEXT,             -- json: fused verdict, per-frame detail
    last_error   TEXT
);
CREATE INDEX IF NOT EXISTS idx_clip_requests_state ON clip_requests(state, requested_at);
```

And four nullable columns on `events`, added with a guarded `ALTER TABLE`
(SQLite has no `ADD COLUMN IF NOT EXISTS`; check `PRAGMA table_info(events)`):

```
recheck_identity     TEXT     -- identity after the clip recheck
recheck_person_name  TEXT
recheck_similarity   REAL
recheck_at           REAL     -- epoch seconds
```

`meta` already exists and carries `blind_until`.

## 2. Watcher change — enqueue only, never block

In `_poll_once`, after the existing `inadequate` correction. Queue when **any**
of:

- the capture came from `snapshot` and `width < INADEQUATE_WIDTH` (existing flag)
- `result["detected"] > 0` and `result["usable"] == 0` — presence is real, identity is not
- a usable face's best similarity lands in `[clip_recheck_band, match_threshold)`

Do **not** queue for a confident match, a confident stranger, or an empty frame.

The call must be one INSERT and nothing else. No camera contact, no waiting.

## 3. Worker — `tools/okam-watch/okam-clipworker`

A separate process, run as its own systemd service beside the watcher.

Loop: claim the oldest `pending` row, process it, mark it. Rate limit: if the
last `started_at` is less than `min_interval` ago (default 600 s), leave the row
`pending` and sleep.

Per request:

1. **Find the clip.** List `_010` recordings and pick the one whose filename
   timestamp is nearest `event_when`, within `clip_slack` (default 90 s).
   Retry the listing for up to `clip_wait` (default 120 s), because the camera
   writes the clip *after* the event. If nothing matches, mark
   `failed` / `no_clip`. Never invent a substitute — a `_100` segment head is
   not the event.
2. **Fetch** with `lib/sdclip.SdReplay`, retrying on an empty replay, with a
   recovery pause between attempts.
3. **Judge** — `grab_frames` for a spread of frames, run the same detection,
   quality gate and matching the watcher uses, then fuse across frames. Report
   the fused verdict *and* the best single-frame verdict; the gap between them
   is the measurement that says whether this feature is worth anything.
4. **Record.** Write `clip_delay_s` and `outcome` on the request. In live mode,
   also write the `recheck_*` columns on the event, and notify **only when the
   identity flips** — a silent rewrite is the same silent-failure shape this
   project keeps having to fix.

### What a failed request can say

A miss is not one outcome. `process_request` never raises for an expected
failure — a camera that will not answer, a clip that never appears and a replay
that returns nothing are all things this feature exists to measure — so each is
recorded in `last_error` on the request, and the value is the distinction the
observation phase reads:

| `last_error` | Meaning | Clip recorded? |
| --- | --- | --- |
| `camera_unreachable` | the camera never answered a single listing | no |
| `no_clip` | the camera answered and has no `_010` clip within `clip_slack` of the event | no |
| `no_media` | a clip matched, but every replay of it returned zero bytes | yes |
| `no_frames` | media arrived, but nothing decodable came out of it | yes |
| `<ExceptionType>: <message>` | anything unexpected, truncated to 400 characters | only `last_error` is written; an earlier attempt's values survive (`COALESCE`) |

`camera_unreachable` is deliberately **not** folded into `no_clip`, and that is
the whole reason the two are separate. §5 decides whether live mode is safe from
the *share of `no_clip` failures* — the camera declining to write clips for our
events. A camera that was simply unreachable would inflate that share and make
the camera look as though it never records anything, which is the opposite
conclusion. `CameraUnreachable` exists to keep those two apart.

### Observation mode

`config["clip_recheck"]["mode"]` is `"observe"` (default) or `"live"`.

In observe mode the worker does steps 1–4 but writes **only** the
`clip_requests` row. It does not touch the event, does not notify, and says so
in the log. Everything needed to answer "does the correspondence hold?" is
collected without a single verdict being overwritten by an unproven assumption.

### Running it

```
okam-clipworker run                       # the service loop (also the default)
okam-clipworker run --once                # process at most one request, then exit
okam-clipworker run --observe             # force observe even if the config says live
okam-clipworker run --no-notify           # live mode, but send nothing
okam-clipworker summary --days 7          # the phase-one report
okam-clipworker summary --days 0 --json   # everything, machine-readable
```

`--once` and `summary` are the two entry points phase one is designed around:
`--once` to drive a single supervised recheck, `summary` to read the result.
`--observe` overrides a config that says `live`, and logs that it did.
`--no-notify` still rewrites the event — that is the point of it — so it is for
a supervised live trial, not for phase one. `summary --days N` defaults to 7 and
`--days 0` means "everything"; `--json` prints the same numbers as a dict.

### Stale claims — `requeue_after`

A worker killed mid-fetch (systemd restart, `SIGKILL`, the Pi losing power)
leaves its row `running` forever, and nothing would ever look at it again. At
startup the loop returns rows that have been `running` for longer than
`requeue_after` (default 900 s) to `pending`, and logs how many it recovered.
The attempt counter is deliberately **not** reset: the camera cost of that
attempt was real.

### Configuration

Every key lives under `config["clip_recheck"]` and every one is optional, so a
config file written before this feature existed still loads and simply runs in
observe mode. `mode`, `min_interval`, `clip_slack`, `clip_wait` and
`clip_recheck_band` are read through one shared loader by the watcher and the
worker, so the two cannot disagree about the band that decides whether an event
is worth a replay. These were added with the implementation:

| Key | Default | Meaning |
| --- | --- | --- |
| `compensation_wait` | 90 s | budget for the post-replay listing that counts clips written while blind (§4) |
| `blind_extra` | 60 s | grace added to the announced blind window (§4) |
| `poll_seconds` | 30 s | sleep when there is nothing to claim or the rate limit is active |
| `clip_pages` | 1 | listing pages to read, for both the clip search and the compensation listing; page 0 is the newest end of the card |
| `frames` | 12 | frames decoded from the replayed clip |
| `frame_step` | 8 | how far apart those frames are taken |
| `requeue_after` | 900 s | a `running` row older than this is treated as abandoned |

## 4. Blind window — the detail that must be right

During a replay the camera refuses connections. **The watcher will read that as
"camera unreachable" and raise an alert**, so without coordination every fetch
produces a false alarm.

The worker therefore sets `blind_until` in `meta` *before the first camera
contact*, to `now + expected_blind_seconds`, and clears it on the way out.
The watcher suppresses unreachable alerts while `blind_until` is in the future
and records the reason in its log rather than staying silent about it.

`expected_blind_seconds` is a **worst-case** figure, and it is much larger than
the duration of a fetch:

| Term | Config key | Default | Why it is in the sum |
| --- | --- | --- | --- |
| `clip_wait` | `clip_wait` | 120 s | the clip is written *after* the event, so the listing is retried for this long |
| `fetch_attempts` × (`fetch_budget` + `recovery`) | `fetch_attempts`, `fetch_seconds`, `recovery_seconds` | 3 × (18 + 50) = 204 s | every attempt may be the empty one-in-three, and each one is followed by the measured recovery pause |
| `recovery` | `recovery_seconds` | 50 s | one more recovery pause, taken before the closing compensation listing |
| `compensation_wait` | `compensation_wait` | 90 s | budget for that closing listing |
| `blind_extra` | `blind_extra` | 60 s | grace on top |

so

```
expected_blind_seconds = clip_wait
                       + fetch_attempts * (fetch_budget + recovery_seconds)
                       + recovery_seconds
                       + compensation_wait
                       + blind_extra
                       = 120 + 3 * (18 + 50) + 50 + 90 + 60
                       = 524 s  ~= 8.7 minutes
```

`fetch_budget` is `max(sdclip.MIN_WALL_SECONDS 12, fetch_seconds 6 x
sdclip.WALL_SECONDS_PER_VIDEO_SECOND 3)` = 18 s — from
`docs/P2P_SD_PLAYBACK.md` §4, the replay costs about one second of video per
three seconds of wall clock.

**Why size it for the worst case and not the typical one.** A fetch that works
first time costs roughly `clip_wait` plus one 18 s replay plus one 50 s recovery
— about three minutes. But the window that matters is the one that *expires
mid-fetch*: the camera is then still unavailable while the watcher has stopped
suppressing, so the next poll raises exactly the false "camera unreachable"
alert this section exists to prevent. Over-announcing has a bounded cost
(a real outage inside the window is not alerted, which is logged and covered by
the compensation listing below); under-announcing costs a false alarm every time
a retry is needed, and retries are normal (§3, step 2).

524 s is 87% of `min_interval` (600 s): between rechecks, live monitoring is
blind for most of the interval. The worker also guards the degenerate case where
a configuration makes the window *longer* than the interval, and says so at
startup instead of leaving it implicit:

```
WARNING: the estimated blind window (Xs) is longer than min_interval (Ys);
live monitoring is blind for most of the time between rechecks
```

With the defaults that warning does not fire (524 < 600). It triggers on a
config that raises `clip_wait` or `fetch_attempts`, or lowers `min_interval` —
changes worth making deliberately, not by accident.

That 87% is an accepted property of phase one — at most one replay per 10
minutes, and the compensation listing below is what covers the gap. It is not a
claim that monitoring is healthy in between.

Compensation, on finish: list `_010` clips whose timestamps fall inside the
blind window and report the count — *"14:32–14:36 monitoring was down for about
4 minutes; 2 event clips fall in that window"*. The event clips are themselves
the record of what happened, so this is a real answer rather than a hedge.
Compensation runs only when a replay actually started (`replayed` is true): a
request that never reached one — `no_clip`, or a failure during the listing —
did not take the camera away, so there is nothing to count.

## 5. The risk being measured

The watcher's trigger and the camera's motion threshold are different systems.
They may disagree, the clip may arrive late, or there may be no clip at all.

So the first version is judged on data, not on verdicts: after a week, read
`clip_requests` for the distribution of `clip_delay_s`, the share of `no_clip`
failures, and how often the fused verdict differs from the live one. That is
exactly what `okam-clipworker summary --days 7` prints, with `camera_unreachable`
counted separately from `no_clip` for the reason given in §3. Only then does
`mode` become `live` by default.

Until that data exists, letting the worker rewrite events would be replacing a
verified live judgement with an unverified assumption — manufacturing more
silent failures than it removes.
