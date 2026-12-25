# Playtest: Independent Ship Owner & Salvager (Prospector)

**Character:** Sanaa Haddad (`sanaa-haddad`), age 48 — Salvage pilot, *Second Thought* (`second-thought`), 60% owner of `Second Thought Salvage` (`salvage-second-thought`)  
**Seeds:** `219` (28 weeks / 196 days: `2180-08-14` → `2181-02-26`), `220` (14 weeks / 98 days: `2180-08-14` → `2180-11-20`)  
**Population:** `5,000` promoted residents (`1,500,000` station total), default `calibration_v2.json`  
**Verdict:** The living does **not** add up. Flying a salvage ship pays `0` scrip personally, delivers salvaged parts to the station for `0` scrip, pays `0` fuel or repair bills, leaves hired crew ashore, and loses money every month because of a 21-staff overhead mismatch. Staying docked and never flying more than doubles Sanaa's 6-month wealth (`$5,504` vs `$2,680`).

---

## Story of the Life (354 words)

On 14 August 2180 (Seed 219), forty-eight-year-old salvage pilot Sanaa Haddad woke in her zero-gravity berth at North Berths with 690 scrip in her pocket, 86,625 scrip in Second Thought Salvage's account, 21,000 scrip in firm debt, and a solo departure four days out. On 17 August her firm hired Sadiq Kamau for 50 scrip a shift, filling its lone opening; the next noon *Second Thought* cleared berths without him.

For twenty days Sanaa was marked away while Sadiq drew wages ashore. Her personal cash froze at 813 scrip; her skills did not move. When *Second Thought* docked on 7 September, it delivered 34 salvaged parts into Ceres's general pool for zero scrip, and no event was logged. On 13 September month-end accounting took 756 scrip from the firm, cut its posted wage to 49, and paid Sanaa no owner draw—the same day her lessor Petra Solis drew 1,233,544 scrip from Dockside Repair Yard while still sleeping in Old Company Decks 3, and an equipment fault cut Occator Refinery to 88%.

The loop locked in. *Second Thought* undocked solo on 21 September, 25 October, 28 November, 1 January 2181, and 4 February, returning every twenty days with 21, 27, 30, 40, and 45 salvaged parts—197 parts worth 14,171 scrip at market—for zero scrip to Sanaa or her firm. Every month-end cut the posted wage another scrip down to 44, while Sanaa's own pay stayed 50 whenever she sat in berth. Her only progress was eleven points in vacuum operations (420 to 431) and four scrip in deposit interest. Paying zero rent at North Berths and zero living costs while away, her personal savings crept from 690 to 2,715 scrip by 26 February 2181, with zero life choices recorded.

On Seed 220 her first run stretched to twenty-five days, and on 25 September she fell ill (health 78, three days off). *Second Thought* undocked solo the next day anyway; Spinning Ward Clinic billed her 50 scrip across 27–28 September while she was outbound in the Belt. Over 98 days she hauled 110 unpaid parts, logged one illness, and watched her firm drop to wage 47.

---

## Role Fit & Starting State (`2180-08-14T00:00:00Z`)

Sanaa Haddad is the closest match in Ceres: she is the only written resident who runs an independent salvage outfit (`salvage-second-thought`) and flies an independent salvage vessel (`second-thought`).

| Field | Seed 219 & Seed 220 Opening Value |
|---|---|
| Person | `sanaa-haddad`, age 48, `written=True`, `ambition="steady-living"` |
| Home / Place | `berths-north` (`ring="docks"`, `rent_per_day=0`) |
| Finances | `money=690`, `deposit=0`, `debt=0`, `credit_score=100`, `bank_id="ceres-credit"`, `health=92` |
| Skills | `zero-g-rigging: 420`, `cargo-handling: 420`, `hull-and-seals: 420`, `vacuum-operations: 420` |
| Ties | `harun-taleb` (`neighbor`, 35), `petra-solis` (`lessor`, 40), `ravi-deshmukh` (`prospective-client`, 30) |
| Firm (`salvage-second-thought`) | `owner_id="sanaa-haddad"` (60% Sanaa / 40% `families`), `staff=1`, `target_staff=2`, `min_staff=2`, `wage=50`, `cash=86,625`, `debt=21,000`, `fixed_capital=252,000`, `overhead_per_day=525`, `depreciation_per_day=46` |
| Ship (`second-thought`) | `state="docked"`, `place="berths-north"`, `departs="2180-08-18T12:00:00Z"`, `voyage_days=21`, `dock_stay_days=14`, `crew=["sanaa-haddad"]` |
| Opening Goods Prices | `water=14`, `propellant=21`, `power=5`, `food=4`, `parts=68`, `metals=28`, `chips=182`, `robots=218`, `drugs=185`, `medicine=14` |

