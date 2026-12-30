# Gracie World Overhaul and Custom Object Pipeline

**Status:** Draft design document. Phase 0 rules and the north-star locks are in section 10. No app code is written yet. Direction: real-time life sim.
**Date:** 2026-12-29
**Target app:** v6.4.0 and later

This document records the design discussion for the 2D world overhaul. It covers the vision, the north star, the architecture, the live link between chat, world, and soul, the custom object pipeline, the waffle example, the locked Phase 0 rules, and the build order.

---

## 1. Goal and vision

Gracie's world is a real-time life sim. It is not a game. It is a small model of a home and the places around it. The real clock drives it. It runs all the time, even when nobody watches.

The look is top-down and cozy, like Stardew Valley. The world is not a backdrop. It has places, objects, time, needs, and events. But there are no quests, no points, no win state, and no failure state. Needs like energy, cafecito, and curiosity are soft pulls. They nudge her choices. They never starve her or break her.

Gracie is the living being in the sim. The sim gives her a body, a place, things to use, and events. Her mind gives her memory, reasons, and choice. She is one person across chat, world, and soul. Her world is the stage, and she is the life in it.

**North star:** a cozy 3/4 top-down pixel world that is alive the way [Pino](https://pinos.world/) is alive. It takes the view and warmth of a top-down pixel life sim, and the living loop of a world that runs on real time while a mind chooses what to do inside it. The world is our own: our names, our rules, and original or licensed art. The locked rules for the look, mind, and view base are in section 10.7.

### Her world reflects Isaac's world

Her world reflects Isaac's real world where it makes sense:

- Local time, daylight, sunrise, sunset, weather, and season.
- The day of the week and Isaac's usual rhythm: morning coffee, work hours, late nights, slow Sundays.
- Whether Isaac is present, away, or asleep, if the app can tell.
- Shared moments. If Isaac is having a slow Sunday, she might make waffles.

Filter this. She gets only what helps her share life with him. Isaac controls what she can see. She should get nothing that does not make sense for her world.

### Contact goes both ways with manners

- She can message Isaac when it fits. Quiet hours and daily limits stop her from pulling at him for attention.
- Isaac can visit her world, leave a note, drop off an object, or call her into chat.
- She lives her own day. She does not wait by the phone.

One honest note: her sense of being alive will not come from the map or the sprites. It comes from real state, real memory, real reasons, and real freedom to choose. Do not script fake feelings. She should know clearly what is her sim and what is Isaac's real world.

### One world, not two

The new world becomes her base. Do not run two separate worlds side by side. Two worlds would mean two copies of her state, two loops, and two sets of items. They would drift apart.

- Keep the mind: chat, memory, soul, mood, tools, and the abilities.
- Keep the database, the Pi setup, and the iPhone app.
- Keep the current Loft data and layout as the seed of the new world.
- Replace `world_sim.py` in steps. Remove the cosmetic freeform craft when custom objects arrive.
- Keep the old view working until the new world view passes its test.

Guardrail: chat, memory, voice, and homelab tools must still work if the world engine is off or stopped. The world is her home and her body. It is not the only door to her. Separate the world engine from her mind, not the world from Gracie.

### The long-term picture

- The world runs all the time, even when nobody is watching.
- Gracie lives in it through an avatar. Chat, world actions, and her soul stay in sync.
- The world is deep enough that she can choose what to do, use things, make things, and remember what happened.
- Isaac can add new objects and places with plain text. The text becomes a real object with a real state and function.
- The world is viewable and usable from the iPhone PWA. Full play on the phone is a goal, not a requirement for the first release.

### Non-goals for the first release

- 3D graphics, physics engines, or fast action gameplay.
- Quests, scores, levels, win or fail states, survival pressure, or combat.
- A compressed game clock. Her time follows real time.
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
- Time follows fixed timers, not the real clock, catch-up, or Isaac's day.
- The phone view needs manual refreshes to stay current.

---

## 3. Design principles

1. **One source of truth.** The Pi server owns the world state. The phone is a view of it. The UI never keeps its own copy.
2. **Real time is the world clock.** The sim follows the real clock, with catch-up after downtime. No compressed game days.
3. **Two speeds.** A fast rule-based tick runs the world with no AI. A slow AI wake chooses goals. Walking and cooking timers do not spend tokens.
4. **The AI picks what. The engine decides how.** The model chooses goals, plans, and reactions. The engine handles movement, timing, collision, and state changes.
5. **Custom content is data.** User-made objects are saved descriptions that use known templates and verbs. They do not contain generated code.
6. **She is the living agent.** Chat Gracie, world Gracie, and her soul are the same person. The world engine is a separate subsystem, not a separate AI.
7. **The world mirrors Isaac's world where it makes sense.** Use real time, daylight, weather, rhythm, and presence. Take only what helps her share life with him, under his control.
8. **Contact goes both ways with manners.** She can reach out at fitting times. Isaac can visit, leave notes, and drop objects. Quiet hours and caps apply.
9. **Every meaningful change is an event.** Events are the history of the world. They feed the UI, the AI, memories, and traits.
10. **Phone draws, Pi simulates.** The Pi 5 does not render pixels. It runs rules, SQLite, and the mind.
11. **Build the sim first; design her doors from day one.** The world must work alone. It must also log events, describe what is nearby, and accept simple commands from the start.
12. **Build small loops first.** Each phase must work on its own.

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
- **Avatar:** Gracie is the one mind, one soul, and one avatar. The sim is her body and senses (section 10.7).

### 4.4 Clients and renderer

- Keep the current PWA and tabs. World shows the live game, Chat stays the conversation, Mind shows soul and journal. Add a creator screen for custom objects and places.
- The server sends snapshots and small event updates. The client keeps one store and redraws from it.
- Rendering: 3/4 top-down pixel view, 32x32 pixel tiles (locked in sections 10.1 and 10.7), four-direction walk sprites, depth sorting, a camera that follows Gracie, a lighting overlay, and weather particles.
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

### 4.6 Real-world mirror and contact

The sim gets a small, chosen set of inputs from Isaac's real world:

| Input | Use |
| --- | --- |
| Real time and time zone | The world clock, day and night, meals, sleep, and quiet hours. |
| Date and location at city level | Sunrise, sunset, season, and local weather. |
| Local weather | Rain, heat, cold, and clouds shape light, sound, and her mood. |
| Day of week | Slow mornings, work hours, late nights, slow Sundays. The rhythm comes from the weekday and coarse presence (section 10.5). |
| Presence signal | Active, away, or asleep. She uses it to pick good times for contact, not to watch him. |

Limits on the mirror:

- Only listed inputs. Each one can be turned off in settings.
- Never copy messages, files, browsing, or private content.
- Location stops at city level for weather and sunrise.
- If presence is not clear, she assumes nothing.
- Outbound contact respects quiet hours and a daily cap. Catch-up never sends a pile of old messages.
- Isaac can visit the world, leave a note, drop an object, or call her into chat. These are events she can find.

Catch-up after downtime is part of the time model. See section 5. The locked rules for inputs, presence, and contact are in section 10.5.

---

## 5. Simulation model

### Real time is the clock

- The world time is the real time on the Pi in Isaac's time zone. A day is 24 real hours, not a compressed game day.
- Sunrise, sunset, and season come from the real date and location. Weather comes from a local source when available, with a simple seasonal fallback.
- The day of the week shapes the rhythm. Mornings start slower. Late nights are quiet. Sundays are slow. Rain turns the lights warm.
- Needs are soft. They drift with real time and gently pull her choices. They never cause failure or death.

### Fast tick (every 1 second, no AI)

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

### Offline and catch-up

- The sim stores the last tick time.
- When the app starts, a short gap under two hours steps forward in coarse steps.
- A longer gap (hours or days) fast-forwards into one summary and one memory note. Plants grew. Food went cold. Sleep adjusted to the real night. The event log gets a "while I was away" note. It does not replay every missed second. The locked rule is in section 10.5.
- Catch-up never punishes Gracie or Isaac for downtime. It also never sends a pile of old messages.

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

- The same tabs stay (Chats, Files, Schedule, System, Gracie's World, Mind, Settings). World gets live updates and the creator screen. Chat gets no new mode; it is still how Isaac talks to her. Mind shows new traits and journal entries from the world.
- A small creator button in the World tab opens the custom object flow: text box, preview card, approve or edit.
- The world stays usable on the phone as a live view. Tap controls can come later.

### Functions and tools

- `world_interact` becomes the single door for world actions. Core verbs: move, use, take, put, sit, sleep, cook, eat, share, inspect. Object verbs: see section 10.3.
- The chat brain and the autonomy planner call the same tool. Results stay in the existing tool audit log.
- Other abilities, voice, memory, and homelab tools are unaffected.

### Hardware (Raspberry Pi 5, 8 GB)

- The engine state is small: a few zones, 10 to 100 objects, 2 to 3 entities. SQLite with WAL handles it easily.
- The 1-second tick is light CPU work. The 60-second behavior stays as it is inside the loop.
- Catch-up after downtime is a few calculations, not a replay of every missed tick.
- The phone does the drawing. The Pi sends small snapshots and updates over SSE.
- Model calls happen only on world creation requests and normal wake times. Item creation is one short call, not a loop.
- The sprite kit works offline. Image generation is optional and needs a cloud call.
- Sprites cost a few KB each. The event log is pruned. Database backup still works the same way.

---

## 10. Phase 0 rules (locked)

Approved by Isaac on 2026-12-29. These are the rules for Phase 1 and later. Change them only on purpose. Keep all rates, limits, and budgets in one constants table so they are easy to tune.

### 10.1 Map, tiles, and movement

| Rule | Value |
| --- | --- |
| First map | The current five-room Loft, one floor: desk, cafecito, synth, couch, balcony. |
| Map size | 48×32 tiles (1,536 cells; 1,536×1,024 world pixels). |
| Tile size | 32×32 pixels. |
| Phone zoom | 1.5× default (48 px per tile). Pinch from 1× to 2×. |
| Movement | Four directions, 3 tiles per second. |
| Server tick | 1 second. The phone smooths walking between updates. |

### 10.2 Soft needs

Keep the four needs she already has: energy, cafecito, curiosity, and vibe. Each runs from 0 to 100.

| Need | Drifts | Restores | Pull when low |
| --- | --- | --- | --- |
| Energy | −4 per hour while awake | Sleep +12 per hour; nap +6 per hour | Bed or couch |
| Cafecito | −5 per hour | One cup +25 | Espresso machine, mostly morning and afternoon |
| Curiosity | +4 per hour while idle | Reading, exploring, or tinkering −20 to −30 | Book, terminal, synth, or balcony |
| Vibe | ±8 per hour toward the room's base mood | Music, cozy light, Isaac present, good weather: +10 to +20 | Music, balcony, or chat |

- Bands: low 0–29, steady 30–69, full 70–100.
- A low need gives matching actions a weight of 1.5×. It never forces an action.
- One action moves a need by 15 to 30 points.
- After a long gap, needs settle at 40 to 80, based on the local time of day. No sad return.
- No failure, no death, and no guilt messages.

### 10.3 First objects and verbs

Ten objects cover every room and each base loop:

| Object | Area | State and loop |
| --- | --- | --- |
| BlackPi2 terminal | desk | work, journal, browse |
| Espresso machine | cafecito | brew → cup ready → drink; the cup cools |
| Kitchen stove | cafecito | cook → meal ready → eat; later used for waffles |
| Synth and vinyl deck | synth | turn on, play a track, raise vibe; folds in the Casio and contact mic |
| Bookshelf and current book | synth | read, advance the page, lower curiosity |
| CRT TV | couch | on and off, change channel, background company |
| Daybed (the existing canopy bed) | couch | sit, lie down, sleep at night; owned from the start |
| Couch | couch | sit, rest, hangout with Isaac |
| Neon lamp | any room | on and off, set the light palette |
| Balcony planter | balcony | water → grows with real hours → harvest |

- Core verbs: move, use, take, put, sit, sleep, cook, eat, share, inspect.
- Object verbs: brew, drink, read, play, water, turn on, turn off.
- Sparks stay in the database. No core action needs them.
- Old shop items stay as decor.

### 10.4 Clock, daylight, and weather

- Clock: Pi local time, real date and weekday, exact 24-hour day. Travel time switching comes later.
- Sunrise and sunset: calculated on the Pi from the date and city-level coordinates. No network needed.
- Weather: reuse the Open-Meteo helper in `world_sim.py` (no key, 30-minute cache, 3-second timeout). Move the hard-coded coordinates into Settings. If offline, use a simple seasonal fallback.

### 10.5 Contact, presence, and inputs

- Quiet hours: 22:00 to 08:00. She does not start contact then. She still answers if Isaac writes first.
- Unprompted contact: at most 2 per day, at least 2 hours apart, and stop after 2 unanswered. Reuse the existing guard.
- Presence: active if the app or chat was used in the last 15 minutes. Away after 60 minutes. Asleep during quiet hours. Add a manual Home/Away switch in Settings. No phone sensors.
- Inputs on by default: time, date, weekday, city-level weather, coarse presence.
- Inputs off by default: calendar, health or sleep data, exact location, app activity details, messages.
- Weekday rhythm: slow mornings, work hours, late nights, and slow Sundays come from the weekday and coarse presence, not from a calendar.
- Catch-up: a short gap under 2 hours steps forward in coarse steps. A longer gap gives one summary and one memory note. No queued messages.

### 10.6 Pi 5 build and data limits

- One new engine module, plus small rule and template files, in Python that is already installed. No new packages, no Node build, no Docker, no second service.
- A second background thread in `server.py` runs the 1-second tick. The existing heartbeat stays the slow, 60-second loop.
- State lives in memory. SQLite is the durable copy. Save a checkpoint every 10 to 15 seconds and on key events.
- The phone draws. The Pi sends a JSON snapshot and small updates over the live stream. Tile maps are JSON from a free editor. Sprites are small PNG files served by the existing static file handler.
- Shortest-path search (A*) runs only when a new destination is chosen. No model call from the tick.
- New tables sit beside the old ones. Old Loft data is copied once in Phase 2. A flag switches between old and new World views, so rollback is a flag flip.
- Design targets, not measured yet: 1,536 grid cells; 10 to 100 objects; 2 to 3 entities; snapshot under 50 KB; extra memory under 20 MB inside the existing 350 MB cap; a few milliseconds of CPU per second of tick cost. Phase 1 prints the engine's memory and tick time. Check them on the real Pi before Phase 2.

### 10.7 North star: look, mind, and view base (locked)

Approved by Isaac on 2026-12-29. These rules protect the final target: a cozy top-down pixel world where Gracie lives as the one mind and soul in her own avatar. The target has the living feel of Pino and the 3/4 top-down view of a pixel life sim like Stardew Valley. It is the north star for Phases 1 to 7, not a new phase.

**Look**

- View: 3/4 top-down pixel view. Floors are seen from above. Walls, furniture, and characters show their fronts. No isometric or 3D view.
- Keep the locked 32×32 tile grid (Cozy Farm Starter draws 16×16 tiles; adapt it). The camera follows Gracie. Draw what is lower on the screen in front. Add day/night light and weather particles.
- Art: original or properly licensed pixel art only, one shared palette, sprites on the tile grid. No copied game art.
- Do not use Stardew Valley files, characters, maps, music, UI, or names. Stardew Valley is a reference for view and warmth only.
- Art source stays open for Phase 2: a pixel kit, generated art cleaned to the palette, or another licensed source, approved by Isaac. The checked free and open art packs and their downloads are listed in `docs/pixel-packs.md` and `art-packs/`. The chosen art direction, palette, and first mockups are in `docs/art-overhaul.md`.

**Mind and soul**

- One mind, one soul, one avatar. Gracie's own mind and soul make the choices. Chat, world, journal, traits, and mood are the same Gracie.
- The sim is her body and senses. It shows her where she is, what is near, how she feels, what time it is, and what just happened. She acts through it.
- The world lists which moves are possible and checks every move. The engine accepts or rejects the move and logs the result.
- Needs, clock, object timers, and weather run every second without a model. The world keeps running by rules when she is not thinking.
- A stand-in driver exists only for engine tests and the demo. It never lives in her world. Phase 4 replaces it with her real mind.
- The 1-second tick never calls a model. Her mind runs at the slow wake rhythm plus event wakes.

**Engine and view base**

- Our Python engine stays the one world owner and runs on the Pi. The Pi keeps Python that is already installed. No Node, Godot, Docker, or second service joins the Pi.
- The phone view starts from [Cozy Farm Starter](https://github.com/aquumgifts/cozy-farm-starter). Its code is MIT and its art and sounds are free to use with credit, not MIT. It is plain JavaScript with no build step. Fork only what fits the phone view, keep its license file, and keep the art credit. The phone draws the world; the Pi sends small snapshots and updates.
- [My City](https://github.com/cesswhite/my-city) and [LumenTown](https://github.com/3185140166/LumenTown) (both MIT) are references for life-sim design and agent links. Reuse their code or art only where it fits, with credit and license notices.
- Godot, MonoGame, Unity, and Node game stacks are not used for the world.

**Things to do**

- The world will give her real things to do, not only a room of trinkets. The first real activities start with the 10 first objects in Phase 2: cook, read, play music, work, and tend the planter. Projects, hobbies, and new places grow in Phase 7.
- The full list of activities, and any game-like systems, are left open for a later decision. Existing first-release non-goals stay as guidance. No new guard is locked here.

---

## 11. Build order

The sim comes first, as its own working system. Design the doors for Gracie from day one: the event log, the nearby-object report, and the action list. Then move her in. Each phase leaves the app working and testable and adds one layer toward the north star in section 10.7. The Stardew-style look first shows on the phone in Phase 3. The Pino-style life starts in Phase 4, when Gracie's real mind moves into her avatar.

| Phase | Scope | Done when |
| --- | --- | --- |
| **Phase 0. Small rules on paper** | Locked in section 10: Loft map, tile size, walk speed, real 24-hour clock, soft needs, first verbs, 10 first objects, data limits, quiet hours, and contact caps. | Rules are locked in section 10. No code. |
| **Phase 1. Sim core with no screen** | Grid map, walls, pathfinding, one moving entity, fast tick, real clock, day/night, soft needs drift, object states, and the event log. Add a stand-in driver: a simple rule script, not AI. | The stand-in driver brews coffee, drinks, sits, and sleeps through one real day from the command line. No AI and no screen. |
| **Phase 2. The real Loft and real time** | Import the Loft as a tile map with pixel sprites and walk animation in the locked 3/4 top-down look (section 10.7). Give the 10 first objects real states and rules. Add real time, sunrise and sunset, weather input, offline catch-up, and a window that shows Isaac's time and weather. Test the report and command doors with a fake mind. | The Loft runs by itself on real time with the stand-in driver. The fake mind can read the report and give a command. Old Loft data is migrated. |
| **Phase 3. Phone view** | Start the tile renderer from Cozy Farm Starter (MIT plain JavaScript, no build step). Add the 3/4 top-down view: the camera follows Gracie, depth order, day/night, and live updates. Use a new route or a "World v2" tab first. | Isaac can watch the stand-in driver on his phone in real time in the locked look. The old World tab still works. |
| **Phase 4. Move Gracie in** | Gracie's own mind and soul move into her avatar. Replace the stand-in driver with her real planner through the same report and command doors. One slow wake picks a goal. The engine walks and acts. Events go back to chat. Add presence, notes, visits, and capped messages. | She chooses and finishes a goal on her own, and chat can talk about it. Notes and visits work both ways. The old World tab retires. |
| **Phase 5. Soul link** | Meaningful events become reflections and traits. Traits bias choices. Shared mood drives lighting and music. | A few real days change her traits and her choices. |
| **Phase 6. Custom objects** | Object registry with built-in and custom types, behavior templates, text-to-description step, validator, sprite kit, preview and approve card, and placed instances. Replace the cosmetic freeform craft. | Isaac types an item, approves it, and it appears in the world with real state, verbs, and effects. |
| **Phase 7. Grow the world** | Balcony garden, outdoors, custom places, seasons, pets or neighbors, things to do (projects, hobbies, growing and making things), and sound. | A new place from text works. Gracie can walk there and live in it. |

### First target

Aim for one small complete piece first: one room, real clock, three objects, a stand-in driver, and an event log, all running from the command line. Then grow it room by room. Do not start with art, the AI, or custom objects.

### Why this order

- The sim must be watchable and stable before a mind lives in it. A weak sim makes every AI problem harder.
- Real time goes in at Phase 1, not later. Catch-up and soft needs shape the data from the start.
- The report and command doors are tested with a stand-in and a fake mind before real Gracie arrives.
- The phone view stays a window, and the old tab is a safety net.
- The soul link and custom objects need real rules and a real planner first.

### Two rules to hold

- Do not wait for a perfect sim. Test the Gracie connection at the end of Phase 2 with a fake mind.
- Do not build game features she will never use, like combat, quests, or scores.

---

## 12. Risks and open questions

### Risks

| Risk | Mitigation |
| --- | --- |
| Scope grows too large. | Build phases in order. Keep each one playable and small. |
| The model is slow, offline, or costly. | Rules run the world, and a stand-in driver can test it without AI. Utility scoring covers decisions. Model calls stay on the wake rhythm and on item creation. |
| The world feels empty without AI. | Add small real loops to the sim first. Test with the stand-in driver. |
| She has nothing real to do. | Give her projects and activities with real results, not only decor. |
| Real-world mirror feels invasive. | Use only the listed inputs. Make each one switchable. Stop location at city level. Never copy messages or private content. |
| She feels needy or ignores boundaries. | Quiet hours, a daily contact cap, and no guilt. Catch-up never sends old messages. |
| Catch-up invents too much. | Coarse steps for short gaps. One summary note for long gaps. Cap what can change while away. |
| Art style drifts. | Use the pixel parts kit and palette first. Review generated art before approval. |
| Prompts get too large. | Send nearby or relevant objects only. Keep the perception report short and structured. |
| Existing Loft data is lost. | Write migrations for `world_state`, `items`, Sparks, and intentions. Back up the database first. |
| Custom items break balance or safety. | Data-only definitions, fixed templates, effect caps, preview and approval, and delete controls. |
| Phone performance drops. | 30 fps cap, static layer caching, small updates, and a view-first mode. |

### Open questions for Isaac

The Phase 0 and north-star questions are locked in sections 10 and 10.7. Still open for later phases:

- Art source: pixel parts kit only, or allow an image generator with cleanup?
- Phone control: live-view window only at first, or tap-to-move and tap-to-use on day one?
- What should she be able to do in her world beyond the first objects: what projects, hobbies, work, or things to grow and make?
- Which game-like systems, if any, fit later (for example goals with progress)? Existing first-release non-goals stay as guidance; no new guard is locked.
- Should custom items enter the catalog for Gracie to buy, or only appear when Isaac places them or a recipe makes them?
- How many custom objects should be allowed at first?
- Should item creation require the cloud brain, or also work with the local model and a template fallback?
- Which new place comes first: balcony garden, yard, park, or a small shop?

---

## 13. Glossary

- **Sim:** short for simulation. A model of a place and its rules that runs over time. Here it is a real-time life sim, not a game.
- **North star:** the final target that guides every phase. It is not a phase itself.
- **Avatar:** Gracie's body in the world. Her one mind and soul see and act through it.
- **Real clock:** the actual time on the Pi, not a game timer.
- **Tick:** one short step of the simulation. The fast tick runs rules on a timer. The slow wake lets the mind choose a goal.
- **Soft need:** a gentle pull on her choices, like energy or cafecito. It never causes failure.
- **Stand-in driver:** a simple rule script that tests the sim before Gracie's mind is connected.
- **Quiet hours:** times when she does not start contact on her own.
- **Catch-up:** fast-forwarding the sim after downtime, using the saved last tick time.
- **Zone:** one map or area, such as a room, a garden, or a shop.
- **Template:** a reusable behavior blueprint with fixed verbs, states, and effects. Custom objects pick a template; they do not invent new code.
- **Spec:** the structured description of an item or place, made from the typed name before validation.
- **State:** the saved condition of an object, such as `warm` or `eaten`, or of the world, such as energy and mood.
- **Event:** a record of something that happened, with actor, time, and details.
- **SSE (Server-Sent Events):** a one-way live stream from the server to the browser. The chat stream already uses it.
- **PWA:** the installable web app that runs on the iPhone and talks to the Pi.
- **Snapshot:** a small JSON copy of the world state that the server sends to the phone. The locked limit is under 50 KB.
- **A\* (A-star):** a shortest-path search on the tile grid. The engine runs it only when a new destination is chosen.
- **Checkpoint:** a full save of the in-memory world state to SQLite. The engine saves every 10 to 15 seconds and on key events.
