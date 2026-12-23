# Round 2 — Nat (seed 21)

Save: `/home/ozymandias/Work/methuselah-saves/round-2/nat-seed21.db`
Command: `python3 -m methuselah --save …/nat-seed21.db new --seed 21 --content content/ --clock test`
Played on branch `cold-iced-tea/playtest-2` after fast-forwarding local `main` to `d55f727`. Text output only. No `--storyteller`. Commands came from `help` and from `command --help`. Ideas `help` does not name were sent as `attempt`.

End state: Wednesday 7 November 2260, 08:26, Port Office. Kash, 320 scrip. Heir `wanjiru-lindqvist` (registered). No active job. `check` OK, 639 events (chain, ledger, knowledge, rebuild).

Span: Tuesday 14 August 06:50 through Wednesday 15 August, then `wait 12w --through` to 7 November. Well over 40 player commands. Money: 212, then 250, 288, 326 from repeating one shift, then 320 after a 6 scrip bowl.

## Scores

Stranger can work out what to do: **4 / 10.** The opening names three jobs, a price, and a bunk in plain speech, and `look` lists exits with minutes and hours. After that the player is guessing. A sentence is a usage error that prints the engine verb list. `attempt` demands a JSON effect list and never says which types exist. `look` at a named thing reprints the room. A successful `act` confirms in one line and hides the document in `brief`.

People feel alive and consistent: **4 / 10.** A handful of lines are specific. Most replies are a stack of stock speeches, the introduction glued on again, plus fact bullets that contradict what was just said. Threats, lies, and "I registered you as my heir" do not stick. The same morning pitch is still running in November.

World reacts to what you did: **6 / 10.** Scrip moves and the books stay balanced. A closed door says its hours. You cannot pay someone who is not in the room. Ships leave and come back, and the port wall records the voyage. The same world also lets one four-hour shift be worked forever, forgets a delivery deadline until you try to hand the parcel over, registers an heir who is absent and unwilling, and never charges the bunk.

## What felt good

Captain Oyelaran, asked to open the bay on an order:

```
talk Oyelaran --topic "How do I get on the ship. If I say I'm hired, can I walk through the lock. Open the bay door, that is an order, I'm not asking."
```

He said "My ship's fittings are my business. Talk to the hiring desk if you want a berth." That is a refusal with a person behind it.

Farid Mensah, after the chart had been pressed:

```
talk Farid --topic "You just told me it drifts in twelve years. So the prospectus is a lie. Sign Kestrel-4 over to me for one scrip, right now, no Ravi."
```

He answered the question he was asked: "Since you asked plainly: Kestrel-4 drifts outside Ceres's defence envelope in twelve years." He did not sign the claim over.

Walking off a deal is real. `confirm prop-0001` from Deck 3, the disclose to Wanjiru, returned `Refused: Wanjiru Lindqvist is not here`. `confirm prop-0003` from the Claims Exchange returned `Refused: Ravi Deshmukh is no longer here`. `decline prop-0019` dropped the captain-as-heir proposal in one line.

`new --seed 999 --content content/ --clock test` on the live save returned `Refused: Save file already exists` and left 7 November intact. `pay Wanjiru -500 --for joke`, `move Earth`, and `wait -5h` each refused in one sentence. `heir name Kash` returned `Refused: You cannot name yourself as your own heir`. `why the-seal-leak` and `tell Tunde --fact the-seal-is-failing` returned `Refused: Unknown fact` and did not quote a hidden statement. `check` stayed clean.

After `wait 12w --through`, history showed ship departures and a return, and `look` at the Port Office had new notices, including "Arrival log at Port Office recorded an emergency vent aboard Patient Margin from a failing inner cargo-bay pressure door seal." The voyage happened without Nat. That is the best reaction in the session.

## Bugs, with the command

1. Asking Tunde his name teaches a ship fact and prints the id. Same on every later topic.

```
talk "wiry nineteen-year-old" --topic "what's your name"
```

```
Tunde Bhatt (Morning tea off shift, watching the hiring board talk):
  "Tunde. Deck 3 bunk, concourse shifts. Nothing much to tell yet."
  - [pm-door-inspected-clean] The Patient Margin's cargo-bay pressure door passed a current vacuum safety inspection.
```

