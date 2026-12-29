#!/usr/bin/env python3
"""Build the v1 Loft pixel sprites: Gracie and the first 8 item sprites.

Everything here is drawn in code with pixels from docs/art/loft-palette.json.
No third-party pack pixels are used. Rooms, the other 72 items, and Isaac are
built by scripts/build_loft_world.py. Outputs:
  static/sprites/gracie_sheet.png   4 directions x 4 frames, 48x48 frames (192x192)
  static/sprites/gracie_idle.png    first frame, 48x48
  static/sprites/<item>.png         32x32 item sprites (8 keys: nixie_clock, arcade_cab, turntable,
                                    espresso_machine, ultrawide_rig, oscilloscope, soldering_rig, desk_terminal)
  docs/art/mockups/*.png            upscaled preview sheets
"""
import json
import math
import os
import struct
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAL_FILE = os.path.join(ROOT, "docs", "art", "loft-palette.json")
OUT = os.path.join(ROOT, "static", "sprites")
PREV = os.path.join(ROOT, "docs", "art", "mockups")

with open(PAL_FILE, "r", encoding="utf-8") as fh:
    PALETTE = [c["hex"].lower() for c in json.load(fh)["colors"]]
PAL_SET = set(PALETTE)

INK0, INK1, INK2 = "#05050a", "#0a0a0f", "#12121c"
C9, C8, C7, C6, C5, C3 = "#1c2030", "#2a3142", "#374151", "#4b5567", "#6b7280", "#9aa3b2"
V9, V7, V6, V5, V4, V3, V1 = "#241046", "#4c1d95", "#5b21b6", "#7c3aed", "#8b5cf6", "#a78bfa", "#c4b5fd"
A9, A8, A6, A5, A4, A2 = "#3d2206", "#78350f", "#c2660c", "#f59e0b", "#fbbf24", "#fde68a"
T9, T8, T7, T5, T4, T2 = "#062b33", "#0a4a57", "#0e7490", "#06b6d4", "#22d3ee", "#67e8f9"
S9, S7, S5, S3, S1 = "#3a1d14", "#7b3f24", "#a85a34", "#c97a4a", "#e3a070"
H9, H7 = "#14101a", "#241a2b"


