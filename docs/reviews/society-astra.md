**Verdict — Keep the simulation as a research tool. Do not start a persistent world on this build.**\
Ceres opens with full stores and a grid that cannot supply the modeled loads once the food vats start.\
The ten-year collapse is reproducible. The model can start the decline without a rival quoting a single price.\
The banking ledger is useful, but a balanced ledger can conceal unpaid inputs, lost debts and work that never happened.\
Rebuild production, settlement and identity before adding more social rules. Keep the cohorts and the port premise.

## Findings in severity order

Paths below are under `methuselah/society/` at `b7b5b97` unless marked otherwise. I used the 2180 history over the older bible and treated minerals as a proposal. I ran Python 3.14, schema 2, 1.5M people, 1,200 individuals unless stated, default trade, no treaty renewal. I compared the checkout to an archive of `d97b2fd`. I advanced in 30-day steps with `check_invariants()` at each sample and a final 50-day step from day 3,600 to 3,650. Shorter comparisons use 30-day steps. Interventions below were in memory only. These paired examples cannot estimate survival probability. Changing behavior also changes the sequence of random draws.

### 1. Critical — The food vats can black out life support for no production benefit

`engine.py:1593–1612,1881–1898,1942–2007,2136–2147,2183–2198` · `audit.py:554–580` · `data/society/calibration_v2.json:38,42` · `docs/port-paper-check.md:60–69`

**Observed.** The 470,800 MWh/day budget omits a draw of one MWh per eight planned meals. At 36,000 workers × 60 meals/day that adds 270,000 MWh/day, or 11.25 GW. The quoted 580,000 capacity and even the actual opening 10,502 × 58 = 609,116 cannot cover that sum. The vats take what they can after fuel, before air and homes. They never pay for it. Of the two material inputs, only plastics affect output, with a 55% floor even at zero plastics. Parts fabrication also takes power without requiring it or paying for that draw. The yard pays a separate shore bill. Electricity itself accumulates as stock, starting with 1,883,200 MWh of storage with no facility or losses.

On my seed 413, no food was made in the first 60 days. The first short air power delivery was day 87. In days 91–120 the vats requested 8,116,851 MWh and took 7,810,423. Air received **zero of 720,000**. Households received zero too. The next four months also gave air zero. In a separate opening production pass with generation disabled and food stock emptied, I compared zero stored power to 1M MWh. Both made exactly 2,160,780 meals and 9,900 parts. Both passed mass balance. An air plant with staff and parts still scores 0.8 without power, losing only about 0.25 health a day, down to a floor of 20.

**Consequence.** Filling the initial warehouses hides a capacity deficit. The order of Python calls then decides who can breathe. A choice to sell fuel at the expense of air could be compelling play if someone actually made it.

**Smallest fix.** Give each process one recipe shared by budget and runtime. Check the units for meals and parts. Reserve scarce inputs together, allocate power under an explicit curtailment policy, produce only feasible batches, then invoice delivered units. Separate generation from bounded storage. Model essential loads and any right to override their priority. Seed operating inventory, cargo already en route and matching obligations together. Do not simply delete the vat load.

### 2. Critical — Bad air triggers fuel discounts, then unemployment keeps ships away

`port.py:110–159` · `engine.py:1615–1633,3350–3368,3453–3463,3995–4021,4802–4820` · `docs/economy-design.md:722–735`

**Measured on seed 413.** Share is the unweighted mean of six traffic multipliers. Employment divides jobs by current population. Rescues count vital restructurings and bank recaps separately.

| Run | Air / share day 360 | Share day 720 | Day 3,650 population | Employed | Median savings | Share | Rescues |
|---|---:|---:|---:|---:|---:|---:|---:|
| d97b2fd | 100 / 1.000 | 1.000 | 1,411,429 | 52.6% | 535 | 1.150 | 0 / 7 |
| b7b5b97 | 54.5 / .905 | .745 | 1,012,741 | 27.0% | 0 | .250 | 115 / 32 |
| New, fuel price signal disabled | 51.3 / .908 | .930 | 1,154,610 | 39.8% | 188 | .292 | 59 / 7 |
| New, vat power draw disabled | 100 / .956 | .816 | 1,119,445 | 24.5% | 0 | .250 | 154 / 29 |
| New, air priority | 100 / .988 | .893 | — | — | — | — | — |

