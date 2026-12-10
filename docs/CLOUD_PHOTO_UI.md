# Cloud photo UI — 2026-09-05

The Cloud screen queries today on opening and the selected date on request and displays event
photos with timestamps. Select a card to view the photo and choose
「儲存到相簿」. Successful saves appear under `DCIM/O-KAM`.

The photo source is the event's signed HTTPS `cover`, falling back to the
payload cover when absent. The app shows actual decoded dimensions and writes
the original JPEG bytes without recompression or upscaling. For the tested
camera, these are 640×360 cloud snapshots, not high-resolution historical photos.

The date picker and date input trigger event queries directly; the screen does
not use the summary API to build a calendar of event counts.

Implementation:

- `CloudEventAdapter`: cancellable recycled-row image binding and click handling.
- `CloudPhotoStore`: four concurrent downloads, a bounded in-memory cache,
  response-size and JPEG checks, and MediaStore export with pending-row cleanup.
- `CloudEventsActivity`: date validation, cancellation of superseded queries,
  image dialog, save progress/success/error states, and storage permission requests
  only for Android 9 and earlier. Signed URLs are not displayed in the UI.
- Cloud HTTP and API errors now report failure instead of silently becoming
  an empty event list. Gateway token prefixes are no longer logged.

## Device verification

- Debug build succeeded and was installed with `adb install -r`.
- Real query for 2026-09-04 displayed 36 events and loaded 640×360 thumbnails.
- Final same-day UI query for 2026-09-05 displayed 34 events with loaded photos.
- Opened an event and used the save button successfully.
- MediaStore reported `width=640`, `height=360`, `relative_path=DCIM/O-KAM/`,
  `is_pending=0`.
- Independently decoded the saved JPEG file: 640×360, 10,864 bytes.
- Tested on the connected Xiaomi running Android 13; older Android storage
  permission handling was implemented but not device-tested.

## 同日介面改版

Cloud 已改成雙欄照片牆，最新事件優先；選日期會直接查詢，點圖進入深色全螢幕檢視。640×360 原始 JPEG 儲存流程保留。驗證範圍見 [UI_REDESIGN](UI_REDESIGN.md)。
