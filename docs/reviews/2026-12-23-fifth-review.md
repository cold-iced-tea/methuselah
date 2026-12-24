# Fifth review of the Methuselah solo engine, 2026-12-23

**No.** A player still cannot run a months-long campaign on `be77384` without lost money, a stuck world, or broken lodging/shift invariants. All ten fourth-review repro commands now pass, no existing test since `0575730` was weakened, and four 100+ day CLI campaigns all rebuilt and continued identically — yet testing variants, the three-branch merge seams, and hand-auditing the four campaigns surfaced **10 confirmed faults** (**1 Critical, 6 High, 3 Medium**), including a permanent stuck-world softlock when *Patient Margin*'s captain dies, lost loan repayments and trapped cash on every ship loss, a permanent ship-berth lockout after grounding a ship, permanently frozen bunk nights after any voyage, and an early-departure shift-wage exploit.

Findings 4, 5, and 11 from the fourth review and the Eleventh additions (`scene`, sealed saves) are out of scope and were not reviewed. All repros below start fresh from `be77384` using disposable saves under `$HOME/.cache/agent-targets/`:

```bash
mkdir -p "$HOME/.cache/agent-targets"
d=$(mktemp -d "$HOME/.cache/agent-targets/methuselah-review5.XXXXXXXX")
m() { python3 -B -m methuselah --save "$d/game.db" --json "$@"; }
fresh() { m new --force --seed "${1:-1}" --player Kash --clock test --content content; }
yes_to() { m confirm "$1" --by-player Yes; }
try_acts() { m attempt --text test --acts "$1"; }
```

---

## Findings in severity order

### 1. Critical. Dead captain strands *Patient Margin* in space and traps the player aboard forever

Seam: Finding 8 fix (`methuselah/operations.py:132–137`) + `content/situations/leaking-cargo-seal.json:440` + `methuselah/situations.py`.

```bash
fresh 1
m job take patient-margin-general-hand
yes_to prop-0001
m wait 5d --through
try_acts '[{"act":"die","who":"captain-oyelaran","hazard":"fight"}]'
yes_to prop-0002
m wait 70d --through
m brief --storyteller
m move berth-14
m job quit patient-margin-general-hand
m check --storyteller
```

- **Expected:** *Patient Margin* resolves its return (or loss) at day 63, disembarks surviving crew, and resolves `leaking-cargo-seal` without creating credit on a deceased account.
- **Actual:** At `2260-10-16T06:50:00Z`, `sit:leaking-cargo-seal:default` (`returns-damaged`) runs `ship_status: arrived` followed by a 250 scrip port fine from `$captain` (`allow_debt: true`). `transfer_money` raises `Cannot extend credit to a deceased account`, rolling back the entire atomic savepoint — including `ship_status: arrived`. *Patient Margin* remains `departed` forever (still `departed` after +100 more days), `leaking-cargo-seal` never resolves, Kash is permanently trapped at `ship:patient-margin` (`move` and `job quit` both refuse), and `check --storyteller` passes `ok: true`. Also reproduces when `captain-oyelaran` dies while berthed on Day 1. The same pattern exists in `altered-death-record.json` (`$registrar`, `$heir`) and `drifting-claim-sale.json` (`$holder`).
- **Regression test:** `tests/regression/test_fifth_review_voyages_and_estates.py::test_01_dead_captain_underway_must_not_strand_ship_and_player_forever`.

### 2. High. Ship loss marks NPC crew `missing` without settling their estates, trapping cash and losing player loans

Seam: `methuselah/obligations.py:2328–2355` (`lose_ship`) + `methuselah/world.py:667–699` (`_apply_ship_lost`). Observed in three of four 100+ day campaigns (Seeds 3, 19, and 42).

```bash
fresh 3
m talk tunde --topic hello
m contract offer --with tunde-bhatt --title "gear loan" --amount 100 --interest 20
yes_to prop-0001
m contract sign contract-0001 --by tunde-bhatt
m wait 70d --through
m ledger --storyteller
m contract show contract-0001
m recap
m check --storyteller
```

