# Playtest: Small Business Owner — Wanjiru Lindqvist (`wanjiru-counter`)

**Seeds:** `213` (primary: 28 weeks logged weekly, extended to 60 weeks / `2180-08-14` to `2181-10-08`, plus full 360-day transfer ledger), `214` (secondary: 20 weeks / `2180-08-14` to `2181-01-01`, plus failure check to day 230).
**Population:** `5,000` simulated individuals representing `1,500,000` residents (`data/society/calibration_v2.json` default).
**Role fit:** Exact match (`wanjiru-lindqvist`, owner of `wanjiru-counter`). She falls short of the prompt's texture in five ways: she pays **no** ingredients or suppliers, has **no** crew lending, her `creditor` tie (`ines-barrow`) has `0` debt and mirrors `kind: "creditor"` back at her, her regulars never visit her counter, and festival weeks (`games`) pay six giant firms and skip her entirely.

---

## Starting State (`2180-08-14`, identical on seeds 213 and 214)

- **Person:** Wanjiru Lindqvist (`wanjiru-lindqvist`), age `45`, home `middle-rings-plaza` (rent `7`/day), job title `Noodle counter owner`, wage `38`/shift, `money: 1,700`, `deposit: 0`, `debt: 0`, `credit_score: 100`, `health: 92`, `ambition: steady-living`, `drug_coverage: 1.0`.
- **Skills:** `galley-craft: 420`, `manifest-and-ledger: 420`, `brokerage-and-escrow: 420`.
- **Ties:** `ines-barrow` (`creditor`, trust `+15`, aboard `Patient Margin`, `debt: 0`), `tunde-bhatt` (`regular`, trust `+35`), `dov-amadi` (`regular`, trust `+40`), `amara-ndiaye` (`regular`, trust `+30`).
- **Business (`wanjiru-counter`):** `100%` owned by Wanjiru, `staff: 1`, `openings: 1`, `wage: 38`, `cash: 60,610`, `debt: 14,440` (`ceres-credit`), `fixed_capital: 57,000`, `overhead_per_day: 380` (`11,400`/month), `depreciation_per_day: 10`, `includes_meal: True`, `status: open`.
- **Station taxes & goods:** Income tax `20.9%`, corporate profit tax `22.0%`; `food: 4`, `power: 5`, `water: 14`; `median_savings: 1,160`; `employed: 871,660` (`58.1%`); `air_health: 100.0`.
- **Note on place mismatch:** `content/places/wanjiru-counter.json` puts the counter in `"district": "docks"` (`open_hours 05:30–21:30`, `"Noodles are 6 scrip."`), while `engine.py` treats it as `"inner"` ring.

---

## The Story of the Life (Seed 213, `2180-08-14` to `2181-10-08`)

On August 14, 2180, Wanjiru Lindqvist owned a dockside noodle counter with 60,610 scrip in the till, 14,440 in debt at Ceres Credit Union, and 1,700 in her pocket. Five days later she hired Sora Seko, a bot mechanic, to share the shifts at 38 scrip a day.

For nearly nine months her counter never bought flour, water, or power, and none of her regulars—Tunde Bhatt, Dov Amadi, or Amara Ndiaye—ever stopped by. Ines Barrow left aboard Patient Margin on August 17 and owed her nothing on the books. Each month, a tiny slice of company-deck refinery households spent 320 scrip at the counter, and Petra Solis dropped 320 scrip once a week. Most of what kept the register ringing was apprenticeship fees: strangers paid 190 scrip apiece to study galley craft, totalling 45,600 scrip before the doors shut. Every day, the Port Authority charged 380 scrip in overhead—six times payroll—while the counter's posted wage slipped from 38 to 30 even as Wanjiru and Sora still drew 38.

Harvest suppers, memory vigils, and winter bazaars came and went in September, January, April, July, August, and October. None of the houses sponsoring them sent a scrip to her counter. On day 232 Wanjiru fell ill for three days and paid 75 scrip at the Spinning Ward Clinic. By April 30, 2181, the counter hit zero cash. Eight days later, on May 8 (day 267), it closed after insolvency, wiping out 11,530 scrip owed to Ceres Credit Union.

