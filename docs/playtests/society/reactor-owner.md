# Playtest: Power Company Owner / Senior Engineer (`ceres-power`)

- **Role:** Owner or senior engineer at the power company (`ceres-power`, *Ceres Solar & Fusion*). Can raise prices, delay repairs, or threaten to cut supply. Who pushes back?
- **Seeds:** `225` (primary, 28 weeks / 196 days + 420-day follow-up past Water Agreement expiry), `226` (secondary, 16 weeks / 112 days), `residents=5000`.
- **Method:** Completed both plays strictly through `Station.new(seed, 5000)` and `tools.watch` before reading any engine code, then ran counterfactual lever tests and audited the engine to verify faults and exploits.

---

## Story of the Life (Seed 225 — Neha Okafor)

On 14 August 2180, fifty-one-year-old Neha Okafor woke in Middle Rings Plaza with 985 scrip in pocket, 928 on deposit, a 420-scrip loan at Ceres Credit Union, and a 608 rating in Air & Life-Support Systems — the highest skill score in Ceres Solar & Fusion's 24-person sample. Despite her seniority, she held the same flat "staff" title and 74-scrip shift wage as nineteen-year-old new hires.

Her company was already bleeding reserves. Starting at 300 million scrip, Ceres Solar & Fusion shed 226 million over six months — dropping to 285 million in September, 214 million in October, 160 million in November, 125 million in December, and 73.9 million by 12 February 2181 — while daily station power draw climbed 34 percent from 980,000 to 1,310,605 units. Through all of it, electricity never moved off 5 scrip per unit.

Nothing happened at work. No reactor tripped, no maintenance crew argued over parts, no customer protested a bill, and no council member called. When an equipment fault hit the Ceres Air Plant on 12 November 2180, Ceres Solar & Fusion did not react. As the company raised its posted wage from 74 to 77 scrip between November and February, Neha's own pay stayed frozen at 74. Her trust with colleague Petra Kapoor and neighbor Sana Raza never shifted from +22.

Outside shifts, Neha paid 320 scrip on 30 October 2180 to attend evening classes in her own trade, earning an apprentice certificate on 21 December at skill 636, then paid another 320 scrip on 26 February 2181 to sit through the same course again for journeyman papers. Because her daily rent was only 7 scrip and she had no household dependents or retail spending, her savings swelled from 1,913 to 8,184 scrip in twenty-eight weeks — yet she still owed 301 scrip on her tiny bank loan, paying it off twenty scrip at a time.

*(314 words. Every event and number comes strictly from Seed 225, Days 0–196.)*

---

## Three Best Moments and Three Dullest Stretches

### Three Best Moments
1. **2180-11-12 (Seed 225, Week 13, Day 90):** An equipment fault struck the Ceres Air Plant (`condition` fell to `88%`) on the same day `ceres-power`'s monthly settlement sliced company cash from `222.1M` to `160.1M` and station power demand crossed `1.285M units/day`. It was the closest the world came to an infrastructure crisis linking power, air, and corporate solvency — even though nothing actually cascaded from it.
2. **2180-08-21 to 2180-08-28 (Seed 226, Week 1–2, Days 7–14):** The single week across both seeds where electricity actually priced as a live market (`5 → 6 scrip/unit` on `2180-08-21`), adding `+6.8M` to `ceres-power` cash in seven days before snapping back to `5` on `2180-08-28`.
3. **2181-08-14 (Seed 225, Extended Day 365):** The 2151 Water Agreement expired (`America` moved to market water prices) right as `ceres-power` slipped into three straight months of operating losses (`-0.2M`, `-2.3M`, `-2.8M`) and began trimming headcount (`5,976 → 5,629`). For once, macro history and plant balance sheets moved in the same window.

*(Honest note: none of these moments directly involved the character I played. The "best moments" were macro numbers shifting in a spreadsheet while my character slept and worked identical shifts.)*

### Three Dullest Stretches
1. **2180-08-14 to 2180-12-04 (Seed 226, Weeks 0–16, all 112 days):** Farhan Nair (`res-0434`, age 65, Outer Rings) recorded **zero** life choices, **zero** skill change (`600 → 600` due to the day-off collision bug), **zero** wage change (`74 → 74`), **zero** tie trust change (`+23`, `+31`), and `100%` health for 95 straight days. The entire 1.5M-person station produced only **10 events** in 112 days.
2. **2180-08-14 to 2180-10-29 (Seed 225, Weeks 0–10, Days 0–76):** Seventy-six consecutive days with zero personal choices for Neha Okafor, zero power price movement (`5` every day), zero tie movement, and only 6 station-wide events (ships and monthly proxy-vote tallies).
3. **2180-12-26 to 2181-02-25 (Seed 225, Weeks 19–27, Days 134–195):** Sixty-two consecutive days after Neha's apprentice certificate where her only state change was `+1` skill per week and `~250` scrip/week piling into deposits while `power` stayed locked at `5` and `ceres-power` quietly lost another `54M` in cash.