I passed base price as current price only to the monthly attractiveness function, leaving actual bills intact. Separately I returned zero only at the vat power request (line 1972). For air priority I limited earlier industrial draws to stock above 24,000 MWh, without adding capacity. That run stopped at day 1,800 with share .680, 50.7% employed, median 871 and zero rescues. The unmodified build at that date had share .263, 45.2% employed, median 253 and 14 / 1 rescues. None of these changes alone establishes a stable solution.

**Replication.** I also ran seeds 71 and 103 on both commits to day 720. At day 360 the old build had air 100 on both. The new build had 31.8 and 33.1. At day 720 old traffic multipliers were 1.012 and 1.009, new .794 and .739. Air priority alone on 103 gave air 100 and share .921 on day 720.

**Mechanism.** A fuel penalty starts above 1.15× base, but the combined penalty must exceed .002 for share to fall. At 58/49 the fuel term is just .00202. In month 7 price was **54**, below threshold, queue and repair delays under one day, unemployment below 14%, air 68.6. Air alone explains the .011 penalty. The variable called `rival_fuel_pressure` includes unrest and delays and triggers markup cuts even then. At month 81 fuel was back to 49, air 100, unemployment about 41%, share stuck at .25. Unemployment alone above 18% suffices to drive further exit until that floor. Hiring targets in turn fall with share. The code allows up to 1.18 and caps monthly losses at .015. The rival has no prices, route, capacity or ice.

**Inference.** Fuel matters, especially after the 180-day contract reset. The documented emphasis on price misses an independent early shock and a later feedback loop. The old build understates electrolysis and skips its separate invoice. The diff also changes productivity, staffing, income tax, household demand, bank buffers, contract burdens and price ceilings. The comparison alone cannot isolate the effect of the tariff.

**Smallest fix.** Retain slow switching but compare delivered voyage margins against a quoted alternative, including actual missed fills, queues and delay cost. Use an observed disruption such as shifts lost to strikes for unrest. Track the causes separately. Retest whether a temporary disruption reverses under restored supply and competitive quotes.

### 3. Critical — Once the last sale ages out, even a full grid cannot restart fuel

`engine.py:1110–1124,1905–1960,3363–3375,4787–4828` · `economy.py:394,452` · `port.py:24–32`

**Observed.** Only fulfilled demand enters the integer moving average. Desired output is that average plus an inventory correction proportional to it when stock is zero. With both zero, the target stays zero even while ships request fuel. Seed 413 hit empty tanks in month 94. Smoothed use fell from 1,664 to 13 to 0 by month 96. Price rose from 62 in month 96 to 118 at ten years, past both buyers' 78 ceiling. Cumulative call fuel receipts stopped at 4,546,151,057. To isolate restart I drained the tanks after day one, set the two smoothed fuel flows to zero and added 10M water and 10M power. Fourteen days later I still had 17.95M water, 10.41M power, 14 days of unmet fuel demand and no fuel.

A second failure occurs with **unsold inventory**. With the vat draw disabled, months 66 and 120 both had 299,829 tonnes unsold and identical cumulative fuel revenue. Price rose 85 → 128. At zero use the price rule falls back to 27,500 t/day × 14 days, so even these tanks look short (78% of target). Unit cost stays frozen at 77 because it updates only on production. The markup rises despite years without a sale.

**Other errors amplify it.** A fixed 1.14M tonne water reserve persists after population falls. Water targets use 30% of all gross flows including exports. Melting costs 0.16 MWh/t, then the already melted feed incurs 6.16 including melting again. Occator takes water before checking available power and never returns unused feed. Its water cost includes 70% of total trailing refinery cost, including fuel electricity, clamped to 11–18 over at least 228k tonnes. Fuel adds electricity again to that cost plus a flat 2. The overlapping cost allocation affects prices even when there was only one electrolysis cash payment.

**Smallest fix.** Record requests, refusals and short fills separately. Plan from viable orders and net household makeup. Quote a restart batch when stock is empty. Allocate shared plant cost once and charge only incremental energy after melting. Test recovery with empty tanks, paying ships, sufficient inputs and no bailout.

### 4. Critical — A legitimate Council decision breaks the books. A clearing freeze can erase an invoice

`engine.py:971–1000,1049–1058,1228–1258,1651–1749,3066–3086,4080–4089`

**Reproduced in controlled branches, not seen as invariant failures in baseline runs.**

