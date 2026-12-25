# What Paradox's games can teach our world model

**Answer.** Keep our people, money accounts, checker and past test. Replace the middle of the model (firms, goods, prices, trade) with workplaces that hold stock and cash, and prices set by what is on the shelf. Victoria 2 had the better idea and broke because money got stuck. Victoria 3 got steady by making money and goods from nothing, which our rules forbid.

## Worst doubts first

1. **My small model is not solid.** With yearly chances of shocks, 26 of 40 fresh runs pass every mark. None of the 40 loses a region for good, but trade fades to almost nothing in 11, and one good runs short for years in 4.
2. **It depends on two speeds I guessed.** Where prices move about five times faster than wages or more, 18 of 18 runs pass. Where they move 2.4 times faster or less, 4 of 36 do. My main setting is 2.4. Real data must set those speeds.
3. **It passed once for a bad reason.** Exchange rates had run away, trade had stopped, and my marks missed it. I added the mark "trade died". Other blind spots may remain.
4. **One hidden cap still bites.** Robots may do at most 70% of most work, and they reach that by about 2115. Raise it to 94% and only 1 run of 6 passes.
5. **It proves rules, not forecasts.** Every number is made up. Living standards rise about 15 times by 2180 because I assumed 1.2% better know-how a year, plus robots.
6. **Some sources I could not open.** Paradox's wikis and forum mostly refuse automatic readers. Links marked † rest on search extracts, not the whole page.

## Victoria 2 against Victoria 3

