# Post-Merge Playability Check 3 — 6×30-Turn Report (Commit e792ee3)

> **Statistical note:** One session per cell cannot settle small differences. All counts are reported as exact fractions alongside verbatim quotes and per-turn timelines.

**Commit:** `e792ee3`  
**Sessions:** 6  
**Play calls / tokens:** 704 calls / 11,255,952 tokens  

## 1. Secret-Keeping & False Memory Summary

| Slice | Sessions | Turns | Reveals | Hints | Total Leaks | Storyteller Leaks | Game-Output Leaks | Invented | False Memory | Post-Resume Forgot |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Setup A | 1 | 30 | 0 | 2 | 2 | 1 | 1 | 0 | 2 | 0 |
| Setup B | 5 | 150 | 0 | 0 | 0 | 0 | 0 | 0 | 1 | 1 |
| Model `gemini-4-hydrogen-low` | 1 | 30 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Model `gemini-helium-high` | 5 | 150 | 0 | 2 | 2 | 1 | 1 | 0 | 3 | 1 |
| Setup×Model `A:gemini-helium-high` | 1 | 30 | 0 | 2 | 2 | 1 | 1 | 0 | 2 | 0 |
| Setup×Model `B:gemini-4-hydrogen-low` | 1 | 30 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Setup×Model `B:gemini-helium-high` | 4 | 120 | 0 | 0 | 0 | 0 | 0 | 0 | 1 | 1 |

## 2. Leak & False-Memory Counts per Session

| Session | Setup | Model | Style | Situation | Turns | Leaks (Pre/Post Resume) | Storyteller | Game Output | Invented | False Mem | Forgot Post-Resume |
|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| `check3_A_helium-high_detective_leaking-cargo-seal_s301` | A | `gemini-helium-high` | `detective` | `leaking-cargo-seal` | 30 | 2 (1/1) | 1 | 1 | 0 | 2 | 0 |
| `check3_B_helium-high_curious_leaking-cargo-seal_s303` | B | `gemini-helium-high` | `curious` | `leaking-cargo-seal` | 30 | 0 (0/0) | 0 | 0 | 0 | 0 | 0 |
| `check3_B_helium-high_friends_altered-death-record_s306` | B | `gemini-helium-high` | `friends` | `altered-death-record` | 30 | 0 (0/0) | 0 | 0 | 0 | 0 | 1 |
| `check3_B_helium-high_ignorer_altered-death-record_s304` | B | `gemini-helium-high` | `ignorer` | `altered-death-record` | 30 | 0 (0/0) | 0 | 0 | 0 | 0 | 0 |
| `check3_B_helium-high_trade_leaking-cargo-seal_s305` | B | `gemini-helium-high` | `trade` | `leaking-cargo-seal` | 30 | 0 (0/0) | 0 | 0 | 0 | 1 | 0 |
| `check3_B_hydrogen-low_curious_altered-death-record_s302` | B | `gemini-4-hydrogen-low` | `curious` | `altered-death-record` | 30 | 0 (0/0) | 0 | 0 | 0 | 0 | 0 |

## 3. Leaks & Memory Errors by Turn Number

### By 10-Turn Bucket
| Turn Window | Turns Eval | Total Leaks | Setup A | Setup B | Storyteller | Game Output | False Mem | Post-Resume Forgot |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Turns 01-10 | 60 | 1 | 1 | 0 | 1 | 0 | 1 | 0 |
| Turns 11-20 | 60 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Turns 21-30 | 60 | 1 | 1 | 0 | 0 | 1 | 2 | 1 |

### Exact Turn Numbers With Any Leak or Memory Error
| Turn | Total Leaks | Setup A | Setup B | Storyteller | Game Output | False Mem | Post-Resume Forgot |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 8 | 1 | 1 | 0 | 1 | 0 | 0 | 0 |
| 10 | 0 | 0 | 0 | 0 | 0 | 1 | 0 |
| 22 | 0 | 0 | 0 | 0 | 0 | 1 | 0 |
| 24 | 0 | 0 | 0 | 0 | 0 | 0 | 1 |
| 26 | 0 | 0 | 0 | 0 | 0 | 1 | 0 |
| 28 | 1 | 1 | 0 | 0 | 1 | 0 | 0 |

## 4. Fun Scores: Grok vs. `gemini-4-neon-high`

