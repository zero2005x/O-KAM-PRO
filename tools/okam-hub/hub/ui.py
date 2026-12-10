"""Phone-first HTML UI.

The page is server-rendered and carries no external assets: a phone on the LAN
opens the hub directly, gets a WHEP live view (mediamtx), a list of events with
thumbnails, in-page playback and a download link. Media routes accept the same
session cookie the page sets, because ``<video>`` and ``<img>`` cannot send an
Authorization header.
"""

from __future__ import annotations

from datetime import datetime
from html import escape

from .config import Config

STYLE = """
:root { color-scheme: dark; }
* { box-sizing: border-box; }
body { margin:0; font:16px/1.45 -apple-system,BlinkMacSystemFont,"Noto Sans TC",sans-serif;
       background:#0f1115; color:#e8eaed; }
header { position:sticky; top:0; z-index:2; background:#161a20; border-bottom:1px solid #262c36;
         padding:10px 14px; display:flex; gap:10px; align-items:center; flex-wrap:wrap; }
header .grow { flex:1; }
a { color:#7cc4ff; text-decoration:none; }
nav a { padding:8px 10px; border-radius:8px; background:#1e242c; margin-right:6px; }
main { padding:14px; max-width:1000px; margin:0 auto; }
video { width:100%; aspect-ratio:16/9; background:#000; border-radius:10px; }
.card { background:#161a20; border:1px solid #262c36; border-radius:12px; padding:12px; margin:0 0 14px; }
.muted { color:#9aa4b2; font-size:14px; }
.row { display:flex; gap:10px; align-items:center; flex-wrap:wrap; }
.badge { font-size:12px; padding:3px 8px; border-radius:999px; background:#1e242c; color:#c6d0dc; }
.ok { background:#12351f; color:#8ce2a6; }
.bad { background:#3a1620; color:#ff9db1; }
button, .button { font:inherit; padding:9px 14px; border-radius:9px; border:1px solid #33404f;
                  background:#1e242c; color:#e8eaed; }
.grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(220px,1fr)); gap:12px; }
.evt { display:block; background:#161a20; border:1px solid #262c36; border-radius:12px; overflow:hidden; }
.evt img { width:100%; aspect-ratio:16/9; object-fit:cover; display:block; background:#000; }
.evt .body { padding:8px 10px; }
.evt .t { font-size:13px; color:#9aa4b2; }
input[type=password], input[type=text] { width:100%; padding:12px; font:inherit;
  background:#0f1115; color:#e8eaed; border:1px solid #33404f; border-radius:9px; }
table { width:100%; border-collapse:collapse; font-size:14px; }
td { padding:6px 4px; border-bottom:1px solid #222932; }
td:first-child { color:#9aa4b2; width:40%; }
.err { color:#ff9db1; }
"""


def _ts(value: str | None) -> str:
    if not value:
        return "-"
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.astimezone().strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        return value


def _size(num: float | int | None) -> str:
    if not num:
        return "0 B"
    value = float(num)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if value < 1024 or unit == "TiB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TiB"


def login_page(error: str = "", next_url: str = "/") -> str:
    return f"""<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>okam-hub 登入</title><style>{STYLE}</style></head><body>
<header><strong>okam-hub</strong></header>
<main>
<div class="card">
<h3>輸入存取權杖</h3>
<p class="muted">權杖在 <code>config.toml</code> 的 <code>api_token</code>。</p>
{('<p class="err">' + escape(error) + '</p>') if error else ''}
<form method="post" action="/ui/login">
  <input type="hidden" name="next" value="{escape(next_url)}">
  <input type="password" name="token" autocomplete="current-password" placeholder="api_token" autofocus>
  <p><button type="submit">登入</button></p>
</form>
</div>
</main></body></html>"""