* Seed 71, 100 individuals. I transferred Council cash down to 10M and assigned all vote proxies to USNA through day 390. Invariants passed. The budget then borrowed 144,512,035 from USNA. The Council banks at Ceres Credit. Its borrowers now owed 3,778,832,015 against 3,634,319,980 on that bank's books. The loan was booked at USNA, but validation and later servicing attribute all debt to the deposit bank. The error is exactly the new loan.
* Seed 413. I ordered 1,000 Mars meals for 4,000, paid 1,200, cut Europe and settled on arrival day 76. Food rose 1,000, payables fell from 2,800 to zero, cash sent stayed at 1,200. Invariants still passed. A short payment with a frozen bank has the same problem. Export arrears under cutoff go to a partner counter while the seller loses its receivable.
* Even with clearing open, delivery shortfalls can trigger automatic loans for the entire balance without normal screening. A refusal to lend does not reliably prevent a delivery or leave an enforceable bill.

**Consequence and fix.** A change of voting control can leave the world failing its own accounting checks. A sanctions shock can forgive debt unintentionally. Store principal by borrower **and lender**, and leave each invoice open until paid, explicitly defaulted or forgiven on both books. Keep credit approval separate from posting. Check claims by counterparty after each settlement and restore.

### 5. High — Deposits reconcile, but firms pay dividends on misleading profits

`engine.py:907–1093,1135–1147,1537–1647,1701–1718,2321–2455,2571–2606,2859–2970,3066–3076,3310–3313,4397–4477,4843–4896`

**My full first close, seed 413.** I logged actual transfers and draws by caller, compared both banks with holders, and checked all eleven stock identities. Days settle arrivals, make and sell goods, run utilities, pay groups then individuals, reorder, adjust jobs and review prices. Day 30 distributes profit before debt service, politics, household changes, medicine, demographics and entry. A month is 30 days and a year 365, so there are 121 closes in ten years.

| Account | Opening | Movement | Day 30 |
|---|---:|---|---:|
| Residents | 1,500,000 | +1,722 births −1,000 deaths +5,023 arrivals, no departures | 1,505,745 |
| Employed | 870,396 | −12,184 net | 858,212 |
| External reserves | 4,097,786,588 | +423,209,366 in −184,317,976 out | 4,336,677,978 |
| Bank loans | 5,361,168,100 | +61,104,560 issued −677,937,619 principal, no write-offs | 4,744,335,041 |
| Bank equity | 765,794,222 | +34,111,100 loan interest −3,257,163 deposit interest −1,583,095 Europe interest | 795,065,064 |
| Deposits | 8,695,643,322 | +238,891,390 reserves −616,833,059 contraction in outstanding loans −29,270,842 equity gain | 8,288,430,811 |
| Power, MWh | 1,883,200 | +12,703,884 −12,780,387 | 1,806,697 |
| Water, tonnes | 10,260,000 | +13,433,272 recycled −18,469,308 used including calls −1,068,768 dispatched | 4,155,196 |
| Fuel, tonnes | 880,000 | +1,532,045 −1,649,840 sold to calls | 762,205 |
| Food, meals | 270,000,000 | −89,999,526 eaten, no production or arrivals | 180,000,474 |
| Parts, stock plus inbound | 2,145,000 | +297,031 fabricated +1,230,899 ordered −990,000 used | 1,452,031 here +1,230,899 inbound |

Payroll of 1,379,359,000 funded 266,180,166 in income tax and helped workers transfer 373,995,051 to dependents. Buyers spent 290,994,896 on meals, 237,193,210 on rent and 406,096,291 on ordinary services. At close the refinery paid 3.24M in royalties, firms sent 35.39M in dividends to America and 189.81M to families. Open import/export balances were 340,999,939 payable and 9,044,800 receivable. No unexplained scrip loss here. Loans create deposits and repayment destroys them by design. `money_on_station` reports external reserves. The displayed loan total omits 60M in house debt at opening.

**Accounting gap.** The vats reported 130,969,716 profit while selling down opening inventory. Starting food has no carrying cost and imports are expensed on arrival irrespective of sales. Individual purchases such as food and power move cash without booking supplier revenue. Firm interest is paid after profit without entering expenses. Any basic medicine shortfall imposes a half-day payroll expense on every qualifying firm with no corresponding payee. Most directly, line 2909 clears costs before line 2934 tries to reserve 1.5 months of them. Only the payroll floor survives. I also measured 114,090 of unpaid upkeep parts and 15,000 of unpaid industrial electricity in month one with inputs already taken.

