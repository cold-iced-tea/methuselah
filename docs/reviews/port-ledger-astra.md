# Ceres port ledger · independent check of 0650f98

**Too high for the listed boats, potentially low for an industrial Belt.** I would test **0.56 Mt/year** first, then add actual tug, mine and construction orders. The prototype's 45.3 Mt still lacks buyers. Neither the 0.88 Mt midpoint nor the verdict that Ceres cannot support 1.5 million survives a change of assumptions.

References below use P for `docs/places/port-ledger.md`, S for `tools/port_ledger.py`, L for `ledger.md`, T for `where-things-are.md`, F for `family-ship.md` and H for `docs/history.md`. Station comparisons use the separate prototype at `15ba581`. All scenarios are illustrative.

## 1. One hundred boats cannot do the work

**P22–34,51–55,124, S39–41,74.** The 58-job break-even belongs to a four-person chemical *Marrow-R* doing six-day **inner** trips (`9ad12e6:docs/yard.md:14–27`). The budget uses eight-person steam boats like *Good Measure*. F32–34,118–120 gives 7 days inner, **at least** 10 outer in flight and 44 for the long job. At 70/20/10%, that is ≥11.3 boat-days per job. Six thousand jobs need **at least 186 boats** before downtime. Travel alone averages 8.4 days. At 32 jobs/year and 49 shifts each, a boat earns 1,568 shifts against about 2,250 spending (F58–73). More boats alone won't fix it. Charge for time and distance, bundle several repairs per trip, and establish why customers wait when the port has spare berths.

Five separately flown jobs per big call give 1,419 trips at 61.2 t each and **0.558 Mt** including lighter fuel. Holding 100 boats and saturating the mixed schedule gives **≤0.685 Mt**. Both keep the other middle guesses. The high case needs ≥713 boats against 400. One guess also drives traffic. **225 of 284** are 150 family ships returning every 243 days. The claim in F38–40 takes 404 days round trip. Give them shorter actual routes.

## 2. The income account counts local spending as exports

**P59–97, S77–110.** I rebuilt the rows using end mass × (exp(Δv/exhaust speed) − 1), a 14.8794% lighter allowance and the script's billing assumptions. Rounded totals agree.

| Annual measure | Low | Middle | High |
|---|---:|---:|---:|
| Big calls as coded | 181.46 | 283.76 | 399.36 |
| Plain water / feed for splitting, thousand t | 240 / 87 | 688 / 192 | 1,960 / 442 |
| Water and fuel / other port bills, million scrip | 16.5 / 97.2 | 38.8 / 163.7 | 95.4 / 284.2 |
| Claimed outside receipts, billion | 1.835 | 4.626 | 9.715 |
| Imports at 8 / 15 / 25% respectively, billion | 3.839 | 7.198 | 11.997 |
| People funded at those respective rates, millions | 0.717 | 0.964 | 1.215 |
| People funded at fixed 15%, millions | 0.382 | 0.964 | 2.025 |

- Roads and lighter purchases alone account for **26.8M of 38.8M** (367,200 × 16 + 144,236 × 145). Count the outsider's final bill once. S84 bills just 1,500 of 6,000 jobs with no explanation. Family calls bring 99.1M of the 163.7M services if all are external. Identify owners, crew residence, the six spending days and subcontractors. L104 already includes hulls and rebuilt joints. Separate these from new builds, annual overhauls and call repairs. Use net interest and fees, allowing for claims and foreign costs.
- S67–73 gives 357 large hulls. At 30 years the **entire listed fleet** replaces 11.9 per year. Local replacements earn no foreign exchange. Don't assume Ceres wins them all. The 1B financial line has no counterparties. Water sales alone are a small earner at these prices. The claimed 1% share depends on the other sales.

**Is 15% fair?** A plausible expensive case. Payroll is 47.987B on S14. Middle receipts break even at **9.64%**. Even 10% leaves 173M short. The smallest two proposed upgrades clear 15% by only 29M before extra inputs. The population figures divide fixed receipts by assumed per-person imports, even though output and imported components change with employment.

For a check, price L102–106's five Mars rows in order at guessed landed scrip/kg of 3, 12, 4, 200 and 12. That's **1.354B**. Inside P19's 40,000 Earth tonnes allow L140's 44 t reactor fuel at 30/g (**1.32B**). At 40 versus 120/kg for the remaining 39,956 t, total goods cost **4.272B versus 7.468B**, 8.9% versus 15.6% of pay. Middle receipts cover **49/kg** before foreign services. Price medicines, chips, imported tooling and royalties separately. A local workshop can save freight while still importing its costliest inputs. The prototype's placeholder alone takes 22.995M ten-kilo parts/year, **229,950 t** versus 110,690 t inbound here. Replace its input bill too (`methuselah/station/config.py:223–245`, `recipes.py:125–146`, `4844576:docs/station-design.md:42,94–95`).

