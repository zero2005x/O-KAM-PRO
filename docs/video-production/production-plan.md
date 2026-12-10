# Production plan — four topics, two languages, eight films

> Created 2026-09-26. Every claim in these films is traceable to a row in
> [evidence-matrix.md](evidence-matrix.md); that file is the authority, and this
> file is the plan built on it.

## 0. What is being delivered

| # | Topic | Audience | Target | Files |
| --- | --- | --- | --- | --- |
| ① | `01-research` | Professors, security / red-team interviewers | 8–9 min | `01-research.zh.mp4`, `01-research.en.mp4` |
| ② | `02-everyday` | Viewers with no security background | 5–8 min | `02-everyday.zh.mp4`, `02-everyday.en.mp4` |
| ③ | `03-technical` | Some Android, Linux and security background | 8–9 min | `03-technical.zh.mp4`, `03-technical.en.mp4` |
| ④ | `04-teaching` | Anyone learning to verify a conclusion | 8–10 min | `04-teaching.zh.mp4`, `04-teaching.en.mp4` |

Eight MP4 files, 1920×1080, H.264 High profile, yuv420p, 30 fps, AAC 160 kb/s
48 kHz stereo, loudness normalised to −16 LUFS. Each ships with its own SRT, its
own title, its own description with chapters, and a thumbnail.

**No human appears on camera, and no footage from the real camera is used.**
Every frame is a generated diagram, a redrawn interface sketch or a synthetic
record. That is a production decision, not a limitation: the alternative was
publishing images of a real doorway, real passersby and a real watchlist.

---

## 1. Requirement → how it is met

| Requirement | Where it is satisfied |
| --- | --- |
| Four topics, each with independent zh-TW and English narration, subtitles, title and description | `scenes/*.json` hold both languages side by side; `lib/tts.py` synthesises both; `make_captions.py` writes both |
| No face on camera, no live demo | All visuals are drawn by `lib/render.py`; nothing depends on a camera being reachable |
| The audience must see human/AI collaboration | §5 below; stated in ① and ② and in every description |
| Only real, documented collaboration may be claimed | §5 and `evidence-matrix.md` §8 |
| Privacy: people, homes, names, accounts, device IDs, IPs, passwords, tokens, notifications, logs | `qa/privacy-qa.md`; enforced by construction (no photographs anywhere) and by the metadata pass |
| Deliverables for YouTube, not uploaded | `captions/*.txt` and `qa/release-checklist.md`; nothing is published |
| Reproducible build | `build.py` plus `BUILD.md`; the TTS cache is content-addressed |
| Third-party rights | Two fonts, both OFL/permisive, credited in every description and in `fonts/README.md` |

---

## 2. Film ① `01-research`

**Audience.** Someone who will judge the work: a professor, or an interviewer
for a reverse-engineering or red-team role.
**Core message.** On a proprietary protocol, success is a claim and content is
evidence; the deliverable of this project is the evidence method.
**Opening 20 seconds.** The research question and the anomaly, no tool names.
**Main case.** The historical replay that reported success while relaying live
video. **Second case.** The enrolment hypothesis and the measurement that
bounded it.

