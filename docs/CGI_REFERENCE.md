# O-KAM Pro — Camera CGI Command Reference

> Recovered from the Flutter AOT snapshot (`libapp.so`) of `com.okampro.oksmart`
> v3.0.35. These are extracted command candidates, not a claim that every
> command was observed in use or is supported by the tested camera. Most concern
> P2P command channel 0; an AP-mode HTTP provisioning template is separate and
> has not been device-tested here.
>
> CGI framing and the `writeCgi(ptr, cgi, timeout)` call are described in
> `PROTOCOL.md §6` and `JNI_BINDINGS.md`. `<value>`/`<...>` denote app-supplied
> parameters; no secret values are reproduced.

---

## 1. Stream / Audio / Snapshot

| CGI | Purpose |
| --- | --- |
| `livestream.cgi?streamid=10&substream=<n>&` | start live video (substream 0/2) |
| `livestream.cgi?streamid=16&substream=0&` | stop live video |
| `livestream.cgi?streamid=17&` | (alternate stream control) |
| `livestream.cgi?streamid=4&filename=<f>&` | playback candidate; earlier tested recipe yielded live-like media (§6) |
| `livestream.cgi?streamid=5&ntsamp=<n>&` | (audio sample stream) |
| `audiostream.cgi?streamid=1&adpcm_ver=1&` | start audio (ADPCM v1) |
| `audiostream.cgi?streamid=7&` | (audio stream variant) |
| `audiostream.cgi?streamid=16&` | stop audio |
| `snapshot.cgi?res=1&` / `snapshot.cgi?sensor=<n>&` | JPEG snapshot |

## 2. Status / Query

| CGI | Purpose |
| --- | --- |
| `get_status.cgi?` | device status (also the login probe, `get_status.cgi?name=admin&`) |
| `get_status.cgi?vuid=<id>&` | status for a virtual-ID device |
| `get_params.cgi?` | full parameter set |
| `get_camera_params.cgi?` | camera/image parameters |
| `get_factory_param.cgi?` | factory parameters |
| `get_gps_info.cgi?` | GPS info (4G models) |
| `get_whiteled_value.cgi?` | white-LED brightness |
| `wifi_scan.cgi?` | Wi-Fi scan results |

## 3. Camera Image Control — `camera_control.cgi?param=<n>&value=<v>&`

| param | Observed use |
| --- | --- |
| 1 | (image param 1) |
| 2 | (image param 2) |
| 3 | (image param 3) |
| 5 | (image param 5) |
| 11 | (image param 11) |
| 14 | (image param 14) |
| 16 | (image param 16) |
| 33 | (image param 33) |
| 34 | (image param 34) |
| 36 | (image param 36) |
| 37 | full-color / IR-cut control (`fullcolormode`, `fullcolordefault`, `fullcolorstart`) |
| 38 | (image param 38) |
| 39 | `x_percent` (lens/zoom position) |
| 40 | `x_percent` (lens/zoom position) |

## 4. PTZ / Decoder — `decoder_control.cgi?command=<n>&onestep=0&`

| command | Meaning (standard VStarcam PTZ set) |
| --- | --- |
| 0 | stop |
| 1 | up |
| 2 | down |
| 3 | left |
| 4 | right |
| 5 | (diagonal / preset) |
| 6 | (diagonal / preset) |
| 7 | (aux) |
| 22–29 | scan/cruise/tour commands |
| 78–80 | (extended) |
| 84 | `param=<...>` (parametrized PTZ) |

## 5. Alarm / Motion

| CGI | Purpose |
| --- | --- |
| `set_alarm.cgi?enable_alarm_audio=0&motion_armed=<0|1>&` | arm/disarm motion + alarm audio |

## 6. Recording & SD Playback

