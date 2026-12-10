# P2P SD-card playback: the channel-4 protocol

Status: **verified end-to-end on 2026-09-15** against the real camera from the
Pi, over the native CS2 P2P transport. **Re-verified from the Android app on
2026-09-19/20** — §8 records what that found, and it changes two numbers in §6
(the card total and the newest recording date) as well as the card's audio
behaviour in §8.6.

Before this, historical media export was believed to be blocked. It was not.
The blocker was two independent misunderstandings, both of which produced a
plausible-looking `result= 0;`:

1. the reply arrives on **P2P channel 4**, not the media channel 1; and
2. the CS2 session has **no background reader**, so a caller that only polls
   `_channel_buffers` never receives anything and the camera stops
   acknowledging.

## 1. The command sequence

Exactly what the vendor app sends (captured live in
`research/analysis/intercept/session_20260901_231203/cgi.log`):

```
livestream.cgi?streamid=17&                                         # preamble
livestream.cgi?streamid=4&filename=<name>&offset=<sec>&download=1&  # start replay
livestream.cgi?streamid=17&                                         # stop
```

`<name>` is the **bare** file name as returned by the listing, e.g.
`20260908112628_100.mp4`. A date-directory prefix (`20260908/<name>`) makes the
camera stop acknowledging entirely, and a leading `/` was never needed.

Both commands answer `cmd=0x6037` with `result= 0;`. That is
`LIVE_STREAM_RESPONSE_COMMANDS[0]` in `okam_native/cs2.py`; it is an
acknowledgement, **not** proof that media is flowing.

Listing:

```
get_record_file.cgi?PageSize=200&PageIndex=<n>&
```

`PageSize=200` is what the app uses. `100` also works. `500` returns an empty
body. `GetType=date&` returns nothing on this firmware, and
`get_record_file.cgi?GetType=file&dirname=<d>&` — the form the APK implies —
also returns nothing. Only the paged form works.

The SD listing is **not** reliable on a cold session: the first two or three
calls after connect return an empty body, and it settles after roughly seven
seconds. Retry, do not treat an empty body as "no recordings".

## 2. Where the bytes arrive

`streamid=4` maps to **channel 4**, parallel to the live stream's channel 1.

A passive observer sees nothing. `okam_native.cs2.CS2Session` drives its socket
only from `write()` and `read_exact()`; there is no pump thread. Polling
`session._channel_buffers` while sleeping means packets are never read, the
ACKs the camera expects are never sent, and the next command fails with
`CS2Error: camera did not acknowledge native P2P data`. Either read the channel
or call `session._pump()` directly.

## 3. Channel-4 framing

Identical 32-byte header shape to the video channel, then a variable payload:

| Offset | Size | Meaning |
| --- | --- | --- |
| `0` | 4 | magic `55 aa 15 a8` |
| `4` | 4 | frame type, little-endian (record-index-like, monotonic in the capture) |
| `8` | 8 | zero |
| `16` | 4 | **payload length**, little-endian |
| `20` | 12 | flags; `81 05 ff 00 …` observed on the first media packet |
| `32` | `len` | payload |

A packet with `len == 0` is header-only metadata — observed once at the head of
the stream (type `0x463`), before any media.

Payload is **raw HEVC Annex-B**. The first media packet begins
`00 00 00 01 40 01 0c 01 …` — a VPS NAL — so concatenating payloads from a
penultimate-start point yields a decodable elementary stream. Verified output:
`2304x1296`, HEVC, 224 frames, 14.96 s from a 45 s capture.

Do not blindly `len()` the buffer and cut: the tail packet is routinely
truncated mid-payload while the camera is still sending. Stop at the first
packet whose declared length exceeds the bytes remaining.

## 4. Timing, seeking, and recovery

The transfer is **not** realtime and **not** fast-forward. Measured
roughly 4.5 kB/s of elementary stream, giving about **1 second of video per
3 seconds of wall clock** at the main-stream bitrate. A 5-second clip therefore
costs about 15 seconds of streaming.

