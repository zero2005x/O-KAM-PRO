# Security Policy & Authorized Research Statement

## Scope and Intent

This repository documents **authorized reverse engineering, interoperability, and security research** conducted exclusively on **self-owned hardware** (an O-KAM Pro / BMW1 battery doorbell, firmware `48.101.170.15`) and a **self-owned user account**, together with open-source replacement software and local-first privacy tools.

The research and tools in this repository are published for:

- Defensive security transparency and consumer IoT privacy awareness
- Interoperability, local archival, and self-hosted alternatives for device owners
- Reproducible embedded reverse-engineering methodology

## Strict Boundaries & Acceptable Use

If you use any documentation, protocol descriptions, or tools from this repository (including `tools/okam-root`, `tools/okam-cli`, and `firmware/`):

1. **Own Devices Only**: Never test, probe, or execute commands against devices, accounts, or networks you do not own or hold explicit written authorization to test.
2. **No Third-Party Cloud Attacks**: Do not fuzz, stress-test, scrape, or exploit vendor cloud endpoints (`*.eye4.cn`, `*.eye4cloud.com`, or third-party OSS buckets).
3. **Hardware Flashing Risk**: Stock firmware OTA paths analyzed in this repository lack cryptographic signature checks, and `firmware/` contains **experimental** replacement code. Do **not** flash modified images onto any device without a verified external hardware recovery path (e.g., full SPI-NOR flash backup + external programmer).
4. **Local Privacy & Surveillance Laws**: Deploying door cameras or face-recognition pipelines in shared hallways or residential areas may trigger strict privacy, data-protection, and property-law liabilities depending on your jurisdiction. Review local regulations before deploying `tools/okam-watch` or similar tooling.

## Disclosure Status of Vendor Findings

This repository documents vendor-side security findings observed on firmware `48.101.170.15` and official Android app `com.okampro.oksmart` v3.0.35 (including the vendor CGI debugging command `trans_cmd_string.cgi?cmd=4000&docmd=`, unsigned OTA updates, plaintext P2P credentials returned by device listing APIs, and unauthenticated OSS cover URLs once leaked).

- All findings apply to the specific hardware/firmware/app versions explicitly identified by SHA-256 in [docs/AGENT_HANDOFF.md](docs/AGENT_HANDOFF.md) and should not be assumed universal across all models or firmware versions.
- Device owners concerned about unauthorized access or telemetry should isolate cameras on a dedicated IoT VLAN without WAN access where feasible.

## Reporting Vulnerabilities in Our Own Software

If you discover a security issue in our own replacement Android app (`android-project/`), `tools/okam-hub`, `tools/okam-watch`, or other original tools in this repository:

- Please open a **GitHub Security Advisory** (Private Vulnerability Reporting) on the repository, or contact the repository maintainer privately before public disclosure.
- Please do **not** include real camera UIDs, account tokens, private keys, or household media in issue reports.

## Disclaimer

This software and documentation are provided **"AS IS"**, without warranty of any kind. The authors and contributors assume no liability for bricked hardware, unauthorized use, data loss, or legal consequences arising from misuse.
