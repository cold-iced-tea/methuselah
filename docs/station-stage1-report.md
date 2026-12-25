# Stage 1 Report: `methuselah/station/`

- **Branch**: `cold-iced-tea/station-core`
- **Design doc**: `docs/station-design.md` (`014802d`)
- **Implementation commits**: `e6358cc` (core primitives), `ddc7546` (engine, power market, port, independent checker), `6d31977` (automated tests)
- **Full test suite**: `python3 -m tests.run --workers 4` — **647 / 647 PASS** across 200 shards (including all 14 Stage 1 tests in `tests/unit/test_station.py`, zero changes to `methuselah/society/`).
- **Speed**: ~11.1 s per 10-year world (~27× faster than the 5-minute target).

---

## 1. What Works

- **Complete Stage 1 physical & financial chain** in stdlib Python (`methuselah/station/`, zero imports from `methuselah/society/`):
  - Imported Earth breeder `reactor_fuel` (`25 g -> 219 MWh_e + 438 MWh_th` waste heat, exact `1 t/GW-yr`) + polar ice >50° lat (`100 t ice + 30 MWh + 1 part -> 100 t water`) -> `power`, `water`, `oxygen` (`9 t water + 50 MWh -> 8 t O2 + 1 t H2 vented`), cryogenic `propellant` (`50 t water + 325 MWh -> 50 t LOX/LH2`, `6.5 MWh/t` incremental), `vat_food` (`2,000 meals` at `32 MWh` = `2.00 GW` for 3M meals/day), `air_scrubbing`, `habitat_heating`, and one visiting ship class (`belt-bulker`, `63 calls/day` baseline needing `870 t` propellant, `1,100 t` water, `120` parts, `250` yard shifts, `285 MWh` shore power).
  - Wages, income tax, corporate profit tax, ring rent, food bills, bilateral loans (`ceres-credit` habitat loan + `europe-bank` share-secured loan backed by numbered certificates in `ShareRegistry`), and `polar-ice` monthly founding-share water dividend (computed after interest accrual and before clearing monthly cost counters, preserving a 45-day working-capital reserve).
  - **1,500,000 residents**: aggregate groups + 20 named people running through the exact same `ResidentUnit` class, daily budgets, tax, family-support pool, food, rent, health, strike, and monthly turnover rules.
  - **One fixed Stage 5 placeholder employer** (`belt-workshop-placeholder`): `630,000` workers at `workshop_scale=1.0` (`315,000` at `0.5`) with a fixed outside order book consuming real workers, `3.15 GW` power, water, and `63,000 parts/day`. Never dynamically resizes.
- **All 11 Stage 1 rules verified by automated tests**:
  1. Single-source recipes (`recipes.py`) shared by planning, runtime, and independent checker; zero floors.
  2. Atomic sale postings (`ledger.post_good_sale` / `post_service_sale`) updating both parties, stock, and weighted-average COGS; nothing paid unless delivered.
  3. Open invoices stay open until paid, defaulted, or forgiven on both books (survive partner cutoffs); bilateral loans store both `borrower_id` and `lender_id`; credit refusal blocks delivery; share-collateral foreclosure seizes exact shares at agreed valuation (`12,000 scrip/share`) and releases liens cleanly on full payoff.
  4. Single daily power allocation (`power.py`): explicit `PowerPolicy` defaults to `("air", "heat")`; `ceres-council` can change priority order via recorded `SetPowerPolicy`; remainder clears in a uniform-price auction where a person and a company bid via the exact same `submit_power_bid` and face identical non-payment penalties (`10%` open fine invoice, 30-day bid ban, credit refusal).
  5. Demand planning uses `orders_received` (including refused/short-filled) + `min_restart_stock` + replacement-cost pricing; 60-day empty-tank propellant shutdown recovers production and ship calls with zero bailout.
  6. Visiting ships (`port.py`) decide purely from voyage margin vs. quoted `24 Themis` rival (real prices, delays, missed fills); air quality and unemployment never enter `port.py` directly.
  7. Lack of air, food, or heat degrades health and triggers worker strikes, sickness absenteeism, and autonomous spare-power bids within cash means.
  8. All queries (`person`, `group`, `report`, `snapshot`, `events_since`) are pure: reading every person/group/report daily for 365 days is byte-identical to an unwatched run.
  9. Atomic save/load (`temp + fsync + os.replace`) checks `schema_version` and `rules_version`; loading at Day 45 and running 400 days across month/year boundaries is byte-identical to never saving.
  10. Zero silent rescues or overdrafts; outside support exists only via named `SupportContract` (`0` drawn in all runs).
  11. Independent `checker.py` (verified via AST test to import no engine modules) reconciles mass, energy, waste heat, recipes, invoices, loans, bank BS, external clearing, and 60,000 contiguous shares every single day.

