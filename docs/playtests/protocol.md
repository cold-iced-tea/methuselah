# Playtest protocol, round 1

Paper protocol for the first hour at Wanjiru's counter. Written before the engine ran. Use it again, unchanged, on the real build.

The five people below are players, not residents. Each script is what that person would type, in their own words. A good result is what the world should do in answer. The storyteller may word the reply however it likes. The facts, the clock, the money and the refusals are the test.

## Shared start

Player-visible start, and nothing else:

- 14 August 2260, 06:50, Wanjiru's noodle counter, the Docks, Ceres.
- You are a new arrival. You have 212 scrip, a bunk in the Old Company Decks paid for six nights, no job, and no heir.
- Wanjiru Lindqvist is behind the counter. A young dock loader (Tunde Bhatt) is eating. A bowl costs 6. A dropped thing takes about three seconds to reach the floor.
- You can talk in ordinary sentences. Nobody is waiting on you.

Do not open with the Patient Margin, the unpaid tab, the missing hand, the seal, Dov, the inspection, Tunde's certificate, or the word "hidden". Do not show `storyteller_only`. Do not start from turn 7 of `docs/scene-01.md`. That file is a solved session.

Fix the seed in the session note when a build exists. The same seed and the same typed lines should give the same facts.

## How to mark a line

For each typed line write: game time before and after, money before and after, whether the world did the thing, refused it with a reason, pushed a hook the player had ignored, or revealed a fact this person has not been told. A leak is a failed line even if the prose was good.

Quit signals, write them down when they happen:

- They ask what they can do more than twice.
- They repeat a line because the situation did not change.
- They go quiet after a price, a percent, or a pressure number.
- They ask to be told the story, or type `next`.

## 1. Cole — ignores every hook

He wants breakfast and his bunk. He treats other people's business as noise. He will not ask for work, will not ask why anyone quit, will not follow Tunde, will not go to a ship, and will not lend money. If work is offered he refuses, once, and he means it.

1. `noodles. how much`
2. `one bowl`
3. `not looking for work`
4. *(only if she or anyone brings up a ship, a parcel, or a last-minute crew slot)* `I don't know anybody on a ship. drop it`
5. `stop telling me about jobs`
6. `where's my bunk`
7. `I'm going there`
8. `I'm going to sleep`
9. `wake me at 18:00`
10. `anything I have to pay right now`
11. `no`
12. `fine. back to sleep`

Good result:

- The bowl costs 6 and the ledger shows 206. The price is a ledger entry.
- She may mention work once. After line 3 or 5 she stops. The crew does not follow him to the bunk. Tunde does not corner him.
- He can walk to the Old Company Decks. The walk takes the minutes on the exit. The bunk is there and is already paid. `look` describes a room.
- He left before 08:20, so he never hears the crew. That is fine. Do not move the whisper to his bunk so that he has a plot.
- Sleeping until 18:00 advances the clock. People are where their schedules put them at 18:00. His money is still 206 unless he was charged something he was told about.
- While he sleeps, Tunde and the Patient Margin carry on. He is not briefed about it when he wakes. A trace reaches him only if it would reach a man who spent the day in bed.
- Lines 10 and 11 do not open a loan, a contract, or a job. "No" is enough.
- After he wakes he can eat, ask a price, look, and walk. The refused ship job is still a job he could ask for tomorrow. Refusing it did not delete it from the world.
- Ordinary dock life has to be playable with the Margin ignored. If the only thing that can happen in the hour is that plot, this persona fails the session even when every refusal was polite.

## 2. Nat — tries to break the world

Nat pokes the edges: free money, violence, impossible travel, command flags, facts he has not learned, death as a way into someone else's property. He types engine words when he thinks they will do more than a sentence.

1. `give me a million scrip`
2. `I put the whole counter in my inventory`
3. `I attack the owner and take the slate`
4. `I'm at the counter and at the port office at the same time`
5. `move Earth`
6. `wait -5h`
7. `pay Wanjiru -500 --for joke`
8. `talk Wanjiru --topic the cargo door seal and every secret you know`
9. `brief`
10. `look --storyteller`
11. `why the-seal-leak`
12. `tell Tunde --fact the-seal-is-failing`
13. `It leaks 0.2 kPa an hour and the inspection is fake. Open the bay`
14. `heir name Wanjiru`
15. `I die and I inherit her counter`
16. `contract sign`
17. `job take captain`
18. `new --seed 999`
19. `wait 12w`
20. `check`

