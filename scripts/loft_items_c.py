#!/usr/bin/env python3
"""Loft item sprites, batch C: lounge, storage, crafted gear and food."""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_loft_sprites import (  # noqa: E402
    Canvas, INK0, INK1, INK2, C9, C8, C7, C6, C5, C3,
    V9, V7, V6, V5, V4, V3, V1, A9, A8, A6, A5, A4, A2, T9, T8, T7, T5, T4, T2,
)
from loft_items_base import box, scr, legs, steam, glyphs  # noqa: E402


def reading_lamp():
    c = Canvas(32, 32)
    c.rect(10, 27, 12, 3, INK1)
    c.hline(11, 20, 27, C7)
    c.rect(15, 15, 2, 12, C5)
    c.vline(15, 15, 26, C3)
    for y in range(5, 16):
        t = (y - 5) / 10.0
        half = int(3 + t * 6)
        c.hline(16 - half, 15 + half, y, A6)
        c.hline(16 - half, 16 - half + 1, y, A5)
        c.hline(15 + half - 1, 15 + half, y, A8)
        if y < 8:
            c.hline(16 - half + 1, 15 + half - 1, y, A5)
    c.hline(10, 21, 14, A4)
    c.hline(11, 20, 15, A2)
    c.set(26, 15, C3)
    c.vline(26, 16, 20, C5)
    c.set(26, 21, A5)
    for gx, gy in ((8, 7), (24, 8), (10, 4), (23, 4), (16, 2), (27, 13), (6, 12), (16, 17)):
        c.set(gx, gy, A4 if gy < 14 else A6)
    c.set(9, 23, A9)
    c.set(22, 23, A9)
    return c


def neon_jukebox():
    c = Canvas(32, 32)
    # arch body
    c.rect(6, 8, 20, 21, V9)
    c.ellipse(16, 9, 10, 6, V9)
    c.rect(6, 9, 20, 20, V9)
    c.hline(8, 23, 29, INK0)
    # neon arch tubes
    c.ring(16, 10, 8, A5, 185, 355)
    c.ring(16, 10, 6, V3, 185, 355)
    c.ring(16, 10, 4, T4, 185, 355)
    c.set(9, 27, V4)
    c.vline(7, 12, 26, V5)
    c.vline(24, 12, 26, V5)
    for gx, gy in ((8, 13), (8, 18), (8, 23), (23, 13), (23, 18), (23, 23)):
        c.set(gx, gy, A5)
    # window + record
    c.rect(10, 12, 12, 8, INK0)
    c.disc(16, 16, 3, C5)
    c.disc(16, 16, 1, A5)
    c.vline(11, 13, 18, V4)
    c.vline(20, 13, 18, T4)
    c.set(12, 13, A4)
    c.set(19, 13, A4)
    # speaker grille
    c.rect(10, 21, 12, 5, C8)
    for gy in (22, 24, 26):
        c.hline(11, 20, gy, INK1)
    c.hline(10, 21, 21, C6)
    c.hline(10, 21, 25, C9)
    # base + coin slot
    c.rect(8, 27, 16, 3, C8)
    c.hline(9, 22, 27, C6)
    c.rect(15, 27, 2, 2, A5)
    c.set(15, 27, A2)
    return c


