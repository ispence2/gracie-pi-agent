#!/usr/bin/env python3
"""Loft item sprites, batch D: wall decor, lanterns, collectibles and food."""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_loft_sprites import (  # noqa: E402
    Canvas, INK0, INK1, INK2, C9, C8, C7, C6, C5, C3,
    V9, V7, V6, V5, V4, V3, V1, A9, A8, A6, A5, A4, A2, T9, T8, T7, T5, T4, T2,
)
from loft_items_base import box, scr, legs, steam, glyphs  # noqa: E402


def cyber_tarot():
    c = Canvas(32, 32)
    # fanned cards
    c.rect(4, 9, 12, 18, V9)
    c.hline(5, 14, 9, V7)
    c.vline(4, 10, 25, V5)
    c.ring(10, 17, 4, V4, 0, 360)
    c.rect(13, 6, 12, 20, C8)
    c.rect(15, 8, 8, 16, V9)
    c.hline(14, 23, 6, A5)
    c.vline(13, 7, 25, A4)
    c.set(19, 12, A4)
    c.ring(19, 12, 2, A5, 0, 360)
    c.set(19, 12, A2)
    c.rect(17, 4, 12, 20, T9)
    c.hline(18, 27, 4, T5)
    c.vline(28, 5, 23, T4)
    c.hline(17, 28, 23, C3)
    # hologram star + moon on front card
    for d in range(4):
        c.set(23 - d, 12, V1 if d == 0 else V3)
        c.set(22 + d, 12, V1 if d == 0 else V3)
        c.set(22, 12 - d, T2 if d == 0 else T4)
        c.set(22, 12 + d, T2 if d == 0 else T4)
    c.set(25, 8, A4)
    c.set(19, 16, A5)
    c.set(25, 18, V4)
    # sparkles
    for gx, gy, col in ((6, 5, V3), (10, 4, T4), (28, 6, A4), (3, 18, T2), (29, 15, V4), (12, 28, A5)):
        c.set(gx, gy, col)
    return c


def midnight_candle():
    c = Canvas(32, 32)
    # jar
    c.rect(10, 14, 12, 13, A8)
    c.rect(11, 15, 10, 11, A6)
    c.hline(10, 21, 14, A5)
    c.vline(10, 15, 26, A6)
    c.vline(21, 15, 26, INK1)
    c.hline(11, 20, 26, A8)
    # wax top
    c.rect(11, 13, 10, 2, A2)
    c.hline(12, 19, 13, A4)
    # wick + flame
    c.vline(16, 10, 12, INK1)
    c.rect(15, 7, 3, 3, A5)
    c.rect(16, 5, 2, 3, A4)
    c.set(16, 4, A2)
    c.set(15, 8, A6)
    c.set(17, 8, A6)
    for gx, gy, col in ((14, 5, A6), (13, 7, A9), (18, 5, A6), (19, 7, A9), (16, 2, A5), (12, 9, A9), (20, 9, A9)):
        c.set(gx, gy, col)
    # label
    c.rect(12, 18, 8, 5, V7)
    c.hline(12, 19, 18, V5)
    c.set(15, 20, A5)
    c.set(16, 20, A4)
    c.set(15, 21, A6)
    c.set(16, 21, A5)
    # coaster + beans
    c.rect(7, 27, 18, 2, C8)
    c.hline(8, 23, 27, C6)
    c.set(7, 26, A8)
    c.set(24, 25, A6)
    c.set(6, 28, A8)
    return c


