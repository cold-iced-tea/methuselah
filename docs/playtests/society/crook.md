# Playtest Report: Corrupt Official / Fixer / Smuggler

- **Role:** Smuggler, fixer, or corrupt official (bribes, false surveys, cornered goods, insider trades, rigged contests, and what would catch you)
- **Seeds:** `233` (primary: 27 weeks / 189 days played blind, then extended to 57 weeks / 399 days for power-route & Water Agreement check), `234` (secondary: 14 weeks / 98 days played blind)
- **Residents:** `5,000` promoted individuals (`1,500,000` station population), default `v2` calibration (`2180-08-14`)
- **Chosen Resident:** **Kofi Venkataraman** (`kofi-venkataraman`), Council member (`ceres-council`), with live tracking of his natural crooked network: **Mirembe Castellanos** (`civic-registry`, death registrar), **Chidi Okonkwo** (`hiring-hall`, hiring agent & freight broker), **Farid Mensah** (`claims-exchange`, claims broker), **Adaeze Rao** (`occator-refinery`, ice-refinery supervisor), and **Tomas Vermeer** (`port-office`, junior port inspector).

---

## 1. Character Choice & Starting State

### Why Kofi Venkataraman — and How He Falls Short
In `docs/world-bible.md`, Kofi Venkataraman is explicitly Ceres's corrupt official: *"52, council member. Son of an Air Strike organizer. Quietly negotiating to sell a dock to an Earth company."* His starting ties connect directly to the other shady levers on the station: Mirembe Castellanos (death registrar who changed a date), Chidi Okonkwo (dock hiring agent and freight broker, who in turn knows claims broker Farid Mensah and ship captain Harun Taleb), and Adaeze Rao (Occator supervisor sitting on an unreported machine fault).

In the live simulation, however, Kofi falls far short of the role:
- His `ambition` is `"steady-living"`, not wealth, power, or a deal.
- He is employed by `ceres-council` at `68 scrip/shift` — the exact same wage and schedule (08:00–16:00, Mon–Sat) as all 31,560 generic `Ceres Council staff`.
- He holds **0 founding shares** (`shares.ranges` has no `kofi` entry), **0 business equity**, no Council seat or voting weight, no Earth-company contact, and no secret dock-sale deal.
- There is no law enforcement, auditor, scandal meter, black market, contraband, or bribery mechanic anywhere in `methuselah/society/`. Nothing lets him be corrupt, and nothing could catch him if he were.

### Starting State (`2180-08-14T00:00:00Z`)
| Field | Seed 233 | Seed 234 |
|---|---:|---:|
| ID / Name / Age | `kofi-venkataraman`, Kofi Venkataraman, 52 | Identical |
| Home / Place | `outer-rings-terrace` (rent `18/day`) | Identical |
| Employer / Title / Wage | `ceres-council`, Council member, `68/shift` | Identical |
| Money / Deposit / Debt | `4,200` / `0` / `0` (`ceres-credit`, credit `100`) | Identical |
| Health / Long-Life Drugs | `92`, `on_drugs=True`, `drug_coverage=1.00` | Identical |
| Skills | `civic-records: 420`, `brokerage-and-escrow: 420` | Identical |
| Ties | `mirembe-castellanos` (official, 20), `chidi-okonkwo` (liaison, 35), `adaeze-rao` (constituent, 10) | Identical |
| Station Totals | pop `1,500,000`, emp `871,605`, seeking `90,195`, medSav `1,160`, air `100.0%` | pop `1,500,000`, emp `871,614`, seeking `90,186`, medSav `1,160`, air `100.0%` |

---

## 2. The Story of the Life (Under 400 Words)

*(Strictly things that happened in the simulation on Seed 233, `2180-08-14` to `2181-09-17`; 315 words.)*

Kofi Venkataraman woke at six every morning in Outer Rings Terrace, walked to Ceres Council, worked eight hours for sixty-eight scrip a shift, and walked home. On August 15, 2180, his colleague Mirembe Castellanos vouched the copy Leocadia Nwosu into a clerk's post at Civic Registry. Kofi did not react. Every week his `civic-records` skill ticked up by two points; his `brokerage-and-escrow` skill never moved from 420, and his trust with Mirembe, Chidi Okonkwo, and Adaeze Rao never shifted by a single point.

On September 13, Khan Factor sponsored a 551,700-scrip foundry contest employing 1,226 temporary hands, and 822 founding votes moved into company proxies at Civic Registry. Proxy counts climbed roughly 825 every month until 10,749 votes sat with USNA Finance and Occator Refinery. Occator's cash fell from 450 million to 82 million scrip while water stayed at 12 scrip a tonne. Hiring Hall burned from 280 million to 54 million before stabilizing, yet Chidi Okonkwo still drew 320,434 scrip in profit over the year while Wanjiru's Counter and Emeka Bot Rentals went insolvent and closed.

In January 2181, Ceres ran out of plastics. By February 5, food stocks hit zero. For two weeks nobody ate properly, and Kofi's health fell from 100 to 70 alongside Mirembe, Chidi, Farid Mensah, Adaeze, and port inspector Tomas Vermeer. Food stayed at 3 scrip a meal; Ceres Council sat on 758 million scrip and passed no measure. Skipping sixteen meals saved Kofi forty-eight scrip, making the famine his highest-saving month (`+503` scrip). Naomi Keller, who fell ill on February 6 and took clinic treatment, emerged at 91 health while healthy residents starved.

Kofi's lone recorded life event arrived on July 20, 2181: three days off sick with air at 100 percent. When the 2151 Water Agreement expired on August 14, 2181, water stayed at 12 scrip. Kofi turned 53 with 9,242 scrip saved and zero decisions made.

---

## 3. Three Best Moments & Three Dullest Stretches

