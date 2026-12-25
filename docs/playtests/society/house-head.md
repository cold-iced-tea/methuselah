# Playtest: Head of a Leading Founding House

**Role:** Head of a leading founding house (rivals, followers, heirs, sponsored events, votes, debt; testing whether games are truly a choice or just the best number on the menu).  
**Seeds:** `221` (primary: 6 months weekly + 24-month follow-up), `222` (secondary: 4+ months weekly + 12-month follow-up).  
**Residents:** `5,000` individuals (`1,500,000` station population).  
**Method:** Played first strictly through `Station` (`api.py`, `snapshot()`, `person()`, `events_since()`, `save()`) and `tools.watch` before opening `methuselah/society/houses.py` or `methuselah/society/engine.py`.

---

## 1. Story of the Life (350 words)

On 14 August 2180, eighty-four-year-old Folake Kassa sat atop Ceres's aristocracy as head of Kassa Estate (`house-15`), holding 200 founding shares, 251 clients, 38 proxied votes, four heirs, eight dependents, 3,320,000 scrip in liquid funds, and a 1,000,000-scrip Ceres Credit Union loan, with Ceres's highest standing at 79.67.

For the next twenty-eight days, nothing happened to her house. On 13 September 2180, month-end accounting credited Kassa Estate with 657,292 scrip—646,292 in firm dividends (led by Dockside Repair Yard at 321,297 and Ceres Food Vats Co-op at 239,247), 6,800 in water royalties, and 4,200 in deposit interest—while deducting 34,860 in loan service. Folake spent nothing. Her standing slipped to 76.48; public threat crept from 11.44 to 11.87.

Month after month, the same ledger repeated. On 13 October she collected 655,783 scrip and spent zero. On 12 November, a quarterly Ceres Credit Union bank dividend of 191,922 lifted her monthly take to 964,327 scrip; she spent zero, even as Raza House launched Ceres's first sponsored games (828,449 scrip, 1,841 temporary jobs) and proxied founding votes across the station reached 2,502.

On 12 December she collected 758,358 scrip, spent zero, and lost first place in standing to Sharma Estate (67.8 to 67.7). On 11 January 2181, an equipment fault cut Occator Ice & Refinery to 86% condition, Lindqvist House sponsored a 1,006,649-scrip winter bazaar, and Folake's monthly income fell to 406,709 scrip; she spent zero and sank to fifth (64.96). On 10 February 2181—six months in—she collected 363,066 scrip, spent zero, held 6,927,392 scrip liquid against 844,490 in debt, fell to sixth (62.36), watched threat climb to 15.73, and still had not lost a single one of her 251 clients or 38 proxied votes.

Over the full two years to 4 August 2182, she spent only once: 708,591 scrip at the Spinning Ward Clinic on 8 September 2181, gaining zero standing, zero clients, and zero health effect. By August 2182 she was eighty-six, sitting on 12,908,803 scrip, fallen to forty-third in standing (25.2), facing a strike at 69.1 threat, with 225 clients left—having never hosted an event, paid tax, or bought a meal.

---

## 2. Character Selection & Starting States

### Why No `Station.person()` Resident Fits the Role
No resident in the 5,000-person `people` table fits the head of a leading founding house. `Station.snapshot()`, `Station.person(id)`, and `tools.watch` expose **zero** founding shares and **zero** of the 60 leading houses (`house-01`..`house-60`).
- **Nearest `Station.person()` resident:** `kofi-venkataraman` (Kofi Venkataraman, age 52, Council member, Outer Rings Terrace, `4,200` scrip cash, `0` deposit, `0` debt, wage `68`/shift). He holds **no** founding shares, **no** house, **no** clients, **no** heirs, **no** rivals, and receives **no** dividends or water royalties. Over 24 months on Seed 221 his wealth crept from `4,200` to `12,372` (`money=2,345, dep=10,027`) and he logged **one** life choice total: `[Day 674] Fell ill (air 100%) and took 2 days off.`
- **False name collisions:** On Seed 221, 27 of the 60 house heads share an exact string name with an unrelated `res-XXXX` worker because both draw from the same name generator (e.g., `house-04` head *Ife Holm*, age 78, Middle Ring, 3.32M scrip vs. `res-0672` *Ife Holm*, age 25, Old Company Decks, 586 scrip).

### Chosen Actors (Real Leading Houses from `Station.save()['houses']`)
1. **Seed 221 Primary — `house-15` Kassa Estate (Folake Kassa):** Age `84`, Outer Ring, `ceres-credit`, Rank `#1/60` (`standing=79.67`), `shares=200`, `cash=800,000`, `deposit=2,520,000`, `debt=1,000,000`, `clients=251`, `proxied_votes=38`, `threat=11.44`, `heirs=4`, `dependents=8`, `elder_grip=0.864`, `rivals=['house-16', 'house-17']` (*Dlamini Estate*, *Nair Line*). Traits: `miserliness=0.631, ambition=0.234, risk_appetite=0.492, civic_sense=0.373, patience=0.281`.
2. **Seed 222 Secondary — `house-28` Tanaka Holdings (Sora Tanaka):** Chosen specifically to test an active, ambitious spender under rival pressure. Age `60`, Middle Ring, `usna-finance`, Rank `#51/60` (`standing=47.39`), `shares=200`, `cash=800,000`, `deposit=2,520,000`, `debt=1,000,000`, `clients=217`, `proxied_votes=39`, `threat=11.72`, `heirs=2`, `dependents=8`, `elder_grip=0.548`, `rivals=['house-29', 'house-30']` (*Bwalya Estate* at `#4` standing `78.88`, *Boateng Holdings* at `44.99`). Traits: `miserliness=0.24, ambition=1.00, risk_appetite=0.02, civic_sense=0.60, patience=0.46`.

