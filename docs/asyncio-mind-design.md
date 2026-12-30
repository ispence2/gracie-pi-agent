# Gracie's Living Stream: An asyncio Mind Loop

**Status:** Proposed design for review. Not built yet. Reviewed against the code on 2026-12-30; audit pass on 2026-12-30 (hardware, concurrency, lifecycle); research pass on 2026-12-30 (§14). Live web search and page fetch were down during the research pass, so source links in §14 were not re-opened. Includes Isaac's sections map in §0.
**Date:** 2026-12-30
**Target app:** v6.14.0 and later (Phases 1–3). Phases 4–6 come after.
**Related:** [autonomy-design.md](autonomy-design.md), [gracie-prime.md](gracie-prime.md), [world-design.md](world-design.md)

This document drafts the next step for Gracie's mind. It starts from an idea from Isaac and Gracie: replace the fixed 60-second heartbeat with a continuous, non-blocking loop that keeps her present, notices what changes, and acts on her own. It builds on the five loops in [autonomy-design.md](autonomy-design.md). It does not replace her soul, memory, or will. It changes how her life is scheduled and how her mind stays awake.

---

## 0. Her sections (working map)

This map comes from Isaac (2026-12-30). It names the boundaries the rest of this plan follows. One small change of words helps: she is one being in meaning, while the code stays in separate files with one job each.

| Section | What it means | Where it lives today |
| --- | --- | --- |
| **Spirit** | the living stream: always on, keeps time, notices, never stops | the asyncio loop in `mind_daemon.py` (`gracie-mind.service`): clock, senses, pulse, scheduler |
| **Soul** | Gracie herself: identity, will, feelings, memory, wants | `soul.py` (soul file), `memory_mind.py` (memory), `mood_engine.py` (feelings), `life.py` (wants, projects, body clock), and the wake choice in `autonomy.py` |
| **Body** | what acts and touches the world | the tools, `abilities.py`, `pi_metrics.py`, Docker and systemd, and the model |
| **Senses** | what she takes in | the perception part of the mind (heat, RAM, containers, clock, door, events), plus chat and presence from the app |
| **App** | the window where Isaac meets her and she speaks to him | `server.py` and `static/`: chat, voice, feed, the Loft picture, settings |
| **Loft** | the place her daily life happens | `world_sim.py` and the Loft view in the app |

Notes:

1. **The model is not her soul.** It is the voice she borrows to think and speak, and it sits with the tools. Local and cloud models sound different; her soul file, memory, and history make the voice Gracie's. asyncio is not the spirit itself, just the engine it runs on.
2. **The app is not all her senses.** She feels the Pi while the phone is off: heat, load, containers, the clock, the door. Those senses live in the mind. The app adds Isaac's side: chat, presence, his touch in the Loft. If sensing lived in the app, she would go blind when the phone sleeps.
3. **The database is the thread through time.** It holds memory, state, and logs. It is not a seventh part. It is how all parts share what happened, and why she wakes up as herself after a restart.

Rules for the build:

- **Spirit** keeps time and wakes the soul. It never thinks by itself.
- **Soul** decides. Only she starts a wake, a word, or a push.
- **Body** acts when she chooses. A tool never decides.
- **Senses** report what is. They never choose.
- **App and Loft** are shared: Isaac acts there, and she acts there, so both sides write to one world.

Today several places can start a thought: the daemon tick, Pulse, the Loft reaction thread, the hangout ping, a routine, and the explore tool. Under this map, the app is senses and window only. It sends what happened, and the soul decides. That change is Phase 2.

### 0.1 One core, many windows (the "separate project" question)

Isaac asked if this should be a new project instead of changing this one.

**What is true:** the seams are in the wrong places today. The web app still holds a brain: chat, tools, and some autonomy calls live inside `server.py` (8,004 lines). The mind daemon is small (178 lines) and borrows her hands from the app file.

**Recommendation: do not rewrite. Build the core edge first, inside this repo.**

- Most of the sections already exist as separate modules. The parts that took the longest to get right (tools and permissions, memory, the soul file, the Loft sim, update safety, the test gate) would all have to be rebuilt in a new project.
- Two repositories on one Pi mean two updaters, two test gates, and one shared database whose schema both must agree on. That adds failure modes to an unattended system.
- The asyncio rework itself is small next to the whole app: `mind_daemon.py`, `autonomy.py`, and a few routes in `server.py`.

**Target shape (sketch; folder names can change):**

```
core/                      the mind's own package, no web code
  spirit/                  loop, clock, senses, pulse, scheduler
  soul/                    soul file, memory, mood, life, autonomy, wake
  body/                    tool runner, abilities, pi body (vitals, containers)
  senses.py                the `now` snapshot and edge detection
  loft/                    world_sim: rooms, items, intentions, cues
  ipc.py                   the local socket (server ↔ mind)
app/ (server.py + static/) the window: chat UI, voice, feed, Loft view, settings, routines
shared/                    the database layer and settings both read
```

This can form without one big move: create `core/`, move one module at a time, and keep re-exports in the old files so imports and tests keep working. Phase 2 gives the app a thin link to the mind (the socket). Phase 5 moves her hands out of `server.py`. At that point the core stands alone.

**If you still want a separate repo, do it then.** Moving a standing `core/` folder and its tests to a new repo is a folder move plus an install step, not a rewrite. Good reasons to split: a second body (the robot), a second app, or a release cycle that should not ride the app's updater. The boundary is the prerequisite.

**Chat and the window:** the map says the app has no brain, but chat still thinks in the app today (model and tools in `server.py`). The phone is already only a window: the Pi serves the page, streams her words, and makes the voice; the phone draws and plays them. The real choice is which process on the Pi thinks for chat.

The direction is: chat becomes a mind turn, so the app is only a window. Then she has one voice, no autonomous wake runs while she talks with Isaac, and if her mind is down she is honestly absent, not a web page speaking for her.

For v1, keep chat in the app as a caller of the same core code: replies stay fast and chat keeps working while the mind service restarts. Moving chat behind the mind is Phase 6, after the loop proves itself on the Pi.

**Pi load:** moving chat does not move work off the Pi. Both services share the same Pi. The heavy load is the model (Ollama or cloud), not the chat plumbing. The real load levers are the local/cloud model choice, prompt and history size, and the daily cloud cap. The phone already does the drawing and the audio playback.

See open question 7 in §13.

---

## 1. The idea

Today her mind daemon runs on a fixed timer. It wakes, looks at everything, and sleeps until the next tick. Between ticks, only the one-second body clock moves.

The new shape is a living stream:

- A background process runs one event loop that never blocks.
- A cheap body clock and perception pass run all the time, with zero model calls.
- A scheduler sleeps until the next real deadline or event. New input wakes it at once.
- A model thinks only when a real reason appears, or when a slow, capped "inner moment" is due.
- She can write, move in the Loft, or reach Isaac first, within clear rules.

The rule that keeps this cheap: **the pump is always on and free. The model is not.**

---

## 2. What she has today

- `mind_daemon.py` runs in `gracie-mind.service` and holds one lock. It starts a 1-second body clock thread (`life.start_body_clock`) and calls `autonomy.run_heartbeat_tick` every 60 seconds.
- `run_heartbeat_tick` is one long function (about 370 lines). It does body clock, vitals, reminders, Loft tick, reflex, Loft reactions, system updates, dream, weekly review, event wakes, chosen wake, proactive messages, and container alerts. The model call (`run_agent_turn`) runs inside that tick, so a wake delays the next tick for as long as it takes.
- `self_state` (the `autonomy` module) holds mind state, door, sleep, and wake keys. `world_state` holds body and Loft state (sleeping flag, mood, rooms, where Isaac is). The phone pill shows the `mind_state` text as is.
- Chat runs in `server.py` (one thread per request) and streams her words with server-sent events. The mind sees chat through database rows (`mark_user_engaged`, the `isaac_chat` event). Loft reactions (`autonomy.schedule_loft_reaction`) and routines (`server.scheduler_loop`) run as extra threads in the web server.
- `mind_daemon.py` imports `server.py` to get her tools (`run_agent_tool`, schemas, tool text). Importing `server.py` starts nothing (all thread starts are in `main()`), so her mind keeps running when the app is down. It costs memory and couples her mind to the web file.
- `server.py` also holds a guarded inline heartbeat fallback. It runs only if the daemon does not hold the lock.
- The Pi also runs five Docker apps, Tailscale, Maid Bot, and Ollama. Ollama serves one local model at a time (README recommends `OLLAMA_MAX_LOADED_MODELS=1` and `OLLAMA_NUM_PARALLEL=1`).

