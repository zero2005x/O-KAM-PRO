# Third-Party Notices & Excluded Materials

This repository intentionally **excludes** proprietary vendor binaries, firmware dumps, third-party Git repositories, academic PDFs, biometric model weights, and font binaries. Below are the attribution notices and reproduction instructions for external materials referenced by the code and research documents.

---

## 1. Proprietary Vendor Libraries (Not Redistributed)

- **Official O-KAM Pro Android App (`com.okampro.oksmart` v3.0.35, versionCode 79)**
  - Native libraries `libOKSMARTPPCS.so`, `libOKSMARTJIAMI.so`, `libOKSMARTSHENGYIN.so`, and `libvp_log.so` are proprietary to their respective vendor(s) and are **not** included in this repository.
  - To assemble an installable APK for `android-project/`, extract them from your own authorized APK using [`android-project/extract-vendor-libs.sh`](android-project/extract-vendor-libs.sh) (see [`android-project/app/src/main/jniLibs/arm64-v8a/README.md`](android-project/app/src/main/jniLibs/arm64-v8a/README.md)).
- **BMW1 Stock Firmware (`firmware_48.101.170.15.bin`) & Extracted Slices**
  - Stock firmware containers, decompressed kernels, rootfs files (`encoder`), and extracted Hi3861L binary slices (`research/firmware/analysis/*.bin`, `*.lzma`) are **not** redistributed.
- **Ingenic T31 SDK**
  - Local reference clones of vendor Ingenic T31 SDKs are excluded.

## 2. Open-Source Reference Projects & SDKs

- **OpenHarmony `device_soc_hisilicon` (`OpenHarmony-v3.2-Beta1`)**
  - License: **Apache License 2.0** (Copyright HiSilicon (Shanghai) Technologies Co., Ltd. / OpenHarmony)
  - Upstream: <https://gitee.com/openharmony/device_soc_hisilicon> (commit `18aff8b7b1cad5023cc1b5ef09096dccf82b80c5`)
  - Referenced for Hi3861L SDIO register and ROM/SDK ABI cross-checking. Upstream headers and object files are not vendored; see [`research/firmware/rom_abi_sources/openharmony-v3.2-beta1/README.md`](research/firmware/rom_abi_sources/openharmony-v3.2-beta1/README.md) and `source_manifest.json` to fetch and verify them.
- **okam-ha-native**
  - Referenced during protocol cross-checking (`research/reference/` excluded from this repository). Refer to its upstream repository and license directly.
- **AndroidX, Kotlin, OkHttp, Media3 (ExoPlayer), Gradle Wrapper**
  - Standard open-source dependencies declared in [`android-project/app/build.gradle.kts`](android-project/app/build.gradle.kts) (primarily Apache-2.0).

## 3. Machine Learning Weights & Media Tools (Not Redistributed)

- **InsightFace (`buffalo_*` models)**
  - Referenced by `tools/okam-watch/` and `research/face-bench/`. InsightFace pre-trained weights carry **non-commercial research-only license terms** and are excluded from this repository. Users must review InsightFace's upstream license before downloading weights.
- **MediaMTX, MinIO, FFmpeg, Frida, mitmproxy, Capstone**
  - External runtime or analysis tools installed separately by the user under their respective licenses.

## 4. Fonts & Academic / Legal Literature (Not Redistributed)

- **Noto Sans TC** (SIL Open Font License 1.1, Google Fonts)
  - Used by `docs/video-production/`; `.ttf` binaries are excluded. See [`docs/video-production/fonts/README.md`](docs/video-production/fonts/README.md).
- **Academic Papers, NIST Reports, SCface Examples & Taiwan Court / Government PDFs**
  - Raw third-party PDFs, dataset images, and HTML snapshots originally collected locally under `research/lrfr-notes/` and `research/tw-privacy/raw/` are excluded to respect copyright and dataset licenses. Only original synthesis reports authored for this project are included, with citations to primary public sources.
