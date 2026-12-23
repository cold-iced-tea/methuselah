# Round 2 — Dee (seed 11)

Played 23 December 2026 against `python3 -m methuselah` on this branch after fast-forwarding to local main. Save: `~/.cache/methuselah-playtests/dee-seed11.sqlite`. Text output, test clock, no `--storyteller`, no `--player`.

`python3 -m methuselah --save ~/.cache/methuselah-playtests/dee-seed11.sqlite new --seed 11 --content content/ --clock test`

114 commands. Tuesday 14 August 06:50 through Thursday 16 August 07:18. She is the protocol's newcomer: she types `next`, asks what she is supposed to do, and takes a job if she thinks she is about to do it wrong. She did not read content or code during play.

Money at the end: 308 scrip, under the ledger name `kash`. She arrived with 212.

## Scores

A stranger working out what to do: **3/10**. `help` names real verbs, and `confirm` prints the next command, so a bowl and a shift are reachable if she copies them. A sentence is usually a job menu or a usage error. People have no names until she guesses a word from the description.

People alive and consistent: **3/10**. Wanjiru's price line, her admission about the 640 tab, and Captain Oyelaran's one sentence sound like people. The same job pitch answers different questions. Three different men wake up with the same sentence. Tunde's replies append an engine line for a fact the content marks false.

The world reacting: **4/10**. Walks take the posted minutes, wages land in the ledger, and people change rooms. The shift she finished stays active and pays again, including through a closed counter. The parcel's 09:00 deadline is still open on Thursday. The slate action reports success and does not say what she read.

## Where it snagged

Confused, first screen. The new game says she already asked for work.

```
Asked for work, she offers three clocks: a four-hour counter shift now for 38 plus a meal; a parcel due at the spinning-ward clinic in the Rings by 09:00 for 15; or an open hand's berth on a hauler leaving Friday, nine weeks for 1,400 on return.

At the last one, the loader goes still.

What do you do?
```

She had not typed anything. `content/opening.json` contains that paragraph as the start text.

Blocked. `next` is what she types when she thinks there is a button.

```
python3 -m methuselah --save <dee> next
```

```
methuselah: error: argument command: invalid choice: 'next' (choose from 'new', 'load', 'help', 'look', 'people', 'move', 'wait', 'advance', 'talk', 'tell', 'record', 'pay', 'contract', 'job', 'promise', 'heir', 'act', 'attempt', 'confirm', 'decline', 'brief', 'history', 'why', 'ledger', 'check', 'rebuild')
Error: Invalid command or arguments
```

The list includes `brief`. She also cannot get a top-level help: `python3 -m methuselah --help` and `python3 -m methuselah -h` both say unrecognized arguments. Creating a game with no save file fails and still exits 0:

```
python3 -m methuselah new --seed 11 --content content/ --clock test
```

```
Error: Missing --save <file>
```

Confused. `look` and `people` describe three bodies and give no names. The phrase in `opening.json` ("the woman behind the noodle counter") is not the phrase on screen.

```
talk woman --topic "hello, sorry, what is this place"
```

```
Refused: 'woman' could mean more than one person here: A quick-moving woman in her mid-twenties ...; A watchful woman in her forties ...
```

```
talk "the woman behind the counter" --topic hello
```

```
Refused: Unknown person: the woman behind the counter
```

`talk watchful --topic "hello, what's your name"` is what finally named Wanjiru. `talk loader` was "Unknown person: loader". `talk nineteen --topic hi` named Tunde and, on a greeting, added this line:

```
- [pm-door-inspected-clean] The Patient Margin's cargo-bay pressure door passed a current vacuum safety inspection.
```

`content/facts/pm-door-inspected-clean.json` has `"truth": false`. The same line was glued to `talk Tunde --topic "what are you eating"` and to `talk Tunde --topic "what did you mean about a door"`. His spoken answer on the door was better than the stamp: he mentioned Dov and said a slow talker does not mean every ship is falling apart. The bracket line then asserted the opposite of the situation.

Bored. Most questions to Wanjiru return the same offer block. These all did: "what am I supposed to do", "are there options I can click", "I'll just have what that guy is having", "what happens if I don't", "which way is out, I need to find my bed", "am I doing this right". Sample:

```
talk Wanjiru --topic "what happens if I don't"
```

```
Role: Noodle counter owner | Doing: Running the noodle counter and credit slate | At Wanjiru's Counter (open 05:30-23:30)
Open offers:
  - Parcel delivery to Spinning Ward Clinic (clinic-parcel): 15 scrip, 2h
  - Four-hour counter shift (counter-shift): 38 scrip, 4h
  ...
```

"do I have to take a job" and "what's a berth" both repeat the three clocks and never say she may refuse or what a berth is. "sorry, what is this place" did give directions, and the scrip question did give prices (noodles 6, tea 2, bunk 18). Those two replies are the ones that felt like her.

Delight, small. Paying works, once she copies the printed command.

```
pay Wanjiru 6 --for "a bowl, the same as his"
```

```
Proposal prop-0001: Pay 6 scrip to Wanjiru Lindqvist for: a bowl, the same as his
Run `confirm prop-0001` or `decline prop-0001`.
```

```
confirm prop-0001
```

```
Paid: 6
To: wanjiru-lindqvist
```

Ledger then: `kash 206 scrip`, balanced, totals 218. She is not told she ate. Nothing in the room changes. The account name is Kash, which nobody has said to her.

Blocked. The only listed action is silent.

```
act
```

```
- check-counter-slate: Check the credit slate behind Wanjiru's Counter [10m]
```

```
act check-counter-slate
confirm prop-0002
```

