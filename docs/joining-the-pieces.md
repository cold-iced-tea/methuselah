# How the pieces become one game

Written 24 December 2026 and checked again just after midnight on the 25th, from the code in the sibling workspaces. Most of it was still being built. "Settled" means the coordinator has decided it and the builders have been told. "Proposed" means it is my recommendation. "Measured" means I ran it on this computer.

## In two minutes

- **One world, one clock, one book of money.** One server process changes the world, one action at a time. Everything else only reads it.
- **Each fact has one owner.** Any other package that needs the fact asks for it. No two packages store the same thing.
- **The packages never import each other.** One small new package, `methuselah/realm`, is the only one that knows them all. It holds the clock, the queue of actions, the order of the day, the ids and the save.
- **Most of the world moves once a day**, at midnight. Talking, walking and buying happen at once.
- **The first version Kash plays** is today's game with the living station running underneath it. Prices, pay, shifts and notices at the docks come from what really happened on Ceres that day. It is for one player and needs none of the ten new packages.
- **Thousands of players looks possible, with one big change to the client's code.** Today about 32 of every 33 milliseconds a command takes go on redrawing the player's page, and one or two on changing the world. The redrawing can move to other processes.

## Who owns each fact (settled)

| Fact | Owner | Everybody else |
|---|---|---|
| Time | realm | is given it, and never reads the computer's clock |
| Accounts, loans, shares, dividends, insurance | finance | asks for a transfer. Station-core keeps its own until step 4 |
| Prices, wages, rent, stocks, power, air, food, jobs | station | takes them as inputs |
| The crowd: head counts and the money each group holds | station | folk draws people from it |
| A met person: name, age, family, heir, ties, favours, patrons, reputation, who has heard what | folk | reads it |
| One particular part, ship, robot, tool or computer, and designs | yard | refers to it by id |
| Kinds of part: maker, year, fittings | makers | reads the catalog |
| Companies before 14 August 2180, and those away from Ceres afterwards | makers | the station sees them as trading partners |
| Companies on Ceres | station (work and stock), finance (who owns shares in them) | |
| Where bodies are, travel, windows, message delay between worlds | voyages | asks for a quote or a delay |
| What is in the ground, surveys, titles to claims | claims | the hidden truth never leaves the package |
| Skill, practice, teaching, certificates | craft | asks for a level from 0 to 100 |
| Offices, votes, laws, tax rates, rulings | civics | carries the ruling out |
| Networks, pages, shops, message delay on Ceres | ceresnet | rents computing through agents |
| What an AI may do, how much computing it gets, its record | agents | checks before the action reaches the queue |
| A new arrival's first life | origins | receives one record, after which origins is finished |
| Places, written people, what they say | content | is read when a world is made |

## The shapes they share (settled)

**Time** is whole seconds since midnight UTC at the start of 14 August 2180. A day is 86,400 seconds and that date is day 0. Earlier times are negative. A package may count days or weeks inside itself.

**Money** is whole scrip, and every field name says so: `price_scrip`. Interest and dividends keep the leftover of each division on the loan or holding and add it next time:

    due_scrip, carry = divmod(principal_scrip * rate_bps * days + carry, 3_650_000)

Makers works in US cents and converts once, on opening day. That 1 scrip is about 1 US dollar of 2025 is a proposal for Kash.

**Prices, wages and rents** come only from the station, in one table with the columns `name, amount_scrip, per, unit, day`. Meals are 3,000 scrip per 1,000, so they can move in small steps. A markup is stated and paid to somebody named. The station does not yet model much of what people buy, so its figures will change, and every package must still work if they halve or double.

**Ids** are text that never changes: `person:`, `firm:`, `body:`, `site:`, `claim:`, `thing:`, `design:`, `loan:`, `page:`. They stay on the server, because `person:adaeze-rao` gives away a name. Players, pages, messages and AIs only get `ref(viewer, id)`, which is a random token kept in a table for each viewer.