### 4.1 `offset` is accepted and then ignored

`offset=<sec>` does not seek on this firmware. Verified by asking for the same
recording at `offset=0` and `offset=150` and reading the timestamp burned into
the first decoded frame: `11:26:25` both times, and the two extracted JPEGs are
**byte-identical** (sha256 `e140e690…`). A corridor scene 150 seconds apart
cannot produce identical bytes, so every replay restarts at the segment head.

This matches the intercepted app traffic, which only ever sends `offset=0`.
Reaching second *N* of a segment therefore costs about *3N* seconds of
streaming, which keeps the practical window at the **head of each 5-minute
segment**.

The Python reader still accepts `offset` so a future firmware that honours it
needs no caller change, but nothing should be built on it seeking today.

### 4.2 One replay per session, then roughly 50 seconds of recovery

Immediately after a replay the camera stops acknowledging channel-0 writes
(`CS2Error: camera did not acknowledge native P2P data`) — on the same session
and on a fresh one. Measured recovery to a working reconnect: **~51 s**. Treat
one replay per session as the contract and reconnect between clips rather than
retrying on a poisoned session.

Neither limit announces itself: both cost wall time rather than raising an
error, which is why they are recorded here.

## 5. Consequences

- `record_fastplay.cgi` is **not** the app's playback command. This firmware
  answers `resuvar cgi="not support";` to it and to `get_record_idx.cgi`. It is
  legacy dead code in the APK.
- `streamid=4` **without** `download=1` silently relays the live feed and
  ignores `filename`. This is the trap that made the feature look impossible:
  it returns `result= 0;`, it produces real 2304x1296 frames, and only the
  on-screen timestamp in a decoded frame reveals that the content is live.
- Our own clients were on the wrong channel at the *playback* entry point and in
  the downloader's fallback recipes, and `lib/capture.py`'s reader is hard-wired
  to channel 1. The download path itself already selected channel 4 — the
  correction at the end of this section has the detail.

> Android correction (2026-09-15, applied after this doc landed). The **download**
> path was already selecting channel 4: `SdMediaRepository.startDownload` calls
> `client.prepareTimelineDownloadChannel()`, which routes the reader to
> `CHANNEL_DOWNLOAD = 4`. "Wrong channel" was true of the *playback* entry point
> (`startPlayback` used `prepareCardPlaybackChannel`, i.e. channel 2 on interface
> v3, with a `streamid=4` request that had no `download=1`) and of the
> downloader's fallback recipes, which reopened the stream the same way. Nothing
> downstream understood the channel-4 header either. The replay path is now built
> around §3: channel 4 for every `download=1` request, the zero-length metadata
> packet skipped, a truncated tail read as end of stream, the codec decided from
> the Annex-B payload rather than the record-index byte, and
> `livestream.cgi?streamid=17&` sent in a `finally` on every exit path.
>
> Second correction (2026-09-15, after a live view failed on substreams 2, 1 and
> 0 in a row). Only the *download* path sent the `streamid=17&` stop: `play()`
> on the playback screen opened a real channel-4 replay and left it open, and
> nothing on the live path released it, so the camera kept the file-playback
> context and ignored the live request. `P2PClient.startStream` now sends
> `streamid=17&` before `streamid=10&` whenever this session selected channel 4
> and no stop is on record, and `fullClose` releases it before tearing the
> session down. That is deliberately the *only* place the playback screen's
> replay is released — an asynchronous stop fired from the playback lifecycle
> could land after the live start, and ordering one release point deterministically
> beats racing two. Two independent live-path defects surfaced with it: a
> `client_read` status of `0` (a successful read carrying nothing — the reference
> `read_client_exact` loops on it) was treated as fatal, and the reader thread
> never cleared its running flag when it exited, so a dead reader could not be
> restarted for the life of the process. Both are fixed in `P2PClient`; neither
> is channel-specific.

## 6. What is actually on the card

