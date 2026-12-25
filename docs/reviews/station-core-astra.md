# Station core review at 6161e00

**Hold stage 1. Stages 2 and 3 both need rework underneath them.** Keep the engine. It runs ten years on fresh seeds, food stops without electricity, and a genuinely empty refinery can restart. Five failures block using it for a shared world. One resident can stop industry on credit, a cutoff gives Ceres free cargo, foreclosure can crash the clock, reloading can change who has a job, and the independent checker accepts missing bills and missing payments.

Before households, separate the owner of money and claims from the job or ring used to group people. Before small firms, make orders, input reservations, paid shifts and delivery work for an arbitrary seller. Today a new firm has no route into the fixed power requests, water and parts lists or customer loops. Before online play, give players, their AIs and other characters the same validated actions at one authoritative clock. Keep fault injection separate. I tested the local command surface. Multiplayer throughput remains unmeasured.

**Method.** Python 3.14.10, `python3 -m unittest tests.unit.test_station` passed all 14 in 99.9 s. Paths below are in `methuselah/station/` unless specified. Shock reproductions start at `World.new(1729, config=StationConfig(enable_random_events=False))` unless specified, queue commands with `submit_command` before stepping, and use zero-based days. Direct interventions are identified. The month and long runs use normal randomness.

## Findings in severity order

### 1. Critical — A single unfunded bid can stop all commercial production

`power.py:89–126,201–289`, `ledger.py:179–192`, `world.py:1257–1335,1850–1856,2092–2107`

Submit `SubmitPowerBid("person:p-15", 1_000_000, 100, True)`. With 2,800 scrip the resident buys **609,492 MWh** after life support, leaving 60,946,400 unpaid for power. The vats and every other auction buyer get zero. Nobody uses the electricity in a fully heated habitat. All 68 calls fail. The power failure counter stays at zero because it counts the resident's allocation against firm demand. Repeat on days 0–34. The bidder is dead by day 25 and still wins 138,611 MWh on day 30. By day 34 there are 29,693 deaths. The daily check passes.

With credit **off**, the same opening bid sets the price at 100, fails payment and gets a fine. All funded lower bids still lose. Only 62,415 MWh are generated with 671,892 available. The overdue check literally says `pass`. Credit is an opt-in flag for the debtor until explicitly refused. A duplicate priority such as `("air","air","heat")` also sells air 64,800 MWh for 32,400 of work.

**Smallest fix.** Verify live principals, unique tiers and positive integral bids. Reserve cash or a creditor-approved line across all outstanding bids before clearing. Reclear failed commitments. Track requested, accepted, metered and spilled MWh by buyer. Gate demand on feasible inputs and credit. Test with two competing bids on one balance.

### 2. Critical — A sanctioned supplier delivers even after refusing credit

`world.py:321–330,833–869,1658–1675,1817–1833,2080–2096`, `ledger.py:236–255,388–449`

Queue `SetPartnerCutoff("mars-belt-parts", True)` and `SetCreditRefusal("mars-belt-parts","port-yard",True)`. On day 15 manifest 3 delivers **1,378,425 parts** to a cash-rich yard. Invoice 6197 is for 165,411,000, paid zero. Cash in the account lets the sale skip credit checks. Stock moves before the blocked transfer returns false. The invoice does survive, then explicitly defaults. By 270 steps all nine shipments have landed, **1,488,699,000** has defaulted and supplier clearing is zero. Two supposedly in-flight Belt shipments even have future departure days 25 and 40. A short-of-cash yard would have been refused.

The opposite failure occurs for local services. In separate runs transfer the Council's whole balance, or p-15's, to the vats before day 0 and refuse the payer credit at the air plant or landlord respectively. Full air still reaches the city without the 3.3M charge or claim. The tenant keeps the room without the six-scrip bill. Both checks pass. These obligations never enter default statistics.

**Smallest fix.** Preflight the actual transfer route and credit for the entire shortfall, then commit delivery, invoice and payment together. Separate scheduled departures from shipped cargo. For essential services choose an explicit payer, emergency claim or recorded subsidy before service. Apply the same transaction boundary to the four independent ship postings at `world.py:1541–1579`.

