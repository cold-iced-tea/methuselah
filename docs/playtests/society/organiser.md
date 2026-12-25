# Playtest Report: The Organiser (Voteless Worker)

- **Role:** A voteless worker organising others for pay, cheaper food or the vote. Find out whether anger can become anything.
- **Seeds:** `229` (28 weeks / 196 days: `2180-08-14` to `2181-02-26`), `230` (18 weeks / 126 days: `2180-08-14` to `2180-12-18`), both at `residents=5000`.
- **Short verdict:** **Anger cannot become anything.** Not only does the simulation lack every mechanic for organising, bargaining, striking, protesting food prices, or contesting the vote, its individual-resident economy is so disconnected from the macro station that a 19-year-old dock loader has nothing to be angry about—he saves 56% of his gross wage on Old Company Decks and moves into the elite Outer Rings Terrace by Week 16 while his employer cuts posted dock wages 11% without touching his paycheck.

---

## The Story of the Life (Seed 229)

On 14 August 2180, Tunde Bhatt was nineteen, lived on Old Company Decks 3, and loaded cargo for the Dock Hiring Hall at 54 scrip a shift with 145 scrip in his pocket and no debt. His mother Meera worked manifests at the Port Office from Inner Rings Commons; Wanjiru Lindqvist ran a noodle counter at the docks; his neighbor Dov Amadi was fifty and unemployed.

The next morning, Dov took a clerk's desk at the Civic Registry. Tunde worked six days a week, paid 3 scrip a day in rent and 6 scrip for vat food, and banked nearly 800 scrip a month. On 13 September, Hiring Hall shed 1,117 dockers and cut its posted wage to 53, while Deshmukh Kin spent 901,800 scrip on apprentice trials and 841 founding shares were proxied away. Tunde's own shift pay stayed at 54.

Month by month, unemployment across Ceres rose from 90,164 to 125,532, Hiring Hall cut posted dock pay five more times down to 48, food vats shed 1,380 workers, and proxied founding votes marched from 0 to 5,068. None of it touched Tunde. On 12 November, with 2,480 scrip saved for a berth off Ceres, he stayed for his mother. Seven days later he moved to Inner Rings Commons; a week after that to Middle Rings Plaza; on 3 December he took a terrace home in the Outer Rings alongside Council Member Kofi Venkataraman.

On 12 December he fell ill for three days, paid 75 scrip at the Spinning Ward Clinic, and worked a full shift on his final sick day. In February 2181 vat food jumped from 3 to 4 scrip a meal. Tunde's skills—420 in cargo handling, zero-g rigging, and station stewardship—had not gained a single point in six and a half months. None of his three relationships changed by one point of trust. By 26 February 2181 he sat in the Outer Rings with 3,756 scrip, no vote, no coworkers he knew by name, and no grievance the station could hear.

*(Word count: 335 words. Every fact above occurred verbatim in Seed 229.)*

---

## Character Choice & Starting State

**Chosen person:** `tunde-bhatt` (**Tunde Bhatt**), age 19, written resident.
- **Starting state (`2180-08-14`, identical on Seeds 229 & 230):**
  - **Home:** `old-company-decks-3` (cheapest company-owned bunk decks)
  - **Employer / Title / Wage:** `hiring-hall` (`Dock Hiring Hall`, 43,605 staff), `Dock loader`, `54` scrip/shift (`6` shifts/week, Mon–Sat)
  - **Finances:** `145` cash, `0` deposit, `0` debt, `bank_id = usna-finance` (Seed 229 & 230), `credit_score = 100`
  - **Health / Ambition:** `health = 92`, `ambition = save-for-berth`
  - **Skills:** `cargo-handling: 420`, `zero-g-rigging: 420`, `station-stewardship: 420`
  - **Ties:** `meera-bhatt` (`mother`, trust `50`, `port-office`, `inner-rings-commons`), `wanjiru-lindqvist` (`patron`, trust `35`, `wanjiru-counter`, `middle-rings-plaza`), `dov-amadi` (`neighbor`, trust `20`, unemployed, `old-company-decks-3`)

**How Tunde (and the whole 5,000-person pool) falls short of the role:**
1. **No political or organising ambition exists anywhere in Ceres.** Across all 5,000 residents on Seed 229, only six ambitions exist (`save-for-berth`: 1,227, `steady-living`: 1,107, `learn-trade`: 1,079, `move-up-ring`: 822, `pay-off-debt`: 386, `buy-bot`: 379). Tunde starts wanting to leave Ceres (`save-for-berth`), not fix it.
2. **Voting/share status is invisible on individuals.** `Station.person(id)` exposes no `has_share`, `can_vote`, or `faction` field. You know Tunde is voteless only from lore.
3. **Zero workplace ties.** Despite working in a 43,605-strong Hiring Hall, Tunde has zero `colleague` ties. Generated workers have at most 2 outgoing ties total (2,122 have 1; 2,849 have 2).

---

## Three Best Moments and Three Dullest Stretches

