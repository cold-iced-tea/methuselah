# Playtest: Bored Heir (Aged ~30)

**Role:** A bored heir aged about 30 whose parent may live another 200 years. No power, an allowance, and time.  
**Seeds:** 223 (27 weekly steps, `2180-08-14` to `2181-02-19`) and 224 (14 weekly steps, `2180-08-14` to `2180-11-20`), `5,000` individuals + cohorts (`1,500,000` residents).  
**Method:** First play run purely via `Station.new(seed, 5000)`, `advance`, `snapshot`, `person`, `events_since`, and `python3 -m tools.watch`. Engine code (`methuselah/society/`) was read only after both runs finished.

---

## 1. Character Chosen & How They Fall Short

**There is no heir, no allowance, no founding shareholder, and no long-lived parent anywhere in the 5,000 individuals exposed by `Station.person()` or `tools.watch`.**

On day 0, the richest individual in a 1.5-million-person city on seed 223 is Mansa Diallo (`res-3781`, age 23, `4,518` scrip). All 60,000 founding shares sit either inside anonymous `cohort:` buckets (`48,000` shares) or inside the 60 aggregate Leading Houses (`house-01`..`house-60`, `12,000` shares), none of which appear in `Station.person()` or `snapshot()`. Every `games` and `votes` event carries `people: []`. The only two parent-child pairs in the entire API are written characters: `tunde-bhatt`/`meera-bhatt` (19/47, Old Company Decks, no money) and `naomi-keller`/`leocadia-nwosu` (22/41, Middle Rings, copy-law pair where Naomi starts at `1,140` scrip with no inherited estate and switches to `Ceres Solar & Fusion` for `74/shift` on day 68, while Leocadia gets hired at `Civic Registry` on day 1 for `50/shift`).

**Nearest playable matches chosen:**

- **Seed 223 — Neha Patel (`res-0402`):** age 30, `outer-rings-terrace` (luxury ring), unemployed (`employer: null`, `seeking: true`), `money: 1,491`, `deposit: 2,872` (`4,363` total, `debt: 0`), `bank_id: usna-finance`, `health: 100`, `drug_coverage: 1.0`, `ambition: steady-living`, `skills: {hull-and-seals: 194}`, `ties: [{to: res-0411 (Ife Sen, age 28, ceres-council), kind: sibling, trust: 48}]`.
  - *Falls short:* No shares, no allowance, no parent, no house affiliation, no social standing, and her savings bleed ~`758/mo` until she takes a welding shift.
- **Seed 224 — Oskar Siddiqui (`res-1649`):** age 29, `outer-rings-terrace`, unemployed (`seeking: true`), `money: 1,569`, `deposit: 2,884` (`4,453` total, `debt: 0`), `bank_id: ceres-credit`, `health: 89`, `drug_coverage: 1.0`, `ambition: save-for-berth`, `skills: {station-stewardship: 292}`, `ties: [{to: res-1689 (Farhan Mansour, age 44, ceres-academy), kind: sibling, trust: 48}]`.
  - *Falls short:* Same missing share/allowance/parent/house layer.
- **Shadow-layer benchmark (inspected after first play):** `Seko Estate` (`house-01`, seed 223), head `Soren Seko` (age 75, `heirs: 4`, `elder_grip: 0.601`, `miserliness: 0.978`, `shares: 200`, `cash: 1,140,000`, `deposit: 2,720,000`, `debt: 1,000,000`), and `petra-solis` (44, `old-company-decks-3`, `1%` owner of `repair-yard`).

---

## 2. The Story of the Life (Seed 223, 219 words)

Neha Patel turned thirty on Outer Rings Terrace with 4,363 scrip, no job, no debt, and a younger sibling, Ife Sen, who worked at Ceres Council and did not list Neha back. For thirty-three days she lived off her cash—rent, two cheap vat meals a day, power, water—watching her balance slide to 3,513 while the station stood still. On 13 September, two old houses she had no link to threw foundry contests, and 837 founding votes slipped into proxies. Three days later Neha took a shift at Dockside Repair Yard for 73 scrip a day. Four days after that, Linnea Diallo guided her past 200 in Hull & Seal Fitting.

Then nothing happened for five months.

