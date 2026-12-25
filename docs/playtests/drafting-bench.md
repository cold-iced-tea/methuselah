# The drafting bench: two beginners and a proof

Start it with `python3 tools/drafting_bench`. Part prices are provisional (`tools/drafting_bench/parts.py`, from yard at 633e3ec).

Doubts first:

- **Nobody new has played the changed game.** Both beginners played the first version. The changes below come from what they said and are checked by script and by reading transcripts, not by a third player.
- **Both beginners were AI agents, not people.** They took three to five minutes, so the 20 to 40 minutes is still a guess until Kash plays.
- **The first beginner calls one or two cores, and opens or sealed, "a lookup" once learned.** The answer differs from caller to caller, but the way to find it does not. I have not fixed that. It is what I would watch when Kash plays.
- **By single buyer, some designs do sell to more than half**: cool, two cores, sealed sells to 76% of boats. The claim holds over all buyers, not inside each one.

## What I changed after they played

| What they said | What changed |
|---|---|
| The table and the customer disagreed; a bad day looked like a yearly cost | The bad day has left the table. It has its own line, with what they can stand and a plain warning. The table has a total, and each price shows what it costs the customer a year |
| "Where did 70,600 come from?" | The customer splits it: the ship, and the mending |
| Three of six callers could not be won | Customers can pay more. One in 25 cannot be won by any design now; it was about one in five. The first caller always can |
| Two questions were not enough to use either answer | Three on a first visit, two on the second |
| "I never picked cool" | Nandi says when they run it cool and why |
| 6,000 vanished; "no one ever said that to me" | Both are said at the start |
| "Not one change away, that one. Two." | Piet names the design they wanted |
| "Let me haggle or choose my own price" | Type any price |
| "Send them to Kipevu; it would suit them better", when it would not | It now says you have nothing for them. If Kipevu's would not do either, they tell you |
| "32,900 a year and yours to 32,900" | A close win gives the difference and what decided it |
| The licence brought in more than any customer | Cut from 45,000 or 12,000 a caller to 20,000 or 6,000 |
| The story said they mend it, then nobody does | The story no longer says |
| Nobody said the yard makes coolers | Said at the start |

## The proof

`python3 tools/drafting_bench/prove.py`, 200 seeds, about ten seconds, on the changed game:

