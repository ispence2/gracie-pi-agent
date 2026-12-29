#!/usr/bin/env python3
"""Loft item sprites, batch A: furniture, beds, rugs, audio-visual, workbench kit."""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_loft_sprites import (  # noqa: E402
    Canvas, INK0, INK1, INK2, C9, C8, C7, C6, C5, C3,
    V9, V7, V6, V5, V4, V3, V1, A9, A8, A6, A5, A4, A2, T9, T8, T7, T5, T4, T2,
)


def box(c, x, y, w, h, body, hi=C7, lo=C9):
    c.rect(x, y, w, h, body)
    c.hline(x, x + w - 1, y, hi)
    c.hline(x, x + w - 1, y + h - 1, lo)
    c.vline(x, y, y + h - 1, hi)
    c.vline(x + w - 1, y, y + h - 1, lo)


def scr(c, x, y, w, h, bg=T9):
    c.rect(x - 1, y - 1, w + 2, h + 2, INK0)
    c.rect(x, y, w, h, bg)


def legs(c, xs, y=27, h=3, col=C9):
    for x in xs:
        c.rect(x, y, 3, h, col)


def steam(c, x, y, n=3):
    for i in range(n):
        c.set(x + (i % 2) * 2, y - i * 2, C5)
        c.set(x + 1, y - i * 2 - 1, C6)


def glyphs(c, x0, n, y0, cols=(T4, V1, A5, V3), lens=(7, 5, 8, 4)):
    for r in range(n):
        w = lens[r % len(lens)]
        c.hline(x0, x0 + w, y0 + r * 3, cols[r % len(cols)])


def lounge_couch():
    c = Canvas(64, 32)
    c.rect(4, 5, 56, 15, V7)
    c.hline(5, 58, 5, V6)
    c.hline(5, 58, 6, V5)
    for sx in (22, 42):
        c.vline(sx, 8, 19, V9)
        c.vline(sx + 1, 8, 19, V6)
    for hx in (8, 26, 46):
        c.hline(hx, hx + 11, 9, V6)
    c.rect(7, 19, 50, 6, V6)
    c.hline(8, 55, 19, V5)
    c.hline(8, 55, 24, V9)
    c.vline(22, 20, 24, V9)
    c.vline(42, 20, 24, V9)
    for ax in (2, 56):
        c.rect(ax, 10, 6, 16, V7)
        c.hline(ax + 1, ax + 4, 10, V5)
        c.vline(ax if ax == 2 else ax + 5, 11, 25, V6 if ax == 2 else V9)
        c.rect(ax, 25, 6, 2, V9)
    c.rect(10, 12, 9, 8, A5)
    c.hline(11, 17, 12, A4)
    c.hline(11, 17, 19, A6)
    c.set(12, 14, A2)
    c.rect(45, 12, 9, 8, T5)
    c.hline(46, 52, 12, T4)
    c.hline(46, 52, 19, T7)
    c.set(47, 14, T2)
    legs(c, (6, 55), 26, 3, INK0)
    c.set(2, 11, V4)
    c.set(3, 10, V3)
    c.set(60, 11, A5)
    c.set(61, 12, A6)
    return c


def loft_bed():
    c = Canvas(64, 64)
    c.rect(5, 10, 54, 16, C8)
    c.hline(6, 57, 10, C6)
    c.rect(8, 13, 48, 10, V7)
    c.hline(9, 54, 13, V6)
    c.vline(32, 14, 22, V9)
    c.rect(5, 24, 4, 6, C8)
    c.rect(55, 24, 4, 6, C8)
    c.rect(7, 26, 50, 30, V9)
    c.hline(8, 55, 26, V1)
    for px in (10, 34):
        c.rect(px, 25, 20, 10, C5)
        c.hline(px + 1, px + 18, 25, C3)
        c.hline(px + 1, px + 18, 34, C7)
        c.vline(px, 26, 33, C6)
        c.set(px + 2, 27, V1)
    c.rect(8, 38, 48, 22, V7)
    c.hline(9, 54, 38, V6)
    c.hline(9, 54, 44, V5)
    c.hline(9, 54, 45, A5)
    c.hline(9, 54, 46, A6)
    for fx in (16, 28, 40):
        c.vline(fx, 40, 58, V9)
        c.vline(fx + 1, 40, 58, V6)
    c.hline(9, 54, 59, V9)
    c.hline(10, 53, 37, V9)
    c.rect(5, 56, 54, 4, C8)
    c.hline(6, 57, 56, C6)
    c.hline(6, 57, 59, INK1)
    legs(c, (7, 54), 60, 3, INK0)
    return c