Every week Neha earned 438 scrip, paid tax, rent, vat food, power, and water, and banked 170. Her skill climbed from 202 to 332 with no raise, no promotion, and no night out. She never attended a bazaar or harvest supper. Her sibling fell sick twice and enrolled in evening law study. Her savings reached 7,226 scrip, and her health slipped to 94 on 19 February. Five blocks away in the bunks of Deck 3, a welder named Petra Solis drew 4.8 million scrip from the same repair yard and never moved out.

---

## 3. Weekly Play Log

### Seed 223 — Neha Patel (`res-0402`), 6 Months (`2180-08-14` → `2181-02-19`)

Decision tags: `SUPPORTED` (modeled), `MISSING` (should exist), `IMPOSSIBLE` (rightly impossible).

| Wk | End Date | What She Knows / Presses on Her | My Decision (Tag) | What the Sim Did & Exact State |
|---|---|---|---|---|
| 01 | `2180-08-21` | `4,363` scrip, no job, no parent/allowance, `Patient Margin`/`Second Thought`/`Iron Lantern` sailed. `food=3`, `water=13`. | Demand family allowance / ask sibling Ife for council intro (`MISSING`). | Drained `-192`. `money=1,299`, `dep=2,872`, `net=4,171`. No events after day 5. |
| 02 | `2180-08-28` | Cash down `370` in 2 wks. Zero city events. | Petition a founding house for patronage/sponsorship (`MISSING`). | Drained `-178`. `net=3,993`. Zero events. |
| 03 | `2180-09-04` | Halfway through month 1, still idle, no friends/clubs. | Throw a dinner or visit Wanjiru's Counter (`MISSING`). | Drained `-186`. `net=3,807`. Zero events. |
| 04 | `2180-09-11` | `net=3,629`, down `734` in 28d. Still no work or social turn. | Hold out as a gentleman/lady of leisure using credit (`MISSING` — no lifestyle borrowing). | Drained `-178`. `net=3,629`. Zero events. |
| 05 | `2180-09-18` | `2180-09-13`: Dlamini Estate (`794,249`) & Begum House (`939,600`) threw foundry contests; proxies `0→837`; unemp spiked `90,153→109,719` (`+19,566`) with no explanation. | Attend Dlamini/Begum contest to network (`MISSING`). Else take Repair Yard job (`SUPPORTED`). | Hired day 33 (`2180-09-16`) at `Dockside Repair Yard`, `73/shift`. `net=3,513` (`-116`). |
| 06 | `2180-09-25` | Working 6 shifts/wk; mentor Linnea Diallo nearby. | Train skill at work (`SUPPORTED`). | Day 37: hit `200` in `hull-and-seals` (`202`). `net=3,678` (`+165`). Zero events. |
| 07 | `2180-10-02` | Steady `+170/wk`. Nothing else on station. | Invest surplus `1,000` in a venture or rival house (`MISSING`). | `net=3,848` (`+170`), `sk=210`. Zero events. |
| 08 | `2180-10-09` | Steady `+170/wk`. Still no friends/rivals met. | Buy a founding share or proxy (`MISSING` for non-cohort individual). | `net=4,018` (`+170`), `sk=218`. Zero events. |
| 09 | `2180-10-16` | `2180-10-13`: Adeyemi Factor winter bazaar (`900,900`); proxies `837→1,681`; unemp `109,560→114,592`. | Use bazaar to meet Adeyemi patrons (`MISSING`). | `net=4,187` (`+169`), `sk=226`. |
| 10 | `2180-10-23` | `median_savings` jumped `1,194→1,236`. No news. | Spend surplus on luxury goods/wine/lettuce (`MISSING` below `15,000` wealth). | `net=4,357` (`+170`), `sk=233`. Zero events. |
| 11 | `2180-10-30` | Completely flat routine. | Challenge a parent/elder's hold on money (`MISSING`). | `net=4,527` (`+170`), `sk=240`. Zero events. |
| 12 | `2180-11-06` | Flat. | Request transfer/raise at Repair Yard (`MISSING` — only random roll at `skill>=450`). | `net=4,692` (`+165`). Zero events. |
| 13 | `2180-11-13` | `2180-11-12`: proxies `1,681→2,515`; unemp `114,592→115,969`. | Vote or protest proxy takeover (`IMPOSSIBLE` — owns no share; also `MISSING` political voice). | `net=4,866` (`+174`), `sk=254`. |
| 14 | `2180-11-20` | Flat. | Take evening study (`SUPPORTED`, but gated to `ambition==learn-trade`). | `net=5,036` (`+170`), `sk=261`. Zero events. |
| 15 | `2180-11-27` | Flat. | Book a trip off-station on `Second Thought` (`MISSING` for idle citizen). | `net=5,201` (`+165`), `sk=267`. Zero events. |
| 16 | `2180-12-04` | `Second Thought` sailed on 21d run. | Charter a berth on `Second Thought` (`MISSING`). | `net=5,371` (`+170`), `sk=273`. |
| 17 | `2180-12-11` | `money` topped `2,549`; auto-sweep kicked excess to `deposit` (`2,872→2,992`). | Move savings to a higher-yield vehicle or buy bonds (`MISSING`). | `net=5,541` (`+170`), `sk=279`. Zero events. |
| 18 | `2180-12-18` | `2180-12-12`: proxies `2,515→3,357`; unemp `115,969→119,960`. | Ask sibling Ife Sen (at Council) about the proxy shift (`MISSING`). | `net=5,710` (`+169`), `sk=285`. |
| 19 | `2180-12-25` | `Second Thought` back with 24 salvaged parts. | Buy a stake in salvage run (`MISSING`). | `net=5,880` (`+170`), `sk=291`. |
| 20 | `2181-01-01` | New year. Sibling Ife fell ill day 122 (`3d off`). | Visit/help sick sibling (`MISSING` — tie is one-way). | `net=6,050` (`+170`), `sk=297`. Zero events. |
| 21 | `2181-01-08` | Sibling Ife fell ill again day 132 (`4d off`). | Same (`MISSING`). | `net=6,215` (`+165`), `sk=302`. Zero events. |
| 22 | `2181-01-15` | `2181-01-11`: Krishnan Factor harvest supper (`1,012,949`); proxies `3,357→4,198`; Mateo Deshmukh died; power-plant fault `87%`. | Buy long-life drugs early or hedge power price (`MISSING` — age `<40` cannot buy drugs). | `net=6,391` (`+176`), `sk=307`. |
| 23 | `2181-01-22` | Flat. | Form rivalry or partnership (`SUPPORTED` by random 14% roll, none fired for Neha). | `net=6,561` (`+170`), `sk=312`. Zero events. |
| 24 | `2181-01-29` | Flat. | Start a small workshop (`MISSING` below `13,000` savings). | `net=6,726` (`+165`), `sk=317`. Zero events. |
| 25 | `2181-02-05` | Flat. | Leave Ceres (`MISSING` — not `save-for-berth`). | `net=6,896` (`+170`), `sk=322`. Zero events. |
| 26 | `2181-02-12` | `2181-02-10`: proxies `4,198→5,043`; vat fault `86%`; `food` rose `3→4`; unemp `125,935`. | Stock food or switch to higher-wage firm (`SUPPORTED` switch exists, never triggered). | `net=7,059` (`+163`), `sk=327`. |
| 27 | `2181-02-19` | `health` dropped `100→94` with no logged illness. `net=7,226`. | Take a rest day or buy basic medicine (`MISSING` voluntary choice). | `net=7,226` (`+167`), `sk=332`, `hp=94`. Zero events. |