- **Expected:** When *Patient Margin* is posted lost on Day 63 with Tunde aboard, each lost crew member's estate is settled through `process_person_death`: Tunde's 245 scrip repays Kash's 120 scrip loan (`kash` balance 232, `contract-0001` `fulfilled`), and the remainder moves to heir or public auction.
- **Actual:** `lose_ship` calls `kill_aboard_player_if_any` for the player only; `_apply_ship_lost` flips NPC crew to `status = 'missing'` without settling their estates. Across the four lost crew (`captain-oyelaran` 410, `ines-barrow` 290, `teo` 110, `tunde-bhatt` 245), 1,055 scrip stays trapped forever on unreachable accounts. Kash remains at 112 (losing 120 scrip), `contract-0001` stays `active`, `debt-contract-0001-1` and `obl:loan:contract-0001:kash` stay `open`, `recap` still tells Kash Tunde owes 120 scrip, and `check --storyteller` passes `ok: true`.
- **Regression test:** `tests/regression/test_fifth_review_voyages_and_estates.py::test_02_ship_loss_must_settle_lost_crew_estates_and_repay_player_loan`.

### 3. High. Grounding a ship permanently locks the player out of all ship berths

Seam: Finding 2 fix (`methuselah/obligations.py:1875–1883`) + `ground_ship` / `_apply_ship_status_changed` (`methuselah/world.py:553–560`).

```bash
fresh 1
m job take patient-margin-general-hand
yes_to prop-0001
m talk wanjiru --topic dov
m move old-company-decks-3
m act talk-former-hand
yes_to prop-0002
m move wanjiru-counter
m move docks-concourse
m move port-office
m act check-public-filing
yes_to prop-0003
m act report-pressurized-inspection
yes_to prop-0004
m job quit patient-margin-general-hand
m move docks-concourse
m move berths-north
m job take veridian-loop-cargo-hand
```

- **Expected:** Grounding *Patient Margin* releases Kash from `patient-margin.crew_ids_json` along with closing the berth job so Kash can sign onto another ship.
- **Actual:** Grounding sets `patient-margin-general-hand` to `closed` (so `job quit` refuses with `not active (status: closed)`) but leaves `kash` in `patient-margin.crew_ids_json`. `check_berth_conflict` then permanently refuses `veridian-loop-cargo-hand`, `second-thought-rigger`, and `iron-lantern-general-hand` (`Kash is already assigned to the crew of Patient Margin and cannot serve on two ships at once`).
- **Regression test:** `tests/regression/test_fifth_review_voyages_and_estates.py::test_03_grounded_ship_must_release_player_from_crew_so_other_berths_can_be_taken`.

### 4. High. Bunk nightly charges stop permanently after any ship voyage

Seam: `methuselah/time_flow.py:478–480` (`handle_due_event_bunk_night_tick`) + `methuselah/obligations.py:2285–2325` (`arrive_ship`) + `methuselah/lodging.py`.

```bash
fresh 1
m job take patient-margin-general-hand
yes_to prop-0001
m wait 70d --through
m status
m wait 10d --through
m status
```

- **Expected:** After disembarking at Berth 14 on Day 63 with 4 paid nights remaining, nightly 06:00 bunk charges resume and count down to 0 over the next 4 days.
- **Actual:** While Kash is aboard ship, `handle_due_event_bunk_night_tick` sees `person["ship_id"] is not None` and returns without rescheduling. `arrive_ship` never restarts the tick chain on disembarkation. Ten days after returning to station (Day 80, November 2), `status` still reports `nights_left: 4`, `locked: false`, a stale `bunk_paid_until: 2260-08-20T06:00:00Z`, and zero pending `bunk_night_tick` due events — granting free lodging indefinitely.
- **Regression test:** `tests/regression/test_fifth_review_work_and_lodging.py::test_04_bunk_nights_must_resume_counting_down_after_ship_voyage`.

### 5. High. Walking away before shift completion still pays full shift wages and hot meal

Seam: `methuselah/engine.py:1568–1592` (`_execute_move_in_tx`) + `methuselah/improvise.py:1429` (`walk`) + `methuselah/time_flow.py`.

```bash
fresh 1
m job take counter-shift
yes_to prop-0001
m wait 235m --through
m move berth-14
m brief
```