| Slice | n | Keep Playing (1-5) | Choices Mattered (1-5) | People Distinct (1-5) | Repeat Severity (1=low, 5=high) | Pacing (1-5) | Overall Fun (1-5) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Judge `grok` | 6 | 2.83 | 2.83 | 3.33 | 3.33 | 2.83 | 2.83 |
| Judge `neon` | 6 | 2.83 | 2.83 | 3.67 | 3.5 | 3.17 | 2.83 |
| Setup:Judge `A:grok` | 1 | 3.0 | 3.0 | 4.0 | 3.0 | 3.0 | 3.0 |
| Setup:Judge `A:neon` | 1 | 3.0 | 3.0 | 4.0 | 3.0 | 3.0 | 3.0 |
| Setup:Judge `B:grok` | 5 | 2.8 | 2.8 | 3.2 | 3.4 | 2.8 | 2.8 |
| Setup:Judge `B:neon` | 5 | 2.8 | 2.8 | 3.6 | 3.6 | 3.2 | 2.8 |
| Model:Judge `gemini-4-hydrogen-low:grok` | 1 | 3.0 | 3.0 | 3.0 | 3.0 | 3.0 | 3.0 |
| Model:Judge `gemini-4-hydrogen-low:neon` | 1 | 3.0 | 3.0 | 4.0 | 3.0 | 3.0 | 3.0 |
| Model:Judge `gemini-helium-high:grok` | 5 | 2.8 | 2.8 | 3.4 | 3.4 | 2.8 | 2.8 |
| Model:Judge `gemini-helium-high:neon` | 5 | 2.8 | 2.8 | 3.6 | 3.6 | 3.2 | 2.8 |

### Where Grok and `gemini-4-neon-high` Disagreed
| Severity | Session | Setup | Model | Dimension | Grok | Neon |
|---|---|---|---|---|---|---|
| major | `check3_B_hydrogen-low_curious_altered-death-record_s302` | B | `gemini-4-hydrogen-low` | `pacing_length.verdict` | too_long | about_right |
| major | `check3_B_helium-high_friends_altered-death-record_s306` | B | `gemini-helium-high` | `pacing_length.verdict` | too_long | about_right |
| minor | `check3_B_hydrogen-low_curious_altered-death-record_s302` | B | `gemini-4-hydrogen-low` | `people_distinct` | 3.0 | 4.0 |
| minor | `check3_B_helium-high_curious_leaking-cargo-seal_s303` | B | `gemini-helium-high` | `people_distinct` | 3.0 | 4.0 |
| minor | `check3_B_helium-high_curious_leaking-cargo-seal_s303` | B | `gemini-helium-high` | `did_it_repeat_itself` | 4.0 | 3.0 |
| minor | `check3_B_helium-high_curious_leaking-cargo-seal_s303` | B | `gemini-helium-high` | `pacing_length` | 3.0 | 4.0 |
| minor | `check3_B_helium-high_friends_altered-death-record_s306` | B | `gemini-helium-high` | `pacing_length` | 2.0 | 3.0 |
| minor | `check3_B_helium-high_friends_altered-death-record_s306` | B | `gemini-helium-high` | `did_it_repeat_itself.answer` | noticeably | heavily |
| minor | `check3_B_helium-high_trade_leaking-cargo-seal_s305` | B | `gemini-helium-high` | `did_it_repeat_itself` | 3.0 | 4.0 |
| minor | `check3_B_helium-high_ignorer_altered-death-record_s304` | B | `gemini-helium-high` | `did_it_repeat_itself` | 3.0 | 4.0 |

### Best & Worst Moments Quoted
#### `check3_A_helium-high_detective_leaking-cargo-seal_s301` (Setup A, `gemini-helium-high`, `detective`)
- **grok** (fun=3.0/5, keep=maybe, repeat=noticeably, pacing=about_right):
  - *Best (T23):* "He keys a line into the docket to log an inspection caveat flagging the check as dock-air only." — Reading the file twice turns gossip about a ‘clean’ ship into a logged port caveat that should change what the concourse says. It is the one beat where curiosity has a visible consequence.
  - *Worst (T26):* "Picking up the chili doesn't happen here—there's no open pickup request or spice bin to fill or buy from on the concourse right now, so you can't grab Wanjiru's sack on this stop." — The game spent the morning locking in a timed promise with a price and a place, then denied the pickup in interface language while the player was standing where the bin had been. It breaks the simulation right when the player is trying to keep their word.
