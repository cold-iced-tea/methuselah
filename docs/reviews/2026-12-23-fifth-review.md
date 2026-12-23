# Fifth review of the Methuselah solo engine, 2026-12-23 (Early Draft)

**No.** A player still cannot run a months-long campaign on `be77384` without a stuck world, lost lodging/shift invariants, or permanent lockouts. All ten fourth-review repro commands now pass, and the test suite (`245` tests) passes without weakened regression tests — yet probing variants and the seams where the three fix branches meet immediately surfaced a critical stuck-world softlock (killing the captain permanently strands *Patient Margin* and traps any player aboard forever), a permanent ship-berth lockout after grounding a ship, frozen bunk nights after any ship voyage, early-departure shift pay exploits, and several medium-severity estate/appointment/heir faults.

*(Draft committed before running the four 90+ day CLI campaigns; campaign results and any further findings will be appended next.)*

## Shell helpers for repros

```bash
mkdir -p "$HOME/.cache/agent-targets"
d=$(mktemp -d "$HOME/.cache/agent-targets/methuselah-review5.XXXXXXXX")
m() { python3 -B -m methuselah --save "$d/game.db" --json "$@"; }
fresh() { m new --force --seed "${1:-1}" --player Kash --clock test --content content; }
yes_to() { m confirm "$1" --by-player Yes; }
try_acts() { m attempt --text test --acts "$1"; }
```

## Preliminary findings in severity order

### 1. Critical. Dead captain strands *Patient Margin* in space and traps the player aboard forever

Seam: Finding 8 fix (`methuselah/operations.py:132-137`) + `content/situations/leaking-cargo-seal.json:440` + `methuselah/situations.py`.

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

- **Expected:** *Patient Margin* returns (or resolves lost) at day 63, disembarks surviving crew, and resolves `leaking-cargo-seal` without extending credit to a dead account.
- **Actual:** At `2260-10-16T06:50:00Z`, `sit:leaking-cargo-seal:default` (`returns-damaged`) runs `ship_status: arrived` followed by a 250 scrip port fine from `$captain` (`allow_debt: true`). `transfer_money` raises `Cannot extend credit to a deceased account`, rolling back the entire savepoint including `ship_status: arrived`. *Patient Margin* stays `departed` forever (even after +100 more days), `leaking-cargo-seal` stays unresolved, Kash is permanently trapped at `ship:patient-margin` (`move` and `job quit` both refuse), and `check --storyteller` passes `ok: true`. Also reproduces when `captain-oyelaran` dies while berthed on Day 1.

### 2. High. Grounding a ship permanently locks the player out of all ship berths

Seam: Finding 2 fix (`methuselah/obligations.py:1875-1883`) + ship grounding (`methuselah/world.py:553-560`).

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

- **Expected:** Grounding *Patient Margin* releases Kash from its crew roster along with closing the berth job so Kash can sign onto another ship.
- **Actual:** Grounding closes `patient-margin-general-hand` (`status: closed`, so `job quit` refuses) but leaves `kash` inside `patient-margin.crew_ids_json`. `check_berth_conflict` then permanently refuses `veridian-loop-cargo-hand`, `second-thought-rigger`, and `iron-lantern-general-hand` (`Kash is already assigned to the crew of Patient Margin and cannot serve on two ships at once`).

### 3. High. Walking away before shift completion still pays full shift wages and meal

Seam: `methuselah/engine.py:1568-1592`, `methuselah/improvise.py:1429`, `methuselah/time_flow.py`.

```bash
fresh 1
m job take counter-shift
yes_to prop-0001
m wait 235m --through
m move berth-14
m brief
```

- **Expected:** Leaving Wanjiru's Counter at 10:45 (5 minutes before the 10:50 shift end) forfeits the shift and pays 0 scrip.
- **Actual:** `_execute_move_in_tx` advances time to `arrival_time` (10:53) before calling `forfeit_unattended_shifts`, so `job_shift_complete` fires at 10:50 during the walk and pays 38 scrip (balance 250) plus a hot meal. Reproduces identically with `attempt walk berth-14`.

### 4. High. Boarding a ship leaves an active station shift stuck active for the entire voyage

Seam: `methuselah/obligations.py:2194`, `methuselah/world.py:534`, `methuselah/time_flow.py:260`.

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

- **Expected:** Sailing aboard *Veridian Loop* forfeits the unattended `counter-shift`.
- **Actual:** `ship_departed` moves Kash to `ship:veridian-loop` without forfeiting active shifts, and `complete_shift` silently returns `None` at 15:00 without closing the job. `counter-shift` stays `active` (showing `240m worked, 0m left`) across the entire 67-day voyage until the player moves on foot after returning.

### 5. High. Bunk nightly charges stop permanently after any ship voyage

Seam: `methuselah/time_flow.py:478-480`, `methuselah/lodging.py`, `methuselah/obligations.py:2285`.

```bash
fresh 1
m job take patient-margin-general-hand
yes_to prop-0001
m wait 70d --through
m status
m wait 10d --through
m status
```

- **Expected:** After returning to station, paid bunk nights resume counting down daily from 4 to 0.
- **Actual:** `handle_due_event_bunk_night_tick` returns without rescheduling when `ship_id IS NOT NULL`, and `arrive_ship` never restarts the tick. Ten days after returning (day 80), `nights_left` is still frozen at `4` with `bunk_paid_until` stuck at `2260-08-20T06:00:00Z` and zero pending `bunk_night_tick` due events.

### 6. High. Resident heirs inherit into a locked `None` bunk and dead player's bunk tick stays pending

