# Documentation Index (`docs/`)

Most deep-dive technical documents in `docs/` are authored in **Traditional Chinese** and follow a strict four-tier evidence scale (**L3** hardware-verified, **L2** statically reproducible, **L1** inferred/partial, **L0** not executed). See [AGENT_HANDOFF.md](AGENT_HANDOFF.md) §3 for definitions.

---

## 1. Entry & Status

| Document | Scope |
|---|---|
| [AGENT_HANDOFF.md](AGENT_HANDOFF.md) | Master target matrix (T1–T8), exact file hashes, verified boundaries, and evidence levels |
| [PROJECT_STATUS.md](PROJECT_STATUS.md) | Feature verification status across Android app, P2P, Cloud, and SD playback |
| [FILE_INDEX.md](FILE_INDEX.md) | Historical repository layout and secret-scrub reference |
| [SECRET_SCRUB_LOG.md](SECRET_SCRUB_LOG.md) | Auditable record of credential/PII removal methodology |
| [DOCUMENTATION_AUDIT_2026-09-25.md](DOCUMENTATION_AUDIT_2026-09-25.md) | Accuracy and legal-citation verification audit |
| [DOCUMENTATION_REVIEW.md](DOCUMENTATION_REVIEW.md) | Documentation editorial review notes |

## 2. Protocol, App, Cloud & Security Research

| Document | Scope |
|---|---|
| [PROTOCOL.md](PROTOCOL.md) | Eye4 cloud HTTP API, wake flow, and CS2/PPPP UDP 32100 wire protocol |
| [JNI_BINDINGS.md](JNI_BINDINGS.md) | 18 native JNI bindings of `com.vstarcam.JNIApi` and v3.0.35 → v3.0.36 binary diff |
| [CGI_REFERENCE.md](CGI_REFERENCE.md) | 300+ extracted CGI command strings and live camera experiments |
| [SECURITY_ANALYSIS.md](SECURITY_ANALYSIS.md) | App, P2P obfuscation, and Eye4 cloud security findings |
| [CGI_DOCMD_ROOT_RCE.md](CGI_DOCMD_ROOT_RCE.md) | Vendor `trans_cmd_string.cgi?cmd=4000&docmd=` uid 0 command execution (L3 verified, no flashing) |
| [P2P_SD_PLAYBACK.md](P2P_SD_PLAYBACK.md) | Channel 4 SD historical playback protocol and `download=1` trap |
| [CLOUD_PHOTO_DOWNLOAD.md](CLOUD_PHOTO_DOWNLOAD.md) | Eye4 event cover retrieval and 30-day OSS signed URL behavior |
| [CLOUD_VIDEO_UCS_RESEARCH.md](CLOUD_VIDEO_UCS_RESEARCH.md) | Cloud video subscription (`/UCS/video/*`) and OSS region findings |
| [ADB_ANDROID_OKAMPRO_REPORT_2026-08-29.md](ADB_ANDROID_OKAMPRO_REPORT_2026-08-29.md) | Baseline analysis of official `com.okampro.oksmart` v3.0.35 |

## 3. Firmware & Hardware Analysis (Ingenic T31Z & HiSilicon Hi3861L)

| Document | Scope |
|---|---|
| [FIRMWARE_ANALYSIS.md](FIRMWARE_ANALYSIS.md) | `firmware_48.101.170.15.bin` container format, MTD partitions, T31Z / GC2063 hardware |
| [FIRMWARE_UPDATE.md](FIRMWARE_UPDATE.md) | OTA upgrade paths and `upgrade.sh` / `flashcp` behavior |
| [FIRMWARE_CODE_EXEC_RESEARCH.md](FIRMWARE_CODE_EXEC_RESEARCH.md) | Unsigned firmware assessment and bricking/recovery analysis |
| [TAG_USR0_AND_MODEL_PATHS.md](TAG_USR0_AND_MODEL_PATHS.md) | `tag_usr0_mtd.ko` (`/proc/taguser/usr0`), PersonDet model paths, and upgrade verification |
| [HI3861L_WIFI.md](HI3861L_WIFI.md) | `type=99` Hi3861L RISC-V firmware container, OTA dispatch, and 61 host commands |
| [HI3861L_STATIC_MAP.md](HI3861L_STATIC_MAP.md) | RISC-V startup, load base (`0x40d3c0`), command indices, and TX/RX chains |
| [HI3861L_PROTOCOL.md](HI3861L_PROTOCOL.md) | Netlink framing, 62-entry MCU descriptor table, and index 38 mismatch |
| [HI3861L_KERNEL_BRIDGE.md](HI3861L_KERNEL_BRIDGE.md) | `hichannel.ko` netlink 28 ↔ 64-byte HCC ↔ SDIO bridge |
| [HI3861L_MCU_MEMMAP.md](HI3861L_MCU_MEMMAP.md) | MCU startup runtime memory map (`gp`/`sp`/`mtvec`/BSS/copy loops) |
| [HI3861L_DISPATCHER.md](HI3861L_DISPATCHER.md) | MCU command dispatcher (`0x41c93e`) and descriptor table layout |
| [HI3861L_RESPONSE_EVIDENCE.md](HI3861L_RESPONSE_EVIDENCE.md) | Response framing and buffer layout evidence |
| [HI3861L_SEND_OBJECT.md](HI3861L_SEND_OBJECT.md) | TX send object structure, headroom, and pending list append |
| [HI3861L_PENDING_CONSUMER.md](HI3861L_PENDING_CONSUMER.md) | Pending queue consumer task and submit handoff |
| [HI3861L_SUBMIT_COMPLETION.md](HI3861L_SUBMIT_COMPLETION.md) | ADMA serializer and completion pump (`0x48d5b2` / `0x48d296`) |
| [HI3861L_ROM_ABI_SOURCES.md](HI3861L_ROM_ABI_SOURCES.md) | Cross-check against OpenHarmony v3.2-Beta1 Hi3861 SDK |
| [HI3861L_SDIO_HOST_CONSUMER.md](HI3861L_SDIO_HOST_CONSUMER.md) | Host-side `hichannel.ko` SDIO ISR and `build_rx_list` analysis |
| [HI3861L_PAYLOAD_ROUNDTRIP.md](HI3861L_PAYLOAD_ROUNDTRIP.md) | End-to-end payload lifetime, SG, alias, and ownership verification |

