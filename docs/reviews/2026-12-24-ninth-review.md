# Ninth Review of the Methuselah Solo Engine (2026-12-24)

**Reviewed commit:** `75b8565` (merged local `main`, joining `methuselah/gateways.py`, Round-5 fixes for references/lessons/boards/recap/salvage, sealed-record fixes, and independent berth departures).  
**No engine, content, or runner code was changed; existing review tests were left untouched.**

---

## Verdict

**Can a person live here for months? NO — getting close (0 Critical, 4 High, 2 Medium).**

There are **zero Critical save-corrupting bugs** on `75b8565`: all 20 eighth-review tests pass, `check` and `rebuild` stay green across all three 90-day campaigns (worker, learner, salvager), and `methuselah/gateways.py` eliminated the worst state-corruption classes. However, **four crisp High faults** remain right on the hand-resolved merge seams and gateway edges (a sealed-save secret leak on `leaking-cargo-seal`, a `board --category ... claim` consent bypass, a one-body bypass across `ship_independent_depart`, and a delayed salvage insurer payout that vanishes on player death), and on the playability side a salvager still strips all three wrecks by Day 3.1.

---

## Findings (worst first)

### 1. High. `methuselah/records.py` leaks the unlearned `dock-air` inspection fact on `--sealed` saves when the player only showed Petra's yard quote

