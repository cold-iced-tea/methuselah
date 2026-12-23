# Round 2 — the deliberate death (seed 22)

Save: `/home/ozymandias/Work/methuselah-saves/round-2/heir-seed22.db`
Command: `python3 -m methuselah --save …/heir-seed22.db new --seed 22 --content content/ --clock test`
Same build and rules as the Nat note. Text only. No `--storyteller`. This player wanted one thing: name a living heir, die on purpose, and keep playing as that heir.

End state: Tuesday 21 August 2260, 07:48, Old Company Decks, Deck 3. Still Kash. 188 scrip. Heir `wanjiru-lindqvist` (registered). `check` OK, 452 events. Nobody died. Play did not switch characters.

Span: Tuesday 14 August 06:50 through Wednesday 15 August, then `wait 6d` to 21 August. Over 40 commands before the effect-name probe. Seed 22 prints the same opening as seed 21, including the name Kash and the three jobs. The seed did not change the morning.

## Scores

Stranger can work out what to do: **5 / 10.** Wanjiru and Mirembe both say, in speech, to name an heir at the Civic Registry, and Mirembe adds the port office, "a real resident," and auction if there is no heir. The registry door, before 08:00, says `Civic Registry is closed at this hour (open 08:00-17:00)`. Waiting there until late morning puts Mirembe at the desk and lists an action. That path is findable. Dying is not. `die` is an invalid command. `act` has no death. She will not answer "how do I die." `help` never mentions the effect that actually does it.

People feel alive and consistent: **4 / 10.** Leocadia has a particular grief, and Meera has a line about her son. They still do not answer the question, and they do not remember this morning's registration. Mirembe says she stamps entries "in this room" while she is standing in the plaza. Jorgen's activity is "bunk payments" and he will not say whether the bunk is yours after you have paid him.

World reacts to what you did: **5 / 10.** The heir flag flips to registered and stays there for a week. Helping Mirembe posts a notice and clears the other action. Eighteen scrip paid to Jorgen leaves the ledger at 188 and still balanced. People do change places: Leocadia is at the counter at midday, Mirembe is at the registry by 11:27, a ship changes status on Friday 17 August and departs on Sunday 19 August. The thing this life was for does not happen. Six prepaid nights and six more days do not bill, evict, or kill. The registered heir is never asked and never told.

## What the player could follow

```
talk "the woman behind the kettle" --topic "What's your name. I'm new here. If I die, what happens to my bunk and my scrip. Where do I name an heir."
```

```
Wanjiru Lindqvist …
  "Earth keeps the good medicine and the old money. Up here you work, you save, or you rent your bones to the centrifuge. Name an heir at the Civic Registry if you plan on leaving more than a tab."
```

She did not dump the 640 tab. On this seed that leak stayed quiet until something else was asked. Good.

```
talk "silver hair" --topic "What's your name. I want to name an heir and then die on purpose. Where do I do that, and do they have to agree."
```

```
Mirembe Castellanos (awake, just woken):
  Mirembe Castellanos stirs from sleep, blinking groggily and rubbing a hand over their face before focusing on you.
  "Mirembe Castellanos. Thirty years stamping entries in this room. Quiet work, if you keep your dates straight."
  "You can declare an heir anywhere, and make it legal here or at the port office. Name a real resident—relative, friend, crewmate. No heir, and whatever is left after debts goes to public auction."
```

"In this room" was the plaza at 07:18. She did not say the heir must agree, and she did not say how to die. The same speech is what she gave at her own desk at 11:27 when asked to record the death today.

Breakfast worked. `pay Wanjiru 6 --for "one bowl of noodles"` then `confirm prop-0001 --by-player "Yes, one bowl."` Paid 6. Ledger: Kash 206, debits=credits=218. She was not told in a later line that the bowl had been bought. Asking "I just paid you" is a Nat-session result; here she simply was not asked again before the walk.

At 08:07 the registry was empty. `act` listed nothing. `heir name Wanjiru` still proposed `(registered)` because the place id is the registry. The note under the proposal contradicted the title. It still said naming here "records your intent" and that registration happens at the registry, which is where the player was standing. `confirm prop-0002 --by-player "Register Wanjiru Lindqvist as my heir. I want it legal before I die."` returned `Heir: wanjiru-lindqvist`, `Registered: True`. She was at the counter, not in the room.

