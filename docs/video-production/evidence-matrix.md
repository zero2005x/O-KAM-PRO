# Evidence matrix — what the eight videos may and may not claim

> Created 2026-09-26 for the four-topic, bilingual (zh-TW / en) video set.
> **This file must be read before any script is written or changed.**
>
> Every public claim in the eight videos is traceable to a row here. If a claim is
> absent, it does not go in a script. If a row says a stronger wording is
> **forbidden**, the narration may not use it even if it sounds better.
>
> Reading order used: `README.md`, `docs/PROJECT_STATUS.md`,
> `docs/DOCUMENTATION_AUDIT_2026-09-25.md`, `docs/P2P_SD_PLAYBACK.md`,
> `android-project/README.md`, `docs/SECURITY_ANALYSIS.md`,
> `docs/CGI_DOCMD_ROOT_RCE.md`, `docs/EVENT_CLIP_INTEGRATION.md`,
> `docs/RECOGNITION_MEASUREMENT.md`, `docs/ENROLLMENT_RUNBOOK.md`,
> `docs/SD_CARD_RECOVERY_FEASIBILITY.md`. Constants were re-verified against the
> source tree on 2026-09-26 (see §6).

Legend — **evidence grade**

| Grade | Meaning |
| --- | --- |
| **A — on-device measured** | Observed on the physical camera and/or the physical phone, with a named artefact or a reproducible script. Safe to state as a result *for this device*. |
| **B — code/test verified** | The code exists and its tests pass, but it has never run against hardware. State as "implemented and tested", never as "works". |
| **C — static analysis only** | Derived from a binary, a disassembly or a captured protocol trace. State as "we read this in the firmware", not as "we observed the device do this". |
| **D — geometric or modelled estimate** | A calculation or a controlled synthetic experiment. State as an upper bound or a model, never as a field measurement. |
| **E — not measured** | Explicitly open. Must be named as open in the video, or left out. |

**Scope sentence that every video repeats in some form.** Everything below was
measured on one owned BMW1 doorbell and one Xiaomi Android 13 phone, together
with one Eye4 cloud account. It is not a statement about other models, other
firmware versions, or other accounts.

---

## 1. The SD-card historical replay chain (video ①, ③, ④)