| Shape | Fields |
|---|---|
| Action | `actor_id, action_id, sent_at_s, kind, details`, and `via` when an AI sent it |
| Answer | `action_id, accepted, reason, at, changes` |
| Transfer | `from, to, amount_scrip, reason, ref`. It happens completely or not at all, and the same `ref` pays once |
| Event | `seq, at, kind, place, about, details, who_may_know` |
| Person (folk) | `id, name, birth, family, heir, home, ties, reputation (-100 to 100)` |
| Group (station) | `id, ring, role, employer, count, account` |
| Thing (yard) | `id, kind, owner, place, inside, hours, condition, history` |
| Claim | `id, site, owner, registered_at, status, lease` |
| Body | `id, name, orbital elements, the time they are true for, source` |
| Travel quote (voyages) | `depart, arrive, propellant_kg, speed_change_m_s`, with no price |
| Loan | `id, lender, borrower, principal_scrip, rate_bps, due, security, carry` |
| Ruling (civics) | `case, about, decision, from_day` |

An action sent twice with the same id does nothing the second time. A person, an AI and a company send the same actions.

### Folk and the crowd

These calls keep heads and money equal on both sides.

| Call | From | When |
|---|---|---|
| `draw(group, person, wanted_balance_scrip, wanted_debt_scrip)` | folk to station | Somebody is met. The station takes one head, moves the money by transfer, and answers with the job, ring, balance and debt it really gave. Folk writes the life from that answer |
| `change(person, job, ring or household)` | folk to station | A met person moves, marries or changes work by choice |
| `end(person, died or left, heir)` | folk to station | The account goes to an estate or is paid out, and the head count falls once |
| `person_changed(person, what, why)` | station to folk | The station hired, dismissed, evicted, underpaid or starved them. Folk records it and does not decide it again |
| `tally(group)` | both, daily | Heads and money must match exactly |

The station decides jobs, pay and hunger. Folk decides births, ordinary deaths, marriages, quarrels and moves by choice.

## The order of a day

Between midnights, actions are handled in the order they arrive. Ships, messages, appointments and shifts that fall due at a given second go through the same queue.

At midnight the queue is held while the day closes:

1. **voyages**: who and what arrives today, and which claims are in reach.
2. **yard**: wear, failures and finished work.
3. **civics**: rulings, taxes and priorities that start today.
4. **claims**: ore dug yesterday, handed over as tonnes.
5. **station**: cargo, power, production, ships, wages, tax, rent, food, prices. Its own order stays as it is (`station/world.py`, `_step_day_body`).
6. **finance**: interest, loans due, dividends, defaults.
7. **folk**: takes in what the station did to people, then births, deaths, marriages and news.
8. **craft**: practice from the hours people really worked, then rust and expired certificates.
9. **agents and ceresnet**: computing and hosting bills.
10. **Check**: heads, money, and one owner and one place for everything.
11. **Save, then publish** the day's prices and news. The queue opens again.

A package uses today's results from those above it and yesterday's from those below. If the check fails, the day is thrown away, last night's save is loaded, and the server stops and calls somebody. It never opens on books that do not balance.

Each package draws its random numbers from the seed, its own name, the day and the thing concerned, as `clock.py:318` already does. Then adding a package, or one more player, does not change everyone else's luck. The station uses one shared stream today.

## Thousands of players at once

**One writer.** Putting every change through one queue is what makes money and ownership simple. Two people cannot buy the same part.

| Measured today | |
|---|---|
| One station day, 1.5 million people in 64 groups | 11 ms |
| The same with 5,000 people tracked one by one | 220 ms, and slower than proportional |
| Station save | 1.4 MB, 22 to 53 ms |
| One typed command in the client | 23 to 38 ms |
| The part of that which changes the world | one or two ms |

If 5,000 players each act every 15 seconds (my assumption), that is 333 actions a second, or 3 ms each. At today's speed one process manages about 30 to 40. So:

1. **The writer only changes things.** It checks the action, makes the change, records it and answers.
2. **Other processes draw the pages** from a read-only copy, and only for players whose surroundings changed.
3. **Text that belongs to one player** (their journal, old conversations, preferences) is stored apart from the world.
4. **AIs and web pages never touch the writer directly.** They use the same queue, with the same limit on actions per character.

