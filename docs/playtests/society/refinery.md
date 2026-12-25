# Playtest: Refinery Worker in Their Fifties (Seeds 217 & 218)

**Role:** A refinery worker in their fifties during the years when jobs move from ice to the port. Follow a layoff if one happens.
**Engine commit note:** Played first through `Station` (`api.py`) and `tools.watch` with zero code reading; engine code inspected only afterward to verify causes and exact budgets.
**Who I played:**
- **Seed 217 (4 years, weekly steps; first 6+ months at full focus):** **Astrid Raza** (`res-4683`), age 40, `occator-refinery`, `inner-rings-commons`, `wage 74`, `money 449`, `deposit 442`, `debt 420` (`usna-finance`), `health 87`, `zero-g-rigging 446`, `ambition: steady-living`, ties to neighbor Ngozi Wu (`res-4687`, trust 20) and colleague Tendai Kassa (`res-4709`, trust 37). **How she falls short:** She is 40, not in her fifties. Out of 23 sampled `occator-refinery` workers on seed 217, **none** were aged 50–59 (oldest was 40), even though 367/5,000 (7.3%) of all residents were in their fifties. (I also shadowed `res-1318` Astrid Osei, 59, at colocated `ceres-power`.)
- **Seed 218 (12.5 months / 54 weeks, weekly steps):** **Ananya Hussain** (`res-0822`), age 59 (turned 60 in Aug 2181), `occator-refinery`, `old-company-decks-3`, `wage 74`, `money 435`, `deposit 483`, `debt 420` (`usna-finance`), `health 98`, `zero-g-rigging 319`, `ambition: steady-living`, ties to partner Nadia Kowalski (`res-0826`, age 30, trust 48) and colleague Thabo Rajan (`res-1081`, age 32, trust 18). Exact age and employer fit; falls short only in implausibility (319 rigging skill at age 59, `health 98`, `on_drugs=False`, and a one-way tie to a 30-year-old partner who does not list her back).

No refinery layoff event hit either character across 4 years (217) or 1 year (218). On seed 217, **50 of 106** sampled refinery workers quit or moved between Years 2 and 4—most to `repair-yard`, `ceres-council`, or `ishaan-air-plant`—while Astrid never moved.

---

## The Life (Seed 217, `2180-08-14` to `2184-08-09` — 249 words)

On 14 August 2180 Astrid Raza slept in Inner Rings Commons with 449 scrip in pocket, 442 on deposit, 420 owed to USNA Finance, and 446 in zero-g rigging. She worked six shifts a week at Occator Ice & Refinery for 74 scrip a shift.

By 28 August her health hit 100 and stayed there. Over the first year Occator swelled from 4,509 to 4,811 staff and posted 85 scrip a shift while its cash bled from 450 million to 79 million. Astrid's pay never rose above 74. Her skill never moved from 446.

On 13 August 2181, one day before the Water Agreement expired, Occator cut headcount to 4,714 and dropped its posted wage to 83. Over the next three years the plant sank to 1 million cash and `strained` status by May 2183, cutting posted pay to 53 while half of Astrid's sampled coworkers—including supervisor Adaeze Rao and veteran Linnea Khan—walked out for Dockside Repair Yard, Ceres Council, or the Air Plant.

Astrid stayed. Her wage stayed 74. Her deposit crossed 15,000 scrip in September 2181, pulling cash automatically back into her pocket until she held 5,716 on hand and 23,111 on deposit in August 2184. She still owed 35 scrip to USNA Finance. On day 967 (`2183-04-07`) she caught something and took two days off. That was her only recorded life event in four years. Across the station, jobs fell from 871,607 to 768,000, defaults climbed to 5,894, and median savings sank from 1,160 to 308.

---

## Three Best Moments & Three Dullest Stretches

**Best moments:**
1. **`2181-08-13` to `2181-08-20` (Seed 217, W52–W53):** The 2151 Water Agreement expires right as `occator-refinery` peaks (`4,811` staff, `85` scrip posted) and immediately reverses (`4,714`, `83`), kicking off a real three-year slide to `1M` cash and `strained` status by `2183-05-05`.
2. **`2181-09-10` (Seed 217, W56):** Four houses (`Traore Table`, `Haddad Table`, `Khan House`, `Osei House`) sponsor 4.68M scrip of dockside events on the same day (`10,389` temp jobs), while `Wanjiru's Counter` (`2181-04-16`) and `Emeka Bot Rentals` (`2181-07-09`) fail and ruined shareholders sell founding certificates for `570–1,050` scrip.
3. **`2183-05-05` to `2184-08-09` (Seed 217, W142–W208):** While `occator-refinery` drops to `1M` cash and cuts posted pay to `53`, 50 of 106 sampled refinery coworkers actually leave—including Adaeze Rao and Linnea Khan—moving into `repair-yard`, `ceres-council`, and `ishaan-air-plant`.

