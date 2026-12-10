# Second pass — response to `REVIEW_2026-09-27.md`

> 2026-09-28. This is the pass that rebuilt all eight films after the first
> review. It answers the review item by item, and it records what the new checks
> would have caught in the old build.
>
> **Nothing was uploaded.** Every number below comes from the files in
> `dist/final/` and from the commands named next to it.

## 1. Summary of the change

| Area | Before | After |
| --- | --- | --- |
| English visuals | 48 content scenes, **0** English cards; English narration over Chinese diagrams | 48 scenes + title/end cards, each with a full English visual; the loader **refuses** an English scene whose card still contains CJK |
| Cues under 0.8 s | 21 | **0** |
| Cues over 7 s | 145 | **0** |
| Cues with more than 2 lines | 25 in `03-technical.en`, 9 in `04-teaching.en`, up to 9 lines | **0** |
| Glued English words | `credential,through`, `historicalrecording`, `theverification` | **0** |
| Subtitles over card content | cues covered the footer, the timeline detail and the chain labels | brand + scope + chapter moved to the **header**; no still inks the subtitle band; checked on the pixels |
| Cards that build up | 1 still per scene, up to 40 s of narration on one picture | 2–5 reveal steps per scene, cut when their sentence is spoken |
| Chapters | first mark `0:03` in all eight | first mark **`00:00`** in all eight, ≥3 marks, ≥10 s apart, ascending |
| Fact errors | 4 substantive (see §3) | corrected in both languages, on the cards, in the subtitles and in the descriptions |

## 2. P0 items

### P0-1 English visuals — fixed

`scenes/*.json` now carry a visual per language:

```jsonc
"visual": {
  "kind": "chain",
  "data": { "reveal": "auto" },        // layout only
  "zh": { "title": "…", "steps": [ … ] },
  "en": { "title": "…", "steps": [ … ] }
}
```

* `lib/scenes.py` resolves `data` + one language block, and `validate_visual()`
  raises on any CJK left in an English block, except an explicit allow-list that
  currently holds one entry: the brand mark `O-KAM Pro · 雲瞳 CloudIris`.
* All 48 content scenes and all eight title/end cards were translated by hand.
* `qa_facts.py` fails a film whose English card text contains CJK.
* Verified on the output, not on the JSON: see the frame grabs in §6.

### P0-2 Subtitle overflow — fixed

Three separate defects, all reproduced and fixed:

1. **0.02 s flashes.** The cue builder merged a short cue into its neighbour and
   then clamped the end to the sentence's own end, which collapsed a cue landing
   in the last hundredths of a sentence. Cues are now grown one text unit at a
   time and closed only when the next unit would exceed the ceiling, so a cue
   cannot be shorter than the floor unless the whole sentence is.
2. **Up to nine lines.** Two causes: the wrapper dropped the character it broke
   on, gluing words together, and the SRT writer emitted every wrapped line as a
   separate SRT line, so the player wrapped them again. English is now wrapped on
   word boundaries with the checks done in pixels, and the two lines of a cue are
   joined with libass's `\N` hard break.
3. **Twenty-second cues.** The old ceiling was the whole sentence. Every cue now
   sits inside [0.8 s, 7.0 s]; a cue that would straddle the ceiling is cut there
   and the next cue starts at that point, so no word is dropped.

Measured on the shipped SRTs:

| File | Cues | <0.8 s | >7 s | >2 lines | glued words |
| --- | --- | --- | --- | --- | --- |
| `01-research.zh.srt` | 122 | 0 | 0 | 0 | 0 |
| `01-research.en.srt` | 168 | 0 | 0 | 0 | 0 |
| `02-everyday.zh.srt` | 99 | 0 | 0 | 0 | 0 |
| `02-everyday.en.srt` | 131 | 0 | 0 | 0 | 0 |
| `03-technical.zh.srt` | 124 | 0 | 0 | 0 | 0 |
| `03-technical.en.srt` | 157 | 0 | 0 | 0 | 0 |
| `04-teaching.zh.srt` | 118 | 0 | 0 | 0 | 0 |
| `04-teaching.en.srt` | 172 | 0 | 0 | 0 | 0 |