### Three Best Moments
1. **2180-08-15 (Seed 233, Day 1) — Nepotism at the Registry:** Mirembe Castellanos (death registrar) vouched Leocadia Nwosu (the copy whose estate petition Mirembe handles) straight into an open seat at `civic-registry` (`50/shift`). Even though Kofi couldn't participate, watching an NPC exploit a social tie to hire a petitioner into her own office felt genuinely like Ceres.
2. **2180-09-13 (Seed 233 & 234, Day 30) — First Monthly Political Pulse:** On Seed 233, `Khan Factor` sponsored a `551,700`-scrip foundry contest (`1,226` temp jobs) on the same day `822` founding votes shifted into USNA Finance / Occator proxies at Civic Registry (Seed 234: `Traore Holdings` sponsored a `640,349`-scrip ring regatta). For one day the station looked like a merchant republic with real patronage targets to rig.
3. **2181-07-10 & 2181-09-08 (Seed 233, Days 330 & 390) — Ruined Shares & Market Churn:** Ruined founding shareholders dumped certificates at fire-sale prices (`2` for `1,440` scrip; `6` for `3,600` scrip), `Emeka Bot Rentals` failed (`2181-07-10`), `Wanjiru's Counter` had already closed (`2181-04-16`), and new solo brokers (`Bekele Broker Desk`) started pulling `5,792` scrip/month. Real economic disruption finally showed up — though far too late and with broken pricing.

### Three Dullest Stretches
1. **2180-08-22 to 2180-09-11 (Seed 233, Weeks 2–4, Days 8–28):** Three straight weeks with **zero events** across 1.5 million people (`EVENT KINDS: {}`). Kofi's money moved like a spreadsheet (`+144`, `+141`, `+146` scrip/week) and `recent_choices` stayed `[]`.
2. **2180-09-19 to 2180-11-11 (Seed 233, Weeks 6–12, Days 36–84):** Seven weeks producing only two world events total (one monthly proxy tally and one 20-part salvage return). Five of those seven weeks had zero events. Meanwhile Kofi, Mirembe, Chidi, Adaeze, Tomas, and Naomi all had `recent_choices=[]` through Day 120.
3. **2180-08-14 to 2180-11-20 on Seed 234 (Weeks 0–14, Days 0–98):** Replaying three months on a second seed produced an almost bit-for-bit clone of Kofi's life (`5,662` vs `5,660` scrip on Day 98, identical `civic-records=448`, identical `0` choices, identical `plastics` cover spike to `5,500,000d` on Day 63). Even the death of an Outer Rings neighbor (`Neha Mwangi`, `2180-11-12`) left Kofi and Mirembe completely untouched.

---

## 4. Weekly Play Log & Decision Audit

Every decision is marked `SUPPORTED` (modeled by the world), `MISSING` (should be possible in this world), or `IMPOSSIBLE` (and rightly so).

### Seed 233 — Six+ Months (`2180-08-14` to `2181-02-19`, Weeks 0–27)

