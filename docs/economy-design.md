# Ceres Economy Design (2180, Stock-Flow Consistent Core)

Phase 1 design document for rebuilding the money, banking, pricing, firm, and trade core of `methuselah/society/`. Nothing in code is changed yet. All numbers below are verified in whole scrip (shown in millions, **M**, for readability; the engine stores exact integers).

---

## 1. Why the Previous Core (`1140349`) Broke

Every failure seen in the 10-year runs traces to a specific structural flaw in `engine.py`, not tuning:

| Symptom in `1140349` | Root cause in code |
|---|---|
| **>1M defaults in 2 years, then zero lending forever + 7.9B idle at `ceres-credit`** | Deposits (`c.deposit`, `p.deposit`) were a side counter, not a bank liability matched against loans and equity. `_run_monthly_credit_cohorts` blindly pushed 45% of `lendable` to *all* cohorts with no underwriting (DSTI/credit check). Write-offs deleted `cohort_loan_balance` without reducing bank equity, while `reserve_floor = 0.25 * total_dep` kept growing as deposit interest accrued until lending stopped permanently. |
| **Caretaker paid 1,521/day at Old Company Decks** | `_run_monthly_cohort_life` raised wages whenever `runway = cash / payroll > 34`, even at **full staff**. Because `deck-housing` collected rent from ~660,000 people with only 27 staff, its wage compounded +3.5%/month indefinitely (`44 * 1.035^120 ≈ 2,700`). |
| **Small firms open for years with 0 staff** | `_run_labor_market` set `est = max(1, staff * wage)`. At `staff == 0`, payroll was 1 scrip/day, so an empty firm with 2 scrip never hit insolvency and stayed `"open"` forever. |
| **Dock hand with 324,000 saved** | Uncapped wage compounding plus founding-share water royalties/dividends leaking onto ordinary workers without balanced import drains (no Earth long-life drugs/doses, no chips/robots/metals). |
| **Prices returning to base** | `_update_prices` adjusted `g.price` purely by `stock / (used_per_day * target_days)` using fixed fractions of `g.base_price`, ignoring wages, input costs, energy, and depreciation. |
| **Shareholders at 6M each** | `occator-refinery` ran a one-way water-export faucet with `50–75%` of *raw cash excess* dumped into 60,000 shares every month instead of paying a bounded share of **net accounting profit** after depreciation, inputs, taxes, and debt service—and there were no Earth long-life clinic stays or maintenance doses absorbing family wealth. |
| **Oversized starter firms** | Starting employer cash was blindly multiplied by `scale = 3000`, giving `wanjiru-counter` (19 staff) 42M scrip and `deck-housing` (27 staff) 78M scrip. |

---

## 2. Design Sources: What We Borrowed and What We Adapted

Per `docs/economy.md` (Kash, 2026-12-24), we borrow the **design**, not code, from two benchmark papers:

### From Caiani, Godin, Caverzasi, Gallegati, Kinsella & Stiglitz (2016)
*“Agent based-stock flow consistent macroeconomics: Towards a benchmark model,” JEDC 69, 375–408 (the JMAB benchmark).*
- **Double-entry SFC matrices:** Separate **Balance Sheet**, **Transaction Flow Matrix (TFM)** with firm current vs. capital accounts, and a **Revaluation / Write-off** step for loan defaults.
- **Endogenous money:** Loans *create* bank deposits (`+Loan` asset, `+Deposit` liability); principal repayments *destroy* them; defaults write down loans against **bank equity**, not a phantom cash pile.
- **Bank capital adequacy & credit rationing:** Lending is constrained by **Capital Adequacy Ratio (`CAR = Equity / Risk-Weighted Loans`)** and liquidity reserves, not a naive `cash - 0.25 * deposits` floor. A bank that takes losses tightens spreads and slows new lending—it **can lose money and still lend**.
- **Markup pricing & adaptive expectations:** Firms price at `unit_cost * (1 + markup)`, where `markup` moves with inventory coverage and demand pressure rather than snapping back to a hardcoded base price.
- **Wage rigidity / vacancy response:** Wages respond to *actual unfilled vacancies*, labor tightness, and local cost of living—never to idle cash ratio alone.

### From Poledna, Miess, Hommes & Rabitsch (2023)
*“Economic forecasting with an agent-based model,” European Economic Review 151, 104306.*
- **Small open economy closure:** Explicit Rest-of-World trade accounts linking exports, imports, net factor income, and domestic bank deposits/external reserves (here split into Earth, Mars, and Metal Belt).
- **Dual insolvency rule:** A firm enters bankruptcy when **both** illiquid (`cash < 0` or unable to meet payroll/debt/fixed overhead) **and** balance-sheet insolvent (`equity < 0`)—or carries zero staff and cannot cover fixed overhead past a grace period. Failed firms write off debt against bank equity and exit or are auctioned.
- **Scale via calibrated sector accounts + heterogeneous agents:** Initial stocks and flows match consistent sector-account ratios (ESA-style calibration), with firms/banks/government/households sharing unified accounting identities.
- **What we deliberately leave out:** No central bank policy-rate Taylor rule (Ceres is an independent Belt port with no sovereign central bank; USNA clearing dominates external settlement), no full firm-by-firm input-output matrix (we use a compact 9-good input recipe table), and no population simulation inside Earth/Mars/Belt (partners are totals, per spec).

### From `docs/economy.md` & `docs/history.md`
- **Triangular Solar System trade:** Earth (long-life clinics/doses, chips, robots, credit, insurance), Mars (food, plastics, bulk manufactures ↔ propellant, repairs), Metal Belt (metals, structural parts ↔ water, food, crews).
- **Real transit & stale prices:** Cargo shipments sit in a **Goods-in-Transit (GIT)** ledger with real voyage times; partner price beliefs are delayed by light-time/ship-time.
- **2180 ownership:** Start `2180-08-14`, ~1.5M people, 60,000 numbered founding shares, **USNA holds ~30% of Ceres's finance**, **2151–2181 Water Agreement** (`100M t/yr` first call at `18 scrip/t` expiring `2181-08-14`).

---

## 3. Sectors & Starting Balance Sheet (`t = 0`, `2180-08-14`)

### The 9 Sectors
| Symbol | Sector | Description |
|---|---|---|
| `H_ns` | Non-shareholder households | **1,440,000** residents (96%), carried as whole-number cohorts + promoted individuals. |
| `H_sh` | Founding-shareholder households | **60,000** certificate holders (4%, 1 share each): ~38% serious stewards, ~62% checked-out. |
| `F` | Ceres non-financial firms | Refineries, power, vats, housing, port, docks, yard, clinics, shops, shipping, salvage, ventures. |
| `B_c` | Ceres Credit Union | Domestic cooperative clearing bank (**70.0%** of deposits & loans), locally owned by `H_sh`. |
| `B_u` | USNA Finance Branch | American bank branch (**30.0%** of deposits & loans), 100% owned by Earth/USNA (`E`). |
| `G` | Ceres Council | Civic offices, registry, public air plant, taxes, public infrastructure. |
| `E` | Earth (total) | USNA shipping/finance/chips, Europe long-life clinics & doses, Japan robots, insurance. |
| `M` | Mars (total) | Bulk food, plastics, manufactures; buys propellant, water, repairs. |
| `Mb` | Metal Belt (total) | Unnamed mining world selling metals & structural parts; buys water, food, crews. |