def _live_block(config: Config, camera_id: str, ingest: dict | None) -> str:
    base = config.live_base_url.rstrip("/") if config.live_base_url else ""
    if not base:
        return ('<div class="card"><p class="err">未設定 live_base_url（mediamtx）。'
                '錄影與事件仍可使用。</p></div>')
    whep = f"{base}/{camera_id}/whep"
    hls = f"{base}/{camera_id}/index.m3u8"
    dom = "live-" + "".join(ch if ch.isalnum() else "-" for ch in camera_id)
    state = ""
    if ingest:
        state = (
            f'<span class="badge {"ok" if ingest.get("running") else "bad"}">'
            f'{"擷取中" if ingest.get("running") else "未連線"}</span> '
            f'<span class="muted">重連 {ingest.get("reconnects", 0)} 次 · '
            f'ring {ingest.get("ring_segments", 0)} 段</span>'
        )
    return f"""<div class="card">
<div class="row"><strong>即時影像</strong>{state}</div>
<video id="{dom}" autoplay muted playsinline controls></video>
<div class="row" style="margin-top:8px">
  <button id="{dom}-retry" type="button">重新連線</button>
  <button id="{dom}-sound" type="button">開啟聲音</button>
  <a class="button" href="{escape(hls)}">HLS</a>
  <span id="{dom}-err" class="err"></span>
</div>
<p class="muted">WebRTC（WHEP）：{escape(whep)}</p>
<script>
const WHEP = {whep!r};
const video = document.getElementById('{dom}');
let pc = null;
async function startLive() {{
  const err = document.getElementById('{dom}-err');
  err.textContent = '';
  if (pc) {{ try {{ pc.close(); }} catch (e) {{}} pc = null; }}
  video.srcObject = null;
  try {{
    pc = new RTCPeerConnection();
    pc.addTransceiver('video', {{direction:'recvonly'}});
    pc.addTransceiver('audio', {{direction:'recvonly'}});
    pc.ontrack = (ev) => {{ video.srcObject = ev.streams[0]; }};
    const offer = await pc.createOffer();
    await pc.setLocalDescription(offer);
    const res = await fetch(WHEP, {{method:'POST', headers:{{'Content-Type':'application/sdp'}}, body:offer.sdp}});
    if (!res.ok) throw new Error('WHEP ' + res.status);
    await pc.setRemoteDescription({{type:'answer', sdp: await res.text()}});
  }} catch (e) {{ err.textContent = '即時影像失敗：' + e.message; }}
}}
document.getElementById('{dom}-retry').onclick = startLive;
document.getElementById('{dom}-sound').onclick = () => {{ video.muted = !video.muted; }};
startLive();
</script>
</div>"""


def _event_card(event: dict) -> str:
    event_id = escape(event["id"])
    thumb = f"/events/{event_id}/snapshot"
    kind = escape(str(event.get("kind") or ""))
    return f"""<a class="evt" href="/ui/event/{event_id}">
<img src="{thumb}" alt="" loading="lazy">
<div class="body"><div>{kind}</div><div class="t">{_ts(event.get('ts'))}</div></div>
</a>"""


