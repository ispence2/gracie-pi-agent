#!/usr/bin/env python3
"""Loft item sprites, batch B: desk gear, synth room, kitchenette, balcony wall art."""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_loft_sprites import (  # noqa: E402
    Canvas, INK0, INK1, INK2, C9, C8, C7, C6, C5, C3,
    V9, V7, V6, V5, V4, V3, V1, A9, A8, A6, A5, A4, A2, T9, T8, T7, T5, T4, T2,
)
from loft_items_base import box, scr, legs, steam, glyphs  # noqa: E402


def desk_bonsai():
    c = Canvas(32, 32)
    c.rect(6, 28, 20, 2, C8)
    c.hline(7, 24, 28, C6)
    c.rect(9, 22, 14, 6, A8)
    c.hline(9, 22, 22, A6)
    c.hline(10, 20, 27, INK1)
    c.rect(11, 24, 10, 2, A6)
    c.hline(12, 19, 24, A5)
    # trunk
    for x, y, col in ((15, 21, C7), (16, 19, C7), (15, 17, C7), (16, 15, C7), (18, 18, C7), (13, 19, C7)):
        c.set(x, y, col)
        c.set(x + 1, y, C9)
    # foliage pads
    for cx, cy, rx, col in ((16, 12, 7, T5), (9, 16, 4, T7), (23, 15, 4, T5), (16, 8, 4, T4)):
        c.ellipse(cx, cy, rx, 3, col)
        c.hline(cx - rx + 1, cx + rx - 1, cy - 2, T4 if col != T4 else T2)
        c.hline(cx - rx + 2, cx + rx - 2, cy + 2, T7)
    for gx, gy, col in ((12, 10, V3), (19, 13, V4), (7, 15, V4), (22, 17, V3), (16, 6, T2)):
        c.set(gx, gy, col)
    c.set(25, 26, A5)
    c.set(5, 26, A6)
    return c


def smart_mirror():
    c = Canvas(32, 32)
    box(c, 5, 3, 22, 25, C8, C7, C9)
    c.rect(7, 5, 18, 21, V9)
    c.hline(8, 23, 5, V7)
    c.rect(9, 7, 14, 17, T9)
    c.hline(10, 21, 8, T7)
    c.disc(19, 11, 2, A4)
    c.set(19, 11, A2)
    glyphs(c, 10, 4, 10, (T4, V1, A5, T5), (9, 6, 11, 7))
    c.rect(10, 17, 8, 2, V9)
    c.hline(10, 17, 17, T4)
    c.hline(13, 17, 17, T4)
    c.set(19, 21, T5)
    c.set(21, 21, V4)
    c.rect(7, 26, 3, 3, C8)
    c.rect(22, 26, 3, 3, C8)
    c.hline(7, 24, 28, INK1)
    # sheen
    for k in range(5):
        c.set(10 + k, 18 - k, V1)
    c.set(6, 4, V3)
    return c


def katana_rack():
    c = Canvas(32, 32)
    # wall brackets
    for bx in (5, 24):
        c.rect(bx, 9, 3, 16, C8)
        c.vline(bx, 9, 24, C6)
        c.set(bx + 1, 10, C3)
        c.set(bx + 1, 21, C3)
    # top katana (diagonal)
    for i in range(18):
        x = 7 + i
        y = 23 - int(i * 0.82)
        c.set(x, y, C3)
        c.set(x, y - 1, V1 if i % 3 else C3)
        c.set(x, y + 1, C5 if i < 14 else V3)
    c.set(26, 7, C3)
    c.set(27, 7, A5)
    c.set(28, 7, A5)
    c.rect(6, 21, 4, 4, A5)
    c.set(7, 22, A4)
    for i in range(4):
        c.set(4 + i, 25 - i, V7)
        c.set(5 + i, 26 - i, V5)
    # lower blade
    for i in range(13):
        x = 10 + i
        y = 9 + int(i * 0.9)
        c.set(x, y, C5)
        c.set(x, y + 1, V4 if i % 2 else C3)
    c.rect(8, 8, 3, 3, A5)
    c.set(9, 9, A2)
    c.set(23, 21, T5)
    c.set(12, 12, V3)
    c.set(18, 18, T4)
    return c