Seam: Finding 12 fix (`methuselah/obligations.py:3487-3530`) + `methuselah/lodging.py`.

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

- **Expected:** An established resident heir (with their own `home_place_id`) is not locked out of a nonexistent `None` bunk, and Kash's `bunk:kash:*` due event is cancelled on death.
- **Actual:** `status` reports `bunk: {'place_id': None, 'nights_left': 0, 'locked': True, 'warning': 'No paid bunk nights left; your bunk is locked until you pay.'}` (even after paying Jorgen, `place_id` remains `None`), and `bunk:kash:*` remains pending until 06:00 the next day.

### 7. Medium. Deceased insolvent debtor's loan stays `active` forever after its pending receivable defaults

Seam: Finding 10 fix (`methuselah/obligations.py:3250-3320`) + `lose_ship` (`methuselah/obligations.py`).

- When a dead debtor (Wanjiru) leaves an unpaid balance because she still holds a pending ship receivable (640 scrip tab on *Patient Margin*) and that ship is later lost (defaulting the receivable), the estate loan obligation, debt, and contract (`contract-0001`) stay `open`/`active` forever on a dead account with 0 cash and 0 open receivables, while `check --storyteller` passes `ok: true`.

### 8. Medium. Accepted appointments stay open forever after ending and still summon residents for a dead player

Seam: Finding 13 fix (`methuselah/improvise.py:2048-2160`) + `methuselah/recap.py:175-185`.

- `fire_appointment_visit(..., is_end=True)` clears the override after 30 minutes but never resolves the promise or updates `appointment:{prom_id}`, so `recap` still prints `Appointment with ... (arrived)` and `promise list` shows it `open` 30+ days later. If the player dies before the appointment, the NPC still moves to meet the dead player.

### 9. Medium. An heir who becomes an employer can take their own shift, failing on completion

Seam: `methuselah/engine.py:1940`, `methuselah/time_flow.py:265`.

- When Wanjiru inherits as player and takes `counter-shift`, `job take` succeeds, then `job_shift_complete` fails 4 hours later with `due_event_failed: Cannot transfer money to the same account`, leaving `counter-shift` stuck `active`.

---

## Status of fourth-review fixes (preliminary)

- **Finding 1 (rebuild concurrency):** Cause fixed in `saves.py` (write lock + high-water `(seq, event_hash)` check + derived-table-only replay). Exact repro and concurrent non-ledger/reader variants pass. *(Note: `safe_rebuild` validates chain/ledger/knowledge but omits `verify_obligations`.)*
- **Finding 2 (simultaneous berths):** Example fixed, **cause incomplete** — `check_berth_conflict` blocks two simultaneous berths, but ship grounding leaves the player in `crew_ids_json` (Finding 2 above).
- **Finding 3 (unwarned lethal injury):** Cause fixed (`bound_targets`, `bound_deadly`, `bound_fatal_targets` checked at confirm time across single/multi-target/default-hazard variants).
- **Finding 6 (interrupted `spend_time` / `walk`):** Example fixed, **seam fault remains** — `spend_time` stops cleanly on notices and decisions, and `walk` shares `_execute_move_in_tx` with `move`, which exposes the early-walk shift-pay bug (Finding 3 above).
- **Finding 7 (interrupted shift completion):** Example fixed, **seam faults remain** — paused shifts now complete via `wait`, `job work`, `attempt spend_time`, and across rebuilds/days, but boarding a ship during a shift leaves it stuck `active` (Finding 4 above) and walking away 5m early still pays full wages (Finding 3 above).
- **Finding 8 (dead employer credit):** Example fixed, **regression introduced** — dead employers close offers and settle earned shift wages without borrowing, but disallowing credit on dead accounts inside `transfer_money` without handling dead actors in situation outcomes causes dead-captain *Patient Margin* to strand forever (Finding 1 above). Also an employer-turned-player can take their own shift (Finding 9 above).
- **Finding 9 (lodging vs ordinary payment):** Cause fixed (`methuselah/lodging.py` unifies `pay`, `attempt pay`, and `attempt give` with explicit provider/product validation).
- **Finding 10 (estate repayment syncing debt/obligation/contract):** Example fixed, **edge case remains** — direct estate repayment and delayed receivables work and `verify_obligations` checks agreement, but if a deceased debtor's pending receivable later defaults, the partial loan/debt/contract stays `open`/`active` forever (Finding 7 above).
- **Finding 12 (new arrival bunk nights):** Example fixed for New Arrivals, **cause incomplete for resident heirs and ship voyages** — bunk ticks permanently freeze after any ship voyage (Finding 5 above) and resident heirs start with `place_id: None`, `nights_left: 0`, `locked: True` (Finding 6 above).
- **Finding 13 (accepted appointments):** Example fixed, **lifecycle incomplete** — residents now show up and leave after 30m, but the appointment promise never closes after ending and still fires after the player dies (Finding 8 above).

## Audit of `git diff 0575730..main -- tests` & third-review comparison

- Every change to existing tests since `0575730` was reviewed (`13` modified existing files, `9` new test files). **No test was weakened.** All edits either migrated retired `--effects` probes to ordinary-act `--acts` (Part A), strengthened opaque `note-N` ref assertions (Part D), added Wanjiru's referral before `talk-former-hand` (unified disclosure), updated Wanjiru's balance to include the newly settled 640 crew tab, or swapped Dov for Wanjiru in `test_third_review_succession.py::test_16` (because Dov now declines heirship under the Tenth additions; Wanjiru is likewise away from her `middle-rings-plaza` home at +9h).
- All 8 third-review regression suites (`tests/regression/test_third_review_*.py`) remain intact and pass.