### 3. Critical — Domestic foreclosure breaks the bank and aborts a partly posted day

`world.py:560–679,2109–2165,2201–2210`, `ledger.py:505–596`

Queue these in order, then advance 90 days.

```python
w.submit_command(IssueLoan("ceres-credit", "person:sh-02", 300000, 2000, 25, 12000))
for day, qty in [(0, 40000), (30, 350), (60, 540)]:
    w.submit_command(SubmitPowerBid("person:sh-02", qty, 11), day=day)
```

On day 89 the bank takes certificates 51–75. Principal falls by 300,000 without booking the bank's new asset or a loss. Then the dividend raises `ValueError: Unsupported transfer polar-ice -> ceres-credit`. Day remains 89, the loan is marked repaid, and the state checker reports the exact 300,000 imbalance and an unknown holder. Retrying the day repeats earlier work.

Even without a crash, monthly interest accrues only if paid. In the same run through day 29, the missing 5,000 has no payable or lender claim. Omit later bids and day 59 collects only that month's 5,000, resetting misses. A borrower who covers interest but misses principal also resets. Cut off Europe from opening for 90 days and both loans close as repaid by foreclosure with **975,000** of interest neither paid, owed nor written off. After seizure, dividends to a cut-off bank can fail without a payable.

**Smallest fix.** Until the domestic bank can own equity and receive dividends, reject that collateral combination before issue. Accrue interest and due principal separately from collection, distinguish a blocked route from inability to pay, settle seized value and any surplus/loss, and release liens in the payoff transaction. Roll back failed days or commit staged changes once.

### 4. Critical — A checkpoint can change who is dismissed

`world.py:681–716,2394–2396,2471–2474,2520–2609`, `models.py` PowerPolicy

Use **seed 3**, random events disabled. Advance 30 days. Turnover has put p-16 alongside sh-02 at polar ice. Queue `SetStaff("polar-ice",1)`, save, load and compare canonical JSON. It is identical. Step both once. The live world keeps **p-16**, the loaded one **sh-02**. Both pass state checks. The layoff loop uses insertion order, while serialization sorts residents. A checkpoint can now change wages and later votes or defaults.

After one day with park 1 broken for ten days, immediate replay also reports the last clearing price as **11 instead of 20**. The canonical comparison omits both last results. Ordinary viewing passed the year test. Returned data can still alter history. After a policy change, assign to `w.report()["power_policy"]["history"][0]["reason"]` or append to the change event's `new_order` via `events_since(0)`. Rereading exposes the edits. This alters evidence while leaving current dispatch intact. Independently, worlds built with one shared config mutate one another's rival quote. With normal events, advancing 1729 by 16 days changes idle seed 2718’s quote from 248,000 to 248,224 (`world.py:191–200,802–805`).

**Smallest fix.** Use an explicit stable dismissal rule and sort every consequential tie. Copy config and nested read views, persist the last public price and audit record or make unavailable history explicit. Compare public views immediately and future recipients after a pending command alongside canonical bytes.

### 5. Critical — The independent checker misses settlement failures

`checker.py:42–256,259–357`, `world.py:1035–1075`

It really imports only recipe data from the package. It checks batch multiplication, aggregate goods, allocated power bounds, ship quantities, bank identities and certificate continuity. Sharing the recipe table is sensible. The following independent corruptions of copies each returned `[]`.

- On ordinary day 0, set all sales' `paid_now` to zero, all COGS to 10¹⁴ and yard shifts used to zero.
- On the credit-bid day in finding 1, remove **all** sales. Separately move 100 closing parts from power to the vats without a transfer, or set external loans to −1 and open invoice value to zero.
- In that day's full state, clear every invoice and change loan 2 remaining to 10¹⁴.

The day record omits opening balances, transfers, loan and invoice movements, available shifts and individual holdings of claims. Both invoice totals in the state check add the same remainder from the same loop. External principal has no independent comparison. A single authoritative invoice is good. Summing it twice proves nothing about its creation or disappearance. No checks join successive days. Neither checker runs automatically inside `step_day`.