Do not split Ceres across servers until a test shows one writer is too slow. If it is, split by distance: a Mars town is minutes away by radio, so the two already cannot agree instantly.

Four rules of the current game cannot survive other players:

- **The world waits for you.** The clock stops when nobody is watching (`play/host.py:129`), and time stops for a decision. In a shared world a decision needs a deadline and an ordinary outcome if nobody answers.
- **You can skip ahead.** Not in a shared world. A walk takes as long as it takes, and a character left alone follows their standing routine.
- **There is one player.** `_player_id()` (`engine.py:400`) returns a single name for the whole save. Every command has to take the actor instead.
- **29 written people for everybody.** Five thousand players cannot all befriend Wanjiru. Each person has limited hours, and folk supplies the rest of the city. A mystery such as the leaking door happens once in the world. Later players find what it left behind.

The server listens only on this computer and has no accounts. Real sign-in, limits and moderation have to exist before a stranger connects.

## Saving, and old saves

**One database file for a world.** Each package gives its state as plain data with its own version number, and realm writes them all in one transaction. A crash leaves either the old night or the new one.

**Between nights**, each accepted action is written down before it is answered. To recover, load last night and run the day's actions again.

**The full history is not replayed from the first day.** The town rebuilds everything from its first event, and each event is chained to the one before. That suits one life and cannot work for thousands over years. Keep the permanent chained record for money, ownership and deaths. Keep the rest as summaries.

**When the rules change**, the package upgrades its own data one version at a time, at midnight, after a copy is made. If it cannot, the world does not open. Station-core currently refuses any save from another version (`station/world.py`, `from_state_dict`). That is safe for tests and would end a live world.

**Old games stay playable.** A save carries its own content, so a life begun in 2260 stays there with its fixed prices and no station under it. Do not move old characters into the shared world: their money came from accounts that are allowed to go below zero. The older `society` saves have no player in them and can go.

## What clashes today

Ten builders took up the settled rules within the hour. These are what is left, read in the working files early on 25 December. Civics and folk had committed nothing yet, so their line numbers will move. Paths are inside each package unless they say otherwise.

### Cheap to fix now: the same thing under different names

| Thing | Today | Use (proposed) |
|---|---|---|
| **Rent: a real error, not only a name** | Yard's `rent_inner_ring` is 14 scrip (`yard/interfaces.py:192`). Everybody else's is 9, and 14 is the middle ring | Yard's 9 row becomes `rent_inner_ring`, its 14 row `rent_middle_ring` |
| Rent in the middle ring | `rent_mid_ring` (`voyages/interfaces.py:349`, `claims/parameters.py:669`, `craft/interfaces.py:186`), `rent_middle_ring` (`origins/schemas.py:166` and four others), `rent_middle_rings` (`folk/contracts.py:130`) | `rent_company_deck`, `rent_inner_ring`, `rent_middle_ring`, `rent_outer_ring` |
| Pay for a shift | `shift_wage` (`voyages/interfaces.py:346`), `shift_wage_low` (`finance/interfaces.py:109`), `wage_shift_low` (`civics/interfaces.py:64`), `wage_labor` (`folk/contracts.py:134`), `shift_general` (`yard/interfaces.py:124`) | `shift_wage_` and the station employer, such as `shift_wage_port-yard` |
| When the sender acted | `sender_time_s` (`voyages/interfaces.py:385`), `time_s` (`yard/interfaces.py:62`, `folk/contracts.py:154`), `claimed_time_s` (`craft/interfaces.py:256`, `civics/interfaces.py:321`, `ceresnet/integration.py:33`), `client_time_s` (`origins/schemas.py:120`, `claims/contracts.py:262`), `time_seconds` (`finance/interfaces.py:32`), `claimed_sim_seconds` (`agents/contracts.py:234`) | `sent_at_s` |
| Ceres | `body:ceres` in voyages, `body:1-ceres` in claims (`claims/engine.py:100`) | voyages' names |
| A ship's power and fuel | `power_gen_kw`, `exhaust_velocity_m_s`, `LOX_LH2` in yard (`interfaces.py:334`), `power_w`, `exhaust_speed_m_s`, `lox_lh2` in voyages (`interfaces.py:144`) | voyages' names, since it does the sums |
| Wiring | `wiring_and_switchgear` in ceresnet (`constants.py:258`) | `wiring_switchgear` |
| Skills | folk has its own, such as `skill:ledger_audit` (`social.py:41`) | craft's ids |
| The council | `ceres-council` in the station, `firm:ceres-council` in civics | realm adds the prefix at the edge |

