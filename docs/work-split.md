# Who builds what, and the contract between the parts

| Part | Owns | Builder |
|---|---|---|
| Engine | `methuselah/`, `README.md`, `tests/unit/` | engine worker |
| World content | `content/`, `tools/validate_content.py` | content worker |
| Acceptance tests | `tests/acceptance/` | test worker |
| Playtests | `docs/playtests/` | playtest worker |

Edit only what you own. If you need a change elsewhere, say so in your report. Python standard library and SQLite only.

## Command line
`python3 -m methuselah --save <file> <command> [args]`. JSON on stdout with `--json`, readable text otherwise. Exit 0 on success, 2 when the world refuses an action (JSON: `{"ok": false, "reason": "..."}`), 1 on a fault. Success is `{"ok": true, "data": {...}}`.

- `new --seed N --content content/ [--clock test|real]` · `look` · `people` · `move PLACE` · `wait DURATION` (`90m`, `4h`, `2d`, `12w`)
- `talk PERSON --topic TEXT` returns only what that person knows and is willing to say. `tell PERSON --fact FACT_ID` · `record --with PERSON --text TEXT`
- `pay PERSON AMOUNT --for TEXT` · `contract offer|sign|show` · `job take|quit|list` · `promise add|keep|break|list` · `heir name PERSON`
- `history [--about ID] [--search TEXT]` · `why FACT_ID` · `ledger` · `check` · `rebuild`
- `brief` returns `{"public": {...}, "storyteller_only": {...}}`. Every other command is player-safe unless called with `--storyteller`.

## Content files (JSON, one object per file, ids are lowercase kebab-case)
- `content/places/*.json`: id, name, description, exits [{to, minutes}], open_hours
- `content/people/*.json`: id, name, age, home, job {title, place, pay}, money, traits, skills, wants, relationships [{to, kind, note}], schedule [{days, from, to, place, activity}], knows [{fact, source, willing_when}]
- `content/facts/*.json`: id, statement, truth (true/false), hidden (true/false), about [ids]
- `content/ships/*.json`: id, name, kind (scheduled|independent), route, timetable or departure conditions, crew, berths, contracts
- `content/situations/*.json`: id, summary, roles [{role, requires, cast (optional person id)}], hidden_facts, pressures [{after, if, effects}], default_outcomes [{chance, effects}], traces [{when, where_or_who, fact}], ways_in (at least 3), resolutions [{if, effects}]
- `effects` and `if` are lists from a small general vocabulary: money transfer, contract sign or end, person moves or changes job, fact learned, fact set, physical value changes, ship departs, arrives or is lost, trace appears. If content needs a verb outside it, list it in `content/VOCABULARY.md`; the engine implements that file.

# Contract additions after design review (2026-12-23). These win over anything above.

## Replay
- `new` stores the seed, engine version and the full validated content inside the save. Later edits to `content/` never affect an existing save.
- Each command is one atomic transaction that appends resolved events: the actual outcome of every chance roll and the game time it happened. Rebuild applies events; it never re-rolls, rereads content or reads the wall clock.
- With the real clock, elapsed time is written as an explicit time-advance event before the command runs.
- Test: rebuild a save, continue playing both copies with the same actions, and they stay identical.

## Time
- One ordered queue of due events, sorted by game time, then priority, then stable id. Advancing processes each in turn, including events created on the way. Schedules, pressures, contracts and ships all use it.
- `wait 12w` equals 84 waits of `1d`. If something needs the player's decision, time stops there and says why, unless `--through` is given.

## Knowledge
- A person's knowledge is a list of immutable claims: fact, what they believe, source, time, and any request to keep the source private. Two people can hold the same fact from different sources.
- Player-safe output is filtered before lookup, not after. An unknown id and a hidden id give the same refusal. `why` shows the player only their own chain: if Teo confirms the leak, nothing points to Dov.
- `brief` returns only the public part by default. `brief --storyteller` adds the hidden part.