def fairy_lights():
    c = Canvas(32, 32)
    # two solar posts
    c.rect(2, 4, 3, 4, C8)
    c.hline(2, 4, 4, C6)
    c.set(3, 5, T4)
    c.rect(27, 4, 3, 4, C8)
    c.hline(27, 29, 4, C6)
    c.set(28, 5, T4)
    # wire swags
    for x in range(4, 28):
        sw = math.sin((x - 4) / 23.0 * math.pi)
        y = 8 + int((1 - sw) * 8)
        c.set(x, y, C6)
        if (x - 4) % 4 == 0:
            c.set(x, y + 1, C3)
    # bulbs
    cols = ((A5, A4, A2), (V4, V3, V1), (T5, T4, T2), (A6, A5, A4))
    for i, bx in enumerate(range(7, 27, 4)):
        sw = math.sin((bx - 4) / 23.0 * math.pi)
        by = 9 + int((1 - sw) * 8)
        a, b, hi = cols[i % 4]
        c.rect(bx, by + 1, 2, 3, a)
        c.set(bx, by + 2, b)
        c.set(bx + 1, by + 3, hi)
        c.set(bx, by, C9)
        c.set(bx - 1, by + 2, A9 if i % 4 == 0 else (V9 if i % 4 == 1 else T9))
    # sparkles
    for gx, gy, col in ((5, 23, A4), (15, 26, V3), (24, 22, T4), (9, 28, A5), (21, 28, V1), (16, 2, A2)):
        c.set(gx, gy, col)
    return c


def rain_resonator():
    c = Canvas(32, 32)
    # top disc
    c.ellipse(16, 6, 8, 3, C8)
    c.ellipse(16, 5, 7, 2, C6)
    c.hline(12, 19, 4, C5)
    c.vline(16, 3, 6, C5)
    # hanging tubes
    tubes = ((8, 22, C3), (11, 26, C5), (14, 20, V1), (17, 27, C3), (20, 23, C5), (23, 25, C7))
    for i, (tx, bottom, col) in enumerate(tubes):
        c.vline(tx, 8, bottom, col)
        c.vline(tx + 1, 8, bottom, C5 if col != C5 else C3)
        c.set(tx, bottom + 1, col)
        c.set(tx + 1, bottom + 1, C7)
        c.set(tx, 8, C9)
    # clapper
    c.disc(16, 14, 3, A6)
    c.disc(15, 13, 1, A4)
    c.set(16, 14, A5)
    # rain drops
    for gx, gy, col in ((4, 10, T5), (5, 13, T4), (27, 9, T7), (28, 12, T5), (5, 20, T7), (27, 20, T4),
                        (3, 6, T4), (29, 16, T7), (10, 3, T2), (22, 2, T4)):
        c.set(gx, gy, col)
    return c


def pi_crown():
    c = Canvas(32, 32)
    # crown
    pts_top = ((8, 14, 8), (12, 10, 12), (16, 7, 16), (20, 10, 20), (24, 14, 24))
    c.rect(8, 14, 16, 7, A5)
    c.hline(8, 23, 14, A4)
    c.hline(8, 23, 20, A6)
    c.rect(8, 8, 3, 7, A5)
    c.rect(12, 5, 3, 10, A4)
    c.rect(16, 3, 3, 12, A5)
    c.rect(20, 5, 3, 10, A4)
    c.rect(23, 8, 3, 7, A6)
    c.vline(8, 8, 14, A4)
    c.vline(14, 5, 14, A2)
    c.vline(18, 4, 14, A2)
    c.vline(25, 8, 14, A8)
    c.set(13, 4, V3)
    c.set(17, 2, T4)
    c.set(21, 4, V4)
    c.set(9, 7, A2)
    c.set(24, 7, A5)
    # jewels on band
    for jx, jy, col in ((11, 16, T5), (16, 16, V3), (20, 17, T4)):
        c.set(jx, jy, col)
        c.set(jx + 1, jy, col)
    c.hline(8, 23, 21, A8)
    # Pi board below
    box(c, 4, 22, 24, 6, T9, T7, INK1)
    c.hline(5, 26, 23, T8)
    c.rect(8, 24, 4, 3, INK1)
    c.rect(12, 24, 4, 3, C8)
    c.rect(16, 24, 4, 3, C8)
    c.rect(20, 24, 4, 3, INK1)
    for gx in range(6, 26, 2):
        c.set(gx, 26, A5)
    c.set(25, 22, T5)
    return c