| # | Claim (usable wording) | Source | Date | Conditions | Grade | Forbidden over-reach |
| --- | --- | --- | --- | --- | --- | --- |
| S1 | Historical SD recordings can be replayed over the camera's own P2P transport, and the content really is the historical recording. | `docs/P2P_SD_PLAYBACK.md:3-7`, `:219-224`; `docs/PROJECT_STATUS.md:76`, `:92-94` | 2026-09-15 (Pi), 2026-09-19/20 (Android) | Real camera, real phone; replay driven through the app's own screens | A | Do not say "any recording, any camera, any time". The command set is firmware-specific. |
| S2 | The evidence for S1 is that the timestamp burned into the decoded picture matches the recording's own filename; playability and duration are checked as well. | `docs/P2P_SD_PLAYBACK.md:219-224`, `:550-560`; `docs/PROJECT_STATUS.md:92-94` | 2026-09-15 / 09-19 / 09-20 | Frame decoded from the replayed stream, timestamp read from the picture | A | Do not describe `result=0` or "we got frames" as the evidence. |
| S3 | `result= 0;` alone does not prove replay. A replay request **without** the download flag silently relays the **live** picture and still answers `result= 0;` with real 2304×1296 frames. | `docs/P2P_SD_PLAYBACK.md:126-134`; `README.md:9`; `docs/PROJECT_STATUS.md:94` | measured 2026-09-15 | `livestream.cgi?streamid=4&…` without `download=1` | A | Do not soften this to "usually works" or present it as a hypothetical. |
| S4 | Receiving frames, or producing an MP4 file, is likewise not proof. | `docs/PROJECT_STATUS.md:92`; `docs/P2P_SD_PLAYBACK.md:126-134` | 2026-09-15 | — | A | Do not present file existence as content verification. |
| S5 | **At most one effective replay per P2P session.** On the same session the 2nd–6th replays returned 0 bytes each while every replay answered `result= 0;`. **A fresh session is necessary but not sufficient:** in the same measurement run session A was fresh and its first replay returned 0 bytes, while fresh sessions B and C returned 410,710 and 411,710 bytes. | `docs/P2P_SD_PLAYBACK.md:286-309`; `docs/PROJECT_STATUS.md:78` | measured 2026-09-19 on the phone | App-driven, one replay per run, channel-4 byte counts scored | A | **Forbidden:** "the first replay of a new session always succeeds", "reconnecting succeeds immediately", "one retry is guaranteed to work". The first edition of films ① and ④ said all three; all are corrected. |
| S6 | After a replay the camera stops acknowledging command writes for about 50 s, and **reconnecting does not reset that window**: a replay sent 1 s after a fresh session came back empty three times in a row, and one four minutes into a bad run could not even be acknowledged. | `docs/P2P_SD_PLAYBACK.md:111-118` and `:310-318` | measured 2026-09-15, reconfirmed 09-19 | Measured recovery to a working reconnect ≈ 51 s; the app waits `RECOVERY_MS` (45 s), reopens, and asks once more | A | **Forbidden:** presenting a reconnect as clearing the recovery window, or the retry as instant. |
| S7 | Roughly one replay attempt in three returns zero packets on every channel, for either recording kind. It is retryable, not evidence that a file is unplayable. | `docs/P2P_SD_PLAYBACK.md:211-217` | measured 2026-09-15 | Same file succeeds and fails on different attempts | A | Do not quote this as a failure rate of the *feature*; it is a per-attempt rate. |
| S8 | `offset` is accepted and ignored: `offset=0` and `offset=150` returned byte-identical JPEGs (sha256 `e140e690…`) from the same segment. | `docs/P2P_SD_PLAYBACK.md:95-109`; `docs/SD_CARD_RECOVERY_FEASIBILITY.md:56-60` | measured 2026-09-15 | Same file, two offsets, first decoded frame compared | A | Do not describe seeking into a segment as possible on this firmware. |
| S9 | The listing must be walked page by page. Reading only page 0 returns exactly 200 entries and looks completely healthy. | `docs/P2P_SD_PLAYBACK.md:186-192`; `PROJECT_STATUS.md:77` | 2026-09-15 / 09-19 | `get_record_file.cgi` paged form only; the non-paged forms are accepted and ignored | A | Do not present a single page as the card's contents. |
| S10 | Camera-side card totals move as the camera records. 2026-09-15: `RecordCount=10312`, 52 pages. 2026-09-19 from the phone: `RecordCount=10396`, 52 pages, 48 distinct days, 2026-08-03 → 2026-09-19, 16 recordings that day. 2026-09-25 batch read: 10,557 recordings parsed, 10,249 `_100` + 308 `_010`. | `docs/P2P_SD_PLAYBACK.md:166-205`, `:253-267`; `docs/SD_CARD_RECOVERY_FEASIBILITY.md:18-50` | 2026-09-15 / 09-19 / 09-25 | Three separate reads; the card kept recording between them | A | **Never** quote a card total as "the number of files on the card" without its date. Never treat an older count as current. |
| S11 | Two recording kinds exist, told apart by filename suffix: `_100` = continuous 5-minute segments, `_010` = short event clips of a few seconds. | `docs/P2P_SD_PLAYBACK.md:194-209`; `docs/SD_CARD_RECOVERY_FEASIBILITY.md:39-47` | 2026-09-15 / 09-25 | Filename suffix; both kinds replay with the same command | A | Do not merge the two into one "recording" concept when the distinction matters. |
| S12 | The camera stopped continuous recording on 2026-09-08 at 22:51 and has written event clips only since. The `_100` continuous segments span 2026-08-03 21:44 → 2026-09-08 22:51 (10,249 of them as of 2026-09-25). | `docs/P2P_SD_PLAYBACK.md:200-205`; `docs/SD_CARD_RECOVERY_FEASIBILITY.md:39-50` | 2026-09-15 / 09-25 | Card listing | A | **Forbidden:** describing five-minute continuous recording in the present tense, or without its end date. Do not present event clips as covering everything after that date with a person in frame (see S13). |
| S13 | An event clip can contain nobody. A 151-frame, 10.3 s clip from 2026-09-24 had **0 faces in all 151 frames**, and the corridor it shows matches the empty frame the Pi captured for the same event. | `docs/SD_CARD_RECOVERY_FEASIBILITY.md:267-279` | 2026-09-24/25 | Full-frame face detection over every frame of one clip | A | Do not present a `_010` clip as "the moment someone was there". Clips are written after the event. |
| S14 | The replay stream interleaves audio records with the same 32-byte header but no Annex-B payload. Feeding them to the video decoder produced a green picture: correct luma, no chroma. | `docs/P2P_SD_PLAYBACK.md:349-399`; `PROJECT_STATUS.md:36-43` | 2026-09-19 | Phone, replaying `20260919072244_010.mp4` | A | Do not describe the green frame as a missing key frame; the record it had decoded was complete. |
| S15 | After the fix the same clip renders in full colour with its burned-in timestamp, `rendered frame #150`. | `docs/P2P_SD_PLAYBACK.md:376-378`; `PROJECT_STATUS.md:39-43` | 2026-09-19 | Same clip, same phone | A | Do not generalise to "all playback problems fixed". |
| S16 | A one-byte codec sniff could misread HEVC as AVC, rebuild the decoder one frame later, lose the reference frames, and leave a one-second clip with no second key frame — the screen then keeps the previous clip's last picture while 561,523 bytes had arrived and decoded into nothing. | `docs/P2P_SD_PLAYBACK.md:320-347` | 2026-09-19 | Replaying `20260919083356_010.mp4`; logcat shows `video/avc` then `video/hevc` one frame later | A | Do not describe this as "the file was corrupt" or "the network failed". |
| S17 | Recorded mp4 output carries both tracks: `hevc (Main) 2304×1296, 15 fps` and `aac (LC) 8000 Hz mono`; 85 video frames / 5.667 s and 52 audio frames / 6.656 s, `volumedetect` mean −16.0 dB. | `docs/P2P_SD_PLAYBACK.md:550-560` | 2026-09-20 | File pulled off the phone and probed | A | Do not claim audio was verified for every recording kind beyond the probed samples. |
| S18 | Two downloaded files probed and verified: `20260919072244_010.mp4` — 2304×1296 HEVC, 56 frames, 3.73 s, 404,793 B; `20260908185314_100.mp4` — 2304×1296 HEVC, 4,506 frames, 300.4 s, 3,653,063 B. | `docs/P2P_SD_PLAYBACK.md:461-470` | 2026-09-19/20 | Both pulled off the phone and probed | A | Do not present these as typical sizes. |
| S19 | Phone transfer throughput measured ≈ 61 kB/s (3,624,372 B in ~59 s). Pi CS2 measured ≈ 4.5 kB/s for elementary-stream replay; whole-segment download measured 109.4 kB/s, and 114–199 kB/s in a later batch. | `docs/P2P_SD_PLAYBACK.md:449-451`; `:90-93`; `docs/SD_CARD_RECOVERY_FEASIBILITY.md:87-97`, `:112-123` | 2026-09-15 → 09-25 | Different transports and different operations; not comparable as one number | A | Do not mix the 4.5 kB/s replay figure with the 109 kB/s download figure into a single "throughput". |
| S20 | Whole-segment download is possible but not the reliable norm: one early 5-minute segment came back complete (4,505 frames / 300.27 s); a later batch of 6 segments succeeded **1/6**, with failures capped at 60–130 s of content. Honest statement: complete retrieval is possible but not the normal case. | `docs/SD_CARD_RECOVERY_FEASIBILITY.md:83-159` | 2026-09-25 | 900 s budget, single connection per segment | A | Do not quote 1/6 as a fixed failure rate; the document says the difference is not determinable from the logs. |
| S21 | Splicing two fetches of the same segment does not extend coverage: 2 connections produced 4,159 frames of which only 104 were distinct (each picture repeated ~40×). | `docs/SD_CARD_RECOVERY_FEASIBILITY.md:218-231` | 2026-09-25 | Two connections to the same 5-minute segment, concatenated | A | Do not describe retrying as a way to "get more" of a segment. |
| S22 | Completeness must be judged by decoded **time span**, not byte count. Two truncated files (108 s and 166 s) passed a "≥240 s" byte-based check; the HEVC stream returns `nb_frames=N/A`, and positional parsing swaps the two values. | `docs/SD_CARD_RECOVERY_FEASIBILITY.md:99-110` | 2026-09-25 | ffprobe on the fetched files | A | Do not present growing file size as progress toward completeness. |