**Consequence and fix.** Tax, dividends, layoffs and loan eligibility can follow opening inventory or payment order. Use one sale posting for both parties, with stock cost released as sold, explicit arrears and a noncash journal. Close all firms from frozen balances after interest accrual. Keep costs through the reserve calculation. Reconcile cash, profit, liabilities and inventory separately.

### 6. High — The port can earn its living without servicing a ship

`port.py:35–90` · `engine.py:907–925,1488–1527,2150–2174,3121–3151,3333–3436,4628–4668` · `economy.py:228–238`

**Reproduced.** I emptied parts, fuel and water and set yard staff to zero before one opening port tick. It counted 61 calls, paid 5,561,770 in services, and credited the yard 2,598,269 including major refits. Repair parts raise the quote but are never drawn for calls. Voyage revenue and other costs never gate a call. The six named ships and cargo manifests do not supply this capacity. The three fixed non-call flows alone annualize to 1,499,999,620 before multipliers. The current GDP calculation counts services but misses 109,352,400 in month-one call fuel and water (`engine.py:3368–3392,3413,4885–4893`).

Local contracts sent 359.6M on fixed allocations in month one. Builders, comms and brokers appear on both sides. The runtime correctly rejected 9.24M of self-payments, which the paper ledger counts gross. Reciprocal contracts still move cash without measuring delivery. On the ten-year new baseline, bank and firm recap entries totaled **7.006B** (5.215B + 1.791B, including any local support). Partner payments can overdraw, credit tightness bottoms out at .25 while open, and successive American rescues reset the same 55% ownership. European support for USNA need not acquire any stake. These are booked transfers, economically a standing guarantee.

**Consequence and fix.** A blockade, failed yard or bad investment has the wrong payoff. Treat fixed demand as orders. Require real capacity and materials, quote a margin, record backlog or lost sales, and account for each delivery once. Give rescuers a finite budget, an explicit claim and a reason to refuse. Show results before and after support.

### 7. High — The paper audit is insensitive to whether anything can be produced

`audit.py:348–355,398–406,450–505,573–578,656–693,760–778` · `groups.py:174–190` · `engine.py:755–774,815–817` · `data/society/calibration_v2.json:10,114–135,177–180,190–191`

**Experiment.** I zeroed power, food and water worker productivity together in a deep copy passed to `_run_paper_audit_v2`. Its **entire return value was unchanged**, including the 404,782 Council surplus and 65,841,299,276 each way. Both totals sum the same entries. The unemployed already spend 6,221 each against zero income. Firm tax uses cash surplus here and depreciated profit live. Paper scales calls by population, runtime uses the independent traffic setting. The cohort builder rounds shares of population to tenths of a percent. On seed 413 this opened with 4,503 refinery and 10,502 grid staff against roughly 5,000 and 10,000 planned. Runtime resets targets to staffing subject to minima.

**Interpretation and fix.** The income tax is explicitly derived to fund spending. Water and meal base prices explicitly target supplier margins. Trailing daily costs are seeded at selected values including 4.9M for Occator, and the model shifts overhead weights between sectors between the two builds. These are calibration choices, with no independent validation here. Require the same opening quantities, feasible recipes, taxes and obligations in both calculations. Report unfunded consumption and reserve depletion. Test out-of-sample seeds and ranges after freezing assumptions. Treat modest losses as data.

### 8. High — Looking up a person changes the rules they live under

`api.py:22–50` · `engine.py:1362–1396,2321–2399,2437–2455,2486,2602–2606,2859–2874,2945–2953,4327–4343,4397–4532,4693–4707,4953–4959`

**Observed and read directly.** `person("grp:<cohort>:<suffix>")` spends global random draws and permanently extracts a member for each new suffix. My first young poor dependent became a job seeker. A funded group consumes .032 MWh per person per day, but a funded individual takes 1 every third day, over ten times as much, and returns no water. Workers still fund dependents using the old one-third power formula. Group workers pay the support pool, individuals do not. The group meal shortfall never reaches a hunger state. People can miss meals, but mortality ignores hunger and health. Birth, death and migration change group counts, with no berth or balance settlement for departures. People age, cohorts never move up an age band. A named death renames the same ID and retains skills, debts, job, ownership links and choices after potentially paying all liquid assets to kin.