**Dullest stretches:**
1. **`2180-08-28` to `2181-09-03` (Seed 217, W2–W55):** A full year of zero choices, zero events for Astrid, health pinned at 100, skill pinned at 446, wage pinned at 74. Most weeks produce `0` events across the entire 1.5M-person station.
2. **`2181-09-17` to `2183-04-06` (Seed 217, W57–W137):** Another 19 months where literally the only thing changing for Astrid is her bank balance climbing from `15,450` to `27,310` and her loan ticking down from `204` to `79`.
3. **`2180-08-21` to `2181-08-27` (Seed 218, W1–W54):** Ananya Hussain turns 60 with `health 100`, `on_drugs=False`, two recorded turns all year (a 2-day cold on day 99 and hitting 400 rigging on day 156), and +`14,384` net worth saved in a single year on Old Company Decks.

---

## Play Log & Decision Audit (Key Weeks)

| Date | Seed | Knows / Wants / Presses | My Decision | World Action | Status |
|---|---|---|---|---|---|
| `2180-08-14` | 217 | 40, `occator` 74/d, `debt 420`, `891` total cash. Pay off loan so I stop paying 8.5% interest. | Pay off 420 immediately from savings. | Kept debt, slowly amortized ~22/mo for 4 years while holding 28,827 cash. | **MISSING** |
| `2180-09-18` | 217 | `occator` cash fell 450M→327M in 5 weeks while hiring 4,509→4,536 and raising posted wage to 75. | Ask for matching raise to 75 (and check why cash is falling). | Wage stayed frozen at 74. | **MISSING** |
| `2180-10-16` | 217 | Colleague Tendai Kassa jumped Decks→Inner→Middle→Outer in 18 days on same 74 wage. | Upgrade home cautiously once savings cover real rent. | Stayed in Inner; Tendai got Outer at 18/d subsidized share rent. | **SUPPORTED** (badly priced) |
| `2181-02-26` | 217 | 6 months in, 0 skill gain (446→446); `chips` stock down to 443k. | Enroll in night course or shift to another crew/mentor. | Nothing; permanently blocked by day-off index bug. | **MISSING** |
| `2181-04-16` | 217 | Ruined shareholder sold founding cert for `1,050` scrip (I hold `~8,000`). | Buy a founding certificate for a Council vote & royalties. | Not possible for individuals; only `america`/`occator-refinery` can buy. | **MISSING** |
| `2181-08-13` | 217 | Water Agreement ends tomorrow; `occator` cuts 4,811→4,714, posted wage 85→83. | Check layoff risk / union / severance / line up port transfer. | No severance, no union, no job board. | **MISSING** |
| `2182-08-12` | 217 | `occator` cash 80M, posted wage 69; I hold `24,863` cash. | Consider retiring, shifting part-time, or backing a small shop. | No retirement; stayed full-time at 74. | **MISSING** |
| `2183-05-05` | 217 | `occator` `strained`, `1M` cash, posted wage 60; coworkers quitting in droves. | Stay if wage stays 74, else pivot to `repair-yard` before insolvency. | Stayed at 74; coworkers jumped without severance or loyalty. | **SUPPORTED** (no friction) |
| `2180-11-20` | 218 | Age 59, `on_drugs=False`, `3,036` cash, `355` debt, partner Nadia (30). | Plan for retirement, check pension/life-extension dose cost, combine household budget. | No pension, no drug enrollment, no shared partner household budget. | **MISSING** |
| `2181-08-20` | 218 | Turned 60 right as Water Agreement expired; saved `14,384` in 1 year. | Consider leaving Ceres or buying outer-ring flat + drugs. | Cannot buy drugs unless already `on_drugs`; no retirement option. | **MISSING** |

*(IMPOSSIBLE, rightly so: forcing `occator-refinery` to keep unprofitable shifts open or altering the treaty unilaterally as a lone hand.)*

