# Stage 1 Design: `methuselah/station/`

Short technical design for Stage 1 of the living-station rebuild (`docs/rebuild-plan.md`). Covers one complete physical and financial chain on Ceres: imported reactor fuel and polar ice -> power, water, oxygen, ship propellant, and vat food -> air and buried spinning homes -> one visiting ship class -> wages, tax, rent, food bills, one secured loan, and one dividend, plus one fixed Stage 5 workshop placeholder.

---

## 1. Units (All Exact Integers)

| Quantity | Unit | Definition & Basis |
|---|---|---|
| Time | `day` | 1 day = 24 h (1,440 min); 1 month = 30 days; 1 year = 365 days; opens `2180-08-14` (day 0). |
| Money | `scrip` | Whole-integer account unit (`~1 scrip ≈ $1 USD` 2025 purchasing power). One bank balance per party (no split cash/savings). |
| Electricity | `MWh` | Electrical energy (`1 GW = 24,000 MWh/day`). Generated and allocated once per day; **not** an unbounded warehouse stock. |
| Waste heat | `MWh_th` | Thermal heat rejected to space radiators (`2 MWh_th` per `1 MWh_e`, `checks/ships.md`). |
| Reactor fuel | `g` | Grams of imported breeder fissile fuel (`1,000,000 g = 1 t = 1 GW-yr = 8,760,000 MWh`, `checks/ceres.md`). |
| Ice / Water | `t` | Metric tonnes of recoverable polar water ice (`1 t ice -> 1 t liquid water`, rock tailings left on site). |
| Oxygen | `t` | Metric tonnes of breathable gaseous O2. |
| Propellant | `t` | Metric tonnes of cryogenic LOX/LH2. |
| Food | `meal` | 1,250 kcal vat + hydroponic meal (`2 meals/person/day = 2,500 kcal/day`, `checks/life.md`). |
| Parts | `unit` | Standardized industrial/ship/habitat repair & fabrication part (seals, pumps, valves, filters, boards). |
| Workshop unit | `unit` | Standardized ship/stock-parts assembly built by `belt-workshop-placeholder` for off-station buyers. |

---

## 2. Single-Source Recipes (Used by Both Planning and Execution)

Output is strictly `min` across every input, power allocation, worker shifts, and hardware cap. Zero floors.

| Recipe ID | Producer | Batch Output | Inputs per Batch | Shifts | Waste Heat | Source / Basis |
|---|---|---|---:|---:|---:|---|
| `power_generation` | `ceres-power` | `219 MWh` power | `25 g` fuel, `1` part | `4` | `438 MWh_th` | Exact `1 t/GW-yr` (`25 g -> 219 MWh`, `checks/ceres.md`); `0.50 FTE/MW` across 7×4 GW parks (`checks/work.md`, EPA Table 16); `2 GW_th/GW_e` (`checks/ships.md`). |
| `ice_melting` | `polar-ice` | `100 t` water | `100 t` polar ice, `30 MWh` power, `1` part | `3` | — | Polar ice >50° lat (`checks/ceres.md`, NOT Occator); `0.16 MWh/t` pure melt + `0.14 MWh/t` rock gangue heating = `0.30 MWh/t` (`checks/ships.md`); `33.3 t/shift` (`checks/work.md` LBNL `26–74`). |
| `propellant_electrolysis` | `propellant-plant` | `50 t` propellant | `50 t` water, `325 MWh` power, `1` part | `3` | — | Incremental `6.50 MWh/t` (electrolysis `5.0–5.5` + cryo liquefaction `1.0–1.5`, melting already paid, `checks/ships.md` range `6.0–7.5`). `16.7 t/shift` (assumption, range `10–30`). |
| `oxygen_generation` | `air-plant` | `8 t` oxygen (+`1 t` H2 vented) | `9 t` water, `50 MWh` power, `2` parts | `10` | — | Exact H2O->O2 stoichiometry (`9/8 = 1.125` vs `1.126`); `5.56 MWh/t H2O` gaseous electrolysis (`checks/ships.md`); `0.895 kg O2/p/d` (`checks/life.md` BVAD 2022). |
| `air_scrubbing` | `air-plant` | `10,000` person-days scrubbed | `160 MWh` power, `15` parts | `50` | — | `1.00 GW` (`24,000 MWh/d`) scrubbing/circulation for 1.5M people (`port-paper-check.md`); `10k` total air staff (`6.7/1,000`, above Earth floor `0.94–1.5`, `checks/work.md`). |
| `vat_food` | `ceres-vats` | `2,000` meals | `2 t` water, `32 MWh` power, `1` part | `18` | — | `48,000 MWh/d = 2.00 GW` for 3M meals/d (`checks/life.md` Leger et al. 2021: `1.6–2.8 GW` with 55% RNA filtration); `30k` staff (assumption, `3.9%` of workers > `2.37%` open-field floor). |
| `habitat_heating` | `ring-housing` | `15,000` person-days heated | `100 t` water, `300 MWh` power, `120` parts | `320` | — | `1.25 GW` essential ring heat/lighting (`0.020 MWh/p/d`); `10,000 t/d` water makeup (2% loss of `333 L/p/d`, `checks/life.md`). |
| `ship_call` | `port-yard` + `propellant-plant` + `polar-ice` | `1` completed `belt-bulker` call | `870 t` prop, `1,100 t` water, `120` parts, `285 MWh` shore power | `250` | — | `63 calls/day` (`23,000/yr`): `20.0M t/yr` prop, `25.3M t/yr` water (`port-paper-check.md`, `checks/work.md`). Missing any input turns ship away unpaid. |
| `workshop_fabrication` | `belt-workshop-placeholder` | `10` workshop units | `2 t` water, `120 MWh` power, `100` parts | `1,000` | — | **Stage 5 placeholder** (`630` fixed batches/d = `630k` staff, `3.15 GW`, `63k parts/d`). Never resizes dynamically. |