### Three Best Moments
1. **2180-11-12 (Seed 229, Day 90) — Staying for his mother:** Tunde hit `2,480` scrip (his berth threshold) and logged: *"Saved 2,480 scrip for a berth, but stayed on Ceres for Meera Bhatt (mother)."* It was the single moment his life felt connected to another human being and gave an organiser-in-waiting a reason to fight for Ceres rather than flee it. (Ruined 21 days later when he moved past her ring into the Outer Rings.)
2. **2180-09-13 (Seed 229, Day 30) — First real station-wide shock:** In one monthly tick, Hiring Hall laid off 1,117 dockers and cut posted pay `54 → 53`, total station joblessness jumped `+20,151` (`90,151 → 110,302`), 841 founding votes were proxied to companies, and `Deshmukh Kin` burned `901,800` scrip on apprentice trials for "rival standing." As an organiser's raw material, that juxtaposition—mass layoffs next to vanity games and vote-buying—was sharp. (Nothing in the sim reacted to it.)
3. **2181-02-05 (Seed 229, Day 175) — Food price hike alongside dock wage cuts:** Vat food jumped +33% (`3 → 4` scrip/meal) right as Hiring Hall cut posted pay to `48` (`-11.1%`), `ceres-vats` trimmed 1,380 workers, and `median_savings` turned downward (`1,441 → 1,303`). On paper this is the exact spark for a food-and-wage walkout—except Tunde was already living comfortably in Outer Rings Terrace on a frozen 54-scrip paycheck.

### Three Dullest Stretches
1. **2180-08-21 to 2180-11-11 (Seed 229, Weeks 1–12, 82 days):** Eighty-two consecutive days of Tunde doing *literally nothing* except collecting `+34` or `+29` scrip/day and sweeping excess cash into deposits. Zero choices logged, zero skill gain, zero tie interactions, zero Council decisions, and only 10 events across the entire 1.5M-person station.
2. **2180-12-16 to 2181-02-26 (Seed 229, Weeks 18–28, 72 days):** After recovering from a 3-day illness on Day 123, Tunde logged zero choices for the final ten weeks of play. He sat in Outer Rings Terrace watching his balance tick mechanically from `2,979` to `3,756`, skills still frozen at `420`, ties still frozen at `50/35/20`, Council still silent (`0` decisions all run).
3. **2180-08-28 to 2180-11-19 (Seed 230, Weeks 2–14, 83 days):** An almost carbon-copy replay of Seed 229. After a 2-day illness on Day 13, Tunde logged zero choices for 83 straight days while the macro station repeated Seed 229's exact wage cuts (`54→53→52→51→50`), exact food/power/water prices, and nearly identical monthly proxy ticks (`0→840→1,686→2,523→3,369` vs Seed 229's `0→841→1,685→2,524→3,369`). Even when `Bhatt Line` sponsored dockside games for 975,149 scrip on Day 90, Tunde did not notice.

---

## Budget Check (Seed 229, Tunde Bhatt, Months 1–6)

Exact 30-day ledger reconstructed from daily `Station.person("tunde-bhatt")` snapshots (verified to `±0` scrip error):

| Month (Dates) | Home | Shifts | Gross Pay | Dep. Int. | Income Tax (20.9%) | Food (2/d) | Rent | Power+Water (q3d) | Clinic | Total Out | Net Change | End Wealth |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| M1 (`08-15..09-13`) | Decks 3 | 26 | 1,404 | 0 | 286 | 194 | 90 | 51 | 0 | 621 | **+783** | 928 |
| M2 (`09-14..10-13`) | Decks 3 | 26 | 1,404 | 0 | 286 | 180 | 90 | 51 | 0 | 607 | **+797** | 1,725 |
| M3 (`10-14..11-12`) | Decks 3 | 25 | 1,350 | 2 | 275 | 180 | 90 | 50 | 0 | 595 | **+757** | 2,482 |
| M4 (`11-13..12-12`) | D3→In→Mid→Out | 25 | 1,350 | 2 | 275 | 180 | 260 | 50 | 0 | 765 | **+587** | 3,069 |
| M5 (`12-13..01-11`) | Outer Rings | 24 | 1,296 | 2 | 264 | 180 | 540 | 50 | 75 | 1,109 | **+189** | 3,258 |
| M6 (`01-12..02-10`) | Outer Rings | 26 | 1,404 | 2 | 286 | 190 | 540 | 50 | 0 | 1,066 | **+340** | 3,598 |

