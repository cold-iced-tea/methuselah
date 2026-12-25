# Playtest: USNA Finance Branch Manager (Seeds 231 & 232)

**Role:** A branch manager at the American bank, USNA Finance, deciding who gets credit. Find out why the branch gets into trouble.  
**Seeds:** `231` (60 weeks weekly, `2180-08-14` → `2181-10-08`, plus monthly to `2183-07-30` / Year 3) and `232` (16 weeks weekly, `2180-08-14` → `2180-12-04`, plus monthly to `2183-08-21` / Year 3).  
**Method:** Played blind via `methuselah.society.api.Station(seed, 5000)` and `tools.watch` first; engine code (`engine.py`, `economy.py`, `shares.py`, `calibration_v2.json`) read only after completing both runs.

---

## Who I Played (and How They Fall Short)

Nobody works at `usna-finance` ("USNA Finance Branch", `port-office`, wage `58`, `openings: 16`, `staff: 0`) or `ceres-credit` ("Ceres Credit Union", `docks-concourse`, wage `52`, `openings: 17`, `staff: 0`) on either seed—not at day 0, not at month 14, not at Year 3. No branch manager role, loan desk, credit committee, or bank balance sheet exists in `Station.snapshot()`, `Station.person()`, or `tools.watch`.

Nearest residents chosen (finance-sector employees in `claims-houses`, banking at `usna-finance`, living in `outer-rings-terrace`):

| Field | Seed 231: Neha Toumani (`res-3623`) | Seed 232: Karthik Das (`res-0791`) |
|---|---|---|
| Age / Written | `46` / `False` | `33` / `False` |
| Employer / Title | `claims-houses` / `Claims & Escrow Houses staff` (`72/shift`, `6/7` days) | `claims-houses` / `Claims & Escrow Houses staff` (`72/shift`, `6/7` days) |
| Home / Bank | `outer-rings-terrace` / `usna-finance` | `outer-rings-terrace` / `usna-finance` |
| Money / Deposit / Debt | `1,489` / `2,876` / `0` | `1,423` / `2,875` / `0` |
| Credit Score / Arrears | `100` / `0` | `100` / `0` |
| Skills | `brokerage-and-escrow: 442` | `brokerage-and-escrow: 593` |
| Ambition | `move-up-ring` (already in the top ring) | `save-for-berth` |
| Ties | `res-3644` Tariq Mirza (`sibling`, trust `48`, age `32`, `ceres-comms`, `ceres-credit`); `res-3631` Neha Ahmed (`colleague`, trust `40`, age `18`, `brokerage-and-escrow: 594`, owes `420` to `usna-finance`) | `res-0825` (`neighbor`, trust `36`) |

**How they fall short:** Neither manages a bank, approves or denies credit, sets rates or covenants, or sees `usna-finance`'s loan book, reserves, capital ratio, or European credit line. Both ties on `res-3623` are one-way (neither target lists her back). `res-3623`'s `ambition` (`move-up-ring`) is permanently dead at start.

---

## The Story (311 words)

Neha Toumani started 2180-08-14 at forty-six, living on Outer Rings Terrace, working six shifts a week for Claims & Escrow Houses at 72 scrip a shift, banking with USNA Finance. She kept 1,489 scrip in her pocket and 2,876 on deposit, wanted to move up a ring despite already living on the top one, and never made a single logged decision in fourteen months.

Outside her quiet ledger, the bank she could not run began emptying out. On 2180-09-13, USNA Finance's employer cash jumped from 0 to 150.9M while Occator Ice & Refinery shed 145.8M in a single week and 846 founding votes swung into proxies. Station loans slid from 5.300B to 3.951B by 2180-11-13, when the first 36 defaults arrived without a name or an event. On 2181-04-06, Wanjiru's Counter failed; five days later ruined shareholders sold two founding certificates for 1,560 scrip. Emeka Bot Rentals folded on 2181-07-18. By 2181-08-09, four more small shops opened, Reddy Estate threw a 1.12M foundry contest, and three founding certificates went for 600 scrip each.