### Power Allocation Policy (Rule 4)
1. **Installed capacity**: 7 reactor parks × `4.0 GW` (`96,000 MWh/d` each) = `28.0 GW` (`672,000 MWh/d`, ~11.5% spinning reserve over `25.1 GW` baseline load).
2. **Default priority order** (set by `ceres-council`, changeable via recorded command): `("air", "heat")` — `air-plant` (`32,400 MWh/d`) first, `ring-housing` essential heat (`30,000 MWh/d`) second, billed at regulated base tariff (`11 scrip/MWh`).
3. **Spare power auction**: All remaining capacity goes to sealed bids submitted through one shared function `submit_power_bid(bidder_id, qty_mwh, max_price, on_credit)` used identically by companies and individuals, clearing at uniform price (`max(base_tariff, highest_rejected_bid)`), with identical non-payment penalties (open invoice + 10% late fee + 30-day bid suspension + credit block).

---

## 3. Population, Groups, Named People & Voyage Pipelines

- **Population**: `1,500,000` residents (`776,000` employed = `51.7%`, within `48–60%` in `checks/work.md`; `64,000` unemployed = `7.6%` of labor force; `660,000` dependents = `44.0%`).
  - Core Stage 1 chain employs **`146,000`** workers (supporting ~`282,000` residents, matching the `150k–400k` port benchmark from Rotterdam/Singapore in `checks/work.md`).
  - `belt-workshop-placeholder` employs **`630,000`** workers on a fixed outside order book.
- **20 named people**: Stored in the **same** `ResidentUnit` structure (`count=1`, `is_named=True`) as aggregate groups (`count=N`, `is_named=False`), executed by the exact same daily budget, tax, family-support, food, rent, loan, power-bid, and health functions.
- **Voyages & cargo already en route at Day 0**:
  - `reactor_fuel` (Earth): 300–540 d freight (170–240 d express), Earth synodic window every 467 days (`15.4` mo, `checks/ships.md`). Opens with 500 days on hand + 2 shipments en route.
  - `parts` (Mars/Belt): Mars 130–210 d fast / 300–520 d freight (synodic window 1,161 d / `38.2` mo), Belt local 60–150 d. Opens with 45 days on hand + staggered inbound manifests en route.
  - Visiting ships (`belt-bulker`): decide daily from Ceres voyage margin (`360k` rev − `140k` voyage opex − Ceres bill − delay cost − missed-fill risk) vs. quoted `24 Themis` rival (`~248k` landed + detour, finite capacity).