```
1. Share of buyers each design sells to at cost and 5%, 200 seeds, 5 kinds of year

                            boat   fleet    rock  clinic   claim     all
cool    1 core  opens        39%     37%      1%     14%      0%     18%
cool    1 core  sealed       39%     47%      4%     45%     10%     29%
cool    2 cores opens        56%     22%     27%     47%     51%     40%
cool    2 cores sealed       76%     28%      2%     71%     51%     45%
middle  1 core  opens         7%     19%     60%      1%     27%     23%
middle  1 core  sealed       31%     54%     22%     45%     39%     38%
middle  2 cores opens        33%     17%     27%     51%     54%     36%
middle  2 cores sealed       33%     21%      8%     55%     54%     34%
hot     1 core  opens         0%     11%     66%      0%     22%     20%
hot     1 core  sealed        0%     22%     22%      6%     29%     16%
hot     2 cores opens        32%     17%     53%     52%     55%     42%
hot     2 cores sealed       32%     12%     33%     52%     56%     37%
nothing we draw               7%      4%      4%      3%      2%      4%

Best single design: 45% (42% on the older part prices). No design wins more than half.

2. The answer in the most profitable design, where anything sells

heat, when asked  boat    cool 47%  middle 53%
                  fleet   cool 24%  hot 21%  middle 56%
                  rock    cool 25%  hot 56%  middle 19%
                  clinic  cool 29%  hot 21%  middle 50%
                  claim   cool 42%  hot 27%  middle 31%
                  all     cool 33%  hot 35%  middle 32%

cores             boat    1 42%  2 58%
                  fleet   1 77%  2 23%
                  rock    1 65%  2 35%
                  clinic  1 46%  2 54%
                  claim   1 43%  2 57%
                  all     1 55%  2 45%

opens or sealed   boat    opens 68%  sealed 32%
                  fleet   opens 43%  sealed 57%
                  rock    opens 81%  sealed 19%
                  clinic  opens 54%  sealed 46%
                  claim   opens 82%  sealed 18%
                  all     opens 66%  sealed 34%

3. Whole games, ten callers each

                                     sold  cash at end     +-  shut early   sold to:   boat  fleet   rock clinic  claim
sums, asks nothing                    4.6      160,383  6,653          2%               63%    37%    30%    46%    56%
slip only, asks nothing               0.6      -23,845    962         22%                8%    10%     5%     2%     5%
sums, asks run stop hands             7.2      233,841  5,907          0%               69%    52%    62%    90%    86%
sums, asks run stop box               7.8      255,994  5,909          0%               89%    54%    82%    84%    79%
sums, asks run hands box              6.5      229,005  6,254          0%               93%    72%    54%    50%    56%
sums, asks stop hands box             8.6      275,967  5,783          0%               94%    82%    80%    91%    84%
slip only, asks run stop hands        4.6      138,545  6,929          3%               62%    51%    35%    52%    32%
slip only, asks run stop box          6.6      160,775  5,228          0%               74%    47%    79%    60%    72%
slip only, asks run hands box         6.6      191,041  6,144          0%               79%    62%    62%    70%    56%
slip only, asks stop hands box        7.7      223,094  5,841          0%               98%    66%    58%    90%    74%
slip only, asks to suit               8.0      232,314  6,302          0%               97%    68%    78%    89%    66%

sums: 4 of 4 sets of questions end richer than no questions (160,383); the best ends at 275,967.
slip only: 5 of 5 sets of questions end richer than no questions (-23,845); the best ends at 232,314.
Good questions and the slip (232,314) against every sum and no questions (160,383).
All three hold.
```

- **No design wins more than half.** The best sells to 45%, or 42% on the part prices the GearCity study used.
- **No answer is always right.** The most lopsided is one buyer, the prospector, where a design that opens is best 82% of the time.
- **Asking pays.** Somebody who knows every formula and every rival's price but asks nothing ends on 160,383. Somebody who knows only what the slip says, and asks what suits the caller, ends on 232,314. That player's questions were chosen on seeds 0 to 199 and played on 1,000 to 1,199.
- **Asking anything beats asking nothing** for both kinds of player, but the wrong questions still lose to good sums: 138,545 against 160,383.

## What they said, word for word

They had not read any of our documents or code. One was asked to work things out in their head, the other to go by feel. Only the size of the headings is changed.

### The first beginner (seed 21)

I played seed 21 to the end: 6 of 10 callers bought, 1 was sent to Kipevu, and I finished on 115,700 from 40,000. Two things about how I played:
- **Diary:** I wrote entries 1–4 at the time. For 5–10 I made only short remarks as I went, and I've filled those out here.
- **Pace:** From about caller 7, I often sent the second question or the next design choice without properly reading the last reply. I already knew what I would pick, which is a finding in itself.

#### 1. Diary
Cash is what the next caller's header showed.

