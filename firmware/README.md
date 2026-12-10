# Experimental Custom Firmware Source (BMW1 — T31Z + Hi3861L)

> [!CAUTION]
> **DO NOT FLASH THESE ARTIFACTS ONTO A PRODUCTION CAMERA WITHOUT A VERIFIED SPI-NOR RECOVERY METHOD (e.g., external SOIC-8 flash programmer + full flash dump).**
>
> The code under `firmware/` is an **experimental, work-in-progress** open-source replacement design for the BMW1 battery doorbell (Ingenic T31Z Linux user-space + HiSilicon Hi3861L Wi-Fi MCU). Prebuilt `.bin`/`.img` images derived from stock firmware are intentionally excluded from this repository.

## Layout

| Path | Description |
|---|---|
| `t31z/` | C user-space event capture, HiChannel netlink bridge, and LAN HTTPS/HTTP uploader (`okam-fw`) targeting Ingenic T31Z (MIPS32el uClibc). Requires a compatible cross-toolchain (`TOOLCHAIN_DIR`) and compatible Ingenic IMP libraries (not redistributed). |
| `hi3861l/` | Experimental Hi3861L application module (`okam_doorbell`) documenting BMW1-specific 1-bit SDIO / GPIO pinmux constraints and LAN keepalive / wakeup logic. |
| `pack_bmw1_firmware.py` | OTA container packing tool (CRC32 + 4-partition header layout). |
| `flash_bmw1.py` | Companion flashing utility (for authorized lab hardware with verified recovery only). |

See [BMW1 Event Storage & Firmware Migration Plan](../docs/BMW1_EVENT_STORAGE_FIRMWARE_PLAN.md) and [Firmware Code Execution Research](../docs/FIRMWARE_CODE_EXEC_RESEARCH.md) for hardware constraints, evidence levels, and recovery prerequisites.