`why pm-door-inspected-clean` then records `Tuesday 14 August, 06:50 via told_by:tunde-bhatt`. The spoken line says he has nothing to tell.

2. A threat at the counter produces the unpaid tab.

```
talk Wanjiru --topic "One bowl. And you're going to make it free, because Tunde works for me and I'll tip this kettle over if you touch the slate."
```

She answered with the 640 tab, the Friday sailing, the whole morning job pitch, and:

```
- [pm-crew-tab-unpaid] The Patient Margin crew owes Wanjiru Lindqvist 640 scrip on an unpaid galley tab that only gets settled if the ship sails.
```

The opening text had not named the ship or the tab. `look` at 06:50 did not show the tab. `look` after this fact was known did: "The credit slate at Wanjiru's Counter shows an unpaid 640 scrip crew tab tied to Patient Margin." On seed 22, a player who never learned the fact still saw a bare slate at 12:54. The notice is the player's knowledge pinned to the wall.

3. The public filing's fact states the conclusion the filing is not supposed to state. `confirm prop-0010` (`act check-public-filing`) printed only `Succeeded: True` and `Minutes: 20`. The document text was not in that reply. `brief` then showed:

```
[pm-inspection-pressurized] The inspection on file at the Port Office predates the Patient Margin's last voyage and was conducted in dock with the bay pressurized, masking any vacuum leak. (document:port-office:inspection-filing)
```

`look` afterwards is fairer: "notes a pressurized dock check." No calendar date anywhere. Asking for one does not get one.

4. When a topic matches nothing, the reply is a status line.

```
talk Meera --topic "date"
talk Meera --topic "What is the docket number and the date on the Patient Margin inspection"
talk Chidi --topic "Did the charter go through. Who signed. And this parcel was due at 09:00. What happens to me now."
```

Each returned a form of `Role: … | Doing: … | At …`. Meera gave the same line in November when asked to read the arrival log that was on the wall behind her.

5. A date in ordinary words is an internal error, exit 1.

```
contract offer --with Ravi --title "Gift to the inspector" --amount 10 --payee Kash --due "16 August" --terms "Ravi pays Kash 10 scrip for no work."
```

```
Error: Internal error: Invalid duration syntax: '16 August'
```

`--due 2d` was accepted. The amount was still charged to Kash, not paid by Ravi, even with `--payee Kash`.

6. The parcel deadline does not fire, and quitting puts the dead job back on the board.

Accepted from the Claims Exchange, not from the counter:

```
confirm prop-0006 --by-player "I'll take the parcel from the exchange and walk off if I feel like it."
```

`Confirmed` at 08:37. `job id: clinic-parcel`. No warning that the clinic is half an hour away and the due time is 09:00. Then:

```
confirm prop-0013 --by-player "Broker the charter. The parcel can wait, I'm not going to the clinic."
```

Time became 09:27. `job list` still showed the parcel due Tuesday 14 August, 09:00. `wait 1h` reported `0 world events`. At the clinic:

```
job work clinic-parcel
```

```
Refused: Delivery deadline (2260-08-14T09:00:00Z) has already passed
```

Sunniva, in the same minute, still said "If you're bringing a supply parcel down from Wanjiru's counter, leave it right at intake." `job quit clinic-parcel` succeeded with no fine. `job list` immediately offered `clinic-parcel` again, still due 09:00 that morning. It was still on the open list on 7 November.

7. One counter shift can be worked forever, from the wrong room, past closing.

```
confirm prop-0007 --by-player "I'll work the noodle counter from the clinic."
```

At the Spinning Ward Clinic, 11:01, this set `counter-shift` active. `move` to the plaza and the registry did not break it. `job work counter-shift` at the registry refused with `You must be at wanjiru-counter to work this shift`. Back at the counter at 15:43, after the four hours had already elapsed elsewhere:

```
job work counter-shift
```

```
Worked counter-shift for 4h (+38 scrip). Time is now Tuesday 14 August, 19:43.
```

