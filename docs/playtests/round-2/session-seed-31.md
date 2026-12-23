# Round 2, session 1 — curious player, seed 31

Persona: a newcomer who talks to everyone and follows every trail through the first three days.

- Save: `/home/ozymandias/playtest-saves/round-2/seed31.db` (outside `/tmp`)
- Start: `python3 -m methuselah --save … new --seed 31 --content content/ --clock test`
- Text output. No `--storyteller`. Commands only in the shapes `help` printed, plus `--help` on a subcommand when a refusal was opaque.
- Span: Tuesday 14 August 2260, 06:50 → Thursday 16 August, 08:25. About 170 player commands. End: Repair Yard, 297 scrip, Patient Margin grounded, counter shift quit, one promise marked kept.
- The player name `kash` appears in `ledger` and `brief`. Nothing in the opening said that was my name.

## Scores

**Can a stranger work out what to do? 5/10.** The opening states the place, the money, the bunk, and three jobs in plain speech. `help` is enough to look, walk, talk, pay, and take a job. I delivered a parcel, pulled a filing, and grounded a ship without reading a manual. The same hour also dumps an argparse usage on `hello`, refuses the loader until I copy an adjective out of `look`, finishes a filing with `Succeeded: True` and no sentence, and prints fact ids and `Believes false` in the middle of conversation.

**Do the people feel alive and consistent? 4/10.** Leocadia, Dov, Petra, Tomas, and Ibrahim each had a line I would remember. Most other turns are the same two or three sentences again, or a status card (`Role: … | Doing: …`). After the port grounded the ship, the captain and Wanjiru kept the Tuesday-morning script. Tunde can hold "the inspection was clean" and "the inspection masked a leak" and still say he is putting his name down.

**Does the world react to what you did? 6/10.** Paying for noodles, delivering the parcel, filing the claim, correcting the registry, and reporting the seal all changed money, notices, or the ship's status. `job take` then refused the grounded ship. What did not react was almost every mouth: `tell` adds a fact line and leaves the speech alone, `talk` does not move the clock, and a worked shift stays active so it can be paid again.

Quit signals from the protocol: I repeated lines because the situation did not change (Tunde, Wanjiru, the captain, Ravi, Dov on the recording). I did not type `next`. Sunniva's treatment "costs more than most people earn in a lifetime" is a price with no number; I asked once more and got the same sentence.

## What I did

Tuesday morning I talked at the counter, walked to Berth 14, woke the sleeping captain, and was told to come back at two to look at the hull. I took the clinic parcel, stopped at the port office, read the filing and a telemetry log, met Leocadia and Naomi on the plaza, delivered the parcel to Sunniva (212 → 227), and at the registry learned an old death date had been moved. I helped Mirembe file a correction. Kofi, on the terrace, did not acknowledge it. Ishaan at the air plant collects rain and did not play one.

Late morning at the claims exchange I learned Ravi owes 1,200 on Kestrel-4 and that the rock drifts out of Ceres's defence in twelve years. Filing that with Naomi posted an amended notice and left the old vague prospectus up beside it. I told Tunde the inspection was not a vacuum test. His fact list grew. His plan did not.

At the north berths I met six people and five ships. Petra has a 1,900 scrip seal quote the captain deferred. Chidi at the hiring hall said to check who signs a certificate and would not say who signed this one. At 14:00 the captain was interviewing and Teo said Dov's gauge readings were real. The leak numbers arrived as a fact line, not as a gauge I could see. Dov, on Deck 3, repeated the numbers and offered the recording. There was no way to take it.

I promised Ravi I would ask Sanaa for a 600 scrip charter, found her gone in the afternoon, bought a bowl (227 → 221), and worked the counter shift (221 → 259, clock to 19:14). The shift was one sentence long. Overnight on Deck 3, Dov, Jorgen, Petra, Ravi, and Tunde were all in the bunks. None of them picked up the news I was carrying.

Wednesday I caught Sanaa. She repeated that someone else must put the charter in writing. A contract for 600 failed because I only had 259. I marked the promise kept; Ravi was not told. I reported the leak. The port posted a hold and the ship became `grounded`. The captain still talked about leaving after this run. `job list` still offered his berth. `job take` refused it. I worked the counter shift a second time (259 → 297) and quit it. It went straight back on the open list.

Thursday 08:00 the ship was still grounded. No new action at the berth or the yard. Petra's board still said the quote was pushed off until after the voyage, and also that the bay slot closes before departure. Zero world events overnight.

## Moments

Delighted. Handing over the parcel in ordinary speech actually paid me.

```
talk "quiet young woman" --topic "I have a parcel from the noodle counter for the clinic. who do I give it to, and what's in it?"
Sunniva Achebe …
  "If you're bringing a supply parcel down from Wanjiru's counter, leave it right at intake. Keep it upright—there's glass in those sleeves."
  Delivered Parcel delivery to Spinning Ward Clinic to Sunniva Achebe (+15 scrip).
```

