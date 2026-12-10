# O-KAM Pro / BMW1 — Reverse Engineering, Security Research & Local-First Tooling

[English](README.md) · [繁體中文](README.zh-TW.md) · [Documentation Index](docs/README.md) · [Security & Scope](SECURITY.md) · [Third-Party Notices](THIRD_PARTY_NOTICES.md)

An open-source reverse-engineering study and replacement software suite for a self-owned **O-KAM Pro / BMW1** battery video doorbell (**Ingenic T31Z** MIPS Linux 3.10.14 + **HiSilicon Hi3861L** RISC-V Wi-Fi MCU, firmware `48.101.170.15`, official Android app `com.okampro.oksmart` v3.0.35).

> [!IMPORTANT]
> **Authorized Research Only — Own Hardware Only.**
> All analysis in this repository was conducted strictly on self-owned hardware and accounts. No vendor binaries, stock firmware images, third-party papers, or household media are redistributed here. Read [SECURITY.md](SECURITY.md) before using any tooling, especially `tools/okam-root` or experimental code in `firmware/`.

---

## Key Verified Findings

Every claim in this repository is tagged by a four-tier **Evidence Level** so static analysis is never confused with live hardware validation:
- **L3 (Hardware-Verified)**: Executed on real camera/phone with verified media/output content.
- **L2 (Static & Reproducible)**: Derived deterministically from bytes via checked-in scripts and hashes.
- **L1 (Inferred / Partial)**: Supported by clues, not yet closed-loop verified.
- **L0 (Not Executed)**: Designed or documented, not run on real hardware.

| Layer | Target | Highlights | Level | Deep Dive |
|---|---|---|---|---|
| **Official App & Cloud** | `com.okampro.oksmart` v3.0.35 + Eye4 APIs | Flutter (Dart AOT) + 18 JNI methods (`com.vstarcam.JNIApi`); CS2/PPPP UDP 32100 XOR+shuffle obfuscation; 300+ extracted CGI commands; plaintext P2P passwords returned by device list API; 30-day unauthenticated OSS event cover URLs. | **L3 / L2** | [PROTOCOL.md](docs/PROTOCOL.md), [JNI_BINDINGS.md](docs/JNI_BINDINGS.md), [SECURITY_ANALYSIS.md](docs/SECURITY_ANALYSIS.md) |
| **Camera Root (Zero-Flash)** | `encoder` (Ingenic T31Z) | Vendor CGI debug backdoor `trans_cmd_string.cgi?cmd=4000&command=1&docmd=<cmd>&` executes `/bin/sh -c` as **uid 0** via `vfork()`/`execlp()` — spawns passwordless `telnetd` root shell in RAM with no flash writes. `download.cgi` provides arbitrary file read over P2P channel 6. | **L3** | [CGI_DOCMD_ROOT_RCE.md](docs/CGI_DOCMD_ROOT_RCE.md), [`tools/okam-root`](tools/okam-root) |
| **SD Historical Playback** | CS2/PPPP Channel 4 | Historical playback requires `livestream.cgi?streamid=17&` followed by `streamid=4&filename=…&download=1&`. **Critical pitfall**: omitting `download=1` returns `result= 0;` and valid video frames — silently forwarding the *live* stream instead of SD recordings. | **L3** | [P2P_SD_PLAYBACK.md](docs/P2P_SD_PLAYBACK.md) |
| **Camera Firmware & Kernel** | `fw 48.101.170.15` (T31Z / GC2063) | 4-partition CRC32 OTA container (`boot`/`tag`/`kernel`/`rootfs`/`system`/`param`, 8 MiB SPI-NOR); `upgrade.sh` writes via `flashcp` with no signature check; no LAN HTTP or RTSP in station mode; `tag_usr0_mtd.ko` exposes 4 KiB reserved RAM at `/proc/taguser/usr0` (`0777`). | **L2 / L3** | [FIRMWARE_ANALYSIS.md](docs/FIRMWARE_ANALYSIS.md), [TAG_USR0_AND_MODEL_PATHS.md](docs/TAG_USR0_AND_MODEL_PATHS.md) |
| **Wi-Fi MCU (`type=99`)** | HiSilicon Hi3861L (RISC-V) | Proved `type=99` is the LZMA-packed Hi3861L MCU firmware (load base `0x40d3c0`, not encrypted `system`/`param`); mapped 61 host commands vs. 62 MCU descriptors (catching index 38 mismatch), `hichannel.ko` netlink 28 ↔ 64-byte HCC ↔ SDIO bridge, ADMA submit/completion, and OpenHarmony v3.2-Beta1 ABI cross-checks. | **L2** | [HI3861L_WIFI.md](docs/HI3861L_WIFI.md), [HI3861L_STATIC_MAP.md](docs/HI3861L_STATIC_MAP.md), [HI3861L_PAYLOAD_ROUNDTRIP.md](docs/HI3861L_PAYLOAD_ROUNDTRIP.md) |
| **Replacement Software** | CloudIris App + CLI + Hub + Watch | Kotlin Android replacement app (`com.okampro.replace`) with MediaCodec 2304×1296 HEVC live view, Cloud gallery & SD playback; Python CLI (`okam-cli`); local-first event hub (`okam-hub`) with hard disk quotas & S3 queue; face-watchlist feasibility & legal-compliance study (`okam-watch`); experimental custom firmware source (`firmware/`). | **L3 / L2 / L0** | [PROJECT_STATUS.md](docs/PROJECT_STATUS.md), [STABLE_CAMERA_DELIVERY.md](docs/STABLE_CAMERA_DELIVERY.md), [firmware/README.md](firmware/README.md) |