A promoted shareholder gets the certificate and royalty but drops out of the family dividend denominator and duty loop. After pledging every share in a two-share cohort and looking up one member I had one certificate backing two pledged shares. Invariants passed. Venture entry also has a hard limit of 1–4 per month depending on how many people have been made individual.

**Consequence and fix.** Exploration changes survival, rights, credit and even unrelated random outcomes. Multiplayer viewers would influence the world simply by reading it. Make queries pure. Materialize once by a logged encounter with stable IDs and isolated randomness. Move linked claims, employment and family obligations together. Use the same per-person budgets and fractional carry in both paths. Separate dead IDs from heirs and settle estates. Price entry against real premises and demand, independent of viewer count.

### 9. High — The vote, its income and its collateral have different owners in different subsystems

`shares.py:104–113,171–198,259–285` · `engine.py:1095–1108,2871–2874,3038–3064,3871–3884,3975–4021,4194–4200,4327–4369`

**Reproduced.** With five certificates securing 150,000, I kept checking cash zero before three credit passes. Europe took two, the debt vanished and three remained pledged. Line 3057 divides by the number being seized. A full seizure of that subset therefore cancels the whole debt. Normal payoff also never releases the pledge. Any positive payment resets missed months, even below interest.

**By inspection.** A house buying votes increments a separate counter. The Council reads the registry, whose tally returns `proxies`, while patronage looks up `by_proxy`. Every candidate therefore gets weight one. American bank proxies count politically but the royalty excludes bank proxies and falls back to the holder. Duty counts only cohort shares and records hired shifts even if unpaid. Annual inheritance increments a counter and may flip seriousness, without transferring the certificate to an heir. Council tariff changes are automatic threshold rules independent of who won a vote. The opening refinery and reactor actually have identical aggregate owners (`engine.py:115–118`).

**Consequence and fix.** A player cannot reliably buy influence, defend collateral or trace an inheritance. Put liens, proxy terms, revenue rights and duties on the numbered certificates. Settle foreclosure against agreed value with explicit residual debt or loss. Derive authority and distributions from that same register. Add one contestable Council decision with a recorded electorate and actual alternatives.

### 10. High — Houses choose among scores, but some promised consequences exist only in the text

`houses.py:163–233,236–259` · `engine.py:3708–3729,3770–3809,3847–3930`

**Experiment.** Seed 103, 300 individuals, 720 days, default build. Changing only the event client coefficient produced the following.

| Client weight | Events | Scrip spent | Recorded temp jobs |
|---:|---:|---:|---:|
| 0 | 0 | 0 | 0 |
| .4 | 20 | 26,522,543 | 58,939 |
| .8 | 78 | 101,538,407 | 225,641 |

The timing and budgets vary with resources, rivals' averages, threat and heirs. There is no fixed festival calendar. But the action wins by summing chosen terms plus noise. Named rivals are unnecessary. Money, clients, threat and standing change immediately. A future date is drawn, with no later execution. Nobody takes those temporary jobs, the pool is reused and the stated reason is picked after changing the scores. A venture loan is a transfer recorded as sales without a loan. House drug spending sent 74.75M to the clinic at default weight without consuming a dose.

**Consequence and fix.** The simulation demonstrates sensitivity to preferences. It does not show that people reward effective sponsorship or that games are a good way to keep power. Keep preferences. Offer concrete bids for a shift, meal or event, with competing uses and finite capacity. Award standing from delivery and attendance. Let clients choose and actually switch proxies. Cut options without real settlement until implemented.

### 11. High — Restoring a world can change its next law

`engine.py:440–442,2243–2249,4129–4132,4179–4181,4983–5077,5103–5145`

**Reproduced.** On seed 413 I transferred a 3B windfall from America to the Council, ran the budget, saved, reloaded and set air to 84 on both paths. One air pass set tax to **21.05% live and 21.30% restored**. The base supporting the levy was cut to 1,905 basis points but reload recreated 1,930 from calibration. Both passed invariants. My custom event weight and standing gain also reset from zero to .4 and 4.2. Save schema 6 is written but never checked. The file references live calibration and content, writes directly over the destination, and drops report histories and some counters.

**Consequence and fix.** A restart can change outcomes or lose the last good checkpoint. Save all causal settings, version the rules and content, enforce migrations, write atomically and replay ordered commands after a checkpoint. Compare canonical state and future decisions across policy, contract and year boundaries.

### 12. Medium — Tests validate useful identities while allowing these failures

