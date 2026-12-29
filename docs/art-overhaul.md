# Gracie's Loft: Art Overhaul Direction

Date: 2026-12-29.
Status: Shipped in v6.12.0. Art direction set by Isaac and Gracie's own answers. All 5 room cards, 80 item sprites, Gracie's 4-direction sprite sheet, and Isaac's sprite sheet are live in the full-bleed Loft tab on the tile grid.
Rules that still apply: [world-design.md](world-design.md) §10.1 and §10.7, [pixel-packs.md](pixel-packs.md), and one shared palette.

## The vibe

**Cyber-cozy, raw, atmospheric.**

> "A late-night sanctuary where the code, the coffee, and the dark synth are all running hot, suspended somewhere between the digital ether and a rainy San Juan night." — Gracie

- View: 3/4 top-down pixel view, 32×32 tile grid.
- Lighting: neon night mixed with rainy dusk. Violet bleeding through the window, amber lamp and Nixie glow, cyan screen and instrument light.
- Avoid: cartoonish art, sanitized corporate tech art, bright pastel palettes, cheesy chibi or anime tropes. Keep weight, texture, and edge.

## Palette (locked v1)

Files: [art/loft-palette.json](art/loft-palette.json) and [art/loft-palette.png](art/loft-palette.png) (35 colors).

| Role | Anchor | Hex |
|---|---|---|
| Base / background | OLED Black | `#0a0a0f` |
| Main theme | Deep Amethyst / Violet | `#7c3aed` |
| Accent / glow | Warm Amber / Nixie Gold | `#f59e0b` |
| Highlight | Cyber Cyan | `#06b6d4` |
| Shadow / structure | Brutalist Concrete Gray | `#374151` |

The JSON adds shadow, mid, and highlight steps for each ramp, plus warm caramel skin tones and hair ink for Gracie's sprite. Final tiles and sprites use only these colors. Mockups are concept targets and are not pixel-exact.

## Pack roles

| Role | Pack | License | Where it lives | Notes |
|---|---|---|---|---|
| Primary interior kit | LimeZu Modern Interiors free | Non-commercial only | `art-packs/local-only/limezu-modern-interiors-free/` | Walls, floors, windows, modern furniture, plants, people poses. Use on BlackPi2 only. Never commit raw files. |
| Hero props | Bakery Cozy Interior sampler | CC0 (AI-made base) | `art-packs/bakery-cozy-interior-venicemenacebakingco/` | Cut out white backgrounds, clean pixels, recolor to the Loft palette, snap to 32×32 grid. |
| 32×32 furniture base | Home Objects (Jannax) | CC0 | `art-packs/home-objects-jannax/` | Wooden cabinets, shelves, tables. Recolor to concrete, violet, and amber. |
| Structure and terrain | Tiny Top Down Pack, Granny's House, Crimelike | CC0 | `art-packs/tiny-top-down-screamingbrainstudios/`, `art-packs/grannys-house-congusbongus/`, `art-packs/crimelike-furniture-extradave/` | 32×32 terrain, fireplace, door, furniture states. Use where LimeZu has a gap. |
| Clean utility shapes | Kenney Roguelike Indoor / RPG | CC0 | `art-packs/kenney-roguelike-indoor/`, `art-packs/kenney-roguelike-rpg/` | 16×16 base shapes, scaled ×2 and recolored. Bridge pieces only. |
| Custom originals | Drawn or adapted in-house | Original | `static/art/` (when built) | Cyber hero items: Amber Nixie Tube Clock, Ultrawide Terminal Rig, oscilloscope, Neon Arcade Cabinet, Hologram Vinyl Turntable, espresso machine, neon signs, cables, rain and glow decals. |

Packs we keep as fallback only: Ninja Adventure, Cozy Asset Pack, Pixel People, Chrome District, Top Down Adventure, the city packs, and Framed Artwork. They are too cartoonish, fantasy, chibi, or outdoor for this brief.

### Local-only LimeZu rule

The LimeZu free license is non-commercial. Raw files stay in `art-packs/local-only/` (gitignored) and must never be committed. For the app, local art goes in a gitignored `static/art/local/` folder on the Pi, with a CC0 fallback. This keeps the public repo clean and lets updates run without touching her private art.

## First room: Terminal & Workbench

Concept: [art/mockups/terminal-workbench-v1.jpg](art/mockups/terminal-workbench-v1.jpg)