| CGI | Purpose |
| --- | --- |
| `set_recordsch.cgi?record_audio=<...>` | recording audio toggle |
| `set_recordsch.cgi?record_cover=1&record_timer=<...>` | recording schedule |
| `set_recordsch.cgi?record_smart_mode=<...>` | smart recording mode |
| `get_record.cgi?` | recording state |
| `get_record_file.cgi?GetType=date&` | list recording dates — returns nothing on this firmware (§6.1.1) |
| `get_record_file.cgi?GetType=file&dirname=<d>&` | list files in a date dir — returns nothing on this firmware (§6.1.1) |
| `get_record_file.cgi?PageSize=<n>&` | paginated file list — the only listing form this firmware answers (§6.1.1) |
| `get_record_idx.cgi?dirname=<d>&` | recording index — `cgi="not support"` on this firmware (§6.1.1) |
| `record_fastplay.cgi?ctrl=0&` / `ctrl=1&playlist=<...>` | SD fast-play — `cgi="not support"` on this firmware (§6.1.1); not what the app uses |
| `del_file.cgi?name=<f>&` | delete SD file |

### 6.1 Historical one-GOP experiments and current implementation

The 2026-08-30 experiments initially treated the ~23-frame / ~39 KB burst from
`livestream.cgi?streamid=4&filename=<f>&` as an SD GOP. Later sequence/clock
comparisons indicated live-source media (§6.5). The old claim that stitching
these bursts yields a complete SD clip is withdrawn.

Historical probes (`research/analysis/stepped_download_log.txt`):

| Recipe | Observed result in that run |
| --- | --- |
| `playback.cgi?streamid=10&filepath=<f>&status=<n>&offset=<sec>&` | `cgi="not support"` |
| `livestream.cgi?streamid=5&ntsamp=<n>&` | `result=0`, no additional frames |
| `livestream.cgi?streamid=4&filename=<f>&offset=<sec>&` | `result=0`, no additional frames |
| `livestream.cgi?streamid=17&` / `record_fastplay.cgi?ctrl=1&playlist=<f>&` | interrupted or unhealthy sessions did not establish effect |

These are dated probe results, not the order or full scope of the current
implementation. Current `SdMediaRepository.startDownload` prepares the download
channel, sends `livestream.cgi?streamid=17&`, then
`livestream.cgi?streamid=4&filename=<f>&offset=<offset>&download=1&`.
Its source cites the official interception session
`research/analysis/intercept/session_20260901_231203/cgi.log`.
The captured selector is useful evidence; the code's stronger claim that this
already proves complete historical replay still needs end-to-end validation.

### 6.1.1 The event-clip question, settled 2026-09-15

There is **no separate "event clip" P2P command**: the short clips the app plays
are their own files on the same card (`<YYYYMMDDHHMMSS>_010.mp4`, written by the
camera at event time), replayed with the same
`streamid=4&...&download=1&` request as a continuous `_100` segment
([P2P SD playback](P2P_SD_PLAYBACK.md) §6.1).

| Claim | Evidence (2026-09-15, Pi → camera over P2P) |
| --- | --- |
| `record_fastplay.cgi?ctrl=1&playlist=<f>&` and `ctrl=0&` | `resuvar cgi="not support";` — firmware rejects it outright |
| `get_record_idx.cgi?dirname=<d>&` | same `not support` response |
| `get_record_file.cgi?PageSize=200&PageIndex=<n>&` | lists real files; the app pages `PageIndex` 0…41+ |
| `PageSize=500` | returned 0 files; `200` and `100` both work |
| SD listing reliability | needs ~7 s warm-up; the first 2–3 calls after connect return an empty body |
| `livestream.cgi?streamid=4&filename=<f>&` (no `download=1`) | **relays the LIVE feed and ignores `filename`** |
| `streamid=17&` then `streamid=4&filename=<f>&offset=0&download=1&` | `result=0`, but **0 frames** on the AV-frame channel (channel 1 — the reply is on channel 4, see below) |

The `streamid=4` result is no longer an inference. Asked for the 2026-09-08
19:48 recording, the decoded frame carried the on-screen timestamp
`2026-09-15 13:07:22` — 5 s after a live capture taken at `13:07:17`. Same
corridor, same lighting. The filename is ignored.

The SD card does hold real media: a first listing showed 100 files,
`2026-09-08` → `2026-09-15`, in 5-minute segments (`..._100.mp4`, 3.6–5.4 MB
each). A full pass over the card later that day counted **10,312 recordings**
spanning `2026-08-03` → `2026-09-15` in two kinds — those continuous segments
and the short `_010` event clips
([P2P SD playback](P2P_SD_PLAYBACK.md) §6).

