# Playtest: Single Parent on the Old Company Decks

- **Role:** A single parent on the Old Company Decks with a low wage, children, rising food and rent, and one illness away from trouble.
- **Seeds:** `215` (primary, 28 weeks / 196 days: `2180-08-14` to `2181-02-26`), `216` (secondary, 14 weeks / 98 days: `2180-08-14` to `2180-11-20`).
- **Engine baseline:** `Station.new(seed, 5000)` on default `calibration_v2.json`. Engine source was read only after both play sessions finished.

---

## The Story (Seed 215, `res-2253` — Wambui Vogel)

On 14 August 2180, Wambui Vogel was twenty-seven, single, and living in a bunk on Old Company Decks, Deck 3. She worked six days a week at Ring Retail & Cafes in Inner Rings Commons for 50 scrip a shift, carried a 420-scrip loan with USNA Finance Branch, held 319 scrip in cash and 357 in deposit, and started at 79 health. Her only tie on Ceres was a Deck 3 neighbor, Shruti Mbeki, who worked the same 50-scrip counter job.

Nothing broke Wambui's routine for the next six months. In the first week, vat food fell from 4 to 3 scrip a meal and stayed there until February. Her health climbed one point a day without a clinic visit and hit 100 on 4 September. On 3 September—twenty days in—Shruti Mbeki upgraded all the way from Deck 3 to Outer Rings Terrace on the exact same 50-scrip wage, leaving Wambui behind. On 13 September, USNA Finance deducted 2 scrip in interest and 23 scrip in principal. Five days later, Ring Retail & Cafes cut more than two thousand staff and lowered its posted wage to 49 scrip, while Wambui kept her 50.

Every seventh day from mid-September onward, Wambui swept roughly 150 scrip of surplus cash into her deposit account, leaving her USNA debt to trickle down by 17 to 23 scrip a month. Across Ceres, unemployment climbed from 90,188 to 120,337, loan defaults rose from 0 to 179, proxied founding votes passed 5,000, and great houses sponsored processions and regattas. None of it reached Wambui. She never fell sick, never missed a meal, never fell behind on rent, never changed jobs, never moved rings, and logged zero personal choices.

By 26 February 2181, Wambui still slept on Deck 3, still owed 301 scrip to USNA Finance, had raised her galley-craft from 453 to 509, and sat on 1,121 scrip in cash and 4,013 in deposit—a net worth of 4,833 scrip, nearly nineteen times what she began with.

*(329 words. Every fact above occurred directly in Seed 215.)*

---

## Starting Characters & How They Fall Short of the Role

No individual in the 5,000-resident sample on Seed 215 or Seed 216 actually fits the role:

- **Zero children at game start:** Across all 5,000 individuals on both seeds, `min(age) == 18` (`under_18 = 0`). Zero generated individuals have `child` or `dependent` ties. The only written parents are `meera-bhatt` (47, Inner Rings Commons, 66/shift at Port Office, 820 cash, 0 debt, adult 19-year-old employed son `tunde-bhatt` living separately) and `leocadia-nwosu` (41, Middle Rings Plaza, unemployed copy, estranged 22-year-old daughter `naomi-keller`). Dependents exist only in macro cohort buckets (`trade="dependent"`), not in playable individual households.
- **Double liquidity cushion:** Every generated Deck resident starts with `money` in `300–660` **and** `deposit` in `300–600` (at least `600+` scrip liquid).
- **No frail or vulnerable health:** Global minimum starting health across all 5,000 individuals is `78/100`.
- **Uniform starting debt:** Every indebted individual on both seeds (`2,088/5,000` on 215; `2,135/5,000` on 216) starts with the exact same debt of `420` scrip.

### Chosen Nearest Matches

| Field | Seed 215: `res-2253` Wambui Vogel | Seed 216: `res-2453` Ines Traore |
|---|---|---|
| Age / Home | 27 / `old-company-decks-3` | 36 / `old-company-decks-3` |
| Employer / Wage | `retail-guild` / `50` scrip/shift (lowest generated wage) | `retail-guild` / `50` scrip/shift |
| Cash / Deposit / Debt (Net) | `319` / `357` / `420` (`usna-finance`) → **`256`** | `301` / `328` / `420` (`usna-finance`) → **`209`** |
| Health / Credit / Arrears | `79` / `100` / `0` | `86` / `100` / `0` |
| Ambition / Skills | `steady-living` / `galley-craft: 453` | `steady-living` / `galley-craft: 610` |
| Ties (all one-way) | `neighbor` `res-2254` Shruti Mbeki (trust 34) | `neighbor` `res-2458` Farhan Bwalya (36), `colleague` `res-2457` Sefu Desta (26) |

*(Note: `amara-ndiaye` earns 40/shift on Deck 1, but she is a 50% business owner of `amara-couriers` with `0` debt and `92` health; `deck-housing` posts 36/shift with `0` staff at `t=0`. Both Wambui and Ines were roleplayed as supporting children on Deck 3.)*

