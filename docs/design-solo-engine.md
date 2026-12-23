# Methuselah solo RPG engine: design, first milestone

## Intent
Kash wants to play a full tabletop-style science fiction campaign with an AI storyteller, over many sessions, and find out where the system forgets, contradicts itself or leaks secrets. This is the foundation for the later MMO. Text first.

## Core split
- The engine owns the truth: time, places, people, money, contracts, physical facts, who knows what. It is deterministic given a seed and a log of actions.
- The storyteller (any AI agent, in chat) voices people and describes scenes. It reads the world and changes it only through engine commands. It cannot edit state directly, and the engine refuses impossible actions with a reason.
- No model API calls inside the engine in this milestone. It must run and be tested with no model at all.

## Content model: situations, not quests
A situation is a real condition in the world: people with wants, a hidden physical fact, pressure and a deadline. No trigger checklist, no waiting for the player.
- It advances on the clock whether or not the player is there, and has a default outcome if nobody interferes.
- It leaves traces: tabs, filings, rumours, absences, news. Traces are how a player finds it, early, late or afterwards.
- Every situation needs at least three independent ways in.
- Roles are filled from residents who fit (skills, job, debts, relationships). Named people may be cast by hand. A template must be able to produce a different cast and place from another seed.
- Reference case: the leaking door on the Patient Margin (docs/scene-01.md). Left alone, Tunde signs, the ship sails, the seal gets worse, and the seed decides whether it returns.

## People
Schedule by hour and weekday, location, job, money, wants, relationships, what they know and how they learned it. They act on their own schedule and on deadlines. Only people near the player need detail.

## Ships
Scheduled carriers run timetables between Ceres and a few off-map destinations with multi-week voyages. Independent haulers like the Patient Margin leave when they have crew and cargo.

## Memory
- Append-only event log is the record. Current state is derived and can be rebuilt from it.
- Money moves only through a double-entry ledger.
- Knowledge is per person: fact, source, time learned, belief (may be wrong). Player knowledge is tracked the same way.
- `brief` gives the storyteller a bounded packet for the current scene: who is here, what each knows, open promises and debts, relevant past events. Hidden truths are in a separate storyteller-only section, clearly marked.

## Commands (JSON output, plus readable text)
new, load, brief, look, people, talk/tell (records what was said to whom), move, wait/advance, pay, contract, job, promise, heir, history (search), why (trace a fact to its events), check (integrity), rebuild.

## Tests that matter
1. Leave the Patient Margin alone for 12 weeks: it resolves by itself and leaves findable traces.
2. Different player choices give different outcomes from the same seed.
3. 500+ scripted actions across many sessions, saved and reloaded: rebuild equals live state, ledger balances, no person knows something without a source.
4. Early facts and promises are retrievable by `brief` or `history` after those 500 actions.
5. Player-facing output never contains a hidden fact the player has not learned.
6. Same seed and actions give the same world.

## Scope
In: the Docks, Company Decks, Rings and port office; the ten residents in docs/world-bible.md plus Ines, Oyelaran, Teo and Dov; one full situation, plus two more different in kind to prove the template; heirs on death.
Out: graphics, multiplayer, accounts, inference calls, combat, whole-Ceres economy, other planets.

## Calls made by Ozymandias, open to change
Python 3 standard library and SQLite. Real time by default, with an explicit test clock that can be advanced. Currency is a placeholder called scrip.
