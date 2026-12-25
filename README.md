# Methuselah Solo RPG Engine (First Milestone)

Deterministic, text-first solo science-fiction RPG simulation engine built with Python 3 standard library and SQLite only. No external packages, network calls, or model API calls.

## Architecture

- **Engine owns the truth**: time, places, travel times, schedules, ships, double-entry scrip ledger, contracts and hold accounts, physical attributes, situations, and per-person immutable knowledge claims.
- **Event-sourced SQLite save**: the append-only `events` table (hash-chained) is the single source of truth. `new` embeds the seed, engine version, and full validated content snapshot inside the save so later edits to `content/` never alter an existing campaign. `rebuild` wipes and replays derived tables strictly from `events` without re-rolling chance outcomes, rereading `content/`, or reading the wall clock.
- **Single ordered due-event queue**: schedules, carrier timetables, contract expiries, situation pressures, NPC actions, and post-resolution scheduled consequences all flow through one queue ordered by `(due_time, priority, id)`.
- **Player authority**: commands that spend player scrip, offer/sign contracts, make promises, take jobs, disclose facts, name an heir, take situation actions (`act ID`), or apply improvised ideas (`attempt`) create pending proposals. `confirm ID --by-player "..."` applies them atomically; `decline ID` drops them. `record` stores transcript notes only and never alters state.
- **Player-safe by default**: every command except `--storyteller` filters visibility before lookup. Unknown IDs and unlearned hidden IDs return identical refusals.

## Playing in a Browser

```sh
python3 -m methuselah.play
```

This starts a small server on your own machine and opens the game in your browser. It needs Python and nothing else, uses no AI, and makes no requests to the outside. Press Ctrl+C to stop; the game saves itself.

- **Click or type.** Everything can be clicked, and plain sentences work too: `go to the docks`, `ask her about work`, `wait until my shift`, `promise to come back at 18:00`. When a sentence is not understood, the game says which part and offers the nearest things that would work.
- **Time** runs in real time and stands still while no page is open. The clock button skips ahead (an hour, to your next appointment, or until something needs you) and holds the test speeds: pause, 1x, 10x, 60x. A walk or a shift can always be skipped to its end.
- **Appearance** follows your computer, or you can choose light or dark on the start page or under Settings. The browser remembers it.
- **Keys**: `/` to type, `Enter` to agree, `Esc` to go back, up arrow for what you typed before, `F2` to leave a note about the game.
- **Notes** from `F2` go to `feedback.md` in the data folder with the time, the place and the last things on screen.
- **Games** are kept in `~/.local/share/methuselah` (or `$XDG_DATA_HOME/methuselah`, or the folder in `$METHUSELAH_DATA`, or `--data FOLDER`). Starting another life never touches an old one, and putting a game away moves its files and deletes nothing.

The server listens on 127.0.0.1 only, so a phone cannot reach it yet, although the page is laid out for one. The browser holds no truth: it receives player-safe state, sends commands, and is told about changes. The calls are listed at the top of `methuselah/play/server.py`.

## Starting a Campaign from the Command Line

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

- 3D graphics
- Multiplayer, user accounts, or network synchronization
- In-engine LLM / inference calls
- Combat mechanics
- Whole-Ceres macroeconomic simulation or off-map planetary simulation beyond scheduled carrier timetables and voyage outcomes