*Summary of 27 decisions:* `SUPPORTED`: 5 (3 partial/gated); `MISSING`: 21; `IMPOSSIBLE`: 1.

### Seed 224 — Oskar Siddiqui (`res-1649`), 3+ Months (`2180-08-14` → `2180-11-20`)

| Wk | End Date | What He Knows / Presses on Her | My Decision (Tag) | What the Sim Did & Exact State |
|---|---|---|---|---|
| 01 | `2180-08-21` | `4,453` scrip, no job, `station-stewardship: 292`, wants a berth off Ceres (`save-for-berth`). | Pay `600`-scrip berth deposit and leave boring Ceres (`SUPPORTED`). | **Day 3 (`2180-08-17`):** *"Saved 4,370 scrip for a berth, but stayed on Ceres for Farhan Mansour (sibling)."* `ambition` flipped to `move-up-ring` — even though he already lives in `outer-rings-terrace` (top of ladder). `net=4,261`. |
| 02–04 | `2180-08-28`..`09-11` | Bleeding `~182/wk`, zero events for 3 weeks. | Look for stewardship/admin work using skill `292` (`SUPPORTED` conceptually, `MISSING` match). | Zero events. `net` fell `4,261→4,083→3,900→3,722`. |
| 05 | `2180-09-18` | `2180-09-13`: Ahmed Table corridor procession (`751,949`); proxies `0→830`. | Attend procession / seek patronage (`MISSING`). | Day 32: hired at `Dockside Repair Yard` (`73/shift`), ignoring `station-stewardship: 292`. `net=3,664`. |
| 06–08 | `2180-09-25`..`10-09` | Welding shifts, `+165` to `+170/wk`. | Climb out of welding via skill/family (`MISSING`). | `hull-and-seals` `13→26→39`. `net=3,829→3,999→4,169`. Zero events. |
| 09 | `2180-10-16` | `2180-10-13`: proxies `830→1,665`; Sana Traore died. | React to death or proxy shift (`MISSING`). | `net=4,338` (`+169`), `hull-and-seals=51`. |
| 10–12 | `2180-10-23`..`11-06` | `Second Thought` salvaged parts (W10). Otherwise silence. | Buy into salvage (`MISSING`). | `net=4,508→4,678→4,843`. `hull-and-seals=63→75→86`. |
| 13–14 | `2180-11-13`..`11-20` | `2180-11-12`: proxies `1,665→2,490`; equipment fault. | Use stewardship skill or challenge proxy bloc (`MISSING`). | `net=5,017→5,187`. `hull-and-seals=97→108`. |