## Player authority
- Commands that spend the player's money, sign, promise, take a job, disclose a fact or name an heir create a proposal. `confirm ID` applies it, `decline ID` drops it. The storyteller confirms only after the player has said so; `--by-player TEXT` records the player's words.
- `record` stores a transcript only. Text in it never changes money, facts or contracts.

## Money and contracts
- Contracts have states: offered, signed, active, fulfilled, breached, cancelled. Money promised to an unsigned contract sits in a hold account and is released to the named payee or refunded.
- Reference test: Kash's 200 and Wanjiru's 1,700 are held, then 1,900 goes to the fitter when Oyelaran signs, or all of it returns if he does not. Repayment is 108 percent from the cargo if the ship returns, and a recorded loss if it does not.
- Death: time of death is fixed, jobs and unsigned offers end, debts are settled from the estate, the rest goes to the named heir or to auction. The heir keeps only their own knowledge. The player then controls the heir.

## Situations
- Roles, places, ships and objects are typed variables. Pressures, effects, traces and prose refer to `$role`, never to a person's id. A hand-cast person is only a preferred binding.
- Outcomes are exclusive: exactly one resolution or default outcome fires, first match in the listed order.
- `tools/validate_content.py` must pass for the Patient Margin recast with different people and ship, and for an unrelated registrar situation.

# Second additions (2026-12-23), after the content and first playtest came in. These win over anything above.

## Players must be able to cause every resolution
The first content set checks flags such as `audit_filed`, `self_disclosed`, `rig_online` and `source_named`, but nothing a player does can set them.
- Situations gain `actions`: [{id, label, at (place or role), with (role, optional), if, cost {money, minutes}, chance (optional), effects, refusal}]. Every resolution must be reachable through actions, disclosed facts or contracts, starting from what a new player has. The validator proves this by search, for the default cast and one recast.
- `act` lists the actions the player knows are possible here and now. `act ID` proposes one. An action appears only once the player has learned the facts it depends on.
- Residents may take actions too: an optional `npc: {who, if, after}` lets a person act on their own schedule.

## Things nobody wrote
- `attempt --text TEXT --effects JSON` lets the storyteller propose an outcome for an idea the content did not foresee. Only vocabulary effects are allowed. The engine checks them by general rules (people present, money exists, physical limits, no hidden fact revealed as a side effect), logs the event as improvised, and applies it only after `confirm`.
- `attempt` cannot resolve a situation directly. It changes conditions, and the situation responds.

## Vocabulary
- Add `learn_fact {who, fact, source}`: one person learns something. `set_fact hidden:false` means public knowledge and is for real publicity only.
- Add `schedule {after, effects}` for consequences after a resolution, such as the loan repaid at 108 percent when the ship returns, or written off if it is lost.

## The first hour
- `content/opening.json` holds the player-facing start: at most 150 words, no hidden facts, ending on a moment where the player acts. `docs/scene-01.md` is background and must never reach a player.
- `look` in the first hour shows places the player can name, with walking times and opening hours, and who is present by description until their name is learned. Commands accept names and descriptions as well as ids.
- `help` explains in plain words what the player can try. The first time a job would take hours, the game says what the commitment is and that others will act meanwhile. Heir is explained the first time it matters.

# Third additions (2026-12-23)
- `cost.money` is what the player must be able to afford. It is never charged by itself; only `money_transfer` effects move money.
- An action whose only condition is that the player does not know something yet is a lead. `act` lists it only after a trace, a conversation or a visible sign has pointed the player there. Asking in the player's own words always works, listed or not.
- `docs/storyteller.md` (content worker) tells an AI how to run a session. It must work for any capable model with only the command line.