---

## 2. Ten-Year Results (180-Day Warm Start + 3,650 Days)

Placeholder size at `1.0x`: `belt-workshop-placeholder` = `630,000` staff (`81.19%` of `776,000` jobs; core Stage 1 chain = `146,000` jobs). At `0.5x`: `315,000` staff (`68.33%` of `461,000` jobs).

| Seed | Workshop | Wall | End Pop (Deaths) | Emp % | Service Fail Days (air/heat/food/pwr/port) | Reactor Faults | Calls Completed (Refused) | Open Bills / Defaulted (scrip) | Ext Reserves (B) | Outside Support | Savings/Person (W / U / D) |
|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---|
| 101 | 1.0x | 11.1s | 1,500,000 (0) | 51.73% | 0 / 0 / 0 / 35 / 0 | 2 | 240,887 (0) | 0 / 0 | 447.0B | 0 | 374.6k / 361.3k / 76.8k |
| 202 | 1.0x | 11.2s | 1,500,000 (0) | 51.73% | 0 / 0 / 0 / 32 / 0 | 2 | 241,201 (0) | 0 / 0 | 446.5B | 0 | 374.6k / 361.3k / 76.8k |
| 303 | 1.0x | 11.2s | 1,500,000 (0) | 51.73% | 0 / 0 / 0 / 11 / 0 | 1 | 241,838 (0) | 0 / 0 | 447.4B | 0 | 374.6k / 361.3k / 76.8k |
| 404 | 1.0x | 11.2s | 1,500,000 (0) | 51.73% | 0 / 0 / 0 / 0 / 0 | 0 | 241,883 (0) | 0 / 0 | 447.4B | 0 | 374.6k / 361.3k / 76.8k |
| 505 | 1.0x | 11.1s | 1,499,999 (1) | 51.73% | 0 / 0 / 0 / 13 / 0 | 1 | 241,828 (0) | 0 / 216 | 447.8B | 0 | 374.6k / 361.3k / 76.8k |
| **101** | **0.5x** | **11.3s** | **1,499,998 (2)** | **30.73%** | **0 / 0 / 0 / 8 / 0** | **3** | **241,883 (0)** | **147.1M / 4.71B** | **239.4B** | **0** | **240.3k / 158.1k / 25.6k** |

### Traceable Bad Outcomes (Not Hidden)
- **Seed 505 (1.0x)**: One named unemployed resident (`19/20` alive) drew an unlucky ~5-month spell without winning a monthly frictional hire roll, exhausted their `2,800` opening balance, defaulted on `216 scrip` of rent, went hungry, and died.
- **Seeds 101, 202, 303, 505 (1.0x)**: Unplanned logged reactor park faults (`radiator_coolant_pump_fault`, 10–28 days offline) triggered 11–35 days of power curtailment on the marginal bidder (`propellant-plant`), briefly reducing ship calls (`240,887` vs `241,883`) while life support stayed at 100%, followed by clean self-recovery.
- **Halved workshop (`seed=101`, `0.5x`)**: Fixed placeholder stayed at `315,000` staff, leaving `378,998` unemployed (`30.73%` employment). Dependent family-support dropped ~40% (~`21/d` vs `35/d`), leaving outer-ring dependents unable to cover `26/d` rent + `6/d` food -> **`4.71B scrip` in defaulted rent bills** (`147.1M` still open), both unemployed named people (`18/20` alive) starved during prolonged joblessness, and household savings & external reserves fell sharply.