| Week & Date | What Kofi Knows / Pressures | What Kofi Decides (Player) | Marking | What the Simulation Actually Did |
|---|---|---|---|---|
| **W1** `2180-08-21` (D7) | Water cover dropped `18d→14d`; `civic-registry` had 5 seats; Mirembe hired Leocadia; 3 ships left. | (a) Plant an ally in Civic Registry; (b) sound out Chidi on dock sale; (c) ask Adaeze about Occator wear. | (a) `MISSING`, (b) `MISSING`, (c) `MISSING` | Worked 6 shifts, slept. `civic-records 420→422`, wealth `4,200→4,332`, `choices=[]`. |
| **W2** `2180-08-28` (D14) | Council cash fell `600M→577.7M`; `deck-housing` surged `90k→3.99M`; `plastics` cover `866d` yet price rose `18→20`. | (a) Demand a Council closed session on budget bleed; (b) shake down `deck-housing` for regulatory cover. | (a) `MISSING`, (b) `MISSING` | 0 station events. Kofi `4,332→4,476`, `civic-records 424`, `choices=[]`. |
| **W3** `2180-09-04` (D21) | Water cover halved (`9d`), price still `13`; `plastics` `2,549d`; all 6 named ships away. | (a) Borrow from `ceres-credit` to hoard water; (b) buy a water option/forward contract. | (a) `MISSING` (no voluntary individual borrowing/hoarding), (b) `MISSING` | 0 station events. Kofi `4,476→4,617`, `civic-records 426`, `choices=[]`. |
| **W4** `2180-09-11` (D28) | Water cover `7d`, price *dropped* to `12`; `plastics` `7,524d` at `22`; Council down to `555.7M`. | (a) Leak upcoming monthly Council budget action to Chidi/Farid; (b) front-run a water spike. | (a) `MISSING`, (b) `MISSING` | 0 station events. Kofi `4,617→4,763`, `civic-records 428`, `choices=[]`. |
| **W5** `2180-09-18` (D35) | **Monthly tick D30:** `Khan Factor` sponsored `551.7k` foundry contest; `822` votes proxied at Registry; Occator cash dropped `474M→328M`; Council bounced to `634M`; unemployment jumped `90k→111.5k`. | (a) Rig Khan Factor's foundry contest hiring through Chidi's Hiring Hall for a kickback; (b) broker proxy advances with Mirembe for a finder's fee; (c) bribe Khan Factor for patronage. | (a) `MISSING`, (b) `MISSING`, (c) `MISSING` (Houses are invisible to individuals) | Kofi paid `186` for drugs, earned `3` interest (`4,763→4,724`), `choices=[]`. Farid drew `96` scrip. |
| **W6** `2180-09-25` (D42) | Water `12 (4d)`, `plastics` `67,073d`; Hiring Hall cash fell `280M→209M`, wage `54→53`. | (a) Warn Chidi to skim dock tariffs or steer Council contracts to Hiring Hall. | `MISSING` | 0 events. Kofi `4,724→4,865`, `choices=[]`. Chidi's personal wage stayed `54`. |
| **W7** `2180-10-02` (D49) | `plastics` `220,000d`; Hiring Hall `198.8M`; Council `608.3M`. | (a) Offer Farid Mensah inside notice of port lease renewals in exchange for a cut of Claims Exchange. | `MISSING` | 0 events. Kofi `4,865→5,011`, `choices=[]`. |
| **W8** `2180-10-09` (D56) | `plastics` `916,667d`; `civic-registry` lost a clerk (`6→5`). | (a) Place a compromised clerk into Civic Registry's open seat. | `MISSING` | 0 events. Kofi `5,011→5,157`, `choices=[]`. |
| **W9** `2180-10-16` (D63) | **Monthly tick D60:** `1,647` votes proxied; Occator down to `240.7M`, Hiring Hall `172.9M`; `plastics` `5,500,000d` (!); unemployment `118.2k`. | (a) Use Council seat to propose a port-fee rebate for USNA ships in exchange for an offshore bribe; (b) buy a founding share from a distressed family. | (a) `MISSING`, (b) `MISSING` (only `america` / `occator` can buy shares) | Kofi `5,157→5,116` (drugs `186`), `choices=[]`. Farid drew `103`. |
| **W10** `2180-10-23` (D70) | `Second Thought` returned with 20 salvaged parts; `plastics` snapped `5.5M d → 1,911d`; `food` fell `27d→20d`. | (a) Intercept `Second Thought` salvage manifest with Tomas Vermeer to divert unlisted parts. | `MISSING` | Kofi `5,116→5,262`, `choices=[]`. |
| **W11** `2180-10-30` (D77) | `food` `17d`, `plastics` `121d`; Hiring Hall `153.5M`. | (a) Move to `old-company-decks-3` to slash rent and stash illicit startup capital? | `IMPOSSIBLE` for a sitting Outer Rings councillor's cover (and `MISSING` voluntarily; only arrears triggers downgrade) | 0 events. Kofi stayed in Outer Rings, `5,262→5,408`, `choices=[]`. |
| **W12** `2180-11-06` (D84) | `food` `15d`, `plastics` `79d`; `claims-houses` wage cut `72→70`. | (a) Solicit a false asteroid claim survey from Farid Mensah to sell to a Belt newcomer. | `MISSING` | 0 events. Kofi `5,408→5,549`, `choices=[]`. |
| **W13** `2180-11-13` (D91) | **Monthly tick D90:** `2,464` votes proxied; first `36` defaults appear; Occator `179M`, Hiring Hall `130.8M`; Council `747.3M`; `food` `13d`. | (a) Steer Council's `747M` treasury into a no-bid "emergency reserve" contract for a shell firm; (b) skim Council procurement. | (a) `MISSING`, (b) `MISSING` | Kofi `5,549→5,514`, `choices=[]`. |
| **W14** `2180-11-20` (D98) | `food` `11d`, `plastics` `52d`, `parts` `23d`; Hiring Hall `122.5M`. | (a) Quietly resign Council to open a broker desk once savings hit threshold? | `MISSING` (no voluntary launch until `13,000` savings + RNG) | 0 events. Kofi `5,514→5,660`, `choices=[]`. |
| **W15** `2180-11-27` (D105) | `food` `9d`, `plastics` `44d`, `parts` `18d`, `chips` `44d`. | (a) Tip off a ship captain (`Iron Lantern` / `Salt Ledger`) on tightening `parts`/`plastics` to smuggle cargo. | `MISSING` | 0 events. Kofi `5,660→5,801`, `choices=[]`. |
| **W16** `2180-12-04` (D112) | `food` `8d`, `plastics` `37d`, `parts` `14d`. | (a) Corner `parts` or `plastics` via Chidi's dock access while cover drops below 15d. | `MISSING` (no goods inventory/trading for individuals) | 1 ship event. Kofi `5,801→5,947`, `choices=[]`. |
| **W17** `2180-12-11` (D119) | `food` `6d`, `plastics` `30d`, `robots` `27d`; Hiring Hall `99.0M`. | (a) Demand a bribe from `ceres-vats` to authorize an emergency Mars food charter. | `MISSING` | 0 events. Kofi `5,947→6,093`, `choices=[]`. |
| **W18** `2180-12-18` (D126) | **Monthly tick D120:** `3,290` votes proxied; `91` defaults; `food` **`4d`**, `plastics` `23d`, `chips` `23d`, `robots` `20d`; Council `803.3M`; Occator `146.8M`; Hiring Hall `84.8M`. | (a) With Council sitting on `803M` and food at 4 days, declare emergency ration cards and skim 10% to the black market; (b) buy physical food stocks for resale. | (a) `MISSING`, (b) `MISSING` | Kofi `6,093→6,054`, `choices=[]`. Farid drew `114`. |
| **W19** `2180-12-25` (D133) | `Second Thought` salvaged 35 parts; Chidi, Adaeze, Tomas, Naomi hit skill `200` milestones. `plastics` `16d`, `chips` `16d`. | (a) Cultivate newly skilled port inspector Tomas Vermeer (bribe or blackmail before he notices dock discrepancies). | `MISSING` (cannot initiate ties, bribes, or favors) | Kofi `6,054→6,200`, `choices=[]`. |
| **W20** `2181-01-01` (D140) | `plastics` **`9d`**, `chips` **`9d`**, `parts` `13d`, `food` `11d`; Hiring Hall `93.4M`. | (a) Short `ceres-vats` or `repair-yard` before plastics/chips stock out; (b) leak shortage to Earth broker. | (a) `MISSING` (no securities/equity trading), (b) `MISSING` | 0 events. Kofi `6,200→6,346`, `choices=[]`. |
| **W21** `2181-01-08` (D147) | `plastics` **`2d`**, `chips` **`2d`**, `food` `9d`. | (a) Stockpile 30 days of personal food & bribes before the vats stall. | `MISSING` (individuals cannot store food) | 0 events. Kofi `6,346→6,487`, `choices=[]`. |
| **W22** `2181-01-15` (D154) | **Monthly tick D150:** `plastics` **`0d`** (price *drops* `22→21`!); `4,117` votes proxied; `138` defaults; Occator `127.1M`, Hiring Hall `78.0M`. | (a) Profiteer on vat-lining plastics black market; (b) charge `ceres-vats` for emergency berth priority. | (a) `MISSING`, (b) `MISSING` | Kofi `6,487→6,453`, `choices=[]`. Farid drew `120`. |
| **W23** `2181-01-22` (D161) | `plastics` **`0d`** (price drops again `21→20`!), `food` `7d`, `robots` `13d`. | (a) Warn Mirembe and Chidi to pull cash/food; arrange off-manifest cargo on `Patient Margin` (docked). | `MISSING` | 0 events. Kofi `6,453→6,599`, `choices=[]`. |
| **W24** `2181-01-29` (D168) | `plastics` **`0d`**, `food` **`3d`**, `robots` `6d`; Hiring Hall `65.2M`. | (a) Force a Council emergency vote to release `755M` treasury into food imports (and take a 5% broker cut). | `MISSING` | 0 events. Kofi `6,599→6,740`, `choices=[]`. |
| **W25** `2181-02-05` (D175) | **FAMINE STARTS:** `food` **`0d`** (price still `3`!), `plastics` **`0d`**. Everyone's health drops `100→91`. | (a) Sell hoarded food at `15–30` scrip/meal; (b) use Outer Rings rank to bypass ration queues; (c) blame a rival House in Council. | (a) `MISSING`, (b) `MISSING`, (c) `MISSING` | 0 events! Kofi starved down to `91` health and saved `+164` scrip (`6,740→6,904`) because he spent less on food! `choices=[]`. |
| **W26** `2181-02-12` (D182) | **FAMINE WEEK 2:** `food` **`0d`** (still `3` scrip!), `4,947` votes proxied; `177` defaults; health crashes to **`70`**. Naomi fell sick D176 and has **`91`** health! | (a) Check into Spinning Ward Clinic to exploit clinic healing during famine; (b) sell a berth/dock to an Earth emergency freighter. | (a) `MISSING` (no voluntary clinic admission; illness is RNG), (b) `MISSING` | Only 1 `votes` event. Kofi starved to `70` health, wealth `6,913`, `choices=[]`. Council sat on `758.3M` and did nothing. |
| **W27** `2181-02-19` (D189) | Mars plastics/food arrive (`plastics` `48d`, `food` `4d`); health recovers `70→73`; Hiring Hall down to `53.6M` (`wage 48`), Occator `114.9M` (`wage 80`). | (a) Cover up Council's failure during the two-week famine by altering registry/clinic mortality records with Mirembe; (b) accept that no one noticed anyway. | (a) `MISSING`, (b) `SUPPORTED` (zero political memory or consequence!) | 1 ship event. Kofi ended 6+ months at `7,060` scrip (`2,430` cash + `4,630` dep), `civic-records 474`, `choices=[]`. |