---

## 4. Worked by Hand: One Ordinary Day & One Full Month (30 Days)

### Physical Flows (1 Ordinary Day, 63 Ship Calls, Full Workshop)
- **Water**: `1,512` (O2) + `10,000` (housing) + `3,000` (food) + `54,850` (propellant) + `1,260` (workshop) + `69,300` (ships) = **`139,922 t`** used -> `1,400` ice batches produce **`140,000 t`** (`+78 t` stock).
- **Propellant**: `1,097` batches produce **`54,850 t`**; 63 ships take `63 × 870 = 54,810 t` (`+40 t` stock).
- **Oxygen**: `168` batches produce **`1,344 t`** (`+168 t` H2 vented); 1.5M residents consume `1,343 t` (`+1 t` stock).
- **Food**: `1,500` batches produce **`3,000,000 meals`**; 1.5M residents eat `3,000,000 meals`.
- **Power**: `32,400` (air) + `30,000` (heat) + `48,000` (food) + `42,000` (ice) + `356,525` (prop) + `17,955` (port) + `75,600` (workshop) = **`602,480 MWh`** (`25.10 GW`) delivered -> `2,752` power batches generate **`602,688 MWh`** (`208 MWh` curtailed), burning **`68,800 g`** reactor fuel (`25.11 t/yr`) and rejecting **`1,205,376 MWh_th`** (`50.22 GW_th`) waste heat.
- **Parts**: `2,586` (air) + `12,000` (housing) + `1,500` (food) + `1,097` (prop) + `1,400` (ice) + `2,752` (power) + `7,560` (ships) + `63,000` (workshop) = **`91,895 parts/day`** imported at `120` and supplied by `port-yard` at `140`.

### Prices, Wages & Loans
- **Base prices**: `reactor_fuel` `30/g` (import), `parts` `120` import / `140` local, `power` `11/MWh`, `water` `16/t`, `propellant` `135/t`, `food` `3/meal`, `air tariff` `2.2/res/day` (`3,300,000/d` paid by Council), `berth/yard fee` `65,000/call`, `workshop order` `18,500/unit`.
- **Rents** (per resident/day): `company-decks` `6` (44%), `inner` `9` (28%), `middle` `14` (20%), `outer` `26` (8%) -> `15,060,000/d` (`10.04/res/d` avg).
- **Taxes**: `6%` income tax (`600 bps`), `18%` corporate profit tax (`1,800 bps`).
- **Loans**: (1) `ring-housing` owes `ceres-credit` `18,000,000,000` at `6%` APR (`90M/mo = 3M/d` interest); (2) **Secured share loan**: named founding shareholder `person:sh-01` (50 shares) + shareholder cohort owe `europe-bank` (external lender!) `60,000,000` at `6.5%` APR (`325,000/mo`), secured by numbered certificates in `ShareRegistry` valued at `12,000 scrip/share`.

### Hand-Worked Daily & 30-Day Monthly Books (scrip)

| Actor | Staff (Wage) | Daily Rev | Daily Cost | Daily Net (after 18% tax) | 30-Day Rev | 30-Day Cost | 30-Day Net |
|---|---:|---:|---:|---:|---:|---:|---:|
| `ceres-power` | 14,000 (`210`) | 6,627,280 | 5,389,280 | +1,015,160 | 198,818,400 | 161,678,400 | +30,454,800 |
| `polar-ice` | 5,000 (`200`) | 2,238,752 | 1,658,000 | +476,217 | 67,162,560 | 49,740,000 | +14,286,500 |
| `propellant-plant` | 5,000 (`210`) | 7,399,350 | 6,002,955 | +1,145,044 | 221,980,500 | 180,088,650 | +34,351,317 |
| `ceres-vats` | 30,000 (`160`) | 9,000,000 | 5,586,000 | +2,799,480 | 270,000,000 | 167,580,000 | +83,984,400 |
| `air-plant` | 10,000 (`200`) | 3,300,000 | 2,742,632 | +457,042 | 99,000,000 | 82,278,960 | +13,711,253 |
| `ring-housing` | 36,000 (`160`) | 15,060,000 | 10,930,000 | +3,386,600 | 451,800,000 | 327,900,000 | +101,598,000 |
| `port-yard` | 20,000 (`190`) | 16,960,300 | 15,024,905 | +1,587,024 | 508,809,000 | 450,747,150 | +47,610,717 |
| `belt-workshop-placeholder` | 630,000 (`155`) | 116,550,000 | 107,321,760 | +7,567,157 | 3,496,500,000 | 3,219,652,800 | +227,014,704 |
| `ceres-council` | 26,000 (`190`) | 11,482,826 | 8,240,000 | +3,242,826 | 344,484,780 | 247,200,000 | +97,284,780 |

