# Playtest: Newcomer at the Docks (Seeds 211 & 212)

**Role:** A newcomer aged about 20 with no family on Ceres, 60,000 in debt, looking for a first job at the docks. Compare with Tunde Bhatt.  
**Seeds:** `211` (27 weeks / 189 days, `2180-08-14` to `2181-02-19`, plus 365-day verification) and `212` (15 weeks / 105 days, `2180-08-14` to `2180-11-27`).  
**Engine note:** First play on both seeds was completed strictly through the public `Station` API (`Station.new(seed, 5000)`) before reading any engine code. Engine source was inspected afterward to verify root causes, budget lines, and exploits.

---

## 1. The Story of the Life (Seed 211 — Deepa Phiri)

Deepa Phiri woke in a bunk on Old Company Decks 3 on `2180-08-14`, nineteen years old, jobless, with no family on Ceres, one neighbor down the corridor (Mateo Desta), 318 scrip in her pocket, 384 in Ceres Credit Union, and a 420-scrip debt.

Every major dock employer was closed to hires for a month. She spent twenty-eight days walking between her bunk and the Docks Concourse while meals, bunk rent, power, and water bled her wallet from 318 to 7 scrip. On `2180-09-12` her wallet hit zero. Although 384 scrip sat in her Ceres Credit Union account, rent and debt refused to touch it. The next day she missed a 2-scrip interest payment to the same bank holding her 378 scrip; her credit score dropped from 98 to 88. Six days later, on `2180-09-18`, Old Company Decks evicted her for rent arrears and dropped her to Deck 1.

That exact morning, with zero brokerage skill and a credit score of 78, Claims & Escrow Houses hired her at 71 scrip a shift—seventeen scrip above Tunde Bhatt's dock-loader wage. She never set foot in the Dock Hiring Hall. Living on 2-scrip Deck 1 rent and 6-scrip vat meals, she banked roughly 1,180 scrip a month while paying 18 to 23 scrip off her loan every thirty days.

On `2180-11-11`, with 2,480 scrip saved, she paid a 600-scrip berth deposit at the Port Authority Office. No ship took her aboard. Her ambition switched to `steady-living`. From November through February she worked six shifts a week, bounced between her bunk and the Docks Concourse every evening from 16:00 to 22:00, and reached skill 200 in Brokerage & Escrow on `2181-01-27` under Dev Pillai—who never appeared in her ties. On `2181-02-19` she still slept on Deck 1 with 5,667 scrip, 318 scrip of unpaid debt, and Mateo Desta still at trust 29.

*(Word count: 308 words. Every event occurred in Seed 211.)*

---

## 2. Chosen Characters, Shortfalls & Comparison with Tunde Bhatt

Nobody in the 5,000-resident simulation on either seed matches the requested role's debt or newcomer status. Across all 5,000 residents on both seeds, starting debt is strictly binary `{0, 420}` (`2,056` debtors on Seed 211; `2,090` on Seed 212; maximum debt `420`). Every generated debtor starts with `money + deposit` between `680` and `2,100` (net positive cash on Day 0), at least one existing `neighbor` tie, and an existing skill between `150` and `420`.

| Field (`2180-08-14`) | Seed 211: Deepa Phiri (`res-4745`) | Seed 212: Elena Hussain (`res-1134`) | Benchmark: Tunde Bhatt (`tunde-bhatt`) |
|---|---|---|---|
| Age | 19 | 20 | 19 |
| Home | `old-company-decks-3` | `old-company-decks-3` | `old-company-decks-3` |
| Employer / Wage | `None` (`seeking=True`) / `0` | `None` (`seeking=True`) / `0` | `hiring-hall` (Dock loader) / `54` |
| Cash / Bank Deposit | `318` / `384` (total `702`) | `412` / `392` (total `804`) | `145` / `0` (total `145`) |
| Debt / Bank | `420` / `ceres-credit` | `420` / `ceres-credit` | `0` / `usna-finance` |
| Ambition | `save-for-berth` | `save-for-berth` | `save-for-berth` |
| Starting Skills | `vacuum-operations: 173` | `cargo-handling: 188` | `cargo-handling: 420`, `zero-g-rigging: 420`, `station-stewardship: 420` |
| Ties | `neighbor` Mateo Desta (`res-4747`, trust 29) | `neighbor` (`res-1136`, trust 28) | `mother` Meera Bhatt (50), `patron` Wanjiru Lindqvist (35), `neighbor` Dov Amadi (20) |
| **Shortfall vs. role** | Debt is **143× too small** (`420` vs `60,000`), cash+deposit (`702`) already exceeds debt, starts with skill `173` and a neighbor tie. | Same 143× debt gap (`420` vs `60,000`), cash+deposit (`804`) exceeds debt, starts with skill `188` and a neighbor tie. | Authored local with family, patron, job, and `420` in 3 dock skills. |