---

## 3. Three Best Moments and Three Dullest Stretches

### Three Best Moments
1. **2180-11-12 (Seed 221, Day 90) — First Sponsored Games Break the Silence:** Raza House (`house-46`) spent `828,449` scrip on `dockside games` at Middle Rings Plaza (`1,841` temp jobs, reason `rival standing`), jumping its client roster by `+106` (`108 → 214`) in one month while Kassa Estate sat on `5.50M` doing nothing. It was the first visible sign that a house could move the station's social board.
2. **2181-01-11 (Seed 221, Day 150) — Occator Fault Cracks Dividend Complacency:** An equipment fault cut Occator Ice & Refinery to `86%` condition on the same day Lindqvist House (`house-25`) threw a `1,006,649`-scrip `winter bazaar` (`2,237` temp jobs, `+108` clients). Kassa Estate's monthly inflow dropped nearly in half (`758k → 407k`, then `363k` in Month 6), and Folake slid to `#5` (`64.96`)—the closest the run came to real economic pressure.
3. **2180-09-13 (Seed 222, Day 30) — First Real Patronage Attrition:** On Seed 222, Sora Tanaka (`house-28`) spent `598,649` scrip on `living_staff` yet still lost `12` clients (`217 → 205`) and `1` proxied vote (`39 → 38`) while `house-29` sat `29` standing points ahead. Watching patronage bleed out despite heavy spending immediately revealed the flaw in the spending menu.

### Three Dullest Stretches
1. **2180-08-14 to 2180-09-11 (Seed 221, Days 0–28, Weeks 1–4):** Twenty-eight straight days where every single house stat (`cash`, `deposit`, `debt`, `standing`, `clients`, `proxied_votes`, `threat`, `events_sponsored`) stayed frozen at `+0` across all 60 houses. Three ship departures were the only station events.
2. **2180-11-13 to 2180-12-11 (Seed 221, Days 91–119, Weeks 14–17):** Four solid weeks of total stasis—not even Raza House's scheduled `dockside games` on `2180-11-28` (Day 106) fired a station event, moved `employed`/`seeking`, or changed a single number.
3. **2180-09-18 to 2180-12-12 (Seed 222, Days 35–120, Months 2–4):** Three consecutive months in which a hyper-ambitious (`ambition=1.00`), civic-minded (`civic_sense=0.60`) house head with a looming rival (`+27` standing) and an Air Plant equipment fault (`2180-10-13`, `88%`) spent `1,774,938` scrip exclusively on `grown_food` (`1.05M`) and `living_staff` (`723k`), zero events occurred anywhere on Ceres in 4 months, and every week between month-ends was completely dead.

---

## 4. Play Log (Weekly Steps)

Because `_run_monthly_houses()` executes only once every 30 days (Days 30, 60, 90, 120, 150, 180), all non-month-end weeks produced identical `+0` deltas for every house. Every weekly step was still advanced and inspected (`7d` increments).

### Seed 221 — Folake Kassa (`house-15`, Kassa Estate): 26 Weeks (`2180-08-14` to `2181-02-12`)

