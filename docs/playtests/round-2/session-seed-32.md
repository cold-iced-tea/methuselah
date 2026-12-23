# Round 2, session 2 — returning player, seed 32

Persona: plays about an hour, stops, loses every note, and twelve game weeks later has only the save.

- Save: `/home/ozymandias/playtest-saves/round-2/seed32.db`
- Start: `python3 -m methuselah --save … new --seed 32 --content content/ --clock test`
- Text output. No `--storyteller`.
- First sitting: Tuesday 14 August 2260, 06:50 → 08:00, Deck 3, 206 scrip. Then `wait 12w` with no `--through`.
- Return: Tuesday 6 November, 08:00 → 09:23, Spinning Ward Clinic, still 206 scrip. About 90 commands across both sittings.
- On the return I did not open the first-hour log. The next questions came from what `look`, `people`, `job list`, `history`, and the notices printed. I did use the ring route I had learned on seed 31 to reach the clinic. This character had never walked it. The save never drew a map.

## Scores

**Can a stranger work out what to do? 3/10.** The first hour is the same clear opening as seed 31: a counter, three jobs, a bunk twelve minutes away. After twelve weeks the save will not say whether the bunk is still mine, will not narrate the eighteen world events, and answers "what happened?" with a name and a job title. The port-office notices do tell the story, if you think to walk there and if you believe them over the woman at the counter.

**Do the people feel alive and consistent? 3/10.** Dov, meeting someone he does not know, shuts the curtain and says to ask the berth. That was the one reply that knew what month it was. Wanjiru still has the ship leaving Friday. Meera still says the rig went quiet nineteen days ago. Daria still offers a berth for 28 August. Farid still calls the prospectus in good standing. The people are the August scripts, played in November.

**Does the world react to what you did? 5/10.** I did almost nothing in the first hour, and the world went on. The Patient Margin sailed, was posted lost, and the tab was written off. Other ships left. One arrived on 3 November. An audit flagged Kestrel-4 after escrow cleared. Farid cut a price. Those are real consequences of being absent. Then `job list` offers the lost ship and the August parcel, `job take` on the ship says `lost`, and the parcel can be accepted, refused as late, quit, and offered again.

Quit signals: I asked what I had missed, got a repeated introduction, and asked again in plainer words. Same introduction. That is the "repeat a line because the situation did not change" signal, on the first real question of the return.

## First hour (before the notes were discarded)

I looked, learned Wanjiru's name, failed to address "the wiry kid in mag-boots," then succeeded with "wiry nineteen-year-old." Tunde is thinking of signing the ship the port file calls clean. The fact line names the Patient Margin. Amara carries parcels and does not break seals. I paid 6 for noodles (212 → 206). Wanjiru repeated the three jobs and added that tea is 2 and a Deck 3 bunk is 18, already paid ahead. Tunde still would not say the ship's name in speech.

I walked to Berth 14 (06:58). A grey-haired man was asleep aboard. Ines said the general-hand berth is open and to speak to the captain, who was the sleeper, so I did not wake him. Teo gave his name and nothing else. I walked back through the counter to Deck 3 (07:18). Three men were asleep. I did not wake them. `look` describes the pods and never says which one is mine. I waited until 08:00 and stopped.

```
ledger
Ledger balanced=True (debits=218, credits=218)
  kash                                    206 scrip
```

No line says the 6 scrip was a bowl. A later self cannot reconstruct breakfast from the ledger.

## The return

`wait 12w` printed one sentence: time advanced to Tuesday 6 November, 08:00, 18 world events. It did not say what they were.

`look` put me in the same bunk room. The known-places list that this room printed on 14 August was gone. Three men were awake. `people` does not list anyone I met in August unless they are in the room, so Wanjiru, Tunde, Ines, and Teo were not recoverable from that command. `promise list` was empty. `act` was empty. `job list` still offered the counter shift, the clinic parcel due Tuesday 14 August 09:00, and four ship berths including Patient Margin.

`history` is an event log. The only sentences a returning player can use are place ids and these tags: `ship_status_changed` on 17 August, `ship_departed` on 19, 24, and 28 August, another status change and a port trace on 16 October, a counter trace on 23 October, `ship_arrived` on 3 November. No ship name. No outcome.

I asked the room.

```
talk "stocky older man" --topic "I've been away and I lost my notes. is one of these bunks still mine, and do I owe rent?"
Jorgen Maki …
  "Eighteen a night buys a curtain and a dry pad. Ravi's up nights adding receipts, Emeka's working twice as hard as any man ought to for one machine."
```

Asked again for a yes or no. He added his own introduction and still did not answer. Six paid nights from 14 August do not survive as a fact anyone will state.

```
talk "anxious man" --topic "you look worried. what happened while I was gone?"
Ravi Deshmukh …
  "Ravi Deshmukh. Small claim-holder trying to sell a clean slice of Kestrel-4 before the calendar eats me alive."
```

Asked what the calendar does to him. The same sentence.

```
talk "lean man" --topic "… what did I miss on this deck?"
Dov Amadi …
  "Dov. Fifty years of dock straps and cargo bays. Between berths right now, sitting quiet on Deck 3."

talk Dov --topic "which ship were you on, and why are you between berths?"
  "(His hand eases the bunk curtain half shut.) "I don't know you. If you're asking about the south arm, go ask the berth.""
```

That second line is the best writing in the return. It is also a hook with no number on it. The job list is what sent me to Berth 14.

At the counter, three notices contradict each other and the speaker.