The 2151 Water Agreement expired on 2181-08-14. Water stayed at 12 scrip. By 2181-10-08, Claims & Escrow Houses had shed 8,902 jobs and cut hiring wages to 64, though Neha still drew 72, held 10,634 scrip, and reached 562 in brokerage-and-escrow (659 by Year 3). Defaults reached 878, proxied votes 11,057, and a founding certificate sold for 500 scrip. Over the next two years Ceres Shipping Lines, Amara Couriers, and Second Thought Salvage all failed, Ceres Council kept borrowing 143M–144M tranches from Ceres Credit Union instead of USNA Finance, and by 2183-07-30 Occator sat at 1.4M cash while USNA Finance's equity slid from its 178.2M peak to 84.1M.

On seed 232, Karthik Das paid a 600-scrip berth deposit on day 6, fell ill for two days on day 81, and stayed at brokerage-and-escrow 593 for all sixteen weeks.

---

## Three Best Moments & Three Dullest Stretches

**Best moments:**
1. **`2180-09-13` (Seed 231, W04–W05):** First 30-day tick reveals the station's real gears turning—Occator drops `474.2M → 328.4M`, `loans` drops `5.300B → 4.662B`, `rent_arrears` spikes to `33`, `cs<100` jumps `0 → 41`, and `846` founding votes shift to proxy.
2. **`2181-04-11` → `2181-10-08` (Seed 231, W35–W60):** Watching ruined founding certificates trade at `780 → 660 → 690 → 600 → 540 → 500` scrip alongside `Wanjiru's Counter` (`2181-04-06`) and `Emeka Bot Rentals` (`2181-07-18`) failing, then `2181-08-14` Water Agreement expiring with zero jump in water price.
3. **`2181-12-07` → `2183-06-30` (Seed 231, M15–M34):** Watching the Council repeatedly borrow `143M–144M` from `ceres-credit` (never `usna-finance`), `Ceres Shipping Lines` fold (`2183-03-07`), and `europe` foreclose a founding certificate (`2183-03-02`, and `2182-11-02` on seed 232).

**Dullest stretches:**
1. **`2180-08-14` → `2180-11-06` (Seed 231, W00–W12):** `res-3623` logs `0` choices, `+164/wk` cash ticks like a metronome, skill ticks `+2/wk`, zero events between monthly ticks except ship clearances.
2. **`2180-11-20` → `2181-04-02` (Seed 231, W14–W33):** 19 straight weeks with `cs<100` frozen at `41`, `rent_arrears = 0`, `water = 12`, `food = 5`, `power = 5`, `res-3623` choices still `0`, and `usna-finance` hovering `163M–173M`.
3. **`2180-08-28` → `2180-12-04` (Seed 232, W02–W16):** After Karthik's day-6 berth deposit, his `brokerage-and-escrow` never moves from `593`, his money rises `+159–169/wk` unchanged, his single event is a 2-day cold (day 81), and the macro curve clones seed 231 almost to the decimal.

---

## Play Log Summary & Decision Marks

Every decision below compares what a real branch manager (or nearest resident) wants and decides against what the simulation supports.

