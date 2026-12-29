#!/usr/bin/env python3
"""Build Isaac's Loft sprite: 48x48 frames, 4 directions x 4 walk columns.

Isaac is drawn from the photo: dark cap with a small white mark, thin gold
glasses, black shearling-collar jacket, blue-brown plaid flannel, gold chain,
blue jeans, dark sneakers. He is a visitor from another dimension, so the
sprite gets a faint gold rim, a violet rim, one small warm spark and a gold
lens glint. Nothing loud: to Gracie he is just Isaac.

Every pixel comes from docs/art/loft-palette.json. Outputs:
  static/sprites/isaac_sheet.png   192x192 (4x4 frames of 48x48)
  static/sprites/isaac_idle.png    48x48 first frame
  docs/art/mockups/isaac-sheet-v1.png, isaac-lineup-v1.png
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_loft_sprites as base  # noqa: E402
from build_loft_sprites import (  # noqa: E402
    Canvas, INK0, INK1, INK2, C9, C8, C7, C6, C5, C3,
    V9, V7, V6, V5, V4, V3, V1, A9, A8, A6, A5, A4, A2,
    T9, T8, T7, T5, T4, T2, S9, S7, S5, S3, S1, H9, H7,
)

ISAAC_ROWS = [("down", 0), ("left", 1), ("right", 2), ("up", 3)]
ISAAC_COLS = [0, 1, 0, -1]  # idle, left step, idle, right step

# Clean 4x4 tartan: blue-grey band, brown band, pale pin lines.
_PLAID = (
    (C6, C6, C3, C6),
    (C6, C7, C5, C7),
    (A8, A8, C3, A6),
    (A8, A6, A8, A8),
)


def _plaid(x, y):
    return _PLAID[(y - 22) % 4][(x - 17) % 4]


def isaac_frame(facing, step):
    """step: +1 left leg up, -1 right leg up, 0 idle."""
    if facing == "right":
        return isaac_frame("left", step).flip_h()
    if facing == "down":
        return isaac_front(step)
    if facing == "up":
        return isaac_back(step)
    return isaac_left(step)


def _spark(c, x, y):
    """One small four-point warm glint."""
    c.set(x, y, A2)
    c.set(x, y - 1, A5)
    c.set(x, y + 1, A4)
    c.set(x - 1, y, A4)
    c.set(x + 1, y, A5)


def _cap_rim(c, y0=2, y1=7, xlo=13, xhi=35):
    """Thin continuous rim on the crown: warm gold left, violet right."""
    for y in range(y0, y1 + 1):
        xs = [x for x in range(xlo, xhi + 1) if c.get(x, y) in (C9, C8, INK1, C7)]
        if not xs:
            continue
        c.set(xs[0], y, A4 if y % 2 == 0 else A5)
        c.set(xs[-1], y, V3 if y % 2 == 0 else V4)
    top = [x for x in range(xlo, xhi + 1) if c.get(x, y0 - 1) in (C9, C8)]
    if top:
        c.set(top[0], y0 - 1, A5)
        c.set(top[-1], y0 - 1, V3)


# ---------------------------------------------------------------------------
# Lower body, front / back view
# ---------------------------------------------------------------------------

def _legs_front_back(c, step, back=False):
    ldy = -2 if step == 1 else 0
    rdy = -2 if step == -1 else 0

    # sneakers (dark upper, pale sole)
    for x0, dy in ((13, ldy), (25, rdy)):
        sy = 43 + dy
        c.hline(x0 + 1, x0 + 8, sy, C7)
        c.rect(x0, sy + 1, 10, 2, INK2)
        c.hline(x0 + 1, x0 + 3, sy + 1, C8)
        c.set(x0 + 8, sy + 1, T5)
        c.set(x0, sy + 2, C5)
        c.set(x0 + 9, sy + 2, C5)
        c.hline(x0, x0 + 9, sy + 2, C3)

    # pelvis / waistband
    c.rect(14, 36, 20, 2, C6)
    c.hline(15, 21, 36, C5)
    c.hline(14, 33, 37, C7)
    c.vline(24, 36, 37, C7)
    c.set(23, 37, C8)
    if back:
        for px in (16, 25):
            c.rect(px, 36, 7, 2, C7)
            c.hline(px, px + 6, 36, C8)
            c.set(px + 3, 37, C5)
    else:
        c.hline(22, 25, 37, C8)
        c.set(24, 37, C5)

    # left leg
    y1 = 42 + ldy
    c.rect(14, 38, 8, y1 - 38 + 1, C6)
    c.vline(14, 38, y1 - 1, C5)
    c.vline(15, 38, y1 - 2, C5)
    c.vline(21, 39, y1, C7)
    c.vline(20, 40, y1, C7)
    c.set(17, 40, C3)
    c.set(18, 41, T7)
    c.hline(14, 21, y1, C7)
    # right leg
    y1 = 42 + rdy
    c.rect(26, 38, 8, y1 - 38 + 1, C6)
    c.vline(33, 38, y1 - 1, C7)
    c.vline(32, 39, y1, C7)
    c.vline(26, 39, y1, C7)
    c.vline(27, 41, y1, C7)
    c.hline(28, 29, 39, C5)
    c.set(30, 40, C3)
    c.set(29, 41, T7)
    c.hline(26, 33, y1, C7)


def _sleeve_front_back(c, top, mirror):
    """Clean black sleeve with lit shoulder cap and shearling cuff."""
    def p(x, y, col):
        c.set(47 - x if mirror else x, y, col)
    for x in range(6, 12):
        p(x, top, INK2)
    for y in range(top + 1, top + 11):
        for x in range(5, 12):
            p(x, y, INK2)
    for x in range(7, 12):
        p(x, top, C8)
    p(6, top, C8)
    p(5, top + 1, C8)
    p(6, top + 1, C7)
    p(5, top + 2, C7)
    p(6, top + 2, INK2)
    p(5, top + 7, C9)
    p(8, top + 5, C9)
    for y in (top + 4, top + 5, top + 7):
        p(11, y, INK1)
    p(10, top + 4, INK1)
    p(10, top + 7, INK1)
    # shearling cuff
    for x in range(5, 12):
        p(x, top + 10, C7)
        p(x, top + 11, C7)
    for x, y, col in ((5, top + 10, C5), (7, top + 10, C6), (9, top + 11, C5), (6, top + 11, C9), (8, top + 10, C6)):
        p(x, y, col)
    # hand
    for y in range(top + 12, top + 16):
        for x in range(7, 11):
            p(x, y, S7)
    p(7, top + 12, S5)
    p(7, top + 13, S5)
    p(10, top + 12, S9)
    p(10, top + 13, S9)
    p(10, top + 14, S9)
    p(8, top + 15, S5)
    p(9, top + 15, S5)


# ---------------------------------------------------------------------------
# Front view (facing the camera)
# ---------------------------------------------------------------------------

def isaac_front(step):
    c = Canvas(48, 48)
    larm = -1 if step == 1 else 0
    rarm = -1 if step == -1 else 0
    _legs_front_back(c, step, back=False)

    # ---- jacket body: black, open front ----
    c.rect(10, 23, 28, 13, INK2)
    c.hline(12, 35, 22, INK2)
    c.hline(12, 15, 22, C8)
    c.hline(32, 35, 22, C7)
    c.vline(10, 24, 27, C8)
    c.vline(10, 28, 35, C9)
    c.vline(37, 24, 35, INK1)
    c.hline(10, 37, 35, INK1)

    # ---- plaid flannel in the V opening ----
    for y in range(22, 36):
        grow = max(0, (y - 22) // 4)
        xl, xr = 21 - grow, 27 + grow
        for x in range(xl, xr + 1):
            c.set(x, y, _plaid(x, y))

    # ---- jacket front edges, folds, snaps ----
    for y in range(23, 36):
        grow = max(0, (y - 22) // 4)
        c.set(20 - grow, y, C8)
        c.set(28 + grow, y, C7)
    for x, y, col in ((13, 29, C8), (14, 30, INK1), (32, 29, C7), (32, 30, INK1),
                      (16, 34, C9), (30, 34, C9)):
        c.set(x, y, col)
    for mirror in (False, True):
        for x, y in ((16, 27), (15, 32)):
            xx = 47 - x if mirror else x
            c.set(xx, y, C3)
            c.set(xx, y - 1, C5)
            c.set(xx, y + 1, C7)

    # ---- shearling collar ----
    for mirror in (False, True):
        def p(x, y, col):
            c.set(47 - x if mirror else x, y, col)
        for y, x0, x1, col in ((21, 15, 20, C6), (22, 13, 20, C6), (23, 11, 20, C7),
                               (24, 12, 20, C7), (25, 16, 21, C7), (26, 20, 22, C7)):
            for x in range(x0, x1 + 1):
                p(x, y, col)
        for x, y in ((15, 21), (17, 21), (19, 21), (14, 22), (18, 22), (12, 23), (16, 23)):
            p(x, y, C5)
        for x, y in ((17, 24), (19, 24), (15, 25), (20, 25), (19, 23), (21, 26), (20, 26)):
            p(x, y, C9)
        p(13, 23, C6)
        p(19, 25, C6)
        p(21, 25, C9)
        p(12, 24, C6)

    # ---- sleeves, cuffs, hands ----
    _sleeve_front_back(c, 23 + larm, False)
    _sleeve_front_back(c, 23 + rarm, True)

    # ---- gold chain (small V, amber glint) ----
    for x, y in ((21, 24), (22, 25), (23, 26), (24, 27), (25, 26), (26, 25), (27, 24)):
        c.set(x, y, A5)
    c.set(23, 25, A4)
    c.set(25, 25, A4)
    c.set(24, 27, A2)
    c.set(24, 28, A4)

    # ---- neck ----
    c.rect(21, 21, 6, 3, S7)
    c.hline(21, 27, 21, S9)
    c.vline(21, 22, 23, S9)
    c.vline(27, 22, 23, S9)
    c.vline(22, 22, 23, S5)

    # ---- hair sides + ears ----
    for mirror in (False, True):
        def p(x, y, col):
            c.set(47 - x if mirror else x, y, col)
        for y in (11, 12, 13):
            p(16, y, H9)
        p(16, 12, H7)
    for x0 in (14, 32):
        c.rect(x0, 13, 2, 4, S7)
        c.set(x0, 13, S5)
        c.set(x0 + 1, 14, S9)
        c.set(x0 + 1, 15, S9)
        c.set(x0, 16, S9)

    # ---- face: deep brown skin, compact highlights ----
    c.ellipse(24, 15, 8, 6, S7)
    c.rect(17, 11, 14, 9, S7)
    c.rect(16, 13, 16, 6, S7)
    c.hline(19, 28, 20, S7)
    # light: forehead strip, left cheek and jaw
    c.hline(20, 25, 11, S5)
    c.set(18, 14, S5)
    c.set(18, 15, S5)
    c.set(19, 15, S5)
    c.set(18, 16, S5)
    c.set(18, 17, S5)
    # shadow: right side and under the cheek
    c.vline(30, 13, 18, S9)
    c.vline(31, 14, 16, S9)
    c.set(29, 18, S9)
    c.set(29, 19, S9)
    c.set(17, 18, S9)
    c.set(17, 19, S9)
    # brows
    c.hline(19, 22, 11, H9)
    c.hline(26, 29, 11, H9)

    # ---- gold glasses: thin frame, dark lens, one amber glint each ----
    for x0 in (17, 25):
        c.hline(x0, x0 + 5, 12, A5)
        c.hline(x0 + 1, x0 + 4, 15, A6)
        c.vline(x0, 13, 14, A6)
        c.vline(x0 + 5, 13, 14, A6)
        c.set(x0, 12, A4)
        c.set(x0 + 5, 12, A4)
        for y in (13, 14):
            for x in range(x0 + 1, x0 + 5):
                c.set(x, y, S9)
        c.set(x0 + 2, 13, H9)
        c.set(x0 + 3, 13, H9)
        c.set(x0 + 3, 14, H7)
        c.set(x0 + 1, 13, A2)
        c.set(x0 + 1, 14, S7)
    c.hline(22, 24, 13, A5)
    c.set(23, 13, A4)
    c.hline(15, 16, 13, A6)
    c.hline(31, 32, 13, A6)

    # ---- nose ----
    c.set(24, 14, S3)
    c.set(24, 15, S5)
    c.set(23, 16, S5)
    c.set(24, 16, S3)
    c.set(25, 16, S5)
    c.set(22, 16, S9)
    c.set(26, 16, S9)

    # ---- moustache, mouth, boxed beard ----
    c.hline(21, 27, 17, H9)
    c.set(20, 17, S9)
    c.set(28, 17, S9)
    c.set(22, 18, S9)
    c.hline(23, 25, 18, H9)
    c.set(26, 18, S9)
    c.hline(23, 25, 19, S5)
    c.set(24, 19, S3)
    for x in (19, 20, 21, 27, 28, 29):
        c.set(x, 19, H9)
    for x in range(19, 30):
        c.set(x, 20, H9)
    c.set(18, 20, S9)
    c.set(30, 20, S9)
    c.set(21, 20, H7)
    c.set(26, 20, H7)
    c.set(24, 20, H7)

    # ---- cap: clean dome, visor, white crescent mark ----
    for y, (a, b) in ((1, (21, 27)), (2, (19, 29)), (3, (18, 30)), (4, (17, 31)),
                      (5, (16, 32)), (6, (16, 32)), (7, (15, 33)), (8, (15, 33))):
        c.hline(a, b, y, C9)
    for x, y, col in ((21, 1, C8), (20, 2, C8), (21, 2, C8), (19, 3, C8), (20, 3, C8),
                      (18, 4, C8), (19, 4, C8), (18, 5, C8), (17, 6, C8)):
        c.set(x, y, col)
    for x, y in ((24, 2), (24, 3), (20, 5), (21, 5), (27, 4), (28, 5), (25, 6)):
        c.set(x, y, INK1)
    # white mark on the crown: small crescent, original shape
    for x, y, col in ((21, 5, C3), (22, 4, C3), (23, 4, C3), (24, 4, C5), (25, 4, C3),
                      (26, 5, C3), (27, 6, C3), (21, 6, C5)):
        c.set(x, y, col)
    # visor
    c.hline(12, 36, 9, C9)
    c.hline(12, 22, 9, C8)
    c.set(12, 9, C7)
    c.set(13, 9, C7)
    c.hline(13, 35, 10, INK1)
    c.hline(15, 33, 10, INK2)
    c.set(23, 9, C8)
    c.set(24, 9, C8)
    c.set(25, 9, C9)

    # ---- otherworldly touches: rim light, tiny motes, one spark ----
    _cap_rim(c)
    c.set(12, 9, A5)
    c.set(36, 9, V4)
    c.set(12, 22, A5)
    c.set(6, 23, A4)
    c.set(5, 24, A5)
    c.set(5, 25, A4)
    c.set(35, 22, V3)
    c.set(41, 23, V4)
    c.set(42, 24, V3)
    _spark(c, 39, 19)
    c.set(8, 20, T2)
    c.set(7, 21, T4)

    return c


# ---------------------------------------------------------------------------
# Back view (walking away)
# ---------------------------------------------------------------------------

def isaac_back(step):
    c = Canvas(48, 48)
    larm = -1 if step == 1 else 0
    rarm = -1 if step == -1 else 0
    _legs_front_back(c, step, back=True)

    # jacket back
    c.rect(10, 23, 28, 13, INK2)
    c.hline(12, 35, 22, INK2)
    c.hline(12, 15, 22, C8)
    c.hline(32, 35, 22, C7)
    c.vline(10, 24, 27, C8)
    c.vline(10, 28, 35, C9)
    c.vline(37, 24, 35, INK1)
    c.hline(10, 37, 35, INK1)
    # yoke seam, center crease, two folds per side, side tabs
    c.hline(14, 33, 27, C8)
    c.vline(24, 28, 34, INK1)
    c.set(24, 29, C8)
    c.set(24, 32, C8)
    for x, y, col in ((16, 30, C8), (19, 33, C8), (31, 30, C8), (28, 33, C8)):
        c.set(x, y, col)
    c.rect(12, 32, 4, 2, C7)
    c.set(13, 32, C3)
    c.set(14, 33, C5)
    c.rect(32, 32, 4, 2, C7)
    c.set(34, 32, C3)
    c.set(33, 33, C5)

    # shearling collar (back band)
    for y, x0, x1, col in ((21, 14, 33, C6), (22, 12, 35, C6), (23, 11, 36, C7),
                           (24, 12, 35, C7), (25, 15, 32, C7)):
        for x in range(x0, x1 + 1):
            c.set(x, y, col)
    for x, y in ((15, 21), (19, 21), (23, 21), (27, 21), (31, 21), (13, 22), (17, 22), (21, 22),
                 (25, 22), (29, 22), (33, 22), (12, 23), (12, 24)):
        c.set(x, y, C5)
    for x, y in ((16, 24), (20, 24), (28, 24), (32, 24), (23, 25), (30, 25), (18, 24), (34, 23)):
        c.set(x, y, C9)

    # sleeves, cuffs, hands
    _sleeve_front_back(c, 23 + larm, False)
    _sleeve_front_back(c, 23 + rarm, True)

    # neck + back hair
    c.rect(20, 18, 8, 4, S7)
    c.hline(20, 27, 18, S9)
    c.vline(20, 19, 21, S9)
    c.vline(27, 19, 21, S9)
    c.hline(20, 27, 20, S9)
    for y, x0, x1 in ((9, 16, 31), (10, 15, 32), (11, 15, 32), (12, 15, 32), (13, 15, 32),
                      (14, 15, 32), (15, 16, 31), (16, 17, 30), (17, 19, 28)):
        c.hline(x0, x1, y, H9)
    for x, y in ((18, 11), (22, 12), (27, 10), (30, 12), (20, 14), (25, 14), (29, 15),
                 (23, 15), (17, 13), (31, 11), (21, 16), (26, 16), (24, 13), (19, 16)):
        c.set(x, y, H7)
    # ears
    for x0 in (13, 33):
        c.rect(x0, 13, 2, 4, S7)
        c.set(x0, 13, S5)
        c.set(x0 + 1, 14, S9)
        c.set(x0 + 1, 15, S9)
        c.set(x0, 16, S9)

    # cap back: dome, strap opening with a sliver of hair, visor tips
    for y, (a, b) in ((1, (21, 27)), (2, (19, 29)), (3, (18, 30)), (4, (17, 31)),
                      (5, (16, 32)), (6, (16, 32)), (7, (15, 33)), (8, (15, 33))):
        c.hline(a, b, y, C9)
    for x, y, col in ((21, 1, C8), (20, 2, C8), (21, 2, C8), (19, 3, C8), (20, 3, C8),
                      (18, 4, C8), (19, 4, C8), (18, 5, C8), (17, 6, C8)):
        c.set(x, y, col)
    for x, y in ((24, 2), (24, 3), (20, 5), (27, 4), (28, 5), (25, 6)):
        c.set(x, y, INK1)
    c.rect(22, 7, 4, 2, INK1)
    c.set(22, 8, C8)
    c.set(25, 8, C8)
    c.set(23, 8, C3)
    c.set(24, 8, C5)
    c.hline(12, 15, 8, C9)
    c.hline(32, 35, 8, C9)
    c.set(12, 9, C8)
    c.set(13, 9, C8)
    c.set(34, 9, INK1)
    c.set(35, 9, INK1)

    # otherworldly touches
    _cap_rim(c)
    c.set(12, 9, A5)
    c.set(35, 9, V4)
    c.set(12, 22, A5)
    c.set(6, 23, A4)
    c.set(5, 24, A5)
    c.set(5, 25, A4)
    c.set(35, 22, V3)
    c.set(41, 23, V4)
    c.set(42, 24, V3)
    _spark(c, 39, 19)
    c.set(8, 20, T2)
    c.set(7, 21, T4)

    return c


# ---------------------------------------------------------------------------
# Left profile (right = horizontal flip)
# ---------------------------------------------------------------------------

def isaac_left(step):
    c = Canvas(48, 48)
    front_dy = -2 if step == 1 else 0
    back_dy = -2 if step == -1 else 0
    arm_dy = -1 if step == 1 else 0

    # sneakers
    sy = 44 + back_dy
    c.hline(24, 29, sy, C7)
    c.rect(23, sy + 1, 8, 2, INK2)
    c.set(24, sy + 1, C8)
    c.set(29, sy + 2, C5)
    c.hline(23, 30, sy + 2, C3)
    sy = 44 + front_dy
    c.hline(14, 21, sy, C7)
    c.rect(12, sy + 1, 11, 2, INK2)
    c.hline(12, 15, sy + 1, C8)
    c.set(21, sy + 1, T5)
    c.hline(11, 22, sy + 2, C3)
    c.set(11, sy + 1, C5)

    # legs
    y1 = 42 + back_dy
    c.rect(24, 38, 7, y1 - 38 + 1, C6)
    c.vline(30, 38, y1, C7)
    c.vline(29, 39, y1 - 1, C7)
    c.hline(24, 30, y1, C7)
    y1 = 42 + front_dy
    c.rect(16, 38, 8, y1 - 38 + 1, C6)
    c.vline(16, 38, y1 - 1, C5)
    c.vline(17, 38, y1 - 2, C5)
    c.vline(23, 38, y1, C7)
    c.vline(22, 40, y1, C7)
    c.set(19, 40, C3)
    c.set(20, 41, T7)
    c.hline(16, 23, y1, C7)
    # pelvis
    c.rect(16, 36, 16, 2, C6)
    c.hline(17, 23, 36, C5)
    c.hline(16, 31, 37, C7)
    c.vline(24, 36, 37, C7)
    c.set(28, 37, C8)

    # ---- torso: plaid front strip, black jacket back ----
    for y in range(22, 35):
        for x in range(18, 23):
            c.set(x, y, _plaid(x, y))
    c.vline(22, 23, 34, C8)
    c.vline(23, 23, 34, INK1)

    for y in range(22, 36):
        for x in range(24, 35):
            c.set(x, y, INK2)
    c.hline(24, 33, 22, C8)
    c.hline(25, 32, 23, INK1)
    c.vline(34, 24, 27, C8)
    c.vline(35, 28, 35, C9)
    c.vline(35, 24, 27, C8)
    c.hline(24, 35, 35, INK1)
    c.set(30, 26, C9)
    c.set(32, 31, C9)
    c.set(27, 33, C9)
    # pocket flap + snap
    c.hline(27, 33, 29, C8)
    c.hline(28, 32, 30, INK1)
    c.set(30, 29, C3)
    c.set(31, 29, C5)

    # shearling collar
    for y, x0, x1, col in ((21, 20, 32, C6), (22, 18, 34, C6), (23, 18, 35, C7),
                           (24, 19, 34, C7), (25, 21, 31, C7), (26, 20, 23, C7)):
        for x in range(x0, x1 + 1):
            c.set(x, y, col)
    for x, y in ((20, 21), (23, 21), (26, 21), (29, 21), (32, 21), (19, 22), (22, 22), (25, 22),
                 (28, 22), (31, 22), (34, 22), (18, 23)):
        c.set(x, y, C5)
    for x, y in ((22, 24), (25, 24), (28, 24), (31, 24), (33, 25), (26, 25), (29, 25), (21, 25)):
        c.set(x, y, C9)
    c.set(32, 23, C6)
    c.set(19, 24, C9)

    # near sleeve, clean black with lit shoulder cap + shearling cuff
    top = 23 + arm_dy
    for x in range(22, 29):
        c.set(x, top, INK2)
    for y in range(top + 1, top + 11):
        for x in range(21, 29):
            c.set(x, y, INK2)
    for x in range(22, 29):
        c.set(x, top, C8 if x < 28 else C7)
    c.set(21, top + 1, C8)
    c.set(22, top + 1, C7)
    c.set(21, top + 2, C7)
    c.set(28, top + 4, INK1)
    c.set(28, top + 7, INK1)
    c.set(25, top + 6, INK1)
    c.set(24, top + 7, C9)
    for x in range(21, 29):
        c.set(x, top + 10, C7)
        c.set(x, top + 11, C7)
    for x, y, col in ((21, top + 10, C5), (23, top + 10, C6), (26, top + 11, C5), (22, top + 11, C9),
                      (25, top + 10, C6), (27, top + 11, C6)):
        c.set(x, y, col)
    for y in range(top + 12, top + 16):
        for x in range(22, 27):
            c.set(x, y, S7)
    c.set(22, top + 12, S5)
    c.set(22, top + 13, S5)
    c.set(26, top + 12, S9)
    c.set(26, top + 13, S9)
    c.set(26, top + 14, S9)
    c.set(23, top + 15, S5)
    c.set(24, top + 15, S5)

    # gold chain at the front of the collar
    for x, y in ((18, 24), (19, 25), (20, 26)):
        c.set(x, y, A5)
    c.set(19, 24, A4)
    c.set(20, 27, A2)
    c.set(21, 26, A4)

    # ---- head profile (facing left) ----
    # back hair
    for y, x0, x1 in ((11, 27, 31), (12, 27, 32), (13, 27, 33), (14, 27, 33), (15, 28, 33),
                      (16, 28, 33), (17, 28, 32), (18, 27, 31), (19, 27, 29)):
        c.hline(x0, x1, y, H9)
    for x, y in ((30, 11), (32, 12), (31, 14), (33, 15), (30, 16), (32, 17), (29, 17), (29, 18)):
        c.set(x, y, H7)
    # ear
    c.rect(25, 13, 3, 4, S7)
    c.set(25, 13, S5)
    c.set(26, 14, S9)
    c.set(26, 15, S9)
    c.set(27, 16, S9)

    # face profile
    c.ellipse(22, 15, 7, 6, S7)
    c.rect(16, 11, 10, 9, S7)
    c.rect(15, 13, 12, 6, S7)
    c.hline(17, 26, 20, S7)
    # light on forehead, cheek, nose
    c.hline(18, 20, 11, S5)
    c.set(17, 12, S5)
    c.set(16, 13, S5)
    c.set(17, 15, S5)
    c.set(18, 15, S5)
    c.set(17, 16, S5)
    # back-of-jaw shadow
    c.vline(27, 13, 18, S9)
    c.set(26, 19, S9)
    c.set(25, 18, S9)
    c.set(16, 20, S9)
    # nose
    c.set(15, 14, S5)
    c.set(14, 15, S5)
    c.set(14, 16, S5)
    c.set(15, 15, S3)
    c.set(15, 16, S5)
    c.set(15, 17, S9)
    c.set(16, 17, S9)

    # brow
    c.hline(16, 20, 11, H9)

    # glasses: thin frame, lens, gold temple arm to the ear
    c.hline(15, 19, 12, A5)
    c.hline(15, 19, 15, A6)
    c.vline(15, 12, 15, A5)
    c.vline(19, 13, 14, A6)
    for y in (13, 14):
        for x in range(16, 19):
            c.set(x, y, S9)
    c.set(17, 13, H9)
    c.set(18, 13, H9)
    c.set(18, 14, H7)
    c.set(16, 14, S7)
    c.set(16, 13, A2)
    c.hline(20, 25, 13, A6)
    c.set(20, 13, A5)
    c.set(21, 13, A5)

    # moustache, lips, boxed beard
    c.hline(16, 20, 17, H9)
    c.set(21, 17, S9)
    c.set(15, 18, H9)
    c.set(16, 18, H9)
    c.set(17, 18, S9)
    c.set(18, 18, S9)
    c.set(16, 19, S5)
    c.set(17, 19, S5)
    for x in range(18, 26):
        c.set(x, 19, H9)
    for x in range(17, 27):
        c.set(x, 20, H9)
    c.set(27, 20, S9)
    for x, y in ((20, 19), (23, 19), (25, 20), (21, 20), (18, 20)):
        c.set(x, y, H7)

    # ---- cap profile: dome, visor pointing left, white mark ----
    for y, (a, b) in ((1, (22, 28)), (2, (20, 30)), (3, (19, 31)), (4, (18, 32)),
                      (5, (17, 33)), (6, (17, 33)), (7, (16, 34)), (8, (16, 34))):
        c.hline(a, b, y, C9)
    for x, y, col in ((22, 1, C8), (21, 2, C8), (22, 2, C8), (20, 3, C8), (21, 3, C8),
                      (19, 4, C8), (20, 4, C8), (18, 5, C8), (18, 6, C8)):
        c.set(x, y, col)
    for x, y in ((25, 2), (25, 3), (21, 5), (28, 4), (29, 5), (26, 6)):
        c.set(x, y, INK1)
    # white mark on the crown side
    for x, y, col in ((22, 5, C3), (23, 4, C3), (24, 4, C3), (25, 4, C5), (26, 4, C3),
                      (27, 5, C3), (28, 6, C3), (22, 6, C5)):
        c.set(x, y, col)
    # visor to the left
    c.hline(10, 17, 8, C9)
    c.hline(9, 17, 9, C8)
    c.hline(9, 13, 9, C7)
    c.hline(10, 17, 10, INK1)
    c.hline(11, 16, 10, INK2)
    c.set(8, 9, C8)
    c.set(18, 9, C8)
    c.set(24, 9, C8)
    c.set(28, 9, C7)

    # ---- otherworldly touches ----
    _cap_rim(c, 2, 7, 15, 35)
    c.set(9, 9, A5)
    c.set(8, 9, A4)
    c.set(10, 8, A4)
    c.set(18, 23, A4)
    c.set(17, 24, A5)
    c.set(35, 23, V3)
    c.set(35, 26, V4)
    _spark(c, 37, 19)
    c.set(11, 19, T2)

    return c


def build_isaac_sheet():
    sheet = Canvas(48 * 4, 48 * 4)
    for row, (facing, _r) in enumerate(ISAAC_ROWS):
        for col, step in enumerate(ISAAC_COLS):
            fr = isaac_frame(facing, step)
            sheet.blit(fr, col * 48, row * 48)
    return sheet


def isaac_idle():
    idle = Canvas(48, 48)
    sheet = build_isaac_sheet()
    for y in range(48):
        for x in range(48):
            idle.px[y][x] = sheet.px[y][x]
    return idle


def sheet_preview(sheet):
    out = Canvas(192 * 3 + 16, 192 * 3 + 16)
    out.rect(0, 0, out.w, out.h, C9)
    out.blit(sheet.scaled(3), 8, 8)
    return out


def lineup_preview(gracie_sheet):
    """Isaac (down idle) next to Gracie on a dark floor strip, at 5x zoom."""
    g = Canvas(48, 48)
    for y in range(48):
        for x in range(48):
            g.px[y][x] = gracie_sheet.px[y][x]
    strip = Canvas(96 + 32, 48 + 24)
    strip.rect(0, 0, strip.w, strip.h, C9)
    for x in range(0, strip.w, 16):
        strip.vline(x, 0, strip.h - 1, C8)
    for y in range(0, strip.h, 16):
        strip.hline(0, strip.w - 1, y, C8)
    strip.blit(isaac_idle(), 12, 14)
    strip.blit(g, 68, 14)
    out = strip.scaled(5)
    return out


def build_and_write():
    sheet = build_isaac_sheet()
    idle = isaac_idle()
    base.write_png(os.path.join(base.OUT, "isaac_sheet.png"), sheet)
    base.write_png(os.path.join(base.OUT, "isaac_idle.png"), idle)
    base.write_png(os.path.join(base.PREV, "isaac-sheet-v1.png"), sheet_preview(sheet))
    base.write_png(os.path.join(base.PREV, "isaac-lineup-v1.png"), lineup_preview(base.build_gracie_sheet()))
    used = set()
    for cv in (sheet, idle):
        for row in cv.px:
            for col in row:
                if col is not None:
                    used.add(col)
    bad = used - base.PAL_SET
    assert not bad, sorted(bad)
    return sheet, idle, used


def main():
    os.makedirs(base.OUT, exist_ok=True)
    os.makedirs(base.PREV, exist_ok=True)
    sheet, idle, used = build_and_write()
    print("isaac: sheet", sheet.w, "x", sheet.h, "idle", idle.w, "x", idle.h, "colors:", len(used))


if __name__ == "__main__":
    main()