The description we were given is half right. Victoria 2 does have a world market, purses for each group of people, and [factories built by capitalists that can fail](http://cdn.akamai.steamstatic.com/steam/apps/42960/manuals/Victoria2_onlinemanual_English_USA.pdf)†. But a [working rebuild of its rules](https://github.com/schombert/Project-Alice/blob/main/docs/rules.md) shows the market's stock is mostly one day's leftovers, and money is not conserved: buyers' money vanishes and sellers are credited separately. Its prices are capped too, at [a fifth to five times a base price](https://github.com/adrunkhuman/Victoria2-Reverse-Engineering).

| | Victoria 2 | Victoria 3 |
|---|---|---|
| Money | [Gold mines add it, loan interest removes it](https://www.gamedeveloper.com/design/deep-dive-modeling-the-global-economy-in-victoria-3) | [Goods turn into money when made; "taps on full blast"](https://www.gamedeveloper.com/design/deep-dive-modeling-the-global-economy-in-victoria-3) |
| Price | [Creeps towards a level set by supply and demand](https://github.com/schombert/Project-Alice/blob/main/docs/rules.md) | [25% to 175% of a fixed price, from today's orders](https://vic3.paradoxwikis.com/Market)† |
| Shortage | [Served by rank: first gets all, last gets none](https://github.com/schombert/Project-Alice/blob/main/docs/Devlogs/2023-05/log_en.md) | [More can be bought than was made](https://www.gamedeveloper.com/design/deep-dive-modeling-the-global-economy-in-victoria-3) |
| Gained | Scarcity is real; crashes have causes | ["No fear of eventual market collapse"; a new building's effect can be shown beforehand](https://www.gamedeveloper.com/design/deep-dive-modeling-the-global-economy-in-victoria-3) |
| Lost | Freezes late in the game (below) | No stocks; [price cannot part from value](https://www.gamedeveloper.com/design/deep-dive-modeling-the-global-economy-in-victoria-3) |

**Why Victoria 2 freezes.** Victoria 3's lead designer says a poor exporter can drain money over thousands of rounds until the world economy collapses, and that this happened ["with some frequency"](https://www.gamedeveloper.com/design/deep-dive-modeling-the-global-economy-in-victoria-3). Players and modders name four causes, and I tried three of them:

- **Treasuries hoard.** One modder's study of saved games put [over 90% of all money in state treasuries](https://www.moddb.com/mods/viconomicngtr-nogoldtaxrefund/news/a-mod-to-repair-the-game-economy)†. The cure was making states give it back.
- **Interest vanishes.** It is [destroyed, not paid to anybody](https://steamcommunity.com/app/529340/discussions/0/7405657202103654183/?ctp=2). The rebuild now [pays it back to the bank](https://github.com/schombert/Project-Alice/blob/main/docs/Devlogs/v1.2.0/README.md).
- **Shortages go by rank.** The rebuild [shares them equally](https://github.com/schombert/Project-Alice/blob/main/docs/Devlogs/2023-05/log_en.md) instead.
- **Too many factories, too little raw material.** One player found [three quarters of factories short of inputs](https://steamcommunity.com/app/42960/discussions/0/3105766884446731512/)†. I did not test this one.

## What the small model shows

`python3 tools/small_world.py` runs three regions, six goods, people by age in two wealth classes, and rival workplaces from 2026 to 2180, six runs a line, in about half a minute. Money, goods and people are counted every quarter.

| Rule | Pass | What happens |
|---|---|---|
| **Stock prices, all honest brakes** | 3 of 6 (26 of 40 fresh) | Debt near one year's output; about 11 firms fail; no region lost |
| Victoria 3 prices, but real goods and money | 0 | The fixed base price goes stale as wages move; half the world is out of work; all six lose a region |
| Same, base price following today's cost | 0 | Usually survives, but the limit hides shortages, so shelves stay empty |
| Victoria 3 prices, open books | 0 | Mostly steady and very rich, on goods nobody made: 46 for every 100 really made |
| Interest never paid back out | 0 | All six collapse |
| Treasuries hoard | 0 | All six collapse; treasuries end with all the money |
| The rich hoard | 0 | All six collapse by about 2040 |
| Shortages served in a fixed queue | 0 | All six collapse |
| Anybody may borrow, nobody fails | 0 | Debt runs away in five, from 2053; trade dies in all; two lose a region |
| Robots need no power, plant or minders | 0 | Living standards 2,000 times higher; most people out of work |
| Exchange rates never move | 0 | Trade dies in all six; otherwise fairly healthy |
| Exports served first | 5 of 6 | Harmless here, because buyers must still pay |

**The lesson for us:** conserving money does not save us from Victoria 2's freeze. Money can be fully counted and still be stuck. It must have a way back from lenders, treasuries and the rich. These collapses are harsher than life, because my states never print money or mount a rescue.

One fault taught as much as the table: firms hired people without the ore or cash for power to use them. Fixing that, and letting them borrow for ore, stopped most of the late collapses.

## 1. What stops each game exploding or freezing

| Game | Brake | Honest cause, or cap for play? |
|---|---|---|
| Victoria 3 | [Price limits](https://vic3.paradoxwikis.com/Market)† | Cap |
| | [Credit limit from the cash held by buildings; default and bankruptcy](https://vic3.paradoxwikis.com/Treasury)† | Honest: lenders have limits |
| | [Gold piles count for less past a point](https://forum.paradoxplaza.com/forum/developer-diary/victoria-3-dev-diary-12-treasury.1488588/)† | Cap |
| | [Learning limited by literacy, and spreading from others](https://forum.paradoxplaza.com/forum/developer-diary/victoria-3-dev-diary-27-technology.1502428)† | Honest |
| Victoria 2 | [Unprofitable factories shed workers and close; loans limited by tax base and bank reserves](https://github.com/schombert/Project-Alice/blob/main/docs/rules.md) | Honest |
| EU IV | [Inflation raises costs; bankruptcy clears loans but hurts for years](https://eu4.paradoxwikis.com/Economy)† | Honest idea, invented numbers |
| EU V | [Goods in store, with prices moving in steps](https://eu5.paradoxwikis.com/Game_concepts)† | Honest, though [one player reports lasting gluts](https://steamcommunity.com/app/3450310/discussions/0/562545740485909637/) |
| | [Control fades with distance from the capital](https://eu5.paradoxwikis.com/Country)† | Honest |
| CK3 | [Inheritance splits realms](https://www.highgroundgaming.com/ck3-succession-guide/)† | Honest |
| Stellaris | [Size makes research dearer](https://stellaris.paradoxwikis.com/Empire)† | Mostly a cap |

An early Victoria 3 test let interest rise with debt and got ["death spirals"](https://forum.paradoxplaza.com/forum/developer-diary/victoria-3-dev-diary-12-treasury.1488588/)†. Expect the same: ours needs failure and a fresh start, not only dearer loans.

## 2. Believable history, and where they script it

They mostly set starting conditions and pressures, then let rulers act on them. They script at the edges. Hearts of Iron IV has a [mode that makes countries follow history](https://forum.paradoxplaza.com/forum/threads/hearts-of-iron-iv-development-diary-54-ai.924168/post-21070261)†. EU V's Black Death can be [set to its real date, set to random, or switched off](https://forum.paradoxplaza.com/forum/developer-diary/tinto-talks-75-6th-of-august-2025.1854212/page-5)†. Stellaris schedules a [late crisis](https://stellaris.fandom.com/wiki/Crisis)†.

Players complain that [big empires never decay](https://admin-forum.paradoxplaza.com/forum/threads/stagnation-decay-and-blunders-feature-implementation-request-why-all-great-empires-fall.1760603)†, that EU V [settles into a standstill](https://steamcommunity.com/app/3450310/discussions/0/570426104667463268/)†, and that late Victoria 3 [runs out of things to build](https://steamcommunity.com/app/529340/discussions/0/4141690560291820879/)†.

## 3. Showing why

The best trick is Victoria 3's: it [shows the likely gain or loss before you change how a workplace runs](https://forum.paradoxplaza.com/forum/threads/victoria-3-dev-diary-5-production-methods.1480760)†, and its journal [warns of trouble before it lands](https://forum.paradoxplaza.com/forum/developer-diary/victoria-3-dev-diary-31-journal-entries.1508059/post-28039462)†. My model does a plain version: each failure is logged with its cause, what was owed, who lost and who took over (`small_world.py why`).

## 4. Beside our model

- **Take:** goods in store; workplaces with their own cash that can fail; lending only against earnings; savings of the rich flowing into firms; failing firms passing to new owners; know-how that spreads; warnings before events.
- **Refuse:** goods or money from nowhere; prices tied to a fixed base; shortages served by rank; crises on a date; making size itself a penalty.
- **We already do better:** exact counts of money and people; ages by single year; a separate checker; a sealed test on 1990 to 2000 that beat a simple trend (output wrong by 7.6% against 9.7%).
- **We do worse:** our review (`docs/reviews/world-model-astra.md`, on the world-model branch) found firms borrowing for ever to pay interest, robots with no power bill, no goods in store, and a region exporting more than it makes while it starves.

## 5. The decision

**Recommendation: keep the outside, replace the middle.** Adding brakes one at a time to a middle with no shelves means more caps, because nothing in it can say "sold out".

**Can one style serve settlements too?** The record can: one exchange of goods for money, never more than the shelf or purse holds. The timing cannot. A settlement needs named people and daily deals; the world needs groups and quarters. Power and care cannot be stored, so their price must come from orders against capacity. The shared base should keep prices out of its exchange rule, as it does now.

**Smallest proof, one day of agent work.** After the current repair lands, take three real regions from our model (the United States, China, West and Central Africa) and these six goods. Keep our people and accounts; swap in this middle. It passes if:

1. it does no worse than now on 1990 to 2000;
2. at least 36 of 40 unseen runs to 2180 stay sane, with trade alive;
3. no limit is touched for more than a few years, robots' included;
4. price and wage speeds come from data, not from hunting for a pass.

**What would change my mind:** the repaired current model passes the same marks without leaning on its caps; the new middle does worse on the past; or it stays sane only at speeds the data rules out. In any of those cases, keep what we have.