---

## Three Best Moments & Three Dullest Stretches

### Three Best Moments
1. **2180-09-03 (Seed 215, Day 20) — Neighbor's surreal jump to Outer Rings Terrace:** Checking on Wambui's only tie, `res-2254` Shruti Mbeki, revealed she had vaulted from Old Company Decks to Middle Rings Plaza (Day 13) and then Outer Rings Terrace (Day 20) on the exact same 50/shift retail wage—and kept saving +60/week there. Entertaining as a discovery, devastating as a realism bug.
2. **2180-09-18 (Seed 215, Day 35) — Station-wide hiring wave and retail cuts:** `retail-guild` shed 2,062 staff (`87,153 → 85,091`) and dropped its wage `50 → 49`, while `ceres-council` (68), `clinic-spinning-ward` (67), `port-office` (66), and `ceres-vats` (57) opened hundreds of seats and station job-seekers jumped `90,188 → 109,447`. For one week the macro station felt alive and reactive, even though Wambui stayed frozen.
3. **2180-11-12 (Seed 215, Day 90) — First defaults, house games, and Tunde's loyalty:** Elsewhere in the same run, `Seko Factor` sponsored a 986,849-scrip memory vigil (2,193 temp jobs), station defaults ticked from `0 → 36`, and `tunde-bhatt` logged `"Saved 2,480 scrip for a berth, but stayed on Ceres for Meera Bhatt (mother)"`—proof that the tie/choice layer *can* produce human moments when not blocked by `steady-living`.

### Three Dullest Stretches
1. **2180-09-18 to 2181-01-29 (Seed 215, Weeks 6–24 — 19 consecutive weeks / 133 days):** Pure metronome. Every single week produced `+31, +31, +26, +31, deposit sweep (~160), -9/-14, +31`, `health=100`, `food=3`, `power=5`, `recent_choices=[]`, zero contact with any human being. Even the house events on `2180-11-12` and `2181-01-11` never reached her.
2. **2180-08-14 to 2180-09-11 (Seed 215, Weeks 1–4 — 28 days):** Supposed to be the tense opening month of a parent one illness away from ruin; instead, food dropped `4 → 3`, health healed `79 → 100` for free, cash tripled (`319 → 966`), and zero events or choices fired.
3. **2180-09-18 to 2180-11-20 (Seed 216, Weeks 6–14 — 9 consecutive weeks / 63 days):** An almost byte-for-byte replay of Seed 215 (`food=3`, `med_sav=1185` on `2180-10-09` on *both* seeds, identical `+31/+26/-9` daily cadence, `recent_choices=[]`, wealth climbing to `2,855` while sitting on Deck 3).

---

## Weekly Play Logs & Decision Audit

Decision tags: **SUPPORTED** (world models it), **MISSING** (should be possible), **IMPOSSIBLE** (and rightly so).

### Seed 215 — Wambui Vogel (`res-2253`), 28 Weeks (`2180-08-14` → `2181-02-26`)