---

## Repository Map

| Directory | Purpose |
|---|---|
| [`android-project/`](android-project/) | **CloudIris (`com.okampro.replace`)** — Kotlin Android replacement app + CMake `read_glue` shim + 99 JVM unit tests. Proprietary `.so` blobs are excluded; use `extract-vendor-libs.sh`. |
| [`tools/okam-cli/`](tools/okam-cli/) | Python CLI for wake, status, CGI, snapshot, live stream, audio, firmware info, and download. |
| [`tools/okam-root`](tools/okam-root) | Zero-flash RAM-only root shell / command runner over P2P CGI (`exec`, `run`, `read`, `shell`). Own devices only. |
| [`tools/okam-hub/`](tools/okam-hub/) | Self-hosted LAN event ingest, 2 s MP4 ring buffer, hard disk quota enforcement, web UI, and resilient background S3 uploader. |
| [`tools/okam-watch/`](tools/okam-watch/) | Local face-watchlist monitoring & evaluation toolkit (`clipharvest`, `corpus-far`) paired with low-resolution pixel-floor and privacy-law studies. |
| [`tools/secret-scan/`](tools/secret-scan/) | Pre-commit secret & PII scanner (`okam-secret-scan.py`) with 23 self-test fixtures and explicit allowlist governance. |
| [`firmware/`](firmware/) | **Experimental** BMW1 replacement firmware source (`t31z/` C daemon, `hi3861l/` app module, OTA packer). No prebuilt images included; see [firmware/README.md](firmware/README.md). |
| [`research/`](research/) | Reproducible Python analysis scripts (Hi3861L disassembly/evidence generators, firmware helpers, original privacy/re-ID reports). Raw stock blobs & third-party PDFs excluded. |
| [`docs/`](docs/) | Full technical write-ups (Traditional Chinese), evidence trails, and video-essay production pipeline (`docs/video-production/`). See [docs/README.md](docs/README.md). |
| [`design/cloudiris/`](design/cloudiris/) | Custom SVG icons and visual identity assets for CloudIris. |
| [`hooks/`](hooks/) | Git `pre-commit` hook wiring `okam-secret-scan.py`. |

---

## Quick Start

### 1. Install the Pre-Commit Secret Guard

```bash
./hooks/install.sh
python3 tools/secret-scan/okam-secret-scan.py --self-test
python3 tools/secret-scan/okam-secret-scan.py --all
```

### 2. Build & Test the Replacement Android App (`CloudIris`)

JVM unit tests run **without** any proprietary vendor `.so` binaries:

```bash
cd android-project
OKAM_WAKE_ACCESS_KEY=test-placeholder OKAM_WAKE_SECRET_KEY=test-placeholder \
  ./gradlew testDebugUnitTest
```

To assemble an installable APK for your own device:

1. Obtain your own copy of the official `com.okampro.oksmart` v3.0.35 (versionCode 79) `arm64-v8a` APK.
2. Extract and SHA-256-verify the 4 required native libraries:
   ```bash
   cd android-project
   ./extract-vendor-libs.sh /path/to/com.okampro.oksmart-3.0.35.apk
   ```
3. Copy `secrets.properties.example` → `secrets.properties` (gitignored) and populate the vendor wake constants as documented in the template.
4. Build the APK:
   ```bash
   ./gradlew assembleDebug
   ```

See [`android-project/README.md`](android-project/README.md) and [`docs/APP_SIGNING.md`](docs/APP_SIGNING.md) for release signing details.

### 3. Run Python Tooling & Tests

Credentials are **never** stored in source files. All CLI scripts read from `OKAM_*` environment variables (or an untracked local config file via `tools/okam_creds.py`).

```bash
# okam-hub unit tests
cd tools/okam-hub
pip install -r requirements.txt pytest httpx
pytest -q -k "not test_e2e_rtsp"

# okam-watch unit tests (requires numpy, opencv-python-headless)
cd ../okam-watch
for f in tests/test_*.py; do python3 "$f"; done
```

---

## Excluded Materials & Reproducibility

To respect copyright, hardware safety, and personal privacy, this public repository deliberately excludes:

- Proprietary vendor `.so` libraries (re-extractable with SHA-256 verification via `android-project/extract-vendor-libs.sh`)
- Stock camera firmware dumps, extracted Hi3861L binary slices, and built OTA images
- Real household video/photo/audio captures, personal device ADB dumps, and local TLS certificates
- Third-party cloned repositories, academic/government PDFs, InsightFace model weights, and font TTF binaries

Full provenance and reproduction commands are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

---

## License

Original code, scripts, artwork, and documentation in this repository are licensed under the **[MIT License](LICENSE)**. Third-party and proprietary materials referenced (but not redistributed) retain their respective licenses; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
