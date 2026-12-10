# O-KAM Pro — Communication Protocol Specification

> Reverse-engineered from `com.okampro.oksmart` v3.0.35 (`base.apk` +
> `split_config.arm64_v8a.apk`), its `libOKSMARTPPCS.so` native SDK, the
> Flutter AOT snapshot (`libapp.so`), the app's on-device `DioCache.db`, and
> cross-referenced against the open-source `oleandor/okam-ha-native` bridge.
>
> **All secrets are masked.** The real device UID, P2P/device password, cloud
> user id, security tokens, OSS AccessKey and any signing keys observed on disk
> are represented by placeholders only.

---

## 1. System Architecture

```text
┌────────────────────────────────────────────────────────────────────┐
│ O-KAM Pro app (Flutter, Dart AOT → libapp.so)                       │
│   ├─ AppWebApi        : HTTPS cloud API (Dio)                       │
│   ├─ AppP2PApi        : MethodChannel "app_p2p_api_channel"         │
│   └─ AppDevicesPlugin : MethodChannel "app_devices/command"         │
└───────────────┬───────────────────────────────┬─────────────────────┘
                │ JNI (com.vstarcam.JNIApi)      │ HTTPS
                ▼                               ▼
   libOKSMARTPPCS.so (CS2/PPPP P2P)     Eye4 cloud (api.eye4.cn ...)
                │
                │ UDP 32100 + punch/relay
                ▼
        O-KAM camera (BMW1, mode 18)
```

The communication paths are:

| Plane | Transport | Endpoint / library |
| --- | --- | --- |
| Cloud account & device enumeration | HTTPS | `api.eye4.cn` |
| Cloud events / photos | HTTPS | `api-gateway-2.eye4cloud.com` → signed OSS cover |

> **註（2026-09-15 重驗）**：APK 字串裡只有 **`api-gateway-1.eye4cloud.com`**，
> 沒有 gateway-2。gateway-2 是**實測**可用（`tools/okam_cloud_photos.py` 與
> CloudIris 的 `Eye4Api` 都用它且成功），推測 App 在執行期從 region 服務選
> gateway。上表的端點是「觀察到的行為」，不是全部都能從 APK 推導 —— 這一行
> 就是例子。

| P2P directory / init-string | HTTPS | `authentication.eye4.cn` |
| Virtual-ID resolution | HTTPS | `vuid.eye4.cn` |
| Low-power wake | TCP + HMAC | `liteos-master.eye4.cn:32320/12320` |
| Camera control + media | UDP (CS2/PPPP) | `libOKSMARTPPCS.so` |

---

## 2. Cloud HTTP API (account and event gateway)

Classic account origin: `https://api.eye4.cn`. The reference account requests use
the following headers; these do not define the event gateway headers:

```
Accept: application/json
client_version: 10.0.1
Content-Type: application/x-www-form-urlencoded   (form posts)
```

