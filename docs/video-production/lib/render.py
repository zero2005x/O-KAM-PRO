#!/usr/bin/env python3
"""Scene renderer. Every frame is a deterministic function of the scene data.

Layout kinds
------------
statement  one large sentence, optional sub-line            (section breaks)
bullets    a list of points, optionally with a highlight     (argument)
flow       left-to-right pipeline boxes with arrows          (data flow)
chain      the evidence loop: anomaly -> hypothesis -> ...   (method)
timeline   dated events along a horizontal axis              (history)
metrics    big numbers in cards                              (measurements)
compare    two panels, "looks like" vs "actually"            (the trap)
code       a few short lines of source with redaction bars   (mechanism)
quiz       a record card plus reveal lines                   (teaching)
quote      a framed sentence attributed to a source          (attribution)
end        closing card                                      (outro)

No layout ever draws a real face, a real interface, a real address or a real
identifier. Interface mock-ups in `compare` are hand-drawn rectangles that only
carry generic shapes and the labels given in the scene data.
"""
from __future__ import annotations

from PIL import Image, ImageDraw

from . import config as C
from .style import Canvas, font, font_for


class Renderer:
    """Draws one still of one scene.

    `reveal` is the number of content items to show. 0 or None means "all of
    them"; 1..n draws only the first n, so several stills of the same scene can
    be cut together and the argument builds up while the narration runs. An
    8-minute film of one card per 40 seconds of speech reads as a slideshow;
    three or four stills for the same card reads as an edit.
    """

    def __init__(self, scene: C.Scene, reveal: int | None = None):
        self.sc = scene
        self.lang = scene.lang
        self.v = scene.visual
        self.n = reveal
        self.c = Canvas()
        cx, cy = C.W // 2, C.H // 2
        self.c.glow(cx, int(C.H * 0.30), 620, C.PURPLE, 40)
        self.c.glow(int(C.W * 0.88), int(C.H * 0.92), 520, C.CYAN, 34)

    # ------------------------------------------------------------ helpers
    def f(self, size: int, weight: int = 400):
        return font_for(self.lang, size, weight)

    def fm(self, size: int, weight: int = 400):
        return font(size, weight, "mono")

    def header(self) -> int:
        """Draw the top band and return the y where content may start.

        The brand, the scope note and the chapter label all live up here. In the
        first delivery they were in the footer, where they sat exactly where the
        burned subtitle goes, so a two-line cue covered them. Everything the
        viewer must be able to read at any moment is now above the subtitle band.
        """
        v = self.v
        brand_f = font_for("zh", 24)
        note_f = self.f(23)
        self.c.d.text((104, 44), C.BRAND, font=brand_f, fill=C.INK)
        self.c.d.text((C.W - 104, 44),
                      C.LANGS[self.lang].disclaimer, font=note_f,
                      fill=C.INK_FAINT, anchor="ra")
        y = 100
        if v.get("kicker"):
            fk = self.f(30, 700)
            self.c.d.text((104, y), v["kicker"], font=fk, fill=C.CYAN)
            y += 48
        title = v.get("title", "")
        if title:
            ft = self.f(62, 700)
            self.c.accent_bar(76, y + 6, h=72, w=9)
            self.c.d.text((104, y), title, font=ft, fill=C.INK)
            y += 92
        if v.get("subtitle"):
            fs = self.f(34)
            self.c.d.text((104, y), v["subtitle"], font=fs, fill=C.INK_DIM)
            y += 56
        self.c.d.line([(96, y + 6), (C.W - 96, y + 6)], fill=C.CARD_LINE, width=2)
        if self.sc.chapter:
            self.c.d.text((C.W - 104, y + 6), self.sc.chapter, font=note_f,
                          fill=C.INK_FAINT, anchor="ra")
        return y + 44

    def reveal(self, text: str, box, colour=C.CYAN) -> None:
        x0, y0, x1, y1 = box
        self.c.d.rounded_rectangle([x0, y0, x1, y1], radius=16,
                                   fill=(colour[0] // 5, colour[1] // 5, colour[2] // 5),
                                   outline=colour, width=2)
        self.c.d.text(((x0 + x1) // 2, (y0 + y1) // 2), text, font=self.f(36, 700),
                      fill=colour, anchor="mm")

    @staticmethod
    def _arrow(d: ImageDraw.ImageDraw, x: int, y: int, length: int = 46,
               colour=C.INK_FAINT) -> None:
        d.line([(x, y), (x + length, y)], fill=colour, width=4)
        d.polygon([(x + length, y - 11), (x + length + 18, y), (x + length, y + 11)],
                  fill=colour)

    # ------------------------------------------------------------ layouts
    def lim(self, items: list) -> list:
        """Items to draw for this reveal step."""
        if not self.n or self.n >= len(items):
            return items
        return items[:max(1, self.n)]

    def draw(self) -> None:
        kind = self.v.get("kind", "statement")
        fn = getattr(self, f"_{kind}", None)
        if fn is None:
            raise ValueError(f"unknown visual kind: {kind!r}")
        top = 92 if kind in ("end", "title") else self.header()
        fn(top)
        if kind == "title":
            # Inside the top band: everything below SUB_SAFE_TOP belongs to the
            # subtitle, and qa_tech.py fails a film whose stills ink that band.
            self.c.d.text((104, 44), C.BRAND, font=font_for("zh", 24), fill=C.CYAN)
            self.c.d.text((C.W - 104, 44), C.LANGS[self.lang].disclaimer,
                          font=self.f(23), fill=C.INK_FAINT, anchor="ra")

    # -- title ------------------------------------------------------
    def _title(self, top: int) -> None:
        v = self.v
        y = 236
        if v.get("kicker"):
            self.c.d.text((150, y), v["kicker"], font=self.f(34, 700), fill=C.CYAN)
            y += 62
        f = self.f(84, 700)
        for line in self.c.wrap(v.get("text", ""), f, C.W - 300)[:2]:
            self.c.d.text((150, y), line, font=f, fill=C.INK)
            y += 106
        y += 14
        self.c.d.line([(154, y), (154 + 220, y)], fill=C.PURPLE, width=8)
        y += 44
        if v.get("sub"):
            f2 = self.f(40)
            for line in self.c.wrap(v["sub"], f2, C.W - 340)[:3]:
                self.c.d.text((152, y), line, font=f2, fill=C.INK_DIM)
                y += 56
        if v.get("audience"):
            self.c.chip(152, y + 24, v["audience"], self.f(30, 700), fg=C.PURPLE)
        # brand mark, drawn (never a bitmap of a real interface)
        bx, by = C.W - 330, C.H - 300
        self.c.d.ellipse([bx, by, bx + 190, by + 190], outline=C.CYAN, width=6)
        self.c.d.ellipse([bx + 62, by + 62, bx + 128, by + 128], fill=C.PURPLE)
        self.c.d.line([(bx + 95, by - 14), (bx + 95, by + 204)], fill=C.CYAN, width=6)
        self.c.d.line([(bx - 14, by + 95), (bx + 204, by + 95)], fill=C.CYAN, width=6)

    # -- statement --------------------------------------------------
    def _statement(self, top: int) -> None:
        v = self.v
        y = max(top, 250)
        f = self.f(66, 700) if len(v.get("text", "")) < 46 else self.f(56, 700)
        lines = self.c.wrap(v.get("text", ""), f, C.W - 300)
        self.c.d.multiline_text((150, y), "\n".join(lines), font=f, fill=C.INK, spacing=20)
        y += len(lines) * (f.size + 20) + 24
        if v.get("sub"):
            fs = self.f(38)
            for line in self.c.wrap(v["sub"], fs, C.W - 360):
                self.c.d.text((152, y), line, font=fs, fill=C.INK_DIM)
                y += 54

    # -- bullets ----------------------------------------------------
    def _bullets(self, top: int) -> None:
        v = self.v
        items = v.get("items", [])
        hi = v.get("highlight")
        if self.n and self.n <= len(items):
            items = self.lim(items)
            hi = None
        n = len(items) + (1 if hi else 0)
        size = 44 if n <= 4 else (38 if n <= 6 else 33)
        f = self.f(size)
        fh = self.f(int(size * 1.05), 700)
        y = max(top, 236)
        row_h = min(118, (C.H - 200 - y) // max(1, n))
        for it in items:
            self.c.d.ellipse([112, y + size // 2 - 7, 126, y + size // 2 + 7], fill=C.CYAN)
            lines = self.c.wrap(it, f, C.W - 260)
            self.c.d.multiline_text((152, y), "\n".join(lines), font=f, fill=C.INK, spacing=10)
            y += row_h
        if hi:
            box = [112, y + 6, C.W - 112, y + 6 + row_h - 16]
            self.reveal(hi, box, C.AMBER)

    # -- flow -------------------------------------------------------
    def _flow(self, top: int) -> None:
        v = self.v
        stages = self.lim(v.get("stages", []))
        n = len(stages)
        y0 = max(top + 40, 330)
        box_h = 220
        gap = 34
        total = C.W - 220
        bw = (total - gap * (n - 1)) // n
        f = self.f(30, 700)
        fs = self.f(24)
        for i, st in enumerate(stages):
            x = 110 + i * (bw + gap)
            col = [C.CYAN, C.PURPLE, C.AMBER, C.GREEN, C.CYAN, C.PURPLE][i % 6]
            self.c.card([x, y0, x + bw, y0 + box_h],
                        fill=(col[0] // 8, col[1] // 8, col[2] // 8), line=col, radius=20)
            label = st.get("label", "")
            for j, line in enumerate(self.c.wrap(label, f, bw - 40)[:3]):
                self.c.d.text((x + bw // 2, y0 + 46 + j * 40), line, font=f,
                              fill=col, anchor="ma")
            for j, line in enumerate(self.c.wrap(st.get("detail", ""), fs, bw - 40)[:4]):
                self.c.d.text((x + bw // 2, y0 + 142 + j * 30), line, font=fs,
                              fill=C.INK_DIM, anchor="ma")
            if i < n - 1:
                self._arrow(self.c.d, x + bw + 6, y0 + box_h // 2, gap - 14)
        if v.get("caption"):
            fc = self.f(32)
            for j, line in enumerate(self.c.wrap(v["caption"], fc, C.W - 300)):
                self.c.d.text((C.W // 2, y0 + box_h + 62 + j * 46), line, font=fc,
                              fill=C.INK, anchor="ma")

    # -- chain ------------------------------------------------------
    def _chain(self, top: int) -> None:
        v = self.v
        steps = self.lim(v.get("steps", []))
        n = len(steps)
        y0 = max(top + 24, 292)
        # The chain must end above the subtitle band, so the row height and the
        # gap are derived from the space actually available. Fixed sizes used to
        # run the last row to y=876, inside the band, and the detail line was
        # drawn below its own card; both are geometry bugs, not content.
        bottom = C.SUB_SAFE_TOP - 8
        avail = max(220, bottom - y0)
        gap = max(8, min(20, (avail - n * 90) // max(1, n - 1)))
        h = max(86, min(124, (avail - gap * (n - 1)) // n))
        f = self.f(34, 700)
        fd = self.f(26)
        for i, st in enumerate(steps):
            y = y0 + i * (h + gap)
            col = [C.CYAN, C.PURPLE, C.AMBER, C.GREEN, C.CYAN, C.PURPLE][i % 6]
            self.c.card([110, y, C.W - 110, y + h],
                        fill=(col[0] // 9, col[1] // 9, col[2] // 9), line=col, radius=18)
            self.c.d.rounded_rectangle([110, y, 120, y + h], radius=5, fill=col)
            self.c.d.text((152, y + 20), st.get("label", ""), font=f, fill=col)
            self.c.d.text((560, y + 26), st.get("detail", ""), font=fd, fill=C.INK_DIM)
            if i < n - 1:
                self.c.d.line([(C.W // 2, y + h + 3), (C.W // 2, y + h + gap - 3)],
                              fill=C.INK_FAINT, width=4)

    # -- timeline ---------------------------------------------------
    def _timeline(self, top: int) -> None:
        v = self.v
        events = self.lim(v.get("events", []))
        n = max(1, len(events))
        f = self.f(30, 700)
        fd = self.f(25)
        # Lay the events out on a grid of fixed-height rows: the label sits above
        # the axis and the detail below it, and the row must stay out of the
        # subtitle band. The first version centred a 260 px column on each dot,
        # which broke words in half ("An / droid") and let the detail run past the
        # band on the outer events.
        row_h = 300
        y_axis = max(top + 150, 420)
        y_label = y_axis - 110
        y_detail = y_axis + 42
        left, right = 150, C.W - 150
        self.c.d.line([(left, y_axis), (right, y_axis)], fill=C.CARD_LINE, width=5)
        col_w = (right - left) // n
        for i, ev in enumerate(events):
            cx = left + col_w * i + col_w // 2
            col = C.CYAN if ev.get("good", True) else C.AMBER
            self.c.d.ellipse([cx - 12, y_axis - 12, cx + 12, y_axis + 12], fill=col)
            self.c.d.text((cx, y_axis - 44), ev.get("date", ""), font=fd, fill=col,
                          anchor="ma")
            for j, line in enumerate(self.c.wrap(ev.get("label", ""), f,
                                                 col_w - 34)[:3]):
                self.c.d.text((cx, y_label + j * 38), line, font=f, fill=C.INK,
                              anchor="ma")
            for j, line in enumerate(self.c.wrap(ev.get("detail", ""), fd,
                                                 col_w - 30)[:3]):
                self.c.d.text((cx, y_detail + j * 32), line, font=fd,
                              fill=C.INK_DIM, anchor="ma")
        if v.get("caption"):
            fc = self.f(28)
            y = min(C.SUB_SAFE_TOP - 40, y_detail + 116)
            for j, line in enumerate(self.c.wrap(v["caption"], fc, C.W - 320)[:2]):
                self.c.d.text((C.W // 2, y + j * 38), line, font=fc, fill=C.INK_DIM,
                              anchor="ma")

    # -- metrics ----------------------------------------------------
    def _metrics(self, top: int) -> None:
        v = self.v
        items = self.lim(v.get("items", []))
        n = len(items)
        y0 = max(top + 40, 330)
        cols = min(3, n)
        rows = (n + cols - 1) // cols
        bw = (C.W - 240 - 40 * (cols - 1)) // cols
        bh = 236 if rows == 1 else 200
        for i, it in enumerate(items):
            r, cidx = divmod(i, cols)
            x = 120 + cidx * (bw + 40)
            y = y0 + r * (bh + 36)
            col = [C.CYAN, C.PURPLE, C.AMBER, C.GREEN][i % 4]
            self.c.card([x, y, x + bw, y + bh], fill=(col[0] // 10, col[1] // 10, col[2] // 10),
                        line=col, radius=20)
            val = it.get("value", "")
            fv = self.f(76 if len(val) <= 8 else 54, 700)
            self.c.d.text((x + bw // 2, y + 40), val, font=fv, fill=col, anchor="ma")
            fl = self.f(30, 700)
            self.c.d.text((x + bw // 2, y + bh - 96), it.get("label", ""), font=fl,
                          fill=C.INK, anchor="ma")
            fd = self.f(24)
            for j, line in enumerate(self.c.wrap(it.get("detail", ""), fd, bw - 44)[:2]):
                self.c.d.text((x + bw // 2, y + bh - 58 + j * 30), line, font=fd,
                              fill=C.INK_DIM, anchor="ma")
        if v.get("caption"):
            self.c.d.text((C.W // 2, y0 + rows * (bh + 36) + 40), v["caption"],
                          font=self.f(28), fill=C.INK_FAINT, anchor="ma")

    # -- compare ----------------------------------------------------
    def _compare(self, top: int) -> None:
        v = self.v
        y0 = max(top + 20, 290)
        bh = 430
        bw = (C.W - 260) // 2
        for i, side in enumerate((v.get("left", {}), v.get("right", {}))):
            x = 130 + i * (bw + (C.W - 260 - 2 * bw))
            col = C.AMBER if i == 0 else C.CYAN
            self.c.card([x, y0, x + bw, y0 + bh],
                        fill=(col[0] // 11, col[1] // 11, col[2] // 11), line=col, radius=20)
            tag = side.get("tag", "")
            if tag:
                self.c.chip(x + 28, y0 + 22, tag, self.f(26, 700), fg=col)
            fh = self.f(36, 700)
            for j, line in enumerate(self.c.wrap(side.get("head", ""), fh, bw - 60)[:2]):
                self.c.d.text((x + 30, y0 + 92 + j * 46), line, font=fh, fill=C.INK)
            self._mock(x + 30, y0 + 190, bw - 60, 118, col, side.get("mock", ""))
            fd = self.f(25)
            for j, line in enumerate(self.c.wrap(side.get("body", ""), fd, bw - 60)[:3]):
                self.c.d.text((x + 30, y0 + 330 + j * 32), line, font=fd, fill=C.INK_DIM)

    def _mock(self, x: int, y: int, w: int, h: int, col, caption: str) -> None:
        """A redrawn, deliberately generic piece of interface. No real pixels."""
        self.c.d.rounded_rectangle([x, y, x + w, y + h], radius=12,
                                   fill=(8, 12, 22), outline=C.CARD_LINE, width=2)
        self.c.d.rectangle([x + 14, y + 12, x + 14 + 90, y + 26], fill=(38, 50, 74))
        self.c.d.rounded_rectangle([x + 14, y + 36, x + 14 + 54, y + 54], radius=6,
                                   outline=C.INK_FAINT, width=2)
        self.c.d.rectangle([x + 80, y + 36, x + 80 + 96, y + 54], fill=(28, 38, 60))
        self.c.d.rounded_rectangle([x + 14, y + 66, x + w - 14, y + 82],
                                   radius=5, fill=(24, 33, 54))
        self.c.d.text((x + w // 2, y + h - 18), caption, font=self.f(25, 700), fill=col,
                      anchor="mm")

    # -- code -------------------------------------------------------
    def _code(self, top: int) -> None:
        v = self.v
        lines = self.lim(v.get("lines", []))
        y0 = max(top + 30, 300)
        bh = 66 + len(lines) * 52
        self.c.card([120, y0, C.W - 120, y0 + bh], fill=(9, 13, 24), line=C.CARD_LINE, radius=18)
        f = self.fm(34)
        self.c.d.text((150, y0 + 22), v.get("file", "source"), font=self.fm(24), fill=C.INK_FAINT)
        for i, ln in enumerate(lines):
            y = y0 + 66 + i * 52
            self.c.d.text((152, y), f"{i + 1:>3}", font=f, fill=C.INK_FAINT)
            text = ln.get("text", "")
            self.c.d.text((228, y), text, font=f, fill=C.INK if not ln.get("dim") else C.INK_DIM)
            if ln.get("redact"):
                # opaque bar over the sensitive value: never a blur
                x0 = 228 + self.c.text_w(ln.get("before", text), f)
                x1 = x0 + self.c.text_w(ln.get("redact", ""), f)
                self.c.d.rectangle([x0 - 2, y + 4, x1 + 4, y + 42], fill=(74, 86, 112))
                self.c.d.text((x1 + 22, y + 2), "遮蔽 · redacted", font=self.f(24),
                              fill=C.INK_FAINT)
        if v.get("caption"):
            self.c.d.text((C.W // 2, y0 + bh + 40), v["caption"], font=self.f(28),
                          fill=C.INK_DIM, anchor="ma")

    # -- quiz -------------------------------------------------------
    def _quiz(self, top: int) -> None:
        v = self.v
        y0 = max(top + 20, 290)
        # record card
        self.c.card([120, y0, C.W // 2 - 30, y0 + 400], fill=(9, 13, 24), line=C.CARD_LINE)
        self.c.d.text((150, y0 + 26), v.get("record_title", ""),
                      font=self.f(28, 700), fill=C.CYAN)
        f = self.fm(28)
        for i, row in enumerate(self.lim(v.get("record", []))):
            self.c.d.text((150, y0 + 82 + i * 46), row, font=f, fill=C.INK)
        if v.get("record_note"):
            self.c.d.text((150, y0 + 344), v["record_note"], font=self.f(24), fill=C.INK_FAINT)
        # reveal lines
        x = C.W // 2 + 10
        fq = self.f(34, 700)
        fd = self.f(30)
        y = y0 + 10
        for i, item in enumerate(self.lim(v.get("reveal", []))):
            col = C.CYAN if item.get("ok", True) else C.AMBER
            self.c.d.text((x, y), f"{i + 1}. {item.get('label', '')}", font=fq, fill=col)
            for j, line in enumerate(self.c.wrap(item.get("detail", ""), fd, C.W - x - 150)[:2]):
                self.c.d.text((x + 34, y + 44 + j * 38), line, font=fd, fill=C.INK_DIM)
            y += 132

    # -- quote ------------------------------------------------------
    def _quote(self, top: int) -> None:
        v = self.v
        y0 = max(top + 60, 330)
        self.c.card([150, y0, C.W - 150, y0 + 330], fill=(15, 21, 38), line=C.CARD_LINE)
        self.c.d.text((190, y0 + 30), "“", font=self.f(120, 700), fill=C.PURPLE)
        f = self.f(42, 700)
        y = y0 + 118
        for line in self.c.wrap(v.get("text", ""), f, C.W - 400)[:3]:
            self.c.d.text((190, y), line, font=f, fill=C.INK)
            y += 56
        self.c.d.text((190, y0 + 282), v.get("source", ""), font=self.f(28), fill=C.INK_DIM)

    # -- end --------------------------------------------------------
    def _end(self, top: int) -> None:
        v = self.v
        f = self.f(60, 700)
        self.c.d.text((C.W // 2, 380), v.get("text", ""), font=f, fill=C.INK, anchor="ma")
        f2 = self.f(34)
        y = 480
        for line in self.c.wrap(v.get("sub", ""), f2, C.W - 400)[:4]:
            self.c.d.text((C.W // 2, y), line, font=f2, fill=C.INK_DIM, anchor="ma")
            y += 50
        if v.get("note"):
            self.c.card([300, y + 30, C.W - 300, y + 186], fill=(15, 21, 38))
            fn = self.f(28)
            yy = y + 62
            for line in self.c.wrap(v["note"], fn, C.W - 660)[:4]:
                self.c.d.text((C.W // 2, yy), line, font=fn, fill=C.INK_DIM, anchor="ma")
                yy += 38
        self.c.d.text((C.W // 2, C.H - 150), C.BRAND, font=self.f(30, 700), fill=C.CYAN,
                      anchor="ma")


def render_scene(scene: C.Scene, path, reveal: int | None = None) -> None:
    r = Renderer(scene, reveal)
    r.draw()
    r.c.save(path)


# ---------------------------------------------------------------- reveals

def reveal_items(v: dict) -> list:
    """The content list a scene can build up, in the order it should appear."""
    kind = v.get("kind")
    if kind in ("bullets", "metrics"):
        items = list(v.get("items") or [])
        if v.get("highlight"):
            items.append(v["highlight"])
        return items
    if kind == "chain":
        return list(v.get("steps") or [])
    if kind == "flow":
        return list(v.get("stages") or [])
    if kind == "timeline":
        return list(v.get("events") or [])
    if kind == "code":
        return list(v.get("lines") or [])
    if kind == "quiz":
        return list(v.get("record") or []) + list(v.get("reveal") or [])
    if kind == "compare":
        return [1, 2]
    return []


def reveal_steps(scene: C.Scene) -> list[int]:
    """How many content items to show in each still of this scene.

    The count is bounded by both the content available and the number of
    sentences: one still per sentence, never more stills than there are things
    to reveal, and a single still for scenes with nothing to build up. A scene
    with four items and two sentences becomes [2, 4] — the first sentence shows
    half, the second completes it.
    """
    if (scene.visual or {}).get("reveal") == "off":
        return [0]
    items = reveal_items(scene.visual or {})
    total = len(items)
    if total <= 1:
        return [0]
    sentences = max(1, len(scene.narration))
    steps = min(total, sentences)
    if steps <= 1:
        return [0]
    out: list[int] = []
    for i in range(1, steps + 1):
        out.append(max(1, round(total * i / steps)))
    deduped = [out[0]]
    for x in out[1:]:
        if x != deduped[-1]:
            deduped.append(x)
    return deduped
