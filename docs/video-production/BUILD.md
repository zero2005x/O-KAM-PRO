# Building the eight films

Everything in this video set is generated from files in this directory. There is
no editing session to recover, no project file from a proprietary editor, and no
manual step that is not in this document.

## 0. Short version

```bash
cd docs/video-production
python3 -m venv .venv-tts && .venv-tts/bin/pip install -r requirements.txt

python3 estimate.py                    # length check, no network
python3 build.py all                   # tts -> prepare -> captions -> assemble -> thumbs
python3 make_captions.py               # titles, descriptions, chapters
python3 qa_tech.py                     # decode, duration, black/freeze, cue sanity
```

Output: `~/okam-video-out/final/*.mp4` (eight files) and
`docs/video-production/thumbnails/*.png` (eight files). Override the output root
with `OKAM_VIDEO_OUT` if you want it somewhere else; nothing large is written
inside the repository.

## 1. Requirements

| Requirement | Version used | Note |
| --- | --- | --- |
| Python | 3.13 or 3.14 | Matching the repository's other venvs; 3.14.7 was used |
| `edge-tts` | 7.2.8 | Neural TTS. **Needs network access**: it calls a Microsoft endpoint |
| `pillow` | 12.3.0 | Rasterises every scene and thumbnail |
| `numpy` | 2.5.3 | Pulled in by pillow's build; not used directly by this code |
| `ffmpeg` / `ffprobe` | 7.0.2 | Static build in `~/.local/bin` was used. Needs `libx264`, `aac`, `libass`, `loudnorm` |
| Fonts | see `fonts/README.md` | Two files, both already in this directory |

```bash
cd docs/video-production
python3 -m venv .venv-tts
.venv-tts/bin/pip install --upgrade pip
.venv-tts/bin/pip install -r requirements.txt
.venv-tts/bin/python -c "import edge_tts, PIL; print('ok')"
ffmpeg -hide_banner -filters | grep -E 'subtitles|loudnorm|zoompan'
```

The `.venv-tts/` directory is git-ignored, like the repository's other venvs.

## 2. What the build reads

```
scenes/<vid>.json      the single source of truth: both languages, all visuals,
                       the YouTube metadata, and the chapter labels
fonts/*.ttf            the two OFL/perm-b licensed faces
lib/*.py               the pipeline
```

Nothing else is an input. In particular, **no photograph, no screen recording
and no audio recording from the real device is read by the build** — the privacy
guarantee is a property of the code, not of a manual editing step.

### 2.1 The scene file

One file per film holds both languages side by side:

```jsonc
{
  "vid": "01-research",
  "title":     { "zh": "…", "en": "…" },
  "thumbnail": { "zh": { "headline": "…", "sub": "…", … }, "en": { … } },
  "title_card":{ "zh": { "text": "…", "sub": "…" }, "en": { … } },
  "end_card":  { "zh": { "text": "…", "note": "…" }, "en": { … } },
  "youtube":   { "zh": { "title": "…", "hook": "…", "paragraphs": [ … ] }, "en": { … } },
  "scenes": [
    {
      "sid": "question",                       // stable id, used for file names
      "chapter": { "zh": "研究問題", "en": "The question" },
      "zh": ["旁白第一句。", "旁白第二句。"],   // one string per sentence
      "en": ["First sentence.", "Second sentence."],
      "visual": { "kind": "statement", "text": "…", "sub": "…" }
    }
  ]
}
```

**One sentence per array element is a contract, not a style choice.** The
sentence is the unit of synthesis, of timing and of subtitle placement, so a
paragraph pasted into one element will still be timed correctly but its
subtitles will be coarser.

A scene may override its visual per language by adding a `"zh"` or `"en"` key
inside `visual`.

## 3. Stages