The account flow has three steps (confirmed against the reference bridge and
the app's cached responses):

### 2.1 Resolve user id

```
POST /user/summary
form: name=<email-or-account>, oemid=VSTC
→ { "userid": "<numeric-id>", "dbArea": 2, ... }
```

`dbArea` (observed as `2` for this account) selects the regional event gateway
`https://api-gateway-{dbArea}.eye4cloud.com`.

### 2.2 Login / token

```
GET /login/token?userid=<userid>&password=<md5(password)>&type=PC
→ { "token": "..." }
```

The password is sent as the hex MD5 of the plaintext password (protocol
requirement, not a security feature).

### 2.3 Device enumeration

The reference bridge uses the classic endpoint:

```
GET /PC/device/show?userid=<userid>&pwd=<md5(password)>
→ [ { "uid": "<cam-uid>", "nickname": "...", "password": "<p2p-password>" } ]
```

The current app (v3.0.35) returns a richer object (captured from `DioCache.db`):

```jsonc
[
  {
    "_id": "<mongo-id>",
    "did": "AAC1-****-****",          // camera UID
    "uid": "2***",                    // cloud user id (masked)
    "type": "0",
    "info": {
      "push": "1",
      "password": "****",             // P2P password used by JNIApi.create/login
      "model": "BMW1",
      "mode": "18",
      "nickname": "<DEVICE_NAME>",
      "security": "****",             // SHA-256-style security token
      "securityPwd": "****"
    },
    "role": "admin",
    "time": "2026-08-03T13:46:40.607Z"
  }
]
```

**Key fields for a replacement client:**

| Field | Meaning |
| --- | --- |
| `did` | Device ID; resolve virtual ID and P2P credentials before SDK session creation (§4) |
| `info.password` | P2P login credential → second arg to `create`, then to `login` |
| `info.model` | `BMW1` (WiFi camera, mode `18`) |
| `info.mode` | Device mode / protocol class (`18`) |
| `role` | `admin` = owner |

### 2.4 Alarm / event list

Verified 2026-09-05 (updated 2026-12-06): exchange the account token at
`POST https://api-gateway-{dbArea}.eye4cloud.com/user/login/auto` (with a
persistent `client_uuid` header — now mandatory, see §2.6.2), then use the
returned `data.token` plus `uid` for `POST /deviceEventMsg/log/findByTimeZone`
on that same gateway. JSON body: `{"did":"<did>","date":"YYYY-MM-DD","timeZone":"Asia/Taipei"}`.
See [Cloud flow](CLOUD_PHOTO_DOWNLOAD.md) for the exact client headers.

Doorbell event records (`action`/`dz` encode the alarm class; `104` is a
motion/person event):

```json
{
  "code": 200,
  "data": [
    {
      "date": 1787445634,
      "type": "doorbell",
      "action": "104",
      "dz": "104",
      "uid": "AAC1-****-****",
      "payload": "{\"electricity\":\"100\",\"did\":\"...\",\"cover\":\"https://d013-2.oss-cn-hongkong.aliyuncs.com/...\"}",
      "cover": "https://d013-2.oss-cn-hongkong.aliyuncs.com/<did>_<ts>.jpg?OSSAccessKeyId=<masked>&Expires=<ts>&Signature=<masked>"
    }
  ]
}
```

The observed event snapshots use signed Alibaba OSS URLs. Tested JPEGs are
640×360; this does not establish availability of high-resolution historical
photos or cloud recordings. Preserve the signed URL and keep it private.

### 2.5 Event count summary

`POST /deviceEventMsg/summary/findByTimeZone/user` on the same gateway,
with gateway token, uid and JSON `{"timeZone":"Asia/Taipei"}`. The current
Android Cloud screen queries events directly and does not call this summary.

```json
{ "code": 200, "data": [ { "did": "AAC1-****-****", "summary": [ { "date": "2026-08-29", "count": 12 } ] } ] }
```

### 2.6 Endpoint inventory (current app, from `libapp.so`)

The v3.0.35 Dart AOT snapshot embeds these candidate paths. String presence
alone does not prove host assignment, parameters or support. Use measured
flows in §2.1–2.5 and CLOUD_PHOTO_DOWNLOAD.md for implementation.

**Account / auth**
```
/user/summary                       → resolve numeric user id (still present)
/auth/account/TokenLogin            → token login
/login  /login/common  /login/auto
/login/email  /login/mobile  /login/tel  /login/wechat  /login/zalo
/login/nameOfId  /login/textOfId
/register  /register/user
/password  /password/initSet  /password/updateR
/code  /code/send/email[/v2]  /code/send/sms/v2  /code/check/sms  /code/check/email2
/binding  /binding/email  /binding/tel[/mobile]  /binding/check/email  /binding/check/tel  /binding/apple
/retrieve/email/update  /rule/account  /manager/accounts
/properties/account  /properties/email
/avatar/token  /pushToken/refresh  /resources/private/token  /D001/token
/apple_bind/login  /apple_bind/register
```

**Device**

```
/user/device/Lists        → device list (rich shape: _id, did, uid, info.password/nickname/model/mode/security, role)
/user/device/Bind         → bind a device
/device/update            → update device
/device/check/addCode     → verify device add-code
/device/v2/show  /device/v2/add  /device/v2/public  /device/v2/update
/device/v3/add  /device/v3/delete7  /device/v3/share/code/add  /device/v3/share/code/create  /device/v3/share/user/list
/device/LG50/add  /device/LG50/delete  /device/LG50/share/add  /device/LG50/share/create
/user/area/set  /user/config/firmware/show  /user/config/firmware/update  /user/push
```

**Events / alarms**

```
/deviceEventMsg/log/findByTimeZone              → verified event list (no trailing P)
/deviceEventMsg/log/delMany                     → delete events
/deviceEventMsg/summary/findByTimeZone/user     → per-day count summary (matches §2.5)
/deviceEventMsg/ai/recognition/feedback/add     → AI feedback
```

**Config / misc**

```
/api/config/get/device/custome  /api/config/get/device/vas
/api/config/get/user/ads        /api/config/get/user/custom
/api/ad/config/push  /api/experiments/evaluate  /api/trace
```

> The replacement uses the verified classic account flow and gateway auto-login.
> The TokenLogin strings are an inventory, not a recommendation to replace a working flow.

#### 2.6.1 Drift to v3.0.36

The list above was recovered from **v3.0.35**. The build installed on the phone
was later pulled and found to be **v3.0.36**, so the same extraction was re-run
against its `libapp.so` and diffed. Method is unchanged between the two runs;
both snapshots had their strings extracted with `strings -n 4` and their
path-like tokens collected the same way.

**Verified still present:** every path listed above except the three below.
Nothing else in this inventory disappeared, and no host was dropped.

**Endpoints removed in v3.0.36**

```
/device/v3/share/code/add
/device/v3/share/code/create
/device/v3/share/user/list
```

The whole `share/` group is gone, which is consistent with it being replaced —
see `/device/bindUser` and `/device/unbindUser` below. The replacement app
does not use sharing, so this affects the inventory only.

**Endpoints added in v3.0.36**

```
/auth/getToken          /auth/refreshToken      → token lifecycle, distinct from §2.2
/device/register        /device/bindUser        → replaces the share/ group
/device/unbindUser      /device/queryBotBind
/device/vuid/query                              → see note below
```

`/device/vuid/query` is the notable one: virtual-UID → transport-UID resolution
is currently done over `vuid.eye4.cn` (§3.2), and this suggests the cloud API
now exposes it directly. Not measured; do not assume the response shape.

**Hosts added in v3.0.36**

| Host | Evidence | Note |
| --- | --- | --- |
| `veepai-dev.eye4.cn:2334` | `https://veepai-dev.eye4.cn:2334` | **A development host, in a production build**, on a non-standard port. Matches the `VEEPAI_*` symbols that appeared in `libOKSMARTPPCS.so` over the same update (see [JNI_BINDINGS §8](JNI_BINDINGS.md)). |
| `api.joyinside.com` | `https://api.joyinside.com` | Third-party AI service; pairs with `/device/queryBotBind`. |
| `ws.joyinside.com` | — | WebSocket counterpart. |

> **2026-09-25 更正**：本表原本還有一列 `joyaiexception.net`，但該字串在
> **兩個版本的 `libapp.so`（3.0.35、3.0.36）與兩份 `libOKSMARTPPCS.so` 裡都是 0 命中**
> （`joyai`、`exception.net` 亦同），沒有任何證據支持它被加入。其餘本表列出的
> 新主機（`veepai-dev.eye4.cn:2334`、`api.joyinside.com`、`ws.joyinside.com`、
> `app-doc.camera666.com`）都只在 3.0.36 出現，與敘述相符。
| `app-doc.camera666.com` | `…/OKAM/<id>_share_{en,zh}.html` | Vendor doc/share pages for this product line. |

> **Reading a string diff here is easy to get wrong.** Dart AOT stores strings
> with adjacent length/type bytes, so a path can appear to change when only the
> following byte did: `/device/v3/delete7` "became" `/device/v3/delete`, and
> `/user/area/setr` "became" `/user/area/set`. Neither is a real change.
> Every entry above was confirmed with an unanchored substring test against both
> snapshots, not by comparing extracted sets — the set comparison produced 13
> additions and 8 removals, of which only the 7 and 3 listed here are real.

### 2.6.2 Drift to v3.0.43 and `auth-center` JWT rollout (measured 2026-12-06)

Compared `com.okampro.oksmart` v3.0.43 (`versionCode=834`, `targetSdk=36`)
against v3.0.35 / v3.0.36 and live-verified against the Eye4 cloud endpoints:

1. **Correction to §2.6.1 (`/auth/getToken`, `/auth/refreshToken`)**: in the
   Dart AOT snapshot, those two routes belong to `app_joyinside` (JoyAI bot
   client), **not** O-KAM account login (`AppWebApi`). Classic account endpoints
   (`POST /user/summary`, `GET /login/token`, `GET /PC/device/show`,
   `vuid.eye4.cn`, `authentication.eye4.cn/getInitstring`) all remained alive
   (HTTP 200) on 2026-12-06.
2. **Breaking gateway header requirement (`client_uuid`)**: Eye4 rolled out
   `auth-center` RS256 JWT issuance (`kid: "at-key-2026-09"`, `iss: "auth-center"`,
   2-hour TTL) on `api-gateway-{dbArea}.eye4cloud.com`. `POST /user/login/auto`
   now **requires a `client_uuid` header** (UUIDv4 persisted per client):
   - Without `client_uuid`: returns `HTTP 200 {"msg":"参数不正确","code":10001}`.
   - With `client_uuid`: returns `HTTP 200 {"code":200,"data":{...}}` containing
     both the legacy `data.token` and the new JWT fields (`access_token`,
     `refresh_token`, `token_type: "Bearer"`, `expires_in: 7200`).
3. **Regional gateway selection**: `POST /user/summary` returns `dbArea` (e.g.
   `2`), which maps to `https://api-gateway-{dbArea}.eye4cloud.com`. CloudIris
   (`Eye4Api`) and the Python tools (`check_cloud_endpoints.py`,
   `okam_cloud_photos.py`, `okam_cloud_events_all.py`,
   `tools/okam-watch/lib/cloudtrigger.py`) now send a persistent `client_uuid`,
   route by `dbArea`, and parse the JWT fields.
4. **Other v3.0.43 client changes (observed in APK / `libapp.so`)**:
   - `AppWebClient` added `AUTH_TOKEN` / `Bearer` JWT lifecycle helpers
     (`ensureJwtAuthEnabled`, `persistJwtTokens`).
   - Added `PasswordPolicy` (`8–31` chars requiring letters, digits, and special
     characters), `PASSWORD_CHANGED` / `PASSWORD_RESET_BY_ADMIN` handling,
     `/appLogUploadAuth/auth/S043`, `/user/device/History`, and
     `/user/device/UnBindAll`.
   - Native SDKs: `libOKSMARTJIAMI.so` exports are unchanged from v3.0.35;
     `libOKSMARTPPCS.so` retains all 18 `Java_com_vstarcam_JNIApi_*` methods
     used by CloudIris (adding `clearIpsListener` and `getDid`).

---

## 3. P2P Directory (`authentication.eye4.cn`)

### 3.1 Init string (service parameter)

```
POST https://authentication.eye4.cn/getInitstring
body: {"uid":["<first-4-chars-of-uid>"]}
→ ["<init-string>"]
```

The init string is the transport service parameter passed to
`JNIApi.connect(ptr, 126, initString, 0)`. It is an obfuscated, encoded list of
directory-server IPv4 addresses plus a `:`-separated encryption key:

```
<hex-encoded-servers>:<key>
```

The reference implementation decodes it with the vendor lookup/shuffle tables
(see §5.3); `libOKSMARTPPCS.so` decodes it internally, so a JNI client can pass
it through verbatim.

### 3.2 Virtual ID resolution

Device IDs matching `^[A-Za-z]+\d{7,}.*[A-Za-z]$` are "virtual" and must be
resolved to the transport UID:

```
GET https://vuid.eye4.cn?vuid=<virtual-uid>
→ { "uid": "<transport-uid>" }
```

The `clientSetVuid` / `changeId` JNI methods exist for this classification.

---

## 4. Low-power Wake (`liteos-master.eye4.cn`)

Battery/low-power cameras must be woken before a P2P session. The wake service
is a length-prefixed, HMAC-SHA1-signed JSON protocol over TCP:

- Host `liteos-master.eye4.cn`, ports `32320` and `12320` (both probed).
- Message framing: 4-byte big-endian length + UTF-8 JSON.
- Signature: payload sorted by key, canonicalized as `key+value` concatenation,
  then HMAC-SHA1 with the vendor `secretKey`, base64 into `signature`. The
  `AccessKey` (masked) is loaded from the vendor SDK.

Directory handshake → node handshake:

```json
{"event":"getDeviceInfo","did":"<cam-uid>"}   → { "ret":1, "node_ip":"...", "node_port":N }
{"event":"register"}
{"event":"toDevice","did":"<cam-uid>","cmd":"wakeup"}
{"event":"getStatus","did":"<cam-uid>"}        → status until "activation"/"online"
```

---

## 5. P2P Transport — CS2 / PPPP (UDP)

Implemented by `libOKSMARTPPCS.so` (C symbols `cs2p2p_*`, `create_*`). The pure
Python `cs2.py` in the reference bridge reproduces this wire format.

### 5.1 Directory port

```
DIRECTORY_PORT = 32100 (UDP)
```

### 5.2 Compact UID encoding (20 bytes)

The 15-char UID (`AAAA######BBBBB`) becomes:

```
prefix(4 ascii) + 00 00 00 00 + serial(uint32 BE from digits) + suffix(5 ascii) + 00 00 00
```

### 5.3 Encryption

`libOKSMARTPPCS.so` contains `cs2p2p_gP2PKeyString` and the vendor
shuffle/decode tables (the same `_SHUFFLE` / `_DECODE_LOOKUP` tables in
`cs2.py` — **2026-09-25 更正**: measured at **256 B and 54 B** respectively,
not "128-byte" each; `src/okam_native/cs2.py:64-81`). A per-session key is derived from the init string; each byte is
XOR-encrypted with a position-dependent shuffle index. The pure client uses the
recovered tables (masked / not reproduced here); a JNI client never touches them
because the native library handles encryption internally.

### 5.4 Packet envelope

```
[2-byte type F1 xx][2-byte big-endian body length][body...]
```

Mixed clear/encrypted: a small set of types are sent in both clear and
encrypted ("dual-wire"), another set encrypted only, the rest clear only.

Packet types (from `cs2.py` + symbol table):

| Type | Name | Role |
| --- | --- | --- |
| `F1 00` | Hello | directory hello |
| `F1 02` | RlyPkt | relay-to (two reversed IPv4 addrs) |
| `F1 03` | RlyPkt ack | empty control |
| `F1 20` | Lookup | directory lookup (uid + local addr) |
| `F1 40` | Directory resp | carries camera endpoint |
| `F1 41` | Punch / readiness req | camera → client (uid) |
| `F1 42` | Readiness reply | client → camera (uid) |
| `F1 43` | Readiness ack | client → camera |
| `F1 67` | Relay list req | client → directory (uid) |
| `F1 69` | Relay list resp | list of relay endpoints |
| `F1 70` | Relay hello | to relay |
| `F1 71` | Relay port | relay answer |
| `F1 72` | Relay port req | to relay |
| `F1 73` | Relay req ack | relay → client (token + port) |
| `F1 80` | Relay request | to **directory** (rendezvous) |
| `F1 81` | Relay answer | directory → client |
| `F1 82` | HelloTo | directory → client (addr + token) |
| `F1 83` | Relay punch/ack | carries token + uid |
| `F1 84` | RlyRdy | relay ready → session peer |
| `F1 D0` | Data | reliable data packet |
| `F1 D1` | Ack | selective ack |
| `F1 E0` | Alive | keep-alive |
| `F1 E1` | Alive ack | |
| `F1 F0` | Close | session close |

### 5.5 Connection negotiation

1. Send `F1 00` (hello) + `F1 20` (lookup) to directory servers.
2. Directory answers `F1 40` with the camera's public endpoint → punch.
3. Relay path (preferred; the direct punch authenticates but never streams):
   `F1 67` → `F1 69` (relay list) → `F1 70` → `F1 71` → `F1 72` → `F1 73` →
   `F1 80` (to directory) → `F1 81`/`F1 82` → `F1 83` → `F1 84` (RlyRdy).
4. On `F1 84` (RlyRdy carrying the camera UID), latch the relay as peer and send
   `F1 E0` alive. Connection path = `relay`.

`JNIApi.connect()` returns state `3` (`CONNECT_STATE_ONLINE`) on success.

### 5.6 Reliable data channels

8 channels. Channel `0` = command, channel `1` = video.

```
Data:  F1 D0 [len:2BE]  D1 [channel:1] [seq:2BE] [chunk...]   (1 KiB chunks)
Ack :  F1 D1 [len:2BE]  D1 [channel:1] [count:2BE] [seq:2BE ...]
```

- Sequence is per-channel, 16-bit, starts at 0.
- Unacked chunks retransmit every 0.5 s (max 20 attempts).
- Out-of-order chunks are buffered (up to 64) and replayed in order.

---

## 6. Camera Command Protocol (channel 0)

A command is one atomic DRW channel-0 payload:

```
header: <HHHH = magic(0x0A01) command(uint16 LE) length(uint16 LE) reserved(uint16)>
body  : <length bytes>
```

### 6.1 CGI request framing

`make_cgi_request(path, user, password)` builds:

```
GET /<path>loginuse=<user>&loginpas=<password>&user=admin&pwd=<VENDOR_DEFAULT_PW>&
```

prefixed by the 8-byte header above. (The trailing `&user=admin&pwd=<VENDOR_DEFAULT_PW>&`
pair is part of the official command.)

### 6.2 Commands observed

| Action | CGI (first arg to `writeCgi`) |
| --- | --- |
| Login probe | `get_status.cgi?name=admin&` |
| Start live stream | `livestream.cgi?streamid=10&substream=2&` |
| Stop live stream | `livestream.cgi?streamid=16&substream=0&` |

Response command ids:

| Command | Value |
| --- | --- |
| Login response | `0x6001` (24577) |
| Live-start response (relay path) | `0x6037` |
| Live-start response (direct path) | `0x60D1` |

The response body is CGI text; `result=0` acknowledges the command but does not
prove a playback or download effect. The replacement uses cloud-resolved device
credentials. Historical reference probes also tried default/empty passwords;
these are not the current client login policy.

### 6.3 Direct/LAN mode

The official `StartCheakAPThread` contains a provisioning template:

```text
GET http://<CAMERA_AP_IP>:81/get_status.cgi?loginuse=admin&loginpas=<pwd>
```

This is static evidence for an AP-mode reachability check. AP-mode behavior has
not been device-tested here; it does not establish station-mode HTTP access.

---

## 7. Media Framing (channel 1)

Media uses a 32-byte header plus payload. Classify before decoding: type 0x09
is audio and 0x63/0x64 are timeline-related packets in the current reader;
unknown types must not be treated as H.264. Video header:

```
offset 0  : magic  0x55 0xAA 0x15 0xA8   (LE u32 = 0xA815AA55)
offset 4  : frame type (0x10/0x11 = H.265; 0x00/0x01/0x03 = H.264)
offset 6  : (u16, per-frame counter of unknown modulus)
offset 8  : capture clock, seconds (LE u32) — device-relative, NOT UNIX epoch
offset 12 : frame sequence number (LE u32) — free-running, +1 per frame
offset 16 : payload length (LE u32)
offset 20 : (further metadata, reserved)
payload   : H.264 Annex-B (00 00 01 / 00 00 00 01 NALs) or H.265
```

Decoded from live `BMW1` captures — three consecutive frames, plus one from a
stream opened 47 s later:

```
55aa15a8 10 00 7701 77570000 de1f0500 34800000 …  sec=22391 seq=335326 len=32820
55aa15a8 11 00 b901 77570000 df1f0500 66010000 …  sec=22391 seq=335327 len=358
55aa15a8 11 00 fd01 77570000 e01f0500 ea000000 …  sec=22391 seq=335328 len=234
55aa15a8 10 00 3401 a6570000 8c220500 36810000 …  sec=22438 seq=336012 len=33078
```

The seconds field advances by exactly 47 across the 47 s gap (a 1 Hz clock, but
device-relative — 22391 s is uptime, not epoch), and the sequence field advances
686 over the same span, giving the encoder's ~14.6 fps. Both are stream-relative,
so only **deltas** are meaningful. The sequence number is the better timing
source: it counts frames exactly, including ones the transport dropped, which is
what `Mp4RecordMuxer` uses to build presentation timestamps.

H.264 types 1–5 are VCL, type 5 is IDR and 7/8 are SPS/PPS. HEVC types
32–34 are parameter sets and 16–21 are IRAP. A buffer containing parameter
sets plus a keyframe is a picture, not config-only. See DECODER_RECOVERY.md.

`VideoFrameAssembler` logs the initial raw header and early parsed frame
summaries, allowing captures to be checked against this layout. Consumers
fall back to a nominal frame interval when a field is missing or implausible.

### 7.0 LAN HTTP interface — probed, not found

A historical station-mode probe (2026-08-30,
`research/analysis/lan_http_probe_log.txt`) found TCP ports 80, 81, 443, 554,
8000, 8080 and 8899 closed from the host and phone while P2P was active.
The reported configuration `port=81` did not imply a listening HTTP service.
This is a result for the tested ports and state, not proof that no TCP service
can ever exist. RTSP port 554 was also closed in that test.

The extracted AP-mode HTTP template is described in §6.3. Putting the camera
into pairing mode and testing that endpoint remains unverified. No supported
station-mode recording-download HTTP URL has been established.

### 7.1 Session refcounting (crash hazard)

Several session operations trigger `ClientReleaseListener.releaseListener`,
whose handler calls `JNIApi.release(ptr)`. The corresponding operational
wrappers must balance this with `retain`; `checkBuffer` previously lost a
reference on each call until the next CGI access aborted with
`HandleUsingDestroyedMutex` in `libOKSMARTPPCS.so`.

Current `P2PClient.retained {}` wrappers cover the applicable operations.
Initialization, creation, ownership release and destruction have their own
lifetime rules; do not blindly retain every JNI entry point.

`client_read` (via `NativeRead.nativeRead`) is the exception — it does **not**
fire `releaseListener`, so retaining around it leaks a reference per frame. Doing
so was observed to corrupt session state until every subsequent `writeCgi`
returned `false` (audio activation and live-stream keep-alive both failed while
video kept flowing). Read calls must not be retained.

---

## 8. Sanitized Reference Values

| Item | Value |
| --- | --- |
| Camera model | `BMW1` (WiFi camera, mode `18`) |
| Device UID | `AAC1-****-****` (masked) |
| P2P login user | `admin` |
| Device password | `<masked>` (enumerated from cloud) |
| Common initial password | `<VENDOR_DEFAULT_PW>` |
| Connect type | `126` |
| Connect success state | `3` |
| Command channel | `0` |
| Video channel | `1` |
| Directory UDP port | `32100` |
| Wake TCP ports | `32320`, `12320` |

---

## 9. Open Items

- ~~Reliable SD historical playback/export~~ — **closed 2026-09-15 (Pi) and
  2026-09-19 (Android)**: selector `streamid=17&` → `streamid=4&filename=<bare>&
  offset=<sec>&download=1&`, media on **channel 4**, complete clips retrieved and
  validated by burned-in timestamps. See
  [P2P SD playback](P2P_SD_PLAYBACK.md) and [PROJECT_STATUS](PROJECT_STATUS.md).
- Whether this camera/service exposes higher-resolution historical cloud media.
- Full meaning of alarm codes and CGI parameters across firmware variants.
- AP-mode HTTP behavior and long-duration preview stability.
- Origin of the Zygote runtime code mismatch observed before the 2026-09-05 reboot.

Current delivered behavior and verification scope: [PROJECT_STATUS](PROJECT_STATUS.md).