---

## Budget Check (Exact 30-Day Ledgers, Days 30–60, Seed 217 & 218)

| Line Item | Astrid (`res-4683`, indiv., `inner`, 217) | Ananya (`res-0822`, indiv., `decks-3`, 218) | Cohort `company-decks\|refinery\|young\|poor\|0` (per person, 217) |
|---|---:|---:|---:|
| Payroll (26 shifts × 74) | +1,924 | +1,924 | +1,904.8 |
| Duty shifts | 0 | 0 | +13.3 |
| Deposit interest | +2 | +3 | +0.3 |
| **Total Income** | **+1,926** | **+1,927** | **+1,918.4** |
| Income tax (~20.3%) | −390 | −390 | −398.1 |
| Food (60 meals × 3) | −180 | −180 | −175.8 |
| Rent (`4/d` inner, `3/d` decks) | −120 | −90 | −87.9 |
| Power (billed every 3 days at `p//2`) | −21 | −21 | −21.1 |
| Water (billed every 3 days at `p//4`) | −30 | −30 | −29.2 |
| `hh-service` (retail, transit, comms, academy, clinic, etc.) | **0** | **0** | −288.8 |
| `local-stall` + `basic-medicine` | **0** | **0** | −8.3 |
| Loan interest | −2 | −2 | −3.2 |
| **Total Spending** | **−743** | **−713** | **−1,012.4** |
| Loan principal paid | −22 | −22 | (separate) |
| **Net Cash Change (`money+deposit`)** | **+1,161 (+60.3%)** | **+1,192 (+61.9%)** | **+475** *(cohorts also pay `household-support` outside this window)* |

**Do I believe it? No.** A refinery worker saving **60–62% of gross pay**—and Tendai Kassa saving `+10,000` in 18 months while living in **Outer Rings Terrace**—breaks Ceres's core premise. Five causes stack:
1. Individuals pay **0** `hh-service` (~289/mo), **0** `household-support` for dependents, **0** `basic-medicine`, **0** `local-stall`.
2. `rents_by_ring` (`decks 3`, `inner 4`, `middle 7`, `outer 18` scrip/d) are divided by ~2.5 assumed household members, so a single worker pays **4.7–6.2%** of pay for housing and can rent Outer Rings Terrace for 24% of gross pay.
3. Utilities bill every 3rd day at `price // 2` (`power`) and `price // 4` (`water`), totaling just **51 scrip/mo** (2.6%).
4. 59-year-old generated workers like Ananya never pay for **long-life drugs** (`on_drugs=False` unless living in Outer Rings) or **retirement**.
5. That individual-vs-cohort gap is why `totals.median_savings` crashes to **308** in Year 4 while every individual refinery worker we inspected holds **14,000–29,000** scrip.

---

## Faults (Most Serious First)

1. **14.2% of all employed individuals are permanently skill-frozen forever.**
   - **Where:** Seed 217, `2180-08-14` to `2184-08-09`: `res-4683` (`idx=4682`, `idx % 7 == 6`) stayed at `zero-g-rigging: 446` for all 1,456 days. Station-wide on seed 217: **641 / 4,507 (14.2%)** employed individuals have `idx % 7` landing on their day off (`days_mask = 0b0111111`, Sunday off).
   - **Cause:** `methuselah/society/engine.py:2552` checks `(idx % 7 == slot)` inside `if (p.routine.days_mask & (1 << dow)):` where `slot = self.day % 7 == dow`.
   - **Repro:** `s = Station.new(217, 5000); s.advance(1456 * 1440); s.person("res-4683")["skills"]` → still `{'zero-g-rigging': 446}`.

2. **Individual workers live in a parallel tax-haven economy (`+1,161–1,192/mo` saved vs cohorts crashing to `median 308`).**
   - **Where:** Seed 217 (`res-4683`: `$891 → $28,827` in 4 yrs) and Seed 218 (`res-0822`: `$918 → $15,098` in 1 yr) vs Seed 217 `totals.median_savings: 1,160 → 308`.
   - **Cause:** Individuals never pay `hh-service`, `household-support`, `local-stall`, or `basic-medicine`, pay divided-by-2.5 household rents (`3/4/7/18 scrip/d`), and pay `power`/`water` once per 3 days at `p//2` and `p//4`. Meanwhile `engine.py:2586` does **not** pull from `p.deposit` when `p.money < rent`, risking bogus eviction while holding thousands on deposit.
   - **Repro:** Advance Seed 217 60 days and spy on `_transfer` for `res-4683` vs `company-decks|refinery|young|poor|0`.

