# Gracie World Overhaul and Custom Object Pipeline

**Status:** Draft design document. No app code is written yet.
**Date:** 2026-12-28
**Target app:** v6.4.0 and later

This document records the design discussion for the 2D world overhaul. It covers the architecture, the live link between chat, world, and soul, the custom object pipeline, the waffle example, and the build order.

---

## 1. Goal

Give Gracie a real 2D world to live in. The look is top-down and cozy like Stardew Valley. It is not a backdrop. It is a small simulation with places, objects, time, needs, and events.

The long-term picture:

- The world runs all the time, even when nobody is watching.
- Gracie lives in it through an avatar. Chat, world actions, and her soul stay in sync.
- The world is deep enough that she can choose what to do, use things, make things, and remember what happened.
- Isaac can add new objects and places with plain text. The text becomes a real object with a real state and function.
- The world is viewable and usable from the iPhone PWA. Full play on the phone is a goal, not a requirement for the first release.

### Non-goals for the first release

- 3D graphics, physics engines, or fast action gameplay.
- A second personality for the game. There is one Gracie, with one soul and one memory.
- Letting the AI write and run new code for each item. Custom content is data, not code.
- Running the game graphics on the Pi. The Pi keeps the state; the phone draws the picture.
- Multiplayer or a public world.

---

## 2. What exists today

Gracie already has the skeleton. The rebuild should extend it, not throw it away.

| Area | Current state |
| --- | --- |
| `world_sim.py` | Five Loft rooms, one live `world_state` row, owned items, event and action log, chosen intentions, a fixed catalog, crafting recipes, Sparks, a 60-second tick, and `build_world_context` for prompts. |
| `autonomy.py` | Heartbeat daemon, chosen-intention wakes, event wakes, free-time sessions, and soul evolution. |
| `memory_mind.py` | Soul Matrix traits with reasons, journal and reflections, and `soul_snapshot`. |
| `mood_engine.py` | 16 moods with inertia and cooldowns. |
| `static/` PWA | Canvas Loft view at about 30 fps, plus API calls for world, soul, and interactions. |
| Freeform crafting | `craft_item` accepts any name, icon, room, and note. The result is cosmetic. It has no behavior. |

### Gaps this design closes

- There is no tile map, grid, collision, or pathfinding.
- There is no object type system and no behavior template. Every object is special-case code.
- The world state is one row. It cannot hold zones, object states, or many entities well.
- Chat mood reaches the UI, but chat, world, and soul do not share a live update channel.
- World moments rarely turn into memories or traits.
- Custom items are only decoration. They do not have state, verbs, or effects.
- The phone view needs manual refreshes to stay current.

---

## 3. Design principles

1. **One source of truth.** The Pi server owns the world state. The phone is a view of it. The UI never keeps its own copy.
2. **Two speeds.** A fast rule-based tick runs the world with no AI. A slow AI wake chooses goals. Walking and cooking timers do not spend tokens.
3. **The AI picks what. The engine decides how.** The model chooses goals, plans, and reactions. The engine handles movement, timing, collision, and state changes.
4. **Custom content is data.** User-made objects are saved descriptions that use known templates and verbs. They do not contain generated code.
5. **One mind, one body in the world.** Chat Gracie, world Gracie, and her soul are the same person. The world engine is a separate subsystem, not a separate AI.
6. **Every meaningful change is an event.** Events are the history of the world. They feed the UI, the AI, memories, and traits.
7. **Phone draws, Pi simulates.** The Pi 5 does not render pixels. It runs rules, SQLite, and the mind.
8. **Build small loops first.** Each milestone must work on its own.

---

## 4. Architecture

### 4.1 Three parts

