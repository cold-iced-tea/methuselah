# Eighth Review of the Methuselah Solo Engine (2026-12-24)

**Reviewed commit:** `e792ee3` (merged local `main`, covering living costs and employer income, one body doing one thing, engine-marked consent, unified trust limits, Seventeenth additions — public records, boards, appointments, named strangers, Eighteenth additions — standing resident lives, and Nineteenth additions — water market and salvage).  
**Nothing was fixed** (zero changes to `methuselah/`, `content/`, or `tools/`).

---

## Re-check of Seventh-Review Findings (by alternate routes)

All 11 original seventh-review regression tests pass on `e792ee3`. Trying **different routes** to the same eight faults shows:

| # | Seventh-review fault | Status on `e792ee3` | Alternate-route result |
|---|---|---|---|
| 1 | Loan-to-heir self-transfer | **Closed** | Tested 2-hop heir chain (`Kash -> Emeka -> Amara`), counter tab owed to heir Wanjiru, and third-party unpaid debt alongside loan-to-heir: all pass `check --storyteller` and `rebuild` cleanly. |
| 2 | `tools/play.py` consent bypasses | **Partially closed** | Engine `free_short_undoable` fixed `act` endings and `promise break`/`request fail/refuse`/`apprentice`/`course`, **but** `contract sign` is still allowlisted as a free undoable command (direct bypass on refusal), read-only `board` and `appointment list` are falsely blocked as irreversible, and `appointment go` tells the verifier `0` minutes (Finding 6). |
| 3 | Trust farming | **Not closed** | Return-promise stacking is capped (`DAILY_TRUST_GAIN_CAP = 18`), **but** `appointment go` (and `life choose`) bypass `apply_capped_trust_gain` completely: 12 one-minute appointments mint `+96` trust in 12 minutes for `0` scrip (Finding 4). |
| 4 | One body doing one thing | **Partially closed** | `course drill` and `apprentice train` now refuse during active shifts, **but** `salvage strip`, `salvage launch`, and `appointment go` omit `assert_body_available_for_activity` — letting a player complete a Ceres yard shift while flying 6 hours into deep space, double-dip shifts with stripping/appointments, and lose Ceres bunk nights & rations while floating on a wreck (Finding 3). |
| 5 | `scene`/`recap`/`history` 60x slowdown | **Closed** | Across a 2-year save (`4,848` events, `7.65 MB`), `look` (`93.5 ms`), `scene` (`91.0 ms`), `recap` (`73.6 ms`), `history --limit 50` (`64.1 ms`), and `board` (`60.3 ms`) all stay flat. |
| 6 | Employer solvency / dead credit | **Mostly closed** | Shift employers now receive `employer_revenue` and pause hiring when broke (`0` nonzero `credit:*` accounts across two 2-year simulations), **but** `salvage strip` still pays out of `external:cargo-settlement` and awards trust even when supervisor Petra Solis is dead (Finding 1c). |
| 7 | Sealed leaks / cross-player leak / thread pacing | **Mostly closed for requests; reopened in new systems** | `request do`/`request list` per-player scoping works; however, all 11 root threads still drift in Month 1 if unplayed (though resident lives now carry Years 1–2 with ~150 turns across 28 kinds), and the same sealed-exposure bug reappeared in `records.py` (`show prospectus`) and `life choose` (Finding 2). |
| 8 | Daily living costs | **Closed on Ceres & voyages; gap on salvage runs** | Living costs, counter tab, hunger (`work_multiplier: 0.75`), and shelter now work over 2 years (including resident heirs) and pause cleanly aboard scheduled voyages like *Veridian Loop* — **except** out on a salvage wreck aboard *Second Thought*, where Ceres bunk nights and daily rations keep charging (Finding 3c). |

---

## Findings (worst first)

### 1. Critical. Salvage death transitions corrupt save invariants (`salvage return` pays dead Sanaa Haddad, breaking `check`) and strand active runs

