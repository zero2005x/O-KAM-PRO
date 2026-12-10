#!/usr/bin/env python3
"""
download_cloud_photos.py — O-KAM Pro 雲端門鈴快照下載器 (PoC)

逆向自 com.okampro.oksmart v3.0.35 的雲端相簿流程。三個模式：

  1. thumb_cache  從 DioCache.db 抽出尚未過期的 cover 簽名 URL 並批次下載
                  （已實測可用：cover 是 640x360 縮圖，純 HTTPS 免登入）。
  2. events       用 token 呼叫 /deviceEventMsg/log/findByTimeZoneP 分頁列事件，
                  輸出 d009_id + cover URL + payload（可下載縮圖）。
  3. fullres      用 token 對「原圖」端點做多候選探測（/UCS/cover、/UCS/cover/list、
                  /D004/file/url、/d020/file/url），回報哪一個回傳原圖 URL。

  原圖端點的「精確參數/回應欄位」仍需實機 Frida 捕捉確認（見
  docs/CLOUD_PHOTO_DOWNLOAD.md §5）。此腳本的 fullres 模式是「探測器」，
  對每一組候選請求形狀都打一次，並把回應裡看起來像 URL 的欄位印出來。

安全：僅用於自有相機與本人帳號。token 一律從 --token / 環境變數 / 互動輸入
讀取，不寫入任何檔案；下載結果存本地目錄。

範例：
  # 1) 從本機快取下載所有未過期縮圖（免登入，立刻可用）
  python3 tools/download_cloud_photos.py --mode thumb_cache \
      --cache-db research/private/DioCache.db --out research/analysis/downloads/thumb

  # 2) 列出某天的事件（需要 token）
  python3 tools/download_cloud_photos.py --mode events --token "$TOKEN" \
      --did AAC1-XXXX-XXXX --date 2026-08-23

  # 3) 探測原圖端點（需要 token）
  python3 tools/download_cloud_photos.py --mode fullres --token "$TOKEN" \
      --did AAC1-XXXX-XXXX --d009-id '2_AAC1-XXXX-XXXX-35-1787474433-1453809283'
"""

import argparse
import hashlib
import json
import os
import re
import sqlite3
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API_ORIGIN = "https://api.eye4.cn"
USER_AGENT = "okhttp/4.9.0"
DEFAULT_PAGE_SIZE = 50

# 未確認的原圖端點候選（fullres 模式逐一探測）。回應欄位名也是候選，
# 抓到哪個就回報哪個。
FULLRES_ENDPOINT_CANDIDATES = [
    "/UCS/cover",
    "/UCS/cover/list",
    "/UCS/cover/one",
    "/D004/file/url",
    "/d020/file/url",
]

# 回應裡「看起來像原圖 URL」的欄位名候選（大小寫不敏感比對）。
URL_FIELD_HINTS = (
    "cloudurl", "dcurl", "url", "coverurl", "fileurl", "imgurl", "imageurl",
    "playurl", "videoUrl", "videoUrlSub", "cover", "file", "m3u8",
)


def md5hex(value: str) -> str:
    return hashlib.md5(value.encode("utf-8")).hexdigest()


def _http_json(url, method="GET", headers=None, body=None, timeout=20):
    """發 HTTPS 請求，回傳 (status, parsed-json-or-raw-bytes, resp_headers)。"""
    headers = dict(headers or {})
    headers.setdefault("User-Agent", USER_AGENT)
    headers.setdefault("Accept", "application/json")
    headers.setdefault("client_version", "10.0.1")
    data = None
    if body is not None:
        if isinstance(body, (dict, list)):
            data = json.dumps(body).encode("utf-8")
            headers.setdefault("Content-Type", "application/json; charset=utf-8")
        elif isinstance(body, str):
            data = body.encode("utf-8")
        elif isinstance(body, bytes):
            data = body
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    ctx = ssl.create_default_context()
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            raw = resp.read()
            try:
                parsed = json.loads(raw.decode("utf-8"))
            except Exception:
                parsed = raw
            return resp.status, parsed, dict(resp.headers)
    except urllib.error.HTTPError as e:
        raw = e.read() if hasattr(e, "read") else b""
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except Exception:
            parsed = raw
        return e.code, parsed, dict(e.headers)