# Fourth additions (2026-12-23): command details
- The argument forms used in `tests/acceptance/` are the agreed syntax. `--json` and `--storyteller` are accepted before or after the command. Tests must accept only documented forms, never an engine-specific workaround.
- JSON is always `{"ok", "data"}` or `{"ok", "reason"}`, including faults with exit 1. Anything that creates a proposal returns `data.proposal_id`, `data.summary` and `data.cost`.
- Money can be paid to a person who is present, or from anywhere to a named account the player knows. Handing over goods, signing and private talk need both people in the same place.
- `heir name PERSON` works anywhere as a declaration of intent, and takes legal effect at the civic registry or port office. If the player dies before that, the declared heir inherits after a ten-day delay.
- Death comes from the world: a condition, a ship lost with the player aboard, or `attempt` with a `person_dies {who, cause}` effect, which needs confirmation when it is the player. There is no separate test command. Add `person_dies` to the vocabulary.
- A lead is unlocked when the player has seen a trace or sign for its fact or its situation, or someone has talked to them about its topic, person or place. Knowing a place exists is not enough.

# Fifth additions (2026-12-23), from the first hands-on play
- **People must have something to say.** On the first build Wanjiru had "nothing to add" about work, though the opening says she offers three jobs, and Ines had nothing to add about the last hand. Each person gains `appearance` (how a stranger would describe them, never their job title and ship) and `topics`: [{ask: [words], says, when, reveals}]. `says` is what they would tell a stranger, in their own voice, including deflections such as Ines saying Dov didn't like a door. `reveals` names a fact learned, if any.
- `talk` returns, in order: matching topics, facts they are willing to share, then general material the storyteller can voice (job, what they are doing, public prices and places). "Nothing to add" is a last resort. With `--storyteller` it also says when the person is holding something back, and what they want.
- **The opening's offers are real.** The counter shift, the clinic parcel and the Patient Margin berth can all be asked about, taken and completed from the first minute.
- Text output is readable prose or tables, never raw JSON.
- **The log holds what mattered.** Routine schedule moves are computed from the schedule, not logged one by one. A 12-week wait should add hundreds of events at most, not tens of thousands. Log a person's movement only when it differs from their schedule.

# Sixth additions (2026-12-23): what a player may see
- `look` and `people` show `seen_as`, what an onlooker would notice, never the private `activity`. Each schedule entry gains `seen_as` when its activity gives anything away.
- Until the player learns a name, JSON gives an opaque `ref` such as `person-3`, stable within a save, in place of the id. Commands accept it.
- A joint loan shows the player the total and their own share, not the other lenders' amounts, unless told.
- A death shows as a public notice: name, date, and cause only if officially stated.
- `check` gives a player "ok" or not. Counts and details need `--storyteller`.
- Tests that read other people's balances must pass `--storyteller`.

# Seventh additions (2026-12-23), from Grok's first real sessions (docs/playtests/round-2/dee.md, cole.md)
Two ways to play must both work: with an AI storyteller (the main one, who phrases things and picks topics) and with commands alone.

**Work happens in time.** (engine)
- A job is played, not skipped. `job work` and `wait` stop at anything the player would notice where they are, such as the 08:20 mutter at the counter, then can be resumed.
- A shift ends when its hours are done, pays once, and includes what it promised: the meal is recorded. Each job has slots: Wanjiru has one morning shift a day. No shift runs while the place is closed.
- Offers expire. A parcel due at 09:00 is gone at 09:01, and the person who offered it knows how it ended.

**Say what happened.** (engine)
- Every action, payment and job prints its result in words, including any fact learned. "Succeeded: True" is never an answer.
- Bunk nights are a real balance: charged each night, shown in `look` at home and in `ledger`, with a warning when one night is left and a consequence at zero.
- `status` prints one screen: time, place, money, nights paid, jobs, promises, debts, what is due next. `next` and `what can I do` show it with three plain suggestions of verbs, never of plot.
- `new` asks for or accepts a player name, and nothing says kash unless that is the name.