---

## 4. Three Best Moments & Three Dullest Stretches

**Three best moments (with dates):**
1. **`2180-08-17` (Seed 224, day 3):** Oskar Siddiqui gives up leaving Ceres (`save-for-berth`) to stay for his "sibling" Farhan Mansour — immediately exposing that the sibling tie is one-way (Farhan does not list Oskar) and that his new ambition (`move-up-ring`) is a dead end on `outer-rings-terrace`. Funny by accident, revealing as a test.
2. **`2180-09-13` (Seed 223, day 30):** Two named houses (`Dlamini Estate`, `Begum House`) throw competing foundry contests totaling `1.73M` scrip while `837` founding votes slip into proxies on the same day. For one tick, Ceres actually feels like a merchant republic.
3. **`2180-09-20` (Seed 223, day 37):** Neha hits 200 in Hull & Seal Fitting four days after being hired, with a named coworker mentor (Linnea Diallo).

**Three dullest stretches (with dates):**
1. **`2180-09-25` to `2180-12-11` (Seed 223, weeks 6–17 — 11 weeks):** Exact same line every week: `net` rises `+165` to `+174`, skill rises `+6` to `+8`, zero choices, zero social events, zero raises, and seven of those eleven weeks emit **zero station events of any kind**.
2. **`2180-08-21` to `2180-09-11` (both seeds, weeks 2–4):** Twenty-one straight days of zero events, zero population change, zero job market activity—everything waits for the day-30 monthly tick.
3. **`2180-12-18` to `2181-02-19` (Seed 223, weeks 18–27):** Another nine weeks of identical `+163` to `+176/wk` ticks. Even a power-plant fault (`87%`), a food-vat fault (`86%`), and food rising `3→4` change nothing in Neha's day except `-8` scrip a month.

---

## 5. Faults (Most Serious First)

1. **The role does not exist for any inspectable resident.**  
   - *Where:* Seeds 223 & 224, `2180-08-14` onward; `methuselah/society/engine.py:3640-3675`, `api.py`.  
   - *Numbers:* `0` of `5,000` residents hold a founding share, belong to any of the `60` Leading Houses, or receive an allowance. All `games` and `votes` events have `people: []`. Richest generated resident on day 0 (seed 223): `4,518` scrip.  
   - *Repro:* `Station.new(223, 5000)` and scan `s.person(id)` for shares/houses/parents (only 2 written parent-child pairs exist: `tunde-bhatt`/`meera-bhatt`, `naomi-keller`/`leocadia-nwosu`).