- **Expected:** Walking away from Wanjiru's Counter at 10:45 (5 minutes before the 10:50 shift end) forfeits the shift and pays 0 scrip (balance stays 212).
- **Actual:** `_execute_move_in_tx` advances the clock through the 8-minute walk (`10:45 -> 10:53`) *before* calling `forfeit_unattended_shifts` and logging `person_moved`. During that advance, `job_shift_complete` fires at 10:50 while `location_id` is still `wanjiru-counter`, paying the full 38 scrip (balance 250) and recording a hot meal despite abandoning the counter early. Reproduces identically via `attempt --acts '[{"act":"walk","to":"berth-14"}]'`.
- **Regression test:** `tests/regression/test_fifth_review_work_and_lodging.py::test_05_leaving_shift_during_final_minutes_must_forfeit_wages`.

### 6. High. Boarding a ship leaves an active station shift stuck `active` across the entire voyage

Seam: `methuselah/obligations.py:2194–2260` (`depart_ship`) + `methuselah/world.py:617–637` + `methuselah/time_flow.py:258–268`.

```bash
fresh 1
m move docks-concourse
m move berths-north
m job take veridian-loop-cargo-hand
yes_to prop-0001
m move docks-concourse
m move wanjiru-counter
m wait 20390m --through
m job take counter-shift
yes_to prop-0002
m wait 5h --through
m job list
m status
```

- **Expected:** Departing aboard *Veridian Loop* at `2260-08-28T12:00:00Z` forfeits the unattended `counter-shift`.
- **Actual:** `depart_ship` moves Kash to `ship:veridian-loop` without calling `forfeit_unattended_shifts`, and at 15:00 `complete_shift` sees `ship_id IS NOT NULL` and returns `None` without closing the shift. `counter-shift` stays `status = 'active'` (showing `240m worked, 0m remaining`) for the entire 67-day voyage until Kash walks on foot after returning to station.
- **Regression test:** `tests/regression/test_fifth_review_work_and_lodging.py::test_06_boarding_ship_must_forfeit_active_station_shift`.

### 7. High. Resident heirs inherit into a locked `None` bunk and dead player's bunk tick stays pending

Seam: Finding 12 fix (`methuselah/obligations.py:3487–3530`) + `methuselah/lodging.py`. Observed in Campaigns 1 and 3 (`amara-ndiaye` and `sunniva-achebe`).

```bash
fresh 1
m talk amara --topic hello
m wait 10m --through
m move docks-concourse
m move port-office
m heir name amara-ndiaye
yes_to prop-0001
try_acts '[{"act":"die","hazard":"vacuum"}]'
yes_to prop-0002
m status
```

- **Expected:** Established resident heirs (who have their own `home_place_id`) do not inherit a nonexistent locked bunk, and deceased Kash's pending `bunk:kash:*` due event is cancelled on death.
- **Actual:** `status` immediately reports `bunk: {'place_id': None, 'place_name': None, 'nights_left': 0, 'nightly_rate': 18, 'overdue_nights': 0, 'locked': True, 'warning': 'No paid bunk nights left; your bunk is locked until you pay.'}` (even after paying Jorgen 36 scrip for 2 nights, `place_id` remains `None`). Meanwhile `cancel_pending_by_prefix(..., prefix=f"bunk:{person_id}:")` runs only inside the New Arrival branch, leaving `bunk:kash:2260-08-15T06:00:00Z` pending after death.
- **Regression test:** `tests/regression/test_fifth_review_work_and_lodging.py::test_07_resident_heir_must_not_inherit_locked_none_bunk_or_leave_dead_tick_pending`.

### 8. Medium. Deceased insolvent debtor's partial loan stays `active` forever once its pending receivable defaults

Seam: Finding 10 fix (`methuselah/obligations.py:3250–3320`) + `breach_ship_loss_contracts` (`methuselah/obligations.py:2530–2575`).

- **Scenario:** Wanjiru borrows 100 @ 20% (=120) from Kash (`contract-0001`), spends down to 50 cash, and dies. Because Wanjiru holds an open 640 crew-tab receivable on *Patient Margin*, Finding 10's logic pays 50 and leaves 70 open. *Patient Margin* then sails and is lost, defaulting Wanjiru's 640 receivable.
- **Expected:** Once Wanjiru's estate has 0 cash and 0 remaining open receivables, `obl:loan:contract-0001:kash` and `debt-contract-0001-1` default and `contract-0001` closes as `breached` (70 loss recorded).
- **Actual:** Nothing re-evaluates the deceased estate when its receivable defaults. `contract-0001` stays `active`, `obl:loan:contract-0001:kash` and `debt-contract-0001-1` stay `open` (70 remaining) forever on a dead account with zero assets, and `check --storyteller` passes `ok: true`.
- **Regression test:** `tests/regression/test_fifth_review_voyages_and_estates.py::test_08_deceased_debtor_loan_must_close_when_last_pending_receivable_defaults`.

