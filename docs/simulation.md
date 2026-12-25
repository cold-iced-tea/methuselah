# One simulation, many speeds

Written by Ozymandias, 25 December 2026. **(proposed)**, under Kash's instruction to build an engine that serves the full game and not only the history.

## The idea

We had four engines growing apart: Ceres by the day, Earth by the year, the long run by five years, and the packages of the game. Each had its own people, goods and governments, and each learned the same lessons again. From here there is one world state and one library of rules. **A rule says how one part of life works: how people go hungry, how a skill dies, how a lender breaks.** The same rule runs a Tuesday on Ceres, the years from 2026 to 2180, and the thousand years after. Only the length of the step changes.

Close up, a group can be opened into named people. Far away, a thousand people are one group. Totals must be the same either way.

## Three kinds of part

1. **The core** (`methuselah/sim/core.py` and beside it) keeps the state, runs the rules, applies what they ask for, counts exactly, saves, replays, and traces every event back to its causes. It knows nothing about the world.
2. **Rules** (`methuselah/sim/rules/<name>.py`), one file for each part of life. A rule never touches the state. It looks, and answers with a list of changes. Rules know nothing of each other: they meet only in the state.
3. **Trials** (`methuselah/sim/trials/<name>.json`), real episodes of history. Each has a starting state, what struck, and what really followed. A rule is believed because it passes trials its writer never saw.

The world itself (Ceres, Mars, the powers of Earth) is data, not code.

## The state

A plain dictionary that can be saved as JSON.

| Part | Shape |
|---|---|
| `day` | whole number |
| `places` | id: `kind`, `room` (people it can house), `near` {place: {`days`, `kwh_per_kg`}}, `hazard` {name: chance a year} |
| `groups` | id: `place`, `people` {`young`, `working`, `old`} whole numbers, `work` {trade: people}, `health` 0 to 1, `fed` 0 to 1, `grievance` 0 to 1, `speech` {tongue: share}, `ways` {custom: share}, `line` |
| `owners` | id: `place`, `kind` (household, firm, state, lender, trust), `group` for households, `shares` {owner: whole number} |
| `stores` | owner: {good: whole number}. Money is the good `scrip`. Mass in kg, fuel in g, power in kWh |
| `works` | id: `place`, `owner`, `kind`, `count`, `condition` 0 to 1 |
| `skills` | place: {trade: {`use`, `mend`, `make`}} people at each level |
| `deposits` | place: {good: {`left`, `ease` 0 to 1}} |
| `powers` | place: `holder` (an owner), `rests_on` {what it controls: strength}, `backing` {group: 0 to 1}, `rules` {name: value} |
| `promises` | id: `from`, `to`, `good`, `amount`, `due` (day), `every` (days or 0), `kind`, `late` (days) |
| `prices` | place: {good: scrip a unit} |
| `known` | published figures other rules may read, as `known[rule][name]` |
| `events` | recent events, each with `id`, `day`, `place`, `what`, `causes` |

People under eighteen are counted in `young` and are never characters. Nothing sexual, anywhere.

## A rule

```python
NAME = "hunger"
ABOUT = "What people eat, what happens when there is not enough, and who goes short first."
STEPS = (1, 30, 365, 1825)     # lengths in days it can be run at
SETS = ("groups.fed", "groups.health")   # fields only this rule may set
ASKS = ()                       # fields it wishes existed: ("groups.debt", "why")
NUMBERS = {
    "kcal_a_day": {"is": 2250, "low": 1900, "high": 2700, "unit": "kcal", "sure": "measured",
                   "why": "...", "source": "https://..."},
}
def step(state, days, n, draw):
    """state is read only. n[name] is a number from NUMBERS. draw("label") gives 0 to 1."""
    return [ ... changes ... ]
```

`sure` is `measured`, `estimated` or `guess`. Say guess when it is one.

A change is a dictionary. All need `why` (a few plain words). `causes` lists ids of events.

| `do` | Fields | Meaning |
|---|---|---|
| `move` | `good`, `amount`, `from`, `to` | goods or money change owner |
| `turn` | `owner`, `uses` {good: amount}, `makes` {good: amount}, `from` (`deposit`, `sun`, `air`, `ground`, `mint` or empty) | make or use up |
| `people` | `group`, `how` (`born`, `died`, `aged`, `moved`), `count` {band: number}, `to` (group, for `moved` and `aged`, as `group` or `group:band`) | people |
| `set` | `at` (dotted path), `to` | only fields in SETS, or `known.<NAME>.x` |
| `promise` | `id`, and the fields of a promise | a new debt, treaty or duty |
| `keep` / `break` | `id` | paid and finished, or failed |
| `new` / `end` | `part`, `id`, `value` | a place, group, owner, works |
| `tell` | `place`, `what` | an event worth remembering, one plain sentence |

**What is asked for may not be granted.** If ten rules ask for the same tonne, the core shares it out and each rule sees the truth on its next step. So write rules that look at what is there, never at what they hoped for.

## Writing a good one

- **From causes, never from dates or wished-for endings.** If something should happen, find the pressure that makes it happen.
- **Real first.** Find out how it works in life, with sources, then write the smallest rule that shows it. Three mechanisms that matter beat twenty that do not.
- **Any length of step.** Turn a yearly rate r into a step with 1 - exp(-r * days / 365). Ten years by the day and ten years by the year should end within 10%.
- **Thresholds, slack and memory** make histories: people cope, cope, cope, then break. Put them where life has them.
- **What a player could do about it.** At the end of the file, in comments: five things a person or a town could do to change the result, and what each costs them.
- Small numbers of people are lumpy. A town of 200 can lose its last pump mechanic in one accident.

`python3 -m methuselah.sim.bench <name>` runs a rule alone on a small made-up world and checks its form, counting, repeatability and step lengths. It cannot tell you whether the rule is true.

## Who may set what

One field, one rule. Two rules that want to change the same thing leave their part in `known`, and the owner of the field reads both.

| Rule | Sets |
|---|---|
| births | (people born) |
| deaths | (people died, aged) |
| sickness | groups.health |
| moving | (people moved) |
| wealth | owners.shares |
| hunger | groups.fed |
| lifesupport, energy, mining, making, trade, taxes, patronage, bigmoney | none; they move and turn goods, and publish in `known` |
| wear | works.condition |
| building | works.count, places.room |
| work | groups.work |
| markets | prices |
| lending, insurance | none; they use promises |
| skills | skills |
| invention | known.invention |
| machines | known.machines |
| governing | powers |
| law | known.law |
| protest | groups.grievance |
| leverage | none; promises and `tell` |
| culture | groups.speech, groups.ways, groups.line |
| accidents | places.hazard |

`known` belongs to whoever publishes it.

## Meeting the live game

The live game keeps exact records for every named person through the shared base (`docs/shared-base.md`). This engine does not replace that. A group that is being looked at is opened into people whose totals match it, their deals go through the shared base, and the group's totals follow. A place nobody is looking at runs on the rules alone.