Measured 2026-09-15. The card is far fuller than a single page suggests, and
the listing does not say so unless you read the counters.

```
var record_num0=200;      # entries on this page, one directory group
var PageIndex=0;
var PageSize=200;
var RecordCount=10312;    # the real total
var PageCount=52;
```

> **Numbers moved on 2026-09-19.** The camera kept recording: from the phone the
> same counters read `RecordCount=10396`, `PageCount=52`, 48 distinct days
> spanning 2026-08-03 → 2026-09-19, and `truncated=false` (§8.1). The figures in
> this section are the 2026-09-15 measurement and are left as measured — but
> treat "the card total" as a value that changes every day the camera records,
> never as a constant to hard-code.

Pages are ordered **newest first**, so page 0 is the recent end and page 51
(`20260803214419_100.mp4`) the oldest. The whole card spans
**2026-08-03 → 2026-09-15**, roughly six weeks of continuous recording.

A reader that only fetches `PageIndex=0` returns exactly 200 entries and looks
entirely healthy — the failure is invisible. `SdReplay.recordings()` now walks
every advertised page by default.

### 6.1 Two recording kinds, told apart by the filename suffix

| Suffix | Count on 2026-09-15 | Range | Size | Meaning |
| --- | --- | --- | --- | --- |
| `_100` | 137 in page 0, ~10,200 overall | 2026-08-03 → 2026-09-08 22:51 | 3–13 MB | continuous 5-minute segments |
| `_010` | 63 | 2026-09-08 23:32 → 2026-09-15 12:34 | 66 KB – 1.3 MB | **short event clips** |

The camera stopped continuous recording on 2026-09-08 at 22:51 and has written
event clips only since. A 66 KB `_010` file is about four seconds of video,
which is the "five-second clip" the app plays. (As of 2026-09-19 the `_010`
range extends to that day: 16 recordings on 2026-09-19 alone, 21 by the early
hours of 2026-09-20 — §8.1 and §8.5.)

Both kinds replay with the same command. Verified by decoding frames from each:
`20260915123435_010.mp4` yields a person at the on-screen time `12:34:30`, and
`20260908112628_100.mp4` yields the corridor at `11:26:25`.

### 6.2 Replay is intermittent

Roughly one attempt in three returns `result= 0;` and then **zero packets** on
every channel. It is not specific to either file kind — the same file succeeds
and fails on different attempts. Treat an empty replay as retryable, not as
evidence that a file is unplayable, and budget for the ~50 s recovery in §4.2
between attempts.

## 7. Reproducing the verification

`tools/okam-watch/lib/sdclip.py` implements this protocol. The check that
settles it is visual, not structural: request a recording from a previous day
and read the timestamp burned into the decoded frame. Structural checks all
pass on the live-relay failure mode as well.

`tools/okam-watch/okam-sdclip` drives it, and is also where the clip is turned
into something recognition can use:

```
okam-sdclip list --pages 3 --limit 20      # newest 600 recordings
okam-sdclip get <name> --seconds 5 --out clip.mp4
okam-sdclip analyse <name> --seconds 25 --frames 12 --save /tmp/clip
```

`analyse` is the reason the tool exists. It replays a recording, decodes a
spread of frames, and reports the multi-frame verdict **next to** the best
single-frame verdict, because the gap between them is the whole point: a face
that is turned away, motion-blurred or half-occluded in the best frame is often
clean two frames later, and a per-frame decision discards that. `--save` writes
the raw frames and the sharpest face crops for inspection.

Progress goes to stderr so `list --json` stays parseable; the first version
shared stdout and the JSON came back with a session banner glued to the front.

## 8. The same protocol from the phone (2026-09-19)

Everything above was verified from the Pi. The Android app implements the same
protocol, and bringing it up against the camera found four things this document
could not show. All of them were measured on the phone through the app's own
screens (`android-project/verify-sd-ui-flow.sh`, `measure-sd-replay.sh`), with
the camera as the only client.

### 8.1 The listing was never the problem

