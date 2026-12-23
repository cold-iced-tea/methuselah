# Methuselah Solo RPG Engine (First Milestone)

Deterministic, text-first solo science-fiction RPG simulation engine built with Python 3 standard library and SQLite only. No external packages, network calls, or model API calls.

## Architecture

- **Engine owns the truth**: time, places, travel times, schedules, ships, double-entry scrip ledger, contracts and hold accounts, physical attributes, situations, and per-person immutable knowledge claims.
- **Event-sourced SQLite save**: the append-only `events` table (hash-chained) is the single source of truth. `new` embeds the seed, engine version, and full validated content snapshot inside the save so later edits to `content/` never alter an existing campaign. `rebuild` wipes and replays derived tables strictly from `events` without re-rolling chance outcomes, rereading `content/`, or reading the wall clock.
- **Single ordered due-event queue**: schedules, carrier timetables, contract expiries, situation pressures, NPC actions, and post-resolution scheduled consequences all flow through one queue ordered by `(due_time, priority, id)`.
- **Player authority**: commands that spend player scrip, offer/sign contracts, make promises, take jobs, disclose facts, name an heir, take situation actions (`act ID`), or apply improvised ideas (`attempt`) create pending proposals. `confirm ID --by-player "..."` applies them atomically; `decline ID` drops them. `record` stores transcript notes only and never alters state.
- **Player-safe by default**: every command except `--storyteller` filters visibility before lookup. Unknown IDs and unlearned hidden IDs return identical refusals.

## Starting a Campaign

```sh
# Start a campaign (test clock for explicit advancement, or --clock real for 1:1 wall time)
python3 -m methuselah --save my-campaign.db new --seed 42 --content content/ --clock test

# JSON output (supported before or after the subcommand)
python3 -m methuselah --save my-campaign.db --json new --seed 42 --content content/ --clock test

# Plain-language help for players
python3 -m methuselah help
```

Exit codes:
- `0`: success (`{"ok": true, "data": {...}}` with `--json`)
- `2`: world refusal for an impossible or unauthorized action (`{"ok": false, "reason": "..."}`)
- `1`: internal fault or invalid CLI syntax (`{"ok": false, "reason": "..."}`)

## Running a Campaign as an AI Storyteller

Each turn, follow the loop in [docs/storyteller.md](docs/storyteller.md):

1. **Read the scene**:
   ```sh
   python3 -m methuselah --save my-campaign.db brief --storyteller --json
   python3 -m methuselah --save my-campaign.db look --json
   python3 -m methuselah --save my-campaign.db act --json
   ```
   Never show `storyteller_only` to the player. Before the player meets someone, describe them by their observable description rather than their name.
2. **Narrate only public truth and wait**: describe the room, who is here, walking times/open hours, and what someone says; do not act or speak for the player.
3. **Translate player intent into commands**:
   - Queries and movement: `look`, `people`, `move <place>`, `wait <duration>` (`90m`, `4h`, `2d`, `12w`; add `--through` to pass decision pauses), `talk <person> --topic <text>`, `history`, `why <fact>`, `ledger`.
   - Commitments: `pay`, `tell`, `promise add`, `job take`, `contract offer|sign`, `heir name`, `act <id-or-words>`, `attempt --text "..." --effects '[...]'`.
   - Wait for player approval, then execute `confirm <proposal-id> --by-player "<exact words>"` or `decline <proposal-id>`.
   - Log freeform dialogue worth keeping with `record --with <person> --text "<text>"`.
4. **Verify save integrity anytime**:
   ```sh
   python3 -m methuselah --save my-campaign.db check --json
   python3 -m methuselah --save my-campaign.db rebuild --json
   ```

## Running Tests

```sh
# Engine unit tests
python3 -m unittest discover -s tests/unit -v

# Regression tests for engine foundation findings
python3 -m unittest discover -s tests/regression -v

# Black-box acceptance suite (40 tests)
python3 -m tests.acceptance.run --workers 8

# Content pack validation
python3 tools/validate_content.py
```

## What Is Not Built (Out of Scope for Milestone 1)

- Graphics, map rendering, or 3D client
- Multiplayer, user accounts, or network synchronization
- In-engine LLM / inference calls
- Combat mechanics
- Whole-Ceres macroeconomic simulation or off-map planetary simulation beyond scheduled carrier timetables and voyage outcomes