```
Notices:
  - The credit slate at Wanjiru's Counter shows an unpaid 640 scrip crew tab tied to Patient Margin.
  - Ines Barrow and Teo eat on credit at Wanjiru's Counter; someone mutters 'it held last time'.
  - Wanjiru Lindqvist wrote off the unpaid Patient Margin crew tab after the ship was posted lost.

talk Wanjiru --topic "… your board says the Patient Margin was posted lost and you wrote off their tab, but it also still says they owe 640. which is true …"
  "She's tied up at Berth 14, leaves Friday if she fills her last spot. I carry their crew tab on my slate—640 unpaid—so take my advice knowing I only see that money if the ship sails."
  - [pm-crew-tab-unpaid] The Patient Margin crew owes Wanjiru Lindqvist 640 scrip …
```

`why` dates that fact to this morning, told by her. Berth 14 was empty. No ship line. No notice. No people.

```
job take patient-margin-general-hand
Refused: Patient Margin is not berthed and cannot take new hands (status: lost)
```

`job list` kept offering it. The refusal is the first command that says `lost` in a single word. Wanjiru, the notices, and the board do not agree with it or with each other.

The August parcel could still be taken. The proposal did not repeat the due date.

```
job take clinic-parcel
Proposal prop-0002: Take job 'Parcel delivery to Spinning Ward Clinic' (15 scrip, 2h)
…
confirm prop-0002
Confirmed prop-0002 at Tuesday 6 November, 08:20.
```

`job list` then showed it active, due Tuesday 14 August, 09:00.

Amara, asked what happened to the ship and which way the clinic was, returned a status card and no directions.

```
talk Amara --topic "I've been away. what happened to the Patient Margin, and which way is the spinning ward clinic?"
  Role: Dockside courier | Doing: Running parcels between the berths and offices | At Docks Concourse (open 00:00-24:00)
```

The port office is where the twelve weeks become readable.

```
Notices:
  - A public telemetry log … shows automated extraction rig stopped reporting nineteen days ago.
  - Patient Margin cleared Berth 14 outward bound; no vacuum re-inspection was filed.
  - Quarterly audit at Port Office flagged the dead automated extraction rig on asteroid claim stake two days after escrow cleared.
  - Notice at Port Office lists Patient Margin as overdue and presumed lost; the inner cargo-bay pressure door seal was never re-tested in vacuum.
```

Tomas told me to pull the docket if I wanted a date. `act` listed nothing. `act "pull the Patient Margin docket"` was `Unknown action`. Asked again, he introduced himself as the junior inspection desk. Meera, asked whether "nineteen days" was still right in November, said it was, and attached the fact with that frozen phrase.

At the claims exchange the prospectus notice is still the vague one, plus "Farid Mensah lowered the asking price." Farid told me the beacon and filing are in good standing, and, because I asked plainly, that the rock leaves the defence envelope in twelve years. He did not mention a closed escrow. Naomi said files stay closed until closing day and would not say whether that day had passed. Ravi was not on the floor.

North berths on 6 November: Iron Lantern, Second Thought, and Veridian Loop are tied up. Cinnabar Express and Salt Ledger are not. Nobody I asked would say the Patient Margin was lost. Daria offered a cargo-hand berth "for the 28 August turn." `job take veridian-loop-cargo-hand` proposed it anyway (1,100 scrip, 1,512 hours). I declined.

At the clinic, speech did not deliver the late parcel and did not say it was late. She still told me to leave it at intake. The work command told the truth, and quitting put the dead job back on the board.

```
job work clinic-parcel
Refused: Delivery deadline (2260-08-14T09:00:00Z) has already passed

talk Sunniva --topic "I have a parcel from the noodle counter for the clinic."
  "If you're bringing a supply parcel down from Wanjiru's counter, leave it right at intake. Keep it upright—there's glass in those sleeves."

job quit clinic-parcel
Quit job clinic-parcel at Tuesday 6 November, 09:23.
```

The following `job list` has `clinic-parcel` under Open jobs again, still due 14 August.

## After reading the content

The lost-ship notices match `lost-in-transit` in `leaking-cargo-seal`: she cleared the berth with no vacuum re-test, was posted overdue, and Wanjiru writes the tab off. The audit notice matches `sale-closes-before-audit` on the claim. The price cut matches `broker-cuts-asking-price`. The three departures and the 3 November arrival are the other carriers doing their timetables. A player who reads the port board has a fair account of the ship. A player who asks the people, reads `history`, or trusts `job list` does not.

What the return cannot recover, and did not get a fair shot at:

- Whether the bunk was still paid. Jorgen minds "bunk payments" and will not say. Nothing in `ledger` or `look` says the six nights ended.
- The silence clause, the recording, and why Dov left. He will not tell a stranger, and there is no `act` on Deck 3. The content's way in is `talk-former-hand`, which only exists before the player already knows the leak. A player who was gone for twelve weeks never learned the leak, so that action should have been the door. It was not listed. His spoken brush-off is all I got. That is in character and also a dead end.
- A date for the loss, or the crew's names. Tomas points at a docket the command list cannot pull. Ines and Teo are names on a counter notice ("eat on credit") and nowhere I could find them.
- That "nineteen days" is a string baked into the telemetry trace at `when: 0m`, not a clock. Meera repeating it in November is the content doing what it was written to do. It is not a fair report of the calendar.
- The August parcel remaining takeable. Nothing in the job content expires it when the due instant passes. `job work` knows the deadline. `job take` and `job list` do not. Quitting relists it. I had a fair chance to notice the date on `job list` and refuse. I took it because the confirm text dropped the date. That is on the proposal, not on my notes.

The first hour was a fair, small session. The return is fair only at the notice board in the port office. Everywhere else the save argues with itself.