- **Where systems meet:** Salvage (`methuselah/salvage.py`), death transitions (`methuselah/transitions.py`), ledger invariants (`check`).
- **What happens:**
  - **1a (Paying a dead captain breaks `check`):** If Sanaa Haddad dies while the player is out on *The Glass Kettle*, `salvage return` still executes and transfers `sanaa_share` (`275` scrip) into dead `sanaa-haddad`'s account. From that point on, `check --storyteller` permanently fails: `Non-living person sanaa-haddad (dead) still holds balance=275 with no open receivables`.
  - **1b (Player death leaves `salvage_runs` open):** If the player dies mid-salvage-run by any path other than the built-in compartment hazard (e.g. `attempt die`), `person_dies` never closes `salvage_runs`, leaving the dead player with `status = 'active'` forever — and `check` misses it completely.
  - **1c (Dead yard supervisor keeps hiring):** Even after Petra Solis dies, `salvage strip lot-valve-crates` still succeeds at `repair-yard`, paying wages out of `external:cargo-settlement` and awarding trust to dead Petra.
- **Expected:** `person_dies` closes or aborts active salvage runs when the player or captain dies; `salvage return` never deposits scrip into a dead person's account (routing to the estate/heir or settling cleanly); `salvage strip` refuses when Petra Solis is dead.
- **Reproducing tests:** `tests/regression/test_eighth_review_salvage_and_berths.py::test_01a_salvage_return_must_not_pay_dead_captain_or_break_check`, `test_01b_player_death_mid_salvage_must_close_active_salvage_run`, `test_01c_salvage_strip_must_refuse_when_supervisor_petra_is_dead`.

---

### 2. High. Sealed-save secrets leak through `show` on public records (Kestrel-4) and unshared `life choose` probes

- **Where systems meet:** Sealed saves (`--sealed`), public records (`methuselah/records.py`), station boards (`methuselah/boards.py`), and resident lives (`methuselah/lives.py`, `methuselah/engine.py`).
- **What happens:**
  - **2a (Public-record secret leak):** On a `--sealed` save, talking to Farid Mensah at `claims-exchange` about Kestrel-4 teaches **only** `kestrel4-prospectus-vague` (the public sheet that omits the 12-year drift cutoff, bank ore haircut, and seller). Running `show prospectus --to farid-mensah` matches `prospectus_fid in relevant` in `_handle_claim_sale_shown` (`methuselah/records.py:743`) even though the player never learned `drift_fact`. Thirty minutes later, the engine publishes the unlearned secret directly onto the public Claims Exchange board: `"kestrel-4 prospectus amended on wall: 12-year defence-envelope cutoff disclosed; lending banks apply a 35% ore-price discount past year 12. Seller: person-13; asking 2,400 scrip."`
  - **2b (Unshared `life choose` probe):** On a `--sealed` save, `propose_life_choice` (`methuselah/engine.py:5421`) checks `closeness_tier_for_viewer == 'friend'` and co-location, but never checks `life_turn_shared`. A storyteller can probe `life choose turn-0005 <choice>` before the NPC has ever mentioned the turn and receive the hidden turn's summary (`"Step in for Sanaa Haddad: tell them plainly that silence is hardening a fixable bruise into a wall"`).
- **Expected:** Showing Farid his own vague public prospectus never publishes unlearned hidden facts onto the board (only showing `drift_fact` after learning it should disclose the drift cutoff and 35% bank discount); `life choose` refuses any life turn not yet shared with the current player.
- **Reproducing tests:** `tests/regression/test_eighth_review_secrecy_and_consent.py::test_02a_sealed_show_vague_prospectus_must_not_leak_unlearned_kestrel4_secret_on_board`, `test_02b_sealed_life_choose_must_refuse_unshared_life_turn`.

---

### 3. High. "One body doing one thing" is broken across salvage and appointments — a player can finish a Ceres shift while flying into deep space and loses Ceres bunk nights while on a wreck