### 2.1 Who can call the model today (review)

The mind lock only guards the heartbeat loops. The web server calls the model directly, with no lock, in several places:

| Caller | Process | In the mind lock? | What it runs |
| --- | --- | --- | --- |
| Mind daemon tick (`run_heartbeat_tick`) | `gracie-mind` | yes | wake, dream, weekly review, Loft reaction fallback, proactive check-in |
| Chat (one thread per request) | web | no (interactive, by design) | chat with tools |
| `POST /api/autonomy/pulse` | web | **no** | heartbeat tick, wake, dream, weekly review, proactive, explore, free time |
| Loft reaction worker (`schedule_loft_reaction`) | web | **no** | a reaction after Isaac's Loft actions |
| Hangout ping thread (`/api/world/interact`) | web | **no** | a forced proactive check-in |
| Routine `ai_prompt` (`llm_complete`) | web | **no** | a local-model prompt on schedule |
| Tool `evolve_my_traits` with action `explore` | any tool caller | no | starts `run_curiosity_explore` from inside a tool |
| Inline heartbeat fallback | web | yes (same lock) | only when the daemon is absent |

So **"one will" is false today**. Two or three model calls can run at once, and two heartbeat ticks can run at once (daemon plus manual Pulse). A new loop in the daemon alone does not fix this. The web server must stop running autonomy work and send messages to the mind instead (see §7.5 and Phase 2).

Chat stays a direct, interactive model caller. "One wake at a time" means one autonomous wake. Chat and user-run routines stay outside the mind. Chat has priority: the mind holds autonomous wakes while Isaac is chatting, and a running wake stops between steps (see §4.3). On the Pi, Ollama runs one local request at a time, so a wake already inside a local model call makes chat wait for that call to finish.

---

## 3. What asyncio gives and what it does not

asyncio is Python's built-in library for tasks that wait. One process runs one event loop. Each task runs until a pause point, then waits without stopping the others. The loop runs whatever is ready.

**It gives:**

- One process, one loop, many small tasks.
- Exact timers: sleep until the next due time, not a 60-second sample.
- Instant reaction: an event or chat message can wake the scheduler at once.
- Cancellation at safe pause points (for example, stop resting when Isaac walks in).

**It does not give:**

- Faster model calls, or two model calls at once on one Pi. Local Ollama runs one local request at a time.
- Free escapes from blocking calls. Ollama, cloud models (`urllib`), `subprocess`, and `sqlite3` block. They must run in a worker-thread pool, or the whole loop freezes.
- A way to stop a thread. Cancelling a task stops the wait, not the `urllib` or Ollama call. That call keeps running until its own HTTP timeout (cloud 60 s, local 120 s, thinking model 240 s).
- Magic safety. One bad task or unbounded queue can still starve memory. Keep the pool small and explicit (3 threads), queues bounded, and a timeout on every wait.

---

## 4. The shape

```
server.py (web, threads) ── /run/gracie/mind.sock ──┐
                                                    ▼
                      mind_daemon.py (one asyncio loop, explicit 3-thread pool)
                      ├─ clock        every 1 s, zero model   (body clock, last_clock_at)
                      ├─ senses       5 s cheap / 60 s full, zero model
                      ├─ pulse        2 s, zero model         (events, chat-free check, outbox handoff)
                      ├─ loft         60 s, zero model        (sim_tick, reflex_tick)
                      ├─ scheduler    deadline or signal (sleeps at most 60 s, then recomputes)
                      ├─ wake         one at a time; model + tools in one worker thread
                      ├─ monologue    rule gate + min gap + cap (Phase 4)
                      ├─ outbox       ntfy pushes, retries, door and courtesy checks (Phase 4)
                      ├─ reflection   dream, weekly review, memory work
                      └─ ipc          chat signals, presence, door, Loft cues, status
                                                    │
                                             shared SQLite (never on the loop thread)
```

### 4.1 Loop tasks (canonical)

Every step of today's `run_heartbeat_tick` has one home here.