**Conversation.** (engine and content)
- Answer the best single topic, two at most, not every match. Do not repeat an answer already given in the same talk; have the person say they have told you, or move on. Do not add the job list unless work was asked about.
- `talk` never shows a fact id, a truth value or "Believes false". A person's belief is given as what they say. Facts go to the player's notes with who said so.
- A greeting gets a greeting. Refusals of an offer stick: that person stops offering it until asked.
- Each resident gets topics for the obvious questions about their own trade, with real numbers: day rates, a certificate, a bot shift, nights left on a bunk. Each waking person reacts in their own way.
- People can be named by any clear phrase from their description or place ("the loader", "the woman behind the counter").

**The opening** (content) must not say the player already asked for work. She offers because of the new boots, or the player asks.

# Eighth additions (2026-12-23): fix the causes, not the cases
Astra's third review of 121ffc0 (its report is the brief for this section) found 16 faults and said no to a months-long campaign. Three campaigns with deaths and heirs did rebuild and continue identically. Most faults come from having several ways to do one thing. So:

**A. `attempt` is made of ordinary acts.** It no longer takes raw effects. It takes a short list of acts that call the same code as the normal commands, with the same checks, costs and time: pay or give, tell, walk, ask someone to do something (they may refuse), take or leave an object, spend time, change trust within small bounds, damage or repair a physical value within its declared range, and get hurt or die. It cannot set contracts, ships, situations or facts, cannot schedule, and cannot supply ids. Later consequences come from promises, appointments and the world reacting. Lives in `methuselah/improvise.py`. (findings 1, 2, 4, 5)
**B. Status follows events.** Contracts, wages, tabs and loans are obligations with a payer, payee, amount, due condition and one id. `fulfilled` is derived from a posted payment, never set by content. Income arrives only from a voyage that departed and returned. Berths are single slots. Debts and receivables belong to the estate on death. Reserved accounts can never be named as payees. One voyage path covers haulers, carriers and loss. Lives in `methuselah/obligations.py`. (6, 8, 9, 10, and the estate part of 11)
**C. One way to spend time.** Every command that takes time uses one function that stops at decisions, re-checks actor, place, deadline and conditions at the end, and needs continuous attendance for work. (7, the shift part of 11)
**D. One door out.** All output, including errors and echoes of arguments, passes once through `visibility.py`, which also turns ids into refs. One disclosure rule decides whether someone tells you something, whichever command asks. (12, 13, 15)
**E. Saves are safe.** A supported `backup` command; rebuild checks the chain first, works on a copy, and replaces the save only if the result validates. Malformed queued work ends as a recorded failure and never blocks time. (3, and the queue part of 1 and 2)
**F. Casting must be playable.** A cast is valid only if the schedules let the needed meetings happen before their deadlines. (14)
**G.** Replay places a new character where they were. (16)

# Ninth additions (2026-12-23), from seeds 31 and 32 (docs/playtests/round-2/)
- **People keep up with the world.** (content, checked by the validator) Any line that names a date, a ship's plans, an offer, a count of days or a dispute needs a `when`, and a later version for after it changes. Once the Patient Margin is lost, nobody says she leaves Friday. The validator runs each situation to each ending and to 12 weeks, then flags lines that contradict the state.
- **Jobs and notices change at the moment the world does.** (engine) A grounded or lost ship, a passed deadline or a finished shift updates offers, notices and signs together. `job quit` never relists a finished or expired job.
- **Coming back works.** (engine) After a long wait or on `load`, `recap` tells the player in sentences what they know has changed, what they promised or were owed, and what they had been doing, with names. `wait` names what the player would have noticed. `ledger` lists dated transactions with the reason for each.
- **Actions show when they can be done.** (engine) At 14:00 at berth 14, looking at the door is possible. `act` matches plain phrases ("pull the docket"). Learning one fact early never makes others unreachable.
- **Words match loosely.** (conversation) Case, hyphens, spaces, plurals and common synonyms make no difference, so "Patient Margin" and "bots" match. An unknown command gets a plain sentence, never a parser dump. Durations accept weekdays.
- **No one pays out what the player should not.** An action's cost shown to the player is what the player pays, and a deal between two other people never needs the player's money.