*Note on `IMPOSSIBLE` decisions:* Trying to print scrip out of thin air, teleport physical cargo across the Belt without transit time, or run an unlicensed air plant without parts/power are all rightly `IMPOSSIBLE` under the simulation's SFC and mass-balance invariants (which actually held cleanly throughout).

### Seed 234 — Three+ Months (`2180-08-14` to `2180-11-20`, Weeks 0–14)
Living 14 weeks on Seed 234 tested whether a different random seed produces different openings, pressures, or opportunities for a corrupt official:
- **W1–W4 (`2180-08-21` to `2180-09-11`):** Practically identical to Seed 233. `Leocadia Nwosu` was hired at Civic Registry on Day 1 *without* Mirembe vouching and did not fall ill. `water` dropped `18d→7d` (`14→12`), `plastics` spiked to `7,524d` (`18→22`). Kofi's wealth on Day 28 was `4,765` vs `4,763` on Seed 233 (`+2` scrip). All crooked moves (`MISSING`) remained unavailable.
- **W5 (`2180-09-18`, D35):** Monthly tick differed slightly: `Traore Holdings` sponsored a `640,349`-scrip **ring regatta** (`1,423` temp jobs) in Middle Rings Plaza instead of Khan Factor's foundry contest; `822` votes proxied (`16,164` serious direct vs `16,270`). Trying to rig the regatta's betting/staffing through Chidi: `MISSING`.
- **W6–W12 (`2180-09-25` to `2180-11-06`):** Exact same 7-week drought: `plastics` hit the exact same `5,500,000d` peak on Day 63 (`2180-10-16`), `Second Thought` returned with `23` salvaged parts on `2180-10-11`, `votes` rose to `1,647` on `2180-10-13`, and 5 of 7 weeks had **zero events**. Kofi stayed at `choices=[]`, frozen ties `[20, 35, 10]`.
- **W13–W14 (`2180-11-13` to `2180-11-20`, D91–D98):** On `2180-11-12`, an Outer Rings Terrace resident died (`Neha Mwangi died; household lease passed to Kemi Abbas`, `EVT[10]`) alongside `2,465` proxied votes and `36` defaults. Trying to bribe Mirembe Castellanos to backdate Neha Mwangi's death certificate or contest the Outer Rings lease transfer: `MISSING`. On Day 98, Kofi's total wealth was **`5,662`** (vs **`5,660`** on Seed 233 — a **0.035% difference** after 98 days on a different seed), `civic-records=448`, `choices=[]`.

---

## 5. Faults (Most Serious First)