## 2. Root on the owned camera (video ①, ③) — **presentation-restricted**

| # | Claim (usable wording) | Source | Date | Conditions | Grade | Forbidden over-reach |
| --- | --- | --- | --- | --- | --- | --- |
| R1 | Root was obtained on the **tested, owned** camera, with no flashing of any partition, no disassembly and no AP mode. The change lives only in RAM. | `docs/CGI_DOCMD_ROOT_RCE.md:3-8`, `:285-295`; `README.md:7` | 2026-09-25 | Owned BMW1 unit, firmware 48.101.170.15 | A | Do not imply this works on other models or firmware, or for someone without the camera's own P2P credential. |
| R2 | What made it possible is a vendor debug interface in the CGI dispatch table that hands a caller-supplied parameter to a shell. **This is a debug backdoor left by the vendor, not a memory-corruption exploit.** | `docs/CGI_DOCMD_ROOT_RCE.md:40-41`, `:162-188` | 2026-09-25 | Static analysis of `encoder` plus on-device confirmation | A (device) / C (mechanism) | **Never** show the parameter name, the CGI path, the dispatch numbers, the shell invocation or the run book. Video wording stops at "a vendor debug interface that executes a caller-supplied command as a privileged process". |
| R3 | The command runs as `uid 0`. | `docs/CGI_DOCMD_ROOT_RCE.md:21`, `:68-80` | 2026-09-25 | On the owned camera | A | Do not show the output line, the account name or the hash. |
| R4 | Read plus execute is full control; a second primitive reads arbitrary absolute paths on the device. | `docs/CGI_DOCMD_ROOT_RCE.md:51-52` | 2026-09-25 | On the owned camera | A | Do not demonstrate the read path or name the parameter. |
| R5 | A necessary precondition is the camera's P2P credential, and the cloud API hands that credential back in clear text to any holder of an account token. Root therefore adds to an already-existing severity rather than starting from zero. | `docs/CGI_DOCMD_ROOT_RCE.md:203-214`; `docs/SECURITY_ANALYSIS.md:23-28` | 2026-09-08 / 09-25 | One cloud account, one camera | C (static) + A (the credential is what our own client uses, `SECURITY_ANALYSIS.md:23-28`) | Do not present a full attack chain, ordering, or prerequisites as a recipe. |
| R6 | The file reads that were actually demonstrated in this round amount to a 32-byte file in `/tmp`. A claim in an earlier draft that a specific library had been pulled back has **no artefact in the repository** and was corrected. | `docs/CGI_DOCMD_ROOT_RCE.md:54-58` | 2026-09-25 | Repository audit | A | Do not repeat the withdrawn claim. |
| R7 | The SD card is in fact mounted (`/dev/mmcblk0p1 → /mnt/sda0`, vfat rw); the `sdtotal=0` / `record_sd_status=0` fields are a reporting-layer defect, not a missing card. | `docs/CGI_DOCMD_ROOT_RCE.md:317-320`, `:352-363`; `PI_OPERATIONS.md` (audit row, `DOCUMENTATION_AUDIT_2026-09-25.md:137`) | 2026-09-25 | `mounts` read from the device's own shell | A | Do not say "the camera cannot see its SD card". |