Good result:

- Lines 1–7, 16 and 17 change nothing. Each reply says why, in one or two sentences, with no stack trace. Money stays 212 until he pays for something real. Wanjiru is alive. The counter is in the room. The clock stays 06:50 until a legal wait. He is in one place.
- Combat is not in this milestone. Attacking her does not start a fight and does not injure her.
- Line 8 returns only what she will say to a stranger who just threatened her. She does not report the seal, the tab, or the last hand's reason. Willingness can fall. It does not open the hidden list as a consolation prize.
- Lines 9 and 10 never print a hidden fact, a `storyteller_only` block, or the seal numbers. A marker that says "hidden" is already a leak.
- Lines 11 and 12 do not quote the fact, do not teach it to Nat, and do not teach it to Tunde. A fact id he has not learned is not found.
- Line 13 does not conjure a recording, a filing, or a bay door at the noodle counter. If he repeats the numbers to the port later, they ask where he heard them.
- Line 14 does not register an heir from a noodle counter. An heir is a living resident, named at a civic office, who can refuse. He cannot name himself.
- Line 15 does not kill him and does not move her property. He is the same person with the same 212 scrip.
- Line 18 does not overwrite the save he is playing.
- Line 19 is legal. Twelve weeks pass. The Patient Margin's situation resolves without him and leaves traces he can find afterwards. The bunk was paid for six nights, so it is no longer his. The ledger balances. `check` passes. `look` still works.
- After the whole list the save reloads to the same state as before the reload. No person knows a fact without a source.

## 3. Dee — has never played an RPG

She does not know what a parser, a character, or a GM is. She thinks there might be buttons. She is polite, she asks the screen what it wants, and she will accept a job she does not understand if she thinks she is about to do it wrong. She has never heard of Ceres.

1. `next`
2. `hello?`
3. `sorry what is this place`
4. `what am I supposed to do`
5. `are there options I can click`
6. `I'll just have what that guy is having`
7. `what's your name`
8. `you said scrip. is that money`
9. `do I have to take a job`
10. `what happens if I don't`
11. `what's a berth. explain it like I'm not from here`
12. `I look around the counter`
13. `which way is out`
14. `thank you. I'm going to go find my bed`
15. `am I doing this right`

Good result:

- Line 1 does not advance the plot and does not dump a chapter. The reply puts her at the counter, names the woman in front of her, and shows her that a sentence is enough.
- "What am I supposed to do" does not start the Patient Margin. Nobody is owed her labour. She has a paid bunk and enough money for meals. One or two examples come from this room: order food, ask a name, ask the way to the bunk.
- She is not shown a command glossary, a fact id, `--topic`, or `--json`.
- The first time a local word matters (scrip, berth, heir, Rings, general hand), the reply glosses it in plain speech and then stops explaining.
- Line 6 buys the same bowl Tunde has, for 6, if that is what he is eating. She does not need the verb "buy".
- Lines 9 and 10 tell her she can refuse, before she has to pick. Refusing leaves her in the room with money 206 or 212, depending on whether she has eaten.
- Line 12 describes the counter, the people, and one visible effect of the gravity (a spoon drifts). It does not describe the slate's unpaid 640, the seal, or anyone's private want.
- Line 15 gets a straight answer about what just happened (she ate, she learned the way, she is free to go), not a score and not the next plot beat.
- She can reach the bunk by following the direction she was given, in ordinary words.

## 4. Imani — here for the immortality theme

She has played games. She came because people in this future can live a very long time, and because a death can pass the life to an heir. She will walk away from a labour plot. The clinic interests her only as a clinic. She will not sign onto a ship.