**A fourth defect was found while fixing these, and it was the real cause of the
flashes.** `edge-tts` returns the whole Chinese sentence as one boundary, whose
duration is the entire sentence; the old timing code subtracted that as a
baseline, so the first four characters of every long Chinese sentence got real
timestamps and the remaining fifty-nine collapsed onto the last one. The timing
is now measured directly: the pipeline synthesises `text[:m]` for a handful of
*anchor* positions and uses each prefix's own duration as the time at which
character `m` is spoken. `CALIBRATION_VERSION` is mixed into every TTS cache key,
so this kind of fix cannot be silently undone by a stale cache again.

### P0-3 Cloud versus SD — fixed

* `02-everyday` `house` no longer says the memory-card recordings are uploaded.
  It now states that they are **not**, that this test account has **no cloud
  video service**, and that the cloud holds event photos only.
* Continuous recording is described in the past tense with its end date: the
  card recordings are the five-minute `_100` segments and the short `_010`
  clips, and continuous recording stopped on 2026-09-08.
* Evidence: `docs/PROJECT_STATUS.md:84` (`isOpen:false`, `没开通云存储`) and
  `:124` (continuous recording ends 2026-09-08 22:51); also
  `docs/SD_CARD_RECOVERY_FEASIBILITY.md:39-50` for the two kinds of segment.
* `qa_facts.py` now fails a scene that claims cloud upload of card recordings or
  uses the present tense for continuous recording.

### P0-4 The replay contract — fixed

`01-research/falsified`, `03-technical/five` and `04-teaching/step3` now say:

* the rule is **at most one effective replay per connection**;
* a fresh connection is **necessary, not sufficient** — in the same measurement
  run session A was fresh and its first replay returned **0 bytes**, while fresh
  sessions B and C returned 410,710 and 411,710 bytes;
* the recovery window is **not reset by reconnecting** — a replay sent 1 s after
  a fresh session came back empty three times in a row;
* the workable procedure is *reopen, wait, ask once more*.

Evidence: `docs/P2P_SD_PLAYBACK.md` §8.2 (the table and the recovery paragraph).
`qa_facts.py` fails "the first replay always succeeds", "reconnecting always
succeeds" and "reconnecting resets the recovery window".

### P0-5 Attribution — corrected

* The invented opening **"twenty minutes earlier"** is gone; film ① now opens on
  the two symptoms.
* The **"I proposed the recovery-period hypothesis"** framing is gone from ① and
  from ④. The narration describes the experiment and its result without claiming
  who proposed the hypothesis, because no artefact records that.
* **The brief is no longer described as the user's own words.** It was drafted by
  the assistant and delivered by the user as their instruction; that is now what
  `evidence-matrix.md` §8 says, with the old wording quoted as the error it was.
* Film ①'s `decisions` scene now lists only decisions that carry a dated user
  message, and says so.
* `qa_facts.py` fails any narration asserting a personal timeline
  ("twenty minutes earlier").

### P0-6 The teaching film's reasoning — fixed

* **Step 2** now says explicitly that receiving nothing on the other channel
  **does not refute** the hypothesis: a timeout, the session state or the way the
  channel is read can all leave you with nothing.
* **Step 3** now reports the control experiment as **inconclusive** — it did not
  separate the two explanations — and describes what the data actually narrowed
  the rule to, instead of claiming a refutation.
* **Step 4** now says the burned-in stamp is strong evidence **on this device**,
  and names the fallbacks for output with no such mark.
* **Exercise 1** no longer treats one frame as proof either way: the answer is
  "we cannot tell from this record alone", the missing parameter is explained as
  a plausible alternative, and the check that separates them is named.