def cyber_rug():
    c = Canvas(64, 64)
    c.rect(5, 6, 54, 52, V9)
    c.rect(3, 9, 58, 46, V9)
    c.rect(2, 12, 60, 40, V9)
    c.hline(6, 57, 6, V6)
    c.hline(6, 57, 57, V7)
    c.vline(2, 12, 51, V6)
    c.vline(61, 12, 51, V7)
    c.rect(6, 10, 52, 44, V7)
    c.rect(10, 14, 44, 36, V9)
    for d in range(22):
        c.set(32 - d, 32 - d // 2, V5 if d % 3 else A5)
        c.set(32 + d, 32 - d // 2, V5 if d % 3 else A5)
        c.set(32 - d, 32 + d // 2, V6 if d % 3 else A6)
        c.set(32 + d, 32 + d // 2, V6 if d % 3 else A6)
    for d in range(9):
        c.set(32 - d, 32 - (8 - d) // 2, T5 if d > 2 else V4)
        c.set(32 + d, 32 - (8 - d) // 2, T5 if d > 2 else V4)
        c.set(32 - d, 32 + (8 - d) // 2, V4 if d > 2 else T4)
        c.set(32 + d, 32 + (8 - d) // 2, V4 if d > 2 else T4)
    c.disc(32, 32, 4, A5)
    c.disc(32, 32, 2, A2)
    c.set(31, 31, A4)
    for px, py in ((12, 16), (50, 16), (12, 46), (50, 46)):
        c.rect(px, py, 3, 3, T5)
        c.set(px + 1, py + 1, T2)
    for fx in range(4, 60, 4):
        c.set(fx, 5, V6)
        c.set(fx + 2, 58, V7)
        c.set(fx + 1, 4, V7)
    return c


def hammock():
    c = Canvas(64, 32)
    for px in (3, 57):
        c.rect(px, 5, 4, 24, C7)
        c.hline(px, px + 3, 5, C5)
        c.vline(px, 6, 28, C6)
        c.vline(px + 3, 6, 28, C9)
        c.rect(px - 1, 4, 6, 2, A5)
        c.hline(px - 1, px + 4, 9, A6)
    for x in range(7, 57):
        t = (x - 7) / 49.0
        depth = int(math.sin(t * math.pi) * 10)
        top = 10 + depth - 2
        bot = 14 + depth + 2
        for y in range(top, bot + 1):
            band = (y - top)
            col = (V6, V5, V7, A5, V7, V5, V6, V9)[band % 8]
            if band == 3 or band == 4:
                if (x // 3) % 2 == 0:
                    col = A5 if band == 3 else A6
            c.set(x, y, col)
    for x in range(7, 57, 4):
        depth = int(math.sin((x - 7) / 49.0 * math.pi) * 10)
        c.vline(x, 10 + depth - 2, 14 + depth + 2, V9)
    # fringes at both ends
    for fx in range(8, 20, 2):
        c.set(fx, 16 - (fx - 8) // 2, V6)
    for fx in range(44, 56, 2):
        c.set(fx, 16 - (56 - fx) // 2, V6)
    return c


def pinball_table():
    c = Canvas(64, 64)
    # backboard
    c.rect(8, 4, 48, 16, V9)
    c.hline(9, 54, 4, V5)
    c.rect(11, 7, 42, 9, INK1)
    for i, col in enumerate((A5, T4, V3, A4, T4, V3, A5)):
        c.rect(13 + i * 5, 9, 3, 5, col)
        c.set(14 + i * 5, 10, A2 if col != T4 else T2)
    # cabinet body (slanted playfield)
    c.rect(5, 20, 54, 10, C8)
    c.hline(6, 57, 20, C6)
    c.rect(7, 30, 50, 18, V9)
    c.hline(8, 55, 30, V5)
    c.vline(7, 31, 47, V7)
    c.vline(56, 31, 47, V7)
    # playfield
    c.rect(10, 26, 40, 16, T8)
    c.hline(11, 49, 26, T9)
    for bx, by, col in ((20, 31, A5), (34, 29, V3), (42, 35, T4)):
        c.disc(bx, by, 3, col)
        c.disc(bx, by, 1, A2 if col == A5 else V1)
    c.disc(16, 37, 2, A4)
    c.disc(28, 36, 2, T5)
    c.disc(24, 30, 2, A5)
    # flippers and ball
    c.hline(17, 23, 40, A4)
    c.hline(27, 33, 40, A4)
    c.set(24, 39, A2)
    c.set(25, 39, A5)
    # plunger lane
    c.rect(52, 26, 3, 16, C8)
    c.vline(53, 27, 40, C5)
    c.set(53, 41, A5)
    # legs
    legs(c, (8, 53), 48, 12, C7)
    c.rect(8, 48, 3, 12, C7)
    c.rect(53, 48, 3, 12, C7)
    c.hline(8, 10, 48, C5)
    c.hline(53, 55, 48, C5)
    c.rect(12, 46, 40, 2, C8)
    c.set(11, 22, T5)
    c.set(52, 22, T5)
    return c


def koi_pond():
    c = Canvas(64, 64)
    c.disc(32, 33, 28, C7)
    c.disc(32, 33, 26, C8)
    c.disc(32, 33, 24, C6)
    c.disc(32, 33, 22, T9)
    c.disc(32, 33, 20, T8)
    for i in range(10):
        c.set(18 + (i * 11) % 30, 20 + (i * 7) % 26, C5)
        c.set(14 + (i * 13) % 38, 28 + (i * 5) % 18, C3 if i % 3 == 0 else C7)
    for r in (6, 11, 16):
        c.ring(32, 33, r, T7, 150 + r * 5, 330 - r * 3)
    # koi fish A (amber)
    c.ellipse(24, 29, 6, 3, A5)
    c.hline(20, 27, 28, A4)
    c.set(22, 28, A2)
    c.set(29, 29, A6)
    c.rect(17, 27, 3, 4, A5)
    c.set(16, 26, A4)
    c.set(16, 32, A4)
    c.set(19, 29, INK1)
    # koi fish B (violet)
    c.ellipse(42, 40, 5, 3, V4)
    c.hline(39, 45, 39, V3)
    c.set(44, 40, V7)
    c.rect(47, 38, 3, 4, V5)
    c.set(50, 37, V3)
    c.set(50, 43, V3)
    c.set(40, 40, INK1)
    # lily pads
    for px, py in ((16, 42), (46, 22), (30, 50)):
        c.disc(px, py, 4, T5)
        c.disc(px - 1, py - 1, 2, T4)
        c.set(px + 2, py, T7)
        c.set(px, py, V4 if px == 30 else A5)
    for gx, gy in ((12, 24), (52, 32), (36, 14)):
        c.set(gx, gy, T4)
        c.set(gx + 2, gy - 1, T2)
    return c


def crt_tv():
    c = Canvas(32, 32)
    # antenna
    c.vline(14, 3, 6, C3)
    c.vline(15, 3, 6, C5)
    c.vline(22, 2, 6, C3)
    c.set(13, 2, A5)
    c.set(23, 1, V3)
    box(c, 3, 7, 26, 19, C8, C7, C9)
    c.rect(5, 9, 17, 13, INK0)
    c.rect(6, 10, 15, 11, T8)
    for y in range(11, 21, 2):
        c.hline(6, 20, y, T9)
    glyphs(c, 8, 4, 11, (T2, V1, A4, T4), (8, 5, 9, 6))
    c.vline(23, 9, 14, C5)
    c.set(23, 10, C3)
    c.set(24, 10, C5)
    c.rect(22, 16, 4, 2, C5)
    c.set(23, 17, A5)
    c.set(25, 17, T4)
    for gx in (8, 10, 12, 14):
        c.hline(7, 20, 22, C7)
        break
    c.rect(6, 26, 4, 2, INK0)
    c.rect(22, 26, 4, 2, INK0)
    c.set(27, 22, T4)
    return c


def casio_sa2():
    c = Canvas(32, 32)
    box(c, 2, 10, 28, 16, C8, C7, C9)
    c.rect(2, 10, 28, 2, A5)
    c.hline(3, 28, 10, A4)
    # display
    c.rect(5, 13, 9, 3, V9)
    c.hline(6, 8, 14, T4)
    c.set(11, 14, A5)
    # speaker dots
    for gx in range(17, 27, 2):
        c.set(gx, 14, C9)
    # keys
    c.rect(4, 18, 24, 6, C3)
    for kx in range(5, 28, 2):
        c.vline(kx, 18, 23, C5)
    for kx in range(6, 27, 3):
        c.rect(kx, 18, 2, 3, INK1)
    c.hline(4, 27, 24, C5)
    c.hline(4, 27, 23, C9)
    c.set(26, 21, A5)
    c.set(28, 21, V4)
    legs(c, (4, 25), 26, 2, INK0)
    c.set(3, 11, V4)
    return c


def contact_mic():
    c = Canvas(32, 32)
    c.disc(11, 18, 7, C3)
    c.disc(11, 18, 5, C5)
    c.disc(11, 18, 3, A6)
    c.disc(11, 18, 1, A4)
    c.ring(11, 18, 8, C9, 60, 300)
    # wires
    for x, y, col in ((17, 20, A6), (19, 21, A5), (21, 22, A6), (23, 24, V4), (24, 26, V3), (22, 27, A6)):
        c.set(x, y, col)
    box(c, 23, 24, 6, 3, C8, C7, C9)
    c.rect(28, 25, 2, 2, C3)
    # clip
    c.rect(4, 26, 10, 2, C8)
    c.hline(4, 13, 26, C6)
    c.set(5, 27, INK1)
    # sound arcs
    for r in (10, 13):
        c.ring(11, 18, r, T5, 285, 355)
    c.set(23, 15, V4)
    c.set(25, 18, V3)
    return c


def neon_lamp():
    c = Canvas(32, 32)
    c.rect(10, 27, 12, 3, INK1)
    c.hline(11, 20, 27, C7)
    c.rect(15, 15, 2, 12, C5)
    c.vline(15, 15, 26, C3)
    for y in range(5, 16):
        t = (y - 5) / 10.0
        half = int(3 + t * 6)
        c.hline(16 - half, 15 + half, y, V5)
        c.hline(16 - half, 16 - half + 1, y, V3)
        c.hline(15 + half - 1, 15 + half, y, V7)
    c.hline(8, 23, 14, V1)
    c.hline(9, 22, 15, A5)
    c.hline(12, 19, 6, A4)
    for gx, gy, col in ((7, 8, V4), (24, 9, V3), (9, 3, V4), (22, 3, V7), (16, 2, V3), (26, 13, A5)):
        c.set(gx, gy, col)
    return c


def beanbag():
    c = Canvas(32, 32)
    c.ellipse(16, 20, 12, 8, V7)
    c.ellipse(15, 18, 10, 6, V6)
    c.ellipse(13, 16, 5, 3, V5)
    c.hline(8, 24, 27, V9)
    c.disc(16, 15, 3, V9)
    c.set(16, 14, V9)
    c.set(14, 15, V7)
    for x, y in ((7, 21), (9, 24), (22, 23), (24, 19)):
        c.set(x, y, V9)
    c.set(8, 14, V4)
    c.set(23, 15, V9)
    c.rect(13, 14, 4, 3, A5)
    c.set(14, 14, A4)
    c.hline(10, 21, 26, INK1)
    return c


def lava_lamp():
    c = Canvas(32, 32)
    c.rect(11, 26, 10, 3, C8)
    c.hline(11, 20, 26, C6)
    c.hline(12, 19, 29, INK1)
    c.rect(13, 5, 6, 3, C5)
    c.hline(13, 18, 5, C3)
    c.vline(14, 5, 7, C3)
    for y in range(8, 26):
        t = (y - 8) / 17.0
        half = 2 + int(math.sin(t * math.pi) * 4)
        c.hline(16 - half, 15 + half, y, V7)
        c.set(16 - half, y, V5)
        c.set(15 + half, y, V9)
    c.disc(15, 22, 3, A5)
    c.set(14, 21, A4)
    c.disc(17, 14, 2, V4)
    c.disc(14, 16, 1, V1)
    c.set(13, 11, V3)
    c.set(19, 19, V3)
    for gx, gy in ((8, 12), (23, 16), (10, 20), (22, 22)):
        c.set(gx, gy, V4)
    return c


def disco_ball():
    c = Canvas(32, 32)
    c.vline(16, 2, 6, C5)
    c.rect(15, 1, 3, 2, C8)
    c.disc(16, 14, 8, C5)
    for y in range(6, 23):
        for x in range(8, 25):
            if c.get(x, y) is not None:
                k = (x + y * 2) % 5
                if k == 0:
                    c.set(x, y, C3)
                elif k == 1:
                    c.set(x, y, V3)
                elif k == 2:
                    c.set(x, y, C6 if (x // 2 + y // 2) % 2 else C7)
                elif k == 3:
                    c.set(x, y, T4 if (x + y) % 3 == 0 else V4)
                elif k == 4:
                    c.set(x, y, A4 if x < 18 else C5)
    c.ring(16, 14, 8, C3, 200, 320)
    for gx, gy, col in ((4, 8, A2), (27, 10, T2), (6, 23, V1), (25, 24, A4), (16, 27, V3)):
        c.set(gx, gy, col)
    return c


def canopy_bed():
    c = Canvas(32, 32)
    c.rect(4, 4, 3, 26, V7)
    c.rect(25, 4, 3, 26, V7)
    c.vline(4, 4, 29, V6)
    c.vline(27, 4, 29, V9)
    c.rect(4, 4, 24, 7, V7)
    c.hline(5, 26, 4, V5)
    c.hline(5, 26, 10, A5)
    c.hline(5, 26, 11, A6)
    for dx in (6, 13, 20):
        c.set(dx, 12, A4)
    c.rect(4, 12, 3, 14, V9)
    c.rect(25, 12, 3, 14, V9)
    c.vline(6, 13, 24, V6)
    c.vline(25, 13, 24, V7)
    c.rect(7, 20, 18, 7, C5)
    c.hline(8, 23, 20, C3)
    c.hline(8, 23, 26, C7)
    c.rect(9, 17, 6, 4, V1)
    c.hline(10, 13, 17, C3)
    c.rect(18, 18, 5, 3, A5)
    c.hline(19, 21, 18, A4)
    c.hline(7, 24, 27, V9)
    c.rect(6, 29, 3, 2, INK0)
    c.rect(23, 29, 3, 2, INK0)
    c.set(4, 5, V3)
    c.set(5, 4, V4)
    return c


def cyber_cat():
    c = Canvas(32, 32)
    # tail
    for x, y, col in ((24, 24, V5), (26, 23, V4), (27, 21, V5), (27, 19, V4), (26, 17, T5), (25, 16, T4)):
        c.set(x, y, col)
        c.set(x + 1, y, V7)
    # body
    c.rect(10, 16, 12, 10, C8)
    c.hline(11, 20, 16, C7)
    c.hline(11, 20, 25, C9)
    c.vline(10, 17, 24, C6)
    c.rect(13, 19, 6, 4, C9)
    c.set(15, 20, T4)
    c.set(17, 21, V4)
    # head + ears
    c.rect(9, 9, 13, 8, C8)
    c.rect(10, 8, 3, 2, V7)
    c.rect(18, 8, 3, 2, V7)
    c.set(11, 9, V5)
    c.set(19, 9, V5)
    c.hline(10, 20, 9, C6)
    c.rect(11, 11, 3, 2, INK0)
    c.rect(17, 11, 3, 2, INK0)
    c.set(12, 12, T4)
    c.set(18, 12, T4)
    c.set(15, 13, A5)
    c.set(16, 13, A5)
    c.hline(13, 17, 15, C7)
    # collar + paws
    c.hline(10, 20, 17, A5)
    c.set(15, 17, A4)
    c.rect(11, 26, 3, 2, INK0)
    c.rect(18, 26, 3, 2, INK0)
    c.set(22, 17, T5)
    return c


def polaroid_wall():
    c = Canvas(32, 32)
    c.hline(2, 29, 6, C6)
    for px, py, bg, art in ((4, 8, V5, "sun"), (17, 6, T7, "rain"), (11, 18, A5, "cat"), (21, 17, V9, "city")):
        c.rect(px, py, 11, 12, C3)
        c.rect(px + 2, py + 2, 9, 7, bg)
        if art == "sun":
            c.disc(px + 6, py + 5, 2, A4)
            c.set(px + 3, py + 8, V9)
            c.set(px + 8, py + 8, V9)
        elif art == "rain":
            for rx in (3, 6, 8):
                c.vline(px + rx, py + 3, py + 7, T4 if rx == 6 else T5)
        elif art == "cat":
            c.rect(px + 4, py + 5, 4, 3, INK1)
            c.set(px + 4, py + 4, INK1)
            c.set(px + 7, py + 4, INK1)
            c.set(px + 5, py + 6, A2)
        else:
            for i, bx in enumerate((2, 5, 8)):
                c.rect(px + bx, py + 4 + i % 2, 2, 5 - i % 2, INK1)
                c.set(px + bx, py + 5, A4)
        c.set(px + 5, py, A5)
        c.set(px + 6, py, A4)
    return c


def incense_burner():
    c = Canvas(32, 32)
    c.rect(8, 28, 16, 2, C9)
    c.hline(8, 23, 28, C8)
    c.ellipse(16, 24, 8, 3, A8)
    c.ellipse(16, 22, 8, 3, A6)
    c.ellipse(16, 21, 6, 2, A5)
    c.hline(11, 21, 21, A4)
    c.set(13, 20, A2)
    c.rect(9, 25, 14, 1, A8)
    # incense stick
    for x, y, col in ((19, 20, A8), (20, 19, A6), (21, 18, A6), (22, 16, A6), (23, 14, A8)):
        c.set(x, y, col)
    c.set(24, 13, A4)
    c.set(24, 12, A5)
    # smoke
    for x, y, col in ((24, 10, C5), (23, 8, C6), (24, 6, C5), (22, 4, C6), (23, 2, C5), (21, 1, C7), (25, 7, C7)):
        c.set(x, y, col)
    c.set(24, 11, V3)
    return c


def diagnostic_pdt():
    c = Canvas(32, 32)
    c.rect(7, 5, 18, 24, C8)
    c.hline(8, 23, 5, C7)
    c.hline(8, 23, 28, C9)
    c.vline(7, 6, 27, C6)
    c.vline(24, 6, 27, C9)
    c.rect(10, 4, 3, 2, C5)
    c.set(11, 3, V4)
    scr(c, 9, 8, 12, 9, T9)
    for gx, gy in ((11, 11), (13, 10), (15, 12), (17, 9), (19, 11)):
        c.set(gx, gy, T4)
    c.hline(10, 19, 13, T5)
    c.hline(10, 14, 15, V1)
    c.set(19, 14, A5)
    for i, col in enumerate((C5, A5, T5, C5, V4, C5)):
        c.rect(10 + i * 2, 19 + (i // 3) * 3, 2, 2, col)
    c.rect(10, 25, 12, 2, C9)
    c.hline(11, 20, 25, C7)
    c.set(23, 26, T4)
    return c


def bookshelf():
    c = Canvas(32, 32)
    box(c, 4, 3, 24, 27, C8, C7, C9)
    c.rect(6, 5, 20, 23, C9)
    cols = (V5, A5, T5, V3, A4, C5, V1, T7, A6, V4, C3, A5)
    for si, sy in enumerate((12, 20, 27)):
        c.hline(6, 25, sy, C6)
        c.hline(6, 25, sy - 1, C7)
        bx = 7
        i = si * 4
        while bx < 24:
            bw = 2 + (i * 3) % 2
            bh = 5 + (i * 5 + si) % 4
            col = cols[i % len(cols)]
            c.rect(bx, sy - bh, bw, bh, col)
            c.vline(bx, sy - bh, sy - 1, V9 if col in (V5, V4, V3, V1, T5, T7) else A8)
            bx += bw + 1
            i += 1
    # plant on top shelf
    c.rect(9, 15, 4, 4, A8)
    c.set(10, 14, T5)
    c.set(11, 13, T4)
    c.set(12, 14, T7)
    c.rect(4, 29, 4, 2, INK0)
    c.rect(24, 29, 4, 2, INK0)
    c.set(5, 4, V3)
    return c


def printer_3d():
    c = Canvas(32, 32)
    # base
    box(c, 4, 19, 24, 8, C8, C7, C9)
    c.rect(6, 21, 8, 3, V9)
    c.hline(7, 11, 22, T4)
    c.set(10, 22, A5)
    c.rect(18, 21, 3, 3, A5)
    c.hline(19, 20, 21, A4)
    c.rect(23, 21, 3, 3, C5)
    # gantry
    c.rect(6, 5, 20, 3, V7)
    c.hline(7, 24, 5, V5)
    c.rect(6, 8, 2, 11, C5)
    c.rect(24, 8, 2, 11, C5)
    c.vline(6, 8, 18, C3)
    c.vline(25, 8, 18, C7)
    # print head
    c.rect(12, 8, 7, 6, C5)
    c.hline(13, 18, 8, C3)
    c.rect(14, 11, 3, 2, INK1)
    c.set(15, 13, T4)
    # printed vase on plate
    c.rect(10, 18, 11, 2, C6)
    c.hline(10, 20, 18, C3)
    c.rect(14, 12, 3, 5, V4)
    c.rect(13, 14, 5, 3, V5)
    c.hline(14, 16, 12, V3)
    c.set(15, 13, V1)
    # spool
    c.disc(28, 12, 3, V6)
    c.disc(28, 12, 1, C3)
    c.set(28, 9, A5)
    return c


ITEMS_A = {
    "lounge_couch": lounge_couch, "loft_bed": loft_bed, "cyber_rug": cyber_rug, "hammock": hammock,
    "pinball_table": pinball_table, "koi_pond": koi_pond, "crt_tv": crt_tv, "casio_sa2": casio_sa2,
    "contact_mic": contact_mic, "neon_lamp": neon_lamp, "beanbag": beanbag, "lava_lamp": lava_lamp,
    "disco_ball": disco_ball, "canopy_bed": canopy_bed, "cyber_cat": cyber_cat,
    "polaroid_wall": polaroid_wall, "incense_burner": incense_burner, "diagnostic_pdt": diagnostic_pdt,
    "bookshelf": bookshelf, "printer_3d": printer_3d,
}
