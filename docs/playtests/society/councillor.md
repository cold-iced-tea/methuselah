# Playtest: Council Member (`kofi-venkataraman`) — Seeds 227 & 228

**Role:** A council member trying to keep the station solvent and stay in office through a bad year. Judge whether the budget choices are real choices.  
**Nearest resident:** `kofi-venkataraman` (Kofi Venkataraman), 52, `ceres-council`, `"Council member"`, living at `outer-rings-terrace`.  
**How he falls short of the role:** In `Station`, Kofi is just a salaried employee of `ceres-council` earning 68 scrip/shift (`money=4,200`, `deposit=0`, `debt=0`, `health=92`, `ambition=steady-living`, `skills={civic-records: 420, brokerage-and-escrow: 420}`, `drug_coverage=1.0`). He holds no founding shares, no council seat object, no vote power, no budget screen, no dock-sale negotiation (unlike `docs/world-bible.md`), and no risk of losing office. The public API (`Station.snapshot()`, `Station.person()`, `Station.events_since()`) exposes only `ceres-council`'s `cash`, `staff`, `openings`, `wage`, and `status` — not tax rates, debt, bloc weights, contracts, or founding shares.

Play method: First play completed on seed 227 (54 weeks daily/weekly, plus 3-year check) and seed 228 (54 weeks weekly, plus 3-year check) using only `Station` before reading any engine code. Engine code was read afterward solely to verify budgets, exact causes, and exploits.

---

## The Story (Seed 227, 2180-08-14 to 2183-07-30)

Kofi Venkataraman opened 14 August 2180 at Outer Rings Terrace with 4,200 scrip, no debt, full long-life drug coverage, and three contacts: registrar Mirembe Castellanos (trust 20), dock liaison Chidi Okonkwo (trust 35), and refinery supervisor Adaeze Rao (trust 10). As a Council member earning 68 scrip a shift, he did what the station let him do: go to work six days a week, buy food, pay rent, sweep spare cash into a bank deposit, and take one monthly longevity dose.

Outside his flat, Ceres slid steadily downward. In the first year unemployment rose from 90,183 to 131,977, loan defaults climbed from 0 to 641, food rose from 3 to 6 scrip, Occator Ice & Refinery's cash fell from 450.0M to 64.4M, and Ceres Solar & Fusion dropped from 300.0M to 37.8M. Wanjiru's Counter failed on 2181-04-21 and Emeka Bot Rentals failed on 2181-07-27. Meanwhile, Kofi's liaison Chidi Okonkwo drew 642,131 scrip in profits from Dock Hiring Hall over four months starting 2181-05-11 while cutting worker wages from 54 to 46. Proxied founding votes marched from 0 to 9,835.

On 2180-11-14 Kofi fell ill at 100% air, missed three days, and paid 75 scrip at the clinic. On 2181-06-11 he was promoted at Ceres Council from 68 to 73 scrip a shift. On 2181-08-14 the 2151 Water Agreement expired; water stayed at 12 scrip. Ceres Council issued zero budget announcements that entire year, ending at 840.5M cash (up from 600.0M).

Over the next two years, employment fell to 798,589, job seekers reached 145,729, median savings dropped from 1,160 to 662, defaults hit 3,774, and the top tenth's share rose from 0.474 to 0.748. An equipment fault cut Ceres Air Plant condition to 94% on 2182-04-06; air stayed at 100.0. Only three council decisions fired across all three years — on 2182-09-03, 2182-12-02, and 2183-01-31 — handing 90M total to founding shares and 74M to repairs. Kofi fell ill again on 2181-12-22, reached skill 600 in Civic & Registry Law on 2182-08-26, and never saw any contact's trust move by a single point. He ended year three with 18,273 scrip and the same job title he started with.

*(357 words.)*

---

## Three Best Moments

