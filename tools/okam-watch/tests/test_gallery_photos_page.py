#!/usr/bin/env python3
"""HTTP-level test for per-photo management on /gallery.

Boots the real server and drives the real forms, because the failures this
guards against are routing failures: a handler that lands in the wrong place, a
capability that is not checked, a CSRF token that is not verified. Those are
invisible to a unit test of the library, and this project has shipped four of
them already.

`build_engine` is replaced with a stub. The face pipeline is covered elsewhere
(test_gallery_samples.py, and the on-device runs); what is under test here is
the plumbing, and requiring 38 MB of ONNX weights for that would mean the test
quietly stopped running anywhere the models are missing.

Run:  .venv-face/bin/python tools/okam-watch/tests/test_gallery_photos_page.py
"""
import http.cookiejar
import json
import os
import shutil
import sys
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

FAILURES = []


def check(name, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}"
          + (f"  -- {detail}" if detail and not cond else ""))
    if not cond:
        FAILURES.append(name)


def vec(seed):
    rng = np.random.default_rng(seed)
    v = rng.normal(size=128).astype(np.float32)
    return v / np.linalg.norm(v)


class StubFace:
    def __init__(self, seed):
        self.width = 96
        self.embedding = vec(seed)
        self.aligned = np.full((112, 112, 3), seed % 255, dtype=np.uint8)
        self.box = (0, 0, 96, 96)
        self.quality = type("Q", (), {
            "ok": True, "reasons": [], "width_px": 96,
            "sharpness": 150.0, "yaw": 0.1})()


class StubEngine:
    """Accepts everything, embeds deterministically from the crop."""
    min_sharpness = 40.0

    def __init__(self, accept=True, sharpness=150.0):
        self.accept = accept
        self.sharpness = sharpness
        self._n = 0

    def process(self, image, **kw):
        if not self.accept:
            q = type("Q", (), {"ok": False, "reasons": ["face too small (20px < 48px)"],
                               "width_px": 20, "sharpness": 5.0, "yaw": 0.0})()
            f = StubFace(1)
            f.quality = q
            f.embedding = None
            return [f]
        self._n += 1
        return [StubFace(self._n + 100)]

    def embed_aligned(self, aligned):
        return vec(int(aligned[0, 0, 0]))

    def sharpness_of(self, aligned):
        return self.sharpness