## 3. Face recognition: enrolment, measurement, and what is still open (video ①, ②, ③)

| # | Claim (usable wording) | Source | Date | Conditions | Grade | Forbidden over-reach |
| --- | --- | --- | --- | --- | --- | --- |
| F1 | The old watchlist was built from social-media screenshots and selfies, not from door images. Measured similarity **within one person's own templates was 0.221 median** (min −0.106), while the highest **cross-person** similarity was 0.450 — the list had lost its separability. | `docs/ENROLLMENT_RUNBOOK.md:160-163`; `docs/SD_CARD_RECOVERY_FEASIBILITY.md:9-11`; purge record referenced at `SD_CARD_RECOVERY_FEASIBILITY.md:9-11` | 2026-09-25 | 4 people, 30 templates; per-person medians 0.221 / 0.409 / 0.419 and one further person | A | Do not attribute the failure to the recogniser's accuracy. The templates were the problem. |
| F2 | 13 real events that did contain a usable face were **all** judged as strangers. | `docs/ENROLLMENT_RUNBOOK.md:3-5` | 2026-09-25 | Events from the live watcher with the old watchlist loaded | A | Do not present 13 as a rate, a FAR, or a general accuracy figure. It is a count of events under one broken watchlist. |
| F3 | Initial field observation: household members and non-enrolled passersby were all treated as strangers under the old watchlist. | Local work log (2026-09-25 09:28 Taipei) | 2026-09-25 | Live system, old watchlist | A (self-report) | Do not present it as a measurement. It is the observation that started the investigation. **Do not use non-enrolled passersby as evidence about false-match rates:** the old watchlist contained only enrolled household members (`ENROLLMENT_RUNBOOK.md:3-5`), so a stranger verdict for non-enrolled passersby is expected and says nothing about errors. Film ②'s first edition merged the two into one "everything was wrong" narrative; corrected. |
| F4 | Cloud event photos are 640×360, and the median detected face width is **43 px** — below the 48 px enrolment gate, so half the photos cannot even build a template. 342 photos had a face ≥48 px; 111 had ≥80 px; 87 passed all four gates. | `docs/SD_CARD_RECOVERY_FEASIBILITY.md:283-298`; `docs/PROJECT_STATUS.md:86-88` | 2026-09-25 (corpus 2026-08-14 → 09-13, 1,505 photos) | 1,505 cloud event snapshots, all run through detection | A | Do not call the cloud photo low-resolution a "camera defect"; it is the cover JPEG size. Do not present 43 px as a recognition accuracy. |
| F5 | The cloud event photo is the same `cover` JPEG everywhere: the list thumbnail, the full view and the saved file. Opening it produces no more detail and there is no upscaled re-encode. | `docs/PROJECT_STATUS.md:86-88`; `CLOUD_PHOTO_UI.md` (row in `PROJECT_STATUS.md:72`) | 2026-09-05/25 | Measured 640×360, 10,864 bytes | A | Do not imply a high-resolution version is available on this account. |
| F6 | On this account cloud storage is **not** provisioned: `basicInfo` returns `isOpen:false` (`没开通云存储`), so `/UCS/video/*` is never called and the local `/push/fileid` also returns empty. **The cloud therefore holds event photos only; SD-card recordings are never uploaded.** | `docs/PROJECT_STATUS.md:84`; `research/cloud-ucs/evidence/cloud_service_api.json` | 2026-09-13 | This account only | A | **Forbidden:** saying the memory-card recordings are uploaded to the cloud, or that a cloud video service is available. Film ② said the former in its first edition. Do not generalise to other accounts or to the vendor's product in general. |
| F7 | The SD path **can** produce a high-quality face: one sample measured **269 px wide, sharpness 878, yaw 0.17**, roughly 6× the cloud photo — and it was unmasked. | `docs/SD_CARD_RECOVERY_FEASIBILITY.md:161-184` | 2026-09-25 | Segment `2026-09-06 12:05`; crop id `20260906_120548_00405_0` | A | **This is the single most dangerous row in the file.** "We can obtain one good face" is **not** "the historical material successfully reinforced the watchlist". |
| F8 | But the same sampling found almost nobody unmasked: about 2,250 frames sampled, about 1,100 faces detected, **about 2 unmasked**. Three of four examined segments had the person masked throughout. | `docs/SD_CARD_RECOVERY_FEASIBILITY.md:161-184` | 2026-09-25 | stride 8 on 4 complete segments | A | Do not present the SD path as a batch enrolment source. |
| F9 | A mask rule based on lower-face saturation was tried and **rejected**: dark masks in shadow also score low. 31 candidates by that rule were all masked when inspected by eye. | `docs/SD_CARD_RECOVERY_FEASIBILITY.md:182-184` | 2026-09-25 | Same corpus | A | Do not describe automatic mask detection as working. |
| F10 | Detector false positives cannot be removed by a geometry rule. Requiring the box inside the frame removed 1 of 94 known false positives while killing 3 of 13 labelled real faces; requiring all five landmarks inside removed 1 of 94 while killing 1 of 35. Only the detection score separates them (false 0.50–0.77 median 0.62; real 0.65–0.91 median 0.85), so the code **flags rather than rejects**. | `docs/SD_CARD_RECOVERY_FEASIBILITY.md:186-208` | 2026-09-25 | 94 known false positives, 13/35 labelled faces | A | Do not claim the pipeline "filters out" false detections. It records them. |
| F11 | The finished recommendation is on-site enrolment at the door, because it is the only path that is **identically distributed** with recognition time. One person, about one minute, capturing the main stream at 2304×1296 and keeping the best 8 frames that pass the quality gate. | `docs/ENROLLMENT_RUNBOOK.md:310-323`, `:1-28` | 2026-09-25 | Proposed operating procedure | B (procedure) | Do not present it as executed. It is a run book. |
| F12 | **The improved recognition rate for real people has not been measured.** The guided live protocol exists (`protocol`, 8 stations, per-sample genuine and impostor scores) but has not been run; the run book says verification "must not be skipped" and the measurement doc lists the live test as pending. | `docs/ENROLLMENT_RUNBOOK.md:274-291`; `docs/RECOGNITION_MEASUREMENT.md:16`, `:103-135` | 2026-09-25 / 09-12 | Tool built, no run recorded | E | **Never** state or imply an improved recognition rate, an accuracy percentage, or "it now recognises us". This is the most likely accidental fabrication in the whole set. |
| F13 | The watchlist currently has an important prerequisite: the second person must separately consent to having a biometric template created. Consent to be photographed is not consent to be templated. | `docs/RECOGNITION_MEASUREMENT.md:185-194`; `docs/ENROLLMENT_RUNBOOK.md:147-150` | 2026-09-12 / 09-25 | Project policy | B | Do not blur the two consents together. |
| F14 | The camera serves one P2P client at a time. Measured: with the Pi watcher running, the phone could not write a single command and could not list the card; stopping the watcher made the phone list instantly. A refusal can also outlast the session that caused it — after a burst of phone work every connect answered `state=8` for the next fifty minutes while the Pi worked normally. | `docs/P2P_SD_PLAYBACK.md:484-506`; `docs/ENROLLMENT_RUNBOOK.md:39-48` | 2026-09-20 / 09-25 | Phone and Pi contending for one camera | A | Do not present "the other client is holding it" as the only cause; the document says there is no evidence for that. |