1. **2181-05-11 to 2181-08-09 (Seed 227) — Chidi Okonkwo's profit extraction:** While Dock Hiring Hall slid from 280.0M to 84.5M cash and cut worker pay from 54 to 46, Kofi's own liaison (`chidi-okonkwo`, trust 35, wage 54) pulled 223,801, 25,737, 194,959, and 197,634 scrip in owner draws (642,131 total) and grew his wealth to 554,538. It is genuinely compelling political-economy friction — except Kofi cannot react to it.
2. **2181-04-11 to 2181-08-09 (Seed 227) — Founding certificates selling from ruin for pennies:** Five founding shares changed hands from ruined holders (`2` for `1,740` on 2181-04-11, `2` for `1,920` on 2181-07-10, `1` for `510` on 2181-08-09). A real merchant-republic story sitting right on the ledger.
3. **2182-09-03 (Seed 227) — First actual Council decision after 25 months:** The council finally acted and immediately gave 30M to founding shares and 25M to repairs while ~142k people sought work and defaults crossed 2,000. Darkly believable oligarchy — just completely invisible to Kofi and silent for 25 months prior.

## Three Dullest Stretches

1. **2180-08-14 to 2181-08-09 (Seed 228, entire Year 1):** Kofi had `recent_choices: []` — literally zero personal events in 378 days. Ceres Council had zero events. The only monthly political signal was a rising proxy-vote line.
2. **2181-08-14 to 2182-08-04 (Seed 227, Year 2):** The 30-year Water Agreement expired on 2181-08-14 and nothing happened: water stayed 12 scrip every week, no bloc fought over renewal, no ships rerouted, and Ceres Council emitted zero events for 12 straight months.
3. **2180-09-13 to 2183-07-30 (Seed 228, all 36 months):** Zero council decisions for three full years while cash rose from 600.0M to 991.3M, defaults hit 3,708, unemployment topped 144k, and median savings fell to 667.

---

## Play Summary: Decisions & Support Marks

Across 54 weekly steps on seed 227 (plus Y2–Y3) and 54 weekly steps on seed 228 (plus Y2–Y3), the station only models Kofi's passive worker routine. Key councillor decisions tested:

| Period (Seed) | What Kofi knows / presses on him | What I decide | What the sim did | Mark |
|---|---|---|---|---|
| 2180-08-14 (227) | Opens at 600M council cash, 90,183 seeking, 31% USNA finance; treaty ends in 1 yr | Publish council budget, inspect tax rates & debt | `Station` API hides taxes, debt, bloc weights, contracts, shares | **MISSING** |
| 2180-09-13 (227) | Proxied votes jump `0 → 812`; Hussain Holdings sponsors games | Challenge proxy buyouts / enforce duty clause | Votes march `+820/mo` with no council/legal lever | **MISSING** |
| 2180-11-14 (227) | Kofi falls ill (`hp 78`), misses 3 shifts | Pay clinic, recover | Paid 75 scrip (`3 × 25`), returned to work | **SUPPORTED** |
| 2181-01..06 (227) | Occator falls `450M → 68.1M`, Power `300M → 37.8M`, food `3 → 6` | Convene emergency budget / tariff review | Zero council events; cash sits inside deadband | **MISSING** |
| 2181-05-11 (227) | Liaison Chidi draws 223,801 while cutting hall wages `54 → 46` | Freeze draw, audit hall, or take a cut | Trust stays `35`; no investigation, bribe, or audit | **MISSING** |
| 2181-06-11 (227) | Skill reaches 506 at Council | Accept raise `68 → 73` | Auto-promoted with +5 scrip/shift | **SUPPORTED** |
| 2181-08-14 (227) | Water Agreement expires | Negotiate renewal / spot vs dock deal | Silent expiry; water stays `12`; no vote | **MISSING** |
| 2181-09..2182-08 (227/228) | Seeking hits `142k–145k`, defaults `2,048`, Occator `61.6M` | Cut income tax, fund job relief, face angry voters | 0 council events (228); 3 pro-family payouts (227); no election | **MISSING** |
| 2181-02-10 (227, embargo test) | USNA halts all trade & credit; seeking hits `183,386` (19.0%) | Emergency austerity / credit-union backstop / tax shift | `decisions=0`, taxes untouched (`20.9%`/`22.0%`), Hiring Hall restructured | **MISSING** |
| 2180-08-14..2183-07-30 (227) | Can Kofi seize 100% control of Ceres in one day by decree? | Rule by fiat | Cannot bypass blocs/treasury/contracts | **IMPOSSIBLE** |

