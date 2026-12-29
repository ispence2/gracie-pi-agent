#!/usr/bin/env python3
"""Build the full Loft world kit: themed room cards, all catalog/starter/crafted item sprites,
Isaac's sprite sheet, and preview sheets. Run after scripts/build_loft_sprites.py.

Outputs:
  static/sprites/room_<room>.png   five themed room cards on the 32 px tile grid
  static/sprites/<item>.png        every item sprite (32x32; six wide ones are 64x32 or 64x64)
  static/sprites/isaac_sheet.png   Isaac in 4 directions x 4 walk frames, 48x48 frames (192x192)
  static/sprites/isaac_idle.png    Isaac first frame, 48x48
  docs/art/mockups/item-sprites-v2.png, loft-floorplan-v2.png, isaac-sheet-v1.png, isaac-lineup-v1.png
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_loft_sprites as base  # noqa: E402
from loft_rooms import ROOM_BUILDERS  # noqa: E402
from loft_items_base import ITEMS_A  # noqa: E402
from loft_items_b import ITEMS_B  # noqa: E402
from loft_items_c import ITEMS_C  # noqa: E402
from loft_items_d import ITEMS_D  # noqa: E402
import loft_isaac  # noqa: E402

ROOM_SIZES = {
    "room_desk": (352, 224), "room_cafecito": (352, 224), "room_synth": (352, 224),
    "room_couch": (640, 224), "room_balcony": (256, 160),
}


def add_outline(cv, col="#0a0a0f"):
    pts = []
    for y in range(cv.h):
        for x in range(cv.w):
            if cv.px[y][x] is None:
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    xx, yy = x + dx, y + dy
                    if 0 <= xx < cv.w and 0 <= yy < cv.h and cv.px[yy][xx] is not None:
                        pts.append((x, y))
                        break
    for x, y in pts:
        cv.set(x, y, col)


def build_items():
    out = {}
    for key, fn in base.ITEM_BUILDERS:
        out[key] = fn()
    for group in (ITEMS_A, ITEMS_B, ITEMS_C, ITEMS_D):
        for key, fn in group.items():
            cv = fn()
            add_outline(cv)
            out[key] = cv
    return out


def item_preview(items):
    small = [v for k, v in sorted(items.items()) if v.w == 32 and v.h == 32]
    cols = 8
    cell = 100
    rows = (len(small) + cols - 1) // cols
    sheet = base.Canvas(cols * cell, rows * cell)
    sheet.rect(0, 0, sheet.w, sheet.h, base.C9)
    for i, cv in enumerate(small):
        gx = (i % cols) * cell
        gy = (i // cols) * cell
        sheet.rect(gx + 3, gy + 3, cell - 6, cell - 6, base.INK2)
        sheet.hline(gx + 3, gx + cell - 4, gy + 3, base.C8)
        sheet.hline(gx + 3, gx + cell - 4, gy + cell - 4, base.C8)
        sheet.blit(cv.scaled(3), gx + (cell - 96) // 2, gy + (cell - 96) // 2)
    return sheet


def floorplan_preview(rooms, items):
    # Mirrors ROOM_GRID in world_sim.py.
    W, H, T = 1152, 608, 32
    pf = base.Canvas(W, H)
    pf.rect(0, 0, W, H, base.INK0)
    for y in range(0, H, T):
        for x in range(0, W, T):
            pf.set(x, y, base.C9)
    rects = {"balcony": (16, 1), "desk": (1, 2), "cafecito": (24, 2), "synth": (1, 10), "couch": (14, 10)}
    for rk, (tx, ty) in rects.items():
        pf.blit(rooms["room_" + rk], tx * T, ty * T)
    # starter placement preview (same cells as STARTER_GRID_PREF)
    starters = [("desk_terminal", 2, 5), ("espresso_machine", 25, 5), ("turntable", 2, 13),
                ("casio_sa2", 4, 13), ("contact_mic", 6, 13), ("lounge_couch", 15, 13),
                ("loft_bed", 17, 14), ("crt_tv", 20, 13), ("neon_lamp", 22, 13)]
    for key, gx, gy in starters:
        spr = items[key]
        pf.blit(spr, gx * T, gy * T)
    return pf


def main():
    os.makedirs(base.OUT, exist_ok=True)
    os.makedirs(base.PREV, exist_ok=True)
    rooms = {}
    for key, fn in ROOM_BUILDERS.items():
        cv = fn()
        assert (cv.w, cv.h) == ROOM_SIZES[key], (key, cv.w, cv.h)
        base.write_png(os.path.join(base.OUT, key + ".png"), cv)
        rooms[key] = cv
    items = build_items()
    for key, cv in items.items():
        base.write_png(os.path.join(base.OUT, key + ".png"), cv)
    base.write_png(os.path.join(base.PREV, "item-sprites-v2.png"), item_preview(items))
    base.write_png(os.path.join(base.PREV, "loft-floorplan-v2.png"), floorplan_preview(rooms, items))
    isaac_sheet, isaac_idle, isaac_used = loft_isaac.build_and_write()
    used = set(isaac_used)
    for cv in list(rooms.values()) + list(items.values()):
        for row in cv.px:
            for col in row:
                if col is not None:
                    used.add(col)
    bad = used - base.PAL_SET
    assert not bad, sorted(bad)
    print("rooms:", len(rooms), "items:", len(items), "isaac:", (isaac_sheet.w, isaac_sheet.h), "colors:", len(used), "off-palette:", len(bad))


if __name__ == "__main__":
    main()