| Stage | Command | What it does | Cost |
| --- | --- | --- | --- |
| seed | `python3 build.py list` | Lists the four films and their scene counts | instant |
| estimate | `python3 estimate.py` | Predicts each version's length from the text; fails a version outside its target window | instant |
| tts | `build.py all tts` | Synthesises every sentence, measures its duration with `ffprobe`, and calibrates per-character timing. Cached | ~2 min per language, first time |
| prepare | `build.py all prepare` | Freezes the frame timeline and rasterises one PNG per scene | ~1 s per scene |
| captions | `build.py all captions` | Writes the SRT and the chapter list from the same timeline | seconds |
| assemble | `build.py all assemble` | Burns the SRT into the whole picture once, cuts the reveal slices from that master by frame number, concatenates, builds the narration track from the same scene boundaries, normalises loudness | ~10 min per film |
| thumbs | `build.py all thumbs` | Renders the eight thumbnails | instant |
| storyboards | `python3 make_storyboards.py` | Writes the eight storyboard / edit sheets from the manifests | seconds |
| contact sheets | `python3 make_contact_sheets.py [vid]` | One frame per scene plus five named grabs per film, into `$OKAM_VIDEO_OUT/qa/<vid>.<lang>/` | ~1 min per film |
| release report | `python3 make_release_report.py` | Hashes, sizes, durations and companion files | seconds |
| all | `build.py all` | All of the above in order | ~30 min cold, ~10 min warm |
| one | `build.py one 03-technical tts prepare` | Runs selected stages for one film | — |

Useful flags: `--force` (ignore the TTS cache and re-render every scene PNG),
`--videos 01-research,04-teaching` (select films).

`build.py audit_length.py` prints the exact timeline from the synthesised audio,
which is the number the published file will have:

```bash
python3 audit_length.py
```

## 3.1 Two traps worth knowing about this toolchain

Both were found by measuring the output, and both are guarded now:

* **Seeking rebases the subtitle clock.** `-ss` before `-i` makes the output start
  at zero, so a subtitle burned into a slice appears `start` seconds late. The
  pipeline therefore burns the whole film in one pass (`lib/video.py:burn_master`)
  and cuts the reveal slices out of that master by frame number
  (`slice_frames`), which also removed the need to seek at all.
* **`select` plus `setpts` or `-frames:v` loses frames.** On this material,
  `select` alone emits the frames asked for; adding
  `setpts=N/FRAME_RATE/TB` re-times them into duplicates the muxer drops (114
  frames became 96), and adding `-frames:v` does not restore them. The slice is
  `select` + `-vsync 0` only, and `qa_tech.py` verifies the frame count of every
  film against its timeline.

## 4. Why the timing is trustworthy

The timeline is built from measured audio, frame-exact, once:

1. every sentence is synthesised and its real duration read with `ffprobe`;
2. the scene's narration is assembled with explicit silence between sentences,
   and the concatenated length is measured again;
3. the scene's frame count is `round((measured + hold) × 30)`, and the boundary
   is rounded rather than the length, so the frames sum exactly;
4. the video segments, the narration track and the subtitle offsets all derive
   from those same frame counts.

Consequence: the subtitle file cannot drift from the picture, and the chapter
marks in the description are the scene starts of the published file.

### Subtitle timing in detail

`edge-tts` reports sentence boundaries only, and for Chinese it reports the whole
sentence as one boundary whose duration is the entire sentence. Timing therefore
cannot come from those boundaries: an earlier version subtracted them as a
baseline and collapsed every character after the fourth of a long sentence onto
one timestamp, which is what produced 0.02 s cues.

The pipeline measures the timing instead. For each sentence it synthesises
`text[:m]` at several anchor positions and reads each prefix's own duration,
which is the time by which character *m* has been spoken; between anchors the
per-character times are interpolated. `CALIBRATION_VERSION` in `lib/tts.py` is
mixed into every cache key, so a change to this calculation invalidates the
cached measurements rather than silently reusing them — the trap that made a
corrected algorithm still produce the previous pass's cues.

## 5. Reproducibility

| Aspect | Guarantee |
| --- | --- |
| Pixels | Deterministic: same JSON + same fonts + same Pillow version = identical PNG |
| Audio | The TTS cache is content-addressed (`sha256(voice, rate, text)`), so re-running reuses the exact same mp3 bytes |
| Cache location | `$OKAM_VIDEO_OUT/cache/tts/<first two hex>/<hash>.mp3`, with `<hash>.json` (boundaries) and `<hash>.dur` (duration) |
| Timeline | Derived from the cached audio durations; stable across runs |
| Encoder | `libx264` with a fixed preset, CRF and GOP; AAC at 160 kb/s |
| Loudness | `loudnorm I=-16 TP=-1.5 LRA=11`, single pass, applied identically to all eight |