| Week / End Date | Knows & Pressures | Wants & Player Decisions | Simulation Did & Result |
|---|---|---|---|
| **W1** `2180-08-21` | `319→472` cash, `357` dep, `420` USNA debt, `hp 79→86`; `food 4→3`, `pwr 5→6`. `usna-finance` has 16 open seats at 58. Pressure: low-g Deck 3 for kids, 420 debt, fear of illness. | 1. Pay off 420 USNA debt from cash (**SUPPORTED** only if `ambition=="pay-off-debt"`, **MISSING** for everyone else). 2. Apply to `usna-finance` 58 (**IMPOSSIBLE**—banks have `is_bank=True` and never hire!). 3. Swap childcare shifts with neighbor `res-2254` (**MISSING**). | Kept working `retail-guild` 50; saved `+153` in 7 days; auto-healed `+7` hp for free; `0` choices. |
| **W2** `2180-08-28` | `637` cash, `357` dep, `420` debt, `hp 93`, `food=3, pwr=5`. 24h trace shows leisure loops Deck 3 ↔ Docks Concourse every 2h, zero home/child/neighbor time. | 1. Prepay 420 debt (**MISSING** for `steady-living`). 2. Enroll in evening trade study (**SUPPORTED** only for `learn-trade`, **MISSING** for others). 3. Budget for Month 1 rent (**MISSING**—rent is silently 3/day). | Saved `+165` more (`637` cash); `galley-craft 455→457`; `0` choices. |
| **W3** `2180-09-04` | `799` cash, `357` dep (`1,156` liquid), `420` debt, `hp=100` (maxed!). Neighbor `res-2254` just moved to Outer Rings Terrace (`2180-09-03`). | 1. Pay off 420 loan before Month 1 interest (**MISSING**). 2. Move kids off low-g Deck 3 to Inner/Middle Ring (**SUPPORTED** only for `move-up-ring`, **MISSING** for others). | Saved `+162`; `hp` capped at `100`; stayed on Deck 3; `0` choices. |
| **W4** `2180-09-11` | `966` cash, `357` dep (`1,323` liquid), `420` debt. Month 1 settlement in 2 days. | 1. Hold cash to absorb Month 1 bills (**SUPPORTED** passively). 2. Clear 420 debt at settlement (**MISSING**). | Saved `+167`; `galley-craft 459→461`; `0` choices. |
| **W5** `2180-09-18` | Month 1 settled (`2180-09-13`): only `-2` interest and `-23` principal (`debt 420→397`); NO monthly rent hit! `retail-guild` cut 2,062 staff & wage `50→49`. `ceres-vats` (57, 122 seats) & `ceres-council` (68, 95 seats) hiring. `seeking` jumped `90k→109k`. | 1. Apply to `ceres-vats` (57, uses `galley-craft`) or `ceres-council` (68) (**SUPPORTED** via random 0.8%/wk switch, **MISSING** deliberate application). 2. Pay off 397 USNA debt instead of depositing at 2% (**MISSING**). 3. Move to Middle Rings near `ceres-academy` (**MISSING** for `steady-living`). | Swept `95` cash into 2% deposit (`dep 357→452`) while keeping 8.5% debt (`397`); kept `50`/shift despite employer cutting to `49`; `0` choices. |
| **W6–W8** `2180-09-25` → `2180-10-09` | Liquid climbs `1,627 → 1,794 → 1,961` (now 1.65× station median `1,185`). `food=3, pwr=5, wtr=12, med=13`. Zero local pressure. | 1. Pay off 397 debt (**MISSING**). 2. Move up to Middle Rings Plaza (**MISSING** for `steady-living`). 3. Apply to `ceres-vats` / `ceres-council` (**MISSING** deliberate search). 4. Put kids in `ceres-academy` (**MISSING**). | Swept `119`, `135`, `144` into deposit (`dep 452→850`); `galley-craft 463→469`; `0` choices across 3 weeks. |
| **W9** `2180-10-16` | Month 2 settled (`2180-10-13`): `debt 397→375`. Huge hiring wave opens at `occator-refinery` (76), `ceres-power` (74), `repair-yard` (73, 205 seats), `ishaan-air-plant` (72). `seeking` hits `114,257`. | 1. Quit & apply to `ceres-vats` (57) or `repair-yard` (73) (**SUPPORTED** if quitting; see Exploit #1—zero skill check!). 2. Clear `375` debt (**MISSING**). 3. Move off Deck 3 (**MISSING** for `steady-living`). | Swept `144` into deposit (`dep 994`, liquid `2,100`); ignored all 205+ higher-paying openings; `0` choices. |
| **W10–W12** `2180-10-23` → `2180-11-06` | Liquid climbs `2,267 → 2,434 → 2,596`. Prices frozen (`food=3, pwr=5, wtr=12, med=13`). | 1. Pay off `375` debt (**MISSING**). 2. Upgrade housing (**MISSING**). 3. Ask for a merit raise (`galley-craft 477`) (**SUPPORTED** at 0.6%/wk chance, **MISSING** player ask). | Swept `152, 155, 159` into deposit (`dep 1,460`); `galley-craft 471→477`; `0` choices. |
| **W13** `2180-11-13` | Month 3 (`2180-11-12`): `debt 375→355`, station `defaults 0→36`, `Seko Factor` sponsors memory vigil (`2,193` temp jobs). Liquid `2,743`. | 1. Take a temp shift at the Seko Factor vigil for extra cash (**MISSING**). 2. Clear `355` debt & upgrade ring (**MISSING**). | Swept `162` into deposit (`dep 1,622`); no temp shift or attendance; `0` choices. |
| **W14–W17** `2180-11-20` → `2180-12-11` | Liquid climbs `2,910 → 3,072 → 3,239 → 3,406`. Still zero illness, zero events. | 1. Clear `355` debt (**MISSING**). 2. Move to Middle Rings / Outer Rings (**MISSING**). 3. Pool savings or borrow to open a broth stall (**MISSING**—auto-founder requires `13,000` savings and `0` business loans exist for startups). | Swept `155, 159, 162, 162` into deposit (`dep 2,260`); `galley-craft 479→487`; `0` choices. |
| **W18** `2180-12-18` | Month 4 (`2180-12-12`): `debt 355→336`, `defaults 36→90`, `med 13→14`, `seeking 115,434`. Liquid `3,550`. | 1. Buy/stock basic medicine while cheap (**MISSING**). 2. Clear `336` debt & move up (**MISSING**). | Swept `157` into deposit (`dep 2,417`); bought `0` basic medicine; `0` choices. |
| **W19–W21** `2180-12-25` → `2181-01-08` | Liquid climbs `3,717 → 3,884 → 4,046` (`wtr 12→13`). Zero personal events. | 1. Clear `336` debt (**MISSING**). 2. Upgrade ring & apply for 70+ shift (**MISSING**). 3. Form community/parent co-op on Deck 3 (**MISSING**). | Swept `161, 161, 163` into deposit (`dep 2,902`); `galley-craft 489→495`; `0` choices. |
| **W22** `2181-01-15` | Month 5 (`2181-01-11`): `debt 336→318`, `defaults 90→135`, `seeking 117,174`. Two house events (`5,291` temp jobs). Liquid `4,197`. | 1. Take house event temp shift (**MISSING**). 2. Clear `318` debt & move up (**MISSING**). | Swept `159` into deposit (`dep 3,061`); `0` choices. |
| **W23–W25** `2181-01-22` → `2181-02-05` | `galley-craft` crosses `500` (`503`). On `2181-02-05`, `food` finally returns `3→4` (still equal to Day 0!). Liquid `4,693`. | 1. Ask for promotion at skill 500+ (**MISSING**). 2. Clear `318` debt & move to Middle Rings (**MISSING**). | Swept `160, 162, 164` into deposit (`dep 3,547`); `0` choices. |
| **W26–W28** `2181-02-12` → `2181-02-26` | Month 6 (`2181-02-10`): `debt 318→301`, `defaults 135→179`, `med 14→15→16`, `seeking 120,337`. Liquid hits **`5,134`** (`1,121` cash + `4,013` dep), net worth **`4,833`**. | 1. Clear final `301` debt (**MISSING**). 2. Move off Deck 3 (**MISSING**). 3. Switch to `ceres-vats` / `repair-yard` or start food stall (**MISSING**). | Swept `160, 153, 153` into deposit (`dep 4,013`); `galley-craft 505→509`; `hp=100`; **`0` total choices in 196 days**. |

### Seed 216 — Ines Traore (`res-2453`), 14 Weeks (`2180-08-14` → `2180-11-20`)

| Week / End Date | Knows & Pressures | Wants & Player Decisions | Simulation Did & Result |
|---|---|---|---|
| **W1** `2180-08-21` | `301→454` cash, `328` dep, `420` USNA debt, `hp 86→93`, `galley-craft 611`; `food 4→3`, `med 14→13`. Ties `res-2458` & `res-2457` are one-way. | 1. Prepay `420` debt (**MISSING** for `steady-living`). 2. Leverage `galley-craft 611` for a raise or supervisor post (**MISSING** deliberate ask). 3. Ask colleague `res-2457` for childcare/job lead (**MISSING**). | Saved `+153`, auto-healed `+7` hp, `0` choices. |
| **W2–W4** `2180-08-28` → `2180-09-11` | `pwr` oscillates `5→6→5→6`, `food=3`, `hp=100`. Cash hits `947` (`1,275` liquid). Neighbor `res-2458` (`pay-off-debt`) paid down `400` extra on his loan in 2 weeks! | 1. Copy neighbor Farhan and pay off `420` USNA debt (**MISSING** for `steady-living`). 2. Move off Deck 3 (**MISSING**). | Saved `+493` over 3 weeks (`947` cash); paid `0` extra debt; `0` choices. |
| **W5–W8** `2180-09-18` → `2180-10-09` | Month 1 (`2180-09-13`): `debt 420→397`; `seeking 90k→109k`; `med_sav=1185` on `2180-10-09` (identical to Seed 215!). Neighbor `res-2458` cleared debt (Day 42) and paid 600-scrip berth deposit (Day 56). | 1. Clear `397` debt (**MISSING**). 2. Move up to Middle Rings (**MISSING**). 3. Apply to open higher-wage seats (**MISSING** deliberate search). | Swept `114, 131, 141` into deposit (`dep 714`, liquid `1,908`); `galley-craft 615→618`; `0` choices. |
| **W9–W14** `2180-10-16` → `2180-11-20` | Month 2 (`2180-10-13`, `debt 397→375`) and Month 3 (`2180-11-12`, `debt 375→355`, `defaults 0→36`). Two house events (`Okafor Factor`, `Rahman Line`). Liquid hits **`2,855`** (`1,220` cash + `1,635` dep), net **`2,500`** (12× start). | 1. Clear `355` debt (**MISSING**). 2. Move off Deck 3 (**MISSING**). 3. Apply to 66–76/shift openings or launch broth stall (**MISSING**). 4. Join house temp shifts (**MISSING**). | Swept `150, 148, 152, 157, 160, 154` into deposit (`dep 1,635`); `galley-craft 619→624`; `hp=100`; **`0` total choices in 98 days**. |

---

## Budget Check (Seed 215, Month 1: `2180-08-14` → `2180-09-13`)

Exact ledger transfers for `res-2253` Wambui Vogel (`retail-guild`, `50`/shift, `old-company-decks-3`) over 30 days, compared directly against the macro cohort in the **exact same ring, employer, and wage** (`company-decks|retail|young|poor|0`):

| Line Item (30 Days) | Wambui Vogel (`res-2253`, Individual) | Cohort Retail Worker (`company-decks`, young/poor) |
|---|---:|---:|
| Gross Payroll (26 shifts × 50) | `+1,300` | `~+1,300` |
| Income Tax (~20% of payroll) | `-260` | `~-260` |
| Food (2 meals/day; 7d @ 4, 23d @ 3) | `-194` | `-194` |
| Rent (`old-company-decks-3`, 3/day × 30) | `-90` | `-90` |
| Power (`pwb = price//2` every 3 days) | `-22` | `~-22` |
| Water (`wtb = price//4` every 3 days) | `-30` | `~-30` |
| Loan Interest (USNA Finance, 8.5% APR on 420) | `-2` | `~-3` |
| Loan Principal (`debt // 18` individual; `// 24` cohort) | `-23` *(net-worth neutral)* | `~-20` |
| **Household Support for Dependents (`household-support`)** | **`0`** | **`~-320`** |
| **Urban Services (`hh-service`: retail, clothes, transit, comms, schools, clinic visits, culture)** | **`0`** | **`~-315`** |
| **Basic European Medicine (`basic-medicine`)** | **`0`** | **`~-4.5`** |
| **30-Day Cash+Deposit Change / Net Worth Change** | **`+679` liquid / `+702` net (+54.0% of gross!)** | **`+67.4` net (and `-108.6` over 6 months!)** |
| **6-Month Net Worth (`2181-02-10`, Day 180)** | **`+4,514` (Δ `+4,258`)** | **`-108.6` (Δ `-108.6`)** |

**Do I believe this budget? No—not for a second.**
`data/society/calibration_v2.json` explicitly inflated wages (`"Scaled for 1 earner supporting ~1.72 residents incl. dependents"`) and slashed Deck 3 rent to `3`/day (`"Per-resident share of a shared family bunk/flat"`) so the **cohort** economy would close. Then `_run_residents_day` gave individual residents the inflated dependent-supporting wage and the divided-down per-capita rent while charging them **`0` for dependents, `0` for urban services (`hh-service`), and `0` for monthly basic medicine**. In the macro cohorts, a poor young Deck retail worker actually slides into negative net worth (`-108.6` by Month 6). In the individual simulation that a player lives, the exact same worker saves **54% of gross pay** (`+702/month`), spends only `6.9%` of gross pay on rent (`90/1,300`), and accumulates `4,833` net worth in 6.4 months.

---

## Faults (Most Serious First)

### 1. Individual residents bypass half the economy (`household-support`, `hh-service`, `basic-medicine`, `p.dependents`)
- **Seeds / Dates:** Seed `215` (`2180-08-14` → `2181-02-10`, Day 180; Day 365 `2181-08-14`), Seed `216` (`2180-08-14` → `2180-11-20`).
- **Exact numbers:** `res-2253` (`50`/shift, Deck 3) goes from `net +256` to **`+4,514`** at Day 180 (`+702/mo`), while cohort `company-decks|retail|young|poor|0` goes `0.0 → -108.6` and `young|modest|0` goes `540.0 → 283.8`. At Day 196 on Seed 215, **`0` of `5,000` individuals have `rent_arrears > 0`**. At Day 365 on Seed 215, **10 out of the 10 richest generated individuals on Ceres live on `old-company-decks-3`** (`15,244` to `23,329` wealth), because Deck 3 is a 3/day service-free money printer.
- **Root cause:** `_run_v2_cohorts_day` (`engine.py:2337-2472`) deducts `household-support` and `hh-service`, and `_run_monthly_drugs_and_health` (`engine.py:3293-3300`) deducts `basic-medicine` for cohorts only. `_run_residents_day` (`engine.py:2474-2633`) deducts none of them until `money + deposit > 15,000`.
- **Reproduce:** Run `Station.new(215, 5000)`, advance `180 * 1440`, compare `s.person("res-2253")` (`money=1108, deposit=3707, debt=301`) with `sim.cohorts["company-decks|retail|young|poor|0"]` (`net/person=-108.6`) and count `[p for p in snap["people"] if s.person(p["id"])["rent_arrears"] > 0]` (`0`).

### 2. Zero children exist in the individual population at start, and `p.dependents` is write-only dead state
- **Seeds / Dates:** Seeds `215` & `216` (`2180-08-14`), Seed `215` Day 28 (`2180-09-11`).
- **Exact numbers:** `0` residents under age 18 out of `5,000` at `t=0` (`min age = 18`). Only partnered individuals can spawn a dependent (`engine.py:2843`). On Seed 215 Day 28 (`2180-09-11`), `res-1639` (Ife Okafor) logs `"Had a child with Petra Bose (now 1 dependent(s) in household)"`—incrementing `p.dependents` to `1`. Yet `p.dependents` is **never read anywhere in `_run_residents_day` or `Station.person()`** (cost = `0` scrip/day; Ife finishes Day 196 with `5,502` liquid), and co-parent `res-1641` (Petra Bose) has no tie to `res-1639` and no mention of the child.
- **Reproduce:** `s = Station.new(215, 5000)`; verify `min(s.person(p["id"])["age"] for p in s.snapshot()["people"]) == 18`. Advance `196 * 1440` and inspect `s.person("res-1639")` vs `s.person("res-1641")`.

### 3. Outer Rings Terrace is overrun by minimum-wage workers
- **Seed / Dates:** Seed `215`, `2180-09-03` (Day 20) through `2181-02-26` (Day 196).
- **Exact numbers:** `outer-rings-terrace` jumps from **`377`** individuals at `t=0` to **`1,334`** at Day 196 (`3.54×`). **`212` workers earning `<= 52`/shift** live in Outer Rings Terrace with `2,000–4,600` scrip saved (`res-2254` Shruti Mbeki moved there on Day 20 at `50`/shift and saved `+60/wk` to `2,816` total; `res-0146` Nuru Okafor at `50`/shift holds `4,593`; 19-year-old dock loader `tunde-bhatt` at `54`/shift upgraded from Deck 3 to Outer Rings Terrace between Days 97–111 while his `66`/shift mother stayed in Inner Rings).
- **Root cause:** `_pursue_ambition` (`engine.py:2652`) upgrades rings when `p.wage >= nr + 14 and (p.money + p.deposit) >= nr * 50`. With v2 per-capita Outer rent `nr = 18`, the threshold is `wage >= 32` (every employed worker on Ceres!) and `wealth >= 900` (5 weeks of Deck 3 savings).
- **Reproduce:** Advance `Station.new(215, 5000)` `196 * 1440`; count `home == "outer-rings-terrace"` (`1,334`) and `wage <= 52` (`212`); inspect `s.person("res-2254")` and `s.person("tunde-bhatt")`.

### 4. Deposit-shield loophole: infinite free rent, free utilities, free clinic recovery, and 50% bank loan write-offs while holding thousands at the same bank
- **Seed / Dates:** Seed `215`, `2180-08-14` → `2180-11-22` (Day 100; default on Day 90 `2180-11-12`).
- **Exact numbers:** Sweeping `res-2253`'s `money` into `deposit` after payroll/tax and deposit-interest (leaving `money = 0`) yields over 100 days: `rent = 0`, `power-bill = 0`, `water-buy = 0`, `loan-interest = 0`, `missed_meals = 0`, `health = 100`, `deposit = 3,512`. On `2180-11-12` (Day 90), USNA Finance writes off **`210` scrip (50% of debt)** while holding `3,512` of Wambui's own deposit and paying her 2% interest on it. `sim.check_invariants()` passes.
- **Root cause:** `_get_spendable` (`engine.py:888`) checks only `p.money` (never `p.deposit`), whereas food (`engine.py:2557`) auto-pulls from `p.deposit`. `_evict_or_downgrade` (`engine.py:2640-2644`) resets `rent_arrears = 0` on `old-company-decks-1` with no eviction or wage/deposit garnishment.
- **Reproduce:** On `Simulation.new(215, 5000)`, sweep `p.money → p.deposit` for `res-2253` after `income-tax` and `deposit-interest`, advance `100 * 1440`, inspect `p.deposit` (`3512`), `p.debt` (`210`), and `p.choices`.

### 5. Zero skill, certificate, or patronage checks on hiring
- **Seed / Dates:** Seed `215`, `2180-10-16` (Day 63) → `2180-10-17` (Day 64).
- **Exact numbers:** `res-2253` (`galley-craft: 471`, `life-support: 0`, `certs: []`) quits `retail-guild` (`50`/shift) on Day 63. On Day 64, `ceres-power` (**Ceres Solar & Fusion**) hires her at **`74`/shift** (+48% raise), generating **`+1,215`/month** net surplus while staying on Deck 3.
- **Root cause:** `_run_labor_market` (`engine.py:4545-4561`) assigns every seeking individual directly to `open_emps[0]` (highest wage) with zero skill, certificate, or tie check.
- **Reproduce:** Advance `Simulation.new(215, 5000)` `63 * 1440`, clear `res-2253`'s employer and set `seeking = True`, advance `1440`, inspect `sim.people["res-2253"].employer` (`ceres-power`, `wage=74`).

### 6. Static `ambition` tag traps `steady-living` residents in 0-choice stasis and irrational debt
- **Seeds / Dates:** Seed `215` (`2180-08-14` → `2181-02-26`), Seed `216` (`2180-08-14` → `2180-11-20`).
- **Exact numbers:** `res-2253` (196 days) and `res-2453` (98 days) both record **`0` choices**. Across Seed 215 at Day 196, **`497/5,000` residents (`9.9%`) have `0` choices**. Both Wambui and Ines shovel `~155/wk` into a 2% deposit (`4,013` on Wambui) while leaving an 8.5% USNA loan (`301` left) unpaid, because extra loan repayment (`engine.py:2752`) runs only for `ambition == "pay-off-debt"`, housing upgrades (`engine.py:2647`) only for `move-up-ring`, and evening training (`engine.py:2656`) only for `learn-trade`.
- **Reproduce:** Advance `Station.new(215, 5000)` `196 * 1440`; check `len(s.person("res-2253")["recent_choices"]) == 0` while `deposit == 4013` and `debt == 301`.

### 7. Illness cannot threaten a low-wage Deck worker, and health auto-regenerates +1/day for free
- **Seed / Dates:** Seed `215`, `2180-08-14` → `2181-02-26`.
- **Exact numbers:** Wambui rises `health 79 → 100` in 21 days (`2180-09-04`) with `0` medical spend (`engine.py:2568`). `amara-ndiaye` (`40`/shift, lowest active wage on the Decks) falls ill twice (Day 26: 2 days off; Day 110: 3 days off), paying `25`/sick day (`125` total) plus `200` lost wages, and still ends Day 196 with **`3,420` liquid** (`1,125` cash + `2,295` dep), `0` arrears, and `100` health. Even with `0` cash, unpaid sick days still heal `+5` health/day (`engine.py:2508`).
- **Reproduce:** Advance `Station.new(215, 5000)` `196 * 1440`; inspect `s.person("amara-ndiaye")`.

### 8. One-way generated ties, stale `"neighbor"` labels, and broken wage/leisure details
- **Seeds / Dates:** Seeds `215` & `216`, `2180-08-14` → `2181-02-26`.
- **Exact numbers:**
  - Generated ties (`engine.py:720-738`) link `j → (j+1)%n` one-way only: `res-2253` lists `res-2254` (`neighbor`), `res-2254` does not list `res-2253`; `res-1639` has a child with `res-1641`, who does not list `res-1639`.
  - After `res-2254` moves to Outer Rings Terrace (`2180-09-03`), `res-2253` still lists her as `neighbor` 176 days later (`2181-02-26`).
  - `retail-guild` cuts its posted wage `50 → 49` on `2180-09-18`, yet existing employee `res-2253` keeps `wage = 50` indefinitely (never synced on cuts).
  - `_tick_people_positions` (`engine.py:1454`) alternates `docks-concourse` and `home` on even/odd leisure hours, causing Wambui to commute Deck 3 ↔ Docks Concourse at 06:00, 16:00, 18:00, and 20:00 daily.
  - Seed 215 and Seed 216 produce nearly identical 3-month macro states (`2180-10-09`: `med_sav = 1185` on both, identical prices `food=3, pwr=5, wtr=12, med=13, drugs=186, parts=73`, `top10 = 0.4737` vs `0.4740`).
- **Reproduce:** Inspect `s.person("res-2253")` and `s.person("res-2254")` at `t=0` and Day 196 on Seed 215, and compare `s.snapshot()["totals"]` on Seeds 215 and 216 at Day 56.

### 9. Political power and the informal/crooked economy do not exist for individuals
- **Seed / Dates:** Any seed (verified in `engine.py` and `shares.py`).
- **Exact numbers:** `ShareRegistry.transfer_some` is never callable by or routed to an individual `Person` (`0` of `60,000` shares can ever be bought, earned via the duty clause, or inherited by an individual). There is no Council candidacy, voting, lobbying, or House patronage path for an individual, and `0` crime/informal-economy rules exist (no smuggling, black market, bribery, unlicensed work, or subletting).

---

## MISSING Choices (Ranked by Impact on This Life)

1. **Real household dependents & childcare choices** *(huge)* — Starting with actual child dependents (`age < 18`) who eat, need schooling (`ceres-academy`), need spin-gravity / clinic care, and force tradeoffs between shift hours, neighbor childcare swaps, and moving rings.
2. **Active debt & cash management** *(high)* — Choosing to pay down an 8.5% loan from cash/deposit, refinance with Ceres Credit Union, borrow from a patron (`wanjiru-lindqvist`) or neighbor, or negotiate arrears with a landlord.
3. **Deliberate job search, overtime, and trade switching** *(high)* — Applying to open employers (gated by skills, certs, and patron letters of introduction), taking extra/night shifts or house-sponsored temp jobs (`games` events), and asking for raises or promotions.
4. **Voluntary housing moves & roommate/co-op sharing** *(high)* — Choosing to move up a ring for children's bone health (even with `steady-living` ambition), downsizing before arrears hit, or splitting a flat with a sibling/neighbor.
5. **Medical care tradeoffs & preventive health** *(medium-high)* — Choosing whether to buy European basic medicine (`medicine`), pay for Spinning Ward clinic visits for a sick child, or work sick at risk of worsening health/firing.
6. **Informal / grey-market survival & side hustles** *(medium)* — Doing unlicensed repairs, working a checked-out shareholder's monthly duty shift (`duty-shift` currently flows only to cohorts!), subletting bunk hours, or trading favors with a patron.
7. **Reciprocal social & political participation** *(medium)* — Asking a tie for help, joining a guild/union/patron house, challenging the duty clause, or running for Council / buying a distressed founding share.

---

## Exploits & Power-Gaming Session (Kash's Rule)

### Smartest Legal Route (Tested on Seed 215 from `res-2253`)
1. **Day 63 (`2180-10-16`) — Zero-skill job hop to fusion power:** Quit `retail-guild` (`50`/shift) and set `seeking = True` despite having `life-support = 0` and `certs = []`. On Day 64 (`2180-10-17`), `_run_labor_market` automatically hires Wambui into `ceres-power` at **`74`/shift** (+48% raise). **No counterplay:** zero skill/cert/reference check.
2. **Days 64–365 — Stay on Deck 3 as a tax-and-service-free base:** Refuse to upgrade rings. At `74`/shift and `3`/day rent with `0` `hh-service` and `0` dependent costs, Wambui nets **`+1,215`/month** (`~14,500`/year).
3. **Month 10–11 — Open a `Broker Desk` (`kind="claims"`) or `Seal Bench` (`kind="yard"`):** Once liquid hits `13,000`, switch skill/launch a 1-person venture (`10,800` capital). On Seed 215 Day 365, **8/8 founded ventures survived (`0%` failure)**; 1-staff `venture-1` (`Moyo Broker Desk`, `wage=56`, `overhead=28`) prints **`+7,304`/month net profit** (**674% annual ROI** on `10,800` capital) off guaranteed `port-office` B2B retainers (`2,200`/day) and claims routing (`cap_per_staff = 320`/day), paying uncapped `owner-draw` straight to personal wealth. Hiring up to `target_staff = 12` multiplies the daily cap to `3,840`/day with zero demand risk until competitors saturate the retainer.
4. **Hard ceiling on political power:** Even with millions in `owner-draw`, Wambui can **never** buy a founding share, claim a duty-clause share, join a House, or run for Council—there is no code path for an individual to touch politics.

### Smartest Crooked Route (Tested on Seed 215 from `res-2253`)
Because no crime, black market, bribery, theft, or smuggling systems exist, the smartest crooked move is pure **accounting arbitrage** against `_get_spendable`:
1. **Day 0 onward — The Deposit Shield:** Sweep all `p.money` into `p.deposit` immediately after `income-tax` and `deposit-interest`, keeping `p.money = 0`.
2. **Result over 100 days (`2180-08-14` → `2180-11-22`):**
   - **Food:** Auto-pulls from `p.deposit` → `0` missed meals, `100` health.
   - **Rent:** `_transfer` sees `money = 0` → pays **`0` rent**. On Day 7, `_evict_or_downgrade` shifts her to `old-company-decks-1` and resets `rent_arrears = 0` every 7 days forever—**infinite free housing**.
   - **Utilities & Clinic:** Pays **`0` power**, **`0` water**, **`0` clinic fees** (still heals `+5`/day if sick).
   - **Bank Debt:** Misses `0/2` interest on Days 30, 60, and 90 → on Day 90 (`2180-11-12`), **USNA Finance writes off `210` scrip (50% of her loan)** while holding **`3,512` scrip of her deposit** in the same bank and continuing to pay her 2% deposit interest.
3. **Counterplay:** **None.** No deposit offset/seizure, no wage garnishment, no eviction to homelessness, no firing, no police or court, and `check_invariants()` passes cleanly.

---

## One Change I Would Make First

**Put individuals and cohorts on the exact same household economy—with real dependent children in individual households.**

Specifically, inside `_run_residents_day` and `_run_monthly_drugs_and_health`:
1. Seed real dependent children (`p.dependents` or child `Person` records) on working-age parents at `t=0` and expose them in `Station.person()`.
2. Charge every individual resident `(1 + p.dependents)` shares of food, housing rent (so Deck 3 for a parent + 2 kids is `9`/day, not `3`, and Outer Rings Terrace is `54`/day, not `18`!), `hh-service`, and monthly `basic-medicine`—and pull rent, utilities, and loan interest from `p.deposit` when `p.money` is short.

Right now, the cohort economy is finely tuned while the 5,000 individuals live in a parallel universe with a 54% savings rate, zero children, and minimum-wage Outer Rings penthouses. Fixing that single split immediately creates real rent pressure, makes illness dangerous, stops cashiers from moving to Outer Rings Terrace on Day 20, closes the deposit-shield exploit, and turns this role from a silent money counter into a real survival story.