## 3. The dividend depends on charging for waste

**P101–114, S111–117, L60–69.** 333 L × 2% × 1.5M × 365 = **3,646,350 t**. That's 6.66 L lost per resident daily, about 125 MW just to melt replacements. Affordable on ice if brine, sludge and leaks really carry it away. [EPA's household average](https://www.epa.gov/watersense/understanding-your-water-bill) includes outdoor use. [NASA's 98% demonstration](https://www.nasa.gov/missions/station/nasa-achieves-water-recovery-milestone-on-international-space-station/) involved a much smaller personal allowance. Use 333 as a generous municipal circulation case. Measure losses by stream, including condensate returned. Don't also charge for the essential ration, vats and parks inside that same loop.

The script charges every makeup tonne despite the free ration. At 100/t, (3.65M × 88 + 879,613 × 4) / 60,000 = **5,412 scrip**, 41.6 town shifts. The bill is 1.87 shifts per resident. At 100 L/day and 99% recovery the dividend falls to **6.6 shifts**. The prototype takes 18% tax and distributes half of net profit subject to reserves, cutting even 41.6 to at most **17.1** on those margins. Six shares then cover 102 of 240 shifts. Even keeping 6,800 ice workers at 290 × 250 costs **493M** against **379M** from these two water streams before other costs. Reprice and resize the utility before promising a living. Keep a free ration and test a charge for reliable water service independent of litres lost. H49–55 supports founding shares. H66–69 calls the split between water and port fortunes a proposal despite P101,114. See station `config.py:179–188,258–276`, `world.py:5045–5053`.

## 4. Missing mass, hulls and people

- **P42–57,116–120, S22–36,53–60,120–122.** Middle fast ships take **5,314 t hydrogen** from 47,504 t of feed. Account for oxygen separately. At 6:1 mixture the 144,236 t of lighter fuel plus fast hydrogen need 231,714 t feed and leave 82,165 t oxygen (`research/checks/ships.md:164`). S54 lifts all fast-ship feed, treats down cargo as new up trips and omits the 8,000 t Earth backhaul. Match loads both ways. Earth-bound feed averages 186,647 t/year, worth 9.1M at S87's prices versus P116's 3M at the plain rate. S121's seasonal 2,655 t/day **excludes** lighters, assumes all fast ships join and says nothing about US ownership. Prestocking can remove the squeeze. Most split fuel powers local lighters that Themis cannot attract simply by opening.
- **Unpriced demand cuts both ways.** For each million tonnes of final mass moved 1 km/s, mine or construction tugs burn 331,000 t at 3.5 km/s exhaust or 33,900 t at 30. Charge only Ceres refills, excluding tows already counted. Robots still move ore but need no passenger seats. A new 0.1 km² habitat shell at 3 t/m² buys 300,000 t **once** if local rock loses the bid. Farms need initial fill and unrecovered losses. Supplying all off-Earth households outside Ceres and Mars with their essential makeup gives only 208,000 t/year including Vesta. A Vesta sailing wave alone takes **1.356 Mt** with tanker burn before lightering. Annual averages hide the peak.
- **P18–32, S62–75, T85–92,111–114,167–169.** Middle calls are 18/3.18 + 1.6 + 37.5 + 12 + 225 + 2. Add 48/17.2 charter calls for **286.55** if distinct. Sixteen berths reflects mean occupancy. Mars needs at least 23 ships. Six Earth freighters fall just short of 6.144 hulls. Two outer calls/year need ≥17 hulls even at the listed Jupiter coasts, against ten. Reconcile fast ships' 20 km/s with the 31 km/s express example. The crew sum of **5,950** works as rostered. 37.5 full liners deliver 15,000 passengers with 27,123 inbound on average. Equal return traffic adds 19,726, leaving only 13,151 of L30's 60,000 for all other journeys and unlisted residents. At 25,000 each way, 78,082 travellers exceed the allocation.

## Earlier fixes checked

I get **10,662,430 awake**, 70,690 / 133,800 / 40,000 trade tonnes and 104.85 t of listed fuel. All 118 elapsed times agree with the dates. L71–75,124–126 and T76–81,95,115–116 fix the reversed ice route, overflow storage, missed Mars return and search limits. The ownership, attribution, fare and late-arrival edits mostly landed. Keep the school versus quarry, Strip night school, rival weld inspections and relay mechanics (`belt.md:85–97,316`, `mars.md:124,157–158,167–175,209`, `earth-moon.md:99,318`, `names.md:124–126`, `world-bible.md:71–73,126`).

Still open are F40–50's **404 days at 606–929 mSv** against 600, F159's reliance on 2,712 boats, H64's ideal Mars trip, H74's old daily count, L140's 40 GW versus the prototype's 28 and `belt.md:270` omitting the L1 origin of the Callisto fare. Test one seasonal manifest with owners, paired loads, storage, paid jobs and actual return dates before fixing the population or the politics.