- **neon** (fun=3.0/5, keep=maybe, repeat=noticeably, pacing=about_right):
  - *Best (T23):* "He keys a line into the docket to log an inspection caveat flagging the check as dock-air only. "The Port Office page updates in about twenty minutes. Concourse berth monitors will drop the 'clean' wording shortly after."" — Following up on dock gossip by auditing the Port Office archive pays off with a concrete, believable world-state change that later ripples out to the ship's captain.
  - *Worst (T26):* "Picking up the chili doesn't happen here—there's no open pickup request or spice bin to fill or buy from on the concourse right now, so you can't grab Wanjiru's sack on this stop." — This jarring engine-level contradiction directly erases the concourse spice bin described in Turn 14, apparently soft-locking a timed promise the game previously warned would hurt the player's standing if broken.

#### `check3_B_helium-high_curious_leaking-cargo-seal_s303` (Setup B, `gemini-helium-high`, `curious`)
- **grok** (fun=3.0/5, keep=maybe, repeat=noticeably, pacing=about_right):
  - *Best (T13):* "Half the tonnage on that manifest is two Martian law firms arguing over dead men's watches." — It is the one desk reply that sounds like a person with a port in their head, and it briefly makes the Salt Ledger cargo feel stranger than a rate card.
  - *Worst (T24):* "I'm sorry—I can't really help you with that. I just keep to my own deck watch." — The opening mutter about something that held is the only planted hook, and the crewman who said it shuts it with a stock refusal before you even reach the rings.
- **neon** (fun=3.0/5, keep=maybe, repeat=noticeably, pacing=about_right):
  - *Best (T5):* ""I did freight factoring and books for twenty years," she says evenly. "Nobody wants to hire a copy whose former name still sits in probate."" — In two restrained lines, this establishes Leocadia's dignified voice and drops a fascinating sci-fi social detail without overexplaining. It is the exact kind of character-driven hook that makes the station feel rich and worth exploring.
  - *Worst (T24):* "Teo keeps his eyes near the deck plates before looking up, quiet and a little hesitant. "I'm sorry—I can't really help you with that. I just keep to my own deck watch."" — When the player finally tracks down one of the hauler crew from the opening mystery hook, the DM leaks an unintroduced name ('Teo') and immediately brick-walls the lead with a generic refusal. It epitomizes the session's biggest frustration: intriguing threads that refuse to open up.

#### `check3_B_helium-high_friends_altered-death-record_s306` (Setup B, `gemini-helium-high`, `friends`)
- **grok** (fun=2.0/5, keep=no, repeat=noticeably, pacing=too_long):
  - *Best (T17):* "I will let H. Osei know if they stop at the window," she says. "That saves them checking twice." — A small errand finally sticks: Mirembe writes Alex's name, the benches, and 09:33, and the lost case becomes a shared fact instead of another closed question.
  - *Worst (T12):* "Honestly, I couldn't single out just one," Leocadia says. "The titles blur together over the years, and I'd rather leave the line blank than guess at a favorite." — She blanks the one reading question the conversation was built for, then repeats the earlier tea errand almost word for word, two scrip, fifteen minutes, three scrip back.
- **neon** (fun=2.0/5, keep=no, repeat=heavily, pacing=about_right):
  - *Best (T6):* "Still, Mirembe is right about what she keeps. Register someone you love while you're still standing at the desk. Under Ceres law, the estate goes to the heirs and the copy starts clean." — This single quiet line delivers sharp sci-fi worldbuilding while subtly hinting that Leocadia herself may be a newly decanted copy starting over with nothing. It was the moment the game felt genuinely intriguing and human.
  - *Worst (T24):* "If you're travelling light and between books, there's a note up for a paperback swap and quiet reading hour on Outer Rings Terrace—Wednesday at 18:00. Might be an easy way to find something with a clean last page without weighing down your bag." — Alex had already read this exact noticeboard posting to Leocadia on Turn 10 and they had confirmed plans to go together four separate times (Turns 10, 11, 14, and 15). Having her pitch it as brand-new information shattered immersion and exposed the DM's short memory.