### Two packages still doing the same work

- **Generating claims.** `voyages/claims.py:53` makes its own, and `claims/worldgen.py` makes thousands. Keep the second. Claims starts from a stand-in orbit for Ceres (`claims/orbits.py:46`, mean anomaly 178.4), so its bodies must be generated from voyages' real one, or the wrong rocks will be near.
- **Where people live.** Folk has six districts with 19% of people on the old company decks (`folk/ports.py`). The station has four rings with 44% there, and no docks or works (`station/world.py:128`). The station owns the crowd, so folk maps its districts onto the rings, and the station has to say how many live at the docks.
- **Loans and share lots.** Civics keeps its own (`civics/models.py:23` and `57`) beside finance and the station. It values a founding share as security at 450 scrip (`models.py:67`). The station uses 12,000 (`config.py:275`). Finance should be the only one to answer.
- **Message delay.** Agents works out its own (`network.py:88`), to be replaced by voyages. Voyages answers with fractions of a second (`comms.py:171`) where agents and finance expect whole seconds, so round up.
- **What people do about a bad deed.** The client has a new `methuselah/deeds.py`, not committed yet, with injuries, grudges, bans, fines and talk that travels. Folk also does grudges and talk, and civics does fines. Keep `deeds.py` as the place that decides what the act was. At step 3 its grudges and talk move to folk, and at step 6 its fines move to civics.
- **Money.** Nine of the ten packages have a stand-in ledger behind the same `transfer` call. That is fine, and all of them go at the join.

### Faults that would hurt when joined

- **Running the station in moves the calendar.** Half a year of it opens Ceres on 10 February 2181, not 14 August 2180 (`station/world.py:248`). Those days must count as before day 0.
- **Opaque references can be guessed.** Yard (`interfaces.py:52`) and agents (`contracts.py:36`) hash the viewer and the id with no secret. Anyone could hash likely names and compare. The current engine hands out `person-40`, `person-41` and so on, the same for every player (`passersby.py:317`), so players could compare notes and count people. Realm gives out random tokens instead.
- **A whole-scrip meal price is too coarse.** In my one-year run it went from 3 to 4, a jump of a third (`station/config.py:236`). The station should hold it per 1,000 meals.
- **Prices are written into speech.** The bowl is a constant (`lodging.py:33`), and Wanjiru says her shift pays 38 (`content/people/wanjiru-lindqvist.json:180`). If the station moves the pay, Wanjiru is wrong. Speech needs blanks such as `{pay:counter-shift}`.
- **One stream of luck.** The station draws every random number from one stream (`station/world.py:155`), so one extra action changes everything after it. This matters from step 2, when the player acts on the station.
- **The station remembers every action forever** (`station/world.py:210`). It is copied into every save. Keep the last few days, and refuse anything older.
- **Makers is on hold.** Its review found that a company can sell the same production line several times over by naming variants. It was being fixed when I read it. Until that passes review, use yard's hand-written parts, not a generated history.

Another workspace, `part-cast`, now holds 28 company profiles and private notes for the AIs that play them. It is outside this plan. It adds content for makers and agents, and no new owner of anything.

## The first version Kash could play (agreed)

Today's client and town, one player, with `methuselah/station` running underneath.

1. A new game also makes a station. It is run in for half a year first, so that Ceres opens in motion, and still opens on 14 August 2180.
2. Whenever the town's clock passes midnight, the station runs one day. Skipping twelve weeks costs about one second.
3. The town gets one event, `station_day`, and nothing else:

        day, station_rules_version,
        price_bps: {meal, bunk, water, power},     10000 means the same as on opening day
        pay_bps: {docks, yard, air, food},
        ship_calls, ships_turned_away, power_short_mwh, parts_days_left,
        openings: {docks, yard, air, food},
        news: [{kind, cause}]

