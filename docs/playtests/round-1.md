# Round 1 — reading the opening

23 December 2026. Paper only. I read `docs/scene-01.md` first, as someone who had not seen the bible, the engine notes, or the command list. Then I read those, to see whether they answered the questions the opening left. Nothing in this worktree runs a game. I did not play a build.

I ranked the findings by how likely each one is to make a person stop, this session, and not come back.

## What the hour felt like

The file is titled as a scene and then says Kash already played it. The first lines are a character sheet: 14 August 2260, 06:50, 212 scrip, a bunk for six nights, no heir. I did not know who was addressing me. "Kash plays himself" and "Rules: never act or speak for Kash" are notes to a storyteller. I was bored before anyone spoke, because I was reading a header of conditions.

I was also already spoiled. Wanjiru's paragraph includes a hidden sentence: the Patient Margin owes her money, leaves in three days, and is a hand short. I had not met her yet.

Turn 1 is the first place I would have stayed. Three jobs, with different clocks and different pay: a shift right now for 38 and a meal, a parcel to a clinic by 09:00 for 15, a haul of nine weeks for 1,400. Tunde goes still when the ship is named. She hints that the last hand walked. I wanted to ask why. I could not. Kash had already thanked her, already asked for work, and already been charged 6. The turn is written as over.

Turn 2 hooked me harder and then took it back in the next sentence. Ines puts three bowls on a tab. Someone says "it held last time" and "don't say that here". That is the best moment in the scene. The following "Hidden:" line tells me the seal is failing and the captain has not reported it. If I were in the chair, I would stop leaning forward. The answer arrived without a question.

Turn 3 is a trail of pointers: Teo looks away at "inspected", the tab is only paid if the ship sails, Dov is on deck 3, the filings are public, Tunde is not back. I felt led. I still did not know which of those I was allowed to touch.

Turn 4 hooked me again on the merits. The numbers are concrete: 0.2 kPa an hour in week one, 1.1 by week nine, crew sleeping on the far side of the door, an inspection done in atmosphere that could not have shown it. Tunde will sign at 13:00. It is 12:20. The berth is twenty minutes away. That is a real clock.

Turns 5 to 7 lost me. Wanjiru produces the rescue (1,900 for a seal, she has 1,700, I put in 200, 8%, paid to the fitter, do not name Dov). Kash agrees. The captain signs. Teo confirms the gauge. Tunde signs. The fitter starts at 15:00. The scene closes. I had been invited to look at the ship at 14:00. The scene ends at 12:54, at the berth, with nobody looking at the door. The four-hour shift was one sentence. The spoon that takes three seconds to fall never falls. The ending is a save summary: 44 scrip, 200 lent, 216 due in nine weeks, a morning job, no heir named.

I never saw a place where the text waited. I do not know if I could have refused the shift, followed Tunde, opened the slate, spoken to Teo, gone to the port office, lied, or eaten and left. Every interesting action is reported as already taken ("Kash asked", "Kash put in 200").

## Ranked findings

### 1. The opening tells the secret, then plays the secret back

`scene-01.md` puts hidden facts in the player-visible page: the header on Wanjiru, and the "Hidden:" lines on turns 2, 3 and after. The whisper at the counter is the hook, and the next sentence is the solution. Turns 3 to 7 become confirmation.

The command contract has the same shape. `brief` returns `public` and `storyteller_only` in one payload. The design says player-facing output must not contain a fact the player has not learned, and then names `brief` as a normal command. A person who types it on the first day reads the seal.

This is the fastest quit in the pile. Someone who came to find something out learns there is nothing to find. Fix the page and the command before any live session. A player should be able to sit through turn 2 and still not know what "it" is.

### 2. There is nothing to do, and no hint of how to do it

The scene is marked closed. The choices that make the hour (ask why the hand left, take the shift, walk to deck 3, tell Wanjiru, put in 200, refuse to name Dov) are paraphrased after the fact. The page never asks what I do.

The only verb list is the engine CLI in `docs/work-split.md`: `talk PERSON --topic TEXT`, `tell PERSON --fact FACT_ID`, `move PLACE`, `wait DURATION`. Kash typed none of those. I do not know the place ids, the person ids, or the fact ids, and a new player will not invent them. Dee, who has never played an RPG, will type `next` and `what am I supposed to do`. Cole will type `one bowl`. Neither line appears anywhere in the opening, so I cannot see that the game would accept them.

People in this spot close the window. They are not stuck on a puzzle. They have not been given a turn.

### 3. The thing I was invited to see is replaced by a term sheet