**Do I believe this budget? No.** It breaks in four ways:
1. **Rents are absurdly cheap.** Old Company Decks 3 costs `90/month` (`3/day`, 6.4% of gross pay); even **Outer Rings Terrace** costs only `540/month` (`18/day`, 38.5% of a dock loader's pay), compared with `46/day` (`1,380/mo`) in `docs/economy-design.md` §11 and `80/day` (`2,400/mo`) in `docs/world-bible.md`.
2. **Individuals skip ~800 scrip/month of ordinary living costs that cohorts pay.** Cohorts pay `10.56 scrip/day` (`317/mo`) in `hh-service` (retail, transit, comms, culture, schooling, clinic, finance) plus `~490/mo` in `household-support` for dependents. Tracked individuals pay **0 scrip** for all of it—even when `p.dependents > 0`.
3. **Personal pay ignores employer wage cuts.** Hiring Hall cut its posted wage from `54` to `48` (`-11.1%`, `-156 scrip/mo`), but Tunde stayed at `54/shift` forever.
4. **Result:** A 19-year-old dock loader saves **56% of gross income** on Old Company Decks, upgrades three rings in 14 days, and lives comfortably in Outer Rings Terrace while saving `+340/month`. Across all 5,000 tracked individuals on Seed 229 Day 196, the **minimum** wealth is `592` scrip and the **median** is `6,272` scrip (`4.8×` the macro `median_savings` of `1,303`).

---

## Weekly Play Log

Every decision is tagged `[SUPPORTED]` (modelled in the world), `[MISSING]` (should be possible), or `[IMPOSSIBLE]` (rightly impossible right now).

### Seed 229 (28 Weeks: `2180-08-14` to `2181-02-26`)

- **W01 (`08-21`, d7):** Knows Hiring Hall pays 54, food just dropped 4→3, neighbor Dov got hired at Civic Registry on Day 1. Wants to map grievances on Decks 3. Pressed by thin 145→316 starting cash. **Decide:** Talk to dock coworkers and Deck 3 neighbors about pay and voting `[MISSING]`; work shifts `[SUPPORTED]`. **Sim:** Worked 6 shifts, banked `+171` (`316` total). Zero social contact.
- **W02 (`08-28`, d14):** Knows Ishaan Okafor already jumped to Outer Rings Terrace on Day 12. Wants a meeting spot at Wanjiru's Counter. Pressed by zero workplace ties. **Decide:** Meet dockers after shift at Wanjiru's Counter `[MISSING]`; ask Wanjiru to host a weekly workers' table `[MISSING]`. **Sim:** Worked shifts, banked `+185` (`501`). Wanjiru trust stuck at 35.
- **W03 (`09-04`, d21):** Knows he has no share or vote; mother Meera works at Port Office. Wants to learn who holds founding shares and how the duty clause works. Pressed by ignorance of the share register. **Decide:** Ask Dov at Civic Registry to check the share register and duty-shift rolls `[MISSING]`. **Sim:** Worked shifts (`681`). No contact with Dov or Meera.
- **W04 (`09-11`, d28):** Knows power ticked 5→6; savings hit 866. Wants to build a strike/mutual-aid kitty. Pressed by low dock pay (54 vs 74 at Occator). **Decide:** Start a shared Deck 3 mutual-aid fund `[MISSING]`; open a bank deposit `[SUPPORTED]`. **Sim:** Worked shifts (`866`). No collective fund exists.
- **W05 (`09-18`, d35):** Knows Hiring Hall cut **1,117 workers** (`43,605→42,488`) and cut posted pay `54→53`; station jobless jumped `+20,151` (`110,302`); Deshmukh Kin spent `901,800` on apprentice trials; 841 shares proxied to companies. Wants to rally laid-off dockers against the wage cut and vanity games. Pressed by mass layoffs at his own workplace. **Decide:** Call a Hiring Hall dockers' assembly `[MISSING]`; picket Deshmukh Kin's apprentice trials `[MISSING]`; demand Hiring Hall reverse the cut to 53 `[MISSING]`. **Sim:** Tunde's wage stayed `54`; he did nothing (`1,049`). Zero unrest events.
- **W06 (`09-25`, d42):** Knows 110,300 are seeking work while Council hoards 622M. Wants Council relief for laid-off dockers. Pressed by silence from Council. **Decide:** Draft a petition to Council Member Kofi Venkataraman (via Meera/Ishaan/Adaeze) `[MISSING]`. **Sim:** Moved 133 into deposit (`1,229` total). Zero Council activity.
- **W07 (`10-02`, d49):** Knows unemployed dockers have no union or representation. Wants to organise a Hiring Hall stewards' committee. Pressed by lack of formal channels. **Decide:** Recruit five dock loaders as shift stewards `[MISSING]`. **Sim:** Worked shifts (`1,414`). Still zero `colleague` ties.
- **W08 (`10-09`, d56):** Knows `top_tenth_share` sits near 47.4% while Deck 3 workers do hired duty shifts for checked-out families. Wants to use the 2105 duty clause as leverage for the vote. Pressed by disenfranchisement. **Decide:** Take a hired duty shift and publicly claim the vote attached to it `[MISSING]`. **Sim:** Worked shifts (`1,599`). Duty shifts happen only as silent cohort transfers.
- **W09 (`10-16`, d63):** Knows Hiring Hall cut posted pay *again* (`53→52`), unemployment climbed to `117,103`, and proxied votes doubled to `1,685`. Wants a dock slowdown. Pressed by second consecutive pay cut. **Decide:** Coordinate a 1-day cargo slowdown on bulk outbound berths `[MISSING]`. **Sim:** Tunde's wage still `54` (`1,779`). No slowdown possible.
- **W10 (`10-23`, d70):** Knows Chidi Okonkwo runs the Hiring Hall and has a liaison tie to Kofi Venkataraman. Wants to pressure Chidi directly. Pressed by Chidi's silence. **Decide:** Confront Chidi Okonkwo over dock wages and layoffs `[MISSING]`. **Sim:** Worked shifts (`1,964`). Zero interaction with Chidi.
- **W11 (`10-30`, d77):** Knows savings crossed `2,149`—nearly enough for a ship berth (`2,400`). Wants to decide whether to leave Ceres or stay and fight. Pressed by personal exit temptation vs collective solidarity. **Decide:** Commit to staying on Ceres and put savings toward organising instead of a berth `[MISSING]` (staying for family is `[SUPPORTED]`, funding a cause is `[MISSING]`). **Sim:** Worked shifts (`2,149`).
- **W12 (`11-06`, d84):** Knows unemployment holds at `117,103` with zero Council action (`642M` cash). Wants a public hearing. Pressed by political lockout. **Decide:** Beat the public drum / demand a Council floor hearing on unemployment `[MISSING]`; force a Council vote unilaterally without shares `[IMPOSSIBLE]`. **Sim:** Worked shifts (`2,329`).
- **W13 (`11-13`, d91):** Knows Hiring Hall cut pay a *third* time (`52→51`), jobless hit `118,497`, proxied votes hit `2,524`, `top_tenth_share` crossed `51.0%`. On Day 90 Tunde hit `2,480` scrip and chose to stay for Meera Bhatt. Wants to turn staying into action for Decks 3 and Inner Rings. Pressed by widening inequality. **Decide:** Stay on Ceres for Meera `[SUPPORTED]`; link Deck 3 dockers with Inner Rings port clerks through Meera `[MISSING]`. **Sim:** Stayed for Meera and flipped ambition to `move-up-ring` (`2,516`).
- **W14 (`11-20`, d98):** Knows he has `2,700` scrip while `median_savings` dipped `1,277→1,246`. Wants to stay rooted on Decks 3 (or live near Meera on Inner Rings) while organising. Pressed by sim's `move-up-ring` drive. **Decide:** Move to Inner Rings Commons near Meera `[SUPPORTED]`; refuse to abandon working-class ties `[MISSING]`. **Sim:** Day 97 upgraded to `inner-rings-commons` (`2,700`).
- **W15 (`11-27`, d105):** Knows rent rose only 1 scrip/day (`3→4`), now `4→7` if moving to Middle Rings. Wants to stay in Inner Rings and organise food-vat workers (`ceres-vats` sits in Inner Rings!). Pressed by sim's automatic housing ladder. **Decide:** Stay in Inner Rings and meet `ceres-vats` workers `[MISSING]`. **Sim:** Day 104 automatically upgraded to `middle-rings-plaza` (`2,870`).
- **W16 (`12-04`, d112):** Knows he is now being pushed into Outer Rings Terrace! Wants to reject bourgeois assimilation and donate surplus to unemployed neighbors. Pressed by absurdly low Outer Rings rent (`18/d`). **Decide:** Stay in Middle/Inner Rings and donate 1,000 scrip to a strike fund `[MISSING]`. **Sim:** Day 111 upgraded to **`outer-rings-terrace`** (`3,016`). A 19-year-old dock loader now lives on the elite terrace.
- **W17 (`12-11`, d119):** Knows he lives next to Council Member Kofi Venkataraman and founding houses on Outer Rings Terrace. Wants to use proximity to lobby or protest outside Council doors. Pressed by isolation. **Decide:** Canvass/picket Kofi Venkataraman's residence on Outer Rings Terrace `[MISSING]`. **Sim:** Worked shifts (`3,096`). Zero contact with Kofi.
- **W18 (`12-18`, d126):** Knows Hiring Hall cut pay a *fourth* time (`51→50`), jobless reached `122,265`, proxied votes hit `3,369`, `Mansour Holdings` spent `1,170,449` on a ring regatta, and Tunde fell ill on Day 120 (`health 78`). Wants paid sick leave and protest against regatta spending during layoffs. Pressed by 75-scrip clinic bill + lost shifts. **Decide:** Take clinic care `[SUPPORTED]`; demand employer sick-pay at Hiring Hall `[MISSING]`. **Sim:** Paid 75 scrip across Days 121–123 (`2,969`), worked a full shift on Day 123 while still paying clinic fee.
- **W19 (`12-25`, d133):** Knows Meera hit skill 200 (d129), Chidi hit Cargo Handling 200 (d129), Dov hit Civic Law 200 (d131)—while Tunde's own Cargo Handling is still stuck at `420` (`+0` in 4.5 months!). Wants skill progression or a steward's certificate. Pressed by invisible stagnation. **Decide:** Apprenticing/evening study in `station-stewardship` or `cargo-handling` `[MISSING for non-learn-trade ambition]` (only `learn-trade` ambition can enrol!). **Sim:** Worked shifts (`3,049`). Zero skill gain.
- **W20 (`2181-01-01`, d140):** Knows Council sits on `780M` cash while `122,265` are jobless (`0` Council decisions). Wants to organise a New Year march to Ceres Council. Pressed by total civic inertia. **Decide:** Organise a New Year demonstration at `ceres-council` `[MISSING]`. **Sim:** Worked shifts (`3,129`).
- **W21 (`01-08`, d147):** Knows `top_tenth_share` is `51.9%`. Wants to build a coalition across Hiring Hall and Retail Guild (lowest pay: `50`). Pressed by lack of inter-firm communication. **Decide:** Form a cross-workplace labour council `[MISSING]`. **Sim:** Worked shifts (`3,204`).
- **W22 (`01-15`, d154):** Knows Hiring Hall cut pay a *fifth* time (`50→49`), `ceres-vats` laid off 704 workers (`36,138→35,434`) and cut pay `57→56`, proxied votes hit `4,216`, and **two** houses threw million-scrip spectacles on the same day (`Haddad Line` `1,053,000` procession + `Okafor Holdings` `908,100` winter bazaar). Wants a joint docks + food-vats strike! Pressed by converging food-sector and dock layoffs. **Decide:** Call a joint Hiring Hall + Ceres Food Vats walkout `[MISSING]`; boycott house spectacles `[MISSING]`. **Sim:** Worked shifts (`3,286`). Zero reaction anywhere.
- **W23 (`01-22`, d161):** Knows jobless reached `124,281` (`12.8%`). Wants to organise unemployed workers at the Hiring Hall gates. Pressed by swelling jobless pool. **Decide:** Set up an unemployed workers' union at `hiring-hall` `[MISSING]`. **Sim:** Worked shifts (`3,366`).
- **W24 (`01-29`, d168):** Knows his personal wealth (`3,441`) is now `2.4×` the macro median (`1,441`). Wants to use savings to fund a pamphlet/comms campaign on `ceres-comms`. Pressed by having money with no civic outlet. **Decide:** Buy airtime / print broadsheets via `ceres-comms` demanding the vote `[MISSING]`. **Sim:** Worked shifts (`3,441`).
- **W25 (`02-05`, d175):** Knows **food jumped +33% (`3→4` scrip/meal)**! Wants immediate food-price action before families miss meals. Pressed by rising meal cost (`6→8/day`). **Decide:** Demand Council food subsidy or vat-co-op price cap `[MISSING]`; organise a vat-floor work-to-rule `[MISSING]`. **Sim:** Worked shifts (`3,521`); `median_savings` fell `1,441→1,414`.
- **W26 (`02-12`, d182):** Knows Hiring Hall cut pay a *sixth* time (`49→48`), `ceres-vats` cut another 726 jobs (`35,434→34,708`) and pay (`56→55`), jobless hit `125,532`, proxied votes hit `5,068`, and `median_savings` dropped sharply (`1,414→1,337`). Wants an all-out station strike for food, pay, and voting rights! Pressed by simultaneous wage cuts, layoffs, and food inflation. **Decide:** Call a general strike across Docks and Food Vats `[MISSING]`; seize a founding certificate by force `[IMPOSSIBLE]`. **Sim:** Worked shifts (`3,589`). Still paid `54`. Zero events except the routine monthly proxy log.
- **W27 (`02-19`, d189):** Knows Dov Amadi left Civic Registry (`50`) for `ceres-power` (`78/shift`) on Day 187, and `median_savings` slid again (`1,337→1,317`). Wants to check whether switching to a high-leverage utility (`ceres-power` or `ishaan-air-plant`) gives more bargaining leverage. Pressed by futility at Hiring Hall. **Decide:** Switch jobs to `ceres-power` or `ishaan-air-plant` for strategic leverage `[SUPPORTED as random RNG job switch, MISSING as player-chosen strategy]`. **Sim:** Stayed at Hiring Hall (`3,650`).
- **W28 (`02-26`, d196):** Knows 6.5 months have passed with `0` Council decisions, `0` strikes, `0` protests, `0` skill gain, and `0` trust change. Wants a verdict on whether anger can become anything on Ceres. Pressed by structural dead end. **Decide:** File a formal constitutional challenge on the 2105 duty clause `[MISSING]`. **Sim:** Worked shifts (`3,756`, `health 85`, Outer Rings Terrace).

### Seed 230 (18 Weeks: `2180-08-14` to `2180-12-18`)

- **W01 (`08-21`, d7):** Same start (`145` cash, Decks 3, Hiring Hall `54`). Dov & Jorgen again hired at `civic-registry` Day 1; Ishaan moves to Middle Rings Day 5. **Decide:** Organise dockers `[MISSING]`; work `[SUPPORTED]`. **Sim:** `316` cash.
- **W02 (`08-28`, d14):** Fell ill Day 13 (`2` days off, clinic fees, `health 90`). Ishaan already in Outer Rings Day 12. **Decide:** Demand sick pay `[MISSING]`; rest/clinic `[SUPPORTED]`. **Sim:** `433` cash.
- **W03–W04 (`09-04..09-11`, d21–28):** Food `3`, power `5→6`. **Decide:** Build Deck 3 tenant committee against `deck-housing` `[MISSING]`. **Sim:** `588 → 773` cash.
- **W05 (`09-18`, d35):** Same Day-30 shock as Seed 229: Hiring Hall cuts `1,076` jobs (`43,568→42,492`) and pay `54→53`; jobless `+21,092` (`111,281`); `840` proxies signed. **Decide:** Call dock assembly against layoffs `[MISSING]`. **Sim:** Tunde wage still `54` (`956` cash).
- **W06–W08 (`09-25..10-09`, d42–56):** Quiet bleed; Council `596M` (`0` decisions). **Decide:** Petition Council for jobless relief `[MISSING]`. **Sim:** `1,136 → 1,321 → 1,506` total.
- **W09 (`10-16`, d63):** Hiring Hall cuts pay `53→52`, jobless `116,179`, proxies `1,686`, `Sharma Estate` throws `910,800`-scrip harvest supper. **Decide:** Picket Sharma supper for dock wages `[MISSING]`. **Sim:** `1,686` total, zero reaction.
- **W10–W12 (`10-23..11-06`, d70–84):** Zero events station-wide for 3 weeks. Dov falls ill Day 85. **Decide:** Help Dov with medical costs `[MISSING—Dov had >1,500 scrip anyway!]`; organise Hiring Hall `[MISSING]`. **Sim:** `1,871 → 2,056 → 2,236`.
- **W13 (`11-13`, d91):** Hiring Hall cuts pay `52→51`, jobless `117,663`, proxies `2,523`, **`Bhatt Line` spends `975,149` on dockside games** (random surname collision with Tunde!). Jorgen jumps to Repair Yard (`73/shift`) on Day 90. **Decide:** Confront `Bhatt Line` at the dockside games `[MISSING]`. **Sim:** `2,423` total, no reaction.
- **W14 (`11-20`, d98):** Day 97 Tunde hits `2,574`, stays for Meera Bhatt, flips to `move-up-ring`. **Decide:** Stay for Meera `[SUPPORTED]`; invest savings in organising `[MISSING]`. **Sim:** `2,608` total.
- **W15–W17 (`11-27..12-11`, d105–119):** Exact replay of Seed 229 (shifted +7d by the Day-13 illness): Day 104 Inner Rings, Day 111 Middle Rings, Day 118 **Outer Rings Terrace**. **Decide:** Refuse luxury gentrification, stay with Decks 3 `[MISSING]`. **Sim:** Moved straight to Outer Rings Terrace (`3,108`).
- **W18 (`12-18`, d126):** Hiring Hall cuts pay `51→50`, jobless `118,859`, proxies `3,369` (identical integer to Seed 229 Day 120!), `top_tenth_share` `52.8%`, `0` Council decisions. **Decide:** Demand vote reform `[MISSING]`; seize Council seats `[IMPOSSIBLE]`. **Sim:** `3,185` total in Outer Rings Terrace, skills still `420`, ties still `50/35/20`.

**Decision tally across 46 weekly turns:** `SUPPORTED`: 7 (mostly passive shift work, clinic care, staying for mother, ring upgrade) | `MISSING`: 38 (every single organising, bargaining, protesting, political, mutual-aid, and solidarity action) | `IMPOSSIBLE`: 2.

---

## Faults (Most Serious First)

### 1. Zero Politics, Collective Action, or Worker Agency — Anger Cannot Become Anything
- **Seeds & Dates:** `229` (`2180-08-14`..`2181-02-26`, 196d) and `230` (`2180-08-14`..`2180-12-18`, 126d).
- **Exact numbers:** Across 196 days on Seed 229—with `+35,368` newly unemployed (`90,164 → 125,532`), `6` Hiring Hall wage cuts (`54 → 48`), `1,380` food-vat layoffs, a `+33%` food price jump (`3 → 4`), `5,068` shares proxied away, and `4` million-scrip house spectacles—there were **`0` strikes, `0` protests, `0` petitions, `0` union/organising events, and `0` Council decisions** (`24` total station events of any kind). In engine code (`methuselah/society/engine.py:3770-3776`), a house `"strike"` is only an invisible counter `h.strike_months` that never emits an event or halts production; `"pressure from below"` (`engine.py:3982`) is a passive formula on macro `unemp_rate` and `median_savings` that ignores food prices and never activates while Council cash sits inside `[65%, 115%]` of its 3-month reserve. The 2105 duty clause (`engine.py:4309-4316`) is a silent `44`-scrip/share/month cohort transfer with zero legal or political dispute.
- **Reproduce:**
  ```python
  from methuselah.society.api import Station
  s = Station.new(229, 5000); s.advance(196 * 1440)
  evs = s.events_since(0, 10000)
  print(len(evs), {e['kind'] for e in evs})
  # Output: 24 {'ship', 'games', 'votes', 'death', 'salvage'}
  ```

### 2. Severe Individual-vs-Cohort Economy Split — All 5,000 Tracked Individuals Get Rich and Flood Outer Rings Terrace
- **Seeds & Dates:** `229` (`2181-02-26`, d196) and `230` (`2180-12-18`, d126).
- **Exact numbers:** On Seed 229 Day 196, macro `median_savings` is **`1,303`** scrip, yet among the `5,000` tracked individuals, **minimum** wealth is `592`, P10 is `4,516`, **median is `6,272` (`4.8×` macro)**, and P90 is `7,898`. `outer-rings-terrace` more than tripled from `408` (`8.2%`) to **`1,359` (`27.2%` of all 5,000 residents)**, including **`452` low-wage workers earning `<= 60`/shift** (and 19-year-old dock loader Tunde Bhatt, who upgraded `Decks 3 → Inner → Middle → Outer` in 14 days: d97, d104, d111). Cause: `data/society/calibration_v2.json` sets `rents_by_place` to `2/3/4/7/18` (vs `10/11/18/46` in `docs/economy-design.md` §11), `_run_residents_day` (`engine.py:2474-2634`) charges individuals **`0` `hh-service`** (cohorts pay `317/mo`) and **`0` dependent support** (cohorts pay `~490/mo`), and `_pursue_ambition` (`engine.py:2652`) lets anyone earning `>= 32/shift` with `>= 900` scrip move into Outer Rings Terrace with no housing capacity cap.
- **Reproduce:**
  ```python
  from methuselah.society.api import Station
  s = Station.new(229, 5000); s.advance(196 * 1440)
  ps = [s.person(p['id']) for p in s.snapshot()['people']]
  w = sorted(p['money'] + p['deposit'] for p in ps)
  print("macro_med=", s.snapshot()['totals']['median_savings'], "indiv_min/med=", w[0], w[2500],
        "outer=", sum(p['home'] == 'outer-rings-terrace' for p in ps))
  # Output: macro_med= 1303 indiv_min/med= 592 6272 outer= 1359
  ```

### 3. `idx % 7 == 6` Rest-Day Bug Permanently Freezes On-the-Job Skill Gain for 1/7 of All Residents (Including Tunde Bhatt)
- **Seeds & Dates:** `229` (d1–196) and `230` (d1–126); affects every seed.
- **Exact numbers:** On Seed 229 Day 196, among employed non-apprentice residents:
  - `idx % 7 in {0, 1, 2, 3, 4, 5}`: **`3,436 / 3,436` (`100.0%`)** gained skill.
  - `idx % 7 == 6`: **`0 / 576` (`0.0%`)** gained a single point of skill!
  - Four of the 29 hand-written residents are permanently cursed: `emeka-sorensen` (`idx=6`), `jorgen-maki` (`idx=13`), `noor-rahman` (`idx=20`), and `tunde-bhatt` (`idx=27`).
  - Cause: `engine.py:2524-2541` runs weekly skill gain inside `if (p.routine.days_mask & (1 << dow)):` gated by `idx % 7 == slot` (`slot = self.day % 7`). Because `2180-08-14` is Monday, `slot == 6` *always* falls on Sunday (`dow == 6`), when bit 6 of `days_mask = 0b0111111` is `0`.
- **Reproduce:**
  ```python
  from methuselah.society.api import Station
  s = Station.new(229, 5000); before = dict(s.person('tunde-bhatt')['skills'])
  s.advance(196 * 1440); after = s.person('tunde-bhatt')['skills']
  print(before, after, before == after)  # True (all 420 -> 420)
  ```

### 4. Individual Wages Are Permanently Frozen When Employers Cut or Raise Pay
- **Seeds & Dates:** `229` (d30–196) and `230` (d30–126).
- **Exact numbers:** By Seed 229 Day 196, **`3,829` of `5,000` residents (`76.6%`)** have `p.wage != employer.wage`. Hiring Hall cut posted pay six times (`54 → 53 → 52 → 51 → 50 → 49 → 48`), yet Tunde and Chidi still draw `54/shift` every workday because `p.wage` is copied once at hiring and never synced with `e.wage`.
- **Reproduce:**
  ```python
  from methuselah.society.api import Station
  s = Station.new(229, 5000); s.advance(196 * 1440)
  ew = {e['id']: e['wage'] for e in s.snapshot()['employers']}
  print("tunde:", s.person('tunde-bhatt')['wage'], "hiring-hall:", ew['hiring-hall'],
        "mismatch:", sum(s.person(p['id'])['wage'] != ew.get(p['employer'], 0) for p in s.snapshot()['people'] if p['employer']))
  # Output: tunde: 54 hiring-hall: 48 mismatch: 3829
  ```

### 5. Proxy-Advance Double-Dip + Silent Dictionary-Key Bug in Council Patronage
- **Seeds & Dates:** `229` (d30–196).
- **Exact numbers:** `1,486,560` scrip was paid out in `proxy-advance`, with `3,042` of `5,068` proxied shares (`60.0%`) held by `usna-finance`. Because `usna-finance.is_bank == True`, `engine.py:2865` (`not self.employers[r.proxy].is_bank`) sends `water-royalty` **back to the checked-out shareholder** instead of the proxy holder—and `proxy-advance` is never tracked or deducted as an advance receivable. Separately, in `_run_monthly_council_budget` (`engine.py:4174`), `self.shares.vote_tally().get("by_proxy", {})` looks up a nonexistent key (`ShareRegistry.vote_tally()` returns `"proxies"`, `shares.py:277`), so corporate proxy patronage always weights firms equally `[1, 1, 1, 1, 1]`. And `debt_vote_buy` (`engine.py:3864-3870`) invents `h.proxied_votes` without calling `self.shares.grant_proxy`.
- **Reproduce:** Inspect `sim.shares.vote_tally()` on Seed 229 d196 (`'proxies': {'usna-finance': 3042, 'occator-refinery': 2026}`, no `'by_proxy'` key) and `sim.ledger_by_reason['water-royalty-proxy']` (`217,364` vs `10,192,731` `water-royalty`).

### 6. Clockwork Determinism Across Seeds & Broken Written-Character Openings
- **Seeds & Dates:** `229` vs `230` (d1–126).
- **Exact numbers:** Across Seeds 229 and 230, Day 120 proxied votes are **literally identical (`3,369` vs `3,369`)**, Hiring Hall wages follow the exact same schedule (`54→53→52→51→50`), `food/power/water` prices are identical week-for-week, `dov-amadi` (starts with `ambition = pay-off-debt` while `debt = 0`!) and `jorgen-maki` both get hired at `civic-registry` on Day 1, `ishaan-okafor` upgrades to Middle Rings Day 5 and Outer Rings Day 12 on both seeds, and `petra-solis` ("Seal fitter and hull welder" on Old Company Decks 3) accumulates **`3,963,900` scrip in 196 days** from a 1% stake in the entire 46,601-worker Repair Yard monopoly. Also, on the final day of illness (`engine.py:2503` vs `2524`), `p.sick_days` decrements `1 → 0` *before* the work check, so Tunde paid `25` scrip at the clinic **and** worked a full shift on Day 123 (`2180-12-15`).
- **Reproduce:** Run `Station.new(229, 5000)` and `Station.new(230, 5000)` for `126 * 1440` minutes and compare `s.person('ishaan-okafor')['recent_choices']`, `s.person('dov-amadi')`, and `s.events_since(0, 1000)`.

---

## MISSING Choices, Ranked by Impact on This Life

1. **Workplace collective bargaining & strike/slowdown action** (call a Hiring Hall or Food Vats assembly, set a wage/sick-pay/food-price demand, run a work-to-rule or walkout that actually reduces firm output/cargo throughput and forces an employer or Council response). *Without this, an organiser has no verbs.*
2. **Forming new ties & organisations (unions, tenant committees, mutual-aid funds)** (recruit named coworkers/neighbors into a persistent association with a shared treasury, dues, and membership count; right now ties are static at 1–3 people and never grow).
3. **Contested political action on the 2105 duty clause & Council franchise** (work a hired duty shift and file a public claim/petition to contest proxy votes, challenge checked-out holders, or petition Ceres Council with real signatures that shift `w_below` and unlock new Council motions like food subsidies, minimum wage, or franchise expansion).
4. **Refusing/redirecting personal spending & solidarity transfers** (opt out of automatic `move-up-ring`, donate to laid-off coworkers or a strike fund, boycott house games, or buy broadsheets/airtime on `ceres-comms` to raise local awareness and house `threat`).
5. **Deliberate career & training choice regardless of starting ambition** (let a worker switch to a strategic utility like `ceres-power` or `ishaan-air-plant`, or study `station-stewardship` / `civic-records` without being locked behind `ambition == learn-trade`).
6. **Public visibility of who owns shares, proxies, and firms** (inspect the Civic Registry for who holds founding shares, who signed proxies to `usna-finance`, and which houses hold debts—essential intelligence for an organiser).

---

## Exploits Found (Kash's Rule Session)

### Smartest Legal Routes
1. **Zero-Ship Shell Shipping/Salvage/Claims Firm — `400%` ROI in 60 Days (Zero Counterplay):**
   - **Why it works:** `engine.py` pays fixed daily `service-fee` retainers (`3,200/d` shipping from `occator-refinery`, `2,500/d` salvage from `repair-yard`, `2,200/d` claims from `port-office`) split across open firms of that `kind` via `_route_local_spending`, regardless of whether the firm owns a ship or moves any cargo. Meanwhile `overhead_per_day` is hardcoded at `28/day` forever even as staff grows to `12` (scaling the daily revenue cap `staff * 360` up to `4,320/day`).
   - **Steps (tested on Seed 229):** Save `10,800` scrip (14 months of zero-cost individual dock work), open a `shipping` venture (`Bhatt Shell Shipping`, `zero-g-rigging >= 380`, zero ships). Hire unemployed workers up to `11` staff.
   - **Result:** Monthly profit hit `33,846` scrip; owner draws paid **`20,350` scrip on Day 30 + `22,704` scrip on Day 60 = `43,054` scrip in 60 days** (`41,499` net personal wealth). Zero ships needed, zero audit, zero counterplay.
2. **Zero-Skill Day-1 Career Ladder + Frozen-Wage Arbitrage:**
   - **Why it works:** `_run_labor_market` (`engine.py:4555`) never checks `p.skills` when hiring; any jobless person takes the highest-paying open post (`civic-registry` 50/shift on Day 1, then `ceres-power` 78/shift or `repair-yard` 73/shift as soon as a seat opens). Once hired, `p.wage` never drops even if the firm cuts posted wages 11%+, and individuals pay `0` `hh-service` and `0` dependent support.

### Smartest Crooked Routes
1. **The Deposit-Shield Infinite Debt Write-Off + Free Rent + Family/Colleague Milking (Zero Counterplay):**
   - **Why it works:** `_transfer` (`engine.py:880-965`) only checks `p.money` and never touches `p.deposit`. Only `food` (`engine.py:2551`) pulls from `p.deposit`. `rent`, `power-bill`, `water-buy`, and bank `loan-interest` (`engine.py:3092`) all ignore `p.deposit`—even at the **same bank** that issued the loan! Worse, `family-help` (`engine.py:2792`) and `neighbor-help` (`engine.py:2823`) only check `other.money < 220` / `< 180` and ignore `other.deposit`.
   - **Steps (tested on Seed 229, `res-0231` and `tunde-bhatt`):**
     1. Borrow `2,000` scrip from your bank (`usna-finance`).
     2. Sweep all `p.money` into `p.deposit` (`p.money = 0, p.deposit = 2,664`).
     3. Wait 7 days: rent arrears move you to `old-company-decks-1`, where `_evict_or_downgrade` resets `rent_arrears = 0` every 7 days—giving you **100% free rent, free power, and free water forever** while holding thousands in `p.deposit`.
     4. Every 30 days, sweep any incoming `deposit-interest` back into `p.deposit`. The bank bills `16` scrip interest, collects only `3`, never touches your `1,872` deposit in its own vault, and on **Day 120 writes off `1,143` scrip (`50%` of your debt) for free**.
     5. Meanwhile, family ties (`meera-bhatt`) send you **`160` scrip repeatedly** (d31, d80) and colleagues (`Nadia Begum`) send **`60` scrip** (d29) because you look "broke"—and their trust in you **goes up `+4`/`+5`** every time you milk them!
2. **Proxy-Advance Double-Dip Against America (No Clawback):**
   - **Why it works:** Checked-out shareholders receive `10×` monthly water royalty up front (`proxy-advance`) for signing a 1-year proxy to `usna-finance`, yet keep collecting `100%` of their monthly `water-royalty` (`engine.py:2865` skips banks as payees) and never repay the advance. On Day 365 the proxy expires and can be sold again.
3. **Crooked Political Power? None Exists—Which Is Its Own Failure:**
   - There is no bribe mechanism (not even for death registrar Mirembe Castellanos), no ballot-stuffing, no forged share certificate, no blackmail, no protection racket, and no counterplay (no police, courts, or audits) if one existed.

---

## One Change I Would Make First

**Unify individual residents with the real cohort economy (`rents`, `hh-service`, dependent costs, live `e.wage`, and `deposit`-backed obligations) and wire a minimal workplace-grievance loop (wage/food/rent squeeze → shared worker grievance → slowdown/strike that hits real firm output and forces employer/Council bargaining).**

Until tracked individuals actually feel the same economic squeeze as the 1.5M-person cohorts—losing pay when Hiring Hall cuts wages `54 → 48`, paying real rents so dock loaders cannot casually live in Outer Rings Terrace, and paying real living costs—there is no material basis for worker anger on Ceres. Fixing individual economics first (alongside the 1-line `idx % 7 == 6` skill-freeze fix) creates genuine, uneven pressure on real people; adding a real workplace slowdown/bargaining loop right on top of it turns that pressure into politics instead of silent numbers.