3. **Sorted-list job pile-in creates fake "ice to port" migration and 4.6× headcount distortion.**
   - **Where:** Seed 217: individual workers in `occator-refinery` jumped from **23 → 106** between Y0 and Y2 while `occator-refinery.staff` **fell** (`4,509 → 4,424`), then **50 of 106** quit between Y2 and Y4 and piled into `repair-yard`, `ceres-council`, and `ishaan-air-plant`.
   - **Cause:** `engine.py:4556` (`_run_labor_market`) assigns every seeking individual to `open_emps[0]`—the single highest posted wage on Ceres—with zero skill matching, ties, or distance.
   - **Repro:** `s = Station.new(217, 5000); s.advance(728 * 1440)` and count `p["employer"] == "occator-refinery"` in `snapshot()["people"]` (106 vs 23 at Day 0).

4. **Posted wage diverges permanently from existing workers' pay (no raises, no cuts).**
   - **Where:** Seed 217: `occator-refinery` posted wage moved `74 → 85 → 53`; `res-4683`'s `p.wage` stayed **74** for all 1,456 days.
   - **Cause:** Firm wage updates never adjust existing individual `p.wage` (only a 0.6%/wk RNG merit raise exists).
   - **Repro:** Advance Seed 217 to `2184-08-09`; compare `employer("occator-refinery")["wage"]` (53) with `s.person("res-4683")["wage"]` (74).

5. **Founding shares and year-long council vote proxies sell for pocket change (`570–1,050` scrip / `60–250` scrip).**
   - **Where:** Seed 217 (`2181-04-16`: 1 cert for `1,050`; `2182-08-05`: 2 certs for `570` each); Seed 218 (`2181-04-16`: 1 cert for `780`; `2181-07-16`: 3 certs for `900` each).
   - **Cause:** `engine.py:4325, 4348`: `adv_per_share = max(60, per_share * 10)` and `sale_p = max(500, adv_per_share * 3)`. With `per_share = 19–35 scrip/mo`, a permanent Ceres founding share costs less than **half a month's refinery pay**.
   - **Repro:** Run Seed 217 to `2182-08-05` and inspect `[share]` events.

6. **Doc-to-runtime drift & hardcoded display contradictions.**
   - **Cash/deposit split:** `docs/economy-design.md` §3 claims the separate deposit bucket was eliminated, yet `api.py` still returns both `money` and `deposit` (`5,716` / `23,111`), and `engine.py:2604` creates a jarring jump (`1,314 → 5,200`) the moment `money + deposit > 15,000`.
   - **Water Agreement text & size:** `docs/economy-design.md` says `100M t/yr` at `18/t`; `calibration_v2.json` and opening event say **`12M t/yr`** at `12/t` (market `14/t`); `engine.py:1546` renewal message hardcodes `"at 18 scrip/t"`.
   - **Refinery headcount:** `docs/economy-design.md` §14 lists `30,000`; `calibration_v2.json` starts at `5,001` (`4,509` on 217, `4,503` on 218).
   - **Missing place ID:** `occator-refinery` is used as `employer.place` but does not exist in `snapshot()["places"]` (only `tram-gate-occator` exists).
   - **Bank staffing:** `ceres-credit` (`427–533M` cash) and `usna-finance` (`143–167M` cash) sit at **`staff: 0`** with `17` and `16` open seats forever (`tools.watch` `odd` flags both).
   - **`Plastics & Bulk` stock:** `5.5M` stock vs `536/d` used = **`10,261.2d` (28 years) cover**.
   - **`Food` price drop during depletion:** On Seed 217 Day 30, `food` fell `4 → 3` while losing `-2.97M meals/day`; `water` fell `14 → 12` while losing `-205k t/day`.

7. **Implausible age, partner, and housing-upgrade generation.**
   - **Seed 217:** 0/23 sampled refinery workers aged 50–59.
   - **Seed 218:** 59-year-old `res-0822` has `zero-g-rigging: 319` (younger `res-0539`, age 22, has `513`), `on_drugs=False`, `health=98`, and a one-way `"partner"` tie to 30-year-old `res-0826` (`res-0826.ties` omits her). Caused by ring-index chaining (`engine.py:738`).
   - **Housing rocket:** Both `res-4709` (Tendai Kassa, 217) and `res-1081` (Thabo Rajan, 218) upgraded **Old Company Decks → Inner → Middle → Outer Rings Terrace** in **16–18 days** with `< 1,000` scrip cash and `420` debt (`engine.py:2654` checks `nr * 50 = 900` against `money + deposit`).