---

## Role Fit & Starting State

No individual resident owns, directs, or manages `ceres-power` (*Ceres Solar & Fusion*). None of the 29 authored residents works there; `ceres-power` is owned anonymously (`59%` founding families, `26%` America, `15%` Ceres Council), and all `6,005` staff share the flat title `"Ceres Solar & Fusion staff"`, the flat wage `74/d`, and the `life-support` skill (there is no power/reactor engineering skill).

| Field | Seed 225 — Neha Okafor (`res-0645`) | Seed 226 — Farhan Nair (`res-0434`) | Seed 226 Peer — Lakshmi Rahman (`res-2009`) |
|---|---|---|---|
| Age / Home | 51 / `middle-rings-plaza` | 65 / `outer-rings-terrace` | 38 / `outer-rings-terrace` |
| Employer / Title / Wage | `ceres-power` / staff / `74/d` | `ceres-power` / staff / `74/d` | `ceres-power` / staff / `74/d` |
| Money / Deposit / Debt | `985` / `928` / `420` (`ceres-credit`) | `1,327` / `2,886` / `0` (`ceres-credit`) | `1,280` / `2,810` / `0` (`ceres-credit`) |
| Health / Ambition | `91%` / `learn-trade` | `83%` / `steady-living` | `98%` / `buy-bot` |
| Skills / Certs | `life-support: 608` / `[]` | `life-support: 600` / `[]` | `life-support: 602` / `[]` |
| Ties | Sana Raza (`neighbor`, +22), Petra Kapoor (`colleague`, +22) | Sefu Chikondi (`neighbor`, +23), Folake Ahmed (`colleague`, +31) | Shruti Ndlovu (`neighbor`, +25), Wambui Silva (`colleague`, +39) |

**How they fall short of the role:**
1. Neither holds equity, board votes, or managerial authority at `ceres-power`.
2. Neither earns a senior differential (19-year-old `res-3913` Hanna Farooq earns the exact same `74/d`).
3. Neither can inspect `ceres-power`'s equipment health, repair backlog, debt, or the 180-day Occator power contract via the public API.
4. Neither can raise power tariffs, defer repairs, throttle output, negotiate with the Council, or launch a competing energy/reactor business (`life-support` is absent from `SKILL_TO_VENTURE`).

---

## Weekly Play Log & Decision Audit

Decision tags: `SUPPORTED` (world already models it), `MISSING` (should be possible), `IMPOSSIBLE` (and rightly so).

### Seed 225 — Neha Okafor (`res-0645`, 28 Weeks: `2180-08-14` to `2181-02-26`)