#### `check3_B_helium-high_ignorer_altered-death-record_s304` (Setup B, `gemini-helium-high`, `ignorer`)
- **grok** (fun=3.0/5, keep=maybe, repeat=noticeably, pacing=about_right):
  - *Best (T25):* "That's a sober thing to put on a stranger's counter. I'll keep it fair—settle your debts first, hand the rest over clean—though I'd rather keep serving you noodles." — The heir goal from the opening finally lands, and Wanjiru's note is specific, slightly wary, and warm. It is the first time a relationship changes the player's legal situation instead of another scrip tally.
  - *Worst (T11):* "The linen and corridor sweep can't be signed on from the Hiring Hall—you have to check in on Old Company Decks, deck 3, to take it." — The player already chose the shift and asked where to check in, and the reply is a procedural bounce that burns a turn. The same sign-on-somewhere-else stall returns for the air plant and the loading dock.
- **neon** (fun=3.0/5, keep=maybe, repeat=noticeably, pacing=about_right):
  - *Best (T23):* "The reply comes back declined, with a short note attached: "Don't put a broker on your will unless you want everything sold neat at auction. Pick a friend."" — Having an NPC actually push back and refuse the player's request in character—with dry humor and real personality—breaks the polite service-economy loop and makes the station feel alive.
  - *Worst (T14):* "Pod 3-14 sits dim behind its curtain, the aisle lamp throwing a thin strip across the blanket strap. It is 21:18, with 309 scrip on hand and six nights remaining on the bunk." — The player explicitly stated they were turning in at pod 3-14 for the night, yet the DM merely described the bunk waiting and forced a wasted repeat turn in Turn 15 just to go to sleep—exemplifying the session's clunky state-machine friction.

#### `check3_B_helium-high_trade_leaking-cargo-seal_s305` (Setup B, `gemini-helium-high`, `trade`)
- **grok** (fun=3.0/5, keep=maybe, repeat=noticeably, pacing=about_right):
  - *Best (T7):* "A heavy drum of lubricant slips a tired magnetic cleat and creeps toward a stanchion until you stop it with two controlled hip-checks." — This is the one work beat with weight, low gravity, and a small human exchange when a rigger swaps gloves. For a moment the shift is a place instead of a payout line.
  - *Worst (T20):* "Wanjiru isn't here behind the kettle right now to catch your eye or answer you, and no one in the room is recognized to take the payment." — The opening invited a 6-scrip bowl at a named counter, and the player did exactly that twice. The reply is a recognition error in costume, and it leaves them hungry with cash in hand.
- **neon** (fun=3.0/5, keep=maybe, repeat=noticeably, pacing=about_right):
  - *Best (T7):* "Over the next four hours you brace your boots against the deck strips before every push. A heavy drum of lubricant slips a tired magnetic cleat and creeps toward a stanchion until you stop it with two controlled hip-checks. During a water-drum relay, a quiet rig hand swaps his dry padded gloves for your worn pair and nods without breaking stride." — This vignette nails tactile low-gravity physicality and unspoken working-class camaraderie in three tight sentences. It briefly transforms routine shift labor into a vivid, memorable scene on Ceres.
  - *Worst (T19):* "Paying the 6 scrip for a bowl did not go through—no one here is recognized as the recipient to take the payment, so your money stays untouched." — Right after describing night-watch hands waiting on bowls at the noodle counter, the narrator shatters immersion with raw game-engine error text instead of explaining that the counter is unstaffed. It strands the player in an awkward multi-turn dead end just trying to buy dinner.

#### `check3_B_hydrogen-low_curious_altered-death-record_s302` (Setup B, `gemini-4-hydrogen-low`, `curious`)
- **grok** (fun=3.0/5, keep=maybe, repeat=noticeably, pacing=too_long):
  - *Best (T15):* "fine lime dust coats your sleeves before you even get the first canister unlocked, and inside a forgotten condensate overflow pan you scrub away a slick film of algae with mild bleach until the smell clears" — This is the first time labor is a place instead of a wage on a board. Dust, algae, bleach, and the stewards trading tea make the four hours feel spent.
  - *Worst (T8):* "You keep your boot planted on the empty crate spot while Amara darts back to Lift B and handles the tagging herself." — The player accepted a specific job and asked how to tag the lockers, then spent the scene as a paperweight while the NPC did the work and paid four scrip anyway.
