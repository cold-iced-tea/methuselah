# Sixth Review of the Methuselah Solo Engine (2026-12-23)

**Reviewed commit:** `ddfb189` (merged from `main`, including `ecf5693`, `1951d01`, and `259647b`).  
**Verdict:** **NO.**

State integrity on the default cast has improved dramatically: an unseen **300-seed soak (`seeds 10001..10300`, 22,500 steps, 35% `--recast`, 30% `--sealed`, mid-run `backup`/`rebuild`/continue checks)** finished with **0 invariant faults, 0 crashes, 0 rebuild divergences, and 15/15 authored endings reached**, and two hand-checked 90–100 day campaigns reconciled every scrip across wages, 108% loan repayments, registered/probate inheritance, and public auction.

However, a player still **cannot** rely on this build without leaked secrets, broken `--recast` worlds, a soft-locked flagship questline after taking the opening job, or trivial free-money exploits. Eight distinct faults remain (**0 Critical, 6 High, 2 Medium**), each backed by a failing regression test in `tests/regression/test_sixth_review_*.py`.

---

## Findings (most serious first)

### 1. High. `--recast` retires default facts via `facts_retired` without remapping recast `willing_when_json`, making recast resolutions unreachable

- **Area:** `facts_retired` / recast world playability (Area 4).
- **Evidence at scale:** Across ~105 `--recast` seeds in the 300-seed soak, **all three** player resolutions of `altered-death-record` had **0 hits** (vs 88 hits on default-cast seeds), `drifting-claim-sale::disclosed-before-close` had **0 recast hits**, and `leaking-cargo-seal::repair-loan-source-exposed` had **0 recast hits**.
- **Root cause:** `new --recast` emits `facts_retired` deleting default-cast facts (`mirembe-blackmail-note`, `pm-inspection-pressurized`, `pm-seal-quote-deferred`, `pm-dov-holds-readings`, `pm-seal-leaking-vacuum`, etc.), but recast `knowledge_claims.willing_when_json` retains raw default-cast fact IDs, person IDs, place IDs, and ship IDs. On Seed 11 (`--recast`):
  - Recast `$registrar` (`tomas-vermeer`) gates `altered-death-record-jorgen-maki-altered-fact` on `[{"fact":"mirembe-blackmail-note","person":"$player","type":"person_knows"}]` — a deleted fact nobody holds or can learn.
  - Recast `$captain` (`harun-taleb`) gates `inspection-fact` and `leak-fact` on deleted `pm-inspection-pressurized` and `pm-seal-quote-deferred`; recast `$first_mate` (`mariam-abebe`) gates `leak-fact` on deleted `pm-dov-holds-readings`.
  - Recast `$creditor` (`chidi-okonkwo`) checks `trust_at_least("wanjiru-lindqvist", 20)` and `ship_status("patient-margin") == "berthed"` even though his recast ship is `iron-lantern`; recast `$heir` (`kofi-venkataraman`) checks `trust_at_least("naomi-keller", 25)` and `subject: "civic-registry"` instead of recast `$registry` (`tram-gate-occator`).
- **Exact commands (Seed 11 `--recast`):**
  ```bash
  python3 -B -m methuselah --save game.db --json new --force --seed 11 --player Kash --clock test --content content --recast
  python3 -B -m methuselah --save game.db --json wait 2h --through
  python3 -B -m methuselah --save game.db --json move docks-concourse
  python3 -B -m methuselah --save game.db --json move port-office
  python3 -B -m methuselah --save game.db --json talk tomas-vermeer --topic "note timestamp altered ledger inquiry"
  ```