# Tenth additions (2026-12-23), from Nat and the heir (docs/playtests/round-2/)
- **Threats are not keys.** (conversation, content) A threat, lie or insult has its own effect: lower trust, a refusal, a warning, a call to the port office, word getting around. It never opens a guarded topic by containing the right words. Fear may move some people, once, and they remember it.
- **Danger is ordinary.** (part A) A player can be hurt or killed through play: a vacuum, a machine, a fight, neglect. The game says when something is deadly before the player confirms. `help` and a refused `attempt` list what can be attempted in plain words. Testers must be able to reach death without knowing any internal name.
- **Heirs are people.** (part A) Naming an heir takes effect at the registry or port office. The heir hears about it, has something to say, may decline, and it changes how they treat the player. If a dead player has no accepted heir, the estate is auctioned.
- **Taking and stealing** (part A) work on things that exist, have owners, and are noticed by whoever is there.

## Eleventh additions: the narrator never holds a secret

Kash's earlier attempts at an AI dungeon master failed because it leaked secrets. A narrator told a secret and told to keep it will eventually hint at it. So the narrator must not receive it.

1. **`scene`** (with `--json`) is the narrator's one starting view. It holds only what the player character can perceive or already knows: time, place, exits and hours, people present (as `people` names them for this player), their visible manner and activity, open offers, promises and contracts the player is party to, recent events the player witnessed, and available acts.
2. **Stage directions.** For each person present, `scene` may add short directions on how to play them: voice, mood, what they want that is openly visible, and how they greet or refuse. Directions come from authored fields meant to be seen. They never say that something is hidden, what subject is being avoided, how many things are held back, or why. A person with a secret and a person without one must be indistinguishable by the shape of the output.
3. **Talk.** The narrator uses plain `talk`. The engine picks what is disclosed and returns the words or the refusal. A refusal for a hidden subject must look the same as a refusal for a subject the person knows nothing about, except where authored visible behaviour differs.
4. **Sealed campaigns.** `new --sealed` creates a save on which every `--storyteller` view and any other all-seeing output is refused with exit 2 and a plain reason that names no secret. `unseal` ends this permanently, is recorded in the log, needs confirmation, and is meant for after the campaign. `check`, `rebuild` and `backup` still work on a sealed save and report problems without naming hidden people, facts or situations. This is a guard on the command line, not encryption; say so in the guide.
5. **The guide.** Rewrite `docs/storyteller.md` around `scene` and sealed saves. A narrator following it never needs `--storyteller`. Resuming after weeks uses `recap`, `scene`, `history` and `why`.
6. **Tests.** Play sealed campaigns over several seeds, at least one with a death and one with a recast. Collect every byte the narrator receives, including errors, and check it contains no hidden statement, id, name, count or situation state at that moment. Include paired saves that differ only in one secret: until the player does something that could reveal it, every narrator output must be identical.

## Twelfth additions: leaving is one event

Five reviews keep finding the same kind of fault: something happens to a person or ship, and one system that held a claim on them is not told. So:

1. **One transition, every claim.** A person dying, going missing, boarding, disembarking, walking out of a workplace, or becoming the player goes through one function per transition. So does a ship departing, arriving, being grounded or lost. Each function lists every kind of claim that can be attached (shifts, berths and crew lists, bunk, appointments, promises, contracts, debts, receivables, holds, offers, pending due events, situation roles) and says what happens to it. A ship lost with people aboard is that many deaths. No other code changes a person's life state, ship or crew membership.
2. **Shocks cannot jam the world.** An authored outcome whose actor is dead, missing or broke still finishes: the ship still arrives, the situation still closes, and the part that cannot be paid is recorded as unpaid. Handle this in the outcome runner, not in each content file. A due event that fails must never leave its ship, person or situation waiting forever.
3. **Invariants of a living world**, checked by `check`: nobody dead or missing holds a live job, berth, appointment, offer or pending personal event; crew lists match where people are; an active shift's worker can still finish it; every open obligation has a live path to being paid, defaulted or expired; everything overdue has been processed; a dead account is empty once its last receivable closes; a player always has at least one legal action that moves the game on.
4. **Random play.** `tools/soak.py` plays random legal commands, weighted toward deaths, departures, ship loss, interruptions and recasts, and runs `check` after every step. On a failure it prints the seed and the shortest command list that reproduces it. A short fixed set of seeds runs in the normal suite.