```
Confirmed prop-0002 at Tuesday 14 August, 07:00.
  Action id: check-counter-slate
  Succeeded: True
  Minutes: 10
```

No tab, no number. She left. The next time she looked at the counter, Tuesday 18:24, `look` had grown a notice that was not there at 06:50:

```
Notices:
  - The credit slate at Wanjiru's Counter shows an unpaid 640 scrip crew tab tied to Patient Margin.
```

That notice is the effect of `check-counter-slate` (`learn_fact` of the tab). Cole, who never ran it, looked at the same counter at 10:50, 15:06 and 19:06 and did not see it. The result is real and arrives in the wrong command.

Confused. `history` and `history --search slate` show `trace_added` and `action_executed` for `kash` and not the sentence on the slate. `wait 11h` said "2 world events" and `history --limit 8` did not list them.

Contradiction. At deck 3, 07:12, `look` describes a man mending a strap, a man with a book, and a man tapping receipts, and `people` says all three are sleeping. `act` says no actions. `talk lean`, `talk flannel` and `talk receipts` each print the same line: they stir from sleep and rub a hand over their face. Dov's content has the leak, the readings and the silence clause behind topics like "door" and "seal", and an action `talk-former-hand`. She asked which bed was hers. He never said. She had met the former hand and had no fair way to know the topic word the file is waiting for, and `act` did not offer the question while he was flagged asleep.

Delight. `move "Old Company Decks, Deck 3"` took 12 minutes and said so. Tuesday evening the same three men had new activities (quiet evening, reading, reviewing logs). Wednesday 14:52 Tunde was on the concourse doing "Afternoon loading shift". The concourse text (mag-boot strips, packets settling) is the best room in the session. Thursday morning they were back in the pods. The clock is doing work.

Blocked, then a bad success. She took the shift because the pitch would not say she could refuse.

```
job take counter-shift
```

```
Proposal prop-0004: Take job 'Four-hour counter shift' (38 scrip, 4h)
Cost: 240m
Note: Taking 'Four-hour counter shift' commits 4 hours of work (pay: 38 scrip).
```

`confirm prop-0004` did not move the clock and did not pay. `job work` before confirm correctly refused ("not active"). `job work` after confirm:

```
Worked counter-shift for 4h (+38 scrip). Time is now Tuesday 14 August, 22:24.
```

`job list` still showed `counter-shift` under Active jobs. A second `job work counter-shift` paid another 38 and ended Wednesday 02:24. The counter closes at 23:30. At 22:24, before that second shift, `look` showed nobody there. A third `job work` on Wednesday 10:48 paid another 38 (ledger 308 after breakfast). The job file says `"repeatable": true` and `"notes": "Four-hour counter shift starting now, 38 scrip plus a hot meal."` The meal was never given. Asking for it on Wednesday 14:48 returned "Three clocks open this morning... starting now" and the parcel "due by 09:00", a day late.

The parcel line was still in `job list` on Thursday 16 August 07:18. `wait 16h` from Wednesday 15:18 to Thursday 07:18 reported `0 world events`.

Contradiction. Jorgen was at the counter at 10:48 ("Morning noodles and dock gossip"). After the four-hour shift, `talk Jorgen --topic "morning. I'm new and I think I messed up the job. did I?"` returned `Refused: Jorgen Maki is not here`. That refusal is fair. Wanjiru, who was still there, did not answer the question.

At berth 14 on Wednesday 14:58 the ship was in the room (`Ships: Patient Margin [berthed]`) and three people were unnamed again. `talk coveralls` gave Ines's job pitch instead of what a berth is. `talk patched` gave Oyelaran a real sentence ("Been flying independent haulers out of Ceres since before the Inner Rings got their second lift."). `talk thin --topic hi` gave Teo a role line and the same 1,400 offer block. `Known places`, including the port office and the clinic, was on `look` in the first morning and was gone from later looks, including Tuesday 18:12 at the bunks.

## What the content had that she missed

Read after the session.

The leaking-seal situation has four ways in: the counter, the port filing, Dov at the bunks, and the repair yard. She touched the first and stood next to the third.

- The slate way is `check-counter-slate`. She ran it. The confirm text omitted the 640 tab. She saw the notice hours later and did ask. Wanjiru then said the money is paid only if the ship sails. That part was fair once the notice existed. It was not fair at the moment of the action.
- The overheard line is a trace at 90 minutes (`it held last time`, about 08:20). She had already walked to the bunks at 07:12. She was not given that line. Cole was "at" the counter across 08:20 only because `job work` skipped the hours. Neither of them heard it. Skipping the shift is how you miss the trace the opening's own job pushes you into.
- Dov at deck 3 is the former hand. She talked to him three times about the bed. His answers for the leak require the words door, seal, readings, or the action `talk-former-hand`, which `act` did not list while he was marked asleep. She did not have a fair chance.
- The port filing and the repair-yard quote were on the map. From berth 14 the repair yard is a 5 minute exit. Nothing she heard, except Tunde's "port office file says she's inspected clean", pointed at either room. She did not go. That is a miss, and the pointer she did get was the false inspection line.

She also never reached the claim sale (Ravi's receipts, the exchange, the hall rumour) or the altered death record (Leocadia at midday, the registry, the clinic). `talk receipts --topic hello` woke Ravi and gave his job title. Leocadia sits the counter at midday; Dee's Wednesday shift ran 10:48 to 14:48 in one command, so that hour was not playable. The other two situations were not a fair find for this persona. The seal's public traces were partly on her path and still did not arrive as playable information.

`opening.json` fixes the start. Seed 11 and seed 12 printed the same opening. Passing no `--player` stores the account as Kash.