**Resolved 2026-09-15: the reply arrives on P2P channel 4.** The official
`download=1` recipe returned no frames because the reader was on the channel the
*live* feed uses. `streamid=4` maps to channel 4, parallel to the live stream's
channel 1, and the replayed file arrives there as raw HEVC Annex-B behind the
usual 32-byte header — see [P2P SD playback](P2P_SD_PLAYBACK.md), the
authoritative spec, which supersedes the open question this paragraph used to
record.

Structural checks alone never settled it: `streamid=4` **without** `download=1`
also returns `result= 0;` and also produces real 2304x1296 frames, because it
relays the live feed. The check that does settle it is visual — decode a frame
and read the timestamp burned into it. Receiving frames or writing an MP4 is
insufficient without proving the requested historical content and duration.

### 6.2 Clip duration

`get_record_idx.cgi?dirname=<YYYYMMDD>&` and directory metadata are candidate
sources for duration. Inferring an end from the next filename assumes contiguous
recordings and can be wrong for gaps or event clips; validate against recorded
content and timestamps before declaring a complete download.

### 6.3 Native transport evidence and its limits

The native SDK exports no file-download entry point. The complete `client_*`
surface in `libOKSMARTPPCS.so` is:

```
client_create/connect/login/disconnect/destroy/retain/add_ptr/rmv_ptr/has_ptr
client_read  client_write  client_write_cgi  client_write_cgi_nvr
client_command_read  client_command_read_v3  client_write_command
client_check_buffer  client_check_connect_mode  client_send_binary_file
client_change_id  client_setvuid  client_dev_info  client_connect_break
client_get_iface_version
```

> 2026-09-25 更正：清單原缺 **`client_get_iface_version`**（在
> `android-project/app/src/main/jniLibs/arm64-v8a/libOKSMARTPPCS.so` 匯出於 `0x427cc`）。

`client_send_binary_file` is an **upload** (firmware/voice-prompt push). There is
no dedicated receive-file entry point was identified in this symbol inventory.
Media-channel reading is therefore a supported investigation direction, but
absence of a symbol does not prove there is no other mode or transport. The
recording selector, channel and timeline behavior remain the relevant questions.

### 6.4 `trans_cmd_string.cgi?cmd=4120` — schema and provenance

The family follows the VStarcam odd/even convention: an odd `command` sets a
parameter, the next even number reads it back with no arguments.

| command | Direction | Parameter |
| --- | --- | --- |
| 1 / 2 | set / get | `switch=<v>` |
| 3 / 4 | set / get | `switch_flag=<v>` |
| 5 / 6 | set / get | `switch_flag=<v>` |
| — / 8 | get | (unpaired getter) |
| 9 / 10 | set / get | `list=<v>` |
| 11 / 12 | set / get | `play_mode=<v>` |
| 13 / 14 | set / get | `switch=<v>` |
| 15 / 16 | set / get | `switch=<v>` |

No `filename` parameter appears anywhere in the family, which is the first
argument against it being a per-clip playback selector.

**Historical observation: the tested `cmd=4120` variants did not demonstrate a playback effect.** All eight getters
were swept on device (2026-08-30, `mode_4120_playback_log.txt`) and every one
returns a bare acknowledgement with **no fields at all**:

```
4120 probe command=2  -> result= 0;
4120 probe command=4  -> result= 0;
4120 probe command=6  -> result= 0;  var cmd=4120;
4120 probe command=8  -> result= 0;  var cmd=4120;
4120 probe command=10 -> result= 0;  var cmd=4120;
4120 probe command=12 -> result= 0;  var cmd=4120;
4120 probe command=14 -> result= 0;  var cmd=4120;
4120 probe command=16 -> result= 0;  var cmd=4120;
```

The captured replies did not echo the expected fields (`play_mode`, `switch_flag`).
This alone does not prove the command family is inert; response matching and
preconditions also matter. The setters behave identically — `command=9&list=<clip>`,
`command=11&play_mode=1`, `command=3/5&switch_flag=1`, `command=1/13/15&switch=1`
all return the same `result=0; var cmd=4120;`, and the stream opened afterwards
delivered **zero frames**. No state change was demonstrated in that experiment.