Delighted, then annoyed. Waking the captain is a real scene. Asking him what I came to ask is not.

```
talk "grey-haired man" --topic "sorry to wake you. are you the captain?"
Captain Oyelaran (awake, just woken):
  Captain Oyelaran stirs from sleep, blinking groggily …
  "Oyelaran. Been flying independent haulers out of Ceres since before the Inner Rings got their second lift."
```

Confused. The opening calls him a young dock loader. `look` calls him a wiry nineteen-year-old. Only the second works.

```
talk "young dock loader" --topic "you went still when she mentioned the hauler. what's that about?"
Refused: Unknown person: young dock loader
```

Confused and blocked. A stranger's first word is an argparse dump, including commands `help` never mentioned (`brief`, `record`, `rebuild`, `advance`).

```
hello
usage: methuselah {new,load,help,look,…,brief,history,why,ledger,check,rebuild} ...
methuselah: error: argument command: invalid choice: 'hello' …
Error: Invalid command or arguments
```

Blocked. Ines says come at two and look at the hull. At 14:00 `act` says there is nothing to do. `act "look at the cargo door"` is `Unknown action`.

Contradicted. Ines's speech says the door was inspected. The fact line tells me that belief is false.

```
talk Ines --topic "Teo said to ask you about the bay. How is the cargo door, and did the inspection really pass?"
  "He didn't like a door. It was inspected. Berth 14 at two if you want to look at the hull yourself."
  - [pm-door-inspected-clean] Believes false: The Patient Margin's cargo-bay pressure door passed a current vacuum safety inspection.
```

`why pm-door-inspected-clean` stores that tag as the fact text from Ines. Tunde's copy of the same fact does not say `Believes false`. Ibrahim says, out loud, that on Ceres a copy does not inherit, and the same reply attaches `[leocadia-same-legal-person] Believes false: Under Ceres law, a copy automatically keeps the original person's estate`.

Bored. Asking the parcel's contents returns the three-jobs pitch. Asking Tunde whether he is still signing, after I told him the inspection was pressurized, returns "Nothing much to tell yet" plus both facts.

Blocked. The filing I spent 20 minutes pulling is not in the confirmation.

```
confirm prop-0002
Confirmed prop-0002 at Tuesday 14 August, 07:35.
  Action id: check-public-filing
  Succeeded: True
  Minutes: 20
```

The sentence is on the next `look`, under Notices. The same pattern hits the telemetry log, the registry note, the correction, the claim disclosure, and the grounding.

Confused. Meera, asked what the filing means, answers with a dossier card. The same card comes back from Naomi after I file the disclosure, from Jorgen when I ask which pod is mine, and from Tomas after he has just grounded the ship.

```
talk "neat woman" --topic "I just pulled the Patient Margin filing. …"
Meera Bhatt …
  Role: Cargo manifest clerk | Doing: Indexing ship manifests, inspection filings, and telemetry gaps | At Port Office (open 07:00-19:00)
```

Contradicted. At 08:24 Leocadia is on the plaza bench and her activity is `Sleeping in rented room (8 months awake, 41 remembered)`. Talking to her uses the same just-woken paragraph as the captain. By 09:39 her activity is `Sitting by the plaza benches`, which matches.

Delighted. Her next answer is specific: 3,800 scrip and the flat go to her daughter, ten days left, Naomi has not signed. Naomi, standing in the same plaza, will not discuss family "across an escrow counter."

Blocked, and a leak. The registry action is titled with the plot (`unsigned timestamp inquiry`). Confirming it does not make Mirembe confess. It does put her crime in my facts, twice, from `private source`.

```
why mirembe-altered-date
  - Tuesday 14 August, 09:05 via private source: Mirembe Castellanos altered one death date in thirty years, moving an estate cutoff by forty-eight hours to keep a family from losing its flat under Ceres law.
```

I asked her if she did it. She repeated the unsigned-note line. Kofi, told the same thing, called her registry spotless. The correction notice exists. Neither of them mentions it. The ethics-audit action disappeared when I helped her file.

Delighted, then stuck. Teo and Dov both state the leak in speech (0.2 kPa an hour, rising to 1.1). Dov says "Take a look if you want." `act` on Deck 3 at 14:20 lists nothing. Asking again reprints the offer. I never received a recording.

```
talk Dov --topic "give me the copy of the readings"
  "I kept a copy of the gauge readings from the last run. Take a look if you want, just keep my name off any paper."
```

Contradicted. A notice at 14:20 says `Ravi Deshmukh counts receipts at Old Company Decks, Deck 3`. The people in the room are Dov and Jorgen.

Blocked. Putting Sanaa's charter in writing is not something I can do for Ravi.

```
promise add --to Ravi --text "…" --due Friday
Refused: Invalid duration syntax: 'Friday'