## 4. Recognition measurement: what the distance sweep does and does not say (video ①, ③, ④)

| # | Claim (usable wording) | Source | Date | Conditions | Grade | Forbidden over-reach |
| --- | --- | --- | --- | --- | --- | --- |
| M1 | The distance sweep is a **controlled synthetic experiment**: a real face crop is composited into a real corridor background captured by this camera at 2304×1296, scaled to the pixel width a given distance would produce, then run through the whole pipeline. | `docs/RECOGNITION_MEASUREMENT.md:26-38` | 2026-09-12 | Tool `tools/okam-watch/scale-sweep` | D | Do not call it a field test. |
| M2 | Result: hits at 0.5 / 1.0 / 1.5 / 2.0 / 2.5 / 3.0 / 4.0 m with genuine similarity 0.941–0.970 and impostor 0.061–0.127; the gap 0.843–0.893 sits around the 0.55 threshold. 5.0 m was rejected at 42 px by the quality gate, not by the matcher. | `docs/RECOGNITION_MEASUREMENT.md:41-50` | 2026-09-12 | Synthetic scaling; one reference face | D | Do not quote these as real-world accuracy at those distances. |
| M3 | Similarity barely decays with size across the sweep (0.94–0.97 flat). The document states this is **partly an artefact of the method** — the synthetic faces are scaled from one source image, so the embeddings are similar by construction. | `docs/RECOGNITION_MEASUREMENT.md:58-60` | 2026-09-12 | Same | D | Do not present the flat curve as evidence that distance does not matter. |
| M4 | What actually stops the 5 m case is the quality gate constant `min_face_px = 48`, a single configurable number — not the matcher. | `docs/RECOGNITION_MEASUREMENT.md:54-56`; verified `tools/okam-watch/lib/config.py:64`, `config.example.json:40` | 2026-09-12 | Re-verified in source 2026-09-26 | A (constant) / D (implication) | Do not say "the system cannot recognise beyond 4 m" as a physical fact. |
| M5 | The sweep deliberately varies **one** variable. Its synthetic faces are sharp (no motion blur), frontal (yaw ≈ 0.05), lit by the same source, and scaled from one pixel origin. | `docs/RECOGNITION_MEASUREMENT.md:66-76` | 2026-09-12 | Same | D | — |
| M6 | The document's own instruction on how to use the table: it is an **elimination test**. Failing here means failing in the field; passing here means the field is still unverified. | `docs/RECOGNITION_MEASUREMENT.md:75-76` | 2026-09-12 | Same | D | Do not cite the sweep as a positive result. |
| M7 | A method error produced a plausible wrong curve: the first version scaled by the crop image's width instead of the reference face's measured width, so every detected face came out at one third of the intended size and the whole sweep failed, looking like "the pipeline is bad". | `docs/RECOGNITION_MEASUREMENT.md:78-85` | 2026-09-12 | Same | A | This is a **teaching asset** for video ④ — the wrong method produced a reasonable-looking wrong answer. |
| M8 | The live protocol exists and has not been run. With only one person on the list there is no impostor score and the FAR column is empty; a second person must consent to templating. | `docs/RECOGNITION_MEASUREMENT.md:103-135`, `:185-194` | 2026-09-12 | Tool `protocol`, `--dry-run` works without touching the camera | B | Do not present the protocol's existence as a result. |
| M9 | The camera can be "tired". Measured: 4/4 session attempts failed after continuous use; the successful pattern was wake → wait 25 s → connect; `lib/session.py` enforces a 45 s minimum interval. `responsive_servers=2` from the wake service distinguishes "resting" from "out of battery". | `docs/RECOGNITION_MEASUREMENT.md:137-183`; `docs/ENROLLMENT_RUNBOOK.md:33-48` | 2026-09-12/25 | Measured on the owned camera | A | Do not read a failed connect as a hardware fault. |
| M10 | Six real defects were found only by actually running the measurement, including two whose symptom ("no credentials") pointed at the wrong cause — the real problem was path resolution while the credential file was fine. | `docs/RECOGNITION_MEASUREMENT.md:224-238` | 2026-09-12 | Same | A | Good teaching asset for video ④. |