- **Where systems meet:** Active shifts (`methuselah/time_flow.py`), salvage (`methuselah/salvage.py`), appointments (`methuselah/appointments.py`), passersby (`methuselah/passersby.py`), and lodging/living costs (`methuselah/lodging.py`).
- **What happens:**
  - **3a (Shift + yard strip double-dip):** Taking `yard-gasket-prep` (4h shift at `repair-yard`) and running `salvage strip lot-valve-crates` (3h careful) succeeds simultaneously, paying `+49` scrip AND crediting `180` worked minutes on the shift (`+97` scrip total in 4 hours).
  - **3b (Shift + 6h space burn):** Taking `yard-gasket-prep` at `repair-yard` and immediately launching `salvage launch glass-kettle` (6h burn into space with Sanaa at 13:15) **completes and pays `+48` scrip for the Ceres repair-yard shift while the player is flying to an orbital wreck**.
  - **3c (Out on a wreck still behaves like standing on Ceres):** While `active_salvage_run` is active out at *The Glass Kettle*, `passerby meet` still succeeds (spawning a new station resident on Ceres from deep space), and waiting 4 days out on the wreck deducts **4 Ceres bunk nights (`6 -> 2`) and `60` scrip in Ceres station rations & utilities**, because `salvage launch` never pauses station bunk/living ticks the way ship boarding does.
  - **3d (Shift + `appointment go` double-dip):** Taking `counter-shift` (4h at `wanjiru-counter`) and running `appointment go` for an appointment at `wanjiru-counter` 4 hours later simultaneously finishes and pays the shift (`+38` scrip) AND keeps the appointment (`+8` trust) in the same 4 hours.
- **Expected:** `salvage strip`, `salvage launch`, and `appointment go` enforce `assert_body_available_for_activity`; being out on an active salvage wreck blocks station-only actions (`passerby meet`, etc.) and pauses Ceres bunk/living ticks just like boarding a ship.
- **Reproducing tests:** `tests/regression/test_eighth_review_intersections_and_exploits.py::test_03a_salvage_strip_must_not_double_dip_with_active_paid_shift`, `test_03b_salvage_launch_must_not_complete_ceres_shift_during_space_burn`, `test_03c_out_on_salvage_wreck_must_block_passerby_and_pause_ceres_bunk_and_living`, `test_03d_appointment_go_must_not_run_simultaneously_with_active_paid_shift`.

---

### 4. High. `appointment go` bypasses the daily trust cap and mints `+96` trust in 12 minutes for `0` scrip

- **Where systems meet:** Appointments (`methuselah/appointments.py`), unified trust limits (`methuselah/friendship.py`), and `life choose` (`methuselah/lives.py`).
- **What happens:** `go_to_appointment` (`methuselah/appointments.py:540`) appends `relationship_updated` directly with `trust_delta = +8`, completely bypassing `apply_capped_trust_gain` (`DAILY_TRUST_GAIN_CAP = 18`). (So does `resolve_life_turn_choice` in `methuselah/lives.py:1700`.) Making 12 one-minute appointments with Wanjiru (`"Meet you here in 1m"`) and calling `appointment go` 12 times raises Wanjiru's trust from `3` to `99` in **12 game minutes (`06:51 -> 07:03`) for `0` scrip**, reopening the exact free-max-trust exploit from the seventh review.
- **Expected:** All positive trust gains — including `appointment go` and `life choose` — pass through `apply_capped_trust_gain`, clamping total trust gain per NPC per day to `DAILY_TRUST_GAIN_CAP` (and not rewarding 1-minute back-to-back appointments at the same spot).
- **Reproducing test:** `tests/regression/test_eighth_review_intersections_and_exploits.py::test_04_appointment_go_must_respect_daily_trust_cap`.

---

### 5. High. Zero-risk money and infinite wreck regeneration in salvage