| # | Scene | Chapter | Picture | Evidence |
| --- | --- | --- | --- | --- |
| 0 | `title` | — | Title card, research question, no narration | — |
| 1 | `question` | 研究問題 / The question | Statement + five-step chain | S3, S4 |
| 2 | `discovery` | 發現 / The discovery | Two independent causes, side by side | S1, S2, S9 |
| 3 | `falsified` | 被推翻的假說 / A hypothesis that died | Three measured byte counts | S5, S6 |
| 4 | `wrongcontent` | 最危險的一種 / The dangerous one | Honest failure vs dangerous failure | S3, S4 |
| 5 | `measurement` | 量測 / The measurement | The rewritten acceptance criteria | S2, S3, S4 |
| 6 | `timeline` | 證據的日期 / Dating the evidence | Three dates on an axis | S1, S10; audit row on the cheat sheet |
| 7 | `secondcase` | 第二條證據鏈 / Second evidence chain | 0.221 / 0.450 / 13-of-13 | F1, F2, F4 |
| 8 | `recovery` | 修正與限制 / The fix and its limit | Feasible but not worth it | F7, F8, F11, F12 |
| 9 | `limits` | 還沒成立的事 / What is not established | Four explicit gaps | E1, M1, M6, E2 |
| 10 | `decisions` | 人與 AI 的分工 / Who decided what | Two panels | matrix §8 |
| 11 | `security` | 資安觀察 / Security observation | Scope, level, impact | R1–R5 |
| 12 | `followup` | 後續研究 / Follow-up | Two narrow questions | — |
| 13 | `close` | 結語 / Closing | One sentence | — |
| 14 | `end` | 結語 / Closing | Two follow-ups, disclosure note | — |

**Closing line.** *The most expensive cost is not obtaining the data; it is
believing a result because it looked successful.*

---

## 3. Film ② `02-everyday`

**Audience.** Someone who owns a camera and has never read a protocol document.
**Core message.** "Success" and "the right picture" are two different claims, and
the timestamp on the picture is what settles it.
**Everyday vocabulary only**, with one line and one picture per unavoidable term.

| # | Scene | Chapter | Picture |
| --- | --- | --- | --- |
| 0 | `title` | — | Title card |
| 1 | `hook` | 開場 / Opening | Same success, two possibilities |
| 2 | `house` | 家裡有什麼 / What is in the house | Doorbell → cloud → app → home computer |
| 3 | `watchlist` | 我想做的事 / What I wanted | Expectation vs result |
| 4 | `evidence` | 怎麼確認 / How to check | Read the picture, not the message |
| 5 | `trap` | 陷阱 / The trap | The missing switch |
| 6 | `wrongfile` | 另一種拿錯 / Another wrong picture | Watch-then-save failure chain |
| 7 | `numbers` | 數字要看分母 / Watch the denominator | Three rates, three denominators |
| 8 | `why` | 為什麼認不出來 / Why it failed | 43 px / 48 px / 51 % |
| 9 | `recovery` | 我試過的路 / The route I tried | 269 px vs 2-in-2250 |
| 10 | `lesson` | 教訓 / The lesson | One good face ≠ a fixed list |
| 11 | `methods` | 怎麼做的 / How it was done | Two panels |
| 12 | `close` | 帶走什麼 / What to take away | Three habits |
| 13 | `end` | 結語 / Closing | The three habits |

**The lesson the brief asked for** is scene 5 plus scene 9: a result that looks
successful but carries the wrong content, and a route that produced one good
sample while being unusable as a method.

---

## 4. Film ③ `03-technical`

**Audience.** Someone who knows Android, Linux and a little security.
**Core message.** Five failures that only appear on real hardware, all sharing
one shape, and one verification method that catches all five.

| # | Scene | Chapter | Picture |
| --- | --- | --- | --- |
| 0 | `title` | — | Title card |
| 1 | `goal` | 目標 / Goal | App → credential → P2P → HEVC → replay |
| 2 | `session` | 憑證與會話 / Credential and session | Wake → resolve → connect → log in |
| 3 | `channels` | 通道分工 / Channel roles | Control / live / replay, and the blind window |
| 4 | `listing` | 清單 / Listing | 200 vs 10,396 vs 20 s |
| 5 | `replay` | 回放 / Replay | Annex-B check, parameter sets, AAC track |
| 6 | `five` | 真機上的五個問題 / The five | One replay per session |
| 7 | `five2` | 第三與第四個 / Third and fourth | Green picture; empty-card message |
| 8 | `five3` | 第五個 / The fifth | 0 B before, 61 kB/s, 300.4 s after |
| 9 | `verify` | 怎麼驗證 / How each was verified | One method, four steps |
| 10 | `security` | 資安觀察 / Security observation | Scope and level, no recipe |
| 11 | `limits` | 還沒解決的 / Still open | Four gaps |
| 12 | `close` | 結語 / Closing | One sentence |
| 13 | `end` | 結語 / Closing | The shared shape |