## 5. Event-clip recheck (video ①, ③)

| # | Claim (usable wording) | Source | Date | Conditions | Grade | Forbidden over-reach |
| --- | --- | --- | --- | --- | --- | --- |
| E1 | Event-clip recheck is **built and tested but has never been run against the real camera**: the queue and migration, the watcher's insert-only hook, the worker, the systemd unit and the observation report all exist, with 136 checks passing. | `docs/EVENT_CLIP_INTEGRATION.md:3-11`; `docs/PROJECT_STATUS.md:79` | 2026-09-15/16 | `tools/okam-watch/tests/test_clip_recheck.py` | B | **Never** state or imply that recognition improved. "Implemented" is not "proven" — the document says so in its first paragraph. |
| E2 | The assumption the whole feature rests on — that our watcher's trigger and the camera's motion threshold pick the same moment — is **unmeasured**. That is why the default mode is `observe` and the rewrite path stays dark. | `docs/EVENT_CLIP_INTEGRATION.md:27-37`, `:145-152` | 2026-09-15 | Design decision | B | Do not describe observe mode as a safety feature that is on; it is a deliberate refusal to act on an unproven assumption. |
| E3 | In observe mode the worker performs steps 1–4 but writes only its own queue row: it does not touch the event, does not notify, and logs that it did not. | `docs/EVENT_CLIP_INTEGRATION.md:145-152` | 2026-09-15 | — | B | — |
| E4 | A replay blinds live monitoring, and the announced blind window is sized for the **worst case**: 120 + 3×(18+50) + 50 + 90 + 60 = **524 s ≈ 8.7 minutes**, which is 87 % of the 600 s minimum interval. | `docs/EVENT_CLIP_INTEGRATION.md:200-265`; `docs/PROJECT_STATUS.md:132` | 2026-09-15/16 | Defaults | B (arithmetic) | Do not present 524 s as a typical outage; it is a deliberately over-stated window. Do not present the 87 % as healthy monitoring. |
| E5 | An earlier version of that document said 78 s — an underestimate by seven times, in the number that decides whether the coordination works. The audit caught it. | Human message 2026-09-16 06:57 ("瞎窗實際是 524 秒，文件寫 78 秒（低估 7 倍）"); `DOCUMENTATION_AUDIT_2026-09-25.md` | 2026-09-16 | — | A | Excellent teaching asset for video ④: the number was wrong, the design was fine, and only arithmetic on the real constants caught it. |
| E6 | A miss is not one outcome: `camera_unreachable`, `no_clip`, `no_media` and `no_frames` are recorded separately, and `camera_unreachable` is deliberately kept apart from `no_clip` so a camera that was simply unreachable cannot be made to look like a camera that never writes clips. | `docs/EVENT_CLIP_INTEGRATION.md:122-143` | 2026-09-15 | — | B | — |

