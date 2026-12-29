# Local vs cloud: living mind results

**Status: Not measured yet on the Pi (v6.6.0 build).**

The design says: try a local model for living tasks, but keep Gemini as the
default until the local model passes speed and tool-use tests on the Pi.
This build sandbox has no Pi Ollama and no Gemini key, so it cannot produce
real latency or tool-use numbers. No numbers are invented here.

**Default in v6.6.0:** both roles (`mind_living_provider`, `mind_deep_provider`)
stay on **cloud** (Gemini). Local is an opt-in swap in Settings or
`/api/autonomy/config`. The daily cloud cap defaults to $0.50.

## How to measure on the Pi

```bash
cd /home/issy/homelab/gracie
python3 scripts/bench_living_mind.py --write-doc
```

The script uses the Pi's saved Turbo/Gemini settings and local Ollama model. It
runs three living-mind tasks:

1. `wake_json`: choose a small intention with a real why, valid JSON.
2. `tool_choice`: pick the `brew` tool with valid args from a tiny hands list.
3. `short_checkin`: write a warm 1-2 sentence message.

It records latency, tokens, cost, JSON validity, and tool-call validity.

## Pass bar for making local the living default

- JSON validity: 3/3 on the living tasks (wake and tool choice).
- Tool choice: `brew` picked with valid args.
- Median latency: 8 seconds or less for a living task.
- Cost: $0 on the Pi (local).
- If any task fails or latency is too high, keep Gemini as the default and tune
  the local model first.

## Latest results

<!-- BENCH:START -->
_No runs yet. Run `python3 scripts/bench_living_mind.py --write-doc` on the Pi to fill this table._
<!-- BENCH:END -->