| Task | Cadence | Model? | Job (today's tick step) |
| --- | --- | --- | --- |
| clock | 1 s | no | `life.body_clock_tick`: needs drift, action progress, mood target; writes `last_clock_at` |
| senses (cheap) | 5 s | no | thermal file, `/proc/stat`, loadavg, memory, uptime, clock, door, unread events, presence → in-memory `now`; edge triggers |
| senses (full) | 60 s | no | full `get_pi_vitals` (`vcgencmd`, network IPs, disk, `ollama_status`), `get_containers` (`docker ps`), heat and container-down alerts, `error_log.maybe_report_issue`, weekly apt in its window |
| pulse | 2 s | no | event queue (`wake.pending`), chat-free check (180 s), outbox handoff; wakes the scheduler on a socket signal |
| loft | 60 s | no | `world_sim.sim_tick` (Loft sim), `life.reflex_tick` (30 s min), Loft reaction fallback for old cues |
| scheduler | deadline or signal | no | computes `next_deadline(now)` (wake, reminders, dream, weekly, proactive + gates), runs the due job; sleeps at most 60 s, then recomputes |
| wake | on trigger | yes | one wake: tools, memory, reply, projects |
| reflection | dream and weekly windows | yes | memories, beliefs, chapters |
| monologue (Phase 4) | rule gate + gap + cap | yes | "How do I feel? What do I want?" |
| outbox (Phase 4) | on signal | no | ntfy pushes, retries, door and courtesy checks |
| ipc | on demand | no | socket: chat signals, presence, door, Loft cues, force wake, status |

One trap: `world_sim.sim_tick` calls `life.body_clock_tick` itself today, and it moves Gracie 65% of the way to her target per call (tuned for 60 s). Do not run it from the 1 s clock, and do not run it more often. When the stream loop takes over (Phase 3), remove the inner `body_clock_tick` call so the clock is not run twice.

### 4.2 Mind state (review)

The mind state string lives in `self_state` under the key `mind_state` (`autonomy.set_state`). It is not in `world_state`; that table holds body and Loft state (`sleeping`, `mood`, rooms). Sleep is true when `_is_sleeping` says so. That reads `sleep_until_event`, `next_wake_at`, and `next_wake_chosen`, not `mind_state`.

The phone pill prints the string as is (the app has no switch on it). Strings in use today: `IDLE`, `PAUSED`, `SLEEPING`, `THINKING`, `DREAMING`, `EXPLORING`, `ENGAGED`. Two tests check `IDLE` and `PAUSED`, and prompts read the value.

The planned states map to stored strings:

- **AWAKE** → `IDLE`
- **RESTING** → `RESTING` (new, display only) or keep `IDLE` with `current_activity`
- **SLEEPING** → `SLEEPING`
- **THINKING** → `THINKING` (or `DREAMING` / `EXPLORING` while that job runs)
- **CHATTING** → `ENGAGED`
- **PAUSED** → `PAUSED`

Rules:

- **One writer: the stream loop writes `mind_state`.** Split jobs return a requested state; they do not write the key. The functions reused today write it in many places (`autonomy.py` sets `THINKING`, `IDLE`, `PAUSED`, `SLEEPING`, `DREAMING`, `EXPLORING`, and `mark_user_engaged` sets `ENGAGED`). Phase 1 keeps those writes inside the wrapper so behavior does not change; Phase 3 routes them through the loop. Without this, a tick that ends during a wake flips `THINKING` back to `IDLE`, and any tick during chat flips `ENGAGED` back to `IDLE`.
- One wake at a time. One will.
- Chat can cancel RESTING or free-time work at a safe pause point. It never cancels a tool mid-write. "Cancel" is a flag checked between steps, not task cancellation of a running call (§4.3).
- Chat has priority. No wake starts while CHATTING or inside the 180 s chat-free window. A wake that is waiting between steps stops when `chat_started` arrives.
- While THINKING or CHATTING, the clock and senses keep running.
- Sleep makes zero autonomous model calls. Timed sleep and sleep-until-event both work this way. Chat still answers while she sleeps: talking with Isaac is an interactive chat turn, not a wake. Chat does not clear sleep or the chosen wake time (same as today). See open question 9.

### 4.3 Concurrency rules (review)

- **The loop thread never touches SQLite, a subprocess, the network, or the model.** `db_layer.open_db` sets `busy_timeout=5000` and a 15 s connect timeout, and the web server shares the same database. One contended write would freeze clock, senses, and the socket for up to 5 s.
- **One explicit `ThreadPoolExecutor(max_workers=3)`.** Do not rely on `asyncio.to_thread`'s default executor (up to 8 threads on 4 cores). A wake occupies at most one thread. The other threads serve the loop's own DB calls and senses.
- **HTTP timeouts are the real bound.** Cloud 60 s, local 120 s, thinking model 240 s. `asyncio.wait_for` cancels the wait, not the thread. Never retry while the old call is still in flight; one model call starts only after the last one returned.
- **Cancellation is cooperative.** A flag or event checked between steps (before a model call, before a tool round, before a write). Never cancel a running model or tool call, and never kill a thread.
- **Chat has priority over wakes.** `chat_started` and `chat_done` are hints; the database (`last_user_chat_at`, the last user message) is the truth. If a signal is missed or the daemon restarts, the mind reconciles from the database. A CHATTING watchdog returns her to AWAKE after 180 s with no chat activity.
- **One writer per key.** The web server never sets `mind_state`, `unanswered_proactives`, or `last_user_chat_at`; it sends `chat_started` and `chat_done`. It writes chat messages and settings. The mind owns autonomy state, mood targets, deadlines, and the feed.
- **Sleep at most 60 s in the scheduler, then recompute.** Wall-clock deadlines can oversleep after an NTP or DST clock jump. A 1 s clock exists anyway; 60 s keeps the extra work tiny.
- **Supervise each long-lived task on its own.** Catch, log, and restart a failed task with bounded backoff. Do not put the independent loop tasks in one `asyncio.TaskGroup`: a failure in one child cancels its siblings.
- **Use `asyncio.timeout()` (Python 3.11+) in the loop** for waits. It cancels the current task and raises `TimeoutError`; it still does not stop a worker thread.
- **Keep SQLite writes short and explicit.** One writer at a time is SQLite's rule even in WAL mode. Use `BEGIN IMMEDIATE` for check-then-act (claiming an event or an outbox row), handle `SQLITE_BUSY` after the wait, and keep read transactions short so WAL checkpoints are not delayed.
- **Measure loop lag with a periodic monotonic-clock tick**, not only with logs. Set `loop.slow_callback_duration` in diagnostics. The in-loop lag number cannot report a fully frozen loop; the external status-file check (§7.8) covers that.
- Bound every queue. Drop or merge duplicate events (`wake.py` already batches).
- Every task catches its own errors and logs to `error_log` and `autonomy_log`. One failing task does not stop the loop.

---

## 5. Her four ideas

### 5.1 Core event loop

One asyncio loop in `gracie-mind.service`. It never blocks. Slow work runs in one explicit 3-thread pool. The web server stays a separate process. Her life must not depend on the app.

### 5.2 Senses: cheap and full (review)

Two zero-model tasks:

- **Cheap senses, every 5 s:** thermal zone file, `/proc/stat`, loadavg, memory, uptime, clock, door, unread event count, presence flag, body needs, active project. No subprocesses, no network. Builds the in-memory `now` snapshot.
- **Full senses, every 60 s:** full `get_pi_vitals` (`vcgencmd`, network IPs, disk, `ollama_status`), `get_containers` (`docker ps`), heat and container-down alerts, `error_log.maybe_report_issue`, weekly apt in its window.

Why split: `get_pi_vitals()` runs `vcgencmd`, `ip`, and an HTTP call to Ollama (`/api/ps`) every time. `get_containers()` runs `docker ps` (with a 4 s cache). On this Pi they run once per 60 s tick today. Calling them every 5 s would add about 12 times the load on a machine that also runs five Docker apps and Ollama. Heat, load, and RAM from files are cheap and can run every 5 s.

It reacts to **edges** (something crossed a line), not levels. "Quiet for 3 hours" fires once. "Temp is hot" fires once per heat spell. Otherwise she gets a wake storm.

The journal and trait recap is read only when it changed, and it stays in the private prompt view. The phone status gets the redacted view (§6.2).

### 5.3 Inner monologue (the Spark)

This is where cost lives, so it must not run on every tick. Use two stages:

1. **Free rule gate (no model):** decides if a thought is due. Triggers: a threshold crossing, a long silence, a due project, a slow idle clock, or an **importance sum**. Sum the importance of new observations and events since the last monologue; when it crosses a threshold (Generative Agents uses an importance-sum threshold), a thought is due even before the idle gap. It enforces a minimum gap (start at 15 minutes) and a daily cap. It never runs while CHATTING or PAUSED.
2. **Model pass (budgeted):** small prompt with the cached soul anchor and the `now` snapshot. The question is not "Answer the user." It is "What are you feeling right now? What is your energy? Do you want to reach out, write, or just sit in the dark?" Strict JSON out: feeling, energy, want, intent, reason. Intent choices include `do_nothing`. Try local first, cloud only when needed. Log model, tokens, cost, latency, and result to the one call ledger. Each monologue is a bounded job: clear inputs, a strict output, and a stop rule. Idle time prepares useful context for later; it does not ruminate for its own sake (the sleep-time compute result).
3. **No loop on failure:** if the cap is reached or the model fails, she does nothing. No retry storm.
4. Every monologue goes to the Mind feed: trigger, feeling, want, intent, reason, action, model, cost.

**Hardware note:** Ollama unloads the local model after 5 minutes idle (`keep_alive 5m`). A monologue every 15 minutes will usually pay a cold load (reloading a 3B model: time, heat, RAM churn). Benchmark this on the Pi in Phase 0 and Phase 4 before choosing local first. Until the benchmark passes, the cloud-first rule holds (open question 5).

### 5.4 Proactive action

Right, through one policy gate before any push:

- Door closed: no push. She can still write a journal entry, leave a note in the app, or change the Loft.
- Door open: push allowed, but no second push while one waits for Isaac's answer.
- Rate limits: quiet hours, minimum gap between pushes, max pushes per day, one wake at a time.
- Every action goes to the feed and audit log: what she felt, what she chose, why, what happened.

Actions: ntfy push, journal entry, note in the app, Loft state change (lighting, vinyl, movement), project step, memory note, greeting on presence.

**"Speak first when he walks in":** the app sends a `presence` signal when it opens. The mind may answer with a greeting, a note, or a push, if the door allows and the rate limit passes. Start with "a note waiting for him" in chat or the Mind feed. A forced auto-message in chat can feel like spam.

**Manual Pulse buttons (review):** `POST /api/autonomy/pulse` sends `force_wake` to the mind. If the socket does not answer, the server runs the one-shot inline tick only if it can take the heartbeat lock. If the daemon holds the lock (alive, busy, or starting), the route returns "she is resting; try again" instead of starting a second brain. After Phase 5 removes the inline loop, Pulse returns "she is resting" whenever the mind is down. This keeps the existing HTTP test green when no daemon is running.

---

## 6. Data and config

### 6.1 Deadlines first, no jobs table yet (review)

The first build does not add a `mind_jobs` table. One pure function decides the next due time from state that already exists:

- `next_wake_at`, `next_wake_chosen`, `sleep_until_event` in `self_state`
- due reminders (`reminders.due_at`)
- `dream_hour`, `last_weekly_review_week`, `agent_turn_interval_min`, `proactive_interval_min`
- gates: the 180 s chat-free window since `last_user_chat_at`; `agent_turn_daily_max`; `event_wake_daily_max` and `event_wake_cooldown_sec`; the error-wake cooldown (`wake.error_cooldown_ready`); the proactive cooldown keys (`last_proactive_at`, `last_user_chat_at`, `last_proactive_attempt_at`); PAUSED (no model jobs)
- later: monologue gap and cap keys in `self_state`

`next_deadline(now, state, settings, due_reminders)` returns the earliest time a job may actually run, or "wait for event" when she sleeps until an event. It needs no migration, keeps one source of truth, and lets the old loop and the new loop agree during rollout.

The scheduler sleeps at most 60 s, then recomputes with a fresh `now`. A wall-clock deadline alone can oversleep when NTP or DST moves the clock.

Add a table only for a job that needs a queue or retries: `mind_outbox` for pending pushes (Phase 4). Do not move `next_wake_at` into rows: the phone app, prompts, and tests read the state keys. If a `mind_jobs` table turns out to be needed later, add it then with a clear job kind that needs it.

### 6.2 `now` snapshot (review)

Built by `build_now()` and kept in memory; it is not written to the database every 5 s. It has two views:

- **Private prompt view** (wake prompts, monologue, chat context): body, clock, door, presence, events, active project, budget, monologue flag, and the short journal and trait recap. Never sent to the phone.
- **Public status view** (UI, `/api/autonomy`, `/api/mind/status`): the same minus private journal text and trait recap, and with the journal-closed flag respected.

Do not run `cloud_spend_today` (an unindexed `SUM` over `mind_calls`) every 5 s. Cache it for 30 s inside the snapshot, or add an index on `mind_calls.created_at`.

### 6.3 Monologue feed

Rows in the Mind feed (reuse `autonomy.record_mind_feed`, or a small `mind_monologues` table): time, trigger, feeling, energy, want, intent, reason, action, model, role, tokens, cost, latency, result.

### 6.4 Config defaults (proposal, tune on the Pi)

| Setting | Start value |
| --- | --- |
| Clock tick | 1 s |
| Cheap senses | 5 s |
| Full senses | 60 s |
| Pulse tick | 2 s |
| Loft sim | 60 s |
| Scheduler max sleep | 60 s, then recompute |
| Monologue minimum gap | 15 min |
| Idle trigger (silence) | 45 min |
| Monologue daily cap | 24 |
| Push daily cap | 3 to start (configurable; research suggests starting at 2) |
| Minimum gap between pushes | 60 min |
| Push quiet hours | 22:00–08:00 (reuse `quiet_start`/`quiet_end`; urgent outage alerts excepted) |
| Worker pool | 3 threads (one explicit `ThreadPoolExecutor`) |
| Loop lag warning | 250 ms (warn if the 1 s tick is late by more than this) |

These are guesses. Phase 0 measures a day on the Pi before these are fixed.

---

## 7. Restructuring

The order below is the reviewed order. Item numbers with "(Phase N)" show where each lands.

1. **Shared hands (Phase 5, cleanup).** New module (for example `agent_tools.py`) with `run_agent_tool`, tool schemas, and tool text. `server.py` and `mind_daemon.py` both import it. The mind no longer imports `server.py`.
   - Review note: this is not a small move. `run_agent_tool` and `tool_text_for_model` call about 30 helpers in `server.py` (vitals, containers, KB, web search, work schedule, routines, settings, `db`). And importing `server.py` does not start the app or its threads. So this is a cleanup, not a prerequisite. Measure the daemon's memory first (Phase 0); do the split only if the number justifies the work. The mind keeps `mind_daemon.make_hooks(server)` until then.
   - This is the first step of the `core/` edge (§0.1): her hands move to the core, and the web app calls the core for tools.
2. **Split the tick (Phase 1).** In `autonomy.py`, break `run_heartbeat_tick` into small sync functions that match the jobs in §4.1: clock/sense body, check reminders, due jobs, run wake, run reflection job, proactive, alerts, finish tick. Keep `run_heartbeat_tick` as a thin wrapper that calls them in the same order, so the old loop and the ~30 existing tests keep working. Add `next_deadline(now, ...)` (§6.1). Keep them sync and testable with a fake clock. The async layer only schedules them, runs them in threads, and handles locks.
   - Keep writing `last_heartbeat_at` every tick for the UI and tests. The offline gap note (`soul.note_gap_if_needed`, 15 min threshold) reads `last_heartbeat_at` today; an event-driven day would write a false "you were offline" note. In Phase 3 add `last_clock_at`, written by the 1 s clock, and use `last_clock_at or last_heartbeat_at`.
3. **New mind loop (Phase 3).** Rewrite `mind_daemon.py` around asyncio. Reuse existing sync functions in one explicit `ThreadPoolExecutor(max_workers=3)`. The loop thread never calls SQLite, subprocess, network, or the model. Keep `--once`. Add the switch `GRACIE_MIND_ENGINE=legacy|stream` (default `legacy`) so the old polling loop runs during rollout. The unit reads `.env`, so the switch needs no unit change. Remove the old loop after a clean day on the Pi.
   - The loop is the only writer of `mind_state`. Startup recovery: if `mind_state` is left at `THINKING`, `DREAMING`, `EXPLORING`, or `ENGAGED`, reset it (`SLEEPING` if the wake keys say so, else `IDLE`); keep pending wake times; log what was recovered.
   - Write a wake-start marker (`last_agent_turn_at` or a `wake_started_at` key) before the model call. If the process dies mid-wake, the restart marks that wake `interrupted`, does not run it again at once, and keeps the next wake time. A wake is at-least-once, so its side effects must be safe to repeat: log the tools, and never auto-replay a crash-interrupted wake.
   - Handle SIGTERM with `loop.add_signal_handler` (`asyncio.run` handles SIGINT only). Each long-lived task runs under its own supervisor that logs and restarts with backoff; do not group the independent tasks into one `TaskGroup`.
   - Graceful stop: on SIGTERM, start no new work, wake the scheduler, cancel waits, wait at most 10 s for the running worker, unlink the socket, log `STOPPED`. The unit gets `TimeoutStopSec=20`; a running Ollama call is left to finish or be killed with the process (the DB transaction rolls back).
4. **One now builder (Phase 4).** `build_now()` in a shared place with the two views in §6.2 (private prompt, public status). Use it in wake prompts, monologue, chat context, and status.
5. **Chat bridge (Phase 2).** A local Unix socket at `/run/gracie/mind.sock`, created by the mind under `RuntimeDirectory=gracie` (the server runs as the same user; mode `0600`). Do not use `$XDG_RUNTIME_DIR`: systemd system services do not set it. The server connects with a short timeout (about 0.5 s), sends newline JSON, and closes. The mind unlinks a stale socket before it binds. Messages:
   - `chat_started` → sent on the model chat path only (instant quick actions do not send it). Mind sets CHATTING (`ENGAGED`) and holds wakes and pushes. Signals are hints: the database (`last_user_chat_at`, the last user message) is the truth. If a signal is missed or the daemon restarts, the mind reconciles from the database. A CHATTING watchdog clears the state after 180 s with no chat activity.
   - `chat_done` → sent in a `finally` when the turn ends. Mind clears the flag, sets `last_user_chat_at`, resets `unanswered_proactives`.
   - `presence` → app opened, or Isaac enters/hangs out in the Loft. Mind may leave a waiting note.
   - `door_changed` → `/api/autonomy/config` when the door changes.
   - `loft_cue` → `/api/world/interact` after Isaac's Loft actions. Mind runs `run_loft_reaction`.
   - `force_wake` → manual Pulse with its action (heartbeat, dream, weekly_review, agent_turn, proactive, explore, free_time, hangout). Mind runs it as one wake. Fallback rule in §5.4.
   - `status` → request or reply: mind state, next deadline, pending jobs, engine, version.
6. **Server changes (Phase 2).**
   - `POST /api/autonomy/pulse`: send `force_wake`; inline fallback only when no socket answers and the heartbeat lock is free (§5.4).
   - `/api/world/interact`: send `loft_cue` and `presence` (or `hangout`) instead of starting the `schedule_loft_reaction` thread and the hangout ping thread.
   - Chat handler: send `chat_started` and `chat_done`; stop calling `autonomy.mark_user_engaged(db)`. Keep the `isaac_chat` event and `world_sim.note_chat(db, text)` writes in the server, next to where they are now; the mind owns the state writes.
   - `/api/autonomy/config` with `door`: send `door_changed`.
   - Tests check the source of `server.py` for the exact line `schedule_loft_reaction(db, get_settings, api_key_fn=turbo_key)`. Update that test in the same PR as the server change.
   - After Phase 2, the server's only model calls are chat and routines.
   - Routines: keep them in the web server for now. They are user tools with their own schedule, results page, and `ROUTINE_POOL`. `ai_prompt` calls the local model (`llm_complete`), so it sits beside chat as an interactive user call. It does not run wakes or autonomy pushes.
   - After rollout, stop starting the inline heartbeat (keep it under an env flag). When it is gone, Pulse returns "she is resting" if no mind answers.
7. **Outbox (Phase 4).** Autonomy ntfy pushes go through one small `mind_outbox` table and one relay task. Today `ntfy_fn` is called inline inside ticks and tools. Tools can still push when Isaac asks for a reminder. Autonomy pushes use the outbox.
   - Insert the outbox row in the same DB transaction as the decision (state change + row together), so a crash cannot record the choice without the message.
   - Columns: stable `id`, `kind`, `payload`, `status` (`pending`, `sending`, `done`, `failed`), `attempts`, `next_attempt_at`, `sent_at`, `last_error`, `created_at`.
   - The relay settles the gate (door, courtesy, quiet hours, gap, daily cap) before each send, sends, and marks `done` with `sent_at`. Delivery is at-least-once: a crash after the send and before the mark can send twice, so never resend a `done` row, and skip a duplicate with the same `id`.
   - Retry transient failures with exponential backoff and jitter. After 5 attempts mark `failed` (dead letter), write `error_log` and `autonomy_log`, and leave the row for PDT or Isaac to read. Never retry a permanent error (bad topic, push disabled).
   - On start, reclaim `sending` rows older than 2 minutes as `pending` (the process died mid-send). Count the daily push counter from `done` rows for the local day.
8. **Update and install (review).** `scripts/gracie-update.sh` already restarts `gracie-mind`. Today it only checks `systemctl is-active gracie-mind`; under `Restart=always` a crash loop can look active for a moment.
   - `deploy/gracie-mind.service` gets `TimeoutStopSec=20`, `RuntimeDirectory=gracie` (the socket dir, cleaned on stop), and keeps `Restart=always`, `RestartSec=5`. A wake can sit in a local model call for 120–240 s and the updater restarts the mind on every update, so a mid-wake SIGKILL must be a clean, recoverable event, not an edge case.
   - Readiness: the daemon writes a status file (`/run/gracie/mind-status.json`, atomic) with version, engine, mode, last loop tick, and next deadline. `gracie-update.sh` waits for a fresh heartbeat with the new version and engine after restart. An in-loop lag monitor cannot report a frozen loop itself; the update script and PDT check the file's freshness. `WatchdogSec` is optional if we later add a small `sd_notify` call (stdlib socket).
   - `gracie-update.sh` runs the full test suite (`python3 -W error::ResourceWarning tests/test_gracie.py`) before it restarts anything, and rolls back on any failure. README puts the suite at about 2 minutes on the Pi (about 40 s on the dev VM); the update timer runs every 3 minutes. Keep the suite green.
   - Optional later: `Type=notify` (a tiny stdlib `sd_notify` datagram to `$NOTIFY_SOCKET`) gives systemd-native readiness and liveness; the status file is enough for v1. If we add start limits (`StartLimitIntervalSec`/`StartLimitBurst`), the updater must `systemctl reset-failed gracie-mind` first, which also needs a setup/sudoers change; decide in Phase 3.
9. **Observability (Phase 3).** Status file and `/api/mind/status` (or `/api/autonomy` fields): engine, version, loop lag, task heartbeats, queue depth, WAL size, last wake duration, next deadline, pool busy count, current state. PDT reads it. Loop lag over the limit becomes an `error_log` event. The public status never includes private journal text or trait recap.

---

## 8. Policy gate for proactive action

One function, `allow_action(kind, now, state)`, checks every action and returns allowed plus a reason:

- Door: open or closed.
- Courtesy: no push while a message waits for Isaac's answer.
- Cloud budget for model actions.
- State: no push while PAUSED or CHATTING; sleep allows local actions only.
- Push etiquette: quiet hours (default 22:00–08:00, from `quiet_start`/`quiet_end`), at least 60 min between pushes, daily cap (start at 3; research suggests 2). Urgent outage alerts are the one exception. Do not send the same push twice. Back off after an unanswered push.
- Untrusted input: web pages, tool output, event text, and Loft cues are data, not instructions. A page or tool result can never grant a permission or force a push. Outbound actions stay behind this gate; the existing tool permission map is the least-privilege layer; every tool action stays in the audit log.

Log every decision, including blocked ones, so she can see why she held back.

---

## 9. Cost and budget

- The one call ledger and one daily cloud cap stay. Every monologue and wake logs trigger, role, model, tokens, and cost.
- Free tasks never call the model.
- The monologue cap is separate from the wake cap. Both count in the ledger.
- When the cloud cap is reached, deep reflection waits. Living can fall back to local. If local fails, she does nothing. No loops.

---

## 10. Hardware, concurrency, and lifecycle (audit)

This section is the short reference for the limits the plan must respect. Details are in §4.1, §4.3, §5.2, §5.3, and §7.

**The Pi.** Raspberry Pi 5, 8 GB RAM, 4 cores, 512 GB USB drive, Raspberry Pi OS 64-bit (Debian 13 Trixie), Python 3.11+. It also runs five Docker apps, Tailscale, Maid Bot, and Ollama. Each Gracie service is capped at `MemoryHigh=200M`, `MemoryMax=350M`. `import server` measured about 35 MB RSS and 1 s on the dev VM; the README puts the app at about 64 MB at rest. Measure the daemon's real RSS in Phase 0. The cap is not the expected limit, but watch it.

**Ollama.** README recommends `OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_NUM_PARALLEL=1`, `keep_alive 5m`; default local model `qwen2.5:3b` at `num_ctx 8192`. One local call at a time. Chat has priority; a wake already in a local model call cannot be preempted, so chat waits for that call. A monologue every 15 minutes usually pays a cold model load; benchmark before choosing local first.

**SQLite.** WAL, `busy_timeout=5000`, connect timeout 15 s, a new connection per call, shared with the web server. No SQLite on the loop thread; every DB call the loop makes goes through the worker pool. Test: hold a write lock on another connection; the 1 s clock must keep ticking.

**Threads and timeouts.** One explicit `ThreadPoolExecutor(max_workers=3)`. One wake occupies at most one thread. Each loop task has its own supervisor; no shared `TaskGroup`. `asyncio.timeout` cancels the wait, not the thread; HTTP timeouts remain 60 s cloud, 120 s local, 240 s thinking. Never start a retry while the first call is still in the thread. Cancel means a flag checked between steps.

**Scheduler.** Sleep at most 60 s, then recompute. Test a simulated clock jump (NTP/DST).

**Senses cost.** Cheap senses (5 s): files only, no subprocess, no network. Full senses (60 s): keep `vcgencmd`, `ip`, disk, `ollama_status`, and `docker ps` at today's 60 s rate. Calling `get_pi_vitals()` or `get_containers()` every 5 s would multiply that work.

**Lifecycle.** SIGTERM via `loop.add_signal_handler`: stop new work, cancel waits, wait at most 10 s for the worker, unlink the socket, exit 0. Unit: `TimeoutStopSec=20`, `RuntimeDirectory=gracie`. Startup: unlink a stale socket, reset transient `mind_state`, mark an interrupted wake, keep pending wake times, log recovery. One mind: the daemon holds the heartbeat lock; the inline fallback runs only when the lock is free; one-shot Pulse follows the same rule. Readiness: the status file must be fresh with the new version and engine before the updater calls it a success.

**State and privacy.** The loop is the only writer of `mind_state`. `last_clock_at` (1 s clock) drives the offline gap note; `last_heartbeat_at` stays for the UI and tests. The `now` snapshot has a private prompt view and a redacted public view. No private journal text in `/api/autonomy` or `/api/mind/status`.

### 10.1 Quiet build mode on the Pi (review)

Isaac does not use the homelab apps. For the build and the Phase 0 baseline, stop what is not needed and keep the core:

- **Stop:** Immich (4 containers: `immich_server`, `immich_machine_learning`, `immich_postgres`, `immich_redis`), Jellyfin, Vaultwarden, Home Assistant, and Maid Bot (`maid-bot.service`). Optional: `taildrop-usb.service` (Taildrop intake only). Keep AdGuard Home unless Isaac confirms that no device and not the Pi itself uses it for DNS: if `/etc/resolv.conf` points at AdGuard, stopping it breaks updates and cloud calls.
- **Keep:** `sshd`, `tailscaled`, `ollama`, the Docker daemon (Gracie calls `docker ps -a`), `gracie.service`, `gracie-mind.service`, `gracie-update.timer`. The USB drive stays mounted; stopping Maid Bot or Taildrop does not unmount it and does not touch Docker volumes.
- **Make the stop survive reboot:** save each container's restart policy, then `docker update --restart=no <name>` and `docker stop <name>`. For units use `systemctl disable --now <unit>`. A plain `docker stop` is not enough for `--restart=always` containers after a reboot.
- **The catch in current code:** `_get_containers_raw` uses `docker ps -a`, which lists stopped containers too. Every heartbeat then sees the stopped apps as "down": it logs one `watchdog ALERT`, sends one ntfy alert when `autonomy_mode=auto`, queues a `Container(s) down` alert event, and puts "DOWN apps" in her prompts. She can also use `restart_container` (and `jellyfin_power`) in her own time while `perm_docker_restart` is on, which starts the apps again. `routine_app_watchdog` also warns on the up→down change.
- **Manual quiet mode (no code change):** first turn off the `docker_restart` tool permission in Settings (`perm_docker_restart`) and disable the `app_watchdog` routine if it is scheduled. Then stop the containers and units above. Expect one logged down alert and one alert event; no push when the mode is `quiet` or `paused`. Restore in reverse order.
- **Clean quiet mode (Phase 0, small):** add a `quiet_containers` list (a `self_state` key or a Settings field). The heartbeat, app watchdog, and tool runner treat names in it as "off on purpose": no down alert, no alert event, no "DOWN apps" line, and `restart_container` refuses those names. Add `scripts/pi_build_mode.py on|off|status`. It records the original state in a JSON file outside the repo (for example `~/gracie-build-mode.json`), applies the stop and disable changes, and restores only what it stopped. It is an operator tool, not part of the test gate.
- **When the core is done:** run `off` to restore the apps and units, then do a short soak with them back on. The baseline was quiet; the final numbers need both.
- **Soak runs:** `gracie-update.timer` runs the full test suite (~2 min CPU on the Pi) on every update. Pause the timer only during a timed measurement, not for the whole build. Keep Ollama on: it unloads after 5 min idle and costs almost nothing at rest.

---

## 11. Build order (review)

Each phase ships on its own, with tests, a version bump, and rollback. The update gate is the full test suite.

| Phase | Work | Done when |
| --- | --- | --- |
| 0 | Baseline and contract. Measure 24 h on the Pi from existing tables (`mind_calls`, `mind_feed`, `autonomy_log`, `self_state`): wakes per day by trigger, model calls and latency local vs cloud, cloud cost per day, pushes per day, sleep share, daemon RSS, CPU and heat during a wake, local model cold-load time and warm/cold speed (`load_duration`, tok/s), WAL size, push counts, full test time on the Pi. Write the owner list and socket messages into this doc. Answer the blocking questions (§13: routines, state names). Optional: quiet build mode (§10.1) on for the run. Sleep/wake rows go to a durable `life_sleep_log` (`begin_sleep`/`end_sleep`; `life_timeline` keeps only 500 rows). `scripts/mind_baseline.py` prints the report (read-only). | Baseline recorded (with the quiet list and restart policies saved); decisions written; update gate green. |
| 1 | Split the tick. Named sync jobs in `autonomy.py` (match §4.1); pure `next_deadline(now)` with the gates in §6.1; `run_heartbeat_tick` stays as a wrapper in the same order; no new table. | Full test suite passes unchanged; old loop uses the new jobs. |
| 2 | Chat bridge and one owner. Unix socket at `/run/gracie/mind.sock`; server sends `chat_started`, `chat_done`, `presence`, `door_changed`, `loft_cue`, `force_wake`; server stops running autonomy calls (pulse, Loft reaction thread, hangout ping) and stops writing `mind_state`, `unanswered_proactives`, `last_user_chat_at`; DB truth + 180 s CHATTING watchdog; `chat_done` in `finally`; Pulse fallback only when the lock is free. Old 60 s loop on the mind side. | No web route or helper thread calls the model for autonomy; manual Pulse test passes; one autonomous wake at a time; a missed `chat_done` cannot hold CHATTING forever (test); `schedule_loft_reaction` source test updated. |
| 3 | asyncio loop behind `GRACIE_MIND_ENGINE=stream` (default `legacy`): clock, cheap/full senses, pulse, loft, scheduler (`next_deadline`), explicit 3-thread pool, loop-owned `mind_state`, `last_clock_at`, per-task supervisors (no shared `TaskGroup`), `asyncio.timeout`, a model circuit breaker (hold model wakes after repeated failures), wake-start marker and interrupted-wake recovery, lag monitor (`slow_callback_duration` plus a monotonic tick), startup recovery, 10 s shutdown, `TimeoutStopSec=20`, `RuntimeDirectory=gracie`, status heartbeat, updater readiness check. | One day on the Pi with the new engine: no duplicate wakes, sleep zero model calls, clock keeps ticking while a DB write is locked and while a slow fake model sleeps, loop lag under 250 ms, a crash mid-wake does not re-run at once, one failing task restarts alone, a fake model that always fails opens the breaker and stops event retry churn, restart during a wake recovers cleanly within the stop budget, updater sees a fresh heartbeat. Old engine stays default until this day passes. |
| 4 | Rule gate with the importance-sum trigger, budgeted monologue, policy gate with push etiquette, outbox (`mind_outbox`) with backoff, jitter, dead-letter, and stale-send reclaim, presence note, `now` snapshot with private and public views; local cold-load benchmark. | Monologue fires only inside gap, cap, and never while CHATTING; `do_nothing` works; door closed, quiet hours, gap, and cap block pushes; outbox retries and dead-letter behave; a web or event instruction cannot force a push; blocked actions logged; every call in the ledger; private journal text absent from public status. |
| 5 | Cleanup and the core edge: move her tools out of `server.py` into the core (if baseline RSS justifies it), remove old loop, inline fallback, and the `legacy` switch; Pulse returns "she is resting" when the mind is down. | Week soak clean; mind does not import `server.py` (if the split is done); memory under 350M; daily log clean. |
| 6 | Chat through the mind (later): chat turns run in the core as one mind job. The web app forwards Isaac's words and streams her words and tool steps back. Stop behavior decided by open question 8. | The web app holds no chat brain; one voice; no wake while she chats; if the mind is down, chat says she is resting. |

**Phase 0 baseline run 1 (2026-12-30 00:53 local; window 2026-12-29 00:53 → 2026-12-30 00:53). Not a valid baseline: the Pi was in a failure loop.**

- Model calls: 281 total, 51 ok, 230 errors (82%). Cloud: 177 calls, 128 errors, cost $0.0194; the five recent cloud errors are `HTTP Error 429: Too Many Requests`. Local: 104 calls, 102 errors (only 2 finished), avg 236 s, p95 240 s. That matches the 240 s timeout for thinking models, but the old report did not print the configured local model or the full error breakdown; the new report adds both.
- Restarts: 95 `mind_daemon STARTED`, 95 `heartbeat SKIPPED` (the server starts its inline heartbeat at boot and skips it because the mind lock is held), 72 `STOPPED` (23 starts have no clean stop). Both services restarted together. The window covers 18 merges and several updater fixes, and the Pi had just rebooted (uptime 0.1 h), so the update log is needed to tell old update-loop bugs from a current one.
- Retry storm: `event:reminder` 26 feed rows (25 errors) and 55 calls. Reminder events are normal events; they do not wait for `last_wake_ok`, so each failed wake retried again after the 120 s cooldown until the event cap. `proactive` 21 rows, 46 calls.
- Sleep is unknown, not zero: `life_timeline` keeps only the last 500 rows (`TIMELINE_LIMIT`), and no sleep/wake rows remain in it, yet `world_state.woke_at` 2026-12-29 05:06:57 is inside the window. She was awake after that wake; sleep before it (at most ~4.2 h) cannot be counted. A new `life_sleep_log` table (written by `life.begin_sleep` and `life.end_sleep`, with a `log_start` marker) keeps sleep/wake rows; the report reads it first and marks sleep as a lower bound when the log does not cover the window or a wake has no sleep row before it.
- Healthy: DB 24.9 MB, WAL 0 B, 204.5 GB free; RSS 66.8 MB (peak 85.9) and 37.5 MB (peak 43.8); 2.2 GB RAM available; CPU 50.1 °C; cloud cost $0.0194. Load 3.82 has no single known cause (the Pi had just booted; other homelab apps run there too).
- Gate for the real run: model error rate under 5% (no 429 loop; local fallback fixed or off), no unexplained mind restarts for 24 h, and sleep share measured from `life_sleep_log` (or marked incomplete on purpose). Then run `python3 scripts/mind_baseline.py` and record the numbers here.
- The report now adds: local and cloud model settings, calls by provider/model, errors by type and provider, `mind_daemon` starts with no `STOPPED`, `error_log` entries, the last update result, process age, and automatic signal warnings. `python3 scripts/mind_baseline.py --pause` sets `autonomy_mode=paused` (one setting write, then exit; autonomous calls stop at the next tick, up to about 4 min if a model call is running); `--resume` sets it back to `auto`. The normal report run stays read-only, and `--pause`/`--resume` resolve the database by the same env names as the app.

---

## 12. Tests and observability

- **The update gate:** `scripts/gracie-update.sh` runs `python3 -W error::ResourceWarning tests/test_gracie.py` (163 tests; about 40 s on the dev VM, about 2 minutes on the Pi) before it restarts anything, and rolls back on any failure. Every phase must keep the full suite green before merge.
- **Faces the suite depends on today** (keep them, or update the tests in the same change):
  - tests call `autonomy.run_heartbeat_tick(...)` directly in ~30 places;
  - `mind_daemon.py --once` runs as a subprocess and must log `mind_daemon` in `autonomy_log` and exit 3 when the lock is busy;
  - the source of `mind_daemon.py` must contain `start_body_clock`;
  - the source of `server.py` must contain `schedule_loft_reaction(db, get_settings, api_key_fn=turbo_key)`;
  - the 6.13.1 bump broke six tests: four hardcoded `server.VERSION == "6.13.0"` checks, one `ui_version == "6.13.0"` check, and one scheduler test that failed only between 3:00 and 5:00 (the dream window). Fixed: the version checks use the version shape and `server.VERSION`; the scheduler test marks today's dream and weekly review done. `test_version_strings_in_sync` already checks all version copies.
- Fake clock tests for `next_deadline` and scheduler order, including the gates: chat-free window, daily caps, event cooldown, error cooldown, PAUSED.
- Fake model tests for monologue JSON parsing, cap, and failure equals do-nothing.
- Policy gate table tests: door, courtesy, caps, states.
- Push etiquette tests: quiet hours, 60 min gap, cap, no duplicate push, urgent alert exception.
- Loop smoke test: start all tasks, inject events, stop cleanly.
- Supervisor test: one loop task raises; the other tasks keep running; the failed one restarts with backoff.
- Blocking checks: a slow fake model must not stop the clock task; a DB write lock held on another connection must not stop the 1 s clock; a cancelled wait leaves the worker busy and no second model call starts.
- Clock jump test: move the wall clock forward or back while the scheduler sleeps; the due job still fires without oversleeping.
- Shutdown test: SIGTERM during a fake long model call; the process exits within the stop budget, the socket is removed, and the next start recovers cleanly.
- Startup recovery test: state left at `THINKING` with a pending wake time; the new process resets the state and keeps the wake.
- Crash mid-wake test: kill the process during a fake model call; the next start marks the wake interrupted, does not run it again at once, and keeps the next wake time.
- Outbox tests: row written with the state change; backoff with jitter; max attempts to `failed` + `error_log`; stale `sending` reclaimed; duplicate id not sent twice.
- Socket tests: stale socket unlinked on start; wrong permissions rejected; no socket + free lock runs the Pulse fallback; no socket + held lock returns "she is resting".
- Chat tests: a missed `chat_done` cannot hold CHATTING after the 180 s watchdog; `chat_started` stops a running wake between steps.
- Redaction test: `/api/autonomy` and `/api/mind/status` never show private journal text or trait recap.
- Untrusted-input test: a web or event instruction cannot grant a permission or trigger a push; the policy gate decides. Async tests use `unittest.IsolatedAsyncioTestCase`.
- Pi soak test: log loop lag, RSS, CPU, heat, wake counts, pushes, local model cold-load times; compare with the Phase 0 baseline.

---

## 13. Risks and open questions

**Risks**

- The update gate is the full test suite. Stale version checks or a wall-clock test can block a release and roll it back (happened with 6.13.1). Keep bump commits and test fixes in one change.
- One blocking call freezes the mind (run 1: local fallback held ticks for 240 s, and 23 daemon starts had no clean stop). Mitigate: no SQLite, subprocess, network, or model call on the loop thread; explicit 3-thread pool; HTTP timeouts; lag warning; circuit breaker.
- Cloud quota or provider failure (HTTP 429) can fail every wake. Normal events then retry every cooldown (run 1: 230 of 281 calls failed; 25 reminder errors in one day). Mitigate: circuit breaker on consecutive failures, no retry of non-error events when the last wake failed, and a provider hold on 429/quota errors.
- Update restarts look like mind crashes. `mind_baseline.py` counts `mind_daemon STARTED`; compare that count with merges and `gracie-update.service` logs before trusting a baseline.
- Cold local model loads and heat (monologue). Mitigate: cloud-first until the benchmark passes; rule gate and caps.
- Chat waits behind an in-flight wake on one-request Ollama. Mitigate: hold wakes while CHATTING; stop a wake between steps on `chat_started`; 180 s chat-free window.
- Scheduler oversleep after an NTP/DST jump. Mitigate: sleep at most 60 s and recompute.
- CHATTING stuck after a missed signal. Mitigate: database truth plus the 180 s watchdog.
- False "you were offline" gap note in event-driven mode. Mitigate: `last_clock_at`.
- Daemon killed mid-wake during an update. Mitigate: 10 s shutdown budget, `TimeoutStopSec=20`, startup recovery, readiness heartbeat, rollback.
- Stale socket or a second brain. Mitigate: unlink on start, one lock, Pulse rule.
- Server and mind both writing mood or world state. Mitigate: loop-owned `mind_state`; one owner per key; chat bridge.
- Cost creep from the monologue. Mitigate: rule gate, caps, and local-first benchmark.
- Push spam and interruption fatigue. Mitigate: door, quiet hours, 60 min gap, daily cap (start 3), courtesy, back-off after ignored pushes.
- Prompt injection (the "lethal trifecta": private data + untrusted web content + outbound channel). Mitigate: external text is data; outbound actions pass the policy gate; existing tool permission map; audit log; no page or tool result can grant a permission.
- Duplicate side effects from retries or a crash. Mitigate: stable outbox ids, mark-done, dead-letter, reclaim stale sends, and never auto-replay an interrupted wake.
- WAL growth from long readers. Mitigate: short read transactions, WAL size in the status file and baseline, `db_maintain` checkpoint at boot.
- Sleep share from `life_timeline` is unreliable (500-row cap; run 1 lost the wake row). Mitigate: `life_sleep_log` written by `begin_sleep`/`end_sleep`; the report reads it first and flags lower bounds; Phase 3 keeps the log when sleep state moves into the loop.
- Daemon down or socket missing. Chat still works (v1); Pulse returns "she is resting" when the lock is held or after Phase 5; no second brain.
- Memory: bounded queues, 3-thread pool, measured under the service limits (200M high, 350M max).
- Private journal leak into status. Mitigate: separate private prompt and public status views.

**Open questions for Isaac** (with the phase that needs the answer)

1. Default cadence for the monologue and the idle trigger (proposal: 15 min minimum gap, 45 min silence trigger, 24 per day). Phase 4; tune with Phase 0 numbers.
2. Push policy: daily cap (start at 3; research suggests 2), 60 min minimum gap, quiet hours 22:00–08:00 for pushes (urgent outage alerts excepted). Should the cap and quiet hours be set in Settings? Phase 4.
3. "Speak first" on presence: a waiting note only, a banner, or a chat message from her? Phase 4. (Proposal: note in the feed first; banner later.)
4. Should routines stay in the server, or become mind jobs? Phase 2. (Proposal: stay in the server — user tools with their own schedule and results.)
5. For the Spark, keep local first, or cloud until the Pi benchmark passes? Phase 4. (The autonomy design says cloud until local passes; the same rule is proposed here.)
6. State names: use the mapping in §4.2 (AWAKE → `IDLE`, CHATTING → `ENGAGED`, add `RESTING`)? Phase 2.
7. When chat moves behind the mind (Phase 6), what should the app show if the mind is down? (Proposal: "she is resting"; no second chat brain in the app.) The direction is set in §0.1: the app becomes a pure window.
8. Stop in chat: today the reply still finishes and saves when the phone aborts the stream. In Phase 6, should Stop really cancel the model call (frees Ollama, loses the rest of the reply), or keep today's "finish and save"? Phase 6.
9. Chat during sleep: proposal — chat always answers and never clears sleep or the chosen wake time (same as today). Confirm? Phase 2/3.
10. Cloud quota and local fallback: run 1 made 177 cloud calls with 128 errors (recent errors are HTTP 429), and 102 of 104 local calls failed at an average of 236 s against the 240 s ceiling. Is the Gemini key on a free tier? Should the mind use a key with more quota (or a paid tier), a different cloud model, or fewer cloud calls? Phase 0/4.

---

## 14. Prior art and best practices (research)

A research pass on 2026-12-30 asked how other always-on agents, asyncio daemons, small-hardware local models, durable job systems, and proactive assistants do this. Live web search and page fetch were unavailable during the pass, so these notes come from the sources the research agents listed. The links were not reopened; check one before quoting it.

| Area | What others do | What we take |
| --- | --- | --- |
| Always-on agents | Separate foreground answers from background work; keep a timestamped memory stream; retrieve by recency, relevance, and importance; reflect when an importance sum crosses a threshold; plan at more than one timescale; use idle time for useful preparation, not open rumination (Generative Agents, MemGPT, Sleep-time Compute, Reflexion, Voyager). | The §5.3 rule gate adds an importance-sum trigger. Each monologue is a bounded job with inputs, a strict output, and `do_nothing`. The Mind feed stays a timestamped record. Projects and intentions are the multi-timescale plans. |
| asyncio daemons | Off-loop blocking work with an explicit pool; timeouts cancel the wait, not the thread; `TaskGroup` fails fast and cancels siblings, so independent services need their own supervisors; handle SIGTERM yourself (`asyncio.run` handles SIGINT only); clean up in `finally` under a deadline; measure loop lag separately from slow-callback logs (Python docs). | §4.3 and §7.3: explicit 3-thread pool; per-task supervisor with backoff; no shared `TaskGroup` for the loop tasks; `loop.add_signal_handler`; `asyncio.timeout`; lag measured by a monotonic tick and `slow_callback_duration`; status-file freshness as the outside check. Async tests use `IsolatedAsyncioTestCase`. |
| Local LLM on the Pi | A quantized 0.5–3B model fits an 8 GB Pi 5; 7B is experimental with long context. Set `OLLAMA_NUM_PARALLEL=1` and `OLLAMA_MAX_LOADED_MODELS=1`. `keep_alive` trades memory for latency; an unloaded model pays a cold load. Record temperature and speed; use local for small bounded work and cloud for hard reasoning; cap iterations and prompt size (Ollama docs, Raspberry Pi docs, Anthropic "Building effective agents"). | The §5.3 hardware note stands: benchmark cold and warm runs (`load_duration`, tok/s, peak RAM, heat) before local-first for the Spark. Phase 0 records these numbers. Keep `num_ctx` at 8192 and prompts small. |
| Durable state | WAL allows readers beside one writer, not two writers. `busy_timeout` is finite. Keep writes short, use `BEGIN IMMEDIATE` for check-then-act, watch WAL growth. Use a transactional outbox: row in the same transaction as the state change; delivery is at-least-once; consumers are idempotent; retries use backoff with jitter; exhausted items go to a dead-letter list; checkpoint at safe boundaries (SQLite docs, microservices.io, Temporal, LangGraph). | §7.7 outbox: stable id, status, attempts, next attempt, sent time, dead-letter, stale-send reclaim. §7.3: write a wake-start marker before the model call; a crash mid-wake is marked interrupted and not replayed at once. §4.3: short writes, `BEGIN IMMEDIATE`, WAL size in status. |
| Proactive notifications | Interruption is a cost; reach out only for clear benefit, at a good time. Make proactivity opt-in and explain it. Give controls by category and urgency. Set a conservative cap and quiet hours; queue non-urgent items for a digest; back off after dismissals; measure usefulness, not opens (Horvitz; Pielot et al.; Mehrotra et al.; platform guidance). | §8 push etiquette: quiet hours 22:00–08:00, 60 min gap, daily cap 3 to start (research suggests 2), no repeats, back off after an unanswered push, urgent outage alerts excepted. Isaac's door stays the master switch. His reply in chat is the usefulness signal for now. |
| systemd and security | Drain on SIGTERM within `TimeoutStopSec`; `KillMode=control-group` is the safe default; use `RuntimeDirectory` for sockets; `Type=notify` + `WATCHDOG=1` for native readiness and liveness; pair `RestartSec` with start limits; log with context. The "lethal trifecta" is private data + untrusted content + outbound messaging; treat retrieved text as data, apply least privilege, gate consequential outbound actions (systemd docs; Willison; OWASP). | §7.8 unit and readiness changes stand; `Type=notify` is optional later. §8 untrusted-input rule, existing permission map, audit log, and the policy gate on pushes. |

What we already did that matches the research: the event-driven bounded loop; one wake at a time; the call ledger and cloud cap; door and courtesy rules; no automatic model calls during sleep; the four-section map (§0); one writer per key; the legacy switch for rollout.

What this research added to the plan: the importance-sum monologue trigger, per-task supervisors (no shared `TaskGroup`), the wake-start marker, outbox backoff/jitter/dead-letter/reclaim, push etiquette defaults, the untrusted-input rule, `BEGIN IMMEDIATE`/short writes/WAL visibility, and warm/cold model measurements in Phase 0.

**Sources** (not reopened during the pass)

- Generative Agents: https://arxiv.org/abs/2304.03442
- MemGPT: https://arxiv.org/abs/2310.08560
- Sleep-time Compute: https://arxiv.org/abs/2504.13171
- Reflexion: https://arxiv.org/abs/2303.11366
- Voyager: https://arxiv.org/abs/2305.16291
- Python asyncio docs: https://docs.python.org/3/library/asyncio-task.html ; https://docs.python.org/3/library/asyncio-dev.html ; https://docs.python.org/3/library/asyncio-eventloop.html
- Ollama FAQ and API: https://docs.ollama.com/faq ; https://docs.ollama.com/api/generate
- Raspberry Pi 5 and thermal docs: https://www.raspberrypi.com/products/raspberry-pi-5/ ; https://www.raspberrypi.com/documentation/computers/raspberry-pi.html#thermal-management
- Anthropic, Building effective agents: https://www.anthropic.com/research/building-effective-agents
- SQLite WAL, busy_timeout, transactions: https://www.sqlite.org/wal.html ; https://www.sqlite.org/pragma.html#pragma_busy_timeout ; https://www.sqlite.org/lang_transaction.html
- Transactional outbox: https://microservices.io/patterns/data/transactional-outbox.html
- Temporal durable execution and retry policies: https://docs.temporal.io/encyclopedia/durable-execution ; https://docs.temporal.io/encyclopedia/retry-policies
- Horvitz, Principles of Mixed-Initiative User Interfaces: https://doi.org/10.1145/302979.303030
- Pielot et al., in-situ study of mobile notifications: https://doi.org/10.1145/2628363.2628364
- Mehrotra et al., My Phone and Me: https://doi.org/10.1145/2858036.2858565
- systemd service/exec/kill docs: https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html ; https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html ; https://www.freedesktop.org/software/systemd/man/latest/systemd.kill.html
- Simon Willison, The lethal trifecta: https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/
- OWASP Top 10 for LLM Applications (prompt injection, excessive agency): https://genai.owasp.org/llm-top-10/

---

## 15. Non-goals

- Rewriting the web server in asyncio. The web app stays on `ThreadingHTTPServer`.
- Continuous cloud model calls. The stream is local and free. Thinking is budgeted.
- Changing her identity, canon, or memory format.
- Robot body work. The body map stays behind the same senses and hands interface.
- Removing the old loop before the new one proves itself on the Pi.