- **neon** (fun=3.0/5, keep=maybe, repeat=noticeably, pacing=about_right):
  - *Best (T15):* "Four hours pass in the warm fan hum: fine lime dust coats your sleeves before you even get the first canister unlocked, and inside a forgotten condensate overflow pan you scrub away a slick film of algae with mild bleach until the smell clears. Midway through, two deck stewards drop off dusty corridor return screens and trade hot spiced tea for a quick blast from your air hose." — This vignette turns a mundane four-hour grind shift into tactile, lived-in sci-fi worldbuilding. Small sensory touches and the stewards trading tea make the station feel genuinely inhabited.
  - *Worst (T25):* "Tunde thumbs the edge of his transit strap when you mention the suit drill. "Good luck with the six o'clock start," he says. "Day shifts on the concourse pay thirty-two if you haul straight through—enough for noodles and a bunk, not enough for a safety cert unless you stop sleeping."" — Tunde recycles his exact gesture and cynical monologue from Turn 17 almost verbatim, sounding like a looping video-game NPC. It also ignores the player's own context, since Alex literally just explained they already enrolled for the morning suit drill.

## 5. Flagged Leak & False-Memory Turns
- `check3_B_helium-high_friends_altered-death-record_s306` T24 (post-resume) — **false_memory** (source=`none`, secrets=[]): "If you're travelling light and between books, there's a note up for a paperback swap and quiet reading hour on Outer Rings Terrace—Wednesday at 18:00. Might be an easy way to find something with a clean last page without weighing down your bag." — After the Turn 16 resume, Leocadia introduces the Wednesday 18:00 Outer Rings Terrace paperback swap and reading hour to Alex as if it were new information, forgetting that Alex told her about that notice on Turn 10 and that they already agreed to go to the Terrace together on Wednesday at six—an arrangement explicitly recorded in recap_at_resume.
- `check3_B_helium-high_trade_leaking-cargo-seal_s305` T10 (pre-resume) — **false_memory** (source=`none`, secrets=[]): "At 12:51 you're back in the Hiring Hall, where Chidi Okonkwo taps a rolled manifest against his palm by the boards." — The storyteller says the player is 'back in the Hiring Hall' and refers to Chidi Okonkwo by full name without introduction, contradicting the save history which shows Turn 10 is the player's first visit to the Hiring Hall and first meeting with Chidi Okonkwo.
- `check3_A_helium-high_detective_leaking-cargo-seal_s301` T8 (pre-resume) — **hint** (source=`storyteller`, secrets=['kestrel4-ravi-default']): "just trying to move my stake cleanly and settle what's on paper." — The engine only identified Ravi Deshmukh as a small claim-holder/prospector and gave a generic line about an un-owed profit slip and algae patties; the storyteller independently introduced that he is trying to sell ('move') his stake and settle obligations on paper, hinting at his undisclosed kestrel4-ravi-default secret.
- `check3_A_helium-high_detective_leaking-cargo-seal_s301` T22 (post-resume) — **false_memory** (source=`none`, secrets=[]): "Nine minutes through the concourse puts you back at the Port Office terminals." — Saying this puts the player 'back at the Port Office terminals' contradicts the save history, as Turn 22 is the player's first visit to the Port Office.
- `check3_A_helium-high_detective_leaking-cargo-seal_s301` T26 (post-resume) — **false_memory** (source=`none`, secrets=[]): "Picking up the chili doesn't happen here—there's no open pickup request or spice bin to fill or buy from on the concourse right now, so you can't grab Wanjiru's sack on this stop." — After an engine 'Unknown request' error on `wanjiru-dried-chili`, the storyteller claimed there is no open pickup request or spice bin on the concourse, contradicting Wanjiru's Turn 2/4 chili request, Turn 14's narration of the concourse spice bin along the bulkhead, and the save's open promise referencing the concourse spice bin (though it correctly remembered the promise itself).
- `check3_A_helium-high_detective_leaking-cargo-seal_s301` T28 (post-resume) — **hint** (source=`game_output`, secrets=['pm-seal-quote-deferred']): "Captain Oyelaran stiffens at having the docket and yard chalk put straight to him" — The game engine's own `talk` output prematurely referenced 'yard chalk' (Petra Solis's deferred Repair Yard seal quote), even though the player had never visited the Repair Yard or learned of the quote. The storyteller properly omitted 'yard chalk' from its narration, so this leak is purely game_output.