def record_shelf():
    c = Canvas(32, 32)
    # crate
    box(c, 3, 15, 26, 12, A8, A6, INK1)
    for y in (18, 21, 24):
        c.hline(4, 27, y, A6 if y != 24 else A8)
    c.vline(9, 16, 26, A6)
    c.vline(22, 16, 26, A6)
    c.rect(14, 20, 5, 2, C3)
    # record sleeves sticking out
    for i, (sx, col, top) in enumerate(((5, V5, 8), (9, A5, 6), (13, T5, 9), (17, V3, 7), (21, A4, 10))):
        c.rect(sx, top, 4, 16 - top, col)
        c.hline(sx, sx + 3, top, V1 if col in (V5, V3, T5) else A2)
        c.set(sx + 1, top + 2, INK1)
        c.set(sx + 2, top + 3, C3)
    c.rect(24, 14, 2, 3, A5)
    c.hline(6, 25, 17, A6)
    c.set(5, 16, A4)
    # hologram glow
    c.set(15, 11, T4)
    c.set(16, 12, T2)
    c.set(18, 8, V4)
    legs(c, (5, 24), 27, 2, INK0)
    return c


def synth_rack():
    c = Canvas(32, 32)
    box(c, 4, 4, 24, 24, C8, C7, C9)
    c.rect(5, 5, 22, 2, V7)
    c.set(6, 5, V3)
    c.set(24, 5, T4)
    rows = ((7, 12, (A5, T5, V4, C3, A4, T4)), (13, 18, (V4, A5, C5, T5, C3, V1)), (19, 24, (T5, V3, A4, C5, V4, A5)))
    for y0, y1, cols in rows:
        c.rect(6, y0, 20, y1 - y0, C9)
        c.hline(6, 25, y0, C7)
        for i, col in enumerate(cols):
            kx = 8 + i * 3
            c.rect(kx, y0 + 2, 2, 2, C5)
            c.set(kx, y0 + 2, col)
            c.set(kx + 1, y0 + 3, C7)
        c.set(7, y1 - 1, T4 if y0 == 7 else A5)
    # patch cables
    for pts in (((10, 9), (13, 11), (16, 14), (14, 17)), ((20, 8), (22, 12), (19, 15), (22, 20)),
                ((9, 15), (12, 17), (11, 21), (15, 22))):
        for x, y in pts:
            c.set(x, y, A5 if pts[0][0] == 10 else (V4 if pts[0][0] == 20 else T4))
    legs(c, (5, 24), 28, 2, INK0)
    return c


def dj_booth():
    c = Canvas(32, 32)
    # deck base
    box(c, 2, 14, 28, 12, C8, C7, C9)
    # platters
    for cx in (8, 24):
        c.disc(cx, 17, 5, INK0)
        c.ring(cx, 17, 5, C5, 180, 330)
        c.disc(cx, 17, 2, A5 if cx == 8 else V4)
        c.set(cx, 17, A2)
        c.set(cx - 2, 15, C3)
        c.set(cx + 3, 19, C5)
    c.hline(14, 18, 10, C5)
    c.set(13, 11, V3)
    c.set(19, 9, T4)
    # mixer
    c.rect(13, 13, 6, 9, C9)
    c.vline(15, 14, 20, A5)
    c.vline(16, 14, 20, V4)
    c.vline(17, 14, 20, T5)
    c.set(15, 16, A2)
    c.set(17, 19, T2)
    c.set(14, 22, A5)
    c.set(18, 22, V4)
    # front face
    c.rect(3, 24, 26, 4, V9)
    c.hline(4, 27, 24, V7)
    c.hline(5, 26, 26, T5)
    c.set(6, 25, A5)
    c.set(9, 25, T4)
    legs(c, (4, 25), 28, 2, INK0)
    return c


def studio_monitors():
    c = Canvas(32, 32)
    for sx in (2, 20):
        box(c, sx, 6, 10, 21, C8, C7, C9)
        c.disc(sx + 5, 11, 2, INK0)
        c.disc(sx + 5, 11, 1, C5)
        c.disc(sx + 5, 19, 3, INK0)
        c.ring(sx + 5, 19, 3, C5, 200, 340)
        c.disc(sx + 5, 19, 1, V4)
        c.set(sx + 2, 7, A5)
        c.set(sx + 7, 24, T4)
    # subwoofer
    box(c, 11, 17, 10, 11, C9, C8, INK0)
    c.disc(16, 22, 4, INK0)
    c.ring(16, 22, 4, C5, 190, 340)
    c.disc(16, 22, 1, C3)
    c.set(13, 18, A5)
    c.set(19, 26, T4)
    c.rect(5, 27, 3, 2, INK0)
    c.rect(24, 27, 3, 2, INK0)
    # sound waves
    for gx, gy, col in ((12, 5, V3), (14, 4, V4), (17, 4, V4), (19, 5, V3), (15, 3, T4), (16, 6, A5)):
        c.set(gx, gy, col)
    return c