**Code on screen.** Scene 5 shows five short lines of source with one value
replaced by an opaque bar. The lines are illustrative of the *shape* of the fix
(decide video-ness from the payload, wait for parameter sets, never print the
identifier); they are not a copy of any file and contain no real value.

---

## 5. Film ④ `04-teaching`

**Learning outcome.** *Given a success message, state at least two alternative
explanations and design one check that separates them.*

| # | Scene | Chapter | Picture |
| --- | --- | --- | --- |
| 0 | `title` | — | Title card with the outcome |
| 1 | `outcome` | 學習成果 / Learning outcome | The five steps |
| 2 | `step1` | 第一步：觀察 / Observe | Conditions vs results, two columns |
| 3 | `step2` | 第二步：假說 / Hypotheses | Falsifiable vs not |
| 4 | `step3` | 第三步：對照實驗 / Control | Two hypotheses, two predictions |
| 5 | `step4` | 第四步：內容驗證 / Content check | Output, never the announcement |
| 6 | `ex1` | 練習一 / Exercise one | Synthetic record, parameter absent → live |
| 7 | `ex2` | 練習二 / Exercise two | Synthetic record, timestamp matches → historical |
| 8 | `ex3` | 練習三 / Exercise three | Synthetic record, conditions right, content wrong |
| 9 | `step5` | 第五步：更新結論 / Update | Can say / cannot say |
| 10 | `ethics` | 風險與倫理 / Risk and ethics | The four red lines |
| 11 | `close` | 結語 / Closing | The outcome restated |
| 12 | `end` | 結語 / Closing | The five steps |

**The exercises are constructed so that all three records show the same
`result = success` and real frames.** Every record, every field name and every
number in them is invented for teaching; the on-screen record card says so.
Nothing in the three exercises reproduces a real log line, and none of them
contains an operable detail: the failure they teach is a *missing* parameter and
a *mismatched* timestamp, which is what a learner needs and nothing more.

**Safety.** The film never shows how to reach another device, never names a
vendor interface, and closes on ethics before it closes on method.

---

## 6. Terminology — zh-TW ↔ English

Fixed pairs. The narration uses these words and no synonyms, so the two language
versions mean the same thing.

| 中文 | English | Note |
| --- | --- | --- |
| 回報成功 | reported success | The response, not the result |
| 內容驗證 | content verification | Verification from the output itself |
| 即時畫面 / 歷史畫面 | live picture / historical recording | The distinction the films turn on |
| 烙印時間戳 | burned-in timestamp | Printed into the picture by the camera |
| 事件照片 | event photo | The cloud still, 640×360 |
| 記憶卡 / 卡片 | memory card / card | Not "SD card" in ②, where 記憶卡 is used |
| 事件片段 | event clip | The short `_010` recording |
| 連續錄影段 | continuous segment | The five-minute `_100` recording |
| 會話 | session | One P2P connection |
| 通道 | channel | Numbered transport lane |
| 入庫 / 名單 | enrolment / watchlist | Adding a person; the list of people |
| 模板 | template | The stored face representation |
| 品質閘門 | quality gate | The `min_face_px` test |
| 門檻 | threshold | `match_threshold = 0.55` |
| 可分性 | separability | Within-person vs cross-person gap |
| 假說 / 可否證 | hypothesis / falsifiable | — |
| 對照實驗 | control experiment | One variable at a time |
| 尺度掃描 | distance sweep | The synthetic experiment |
| 盲窗 | blind window | The replay recovery period |
| 網格／示意 | diagram / redrawn sketch | Used in the visual credits |

**Numbers are written the same way in both languages**: with the date and the
test condition attached. Where a figure is spoken aloud, the same figure appears
on screen, so a viewer of either version can check it.

---

## 7. The collaboration record (the human/AI split)