contract offer --with Sanaa --title "Kestrel-4 rig restart" --amount 600 --payee Sanaa --due 14d --terms "Sanaa restarts the Kestrel-4 rig; Ravi Deshmukh owes the 600"
Refused: Insufficient funds: have 259, need 600
```

`promise keep` then marks my promise kept without Ravi present. It is a notebook, not a social act.

Bored. The four-hour shift is one line, and it did not end.

```
job work counter-shift
Worked counter-shift for 4h (+38 scrip). Time is now Tuesday 14 August, 19:14.
```

Wednesday, still at the counter, the same command pays another 38. `job list` still shows it under Active jobs. `job quit counter-shift` clears it and immediately offers it again as an open job.

Delighted, then contradicted. Reporting the seal does change the ship.

```
job take patient-margin-general-hand
Refused: Patient Margin is not berthed and cannot take new hands (status: grounded)
```

`look` at Berth 14 shows `Patient Margin [grounded]`. `job list` still lists `patient-margin-general-hand` as open. The captain, told he is grounded, answers with the deferred 1,900 quote and his introduction. Thursday morning he is still on that line. Wanjiru at 13:25 Wednesday, asked what the grounding does to the 640, says the ship leaves Friday if she fills the last spot.

`brief` (not in `help`; I only knew the word because `hello` printed it) repeats every fact, including `Believes false` and three `private source` entries. It is a spoiler sheet of things I was not told in speech.

## After reading the content

I met every person who has a file. I did not learn these facts:

- `pm-dov-silence-clause`. Dov says it if asked about "clause" or "pay". I asked why he signed off and for the recording, not those words. The action `talk-former-hand` would have handed me the leak, the recording, and the clause together, but only while I did not already know the leak. Teo and the captain had already dumped `[pm-seal-leaking-vacuum]` in a fact line, so by the time I reached Deck 3 the action was gone and `act` was empty. I did not have a fair chance at the clause or at actually taking the recording.
- `tunde-wants-pm-berth`. He said in speech that he might sign. The fact, which adds that his mother Meera does not know, is willing only when the topic contains `patient-margin` with the hyphen. I said "Patient Margin" many times and never received the fact. The action `warn-applicant` would also teach it, at the berth, once I knew the leak. I ran `act` at 14:00 before Teo spoke, and I did not run it again after. That one is on me as well as on the missing prompt.
- `dock-sale-proposal`. Chidi will say it if asked about concession, earth, or berth, and `ask-berth-concession` should be listed at the hiring hall until the player knows it. I asked him about "the open hand berth" and got the pay range. `act` at Tuesday 11:42, with Chidi in the room, said there were no actions. I did not have a fair chance. The hiring-hall trace about off-world buyers never appeared on `look` either.
- `arrange-rig-charter` is the 600 scrip charter, signed between Ravi and Sanaa, and it does not cost the player 600. It should appear at the hiring hall once the player knows the rig is silent and that Ravi is in debt. I knew both by 10:43 and stood in the hiring hall at 11:42. `act` listed nothing. I then tried to invent the charter with `contract offer` and was told I personally needed 600. Not a fair chance.
- `sunniva-scan-witness`. She is willing if the topic contains "leocadia" or "copy". My question included "do you treat the copy or the original?" She said intake logs are private and did not reveal the fact. `ask-intake-witness` should have been on `act` at the clinic before I knew it. At 08:30 `act` listed nothing. Not a fair chance.
- `naomi-grief-reason` needs the words mother or funeral, or trust 25. Leocadia had said "Mourners," and I never asked Naomi about a funeral. That miss was fair. The action `talk-heir-mail` should still have been on the claims-exchange list beside `inspect-prospectus`. It was not.
- `occator-machine-overrun` requires trust 30 in Adaeze. There is no trust number anywhere I looked. Her public line about hot bearings is all a stranger gets. I asked which machine was overrun and got that line. Not a fair chance.
- `emeka-bot-payments` is willing on the topic "bot" or "payments". I asked what the bots were for. He answered with bunk rent and a battery penalty. If "bots" does not count as "bot", I could not have guessed the spelling.
- `iron-lantern-thin-margin` is willing on "fees". My first question to Harun was "those dock fees look ugly." He said every hauler is a little short and did not give the 320 scrip figure. I asked again which ship and how much. Same dodge. Not a fair chance.
- `kestrel4-fully-defended` is a false prospectus line. I got the true drift date instead, by asking plainly. Fine.
- `offer-repair-loan` (my 200 plus Wanjiru's 1,700, then the captain signs) never came up because I did not run `act` at the counter after I knew both the leak and the quote. The game never said a new action was waiting. I had the money (297, then earlier 259). A curious player who rechecks `act` after every fact would find it. I did not.

The three situation spines I did touch — the seal, the claim, the altered date — were findable. The parts that needed a second `act` after a keyword, or a hidden trust score, or a fact the engine had already spoiled, were not.