1. **Halima (thruster), not sold, 17,500.** I did the arithmetic, and mine was the cheapest per year even at +30%. I still lost over the one question I had skipped. It felt like a trap, though "Not counted, because nobody asked" did warn me. Cash fell 22,500, but I had only seen 16,500 of drawing.
2. **Tomasz (two thrusters), sold at +5%, 24,300.** They were handy with a wrench and a stop was cheap, so both choices were easy. I won by only 500 a year, mostly on core wear, which I had never asked about.
3. **Lupe (thruster), sent to Kipevu, 18,300.** Water was very dear and they ran it 28 hours a year, so I chose hot and felt clever. Two cores was plainly right, but the plate price made it 281,600 against their 215,700. Even one core started at 228,700. It seemed a wasted turn.
4. **Suong (cooler), not sold, 12,300.** "Costs me 110,500, all at once", the same loss as Halima's. I had talked myself out of asking because I assumed two cores was unaffordable. Afterwards I thought a hot panel with two cores might just have fitted. I was annoyed with myself.
5. **Emre (cooler), sold at +5%, 12,000.** I expected a clinic's stop to be a disaster, but it cost 2,800. That was a good surprise, and asking saved me from overbuilding.
6. **Halima again, sold at +15%, 40,300 (including the first 12,000 licence payment).** I remembered the 23,800 from last time and drew two cores, sealed. This was my best moment. Then Colm offered to license my thruster, and I took 12,000 per caller because four times that beats 45,000.
7. **Tomasz again, sold two at +5%, 60,900.** It was pleasant to hear the old one was praised. Kipevu's copy of my own design would have beaten me at +15%, so I had to go low.
8. **Lupe again, sold at +15%, 87,900.** I guessed that grow lamps run long hours. On the sums I was dearer, but Lupe said "you have been straight with me. Yours." I hadn't known that sending someone away could pay off.
9. **Suong again, sold at +15%, 121,700.** I remembered the 29,700, so two cores and sealed. It was satisfying but almost automatic.
10. **Emre again, not sold, 115,700.** Stops now cost 58,600. Two cores was right, but the lowest price I could offer was 206,600 and Emre had 200,400. I gambled on one core at +30% and lost, because Emre had only 41,200 saved.

#### 2. Could I say why I won or lost?
- **1, 4 and 10:** Yes. One stop cost more than they had saved. The customer says so very clearly.
- **2:** Partly. It was so close that I couldn't have predicted it.
- **3:** Yes. Plate made everything too dear.
- **5:** Yes. It was sealed and cheap for people who can't mend it.
- **6 and 9:** Yes, completely. Two cores kept a stop within their savings.
- **7:** Yes. I undercut the copy.
- **8:** Yes, but only because Lupe told me. On the numbers I lost.

#### 3. What confused me
- **"Not one change away, that one. Two."** I never learned which two. It sounds like a hint but gave me nothing to use.
- **"Your thruster: cool, one core, sealed."** Nobody had asked me about heat for Halima. The intro said mine was "middling heat". I seem to have paid 11,000 for a choice I never made, on top of the 5,500 I was shown.
- **"How hot do I run it?"** This question appears for some callers and not others, with no explanation.
- **"How hot do I run the panel?"** Until then I thought I made thrusters. Nobody said I was now designing a cooler, or that I could.
- **Cash:** it drops 6,000 per caller and nothing on screen says so. "Repairs pay the wages" suggested otherwise.
- **The yearly totals:** the customer's never matched mine. For Tomasz's second order my table came to about 34,000 at the price I offered, and Tomasz said 29,000. There is also no total row, so I was adding six numbers per column in my head.
- **"yours +15%":** the table only shows this price, so I had to rescale it for the other two offers.
- **"Most of that is new cores: 1,800 against 2,400."** Most of what? It means the difference, but it reads as the total.
- **"breakdowns" and "the day it stops":** these are separate rows, and I can't tell you how they differ.
- **"It comes back to us":** this sounded like a cost to me, but I never saw one.
- **"Send them to Kipevu; it would suit them better":** this is offered even when it isn't true. Lupe had already been and couldn't use theirs.
- **"The old thruster has been apart on the galley table twice":** then "Nobody here" mends it. The story misled me.

#### 4. What I enjoyed, and where I was bored
**Enjoyed**
- Customers coming back with a history, and "(You remember: …)".
- Lupe's loyalty, and the clinic's surprising answer.
- Working out hot for Lupe's dry rock.
- Real hours coming back, such as 76,000 against the 47,700 we had quoted.
- The writing. "A leak here is treated like arson" is great.

**Bored**
- Re-answering the core and open/sealed questions every time, especially to redraw.
- The last three or four callers, where I knew the design before the questions finished.
- Callers 3 and 10, where I could find nothing to sell. Piet confirmed that for 10.

The licence also unbalanced things. One click brought in 48,000 of my 75,700 gain, more than any customer did.