### Fault 1 (Critical): Plastics EWMA Decay Causes a 2-Week Station-Wide Famine with Food Frozen at `3` Scrip and Zero Events
- **Seeds & Dates:** Seed `233`: `2180-08-21` to `2181-02-19` (plastics `0d` on `2181-01-15..2181-02-05`; food `0d` on `2181-02-05` & `2181-02-12`). Seed `234`: identical plastics decay through `2180-11-20` (`5,500,000d` cover on `2180-10-16`).
- **Exact Numbers:**
  - `food` opens with `270,000,000` meals (`100d` cover vs `target_days=16`). `ceres-vats` sets `f_target=0` for ~60 days, consuming `0` plastics.
  - `plastics.used_per_day` decays via `(used * 6 + 0) // 7` (`engine.py:4769`) from `55,000` down to `1`, making cover explode: `100d` (D0) → `866d` (D14) → `7,524d` (D28) → `67,073d` (D42) → `916,667d` (D56) → **`5,500,000d` (D63)** while price *rises* `18→24`.
  - `_run_imports` halts Mars plastics orders (75–105d transit). When vats restart (~D65), they burn the entire stockpile before Mars cargo arrives: `plastics` hits `0d` on D154 (`2181-01-15`), cutting vat food to 55%.
  - `food` hits **`0d`** on D175 (`2181-02-05`) and stays **`0d`** through D182 (`2181-02-12`). Every healthy individual's health plunges **`100 → 70`**.
  - Yet `food` price stays **`3` scrip** (below its `4` base price!) because `_update_prices` (`engine.py:4777`) defines `effective_stock = g.stock + g.in_transit_in` — counting **`98,640,360` meals still on ships from Mars** as available shelf stock! Zero famine, price, or Council events fire, and `tools.watch odd` reports nothing about it.
- **Reproduce:**
  ```python
  from methuselah.society.api import Station
  s = Station.new(233, 5000)
  s.advance(63 * 1440)  # plastics stock=5,500,000, used_per_day=1 -> 5,500,000d cover
  s.advance(119 * 1440) # Day 182 (2181-02-12): food stock=0, price=3, kofi health=70
  ```

### Fault 2 (Critical): Dead `op_reserve` Guard Strips `occator-refinery`, and Water Agreement Expiry Does Nothing
- **Seed & Dates:** Seed `233`, `2180-09-13` through `2181-09-17` (expiry on `2181-08-14`, Day 365).
- **Exact Numbers:**
  - In `methuselah/society/engine.py:2897`, `e.revenue_month = e.cost_month = 0` executes **27 lines before** line `2924` reads `op_reserve = max(e.staff * e.wage * reserve_days, (e.cost_month * 3) // 2)`. Because `e.cost_month` is always `0` on line 2924, the operating-expense reserve protection for capital-intensive low-headcount plants (`occator-refinery`, 4,513 staff) is dead code. `occator-refinery` cash drops **`450,000,000 → 82,318,046`** by Day 336.
  - Meanwhile, `_update_prices` (`engine.py:4780`) multiplies `water` `used_per_day` (`635,096`) by `0.30` (`190,528`), putting `2,436,454` t (`3.8d` gross cover) inside the `[0.85, 1.15]` markup deadband (`markup_bps=1170`, `unit_cost=11`, price **`12`**).
  - Because `water_contract_price` is also `12` (`calibration_v2.json`), when `EVT[44]` announces *"The 2151 Water Agreement expired; American buyers now face market water prices"* on `2181-08-14`, water stays **`12`** (`D364: 12`, `D371: 12`, `D378: 12`, `D392: 12`, `D399: 12`) — the marquee geopolitical event of Year 1 has **zero price effect**.
- **Reproduce:** Run `Station.new(233, 5000)`, advance `364*1440` then `35*1440`; inspect `goods['water']` (`price=12` before and after Day 365) and `employers['occator-refinery']['cash']`. Inspect `methuselah/society/engine.py:2897` vs `:2924`.

### Fault 3 (High): `council-patronage` Proxy Weighting Is Dead Code, and USNA Finance Proxy Advances Pay Shareholders Twice
- **Seed & Dates:** Seed `233` & `234`, every monthly tick from `2180-09-13` (Day 30) onward.
- **Exact Numbers:**
  - `engine.py:4183` weights corporate patronage contracts by `self.shares.vote_tally().get("by_proxy", {}).get(fid, 0) // 500`, but `ShareRegistry.vote_tally()` (`shares.py:264`) names the key **`"proxies"`**, not `"by_proxy"`. Proxy counts (`usna-finance: 3,414`, `occator-refinery: 2,359` on Day 210) are silently ignored; weights are always `[1, 1, 1, 1, 1]`.
  - When checked-out families sign proxies to `usna-finance` (`engine.py:4345`), America transfers cash (`proxy-advance`). Yet when royalties and Council share grants pay out (`engine.py:2865, 4144, 4189`), `not self.employers[r.proxy].is_bank` excludes `usna-finance` and sends the payout back to `r.holder`. Checked-out families collect America's advance **and** keep 100% of their water royalties and civic dividends.
- **Reproduce:** Inspect `methuselah/society/shares.py:264` vs `methuselah/society/engine.py:4183` and `engine.py:2865,4144,4189,4345`; run Seed `233` to Day 210 and check `sim.shares.vote_tally()`.

