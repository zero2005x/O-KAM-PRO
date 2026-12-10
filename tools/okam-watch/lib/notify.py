#!/usr/bin/env python3
"""Tiered notification: immediate pushes, and one digest per day.

Three channels, deliberately unequal:

* **immediate** -- an anomaly the rules did not suppress: a stranger at any
  hour, or anyone at all during the forbidden window. Goes out the moment it
  happens, because that is the case worth waking up for.
* **digest** -- everything else that the rules did not suppress, batched. At
  ~37 events/day a per-event push would be ignored within a week.

Channels: ntfy, Telegram, and SMTP. All configured channels fire; one failing
does not stop the others, and every result is recorded so `explain` can show
what would actually go out.

Nothing here sends unless a channel is configured AND `dry_run` is false, so
the whole pipeline can be exercised end to end without spamming anyone.
"""
from __future__ import annotations

import datetime as dt
import json
import smtplib
import ssl
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path

TIMEOUT = 20


@dataclass
class NotifyResult:
    channel: str
    ok: bool
    detail: str = ""


def _csv(value) -> list[str]:
    """Accept a list, or a comma-separated string from the config file."""
    if not value:
        return []
    if isinstance(value, str):
        return [p.strip() for p in value.split(",") if p.strip()]
    return [str(p).strip() for p in value if str(p).strip()]