> **Iterative Verification & AI Handoff Archive**: Files matching `HI3861L_*_ACCEPTANCE_*.md`, `HI3861L_*_PROMPT_*.md`, and `HI3861L_VALIDATION_*.md` in this directory preserve the complete step-by-step static-analysis audit trail and adversarial self-correction gates.

## 4. Replacement App (`CloudIris`), Local Hub, Watchlist & Firmware Migration

| Document | Scope |
|---|---|
| [APP_SECURITY_REVIEW.md](APP_SECURITY_REVIEW.md) | Security review of `com.okampro.replace` (R8, storage, network guards) |
| [APP_SIGNING.md](APP_SIGNING.md) | Release keystore and APK signing workflow |
| [CLOUD_PHOTO_UI.md](CLOUD_PHOTO_UI.md) | Cloud event gallery UI verification |
| [UI_REDESIGN.md](UI_REDESIGN.md) | CloudIris visual refresh notes |
| [DECODER_RECOVERY.md](DECODER_RECOVERY.md) | MediaCodec HEVC preview crash investigation and recovery |
| [BMW1_EVENT_STORAGE_FIRMWARE_PLAN.md](BMW1_EVENT_STORAGE_FIRMWARE_PLAN.md) | Architecture plan for local-first BMW1 event storage and cloud migration (S3/OneDrive/Drive/GCS) |
| [STABLE_CAMERA_DELIVERY.md](STABLE_CAMERA_DELIVERY.md) | `okam-hub` quota, single-client, and S3 resilience verification |
| [CLOUDFREE_CAMERA_PLAN.md](CLOUDFREE_CAMERA_PLAN.md) | LAN-only wake investigation and cloud-free hardware alternatives |
| [RECAMERA_BRINGUP.md](RECAMERA_BRINGUP.md) | Alternative hardware bring-up notes (reCamera 2002W Linux 7.2) |
| [FACE_WATCHLIST_FEASIBILITY.md](FACE_WATCHLIST_FEASIBILITY.md) | Pixel-threshold (45 px) feasibility and legal-compliance analysis |
| [FACE_CLUSTERING_CLOUD_PHOTOS.md](FACE_CLUSTERING_CLOUD_PHOTOS.md) | Clustering limitations on 640×360 cloud thumbnails |
| [NONFAMILY_CORPUS_FAR.md](NONFAMILY_CORPUS_FAR.md) | False-acceptance-rate evaluation corpus design |
| [SD_CARD_RECOVERY_FEASIBILITY.md](SD_CARD_RECOVERY_FEASIBILITY.md) | Why SD footage is unsuitable for watchlist enrollment |
| [ENROLLMENT_RUNBOOK.md](ENROLLMENT_RUNBOOK.md) | Controlled enrollment procedure |
| [EVENT_CLIP_INTEGRATION.md](EVENT_CLIP_INTEGRATION.md) | Event-clip re-evaluation (`observe` mode) |
| [RECOGNITION_MEASUREMENT.md](RECOGNITION_MEASUREMENT.md) | Real-world recognition benchmark protocol |
| [MIGRATION_LINUX.md](MIGRATION_LINUX.md) | Windows → Linux toolchain migration notes |
| [POWERSHELL_TO_BASH.md](POWERSHELL_TO_BASH.md) | PowerShell to bash script reference |
| [CREATIVE_IDEAS.md](CREATIVE_IDEAS.md) | Exploratory feature brainstorms |
| [video-production/BUILD.md](video-production/BUILD.md) | Reproducible video-essay generation pipeline (scripts, storyboards, captions, thumbnails) |