---

## 3. Assumptions Made (With Plausible Ranges)

All parameters and sources live in `methuselah/station/config.py` (`PARAMETER_METADATA`):
- **Breeder fuel landed price**: `30 scrip/g` (`10–60 scrip/g`; gives `3.42 scrip/MWh` fuel cost).
- **Imported composite parts price**: `120 scrip/unit` (`60–220 scrip/unit`), resold locally by `port-yard` at `140` base.
- **Polar ice mining labor**: `33.3 t/shift` (`26–74` LBNL range in `checks/work.md`); melting `0.30 MWh/t` (`0.16` pure ice + `0.14` rock gangue heating, `checks/ships.md`).
- **Propellant labor rate**: `16.7 t/shift` (`10–30 t/shift`); energy `6.50 MWh/t` incremental (`6.0–7.5` range in `checks/ships.md`).
- **Vat food labor**: `30,000` workers (`111 meals/shift`, range `60–200`); power `2.00 GW` (`1.6–2.8 GW` in `checks/life.md`).
- **Port shore power**: `285 MWh/call` (`150–500 MWh/call`); berth/yard labor `250 shifts/call` (`180–350`).
- **Rival `24 Themis` base quote**: `248,000 scrip/call` (`220k–280k`), initial finite capacity `20 calls/day` (`10–35`).
- **Family dependent support pool**: `20%` of net wages (`15–35%`), applied identically to groups and named workers until Stage 2 explicit households.
- **Stage 5 placeholder workshop**: `6,300 units/day` (`630k` workers, `3.15 GW`, `63k parts/day`, fixed outside price `18,500 scrip/unit`).
- **Opening loans**: `18B` domestic `ceres-credit` habitat loan (`6.0%` APR) + `60M` external `europe-bank` share-secured loans (`6.5%` APR, `12,000 scrip/share` foreclosure value).
- **Monthly frictional turnover**: `2.0%/month` quit & rehire churn (BLS JOLTS, `checks/work.md` & `checks/money.md`).

---

## 4. What I Would Doubt First

1. **Large household & external reserve accumulation (`+374k scrip/worker`, `+447B` reserves over 10 years)**: Omitting Stage 2–5 consumer imports (medicine, long-life drugs, electronics, variety food, clothing, robots) and domestic retail/clinic/transit sectors leaves employed workers saving ~75% of net income and Ceres running a massive trade surplus. This is honest to Stage 1's narrow basket, but makes employed households far too cash-buffered against multi-month shocks compared to reality.
2. **Cohort-pooling variance vs. named individuals during unemployment**: Monthly 2% frictional turnover mixes wealthy former workers' savings into `group:unemployed:*`, lifting the aggregate unemployed average to `361k/person` (so the aggregate group never starves even at `0.5x` workshop), whereas an individual named unemployed person starting with `2,800 scrip` can still starve if they miss 4–5 monthly hire rolls (as seen on seed 505 and `0.5x`). Stage 2 explicit households and per-household wealth buckets will make unemployment distress much more realistic across cohorts too.
3. **Placeholder dominance (`81.2%` of jobs)**: `belt-workshop-placeholder` dwarfs the port chain (`146k` jobs) and absorbs `68.5%` of Ceres's parts imports, which can dampen port-shock macro feedback until Stage 5 replaces it with real shipbuilding and multi-component parts chains.
4. **Fixed nominal wages, rents, and static demographics**: Wages and ring rents do not yet clear dynamically (Stage 3), and population changes only via extreme-harm mortality (no normal births/deaths/migration yet).
5. **Single composite `parts` good**: Treating ship repair parts, scrubber filters, reactor valves, and workshop shipbuilding components as one fungible `parts` pool means a workshop parts crunch and a scrubber filter shortage are currently the same tank (mitigated only by `port-yard`'s explicit vital-first 7-day reserve). Stage 5's 12-component split will make bottlenecks far sharper.