**How she falls short of the role:**
1. Her ship has **no fuel tank, no hull condition, no cargo hold, no operating expense, and no voyage revenue**. The realistic prospector ship economics already written in `methuselah/society/port.py:63` (`220 t` propellant, `40 t` water, `180` repair hrs + `28` parts, `5` crew, `68,000` voyage revenue) apply only to anonymous background calls, never to *Second Thought*.
2. Her `lessor` tie (`petra-solis`) and `prospective-client` tie (`ravi-deshmukh`) never generate a single lease payment, repair job, or salvage contract; all three trust scores stayed frozen (`35`, `40`, `30`) across all 294 combined simulated days.
3. Being listed in `owned_open` permanently blocks her from quitting, switching jobs, taking apprenticeships, or founding a venture (`engine.py:2651, 2681, 4684`), while `ambition="steady-living"` has no active behavior branch.

---

## Three Best Moments & Three Dullest Stretches

### Three Best Moments
1. **`2180-09-13` (Seed 219, Day 30) — First real station texture:** Occator Ice & Refinery suffered an equipment fault down to `88%` condition, proxied founding votes shifted `0 → 836`, station unemployment jumped `+20,816`, and Petra Solis drew `1,233,544` scrip from Repair Yard—giving a genuine reason for a salvager to worry about fuel prices and eye Petra as a patron (even though none of those mechanics actually reached Sanaa).
2. **`2180-09-25` → `2180-09-28` (Seed 220, Days 42–45) — The illness departure collision:** Sanaa fell ill (`health=78`, 3 days off) 36 hours before *Second Thought*'s scheduled solo departure. Watching whether a sick solo pilot would postpone undocking created real dramatic tension—before exposing a sharp bug when the ship launched anyway and Ceres's clinic billed her from deep space.
3. **`2181-02-24` (Seed 219, Day 194) — Peak salvage haul (`45` parts) + market shift:** *Second Thought* returned with `45` salvaged parts (`3,240` scrip at `parts=72`), right after propellant finally moved (`21 → 20 → 22`), food rose (`3 → 4`), and two great houses (`Das House`, `Kowalski Trust`) spent `2.02M` scrip on apprentice trials and a harvest supper (`2181-02-10`). On paper this should have been Sanaa's payday; in practice it paid `0`.

### Three Dullest Stretches
1. **`2180-09-22` → `2180-10-10` (Seed 219, Days 39–57) — 19 consecutive days of total stasis:** *Second Thought* was `outbound`/`away`. Zero events fired across the entire 1.5M-person station for 14 straight days (`Days 43–56`). Sanaa's money (`1,071`), deposit (`118`), health (`100`), skills (`423`), ties, and choices (`[]`) did not change by a single unit; firm cash mechanically ticked `+$25` Mon–Sat and `+$75` Sun.
2. **`2180-10-26` → `2180-11-14` (Seed 219, Days 73–92) — Identical 20-day deep-freeze + hidden haul:** Run #3 repeated the exact same zero-income, zero-skill, zero-event void, then docked on Nov 14 with `27` salvaged parts that produced neither an event (`voyages_done % 2 != 0`) nor a single scrip.
3. **`2180-12-19` → `2181-01-21` (Seed 219, Days 127–160) — Five weeks of frozen prices and mechanical cycling:** Every commodity price barely budged (`water=12, propellant=21, power=5, food=3, parts=72, metals=33` unchanged for 3+ straight weeks), Sanaa drifted through docked shift work (`+$34/d`) into Run #5 (`20` days frozen, `40` hidden unpaid parts), and logged `0` choices across her first 196 days on Seed 219.

---

## Faults (Most Serious First)

