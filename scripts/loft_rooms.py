#!/usr/bin/env python3
"""Themed pixel-art room cards for the revamped Loft floorplan (32 px tile grid, locked palette).

Sizes match ROOM_GRID in world_sim.py: desk/cafecito/synth 352x224, couch 640x224, balcony 256x160.
Built-in fixtures (counters, sink, cabinets, railings, windows, plants) are painted here and
never move. Owned items render on top from their grid cells.
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_loft_sprites import (  # noqa: E402
    Canvas, INK0, INK1, INK2, C9, C8, C7, C6, C5, C3,
    V9, V7, V6, V5, V4, V3, V1, A9, A8, A6, A5, A4, A2, T9, T8, T7, T5, T4, T2,
)


def wall_panels(c, x0, y0, w, h, base=C9, seam=C8, speck=C7, seed=1):
    c.rect(x0, y0, w, h, base)
    for x in range(x0, x0 + w, 32):
        c.vline(x, y0, y0 + h - 1, seam)
    for y in range(y0 + 20, y0 + h, 22):
        c.hline(x0, x0 + w - 1, y, seam)
    for i in range(max(1, w * h // 100)):
        sx = x0 + 3 + (i * 53 + seed * 17) % max(1, w - 6)
        sy = y0 + 3 + (i * 31 + seed * 7) % max(1, h - 6)
        c.set(sx, sy, speck if i % 3 else seam)


def floor_tiles(c, x0, y0, w, h, a=INK2, b=C9, grout=C9, speck=C8, alt=True, seed=1):
    c.rect(x0, y0, w, h, a)
    for ty in range(y0, y0 + h, 32):
        for tx in range(x0, x0 + w, 32):
            col = b if (alt and ((tx - x0) // 32 + (ty - y0) // 32) % 2 == 0) else a
            c.rect(tx + 1, ty + 1, 31, 31, col)
            c.set(tx + 5 + (tx * 7 + ty * 3 + seed) % 22, ty + 6 + (tx * 3 + ty * 5) % 20, speck)
            c.set(tx + 18 + (tx + ty * 2) % 9, ty + 20 + (tx * 2 + ty) % 8, speck)
    for x in range(x0, x0 + w, 32):
        c.vline(x, y0, y0 + h - 1, grout)
    for y in range(y0, y0 + h, 32):
        c.hline(x0, x0 + w - 1, y, grout)


def neon_strip(c, x0, x1, y, main=V5, hot=V3, glow=V7):
    c.hline(x0, x1, y, main)
    c.hline(x0, x1, y + 1, glow)
    for x in range(x0 + 2, max(x0 + 3, x1 - 1), 12):
        c.hline(x, min(x1, x + 5), y, hot)
    for x in range(x0 + 4, max(x0 + 5, x1 - 2), 18):
        c.set(x, y + 2, V9)


def sky_window(c, x, y, w, h, seed=3, warm=False, rain=True, sky=(V5, V6, V9)):
    c.rect(x - 3, y - 3, w + 6, h + 6, INK1)
    c.rect(x - 2, y - 2, w + 4, h + 4, C8)
    c.hline(x - 2, x + w + 1, y - 2, C5)
    c.vline(x - 2, y - 2, y + h + 1, C6)
    c.rect(x, y, w, h, sky[1])
    c.rect(x, y, w, max(3, h // 4), sky[0])
    c.rect(x, y + h // 2, w, h - h // 2, sky[2])
    for i in range(3):
        cx = x + 6 + (i * 29 + seed * 7) % max(1, w - 16)
        cy = y + 4 + (i * 9 + seed) % max(1, h // 3)
        c.hline(cx, min(x + w - 2, cx + 10), cy, C8)
        c.hline(cx + 2, min(x + w - 2, cx + 8), cy - 1, C9)
    bx = x + 1
    i = 0
    while bx < x + w - 4:
        bw = 5 + (i * 3 + seed) % 7
        bh = max(6, int(h * (0.28 + ((i * 7 + seed) % 5) * 0.11)))
        if bx + bw > x + w - 1:
            bw = x + w - 1 - bx
        top = y + h - bh
        c.rect(bx, top, bw, bh, INK1)
        c.vline(bx, top, y + h - 1, C9)
        for wy in range(top + 2, y + h - 2, 4):
            for wx in range(bx + 1, bx + bw - 1, 3):
                k = (wx * 7 + wy * 11 + seed) % 6
                if k < 2:
                    c.set(wx, wy, (A4 if k == 0 else A5) if not warm else (A4 if k == 0 else A5))
                elif k == 2:
                    c.set(wx, wy, V3 if warm else T4)
                elif k == 3 and warm:
                    c.set(wx, wy, V4)
        bx += bw + 1
        i += 1
    rx = x + 4 + (seed * 5) % max(1, w - 14)
    c.rect(rx, y + max(3, h // 3), 3, 2, V4)
    c.set(rx + 1, y + max(3, h // 3) - 1, T4)
    if rain:
        for i in range(max(12, w * h // 60)):
            rx = x + 1 + (i * 17 + seed * 3) % max(1, w - 3)
            ry = y + 1 + (i * 11 + seed * 5) % max(1, h - 6)
            c.set(rx, ry, T2 if i % 4 == 0 else T7)
            if i % 3 == 0:
                c.set(rx - 1, ry + 2, T5)
                c.set(rx - 2, ry + 4, T7)
    c.rect(x + w // 2 - 1, y, 2, h, C8)
    c.vline(x + w // 2 - 1, y, y + h - 1, C7)
    c.rect(x, y + h // 2 - 1, w, 2, C8)
    c.hline(x, x + w - 1, y + h // 2, INK1)
    for k in range(0, min(w, h) - 3, 7):
        c.set(x + 2 + k, y + 2 + k // 2, T7 if k % 14 else T2)


def plant(c, x, base_y, pot_w=10, pot_h=8, leaf=T5, leaf2=T4, dark=T7, pot=A8, rim=A6, tall=10):
    """Small stylized plant. x is left edge of the pot, base_y is the pot bottom."""
    px = x
    c.rect(px, base_y - pot_h, pot_w, pot_h, pot)
    c.hline(px, px + pot_w - 1, base_y - pot_h, rim)
    c.hline(px + 1, px + pot_w - 2, base_y - 1, INK1)
    cx = px + pot_w // 2
    c.vline(cx, base_y - pot_h - tall + 2, base_y - pot_h, dark)
    for i, (dx, dy) in enumerate(((-1, -tall + 3), (1, -tall + 5), (-2, -tall + 6), (2, -tall + 2), (0, -tall))):
        lx, ly = cx + dx * 2, base_y - pot_h + dy
        col = leaf if i % 2 == 0 else leaf2
        c.ellipse(lx, ly, 3, 2, col)
        c.set(lx, ly, dark)
    c.set(cx, base_y - pot_h - tall - 1, leaf2)


def room_desk():
    W, H = 352, 224
    c = Canvas(W, H)
    wall_panels(c, 0, 0, W, 96, C9, C8, C7, seed=2)
    c.rect(0, 0, W, 5, INK1)
    neon_strip(c, 10, 156, 6)
    floor_tiles(c, 0, 96, W, H - 96, INK2, C9, C9, C8, seed=2)
    c.rect(0, 88, W, 8, C7)
    c.hline(0, W - 1, 88, C5)
    c.hline(0, W - 1, 89, C6)
    c.hline(0, W - 1, 95, INK1)
    for x in range(12, 156, 3):
        c.set(x, 98, V9)
    # Built-in workbench with drawers (static)
    c.rect(12, 72, 140, 4, C5)
    c.hline(12, 151, 72, C3)
    c.hline(12, 151, 75, C7)
    c.rect(14, 76, 136, 15, C8)
    c.hline(14, 149, 76, C6)
    c.hline(14, 149, 90, INK1)
    for dx in (22, 62, 102):
        c.rect(dx, 79, 30, 9, C7)
        c.hline(dx, dx + 29, 79, C6)
        c.hline(dx, dx + 29, 87, C9)
        c.rect(dx + 12, 83, 6, 1, C3)
    c.rect(16, 77, 3, 13, C9)
    c.rect(146, 77, 3, 13, C9)
    # Pegboard on wall
    px0, py0, pw, ph = 16, 12, 116, 48
    c.rect(px0, py0, pw, ph, INK1)
    c.rect(px0 + 1, py0 + 1, pw - 2, ph - 2, C8)
    for yy in range(py0 + 4, py0 + ph - 2, 6):
        for xx in range(px0 + 4, px0 + pw - 2, 6):
            c.set(xx, yy, INK1)
    # wrench, pliers, screwdrivers, cable coil, caliper, iron
    c.vline(28, 20, 46, C3)
    c.rect(27, 18, 3, 4, C3)
    c.set(28, 20, C9)
    c.rect(27, 47, 3, 2, C5)
    c.vline(40, 18, 34, C5)
    c.vline(44, 18, 34, C5)
    c.set(41, 35, C5)
    c.set(43, 35, C5)
    c.vline(41, 36, 48, A6)
    c.vline(42, 36, 48, A5)
    c.set(39, 17, C3)
    c.set(44, 17, C3)
    c.vline(56, 17, 28, A5)
    c.vline(56, 29, 44, C3)
    c.rect(55, 16, 3, 2, A4)
    c.vline(64, 17, 28, V4)
    c.vline(64, 29, 44, C3)
    c.rect(63, 16, 3, 2, V3)
    c.ring(82, 34, 8, T5, 30, 320)
    c.ring(82, 34, 6, T7, 60, 300)
    c.rect(78, 23, 2, 4, A5)
    c.vline(104, 26, 42, C5)
    c.vline(106, 22, 34, V4)
    c.set(104, 20, C3)
    c.set(104, 44, A5)
    c.hline(px0 - 1, px0 + pw, py0 - 1, INK1)
    c.hline(px0 - 1, px0 + pw, py0 + ph, INK1)
    # Poster
    qx, qy, qw, qh = 144, 12, 24, 34
    c.rect(qx, qy, qw, qh, INK1)
    c.rect(qx + 2, qy + 2, qw - 4, qh - 4, V9)
    c.rect(qx + 2, qy + 2, qw - 4, 2, V7)
    c.disc(qx + 11, qy + 15, 6, V5)
    c.ring(qx + 11, qy + 15, 8, V3, 200, 340)
    c.disc(qx + 16, qy + 9, 3, A5)
    c.set(qx + 15, qy + 8, A2)
    c.set(qx + 17, qy + 10, A6)
    c.hline(qx + 5, qx + 13, qy + 22, T4)
    c.hline(qx + 5, qx + 11, qy + 24, T5)
    c.hline(qx + 5, qx + 15, qy + 26, V1)
    c.hline(qx + 5, qx + 10, qy + 28, A4)
    for px, py in ((3, 3), (qw - 4, 3), (3, qh - 4), (qw - 4, qh - 4)):
        c.set(qx + px, qy + py, A5)
    # Small shelf with plant + jars
    c.rect(176, 50, 34, 2, C7)
    c.hline(176, 209, 50, C6)
    c.set(178, 52, C9)
    c.set(207, 52, C9)
    c.rect(180, 43, 5, 7, A8)
    c.hline(179, 185, 43, A6)
    c.set(182, 41, T5)
    c.set(181, 40, T5)
    c.set(183, 40, T4)
    c.set(180, 39, T7)
    c.set(184, 39, T7)
    for bx, col in ((190, V6), (196, A5), (202, T7)):
        c.rect(bx, 44, 4, 6, col)
        c.rect(bx, 42, 4, 2, C3)
        c.set(bx + 1, 42, A2)
    # Rain window with San Juan skyline
    sky_window(c, 218, 10, 122, 72, seed=5)
    c.rect(214, 84, 130, 5, C6)
    c.hline(214, 343, 84, C3)
    c.hline(214, 343, 89, INK1)
    # Outlet + conduit
    c.rect(190, 74, 6, 8, C7)
    for ox, oy in ((2, 3), (3, 3), (2, 5), (3, 5)):
        c.set(190 + ox, 74 + oy, INK1)
    c.vline(154, 8, 92, C8)
    c.vline(153, 10, 90, C9)
    c.set(154, 30, C5)
    c.set(154, 60, C5)
    # Rug
    rx0, ry0, rw, rh = 88, 134, 196, 56
    c.rect(rx0 + 2, ry0, rw - 4, rh, V9)
    c.rect(rx0, ry0 + 2, rw, rh - 4, V9)
    c.hline(rx0 + 2, rx0 + rw - 3, ry0, V6)
    c.hline(rx0 + 2, rx0 + rw - 3, ry0 + rh - 1, V7)
    c.vline(rx0, ry0 + 2, ry0 + rh - 3, V6)
    c.vline(rx0 + rw - 1, ry0 + 2, ry0 + rh - 3, V7)
    c.rect(rx0 + 4, ry0 + 3, rw - 8, rh - 6, V7)
    c.rect(rx0 + 8, ry0 + 6, rw - 16, rh - 12, V9)
    for xx in range(rx0 + 24, rx0 + rw - 14, 30):
        cy = ry0 + rh // 2
        for d in range(6):
            c.set(xx - d, cy - (5 - d), V5)
            c.set(xx + d, cy - (5 - d), V5)
            c.set(xx - d, cy + (5 - d), V6)
            c.set(xx + d, cy + (5 - d), V6)
        c.set(xx, cy, A6)
        c.set(xx, cy - 1, A5)
        c.rect(xx - 1, cy + 1, 3, 1, V9)
    for fx in range(rx0 + 2, rx0 + rw - 2, 4):
        c.set(fx, ry0 - 1, V6)
        c.set(fx + 1, ry0 + rh, V7)
    return c


def room_cafecito():
    W, H = 352, 224
    c = Canvas(W, H)
    # Warm concrete wall with small tile backsplash along the lower wall
    wall_panels(c, 0, 0, W, 64, C9, C8, C7, seed=7)
    for ty in range(64, 90, 8):
        for tx in range(0, W, 8):
            col = C7 if ((tx // 8 + ty // 8) % 2 == 0) else C8
            c.rect(tx, ty, 8, 8, col)
            c.vline(tx, ty, ty + 7, C9)
        c.hline(0, W - 1, ty, C9)
    c.rect(0, 0, W, 5, INK1)
    # Hanging amber bulbs
    for lx in (48, 170, 300):
        c.vline(lx, 5, 22, INK1)
        c.rect(lx - 5, 22, 11, 2, A8)
        c.rect(lx - 4, 24, 9, 2, A6)
        c.rect(lx - 3, 26, 7, 2, A4)
        c.rect(lx - 2, 28, 5, 2, A2)
        c.set(lx, 30, A4)
        for gx in range(lx - 10, lx + 11, 2):
            c.set(gx, 33, A9)
    c.hline(0, W - 1, 88, C7)
    c.rect(0, 90, W, 6, C5)
    c.hline(0, W - 1, 90, C3)
    c.hline(0, W - 1, 95, INK1)
    # Terracotta-toned kitchen floor checker
    floor_tiles(c, 0, 96, W, H - 96, C9, C8, C7, C9, seed=9)
    for x in range(16, 200, 4):
        c.set(x, 99, A9)
        if x % 8 == 0:
            c.set(x, 102, A9)
    # Upper cabinets (static)
    c.rect(10, 20, 86, 36, INK1)
    c.rect(11, 21, 84, 34, C8)
    for dx in (12, 54):
        c.rect(dx + 2, 24, 36, 26, C7)
        c.hline(dx + 2, dx + 37, 24, C6)
        c.hline(dx + 2, dx + 37, 49, C9)
        c.rect(dx + 32, 36, 3, 2, C3)
    c.rect(11, 55, 84, 2, C5)
    # Open shelf with jars and mugs
    c.rect(104, 26, 80, 3, C7)
    c.hline(104, 183, 26, C6)
    c.set(108, 29, C8)
    c.set(178, 29, C8)
    for bx, col, cap in ((110, A5, C3), (120, V6, A4), (130, T7, C3), (140, A6, A2)):
        c.rect(bx, 15, 7, 11, col)
        c.hline(bx + 1, bx + 5, 15, col)
        c.rect(bx + 1, 12, 5, 3, cap)
        c.set(bx + 1, 16, A2 if col != A5 else V1)
    for mx in (156, 168):
        c.rect(mx, 17, 8, 7, C3)
        c.hline(mx, mx + 7, 17, C5)
        c.set(mx + 8, 19, C3)
        c.set(mx + 9, 20, C5)
        c.set(mx + 2, 19, A6)
        c.set(mx + 5, 19, A6)
    # Hanging pans on rail
    c.hline(22, 204, 64, C5)
    for hx in (36, 60, 84, 108, 132):
        c.vline(hx, 65, 69, C3)
        c.disc(hx, 76, 6, INK1)
        c.ring(hx, 76, 6, C7, 200, 340)
        c.set(hx, 76, C5)
        c.rect(hx + 6, 74, 5, 2, A6 if hx % 3 else V4)
    # Built-in espresso bar counter + sink
    c.rect(8, 70, 190, 6, C5)
    c.hline(8, 197, 70, C3)
    c.hline(8, 197, 75, C7)
    c.rect(10, 76, 188, 16, C8)
    c.hline(10, 197, 76, C6)
    c.hline(10, 197, 91, INK1)
    for dx in (16, 62, 108, 154):
        c.rect(dx, 79, 40, 10, C7)
        c.hline(dx, dx + 39, 79, C6)
        c.hline(dx, dx + 39, 88, C9)
        c.rect(dx + 17, 84, 6, 1, A5)
    # Sink basin
    c.rect(60, 70, 54, 5, C3)
    c.rect(64, 71, 46, 3, C9)
    c.hline(66, 106, 72, C7)
    c.vline(86, 58, 70, C5)
    c.vline(87, 58, 70, C3)
    c.hline(86, 96, 58, C5)
    c.vline(96, 58, 64, C3)
    c.set(96, 65, T4)
    c.set(96, 66, T5)
    c.set(95, 70, T5)
    c.set(95, 71, T4)
    # Stovetop
    c.rect(118, 69, 50, 4, INK1)
    c.ring(131, 71, 2, C5)
    c.ring(154, 71, 2, C5)
    c.set(131, 71, V4)
    c.set(154, 71, T4)
    # Rain window on the right
    sky_window(c, 232, 12, 106, 70, seed=11, warm=True)
    c.rect(228, 82, 114, 5, C6)
    c.hline(228, 341, 82, C3)
    c.hline(228, 341, 87, INK1)
    # Potted herbs on the sill
    plant(c, 238, 82, 10, 7, T5, T4, T7, A8, A6, 8)
    plant(c, 256, 82, 9, 6, T4, T5, T7, V6, V4, 7)
    plant(c, 328, 82, 11, 8, T5, T4, T7, A6, A4, 9)
    # Wall shelf with bottles right of counter
    c.rect(204, 44, 22, 2, C7)
    c.hline(204, 225, 44, C6)
    for bx, col in ((206, T7), (212, A6), (218, V5)):
        c.rect(bx, 34, 4, 10, col)
        c.rect(bx + 1, 31, 2, 3, C3)
    # Small cafe rug by the counter
    rx0, ry0, rw, rh = 60, 140, 150, 40
    c.rect(rx0 + 2, ry0, rw - 4, rh, A6)
    c.rect(rx0, ry0 + 2, rw, rh - 4, A6)
    c.rect(rx0 + 5, ry0 + 4, rw - 10, rh - 8, A8)
    c.rect(rx0 + 10, ry0 + 8, rw - 20, rh - 16, A6)
    for xx in range(rx0 + 24, rx0 + rw - 14, 26):
        c.disc(xx, ry0 + rh // 2, 4, A5)
        c.set(xx, ry0 + rh // 2, A2)
        c.ring(xx, ry0 + rh // 2, 6, A4, 20, 160)
    for fx in range(rx0 + 2, rx0 + rw - 2, 4):
        c.set(fx, ry0 - 1, A6)
        c.set(fx + 1, ry0 + rh, A8)
    # Floor spill from the bulbs
    for x in range(20, 190, 5):
        c.set(x, 104 + (x % 7), A9)
    return c


def room_synth():
    W, H = 352, 224
    c = Canvas(W, H)
    # Acoustic foam wall panels (pyramid texture)
    c.rect(0, 0, W, 96, C9)
    for by in range(4, 92, 16):
        for bx in range(0, W, 16):
            c.rect(bx + 1, by + 1, 14, 14, C8 if ((bx // 16 + by // 16) % 2 == 0) else C9)
            for d in range(4):
                c.set(bx + 7 - d, by + 7, C9)
                c.set(bx + 7 + d, by + 7, C9)
                c.set(bx + 7, by + 7 - d, C9)
                c.set(bx + 7, by + 7 + d, C9)
            c.set(bx + 7, by + 7, C5)
            c.hline(bx + 1, bx + 14, by, C9)
    c.rect(0, 0, W, 5, INK1)
    neon_strip(c, 8, 300, 6, V5, V3, V7)
    neon_strip(c, 8, 344, 90, A6, A5, A8)
    floor_tiles(c, 0, 96, W, H - 96, INK2, C9, C9, C8, seed=13)
    # Glowing stage strip along wall base
    c.rect(12, 88, 160, 8, C8)
    c.hline(12, 171, 88, C6)
    c.hline(12, 171, 95, INK1)
    for x in range(16, 168, 10):
        c.set(x, 90, V4)
        c.set(x + 4, 90, T4)
    # Framed vinyl sleeves gallery on the left wall
    frames = ((14, 14, V5, A5, V9), (46, 14, A5, T9, V7), (78, 14, T5, V5, C9), (110, 14, V3, A2, V9))
    for fx, fy, main, accent, bg in frames:
        c.rect(fx, fy, 26, 26, INK1)
        c.rect(fx + 2, fy + 2, 22, 22, bg)
        c.disc(fx + 13, fy + 13, 7, main)
        c.disc(fx + 13, fy + 13, 2, accent)
        c.ring(fx + 13, fy + 13, 9, V9, 150, 300)
        c.set(fx + 4, fy + 4, C3)
        c.set(fx + 21, fy + 4, C3)
    # Long floating record shelf (static decor)
    c.rect(16, 52, 144, 3, C7)
    c.hline(16, 159, 52, C6)
    c.hline(16, 159, 54, C9)
    for i, col in enumerate((V6, A6, T7, V4, C7, A5, V7, T5, V3, A8)):
        sx = 20 + i * 13
        hh = 14 + (i * 3) % 5
        c.rect(sx, 52 - hh, 11, hh, col)
        c.rect(sx + 1, 52 - hh + 2, 9, 3, INK1)
        c.disc(sx + 5, 52 - hh + 9, 2, C3)
    # Tall narrow rain window on the right
    sky_window(c, 314, 18, 28, 62, seed=17, rain=True)
    c.rect(310, 80, 36, 4, C6)
    c.hline(310, 345, 84, INK1)
    # Speaker stack silhouette built-in at right base of wall
    c.rect(274, 54, 28, 34, C8)
    c.rect(276, 56, 24, 14, C7)
    c.ring(288, 63, 5, INK1)
    c.set(288, 63, C5)
    c.rect(276, 72, 24, 14, INK1)
    c.ring(288, 79, 5, C5)
    c.set(288, 79, V4)
    c.set(277, 56, A5)
    # Cable coils and a potted neon plant in the corners
    c.ring(190, 86, 7, V7, 20, 330)
    c.ring(191, 86, 5, T7, 90, 260)
    plant(c, 328, 94, 12, 9, V4, V3, V7, A8, A6, 11)
    plant(c, 10, 94, 12, 9, T5, T4, T7, V6, V4, 10)
    # Small dark stage rug
    rx0, ry0, rw, rh = 70, 144, 210, 44
    c.rect(rx0 + 2, ry0, rw - 4, rh, V9)
    c.rect(rx0, ry0 + 2, rw, rh - 4, V9)
    c.hline(rx0 + 2, rx0 + rw - 3, ry0, V6)
    c.hline(rx0 + 2, rx0 + rw - 3, ry0 + rh - 1, V7)
    c.rect(rx0 + 5, ry0 + 4, rw - 10, rh - 8, INK2)
    for xx in range(rx0 + 16, rx0 + rw - 10, 20):
        for d in range(4):
            c.set(xx - d, ry0 + rh // 2, V5)
            c.set(xx + d, ry0 + rh // 2, T5 if d % 2 else V4)
        c.vline(xx, ry0 + 8, ry0 + rh - 9, V7)
    c.hline(rx0 + 12, rx0 + rw - 13, ry0 + 8, V7)
    c.hline(rx0 + 12, rx0 + rw - 13, ry0 + rh - 9, V7)
    for fx in range(rx0 + 2, rx0 + rw - 2, 4):
        c.set(fx, ry0 - 1, V6)
        c.set(fx + 1, ry0 + rh, V7)
    return c


def room_couch():
    W, H = 640, 224
    c = Canvas(W, H)
    wall_panels(c, 0, 0, W, 96, C9, C8, C7, seed=19)
    # Exposed brick bands
    for by in (30, 46, 62):
        for bx in range(0, W, 24):
            off = 0 if (by // 16) % 2 == 0 else 12
            c.hline(bx + off, bx + off + 21, by, C8)
    c.rect(0, 0, W, 5, INK1)
    neon_strip(c, 10, 250, 6, V5, V3, V7)
    neon_strip(c, 270, 628, 6, A6, A5, A8)
    # Wall sconces with amber pools
    for sx in (86, 360):
        c.rect(sx - 6, 26, 12, 10, A8)
        c.rect(sx - 4, 28, 8, 8, A6)
        c.rect(sx - 2, 30, 4, 7, A5)
        c.set(sx, 37, A2)
        c.hline(sx - 16, sx + 16, 40, A9)
    floor_tiles(c, 0, 96, W, H - 96, INK2, C9, C9, C8, seed=23)
    c.rect(0, 88, W, 8, C7)
    c.hline(0, W - 1, 88, C5)
    c.hline(0, W - 1, 89, C6)
    c.hline(0, W - 1, 95, INK1)
    # Gallery wall frames (static)
    for fx, fy, fw, fh, bg, art in ((36, 14, 58, 40, V9, "sun"), (170, 16, 44, 34, T9, "wave"),
                                    (232, 18, 72, 32, V9, "city"), (318, 14, 34, 40, A9, "moon")):
        c.rect(fx, fy, fw, fh, INK1)
        c.rect(fx + 2, fy + 2, fw - 4, fh - 4, bg)
        if art == "sun":
            c.disc(fx + 18, fy + 20, 9, A5)
            c.ring(fx + 18, fy + 20, 11, A4, 200, 340)
            for d in range(24):
                c.hline(fx + 6, fx + 52, fy + 32 + d // 6, V5 if d % 2 else V7)
            c.rect(fx + 38, fy + 12, 10, 12, INK1)
            c.set(fx + 41, fy + 15, A4)
            c.set(fx + 44, fy + 18, T4)
        elif art == "wave":
            for k in range(4):
                for xx in range(fx + 5, fx + fw - 5):
                    yy = fy + 12 + k * 6 + int(math.sin(xx * 0.5 + k) * 2)
                    c.set(xx, yy, T4 if k % 2 else T5)
        elif art == "city":
            for i, (bx, bw, bh) in enumerate(((6, 8, 16), (16, 6, 24), (24, 9, 12), (36, 7, 20), (46, 6, 15), (54, 9, 22))):
                c.rect(fx + bx, fy + fh - 5 - bh, bw, bh, INK1)
                for wy in range(fy + fh - 3 - bh, fy + fh - 7, 4):
                    c.set(fx + bx + 2, wy, A4 if i % 2 else T4)
                    c.set(fx + bx + bw - 3, wy, V3)
        else:
            c.disc(fx + 17, fy + 18, 9, A4)
            c.disc(fx + 21, fy + 15, 8, bg)
            c.set(fx + 8, fy + 8, A2)
        c.set(fx + 3, fy + 3, C3)
        c.set(fx + fw - 4, fy + fh - 4, C3)
    # Floating shelves with books and plants
    for sx0, sw in ((112, 50), (384, 40)):
        c.rect(sx0, 44, sw, 3, C7)
        c.hline(sx0, sx0 + sw - 1, 44, C6)
        c.hline(sx0, sx0 + sw - 1, 46, C9)
        for i in range(6):
            col = (V5, A5, T5, C6, V3, A4)[(i + sx0) % 6]
            bh = 10 + (i * 3) % 6
            c.rect(sx0 + 4 + i * 5, 44 - bh, 4, bh, col)
        c.set(sx0 + sw - 5, 46, C8)
    plant(c, 114, 44, 9, 6, T5, T4, T7, A8, A6, 7)
    plant(c, 402, 44, 9, 6, V4, V3, V7, A6, A4, 7)
    # Fairy light strings across the wall
    for x in range(10, 430, 2):
        yy = 10 + int((math.sin((x - 10) * 0.05) + 1) * 4)
        c.set(x, yy, C8)
        if x % 18 == 0:
            c.set(x, yy + 2, A4 if (x // 18) % 2 else V3)
            c.set(x, yy + 3, A6 if (x // 18) % 2 else V7)
    # Big rain window with curtains on the right
    sky_window(c, 452, 12, 160, 72, seed=29)
    c.rect(448, 84, 168, 5, C6)
    c.hline(448, 615, 84, C3)
    c.hline(448, 615, 89, INK1)
    # Curtains
    for cx0, cx1 in ((436, 450), (614, 628)):
        c.rect(cx0, 8, cx1 - cx0, 80, V9)
        for x in range(cx0 + 1, cx1 - 1, 3):
            c.vline(x, 10, 86, V7 if (x % 2) else V6)
        c.hline(cx0, cx1 - 1, 8, V6)
        c.hline(cx0, cx1 - 1, 87, A6)
    c.hline(432, 632, 7, C6)
    # Built-in low media console along the wall
    c.rect(104, 74, 150, 6, C6)
    c.hline(104, 253, 74, C5)
    c.hline(104, 253, 79, C7)
    c.rect(106, 80, 146, 12, C8)
    c.hline(106, 251, 80, C7)
    c.hline(106, 251, 91, INK1)
    for dx in (112, 160, 208):
        c.rect(dx, 82, 42, 8, C7)
        c.hline(dx, dx + 41, 82, C6)
        c.hline(dx, dx + 41, 89, C9)
        c.rect(dx + 18, 86, 6, 1, A5)
    c.rect(228, 83, 18, 5, INK1)
    c.set(231, 85, T4)
    c.set(236, 85, V4)
    c.set(241, 85, A5)
    # Outlet + light spill
    c.rect(408, 72, 6, 8, C7)
    for ox, oy in ((2, 3), (3, 3), (2, 5), (3, 5)):
        c.set(408 + ox, 72 + oy, INK1)
    for x in range(20, 420, 6):
        if (x // 6) % 3 == 0:
            c.set(x, 98, V9)
    for x in range(30, 420, 9):
        c.set(x, 101, A9)
    # Big patterned rug
    rx0, ry0, rw, rh = 92, 122, 448, 84
    c.rect(rx0 + 3, ry0, rw - 6, rh, V9)
    c.rect(rx0, ry0 + 3, rw, rh - 6, V9)
    c.hline(rx0 + 3, rx0 + rw - 4, ry0, V6)
    c.hline(rx0 + 3, rx0 + rw - 4, ry0 + rh - 1, V7)
    c.vline(rx0, ry0 + 3, ry0 + rh - 4, V6)
    c.vline(rx0 + rw - 1, ry0 + 3, ry0 + rh - 4, V7)
    c.rect(rx0 + 6, ry0 + 5, rw - 12, rh - 10, V7)
    c.rect(rx0 + 11, ry0 + 9, rw - 22, rh - 18, V9)
    c.hline(rx0 + 14, rx0 + rw - 15, ry0 + 12, V6)
    c.hline(rx0 + 14, rx0 + rw - 15, ry0 + rh - 13, V6)
    for xx in range(rx0 + 34, rx0 + rw - 22, 44):
        cy = ry0 + rh // 2
        for d in range(9):
            c.set(xx - d, cy - (8 - d), V5 if d < 6 else A5)
            c.set(xx + d, cy - (8 - d), V5 if d < 6 else A5)
            c.set(xx - d, cy + (8 - d), V6 if d < 6 else A6)
            c.set(xx + d, cy + (8 - d), V6 if d < 6 else A6)
        c.rect(xx - 3, cy - 2, 7, 5, V9)
        c.disc(xx, cy, 2, A5)
        c.set(xx, cy, A2)
        for k in range(4):
            c.set(xx - 16, cy - 4 + k * 3, T5 if k % 2 else V4)
            c.set(xx + 16, cy - 4 + k * 3, T5 if k % 2 else V4)
    for fx in range(rx0 + 3, rx0 + rw - 3, 5):
        c.set(fx, ry0 - 1, V6)
        c.set(fx + 2, ry0 + rh, V7)
    return c


def room_balcony():
    W, H = 256, 160
    c = Canvas(W, H)
    # Rainy night sky over San Juan
    bands = (INK1, V9, V9, V7, V7, V6, V6, V5, V5, V6)
    for i, col in enumerate(bands):
        c.rect(0, i * 6, W, 6, col)
    for i in range(26):
        sx = (i * 37 + 11) % W
        sy = 2 + (i * 13 + 5) % 30
        c.set(sx, sy, V3 if i % 4 else A4)
    # Clouds
    for i in range(5):
        cx = (i * 58 + 20) % W
        cy = 16 + (i * 7) % 18
        c.ellipse(cx, cy, 22, 5, C9)
        c.ellipse(cx + 14, cy - 3, 14, 4, V9)
    # Distant skyline
    bx = -4
    i = 0
    while bx < W:
        bw = 12 + (i * 5 + 3) % 14
        bh = 20 + (i * 11 + 7) % 34
        top = 62 - bh
        c.rect(bx, top, bw, bh, INK1)
        c.vline(bx, top, 61, C9)
        for wy in range(top + 3, 59, 5):
            for wx in range(bx + 2, bx + bw - 2, 4):
                k = (wx * 5 + wy * 7 + i) % 7
                if k < 2:
                    c.set(wx, wy, A5 if k == 0 else A4)
                elif k == 2:
                    c.set(wx, wy, T4 if i % 2 else V3)
                elif k == 3:
                    c.set(wx, wy, A6 if i % 3 else V4)
        if i % 3 == 0:
            c.rect(bx + 3, top - 3, max(4, bw - 8), 3, V4)
            c.rect(bx + 4, top - 2, max(2, bw - 10), 1, V1)
        bx += bw + 2
        i += 1
    # Neon rooftop signs
    c.rect(24, 28, 26, 8, V9)
    c.rect(26, 30, 22, 2, V3)
    c.rect(28, 33, 18, 2, A5)
    c.rect(196, 22, 30, 10, INK1)
    c.rect(198, 24, 26, 2, T4)
    c.rect(200, 28, 18, 2, V3)
    # Rain streaks
    for i in range(70):
        rx = (i * 23 + 7) % W
        ry = (i * 17 + 3) % 58
        c.set(rx, ry, T2 if i % 5 == 0 else T7)
        if i % 3 == 0:
            c.set(rx - 1, ry + 2, T5)
            c.set(rx - 2, ry + 4, T7)
    # Railing band at the bottom of the sky zone (wall rows end at y=64)
    c.rect(0, 56, W, 8, INK1)
    c.rect(0, 56, W, 3, C5)
    c.hline(0, W - 1, 56, C3)
    c.hline(0, W - 1, 59, C7)
    for px in range(6, W, 26):
        c.rect(px, 56, 4, 16, C7)
        c.vline(px, 56, 71, C5)
        c.vline(px + 3, 56, 71, C9)
    # Glass panels in the railing
    for x in range(10, W - 6, 26):
        c.rect(x + 4, 61, 22, 10, V9)
        c.set(x + 8, 63, V6)
        c.set(x + 14, 65, T7)
        c.set(x + 20, 64, V6)
    # String lights draped along the rail
    for x in range(0, W, 2):
        yy = 64 + int((math.sin(x * 0.09) + 1) * 2.2)
        c.set(x, yy, C8)
        if x % 14 == 0:
            c.set(x, yy + 2, A4 if (x // 14) % 2 else V3)
            c.set(x, yy + 3, A6 if (x // 14) % 2 else V7)
            c.set(x - 1, yy + 2, A9 if (x // 14) % 2 else V9)
            c.set(x + 1, yy + 2, A9 if (x // 14) % 2 else V9)
    # Wet rooftop concrete floor
    floor_tiles(c, 0, 64, W, H - 64, C9, C8, C7, C9, alt=True, seed=31)
    c.hline(0, W - 1, 64, C5)
    c.hline(0, W - 1, 65, C6)
    c.hline(0, W - 1, 66, INK1)
    # Neon reflections and puddles
    for px, pw, col in ((18, 42, V7), (86, 34, T7), (142, 50, V7), (204, 30, A9), (58, 28, A8)):
        ry = 104 + (px * 3) % 34
        c.rect(px, ry, pw, 2, col)
        c.hline(px + 4, px + pw - 6, ry, V5 if col == V7 else (T5 if col == T7 else A6))
        c.rect(px + 8, ry + 3, pw - 18, 1, C7)
        c.set(px + 12, ry - 2, C8)
        c.set(px + pw - 8, ry + 5, C8)
    # Static potted palms
    plant(c, 222, 132, 22, 16, T5, T4, T7, A8, A6, 26)
    plant(c, 232, 130, 16, 14, V4, V3, V7, A6, A4, 20)
    plant(c, 6, 122, 18, 13, T5, T5, T7, V6, V4, 20)
    # Drain grate
    c.rect(126, 136, 16, 8, INK1)
    c.hline(128, 140, 138, C7)
    c.hline(128, 140, 141, C7)
    c.set(126, 137, T5)
    c.set(140, 144, T5)
    return c


ROOM_BUILDERS = {
    "room_desk": room_desk,
    "room_cafecito": room_cafecito,
    "room_synth": room_synth,
    "room_couch": room_couch,
    "room_balcony": room_balcony,
}
