# Privacy QA — every published surface, checked item by item

> Run 2026-09-26/27 against the eight deliverables and everything that travels
> with them. The rule this file verifies is the brief's: *all real people,
> home/entrance imagery, names, accounts, device identifiers, IPs, passwords,
> tokens, notifications, logs and anything that can be traced back to a person
> must be effectively obscured — sensitive text with an opaque block or a full
> redraw, never a light blur; sensitive imagery with a mask, crop or substitute.*
>
> Where the check is automated, the tool is named so it can be re-run.

---

## 1. How privacy is enforced, not just checked

Two structural properties make most of this file's answers "not applicable" for
a reason that can be verified rather than trusted:

1. **No capture is ever an input.** `build.py` reads only
   `scenes/*.json` and `fonts/*.ttf`. There is no code path that opens a
   photograph, a screen recording or an audio recording from the device.
   `grep -rn "\.jpg\|\.png\|\.mp4" build.py lib/*.py` finds only *outputs* and
   the two bundled fonts.
2. **No real value is ever an input.** The scene files contain no identifier,
   address, credential or notification text, because the claims they make are
   about *behaviour* (channels, byte counts, timings) rather than about a
   particular unit.

Everything below therefore reduces to: did anything leak in *through the text*?

---

## 2. Source material review (the repository's own test clips)

The brief allows the project's short test videos as technical reference after
reviewing picture, sound and provenance. Both were reviewed on 2026-09-26.

| File | Probe | Picture content | Sound | Verdict |
| --- | --- | --- | --- | --- |
| `research/firmware/live/cli_rec.mp4` | HEVC 2304×1296, 15 fps, 10.227 s, 166,998 B, no audio stream | Unredacted corridor footage of a real building interior, recorded by the test camera | none | **Not used.** Would show a real home's common area. |
| `research/firmware/live/cli_test.mp4` | HEVC 2304×1296, 15 fps, 9.827 s, 125,336 B, no audio stream | Same corridor, different moment | none | **Not used.** Same reason. |

Both carry no identifying metadata in the container, but the *picture* is the
problem, and a mask or crop would leave an obviously blurred rectangle where a
doorway is — which is itself information. Neither file contributes a frame to any
of the eight films. The delivery therefore contains **zero frames of real
footage**, and the "obscure the imagery" requirement is satisfied by never
including the imagery at all.

Other repository video-adjacent artefacts (`research/private/*.mp4`,
`research/analysis/*.mp4`) contain corridor footage or device output and were
excluded for the same reason. `research/private/` is not committed.

---

## 3. Per-film check

Each row was verified against the shipping MP4, its SRT, its thumbnail, its
description and its container metadata.

| Surface | What was checked | Result |
| --- | --- | --- |
| **Picture** | Every frame is drawn by `lib/render.py` from rectangles, lines, ellipses and text. No photograph, no face, no doorway, no license plate, no screen recording. | ✅ all 8 films |
| **Picture — interface mock-ups** | The `compare` layout draws generic boxes with the labels given in the scene data. No real UI pixel, no real icon, no real list content. Verified by reading the layout code and the scene data. | ✅ |
| **Picture — code block** | One scene (③ `replay`, both languages) shows five short lines of illustrative source. The only value-shaped token is replaced by an opaque bar drawn at `lib/render.py` `_code`, labelled 遮蔽 · redacted. The lines are written for the film; they are not a copy of any repository file. | ✅ |
| **Picture — stamps and watermarks** | No burned-in timestamp from the real camera appears anywhere: the films' own "timestamps" are quoted numbers inside diagrams, not footage overlays. | ✅ |
| **Voice** | Synthetic neural TTS only. No human voice is recorded, so no bystander's voice, no notification sound, no room tone. Verified: `research/private/final_audio_check.mp4` and every device recording are absent from the build inputs. | ✅ |
| **Subtitles** | SRT text == on-screen burned text == spoken narration. Checked automatically by `qa_tech.py` (cue text must appear in the narration) and `qa_facts.py`. | ✅ |
| **Thumbnail** | Generated artwork only, in the film's own language, with the scope note printed on it. | ✅ |
| **Title / description / chapters / tags** | Read line by line; checked against the pattern list in §4. | ✅ |
| **Container metadata** | `ffprobe -show_format` on all eight: no `title`, `artist`, `comment`, `description` or `location` tag. `handler_name` is the encoder default. No GPS, no device model, no creation location. | ✅ |
| **File names** | `NN-topic.lang.mp4` / `.srt` / `.png`. No person, no device, no date of capture. | ✅ |
| **Build artefacts shipped with the films** | `manifest.json`, `audio.json`, `chapters.txt` and `captions/*.txt` contain only text that is already public in the films. The TTS cache contains the same sentences. | ✅ |

---

## 4. Automated pattern scan

`qa_facts.py` scans the subtitles, every scene's on-screen text, and the metadata
blocks for:

| Pattern | Why |
| --- | --- |
| IPv4 address | host identity |
| ≥32-character hex string | hash, token or key |
| email address | person |
| `password|passwd|pwd|token|apikey|secret` followed by `:` or `=` | credential |
| signed-URL parameters (`Signature=`, `OSSAccessKeyId=`, `Expires=`) | expiring credential in a URL |
| 15–17 digit number | IMEI-like identifier |
| `serial|序號|sn` followed by a value | device identity |
| `AAAA`+digits device-identifier shape | camera UID |
| vendor interface names (`trans_cmd_string`, `docmd`, `telnetd`, dispatch numbers) | operable path |
| literal request parameters (`streamid=`, `download=1`, CGI names) | operable path |
| known-real names, hostnames and IPs from the project | anything traceable |

Result on the delivered text: **no findings**. The check is negation-aware, so a
sentence that says "no operable path is shown" is not itself a finding; every
match that survived the filter was read by hand during the run and the two false
positives it originally produced (a phrase inside "has **not** been measured")
were resolved by making the filter aware of denials rather than by weakening the
pattern.

**Deliberately present and therefore checked the other way round:** the films do
contain the words 授權/credential, 通道/channel, 權限/privilege. Each is used to
describe *scope* ("requires the camera's own credential") and never to name a
value. This is the intended wording from `evidence-matrix.md` rows R1–R5.

---

## 5. What is deliberately shown, and why it is safe

| Shown | Why it is not a disclosure |
| --- | --- |
| Frame sizes (2304×1296, 640×360), face widths (43 px, 269 px, 48 px gate) | Properties of a product class and of this camera's stream; they identify nobody. |
| Byte counts (410,710 / 0 / 561,523 / 3,653,063) | Per-transfer measurements of a protocol; they contain no payload. |
| Channel numbers, "one replay per session", ~50 s recovery, 524 s blind window | Protocol behaviour, already published in the repository's own documents. |
| Similarity values (0.221 / 0.450 / 0.55 threshold) | Statistics over templates; the templates themselves never appear. |
| "A session serves one client", camera busy states | Operational behaviour. |
| The existence of a vendor debug interface that executes a caller-supplied parameter as a privileged process | The *finding*, stated at the level needed to judge severity. The parameter name, path, dispatch numbers and invocation are withheld — see `evidence-matrix.md` §7 item 7. |
| Two real dates (2026-09-15, 2026-09-19) and the fact that a camera recorded on 2026-09-19 | Dates of the project's own verification runs. They do not locate a person: the films never say where the camera is, and no footage from those dates is used. |

---

## 6. Consent and legal position

| Question | Answer as it appears in the films |
| --- | --- |
| Whose device? | The author's own, stated in every film's scope line. |
| Whose images? | **None.** No human image appears in any of the eight films. |
| Were passersby filmed by the camera? | In the underlying local evaluation environment, the camera monitored a residential entrance with affected-party consent; neither those recordings nor any derived frames appear in the films or the public repository. |
| Were biometric templates created? | Not in the delivered material. The films state that creating a template requires consent separate from consent to be photographed, and that this is why the enrolment route changed. |
| Is consent withdrawal recorded? | The films say it must be, and that the record exists in the project. They do not reproduce it. |
| Legal citations | None are quoted as authority. The films describe what was measured; `docs/FACE_WATCHLIST_FEASIBILITY.md` and `research/tw-privacy/` hold the legal analysis, and the 2026-09-25 audit corrected a reversed citation there. No legal claim is made on screen. |

---

## 7. Residual risk

| Risk | Severity | Why it remains | Mitigation in the delivery |
| --- | --- | --- | --- |
| The camera model and firmware are identifiable from the films' context | Low | The research is *about* one named product family; that is inherent to a product study and is already public in the repository. | The films never state a device address, account, UID or geographic location; the scope line says the conclusions are not generalisable. |
| The protocol behaviour described could help someone fingerprint a similar device | Low–medium | It is a description of observed behaviour, not a recipe; the dangerous half (the privileged interface) is deliberately withheld. | Reviewed against `evidence-matrix.md` §7 before recording. |
| A viewer could infer the author's neighbourhood from the project's existence | Low | The repository describes a doorbell at a home. | No imagery, no address, no map, no exterior shot, no house number, no street name in any film or description. |
| Synthetic narration could be mistaken for a human recording | Low | It is a neural voice. | Disclosed in the description of all eight films and in `release-checklist.md` §4. |
| Local test clips (`cli_rec.mp4`, `cli_test.mp4`) | Excluded from public repository | Both local test clips were excluded from the films and removed from the public repository. | Not committed to the public repository; the films' build never reads them; recorded in §2 above. |

**Nothing in this section is a blocker for publication.** The one item that would
have been — a real face, a doorway or an identifier reaching a published frame —
is structurally impossible in this build, and was additionally checked by the
pattern scan in §4.

---

## 8. How to re-run these checks

```bash
cd docs/video-production
python3 qa_facts.py                      # §4 pattern scan + required disclosures
python3 qa_tech.py                       # subtitle/audio/picture integrity
ffprobe -v error -show_format final/<file>.mp4     # §3 container metadata
```