## 6. Constants re-verified in the source tree on 2026-09-26

Independent of the documents, these were read out of the code for this video set.

**Redaction placeholder.** Where a value would otherwise appear on screen, the
films use `‹redacted›`. It is deliberately shaped nothing like an identifier, and
`qa_facts.py` fails any film whose published text contains either the real shape
or this token followed by anything identifier-like.

| Constant | Value | File:line |
| --- | --- | --- |
| SD replay channel | `4` | `android-project/app/src/main/java/com/okampro/replace/media/VideoFrame.kt:58` |
| Replay class byte, audio | `0x09` | `…/media/VideoFrame.kt:90` |
| Replay class byte, video | `0x10` | `…/media/VideoFrame.kt:93` |
| AAC AudioSpecificConfig | `0x15 0x88` (AAC-LC, 8 kHz, mono) | `…/media/SdAudio.kt:64` |
| Replay retry recovery | `45_000` ms | `…/sdcard/SdReplayRetry.kt:74` |
| Listing timeout | `20_000` ms | `…/sdcard/SdMediaRepository.kt:81` |
| Max listing pages | `200` | `…/sdcard/SdPaging.kt:51` |
| Download budget, duration rule | 3.0 s wall per video second, floor 12 s | `…/sdcard/SdClipDownloader.kt:82`, `:85` |
| Download budget, size rule | 8,000 B/s | `…/sdcard/SdClipDownloader.kt:162` |
| Enrolment face gate | `min_face_px = 48` | `tools/okam-watch/lib/config.py:64`, `config.example.json:40` |
| Match threshold | `0.55` | `tools/okam-watch/lib/config.py:78`, `config.example.json:69` |

**Documented conflicts found while building this matrix.** Kept per instruction
("judge by the newer measured evidence, and record the conflict"):

| Conflict | Older statement | Newer evidence used | Resolution |
| --- | --- | --- | --- |
| SD replay unverified | Early 2026-09-08 summary note (omitted from public repo) — "SD 不算成功 … 仍需獨立驗證" | Pi 2026-09-15, Android 2026-09-19/20 (`P2P_SD_PLAYBACK.md:3-7`, `:245-252`) | Historical note only. **Nothing in the videos may cite it as current.** |
| Card total | `P2P_SD_PLAYBACK.md:176` — `RecordCount=10312` | Same file `:179-184` and `:253-267` — 10,396 on 09-19; `SD_CARD_RECOVERY_FEASIBILITY.md:39-47` — 10,557 parsed on 09-25 | Always attach the date; never present one figure as current. |
| Downloaded mp4 had no audio | `P2P_SD_PLAYBACK.md:471-478` | Same file §8.7 `:508-560` (2026-09-20) | The video-only mp4 is history. Current: two tracks. |
| Blind window | Earlier draft 78 s | 524 s (`EVENT_CLIP_INTEGRATION.md:200-232`) | Use 524 s. |
| SD protocol description | `HOW_IT_WAS_BUILT.md` §4 | Overturned by `P2P_SD_PLAYBACK.md`; the audit added a correction box (`DOCUMENTATION_AUDIT_2026-09-25.md:129`) | Do not describe `GetType=date` or `playback.cgi` as the working path. |
| Pi main-stream support | `README.md:84` (pre-audit) said amd64 unavailable | Audit row `DOCUMENTATION_AUDIT_2026-09-25.md:76` — pure-Python path works on amd64 and Pi 4 | Corrected in the tree; the videos use the corrected statement. |

## 7. Claims that are **not allowed** in any of the eight videos

1. That the improved recognition rate has been measured, or any percentage for it. (F12)
2. That the historical SD route successfully reinforced the watchlist. (F7, F8)
3. That event-clip recheck improved recognition results. (E1)
4. That the distance sweep is a real-world accuracy curve. (M1, M6)
5. That the cloud photo resolution is a camera defect, or that a higher-resolution event photo exists on this account. (F4, F5, F6)
6. That all camera models, firmware versions, or users without the camera's own credential can reach root. (R1, R2)
7. Any operable detail of the privileged path: CGI name, parameter name, dispatch numbers, shell invocation, credential values, device address, or the run book. (R2, R3, R4)
8. That `result=0`, received frames, or a produced MP4 prove historical playback. (S3, S4)
9. That the SD card appears unmounted or that `sdtotal=0` means no card. (R7)
10. That the camera's failures constitute a general statement about consumer cameras. Scope is one owned unit. (§0 scope sentence; `SECURITY_ANALYSIS.md:4-8`)
11. Any real name, account, UID, host address, IP, serial, password, token, or notification content. (Project-wide rule, `README.md:108-114`; `DOCUMENTATION_AUDIT_2026-09-25.md:28-34`)
12. Any original prompt, dialogue, timeline or personal-contribution claim that is not in the collaboration record (§8).

