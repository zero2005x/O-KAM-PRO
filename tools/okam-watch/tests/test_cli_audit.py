#!/usr/bin/env python3
"""Every CLI action that changes something must leave an audit entry.

Why this exists
---------------
The web interface audited its account changes; the CLI audited nothing. So
`user add evil --admin`, use it, `user remove evil` over SSH left the audit
page completely silent -- demonstrated, not theorised, while verifying the
account page on the Pi. An accountability log that covers only the interface
is worse than none, because it looks complete.

The check is a table of actions rather than a spot check: a new mutating
action that forgets to audit must make this fail, not go unnoticed.

The same gap existed for the watchlist and for the notification channels --
`gallery --withdraw`, `gallery --purge`, `enroll` and `setup` all changed
things silently. `--purge` is the sharpest case: it destroys the consent
record, so the audit entry it leaves behind is the only remaining evidence
that the person ever consented at all.
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PY = sys.executable

FAILURES = []


def check(name, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}"
          + (f"  -- {detail}" if detail and not cond else ""))
    if not cond:
        FAILURES.append(name)


def run(config, *args, **kwargs):
    env = dict(os.environ, OKAM_WATCH_CONFIG=str(config))
    return subprocess.run([PY, str(ROOT / "okam-watch"), *args],
                          capture_output=True, text=True, env=env, **kwargs)


def make_gallery(state, person_id="p-test", name="測試者"):
    """A watchlist with one person in it, written the way Gallery.save does.

    Built by hand rather than through `enroll` so the withdraw/restore/purge
    checks do not depend on a face image or on the quality gate -- those are
    covered separately, by the real enroll run below.
    """
    import numpy as np
    gallery = state / "gallery"
    gallery.mkdir(parents=True, exist_ok=True)
    (gallery / "gallery.json").write_text(json.dumps({
        "version": 1,
        "people": [{
            "person_id": person_id, "name": name,
            "consented_at": "2026-09-01",
            "consent_note": "書面同意，供居家安全辨識使用",
            "created_at": "2026-09-01T10:00:00",
            "sources": ["file:a.jpg"],
            "consent_method": "written",
            "consent_scope": "門鈴攝影機的即時辨識與事件記錄",
            "consent_revocable": True,
            "consent_witness": "王小明",
            "consent_document": "consent-2026-09-01.pdf",
            "consent_withdrawn_at": "",
        }],
    }, ensure_ascii=False), encoding="utf-8")
    np.savez(gallery / "embeddings.npz",
             **{person_id: np.zeros((2, 128), dtype=np.float32)})
    return person_id


def find_face_image():
    """A real face photo already in the checkout, or None.

    research/face-bench/imgs is downloaded material and gitignored, so it is
    present on a development machine and absent elsewhere. The enroll check
    skips loudly when it is missing rather than pretending to have run.
    """
    root = ROOT.parents[1]
    for candidate in (root / "research/face-bench/imgs/obama.jpg",
                      root / "research/face-bench/imgs/obama2.jpg",
                      root / "research/face-bench/imgs/biden.jpg"):
        if candidate.is_file():
            return candidate
    return None


def find_models():
    """Where the ONNX models are on this machine, or None."""
    root = ROOT.parents[1]
    for candidate in (root / "research/face-bench/models",
                      Path.home() / "okam-watch/models"):
        if (candidate / "yunet_2023mar.onnx").is_file():
            return candidate
    return None


def audit_rows(db):
    import sqlite3
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute("SELECT * FROM audit")]
    except sqlite3.OperationalError:
        return []
    finally:
        conn.close()


def main():
    # The real config.json is gitignored and may hold live notification
    # credentials. An earlier version of this test drove the setup wizard with
    # OKAM_WATCH_CONFIG set, and the wizard ignored the variable and wrote its
    # test values into the real file. Fingerprinted here so it can never happen
    # again unnoticed.
    real_config = ROOT / "config.json"
    real_before = (real_config.read_bytes()
                   if real_config.is_file() else None)

    tmp = Path(tempfile.mkdtemp(prefix="okam-cli-audit-"))
    state = tmp / "state"
    (state / "gallery" / "crops").mkdir(parents=True)
    config = tmp / "config.json"
    config.write_text(json.dumps({"paths": {
        "gallery": str(state / "gallery"),
        "store": str(state / "events.db"),
        "captures": str(state / "captures")}}))
    db = state / "events.db"

    # A second administrator, so the last-manager guard has something to fall
    # back on and does not block the changes being measured. The guard itself
    # is covered in test_users_page.py.
    run(config, "user", "add", "keeper", "--admin", "--generate",
        "--no-must-change")

    # Each entry: (label, argv, the audit action it must produce)
    # `--generate` everywhere so nothing prompts for a password.
    steps = [
        ("user add", ("user", "add", "alice", "--admin", "--generate",
                      "--no-must-change"), "account_created"),
        ("user email", ("user", "email", "alice", "alice@example.com"),
         "email_set"),
        ("user email --clear", ("user", "email", "alice", "--clear"),
         "email_set"),
        ("user caps", ("user", "caps", "alice", "--capability", "view.faces",
                       "--capability", "view.events"), "capabilities_changed"),
        ("user role", ("user", "role", "alice", "--role", "operator"),
         "capabilities_changed"),
        ("user passwd", ("user", "passwd", "alice", "--generate"),
         "password_reset"),
        ("user must-change", ("user", "must-change", "alice"),
         "must_change_set"),
        ("user rename", ("user", "rename", "alice", "--new-name", "alice2"),
         "account_renamed"),
        ("user remove", ("user", "remove", "alice2"), "account_removed"),
    ]
    try:
        for label, argv, want in steps:
            before = len(audit_rows(db))
            result = run(config, *argv)
            if result.returncode != 0:
                check(f"{label} 執行成功", False,
                      f"exit={result.returncode} {result.stderr.strip()[:120]}")
                continue
            rows = audit_rows(db)
            added = rows[before:]
            actions = [r.get("action") for r in added]
            check(f"{label} 留下稽核", want in actions,
                  f"新增了 {actions}，預期含 {want}")

        # ---- watchlist ---------------------------------------------------
        # A second person, so purge can be exercised without emptying the list.
        pid = make_gallery(state)

        for label, argv, want in (
                ("gallery --withdraw",
                 ("gallery", "--withdraw", pid, "--reason", "本人要求停止"),
                 "withdraw"),
                ("gallery --restore",
                 ("gallery", "--restore", pid), "restore"),
                ("gallery --purge",
                 ("gallery", "--purge", pid, "--yes"), "purge")):
            before = len(audit_rows(db))
            result = run(config, *argv)
            if result.returncode != 0:
                check(f"{label} 執行成功", False,
                      f"exit={result.returncode} {result.stderr.strip()[:120]}")
                continue
            rows = audit_rows(db)
            added = rows[before:]
            check(f"{label} 留下稽核", want in [r.get("action") for r in added],
                  f"新增了 {[r.get('action') for r in added]}，預期含 {want}")
            if want == "withdraw" and added:
                check("撤回同意記下了時間",
                      bool(json.loads(added[-1].get("after") or "{}").get(
                          "consent_withdrawn_at")),
                      added[-1].get("after"))
            if want == "purge" and added:
                # The purge destroyed the record; the audit entry must still
                # say what was destroyed, or the deletion is unattributable.
                kept = json.loads(added[-1].get("before") or "{}")
                check("清除後稽核仍保有同意紀錄",
                      kept.get("consented_at") == "2026-09-01"
                      and kept.get("consent_method") == "written"
                      and kept.get("consent_scope", "").startswith("門鈴"),
                      json.dumps(kept, ensure_ascii=False))

        # ---- enroll (needs a real face and the models) --------------------
        face, models = find_face_image(), find_models()
        if face is None or models is None:
            print(f"  SKIP  enroll 留下稽核  -- 需要真實臉部圖與 ONNX 模型"
                  f"（圖={face}，模型={models}）")
        else:
            (tmp / "config.json").write_text(json.dumps({"paths": {
                "gallery": str(state / "gallery"),
                "store": str(state / "events.db"),
                "captures": str(state / "captures"),
                "models": str(models)}}))
            before = len(audit_rows(db))
            result = run(config, "enroll", "--name", "入庫測試",
                         "--image", str(face),
                         "--consented-at", "2026-09-01",
                         "--consent", "本人同意提供照片供居家安全辨識使用",
                         "--consent-method", "written",
                         "--consent-scope", "門鈴攝影機的即時辨識")
            rows = audit_rows(db)
            added = rows[before:]
            check("enroll 留下稽核",
                  "enroll" in [r.get("action") for r in added],
                  f"exit={result.returncode}, 新增了 "
                  f"{[r.get('action') for r in added]} "
                  f"{result.stderr.strip()[:100]}")
            if added:
                after = json.loads(added[-1].get("after") or "{}")
                check("入庫稽核記下同意方式與範圍",
                      after.get("consent_method") == "written"
                      and "辨識" in after.get("consent_scope", ""),
                      json.dumps(after, ensure_ascii=False))

        # ---- notification channels ---------------------------------------
        # A stand-in for ntfy, so the wizard's "test before saving" step really
        # succeeds -- without it the config is deliberately not written and
        # there would be nothing to audit.
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        import threading

        class Sink(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"ok")

            def log_message(self, *_a):
                pass

        sink = ThreadingHTTPServer(("127.0.0.1", 0), Sink)
        threading.Thread(target=sink.serve_forever, daemon=True).start()
        sink_url = f"http://127.0.0.1:{sink.server_address[1]}"

        secret_token = "7000000000:AAFfake-token-for-testing-only"
        smtp_password = "hunter2-not-a-real-password"
        (tmp / "config.json").write_text(json.dumps({
            "paths": {"gallery": str(state / "gallery"),
                      "store": str(state / "events.db"),
                      "captures": str(state / "captures")},
            "notify": {"ntfy": {"server": sink_url, "topic": ""},
                       "telegram": {"token": "", "chat_id": ""},
                       "email": {"smtp_host": "", "password": ""}}}))

        # The wizard's prompt order: ntfy topic, telegram token (secret),
        # SMTP host, then the rest of the SMTP block once a host is given.
        answers = "\n".join([
            "audit-topic",          # ntfy topic
            secret_token,           # telegram bot token  -> getpass
            "smtp.example.com",     # SMTP host
            "587",                  # port
            "starttls",             # security
            "alerts@example.com",   # user
            smtp_password,          # smtp password       -> getpass
            "alerts@example.com",   # from
            "owner@example.com",    # to
        ]) + "\n"
        before = len(audit_rows(db))
        result = run(config, "setup", input=answers)
        rows = audit_rows(db)
        added = rows[before:]
        check("setup 留下稽核",
              "channel" in [r.get("action") for r in added],
              f"exit={result.returncode}, 新增了 "
              f"{[r.get('action') for r in added]} {result.stdout[-200:]}")
        if added:
            blob = json.dumps(added, ensure_ascii=False)
            check("稽核沒有記錄 telegram token", secret_token not in blob)
            check("稽核沒有記錄 SMTP 密碼", smtp_password not in blob)
            check("但記下了憑證是否已設定",
                  "<redacted>" in blob, blob[:300])
        # Written to the file OKAM_WATCH_CONFIG names, not to the default.
        # This is the assertion that would have caught the wizard ignoring the
        # variable: it read the temp file and wrote the default one.
        written = json.loads((tmp / "config.json").read_text())
        check("設定寫入 OKAM_WATCH_CONFIG 指定的檔案",
              written.get("notify", {}).get("ntfy", {}).get("topic")
              == "audit-topic",
              json.dumps(written.get("notify"), ensure_ascii=False)[:200])
        check("備份與網頁路徑一致（帶時間戳）",
              any(f.name.startswith("config.json.bak-")
                  for f in tmp.iterdir()),
              str([f.name for f in tmp.iterdir()]))

        # Read-only actions must NOT write audit rows: a log full of "someone
        # listed the users" hides the entries that matter.
        for label, argv in (("user list", ("user", "list")),
                            ("user show", ("user", "show", "alice2")),
                            ("user roles", ("user", "roles")),
                            ("explain", ("explain",))):
            before = len(audit_rows(db))
            run(config, *argv)
            check(f"{label} 不寫稽核", len(audit_rows(db)) == before,
                  f"多了 {len(audit_rows(db)) - before} 筆")

        rows = audit_rows(db)
        actors = {r.get("actor") for r in rows}
        check("操作者記的是跑指令的 OS 使用者",
              all(a.startswith("cli:") for a in actors), str(actors))
        check("來源標示為本機", all(r.get("ip") == "local" for r in rows),
              str({r.get("ip") for r in rows}))

        # A generated password must never reach the log.
        import re
        blob = json.dumps(rows, ensure_ascii=False)
        check("稽核沒有記錄任何密碼", not re.search(r"\b[a-z]+(-[a-z]+){4}-\d+\b", blob),
              blob[:200])
    finally:
        real_after = (real_config.read_bytes()
                      if real_config.is_file() else None)
        changed = real_after != real_before
        check("測試沒有動到真正的 config.json", not changed,
              "真實設定檔被測試改寫了")
        if changed:
            # Put it back. Checking after the damage is not enough on its own:
            # the point of the check is to catch a regression in the command
            # under test, and catching it must not cost the developer their
            # notification credentials. The backup the command itself wrote is
            # the source, since it is by definition the pre-change content.
            restored = False
            for candidate in sorted(real_config.parent.glob("config.json.bak-*"),
                                    reverse=True):
                try:
                    real_config.write_bytes(candidate.read_bytes())
                    candidate.unlink()
                    restored = True
                    break
                except OSError:
                    continue
            print(f"  {'已自動還原' if restored else '無法自動還原'} {real_config}")
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    if FAILURES:
        print(f"FAILED ({len(FAILURES)}): " + "; ".join(FAILURES))
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