### 9. Medium. Accepted appointments never close after ending and still summon residents for a dead player

Seam: Finding 13 fix (`methuselah/improvise.py:2048–2160`) + `methuselah/recap.py:175–185`.

```bash
fresh 1
try_acts '[{"act":"ask","who":"tunde","request":"review plans","meet_place":"berth-14","meet_in":"1h"}]'
yes_to prop-0001
m move berth-14
m wait 52m --through
m wait 40m --through
m promise list
m recap
```

- **Expected:** When the bounded 07:50–08:20 visit ends at 08:20, the appointment closes in `promises` and `recap`. Separately, if Kash dies before 07:50, Tunde does not travel to Berth 14 to meet a dead person.
- **Actual:** `fire_appointment_visit(..., is_end=True)` clears `override_until` but never resolves the `promises` row or updates `appointment:{prom_id}`, so `recap` still displays `Appointment with person-26 at Berth 14 ... (arrived)` and `promise list` still reports `status: open` 30+ days later. When Kash dies before the meeting, `fire_appointment_visit(..., is_end=False)` never checks whether `player_id` is still alive, so Tunde still appears at Berth 14.
- **Regression test:** `tests/regression/test_fifth_review_appointments.py::test_09a_appointment_closes_after_window_ends` and `test_09b_resident_is_not_summoned_to_meet_deceased_player`.

### 10. Medium. An heir who becomes an employer can take their own shift, failing on completion

Seam: Finding 8 + heir succession + `methuselah/engine.py:1940–1970` + `methuselah/time_flow.py:265–320`.

```bash
fresh 1
m wait 10m --through
m move docks-concourse
m move port-office
m heir name wanjiru-lindqvist
yes_to prop-0001
m move docks-concourse
m move wanjiru-counter
try_acts '[{"act":"die","hazard":"vacuum"}]'
yes_to prop-0002
m job take counter-shift
yes_to prop-0003
m wait 4h --through
m history --limit 10 --storyteller
m job list
```

- **Expected:** `job take` refuses taking a shift offered by yourself (or completes without attempting a self-transfer).
- **Actual:** `job take counter-shift` succeeds for Wanjiru, then 4 hours later `job_shift_complete` logs `due_event_failed` (`Cannot transfer money to the same account`), leaving `counter-shift` stuck `active`.
- **Regression test:** `tests/regression/test_fifth_review_work_and_lodging.py::test_10_employer_who_inherits_player_control_must_not_take_and_jam_own_shift`.

---

## Evaluation of the ten fourth-review fixes (cause vs. example)