2. **Operator `1%` stake + uncapped untaxed `owner-draw` creates instant slum multi-millionaires and strips `repair-yard` cash.**  
   - *Where:* Seed 223 (`2180-09-13`–`2181-02-19`) & Seed 224 (`2180-09-13`–`2180-11-20`); `engine.py:121, 2904-2950`.  
   - *Numbers:* `petra-solis` (44, `wage=72`, living in `old-company-decks-3` at `3 scrip/day`) drew **`1,221,598`** (M2), **`1,089,418`** (M3), **`1,262,539`** (M4), **`1,230,225`** (M5) = **`4,803,780` scrip tax-free** on seed 223 (`net=4,174,863` at day 189 — **319×** the next richest resident `res-3664` at `13,055`). She also paid **`309,592` scrip** in `housing-upgrade` to `ring-housing` without ever leaving Deck 3. Meanwhile `repair-yard` cash fell **`560.0M → 161.2M`** (day 180) and stopped paying in M6. On seed 224 she hit **`2,742,672`** in 98 days (`3,474,305` drawn).  
   - *Repro:* `Station.new(223, 5000); s.advance(189*1440); s.person('petra-solis')`.

3. **`house.proxied_votes` is a dead counter, and `debt_vote_buy` manufactures votes from thin air.**  
   - *Where:* `methuselah/society/engine.py:3671, 3746, 3771, 3868-3873`.  
   - *Numbers:* Only 4 references to `proxied_votes` exist in all 5,122 lines of `engine.py`. It is never read by `ShareRegistry.vote_tally()` or Council budget weights. Across 60 houses on seed 223 (day 180), `total_proxied_votes = 1,511`, completely detached from `ShareRegistry`'s `5,043` proxied shares.  
   - *Repro:* `grep -n proxied_votes methuselah/society/engine.py`.

4. **60 Leading Houses (`12,000` shares = 20% of Ceres) bypass the duty clause, proxy drift, and ruin sales.**  
   - *Where:* `methuselah/society/engine.py:4300-4361` (loops only over `self.cohorts.values()`).  
   - *Numbers:* Seed 223 day 180: `duty_worked_total (57,508) + duty_hired_total (230,492) = 288,000 = 48,000 × 6`, missing all `12,000` house shares (`72,000` missing duty shifts in 6 months).  
   - *Repro:* Run 180d on seed 223 and sum `duty_worked_total + duty_hired_total` from `sim.shares.vote_tally()`.

5. **House spending (`house-drugs`, `house-living`, `house-goods`) bypasses goods inventory and Earth trade.**  
   - *Where:* `methuselah/society/engine.py:3828-3853`.  
   - *Numbers:* Seed 223 (180d): Houses paid **`28,632,150` scrip** in `house-drugs` directly to `clinic-spinning-ward` without calling `_consume_good("drugs")` or paying Earth/America/Europe.  
   - *Repro:* Inspect `engine.py:3848-3853` and trace `_transfer` for `house-drugs`.

6. **Miserly houses still hoard with zero real consequence.**  
   - *Where:* Seed 223 day 180, `house-01` (`Seko Estate`, `miserliness=0.978`).  
   - *Numbers:* Earned `3,434,556` in 6 months, spent **`0`** on living/drugs/clients/events (`35,278` loan interest only), wealth grew `3.86M → 7.62M`, yet `clients` stayed `171` (zero lost), `threat` stayed `10.1`, `standing` stayed `60.2`. Across all 60 houses on both seeds, every house with `miserliness > 0.7` had **average spend = `0.0`**.  
   - *Repro:* Advance seed 223 180d and average `sum(h.spend_by_cat.values())` for `h.miserliness > 0.7`.

7. **Generated family ties (`sibling`, `partner`) are one-way and don't connect lives.**  
   - *Where:* Seed 223 (`res-0402` ↔ `res-0411`) & Seed 224 (`res-1649` ↔ `res-1689`); `engine.py:727-740`.  
   - *Numbers:* Neha Patel (`res-0402`) lists Ife Sen (`res-0411`) as `sibling (trust 48)`; Ife Sen does not list Neha at all. Oskar Siddiqui (`res-1649`) gave up leaving Ceres for Farhan Mansour (`res-1689`), age 44, who does not list Oskar at all.  
   - *Repro:* `s = Station.new(224, 5000); s.person('res-1649')['ties'], s.person('res-1689')['ties']`.

