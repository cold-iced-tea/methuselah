# Living station

Kash's direction, 2026-12-24. Ceres runs in real time for players. Development can advance time. The first step is a fishbowl: we look into a world running by itself while we get it right. This is a phase of development, not a visual product, so the view is plain text. We use it to cut the running cost without losing fidelity, then to work out cost per player.

The world must be fun as a game of rules and systems. Models are for when a player goes off the deep end, not for ordinary play.

Today 90 days with no player logs about 370 events, mostly timers and ships. Residents have schedules but do not earn, spend, hire or trade. This work gives them working lives.

## Shape

- New package `methuselah/society/`. Python standard library only. It does not import the campaign engine, and the campaign engine does not import it yet. Joining the two is later work.
- It must reach 5,000 residents, so it does not use the campaign's hashed event log for routine life. Routine shifts, meals and rent update state and totals. Only notable things become events.
- No model calls anywhere in it.
- Same seed and same steps give the same world, whether time advances in one long step or many short ones.

## Rules of the world

1. Money is whole scrip and is never created or lost inside Ceres. It enters when off-station buyers pay for water, propellant, repairs and salvage, and leaves when Ceres buys imports or sends money away. Every payment names a payer, a payee and a reason. A check proves the books balance.
2. Water, food, parts and power are quantities. They are produced, moved, used and run out. Air is free to people, but keeping it running costs work and parts, and neglect has consequences.
3. Residents have a home, a job or none, skills, savings, costs, health, ties and an ambition. They choose between available options for reasons we can print. No outcome is scripted, and wealth is not capped or evened out.
4. Employers pay from what they hold. They hire, cut hours, raise wages when short of staff, and can fail. Loans come from a lender with real deposits, and borrowers can default.
5. Prices move with stock and demand.
6. Ships carry crew, cargo and passengers on real travel times.
7. A job is a weekly routine with standing rules. A player's character will use the same kind of routine later, so do not make a residents-only shortcut.
8. The 29 written residents appear with their own names, jobs, homes, skills, money and ties from `content/people`. The rest are generated from the world bible's naming and culture. No secret from `content/facts` or a person's private fields enters this package's output.

## The boundary both sides build to

`methuselah/society/api.py`, class `Station`:

- `Station.new(seed: int, residents: int, start: str) -> Station`
- `advance(minutes: int) -> None`
- `snapshot() -> dict`
- `person(id) -> dict | None`: one life in detail, including the reasons for their recent choices
- `events_since(seq: int, limit: int = 200) -> list[dict]`
- `save(path)` and `Station.load(path)`

`snapshot()` returns:

```
{"schema": 1, "time": ISO, "seed": int,
 "places":   [{"id","name","ring","kind","people": int, "open": bool}],
 "people":   [{"id","name","place","to": place|null, "arrives": ISO|null,
               "doing": "work|sleep|travel|leisure|train|sick|away", "employer": id|null}],
 "employers":[{"id","name","place","staff","openings","wage","cash","status"}],
 "ships":    [{"id","name","state": "docked|outbound|away|inbound","place","departs","arrives","crew"}],
 "goods":    [{"id","name","stock","unit","price","made_per_day","used_per_day"}],
 "totals":   {"population","employed","seeking","median_savings","top_tenth_share",
              "money_on_station","money_in","money_out","loans","defaults","air_health"},
 "cost":     {"sim_minutes","cpu_seconds","events","state_bytes","model_calls": 0}}
```

An event is `{"seq","time","kind","place","people": [ids],"employers": [ids],"text"}`, where `text` is one plain sentence.

Changes to this boundary go through the coordinator.