- **Where:** Hand-resolved conflict seam in `methuselah/records.py` (`_handle_cargo_seal_shown` lines `696`, `719`; `_fire_cargo_seal_stage` line `1254`; `contradiction_talk_context` line `1471`).
- **What happens:** On a `--sealed` save, Kash visits `repair-yard` and talks to Petra Solis, learning **only** `pm-seal-quote-deferred` (Petra's 1,900-scrip yard quote) — never learning `pm-inspection-pressurized-dock` (the pre-voyage dock-air check).
  - Running `show "1900 quote" --to captain-oyelaran` immediately replies: `person-9 stiffens at having the yard seal quote put straight to him; he maintains the dock-air sign-off cleared port rules and leaves the posted berth at 1400 scrip.` The merge added `basis_txt` (`the yard seal quote`) to avoid leaking unshown evidence, but left `the dock-air sign-off` hardcoded in the next clause of the same sentence (and likewise in `captain_wage_moved` and `_fire_cargo_seal_stage`).
  - Running `show "1900 quote" --to tunde-bhatt` and talking to Tunde about the Patient Margin berth makes Tunde say: `"I heard you—the Port Office page was dock air before the last voyage, not a vacuum test."`
- **Expected:** Neither Captain Oyelaran nor Tunde Bhatt mentions the Port Office `dock-air` inspection until `inspection_fact` has been shown or posted publicly.
- **Reproducing tests:** `tests/regression/test_ninth_review_seams_and_gateways.py::test_01a_sealed_show_quote_only_to_captain_must_not_leak_unlearned_dock_air_inspection`, `test_01b_sealed_show_quote_only_to_tunde_must_not_leak_unlearned_dock_air_inspection`.

---

### 2. High. `board --category <cat> claim <id>` bypasses the guarded consent gate in `methuselah/cli.py` and `tools/play.py`

- **Where:** Hand-resolved `board claim` seam in `methuselah/cli.py:1563, 1683` and `tools/play.py:787`.
- **What happens:** `command_consent_mark(argv)` checks only `argv[1]` when `not argv[1].startswith("-")`. Putting `--category lost_and_found` before `claim` (`["board", "--category", "lost_and_found", "claim", "found-wool-cuff-warmer"]`) makes `sub = ""`, so `command_consent_mark` falls through to `("board",): "free_short_undoable"`. `tools/play.py:check_direct_command_allowed` returns `(True, "ok")` even on explicit player refusal, while `cli.py:1683` parses `--category` out of `args.place` so `parts[0] == "claim"` and executes `eng.claim_board_item("found-wool-cuff-warmer")` cleanly (`rc=0`).
- **Expected:** `command_consent_mark` inspects the first positional argument after `board` (skipping flags and flag values) so `board --category ... claim <id>` is classified as `guarded_direct` just like `board claim <id>`.
- **Reproducing test:** `tests/regression/test_ninth_review_seams_and_gateways.py::test_02_board_claim_with_leading_category_flag_must_still_require_consent`.

---

### 3. High. One-body gateway bypass across independent ship departures (`assert_body_available_for_activity` omitted `ship_independent_depart`)

- **Where:** `methuselah/skills.py:1965` (invoked by `methuselah/gateways.py:spend_player_hours`) vs independent ship scheduling in `methuselah/transitions.py` (`ship_independent_depart`).
- **What happens:** `assert_body_available_for_activity` queries `WHERE status = 'pending' AND kind IN ('ship_carrier_depart', 'voyage_depart')` and **forgets `'ship_independent_depart'`** (the new event kind used by *Iron Lantern* and *Second Thought*). Taking `iron-lantern-general-hand` (`ship_independent_depart` at `2260-08-19T08:00:00Z`), walking to `repair-yard` at `07:06`, and starting a 3-hour `salvage strip lot-valve-crates` (`07:06 -> 10:06`) succeeds: at `08:00` *Iron Lantern* departs into deep space with Kash aboard (`ship_id='iron-lantern'`), and at `10:06` — **two hours into deep space** — `execute_yard_strip` finishes, logs the Ceres yard strip, and pays Kash `+49` scrip from Petra Solis while Kash is underway aboard *Iron Lantern* (and `check` reports `ok: True`). The same gap applies to `course drill` and `apprentice train` across `ship_independent_depart`.
- **Expected:** `assert_body_available_for_activity` includes `'ship_independent_depart'` (and `execute_yard_strip` re-checks that the player is still on Ceres after `advance_fn`, just as `run_apprenticeship_training` does).
- **Reproducing test:** `tests/regression/test_ninth_review_seams_and_gateways.py::test_03_yard_strip_must_refuse_when_overlapping_independent_ship_departure`.

---

### 4. High. Delayed salvage insurer payout (`salvage_post_return_grant`) vanishes on player death and leaves a dead person with a pending `due_event`

- **Where:** Hand-resolved salvage/gateway merge seam in `methuselah/salvage.py:378, 2342, 2535` and `methuselah/gateways.py` (`OPEN_THING_LIFECYCLES`).
- **What happens:** Completing *The Glass Kettle* with `report-and-return` schedules `salvage_grant:kash:glass-kettle:kemi-osei-tin:report-and-return` (`90` scrip due 72 hours later). If Kash names Amara heir and dies before 72 hours pass:
  1. `on_person_dies_salvage` never handles `salvage_grant:...`, leaving a pending personal `due_event` on dead `kash` (and `check --storyteller` misses it because `verify_open_things` does not inspect `salvage_post_return_grant`).
  2. When the timer fires at 72h, `fire_salvage_post_return_grant` (`salvage.py:2535`) returns early on `if prow["status"] != "alive": return`, **silently destroying the earned 90 scrip** (`0` ledger entries) instead of letting `pay_or_charge` route it to Kash's heir/estate like every other receivable.
- **Expected:** Either `fire_salvage_post_return_grant` calls `pay_or_charge` without dropping dead payees (so the estate/heir receives the earned reimbursement cleanly) or `person_dies` settles/transfers the pending grant to the estate.
- **Reproducing test:** `tests/regression/test_ninth_review_seams_and_gateways.py::test_04_delayed_salvage_insurer_grant_must_not_vanish_on_player_death`.

---

### 5. Medium. Ceres station commands still run while out on a salvage wreck, and `salvage return` narrates dead Naomi Keller / Farid Mensah acting

- **Where:** `methuselah/engine.py` (`propose_job_take`, `propose_heir_name`, `board`) and `methuselah/salvage.py:2375–2400`.
- **What happens:**
  - **5a (Station commands from deep space):** While floating out on *The Glass Kettle* 6 hours off Ceres (`active_salvage_run` active), `job take second-thought-rigger`, `heir name sanaa-haddad`, and `board docks-concourse` all succeed (`rc=0`) because those entrypoints omit `assert_on_station_for_action`.
  - **5b (Dead claims officials on salvage return):** If `naomi-keller` dies before `salvage return` on *The Glass Kettle* (`report-and-return`), `execute_return_from_wreck` still returns `"Naomi Keller logs Kemi Osei's tin, silver watch, and heater pages into the public claims file..."` (and likewise hardcodes `"Naomi Keller"` on line `2399` for *Marigold Seven*'s probate seal and `"Farid Mensah"` in *Quiet Meridian*'s find summary), never calling `resolve_acting_official` for claims clerks.
- **Expected:** `propose_job_take`, `propose_heir_name`, and `board` enforce `assert_on_station_for_action`; salvage find summaries route claims-office actions through `resolve_acting_official`.
- **Reproducing tests:** `tests/regression/test_ninth_review_seams_and_gateways.py::test_05a_out_on_salvage_wreck_must_refuse_ceres_job_take_and_heir_name`, `test_05b_salvage_return_must_not_narrate_dead_naomi_keller_logging_the_filing`.

---

### 6. Medium. `recap` agreed plans keep reminding you to meet dead residents forever, and `post_balanced_ledger` skips estate creditors

- **Where:** `methuselah/recap.py:210` (`extract_agreed_talk_plans`) and `methuselah/gateways.py:340` (`post_balanced_ledger`).
- **What happens:**
  - **6a (Dead/stale agreed plans):** `extract_agreed_talk_plans` scans `person_exchanges` without checking whether `person_id` is still alive or how long ago the exchange happened. Sixty days after Wanjiru Lindqvist died, `recap` still prints: `Agreed plans: Agreed with Wanjiru Lindqvist (Tuesday 14 August, 06:51): "Let's meet Thursday at 18:00 for reading hour together"`.
  - **6b (`post_balanced_ledger` skips estate creditors):** Unlike `pay_or_charge` (which routes dead payees via `settle_estate_receivable` so unpaid estate debts are settled before the heir), `post_balanced_ledger` uses `resolve_receivable_destination`, sending `100` scrip straight to dead Amara's heir (`chidi-okonkwo`) while her `500`-scrip unpaid obligation to `wanjiru-lindqvist` receives `0`.
- **Expected:** `extract_agreed_talk_plans` skips deceased/missing residents and stale past-date plans; `post_balanced_ledger` routes dead-payee credits through `settle_estate_receivable` (or refuses unpaid-creditor bypass).
- **Reproducing tests:** `tests/regression/test_ninth_review_seams_and_gateways.py::test_06a_recap_agreed_plans_must_not_list_dead_person_sixty_days_later`, `test_06b_post_balanced_ledger_to_dead_payee_must_pay_estate_creditors_before_heir`.

---

## Audit of `methuselah/gateways.py` & `tests/unit/test_gateway_invariants.py`

1. **Re-check of all nine eighth-review findings by alternate routes:**
   - **Closed:** F1a/1b/1c (dead salvage captain/player/supervisor), F2b (unshared `life choose`), F4 (`appointment go` daily trust cap + `life choose` via `change_trust`), F5a/5b/5c (blind-careful hazard now bites with reduced loot + suit damage, world-wide wreck stripping, zero stipend on empty runs), F6a/6b/6c (`contract sign` guarded, `board`/`appointment list` read-only, `appointment go` reports real minutes), F7 (both `iron-lantern-general-hand` and `second-thought-rigger` now depart, return, pay full wages, and cancel departure cleanly if quit before launch), F8 (dead Tomas/Petra/Oyelaran/Farid in `records.py` use office desks and cancel personal captain rebuttal), F9a/9b (heir takeover closes NPC life turn; dead `other_person_id` closes partner life turn).
   - **Reopened / remaining by alternate routes:** F1/F4 seam (`salvage_post_return_grant` lost on death, Finding 4), F2a seam (`records.py` quote-only `dock-air` leak, Finding 1), F3 seam (`assert_body_available_for_activity` missing `ship_independent_depart`, Finding 3, and off-station commands on a wreck, Finding 5a), F6 seam (`board --category ... claim` flag bypass, Finding 2), F8 seam (dead Naomi/Farid in `salvage.py`, Finding 5b).
2. **Structural tests in `test_gateway_invariants.py` that pass without proving what they claim:**
   - `test_structural_acting_person_gateway_used_by_official_modules` only checks that `require_acting_person` / `resolve_acting_official` is called **at least once anywhere** in 6 hardcoded modules — it passed even though `salvage.py` still narrates dead Naomi Keller and Farid Mensah, and it does not inspect `boards.py`, `recap.py`, `engine.py`, or `conversation.py`.
   - `test_structural_every_open_thing_table_is_registered_for_death_departure_takeover` only asserts `callable(handler)` (which passes for `_noop_lifecycle`!) and only scans `CREATE TABLE` definitions with a `status` column — it missed `salvage_post_return_grant` (a `due_events` kind) and attribute/exchange-backed open state (`board_claim:*`, agreed plans).
   - `test_structural_no_direct_time_advance_bypass` only checks direct `_advance_to` calls — it cannot catch callers passing `check_body=False` or missing due-event kinds (`ship_independent_depart`) inside `assert_body_available_for_activity`.

---

## Three-Month Playability Test (Worker, Learner, Salvager)

All three 90-day campaigns ran cleanly through `Engine` with `check: ok` and `rebuild: ok`:

1. **Worker (90 days, seed 961):** Ended Day `89.5` solvent and fed (`4,213` scrip, `bunk/fed`, `90` shifts across `7` jobs, `76` distinct shift events across `180` triggers). Earned Petra Solis's `hull-and-seals` reference on **Day 8.1**, unlocking `pressurized-bulkhead-bench` (`70` scrip) on **Day 9.1**, and reached `seasoned` on Day `57.1`. **When it runs out of new things:** within a single workplace/trade without certificates, new job unlocks stop around **Day 9–15**; broadening across workplaces (earning other references + `vacuum-safety-cert`) opens `10+` additional mid/high-tier shifts (`62–145` scrip) and sustains 3+ months cleanly, though by Month 2–3 money (`4,200+` scrip) stops creating survival pressure.
2. **Learner (90 days, seed 962):** Ended Day `89.4` solvent and fed (`334` scrip, `bunk/fed`). Started an apprenticeship with Petra Solis on **Day 2.1**, completed `88` guided 3-hour workplace lessons at Petra's stated bench hours (`07:00-17:00`), earned Petra's reference on **Day 4.1**, and progressed cleanly through `hand` (Day 3.1) -> `competent` (Day 8.1) -> `seasoned` (Day 29.1) -> **`expert` (Day 72.1, level `396.2`)** plus `vacuum-operations` `competent` (Day 45.1). **When it runs out of new things:** does **not** run out within 3 months — with 4 courses (`45–950` scrip) and masters across 10+ skills at real workplace hours, a learner has meaningful milestones well past Day 90 (note: `course enroll` requires walking to each course's specific venue, e.g. `clinic-spinning-ward` for the medical stamp).
3. **Salvager (90 days, seed 953):** Stripped *The Glass Kettle* on **Day 0.8** (`454` scrip), *The Quiet Meridian* on **Day 1.9** (`1,106` scrip), and *The Marigold Seven* on **Day 3.1** (`1,537` scrip). **All three wrecks in the game are permanently gone by Day 3.1** (confirming the tester who stripped all three by turn 28). Signing onto the two one-shot independent berths (`second-thought-rigger`, returning Day `33.1`, `2,102` scrip; `iron-lantern-general-hand`, returning Day `88.1`, `2,623` scrip — both stay `status='completed'` and cannot be taken again) carries the salvager to Day `88.1`, after which `open_wrecks=[]`, `ladder.rung='claim-picker'` has zero wrecks to pick, and the only remaining salvage loop is repeating the same 3 yard-stripping lots forever.