# 實機 MITM 定案的驗證標頭（見 docs/CLOUD_PHOTO_DOWNLOAD.md §8.9）：
# 真 App 用的是 token + client 識別標頭，**沒有 AccessKey/SecretKey**。
CLIENT_HEADERS = {
    "client_mark": "OKAMPRO",
    "oemid": "VSTC",
    "client_version": "3.0.35",
    "client_number": "79",
    "client_type": "1",
    "country_code": "158",
}


def _headers_with_token(token):
    if not token:
        return {}
    return {"token": token, "Authorization": token, **CLIENT_HEADERS}


# --------------------------------------------------------------------------- #
# 模式 1：thumb_cache
# --------------------------------------------------------------------------- #

def extract_cover_urls_from_cache(db_path):
    """從 DioCache.db 抽出所有未過期 cover 簽名 URL。

    回傳 [(expires, url, did, object_name)]，依 expires 遞增排序。
    """
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    cur = conn.cursor()
    cur.execute("SELECT content FROM cache_dio")
    now = time.time()
    found = {}
    url_re = re.compile(
        r'https://[^"\\ ]+\.jpg\?OSSAccessKeyId=[^"\\ ]+'
    )
    obj_re = re.compile(r'aliyuncs\.com/([A-Za-z0-9]+_[0-9]+)\.jpg')
    for (content,) in cur.fetchall():
        txt = content.decode("utf-8", "ignore")
        for m in url_re.finditer(txt):
            u = m.group(0)
            em = re.search(r"Expires=(\d+)", u)
            if not em:
                continue
            exp = int(em.group(1))
            if exp <= now:
                continue
            obj = obj_re.search(u)
            did = obj.group(1).split("_")[0] if obj else ""
            found.setdefault(u, (exp, u, did, obj.group(1) if obj else ""))
    conn.close()
    return sorted(found.values())