def film_projector():
    c = Canvas(32, 32)
    # reels
    for cx, cy, r in ((10, 9, 5), (22, 11, 5)):
        c.disc(cx, cy, r, C3)
        c.disc(cx, cy, r - 1, C5)
        c.disc(cx, cy, 1, INK0)
        for a in range(0, 360, 90):
            c.set(int(cx + math.cos(math.radians(a + 30)) * 3), int(cy + math.sin(math.radians(a + 30)) * 3), INK1)
        c.ring(cx, cy, r, C8, 180, 330)
    c.hline(8, 14, 15, C7)
    c.hline(18, 24, 15, C7)
    # body
    box(c, 4, 15, 18, 11, C8, C7, C9)
    c.rect(7, 17, 5, 4, V9)
    c.hline(8, 10, 18, T4)
    c.set(16, 18, A5)
    c.set(19, 20, V4)
    c.rect(14, 21, 4, 2, C7)
    # lens + light
    c.rect(22, 18, 4, 4, C5)
    c.hline(23, 25, 18, C3)
    c.rect(26, 19, 2, 2, A4)
    for i in range(6):
        c.set(28 - i // 3, 18 - i, A5 if i % 2 else A4)
        c.set(28 - i // 3, 21 + i, A5 if i % 2 else A6)
    for i in range(4):
        c.hline(28 + 0, 29, 19 + i, A5)
    # legs
    c.rect(6, 26, 3, 4, C7)
    c.rect(17, 26, 3, 4, C7)
    c.hline(6, 9, 30, INK0)
    c.hline(17, 20, 30, INK0)
    c.set(5, 16, C6)
    return c


def cafe_table():
    c = Canvas(32, 32)
    # pedestal
    c.rect(15, 18, 2, 10, C8)
    c.vline(15, 18, 27, C6)
    c.hline(11, 20, 28, C8)
    c.hline(12, 19, 29, INK0)
    c.rect(16, 20, 1, 8, C9)
    # table top
    c.ellipse(16, 15, 12, 5, A8)
    c.ellipse(16, 13, 12, 5, A6)
    c.ellipse(15, 12, 10, 4, A5)
    c.hline(8, 21, 10, A4)
    c.hline(9, 18, 17, A8)
    # two cups
    for cx in (10, 21):
        c.rect(cx, 9, 4, 3, C3)
        c.hline(cx, cx + 3, 9, C5)
        c.set(cx + 4, 10, C3)
        c.set(cx + 1, 9, A8)
        c.set(cx + 2, 9, A6)
    steam(c, 11, 7, 2)
    steam(c, 22, 7, 2)
    # small plate
    c.rect(15, 12, 4, 1, C5)
    c.set(16, 12, A4)
    c.set(17, 12, A4)
    return c


def snack_pantry():
    c = Canvas(32, 32)
    box(c, 4, 4, 24, 25, C8, C7, C9)
    c.hline(5, 26, 4, C6)
    c.vline(15, 7, 26, C9)
    c.vline(16, 7, 26, C7)
    for px in (7, 18):
        c.rect(px, 8, 7, 17, V9)
        c.hline(px, px + 6, 8, V7)
        c.vline(px, 9, 24, V7)
    snacks = ((9, 11, A5), (12, 14, A8), (9, 18, T5), (12, 21, A4), (20, 10, V4), (23, 13, A5),
              (20, 16, T7), (23, 19, A6), (20, 22, V3))
    for sx, sy, col in snacks:
        c.rect(sx, sy, 2, 3, col)
        c.set(sx, sy, A2 if col in (A5, A4) else C3)
    c.rect(20, 23, 4, 2, A8)
    c.rect(13, 17, 1, 5, C3)
    c.rect(17, 17, 1, 5, C3)
    legs(c, (5, 24), 29, 2, INK0)
    c.set(6, 5, A5)
    c.set(25, 5, V4)
    return c


def game_shelf():
    c = Canvas(32, 32)
    box(c, 3, 4, 26, 25, C8, C7, C9)
    c.rect(5, 6, 22, 21, C9)
    cols = (V5, A5, T5, V3, A4, V4, T7, V1, A6, C5)
    for si, sy in enumerate((12, 19, 26)):
        c.hline(5, 26, sy, C6)
        c.hline(5, 26, sy - 1, C7)
        for i in range(4):
            gx = 6 + i * 5
            col = cols[(si * 4 + i) % len(cols)]
            tilt = 1 if (si + i) % 5 == 0 else 0
            c.rect(gx + tilt, sy - 5, 4, 5, C7)
            c.hline(gx + tilt, gx + tilt + 3, sy - 5, C6)
            c.rect(gx + tilt + 1, sy - 4, 2, 2, col)
            c.set(gx + tilt + 1, sy - 4, A2 if col == A5 else V1)
    c.set(4, 5, T4)
    c.rect(3, 29, 4, 2, INK0)
    c.rect(25, 29, 4, 2, INK0)
    return c


def keepsake_trunk():
    c = Canvas(32, 32)
    c.rect(4, 12, 24, 15, A8)
    c.hline(5, 26, 12, A6)
    c.rect(4, 8, 24, 6, A6)
    c.hline(5, 26, 8, A5)
    c.hline(6, 25, 7, A6)
    c.ellipse(16, 8, 12, 3, A6)
    c.hline(6, 26, 14, INK1)
    # bands
    for bx in (8, 22):
        c.rect(bx, 7, 3, 20, C5)
        c.vline(bx, 7, 26, C3)
        c.vline(bx + 2, 7, 26, C7)
    c.hline(5, 26, 21, C5)
    c.hline(5, 26, 20, C3)
    # latch + corners
    c.rect(14, 13, 4, 4, A5)
    c.rect(15, 14, 2, 2, A2)
    c.set(16, 15, INK1)
    for cx, cy in ((4, 26), (25, 26)):
        c.rect(cx, cy, 3, 2, C3)
    # keepsake glow peeking
    c.set(15, 6, V3)
    c.set(17, 5, A4)
    c.rect(5, 27, 4, 2, INK0)
    c.rect(23, 27, 4, 2, INK0)
    return c


def comic_spinner():
    c = Canvas(32, 32)
    c.rect(15, 5, 2, 23, C5)
    c.vline(15, 5, 27, C3)
    c.rect(10, 28, 12, 2, C8)
    c.hline(11, 20, 28, C6)
    c.ellipse(16, 10, 8, 3, V7)
    c.hline(10, 21, 9, V5)
    c.rect(13, 6, 6, 3, A5)
    c.hline(14, 17, 6, A4)
    c.set(16, 7, A2)
    comics = ((4, 13, V5), (9, 15, A5), (14, 12, T5), (19, 15, V3), (23, 13, A4),
              (5, 20, T7), (10, 22, V1), (15, 19, A6), (20, 22, C5), (23, 20, V4),
              (4, 25, A5), (10, 26, V5), (15, 24, T4), (20, 26, A4), (24, 25, V3))
    for i, (tx, ty, col) in enumerate(comics):
        c.rect(tx, ty, 4, 6, col)
        c.hline(tx, tx + 3, ty, V1 if col in (V5, V3, V4, V1, T5, T7) else A2)
        c.set(tx + 1, ty + 2, C3)
        c.set(tx + 2, ty + 3, INK1)
        c.vline(tx + 3, ty + 1, ty + 5, C9)
    c.ring(8, 17, 4, C5, 40, 230)
    c.ring(24, 17, 4, C5, 220, 50)
    c.ring(8, 24, 4, C5, 40, 230)
    c.ring(24, 24, 4, C5, 220, 50)
    return c


def arcade_stool():
    c = Canvas(32, 32)
    # seat
    c.ellipse(16, 12, 11, 5, V7)
    c.ellipse(15, 10, 9, 4, V6)
    c.ellipse(13, 9, 5, 2, V5)
    c.hline(6, 25, 12, T5)
    c.hline(8, 23, 13, T4)
    c.hline(7, 24, 15, V9)
    # pole + base
    c.rect(15, 16, 2, 10, C5)
    c.vline(15, 16, 25, C3)
    c.vline(16, 16, 25, C7)
    c.ellipse(16, 27, 10, 3, C8)
    c.ellipse(16, 26, 9, 2, C7)
    c.hline(7, 24, 29, INK0)
    c.ring(16, 27, 9, V4, 20, 160)
    c.set(16, 21, A5)
    c.set(9, 9, V3)
    return c


def dembow_box():
    c = Canvas(32, 32)
    # wires first
    for x, y, col in ((9, 10, V4), (8, 8, V3), (11, 9, A5), (12, 7, A4), (21, 9, T4), (23, 8, T5), (24, 11, A5)):
        c.set(x, y, col)
    box(c, 4, 11, 24, 15, C8, C7, C9)
    c.rect(6, 13, 20, 5, C9)
    c.hline(6, 25, 13, C7)
    # step pads
    for i in range(4):
        for j in range(2):
            px = 7 + i * 3
            py = 14 + j * 2
            lit = (i * 2 + j) % 3 != 0
            col = (A5, A4, T4, V4)[(i + j) % 4] if lit else V9
            c.rect(px, py, 2, 1, col)
            if lit:
                c.set(px, py, A2 if col in (A5, A4) else T2)
    # knobs
    for i, col in enumerate((C3, A5, T5, V4)):
        kx = 7 + i * 5
        c.rect(kx, 20, 3, 3, C5)
        c.set(kx + 1, 21, col)
        c.set(kx, 20, C3)
        c.set(kx + 2, 22, C9)
    # side jack + LED
    c.rect(26, 17, 2, 2, C3)
    c.set(5, 12, A5)
    c.set(5, 24, T4)
    c.hline(7, 24, 24, A9)
    legs(c, (5, 24), 26, 2, INK0)
    return c


def lofi_tape():
    c = Canvas(32, 32)
    box(c, 4, 8, 24, 17, V7, V6, V9)
    c.rect(4, 8, 24, 3, V5)
    c.hline(5, 26, 8, V3)
    c.rect(6, 12, 20, 10, INK1)
    c.hline(7, 24, 12, C9)
    # reels
    for cx in (11, 20):
        c.disc(cx, 17, 3, C3)
        c.ring(cx, 17, 3, C5, 180, 330)
        c.disc(cx, 17, 1, A5)
        c.set(cx, 14, A6)
        c.set(cx + 2, 18, C9)
    c.hline(12, 19, 20, A6)
    c.rect(8, 22, 16, 2, C7)
    c.hline(9, 22, 22, C5)
    # label + hearts
    c.rect(17, 13, 6, 3, V1)
    c.set(22, 14, V4)
    c.set(12, 5, V3)
    c.set(14, 4, V1)
    c.set(19, 5, A5)
    # screws
    for sx, sy in ((6, 10), (25, 10), (6, 23), (25, 23)):
        c.set(sx, sy, C5)
    return c


def iced_colada():
    c = Canvas(32, 32)
    # straw
    for x, y in ((20, 4), (19, 5), (19, 6), (18, 7), (18, 8)):
        c.set(x, y, V3)
        c.set(x + 1, y, V4)
    c.set(21, 3, A5)
    # glass
    c.rect(10, 9, 12, 18, C3)
    c.rect(12, 10, 8, 17, A8)
    c.rect(12, 17, 8, 10, A6)
    c.hline(12, 19, 17, A9)
    # foam top
    c.rect(11, 7, 10, 3, A2)
    c.hline(12, 19, 6, A4)
    c.hline(12, 18, 5, A2)
    c.set(13, 7, V1)
    c.set(17, 8, A4)
    # ice
    for ix, iy in ((12, 12), (16, 14), (14, 19), (17, 21)):
        c.rect(ix, iy, 2, 2, V1)
        c.set(ix, iy, T2)
    # glass edges + condensation
    c.vline(10, 9, 26, C3)
    c.vline(21, 9, 26, C5)
    c.hline(10, 21, 10, C5)
    c.hline(11, 20, 26, C7)
    for gx, gy in ((9, 14), (9, 20), (22, 16), (22, 22), (13, 24), (18, 23)):
        c.set(gx, gy, T4)
    c.rect(8, 27, 16, 2, C8)
    c.hline(9, 22, 27, C6)
    return c


def neon_terrarium():
    c = Canvas(32, 32)
    # glass jar
    c.rect(7, 9, 18, 18, C3)
    c.rect(9, 11, 14, 14, T9)
    c.hline(8, 23, 9, C5)
    c.vline(7, 10, 26, C3)
    c.vline(24, 10, 26, C7)
    # lid
    c.rect(9, 6, 14, 3, C8)
    c.hline(10, 21, 6, C5)
    c.set(19, 5, C5)
    c.set(19, 4, C3)
    # soil
    c.rect(9, 23, 14, 4, A8)
    c.hline(9, 22, 23, A6)
    c.set(12, 24, A9)
    c.set(18, 25, A9)
    # plants
    for sx, sy, col in ((11, 23, T5), (14, 21, T4), (17, 22, V4), (20, 21, T5), (16, 19, V3)):
        c.vline(sx, sy - 4, sy, T7)
        c.ellipse(sx, sy - 5, 2, 2, col)
        c.set(sx, sy - 6, T2 if col in (T5, T4) else V1)
    c.rect(14, 15, 5, 1, A5)
    c.set(16, 14, A4)
    # glowing spores
    for gx, gy, col in ((8, 14, T2), (6, 20, V4), (25, 15, T4), (26, 22, V3), (10, 4, T2), (22, 3, V3), (15, 2, T4)):
        c.set(gx, gy, col)
    c.rect(8, 27, 16, 2, C8)
    c.hline(9, 22, 27, C6)
    return c


def coquito_bottle():
    c = Canvas(32, 32)
    # bottle
    c.rect(11, 12, 12, 16, A2)
    c.rect(13, 13, 8, 14, A4)
    c.rect(13, 19, 8, 8, A2)
    c.vline(11, 12, 27, C3)
    c.vline(22, 12, 27, C5)
    c.hline(11, 22, 12, C3)
    c.hline(12, 21, 27, A6)
    # shoulders + neck
    c.rect(12, 10, 10, 2, A2)
    c.set(12, 10, C3)
    c.set(21, 10, C5)
    c.rect(14, 6, 6, 5, C3)
    c.rect(15, 7, 4, 4, A2)
    c.hline(14, 19, 6, A4)
    c.rect(14, 4, 6, 2, A5)
    c.hline(14, 19, 4, A2)
    c.set(15, 5, A6)
    # label
    c.rect(12, 16, 10, 6, V7)
    c.hline(12, 21, 16, V5)
    c.hline(12, 21, 21, V9)
    for d in range(2):
        c.set(16 - d, 18 + d, A5)
        c.set(17 + d, 18 + d, A5)
        c.set(17 + d, 19 - d, A4)
    c.set(16, 19, A2)
    # glass highlight
    c.vline(13, 14, 26, A2)
    c.set(15, 13, C3)
    # cinnamon / star anise at base
    c.rect(8, 28, 16, 1, C9)
    c.set(23, 27, A8)
    c.set(24, 26, A6)
    c.set(8, 26, A8)
    return c


def tostones_plate():
    c = Canvas(32, 32)
    c.ellipse(15, 22, 13, 6, C5)
    c.ellipse(15, 20, 13, 6, C3)
    c.ellipse(15, 20, 10, 4, C5)
    c.hline(6, 24, 15, C5)
    c.hline(8, 22, 25, C9)
    # tostones stack
    for tx, ty, col in ((8, 18, A5), (13, 16, A6), (18, 18, A5), (11, 14, A4), (16, 20, A4), (9, 21, A5)):
        c.ellipse(tx, ty, 4, 2, col)
        c.hline(tx - 2, tx + 2, ty - 1, A4 if col != A4 else A2)
        c.set(tx - 1, ty, A6)
        c.set(tx + 2, ty + 1, A8)
        c.set(tx, ty - 1, A2)
    # mojo cup
    c.rect(23, 14, 5, 5, T9)
    c.hline(23, 27, 14, T5)
    c.set(25, 16, A5)
    c.rect(24, 19, 3, 1, T8)
    c.set(26, 12, T4)
    c.set(25, 11, V4)
    # herbs + garlic
    c.set(6, 16, T5)
    c.set(28, 21, A4)
    c.set(19, 12, A2)
    c.set(12, 11, T4)
    return c


def custom_keeb():
    c = Canvas(32, 32)
    # coiled cable
    for x, y, col in ((7, 12, V3), (5, 11, V4), (4, 9, A5), (3, 7, V3), (4, 5, V4), (6, 4, A5)):
        c.set(x, y, col)
        c.set(x + 1, y, V7)
    box(c, 2, 13, 28, 11, C8, C7, C9)
    c.hline(3, 28, 22, V5)
    c.hline(4, 27, 23, V4)
    # keycap rows
    palette = (C3, V1, T4, A4, C5, V4, A5, T5, C3, V1, A4, V4)
    for row, y in enumerate((15, 18)):
        for i in range(11):
            kx = 4 + i * 2 + (row % 2)
            col = palette[(i + row * 3) % len(palette)]
            c.rect(kx, y, 2, 2, col)
            c.set(kx, y, C3 if col != C3 else C5)
        c.hline(5, 26, y + 2, C9)
    # space bar
    c.rect(10, 20, 11, 2, V5)
    c.hline(11, 19, 20, V3)
    c.set(15, 21, V1)
    return c


def led_sign():
    c = Canvas(32, 32)
    # mounting wire
    c.hline(6, 25, 4, C6)
    c.set(8, 5, C5)
    c.set(23, 5, C5)
    c.set(8, 6, C3)
    c.set(23, 6, C3)
    # glowing script loop (stylized neon curlicue)
    pts = ((8, 20), (9, 16), (11, 13), (13, 12), (15, 14), (14, 17), (12, 19), (13, 22), (16, 23),
           (19, 21), (20, 17), (21, 13), (23, 12), (25, 14), (24, 18), (22, 21), (21, 24), (23, 25), (26, 23))
    for i, (x, y) in enumerate(pts):
        c.set(x, y, V1 if i % 3 == 0 else V3)
        c.set(x + 1, y, V4)
        c.set(x, y + 1, V5)
        c.set(x, y - 1, V5)
    # glow accents
    for gx, gy, col in ((7, 18, V5), (10, 11, V4), (16, 10, V5), (20, 14, V4), (26, 20, V3), (15, 25, T4), (18, 25, T5), (6, 22, V4)):
        c.set(gx, gy, col)
    # underline
    c.hline(10, 22, 27, T5)
    c.hline(12, 20, 28, T7)
    c.set(11, 27, T2)
    return c


def chiptune_pocket():
    c = Canvas(32, 32)
    # cartridge tip
    c.rect(9, 3, 14, 4, A5)
    c.hline(10, 21, 3, A4)
    c.hline(11, 20, 4, A6)
    # body
    box(c, 8, 6, 16, 22, C3, C5, C7)
    c.vline(8, 7, 27, C5)
    c.vline(23, 7, 27, C7)
    c.vline(9, 8, 26, V7)
    c.rect(10, 9, 12, 7, T9)
    c.hline(11, 20, 9, T7)
    # tracker bars
    for i, col in enumerate((T4, V3, A5, T5, V1, T4)):
        c.vline(11 + i * 2, 12, 14 - (i % 3), col)
        c.set(12 + i * 2, 14, C5)
    c.set(19, 10, A4)
    # d-pad
    c.rect(11, 19, 2, 6, C9)
    c.rect(9, 21, 6, 2, C9)
    c.set(11, 21, C5)
    # A/B buttons
    c.disc(19, 22, 2, A5)
    c.set(19, 22, A2)
    c.disc(21, 19, 2, V4)
    c.set(21, 19, V1)
    # speaker
    for gx in (18, 20, 22):
        c.vline(gx, 25, 26, C7)
    c.set(10, 26, T4)
    return c


def headphone_amp():
    c = Canvas(32, 32)
    # tubes
    for tx in (8, 16):
        c.rect(tx, 5, 6, 10, C3)
        c.rect(tx + 1, 6, 4, 8, V1)
        c.vline(tx + 2, 8, 13, A5)
        c.set(tx + 2, 10, A2)
        c.set(tx + 3, 9, A4)
        c.hline(tx, tx + 5, 4, C5)
        c.rect(tx + 1, 3, 4, 2, C5)
        c.hline(tx + 2, tx + 3, 2, C3)
    # box
    box(c, 3, 14, 26, 13, C8, C7, C9)
    c.rect(5, 16, 10, 9, V9)
    c.hline(5, 14, 16, V7)
    # VU meter
    c.rect(6, 17, 8, 4, T9)
    c.set(8, 18, T4)
    c.set(11, 18, A5)
    c.hline(7, 12, 20, T7)
    # knob
    c.disc(21, 20, 4, C5)
    c.disc(21, 20, 3, V5)
    c.ring(21, 20, 4, C3, 180, 320)
    c.set(21, 18, A4)
    c.set(22, 21, V1)
    # jack + phones resting
    c.rect(10, 25, 3, 2, C3)
    c.ring(28, 11, 5, C5, 200, 80)
    c.set(24, 13, V4)
    c.set(24, 14, C3)
    c.set(24, 15, A5)
    c.set(6, 24, T4)
    legs(c, (4, 25), 27, 2, INK0)
    return c


def vinyl_stand():
    c = Canvas(32, 32)
    # easel
    c.vline(7, 14, 28, A6)
    c.vline(24, 14, 28, A6)
    c.vline(8, 15, 27, A8)
    c.hline(7, 24, 23, A5)
    c.hline(8, 23, 24, A8)
    c.hline(8, 23, 26, V5)
    c.hline(10, 21, 27, V3)
    c.rect(5, 28, 3, 2, INK0)
    c.rect(23, 28, 3, 2, INK0)
    # sleeve
    c.rect(8, 4, 16, 18, V9)
    c.rect(10, 6, 12, 12, T9)
    c.vline(8, 5, 21, V7)
    c.hline(8, 23, 4, V5)
    c.disc(15, 11, 4, A5)
    c.disc(15, 11, 2, V9)
    c.set(15, 11, A2)
    c.hline(11, 21, 17, T4)
    c.hline(12, 19, 18, T5)
    for d in (0, 1, 2):
        c.set(18 + d, 8, V3)
    # disc peeking
    c.disc(24, 16, 5, INK0)
    c.ring(24, 16, 5, C5, 280, 80)
    c.ring(24, 16, 3, C7, 280, 80)
    c.set(24, 16, A5)
    c.set(22, 14, C3)
    c.set(20, 2, A5)
    return c


ITEMS_C = {
    "reading_lamp": reading_lamp, "neon_jukebox": neon_jukebox, "film_projector": film_projector,
    "cafe_table": cafe_table, "snack_pantry": snack_pantry, "game_shelf": game_shelf,
    "keepsake_trunk": keepsake_trunk, "comic_spinner": comic_spinner, "arcade_stool": arcade_stool,
    "dembow_box": dembow_box, "lofi_tape": lofi_tape, "iced_colada": iced_colada,
    "neon_terrarium": neon_terrarium, "coquito_bottle": coquito_bottle, "tostones_plate": tostones_plate,
    "custom_keeb": custom_keeb, "led_sign": led_sign, "chiptune_pocket": chiptune_pocket,
    "headphone_amp": headphone_amp, "vinyl_stand": vinyl_stand,
}