- **Where systems meet:** Salvage economy (`methuselah/salvage.py`), fair danger, and heir transitions.
- **What happens:**
  - **5a (Blind `--mode careful` bypasses every hazard with 0 inspections):** In `execute_work_compartment` (`methuselah/salvage.py:1564`), `triggers_hazard` is `True` **only** when `mode_norm == "fast"`. Running `--mode careful` with **0 inspections** on *The Glass Kettle*'s 4.2-bar pressurized `manifold-bay` (and similarly on *The Quiet Meridian*'s live 240V bus and *The Marigold Seven*'s weeping hydrazine) triggers **zero hazards** (`hazard_triggered=False`) and pays **100% hardware + 100% water + hidden find** (`+449` scrip on Glass Kettle alone; `+876` net across all three wrecks in Week 1). Inspection is completely optional for full safe payout.
  - **5b (Heirs re-strip the exact same wrecks forever):** `completed_wreck_ids(conn, player_id)` filters `salvage_runs` by `player_id` instead of world-wide. After Kash strips *The Glass Kettle* and sells Kemi Osei's tin (`+449` scrip) and dies, heir Amara sees `glass-kettle completed=False` and immediately re-strips the exact same wreck and Kemi Osei's tin for another `+446` scrip.
  - **5c (Free 60-scrip stipend for zero work):** Launching *The Glass Kettle* as `spare_hand`, inspecting nothing, working 0 compartments (`gross_haul_scrip=0`), and immediately calling `salvage return` pays `+60` scrip for zero work and zero risk.
- **Expected:** Working an uninspected hazardous compartment blindly carries real risk (requiring inspection first to unlock the safe disarm procedure); stripped wrecks stay stripped for the whole world (not per `player_id`); returning empty-handed with zero work does not pay a free 60-scrip stipend.
- **Reproducing tests:** `tests/regression/test_eighth_review_salvage_and_berths.py::test_05a_blind_careful_salvage_must_not_bypass_uninspected_hazard`, `test_05b_heir_must_not_restrip_wreck_already_stripped_by_predecessor`, `test_05c_empty_spare_hand_salvage_return_must_not_pay_stipend_for_zero_work`.

---

### 6. High. `tools/play.py` consent gate leaves `contract sign` completely unguarded, falsely blocks read-only `board`/`appointment list`, and hides `appointment go`'s time jump

- **Where systems meet:** Direct-command consent guard in `tools/play.py` (`_FREE_SHORT_UNDOABLE_TOP_COMMANDS`, `_FREE_SHORT_UNDOABLE_SUBCOMMANDS`, `_direct_command_descriptor`, `check_direct_command_allowed`).
- **What happens:**
  - **6a (`contract sign` bypass):** `"sign"` is listed in `_FREE_SHORT_UNDOABLE_SUBCOMMANDS["contract"]` (`tools/play.py:793`), even though `contract sign <id>` is a **direct mutating command** (not a proposal!) that binds loans and charters. `check_direct_command_allowed(["contract", "sign", "contract-0001"], "No, don't sign that!")` returns `(True, "ok")` with no `--agree` and no verifier call.
  - **6b (False blocks on read-only commands):** Purely read-only `board` and `appointment list` were omitted from the allowlists, so `tools/play.py` blocks the storyteller from reading the noticeboard or listing appointments as `irreversible: True` unless the player passes a verbatim `--agree` quote.
  - **6c (Misleading `appointment go` descriptor):** `appointment go` falls into the generic fallback descriptor with `cost: {"money": 0, "minutes": 0}`, hiding multi-hour or multi-day fast-forwards from the consent verifier.
