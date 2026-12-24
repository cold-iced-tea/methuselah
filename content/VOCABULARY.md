# Methuselah Content Vocabulary

Version: 11 (2026-12-23, aligned with Fourteenth additions and Sixth review)

This file defines the exact JSON conventions, condition predicates, and effect
verbs used under `content/`. The engine implements this vocabulary; content
files must not use verbs or fields outside it.

---

## 1. General Conventions

- **IDs**: lowercase kebab-case matching `^[a-z0-9]+(?:-[a-z0-9]+)*$`.
- **Campaign epoch**: `2260-08-14T06:50` (Tuesday, 14 August 2260, Ceres 24-hour
  local clock). All relative durations in situations start from `starts_at`
  (defaults to campaign epoch).
- **Durations**: single integer plus unit `<int><unit>` where `<unit>` is:
  - `m` (minutes)
  - `h` (hours = 60m)
  - `d` (days = 24h)
  - `w` (weeks = 7d)
- **Weekdays**: `["mon", "tue", "wed", "thu", "fri", "sat", "sun"]`.
- **Clock times**: `"HH:MM"` on a 24-hour clock. `"24:00"` is valid only as a
  range end (`to`).
- **ISO timestamps**: `"YYYY-MM-DDTHH:MM"` (Ceres local 24-hour clock).
- **Currency**: integer `scrip`.
- **Typed variables inside situations**:
  - `$<var>` refers to a role declared in `roles` (type `person`, `place`,
    `ship`, `object`, `fact`, or `contract`). It is used identically in
    structured fields (`if`, `effects`, `actions`, `traces`, `ways_in`,
    `hidden_facts`, `initial_values`, `fact_templates`, `resolutions`,
    `default_outcomes`) **and in prose strings** (rendered to the bound
    entity's display name or label).
  - `$player` refers to the player character.
  - Situations never hardcode a literal person ID, ship ID, place ID, contract
    ID, or character name in pressures, effects, actions, traces, ways in,
    outcomes, resolutions, fact templates, or prose. A role's `cast` value is
    only a preferred binding for the default campaign.
- **No-fallback casting rule**:
  - Every role must resolve to a candidate matching its `type` and `requires`
    (and its `from` grouped binding, if specified).
  - If any role has no qualified candidate, or a `from` target is missing or
    `null`, situation instantiation **fails with an error** — never fall back
    to the default `cast` or an unqualified entity.
- **System ledger accounts** for `money_transfer`:
  - `"hold:<contract_id>"` (or `"hold:$<contract_role>"` inside situations) —
    hold account for funds promised to an unsigned contract (released to payee
    on sign, refunded to recorded depositors on cancel/decline).
  - `"escrow:<label>"` — escrow holding account (must never go negative).
  - `"civic:treasury"` — Ceres civic treasury.
  - `"external:<label>"` — external/off-map counterparty.
- **Contract states**: `offered`, `signed`, `active`, `fulfilled`, `breached`,
  `cancelled`.
- **Ship states**: `berthed`, `departed`, `in_transit`, `arrived`, `grounded`,
  `lost`.
- **Situation exclusivity**: `resolutions` and `default_outcomes` are exclusive;
  exactly one fires, **first match in listed order**.

---

## 2. File Schemas

Each directory holds one JSON object per file, named `<id>.json`.

### `content/opening.json`
Player-facing start of a new campaign. At most **150 words** in `text`, zero
hidden facts, ending on a moment where the player acts. Must **not** assume the
player already asked for work (offers may follow from visible cues such as new
boots, or wait for the player to ask).
```json
{
  "id": "opening",
  "epoch": "2260-08-14T06:50",
  "start_place": "wanjiru-counter",
  "player": {
    "money": 212,
    "bunk_place": "old-company-decks-3",
    "bunk_nights_paid": 6,
    "job": null,
    "heir": null,
    "known_facts": []
  },
  "present_by_description": [
    {"id": "wanjiru-lindqvist", "description": "the woman behind the noodle counter"},
    {"id": "tunde-bhatt", "description": "a young dock loader sitting off shift"}
  ],
  "known_places": ["wanjiru-counter", "docks-concourse", "berth-14", "port-office", "old-company-decks-3", "clinic-spinning-ward"],
  "text": "..."
}
```

### `content/places/<id>.json`
```json
{
  "id": "wanjiru-counter",
  "name": "Wanjiru's Counter",
  "district": "docks",
  "tags": ["counter", "food", "eatery"],
  "gravity_g": 0.03,
  "description": "...",
  "exits": [{"to": "docks-concourse", "minutes": 4}],
  "open_hours": {
    "days": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"],
    "from": "05:30",
    "to": "23:30"
  }
}
```
Exits are symmetric (every edge `A -> B` of `m` minutes has `B -> A` of `m` minutes).
`tags` is a list of functional place tags (e.g. `clinic`, `registry`, `civic-office`, `port-office`, `public-square`, `desk`, `bunks`, `berth`, `yard`) used by situation place role `requires.tags` so recasts only bind places that truthfully fit the role.

### `content/jobs/<id>.json`
Explicit work offers available from world start (in addition to open ship
berths auto-exposed from `content/ships/*.json`):
```json
{
  "id": "clinic-parcel",
  "title": "Parcel delivery to Spinning Ward Clinic",
  "employer_id": "wanjiru-lindqvist",
  "location_id": "wanjiru-counter",
  "destination_place_id": "clinic-spinning-ward",
  "recipient_id": "sunniva-achebe",
  "pay": 15,
  "duration_hours": 2,
  "job_kind": "delivery",
  "repeatable": false,
  "slot": "morning",
  "max_per_day": 1,
  "includes_meal": false,
  "open_hours_required": false,
  "expires_at": "2260-08-14T09:00",
  "events": [
    {"at_minute": 35, "text": "...", "fact": null}
  ],
  "notes": "Parcel due at the spinning-ward clinic in the Rings by 09:00 for 15 scrip on delivery."
}
```
- `job_kind`: `"shift"`, `"delivery"`, or `"berth"`.
- `destination_place_id` / `recipient_id`: optional (used for `"delivery"`).
- `repeatable`: boolean (default `false`).
- `slot`: optional string naming the shift window (e.g., `"morning"`,
  `"afternoon"`, `"day"`, `"evening"`).
- `max_per_day`: optional positive integer capping how many times the job may
  be completed per calendar day (e.g., `1` for Wanjiru's morning counter shift).
- `includes_meal`: optional boolean (default `false`); when `true`, completing
  the shift records a meal provided by the employer.
- `open_hours_required`: optional boolean (default `false`); when `true`, the
  job may only run while `location_id` is within its `open_hours`.
- `expires_at`: optional ISO timestamp (`"YYYY-MM-DDTHH:MM"`). Once the world
  clock passes `expires_at`, the offer is no longer available.
- `events`: optional list of small playable in-shift beats shown as the shift
  advances, each with:
  - `at_minute`: integer offset inside the shift (`0 < at_minute < duration_hours * 60`).
  - `text`: concrete, stranger-safe observation (never hints at a hidden fact).
  - `fact`: optional `fact_id` or `null` (must exist in `content/facts/` if set).

### `content/people/<id>.json`
```json
{
  "id": "wanjiru-lindqvist",
  "name": "Wanjiru Lindqvist",
  "age": 45,
  "tier": "named",
  "appearance": "A watchful woman in her forties, apron wiped clean, a stylus tucked beside her ear.",
  "greeting": "Morning. Bowl's six scrip if you're hungry, water's free.",
  "refusal_reply": "Fair enough. I won't push it—ask again if you change your mind.",
  "repeat_reply": "Already gave you what I have on that.",
  "wake_reply": "If you're knocking before five-thirty, it better be water or a fire.",
  "stage_directions": {
    "voice": "Dry, grounded, plain about prices and fair dealing.",
    "mood": "Watchful and steady.",
    "open_want": "Keep the kettle hot, the counter solvent, and bowls moving.",
    "manner": "Wipes the counter with an unhurried sweep and meets your eye directly."
  },
  "reactions": {
    "threat": {"kind": "stand_firm", "trust_delta": -25, "says": "..."},
    "lie": {"kind": "spread_word", "trust_delta": -15, "says": "..."},
    "insult": {"kind": "refuse", "trust_delta": -15, "says": "..."},
    "named_heir": {"accepts": true, "trust_delta": 10, "says": "..."}
  },
  "home": "middle-rings-plaza",
  "job": {"title": "Counter owner", "place": "wanjiru-counter", "pay": 0},
  "money": 1700,
  "traits": ["fair-lender", "observant", "lender"],
  "skills": ["accounting", "cooking", "negotiation"],
  "wants": ["keep the counter solvent"],
  "relationships": [
    {"to": "ines-barrow", "kind": "creditor", "trust": 15, "note": "..."}
  ],
  "schedule": [
    {"days": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"], "from": "00:00", "to": "05:45", "place": "middle-rings-plaza", "activity": "Sleeping at home"},
    {"days": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"], "from": "06:00", "to": "15:00", "place": "wanjiru-counter", "activity": "Running the noodle counter and credit slate", "seen_as": "Serving bowls behind the kettle"}
  ],
  "knows": [
    {
      "fact": "pm-crew-tab-unpaid",
      "belief": true,
      "source": "document:wanjiru-counter:crew-tab-slate",
      "learned_at": "2260-08-14T06:30",
      "keep_source_private": false,
      "willing_when": [{"type": "asked_about", "topic": "patient-margin"}]
    }
  ],
  "topics": [
    {
      "ask": ["work", "job", "jobs", "shift", "parcel", "berth"],
      "says": "...",
      "when": [{"type": "always"}],
      "reveals": null
    }
  ]
}
```
- `appearance`: how a stranger describes the person before learning their name
  or role — must **never** include their job title, ship name, any secret, or
  room-bound props/positions that read wrong when the person moves elsewhere.
- `greeting`: non-empty in-voice line spoken when greeted (not a job dump).
- `refusal_reply`: non-empty in-voice reply when the player declines an offer
  from this person (the offer stays dropped until asked again).
- `repeat_reply`: non-empty in-voice reply when the player asks for something
  this person already answered in the same conversation.
- `wake_reply`: non-empty, **unique per resident** in-voice reaction when
  woken during sleep hours.
- `stage_directions`: required object on **every** resident (including those
  with no secrets, so its presence gives nothing away) holding openly visible
  performance notes for the narrator's `scene` view:
  - `voice`: cadence and phrasing style.
  - `mood`: openly visible bearing or temperament.
  - `open_want`: what they visibly want right now (never a private or secret goal).
  - `manner`: a brief physical habit while interacting.
  Must never mention secrets, hidden facts, ship names, or that anything is
  being concealed or avoided.
- `reactions`: required object describing how the person handles hostility,
  dishonesty, and being named as someone's heir (threats never unlock guarded
  topics):
  - `threat`: `{"kind", "trust_delta", "says"}` where `kind` is one of
    `"stand_firm"`, `"call_port_office"`, `"yield_once"`, or `"spread_word"`,
    and `trust_delta < 0`. (`"yield_once"` means fear moves them once and they
    remember it.)
  - `lie`: `{"kind", "trust_delta", "says"}` where `kind` is one of
    `"challenge"`, `"refuse"`, `"call_port_office"`, or `"spread_word"`, and
    `trust_delta < 0`.
  - `insult`: `{"kind", "trust_delta", "says"}` where `kind` is one of
    `"dismiss"`, `"refuse"`, `"spread_word"`, or `"call_port_office"`, and
    `trust_delta < 0`.
  - `named_heir`: `{"accepts", "trust_delta", "says"}` where `accepts` is a
    boolean (whether they are willing to take on being named heir),
    `trust_delta` is an integer, and `says` is what they say on hearing it.
- `life`: required object describing the resident as a person (independent of
  any plot or secret; people with secrets have as much to say as people without):
  - `origin`: non-empty string saying where they come from.
  - `likes`: non-empty list of resident IDs they like (excluding self).
  - `dislikes`: non-empty list of resident IDs they cannot stand (excluding self,
    disjoint from `likes`).
  - `complaint`: non-empty string (everyday annoyance).
  - `pleasure`: non-empty string (small joy).
  - `ambition`: non-empty string (personal goal; never a hidden plot).
  - `proud_of`: non-empty string (concrete small achievement).
  - `opinions`: list of `>= 2` entries `{"about": "<person_id>", "says": "...",
    "trust_min": <int>}` about other residents.
  - `gossip`: list of `>= 1` entries `{"ask": [...], "says": "...",
    "accurate": <bool>, "trust_min": <int>}` — harmless, may be wrong, never
    hints at a situation or hidden fact.
- `requests`: list of `>= 0` small personal favours tied to the resident's life
  and schedule (most residents keep `requests: []` — strangers are not offered
  errands by everyone). Pay stays a modest favour (`reward.money <= 12`, net
  `reward.money - cost.money <= 8`); trust and later scenes carry the value:
  - `id`: unique kebab-case ID.
  - `title`: short player-facing title.
  - `when_active`: `{"days": [...], "from": "HH:MM", "to": "HH:MM", "place": "<place_id>"}`.
  - `pitch`: how they raise it themselves.
  - `ask_player`: optional question they ask the player (`""` allowed; avoid
    formulaic binary questions).
  - `cost`: `{"money": <int >= 0>, "minutes": <int >= 0>}`.
  - `reward`: `{"money": <int >= 0, <= 12>, "trust_delta": <int>}`.
  - `outcomes`: `{"done": "...", "refused": "...", "failed": "..."}` in voice.
- **Safe invention subjects (`free`)**: `talk` may return the same fixed list
  for every resident (so it reveals nothing):
  `["tastes", "habits", "minor_memories", "small_talk", "ordinary_objects"]`.
  The storyteller may invent only inside these subjects — never about money,
  law, ships, crimes, deaths, other people's conduct, or active investigations.
- `topics`: list of conversational topic entries (`>= 6` for main/`named`
  residents, `>= 3` for minor residents):
  - `ask`: non-empty list of lowercase trigger words/phrases matched against
    `talk --topic`. Keep major domains separate (do **not** bundle `earth`,
    `copies`, `heirs`, `long life`, or `ships` into one catch-all topic) so the
    engine can return the best single answer.
  - `says`: what the person tells a stranger in their own voice. Deflections
    must sound ordinary and must not announce a secret. Give trade questions
    concrete numbers (day rates, certificate cost, bot shift rate, bunk balance,
    what a berth is, refusal rules).
  - `when`: list of condition objects (implicit AND; same vocabulary as
    `willing_when`). Any line naming a date, a ship's plans, an open offer, a
    count of days, or a dispute **must** carry a `when` guard plus a post-change
    variant so speakers stay consistent after ships depart, ground, arrive, or
    are lost, and after situations resolve or 12 weeks pass.
  - `reveals`: optional `fact_id` or `null`. When non-null, must reference a
    fact that the speaker already knows in `knows`.
- `job.title`: string or `null` (unemployed); `job.place`: place id or `null`;
  `job.pay`: integer scrip per shift/day (0 for self-employed or unemployed).
- `traits` / `skills`: lowercase kebab-case tags used for role matching.
- `relationships[].trust`: integer in `[-100, 100]` (default `0`).
- `schedule`: covers every minute of every day `mon`–`sun` (`00:00`–`24:00`)
  with zero gaps and zero overlaps. Transitions between different places must
  be travel-feasible:
  - If an entry's `activity` begins with `"Transit to "`, its duration must be
    `>=` shortest-path minutes from the previous entry's place to the next
    entry's place.
  - Otherwise, if its `place` differs from the previous entry's place, the
    entry's own duration must be `>=` shortest-path minutes between them.
  - Wrap-around from Sunday `24:00` to Monday `00:00` is checked the same way.
- `schedule[].seen_as`: optional string describing only what a stranger
  looking at the person would notice (used by player-facing `look` and
  `people` instead of the private `activity`). Required whenever `activity`
  mentions seals, gauges, leaks, tabs, debts, rig logs, telemetry gaps,
  concession drafts, inspections, keeping low, or anything else tied to a
  hidden fact. `seen_as` must never hint that a secret exists.
- `knows`: immutable initial knowledge claims. Multiple people may hold the
  same `fact` from different sources. Each `(person, fact, source)` tuple must
  be unique, and `source` must be non-empty using one of:
  - `witnessed:<place_or_ship_id>` — direct observation at a place or ship.
  - `told_by:<person_id>` — told by another resident (must exist, cannot be
    self, must not form a cycle, and the speaker must also know that fact).
  - `document:<place_id>:<label>` — read from a filing, slate, manifest, or
    ledger at `<place_id>`.
  - `overheard:<place_id>` — overheard conversation at `<place_id>`.
  - `public:<place_id>` — public posting or common knowledge at `<place_id>`.
  - `personal:<label>` — first-person involvement, contract, or memory.
- `knows[].belief`: boolean (may disagree with the fact's `truth`).
- `knows[].learned_at`: ISO timestamp (`<=` campaign epoch for initial claims).
- `knows[].keep_source_private`: boolean; when `true`, the engine must not
  reveal this claim's `source` in player-facing `talk` or `why` output.
- **Resident-line isolation**: Resident files under `content/people/` must only hold permanent character knowledge and non-plot conversation topics. Plot-dependent knowledge claims and dialogue belong in `content/situations/*.json` under `role_claims` and `role_topics`, written against `$role` variables so whoever fills the role holds them and nobody else does. A resident line may not mention a situation-only fact, object, ship, person, or place.

### `content/common/<id>.json`
Public knowledge shared by residents across Ceres, drawn from
`docs/world-bible.md`. Nothing in `content/common/` may reference or hint at a
situation or a hidden fact.
```json
{
  "id": "air-strike-2140s",
  "category": "air-strike",
  "ask": ["air strike", "air-strike", "strike", "free air", "2140s", "breathing fee"],
  "account": "In the 2140s, the first-generation companies still charged dock and deck workers by the litre for breathable air. A station-wide strike shut down the ice lifts and freight collars until the charter made breathable air a public right.",
  "opinions": [
    {
      "stance": "pro-public-right",
      "held_by": ["traits:pragmatic,observant,tired,retired-hand", "districts:docks,company-decks,inner-rings"],
      "says": "You don't put a meter on the thing keeping your lungs open. Everything decent on this rock grew out of that strike."
    }
  ]
}
```
- `category`: one of `"air-strike"`, `"copies-law"`, `"companies"`, `"rent"`,
  `"work"`, `"certificates"`, `"ships-routes"`, `"places"`, `"food"`,
  `"religion-funerals"`, `"earth"`, `"scandals"`.
- `ask`: non-empty list of lowercase trigger words/phrases for loose matching.
- `account`: plain factual public account.
- `opinions`: 2 to 3 opposed stances, each with `stance` (kebab-case),
  `held_by` (non-empty list of `"traits:<csv>"`, `"skills:<csv>"`, or
  `"districts:<csv>"` selectors), and `says` (short opinionated line).

### `content/facts/<id>.json`
Static baseline facts for the default campaign (referenced by `people/*.json`
`knows` claims):
```json
{
  "id": "pm-seal-leaking-vacuum",
  "statement": "...",
  "truth": true,
  "hidden": true,
  "about": ["patient-margin", "dov-amadi"]
}
```
When a situation is instantiated, its `fact_templates.<fact_role>` entries
override static fact statements and `about` lists by rendering `$role`
variables with the active bindings (so a recast never carries default names).

### `content/ships/<id>.json`
Ships declare `berth` and `yard` (place IDs) plus `crew` entries so grouped
bindings in situations derive ship-dependent roles directly from the ship file:
```json
{
  "id": "patient-margin",
  "name": "Patient Margin",
  "kind": "independent",
  "berth": "berth-14",
  "yard": "repair-yard",
  "status": "berthed",
  "route": "Ceres - Outer Belt relay depots (9 weeks round trip)",
  "timetable": null,
  "departure_conditions": {
    "target_departure": "2260-08-17T06:00",
    "requires": ["cargo_loaded", "crew_complete"]
  },
  "crew": [
    {"role": "captain", "person": "captain-oyelaran"},
    {"role": "first-mate", "person": "ines-barrow"},
    {"role": "deckhand", "person": "teo"},
    {"role": "general-hand", "person": null}
  ],
  "berths": [
    {"role": "general-hand", "pay": 1400, "voyage_duration": "9w", "status": "open", "note": "Paid on return"}
  ],
  "contracts": [
    {"id": "contract-pm-tab-wanjiru", "parties": ["patient-margin", "wanjiru-lindqvist"], "status": "active", "amount": 640, "terms": "..."}
  ]
}
```
Scheduled carriers set `timetable` to:
```json
{
  "cycle_days": 280,
  "next_departure": "2260-08-24T08:00",
  "outbound_duration": "18w",
  "dock_stay_days": 28
}
```
and `departure_conditions` to `null`.

### `content/situations/<id>.json`
```json
{
  "id": "leaking-cargo-seal",
  "summary": "$ship is due out from $berth in three days with a failing $seal.",
  "starts_at": "2260-08-14T06:50",
  "roles": [
    {"role": "ship", "type": "ship", "requires": {"kind": "independent"}, "cast": "patient-margin"},
    {"role": "captain", "type": "person", "from": "$ship.crew.captain", "requires": {"skills": ["piloting"], "traits": ["proud"]}, "cast": "captain-oyelaran"},
    {"role": "berth", "type": "place", "from": "$ship.berth", "requires": {"district": "docks"}, "cast": "berth-14"},
    {"role": "yard", "type": "place", "from": "$ship.yard", "requires": {"district": "docks"}, "cast": "repair-yard"},
    {"role": "repair_loan", "type": "contract", "id_template": "contract-$ship-repair-loan", "requires": {}, "cast": "contract-patient-margin-repair-loan"}
  ],
  "hidden_facts": ["$leak_fact"],
  "fact_templates": {
    "leak_fact": {
      "statement": "$ship's $seal leaks in vacuum: 0.2 kPa an hour in week one, worsening to 1.1 kPa an hour by week nine.",
      "truth": true,
      "hidden": true,
      "about": ["$ship", "$berth", "$former_hand", "$captain"]
    }
  },
  "initial_values": [
    {"subject": "$ship", "key": "seal_leak_kpa_hr", "value": 0.2}
  ],
  "actions": [
    {
      "id": "check-counter-slate",
      "label": "Check the credit slate behind $counter",
      "at": "$counter",
      "with": "$creditor",
      "if": [],
      "cost": {"money": 0, "minutes": 10},
      "effects": [
        {"type": "learn_fact", "who": "$player", "fact": "$tab_fact", "source": "document:$counter:crew-tab-slate"}
      ],
      "refusal": "Nothing to read on the slate right now."
    }
  ],
  "pressures": [...],
  "resolutions": [...],
  "default_deadline": "63d",
  "default_outcomes": [...],
  "traces": [...],
  "ways_in": [...]
}
```
- **Role types**: `"person"`, `"place"`, `"ship"`, `"object"`, `"fact"`,
  `"contract"`.
- **Grouped bindings (`from`)**: optional selector binding a role directly from
  another bound entity before falling back to general search (and never falling
  back on failure):
  - `"$<ship_role>.<field>"` (e.g., `"$ship.berth"`, `"$ship.yard"`) reads the
    place/entity ID field from the bound ship JSON.
  - `"$<ship_role>.crew.<crew_role>"` (e.g., `"$ship.crew.captain"`,
    `"$ship.crew.first-mate"`, `"$ship.crew.deckhand"`) reads `person` from the
    matching `crew[]` entry in the bound ship JSON.
  - If the field or crew slot is missing or `null`, or does not satisfy
    `requires`, binding **fails** (no fallback).
- **Contract roles (`type: "contract"`)**: carry `"id_template"` containing
  `$role` variables (e.g., `"contract-$ship-repair-loan"`). When instantiated,
  the engine substitutes entity IDs (never display names) into `id_template` to
  produce a unique, recast-safe contract ID used in `contract_status`,
  `contract_set`, and `hold:$<contract_role>`.
- **Fact templates (`fact_templates`)**: object keyed by `fact` role name
  (without `$`). Each entry has:
  - `statement`: template string using `$role` variables (rendered to display
    names/labels).
  - `truth`: boolean.
  - `hidden`: boolean.
  - `about`: list of `$role` variables (resolved to bound entity IDs).
  For recasts, the engine creates distinct rendered fact records so default-cast
  fact IDs and statements never leak into a recast story.
- **Role claims (`role_claims`)**: list of knowledge claims attached to bound
  `$person` roles at situation instantiation time (`who`, `fact`, `source`,
  `belief`, `learned_at`, `keep_source_private`, `willing_when`, all using
  `$role` variables).
- **Role topics (`role_topics`)**: object keyed by `person` role name (without
  `$`) mapping to topic lists (`ask`, `says`, `when`, `reveals`, `conveys`)
  using `$role` variables (plus `$<ship_role>.berth_pay` and
  `$<ship_role>.berth_weeks` for open-berth pay and duration). Rendered at
  situation instantiation time and appended to the bound person's dialogue.
- **Action rules**:
  - `cost.money` is what the player must be able to afford; it is never charged
    by itself. Only `money_transfer` effects move money.
  - An action whose only condition is that the player does not know something
    yet is a **lead** (shown by `act` only once unlocked by a trace, sign, or
    conversation; asking directly always works).
  - `at`: `$<place_role>`. `with`: optional `$<person_role>`.
  - `npc`: optional `{"who": "$<person_role>", "if": [...], "after": "<duration>"}`.
  - `refusal`: plain-language reason when conditions fail.
- `hidden_facts`: list of `$<fact_role>` references.
- `default_outcomes[].chance`: floats summing to `1.0` (tolerance `1e-6`).
- `resolutions`: evaluated in listed order; first matching resolution fires and
  resolves the situation. Every resolution must be reachable via `actions`
  starting from `content/opening.json`.
- `ways_in`: at least 3 independent entries with distinct `where_or_who` bindings.

---

## 3. Conditions (`if`, `willing_when`)

A condition list is an implicit logical AND; `[]` is always true. Every condition
object has a `"type"` field:

| `type` | Fields | Meaning |
|---|---|---|
| `always` | — | Always evaluates to `true`. |
| `not` | `cond` | Logical negation of `cond`. |
| `any` | `conds` | True if at least one condition in `conds` is true. |
| `fact_visible` | `fact`, `hidden` | True if `fact`'s current `hidden` flag equals boolean `hidden`. |
| `person_knows` | `person`, `fact` | True if `person` holds any knowledge claim for `fact`. |
| `asked_about` | `topic` | During `talk`, true if player's `--topic` matches `topic` (case-insensitive substring or tag). Outside `talk`, false. |
| `trust_at_least` | `person`, `other`, `min` | True if `person`'s trust score toward `other` is `>= min` (`-100..100`, default `0`). |
| `contract_status` | `contract`, `status` | True if `contract`'s status equals `status` (`offered`, `signed`, `active`, `fulfilled`, `breached`, `cancelled`). |
| `value_compare` | `subject`, `key`, `op`, `value` | Compares tracked attribute `subject.key` using `op` (`==`, `!=`, `<`, `<=`, `>`, `>=`). |
| `ship_status` | `ship`, `status` | True if ship status equals `status` (`berthed`, `departed`, `in_transit`, `arrived`, `grounded`, `lost`). |

---

## 4. Effects (`effects`)

Effects execute sequentially in list order:

| `type` | Fields | Meaning |
|---|---|---|
| `money_transfer` | `from`, `to`, `amount`, `memo`, optional `allow_debt` | Double-entry ledger transfer of `amount` scrip from `from` to `to`. Use `hold:<contract_id>` to hold unsigned-contract funds, release to payee on sign, or refund on cancel. Refuses if balance insufficient unless `allow_debt: true` (escrow accounts never go negative; overdraft applies only to named outside parties). |
| `contract_set` | `contract`, `status`, optional `parties`, optional `amount`, optional `terms` | Creates or updates a contract (`offered`, `signed`, `active`, `breached`, `cancelled`). `fulfilled` is derived by the engine from posted payments on the contract's obligation(s) and must not be set directly by content outcomes. Omitted optional keys default only on insert and preserve existing values on update. |
| `person_job` | `person`, `title`, `place`, `pay` | Updates `person`'s job (`title: null`, `place: null`, `pay: 0` sets unemployed). |
| `person_move` | `person`, `to`, optional `activity` | Moves `person` to place `to` with optional activity label. |
| `person_joins_crew` | `person`, `ship` | Adds `person` to `ship`'s crew roster. |
| `person_dies` | `who`, `cause` | Fixes the time of death for `who`, ends jobs and unsigned offers, settles debts from the estate, and transfers the remainder to the named heir (immediately if registered, after 10 days if only declared) or to `public-auction`. Requires player confirmation via `attempt` when `who` is `$player`. |
| `learn_fact` | `who`, `fact`, `source`, optional `belief`, optional `keep_source_private` | Records an immutable knowledge claim for `who` learned from `source` (`belief` defaults to the fact's current `truth`, `keep_source_private` defaults to `false`). Does not make the fact public. |
| `set_fact` | `fact`, optional `truth`, optional `hidden` | Sets `fact`'s `truth` and/or `hidden` flag in world truth. `hidden: false` means genuine public knowledge and must only be used for real publicity. |
| `set_value` | `subject`, `key`, `value` | Sets a tracked numeric, string, or boolean attribute on `subject`. |
| `add_value` | `subject`, `key`, `delta` | Adds numeric `delta` to `subject.key` (initialized to `0` if unset). |
| `ship_status` | `ship`, `status`, optional `note` | Transitions ship status (`berthed`, `departed`, `in_transit`, `arrived`, `grounded`, `lost`) and logs it. |
| `emit_trace` | `where`, `fact`, `text`, `visibility` | Places a discoverable trace at a place or with a person (`visibility`: `public` or `private`). |
| `schedule` | `after`, `effects`, optional `if` | Enqueues follow-on `effects` on the simulation time queue to fire `after` the given duration (e.g., 108% loan repayment when a ship returns, or loss write-off). Optional `if` conditions are evaluated at fire time. |
| `resolve_situation` | `situation`, `outcome`, `summary` | Marks `situation` resolved with outcome `outcome`, preventing further resolutions or default outcomes. |
| `adjust_trust` | `person`, `other`, `delta`, optional `note` | Adjusts `person`'s trust toward `other` by `delta`, clamped to `[-100, 100]`. |

---

## 5. Content Changes Requested by Obligations & Voyages (Part B)

The engine derives `fulfilled` from posted payments and settles ship-return
obligations through a single voyage path (`methuselah/obligations.py`). The
content worker should align the following JSON files with that contract:

- **`content/ships/patient-margin.json`**: Align seeded contract IDs with
  `content/situations/leaking-cargo-seal.json`'s `id_template`s so each ship
  obligation has one canonical ID (`contract-patient-margin-crew-tab` instead
  of `contract-pm-tab-wanjiru`, and `contract-patient-margin-silence-clause`
  instead of `contract-pm-dov-silence`). Until updated, the engine deduplicates
  and retires superseded aliases at runtime.
- **No direct `status: "fulfilled"` in outcomes**: Situation resolutions and
  default outcomes must activate contracts (`status: "active"`) and let posted
  payments (`money_transfer` or voyage arrival settlement) derive `fulfilled`.
  Direct `fulfilled` transitions have been updated in
  `content/situations/leaking-cargo-seal.json`,
  `content/situations/drifting-claim-sale.json`, and
  `content/situations/altered-death-record.json`.
- **Voyage departure before arrival**: Any situation outcome or scheduled
  consequence that brings a ship in as `arrived` must first schedule or ensure
  its `departed` transition (income arrives only from a voyage that departed
  and returned).
- **Single-slot berths**: Open berths in `content/ships/*.json` are shared
  single slots across `job take` and situation `person_joins_crew` actions; do
  not duplicate berth wage payouts in scheduled resolution effects.

---

## 6. Resident Life Threads (`requests[]` in `content/people/*.json`)

Multi-step resident life threads extend `requests[]` on person JSON files
(`methuselah/details_and_requests.py`, validated by `tools/validate_content.py`):

- **Gating fields**:
  - `thread`: short thread slug; `step`: 1-based step index.
  - `min_day`: earliest campaign day (`>= 0`; at most 2 root threads start on days 0–1; 12 authored root threads spread over the first 6 months).
  - `start_triggers`: optional `{min_day, any?: [...], all?: [...]}` allowing earlier activation based on who the player has met (`met_any`, `trust_any`) or what has happened (`situation_resolved`, `ship_status`, `ship_arrived_any`, `shift_completed_any`, `thread_flag`).
  - `trust_min`: minimum trust from the resident toward the player.
  - `requires_request`: list of `{id, status ("done"|"refused"|"failed"|"closed"|"drifted"), after_days}` (all must hold).
  - `requires_any_request`: list of `{id, status, after_days}` (at least one must hold).
  - `requires_answer`: `{request_id, matches?: [substrings], not_matches?: [substrings]}` matching the player's recorded `request answer` text.
  - `requires_facts`: list of fact IDs the player must know.
  - `requires_events`: list of event types or `flag:<name>` thread flags that must have occurred.
  - `requires_present`: list of resident IDs who must be in the same place right now.
  - `blocks_request`: list of request IDs that, if `done`, block this step.
  - `closes_requests`: list of request IDs closed (`status: "closed"`) when this step finishes.
  - `spoken`: boolean (default `true`). When `false`, the resident never pitches it aloud; instead `scene_cue` is surfaced in `look`/`scene` while conditions hold.
  - `drift_after_days`: days after campaign start (or prerequisite completion) before an untouched step resolves silently via `thread_drift` (`outcomes.drift` + `drift_effects`).
- **Outcome effect lists** (`done_effects`, `refused_effects`, `failed_effects`, `drift_effects`):
  - `place_notice`: `{place, key, text}` — visible in `look`/`scene` at `place`.
  - `grant_object`: `{id, name, note}` — zero-value story object in player inventory.
  - `introduction`: `{person, note}` — introduces another resident (`met_people`).
  - `adjust_trust`: `{person, other ("$player" or resident id), delta, note}`.
  - `reference`: `{issuer, skill, note}` — issues a real `reference_granted` skill reference.
  - `bystander_remark`: `{person, text, topics?}` — spoken once when the player next talks to `person` (plain speech, never leaking unmet living full names).
  - `set_flag`: `{key, value}` — sets a thread flag in `thread_flags`.
  - `close_request`: `{request_id, reason}` — closes another request cleanly.
- **Fair-favour money cap**: `reward.money <= 12`, net `reward.money - cost.money <= 8`, always moved via double-entry ledger transfer from real accounts.

---

## 7. Standing Resident Lives & Structured Life Turns (Eighteenth Additions)

Long-horizon station life is driven by standing facts per resident (`life.standing` and `life.themes` in `content/people/*.json`) and structured turn definitions (`content/life_turns/turns.json`, run by `methuselah/lives.py`):

- **Standing facts** (`resident_life_state`, seeded by `life_state_seeded` and updated only by `life_state_updated` events):
  - `household` (`status`, `living_with`, `dependents[]`), `work` (`trade`, `workplace`, `security`, `strain`, `detail`), `money` (`posture`, `obligation`, `debt_pressure`), `health` (`state`, `longevity_stance`, `age_bracket`, `detail`), `home` (`place`, `tenure`, `comfort`, `detail`), `ties[]` (`{person, kind, warmth, tension, note}`), `hopes[]`, `fears[]`, `themes[]`, and `anchor`.
- **Structured turns** (`content/life_turns/turns.json`, >= 30 kinds, >= 70% asking nothing of the player):
  - `id`, `domain`, `themes_any`, `conditions`, optional `partner_rule` (binding a second living resident so two lives meet), `causal_from`, `duration_days`, `stranger_visible`, `ask_player_mode` (`"none"` or `"choice"` with `player_choices`), `fact_model` (structured feelings and closeness stances, never fill-in-the-blank prose), and `consequences` (standing-fact mutations, `other_state_patch`, and `next_candidates`).
- **Projection & secrecy**:
  - `scene` (`life_now`) and `talk` (`life_turn`) expose only what the active player can see, hear, or be told at their present closeness (`stranger`, `acquaintance`, `friend`), recorded per player in `life_turn_shared`. Any turn tied to an unlearned `sealed_secret_fact_id` does not exist for the storyteller until the player knows that fact, and all person references pass through `visibility.py`.