The films say the human set the questions, judged the evidence and accepted the
result, while AI helped search hypotheses, analyse, implement and test. That
statement rests on the artefacts listed in `evidence-matrix.md` §8, and the
films state plainly that the account is a post-hoc reconstruction.

**Verifiable record, per film.**

| Film | How the split is presented |
| --- | --- |
| ① | Scene `decisions`, two panels: "decided by me" / "assisted by AI", plus the disclosure that no prompt is reproduced. |
| ② | Scene `methods`, the same two panels in everyday words. |
| ③ | Not a separate scene; the five failures are each attributed to "measured on the device" and the improvement claims are withheld where not measured. |
| ④ | Not a separate scene; the method is taught as a practice and the ethics section states what was and was not done. |

**What is claimed as the human's decision**, each with a dated artefact:

1. The old watchlist was cleared because the photos did not meet the requirement
   (user message, 2026-09-25 09:54 Taipei).
2. The SD-card recovery route was proposed and studied before implementation
   (same message).
3. The candidate set was narrowed to crops ≥75 px that passed the gate
   (user message, 2026-09-25 11:36).
4. The on-site enrolment path was run and written up as a run book before family
   participation (user message, 2026-09-25 20:44).
5. The video brief itself: topics, audiences, lengths, no-face rule, privacy
   rules, deliverables and the four never-claim boundaries
   (`docs/video-production/DEEPSEEK_HARNESS_PROMPT.md`, delivered 2026-09-26 23:38).

**What is claimed as AI assistance.** Searching for alternative explanations
(including the parallel literature and legal research recorded in `research/`),
writing analysis and code, running tests and measurements, and writing the
documents. **What is not claimed:** any original prompt text, any dialogue, any
percentage of contribution, and any timeline that is not carried by a dated
artefact.

---

## 8. Visual system

One style across all eight films, defined in `lib/style.py` and applied by
`lib/render.py`.

| Token | Value | Use |
| --- | --- | --- |
| Background | `#090e1a → #0e1426` gradient | Every scene |
| Cyan `#22e2d8` | structure, positive evidence | Accents, first panel |
| Purple `#965cf0` | process, second stream | Gradients, chips |
| Amber `#f0b04a` | the trap, the caveat | "Looks like" panels, warnings |
| Green `#4eca8a` | verified | Result chips |
| Type | Noto Sans TC 400/700 (OFL 1.1) | Headings, body, subtitles |
| Latin/numerals | DejaVu Sans (Bitstream Vera) | Numbers, code, English |
| Body sizes | 84 / 62 / 44 / 34 px at 1920×1080 | Headline / scene title / body / caption |

Readable-at-phone rule: no text smaller than 24 px at 1920×1080 (≈ 5 px at
360 px wide), body text at 34 px or more, and never more than two lines per
subtitle cue.

**Layout kinds** (all in `lib/render.py`): `title`, `statement`, `bullets`,
`flow`, `chain`, `timeline`, `metrics`, `compare`, `code`, `quiz`, `quote`,
`end`. There is no photograph anywhere in the set, and the two `compare` panels
that show an "interface" are hand-drawn rectangles with generic labels.

**One card per language (pass 2).** The first delivery used a single Chinese card
for both versions, so the English films narrated over Chinese diagrams. Every
scene now carries a full visual for each language, in the `visual.zh` /
`visual.en` blocks, and `lib/scenes.py` **refuses to load an English scene whose
card still contains CJK** unless the string is on an explicit allow-list (the
brand mark). Layout that never needs translating — the reveal mode, an accent
choice — lives in `visual.data` and is merged into whichever language is being
rendered. `qa_facts.py` and the loader check the cards themselves, not just the
titles.

**Progressive reveal.** Every content scene is rendered as several stills rather
than one. `render.reveal_steps()` bounds the count by both the content available
and the number of spoken sentences, and `build.clip_times()` distributes the
scene's measured audio across those steps in proportion to the words each step
covers. A four-bullet scene with two sentences therefore builds up as `[2, 4]`.
An eight-minute film of one card per forty seconds of speech reads as a
slideshow; three or four stills for the same card reads as an edit. Each still is
cut from the same master by `lib/video.py` with the subtitle cues of its own slice
burned in.