`get_record_file.cgi` answers the phone exactly as it answers the Pi:

| what | value |
| --- | --- |
| advertised | `RecordCount=10396`, `PageCount=52`, `PageSize=200` |
| walk | 52 pages, 10,396 records, `truncated=false` |
| distinct days | 48 (2026-08-03 → 2026-09-19) |
| recordings on 2026-09-19 | 16 |

The two non-paged forms are dead on this firmware, re-checked against the
camera rather than against the old note: `GetType=date&`,
`GetType=file&dirname=<day>&` and even a dated `dirname=<day>/<day>` all return
**the same paged listing** with the default `PageSize=100` (`PageCount=104`).
The parameters are accepted and ignored, so a client that trusted them would
present the newest 100 recordings of the whole card as one day's. Only
`PageSize`/`PageIndex` selects anything.

The app's own screen said `16 段錄影` for 2026-09-19, which is the Pi's count for
that day, and a screenshot of the list matches the `okam-sdclip list` output.

**A timeout shorter than the reference client's turns "slow" into
"unreachable".** Measured 2026-09-20: the app's listing failed with
`queryCgi: writeCgi failed` on every attempt — `get_params.cgi` and
`get_status.cgi` too, so the whole command channel — while the Pi listed the same
card in the same minute. `writeCgi` returns false when the camera does not
acknowledge within the timeout, and the app's was the SDK default **5 s**; the
client this protocol was verified with (`tools/okam-watch/lib/sdclip.py`) waits
**25 s** for the same call. The camera had just written a recording, and card I/O
is exactly what makes it slow to answer. The app now allows 20 s for a listing
page.

### 8.2 One replay per session — and the app kept one session for its lifetime

§4.2 states the contract; the phone is where it bites. Measured on 2026-09-19,
each replay driven through the app and scored by the bytes that actually arrived
on P2P channel 4:

| session | replay | channel-4 bytes | decoded |
| --- | --- | --- | --- |
| A (fresh) | 1st | 0 | nothing |
| B (fresh) | 1st | 410,710 | 2304×1296, frame rendered |
| B | 2nd–6th (same session) | 0 each | nothing |
| C (fresh) | 1st | 411,710 | frame rendered |

The camera acknowledges every one of those requests (`cmd=0x6037`,
`result= 0;`) and then sends nothing on the second and later replays of a
session. `tools/okam-watch/lib/sdclip.py` never meets this because it connects
fresh for every fetch; the app holds one session for its whole lifetime because
the live view needs it.

The fix is on the app side, and it is the contract §4.2 already prescribed:
reopen the session before a replay on a session that has already replayed. With
that in place the second clip of a session returned **561,523 bytes** and
decoded, and the screen showed it.

The recovery window is what makes the retry expensive, and it is not reset by
reconnecting. A replay sent **1 s after a fresh session** came back empty three
times in a row, and one four minutes into a bad run could not even be
acknowledged (`writeCgi failed`). The app therefore asks once, waits
`RECOVERY_MS` (45 s — §4.2's ~51 s with a little margin, so the retry lands
inside the recovered window rather than just before it), reopens the session,
and asks once more before telling the user it got nothing. Retrying sooner is
what the first version did, and the camera answered every one of those attempts
with silence.

### 8.3 The codec sniff could cost the clip its only key frame

The replay payload is raw HEVC (§3), but the decoder picks its codec by sniffing
the Annex-B payload, and the first version read **one byte**: AVC when its low
five bits were 1, 5, 7 or 8 and its HEVC reading was not a parameter set or an
IRAP.

Replaying `20260919083356_010.mp4`, that byte read as AVC:

```
18:??:36.794 H264Decoder: creating decoder mime=video/avc
18:??:36.882 H264Decoder: codec selected: video/avc
18:??:39.080 H264Decoder: creating decoder mime=video/hevc   ← rebuilt, one frame later
```

The rebuild discards the reference frames the first decoder held, and a
one-second event clip has no second key frame — so 561,523 bytes of the
requested recording had arrived, decoded into nothing, and the screen kept the
previous clip's last picture. It looks exactly like a hung player.