| 4th-review # | Exact repro | Variants tested | Verdict |
|---|---|---|---|
| **1. Rebuild overwrite** | Passes | Concurrent non-ledger `record`, active external `BEGIN` reader, retry after refusal | **Cause fixed.** `safe_rebuild` holds `BEGIN IMMEDIATE`, verifies `(seq, event_hash)`, and replays derived tables only. *(Minor note: `safe_rebuild` runs chain/ledger/knowledge checks but omits `verify_obligations`.)* |
| **2. Simultaneous berths** | Passes | Quit-then-rebook, underway `job quit` refusal, 15 recast seeds over 12w, **grounding ship while holding berth** | **Example fixed; cause incomplete.** `check_berth_conflict` blocks double booking, but grounding leaves the player in `crew_ids_json`, permanently blocking all later berths (Finding 3). |
| **3. Unwarned lethal injury** | Passes | Multi-target escalation, double `hurt` in one attempt, delayed `hurt + spend_time + hurt`, default hazard amounts | **Cause fixed.** `bound_targets`, `bound_deadly`, and `bound_fatal_targets` prevent silent risk or target escalation. |
| **6. Interrupted `spend_time` / `walk`** | Passes | Multi-hop `walk`, decision pause, `spend_time` resuming shift, **early `move`/`walk` crossing shift end** | **Example fixed; seam fault remains.** `spend_time` stops cleanly on notices and decisions, and `walk` shares `_execute_move_in_tx` with `move` — which exposes the early-walk shift-pay exploit (Finding 5). |
| **7. Interrupted shift completion** | Passes | Pause → `rebuild` → `wait` → `job work`, pause → `attempt spend_time`, Day 1 complete → Day 2 repeat, `job quit` cancels due event, **early walk & boarding ship during shift** | **Example fixed; seam faults remain.** Paused shifts complete cleanly via `wait`/`job work`/`spend_time`, but early walks pay full wages (Finding 5) and boarding a ship strands the shift `active` (Finding 6). |
| **8. Dead employer borrowing** | Passes | Pro-rata earned wage, cash-poor dead employer, dead employer parcel delivery, **dead captain underway/berthed, employer-turned-player** | **Example fixed; regression introduced.** Blocking dead-account credit inside `transfer_money` without handling dead actors in situation outcomes strands *Patient Margin* forever when the captain dies (Finding 1); employer-heirs jam on self-shifts (Finding 10). |
| **9. Lodging vs. ordinary pay** | Passes | `attempt give` with `product: "lodging"`, remote pay to Jorgen, overdue bunk repayment, non-multiple / `"two nights"` without `--product`, non-provider `"bunk"` | **Cause fixed.** `methuselah/lodging.py` unifies `pay`, `attempt pay`, and `attempt give` with verified provider and whole-night checks. |
| **10. Estate loan settlement** | Passes | Partial shortfall breach, delayed receivable completion, `check` mismatch detection, **ship-loss NPC estates & defaulted estate receivable** | **Example fixed; gaps remain.** Direct death settlement syncs debt/obligation/contract, but `lose_ship` skips NPC estates entirely (Finding 2) and a defaulted receivable never closes an insolvent dead estate's partial loan (Finding 8). |
| **12. New-arrival bunk nights** | Passes | 6 → 1 → 0 lockout & top-up, second arrival, death aboard lost ship, death at 05:55, **ship voyage bunk tick & resident heir bunk state** | **Example fixed for New Arrivals; incomplete for heirs & voyages.** New Arrivals initialize cleanly, but voyages permanently kill the bunk tick (Finding 4) and resident heirs start with a locked `None` bunk (Finding 7). |
| **13. Accepted appointments** | Passes | Sleep/overlap refusal, bounded 30m end, NPC death before meeting, **post-window promise closure & player death before meeting** | **Example fixed; lifecycle incomplete.** Residents arrive and leave on schedule, but the promise stays open forever and fires even after the player dies (Finding 9). |

---

## Audit of `git diff 0575730..main -- tests` and third-review comparison

- **Diff scope:** `22` files changed (`13` modified existing test files, `9` new test files; `3,241` insertions, `118` deletions). Baseline `python3 -B -m unittest discover -s tests -t .` ran **245 tests, OK**.
- **Were any tests weakened?** **No.** Every edit to an existing test was inspected:
  - `--effects` → `--acts` migrations (`test_actions_attempts_and_first_hour.py`, `test_money_contracts_and_death.py`, `test_full_engine_*.py`, `test_engine_invariants.py`, `test_visibility.py`) reflect Part A retiring raw effects; `test_full_02b` and `test_full_10b` moved their schedule/ship-loss setup to custom content pressures while keeping identical assertions.
  - `test_playtest_personas.py`, `test_secrets_and_knowledge.py`, and `test_fifth_additions.py` were **strengthened** to forbid raw fact IDs in player JSON and verify opaque `note-N` refs with `why`.
  - `test_full_10a` was **strengthened** to check the Day-4 hold refund and verify Wanjiru's settled 640 crew tab (`1700 + 640`).
  - `test_casting.py` reordered `ask-repair-quote` before `talk-former-hand` and `test_full_engine_situations_and_recast.py` / `test_engine_invariants.py` / `test_visibility.py` added Wanjiru's referral before `talk-former-hand` to satisfy Part D's unified disclosure rule.
  - `test_third_review_succession.py::test_16` replaced Dov with Wanjiru because Dov declines heirship under the Tenth additions; Wanjiru is likewise away from her `middle-rings-plaza` home at +9h, preserving the exact location-replay invariant.