That same day, with zero minutes unemployed, Dockside Repair Yard hired both Wanjiru and Sora at 71 scrip a shift. Wanjiru's personal savings doubled their climb, her credit score stayed 100, and by late September she had reached skill 200 in Hull & Seal Fitting under Leila Diallo. Meanwhile, her shuttered counter stayed on the books as a galley-craft school: twenty-nine more apprentices paid 190 scrip each to the closed counter, leaving 8,550 scrip sitting inside a dead business by October 8.

*(328 words)*

---

## Playtest Log: Decisions vs. Simulation

### Seed 213 — Day 1 Hourly Routine (`2180-08-14`)

Wanjiru wakes at `06:00` in Middle Rings Plaza and immediately ping-pongs back and forth to Docks Concourse (`06:00` out, `07:00` back), then heads to `wanjiru-counter` at `08:00`, works `09:00–15:00` completely alone (`people: 1`), leaves at `16:00`, and ping-pongs between Middle Rings Plaza and Docks Concourse three more times (`16:00–21:00`) before sleeping at `22:00`. She never visits Berth 14, sees a regular, or serves a visible customer.

### Seed 213 — Weekly Log (`2180-08-14` to `2181-02-26`, extended to `2181-10-08`)

Every week I asked: *What does Wanjiru know? What does she want? What presses on her? What would I decide?*

