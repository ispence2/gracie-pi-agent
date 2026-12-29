# Pixel art packs for the art overhaul

Date: 2026-12-29.

Chosen art direction (from Gracie's own answers): [art-overhaul.md](art-overhaul.md).

This list follows the locked rules in `docs/world-design.md` §10.1 and §10.7:
32×32 tile grid, 3/4 top-down view, one shared palette, original or properly licensed art only, and no Stardew Valley files.

## Result in one look

- **19 CC0 packs** are downloaded and unpacked in `art-packs/` (16.5 MB). CC0 means public domain: free to use, edit, and ship, even in commercial work, with no credit required. These are safe to keep in the public repo.
- **4 free samples** with custom or non-commercial licenses are in `art-packs/local-only/` (16 MB). This folder is in `.gitignore`. Use them inside the app where the license allows it, but never commit the raw files to the public repo.
- Each pack folder has a `SOURCE.txt` with the source link, license, credit line, and notes. `art-packs/CREDITS.md` has all credit lines in one place.
- **No single free pack covers the whole Loft.** The best plan is a mix: 16×16 CC0 sets for the bulk of the world (scaled ×2 to the 32×32 grid), 32×32 CC0 sets for hero props and walls, and one character set.

## Best first picks

| Need | Use | License | Grid |
|---|---|---|---|
| Floors, walls, doors, windows, furniture | Kenney Roguelike Indoor, Kenney Roguelike RPG, cozy asset pack 1.0 | CC0 | 16×16 |
| Kitchen, sofa, bed, table, chair, plants, decor | Kenney Roguelike Indoor, Kenney Roguelike RPG | CC0 | 16×16 |
| 32×32 home objects | Home Objects (Jannax), Granny's House interior, Crimelike furniture | CC0 | 32×32 |
| 32×32 walls and floors | Tiny Top Down Pack | CC0 | 32×32 |
| Wall art | Framed Artwork | CC0 | 16/24/32/48 px |
| Town and outside | Kenney Modern City, City Mega Pack, Modern Houses | CC0 | 16×16 / sheets |
| Animated people, 4 directions | Top Down Adventure Assets, Ninja Adventure | CC0 | 16×16 |
| Animated people, 8 directions | CHROME DISTRICT | CC0 | 56×84 cells |
| Faces and outfits | Pixel People, Cornerlife demo (local-only) | CC0 / custom | small parts |
| UI panels, buttons, icons | Kenney RPG UI tiles, Ninja UI, GG Studio icons (local-only) | CC0 / custom | 16×16 |
| Music and sound | Ninja Adventure full zip, Top Down Adventure chiptunes | CC0 | audio |

## Downloaded CC0 packs (safe to commit)

All 19 folders live in `art-packs/`. Sizes are for the files on disk.

| Folder | Author | What is inside | Grid / view | Fit and notes |
|---|---|---|---|---|
| `kenney-roguelike-rpg` | Kenney | 1,700+ tiles: floors, walls, roofs, doors, windows, beds, chairs, bookcases, UI panels and buttons, sample maps | 16×16 | Strong base for rooms and UI. Old-style RPG look; muted blue, brown, green. |
| `kenney-roguelike-indoor` | Kenney | 480 indoor sprites: kitchen, sofas, tables, chairs, beds, plants, decor | 16×16 | Best instant source for Loft furniture. Clean top-down view. |
| `kenney-modern-city` | Kenney | 1,000+ tiles: roads, parking, buildings, details | 16×16 | Good for town and outside views. |
| `home-objects-jannax` | Jannax | 2 sheets of home objects (original and revised) | 32×32, transparent | True 32×32 pieces (cabinets, desk, sink, bath, bed and more). Warm brown colors; recolor to the palette. |
| `tiny-top-down-screamingbrainstudios` | Screaming Brain Studios | 100 tiles: walls and floors with color variants, 10 door tiles, Tiled example | 32×32 | Clean wall and floor test kit for the 32×32 grid. |
| `grannys-house-congusbongus` | congusbongus | Granny sheet, cat sheet, house interior sheet (fireplace, door, shelf, clock, room) | 32×32 | Small but useful: an animated NPC, a pet, and 32×32 room pieces. |
| `crimelike-furniture-extradave` | extradave | 46 single sprites: beds, baths, oven, hifi, altar and more, with N/S/E/W variants | 32×32 | Pick clean items only. Some tiles are dark or bloody. |
| `interior-mini-springspring` | Spring Spring | 1 small room tileset sheet | 160×112 sheet; tile size not stated | Small cozy room set. Check tile size before slicing. |
| `framed-artwork-gotmop` | GotMop | Framed wall art at 16, 24, 32, and 48 px, plus a raw sheet | square pixel art | Easy wall decor for the Loft. |
| `modern-houses-ritpop` | Ritpop | House and interior mockup images | mixed sizes, not a grid | Reference and hand-cut parts only. |
| `city-mega-pack-grafxkid` | GrafxKid | `CITY_MEGA.png` (citizens, robots, furniture, food, buildings and interiors) and a shipping docks map | 1952×2800 sheet; grid not stated | Big mixed sheet. Slice as needed. |
| `cozy-asset-pack-ishtartpixels` | IshtarPixels | 130+ tiles, 4 characters, trees, house, tileset, Aseprite source | 16×16 | Warm, cute, matches the Cozy Farm look. Credit is appreciated, not required. |
| `pixel-people-tokyogeisha` | TokyoGeisha | 7 part sheets: Full Body, Hair, Tops, Bottoms, Shoes, Eyes, Skin | 64×112 cells, 4×4 spacing | Paper-doll parts (tiny chibi bodies). No walk frames; good for faces, outfits, or a simple stand. |
| `isaiah658-pixel-pack-1` | isaiah658 | 312 PNGs: characters, objects (incl. vehicles), tiles | 16×16 and mixed cells | Extra characters and town objects. Mixed sizes. |
| `isaiah658-pixel-pack-2` | isaiah658 | 166 PNGs: animations, battle backgrounds, characters, monsters, tileset, title screen, UI | mixed sizes | More RPG material than Loft material. Good spare parts. |
| `top-down-adventure-ansimuz` | ansimuz (Luis Zuno) | 4-direction player, 10 NPCs, 2 tilesets, objects, 5 chiptune tracks | 16×16 | Ready characters plus music. |
| `ninja-adventure-pixel-boy` | Pixel-Boy and AAA | Graphics subset: Actor (people, monsters, animals, bosses), Backgrounds and Interior tilesets, FX, Items, UI, `NormalFont.ttf`, palette, previews | 16×16 | Rich, colorful, ink-outlined style. 2,380 files. Audio (~100 MB) is left out to save space; download the full 90 MB zip from the page for music and SFX. |
| `chrome-district-booliebuilds` | booliebuilds | 20 cyberpunk characters × 5 camera views (ortho 22°, ortho low 12°, ortho high 42°, top-down 88°, face 0°), PNG and JSON per sheet, loader and demo | 8 directions × 6 frames, 56×84 cell | Best animated walk-cycle set here. Tall modern figure, neon palette. Row 0 faces down. |
| `bakery-cozy-interior-venicemenacebakingco` | Venice Menace Baking Co. | Sampler: 4 tiles, 3 props (oven, display counter, croissant basket), 1 static fox baker NPC | large designs on white background | Low fit: not transparent, not a native tile grid. AI-generated (per README). CC0. |

## Free samples with custom licenses (in `local-only/`, not in git)

| Folder | Pack | Contents | License and rules |
|---|---|---|---|
| `cornerlife-free-demo` | Cornerlife — Modern Interior Kit, free demo v1.2 (Ary Digital Works) | 9.5 MB zip: 3 outfits on adult and child bodies, 8 head presets, 4 accessories, 9 skin presets, 12 actions, 36 objects, 8 UI pieces, one furnished apartment | Personal and commercial finished projects OK. Raw assets must not go in public repos or standalone downloads. Credit optional ("Cornerlife"). AI-assisted art (disclosed). Full pack is paid ($4.99). |
| `gg-studio-16x16-sampler` | GG Studio 16×16 Sampler (GG Studio) | 4.4 MB zip: 86 icons at 16×16 (pickups, status effects, badges, emotes, cursors, prompts, markers), several styles and 1× to 4× sizes | Personal and commercial finished projects OK. Do not resell or redistribute the files as assets. Credit optional. AI-assisted (per license). |
| `limezu-modern-interiors-free` | Modern Interiors Free v2.2 (LimeZu) | 1.2 MB unpacked: free characters (Adam, Alex, Amelia, Bob and more) with idle, run, phone, and sit frames, plus a small tile sample (about 1% of the full pack) | **Non-commercial only.** No commercial projects, no edit and resell. The paid full version has a commercial license. |
| `baddie-bedroom-demo` | Full Baddie Bedroom Pack demo (Sleepless Poetry / @streamlinecreations) | 5 PNGs: bed, chair, lamp, laptop, light, at non-grid sizes | Personal and commercial projects OK. Credit is appreciated (@streamlinecreations). Do not redistribute the pack. |

## Other free samples found (not downloaded; get them from the page)

These pages use custom licenses. Check the license text in the download. Any "no redistribution" or "non-commercial" pack goes in `art-packs/local-only/`.

- Gridwright — Modern Office and Home 16×16 (free sample): modern furniture, walls, floors. https://gridwrightstudio.itch.io/modern-office-home-tileset-16x16-pixel-art
- JustaDev101 — Modern Apartment Interiors (free demo, 40 objects): https://justadev101.itch.io/modern-apartment-interiors-200
- Hearthline — Apartment Furniture (free zip, 16 items): https://ifrey.itch.io/hearthline-modern-interior-furniture
- Ann96619 — Modern Cozy Interiors 32×32 (free starter demo): https://ann96619.itch.io/modern-cozy-interiors-32x32-pixel-art-mega-pack-16-rooms-4-colorways
- Cainos — Pixel Art Top Down Basic (32×32; free; commercial OK; no redistribution or resale; credit optional): https://cainos.itch.io/pixel-art-top-down-basic
- Cozy Town by Spaceyyy: the free Lite is 16×16, 293 tiles, one street, a cafe, and 4 characters, **personal and non-commercial only**. The Complete pack ($4.99) allows commercial use. https://hiimspaceyyy.itch.io/cozy-town
- Sprout Lands by Cup Nooble: the free version is **non-commercial only**. The premium version ($3.99+) allows commercial use; credit Cup Nooble. https://cupnooble.itch.io/sprout-lands-asset-pack

## Paid upgrades (not free; only if the free sets are not enough)

- LimeZu — Modern Interiors complete (about $1.20 on the page today): full modern interior tilesets and characters, commercial license.
- Bubbabba — Modern Home Interiors: 32×32, 3/4 top-down, 600 props, 68 animated, 4 people. https://bubbabba.itch.io/modern-home-interiors
- Cornerlife complete ($4.99), Cozy Town Complete ($4.99), Sprout Lands premium ($3.99+), Bakery full pack ($4.99).

Prices and terms can change. Check the page before buying.

## Rules for use

1. Keep `SOURCE.txt` with each pack. Add the credit line to `art-packs/CREDITS.md` when a pack goes into the game. Credit is not required for CC0, but records help later.
2. CC0 packs may go in the public repo. Custom-license and non-commercial packs stay in `art-packs/local-only/` (gitignored) and are never committed.
3. Inside the app, the custom free licenses allow use in finished projects. Do not offer raw asset folders as a separate download.
4. 16×16 to 32×32: scale by 2 with nearest-neighbor (no blur), or draw at 2× in code. Keep every sprite on the 32×32 grid.
5. One palette: pick a shared palette (16 to 32 colors) and recolor imports. Do not mix many packs in one room without matching colors.
6. One character style per view: the 16×16 chibi people, the 56×84 Chrome District people, and the chunkier 32×32 sprites do not mix. Pick one for Gracie, Isaac, and NPCs.
7. Do not use Stardew Valley art, names, maps, music, or UI.
8. Keep the Cozy Farm Starter license file and credit: "Cozy Farm Lite by Bramble & Byte" (credit is appreciated, not required). Its license allows commercial use and changes, but not resale of the assets as assets.

## Gaps to solve next

- **No CC0 pack gives a complete modern cozy Loft at 32×32 with matching 4-direction animated people.** Expect to combine Kenney, the cozy pack, 32×32 props, and custom Loft items (TV, PC, console, arcade cabinet, server rack, smart devices) from the object pipeline in `docs/world-design.md` §6.
- **Character animation:** only Chrome District (8-direction, 56×84), Ninja Adventure, Top Down Adventure (4-direction, 16×16), and Granny's House (32×32 sheets) have walk frames. Modern cozy 32×32 walkers in a matching size need a custom kit or a paid pack.
- **Palette unification and a style sheet** are the next step before the phone renderer swaps in new art.

## How to add a pack

1. Download from the source page. On itch, free items use "Download Now", then "No thanks, just take me to the downloads".
2. Unpack to `art-packs/<short-name>/`.
3. Add `SOURCE.txt`: pack, author, source, license, credit, date, notes.
4. Add a row here and a credit line to `art-packs/CREDITS.md`.
5. If the license is not CC0 or another license that allows redistribution, move it to `art-packs/local-only/` instead.