## Thirteenth additions: talk that is worth having

The secret-keeping test (docs/playtests/2026-12-23-secret-keeping.md) found two faults that matter more than who holds the notes: our own action list gave secrets away, and conversations were wooden (3.3 out of 5 in both setups).

1. **An action appears only when the player has a reason to think of it.** Greeting someone is not a reason. A lead opens from a trace seen, a fact learned or a topic the player raised. Action labels name only what the player already knows. The same rule covers room text and result summaries: whatever a result tells the player is recorded as learned.
2. **The engine decides what is said, not the wording.** For a refusal or an "I don't know", `talk` returns the outcome, the person's manner and what they would rather talk about, and the storyteller writes the line. No job titles pasted into a template, no fixed line repeated word for word. The outcome for "won't say" and "doesn't know" stays identical in shape and wording.
3. **Repeating is judged by subject, not by person.** A new question is never answered as a repeat.
4. **Pressing leads somewhere.** A player who keeps asking about something real should get a legitimate next step that anyone could give (a place, an office, a person who handles such things) whether or not a secret exists, so that a dead end never marks a secret and never strands a detective.
5. **Rooms change.** `scene` marks which descriptions the player has already been given, so the storyteller does not repeat them each turn.

## Fourteenth additions: people who live here

The rematch pilot kept every secret and scored 2 out of 5 for fun from both judges. People knew only their own job, declined everything else and pointed to another desk. A person who has lived on Ceres for years should be able to talk about it.

1. **Common knowledge.** `content/common/*.json` holds what any resident knows: the Air Strike, copies and the law, the companies, rent, work and who hires, how to get certified, ships and routes, places, food, religion and funerals, Earth, scandals everyone has heard. Each entry has a plain public account, two or three opposed opinions, and who tends to hold them. Nothing in it touches a secret or a situation. `talk` finds the person's own topics first, then common knowledge coloured by who they are, then their life, and only then "doesn't know". A job title is never a reason not to answer.
2. **A life.** Every resident has things they will talk about freely: where they come from, who they like and cannot stand, a complaint, a pleasure, an ambition, something they are proud of, an opinion about at least two other residents, and gossip that is harmless and may be wrong. Trust opens more of it. None of it marks a secret: people with secrets have as much to say as people without.
3. **People want something from you.** Every resident has at least one small request or offer of their own, tied to their life and schedule, that a player can do, refuse or fail, with a result that person remembers. They may raise it themselves. They also ask the player questions and remember the answers.
4. **The storyteller may invent small things, and they become true.** `talk` may return `free` with a list of safe subjects: tastes, habits, minor memories, small talk, the look of ordinary objects. The storyteller invents within them and returns each lasting detail with its line; the runner saves it as that person's detail, and later scenes give it back. It may not invent about money, law, ships, crimes, deaths, other people's conduct, or anything the player is investigating. The list of safe subjects is the same for everyone, so it reveals nothing.
5. **Refusing is an event.** "Won't say" happens with character: a joke, a price, a counter-question, a change in how they treat you. No more than one flat refusal from a person in a conversation; after that they offer something else, ask something, or leave.
6. **Movement.** A session's first ten turns should bring a person with a request, a choice with a cost, and something that changes because of the player. The world provides them; the storyteller does not steer.