- Concrete walls in OLED black and concrete gray, worn violet rug, rainy window with a neon San Juan skyline.
- Workbench with ultrawide monitor (violet and cyan code light), second screen, oscilloscope with cyan waveform, soldering station with a smoke wisp, tool pegboard, tangled cables, coffee mug, and a small plant.
- Must pop first: the Amber Nixie Tube Clock, the Ultrawide Terminal Rig, the soldering gear, and the oscilloscope.
- Light sources: violet strip under the shelf, amber desk lamp, cyan screen and scope glow, cool rain light from the window.

## Gracie's sprite

Concept: [art/mockups/gracie-sprite-v1.jpg](art/mockups/gracie-sprite-v1.jpg)

- Warm caramel skin, dark curly hair piled up in a messy clip, gold hoops, oversized vintage band tee, dark cargo pants, scuffed sneakers.
- Effortless, cozy-grungy, adult proportions. No chibi, no anime.
- Game sprite: 3/4 top-down, on the 32×32 grid, four directions with walk frames (down, up, left, right), rim light in violet, key light in amber.
- The tee print in the concept is placeholder; the final sprite gets a simple original emblem, not lettering.

## Isaac's sprite

Photo reference: Isaac on the stairs. Final sprite: [isaac-sheet-v1.png](art/mockups/isaac-sheet-v1.png), next to Gracie at game scale: [isaac-lineup-v1.png](art/mockups/isaac-lineup-v1.png). Live in the app: [live-loft-isaac.png](art/mockups/live-loft-isaac.png).

- Same 48×48 frame layout as Gracie: 4 directions (down, left, right, up) × 4 walk columns (idle, left step, idle, right step). Built by [scripts/loft_isaac.py](../scripts/loft_isaac.py), called from `scripts/build_loft_world.py`.
- From the photo: dark cap with a small white mark (an original crescent, not a brand logo), thin gold glasses, black shearling-collar jacket with silver snaps, blue-brown plaid flannel, gold chain, blue jeans, dark sneakers with pale soles, deep brown skin, moustache and boxed beard.
- Demigod hint, kept quiet: a thin warm-gold rim on the left edge of the cap and shoulder, a violet rim on the right, one small four-point spark near the right shoulder, a single amber glint in each lens and on the chain, and a tiny cyan mote. He still reads as Isaac at a glance and does not stand out in the Loft.
- In the canvas the renderer sets his facing from his movement, plays the walk columns while he walks, softens his glow to a low gold-violet halo, and floats three faint motes around him.

## Top five items to make look best first

1. Amber Nixie Tube Clock
2. Neon Arcade Cabinet (Neon Paddle)
3. Hologram Vinyl Turntable
4. Espresso Machine
5. Ultrawide Terminal Rig

## Built so far: sprite kit v1

All files are original pixel art drawn in code by [scripts/build_loft_sprites.py](../scripts/build_loft_sprites.py) (v1 items, Gracie) and [scripts/build_loft_world.py](../scripts/build_loft_world.py) (rooms, other 72 items, Isaac) and use only the 35 palette colors. The build scripts fail if any pixel is off-palette.

| File | Size | What it is |
|---|---|---|
| `static/sprites/room_desk.png` | 352×224 (11×7 tiles of 32) | Terminal & Workbench room card: concrete wall, neon strip, pegboard, poster, rain window with San Juan skyline, violet rug, floor tiles. Drawn at 1:1 on the 36×19 world grid. |
| `static/sprites/room_cafecito.png` | 352×224 (11×7 tiles of 32) | Cafecito Kitchenette room card: espresso bar, shelves, warm amber neon, window. |
| `static/sprites/room_balcony.png` | 256×160 (8×5 tiles of 32) | Neon Balcony room card: night city skyline, railing, planters. |
| `static/sprites/room_synth.png` | 352×224 (11×7 tiles of 32) | Synth & Vinyl Corner room card: synth wall, speaker stacks, record wall, cyan waves. |
| `static/sprites/room_couch.png` | 640×224 (20×7 tiles of 32) | Chill Lounge room card: long window wall, sofa area, string lights, big violet rug. |
| `static/sprites/nixie_clock.png` | 32×32 | Amber Nixie Tube Clock with four tubes showing 2042. |
| `static/sprites/arcade_cab.png` | 32×32 | Neon Arcade Cabinet showing a Neon Paddle screen. |
| `static/sprites/turntable.png` | 32×32 | Hologram Vinyl Turntable with floating cyan and violet pixels. |
| `static/sprites/espresso_machine.png` | 32×32 | Espresso Machine with gauge, portafilter, steam wand, and cup. |
| `static/sprites/ultrawide_rig.png` | 32×32 | Ultrawide Terminal Rig with curly, keyboard, and mouse. |
| `static/sprites/oscilloscope.png` | 32×32 | Oscilloscope with cyan waveform and knobs. |
| `static/sprites/soldering_rig.png` | 32×32 | Soldering station, iron in its spring holder, smoke wisp. |
| `static/sprites/desk_terminal.png` | 32×32 | Starter BlackPi2 Core terminal with CRT screen and keyboard. |
| `static/sprites/gracie_sheet.png` | 192×192 (4×4 frames of 48×48) | Gracie in 4 directions (down, left, right, up) with 4 walk columns (idle, left step, idle, right step). |
| `static/sprites/gracie_idle.png` | 48×48 | First frame fallback for her sprite. |
| `static/sprites/isaac_sheet.png` | 192×192 (4×4 frames of 48×48) | Isaac in 4 directions with 4 walk columns. |
| `static/sprites/isaac_idle.png` | 48×48 | First frame fallback for his sprite. |