class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.px = [[None] * w for _ in range(h)]

    def set(self, x, y, col):
        if col is not None and col not in PAL_SET:
            raise ValueError("color not in Loft palette: %s" % col)
        if 0 <= x < self.w and 0 <= y < self.h:
            self.px[y][x] = col

    def clear(self, x, y):
        if 0 <= x < self.w and 0 <= y < self.h:
            self.px[y][x] = None

    def get(self, x, y):
        if 0 <= x < self.w and 0 <= y < self.h:
            return self.px[y][x]
        return None

    def rect(self, x, y, w, h, col):
        for yy in range(y, y + h):
            for xx in range(x, x + w):
                self.set(xx, yy, col)

    def hline(self, x0, x1, y, col):
        for x in range(min(x0, x1), max(x0, x1) + 1):
            self.set(x, y, col)

    def vline(self, x, y0, y1, col):
        for y in range(min(y0, y1), max(y0, y1) + 1):
            self.set(x, y, col)

    def ellipse(self, cx, cy, rx, ry, col):
        for y in range(int(cy - ry) - 1, int(cy + ry) + 2):
            for x in range(int(cx - rx) - 1, int(cx + rx) + 2):
                if ((x - cx) / float(rx)) ** 2 + ((y - cy) / float(ry)) ** 2 <= 1.0:
                    self.set(x, y, col)

    def disc(self, cx, cy, r, col):
        self.ellipse(cx, cy, r, r, col)

    def ring(self, cx, cy, r, col, a0=0.0, a1=360.0):
        for deg in range(0, 360):
            if not (a0 <= deg <= a1):
                continue
            a = math.radians(deg)
            self.set(int(round(cx + math.cos(a) * r)), int(round(cy + math.sin(a) * r)), col)

    def blit(self, src, ox, oy):
        for y in range(src.h):
            for x in range(src.w):
                if src.px[y][x] is not None:
                    self.set(ox + x, oy + y, src.px[y][x])

    def flip_h(self):
        out = Canvas(self.w, self.h)
        for y in range(self.h):
            for x in range(self.w):
                out.px[y][self.w - 1 - x] = self.px[y][x]
        return out

    def scaled(self, n, bg=None):
        out = Canvas(self.w * n, self.h * n)
        for y in range(out.h):
            for x in range(out.w):
                out.px[y][x] = self.px[y // n][x // n] or bg
        return out


def write_png(path, cv):
    raw = bytearray()
    for y in range(cv.h):
        raw.append(0)
        for x in range(cv.w):
            col = cv.px[y][x]
            if col is None:
                raw += b"\x00\x00\x00\x00"
            else:
                raw += bytes((int(col[1:3], 16), int(col[3:5], 16), int(col[5:7], 16), 255))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", cv.w, cv.h, 8, 6, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b"")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(png)
    return path


# ---------------------------------------------------------------------------
# 32x32 item sprites
# ---------------------------------------------------------------------------

def nixie_clock():
    c = Canvas(32, 32)
    digits = {"0": ["###", "#.#", "#.#", "#.#", "###"],
              "2": ["###", "..#", "###", "#..", "###"],
              "4": ["#.#", "#.#", "###", "..#", "..#"]}
    for tx, d in zip((4, 10, 16, 22), "2042"):
        c.rect(tx, 5, 5, 16, INK1)
        c.vline(tx, 5, 20, A8)
        c.vline(tx + 4, 5, 20, A9)
        c.rect(tx + 1, 4, 3, 1, A6)
        c.set(tx, 4, A8)
        c.set(tx + 4, 4, A8)
        c.rect(tx + 1, 6, 3, 2, A9)
        for gy, row in enumerate(digits[d]):
            for gx, ch in enumerate(row):
                if ch == "#":
                    c.set(tx + 1 + gx, 11 + gy, A2 if (gx == 1 and gy in (0, 1)) else A4)
        c.set(tx + 1, 17, A6)
        c.set(tx + 2, 17, A4)
        c.set(tx + 3, 17, A6)
        c.set(tx - 1, 7, A9)
        c.set(tx + 5, 7, A9)
    # brass rail and base
    c.hline(3, 28, 20, A6)
    c.hline(13, 18, 20, A5)
    c.rect(2, 21, 28, 5, INK1)
    c.hline(2, 29, 21, A8)
    c.hline(4, 27, 22, C9)
    c.vline(2, 22, 25, A9)
    c.hline(3, 28, 25, INK0)
    c.rect(4, 26, 4, 1, INK0)
    c.rect(24, 26, 4, 1, INK0)
    c.rect(5, 23, 2, 2, A5)
    c.set(5, 23, A2)
    c.set(6, 24, A6)
    c.rect(25, 23, 2, 2, C5)
    c.set(25, 23, C3)
    c.set(26, 24, C9)
    return c


def ultrawide_rig():
    c = Canvas(32, 32)
    c.rect(1, 5, 30, 15, INK1)
    for x, y in ((1, 5), (30, 5), (1, 19), (30, 19)):
        c.clear(x, y)
    c.hline(2, 29, 5, V7)
    c.set(1, 6, V7)
    c.set(30, 6, V7)
    c.rect(3, 7, 26, 11, V9)
    c.hline(3, 28, 17, T8)
    rows = [
        (8, [(5, 10, T2), (12, 16, V1), (18, 21, A5)]),
        (9, [(5, 7, T5), (13, 22, V3)]),
        (10, [(7, 9, A5), (11, 16, T4), (18, 24, V4)]),
        (11, [(5, 8, V1), (10, 14, T5)]),
        (12, [(5, 12, T4), (14, 20, A4), (22, 25, V3)]),
        (13, [(7, 9, V3), (11, 23, V1)]),
        (14, [(5, 11, V4), (13, 17, A5), (19, 24, T5)]),
        (15, [(5, 8, T2), (10, 19, V3), (21, 25, T4)]),
        (16, [(5, 12, V4), (14, 16, A4)]),
    ]
    for y, segs in rows:
        for x0, x1, col in segs:
            c.hline(x0, x1, y, col)
    c.set(18, 16, A2)
    c.set(17, 18, A5)
    c.set(15, 18, V4)
    # stand
    c.rect(14, 20, 4, 3, C9)
    c.vline(14, 20, 22, C6)
    c.vline(15, 20, 22, C8)
    c.rect(8, 23, 16, 2, C8)
    c.hline(8, 23, 23, C6)
    c.hline(8, 23, 24, C9)
    c.clear(8, 24)
    c.clear(23, 24)
    # keyboard + mouse
    c.rect(4, 26, 24, 3, INK2)
    c.hline(5, 26, 26, C8)
    for kx in range(5, 27, 2):
        c.set(kx, 27, C5)
        c.set(kx + 1, 27, C8)
    for kx in range(6, 27, 2):
        c.set(kx, 28, C6)
    c.hline(6, 25, 29, V5)
    c.hline(8, 12, 29, V3)
    c.set(14, 29, T5)
    c.rect(28, 27, 3, 2, C8)
    c.set(29, 27, C6)
    return c


def desk_terminal():
    c = Canvas(32, 32)
    c.rect(5, 7, 22, 14, C8)
    c.hline(5, 26, 6, C7)
    for x, y in ((5, 6), (26, 6), (5, 20), (26, 20)):
        c.clear(x, y)
    c.vline(5, 7, 19, C6)
    c.vline(26, 7, 19, C9)
    c.hline(6, 25, 20, INK1)
    for x in (19, 21, 23):
        c.set(x, 7, C9)
    # screen
    c.rect(8, 9, 16, 9, INK0)
    c.rect(9, 10, 14, 7, T8)
    c.hline(10, 15, 10, T2)
    c.hline(10, 12, 11, T5)
    c.hline(14, 20, 11, V3)
    c.hline(10, 18, 12, T4)
    c.hline(20, 22, 12, A4)
    c.hline(10, 12, 13, A5)
    c.hline(10, 17, 14, V1)
    c.hline(10, 14, 15, T5)
    c.hline(16, 18, 15, T4)
    c.set(10, 16, A2)
    c.set(11, 16, A2)
    c.set(24, 18, T4)
    c.set(25, 18, T8)
    c.set(24, 19, T8)
    # keyboard deck
    c.rect(2, 22, 28, 4, C9)
    c.hline(3, 28, 22, C6)
    c.hline(3, 28, 25, INK1)
    for kx in range(4, 28, 2):
        c.set(kx, 23, C5)
        c.set(kx + 1, 23, C8)
    for kx in range(5, 27, 2):
        c.set(kx, 24, C8)
    c.rect(23, 24, 2, 1, V3)
    c.set(27, 22, A5)
    c.hline(6, 25, 26, V5)
    c.hline(10, 16, 26, V3)
    c.set(4, 26, C8)
    c.set(28, 26, C8)
    return c


def oscilloscope():
    c = Canvas(32, 32)
    # handle
    c.hline(9, 22, 5, C5)
    c.vline(9, 5, 7, C5)
    c.vline(22, 5, 7, C5)
    c.hline(13, 18, 5, C3)
    # body
    c.rect(3, 8, 26, 17, C8)
    for x, y in ((3, 8), (28, 8), (3, 24), (28, 24)):
        c.clear(x, y)
    c.hline(4, 27, 8, C7)
    c.vline(3, 9, 23, C6)
    c.vline(28, 9, 23, C9)
    c.hline(4, 27, 24, INK1)
    # screen
    c.rect(5, 10, 16, 12, INK0)
    c.rect(6, 11, 14, 10, T9)
    for gy in (13, 15, 17, 19):
        for gx in (8, 10, 12, 14, 16, 18):
            c.set(gx, gy, T8)
    for x in range(6, 20):
        y1 = int(round(15.5 + math.sin((x - 6) * 0.85) * 2.8))
        c.set(x, y1, T4)
        if 8 <= x <= 17 and x % 3 == 0:
            c.set(x, y1, T2)
    for x in range(6, 20, 2):
        c.set(x, 19, T7)
    # knobs and buttons
    c.rect(23, 11, 3, 3, C5)
    c.set(24, 12, C3)
    c.set(23, 13, C9)
    c.rect(23, 15, 3, 3, A6)
    c.set(24, 16, A4)
    c.set(26, 17, A8)
    c.set(22, 20, T5)
    c.set(24, 20, V4)
    c.set(26, 20, A5)
    # BNC and feet
    c.rect(4, 24, 3, 2, C3)
    c.set(5, 25, C7)
    c.rect(4, 26, 4, 1, INK1)
    c.rect(24, 25, 4, 2, INK1)
    return c


def soldering_rig():
    c = Canvas(32, 32)
    # station base
    c.rect(2, 16, 13, 11, C8)
    c.clear(2, 16)
    c.clear(14, 16)
    c.hline(3, 13, 16, C6)
    c.vline(2, 17, 25, C6)
    c.vline(14, 17, 25, C9)
    c.hline(3, 13, 26, INK1)
    c.rect(4, 18, 8, 6, INK1)
    c.rect(5, 19, 6, 4, T9)
    # amber readout
    c.set(6, 20, A4)
    c.set(10, 20, A4)
    c.hline(6, 10, 21, A5)
    c.set(6, 22, A4)
    c.set(10, 22, A4)
    c.set(8, 21, A2)
    # knob + LED
    c.rect(12, 20, 2, 2, C5)
    c.set(12, 20, C3)
    c.set(13, 21, C9)
    c.set(12, 18, T4)
    c.hline(4, 12, 24, A9)
    c.hline(6, 10, 24, A5)
    c.rect(3, 27, 11, 1, INK1)
    # holder base
    c.rect(18, 23, 12, 5, INK1)
    c.hline(18, 29, 23, C8)
    c.hline(19, 28, 24, C7)
    c.hline(19, 28, 27, INK0)
    c.set(26, 25, A5)
    c.set(27, 25, A4)
    # spring holder
    for y in range(14, 23):
        if y % 2 == 0:
            c.hline(19, 23, y, C5)
        else:
            c.hline(19, 23, y, C8)
            c.set(21, y, C5)
    # soldering iron
    for x, y, col in ((21, 13, V7), (22, 13, V5), (22, 12, V4), (23, 12, V5), (23, 11, V4),
                      (24, 11, V5), (24, 10, V4), (25, 10, V5), (25, 9, V4), (26, 9, V6),
                      (26, 8, C5), (27, 8, C3), (27, 7, C3), (28, 7, C5), (28, 6, C3),
                      (29, 6, A4), (29, 5, A5), (30, 6, A6)):
        c.set(x, y, col)
    # smoke wisp
    for x, y, col in ((28, 4, C6), (29, 4, C8), (28, 3, C6), (27, 2, C5), (28, 1, C6), (30, 3, C8)):
        c.set(x, y, col)
    # cord
    for x, y, col in ((15, 26, A6), (16, 26, A6), (17, 26, A6), (18, 25, A8)):
        c.set(x, y, col)
    return c


def arcade_cab():
    c = Canvas(32, 32)
    # marquee
    c.rect(7, 3, 18, 4, V9)
    c.clear(7, 3)
    c.clear(24, 3)
    c.hline(9, 22, 2, V5)
    cols = (A5, A4, T4, V3, A5, A4)
    for i, x in enumerate(range(9, 23, 3)):
        col = cols[i % len(cols)]
        c.rect(x, 4, 2, 2, col)
        if col == A5:
            c.set(x + 1, 4, A2)
    # screen housing
    c.rect(6, 7, 20, 13, INK1)
    c.vline(6, 7, 19, V7)
    c.vline(25, 7, 19, V7)
    c.hline(7, 24, 7, V9)
    c.set(6, 8, V4)
    c.set(25, 8, T5)
    c.rect(9, 9, 14, 9, INK0)
    c.rect(10, 10, 12, 7, T8)
    c.hline(10, 21, 16, T9)
    # Neon Paddle court
    for y in (11, 13, 15):
        c.set(15, y, T7)
        c.set(16, y + 1, T7)
    c.rect(11, 12, 2, 4, T4)
    c.vline(11, 12, 15, T2)
    c.rect(19, 10, 2, 4, V3)
    c.vline(19, 10, 13, V1)
    c.set(15, 11, A2)
    c.set(14, 12, A6)
    # control panel
    c.hline(6, 25, 20, C6)
    c.rect(7, 21, 18, 2, C7)
    c.hline(7, 24, 22, C8)
    c.rect(10, 21, 2, 1, C3)
    c.set(11, 20, C5)
    c.rect(11, 19, 2, 1, A4)
    c.set(11, 19, A2)
    c.rect(16, 20, 2, 1, T4)
    c.rect(19, 20, 2, 1, A4)
    c.set(22, 21, A5)
    # lower cabinet
    c.rect(6, 23, 20, 7, V9)
    c.vline(6, 23, 29, V7)
    c.vline(25, 23, 29, V7)
    c.rect(7, 23, 2, 7, V7)
    c.rect(23, 23, 2, 7, V7)
    c.vline(8, 23, 29, V4)
    c.vline(24, 23, 29, T5)
    c.hline(9, 22, 23, A6)
    c.hline(10, 15, 23, A5)
    c.rect(13, 25, 5, 5, INK1)
    c.rect(14, 26, 1, 2, INK2)
    c.rect(16, 26, 1, 2, INK2)
    c.set(15, 28, A5)
    c.set(15, 29, A6)
    # base
    c.rect(5, 30, 22, 1, INK0)
    c.rect(7, 31, 18, 1, INK0)
    return c


def turntable():
    c = Canvas(32, 32)
    # hologram bits floating over the record
    for x, y, col in ((10, 6, V3), (12, 5, V1), (15, 5, T4), (18, 6, V4), (20, 7, T5),
                      (9, 8, V4), (21, 8, V3), (12, 9, V9), (13, 9, V7), (14, 9, V9),
                      (9, 10, V7), (17, 10, V7)):
        c.set(x, y, col)
    # deck base
    c.rect(2, 12, 28, 12, C9)
    c.clear(2, 12)
    c.clear(29, 12)
    c.hline(3, 28, 12, C8)
    c.vline(2, 13, 23, C7)
    c.vline(29, 13, 23, C9)
    c.rect(2, 24, 28, 3, INK1)
    c.hline(3, 28, 24, C6)
    c.hline(3, 28, 26, INK0)
    c.clear(2, 26)
    c.clear(29, 26)
    c.rect(4, 27, 4, 1, INK0)
    c.rect(24, 27, 4, 1, INK0)
    # record
    c.disc(13, 18, 8, INK0)
    c.ring(13, 18, 6, V9)
    c.ring(13, 18, 5, V6, 20, 200)
    c.ring(13, 18, 7, V3, 175, 265)
    c.ring(13, 18, 6, V4, 185, 255)
    c.disc(13, 18, 2, A5)
    c.set(12, 17, A4)
    c.set(13, 18, A2)
    c.set(14, 19, A6)
    # tonearm
    c.rect(23, 13, 3, 3, C7)
    c.set(24, 14, C3)
    c.set(25, 15, C5)
    for x, y, col in ((22, 15, C3), (21, 16, C3), (21, 17, C5), (20, 18, A4), (20, 19, A6)):
        c.set(x, y, col)
    # controls
    c.rect(24, 21, 2, 1, T4)
    c.rect(27, 21, 1, 1, A4)
    c.hline(23, 25, 22, V3)
    return c


def espresso_machine():
    c = Canvas(32, 32)
    # cups on top
    c.rect(7, 2, 4, 2, C5)
    c.hline(8, 9, 2, C3)
    c.set(11, 3, C5)
    c.rect(13, 2, 4, 2, C7)
    c.hline(14, 15, 2, C5)
    # top tray
    c.rect(4, 4, 24, 2, C5)
    c.hline(5, 26, 4, C3)
    c.hline(5, 26, 5, C7)
    # body
    c.rect(4, 6, 24, 18, C8)
    for x, y in ((4, 6), (27, 6), (4, 23), (27, 23)):
        c.clear(x, y)
    c.vline(5, 7, 22, C5)
    c.vline(6, 8, 21, C7)
    c.vline(26, 7, 22, C9)
    c.rect(8, 7, 18, 17, C7)
    c.hline(8, 25, 7, C6)
    c.rect(8, 8, 18, 2, C8)
    c.hline(8, 25, 8, C5)
    # gauge
    c.disc(21, 11, 3, C5)
    c.disc(21, 11, 2, INK1)
    c.set(21, 11, A5)
    c.set(20, 10, A4)
    c.set(22, 12, A6)
    # LEDs
    c.set(10, 10, A5)
    c.set(12, 10, T4)
    c.set(14, 10, A6)
    # group head
    c.rect(11, 12, 7, 4, INK1)
    c.hline(11, 17, 12, C6)
    c.hline(11, 17, 15, C5)
    c.rect(12, 16, 5, 2, C5)
    # portafilter handle
    c.rect(17, 16, 8, 2, A8)
    c.hline(18, 24, 16, A6)
    c.set(25, 17, INK0)
    # steam wand
    for x, y, col in ((24, 10, C3), (25, 11, C3), (25, 12, C3), (25, 13, C3), (25, 14, C3),
                      (24, 15, C5)):
        c.set(x, y, col)
    # cup under the spout
    c.rect(13, 18, 5, 5, C3)
    c.hline(13, 17, 18, A8)
    c.set(14, 18, A6)
    c.set(16, 18, A5)
    c.vline(13, 19, 22, C5)
    c.vline(17, 19, 22, C5)
    c.rect(18, 20, 2, 2, C5)
    c.set(18, 20, C3)
    # drip tray
    c.rect(6, 23, 20, 2, C5)
    c.hline(6, 25, 23, C3)
    c.hline(7, 24, 24, C7)
    for gx in range(8, 25, 3):
        c.set(gx, 24, C8)
    c.rect(6, 25, 20, 2, C9)
    c.hline(7, 24, 26, INK1)
    c.rect(7, 27, 3, 1, INK0)
    c.rect(22, 27, 3, 1, INK0)
    return c


ITEM_BUILDERS = [
    ("nixie_clock", nixie_clock),
    ("arcade_cab", arcade_cab),
    ("turntable", turntable),
    ("espresso_machine", espresso_machine),
    ("ultrawide_rig", ultrawide_rig),
    ("oscilloscope", oscilloscope),
    ("soldering_rig", soldering_rig),
    ("desk_terminal", desk_terminal),
]


# ---------------------------------------------------------------------------
# Gracie sprite: 48x48 frames, 4 directions x 4 walk columns
# ---------------------------------------------------------------------------

def gracie_frame(facing, step):
    """step: +1 left leg up, -1 right leg up, 0 idle."""
    if facing == "right":
        return gracie_frame("left", step).flip_h()
    if facing in ("down", "up"):
        return gracie_front_back(facing, step)
    return gracie_left(step)


def gracie_front_back(facing, step):
    c = Canvas(48, 48)
    ldy = -2 if step == 1 else 0
    rdy = -2 if step == -1 else 0
    larm = -1 if step == 1 else 0
    rarm = -1 if step == -1 else 0

    # shoes first (behind legs)
    # left shoe
    sy = 44 + ldy
    c.hline(15, 21, sy, C3)
    c.hline(13, 22, sy + 1, C5)
    c.hline(14, 21, sy + 1, C3)
    c.hline(13, 22, sy + 2, INK0)
    c.set(14, sy + 1, T5)
    c.set(16, sy, A5)
    # right shoe
    sy = 44 + rdy
    c.hline(26, 32, sy, C3)
    c.hline(24, 33, sy + 1, C5)
    c.hline(25, 32, sy + 1, C3)
    c.hline(24, 33, sy + 2, INK0)
    c.set(33, sy + 1, T5)
    c.set(31, sy, A5)

    # pelvis / cargo pants
    c.rect(15, 34, 18, 4, C8)
    c.hline(16, 20, 34, C7)
    c.hline(24, 31, 37, C9)
    # left leg
    y1 = 43 + ldy
    c.rect(15, 37, 7, y1 - 37 + 1, C8)
    c.vline(15, 37, y1, C7)
    c.vline(16, 38, y1 - 1, C8)
    c.vline(21, 38, y1, C9)
    c.rect(15, 38, 3, 3, C6)
    c.set(16, 38, C7)
    c.hline(15, 17, 40, C9)
    # right leg
    y1 = 43 + rdy
    c.rect(25, 37, 6, y1 - 37 + 1, C8)
    c.vline(26, 38, y1 - 1, C7)
    c.vline(30, 37, y1, C9)
    c.rect(28, 38, 3, 3, C6)
    c.set(29, 38, C7)
    c.hline(28, 30, 40, C9)

    # sleeves
    for sx0, sx1, arm_dy in ((9, 13, larm), (34, 38, rarm)):
        top = 22 + arm_dy
        c.rect(sx0, top, sx1 - sx0 + 1, 6, V7)
        c.hline(sx0 + 1, sx1 - 1, top, V5)
        c.hline(sx0, sx1, top + 4, V6)
        c.hline(sx1 - 1, sx1, top + 5, V9)
    # forearms
    for sx0, arm_dy, left in ((10, larm, True), (35, rarm, False)):
        top = 27 + arm_dy
        c.rect(sx0, top, 3, 7, S5)
        c.vline(sx0, top, top + 5, S3)
        c.vline(sx0 + 2, top, top + 5, S7)
        c.rect(sx0, top + 5, 3, 2, S5)
        c.set(sx0, top + 6, S3)
        c.set(sx0 + 2, top + 6, S7)
    # rim light on sleeves
    c.set(9, 23 + larm, V4)
    c.set(10, 22 + larm, V3)
    c.set(38, 23 + rarm, A6)
    c.set(38, 24 + rarm, A5)

    # oversized tee
    for y in range(21, 36):
        t = (y - 21) / 14.0
        xl = int(round(15 - 3 * t))
        xr = int(round(32 + 3 * t))
        c.hline(xl, xr, y, V7)
        c.set(xl, y, V6)
        if y >= 23:
            c.set(xl + 1, y, V5)
        if y <= 34:
            c.set(xr, y, V9)
            c.set(xr - 1, y, V9) if y >= 25 else None
    c.hline(16, 31, 21, V6)
    c.hline(18, 26, 21, V5)
    c.hline(14, 33, 35, V9)
    # sleeve seams and folds
    c.vline(14, 23, 27, V9)
    c.vline(33, 23, 27, V9)
    for x, y in ((28, 30), (29, 31), (29, 32), (21, 32), (20, 31)):
        c.set(x, y, V9)

    # neck
    c.rect(21, 18, 6, 6, S5)
    c.vline(21, 19, 23, S7)
    c.vline(26, 19, 23, S7)
    c.vline(22, 20, 23, S3)
    # collar U
    for x, y in ((20, 22), (20, 23), (21, 24), (22, 24), (23, 24), (24, 24), (25, 24),
                 (26, 24), (27, 23), (27, 22)):
        c.set(x, y, V9)

    if facing == "down":
        # band tee front print: vinyl-sun emblem
        c.ring(24, 28, 3, A5)
        c.set(24, 28, A2)
        c.set(23, 27, A4)
        c.set(26, 30, A6)
        c.set(19, 28, A4)
        c.set(29, 28, A4)
        c.set(18, 29, A6)
        c.set(30, 29, A6)

        # back hair mass
        c.ellipse(24, 10, 10, 8, H9)
        c.disc(23, 5, 5, H9)
        c.disc(18, 7, 3, H9)
        c.disc(29, 7, 3, H9)
        c.disc(15, 11, 2, H9)
        c.disc(33, 11, 2, H9)
        c.disc(16, 15, 2, H9)
        c.disc(32, 15, 2, H9)
        # face
        c.ellipse(24, 14, 6, 7, S5)
        c.ellipse(24, 13, 6, 6, S5)
        # skin shading
        c.disc(21, 14, 2, S3)
        c.set(20, 12, S1)
        c.set(21, 11, S1)
        c.set(19, 15, S3)
        c.vline(29, 12, 18, S7)
        c.set(28, 19, S7)
        c.hline(22, 26, 20, S7)
        c.set(24, 16, S7)
        # eyes and brows
        c.hline(19, 21, 12, H9)
        c.hline(26, 28, 12, H9)
        c.hline(20, 21, 14, H9)
        c.hline(27, 28, 14, H9)
        c.set(20, 14, H7)
        c.set(27, 14, H7)
        c.set(23, 18, S7)
        c.set(24, 18, S9)
        c.set(25, 18, S7)
        # ears + gold hoops
        c.rect(16, 14, 2, 2, S5)
        c.rect(30, 14, 2, 2, S5)
        c.rect(16, 16, 2, 3, A5)
        c.set(16, 16, A2)
        c.set(17, 17, INK1)
        c.set(17, 18, A6)
        c.rect(30, 16, 2, 3, A5)
        c.set(31, 16, A2)
        c.set(30, 17, INK1)
        c.set(30, 18, A6)
        # front curls over the forehead
        c.disc(19, 8, 2, H9)
        c.disc(23, 6, 2.5, H9)
        c.disc(27, 8, 2, H9)
        c.disc(16, 11, 2, H9)
        c.disc(32, 11, 2, H9)
        c.disc(21, 9, 1.5, H9)
        c.disc(26, 10, 1.5, H9)
        # hair texture + clip
        for x, y, col in ((22, 4, H7), (24, 5, H7), (19, 7, H7), (28, 6, H7), (17, 9, H7),
                          (18, 9, H7), (30, 9, H7), (22, 8, H7), (25, 9, H7), (10, 7, V4),
                          (20, 3, H7), (26, 4, H7)):
            c.set(x, y, col)
        c.rect(28, 4, 3, 1, A5)
        c.set(29, 5, A4)
        c.set(30, 5, A6)
        c.set(31, 4, A5)
        # rim light on the hair edges
        for y in range(2, 17):
            xs = [x for x in range(48) if c.get(x, y) in (H9, H7)]
            if xs:
                if y in (3, 4, 5, 6, 7, 8, 9, 10):
                    c.set(xs[0], y, V4 if y % 2 else V3)
                if y in (4, 5, 6, 7, 8, 9):
                    c.set(xs[-1], y, A5 if y % 2 else A6)
    else:
        # back view: tee back print
        c.hline(20, 28, 27, A5)
        c.hline(22, 26, 28, A4)
        c.hline(20, 28, 29, A5)
        c.set(20, 27, A6)
        c.set(28, 29, A6)
        c.hline(22, 26, 31, V9)
        # nape
        c.rect(21, 20, 6, 2, S7)
        # big curly hair from behind
        c.ellipse(24, 11, 9, 10, H9)
        c.disc(23, 4, 5, H9)
        c.disc(17, 8, 3, H9)
        c.disc(31, 8, 3, H9)
        c.disc(15, 13, 2, H9)
        c.disc(33, 13, 2, H9)
        c.disc(16, 17, 2, H9)
        c.disc(32, 17, 2, H9)
        for x, y in ((20, 6), (21, 6), (26, 8), (27, 8), (22, 12), (23, 12), (28, 14),
                     (29, 14), (18, 16), (19, 16), (24, 17), (25, 17), (25, 4), (19, 10),
                     (30, 11), (21, 16)):
            c.set(x, y, H7)
        c.disc(20, 9, 1.5, H7)
        c.disc(27, 13, 1.5, H7)
        c.disc(22, 15, 1.5, H7)
        # clip + ear hoops from behind
        c.rect(28, 4, 3, 1, A5)
        c.set(29, 5, A4)
        c.set(30, 5, A6)
        c.rect(15, 16, 2, 3, A5)
        c.set(15, 16, A2)
        c.set(16, 17, INK1)
        c.rect(31, 16, 2, 3, A5)
        c.set(32, 16, A2)
        c.set(31, 17, INK1)
        for y in range(1, 19):
            xs = [x for x in range(48) if c.get(x, y) in (H9, H7)]
            if xs:
                if y in (2, 3, 4, 5, 6, 7, 8, 9, 10):
                    c.set(xs[0], y, V4 if y % 2 else V3)
                if y in (3, 4, 5, 6, 7, 8, 9):
                    c.set(xs[-1], y, A5 if y % 2 else A6)
    return c


def gracie_left(step):
    c = Canvas(48, 48)
    front_dy = -2 if step == 1 else 0
    back_dy = -2 if step == -1 else 0
    arm_dy = -1 if step == 1 else 0

    # back shoe (further from camera)
    sy = 44 + back_dy
    c.hline(22, 28, sy, C5)
    c.hline(21, 30, sy + 1, C7)
    c.hline(21, 30, sy + 2, INK0)
    c.set(28, sy + 1, T5)
    # front shoe (toe points left)
    sy = 44 + front_dy
    c.hline(15, 22, sy, C3)
    c.hline(13, 23, sy + 1, C5)
    c.hline(14, 15, sy + 1, C3)
    c.hline(16, 21, sy + 1, C3)
    c.hline(13, 23, sy + 2, INK0)
    c.set(14, sy + 1, T5)
    c.set(17, sy, A5)

    # back leg
    y1 = 43 + back_dy
    c.rect(23, 36, 6, y1 - 36 + 1, C8)
    c.vline(28, 37, y1, C9)
    c.rect(25, 38, 2, 3, C6)
    c.set(25, 38, C7)
    # front leg
    y1 = 43 + front_dy
    c.rect(17, 36, 7, y1 - 36 + 1, C8)
    c.vline(17, 37, y1, C7)
    c.vline(23, 37, y1, C9)
    c.rect(18, 38, 3, 3, C6)
    c.set(19, 38, C7)
    c.hline(18, 20, 40, C9)
    # pelvis
    c.rect(17, 34, 12, 3, C8)
    c.hline(18, 21, 34, C7)
    c.hline(24, 28, 34, C9)

    # tee body (side)
    for y in range(21, 36):
        t = (y - 21) / 14.0
        xl = int(round(17 - 2 * t))
        xr = int(round(30 + 2 * t))
        c.hline(xl, xr, y, V7)
        c.set(xl, y, V6)
        if y >= 23:
            c.set(xl + 1, y, V5) if y % 3 != 0 else None
        if y <= 34:
            c.set(xr, y, V9)
        if y >= 26:
            c.set(xr - 1, y, V9) if y % 2 == 0 else None
    c.hline(18, 29, 21, V6)
    c.hline(18, 24, 21, V5)
    c.hline(16, 31, 35, V9)
    # front chest emblem peeking out
    for x, y, col in ((17, 27, A5), (18, 27, A5), (17, 28, A4), (18, 29, A5), (17, 29, A5)):
        c.set(x, y, col)
    # back fold
    c.vline(27, 25, 33, V9)
    c.set(26, 30, V9)

    # neck (in chin shadow)
    c.rect(20, 18, 5, 6, S7)
    c.vline(20, 19, 23, S5)
    c.vline(21, 20, 23, S3)
    # collar
    for x, y in ((19, 22), (19, 23), (20, 24), (21, 24), (22, 24), (23, 24), (24, 23), (25, 22)):
        c.set(x, y, V9)

    # near sleeve + arm
    top = 22 + arm_dy
    c.rect(19, top, 7, 6, V7)
    c.hline(20, 25, top, V5)
    c.hline(19, 25, top + 4, V6)
    c.hline(23, 25, top + 5, V9)
    c.vline(25, top + 1, top + 4, V9)
    top = 27 + arm_dy
    c.rect(20, top, 3, 7, S5)
    c.vline(20, top, top + 5, S3)
    c.vline(22, top, top + 5, S7)
    c.rect(20, top + 5, 3, 2, S5)
    c.set(20, top + 6, S3)
    c.set(22, top + 6, S7)
    c.set(19, 23 + arm_dy, V3)
    c.set(20, 22 + arm_dy, V4)
    c.set(25, 23 + arm_dy, A6)

    # head profile (facing left)
    c.ellipse(22, 14, 6, 7, S5)
    c.ellipse(22, 13, 6, 6, S5)
    # nose + chin
    c.set(15, 15, S5)
    c.set(15, 16, S3)
    c.set(16, 16, S3)
    c.set(16, 19, S5)
    c.set(17, 20, S5)
    # skin highlights and shading
    c.set(18, 11, S1)
    c.set(17, 12, S1)
    c.disc(18, 17, 1.5, S3)
    c.set(17, 13, S3)
    c.vline(27, 11, 18, S7)
    c.hline(18, 24, 20, S7)
    # eye, brow, mouth
    c.hline(17, 19, 12, H9)
    c.set(18, 14, H9)
    c.set(19, 14, H9)
    c.set(16, 18, S7)
    c.set(17, 18, S9)
    # ear + gold hoop
    c.rect(22, 14, 2, 3, S5)
    c.set(22, 14, S3)
    c.rect(22, 17, 2, 3, A5)
    c.set(22, 17, A2)
    c.set(23, 18, INK1)
    c.set(23, 19, A6)

    # curly hair: back mass, bun, top curls, forehead curl
    c.ellipse(27, 10, 6, 8, H9)
    c.disc(32, 5, 4, H9)
    c.disc(23, 6, 3, H9)
    c.disc(19, 7, 2, H9)
    c.disc(17, 9, 1.5, H9)
    c.disc(27, 2, 2, H9)
    c.disc(36, 8, 1.5, H9)
    c.disc(29, 15, 2, H9)
    c.rect(28, 15, 2, 4, H9)
    for x, y in ((24, 4), (25, 5), (29, 3), (31, 4), (32, 6), (33, 8), (28, 8), (29, 9),
                 (30, 12), (31, 13), (20, 7), (21, 7), (23, 8), (30, 16), (28, 17), (34, 5),
                 (26, 7), (27, 9)):
        c.set(x, y, H7)
    c.disc(29, 8, 1.5, H7)
    c.disc(24, 7, 1.5, H7)
    # messy amber clip
    c.rect(30, 3, 3, 1, A5)
    c.set(31, 4, A4)
    c.set(32, 4, A6)
    c.set(33, 3, A5)
    # rim light around hair
    for y in range(1, 19):
        xs = [x for x in range(48) if c.get(x, y) in (H9, H7)]
        if xs:
            if y in (2, 3, 4, 5, 6, 7, 8, 9, 10) and xs[0] < 25:
                c.set(xs[0], y, V4 if y % 2 else V3)
            if y in (3, 4, 5, 6, 7, 8, 9, 10):
                c.set(xs[-1], y, A5 if y % 2 else A6)
    return c


GRACIE_ROWS = [("down", 0), ("left", 1), ("right", 2), ("up", 3)]
GRACIE_COLS = [0, 1, 0, -1]  # idle, left step, idle, right step


def build_gracie_sheet():
    sheet = Canvas(48 * 4, 48 * 4)
    for row, (facing, _r) in enumerate(GRACIE_ROWS):
        for col, step in enumerate(GRACIE_COLS):
            fr = gracie_frame(facing, step)
            sheet.blit(fr, col * 48, row * 48)
    return sheet


# ---------------------------------------------------------------------------
# Terminal & Workbench room card: 224x128 (7x4 tiles of 32)
# ---------------------------------------------------------------------------

def room_desk():
    W, H = 224, 128
    c = Canvas(W, H)
    # wall
    c.rect(0, 0, W, 64, C9)
    for x in range(0, W, 32):
        c.vline(x, 0, 57, C8)
    for y in (18, 36, 52):
        for x in range(0, W, 32):
            c.hline(x + 3, x + 28, y, C8)
    # concrete texture specks
    for i in range(90):
        x = (i * 53 + 11) % W
        y = 10 + (i * 31 + 7) % 46
        c.set(x, y, C7 if i % 3 == 0 else C8)
    # ceiling strip + violet neon
    c.rect(0, 0, W, 6, INK1)
    c.hline(10, 128, 7, V5)
    c.hline(10, 128, 8, V7)
    for x in range(14, 126, 14):
        c.hline(x, x + 6, 7, V3)
    c.hline(14, 40, 9, V9)
    c.hline(70, 100, 9, V9)
    # baseboard
    c.rect(0, 56, W, 8, C7)
    c.hline(0, W - 1, 56, C5)
    c.hline(0, W - 1, 57, C6)
    c.hline(0, W - 1, 63, INK1)
    # floor tiles
    c.rect(0, 64, W, 64, INK2)
    for ty in range(64, H, 32):
        c.hline(0, W - 1, ty, C9)
    for tx in range(0, W, 32):
        c.vline(tx, 64, H - 1, C9)
    for idx, (tx, ty) in enumerate([(i * 32, 64 + j * 32) for i in range(7) for j in range(2)]):
        if (idx + (tx // 32)) % 2 == 0:
            c.rect(tx + 1, ty + 1, 31, 31, C9)
        for k in range(5):
            sx = tx + 4 + ((k * 7 + tx) % 24)
            sy = ty + 5 + ((k * 11 + ty) % 22)
            c.set(sx, sy, C8 if k % 2 else C7)
    # subtle violet glow from the neon on the floor near the wall
    for x in range(12, 126, 2):
        if (x // 2) % 3 == 0:
            c.set(x, 66, V9)
        if (x // 2) % 5 == 0:
            c.set(x + 1, 68, V9)

    # pegboard on left wall
    px0, py0, pw, ph = 8, 13, 64, 38
    c.rect(px0, py0, pw, ph, INK0)
    c.rect(px0 + 1, py0 + 1, pw - 2, ph - 2, C8)
    for yy in range(py0 + 4, py0 + ph - 2, 6):
        for xx in range(px0 + 4, px0 + pw - 2, 6):
            c.set(xx, yy, INK1)
    # wrench
    c.vline(17, 20, 38, C3)
    c.rect(16, 19, 3, 3, C3)
    c.set(17, 20, C9)
    c.rect(16, 39, 3, 2, C5)
    # pliers
    c.vline(26, 20, 30, C5)
    c.vline(29, 20, 30, C5)
    c.set(27, 31, C5)
    c.set(28, 31, C5)
    c.vline(27, 32, 40, A6)
    c.vline(28, 32, 40, A5)
    c.set(26, 19, C3)
    c.set(29, 19, C3)
    c.set(26, 20, C3)
    c.set(29, 20, C3)
    # screwdrivers
    c.vline(37, 18, 26, A5)
    c.vline(37, 27, 36, C3)
    c.vline(43, 18, 26, V4)
    c.vline(43, 27, 36, C3)
    c.rect(36, 17, 3, 2, A4)
    c.rect(42, 17, 3, 2, V3)
    # small coil of cyan cable
    c.ring(54, 27, 6, T5, 40, 320)
    c.ring(54, 27, 5, T7, 60, 300)
    c.rect(51, 20, 2, 3, A5)
    c.set(52, 22, C3)
    # small soldering iron silhouette on pegboard
    c.vline(61, 22, 34, C5)
    c.vline(62, 22, 28, V4)
    c.set(61, 21, C3)
    c.set(61, 35, A5)
    # pegboard border
    c.hline(px0, px0 + pw - 1, py0, INK1)
    c.hline(px0, px0 + pw - 1, py0 + ph - 1, INK1)
    c.vline(px0, py0, py0 + ph - 1, INK1)
    c.vline(px0 + pw - 1, py0, py0 + ph - 1, INK1)

    # poster between pegboard and window
    qx, qy, qw, qh = 80, 12, 24, 34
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
    c.set(qx + 3, qy + 3, A5)
    c.set(qx + qw - 4, qy + 3, A5)
    c.set(qx + 3, qy + qh - 4, A5)
    c.set(qx + qw - 4, qy + qh - 4, A5)

    # rain window with San Juan skyline on the right
    wx, wy, ww, wh = 144, 8, 76, 46
    c.rect(wx - 2, wy - 2, ww + 4, wh + 4, INK1)
    c.rect(wx - 1, wy - 1, ww + 2, wh + 2, C8)
    # glass
    c.rect(wx, wy, ww, wh, V9)
    c.rect(wx, wy, ww, 10, V6)
    c.rect(wx, wy, ww, 5, V5)
    c.hline(wx, wx + ww - 1, wy, V4)
    c.rect(wx, wy + 26, 30, 20, V7)
    c.rect(wx + 44, wy + 28, 32, 18, V7)
    # skyline
    buildings = [(2, 20, 10, 26), (13, 10, 9, 36), (23, 24, 8, 22), (32, 16, 10, 30),
                 (43, 6, 8, 40), (52, 22, 9, 24), (62, 14, 12, 32)]
    for bx, by, bw, bh in buildings:
        c.rect(wx + bx, wy + by, bw, bh, INK1)
        c.vline(wx + bx, wy + by, wy + wh - 1, C9)
        # lit windows
        for yy in range(wy + by + 3, wy + by + bh - 2, 5):
            for xx in range(wx + bx + 2, wx + bx + bw - 1, 4):
                k = (xx * 7 + yy * 13) % 5
                if k < 2:
                    c.set(xx, yy, A5 if k == 0 else A4)
                elif k == 2:
                    c.set(xx, yy, T5)
                elif k == 3:
                    c.set(xx, yy, V3)
    # tallest tower neon crown
    c.rect(wx + 45, wy + 2, 4, 4, V4)
    c.rect(wx + 46, wy + 1, 2, 6, V3)
    c.set(wx + 47, wy + 7, A5)
    # rain streaks
    for i in range(46):
        rx = wx + 1 + (i * 17 + 3) % (ww - 4)
        ry = wy + 1 + (i * 11 + 5) % (wh - 8)
        c.set(rx, ry, T2 if i % 3 == 0 else T7)
        if i % 4 == 0:
            c.set(rx - 1, ry + 2, T5)
            c.set(rx - 2, ry + 4, T5)
    # mullions
    c.rect(wx + 37, wy, 3, wh, C8)
    c.vline(wx + 37, wy, wy + wh - 1, C7)
    c.vline(wx + 39, wy, wy + wh - 1, INK1)
    c.rect(wx, wy + 22, ww, 2, C8)
    c.hline(wx, wx + ww - 1, wy + 23, INK1)
    # frame inner bevel
    c.hline(wx, wx + ww - 1, wy - 1, C5)
    c.vline(wx - 1, wy, wy + wh - 1, C6)
    # window sill
    c.rect(wx - 4, wy + wh + 2, ww + 8, 4, C6)
    c.hline(wx - 4, wx + ww + 3, wy + wh + 2, C3)
    c.hline(wx - 4, wx + ww + 3, wy + wh + 5, INK1)
    # wall outlet
    c.rect(132, 40, 6, 8, C7)
    c.set(134, 43, INK1)
    c.set(135, 43, INK1)
    c.set(134, 45, INK1)
    c.set(135, 45, INK1)

    # violet rug on the floor
    rx0, ry0, rw, rh = 48, 86, 142, 36
    c.rect(rx0 + 2, ry0, rw - 4, rh, V9)
    c.rect(rx0, ry0 + 2, rw, rh - 4, V9)
    c.hline(rx0 + 2, rx0 + rw - 3, ry0, V6)
    c.hline(rx0 + 2, rx0 + rw - 3, ry0 + rh - 1, V7)
    c.vline(rx0, ry0 + 2, ry0 + rh - 3, V6)
    c.vline(rx0 + rw - 1, ry0 + 2, ry0 + rh - 3, V7)
    c.rect(rx0 + 4, ry0 + 3, rw - 8, rh - 6, V7)
    c.rect(rx0 + 7, ry0 + 5, rw - 14, rh - 10, V9)
    # rug pattern: diamonds and stripes
    for xx in range(rx0 + 16, rx0 + rw - 12, 22):
        cy = ry0 + rh // 2
        for d in range(5):
            c.set(xx - d, cy - (4 - d), V5)
            c.set(xx + d, cy - (4 - d), V5)
            c.set(xx - d, cy + (4 - d), V6)
            c.set(xx + d, cy + (4 - d), V6)
        c.set(xx, cy, A6)
        c.set(xx, cy - 1, A5)
        c.rect(xx - 1, cy, 3, 1, V9)
    c.hline(rx0 + 10, rx0 + rw - 11, ry0 + 9, V6)
    c.hline(rx0 + 10, rx0 + rw - 11, ry0 + rh - 10, V6)
    # rug fringe
    for fx in range(rx0 + 2, rx0 + rw - 2, 4):
        c.set(fx, ry0 - 1, V6)
        c.set(fx + 1, ry0 + rh, V7)
    # warm amber light spill from the lamp on the left floor
    for x in range(6, 44, 3):
        c.set(x, 66 + (x % 5), A9)
        if x % 6 == 0:
            c.set(x + 1, 69 + (x % 3), A9)
    return c


def preview_grid(items, cols=4, cell=136, bg=C9, frame=C7):
    rows = (len(items) + cols - 1) // cols
    out = Canvas(cols * cell, rows * cell)
    out.rect(0, 0, out.w, out.h, bg)
    for i, spr in enumerate(items):
        gx = (i % cols) * cell
        gy = (i // cols) * cell
        out.rect(gx + 4, gy + 4, cell - 8, cell - 8, INK2)
        # frame
        out.hline(gx + 4, gx + cell - 5, gy + 4, frame)
        out.hline(gx + 4, gx + cell - 5, gy + cell - 5, frame)
        out.vline(gx + 4, gy + 4, gy + cell - 5, frame)
        out.vline(gx + cell - 5, gy + 4, gy + cell - 5, frame)
        big = spr.scaled(4)
        out.blit(big, gx + (cell - 128) // 2, gy + (cell - 128) // 2)
    return out


def main():
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(PREV, exist_ok=True)
    built = {}
    for key, fn in ITEM_BUILDERS:
        cv = fn()
        assert cv.w == 32 and cv.h == 32, key
        built[key] = cv
        write_png(os.path.join(OUT, key + ".png"), cv)

    sheet = build_gracie_sheet()
    write_png(os.path.join(OUT, "gracie_sheet.png"), sheet)
    idle = Canvas(48, 48)
    for y in range(48):
        for x in range(48):
            idle.px[y][x] = sheet.px[y][x]
    write_png(os.path.join(OUT, "gracie_idle.png"), idle)

    # Room cards and the full item catalog are built by scripts/build_loft_world.py.
    # Gracie preview: sheet on a dark panel with clearer cells
    gprev = Canvas(192 * 3 + 16, 192 * 3 + 16)
    gprev.rect(0, 0, gprev.w, gprev.h, C9)
    gprev.blit(sheet.scaled(3), 8, 8)
    write_png(os.path.join(PREV, "gracie-sheet-v1.png"), gprev)

    # palette compliance report
    used = set()
    for cv in list(built.values()) + [sheet, idle]:
        for row in cv.px:
            for col in row:
                if col is not None:
                    used.add(col)
    bad = used - PAL_SET
    print("sprites:", len(built) + 3, "colors used:", len(used), "out of palette:", len(bad))
    assert not bad


if __name__ == "__main__":
    main()