**What is not bit-identical.** `edge-tts` contacts a remote service. The cache
makes *this* build reproducible, but generating audio for *new* text depends on
that service being reachable. If it is not, the build stops with a clear error
rather than producing a partial film.

**Rebuilding from the cache only** (no network):

```bash
ls $OKAM_VIDEO_OUT/cache/tts | wc -l        # content-addressed entries
python3 build.py all                        # tts reports "cached" for every scene
```

## 6. Output layout

```
$OKAM_VIDEO_OUT/                        default ~/okam-video-out
├── cache/tts/…                         content-addressed audio (safe to keep)
├── build/<vid>/<lang>/
│   ├── <sid>.png                       one still per scene
│   ├── <sid>/scene.mp3                 per-scene narration
│   ├── audio.json                      measured durations + spoken windows
│   ├── manifest.json                   the frozen timeline (scenes, frames, starts)
│   ├── seg-<sid>.mp4                   one encoded segment per scene
│   ├── video.mp4                       concatenated video, no audio, no subtitles
│   ├── narration.wav                   48 kHz stereo narration track
│   ├── <vid>.<lang>.srt                the subtitle file that ships
│   └── chapters.txt                    YouTube chapter lines
└── final/
    ├── <vid>.<lang>.mp4                the eight deliverables
    └── <vid>.<lang>.srt                copies of the eight subtitle files

docs/video-production/
├── captions/<vid>.<lang>.txt           title + description + chapters + tags
├── storyboards/<vid>.<lang>.md         storyboard / edit sheet per version
├── thumbnails/<vid>.<lang>.png         eight thumbnails
├── qa/privacy-qa.md                    per-surface de-identification record
├── qa/release-checklist.md             sign-off table and upload steps
├── qa/release-report.md                hashes, sizes, durations, QA verdicts
└── dist/final/                         the eight mp4 + srt, staged (git-ignored)
```

`dist/` is git-ignored on purpose: 289 MB of deliverable does not belong in a
repository, and the absolute path below is the canonical location.

```
~/okam-video-out/final/        the eight MP4 (canonical)
docs/video-production/dist/final/   staged copies + SRT
```

## 7. Quality gates

```bash
python3 estimate.py          # nothing outside its target length
python3 audit_length.py      # the same, from the measured audio
python3 qa_tech.py           # decode, streams, duration, frames, black, freeze,
                             # audio level, cue windows, cue text fidelity
python3 qa_facts.py          # forbidden over-claims and privacy patterns
python3 make_storyboards.py  # the eight edit sheets
python3 make_release_report.py > qa/release-report.md
```

`qa_tech.py` fails a film if: a stream is missing or the wrong codec, the
container duration differs from the timeline by more than half a second, the
frame count differs by more than two, any sampled frame is near-black, any frame
is unchanged for more than four seconds, the audio is silent or clipping, any
subtitle cue falls outside every spoken window, any cue's text does not appear
in the narration, or the largest subtitle gap exceeds twelve seconds.

## 8. Adding or changing a film

1. edit `scenes/<vid>.json`;
2. `python3 estimate.py` — does the version still fit its window?
3. `python3 build.py one <vid> tts prepare captions assemble thumbs --force`;
4. `python3 make_captions.py`;
5. `python3 qa_tech.py <vid>`;
6. if the change touches a factual claim, update
   [evidence-matrix.md](evidence-matrix.md) first, then the scene file.

## 9. Licences and credits

| Asset | Licence | Where |
| --- | --- | --- |
| Noto Sans TC 400 / 700 | SIL Open Font License 1.1 | `fonts/` |
| DejaVu Sans, DejaVu Sans Mono | Bitstream Vera / DejaVu licence | system package, not redistributed |
| Narration | Generated with `edge-tts`; no third-party recording | — |
| Music | **None.** No music is used anywhere in the set | — |
| Imagery | **None.** Every pixel is drawn by this code | — |

See `fonts/README.md` for the exact download URLs and SHA-256 of the two font
files, and `qa/release-checklist.md` for the disclosure text that mentions the
synthetic narration.