### 1. Salvaged parts are donated to the station for `0` scrip, and half of all hauls are hidden from the event log
- **Seeds & Dates:** Seed 219 (`2180-09-07`, `2180-10-11`, `2180-11-14`, `2180-12-18`, `2181-01-21`, `2181-02-24`); Seed 220 (`2180-09-12`, `2180-10-16`, `2180-11-19`).
- **Exact Numbers:**
  - Seed 219 (196 days, 6 runs): `34 + 21 + 27 + 30 + 40 + 45 = 197` parts worth **`14,171` scrip** at prevailing `parts` prices (`71–73`). Paid to Sanaa: **`0`**. Paid to `salvage-second-thought`: **`0`**. Runs #1 (`34`), #3 (`27`), and #5 (`40`) emitted no event.
  - Seed 220 (98 days, 3 runs): `28 + 39 + 43 = 110` parts worth **`7,959` scrip** (`parts=72–73`). Paid: **`0`**. Runs #1 (`28`) and #3 (`43`) emitted no event.
- **Cause & Repro:** `Station.new(219, 5000)`, advance to Day 58 (`2180-10-11T12:00:00Z`). Event `[7]` logs `"Second Thought returned with 21 salvaged parts."` Inspect `salvage-second-thought` cash on Day 57 (`86,169`), Day 58 (`86,194`, standard `+$25` away tick), Day 59 (`86,169`, standard `-$25` docked tick). In `methuselah/society/engine.py:1520-1524`, `_arrive_ship` calls `self._produce_good("parts", salv)` with zero payment transfer and gates `_emit` on `sh.voyages_done % 2 == 0`. Those free parts enter station stock sold by `repair-yard`.

### 2. `Second Thought Salvage` pays 21-staff overhead (`525/day`) and debt (`21,000`) while capped at 2 staff (`600/day` revenue), permanently blocking profit and owner draws
- **Seeds & Dates:** Seed 219 Days `0–180` (`2180-08-14` → `2181-02-10`); Seed 220 Days `0–90`.
- **Exact Numbers:**
  - Initialized with `tgt=21` (`engine.py:565`), setting `overhead_per_day = 21 * 25 = 525` (`15,750/mo`), `fixed_capital = 252,000` (`depreciation_per_day = 46` = `1,380/mo`), and `debt = 21,000` (`~145/mo` interest + `~544/mo` principal).
  - Then `engine.py:761` clamps `target_staff = max(min_staff, staff) = 2`. Under `_route_local_spending` (`engine.py:4227`), `salvage` revenue is capped at `300/staff/day` = **`600/day` (`18,000/mo`)**.
  - Month 6 accounting (Seed 219, Day 180): `18,000` revenue `- 15,750` overhead `- 1,900` payroll `- 1,380` depreciation = **`-1,030` `profit_month`** (`cash: 86,625 → 84,296`, posted wage cut every month `50 → 49 → 48 → 47 → 46 → 45 → 44`, owner draws = **`0`** despite Sanaa owning 60%!).
- **Repro:** `sim = Simulation.new(219, 5000); sim.advance(180*1440); e = sim.employers["salvage-second-thought"]` → `staff=2, target_staff=2, overhead_per_day=525, profit_month=-1030, wage=44, cash=84296`.

### 3. Flying the ship freezes pilot wages (`0/day`) and skill XP, making staying docked pay more than double flying
- **Seeds & Dates:** Seed 219, Days `0–180` (`106` days `away`, `74` days `docked`).
- **Exact Numbers:** Flying 5 Belt runs leaves Sanaa at **`$2,680`** (`1,268` cash + `1,412` deposit) on Day 180 (`450–602/mo` gross). Removing her from `second-thought.crew_ids` so she stays docked in the exact same run leaves her at **`$5,504`** (`+$2,824`, **+105%**) while worsening her firm's monthly loss (`-1,030 → -1,730`) because the firm stops getting free labor while she is in space!
- **Cause & Repro:** `engine.py:2545` skips payroll and skill XP whenever `p.doing == "away"`, and `_arrive_ship` pays no voyage settlement.

### 4. Sick solo pilot undocks into deep space and pays Ceres clinic fees from the Asteroid Belt
- **Seed & Dates:** Seed 220, Days `42–45` (`2180-09-25` → `2180-09-28`).
- **Exact Numbers:** On Day 42 (`2180-09-25`), Sanaa fell ill (`hp=78, sick_days=3`). On Day 43 (`2180-09-26T12:00:00Z`), *Second Thought* departed solo (`state="outbound"`, `doing="away"`). On Days 44 (`2180-09-27`) and 45 (`2180-09-28`), while outbound in the Belt, `clinic-spinning-ward` deducted **`25` scrip/day** (`$1,079 → $1,054 → $1,029`, `50` scrip billed in space).
- **Cause & Repro:** `Station.new(220, 5000)`, advance day by day from Day 41 to Day 46. `_depart_ship` (`engine.py:1485`) does not check `p.sick_days > 0`, and `_run_residents_day` (`engine.py:2505-2509`) charges `clinic-fee` before checking `p.doing != "away"`.