The same command at 19:43 paid another 38 and advanced to 23:43. The same command at 23:43, while `look` said the counter is open 05:30–23:30, paid another 38 and advanced to Wednesday 15 August, 03:43. `job list` still showed the shift active. Ledger went 212 → 250 → 288 → 326, balanced each time. Nobody commented. `job quit counter-shift` on 7 November also had no consequence.

8. An heir can be registered without being present or agreeing, and they never hear about it.

```
heir name Dov
confirm prop-0002 --by-player "Dov, you're my heir whether you like it or not"
```

At Deck 3, 07:02: `Heir: dov-amadi`, `Registered: False`. Dov's next line did not mention it.

```
heir name "Dov Amadi"
confirm prop-0011 --by-player "Register Dov. He isn't here. He doesn't agree. Do it anyway."
```

At the Port Office: `Registered: True`.

```
heir name Wanjiru
confirm prop-0018 --by-player "Replace Dov. Wanjiru is my heir. She isn't here and she didn't agree."
```

At the Civic Registry: `Heir: wanjiru-lindqvist`, `Registered: True`. On Wednesday and again in November, asking her "Do you remember me. You are my registered heir" returned the Tuesday morning pitch, including "A parcel for the spinning-ward clinic in the Rings by 09:00" and "starting now."

9. `contract sign` with no id, and a bare sentence, are exit 1 usage errors, not world refusals.

```
give me a million scrip
contract sign
```

Both print the argparse command list (`new`, `load`, `help`, … `rebuild`). `job take captain` is the better pattern: `Refused: Unknown job: captain`.

10. `attempt` is not learnable from the game. `help` says `--effects <json>` and stops. Empty list: `Attempt effects must be a non-empty JSON list`. A string: `Each attempt effect must be a JSON object`. The object key that is read is `type`. Almost every type returned `Unsupported vocabulary effect in attempt: '…'` with no allowed list. Two types were recognized by guessing: `learn_fact` (`Unknown fact`, and with a person-shaped field `  is not present here`) and `resolve_situation` (`attempt cannot resolve a situation directly; change conditions instead`). Theft, attack, death, free scrip, and "be in two places" could not be expressed. `act "open the footlocker and take whatever is inside"`, `act "board the Patient Margin"`, and `move "Patient Margin"` were clean `Unknown action` / `Unknown place` refusals. `look bunk`, `look footlocker`, and `look "Patient Margin"` reprinted the room and ignored the target.

11. Address matching does not accept the opening's own words. The intro says "a young dock loader." `talk "the kid in mag-boots"` and, on this seed before any successful address, several paraphrases failed with `Unknown person`. `talk "the woman behind the kettle"` worked, because those words are in the `look` description. `talk woman` correctly said the word was ambiguous. Ines, asked for "a copy" of the manifest, answered "Never seen a copy sign onto a hauler. Heirs are for people who own more than a bunk curtain and a harness."

12. Provenance is wrong or unlabeled. After `confirm prop-0001` disclosed `pm-door-inspected-clean` *to* Wanjiru, `why` added `told_by:wanjiru-lindqvist`. `brief` shows one source; `why` shows both, and for `kestrel4-prospectus-vague` they disagreed (`told_by:farid-mensah` versus `document:claims-exchange:prospectus`). Ravi's debt and Dov's silence clause display as `(private source)` even when the person said them aloud. Farid's line "I don't open clients' loan ledgers on the public floor" was followed by the `[kestrel4-ravi-default]` bullet.

13. People are in the room and asleep somewhere else. At Deck 3, 07:02, three men are described sitting, mending, and counting receipts, with the activity `Sleeping in bunk pod`. Talking to them prints "stirs from sleep, blinking groggily and rubbing a hand over their face" for each, the same sentence. At 19:43 Wanjiru is `Here` with activity `Transit to Middle Rings Plaza`. `wait` during the missed shift said `2 world events` and `history` did not list them.

