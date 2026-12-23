# Round 2 — Cole (seed 12)

Played 23 December 2026 against `python3 -m methuselah` on this branch after fast-forwarding to local main. Save: `~/.cache/methuselah-playtests/cole-seed12.sqlite`. Text output, test clock, no `--storyteller`, no `--player`.

`python3 -m methuselah --save ~/.cache/methuselah-playtests/cole-seed12.sqlite new --seed 12 --content content/ --clock test`

88 commands. Tuesday 14 August 06:50 through Thursday 16 August 12:20. This dispatch has him ignore every hook and spend the time on work, food and saving. The round-1 protocol has him refuse work entirely. The dispatch won: he took the counter shift, refused the ship and the parcel, and did not ask why anyone went still. He did not read content or code during play.

Money at the end: 370 scrip, under the ledger name `kash`. He arrived with 212. He bought four bowls and one tea and was paid 38 scrip five times for the same shift.

## Scores

A stranger working out what to do: **3/10**. The same wall as Dee. `help`, `pay`, `confirm`, `job take` and `job work` are enough to eat and get paid. Asking for a day rate, a bunk balance, or a bot price does not yield a number. `contract show` says there is no contract for the job he is working.

People alive and consistent: **5/10**. Leocadia answered as herself. Chidi, Wanjiru, Emeka and Jorgen each have a voice, and they are in different rooms at different hours. Ask them to drop a subject, name a price, or look up his account, and they return the pitch or the introduction.

The world reacting: **4/10**. His cash changed by the amount he paid or earned. The 640 tab never appeared, which matches his never reading the slate. Saying no to the ship did not stop the offer. The shift was still active on Thursday. Nothing told him how many of the six prepaid nights were left, and the parcel job was still "due Tuesday 09:00" on Thursday.

## Where it snagged

The opening is the same text as seed 11, including "Asked for work" and the loader going still. He did not ask for work. He asked the price.

```
talk watchful --topic "noodles. how much"
```

```
"Noodles are 6 scrip, tea's 2 if you're polite. A bunk on Deck 3 is 18 a night, paid ahead. Keep an eye on what a week of sleep costs before you call 1,400 rich."
```

Delight at the prices. The 1,400 is already in the answer. He bought the bowl (`pay watchful 6 --for "one bowl"`, `confirm prop-0001`). Ledger: `kash 206`, totals 218. Same Kash name, same missing meal-in-hand.

He then refused the hook in words.

```
talk watchful --topic "not the ship. not the parcel. I'll take the counter shift, that's it"
```

```
"Wanjiru. I keep the kettle hot, lend what I can afford to lose, and remember who pays a bowl back."
"Three clocks open this morning. Four hours here for 38 and a meal, starting now. A parcel ... Or a general hand's berth ..."
"Tunde Bhatt. Good legs, thin wallet, runs parcels for me off shift."
"She's tied up at Berth 14, leaves Friday if she fills her last spot. Go look her over yourself before signing anything."
```

Blocked. A refusal is treated as another opening. She also told him to go look at the ship. `look` at 10:50 still did not name Tunde. Hearing "Tunde Bhatt" in her line did not label the boy in the room. At 19:06 he was "A wiry nineteen-year-old..." again.

He took only the counter job.

```
job take counter-shift
confirm prop-0002
job work
```

`confirm` at 06:50 did not spend the 240 minutes the proposal had just charged. `job work` did:

```
Worked counter-shift for 4h (+38 scrip). Time is now Tuesday 14 August, 10:50.
```

Ledger 244. No meal. `job list` still listed the shift as active, and still listed `clinic-parcel` due Tuesday 14 August 09:00, which had passed during the skipped hours. The 90-minute trace in the seal situation (the mate and the junior hand, "it held last time", about 08:20) falls inside that skip. He was the one who stayed at the counter, and the command that kept him there is the command that deletes the hour.

Asking again did not help.

```
talk Wanjiru --topic "drop the ship. where's the meal that came with the 38"
```

```
"She's tied up at Berth 14, leaves Friday if she fills her last spot. Go look her over yourself before signing anything."
```

```
talk Wanjiru --topic "is the shift finished or do I still have it tomorrow"
```

```
"Three clocks open this morning. Four hours here for 38 and a meal, starting now. ..."
```

The hiring hall is the place a person goes for day work. `look` there is a real room (damp coveralls, stale tea) and one man. `act` said no actions.

```
talk broad --topic "day work on the station. not a ship. what pays this week, and what does a certificate cost"
```

```
"Chidi Okonkwo. I post berths, check safety certs, and keep track of who owes dock fees before a ship slips its collar."
```

```
talk Chidi --topic "the board only shows ships. is there a day rate that is not a berth"
```

```
"Council sets berth leases, not me. If you're looking for work, read the scrolling board."
"Independent hands run 950 to 1,400 depending on risk and weeks out. Always check who signs the certificate before signing the berth."
```

No day rate, no certificate price, and the board he tells you to read is not an action. `job list` in that room is the same ship list. He went back and worked the shift again at 11:06. It paid another 38. Time became 15:06. Ledger 282.

`contract show` after two paid shifts:

```
No contracts on record.
```