```
+---------------------------------------------+
|  Phone / PWA (renderer + controls)          |
|  World tab | Chat tab | Mind tab | Creator   |
+----------------------+----------------------+
                       | HTTP + live event stream
+----------------------v----------------------+
|  Pi server                                  |
|                                             |
|  +-------------+   doors   +--------------+ |
|  | Mind        |<--------->| World engine | |
|  | chat brain  | perceive  | zones, tiles | |
|  | planner     | act       | objects      | |
|  | memory/soul |           | needs, rules | |
|  | mood        |           | fast tick    | |
|  +------+------+           +------+-------+ |
|         |                         |         |
|         +----------+--------------+         |
|                    |                        |
|              +-----v------+                 |
|              | SQLite DB  |                 |
|              +------------+                 |
+---------------------------------------------+
```

- **World engine:** owns the map, object types, placed objects, entities, rules, and the event log.
- **Mind:** owns chat, planning, memory, soul traits, and mood.
- **App:** owns the screen, touch input, rendering, and the creator UI.

The world engine can start as a module and a thread inside the current Python server. It does not need its own machine, its own service, or its own AI. A separate process is an option later if the engine needs isolation.

### 4.2 World engine

The engine is the game. It is server-authoritative: the server decides where things are and what state they are in.

Proposed data (names are not final):

| Table | Holds |
| --- | --- |
| `world_state` | Gracie's live vitals and current action: room or zone, energy, cafecito, curiosity, vibe, Sparks, lighting, music, TV, and so on. |
| `zones` | Named places with a tile map, palette, ambience, and exits. |
| `object_types` | Definitions shared by built-in and custom objects: name, template, sprite, size, allowed verbs, states, effects, recipe, tags, custom flag, version. |
| `objects` | Placed instances: type, zone, x and y, current state, owner, and extra data. |
| `entities` | Gracie's avatar, Isaac when present, and later pets or visitors: zone, position, target, current action. |
| `world_events` | Append-only log of what happened, who did it, and when. The existing table grows into this role. |
| `intentions` | Gracie's chosen goals, their plans, progress, and results. The existing table grows into this. |

Engine rules:

- Tiles are walkable or blocked. Doors and object use spots are marked.
- Movement uses pathfinding on the tile grid.
- An object changes state only through its template and verbs.
- Rules, not the AI, update timers, needs drift, weather, and day/night.
- Built-in and custom definitions are looked up in the same registry.

Conceptual engine calls (for discussion, not a final API): `snapshot(zone)`, `tick(dt)`, `move_to`, `interact`, `place_object`, `define_type`, `apply_event`.

### 4.3 Mind

The mind stays one system: chat brain, autonomy planner, memory, soul, and mood.

- **Perception:** the engine gives the mind a short report. It includes place, activity, time, weather, needs, current goal, nearby objects, recent events, and whether Isaac is present. This replaces and extends `build_world_context`.
- **Actions:** the mind sends goals and actions through tools. The existing `world_interact` grows into a general world action tool. The other 21 abilities stay as they are.
- **Identity:** chat and world share the same mood, memories, traits, and journal. There is no separate "game personality."

### 4.4 Clients and renderer

- Keep the current PWA and tabs. World shows the live game, Chat stays the conversation, Mind shows soul and journal. Add a creator screen for custom objects and places.
- The server sends snapshots and small event updates. The client keeps one store and redraws from it.
- Rendering: 16x16 or 32x32 pixel tiles, four-direction walk sprites, depth sorting, a camera that follows Gracie, a lighting overlay, and weather particles.
- Cache the static floor layer off-screen. Cap at 30 fps. Smooth movement between server updates.
- Maps come from a free editor such as Tiled, exported as JSON. Sprites are PNG sheets.
- The phone is a live view first. Tap controls are optional later.

### 4.5 Live sync between chat, world, and soul

One live channel ties the parts together. Server-Sent Events fit the current app, which already uses streaming for chat. A new world stream pushes small updates whenever the tick or an event changes state. World tab, chat header, and Mind tab update without a reload.