| Period (Date) | Knows / Wants / Pressures | Player Decision | Simulation Did | Mark |
|---|---|---|---|---|
| 231 W00 (`2180-08-14`) | `usna-finance` has `0` staff, `16` openings at `58/d`; `1,498` customers (`616` owe `420`, all `cs=100`). | Hire staff, inspect bank balance sheet & European credit line, verify opening CAR. | Nobody can be hired (`not e.is_bank`); `snapshot()` hides CAR, equity, loans, and `eu_line`. | **MISSING** |
| 231 W01–W04 (`08-21`→`09-11`) | `claims-houses` pays `72`; food drops `4→3`. `rent_arrears` jumps `0→13`, `cs<100` `0→14`. | Audit `usna-finance` delinquents before 30-day tick; contact colleague `res-3631` (owes `420`). | No borrower list, no contact/collection action; `res-3623` logs `0` choices. | **MISSING** |
| 231 W05 (`09-18`) | `usna-finance` cash `0→150.9M`; `Occator` drops `-145.8M`; `loans` `-638M`; `846` proxies signed. | Investigate Occator's cash bleed, tighten covenants, pause dividends until CAR/pipeline clear. | Occator banks at `ceres-credit`, not USNA; no covenant/dividend controls. | **MISSING** |
| 231 W06–W12 (`09-25`→`11-13`) | `defaults` jumps `0→36` on `11-12` with zero default event; `usna-finance` `dep` triples `1.07M→2.90M`. | Demand default ledger by borrower/bank; reprice loans or cut `europe_credit_line` using excess deposits. | Zero default events emitted; `europe_credit_line` (`380M`) cannot be repaid. | **MISSING** |
| 231 W13–W34 (`11-20`→`2181-04-09`) | `Wanjiru's Counter` fails (`2181-04-06`). `defaults` climbs `36→248`; `usna-finance` peaks `177.2M` (W35). | Step in to restructure viable local stalls or lend working capital; pitch Council refinancing. | `ceres-council` borrows only from `ceres-credit`; no bank-side loan offers exist. | **MISSING** |
| 231 W35 (`04-16`) | Two founding certificates sell for `780` scrip each. `res-3623` holds `8,381`. | Buy both certificates personally (`~21.6k/yr` div return) or bid for USNA. | Residents cannot buy founding shares; only cohorts under `-150` net/person sell to America/Occator. | **MISSING** |
| 231 W36–W52 (`04-23`→`08-13`) | `Occator` falls `99.2M→87.5M`; `Emeka Bot Rentals` fails (`07-18`). `res-3623` sits at `9,963`. | Buy a bot/business or move out of Ceres with savings; check `res-3623` ambition. | `move-up-ring` dead at top ring; `res-3623` stays passive at `0` choices. | **MISSING** |
| 231 W53 (`08-14`) | 2151 Water Agreement expires (`EV[contract]`). | Reprice water-backed loans and hedge USNA's exposure. | Water price stays flat at `12`; no contract/hedging tool. | **MISSING** |
| 231 W54–W60 (`08-27`→`10-08`) | `claims-houses` sheds `8,902` jobs (`58.6k→49.7k`), cuts wage `72→64`. `fp=6`. `defaults=878`. | Renegotiate pay or switch to `repair-yard` (`72`); check bank credit spread. | `res-3623` keeps `72` wage automatically (no cut); `claims-houses` `open=151` despite layoffs. | **SUPPORTED** (wage drift) / **MISSING** (negotiation) |
| 231 M15–M35 (`2181-12`→`2183-07`) | Council borrows `143M–144M` repeatedly from `ceres-credit`. `USNA` drops `159.3M→84.1M`. `Occator` floors at `1.1M–1.5M`. | Compete for Council debt, repay `380M` Europe line, cut `bank-dividend` to America, tighten credit. | None possible. USNA pays `19M/yr` to Europe forever while draining equity in dividends and write-offs. | **MISSING** |
| 232 W00–W16 (`2180-08`→`12-04`) | `res-0791` pays `600` berth deposit on day 6; `usna` clones seed 231 (`151.3M→164.4M`, `def=36`). | Earn skill XP toward mastery; leave on next ship after paying berth deposit. | Day-6 berth deposit **SUPPORTED** (spent `600`, switched to `steady-living`—never actually booked a ship); skill frozen at `593` by day-off bug. | **SUPPORTED** (deposit) / **MISSING** (departure) |

*(Note: Individual residents taking a 2-day illness, paying down `200` extra on debt when `ambition=="pay-off-debt"`, or borrowing `60` from a neighbor are `SUPPORTED`—they just never fired for `res-3623`.)*

---

## Budget Check (`res-3623` Neha Toumani, Seed 231)

**Observed totals (`s231_weeks.json`):**  
- Start (`2180-08-14`): `money = 1,489`, `deposit = 2,876`, total `4,365`.
- W60 (`2181-10-08`, day `420`): `money = 2,302`, `deposit = 8,332`, total `10,634` (`+6,269` over 420d = **`+447.8/mo`**).
- Y3 (`2183-07-30`, day `1,080`): `money = 5,305`, `deposit = 13,178`, total `18,483` (`+14,118` over 36 mo = **`+392.2/mo`**).