Tea was 2, as quoted (`pay Wanjiru 2 --for tea`, `confirm prop-0003`). A second bowl was 6. Ledger 274, totals 302. His balance moves by the right amount. The printed debit total does not match that balance, and no other account is shown, so he cannot see the books. `look` at 15:06 and again at 19:06 had no 640 notice. Good: he had not read the slate. Wanjiru's activity at 15:06 already said "Evening counter service".

`wait 4h` reported `0 world events`. At the bunks, descriptions and activities disagreed in the other direction from Dee's morning: a woman "standing beside a manifold bench" with activity "Off shift on Deck 3". I then typed `talk Dov`, a name this session had not been given (it came from Dee's save). The engine accepted it and returned only his activity line. He did not say which pod was paid for. That command is not something Cole would have known to type.

`wait 12h` to Wednesday 07:18 reported `1 world events`. `history --limit 15` ends at Tuesday 19:18 (`dialogue_talked`, `person_moved`, `ledger_posted`) and does not include that event. One of the lines it does show is `ledger_posted` for `wanjiru-lindqvist`, so her side of a payment is visible as a raw tag and the overnight event is not.

Wednesday he ate (6), worked (38, now 11:30, ledger 306), and worked again (38, now 15:30, ledger 344 before dinner). The shift never closed. At 11:30 `look` put other people's rooms on the wrong bodies: Jorgen "sitting just outside the bunk curtains" while his activity was "Transit to Old Company Decks, Deck 3", and a woman "sitting on the plaza bench" while standing at the noodle counter.

That woman was the best conversation in either session.

```
talk composed --topic "you listening for work? I want day wages on the station. not a ship"
```

```
"Leocadia Nwosu. Eight months awake in a fresh body, forty-one years remembered. Under Ceres law that makes me a newcomer."
"I did freight factoring and books for twenty years. Nobody wants to hire a copy whose former name still sits in probate."
- [leocadia-same-legal-person] Believes false: Under Ceres law, a copy automatically keeps the original person's estate and debts.
```

Delight, then a leak. She is a person, and she is not offering him a wage. The bracket tells him her belief is false. `content/facts/leocadia-same-legal-person.json` has `"truth": false`. Tunde's false inspection, in Dee's session, was printed without that label. Same channel, opposite honesty.

```
talk weary --topic "what does a bot shift cost. I'm not buying, I want the number"
```

```
"Emeka Sorensen. Sign out bots, swap packs, keep the charging racks blinking on Deck 1."
```

No number. The content fact on him (nine payments left on a robot) did not come out of a direct price question.

Thursday 07:56, Jorgen's activity was "Minding Deck 3 corridor and bunk payments". Overnight `wait 16h` reported `0 world events`. Ledger unchanged at 338 before breakfast, so the prepaid nights were not charged, and nothing said how many remained. He worked a fifth shift at 08:08 (Thursday 12:08, ledger 370) and `job list` still showed the shift active and the parcel due Tuesday 09:00. Back on deck 3:

```
talk flannel --topic "you take the bunk payments. how many of my six nights are left, and what do I owe after that"
```

```
"Eighteen a night buys a curtain and a dry pad. Ravi's up nights adding receipts, Emeka's working twice as hard as any man ought to for one machine."
"Jorgen Maki. Retired off the haulers years ago. Now I keep Deck 3 quiet after lights-out and notice who comes home late."
```

`opening.json` has `"bunk_nights_paid": 6`. No command in this session displayed a remaining number.

## What the content had that he missed

Read after the session.

He missed the seal on purpose, and the game kept handing it back. The four ways in are the counter (the slate, and a mutter traced there at 90 minutes), the port filing, Dov at the bunks, and the yard quote. He did not read the slate, so the tab notice correctly stayed off his `look`. The mutter was scheduled while `job work` fast-forwarded him from 06:50 to 10:50. He never spoke to Dov in his own words. He did not go to the port office or the yard. That is the right miss for this persona. It is not a fair test of those ways in, except the mutter: the job the opening sells is what hides that trace.

He found the death-record situation by accident, because Leocadia's midday activity is "listening for work" and he was asking about work. He got the copy and the probate, not the ten-day closing, the 3,800 scrip, the registry note, or the heir. One way in worked. The "Believes false" line means he did not have to judge her. The registry, the clinic witness and the heir were not suggested. Fair as a first thread, not as a path.

He stood next to the claim sale and did not get it. Ravi is the receipt-counter at the bunks. Chidi's hall is a listed way in for the dock-concession rumour. Cole asked Chidi twice for day work. Chidi talked about berths, certs and dock fees, not an Earth company buying a dock. The exchange was on the first `look` and he never went. The prospectus trace is at the exchange, so that miss is fair. The hall rumour did not fire from the question the way-in describes ("talk with the liaison about the concession"). He had a weak chance there, and the answer he got was the ship wage band.

What he came for is in the files and not in the play. A bunk balance. A meal with the shift. A day wage that is not a berth. A bot price. `counter-shift` is `"repeatable": true`, so the five paycheques match the file, and they also make the parcel, the hall and the ships pointless for anyone whose goal is money. The job note promises a hot meal. He never got one.