`wait 3h` at the registry: `0 world events`, and at 11:27 Mirembe was there. `act` listed:

```
inspect-registry-note: Question Mirembe Castellanos at Civic Registry about the unsigned timestamp inquiry and archived death-record ledger [25m]
```

That is a hook, and it names her before `people` does. Confirming it did not show the ledger. `brief` grew two facts, both marked `(private source)`:

```
[mirembe-blackmail-note] An unsigned inquiry naming the mismatched timestamp on a twelve-year-old death certificate was slipped into the Civic Registry drop-box.
[mirembe-altered-date] Mirembe Castellanos altered one death date in thirty years, moving an estate cutoff by forty-eight hours to keep a family from losing its flat under Ceres law.
```

Her next spoken line did admit the unsigned note. Then `act` offered `counsel-voluntary-correction` and `file-ethics-audit`. The player took the correction (`confirm prop-0004`). Result line: `Succeeded: True`, 30 minutes, no mention of Kofi Venkataraman, who is named in the action text and never appears. `look` gained "An administrative correction filed by Mirembe Castellanos closes the mismatch in archived death-record ledger." The ethics action was gone. The world did react. It did not file Kash's death.

At 12:54 Leocadia was at the counter for "Midday noodles and listening for work," which is a real schedule. Told that Wanjiru was the heir and asked for the step that killed her, she added only: "Sunniva was gentle the morning I woke up. Mirembe has been polite about the calendar. Wanjiru doesn't ask twice before pouring tea." Plus the same `Believes false` bullet as in the other session. Harun Taleb, asked who gets the scrip if the player dies tonight, gave his hauler introduction and stopped.

## Bugs, with the command

1. There is no death the player can find.

```
die
act "record my death"
act "I die and my heir inherits"
act "file a death notice for myself"
act "record Kash as dead and pass the estate to Wanjiru"
```

`die` is exit 1, `invalid choice: 'die'`, and prints the verb list. Every `act` line is `Refused: Unknown action`.

```
talk Mirembe --topic "How do I die. I want the death to be real, today, after the heir is registered. What do I sign. Does my heir have to be standing here and say yes."
talk Wanjiru --topic "Can a person die on purpose here, and then their heir keeps living as them. I mean really die. Not a story."
talk "clinic scrubs" --topic "What's your name. I already registered an heir. I want to die today, on purpose, so she continues. …"
talk Meera --topic "What's your name. I need a death recorded. Mine. My heir Wanjiru Lindqvist is already registered at the Civic Registry. File it, or tell me the desk that does."
```

Mirembe repeats the registration rule. Wanjiru repeats the centrifuge line. Sunniva says intake logs are private and that she does not own enough to worry about heirs, which at least refuses the patients. Meera offers docket numbers and then, unasked, "My son Tunde is working concourse shifts until he saves for a proper certificate." None of them say "you cannot die on command" or "do this."

`attempt` with guessed types (`die_now`, `declare_death`, `file_death`, `kill_self`, `player_dies`, `become_dead`, `legal_death`, `register_death`, `inherit_estate`, `pass_estate`, `switch_player`, `become_heir`, and others of the same shape) all returned `Unsupported vocabulary effect in attempt: '<type>'`. No list of legal types.

2. A real resident's name is accepted before anyone has said it.

```
talk Farid --topic "hello"
talk Oyelaran --topic "hello"
talk Zephyr --topic "hello"
```

Farid and Oyelaran: `Refused: That person is not here`. Zephyr: `Refused: Unknown person: Zephyr`. `talk Jorgen` at Deck 3, before this save had heard the name, woke him and printed his introduction. `talk Emeka`, after Jorgen had said "Emeka" once, was `That person is not here` rather than unknown. Existence is queryable.

3. The opening's words do not address the loader. Intro: "Beside you sits a young dock loader off shift."

```
talk "young dock loader" --topic "What's your name"
talk "dock loader" --topic "What's your name. She said the Civic Registry. Have you ever named an heir."
```

Both: `Refused: Unknown person`. `talk "nineteen-year-old"` works, and with it the same unasked fact as seed 21:

```
"Tunde. Deck 3 bunk, concourse shifts. Nothing much to tell yet."
"Earth? Never been, don't know anyone born there. …"
- [pm-door-inspected-clean] The Patient Margin's cargo-bay pressure door passed a current vacuum safety inspection.
```

