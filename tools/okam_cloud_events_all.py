#!/usr/bin/env python3
"""
okam_cloud_events_all.py — 下載 O-KAM Pro 雲端「所有日期」的事件快照

在 okam_cloud_photos.py（單日）之上補齊三件事：

  1. 全日期掃描：先問 /deviceEventMsg/summary/findByTimeZone/user 取得有事件的
     日期清單，再逐日列事件，不必自己猜日期範圍。
  2. 續傳與冪等：以 manifest.json 記錄每筆事件與本機檔案，重跑只補缺的；
     檔名用阿里 OSS object name（AAC..._YYYYMMDDHHMMSS.jpg），同事件不會重複存。
  3. 當個客氣的客戶端：全程單一 session、序列請求、固定間隔、429/5xx 指數退避
     並尊重 Retry-After、連續失敗即斷路停止。這不是反偵測，是避免把自家帳號
     打成風控目標；也是對廠商伺服器最基本的禮貌。

憑證只從 --config／環境變數讀取，不寫進任何輸出；日誌中的帳號會遮罩。

用法：
  python3 tools/okam_cloud_events_all.py \
      --config research/private/okam_cloud_photos.conf \
      --out    research/private/cloud_photos

  # 只抓某段時間、先看不載
  python3 tools/okam_cloud_events_all.py --config ... --since 2026-09-01 --dry-run
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

API = "https://api.eye4.cn"
GW = "https://api-gateway-2.eye4cloud.com"
TIMEZONE = "Asia/Taipei"
CLIENT = {
    "client_mark": "OKAMPRO", "oemid": "VSTC", "client_version": "3.0.35",
    "client_number": "79", "client_type": "1", "country_code": "158",
}
UA = "Dart/3.3 (dart:io)"


def _gateway_for_area(db_area) -> str:
    try:
        n = int(str(db_area).strip())
        if 1 <= n <= 9:
            return f"https://api-gateway-{n}.eye4cloud.com"
    except (TypeError, ValueError):
        pass
    return GW

OBJ_RE = re.compile(r"aliyuncs\.com/([A-Za-z0-9_]+)\.jpg")
EXPIRES_RE = re.compile(r"[?&]Expires=(\d+)")


def expires_of(url: str):
    """取出 OSS 簽章的到期時間（epoch 秒）；沒有就回 None。

    實測規律：Expires = 事件時間 + 30 天，而且事件 API 之後只會回同一條
    已死的 URL，不會重新簽發。先看 Expires 再決定要不要打，可省下註定
    403 的請求，也不會讓斷路器被過期簽名誤觸發。
    """
    m = EXPIRES_RE.search(url or "")
    return int(m.group(1)) if m else None


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def mask_account(name: str) -> str:
    if not name or "@" not in name:
        return "***"
    local, _, domain = name.partition("@")
    return f"{local[:2]}{'*' * max(1, len(local) - 2)}@{domain}"


class Pacer:
    """固定間隔 + 指數退避。序列化所有對外請求，不併發。"""

    def __init__(self, delay: float):
        self.delay = delay
        self._last = 0.0
        self.requests = 0

    def wait(self) -> None:
        gap = time.monotonic() - self._last
        if gap < self.delay:
            time.sleep(self.delay - gap)
        self._last = time.monotonic()

    def backoff(self, attempt: int, retry_after: str | None = None) -> float:
        """回傳實際等待秒數。尊重 Retry-After，否則指數退避 + 抖動。"""
        if retry_after:
            try:
                secs = float(retry_after)
            except ValueError:
                secs = 0.0
            if secs > 0:
                secs = min(secs, 120.0)
                log(f"    伺服器要求等待 {secs:.0f}s（Retry-After）")
                time.sleep(secs)
                return secs
        secs = min(60.0, (2 ** attempt) + random.uniform(0, 1.0))
        time.sleep(secs)
        return secs


class Client:
    def __init__(self, pacer: Pacer, max_retries: int = 4,
                 client_uuid: str | None = None):
        self.pacer = pacer
        self.max_retries = max_retries
        self.ctx = ssl.create_default_context()
        self.uid: int | None = None
        self.api_token = ""
        self.gw_token = ""
        self.gw = GW
        self.client_uuid = client_uuid or str(uuid.uuid4())
        self.consecutive_failures = 0

    # -- 低階請求 -----------------------------------------------------------
    def _once(self, url, method="GET", headers=None, body=None, form=False,
              timeout=30):
        h = {"User-Agent": UA, "Accept": "application/json"}
        if headers:
            h.update(headers)
        data = None
        if body is not None:
            if isinstance(body, (dict, list)):
                data = json.dumps(body).encode()
                h["Content-Type"] = "application/json"
            elif isinstance(body, str):
                data = body.encode()
                h["Content-Type"] = ("application/x-www-form-urlencoded"
                                     if form else "application/json")
        req = urllib.request.Request(url, data=data, headers=h, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout,
                                        context=self.ctx) as resp:
                return resp.status, resp.read(), dict(resp.headers)
        except urllib.error.HTTPError as e:
            return e.code, (e.read() if hasattr(e, "read") else b""), dict(e.headers)

    def request(self, url, **kw):
        """帶退避的重試包裝。回傳 (status, body, headers)；耗盡則丟例外。"""
        last = None
        for attempt in range(self.max_retries + 1):
            self.pacer.wait()
            self.pacer.requests += 1
            try:
                status, body, headers = self._once(url, **kw)
            except Exception as e:                      # 連線層錯誤
                last = e
                if attempt >= self.max_retries:
                    raise
                log(f"    連線失敗（{type(e).__name__}），退避重試 "
                    f"{attempt + 1}/{self.max_retries}")
                self.pacer.backoff(attempt)
                continue
            if status == 429 or 500 <= status < 600:
                if attempt >= self.max_retries:
                    return status, body, headers
                log(f"    HTTP {status}，退避重試 {attempt + 1}/{self.max_retries}")
                self.pacer.backoff(attempt, headers.get("Retry-After"))
                continue
            return status, body, headers
        raise RuntimeError(f"重試耗盡：{last}")

    # -- 登入 ---------------------------------------------------------------
    def login(self, user: str, password: str) -> None:
        st, b, _ = self.request(f"{API}/user/summary", method="POST",
                                body=f"name={urllib.parse.quote(user)}&oemid=VSTC",
                                form=True)
        if st != 200:
            raise RuntimeError(f"解析帳號失敗 HTTP {st}: {b[:150]!r}")
        summary = json.loads(b)
        self.uid = summary["userid"]
        self.gw = _gateway_for_area(summary.get("dbArea"))

        st, b, _ = self.request(
            f"{API}/login/token?userid={self.uid}"
            f"&password={hashlib.md5(password.encode()).hexdigest()}&type=PC")
        if st != 200:
            raise RuntimeError(f"登入失敗 HTTP {st}: {b[:150]!r}")
        self.api_token = json.loads(b)["token"]

        st, b, _ = self.request(
            f"{self.gw}/user/login/auto", method="POST",
            headers={**CLIENT, "token": self.api_token, "uid": str(self.uid),
                     "client_uuid": self.client_uuid,
                     "zone": TIMEZONE, "language": "zh_FT"},
            body={"language": "zh_FT"})
        if st != 200:
            raise RuntimeError(f"gateway 登入失敗 HTTP {st}: {b[:150]!r}")
        doc = json.loads(b)
        if doc.get("code") not in (None, 0, 200):
            raise RuntimeError(
                f"gateway 登入被拒 code={doc.get('code')} msg={doc.get('msg')}")
        self.gw_token = doc["data"]["token"]
        log(f"登入成功 uid={self.uid}（本次執行只登入這一次）")

    def _gw_headers(self):
        return {**CLIENT, "token": self.gw_token, "uid": str(self.uid),
                "client_uuid": self.client_uuid}

    # -- 業務 API -----------------------------------------------------------
    def summary(self):
        """回 [{did, summary:[{date,count}, ...]}, ...]。"""
        st, b, _ = self.request(
            f"{self.gw}/deviceEventMsg/summary/findByTimeZone/user", method="POST",
            headers=self._gw_headers(), body={"timeZone": TIMEZONE})
        if st != 200:
            raise RuntimeError(f"事件摘要失敗 HTTP {st}: {b[:150]!r}")
        j = json.loads(b)
        if j.get("code") != 200:
            raise RuntimeError(f"事件摘要業務錯誤：{j}")
        return j.get("data") or []

    def events(self, did: str, date: str):
        st, b, _ = self.request(
            f"{self.gw}/deviceEventMsg/log/findByTimeZone", method="POST",
            headers=self._gw_headers(),
            body={"did": did, "date": date, "timeZone": TIMEZONE})
        if st == 401:                       # token 過期才重新登入，不是每次
            raise TokenExpired()
        if st != 200:
            raise RuntimeError(f"列事件失敗 HTTP {st}: {b[:150]!r}")
        j = json.loads(b)
        if j.get("code") == 401:
            raise TokenExpired()
        if j.get("code") != 200:
            raise RuntimeError(f"列事件業務錯誤 date={date}: {str(j)[:150]}")
        return j.get("data") or []

    def download(self, url: str, dest: str, timeout=60) -> int:
        """下載單張 JPEG（OSS 簽名 URL，不需要登入標頭）。"""
        last = None
        for attempt in range(self.max_retries + 1):
            self.pacer.wait()
            self.pacer.requests += 1
            try:
                req = urllib.request.Request(url, headers={"User-Agent": UA})
                with urllib.request.urlopen(req, timeout=timeout,
                                            context=self.ctx) as r:
                    data = r.read()
                tmp = dest + ".part"
                with open(tmp, "wb") as f:
                    f.write(data)
                os.replace(tmp, dest)
                return len(data)
            except urllib.error.HTTPError as e:
                last = e
                if e.code in (403, 404):        # 簽名過期／物件不存在，重試無用
                    raise
                if attempt >= self.max_retries:
                    raise
                self.pacer.backoff(attempt, e.headers.get("Retry-After"))
            except Exception as e:
                last = e
                if attempt >= self.max_retries:
                    raise
                self.pacer.backoff(attempt)
        raise RuntimeError(f"下載重試耗盡：{last}")


class TokenExpired(Exception):
    pass


def cover_of(event: dict) -> str:
    """取事件封面 URL；外層沒有就退回 payload 內的同名欄位。"""
    url = (event.get("cover") or "").strip()
    if url:
        return url
    payload = event.get("payload")
    if isinstance(payload, str) and payload.strip().startswith("{"):
        try:
            url = (json.loads(payload).get("cover") or "").strip()
        except Exception:
            url = ""
    elif isinstance(payload, dict):
        url = (payload.get("cover") or "").strip()
    return url


def object_name(url: str, fallback: str) -> str:
    m = OBJ_RE.search(url)
    return m.group(1) if m else fallback


def is_jpeg(path: str) -> bool:
    try:
        with open(path, "rb") as f:
            head = f.read(3)
        return head == b"\xff\xd8\xff" and os.path.getsize(path) > 1024
    except OSError:
        return False


def load_config(path: str) -> dict:
    if not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, dict) else {}


def resolve(arg_val, env_name, cfg, key):
    if arg_val:
        return arg_val
    if os.environ.get(env_name):
        return os.environ[env_name]
    return cfg.get(key)


def main() -> int:
    ap = argparse.ArgumentParser(
        description="下載 O-KAM Pro 雲端所有日期的事件快照（自有帳號）")
    ap.add_argument("--config", default=os.environ.get(
        "OKAM_CONFIG", "research/private/okam_cloud_photos.conf"))
    ap.add_argument("--out", default="research/private/cloud_photos")
    ap.add_argument("--user")
    ap.add_argument("--password")
    ap.add_argument("--client-uuid",
                    help="client_uuid Header（預設讀 OKAM_CLIENT_UUID / 設定檔 / 隨機 UUIDv4）")
    ap.add_argument("--did", action="append", default=None,
                    help="可重複；預設抓摘要回報的所有裝置")
    ap.add_argument("--since", help="只抓 >= 此日期（YYYY-MM-DD）")
    ap.add_argument("--until", help="只抓 <= 此日期（YYYY-MM-DD）")
    ap.add_argument("--api-delay", type=float, default=1.5,
                    help="API 請求最小間隔秒數（預設 1.5）")
    ap.add_argument("--image-delay", type=float, default=0.8,
                    help="圖片下載最小間隔秒數（預設 0.8）")
    ap.add_argument("--max-retries", type=int, default=4)
    ap.add_argument("--max-consecutive-failures", type=int, default=8,
                    help="連續失敗達此數即停止（斷路器）")
    ap.add_argument("--dry-run", action="store_true", help="只列清單不下載")
    args = ap.parse_args()

    cfg = load_config(args.config)
    user = resolve(args.user, "OKAM_USER", cfg, "user")
    password = resolve(args.password, "OKAM_PASSWORD", cfg, "password")
    client_uuid = resolve(args.client_uuid, "OKAM_CLIENT_UUID", cfg, "client_uuid")
    if not user or not password:
        return print("缺少帳號/密碼：用 --config 或 OKAM_USER/OKAM_PASSWORD") or 2

    os.makedirs(args.out, exist_ok=True)
    manifest_path = os.path.join(args.out, "manifest.json")
    manifest = {"events": {}, "failed": {}}
    if os.path.isfile(manifest_path):
        try:
            with open(manifest_path, encoding="utf-8") as f:
                manifest.update(json.load(f))
        except Exception:
            log("manifest.json 無法解析，改用全新紀錄（舊檔保留為 .bak）")
            os.replace(manifest_path, manifest_path + ".bak")

    api_pacer = Pacer(args.api_delay)
    img_pacer = Pacer(args.image_delay)
    client = Client(api_pacer, args.max_retries, client_uuid=client_uuid)
    img_client = Client(img_pacer, args.max_retries, client_uuid=client_uuid)

    log(f"帳號 {mask_account(user)}｜輸出 {args.out}｜"
        f"間隔 api={args.api_delay}s image={args.image_delay}s")
    client.login(user, password)

    # 1) 有事件的日期
    devices = client.summary()
    if not devices:
        return log("摘要為空：這個帳號沒有任何雲端事件。") or 0

    wanted = set(args.did or [])
    plan: list[tuple[str, str, int]] = []
    for dev in devices:
        did = dev.get("did", "")
        if wanted and did not in wanted:
            continue
        for row in dev.get("summary", []):
            date = row.get("date", "")
            if args.since and date < args.since:
                continue
            if args.until and date > args.until:
                continue
            plan.append((did, date, int(row.get("count", 0))))
    plan.sort()
    total = sum(c for _, _, c in plan)
    log(f"規劃：{len(plan)} 個日期、{total} 筆事件（{plan[0][1]} → {plan[-1][1]}）")
    if args.dry_run:
        for did, date, count in plan:
            log(f"  {date}  {did}  {count} 筆")
        return 0

    # 2) 逐日列事件
    events: list[tuple[str, str, dict]] = []
    for did, date, count in plan:
        try:
            evs = client.events(did, date)
        except TokenExpired:
            log("token 過期，重新登入一次")
            client.login(user, password)
            evs = client.events(did, date)
        log(f"  {date}  {len(evs)}/{count} 筆")
        for e in evs:
            events.append((did, date, e))
    log(f"事件列表完成：{len(events)} 筆")

    # 3) 逐張下載
    ok = skip = fail = expired = 0
    expired_dates: dict[str, int] = {}
    for i, (did, date, e) in enumerate(events, 1):
        url = cover_of(e)
        d009 = e.get("d009_id") or f"{did}-{date}-{i}"
        if not url:
            manifest["failed"][d009] = {"reason": "no cover url", "date": date}
            fail += 1
            continue
        name = object_name(url, d009.replace("/", "_")) + ".jpg"
        dest = os.path.join(args.out, name)

        if os.path.isfile(dest) and is_jpeg(dest):
            if d009 not in manifest["events"]:
                manifest["events"][d009] = {"file": name, "date": date,
                                            "did": did, "ts": e.get("date")}
            skip += 1
            continue

        exp = expires_of(url)
        if exp is not None and exp <= time.time():
            # 簽名已過期且伺服器不會重簽 → 不浪費請求，這不是「失敗」
            expired += 1
            expired_dates[date] = expired_dates.get(date, 0) + 1
            manifest["failed"].pop(d009, None)      # 清掉前一輪留下的 403 紀錄
            manifest.setdefault("expired", {})[d009] = {
                "file": name, "date": date,
                "expired_at": time.strftime("%Y-%m-%d %H:%M:%S",
                                            time.localtime(exp)),
                "reason": "OSS 簽名過期（事件時間 +30 天），API 不重新簽發",
            }
            continue

        try:
            n = client.download(url, dest)
            if not is_jpeg(dest):
                os.replace(dest, dest + ".bad")
                raise RuntimeError("回應不是有效 JPEG")
            manifest["events"][d009] = {"file": name, "date": date, "did": did,
                                        "ts": e.get("date"), "bytes": n}
            manifest["failed"].pop(d009, None)
            ok += 1
            client.consecutive_failures = 0
            if ok % 25 == 0 or i == len(events):
                log(f"  進度 {i}/{len(events)}  新下載 {ok}  已存在 {skip}  "
                    f"簽名過期 {expired}  失敗 {fail}")
        except urllib.error.HTTPError as ex:
            fail += 1
            client.consecutive_failures += 1
            manifest["failed"][d009] = {"reason": f"HTTP {ex.code}",
                                        "date": date, "url_expired": ex.code == 403}
            log(f"  失敗 {name}: HTTP {ex.code}")
        except Exception as ex:
            fail += 1
            client.consecutive_failures += 1
            manifest["failed"][d009] = {"reason": str(ex)[:120], "date": date}
            log(f"  失敗 {name}: {ex}")

        if client.consecutive_failures >= args.max_consecutive_failures:
            log(f"連續失敗 {client.consecutive_failures} 次，停止本次執行"
                f"（避免把帳號打成風控目標）。已完成的進度都在 manifest.json。")
            break

    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    log(f"完成：新下載 {ok}、已存在 {skip}、簽名過期 {expired}、失敗 {fail}｜"
        f"HTTP 請求共 {api_pacer.requests + img_pacer.requests} 次")
    log(f"紀錄：{manifest_path}")
    if expired_dates:
        detail = "、".join(f"{d}({n})" for d, n in sorted(expired_dates.items()))
        log(f"簽名過期無法取得：{expired} 筆 → {detail}")
        log("這些事件的 OSS URL 在事件後 30 天失效，API 不會重簽，重跑無效。")
    if manifest["failed"]:
        log(f"有 {len(manifest['failed'])} 筆未完成（非過期類），重跑本程式即可續傳補齊。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