**Monthly itemized breakdown (derived from `engine.py` lines 2541–2633 & 3271–3280; none of this is visible in `api.py`):**

| Line | Early Y1 (`fp=3, wp=12, pp=5, dp=186`) | Late Y1 (`fp=6, wp=12, pp=6, dp=186`) |
|---|---:|---:|
| Gross wage (`26 shifts × 72`, 6/7 days) | `+1,872` | `+1,872` |
| Income tax (`20.9%`, `15/shift × 26`) | `-390` | `-390` |
| Deposit interest (`2% APR` on `2.9k`–`8.3k`) | `+4` | `+13` |
| **Net income** | **`+1,486`** | **`+1,495`** |
| Rent (`outer-rings-terrace`, `18/d × 30`) | `-540` | `-540` |
| Food (`2 meals/d × fp × 30`) | `-180` | `-360` |
| Power (`(pp//2)` every 3d × 10) | `-20` | `-30` |
| Water (`(wp//4)` every 3d × 10) | `-30` | `-30` |
| Long-life drugs (`1/mo × dp`) | `-186` | `-186` |
| Ordinary services (`hh-service`), basic medicine, dependent support, transit | `0` | `0` |
| **Total spending** | **`-956`** | **`-1,146`** |
| **Net saved / month** | **`+530`** | **`+349`** |

*(Matches observed 28-day blocks: `+464` to `+471` at `fp=3` [before `186` drug tick hits], `+417` at `fp=4`, `+357..+366` at `fp=5`, `+305` at `fp=6`.)*

**Do I believe it? No.**
1. `docs/economy-design.md` says the typical worker saves **`+24/mo` (`+289/yr`)**. Neha saves **`+448/mo` (`18.6×` higher)** because individual `Person` objects never pay `household-support` (`~717/mo`), `hh-service` (`~521/mo`), or `basic-medicine`.
2. Long-life drugs are supposed to cost "crazy money" (`docs/history.md`, `docs/economy.md`). Here they cost **`185–186 scrip/mo` (`9.9%` of gross pay)**—half her income tax and a third of her rent.
3. Because individuals bypass the cohort spending rules, by W60 the 5,000 sampled individuals hold `money+dep = 63,148,733` (`12,630/person`, or `18.94B` if naively multiplied by 300 against `4.57B` `ext_reserves`), vs **`2,258/person`** in the cohorts (`5.6×` richer on day 420, **`10.7×`** richer by Year 3).

---

## Faults (Most Serious First)

1. **Both banks are permanently unstaffed (`staff = 0` forever).**
   - **Seeds/Dates:** `231` & `232`, `2180-08-14` through `2183-08-21`.
   - **Numbers:** `usna-finance`: `staff=0`, `openings=16`, `wage=58`. `ceres-credit`: `staff=0`, `openings=17`, `wage=52`. `tools.watch` `odd` flags both at day 0 while `90,172`–`152,679` seek work.
   - **Cause & Repro:** `engine.py` lines `2497`, `2683`, `2782`, `4549` explicitly filter `and not e.is_bank` in hiring/switching/patronage. Repro: `s = Station.new(231, 5000); s.advance(420*1440); [e for e in s.snapshot()['employers'] if e['id']=='usna-finance']`.