class Notifier:
    def __init__(self, config: dict, *, dry_run: bool = False) -> None:
        self.cfg = config or {}
        self.dry_run = dry_run
        self.sent: list[NotifyResult] = []

    # -- channels ----------------------------------------------------------
    def _ntfy(self, title: str, message: str, image: bytes | None,
              priority: str | None = None, tags: str | None = None) -> NotifyResult:
        cfg = self.cfg.get("ntfy", {}) or {}
        topic = cfg.get("topic")
        if not topic:
            return NotifyResult("ntfy", False, "no topic configured")
        if self.dry_run:
            return NotifyResult("ntfy", True,
                                f"DRY RUN: would POST {len(image or b'')}B image, "
                                f"title={title!r}")

        url = f"{cfg.get('server', 'https://ntfy.sh').rstrip('/')}/{topic}"
        req = urllib.request.Request(url, data=image or b"", method="POST")
        req.add_header("Title", urllib.parse.quote(title))
        req.add_header("Message", urllib.parse.quote(message))
        if priority:
            req.add_header("Priority", priority)
        if tags:
            req.add_header("Tags", tags)
        if image:
            req.add_header("Filename", "event.jpg")
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                return NotifyResult("ntfy", resp.status == 200, f"HTTP {resp.status}")
        except (urllib.error.URLError, OSError) as exc:
            return NotifyResult("ntfy", False, f"{type(exc).__name__}: {exc}")

    def _telegram(self, caption: str, image: bytes | None) -> NotifyResult:
        cfg = self.cfg.get("telegram", {}) or {}
        token, chat_id = cfg.get("token"), cfg.get("chat_id")
        if not (token and chat_id):
            return NotifyResult("telegram", False, "no token/chat_id configured")
        # sendPhoto needs a photo. Without one Telegram answers
        # "400 Bad Request" and says nothing about which parameter is missing,
        # so a text-only notification -- the digest, the unreachable alert, a
        # login notice -- simply failed. The image case was the one that got
        # tested, because event alerts are the ones with a picture.
        method = "sendPhoto" if image else "sendMessage"
        if self.dry_run:
            return NotifyResult("telegram", True,
                                f"DRY RUN: would {method}, "
                                f"text={caption[:60]!r}")

        boundary = "okamwatch"
        body = bytearray()
        body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"chat_id\"\r\n\r\n"
                 f"{chat_id}\r\n").encode()
        # sendPhoto calls the field "caption"; sendMessage calls it "text".
        field = "caption" if image else "text"
        body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{field}\"\r\n\r\n"
                 f"{caption}\r\n").encode()
        if image:
            body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"photo\";"
                     f" filename=\"event.jpg\"\r\nContent-Type: image/jpeg\r\n\r\n").encode()
            body += image + b"\r\n"
        body += f"--{boundary}--\r\n".encode()

        req = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/{method}",
            data=bytes(body),
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                payload = json.loads(resp.read().decode("utf-8", "replace"))
                return NotifyResult("telegram", bool(payload.get("ok")),
                                    "ok" if payload.get("ok") else str(payload)[:120])
        except (urllib.error.URLError, OSError, ValueError) as exc:
            return NotifyResult("telegram", False, f"{type(exc).__name__}: {exc}")

    # -- public API --------------------------------------------------------
    def _smtp(self, subject: str, body: str, image: bytes | None) -> NotifyResult:
        """Send one message over SMTP, with the event photo attached.

        Deliberately plain: no HTML, no tracking, no third party. The point of
        an email channel here is that it keeps working when a push service does
        not, so it depends on nothing but a mail server and a password.

        STARTTLS is used whenever the server offers it. `smtp_security` can
        force `ssl` (implicit TLS, usually port 465) or `none`, but `none` has
        to be asked for explicitly -- silently sending a password in the clear
        because a server did not advertise STARTTLS is not a thing this should
        ever do by accident.
        """
        cfg = self.cfg.get("email", {}) or {}
        host = cfg.get("smtp_host")
        sender = cfg.get("from") or cfg.get("user")
        recipients = _csv(cfg.get("to"))
        if not (host and sender and recipients):
            return NotifyResult("email", False,
                                "smtp_host, from and to are all required")
        if self.dry_run:
            return NotifyResult(
                "email", True,
                f"DRY RUN: would send {subject!r} to {', '.join(recipients)} "
                f"via {host}:{cfg.get('smtp_port', 587)}"
                + (f" with {len(image)}B attachment" if image else ""))

        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = sender
        msg["To"] = ", ".join(recipients)
        msg.set_content(body)
        if image:
            msg.add_attachment(image, maintype="image", subtype="jpeg",
                               filename="event.jpg")

        port = int(cfg.get("smtp_port", 587))
        user = cfg.get("user") or sender
        password = cfg.get("password") or ""
        security = str(cfg.get("smtp_security", "starttls")).lower()
        context = ssl.create_default_context()

        try:
            if security in ("ssl", "tls", "implicit"):
                with smtplib.SMTP_SSL(host, port, timeout=TIMEOUT,
                                      context=context) as server:
                    if password:
                        server.login(user, password)
                    server.send_message(msg)
            else:
                with smtplib.SMTP(host, port, timeout=TIMEOUT) as server:
                    server.ehlo()
                    if security == "starttls":
                        if not server.has_extn("starttls"):
                            return NotifyResult(
                                "email", False,
                                f"{host}:{port} does not offer STARTTLS; refusing to "
                                f"send credentials in the clear. Set "
                                f"smtp_security=ssl if the server wants implicit TLS.")
                        server.starttls(context=context)
                        server.ehlo()
                    elif security != "none":
                        return NotifyResult("email", False,
                                            f"unknown smtp_security {security!r}")
                    if password:
                        server.login(user, password)
                    server.send_message(msg)
        except smtplib.SMTPException as exc:
            return NotifyResult("email", False, f"{type(exc).__name__}: {exc}")
        except (OSError, ssl.SSLError) as exc:
            return NotifyResult("email", False, f"{type(exc).__name__}: {exc}")
        return NotifyResult("email", True,
                            f"sent to {len(recipients)} recipient(s) via {host}:{port}")

    def send_immediate(self, title: str, message: str, image: bytes | None) -> list[NotifyResult]:
        results = [
            self._ntfy(title, message, image, priority="high", tags="rotating_light"),
            self._telegram(f"{title}\n{message}", image),
            self._smtp(title, message, image),
        ]
        self.sent.extend(results)
        return results

    def send_digest(self, subject: str, body: str, attachment: bytes | None = None) -> list[NotifyResult]:
        """Digest goes out at normal priority: it is information, not an alarm."""
        results = [
            self._ntfy(subject, body[:900], attachment, priority="low", tags="page_facing_up"),
            self._telegram(f"{subject}\n\n{body[:900]}", attachment),
            self._smtp(subject, body, attachment),
        ]
        self.sent.extend(results)
        return results

    @property
    def configured(self) -> bool:
        ntfy = bool((self.cfg.get("ntfy") or {}).get("topic"))
        tg = self.cfg.get("telegram") or {}
        em = self.cfg.get("email") or {}
        return (ntfy
                or bool(tg.get("token") and tg.get("chat_id"))
                or bool(em.get("smtp_host") and (em.get("from") or em.get("user"))
                        and _csv(em.get("to"))))

    def channel_status(self) -> list[tuple[str, str]]:
        """(channel, state) for each configured channel -- used by `explain`."""
        ntfy = self.cfg.get("ntfy") or {}
        tg = self.cfg.get("telegram") or {}
        em = self.cfg.get("email") or {}
        return [
            ("ntfy", f"topic={ntfy['topic']}" if ntfy.get("topic") else "not configured"),
            ("telegram", "configured" if (tg.get("token") and tg.get("chat_id"))
             else "not configured"),
            ("email", (f"{em.get('from') or em.get('user')} -> {', '.join(_csv(em.get('to')))}"
                       f" via {em.get('smtp_host')}:{em.get('smtp_port', 587)}")
             if (em.get("smtp_host") and _csv(em.get("to"))) else "not configured"),
        ]