*(Note: Individual `food`, `rent`, `power`, `water`, `long-life-drugs`, `deposit` sweep, illness, and on-the-job skill/promotion are SUPPORTED. Every single councillor action — budgeting, negotiating, dock sales, taxation, treaty talks, patronage, proxy fights, and surviving election — is MISSING.)*

---

## Budget Check: Real Monthly Income & Spending

### Kofi Venkataraman (Seed 227, Year 1 = 12 × 30-day months, exact transfer spy)

| Line | Yearly | Monthly Avg | % of Gross | Believable? |
|---|---:|---:|---:|---|
| **IN:** `payroll` (`ceres-council`, 68→73/shift, 6/7 days) | `21,063` | `1,755.2` | 99.6% | Mostly yes (slightly below refinery/power 74, yard/air 72). |
| **IN:** `deposit-interest` | `82` | `6.8` | 0.4% | Yes. |
| **IN: Total** | **`21,145`** | **`1,762.1`** | **100.0%** | |
| **OUT:** `rent` (`outer-rings-terrace`, 18/day) | `6,480` | `540.0` | 30.8% | Plausible ratio (30.8% vs deck 3/day = 90/mo). |
| **OUT:** `income-tax` (20.90%) | `4,335` | `361.2` | 20.6% | Plausible, though unannounced in the `Station` API. |
| **OUT:** `food` (2 meals/day @ 3–5 scrip) | `2,690` | `224.2` | 12.8% | Plausible for vats food. |
| **OUT:** `long-life-drugs` (1 dose/mo @ 186) | `2,232` | `186.0` | 10.6% | **No.** `docs/history.md` says long life costs "crazy money". At 10.6% of a mid-level clerk's salary, Kofi buys immortality and still banks ~394/mo. |
| **OUT:** `water-buy` (every 3 days) | `360` | `30.0` | 1.7% | Plausible. |
| **OUT:** `power-bill` (every 3 days) | `245` | `20.4` | 1.2% | Low, plausible. |
| **OUT:** `clinic-fee` (3 sick days × 25) | `75` | `6.2` | 0.4% | Plausible. |
| **OUT:** `hh-service`, `basic-medicine`, dependents, gifts/politics | `0` | `0.0` | 0.0% | **No.** Cohorts pay all of these; individuals skip them completely (`engine.py:2475-2610`), which inflates Kofi's wealth `4,200 → 18,273` over 3 years while station median savings drops `1,160 → 662`. |
| **OUT: Total** | **`16,417`** | **`1,368.1`** | **78.0%** | |
| **NET SAVINGS** | **`+4,728`** | **`+394.0`** | **22.4%** | Exact check: `4,200 + 4,728 = 8,928` (`cash 2,371 + dep 6,557`). |

### Ceres Council (Seed 227, Year 1 = 360 days, M scrip)

- **IN (`4,465.5M`, `372.1M/mo`):** `income-tax 3,272.6M`, `corp-tax 825.2M`, `council-dividend 289.9M`, `overhead 77.8M`.
- **OUT (`4,110.2M`, `342.5M/mo`):** `council-contract 2,386.4M`, `payroll 659.8M`, `council-air-parts 385.3M`, `council-air-tariff 368.8M`, `council-air-power 217.7M`, `overhead 56.7M`, `loan-interest 34.6M`, `service-fee 0.9M`.
- **NET:** `+355.3M` (`+29.6M/mo`). Cash rises `600.0M → 840.5M`, debt falls `388.9M → 285.3M`. Note that `ceres-council` owns **0%** of `repair-yard` (`FIRM_OWNERS`, `engine.py:121`), the station's biggest profit center (`petra-solis`'s 1% paid her **5.86M** in Year 1).