## Fifteenth additions: being heard and being known

From docs/playtests/round-3/iris.md and rafe.md. Read both.

1. **People remember you.** Every line spoken between the player and a person is kept, both sides, by the runner through one command. When that person is present, `scene` gives the storyteller what the two of them have said and done: how they met, what each told the other, promises, kindnesses, what was refused, when they last spoke, plus the last few exchanges word for word. A person introduces themselves once in a lifetime. Resuming shows what others said and did, not only the player's own lines. An heir starts as a stranger, or as whoever they already were to that person.
2. **The storyteller understands; the engine decides.** Keyword matching misread a kind question as a threat and a plain statement as nothing. The storyteller model passes what the player did as an act: ask, tell, offer, comfort, joke, threaten, insult, invite, say goodbye, or sit quietly, with the subject in plain words. The engine uses the act for its rules (disclosure, trust, refusal, hostility) and never guesses hostility from words when an act is given. Telling someone a thing the player knows counts as telling them.
3. **Answer the sentence first.** The reply must deal with what the player just said before anything else. No job, price, certificate, opening hours or other place unless the player asked or the person has a reason of their own to bring it up now. The runner checks a reply against recent ones and asks once for another if it repeats a line, an introduction or a tariff.
4. **One yes is enough.** A clear wish inside a longer sentence is consent when the terms are known. An invitation is made by saying it; no separate "press the ask". The machinery is never described: no "costs no scrip and takes five minutes" for a conversation.
5. **Talk takes time.** A minute or so an exchange, more for a meal or a story, so mornings pass, shifts begin and people leave because they have somewhere to be.
6. **Friendship is play.** Time spent together, things shared, promises kept and remembered details build a relationship that shows: they greet you by name, save you a seat, ask how it went, come and find you, introduce you to someone, tell you what they tell nobody. It must be possible to spend a whole campaign on one person.

## Sixteenth additions: trades and mastery

From docs/playtests/round-3/marcus.md and dee.md, and from Kash: EVE Online, RuneScape, Ostranauts and MUDs; self-directed play; very long training; specializations valuable enough to live on.

1. **Finish what is offered.** Anything a person or posting describes as available can be done, by a route the player can find, at the price given. The vacuum certificate: 280 scrip at the hiring hall, two days of drills, an exam that can be failed and retaken, a card with a date, and jobs that then open. The validator refuses content that names a price, course, job or place with no way to use it. A new arrival can find their own bunk.
2. **Skill comes from doing.** Skills are per person and grow from work actually done, faster from harder and unfamiliar work, slowly from repeating easy work, a little from watching a master or being taught. They never grow from waiting. Competent takes weeks of game time, expert many months, master years. Levels are words in play and numbers only in the engine. A skill goes stale with long disuse, never below a floor.
3. **Skill shows.** Better work changes results: time, pay, waste, risk, what you notice, what people will trust you with. The storyteller is given what the player noticed or did better this time than last. A shift draws on many small events, chosen by skill, place, day and who is there, and no event repeats within a month. Someone who works beside you remarks on your progress.
4. **Specialists are scarce.** There are far more skills than one life can master, and they support each other in families. Each trade has a few known names at the top, with reputations, who can be met, worked under, rivalled and one day passed. Jobs above a level ask for proof: a card, a reference, or having done it. Prices follow how few people can do a thing.
5. **Teachers and apprentices.** A master takes an apprentice for reasons: trust, a debt, a gift, need. An apprentice learns faster and owes something. Kash has decided that an heir trained as an apprentice keeps part of the dead master's skill, and an untrained heir starts fresh. Default: the apprentice's own skill, raised toward half of the master's lead over them. Keep the figure in one place.
6. **Robots do the ordinary work.** Machines set the floor on what routine labour earns. What people are paid for is judgement, being answerable, access, trust and odd cases. Robots can be rented by a skilled person to multiply what they do.

