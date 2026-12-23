# Methuselah Content Vocabulary

Version: 2 (2026-12-23, aligned with post-design-review contract in `docs/work-split.md`)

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
    `ship`, `object`, or `fact`). It is used identically in structured fields
    (`if`, `effects`, `traces`, `ways_in`, `hidden_facts`, `initial_values`,
    `resolutions`, `default_outcomes`) **and in prose strings** (rendered to the
    bound entity's display name or label).
  - `$player` refers to the player character.
  - Situations never hardcode a literal person ID, ship ID, or character name
    in pressures, effects, traces, ways in, outcomes, resolutions, or prose.
    A role's `cast` value is only a preferred binding for the default campaign.
- **System ledger accounts** for `money_transfer`:
  - `"hold:<contract_id>"` — hold account for funds promised to an unsigned
    contract (released to payee on sign, refunded on cancel/decline).
  - `"escrow:<label>"` — escrow holding account.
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

### `content/places/<id>.json`
```json
{
  "id": "wanjiru-counter",
  "name": "Wanjiru's Counter",
  "district": "docks",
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

### `content/people/<id>.json`
```json
{
  "id": "wanjiru-lindqvist",
  "name": "Wanjiru Lindqvist",
  "age": 45,
  "tier": "named",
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
    {"days": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"], "from": "00:00", "to": "05:45", "place": "middle-rings-plaza", "activity": "Sleeping at home"}
  ],
  "knows": [
    {
      "fact": "pm-crew-tab-unpaid",
      "belief": true,
      "source": "document:wanjiru-counter:crew-tab-slate",
      "learned_at": "2260-08-14T08:20",
      "keep_source_private": false,
      "willing_when": [{"type": "asked_about", "topic": "patient-margin"}]
    }
  ]
}
```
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
  - Otherwise, if its `place` differs from the previous entry's `place`, the
    entry's own duration must be `>=` shortest-path minutes between them.
  - Wrap-around from Sunday `24:00` to Monday `00:00` is checked the same way.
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
- `knows[].belief`: boolean (what this person believes; may disagree with the
  fact's `truth`).
- `knows[].learned_at`: ISO timestamp (`<=` campaign epoch for initial claims).
- `knows[].keep_source_private`: boolean; when `true`, the engine must not
  reveal this claim's `source` in player-facing `talk` or `why` output unless
  disclosed properly.
- `knows[].willing_when`: list of condition objects (implicit AND).

### `content/facts/<id>.json`
```json
{
  "id": "pm-seal-leaking-vacuum",
  "statement": "...",
  "truth": true,
  "hidden": true,
  "about": ["patient-margin", "dov-amadi"]
}
```

### `content/ships/<id>.json`
```json
{
  "id": "patient-margin",
  "name": "Patient Margin",
  "kind": "independent",
  "berth": "berth-14",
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
  "summary": "$ship is due out from $berth in three days with a failing seal.",
  "starts_at": "2260-08-14T06:50",
  "roles": [
    {
      "role": "ship",
      "type": "ship",
      "requires": {"kind": "independent"},
      "cast": "patient-margin"
    },
    {
      "role": "captain",
      "type": "person",
      "requires": {"skills": ["piloting"], "traits": ["proud"]},
      "cast": "captain-oyelaran"
    },
    {
      "role": "berth",
      "type": "place",
      "requires": {"district": "docks"},
      "cast": "berth-14"
    },
    {
      "role": "seal_record",
      "type": "object",
      "label": "pressure-reading recording",
      "requires": {},
      "cast": "pressure-reading-recording"
    },
    {
      "role": "leak_fact",
      "type": "fact",
      "requires": {"hidden": true},
      "cast": "pm-seal-leaking-vacuum"
    }
  ],
  "hidden_facts": ["$leak_fact"],
  "initial_values": [
    {"subject": "$ship", "key": "seal_leak_kpa_hr", "value": 0.2}
  ],
  "pressures": [
    {"id": "pressure-id", "after": "370m", "if": [...], "effects": [...]}
  ],
  "resolutions": [
    {"id": "resolution-id", "summary": "...", "if": [...], "effects": [...]}
  ],
  "default_deadline": "63d",
  "default_outcomes": [
    {"id": "outcome-a", "chance": 0.65, "summary": "...", "effects": [...]},
    {"id": "outcome-b", "chance": 0.35, "summary": "...", "effects": [...]}
  ],
  "traces": [
    {"id": "trace-id", "when": "0m", "where_or_who": "$counter", "fact": "$tab_fact", "text": "..."}
  ],
  "ways_in": [
    {"id": "way-id", "label": "...", "where_or_who": "$counter", "fact": "$tab_fact", "description": "..."}
  ]
}
```
- `roles[].type`: one of `"person"`, `"place"`, `"ship"`, `"object"`, `"fact"`.
- `roles[].requires`:
  - for `person`: `skills` (all required), `traits` (all required), `job_place` (place id), `job_null` (bool), `min_age` (int), `max_age` (int), `has_debt` (bool).
  - for `ship`: `kind` (`independent` or `scheduled`), `status` (ship status).
  - for `place`: `district` (string).
  - for `fact`: `hidden` (bool), `truth` (bool).
  - for `object`: optional `label` string on the role (symbolic world item).
- `roles[].cast`: optional preferred binding ID (or string label for `object`).
- `hidden_facts`: list of `$<fact_role>` references.
- `default_outcomes[].chance`: floats summing to `1.0` (tolerance `1e-6`).
- `resolutions`: evaluated in listed order; first matching resolution fires and resolves the situation.
- `ways_in`: at least 3 independent entries with distinct `where_or_who` bindings.

---

## 3. Conditions (`if`, `willing_when`)

A condition list is an implicit logical AND; `[]` is always true. Every condition
object has a `"type"` field:

| `type` | Fields | Meaning |
|---|---|---|
| `always` | — | Always evaluates to `true`. |
| `never` | — | Always evaluates to `false`. |
| `not` | `cond` | Logical negation of `cond`. |
| `any` | `conds` | True if at least one condition in `conds` is true. |
| `fact_is` | `fact`, `truth` | True if `fact`'s current world `truth` equals boolean `truth`. |
| `fact_visible` | `fact`, `hidden` | True if `fact`'s current `hidden` flag equals boolean `hidden`. |
| `person_knows` | `person`, `fact` | True if `person` holds any knowledge claim for `fact`. |
| `asked_about` | `topic` | During `talk`, true if player's `--topic` matches `topic` (case-insensitive substring or tag). Outside `talk`, false. |
| `trust_at_least` | `person`, `other`, `min` | True if `person`'s trust score toward `other` is `>= min` (`-100..100`, default `0`). |
| `money_at_least` | `person`, `amount` | True if `person`'s ledger balance is `>= amount` scrip. |
| `contract_status` | `contract`, `status` | True if `contract`'s status equals `status` (`offered`, `signed`, `active`, `fulfilled`, `breached`, `cancelled`). |
| `value_compare` | `subject`, `key`, `op`, `value` | Compares tracked attribute `subject.key` using `op` (`==`, `!=`, `<`, `<=`, `>`, `>=`). |
| `ship_status` | `ship`, `status` | True if ship status equals `status` (`berthed`, `departed`, `in_transit`, `arrived`, `grounded`, `lost`). |
| `elapsed_at_least` | `duration` | True if elapsed simulation time since `starts_at` is `>= duration`. |
| `person_at` | `person`, `place` | True if `person` is currently at `place`. |

---

## 4. Effects (`effects`)

Effects execute sequentially in list order:

| `type` | Fields | Meaning |
|---|---|---|
| `money_transfer` | `from`, `to`, `amount`, `memo`, optional `allow_debt` | Double-entry ledger transfer of `amount` scrip from `from` to `to`. Use `hold:<contract_id>` to hold unsigned-contract funds, release to payee on sign, or refund on cancel. Refuses if balance insufficient unless `allow_debt: true`. |
| `contract_set` | `contract`, `status`, optional `parties`, optional `amount`, optional `terms` | Creates or updates a contract (`offered`, `signed`, `active`, `fulfilled`, `breached`, `cancelled`). |
| `person_move` | `person`, `to`, optional `note` | Moves `person` to place `to`. |
| `person_job` | `person`, `title`, `place`, `pay` | Updates `person`'s job (`title: null`, `place: null`, `pay: 0` sets unemployed). |
| `learn_fact` | `person`, `fact`, `source`, optional `belief`, optional `keep_source_private` | Appends an immutable knowledge claim to `person` from `source`; `belief` defaults to the fact's current `truth`, `keep_source_private` defaults to `false`. |
| `set_fact` | `fact`, optional `truth`, optional `hidden` | Sets `fact`'s `truth` and/or `hidden` flag in world truth. |
| `set_value` | `subject`, `key`, `value` | Sets a tracked numeric, string, or boolean attribute on `subject`. |
| `add_value` | `subject`, `key`, `delta` | Adds numeric `delta` to `subject.key` (initialized to `0` if unset). |
| `ship_status` | `ship`, `status`, optional `note` | Transitions ship status (`berthed`, `departed`, `in_transit`, `arrived`, `grounded`, `lost`) and logs it. |
| `emit_trace` | `where`, `fact`, `text`, `visibility` | Places a discoverable trace at a place or with a person (`visibility`: `public` or `private`). |
| `resolve_situation` | `situation`, `outcome`, `summary` | Marks `situation` resolved with outcome `outcome`, preventing further resolutions or default outcomes. |
| `adjust_trust` | `person`, `other`, `delta`, optional `note` | Adjusts `person`'s trust toward `other` by `delta`, clamped to `[-100, 100]`. |