- **Monthly water dividend** (`polar-ice`, 50% of post-tax net after 45-day working-capital reserve check): **`7,143,250 scrip/month`** (`119 scrip/share` across `60,000` numbered founding shares, remainder retained).
- **Ship call bill** (`belt-bulker`): `117,450` prop + `17,600` water + `16,800` parts + `65,000` berth/yard = **`216,850 scrip/call`**.
- **Households (1.5M)**: Gross payroll `123,940,000/d` (`3,718.2M/mo`); income tax `-7,436,400/d`; net wages `116,503,600/d`. Workers contribute `20%` of net wage (`23,300,720/d`) to the explicit family-support pool -> `35 scrip/dependent/day` for `660,000` dependents (covers food `6` + rent `6–14`). Food + rent = `24,060,000/d`.
- **Honest Stage 1 Imbalance Note (Rule 11)**: Because Stage 1 omits consumer imports (medicine, drugs, electronics, variety food, clothing) and domestic retail/clinic/transit sectors, employed households run a large saving surplus (~`92M/d`) and Ceres runs a large external surplus (`+117M/d` = `130.2M` exports vs `13.1M` imports). Unemployed residents (`64,000`, or `379,000` when the workshop is halved) earn `0` and receive no dependent pool transfer, so they still drain savings and enter real arrears/hunger.

---

## 5. Key Assumptions & Ranges (Not Directly From Checks)

| Assumption | Value | Plausible Range | Note |
|---|---:|---|---|
| Breeder fuel landed price | `30 scrip/g` | `10–60 scrip/g` | Earth export + freight + licensing; yields `3.42 scrip/MWh` fuel cost. |
| Imported parts landed price | `120 scrip/unit` | `60–220 scrip/unit` | Composite valve/pump/seal/board unit. |
| Vat food worker productivity | `111 meals/shift` | `60–200` | Above Earth farm floor (`2.37%`) for automated SCP + hydroponic greens. |
| Propellant plant labor rate | `16.7 t/shift` | `10–30 t/shift` | Automated electrolysis + cryogenics. |
| Port shore power per call | `285 MWh/call` | `150–500 MWh` | Cranes, drydock welding, docked ship shore power (`0.75 GW` at 63/d). |
| Workshop fixed order book | `6,300 units/d` | `3,150–6,300` | Stage 5 stand-in (`630k` workers); tested at `1.0x` and `0.5x`. |
| Rival (`24 Themis`) base quote | `248,000 scrip/call` | `220k–280k` | Higher remote outpost capex + detour vs Ceres's `216,850` base bill; finite capacity `20 calls/d`. |
| Family dependent support share | `20%` of net wage | `15–35%` | Stage 1 uniform rule shared by groups and named workers until Stage 2 explicit households. |

---

## 6. What Stage 1 Leaves Out (Deferred to Stages 2–5)

- **Stage 2**: Explicit multi-person households (children, partners, shared rent), skill progression, hiring by voucher/certificate, small shops and business churn.
- **Stage 3**: Player/AI personal life choices (job switching, raises, opening stalls, training, leaving Ceres).
- **Stage 4**: Great-house heads/heirs/rivals, council elections, share-proxy politics, August 2181 Water Agreement vote, bribes, audits, scandal.
- **Stage 5**: Full shipbuilding & 12-component stock-parts industry replacing `belt-workshop-placeholder`, mineral deposit accessibility depletion, multi-class ship fleets, consumer/drug/chip/robot imports, and other Solar System settlements.