def glitch_collage():
    c = Canvas(32, 32)
    c.hline(3, 28, 6, C6)
    for px, py, w, h, bg in ((3, 8, 13, 15, V9), (12, 6, 14, 14, T9), (7, 15, 16, 13, V9)):
        c.rect(px, py, w, h, C3)
        c.rect(px + 2, py + 2, w - 4, h - 5, bg)
        c.hline(px + 2, px + w - 3, py + 2, V7 if bg == V9 else T7)
        c.rect(px + w // 2 - 1, py + 4, 3, 3, A5)
        c.set(px + w // 2, py + 5, A2)
        c.set(px + 3, py, INK0)
        c.set(px + w - 4, py, INK0)
    # glitch stripes
    for gy, col in ((12, T4), (14, V3), (17, A5), (20, T5), (22, V4)):
        c.hline(10, 22, gy, col)
        c.set(13 + (gy % 5), gy, A2 if col != A5 else V1)
    c.set(24, 9, A5)
    c.set(4, 22, A5)
    c.rect(15, 2, 3, 3, C5)
    c.set(16, 3, C3)
    return c


def coqui_lantern():
    c = Canvas(32, 32)
    # hanging cord
    c.vline(16, 2, 6, C6)
    c.rect(14, 5, 5, 2, C8)
    c.hline(15, 17, 5, C5)
    # glowing paper lantern
    c.ellipse(16, 15, 10, 10, A5)
    c.ellipse(16, 15, 8, 9, A4)
    c.ellipse(15, 13, 5, 6, A2)
    c.hline(8, 23, 15, A6)
    for x in (11, 16, 21):
        c.vline(x, 7, 24, A6)
    c.hline(9, 22, 23, A8)
    # coqui frog silhouette
    c.ellipse(16, 18, 5, 4, INK1)
    c.disc(13, 15, 2, INK1)
    c.disc(18, 15, 2, INK1)
    c.set(13, 15, T4)
    c.set(18, 15, T4)
    c.rect(12, 21, 3, 2, INK1)
    c.rect(17, 21, 3, 2, INK1)
    c.set(14, 14, C5)
    # caps + tassel
    c.rect(14, 25, 5, 2, C8)
    c.vline(16, 27, 29, A5)
    c.set(16, 30, A4)
    # glow + fireflies
    for gx, gy, col in ((5, 12, A6), (27, 13, A6), (4, 20, A9), (28, 21, A9), (10, 4, T4),
                        (22, 3, V3), (6, 26, T5), (26, 27, A5), (15, 1, A2)):
        c.set(gx, gy, col)
    return c


def mixtape_isaac():
    c = Canvas(32, 32)
    box(c, 4, 8, 24, 17, V7, V6, V9)
    c.rect(5, 9, 22, 4, V1)
    c.hline(6, 25, 9, V3)
    # heart on label
    heart = ((13, 12), (14, 12), (18, 12), (19, 12), (12, 13), (13, 13), (14, 13), (15, 13), (16, 13),
             (17, 13), (18, 13), (19, 13), (20, 13), (13, 14), (14, 14), (15, 14), (16, 14), (17, 14),
             (18, 14), (19, 14), (14, 15), (15, 15), (16, 15), (17, 15), (18, 15), (15, 16), (16, 16), (17, 16), (16, 17))
    for hx, hy in heart:
        c.set(hx, hy, A5)
    c.set(13, 12, A2)
    # window + reels
    c.rect(6, 15, 20, 7, INK1)
    for cx in (11, 20):
        c.disc(cx, 18, 3, C3)
        c.disc(cx, 18, 1, A5)
        c.ring(cx, 18, 3, C5, 180, 320)
    c.hline(11, 20, 21, A6)
    c.rect(8, 22, 16, 2, C7)
    c.hline(9, 22, 22, C5)
    # floating hearts + ribbon
    c.set(7, 5, V3)
    c.set(8, 4, V1)
    c.set(24, 5, A5)
    c.set(26, 3, V3)
    c.set(6, 27, A6)
    c.set(25, 27, A8)
    return c


def empanada_batch():
    c = Canvas(32, 32)
    # basket
    c.rect(4, 20, 24, 7, A8)
    c.hline(4, 27, 20, A6)
    c.hline(5, 26, 26, INK1)
    for y in (22, 24):
        for x in range(5, 27, 3):
            c.set(x, y, A6)
            c.set(x + 1, y, A8)
    c.hline(3, 28, 19, A5)
    c.hline(3, 28, 20, A6)
    # empanadas
    for ex, ey, col in ((9, 15, A5), (15, 11, A6), (21, 14, A5), (12, 18, A4), (19, 18, A6)):
        c.ellipse(ex, ey, 5, 4, col)
        c.hline(ex - 3, ex + 3, ey - 3, A4 if col != A4 else A2)
        c.hline(ex - 3, ex + 3, ey + 3, A8)
        for k in range(-3, 4, 2):
            c.set(ex + k, ey - 2, A2 if col == A5 else A4)
        c.set(ex - 2, ey + 1, A6)
        c.set(ex + 2, ey + 2, A8)
    # steam
    steam(c, 10, 8, 3)
    steam(c, 20, 6, 3)
    # garnish
    c.set(4, 28, T5)
    c.set(27, 28, T4)
    c.set(6, 29, T7)
    return c


def pixel_marquee():
    c = Canvas(32, 32)
    # chains
    for cx in (8, 23):
        c.vline(cx, 2, 7, C6)
        c.set(cx, 3, C5)
        c.set(cx, 5, C3)
    # frame
    c.rect(2, 8, 28, 17, INK1)
    c.rect(3, 9, 26, 15, V9)
    c.hline(3, 28, 8, V5)
    c.hline(3, 28, 24, V7)
    c.vline(2, 9, 23, C8)
    c.vline(29, 9, 23, C8)
    # LED matrix artwork: chevrons + bar
    for i in range(4):
        x = 5 + i * 6
        for d in range(4):
            c.set(x + d, 14 - d, A4 if i % 2 == 0 else T4)
            c.set(x + d, 14 + d, A4 if i % 2 == 0 else T4)
            c.set(x + d + 1, 14 - d, A5 if i % 2 == 0 else T5)
            c.set(x + d + 1, 14 + d, A5 if i % 2 == 0 else T5)
    c.set(8, 14, A2)
    c.set(20, 14, T2)
    for gx in range(5, 27, 2):
        c.set(gx, 20, V4 if (gx // 2) % 2 else V3)
    c.set(4, 10, A4)
    c.set(27, 10, V3)
    c.set(4, 22, V4)
    c.set(27, 22, T4)
    # bulbs along frame
    for gx in range(4, 28, 4):
        c.set(gx, 25, A4 if (gx // 4) % 2 else V3)
        c.set(gx, 7, V7)
    return c


def cafe_dominoes():
    c = Canvas(32, 32)
    # two domino tiles
    for tx, ty in ((8, 14), (17, 12)):
        c.rect(tx, ty, 7, 13, C3)
        c.hline(tx, tx + 6, ty, C5)
        c.vline(tx, ty + 1, ty + 12, C5)
        c.vline(tx + 6, ty + 1, ty + 12, C7)
        c.hline(tx + 1, tx + 5, ty + 6, C7)
        c.hline(tx + 1, tx + 5, ty + 7, C9)
        for px, py in ((tx + 2, ty + 2), (tx + 4, ty + 4), (tx + 2, ty + 9), (tx + 4, ty + 9), (tx + 3, ty + 11)):
            c.set(px, py, INK1)
        c.set(tx + 2, ty + 2, C5)
    # tiny espresso cups
    for cx, col in ((5, A8), (23, A6)):
        c.rect(cx, 7, 4, 4, C3)
        c.hline(cx, cx + 3, 7, C5)
        c.set(cx + 4, 8, C3)
        c.hline(cx, cx + 3, 8, col)
        c.rect(cx - 1, 11, 6, 1, C5)
    steam(c, 6, 5, 2)
    steam(c, 24, 5, 2)
    # plate rim
    c.hline(12, 19, 28, C5)
    c.hline(13, 18, 29, C9)
    return c


def arcade_cart():
    c = Canvas(32, 32)
    # cartridge body
    box(c, 8, 4, 16, 24, C8, C7, C9)
    c.rect(10, 5, 12, 2, C9)
    for gy in (7, 9):
        c.hline(10, 21, gy, C9)
    # label
    c.rect(10, 11, 12, 11, V9)
    c.hline(10, 21, 11, V5)
    c.vline(10, 12, 21, V5)
    c.vline(21, 12, 21, V7)
    # Neon Paddle mini art
    for d in range(4):
        c.set(15, 13 + d, T7)
    c.rect(12, 15, 1, 4, T4)
    c.rect(19, 14, 1, 4, V3)
    c.set(15, 15, A2)
    c.set(16, 16, A5)
    c.hline(12, 19, 19, T5)
    # grip ridges
    for gy in (23, 25):
        c.hline(11, 20, gy, C7)
    # gold contacts
    for gx in range(10, 22, 2):
        c.set(gx, 27, A5)
        c.set(gx + 1, 27, A4)
    c.hline(10, 21, 26, C9)
    c.set(13, 3, C5)
    c.set(19, 3, C5)
    return c


def neon_cocui():
    c = Canvas(32, 32)
    # soft cyan glow on the table/floor
    c.ellipse(16, 27, 10, 2, T9)
    c.hline(9, 22, 28, T8)
    # body and glowing belly
    c.ellipse(16, 21, 8, 6, T7)
    c.ellipse(16, 22, 6, 4, T5)
    c.ellipse(16, 23, 4, 2, T4)
    # hind legs and front feet
    c.ellipse(8, 24, 3, 2, T7)
    c.ellipse(24, 24, 3, 2, T7)
    c.rect(6, 26, 5, 2, T5)
    c.rect(21, 26, 5, 2, T5)
    # head and eye bumps
    c.ellipse(16, 14, 8, 5, T5)
    c.ellipse(16, 15, 6, 3, T4)
    c.disc(10, 11, 3, T5)
    c.disc(22, 11, 3, T5)
    c.disc(10, 11, 2, T2)
    c.disc(22, 11, 2, T2)
    # bright neon eyes
    c.rect(9, 11, 2, 2, INK1)
    c.rect(21, 11, 2, 2, INK1)
    c.set(9, 10, V1)
    c.set(21, 10, V1)
    # smile
    c.hline(12, 20, 17, T9)
    c.set(11, 16, T9)
    c.set(21, 16, T9)
    # amber neon spots
    c.set(13, 20, A4)
    c.set(19, 20, A4)
    c.set(16, 22, A5)
    # belly glow
    c.ellipse(16, 24, 3, 1, T2)
    # little neon sparkles
    for gx, gy, col in ((5, 9, T4), (26, 8, V3), (4, 20, A5), (27, 21, T4), (16, 5, A2),
                        (8, 4, T5), (24, 4, T5)):
        c.set(gx, gy, col)
    return c


ITEMS_D = {
    "cyber_tarot": cyber_tarot, "midnight_candle": midnight_candle, "fairy_lights": fairy_lights,
    "rain_resonator": rain_resonator, "pi_crown": pi_crown, "glitch_collage": glitch_collage,
    "coqui_lantern": coqui_lantern, "mixtape_isaac": mixtape_isaac, "empanada_batch": empanada_batch,
    "pixel_marquee": pixel_marquee, "cafe_dominoes": cafe_dominoes, "arcade_cart": arcade_cart,
    "neon_cocui": neon_cocui,
}