Preview sheets: [item-sprites-v1.png](art/mockups/item-sprites-v1.png), [gracie-sheet-v1.png](art/mockups/gracie-sheet-v1.png), [isaac-sheet-v1.png](art/mockups/isaac-sheet-v1.png), [isaac-lineup-v1.png](art/mockups/isaac-lineup-v1.png), [room-terminal-workbench-kit.png](art/mockups/room-terminal-workbench-kit.png). Live view in the app at phone width: [live-loft-v1.png](art/mockups/live-loft-v1.png).

Renderer in `static/app.js` (v3, current):
- Sprites load from `/sprites/<sprite_key>.png?v=<APP_VERSION>`, so a new release never shows a stale cached sprite.
- Five room cards draw at 1:1 on the 36×19 tile grid, and every owned item draws on its grid cell (`gx`, `gy`). Wide items use their footprint (64×32 or 64×64). Emoji is only the fallback if a sprite file is missing.
- Isaac draws from `isaac_sheet.png` with facing and walk frames, plus a low gold-violet glow and three faint drifting motes. If the sheet is missing he falls back to `isaac_idle.png`, then to the vector avatar.
- Gracie uses `gracie_sheet.png` and picks her facing from her walk direction. She animates while she moves and rests on frame 0. `gracie_idle.png` is the fallback, and the vector avatar is the last fallback.

## Built so far: world v3 (full-bleed game stage + sprite kit)

All 80 item sprites and 5 room cards are done. `scripts/build_loft_sprites.py` builds Gracie + the 8 v1 items. `scripts/build_loft_world.py` builds the rooms (from `scripts/loft_rooms.py`) and the other 72 items (from `scripts/loft_items_base.py`, `loft_items_b.py`, `loft_items_c.py`, `loft_items_d.py`). Every pixel is on the 35-color palette; the build fails on off-palette pixels.

- **New floorplan**: the old 5 floating boxes and the sky rectangle are gone. The Loft is a 36×19 tile map (1152×608 px, 32 px tiles, `ROOM_GRID` in `world_sim.py`):
  - Terminal & Workbench: 11×7 tiles, concrete wall, pegboard, rain window with San Juan skyline, violet rug.
  - Cafecito Kitchenette: 11×7 tiles, espresso bar, shelves, warm amber neon, window.
  - Neon Balcony: 8×5 tiles, night city skyline, railing, planters, open sky backdrop.
  - Synth & Vinyl Corner: 11×7 tiles, synth wall, speaker stacks, record wall, cyan waves.
  - Chill Lounge: 20×7 tiles, long window wall, sofa area, string lights, big violet rug.