4. The town multiplies its own prices and pay by those figures.
5. Fewer ships means fewer dock shifts at the Hiring Hall. A reactor fault, a missed cargo or a strike goes up on the docks board, and people nearby mention it.
6. `why` on a price gives the chain: noodles went up because the vats were short of power, because park 3 is down for eighteen days.

**The city does not yet feel what the player does.** Their wages and bowls stay in the town's own books. The client should say so in its notes.

**Swapping in a corrected station.** Only one file, `realm/station_feed.py`, reads the station, through `report()` and `events_since()`. The town never sees anything else. The feed is stored in the town's log, so replaying a town needs no station.

**It is done when** Kash can play ten days, notice something change at the docks, ask why, and get a true answer that can be traced back to the station. A station fault nobody told Kash about must reach the noodle counter within a day.

It waits for two things: station-core passing its independent review, and prices written into speech becoming blanks the game fills in (see the clashes above). Station-core's fixes for its first review are in, at 4844576, and the second review has not happened yet.

## The steps after it

Each step ends in something to play, and nothing starts before the one above it holds.

1. **One actor per command.** Take the single player out of the engine, and put page drawing in a separate process. Two people play the same town on one computer.
2. **The player joins the station's economy.** Their account and job move to the station. The town's accounts that can go below zero close.
3. **People from the crowd.** Folk replaces passers-by and the town's own life events. Craft replaces the town's skills and courses. Origins makes the opening.
4. **One book.** Finance takes over accounts, loans and shares from the station.
5. **Out of the door.** Voyages, claims and yard together: buy a wreck, fix it, fly to a nearby claim, sell ore. None of the three is much fun without the other two.
6. **Law and pages.** Civics, then ceresnet.
7. **Your own AI.** Agents comes after there is something worth its time and before strangers are let in, because strangers will bring one anyway.
8. **A test with 5,000 scripted players** for a week of game time. The target is 99 of 100 actions answered within a quarter of a second, and a midnight under five seconds.
9. **Strangers.** Accounts, moderation, backups restored for real, then invitations.
10. **The outside world moves.** Makers takes a slow yearly step with Ceres's real orders and prices.

## What to throw away

| What | When | Why |
|---|---|---|
| `methuselah/society`, 6,800 lines | now | Station-core replaces it. Move `tools/watch` to the station first, because it reads society |
| The station's 20 numbered people and its name lists | step 3 | Folk supplies people |
| The stand-in ledgers, and the station's own loans and share register | step 4 | One book |
| The town's `skills.py`, `courses.py`, `lives.py` and `passersby.py`, 5,800 lines | step 3 | Craft and folk. Keep what people say in `content/` |
| The town's `salvage.py`, 2,700 lines | step 5 | Yard and claims |
| Claim generation in voyages, the crowd in folk, loans and share lots in civics | at each one's join | Another package owns them |
| Rebuilding a world from its first event | step 1 | Nightly saves |
| The `belt-workshop-placeholder`, 630,000 invented jobs | after step 10 | Real shipbuilding, once yard and makers can carry it |

Keep the town's conversation, hidden-knowledge rules, places and written people. They are the best part of what exists, and no other package has them.

## Decisions for Kash

1. **How long does one written person belong to everyone?** I recommend one shared Wanjiru with limited hours. The alternative, a private copy for each player, breaks the rule that nothing you do is wasted.
2. **May a new player arrive at any time?** I recommend yes, with a ship arriving every day.
3. **Is 1 scrip about 1 US dollar of 2025?** I recommend yes, because the sourced numbers are mostly in dollars.
4. **How far is the climb from casual work to certified work?** Town jobs come to about 130 scrip for eight hours, and the station pays 225 to 305. For now this stays, read as a newcomer's pay against a certified worker's, since a bowl costs about 38 minutes at the counter and Kash wants the start to be tight. Decide the final level once the station models what a household really buys. No single certificate should multiply anybody's pay several times.