**Smallest fix.** Feed the checker prior state, ordered deliveries, work, transfers and claim transitions, then independently roll forward accounts, each holder's stock and cost, receivables, loans, collateral and capacity. Match each manifest, delivery, consumption and invoice once. Require the corruptions above to fail. Keep the current checks as cheap local assertions.

### 6. High — The command queue trusts the caller with every account and the clock

`commands.py:1–147`, `world.py:560–679,2635–2640`, `ledger.py:518–551`

`IssueLoan("belt-shipping","person:p-15",10**12,0,100,12000)` credits a trillion in deposits and reserves from a shipping company, securing zero of 100 requested shares. It records debt, so the bank identity holds. There is no lender decision, limit or price approval. An unknown lender instead raises **after** inserting loan 4 and removing all due commands including a following reactor break. `ForgiveInvoice` only writes the supplied authority into a note. Council identity is a string. Repeating a command allocates a fresh sequence number. Stock creation and instant reactor repairs are legitimate test controls on this same interface.

**Smallest fix.** Keep this as a trusted scenario runner. At intake bind a living actor to an authenticated session or delegated AI, an action ID, expected tick and rights over specific accounts. Validate the lender, terms and complete collateral before funding. Deduplicate retries and record ordered acceptances and failures for replay. Route autonomous hiring, trading and repayment through the same handlers. Use one writer and published immutable snapshots with a cursor gap signal. Authority strings and server arrival order alone cannot do this.

### 7. High — Refused workshop exports become unsellable, while a closed yard still trades

`world.py:978–1015,1080–1135,1188–1192,1250–1254,1280–1299`, `port.py:85–157`

Cut off `belt-workshop-buyer` on day 0 and reopen on day 60. The workshop holds **378,000 assemblies** worth 6.993B at contract prices. It offers only today's production. At day 119 a power default blocks credit. At day 149 and every 30 days through 359 it bids for an unaffordable 831,600 of spot power and earns a fresh ban. At day 364 all 378,000 remain, cash is zero and 630,000 jobs still count. There are 7.903B workshop payables. An external rescue is unnecessary to sell one day's inventory.

Separately, set port-yard staff to zero from day 0. On day 15 it unloads manifest 3 and sells 63,000 parts for **8,442,000** without yard shifts or shore power. Visiting ships correctly pay nothing. Their delay is a formula on *potential* traffic, with no queue, and six probe calls can be imposed over stated preferences. Workshop dispatch ignores the port entirely. Even the seven-day 133,000-part reserve only applies to internal buyers. Remove 5,503,700 depot parts on day 0. Ships take 8,160 of the remaining 10,000. Stage 5 can own detailed voyages, but the present survival result assumes a separate, unconstrained freight service.

**Smallest fix.** Separate orders from fabrication, sell from available stock, produce against the gap, cap bids by finance, and allow a funded restart. Give depot handling a minimal capacity and charge, or name and meter an external service. Disclose probe calls and diversion/cancellation days separately from refusals.

### 8. High — The unit of ownership is a job, and names decide who eats

`world.py:681–736,766–787,1691–1744,1775–1815,1911–1928,2234–2305`

- Set Council staff to zero and advance 90 days. `group:worker:ceres-council:outer` is empty but owns **15,000 shares, 2,258,125 scrip and 59,401,500 of debt**. Cash moved with those laid off. Shares, liens, bills and later dividends stayed with the vacant job. Death likewise leaves an addressable account. Turnover blends savings sequentially through the same unemployed pool and adjusts health on only one side. Named hires choose firms uniformly despite the comment saying weighted by churn.
- Set vats staff to zero and remove 39,000,040 meals. Exactly 40 meals are missing. Every group eats first and **all 20 named people** miss both meals. p-08 ends at 928 health, inner yard peers at 965. Food failure days remain zero. The same ID ordering pays groups first when employers lack cash.
- Break all parks for four days. On day 4 the striking workshop supplies **125,000 shifts** and books no wages or wage arrears for them. Named strikers supply none. Conversely, sick non-strikers receive full wages regardless of attendance. A five-day outage is much worse. On day 119 all parks are back but generation is zero and 620,799 have died. At zero health essential crews cannot work, and without service they cannot heal. Ruin is allowed. Free skeleton shifts and identity-based rationing make its boundary unreliable.