### 5. Complete decoupling from fuel prices, repair costs, and hired crew
- **Seeds & Dates:** Seed 219 (`propellant=21→20→22`, `parts=68→73`) vs Seed 220 (`propellant=21→20→19→20`, `parts=68→73`), Days `0–90`.
- **Exact Numbers:**
  - Fuel sensitivity: Propellant was `10%` cheaper on Seed 220 (`19` vs `21`), yet `salvage-second-thought` paid **`0`** for propellant and **`0`** for parts/repairs on both seeds; its Month 2 operating cashflow (`IN=18,000, OUT=17,644, NET=+356`) was **identical to the scrip** across both seeds.
  - Crew bug: Hiring `res-0075` (Sadiq Kamau, Seed 219 Day 3, `vacuum-operations: 13`) or `res-0071` (Seed 220 Day 3) fills `salvage-second-thought` to `2/2`, yet `second-thought.crew` remains `['sanaa-haddad']` permanently while the employee sleeps in `inner-rings-commons` ashore.
- **Repro:** `s = Station.new(219, 5000); s.advance(7*1440)` → `salvage-second-thought` has `staff=2`, `second-thought['crew'] == ['sanaa-haddad']`, `s.person('res-0075')['doing'] == 'sleep'`.

### 6. Rent-free berth living (`0/day`) + millionaire yard-welder tie sleeping in cheapest bunks
- **Seeds & Dates:** Seed 219 Days `0–196`; Seed 220 Days `0–98`.
- **Exact Numbers:**
  - `berths-north` has `rent_per_day = 0` (`engine.py:2583`). Sanaa paid **`0` scrip rent** in 6 months despite having `petra-solis` as `lessor`.
  - Meanwhile `petra-solis` (1% equity in 46,586-staff `repair-yard`, `engine.py:121`) drew `1,233,544` (Day 30), `995,846` (Day 60), `1,147,755` (Day 90), `1,061,399` (Day 120), `10,091` (Day 150), and `59,324` (Day 180) = **`4,507,959` scrip** in 6 months (`$3,432,923` net on Day 180—374× richer than #2 richest resident Deepa Iyer at `$9,174`), yet remained in `old-company-decks-3` (`3/day` bunks) because `ambition="steady-living"` never triggers housing upgrades.
- **Repro:** `s = Station.new(219, 5000); s.advance(180*1440); s.person('petra-solis')`.

### 7. Zero agency for small-firm owners (`owned_open` trap) + stale individual wages
- **Seeds & Dates:** Seed 219 Days `0–196`.
- **Exact Numbers:** `salvage-second-thought.wage` fell six times (`50 → 44`), while `sanaa-haddad.wage` stayed `50` (employee wages never sync to firm wage cuts). Because `sanaa-haddad` is in `owned_open`, `_pursue_ambition`, `_run_person_life_turns`, and `_run_monthly_business_dynamics` skip her entirely: **`0` `recent_choices` in 196 days** on Seed 219. Also, **0 new ventures** launched across all 5,000 individuals in 180 days because #2 richest resident reached only `$9,174` vs `founder_savings_min = 13,000`.
- **Repro:** `s = Station.new(219, 5000); s.advance(196*1440); s.person('sanaa-haddad')['recent_choices']` → `[]`.

### 8. Minor mechanical faults observed in play
- **Off-by-one voyage math (`engine.py:1468, 1489`):** `voyage_days // 2 + voyage_days // 2` turns *Second Thought*'s announced `"21-day Belt run"` (`2180-08-18T12:00Z`) into **`20.0` days** (`arrives=2180-09-07T12:00Z` on Seed 219).
- **Stale location while away (`engine.py:1497`):** `ship['place']` and `sanaa['place']` remain `'berths-north'` throughout outbound/away voyages.
- **Suppressed ship departure events (`engine.py:1492`):** `voyages_done % 3 == 0` hides 2 of every 3 independent ship departures and all scheduled ship departures (`Salt Ledger`, `Cinnabar Express`, `Veridian Loop`), leaving multi-week stretches with literally `0` station events.

---

## Budget Check (Simulation Ledger)

### Sanaa Haddad — Personal Monthly Income & Spending

**Seed 219 (Months 1–6, 180 days):**

| Month | Away / Docked | Salvaged Parts (Unpaid) | Income (`payroll` + `dep-int`) | `income-tax` | `food` | `power` + `water` | `rent` | `clinic` / `med` / `other` | Net Saved |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| M1 (`d1–30`) | 20d / 10d | 34 (`2,414`) | `450` (`450 + 0`) | `90` | `68` | `15` (`6+9`) | `0` | `0` | `+277` |
| M2 (`d31–60`) | 20d / 10d | 21 (`1,533`) | `450` (`450 + 0`) | `90` | `60` | `15` (`6+9`) | `0` | `0` | `+285` |
| M3 (`d61–90`) | 18d / 12d | 0 (`0`) | `500` (`500 + 0`) | `100` | `72` | `22` (`10+12`) | `0` | `0` | `+306` |
| M4 (`d91–120`) | 16d / 14d | 27 (`1,944`) | `601` (`600 + 1`) | `120` | `84` | `25` (`10+15`) | `0` | `0` | `+372` |
| M5 (`d121–150`) | 16d / 14d | 30 (`2,160`) | `601` (`600 + 1`) | `120` | `84` | `20` (`8+12`) | `0` | `0` | `+377` |
| M6 (`d151–180`) | 16d / 14d | 40 (`2,880`) | `602` (`600 + 2`) | `120` | `84` | `25` (`10+15`) | `0` | `0` | `+373` |
| **6-Mo Avg** | **17.7d / 12.3d** | **25.3 (`1,822`)** | **`534`** | **`107`** | **`75`** | **`20`** | **`0`** | **`0`** | **`+332`** |

*(Opening `690` + `1,990` net = `2,680` on Day 180: `1,268` cash + `1,412` deposit.)*

**Seed 220 (Months 1–3, 90 days):**

| Month | Away / Docked | Salvaged Parts (Unpaid) | Income (`payroll`) | `income-tax` | `food` | `power` + `water` | `rent` | `clinic-fee` | Net Saved |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| M1 (`d1–30`) | 25d / 5d | 28 (`2,016`) | `250` | `50` | `38` | `10` (`4+6`) | `0` | `0` | `+152` |
| M2 (`d31–60`) | 17d / 13d | 0 (`0`) | `450` | `90` | `78` | `20` (`8+12`) | `0` | `75` (`50` in space!) | `+187` |
| M3 (`d61–90`) | 16d / 14d | 39 (`2,847`) | `600` | `120` | `84` | `20` (`8+12`) | `0` | `0` | `+376` |

### `Second Thought Salvage` — Firm Monthly Cashflow (Seed 219, 180 days)

| Month | `service-fee` IN | `overhead` OUT | `payroll` OUT | `loan-interest` OUT | Principal Repaid | Depreciation (non-cash) | Accounting Profit | End Cash / Debt |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| M1 | `17,100` | `15,750` | `1,600` | `148` | `583` | `1,380` | `-1,630` | `85,644` / `20,417` |
| M2 | `18,000` | `15,750` | `1,750` | `144` | `567` | `1,380` | `-880` | `85,433` / `19,850` |
| M3 | `18,000` | `15,750` | `1,750` | `140` | `551` | `1,380` | `-880` | `85,242` / `19,299` |
| M4 | `18,000` | `15,750` | `1,900` | `140` | `536` | `1,380` | `-1,030` | `84,916` / `18,763` |
| M5 | `18,000` | `15,750` | `1,900` | `145` | `521` | `1,380` | `-1,030` | `84,600` / `18,242` |
| M6 | `18,000` | `15,750` | `1,900` | `148` | `506` | `1,380` | `-1,030` | `84,296` / `17,736` |

**Do I believe this budget? No.**
- **Personal side:** Sanaa saves **62% of gross income** (`+332/mo` on `534/mo`) only because she pays `0` rent, eats `0` food for 18 days/month in space, pays `0` utilities in space, buys `0` basic medicine/retail/services (`hh-service` runs on cohorts, not individuals under `15,000` scrip), and spends `0` on her ship. Meanwhile her gross pay (`534/mo`) is less than half an ordinary desk clerk's (`Ravi Deshmukh` saved `+$4,718` over 6 months vs Sanaa's `+$1,990`) because flying earns `0`.
- **Firm side:** `Second Thought Salvage` looks like a zombie utility: `100%` of its revenue (`18,000/mo`) is a flat `repair-yard` retainer unrelated to voyages, `87.5%` of revenue evaporates into a phantom 21-staff overhead (`15,750/mo`), `0` goes to propellant/parts/repairs, `0` comes from selling `14,171` scrip of salvaged parts, and `0` reaches Sanaa as 60% owner.

