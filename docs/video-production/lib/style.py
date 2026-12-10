#!/usr/bin/env python3
"""Drawing primitives: fonts, canvas helpers, text layout.

Everything is deterministic and depends only on the repository and the two
downloaded OFL fonts, so a rebuild reproduces the same pixels.
"""
from __future__ import annotations

from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

from . import config as C


# ---------------------------------------------------------------- fonts


@lru_cache(maxsize=256)
def font(size: int, weight: int = 400, kind: str = "tc") -> ImageFont.FreeTypeFont:
    """kind: tc | latin | mono."""
    if kind == "tc":
        path = C.FONT_TC[700 if weight >= 600 else 400]
        return ImageFont.truetype(str(path), size)
    table = C.FONT_MONO if kind == "mono" else C.FONT_LATIN
    return ImageFont.truetype(str(table[700 if weight >= 600 else 400]), size)


def font_for(lang_code: str, size: int, weight: int = 400) -> ImageFont.FreeTypeFont:
    """The face used for on-screen text, in both languages.

    Always the CJK face. Even the English versions quote Chinese source text and
    carry the Chinese brand name, and DejaVu has no CJK coverage, so choosing it
    for English put empty boxes on screen. Noto Sans TC covers Latin as well, so
    one face serves both languages and the two versions stay visually identical.
    """
    return font(size, weight, "tc")


# ---------------------------------------------------------------- canvas


class Canvas:
    def __init__(self, w: int = C.W, h: int = C.H):
        self.w, self.h = w, h
        self.im = Image.new("RGB", (w, h), C.BG_TOP)
        self.d = ImageDraw.Draw(self.im)
        self._gradient()

    def _gradient(self) -> None:
        top, bot = C.BG_TOP, C.BG_BOTTOM
        for y in range(self.h):
            t = y / max(1, self.h - 1)
            col = tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3))
            self.d.line([(0, y), (self.w, y)], fill=col)

    # -- decorative -------------------------------------------------
    def glow(self, cx: int, cy: int, r: int, colour: tuple[int, int, int], a: int = 46) -> None:
        """Soft radial accent. Drawn as concentric alpha rings, no blur needed."""
        ov = Image.new("RGBA", (self.w, self.h), (0, 0, 0, 0))
        od = ImageDraw.Draw(ov)
        steps = 26
        for i in range(steps, 0, -1):
            rr = int(r * i / steps)
            alpha = int(a * (1 - i / steps) ** 2)
            if alpha <= 0:
                continue
            od.ellipse([cx - rr, cy - rr, cx + rr, cy + rr],
                       fill=(colour[0], colour[1], colour[2], alpha))
        self.im = Image.alpha_composite(self.im.convert("RGBA"), ov).convert("RGB")
        self.d = ImageDraw.Draw(self.im)

    def accent_bar(self, x: int, y: int, h: int = 78, w: int = 9,
                   top: tuple[int, int, int] = C.CYAN,
                   bottom: tuple[int, int, int] = C.PURPLE) -> None:
        for i in range(h):
            t = i / max(1, h - 1)
            col = tuple(int(top[k] + (bottom[k] - top[k]) * t) for k in range(3))
            self.d.rectangle([x, y + i, x + w - 1, y + i], fill=col)

    def card(self, box, fill=C.CARD, line=C.CARD_LINE, radius: int = 18, width: int = 2) -> None:
        self.d.rounded_rectangle(box, radius=radius, fill=fill, outline=line, width=width)

    # -- text -------------------------------------------------------
    def text(self, xy, s: str, f: ImageFont.FreeTypeFont, fill=C.INK,
             anchor: str = "la", spacing: int = 8) -> None:
        self.d.multiline_text(xy, s, font=f, fill=fill, anchor=anchor, spacing=spacing)

    def text_w(self, s: str, f: ImageFont.FreeTypeFont) -> int:
        return int(self.d.textlength(s, font=f))

    def wrap(self, s: str, f: ImageFont.FreeTypeFont, max_w: int) -> list[str]:
        """Wrap to a pixel width, without ever breaking a word that fits.

        Latin text is wrapped on word boundaries only. A character-greedy wrap
        breaks inside a word whenever the word boundary lands late, which produced
        "pictur / e" on a card and looks like a defect because it is one; a word
        that genuinely cannot fit on a line of its own is the single case where a
        mid-word break is allowed. CJK text has no spaces, so it is wrapped
        per character with the closing punctuation kept with what it closes.
        """
        out: list[str] = []
        for para in s.split("\n"):
            para = para.strip()
            if not para:
                out.append("")
                continue
            if " " in para and not any("\u3000" <= ch <= "\u9fff" for ch in para):
                words = para.split(" ")
                cur = ""
                for w in words:
                    trial = w if not cur else cur + " " + w
                    if self.text_w(trial, f) <= max_w:
                        cur = trial
                        continue
                    if cur:
                        out.append(cur)
                        cur = w
                    else:
                        cur = w
                    if self.text_w(cur, f) > max_w:
                        # a single word wider than the line: hard-split it
                        piece = ""
                        for ch in cur:
                            if self.text_w(piece + ch, f) > max_w and piece:
                                out.append(piece)
                                piece = ch
                            else:
                                piece += ch
                        cur = piece
                if cur:
                    out.append(cur)
                continue
            cur = ""
            for ch in para:
                trial = cur + ch
                if self.text_w(trial, f) > max_w and cur:
                    if ch in "，。、；：！？》）」』%,.;:!?)]}":
                        out.append(trial)
                        cur = ""
                        continue
                    out.append(cur)
                    cur = ch
                else:
                    cur = trial
            if cur:
                out.append(cur)
        return out

    def para(self, xy, s: str, f: ImageFont.FreeTypeFont, max_w: int,
             fill=C.INK, spacing: int = 14, anchor: str = "la") -> int:
        lines = self.wrap(s, f, max_w)
        self.d.multiline_text(xy, "\n".join(lines), font=f, fill=fill,
                              spacing=spacing, anchor=anchor)
        return len(lines)

    # -- widgets ----------------------------------------------------
    def chip(self, x: int, y: int, label: str, f: ImageFont.FreeTypeFont,
             fg=C.CYAN, bg=None, pad_x: int = 20, pad_y: int = 10) -> int:
        w = self.text_w(label, f)
        box = [x, y, x + w + pad_x * 2, y + f.size + pad_y * 2]
        if bg is None:
            bg = (fg[0] // 6, fg[1] // 6, fg[2] // 6)
        self.d.rounded_rectangle(box, radius=(box[3] - box[1]) // 2, fill=bg, outline=fg, width=2)
        self.d.text((x + pad_x, y + pad_y - 1), label, font=f, fill=fg)
        return box[2] - box[0]

    def footer(self, lang_code: str, chapter: str | None = None) -> None:
        lang = C.LANGS[lang_code]
        f = font_for(lang_code, 26)
        self.d.text((96, self.h - 62), C.BRAND, font=f, fill=C.INK_FAINT)
        self.d.text((self.w - 96, self.h - 62), lang.disclaimer, font=f,
                    fill=C.INK_FAINT, anchor="ra")
        if chapter:
            self.d.text((self.w // 2, self.h - 62), chapter, font=f,
                        fill=C.INK_FAINT, anchor="ma")

    def save(self, path) -> None:
        self.im.save(path, format="PNG", optimize=True)