| Period | Business Cash (`Ctr$`) / Personal (`W$+Dep`) | Station Context | What presses & what I decide | Verdict | What the simulation actually did |
|---|---|---|---|---|---|
| Wk 0–1 (`2180-08-14`..`21`) | `60,610 → 60,344` / `1,700 → 1,795` | `food 4→3`, `water 14→13`; `Patient Margin`, `Second Thought`, `Iron Lantern` leave | Knows the till is finite and `openings: 1`. Wants a steady galley helper who knows cooking. **Decide:** Screen applicant for `galley-craft`, set bowl price at 6 scrip, order noodles/broth from `ceres-vats`. | Hiring: `SUPPORTED`; screening/pricing/suppliers: `MISSING` | Hired `res-0098` (Sora Seko, `bot-maintenance`, no `galley-craft`). Bought zero ingredients. Charged 6 scrip only in prose. |
| Wk 2–4 (`2180-08-28`..`09-11`) | `59,888 → 58,026` / `1,898 → 2,099` | `water 12`; `0` events in all 3 weeks | Till drains ~`770`/wk. **Decide:** Open the ledger and spot why overhead is `11,400`/mo; renegotiate lease with Port Authority or cut hours. | `MISSING` | Did nothing. Continued paying `380`/day overhead (`11,400`/mo) on a 2-person counter. |
| Wk 5 (`2180-09-18`) | `56,757` / `2,203` | `Qureshi Line sponsored harvest supper (829,800 scrip, 1844 temp jobs)` on `2180-09-13` | Festival week. **Decide:** Push extra bowls near the supper crowd, extend hours past `16:00`, hire a temp hand. | `MISSING` | Harvest supper paid `commons-guild`, `hiring-hall`, `ceres-vats`, `ring-transit`, `clinic-spinning-ward`, `retail-guild`. Wanjiru got `0` scrip and lost `1,269` cash that week. |
| Wk 6–8 (`2180-09-25`..`10-09`) | `55,101 → 53,309` / `2,301 → 2,507` | `0` events in all 3 weeks; `e.wage` drops `38→37` | Till down `7,301` in 8 weeks. **Decide:** Talk to Sora about trimming shifts or wage; check why `e.wage` fell while checks still clear at `38`. | `MISSING` (wage cut UI/rule exists at firm level, but never reduces `p.wage`) | Employer wage fell to `37`; both Wanjiru and Sora kept receiving `38`. Zero tie formed with Sora. |
| Wk 9–12 (`2180-10-16`..`11-06`) | `51,865 → 47,277` / `2,607 → 2,911` | `Second Thought` back with 29 parts; `votes` shifted `829→2,488`; `e.wage 36` | `tunde-bhatt` pays a 600-scrip berth deposit (day 90). **Decide:** Check in on Tunde's tab/berth plans, ask `ines-barrow` about her unpaid crew tab when `Patient Margin` docks (`2180-10-23`). | `MISSING` | Zero interaction with `tunde-bhatt` or `ines-barrow`. Trust stayed frozen (`+35` / `+15`). `Ctr$` fell `1,444–1,846`/wk. |
| Wk 13–17 (`2180-11-13`..`12-11`) | `45,466 → 40,932` / `3,017 → 3,424` | `defaults 0→36`; `dov-amadi` switches to `repair-yard` (`73/shift`, day 103); `tunde-bhatt` to `ceres-power` (`76/shift`, day 125); `amara-ndiaye` sick (day 115) | Two regulars just doubled their income; one is sick. **Decide:** Offer Amara a hot meal/credit line; ask Dov/Tunde for dock word-of-mouth or raise prices to 8 scrip. | `MISSING` (lending to crews is lore-only) | Regulars' trust never moved. `Ctr$` dropped `4,534` more. `e.wage` fell to `35`. |
| Wk 18–21 (`2180-12-18`..`2181-01-08`) | `39,322 → 33,214` / `3,526 → 3,830` | `defaults 36→90`; `e.wage 34→33` | Under 5 months of runway left. **Decide:** Lay off Sora to cut payroll, downsize lease, or take a rescue line from `ceres-credit`. | Layoff: `IMPOSSIBLE` (`min_staff: 2`); lease downsize: `MISSING`; loan: `MISSING` for player | Cannot lay off below `min_staff = 2`. Overhead stayed `380`/day. Drain accelerated to ~`2,000`/wk as `training-fee` students tapered off. |
| Wk 22–25 (`2181-01-15`..`02-05`) | `30,850 → 24,742` / `3,937 → 4,247` | Two `memory vigil` events (`975,600` + `824,400` scrip) on `2181-01-11`; `defaults 90→135` | Festival week #2 while dying. **Decide:** Pitch a stall booth at the vigil, or pay off `ceres-credit` debt before losing everything. | Booth: `MISSING`; voluntary closure/sale: `MISSING` | Got `0` from either vigil. `Ctr$` fell `2,364` that week. |
| Wk 26–28 (`2181-02-12`..`26`) | `22,374 → 18,684` / `4,355 → 4,540` | `food 3→4`; `defaults 135→179`; `e.wage 32` | Two months left before zero. **Decide:** Close cleanly, sell fixtures/lease (`fixed_capital: 54k+`), take a job at `repair-yard` (`71/shift`) myself. | Voluntary exit/asset sale: `MISSING`; voluntary quit of owned firm: `IMPOSSIBLE` (`p.id in owned_open`) | Simulation rode the counter straight down. Zero `recent_choices` recorded for Wanjiru across all 28 weeks. |
| Wk 29–39 (`2181-03-05`..`05-14`) | `16k → 0` / `4.6k → 5,140` | `food 4→5`; day 232 Wanjiru ill (3d, `75` scrip); `Rao Estate` vigil (`1,071,449` scrip) | Hit `strained` (`0` cash) on `2181-04-30` (Wk 37). **Decide:** Liquidate or borrow bridge money to survive. | `MISSING` | On `2181-05-08` (day 267), `Wanjiru's Counter closed after insolvency` (`11,530` debt written off). Both Wanjiru and Sora hired same day at `repair-yard` (`71/shift`). |
| Wk 40–60 (`2181-05-21`..`10-08`) | `380 → 8,550` (`failed`!) / `5,353 → 9,408` | `emeka-bots` fails Wk 46 (`20,375` written off); `2151 Water Agreement` expires Wk 53; 4 ventures open/mo from Wk 48 (`10,800` startup each) | Now a Repair Yard employee. **Decide:** Reinvest `9,408` personal cash, reclaim the `8,550` trapped in her dead counter, or switch careers. | Reclaiming dead firm cash: `MISSING`; career change: `SUPPORTED` (happened automatically) | Personal wealth grew `+$865`/mo (`+130%` faster than owning). Reached `hull-and-seals: 216` (day 406). Dead counter accumulated `8,550` in post-failure `training-fee` cash. |