| Period | What Neha Knows / Presses On Her | What I Decide (Tag) | What the Sim Did & What Happened |
|---|---|---|---|
| **W1–W4** (`2180-08-14` → `09-11`) | Top skill (`608`) at `ceres-power`, `420` debt, `2,906` total cash by W4. `power=5`, `CP cash=300.4M`. | 1) Pay off the `420` debt immediately from `1,238` pocket cash (`MISSING` — only fires if `ambition=="pay-off-debt"`). 2) Request a senior engineer grade/pay tier (`MISSING`). 3) Audit reactor condition & parts buffer (`MISSING`). | Sim kept debt at `420`, swept surplus cash to deposit (`928 → 1,668`), ticked `life-support` `608 → 612`. Health climbed `91 → 100`. |
| **W5–W8** (`2180-09-18` → `10-09`) | Month-1 settlement cut `CP cash` `300.4M → 285.0M`, `staff 6,005 → 5,884`, posted wage `74 → 73`. Power demand jumped `+6%` (`984k → 1,045k`). | 1) Demand explanation from management for the 121-worker drop while load is rising (`MISSING`). 2) Propose a +1 scrip power tariff hike to rebuild reserves (`MISSING`). 3) Mentor junior colleague Petra Kapoor (`MISSING`). | Sim reduced debt `420 → 397`, ignored the `15.4M` cash drop, kept `power=5` and Petra's trust frozen at `+22`. Neha reached `3,890` total savings. |
| **W9–W10** (`2180-10-16` → `10-23`) | Month-2 settlement slashed `CP cash` `293.2M → 213.9M` (`-79.3M` in one week!), opening `18` seats. `Occator` also dropped `330.7M → 240.5M`. | 1) Freeze dividend payout until operating reserve is verified (`MISSING`). 2) Threaten to defer non-critical repairs unless Council/Occator renegotiates the 5-scrip power contract (`MISSING`). 3) Check who owns `ceres-power` and who is stripping cash (`MISSING`). | Sim filled 17 of 18 seats, kept `power=5`, emitted zero corporate events. Neha saved to `4,371` (`debt=375`). |
| **W11–W12** (`2180-10-30` → `11-06`) | Station power draw surged `+18.5%` in two weeks (`1,054k → 1,249k u/d`), cover dipped to `3.7d`. Still `power=5`. | 1) Raise peak industrial tariff during load surge (`MISSING`). 2) Do NOT pay `320` scrip for an introductory evening class at skill `619` (`SUPPORTED` only passively; player cannot decline). | On Day 77 (`2180-10-30`), sim enrolled Neha in 52-day evening *Air & Life-Support Systems* study (`-320 scrip`) for her own job (`SUPPORTED` mechanic, nonsensical for skill `619`). |
| **W13–W15** (`2180-11-13` → `11-27`) | `2180-11-12`: Air Plant fault (`condition 88%`). Same day, `CP cash` plunged `222.1M → 160.1M`, `CP wage` returned to `74`, `power` draw hit `1,300k u/d`. Proxied votes hit `2,505`. | 1) Offer emergency backup power / engineering support to Air Plant for political leverage (`MISSING`). 2) Warn management that `CP cash` has halved in 90 days (`MISSING`). 3) Buy a small founding-share proxy block (`IMPOSSIBLE` at `4,788` scrip — rightly needs major wealth/credit). | Sim emitted the Air Plant fault event and nothing else. `air_health` stayed `100.0`, `power` stayed `5`. Neha hit `5,289` savings (`debt=355`). |
| **W16–W18** (`2180-12-04` → `12-18`) | `CP cash` dropped again to `125.0M`; `CP posted wage` rose to `75` while Neha's wage stayed `74`. Demand peaked at `1,310,605 u/d`. | 1) Demand parity with new hires (`75/d`) or threaten to quit for `occator-refinery` (`MISSING` for negotiation; quitting is `SUPPORTED` only via random `0.8%` roll if another firm offers `>= +8/d`). 2) Move from Middle Rings to Outer Rings Terrace with `6,029` saved (`MISSING` — blocked because `ambition != "move-up-ring"`). | Sim kept Neha at `74/d` in Middle Rings Plaza. `CP` stayed silent. |
| **W19–W21** (`2180-12-25` → `2181-01-08`) | Day 129 (`2180-12-21`): Neha earned `apprentice` certificate (`skill 636`). Total savings `6,282 → 6,783`. | 1) Leverage `636` skill + certificate to open an independent reactor-maintenance shop (`MISSING` — `life-support` has no venture entry). 2) Request supervisory promotion (`SUPPORTED` only as `0.6%/wk` RNG roll, never triggered). | Nothing changed: wage stayed `74`, title stayed `"staff"`, `power=5`. |
| **W22–W25** (`2181-01-15` → `02-05`) | `CP cash` fell to `100.6M`; `CP wage` rose to `76`. Neha's health briefly dipped `100 → 97`. `food` rose `3 → 4`. Savings hit `7,785`. | 1) Organize a senior-engineer walkout / slowdown over frozen pay while `CP` hires newcomers at `76/d` (`MISSING`). 2) Pressure `ceres-power`'s family/Council owners to raise power price before reserves run dry (`MISSING`). | Sim kept Neha at `74/d`, `power=5`, `debt=318`. Zero workplace or civic events. |
| **W26–W28** (`2181-02-12` → `02-26`) | `CP cash` hit `73.9M` (`-75%` from opening); `CP wage` reached `77`. Proxied votes reached `5,025`. Neha hit `8,184` savings (`debt=301`). | 1) Refuse to pay another `320` scrip for a second evening class; pay off the `301` debt instead (`MISSING`). 2) Propose cutting Occator's industrial power feed to force a contract reset (`MISSING`). | On Day 196 (`2181-02-26`), sim spent `320` scrip enrolling Neha in the exact same evening study again (completed Day 245 for `journeyman`, skill `659`; on Day 378 she enrolled in neighbor Sana Raza's `bot-maintenance` trade). |