2. **Why `usna-finance` actually gets into trouble: miscalibrated opening CAR, dead-weight European credit line, lopsided borrowers, and dividend drain.**
   - **Seeds/Dates:** `231` & `232`, `2180-08-14` → `2183-08-21`.
   - **Numbers (Seed 231):**
     - **Opening (`t=0`):** `calibration_v2.json` line 85 says `rext_share_usna_bps=370` *"Derived so USNA Finance opens at ~14% CAR"*. Actual opening: `CAR = 0.0826` (`eq = 142,749,026`, `loans = 1,727,209,920`, `eu_line = 379,986,182`), vs `ceres-credit` `CAR = 0.1411` (`eq = 512,733,221`, `eu_line = 0`).
     - **Dead-weight EU line:** `379,986,182` never changes for 3 years (`engine.py:2968` only pays interest, never principal), costing `56,997,900` (`19M/yr` at 5% APR) while `ext_res` balloons to `1,788,309,545` (`LCR = 86.9%`, `LDR = 30.5%`). Total `int_out` at `usna-finance` (`91.0M`) **exceeds** `ceres-credit` (`75.3M`) despite being `2.4×` smaller in deposits.
     - **Shrinking earning book:** USNA's loan book collapses `-63.7%` (`1,727.2M → 627.3M`; Seed 232: `-51.9%` to `830.6M`). Its corporate borrowers pay down (`e_debt: 684.5M` at d420 → `247.7M` at d1080) while `ceres-council` borrows solely from `ceres-credit` (`998.9M` at d1080). The only growing USNA asset is struggling cohort debt (`291.3M → 373.3M`).
     - **Write-offs + dividend leak:** Loan shrinkage spikes CAR to `17.29%` at d420, firing `if bank.car() > 0.14` (`engine.py:3144`) to export `bank-dividend` to `america` while eating `142.6M` in write-offs (`1,187` defaults). Equity crashes `170.7M` (d420) → `84.2M` (d1080, **`-50.7%`**). Seed 232 mirrors it: `169.6M → 113.2M` (`139.2M` write-offs, `1,155` defaults).
   - **Repro:** `sim = Simulation.new(231, 5000); sim.advance(1080*1440); sim.banks['usna-finance']` (compare `t=0`, `d=420`, `d=1080`).

3. **Ruined founding share certificates sell for `500–780 scrip` (`4,312%/yr` dividend yield).**
   - **Seeds/Dates:** `231`, `2181-04-11` (`2` for `1,560`), `2181-06-10` (`1` for `660`, `2` for `1,320`), `2181-07-10` (`2` for `1,380`), `2181-08-09` (`3` for `1,800`), `2181-09-08` (`2` for `1,080`), `2181-10-08` (`1` for `500`).
   - **Numbers:** `sale_p = max(500, adv_per_share * 3)` (`engine.py:4350`) prices shares off *water royalty alone* (`~179 scrip/share/yr`), ignoring `family-dividend` (`3.848B / 3 / 60,000 = 21,380 scrip/share/yr`). Total payout is `~21,559 scrip/share/yr` for a `500`-scrip certificate (8-day payback).
   - **Repro:** Advance seed `231` to day `420`, filter `events_since(0, 5000)` for `kind == 'share'`.

4. **Individuals and cohorts run disconnected economies (wealth diverges `5.6×` in 14 months, `10.7×` in 3 years).**
   - **Seeds/Dates:** `231` & `232`, `2181-10-08` (`d=420`) and `2183-07-30` (`d=1080`).
   - **Numbers:** At `d=420`, 5,000 individuals hold `63.15M` (`12,630/person`, `people_dep`: `17.5M` USNA + `45.6M` CC), while `1,496,170` cohort residents hold `3.375B` (`2,256/person`). At `d=1080`, individuals hold `131.0M` (`26,200/person`) vs `2.610B` in cohorts (`~1,772/person`). Also `totals.money_on_station` reports only `ext_reserves` (`4.573B`), leaving no deposit aggregate in `snapshot()`.
   - **Cause & Repro:** `engine.py:2530–2633` never charges individuals `household-support`, `hh-service`, or `basic-medicine`. Compare `sum(p['money']+p['deposit'] for p in ...) / 5000` with cohort average at `d=420`.

5. **Banking clearing fee (`fee_bps = 40`) is completely dead code.**
   - **Seeds/Dates:** `231` & `232`, all dates.
   - **Numbers:** `calibration_v2.json:80` defines `fee_bps = 40` (`0.40%`), yet `fee_income_total = 0` on both banks at `t=0`, `d=420`, and `d=1080`.
   - **Cause & Repro:** `grep fee_income_total methuselah/society/engine.py` returns zero mutations.