8. **Dead ambition loop on `outer-rings-terrace`.**  
   - *Where:* Seed 224, `2180-08-17` (day 3); `engine.py:2647-2655, 2717-2723`.  
   - *Numbers:* `save-for-berth` flips `ambition` to `move-up-ring` for residents already living at index `3` (top) of `HOUSING_LADDER`.  
   - *Repro:* Run seed 224 for 7 days and inspect `s.person('res-1649')['ambition']`.

9. **Doc vs engine contradictions & phantom bank staffing.**  
   - `docs/economy-design.md` §5 says Water Agreement is `100M t/yr @ 18/t` (`700M/yr` discount) and water royalties are `~10,000 scrip/share/yr`; actual `calibration_v2.json` and `opening` event are **`12M t/yr @ 12/t` vs market `14/t`** (`24M/yr` discount) and `last_water_royalty_per_share = 25/mo` (`300/share/yr` — only **`0.89%`** of House income vs `88%` from corporate dividends!).  
   - Both banks (`ceres-credit`, `usna-finance`) run billions in deposits/loans with **`staff: 0`**, `openings: 17 / 16`, `cash: 0` permanently (`tools.watch` `odd`).  
   - Written residents start with `wage: 72` (`petra-solis`) while a brand-new hire (`res-0402`) gets `73/d`.  
   - All macro/house/vote updates fire strictly every 30 days, leaving weeks 2–4 completely dead.

---

## 6. `MISSING` Choices (Ranked by Impact on This Life)

1. **Be an actual named member of a Leading House** with a parent head (`elder_grip`), an allowance, a share-inheritance claim, and real household siblings/rivals inside `Station.person()`.
2. **Spend money on social/political life below `15,000` wealth:** throw dinners, attend house `games`, join clubs, buy clothes/real lettuce, donate, bribe, or back a client.
3. **Act on family/patron ties intentionally:** ask a parent for more allowance, demand an introduction, lend/borrow from a sibling, visit a sick relative, contest a copy-law estate.
4. **Interact with founding shares & proxies:** buy/hold/pledge a certificate, attend council votes, form a faction to oppose `usna-finance` or `occator-refinery` proxies, or enforce the duty clause.
5. **Buy long-life drugs or clinic visits before age 40** (or negotiate treatment for an aging parent).
6. **Invest in ships, salvage, or small ventures** with less than `13,000` scrip (e.g., Venetian-style fractional voyage shares).
7. **Book voluntary travel off-station** (as a bored passenger, not just a `save-for-berth` roll).
8. **Ask for a raise or use a non-matching skill** (`station-stewardship: 292` was useless to Oskar).

---

## 7. Exploits Found (Smartest Legal vs Crooked Route)

Because `Station` exposes no player actions yet, these test the rules a capable AI would target as soon as player actions hook into `engine.py`.