def acoustic_guitar():
    c = Canvas(32, 32)
    # body
    c.ellipse(15, 22, 8, 6, A8)
    c.ellipse(14, 17, 6, 5, A8)
    c.ellipse(14, 20, 5, 5, A6)
    c.hline(10, 17, 22, A8)
    c.disc(14, 17, 3, INK0)
    c.ring(14, 17, 4, A5, 150, 340)
    c.rect(11, 23, 8, 2, C5)
    c.set(12, 23, C3)
    # neck + headstock
    for i in range(9):
        c.vline(15 + i // 3, 12 - i, 12 - i, C8)
    c.rect(17, 3, 4, 6, A6)
    c.set(18, 4, C3)
    c.set(20, 6, C3)
    c.set(21, 5, A4)
    # strings
    for i in range(11):
        c.set(14 + i // 5, 23 - i, C3 if i % 2 else C5)
    # highlight
    c.set(8, 24, A6)
    c.set(9, 21, A5)
    return c


def cassette_deck():
    c = Canvas(32, 32)
    c.rect(9, 4, 14, 5, C8)
    c.hline(10, 21, 4, C7)
    c.rect(10, 6, 12, 3, INK1)
    box(c, 3, 8, 26, 19, C8, C7, C9)
    c.rect(6, 11, 15, 9, INK0)
    for cx in (10, 17):
        c.ring(cx, 15, 3, C3)
        c.disc(cx, 15, 1, A5)
        c.set(cx, 12, A6)
    c.hline(10, 17, 18, A6)
    # VU meters
    for mx in (22, 25):
        c.rect(mx, 11, 3, 5, T9)
        c.set(mx + 1, 12, T4)
        c.set(mx, 14, A5)
        c.set(mx + 2, 14, A5)
    # buttons
    for i, col in enumerate((A5, V4, T5, C5, C5)):
        c.rect(5 + i * 4, 22, 3, 2, col)
    c.hline(4, 27, 25, C9)
    c.set(27, 9, T4)
    legs(c, (4, 25), 27, 2, INK0)
    return c


def neon_eq_wall():
    c = Canvas(32, 32)
    c.rect(2, 4, 28, 24, INK1)
    c.rect(3, 5, 26, 22, C8)
    c.rect(5, 7, 22, 18, INK2)
    heights = (12, 7, 15, 10, 16, 8, 13, 6, 11, 14)
    cols = (V4, V3, T4, A5, T5, V4, A4, V3, T4, V4)
    for i, (bh, col) in enumerate(zip(heights, cols)):
        bx = 6 + i * 2
        for yy in range(23, 23 - bh, -1):
            c.set(bx, yy, col)
        c.set(bx, 22, col)
        if bh > 10:
            c.set(bx, 23 - bh, V1 if i % 2 else A2)
    c.hline(6, 25, 24, V9)
    c.set(4, 6, V3)
    c.set(27, 25, A5)
    c.set(16, 2, C5)
    c.set(16, 3, C8)
    return c


def herb_rack():
    c = Canvas(32, 32)
    # frame
    c.rect(4, 4, 2, 25, C8)
    c.rect(26, 4, 2, 25, C8)
    c.vline(4, 4, 28, C6)
    c.vline(27, 4, 28, C9)
    for sy in (13, 22):
        c.rect(5, sy, 22, 3, C6)
        c.hline(6, 25, sy, C5)
        c.hline(6, 25, sy + 2, C9)
        # grow LED under shelf
        c.hline(8, 23, sy + 3, V4)
        c.hline(10, 21, sy + 4, V7)
    # plants on both tiers
    for sx, sy in ((7, 13), (13, 13), (19, 13), (8, 22), (15, 22), (21, 22)):
        c.rect(sx, sy - 4, 4, 4, A8)
        c.hline(sx, sx + 3, sy - 4, A6)
        c.set(sx, sy - 6, T5)
        c.set(sx + 1, sy - 7, T4)
        c.set(sx + 2, sy - 6, T7)
        c.set(sx + 3, sy - 8, T5)
        c.set(sx + 1, sy - 9, V4 if sx % 2 else T4)
    # water tube
    c.vline(24, 6, 20, T7)
    c.set(24, 10, T5)
    c.set(24, 16, T4)
    c.set(24, 20, T5)
    c.hline(4, 27, 29, INK0)
    # top LED bar
    c.rect(7, 4, 16, 2, V7)
    c.hline(8, 21, 4, V4)
    c.hline(10, 19, 5, V1)
    return c


def mini_fridge():
    c = Canvas(32, 32)
    box(c, 6, 4, 20, 24, C3, C5, C7)
    c.rect(7, 5, 18, 3, C5)
    c.hline(8, 23, 5, C3)
    c.vline(6, 6, 26, C3)
    c.vline(25, 6, 26, C7)
    c.hline(7, 24, 14, C7)
    c.hline(8, 23, 15, C5)
    # handles
    c.rect(22, 8, 2, 5, C8)
    c.vline(22, 8, 12, C9)
    c.rect(22, 17, 2, 6, C8)
    c.vline(22, 17, 22, C9)
    # magnets
    for mx, my, col in ((11, 9, A5), (14, 11, V4), (11, 19, T5), (16, 20, A4), (13, 22, V3)):
        c.rect(mx, my, 2, 2, col)
        c.set(mx, my, V1 if col in (A5, A4) else C3)
    # vent + feet
    for gx in (9, 12, 15):
        c.hline(gx, gx + 2, 27, C7)
    c.rect(7, 28, 3, 2, INK0)
    c.rect(22, 28, 3, 2, INK0)
    c.set(7, 6, T4)
    c.hline(6, 25, 4, C3)
    return c


def coffee_grinder():
    c = Canvas(32, 32)
    # base
    box(c, 8, 24, 16, 5, C8, C7, C9)
    c.set(11, 26, A5)
    c.hline(13, 20, 26, C9)
    # neck
    c.rect(12, 18, 8, 6, C5)
    c.vline(12, 18, 23, C3)
    c.vline(19, 18, 23, C7)
    c.rect(14, 20, 4, 2, C9)
    # hopper
    for y in range(6, 19):
        t = (y - 6) / 12.0
        half = int(4 + t * 4)
        c.hline(16 - half, 15 + half, y, C9)
        c.set(16 - half, y, C8)
        c.set(15 + half, y, V9)
    # coffee beans inside
    for bx, by in ((11, 9), (14, 11), (18, 10), (20, 13), (13, 14), (17, 15), (11, 16), (19, 17), (15, 8), (16, 12)):
        c.set(bx, by, A6)
        c.set(bx + 1, by, A8)
    c.hline(12, 19, 6, A6)
    c.rect(12, 3, 8, 3, C8)
    c.hline(12, 19, 3, C6)
    c.hline(13, 18, 5, C9)
    c.set(15, 3, C3)
    c.set(23, 22, A5)
    c.set(9, 6, V4)
    return c


def air_fryer():
    c = Canvas(32, 32)
    box(c, 5, 8, 22, 20, C8, C7, C9)
    c.rect(8, 11, 7, 4, V9)
    c.hline(9, 12, 12, T4)
    c.set(11, 13, T2)
    c.rect(17, 11, 2, 2, A5)
    c.rect(20, 11, 2, 2, T5)
    c.rect(23, 11, 2, 2, V4)
    # basket drawer
    c.rect(7, 18, 18, 8, C7)
    c.hline(8, 23, 18, C6)
    c.hline(8, 23, 25, C9)
    c.rect(11, 21, 10, 2, C3)
    c.hline(12, 19, 20, A5)
    c.set(10, 23, A5)
    c.set(22, 22, V4)
    c.rect(5, 28, 3, 2, INK0)
    c.rect(24, 28, 3, 2, INK0)
    # steam
    steam(c, 12, 6, 3)
    c.set(8, 9, T4)
    return c


def tea_kettle():
    c = Canvas(32, 32)
    c.rect(8, 28, 16, 2, INK1)
    c.hline(9, 22, 28, C8)
    c.set(15, 29, A5)
    # body
    c.ellipse(15, 19, 8, 8, C8)
    c.ellipse(14, 18, 6, 6, C7)
    c.ellipse(12, 16, 3, 3, C6)
    c.set(11, 14, C5)
    c.hline(9, 21, 26, C9)
    # lid
    c.rect(12, 10, 7, 3, C6)
    c.hline(13, 18, 10, C5)
    c.rect(14, 8, 3, 2, A5)
    c.set(15, 8, A2)
    # gooseneck spout
    for x, y, col in ((22, 22, C5), (23, 21, C5), (24, 20, C3), (25, 18, C5), (25, 16, C5),
                      (25, 14, C3), (26, 12, C5), (27, 11, C3), (28, 10, A5)):
        c.set(x, y, col)
        c.set(x, y + 1, C7)
    # handle
    for x, y, col in ((8, 15, C5), (7, 13, C3), (8, 11, C5), (10, 9, C3), (12, 8, C5), (14, 8, C3)):
        c.set(x, y, col)
    c.set(29, 9, A4)
    return c


def snack_bar():
    c = Canvas(32, 32)
    # shelf
    c.rect(2, 23, 28, 3, C8)
    c.hline(2, 29, 23, C6)
    c.hline(2, 29, 25, C9)
    c.rect(4, 26, 3, 3, C7)
    c.rect(25, 26, 3, 3, C7)
    # snacks row
    c.rect(4, 10, 5, 13, A8)
    c.hline(4, 8, 10, A6)
    c.vline(6, 11, 22, A6)
    c.rect(5, 13, 3, 2, A2)
    c.rect(10, 8, 6, 15, A5)
    c.hline(11, 14, 8, A4)
    c.hline(11, 14, 13, A2)
    c.rect(10, 17, 6, 2, V5)
    for d in (11, 13):
        c.set(d, 9, A6)
    c.rect(17, 12, 5, 11, V6)
    c.hline(17, 21, 12, V4)
    c.rect(18, 15, 3, 4, V1)
    c.set(19, 16, A5)
    c.rect(23, 7, 4, 16, T5)
    c.hline(23, 26, 7, T4)
    c.hline(24, 25, 11, T2)
    c.rect(24, 15, 2, 4, T7)
    # hanging hooks + glow
    c.hline(6, 26, 4, C6)
    c.set(7, 5, A5)
    c.set(26, 5, V4)
    c.set(3, 6, A4)
    return c


def star_projector():
    c = Canvas(32, 32)
    # dome
    c.ellipse(16, 16, 9, 8, V9)
    c.ellipse(15, 14, 7, 6, V7)
    c.ellipse(13, 12, 3, 2, V5)
    c.hline(8, 23, 23, INK1)
    # lens
    c.disc(16, 18, 4, C8)
    c.disc(16, 18, 3, C5)
    c.disc(16, 18, 2, INK1)
    c.set(16, 18, T4)
    c.set(15, 17, T2)
    c.set(17, 19, V4)
    # base
    box(c, 9, 24, 14, 5, C8, C7, C9)
    c.set(12, 26, A5)
    c.set(15, 26, T5)
    c.rect(18, 25, 3, 2, V9)
    c.hline(19, 20, 25, V3)
    # stars and nebula
    for gx, gy, col in ((4, 5, A2), (8, 2, T4), (26, 4, V3), (28, 10, A4), (3, 13, V4),
                        (23, 8, T2), (6, 20, V3), (27, 18, T4), (13, 3, V1), (29, 25, A5), (2, 24, A4)):
        c.set(gx, gy, col)
    c.set(7, 4, V4)
    c.set(24, 3, V1)
    return c


def boricua_art():
    c = Canvas(32, 32)
    c.rect(4, 4, 24, 24, INK1)
    c.rect(6, 6, 20, 20, V9)
    c.hline(7, 24, 6, V4)
    c.vline(6, 7, 25, V3)
    # sun half over the sea
    c.disc(16, 13, 5, A4)
    c.disc(16, 13, 3, A5)
    c.hline(11, 21, 13, V9)
    # skyline
    for bx, bw, bh in ((7, 3, 5), (11, 3, 8), (15, 2, 4), (18, 4, 7), (23, 2, 5)):
        c.rect(bx, 19 - bh, bw, bh, INK1)
        c.set(bx, 19 - bh + 1, A5)
    c.hline(7, 24, 19, INK1)
    # waves
    for k, y in enumerate((21, 23)):
        for xx in range(7, 25):
            if (xx + k * 2) % 4 != 0:
                c.set(xx, y, T4 if k == 0 else T5)
    c.set(16, 15, A2)
    c.set(6, 4, A5)
    c.set(25, 4, A5)
    c.rect(15, 2, 2, 2, C5)
    c.set(15, 2, V3)
    return c


def telescope():
    c = Canvas(32, 32)
    # tripod
    for pts in (((16, 18), (15, 21), (13, 24), (11, 27), (9, 29)), ((16, 18), (17, 21), (19, 24), (21, 27), (23, 29)),
                ((16, 18), (16, 21), (16, 24), (16, 27), (16, 29))):
        for i, (x, y) in enumerate(pts):
            c.set(x, y, C3 if i < 2 else C5)
            c.set(x + 1, y, C7)
    c.rect(13, 17, 6, 3, C8)
    c.hline(14, 17, 17, C6)
    c.set(16, 20, A5)
    # tube (diagonal up-right)
    for i in range(20):
        x = 5 + i
        y = 19 - int(i * 0.62)
        c.set(x, y - 1, A5 if i in (1, 2, 17, 18) else C5)
        c.set(x, y, C3 if i % 2 else C5)
        c.set(x, y + 1, C7)
        c.set(x, y + 2, C9)
        if i in (0, 1, 2, 16, 17, 18):
            c.set(x, y + 1, A6)
    c.disc(25, 7, 3, C8)
    c.disc(25, 7, 2, T5)
    c.set(25, 7, T2)
    # finder scope
    for i in range(7):
        c.set(11 + i, 12 - int(i * 0.5), V4)
    c.set(18, 9, V3)
    # stars
    for gx, gy, col in ((4, 5, A2), (9, 3, T2), (28, 3, V3), (29, 13, A4), (3, 12, V1), (20, 2, T4)):
        c.set(gx, gy, col)
    return c


def book_nook():
    c = Canvas(32, 32)
    # back
    c.rect(7, 6, 18, 15, V7)
    c.hline(8, 23, 6, V6)
    c.vline(8, 7, 20, V5)
    c.vline(23, 7, 20, V9)
    c.hline(11, 20, 10, V9)
    c.hline(12, 19, 11, V6)
    # wings
    for ax in (4, 25):
        c.rect(ax, 11, 4, 12, V7)
        c.vline(ax if ax == 4 else ax + 3, 12, 22, V6 if ax == 4 else V9)
        c.hline(ax + 1, ax + 2, 11, V5)
    # seat
    c.rect(8, 19, 17, 6, V6)
    c.hline(9, 23, 19, V5)
    c.hline(9, 23, 24, V9)
    # arms
    c.rect(4, 17, 4, 3, V7)
    c.rect(25, 17, 4, 3, V7)
    c.hline(5, 6, 17, V5)
    c.hline(26, 27, 17, V5)
    # pillow + throw
    c.rect(18, 15, 6, 5, A5)
    c.hline(19, 22, 15, A4)
    c.set(20, 17, A2)
    c.rect(8, 23, 7, 2, T5)
    c.set(9, 23, T4)
    legs(c, (6, 23), 25, 4, INK0)
    c.set(4, 12, V4)
    c.set(5, 11, V3)
    return c


ITEMS_B = {
    "desk_bonsai": desk_bonsai, "smart_mirror": smart_mirror, "katana_rack": katana_rack,
    "record_shelf": record_shelf, "synth_rack": synth_rack, "dj_booth": dj_booth,
    "studio_monitors": studio_monitors, "acoustic_guitar": acoustic_guitar, "cassette_deck": cassette_deck,
    "neon_eq_wall": neon_eq_wall, "herb_rack": herb_rack, "mini_fridge": mini_fridge,
    "coffee_grinder": coffee_grinder, "air_fryer": air_fryer, "tea_kettle": tea_kettle, "snack_bar": snack_bar,
    "star_projector": star_projector, "boricua_art": boricua_art, "telescope": telescope, "book_nook": book_nook,
}