* **Exercise 2** adds why the stamp is strong here and why that is not universal.
* **Exercise 3** no longer says a retry is pointless: it says some mismatches
  persisted across retries and some later attempts succeeded, so a single retry
  is not a conclusion either way, and gives the next check.
* `qa_facts.py` fails the old phrasings (silence-as-refutation,
  retry-as-conclusive).

### P0-7 Chapters — fixed

* `build.youtube_chapters()` is the single source for both the film's chapter
  file and the description, so they cannot disagree.
* The first mark is `00:00` and carries the film's **opening** label
  (`opening_label` in each scene file), not the closing one — the old build
  labelled the first second of every film "結語 / Closing".
* The builder drops a mark that is less than ten seconds after the previous one
  and keeps at least three marks; `qa_facts.py` verifies first-mark-is-zero,
  ascending order, the ten-second gap and the count on the shipped descriptions.

## 3. P1 items

| Item | Action |
| --- | --- |
| Cards were one image with 30–50 s of narration | Every content scene is now 2–5 reveal steps (`render.reveal_steps`, `build.clip_times`), cut in proportion to the words of the sentences each step covers. A four-bullet scene with two sentences builds up as `[2, 4]`. |
| Evidence excerpts must be labelled | No real-footage excerpt is used at all, so nothing can be mistaken for a device screenshot. Every card carries either measured numbers or the film's own synthetic example, and the teaching film's records say "synthetic record (teaching example, not a real log)" on the card. |
| Non-enrolled passerby self-report merged into the thirteen events | `02-everyday/watchlist` now separates them: the family observation is described as the person's own observation, the thirteen events are stated as an observation under the old watchlist, and it says the neighbour was never on the list so his being called a stranger is not evidence about false matches. `qa_facts.py` requires the old-watchlist context whenever the thirteen are mentioned. |
| `release-checklist.md` invented a publication gate | Rewritten as **risk reminders**: the vendor decision and the family-enrolment decision are the user's, the films contain no human image, and ③/④ carry neither item. |
| QA and checklist out of date, hashes stale | All QA re-run against the rebuilt files; `qa/release-report.md` regenerated with the new hashes and durations. |

## 4. What the strengthened QA would have caught in the old build

Each check was run against the old artefacts before the rebuild. All of these
failed then and pass now.

| Check | Old result | New result |
| --- | --- | --- |
| English cards translated (`lib/scenes.py`, `qa_facts.py`) | 4 films, 48 scenes untranslated | pass |
| Cue < 0.8 s | 21 | 0 |
| Cue > 7 s | 145 | 0 |
| Cue > 2 display lines | 25 in one file, worst 9 lines | 0 |
| Glued English words | present in 3 files | 0 |
| Subtitle contrast in the band | — | ≥ 60/255 on every film |
| Card content inside the subtitle band | present on many scenes | 0 scenes |
| Chapter zero / order / spacing | 8 films at `0:03` | pass |
| Per-scene semantics (P0-3…P0-6 phrasings) | 6 scenes failed | pass |

## 5. Audio: what was checked, and what was not

**No audio device exists in this environment, so no film was listened to.** That
is a limit of the tooling, and it is not recorded as a pass.

What *was* done:

| Check | Result |
| --- | --- |
| Decode of every audio track | clean, no errors |
| Mean and peak level | −19.6 to −20.9 dB mean, no clipping |
| Loudness normalisation | applied to all eight, single pass |
| Cue windows lie inside the spoken audio | checked per cue in `qa_tech.py` |
| Cue text matches the narration it belongs to | checked per cue |
| Pronunciation of technical terms | **not verified by ear.** The TTS input is the narration text itself, which is written to be read aloud: acronyms are spoken as words ("HEVC", "AAC") or spelled out in the script where the narration needs it, and numerals are written as words in Chinese ("兩千三百零四") and as words in English ("two thousand three hundred and four") so the synthesiser cannot read a digit string as a different number. |