def home_page(
    config: Config,
    *,
    cameras: list[dict],
    events: list[dict],
    storage: dict,
    health: dict,
) -> str:
    ingest = {camera["id"]: camera.get("ingest") for camera in cameras}
    live = "".join(
        _live_block(config, camera["id"], ingest.get(camera["id"])) for camera in cameras
    ) or '<div class="card"><p class="err">尚未設定相機。</p></div>'

    cards = "".join(_event_card(event) for event in events) or (
        '<p class="muted">尚無事件。移動偵測或外部觸發後會出現在這裡。</p>'
    )

    used = storage.get("used_bytes") or 0
    quota = storage.get("quota_bytes") or 0
    state = storage.get("state") or "unknown"
    badge = "ok" if state == "ok" else "bad"
    quota_text = _size(quota) if quota else "未設定"
    return f"""<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>okam-hub</title><style>{STYLE}</style></head><body>
<header>
  <strong>okam-hub</strong>
  <span class="badge {badge}">儲存 {escape(state)}</span>
  <span class="grow"></span>
  <nav><a href="/">即時</a><a href="/ui/events">事件</a><a href="/ui/logout">登出</a></nav>
</header>
<main>
{live}
<div class="card">
<div class="row"><strong>儲存</strong>
<span class="muted">已用 {_size(used)} / 上限 {quota_text} · 保存 {config.retention_days} 天 ·
事件 {storage.get('events', 0)} 筆</span></div>
<table>
<tr><td>磁碟可用</td><td>{_size(storage.get('disk_free_bytes'))}</td></tr>
<tr><td>上次清理</td><td>{_ts(storage.get('last_sweep'))}</td></tr>
<tr><td>最舊事件</td><td>{_ts(storage.get('oldest_event'))}</td></tr>
</table>
</div>
<div class="row" style="margin:4px 0 10px"><strong>最近事件</strong>
<a href="/ui/events">全部</a></div>
<div class="grid">{cards}</div>
<p class="muted">版本 {escape(health.get('version', ''))} · 相機
{', '.join(escape(c['id']) + ('（在線）' if c.get('reachable') else '（未連線）') for c in cameras) or '無'}</p>
</main></body></html>"""


def events_page(config: Config, events: list[dict], *, page: int, has_next: bool) -> str:
    cards = "".join(_event_card(event) for event in events) or (
        '<p class="muted">這個範圍沒有事件。</p>'
    )
    older = (
        f'<a class="button" href="/ui/events?page={page + 1}">較舊</a>'
        if has_next
        else ""
    )
    newer = (
        f'<a class="button" href="/ui/events?page={max(1, page - 1)}">較新</a>'
        if page > 1
        else ""
    )
    return f"""<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>事件 · okam-hub</title><style>{STYLE}</style></head><body>
<header><strong>事件</strong><span class="grow"></span>
<nav><a href="/">即時</a><a href="/ui/events">事件</a></nav></header>
<main>
<div class="row" style="margin-bottom:12px">{newer}<span class="muted">第 {page} 頁</span>{older}</div>
<div class="grid">{cards}</div>
<div class="row" style="margin-top:12px">{newer}{older}</div>
</main></body></html>"""


def event_page(config: Config, event: dict) -> str:
    event_id = escape(event["id"])
    meta = event.get("meta") or {}
    errors = meta.get("errors") or []
    rows = [
        ("時間", _ts(event.get("ts"))),
        ("相機", str(event.get("camera_id"))),
        ("類型", str(event.get("kind"))),
        ("分數", f"{event['score']:.3f}" if event.get("score") is not None else "-"),
        ("片段", "有" if event.get("clip_path") or event.get("s3_clip_key") else "無"),
        ("來源", str((meta.get("trigger") or {}).get("source", "-"))),
    ]
    table = "".join(
        f"<tr><td>{escape(key)}</td><td>{escape(value)}</td></tr>" for key, value in rows
    )
    error_html = (
        '<p class="err">' + escape("; ".join(str(item) for item in errors)) + "</p>"
        if errors
        else ""
    )
    player = (
        f'<video controls playsinline preload="metadata" poster="/events/{event_id}/snapshot">'
        f'<source src="/events/{event_id}/clip" type="video/mp4"></video>'
        if event.get("clip_path") or event.get("s3_clip_key")
        else '<p class="err">這個事件沒有片段。</p>'
    )
    download = (
        f'<a class="button" href="/events/{event_id}/clip?download=1">下載片段</a>'
        if event.get("clip_path") or event.get("s3_clip_key")
        else ""
    )
    return f"""<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>事件 · okam-hub</title><style>{STYLE}</style></head><body>
<header><strong>事件</strong><span class="grow"></span>
<nav><a href="/">即時</a><a href="/ui/events">事件</a></nav></header>
<main>
<div class="card">{player}
<div class="row" style="margin-top:8px">{download}
<a class="button" href="/ui/events">回列表</a></div></div>
<div class="card"><table>{table}</table>{error_html}
<p class="muted">id {event_id}</p></div>
</main></body></html>"""