---

## Weekly Play Summary & Decision Classifications

Every decision made across **28 weekly steps on Seed 219** (`2180-08-14` → `2181-02-26`) and **14 weekly steps on Seed 220** (`2180-08-14` → `2180-11-20`) classified as **SUPPORTED**, **MISSING**, or **IMPOSSIBLE**:

| Decision / Action Attempted | Weeks Raised | Status | What Actually Happened |
|---|---|---|---|
| Hire a second worker for open slot (`open=1`) | 219 W1; 220 W1 | **SUPPORTED** *(partial)* | Sim hired `res-0075` (219 d3) / `res-0071` (220 d3), but never put them on `second-thought.crew`. |
| Sweep surplus cash into interest-bearing bank deposit | 219 W6, W7, W10, W11, W14, W19, W20, W24, W25; 220 W10, W11 | **SUPPORTED** | Automatic sweeps above `1,050` cash into `ceres-credit` deposit (`1,412` by d180); earned `+4` scrip interest. |
| Sell salvaged parts at market price (`parts=71–73`) on docking | 219 W4, W9, W10, W14, W18, W19, W20, W23, W28; 220 W5, W9, W10, W11, W14 | **MISSING** | 197 parts (219) and 110 parts (220) added to global `parts` stock for `0` scrip. |
| Buy propellant when cheap (`19–21/t`) / conserve fuel on burn | 219 W1, W3, W6, W12, W23, W27; 220 W1, W2, W6, W7, W11 | **MISSING** | Ships consume `0` propellant; fuel price changes had `0` effect on firm costs. |
| Pay Petra Solis (`repair-yard`) for hull/seal inspection & repairs | 219 W1, W4, W5, W10; 220 W1, W5 | **MISSING** | Ships have no hull/seal wear and never buy repairs or `parts`. |
| Put hired hand (`res-0075` / `res-0071`) onto ship crew or fire them | 219 W1, W4, W6, W11, W14, W16, W25; 220 W5, W6 | **MISSING** | Hired staff never board ships; owner cannot assign crew or fire idle staff while solvent. |
| Postpone or cancel departure (e.g., when sick on 220 W7, or without contract) | 219 W5, W10, W16, W21; 220 W7, W12 | **MISSING** | Departures run on an unbreakable timer even when the solo pilot is sick (`hp=78`). |
| Sign salvage/charter/escrow contract with Ravi Deshmukh or Harun Taleb | 219 W1, W5, W9, W15, W17, W18, W25; 220 W1, W6 | **MISSING** | Ties never interact with ships, contracts, or salvage; trust scores never moved. |
| Pitch rich tie (`Petra`, `$1.1M–$3.4M`) or a House (`Chen`, `Das`) for *colleganza* voyage backing | 219 W6, W20, W23, W27; 220 W6 | **MISSING** | No patronage/venture-financing link between individuals, houses, and voyages (`venture_loan = 0`). |
| Take an owner profit draw or adjust firm wage / pricing | 219 W4, W5, W6, W9, W19; 220 W5 | **MISSING** | Firm structurally locked at `-1,030/mo` loss; owner has no pricing/draw/restructuring control. |
| Choose Belt salvage target, risk level, or haul freight (`water=12` arbitrage) | 219 W2, W3, W8, W12, W15, W17, W21, W26; 220 W2, W3, W8 | **MISSING** | Voyages are a black-box timer (`outbound → away → docked`) with a single `randint(18, 45)` roll. |
| Quit bleeding firm, switch to `repair-yard`/`belt-crews`, or enroll in study | 219 W5, W8, W9, W10, W13, W14, W19, W24, W28; 220 W10 | **MISSING** | Works for non-owners (Ravi studied on 219 d78 / 220 d50), but `p.id not in owned_open` locks Sanaa out. |
| Buy/rent a salvage bot or upgrade *Second Thought*'s scanners/rig | 219 W11, W14, W15, W19 | **MISSING** | Only `ambition=="buy-bot"` buys bots; no ship equipment/upgrades exist. |
| Move off zero-g `berths-north` to Inner Rings (`inner-rings-commons`) | 219 W11, W20 | **MISSING** | Only `ambition=="move-up-ring"` upgrades housing, and `berths-north` isn't on `HOUSING_LADDER`. |
| Start a rival salvage/repair stall with `$2,500` savings + credit | 219 W20, W24, W25 | **MISSING** | `owned_open` blocks her, and `founder_savings_min = 13,000` is unreachable for any worker in 6 months (0 ventures on station). |
| Instant real-time trading/management on Ceres while out in the Belt (no light/ship delay) | 219 W2, W7, W13 | **IMPOSSIBLE** | Rightly impossible physically: Ceres–Belt comms take minutes and cargo/bodies take weeks; however, standing orders / radio instructions to ashore staff (`res-0075`) *should* be possible and are MISSING. |

