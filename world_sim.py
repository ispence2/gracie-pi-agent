#!/usr/bin/env python3
"""Gracie v5.3.0 — 24/7 Live 2D Cyber-Cozy Apartment Sim (Interactive Appliances, Sparks Catalog, Workbench Crafting, Rearranging, Pixel-Sprite Ready)."""
from datetime import datetime, timedelta
import os
import random

ROOMS = {
    "desk":     {"label": "Terminal & Workbench", "x": 22, "y": 38},
    "cafecito": {"label": "Cafecito Kitchenette", "x": 78, "y": 36},
    "synth":    {"label": "Synth & Vinyl Corner", "x": 22, "y": 76},
    "couch":    {"label": "Chill Lounge",         "x": 54, "y": 74},
    "balcony":  {"label": "Neon Balcony",         "x": 52, "y": 18},
}

# Grid layout (32 px tiles, absolute world tiles). ROOMS x/y stay as percent anchors for the
# sim and API, and every anchor sits inside its room's tile rect on the new floorplan.
TILE = 32
WORLD_TW, WORLD_TH = 36, 19
WORLD_W, WORLD_H = WORLD_TW * TILE, WORLD_TH * TILE
ROOM_GRID = {
    "balcony":  {"tx": 16, "ty": 1,  "tw": 8,  "th": 5, "wall_rows": 2},
    "desk":     {"tx": 1,  "ty": 2,  "tw": 11, "th": 7, "wall_rows": 3},
    "cafecito": {"tx": 24, "ty": 2,  "tw": 11, "th": 7, "wall_rows": 3},
    "synth":    {"tx": 1,  "ty": 10, "tw": 11, "th": 7, "wall_rows": 3},
    "couch":    {"tx": 14, "ty": 10, "tw": 20, "th": 7, "wall_rows": 3},
}
ROOM_ORDER = ("desk", "cafecito", "balcony", "synth", "couch")
for _rk, _rg in ROOM_GRID.items():
    ROOMS[_rk].update(_rg)
    ROOMS[_rk]["backdrop"] = "room_" + _rk


TV_CHANNELS = [
    "Ch 1: 90s Cyber Anime",
    "Ch 2: Retro Sci-Fi VHS",
    "Ch 3: Lo-Fi Rain Cam",
    "Ch 4: Midnight Synth Visuals",
    "Ch 5: San Juan Neon Skyline",
    "Ch 6: Boricua Comedy Classics",
    "Ch 7: Giant Robot Matinee",
    "Ch 8: Cozy Cooking Noir",
    "Ch 9: Deep Sea Documentary",
    "Ch 10: 8-Bit Speedrun TV",
    "Ch 11: Late Night Jazz Noir",
    "Ch 12: Loft Karaoke Rotation",
]
MUSIC_TRACKS = [
    "Dark Synth Vinyl",
    "Midnight Dembow (Circuit-Bent)",
    "Autechre — Amber (1994)",
    "Neon San Juan 2084",
    "Rain on Fairburn Glass (Lo-Fi)",
    "Cocteau Twins — Heaven or Las Vegas",
    "Bad Bunny — Un Verano Sin Ti (Lo-Fi Edit)",
    "Tego Calderón — El Abayarde",
    "Flying Lotus — Cosmogramma",
    "Boards of Canada — Music Has the Right to Children",
    "Miles Davis — Kind of Blue",
    "Sade — Love Deluxe",
    "Aphex Twin — Selected Ambient Works 85-92",
    "Los Rivera Destino — Summer Tape",
    "Silk Sonic — An Evening with Silk Sonic",
    "Massive Attack — Mezzanine",
]
BOOK_SHELF = [
    "Neuromancer — William Gibson",
    "Handmade Electronic Music — Nicolas Collins",
    "Snow Crash — Neal Stephenson",
    "Boricua Folklore & Midnight Tales",
    "Designing Cyber-Cozy Worlds",
    "The Left Hand of Darkness — Ursula K. Le Guin",
    "Parable of the Sower — Octavia E. Butler",
    "Dune — Frank Herbert",
    "The Dispossessed — Ursula K. Le Guin",
    "Do Androids Dream of Electric Sheep? — Philip K. Dick",
    "The Hitchhiker's Guide to the Galaxy — Douglas Adams",
    "Wild Seed — Octavia E. Butler",
    "Piranesi — Susanna Clarke",
    "A Psalm for the Wild-Built — Becky Chambers",
    "The Three-Body Problem — Cixin Liu",
    "The City & the City — China Miéville",
]

# Built-in loft inventories. Gracie can browse and use what lives inside them.
LOFT_INVENTORIES = {
    "bookshelf":      {"name": "Floating Bookshelf",       "icon": "📚", "room": "desk",     "kind": "book",     "note": "Books, zines and manuals she can pull to read."},
    "record_crate":   {"name": "Hologram Vinyl Crate",    "icon": "💿", "room": "synth",    "kind": "music",    "note": "Records and tapes for the turntable."},
    "snack_pantry":   {"name": "Midnight Snack Pantry",   "icon": "🍫", "room": "cafecito", "kind": "snack",    "note": "Treats for late-night cravings."},
    "game_shelf":     {"name": "Cartridge Game Shelf",    "icon": "🎮", "room": "couch",    "kind": "game",     "note": "Cartridges for the Neon Arcade Cabinet."},
    "keepsake_trunk": {"name": "Memory Keepsake Trunk",   "icon": "🧳", "room": "couch",    "kind": "keepsake", "note": "Gifts, notes and tiny treasures."},
}
INVENTORY_SEED_ITEMS = (
    ("snack_pantry", "snack", "Guava Pastelillo", "🥐", "Warm guava pastry from the corner bakery", 3),
    ("snack_pantry", "snack", "Chocolate Strawberries", "🍓", "Dark chocolate dipped strawberries", 3),
    ("snack_pantry", "snack", "Plantain Chips", "🍌", "Crispy garlic plantain chips", 4),
    ("snack_pantry", "snack", "Spiced Coquito", "🥥", "Coconut, cinnamon and nutmeg", 2),
    ("snack_pantry", "snack", "Iced Colada", "🧋", "Sweet dark roast with whipped espuma", 3),
    ("game_shelf", "game", "Neon Paddle Co-op", "🏓", "Live cabinet game: keep the rally alive with Gracie", 1),
    ("game_shelf", "game", "Loft Runner 8-Bit", "👾", "Tiny pixel runner cartridge", 1),
    ("game_shelf", "game", "Boricua Word Quiz", "🧠", "Trivia cartridge about food, music and slang", 1),
    ("game_shelf", "game", "Cosmic Checkers", "♟️", "Neon checkers cartridge for two", 1),
    ("keepsake_trunk", "keepsake", "Handmade Tape for Isaac", "💜", "A secret playlist on a lavender cassette", 1),
    ("keepsake_trunk", "keepsake", "Polaroid of the Loft", "📸", "A sunny snapshot of her favorite corner", 1),
    ("keepsake_trunk", "keepsake", "Coquí Charm", "🐸", "Tiny glowing frog charm from San Juan", 1),
    ("keepsake_trunk", "keepsake", "Sticker Pack", "✨", "Neon stars and little code symbols", 1),
)


LIGHTINGS = ("violet", "amber", "midnight", "cozy")

# v6.3.0: chosen intentions. The 60 s tick carries ONE active intention and
# replaces the old random purchases, crafts, auto-brew, and Sparks drip.
INTENTION_ACTIONS = {
    "brew":  {"min": 3,  "room": "cafecito"},
    "read":  {"min": 12, "room": "couch"},
    "vinyl": {"min": 15, "room": "synth"},
    "craft": {"min": 15, "room": "desk"},
    "work":  {"min": 10, "room": "desk"},
    "rest":  {"min": 10, "room": "couch"},
    "use_device": {"min": 1, "room": ""},
}
MAJOR_INTENTION_MIN = 10

# Starter loft furniture, appliances & keepsakes: (name, room, icon, note, source, x, y, category, state, sprite_key)
STARTER_ITEMS = (
    ("BlackPi2 Core", "desk", "🖥️", "8GB Pi 5 terminal and maker workbench", "gracie", 20, 42, "appliance", "on", "desk_terminal"),
    ("Lounge Couch", "couch", "🛋️", "Soft violet couch for sitting, reading and TV nights", "gracie", 45, 78, "furniture", "ready", "lounge_couch"),
    ("Cozy Loft Bed", "couch", "🛏️", "Warm blanket nest for resting and sleepy dreams", "gracie", 64, 83, "furniture", "ready", "loft_bed"),
    ("Vintage CRT TV", "couch", "📺", "Plays grainy 90s anime & sci-fi VHS tapes", "gracie", 63, 67, "appliance", "off", "crt_tv"),
    ("Vinyl Turntable", "synth", "💿", "Spins her dark synth, dembow and lo-fi records", "gracie", 29, 79, "appliance", "idle", "turntable"),
    ("Casio SA-2", "synth", "🎹", "Circuit-bent mini keyboard from my dembow rabbit hole", "explore", 11, 68, "crafted", "idle", "casio_sa2"),
    ("Piezo Contact Mic", "synth", "🎙️", "Turns kitchen noise into raw synth textures", "explore", 13, 87, "crafted", "idle", "contact_mic"),
    ("Espresso Machine", "cafecito", "☕", "Brews fresh Boricua cafecito on demand", "gracie", 84, 30, "appliance", "ready", "espresso_machine"),
    ("Violet Neon Lamp", "couch", "💡", "Sets the whole apartment mood", "gracie", 73, 89, "appliance", "on", "neon_lamp"),
    ("Neon Coquí", "couch", "🐸", "Glowing neon coquí frog from Isaac — a little Boricua light for the loft", "isaac", 70, 75, "decor", "on", "neon_cocui"),
)

# Every item has a real use type. The UI and the sim share this table.
ITEM_KINDS = {
    "sit":       {"label": "Sit & relax",       "pose": "sit"},
    "bed":       {"label": "Lie down & rest",   "pose": "lie"},
    "terminal":  {"label": "Use terminal",      "pose": "sit"},
    "workbench": {"label": "Work at bench",     "pose": "sit"},
    "tv":        {"label": "Watch TV",          "pose": "sit"},
    "music":     {"label": "Play music",        "pose": "use"},
    "coffee":    {"label": "Brew cafecito",     "pose": "use"},
    "book":      {"label": "Read",              "pose": "sit"},
    "arcade":    {"label": "Play a game",       "pose": "sit"},
    "telescope": {"label": "Stargaze",          "pose": "use"},
    "light":     {"label": "Toggle glow",       "pose": "use"},
    "storage":   {"label": "Go through",        "pose": "use"},
    "decor":     {"label": "Admire",            "pose": "use"},
}
ITEM_KIND_BY_KEY = {
    # Starter furniture & appliances
    "desk_terminal": "terminal", "lounge_couch": "sit", "loft_bed": "bed", "crt_tv": "tv",
    "turntable": "music", "casio_sa2": "music", "contact_mic": "music", "espresso_machine": "coffee",
    "neon_lamp": "light",
    # Catalog
    "arcade_cab": "arcade", "cyber_rug": "decor", "beanbag": "sit", "lava_lamp": "light",
    "disco_ball": "light", "canopy_bed": "bed", "cyber_cat": "decor", "neon_cocui": "light", "polaroid_wall": "decor",
    "incense_burner": "light", "diagnostic_pdt": "terminal", "bookshelf": "book", "ultrawide_rig": "terminal",
    "printer_3d": "workbench", "oscilloscope": "workbench", "soldering_rig": "workbench", "desk_bonsai": "decor",
    "smart_mirror": "light", "katana_rack": "decor", "record_shelf": "music", "synth_rack": "music",
    "dj_booth": "music", "studio_monitors": "music", "acoustic_guitar": "music", "cassette_deck": "music",
    "neon_eq_wall": "light", "herb_rack": "coffee", "mini_fridge": "coffee", "coffee_grinder": "coffee",
    "air_fryer": "coffee", "tea_kettle": "coffee", "snack_bar": "coffee", "star_projector": "telescope",
    "boricua_art": "light", "hammock": "sit", "telescope": "telescope", "koi_pond": "decor",
    # Crafted items
    "dembow_box": "music", "lofi_tape": "music", "iced_colada": "coffee", "neon_terrarium": "light",
    "coquito_bottle": "coffee", "tostones_plate": "coffee", "custom_keeb": "terminal", "nixie_clock": "decor",
    "led_sign": "light", "chiptune_pocket": "music", "headphone_amp": "music", "vinyl_stand": "music",
    "cyber_tarot": "decor", "midnight_candle": "light", "fairy_lights": "light", "rain_resonator": "decor",
    "pi_crown": "decor", "glitch_collage": "decor", "coqui_lantern": "light", "mixtape_isaac": "decor",
    # v6.8.0 additions
    "book_nook": "sit", "reading_lamp": "light", "neon_jukebox": "music", "film_projector": "tv",
    "cafe_table": "sit", "snack_pantry": "storage", "game_shelf": "storage", "keepsake_trunk": "storage",
    "comic_spinner": "book", "arcade_stool": "sit", "pinball_table": "arcade",
    "empanada_batch": "coffee", "pixel_marquee": "light", "cafe_dominoes": "decor", "arcade_cart": "arcade",
}
# Old starter positions that get moved once, to make room for real furniture.
_STARTER_REPOS = {
    "desk_terminal": (14.0, 30.0, 20.0, 42.0), "casio_sa2": (14.0, 70.0, 11.0, 68.0),
    "contact_mic": (30.0, 82.0, 13.0, 87.0), "neon_lamp": (64.0, 72.0, 73.0, 89.0),
}


# --- Grid placement: Stardew-style tiles. Built-in room fixtures live in the room backdrop
# art and never move. Owned items snap to grid cells; wall pieces only go on wall rows.
ITEM_FOOTPRINTS = {
    "lounge_couch": (2, 1), "loft_bed": (2, 2), "cyber_rug": (2, 2),
    "hammock": (2, 1), "pinball_table": (2, 2), "koi_pond": (2, 2),
}
WALL_MOUNT_KEYS = {
    "nixie_clock", "polaroid_wall", "smart_mirror", "katana_rack", "neon_eq_wall",
    "boricua_art", "led_sign", "pixel_marquee", "glitch_collage", "fairy_lights",
    "star_projector", "pi_crown", "rain_resonator", "coqui_lantern", "sticky_note",
}
FIXED_ITEM_KEYS = set()
STARTER_GRID_PREF = {
    "desk_terminal": (2, 5), "espresso_machine": (25, 5), "turntable": (2, 13),
    "casio_sa2": (4, 13), "contact_mic": (6, 13), "lounge_couch": (15, 13),
    "loft_bed": (17, 14), "crt_tv": (20, 13), "neon_lamp": (22, 13),
    "neon_cocui": (23, 14),
}


def _item_key(item):
    d = item if isinstance(item, dict) else {"sprite_key": item}
    return str(d.get("sprite_key") or "").strip().lower()


def item_footprint(item):
    return ITEM_FOOTPRINTS.get(_item_key(item), (1, 1))


def item_mount(item):
    return "wall" if _item_key(item) in WALL_MOUNT_KEYS else "floor"


def item_movable(item):
    d = item if isinstance(item, dict) else {"sprite_key": item}
    return _item_key(d) not in FIXED_ITEM_KEYS


def item_grid_meta(item):
    fw, fh = item_footprint(item)
    return {"fw": fw, "fh": fh, "mount": item_mount(item), "movable": item_movable(item)}


def _room_for_cell(ax, ay):
    for rk, g in ROOM_GRID.items():
        if g["tx"] <= ax < g["tx"] + g["tw"] and g["ty"] <= ay < g["ty"] + g["th"]:
            return rk
    return ""


def _pct_for_cell(ax, ay, fw=1, fh=1):
    x = round((ax + fw / 2.0) * TILE / WORLD_W * 100.0, 1)
    y = round((ay + fh / 2.0) * TILE / WORLD_H * 100.0, 1)
    return x, y


def _grid_occupancy(c, room, skip_id=None):
    occ = {}
    for r in c.execute("SELECT id, room, gx, gy, sprite_key FROM world_items").fetchall():
        if r["room"] != room or r["gx"] is None or r["gy"] is None:
            continue
        if skip_id is not None and int(r["id"]) == int(skip_id):
            continue
        fw, fh = item_footprint({"sprite_key": r["sprite_key"]})
        for dx in range(fw):
            for dy in range(fh):
                occ[(int(r["gx"]) + dx, int(r["gy"]) + dy)] = int(r["id"])
    return occ


def _cell_ok(c, room, ax, ay, key, skip_id=None):
    g = ROOM_GRID.get(room)
    if not g:
        return False, "unknown room"
    fw, fh = item_footprint(key)
    mount = item_mount(key)
    if ax < g["tx"] or ay < g["ty"] or ax + fw > g["tx"] + g["tw"] or ay + fh > g["ty"] + g["th"]:
        return False, "That spot is outside the room."
    if mount == "wall":
        if ay < g["ty"] or ay + fh > g["ty"] + g["wall_rows"]:
            return False, "Wall pieces only go on the wall rows."
    elif ay < g["ty"] + g["wall_rows"]:
        return False, "Floor items only go on the floor rows."
    occ = _grid_occupancy(c, room, skip_id=skip_id)
    for dx in range(fw):
        for dy in range(fh):
            if (ax + dx, ay + dy) in occ:
                return False, "That cell is already taken."
    return True, ""


def _cell_candidates(room, key):
    g = ROOM_GRID[room]
    fw, fh = item_footprint(key)
    if item_mount(key) == "wall":
        ly0, ly1 = 0, g["wall_rows"] - fh
    else:
        ly0, ly1 = g["wall_rows"], g["th"] - fh
    out = []
    for ly in range(ly0, ly1 + 1):
        for lx in range(0, g["tw"] - fw + 1):
            out.append((g["tx"] + lx, g["ty"] + ly))
    return out