**Text face.** Every scene, in both languages, is drawn with Noto Sans TC. The
English versions quote Chinese source text and carry the Chinese brand name, and
DejaVu has no CJK coverage, so choosing it for English put empty boxes on screen.
Noto Sans TC covers Latin as well, so one face serves both and the two versions
stay visually identical.

**Where the text sits.** The brand, the scope note and the chapter label are in
the **top** band, and the whole bottom band below y=800 belongs to the subtitle.
In the first delivery they were all in the footer, which is exactly where a
two-line cue goes, so the subtitle covered them. `qa_tech.py` measures this on
the real pixels: it compares a frame that has a cue against a nearby frame that
has none, and fails the film if anything above the subtitle band changed.

**Subtitles.** One cue is at most two display lines, joined by the `\N` hard-break
marker so the player cannot re-wrap them, and every cue lasts between 0.8 and 7
seconds. English is wrapped on word boundaries only, and the space before a word
travels with that word, so `credential, through` cannot become
`credential,through`. The style is libass's opaque box (`BorderStyle=4`) at
23 px, which is what gives the measured contrast at 360 px wide.

**Motion.** Each scene enters with a slow background drift (a 1.2 % zoom over
the scene) and a hard cut between scenes. There are no transitions that could
hide a jump cut, and no scene is padded with a repeated shot: every scene's
length is the length of its narration plus a fixed hold.

---

## 9. Audio

| Item | Value | Why |
| --- | --- | --- |
| Voice, zh-TW | `zh-TW-HsiaoChenNeural` (Microsoft Edge neural TTS) | Natural Taiwan Mandarin, one consistent speaker |
| Voice, en | `en-US-AriaNeural` | Matching pace and register |
| Rate | −4 % | Measured on this script: zh 0.2285 s/char, en 0.0739 s/char |
| Inter-sentence pause | 0.5 s baseline, longer after 。！？ | Keeps subtitles legible |
| Cue floor / ceiling | 0.8 s / 7.0 s | Below the floor a cue flashes; above the ceiling it cannot be read in one go |
| Cue display lines | at most 2 | Phone-legible, and it is what the QR/QA measures |
| Subtitle line budget | 13 CJK chars / 34 Latin chars | Noto Sans TC is ~1.9× wider than DejaVu at the same size, so the Latin budget is smaller than a character count suggests |
| Scene lead-in / hold | 0.7 s before speech, 1.6 s after | Breathing room, no clipped words |
| Final loudness | `loudnorm I=-16 TP=-1.5 LRA=11` | Consistent across all eight |

**Disclosure.** The narration is synthetic speech, generated with a neural TTS
engine. This is stated in `qa/release-checklist.md` because YouTube's synthetic
media disclosure applies, and because a viewer should not be misled into
thinking a human recorded it.

---

## 10. Per-film material list

Everything below is generated by the build; nothing is sourced externally.

| Material | Count | Produced by |
| --- | --- | --- |
| Scene stills | 106 (four films × two languages) | `lib/render.py` |
| Scene audio | 106 + 8 cards | `lib/tts.py` (edge-tts, cached) |
| Subtitles | 8 SRT | `lib/captions.py` |
| Thumbnails | 8 PNG | `lib/thumbnail.py` |
| Titles, descriptions, chapters | 8 blocks | `make_captions.py` from `scenes/*.json` |
| Final films | 8 MP4 | `lib/video.py` |

**The two short test clips in the repository** (`research/firmware/live/cli_rec.mp4`,
`cli_test.mp4`, 10.2 s and 9.8 s, HEVC 2304×1296, no audio) were reviewed as
technical reference only. **Neither appears in any published frame**, because
both contain unredacted corridor footage of a real building. See
`qa/privacy-qa.md` §2 for the review record.