- **Expected:** `contract sign` is removed from `_FREE_SHORT_UNDOABLE_SUBCOMMANDS` and guarded with full contract terms; read-only `board` and `appointment list` are allowlisted; `appointment go` sends its real time jump and destination to the consent verifier.
- **Reproducing tests:** `tests/regression/test_eighth_review_secrecy_and_consent.py::test_06a_tools_play_contract_sign_must_require_consent_on_refusal`, `test_06b_tools_play_readonly_board_and_appointment_list_must_not_be_blocked_as_irreversible`, `test_06c_tools_play_appointment_go_descriptor_must_not_report_zero_minutes`.

---

### 7. High. Advertised no-certificate ship berths (`iron-lantern-general-hand` and `second-thought-rigger`) can never depart and never pay

- **Where systems meet:** Ship schedules (`content/ships/iron-lantern.json`, `content/ships/second-thought.json`), berth jobs (`methuselah/time_flow.py`), and two-year play.
- **What happens:** Chidi Okonkwo explicitly directs newcomers without a Vacuum Safety Certificate to *Iron Lantern* (950 scrip, 6 weeks) and *Second Thought* (600 scrip, 3 weeks). Both ships have `"timetable": null` and declare `departure_conditions.target_departure`, which is stored in `ships.departure_conditions_json` and **never read or scheduled anywhere in `methuselah/`**. Taking `iron-lantern-general-hand` puts the player in an active berth where `job work` refuses (`"voyage wages are paid automatically when the ship returns"`), yet even after 60 days — and across two full years in our 768-day simulation (`0` departures for both ships) — neither ship ever departs or pays while daily living costs drain the player into shelter and hunger.
- **Expected:** Every offered ship berth has a real departure path so signing on leads to an actual voyage and wage settlement.
- **Reproducing test:** `tests/regression/test_eighth_review_salvage_and_berths.py::test_07_advertised_no_cert_berths_iron_lantern_and_second_thought_must_depart`.

---

### 8. Medium. Delayed public-record updates act as ghosts after the responsible resident has died

- **Where systems meet:** Public records (`methuselah/records.py`), boards (`methuselah/boards.py`), and resident deaths (`methuselah/transitions.py`).
- **What happens:** `_fire_cargo_seal_stage` and `_fire_claim_sale_stage` never check whether the named official (`inspector_id`, `fitter_id`, `captain_id`, `broker_id`, `holder_id`) is still alive before posting delayed board updates and traces. Killing Farid Mensah after showing him the Kestrel-4 prospectus causes the Claims Exchange board 6 hours later to show `Public death notice: Farid Mensah` directly beside `kestrel-4 repriced to 1,750 scrip (cut from 2,400) by Farid Mensah`. Likewise, killing Tomas Vermeer and Petra Solis after showing Tomas the dock-air filing still posts traces and boards attributing the Port Office caveat to dead Tomas and a standby yard slot to dead Petra.
- **Expected:** Delayed public-record stages check whether the named official is alive (either reassigning to the office/clerk or noting the office acted after their death, never narrating a dead person acting).
- **Reproducing test:** `tests/regression/test_eighth_review_intersections_and_exploits.py::test_08_public_record_updates_must_not_post_dead_officials_acting`.

---

### 9. Medium. Resident life turns leak across heir takeover and ignore a dead `other_person_id` (and wreck heirs do not connect to resident lives)

- **Where systems meet:** Standing resident lives (`methuselah/lives.py`), heir transitions (`methuselah/transitions.py`), and wreck probate/heir stories (`methuselah/salvage.py`).
- **What happens:**
  - **9a (Heir keeps active NPC life turn while player):** When a resident with an active NPC life turn (e.g. `meera-bhatt`, `turn-0001`) becomes the player through inheritance, `person_becomes_player` does not close her NPC life turn — it stays `status = 'active'` while she is the player and resolves autonomously weeks later (`"gets used to the quieter routine until the ship returns"`).
  - **9b (Dead `other_person_id` ignored):** When `tunde-bhatt` dies while `wanjiru-lindqvist` has active `turn-0002` (`left_behind_after_departure`, `other_person_id = 'tunde-bhatt'`), `on_person_unavailable` only closes turns where `person_id == tunde-bhatt`, leaving Wanjiru's turn running for 40 more days until it resolves `"until the ship returns"` about a dead man.
  - *(Note on wreck heirs and resident lives: Kemi Osei's family on Glass Kettle and Bram Verhoeven's copy/sister on Marigold Seven are completely isolated inside `salvage.py`; resolving them posts no resident life turn, no board news, and no `records.py` docket update.)*