#### 5. Did asking matter?
Yes, a lot.
- **What a stop costs:** the best question for everyone. The answer can't be guessed, as the clinic showed.
- **How big a bill they can stand:** decisive, but only if a stop is dear. I never asked it once, and it cost me three sales. For Halima and Suong I got the answer free by losing.
- **Who mends it:** settles open or sealed at once. It is worth asking everyone new.
- **How they run it:** mattered for Lupe's water and Suong's hauling. For Tomasz it changed nothing.

With two questions and three that matter, I was choosing which way to be blind. That is a good tension.

#### 6. Was there one right answer?
For the design, nearly always. Compare the stop bill with their savings to pick one or two cores, then ask who mends it to pick open or sealed. Once I saw that, it was a lookup. Heat was the only design choice I had to weigh up, and I only got to make it for four callers. Price was the real decision, and most of the later suspense came from there.

#### 7. Would I play again?
Once more, yes, to use what I learned and to ask the savings question. I doubt I'd play a third time unless the design choices got less automatic.

**The one thing I'd change:** let me haggle or choose my own price. Losing the clinic over 6,200, when my cost was under their budget and I had 121,700 in the bank, was the most frustrating moment. I would have sold at cost to keep that cold room running, and the game wouldn't let me.

### The second beginner (seed 34)

I lost. I played seed 34 once: six callers, no sales, and the bench shut at -29,000, so I never saw callers 7 to 10. I read no repository files and changed none. I used no shell calculations, though I did a few rough sums in my head from caller 3 on.

#### 1. Diary
Written at the time and not tidied, except that one "she" for Halima is now "they".

1. **Halima, not sold, 17,500 (from 40,000).** I gave a family two cores so they'd get home, and they took the sealed lease over 200 a year. I thought safe + under her limit was a sure thing. Stung: Piet, who sold me on two cores, then tells me one would have sold. Also the looking-after cost that beat me wasn't on the table, only 'not counted'. My cash went down 22,500 and the drawing was said to be 16,500; don't know where the other 6,000 went. It also says my thruster is 'cool' and I never picked cool.
2. **Emre, not sold, 6,000.** Everything pointed to two cores and sealed for a clinic, but the cheapest price was over the most Emre said they could pay, so I did one core. Then Emre refused because they couldn't stand the bill, which was the question I hadn't asked. Piet said nothing would have sold, so I paid 11,500 to find out I should have waved them off. The game didn't give me a plain 'say no' button, only 'send them to Kipevu; it would suit them better', and it wouldn't have. I'm frightened now, 6,000 left.
3. **Suong, not sold, 0.** I used up 'one more question' on the bill because Emre's bill sank me, and then the thing that sank me was what a stop costs, which I hadn't asked. So I need both halves to use either. 'Nothing we can draw today would have sold there', second time running. I had assumed that a line saying 'They can stand a bill of 44,800' meant I was fine. I lost 6,000 although nothing was drawn, no explanation. I have no money at all and I've sold nothing.
4. **Tomasz, not sold, -6,000.** '32,900 a year and yours to 32,900' and they chose the other one! I laughed and then I was cross. I listened: 'Somebody here is good with a wrench', so I gave them one that opens, and Piet says sealed would have sold. That feels like being punished for listening. And my cash can go below nothing with no comment from anybody.
5. **Lupe, not sold, -23,000.** This was my best thinking so far, the hot one to save the precious water, and my column was clearly the best. Then 'I have 17,400' and 'nothing we can draw today would have sold there' for the THIRD time. Lupe told me the stop was 41,400 and then refused me over 70,600. Where did 70,600 come from? I am starting to think the customer's bill is the only question and everything else is decoration.
6. **Halima again, not sold, -29,000, closed down.** The table said a year of mine cost about 38,000 and the lease about 65,000. Then Halima says the lease is 36,200 and mine is 38,700. So the 35,300 on the table just wasn't there? I did exactly as asked, 'one I can forget', and I'd have bet the yard on it. Then Ines says 'I said 25,000', and no one ever said that to me. 6 callers, no sales, and I never saw the other four.