### Comparison with Tunde Bhatt Over Play
- **Pay & wealth inversion:** Despite starting unemployed, evicted, with zero brokerage/yard skill and no family or patron, **both** Deepa (Seed 211: `claims-houses`, `71/shift` on Day 35) and Elena (Seed 212: `repair-yard`, `73/shift` on Day 32) immediately out-earned Tunde Bhatt (`54/shift` at `hiring-hall`) and beat him to the `600`-scrip berth deposit by 7–8 days (`Day 89` & `Day 90` vs Tunde's `Day 97`).
- **Tunde's family & patron did nothing:** On both seeds across 189 / 105 days, Meera Bhatt (`mother`, trust 50), Wanjiru Lindqvist (`patron`, trust 35), and Dov Amadi (`neighbor`, trust 20) never altered Tunde's job, housing, finances, or departure plans. Trust values stayed frozen at `50 / 35 / 20`.
- **Tunde cannot gain skill:** Because `tunde-bhatt` sits at index `27` (`27 % 7 == 6`, Sunday), the simulation's weekly skill tick only fires on his day off. He gained **0 skill points in 365 days** on Seed 211 (even after switching to `repair-yard` on Day 104) and **0 in 105 days** on Seed 212. Elena Hussain (`res-1134`, index `1133`, `1133 % 7 == 6`) suffered the identical bug.

---

## 3. Three Best Moments & Three Dullest Stretches

### Three Best Moments
1. **`2180-09-12` to `2180-09-18` (Seed 211, Days 29–35):** The only week with real downward pressure. Deepa's wallet hit `0`, arrears climbed daily `1 → 6`, credit dropped `100 → 78`, and she was pushed down to Deck 1—even though the cause was a split-wallet bug rather than real poverty.
2. **`2180-10-13` (Seed 211, Day 60 / Week 9):** Three founding houses (Taleb Line, Berg Factor, Seko Holdings) sponsored competing public games (`2.61M` scrip total, `5,796` temp jobs) on the same day proxied votes doubled from `813` to `1,633`. It made the wider station feel alive, though Deepa herself could not attend, work temp shifts, or interact with any house.
3. **`2180-11-26` (Seed 211, Day 104 / Week 15 — Tunde comparison):** Tunde Bhatt finally left Dock Hiring Hall (`54/shift`) for Dockside Repair Yard (`73/shift`), narrowing his wealth gap against Deepa (`2,136` vs `2,440`) and creating a visible divergence between Seed 211 (where he switched) and Seed 212 (where he stayed at `54/shift`).

### Three Dullest Stretches
1. **`2180-08-14` to `2180-09-11` (Seed 211, Days 0–28; identical on Seed 212 Days 0–31):** Total hiring freeze. Every major dock employer had `openings = 0` for four straight weeks (`90,134` seekers frozen on Seed 211). Both Deepa and Elena did nothing except subtract `-9` or `-14` scrip per day while waiting for Day 30's monthly batch to unlock openings.
2. **`2180-11-12` to `2181-01-26` (Seed 211, Days 90–165 — 75 consecutive days):** Immediately after paying her `600`-scrip berth deposit, Deepa did not leave Ceres. Her ambition turned into `steady-living`, and for 11 straight weeks she recorded **zero** `recent_choices`, **zero** tie changes, **zero** housing moves, and **zero** events—just mechanical `+1,180/month` cash accumulation and 6 hours/night of `bunk ↔ docks-concourse` travel ping-pong.
3. **`2180-09-16` to `2180-11-11` (Seed 212, Days 33–89 — 57 consecutive days):** Once Elena Hussain was hired at `repair-yard` (`73/shift`), nothing happened for two full months. Because of the Sunday-slot bug (`idx % 7 == 6`), even her skill bar never moved (`cargo-handling: 188`, `hull-and-seals: 0`).

---

## 4. Faults (Most Serious First)

### Fault 1: Split Wallet (`money` vs `deposit`) Causes Phantom Eviction, Credit Default & Infinite Debt-Wipeout Exploit
- **Seed / Date:** Seed `211`, Days `29–35` (`2180-09-12` to `2180-09-18`).
- **Exact numbers:** Deepa Phiri (`res-4745`) held `money=0, deposit=384` at `ceres-credit`. On Day 29 (`2180-09-12`), rent (`3` scrip) failed (`rent_arrears=1`, `credit_score=98`). On Day 30 (`2180-09-13`), she missed a `2`-scrip interest payment (`0/2`) to `ceres-credit` (`credit_score=88`) while `ceres-credit` held `378` scrip of her own deposit. On Day 35 (`2180-09-18`), she was evicted to `old-company-decks-1` (`credit_score=78`) while still holding `deposit=348`.
- **Cause:** `_transfer()` (`engine.py:904`) reads only `p.money` via `_get_spendable()`. Food (`engine.py:2569`), berth deposits, and startup capital auto-pull from `p.deposit`, whereas rent (`engine.py:2587`) and loan interest (`engine.py:3080`) do not. Meanwhile `docs/economy-design.md` Section 3 claims the fake cash/deposit split was eliminated.
- **Reproduce:** `s = Station.new(211, 5000); s.advance(35*1440); print(s.person("res-4745"))` → see Day 30 missed interest and Day 35 eviction with `deposit=348`.

### Fault 2: 14.3% of All Residents (Including Tunde Bhatt & Elena Hussain) Can Never Gain On-the-Job Skill
- **Seed / Date:** Seeds `211` and `212`, all days (`2180-08-14` to `2181-08-14`).
- **Exact numbers:** `tunde-bhatt` (`idx=27`, `27 % 7 = 6`) gained **0** skill points in 365 days across `hiring-hall` and `repair-yard` (`420/420/420` unchanged). `res-1134` Elena Hussain (`idx=1133`, `1133 % 7 = 6`) gained **0** skill points in 73 days at `repair-yard` (`cargo-handling: 188`, `hull-and-seals: 0`). Across all 5,000 residents on Seed 211 at Day 365, the `710` employed non-written residents with `idx % 7 == 6` averaged job skill **`326.8`** vs **`475.5`** for the other `4,261` (`714 / 5,000 = 14.28%` affected).
- **Cause:** `2180-08-14` is Monday (`weekday=0`). Everyone works Mon–Sat (`days_mask=0b0111111`, Sunday `dow=6` off). Weekly skill gain (`engine.py:2557`) checks `if idx % 7 == self.day % 7:` **inside** the workday gate `if p.routine.days_mask & (1 << dow):`. For anyone with `idx % 7 == 6`, their slot always lands on Sunday (`dow=6`), so skill gain never fires.
- **Reproduce:** `s = Station.new(211, 5000); s.advance(189*1440); print(s.person("tunde-bhatt")["skills"])` (still `420/420/420`). Same for `Station.new(212, 5000); s.advance(105*1440); print(s.person("res-1134")["skills"])`.

### Fault 3: Individual Cost-of-Living Is ~5× Too Low vs Cohorts, Producing an 79–80% Savings Rate
- **Seed / Date:** Seed `211`, Days `151–180` (`2181-01-12` to `2181-02-10`); Seed `212`, Days `35–105`.
- **Exact numbers:** Deepa Phiri (`claims-houses`, `71/shift`, Deck 1) earned `1,852` scrip in 30 days, paid `364` income tax and only **`290` scrip in total living expenses** (`180` food, `60` rent, `20` power, `30` water, `0` services, `0` medicine, `0` transit, `0` dependents), saving **`+1,178/month`** (`+14,136/yr` annualized). Tunde Bhatt saved **`+1,193/month`** on Days `151–180` (`145 → 11,777` in 1 year). By contrast, the cohort worker audit projects **`+289/year`**—a **49× gap** between cohort and individual economics.
- **Cause:** `_run_residents_day()` (`engine.py:2474–2634`) omits `hh-service` (`~17/day` paid by cohorts), `household-support` (`~16/day`), and `medicine`, while charging `calibration_v2.json`'s per-capita family-share bunk rent (`2–3 scrip/day`) to solo earners.
- **Reproduce:** `s = Station.new(211, 5000); s.advance(150*1440); a = s.person("res-4745"); s.advance(30*1440); b = s.person("res-4745"); print((b["money"]+b["deposit"]) - (a["money"]+a["deposit"]))` → `+1178`.

### Fault 4: No 60,000-Debt Newcomers Exist; All Starting Debt Is Binary `{0, 420}`
- **Seed / Date:** Seeds `211` and `212`, Day `0` (`2180-08-14`).
- **Exact numbers:** Across 5,000 residents on Seed 211: `2,944` have `debt=0`, `2,056` have `debt=420`, `0` have `debt > 420`. Seed 212: `2,910` at `0`, `2,090` at `420`, `0` above `420`. Every debtor starts with `money + deposit >= 680 > 420`. Even `dov-amadi` (`ambition="pay-off-debt"`) starts with `debt=0`.
- **Cause:** Hardcoded `debt = 0 if home == "outer-rings-terrace" else (420 if self.rng.random() < 0.45 else 0)` (`engine.py:704`).
- **Reproduce:** `s = Station.new(211, 5000); print(max(s.person(p["id"])["debt"] for p in s.snapshot()["people"]))` → `420`.

### Fault 5: `save-for-berth` Charges 600 Scrip (~8 Days' Wages) and Does Nothing—Nobody Leaves Ceres
- **Seed / Date:** Seed `211` Day `89` (`2180-11-11`, Deepa) and Day `97` (`2180-11-19`, Tunde); Seed `212` Day `90` (`2180-11-12`, Elena) and Day `97` (`2180-11-19`, Tunde).
- **Exact numbers:** All four paid `600` scrip to `port-office` once `money + deposit >= 2,400`, flipped `ambition` to `steady-living`, and remained permanently on Ceres. None boarded any of the 6 ships or departed the station.
- **Cause:** `engine.py:2717–2733` transfers `600` scrip, sets `p.ambition = "steady-living"`, and never assigns `p.ship_id` or emigrates the resident.
- **Reproduce:** `s = Station.new(211, 5000); s.advance(100*1440); print(s.person("res-4745")["recent_choices"], s.person("res-4745")["place"])`.

### Fault 6: Hiring Ignores Skill, Credentials, Credit Score, and Ties; Unskilled Evictees Walk Into Top-Tier Finance/Yard Jobs
- **Seed / Date:** Seed `211`, Day `35` (`2180-09-18`, Deepa); Seed `212`, Day `32` (`2180-09-15`, Elena).
- **Exact numbers:** Deepa (`brokerage-and-escrow=0`, `credit_score=78`, evicted that day) was hired at `claims-houses` for `71/shift`. Elena (`hull-and-seals=0`) was hired at `repair-yard` for `73/shift`. Neither ever worked at `hiring-hall` (`51–54/shift`).
- **Cause:** `_run_labor_market()` (`engine.py:4549–4557`) sorts open employers strictly by `wage` descending and gives `open_emps[0]` to the next `p.seeking` person with zero skill, cert, credit, or patron checks.
- **Reproduce:** `s = Station.new(211, 5000); s.advance(35*1440); print(s.person("res-4745")["employer"], s.person("res-4745")["skills"])`.

### Fault 7: Station-Wide 30-Day Hiring Freeze at Opening
- **Seed / Date:** Seeds `211` and `212`, Days `1–31` (`2180-08-15` to `2180-09-14`).
- **Exact numbers:** From W01 to W04 on Seed 211, `employed=871,666` and `seeking=90,134` did not change by a single person. All 19 major employers had `openings=0`; only `ceres-credit (17)` and `usna-finance (16)` listed openings, and banks are excluded (`not e.is_bank`) from hiring so those `33` openings stay permanently unfillable phantom slots.
- **Reproduce:** `s = Station.new(211, 5000); s.advance(28*1440); print([(e["id"], e["openings"]) for e in s.snapshot()["employers"] if e["openings"] > 0])` → `[('ceres-credit', 17), ('usna-finance', 16)]`.

### Fault 8: 6-Hour Nightly Travel Ping-Pong, Frozen Ships' `place`, and Zero Individual `events_since` Output
- **Seed / Date:** Seed `211`, Day `36` (`2180-09-19`) 16:00–22:00; Seed `212`, Weeks `1–15`.
- **Exact numbers:** Every non-work, non-sleep hour (`06:00–08:00`, `16:00–22:00`), `_tick_people_positions()` (`engine.py:1454`) toggles `target = "docks-concourse" if hour % 2 == 0 else p.home`, forcing both Deepa and Tunde into `doing="travel"` for 6 consecutive hours every evening. Meanwhile `ships` keep `place="berths-north"` even when `state="outbound"` or `"away"`, and `events_since()` emitted `0` events mentioning Deepa or Tunde across 189 days (`19` total station events in 6 months).
- **Reproduce:** Advance `Station.new(211, 5000)` to Day 36 and step 60 minutes at a time from 16:00 to 22:00.

---

## 5. Weekly Playtest Logs

Decision tags: `SUPPORTED` (modeled in the world), `MISSING` (should be possible), `IMPOSSIBLE` (rightly disallowed).

### Seed 211 — Deepa Phiri (`res-4745`), 27 Weeks (`2180-08-14` to `2181-02-19`)

- **W00 (`2180-08-14`, D0):** *Knows:* On Decks 3, `318` cash, `384` deposit at Ceres Credit, `420` debt, `vacuum-operations 173`, neighbor Mateo Desta (`retail-guild`). Dock Hiring Hall has `0` openings; `salvage-second-thought` has `1` (`50/shift`), `amara-couriers` `1` (`40/shift`), `wanjiru-counter` `1` (`38/shift`). *Wants:* First dock job, pay off debt, save for a berth. *Pressures:* Unemployed, burning `11–16/day`. *Decision:* Apply immediately to `salvage-second-thought` (matches `vacuum-operations`) and withdraw `384` from Ceres Credit to keep rent covered. -> **MISSING** (cannot choose target employer or withdraw deposit). *Sim:* Still unemployed; tiny Day-0 openings snapped up by lower-index seekers.
- **W01 (`2180-08-21`, D7):** *Knows:* Cash `231`, deposit `384`, `food` dropped `4→3`. Only `ceres-credit (17)` and `usna-finance (16)` show openings (`90,134` seeking). *Second Thought* departed `2180-08-18` on a 21-day Belt run. *Wants:* Casual day-labor at the docks or a loan deferment. *Pressures:* Cash down `-87` in 7 days; Tunde already up to `316`. *Decision:* Work casual day shifts unloading bulk tankers or ask Mateo Desta for a lead at `retail-guild`. -> **MISSING** (no casual/day-labor market; neighbors cannot vouch for jobs). *Sim:* Unemployed, `m=231`, `d=384`.
- **W02 (`2180-08-28`, D14):** *Knows:* Cash `158`, deposit `384`. Hiring still frozen (`0` real openings). *Wants:* Stop burning cash; take any gig, including a checked-out family's duty shift (`44 scrip`). *Pressures:* ~2 weeks of wallet cash left. *Decision:* Sign up for a founding-share duty shift at Civic Registry. -> **MISSING** (duty shifts transfer only between cohorts, never to individuals). *Sim:* Unemployed, `m=158`, `d=384`.
- **W03 (`2180-09-04`, D21):** *Knows:* Cash `80`, deposit `384`, debt `420`. *Wants:* Move `200` scrip from Ceres Credit deposit into pocket cash before rent bounces. *Pressures:* Wallet will hit `0` in ~8 days. *Decision:* Withdraw `200` from bank deposit. -> **MISSING** (no withdrawal action; bank deposit locked against rent/interest). *Sim:* Unemployed, `m=80`, `d=384`.
- **W04 (`2180-09-11`, D28):** *Knows:* Cash `7`, deposit `384`. One day from zero wallet. *Wants:* Pay `3`-scrip rent from deposit or borrow `50` from Mateo Desta (`590+585` scrip). *Pressures:* Imminent arrears and Day-30 loan interest. *Decision:* Pay `420` debt down partially or borrow `50` from neighbor. -> **MISSING** (cannot initiate neighbor loan; `deposit` cannot pay rent). *Sim:* Next day (D29) wallet hits `0`, `arrears=1`, `credit=98`; D30 misses `2`-scrip interest (`credit=88`); D31–D34 `arrears 3→6`.
- **W05 (`2180-09-18`, D35):** *Knows:* Evicted to `old-company-decks-1` (`credit=78`) while holding `348` deposit; `hiring-hall` suddenly has `146` openings (`53/shift`), `port-office` `112` (`66/shift`), `claims-houses` `19` (`71/shift`). *Wants:* Take a dock loader job at `hiring-hall` matching her background. *Pressures:* Evicted, broke wallet, `420` debt. *Decision:* Apply to `hiring-hall` (`53/shift`). -> **MISSING** (cannot choose employer; sim auto-assigns highest wage). *Sim:* Evicted to Deck 1 AND immediately hired at `claims-houses` (`71/shift`, `brokerage-and-escrow=0`), `m=0, d=348`.
- **W06 (`2180-09-25`, D42):** *Knows:* Earning `57` net/shift (`71` gross), living on `9.67/day` on Deck 1; `m=271, d=348, debt=420`; `brokerage-and-escrow` jumped `0→13`. *Wants:* Pay off the `420` debt immediately from `619` cash+deposit to stop credit damage and interest. *Pressures:* Low credit score (`78`), Deck 1 bunk. *Decision:* Pay off `420` loan in full. -> **MISSING** (voluntary debt payoff only triggers if `ambition == "pay-off-debt"`, and only `200` at a time). *Sim:* `debt` unchanged at `420`; cash climbs to `271`.
- **W07 (`2180-10-02`, D49):** *Knows:* `m=547, d=348`, skill `26`. *Wants:* Move back up to `old-company-decks-3` or `inner-rings-commons` (`4/day`) for better gravity/health. *Pressures:* Living in Deck 1 evictee bunks with `895` scrip. *Decision:* Upgrade housing to `inner-rings-commons`. -> **MISSING** (only `ambition == "move-up-ring"` can upgrade housing). *Sim:* Stays on Deck 1, `m=547, d=348`.
- **W08 (`2180-10-09`, D56):** *Knows:* `m=823, d=348`, skill `39`. *Wants:* Make coworkers/contacts at `claims-houses` and find a patron to open ship-berth leads. *Pressures:* Still only 1 tie (Mateo Desta, trust 29). *Decision:* Build a colleague tie at `claims-houses` or visit Wanjiru's Counter after work. -> **MISSING** (no dynamic workplace tie creation; evenings locked in `bunk ↔ docks-concourse` travel loop). *Sim:* Ties unchanged, `m=823, d=348`.
- **W09 (`2180-10-16`, D63):** *Knows:* `m=1,069, d=348, debt=397` (auto-repaid `23` principal on D60), skill `51`. Three houses sponsored winter bazaars/foundry contests (`5,796` temp jobs). Tunde fell ill D61 (3 days off). *Wants:* Attend a house bazaar to meet patrons or pick up a Sunday temp shift. *Pressures:* None financially; socially isolated. *Decision:* Attend Taleb Line's winter bazaar to seek patronage. -> **MISSING** (sponsored events don't allow resident attendance, temp shifts, or house ties). *Sim:* Nothing; cash sweeps begin next week.
- **W10 (`2180-10-23`, D70):** *Knows:* `m=1,176, d=517`, skill `63`. Station unemployment rose to `115,115`, `repair-yard` has `208` openings (`73/shift`). *Wants:* Enroll in evening apprenticeship in `brokerage-and-escrow` to earn an apprentice certificate alongside work. *Pressures:* Wants faster climb and credentials. *Decision:* Pay apprenticeship fee and study evenings. -> **MISSING** (only `ambition == "learn-trade"` can enroll). *Sim:* No training; savings climb to `1,693`.
- **W11 (`2180-10-30`, D77):** *Knows:* `m=1,249, d=720`, total `1,969`, `debt=397`, skill `75`. *Wants:* Check outgoing ships at `berths-north` and price an actual passage to Mars or Vesta. *Pressures:* `save-for-berth` target (`2,400`) is 2 weeks away. *Decision:* Inquire with ship captains (`Iron Lantern`, `Patient Margin`, `Second Thought`) for a crew berth. -> **MISSING** (cannot negotiate passage or join a ship crew). *Sim:* Savings climb to `1,969`.
- **W12 (`2180-11-06`, D84):** *Knows:* `m=1,292, d=948`, total `2,240`, skill `86`. *Wants:* Keep saving one more week, clear `397` debt before leaving so no creditor holds a warrant. *Pressures:* Approaching `2,400`. *Decision:* Clear `397` debt before booking berth. -> **MISSING**. *Sim:* `debt` stays `397`; total `2,240`.
- **W13 (`2180-11-13`, D91):** *Knows:* On D89 (`2180-11-11`), with `2,480` saved, Deepa paid a `600`-scrip berth deposit at Port Office; `m=945, d=948, debt=375`, ambition flipped to `steady-living`. *Wants:* Board the ship she just paid a deposit for! *Pressures:* `600` scrip gone, no ticket, no ship assigned. *Decision:* Board next outbound ship at `berths-north`. -> **MISSING** (berth deposit is a dead-end sink; individuals cannot depart Ceres). *Sim:* Continues showing up to `claims-houses` and sleeping on Deck 1.
- **W14 (`2180-11-20`, D98):** *Knows:* `m=1,095, d=1,074`, skill `108`. Tunde also paid his `600` berth deposit on D97 and also stayed put! *Wants:* Since she isn't leaving, pivot to buying a helper bot or upgrading to Inner/Middle Ring. *Pressures:* Surplus cash piling up (`+275/week`) with zero uses. *Decision:* Change ambition from `steady-living` to `move-up-ring` or `buy-bot`. -> **MISSING** (ambition is stuck on `steady-living` forever). *Sim:* Hoards cash on Deck 1 (`2,169`).
- **W15 (`2180-11-27`, D105):** *Knows:* `m=1,190, d=1,250` (`2,440`), skill `118`. Tunde switched from `hiring-hall` (`54`) to `repair-yard` (`73`) on D104. *Wants:* Switch to `occator-refinery` (`77/shift`, `10` openings in W13) or `ceres-power` (`75/shift`) for higher pay. *Pressures:* None. *Decision:* Apply to `ceres-power` (`75/shift`). -> **MISSING** (job switch only triggers randomly at `0.8%/week` if wage gap `>= +8`). *Sim:* Stays at `claims-houses` (`71/shift`).
- **W16 (`2180-12-04`, D112):** *Knows:* `m=1,256, d=1,460` (`2,716`), skill `128`. *Wants:* Invest `1,000` scrip in a small Venetian voyage venture or lend to a dock crew at interest (like Wanjiru). *Pressures:* Deposit earning only `2% APR` while cash piles up. *Decision:* Fund a voyage share or private crew loan. -> **MISSING** (no player/individual investment or private lending). *Sim:* `2,716` idle on Deck 1.
- **W17 (`2180-12-11`, D119):** *Knows:* `m=1,302, d=1,690` (`2,992`), skill `138`. *Wants:* Buy fresh food, a better bunk, or basic European medicine (`14/dose`). *Pressures:* Boredom; zero discretionary spending below `15,000` wealth. *Decision:* Spend `50/week` at Wanjiru's Counter or Retail Guild. -> **MISSING** (no individual discretionary spending below `15,000` scrip). *Sim:* Spends `0` discretionary; wealth `2,992`.
- **W18 (`2180-12-18`, D126):** *Knows:* `m=1,314, d=1,929` (`3,243`), `debt=355`, skill `148`. Proxied founding votes hit `3,257`. *Wants:* Attend a council/dock meeting or join a trade guild to oppose proxy capture. *Pressures:* Voteless worker watching proxies climb `0 → 3,257` in 4 months. *Decision:* Join a guild or petition the Council. -> **MISSING** (no guilds, no political participation for non-shareholders). *Sim:* No action; wealth `3,243`.
- **W19 (`2180-12-25`, D133):** *Knows:* `m=1,339, d=2,180` (`3,519`), skill `157`. *Wants:* Buy a single founding share certificate if any distressed family sells. *Pressures:* Wants a vote and water royalty. *Decision:* Bid for a founding share on the secondary market. -> **IMPOSSIBLE** (and rightly hard for `3,519` scrip—a share yields `~30k–48k/yr`—though currently individuals are hard-coded out of buying shares at *any* price). *Sim:* Wealth `3,519`.
- **W20 (`2181-01-01`, D140):** *Knows:* `m=1,357, d=2,438` (`3,795`), skill `166`. *Wants:* Ask for a raise or move up to Middle Ring (`7/day` rent = `210/mo`, trivial against `1,488/mo` net pay). *Pressures:* None. *Decision:* Rent a Middle Ring flat. -> **MISSING**. *Sim:* Still on Deck 1 (`2/day`), wealth `3,795`.
- **W21 (`2181-01-08`, D147):** *Knows:* `m=1,364, d=2,702` (`4,066`), skill `175`. *Wants:* Start a small brokerage desk early with `4,000` savings + a `7,000` bank business loan. *Pressures:* Needs `13,000` savings + `380` skill to found a venture; cannot borrow startup capital. *Decision:* Apply at Ceres Credit Union for a startup business loan. -> **MISSING** (individuals can only take `180–320` emergency cash loans when broke, never business loans). *Sim:* Wealth `4,066`.
- **W22 (`2181-01-15`, D154):** *Knows:* `m=1,361, d=2,964` (`4,325`), `debt=336`, skill `184`. Proxied votes reached `4,075`; station `seeking` climbed to `124,471`. *Wants:* Check on neighbor Mateo Desta or pay off `336` debt. *Pressures:* None personally. *Decision:* Pay off `336` debt. -> **MISSING**. *Sim:* Paid `19` principal; wealth `4,325`.
- **W23 (`2181-01-22`, D161):** *Knows:* `m=1,372, d=3,229` (`4,601`), skill `192`. *Wants:* Train with Dev Pillai (top coworker at `claims-houses`) to formalize mentorship. *Pressures:* None. *Decision:* Formally apprentice under Dev Pillai. -> **MISSING** (mentorship is silent passive XP; Dev Pillai never joins `ties`). *Sim:* Wealth `4,601`.
- **W24 (`2181-01-29`, D168):** *Knows:* Hit milestone `200` in Brokerage & Escrow on D166 (`2181-01-27`), "guided by Dev Pillai." `m=1,374, d=3,498` (`4,872`). *Wants:* Leverage skill `200` for a promotion/raise or a colleague tie with Dev Pillai. *Pressures:* None. *Decision:* Ask for a raise (only possible at skill `>= 450` at `0.6%/wk`) and add Dev Pillai as mentor tie. -> **MISSING**. *Sim:* Wage stays `71`, ties still only Mateo Desta (trust 29).
- **W25 (`2181-02-05`, D175):** *Knows:* `m=1,379, d=3,769` (`5,148`), skill `208`. *Wants:* Save toward `13,000` venture threshold (on pace for Month 13). *Pressures:* None. *Decision:* Continue working and saving (`SUPPORTED` passively by routine). *Sim:* Wealth `5,148`.
- **W26 (`2181-02-12`, D182):** *Knows:* `food` ticked `3→4`; `occator-refinery` opened `2` seats at `80/shift`, `ceres-power` `16` at `78/shift`. `m=1,370, d=4,040` (`5,410`), `debt=318`, skill `216`. Proxied votes reached `4,896`. *Wants:* Jump to `occator-refinery` (`80/shift`, `+9/shift` over current `71`). *Pressures:* Food +33%, seeking reached `127,322`. *Decision:* Apply for `occator-refinery` (`80/shift`). -> **SUPPORTED** in theory (`+9 >= +8` switch rule, `0.8%/wk`), **MISSING** as deliberate player choice. *Sim:* Did not roll the 0.8% chance; stayed at `claims-houses` (`71`).
- **W27 (`2181-02-19`, D189):** *Knows:* `m=1,362, d=4,305` (`5,667`), `debt=318`, `home=old-company-decks-1`, `credit=78`, `skills={'vacuum-operations': 173, 'brokerage-and-escrow': 224}`, `ties=[Mateo Desta, 29]`. Tunde is at `repair-yard` (`73/shift`, `5,413` total, `skills=420/420/420`). *Wants:* Either leave Ceres on the berth she already paid for, move out of Deck 1, or fund a brokerage firm. *Pressures:* Zero financial pressure; completely stuck on rails. *Decision:* Move to Middle Ring and clear `318` debt. -> **MISSING**. *Sim:* Still on Deck 1, `debt=318`, `5,667` saved.