This matches the static picture: no `filename` parameter exists anywhere in the
family, and in the Dart AOT pool `play_mode` sits next to a *global settings*
page and `switch_flag` next to a lamp/music page. (String adjacency in an AOT
snapshot is weak evidence on its own — the pool is not ordered by source file —
but it agrees with the measurement.)

The SD-playback code in the official app lives behind
`app_interface/interface/I_card_player_provider.dart` and
`app_provider/providers/card_player_provider.dart` (alongside separate
`live_player`, `file_player`, `net_player` and `video_player` providers) — a
useful anchor for further work.

### 6.5 Evidence of live-source media in the old recipe

`VideoFrameAssembler` compared the initial sequence number (header offset 12)
from two opens of the same filename, 4 seconds apart:

```text
frame #1  seq=380895  clock=25406s
frame #1  seq=380953  clock=25410s
seqDelta=58 over 4.0s (14.5 fps)
```

The advancing clock and sequence at the live encoder rate strongly support
live-source media for that tested recipe. They do not prove that the filename is
ignored in every playback/download mode. In particular the later `download=1`
sequence and channel selection must be evaluated separately.

Next SD validation must compare a known historical scene with the requested
file/time, then check duration, timeline and container integrity. The old
one-GOP diagnosis is not a basis for declaring historical export complete.

## 7. Device Configuration

| CGI | Purpose |
| --- | --- |
| `set_alias.cgi?alias=<name>&` | device alias/nickname |
| `set_datetime.cgi?tz=<tz>&` | timezone |
| `set_wifi.cgi?` | Wi-Fi provisioning |
| `set_users.cgi?app_oemid=<...>` | OEM id |
| `set_users.cgi?pwd_change_realtime=1&OwnerUser=<...>&` | owner user |
| `set_users.cgi?pwd_change_realtime=1&user3=admin&pwd3=<...>` | change admin password |
| `set_users.cgi?pwd_change_realtime=1&ExUser=admin&ExPwd=<...>&ExUserSwitch=0&` | extra user |
| `set_misc.cgi?osdenable=<0|1>&` | OSD timestamp overlay |
| `set_whiteled_value.cgi?whiteled=<v>` / `mode=` / `ledtimes=` | white-LED control |
| `display_pwm_ctrl.cgi?common=0|1&value=<v>&` | display/PWM |
| `set_formatsd.cgi?` | format SD card |
| `set_ipc_binding_info.cgi?binding_body=<...>` | IPC binding |
| `set_sensor_preset.cgi?sensorid=255&presetid=<n>&` | sensor preset |
| `set_update_push_user.cgi` | push user update |
| `mutil_sensor_mipi.cgi?&ctrl=<...>` | multi-sensor MIPI |

## 8. System

| CGI | Purpose |
| --- | --- |
| `reboot.cgi?` | reboot device |
| `restore_factory.cgi` | factory reset |

## 9. Cloud / Intercom

| CGI | Purpose |
| --- | --- |
| `eye4_authentication.cgi?loginAccount=<...>` | cloud account binding |
| `callstatus.cgi?status=<...>` | doorbell intercom call status |
| `auto_download_file.cgi?server=<...>` | cloud file download |

---

## 10. Generic Command Transport — `trans_cmd_string.cgi?cmd=<id>&command=<c>&...`

The extensible command bus. `command` is a per-`cmd` operation selector.