*(Extended check to Day 420 / `2181-10-08`: Water Agreement expired `2181-08-14`, `ceres-power` cash sank to `34.6M` and posted three monthly losses (`-0.2M`, `-2.3M`, `-2.8M`), staff fell to `5,629`, yet `power` stayed `5`, Neha's wage stayed `74`, her savings reached `15,012`, and she still owed `193` on her `420` loan.)*

### Seed 226 — Farhan Nair (`res-0434`, 16 Weeks: `2180-08-14` to `2180-12-04`)

| Period | What Farhan Knows / Presses On Him | What I Decide (Tag) | What the Sim Did & What Happened |
|---|---|---|---|
| **W1–W4** (`2180-08-14` → `09-11`) | Age 65, Outer Rings Terrace, `4,213` savings, `0` debt, `life-support: 600`. On `08-21`, `power` jumped `5 → 6` (`CP cash +6.8M` in one week!), then fell back to `5` on `08-28`, then ticked to `6` again on `09-11`. | 1) Lock in the `6`-scrip tariff while demand is firm (`MISSING`). 2) Check why peer Lakshmi Rahman (`res-2009`) bought a `900`-scrip helper bot on Day 6 and whether bots raise reactor output (`SUPPORTED` purchase, `MISSING` effect). 3) Plan retirement / buy shares with Outer Rings savings (`MISSING`). | Sim raised Farhan's health `83 → 100`, charged `186` for `long-life-drugs` on Day 30, gained **`0` skill** (`600 → 600`), logged **`0` choices**. |
| **W5–W8** (`2180-09-18` → `10-09`) | `CP cash` dropped `307.0M → 229.3M` at Month-1 close, `power` returned to `5` for good. Savings rose to `5,411`. | 1) Buy `ceres-power` or founding equity with `5,411` surplus (`MISSING` — no equity market for individuals). 2) Ask colleague Folake Ahmed (`skill 530`, `trust +31`) to back a wage/maintenance petition (`MISSING`). | Sim did nothing: `0` choices, `0` skill gain, `0` tie change, `5,411` total savings. |
| **W9–W12** (`2180-10-16` → `11-06`) | `CP cash` dropped `239.3M → 169.0M`; `CP wage` rose `74 → 75` with `21` openings. Farhan stayed at `74/d`. | 1) Demand `75/d` match (`MISSING`). 2) Delay repairs at `ceres-power` to test whether anyone notices (`MISSING`). | Sim filled openings at `75/d` while leaving Farhan at `74/d`. Still `0` choices and `life-support = 600`. |
| **W13–W16** (`2180-11-13` → `12-04`) | `CP cash` fell to `127.3M` (`136.4M` W16); `CP wage` rose to `76`. Farhan's wealth hit `6,441` (`+2,228` in 16 weeks). | 1) Retire on savings or run for Council seat as a 65-year-old Outer Rings veteran (`MISSING`). 2) Train Folake Ahmed as successor (`MISSING`). | Sim ended Week 16 with **0 choices total**, `skill = 600`, `wage = 74`, `health = 100`, ties unchanged (`+23`, `+31`). |

---

## Budget Check (Exact 30-Day Simulation Transfers, Days 1–30)

Captured by hooking `_transfer` and `_repay_loan_principal` over Days 1–30 (`2180-08-14` to `2180-09-13`):

| Line Item | Neha Okafor (`res-0645`, Seed 225, Middle Rings, age 51) | Farhan Nair (`res-0434`, Seed 226, Outer Rings, age 65) |
|---|---:|---:|
| **Income: `payroll`** (`26` shifts × `74`) | `+1,924` | `+1,924` |
| **Income: `deposit-interest`** | `+2` | `+4` |
| **Total Monthly Income** | **`+1,926`** | **`+1,928`** |
| **Spend: `income-tax`** (`15/shift` × `26`) | `-390` | `-390` |
| **Spend: `rent`** (`7/d` Middle, `18/d` Outer × `30`) | `-210` | `-540` |
| **Spend: `food`** (`2` meals/d at `4 → 3`) | `-194` | `-194` |
| **Spend: `long-life-drugs`** (`1` dose/mo, age 65+) | `0` | `-186` |
| **Spend: `water-buy`** (`3` every 3rd day × `10`) | `-30` | `-30` |
| **Spend: `power-bill`** (`2` or `3` every 3rd day × `10`) | `-20` | `-23` |
| **Spend: `loan-principal` + `loan-interest`** | `-23` / `-2` | `0` / `0` |
| **Total Monthly Spending** | **`-869`** | **`-1,363`** |
| **Net Monthly Surplus (Savings Rate)** | **`+1,057` (`54.9%`)** | **`+565` (`29.3%`)** |

**Do I believe these budgets? No.**
1. **Individuals skip half the economy:** `calibration_v2.json` prices rent as a *per-capita share* of a 2.5-person household (`7/d` Middle, `18/d` Outer), expecting working adults to pay `~17/d` in `hh-service` (retail, transit, comms, schools, commons) and `~16/d` in `household-support` for dependents. Cohorts pay those; individuals (`_run_residents_day`) pay **zero** for both. Result: Neha spends `11%` of gross income on Middle Rings rent and saves `55%` of her pay (`15,012` scrip in 14 months = `12.6×` station median), while 22-year-old Old Company Decks colleague Petra Kapoor saves `7,821` scrip in 6.5 months.
2. **Power costs almost nothing:** A resident spends `20–23 scrip/month` on power (`~1%` of gross wage). On a dark asteroid where power runs heat, lights, and spin, electricity is cheaper than a single third of a shift.
3. **Long-life drugs are bargain-basement:** `docs/economy.md` states the American long-life drug "costs crazy money," yet 65-year-old Farhan Nair pays `186 scrip/month` (`9.6%` of an ordinary wage, less than his food bill) and still banks `+565/month` in the richest ring on Ceres.