6. **`14.0%` of employed individuals can never earn on-the-job skill XP.**
   - **Seed/Date:** `232`, `2180-08-14` → `2180-12-04` (`16` weeks).
   - **Numbers:** `res-0791` Karthik Das (`idx = 790`, `idx % 7 == 6`, `days_mask = 0b111111`) stayed at `brokerage-and-escrow: 593` for 112 days. Because `2180-08-14` is Monday (`weekday() == 0`) and `slot = self.day % 7`, every worker with `idx % 7 == 6` and Sunday off hits their weekly XP check (`engine.py:2551`) only on their day off: **`626 / 4,470` (`14.0%`)** employed residents on seed 232 are permanently frozen.
   - **Repro:** Advance seed `232` 16 weeks; inspect `s.person('res-0791')['skills']`.

7. **Zero visibility into `3,800+` defaults, plus misleading individual message text.**
   - **Seeds/Dates:** `231` (`defaults`: `0 → 36 → 90 → 135 → 180 → 247 → 878` at d420, `3,959` at d1080); `232` (`3,843` at d1080).
   - **Numbers:** Zero `default` events emitted over 3 years (`events_since`). Individual message `res-0332`: `"Missed interest payment (0/2) to USNA Finance Branch; credit fell to 86."` (`0/2` means `0` of `2` scrip paid, reads like strike count `0/2`).
   - **Repro:** Check `s.snapshot()['totals']['defaults']` vs `[e for e in s.events_since(0, 50000) if 'default' in e['text'].lower()]` (returns `[]`).

8. **Individual credit & arrears edge cases.**
   - **Seed/Date:** `231`, `2180-09-13` (d30) → `2181-10-08` (d420).
   - **Numbers:** `res-0332` Sana Subramanian missed interest on d30, got downgraded to Deck 3 on d34, then saved `1,428 + 13,105 = 14,533` scrip by d420 while still carrying `204` delinquent debt at `credit_score = 78`. Rent (`engine.py:2588`), power, and water (`2595–2598`) do not pull from `p.deposit` (unlike food at `2567`), forcing false arrears whenever pocket cash dips below `cushion`. And `credit_score` never recovers until debt hits `0` (`engine.py:3097`).
   - **Repro:** Advance seed `231` 420 days; inspect `s.person('res-0332')`.

9. **Silent proxy expiry resets vote tallies.**
   - **Seed/Date:** `231`, `2181-09-08` → `2181-10-08`.
   - **Numbers:** `EV[votes]` logs `"shifted from 10,205 to 11,053"` on `2181-09-08`, then `"shifted from 10,207 to 11,057"` on `2181-10-08`. The `846`-vote expiry drop (`self.day + 365`, granted `2180-09-13`) is never reported.
   - **Repro:** Filter seed `231` events through day `430` for `kind == 'votes'`.

10. **Minor state/calibration defects spotted in play:**
    - `res-3623` (`231`): `ambition = 'move-up-ring'` already in `outer-rings-terrace` (dead forever); `sibling` tie `res-3644` is age `32` (14 years younger, different surname, one-way).
    - `wanjiru-counter` (`231`, d420): `status='failed'`, `cash=8,930`, yet `openings=2`.
    - `claims-houses` (`231`, d420): shed `8,902` jobs (`58,618 → 49,716`), lowered hiring wage `72 → 64`, listed `openings=151`, while incumbent `res-3623` stayed at `72`.
    - Monthly clustering: `share`, `votes`, `business`, `games`, `death`, `equipment` all fire on the exact same 30-day tick (`09-13, 10-13, 11-12, ...`).
    - All `2,041` starting debtors on seed `231` (`2,073` on `232`) owe the exact magic number `420` at `credit_score = 100`.
    - Seeds `231` and `232` produce near-identical macro trajectories (`usna` `150.9M` vs `151.3M` at d30; `defaults` `36` vs `36` at d90; `3,959` vs `3,843` at d1080).

---

## Missing Choices (Ranked)