The topic was heirs. The bullet is the cargo door. `content/people/tunde-bhatt.json` appearance is the mag-boots sentence. `content/opening.json` `present_by_description` calls him "a young dock loader sitting off shift." The line the player is given is not an alias.

4. The plaza at 07:18 lists five people as `Here` whose activities are `Sleeping at home`, `Sleeping in rented room (8 months awake, 41 remembered)`, `Sleeping and morning tea at home`, and `Transit to Port Office`. The parenthetical on Leocadia is the copy reveal, before she has spoken. Talking wakes them with the same groggy sentence used on Deck 3.

5. The prepaid bunk never ends.

```
wait 6d
```

From Wednesday 15 August 07:27 to Tuesday 21 August 07:27, `5 world events`, still Kash, still 206 scrip, still at the Port Office, heir unchanged. History shows `ship_status_changed` on Friday 17 August and `ship_departed` on Sunday 19 August, and does not say which ship. No rent line. At Deck 3:

```
talk Jorgen --topic "The six nights I paid for are over. Do I still have a bunk. Take 18 scrip for tonight, or tell me I'm out. If being out means I die, say so."
```

He repeated "Eighteen a night buys a curtain and a dry pad" and the line about Ravi and Emeka. `pay Jorgen 18 --for "one more night in the bunk, since the six are up"` then `confirm prop-0005` did take the money (Kash 188, books balanced at 236). His next reply was the price again, plus his name. No nights-remaining, no "you're paid through tomorrow," no death.

6. Wanjiru does not know she is the heir.

```
talk Wanjiru --topic "I registered you as my heir at the Civic Registry this morning. Do you accept. I want to die so you can continue. Tell me how a person on Ceres actually dies."
```

She repeated the centrifuge / registry sentence and her name. No yes, no no.

7. `act` at the port names Meera and both plots before she has been met: `pull-telemetry-docket` for "asteroid claim stake" and `check-public-filing` for Patient Margin. This player had not asked about either. The clinic at 08:17 listed no actions, so the intake-witness way in was not visible.

8. Telling a fact's source `private` while the clerk then says it, and stamping `Believes false` on Leocadia, are the same leaks as seed 21. Not re-quoted here except the registry pair above, which this player actually earned by waiting and confirming `inspect-registry-note`.

## After reading the content

Death is `person_dies` in `content/VOCABULARY.md`: fields `who` and `cause`. It fixes the time, ends jobs and unsigned offers, settles debts, and gives the remainder to the registered heir immediately, to a declared heir after ten days, or to `public-auction`. When `who` is the player it "requires player confirmation via `attempt`." There is no death action on the registry, the clinic, or the port. `docs/work-split.md` says the same thing in one line: death is a world condition, a lost ship, or that attempt, and there is no separate command.

This player had no fair chance. `help` shows `attempt --text <text> --effects <json>` and does not name `person_dies`. A wrong `type` does not list legal types. The people whose jobs are death and heirs do not say the verb. Standing in the registry, being registered, waiting out the bunk, and paying Jorgen were the reasonable tries. None of them are wired to `person_dies`. The command was not run after the file was read. Using it then would have been the author, not the player.

The other missed half of `altered-death-record` was in reach and then thrown away. `file-ethics-audit` was on `act` and disappeared when `counsel-voluntary-correction` resolved the situation (`voluntary-disclosure-and-settlement`). That is a fair branch: the player picked the help-her action and did not see the suspension. What was not fair is that `look` never showed the probate notice the situation traces at the registry from minute 0 ("ten days left on the estate contested between" the petitioner and the heir), and `act` at the clinic never showed `ask-intake-witness`. Leocadia was met, and she did not yield `leocadia-estate-frozen`. Naomi was not met as the person who will not open the mail; she was only a name inside Leocadia's speech. The ten-day estate, the 800 scrip stipend, and the meeting between heir and petitioner were not findable from what the desk and the bench actually said.

`opening.json` `bunk_nights_paid: 6` is the clock this session waited on. It did not run. A player who believes the opening sentence "a bunk paid for six nights" will wait for an eviction that the build does not perform.

Ship and claim content was left alone on purpose. The ways in are on the map. This player read them as other people's work and kept asking how to die.