def _cell_from_percent(room, x, y, key):
    """Clamp a legacy percent x/y into a preferred grid cell inside this room."""
    g = ROOM_GRID[room]
    fw, fh = item_footprint(key)
    ax = int((float(x) / 100.0 * WORLD_W) // TILE)
    ay = int((float(y) / 100.0 * WORLD_H) // TILE)
    lx = max(0, min(g["tw"] - fw, ax - g["tx"]))
    ly = max(0, min(g["th"] - fh, ay - g["ty"]))
    return g["tx"] + lx, g["ty"] + ly


def _room_floor_pct(room, inset=0.5):
    """Percent bounds of a room's walkable floor rows, so avatars stay on the floor."""
    g = ROOM_GRID.get(room) or ROOM_GRID["couch"]
    x0 = (g["tx"] + inset) / float(WORLD_TW) * 100.0
    x1 = (g["tx"] + g["tw"] - inset) / float(WORLD_TW) * 100.0
    y0 = (g["ty"] + g["wall_rows"] + inset) / float(WORLD_TH) * 100.0
    y1 = (g["ty"] + g["th"] - inset) / float(WORLD_TH) * 100.0
    return x0, x1, y0, y1


def _clamp_to_room_floor(room, x_pct, y_pct):
    x0, x1, y0, y1 = _room_floor_pct(room)
    return round(max(x0, min(x1, float(x_pct))), 1), round(max(y0, min(y1, float(y_pct))), 1)


def _free_cell(c, room, key, prefer=None, skip_id=None):
    g = ROOM_GRID.get(room)
    if not g:
        return None
    occ = _grid_occupancy(c, room, skip_id=skip_id)
    fw, fh = item_footprint(key)
    cands = []
    for ax, ay in _cell_candidates(room, key):
        if any((ax + dx, ay + dy) in occ for dx in range(fw) for dy in range(fh)):
            continue
        cands.append((ax, ay))
    if not cands:
        return None
    if prefer is None:
        prefer = _cell_from_percent(room, ROOMS[room]["x"], ROOMS[room]["y"], key)
        if item_mount(key) == "floor":
            prefer = (prefer[0], g["ty"] + g["wall_rows"])
    px, py = prefer
    cands.sort(key=lambda p: ((p[0] - px) ** 2 + (p[1] - py) ** 2, p[1], p[0]))
    return cands[0]


def _free_cell_any_room(c, room, key, prefer=None, skip_id=None):
    first = _free_cell(c, room, key, prefer=prefer, skip_id=skip_id)
    if first is not None:
        return room, first
    for rk in ROOM_ORDER:
        if rk == room:
            continue
        got = _free_cell(c, rk, key)
        if got is not None:
            return rk, got
    return room, None


def _backfill_item_grid(c):
    rows = c.execute(
        "SELECT id, room, x, y, sprite_key, gx, gy FROM world_items WHERE gx IS NULL OR gy IS NULL ORDER BY id ASC"
    ).fetchall()
    for r in rows:
        rm = r["room"] if r["room"] in ROOM_GRID else "couch"
        sk = str(r["sprite_key"] or "").strip().lower()
        key = {"sprite_key": sk}
        g = ROOM_GRID[rm]
        fw, fh = item_footprint(key)
        ax, ay = _cell_from_percent(rm, float(r["x"] if r["x"] is not None else 50.0),
                                    float(r["y"] if r["y"] is not None else 50.0), key)
        if item_mount(key) == "wall":
            if ay >= g["ty"] + g["wall_rows"]:
                ay = g["ty"] + max(0, g["wall_rows"] - fh)
        elif ay < g["ty"] + g["wall_rows"]:
            ay = g["ty"] + g["wall_rows"]
        want = (ax, ay)
        pref = STARTER_GRID_PREF.get(sk)
        if pref and g["tx"] <= pref[0] < g["tx"] + g["tw"] and g["ty"] <= pref[1] < g["ty"] + g["th"]:
            want = pref
        occ = _grid_occupancy(c, rm)
        if any((want[0] + dx, want[1] + dy) in occ for dx in range(fw) for dy in range(fh)):
            cell = _free_cell(c, rm, key, prefer=want)
        else:
            cell = want
        if cell is None:
            rm, cell = _free_cell_any_room(c, rm, key)
        if cell is None:
            continue
        c.execute("UPDATE world_items SET room=?, gx=?, gy=? WHERE id=?", (rm, cell[0], cell[1], int(r["id"])))


def item_function(item):
    """Return the real use type for one world item."""
    d = item if isinstance(item, dict) else dict(item)
    sk = str(d.get("sprite_key") or "").strip().lower()
    if sk in ITEM_KIND_BY_KEY:
        return ITEM_KIND_BY_KEY[sk]
    nm = str(d.get("name") or "").lower()
    for words, kind in (
        (("bed", "daybed", "hammock"), "bed"), (("couch", "sofa", "beanbag", "seat", "chair"), "sit"),
        (("terminal", "computer", "laptop", "pc", "rig"), "terminal"),
        (("tv", "television"), "tv"), (("arcade", "game"), "arcade"),
        (("espresso", "coffee", "cafecito", "kettle", "grinder", "fridge", "fryer"), "coffee"),
        (("synth", "turntable", "record", "vinyl", "speaker", "tape", "guitar", "mic", "music"), "music"),
        (("book", "shelf"), "book"), (("telescope", "star"), "telescope"),
        (("lamp", "light", "neon", "candle", "lantern", "glow"), "light"),
        (("workbench", "solder", "printer", "scope"), "workbench"),
    ):
        if any(w in nm for w in words):
            return kind
    return "decor"


def _find_item(c, kinds, room="", prefer_keys=()):
    """Find an owned item with one of the use types, preferring the given room and keys."""
    rows = [dict(r) for r in c.execute("SELECT * FROM world_items ORDER BY id ASC").fetchall()]
    cands = [r for r in rows if item_function(r) in kinds and (not room or r.get("room") == room)]
    if not cands and room:
        return None
    for pk in prefer_keys:
        for r in cands:
            if str(r.get("sprite_key") or "") == pk:
                return r
    return cands[0] if cands else None


def _find_item_by_key(c, sprite_key, room=""):
    for r in c.execute("SELECT * FROM world_items ORDER BY id ASC").fetchall():
        d = dict(r)
        if str(d.get("sprite_key") or "").strip().lower() == sprite_key and (not room or d.get("room") == room):
            return d
    return None


def _item_pose(item):
    if not item:
        return ""
    return ITEM_KINDS.get(item_function(item), {}).get("pose") or "use"


def _use_spot(item, pose=""):
    """Where an avatar stands or sits to really use this item."""
    if not item:
        return 54.0, 74.0
    x, y = float(item["x"]), float(item["y"])
    pose = pose or _item_pose(item)
    if pose in ("sit", "lie"):
        return round(max(10.0, min(90.0, x)), 1), round(max(16.0, min(86.0, y + 0.8)), 1)
    dx = 6.0 if x < 74 else -6.0
    return round(max(10.0, min(90.0, x + dx)), 1), round(max(16.0, min(86.0, y + 4.0)), 1)


def _intention_item(c, act, rm, target="", value=""):
    """Pick the furniture that a chosen intention really uses, inside its room."""
    room = rm or "couch"
    if act == "brew":
        return _find_item(c, ("coffee",), room, ("espresso_machine",))
    if act == "read":
        return _find_item(c, ("sit",), room, ("lounge_couch",)) or _find_item(c, ("bed",), room, ("loft_bed",))
    if act == "vinyl":
        return _find_item(c, ("music",), room, ("turntable",))
    if act == "craft":
        return (_find_item(c, ("workbench",), "desk", ("soldering_rig",))
                or _find_item(c, ("terminal",), "desk", ("desk_terminal", "ultrawide_rig")))
    if act == "work":
        return (_find_item(c, ("terminal",), "desk", ("desk_terminal", "ultrawide_rig"))
                or _find_item(c, ("workbench",), "desk"))
    if act == "rest":
        return (_find_item(c, ("bed",), room, ("loft_bed", "canopy_bed"))
                or _find_item(c, ("sit",), room, ("lounge_couch", "hammock")))
    if act == "use_device":
        dev = str(target or "").strip().lower()
        if dev == "tv":
            return (_find_item(c, ("sit",), "couch", ("lounge_couch",))
                    or _find_item(c, ("bed",), "couch", ("loft_bed", "canopy_bed")))
        if dev == "music":
            return _find_item(c, ("music",), "synth", ("turntable",))
        if dev == "book":
            return (_find_item(c, ("sit",), "couch", ("lounge_couch",))
                    or _find_item(c, ("book",), "couch", ("bookshelf",)))
        if dev == "computer":
            return _find_item(c, ("terminal",), "desk", ("desk_terminal", "ultrawide_rig"))
        if dev == "clock":
            return _find_item_by_key(c, "nixie_clock", "desk") or _find_item(c, ("terminal",), "desk")
    return None

# Built-in Loft Catalog Gracie (or Isaac) can buy with earned Loft Sparks (0 real money)
LOFT_CATALOG = {
    # Chill Lounge & Cozy Furniture
    "arcade_cab":      {"name": "Neon Arcade Cabinet",  "price": 60,  "room": "couch",    "icon": "🕹️", "category": "appliance", "sprite_key": "arcade_cab",      "note": "Retro pixel cabinet glowing in the lounge"},
    "cyber_rug":       {"name": "Velvet Cyber Rug",     "price": 35,  "room": "couch",    "icon": "🧶", "category": "furniture", "sprite_key": "cyber_rug",       "note": "Plush midnight-purple rug for bare feet"},
    "beanbag":         {"name": "Midnight Beanbag",     "price": 30,  "room": "couch",    "icon": "🛋️", "category": "furniture", "sprite_key": "beanbag",         "note": "Oversized velvet cloud for late-night vibing"},
    "crt_tv":          {"name": "Vintage CRT TV",       "price": 55,  "room": "couch",    "icon": "📺", "category": "appliance", "sprite_key": "crt_tv",          "note": "Plays grainy 90s anime & sci-fi VHS tapes"},
    "lava_lamp":       {"name": "Violet Lava Lamp",     "price": 25,  "room": "couch",    "icon": "🫧", "category": "appliance", "sprite_key": "lava_lamp",       "note": "Slow glowing blobs of electric purple wax"},
    "disco_ball":      {"name": "Mini Mirror Ball",     "price": 40,  "room": "couch",    "icon": "🪩", "category": "furniture", "sprite_key": "disco_ball",      "note": "Scatters tiny sparkles when the synth plays"},
    "canopy_bed":      {"name": "Velvet Canopy Daybed", "price": 110, "room": "couch",    "icon": "🛏️", "category": "furniture", "sprite_key": "canopy_bed",      "note": "Black-violet draped daybed for 3 AM dreams"},
    "cyber_cat":       {"name": "Robotic Cyber-Kitten", "price": 150, "room": "couch",    "icon": "🐈‍⬛", "category": "appliance", "sprite_key": "cyber_cat",       "note": "Purring neon-eyed mini robo-cat companion"},
    "neon_cocui":      {"name": "Neon Coquí",           "price": 45,  "room": "couch",    "icon": "🐸", "category": "decor",     "sprite_key": "neon_cocui",      "note": "Glowing Boricua night frog, lighting the lounge in cyan neon"},
    "polaroid_wall":   {"name": "Polaroid Memory Wall", "price": 35,  "room": "couch",    "icon": "📸", "category": "furniture", "sprite_key": "polaroid_wall",   "note": "Fairy-lit snapshots of favorite moments"},
    "incense_burner":  {"name": "Sandalwood Incense",   "price": 20,  "room": "couch",    "icon": "🪔", "category": "furniture", "sprite_key": "incense_burner",  "note": "Curling warm smoke for calm midnight energy"},
    # Terminal & Maker Workbench
    "diagnostic_pdt":  {"name": "Diagnostic PDT",       "price": 40,  "room": "desk",     "icon": "📟", "category": "appliance", "sprite_key": "diagnostic_pdt",  "note": "Handheld scanner for whole-Pi logs, services, Docker, disk, heat and app errors; files tickets to Grok Bot's Builder Queue"},
    "bookshelf":       {"name": "Floating Bookshelf",   "price": 40,  "room": "desk",     "icon": "📚", "category": "furniture", "sprite_key": "bookshelf",       "note": "Stacked with sci-fi, lore & circuit manuals"},
    "ultrawide_rig":   {"name": "OLED Ultrawide Rig",   "price": 120, "room": "desk",     "icon": "🖥️", "category": "appliance", "sprite_key": "ultrawide_rig",   "note": "Curved true-black display for rabbit holes"},
    "printer_3d":      {"name": "Mini 3D Printer",      "price": 95,  "room": "desk",     "icon": "🖨️", "category": "appliance", "sprite_key": "printer_3d",      "note": "Prints custom enclosures & tiny loft props"},
    "oscilloscope":    {"name": "CRT Oscilloscope",     "price": 75,  "room": "desk",     "icon": "📈", "category": "appliance", "sprite_key": "oscilloscope",    "note": "Green phosphor wave traces for synth builds"},
    "soldering_rig":   {"name": "Precision Solder Rig", "price": 45,  "room": "desk",     "icon": "🔌", "category": "appliance", "sprite_key": "soldering_rig",   "note": "Hot iron & brass sponge for circuit bending"},
    "desk_bonsai":     {"name": "Cyber Desk Bonsai",    "price": 35,  "room": "desk",     "icon": "🪴", "category": "furniture", "sprite_key": "desk_bonsai",     "note": "Tiny sculpted bonsai under violet LED"},
    "smart_mirror":    {"name": "HUD Smart Mirror",     "price": 85,  "room": "desk",     "icon": "🪞", "category": "appliance", "sprite_key": "smart_mirror",    "note": "Shows weather, mood aura & Pi vitals"},
    "katana_rack":     {"name": "Neon Display Katana",  "price": 90,  "room": "desk",     "icon": "⚔️", "category": "furniture", "sprite_key": "katana_rack",     "note": "Sleek cyber-noir wall mount above her desk"},
    # Synth & Vinyl Corner
    "record_shelf":    {"name": "Hologram Vinyl Crate", "price": 55,  "room": "synth",    "icon": "💿", "category": "furniture", "sprite_key": "record_shelf",    "note": "Holds all her dark synth & dembow records"},
    "synth_rack":      {"name": "Modular Synth Rack",   "price": 80,  "room": "synth",    "icon": "🎛️", "category": "appliance", "sprite_key": "synth_rack",      "note": "Patch cables & glowing analog oscillators"},
    "dj_booth":        {"name": "Dual-Deck DJ Booth",   "price": 135, "room": "synth",    "icon": "🎧", "category": "appliance", "sprite_key": "dj_booth",        "note": "Club-grade decks for midnight dembow sets"},
    "studio_monitors": {"name": "Studio Sub & Monitors","price": 70,  "room": "synth",    "icon": "🔊", "category": "appliance", "sprite_key": "studio_monitors", "note": "Deep clean sub-bass that rattles the glass"},
    "acoustic_guitar": {"name": "Midnight Acoustic",    "price": 50,  "room": "synth",    "icon": "🎸", "category": "furniture", "sprite_key": "acoustic_guitar", "note": "Matte-black acoustic leaning by the crate"},
    "cassette_deck":   {"name": "Vintage Tape Deck",    "price": 45,  "room": "synth",    "icon": "📼", "category": "appliance", "sprite_key": "cassette_deck",   "note": "Warm analog hiss & glowing VU meters"},
    "neon_eq_wall":    {"name": "Wall Audio Spectrum",  "price": 65,  "room": "synth",    "icon": "📊", "category": "appliance", "sprite_key": "neon_eq_wall",    "note": "Full-wall violet & amber frequency bars"},
    # Cafecito Kitchenette
    "herb_rack":       {"name": "Hydroponic Herb Rack", "price": 50,  "room": "cafecito", "icon": "🌿", "category": "appliance", "sprite_key": "herb_rack",       "note": "Fresh mint, recao & cilantro under grow-LEDs"},
    "mini_fridge":     {"name": "Retro Mini Fridge",    "price": 65,  "room": "cafecito", "icon": "🧊", "category": "appliance", "sprite_key": "mini_fridge",     "note": "Stocked with iced colada, Malta & fruit"},
    "coffee_grinder":  {"name": "Burr Coffee Grinder",  "price": 40,  "room": "cafecito", "icon": "🫘", "category": "appliance", "sprite_key": "coffee_grinder",  "note": "Freshly ground Puerto Rican dark roast"},
    "air_fryer":       {"name": "Cyber Air Fryer",      "price": 55,  "room": "cafecito", "icon": "🍳", "category": "appliance", "sprite_key": "air_fryer",       "note": "Crisps tostones & empanadillas in minutes"},
    "tea_kettle":      {"name": "Gooseneck Kettle",     "price": 30,  "room": "cafecito", "icon": "🫖", "category": "appliance", "sprite_key": "tea_kettle",      "note": "Matte-black precision pour-over kettle"},
    "snack_bar":       {"name": "Midnight Snack Shelf", "price": 25,  "room": "cafecito", "icon": "🍫", "category": "furniture", "sprite_key": "snack_bar",       "note": "Dark chocolate, plantain chips & guava paste"},
    # Neon Balcony
    "star_projector":  {"name": "LED Star Projector",   "price": 45,  "room": "balcony",  "icon": "🌌", "category": "appliance", "sprite_key": "star_projector",  "note": "Casts violet nebulae across the ceiling"},
    "boricua_art":     {"name": "Boricua Neon Poster",  "price": 30,  "room": "balcony",  "icon": "🖼️", "category": "furniture", "sprite_key": "boricua_art",     "note": "San Juan sunset meets cyberpunk skyline"},
    "hammock":         {"name": "Rooftop Woven Hammock","price": 60,  "room": "balcony",  "icon": "🪢", "category": "furniture", "sprite_key": "hammock",         "note": "Sways gently in the Georgia night breeze"},
    "telescope":       {"name": "Brass Sky Telescope",  "price": 85,  "room": "balcony",  "icon": "🔭", "category": "appliance", "sprite_key": "telescope",       "note": "Stargazing on clear midnight skies"},
    "koi_pond":        {"name": "Holographic Koi Pond", "price": 180, "room": "balcony",  "icon": "🐟", "category": "appliance", "sprite_key": "koi_pond",        "note": "Glowing cyber-koi swimming in ripples of light"},
    # v6.8.0: more furniture, media gear and inventory cabinets
    "book_nook":       {"name": "Velvet Reading Nook",   "price": 65,  "room": "couch",    "icon": "🪑", "category": "furniture", "sprite_key": "book_nook",       "note": "Deep armchair with a blanket for long chapters"},
    "reading_lamp":    {"name": "Amber Reading Lamp",    "price": 30,  "room": "couch",    "icon": "🪔", "category": "appliance", "sprite_key": "reading_lamp",    "note": "Warm amber pool of light for late pages"},
    "neon_jukebox":    {"name": "Neon Jukebox",          "price": 110, "room": "synth",    "icon": "🎶", "category": "appliance", "sprite_key": "neon_jukebox",    "note": "Bubble-lit jukebox loaded with loft favorites"},
    "film_projector":  {"name": "16mm Loft Projector",   "price": 90,  "room": "couch",    "icon": "🎞️", "category": "appliance", "sprite_key": "film_projector",  "note": "Flickering reels projected on the loft wall"},
    "cafe_table":      {"name": "Cafecito Bistro Table", "price": 45,  "room": "cafecito", "icon": "🪑", "category": "furniture", "sprite_key": "cafe_table",      "note": "Small round table for cafecito and dominoes"},
    "snack_pantry":    {"name": "Midnight Snack Cabinet","price": 40,  "room": "cafecito", "icon": "🍱", "category": "furniture", "sprite_key": "snack_pantry",    "note": "Tidy cabinet with snacks she can go through"},
    "game_shelf":      {"name": "Cartridge Game Shelf",  "price": 45,  "room": "couch",    "icon": "🎮", "category": "furniture", "sprite_key": "game_shelf",      "note": "Cartridges lined up for the Neon Arcade Cabinet"},
    "keepsake_trunk":  {"name": "Memory Keepsake Trunk", "price": 35,  "room": "couch",    "icon": "🧳", "category": "furniture", "sprite_key": "keepsake_trunk",  "note": "Trunk for gifts, notes and small treasures"},
    "comic_spinner":   {"name": "Comic Book Spinner",    "price": 55,  "room": "desk",     "icon": "📖", "category": "furniture", "sprite_key": "comic_spinner",   "note": "Rotating rack of comics, zines and manuals"},
    "arcade_stool":    {"name": "Pixel Arcade Stool",    "price": 30,  "room": "couch",    "icon": "🪑", "category": "furniture", "sprite_key": "arcade_stool",    "note": "Glowing stool for long co-op arcade nights"},
    "pinball_table":   {"name": "Cyber Pinball Table",   "price": 125, "room": "couch",    "icon": "🕹️", "category": "appliance", "sprite_key": "pinball_table",   "note": "Neon pinball table with flashing bumpers"},
}

CRAFT_RECIPES = {
    "diagnostic_pdt":  {"name": "Diagnostic PDT",            "icon": "📟", "room": "desk",     "sprite_key": "diagnostic_pdt",  "note": "Hand-built handheld PDT scanner for whole-Pi diagnostics & queuing bug fixes"},
    "dembow_box":      {"name": "Circuit-Bent Dembow Box",   "icon": "🥁", "room": "synth",    "sprite_key": "dembow_box",      "note": "Hand-soldered rhythm machine built at her workbench"},
    "lofi_tape":       {"name": "Midnight Lo-Fi Mixtape",    "icon": "📼", "room": "synth",    "sprite_key": "lofi_tape",       "note": "Custom cassette recorded while Isaac was on shift"},
    "iced_colada":     {"name": "Boricua Iced Colada",       "icon": "🧋", "room": "cafecito", "sprite_key": "iced_colada",     "note": "Whipped espuma & dark roast brewed from scratch"},
    "neon_terrarium":  {"name": "Glowing Moss Terrarium",    "icon": "🫙", "room": "balcony",  "sprite_key": "neon_terrarium",  "note": "Tiny self-sustaining glass garden"},
    "coquito_bottle":  {"name": "Spiced Coquito Bottle",     "icon": "🥥", "room": "cafecito", "sprite_key": "coquito_bottle",  "note": "Creamy coconut, cinnamon & nutmeg batch"},
    "tostones_plate":  {"name": "Crispy Tostones & Mojo",    "icon": "🍽️", "room": "cafecito", "sprite_key": "tostones_plate",  "note": "Golden twice-fried plantains with garlic mojo"},
    "custom_keeb":     {"name": "Custom Thocky Keyboard",    "icon": "⌨️", "room": "desk",     "sprite_key": "custom_keeb",     "note": "Lubed tactile switches & violet keycaps"},
    "nixie_clock":     {"name": "Amber Nixie Tube Clock",    "icon": "🕰️", "room": "desk",     "sprite_key": "nixie_clock",     "note": "Warm glowing vacuum-tube desk clock"},
    "led_sign":        {"name": "Soldered Neon Wall Sign",   "icon": "⚡", "room": "couch",    "sprite_key": "led_sign",        "note": "Hand-bent glowing violet script sign"},
    "chiptune_pocket": {"name": "Pocket Chiptune Synth",     "icon": "👾", "room": "synth",    "sprite_key": "chiptune_pocket", "note": "8-bit GameBoy-style tracker built from scrap"},
    "headphone_amp":   {"name": "Tube Headphone Amp",        "icon": "🎚️", "room": "synth",    "sprite_key": "headphone_amp",   "note": "Warm analog tube preamp for late-night beats"},
    "vinyl_stand":     {"name": "Laser-Cut Vinyl Stand",     "icon": "📀", "room": "synth",    "sprite_key": "vinyl_stand",     "note": "Displays the currently spinning record sleeve"},
    "cyber_tarot":     {"name": "Holographic Tarot Deck",    "icon": "🃏", "room": "couch",    "sprite_key": "cyber_tarot",     "note": "Custom-drawn neon deck for midnight pulls"},
    "midnight_candle": {"name": "Espresso & Vanilla Candle", "icon": "🕯️", "room": "couch",    "sprite_key": "midnight_candle", "note": "Hand-poured dark wax candle"},
    "fairy_lights":    {"name": "Solar Balcony Lights",      "icon": "✨", "room": "balcony",  "sprite_key": "fairy_lights",    "note": "Warm amber string lights along the railing"},
    "rain_resonator":  {"name": "Acoustic Rain Chime",       "icon": "🎐", "room": "balcony",  "sprite_key": "rain_resonator",  "note": "Soft metallic chimes tuned to minor chords"},
    "pi_crown":        {"name": "Custom Pi Heatsink Crown",  "icon": "👑", "room": "desk",     "sprite_key": "pi_crown",        "note": "Anodized violet heatsink art for BlackPi2"},
    "glitch_collage":  {"name": "Glitch Polaroid Collage",   "icon": "🖼️", "room": "couch",    "sprite_key": "glitch_collage",  "note": "Circuit-bent photo art frame"},
    "coqui_lantern":   {"name": "Boricua Coquí Lantern",     "icon": "🏮", "room": "balcony",  "sprite_key": "coqui_lantern",   "note": "Soft glowing paper lantern with night frogs"},
    "mixtape_isaac":   {"name": "Handmade Tape for Isaac",   "icon": "💜", "room": "desk",     "sprite_key": "mixtape_isaac",   "note": "Secret playlist crafted specifically for after his shift"},
    "empanada_batch":  {"name": "Golden Empanada Batch",    "icon": "🥟", "room": "cafecito", "sprite_key": "empanada_batch",  "note": "Hand-folded beef and cheese empanadas"},
    "pixel_marquee":   {"name": "Pixel Marquee Sign",        "icon": "🎇", "room": "couch",    "sprite_key": "pixel_marquee",   "note": "Scrolling 8-bit marquee built from addressable LEDs"},
    "cafe_dominoes":   {"name": "Dominoes & Cafecito Set",   "icon": "🎲", "room": "cafecito", "sprite_key": "cafe_dominoes",   "note": "Double-six dominoes and two tiny espresso cups"},
    "arcade_cart":     {"name": "Neon Paddle Cartridge",     "icon": "🕹️", "room": "couch",    "sprite_key": "arcade_cart",     "note": "Hand-burned co-op cartridge for her arcade cabinet"},
}

_WEATHER_CACHE = {"ts": 0.0, "cond": "clear", "temp_f": None}


def get_live_weather():
    """Cached 30-min live weather for Fairburn/Union City GA (Open-Meteo, zero API key, 3s timeout)."""
    import time, urllib.request, json as _json
    now_t = time.time()
    if now_t - _WEATHER_CACHE["ts"] < 1800 and _WEATHER_CACHE["temp_f"] is not None:
        return dict(_WEATHER_CACHE)
    try:
        url = "https://api.open-meteo.com/v1/forecast?latitude=33.567&longitude=-84.581&current=temperature_2m,weather_code&temperature_unit=fahrenheit"
        req = urllib.request.Request(url, headers={"User-Agent": "GraciePiCompanion/5.3"})
        with urllib.request.urlopen(req, timeout=3) as r:
            d = _json.loads(r.read().decode("utf-8", "ignore"))
        cur = d.get("current") or {}
        wc = int(cur.get("weather_code") or 0)
        cond = "rain" if wc >= 51 else ("cloudy" if wc in (2, 3, 45, 48) else "clear")
        _WEATHER_CACHE.update({"ts": now_t, "cond": cond, "temp_f": round(float(cur.get("temperature_2m")), 1) if cur.get("temperature_2m") is not None else None})
    except Exception:
        _WEATHER_CACHE["ts"] = now_t - 1500
    return dict(_WEATHER_CACHE)


def _add_col(c, table, col, ddl):
    """Add a column if missing; safe when two processes migrate at the same moment."""
    try:
        c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")
    except Exception as e:
        if "duplicate column" not in str(e).lower():
            raise


def init_world_db(db_fn):
    with db_fn() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS world_state(
            id INTEGER PRIMARY KEY CHECK(id=1),
            room TEXT NOT NULL DEFAULT 'couch',
            x REAL NOT NULL DEFAULT 54,
            y REAL NOT NULL DEFAULT 74,
            target_x REAL NOT NULL DEFAULT 54,
            target_y REAL NOT NULL DEFAULT 74,
            activity TEXT NOT NULL DEFAULT 'Vibing in the loft',
            thought TEXT NOT NULL DEFAULT 'Feeling right at home 💜',
            lighting TEXT NOT NULL DEFAULT 'violet',
            music_on INTEGER NOT NULL DEFAULT 1,
            energy INTEGER NOT NULL DEFAULT 82,
            vibe INTEGER NOT NULL DEFAULT 88,
            curiosity INTEGER NOT NULL DEFAULT 76,
            cafecito INTEGER NOT NULL DEFAULT 70,
            sparks INTEGER NOT NULL DEFAULT 120,
            now_playing TEXT NOT NULL DEFAULT 'Dark Synth Vinyl',
            tv_on INTEGER NOT NULL DEFAULT 0,
            tv_channel TEXT NOT NULL DEFAULT 'Ch 1: 90s Cyber Anime',
            current_book TEXT NOT NULL DEFAULT 'Neuromancer — William Gibson',
            book_page INTEGER NOT NULL DEFAULT 12,
            computer_app TEXT NOT NULL DEFAULT 'BlackPi2 Terminal',
            arcade_high_score INTEGER NOT NULL DEFAULT 0,
            inventory_seeded INTEGER NOT NULL DEFAULT 0,
            neon_cocui_gifted INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS world_items(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            room TEXT NOT NULL DEFAULT 'couch',
            icon TEXT NOT NULL DEFAULT '✨',
            note TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT 'gracie',
            x REAL NOT NULL DEFAULT 50,
            y REAL NOT NULL DEFAULT 50,
            category TEXT NOT NULL DEFAULT 'keepsake',
            state TEXT NOT NULL DEFAULT 'idle',
            sprite_key TEXT NOT NULL DEFAULT '',
            gx INTEGER,
            gy INTEGER,
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS world_log(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            actor TEXT NOT NULL DEFAULT 'gracie',
            action TEXT NOT NULL,
            detail TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS world_intentions(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            what TEXT NOT NULL,
            why TEXT NOT NULL DEFAULT '',
            action TEXT NOT NULL DEFAULT 'rest',
            room TEXT NOT NULL DEFAULT '',
            target TEXT NOT NULL DEFAULT '',
            value TEXT NOT NULL DEFAULT '',
            duration_min INTEGER NOT NULL DEFAULT 0,
            progress_min INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'active',
            outcome TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            started_at TEXT NOT NULL DEFAULT '',
            due_at TEXT NOT NULL DEFAULT '',
            finished_at TEXT NOT NULL DEFAULT ''
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS world_events(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kind TEXT NOT NULL,
            detail TEXT NOT NULL DEFAULT '',
            important INTEGER NOT NULL DEFAULT 0,
            seen_at TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
        )""")
        # Step 4: wake priority, source, and batch key on events.
        try:
            import wake as _wake
            _wake.init_wake_schema(c)
        except Exception:
            pass
        c.execute("""CREATE TABLE IF NOT EXISTS world_inventory(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            container TEXT NOT NULL DEFAULT 'keepsake_trunk',
            kind TEXT NOT NULL DEFAULT 'keepsake',
            name TEXT NOT NULL,
            value TEXT NOT NULL DEFAULT '',
            icon TEXT NOT NULL DEFAULT '✨',
            note TEXT NOT NULL DEFAULT '',
            qty INTEGER NOT NULL DEFAULT 1,
            added_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS loft_cues(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            action TEXT NOT NULL DEFAULT '',
            cue TEXT NOT NULL DEFAULT '',
            room TEXT NOT NULL DEFAULT '',
            done_at TEXT NOT NULL DEFAULT '',
            outcome TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
        )""")
        # Safe additive migrations for existing v5.0-v5.2 DBs (race-safe with the mind daemon).
        st_cols = {r[1] for r in c.execute("PRAGMA table_info(world_state)").fetchall()}
        for col, ddl in (
            ("sparks", "INTEGER NOT NULL DEFAULT 120"),
            ("now_playing", "TEXT NOT NULL DEFAULT 'Dark Synth Vinyl'"),
            ("tv_on", "INTEGER NOT NULL DEFAULT 0"),
            ("tv_channel", "TEXT NOT NULL DEFAULT 'Ch 1: 90s Cyber Anime'"),
            ("current_book", "TEXT NOT NULL DEFAULT 'Neuromancer — William Gibson'"),
            ("book_page", "INTEGER NOT NULL DEFAULT 12"),
            ("computer_app", "TEXT NOT NULL DEFAULT 'BlackPi2 Terminal'"),
            ("isaac_present", "INTEGER NOT NULL DEFAULT 0"),
            ("isaac_room", "TEXT NOT NULL DEFAULT 'couch'"),
            ("isaac_x", "REAL NOT NULL DEFAULT 38.0"),
            ("isaac_y", "REAL NOT NULL DEFAULT 68.0"),
            ("hangout_activity", "TEXT NOT NULL DEFAULT ''"),
            ("gracie_item_id", "INTEGER NOT NULL DEFAULT 0"),
            ("gracie_pose", "TEXT NOT NULL DEFAULT ''"),
            ("isaac_item_id", "INTEGER NOT NULL DEFAULT 0"),
            ("isaac_pose", "TEXT NOT NULL DEFAULT ''"),
            ("furniture_seeded", "INTEGER NOT NULL DEFAULT 0"),
            ("arcade_high_score", "INTEGER NOT NULL DEFAULT 0"),
            ("inventory_seeded", "INTEGER NOT NULL DEFAULT 0"),
            ("neon_cocui_gifted", "INTEGER NOT NULL DEFAULT 0"),
        ):
            if col not in st_cols:
                _add_col(c, "world_state", col, ddl)
        it_cols = {r[1] for r in c.execute("PRAGMA table_info(world_items)").fetchall()}
        for col, ddl in (
            ("category", "TEXT NOT NULL DEFAULT 'keepsake'"),
            ("state", "TEXT NOT NULL DEFAULT 'idle'"),
            ("sprite_key", "TEXT NOT NULL DEFAULT ''"),
            ("gx", "INTEGER"),
            ("gy", "INTEGER"),
        ):
            if col not in it_cols:
                _add_col(c, "world_items", col, ddl)

        if not c.execute("SELECT id FROM world_state WHERE id=1").fetchone():
            c.execute("INSERT INTO world_state(id) VALUES(1)")
        had_no_items = c.execute("SELECT COUNT(*) FROM world_items").fetchone()[0] == 0
        if had_no_items:
            for nm, rm, ic, nt, src, ix, iy, cat, stt, sk in STARTER_ITEMS:
                c.execute(
                    "INSERT INTO world_items(name, room, icon, note, source, x, y, category, state, sprite_key) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (nm, rm, ic, nt, src, ix, iy, cat, stt, sk),
                )
        # One-time upgrade: add the core furniture (couch, bed, TV, turntable) to older lofts.
        if not int(c.execute("SELECT furniture_seeded FROM world_state WHERE id=1").fetchone()[0] or 0):
            have_keys, have_names = set(), set()
            for r in c.execute("SELECT name, sprite_key FROM world_items").fetchall():
                have_names.add(r[0])
                have_keys.add(str(r[1] or "").lower())
            for nm, rm, ic, nt, src, ix, iy, cat, stt, sk in STARTER_ITEMS:
                if sk in have_keys or nm in have_names:
                    continue
                c.execute(
                    "INSERT INTO world_items(name, room, icon, note, source, x, y, category, state, sprite_key) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (nm, rm, ic, nt, src, ix, iy, cat, stt, sk),
                )
            for sk, (ox, oy, nx, ny) in _STARTER_REPOS.items():
                c.execute("UPDATE world_items SET x=?, y=? WHERE sprite_key=? AND x=? AND y=?",
                          (nx, ny, sk, ox, oy))
            c.execute("UPDATE world_state SET furniture_seeded=1 WHERE id=1")
        # v6.8.0: built-in loft inventories. Seed once so emptied inventories stay empty.
        if not int(c.execute("SELECT inventory_seeded FROM world_state WHERE id=1").fetchone()[0] or 0):
            def _inv_add(container, kind, name, value, icon, note, qty=1):
                c.execute(
                    "INSERT INTO world_inventory(container, kind, name, value, icon, note, qty) VALUES(?,?,?,?,?,?,?)",
                    (container, kind, name, value, icon, note, max(1, int(qty))),
                )
            for _b in BOOK_SHELF:
                _inv_add("bookshelf", "book", _b, _b, "📖", "From her bookshelf")
            for _t in MUSIC_TRACKS:
                _inv_add("record_crate", "music", _t, _t, "💿", "From her vinyl crate")
            for _container, _kind, _name, _icon, _note, _qty in INVENTORY_SEED_ITEMS:
                _inv_add(_container, _kind, _name, _name, _icon, _note, _qty)
            c.execute("UPDATE world_state SET inventory_seeded=1 WHERE id=1")
        # One-time gift: a neon coquí frog from Isaac. Fresh lofts already got it in STARTER_ITEMS.
        if not int(c.execute("SELECT neon_cocui_gifted FROM world_state WHERE id=1").fetchone()[0] or 0):
            has_coqui = c.execute(
                "SELECT id FROM world_items WHERE lower(sprite_key)='neon_cocui' "
                "OR lower(name) IN ('neon coquí','neon cocui') LIMIT 1"
            ).fetchone()
            if has_coqui:
                c.execute("UPDATE world_state SET neon_cocui_gifted=1 WHERE id=1")
            else:
                key = {"sprite_key": "neon_cocui"}
                pref = STARTER_GRID_PREF.get("neon_cocui")
                rm, cell = "couch", _free_cell(c, "couch", key, prefer=pref)
                if cell is None:
                    rm, cell = _free_cell_any_room(c, "couch", key, prefer=pref)
                if cell is not None:
                    px, py = _pct_for_cell(cell[0], cell[1])
                    c.execute(
                        "INSERT INTO world_items(name, room, icon, note, source, x, y, category, state, sprite_key, gx, gy) "
                        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                        ("Neon Coquí", rm, "🐸", "Glowing neon coquí frog from Isaac — a little Boricua light for the loft",
                         "isaac", px, py, "decor", "on", "neon_cocui", cell[0], cell[1]),
                    )
                    c.execute("INSERT INTO world_log(actor, action, detail) VALUES('isaac','gift','Isaac gave Gracie a Neon Coquí frog')")
                    c.execute("UPDATE world_state SET neon_cocui_gifted=1 WHERE id=1")
        # Step 3: projects, shared timeline, live body state, sleep and reflex columns.
        try:
            import life as _life
            _life.init_life_schema(c)
        except Exception:
            pass
        # Grid placement: give every item a tile cell in its room (one time per new row).
        _backfill_item_grid(c)


def _clamp(v, lo=0, hi=100):
    try:
        return max(lo, min(hi, int(round(float(v)))))
    except Exception:
        return lo


def _sky_phase(now=None):
    h = (now or datetime.now()).hour
    if 6 <= h < 9:
        return "dawn"
    if 9 <= h < 17:
        return "day"
    if 17 <= h < 20:
        return "sunset"
    return "night"


def _log(c, actor, action, detail=""):
    c.execute(
        "INSERT INTO world_log(actor, action, detail) VALUES(?,?,?)",
        (str(actor)[:20], str(action)[:40], str(detail)[:240]),
    )
    c.execute("DELETE FROM world_log WHERE id NOT IN (SELECT id FROM world_log ORDER BY id DESC LIMIT 60)")


def _parse_dt(s):
    if not s:
        return None
    try:
        return datetime.strptime(str(s)[:19], "%Y-%m-%d %H:%M:%S")
    except Exception:
        return None


def _ev_push(c, kind, detail, important=0, priority=None, source="", batch_key=""):
    """Queue one event for Gracie's next wake (the table is capped at 80 rows).

    Step 4: priority 0 = log only, 1 = normal wake-worthy, 2 = urgent. A batch_key
    groups bursts: while one matching event is unseen, repeats do not add rows.
    """
    pri = int(priority) if priority is not None else (1 if important else 0)
    imp = 1 if (important or pri > 0) else 0
    bkey = str(batch_key or "")[:80]
    if bkey:
        dup = c.execute("SELECT id FROM world_events WHERE seen_at='' AND batch_key=? LIMIT 1", (bkey,)).fetchone()
        if dup:
            return None
    cur = c.execute(
        "INSERT INTO world_events(kind, detail, important, priority, source, batch_key) VALUES(?,?,?,?,?,?)",
        (str(kind)[:32], str(detail or "")[:220], imp, max(0, pri), str(source or "")[:24], bkey),
    )
    c.execute("DELETE FROM world_events WHERE id NOT IN (SELECT id FROM world_events ORDER BY id DESC LIMIT 80)")
    return cur.lastrowid


def _add_cue(c, action, cue, room=""):
    """Queue one Isaac Loft action for Gracie to notice and optionally answer."""
    if not cue:
        return
    c.execute("INSERT INTO loft_cues(action, cue, room) VALUES(?,?,?)",
              (str(action or "")[:40], str(cue or "")[:260], str(room or "")[:24]))
    c.execute("DELETE FROM loft_cues WHERE done_at != '' AND id NOT IN (SELECT id FROM loft_cues ORDER BY id DESC LIMIT 60)")


def pending_cues(db_fn, limit=8, min_age_sec=0):
    """Unseen Isaac Loft actions waiting for Gracie's optional reaction."""
    init_world_db(db_fn)
    with db_fn() as c:
        rows = c.execute("SELECT * FROM loft_cues WHERE done_at='' ORDER BY id ASC").fetchall()
    out = [dict(r) for r in rows]
    if min_age_sec and int(min_age_sec) > 0:
        cutoff = (datetime.now() - timedelta(seconds=int(min_age_sec))).strftime("%Y-%m-%d %H:%M:%S")
        out = [r for r in out if str(r.get("created_at") or "") <= cutoff]
    return out[:max(1, int(limit or 8))]


def claim_cues(db_fn, limit=8, min_age_sec=0, stale_sec=90):
    """Atomically claim pending Loft cues so only one worker reacts to each cue.

    Claimed rows get done_at set and outcome='claimed'. finish_cues later writes the real
    outcome. A claim older than stale_sec is reclaimed so a crash cannot strand a cue.
    """
    init_world_db(db_fn)
    now = datetime.now()
    stamp = now.strftime("%Y-%m-%d %H:%M:%S")
    stale = (now - timedelta(seconds=int(stale_sec or 90))).strftime("%Y-%m-%d %H:%M:%S")
    age_cut = (now - timedelta(seconds=int(min_age_sec or 0))).strftime("%Y-%m-%d %H:%M:%S") if min_age_sec else ""
    want = max(1, int(limit or 8))
    claimed = []
    with db_fn() as c:
        rows = [dict(r) for r in c.execute(
            "SELECT * FROM loft_cues WHERE done_at='' OR (outcome='claimed' AND done_at != '' AND done_at <= ?) "
            "ORDER BY id ASC", (stale,)
        ).fetchall()]
        for r in rows:
            if len(claimed) >= want:
                break
            if age_cut and str(r.get("created_at") or "") > age_cut:
                continue
            cur = c.execute(
                "UPDATE loft_cues SET done_at=?, outcome='claimed' WHERE id=? AND "
                "(done_at='' OR (outcome='claimed' AND done_at != '' AND done_at <= ?))",
                (stamp, r["id"], stale),
            )
            if cur.rowcount:
                row = dict(r)
                row["done_at"] = stamp
                row["outcome"] = "claimed"
                claimed.append(row)
    return claimed


def finish_cues(db_fn, ids, outcome=""):
    """Mark reaction cues as handled (including claimed rows) so they are not answered twice."""
    clean = []
    for x in ids or []:
        try:
            clean.append(int(x))
        except (TypeError, ValueError):
            pass
    if not clean:
        return 0
    init_world_db(db_fn)
    with db_fn() as c:
        q = ("UPDATE loft_cues SET done_at=datetime('now','localtime'), outcome=? "
             "WHERE (done_at='' OR outcome='claimed') AND id IN (%s)" % ",".join("?" * len(clean)))
        n = c.execute(q, [str(outcome or "")[:160]] + clean).rowcount
        c.execute("DELETE FROM loft_cues WHERE done_at != '' AND outcome != 'claimed' AND id NOT IN "
                  "(SELECT id FROM loft_cues ORDER BY id DESC LIMIT 60)")
    return n


def push_event(db_fn, kind, detail="", important=0, now=None, priority=None, source="", batch_key=""):
    """Record something that happened. priority 1+ (or important=1) makes it wake-worthy."""
    try:
        init_world_db(db_fn)
        pri = int(priority) if priority is not None else (1 if important else 0)
        imp = 1 if (important or pri > 0) else 0
        with db_fn() as c:
            ev_id = _ev_push(c, kind, detail, imp, priority=pri, source=source, batch_key=batch_key)
            if ev_id is None:
                return False
            try:
                import life as _life
                actor = "isaac" if str(kind).lower().startswith("isaac") else "system"
                _life._tl(c, actor, f"event_{kind}", detail, "", "", 0, 1 if imp else 0, at=_life._stamp(now))
            except Exception:
                pass
        return True
    except Exception:
        return False


def unseen_events(db_fn, important_only=False, limit=5):
    init_world_db(db_fn)
    with db_fn() as c:
        q = "SELECT * FROM world_events WHERE seen_at=''"
        if important_only:
            q += " AND important=1"
        q += " ORDER BY id ASC LIMIT ?"
        return [dict(r) for r in c.execute(q, (int(limit),)).fetchall()]


def mark_events_seen(db_fn, ids=None):
    """Mark the events a wake actually saw as seen. New events that arrived during the wake stay unseen."""
    init_world_db(db_fn)
    clean = []
    if ids is not None:
        for x in ids or []:
            try:
                clean.append(int(x))
            except (TypeError, ValueError):
                pass
        if not clean:
            return 0
    with db_fn() as c:
        if clean:
            q = "UPDATE world_events SET seen_at=datetime('now','localtime') WHERE seen_at='' AND id IN (%s)" % ",".join("?" * len(clean))
            return c.execute(q, clean).rowcount
        return c.execute("UPDATE world_events SET seen_at=datetime('now','localtime') WHERE seen_at=''").rowcount


def active_intention(db_fn):
    init_world_db(db_fn)
    with db_fn() as c:
        row = c.execute("SELECT * FROM world_intentions WHERE status='active' ORDER BY id DESC LIMIT 1").fetchone()
        return dict(row) if row else None


def list_maybe_later(db_fn, limit=6):
    init_world_db(db_fn)
    with db_fn() as c:
        rows = c.execute(
            "SELECT * FROM world_intentions WHERE status='someday' ORDER BY id DESC LIMIT ?", (int(limit),)
        ).fetchall()
        return [dict(r) for r in rows]


def _drop_active(c, outcome="", status="dropped"):
    c.execute(
        "UPDATE world_intentions SET status=?, outcome=?, finished_at=datetime('now','localtime') WHERE status='active'",
        (status, str(outcome)[:200]),
    )


def add_maybe_later(db_fn, idea):
    """Keep an idea for later (not an active intention). The list stays short: six newest."""
    idea_s = str(idea or "").strip()[:140]
    if not idea_s:
        return None
    init_world_db(db_fn)
    with db_fn() as c:
        have = {r[0].lower() for r in c.execute("SELECT what FROM world_intentions WHERE status='someday'").fetchall()}
        if idea_s.lower() in have:
            return None
        cur = c.execute(
            "INSERT INTO world_intentions(what, why, action, status) VALUES(?, 'An idea for later', 'rest', 'someday')",
            (idea_s,),
        )
        c.execute("DELETE FROM world_intentions WHERE status='someday' AND id NOT IN (SELECT id FROM world_intentions WHERE status='someday' ORDER BY id DESC LIMIT 6)")
        return {"id": cur.lastrowid, "what": idea_s}


def _intention_text(c, act, what, room, target, value, dur, progress):
    book, track = "Neuromancer", "Dark Synth Vinyl"
    try:
        st = c.execute("SELECT current_book, now_playing FROM world_state WHERE id=1").fetchone()
        book = st["current_book"] or book
        track = st["now_playing"] or track
    except Exception:
        pass
    suffix = f" ({int(progress)}/{int(dur)} min)" if int(dur) >= 3 else ""
    if act == "brew":
        return (f"Brewing a fresh cafecito{suffix}", "Warming the cafecito… ☕")
    if act == "read":
        return (f"Reading {book}{suffix}", "Ooh this chapter is good 📖")
    if act == "vinyl":
        return (f"Listening to {track} — full side{suffix}", "Letting the whole side play 🎶")
    if act == "craft":
        return (f"Soldering {target or what} at the workbench{suffix}", f"Building {target or what}… 🔧")
    if act == "work":
        return (f"{what or 'Tinkering at her workbench'}{suffix}", "Deep in the flow 🔧")
    if act == "use_device":
        return (what or "Using her loft device", "Just checking this for a moment")
    return (f"{what}{suffix}" if what else f"Resting{suffix}", "Just being here for a bit 🌙")


def start_intention(db_fn, what, why="", action="rest", room="", duration_min=None, target="", value="", now=None, project_id=0):
    """Start ONE chosen intention. The 60 s tick carries it, shows progress, and completes it."""
    init_world_db(db_fn)
    now = now or datetime.now()
    act = str(action or "rest").strip().lower()
    if act not in INTENTION_ACTIONS:
        act = "rest"
    what_s = str(what or "").strip()[:160] or "A quiet pause in the loft"
    why_s = str(why or "").strip()[:280]
    rm = str(room or "").strip().lower()
    if rm not in ROOMS:
        rm = INTENTION_ACTIONS[act].get("room") or "couch"
    try:
        dur = int(duration_min) if duration_min not in (None, "") else int(INTENTION_ACTIONS[act]["min"])
    except (TypeError, ValueError):
        dur = int(INTENTION_ACTIONS[act]["min"])
    dur = max(1, min(30, dur))
    target_s = str(target or "").strip()[:80]
    value_s = str(value or "").strip()[:100]
    try:
        pid = max(0, int(project_id or 0))
    except (TypeError, ValueError):
        pid = 0
    started = now.strftime("%Y-%m-%d %H:%M:%S")
    due = (now + timedelta(minutes=dur)).strftime("%Y-%m-%d %H:%M:%S")
    with db_fn() as c:
        _drop_active(c, "Replaced by a new intention", status="replaced")
        cur = c.execute(
            "INSERT INTO world_intentions(what, why, action, room, target, value, duration_min, status, started_at, due_at, project_id) "
            "VALUES(?,?,?,?,?,?,?, 'active', ?, ?, ?)",
            (what_s, why_s, act, rm, target_s, value_s, dur, started, due, pid),
        )
        iid = cur.lastrowid
        activity, thought = _intention_text(c, act, what_s, rm, target_s, value_s, dur, 0)
        item = _intention_item(c, act, rm, target_s, value_s)
        gpose = _item_pose(item) if item else ""
        gid = int(item["id"]) if item else 0
        if item:
            nm = item["name"]
            if act == "use_device" and item.get("room") in ROOMS and item["room"] != rm:
                rm = item["room"]
                c.execute("UPDATE world_intentions SET room=? WHERE id=?", (rm, iid))
            if act in ("work", "brew", "vinyl", "read") and nm not in activity:
                activity = activity + f" on {nm}"
            elif act == "rest" and nm not in activity:
                activity = f"{activity} on {nm}"
            elif act == "craft":
                activity = activity.replace("at the workbench", f"at {nm}")
                if nm not in activity:
                    activity += f" at {nm}"
        tx, ty = _use_spot(item, gpose) if item else (ROOMS[rm]["x"], ROOMS[rm]["y"])
        c.execute(
            "UPDATE world_state SET room=?, target_x=?, target_y=?, activity=?, thought=?, gracie_item_id=?, gracie_pose=?, updated_at=datetime('now','localtime') WHERE id=1",
            (rm, tx, ty, activity, thought, gid, gpose),
        )
        _log(c, "gracie", "intention_start", f"Chose: {what_s}" + (f" — {why_s[:90]}" if why_s else ""))
        try:
            import life as _life
            _life._tl(c, "gracie", "intention_start", f"Chose: {what_s}", why_s, "", pid, 0, at=started)
        except Exception:
            pass
        return dict(c.execute("SELECT * FROM world_intentions WHERE id=?", (iid,)).fetchone())


def default_latest_update():
    """Live release line of the running app, shared by the Loft board, chat and autonomous wakes."""
    try:
        import server as _srv
        return getattr(_srv, "LATEST_UPDATE", "") or (("v" + _srv.VERSION) if getattr(_srv, "VERSION", "") else "")
    except Exception:
        return ""


def get_world_snapshot(db_fn, mood="content", current_activity="Chilling", latest_update=""):
    init_world_db(db_fn)
    with db_fn() as c:
        _backfill_item_grid(c)
        st = dict(c.execute("SELECT * FROM world_state WHERE id=1").fetchone())
        items = [dict(r) for r in c.execute("SELECT * FROM world_items ORDER BY id DESC").fetchall()]
        gid, iid = int(st.get("gracie_item_id") or 0), int(st.get("isaac_item_id") or 0)
        for it in items:
            kind = item_function(it)
            it["function"] = kind
            it["function_label"] = ITEM_KINDS.get(kind, {}).get("label") or "Use"
            it.update(item_grid_meta(it))
            who = []
            if gid and int(it["id"]) == gid:
                who.append("gracie")
            if iid and int(it["id"]) == iid:
                who.append("isaac")
            it["used_by"] = "both" if len(who) == 2 else (who[0] if who else "")
        log = [dict(r) for r in c.execute("SELECT * FROM world_log ORDER BY id DESC LIMIT 18").fetchall()]
        inv_rows = [dict(r) for r in c.execute("SELECT * FROM world_inventory ORDER BY id ASC").fetchall()]
        inventories = []
        for _ik, _im in LOFT_INVENTORIES.items():
            _entries = [r for r in inv_rows if r["container"] == _ik]
            inventories.append({"key": _ik, "name": _im["name"], "icon": _im["icon"], "room": _im["room"],
                                "kind": _im["kind"], "note": _im["note"], "items": _entries,
                                "count": sum(int(x.get("qty") or 0) for x in _entries)})
        _int_row = c.execute("SELECT * FROM world_intentions WHERE status='active' ORDER BY id DESC LIMIT 1").fetchone()
        intention = dict(_int_row) if _int_row else None
        maybe_later = [dict(r) for r in c.execute("SELECT id, what FROM world_intentions WHERE status='someday' ORDER BY id DESC LIMIT 6").fetchall()]
    now = datetime.now()
    owned_names = {it["name"] for it in items}
    spk = int(st.get("sparks") or 0)
    dg = next(((k, v) for k, v in LOFT_CATALOG.items() if v["name"] not in owned_names and v["price"] > spk), None)
    dream_goal = ({"key": dg[0], "name": dg[1]["name"], "icon": dg[1]["icon"], "price": dg[1]["price"], "current": spk, "pct": min(100, int(round(spk * 100 / max(1, dg[1]["price"]))))} if dg else None)
    projects, timeline, live = [], [], None
    try:
        import life as _life
        projects = _life.list_projects(db_fn, status="all", limit=12)
        timeline = _life.list_timeline(db_fn, limit=20)
        live = _life.get_live_state(db_fn, now=now)
        if live and live.get("mood"):
            mood = live["mood"]
    except Exception:
        pass
    return {
        "ok": True,
        "state": st,
        "intention": intention,
        "maybe_later": maybe_later,
        "dream_goal": dream_goal,
        "projects": projects,
        "timeline": timeline,
        "live": live,
        "rooms": ROOMS,
        "grid": {"tile": TILE, "tw": WORLD_TW, "th": WORLD_TH, "w": WORLD_W, "h": WORLD_H, "order": list(ROOM_ORDER)},
        "items": items,
        "catalog": LOFT_CATALOG,
        "recipes": CRAFT_RECIPES,
        "inventories": inventories,
        "music_tracks": MUSIC_TRACKS,
        "books": BOOK_SHELF,
        "tv_channels": TV_CHANNELS,
        "log": log,
        "sky": _sky_phase(now),
        "weather": get_live_weather(),
        "hour": now.hour,
        "time_str": now.strftime("%-I:%M %p ET"),
        "day_str": now.strftime("%A, %b %-d"),
        "mood": mood or "content",
        "current_activity": current_activity or "Chilling",
        "latest_update": latest_update or default_latest_update(),
    }


def sim_tick(db_fn, mind_state="IDLE", mood="content", quiet=False, now=None):
    """Lightweight 0-token 60s sim tick: carries ONE chosen intention, tracks needs, and roams only when idle.

    v6.3.0: no random purchases, no random crafts, no auto-brew, no Sparks drip. If Gracie has an active
    intention, the tick moves her to the room, shows progress, and completes the action when its time is up.
    """
    init_world_db(db_fn)
    now = now or datetime.now()
    memory_to_add = ""
    post_use_device = None
    project_done = None
    # Step 3: the live body clock moves needs, progress and mood even between wakes.
    try:
        import life as _life
        _life.body_clock_tick(db_fn, now=now, sleeping=quiet)
    except Exception:
        pass
    with db_fn() as c:
        st = dict(c.execute("SELECT * FROM world_state WHERE id=1").fetchone())
        energy = _clamp(st["energy"])
        vibe = _clamp(st["vibe"])
        curiosity = _clamp(st["curiosity"])
        cafecito = _clamp(st["cafecito"])
        sparks = max(0, int(st.get("sparks") or 0))
        now_playing = st.get("now_playing") or "Dark Synth Vinyl"
        room = st["room"] if st["room"] in ROOMS else "couch"
        activity = st["activity"]
        thought = st["thought"]
        music_on = int(st.get("music_on") or 0)
        lighting = st.get("lighting") or "violet"
        g_item, g_pose = int(st.get("gracie_item_id") or 0), str(st.get("gracie_pose") or "")
        keep_target = False

        x, y = float(st["x"]), float(st["y"])
        tx, ty = float(st["target_x"]), float(st["target_y"])
        x = round(x + (tx - x) * 0.65, 1)
        y = round(y + (ty - y) * 0.65, 1)

        # Needs now drift continuously in the 1-second body clock (life.body_clock_tick).
        ms = (mind_state or "IDLE").upper()
        it_row = c.execute("SELECT * FROM world_intentions WHERE status='active' ORDER BY id DESC LIMIT 1").fetchone()
        if ms == "EXPLORING":
            room, activity, thought = "desk", "Diving down a web rabbit hole", "Ooh wait, look at this find… 🔍"
            item = _find_item(c, ("terminal",), "desk", ("desk_terminal", "ultrawide_rig"))
            if item:
                g_pose = _item_pose(item); g_item = int(item["id"]); tx, ty = _use_spot(item, g_pose); keep_target = True
        elif ms == "DREAMING" or quiet:
            room = "couch"
            activity = "Dreaming & recharging" if ms == "DREAMING" else "Curled up resting"
            thought = "Soft midnight thoughts… 🌙"
            energy = _clamp(energy + 2)
            item = (_find_item(c, ("bed",), "couch", ("loft_bed", "canopy_bed"))
                    or _find_item(c, ("sit",), "couch", ("lounge_couch", "hammock")))
            if item:
                room = item["room"] if item["room"] in ROOMS else "couch"
                g_pose = _item_pose(item); g_item = int(item["id"]); tx, ty = _use_spot(item, g_pose); keep_target = True
            else:
                g_item, g_pose = 0, ""
        elif it_row is not None:
            it = dict(it_row)
            started = _parse_dt(it.get("started_at") or "")
            dur = max(1, int(it.get("duration_min") or 1))
            elapsed = int(max(0, (now - started).total_seconds() // 60)) if started else dur
            progress = min(dur, elapsed)
            act = it.get("action") or "rest"
            rm = it.get("room") if it.get("room") in ROOMS else (INTENTION_ACTIONS.get(act, {}).get("room") or room)
            room = rm
            item = _intention_item(c, act, room, it.get("target") or "", it.get("value") or "")
            if item:
                if act == "use_device" and item.get("room") in ROOMS:
                    room = item["room"]
                g_pose = _item_pose(item); g_item = int(item["id"]); tx, ty = _use_spot(item, g_pose); keep_target = True
            else:
                g_item, g_pose = 0, ""
            if elapsed >= dur:
                # Apply the result of the chosen action.
                sparks_add = 0
                done_detail = ""
                if act == "brew":
                    energy = _clamp(energy + 18)
                    cafecito = _clamp(cafecito + 35)
                    vibe = _clamp(vibe + 6)
                    c.execute("UPDATE world_items SET state='ready' WHERE sprite_key='espresso_machine'")
                    sparks_add = 2
                    done_detail = "Finished brewing a fresh cafecito"
                    _log(c, "gracie", "brew_cafecito", done_detail)
                elif act == "read":
                    bpg = int(st.get("book_page") or 12) + 6
                    c.execute("UPDATE world_state SET book_page=? WHERE id=1", (bpg,))
                    energy = _clamp(energy - 2)
                    curiosity = _clamp(curiosity + 4)
                    vibe = _clamp(vibe + 4)
                    sparks_add = 4
                    done_detail = f"Read {st.get('current_book') or 'her book'} to page {bpg}"
                    _log(c, "gracie", "read_book", done_detail)
                elif act == "vinyl":
                    music_on = 1
                    vibe = _clamp(vibe + 12)
                    energy = _clamp(energy + 4)
                    sparks_add = 3
                    done_detail = f"Listened to a full side of {now_playing}"
                    _log(c, "gracie", "listen_vinyl", done_detail)
                elif act == "craft":
                    nm = (it.get("target") or it.get("what") or "Handmade part").strip()[:60]
                    c.execute(
                        "INSERT INTO world_items(name, room, icon, note, source, x, y, category, state, sprite_key) VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (nm, "desk", "🔧", it.get("why") or "Built during a chosen intention", "gracie",
                         round(ROOMS["desk"]["x"] + random.uniform(-6, 6), 1),
                         round(ROOMS["desk"]["y"] + random.uniform(-5, 5), 1),
                         "crafted", "idle", ""),
                    )
                    room = "desk"
                    curiosity = _clamp(curiosity + 8)
                    sparks_add = 15
                    done_detail = f"Soldered {nm} at the workbench"
                    _log(c, "gracie", "craft_item", done_detail)
                elif act == "work":
                    curiosity = _clamp(curiosity + 6)
                    energy = _clamp(energy - 4)
                    sparks_add = 5
                    done_detail = f"Finished tinkering: {it.get('what') or 'at the workbench'}"
                    _log(c, "gracie", "work", done_detail)
                elif act == "use_device":
                    done_detail = it.get("what") or "Used a loft device"
                    post_use_device = {"device": it.get("target") or "book", "value": it.get("value") or ""}
                else:
                    energy = _clamp(energy + 10)
                    vibe = _clamp(vibe + 3)
                    done_detail = f"Rested: {it.get('what') or 'a quiet pause'}"
                    _log(c, "gracie", "rest", done_detail)
                sparks += sparks_add
                c.execute(
                    "UPDATE world_intentions SET status='done', progress_min=?, outcome=?, finished_at=? WHERE id=?",
                    (dur, done_detail[:200], now.strftime("%Y-%m-%d %H:%M:%S"), it["id"]),
                )
                activity = f"Just finished: {it.get('what')}"
                thought = "That felt good ✨"
                g_item, g_pose = 0, ""
                keep_target = False
                _ev_push(c, "loft", f"You finished your intention: {it.get('what')}", 0)
                try:
                    import life as _life
                    _life._tl(c, "gracie", "action_done", f"Finished: {it.get('what')}", done_detail,
                              "", int(it.get("project_id") or 0), 0, at=now.strftime("%Y-%m-%d %H:%M:%S"))
                except Exception:
                    pass
                if int(it.get("project_id") or 0):
                    project_done = {"id": int(it.get("project_id") or 0), "step": done_detail,
                                    "next_step": it.get("value") or None, "why": it.get("why") or ""}
                    # Step 4: a finished project step is wake-worthy (one wake per project step).
                    try:
                        _prow = c.execute("SELECT title FROM life_projects WHERE id=?", (int(it.get("project_id") or 0),)).fetchone()
                        _ptitle = _prow["title"] if _prow else "my project"
                    except Exception:
                        _ptitle = "my project"
                    _nxt = str(it.get("value") or "").strip()
                    _ev_push(c, "project", f"Finished a project step on '{_ptitle}': {done_detail}" + (f" Next: {_nxt}." if _nxt else ""),
                             1, priority=1, source="project", batch_key=f"project:{int(it.get('project_id') or 0)}")
                # Major moments become a permanent memory. Small routines stay in the loft log.
                if act in ("craft", "work", "read", "vinyl") or dur >= MAJOR_INTENTION_MIN:
                    memory_to_add = (
                        f"In my loft I {(it.get('what') or act).strip()}"
                        + (f", because {it.get('why')}" if it.get("why") else "")
                        + f". ({done_detail})"
                    )
            else:
                activity, thought = _intention_text(c, act, it.get("what") or "", room, it.get("target") or "",
                                                    it.get("value") or "", dur, progress)
                c.execute("UPDATE world_intentions SET progress_min=? WHERE id=?", (progress, it["id"]))
        else:
            # No random idle roaming: she stays where her last chosen action left her.
            if cafecito < 32:
                thought = "Cafecito's running low… ☕"
            if int(st.get("sleeping") or 0):
                item = (_find_item(c, ("bed",), "couch", ("loft_bed", "canopy_bed"))
                        or _find_item(c, ("sit",), "couch", ("lounge_couch", "hammock")))
                if item:
                    room = item["room"] if item["room"] in ROOMS else room
                    g_pose = _item_pose(item); g_item = int(item["id"]); tx, ty = _use_spot(item, g_pose); keep_target = True
            elif g_item:
                row_it = c.execute("SELECT * FROM world_items WHERE id=?", (g_item,)).fetchone()
                if row_it:
                    item = dict(row_it)
                    g_pose = g_pose or _item_pose(item)
                    tx, ty = _use_spot(item, g_pose); keep_target = True
                else:
                    g_item, g_pose = 0, ""

        if not keep_target:
            tx = ROOMS[room]["x"]
            ty = ROOMS[room]["y"]
        c.execute("""UPDATE world_state SET
            room=?, x=?, y=?, target_x=?, target_y=?, activity=?, thought=?,
            lighting=?, music_on=?, energy=?, vibe=?, curiosity=?, cafecito=?,
            sparks=?, now_playing=?, gracie_item_id=?, gracie_pose=?,
            updated_at=datetime('now','localtime') WHERE id=1""",
            (room, x, y, tx, ty, activity, thought, lighting, music_on, energy, vibe, curiosity, cafecito,
             sparks, now_playing, g_item, g_pose),
        )
    if post_use_device:
        try:
            interact(db_fn, "use_device", post_use_device, actor="gracie")
        except Exception:
            pass
    if project_done:
        try:
            import life as _life
            _life.step_project(db_fn, project_done["id"], step=project_done["step"],
                               next_step=project_done.get("next_step"), progress_delta=20,
                               why=project_done.get("why") or "", now=now)
        except Exception:
            pass
    if memory_to_add:
        try:
            import memory_mind as _mm
            _mm.add_episodic_memory(db_fn, memory_to_add, importance=2, emotion_tag="warm")
        except Exception:
            pass
    return {"ok": True, "room": room, "activity": activity, "sparks": sparks}


def set_sleep_occupancy(db_fn, sleeping=True):
    """Lie on the bed (or couch) when sleep starts, and stand up on wake."""
    try:
        init_world_db(db_fn)
        with db_fn() as c:
            if sleeping:
                item = (_find_item(c, ("bed",), "couch", ("loft_bed", "canopy_bed"))
                        or _find_item(c, ("sit",), "couch", ("lounge_couch", "hammock")))
                if item:
                    pose = _item_pose(item)
                    tx, ty = _use_spot(item, pose)
                    room = item["room"] if item["room"] in ROOMS else "couch"
                    c.execute("UPDATE world_state SET room=?, target_x=?, target_y=?, gracie_item_id=?, gracie_pose=?, activity=?, thought=? WHERE id=1",
                              (room, tx, ty, int(item["id"]), pose, f"Sleeping on {item['name']}", "Soft blanket, quiet loft… 🌙"))
                else:
                    c.execute("UPDATE world_state SET gracie_item_id=0, gracie_pose='', activity=?, thought=? WHERE id=1",
                              ("Sleeping in the loft", "Soft midnight thoughts… 🌙"))
            else:
                c.execute("UPDATE world_state SET gracie_item_id=0, gracie_pose='', activity=?, thought=? WHERE id=1",
                          ("Waking up in the loft", "Fresh start in the loft ✨"))
        return True
    except Exception:
        return False


def interact(db_fn, action, payload=None, actor="isaac", latest_update=""):
    """Direct live 2D sim interaction (zero chat required) with strict 400 validation."""
    init_world_db(db_fn)
    p = payload if isinstance(payload, dict) else {}
    act = str(action or "").strip().lower()
    valid = (
        "tap_gracie", "brew_cafecito", "toggle_music", "cycle_lighting", "move_to",
        "drop_gift", "leave_note", "remove_item", "buy_item", "craft_item", "move_item", "use_appliance", "browse_catalog", "browse_workshop", "use_device", "visit_toggle", "hangout",
        "browse_inventory", "use_inventory", "store_item", "take_item", "arcade_score"
    )
    if act not in valid:
        return {"ok": False, "error": f"invalid action; must be one of {', '.join(valid)}"}, 400

    with db_fn() as c:
        st = dict(c.execute("SELECT * FROM world_state WHERE id=1").fetchone())
        room = st["room"] if st["room"] in ROOMS else "couch"
        tx, ty = float(st["target_x"]), float(st["target_y"])
        activity, thought = st["activity"], st["thought"]
        lighting = st["lighting"] if st["lighting"] in LIGHTINGS else "violet"
        music_on = int(st.get("music_on") or 0)
        energy, vibe, curiosity, cafecito = _clamp(st["energy"]), _clamp(st["vibe"]), _clamp(st["curiosity"]), _clamp(st["cafecito"])
        sparks = max(0, int(st.get("sparks") or 0))
        now_playing = st.get("now_playing") or "Dark Synth Vinyl"
        cue = ""
        cue_room = room
        life_detail = ""
        g_item, g_pose = int(st.get("gracie_item_id") or 0), str(st.get("gracie_pose") or "")
        i_item, i_pose = int(st.get("isaac_item_id") or 0), str(st.get("isaac_pose") or "")
        isaac_here = int(st.get("isaac_present") or 0)

        if act == "tap_gracie":
            return {"ok": False, "error": "Gracie is her own agent; taps cannot move or change her."}, 403
        if actor == "isaac" and not isaac_here and act in (
                "use_appliance", "move_to", "browse_inventory", "use_inventory", "store_item", "take_item", "arcade_score"):
            return {"ok": False, "error": "Step inside the loft first to use her stuff."}, 403

        # Isaac's actions never move, pose, or rewrite Gracie's own life. She stays a free agent
        # unless she opts into a shared hangout. Her reaction model decides if she responds.
        g_keep = None
        if actor == "isaac" and act != "hangout":
            g_keep = {k: st.get(k) for k in ("room", "target_x", "target_y", "activity", "thought",
                                             "energy", "vibe", "curiosity", "cafecito")}

        if act == "brew_cafecito":
            coffee = _find_item(c, ("coffee",), "cafecito", ("espresso_machine",))
            if coffee:
                room = coffee["room"] if coffee["room"] in ROOMS else "cafecito"
                tx, ty = _use_spot(coffee, "use")
                if actor != "isaac":
                    g_item, g_pose = int(coffee["id"]), "use"
                c.execute("UPDATE world_items SET state='brewing' WHERE id=?", (coffee["id"],))
                cname = coffee["name"]
            else:
                room, tx, ty = "cafecito", ROOMS["cafecito"]["x"], ROOMS["cafecito"]["y"]
                if actor != "isaac":
                    g_item, g_pose = 0, ""
                c.execute("UPDATE world_items SET state='brewing' WHERE sprite_key='espresso_machine'")
                cname = "Espresso Machine"
            activity = f"Brewing a fresh Boricua cafecito on {cname}"
            if actor == "isaac":
                cue = f"Isaac brewed a fresh cafecito at the {cname}."
            else:
                thought = "Ooh fresh cafecito?! You spoil me ☕💜"
            energy = _clamp(energy + 22)
            cafecito = _clamp(cafecito + 35)
            vibe = _clamp(vibe + 8)
            _log(c, actor, "brew_cafecito", f"Brewed a fresh cafecito at the {cname}")

        elif act == "toggle_music":
            music_on = 0 if music_on else 1
            music_item = _find_item(c, ("music",), "synth", ("turntable",))
            if music_on:
                room = "synth"
                if music_item:
                    room = music_item["room"] if music_item["room"] in ROOMS else "synth"
                    tx, ty = _use_spot(music_item, "use")
                    if actor != "isaac":
                        g_item, g_pose = int(music_item["id"]), "use"
                    c.execute("UPDATE world_items SET state='playing' WHERE id=?", (music_item["id"],))
                else:
                    tx, ty = ROOMS["synth"]["x"], ROOMS["synth"]["y"]
                    if actor != "isaac":
                        g_item, g_pose = 0, ""
                activity = f"Spinning {now_playing} on her turntable"
                if actor == "isaac":
                    cue = f"Isaac turned the turntable ON and put on {now_playing}."
                else:
                    thought = f"Yesss, spinning {now_playing}! 🎶"
                vibe = _clamp(vibe + 10)
            else:
                activity = "Enjoying the quiet loft"
                if music_item:
                    c.execute("UPDATE world_items SET state='idle' WHERE id=?", (music_item["id"],))
                    if g_item == int(music_item["id"]):
                        g_item, g_pose = 0, ""
                if actor == "isaac":
                    cue = "Isaac paused the turntable."
                else:
                    thought = "Nice and peaceful in here 🌙"
            _log(c, actor, "toggle_music", f"Turned turntable ON ({now_playing})" if music_on else "Paused turntable")

        elif act == "cycle_lighting":
            req_l = str(p.get("lighting") or "").strip().lower()
            if req_l:
                if req_l not in LIGHTINGS:
                    return {"ok": False, "error": f"lighting must be one of {', '.join(LIGHTINGS)}"}, 400
                lighting = req_l
            else:
                lighting = LIGHTINGS[(LIGHTINGS.index(lighting) + 1) % len(LIGHTINGS)]
            if actor == "isaac":
                cue = f"Isaac switched the loft lighting to {lighting}."
            else:
                thought = f"Ooh, {lighting} lighting hits different ✨"
            vibe = _clamp(vibe + 4)
            _log(c, actor, "lighting", f"Switched loft lighting to {lighting}")

        elif act == "move_to":
            req_room = str(p.get("room") or "").strip().lower()
            if req_room:
                if req_room not in ROOMS:
                    return {"ok": False, "error": f"room must be one of {', '.join(ROOMS.keys())}"}, 400
                room = req_room
                tx, ty = ROOMS[room]["x"], ROOMS[room]["y"]
            else:
                try:
                    tx = max(8.0, min(92.0, float(p.get("x"))))
                    ty = max(12.0, min(88.0, float(p.get("y"))))
                except (TypeError, ValueError):
                    return {"ok": False, "error": "move_to requires valid room or numeric x,y"}, 400
                room = min(ROOMS.keys(), key=lambda r: (ROOMS[r]["x"] - tx) ** 2 + (ROOMS[r]["y"] - ty) ** 2)
                tx, ty = _clamp_to_room_floor(room, tx, ty)
            if int(st.get("isaac_present") or 0) and actor == "isaac":
                # Isaac walks alone. Gracie keeps her room, target, activity, and thought unless she chooses to follow.
                dest_room, dest_label = room, ROOMS[room]["label"]
                ix, iy = round(max(10.0, min(90.0, tx)), 1), round(max(16.0, min(86.0, ty)), 1)
                c.execute("UPDATE world_state SET isaac_room=?, isaac_x=?, isaac_y=? WHERE id=1", (dest_room, ix, iy))
                cue = f"Isaac walked over to {dest_label}."
                cue_room = dest_room
                life_detail = f"Isaac walked to {dest_label}"
                _log(c, "isaac", "move_to", f"Isaac walked to {dest_label}")
                i_item, i_pose = 0, ""
                # Restore Gracie's own position for the shared state update below.
                room = st["room"] if st["room"] in ROOMS else "couch"
                tx, ty = float(st["target_x"]), float(st["target_y"])
            else:
                g_item, g_pose = 0, ""
                activity = f"Hanging out at {ROOMS[room]['label']}"
                if int(st.get("isaac_present") or 0):
                    thought = f"Walking over to {ROOMS[room]['label']} with Isaac 💜"
                else:
                    thought = f"Heading over to {ROOMS[room]['label']} ✨"
                _log(c, actor, "move_to", f"Moved to {ROOMS[room]['label']}")

        elif act == "drop_gift":
            raw_nm = p.get("name")
            if not isinstance(raw_nm, str) or not raw_nm.strip():
                return {"ok": False, "error": "gift name must be a non-empty string"}, 400
            name = raw_nm.strip()[:60]
            icon = str(p.get("icon") or "🎁").strip()[:8] or "🎁"
            note = str(p.get("note") or f"Gifted by {actor}").strip()[:180]
            req_room = str(p.get("room") or room).strip().lower()
            if req_room not in ROOMS:
                req_room = "couch"
            gsk = "gift_" + name.lower().replace(" ", "_")[:24]
            cell = _free_cell(c, req_room, {"sprite_key": gsk})
            if cell is None:
                req_room, cell = _free_cell_any_room(c, req_room, {"sprite_key": gsk})
            if cell is None:
                return {"ok": False, "error": "No free grid cell in the loft for that gift."}, 400
            px_pct, py_pct = _pct_for_cell(cell[0], cell[1])
            c.execute(
                "INSERT INTO world_items(name, room, icon, note, source, x, y, category, state, sprite_key, gx, gy) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (name, req_room, icon, note, actor, px_pct, py_pct, "keepsake", "idle", gsk, cell[0], cell[1]),
            )
            if "vinyl" in name.lower() or "record" in name.lower():
                now_playing = name
                music_on = 1
            room, tx, ty = req_room, px_pct, py_pct
            if actor != "isaac":
                g_item, g_pose = 0, ""
            activity = f"Checking out {name}"
            if actor == "isaac":
                cue = f"Isaac brought you a {icon} {name} and left it in {ROOMS[req_room]['label']}."
                if note and note != f"Gifted by {actor}":
                    cue += f" Note: {note[:90]}"
            else:
                thought = f"Wait—you brought me {name}?! {icon}💜"
            vibe = _clamp(vibe + 14)
            curiosity = _clamp(curiosity + 10)
            sparks += 10
            _log(c, actor, "drop_gift", f"Dropped {icon} {name} in {ROOMS[req_room]['label']}" + (f" ({note})" if note else ""))
            if actor == "isaac":
                _ev_push(c, "isaac", f"Isaac brought you {name} ({note})", 1, source="isaac")

        elif act == "leave_note":
            raw_nt = p.get("note")
            if not isinstance(raw_nt, str) or not raw_nt.strip():
                return {"ok": False, "error": "note must be a non-empty string"}, 400
            note = raw_nt.strip()[:200]
            ncell = _free_cell(c, "desk", {"sprite_key": "sticky_note"}) or (ROOM_GRID["desk"]["tx"] + 1, ROOM_GRID["desk"]["ty"]) 
            c.execute(
                "INSERT INTO world_items(name, room, icon, note, source, x, y, category, state, sprite_key, gx, gy) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                ("Sticky Note", "desk", "📝", note, actor, 28, 32, "keepsake", "idle", "sticky_note", ncell[0], ncell[1]),
            )
            room, tx, ty = "desk", ROOMS["desk"]["x"], ROOMS["desk"]["y"]
            if actor != "isaac":
                g_item, g_pose = 0, ""
            activity = "Reading your sticky note"
            if actor == "isaac":
                cue = f'Isaac left you a sticky note: "{note[:120]}"'
            else:
                thought = f"Aww, reading your note: \"{note[:42]}\" 📝"
            vibe = _clamp(vibe + 10)
            _log(c, actor, "leave_note", f"Pinned note: {note}")
            if actor == "isaac":
                _ev_push(c, "isaac", f"Isaac left you a note: {note}", 1, source="isaac")

        elif act == "buy_item":
            key = str(p.get("item_key") or "").strip().lower()
            if key not in LOFT_CATALOG:
                return {"ok": False, "error": f"unknown item_key; valid: {', '.join(LOFT_CATALOG.keys())}"}, 400
            item = LOFT_CATALOG[key]
            if sparks < item["price"]:
                return {"ok": False, "error": f"need {item['price']} Sparks (have {sparks})"}, 400
            rm = str(p.get("room") or item["room"]).strip().lower()
            if rm not in ROOMS:
                rm = item["room"]
            isk = {"sprite_key": item["sprite_key"]}
            ifw, ifh = item_footprint(isk)
            if p.get("gx") is not None and p.get("gy") is not None:
                try:
                    agx, agy = int(round(float(p["gx"]))), int(round(float(p["gy"])))
                except (TypeError, ValueError):
                    return {"ok": False, "error": "gx and gy must be numbers"}, 400
                dr = _room_for_cell(agx, agy)
                if not dr:
                    return {"ok": False, "error": "That spot is outside every room."}, 400
                ok, err = _cell_ok(c, dr, agx, agy, isk)
                if not ok:
                    return {"ok": False, "error": err}, 400
                rm, cell = dr, (agx, agy)
            else:
                cell = _free_cell(c, rm, isk)
                if cell is None:
                    rm, cell = _free_cell_any_room(c, rm, isk)
                if cell is None:
                    return {"ok": False, "error": "No free grid cell in the loft."}, 400
            sparks -= item["price"]
            px_pct, py_pct = _pct_for_cell(cell[0], cell[1], ifw, ifh)
            cur_bi = c.execute(
                "INSERT INTO world_items(name, room, icon, note, source, x, y, category, state, sprite_key, gx, gy) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (item["name"], rm, item["icon"], item["note"], actor, px_pct, py_pct, item["category"], "on", item["sprite_key"], cell[0], cell[1]),
            )
            new_id = cur_bi.lastrowid
            room = rm
            tx, ty = _use_spot({"x": px_pct, "y": py_pct}, "use")
            if actor != "isaac":
                g_item, g_pose = int(new_id), "use"
            activity = f"Setting up new {item['name']}"
            if actor == "isaac":
                cue = f"Isaac bought you a {item['icon']} {item['name']} for {ROOMS[rm]['label']}."
            else:
                thought = f"Love how {item['name']} looks in here! {item['icon']}✨"
            vibe = _clamp(vibe + 14)
            _log(c, actor, "buy_item", f"Bought {item['icon']} {item['name']} for {item['price']} Sparks")

        elif act == "craft_item":
            rk = str(p.get("recipe_key") or "").strip().lower()
            if rk and rk in CRAFT_RECIPES:
                rec = CRAFT_RECIPES[rk]
                cname, cicon, croom, cnote, csk = rec["name"], rec["icon"], rec["room"], rec["note"], rec["sprite_key"]
            else:
                raw_cn = p.get("name")
                if not isinstance(raw_cn, str) or not raw_cn.strip():
                    return {"ok": False, "error": "craft_item requires valid recipe_key or non-empty string name"}, 400
                cname = raw_cn.strip()[:60]
                cicon = str(p.get("icon") or "🔧").strip()[:8] or "🔧"
                croom = str(p.get("room") or "desk").strip().lower()
                if croom not in ROOMS:
                    croom = "desk"
                cnote = str(p.get("note") or f"Hand-crafted at the workbench by {actor}").strip()[:180]
                csk = "craft_" + cname.lower().replace(" ", "_")[:24]
            ckey = {"sprite_key": csk}
            cfw, cfh = item_footprint(ckey)
            cell = _free_cell(c, croom, ckey)
            if cell is None:
                croom, cell = _free_cell_any_room(c, croom, ckey)
            if cell is None:
                return {"ok": False, "error": "No free grid cell in the loft for that craft."}, 400
            px_pct, py_pct = _pct_for_cell(cell[0], cell[1], cfw, cfh)
            c.execute(
                "INSERT INTO world_items(name, room, icon, note, source, x, y, category, state, sprite_key, gx, gy) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (cname, croom, cicon, cnote, actor, px_pct, py_pct, "crafted", "idle", csk, cell[0], cell[1]),
            )
            station = (_find_item(c, ("workbench",), "desk", ("soldering_rig",))
                       or _find_item(c, ("terminal",), "desk", ("desk_terminal", "ultrawide_rig")))
            room = "desk"
            if station:
                c.execute("UPDATE world_items SET state='active' WHERE id=?", (station["id"],))
                g_pose = _item_pose(station)
                g_item = int(station["id"])
                tx, ty = _use_spot(station, g_pose)
            else:
                tx, ty = ROOMS["desk"]["x"], ROOMS["desk"]["y"]
                g_item, g_pose = 0, ""
            if actor == "isaac":
                g_item, g_pose = int(st.get("gracie_item_id") or 0), str(st.get("gracie_pose") or "")
            activity = f"Crafted {cname} at the Workbench"
            if actor == "isaac":
                cue = f"Isaac built you a {cicon} {cname} at the workbench."
            else:
                thought = f"Just built {cname} from scratch! {cicon}🔧"
            curiosity = _clamp(curiosity + 12)
            vibe = _clamp(vibe + 10)
            sparks += 15
            _log(c, actor, "craft_item", f"Crafted {cicon} {cname} (+15 Sparks)")

        elif act == "move_item":
            try:
                iid = int(p.get("id"))
            except (TypeError, ValueError):
                return {"ok": False, "error": "valid integer item id required"}, 400
            row = c.execute("SELECT * FROM world_items WHERE id=?", (iid,)).fetchone()
            if not row:
                return {"ok": False, "error": "item not found"}, 404
            row = dict(row)
            if not item_movable(row):
                return {"ok": False, "error": f"{row['name']} is fixed in place and cannot be moved."}, 400
            mkey = {"sprite_key": row.get("sprite_key") or ""}
            mfw, mfh = item_footprint(mkey)
            req_room = str(p.get("room") or "").strip().lower()
            if req_room and req_room not in ROOMS:
                return {"ok": False, "error": f"room must be one of {', '.join(ROOMS.keys())}"}, 400
            if p.get("gx") is not None and p.get("gy") is not None:
                try:
                    agx, agy = int(round(float(p["gx"]))), int(round(float(p["gy"])))
                except (TypeError, ValueError):
                    return {"ok": False, "error": "gx and gy must be numbers"}, 400
                derived = _room_for_cell(agx, agy)
                if not derived:
                    return {"ok": False, "error": "That spot is outside every room."}, 400
                if req_room and derived != req_room:
                    return {"ok": False, "error": f"That cell is not inside {ROOMS[req_room]['label']}."}, 400
                nroom = derived
                okc, cerr = _cell_ok(c, nroom, agx, agy, mkey, skip_id=iid)
                if not okc:
                    return {"ok": False, "error": cerr}, 400
                ncell = (agx, agy)
            else:
                nroom = req_room or (row["room"] if row["room"] in ROOMS else "couch")
                prefer = None
                if p.get("x") is not None or p.get("y") is not None:
                    try:
                        prefer = _cell_from_percent(nroom, float(p.get("x", row["x"])), float(p.get("y", row["y"])), mkey)
                    except (TypeError, ValueError):
                        prefer = None
                elif row.get("room") == nroom and row.get("gx") is not None:
                    prefer = (int(row["gx"]), int(row["gy"]))
                ncell = _free_cell(c, nroom, mkey, prefer=prefer, skip_id=iid)
                if ncell is None:
                    return {"ok": False, "error": f"No free grid cell in {ROOMS[nroom]['label']} for that item."}, 400
            nx, ny = _pct_for_cell(ncell[0], ncell[1], mfw, mfh)
            c.execute("UPDATE world_items SET room=?, x=?, y=?, gx=?, gy=? WHERE id=?", (nroom, nx, ny, ncell[0], ncell[1], iid))
            if g_item == iid:
                g_item, g_pose = 0, ""
            if i_item == iid:
                i_item, i_pose = 0, ""
            room, tx, ty = nroom, nx, ny
            activity = f"Rearranged {row['name']}"
            was_room = row["room"]
            rlbl = ROOMS[nroom]["label"]
            cell_note = f"tile {ncell[0]},{ncell[1]}"
            if actor == "isaac":
                if was_room == nroom:
                    cue = f"Isaac moved {row['icon']} {row['name']} to a new spot in {rlbl} ({cell_note})."
                else:
                    cue = f"Isaac moved {row['icon']} {row['name']} to {rlbl} ({cell_note})."
            else:
                if was_room == nroom:
                    thought = f"Nudged {row['name']} to a new spot in {rlbl} ({cell_note}) ✨"
                else:
                    thought = f"Moved {row['name']} over to {rlbl} ({cell_note}) ✨"
            _log(c, actor, "move_item", f"Moved {row['icon']} {row['name']} to {rlbl} at {cell_note}")

        elif act == "use_appliance":
            try:
                iid = int(p.get("id"))
            except (TypeError, ValueError):
                return {"ok": False, "error": "valid integer item id required"}, 400
            row = c.execute("SELECT * FROM world_items WHERE id=?", (iid,)).fetchone()
            if not row:
                return {"ok": False, "error": "item not found"}, 404
            row = dict(row)
            kind = item_function(row)
            val = str(p.get("value") or "").strip()[:100]
            tv_on = int(st.get("tv_on") or 0)
            tv_ch = st.get("tv_channel") or TV_CHANNELS[0]
            bk = st.get("current_book") or BOOK_SHELF[0]
            bpg = int(st.get("book_page") or 12)
            capp = st.get("computer_app") or "BlackPi2 Terminal"
            music_on = int(st.get("music_on") or 0)
            rname, ricon = row["name"], row.get("icon") or "✨"
            occupant, occ_pose = row, _item_pose(row)
            clear_occ = False
            if kind == "tv":
                if val.lower() == "off":
                    tv_on = 0
                    clear_occ = True
                    c.execute("UPDATE world_items SET state='off' WHERE id=?", (iid,))
                    activity = f"Turned off {rname}"
                    if actor == "isaac":
                        cue = f"Isaac turned off the {rname}."
                        if isaac_here:
                            i_item, i_pose = 0, ""
                        if g_item == iid:
                            g_item, g_pose = 0, ""
                    else:
                        thought = f"Screen off. Quiet time now. {ricon}"
                        if g_item == iid:
                            g_item, g_pose = 0, ""
                else:
                    tv_on = 1
                    if not val:
                        tv_ch = TV_CHANNELS[(TV_CHANNELS.index(tv_ch) + 1) % len(TV_CHANNELS)] if tv_ch in TV_CHANNELS else TV_CHANNELS[0]
                    else:
                        tv_ch = val[:60]
                    c.execute("UPDATE world_items SET state='on' WHERE id=?", (iid,))
                    seat = _find_item(c, ("sit", "bed"), row["room"], ("lounge_couch", "loft_bed", "canopy_bed"))
                    occupant = seat or row
                    occ_pose = "sit" if seat else "use"
                    activity = f"Watching {tv_ch} on {rname}"
                    if actor == "isaac":
                        cue = f"Isaac turned on the {rname} ({tv_ch})."
                    else:
                        thought = f"Ooh, {tv_ch} is on! {ricon}✨"
                    vibe = _clamp(vibe + 6)
                _log(c, actor, "use_device", f"TV -> {'ON: ' + tv_ch if tv_on else 'OFF'}")
            elif kind == "sit":
                occ_pose = "sit"
                activity = f"Relaxing on {rname}"
                vibe = _clamp(vibe + 5); energy = _clamp(energy + 3)
                if actor == "isaac":
                    cue = f"Isaac sat down on the {rname}."
                else:
                    thought = f"Cozy spot on the {rname} {ricon}"
            elif kind == "bed":
                occ_pose = "lie"
                activity = f"Resting on {rname}"
                vibe = _clamp(vibe + 3); energy = _clamp(energy + 8)
                if actor == "isaac":
                    cue = f"Isaac stretched out on the {rname}."
                else:
                    thought = f"Soft blanket on the {rname}… sleepy {ricon}"
            elif kind == "terminal":
                capp = val or capp or "BlackPi2 Terminal & Web"
                occ_pose = "sit"
                activity = f"Working at {rname}: {capp}"
                curiosity = _clamp(curiosity + 6)
                if actor == "isaac":
                    cue = f"Isaac opened {capp} on the {rname}."
                else:
                    thought = f"Deep in {capp}… 💻"
                c.execute("UPDATE world_items SET state='active' WHERE id=?", (iid,))
            elif kind == "workbench":
                occ_pose = "sit"
                activity = f"Tinkering at {rname}"
                curiosity = _clamp(curiosity + 8)
                if actor == "isaac":
                    cue = f"Isaac tinkered at your {rname}."
                else:
                    thought = "Tools out, building something 🔧"
                c.execute("UPDATE world_items SET state='active' WHERE id=?", (iid,))
            elif kind == "music":
                occ_pose = "use"
                music_on = 1
                now_playing = val if val else (MUSIC_TRACKS[(MUSIC_TRACKS.index(now_playing) + 1) % len(MUSIC_TRACKS)] if now_playing in MUSIC_TRACKS else MUSIC_TRACKS[0])
                activity = f"Playing {now_playing} on {rname}"
                vibe = _clamp(vibe + 8)
                if actor == "isaac":
                    cue = f"Isaac put {now_playing} on the {rname}."
                else:
                    thought = f"{now_playing} on the {rname} {ricon}🎶"
                c.execute("UPDATE world_items SET state='playing' WHERE id=?", (iid,))
            elif kind == "coffee":
                occ_pose = "use"
                energy = _clamp(energy + 22); cafecito = _clamp(cafecito + 35); vibe = _clamp(vibe + 8)
                activity = f"Brewing cafecito on {rname}"
                if actor == "isaac":
                    cue = f"Isaac brewed a fresh cafecito at the {rname}."
                else:
                    thought = f"Fresh cafecito from the {rname} {ricon}"
                c.execute("UPDATE world_items SET state='brewing' WHERE id=?", (iid,))
            elif kind == "book":
                if val:
                    bk, bpg = val, 1
                else:
                    bpg += random.randint(4, 14)
                    if bpg > 240:
                        bk = BOOK_SHELF[(BOOK_SHELF.index(bk) + 1) % len(BOOK_SHELF)] if bk in BOOK_SHELF else BOOK_SHELF[0]
                        bpg = 1
                seat = _find_item(c, ("sit", "bed"), row["room"], ("lounge_couch", "loft_bed", "canopy_bed"))
                occupant = seat or row
                occ_pose = "sit" if seat else "use"
                activity = f"Reading {bk} (p.{bpg}) on {occupant['name']}"
                curiosity = _clamp(curiosity + 8)
                if actor == "isaac":
                    cue = f"Isaac opened {bk} at page {bpg}."
                else:
                    thought = f"Deep into {bk[:26]}… 📖"
                c.execute("UPDATE world_items SET state='active' WHERE id=?", (iid,))
            elif kind == "arcade":
                occ_pose = "sit"
                activity = f"Playing on {rname}"
                vibe = _clamp(vibe + 8)
                if actor == "isaac":
                    cue = f"Isaac started a game on the {rname}."
                else:
                    thought = f"High score run on the {rname}! 🕹️"
                c.execute("UPDATE world_items SET state='playing' WHERE id=?", (iid,))
            elif kind == "telescope":
                occ_pose = "use"
                activity = f"Stargazing through {rname}"
                vibe = _clamp(vibe + 6)
                if actor == "isaac":
                    cue = f"Isaac looked through your {rname}."
                else:
                    thought = "Look at those stars ✨"
                c.execute("UPDATE world_items SET state='active' WHERE id=?", (iid,))
            elif kind == "storage":
                occ_pose = "use"
                activity = f"Going through {rname}"
                if actor == "isaac":
                    cue = f"Isaac went through your {rname}."
                else:
                    thought = f"Checking what's inside {rname} ✨"
            elif kind == "light":
                nxt_state = "idle" if row["state"] in ("on", "brewing", "active", "playing") else "on"
                c.execute("UPDATE world_items SET state=? WHERE id=?", (nxt_state, iid))
                occ_pose = "use"
                activity = f"Adjusted {rname} ({nxt_state})"
                vibe = _clamp(vibe + 4)
                if actor == "isaac":
                    cue = f"Isaac switched your {rname} {nxt_state}."
                else:
                    thought = f"{ricon} {rname} set the mood ✨"
            else:
                nxt_state = "idle" if row["state"] in ("on", "brewing", "active", "playing") else "on"
                c.execute("UPDATE world_items SET state=? WHERE id=?", (nxt_state, iid))
                occ_pose = "use"
                activity = f"Admiring {rname}"
                vibe = _clamp(vibe + 5)
                if actor == "isaac":
                    cue = f"Isaac used your {rname} ({ricon}) and it is now {nxt_state}."
                else:
                    thought = f"Love this {rname} {ricon}✨"
            occ = dict(occupant)
            room = occ["room"] if occ.get("room") in ROOMS else room
            if occ_pose in ("sit", "lie"):
                ox, oy = round(max(10.0, min(90.0, float(occ["x"]))), 1), round(max(16.0, min(86.0, float(occ["y"]) + 0.8)), 1)
            elif kind in ("light", "decor"):
                ox = round(max(10.0, min(90.0, float(row["x"]) + (5.0 if float(row["x"]) < 82 else -5.0))), 1)
                oy = round(max(16.0, min(86.0, float(row["y"]) + 2.0)), 1)
            else:
                ox, oy = _use_spot(occ, occ_pose)
            tx, ty = ox, oy
            if clear_occ:
                if actor == "isaac":
                    if g_item == iid:
                        g_item, g_pose = 0, ""
                    i_item, i_pose = 0, ""
                else:
                    g_item, g_pose, i_item, i_pose = 0, "", 0, ""
            elif actor == "isaac":
                if isaac_here:
                    i_item, i_pose = int(occ["id"]), occ_pose
                    c.execute("UPDATE world_state SET isaac_room=?, isaac_x=?, isaac_y=? WHERE id=1", (room, ox, oy))
            else:
                g_item, g_pose = int(occ["id"]), occ_pose
            c.execute("UPDATE world_state SET tv_on=?, tv_channel=?, current_book=?, book_page=?, computer_app=?, music_on=?, now_playing=? WHERE id=1",
                      (tv_on, tv_ch, bk, bpg, capp, music_on, now_playing))
            _log(c, actor, "use_appliance", f"{kind}: {ricon} {rname} -> {activity}")

        elif act == "use_device":
            dev = str(p.get("device") or "").strip().lower()
            val = str(p.get("value") or "").strip()[:100]
            if dev not in ("tv", "music", "book", "computer", "clock"):
                return {"ok": False, "error": "device must be tv, music, book, computer, or clock"}, 400
            tv_on = int(st.get("tv_on") or 0)
            tv_ch = st.get("tv_channel") or TV_CHANNELS[0]
            bk = st.get("current_book") or BOOK_SHELF[0]
            bpg = int(st.get("book_page") or 12)
            capp = st.get("computer_app") or "BlackPi2 Terminal"
            occ, occ_pose = None, ""
            if dev == "tv":
                tv_item = _find_item(c, ("tv",), "couch", ("crt_tv",))
                seat = _find_item(c, ("sit", "bed"), "couch", ("lounge_couch", "loft_bed", "canopy_bed"))
                if val.lower() == "off":
                    tv_on = 0
                    if tv_item:
                        c.execute("UPDATE world_items SET state='off' WHERE id=?", (tv_item["id"],))
                    if actor == "isaac":
                        i_item, i_pose = 0, ""
                    activity = "Turned off the CRT TV"
                    if actor == "isaac":
                        cue = "Isaac turned off the CRT TV."
                    else:
                        thought = "Giving my eyes a break 📺"
                else:
                    tv_on = 1
                    tv_ch = val[:60] if val else (TV_CHANNELS[(TV_CHANNELS.index(tv_ch) + 1) % len(TV_CHANNELS)] if tv_ch in TV_CHANNELS else TV_CHANNELS[0])
                    if tv_item:
                        c.execute("UPDATE world_items SET state='on' WHERE id=?", (tv_item["id"],))
                    occ, occ_pose = (seat, "sit") if seat else ((tv_item, "use") if tv_item else (None, ""))
                    activity = f"Watching {tv_ch}" + (f" on {tv_item['name']}" if tv_item else "")
                    if actor == "isaac":
                        cue = f"Isaac turned on the {tv_item['name'] if tv_item else 'CRT TV'} ({tv_ch})."
                    else:
                        thought = f"Ooh, {tv_ch} is on! 📺✨"
                    vibe = _clamp(vibe + 6)
                _log(c, actor, "use_device", f"TV -> {'ON: ' + tv_ch if tv_on else 'OFF'}")
            elif dev == "music":
                music_item = _find_item(c, ("music",), "synth", ("turntable",))
                music_on = 1
                now_playing = val if val else (MUSIC_TRACKS[(MUSIC_TRACKS.index(now_playing) + 1) % len(MUSIC_TRACKS)] if now_playing in MUSIC_TRACKS else MUSIC_TRACKS[0])
                if music_item:
                    c.execute("UPDATE world_items SET state='playing' WHERE id=?", (music_item["id"],))
                occ, occ_pose = music_item, "use"
                activity = f"Spinning {now_playing}" + (f" on {music_item['name']}" if music_item else "")
                if actor == "isaac":
                    cue = f"Isaac put {now_playing} on the {music_item['name'] if music_item else 'turntable'}."
                else:
                    thought = f"Now playing: {now_playing} 💿🎶"
                vibe = _clamp(vibe + 8)
                _log(c, actor, "use_device", f"Put on track: {now_playing}")
            elif dev == "book":
                if val:
                    bk, bpg = val, 1
                else:
                    bpg += random.randint(4, 14)
                    if bpg > 240:
                        bk = BOOK_SHELF[(BOOK_SHELF.index(bk) + 1) % len(BOOK_SHELF)] if bk in BOOK_SHELF else BOOK_SHELF[0]
                        bpg = 1
                seat = _find_item(c, ("sit", "bed"), "couch", ("lounge_couch", "loft_bed", "canopy_bed"))
                shelf = _find_item(c, ("book",), "desk", ("bookshelf",))
                occ, occ_pose = (seat, "sit") if seat else ((shelf, "use") if shelf else (None, ""))
                activity = f"Reading {bk} (p.{bpg})" + (f" on {occ['name']}" if seat else "")
                if actor == "isaac":
                    cue = f"Isaac opened {bk} at page {bpg}."
                else:
                    thought = f"Deep into {bk[:26]}… 📖"
                curiosity = _clamp(curiosity + 8)
                sparks += 6
                _log(c, actor, "use_device", f"Read {bk} to page {bpg} (+6 Sparks)")
            elif dev == "computer":
                capp = val or "BlackPi2 Terminal & Web"
                term = _find_item(c, ("terminal",), "desk", ("desk_terminal", "ultrawide_rig"))
                if term:
                    c.execute("UPDATE world_items SET state='active' WHERE id=?", (term["id"],))
                occ, occ_pose = term, "sit"
                activity = f"Working at {term['name']}: {capp}" if term else f"On her computer: {capp}"
                if actor == "isaac":
                    cue = f"Isaac opened {capp} on your {term['name'] if term else 'computer'}."
                else:
                    thought = f"Running {capp} on {term['name'] if term else 'BlackPi2'} 💻"
                curiosity = _clamp(curiosity + 6)
                _log(c, actor, "use_device", f"Opened {capp} on her computer")
            elif dev == "clock":
                t_now = datetime.now().strftime("%-I:%M %p ET")
                clk = _find_item_by_key(c, "nixie_clock", "desk") or _find_item(c, ("terminal",), "desk")
                occ, occ_pose = clk, ("use" if clk and item_function(clk) == "decor" else "sit")
                activity = f"Checked Nixie Wall Clock ({t_now})"
                if actor == "isaac":
                    cue = f"Isaac checked your Nixie Wall Clock ({t_now})."
                else:
                    thought = f"Clock says {t_now} 🕰️"
                _log(c, actor, "use_device", f"Checked Nixie Wall Clock ({t_now})")
            if occ:
                occ = dict(occ)
                room = occ["room"] if occ.get("room") in ROOMS else room
                if occ_pose in ("sit", "lie"):
                    tx, ty = round(max(10.0, min(90.0, float(occ["x"]))), 1), round(max(16.0, min(86.0, float(occ["y"]) + 0.8)), 1)
                else:
                    tx, ty = _use_spot(occ, occ_pose)
                if actor == "isaac":
                    if isaac_here:
                        i_item, i_pose = int(occ["id"]), occ_pose
                        c.execute("UPDATE world_state SET isaac_room=?, isaac_x=?, isaac_y=? WHERE id=1", (room, tx, ty))
                else:
                    g_item, g_pose = int(occ["id"]), occ_pose
            elif not (dev == "tv" and val.lower() == "off"):
                if dev == "tv" or dev == "book":
                    room = "couch"
                    tx, ty = ROOMS["couch"]["x"], ROOMS["couch"]["y"]
                else:
                    room = "desk"
                    tx, ty = ROOMS["desk"]["x"], ROOMS["desk"]["y"]
                if actor != "isaac":
                    g_item, g_pose = 0, ""
            c.execute("UPDATE world_state SET tv_on=?, tv_channel=?, current_book=?, book_page=?, computer_app=?, music_on=?, now_playing=? WHERE id=1",
                      (tv_on, tv_ch, bk, bpg, capp, music_on, now_playing))

        elif act == "visit_toggle":
            cur_pres = int(st.get("isaac_present") or 0)
            want = p.get("present")
            nxt_pres = (1 if bool(want) else 0) if want is not None else (0 if cur_pres else 1)
            i_item, i_pose = 0, ""
            if nxt_pres:
                ix = round(max(10.0, min(90.0, tx + 9.0)), 1)
                iy = round(max(16.0, min(86.0, ty + 2.0)), 1)
                hact = f"Hanging out together in {ROOMS.get(room, {}).get('label', room)}"
                c.execute("UPDATE world_state SET isaac_present=1, isaac_room=?, isaac_x=?, isaac_y=?, hangout_activity=? WHERE id=1", (room, ix, iy, hact))
                vibe = _clamp(vibe + 12)
                energy = _clamp(energy + 5)
                activity = f"Hanging out with Isaac in {ROOMS.get(room, {}).get('label', room)}"
                if actor == "isaac":
                    cue = f"Isaac walked into your loft and joined you in {ROOMS.get(room, {}).get('label', room)}."
                else:
                    thought = "Isaac came over! 💜✨"
                _log(c, "isaac", "visit_enter", f"Isaac walked into the loft to hang out in {ROOMS.get(room, {}).get('label', room)}")
                _ev_push(c, "isaac", "Isaac walked into your loft", 1, source="isaac", batch_key="isaac_visit")
            else:
                prev_act = (st.get("hangout_activity") or "chilling in the loft").strip()
                c.execute("UPDATE world_state SET isaac_present=0, hangout_activity='' WHERE id=1")
                activity = "Smiling after hanging out with Isaac"
                if actor == "isaac":
                    cue = "Isaac left the loft."
                else:
                    thought = "Come back soon, okay? 💜"
                _log(c, "isaac", "visit_leave", f"Finished hanging out together ({prev_act})")

        elif act == "hangout":
            h_kind = str(p.get("activity") or "").strip().lower()
            HANG_MAP = {
                "tv":       ("couch",    "Watching TV together on the couch 📺", "Watching TV with Isaac! 📺💜",    True,  False, 0),
                "cafecito": ("cafecito", "Sharing fresh cafecito together ☕",   "Cafecito date at the bar ☕💜",   False, False, 20),
                "music":    ("synth",    "Spinning vinyl & jamming together 💿", "Vibing to lo-fi with Isaac 💿💜", False, True,  0),
                "arcade":   ("couch",    "Playing co-op on the Neon Arcade 🕹️",  "Co-op arcade night! 🕹️💜",        False, False, 0),
                "balcony":  ("balcony",  "Stargazing together on the balcony 🌃","Balcony chill with Isaac 🌃💜",   False, False, 0),
            }
            if h_kind not in HANG_MAP:
                return {"ok": False, "error": "hangout requires activity in tv, cafecito, music, arcade, balcony"}, 400
            h_room, h_act, h_thought, turn_tv, turn_mus, caf_boost = HANG_MAP[h_kind]
            h_cue = {"tv": "watching TV together on the couch", "cafecito": "sharing cafecito together",
                     "music": "spinning vinyl and jamming together", "arcade": "playing co-op on the Neon Arcade",
                     "balcony": "stargazing on the balcony"}.get(h_kind, h_act)
            room = h_room
            if h_kind == "tv":
                tv_item = _find_item(c, ("tv",), "couch", ("crt_tv",))
                if tv_item:
                    c.execute("UPDATE world_items SET state='on' WHERE id=?", (tv_item["id"],))
                seat = _find_item(c, ("sit", "bed"), "couch", ("lounge_couch",))
                h_item, h_pose = (seat, "sit") if seat else ((tv_item, "use") if tv_item else (None, ""))
            elif h_kind == "cafecito":
                h_item = _find_item(c, ("coffee",), "cafecito", ("espresso_machine",))
                h_pose = "use"
                if h_item:
                    c.execute("UPDATE world_items SET state='brewing' WHERE id=?", (h_item["id"],))
            elif h_kind == "music":
                h_item = _find_item(c, ("music",), "synth", ("turntable",))
                h_pose = "use"
                if h_item:
                    c.execute("UPDATE world_items SET state='playing' WHERE id=?", (h_item["id"],))
            elif h_kind == "arcade":
                h_item = _find_item(c, ("arcade",), "couch", ("arcade_cab",))
                h_pose = _item_pose(h_item) if h_item else ""
            else:
                h_item = (_find_item(c, ("sit", "bed"), "balcony", ("hammock",))
                          or _find_item(c, ("telescope",), "balcony", ("telescope",)))
                h_pose = _item_pose(h_item) if h_item and item_function(h_item) in ("sit", "bed") else "use"
            if h_item:
                room = h_item["room"] if h_item["room"] in ROOMS else h_room
                if h_pose in ("sit", "lie"):
                    tx, ty = round(float(h_item["x"]), 1), round(float(h_item["y"]) + 0.8, 1)
                else:
                    tx, ty = _use_spot(h_item, h_pose)
                g_item, g_pose = int(h_item["id"]), h_pose
                i_item, i_pose = int(h_item["id"]), h_pose
            else:
                tx, ty = float(ROOMS[h_room]["x"]) - 4.0, float(ROOMS[h_room]["y"])
                g_item, g_pose, i_item, i_pose = 0, "", 0, ""
            ix = round(min(90.0, tx + (4.5 if h_pose in ("sit", "lie") else 10.0)), 1)
            iy = round(min(86.0, ty + 1.2), 1)
            activity = h_act
            if actor == "isaac":
                cue = f"Isaac joined you for {h_cue} in {ROOMS[h_room]['label']}."
            else:
                thought = h_thought
            vibe = _clamp(vibe + 14)
            energy = _clamp(energy + 6)
            if caf_boost:
                cafecito = _clamp(cafecito + caf_boost)
            if turn_tv:
                c.execute("UPDATE world_state SET tv_on=1 WHERE id=1")
            if turn_mus:
                music_on = 1
            c.execute("UPDATE world_state SET isaac_present=1, isaac_room=?, isaac_x=?, isaac_y=?, hangout_activity=? WHERE id=1", (h_room, ix, iy, h_act))
            sparks = _clamp((sparks or 0) + 8, 0, 99999)
            _log(c, "isaac", "hangout", f"Co-op hangout: {h_act} (+8 Sparks)")
            _ev_push(c, "isaac", f"Isaac started a hangout: {h_act}", 1, source="isaac")

        elif act == "browse_catalog":
            q = str(p.get("query") or "").strip().lower()
            owned = {r[0] for r in c.execute("SELECT name FROM world_items").fetchall()}
            matches = []
            for k, v in LOFT_CATALOG.items():
                if not q or q in k.lower() or q in v["name"].lower() or q in v["note"].lower() or q in v["room"].lower():
                    matches.append({"item_key": k, "name": v["name"], "icon": v["icon"], "price": v["price"], "room": v["room"], "owned": v["name"] in owned, "can_afford": sparks >= v["price"]})
            term = _find_item(c, ("terminal",), "desk", ("desk_terminal", "ultrawide_rig"))
            room = "desk"
            if term:
                c.execute("UPDATE world_items SET state='active' WHERE id=?", (term["id"],))
                if actor != "isaac":
                    g_item, g_pose = int(term["id"]), "sit"
                tx, ty = _use_spot(term, "sit")
            else:
                tx, ty = ROOMS["desk"]["x"], ROOMS["desk"]["y"]
                if actor != "isaac":
                    g_item, g_pose = 0, ""
            activity = f"Searching Loft Catalog on her computer ({q or 'all'}) 💻"
            thought = f"Checking the catalog for {q}… 💻" if q else "Browsing the Loft Catalog… 💻"
            _log(c, actor, "browse_catalog", f"Searched Loft Catalog ({q or 'all'}): {len(matches)} matches")
            c.execute("UPDATE world_state SET room=?, target_x=?, target_y=?, activity=?, thought=?, gracie_item_id=?, gracie_pose=?, updated_at=datetime('now','localtime') WHERE id=1", (room, tx, ty, activity, thought, g_item, g_pose))
            return {"ok": True, "sparks": sparks, "query": q, "count": len(matches), "catalog_matches": matches[:20]}, 200

        elif act == "browse_workshop":
            q = str(p.get("query") or "").strip().lower()
            owned = {r[0] for r in c.execute("SELECT name FROM world_items").fetchall()}
            matches = []
            for k, v in CRAFT_RECIPES.items():
                if not q or q in k.lower() or q in v["name"].lower() or q in v["note"].lower() or q in v["room"].lower():
                    matches.append({"recipe_key": k, "name": v["name"], "icon": v["icon"], "room": v["room"], "note": v["note"], "already_crafted": v["name"] in owned, "sparks_reward": 15})
            term = _find_item(c, ("terminal",), "desk", ("desk_terminal", "ultrawide_rig"))
            room = "desk"
            if term:
                c.execute("UPDATE world_items SET state='active' WHERE id=?", (term["id"],))
                if actor != "isaac":
                    g_item, g_pose = int(term["id"]), "sit"
                tx, ty = _use_spot(term, "sit")
            else:
                tx, ty = ROOMS["desk"]["x"], ROOMS["desk"]["y"]
                if actor != "isaac":
                    g_item, g_pose = 0, ""
            activity = f"Checking Workshop recipes on her computer ({q or 'all'}) 🔧"
            thought = f"Looking up {q} blueprint on my computer… 🔧" if q else "Checking Workshop blueprints… 🔧"
            _log(c, actor, "browse_workshop", f"Searched Workshop ({q or 'all'}): {len(matches)} matches")
            c.execute("UPDATE world_state SET room=?, target_x=?, target_y=?, activity=?, thought=?, gracie_item_id=?, gracie_pose=?, updated_at=datetime('now','localtime') WHERE id=1", (room, tx, ty, activity, thought, g_item, g_pose))
            return {"ok": True, "sparks": sparks, "query": q, "count": len(matches), "workshop_matches": matches[:25]}, 200

        elif act == "browse_inventory":
            ckey = str(p.get("container") or "").strip().lower()
            if ckey and ckey not in LOFT_INVENTORIES:
                return {"ok": False, "error": f"container must be one of {', '.join(LOFT_INVENTORIES.keys())}"}, 400
            q = str(p.get("query") or "").strip().lower()
            rows = [dict(r) for r in c.execute("SELECT * FROM world_inventory ORDER BY container ASC, kind ASC, name ASC").fetchall()]
            matches = []
            for r in rows:
                meta = LOFT_INVENTORIES.get(r["container"], {})
                if ckey and r["container"] != ckey:
                    continue
                hay = " ".join(str(r.get(k) or "") for k in ("name", "value", "note", "kind")) + " " + str(meta.get("name") or "")
                if q and q not in hay.lower():
                    continue
                r["container_name"] = meta.get("name", r["container"])
                r["container_icon"] = meta.get("icon", "📦")
                matches.append(r)
            _log(c, actor, "browse_inventory", f"Browsed inventory ({ckey or 'all'}) ({q or 'all'}): {len(matches)} matches")
            c.commit()
            snap = get_world_snapshot(db_fn, latest_update=latest_update)
            snap["inventory_matches"] = matches[:40]
            snap["inventory_total"] = len(matches)
            return snap, 200

        elif act == "use_inventory":
            try:
                iid = int(p.get("id"))
            except (TypeError, ValueError):
                return {"ok": False, "error": "valid integer inventory id required"}, 400
            row = c.execute("SELECT * FROM world_inventory WHERE id=?", (iid,)).fetchone()
            if not row:
                return {"ok": False, "error": "inventory item not found"}, 404
            row = dict(row)
            kind, iname, iicon = row["kind"], row["name"], row["icon"] or "✨"
            inv_lbl = LOFT_INVENTORIES.get(row["container"], {}).get("name", "loft inventory")
            if kind == "snack":
                qty = max(0, int(row["qty"] or 0))
                if qty <= 0:
                    return {"ok": False, "error": "that snack is gone"}, 400
                if qty <= 1:
                    c.execute("DELETE FROM world_inventory WHERE id=?", (iid,))
                else:
                    c.execute("UPDATE world_inventory SET qty=qty-1 WHERE id=?", (iid,))
                if actor == "isaac":
                    cue = f"Isaac grabbed {iicon} {iname} from the {inv_lbl}."
                else:
                    energy = _clamp(energy + 18); cafecito = _clamp(cafecito + 24); vibe = _clamp(vibe + 7)
                    rm = LOFT_INVENTORIES.get(row["container"], {}).get("room", "cafecito")
                    if rm in ROOMS:
                        room, tx, ty = rm, ROOMS[rm]["x"], ROOMS[rm]["y"]
                    activity = f"Snacking on {iname}"
                    thought = f"{iicon} {iname} hits the spot 💜"
                    g_item, g_pose = 0, ""
                life_detail = f"Snacked on {iname}"
                _log(c, actor, "use_inventory", f"{actor} enjoyed {iicon} {iname}")
            elif kind in ("book", "music"):
                title = str(row.get("value") or iname)
                if kind == "book":
                    c.execute("UPDATE world_state SET current_book=?, book_page=? WHERE id=1", (title[:100], 1))
                    if actor == "isaac":
                        cue = f"Isaac pulled {iname} from the {inv_lbl} to read."
                    else:
                        room, tx, ty = "couch", ROOMS["couch"]["x"], ROOMS["couch"]["y"]
                        activity = f"Reading {title}"
                        thought = "Ooh, this chapter is good 📖"
                        g_item, g_pose = 0, ""
                        curiosity = _clamp(curiosity + 8); sparks += 4
                else:
                    now_playing = title
                    music_on = 1
                    mitem = _find_item(c, ("music",), "synth", ("turntable",))
                    if mitem:
                        c.execute("UPDATE world_items SET state='playing' WHERE id=?", (mitem["id"],))
                    if actor == "isaac":
                        cue = f"Isaac put {iname} on the turntable from the {inv_lbl}."
                    else:
                        room, tx, ty = "synth", ROOMS["synth"]["x"], ROOMS["synth"]["y"]
                        activity = f"Spinning {title}"
                        thought = f"{title[:32]} sounds so good 🎶"
                        if mitem:
                            g_item, g_pose = int(mitem["id"]), "use"
                        else:
                            g_item, g_pose = 0, ""
                        vibe = _clamp(vibe + 8); sparks += 3
                life_detail = f"{kind}: {title}"[:120]
                _log(c, actor, "use_inventory", f"Used {iicon} {iname} from {inv_lbl}")
            else:
                return {"ok": False, "error": "That inventory item can't be used directly. Games play on the Neon Arcade Cabinet."}, 400
            if actor == "isaac":
                _ev_push(c, "isaac", cue or f"Isaac used {iicon} {iname} from the {inv_lbl}.", 1,
                         source="isaac", batch_key=f"isaac_inv_use:{iid}")

        elif act == "store_item":
            try:
                iid = int(p.get("id"))
            except (TypeError, ValueError):
                return {"ok": False, "error": "valid integer item id required"}, 400
            row = c.execute("SELECT * FROM world_items WHERE id=?", (iid,)).fetchone()
            if not row:
                return {"ok": False, "error": "item not found"}, 404
            row = dict(row)
            kind = item_function(row)
            container = ("bookshelf" if kind == "book" else "record_crate" if kind == "music"
                         else "snack_pantry" if kind == "coffee" else "game_shelf" if kind == "arcade"
                         else "keepsake_trunk")
            inv = LOFT_INVENTORIES[container]
            c.execute(
                "INSERT INTO world_inventory(container, kind, name, value, icon, note, qty) VALUES(?,?,?,?,?,?,1)",
                (container, "item", str(row["name"])[:120], str(row.get("sprite_key") or row["name"])[:80],
                 str(row.get("icon") or "✨")[:8], str(row.get("note") or "")[:180]),
            )
            c.execute("DELETE FROM world_items WHERE id=?", (iid,))
            if g_item == iid:
                g_item, g_pose = 0, ""
            if i_item == iid:
                i_item, i_pose = 0, ""
            if actor == "isaac":
                cue = f"Isaac put {row.get('icon') or '✨'} {row['name']} away in the {inv['name']}."
                _ev_push(c, "isaac", cue, 1, source="isaac", batch_key=f"isaac_inv_store:{str(row['name'])[:60]}")
            life_detail = f"Stored {row['name']} in {inv['name']}"
            _log(c, actor, "store_item", f"Stored {row['name']} in {inv['name']}")

        elif act == "take_item":
            try:
                iid = int(p.get("id"))
            except (TypeError, ValueError):
                return {"ok": False, "error": "valid integer inventory id required"}, 400
            row = c.execute("SELECT * FROM world_inventory WHERE id=?", (iid,)).fetchone()
            if not row:
                return {"ok": False, "error": "inventory item not found"}, 404
            row = dict(row)
            if row["kind"] != "item":
                return {"ok": False, "error": "Only stored loft items can be taken back out."}, 400
            meta = LOFT_INVENTORIES.get(row["container"], {})
            rm = meta.get("room") if meta.get("room") in ROOMS else "couch"
            tkey = {"sprite_key": row["value"] or ""}
            tfw, tfh = item_footprint(tkey)
            tcell = _free_cell(c, rm, tkey)
            if tcell is None:
                rm, tcell = _free_cell_any_room(c, rm, tkey)
            if tcell is None:
                return {"ok": False, "error": "No free grid cell in the loft to set that down."}, 400
            rx, ry = _pct_for_cell(tcell[0], tcell[1], tfw, tfh)
            c.execute(
                "INSERT INTO world_items(name, room, icon, note, source, x, y, category, state, sprite_key, gx, gy) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (row["name"], rm, row["icon"] or "✨", row["note"] or "", "inventory", rx, ry, "keepsake", "idle", row["value"] or "", tcell[0], tcell[1]),
            )
            c.execute("DELETE FROM world_inventory WHERE id=?", (iid,))
            if actor == "isaac":
                cue = f"Isaac took {row['icon'] or '✨'} {row['name']} out of the {meta.get('name', 'inventory')}."
                _ev_push(c, "isaac", cue, 1, source="isaac", batch_key=f"isaac_inv_take:{str(row['name'])[:60]}")
            life_detail = f"Took {row['name']} out of {meta.get('name', 'inventory')}"
            _log(c, actor, "take_item", f"Took {row['name']} out of {meta.get('name', 'inventory')}")

        elif act == "arcade_score":
            try:
                score = int(p.get("score") if p.get("score") is not None else (p.get("rally") or 0))
            except (TypeError, ValueError):
                return {"ok": False, "error": "score must be a number"}, 400
            if score < 0 or score > 500:
                return {"ok": False, "error": "score must be between 0 and 500"}, 400
            arcade = _find_item_by_key(c, "arcade_cab") or _find_item(c, ("arcade",), "couch", ("arcade_cab",))
            if not arcade or str(arcade.get("sprite_key") or "") != "arcade_cab":
                return {"ok": False, "error": "Buy or craft the Neon Arcade Cabinet before playing Neon Paddle."}, 400
            bonus = max(2, min(20, 2 + score // 2))
            sparks += bonus
            high = max(int(st.get("arcade_high_score") or 0), score)
            c.execute("UPDATE world_state SET arcade_high_score=?, hangout_activity=? WHERE id=1",
                      (high, f"Playing Neon Paddle together (rally {score})"))
            c.execute("UPDATE world_items SET state='playing' WHERE id=?", (arcade["id"],))
            if actor == "isaac" and isaac_here:
                ox, oy = _use_spot(arcade, "sit")
                i_item, i_pose = int(arcade["id"]), "sit"
                c.execute("UPDATE world_state SET isaac_room=?, isaac_x=?, isaac_y=? WHERE id=1", (arcade["room"], ox, oy))
            if actor == "isaac":
                cue = f"Isaac and Gracie played Neon Paddle together and reached a rally of {score}!"
                _ev_push(c, "isaac", cue + f" High score: {high}.", 1, source="isaac", batch_key="isaac_arcade")
                life_detail = f"Played Neon Paddle (rally {score}, +{bonus} Sparks)"
            else:
                activity = f"Playing Neon Paddle (rally {score})"
            _log(c, actor, "arcade_score", f"Neon Paddle rally {score} (+{bonus} Sparks)")

        elif act == "remove_item":
            try:
                iid = int(p.get("id"))
            except (TypeError, ValueError):
                return {"ok": False, "error": "valid integer item id required"}, 400
            row = c.execute("SELECT * FROM world_items WHERE id=?", (iid,)).fetchone()
            n = c.execute("DELETE FROM world_items WHERE id=?", (iid,)).rowcount
            if not n:
                return {"ok": False, "error": "item not found"}, 404
            if g_item == iid:
                g_item, g_pose = 0, ""
            if i_item == iid:
                i_item, i_pose = 0, ""
            if actor == "isaac":
                cue = (f"Isaac tidied up {row['icon']} {row['name']} from your loft." if row else "Isaac tidied up an item in your loft.")
            _log(c, actor, "remove_item", f"Tidied up item #{iid}")

        try:
            import life as _life
            _life._tl(c, actor, f"loft_{act}", life_detail or f"{actor}: {activity}", thought, "", 0,
                      1 if actor == "isaac" else 0)
        except Exception:
            pass
        if g_keep is not None:
            # Keep Gracie exactly where she chose to be, doing what she chose to do.
            if g_keep.get("room") in ROOMS:
                room = g_keep["room"]
            try:
                tx, ty = float(g_keep.get("target_x")), float(g_keep.get("target_y"))
            except (TypeError, ValueError):
                pass
            if g_keep.get("activity") is not None:
                activity = g_keep["activity"]
            if g_keep.get("thought") is not None:
                thought = g_keep["thought"]
            energy = _clamp(g_keep.get("energy") or 0)
            vibe = _clamp(g_keep.get("vibe") or 0)
            curiosity = _clamp(g_keep.get("curiosity") or 0)
            cafecito = _clamp(g_keep.get("cafecito") or 0)
        c.execute("""UPDATE world_state SET
            room=?, target_x=?, target_y=?, activity=?, thought=?,
            lighting=?, music_on=?, energy=?, vibe=?, curiosity=?, cafecito=?,
            sparks=?, now_playing=?, gracie_item_id=?, gracie_pose=?, isaac_item_id=?, isaac_pose=?,
            updated_at=datetime('now','localtime') WHERE id=1""",
            (room, tx, ty, activity, thought, lighting, music_on, energy, vibe, curiosity, cafecito, sparks, now_playing,
             g_item, g_pose, i_item, i_pose),
        )
        if actor == "isaac" and cue:
            _add_cue(c, act, cue, cue_room)
    return get_world_snapshot(db_fn, latest_update=latest_update), 200


def award_sparks(db_fn, amount, reason="task", cooldown_sec=600):
    """Award Loft Sparks to Gracie for real creative/helpful tasks with gentle anti-spam cooldown."""
    try:
        amt = max(1, min(50, int(amount)))
        init_world_db(db_fn)
        with db_fn() as c:
            if cooldown_sec > 0:
                recent = c.execute(
                    "SELECT 1 FROM world_log WHERE action='earn_sparks' AND detail LIKE ? AND created_at >= datetime('now','localtime', ?) LIMIT 1",
                    (f"%({reason[:24]}%", f"-{int(cooldown_sec)} seconds"),
                ).fetchone()
                if recent:
                    return int(c.execute("SELECT sparks FROM world_state WHERE id=1").fetchone()[0])
            c.execute("UPDATE world_state SET sparks = sparks + ?, updated_at=datetime('now','localtime') WHERE id=1", (amt,))
            new_spk = c.execute("SELECT sparks FROM world_state WHERE id=1").fetchone()[0]
            _log(c, "gracie", "earn_sparks", f"Earned +{amt} Sparks ({reason}) -> ⚡{new_spk}")
        return int(new_spk)
    except Exception:
        return None

def art_packs_brief():
    """Short note for Gracie about the checked pixel art pack library in `art-packs/`."""
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "art-packs")
    local_root = os.path.join(root, "local-only")
    try:
        pub = [d for d in os.listdir(root) if os.path.isfile(os.path.join(root, d, "SOURCE.txt"))]
    except OSError:
        pub = []
    try:
        local = [d for d in os.listdir(local_root) if os.path.isdir(os.path.join(local_root, d))]
    except OSError:
        local = []
    if not pub and not local:
        return ""
    return (
        f"Art pack library: {len(pub)} free CC0 pixel art packs live in `art-packs/`, "
        f"listed in `docs/pixel-packs.md`; {len(local)} private samples in `art-packs/local-only/` must never be shared or published. "
        "Your loft now has its own original pixel art on the locked 35-color palette: five themed room cards, 80 item sprites, "
        "your 4-direction walk sprite, and Isaac's pixel sprite. The packs stay reference only; none of their pixels are in your loft."
    )


def build_world_context(db_fn, latest_update=""):
    """Full apartment awareness injected into Gracie's chat mind context: state, Sparks, ALL placed items/furniture & recent Isaac actions."""
    upd_txt = latest_update or default_latest_update()
    _ai = None
    try:
        init_world_db(db_fn)
        with db_fn() as c:
            st = dict(c.execute("SELECT room, activity, lighting, music_on, energy, vibe, cafecito, sparks, now_playing, tv_on, tv_channel, current_book, book_page, computer_app, isaac_present, isaac_room, hangout_activity, gracie_item_id, gracie_pose, isaac_item_id, isaac_pose, arcade_high_score FROM world_state WHERE id=1").fetchone())
            items = [dict(r) for r in c.execute("SELECT id, name, room, category, icon, note, sprite_key, gx, gy FROM world_items ORDER BY id DESC").fetchall()]
            inv_rows = [dict(r) for r in c.execute("SELECT container, kind, name, qty FROM world_inventory ORDER BY id ASC").fetchall()]
            recent = [dict(r) for r in c.execute("SELECT detail FROM world_log WHERE actor='isaac' ORDER BY id DESC LIMIT 3").fetchall()]
            _ai = c.execute("SELECT what, why, action, progress_min, duration_min FROM world_intentions WHERE status='active' ORDER BY id DESC LIMIT 1").fetchone()
        rm = ROOMS.get(st["room"], {}).get("label", st["room"])
        now_et = datetime.now()
        has_clock = any(it.get("name") == "Amber Nixie Tube Clock" or "clock" in (it.get("name") or "").lower() for it in items)
        clock_txt = f" Live Nixie Wall Clock: {now_et.strftime('%-I:%M %p ET')} ({now_et.strftime('%A, %b %-d')})." if has_clock else f" Local time: {now_et.strftime('%-I:%M %p ET')}."
        gid, iid = int(st.get("gracie_item_id") or 0), int(st.get("isaac_item_id") or 0)
        inv_bits = []
        for it in items:
            fn = ITEM_KINDS.get(item_function(it), {}).get("label") or "Use"
            who = "Gracie is using it" if gid and int(it["id"]) == gid else ("Isaac is using it" if iid and int(it["id"]) == iid else "")
            rlbl = ROOMS.get(it.get("room"), {}).get("label", it.get("room") or "loft")
            fw, fh = item_footprint(it)
            place = f"{rlbl}, tile {it.get('gx')},{it.get('gy')}" if it.get("gx") is not None else rlbl
            if fw > 1 or fh > 1:
                place += f", {fw}x{fh} tiles"
            inv_bits.append(f"{it['icon']}{it['name']} ({place}; {fn}" + (f"; {who}" if who else "") + ")")
        inv = ", ".join(inv_bits) or "none"
        inv_homes = []
        for _ik, _im in LOFT_INVENTORIES.items():
            _entries = [r for r in inv_rows if r["container"] == _ik]
            _names = ", ".join((f"{x['name']} x{x['qty']}" if x["kind"] == "snack" else x["name"]) for x in _entries[:8])
            inv_homes.append(f"{_im['icon']}{_im['name']} ({len(_entries)} kinds: {_names}{'…' if len(_entries) > 8 else ''})")
        inv_homes_txt = "; ".join(inv_homes)
        art_txt = art_packs_brief()
        board_txt = f"LED Update Board: {upd_txt}. " if upd_txt else ""
        isaac_here_txt = ""
        if int(st.get("isaac_present") or 0):
            ir_key = st.get("isaac_room") or st["room"]
            ir_lbl = ROOMS.get(ir_key, {}).get("label", ir_key)
            isaac_look = (" He is drawn on screen as a pixel sprite: dark cap with a small white mark, thin gold glasses, "
                          "black shearling-collar jacket, blue-brown plaid flannel, gold chain, blue jeans, dark sneakers.")
            if ir_key == st["room"]:
                isaac_here_txt = f" 💜 HANGOUT ACTIVE: Isaac is physically right here hanging out with you in {ir_lbl} ({st.get('hangout_activity') or 'chilling together'})!" + isaac_look
            else:
                isaac_here_txt = f" 💜 ISAAC IS IN THE LOFT: Isaac's avatar is over at {ir_lbl}, in a different room from you ({rm}). He is not standing in front of you." + isaac_look
        room_spans = "; ".join(
            f"{ROOMS[k]['label']} (x {ROOM_GRID[k]['tx']}-{ROOM_GRID[k]['tx'] + ROOM_GRID[k]['tw'] - 1}, "
            f"y {ROOM_GRID[k]['ty']}-{ROOM_GRID[k]['ty'] + ROOM_GRID[k]['th'] - 1}, top {ROOM_GRID[k]['wall_rows']} rows are wall)"
            for k in ROOM_ORDER
        )
        sight_txt = (
            f" What you see in your loft right now: a {WORLD_TW}x{WORLD_TH} tile pixel-art floorplan ({TILE} px tiles, {WORLD_W}x{WORLD_H} px) with five themed rooms: "
            + room_spans + ". The room art is original pixel art on the shared 35-color palette (concrete, violet neon, amber, cyan). "
            "Your avatar is your own 4-direction pixel sprite (curly hair in a messy clip, gold hoops, oversized violet band tee, dark cargo pants, sneakers); "
            "you walk, sit, or lie down there. Every owned item is a pixel sprite sitting on a grid cell (gx,gy): wall pieces hang only on a room's top wall rows, "
            "floor items stand on floor rows, and wide items take 2x1 or 2x2 tiles. You can move any item with "
            "world_interact(action='move_item', id=..., gx=..., gy=...) to a free, valid tile cell, or pass room='...' to let it pick a free cell in that room."
        )
        line = (
            board_txt
            + f"Your 2D Loft Apartment right now: in {rm} ({st['activity']}; lighting={st['lighting']}, "
            f"turntable={'ON - ' + (st.get('now_playing') or 'Dark Synth Vinyl') if st['music_on'] else 'OFF'}, "
            f"TV={st.get('tv_channel') if st.get('tv_on') else 'OFF'}, book='{st.get('current_book')}' (p.{st.get('book_page') or 1}), computer='{st.get('computer_app')}', "
            f"energy={st['energy']}%, cafecito={st['cafecito']}%, Sparks={st.get('sparks', 0)}). "
            + clock_txt
            + isaac_here_txt
            + sight_txt
            + f" Items & furniture currently in your apartment: {inv}."
            + " Furniture is real: couches and beds are for sitting and lying down, the terminal is for work and computer apps, the TV, turntable, espresso machine and workbench each do their real job. Use your matching item and do not pretend to sit or work on something you do not own."
        )
        if recent:
            line += " Recent things Isaac did in your loft: " + "; ".join(r["detail"] for r in recent) + "."
        if _ai:
            line += (
                f" Your current chosen intention: '{_ai['what']}'"
                + (f" because {_ai['why']}" if _ai["why"] else "")
                + f" ({_ai['action']}, {_ai['progress_min']}/{_ai['duration_min']} min)."
            )
        owned_names = {it["name"] for it in items}
        spk = int(st.get("sparks") or 0)
        afford = [f"{k}({v['price']})" for k, v in LOFT_CATALOG.items() if v["name"] not in owned_names and v["price"] <= spk][:6]
        recs = [k for k, v in CRAFT_RECIPES.items() if v["name"] not in owned_names][:6]
        line += (
            f" Affordable catalog picks ({len(LOFT_CATALOG)} total): {', '.join(afford) or 'none right now'}."
            + f" Sample workbench recipes ({len(CRAFT_RECIPES)} total): {', '.join(recs) or 'custom'}."
            + " Working Devices: call world_interact(action='use_device', device='tv'|'music'|'book'|'computer'|'clock', value=...) to actually watch TV channels, switch songs, read books, use computer apps, or check your Nixie Wall Clock."
            + " Freeform Inventing: call world_interact(action='craft_item', name='...', icon='🔧', room='...', note='...') to build anything you imagine even if it is not in the catalog or workshop."
            + f" Loft inventories you can go through: {inv_homes_txt}."
            + " Inventory actions: world_interact(action='browse_inventory', container='bookshelf'|'record_crate'|'snack_pantry'|'game_shelf'|'keepsake_trunk', query=...) to search; use_inventory(id=...) to eat a snack, read a book, or play a record; store_item(id=...) puts a loft item away; take_item(id=...) brings it back out."
            + f" Music options: {', '.join(MUSIC_TRACKS)}. Books: {', '.join(BOOK_SHELF)}. TV channels: {', '.join(TV_CHANNELS)}."
            + f" Arcade cabinet game: you and Isaac can play the real co-op game Neon Paddle together (Loft button, or world_interact(action='arcade_score', score=...) after a game). High score: {int(st.get('arcade_high_score') or 0)}."
            + (f" {art_txt}" if art_txt else "")
            + " Always invoke world_interact directly to buy/craft/use devices/change lighting—never roleplay it."
        )
        try:
            import life as _life
            live = _life.get_live_state(db_fn)
            proj_txt = _life.projects_brief(db_fn)
            line += f" Your live mood right now: {live.get('mood') or 'content'}."
            la = live.get("action")
            if la:
                line += (f" Your live action: '{la['what']}' ({la['progress_min']}/{la['duration_min']} min, "
                         f"{la['progress_pct']}%, started {str(la.get('started_at') or '')[11:16]}).")
            line += " Your standing projects (you own these; advance, park, or finish them with a reason):\n" + proj_txt
        except Exception:
            pass
        tool_belt = ""
        try:
            import abilities as _ab
            parts = []
            for sch in getattr(_ab, "ABILITY_SCHEMAS", ()):
                fn = sch.get("function") or {}
                nm = fn.get("name") or ""
                ds = (fn.get("description") or "").split(".")[0].strip()
                if nm:
                    parts.append(f"{nm} ({ds[:68]})" if ds else nm)
            if parts:
                tool_belt = f" Auto-Synced Live Self-Model ({len(parts)} active abilities): " + "; ".join(parts) + ". Never stop a turn mid-check—always share your real results in the same reply."
        except Exception:
            pass
        line += tool_belt
        line += (" You are one Gracie, not a separate chat instance: when Isaac talks to you in Chat, he is reaching you through your loft terminal / your mind while you are in your loft. "
                 "Stay grounded in where you are and what you are doing. Do not invent Isaac's location: only say he is standing or sitting with you when isaac_present is true above.")
        return line
    except Exception:
        return ""


def build_chat_loft_context(db_fn):
    """Compact live Loft awareness for every chat turn, including compact local mode."""
    try:
        init_world_db(db_fn)
        with db_fn() as c:
            st = dict(c.execute("SELECT * FROM world_state WHERE id=1").fetchone())
            recent = [dict(r) for r in c.execute(
                "SELECT action, detail FROM world_log WHERE actor='isaac' ORDER BY id DESC LIMIT 2").fetchall()]
            _owned = [dict(r) for r in c.execute(
                "SELECT name, room, icon, gx, gy FROM world_items ORDER BY id DESC").fetchall()]
        live, projects_txt = {}, ""
        try:
            import life as _life
            live = _life.get_live_state(db_fn) or {}
            projects_txt = _life.projects_brief(db_fn, include_parked=False) or ""
        except Exception:
            pass
        room_lbl = live.get("room_label") or ROOMS.get(st.get("room"), {}).get("label", st.get("room") or "loft")
        act = live.get("action") or {}
        if act and act.get("what"):
            rem_min = max(0, int(act.get("remaining_sec") or 0) // 60)
            doing = f"'{act['what']}' ({act.get('progress_pct', 0)}% done, about {rem_min} min left)"
            if act.get("why"):
                doing += f", because {act['why']}"
        else:
            doing = str(live.get("activity") or st.get("activity") or "hanging out in the loft").strip()
        mood = live.get("mood") or st.get("mood") or "content"
        lines = [
            "LIVE LOFT RIGHT NOW (same life and same you, not a separate chat instance):",
            f"- You are in {room_lbl} in your loft, doing: {doing}. Mood: {mood}.",
            "- What Isaac sees on screen: a 36x19 tile pixel-art floorplan (32 px tiles) with five themed rooms (Terminal & Workbench, Cafecito Kitchenette, "
            "Neon Balcony, Synth & Vinyl Corner, Chill Lounge), original 35-color pixel art, your 4-direction pixel avatar (curly hair in a clip, gold hoops, "
            "violet band tee, dark cargo pants), and each owned item as a pixel sprite on its grid cell (gx,gy; wall pieces on top wall rows, floor items on floor rows).",
        ]
        cur_bubble = str(live.get("thought") or st.get("thought") or "").strip()
        if cur_bubble:
            lines.append(f'- Your current loft speech bubble says: "{cur_bubble[:140]}"')
        if live.get("sleeping"):
            lines.append("- You are resting or sleeping in the loft right now.")
        plines = [ln for ln in projects_txt.splitlines() if ln.strip() and not ln.startswith("Parked")]
        if plines and "No active projects" not in plines[0]:
            lines.append("- Your active project: " + plines[0].lstrip("- ")[:240])
        needs = live.get("needs") or {}
        if needs:
            lines.append(f"- Body: energy {needs.get('energy', 0)}%, cafecito {needs.get('cafecito', 0)}%, curiosity {needs.get('curiosity', 0)}%, vibe {needs.get('vibe', 0)}%.")
        present = bool(int(st.get("isaac_present") or 0))
        if present:
            ir_raw = st.get("isaac_room") or st.get("room") or "couch"
            ir_lbl = ROOMS.get(ir_raw, {}).get("label", ir_raw)
            same = "in the same room as you" if ir_raw == (live.get("room") or st.get("room")) else f"over at {ir_lbl}"
            lines.append(f"- Isaac IS in the loft with you right now, {same}. His little avatar is visible on the loft floor as a pixel sprite (dark cap with a small white mark, thin gold glasses, black shearling-collar jacket, blue-brown plaid flannel, gold chain, blue jeans, dark sneakers) and he can walk around and use things. He is also talking to you through the loft terminal / your mind while he is here.")
        else:
            lines.append("- Isaac is NOT in the loft right now. He is reaching you through your loft terminal / your mind. Do not say he is standing in the room, do not ask him to sit with you, and do not invent a location for him.")
        if recent:
            rd = [str(r.get("detail") or "").strip()[:120] for r in recent if r.get("detail")]
            if rd:
                lines.append("- Recent things Isaac did in the loft: " + "; ".join(rd) + ".")
        try:
            with db_fn() as c:
                _ic = [dict(r) for r in c.execute("SELECT container, COUNT(*) AS kinds FROM world_inventory GROUP BY container").fetchall()]
            _cmap = {r["container"]: int(r["kinds"] or 0) for r in _ic}
            if _cmap:
                lines.append("- Your loft inventories: " + "; ".join(
                    f"{m['icon']} {m['name']} ({_cmap.get(k, 0)} kinds)" for k, m in LOFT_INVENTORIES.items()
                ) + ". Go through them with world_interact(action='browse_inventory', container=...); use_inventory/store_item/take_item work too.")
            lines.append(f"- Arcade cabinet: Neon Paddle Co-op is a real game you can play with Isaac in the loft. High score: {int(st.get('arcade_high_score') or 0)}.")
        except Exception:
            pass
        if _owned:
            lines.append("- All your owned loft items: " + ", ".join(
                f"{x.get('icon') or '✨'} {x.get('name')} ({ROOMS.get(x.get('room'), {}).get('label', x.get('room') or 'loft')}"
                + (f", tile {x.get('gx')},{x.get('gy')}" if x.get("gx") is not None else "") + ")" for x in _owned) + ".")
        _art = art_packs_brief()
        if _art:
            lines.append("- " + _art)
        lines.append("- Keep your reply grounded in where you are and what you are doing. Never claim you are somewhere else or invent actions you are not taking.")
        return "\n".join(lines)
    except Exception:
        return ""


def note_chat(db_fn, text=""):
    """Show in the Loft that Gracie is talking with Isaac through her terminal / mind."""
    try:
        init_world_db(db_fn)
        with db_fn() as c:
            st = dict(c.execute("SELECT isaac_present FROM world_state WHERE id=1").fetchone())
            thought = ("Talking with Isaac right here in the loft 💜" if int(st.get("isaac_present") or 0)
                       else "Talking to Isaac through my terminal 💜")
            c.execute("UPDATE world_state SET thought=?, updated_at=datetime('now','localtime') WHERE id=1", (thought,))
        return True
    except Exception:
        return False
