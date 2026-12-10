# Camera preview crash investigation — 2026-09-05

## Observed failure

The Xiaomi Android 13 phone authenticated successfully and received HEVC frames.
At 16:30:53, `MediaCodec.createDecoderByType("video/hevc")` crashed natively;
Android then force-finished `MainActivity`. This was not an explicit navigation
or a cloud login failure.

The tombstone return address maps to `libstagefright.so + 0x1d3054`; surrounding
stack values lead through `MediaCodec::initMediametrics()`. The executable bytes
in the preloaded Zygote process differed from the library file read from disk.
The origin of that runtime difference has not been established.

> ⚠️ **2026-09-25 audit note: the offset above cannot be checked, and it does not
> land in executable code of the library saved in this repo.**
> `research/analysis/decoder-crash/libstagefright.so` has `.text` at
> 0x86000–0x1cd4ab and `.plt` at 0x1cd4b0–**0x1d3050** (`readelf -SW`), so its last
> executable byte is at 0x1d304f; **0x1d3054 is four bytes past it**, in the
> zero-filled tail of the last RX page. `MediaCodec::initMediametrics` is at
> **0x1223d0** (`nm`), nowhere near it. Either the tombstone came from a different
> build of the library than the one preserved here, or the offset is wrong.
> **No tombstone or logcat file exists anywhere in the repo**, so this line is
> currently unverifiable from evidence. The page dump that *is* preserved
> (`zygote-stage-page.bin`) does differ from every page of the `.so`, which is
> consistent with the "runtime bytes differed" statement — but nothing ties that
> dump to `libstagefright.so`.

An instrumentation probe reproduced the failure without loading the P2P SDK,
connecting to a camera, or submitting a frame. Automatic HEVC selection,
`c2.android.hevc.decoder`, and `c2.mtk.hevc.decoder` all crashed. After a phone
reboot, the same automatic and software decoder creation probes passed. Thus
switching codec implementations or catching Kotlin exceptions alone would not
have fixed this runtime state. No system library was patched or replaced.

## App changes

- Log decoder creation, configuration, startup, output size, and actual rendered
  frames separately so receiving network data is not mistaken for displaying it.
- Treat parameter sets bundled with an IDR as a picture instead of marking the
  entire buffer `BUFFER_FLAG_CODEC_CONFIG`. Cover HEVC and AVC Annex-B prefixes.
- Make decoder close terminal and idempotent; release partially initialized
  codecs on Java exceptions and show a retry message instead of retrying on every
  frame. Native signals remain outside Kotlin exception handling.
- Scope the preview consumer to the Activity and bound its queue to 32 frames.
  After queue loss, reset the decoder and wait for a keyframe.
- Resume the live stream loop, telemetry, and callback when returning to preview.
  An older Activity only removes its own callback and does not stop the shared
  reader after a newer Activity has taken ownership.

## Reproducible checks

Build `:app:assembleDebug :app:assembleDebugAndroidTest`, install both APKs, then
run these commands with the selected test device's ADB serial:

```text
adb -s <serial> shell am instrument -w -e codec checks com.okampro.replace.test/com.okampro.replace.media.DecoderProbe
adb -s <serial> shell am instrument -w -e codec auto com.okampro.replace.test/com.okampro.replace.media.DecoderProbe
adb -s <serial> shell am instrument -w -e codec c2.android.hevc.decoder com.okampro.replace.test/com.okampro.replace.media.DecoderProbe
```

The probe is test-only; it does not add an exported diagnostic screen to the app
or read account credentials. `checks` covers mixed parameter-set/keyframe flags,
config-only packets, inter frames, truncated start codes, and calls after close.

## Recovery-build verification (2026-09-05, before Cloud UI update)

- `:app:assembleDebug :app:assembleDebugAndroidTest`: successful.
- Installed the replacement APK with `adb install -r` at 16:53:53, preserving app data.
- Instrumentation `checks`: passed.
- Actual camera preview: hardware HEVC, output `2304x1296`; frame-render logs
  continued through hundreds of frames.
- SD browser open/back: resumed rendering at 16:55:48, then passed 450 rendered
  frames. This checks navigation, not playback of an SD recording.
- Home/background and foreground return: resumed rendering at 16:57:14 and
  passed 300 rendered frames.
- Back to device list/re-enter camera: new MainActivity reused the session at
  16:58:03 and rendered again at 16:58:06, passing 150 rendered frames.
- App PID stayed the same throughout these checks; its crash buffer was empty.
- Removed the test APK and device-side diagnostic temporary files after testing.

Historical recovery-build output: `android-project/app/build/outputs/apk/debug/app-debug.apk`

The subsequent Cloud UI build was installed later on the same day and overwrote
this output path. The hash below identifies the recovery build only, not the
current APK. See [Cloud UI verification](CLOUD_PHOTO_UI.md).

SHA-256: `F82164353D18EC8954E27E7A3C05C4E299F956A4C7E0F3601C60BBB9DEEFCF81`

These are short manual regression checks, not a long-duration soak test. The
cause of the original Zygote code mismatch remains unknown; the app changes
do not claim to repair a modified system runtime without rebooting it.
