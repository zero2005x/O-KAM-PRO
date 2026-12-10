#!/usr/bin/env python3
"""Pass-2 content migration, applied once and recorded here.

The second review found three classes of problem that cannot be fixed by editing
text alone:

1. **Factual / attribution errors** in the narration and on the visual cards
   (`REVIEW_2026-09-27.md` P0 items 3, 4, 5, 6).
2. **No English visuals at all.** Every scene carried one set of Chinese cards
   and the English versions reused them (P0 item 1).
3. **Card titles were not part of the per-language data at all**, so there was
   nowhere to put a translation even by hand.

This script rewrites the four `scenes/*.json` files into the pass-2 schema:

    "visual": { "kind": ..., "data": {...}, "reveal": ...,
                "zh": { ...all on-screen text... },
                "en": { ...all on-screen text... } }

and applies the corrected narration. It is idempotent-by-intent: running it twice
would re-apply the same values, so it is kept as the record of what changed
rather than being deleted after use.

Run:  .venv-tts/bin/python migrate_v2.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib import config as C

# ---------------------------------------------------------------------------
# English card text. Keyed by vid -> sid -> the fields that differ by language.
# `data` is language independent (layout, sizes, colours); everything a viewer
# reads lives under `zh` / `en`.
# ---------------------------------------------------------------------------

EN: dict[str, dict[str, dict]] = {
    "01-research": {
        "question": {
            "title": "One complete evidence chain",
            "steps": [
                {"label": "Anomaly", "detail": "The result looks normal but the content does not add up"},
                {"label": "Hypotheses", "detail": "Write down more than one possible explanation"},
                {"label": "Counter-test or measurement", "detail": "Design a check that separates them"},
                {"label": "Correction", "detail": "Change only the cause the evidence points at"},
                {"label": "Acceptance", "detail": "Pass it on content, not on the response"},
            ],
        },
        "discovery": {
            "title": "Two unrelated causes",
            "left": {"tag": "Cause one", "head": "The reply took another channel",
                     "mock": "Media channel: nothing",
                     "body": "The data was on a different channel, and the response looked identical."},
            "right": {"tag": "Cause two", "head": "No background reader",
                      "mock": "Reads: never happened",
                      "body": "A caller that only polls the buffer never receives anything."},
        },
        "falsified": {
            "title": "Scored on bytes received, not on the response",
            "items": [
                {"value": "410,710", "label": "First replay of a new session",
                 "detail": "Channel-4 bytes received, decoded"},
                {"value": "0", "label": "Replays 2–6 on the same session",
                 "detail": "Every one of them reported success"},
                {"value": "561,523", "label": "Replay after reopening the session",
                 "detail": "Retrieved and decoded after the fix"},
            ],
            "caption": "Read only the responses and all six of these were “successful”",
        },
        "wrongcontent": {
            "title": "Two kinds of failure",
            "left": {"tag": "Honest failure", "head": "Zero bytes",
                     "mock": "Payload: 0",
                     "body": "At least you know to retry, and you do not conclude from the wrong content."},
            "right": {"tag": "Dangerous failure", "head": "Live picture posing as a recording",
                      "mock": "Content: now",
                      "body": "Success reported, data normal, only the content is wrong."},
        },
        "measurement": {
            "title": "The acceptance criterion was rewritten",
            "items": [
                "Not evidence: the command reported success.",
                "Not evidence: real frames arrived on the channel.",
                "Not evidence: a playable MP4 file was produced.",
                "Evidence: the burned-in time of the decoded picture matches the "
                "claimed time of the requested file.",
            ],
            "highlight": "Delete “looks successful” first; only then does acceptance mean anything",
        },
        "timeline": {
            "title": "Three dates for the same question",
            "events": [
                {"date": "2026-09-08", "label": "Cheat sheet: SD not yet verified",
                 "detail": "Correct at that time", "good": False},
                {"date": "2026-09-15", "label": "Verified from the Pi",
                 "detail": "Burned-in timestamp on the decoded picture", "good": True},
                {"date": "2026-09-19", "label": "Verified on the Android device",
                 "detail": "52 pages, 10,396 records, 16 that day", "good": True},
            ],
            "caption": "The old document was not wrong, it was out of date; the two need different treatment",
        },
        "secondcase": {
            "title": "The watchlist lost its separability",
            "items": [
                {"value": "0.221", "label": "Median similarity within one person's own templates",
                 "detail": "Minimum −0.106, old watchlist"},
                {"value": "0.450", "label": "Highest similarity between two different people",
                 "detail": "Threshold 0.55, so the two overlap"},
                {"value": "13 / 13", "label": "Usable-face events judged as strangers",
                 "detail": "Observed with the old watchlist loaded"},
            ],
            "caption": "The gap that made people separable was gone, and that was the root cause",
        },
        "recovery": {
            "title": "Workable, but not worth it",
            "left": {"tag": "Technically workable", "head": "A good sample can be retrieved",
                     "mock": "269 px, sharp",
                     "body": "Much larger than the event photo, and unobstructed."},
            "right": {"tag": "Not a conclusion", "head": "Cost and yield do not support it",
                      "mock": "About 2 in 2,250 frames",
                      "body": "One complete segment in six; the improvement is unmeasured."},
        },
        "limits": {
            "title": "Four things that are not established",
            "items": [
                "Event-clip recheck: implemented, 136 checks pass, never run against the real camera.",
                "Distance sweep: a synthetic scaling experiment giving an upper bound, not field accuracy.",
                "Timing correspondence: whether our trigger and the camera's motion detection agree, unmeasured.",
                "Host stability and the on-device acceptance of some features still have gaps.",
            ],
            "highlight": "Say what is not established, or the scope of the whole study gets misread",
        },
        "decisions": {
            "title": "Where the split runs",
            "left": {"tag": "Decided by the person", "head": "Questions, evidence, acceptance",
                     "mock": "Decision: the criterion",
                     "body": "What to check, which false criterion to delete, which route to abandon."},
            "right": {"tag": "Assisted by AI", "head": "Search, analysis, implementation, tests",
                      "mock": "Together: analysis and code",
                      "body": "Alternative explanations, analysis and code, tests and measurements."},
        },
        "security": {
            "title": "The scope of the security observations",
            "items": [
                "Scope: one owned test camera, no partition flashed, the change lives in memory.",
                "Level: the vendor's own debug interface hands a parameter to a privileged process; not a memory bug.",
                "Precondition: it needs the camera's own credential, and the cloud API returns that credential in clear text.",
                "This film shows no operable path, parameter, address or credential.",
            ],
            "highlight": "No claim that other models, other firmware, or someone without the credential can do it",
        },
        "followup": {
            "title": "Two narrow, testable follow-up questions",
            "items": [
                "On a single test device, build a content-verification method for proprietary P2P replay.",
                "At the door, measure how the enrolment source affects false matches, across three sources.",
                "Neither needs new hardware, both need willing participants, and both can be falsified.",
            ],
            "highlight": "No claim of a generalisable result; these are the next step, not a conclusion",
        },
        "close": {
            "kicker": "In one sentence",
            "text": "The most expensive cost is not obtaining the data, but believing a result that looked successful.",
            "sub": "Method: delete “looks successful” from the acceptance criteria and accept on content alone.",
        },
    },
    "02-everyday": {
        "hook": {
            "title": "The same “success”",
            "left": {"tag": "What it looks like", "head": "The app says success",
                     "mock": "Status: success",
                     "body": "The message says success and a file was saved."},
            "right": {"tag": "What needs proving", "head": "Which recording is it?",
                      "mock": "Picture: which day?",
                      "body": "Only the time printed in the picture answers that."},
        },
        "house": {
            "title": "How the pieces at home connect",
            "stages": [
                {"label": "Doorbell", "detail": "Camera + memory card"},
                {"label": "Cloud", "detail": "Event photos, ~30 days"},
                {"label": "Phone app", "detail": "Lists and photos"},
                {"label": "Home computer", "detail": "Automatic checks"},
            ],
            "caption": "Every step on this path can go wrong, and not all of them tell you",
        },
        "watchlist": {
            "title": "What I expected and what happened",
            "items": [
                "Family comes home: do not notify me.",
                "A stranger at an odd hour: send me a message.",
                "Method: compare event photos against a list of people.",
                "Result: even I was judged a stranger.",
            ],
            "highlight": "If the people on the list are not recognised, nobody off it can be told apart either",
        },
        "evidence": {
            "kicker": "The most reliable trick",
            "text": "Trust neither the message nor the file name. Read the picture itself.",
            "sub": "This camera prints the time into the picture; zoom in and read year, month, day, hour, minute, second.",
        },
        "trap": {
            "title": "When that one switch is missing",
            "left": {"tag": "What it looks like", "head": "Success, normal quality",
                     "mock": "Result: success",
                     "body": "There is a picture, there is a file, and the size is reasonable."},
            "right": {"tag": "What it is", "head": "The live picture",
                      "mock": "Content: right now",
                      "body": "Only the timestamp printed in the picture exposes it."},
        },
        "wrongfile": {
            "title": "Why watching first and saving after fails",
            "steps": [
                {"label": "Connect to the camera", "detail": "This connection can be used once"},
                {"label": "Play a recording", "detail": "That used up the replay allowance"},
                {"label": "Press save", "detail": "A second request on the same connection is refused"},
                {"label": "Reconnect, then save", "detail": "Only then is the saved file complete"},
            ],
        },
        "numbers": {
            "title": "The same numbers, different denominators",
            "items": [
                {"value": "1 / 3", "label": "A single attempt comes back empty",
                 "detail": "Measured 2026-09-15; retryable"},
                {"value": "1 / 6", "label": "Complete segment downloads",
                 "detail": "One of six in a batch, 2026-09-25"},
                {"value": "13", "label": "Events that had a usable face",
                 "detail": "All judged strangers, old watchlist"},
            ],
            "caption": "Every number needs its date, its conditions, and its denominator",
        },
        "why": {
            "title": "How big is the face in a door photo?",
            "items": [
                {"value": "43 px", "label": "Median face width in event photos",
                 "detail": "1,505 photos, 2026-08-14 to 09-13"},
                {"value": "48 px", "label": "The minimum for building the list",
                 "detail": "One setting that can be changed"},
                {"value": "51%", "label": "Photos with no face found at all",
                 "detail": "772 of the 1,505"},
            ],
            "caption": "The photos are not broken; they do not match the conditions at the door",
        },
        "recovery": {
            "title": "Digging the memory card for high resolution: the answer splits in two",
            "left": {"tag": "Workable", "head": "A clear face can be dug out",
                     "mock": "269 px, sharp",
                     "body": "Far larger than the door photo, and unobstructed."},
            "right": {"tag": "Not worth it", "head": "Yield too low, cost too high",
                      "mock": "About 2 in 2,250 frames",
                      "body": "One complete segment in six; each takes three to ten minutes."},
        },
        "lesson": {
            "kicker": "What has to be said",
            "text": "Getting one good face is not the same as having fixed the list.",
            "sub": "The new method is written up as a procedure, but the improvement has not been measured.",
        },
        "methods": {
            "title": "Where the split runs",
            "left": {"tag": "Decided by the person", "head": "Questions and acceptance",
                     "mock": "Decision: what to check",
                     "body": "What to ask, which evidence counts, what may not be said yet."},
            "right": {"tag": "Together", "head": "Analysis and implementation",
                      "mock": "Together: analysis and code",
                      "body": "Alternative explanations, analysis and code, tests, documents."},
        },
        "close": {
            "title": "Three habits you can use today",
            "items": [
                "When something reports success, ask whether it said which recording.",
                "To check content, read the time printed in the picture, not the file name.",
                "When you see a rate, ask what its denominator is.",
                "When you read someone else's conclusion, ask how their device and conditions differ from yours.",
            ],
            "highlight": "One device tells you where the questions are; it does not tell you the whole world is the same",
        },
    },
    "03-technical": {
        "goal": {
            "title": "The whole data path",
            "stages": [
                {"label": "App", "detail": "Account and control"},
                {"label": "Credential and session", "detail": "Wake, resolve, log in"},
                {"label": "P2P transport", "detail": "Control, live, replay"},
                {"label": "HEVC decode", "detail": "Annex-B type check"},
                {"label": "Historical picture", "detail": "Burned-in timestamp"},
            ],
            "caption": "Every arrow is a place that can fail on its own",
        },
        "session": {
            "title": "Establishing a usable session",
            "steps": [
                {"label": "Wake", "detail": "Ask the wake service to wake the device"},
                {"label": "Resolve", "detail": "Obtain the transport address"},
                {"label": "Connect", "detail": "Establish the native P2P session; mind busy and cooldown"},
                {"label": "Log in", "detail": "Obtain permission for subsequent commands"},
            ],
        },
        "channels": {
            "title": "Channel roles (schematic)",
            "left": {"tag": "Control and live", "head": "Command channel, media channel",
                     "mock": "Commands: available",
                     "body": "Login, queries and the live picture use the existing channels."},
            "right": {"tag": "Historical replay", "head": "A separate channel",
                      "mock": "Replay: separate channel",
                      "body": "The reply is not on the media channel; that was the first failure."},
        },
        "listing": {
            "title": "Two traps in the listing",
            "items": [
                {"value": "200", "label": "Entries from reading page one only",
                 "detail": "Looks completely healthy"},
                {"value": "10,396", "label": "What the same card actually held",
                 "detail": "52 pages, 48 days, 2026-09-19"},
                {"value": "20 s", "label": "Timeout now allowed for one listing page",
                 "detail": "Was the SDK default of 5 s"},
            ],
            "caption": "The card total changes daily; never hard-code it",
        },
        "replay": {
            "title": "Type check and discard",
            "file": "Illustrative fragment · only a few lines · values redacted",
            "lines": [
                {"text": "val payload = record.payload"},
                {"text": "if (!hasAnnexBNal(payload)) return  // audio record, drop", "dim": True},
                {"text": "if (!sawParameterSets) return     // no VPS/SPS/PPS yet"},
                {"text": "decode(payload)"},
                {"text": "camera.uid = ", "before": "camera.uid = ",
                 "redact": "‹redacted›"},
            ],
            "caption": "Ask “is this video?” first, then “can it be decoded?”",
        },
        "five": {
            "title": "Problem one: a session serves one replay",
            "steps": [
                {"label": "First replay", "detail": "New session, 410,710 bytes, decoded"},
                {"label": "Second replay", "detail": "Same session, 0 bytes, still reported success"},
                {"label": "Replays 2 to 6", "detail": "All 0 bytes, all six reported success"},
                {"label": "After reopening", "detail": "561,523 bytes retrieved and decoded"},
            ],
        },
        "five2": {
            "title": "Two symptoms, two different causes",
            "left": {"tag": "Problem three", "head": "The all-green picture",
                     "mock": "Chroma: all gone",
                     "body": "Audio records were fed to the video decoder."},
            "right": {"tag": "Problem four", "head": "“The card is empty”",
                      "mock": "Listing: not read",
                      "body": "An unanswered camera was written up as no recordings."},
        },
        "five3": {
            "title": "Two independent download problems",
            "items": [
                {"value": "0 B", "label": "Bytes received when saving after watching",
                 "detail": "The allowance was used by the playback"},
                {"value": "61 kB/s", "label": "Measured phone throughput",
                 "detail": "3,624,372 bytes in about 59 s"},
                {"value": "300.4 s", "label": "Actual length of the five-minute test segment",
                 "detail": "4,506 frames, 3,653,063 bytes"},
            ],
            "caption": "Budget by size, not by duration",
        },
        "verify": {
            "title": "One verification method",
            "items": [
                "Replay: score by the bytes actually received, never by the response.",
                "Content: compare the burned-in time of the decoded picture with the claimed file time.",
                "Fix: same file, same phone, keep the numbers from before and after.",
                "Unit tests cover pure logic only; 99 passing tests are not device behaviour.",
            ],
            "highlight": "A success message and correct content are two different claims",
        },
        "security": {
            "title": "The boundary of the security observations",
            "items": [
                "Scope: one owned test camera, no partition flashed.",
                "Level: the vendor debug interface hands a parameter to a privileged process; not a memory bug.",
                "Precondition: it needs the camera's own credential, which the cloud API returns in clear text.",
                "This film shows no path, parameter or address, and claims nothing about other firmware.",
            ],
            "highlight": "Leave behind how to read the evidence, not how to reproduce it",
        },
        "limits": {
            "title": "Four known, unclosed problems",
            "items": [
                "Complete-segment download is not reproducible (1 in 6 in one batch; failures capped at 130 s).",
                "Splicing two fetches of the same segment does nothing: only 104 of 4,159 frames were distinct.",
                "Live monitoring is blind while a replay runs; handled today by announcing a conservative window.",
                "Host stability still has gaps; throughput measured across reboots cannot be attributed to the camera.",
            ],
            "highlight": "Known, recorded, and not yet closed",
        },
        "close": {
            "kicker": "What all five share",
            "text": "A success message and correct content are two different claims.",
            "sub": "Only the content separates them: the bytes on the channel, and the time in the picture.",
        },
    },
    "04-teaching": {
        "outcome": {
            "title": "The five-step method",
            "steps": [
                {"label": "Observe", "detail": "Read the request conditions and the reported result"},
                {"label": "Hypotheses", "detail": "Write at least two, and both must be falsifiable"},
                {"label": "Control", "detail": "Change one variable so the explanations separate"},
                {"label": "Content check", "detail": "Use the output, not the response"},
                {"label": "Update", "detail": "Write what can be said and what cannot"},
            ],
        },
        "step1": {
            "title": "Keep two columns apart",
            "left": {"tag": "Conditions", "head": "What I sent",
                     "mock": "Request: parameters and target",
                     "body": "Parameters, the file named, the channel, the time taken."},
            "right": {"tag": "Result", "head": "What I received",
                      "mock": "Result: response and content",
                      "body": "What it reported, how many bytes, what decoded."},
        },
        "step2": {
            "title": "Falsifiable, or it is not a hypothesis",
            "left": {"tag": "Not a hypothesis", "head": "The system is broken",
                     "mock": "Cannot be refuted",
                     "body": "No observation can refute it."},
            "right": {"tag": "A hypothesis", "head": "The reply arrives on another channel",
                      "mock": "Can be refuted",
                      "body": "Data there confirms it; no data there refutes it."},
        },
        "step3": {
            "title": "Separating two explanations",
            "left": {"tag": "Hypothesis A", "head": "The camera needs rest",
                     "mock": "Predicts: waiting helps",
                     "body": "If this were the cause, reconnecting would still need a wait."},
            "right": {"tag": "Hypothesis B", "head": "One replay per session",
                      "mock": "Predicts: a reconnect serves the next replay",
                      "body": "If this were the cause, a fresh session should replay. Measured: it also came back empty, so the test was inconclusive and B was narrowed, not confirmed."},
        },
        "step4": {
            "kicker": "Step four",
            "text": "Verification has to come from the output, never from the caller's own announcement.",
            "sub": "The response is what the other side said; the content is what you are holding. When they conflict, only the content counts.",
        },
        "ex1": {
            "title": "Live or historical?",
            "record_title": "Synthetic record (teaching example, not a real log)",
            "record": [
                "request  = historical replay",
                "required param = absent",
                "result   = success",
                "bytes    = 411,710",
                "frame    = 2304x1296, complete",
            ],
            "record_note": "Read the conditions column and the result column separately",
            "reveal": [
                {"label": "Answer: we cannot tell from this record alone",
                 "detail": "A success response plus one frame does not say whether the content is live or historical.", "ok": False},
                {"label": "What the missing parameter means",
                 "detail": "On this camera, omitting it makes the live picture be relayed silently, so the plausible explanations include both.", "ok": True},
                {"label": "The check that separates them",
                 "detail": "Decode a frame and compare its burned-in time with the recording that was requested.", "ok": True},
            ],
        },
        "ex2": {
            "title": "What evidence does this record add?",
            "record_title": "Synthetic record (teaching example, not a real log)",
            "record": [
                "request  = historical replay",
                "required param = present",
                "requested file = 7 days ago",
                "result   = success",
                "burned-in time = same day, matches file",
            ],
            "record_note": "Content check passes: the burned-in time matches the requested file",
            "reveal": [
                {"label": "Answer: this is the requested recording",
                 "detail": "The burned-in time matches the claimed time of the requested file.", "ok": True},
                {"label": "Why this is strong here",
                 "detail": "On this camera the time is burned into the picture, so live and historical content can be told apart.", "ok": True},
                {"label": "Why it is not universal",
                 "detail": "It works because this device stamps its pictures. Without such a mark you need another intrinsic property of the output.", "ok": True},
            ],
        },
        "ex3": {
            "title": "Conditions right, content wrong",
            "record_title": "Synthetic record (teaching example, not a real log)",
            "record": [
                "request  = historical replay",
                "required param = present",
                "requested file = 7 days ago",
                "result   = success",
                "burned-in time = today",
            ],
            "record_note": "Conditions and response are fine; the content does not match the request",
            "reveal": [
                {"label": "Answer: this is not the recording that was requested",
                 "detail": "The content does not match the request; the only break is the burned-in time.", "ok": False},
                {"label": "What to do next",
                 "detail": "Record the case and stop treating the response as proof. Some mismatches here persist across attempts and some succeed on a later attempt, so a retry is not a conclusion either way.", "ok": True},
                {"label": "Next check to separate explanations",
                 "detail": "Repeat with one condition changed at a time, so the parameter that was not honoured becomes visible.", "ok": True},
            ],
        },
        "step5": {
            "title": "Write the conclusion in two sentences",
            "left": {"tag": "What can be said", "head": "Supported by evidence",
                     "mock": "Can say: verified",
                     "body": "Replay was verified on this device; the burned-in time matched."},
            "right": {"tag": "What cannot", "head": "Not supported",
                      "mock": "Cannot say: not measured",
                      "body": "Other models or firmware, and the real-person recognition rate."},
        },
        "ethics": {
            "title": "The floor for research ethics",
            "items": [
                "Work only on devices you own or have explicit permission to test.",
                "The people filmed must know; creating a biometric template needs consent of its own.",
                "Keep a record that shows consent can be withdrawn.",
                "Do not teach how to control a device that is not yours.",
            ],
            "highlight": "This film teaches verification, not a recipe for operating anything",
        },
        "close": {
            "kicker": "The learning outcome",
            "text": "Given a success message, state two alternative explanations and design one check that separates them.",
            "sub": "Observe → hypothesise → control → verify content → update the conclusion",
        },
    },
}

# ---------------------------------------------------------------------------
# Narration corrections (REVIEW_2026-09-27.md P0 items 3–6).
# Each entry replaces the whole list, so the corrected wording is visible here
# rather than as a diff against text that no longer exists.
# ---------------------------------------------------------------------------

FIX: dict[str, dict[str, dict[str, list[str]]]] = {
    "01-research": {
        # P0-5: "twenty minutes earlier" is not in any record; state the two
        # symptoms instead. P0-4: a fresh session is necessary, not sufficient.
        "question": {
            "zh": [
                "先講兩個症狀，它們看起來都像成功。",
                "第一個：請求歷史影片時，指令回報成功，通道上有真實影像，解碼後也是完整的一格；但畫面裡的內容是歷史，還是現在，回報不會告訴你。",
                "第二個：同一次連線裡，第一次回放會成功，之後的回放全部拿到零位元組，而每一次回報都是成功。",
                "這就是研究問題：當對方回報成功時，要怎麼證明拿到的內容真的是指定的那一份。如果一條取證流程能回報成功、同時給你錯誤的內容，建立在它上面的結論全部不成立，而且不會有任何警告。",
                "我用一條五步鏈來處理它：異常、假說、反證或量測、修正、驗收。",
            ],
            "en": [
                "Two symptoms first, and both of them look like success.",
                "The first: a request for a historical recording answers success, real picture data arrives, and it decodes to a complete frame. But whether the content is the past or right now is something the response never tells you.",
                "The second: on one connection the first replay works, every replay after it returns zero bytes, and every one of them reports success.",
                "That is the research question: when the other side reports success, how do I prove the content I received is the content I asked for? If an evidence pipeline can report success while handing you the wrong content, every conclusion built on it is void, and nothing warns you.",
                "I handled it with one five-step chain: anomaly, hypotheses, counter-test or measurement, correction, acceptance.",
            ],
        },
        # P0-4: the contract is "at most one effective replay per session"; a
        # fresh session is necessary but can still meet the recovery window.
        "falsified": {
            "zh": [
                "第二個症狀值得單獨講，因為它推翻的是一個很自然的假說。",
                "症狀是：同一次連線裡第一次回放成功，之後全部拿到零位組，但每一次回報都是成功。",
                "我先假設這是相機的恢復期，等久一點就好。檢查方式有兩件：在回放之間重新連線，以及改用通道上實際收到的位元組數評分，而不是看回報。",
                "資料顯示：同一次連線的第二次到第六次全部是零，而六次回報都是成功。所以真正的規律是「每個連線至多一次有效回放」。",
                "但要小心：換一條新連線是必要條件，不是保證。實測裡有一條全新連線的第一次回放也是零位元組；而且恢復期不會因為重連而歸零，重連後一秒就再送出的回放連續三次都是空的。所以正確做法是等一下、重連、再試一次，而不是假設重連就會成功。",
            ],
            "en": [
                "The second symptom deserves its own section, because what it killed was a very natural hypothesis.",
                "The symptom: on one connection the first replay works, everything after it returns zero bytes, and every one of them reports success.",
                "My first hypothesis was a recovery period, that waiting longer would fix it. I checked it two ways: by reconnecting between replays, and by scoring each replay on the bytes that actually arrived on the channel instead of on the response.",
                "The data showed replays two through six on the same connection all returning zero while all six responses said success. So the real rule is at most one effective replay per connection.",
                "Note the limit carefully: a fresh connection is necessary, not sufficient. In the same measurement a brand-new session's first replay also returned zero bytes, and the recovery window is not reset by reconnecting — a replay sent one second after a fresh connection came back empty three times in a row. The workable procedure is to wait, reconnect, and ask once more, not to assume that reconnecting succeeds.",
            ],
        },
        "security": {
            "zh": [
                "資安面的觀察，我只講範圍、證據層級與影響。",
                "在我自有的這一台受測相機上，我取得了最高權限，而且沒有燒錄任何分割區：改動只存在記憶體，重新開機就消失。",
                "讓它成立的不是記憶體漏洞，而是原廠自己的除錯介面，它會把呼叫者提供的參數交給一個特權行程執行。這是設計決定，不是意外。",
                "影響要誠實地講：那個介面需要相機自己的連線憑證，而同一份雲端 API 會把該憑證以明文交還給持有帳號權杖的人。",
                "我不會展示任何可直接操作的路徑、參數或位址，也不會說其他機型或韌體可以比照。",
            ],
            "en": [
                "On the security side I will cover scope, evidence level and impact, and nothing operational.",
                "On this one owned test camera I obtained the highest privilege available without flashing any partition. The change lives in memory and disappears on reboot.",
                "What made it possible was not a memory corruption bug. It was the vendor's own debug interface, which hands a caller-supplied parameter to a privileged process. That is a design decision, not an accident.",
                "The impact stated honestly: that interface requires the camera's own connection credential, and the same cloud API returns that credential in clear text to any holder of an account token.",
                "I will not show any operable path, parameter or address, and I will not claim other models or firmware behave the same way.",
            ],
        },
        # P0-5: attribute the decisions that are actually documented.
        "decisions": {
            "zh": [
                "這份研究的做法本身也是結果的一部分。",
                "有紀錄可查、由我決定的：把樣本來源換成門口實拍的可行性研究要先做；清空舊名單，因為那些照片不符合需求；候選縮圖只取臉寬七十五像素以上且通過品質閘門的；以及把「看起來成功」從驗收條件裡刪掉。",
                "由 AI 協助的：搜尋可能的解釋、寫分析與程式、設計並執行測試與量測、把結果整理成文件。",
                "這支影片的敘述是事後整理，依 session log 與倉庫產物重建，不是原始對話紀錄，也沒有重現任何 prompt。",
            ],
            "en": [
                "How the work was done is itself part of the result.",
                "Documented decisions that were mine: study the feasibility of moving the sample source to the door before building anything; clear the old watchlist because those photos did not meet the requirement; keep only candidate crops with a face at least seventy-five pixels wide that passed the quality gate; and delete “looks successful” from the acceptance criteria.",
                "Assisted by AI: searching for possible explanations, writing the analysis and the code, designing and running tests and measurements, and writing the results into documents.",
                "This account is a reconstruction written afterwards from session logs and repository artefacts, not an original dialogue record, and no prompt text is reproduced.",
            ],
        },
        "close": {
            "zh": [
                "在逆向工程裡，最貴的成本不是取得資料，而是相信了一份看起來成功的結果。",
                "我把「看起來成功」從驗收條件裡刪掉，換成內容本身。受測範圍是一台自有門鈴、一支手機、一個雲端帳號。",
            ],
            "en": [
                "In reverse engineering, the most expensive cost is not obtaining the data. It is believing a result because it looked successful.",
                "I removed the appearance of success from the acceptance criteria and replaced it with the content itself. The scope is one owned doorbell, one phone and one cloud account.",
            ],
        },
    },
    "02-everyday": {
        # P0-3: separate cloud event photos from SD recordings, and state the
        # real service status and the real recording period.
        "house": {
            "zh": [
                "先把家裡的東西講清楚。門口有一顆門鈴攝影機，裡面插了一張記憶卡。",
                "這張卡上會存兩種東西：平常不間斷錄的五分鐘一段，以及偵測到動靜時寫的幾秒鐘短片。連續錄影只到九月八日為止，之後只剩短片。",
                "要注意的是：這些記憶卡上的影片不會上傳雲端。這個受測帳號沒有開通雲端影片服務，雲端只有事件照片。",
                "事件照片是攝影機偵測到動靜時拍的，在雲端保存大約三十天，手機 App 看得到。",
                "另外，家裡的電腦會自己去讀那些事件照片，做自動判斷。",
            ],
            "en": [
                "First, what is actually in the house. There is a doorbell camera at the front door with a memory card inside.",
                "The card holds two kinds of recording: continuous five-minute pieces, and short clips of a few seconds written when movement is detected. Continuous recording stopped on the eighth of September; after that only short clips were written.",
                "One thing to be clear about: the videos on that card are not uploaded to the cloud. This test account has no cloud video service, so the cloud holds event photos only.",
                "Event photos are stills the camera took when it noticed movement. They are kept in the cloud for about thirty days and the phone app can list them.",
                "Separately, a computer at home reads those event photos and makes an automatic judgement about them.",
            ],
        },
        # P1: the neighbour is the person's own account, not a measured rate.
        "watchlist": {
            "zh": [
                "我想要的其實很日常：家人回家不用通知我；陌生人在奇怪的時段出現，就傳個訊息給我。",
                "於是我在家裡的電腦上做了一個小服務，讓它去看雲端的事件照片，判斷照片裡的人是不是名單上的人。",
                "名單一開始來自手機自拍和社群網站的照片。結果我自己、我的家人，都被判成陌生人——這是我當時的觀察，不是量測出來的比率。",
                "後來我才去數：在舊名單載入的那段時間裡，有十三筆事件確實有可用的人臉，而這十三筆全部被判成陌生人。名單上只有家人，所以鄰居從來不在名單上，他被判成陌生人並不奇怪，也不能拿來當成誤判的證據。",
            ],
            "en": [
                "What I wanted was ordinary: do not notify me when family comes home, do send a message when a stranger appears at an odd hour.",
                "So I ran a small service on a computer at home. It reads the cloud event photos and decides whether the person in the picture is on my list.",
                "The list started as phone selfies and social media photos. The result was that I and my family were all judged as strangers. That was my own observation at the time, not a measured rate.",
                "Later I went back and counted. Over the period when the old watchlist was loaded, thirteen events did contain a usable face, and all thirteen were judged as strangers. Only family were on that list, so the neighbour was never on it; being called a stranger is expected for him and is not evidence about false-match rates.",
            ],
        },
        # P0-4 in plain language, and the denominator point kept honest.
        "numbers": {
            "zh": [
                "接下來講一個很多人會誤會的地方：成功率。",
                "我第一次看到「三次裡有一次會失敗」，以為這個功能只有六成七可靠。",
                "但那不是功能的成功率，而是「單次嘗試」的失敗率，而且它和每一次請求都得重新連線有關；重試一次通常會成功，但不是保證。",
                "還有一個數字是整段影片的下載：一批六段只有一段完整。同一個數字，分母是「嘗試的次數」還是「任務的次數」，答案差很多。",
            ],
            "en": [
                "Now a place where numbers mislead people: success rates.",
                "When I first read that one attempt in three comes back empty, I thought the feature only worked two times out of three.",
                "But that is the failure rate of a single attempt, not of the feature, and it is bound up with having to reconnect for each request. A retry usually works, but it is not guaranteed.",
                "There is a second number: complete downloads of a whole segment. In one batch of six, one came back complete. The same figure means very different things depending on whether the denominator is attempts or tasks.",
            ],
        },
        "recovery": {
            "zh": [
                "知道臉太小之後，我做了一個假設：那如果去記憶卡裡挖高畫質的畫面呢？比較大，臉應該也比較大。",
                "我沿著這條路走得很深：從雲端照片的時間點，回頭去記憶卡找涵蓋那個時刻的五分鐘影片，整段下載，再從裡面挑出清楚的臉。",
                "它技術上可行。我取回一張兩百六十九像素寬、清晰、沒有戴口罩的臉。",
                "但同一個量測顯示：兩千兩百五十個抽樣畫格裡未戴口罩的樣本大約兩張，完整段下載成功率約六分之一，所以不適合當主要建庫方案。",
                "目前建議改成在門口當場取樣，而改善後的真人辨識率還沒有量測。",
            ],
            "en": [
                "Once I knew the faces were too small, I formed a hypothesis: what if I dig the high resolution pictures out of the memory card instead? Bigger frame, bigger face.",
                "I followed that a long way: from a cloud photo's timestamp back to the five-minute recording on the card that covers that moment, downloading the whole segment and picking the clear faces out of it.",
                "It is technically possible. I retrieved one face two hundred and sixty nine pixels wide, sharp and unmasked.",
                "But the same measurement showed about two unmasked samples across two thousand two hundred and fifty frames, and one complete segment in six, so it is not suitable as the main enrolment method.",
                "The recommendation is now to sample at the door, and the improved recognition rate for real people has not been measured.",
            ],
        },
        "methods": {
            "zh": [
                "最後說明這件事是怎麼做的。",
                "提出問題、決定要驗證什麼、看證據、決定哪些結論還不能講，這些是我做的。",
                "找可能的解釋、寫分析與程式、跑測試與量測、整理文件，這些是我和 AI 一起做的。",
                "這是事後整理，不是當時的對話重現。畫面上所有畫面都是重畫或合成的。",
            ],
            "en": [
                "One last thing, because it is part of the result: how the work was done.",
                "Asking the questions, deciding what to verify, reading the evidence and deciding which conclusions are not yet allowed: that part is mine.",
                "Searching for explanations, writing the analysis and the code, running tests and measurements, and writing the documents: that part was done together with AI.",
                "This is a reconstruction written afterwards, not a recording of the original conversation. Every visual here is redrawn or synthetic.",
            ],
        },
    },
    "03-technical": {
        # P0-1 asked for English cards; the narration also had to stop implying
        # that a fresh session always wins on the first try.
        "session": {
            "zh": [
                "相機是電池裝置，平常在睡覺，所以連線不是打開 socket 就好：要喚醒、解析傳輸位址、建立原生 P2P 會話，再登入。",
                "這一段有三個實測限制：相機同時只服務一個 P2P 客戶端；被拒絕之後不一定馬上恢復，實測有連續五十分鐘每次都回同一個忙碌狀態；連續使用後會拒絕開新會話，實測連續四次失敗、需要等三分半。",
            ],
            "en": [
                "The camera is a battery device that sleeps, so connecting means waking it, resolving the transport address, establishing the native P2P session, then logging in.",
                "Three measured limits live here: the camera serves one P2P client at a time; a refusal does not necessarily clear quickly, and one measurement had every connect answer the same busy state for fifty minutes; and after continuous use it refuses new sessions, with four consecutive failures needing a three and a half minute wait.",
            ],
        },
        "five": {
            "zh": [
                "接著是這支影片的重點：五個只在真機上出現的問題。",
                "第一個，每個連線至多一次有效回放。同一次連線的第二次到第六次全部零位元組，而每一次都回報成功；修正是在回放前重開會話。",
                "但這不是「重開就一定成功」：同一輪實測裡，一條全新連線的第一次回放也是零位元組，而恢復期不會因為重連而歸零。所以修正後的流程是重開、等待、再一次；重連只是必要條件。",
                "第二個，編碼型別判錯。舊版只讀 payload 的第一個位元組，HEVC 的型別四和型別一會讀成 AVC 的參數集與切片，解碼器因此先用 H.264 建立、下一格才重建為 HEVC；重建丟掉參考幀，而一秒的事件片段沒有第二個關鍵幀，畫面就停在上一段。",
            ],
            "en": [
                "Now the centre of this video: five problems that only appear on real hardware.",
                "First, at most one effective replay per connection. Replays two through six on the same connection returned zero bytes each, and every one of them reported success. The fix is to reopen the session before replaying.",
                "But that is not “reopening always works”: in the same measurement a brand-new session's first replay also returned zero bytes, and the recovery window is not reset by reconnecting. The corrected procedure is reopen, wait, ask once more; a fresh session is necessary, not sufficient.",
                "Second, the codec type is misread. The old version read only the first byte of the payload, and HEVC types four and one look like an AVC parameter set and slice, so the decoder was created as H.264 and rebuilt as HEVC one frame later; the rebuild discards reference frames, and a one second clip with no second key frame keeps the previous picture.",
            ],
        },
        "five3": {
            "zh": [
                "第五個是下載，而它是兩個獨立問題疊在一起。",
                "第一，下載也是一次回放，卻沒有先重開會話，所以最常見的「先看再存」會排在前一次回放的恢復期之後，直接失敗。",
                "第二，時間預算是用影片長度乘三估算的，但真正要搬的是檔案大小；手機實測吞吐大約每秒六十一 kB，五秒的事件片段給十五秒預算並不夠。",
                "修正之後：下載重開會話、依大小給預算、等待恢復後再試一次；驗證方式是實際抽出檔案並用 ffprobe 檢查。",
            ],
            "en": [
                "The fifth is downloading, and it is two independent problems stacked.",
                "First, a download is also a replay but it did not reopen the session, so the most common flow, watch a clip then save it, queued behind the previous replay's recovery and failed outright.",
                "Second, the time budget was estimated as three times the video length, while what actually has to move is the file size. The phone measured about sixty one kilobytes per second, so a five second clip given fifteen seconds did not have enough.",
                "After the fix the download reopens the session, budgets from the size, and waits out the recovery before retrying. Verification is pulling the file off the phone and probing it.",
            ],
        },
    },
    "04-teaching": {
        # P0-6: the control experiment is inconclusive, not a refutation; the
        # burned-in stamp is strong here, not universally sufficient.
        "step3": {
            "zh": [
                "第三步是設計對照實驗：一次只改一個變項，其餘全部固定。",
                "這個專案裡有一個很好用的例子。症狀是第一次播放歷史影片成功，之後全部失敗。",
                "第一個假說是相機需要休息。要檢驗它，必須把「休息」和「第幾次」分開：如果是休息不夠，重新連線之後應該也要等；如果是次數，重新連線就應該可以回放。",
                "實測結果是：重新連線後的回放仍然可能是零位元組，恢復期也沒有被重連清掉。所以這個對照實驗的結果是「沒有區分出來」，而不是「假說被推翻」。",
                "真正的收穫是：原本的假說太粗。後續資料把規律收窄成「每個連線至多一次有效回放，而且恢復期不會因為重連而歸零」。",
            ],
            "en": [
                "Step three is designing a control: change one variable at a time and hold the rest fixed.",
                "There is a good example in this project. The symptom was that the first historical playback worked and everything after it failed.",
                "The first hypothesis was that the camera needs rest. To test it you have to separate rest from which attempt this is: if rest were the cause, reconnecting should still need a wait; if the attempt count were the cause, a reconnected session should replay.",
                "The measurement came back inconclusive: after reconnecting, the replay could still return zero bytes, and the recovery window was not cleared by the reconnect. So the control did not separate the two explanations; it did not refute one of them.",
                "The real gain was that the original hypothesis was too coarse. Later data narrowed the rule to at most one effective replay per connection, with a recovery window that reconnecting does not reset.",
            ],
        },
        "step2": {
            "zh": [
                "第二步是寫下假說，而唯一的硬性要求是：它必須可以被推翻。",
                "「系統有問題」不是假說，因為沒有任何觀察能推翻它。",
                "「回覆其實走另一條通道」是比較好的假說，因為它至少說出要去哪裡找資料。但要小心：在那條通道上收不到東西，不構成推翻——逾時、會話狀態、讀取方式都可能讓你收不到。",
                "所以好的假說還要附上：什麼樣的觀察會讓我放棄它。",
            ],
            "en": [
                "Step two is writing hypotheses, and the only hard requirement is that a hypothesis must be falsifiable.",
                "The system is broken is not a hypothesis, because no observation can refute it.",
                "The reply actually arrives on a different channel is a better hypothesis, because it at least says where to look. But be careful: receiving nothing on that channel does not refute it. A timeout, the session state, or the way you read the channel can all leave you with nothing.",
                "So a good hypothesis also comes with the observation that would make you drop it.",
            ],
        },
        "step4": {
            "zh": [
                "第四步是最重要的一步：用輸出本身驗證，不要用回報驗證。",
                "回報是對方說的，內容是你手上有的。當兩者衝突的時候，只有內容可以當證據。",
                "在這台受測相機上，內容驗證特別好用，因為它把時間烙印在畫面上。所以我可以解碼一格，讀出畫面裡的時間，再跟我要的檔案比對。",
                "這是這台裝置上的強證據，不是所有逆向情境的唯一充分證據。如果輸出沒有這種內在特徵，就得靠別的：例如同一段重複抓兩次是否位元組相同、或內容是否隨時間改變。重點是驗證必須來自輸出，不能來自呼叫端的自我宣告。",
            ],
            "en": [
                "Step four is the important one: verify with the output itself, not with the report.",
                "The report is what the other side said. The content is what you are holding. When they conflict, only the content can serve as evidence.",
                "On this test camera the content check is unusually convenient, because the time is burned into the picture. So I can decode one frame, read the time inside it, and compare it with the file I asked for.",
                "That is strong evidence on this device; it is not the only sufficient evidence in every reverse-engineering situation. If the output has no such intrinsic mark you fall back on other properties: whether fetching the same clip twice gives identical bytes, or whether the content changes over time. The rule is that verification has to come from the output, never from the caller's own announcement.",
            ],
        },
        "ex3": {
            "zh": [
                "第三題。請求也帶齊了參數，指定的是一週前的錄影。回報成功，收到影像。但畫面裡烙印的時間，是今天。",
                "這一題的答案是：目前不能確認這是要的那一段。條件對了、回報對了，但內容與指定對象不符。",
                "這是最容易被漏掉的一題，因為它同時具備成功訊息與看起來正常的影像，唯一的破口是那個時間戳。",
                "實務上的處理是：先把這一筆記下來，不要因為重試成功就當作沒事。同一輪觀察裡，有些不符合的請求重試後仍然不符合，也有些後來的嘗試是成功的，所以單次重試不構成結論。下一步是把條件一次改一個，找出哪個條件沒有被真正採用。",
            ],
            "en": [
                "Number three. The request also carried every parameter, naming a recording from a week ago. It reported success and picture data arrived. But the time burned into the picture is today.",
                "The answer is that we cannot confirm this is the requested recording. The conditions were right, the response was right, and the content does not match the request.",
                "This is the easiest one to miss, because it has both a success message and a normal looking picture. The only break is that timestamp.",
                "In practice: record the case, and do not treat a later success as if nothing happened. In the same round of observations some mismatches persisted across retries and some later attempts succeeded, so a single retry is not a conclusion either way. The next step is to change one condition at a time until the parameter that was not honoured becomes visible.",
            ],
        },
        "close": {
            "zh": [
                "把這五步再唸一次：觀察條件、寫下可推翻的假說、設計對照、驗證內容、更新結論。",
                "如果只能記一句，記這一句：看到成功訊息的時候，先提出兩個替代解釋，再設計一項能區分它們的檢查。",
                "第一題答錯是正常的，因為那正是這個方法要防的錯。",
            ],
            "en": [
                "Once more, the five steps: observe the conditions, write falsifiable hypotheses, design a control, verify the content, update the conclusion.",
                "If you keep only one sentence, keep this one: given a success message, state two alternative explanations and design one check that separates them.",
                "Getting question one wrong is normal. That is exactly the mistake this method exists to prevent.",
            ],
        },
    },
}

# Card headings that only exist in one language today.
TITLE_CARD_EN = {
    "01-research": {"audience": "For professors and security / red team interviewers"},
    "02-everyday": {"audience": "No security background needed"},
    "03-technical": {"audience": "Some Android, Linux and security background"},
    "04-teaching": {"audience": "No security background needed; scepticism required"},
}


# Fields that are layout, not words: they never need translating.
LANG_INDEPENDENT = {"kind", "data", "reveal", "reveal_mode", "accent"}


def convert_visual(visual: dict, en: dict, kind: str) -> dict:
    """Split a shared visual into language-independent data plus zh/en text.

    Anything the viewer reads ends up under `zh` / `en`; anything that is layout
    (the kind, the reveal mode, an accent choice) ends up under `data`. The
    renderer resolves `data` first and then the language block, so a scene can
    override a layout token per language if it ever needs to.
    """
    data = {k: v for k, v in visual.items() if k in LANG_INDEPENDENT and k != "kind"}
    zh = {k: v for k, v in visual.items() if k not in LANG_INDEPENDENT}
    out = {"kind": kind, "data": data, "zh": zh, "en": dict(en)}
    # sanity: nothing readable may be left outside a language block
    stray = set(out["zh"]) & LANG_INDEPENDENT
    if stray:
        raise SystemExit(f"layout keys leaked into zh: {sorted(stray)}")
    return out


def main() -> int:
    for path in sorted(C.SCENES.glob("*.json")):
        meta = json.loads(path.read_text(encoding="utf-8"))
        vid = meta["vid"]
        en_map = EN[vid]
        fix_map = FIX.get(vid, {})

        for sc in meta["scenes"]:
            sid = sc["sid"]
            kind = sc["visual"]["kind"]
            if sid not in en_map:
                raise SystemExit(f"{vid}/{sid}: no English visual defined")
            sc["visual"] = convert_visual(sc["visual"], en_map[sid], kind)
            if sid in fix_map:
                sc["zh"] = fix_map[sid]["zh"]
                sc["en"] = fix_map[sid]["en"]

        # English title / end cards: audience line and any Chinese left in them.
        for card in ("title_card", "end_card"):
            for lang in ("zh", "en"):
                text = json.dumps(meta[card][lang], ensure_ascii=False)
                if lang == "en" and any("\u4e00" <= ch <= "\u9fff" for ch in text):
                    raise SystemExit(f"{vid}/{card}/en still contains Chinese: {text}")
        meta["title_card"]["en"].update(TITLE_CARD_EN.get(vid, {}))

        path.write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n",
                        encoding="utf-8")
        print(f"migrated {path.name}: {len(meta['scenes'])} scenes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