---

## Faults (Most Serious First)

### 1. Total 30-Day Power Blackout Barely Affects Air and Provokes Zero Pushback (Critical)
- **Seed / Date:** Seed `225`, Days `31–60` (`2180-09-14` to `2180-10-13`), plus `half_power_range=(30, 120)` (`2180-09-13` to `2180-12-12`).
- **Exact Numbers:** Blocking 100% of `power` production for 30 days dropped `power` stock to `0` by Day 34, yet after 26 consecutive days of **zero electricity on Ceres**, `air_health` fell only from `100.0%` to **`93.5%`**, `emergency_levy` stayed `0`, **zero** blackout/protest/Council events fired, and `median_savings` actually **rose** from `1,187` to `1,248` (residents saved their unpaid `power-bill`). Running `half_power_range=(30, 120)` cut daily output `1,289k → 809k u/d` with `stock = 0` for 90 days, kept `air_health = 100.0%`, and emitted **0** events.
- **Root Cause:** `methuselah/society/engine.py:2185–2190` computes scrubber service additively: `staff*0.45 + parts*0.35 + power*0.20`. With **zero power**, service is still `0.80`, so `air_health` decays by `(0.9 - 0.8)*2.5 = 0.25%/day` — taking ~52 days of total blackout to even hit `88%` (versus `docs/history.md`'s 10 hours on crowded decks). In half-power mode, industrial/air consumers run before households, so Air Plant gets 100% power while 600k+ residents sit in the dark with zero health, morale, or political penalty.
- **Reproduce:** Run `Simulation.new(225, 5000, half_power_range=(30, 120))` for 210 days, or wrap `sim._produce_good` to return `0` for `"power"` on Days 31–60; inspect `sim.air_health` and `sim.events`.

### 2. Unchecked Power-Price Gouging Has Zero Demand Elasticity and Zero Political Counterplay (Critical)
- **Seed / Date:** Seed `225`, Days `30–210` (`2180-09-13` to `2181-03-12`).
- **Exact Numbers:** Holding `power.price = 20` (`4×` opening) and `v2_power_contract_price = 20` for 6 months boosted `ceres-power` monthly profit from `+3M` to **`+351M–+370M/month`** (`>2.1B` total), drove `top_tenth_share` from `0.474` to `0.643`, doubled `water` price (`12 → 21`), and forced `hiring-hall` into insolvency on `2181-02-14` (`11,683` laid off). Yet daily power usage stayed **`1,277,459–1,309,347 u/d`** (identical to baseline `1,280,873–1,310,605`), and **zero** actors pushed back — Ceres Council grew richer (`869.6M` vs `713.5M` baseline) from 22% profit tax and 15% `ceres-power` dividends.
- **Root Cause:** No buyer reduces power consumption when price quadruples, no competing power firm can enter, no regulatory/Council tariff cap exists, and Council has no reaction when a vital utility gouges the station.
- **Reproduce:** On Seed `225`, advance 30 days, then set `goods["power"].price = 20`, `goods["power"].markup_bps = 30000`, `v2_power_contract_price = 20` daily through Day 210.

### 3. `e.cost_month` Is Zeroed Before Operating-Reserve Floor Is Computed, Stripping Plant Cash (High)
- **Seed / Date:** Seed `225` (Days `30–420`: `ceres-power` cash `300.0M → 73.9M` by `2181-02-12`, `34.6M` by `2181-10-08`; `occator-refinery` `450.0M → 128.0M` by `2181-02-12`); Seed `226` (Days `30–112`: `ceres-power` `300.0M → 136.4M`).
- **Exact Numbers:** On `2180-10-13` (Day 60, Seed 225), `ceres-power` reported `+2.5M` profit yet dropped `-72.2M` cash (`284.6M → 212.4M`).
- **Root Cause:** `methuselah/society/engine.py:2906` executes `e.revenue_month = e.cost_month = 0`, and 23 lines later `engine.py:2929` computes `op_reserve = max(e.staff * e.wage * reserve_days, (e.cost_month * 3) // 2)`. Because `e.cost_month` is already `0`, the intended 1.5-month operating-cost reserve collapses to `18` days of payroll (`~8M`), letting debt prepayments and dividends strip capital-intensive plants (`ceres-power`, `occator-refinery`) down to single-digit weeks of expenses.
- **Reproduce:** `Station.new(225, 5000)`, advance 182 days, check `ceres-power` cash (`300,000,000 → 73,926,921`).

### 4. Exactly 1/7th (`14.3%`) of Employed Residents Can Never Gain On-the-Job Skill (High)
- **Seed / Date:** Seed `226`, Days `0–112` (`2180-08-14` to `2180-12-04`).
- **Exact Numbers:** `649` of `4,528` employed individuals (`14.3%`) — including BOTH highest-skilled `ceres-power` engineers, Farhan Nair (`res-0434`, `idx=433`, `life-support: 600 → 600`) and Lakshmi Rahman (`res-2009`, `idx=2008`, `life-support: 602 → 602`) — gained `0` work skill in 16 weeks (compare Neha Okafor on Seed 225, `idx=644`, `idx%7=0`, who climbed `608 → 646`).
- **Root Cause:** `methuselah/society/engine.py:2548–2564` places the weekly skill check `if self.is_v2 and (idx % 7 == slot)` *inside* `if p.routine.days_mask & (1 << dow)`. Because `slot = self.day % 7` locks onto the same weekday as `dow` and generated workers have `days_mask = 0b111111` (day `6` off), every worker with `idx % 7 == 6` is always off work on their skill-gain tick.
- **Reproduce:** `s = Station.new(226, 5000); s.advance(112*1440); s.person("res-0434")["skills"]` → still `{'life-support': 600}`.

### 5. Delaying Repairs at `ceres-power` Has Zero Effect on Power Output (High)
- **Seed / Date:** Seed `225`, Days `30–120` (`2180-09-13` to `2180-12-12`).
- **Exact Numbers:** Pinning `ceres-power.equipment_health = 20%` for 90 days yielded `1,279,742 u/d` power output (baseline `1,289,739`), `air_health = 100.0%`, `price = 5`, and `0` events.
- **Root Cause:** `methuselah/society/engine.py:1881` computes `cap = int(pw_emp.staff * power_units_per_worker_day)` with no `equipment_health` multiplier and no failure probability (unlike `repair-yard` at line `1995`). Low health only adds a `1.35×` parts-upkeep bill automatically.
- **Reproduce:** On Seed `225`, advance 30 days, then set `sim.employers["ceres-power"].equipment_health = 20` daily through Day 120.

### 6. Individual Budgets Omit `hh-service` and `household-support`, Creating 55% Savings Rates (High)
- **Seed / Date:** Seed `225`, Days `0–30` and `0–420`; Seed `226`, Days `0–30`.
- **Exact Numbers:** Neha Okafor saves `+1,057/month` (`54.9%` of gross pay), reaching `8,184` by Day 196 and `15,012` by Day 420 (`12.6×` station median `1,194`). Farhan Nair saves `+565/month` (`29.3%`) in Outer Rings while buying long-life drugs.
- **Root Cause:** `_run_residents_day` (`engine.py:2474–2633`) charges `calibration_v2.json`'s 2.5-person-shared rent (`7/d` Middle, `18/d` Outer) but omits `hh-service` and `household-support` transfers that `_run_v2_cohorts_day` charges cohorts.
- **Reproduce:** `s = Station.new(225, 5000); s.advance(196*1440); p = s.person("res-0645")` → `money + deposit = 8,184` (from `1,913`).

### 7. Existing Employees' Wages Freeze Permanently When Employer Raises Pay (Medium)
- **Seed / Date:** Seed `225`, Weeks `18–28` (`2180-12-18` to `2181-02-26`, extended to `2181-10-08`); Seed `226`, Weeks `9–16`.
- **Exact Numbers:** `ceres-power` raised its posted wage `74 → 75 → 76 → 77 → 78` (Seed 225) and `74 → 75 → 76` (Seed 226), hiring newcomers at the higher rate while senior engineers Neha Okafor and Farhan Nair stayed frozen at `74/d` for the entire run.
- **Root Cause:** `engine.py:2549` pays static `p.wage`, which is never synced to `e.wage` (only changed by a `0.6%/week` promotion roll or switching jobs).
- **Reproduce:** `s = Station.new(225, 5000); s.advance(182*1440)` → `ceres-power.wage == 77`, `s.person("res-0645")["wage"] == 74`.

### 8. Council Patronage Ignores Proxy Votes Due to Mismatched Dictionary Key (Medium)
- **Seed / Date:** All seeds (`engine.py:4175` vs `shares.py:282`).
- **Exact Numbers:** `shares.vote_tally()` returns `"proxies": {...}`, but `_run_monthly_council_budget()` reads `.get("by_proxy", {})`, which is always `{}`. Every patronage candidate gets weight `1`.
- **Reproduce:** Inspect `methuselah/society/engine.py:4175` and `methuselah/society/shares.py:282`.

### 9. Helper Bot Purchase (`owns_bot`) Costs 900 Scrip and Produces Zero Benefit (Medium)
- **Seed / Date:** Seed `226`, Day `6` (`2180-08-20`) through Day `112` (`2180-12-04`).
- **Exact Numbers:** Lakshmi Rahman (`res-2009`) paid `900 scrip` for a helper bot (`owns_bot = True`). Over Weeks 1–16 her savings grew `+2,623` vs Farhan Nair's `+2,066`; the entire `+557` difference equals Farhan's `3 × 186 = 558` drug spend. `owns_bot` is never read anywhere in `methuselah/society/`.
- **Reproduce:** `s = Station.new(226, 5000); s.advance(112*1440)` and compare `res-2009` vs `res-0434` weekly savings deltas.

### 10. 4-Day Power Battery Buffer & Integer Price Floor Freeze Electricity at `5` for 420 Days (Medium)
- **Seed / Date:** Seed `225`, Days `0–420` (`2180-08-14` to `2181-10-08`).
- **Exact Numbers:** `power` opens with `3,920,000 units` (`4.0 days` of station load, contradicting `docs/economy-design.md`'s non-storable power spec) and stays locked at `5 scrip` for 420 straight days despite `+34%` demand growth (`980k → 1,311k`) and three straight loss months (`-2.8M/mo` by Day 420). Integer rounding around `unit_cost = 4`, `markup = 1.18` (`round(4.72) = 5`) creates a ~20% deadband.
- **Reproduce:** `Station.new(225, 5000)`, advance 420 days, check `goods["power"]["price"]` every week (always `5`).

### 11. Irrational Debt Drag & Repeated Introductory Study for Senior Staff (Low–Medium)
- **Seed / Date:** Seed `225`, Days `77`, `129`, `196`, `245`, `420`.
- **Exact Numbers:** With `15,012 scrip` in liquid assets on Day 420, Neha Okafor still owed `193` on her `420` loan (extra repayment only fires if `ambition == "pay-off-debt"`). Starting at age 51 with `life-support: 608` and `certs = []`, she paid `320` scrip twice for `apprentice` (`skill 636`) and `journeyman` (`skill 659`) certificates in her own trade.
- **Reproduce:** `s = Station.new(225, 5000); s.advance(196*1440); s.person("res-0645")["recent_choices"]`.

### 12. Lifeless Ties & Missing Corporate/Engineering Role Structure (Low–Medium)
- **Seed / Date:** Seed `225` (Days `0–420`) and Seed `226` (Days `0–112`).
- **Exact Numbers:** Zero trust changes across all ties for both protagonists (`+22/+22`, `+23/+31`), zero authored residents at `ceres-power`, zero job grades, and `life-support` excluded from `SKILL_TO_VENTURE`.

---

## MISSING Choices (Ranked by Impact on This Life)

1. **Set power tariffs & negotiate industrial contracts (Occator, Council, Vats):** The defining decision of a power-company owner or chief engineer — raising spot/industrial rates, trading contract stability for political backing, or offering discounts to allies. Without it, the role does not exist.
2. **Allocate maintenance budgets vs. defer repairs (with real outage risk):** Choosing to postpone parts replacement to preserve cash or pay dividends, knowing `equipment_health` degrades output and risks localized reactor trips or blackouts.
3. **Throttle or shed load by district / buyer (cutting supply as leverage):** Threatening or executing selective brownouts (Old Company Decks vs. Outer Rings, or Occator electrolysis vs. Air Plant) — and facing real consequences (Council emergency seizure, worker strikes, riots, rival generators, loss of proxy votes).
4. **Hold corporate office, board seats, and equity stakes as a named person:** Becoming chief engineer, operations director, or shareholder-director of `ceres-power`, seeing its real balance sheet/debt/equipment health, and contesting the `59% family / 26% USNA / 15% Council` ownership split.
5. **Buy, solicit, or trade founding-share proxies and corporate equity:** Deploying personal wealth or company cash into proxy advances (with a working `proxies` key at Council) to capture Council budget decisions and fend off regulation.
6. **Negotiate pay, mentor juniors, or organize a workplace slowdown/walkout:** A 51-year-old `608`-skill engineer should be able to demand a senior rate when newcomers are hired at `77/d`, train a colleague for real trust/skill gains, or lead a shift slowdown.
7. **Found an energy/life-support contracting firm or backup-power venture:** Adding `life-support` / `reactor-ops` to `SKILL_TO_VENTURE` so a senior engineer can leave `ceres-power` to sell backup batteries, scrubber maintenance, or independent solar arrays — creating real competitive pushback against the power monopoly.
8. **Manage personal finances coherently (pay off debt, upgrade ring, lend to ties):** Paying off a `301`-scrip loan out of `8,184` scrip savings, moving up a ring regardless of a single static `ambition` string, or lending to a colleague without waiting on random `14%` tie rolls.

---

## Exploits Found (Kash's Rule: Smartest Legal & Crooked Sessions)

### Smartest Legal Route (Player + AI)
1. **Individual Cash-Cow Farming (Exploit of Fault #6):** Take any `74/d` post at `ceres-power` or `occator-refinery`, live in `old-company-decks-1` (`3/d` rent) or `middle-rings-plaza` (`7/d`), never take dependents, and collect `+1,057 to +1,200 scrip/month` tax-paid surplus (no `hh-service`, no `household-support`). Within 10 months you hold `>12,000 scrip` (`10×` station median) with zero risk.
2. **Cross-Train into `SKILL_TO_VENTURE` & Launch an Uncontested Niche Firm:** Since `life-support` cannot found a firm, take one `260`-scrip evening course in `bot-maintenance` or `galley-craft` to cross `380`, then launch a venture (`5,400` startup capital) in a ring with `<2` competitors. Owners receive `100%` uncapped `owner-draw` distributions (Section 11 removed the `2,500/mo` cap).
3. **If Given Power-Company Control — Legal Regulatory-Free Rate Hike:** Raise `power` from `5` to `12–15 scrip/unit` and let Occator's 180-day contract roll up automatically (`engine.py:1913–1919`). Because demand elasticity is `0` and Council profits from your profit taxes (`22%`) and dividends (`15%`), you legally extract `~1.5B–2.1B scrip` in 6 months with **zero counterplay** — no competitor can enter, no buyer can conserve, and no Council rule caps utility markups.

### Smartest Crooked Route (Player + AI)
1. **Engineered Blackout Markup Ratchet (Zero Risk, Zero Deaths, Double Prices):**
   - **Step 1:** Cut `ceres-power` output to `0` for 30 days (or `50%` for 90 days via load-shedding).
   - **Step 2:** Watch nothing happen: `air_health` stays `93.5–100.0%`, zero deaths occur, zero events fire, and Council does not intervene.
   - **Step 3:** Meanwhile `_update_prices()` sees `stock == 0` and ratchets `power.markup_bps` up from `1800` to `2685–3450` (`+50% to +92%` markup) and `power.price` from `5` to `8–10`.
   - **Step 4:** Restore full output. Because `markup_bps` only decays slowly when `ratio > 1.15`, you harvest double electricity revenue on 100% inelastic demand while facing zero legal, physical, or political penalty.
2. **Dividend Strip → American Bailout Loop (Exploiting Fault #3 + `_restructure_vital_firm`):**
   - **Step 1:** Let the `e.cost_month = 0` bug (or aggressive dividends) strip `ceres-power` working capital down to `<10M` while carrying debt above `70%` of fixed capital.
   - **Step 2:** Hit `loss_days >= 20` to trigger `_restructure_vital_firm()` (`engine.py:4605–4646`).
   - **Step 3:** Because `ceres-power` is a vital monopoly, it **cannot die**: excess debt is written off against Ceres Credit Union's equity, America injects a free `restructure-recap` cash bailout, AND line `4626` **automatically bumps `power.markup_bps` up by `+300 bps` (floor `1800`)** — rewarding insolvency with free equity and higher pricing power.
3. **Zero-Maintenance Milking (Exploiting Fault #5):**
   - **Step 1:** If a player can decline repairs, slash `ceres-power` maintenance spending to `0` and let `equipment_health` rot to `10%`.
   - **Step 2:** Output remains `100%` (`engine.py:1881` ignores `equipment_health`), so you pocket 100% of avoided maintenance costs forever with zero outages and zero pushback.

---

## One Change I Would Make First

**Make power physically lethal when cut and politically contested when gouged — starting by fixing the life-support/power coupling and adding a Council + competitor pushback loop.**

Specifically, make `ishaan-air-plant` service **multiplicative** in power (`min(staff_ratio, parts_ratio, power_ratio)` or `power_ratio` as a hard multiplier, with per-ring CO₂ hitting Old Company Decks in hours, not 52 days) AND make `ceres-power` output scale with `equipment_health` (with escalating outage risk below 70%), while giving the Council, Occator, and workers real counterplay: emergency utility tariff caps, Council receivership/seizure on deliberate supply cuts or sustained air failure, power-conservation demand elasticity, and entry of backup/rival power operators when `power` markup stays high. Until cutting the lights actually kills the air and raising the price actually provokes an enemy, playing the power company has no game in it.