class ReachabilityAlert:
    """Decide when an unreachable camera is worth telling someone about.

    A doorbell camera is battery powered and event driven. Being unreachable is
    *normal* -- it sleeps, it runs out of charge, it refuses a session after
    heavy use. The project measured all three. So this cannot alert per
    failure: it would produce a message every poll and be muted within a day,
    taking the real alerts with it.

    The rule is therefore: after `consecutive_failures` in a row, alert; then
    at most once per calendar day for as long as the outage lasts.

    The failure that matters is the one nobody notices -- a camera that has
    been dead for a week looks exactly like a quiet week. One message a day is
    cheap enough to keep, and enough to break that silence.
    """

    def __init__(self, *, consecutive_failures: int = 3) -> None:
        self.consecutive_failures = max(1, int(consecutive_failures))
        self._streak = 0
        self._last_alert_day: dt.date | None = None
        self._alerted_at: dt.datetime | None = None

    def record_failure(self, now: dt.datetime | None = None) -> bool:
        """Count a failure. True means 'send the alert now'."""
        now = now or dt.datetime.now()
        self._streak += 1
        if self._streak < self.consecutive_failures:
            return False
        if self._last_alert_day == now.date():
            return False
        self._last_alert_day = now.date()
        self._alerted_at = now
        return True

    def record_success(self, now: dt.datetime | None = None) -> bool:
        """Count a success. True means 'the outage just ended'."""
        was_down = self._streak >= self.consecutive_failures
        self._streak = 0
        self._last_alert_day = None
        recovered = was_down and self._alerted_at is not None
        self._alerted_at = None
        return recovered

    @property
    def streak(self) -> int:
        return self._streak


def build_digest(events: list, *, day: str) -> tuple[str, str]:
    """Turn pending events into (subject, body).

    Strangers are grouped by count rather than listed one by one: the reader
    wants to know "how many unknown faces, at what times", not to scroll 37
    near-identical crops.
    """
    strangers = [e for e in events if e.identity == "unknown"]
    ambiguous = [e for e in events if e.identity == "ambiguous"]
    known = [e for e in events if e.identity == "known"]
    # Events the cloud reported but that were already too old to photograph.
    # Counted separately and never silently dropped: a gap with no explanation
    # reads as "nothing happened", which is the one thing it does not mean.
    missed = [e for e in events if e.identity == "missed"]

    lines: list[str] = []
    subject = (f"[okam-watch] {day} 摘要：陌生人 {len(strangers)}、"
               f"待複核 {len(ambiguous)}"
               + (f"、未取得影像 {len(missed)}" if missed else ""))

    if ambiguous:
        lines.append(f"## 待人工複核（{len(ambiguous)}）")
        lines.append("辨識分數接近門檻，無法確認身分。建議檢查名單樣本品質。")
        for e in ambiguous[:20]:
            who = e.person_name or "未知"
            lines.append(f"- {e.local_time}  疑似「{who}」 sim={e.similarity:.3f}  {e.reason}")
        if len(ambiguous) > 20:
            lines.append(f"- …另有 {len(ambiguous) - 20} 筆")
        lines.append("")

    if strangers:
        lines.append(f"## 陌生人（{len(strangers)}）")
        buckets: dict[str, int] = {}
        for e in strangers:
            buckets[e.local_time[:13]] = buckets.get(e.local_time[:13], 0) + 1
        for hour in sorted(buckets):
            lines.append(f"- {hour}:00  {buckets[hour]} 次")
        lines.append("")

    if known:
        lines.append(f"## 名單人員（{len(known)}）")
        names: dict[str, int] = {}
        for e in known:
            key = e.person_name or "未知"
            names[key] = names.get(key, 0) + 1
        for name, count in sorted(names.items(), key=lambda kv: -kv[1]):
            lines.append(f"- {name}: {count} 次")
        lines.append("")

    if missed:
        lines.append(f"## 未取得影像（{len(missed)}）")
        lines.append("雲端回報有事件，但等到處理時已超過可取像的時限"
                     "（相機只能拍「現在」）。這些事件沒有照片，也無從辨識。")
        for e in missed[:20]:
            lines.append(f"- {e.local_time}  {e.reason}")
        if len(missed) > 20:
            lines.append(f"- …另有 {len(missed) - 20} 筆")
        lines.append("")

    if not lines:
        lines = ["此時段無事件。"]

    lines.append("---")
    lines.append(f"共 {len(events)} 筆事件。完整影像保留在本機，未附於通知。")
    return subject, "\n".join(lines)


def pick_digest_image(events: list) -> bytes | None:
    """Attach one representative crop -- an ambiguous one if present, since
    that is the item a human most needs to see."""
    for want in ("ambiguous", "unknown", "known"):
        for e in events:
            if e.identity == want and e.image_path:
                try:
                    return Path(e.image_path).read_bytes()
                except OSError:
                    continue
    return None
