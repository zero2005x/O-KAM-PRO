# OpenHarmony v3.2-Beta1 Hi3861 Reference Sources

Upstream OpenHarmony source headers and prebuilt object files (Apache-2.0) are not vendored in this repository. Only `source_manifest.json` and `files.sha256` are tracked for reproducibility.

To recreate the exact local reference files referenced by `research/firmware/hi3861l_rom_abi_sources.py`:

```bash
git clone --depth 1 --filter=blob:none --sparse --branch OpenHarmony-v3.2-Beta1 \
  https://gitee.com/openharmony/device_soc_hisilicon.git /tmp/oh-hisilicon
git -C /tmp/oh-hisilicon sparse-checkout set hi3861v100
```

Then copy the 6 files listed in `source_manifest.json` into `include/`, `driver/`, `objects/`, and `license/` here and verify with:

```bash
sha256sum -c files.sha256
```