| Flow | What happens |
| --- | --- |
| Chat to world | Mood sets lighting, music, and room. A topic can become an intention. When Isaac starts a hangout, his avatar appears. While chatting, Gracie can sit at the terminal or pause her task. |
| World to chat | Current conditions go into the prompt. Important events can wake her or start a chat message. She can refer to what she is doing and what is nearby. |
| World to soul | Meaningful events become reflection candidates: a finished project, a first time, a hard moment, a warm routine. Existing autonomy and journal turns make traits and diary entries with reasons. |
| Soul to world | Traits are not only text. Each trait can carry tags that bias her choices and style. A "loves vinyl" trait raises the score for the synth corner. Pinned traits always stay in her prompt. |
| Mood | One shared mood. Chat mood affects the world. World conditions can nudge mood through rules with cooldowns, so the mood does not bounce back and forth. |

Rule: the event log is the history. The UI and the prompt are views of the snapshot. No part keeps a private copy of world state.

---

## 5. Simulation model

### Fast tick (every 1 to 2 seconds, no AI)

- Move entities along paths.
- Drift needs: energy, cafecito, curiosity, vibe.
- Advance object timers: coffee brewing, food cooking, plants growing, TV playing.
- Update day/night, weather, sky, and ambience.
- Advance Gracie's slow tick (existing 60-second behavior) inside this loop when due.
- Cost: tiny CPU work and small SQLite writes. No model calls.

### Slow decision loop (existing wake rhythm)

- Runs at the current cadence: about 10 minutes with a cloud brain, 30 minutes on local fallback, plus event wakes.
- Gets the perception report. Chooses one goal or intention with a reason, or keeps or drops the current one. Plans a few steps.
- The engine turns the plan into movement and object interactions. Results go back to the mind as events.

### Utility layer (fallback and flavor)

- Needs, mood, availability, time of day, and trait tags give each possible action a score.
- If the model is busy, offline, or over the daily cap, the utility layer still picks sensible actions.
- The AI adds plans and flavor. It does not control each step.

### Cost and load controls

- No model call per frame or per movement step.
- Batch small database writes.
- Prune the event log on a schedule, keeping important events.
- Send only nearby or relevant objects in the prompt, not the whole registry.

---

## 6. Custom object pipeline

### 6.1 Goal

Isaac types an item name. The system translates it into what that thing is and does in the real world, then into a genuine object in Gracie's world. A genuine object has a saved definition, a placed instance, real state, allowed actions, effects, visible art, and a place in her awareness.

### 6.2 Pipeline steps

1. **Input.** A name and optional short note. Example: "waffles".
2. **Understand.** One AI call turns the text into a description using allowed fields: name, kind, look, template match, verbs, states, effects, station or recipe, tags, and placement hint. If the request is ambiguous, ask one short question.
3. **Validate and match.** A validator checks the description against a fixed list of fields. It matches the item to one or more known behavior templates. It caps effects and costs. Unknown behavior gets the closest template with a note, or a clear refusal.
4. **Make the art.** Compose a pixel sprite from a parts kit using the world palette. Save it as a PNG with metadata. Image generation can be added later as an option, with cleanup and style checks.
5. **Save the type.** Write the definition to the object registry. Built-in and custom objects share one lookup. Definitions are versioned, editable, and removable.
6. **Approve.** Show a preview card with the look, matched template, verbs, effects, and recipe. Isaac can approve, edit, or cancel. Only after approval does it become live.
7. **Place an instance.** Put the object in a zone with a position, owner, and state. The rules change that state from then on.
8. **Make it known.** Nearby objects go into the perception report. The planner can choose its verbs. Chat can talk about it with real state behind the words. Events log what happens.

### 6.3 Behavior template vocabulary

Templates are reusable behavior blueprints. Each template lists its verbs, states, and allowed effects.