8. **Venture openings are robotic clones.**
   - Every month on the exact same tick, up to 4 generated residents open businesses with **exactly `10,800` scrip** startup capital regardless of trade (`Castellanos Broth Stall`, `Chatterjee Broker Desk`, `Soro Courier Squad`—all `10,800` on `2182-08-05`).

---

## MISSING Choices (Ranked by Impact on This Life)

1. **Active layoff, contract, & wage negotiation** (severance, notice, bargaining for posted wage `85`, union/collective response, refusing a pay cut without blindly quitting).
2. **Buying a founding share or competing for a vote proxy as a non-shareholder**—the entire political ladder on Ceres is locked to cohorts, `america`, and `occator-refinery`.
3. **Retiring, pension/savings drawdown, and opting into long-life drugs**—essential for playing anyone in their fifties or sixties.
4. **Paying off debt directly from `deposit`** (plus consolidating/refinancing instead of carrying 8.5% debt for 4 years beside 28,827 cash).
5. **Skill- and tie-aware job switching / evening retraining** (choosing a trade or mentor instead of `open_emps[0]` roulette and passive `idx % 7` freezes).
6. **Shared household budgets with partners/dependents** (currently two-income or partnered ties never pool rent or food).
7. **Moving money / choosing a bank** (`ceres-credit` vs `usna-finance`) or fleeing Ceres when the slump deepens.

---

## Exploits Found (If Player Controls Match Current Rules)

1. **Legal — Individual Cash-Cow & Subsidized Outer-Ring Living:**
   - *Steps:* Take any high-wage industrial job (e.g., `occator-refinery` at `74/d`), ignore `hh-service` / dependents (not billed to individuals), upgrade to `outer-rings-terrace` as soon as `money + deposit >= 900` (`18 * 50`), and keep your initial `p.wage = 74` forever even after `occator` slashes posted pay to `53` (+40% above market). Net `+1,161/mo` (`60%` of gross) in Inner or `+741/mo` in Outer. *No counterplay:* cohorts and firms never notice individual pay divergence or subsidized single-tenant rent.
2. **Legal — Firesale Founding-Certificate Accumulation:**
   - *Steps:* Save `1–2` months of refinery pay (`1,161–2,322` scrip). When a ruined shareholder defaults, buy founding certificates at `sale_p = max(500, adv_per_share * 3)` (`570–1,050` scrip each). At current savings rates, one ordinary worker can buy **13–24 founding shares per year** (permanent Council votes + royalties). *No counterplay:* no auction, no floor tied to book equity or Council value.
3. **Crooked — Starve-the-Refinery Share & Proxy Sweep:**
   - *Steps:* Disrupt or drain `occator-refinery` cash for a single accounting month so `water_export_margin_month <= 0` → `per_share = 0` → `adv_per_share` collapses to the hardcoded floor of **`60` scrip** (a whole year of a founding family's Council vote!) and `sale_p` collapses to **`500` scrip**. Buy votes and ruined certificates at rock bottom to capture Council influence (`684–718M` treasury). *No counterplay:* `ceres-credit` and `usna-finance` have **0 staff**, and there is no anti-trust, minimum valuation, or regulatory investigation.
4. **Crooked — Emergency Loan Drain:**
   - *Steps:* Move liquid cash out of `money` + `deposit` (e.g., to a partner or new venture) so `money + deposit < 120` while keeping `credit_score >= 45` and `debt < 2,400`. `engine.py:2764` extends `320` scrip emergency loans repeatedly with no collateral check or asset tracing.

---

## One Change I Would Make First

**Unify individuals and cohorts onto one honest household ledger**—charge individuals real full-unit rent (not split by 2.5), `hh-service`, `basic-medicine`, real utility rates, and dependent/partner obligations, pull rent/utilities from `deposit` automatically, and tie job changes + weekly skill gain off `idx % 7` and `open_emps[0]`. Until one named worker's budget and skill climb match the station's own macro numbers, every playtest from the deck floor up is living in a different economy than Ceres itself.