def download_url(url, dest_path, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    ctx = ssl.create_default_context()
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        data = resp.read()
    with open(dest_path, "wb") as f:
        f.write(data)
    return len(data)


def run_thumb_cache(db_path, out_dir, limit):
    urls = extract_cover_urls_from_cache(db_path)
    if limit:
        urls = urls[:limit]
    os.makedirs(out_dir, exist_ok=True)
    print(f"[thumb_cache] 找到 {len(urls)} 張未過期 cover（若 --limit 已截斷）")
    ok, fail = 0, 0
    for i, (exp, url, did, obj) in enumerate(urls, 1):
        name = (obj + ".jpg") if obj else f"cover_{i:04d}.jpg"
        dest = os.path.join(out_dir, name)
        if os.path.exists(dest) and os.path.getsize(dest) > 0:
            print(f"  [{i}/{len(urls)}] 已存在 {name}")
            ok += 1
            continue
        try:
            n = download_url(url, dest)
            print(f"  [{i}/{len(urls)}] {name}  {n} bytes")
            ok += 1
        except Exception as e:
            print(f"  [{i}/{len(urls)}] 失敗 {name}: {e}")
            fail += 1
    print(f"[thumb_cache] 完成：成功 {ok}，失敗 {fail}")


# --------------------------------------------------------------------------- #
# 模式 2：events（需要 token）
# --------------------------------------------------------------------------- #

def list_events(token, did, date, page=0, page_size=DEFAULT_PAGE_SIZE, tz="8"):
    """呼叫 /deviceEventMsg/log/findByTimeZoneP，回傳事件 list（未分頁包裝）。"""
    dash = date
    if len(date) == 8 and date.isdigit():
        dash = f"{date[0:4]}-{date[4:6]}-{date[6:8]}"
    start = f"{dash} 00:00:00"
    end = f"{dash} 23:59:59"
    params = urllib.parse.urlencode({
        "did": did, "uid": did, "startTime": start, "endTime": end,
        "date": dash, "timeZone": tz, "page": page, "pageSize": page_size,
        "token": token,
    })
    url = f"{API_ORIGIN}/deviceEventMsg/log/findByTimeZoneP?{params}"
    status, parsed, _ = _http_json(url, "GET", headers=_headers_with_token(token))
    if status != 200:
        print(f"[events] HTTP {status}: {parsed}")
        return []
    data = parsed.get("data") if isinstance(parsed, dict) else parsed
    return data if isinstance(data, list) else []


def run_events(token, did, date, page_size, max_pages, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    all_events = []
    for page in range(max_pages):
        evs = list_events(token, did, date, page=page, page_size=page_size)
        if not evs:
            break
        all_events.extend(evs)
        print(f"[events] page={page} 取得 {len(evs)} 筆（累計 {len(all_events)}）")
        if len(evs) < page_size:
            break
    out = os.path.join(out_dir, f"events_{date}.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(all_events, f, ensure_ascii=False, indent=2)
    print(f"[events] 已寫入 {out}（{len(all_events)} 筆）")
    # 順便列出 cover 縮圖 URL
    covers = [e.get("cover") for e in all_events if isinstance(e, dict) and e.get("cover")]
    print(f"[events] 其中 {len(covers)} 筆帶 cover 縮圖 URL；d009_id 範例：")
    for e in all_events[:3]:
        print("   ", e.get("d009_id"), "|", e.get("cover", "")[:80])


# --------------------------------------------------------------------------- #
# 模式 3：fullres 探測（需要 token，端點參數未確認）
# --------------------------------------------------------------------------- #

def _collect_url_like(obj, out):
    """遞迴收集 JSON 裡長得像 URL 的字串欄位。"""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, str):
                if v.startswith("http") and ("aliyuncs" in v or "oss" in v or ".jpg" in v or ".mp4" in v or "m3u8" in v):
                    out.append((k, v))
            else:
                _collect_url_like(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _collect_url_like(v, out)


def run_fullres(token, did, d009_id, date):
    """對每個候選端點，用幾種 body 形狀打一遍，回報原圖 URL。"""
    candidates = []
    for ep in FULLRES_ENDPOINT_CANDIDATES:
        bodies = [
            {"did": did, "d009Id": d009_id, "d009_id": d009_id},
            {"did": did, "d009Id": d009_id},
            {"uid": did, "d009Id": d009_id},
            {"did": did, "fileId": d009_id, "fileType": "0"},
            {"did": did, "date": date} if date else {"did": did},
        ]
        for body in bodies:
            candidates.append((ep, body))

    print(f"[fullres] 探測 {len(candidates)} 組 (端點 x body)")
    for ep, body in candidates:
        url = f"{API_ORIGIN}{ep}"
        # 先試 POST JSON
        status, parsed, _ = _http_json(
            url, "POST", headers=_headers_with_token(token), body=body)
        hits = []
        _collect_url_like(parsed, hits)
        print(f"[fullres] POST {ep} body={body} -> HTTP {status} "
              f"url_hits={len(hits)}")
        for k, v in hits:
            print(f"           {k}: {v}")
        if status in (404, 405):
            # 405/404 時改試 GET + query
            qs = urllib.parse.urlencode({k: v for k, v in body.items() if isinstance(v, str)})
            status2, parsed2, _ = _http_json(
                f"{url}?{qs}", "GET", headers=_headers_with_token(token))
            hits2 = []
            _collect_url_like(parsed2, hits2)
            print(f"[fullres] GET  {ep}?{qs} -> HTTP {status2} "
                  f"url_hits={len(hits2)}")
            for k, v in hits2:
                print(f"           {k}: {v}")


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #

def main():
    ap = argparse.ArgumentParser(description="O-KAM Pro 雲端快照下載器 PoC")
    ap.add_argument("--mode", required=True,
                    choices=["thumb_cache", "events", "fullres"])
    ap.add_argument("--cache-db", default="research/private/DioCache.db")
    ap.add_argument("--out", default="research/analysis/downloads")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--token", default=os.environ.get("OKAM_TOKEN", ""))
    ap.add_argument("--did", default="")
    ap.add_argument("--date", default="")
    ap.add_argument("--d009-id", default="")
    ap.add_argument("--page-size", type=int, default=DEFAULT_PAGE_SIZE)
    ap.add_argument("--max-pages", type=int, default=100)
    args = ap.parse_args()

    if args.mode == "thumb_cache":
        run_thumb_cache(args.cache_db, args.out, args.limit)
        return

    token = args.token.strip()
    if not token:
        token = input("請貼上 Eye4 token（或設 OKAM_TOKEN）：").strip()
    if not token:
        sys.exit("需要 token（fullres/events 模式）")

    if args.mode == "events":
        if not args.did or not args.date:
            sys.exit("events 模式需要 --did 與 --date")
        run_events(token, args.did, args.date, args.page_size,
                   args.max_pages, args.out)
    elif args.mode == "fullres":
        if not args.did:
            sys.exit("fullres 模式需要 --did")
        run_fullres(token, args.did, args.d009_id, args.date)


if __name__ == "__main__":
    main()