`tests/unit/test_society.py` · All 33 tests passed locally in 52.5 seconds using `python -m unittest tests/unit/test_society.py`.

| Test and line | What can break while it passes | Smallest stronger check |
|---|---|---|
| `test_exact_sfc_and_mass_balance_three_seeds_year` 183 | Free inputs, erased bills and physically impossible recipes preserve the checked sums | Check delivered quantities against recipes, invoices and counterparty claims each close |
| `test_calibration_v2_closed_circle_and_no_cost_based_air` 395 | Zero productivity, or a live payroll subsidy, leaves the audited sums unchanged | Vary capacity and air wages independently and compare actual dispatch and payments |
| `test_v2_partner_scaling_matches_pop_ratio` 475 | The test also degrades staffing, air and employment, so a broken price response passes | Change one input at a time at current prices and test recovery |
| `test_hiring_hall_income_follows_cargo` 340 | Halved traffic is checked against total port revenue. Cargo-specific fees could be wrong | Reconcile hall receipts to actual delivered manifests under each scale |
| `test_rare_path_europe_share_collateral_foreclosure` 237 | Two seized, full relief and stale liens pass positive seizure and vote counts | Assert exact debt, liens and creditor loss after partial and full resolution |
| `test_leading_houses_conservation_saveload_and_pressures` 624 | Deleting all games passes the conditional. No worker need be paid | Supply a booked event, continue past its date and verify jobs, wages and votes |
| `test_save_and_load_continue_identically` 164 and `test_lazy_promotion_exact_and_idempotent` 107 | A short visible replay misses tax reset. One clean extraction misses pledged rights | Replay a levy and a pledged promotion through the next distribution |

### 13. Medium — A single world is affordable today. Full snapshots are a scaling risk

`api.py:22–50` · `engine.py:369,1401–1463,2543–2559,2733–2741,4238–4244,4925–4950,4974–4982` · `report.py:14–37`

**Measured.** Seed 413, first 30 days, single samples under concurrent load. At 300 and 5,000 individuals I measured 1.21 and 3.43 seconds elapsed. Snapshots took 13 and 92 ms. Serialized state was 0.88 and 6.33 MB. No models. The counter named CPU measures elapsed time. I also called the CLI's `format_report` directly and got `AttributeError` on `initial_money`. It also expects missing `buyouts_total` and `monthly_history`.

**Risk inferred, no multiplayer load test.** Every snapshot builds all rows then serializes the whole save to measure it. Hourly scans include every promoted person. Local sales scan a growing employer table. Events keep the last 5,000, with no gap signal. Station has no player action interface. Travel always takes a nominal 20 minutes and updates hourly. Pay checks a day mask at midnight rather than completed work. Paying a berth deposit changes ambition without booking passage.

**Smallest fix.** Repair the report against actual fields and smoke-test the CLI. Keep one authoritative clock with ordered, idempotent commands shared by players and NPCs. Reserve shifts and berths before collecting payments. Generate scoped read views once per change, expose cursor gaps, move size telemetry off the request path and measure sustained growth before changing language or distributing simulation.

## Keep

Keep the stdlib-only deterministic clock, aggregate population, authored public-field boundary, named lives, numbered share ranges, integer bank postings, cargo manifests with travel delays, and per-good stock checks. Keep the ability to switch off partners and inspect assumptions. The port, energy, family franchise and American medicine give players real competing interests once delivery and rights are enforceable.

## Recommendation on the plan

Keep the world and rebuild the economic core in stages. Freeze the old build as a comparison. Do not restore cheap fuel or tune the rival threshold until the median looks right. Remove the parallel paper economy as a predictor and run the actual settlement code for an ordinary day and a fully provisioned month. Keep an independent checker for physical feasibility and balance sheets.

Start with one executable chain from reactor and ice through vats, air and a visiting ship to wages, rent, credit and a dividend. Give a player the same option as a firm to bid for scarce power and the same consequences for failing delivery. Add a vote over priority and one secured loan that can change who votes. Defer the rest of the house menu, extra worlds and mineral depletion until this works.

Accept an opening only after a warm start with ordinary replacements and no unexplained aid, repeated across held-out seeds. Publish service failures, arrears, paid work, reserves before rescues, and household outcomes by class. Then remove a rival disadvantage or restore a damaged plant and show who can recover, who cannot and which actual contract, depleted asset or decision explains it. An exploitative treaty can impoverish Ceres. An empty sales history should never prevent an otherwise profitable restart.
