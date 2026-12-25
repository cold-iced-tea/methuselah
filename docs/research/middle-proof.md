# Proof: a new middle for the world model

Section 5 of the Paradox study asked for this proof. It runs three real regions (United States, China, West and Central Africa) with six goods, our people and accounts, and a new middle: workplaces with stock and cash, prices set by the shelf. The rival is the current model at `24116ed`.

**This part was written and committed before the first run of either model on three regions.** The part headed "Results" comes later.

## Pass marks

The same marks, seeds and shocks apply to both models. Test seeds are 7001 to 7040. I may look at seeds 1 to 4 while building, and never at the others.

| # | Mark | Where the number comes from |
|---|---|---|
| 1 | 1990 to 2000: the mean error in the three regions' output, and in their people, is no worse than the current model's | Section 5. This window has been seen, so it is a floor, not a sealed test |
| 2 | At least 36 of 40 runs to 2180 are sane | Section 5 |
| 3 | At least 36 of 40 runs touch no limit for more than 5 years running in any region | Section 5 said "a few years". Most shocks in `events.py` last 3 to 6 years, so 5 covers one shock |
| 4 | Marks 2 and 3 hold at all nine pairs of price and wage speeds below | Section 5: speeds come from data, not from hunting for a pass |

A run is **sane** if none of these happens:

| Fault | Where the number comes from |
|---|---|
| The current model's own checker finds an error (its rule that one region may not pass 55% of output is off: with three regions the United States starts at 53%) | `checker.py` |
| Home debts of firms, households and state pass 5 years' output | The highest today is Luxembourg at [about 4.5](https://www.businesstoday.in/world/story/from-japan-to-switzerland-who-is-carrying-the-biggest-debt-burden-across-the-world-554399-2026-09-10) |
| One region makes over 90% of output | Small model |
| Over half the world's workers are idle | Small model |
| Over 0.5% of a region starve in a year with no shock there in the ten years before | Small model; `step.py` uses the same 0.5% in its test for collapse |
| That many starve while the region's exports (food in mine, all goods in the current model) are worth more than what the hungry lack | The fault the first review found |
| World use of goods per head falls below half its earlier peak | Small model |
| Money turns over at less than a quarter, or more than four times, its first speed | Small model |
| **Trade dies:** world trade, as a share of output, stays under a tenth of its first share for 10 years | From before the First World War to 1939 it fell [from 32% to 11%](https://www.rug.nl/ggdc/html_publications/memorandum/gd126.pdf), about a third. A tenth is far beyond the worst on record |
| A good's price in hours of work, allowing for know-how, moves over 20 times from its start | Small model. The current model has one price, so it can fail this only once |
| A shelf meets under half its orders for 3 years running | Small model. The current model keeps no such record and cannot fail this, which favours it |

**A limit** is a fixed number in the code that stops something moving, such as "the exchange rate may not pass 4.2". Plain arithmetic does not count: nobody can spend, ship or lose more than there is, and shares stop at 0 and 1. I count limits in both models the same way, by recording each time one binds. In the current model I do this from outside, without editing its files.

## Why trade dies

I took the merged small model apart on 40 seeds before writing this. Trade does not die for want of anything to gain: at every date, 20 to 30% of routes still pay after freight.

1. **The money changers go broke.** Each region's changers sell a scarce money at yesterday's price, then see it rise. Their tills lose about four fifths of their value to this by 2065. After that, 40 to 60% of the paying routes cannot get foreign money.
2. **Merchants go broke too,** and nobody restarts them. In runs where trade dies, about half the paying routes lack merchants' cash.
3. **Goods are the same everywhere,** so trade needs a price gap wider than freight. As know-how spreads, the gap narrows, and trade fades even when money is there. Lending to the changers doubled trade but did not stop this: it still died in 13 runs of 40.

**The cures**, each a cause and not a floor under trade:

- No tills. Importers pay through banks, which then owe each other. Our accounts already do this.
- A failed merchant is wound up like any other firm, and new owners start again.
- A region's goods differ from another's. Buyers want some of each, and switch as prices move. The switching strength is 3, the mean after correction in [a survey of 3,524 estimates](https://www.cnb.cz/export/sites/cnb/en/economic-research/.galleries/research_publications/cnb_wp/cnbwp_2019_12.pdf). I also run 2.5 and 5.1, the ends of its range. First shares come from the current model's own opening trade.

## Speeds, from published evidence

| Speed | Low | Middle | High | Source |
|---|---|---|---|---|
| Share of a price gap closed in a quarter | 0.24 | 0.32 | 0.48 | [8.7%, 11.9% and 19.4% of US consumer prices change in a month](https://business.columbia.edu/sites/default/files-efs/pubfiles/3556/fivefacts.pdf), Table I: without sales, without sales in the earlier years, and with sales |
| Rise in pay in a quarter for each point by which work is scarcer than normal | 0.05 | 0.075 | 0.10 | A year's pay growth moves [0.2 to 0.3 points for each point of unemployment, and up to 0.4 in national US figures](https://www.rba.gov.au/publications/rdp/2021/2021-09/benchmark-linear-model.html). Divided by four |

All nine pairs are run. **Weak points of this evidence:** it is mostly American and Australian, from calm decades. Prices in shops are not prices at mines. How often a price changes says little about how far it moves.

Exchange rates close half of any gap in what money buys in 4 years, the middle of [the usual 3 to 5](https://web.williams.edu/Economics/macro/rogoff.pdf) (search extract). They also answer the balance of payments at the speed the current model uses.

## What is shared, and what is new

- **Shared:** single-year ages by sex, births, deaths, moves abroad, schooling and know-how, all by the current model's rules and its calibrated settings; the opening accounts and foreign claims; the ledger of flows; the checker. A test will show that my copy of the people and know-how rules gives the same numbers as `step.py`. If its builder changes births and hunger, this copy goes stale.
- **New:** firms, goods, prices, pay, lending, trade, and robots that get dearer as the easy jobs run out. There is no ceiling on robots.
- **Left out of mine:** informal work as a separate sector, energy imports, upkeep backlogs and smuggling.
- **Three regions alone:** the current model's list of regions is narrowed in memory. Its opening foreign claims are rebalanced to add up to nothing, and each region keeps the openness to trade it had with the whole world. I also run it with all 14 regions and read off the same three, to see what the narrowing does.
- **Shocks:** drawn by `events.py` for each seed, about five a run. At `24116ed` nothing applies them, so I wrote one translation into the fields both models read: a bust freezes credit and writes off loans; a political break lowers governance and know-how; a reform raises both; a trade shock and sanctions cut trade.

## Rules for myself

1. After the first run I fix only plain faults: crashes, books that do not add up, or code that does not do what this page says. Each fix is listed below.
2. No setting above changes after a result is seen.
3. I stop after this one proof, pass or fail.

---

# Results

**Recommendation: keep the current middle.** Mine fails all four marks. It curbs the death of trade, but its economy breaks down around 2060.

Code: `methuselah/worldmiddle/` and `tools/middle_proof.py`. Nothing under `methuselah/worldmodel/` was changed.

## Read this first

1. **Three regions alone is a poor test of the current model.** With all 14 regions and the same marks, seeds and shocks, it passes the sanity mark in 39 runs of 40. Cut to three, it passes in none. So "0 against 0" below does not mean the two are equal. My middle has never run 14 regions.
2. **The current model cannot fail some marks.** It has one price, no shelves, and idle work held under 28%.
3. **My middle rests on guesses.** The amounts of power and ore each good needs, spare stock, land, the wear on ore seams and how fast firms hire are assumed. They are marked in `core.py`. One of them, ore for power, sits at the centre of the failure.
4. **Test seeds 7001 to 7040 are now used up** for this middle. I also used them in a side run after the proof. Any later version needs new ones.

## The marks side by side

| Mark | New middle | Current, three regions | Current, all 14, same three read |
|---|---|---|---|
| 1. Mean error in 2000: output | **41.1%** | 24.7% | 14.6% |
| 1. Mean error in 2000: people | 1.7% | 2.3% | 1.8% |
| 2. Sane runs to 2180 | **0 of 40** | **0 of 40** | 39 of 40 |
| 3. Runs with no limit held over 5 years | **0 of 40** | **0 of 40** | **0 of 40** |
| 4. Marks 2 and 3 at all nine speed pairs | **0 of 360** | has no such speeds | has no such speeds |
| *Runs that reach 2180 at all* | 5 of 40 | 40 of 40 | 40 of 40 |
| *Runs where trade dies* | 0 of 40 | 0 of 40 | 0 of 40 |
| *Median year of the first fault* | 2058 | 2050 | none |

Mark 1 needs both output and people, so the new middle fails it. Guessing that nothing changes after 1990 gives an output error of 34.6%, better than mine. Carrying on the trend of the 1980s gives 6.3%, better than every model here.

**First faults.** In mine, debts pass 5 years' output (29 runs), over half the workers are idle (6), or Americans starve beside plenty (5). In the current model on three regions it is always famine without a shock. I did not look for its cause.

**Speeds.** With prices closing 24% of a gap a quarter, 12 to 17 runs of 40 reach 2180. At 32%, 2 to 5 do. At 48%, none does, and the median run fails by 2034. With buyers who switch less readily (2.5), 8 reach 2180. With buyers who switch more readily (5.1), none does.

## What each leans on

The middle run by number of different limits held for over 5 years: **1** in mine, **16** in the current model on three regions, **11** with all 14.

- **Mine:** 11 runs held none, but all 11 broke down before 2180. The rest held the shared rule for the drag of old age (20 runs, China), homes bought with at most 20% of cash (10 runs), or owners putting in at most 5% of their money (1 run).
- **Current, three regions, all 40 runs:** the floor on factory use and the floor on stock's push on price, both for 153 of 155 years in the United States; the rule that full warehouses cut imports to a fifth (149 years); the caps on what foreign debt does to trade (147), on loans (55 there, 40 in West and Central Africa) and on the trade gap.
- **Current, 14 regions, all 40 runs:** loans in West and Central Africa at their cap for 74 years; homes saving their least in China (61 years) and the United States (37); American factory use at its floor (24) and its price push at its floor (25); Chinese state borrowing at its cap (35).

So the current model's sane runs still lean on fixed numbers. That finding holds whatever happens to mine.

## Did the cure for dying trade work?

**Partly shown.** Trade died in 11 of 40 runs of the small model, and in your 11 of 30. Here it died in none of 40, and in 1 of 360 over all speeds. But most of those runs collapse, and trade as a share of a shrinking economy says little.

The side run below is better evidence. There every run reaches 2180, and trade ends at 12% of output against 16% at the start; the lowest of 40 ends at 7%. Banks owing each other, and goods that differ by region, kept it alive. I cannot say how much each did: with nearly identical goods the model blows up within three years. Restarting failed merchants made almost no difference.

## Why my middle breaks

**Power and ore starve each other.** Power needs ore as fuel, and digging ore needs power. When ore runs short, my rule gives it to whoever gets the most sales from a unit. That puts power last. Less power means less ore, and then less of everything. By the late 2040s in the run I took apart, shelves in West and Central Africa met about three quarters of orders while a third of workers there were idle.

**Test of that cause, after the proof and not counted in it.** I let power buy ore first and changed nothing else (`tools/middle_proof.py side 7001 7040`):

| Same 40 seeds, middle speeds | As proved | Power first |
|---|---|---|
| Reach 2180 | 5 | 40 |
| Sane | 0 | 0 |
| Year of the first fault, median | 2058 | 2171 |

**What then remains:**

- **State debt in West and Central Africa.** In the run I followed, it passes 3 years' output by 2160. The state can no longer pay pensions, and the old go hungry while workers eat three times what they need. My middle has no way for a state to settle its debts at home.
- **Fast prices.** At 48% a quarter it still breaks down, in 12 runs of 12. I have not found why.
- **China in the 1990s** still comes out 73% too small. Part of that is the opening trade: with only three regions, the current model has China importing 58% of its output in 1990. With each region held to its real openness the miss is 50%, still poor.

## What I fixed after the first run

All on seeds 1 to 4, before the test seeds:

1. A crash when exchange rates moved household accounts.
2. The United States opened with less food than it ate and sold. Food made now covers both.
3. Firms judged what they could invest after paying wages but before counting the quarter's sales, so they stopped building. They now count both. **This is the closest call:** it is a fault of timing, but it also helped.
4. Scarcity of work stopped counting at full employment. The page says every point counts.
5. In the runner: a run whose numbers blow up counts as failed from that year; the 46% limit on investment counts only when it binds.

Two slips in the runner came to light on the first try at the test seeds: it could not report a run that ended early, and it mislabelled a world-wide limit. Neither touches a model. I saw only one current-model run before fixing them. No setting was changed.

## If anyone goes on

This proof stops here. The one lead worth keeping is that a single rule about who gets scarce ore moved the first fault by over a century. A second try would need its own page, new seeds, all 14 regions, and a way for states to settle debts.
