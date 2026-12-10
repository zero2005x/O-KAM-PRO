#!/usr/bin/env python3
"""Thumbnails. 16:9, generated from the same tokens as the videos.

Two per topic (one zh-TW, one English) so each upload can use artwork in its own
language. Everything drawn here is vector geometry and text: no photograph, no
face, no interface capture, no third-party asset.
"""
from __future__ import annotations

from . import config as C
from .style import Canvas, font_for

TW, TH = 1280, 720


def _grid(c: Canvas, x0: int, y0: int, w: int, h: int, col, n: int = 5) -> None:
    for i in range(1, n):
        xx = x0 + w * i // n
        c.d.line([(xx, y0), (xx, y0 + h)], fill=(col[0] // 4, col[1] // 4, col[2] // 4), width=2)


def render(meta: dict, lang_code: str, out) -> None:
    lang = C.LANGS[lang_code]
    spec = meta["thumbnail"][lang_code]
    c = Canvas(TW, TH)
    c.glow(TW - 210, 160, 360, C.CYAN, 52)
    c.glow(160, TH - 90, 320, C.PURPLE, 46)

    accent = spec.get("accent", "cyan")
    col = C.CYAN if accent == "cyan" else (C.PURPLE if accent == "purple" else C.AMBER)

    # left accent bar
    c.accent_bar(48, 60, h=TH - 120, w=10,
                 top=col, bottom=C.PURPLE if col is C.CYAN else C.CYAN)

    # language chip, top right
    label = "繁體中文" if lang_code == "zh" else "ENGLISH"
    fchip = font_for(lang_code, 26, 700)
    w = c.text_w(label, fchip) + 40
    c.chip(TW - 48 - w, 48, label, fchip, fg=C.INK_DIM)

    # eyebrow
    fe = font_for(lang_code, 32, 700)
    c.d.text((92, 84), spec["eyebrow"], font=fe, fill=col)

    # headline: up to two lines, big
    ft = font_for(lang_code, 84, 700)
    y = 158
    for line in c.wrap(spec["headline"], ft, TW - 230)[:2]:
        c.d.text((90, y), line, font=ft, fill=C.INK)
        y += 104

    # supporting line
    fs = font_for(lang_code, 30)
    y += 8
    for line in c.wrap(spec["sub"], fs, TW - 300)[:3]:
        c.d.text((92, y), line, font=fs, fill=C.INK_DIM)
        y += 42

    # evidence chip
    if spec.get("chip"):
        c.chip(92, y + 22, spec["chip"], font_for(lang_code, 24, 700), fg=C.GREEN)

    # Bottom strip: brand on its own line, the scope note under it. They are
    # stacked rather than placed left and right, because the brand name contains
    # CJK and measures far wider than its character count suggests, which made
    # the two collide on the English artwork.
    brand_font = font_for("zh", 26, 700)
    disc_font = font_for(lang_code, 21)
    c.d.line([(92, TH - 116), (TW - 92, TH - 116)], fill=C.CARD_LINE, width=2)
    c.d.text((92, TH - 96), C.BRAND, font=brand_font, fill=C.INK)
    c.d.text((92, TH - 60), lang.disclaimer, font=disc_font, fill=C.INK_FAINT)

    # Geometric motif, bottom-right of the text block. It stops above the
    # subtitle band (720 - 330 = 390, so it ends at 580 of 720) because a bright
    # rule inside that band both competes with the subtitle and trips the
    # subtitle-band check.
    _grid(c, TW - 330, TH - 330, 250, 150, col)

    c.im.save(out, format="PNG", optimize=True)