### Elimination of the Fake Cash/Deposit Split
In the rebuilt core, **every domestic scrip deposit is a liability of either `B_c` or `B_u`**. Households, firms, and the Council do *not* hold an unbacked parallel "cash" pool alongside bank deposits. (At the `api.py` boundary, `person.money` and `employer.cash` report the agent's total spendable deposit balance `D_c + D_u`, so `api.py` is unchanged.)

### Balance Sheet Matrix (`M` scrip; `+` Asset, `-` Liability / Equity)

Real assets (non-financial) have no counterparty liability. **Every financial row sums to exactly 0.** For partners (`E`, `M`, `Mb`), domestic real capital outside Ceres is omitted, so their `NW` row is their *Net Financial Position vs. Ceres*.

| Line item | `H_ns` | `H_sh` | `F` | `B_c` | `B_u` | `G` | `E` | `M` | `Mb` | Row Σ |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Fixed capital & homes (`K`) | 1,440 | 1,800 | 15,200 | 100 | 50 | 5,000 | 0 | 0 | 0 | *23,590* |
| Local inventories (`INV`) | 0 | 0 | 1,150 | 0 | 0 | 0 | 0 | 0 | 0 | *1,150* |
| Goods in transit (`GIT`) | 0 | 0 | 650 | 0 | 0 | 0 | 0 | 0 | 0 | *650* |
| Deposits @ Credit (`D_c`) | 1,400 | 700 | 2,800 | -5,250 | 0 | 350 | 0 | 0 | 0 | **0** |
| Deposits @ USNA (`D_u`) | 600 | 300 | 1,200 | 0 | -2,250 | 150 | 0 | 0 | 0 | **0** |
| Loans from Credit (`L_c`) | -630 | -210 | -3,360 | 4,620 | 0 | -420 | 0 | 0 | 0 | **0** |
| Loans from USNA (`L_u`) | -270 | -90 | -1,440 | 0 | 1,980 | -180 | 0 | 0 | 0 | **0** |
| External clearing reserves (`R_ext`) | 0 | 0 | 0 | 1,155 | 535 | 0 | -990 | -400 | -300 | **0** |
| Trade credit net (`TC`) | 0 | 0 | -320 | 0 | 0 | 0 | 160 | 90 | 70 | **0** |
| Firm equity — local (`Eq_f`) | 0 | 9,300 | -11,800 | 0 | 0 | 2,500 | 0 | 0 | 0 | **0** |
| Firm equity — Earth (`Eq_e`) | 0 | 0 | -4,080 | 0 | 0 | 0 | 4,080 | 0 | 0 | **0** |
| Bank equity — Credit (`Eq_c`) | 0 | 625 | 0 | -625 | 0 | 0 | 0 | 0 | 0 | **0** |
| Bank equity — USNA (`Eq_u`) | 0 | 0 | 0 | 0 | -315 | 0 | 315 | 0 | 0 | **0** |
| **Net worth (`NW`)** | **2,540** | **12,425** | **0** | **0** | **0** | **7,400** | **3,565** | **-310** | **-230** | **25,390** |

**Key balance-sheet ratios at `t = 0`:**
- **Ceres Credit Union (`B_c`):** Deposits `5,250M`, Loans `4,620M` (`LDR = 88.0%`), Equity `625M` (`CAR = 13.5%`, floor `8.0%`), External Reserves `1,155M` (`LCR = 22.0%`).
- **USNA Finance (`B_u`):** Deposits `2,250M`, Loans `1,980M` (`LDR = 88.0%`), Equity `315M` (`CAR = 15.9%`, floor `8.0%`), External Reserves `535M` (`LCR = 23.8%`).
- **USNA share of Ceres finance:** Deposits **`30.0%`**, Loans **`30.0%`**, Clearing reserves **`31.7%`**, Bank equity **`33.5%`**. Non-financial firm equity owned by Earth/USNA: `4,080 / 15,880 = 25.7%` (concentrated in refinery, power, port, shipping, housing, claims).
- **Domestic money supply:** `D_c + D_u = 7,500M` (`5,000 scrip/person`, equal to ~3.4 months of GDP—normal M2/GDP ~0.29 for a high-velocity port hub).
- **Ceres Net International Investment Position:** `-(3,565 - 310 - 230) = -3,025M` (net debtor to Earth/USNA equity, net creditor in trade clearing with Mars & Belt).

---

## 4. Annual Transaction Flow Matrix (Year 1: `2180-08-14` to `2181-08-14`, Water Agreement ON)

Units: `M scrip/year`. Sign convention: **`+` source of funds (inflow / liability up / asset down)**, **`-` use of funds (outflow / asset up / liability down)**. Firms split into **Current (`F_cur`)** and **Capital (`F_cap`)** accounts per Caiani et al. (2016). **Every row and all 10 columns sum to exactly 0.**

### Current & Capital Flows
| Flow | `H_ns` | `H_sh` | `F_cur` | `F_cap` | `B_c` | `B_u` | `G` | `E` | `M` | `Mb` | Σ |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Local consumption (food, rent, pwr, wtr, svc) | -17,500 | -1,200 | 18,700 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | **0** |
| Long-life drugs & clinics (Earth/Europe) | -700 | -1,170 | 0 | 0 | 0 | 0 | 0 | 1,870 | 0 | 0 | **0** |
| Capital goods / investment (local) | 0 | 0 | 1,200 | -1,200 | 0 | 0 | 0 | 0 | 0 | 0 | **0** |
| Council public spending (air, civic, maint.) | 0 | 0 | 1,650 | 0 | 0 | 0 | -1,650 | 0 | 0 | 0 | **0** |
| Export: Water Agreement (USNA/Earth @ 18/t) | 0 | 0 | 1,800 | 0 | 0 | 0 | 0 | -1,800 | 0 | 0 | **0** |
| Export: Earth spot, salvage & berth fees | 0 | 0 | 600 | 0 | 0 | 0 | 0 | -600 | 0 | 0 | **0** |
| Export: Mars (propellant, water, repairs) | 0 | 0 | 3,450 | 0 | 0 | 0 | 0 | 0 | -3,450 | 0 | **0** |
| Export: Metal Belt (water, food, crews) | 0 | 0 | 2,700 | 0 | 0 | 0 | 0 | 0 | 0 | -2,700 | **0** |
| Import: Earth (chips, robots, insurance) | 0 | 0 | -2,050 | 0 | 0 | 0 | 0 | 2,050 | 0 | 0 | **0** |
| Import: Mars (food, plastics, bulk mfg.) | 0 | 0 | -2,400 | 0 | 0 | 0 | 0 | 0 | 2,400 | 0 | **0** |
| Import: Metal Belt (metals, structural parts) | 0 | 0 | -1,350 | 0 | 0 | 0 | 0 | 0 | 0 | 1,350 | **0** |
| Wages & salaries | 20,300 | 960 | -19,420 | 0 | -160 | -80 | -1,600 | 0 | 0 | 0 | **0** |
| Share duty shifts (hired out) | 220 | -220 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | **0** |
| Taxes & levies (income, sales, berth) | -1,900 | -260 | -900 | 0 | -35 | -15 | 3,110 | 0 | 0 | 0 | **0** |
| Clearing & banking fees (0.4% flow) | -40 | -10 | -140 | 0 | 133 | 57 | 0 | 0 | 0 | 0 | **0** |
| Loan interest (8.5% APR avg.) | -76 | -26 | -408 | 0 | 393 | 168 | -51 | 0 | 0 | 0 | **0** |
| Deposit interest (2.0% APR avg.) | 40 | 20 | 80 | 0 | -105 | -45 | 10 | 0 | 0 | 0 | **0** |
| Water royalties (60k shares, ~7% water X) | 0 | 600 | -600 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | **0** |
| Firm dividends (from 2,912M net profit) | 0 | 1,245 | -2,120 | 0 | 0 | 0 | 270 | 605 | 0 | 0 | **0** |
| Bank dividends (50% post-loss profit) | 0 | 70 | 0 | 0 | -70 | -30 | 0 | 30 | 0 | 0 | **0** |
| Retained earnings (`F_cur → F_cap`) | 0 | 0 | -792 | 792 | 0 | 0 | 0 | 0 | 0 | 0 | **0** |
| **Net Lending (`NL`, before financial closure)** | **+344** | **+9** | **0** | **-408** | **+156** | **+55** | **+89** | **+2,155** | **-1,050** | **-1,350** | **0** |

### Financial Flow Closure (Below the Line)
| Stock change | `H_ns` | `H_sh` | `F_cur` | `F_cap` | `B_c` | `B_u` | `G` | `E` | `M` | `Mb` | Σ |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Δ Deposits @ Credit (`D_c`) | -241 | -7 | 0 | 0 | 311 | 0 | -63 | 0 | 0 | 0 | **0** |
| Δ Deposits @ USNA (`D_u`) | -103 | -2 | 0 | 0 | 0 | 131 | -26 | 0 | 0 | 0 | **0** |
| Δ Loans from Credit (`L_c`) | 0 | 0 | 0 | 286 | -286 | 0 | 0 | 0 | 0 | 0 | **0** |
| Δ Loans from USNA (`L_u`) | 0 | 0 | 0 | 122 | 0 | -122 | 0 | 0 | 0 | 0 | **0** |
| Δ Clearing reserves (`R_ext`) | 0 | 0 | 0 | 0 | -181 | -64 | 0 | -2,155 | 1,050 | 1,350 | **0** |
| **Full Column Sum (`NL + Fin`)** | **0** | **0** | **0** | **0** | **0** | **0** | **0** | **0** | **0** | **0** | **0** |

### Separate Revaluation / Write-Off Matrix (Non-Cash)
Loan defaults and equipment depreciation never leak cash. They update balance-sheet stocks symmetrically:
- **Loan default of `B`:** Borrower loan `L` decreases `B` (borrower `NW` `+B`, credit score cut, collateral seized where applicable); Bank loan asset `L` decreases `B` (**bank `NW`/`Eq` `-B`**). Deposit stock `D` is untouched. In steady state at ~1.5%/yr defaults: `B_c` absorbs `~69M` (out of `156M` pre-loss profit, leaving `+87M` net equity growth); `B_u` absorbs `~30M` (out of `55M` pre-loss profit, leaving `+25M` net equity growth).
- **Proxy advances:** Pure financial claim swap (`+Deposit` to shareholder, `-Deposit` from company, `+Advance receivable` on company, repaid out of next year's water royalty). They never appear as free income.
- **Physical depreciation:** `K` falls by `~7.9%/yr` (`~1,200M/yr` on `15,200M` firm capital), matching baseline CapEx so capital stays steady until firms expand or defer upkeep.

---

## 5. Per-Capita, Per-Share & Macro Plausibility

- **Ceres GDP (Year 1):** `C + I + G + X - M_inputs = 18,700 + 1,870 + 1,200 + 1,650 + 8,550 - 5,800 =` **`26,170 M scrip/yr`** = **`17,447 scrip/person/yr`**.
- **Trade openness:** Exports **`32.7%`** of GDP (`8,550 M`); Imports **`29.3%`** of GDP (`7,670 M`, of which `1,870 M` is Earth long-life drugs/clinics). Realistic for a specialized Belt port/water hub (comparable to small open trade hubs).
- **Current account (Year 1):** **`+245 M/yr` (`+0.94%` of GDP)** — triangular trade balances nearly flat at opening:
  - Mars deficit vs Ceres: `-1,050 M/yr`
  - Metal Belt deficit vs Ceres: `-1,350 M/yr`
  - Earth surplus vs Ceres: `+2,155 M/yr` (Ceres turns Mars/Belt water money into Earth years, chips, robots, and USNA dividends).
- **Ordinary resident (`H_ns`, 1,440,000):**
  - Gross income: `14,097` wages + `153` hired duty shifts = **`14,250 scrip/yr`** (`~39/day`; employed workers earn `38–58/day` ≈ `1,140–1,740/mo`).
  - Living cost: `12,153/yr` (`~33.3/day`: food `12`, rent `14–29` Decks/Inner/Middle, utilities/services `~7–8`).
  - Earth maintenance doses/clinic (mostly comfortable/middle/outer): `486/yr` avg.
  - Taxes/fees/net interest: `1,372/yr`.
  - Net saving: **`+239 scrip/person/yr`**. Opening balance sheet: `1,389` deposit, `625` debt (`764` net cash).
- **Founding shareholder (`H_sh`, 60,000):**
  - Gross income: `16,000` wage + `10,000` water royalty + `21,917` firm/bank dividends = **`47,917 scrip/share/yr`**.
  - Hired duty shift: `-3,667/yr` (for checked-out families).
  - Local spending: `20,000/yr`.
  - **Earth long-life doses & clinic visits:** **`19,500 scrip/share/yr`** (older/wealthier families save up for periodic European clinic stays and pay steady monthly doses between treatments).
  - Taxes/fees/net interest: `4,600/yr`.
  - Net saving: **`+150 scrip/share/yr`**. Opening equity: `165,417 scrip/share` (`~3.4x` annual income).
- **Water Agreement expiry (`2181-08-14`):**
  - First call is `100M t/yr` at `18 scrip/t` = `1,800 M/yr` (market baseline `25 scrip/t` = `2,500 M/yr`).
  - The treaty discount costs Ceres **`~700 M/yr`** (`2.7%` of GDP, `~11,667 scrip/share/yr` gross before costs/taxes).
  - On expiry, USNA buys at market alongside Mars & Belt (and can refuse if Ceres's price exceeds its ceiling). Higher realized water revenue feeds through Occator's net profit, water royalties, council tax receipts, wages (only if labor is tight!), and Earth long-life spending—with no scripted outcome.

---

## 6. Goods, Recipes, Physical Transit & Stale Prices

### The 9 Goods
| Good | Unit | Made by | Primary source | Base price | Transit time | Notes |
|---|---|---|---|---:|---|---|
| `water` | t | `occator-refinery` | Ceres | 25 | local | Exported to Belt, Earth/USNA, Mars (`18` treaty price until day 365). |
| `propellant` | t | `occator-refinery` | Ceres | 34 | local | Refined from `water + power`; primary Mars export. |
| `power` | unit | `ceres-power` | Ceres | 10 | local | Non-storable past small battery buffer; drives refinery, vats, air, homes. |
| `food` | meal | `ceres-vats` + Mars | Ceres / Mars | 6 | 75–105d (Mars) | ~70% local vats (water+power+plastics), ~30% Mars bulk imports. |
| `plastics` | unit | Mars | Mars | 22 | 75–105d | Vat linings, seals, packaging, housing upkeep. |
| `metals` | unit | Metal Belt | Metal Belt | 32 | 35–65d | Structural metal for hull, docks, rigs, air plant, repairs. |
| `parts` | unit | `repair-yard` + Belt | Ceres / Belt | 40 | 35–65d | Fabricated from `metals + power` + direct Belt imports. |
| `chips_robots` | unit | Earth (USNA/Japan) | Earth | 120 | 120–160d | Capital goods, automation, scrubbers, clinic electronics; **no local substitute**. |
| `drugs` | dose | Earth (Europe/USNA) | Earth | 85 | 110–150d | Long-life maintenance doses + clinic vouchers; **no local substitute**. |

*(Breathable **air** remains free to residents per founding right, maintained by `ishaan-air-plant` consuming `power + parts + labor` funded by Council `G`.)*

### Goods-in-Transit (`GIT`) & Real Light-Time vs. Cargo Lag
- Every cross-station order spawns a **`CargoInTransit`** record: `{id, origin, dest, good, qty, unit_price, value, depart_day, arrive_day, payer, payee, settled_amount}`.
- **Exact mass balance invariant:** For every good `g`, `stock(t) + Σ GIT_in(g) == stock(0) + produced_total(g) + imports_ordered(g) - consumed_total(g) - exports_shipped(g)`.
- **Trade credit timing:** Buyer pays 30% on dispatch, 70% on arrival (recorded in `TC`, cleared against `R_ext` on arrival).
- **Real light-time news lag (step size note):** Public partner price quotes travel by light (`Earth`: 13–33 min, `Mars`: 4–22 min, `Belt`: 8–25 min). Our trade/price simulation step is **1 day**, so public quotes are current on the next daily step (this is a *step size*, not an added delay). **Private contract terms** (such as bilateral Water Agreement call schedules or private bank covenants) remain non-public.
- **Physical cargo lag & uncertainty:** Cargo takes full voyage time (`Earth`: 120–160d, `Mars`: 75–105d, `Belt`: 35–65d). Trade uncertainty arises because **prices move while cargo is under way** and **partners can tighten credit or default**.
- **Water volume & unnamed bulk carrier fleet (2180):**
  - Total Ceres water/propellant exports ≈ **`319M t/yr`** (`100M t/yr` USNA Water Agreement @ 18/t, `~111M t/yr` Mars propellant/water, `~108M t/yr` Metal Belt water), serving ~**50–80M off-world people** (Mars colonies/orbital depots, Belt mining habitats, cislunar/Earth-orbit shipyards & naval/freight fleets) for reaction mass, shielding, and life-support makeup.
  - Separate from the 6 named courier/salvage ships, an **unnamed bulk tanker fleet** of **~2,107 hulls** moves it:
    - USNA/Earth-circuit: `100k t/hull`, `~1,000 voy/yr` (`2.7 dep/d`, 294d round trip) → **~806 hulls**.
    - Mars circuit: `80k t/hull`, `~1,388 voy/yr` (`3.8 dep/d`, 194d round trip) → **~738 hulls**.
    - Belt circuit: `60k t/hull`, `~1,800 voy/yr` (`4.9 dep/d`, 114d round trip) → **~563 hulls**.
- **Separate drug maker vs. shipper/financier:** Every `drugs` order splits its payment between **`earth-clinics`** (European/Earth clinic & dose makers, 72% of landed price) and **`usna-shipping`** (American shipping, insurance & financing, 28%) because lore on that split is still open.

---

## 7. How Each Sector Decides

### 7.1 Households (Cohorts & Individuals use identical rules)
- **Disposable income:** `Y_d = wages + hired_duty + water_royalty + dividends + deposit_interest - taxes - loan_interest - banking_fees - duty_hired_out`.
- **Essentials first:** Food (2 meals/day), rent, power, water ration. If `D < essentials`, draw down savings, then request a consumption loan (subject to underwriting), else miss meals / accumulate rent arrears / downgrade ring.
- **Consumption & long-life demand (buffer-stock rule, Caiani 2016):**
  - Target liquid buffer `D*` = `2–3 months` of living cost (`H_ns`) or `4–6 months` (`H_sh`).
  - Surplus income & wealth above `D*` flows into:
    - Local services, housing upgrades, bots, businesses (`H_ns`, `H_sh`).
    - **Long-life doses (`drugs`) & Earth clinic stays (inelastic essential demand):** Demand elasticity is low (`-0.22`). Patients sacrifice savings and discretionary spending before skipping doses. Missed doses reduce `drug_coverage` (`0..1`), causing accelerated health decline and elevated mortality for dependent/older cohorts and individuals over months. *This naturally turns water wealth into years without any artificial cap.*
- **Labor, demographics & mobility:** Same monthly cohort + daily individual rules for births, aging, deaths, immigration (when Ceres real wage > Belt baseline and unemployment < 12%), emigration (when real wage drops or unemployment spikes), trade switching (only if offered wage exceeds current wage by ≥12% and target firm has open seats), housing ring moves, and rare new ventures.
- **Founding shares:** Whole inheritance to one heir; seriousness drifts across generations (`serious → checked-out` or vice versa based on age, civic stress, family history). Proxies follow debt distress, distance (remote heirs), and boredom; duty shifts are worked by serious holders or hired out by checked-out ones. Share sale happens only from **insolvency/ruin** (negative net liquid assets after defaulting).

### 7.2 Firms (`F`)
- **Starting working capital:** Sized strictly to `35–45 days` of *that firm's own* operating cost (payroll + intermediate inputs + fixed overhead), **never** scaled blindly across tiny shops (e.g., `wanjiru-counter` starts near `~40k scrip`, not `42M`).
- **Expected sales & production planning (Poledna 2023):**
  - `expected_sales = 0.7 * prev_expected_sales + 0.3 * actual_sales`.
  - `desired_output = expected_sales + (target_inv - actual_inv) / inv_adjust_days`.
  - Output is constrained by **min(labor capacity, equipment health × capital, available intermediate inputs)**.
- **Cost-plus pricing with adaptive markup (Caiani 2016):**
  - `unit_cost = (payroll + inputs_used + energy_used + depreciation + fixed_overhead + interest_share) / max(1, output)`.
  - `target_markup` starts at `12–22%` by sector and adjusts slowly each week with inventory ratio: if `inv_days < 0.85 * target`, `markup += 0.008`; if `inv_days > 1.25 * target`, `markup -= 0.006`. **No artificial 65% markup cap:** a monopoly with scarce stock may push higher until demand elasticity, substitutes, imports, Council intervention/levy, or a new entrant pushes back. Peak markups above 65% are logged explicitly.
  - Price adjusts gradually toward `unit_cost * (1 + target_markup)` (`20%` step per review). Rising wages or imported Earth chip costs **permanently pass through to prices**.
- **Wage setting (fixes caretaker 1,521/day bug):**
  - Firms adjust wages **only from labor-market signals**:
    - If `openings > 0` for ≥14 days **and** `operating_margin > 0`: raise wage by `1–3%` (capped per step, competing against sector avg + local CPI).
    - If `cash < 15 days` of expenses **or** `operating_margin < 0` for ≥2 months: freeze hiring, trim excess `target_staff`, cut wage slowly (`-1%` to `-2%`, down to minimum subsistence).
    - **A fully staffed firm (`openings == 0`) does NOT raise wages just because it holds cash.**
- **Profit distribution & CapEx:**
  - Every month compute real **accounting net profit** = `revenue - payroll - inputs - depreciation - fixed_overhead - interest - tax`.
  - Retain `40–50%` (more when leverage is high or equipment health < 85%) for replacement/expansion CapEx (`chips_robots`, `metals`, local construction).
  - Distribute `50–60%` of **positive net profit** to owners (`H_sh`, `G`, `E`/USNA, named individuals). Water royalty is `15%` of Occator's **net water-export margin** (never gross revenue when losing money).
- **Dual insolvency & exit (fixes eternal 0-staff firms, Poledna 2023):**
  - Every firm pays fixed overhead (berth/deck lease + upkeep) every day **even with 0 staff**.
  - A firm enters bankruptcy if **(a)** `deposits < 0` (overdraft exhausted) AND `equity < 0`, **OR (b)** `staff == 0` and `loss_days >= 45` (unable to hire or cover overhead).
  - On failure: remaining inventory/capital is auctioned at discount (`50–70%`) to surviving firms or closed; unpaid loans are written off against lender equity (`B_c`/`B_u`); workers become unemployed and enter job search.

### 7.3 Banks (`B_c` Ceres Credit Union & `B_u` USNA Finance)
- **True endogenous money:** Issuing a loan of `L` credits borrower deposit `+L` and records bank asset `Loans +L`. Principal repayments debit `-P` and reduce `Loans -P`. Interest transfers from borrower deposit to bank income (boosting bank equity). Defaults write down `Loans -B` and **bank equity `-B`**.
- **Underwriting (fixes 1M phantom defaults):**
  - Households qualify only if **projected `DSTI <= 28%`**, `credit_score >= 55`, and borrower is not already in active arrears-default cooldown.
  - Firms qualify if **projected `debt / equity <= 2.5`** and **interest coverage >= 1.2** (or emergency Council bridge during air crisis).
- **Lending constraint = `CAR` + Liquidity, NOT idle cash:**
  - Target `CAR >= 8%` (healthy `>= 12%`).
  - Between `8%` and `12%`: bank **still lends**, but widens risk spread (`+150–400 bps`) and trims loan-size ratio (`0.5–0.8x`) to rebuild equity from net interest margin!
  - Below `8%`: suspend dividends, lend only to roll over viable working capital / Council emergencies, and seek equity recapitalization (from local `H_sh` or Earth/USNA—creating organic pressure where American finance can grow when local banks stumble!).
- **Deposit & loan rates:**
  - Base loan APR ~`8.5%` (shifts with bank `CAR` and default rate `±3%`).
  - Deposit APR ~`2.0%` (capped below loan APR minus `4%` net interest margin so banks stay viable).
  - Clearing/banking fee `0.4%` on cross-station settlements & trade finance.

### 7.4 Ceres Council (`G`)
- Collects income tax (~`9%` wages), corporate profit tax (~`12%` net profit), modest sales/berth fees (`~2%` exports/local services), and receives dividends from its equity stakes (`2,500M` in refinery, power, vats, port, clinic).
- Pays `ceres-council`, `civic-registry`, and `ishaan-air-plant` (wages + `parts` + `power`).
- If `air_health < 88%`: raises emergency **Air Right levy** (`+1–3%` temporary tax) and/or borrows from `B_c`/`B_u` to fund air plant parts and competitive scrubber wages. Can still run deficits and hit borrowing limits if tax base collapses.

### 7.5 Trading Partners (`E`, `M`, `Mb` — Totals Only)
Each partner stores:
- `clearing_balance` (counterparty to Ceres `R_ext`), `trade_credit_net`, `status` (`open` | `cut_off`).
- `goods_price[g]` (adjusts slowly to Ceres export volume vs partner base demand + stochastic drift), `demand_elasticity[g]`, `max_price_ceiling[g]` (buyers refuse if Ceres exceeds ceiling!).
- `export_capacity[g]` (maximum supply per day to Ceres; drops if partner hit by shock).
- `perceived_ceres_price[g]` (lagged by light-time/ship-time).
  - **Closed multilateral triangle (partner-to-partner flows as totals):**
    - `Earth ↔ Mars`: Earth buys `1,050 M/yr` bulk manufactures/rare goods from Mars via multilateral clearing.
    - `Earth ↔ Metal Belt`: Earth buys `1,350 M/yr` ore/refined metals from Metal Belt via multilateral clearing.
    - At baseline: Mars net balance = **`0 M/yr`**, Metal Belt = **`0 M/yr`**, Earth = **`-245 M/yr`**, Ceres = **`+245 M/yr`**.
  - **Partner credit tightening & default:** Each partner tracks a bounded external clearing balance and credit limit. When its balance turns negative, its import demand contracts, its export prices move, and if it crosses its credit limit it can **default on Ceres trade credit** (writing down Ceres firms' receivables / bank equity symmetrically).
  - **`cut_off(partner)`:** Stops new export orders, new import orders, and (for Earth) halts `drugs`, `chips_robots`, and USNA equity/bank-recap inflows; cargoes already in transit still arrive on schedule.
- **Rare paths & vital-firm restructuring:**
  - Vital monopolies (`occator-refinery`, `ceres-power`, `ishaan-air-plant`, `ceres-credit`) enter **restructuring** (ownership dilutes to creditors/USNA/Council; may run poorly or pause briefly) rather than being deleted. Ordinary firms can die permanently.
  - Ruined shareholder certificate sale, bank failure/receivership (`CAR < 2%`), and Council debt default are all reachable rules and directly unit-tested.

---

## 8. Where Each Starting Number Comes From

| Parameter | Value | Source |
|---|---|---|
| Start date | `2180-08-14` | `docs/history.md` |
| Population | `1,500,000` (60k at 2105 + 75 yr @ ~4%/yr) | `docs/history.md` |
| Founding shares | `60,000` numbered certificates (4% of pop) | `docs/history.md` |
| USNA share of finance | `30.0%` deposits & loans (`B_u`) | `docs/history.md` |
| Water Agreement | `100M t/yr` @ `18 scrip/t`, ends `2181-08-14` | `docs/history.md` + owner handoff |
| Rings, rents, wages, 29 written residents, 6 ships | Decks 14–18, Middle 29, Outer 80; wages 36–60; food 6; water 25; power 10; parts 40 | `docs/world-bible.md` + `content/` |
| Long-life drug/clinic drain & 3 partners | Earth/Mars/Belt trade matrix; `1,870M/yr` drugs/clinics | `docs/economy.md` |
| New good prices (`propellant`, `plastics`, `metals`, `chips_robots`, `drugs`) | `34, 22, 32, 120, 85` scrip | Derived relative to `water=25`, `parts=40`, and shareholder annual income `~48k` |
| Banking ratios (`CAR 13.5–15.9%`, `LDR 88%`, `LCR 22–24%`, `APR 8.5%/2.0%`) | Calibrated for ~1.5%/yr baseline defaults + positive NIM | Caiani et al. (2016) / standard banking calibration |
| Small open trade openness (`32.7%` X/GDP, `29.3%` M/GDP) | Balanced current account (`+0.9%` GDP) at opening | Poledna et al. (2023) small-open-economy style |
| Fixed capital `K = 23,590M`, depreciation `~7.9%/yr`, `CapEx = 1,200M/yr` | Matches ~`0.9×` annual GDP capital intensity (Belt hub) | Derived for station-wide steady state |

---

## 9. Phase 2 Replacement Plan (Behind Unchanged `api.py`)

Inside `methuselah/society/` only (do **not** touch campaign engine, `content/`, `tools/watch/`, or `api.py` signature/schema):

1. **New module `methuselah/society/economy.py`:**
   - `BankState` (`B_c`, `B_u`): exact deposits, loans, equity, external clearing reserves, `CAR`, spreads, underwriting, write-offs.
   - `PartnerState` (`earth`, `mars`, `belt`): totals, prices, lagged beliefs, supply capacity, demand ceilings, `cut_off` flag.
   - `CargoInTransit`: exact physical + financial transit manifests.
   - `SFCBalanceChecker`: verifies at every step that:
     - `sum(all deposits) == sum(all bank deposit liabilities)` (exact whole scrip)
     - `sum(all loans) == sum(bank loan assets)` (exact whole scrip)
     - `Assets - Liabilities - Equity == 0` for every sector (exact whole scrip)
     - `stock(g) + GIT(g)` conserves mass for every good `g` (exact integer)
2. **Replace (do NOT stack alongside old rules) in `engine.py`:**
   - Remove the old unbacked `c.deposit`/`p.deposit` split, old `_run_monthly_credit_cohorts` push-lending, old runway-only wage compounding, old `base_price` deadband pricer, old free-money `WATER_BUYERS` export tap, and old `scale * 3000` tiny-firm cash seeding.
   - Keep `ShareRegistry`, `WaterContract`, cohorts + lazy individual promotion, 29 written residents, 6 ships, step invariance, deterministic RNG, save/load JSON, and `Station` facade intact.
3. **Add `partner_cutoff` control** (e.g., `sim.cut_off_partner("earth" | "mars" | "belt")`) for the acceptance test comparing trade vs. partner cut off.
4. **Update `tests/unit/test_society.py` & benchmark script** to prove:
   - Exact zero-error SFC money & goods-in-transit balance across 10 years × 3 seeds (trade ON and partner cut off).
   - Step invariance & save/load round-trip.
   - `5,000` individuals + cohorts × 30 days within `3×` of `2.945s` (`< 8.8s`).
   - Three 10-year × 3-seed matrices: trade on, **Earth cut off**, and **Mars cut off**.

---

## 10. Diagnosis & Calibration Findings (Trade-On Baseline, 5 Seeds × 10 Years)

### Faults Found and Fixed (Step 1 → Step 2)
1. **Invisible revenue bypassed `revenue_month` (trapped `14B+` inside firms):** `overhead` (`port-office`), `housing-upgrade` (`ring-housing`), `luxury-food` (`ceres-vats`), `luxury-local` (`wanjiru-counter`), `bot-purchase` (`emeka-bots`), `private-clinic`/`clinic-fee` (`clinic-spinning-ward`), `berth-fee` (`port-office`), and `capex-local` (`repair-yard`) did not increment `payee.revenue_month`. That locked cash away without paying corporate tax or owner dividends, starving Council (`1M`) and households. Fixed by recording `revenue_month` on every operating revenue transfer and paying higher dividend payout (`85%`) on rentier `housing`/`port` utilities.
2. **`repair-yard` missing from `VITAL_FIRMS`:** Its failure in year 5 halted `parts`, `chips`, and `robots` imports and dropped `air_health` to `20%`. Added `repair-yard`, `ceres-vats`, and `clinic-spinning-ward` to `VITAL_FIRMS` so monopolies restructure instead of vanishing.
3. **`hiring-hall` had 180k staff with zero revenue:** Laid off 75k dock workers inside 18 months. Added real dock stevedoring fees from `occator-refinery`, `ceres-vats`, and `ring-housing`, plus maintenance `parts` billing to `repair-yard`.
4. **Insolvent banks kept trading into `-535×` CAR:** Frozen receivership now halts lending, dividends, deposit interest, bank payroll, and ongoing write-offs when no external recapitalizer exists.
5. **Unbounded `earth_rest` multilateral flow (`-10B`):** Matched Rest-of-Earth's ore clearing payment to its Japanese robot sales (`2.6M/d`) and throttled `tri-*` flows by `credit_tightness()`. Now `earth_rest` stays `-0.7B` to `-1.6B` over 10 years.
6. **Excessive housing rent (`50%` of gross wages) & sudden `drugs` mortality (`17%/yr`):** Lowered working-ring rents to `company-decks: 10`, `inner: 11`, `middle: 18`, `outer: 46` (~32% of wage), and changed missed American `drugs` from sudden mass death to resumed ordinary aging (`~0.22%/mo` old, `~0.05%/mo` others). Basic European `medicine` remains cheap (`10/dose`).
7. **Air response:** When `air_health < 88%`, Council levies `+2%` Air Right tax, borrows an emergency bridge from `ceres-credit` if short, and `ishaan-air-plant` raises pay aggressively to recover.
8. **Small-venture survival:** Active resident ventures earn local-market turnover (`venture-sales`) instead of dying 100% of the time in 30 days.

### Real Disadvantages Kept (Not Faults)
- **2151–2181 Water Agreement (`100M t/yr` @ `18` scrip/t vs market `~25`):** Transfers `~700M` in Year 1 to America.
- **Foreign equity & dear credit:** America owns `25.7%` of firm equity + `usna-finance` (30% branch); Europe collects `5%` on the USNA interbank credit line, `6.5%` on share-collateral loans (`0–5` foreclosures over 10 yrs), and takes `40%` of `ceres-credit` on recapitalizations (`4–7` times over 10 yrs). Over 10 years in `trade-on`, America nets **`+3.6B` to `+4.9B`** and Europe **`+1.6B` to `+2.1B`**, explaining why Ceres's median savings gradually drift lower (`3.1k → 0–94`) and `ShAvg` drifts `41k → 12k` while employment (`83–89%`), air (`100%`), food (`6–10`), and lending (`7.5B+` active) remain intact.

## Coordinator Decisions Applied (2026-12-24)

1. `B_u` holds **30.0%** of deposits/loans (`B_c` 70.0% local) plus **25.7%** Earth equity in non-financial firms.
2. Acceptance runs cut off **Earth** in one run and **Mars** in another (plus trade-on baseline, 3 seeds × 10 years each).
3. Water Agreement confirmed at `100M t/yr` at `18 scrip/t` ending `2181-08-14`.
4. Vital monopolies restructure (ownership changes hands; may run poorly or halt briefly); ordinary firms can die permanently.
5. Closed multilateral triangle, carrier-fleet sizing, real light-time step size, unbounded markups, inelastic essential drugs with maker/shipper split, and tested rare paths added above.

---

## 11. Subsidy Removal, Cargo Billing, Market Pricing & Transfer Audit (post-`41fbc7c`)

### Fixes Applied
1. **Removed `venture-sales` hidden subsidy & 8-venture cap:** Households and B2B firms now route existing discretionary budgets through `_route_local_spending`, split across competing open ventures/firms by **quality** (owner skill × equipment health), **price** (wage vs kind mean), and **location** (ring distance). Ventures with no customers earn `0` and fail. Removed the hardcoded cap of `8` in favor of demand/credit/founder-cooldown gating (failed founders wait 365 days). Removed the `2,500/mo` `owner-draw` cap that trapped hundreds of millions inside `wanjiru-counter` and `emeka-bots`.
2. **Removed `stevedoring` payroll subsidy:** `hiring-hall` now charges published **`dock-handling`** tariffs strictly for cargo moved: `4 scrip/t` bulk outbound (`water`, `propellant`), `1 scrip/unit` bulk `food`/`medicine`, `4 scrip/unit` `plastics`/`metals`/`parts`, `8 scrip/unit` `chips`/`robots`/`drugs`, and `10,000` per named ship arrival. Lowered `hiring-hall` `min_staff` from `105,000` (`35 * scale`) to `30,000` (`10 * scale`) and tied `target_staff` directly to rolling 30-day cargo (`hh_cargo_ewma / 6.5`).
3. **Real `parts-upkeep` consumption & fixed `parts` price ratchet:** `occator-refinery`, `ceres-power`, `ring-housing`, and `deck-housing` now actually `_consume_good("parts", ...)` before paying `repair-yard`. `repair-yard` fabricates `30%` of `parts` (complementing `40%` Belt + `30%` Europe imports = `100%`) at marginal cost `0.70*metals + 0.30*power + labor_per_part`, with `min_staff` lowered from `84,000` to `24,000`. Both `_run_imports` and `_update_prices` now share a single `_import_cover_params(gid)` using share-weighted partner voyage lead times (fixing the `49.5d vs 80d` mismatch that ratcheted `parts` from `40 → 110`). Landed import cost now includes `DOCK_IMPORT_TARIFF[gid]`.
4. **Seed divergence & household response:** Replaced the smooth sine `belt_demand_wave` with an AR(1) random walk (`[0.62, 1.38]`), added stochastic bulk voyage delays (`8%`, `+5..18d`), occasional equipment-wear shocks (`7%/mo`), gentle partner export-price drift (with American `drugs` drifting upward), RNG noise in births/deaths/migration and generational `serious` drift, real-wage emigration sensitivity, and earlier ring downgrade (`pc < rent * 25`, upgrade only at `pc > rent * 120` with wage check). Births enter non-shareholder cohorts so `sh_pop` stays anchored near `60,000` instead of doubling to `120,000`.

### Rent Levels Derived from Wages & Housing Costs
At 2180 opening, working wages are `36–56 scrip/day` (`6/7` workdays ≈ `31–48` gross/day, `28–44` after 9% income tax). Subtracting essential food (`2 × 6 = 12/day`) and power/water (`~2.7/day`) leaves `13–29/day` for rent, debt, medicine, and savings:
- Old rents (`17, 14, 29, 80`) took `~50–60%` of after-tax income on Deck/Inner (`17 + 12 + 2.7 = 31.7` vs `~32` net!).
- New rents (`company-decks: 10` / `deck-1: 9`, `inner: 11`, `middle: 18`, `outer: 46`) sit at `~28–36%` of after-tax worker income and `~30–35%` of shareholder total income (including dividends/royalties). For `ring-housing` (`~241k` staff, `~840k` non-deck tenants), payroll + overhead + depreciation ≈ `13.8 scrip/tenant/day` vs weighted average non-deck rent `~18.5/day`.

### Complete Audit of Remaining Non-Choice / Fixed Transfers
`stevedoring` and `venture-sales` are **removed (`0` scrip transferred)**. Remaining transfers that deviate from strict buyer-chosen per-unit pricing (including pre-existing ones):
1. **`council-air-budget`** (`ceres-council → ishaan-air-plant`, `air.staff * air.wage`): computed from the plant's own payroll rather than a per-resident life-support tariff. *(Pre-existing; municipal utility funding.)*
2. **`service-fee`** (`ceres-council → registry` `2,400`, `port-office → claims` `2,200`, `port-office → courier` `1,800`, `repair-yard → salvage` `2,500`, `occator-refinery → shipping` `3,200`): pre-existing fixed daily retainers (now routed across competing firms of each kind, though the retainer totals are fixed).
3. **`overhead`** (firm → `port-office`/`ceres-council`, `e.overhead_per_day`): pre-existing fixed berth/deck lease sized to the tenant's `target_staff` (independent of payee cost).
4. **`berth-fee`** (`america → port-office`, `850` flat per named American ship call) and named-ship **`dock-handling`** (`port-office → hiring-hall`, `10,000` flat per named ship arrival): flat per-call fees rather than per-tonne cargo fees.
5. **`capex-local`** (firm → `repair-yard`, `min(reinv, e.cash // 8)` from positive profit): profit-share capex allocation (independent of `repair-yard` cost; does not consume goods).
6. **`bank-payroll`** (bank → first matching cohort, `bemp.staff * bemp.wage * 26`): pre-existing shortcut (currently `0` because banks start with `staff=0`).
7. **`tri-mars-america` & `tri-belt-earth_rest`**: aggregate multilateral clearing settlements scaled by `credit_tightness()` rather than itemized partner shipments.
*(Non-goods transfers: `income-tax`, `corp-tax`, `*-dividend`, `owner-draw`, `water-royalty*`, `duty-shift`, `proxy-advance`, `share-sale`, `europe-share-loan`, `bank-recap`, `restructure-recap`, `loan-*`, `deposit-interest`, `europe-credit-interest`, `business-investment`.)*

### Known Remaining Issues (5 Seeds × 10 Years)
- In seeds where `repair-yard` hits debt overhang before shedding its excess `129k → 24k` mechanics (e.g., seed 1 in the latest 5-seed run), `repair-yard` hits `cash=0` in Y4, freezing `parts`/`chips`/`robots` deposits (`Air=20`, `parts=231`, `robots=764`, `earth_rest=-7.7B`, `In-Out=+9.38B`). In the other four seeds (2–5), `Air` stays at `100` (with seed 2 dipping to `79` in Y4 and recovering to `100` by Y6), `parts` stays `62–83` (34–85% markup), `robots` stays `144–232`, `Emp` stays `75.7–78.8%`, `MedSav` stays `1,234–3,797`, and `hiring-hall` tracks cargo (`107k–240k`).
- `ring-housing` accumulates `~1.39–1.69B` over 10 years (~`1,650–2,000` scrip per tenant) from retaining `12%` of rent profit.
- `fcl=0, ruin=0` in these 5 trade-on runs because keeping `sh_pop` anchored near `~55k` and paying real dividends keeps shareholders wealthy (`35k–79k`).

---

## 12. Independent Insolvency, Proportional Layoffs, Credit Underwriting & Headcount Audit (post-`58119b8`)

### Structural Fixes Applied
1. **Insolvency tested separately from layoffs (`_run_labor_market`):** Removed the `elif` that blocked restructuring while `staff > min_staff`. Any non-council firm hits insolvency (restructuring if vital, permanent closure otherwise) once `loss_days >= 20` (tracked once per day, not double-counted in overhead) or `debt > fixed_capital` with `profit_month < 0` and `< 3` days cash, regardless of headcount. `_restructure_vital_firm` writes debt down to `<= 70%` of `fixed_capital`, cuts half of excess staff above `min_staff`, resets `loss_days` and `profit_month`, and dilutes ownership.
2. **Proportional layoffs (`_lay_off_proportional`):** Replaced single-person `_lay_off_one` with shortfall cuts (`18%` of excess staff per loss day while cash-short), moving cohort workers cleanly to `unemployed` and logging events for cuts `>= 500`.
3. **Bank credit underwriting:** Banks refuse new firm loans when `debt_defaults > 0`, `profit_month <= 0`, or monthly profit fails `1.2×` interest coverage on `debt + need`. Write-offs now hit bank equity immediately rather than growing bad debt to `3–4.9B`.
4. **Vital monopolies & second route for air-critical `parts`:** Added `"hiring-hall"` to `VITAL_FIRMS` so dock handling restructures instead of vanishing permanently. When `repair-yard` is `failed` or lacks the 30% upfront import deposit for `parts`, `ceres-council` steps in directly to order and pay (with an emergency Credit Union bridge if needed). Council also pays `ishaan-air-plant`'s `overhead_per_day` alongside `air_pay`.
5. **Smooth migration response:** Replaced the flat `0.0016/mo` step function at `unemp_rate > 11%` (which drove the nearly identical `-11% to -13%` population drop across seeds) with continuous arrival/departure rates proportional to unemployment gap, air deficit, and real-wage surplus.

### Opening Headcount & Work Audit (`1.5M` pop, before → after)
| Firm | Old Staff | New Staff | Min Staff | Monthly Payroll (new) | Work / Output at Opening |
|---|---:|---:|---:|---:|---|
| `occator-refinery` | `165,000` | `210,000` | `105,000` | `316.7M` | `800k t/d` water + `278k t/d` propellant (`~5.1 t/w/d`) |
| `ceres-power` | `90,000` | `90,000` | `54,000` | `126.4M` | `1.9M u/d` power (`21.1 u/w/d`) |
| `ceres-vats` | `210,000` | `255,000` | `126,000` | `291.7M` | `1.75M meals/d` local (`6.9 meals/w/d`) + `945k/d` imports |
| `ishaan-air-plant` | `90,000` | `90,000` | `54,000` | `126.4M` | Life support for `1.5M` (`16.7 res/w`) |
| `ceres-council` | `75,000` | `75,000` | `42,000` | `105.3M` | Civic governance for `1.5M` (`20.0 res/w`) |
| `repair-yard` | `150,000` | **`45,000`** | `24,000` | `65.5M` | `25.5k parts/d` (`0.57/w/d`) + `26k chips/d` + `22k robots/d` |
| `port-office` | `105,000` | `105,000` | `60,000` | `142.0M` | `~2,107` bulk hulls + 6 named ships + berth leases |
| `hiring-hall` | `180,000` | **`135,000`** | `30,000` | `140.4M` | `~1.1M–1.58M` cargo-equiv units/d (`~8.1–11.7 u/w/d`) |
| `clinic-spinning-ward` | `75,000` | **`60,000`** | `36,000` | `84.2M` | `1.5M` residents + `22k/d` drugs + `45k/d` medicine |
| `deck-housing` | `0` | `0` | `4` | `0.0M` | Rentier landlord for `~660k` Deck tenants (company extraction) |
| `ring-housing` | `240,000` | `270,000` | `135,000` | `308.9M` | Hab maintenance/ops for `~840k` non-deck tenants (`3.1 res/w`) |
| Unemployed | `120,000` | `165,000` | — | — | `11%` initial labor pool (adjusted by seed/written jobs) |

**Can `repair-yard` earn its costs in an ordinary year?** At opening (`45,000` staff, `65.5M/mo` payroll + `~6.8M/mo` overhead), steady-state `repair-yard` monthly revenue is `~315M/mo` (`chips-robots-upkeep` `194M` + `council-air-parts` `48M` + `parts-upkeep` `32M` + `capex-local` `41M`) against `~188M/mo` imports/dock/metals COGS (`~127M/mo` gross margin). Once `repair-yard` trims toward `~24k` during early cash timing dips, it ends Y10 profitable (`+87M/mo` on seed 1, `102–243M` debt vs. `3.0–4.9B` previously). At `150,000` staff (`218.4M/mo` payroll), it could **never** cover its costs at current part/import volumes — the opening headcount was wrong, not the prices.

### `ring-housing` Cash & Previous `-11% to -13%` Population Explanation
- **`ring-housing` cash (`1.5B–1.8B` in `58119b8`, now `740M–810M`):** Rent + upgrades bring `~471M/mo` vs. `~307M/mo` operating cost (`+164M/mo` profit). After `12%` corporate tax, `88%` dividend payout, and `8%` `capex-local`, `ring-housing` retains `~4%` of profit (`~6–10M/mo`) plus pays down its `520M` debt in Y1–Y4; after debt reaches `0`, retained profit accumulates linearly. Adding `30k` staff (`240k → 270k`) lowers Y10 cash to `740M–810M` (`~1,000` scrip/tenant).
- **Previous `-11% to -13%` population across all 6 seeds:** `_run_monthly_demographics` used a flat `0.0016/mo` (`1.92%/yr`) departure step function whenever `unemp_rate > 11%`. Combined with natural growth (`+0.24%/yr`), every seed above `11%` unemployment lost `~1.68%/yr` for 9 years (`1.55M × 0.9832⁹ ≈ 1.33M`, `-11.3%`). Replacing it with a continuous gap-based formula eliminated the artificial floor.

### Known Remaining Issues (6 Seeds × 10 Years: `1, 2, 7, 8, 11, 12`)
- **All 6 seeds** keep `Air=100` for all 10 years, `parts=42–58` (`10.9–20.0%` markup), `robots=161–198` (`28.9–41.9%`), `medicine=11–16`, `earth_rest=-0.4B to -0.6B`, `repair-yard=open` (`debt 98–243M`), `hiring-hall` tracking cargo (`45k–227k`), `MedSav>0` (`94–591`), and exact SFC+GIT balance.
- Population now ends `-21.5% to -23.6%` (`1.15–1.18M`) because proportional layoffs during cargo slumps spike unemployment and trigger steeper emigration (`arr` stays muted).
- Restructuring still fires heavily over 10 years (`restr=77` on seed 2, `174` on seed 11, `241` on seed 7, `255` on seed 1, `351` on seed 12, `442` on seed 8) with `layoffs=1.44M–1.72M`, driven mostly by `ishaan-air-plant` and `clinic-spinning-ward` hitting `loss_days>=20` when Council or clinic revenue dips temporarily (`bc_f=2–5`, `bu_f=12–14` from honest bank write-offs).
- `fcl=0, ruin=0` because shareholders retain `20k–28k` average wealth.

---

## 13. Calibration Data File, Paper Audit & Proposed v2 Balanced Calibration (post-`ea4aaec`)

### Step 1 & Step 2 Summary (Committed; Bit-for-Bit Identical to `ea4aaec`)
- All assumed numbers moved to `data/society/calibration.json` (each entry has `value`, `unit`, `low`, `high`, `source`, `status` in `{"sourced", "derived", "guess"}`; zero entries are marked `"sourced"` without an opened URL and quote). Loader/validator: `methuselah/society/calibration.py`.
- Bit-for-bit identity verified on `seed=1, residents=120, days=365`: SHA256 `973c392c73a3e226e0913dd660746386526a6b53de1391f3d247bcf07884c02a` matches `ea4aaec` exactly (snapshot, events, and ledger).
- Pre-run paper audit: `python3 -m methuselah.society audit` (`methuselah/society/audit.py`). On `ea4aaec` numbers, it immediately exposes why the station requires constant rescues:
  - **`ishaan-air-plant`:** `-185.1M/yr` (depr. + debt interest unfunded by Council's `pay + oh`).
  - **`ceres-council`:** **`-1,424.3M/yr`** (`3,221.0M` income vs `4,645.3M` expenses; `air_plant_total = 3,217.7M` consumes 100% of Council's entire revenue).
  - **`clinic-spinning-ward`:** **`-1,086.0M/yr`** (`60,000` staff = `1,013.7M/yr` payroll with zero distribution margin on `drugs`/`medicine`).
  - **`repair-yard`:** **`-991.8M/yr`** (buys `chips`/`robots`/`parts`, pays dock tariff, sells at `base_price` with zero landed markup).
  - **`ceres-vats`:** **`-1,193.3M/yr`** (`255,000` staff = `3,510.3M/yr` payroll = `53%` of gross food sales).
  - **`port-office`:** `-160.1M/yr`.
  - **Banks on paper** look healthy (`ceres-credit +201.8M/yr`, `usna-finance +66.6M/yr`, `PostCAR 20–21%`), proving that the `18–21` live bank rescues (`4.4–4.9B`) come from **`-3.62B/yr` of Day-0 operating deficits** cascading into loan write-offs, not from bank interest spreads.

### Step 3: Proposed v2 Calibration (PROPOSAL ONLY — NOT APPLIED)

#### A. Essential Firm Headcounts Derived from Output per Worker
| Firm | Current Staff | Proposed Staff | Output Basis & Productivity | Est. Payroll/yr | Proposed Margin / Funding | Est. Paper Gap/yr |
|---|---:|---:|---|---:|---|---:|
| `occator-refinery` | `210,000` | **`30,000`** | `1.08M t/d` ÷ `36 t/w/d` (ice/electrolysis) | `544M` | Current water/propellant exports | **`+3.4B`** (funds higher water royalty or lower price) |
| `ceres-power` | `90,000` | **`15,000`** | `1.9M u/d` ÷ `127 u/w/d` (solar/fusion) | `253M` | Current utility rates (or cut `10→6`) | **`+2.4B`** (room to halve power price) |
| `ishaan-air-plant` | `90,000` | **`10,000`** | `1` worker per `150` residents (scrubber ops) | `169M` | Council utility tariff incl. depr. + `10k` parts/d | **`+0M`** (break-even municipal utility) |
| `ceres-vats` | `255,000` | **`32,500`** | `1.95M meals/d` ÷ `60 meals/w/d` (auto vats) | `447M` | `6 scrip/meal` (`food_imp 35%`) | **`+1.8B`** (room to cut meal to `4–5`) |
| `repair-yard` | `45,000` | **`25,000`** | `25.5k parts/d` + refit/install | `438M` | Add `15%` landed markup on `parts`/`chips`/`robots` | **`+140M`** |
| `hiring-hall` | `135,000` | **`45,000`** | `1.3M equiv/d` ÷ `29 equiv/w/d` | `563M` | Lower bulk export tariff `4→2 scrip/t` | **`+400M`** |
| `port-office` | `105,000` | **`35,000`** | `2,107` bulk hulls + 6 ships + leases | `569M` | Existing berth/deck leases | **`+1.0B`** |
| `clinic-spinning-ward` | `60,000` | **`40,000`** | `1` per `38` res (low-g/rad medicine) | `676M` | `15%` drug/med margin + `~300/res/yr` visits | **`+150M`** |
| `ceres-council` | `75,000` | **`45,000`** | `3%` of pop (police/fire/vac/courts/civic) | `760M` | `~9%` inc + `12%` corp tax + dividends (`~3.2B`) | **`+1.4B`** |
| `ring-housing` | `270,000` | **`60,000`** | `840k` tenants ÷ `14 tenants/worker` | `826M` | Existing rents (room to lower `11/18→9/14`) | **`+3.0B`** |
| **Subtotal** | **`1,335,000`** | **`337,500`** | **`22.5%` of population** | **`5,245M`** | **Every firm closes ≥ 0 with zero rescues** | **`> 0` across all 10** |

#### B. What the Rest of the 1,500,000 Residents Do for a Living
In a real city of 1.5M, utilities, food, air, and government employ ~`20–25%` of residents. The remaining **`1,042,500` employed workers (`69.5%`)** plus **`120,000` unemployed (`8.0%`)** fill ordinary urban and Belt-hub trades (modeled as aggregate service/industry sectors, not crammed into 10 utilities):
- **Retail, food stalls, hospitality, personal services** (`wanjiru-counter` & thousands of shops/cafes/laundries): **`210,000`** (`14.0%`)
- **Construction, ring expansion, hull outfitting, interior trades**: **`115,000`** (`7.7%`)
- **Local light manufacturing** (seals, textiles, tools, appliances, `emeka-bots` assembly/repair, recycling): **`130,000`** (`8.7%`)
- **Education, apprenticeships, childcare, bio/spin research**: **`125,000`** (`8.3%`)
- **Internal transit, trams, lifts, couriers, local freight** (`amara-couriers`): **`95,000`** (`6.3%`)
- **Communications, software, automation & sensor ops**: **`95,000`** (`6.3%`)
- **Culture, media, recreation, community & elder care**: **`95,000`** (`6.3%`)
- **Belt/asteroid mining, salvage & Ceres-based ship crews** (`salvage-second-thought`, `shipping-lines`): **`92,500`** (`6.2%`)
- **Finance, insurance, escrow, legal, accounting, brokerage** (`claims-exchange`, banks): **`85,000`** (`5.7%`)
- **Unemployed / seeking / between contracts**: **`120,000`** (`8.0%`)
- **Total:** `337,500 + 1,042,500 + 120,000 = 1,500,000` exact.

#### C. Which Conclusions Depend Most on Guesses
1. **Whether Ceres runs a surplus or steady decline** hinges directly on `water_contract_quota_yearly`, `water` spot demand/price, `drugs` price & patient count, and `chips`/`robots` import volumes (American/European drain vs Belt water revenue).
2. **Rescue frequency (`18–21` bank recaps, `59–520` air restructurings)** hinges directly on utility **headcounts & output per worker** (`food`, `air`, `clinic`, `ring-housing`, `occator`) and `air_parts_per_500_day`.
3. **Household savings trajectory** hinges on `wages`, `rents`, `food_meals_per_person_day`, and `tax_rate_income_bps` (only a 2–3 scrip/day shift flips a worker from saving to draining).
4. **Speed of population change (`-11%` vs `-24%`)** hinges on `migration_dep_unemp_slope` and `migration_arr_unemp_max`.

#### D. Top 15 Numbers Most Worth Researching (in Priority Order)
1. **`air_parts_per_500_day` & air-plant staff/resident** — determines `3.2B/yr` Council burden (currently #1 cause of Council bankruptcy & air-plant rescues).
2. **`food_meals_per_worker_day`** — real controlled-environment/hydroponic labor productivity (determines `ceres-vats` 32k vs 255k staff & `-1.19B/yr` gap).
3. **Real city employment share by sector** (retail, construction, health, education, finance, transit, manufacturing) — determines what `1.04M` non-utility residents actually do.
4. **`clinic` staff per resident & medical cost/person/year** — determines whether `clinic-spinning-ward` is `-1.09B/yr` or self-funding.
5. **`water_tonnes_per_worker_day` & `power_units_per_worker_day`** — real industrial utility labor intensity.
6. **Ceres off-station `water` & `propellant` annual demand (`t/yr`) & realistic ship fleet** — drives entire station export income & `hiring-hall` scale.
7. **`drugs` price, dose cadence, and patient share** — drives the American long-life drain & wealth inequality.
8. **Housing maintenance labor per resident & capital depreciation (`depreciation_years`)** — explains `ring-housing` profits & sustainable rent/wage ratio.
9. **Working-class wage-to-rent & food share (`rents_by_ring` vs `wages`)** — sets median savings trajectory & migration pressure.
10. **European/American `chips` & `robots` consumption per capita/GDP** — dominates Rest-of-Earth & America current account balances.
11. **`hiring_cargo_equiv_per_worker_day` & port handling cost per tonne** — sets dock tariff & `hiring-hall` profitability.
12. **Normal annual corporate & household loan default rate (`expected_annual_default_rate`)** — sets bank viability & fair loan/deposit APR spread.
13. **`tax_rate_income_bps` & `tax_rate_profit_bps`** — balances Council budget without endless emergency levies.
14. **Crude `birth_rate_monthly` & `death_rate_monthly` (with long-life treatments)** — anchors long-run demographics.
15. **Migration elasticity to unemployment & real wages (`migration_*_slope`)** — determines whether a recession shrinks Ceres gently or empties it.

---

## 14. Balanced v2 Calibration (`data/society/calibration_v2.json`), Whole-Circle Matrix & Realism Tests

`data/society/calibration.json` (schema 1) remains the default and reproduces `ea4aaec` identically (`events`, `ledger`, `snapshot` match 100%). Select v2 with `--calibration data/society/calibration_v2.json` (or `Simulation.new(..., calibration=...)`).

### A. Workforce, Dependents & Research Benchmarks (All Marked `"guess"` / `"derived"`, ZERO `"sourced"`)
Following `docs/research/04-work-and-robots.md` and `docs/research/sources.md` (no source list yet; nothing marked `"sourced"`):
- **Employment rate of all residents:** **`58.0%` (`870,000` jobs)** (range `48–65%`, vs Earth `47–50%`; higher on Ceres due to younger settler mix and light welfare).
- **Seeking / unemployed:** **`6.0%` (`90,000`, `9.4%` of `960k` labor force)**.
- **Non-working dependents (`36.0%`, `540,000`):** `children` `18%` (`270k`), `students` `5%` (`75k`), `retired` `7%` (`105k`), `carers` `4%` (`60k`), `sick` `2%` (`30k`). Dependents live in `trade="dependent"` cohorts funded by exact double-entry `household-support` transfers from working adults in the same ring (no free money).
- **Key ratios vs research ranges:**
  - Ice mining (`occator-refinery`, `30,000` = `3.45%` of jobs): **`48 t/worker/shift`** (range `29–82`; `30k × 48 = 1.44M t/d` covers `1.02M t/d` water + `0.28M t/d` propellant electrolysis feedstock).
  - Power (`ceres-power`, `6,000` = `0.69%` of jobs): `0.5–1.2 workers/MW` range; close to Earth `0.52%` electric share.
  - Air & life-support (`ishaan-air-plant`, `10,500` = `1.21%` of jobs, `7.0/1,000` res): `4.7–7.4×` Earth water+sewage (`0.94–1.5/1,000` in `sources.md`), justified by closed-loop O2/CO2 scrubbing, pressure seals across 4 spinning rings, and radiation-shielded recovery. Combined `power + air = 1.90%` of jobs (vs `0.97%` Earth utilities).
  - Food (`ceres-vats`, `36,000` = `4.14%` of jobs): `1.75×` Earth open-field `2.37%` floor for indoor hydroponic vats.
  - Construction (`ring-builders`, `66,000` = `7.59%`), Retail (`retail-guild`, `87,000` = `10.00%`), Education (`ceres-academy`, `81,000` = `9.31%` vs Kiruna `7.5%`), Health & care (`clinic-spinning-ward` `34,500` + `commons-guild` culture/elder care `60,000` ≈ `10.9%` combined vs Kiruna `12%`), Main export+port+yard complex (`occator + belt-crews + hiring-hall + port-office + repair-yard = 19.1%` vs `28%` in a smaller mining town).
  - Robots (`robots_and_automation`): `12–15 yr` life (`13.5`), `3–4×` arm installed cost (`3.5×`), `7–12%/yr` upkeep (`9.5%`), `20 hr/day` working (`04-work-and-robots.md`, unchecked).

### B. Zero Cost-Based Funding & Closed Whole-Circle Payment Matrix (`audit --calibration data/society/calibration_v2.json`)
- `ishaan-air-plant` is funded strictly by a published municipal tariff **`air_tariff_per_resident_day = 0.68`** (`Council → ishaan-air-plant`, `council-air-tariff`), **never** `air.staff * air.wage + air.oh`.
- The 9 ordinary trades (`retail-guild`, `ring-builders`, `belt-works`, `ceres-academy`, `ring-transit`, `ceres-comms`, `commons-guild`, `belt-crews`, `claims-houses`) earn revenue exclusively from named buyers: households (per-resident/class `hh-service`), Council (`council-contract`), operating firms (`sector-contract`), and off-station partners (`crew-charter`).
- **Pre-run paper audit (`pop=1,500,000`, `jobs=870,000`, `labor_gap=0`):**
  - Every single one of the **19 firms + `deck-housing`** closes modestly positive (`+10.1M` to `+412.6M/yr`, including `ishaan-air-plant +12.6M`, `repair-yard +56.7M`, `clinic-spinning-ward +203.9M`, `ceres-vats +35.0M`, `ceres-power +142.3M`, `occator-refinery +412.6M`).
  - `Council`: `+19.8M/yr` (`4,154.0M` income vs `4,134.2M` expenses).
  - `Banks`: `ceres-credit +187.6M/yr` (`PostCAR 6.80%`), `usna-finance +60.5M/yr` (`PostCAR 8.40%`).
  - `Households`: `hh-ns-emp` earns `19,787/yr`, spends `19,498/yr` (including supporting `540,000` dependents at `8,602/yr`), saves **`+289/yr`**; `hh-sh` earns `32,529/yr`, spends `24,554/yr`, saves **`+7,975/yr`**.
  - **Sector-by-sector exact payment circle:** `TOTAL Paid = 68,617.3M == Received = 68,617.3M (Net = +0.0)`.

### C. Voyage-Time Flags from `~/Work/methuselah/docs/research/01-ships-and-travel.md` (Unchanged; Not `"sourced"`)
Current `PARTNER_VOYAGE` times remain **unchanged** in code pending Kash's decision on propulsion class. Our trips are **much faster** than minimum-energy Hohmann routes, which implies strong high-thrust engines:
- **Earth (`america`, `earth_rest`, `europe`)**: current `110–160d` (avg `140d`), **`3.4×` faster** than Hohmann one-way **`472d`**.
- **Mars**: current `75–105d` (avg `90d`), **`6.4×` faster** than Hohmann one-way **`574d`**.
- **Belt / Vesta**: current `35–65d` (avg `50d`), **`15×` faster** than Hohmann one-way **`750d`** (launch windows `17.2 yr` apart!).
- Running `50–140d` trips therefore requires strong fusion/advanced propulsion rather than minimum-energy chemical/NTP transfers. Also note the NTP Mars mass breakdown in `01-ships-and-travel.md` (`934t` total, `~850t` LH2, `>200t` tanks) is internally contradictory and should not be cited.

### D. Speed Benchmark: 5,000 Individuals × 30 Days (Before vs After)
| Version | `init` | `advance` (30d) | `groups` | `indiv` | Peak Memory | Balance |
|---|---:|---:|---:|---:|---:|---|
| Before (`v1`, `calibration.json`) | `0.550s` | `5.920s` | `0.967s` | `3.430s` | `7.53 MB` | EXACT OK |
| After (`v2`, `calibration_v2.json`) | `0.591s` | `8.826s` | `3.392s` | `3.626s` | `8.69 MB` | EXACT OK (`1.49×`) |

*(Staggered 7-day ordinary-trade billing + O(W+D) ring household-support pooling cut `v2` `groups` CPU from `8.488s` down to `3.392s`.)*

### E. Council Budget, Capacity-Bounded Shops & Rolling Power Contract (`residents=5,000`, 6 Seeds × 10 Years)

#### Diagnostic Answers
1. **Why `ceres-council` held `16.4B–19.7B` & why jobs fell `850k → 713–723k`:** In `1718f70`, Council collected `~7.0B/yr` (`income-tax 3.2B + corp-tax 2.6B + council-dividend 1.2B`) against `~3.5B/yr` fixed outlays with no spending rule, hoarding `~18B` out of circulation. Adding `_run_monthly_council_budget()` (3-month reserve target; influence-weighted choices across founding families, proxy companies, and pressure from below: tax cuts/hikes, unemployment relief, public works/hiring, founding-share grants, corporate patronage contracts, bank backstop, debt repayment, and logged `"council"` events) brought Council cash to **`627M–1,036M`** (`66–118` decisions/decade) and **eliminated the Y6–Y10 job collapse** (`713–723k` → **`829–842k`**, `776k` on seed 2).
2. **Petra Solis (`2.6–2.9B`) & Wanjiru Lindqvist (`755–816M`):** Petra held **`35%`** of the entire `21,000`-worker `repair-yard` monopoly, and Wanjiru's `2`-staff noodle counter absorbed the whole station's food-stall demand (`~100M/yr`) via `_route_local_spending` with no capacity cap and a `2.5×` incumbent bonus. Separated station monopolies to `1%` operator stakes (`repair-yard`, `hiring-hall`, `claims-exchange`) and added physical daily sales caps per staff (`food: 240/staff/d`, `bots: 520`, etc.) with overflow routed to the matching full-scale sector firm (`retail-guild`, `belt-works`, `ring-transit`, `belt-crews`, `claims-houses`, `repair-yard`). Result at Y10: **Wanjiru = `0.02–0.07M`**, **Petra = `115–162M`**.
3. **Refinery (`0–17` rescues → `0` on all 6 seeds):** Added a **180-day rolling industrial power contract** between `occator-refinery` and `ceres-power` (renegotiating gradually toward spot instead of jumping `5 → 12` overnight) with cost pass-through in `w_g` / `pr_g`. Result: **`0` vital-firm rescues and `0` bank rescues across all 60 simulated station-years** (`endCAR = 0.190–0.199`).
4. **Small-firm `2.5×` incumbent bonus:** Replaced with price, quality, distance, and gradual habit (`min(1.35, 1 + age_days / 900)`) plus per-staff seat capacity. Failures fell from `343–402` (`84–89%` Y1) to **`5–9` (`3–8%` Y1, `70` open)** — now below BLS `20.4%` because `7,200` startup capital and `240/staff/d` revenue make most stalls easily profitable.
5. **Default & fishbowl:** `data/society/calibration_v2.json` remains default (`calibration.json` selectable via `--calibration`). All 7 fishbowl commands pass on it (`follow` verified on `ring-builders`).

#### Six-Seed × Ten-Year Results (`residents=5,000`, Exact SFC+GIT Balance)
| Seed | Pop | Emp% | Jobs Y1→Y10 | MedSav | Top10 | Air | Loans | Fail/Open | V_Y1/Y5 | **VitalR** | **BankR** | Council | In/Out (B) | Petra / Wanjiru |
|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 2 | 1,457,486 | 53.3% | `874k→776k` | 39 | 0.91 | 100.0 | 23.56B | 5/70 | 3%/3% | **0** | **0** | 627M | 63.9/73.1 | 115.4M / 0.07M |
| 3 | 1,507,108 | 55.8% | `870k→841k` | 382 | 0.93 | 100.0 | 29.69B | 9/70 | 8%/9% | **0** | **0** | 1,035M | 92.5/90.6 | 161.9M / 0.07M |
| 5 | 1,500,468 | 56.0% | `869k→840k` | 491 | 0.92 | 100.0 | 28.17B | 6/70 | 4%/5% | **0** | **0** | 1,026M | 88.4/87.5 | 146.3M / 0.03M |
| 61 | 1,496,681 | 55.4% | `862k→829k` | 437 | 0.93 | 100.0 | 28.47B | 6/70 | 4%/5% | **0** | **0** | 996M | 89.7/88.9 | 153.4M / 0.02M |
| 62 | 1,510,030 | 55.3% | `869k→834k` | 541 | 0.92 | 100.0 | 28.87B | 6/70 | 4%/5% | **0** | **0** | 1,036M | 88.1/87.2 | 150.0M / 0.03M |
| 67 | 1,506,845 | 55.9% | `870k→842k` | 544 | 0.92 | 100.0 | 29.13B | 6/70 | 4%/5% | **0** | **0** | 1,027M | 91.4/89.9 | 155.5M / 0.02M |

#### Top 10 Cash Holders by Name at Year 10 (M scrip; incl. Council, Banks Equity & Individuals)
- **seed 2:** `bank:ceres-credit(eq): 2,674M`, `bank:usna-finance(eq): 1,892M`, `ring-builders: 1,388M`, `ceres-council: 627M`, `ceres-academy: 301M`, `belt-crews: 300M`, `ring-housing: 269M`, `clinic-spinning-ward: 202M`, `ceres-comms: 187M`, `commons-guild: 159M`.
- **seed 3:** `ring-builders: 4,080M`, `bank:ceres-credit(eq): 3,346M`, `bank:usna-finance(eq): 2,366M`, `ceres-council: 1,035M`, `ring-housing: 611M`, `clinic-spinning-ward: 557M`, `ceres-vats: 352M`, `ceres-academy: 310M`, `retail-guild: 308M`, `belt-works: 299M`.
- **seed 5:** `ring-builders: 3,358M`, `bank:ceres-credit(eq): 3,179M`, `bank:usna-finance(eq): 2,260M`, `ceres-council: 1,026M`, `ring-housing: 585M`, `clinic-spinning-ward: 469M`, `ceres-vats: 398M`, `ceres-academy: 308M`, `belt-works: 274M`, `ceres-comms: 246M`.
- **seed 61:** `ring-builders: 3,578M`, `bank:ceres-credit(eq): 3,199M`, `bank:usna-finance(eq): 2,323M`, `ceres-council: 996M`, `ring-housing: 571M`, `clinic-spinning-ward: 443M`, `ceres-academy: 309M`, `retail-guild: 294M`, `ceres-vats: 292M`, `belt-works: 270M`.
- **seed 62:** `ring-builders: 3,985M`, `bank:ceres-credit(eq): 3,202M`, `bank:usna-finance(eq): 2,276M`, `ceres-council: 1,036M`, `ring-housing: 558M`, `clinic-spinning-ward: 490M`, `ceres-academy: 308M`, `retail-guild: 295M`, `ceres-comms: 246M`, `claims-houses: 230M`.
- **seed 67:** `ring-builders: 4,022M`, `bank:ceres-credit(eq): 3,290M`, `bank:usna-finance(eq): 2,363M`, `ceres-council: 1,027M`, `ring-housing: 562M`, `clinic-spinning-ward: 491M`, `ceres-vats: 380M`, `ceres-academy: 307M`, `ceres-comms: 246M`, `claims-houses: 222M`.

### F. Realism Tests (`docs/research/05-money-and-trade.md`, After Year 1, `residents=5,000`)
| Test / Benchmark | Observed (6 Seeds) | Status |
|---|---|---|
| 1. `vol(I) > vol(Y) > vol(C)` | `0.30–0.65 > 0.10–0.29 > 0.02–0.06` across all 6 seeds | **PASS (6/6)** |
| 2. Output memory `ac1(Y)` | `0.615–0.882` (close to FRED `~0.80`) | **PASS (6/6)** |
| 3. Uneven firm sizes | `max/min = 83,585×–85,266×`; `79.8%` of open firms `<= 10` staff | **PASS (6/6)** |
| 4. Clustered defaults & failures | Defaults Fano `3.57–6.51 >> 1` (**PASS 6/6**); failures Fano `1.28–2.25` on 5/6 (`0.95` on seed 2) | **PASS (5/6)** |
| 5. Seeds differ in slump timing/depth | Troughs `Q28(-28%)`, `Q36(-20%)`, `Q36(-22%)`, `Q39(-21%)`, `Q39(-24%)`, `Q40(-21%)` | **PASS (6/6)** |
| Small-business failure rate | `5–9` failed / `72–76` founded (`V_Y1 = 3–8%` vs BLS `20.4%`, `V_Y5 = 3–9%`) | **MISS (too low now)** |
| Monthly job turnover (layoff / quit) | `0.02–0.10%/mo` layoffs; `0.20–0.26%/mo` quits (vs U.S. `1.1%` / `2.0%`) | **MISS (open-seat filter)** |
| Budget shares (`rent` / `food`) | `rent 20.8–21.4%`, `food 33.0–33.5%` (food above U.S. `13%`, rent below U.S. `34%` due to shared bunks) | **MIXED** |
| Host export share decline | Not yet measured as a separate series | **Cannot measure yet** |

### G. What Still Misses
- **`ring-builders` cash (`1.4–4.1B`):** `capex-expansion` loans plus Council public-works/patronage contracts all flow into `ring-builders` without matching materials/equipment imports or payout rate.
- **Credit & bank equity growth (`Loans = 23.6–29.7B`, `bc/bu eq = 2.7–3.3B / 1.9–2.4B`):** Profitable firms take `capex-expansion` loans every month with near-zero defaults.
- **Small-business failure rate (`3–8%` Y1 vs BLS `20.4%`):** Removing `2.5×` incumbent weighting with `7,200` startup capital and `240/staff/d` revenue swung churn from too high (`84–89%`) to too low (`3–8%`, hitting `kind_room` at `70` open).
- **Wealth concentration (`top10 = 0.91–0.93`, `sh_avg = 135k–316k` vs `ns_avg = 982–1,542`):** Founding families collect dividends, water royalties, and civic share grants while corporate profit tax drops to `8.5%` under proxy-company patronage.
- **Bilateral partner clearing:** Total `In/Out` nearly balances (`88–92B / 87–91B`), but individual pairs still drift (`america +4.2 to +14.8B`, `earth_rest -8.0 to -8.2B`, `belt -5.6 to -6.6B`, `mars -7.3B to +14.9B`).
- **Cohort quits (`0.20–0.26%/mo`):** Limited by requiring an open higher-paying seat (`staff < target_staff`).

---

## 15. Individual Lives, the Slide, and Scaling Fix (`5f21d25`, `e728fff`)

### A. Root Faults Fixed (Part B & C — commit `5f21d25`)
1. **`init_partners` `1.9166×` scaling bug:** `methuselah/society/economy.py` scaled partner demand/clearing by `rext_total / 2_125_000_000.0` (a v1 constant) instead of `pop_ratio`. At 1.5M residents in v2 (`rext_total = 4.07B`), Mars propellant demand became `532,801` t/d instead of `278,000` t/d (`1.92×`), draining propellant stock to `0.0d` cover while inflating Occator exports, Year-1 `top_tenth_share` (`0.47 → 0.76`), and founding-family dividends (`8–14B/yr`). Passing `scale_override=pop_ratio` in v2 aligns runtime partner flows with `data/society/calibration_v2.json` and `methuselah/society/audit.py`.
2. **Bank-funded `capex-expansion` → dividend loop:** Deducted `depreciation_per_day * 30` before `corp-tax` and dividends, and bounded `capex-expansion` borrowing to `2×` monthly depreciation and `40%` LTV. Ten-year loans dropped from `23.6–29.7B` to **`3.48–5.73B`** (opened `5.56B`).
3. **Export shortage flag & `d120` cover:** `_dispatch_export` now sets `g.shortage_today = True` when `taken < qty`. Day-120 cover on all 6 seeds is now **`13.91–14.13d` water (`0` short)** and **`13.56–14.34d` propellant (`0` short)**.
4. **Council bloc weights:** Removed the free `+0.18` corporate bonus, weighted checked-out non-serious direct holders by turnout (`0.20` quiet / `0.70` when air `< 90` or emergency levy), and reduced wealthy proxy signing (`pc >= 6000`) to `0.016 + boredom * 0.55`. Year-1 weights sit close together (`w_fam 0.351`, `w_corp 0.256`, `w_below 0.305`).
5. **Small-business failures:** Tightened startup capital (`5,400`), overhead (`28/d`), and per-staff seat caps so stalls can fail. Ten-year failure rates moved from `3–8%` to **`26.0–39.8%` Y1 / `29.5–40.9%` Y5** (close to BLS `20.4%` Y1 / `49.4%` Y5).
6. **Watch default start:** Moved `tools/watch/fishbowl.py` and `tools/watch/fake_station.py` from `2260` to **`2180-08-14T00:00:00Z`** (leaving older campaign content dates unchanged).

### B. Seed 71 Typical Household Trace (Non-Shareholder Employed, Per Worker/Year)
| Year | `ns_emp` | Payroll | Inc. Tax | Food (`p`) | Rent | Power+Water | `hh-service` | Med+Drugs | Loan Int. | `fam_div` (total) | MedSav |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Y1 | 792,538 | 20,518 | 3,959 (`19.3%`) | 5,432 (`5`) | 3,386 | 1,220 | 6,257 | 579 | 643 | 3,296M | 1,303 |
| Y5 | 742,861 | 20,304 | 3,918 (`19.3%`) | 6,585 (`6`) | 3,249 | 1,593 | 5,067 | 370 | 859 | 3,273M | 330 |
| Y10 | 716,060 | 20,008 | 4,360 (`21.8%`) | 6,223 (`5`) | 2,909 | 1,537 | 4,719 | 404 | 940 | 2,274M | 33 |

*(Paid to: `ceres-council`, `ceres-vats`, `ring-housing`/`deck-housing`, `ceres-power`/`occator-refinery`, ordinary sector firms, `clinic-spinning-ward`/Europe/America, and `ceres-credit`/`usna-finance`. Dependents share earners' income inside `household-support` (`4.6–5.1B/yr`). With the accidental `1.92×` export windfall removed, the remaining slide is a real structural squeeze: rising food/utility prices, `2.3–3.3B/yr` dividends going to `60k` founding shareholders, and Council raising income tax toward `21.8%` to defend its 3-month reserve.)*

### C. Six-Seed × Ten-Year Results (`residents=5,000`, incl. unseen seeds `83`, `89`; Exact SFC+GIT Balance)
| Seed | Pop | Emp% | MedSav Y1→Y5→Y10 | Top10 Y1→Y10 | Loans | Air | V_Open/Found | V_Y1 / Y5 | VitalR | BankR | Council | In/Out (B) | Council Events |
|---:|---:|---:|---|---|---:|---:|---:|---|---:|---:|---:|---:|---|
| 2 | 1,437,196 | 53.2% | `1,307→95→21` | `0.613→0.933` | 4.18B | 100.0 | 68/101 | 30.7% / 33.3% | 2 | 0 | 301M | 49.3/44.6 | `tax-hike: 17` |
| 71 | 1,437,829 | 53.8% | `1,303→330→33` | `0.654→0.922` | 5.73B | 100.0 | 69/103 | 33.0% / 33.0% | 0 | 0 | 608M | 51.2/44.8 | `tax-hike: 5` |
| 72 | 1,396,207 | 43.3% | `1,317→194→4` | `0.626→0.986` | 4.09B | 100.0 | 68/96 | 26.0% / 29.5% | 4 | 1 | 5M | 45.0/44.0 | `tax-hike: 15` |
| 73 | 1,432,523 | 53.1% | `1,307→62→22` | `0.665→0.896` | 3.70B | 100.0 | 69/102 | 31.4% / 32.4% | 2 | 0 | 652M | 51.6/45.2 | `tax-hike: 8` |
| 83* | 1,371,003 | 43.9% | `1,278→324→3` | `0.636→0.972` | 3.48B | 100.0 | 68/113 | 39.8% / 40.9% | 8 | 1 | 5M | 43.2/42.2 | `tax-hike: 18` |
| 89* | 1,443,086 | 52.7% | `1,298→122→18` | `0.632→0.927` | 4.76B | 100.0 | 68/101 | 32.7% / 32.7% | 0 | 0 | 605M | 51.0/45.6 | `tax-hike: 12` |

*(\*Unseen seeds not used during diagnosis.)*

### D. Individual Lives (Part A — commit `e728fff`)
- **Timing:** `180d @ 5,000` residents runs in **`11.43s`** (baseline `~10.5s`, zero model calls).
- **Skill & Certificates:** Diminishing-return EVE/RuneScape climb mostly from doing the job, boosted by the highest-skilled coworker at the same employer (pre-indexed daily in O(N)). Apprenticeships run **35–56 days alongside work** (pay no longer blocked), add modest skill (`+28..42` before damping), and issue separate `certs` (`apprentice`/`journeyman`, `1,647` earned in seed 71 Year 1). `_pick_training_skill` picks a trade from the current job, a tied person's employer, existing craft, or best opening.
- **Real state-changing turns only** (`choices_total`, `MAX_CHOICES_PER_PERSON = 32`): hired/switched, laid off, quit, promoted/raise, moved home, borrowed/missed payment/defaulted/repaid at a named bank, study/cert, skill milestones (`200/400/600/800`), family/patron/creditor/neighbor tie transfers & trust friction, partnerships formed/ended, children/dependents. Generated residents receive lightweight deterministic ties while authored ties on all 29 written residents remain intact.
- **1-Year Choice-Count Distribution (`5,000` individuals):**
  | Seed | `0` | `1–2` | `3–5` | `6–10` | `11+` | Mean | Median | P90 | Max | Changed Emp |
  |---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
  | 71 | 338 | 2,143 | 1,917 | 594 | 8 | 2.94 | 3 | 6 | 14 | 1,580 |
  | 2 | 235 | 1,914 | 2,127 | 715 | 9 | 3.22 | 3 | 6 | 12 | 1,509 |
  | 72 | 249 | 1,945 | 2,080 | 716 | 10 | 3.20 | 3 | 6 | 13 | 1,511 |
  *(Seed 71 categories: `illness: 3,891`, `study/cert: 3,410`, `skill_milestone: 2,782`, `moved_home: 1,781`, `hired/switch: 1,646`, `promoted: 719`, `tie_action: 251`, `other/owner-draw: 173`, `missed_payment: 23`, `child: 17`, `laid_off: 4`.)*
- **First Five Individuals by Sorted ID (Seed 71, 1 Year — not hand-picked):**
  1. `adaeze-rao` (`choices_total=1`): `occator-refinery`, savings `$1,850 → $10,515`, `zero-g-rigging 0 → 223` (hit 200 on day 329, guided by Rania Toumani).
  2. `amara-ndiaye` (`choices_total=0`): `amara-couriers`, savings `$210 → $6,234`, `courier-craft 420 → 473`.
  3. `captain-oyelaran` (`choices_total=0`): `shipping-lines`, savings `$410 → $1,438`, `zero-g-rigging 420 → 429`.
  4. `chidi-okonkwo` (`choices_total=11`): `hiring-hall`, savings `$2,150 → $1,135,292` (owner draws from Dock Hiring Hall), 3 illnesses, `cargo-handling 0 → 211` (hit 200 on day 346, guided by Aditi Rajan).
  5. `daria-osei` (`choices_total=0`): `shipping-lines`, savings `$910 → $2,182`, `zero-g-rigging 0 → 25`.
  *(Also checked `tunde-bhatt`: `choices_total=0` in Y1; `hiring-hall`, savings `$145 → $9,276`, authored ties intact.)*

### E. What Still Misses
- **Median savings & tail seeds (`72`, `83`):** After removing the `1.92×` partner bug, ordinary `med_sav` slides to `3–33` by Y10, and seeds `72` & `83` fall to `43–44%` employment with `council = 5M`, `vitalR = 4–8`, `bankR = 1`.
- **Council surplus bloc decisions under austerity:** With the `1.92×` export windfall gone, Council stayed below `115%` of its 3-month reserve on all 6 seeds and only emitted `tax-hike` (`5–18` events).
- **Written residents with `0` logged turns:** Written characters start at `420` skill (far from the `600` milestone) and are excluded from random quits/layoffs, so quiet authored lives (`amara-ndiaye`, `captain-oyelaran`, `daria-osei`, `tunde-bhatt`) can record `0` turns in Year 1.
- **Individual deaths ("lost someone"):** Not simulated per individual yet (cohort deaths only); omitted rather than writing flavour text without state change.
- **Bilateral partner clearing:** Total net flow is `+0.96B to +6.37B` over 10 years, while individual partner balances still drift (`america -5.7 to -6.7B`, `belt -2.7 to -3.2B`, `earth_rest -1.7 to -1.8B`, `mars -0.8 to +6.1B`).

---

## 16. Leading Houses, Pressures, Firm Treasury, Council Slump Choices & Research/03 (`3449956`..`40b85e9`)

### A. Rich Family Diagnosis (Before `d822a33`)
In `7ed6f67`, shareholder cohorts went from `268M` cash (`772.5M` deposit, `1,040.4M` total) to `2,327M` cash (`3,099.5M` total) in Year 1 on seed 71 (`+2,059M`, ~44% of `4,680.9M` income). What a rich family could:
- **Want:** almost nothing — no standing, rivals, client loyalty, heir pressure, or council influence tied to spending.
- **Buy:** only a monthly `1/14` trickle of liquid `c.money` (never touching `c.deposit`); no staff, art/education, ventures, vote/debt buying, public works, events, Europe flight, or leaving Ceres.
- **Lose:** practically nothing (only `sales_from_ruin` below `-150` net/person and rare European foreclosure).
- **Fear:** nothing — hoarding earned deposit interest with zero threat, strike, or tax-pressure cost. Hoarding was the rational choice under those rules.

### B. 60 Leading Houses & Pressure Ablations (`d822a33`, `methuselah/society/houses.py`)
- Carved 60 named `House` actors out of shareholder cohorts (`200` shares each = `12,000` of `60,000` shares; exact share, deposit, loan, and `R_ext` conservation). AST-verified zero reads of `median_savings`, `top_tenth_share`, or `_compute_totals`.
- 12 real uses of money compete on marginal value with **no hardcoded splurge share and no bonus favoring events**: `hoard`, `living_staff`, `grown_food`, `drugs`, `art_education`, `venture_loan`, `debt_vote_buy`, `gifts_clients`, `public_works`, `event_sponsorship`, `europe_transfer`, `left_ceres`.
- **6-Seed × 10-Year Results (`residents=5,000`; `180d @ 5,000` CPU = `12.15s`):**
  | Seed | Pop | Emp% | MedSav | Top10 | Loans | NetExt | Council (debt) | Tax I/P | VitalR | BankR | Open V / Y1 Fail | H Spend [min/med/max] | H Events |
  |---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---|---|---:|
  | 2 | 1,421,225 | 53.6% | 514 | 0.865 | 4.81B | +4.77B | 302M (970M) | 18.8/15.0% | **0** | **0** | 127 / 71.3% | 4,604M [6.5/88.0/105.8] | 225 |
  | 71 | 1,455,152 | 54.4% | 377 | 0.929 | 4.54B | +4.63B | 112M (988M) | 16.1/15.0% | **0** | **0** | 119 / 73.8% | 6,403M [21.9/125.2/132.7] | 259 |
  | 91* | 1,386,938 | 52.7% | 314 | 0.916 | 0.55B | +6.53B | 740M (190M) | 19.3/23.0% | 3 | 2 | 112 / 74.8% | 3,885M [15.7/77.6/83.9] | 263 |
  | 72† | 1,054,782 | 34.6% | 0 | 0.933 | 2.16B | -1.88B | 1.6M (325M) | 16.0/23.0% | 108 | 12 | 115 / 73.9% | 1,585M | 308 |
  | 83† | 1,060,722 | 35.3% | 0 | 0.897 | 1.92B | -1.44B | 2.2M (33M) | 19.3/23.0% | 83 | 18 | 116 / 72.9% | 1,621M | 266 |
  | 97*† | 1,095,442 | 34.3% | 0 | 0.963 | 1.92B | -1.63B | 2.0M (39M) | 19.3/23.0% | 79 | 14 | 113 / 73.9% | 1,364M | 205 |
  *(\*Unseen seeds. †Post-`40b85e9` run; seeds `2, 71, 91` from `18c711f`.)*
- **What houses spent on (healthy seeds `2, 71, 91`, 10y totals):** `living_staff 965–1,790M`, `drugs 1,209–1,530M`, `event_sponsorship 812–1,217M` (emergent, 225–263 events, itemized payees: `commons-guild`, `hiring-hall`, `ceres-vats`, `ring-transit`, `clinic-spinning-ward`, `retail-guild`), `art_education 360–706M`, `europe_transfer 262–733M`, `grown_food 150–303M`, `gifts_clients 44–70M`, `public_works 39–71M`, `venture_loan 0M`, `debt_vote_buy 0M`, `left_ceres 0M`.
- **Pressure Ablation (`seed 71`, 5 years, `residents=500`, commit `18c711f`):**
  | Disabled Pressure | House Spend | Events (# / M) | Public Works | Gifts | Europe Flight | Retained Wealth | `med_sav` |
  |---|---:|---|---:|---:|---:|---:|---:|
  | None (all on) | 2,136.0M | 104 / 301.7M | 23.2M | 33.0M | 255.1M | 1,676.2M | 316 |
  | `clients` off | 1,822.2M | **5 / 22.8M** | 30.8M | **0.0M** | 273.5M | 1,627.4M | 314 |
  | `standing` off | 1,543.5M | 41 / 93.0M | **0.0M** | 59.7M | 240.8M | 1,419.5M | 306 |
  | `rivals` off | 1,860.8M | 50 / 129.8M | 30.1M | 2.9M | 279.2M | 1,463.4M | 311 |
  | `heirs` off | **891.1M** | 80 / 120.9M | 98.4M | 43.2M | 118.2M | 725.4M | **11** |
  | `threat` off | 1,102.6M | 22 / 75.4M | **0.0M** | 28.2M | **0.0M** | 2,163.4M | 313 |
  | `hoarding_risk` off | **769.5M** | 35 / 141.7M | **0.0M** | 31.1M | **0.0M** | **2,699.0M** | 305 |

### C. Audit vs Simulation Household Gap & Discretionary Pullback (`3449956`)
Section 15's `hh_trace` wrongly divided **whole-station** spending (including shareholders, unemployed, and dependents) by `ns_emp` alone. Exact Year-1 per-group flows on seed 71 (before `3449956`):
- **`NS_EMP` (`792,538`):** IN `15,179.2M` (`19,153/worker`), own OUT `10,546.4M` + `household-support` `4,676.9M` = `15,223.3M` (`19,208/worker`, net **`-56/worker`** vs audit `+311/worker` because `food` rose `4→5`, `power` `5→7`, and workers paid `100%` discretionary `hh-service` even as savings dropped).
- **`NS_UNEMP` (`110,439`):** IN `2.1M`, OUT `217.2M` (cash+dep fell `125.1M → 0.8M`).
- **`NS_DEP` (`541,652`):** IN `10.9M` + `4,676.9M` support, OUT `4,652.0M` (`47M` had leaked into luxury upgrades).
- **`SH` (`58,906`):** IN `4,680.9M`, OUT `2,501.8M` (cash `268M → 2,327M`, total `1,040M → 3,100M`).
Fix: workers now cut discretionary `hh-service` to `0.70×` below `900` scrip/person and `0.35×` below `350` (`essentials` trim to `0.75–0.80×` below `200`), and dependents are excluded from surplus luxury spending.

### D. Council Slump Choices (`376a2ec`), Firm Treasury (`bda5ee4`, `18c711f`), & Collapse Trace (`40b85e9`)
- **Council deficit options:** `pressure from below` borrows from Ceres Credit (or raises profit tax only); `founding families` cut non-air contracts (`council_contract_mult` down to `0.65`); `proxy companies` borrow from USNA or raise income tax. On healthy seeds (`2, 71`), Council borrowed `19` times and kept income tax at `16.05–18.8%` and profit tax at `15.0%`.
- **Firm hoarding root cause (`msg_2ed41836298c`):** Subtracting non-cash depreciation before `if net <= 0: continue` trapped cash inside firms without funding replacement plant, retiring debt, or paying owners. Guarded replacement capex, debt retirement, and idle-cash return above `4` months payroll (only when `net >= 0` and debt-free) cut year-10 cash on healthy seeds (`2, 71, 91`) sharply: `ishaan-air-plant` `900M → 154–160M`, `belt-works` `1,027M → 458–507M`, `ceres-academy` `918M → 420–501M`, `ring-transit` `708M → 307–330M`, `ceres-comms` `685M → 386–422M`.
- **Uncapped business entry:** Removed the hardcoded `kind_room` ceiling (`67–69` open). Entry now checks available unemployed workers, ring rent affordability, peer/ring profit, and recent 180-day closures (`open_V = 109–127`).
- **Collapse diagnosis (`seed 72` trace):** First restructure hits `Occator Ice & Refinery` on **day `354` (11 days before the 2151–2181 Water Agreement ends at day `365`)**. Selling treaty water at `12 scrip/t` drained cash; `_restructure_vital_firm` then wiped `50%` of debt out of `ceres-credit.equity`, dropping `bc.car()` `0.15 → 0.119 → 0.089 → 0.065` by day `553` (`10` restructures by Y2, `49` by Y5, `140` by Y10), locking Council out of borrowing and forcing `profit-tax: 16` (`23%`). Limiting write-downs to excess debt above `70%` of fixed capital and bumping markups toward cost recovery (`40b85e9`) lowered `vitR` (`131→83` on `83`, `122→79` on `97`), though `72/83/97` still spiral once Occator crosses zero before day 365.

### E. Named Residents, Individual Deaths (`0f0803b`), & Skill-Climb Years
- Removed `not p.written` exclusions from voluntary quits/switches and layoffs; made `save-for-berth`, `buy-bot`, and `pay-off-debt` act; added monthly individual mortality (`deaths_total`, estate to living kin, `'Lost <name>'` on every tied person, young heir takes slot so population stays exact).
- **Seed 71 Year-1 life turns (first 5 by ID + Tunde Bhatt):** `adaeze-rao` (`1`, hit `200` in Zero-G Rigging guided by Nikhil Bhatt; earlier run saw her quit, found/lose Rao Bot Workshop, and rehire), `amara-ndiaye` (`1`, illness), `captain-oyelaran` (`1`, illness), `chidi-okonkwo` (`8`, profit draws + `200` in Cargo Handling guided by Soren Rajan), `daria-osei` (`0`), `tunde-bhatt` (`2`: day 90 paid `600`-scrip berth deposit at Port Office; day 300 switched from Hiring Hall `54/shift` to Repair Yard `71/shift`).
- **Median years to reach skill tiers working full time (50 trials, `cargo-handling`, starting at 0):**
  | Skill Tier | Without Mentor (`3 xp/wk`) | With Good Mentor (`5 xp/wk`) |
  |---:|---:|---:|
  | `400` | `3.44 yr` | `2.12 yr` |
  | `600` | `7.25 yr` | `4.04 yr` |
  | `800` | `11.10 yr` | `7.88 yr` |
  | `1000` | `23.87 yr` | `20.65 yr` |

### F. Checks Against `docs/research/03-air-water-food-body.md` (Design Note Only — Not Built)
- **Water per person (`1/3 t/d` = `333 L/person/day`, `500,000 t/d` at 1.5M):** Unsourced guess in `calibration_v2.json`. Comparable to **gross unrecycled** urban municipal throughput (drinking, cooking, washing, sanitation, leaks — ~310 L/d U.S. domestic), **not** net closed-loop makeup after ISS-style recovery. Per `research/03`, `0.82 kg O₂/d` requires `~0.92 L/d` (`1,380 t/d` station-wide unrecovered); with 90–95% water recovery, net makeup ice loss would be far lower (`~15–50k t/d`).
- **Unequal CO₂ buildup (design note, not built this round):** Resting CO₂ output is `1.04 kg/person/day` (`1,560 t/d` total). On complete scrubber outage: `20 m³/person` packed shelter hits `5,200 ppm` in **4h** (`~3%` in **1d**); `50 m³/person` crowded deck (`old-company-decks`) in **10h** (**2.6d**); `100 m³/person` in **20h** (**5d**); `200 m³/person` roomy ring (`outer-rings-terrace`) in **40h** (**10d**). Future work should replace station-wide `air_health` with per-ring CO₂ so scrubber failures strike crowded decks first.

### G. What Still Misses
- **Treaty-triggered spiral on `72, 83, 97`:** Once `Occator` hits zero cash before day 365, restructures still loop (`79–108` times, `12–18` bank recaps, `emp = 34–35%`, `med = 0`, `council = 1.6–2.2M`).
- **Small-business Y1 failure rate (`71–75%` vs BLS `20.4%`):** Removing `kind_room` lets `~420` ventures launch over 10 years, overshooting realistic churn.
- **Unused house options:** `venture_loan` (`0–1.6M`), `debt_vote_buy` (`0M`), and `left_ceres` (`0` exits) are rarely or never chosen under current relative payoffs.
- **`daria-osei` recorded `0` turns in Y1** on seed 71 (quiet year without illness/switch/milestone).
- **Water throughput vs net recycling** and **per-ring CO₂** remain notes for future rounds.

---

## 17. Ship-Derived Port Economy, Honest `1 MWh` Power, Event Dates & Skill Curve

*Commits on `cold-iced-tea/society`: `38725bb` (paper check v2), `a06cc90` (port economy), `1ac8454` (event dates & weights), `d6d2a3d` (skill curve), `98899d9` (pricing/reserve/rival-drift fixes), `d97b2fd` (unfrozen fuel markup, Council-default tax cap, survivor-biased venture entry), `6e75efe` (power check & Aurora note), `ffa3458` (`1 unit = 1 MWh`, `19.62 GW` plant, reactor-owner Council interest, `usna-finance` buffer).*

### A. Port Economy & Honest `1 MWh` Accounting (`docs/port-paper-check.md`, `ffa3458`)
- Demand derives from `6` ship classes (`23,000` calls/yr = `63.0/d`, `6,388` fleet, `97,475` crew = `0.81%` of `12M` off-Earth) + `1.5B/yr` non-call port exports (`550M` refits, `550M` crew charters, `400M` clearing/escrow) + `1.0M t/yr` Mars/Earth potable water. `port_traffic_scale` and `total_population` are independent settings. Water Agreement quota is `12M t/yr` at `12` scrip/t; `90%` closed-loop domestic water recovery enabled; `water_tonnes_per_worker_day` (`48.0`) stays standalone for future Aurora 4X `accessibility` multiplication.
- **`1 power unit = 1 MWh` at `5 scrip/MWh`** (`14.8 MWh/shift`, ~`3×` cheaper than Earth wholesale `$45/MWh` vs `$220/shift` = `4.9 MWh/shift`, ~`10×` cheaper than retail `1.5 MWh/shift`). `propellant_type` is one switchable setting: **`"h2o2"`** (`6.16 MWh/t` → **`49 scrip/t`**, **`470,800 MWh/d = 19.62 GW`**, `ceres-power = 10,000` staff / `0.51/MW`) built now; **`"water_thermal"`** (`0.35 MWh/t` → `17 scrip/t`, `6.30 GW`) reported in `docs/port-paper-check.md` Section 6.
- **Paper audit (`ffa3458`, `1.5M` pop, `870,000` jobs):** All **19/19** firms positive (`ceres-power +93.2M`, `occator-refinery +122.8M`), Council **`+0.4M`** (`19.3%` income tax), `ceres-credit` `22.10%` post-loss CAR, `usna-finance` `17.23%` (`232.3M` equity), exact `Paid == Received` (`65,841.3M`).
- **3-way Council interest:** Water families (`occator-refinery`), port money (`repair-yard`, `hiring-hall`, `port-office`, `belt-crews`, `claims-houses`), and **reactor owners** (`ceres-power`) now lobby separately in `_run_monthly_council_budget()`.

### B. `seed 103` Separating Event & Pre-`1-MWh` vs `1-MWh` 10-Year Runs (`residents=1,200`)
- **What separated `seed 103` from `seed 72` (before `d97b2fd`):** Through year 2 both were nearly identical (`pw=5, pr=21, tr=1.00, vitR=0`). After Occator staff drifted from `4,508` to `3,511`, a normal `1.28` `belt_demand_wave` in year 3 (`m21–m24`) drained propellant to `0` and pushed markup to `49.2%` (`pr=27`); a dead-zone in `_update_prices` (`ratio=1.00 < 1.15`) froze that boom-peak markup forever even as ships fled to the rival fuel stop (`seed 72` hit the same jump only in year 9). Fixing that dead-zone, keeping Occator surge crew tied to traffic, fixing a stale `min(1600)` Council-default tax cap, and fixing survivor-biased venture entry (`d97b2fd`) produced **6/7 seeds with `vitR = 0`**:
  | Label | `d97b2fd` Emp% / Med / TrSh / VitR / BnkR / V_Y1% | `ffa3458` (`1 MWh`) Emp% / Med / Port% / TrSh / VitR / BnkR / V_Y1% |
  |---|---|---|
  | `seed-2` | 52.2% / 299 / 1.180 / **0** / 15 / 54.8% | 27.4% / 0 / 71.6% / 0.250 / 141 / 33 / 52.8% |
  | `seed-71` | 53.6% / 309 / 1.045 / **0** / 9 / 59.2% | 23.6% / 0 / 70.8% / 0.250 / 130 / 29 / 48.0% |
  | `seed-72` | 45.4% / 141 / 0.787 / 13 / 17 / 57.6% | 26.2% / 0 / 71.1% / 0.250 / 125 / 24 / 55.3% |
  | `seed-83` | 52.7% / 309 / 1.141 / **0** / 12 / 54.7% | 24.0% / 0 / 71.8% / 0.250 / 37 / 16 / 57.6% |
  | `seed-91` | 54.0% / 334 / 1.180 / **0** / 16 / 53.1% | 27.1% / 0 / 70.3% / 0.250 / 110 / 31 / 50.7% |
  | `seed-97` | 50.5% / 309 / 1.023 / **0** / 13 / 53.4% | 33.6% / 24 / 71.2% / 0.250 / 47 / 11 / 55.4% |
  | `seed-103-unseen` | 48.6% / 127 / 0.914 / **0** / 20 / 58.9% | 28.0% / 0 / 71.6% / 0.250 / 131 / 40 / 55.8% |
  | `seed-71-traffic-75pct` | 25.2% / 0 / 0.250 / 80 / 27 / 51.9% | 20.9% / 0 / 73.0% / 0.250 / 204 / 42 / 55.8% |
- Exact SFC invariants held (`InvE = 0`) and sponsored event clustering disappeared (`Mod0 = 0`) on every single run.
- **Root cause of the `ffa3458` (`1 MWh`) regression:** On `seed 71`, `water` rose `12 → 17–18` by `m03–m06` and `power` rose `5 → 6` (`mk=3860`) by `m12`, pushing honest `h2o2` propellant unit cost from `44 → 54` (`price = 54–58`, `+10–18%` above `base_price = 49` even after Occator trimmed markup to `12%`). That crossed the `fuel_ratio > 1.15` rival threshold (`rp = 0.035`), bleeding `traffic_share` down to `0.250` and triggering `hiring-hall` (`75–78` rescues) and `ceres-power` (`24–29` rescues) loops in years 5–10.

### C. Sponsored House Event Dates, Weight Justification & Sensitivity (`1ac8454`, `ffa3458`)
- Events are now scheduled on real days (`announced_day + 1..29`); `0` events clustered on `day % 30 == 0` across all 8 runs.
- **Assumption note (plain statement):** In `houses.py`, `event_sponsorship` draws from 4 needs (`ambition_standing=0.46`, `client=0.40`, `threat=0.30`, `heir=0.18`, `base=0.10`) plus `EVENT_STANDING_GAIN=4.2` (vs `art_education +3.0`, `public_works +3.8`, `gifts_clients +2.8`). That **emergent games exist at all** follows from these assumed weights and the multi-need scoring structure, not solely from world conditions.
- **Halve / Double Sensitivity (`seed 71`, 2y, `residents=300`, on `ffa3458`):**
  | Variant | Events | Event Spend / Total | Share |
  |---|---:|---:|---:|
  | `baseline` | 23 | 33.14M / 273.03M | 12.1% |
  | `base` `0.5×` / `2.0×` | 23 / 28 | 25.68M / 36.17M | 11.9% / 14.4% |
  | `ambition_standing` `0.5×` / `2.0×` | 16 / 42 | 16.04M / 60.35M | 8.5% / 13.5% |
  | **`client`** `0.5×` / `2.0×` | **7 / 59** | **9.61M / 73.25M** | **4.9% / 19.4%** |
  | `threat` `0.5×` / `2.0×` | 16 / 36 | 17.99M / 42.04M | 8.0% / 13.6% |
  | `heir` `0.5×` / `2.0×` | 19 / 42 | 20.64M / 50.57M | 11.0% / 20.0% |
  | `standing_gain` (`+4.2`) `0.5×` / `2.0×` | 23 / 24 | 33.14M / 33.24M | 12.1% / 11.4% |
  *(`client` weight drives the largest swing; `standing_gain` barely moves the share.)*

### D. Skill Curve (`d6d2a3d`, 50 Weekly-Work Trials, `cargo-handling`, Starting at 0)
| Tier | Solo (`3 xp/wk`) | Mentored (`5 xp/wk`) |
|---:|---:|---:|
| `200` | `0.62 yr` | **`0.37 yr`** (4.4 mo) |
| `400` | `1.90 yr` | **`1.13 yr`** (was `2.12 yr`) |
| `600` | `5.62 yr` | `3.31 yr` |
| `800` | `9.46 yr` | `7.15 yr` |
| `1000` | `25.10 yr` | `22.79 yr` |

### E. Honest Remaining Misses (For Reviewers & Next Pass)
1. **`ffa3458` (`1 MWh`) runtime regression:** Honest `h2o2` fuel cost drifts from `49 → 54–58 scrip/t` when `water` (`12 → 17–18`) and `power` (`5 → 6`) rise in year 1, crossing `fuel_ratio > 1.15` and draining `traffic_share` to `0.250` on all 7 seeds (`VitR = 37–141`, `BnkR = 11–40`, `Emp = 23.6–33.6%`). Compare `d97b2fd` (6/7 seeds `VitR = 0`, `Emp = 45.4–54.0%`, `Med = 127–334`).
2. **Repeated `hiring-hall` / `ceres-power` / bank recaps** during collapse (`75–78` `hiring-hall`, `24–29` `ceres-power`, `11–40` bank recaps on `ffa3458`; `9–20` `usna-finance`-only recaps on `d97b2fd`).
3. **Small-business Y1 failure rate (`48.0–57.6%` vs BLS `~20.4%`):** Improved from `71–75%` via median-profit / same-kind checks and `10,800` startup runway, but still ~`2.5×` BLS.
4. **House sensitivity:** `event_sponsorship` emergence depends heavily on assumed `client`/`threat`/`heir` score weights (not solely on world incentives).
5. **Unverified `propellant_type = "water_thermal"` in live 10-year runs** (paper-checked only).

### F. Reproduction Commands
```sh
python3 -m methuselah.society audit
python3 -m unittest tests/unit/test_society.py
python3 -m tests.run --workers 8
PYTHONPATH=. python3 <artifact_scratch>/run_r7_verify.py
```