**Smartest legal route:**
1. **Acquire a `1%` stake in `repair-yard` (`engine.py:121, 2904-2950`).**  
   - *Steps:* Hold `person:<id>: 1` in any high-throughput monopoly (`repair-yard`, `occator-refinery`, `ring-housing`). Receive `1%` of `86–88%` profit **plus `excess_cash_div`** (`(cash - 4 months payroll) // 10`), completely **exempt from `income-tax`** (`engine.py:2544` only taxes `payroll`). Result: `4.80M` scrip in 5 months on seed 223 (`0.046%` effective tax rate on Petra's `4.81M` total income) with no staff management or risk.
2. **Stay an idle miser (`miserliness > 0.7`, `houses.py:165`).**  
   - *Steps:* Do nothing. Collect `~658k/mo` avg house income (98% corporate/bank dividends), pay `0` living/drug/event costs, keep all `171` clients, skip all `12,000`-share duty shifts (`engine.py:4300`), and compound deposit interest risk-free (`Seko Estate` doubled from `3.86M` to `7.62M` in 6 months).

**Crooked route:**
1. **Infinite phantom votes via `debt_vote_buy` (`engine.py:3868-3873`).**  
   - *Steps:* Spend `budget` from a house into any checked-out cohort; gain `budget // max(500, royalty*10+400)` `proxied_votes` without removing a single share or vote from the counterparty (`ShareRegistry` untouched). Repeat indefinitely (capped only by cash/loans). Counterplay: **none**.
2. **Default on house debt for a free 33% haircut with zero share loss (`engine.py:3740-3749`).**  
   - *Steps:* Borrow up to `shares * 28,000` (`5.6M` for 200 shares), miss 3 interest payments. `engine.py` writes off `debt // 3` against bank equity, resets `missed_debt_months = 0`, grants temporary 2-year proxies (while subtracting from the unrelated `h.proxied_votes`), and lets the house **keep all 200 certificates**. Repeat every 3 months. Counterplay: **none** (only `-3` standing/month).
3. **Buy infinite fake `drugs` during an Earth embargo (`engine.py:3848-3853`).**  
   - *Steps:* Trigger `house-drugs` (never calls `_consume_good("drugs")`, never checks `partners["america"].cut_off`). Money loops cleanly inside Ceres (`clinic-spinning-ward` → dividends → houses).

---

## 8. Budget Check

### Neha Patel (`res-0402`), Seed 223 (`outer-rings-terrace`), Monthly Exact Transfers
| Month | Payroll | Deposit Int. | Total IN | Tax | Rent | Food | Power | Water | Total OUT | NET |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| M1 (unemp) | 0 | 0 | **0** | 0 | 522 | 188 | 21 | 27 | **758** | **-758** |
| M2 (d33 hire) | 1,606 | 4 | **1,610** | 330 | 540 | 180 | 20 | 30 | **1,100** | **+510** |
| M3 (full) | 1,898 | 4 | **1,902** | 390 | 540 | 180 | 20 | 30 | **1,160** | **+742** |
| M4 | 1,825 | 4 | **1,829** | 375 | 540 | 180 | 20 | 30 | **1,145** | **+684** |
| M5 | 1,898 | 4 | **1,902** | 390 | 540 | 180 | 20 | 30 | **1,160** | **+742** |
| M6 | 1,898 | 6 | **1,904** | 390 | 540 | 188 | 20 | 30 | **1,168** | **+736** |

**Do I believe it? No.** `Outer Rings Terrace` is supposed to be the luxury ring of Ceres, yet a welder lives there for **`790/mo`** total (pre-tax) and saves **`39%` of gross income**. Zero spent on transport, cafes, clothing, services, medicine, entertainment, or drugs (`res-0128`, age 46 in the same ring, does pay `186/mo` for 1 dose of `long-life-drugs`, which is believable). Meanwhile `M1` rent is `522` (`29 × 18`, missing day 0).

*(Seed 224 Oskar Siddiqui mirrors this exactly: M1 `IN=0, OUT=755, NET=-755`; M3 `IN=1,902, OUT=1,160, NET=+742`.)*

### Shadow Comparison: `Seko Estate` (`house-01`, 200 shares) & `Petra Solis` (Seed 223)
- **`house-01` (M2–M6 average/mo):** IN = `686,911` (`family-dividend` `~624k`, `bank-dividend` `~38.8k` in M4, `deposit-int` `~7.1k`, **`water-royalty` only `~6k` = 0.87%**); OUT = `7,056` (`loan-interest` only; `0` living, `0` drugs, `0` events). **Unbelievable:** an aristocratic household with 4 heirs and 8 dependents pays zero scrip to live, eat, or keep its 171 clients.
- **`petra-solis` (M2–M5 avg/mo):** IN = `1,204,894` (`owner-draw` `1,200,945` + `payroll` `1,854` + `int` `2,095`); OUT = `288,945` (incl. `74,945/mo` `housing-upgrade` while still paying `87/mo` Deck 3 bunk rent, and only `375/mo` tax). **Absurd.**

---

## 9. One Change I Would Make First

**Promote the 60 Leading Houses' people into real `Person` records inside `Station.person()`**—giving each house a living head (with age, `elder_grip`, and `on_drugs`), named heirs (around age 30, with an allowance, zero voting power, and mutual two-way ties), real `ShareRegistry` certificates (subject to the duty clause and real proxy/default rules), and real spending through goods inventory. Until an heir exists as a person you can inspect, the entire premise of this role—and of the merchant republic in `docs/history.md`—lives off-camera in anonymous integers.