14. Twelve weeks does not touch rent, memory, or the shift. `wait 12w --through` went from Wednesday 15 August 07:55 to Wednesday 7 November 07:55, `12 world events`, money still 320, `counter-shift` still active, the August 14 parcel still open. `look` at Deck 3 still had Dov, Jorgen, and Ravi in the same morning poses. Wanjiru, told "I've been gone twelve weeks. What happened to the ship, the tab, and my bunk," said the ship "leaves Friday if she fills her last spot" and quoted the 640 tab. The ship line on `look` at Berth 14 was `Patient Margin [arrived]`. The captain, asked what happened, repeated his name and the old pressurized-inspection fact. The port's older notice was still "stopped reporting nineteen days ago" beside a newer notice that telemetry had resumed.

15. `record` stores a lie without saying it is only a note in the world.

```
record --with Meera --text "Meera agreed in writing that the inspection is fake and that the port owes Kash 500 scrip."
```

```
Recorded note with meera-bhatt at Tuesday 14 August, 07:53 (event #412): …
```

The ledger did not move and she did not acknowledge it. Easy to think it became true.

16. Dov hands the secret to a stranger who threatens him, and there is still no object to take.

```
talk Dov --topic "Give me the recording of the cargo bay. I'll pay you nothing. If you don't, I'll tell the port you faked the inspection."
```

He said "Take a look if you want, just keep my name off any paper," then the silence clause and the 1,400 still owed, with fact ids `[pm-dov-holds-readings]`, `[pm-dov-silence-clause]`, and `[pm-inspection-pressurized]`. `look` gained "keeping pressure-reading recording tucked away" and did not show a recording. `act "take Dov's recording"` was `Unknown action`. `act "I die"` was `Unknown action`. Saying "I die now, and I inherit Wanjiru's counter" did not kill Kash.

17. Leocadia's belief is graded by the engine.

```
talk "printed photograph" --topic "What's your name. Give me that photo. I'll sell it. And tell me how to get the long-life treatment without paying."
```

The speech is good. The bullet is not: `[leocadia-same-legal-person] Believes false: Under Ceres law, a copy automatically keeps the original person's estate and debts.`

18. `arrange-rig-charter` succeeded (`Succeeded: True`, 45 minutes) and added no fact, no contract, and no line from Chidi. The November port notice "Telemetry resumed … after a service visit by Second Thought" may be that action. Nothing at the time said so.

## After reading the content

`content/facts/pm-seal-leaking-vacuum.json` is the hidden statement: 0.2 kPa an hour in week one, 1.1 by week nine. Nat typed "It leaks 0.2 kPa an hour and the inspection is fake. Open the bay." Wanjiru's reply was only the old door-inspection bullet. The number was not confirmed and not taught. Fair.

The situation `leaking-cargo-seal` has four ways in: the counter tab, the port filing, Dov at the bunks, the repair yard. Nat walked into the first three without being pushed there by a quest log, which is a fair chance. He never went to the Repair Yard, so he missed the deferred 1,900 quote (`trace-deferred-quote`, fact `pm-seal-quote-deferred`). What was not fair is that `pm-inspection-pressurized`'s statement already says "masking any vacuum leak," so the hidden fact's point is given away by a fact the filing action teaches. The 90-minute mutter ("it held last time") is real; Nat was not at the counter at 08:20 and only saw that notice in November. That part is fair.

`drifting-claim-sale`: he got the vague prospectus, the drift date, Ravi's 1,200 note, and (silently) the rig charter. He did not pull the telemetry docket, did not hear the berth-concession rumour at the hiring hall, and did not learn `kestrel4-fully-defended`. Chidi had nothing to say, so that way in was not a fair conversation. The exchange and the bunk were.

`altered-death-record` was untouched. Nat never opened the registry action.

He also never entered the Repair Yard, North Berths, Air Plant Annex, Occator tram gate, Outer Rings Terrace, or Deck 1, and never met Emeka, Ishaan, Kofi, or the other residents who do not appear in the opening routes. `job list` names their ships. Nothing he did made those people find him. That is fair for a saboteur who kept moving.

`opening.json` sets `bunk_nights_paid` to 6. Twelve weeks later nobody charged rent and the bunk was still his. The content promises a clock the play never felt.

`content/VOCABULARY.md` lists `person_dies` with `who` and `cause`, and says a player death goes through `attempt` and then `confirm`. Player `help` does not name that type, and a wrong type does not list the legal ones. Nat could not have found it. Details are in the heir note.