### Seed 214 — Secondary Run (`2180-08-14` to `2181-01-01`, plus failure check)

Seed 214 played out almost identically, only faster:
- **Wk 1 (`2180-08-21`):** Hired `res-0102` (Elena Chatterjee). Cash already `59,394` (`-1,216`).
- **Wk 5 (`2180-09-18`):** `Watanabe Table sponsored winter bazaar (709,200 scrip, 1576 temp jobs)` in **September**. Wanjiru got `0`; cash `53,527`.
- **Wk 9 (`2180-10-16`):** `Sharma Estate sponsored corridor procession (828,449 scrip, 1841 temp jobs)`. Wanjiru got `0`; cash `47,495`.
- **Wk 20 (`2181-01-01`):** Cash `25,750` (already `9,880` lower than seed 213's `35,630` at Wk 20 because fewer `training-fee` students rolled her way). Personal money `1,006 + 2,721 deposit` — **identical to the scrip** to seed 213 (`1,006 + 2,726`). `defaults` hit `36` (Wk 13) and `90` (Wk 18) on the **exact same weeks**.
- **Day 230 (`2181-04-01`):** `wanjiru-counter` hit `status: failed`, `cash: 0`. Wanjiru moved the same day to `repair-yard` at `72/shift`.

---

## Three Best Moments

1. **Same-day rescue into Dockside Repair Yard (`2181-05-08`, seed 213 / `2181-04-01`, seed 214):** The insolvency handoff actually moved Wanjiru and Sora into real open seats at `repair-yard` (`71/shift` / `72/shift`) and started Wanjiru training in `hull-and-seals` under a named coworker (`Leila Diallo`, hitting `200` on day 406). It makes no sense as *small-business trauma*, because she was instantly twice as rich, but as a living-station life pivot it works.
2. **Emergent rival-house festivals (`2180-09-13` `Qureshi Line harvest supper`, `2181-01-11` `Richter Kin` & `Nair Line` vigils, `2181-08-13` three festivals in one week, seed 213):** Seeing named houses actually deploy `0.7M–1.65M` scrip to calm unrest and out-spend rivals across six employers feels like Ceres. (It would feel twice as real if small stalls could participate.)
3. **Regulars living their own lives (`2180-11-12`–`2180-12-17`, seed 213):** While Wanjiru stood still, `tunde-bhatt` put down his `600`-scrip berth deposit and jumped to `ceres-power` (`76/shift`), `dov-amadi` jumped to `repair-yard` (`73/shift`), and `amara-ndiaye` fell ill for 4 days. The world moved without waiting for the protagonist.

## Three Dullest Stretches

1. **`2180-08-21` to `2180-09-11` (Weeks 2–4, both seeds):** Literally **0 station events** for 21 straight days on a 1.5-million-person station, while Wanjiru's Counter bled cash and Wanjiru recorded zero choices.
2. **`2180-09-18` to `2180-10-09` (Weeks 6–8, both seeds):** Another **21 straight days with 0 events**, identical personal savings trajectories (`1,063→1,032`), no customer, no supplier, no regular interaction.
3. **`2180-11-13` to `2181-02-26` (Weeks 13–28, seed 213):** Sixteen weeks of mechanical `-1,500` to `-2,600`/wk cash hemorrhage (`45,466 → 18,684`) with **zero** `recent_choices` for Wanjiru, `0.20` station events/day, and the only decision ("cut wage") doing nothing to actual payroll.

---

## Budget Check (Real Monthly Numbers, Seed 213)

### Wanjiru's Counter (`wanjiru-counter`, Months 0–11, exact scrip)

| Mo | IN: `training-fee` | IN: `luxury-local` | IN: `local-stall` | Total IN | OUT: `overhead` | OUT: `payroll` | OUT: `loan-interest` | Total OUT | Net |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| M0 | 9,690 | 0 | 0 | 9,690 | 11,020 | 1,710 | 0 | 12,730 | **-3,040** |
| M1 | 7,790 | 1,600 | 0 | 9,390 | 11,400 | 1,976 | 102 | 13,478 | **-4,088** |
| M2 | 4,750 | 1,600 | 0 | 6,350 | 11,400 | 1,976 | 99 | 13,475 | **-7,125** |
| M3 | 7,220 | 1,920 | 0 | 9,140 | 11,400 | 1,900 | 96 | 13,396 | **-4,256** |
| M4 | 3,610 | 1,600 | 0 | 5,210 | 11,400 | 1,976 | 96 | 13,472 | **-8,262** |
| M5 | 2,850 | 1,600 | 0 | 4,450 | 11,400 | 1,976 | 100 | 13,476 | **-9,026** |
| M6 | 3,800 | 1,163 | 0 | 4,963 | 11,400 | 1,900 | 102 | 13,402 | **-8,439** |
| M7 | 3,420 | 1,525 | 0 | 4,945 | 11,400 | 1,862 | 102 | 13,364 | **-8,419** |
| M8 | 2,470 | 651 | 0 | 3,121 | 6,930 | 1,131 | 105 | 8,166 | **-5,045** |
| M9* | 1,330 | 0 | 0 | 1,330 | 0 | 0 | 0 | 0 | **+1,330** |
| M10* | 1,900 | 0 | 0 | 1,900 | 0 | 0 | 0 | 0 | **+1,900** |
| M11* | 2,280 | 0 | 0 | 2,280 | 0 | 0 | 0 | 0 | **+2,280** |

*\*Post-failure (`status == "failed"` on day 267). Debt also paid down from `14,440` to `11,530` before write-off (principal repayments destroy deposits separately from `loan-interest`).*

### Wanjiru Lindqvist (Personal, Months 0–11, exact scrip)

| Mo | Role | IN: `payroll` | IN: `deposit-int` | OUT: `income-tax` | OUT: `food` | OUT: `rent` | OUT: `power+water` | OUT: `clinic` | Total OUT | Net |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| M0 | Owner | 950 | 0 | 175 | 107 | 203 | 45 | 0 | 530 | **+420** |
| M1 | Owner | 988 | 1 | 182 | 102 | 210 | 50 | 0 | 544 | **+445** |
| M2 | Owner | 988 | 2 | 182 | 102 | 210 | 50 | 0 | 544 | **+446** |
| M3 | Owner | 950 | 3 | 175 | 105 | 210 | 50 | 0 | 540 | **+413** |
| M4 | Owner | 988 | 4 | 182 | 102 | 210 | 50 | 0 | 544 | **+448** |
| M5 | Owner | 988 | 4 | 182 | 96 | 210 | 50 | 0 | 538 | **+454** |
| M6 | Owner | 950 | 5 | 175 | 136 | 210 | 50 | 0 | 571 | **+384** |
| M7 | Owner | 874 | 6 | 161 | 176 | 210 | 50 | 75 | 672 | **+208** |
| M8 | Owner | 727 | 6 | 135 | 215 | 210 | 50 | 0 | 610 | **+123** |
| M9 | Yard | 1,846 | 6 | 364 | 300 | 210 | 50 | 0 | 924 | **+928** |
| M10 | Yard | 1,775 | 7 | 350 | 300 | 210 | 50 | 0 | 910 | **+872** |
| M11 | Yard | 1,704 | 9 | 336 | 346 | 210 | 50 | 50 | 992 | **+721** |

**Do I believe these budgets? No.**
1. A 2-person dockside noodle counter has **11,400/mo overhead** (`5.8×` its payroll and `13.6×` a new Broth Stall's `840/mo`), **`0` ingredient cost**, **`0` ordinary customer sales**, and earns **79.7%** of its pre-failure money from tuition (`45,600 / 57,259`).
2. Wanjiru pays **210/mo** rent in Middle Rings Plaza (`7/day`, vs `18–29/day` in `docs/economy-design.md` and `world-bible.md`) and **0** for one of her two daily meals (`includes_meal=True` pulls from station food stock without paying `ceres-vats`).
3. She earns **`+420–454/mo` net** while owning a crashing counter and **`+721–928/mo` net** the instant it goes bankrupt. Her personal `income-tax` is `20.9%` on gross pay (vs `9%` described in `docs/economy-design.md` §7.4).

---

## Faults (Most Serious First)

### 1. Monthly cohort dump + daily sales cap starves small food shops (`local-stall = 0` scrip)
- **Seed/Date:** Seed `213`, `day 30, 60, 90` (`2180-09-13` onward); same mechanism on Seed `214`.
- **Exact numbers:** Over 390 days, `local-stall` spent `21,116,148` and `luxury-local` spent `25,099,491`. Of that `46.2M`, `wanjiru-counter` received **`0`** from `local-stall` and **`11,659`** from `luxury-local` (`0.025%`), while `retail-guild` took the remaining **`46,203,980`**. On `day 30`, five tiny `company-decks|refinery` slivers paid `32+33+66+131+58 = 320` scrip; the sixth transfer (`37` scrip) overflowed to `retail-guild`. The rest of the month's `1,280` scrip came solely from `petra-solis` hitting `320` every 7 days (`days 35, 42, 49, 56...`).
- **Why (code checked post-play):** `_run_monthly_cohort_life` (`methuselah/society/engine.py:3608,3622`) fires the whole month's cohort food-stall demand on **one day**, while `_route_local_spending` (`engine.py:4222,4252`) applies a **1-day** cap (`staff * 160 = 320`).
- **Reproduce:** Hook `_transfer` on `Station.new(213, 5000)`, advance `95 * 1440`, filter `reason in ("local-stall", "luxury-local")`.

### 2. Legacy small firms pay 10×–19× phantom overhead and debt (guaranteed bankruptcy)
- **Seed/Date:** Both seeds `213` and `214`, `2180-08-14`.
- **Exact numbers:**
  - `wanjiru-counter`: `target_staff=2, min_staff=2`, yet `overhead_per_day=380` (`11,400/mo`) and `debt=14,440` (`19 * 20` and `19 * 38 * 20`). Fails day 267 (seed 213) / day 230 (seed 214). A player-opened `Broth Stall` (`venture-11`) has `overhead_per_day=28` (`840/mo`).
  - `emeka-bots`: `target_staff=2`, `oh/d=540` (`16,200/mo`), `debt=27,000` (from `27`). Fails day 317 (`20,375` written off).
  - `amara-couriers`: `target_staff=2`, `oh/d=360` (`10,800/mo`), `debt=16,000` (from `20`). Survives only via hardcoded `1,800/day` `service-fee`.
  - `salvage-second-thought`: `target_staff=2`, `oh/d=525` (`15,750/mo`), `debt=21,000` (from `21`). Survives only via hardcoded `2,500/day` `service-fee`.
  - `claims-exchange`: `target_staff=3`, `oh/d=380`; `civic-registry`: `target_staff=6`, `oh/d=405`.
- **Why:** `emp_defs` (`engine.py:552-565`) still passes legacy `v1` target headcounts (`19, 27, 20, 21`) to compute `fk`, `oh`, `cash`, and `debt` (`engine.py:600-605`), while `calibration_v2.json` overrides `target_staff` down to `2–6`.
- **Reproduce:** Check `s._sim.employers[eid].overhead_per_day` vs `target_staff` at `Station.new(213, 5000)`.

### 3. Closed (`status == "failed"`), zero-staff firms keep collecting `training-fee` tuition
- **Seed/Date:** Seed `213`, days `267–390` (`2181-05-08` to `2181-09-08`).
- **Exact numbers:** After closing on day 267 with `staff=0`, `wanjiru-counter` collected **`5,510` scrip** in `M9–M11` (`29 × 190`) and hit **`7,980` scrip** on day 390 / **`8,550`** by week 60 (`2181-10-08`). `emeka-bots` closed day 317 and collected **`4,420` scrip** (`17 × 260`) by day 360 and **`8,320`** by week 60.
- **Why:** `engine.py:2663-2664` sends `sdef.apprentice_fee` to `SKILL_EMPLOYER.get(sid)` with no check that `self.employers[me].status != "failed"` or `staff > 0`.
- **Reproduce:** Run `Station.new(213, 5000)` for `420 * 1440` and inspect `employers["wanjiru-counter"]` (`status="failed"`, `cash=8550`) and `employers["emeka-bots"]` (`status="failed"`, `cash=8320`).

### 4. Personal wage never updates downward when employer cuts wages
- **Seed/Date:** Seed `213`, weeks 5–38 (`2180-09-18` to `2181-05-07`); Seed `214`, weeks 5–20.
- **Exact numbers:** `wanjiru-counter.wage` dropped step-by-step `38 → 37 → 36 → 35 → 34 → 33 → 32 → 31 → 30`, while both `wanjiru-lindqvist.wage` and `res-0098.wage` remained **`38`** and `engine.py:2542` continued paying `p.wage` (`38/shift`).
- **Reproduce:** Compare `s.person("wanjiru-lindqvist")["wage"]` and `[e for e in s.snapshot()["employers"] if e["id"]=="wanjiru-counter"][0]["wage"]` after 12 weeks on seed 213.

### 5. Festival weeks (`games`) never pay small businesses and use seasonal Earth names in the wrong months
- **Seed/Date:** Seed `213`, `2181-08-13` (two `winter bazaar` events + one `harvest supper` in August), `2181-10-08` (`winter bazaar`); Seed `214`, `2180-09-13` (`winter bazaar`).
- **Exact numbers:** Seven festivals on seed 213 spent `~7.6M` scrip; `engine.py:3900-3907` splits 100% across six giant firms (`commons-guild`, `hiring-hall`, `ceres-vats`, `ring-transit`, `clinic-spinning-ward`, `retail-guild`). `wanjiru-counter` received **`0`**.
- **Reproduce:** Run seed 213 for 60 weeks and inspect `kind == "games"` events.

### 6. Opening Water Agreement & district/tax mismatches vs docs
- **Seed/Date:** Both seeds `213` and `214`, `2180-08-14`.
- **Exact numbers:**
  - `docs/economy-design.md` states `100M t/yr` Water Agreement at `18 scrip/t`; `calibration_v2.json` line 14 and the opening event state **`12M t/yr`** at **`12 scrip/t`** — yet `engine.py:1546` renewal text still hardcodes **`18 scrip/t`**.
  - `content/places/wanjiru-counter.json` puts `wanjiru-counter` in `"docks"`; `engine.py:257` maps it to `"inner"`.
  - Both `wanjiru-lindqvist` and `ines-barrow` carry mutual `kind: "creditor", trust: 15` ties with `debt: 0` (ambiguous who owes whom).
  - `includes_meal=True` consumes 1 unit of station `food` stock without charging `wanjiru-counter` (`engine.py:2559-2560`).
  - `wanjiru-lindqvist` ping-pongs `middle-rings-plaza ↔ docks-concourse` four times on Day 1 without stopping at her own counter outside `09:00–15:00`.

### 7. Seeds 213 and 214 feel nearly deterministic at personal and macro level
- **Seed/Date:** Seeds `213` vs `214`, weeks 0–20.
- **Exact numbers:** Wanjiru's personal cash at week 20 is **`1,006 + 2,726`** (seed 213) vs **`1,006 + 2,721`** (seed 214). Station `defaults` jump `0 → 36 → 90` on the **exact same weeks** (13 and 18). Both open with `0` new ventures for 11 months, then spawn **exactly 4 ventures/month** (`10,800` startup each) starting week 48 (seed 213).

---

## `MISSING` Choices, Ranked by Impact

1. **Real daily customer footfall & dish pricing** — Lets a counter owner set bowl price, hours, and specials, actually earn revenue from nearby dock traffic and festival crowds, and see regulars eat there.
2. **Suppliers & ingredient purchasing** — Buy noodles/broth/power/spices from `ceres-vats` or Mars freight instead of paying zero for food and getting hit by phantom `380`/day overhead.
3. **Working lease / overhead & voluntary exit** — Renegotiate berth/counter rent, downsize space, sell fixtures (`fixed_capital`), or close cleanly instead of being forced to bleed out for 8–9 months.
4. **Staff management & hiring by skill** — Reject a bot mechanic for a noodle counter, cut shifts/pay when cash falls (actually synced to `p.wage`), and build coworker ties.
5. **Named-person crew lending (Wanjiru's actual lore)** — Lend scrip to `tunde-bhatt`, `ines-barrow`, or `dov-amadi` at agreed interest/terms, collect on ship return, or forgive for standing/favors.
6. **Festival booth participation** — Bid for a stall slot when a house sponsors a `games` event, instead of 100% of spending going to the same six monopolies.

---

## Exploits Found

### Smartest Legal Route (No Cheating)
1. **Abandon small ownership immediately (or coast on the free daily meal until bankruptcy):** Owning `wanjiru-counter` earns `+376`/mo personally while destroying the firm. Getting hired at `repair-yard` (`71–72`/shift) or `ceres-power` (`74–76`/shift) immediately more than doubles net personal savings (`+840–930`/mo).
2. **Tiny-stake monopoly rentier:** Compare Wanjiru (`100%` of `wanjiru-counter`, started `1,700`, ended `9,408` in 14 months) with `petra-solis` (**`1%`** of `repair-yard`, started `1,180`, ended **`4,313,923`** in 13 months — `~332k`/mo) and `chidi-okonkwo` (**`1%`** of `hiring-hall`, started `2,150`, ended **`215,349`** in 13 months). Under current rules, holding `1%` of a station utility beats owning a small shop by **458×**.

### Crooked Route (Zero Counterplay)
1. **Corporate drain-and-default:** Pay yourself full `p.wage` (never drops with `e.wage`), draw any positive profit out via uncapped `owner-draw` (`engine.py:2947`), let `wanjiru-counter` / `emeka-bots` run dry, and default. `ceres-credit` absorbs `11,530` / `20,375` scrip (`_write_off_loan`), while your personal deposit is untouched, `credit_score` stays **`100`**, and `repair-yard` hires you the **same day**.
2. **Ghost apprenticeship mill (`training-fee`):** Register as a skill's `SKILL_EMPLOYER` (e.g., `wanjiru-counter` or `emeka-bots`) and collect `190` / `260` scrip per enrolled resident **forever** with zero staff, zero classes, and even `status == "failed"` (`5,510`–`8,550` post-failure scrip on seed 213). No counterplay exists because the payer never checks if the school is open.
3. **Unbilled food extraction:** `includes_meal=True` consumes station `food` inventory (`_consume_good("food", 1)`) without paying `ceres-vats` or costing the employer a scrip.

---

## One Change I Would Make First

Fix **`emp_defs` overhead/debt scaling + `_route_local_spending`'s monthly-dump vs. 1-day cap** together: compute small firms' `overhead_per_day`, `fixed_capital`, and starting `debt` from their **actual v2 `target_staff`** (not dead `19–27` numbers), and either spread cohort `local-stall`/`luxury-local` spending daily (or compare against a **monthly** capacity cap `staff * cap_per_day * 30`). Until a real noodle counter pays realistic rent and can actually sell noodles to ordinary Ceres workers across the month, playing a small business owner is watching a hardcoded leak drain a fake school until the monopoly Repair Yard rescues you.
