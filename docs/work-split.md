# Who builds what, and the contract between the parts

| Part | Owns | Builder |
|---|---|---|
| Engine | `methuselah/`, `README.md`, `tests/unit/` | engine worker |
| World content | `content/`, `tools/validate_content.py` | content worker |
| Acceptance tests | `tests/acceptance/` | test worker |
| Playtests | `docs/playtests/` | playtest worker |

Edit only what you own. If you need a change elsewhere, say so in your report. Python standard library and SQLite only.

## Command line
`python3 -m methuselah --save <file> <command> [args]`. JSON on stdout with `--json`, readable text otherwise. Exit 0 on success, 2 when the world refuses an action (JSON: `{"ok": false, "reason": "..."}`), 1 on a fault. Success is `{"ok": true, "data": {...}}`.

- `new --seed N --content content/ [--clock test|real]` · `look` · `people` · `move PLACE` · `wait DURATION` (`90m`, `4h`, `2d`, `12w`)
- `talk PERSON --topic TEXT` returns only what that person knows and is willing to say. `tell PERSON --fact FACT_ID` · `record --with PERSON --text TEXT`
- `pay PERSON AMOUNT --for TEXT` · `contract offer|sign|show` · `job take|quit|list` · `promise add|keep|break|list` · `heir name PERSON`
- `history [--about ID] [--search TEXT]` · `why FACT_ID` · `ledger` · `check` · `rebuild`
- `brief` returns `{"public": {...}, "storyteller_only": {...}}`. Every other command is player-safe unless called with `--storyteller`.

## Content files (JSON, one object per file, ids are lowercase kebab-case)
- `content/places/*.json`: id, name, description, exits [{to, minutes}], open_hours
- `content/people/*.json`: id, name, age, home, job {title, place, pay}, money, traits, skills, wants, relationships [{to, kind, note}], schedule [{days, from, to, place, activity}], knows [{fact, source, willing_when}]
- `content/facts/*.json`: id, statement, truth (true/false), hidden (true/false), about [ids]
- `content/ships/*.json`: id, name, kind (scheduled|independent), route, timetable or departure conditions, crew, berths, contracts
- `content/situations/*.json`: id, summary, roles [{role, requires, cast (optional person id)}], hidden_facts, pressures [{after, if, effects}], default_outcomes [{chance, effects}], traces [{when, where_or_who, fact}], ways_in (at least 3), resolutions [{if, effects}]
- `effects` and `if` are lists from a small general vocabulary: money transfer, contract sign or end, person moves or changes job, fact learned, fact set, physical value changes, ship departs, arrives or is lost, trace appears. If content needs a verb outside it, list it in `content/VOCABULARY.md`; the engine implements that file.
