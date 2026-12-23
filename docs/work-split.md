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

# Contract additions after design review (2026-12-23). These win over anything above.

## Replay
- `new` stores the seed, engine version and the full validated content inside the save. Later edits to `content/` never affect an existing save.
- Each command is one atomic transaction that appends resolved events: the actual outcome of every chance roll and the game time it happened. Rebuild applies events; it never re-rolls, rereads content or reads the wall clock.
- With the real clock, elapsed time is written as an explicit time-advance event before the command runs.
- Test: rebuild a save, continue playing both copies with the same actions, and they stay identical.

## Time
- One ordered queue of due events, sorted by game time, then priority, then stable id. Advancing processes each in turn, including events created on the way. Schedules, pressures, contracts and ships all use it.
- `wait 12w` equals 84 waits of `1d`. If something needs the player's decision, time stops there and says why, unless `--through` is given.

## Knowledge
- A person's knowledge is a list of immutable claims: fact, what they believe, source, time, and any request to keep the source private. Two people can hold the same fact from different sources.
- Player-safe output is filtered before lookup, not after. An unknown id and a hidden id give the same refusal. `why` shows the player only their own chain: if Teo confirms the leak, nothing points to Dov.
- `brief` returns only the public part by default. `brief --storyteller` adds the hidden part.

## Player authority
- Commands that spend the player's money, sign, promise, take a job, disclose a fact or name an heir create a proposal. `confirm ID` applies it, `decline ID` drops it. The storyteller confirms only after the player has said so; `--by-player TEXT` records the player's words.
- `record` stores a transcript only. Text in it never changes money, facts or contracts.

## Money and contracts
- Contracts have states: offered, signed, active, fulfilled, breached, cancelled. Money promised to an unsigned contract sits in a hold account and is released to the named payee or refunded.
- Reference test: Kash's 200 and Wanjiru's 1,700 are held, then 1,900 goes to the fitter when Oyelaran signs, or all of it returns if he does not. Repayment is 108 percent from the cargo if the ship returns, and a recorded loss if it does not.
- Death: time of death is fixed, jobs and unsigned offers end, debts are settled from the estate, the rest goes to the named heir or to auction. The heir keeps only their own knowledge. The player then controls the heir.

## Situations
- Roles, places, ships and objects are typed variables. Pressures, effects, traces and prose refer to `$role`, never to a person's id. A hand-cast person is only a preferred binding.
- Outcomes are exclusive: exactly one resolution or default outcome fires, first match in the listed order.
- `tools/validate_content.py` must pass for the Patient Margin recast with different people and ship, and for an unrelated registrar situation.