| cmd | Family | Observed operations / params |
| --- | --- | --- |
| 2013 | PTZ preset | `posturn` (command 1/2) |
| 2017 | Plans | motion_record, motion_push, record, light, privacy, preset_cruise, fire, smoke, mode, time_lapse_record plans (`mark=212/213/781698`, `type=…`) |
| 2105 | Video format | `videoFormat` |
| 2106 | Power / detection | `lowPower`, `humanDetection`, `pirPushSwitch`, `trigger_interval`, `PowerSwitch`, `WifiEnhancedMode`, `Smart_Electricity_Sleep_Switch`, `aov_wake_interval`, `out_plan_mode`, `out_plan_wake_interval` |
| 2108 | Light/siren modes | `alarmLedMode`, `lightMode`, `sirenMode` |
| 2109 | Light/siren | `alarmLed`, `light`, `siren` |
| 2120 | IR laser | `InfraredLaser` |
| 2123 | (misc) | |
| 2125 | LED hide | `hide_led_disable` |
| 2126 | Humanoid AI | `sensitive`, `humanoid_zoom`, `bHumanoidFrame` |
| 2127 | (enable) | `enable` |
| 2131 | Active time | `DevActiveTime` |
| 2135 | Voice | `switch`, `voicetype`, `urlJson` |
| 2138 | (misc) | |
| 2160 / 2161 | (misc) | |
| 2163 | (mark/width) | `mark`, `width` |
| 2201 | data | `data` |
| 2203 / 2204 | record | `record_resolution` |
| 2206 | Smoke/fire | `appCode=smokefire@YTLD`, `fire_sensitivity`, `smoke_sensitivity`, `fire_hot_enable` |
| 2301 | sensor | `fix_sensor` |
| 2310 | work mode | `work_mode` |
| 2311 | trigger | `trigger_interval` |
| 2400 / 2401 | AI | `AiType`, `record_mode` |
| 2499 | generic | `CmdType` |
| 4100 / 4101 | linkage | `gblinkage_enable` |
| 4102 | ctrl | `ctrl` |
| 4104 | sleep | `sleepflag` |
| 4105 | reboot timer | `reboot_time` |
| 4106 | black mode | `black_mode` |
| 4109 | OSD clock | `osd_12h_mode` |
| 4113 | power | `power_off` |
| 4114 | clock / DHT | `dht_enable`, `new_clock`, `del_clock`, `update_clock`, `test_music`, `custom_backpic` |
| 4115 | lamp / scene plans | `delay_off`, `lamp_open_remind`, `slow_status`, `strong_light_protect`, `new_situational_mode`, `del_situational_mode`, `update_situational_mode`, `test_music`, `new_plan`, `del_plan`, `update_plan` |
| 4116 | ctrl | `ctrl` |
| 4119 | SIM | `sim` |
| 4120 | playback/mode | `switch`, `switch_flag`, `play_mode`, `list` |
| 4121 | (action) | |
| 4148 | (action) | |
| 4149 | record type | `recordType` |
| 4161 | value | `value` |
| 4500 | AI alarm | `enable`, `sensitivity`, `frame`, `track`, `alarm_light`, `alarm_sound`, `alarm_sound_volume`, `detect_type` |
| 5001 | audio | `audio_play_mode`, `audio_play_status`, `urlJson`, `timed_plan_index` |
| 8000 | (misc) | |
| 9000 | user id | `userid` |

---

## 11. Notes

- The full literal list (300 entries) is preserved at
  `research/analysis/dart/cgi_commands.txt` for future correlation with
  `get_params.cgi` responses (which name each parameter).
- `camera_control.cgi` parameter *names* are not present in the snapshot; they
  are resolved at runtime from `get_camera_params.cgi`/`get_params.cgi`. The
  numeric IDs above are the authoritative selectors.
- These are protocol candidates, not a feature-completion checklist. See
  [PROJECT_STATUS](PROJECT_STATUS.md) for implemented versus verified behavior.

---

## 12. RTSP：這台相機沒有提供（2026-09-13 實測）

`RtspPlayerActivity` 與 `SdMediaRepository.resolveRtspEndpoint()` 是為
VStarcam/Eye4 系的家用 IP 攝影機寫的，那個系列確實在 LAN 上開 RTSP。**這台
門鈴沒有**，而程式從來沒有驗證過這件事。

### 實測（相機醒著、P2P session 已建立）

相機自報 MAC `<CAMERA_MAC>`，與 `<CAMERA_IP>` 的 ARP 項目一致，所以
位址沒錯、Pi 在 IP 層到得了它（ping 4–14 ms，0% 遺失）。

| 埠 | 結果 |
| --- | --- |
| 554 / 10554 / 8554 | **TCP RST** —— 沒有服務在聽 |
| 81 / 80 / 8080 / 5000 / 7000 / 9000 | **TCP RST** |