---

## Faults (Most Serious First)

1. **Council is paralyzed inside a `[65%, 115%]` cash deadband even during severe recession and a full US embargo.**
   - **Seeds/Dates:** Seed 227 (`2180-08-14..2182-08-04`, 24 months silent; US embargo test `2181-02-10..2181-08-14`). Seed 228 (`2180-08-14..2183-07-30`, **36 months silent**).
   - **Exact numbers:** `monthly_ops = 289.9M`, `reserve_target = 869.8M`, deadband = `565.3M .. 1,000.2M`. On seed 228 Y3, `council.cash = 991.3M`, `seeking = 138,821`, `median_savings = 667`, `defaults = 3,708`, `decisions = 0`. In the seed 227 embargo test (`cut_off_america_day=180`), `seeking = 183,386` (19.0%), `Hiring Hall` restructured on `2181-07-28`, `council.cash = 585.4M`, `decisions = 0`, `tax_inc = 20.90%`, `tax_prof = 22.00%`, `contract_mult = 1.0`.
   - **Reproduce:** Run `Simulation.new(228, 5000)` for `1080` days (or `Simulation.new(227, 5000)` with `cut_off_america_day = 180` for `365` days); filter events where `kind == "council"`. Zero events appear.

2. **Tax caps leave almost zero deficit-budget room because `calibration_v2.json` starts near the ceiling.**
   - **Seed/Date:** Seed 227, `2180-08-14` (`engine.py:4047-4073`).
   - **Exact numbers:** Starting rates are `tax_rate_income_bps = 2090` (20.9%) and `tax_rate_profit_bps = 2200` (22.0%). The `founding families` deficit branch checks `self.tax_rate_income_bps < 2200 or self.tax_rate_profit_bps < 2000` — so it can **never** raise profit tax (22.0% is already above 20.0%) and can raise income tax by only +1.1 points. `pressure from below` caps profit tax at 23.0% (+1.0 point headroom).
   - **Reproduce:** Inspect `data/society/calibration_v2.json` (`macro.tax_rate_*_bps`) and `methuselah/society/engine.py:4047`.

3. **`by_proxy` key typo completely disables proxy-vote patronage weighting.**
   - **Seed/Date:** Any seed when `proxy companies` bloc wins a surplus (`engine.py:4171` vs `shares.py:268`).
   - **Exact numbers:** `vote_tally()` returns `"proxies": {...}`, never `"by_proxy"`. So `self.shares.vote_tally().get("by_proxy", {}).get(fid, 0)` always evaluates to `0`, locking `proxy_weights` to `[1, 1, 1, 1, 1]`. Companies buying votes receive no extra patronage share.
   - **Reproduce:** Grep `by_proxy` in `methuselah/society/` — it appears only on `engine.py:4171`.

4. **`expire_proxies()` runs before `prev_prox` is recorded, producing bogus monthly vote-swing events.**
   - **Seeds/Dates:** Seed 227 `2181-10-08` (`9,847 → 10,674`), `2181-11-07` (`9,855 → 10,688`), repeated every month through `2183-07-30` (`10,081 → 10,924`). Seed 228 `2181-10-08` through `2183-07-30` (`10,354 → 11,216` even as total fell!).
   - **Exact numbers:** On `2181-09-08` (seed 227), proxied votes hit `10,659`. On `2181-10-08`, ~812 1-year proxies expire at `engine.py:4307`, dropping the tally to `9,847`, then `prev_prox` is captured at line 4325, then the same ~827 proxies are re-signed (`10,674`). The event reports a `+827` swing when the real net change was `+15`.
   - **Reproduce:** Run `Station.new(227, 5000)` for `420` days and inspect consecutive `kind == "votes"` events around days 360 and 390.