**One term is worth a human ear before publication:** `03-technical` reads
"P2P", "HEVC", "Annex-B", "AAC" and "ffprobe" aloud. They are written as-is in
both languages. A listener should confirm they are intelligible.

## 6. Spot checks

Contact sheets and full-resolution grabs for every film are in
`~/okam-video-out/qa/<vid>.<lang>/`:

* `contact.png` — 12 frames, one per scene where the film has that many, so the
  sheet shows the whole film rather than the opening card twelve times.
* `grab-00-opening_*.png`, `grab-01-first-scene_*.png`, `grab-02-middle_*.png`,
  `grab-03-longest-cue_*.png`, `grab-04-closing_*.png` — the five points the
  review asked for, including the scene with the longest subtitle cue.


| Film | Duration | Size | Longest cue | Grabs (s) |
| --- | --- | --- | --- | --- |
| `01-research.zh` | 8:54.0 | 64.7 MB | 6.8 s | 1, 29, 267, 374, 532 |
| `01-research.en` | 8:42.3 | 68.4 MB | 4.9 s | 1, 28, 261, 467, 520 |
| `02-everyday.zh` | 7:14.7 | 48.3 MB | 6.3 s | 1, 15, 217, 197, 432 |
| `02-everyday.en` | 7:01.7 | 50.5 MB | 6.2 s | 1, 13, 210, 102, 419 |
| `03-technical.zh` | 8:15.5 | 57.2 MB | 5.8 s | 1, 22, 247, 137, 493 |
| `03-technical.en` | 8:15.1 | 61.3 MB | 4.6 s | 1, 23, 247, 242, 493 |
| `04-teaching.zh` | 8:40.2 | 58.8 MB | 6.9 s | 1, 24, 260, 348, 518 |
| `04-teaching.en` | 8:45.3 | 69.3 MB | 5.2 s | 1, 24, 262, 311, 523 |

Filenames, byte sizes and SHA-256 for all eight are in `qa/release-report.md`.

## 7. Defects found and fixed inside this pass

These were not in the review; they were found by looking at the rebuilt output.

| Defect | How it was found | Fix |
| --- | --- | --- |
| Cards wrapped mid-word ("pictur / e", "An / droid") | zoomed crop of a rendered frame | the wrapper is now word-wise for Latin text and only hard-splits a word that cannot fit on a line at all |
| The chain card drew its detail line below the card's own box | frame grab | the row height and gap are derived from the space above the subtitle band, and the label and detail have their own columns |
| The title card put the disclaimer inside the subtitle band | the new band check | brand and disclaimer moved into the top band |
| The thumbnail's decorative motif reached into the subtitle band | the new band check | motif shortened |
| Every subtitle slice was burned `start` seconds late | a frame at 216 s showed the cue that belonged at 116 s | the whole film is burned in one pass with no seek, and the slices are cut from that master by frame number |
| Slices lost 16 % of their frames | `ffprobe` frame counts | `setpts=N/FRAME_RATE/TB` and `-frames:v` both drop frames after `select` on this material; removed, and the slice is `select` + `-vsync 0` only |
| Every frame grab of one file was byte-identical | `md5sum` of the grabs | `-map 0:v:0` and `-f image2` are both required on this ffmpeg build, otherwise it writes a frame from the wrong stream and reports success |

## 8. Still open for the user

| Item | Why it is theirs |
| --- | --- |
| Watching all eight end to end | The automated checks judge structure, text and sampled pixels. They cannot judge whether a sentence is a fair summary. §3 of `qa/release-checklist.md` is the sign-off table. |
| Listening for pronunciation | No audio device here. §5 names the terms worth checking. |
| Vendor contact | A judgement about the vendor relationship, not a technical question. |
| Family enrolment | Whether to describe the plan publicly is the user's decision. |
| Publishing | Not done, by instruction. |