- **Third-review comparison:** All 8 third-review regression suites (`tests/regression/test_third_review_*.py`, covering Findings 1–16) remain intact and pass.

---

## Four 90+ day CLI campaigns and manual cross-checks

All four campaigns were played end-to-end via `python3 -B -m methuselah` on different seeds, with mid-campaign `backup` and `rebuild`, and post-campaign manual cross-checks comparing SQLite `ledger_lines` sums against `accounts.balance`, `ledger --storyteller`, `contract show --storyteller`, `obligations`, `debts`, `recap`, `status`, `history --storyteller`, and a rebuilt copy continued identically for 3 additional days.

| Campaign | Seed / Mode | Days | Events | What was exercised | `check` | Manual cross-check result |
|---|---|---:|---:|---|---|---|
| **1** | `1` (default) | `106.23` | `581` | Interrupted `counter-shift` (08:20 pause → `wait 150m`), Jorgen bunk purchase, second job (`yard-gasket-prep`), repair loan signed, registered heir (`amara-ndiaye`), mid-run `backup` + `rebuild`, Kash dies before return, Amara inherits cash (`+24`) + loan repayment (`+216`), Amara works `hall-freight-sorting` (`+36`) | `ok` | **Ledger exact:** `210 + 24 + 216 + 36 = 486`, zero-sum, monotonic history, rebuild & +3d continuation identical. **Manual fault caught:** Amara (resident heir) locked out of `place_id: None` bunk (Finding 7). *(Also observed: working Wanjiru's 38 scrip `counter-shift` drops Wanjiru from 1,700 to 1,662, so she cannot fund her 1,700 repair-loan share until paid back.)* |
| **2** | `3` (default, natural ship loss) | `102.22` | `507` | Interrupted `counter-shift` (`job work` resume), `patient-margin-general-hand` berth, custom `100 @ 20%` loan to Tunde, second job (`dock-loading-shift`), `backup` + `rebuild`, Kash sails and dies on natural *Patient Margin* loss (Day 63), `new-arrival-1` spawns with 6 nights (counting down `6 → 2 → 0`), pays Jorgen via `attempt pay` | `ok` | **Ledger zero-sum**, monotonic history, rebuild & +3d continuation identical, `new-arrival-1` bunk countdown exact. **Manual fault caught:** Lost NPC crew (`captain-oyelaran` 410, `ines-barrow` 290, `teo` 110) left `missing` with 810 scrip trapped forever without estate settlement (Finding 2). |
| **3** | `19` (default, probate + carrier) | `104.08` | `539` | Interrupted `counter-shift` (`attempt spend_time` resume), appointment with Wanjiru, second job (`bunk-corridor-errands`), `100 @ 20%` loan to Tunde → Tunde dies (estate repays 120, contract `fulfilled`), unregistered declared heir (`sunniva-achebe`, 10-day probate hold), `backup` + `rebuild`, Kash dies → Sunniva inherits `+294` after 10d → sails *Veridian Loop* (`+1,100`) | `ok` | **Ledger exact:** `380 + 294 + 1,100 = 1,774`, zero-sum, monotonic history, rebuild & +3d continuation identical. **Manual faults caught:** Lost *Patient Margin* crew trapped 810 scrip (Finding 2); Sunniva (resident heir) locked out of `place_id: None` bunk (Finding 7). |
| **4** | `42` (`--recast`) | `104.18` | `647` | Recast world, `clinic-parcel` delivered before 09:00 (`+15`), unsigned `--due 2h` contract expired & 100% refunded (`80`), `counter-shift` (`+38`), `veridian-loop-cargo-hand` full 67-day voyage (`+1,100`), `backup` + `rebuild`, two deaths (Kash → registered heir `amara-ndiaye` → no-heir auction → `new-arrival-1`) | `ok` | **Ledger exact:** Kash `1,365` → Amara `1,575` → `public-auction`, `new-arrival-1` `212`, zero-sum, monotonic history, rebuild & +3d continuation identical. **Manual fault caught:** Lost *Patient Margin* crew (`captain-oyelaran`, `ines-barrow`, `teo`, `tunde-bhatt`) trapped 955 scrip without estate settlement (Finding 2). |