#### 2. Could I say in my own words why I lost?
1. **Halima:** Partly. Mine needed more looking after. But the table had me well ahead, so I don't really see how it came out 200 behind.
2. **Emre:** Yes. One breakdown would ruin the clinic, and the version that prevents it was over their limit.
3. **Suong:** Yes, but only afterwards. One breakdown costs more than is in the box.
4. **Tomasz:** Only from Piet's hint that sealed would have sold. The two totals I was shown were the same number.
5. **Lupe:** Half. They couldn't stand the bill, but I can't explain 70,600.
6. **Halima again:** No. The answer went against the table I had just been shown.

#### 3. What confused me
- **"the day it stops … 3,600 … 35,300 … 35,300"**, under the heading **"a year"**. I read that as a yearly cost and added it up. Halima plainly didn't: "It comes to 36,200 a year and yours to 38,700." This is the worst problem, because it pushed me to two cores and then punished me for it.
- **"The day yours stops it costs me 70,600"**, when I'd been told "We hire a ship: 41,400". The gap is 29,200, the same as "paying the maker" on my table. Maybe that's it, but nobody says so.
- **"It comes to 32,900 a year and yours to 32,900."** There's no reason given for picking the other one.
- **"Your thruster: cool"**. The introduction said "middling heat", and nobody had asked me about heat. Some callers bring up the heat question and some don't, and I never learned why.
- **6,000 vanishing with every caller.** It is never mentioned. I'd guess it's the cost of keeping the bench going.
- **"We are 29,000 under and I said 25,000."** Nobody told me that limit during play.
- **"I can go to 188,700."** I took that as a hard limit. I still don't know if it is, because the game let me offer above it without a word.
- **"Send them to Kipevu; it would suit them better."** For Emre it wouldn't have, and there was no plain "sorry, I can't help you".
- **"A core lasts 81,500 to 179,400 hours. We quote the low one."** I didn't know what to do with that.
- **"(Part prices are provisional: yard at 633e3ec.)"** That means nothing to me.

#### 4. What I enjoyed, and where I was bored
**Enjoyed:** The people. The peppers, "There is a box, and in the box there is 44,800", "A leak here is treated like arson", and "The bench goes back to being a table". Halima coming back four years later with a report on a rival's thruster was the best moment. I also liked working out that Lupe needed the hot one.

**Bored:** The table. It's the same block of numbers every time, and I gave up trusting it. By the third "Nothing we can draw today would have sold there. That happens." I was more fed up than bored. Three out of six callers couldn't be won, and I paid each time to find out.

#### 5. Did asking matter?
Yes, but mostly by hurting me over what I hadn't asked.
- **Stop cost and biggest bill** only work as a pair. One without the other told me nothing useful, and together they use up both questions. They were most needed with Emre, Suong and Lupe.
- **"How do you run it?"** was worth it with Lupe, because of the water price. With Suong it told me about the hauling, but it didn't matter in the end.
- **"Who mends it?"** misled me with Tomasz. The answer sounded like "give us one that opens", and that was wrong. I should have asked Halima this the first time, because looking after it is what lost me the sale.

The opening speeches hint at some answers, but following the hints didn't pay.

#### 6. Did I feel there was one right answer?
Yes, or none at all. Piet says "The same thing with one core would have sold" straight afterwards, as if marking my homework. Three times there was no right answer. It never felt like choosing between two good ideas.

The safe-sounding choice also lost whenever I offered it. Two cores is pitched as "one can die and they still get home", and both times I offered that, Piet told me one would have sold.

#### 7. Would I play again?
Maybe once, for the people. Not if I felt this helpless again.

**The one thing I'd change:** make the table say what the customer will say. Add a total for each column, worked out the way they work it out. Show the bad day separately as "one stop would cost them X, they have Y", with a warning when it's too much. Then if I lost, I'd know it was my own choice.

After that, I'd want one early caller that a beginner can win by listening. I never found out what a sale feels like.