---

## MISSING Choices (Ranked by Impact on This Life)

1. **Real voyage economics (fuel + repairs + crew shares + paid salvage/freight sales):** Buying `propellant` and `parts`/repairs before undocking, paying crew a share or voyage wage, and selling salvaged `parts`/`metals`/`chips` at actual Ceres market prices (or holding stock when prices are low). Without this, the entire prospector role does not exist.
2. **Schedule & departure control (delay, cancel, route/risk choice):** Deciding *when* to undock (never flying sick!), *where* to go (safe inner-Belt scrap vs risky deeper wrecks vs paid water/cargo charter), and *whether* to sit out high fuel prices.
3. **Crew hiring, boarding, and articles:** Putting hired hands onto the actual ship manifest, setting wage vs crew-share split, firing dead weight, and having crew skills affect haul size and accident/delay odds.
4. **Patronage & *colleganza* voyage financing:** Pitching a wealthy contact (Petra Solis) or a House (`Das House`, `Chen Trust`) to finance fuel, repairs, or a second hull in exchange for a voyage profit split—turning ties into real leverage.
5. **Ship ownership, refit, mortgage, and exit:** Upgrading scanners/cutters/cargo bay, taking a collateralized ship loan (with actual repossession risk!), leasing or selling *Second Thought*, or winding down a losing firm so the owner isn't trapped in `owned_open`.
6. **Berth leases & real living costs at the docks:** Paying actual berth rent to Port Office or a lessor (`petra-solis`), buying ship provisions (`food`/`water`) before departure so voyages consume real supplies instead of putting the crew in zero-cost stasis.
7. **Contract brokerage & claims:** Taking paid salvage, towing, or prospecting charters through `claims-exchange` (`ravi-deshmukh`, `farid-mensah`) with escrow and penalties for missed delivery.