5. **`renew_water_agreement=True` emits `"at 18 scrip/t"` while leaving `fixed_price=12`.**
   - **Seed/Date:** Seed 227, `2181-08-14` (`engine.py:1542-1548`).
   - **Exact numbers:** Event text says `"Ceres and America renewed the Water Agreement for ten years at 18 scrip/t."` Actual `water_contract.fixed_price` stays `12` — 6 scrip/t below advertised (720M scrip underpriced over 10 years at 12M t/yr).
   - **Reproduce:** Run `sim = Simulation.new(227, 5000); sim.renew_water_agreement = True; sim.advance(366 * 1440)` and compare `events_since(0, 500)` against `sim.water_contract.fixed_price`.

6. **Expiring the 30-year Water Agreement moves water price by 0 scrip and fires even after an embargo.**
   - **Seeds/Dates:** Seed 227 `2181-08-13` → `2181-08-27`: `water = 12 → 12 → 12`. Seed 228: `13 → 13 → 13`. Seed 227 embargo test: `2181-08-14` still emits `"American buyers now face market water prices"` six months after America halted trade on `2181-02-10`.
   - **Exact numbers:** `water_contract_price = 12` vs `water.base_price = 14`. Because market price sits at 12–13, expiry causes zero shock.
   - **Reproduce:** Run `Station.new(227, 5000)` across day 365 and compare `goods["water"]["price"]` at days 364, 371, 378.

7. **Founding families still outvote `pressure from below` during 15% unemployment.**
   - **Seed/Date:** Seed 227, `2182-09-03`, `2182-12-02`, `2183-01-31`.
   - **Exact numbers:** At day 360 (`unemp=13.67%`, `med_sav=1,289`): `w_fam=0.384`, `w_below=0.307`, `w_corp=0.204`. Even at month 27 (`seeking=147,193`, ~15.4% jobless, `med_sav=872`, `defaults=2,459`), `w_below = (0.154-0.06)*4 = 0.376` still trails `w_fam ≈ 0.382`. So when surplus finally triggers, Council pays 90M to founding shares instead of relief or tax cuts.
   - **Reproduce:** Run `Simulation.new(227, 5000)` for `900` days; all three `council` events say `"driven by founding families"`.

8. **Equipment fault at Ceres Air Plant never affects `air_health`.**
   - **Seeds/Dates:** Seed 227 `2182-04-06` (`condition 94%`), Seed 228 `2182-01-06` (`condition 94%`).
   - **Exact numbers:** `air_health` stays `100.0` every single month across all 36 months on both seeds.
   - **Reproduce:** Inspect `totals["air_health"]` after the `equipment` event on either seed.

9. **Uncapped 1% operator stake in `repair-yard` hands a deck-housing welder 5.86M in Year 1.**
   - **Seed/Date:** Seed 227, day 360.
   - **Exact numbers:** `petra-solis` (wage 72, starting cash 1,180, living at `old-company-decks-3` at 3 scrip/day) ends Year 1 with `5,857,426` scrip (`engine.py:121`, `2948`). `chidi-okonkwo` (1% of `hiring-hall`) ends at `554,538` while cutting worker pay `54 → 46`.
   - **Reproduce:** Run `Simulation.new(227, 5000)` for `360` days and check `people["petra-solis"]` and `people["chidi-okonkwo"]`.

10. **Individuals skip `hh-service`, `basic-medicine`, and dependent support, distorting budgets against cohorts.**
    - **Seed/Date:** Seed 227, Year 1.
    - **Exact numbers:** Kofi saves `+394.0/mo` and quadruples wealth (`4,200 → 18,273` by Y3) while station median savings drops `1,160 → 662`.

---

## Missing Choices (Ranked by Impact on This Life)