### Fault 4 (High): Founding Shares Sell for `600–720` Scrip When Ruined (50× Below Collateral Value)
- **Seed & Dates:** Seed `233`, `2181-07-10` (Day 330, `EVT[30]`) and `2181-09-08` (Day 390, `EVT[46]`, `EVT[47]`).
- **Exact Numbers:**
  - `EVT[30]`: *"Ruined shareholders sold 2 founding certificate(s) for 1,440 scrip"* (**`720`/share**).
  - `EVT[46]` & `EVT[47]`: *"Ruined shareholders sold 3 founding certificate(s) for 1,800 scrip"* (each — **`600`/share**, less than 9 days of Kofi's Council wages!).
  - Cause: `engine.py:4350` prices ruined shares at `sale_p = max(500, adv_per_share * 3)` where `adv_per_share = max(60, last_water_royalty_per_share * 10)`. Because Occator's water royalty dipped to ~`20–24` scrip/share, shares priced at `600–720` scrip despite earning `~32,500/yr` in firm/bank dividends and carrying `30,000 scrip/share` European collateral borrowing value (`engine.py:3245`). Only `america` or `occator-refinery` can buy them.
- **Reproduce:** Run `Station.new(233, 5000)` to `392 * 1440` and inspect `events_since(0, 100)` for `kind == "share"`.

### Fault 5 (High): Zero Corruption, Enforcement, or Political Life for Council Members — and Invisible Leading Houses
- **Seeds & Dates:** Seed `233` (`2180-08-14` to `2181-09-17`, Days 0–399) and Seed `234` (`2180-08-14` to `2180-11-20`, Days 0–98).
- **Exact Numbers:**
  - Across **189 days** on Seed 233, Kofi Venkataraman logged **`0` choices** (`recent_choices=[]`), **`0` trust changes** (`[20, 35, 10]`), and across **399 days** logged only **1 event** (3 days sick on Day 340, `2181-07-20`). Mirembe Castellanos logged `0` choices in 189 days.
  - Across **189 days** and 1.5M people on Seed 233, only **15 total station events** fired; **18 of 27 weeks had zero events**.
  - The 60 Leading Houses hold **`381,993,250` scrip** (Day 210) and sponsor public contests (`Khan Factor`, `Traore Holdings`, `Ortega Kin`, `Boateng Factor`, `Lin Kin`), yet they do not appear anywhere in `Station.snapshot()` or `Station.person()` and have zero ties to any resident.
  - `grep` across `methuselah/society/` confirms zero bribery, smuggling, contraband, black market, insider trade, audit, police, or enforcement code exists.
- **Reproduce:** Run `Station.new(233, 5000)`, advance `189 * 1440`, inspect `s.person("kofi-venkataraman")` and `list(s.snapshot().keys())`.

### Fault 6 (Medium): Falling Ill During a Famine Heals You Faster Than Starving Hurts You
- **Seed & Dates:** Seed `233`, `2181-02-06` to `2181-02-19` (Days 176–189).
- **Exact Numbers:** On Day 176 (during the `food=0d` famine), `naomi-keller` fell ill for 4 days (`-22` hp). Clinic care in `_run_residents_day` (`engine.py:2507`) grants **`+12` hp/day** while missed meals (`engine.py:2557`) subtract **`-3` hp/day**, netting **`+9` hp/day**. On Day 182 (`2181-02-12`), Naomi stood at **`91` health** (and `94` on Day 189), while healthy Kofi, Mirembe, Chidi, Farid, Adaeze, Tomas, and Leocadia all starved down to **`70` health** (`73` on Day 189).
- **Reproduce:** Run `Station.new(233, 5000)` to `182 * 1440`; compare `s.person("naomi-keller")["health"]` (`91`) vs `s.person("kofi-venkataraman")["health"]` (`70`).

### Fault 7 (Medium): Promoted Individuals Skip Urban Spending & Employer Wage Changes
- **Seeds & Dates:** Seed `233`, `2180-08-14` to `2181-02-19` (Days 0–189).
- **Exact Numbers:**
  - Individuals in `_run_residents_day` pay **`0` `hh-service`** (retail, transit, comms, culture, academy, finance, clinic visits), **`0` basic `medicine`**, and **`0` dependent support**, whereas cohorts pay all three (`_run_v2_cohorts_day`).
  - Employer wage changes (`occator-refinery` `74→80`, `hiring-hall` `54→48`) never propagate to existing individual employees (`adaeze-rao` stayed `74`, `chidi-okonkwo` stayed `54`).
- **Reproduce:** Run `Station.new(233, 5000)` to `189 * 1440`; compare `s.person("adaeze-rao")["wage"]` (`74`) with `employers["occator-refinery"]["wage"]` (`80`), and `s.person("chidi-okonkwo")["wage"]` (`54`) with `employers["hiring-hall"]["wage"]` (`48`).

### Fault 8 (Medium): Banks Permanently Advertise Unfillable Jobs & Seeds 233/234 Barely Diverge for Individuals
- **Seeds & Dates:** Seeds `233` & `234`, Days 0–189.
- **Exact Numbers:** `ceres-credit` (`openings=17`) and `usna-finance` (`openings=16`) stay at **`staff=0`** forever because `not e.is_bank` blocks all hiring (`engine.py:4549, 2497, 2782`), even with `126,511` unemployed residents (`tools.watch odd` flags both). On Day 98 (`2180-11-20`), Kofi's total wealth is `5,660` on Seed 233 vs `5,662` on Seed 234 (a `2`-scrip spread across 98 days).
- **Reproduce:** Run `Station.new(233, 5000)` and `Station.new(234, 5000)` for `98 * 1440`; compare `kofi-venkataraman` and bank `staff`/`openings`.

---

## 6. MISSING Choices (Ranked by Impact on This Life)

1. **Bribes, Favors, and Secret Deals Ledger (with Named Counterparties):** Kofi needs to be able to propose and accept off-book deals — e.g., backing a berth sale to an Earth company, steering a Council contract, or trading a vote with a named Leading House (`Khan Factor`, `Traore Holdings`) — creating a traceable favor/cash trail that can be exposed.
2. **Audit, Inspection, and Scandal Counterplay (What Catches You):** Port inspectors (`Tomas Vermeer`), Council auditors, rival Houses, and whistleblowers (`Adaeze Rao`) need real inspection actions that cross-check manifests, registry dates, and unexplained personal wealth against official wages — risking fines, removal from Council, trust collapse, or arrest/expulsion.
3. **Rigging Contracts, Contests, and Proxy Votes:** When a House sponsors a `551k–1.89M`-scrip contest or Council awards contracts/tax shifts, a corrupt official or fixer (`Kofi` + `Chidi`) should be able to steer hiring, skim procurement, or broker proxy advances at `civic-registry` — with visible quality/cost degradation that can trigger complaints or audits.
4. **Black Market, Hoarding, and Smuggling Physical Goods:** Individuals and fixers cannot hold or trade goods (`water`, `food`, `plastics`, `parts`, `drugs`). When `plastics` hit `2d` on `2181-01-08` or `Second Thought` landed salvage, a smuggler/fixer should be able to buy, stash, divert off-manifest cargo on docked ships (`Iron Lantern`, `Patient Margin`), and sell at black-market scarcity prices — risking seizure by Port Office.
5. **Falsifying Civic Records & False Claim Surveys:** Mirembe (`civic-registry`) and Farid (`claims-exchange`) exist in the lore specifically for forged death dates/estates (e.g., `Neha Mwangi`'s Outer Rings lease on Seed 234) and misrepresented expiring asteroid claims. Making registry entries and asteroid claims stateful objects that can be forged — and later audited when an heir or buyer challenges them — would turn Kofi's exact social graph into a playable crime ring.
6. **Buying, Pledging, and Trading Founding Shares & Firm Equity:** Individuals cannot bid on ruined founding shares, buy a House's debt, or trade stakes in employers (even though `Petra Solis` and `Chidi Okonkwo` start with `1%` monopoly stakes).
7. **Insider Trading & Information Brokerage:** Kofi sits on Council and knows Adaeze at Occator; he should be able to learn non-public information (imminent tax hikes, Occator cash crunch, ship cargo delays) ahead of public announcements and sell tips or position capital before the market moves.
8. **Council Seat Politics & Motions:** Kofi has zero Council actions. He should be able to sponsor motions (berth leases, emergency food charters, Air Right levies, proxy-rule disputes like the Duty Clause), trade votes with Houses, and face recall or re-election pressure.

---

## 7. Legal vs. Crooked Power Session & Exploits Found

Per Kash's rule (what a capable player AI would do right now, legally and crookedly, and where counterplay is missing):

### Smartest Legal Route Today
1. **Work a `72–74/day` post while squatting in a `3/day` Company Decks bunk:** Because individuals pay zero `hh-service`, zero basic medicine, and zero dependent support, an individual in `claims-houses`, `repair-yard`, or `ceres-power` living in `old-company-decks-3` (`90/mo` rent) nets `~1,000–1,150/mo` risk-free (confirmed on Seed 233 Day 399: `res-1782 Petra Kulkarni` reached `17,637` net worth and `90/shift` wage purely via promotions; 11 of the top 20 richest residents live in `old-company-decks-3`!).
2. **Exploit 1 — The 1-Person B2B Retainer Printing Press (`643%` Annualized ROI, Zero Counterplay):**
   - *Steps:* Save `13,000` scrip (reachable in ~11 months on the Decks bunk route). Launch a 1-person `claims` (`Broker Desk`), `salvage` (`Salvage Skiff`), or `shipping` venture (`10,800` startup capital, `50–56/day` wage, `28/day` overhead = `2,296/month` cost).
   - *Result:* `port-office`, `repair-yard`, and `occator-refinery` pay fixed daily B2B `service-fee` retainers (`2,200–3,200/day`) routed via `_route_local_spending` (`engine.py:4198`). A 1-staff `claims` desk hits its `320/day` cap immediately (`9,600/month` revenue) regardless of clients or reputation, yielding **`~5,700/month` pure owner draw** (a **53% monthly ROI**!).
   - *Observed live on Seed 233:* `res-0936 Priya Bekele` opened `Bekele Broker Desk` (`venture-1`) on Day 330 (`2181-07-10`) for `10,800` scrip and drew **`5,792` scrip** on Day 360 and **`5,680` scrip** on Day 390 — recouping 106% of startup capital in 60 days while `Wanjiru's Counter` and `Emeka Bot Rentals` (retail `food`/`bots` without fixed B2B retainers) went bankrupt.
3. **Exploit 2 — 1% Monopoly Operator Stake (`$5.26M` in 13 Months):**
   - *Steps:* Start as (or acquire a 1% stake in) `repair-yard` (`Petra Solis`) or `hiring-hall` (`Chidi Okonkwo`) while keeping personal rent at `3–7/day`.
   - *Observed live on Seed 233 Day 399:* `petra-solis` reached **`5,261,057` scrip** (`579,740` in a single month on Day 330) while still living in `old-company-decks-3` (`90/mo` rent); `chidi-okonkwo` reached **`308,970` scrip** (`218,279` on Day 390) despite `hiring-hall` losing money for 9 straight months. No board, shareholder, or luxury/political obligation checks them.

### Smartest Crooked Route & Mechanical Exploits
Because crime, bribery, and smuggling do not exist yet, a crooked player AI today exploits the rule loopholes directly:
4. **Exploit 3 — 50× Ruined-Share / European-Collateral Arbitrage (`600 scrip → 30,000 scrip`):**
   - *Steps:* Wait for water royalties to sag (Months 11–13 on Seed 233), buy ruined founding shares at `max(500, 30 * last_water_royalty)` = **`600–720` scrip/share** (`engine.py:4350`, proven `EVT[30]/[46]/[47]`). Immediately pledge each certificate to Europe for up to **`30,000` scrip/share** (`engine.py:3245`) while collecting **`~32,500/year`** in firm/bank dividends (`5,400%` annual yield) plus permanent Council votes.
   - *Counterplay:* None. There is no auction, no reserve price tied to total share yield, and no anti-predatory check.
5. **Exploit 4 — USNA Proxy-Advance Double-Dip (Free Money From America):**
   - *Steps:* As a checked-out shareholder, sign your vote proxy to `usna-finance` (`engine.py:4345`) to receive America's cash advance (`proxy-advance`).
   - *Result:* Because `engine.py:2865, 4144, 4189` skip payees with `is_bank == True`, `usna-finance` never receives the repayment out of water royalties or Council share grants — the shareholder pockets America's advance **and** keeps 100% of subsequent payouts. Zero penalty or clawback.
6. **Exploit 5 — Famine Clinic Shelter:**
   - *Steps:* During any food stockout (`food=0d`), get admitted to `clinic-spinning-ward` (`25/day`) instead of working.
   - *Result:* Clinic healing (`+12` hp/day) overwhelms starvation (`-3` hp/day) for `+9` hp/day net, letting sick residents finish a famine at `91–94` health while healthy workers starve to `70` (proven by `naomi-keller`, Seed 233, `2181-02-12`).
7. **Exploit 6 — Structural Zero-Counterplay Corruption:** If player controls are added on top of the current engine without an enforcement/audit layer, a player AI controlling a Council member, registrar, or broker can extract unlimited bribes/skims with **zero detection probability**, because neither `ceres-council`, `port-office`, `civic-registry`, nor the 60 Houses track compliance, wealth anomalies, or scandal.

---

## 8. Budget Check (Kofi Venkataraman, Seed 233)

Exact scrip-for-scrip monthly income and spending recorded from `Simulation._transfer` on Seed 233 (`2180-08-14` to `2181-03-12`):

| Month (30d) | Payroll (shifts) | Dep. Int. | Total In | Income Tax | Rent (Outer) | Food (meals) | Long-Life Drugs | Power + Water | Total Out | Net Saved |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **M1** (D1–30, `2180-09-13`) | 1,768 (26) | 3 | **1,771** | 364 | 540 | 194 (60) | 186 | 23 + 30 | **1,337** | **+434** |
| **M2** (D31–60, `2180-10-13`) | 1,768 (26) | 4 | **1,772** | 364 | 540 | 180 (60) | 186 | 21 + 30 | **1,321** | **+451** |
| **M3** (D61–90, `2180-11-12`) | 1,700 (25) | 5 | **1,705** | 350 | 540 | 180 (60) | 186 | 20 + 30 | **1,306** | **+399** |
| **M4** (D91–120, `2180-12-12`) | 1,768 (26) | 6 | **1,774** | 364 | 540 | 180 (60) | 186 | 20 + 30 | **1,320** | **+454** |
| **M5** (D121–150, `2181-01-11`) | 1,768 (26) | 6 | **1,774** | 364 | 540 | 180 (60) | 186 | 20 + 30 | **1,320** | **+454** |
| **M6** (D151–180, `2181-02-10`, *famine*) | 1,768 (26) | 7 | **1,775** | 364 | 540 | **132 (44)** | 186 | 20 + 30 | **1,272** | **+503** |
| **M7** (D181–210, `2181-03-12`) | 1,700 (25) | 8 | **1,708** | 350 | 540 | 190 (54) | 186 | 20 + 30 | **1,316** | **+392** |

### Do I Believe This Budget? **No.**
1. **Promoted individuals don't live in the same economy as cohorts:** Kofi spends **`0` scrip/month** on retail, transit, comms, culture, education, brokerage/escrow, clinic visits, basic European medicine, or dependents — expenses that take `~520–1,000/month` out of cohort earners. That phantom exemption is why he saves `25%` of his paycheck every month.
2. **Outer Rings Terrace rent (`540/month` = `18/day`) is far too cheap for a solo luxury flat:** `calibration_v2.json` divided ring rents by ~2.5× to model per-capita shares of a multi-person household, then charged the exact same `18/day` to a solo Council member living in Ceres's prestige high-gravity ring.
3. **Long-life drugs (`186/month` = `2,232/year`) contradict the core premise of Methuselah:** `docs/history.md` and `docs/economy.md` specify *"crazy prices"* for American long-life treatments that force even founding families to borrow against their shares. At `10.5%` of a clerk's gross salary, eternal life is cheaper than a mid-ring room.
4. **Zero financial motive for corruption:** Because an honest clerk's wage covers Outer Rings rent, food, utilities, and eternal life with `+450/month` left over, Kofi has zero economic pressure to take a bribe or sell a dock.
5. **Starving is profitable:** In Month 6 (the station-wide famine), Kofi's net savings *peaked* at `+503` scrip because 16 missed meals saved him `48` scrip while food stayed at `3` scrip.

---

## 9. One Change I Would Make First

**Build a stateful Patronage, Records & Audit Loop tying public offices (`ceres-council`, `civic-registry`, `port-office`) to the 60 Leading Houses and individual actors — and expose the Houses in `Station.snapshot()`.**

Specifically: represent Council contracts, berth leases, registry filings (deaths/proxies/shares), and House contests as concrete records with a named approving official, a price/terms field, and a **periodic audit/inspection check** run by `port-office` / `civic-registry` / rival Houses that flags anomalous terms, backdated records, or unexplained jumps in an official's personal wealth (`money + deposit` vs. declared salary).

*Why this change first:* Fixing the plastics/food in-transit pricing bug (`Fault 1`) and the dead `op_reserve` line (`Fault 2`) are trivial afternoon bugfixes you should land immediately, but neither makes the crook role playable. Right now Ceres has a rich merchant-republic lore of venal councillors, bribed registrars, rigged contests, and compromised dock brokers — and zero simulation layer where an official's signature, a fixer's cut, or an inspector's suspicion actually exists. Adding stateful records plus an audit/discrepancy check simultaneously gives Kofi, Mirembe, Chidi, Farid, and Tomas real verbs, real motives, and real counterplay that a capable player AI cannot trivially farm.