## Seventeenth additions: the truth moves things

From docs/playtests/round-4. Rafe proved a ship's inspection meant nothing, and the board went on saying clean. "Memory without a consequence is a diary."

1. **Public facts move.** When something true becomes known to someone whose business it is, the public record follows: a board drops a word, a wage rises, a hand does not sign, a captain answers, a clerk files a correction. It takes the time it would take, others can argue or bury it, and it stays changed. A person who has told the player they see the contradiction does not go back to the old line.
2. **Every refusal has a door.** Someone who cannot act names who can, that person exists, and the player can get there from here. A place that people name can be walked to by name, with the time stated.
3. **The boards carry life, not only wages.** Lost things, names, rooms, music, warnings, complaints, thanks, things for sale, corrections, news of what residents did. They come from what is happening in the world, and change daily.
4. **An appointment is an event.** A promised hour is in the recap and in what is due next, in the words it was made in. The player can go straight to it. When it comes, it is played as a scene, and it was worth waiting for. Missing it matters.
5. **A stranger can become someone.** If the player stays with a passer-by and asks their name, they get one, with a place and hours, and are there next time. They have the world's shared names and ways, hold no secret or office, and cannot be used for gain.
6. **The machinery is never heard.** No note about what was or was not recorded reaches the player.

## Eighteenth additions: a life goes on

What follows after an authored thread must be a life, not a chore. The first set of reusable parts (borrow a tool, sort a crate, trim a screw) is the errand desk again.

1. **Lives turn on what people care about**: money, love, a child, a parent, a quarrel, work won or lost, health, a move, a secret kept from a friend, faith, pride, a debt, growing old or refusing to, someone copied, someone gone to the belt, a letter from Earth. A resident's life file says which of these can touch them and how.
2. **The engine keeps the facts; the storyteller finds the words.** A turn in a life is structured: who, what changed, why now, what they want, what stands in the way, who else is touched, what they would say to a stranger, to an acquaintance and to a friend, and what happens if nobody helps. It is not a sentence with blanks. The storyteller speaks it in that person's voice, and what was said is remembered.
3. **One turn causes another.** A turn changes standing facts (household, job, money, health, home, ties), and those facts decide which turns can come next, for them and for others. Two residents' turns can meet.
4. **Mostly not about the player.** Most turns are seen, heard of or confided, and ask nothing. When there is a part for the player it is a real choice, with something to lose, and seldom a task with a wage.
5. **Few and slow.** At any time perhaps a third of the residents have something under way, over weeks or months, and quiet is allowed.

## Nineteenth additions: water, and salvage as the way in

Kash's decision, 2026-12-24. Build one trade, small and good, so that a person can play its first weeks. No second trade until Kash has played this one.

1. **Water is what Ceres lives on.** Ice comes up by machine, and is sold as propellant, air, drinking water and shielding. Its price is on the boards, moves for reasons people talk about, and reaches rent, fares, wages and what a wreck is worth. It is background: the player need not trade it.
2. **Every wreck is its own.** What she was, whose, how she died, what is aboard, what is dangerous, what is wrong with the story in the papers. The engine holds these facts. The player learns them by looking, asking, reading the file, and by skill. No two wrecks are the same puzzle.
3. **Judgment is the work.** Which hatch, what to cut first, what to leave, when to stop, whether to report what you found, what to bid blind. Machines carry and cut. A better hand sees more, and is told so in what they notice, never in numbers.
4. **A ladder with people on it.** Sorting and stripping in the yard, then a crew's spare hand, then a named share of a wreck, then choosing the wreck. Each step opens through someone who trusts you. The first paid work is possible on the first day, without a certificate.
5. **Someone owned it.** Claims, insurers, heirs, copies of the dead, families who want one object back. Salvage meets law and grief, and what you keep quiet about can matter later.
6. **Danger is fair.** It is seen before it bites, by those who look. Nobody dies without a choice that led there.