- **Expected:** Recast `willing_when_json` remaps `$role` references to the recast fact, person, place, and ship IDs so recast registrar/captain/mate disclosures and resolutions (`voluntary-disclosure-and-settlement`, `record-exposed-audit-frozen`) are reachable.
- **Actual:** `tomas-vermeer` returns `outcome="no_answer", shared=[]` even at trust `+40` across every keyword (`note`, `timestamp`, `unsigned`, `altered`, `ledger`, `discrepancy`, `inquiry`); `mirembe-blackmail-note` does not exist in `facts`, permanently deadlocking disclosure of `altered_fact`.
- **Regression test:** `tests/regression/test_sixth_review_recast_and_story.py::test_01_recast_willing_when_must_not_reference_retired_facts_or_uncast_roles`.

---

### 2. High. Custom contracts allow unbounded usury + unilateral NPC signing (free money), negative interest (lost principal), and overdue loans that never fire

- **Area:** Free-money exploits and legal-but-wrong contract outcomes (Areas 1 & 2).
- **Root cause:**
  1. `contract offer` accepts arbitrary interest rates (`--interest 200000` -> `repayment_rate = 2001.0`, and negative `--interest -200` -> `repayment_rate = -1.0` creating **zero** loan obligation while still transferring Kash's 100 scrip out).
  2. `contract sign <id> --by <npc>` lets the player unilaterally sign any offered contract on behalf of any present NPC with zero consent or reasonableness check.
  3. Custom loans with `--due 1h` record `due_kind='manual'` and `due_at='2260-08-14T07:50:00Z'` with **no due event**, so they remain permanently `status='open'` past their due date while `check --storyteller` reports `ok: true`.
  4. Combining (1) and (2) with `attempt die` against the debtor transfers the NPC's entire estate (`1,700` scrip) to Kash as "estate debt settlement" for a `1`-scrip loan (`212 -> 1,912` scrip, `check: ok`).
- **Exact commands:**
  ```bash
  python3 -B -m methuselah --save game.db --json new --force --seed 1 --player Kash --clock test --content content
  python3 -B -m methuselah --save game.db --json talk wanjiru-lindqvist --topic hello
  python3 -B -m methuselah --save game.db --json contract offer --with wanjiru-lindqvist --title usury --amount 1 --interest 200000 --due 1h
  python3 -B -m methuselah --save game.db --json confirm prop-0001 --by-player Yes
  python3 -B -m methuselah --save game.db --json contract sign contract-0001 --by wanjiru-lindqvist
  python3 -B -m methuselah --save game.db --json wait 2h --through
  python3 -B -m methuselah --save game.db --json check --storyteller
  python3 -B -m methuselah --save game.db --json attempt --text accident --acts '[{"act":"die","who":"wanjiru-lindqvist","hazard":"fight"}]'
  python3 -B -m methuselah --save game.db --json confirm prop-0002 --by-player Yes
  python3 -B -m methuselah --save game.db --json status
  ```
  Negative-interest variant:
  ```bash
  python3 -B -m methuselah --save neg.db --json new --force --seed 1 --player Kash --clock test --content content
  python3 -B -m methuselah --save neg.db --json talk wanjiru-lindqvist --topic hello
  python3 -B -m methuselah --save neg.db --json contract offer --with wanjiru-lindqvist --title neg --amount 100 --interest -200
  python3 -B -m methuselah --save neg.db --json confirm prop-0001 --by-player Yes
  python3 -B -m methuselah --save neg.db --json contract sign contract-0001 --by wanjiru-lindqvist
  ```
- **Expected:** Negative interest and absurd usury are refused; NPCs do not unilaterally sign exploitative terms via `--by`; a signed custom loan with `--due 1h` schedules a due/default event and is processed at `07:50`.
- **Actual:** Wanjiru signs a 200,000% loan for 1 scrip; after `wait 2h`, `obl:loan:contract-0001:kash` remains `open` past `07:50` with `check: ok`; killing Wanjiru pays Kash `1,701` scrip from her estate (`balance: 1912`, `check: ok`). Negative interest (`-200%`) succeeds and transfers 100 scrip to Wanjiru with zero repayment obligation.
- **Regression tests:** `tests/regression/test_sixth_review_exploits.py::test_02a_contract_offer_must_reject_absurd_usury_and_negative_interest` and `test_02b_custom_loan_due_date_must_not_sit_open_past_deadline`.

---

### 3. High. Two sealed-save identity/existence/role oracles: `[[person:<id>]]` token injection in player text, and remote `heir name` on absent strangers

- **Area:** `refs.py` + `visibility.py` (`project_output_for_viewer`) and sealed-save audit (Areas 4 & 5).
- **Root cause:**
  - **3a (`[[person:<id>]]` injection):** In `methuselah/visibility.py:2897` (in the hand-merged `project_output_for_viewer`), `_is_player_authored_field()` calls `resolve_person_tokens_in_text()` directly on echoed player text (`talk.topic`, `record.text`, `promise.text`, `pay.description`). Any player typing `[[person:<guessed-id>]]` gets back `"person-N"` for every real living resident (mapping hidden IDs directly to live opaque refs!), their real full name if met or dead, and `"<guessed id>"` if nonexistent.
  - **3b (Remote `heir name` oracle):** Unlike `pay` (which refuses absent unmet residents with `"Unknown recipient"`), `heir name <id>` resolves any resident station-wide on a `--sealed` save even before meeting anyone, returning their opaque ref (`person-30`) on proposal and printing their authored refusal line (`"Conflict-of-interest rules forbid a Council member..."`) on confirmation.
- **Exact commands (3a — Seed 6049 `--sealed`):**
  ```bash
  python3 -B -m methuselah --save game.db --json new --force --seed 6049 --player Kash --clock test --content content --sealed
  python3 -B -m methuselah --save game.db --json talk person-10 --topic "check [[person:mirembe-castellanos]] vs [[person:does-not-exist]]"
  ```
- **Exact commands (3b — Seed 1 `--sealed`):**
  ```bash
  python3 -B -m methuselah --save game.db --json new --force --seed 1 --player Kash --clock test --content content --sealed
  python3 -B -m methuselah --save game.db --json heir name kofi-venkataraman
  python3 -B -m methuselah --save game.db --json confirm prop-0001 --by-player Yes
  ```
- **Expected:** Player-authored strings never expand injected `[[person:...]]` tokens; remote `heir name` on an absent unmet resident refuses with the same generic `"Unknown person"` as a nonexistent ID.
- **Actual:** (3a) `talk` echoes `"topic": "check person-25 vs does not exist"`, exposing both existence and the exact opaque ref of `mirembe-castellanos`. (3b) `heir name kofi-venkataraman` returns `"Name person-30 as heir"` (vs `"Unknown person"` for `fake-person`) and `confirm` prints `"Absolutely not. Conflict-of-interest rules forbid a Council member accepting an unvetted resident's estate."`
- **Regression tests:** `tests/regression/test_sixth_review_sealed_and_history.py::test_03a_player_authored_text_must_not_expand_injected_person_ref_tokens` and `test_03b_sealed_remote_heir_name_must_not_resolve_absent_unmet_resident_or_leak_role`.

---

### 4. High. Taking Wanjiru's opening shift or parcel permanently breaks `offer-repair-loan` with a misleading `"Insufficient funds"`

- **Area:** Legal-but-wrong campaign outcome discovered by hand in Campaign 1 (Area 1).
- **Root cause:** Wanjiru starts with exactly `1,700` scrip — zero buffer above her `1,700`-scrip share of `offer-repair-loan`. Taking even one of the two opening jobs Wanjiru herself offers in `opening.json` (`counter-shift` for 38 scrip or `clinic-parcel` for 15 scrip) reduces her balance to `1,662` or `1,685`. Later, when the player has `250+` scrip (>= their 200-scrip share), `act offer-repair-loan` proposes the action (`cost: {"money": 200}`), and `confirm` fails with `"Insufficient funds"` because Wanjiru's transfer lacks `allow_debt` / working capital. Both repair-loan endings (`repair-loan-source-protected`, `repair-loan-source-exposed`) are soft-locked unless the player manually pays Wanjiru back.
- **Exact commands (Seed 101):**
  ```bash
  python3 -B -m methuselah --save game.db --json new --force --seed 101 --player Kash --clock test --content content
  python3 -B -m methuselah --save game.db --json job take counter-shift
  python3 -B -m methuselah --save game.db --json confirm prop-0001 --by-player Yes
  python3 -B -m methuselah --save game.db --json wait 4h --through
  python3 -B -m methuselah --save game.db --json talk wanjiru-lindqvist --topic dov
  python3 -B -m methuselah --save game.db --json move berth-14
  python3 -B -m methuselah --save game.db --json wait 190m --through
  python3 -B -m methuselah --save game.db --json act inspect-hull-patient-margin
  python3 -B -m methuselah --save game.db --json confirm prop-0002 --by-player Yes
  python3 -B -m methuselah --save game.db --json move wanjiru-counter
  python3 -B -m methuselah --save game.db --json move old-company-decks-3
  python3 -B -m methuselah --save game.db --json talk dov-amadi --topic "door seal leak"
  python3 -B -m methuselah --save game.db --json move wanjiru-counter
  python3 -B -m methuselah --save game.db --json move docks-concourse
  python3 -B -m methuselah --save game.db --json move repair-yard
  python3 -B -m methuselah --save game.db --json talk petra-solis --topic "quote repair seal"
  python3 -B -m methuselah --save game.db --json move docks-concourse
  python3 -B -m methuselah --save game.db --json move wanjiru-counter
  python3 -B -m methuselah --save game.db --json act offer-repair-loan
  python3 -B -m methuselah --save game.db --json confirm prop-0003 --by-player Yes
  ```
- **Expected:** Working the opening shift Wanjiru offers never breaks her co-lending commitment; confirming `offer-repair-loan` succeeds while Kash holds `250 >= 200` scrip.
- **Actual:** `confirm prop-0003` fails with `exit 2`: `{"ok": false, "reason": "Insufficient funds"}` (Kash has 250 scrip; Wanjiru has 1,662).
- **Regression test:** `tests/regression/test_sixth_review_recast_and_story.py::test_04_working_wanjirus_opening_shift_must_not_block_offer_repair_loan`.

---

### 5. High. `attempt repair` leaks the hidden cargo-seal defect on `--sealed` saves and zeroes `seal_leak_kpa_hr` for `0` scrip and `0` minutes

- **Area:** Sealed-save secret leak and free-repair exploit (Areas 2 & 5).
- **Root cause:** `attempt repair` (and `attempt damage`) in `methuselah/improvise.py` allow direct modification of any ship attribute (`patient-margin.seal_leak_kpa_hr`) at `cost: {"money": 0, "minutes": 0}` without checking whether the viewer has discovered the underlying hidden defect or paying the 1,900-scrip / 2-day repair cost.
- **Exact commands (Seed 1 `--sealed`):**
  ```bash
  python3 -B -m methuselah --save game.db --json new --force --seed 1 --player Kash --clock test --content content --sealed
  python3 -B -m methuselah --save game.db --json move berth-14
  python3 -B -m methuselah --save game.db --json attempt --text "tighten seal" --acts '[{"act":"repair","target":"patient-margin","key":"seal_leak_kpa_hr","amount":0.05}]'
  python3 -B -m methuselah --save game.db --json confirm prop-0001 --by-player Yes
  ```
- **Expected:** Before the player discovers a hidden defect, `attempt repair` on `seal_leak_kpa_hr` is refused without revealing its hidden numeric value; repairing a 1,900-scrip / 2-day pressure seal cannot succeed for 0 scrip and 0 minutes.
- **Actual:** Confirmation succeeds at `06:58` (0 minutes, 0 scrip) and returns `{"act": "repair", "target": "Patient Margin", "key": "seal_leak_kpa_hr", "value": 0.15}` — revealing the hidden `0.2 kPa/hr` leak. Passing `amount: 0.2` zeroes `seal_leak_kpa_hr` to `0.0` for free; `attempt damage` with `amount: 5.0` raises it to `5.2` for free.
- **Regression test:** `tests/regression/test_sixth_review_exploits.py::test_05_attempt_repair_must_not_leak_or_free_fix_hidden_cargo_seal`.

---

### 6. High. `--recast` worlds break down when read as a story: uncast default NPCs speak contradictory default-cast dialogue with dangling `reveals`, and places are cast absurdly

- **Area:** Recast story coherence (Area 4).
- **Root cause:** `facts_retired` deletes replaced default-cast facts from SQLite, but:
  1. `content/people/*.json` `topics` remain hardcoded to the default cast (dozens of topic entries retain `reveals` pointing to deleted facts like `pm-crew-tab-unpaid`, `pm-seal-quote-deferred`, `kestrel4-prospectus-vague`, `dock-sale-proposal`).
  2. `content/opening.json` is never adapted to recast bindings (still pitches Berth 14 / 1,400 scrip while Tunde goes still even when `iron-lantern` at North Berths is the recast ship).
  3. Recast place roles (`$clinic`, `$registry`, `$heir_desk`) have empty `requires: {}`, allowing bunk decks (`old-company-decks-3` on Seed 7) to be cast as a cloning clinic (`"logged the intake at Old Company Decks, Deck 3 on the day Emeka Sorensen woke in a fresh body"`) and `tram-gate-occator` / `claims-exchange` (Seed 11) as the Civic Registry and clinic.
- **Exact commands (Seed 11 `--recast`, where `leaking-cargo-seal` is recast to `iron-lantern` + `chidi-okonkwo` + `sanaa-haddad`, and `altered-death-record` `$heir` is `kofi-venkataraman`):**
  ```bash
  python3 -B -m methuselah --save game.db --json new --force --seed 11 --player Kash --clock test --content content --recast
  python3 -B -m methuselah --save game.db --json talk wanjiru-lindqvist --topic tab
  python3 -B -m methuselah --save game.db --json talk wanjiru-lindqvist --topic "iron lantern"
  ```
- **Expected:** Uncast Wanjiru does not claim a nonexistent 640-scrip Berth 14 tab with empty `shared=[]`; recast dialogue and place bindings stay coherent with the world's active cast.
- **Actual:** Uncast Wanjiru says `"She's tied up at Berth 14, leaves Friday if she fills her last spot. I carry their crew tab on my slate—640 unpaid..."` with `shared: []` (because `pm-crew-tab-unpaid` was retired) and has `no_answer` for `iron lantern`. On the same seed, Leocadia complains `"Naomi won't see me... braiding her hair"` when her recast `$heir` is `kofi-venkataraman`, and Dov quotes `"Petra at the yard priced a new seal at 1,900"` when `$fitter` is `sanaa-haddad`.
- **Regression test:** `tests/regression/test_sixth_review_recast_and_story.py::test_06_recast_dialogue_must_not_speak_contradictory_default_cast_plot`.

---

### 7. Medium. Repeated `attempt change_trust +10` farms arbitrary trust (`0 -> +60`) in `0` game minutes for `0` scrip

- **Area:** Free-time / trust-gate bypass exploit (Area 2).
- **Root cause:** `improvise.py` caps `change_trust` at `+/-10` per single `attempt`, but imposes `0` minutes of elapsed time, `0` cost, and no per-NPC cooldown or diminishing return across consecutive `attempt` calls.
- **Exact commands (Seed 1):**
  ```bash
  python3 -B -m methuselah --save game.db --json new --force --seed 1 --player Kash --clock test --content content
  # Repeat 6 times (prop-0001 .. prop-0006):
  python3 -B -m methuselah --save game.db --json attempt --text flatter --acts '[{"act":"change_trust","who":"wanjiru-lindqvist","delta":10}]'
  python3 -B -m methuselah --save game.db --json confirm prop-0001 --by-player Yes
  ```
- **Expected:** Building deep trust (`+30` to `+60`, sufficient to unlock every trust-gated secret in the game) requires time, actions, or a cooldown rather than zero elapsed game minutes.
- **Actual:** Six consecutive `attempt change_trust +10` calls raise Wanjiru's trust from `0` to `+60` while the clock remains frozen at `2260-08-14T06:50:00Z` (`0` minutes elapsed).
- **Regression test:** `tests/regression/test_sixth_review_exploits.py::test_07_repeated_change_trust_must_not_farm_plus_60_trust_in_zero_minutes`.

---

### 8. Medium. Post-death `history` and `ledger` on sealed saves misattribute predecessor events, mask dead `kash` as `person-N`, and surface unvisited-room NPC traces

- **Area:** Full-campaign sealed output read by eye (Area 5).
- **Root cause:** Observed directly when reading a 97-day sealed campaign (Seed 303, Kash names `person-29` = Amara Ndiaye, waits 40d, dies, Amara inherits after 10d probate):
  1. `ledger` and `history` mask dead `kash` as `"person-3"` in the `estate_hold` transfer line (`"244 scrip moved from person-3 to hold:estate kash (Estate of Kash held 10 days pending probate for declared heir Amara Ndiaye)"`) because `person_ref_for_viewer` checks only `met_ids`, ignoring `status != 'alive'`, right beside Kash's public name.
  2. `history` renders Kash's earlier `heir_named` event (`actor: "kash"`) as `"You named amara ndiaye as your heir (declared as intent)."` after Amara becomes the player — telling Amara she named herself.
  3. `history` includes `trace_added` events from rooms the viewer never visited (`place_id: "civic-registry"`, `"You noticed: The registry clerk pulled the twelve-year-old archived death-record ledger after hours at Civic Registry..."`) whenever the viewer holds the linked fact (`mirembe-blackmail-note`), leaking private after-hours NPC actions behind closed doors.
- **Exact commands (Seed 303 `--sealed`):**
  ```bash
  python3 -B -m methuselah --save game.db --json new --force --seed 303 --player Kash --clock test --content content --sealed
  python3 -B -m methuselah --save game.db --json heir name person-29
  python3 -B -m methuselah --save game.db --json confirm prop-0001 --by-player Yes
  python3 -B -m methuselah --save game.db --json wait 40d --through
  python3 -B -m methuselah --save game.db --json attempt --text "dock accident" --acts '[{"act":"die","hazard":"vacuum"}]'
  python3 -B -m methuselah --save game.db --json confirm prop-0002 --by-player Yes
  python3 -B -m methuselah --save game.db --json wait 12d --through
  python3 -B -m methuselah --save game.db --json ledger
  python3 -B -m methuselah --save game.db history --limit 50
  ```
- **Expected:** Dead predecessor Kash is named consistently (`Kash`, not `person-3`); `history` attributes `actor: "kash"` to Kash (not `"You"`); `history` does not claim `"You noticed"` an after-hours trace emitted at unvisited `civic-registry`.
- **Actual:** `ledger` emits `{"account": "person-3", "delta": -212}` alongside `"Estate of Kash..."`; `history` prints `"You named amara ndiaye as your heir"` and `"You noticed: The registry clerk pulled the twelve-year-old archived death-record ledger after hours at Civic Registry..."`.
- **Regression tests:** `tests/regression/test_sixth_review_sealed_and_history.py::test_08a_heir_history_and_ledger_must_not_misattribute_heir_named_or_mask_dead_kash` and `test_08b_sealed_history_must_not_report_unvisited_room_npc_trace_as_noticed`.

---

## Summary of Other Checks Performed

- **300-unseen-seed soak (`seeds 10001..10300` on `ddfb189`):** `22,500` steps in `706.35s` (6 workers, 60% story-following, 35% `--recast`, 30% `--sealed`, 1 mid-run `backup`+`rebuild`+continue comparison per seed): **0 distinct faults**, **0 crashes**, **0 rebuild divergences**, **15/15 authored endings reached** (all 5 `altered-death-record` endings, all 5 `drifting-claim-sale` endings, all 5 `leaking-cargo-seal` endings; recast-only resolution zeros directly reflected Finding 1).
- **Two hand-checked long campaigns (Area 1):**
  - **Campaign 1 (Seed 101, default cast, 87 days):** Verified every scrip by hand (`212 + 32` dock-loading shift `- 200` repair loan `- 36` two bunk nights `+ 216` exact 108% repayment on `2260-10-17T07:58:00Z` = `224`; Wanjiru `1700 - 1700 + 640` galley tab `+ 1836` 108% repayment = `2476`; Dov `80 + 1400` silence pay = `1480`; Petra `1180 + 1900 = 3080`; Kash dies Oct 29 with declared heir Wanjiru -> held 10 days -> exact `224` released Nov 8 -> `2700`, `kash=0`, `hold:estate-kash=0`, `check: ok`). Surfaced Finding 4 when running Wanjiru's opening jobs first.
  - **Campaign 2 (Seed 5, default cast, 100 days):** Veridian Loop berth (`1,100` scrip paid Nov 3 -> `1312`), registered heir Amara inherits immediately (`210 + 1312 = 1522`, no 10-day delay), Amara dies with no heir -> `1,522` + `955` lost *Patient Margin* crew estates (`410 + 290 + 110 + 145`) = exact `2,477` in `public-auction`, fresh `new-arrival-1` starts cleanly with `212` scrip and `6` bunk nights (`check: ok`).
- **Route equivalence (Area 3):** Verified `move` vs `attempt walk` (non-adjacent, closed place, active shift forfeit), `pay` vs `attempt pay` (remote unmet payee, reserved account, self-payment, lodging price/nights), `wait 4h` vs `attempt spend_time 4h` (both pause cleanly at `08:20` notice), `job work` vs `wait 4h --through` (identical `job_worked`, `meal_included: true`, and `38` scrip ledger posting), `tell` vs `attempt tell` (both sealed-safe, no `"Believes false:"`), same-day counter-shift slot limit, delayed confirm past closing hours, and late `clinic-parcel` expiry. All matched cleanly.
- **Conversation outcomes & `project_output_for_viewer` merge (`259647b`, `ddfb189`, Area 4):** `greeting`, `small_talk` (manner only, no `rather_talk_about` / `next_step`), `answered`, `repeated` (per-subject with `next_step`), `no_answer`, `hostile_reaction`, and Mirembe secrecy-shape parity all behaved cleanly. The three earlier sealed-save leaks (`heir name`, `attempt ask`, `tell` `"Believes false:"`) are fixed on `ddfb189`, and the changed assertion in `test_sealed_stored_text_leaks.py` (`ddfb189`) **strengthened** the check (requiring spoken `"Ines Barrow said"` and forbidding `"does not think"`). In `project_output_for_viewer` (`259647b`), expanding `[[person:...]]` on `_is_player_authored_field` created Finding 3a; also note `_strip_believes_false_prefix` runs only `if sealed else val` (non-blocking today since `tell` now formats spoken words directly, though worth applying unconditionally for defense in depth).
- **Tests changed since `be77384` (Area 6):** Inspected all 20 modified test files (`git diff be77384..ddfb189 -- tests/`, `+3,291 / -13` lines across 6 pre-existing files). **Zero tests were weakened**; every small adjustment to existing tests (`test_actions_attempts_and_first_hour.py`, `test_slow_campaign_integrity.py`, `test_slow_campaign_memory.py`, `test_full_engine_secrets_and_authority.py`, `test_casting.py`, `test_seventh_additions.py`, `test_visibility.py`) adapted test setup to newly enforced stricter rules (remote-shift refusal, prior-acquaintance payee, Thirteenth additions lead-pointing, and sealed identity projection).