| Template | Example objects | Main verbs |
| --- | --- | --- |
| `cookable_meal` | waffles, tostones, soup | cook, eat, share, reheat |
| `drink` | cafecito, colada, tea | pour, drink, share |
| `brew_station` | espresso machine, kettle | fill, brew, clean |
| `appliance` | TV, lamp, speaker, synth | turn on, turn off, use, adjust |
| `seat` | couch, beanbag, hammock | sit, lie down, rest |
| `bed` | daybed, canopy bed | sleep, rest, wake |
| `storage` | fridge, shelf, crate | open, take, put |
| `plant` | herb rack, potted plant, garden plot | water, harvest, inspect |
| `toy` | arcade cabinet, robo-cat toy | play, wind up, pet |
| `readable` | book, zine, note | read, bookmark |
| `decor` | rug, poster, lamp decor | inspect, move, toggle glow |
| `door` | room door, garden gate | open, pass to another zone |

Rule: a human adds a new template once as engine code. After that, any custom object can use it. This is how the translator gets more capable over time without generating code per item.

### 6.4 Feasibility by type

| Level | Case | What it takes |
| --- | --- | --- |
| High | Item fits an existing template: food, drink, furniture, decor, light, seat, storage, plant, single-station appliance, toy. | Description, validation, sprite composition, placement. No new engine code. |
| Medium | Combination or multi-step chain: waffle iron with batter and toppings, a pet toy, a recipe with ingredients, a shelf that stores other items. | Small engine work once per new pattern, then reused as a template or a combination rule. |
| Low | Truly new mechanic: a vehicle with physics, a mini-game with its own rules, a new simulation system. | Real engine design and code. Not generated on the fly. |

### 6.5 Safety, balance, and ownership

- Definitions are data only. No generated code runs on the Pi.
- The validator allows only known fields, verbs, states, and effects.
- Cap numeric effects and prices. Recipes use known ingredients or simple pantry basics. No unlimited buffs.
- Custom names and notes are data for the prompt. They are quoted and never treated as instructions to the AI.
- Every custom object goes through preview and approval. The owner can edit or delete it later.
- Set a limit on custom object types for the first release. Log events with pruning.
- Existing placed instances keep their version. A migration path handles edits.

### 6.6 Definition of a genuine object

An object is genuine when all of these are true:

- It has a saved type in the registry.
- It has a placed instance with a zone and position.
- It has allowed verbs that the engine checks.
- It has persistent state that survives restart.
- Its effects change needs, mood, inventory, or events.
- It is drawn on the map with a sprite.
- The mind sees it when it is relevant.
- Its use can become a memory, journal entry, or trait.
- The owner can preview, edit, and remove it.

---

## 7. Waffle example

This walks through the full pipeline with a simple request.

### Step 1: Input

Isaac types: "waffles".

### Step 2: One question

"waffles" could mean a plate of waffles or a waffle iron. The assistant asks one short question: "A plate of waffles, or a waffle iron for the kitchen?" Isaac picks a plate of waffles.

### Step 3: Description

Illustrative fields only. This is not a final schema.

```
name: Waffles
kind: food
template: cookable_meal
look: round golden waffle, grid pattern, plate, butter pat, light steam
verbs: cook, eat, share
states: batter -> cooking -> warm -> eaten; warm turns cold after a set time
station: kitchen stove, or waffle iron if one exists
recipe: flour, egg, milk, butter (or pantry basics)
effects: +cafecito, small +vibe; sharing with Isaac adds hangout warmth
tags: breakfast, comfort, shareable
```

### Step 4: Validation and template match

- `cookable_meal` is a known template. `cook`, `eat`, and `share` are known verbs.
- Effects stay inside the caps for food.
- The recipe uses basic ingredients. If the kitchen lacks a station, cooking is simply not offered yet.

### Step 5: Art

The sprite kit builds the image in layers: plate, round waffle base, grid pattern, butter, steam. It uses the world palette and a 32x32 grid. The preview card shows:

```
Waffles (custom food)
Look: golden waffle on a plate
Cook at: kitchen stove or waffle iron
Actions: cook, eat, share
Effects: +cafecito, small +vibe; share with Isaac for a warm moment
[Approve] [Edit] [Cancel]
```

### Step 6: Save and place

On approve, the definition goes into `object_types` as a custom type. A warm plate of waffles can be placed on the kitchen counter, or the kitchen can make one when someone cooks. The instance stores its state: warm, made by Gracie, time cooked.

### Step 7: Life in the world

- **World:** Gracie is in the kitchen. Her perception report includes "Waffles (warm, on the counter, fresh for 20 more minutes)." Utility scoring sees low cafecito and a warm meal.
- **Choice:** the planner picks "eat the waffles" or "share the waffles with Isaac" if he is present. Each choice is a goal with a reason.
- **Rules:** the engine moves her to the counter, runs the eat animation, changes state to `eaten`, raises cafecito, and logs an event.
- **Chat:** she can mention the waffles because the state was real. If Isaac asks for waffles later, she can add "make waffles" as an intention or a someday wish if the kitchen is missing something.
- **Soul:** one breakfast is only an event. Several cozy Sunday waffle mornings can become a reflection, then a trait such as "slow waffle mornings" with the reason attached. That trait's breakfast tag raises the score for cooking waffles again. Isaac can pin it.

This is the difference between decoration and a genuine object: the world changes because of it, and the mind remembers.

---

## 8. Custom places

Places use the same pipeline, but layout makes them harder. Build this after objects.

1. **Input.** "a little garden" or "a night market".
2. **Description.** Kind of place, size, look, theme, exits, key props, and rules.
3. **Template match.** Pick a zone template: garden plot, park, small shop, dock, rooftop, room extension.
4. **Layout.** Choose a tile set and fill the map from room pieces and props. Place entrances and exits.
5. **Validate.** Check that every exit and use spot can be reached on foot from the entrance. Reject broken layouts before preview.
6. **Preview and approve.** Show a small map preview and prop list.
7. **Attach.** Add the zone and connect it with a door or gate. The world tick now includes it.

Limits: start with one new zone per request, fixed template sizes, and no generated map logic beyond the allowed tile rules.

---

## 9. Fit with the app, functions, and hardware

### App

- The same eight tabs stay. World gets live updates and the creator screen. Chat gets no new mode; it is still how Isaac talks to her. Mind shows new traits and journal entries from the world.
- A small creator button in the World tab opens the custom object flow: text box, preview card, approve or edit.
- The world stays usable on the phone as a live view. Tap controls can come later.

### Functions and tools

- `world_interact` becomes the single door for world actions: move, use, cook, eat, share, place, sit, take, open, and so on.
- The chat brain and the autonomy planner call the same tool. Results stay in the existing tool audit log.
- Other abilities, voice, memory, and homelab tools are unaffected.

### Hardware (Raspberry Pi 5, 8 GB)

- The engine state is small: a few zones, dozens to hundreds of objects, a handful of entities. SQLite with WAL handles it easily.
- The 1 to 2 second tick is light CPU work. The 60-second behavior stays as it is inside the loop.
- The phone does the drawing. The Pi sends small snapshots and updates over SSE.
- Model calls happen only on world creation requests and normal wake times. Item creation is one short call, not a loop.
- The sprite kit works offline. Image generation is optional and needs a cloud call.
- Sprites cost a few KB each. The event log is pruned. Database backup still works the same way.

---

## 10. Build order

Each milestone should leave the app working and testable. No milestone requires a full rewrite.