**Smallest fix.** Anchor claims to persistent households or explicit owner buckets with estates. Move membership, claims and state together using frozen opening pools. Allocate scarcity by a published ration and payroll rule with carried fractions. Post worked shifts once, including safety duty and explicit sick pay. Test a split and rejoin across shortages and a close. Small employers also need fractional turnover since `count * 20 // 1000` is zero below 50 per ring.

### 9. High — The reactor needs another mass source and the atmosphere restores gas for free

`recipes.py:27–139`, `world.py:1146–1152,1603–1652` · [Ceres checks](../research/checks/ceres.md) · [ship checks §D](../research/checks/ships.md) · [life checks](../research/checks/life.md) · [work checks](../research/checks/work.md)

**Fuel.** 25 g → 219 MWh electric does give 8.76 million MWh/t, one 365-day GWe-year. Adding 438 MWh rejected means 657 × 3.6 GJ / 0.025 kg = **94.608 TJ/kg**. [World Nuclear Association's fission figures](https://world-nuclear.org/information-library/nuclear-fuel-cycle/introduction/physics-of-nuclear-energy) give about 82 TJ/kg U-235 and about 210 MeV per Pu-239 fission. Even perfect U-235 utilization needs about 28.85 g at this efficiency. The Ceres check estimates 44 t for 40 GWe, or roughly 1.1 t per GWe-year. Breeding can consume additional fertile material. It has no stock here. Budget that feed or increase fuel per batch and reprice imports. At 28 GWe the heat assumption implies 56 GW thermal and roughly 7.6–17.4 km² of hot radiating area. The counter assumes unlimited rejection.

**Air and food.** 1.5M × 0.895 kg gives 1,342.5 t O₂/day. 168 batches take 1,512 t water and produce 1,344 t O₂ and 168 t vented hydrogen. Drawing 1,343 daily grows the four-day buffer from 5,376 to **9,206 t** by day 3,830 on seed 1729. Empty that tank and set air staff to zero on day 0, then restore 10,000 staff on day 1. O₂ goes 21.3 → 17.8 → 21.3 kPa. On recovery all 2,000 t made went to daily use (1,343) or storage (657). Nothing repaid yesterday's deficit. At the stated 100 m³/person and 293 K, ideal gas loss is about **0.68 kPa/day** versus the coded 3.5. Full scrubbing also clears backlog without extra capacity. Track gas inventories and excess removal explicitly, carry fractional tonnes and stop at tank target.

The food and water power arithmetic holds. 3M × 16 kWh = 48,000 MWh/day or 2 GW. A 2% loss of 333 L/person-day is 9,990 t/day against 10,000 modeled. But the vats have no specified carbon, nitrogen or nutrient source. Water and generic maintenance parts alone do not establish a mass balance for 3.75 billion kcal/day. Specify a recovered feed stream and losses or label a priced imported input. The life check cautions against a sole microbial diet.

**Labor.** The polar deposit size and location match the checks. At 10–30% water by mass, 33.3 t recovered per shift means at least **111–333 t bulk** per shift. The cited 26.1 and 74.3 are bulk tonnes per eight-hour shift for different mining methods. Allow for grade and recovery or state the automation gain. 14,000 reactor employees do give 0.50 per installed MW, but shifts and annual jobs are conflated. At eight hours/shift and 2,000 hours/FTE, 630,000 daily workshop shifts need **919,800 FTE**, and 63 calls × 250 shifts/day need **22,995 FTE** against 20,000 yard staff. Define shift length, relief and days off before using these headcounts for hiring.

### 10. High — The port scale checks out, the workshop freight and financing remain unbounded

`recipes.py:113–139`, `world.py:298–330,1934–1993`, `ledger.py:222–234,257–268` · [design §§1–4](../station-design.md) · [work checks, lines 16, 29–30](../research/checks/work.md)

63 × 365 = 22,995 calls, **20,005,650 t propellant** and **25,294,500 t water** sold yearly. The refinery consumes 6.5 MWh/t plus 0.30 for melt, giving **15.53 GWe** for that fuel. This fits the mature 2180 scenario in the ship check. The Ceres check's 17–19 GW is a useful higher-cost case. Ten post-warm years on seed 1729 delivered 199,198,680 t of fuel from 199,401,600 t produced. Average total generation was 25.160 GW, 89.86% of nameplate. At the ship check's 83% comparison Ceres averages only 23.24 GW. As a sensitivity test I set each park to 3,320 MW with events off. This constant derating approximates average availability only. After 180 warm days the next 365 produced 17,816 calls with 55 zero-call days and zero refusals.

The workshop uses **22,995,000 parts/year**. Neither part mass nor assembly mass nor cargo capacity exists in the station model. For mean mass *m* kg/part the inbound load is 63 × *m* t/day. Using the work check's 18,000 t bulker example as **usable payload**, here are conditional lower bounds. The hull column assumes uninterrupted 100 days each way, no turnaround, a Belt example within the configured range.

| kg/part | Inbound t/year | Full-load equivalents/year | Hulls needed, rounded up | Landed scrip/kg |
|---:|---:|---:|---:|---:|
| 1 | 22,995 | 1.28 | 1 | 120 |
| 10 | 229,950 | 12.78 | 7 | 12 |
| 100 | 2,299,500 | 127.75 | 70 | 1.20 |
| 1,000 | 22,995,000 | 1,277.5 | 700 | 0.12 |

At 100 kg, opening manifest 3 alone needs **eight** full-size hulls to arrive together. Output is 2,299,500 assemblies/year. If each retains ten parts' mass, allow the same outbound tonnage, possibly on return legs, plus any retained process water. Manifests represent lots of unspecified fleet size. The 63 visits/day neither reserve these payloads nor constrain them.

At stated base prices, daily imported parts cost **7.56M**, local bill **8.82M** (internal markup 1.26M). Wages 97.65M + parts 8.82M + 75,600 MWh × 11 + 1,260 t × 16 = **107,321,760**. Sales 6,300 × 18,500 = **116.55M/day**. Pretax margin 9,228,240/day. Annual outside receipts **42.54075B** less **2.7594B** landed parts leave **39.78135B** before indirect imports. The workshop alone explains most reserve growth. This is a declared placeholder. It cannot validate city size or household solvency.

**Smallest fix.** Declare part and assembly masses, freight capacity, lead time and who pays carriage. Publish gross and net outside flows with the placeholder on, halved and off. Bound external credit or state which markets are unlimited. The support report only sums an empty contract registry. At the metadata ceiling of 30B for the habitat loan, opening reserves are **−6,557,510,800** and both balance identities hold. At workshop scale 1.2, the opening unemployed company-deck group has **−2 people and −4,200 scrip**. Reject infeasible configurations at creation.

### 11. High — Opening costs change the first dividend

`world.py:276–319,1442–1459,2167–2217`

The improved close keeps costs for the reserve and deducts paid interest before tax. Opening water, propellant and meals carry near-full unit costs of 12, 118 and 2. New output capitalizes only materials. Power and payroll are expensed immediately. At base prices the new water carries 1.40/t, propellant 18.80/t and meals 0.086 each. A stable warehouse can lose most of its book value while keeping the same number of meals.

In the month below, polar ice loses **5,491,253** despite generating 15,563,092 cash. Rerun changing only opening water book value to `1_960_000 * 140 // 100` in memory. Profit becomes **10,181,421**, dividend **5,040,000**. The design's steady-day illustration pays about 7.14M. The difference comes entirely from the transition between valuation conventions. Stock destruction at `world.py:638–652` also removes carrying cost without recognizing a loss.

**Smallest fix.** Use one convention for opening and replenishment, book losses, and reconcile cash plus change in working capital to profit. Test the reserve with cash just above and below the threshold. Report the warm start separately.

### 12. Medium — Several green tests cannot establish their claims

`tests/unit/test_station.py`

| Test line | What passed or escaped | Stronger observation |
|---|---|---|
| 53, 67, 488 | Import isolation is real. The year test checks full state only at endpoints. The ten-year test checks just the final day record on full runs. | Inject finding 5's corruptions and check transitions, including after pruning. |
| 162 | After the 60-day shutdown my demand estimate was still 28,706 t. Setting minimum restart stock to zero still gave 63.6 calls/day over the final 30 and 798,910 t closing. | Start with zero orders, history and stock. With the actual floor I got 440 batches, 22,000 t and 25 completed calls on day 0. |
| 199 | I replaced the world's `RepairReactor` class reference in memory with an inert class. The test still passed. Its explicit repairs are after automatic expiry. | Repair one park early against a still-broken control. Assert capacity, cost if applicable and actual calls. |
| 275, 305 | Ordinary continuation and passive reading pass. Neither exercises dismissal ties, missing last prices or edits through returned nested objects. | Use finding 4's save and detached-view tests. |
| 390 | A manually created bill stays open for 35 days. The test bypasses actual arrival and manually releases the first lien. | Follow a real manifest through cutoff, reopening and default. Service a secured loan through final payoff and both foreclosure routes. |
| 463 | The parity test stops after 25 well-fed days. | Cross turnover, arrears, rationing, strike and death with the same starting rights. |

## Independent run totals

I used 180 warm days plus 3,650 days. As in the builder's report these counters include warm-up. On 1729 at full scale I also checked every post-warm day record and ending state. All passed. The first 180 days account for 11,789 of its calls, leaving 228,964 in the measured decade.

| Seed | Workshop | Deaths | Completed calls | Power failure days | Defaults, scrip | End reserves, B |
|---|---:|---:|---:|---:|---:|---:|
| 1729 | 1 | 0 | 240,753 | 50 | 0 | 446.743 |
| 2718 | 1 | 1 | 241,883 | 0 | 216 | 447.597 |
| 1729 | 0.5 | 2 | 241,799 | 21 | 4,698,664,871 | 239.255 |
| 1729 | 0 | 1,500,000 | 40,088 | 1,780 | 5,910,453,325 | 5.530 |

All reported zero support. With no workshop, at day 599 there were 201,009 deaths despite 74,205,387 stored meals. The air plant had no cash. Power credit was blocked by the day 629 close. Air failures began next day and generation later stopped. Port failure days ended at **zero** because no attempted calls means no refusals. These scenarios cannot estimate survival probabilities. The [money check](../research/checks/money.md) supports roughly 2% turnover as a benchmark. Automatic job replacement, pooled wealth and these savings rates remain modeling assumptions.

## One full month by hand

**Seed 1729, no warm-up, records 0–29.** I summed batch counts, actual sales and the ledger's transient `day_transfers` before each next step cleared them. I checked every deposit change against signed transfers and calculated firm results from cash flows and inventory changes separately from the close. No default, open bill, death or net job change. Population 1,500,000, employed 776,000. There were **68** calls every day versus the nominal 63.

| Quantity | Opening | Calculation over 30 days | Ending |
|---|---:|---|---:|
| Polar ice, t | 500,000,000,000 | −42,344 × 100 | 499,995,765,600 |
| Fuel, g | 34,400,000 | −88,421 × 25, another 33M in transit unchanged | 32,189,475 |
| Water, all tanks, t | 2,667,720 | +4,234,400 −1,828,600 prop −45,360 O₂ −300,000 heat −90,000 vats −37,800 shop −2,244,000 ships | 2,356,360 |
| Propellant, t | 770,000 | +36,572 × 50 −2,040 × 870 | 823,800 |
| Oxygen, t | 5,376 | +5,040 × 8 −30 × 1,343, plus 5,040 t H₂ vented separately | 5,406 |
| Food, meals | 42,000,000 | +45,000 × 2,000 −90,000,000 | 42,000,000 |
| Workshop units | 0 | +18,900 × 10 −189,000 exported | 0 |
| Parts on hand | 7,038,700 | +1,378,425 landed −2,539,917 process use −244,800 ships | 5,632,408 |
| Parts inbound | 12,405,825 | −1,378,425, no new dispatch | 11,027,400 |

**Power in MWh.** 88,421 × 219 = 19,364,199 generated, 38,728,398 thermal rejected. Air 4,500 × 160 + 5,040 × 50, heat 3,000 × 300, ice 42,344 × 30, vats 45,000 × 32, propellant 36,572 × 325 and workshop 18,900 × 120 sum to **18,736,220**. Add 581,400 shore use, **42,750 sold but unused** (73 calls reserved daily versus 68), and 3,829 generator rounding. Allocations 19,360,370 × 11 = 212,964,070 billed. Only rounding is called curtailment.

**Money in scrip.** Ship bills 68 × 216,850 + 952 × 200,090 + 1,020 × 199,370 = 408,588,880. Opening voyage margin is 360,000 − **110,000** − 216,850 = 33,150. The design says 140,000 other costs. That would leave only 3,150.

| Account | Opening | Movement | Ending |
|---|---:|---|---:|
| Residents | 8,792,489,200 | +3,502,860,000 net wages −270,000,000 food −451,800,000 rent −625,000 Europe | 11,572,924,200 |
| External reserves | 3,642,489,200 | +408,588,880 ships +3,496,500,000 shop −165,411,000 parts −625,000 Europe | 7,381,542,080 |
| Domestic principal | 18,000,000,000 | −90,000,000 | 17,910,000,000 |
| European principal | 60,000,000 | −1,500 −298,500 | 59,700,000 |
| Bank equity | 2,700,000,000 | +90,000,000 interest | 2,790,000,000 |
| Deposits | 18,942,489,200 | +3,739,052,880 reserve change −90,000,000 principal −90,000,000 interest | 22,501,542,080 |

Gross payroll 3,718,200,000 less 215,340,000 per-worker rounded tax gives the net above. Of tax, 8,580,000 is Council self-withholding. Council cash rises 206,760,000 + 98,726,865 corporate tax −139,620,000 net civic wages −99,000,000 air = **66,866,865**. Family transfers of 694,680,000 cancel within residents. p-08 gains 30 × (190 −11 tax −35 support −6 meals −9 rent) = 3,870, closing at 15,870. Peers start at 6,000 and finish at 9,771 per head after turnover instead of 9,870.

**Firm cross-check.** Net = receipts − purchases, payroll, power and interest + change in inventory value − tax. Housing also pays 90M principal out of cash. All other cash changes equal net less inventory change. No dividend was due.

| Firm | Receipts | Outlays before tax and principal | Inventory change | Tax | Net |
|---|---:|---:|---:|---:|---:|
| Power | 212,964,070 | 93,865,132 | −72,977,988 | 8,301,771 | 37,819,179 |
| Ice | 62,179,720 | 46,616,628 | −21,054,345 | 0 | −5,491,253 |
| Propellant | 208,716,480 | 187,561,664 | −74,863,261 | 0 | −53,708,445 |
| Vats | 270,000,000 | 163,614,000 | −74,170,737 | 5,798,747 | 26,416,516 |
| Air | 99,000,000 | 75,850,760 | −10,379,713 | 2,298,514 | 10,471,013 |
| Housing | 451,800,000 | 297,852,000 | −29,683,047 | 22,367,691 | 101,897,262 |
| Yard | 455,966,044 | 286,276,650 | −117,709,800 | 9,356,326 | 42,623,268 |
| Workshop | 3,496,500,000 | 3,205,011,600 | −10,356,085 | 50,603,816 | 230,528,499 |

## What to keep

Against [the earlier review](society-astra.md), keep the zero-input batch limits and default air priority (1), actual rival quote without direct unemployment or air terms (2), refused-order tracking, replacement prices and genuine zero-history restart (3). Keep named lenders, integer deposits, explicit invoice states and the reserve calculation before reset (4–5). Keep the visiting ship's physical requirements (6), the separate arithmetic checker (7), passive lookups (8), version checks, RNG state and atomic replacement (11), and the shock suite as a starting point (12).

Retest the five blockers first. A useful next acceptance run follows the same worker and creditor through a shortage, job change, checkpoint, settlement and recovery on both live and restored paths. Require identical ownership, delivered work and household outcomes, and prove the checker rejects a missing leg at each step.