**RST 而不是逾時**是關鍵：相機的 TCP 堆疊活著並主動拒絕，所以不是防火牆或
封包被丟棄，是那些埠上真的什麼都沒有。開 session 喚醒相機後重測結果相同。

### `get_params.cgi` 的 RTSP 欄位是殘留預設值

140 個變數裡**沒有 `rtsp_port`**，而：

```
rtsp_auth_enable = 0
rtsp_user        = （空）
rtsp_pwd         = （空）
ip               = <CAMERA_IP>
wifi_ssid        = <WIFI_SSID>
```

所以 `resolveRtspEndpoint()` 讀到的 `ip` 是真的，其餘的 RTSP 資訊都是空的，
舊程式於是用硬編的 10554 組出 `rtsp://<CAMERA_IP>:10554/tcp/av0_0` —— 一個
必然連不上的網址。

### 症狀為什麼難以判讀

ExoPlayer 只回一個 `ERROR_CODE_*`，而畫面上擺著三組候選路徑與「切換串流」，
使用者自然會在編碼、RTP/TCP 傳輸方式、帳密之間猜 —— 但真正的原因是
**連線被拒**，前三者都無關。

### 處置：整個功能移除（2026-09-13）

第一版修正是「先探測再決定要不要給播放畫面」。那讓失敗變得可讀，但沒有回答更
根本的問題：**這個功能在這台相機上永遠不會成功，那它為什麼要在 App 裡。**
`RtspPlayerActivity` 的註解說它存在的理由是「原廠協定一直失敗」—— 但原廠的
P2P 路徑是正常的（主碼流 2304×1296，反覆驗證），真正失敗的是 SD 回放，而
RTSP 被當成拿到同樣內容的替代路徑。它不是。

移除的東西：

| 項目 | 內容 |
| --- | --- |
| 程式碼 | `RtspPlayerActivity`（165 行）、`RtspEndpoint`（48）、`resolveRtspEndpoint` + 探測（90）、設定頁區塊（約 90）、`activity_rtsp_player.xml`（50） |
| 版面 | 設定頁的「RTSP 直連 (LAN)」整張卡片與四個按鈕 |
| 依賴 | `media3-exoplayer`、`media3-exoplayer-rtsp`、`media3-ui`（連帶 5 個傳遞 AAR） |
| 編譯器設定 | `-opt-in=androidx.media3.common.util.UnstableApi` —— 這是**模組級**的，它讓 media3 未來任何 unstable API 的警告在整個 App 裡都不會出現 |
| 主題 | `Theme.CloudIris.Rtsp` |

實測（release，R8 + resource shrinking）：

| | 移除前 | 移除後 |
| --- | --- | --- |
| APK | 3.53 MB | **2.76 MB** |
| dex 未壓縮 | 2.60 MB | 1.88 MB |
| APK 內檔案數 | 829 | 618 |
| dex 內 `androidx/media3` 痕跡 | 7 | **0** |

**保留的**：設定頁「裝置詳細資料」裡一行 LAN 診斷，資料來自
`get_params.cgi` 的 `ip`/`mask` 與手機自己的 IPv4：

```
區網：相機 <CAMERA_IP>、手機 <PHONE_IP> —— 同一網段
```

刻意**不做 ping**：Android App 沒有 root 不能送 ICMP，而
`InetAddress.isReachable` 會退回 TCP echo（port 7），沒有東西會回應它 ——
對一台就在同一台交換器上的相機也會回報「不可達」。能確定的是「相機自報的位址
和手機自己的位址是否同一個網段」，而那正是決定「能不能直連」的事實。

`queryNetworkInfo()` 留著：它讀 `ip`/`mask`/`gateway`/MAC，是資料層的同一個
診斷，而且就是它證明了 `rtsp_port` 不存在。

> 教訓：這段程式建立在一個**從未對著硬體驗證過的前提**上（VStarcam/Eye4 系的
> RTSP 慣例）。相機自己的 `get_params.cgi` 早就說了沒有那個欄位。**先驗證硬體
> 前提，再寫功能。**