1. **Real Council budget controls & visibility (taxes, debt, contracts, relief, air levy, reserve target)** — Without seeing or setting tax rates, borrowing, or spending priorities, playing a councillor is just watching a salaried clerk eat vats food.
2. **Elections, recalls, and survival in office** — Zero election, recall, or impeachment mechanics exist anywhere in `methuselah/society/`. A councillor cannot lose office through a bad year, so staying in office has no stakes.
3. **Water Agreement renewal & dock-sale negotiation** — Kofi's world-bible hook (negotiating to sell a dock) and the Year-1 crisis (2181-08-14 treaty expiry) have no decision, offer, counteroffer, or vote.
4. **Founding-share / proxy / duty-clause politics** — No way for a councillor to challenge proxy blocks, enforce the duty clause, block "the Closing", or trade favors with named Houses (`60` houses sit completely disconnected from Kofi's ties).
5. **Anti-corruption / auditing / patronage choices** — When `chidi-okonkwo` drains 642k from `hiring-hall` while wages drop, Kofi cannot investigate, fine, expose, or collude with him.
6. **Constituent pressure & trust feedback** — Kofi's ties (`mirembe-castellanos`, `chidi-okonkwo`, `adaeze-rao`) never moved a single trust point in 3 years on either seed.

---

## Exploits Found

1. **Smartest legal route — acquire a 1% stake in a vital monopoly (`repair-yard`) or buy ruined founding certificates:**
   - Steps: `petra-solis`'s 1% equity in `repair-yard` (`engine.py:121, 2948`) turns 1,180 starting scrip into `5,857,426` scrip in Year 1 with zero risk, zero debt, and 3 scrip/day rent.
   - Ruin-share arbitrage: at day 360 on seed 227, `last_water_royalty_per_share = 17/mo` (`204/yr`). Ruined holders sell whole certificates for `sale_p = max(500, adv_per_share * 3) = 510` scrip (`2181-08-09` logged exactly `1` sold for `510`). That is a **40% annual cash yield** on water royalties alone (2.5-year payback), before any council share grant (`~500 scrip/share` per payout in seed 227 Y3).
2. **Crooked route — non-bank proxy dividend hijack (no counterplay):**
   - Steps: In `_run_monthly_council_budget()` (`engine.py:4144, 4189`), `council-share-grant` sends the payout to `r.proxy` whenever `r.proxy` is a non-bank employer (such as `occator-refinery`), **not** to the actual shareholder `r.holder`. Paying a 1-year `adv_per_share = 170` proxy advance gives `occator-refinery` both the vote and any civic share grant (`~500 scrip × 3 payouts = 1,500 scrip` on seed 227 Y3 — **8.8× return in one year**). Because `usna-finance` is a bank, it does *not* get the grant, creating an arbitrary loophole favoring local firms. There is no shareholder lawsuit, recall, or counterplay.
3. **Crooked route — operator extraction during decline (no counterplay):**
   - Steps: Hold 1% of `hiring-hall` (`chidi-okonkwo`) and take uncapped `owner-draw` (`642,131` in 4 months) while slashing worker wages (`54 → 46`) as the firm's cash drains (`280M → 84.5M`). No strike, audit, vote-out, or clawback exists.
4. **Misleading contract exploit:** Triggering `renew_water_agreement=True` prints `"18 scrip/t"` in the event feed while locking America in at `12 scrip/t` for ten more years.

---

## One Change I Would Make First

**Replace the silent `[65%, 115%]` cash deadband in `_run_monthly_council_budget()` with a mandatory monthly Council budget session exposed in `Station.snapshot()`** — publishing tax rates, debt, bloc weights, pending Water Agreement terms, and active deficits (plus fixing the `by_proxy` typo, `expire_proxies()` event ordering, and `fixed_price` on renewal), and forcing a real bloc choice whenever unemployment, defaults, or a vital firm's cash crosses a crisis threshold, not only when `council.cash` leaves the band. Until the Council actually meets during a bad year and a player can see its ledger, there is no councillor role to play.