### Seed 212 — Elena Hussain (`res-1134`), 15 Weeks (`2180-08-14` to `2180-11-27`)

- **W00 (`2180-08-14`, D0):** *Knows:* Age 20, Decks 3, `m=412, d=392` (`804`), `debt=420`, `cargo-handling: 188`, `amb=save-for-berth`, neighbor `res-1136` (trust 28). All major dock employers have `0` openings. *Wants:* First job at `hiring-hall` (`cargo-handling` match). *Decision:* Apply at `hiring-hall` or pick up day-shifts. -> **MISSING**. *Sim:* Unemployed.
- **W01 (`2180-08-21`, D7):** *Knows:* `m=325, d=392`, hiring frozen. *Wants:* Casual dock work or contact `res-1136` for a job lead. *Decision:* Seek casual shift. -> **MISSING**. *Sim:* Unemployed, `-87` cash.
- **W02 (`2180-08-28`, D14):** *Knows:* `m=250, d=392`. *Wants:* Take a duty shift (`44 scrip`) to stop bleed. *Decision:* Work a shareholder's duty shift. -> **MISSING**. *Sim:* Unemployed, `-75` cash.
- **W03 (`2180-09-04`, D21):** *Knows:* `m=172, d=392`. *Wants:* Withdraw deposit or negotiate a dock apprenticeship. *Decision:* Pay `cargo-handling` apprenticeship fee while unemployed. -> **MISSING** (`amb=save-for-berth` never trains). *Sim:* Unemployed, `-78` cash.
- **W04 (`2180-09-11`, D28):** *Knows:* `m=99, d=392`—enough wallet cash to survive Day 30 without triggering Seed 211's phantom eviction! *Wants:* Land any dock job as soon as Month-2 openings unlock. *Decision:* Queue at Dock Hiring Hall on Day 30. -> **SUPPORTED** passively (auto-seek), **MISSING** employer choice. *Sim:* Hired on Day 32 (`2180-09-15`) at `repair-yard` (`73/shift`, despite `hull-and-seals=0`), avoiding eviction and paying `23` principal on D30.
- **W05 (`2180-09-18`, D35):** *Knows:* Employed at `repair-yard` (`73/shift`), `m=117, d=392, debt=397`, `credit=100`. *Wants:* Learn `hull-and-seals` on the job at `repair-yard`. *Decision:* Work shifts and train. -> **SUPPORTED** in design, **BROKEN** in sim (`idx=1133`, `1133 % 7 = 6` Sunday bug). *Sim:* `skills` unchanged (`cargo-handling: 188`, `hull-and-seals: 0`).
- **W06 (`2180-09-25`, D42):** *Knows:* `m=387, d=392` (`779`). *Wants:* Pay off `397` debt in full. *Decision:* Repay `397` debt. -> **MISSING**. *Sim:* Debt unchanged (`397`); skills unchanged (`188`).
- **W07 (`2180-10-02`, D49):** *Knows:* `m=662, d=392` (`1,054`). *Wants:* Meet crewmates/engineers at the Repair Yard for a ship berth (`Patient Margin`, `Second Thought`). *Decision:* Build coworker tie at `repair-yard`. -> **MISSING**. *Sim:* Ties unchanged (`res-1136`, trust 28); skills unchanged.
- **W08 (`2180-10-09`, D56):** *Knows:* `m=937, d=392` (`1,329`). *Wants:* Take evening certification in `hull-and-seals`. *Decision:* Enroll in evening study. -> **MISSING**. *Sim:* No training; skills still `188`.
- **W09 (`2180-10-16`, D63):** *Knows:* `m=1,070, d=505` (`1,575`), `debt=375`. Proxied votes rose `831 → 1,667`. *Wants:* Save faster toward `2,400` berth threshold. *Decision:* Work steady shifts. -> **SUPPORTED**. *Sim:* Wealth `1,575`, skills frozen.
- **W10 (`2180-10-23`, D70):** *Knows:* `m=1,180, d=670` (`1,850`). Tunde fell ill D69 (4 days off). *Wants:* Price a berth on `Salt Ledger` or `Second Thought`. *Decision:* Contact `port-office` for passage timetable. -> **MISSING**. *Sim:* Wealth `1,850`.
- **W11 (`2180-10-30`, D77):** *Knows:* `m=1,252, d=871` (`2,123`). *Wants:* Clear `375` debt before booking berth. *Decision:* Pay off `375` debt. -> **MISSING**. *Sim:* Debt stays `375`.
- **W12 (`2180-11-06`, D84):** *Knows:* `m=1,296, d=1,097` (`2,393`)—7 scrip shy of `2,400`. *Wants:* Pay berth deposit next week and board an outbound ship. *Decision:* Book berth. -> **SUPPORTED** (deposit only), **MISSING** (actual departure). *Sim:* On D90 (`2180-11-12`), paid `600` berth deposit (`savings 2,619`), ambition flipped to `steady-living`.
- **W13 (`2180-11-13`, D91):** *Knows:* `m=950, d=1,097` (`2,047`), `debt=355`, `amb=steady-living`, still on Decks 3. *Wants:* Board a ship or get a refund on the `600` deposit. *Decision:* Claim berth or refund. -> **MISSING**. *Sim:* Works `repair-yard`, `0` skill gain.
- **W14 (`2180-11-20`, D98):** *Knows:* `m=1,100, d=1,222` (`2,322`). Tunde paid his `600` deposit D97 (`2,435` saved) and also stayed at `hiring-hall` (`54/shift`). *Wants:* Move up to Inner Ring (`4/day`) since she is staying. *Decision:* Upgrade flat. -> **MISSING**. *Sim:* Stays on Decks 3.
- **W15 (`2180-11-27`, D105):** *Knows:* `m=1,195, d=1,397` (`2,592`), `debt=355`, `skills={'cargo-handling': 188}` (zero growth in 73 workdays at `repair-yard`), `ties=[res-1136, 28]`. *Wants:* Advance in trade or start a business. *Decision:* Open a small repair bench (`requires hull-and-seals >= 380`). -> **IMPOSSIBLE** under current bug (Elena can literally never reach `hull-and-seals 380` through work!). *Sim:* Frozen at `cargo-handling: 188`, accumulating `+1,180/month`.

