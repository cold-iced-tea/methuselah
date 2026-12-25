# What GearCity can teach our parts, designs and makers

Ideas and rules only. Everything about our game is **(proposed)** unless marked **(Kash)**; **G** marks a guess. Sums: `tools/steam_thruster_trade.py` (add `--yard DIR` for the price-list check, run on branch `part-yard`).

## Doubts first

1. **Nobody can design a module in our game yet.** Yard's `create_original_design` only arranges modules that already exist.
2. **Yard's price list makes design pointless.** Of its 54 modules (its page says 37), **35 cost less than the parts inside them**, and 44 less than parts and labour. A 400 t water tank sells for 68,000 and holds 320,400 of parts. Buying modules to strip them would beat any trade.
3. **One of the three choices in my own example has a single best answer.** It is shown below.
4. **The boat market is tiny:** 55 boats, itself a guess.
5. I have not played GearCity. Its manual says its formulas [may not match the code](http://wiki.gearcity.info/doku.php?id=gamemanual:gm_engines_design). Many player comments are from early versions, and I found no good account of how its rivals fail in a slump.

## How GearCity works

**Designing.** You draw a chassis, an engine and a gearbox, then a car around them.
- The [chassis](http://wiki.gearcity.info/doku.php?id=gamemanual:gm_chassis_design) alone has about twenty sliders: size, weight, suspension, focus, materials. A simple mode [cuts each part to three](http://wiki.gearcity.info/doku.php?id=gamemanual:gui_rnd).
- The engine must [fit the chassis, and the gearbox must bear its torque](https://www.gearcity.info/tutorials/Scripts/DesigningACar.txt).
- New part types need [a year and a skill](http://wiki.gearcity.info/doku.php?id=gamemanual:howto_designskills). Skill follows the average rating of your last five years' designs, so poor work lowers it. Research money helps.
- Parts are reused across cars. A new generation costs [15% of a new design, 5 points more for a gearbox, 10 for an engine, and full price for a chassis](http://wiki.gearcity.info/doku.php?id=gamemanual:howto_newgeneration).

**The market.**
- Each car type [weighs the same ratings differently](http://wiki.gearcity.info/doku.php?id=gamemanual:references_vehicletypeimportance). Buyers are also split by what they can afford.
- A table shows [every line of the score](https://www.gearcity.info/tutorials/Scripts/BuyerRatingDetail.txt). Most ratings give up to 500 to 1,000 points. The model's image gives up to 5,000, quality 4,000, marketing 2,100. More dealers help too.
- Cars [lose buyers after 5 years, parts after 15](http://wiki.gearcity.info/doku.php?id=gamemanual:design_cylces). [Tastes and incomes differ by region](http://wiki.gearcity.info/doku.php?id=gamemanual:howto_optimal_design_tips).
- Bulk contracts set minimum specifications, but [lobbying counts most](https://www.gearcity.info/tutorials/Scripts/ContractWinners.txt).
- A licence is a fee plus a royalty per unit. You [cannot refuse a rival or end the deal](https://www.gearcity.info/tutorials/Scripts/Licensing.txt).

**The factory.**
- Running lines faster [lowers quality](https://www.gearcity.info/tutorials/Scripts/FactoryWindow.txt). Plant wears and is refitted. Unsold cars go for scrap.
- Raising the price to cover fixed costs cuts sales, which raises the cost of each car: [a death spiral](https://www.gearcity.info/tutorials/Scripts/TotalUnitCosts.txt).
- Banks [will not lend once you are failing](http://wiki.gearcity.info/doku.php?id=gamemanual:howto_financing).

**Rivals and history.**
- Each rival has [a fixed temperament](http://wiki.gearcity.info/doku.php?id=modtools:aieditor): what it likes to build, how hard it prices, how readily it licenses. Rivals [sometimes imitate a success](https://steamcommunity.com/app/285110/discussions/0/152390014798714187).
- A [dated file](http://wiki.gearcity.info/doku.php?id=modtools:turneventseditor) moves interest, fuel prices and demand. War [halves or stops a city's trade](https://www.gearcity.info/tutorials/Scripts/War.txt), and idle plants may make munitions.

## What players say

**They love** the depth, and the stories it leaves. One tells [a whole company's life](https://steamcommunity.com/profiles/76561197978536040/recommended/285110) through a coupé, a rude critic and a deluxe version built to answer him.

**They complain about:**
- **One best answer.** One player made 40 gearboxes, and [the same very cheap one won 90% of the time](https://steamcommunity.com/app/285110/discussions/0/1842367319521828763). The developer's own lesson says the best value is ["somewhere in the middle"](https://www.gearcity.info/tutorials/Scripts/Over_And_Under_Designing.txt).
- **Not knowing why.** "My car does not sell, but why?" [The same player](https://steamcommunity.com/id/Pyrlix/recommended/285110) never felt they had done something right, even when sales were good. The game has its table of reasons, so having one is not enough. It must come to you.
- **Choices that change nothing.** "[Doesn't really matter what you put where](https://steamcommunity.com/profiles/76561198116803967/recommended/285110)."
- **[Menus inside menus](https://steamcommunity.com/id/timmystood/recommended/285110)**, and [sliders with no values](https://discourse.automationgame.com/t/an-alternative-to-automation/5995).

**My reading:** a design feels like yours when you gave something up on purpose, somebody bought it for that reason, and you meet it again later.

## Five to take

| Idea | Why | What changes |
|---|---|---|
| **Three questions first, full depth later** | Craft lets only a master (85) author designs. Its casual player reaches 77 after five years. | Craft and yard: allow a *variant* of a stock module at 30, a blank sheet at 85 |
| **Tell the loser why, line by line** | It is the loudest complaint, and makers already works out the lines | Makers: send each bidder its own lines and the one that lost it |
| **Buyers who use the thing differently** | Makers' buyers differ in budget, credit, years and fittings. All run a part the same hours a year. | Makers: a *use card* on each tender |
| **A cheap variant that keeps its name and record** | Makes a family of designs worth having | Yard: test only what changed. Makers: record follows the ancestor |
| **Rivals copy, and licences pay** | Stops one good idea winning for ever | Makers: copy after seeing it sell. Yard: license modules too. Unlike GearCity, the owner may refuse |

## Three to refuse

- **Quality sliders.** The middle always wins. Offer a real part or a real habit, never "quality: 60%". In yard, `reliability_factor` must follow from the parts and never be something a player sets.
- **Fame that outweighs the thing.** No advertising or lobbying score. In makers, trust should come only from years in service. Its hidden discount of up to 8% for well-connected firms should go, or become a person you can name.
- **Ageing by the calendar.** Nothing is wasted **(Kash)**, and European parts last a century. A design should fade only when something better appears or its spares run out.

## Worked example: a steam thruster from a six-person yard

The family ship needs a 5 t set drawing 2 MW. Stock parts at yard's prices: a pump, four valves, seals, wiring, a board and 4 t of plate cost 164,400. Each heater core is 48,000, using two stock heat exchangers as a stand-in (G; no stock part is a steam heater).

| Question | Choices |
|---|---|
| **How hot?** | Cool, middle or hot: 3,100, 3,500 or 3,900 m/s. At fixed power, hotter saves water but **pushes less** (903, 800, 718 newtons) and burns out cores sooner (G) |
| **What if it quits?** | One core and call a tow, or two cores and limp home |
| **Who mends it?** | It opens with ordinary tools, or it is sealed and goes back to a yard |

**Boat families** run it about 1,900 hours a year, a lost day costs 7.7 shifts, and the cash box holds 90. **A Mars fleet** (G) runs four sets a ship for 100 hours a year each, so one failure only means hiring a tug.

| Scrip a year | Boat | Boat's worst day | Fleet |
|---|---:|---:|---:|
| Ours: cool, two cores, opens (378,654) | **228,108** | **15 shifts** | 63,604 |
| Ours: cool, one core, sealed (312,443) | 218,054 | 154 shifts | 50,676 |
| Kipevu: middle, one core, opens (233,512 G) | 233,761 | 116 shifts | **42,329** |
| Halloran-Reyes: hot, sealed, licensed (261,565 G) | 306,246 | 154 shifts | 57,082 |

- **The families buy ours, narrowly.** It costs 2% less a year than Kipevu's. But Kipevu can turn its set down to cool and undercut us by 19,000. What really sells ours is the second core: one bad day with Kipevu's costs more than the family has.
- **The fleet buys Kipevu's.** Even our best set for them costs 20% more a year. Our yard could build only 21 of the 72 they need before the season closes, and would first have to buy 4.5 million of parts.
- **Then Kipevu copies the second core too**, at 284,230. The copy saves a family 14,000 a year and ours stops selling. We earned 34,000 a set. An 8% royalty would earn 23,000 a set with no parts to buy. **When to license is the best decision in the story.**

**The choice that is not one.** With water at 16 a tonne, cool always wins for a boat. I drew the guesses about wear, use and breakdowns 4,000 times, each from half to double, and it won every time. Middle wins only above 149 a tonne, and hot above 362. **To break it:** ask about heat only when the buyer's water is dear or the tank is small, perhaps in the Hungaria rocks (G), where water is brought from Mars. On Ceres the engineer just says "cool, water's cheap here". The other two choices hold up: boat and fleet disagreed on at least one of them in 97% of draws.

## How it reads

> **What happens when it quits?**
> 1. *One core.* They drift and call a tow. 116 shifts. Meron says the family has 90.
> 2. *Two cores.* They limp home. 66,000 dearer.

> **Not sold.** The fleet took Kipevu's. Yours cost them 21,000 more a year, nearly all of it price. They never needed the second core.

These are fixed sentences with numbers filled in, so no model is needed. A narrator may dress them up but not change them.

**A beginner** picks from safe choices, sees honest but wide ranges ("a core lasts 3,000 to 9,000 hours"), and can still win by knowing the customer. **An expert** sees narrow ranges, changes the parts themselves, signs the release, starts from a blank sheet, and spots a buyer whose use nobody has served. Craft already gives a novice 0.25 clarity and a master 0.95, so use that for the ranges.

## The smallest change that would prove it is fun

1. **Yard:** make each module's price at least its parts and labour. Only 1 of 54 has parts that add up to its weight, and makers' test house would refuse the rest as listed.
2. **Yard:** one new action, *draft a variant*: a parent, three answers, a name.
3. **Makers:** a use card of four numbers (hours a year, cost of a lost day, cash in hand, price of water) and the "why" slip.

No factory, debt or rounds yet. Give eight people an evening with three buyers: a boat family, a Mars fleet and a Hungaria household.

- **It works if** no design is chosen by more than half of them, six can say in their own words why they won or lost, and four ask for another go.
- **It fails if** they all find the same answer or ask for a spreadsheet. Then fix the buyers before building anything else.