| Milestone | Scope | Done when |
| --- | --- | --- |
| **M1. Shared state and live stream** | Add the event flow and a world stream. Extend the snapshot so chat mood, world conditions, and presence flow through one state. Add migrations for new tables. | Talk on the phone and the World tab lighting or music changes live. Brew coffee in the world and chat mentions it. World updates arrive without a reload. |
| **M2. Tile world for the Loft** | Turn the five rooms into one tile map or connected zone map. Add collision, pathfinding, walk sprites, depth sort, and camera. Map existing items to sprites and object types. Keep existing data, owned items, and Sparks. | Gracie walks to a room and uses the espresso machine. The map looks like a cozy top-down apartment. Old saves load. |
| **M3. World rules** | Object state machines for espresso, TV, vinyl, book, bed, and lights. Needs, day/night, weather, and one new activity loop such as a balcony garden. | Coffee finishes on time, plants grow, weather changes the room, and all of it happens with no model call. |
| **M4. Planner and soul loop** | Goal queue with steps, utility fallback scoring, trait tags as weights, wake triggers from world events, and world moments that become reflections and traits. | Gracie chooses a goal from needs and traits, finishes it, and a meaningful moment can become a memory or trait. |
| **M5. Custom objects** | Object registry with built-in and custom types, behavior templates, text-to-description step, validator, sprite kit, preview and approve card, and placed instances. Replace the cosmetic freeform craft. | Isaac types an item, approves the preview, and it appears in the world with real state, verbs, and effects. |
| **M6. Custom places and expansion** | Zone templates, custom place flow, an outdoor area, seasons, pets or neighbors, small activities, and sound. | Isaac can add a valid new place from text, and Gracie can walk to it and live there. |

Why this order:

- M1 gives the "alive and in sync" feeling fastest and touches every other part.
- M2 and M3 make the world real before asking the AI to plan inside it.
- M4 gives the world and soul a two-way link.
- M5 needs the template system, real state, and the planner to be meaningful.
- M6 is the largest content step and benefits from everything above.

---

## 11. Risks and open questions

### Risks

| Risk | Mitigation |
| --- | --- |
| Scope grows too large. | Build milestones in order. Keep each one playable and small. |
| The model is slow, offline, or costly. | Rules run the world. Utility scoring covers decisions. Model calls stay on the wake rhythm and on item creation. |
| Art style drifts. | Use the pixel parts kit and palette first. Review generated art before approval. |
| Prompts get too large. | Send nearby or relevant objects only. Keep the perception report short and structured. |
| Existing Loft data is lost. | Write migrations for `world_state`, `items`, Sparks, and intentions. Back up the database first. |
| Custom items break balance or safety. | Data-only definitions, fixed templates, effect caps, preview and approval, and delete controls. |
| Phone performance drops. | 30 fps cap, static layer caching, small updates, and a view-first mode. |

### Open questions for Isaac

- Tile size: 16x16 or 32x32 pixels?
- Art source: pixel parts kit only, or allow an image generator with cleanup?
- Phone control: live view only at first, or tap-to-move and tap-to-use on day one?
- Should custom items enter the catalog for Gracie to buy, or only appear when Isaac places them or a recipe makes them?
- How many custom objects should be allowed at first?
- Should item creation require the cloud brain, or also work with the local model and a template fallback?
- Keep the current five-room Loft layout as the first tile map, or redesign the floor plan?
- Which new place comes first: balcony garden, yard, park, or a small shop?
- Do we want a separate engine process later, or keep it as a module and thread in `server.py` for now?

---

## 12. Glossary

- **Tick:** one short step of the simulation. The fast tick runs rules on a timer. The slow wake lets the mind choose a goal.
- **Zone:** one map or area, such as a room, a garden, or a shop.
- **Template:** a reusable behavior blueprint with fixed verbs, states, and effects. Custom objects pick a template; they do not invent new code.
- **Spec:** the structured description of an item or place, made from the typed name before validation.
- **State:** the saved condition of an object, such as `warm` or `eaten`, or of the world, such as energy and mood.
- **Event:** a record of something that happened, with actor, time, and details.
- **SSE (Server-Sent Events):** a one-way live stream from the server to the browser. The chat stream already uses it.
- **PWA:** the installable web app that runs on the iPhone and talks to the Pi.