1. **Credit underwriting & lending desk (Banker core loop):** Approve/deny/price individual, business, and Council loans by collateral, DSCR, credit score, and sector risk; view full bank balance sheet (`CAR`, `LDR`, `LCR`, `eu_line`, `writeoffs`, borrower list, arrears aging).
2. **Treasury & liability management:** Repay or draw down the `europe_credit_line`, retain earnings vs pay `bank-dividend` to America, and compete with `ceres-credit` for `ceres-council` refinancing and corporate deposits.
3. **Workout, covenants & restructuring:** Restructure distressed firms (`Occator`, `Wanjiru's Counter`, `Emeka Bot Rentals`, `Ceres Shipping Lines`) early—extend maturity, convert debt to equity/voting proxies, or foreclose cleanly before defaults cascade.
4. **Bank staffing & branch careers:** Let residents get hired at `usna-finance` and `ceres-credit`, climb to loan officer/branch manager, earn commissions, and build client ties.
5. **Founding-share market & escrow lending:** Quote real bids/asks on founding certificates and collateralized share loans instead of hardcoding `500`-scrip fire sales; let individuals own and pledge shares.
6. **Personal financial agency:** Switch banks, pay off delinquent debt automatically from savings, negotiate wages/switch employers deliberately, buy insurance/drugs, and actually board a ship after paying the `600`-scrip berth deposit.
7. **Itemized monthly statement:** Expose wages, tax, rent, food, power, water, drugs, dependent support, and interest in `person()` and `tools.watch`.

---

## Exploits Found

### Smartest Legal Routes
1. **Buy ruined founding certificates at `500–780 scrip` (`engine.py:4350`):** Advance to `2181-04`..`10` as cohorts slip below `-150` net/person. Buy certificates priced off water royalty alone (`500 scrip`) while collecting `family-dividend` + `water-royalty` (`~21,559 scrip/share/yr` = **`4,312%` annual return**, **8-day payback**) plus a permanent Council vote.
2. **Ride the un-taxed individual sandbox (`engine.py:2530–2633`):** Take any `claims-houses` / `outer-rings-terrace` desk job (`72/shift`). You skip `household-support`, `hh-service`, and `basic-medicine`, bank `+448/mo` safely at `2% APR`, and never face layoffs when hiring wage cuts to `64`.
3. **Collect risk-free deposit arbitrage from `usna-finance`:** Because `europe_credit_line` has zero repayment requirement and `ext_res` is `86.9%` of deposits, depositors enjoy guaranteed `2% APR` while the branch absorbs write-offs and `19M/yr` European interest drag.

### Crooked Routes (No Counterplay)
1. **Strip `usna-finance` to America via `CAR > 14%` dividend trigger (`engine.py:3144`):** Let healthy corporate borrowers repay (`loans` shrinks `1.73B → 0.99B`). Do zero new lending. As `CAR` mechanically spikes to `17.29%`—even while `defaults` and `eu_line` bleed the branch—`bank-dividend` legally wires excess equity straight out to `america` with zero regulator, Council, or depositor clawback.
2. **Capture Council votes on the cheap via quiet-time proxy advances (`engine.py:4323–4345`):** Advance `max(60, per_share * 10)` (`~220 scrip/share/yr`) to checked-out cohorts (while keeping water royalties low so `sale_p` stays near `500`), locking in `11,057` votes (`18.4%` of all `60,000` founding shares) in 14 months with zero investigation or counter-bid.
3. **Free clearing arbitrage (`fee_bps = 40` dead):** Route unlimited cross-bank/off-station transfers at `0.00%` effective fee; neither bank collects clearing revenue.
4. **Ignore credit score with zero ongoing cost:** An individual who defaults or misses interest (`res-0332`, `cs=78`) still collects full wages, holds `14,533` in bank deposits, and pays zero penalty interest.

---

## One Change I Would Make First

Fix **`usna-finance`'s balance sheet and unfreeze banking operations as one cohesive pass**: let banks actually hire staff (remove `not e.is_bank` from hiring), correct `rext_share_usna_bps` so USNA opens at its intended `~14%` CAR instead of `8.26%`, allow paying down `europe_credit_line` and competing for `ceres-council` lending, wire `fee_bps`, and emit real default/restructure events attributed by borrower and bank. Until the bank exists as a staffed, visible, controllable institution—and founding shares stop selling for 8 days of wages—nobody can actually play the banker.