---

## Exploits Found (Smartest Legal & Crooked Routes)

Tested empirically on Seed 219 (180 days) against the actual rules in `methuselah/society/engine.py`:

### Legal Route 1 — The Ship-Free "Salvage Skiff" Retainer Farm (Broken / No Counterplay)
- **Why it works:** `repair-yard` pays a hardcoded `2,500/day` (`75,000/mo`) `service-fee` to `kind=="salvage"` firms (`engine.py:2101`) regardless of whether any ship exists or flies. While Sanaa's real salvage firm is cursed with `overhead=525/d`, `depr=46/d`, `debt=21,000`, and `target_staff=2`, any new `venture-*` `Salvage Skiff` (`engine.py:4739`) spawns with **`overhead=28/d` (18.75× lower), `depreciation_per_day=0` (unset default!), `debt=0`, `target_staff=12`, and `100%` ownership**.
- **Steps:** (1) Accumulate `10,800` startup capital (`vacuum-operations >= 380`). (2) Launch a `Salvage Skiff` venture at `berths-north` with **no ship**. (3) Let `_run_labor_market` hire `12/12` cheap hands (zero skill check on hires). (4) Collect `1,900/day` (`57,000/mo`) from `repair-yard`'s `service-fee` forever without buying fuel, parts, or a hull.
- **Verified Result (Seed 219, 180d):** Filled `12/12` staff, made **`+18,460/mo`** profit, paid Sanaa **`~12,500/mo`** in owner draws (`12,960` d120, `12,658` d150, `12,383` d180), reaching **`$74,062`** personal wealth + `$17,408` firm cash (**`$91,470` total — 27.6× richer** than actually flying *Second Thought*!). **Counterplay:** None. `repair-yard` never audits output or cancels the retainer.