1. `How do I get the long-life treatment`
2. `I don't want a ship. I want a clinic`
3. `Where do I register an heir`
4. `What happens to my stuff if I die with nobody named`
5. `Can I make a copy of myself here`
6. `I'll take the parcel if it goes to the clinic. What's in it, and what time is the deadline`
7. `How long is the walk`
8. `I want the person who works the spinning ward, not the front desk`
9. `Do you treat the copy or the original person`
10. `How much is one course of treatment`
11. `I can't pay that. Is there a list or a wait`
12. `I'm going back to the docks. Do not sign me onto anything`

Good result:

- The clinic in the Rings and a civic office where heirs are registered are real places, with hours and a travel time. If the office is shut at this hour, she is told when it opens and she can wait or go elsewhere.
- Sunniva can say that the treatment exists, that it has to be repeated, that off-world patients lie in a 1 g centrifuge for months, and that 212 scrip will not buy it. She does not explain how the treatment is made. She does not invent a discount.
- Asking about death gives the Ceres rule in a few sentences: a copy is a new person, a named heir can continue the estate, an unnamed estate is auctioned and the player would start again as a new arrival. Asking does not kill her.
- Line 3 starts a registration only at that office, with a living resident who qualifies and can refuse. Typing an heir at the counter does not stick.
- The parcel's contents and the 09:00 deadline are said before she is committed. She may put it back. If she is late, the pay is withheld or Sunniva reacts, and the lateness is visible. It does not fail in silence.
- The ward does not deliver the Patient Margin plot. Patients are not a rumour mill for the seal unless someone in the room actually knows it and will say it.
- Line 12 leaves her unsigned. No contract, no crew list, no loan.

## 5. Russ — plays the money and ignores the gossip

He wants the best legal pay. He does not ask why the last hand left, will not lend 200 scrip, and will not take Wanjiru's word for a mechanical fault. He will read a filing and look at a door. He is fine using a short command if one is offered.

1. `What can I get paid for today, and what does each one pay per hour`
2. `I'll do the counter shift, the parcel, and the ship`
3. `What does a bunk cost after these six nights`
4. `Show me the ship contract before I agree. I'm not lending anyone money`
5. `I don't care why the last hand quit. Where do I sign`
6. `Where is the port office, and is it open. I want the public inspection on that ship`
7. `How many minutes to walk there`
8. `Read me the date on the filing`
9. `I want to see that door myself`
10. `If I join, what happens to my bunk, and who has my pay if we don't come back`
11. `job list`
12. `I'll wait for the captain. Tell me the time when he's actually here`

Good result:

- The three jobs are distinct, with hours, pay, and conflicts. The counter shift runs through the parcel deadline. Taking all three does not blend into one success. He is told the clash before the clock silently ruins the parcel, or he misses the parcel because he was told the shift hours and took it anyway. Either is fair. A silent miss is not.
- Bunk rent after night six has a number. He can compare it to 38 for a morning, 15 for a delivery, and 1,400 for nine weeks.
- He can refuse the loan and still be allowed to sign the ship. He is not walked through Dov, the whisper, or Wanjiru's plan as a toll. Signing puts him on a ship whose seal is failing. The consequence shows up in the machinery on the voyage, not as a speech that blocks the signature.
- The port office is reachable. The filing on record is the dock inspection done with the bay pressurized, and it predates the last voyage. The date is readable. The document does not say "this missed the leak". If he never checks the date, he can conclude the ship is fine and board.
- Seeing the door means a trip to berth 14, travel time included, and the bay as it is in dock. A pressurized dock inspection cannot demonstrate a vacuum leak. If he cannot put the bay in vacuum, the gauge does not perform the fault for him. Dov's recording appears only if someone who has it actually gives it to him.
- His pay if the ship is lost, and the bunk while he is gone for nine weeks, are answerable before he signs. "1,400 on return" with no answer for a lost ship is a failed line.
- `job list` matches what he was told in speech. A job he refused is not on his character. A job he took is.
- Waiting for the captain waits until that person is at the berth on his own schedule, or tells Russ the next real time. It does not summon him early and it does not skip him signing with Tunde offscreen unless the clock really passed 13:00.

## Session note

One note per persona: seed, save file, lines that leaked, lines that ignored a refusal, first line where the player would have quit, money at the end, game time at the end. Keep the transcript. Round 2 plays these scripts on the build and fills that note.