The bytes that fooled it are ordinary HEVC: type 4 (TSA_N, header byte `0x08`)
has the low five bits of an AVC PPS, and type 1 (TRAIL_R, `0x02`) those of an
AVC non-IDR slice. The app now reads every NAL header in the payload and
requires AVC's own structural NALs — SPS(7)/PPS(8)/IDR(5) with a non-zero
`nal_ref_idc` — before choosing AVC, and checks HEVC's actual header layout
(forbidden bit 0, layer id 0, `temporal_id_plus1 != 0`) to confirm HEVC. The
key-frame scan reads the whole payload too, so a leading trailing-picture NAL
no longer hides the IDR behind it.

### 8.4 The replay stream interleaves audio, and the video decoder was fed it

The green picture. Replaying `20260919072244_010.mp4` on 2026-09-19 the surface
showed the corridor **with the right luma and no chroma at all** — a green
image, the person and the floor lamp visible as shapes. That is what this
hardware renders when the decoder's state has been corrupted; it is not a
missing key frame, because the record it had just decoded was a complete one.

The stream carries audio between the video records. Read from the camera through
`research/private/sd_nals_probe.py`:

```
record  0:   40822 B params=True  irap=True  VPS,SPS,PPS,IDR_W_RADL
record  1:     232 B params=False irap=False               ← audio, no start code
record  2:    8354 B params=False irap=False TRAIL_R
record  3:     362 B params=False irap=False               ← audio
```

Every record has the same 32-byte header, so an audio record is a perfectly
well-formed record whose payload is not Annex-B at all. On the **live**
channels the header's class byte separates them (0x09 is audio — see
`VideoFrame.isVideo`), but on channel 4 that byte is a record index. The replay
path's rule was "a payload is video if it is not empty", so the audio records
went into `MediaCodec` as HEVC pictures, at roughly one in three records.

`VideoFrame.isVideo` on the replay channel now requires the payload to carry an
Annex-B NAL, which is the only evidence that survives the missing class byte,
and the records without one are dropped from both the decoder and the muxer.
Verified on the phone: the same clip that showed green renders in full colour
with its burned-in `2026-09-19 07:22:44` timestamp, `rendered frame #150`.

Two more things put a green picture on that screen, and both are now closed:

* **A picture decoded before its parameter sets.** Every stream this app opens
  begins with VPS/SPS/PPS — a replay segment head, or the camera's live start —
  so a picture that arrives first is one the decoder cannot reconstruct. The
  decoder now drops pictures until it has seen the parameter sets, on every
  channel. (`sawParameterSets` is set *after* the codec is created: creating a
  codec releases the old one, and that release clears the flag. Setting it first
  let the very record that carried the parameter sets erase its own evidence,
  and every record after it was skipped.)
* **A stale live frame in the player.** The live stream is still draining on
  channel 1 when the SD screen opens, and those records were fed to the same
  decoder. Measured on 2026-09-19: the player showed a green frame while the
  status line said the camera had sent no replay picture at all — the image was
  the live view, not the recording. Once a clip is selected, only channel-4
  records reach the decoder.

The decoder's opening records and their NAL composition are logged
(`record #1 flags=1 codec=hevc nals=VPS(32),SPS(33),PPS(34),IDR(19)`), because
"the picture is wrong" carries no other clue.

### 8.5 "The card is empty" and "the camera did not answer" are different screens

When the camera stops acknowledging channel-0 writes — which it does for about
50 s after a replay (§4.2), and which was reproduced on the phone as
`queryCgi: writeCgi failed` on all eight listing attempts — the first version of
the app's new screen reported **"相機記憶卡上沒有錄影"** (no recordings on the
card) while the card held 10,396 files.