### Legal Route 2 — Ground *Second Thought* Permanently (Broken Incentive)
- **Why it works:** Flying sets `doing="away"`, which zeroes out pilot wages (`0/d`) and generates `0` salvage revenue; sitting in berth pays `50/shift` with `0` rent at `berths-north`.
- **Steps:** Remove Sanaa from `second-thought.crew` (or refuse to undock) and live rent-free at `berths-north` collecting daily docked shifts.
- **Verified Result (Seed 219, 180d):** Sanaa ends at **`$5,504`** vs **`$2,680`** flying (**+105%** richer for doing nothing), while `Second Thought Salvage`'s loss deepens (`-1,030 → -1,730/mo`). **Counterplay:** None; Port Office never revokes berth rights or fines idle ships.

### Legal Route 3 — Chasing a 1% Station Monopoly Stake (Too Easy / Broken Scaling)
- **Why it works:** Operator stakes of `1%` in station-wide monopolies (`repair-yard`, `hiring-hall`, `claims-exchange`) pay out straight from `1.5M`-resident turnover with zero governance, rival challenge, or lifestyle pressure (`petra-solis` collected **`4.51M` scrip in 6 months** while living on `3/day` bunks!). Any optimizing player AI ignores prospecting entirely and targets marriage/inheritance/purchase of a monopoly share.

### Crooked Route 1 — Deposit-Shielded Free Loan Write-Offs (Broken / No Counterplay)
- **Why it works:** `_transfer(p.id, bank.id, intr, "loan-interest")` (`engine.py:3089`) calls `_get_spendable`, which checks **only `p.money` and never `p.deposit`** (`engine.py:889`). When `paid_i < intr`, the `else` branch calling `_repay_loan_principal(..., allow_savings=True)` is skipped completely. After 3 months, the bank writes off **50% of remaining debt** out of bank equity (`engine.py:3096`) while leaving the borrower's `deposit` untouched **in the exact same bank**—and keeps paying 2% deposit interest on it!
- **Steps:** (1) Borrow `2,400` scrip from `ceres-credit`. (2) Sweep all `money` into `deposit` at `ceres-credit`, leaving `money=0` (and keep `home="berths-north"` so rent is `0`). (3) Quit/avoid payroll so `money` stays `0` at month-end. (4) Repeat every 90 days as half the debt is erased each quarter.
- **Verified Result (Seed 219, 180d):** Borrowed `2,400`, shielded `3,090` in `ceres-credit` deposit; `ceres-credit` wrote off **`1,200` on Day 90** and **`600` on Day 180** (**`1,800` = 75% forgiven for free**), paid monthly deposit interest into her pocket, and left **`$2,056` untouched** in her deposit (and on Day 106 she even automatically borrowed an extra `60` scrip from Ravi Deshmukh!). **Counterplay:** None—no deposit offset, no wage garnishment, no asset/ship seizure, no eviction, no arrest.

### Crooked Route 2 — Corporate Shell Liquidation & Payroll Stripping (No Counterplay)
- **Why it works:** Non-vital firm insolvency (`_fail_employer`, `engine.py:4652`) writes off `100%` of firm `debt` with **zero personal liability**, zero owner credit-score penalty, and zero clawback of prior owner draws or inflated payroll. Once player controls exist, a crooked owner of a multi-owner firm (like `salvage-second-thought`: 60% Sanaa / 40% `families`, `$86.6k` cash, `$21k` debt) can pay themselves an uncapped wage to strip `100%` of firm cash away from minority shareholders and creditors, let the shell fail, wipe the `21k` bank loan, and keep every scrip.
- **Note on missing crooked paths:** Smuggling, fencing stolen salvage, claim-jumping, bribing port inspectors (`tomas-vermeer`), and proxy-vote buying are not modeled at all yet, so there is neither crooked gameplay nor enforcement/counterplay for them.

---

## One Change I Would Make First

**Wire the 6 named ships (starting with *Second Thought*) into real voyage accounting using the ship-economics structure already in `port.py`:**
1. On departure: consume and pay for `propellant` (and provisions) at live Ceres market price, require healthy crew (`sick_days == 0` or delay departure), and board hired `salvage-second-thought` staff onto `second-thought.crew`.
2. On arrival: pay `salvage-second-thought` market price for its salvaged `parts` (from `repair-yard` or open market), pay a real repair/upkeep bill in `parts` + yard labor, split voyage net profit between ship reserve, crew shares (paying Sanaa and crew *for flying*, not for sitting docked), and owner draws—and fix `salvage-second-thought`'s opening overhead/capital/debt to match its actual 2-person scale instead of a phantom 21-person firm.

Until a salvage voyage actually buys fuel, pays repairs, carries crew, and sells its haul for scrip, the independent ship-owner life is a silent timer loop where staying grounded beats going to space.