- **Expected:** `person_becomes_player` closes any active NPC life turn on the newly controlled player; `on_person_unavailable` closes or transitions turns whose `other_person_id` has died or gone missing.
- **Reproducing tests:** `tests/regression/test_eighth_review_intersections_and_exploits.py::test_09a_heir_becoming_player_must_close_their_active_npc_life_turn`, `test_09b_death_of_other_person_must_close_or_update_active_life_turn`.

---

## What Held Up Well

- **Two-year varied play (two full 760+ day simulations, 3,357 and 4,848 events, 2 heirs each, backup + rebuild):** `check --storyteller` stayed `ok: True` with `0` failed due events, `0` overdue due events, and `0` nonzero `credit:*` accounts. Standing resident lives stayed fresh across all 24 months (`153` turns across `28` distinct kinds, ~`7–10` active at any time, `life_tick:36` still pending). Scheduled carriers kept sailing (`veridian-loop` 10 voyages, `salt-ledger` 4, `cinnabar-express` 3).
- **Performance:** `look` (`93.5 ms`), `scene` (`91.0 ms`), `recap` (`73.6 ms`), `history --limit 50` (`64.1 ms`), and `board` (`60.3 ms`) stayed fast on a 2-year, `4,848`-event save.
- **Debts, shelter, hunger, and appointments on a real scheduled voyage (*Veridian Loop*):** Boarding broke, gaunt, in shelter, and owing a 48-scrip counter tab paused `living_costs_tick` cleanly for the 11-week voyage, closed the missed mid-voyage appointment cleanly, paid 1,100 scrip on return, and resumed daily living costs (`fed`, `check: ok`).
- **Debt merger across complex heir paths (Finding 1):** 2-hop heir chains, counter-tab-to-heir, and third-party estate payables all settled with `check: ok` and `rebuild: ok`.
- **Paired sealed saves (standard vs recast at Day 30):** All 6 station boards and `salvage status` matched byte-for-byte; `salvage status` and `salvage filing` leaked zero `sealed_truth` details; promoted passersby got distinct `opaque_ref`s (`person-31`, `person-32`); `appointment go` across a ship departure rolled back cleanly.

---

## Verdict

**Would I trust this with a campaign of several months? NO.**

The core long-run engine (debt merger, 2-year performance, employer solvency, living costs on Ceres/scheduled voyages, and standing resident lives) took a huge step forward, **but** the newly added salvage, records, appointments, and consent changes introduced critical and high-severity holes: a dead salvage captain permanently breaks `check` (Finding 1), showing Farid his own public prospectus leaks the Kestrel-4 secret on a sealed save (Finding 2), `salvage launch` lets you finish a Ceres yard shift while flying to an orbital wreck (Finding 3), `appointment go` mints `+96` trust in 12 minutes (Finding 4), blind careful salvage and heir wreck regeneration print zero-risk money (Finding 5), `contract sign` bypasses the consent gate while read-only `board` is blocked (Finding 6), and two advertised no-cert ship berths never depart (Finding 7).

**The one thing most worth changing:** **Wire salvage and appointments into the engine's existing single-transition and single-body gateways** (`transitions.py` for death/departure/living-tick pauses, `assert_body_available_for_activity` for one-body exclusivity, `apply_capped_trust_gain` for trust, and world-wide wreck completion) — almost half of the critical and high findings in this review (Findings 1, 3, 4, and 5b) come from the brand-new salvage and appointment modules bypassing the shared invariants the engine already built for shifts, ships, and trust.