| Period (Dates) | Knows / Pressures | Wants & Player Decisions | Tag | What the Sim Actually Did & Outcome |
|---|---|---|---|---|
| **W1–W4** (`08-14`–`09-11`, d0–28) | `#1` standing (`79.67`), `3.32M` liq, `1M` debt, age 84, `threat=11.44`, 4 heirs (`grip=0.864`). Water fell `14→12`, food `4→3`. | 1. Prepay `500k` of `1M` debt from idle cash.<br>2. Buy Earth long-life drugs.<br>3. Hold small client reception.<br>4. Assign an heir to share duty / committee. | 1. `MISSING`<br>2. `SUPPORTED` (broken)<br>3. `SUPPORTED` (`gifts_clients`)<br>4. `MISSING` | **Total freeze for 28 days.** Zero house updates between Day 0 and Day 29. |
| **W5** (`09-18`, d35; M1 close d30) | Month 1 income `657,292` (`wRoy=34`, only `6,800`!). `833` station votes proxied; `seeking=111,148`. Rival `house-16` spent `581k` on `living_staff`. | 1. Counter `house-16` with targeted client patronage.<br>2. Lobby Council / serious holders against USNA proxies. | 1. `SUPPORTED` (`gifts_clients`)<br>2. `MISSING` | **Hoarded 100% (`0` spent).** Cash+dep `3.94M`, debt `972k` (`-27,777`), standing `76.48` (`-3.19`), `cli=251` (`0` lost), `threat=11.87`. |
| **W6–W8** (`09-25`–`10-09`, d42–56) | Pillai (`house-58`) only `0.13` behind `#1`. `house-17` spent `315k` on `drugs`. Still zero events anywhere. | 1. Retire `500k` debt.<br>2. Buy own age-84 long-life doses.<br>3. Solicit drifting smallholders for Kassa proxy votes. | 1. `MISSING`<br>2. `SUPPORTED` (broken)<br>3. `SUPPORTED` (broken: `debt_vote_buy`) | **21 days of zero change** across all 60 houses. |
| **W9** (`10-16`, d63; M2 close d60) | Month 2 income `655,783` (`wRoy=30`). Proxied votes doubled (`1,673`); `seeking=116,030`. Banda Factor (`house-18`) rising to `#3` (`72.2`). | 1. Break hoarding streak before standing falls under 70.<br>2. Pay off remaining `945k` loan. | 1. `SUPPORTED`<br>2. `MISSING` | **Hoarded 100% again (`0` spent).** Liq `4.56M`, debt `945k`, standing `73.42` (`-3.06`), `cli=251`, `threat=12.41`. Rival `house-17` spent another `340k` on `drugs` (`655k` total). |
| **W10–W12** (`10-23`–`11-06`, d70–84) | `2` idle months; `4.56M` idle; age 84 with zero doses bought. | 1. Sponsor modest `250k` civic games or clinic work.<br>2. Clear `945k` debt completely. | 1. `SUPPORTED` (no budget control)<br>2. `MISSING` | **21 days of zero change.** Only event: *Second Thought* returned with 39 salvaged parts (`10-23`). |
| **W13** (`11-13`, d91; M3 close d90) | Bank div (`192k`) pushed M3 income to `964,327` (`wRoy=25`). **Raza House** threw first games (`828,449`, `1,841` temp jobs). Proxies `2,502`. | 1. Inspect Raza's games payoff before deciding whether to copy.<br>2. Counter-program with `public_works` or `gifts_clients`. | 1. `MISSING` (no UI/API)<br>2. `SUPPORTED` | **Hoarded 100% (`0` spent).** Liq `5.50M`, debt `919k`, standing `70.49` (`-2.93`, tied `#1` with Banda), `cli=251`, `threat=12.92`. Rival `house-16` spent `724k` more on `living_staff` (`1.31M` cum.). |
| **W14–W17** (`11-20`–`12-11`, d98–119) | Raza's games scheduled `2180-11-28` (d106). `top10=0.509`, `seeking=117,446`. | 1. Watch Raza's games day for labor/standing impact.<br>2. Buy `drugs` (`150k`) + pay off `919k` debt. | 1. `MISSING`<br>2. `MISSING` (partial debt payoff) | **28 days of zero change.** Day 106 passed with **zero** event and **zero** change in `employed`/`seeking`. |
| **W18** (`12-18`, d126; M4 close d120) | M4 income `758,358`. **Lost `#1` standing** to Sharma Estate (`67.8` vs `67.7`). Threat jumped `+0.95` (`13.87`). Proxies `3,339`; `seeking=122,607`. | 1. Reclaim `#1` via `800k` New Year games.<br>2. Give an heir a venture stake (`venture_loan`) to cut `elder_grip`. | 1. `SUPPORTED`<br>2. `MISSING` (heirs aren't actors; `venture_loan` gives no stake) | **Hoarded 100% (`0` spent).** Liq `6.22M`, debt `893k`, Rank `#2` (`67.67`), `cli=251`, `threat=13.87`. Rival `house-16` now at `2.03M` `living_staff` (`66.04`). |
| **W19–W21** (`12-25`–`01-08`, d133–147) | Four idle months; `6.22M` liquid; `house-16` only `1.63` standing behind. | 1. Announce New Year games (`~800k`).<br>2. Retire `893k` debt.<br>3. Negotiate marriage/alliance with Pillai (`house-58`) against Sharma. | 1. `SUPPORTED`<br>2. `MISSING`<br>3. `MISSING` | **21 days of zero change.** Only event: *Second Thought* salvage (`12-30`). |
| **W22** (`01-15`, d154; M5 close d150) | **Occator fault to 86%** (`01-11`). M5 income plunged to `406,709` (`wRoy=23`). **Lindqvist House** threw `1.01M` `winter bazaar`. Proxies `4,176`. | 1. Fund Occator/dock repair (`public_works`) or `900k` games to stop fall to `#5`.<br>2. Direct-buy Occator shares / water futures ahead of `2181-08-14` treaty expiry. | 1. `SUPPORTED`<br>2. `MISSING` (impossible to trade shares or lobby treaty) | **Hoarded 100% (`0` spent).** Liq `6.60M`, debt `869k`, fell to **Rank `#5`** (`64.96`), `cli=251`, `threat=14.80`. |
| **W23–W25** (`01-22`–`02-05`, d161–175) | 6 months until Water Agreement expiry (`2181-08-14`). Food ticked `3→4`. Lindqvist's bazaar scheduled `01-29` (d168). | 1. Build founding-family voting bloc on Council for treaty expiry.<br>2. Force an emergency Council vote to block USNA proxies. | 1. `MISSING`<br>2. `IMPOSSIBLE` (unilaterally blocking lawful proxies without a Council majority should not be possible) | **21 days of zero change.** Day 168 bazaar fired no event and changed `0` jobs. |
| **W26** (`02-12`, d182; M6 close d180) | M6 income `363,066` (bank div `200k`, firm divs fell to `149k`). Proxies `5,017`; `seeking=128,321`. | 1. Stop hoarding—spend on games/public works/drugs.<br>2. Arbitrage ruined founding shares (selling for `500–630` scrip each!). | 1. `SUPPORTED`<br>2. `MISSING` (only `america`/`occator-refinery` can buy ruined shares) | **Hoarded 100% for the 6th straight month (`0` spent).** Liq `6.93M`, debt `844k`, **Rank `#6`** (`62.36`), `cli=251`, `prox=38`, `threat=15.73`. |

*(24-month follow-up to `2182-08-04`: Folake stayed silent until Month 13 (`2181-09-08`), when she spent `708,591` on `drugs` for zero effect, then hoarded another 11 months to `12.91M` liquid, Rank `#43`, `standing=25.2`, `threat=69.1`, `strike_months=1`, `clients=225`.)*

---

### Seed 222 — Sora Tanaka (`house-28`, Tanaka Holdings): 18 Weeks (`2180-08-14` to `2180-12-18`)

| Period (Dates) | Knows / Pressures | Wants & Player Decisions | Tag | What the Sim Actually Did & Outcome |
|---|---|---|---|---|
| **W1–W4** (`08-14`–`09-11`, d0–28) | Rank `#51` (`47.39`), rival `house-29` `#4` (`78.88`, `+31.5` ahead!). `3.32M` liq, `1M` USNA debt, `217` clients, `39` proxies, `threat=11.72`, `ambition=1.00`. | 1. Avoid waste on luxury staff; put `300k` into `gifts_clients` to hold clients.<br>2. Sweep excess `800k` cash into deposit or pay down USNA debt. | 1. `SUPPORTED`<br>2. `MISSING` (active spenders never sweep cash to deposit!) | **28 days of zero change.** |
| **W5** (`09-18`, d35; M1 close d30) | M1 income `659,482` (`wRoy=34`). `824` votes proxied; `seeking=109,572`. | 1. Stop client flight immediately.<br>2. Test `gifts_clients` vs `event_sponsorship`. | 1. `SUPPORTED`<br>2. `SUPPORTED` | Spent **`598,649` on `living_staff`**. Standing still fell `47.39 → 46.69`, **lost 12 clients** (`217 → 205`) and **1 proxy** (`39 → 38`), `threat` rose `11.72 → 12.13`. |
| **W6–W9** (`09-25`–`10-16`, d42–63; M2 close d60) | M2 income `705,623`. **Ceres Air Plant fault to 88%** (`10-13`). Proxies `1,653`. `house-29` still `+27.1` ahead. | 1. Fund Air Plant repair via `public_works` (`civic_sense=0.60`) or `gifts_clients`.<br>2. Stop burning cash on non-political luxury categories. | 1. `SUPPORTED`<br>2. `MISSING` (no budget/category control) | 21 days dead, then spent **`497,472` on `grown_food`** (`1,507`/person/day for salad!). Standing fell `46.69 → 45.63`, **lost 11 more clients** (`205 → 194`), `threat=12.63`. |
| **W10–W13** (`10-23`–`11-13`, d70–91; M3 close d90) | M3 income `993,631` (incl. `193k` bank div). Cash swelled to `1.41M` earning `0%` interest. Zero games anywhere on Ceres in 3 months. | 1. Sponsor `800k` Middle Rings Plaza games (`event_sponsorship`) to reverse `-23` client hemorrhage.<br>2. Retaliate against `house-29` by poaching its `168` clients. | 1. `SUPPORTED`<br>2. `MISSING` (no targeted poaching or bilateral rivalry) | 21 days dead, then spent **`554,804` on `grown_food`** AGAIN (`1.05M` in 60 days!). Standing fell `45.63 → 44.60`, **lost 10 more clients** (`194 → 184`), `threat=13.10`. |
| **W14–W18** (`11-20`–`12-18`, d98–126; M4 close d120) | M4 income `868,380`. Cash reached `1.52M` (`0%` interest). Proxies `3,301`; `seeking=117,003`. | 1. Sponsor games or `gifts_clients` right now.<br>2. Pay off `893k` USNA debt before American rates move.<br>3. Refuse to pay USNA debt while keeping Ceres shares without penalty. | 1. `SUPPORTED`<br>2. `MISSING`<br>3. `IMPOSSIBLE` (rightly should trigger foreclosure—though see Exploit #1 below!) | 28 days dead, then spent **`722,662` on `living_staff`**. Standing fell `44.60 → 44.02`, **lost 10 more clients** (`184 → 174`, `-43` total), `threat=13.56`. |

*(12-month follow-up to `2181-08-09`: Sora spent every single month—7× `living_staff`, 3× `grown_food`, 1× `art_education`, 0× games, 0× `gifts_clients`, 0× `public_works`—bleeding down to `156` clients (`-61`) and `40.2` standing while `threat` climbed to `33.0`.)*

---

## 5. Are Games Truly a Choice, or Just the Best Number on the Menu?

**Verdict: Games are NOT a real strategic choice. For a player, they are either the single dominant menu bundle or beaten only by a 100-scrip flat-bonus bug; for NPCs, they are either suppressed by luxury-spending noise (Year 1) or mechanically forced once standing decays (Year 2), while half the menu is dead.**

Comparing the actual mechanical effects in `methuselah/society/engine.py` (lines 3829–3933):

| Option | Typical NPC Cost | Standing | Clients | Threat | Real World / Financial Return |
|---|---:|---:|---:|---:|---|
| `hoard` | `0` | `-4%/mo` | lose if `<0.85×` avg | rises | `2%` APR deposit interest; sweeps cash to deposit |
| `living_staff` | `500k–900k` | `+1.2` (flat!) | `0` | `0` | None (`revenue_month` to housing/retail/commons) |
| `grown_food` | `450k–650k` | `+0.8` (flat!) | `0` | `0` | None (`revenue_month` to vats/transit/works) |
| `drugs` | `300k–700k` | **`0.0`** | **`0`** | **`0`** | **LITERALLY NOTHING.** Consumes `0` `drugs` units, sends `0` scrip to Earth, gives `0` health/longevity! |
| `art_education` | `400k–700k` | `+3.0` (flat!) | `0` | `0` | `-0.02` `elder_grip` |
| `venture_loan` | `500k–1M` | `+1.5` (flat!) | `0` | `0` | **NO LOAN, NO EQUITY, NO REPAYMENT.** Pure gift to random firm's `revenue_month`. |
| `debt_vote_buy` | `400k–800k` | `+1.0` (flat!) | `+2×votes` (**UNCAPPED**) | `0` | Prints **phantom `proxied_votes`** never registered in `ShareRegistry` or Council! |
| `gifts_clients` | `400k–800k` | `+2.8` (flat!) | `+budget//500` (cap 600) | `-min(18, b/40k)` | Cash to random unemployed cohort; `13.5×` cheaper per client than games! |
| `public_works` | `500k–1M` | `+3.8` (flat!) | `0` | **`-10.0` (flat!)** | Does **not** repair `air_health` or `equipment_health`; just `revenue_month` to 3 firms. |
| **`event_sponsorship`** | `500k–1.3M` | **`+4.2` (HIGHEST, flat!)** | `+temp_jobs//15` (cap 600) | **`-8.0` (flat!)** | Only option bundling max standing + large client influx (`+106–108` observed) + threat cut + public event. |
| `europe_transfer` | `8%–35%` W | `-1.5` | `0` | `-3.0` | Moves cash to `europe_assets` (untouchable by Ceres banks/courts). |
| `left_ceres` | `85%` W | `→ 0` | `→ 0` | — | Exits sim; freezes bank debt unpaid forever while keeping share water royalties! |

**Observed 24-month distribution across all 60 houses (Seed 221, `720` days):**
- `living_staff`: `181.5M` (25 houses) | `drugs`: `86.8M` (23) | `event_sponsorship`: `30.9M` (27 houses, 30 events) | `grown_food`: `16.2M` (16) | `art_education`: `9.1M` (7) | `gifts_clients`: `6.3M` (5) | `europe_transfer`: `4.9M` (3).
- **`public_works`: `0` scrip (0 houses). `venture_loan`: `0` scrip (0 houses). `debt_vote_buy`: `0` scrip (0 houses). `left_ceres`: `0` houses.**
- On Seed 221 Months 1–6, only **2** of 60 houses gained clients—the exact 2 that sponsored games (`house-25 +108`, `house-46 +106`). Every other house lost clients or stayed flat.

There is no trade-off between "host games" and "invest in ventures / build public works / buy votes / hold clients through patronage": `venture_loan` pays 0% return, `drugs` does nothing, `public_works` is never picked by NPCs, and `event_sponsorship` has the highest standing gain (`+4.2`) plus client gain plus threat reduction—while its "temporary jobs" (`1,841` / `2,237`) don't actually employ anyone or move station unemployment.

---

## 6. Budget Check

### Seed 221 — Folake Kassa (`house-15`, Kassa Estate, 200 shares, `ceres-credit`)

| Month (End Date) | Water Royalty | Firm Dividends | Bank Div. | Deposit Int. | **Total IN** | Loan Int. | Loan Prin. | House Spend | **Total OUT** | End Liquid Wealth | End Debt |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| M1 (`2180-09-13`) | 6,800 | 646,292 | 0 | 4,200 | **657,292** | 7,083 | 27,777 | 0 | **34,860** | 3,942,432 | 972,223 |
| M2 (`2180-10-13`) | 6,000 | 644,565 | 0 | 5,218 | **655,783** | 6,886 | 27,006 | 0 | **33,892** | 4,564,323 | 945,217 |
| M3 (`2180-11-12`) | 5,000 | 761,159 | 191,922 | 6,246 | **964,327** | 6,892 | 26,256 | 0 | **33,148** | 5,495,502 | 918,961 |
| M4 (`2180-12-12`) | 5,000 | 745,822 | 0 | 7,536 | **758,358** | 7,144 | 25,526 | 0 | **32,670** | 6,221,190 | 893,435 |
| M5 (`2181-01-11`) | 4,600 | 393,324 | 0 | 8,785 | **406,709** | 7,281 | 24,817 | 0 | **32,098** | 6,595,801 | 868,618 |
| M6 (`2181-02-10`) | 4,600 | 149,205 | 199,539 | 9,722 | **363,066** | 7,347 | 24,128 | 0 | **31,475** | 6,927,392 | 844,490 |
| **6-Mo Total** | **32,000** | **3,340,367** | **391,461** | **41,707** | **3,805,535** | **42,633** | **155,510** | **0** | **198,143** | **+3,607,392** | **-155,510** |

### Seed 222 — Sora Tanaka (`house-28`, Tanaka Holdings, 200 shares, `usna-finance`)

| Month (End Date) | Water Royalty | Firm Dividends | Bank Div. | Deposit Int. | **Total IN** | Loan Service | House Spend (Category) | **Total OUT** | End Liquid Wealth | End Debt |
|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|
| M1 (`2180-09-13`) | 6,800 | 648,482 | 0 | 4,200 | **659,482** | 34,860 | 598,649 (`living_staff`) | **633,509** | 3,345,973 | 972,223 |
| M2 (`2180-10-13`) | 5,600 | 695,823 | 0 | 4,200 | **705,623** | 33,892 | 497,472 (`grown_food`) | **531,364** | 3,520,232 | 945,217 |
| M3 (`2180-11-12`) | 5,600 | 790,450 | 193,381 | 4,200 | **993,631** | 33,132 | 554,804 (`grown_food`) | **587,936** | 3,925,927 | 918,961 |
| M4 (`2180-12-12`) | 6,200 | 857,980 | 0 | 4,200 | **868,380** | 32,540 | 722,662 (`living_staff`) | **755,202** | 4,039,105 | 893,435 |
| **4-Mo Total** | **24,200** | **2,992,735** | **193,381** | **16,800** | **3,227,116** | **134,424** | **2,373,587** | **2,508,011** | **+719,105** | **-106,565** |

### Do I Believe This Budget? **No.**
1. **Zero baseline living costs, zero tax, zero duty shifts:** Thirteen people in an Outer Ring estate (`house-15`) lived for six months paying **`0` rent, `0` food, `0` power, `0` water, `0` income tax** (while ordinary workers pay `20.9%`), and **`0` share duty shifts** across 200 founding shares.
2. **Water royalties are a rounding error (`0.84%`):** Lore (`docs/history.md`) says old families live off water. In practice, Kassa Estate got `32,000` scrip in water royalties over 6 months vs. `3,340,367` in firm dividends (`repair-yard` alone paid `1.34M`, `ceres-vats` `861k`, `ceres-credit` `391k`).
3. **Absurd single-bucket spending spikes:** Sora Tanaka spent **`1,052,276` scrip on `grown_food` in 60 days** (`1,594` scrip/person/day for 11 people—`531×` the 3-scrip vat meal price) while spending `0` on household staff in those two months, then `722,662` on staff and `0` on food the next month. Dev Nair (`house-17`, Seed 221) spent `1,779,334` on `drugs` in 6 months (`9,566` doses at 186/dose for 12 people).
4. **Idle-cash bug for active spenders:** Because cash-to-deposit sweeps run only inside `if choice == "hoard":` (`engine.py:3804`), Sora Tanaka left `1,519,105` scrip rotting in `0%`-interest cash while his deposit sat frozen at `2,520,000` (`4,200`/mo interest).

---

## 7. Faults (Most Serious First)

1. **Leading Houses Are Completely Invisible to the Public API and Fishbowl**
   - **Seed/Date:** Seed `221` & `222`, `2180-08-14` (Day 0 onward).
   - **Numbers:** `60` houses controlling `12,000` shares (`20%` of Ceres's founding shares) and `~210M` opening liquid wealth appear nowhere in `Station.snapshot()` (`10` keys, no `houses`), `Station.person(id)` (`5,000` residents, `0` shareholders/house heads), or `tools.watch`. `27` house heads on Seed 221 merely collide by string name with poor `res-XXXX` workers.
   - **Reproduce:** `s = Station.new(221, 5000); assert 'houses' not in s.snapshot(); assert not any(s.person(p['id']).get('shares') for p in s.snapshot()['people'])`.

2. **Exiting Ceres (`left_ceres`) Freezes Bank Debt Unpaid Forever While Keeping Founding-Share Water Royalties**
   - **Seed/Date:** Seed `221`, Days `30 → 150` (`2180-09-13` to `2181-01-11`).
   - **Numbers:** After `house-15` borrows `4,627,777` to reach `debt=5,600,000` (`debt_cap = 200 * 28,000`) and executes `left_ceres` (`exited=True`, wiring `7,284,677` to Europe), `_run_monthly_houses()` filters `active = [h for h in self.houses.values() if not h.exited]` (`engine.py:3705`). Over Days `60, 90, 120, 150`, `debt` stays frozen at `5,600,000` with `missed_debt_months=0` (zero interest, zero principal, zero write-off, zero share seizure), while `cash` *grows* (`1,285,532 → 1,291,532 → 1,296,532 → 1,301,132 → 1,305,732`) from monthly `water-royalty` transfers (`engine.py:2862`).
   - **Reproduce:** On Seed 221 Day 30, issue loan to `house:house-15` up to `5,600,000`, transfer `85%` of `h.wealth` to `"europe"`, set `h.exited = True`, advance `120` days, inspect `h.debt` and `h.cash`.

3. **House `drugs` Purchases Do Nothing—Zero Goods Consumed, Zero Earth Drain, Zero Health/Mortality Effect**
   - **Seed/Date:** Seed `221`, Days `0–720` (`2180-08-14` to `2182-08-04`).
   - **Numbers:** Across 24 months, 23 houses spent **`86,764,100` scrip** on `drugs` (`house-15` spent `708,591` on `2181-09-08`; `house-17` spent `1,779,334` in 6 months). `engine.py:3848–3852` merely transfers cash into `clinic-spinning-ward.revenue_month`—consuming `0` units of `goods["drugs"]`, sending `0` scrip to America/Europe (violating `docs/economy.md`'s core Earth-drain loop; clinic profits instead recycle back to families as `family-dividend`), and never affecting `head_age` death odds (`engine.py:3758` kills at `head_age >= 88` with flat `30%` annual chance regardless of drug spending). Meanwhile `house-15` (age 84) skipped drugs for 12 straight months with zero consequence.
   - **Reproduce:** Inspect `engine.py:3848–3852` and `3757–3763`, or track `goods["drugs"].stock` and `partners["america"]` during `house-15`'s Month 13 spend on Seed 221.

4. **`House.rivals` Is Dead Data—Never Read Anywhere in the Codebase**
   - **Seed/Date:** Seed `221` & `222`, Day 0 onward.
   - **Numbers:** `_init_leading_houses()` assigns every house asymmetric circular rivals (`house-15 → ['house-16', 'house-17']`, while `house-16 → ['house-17', 'house-18']`), yet `grep -rn "\.rivals" methuselah/society/` returns **0 matches**. `_run_monthly_houses()` compares every house only against the global 60-house mean `peer_st_avg` (`engine.py:3709`).
   - **Reproduce:** Run `grep -rn "\.rivals" methuselah/society/`.

5. **House `proxied_votes` Are Disconnected from `ShareRegistry` and Council Decisions**
   - **Seed/Date:** Seed `221`, Day 0–180 (`2180-08-14` to `2181-02-10`).
   - **Numbers:** All 60 houses start with `5–45` `proxied_votes` (`~1,500` total), yet `ShareRegistry.vote_tally()` reports `0` proxied votes on Day 0 (`Proxied founding votes shifted from 0 to 833` on `2180-09-13`). Buying votes via `debt_vote_buy` (`engine.py:3868–3874`) increments `h.proxied_votes` without calling `self.shares.grant_proxy()` or decrementing the seller cohort's shares, and `_run_monthly_council_budget()` never reads `h.proxied_votes`. Worse, on house debt default (`engine.py:3746`), `got_px` (proxies taken on the house's *own* 200 shares) is subtracted from `h.proxied_votes` (other people's votes).
   - **Reproduce:** Compare `sum(h.proxied_votes for h in sim.houses.values())` on Seed 221 Day 0 with `sim.shares.vote_tally()["proxied_total"]` (`0`).

6. **Ruined Founding Shares Sell for 500–630 Scrip Despite Yielding ~3,300 Scrip/Month (~6,000% Annual Yield)**
   - **Seed/Date:** Seed `221`, `2181-04-11` (`2` shares for `1,200` scrip), `2181-09-08` (`3` shares for `1,530` scrip = `510`/share); Seed `222`, `2181-06-10` (`3` shares for `3,420`).
   - **Numbers:** Each founding share paid `house-15` `3,286` scrip in Month 1 (`657,292 / 200`) and `19,028` scrip over 6 months, yet `sale_p = max(500, adv_per_share * 3)` (`engine.py:4348`) prices shares solely off `last_water_royalty_per_share` (`23–34` scrip/mo), ignoring `99%` of share income (`family-dividend` + `bank-dividend`). Only `america` or `occator-refinery` can buy them.
   - **Reproduce:** Advance Seed 221 to Day 240 (`2181-04-11`) and read `events_since` for `"Ruined shareholders sold"`.

7. **2151 Water Agreement Expiry Is a Non-Event Because Market Water Already Fell to the Treaty Floor in Month 1**
   - **Seed/Date:** Seed `221`, `2180-09-11` (Day 28) and `2181-08-14` (Day 365).
   - **Numbers:** `water_contract.fixed_price = 12`; `goods["water"].price` opened at `14` and fell to **`12`** by Day 28 (`2180-09-11`). When the 30-year treaty expired on `2181-08-14` (`seq 59`), market water was already `12` (`water_p=12`, `prop_p=20` still at Day 720), producing zero price shift, zero royalty spike, and zero political crisis.
   - **Reproduce:** Advance Seed 221 to Day 370 and check `goods["water"].price` at Days 0, 28, 365, 370.

8. **Sponsored Games' "Temporary Jobs" Are Phantom Numbers and Events Fire Nothing on Event Day**
   - **Seed/Date:** Seed `221`, `2180-11-12` (announced Day 90, scheduled Day 106 = `2180-11-28`) and `2181-01-11` (announced Day 150, scheduled Day 168 = `2181-01-29`).
   - **Numbers:** Raza House's `1,841` temp jobs and Lindqvist House's `2,237` temp jobs are `min(temp_pool, budget // 450)` metadata only (`engine.py:3892`). On Days 105→112 (`employed=850,794`, `seeking=117,446`) and Days 161→168 (`employed=842,884`, `seeking=124,673`), employment changed by **`0`**, and neither scheduled event date emitted an event or moved any resident to the venue.
   - **Reproduce:** Step Seed 221 across Days 105–107 and inspect `snapshot()['totals']` and `events_since()`.

9. **Standing & Threat Bonuses Are Flat Regardless of Spend Amount; `venture_loan` and `public_works` Have Broken Mechanics**
   - **Seed/Date:** All seeds, every monthly tick (`engine.py:3830–3918`).
   - **Numbers:** `event_sponsorship` gives `+4.2` standing and `-8.0` threat whether `budget` is `4,500` or `1,300,000`. `public_works` gives `+3.8` standing and `-10.0` threat for `100` scrip—and never improves `air_health` or `equipment_health`. `venture_loan` creates no loan, no equity, and `0` repayment. `debt_vote_buy` has no `600` client cap.
   - **Reproduce:** Inspect `engine.py:3830–3918`.

10. **27 of 60 Houses Spend Zero for 6 Months; All 60 Open With Identical Shares/Debt and Only Two Wealth Buckets**
    - **Seed/Date:** Seed `221`, Days `0–182`.
    - **Numbers:** Every house opens with `shares=200`, `debt=1,000,000`, and either `(800k, 2.52M)` or `(1.14M, 2.72M)`. After 182 days, `27/60` houses have `spend_by_cat == {}` (still `13/60` after 24 months), and `house-15`, `house-04`, and `house-58` held identical cash/deposit/debt down to the single scrip at Month 1 (`811,216 / 3,131,216 / 972,223`).
    - **Reproduce:** Save Seed 221 on Day 0 and Day 182 and inspect `houses`.

---

## 8. MISSING Choices (Ranked by Impact on This Life)

1. **Direct Council & Water Agreement Politics (Vote, Lobby, Form Blocs, Set Treaty Terms):** A founding house controls 200+ votes, yet cannot vote on taxes, Council contracts, the Closing, or the `2181-08-14` Water Agreement renewal/price. Without real voting stakes, votes and proxied votes are decorative counters.
2. **Real Bilateral Rivalry & Client Poaching:** Let a house head target a specific rival house (outbid their games on the same date, poach their clients with better retainers, call in their debts, or ally via marriage/coalition) instead of comparing against a 60-house global average.
3. **Real Debt & Capital Management (Prepay Loans, Lend to Ventures for Equity/Interest, Buy Distressed Shares):** Sitting on `6.9M` cash while forced to trickle `24k/mo` on an `844k` loan, unable to buy `510`-scrip distressed founding shares or take real equity/interest on `venture_loan`, strips out the core merchant-republic financial game.
4. **Named Heirs & Succession Politics:** Four heirs and `elder_grip=0.864` are two numbers on a dataclass, not real residents who can be given stipends, assigned the monthly share duty shift, married into rival houses, sent to Earth clinics, or plot against an 84-year-old elder who hoards `12.9M`.
5. **Custom Spend Allocation (Multi-Category Monthly Budgets & Variable Event Scope):** Real houses pay staff, buy food, maintain long-life doses, *and* fund gifts or events in the same month—not one all-or-nothing category roll (`0` on food while spending `722k` on staff, or `1.05M` on lettuce while spending `0` on staff).
6. **Direct Share-Proxy Brokerage & Duty-Shift Contracts:** Negotiate directly with checked-out smallholders to hold their proxies (competing against USNA Finance) or hire named newcomers for the 200 monthly duty shifts—creating real exposure to the disputed duty clause.
7. **Visible House Ledger in `Station` API / `tools.watch`:** Expose houses, their heads (as real `people` entries), shareholdings, rivals, and upcoming sponsored events in `snapshot()` and `watch`.

---

## 9. Exploits Found (Kash's Rule: Smartest Legal & Crooked AI Routes)

### Smartest Legal Route Exploits
1. **Micro-Budget Flat-Bonus Farming (`100`–`4,500` Scrip for Full Standing & Threat Reset)**
   - **Mechanism:** In `engine.py:3882–3918`, standing and threat effects are fixed constants independent of `budget`.
   - **Steps:** (a) Spend `100` scrip on `public_works` (`+3.8` standing, `-10.0` threat) or `4,500` scrip on a minimum 10-job `event_sponsorship` (`+4.2` standing, `-8.0` threat, `+2` clients) once per month; (b) spend `175,000` once on `gifts_clients` (`+350` clients at `500`/client, hitting the `600` client cap immediately); (c) skip `drugs` completely (zero health/mortality penalty) and sweep `100%` of tax-free dividends (`~400k–960k/mo`) into `ceres-credit` deposits.
   - **Result & Counterplay:** Permanently pins standing at `100.0`, clients at `600`, and threat at `0.0` for **`4,500` scrip/month (<1% of income)** while compounding `~7.5M+/yr` completely tax-free. **Zero counterplay exists.**

2. **Uncapped Client & Phantom-Vote Printing via `debt_vote_buy`**
   - **Mechanism:** `engine.py:3868–3874` prices each vote at `max(500, last_water_royalty_per_share * 10 + 400)` (`630–740` scrip on Seed 221), adds `gain_v * 2` to `h.clients` with **no `600` cap**, and prints `h.proxied_votes` without reducing any cohort's shares.
   - **Steps:** On Seed 221 Month 1 (`wRoy=34`, cost `740`/vote), spend `500,000` on `debt_vote_buy` → immediately gain `+675` phantom proxied votes and `+1,350` clients (exceeding the `600` cap on `gifts_clients`/`event_sponsorship` by `2.25×`). Repeat monthly; there is no supply cap or counter-bidder.

### Crooked Route Exploits
3. **Borrow Max & Exit to Europe (Permanent Zombie Loan + Free Perpetual Water Royalties)**
   - **Mechanism:** `_issue_loan` for houses (`engine.py:3814–3818`) does no credit/DSTI/collateral underwriting beyond `debt < h.shares * 28_000` (`5,600,000`), and `left_ceres` (`engine.py:3926–3933`) sets `h.exited = True`, which excludes the house from debt service (`engine.py:3705`) while leaving its 200 shares active in `ShareRegistry` (`engine.py:2862`).
   - **Steps (verified on Seed 221, `house-15`, Days 30–150):**
     1. On Day 30, borrow `4,627,777` from `ceres-credit` up to `debt=5,600,000`.
     2. Liquidate deposit to cash (`8,570,209` total) and execute `left_ceres` (`85%` = `7,284,677` transferred to `europe_assets`, `exited=True`).
     3. Advance 4 months (Days 60–150).
   - **Result & Counterplay:** Bank debt stays frozen at **`5,600,000`** with `missed_debt_months=0`, zero interest paid, zero write-off, and zero share seizure. Meanwhile `house-15` keeps `7,284,677` untouchable in Europe *and* continues collecting `4,600–6,000`/month in Ceres water royalties (`cash` rose `1,285,532 → 1,305,732`). **Zero counterplay exists.**

4. **Offshore Asset Stripping Ahead of Bank Default**
   - **Mechanism:** `europe_transfer` moves unlimited cash into `h.europe_assets`, which Ceres banks cannot attach on default (`engine.py:3737–3750`). Even if a non-exited house defaults every 3 months, the worst penalty is a `1/3` debt write-off (free debt forgiveness!) and a temporary 2-year proxy on `<=50` shares while **keeping 100% of `family-dividend` payouts** (`engine.py:2942–2946` pays dividends on `h.shares` regardless of proxy!).
   - **Counterplay:** None—European assets are immune, shares are never foreclosed on domestic bank default, and dividends keep flowing even on proxied shares.

---

## 10. One Change I Would Make First

**Replace the disconnected single-category `House` ledger with real house-head `Person` actors whose spending, debt, taxes, long-life drug consumption, bilateral rivalries, and `ShareRegistry` votes obey the exact same economic and survival rules as everyone else—with scale-proportional returns instead of flat bonuses.**

Fixing this one architectural seam solves the five deepest failures at once:
1. Houses become visible and playable through `Station.snapshot()`, `Station.person()`, and `tools.watch`.
2. Long-life drugs actually consume Earth `drugs` inventory, drain wealth to America/Europe, and keep an 84-year-old matriarch alive (or kill her if she hoards).
3. Houses pay baseline rent, meals, taxes, and share duty shifts every month, making hoarding, debt, and patronage real tradeoffs instead of tax-free compounding.
4. Standing, threat, and client effects scale with real spending (killing the 100-scrip `public_works` and 4,500-scrip games exploits) and read real `rivals` and `ShareRegistry` votes so Council politics and games actually matter.
5. Exiting Ceres cannot walk off with an uncollected `5.6M` zombie loan while keeping Ceres founding shares.