The hour's sensory promise is the low gravity, and its dramatic promise is the door. Ines invites Kash to berth 14 at 14:00. The played resolution is a loan: 1,700 spare, 200 short, 8%, 216 back in nine weeks, paid to the fitter not the captain. I had to reread the arithmetic. I never stood in front of the gauge.

The shift from 06:58 to 11:00 is skipped in one clause. A person who took the work because they wanted to play a morning at the counter gets nothing to do. A person who got hooked by the whisper spends the morning unable to follow it, then watches the storyteller solve it with a contract. Both leave bored, which is a worse quit than confusion: they saw the good part and decided the rest was bookkeeping.

### 4. Other people act on the clock, and the opening never teaches that

Tunde takes the parcel, hears the leak, and is ready to sign at 13:00, all while Kash is on a shift he accepted in a single reported sentence. The catch-up is "Tunde came by an hour earlier." I did not know I had chosen to miss it, or that I could have refused the shift, cut it short, or waited on purpose.

This is the behaviour the engine is for. In the opening it feels like the game playing itself. A person who wanted to warn him, or to race him to the berth, learns the outcome as history. They quit because they were spectators of their own morning.

### 5. The stakes the setting is about are not in the hour

The status line says "no heir named" and never says what an heir is. Scrip is introduced as a placeholder. I can price a bowl (6) and a night (18) and then I am asked to judge 38, 15, 1,400, 1,900 and an 8% loan with no sense of a week of rent, a certificate fee, or a passage.

The world bible's theme is living a very long time, copies, and heirs. Scene 1 never reaches a clinic, a registrar, a copy, or a death. Sunniva's parcel is the only door to that theme, and Tunde takes it. Someone who came for the setting leaves thinking the game is a dock shift. Someone who opens the bible first meets a population table and two centuries of history before they meet a room, and leaves there instead.

"216 due in nine weeks" and "counter job from 06:30 tomorrow" end the session on a delay. With the mystery already closed, there is no beat left that I can do tonight.

### 6. One path is played, and it is the kind one

The design wants three ways in and a default if the player does nothing. The transcript uses one social chain: ask Ines, visit Dov, tell Wanjiru, fund the loan, spare Dov's name. The port filing is mentioned and never opened. Teo is in the room and is not asked until he volunteers. Doing nothing, reporting the captain, naming Dov, boarding anyway, warning Tunde, or refusing the loan are not on the page. Wanjiru invents the plan and the condition.

I felt walked. A player who senses that will not bother to think of the other door. The situation also cannot show its real default (the ship sails, the seal gets worse) because the session stops at the rescue.

### 7. The places arrive too late to use under a deadline

Deck 3, the port office, the Rings, and berth 14 show up when the plot needs them. The walk to the berth is "20 minutes" at 12:20 and "8 minutes" at 12:40, with no map in between. At 12:20 I have forty minutes before Tunde signs. I do not know if the port office is open, how far it is, or the words `move` expects. The public filing is one of the designed ways in, and from the chair it is a rumour I cannot act on before the clock runs out.

## What should stay

These are the reasons I kept reading. A rewrite that deletes them to remove the spoilers has cut the scene:

- Three jobs with different clocks, offered in one breath, and Tunde going still at the third.
- "It held last time" / "don't say that here", with no gloss in the same breath.
- Teo looking away when Ines says the door was inspected.
- The leak getting worse, the crew sleeping on the other side, and an inspection that was honest and useless because the bay was full of air.
- Wanjiru saying her advice is not neutral, because she is paid only if the ship sails.
- The bind on Dov's name. That one is a choice. The loan arithmetic around it is not, until the player is the person who proposes it.
- A deadline you can miss by walking the long way.

## Not tested

No binary, no save, no seed, no refusal text, no ledger, no offscreen advance. I do not know whether `talk` will accept "the woman" or only `wanjiru-lindqvist`. The personas in `protocol.md` are the script for that session. Cole is the one who ignores every hook, Nat is the one who tries to break the world, Dee has never played an RPG.

## Changes that belong to other workers

I did not edit outside `docs/playtests/`.

- Engine: a player session of `brief`, `look --storyteller`, or `why` on an unknown fact must not return `storyteller_only` or the fact's statement. `tell` of a fact the player has not learned must not teach it to anyone. `new` must not overwrite the current save as a side effect of a mid-session command.
- Content: the player-facing start of this situation needs a text that is not `scene-01.md`. The seal stays out of it. The port office, deck 3, the clinic, and berth 14 need to be places a person can name in the first hour, with hours and walking times, before 13:00 matters.
- Storyteller, when one is wired up: do not paraphrase the player's action back to them as a finished turn. Wait. Do not recap Tunde's offscreen hour unless the player could have seen a trace.