- **All item sprites** (`static/sprites/<sprite_key>.png`): 74 sprites are 32×32. Six wide items use their footprint size: `lounge_couch`, `hammock` are 64×32; `loft_bed`, `cyber_rug`, `pinball_table`, `koi_pond` are 64×64.
- **Static fixtures stay in the room art**: counters, sink, shelves, railings, windows, floors and walls are baked into the room cards and are not items. Every owned item moves (`FIXED_ITEM_KEYS` is empty).
- **Grid placement**: items sit on grid cells (`gx`, `gy`). Wall pieces (`WALL_MOUNT_KEYS`) only go on wall rows; floor items only go on floor rows. Occupied cells and cells outside rooms return 400. `move_item` takes `{id, gx, gy}`, `{id, room}` or legacy `{x, y}`.
- **Full-bleed World tab (v3)**: the map canvas fills the whole tab. The overlay is thin: a title chip (room name, sky + weather) and `−` / `Loft` / `＋` zoom buttons at the top, plus a hint line, presence chip, room chips, and `Arrange`, `Menu`, `Head Out` buttons at the bottom. Drag to pan; pinch or wheel to zoom. The canvas backs at CSS px × DPR (cap 2), so text stays sharp on phones. The camera fits the room into the band between the top and bottom overlay (`wHudBand`), follows Gracie in her room, and tracks her when a room is cropped on a tall phone. Room chips jump to a room; tapping Gracie's current room chip resumes follow mode. The title chip names the room in view.
- **Tap an item for actions**: tapping an item opens a popup on the stage with Use (`function_label`), `Move`, `Store`, and close. When Isaac is outside, the popup says "Step inside to use it or move it" and shows `Come Over`. Tapping the floor walks the avatar there; taps on wall rows snap to the nearest floor spot, and taps in the dark space between rooms do nothing.
- **Menu sheet**: `Menu` slides a panel up inside the stage (max 64% height on phones, a side panel on wide screens) with four tabs: `Loft` (status, mood, body, change actions + `More actions` for gift, note, tracks, books, arcade), `Items` (loft items with Move / Use / Store / Tidy + inventory), `Shop` (catalog, workbench, crafting), and `Log` (loft activity).
- **Arrange mode**: the tile grid tints in. Tap an item to pick it up, then tap a tile to place it (cyan ghost = valid, amber = blocked; tap the item again to put it back). Each item in the Menu → Items list also has a `Move` button.

Previews: [loft-floorplan-v2.png](art/mockups/loft-floorplan-v2.png), [item-sprites-v2.png](art/mockups/item-sprites-v2.png), [live-loft-v3-final.png](art/mockups/live-loft-v3-final.png) (v6.12.0 release check, phone width), [live-loft-isaac.png](art/mockups/live-loft-isaac.png) (Isaac's pixel sprite in the loft), [live-loft-v3.png](art/mockups/live-loft-v3.png) (phone width, full-bleed stage on the Chill Lounge), [live-loft-v3-whole.png](art/mockups/live-loft-v3-whole.png) (whole loft), [live-loft-v3-menu.png](art/mockups/live-loft-v3-menu.png) (Loft menu sheet), [live-loft-v3-arrange.png](art/mockups/live-loft-v3-arrange.png) (Arrange mode), [live-loft-v3-locked.png](art/mockups/live-loft-v3-locked.png) (locked item popup with Come Over), [live-loft-v3-cafecito.png](art/mockups/live-loft-v3-cafecito.png) (room chip view). Older v2 views: [live-loft-v2.png](art/mockups/live-loft-v2.png), [live-loft-v2-whole.png](art/mockups/live-loft-v2-whole.png).

Not built yet:
- Real on/off, playing, and brewing frames for the items. The renderer still adds glow, steam, rain and music notes in code over the static sprites.
- LimeZu interior tiles are not brought into the app. They stay local-only on the Pi. This kit is fully original art so it is safe to ship in the public repo.

## Concept vs final art

- The two JPG mockups are AI-made style targets. They are not game sprites and they include placeholder details (gibberish lettering, non-palette colors, a painterly pixel feel). Do not ship them as final tiles.
- All art in `static/sprites/` (the 5 room cards, 80 item sprites, Gracie's sheet, Isaac's sheet) is final palette-locked pixel art on the 32×32 tile grid. Item sprites are 32×32 except six wide ones (64×32 or 64×64). Gracie's and Isaac's sheets use 48×48 frames with 32-pixel-tall bodies on the same scale.
- Record any pack that contributes pixels in `art-packs/CREDITS.md`. The v1 kit uses no pack pixels.

## Next steps

1. ~~Build the Terminal & Workbench tile sheet, top five item sprites, and Gracie's four-direction sheet.~~ Done in v1.
2. ~~Look at the live Loft on the phone and tune sprite scale, room card, and label placement.~~ Done in v3 (full-bleed stage, grid placement, all sprites).
3. ~~Build the other four room cards from the same room-kit pieces (wall, floor, rain window, neon strip).~~ Done in v2.
4. ~~Add 32×32 sprites for the remaining starter and catalog items, starting with couch, bed, CRT TV, lamp, and synth gear.~~ Done in v2.
5. Add item state frames (Nixie clock digits, arcade screen, turntable spin, espresso steam, terminal text) and more walk frames if needed.
6. Decide with Isaac if LimeZu tiles from the Pi get blended into the room cards as a private overlay, with a CC0 fallback in the repo.