class Client:
    def __init__(self, base):
        self.base = base
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar))

    def get(self, path):
        try:
            with self.opener.open(self.base + path, timeout=20) as r:
                return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode("utf-8", "replace")

    def post(self, path, fields):
        body = urllib.parse.urlencode(fields, doseq=True).encode()
        req = urllib.request.Request(self.base + path, data=body)
        try:
            with self.opener.open(req, timeout=60) as r:
                return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode("utf-8", "replace")

    def post_file(self, path, fields, filename, data):
        boundary = uuid.uuid4().hex
        parts = []
        for k, v in fields.items():
            parts.append(f"--{boundary}\r\nContent-Disposition: form-data; "
                         f'name="{k}"\r\n\r\n{v}\r\n'.encode())
        parts.append(f"--{boundary}\r\nContent-Disposition: form-data; "
                     f'name="photo"; filename="{filename}"\r\n'
                     f"Content-Type: image/jpeg\r\n\r\n".encode())
        parts.append(data)
        parts.append(f"\r\n--{boundary}--\r\n".encode())
        body = b"".join(parts)
        req = urllib.request.Request(
            self.base + path, data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        try:
            with self.opener.open(req, timeout=120) as r:
                return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode("utf-8", "replace")

    def csrf(self, path):
        _s, html = self.get(path)
        marker = 'name="csrf" value="'
        i = html.find(marker)
        return html[i + len(marker):html.find('"', i + len(marker))] if i >= 0 else ""

    def login(self, user, password):
        token = self.csrf("/login")
        return self.post("/login", {"username": user, "password": password,
                                    "csrf": token})


def jpeg_bytes(seed=7):
    import cv2
    img = np.full((120, 120, 3), seed, dtype=np.uint8)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    return buf.tobytes()


def main() -> int:
    from lib import accounts as acc
    from lib import webui
    from lib.config import load_config, resolve_paths

    tmp = Path(tempfile.mkdtemp(prefix="okam-photos-"))
    try:
        config_path = tmp / "config.json"
        config_path.write_text(json.dumps({"paths": {
            "gallery": "state/gallery", "store": "state/events.db",
            "captures": "state/captures"}, "notify": {}}))
        config = resolve_paths(load_config(config_path))
        config["_config_path"] = str(config_path)
        (tmp / "state/gallery").mkdir(parents=True)
        accounts_path = tmp / "state/accounts.json"

        store = acc.AccountStore(accounts_path)
        store.add("boss", "boss-pass-12345", role="admin")
        store.add("kid", "kid-pass-12345", role="viewer")
        store.save()

        # Seed one person with two samples, one of them without a crop (the
        # shape a format-1 migration produces).
        from lib.gallery import Gallery, Person, Sample
        g = Gallery(tmp / "state/gallery")
        p = Person(person_id="alice", name="愛麗絲", consented_at="2026-09-01",
                   consent_method="written", consent_scope="臉部用於門口辨別")
        p.samples.append(Sample(sample_id="s1", source="upload:a.jpg",
                                added_at="2026-09-01T10:00:00",
                                embedding=vec(1), width_px=96, sharpness=150.0))
        p.samples.append(Sample(sample_id="s2", source="upload:b.jpg",
                                added_at="2026-09-01T10:00:00",
                                embedding=vec(2), width_px=80, sharpness=90.0))
        (tmp / "state/gallery/samples/alice").mkdir(parents=True, exist_ok=True)
        import cv2
        crop = np.full((112, 112, 3), 3, dtype=np.uint8)
        cv2.imwrite(str(tmp / "state/gallery/samples/alice/s1.jpg"), crop)
        p.samples[0].asset = "samples/alice/s1.jpg"
        g.people["alice"] = p
        g.save()

        # ---- server with a stubbed engine --------------------------------
        engine_box = {"engine": StubEngine()}
        real_build = webui.build_engine
        webui.build_engine = lambda cfg: engine_box["engine"]
        try:
            ctx = webui.Ctx(config)
            server = webui.Server(("127.0.0.1", 0), webui.Handler, ctx)
            port = server.server_address[1]
            threading.Thread(target=server.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{port}"
            print(f"  server on {base}")

            # ---- permissions --------------------------------------------
            kid = Client(base)
            kid.login("kid", "kid-pass-12345")
            token = kid.csrf("/gallery")
            status, html = kid.post("/gallery/alice/photos/s1/delete",
                                    {"csrf": token})
            check("viewer 不能刪照片", status == 403, f"status={status}")
            check("viewer 的刪除沒有生效",
                  Gallery.load(tmp / "state/gallery").people["alice"].sample("s1")
                  is not None)
            status, _ = kid.post_file("/gallery/alice/photos/add",
                                      {"csrf": token}, "x.jpg", jpeg_bytes())
            check("viewer 不能加照片", status == 403, f"status={status}")
            status, _ = kid.post("/gallery/alice/retrain", {"csrf": token})
            check("viewer 不能重新訓練", status == 403, f"status={status}")

            boss = Client(base)
            status, html = boss.login("boss", "boss-pass-12345")
            check("boss 登入成功", status in (200, 303) and "登出" in html,
                  f"status={status}")

            # ---- the page shows the photos -------------------------------
            status, html = boss.get("/gallery")
            check("名單頁開得起來", status == 200, f"status={status}")
            check("頁面列出兩張照片", html.count('name="csrf"') >= 3)
            check("照片的媒體 URL 有出現", "/media/samples/alice/s1.jpg" in html)
            check("沒有裁切的樣本有標示", "無裁切" in html)
            check("有加照片的表單", "/gallery/alice/photos/add" in html)
            check("有重新訓練的按鈕", "/gallery/alice/retrain" in html)
            check("頁面說明照片數與模板數", "2 張照片" in html)

            # ---- the crop really is served -------------------------------
            status, _ = boss.get("/media/samples/alice/s1.jpg")
            check("裁切圖真的載得到", status == 200, f"status={status}")
            status, _ = boss.get("/media/samples/alice/nope.jpg")
            check("不存在的裁切回 404", status == 404, f"status={status}")

            # ---- CSRF ----------------------------------------------------
            status, _ = boss.post("/gallery/alice/photos/s1/delete",
                                  {"csrf": "bogus"})
            check("錯誤的 CSRF 被拒絕", status == 400, f"status={status}")
            check("CSRF 失敗時沒有刪掉",
                  Gallery.load(tmp / "state/gallery").people["alice"].sample("s1")
                  is not None)

            # ---- add -----------------------------------------------------
            token = boss.csrf("/gallery")
            status, html = boss.post_file("/gallery/alice/photos/add",
                                          {"csrf": token}, "new.jpg", jpeg_bytes(9))
            check("加照片回 200", status == 200, f"status={status}")
            g2 = Gallery.load(tmp / "state/gallery")
            check("樣本變成 3 張", len(g2.people["alice"].samples) == 3,
                  str(len(g2.people["alice"].samples)))
            new_samples = [s for s in g2.people["alice"].samples
                           if s.source.startswith("upload:new")]
            check("新照片有記錄來源", len(new_samples) == 1,
                  str([s.source for s in g2.people["alice"].samples]))
            check("新照片有保留裁切",
                  bool(new_samples and new_samples[0].asset),
                  str(new_samples[0].asset if new_samples else "none"))
            check("裁切檔真的寫到磁碟",
                  bool(new_samples) and
                  (tmp / "state/gallery" / new_samples[0].asset).is_file())
            check("回應說明重新訓練結果", "重新訓練後" in html, html[:200])

            # ---- replace -------------------------------------------------
            target = new_samples[0].sample_id
            token = boss.csrf("/gallery")
            status, html = boss.post_file(
                f"/gallery/alice/photos/{target}/replace",
                {"csrf": token}, "swapped.jpg", jpeg_bytes(11))
            check("換照片回 200", status == 200, f"status={status}")
            g3 = Gallery.load(tmp / "state/gallery")
            same = g3.people["alice"].sample(target)
            check("換照片後 sample_id 不變", same is not None)
            check("換照片後來源更新",
                  same is not None and same.source.endswith("swapped.jpg"),
                  same.source if same else "gone")

            # ---- the gate refusing an upload -----------------------------
            engine_box["engine"] = StubEngine(accept=False)
            before = len(Gallery.load(tmp / "state/gallery").people["alice"].samples)
            token = boss.csrf("/gallery")
            status, html = boss.post_file("/gallery/alice/photos/add",
                                          {"csrf": token}, "bad.jpg", jpeg_bytes(13))
            check("閘門拒絕時回 400", status == 400, f"status={status}")
            check("被拒絕的照片沒有入庫",
                  len(Gallery.load(tmp / "state/gallery").people["alice"].samples)
                  == before)
            check("被拒絕時說出原因", "品質閘門" in html, html[:200])
            engine_box["engine"] = StubEngine()

            # ---- delete --------------------------------------------------
            token = boss.csrf("/gallery")
            asset = Gallery.load(tmp / "state/gallery").people["alice"].sample(target).asset
            status, html = boss.post(f"/gallery/alice/photos/{target}/delete",
                                     {"csrf": token})
            check("刪照片回 200", status == 200, f"status={status}")
            check("樣本真的少了",
                  Gallery.load(tmp / "state/gallery").people["alice"].sample(target)
                  is None)
            check("裁切檔也一起刪掉",
                  not (tmp / "state/gallery" / asset).is_file())
            check("回應說明剩下幾個模板", "剩下" in html, html[:200])

            # ---- retrain keeps what has no crop --------------------------
            token = boss.csrf("/gallery")
            status, html = boss.post("/gallery/alice/retrain", {"csrf": token})
            check("重新訓練回 200", status == 200, f"status={status}")
            g4 = Gallery.load(tmp / "state/gallery")
            check("沒有裁切的那張仍在", g4.people["alice"].sample("s2") is not None)
            check("沒有裁切的那張仍可用", g4.people["alice"].sample("s2").usable)
            check("回應說明有幾張沒有裁切", "沒有保留裁切" in html, html[:300])

            # ---- unknown person / sample ---------------------------------
            token = boss.csrf("/gallery")
            status, _ = boss.post("/gallery/nobody/retrain", {"csrf": token})
            check("不存在的人回 404", status == 404, f"status={status}")
            status, _ = boss.post("/gallery/alice/photos/nosuch/delete",
                                  {"csrf": token})
            check("不存在的照片回 404", status == 404, f"status={status}")
            status, _ = boss.post("/gallery/alice/photos/s1/nonsense",
                                  {"csrf": token})
            check("不認識的動詞回 404", status == 404, f"status={status}")

            # ---- the ordinary consent routes still work ------------------
            token = boss.csrf("/gallery")
            status, html = boss.post("/gallery/alice/withdraw",
                                     {"csrf": token, "reason": "本人要求"})
            check("撤回同意沒有被新路由搶走", status == 200 and "撤回" in html,
                  f"status={status}")
            check("撤回同意真的生效",
                  bool(Gallery.load(tmp / "state/gallery").people["alice"]
                       .consent_withdrawn_at))
            token = boss.csrf("/gallery")
            status, _ = boss.post("/gallery/alice/consent",
                                  {"csrf": token, "consent_method": "written",
                                   "consent_scope": "臉部用於門口辨別"})
            check("同意編輯沒有被搶走", status == 200, f"status={status}")

            # ---- audit ---------------------------------------------------
            import sqlite3
            conn = sqlite3.connect(tmp / "state/events.db")
            conn.row_factory = sqlite3.Row
            rows = [dict(r) for r in conn.execute("SELECT * FROM audit")]
            conn.close()
            actions = [r["action"] for r in rows]
            for want in ("photos_added", "photo_deleted", "photo_replaced",
                         "retrained", "withdraw"):
                check(f"稽核有 {want}", want in actions, str(sorted(set(actions))))
            blob = json.dumps(rows, ensure_ascii=False)
            check("稽核沒有記錄任何向量", "embedding" not in blob.lower(), blob[:200])

            server.shutdown()
        finally:
            webui.build_engine = real_build
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    if FAILURES:
        print(f"FAILED ({len(FAILURES)}): " + "; ".join(FAILURES))
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