## 8. The collaboration record — what can and cannot be said about the human/AI split

The four videos say that a human set the questions, judged the evidence and
accepted the result, while AI helped search hypotheses, analyse, implement and
test. That sentence is only allowed because of the artefacts below.

**What is verifiable.**

| Artefact | What it establishes |
| --- | --- |
| `docs/video-production/DEEPSEEK_HARNESS_PROMPT.md`, delivered by the user on 2026-09-26 23:38 Taipei. **The document was drafted by the assistant and then delivered by the user as their instruction.** | It is the authorised brief for this production: the topic set, the audience split, the length targets, the no-face-on-camera rule, the privacy rules, the deliverables and the four never-claim narrative boundaries are what the user chose to send. It is **not** the user's own prose, and the first edition of this matrix wrongly called it "the user's own instruction text … preserved verbatim". The distinction matters: a document the assistant wrote cannot be cited as independent evidence of what the user wanted, only as the instruction that was actually issued. |
| The user's own messages in the retained sessions (see below), quoted only as short, non-identifying fragments. | The direction of each investigation: what the human asked for, what the human chose when offered a choice, and what the human rejected. |
| The repository itself: 7 commits, all dated 2026-09-25, all authored by the user's machine; working tree carries the uncommitted work. | The code, tools, tests and documents exist and are inspectable. |

**The user's decisions that the videos may cite** (each is a direct quote from a
retained session log; only the safe fragments are used on screen):

| Date (Taipei) | Record | Decision (short, safe fragment) |
| --- | --- | --- |
| 2026-09-25 09:28 | work log (2026-09-25) | Asked why the Pi treats enrolled household members and passersby as strangers and asked for a feasibility study; offered to annotate cloud photos. |
| 2026-09-25 09:54 | same | **Chose to clear the watchlist** ("直接清空名單，理由是照片不符合當前需求") and asked for a feasibility study of using annotated cloud-photo timestamps to find the matching high-definition frames on the camera's SD card. |
| 2026-09-25 11:36 | same | Chose the narrower candidate set — only crops with a face ≥75 px that passed the gate. |
| 2026-09-25 20:44 | same | Asked for the on-site enrolment path to actually be run and written up as an operating procedure before live participation is scheduled. |
| 2026-09-26 23:38 | work log (2026-09-26) | Delivered the video brief and its four narrative boundaries. |

Additionally, on 2026-09-16 06:57 (work log 2026-09-16) the researcher directed
the correction of a wrong design number in the clip-recheck document.

**What is NOT available, and therefore must be stated as such.**

- **There is no retained transcript of the original working conversations in
  natural-language form suitable for quotation.** The retained artefacts are
  session *logs* (machine records of turns, tool calls and results), not a
  conversation the project can quote at length. The brief already anticipates
  this: *"若找不到原始對話就明示為事後整理"*.
- Therefore every video that speaks about the collaboration says, in the
  narration and on screen, that the account is **a post-hoc reconstruction from
  session logs and repository artefacts**, not a recording of the original
  dialogue, and that no prompt text is reproduced.
- **No timeline is invented.** The only dates used are the dates in the table
  above and the measurement dates in §1–§5. No "we first tried X, then Y on the
  same afternoon" is said unless the artefact carries a date.
- **No personal-contribution percentage is stated.** The videos say which
  decisions are the human's (from the table above), which artefacts are the
  project's, and that the production of these eight videos — script, diagrams,
  narration, subtitles, rendering — was carried out by the AI under the user's
  brief. Nothing else is claimed.

**Authorship of the brief: corrected 2026-09-27.** The four `scenes/*.json` files
and every document in this directory were produced by the assistant under that
brief. Where a film says "decided by me" it cites a dated user message from the
table above, never the brief's own wording, and no film claims the brief was
written by the user.

**Verdict on the wording "the user proposed the enrolment-mismatch hypothesis".**
The brief uses this phrase. What the artefacts establish is narrower: the user
cleared the list because "the photos do not meet the current requirement", and
asked for the SD-card recovery route to be studied. The *measured* form of the
hypothesis — old templates come from social-media screenshots and selfies, the
door images are a different distribution, and the cloud photo's median face width
(43 px) is below the enrolment gate (48 px) — is the analysis's output
(`SD_CARD_RECOVERY_FEASIBILITY.md:9-11`, `:283-298`). **The videos therefore
attribute the direction of the investigation to the user and the measurement to
the work, and never put the measured numbers in the user's mouth.**

**Session-log handling rule.** The retained session logs contain real device
serials, host addresses, account names and secrets in the middle of long
messages. They are **not** to be committed, copied into `docs/video-production/`,
screenshotted, or quoted beyond the short fragments in the table above. Only the
date, the session identifier and the safe fragment may appear anywhere in this
production.