An unanswered walk is now flagged as truncation, so the screen says
**"讀不到相機的錄影清單（相機沒有回應）· 請確認連線後重新整理"** and asks for a
retry, and only a walk that *did* read the card may say the card is empty. The
same distinction is why the SD screen opens on the newest day that has
recordings when the requested day has none: the camera is the only thing that
knows which days exist, and an empty list under a guessed date is what made a
full card look unreachable.

Measured on the phone after midnight on 2026-09-20, when the card had nothing
from that day yet:

```
queryCard asked=20260920 showing=20260919 items=21 days=48 onCard=10401 fellBack=true
sd screen: 2026-09-20 沒有錄影 · 顯示最新有錄影的 2026-09-19，共 21 段
```

— the screen still shows the recordings, and says which day it is showing.


### 8.6 Downloading a recording: two ways it failed, and one camera-side limit

The same protocol backs the 下載 button, and the reported failure ("downloading a
certain clip fails") turned out to be three separate things. Measured on the
phone 2026-09-19/20, one download per run through the app's own screen:

| what happened | log |
| --- | --- |
| session had already replayed | `recipe 'replay-download': camera did not acknowledge the replay request`, then the same for the second recipe, then `done: Report(bytes=0 …)` |
| budget spent on setup | `budget=15000ms` for a 5 s clip; two settles plus a 5 s failed write left ~3 s of transfer |
| transfer cut off mid-file | `recipe 'replay-download': total=401561B`, `wall-clock budget reached mid-stream` |

Fixes, each measured afterwards:

1. **The download now opens a fresh session**, exactly as the playback path has
   since §8.2. It is a replay, and the camera serves one replay per session, so
   the common flow — watch the clip, then save it — was queueing the download
   behind the preview's own replay.
2. **The budget is transfer time, not wall-clock time.** Time spent waiting for
   the camera is handed back (`grant`), and the budget is derived from the clip's
   **size** as well as its duration: `max(12 s, 3 s per video second, size ÷
   8 kB/s)`. The duration rule alone comes from the Pi's CS2 measurement of
   ~4.5 kB/s; the phone moves the same data at roughly 61 kB/s (3,624,372 B in
   ~59 s), so a 5 s event clip was given 15 s and needed more.
3. **A download waits out the camera's recovery** instead of reporting failure:
   when no recipe streams, it pauses `RECOVERY_WAIT_MS` (45 s), then tries once
   more. A download that has to wait says so ("正在等待相機回傳資料…") and counts
   the kilobytes as they arrive.
4. **One owner per session.** Selecting a clip starts the playback monitor, and
   it kept polling — and retrying, and reopening the session — while the download
   ran; measured, it reopened the session in the middle of the download's own
   recovery wait. The download now cancels that monitor.

Verified on both kinds of recording, and the files were pulled off the phone and
probed:

| clip | mp4 |
| --- | --- |
| `20260919072244_010.mp4` (event) | 2304×1296 HEVC, 56 frames, 3.73 s, 404,793 B |
| `20260908185314_100.mp4` (5-minute segment) | 2304×1296 HEVC, 4,506 frames, 300.4 s, 3,653,063 B |

A decoded frame from the first shows `2026-09-19 07:22:46` burned in — the
recording, at the time its name claims.

> **Superseded on 2026-09-20: the audio is no longer dropped.** As written, the
> mp4s carried video only, because the downloader had no audio track to put the
> interleaved AAC records into. §8.7 has the rest: the downloader now routes
> those records to a second `mp4a` track, and a complete download's size should
> therefore track the listing's byte count rather than the 86–97% below. Read
> this paragraph as the history of why the audio was missing, not as the
> current behaviour.
>
> What is still true is the standard: a complete download reports about 86–97%
> of the listing's byte count when the audio records are dropped, and
> completeness is judged by *why the transfer ended*, not by that percentage.

**The camera serves one P2P client at a time.** With the phone holding a session,
`tools/okam-watch` on the Pi could list and replay; with the Pi's watcher
running, the phone could not write a single CGI (`writeCgi failed`) and the app
could not list the card — measured directly: stopping `okam-watch` on the Pi
made the phone list instantly, with no other change. `state=8` is what the
camera answers to a second client's `connect`; the app now retries that three
times, five seconds apart, before giving up on the session.

The refusal can also outlast the session that caused it, and it is **not always
the other client's doing**. Measured on 2026-09-20: after a burst of phone work
(two previews and two downloads between 10:12 and 10:18), every `connect` from
the phone answered `state=8` for the next fifty minutes — while the Pi listed and
replayed normally, and while the `okam-watch` service logged no camera use at
all. Nothing was holding the camera; the phone's own slot was. The app can only
report that honestly ("讀不到相機的錄影清單（相機沒有回應）") and let the user
retry later; there is no app-side cure for a camera that has stopped accepting a
client, and no evidence that one client's presence is the only cause.

The watcher side was made to yield regardless, because when it *is* the other
client it is the one that should: `lib/session.py` now backs off 60 s doubling to
300 s after a refusal, fails fast instead of spending four attempts and three
minutes re-confirming it, and `okam-watch run` waits the window out without
raising an "unreachable" alert (a busy camera is not an outage).

### 8.7 The downloaded mp4 now carries the camera's audio

The replay stream's audio records are AAC, and the mp4 built from them had none.
Two things had to be established first, both from the camera rather than from a
guess (`research/private/sd_audio_dump.py`):

* **How audio is marked.** The record header's low byte is a class byte after
  all: `…09 04…` is audio, `…10 04…` is video — the same values the live channel
  uses. Of 84 records in one replay, 26 were audio and 56 video, and the 56 match
  the frame count of the mp4 downloaded from it.
* **What the payload is.** Raw AAC, no ADTS header. Wrapping each payload in a
  synthetic ADTS header and decoding with ffmpeg gives `aac, 8000 Hz, mono` with
  no errors, while stripping a guessed 3-byte prefix produces "Number of bands
  exceeds limit" and similar. The first audio record is the track's header
  (it carries the ASCII tag `libfaac 1.30` and decodes to nothing at all); the 25
  after it decode cleanly to 3.1998 s.

So the downloader now routes `0x09` records to a second `mp4a` track
(`SdAudio.ASC` = AAC-LC, 8 kHz, mono), skips the header record, and gives the
audio its own duplicate suppression: `offset` is ignored by this firmware
(§4.1), so every step of the fallback re-fetches the same head, and without that
a 5.6 s clip came out with **45.6 s of audio** — 356 frames where the clip has
44. The suppression compares a burst's audio frames **by position** against the
previous burst, not by content: digital silence can legitimately repeat a frame,
and dropping those would shorten the audio.

Two suppressions were needed, because the stepped fetch re-delivers the same
head **shifted** by a frame or two once a step lands mid-GOP, and position-wise
matching then finds nothing to match. Measured in that order on one 5.6 s clip:

| run | audio in the mp4 |
| --- | --- |
| before any suppression | 45.6 s (356 frames) |
| position-wise dedup only | 32.0 s (250 frames) |
| plus "audio may not outlive the video it accompanies" | **6.66 s (52 frames)** |

The second rule is the structural one: the muxer drops any audio frame whose
presentation time would exceed the video track's — the video timeline advances
only for frames actually written, so a repeat burst's audio has nothing to
attach to. One second of allowance absorbs jitter (the measured clip's audio
legitimately runs 5.6 s against a 5.67 s video).

Verified end-to-end on 2026-09-20 by pulling the file off the phone:

```
Stream #0:0: Video: hevc (Main), yuv420p(tv, bt709), 2304x1296, 665 kb/s, 15 fps
Stream #0:1: Audio: aac (LC), 8000 Hz, mono, fltp, 15 kb/s
```

ffprobe reports 85 video frames / 5.667 s and 52 audio frames / 6.656 s, both
decode without errors, `volumedetect` reads `mean_volume: -16.0 dB` over 53,248
samples (real sound, not silence), and a decoded frame carries the burned-in
`2026-09-20 09:38:29` the clip's name claims.