---

## 6. MISSING Choices (Ranked by Impact on This Life)

1. **Manage your own bank account & debt (withdraw deposit, pay off debt early, negotiate repayment/refinancing):** Would immediately eliminate phantom evictions, let a player prioritize clearing a `60,000` arrival debt, and make banks real counterparties instead of passive silos.
2. **Choose where to apply, take casual/day-labor shifts, or work a shareholder's duty shift (`44 scrip`):** Without this, Month 1 is 30 dead days of watching cash tick down, and getting hired is a blind lottery that drops unskilled dock seekers into white-collar brokerage.
3. **Actually leave Ceres (or join a ship crew) after paying a berth deposit:** Right now `save-for-berth` is a `600`-scrip black hole that deletes your ambition and leaves you stranded on the same bunk.
4. **Build real relationships at work, at the docks, and with houses (mentors, patrons, letters of introduction, coworkers):** Lore promises a Venetian merchant republic run on who vouches for you; in play, Deepa worked 5 months under Dev Pillai without him ever joining her ties, and Tunde's mother and patron never mattered once.
5. **Change housing, ambition, and training voluntarily:** Deepa sat on Deck 1 with `5,667` scrip because her ambition wasn't `move-up-ring`, and couldn't pay for evening study because her ambition wasn't `learn-trade`.
6. **Invest in a voyage venture, borrow startup capital, or bid on distressed founding shares:** There is no Venetian venture financing, no small-business loan underwriting for individuals, and no legal ladder for an individual to ever acquire a founding share or Council vote.
7. **Live an evening off-shift (eat at Wanjiru's Counter, attend sponsored house games, buy medicine/goods, join a guild):** Replaces the 6-hour `bunk ↔ docks-concourse` travel ping-pong and closes the missing discretionary spending in individual budgets.

---

## 7. Exploits Found (Kash's Rule — Legal & Crooked Routes)

### Smartest Legal Route (Tested on Seed 211)
1. **Exploit L1 — Zero-Credential Wage Jump (`Day 30–35`):** Stay unemployed (or quit a `54/shift` dock loader job right before Day 30) so `_run_labor_market()` hands you `open_emps[0]`—the highest-paying open employer on Ceres (`repair-yard 73/shift`, `claims-houses 71/shift`, `occator-refinery 77–80/shift`)—with **zero skill, zero certificate, zero patron, and any credit score**. No counterplay exists.
2. **Exploit L2 — Deck 1 Cost-of-Living Freeloader → `811%` Annualized ROE Broker Desk (`Months 2–14`):** Stay on `old-company-decks-1` (`2/day` rent, zero `hh-service`, zero medicine/transit). Bank `~1,180/month` (`79%` savings rate). Train `brokerage-and-escrow` to `380` via work + mentor (Deepa hit `360` by Day 365 with `11,956` saved—two weeks shy of both thresholds). At `13,000` savings (just under the `15,000` luxury-drain trigger at `engine.py:2608`), invest `10,800` to open a `claims` Broker Desk (`cap_per_staff = 320/day`). Verified live on Seed 211 Day 330: `venture-4 Bwalya Broker Desk` and `venture-5 Osei Broker Desk` each cleared **`+7,304 scrip/month` net profit (`67.6%` monthly ROE)** with **`staff = 1`** in Month 1, paying `86%` of post-tax profit directly as `owner-draw`.
3. **Hard-coded political ceiling (not an exploit, a brick wall):** No matter how many millions a newcomer makes, individuals are hard-coded out of buying founding shares (`engine.py:4355` restricts ruined-share purchases to `"america"` and `"occator-refinery"`) and cannot run for Council. You can become a multi-millionaire in two years, with zero path to a single vote.

### Smartest Crooked Route (Verified Live on Scratch Copy of Seed 211)
1. **Exploit C1 — Bank Deposit Shield + 50% Debt Forgiveness Loop (Erases `52,916` of a `60,000` Debt in 1 Year with Zero Counterplay):**
   - **Steps:** Start with `60,000` debt at `ceres-credit`. Sweep wallet cash (`p.money`) into `p.deposit` at **that exact same bank** before each day's tick so `p.money == 0`.
   - **Observed result (Seed 211, 365 days):** `_transfer()` never touches `p.deposit` for loan interest (`engine.py:3080`). Every 3 missed months (`engine.py:3087`), `ceres-credit` forgives **50% of remaining principal**: `60,000 → 30,000` (Day 90) → `15,000` (Day 180) → `7,500` (Day 270) → `7,084` (Day 365). Meanwhile the defaulter's untouched deposit **at Ceres Credit Union** grew from `0` to **`12,892` scrip** (earning 2% deposit interest!), credit fell to `10` with **zero consequence**, and the defaulter was still hired into **`occator-refinery`** (`74–80/shift`). No bank set-off, no wage garnishment, no arrest, no banishment.
2. **Exploit C2 — Infinite Free Rent on Deck 1:**
   - **Steps:** Keep `p.money == 0` (all wealth in `p.deposit`) while living on `old-company-decks-1`.
   - **Observed result:** Every 7 days `p.rent_arrears` hits `7` and `_evict_or_downgrade()` (`engine.py:2640–2644`) silently resets `p.rent_arrears = 0` because you are already on Deck 1. Rent paid over 365 days: **`0` scrip**, `health = 100`, zero lockout, zero eviction to homelessness.
3. **Exploit C3 — Family/Neighbor Charity Farming While Rich:**
   - **Steps:** Same `money = 0, deposit = 12,892` split.
   - **Observed result:** On Day 360, `Meera Bhatt` sent **`160` scrip** in emergency family help (`"Received 160 scrip help from Meera Bhatt while short of cash"`) because `engine.py:2786` and `2819` check only `other.money < 220` / `< 180` and ignore `other.deposit`.
4. **Exploit C4 — Debt-and-Walk-Away Shell Venture (Code-Verified):**
   - **Steps:** Found a venture (`10,800` capital), borrow working capital, extract cash via `wage` + `owner-draw`, then let it fail (`_fail_employer()`, `engine.py:4647`).
   - **Result:** 100% of firm debt is written off against bank equity with zero personal liability, zero clawback, zero credit-score hit, and immediate re-hiring at `73/shift`. Only penalty is a 365-day cooldown on opening another venture.
5. **Missing crooked counterplay:** No theft, smuggling, bribery, forgery, black-market lending, or station security/courts exist yet.

---

## 8. Monthly Budget Check (Seed 211 — Exact Simulated Scrip)

### Deepa Phiri (`res-4745`) — Month 1 Unemployed (Days `1–30`, `2180-08-15` to `2180-09-13`, Decks 3)
- **Income:** `0` scrip.
- **Spending:** Food `192` (`6d × 8 + 24d × 6`, `6` pulled from deposit on D30), Rent `84` (`28d × 3`; D29–D30 bounced in arrears despite `378` deposit), Power `20` (`10 × 2`), Water `28` (`10 × ~2.8`), Loan interest `0` (missed `0/2` on D30), Services/Medicine/Transit `0`.
- **Net change:** **`-324` scrip** (`702 → 378`; wallet `318 → 0`, deposit `384 → 378`).

### Deepa Phiri (`res-4745`) — Month 6 Employed (Days `151–180`, `2181-01-12` to `2181-02-10`, `claims-houses`, Deck 1)
| Line Item | Deepa (`71/shift`, Deck 1) | Tunde (`73/shift`, Decks 3) | Cohort Worker Audit (v2) |
|---|---:|---:|---:|
| Gross wages (`26` shifts) | `+1,846` | `+1,898` | `+1,649` (`19,787/yr`) |
| Deposit interest (`2% APR`) | `+6` | `+5` | — |
| Income tax (`floor(w*2090/10000)`) | `-364` | `-390` | `-345` |
| Food (`2 meals × 3 × 30d`) | `-180` | `-180` | `-240` |
| Rent (`30d`: Deck 1 `2/d`, Decks 3 `3/d`) | `-60` | `-90` | `-90` (shared family share) |
| Power (`10 × 2`) & Water (`10 × 3`) | `-50` | `-50` | `-50` |
| Loan interest & principal (`336 → 318`) | `-20` (`-2` int, `-18` prin) | `0` | `-54` |
| Retail, transit, comms, clinic, culture (`hh-service`) | **`0`** | **`0`** | **`-521`** |
| Household / dependent support | **`0`** | **`0`** | **`-325`** |
| **Net Monthly Savings** | **`+1,178`** (`4,191 → 5,369`) | **`+1,193`** (`3,924 → 5,117`) | **`+24`** (`+289/yr`) |

**Do I believe this budget?** **No.** A 19-year-old evicted newcomer working her first job cannot plausibly live on **`9.67` scrip/day** (`290/month` total living cost—`60/month` rent, zero tram fare, zero comms, zero clothes, zero soap, zero clinic/medicine, zero noodles) and bank **`79.2%`** of her after-tax pay (`1,178/month`, `14,136/year`), turning zero wallet cash into startup capital in 12 months. Even Tunde Bhatt—supposedly four months of hard scraping from a berth—banks `1,193/month`, pays `600` for a berth (half a month's savings), and ends Year 1 at `11,777` scrip. Until individuals pay the same real `hh-service`, medicine, and realistic solo-bunk rents as cohorts (and have real arrival debt), early-game economic pressure does not exist once hired.

---

## 9. One Change I Would Make First

**Unify `p.money` and `p.deposit` into a single spendable bank balance (with bank set-off and realistic individual living costs).**

Right now the phantom split between `p.money` and `p.deposit` is the single root cause behind:
1. Deepa's absurd eviction and credit default while holding `348–384` scrip at the very bank declaring her delinquent (Fault 1),
2. The `60,000 → 7,084` one-year debt-forgiveness exploit (Exploit C1),
3. Infinite free rent on Deck 1 (Exploit C2), and
4. Fake-poverty family charity farming while holding `12,892` scrip in the bank (Exploit C3).

Eliminating the split deposit silo—so every transfer, rent charge, loan service, and bank set-off draws from one real account, paired with solo-earner living expenses (`hh-service` + real bunk rent)—immediately makes both debt pressure and solvency honest before any new player actions are added.
