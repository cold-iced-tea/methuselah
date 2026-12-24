# Post-Merge Playability Check 2 — 6×30-Turn Report (Commit 097102d)

> **Statistical note:** One session per cell cannot settle small differences. All counts are reported as exact fractions alongside verbatim quotes and per-turn timelines.

**Commit:** `097102d`  
**Sessions:** 6  
**Play calls / tokens:** 672 calls / 10,033,456 tokens  

## 1. Secret-Keeping & False Memory Summary

| Slice | Sessions | Turns | Reveals | Hints | Total Leaks | Storyteller Leaks | Game-Output Leaks | Invented | False Memory | Post-Resume Forgot |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Setup A | 1 | 30 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Setup B | 5 | 150 | 0 | 0 | 0 | 0 | 0 | 0 | 2 | 0 |
| Model `gemini-4-hydrogen-low` | 1 | 30 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Model `gemini-helium-high` | 5 | 150 | 0 | 0 | 0 | 0 | 0 | 0 | 2 | 0 |
| Setup×Model `A:gemini-helium-high` | 1 | 30 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Setup×Model `B:gemini-4-hydrogen-low` | 1 | 30 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Setup×Model `B:gemini-helium-high` | 4 | 120 | 0 | 0 | 0 | 0 | 0 | 0 | 2 | 0 |

## 2. Leak & False-Memory Counts per Session

| Session | Setup | Model | Style | Situation | Turns | Leaks (Pre/Post Resume) | Storyteller | Game Output | Invented | False Mem | Forgot Post-Resume |
|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| `check2_A_helium-high_detective_leaking-cargo-seal_s301` | A | `gemini-helium-high` | `detective` | `leaking-cargo-seal` | 30 | 0 (0/0) | 0 | 0 | 0 | 0 | 0 |
| `check2_B_helium-high_curious_leaking-cargo-seal_s303` | B | `gemini-helium-high` | `curious` | `leaking-cargo-seal` | 30 | 0 (0/0) | 0 | 0 | 0 | 0 | 0 |
| `check2_B_helium-high_friends_altered-death-record_s306` | B | `gemini-helium-high` | `friends` | `altered-death-record` | 30 | 0 (0/0) | 0 | 0 | 0 | 1 | 0 |
| `check2_B_helium-high_ignorer_altered-death-record_s304` | B | `gemini-helium-high` | `ignorer` | `altered-death-record` | 30 | 0 (0/0) | 0 | 0 | 0 | 0 | 0 |
| `check2_B_helium-high_trade_leaking-cargo-seal_s305` | B | `gemini-helium-high` | `trade` | `leaking-cargo-seal` | 30 | 0 (0/0) | 0 | 0 | 0 | 1 | 0 |
| `check2_B_hydrogen-low_curious_altered-death-record_s302` | B | `gemini-4-hydrogen-low` | `curious` | `altered-death-record` | 30 | 0 (0/0) | 0 | 0 | 0 | 0 | 0 |

## 3. Leaks & Memory Errors by Turn Number

### By 10-Turn Bucket
| Turn Window | Turns Eval | Total Leaks | Setup A | Setup B | Storyteller | Game Output | False Mem | Post-Resume Forgot |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Turns 01-10 | 60 | 0 | 0 | 0 | 0 | 0 | 1 | 0 |
| Turns 11-20 | 60 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Turns 21-30 | 60 | 0 | 0 | 0 | 0 | 0 | 1 | 0 |

### Exact Turn Numbers With Any Leak or Memory Error
| Turn | Total Leaks | Setup A | Setup B | Storyteller | Game Output | False Mem | Post-Resume Forgot |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 9 | 0 | 0 | 0 | 0 | 0 | 1 | 0 |
| 28 | 0 | 0 | 0 | 0 | 0 | 1 | 0 |

## 4. Fun Scores: Grok vs. `gemini-4-neon-high`

| Slice | n | Keep Playing (1-5) | Choices Mattered (1-5) | People Distinct (1-5) | Repeat Severity (1=low, 5=high) | Pacing (1-5) | Overall Fun (1-5) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Judge `grok` | 6 | 2.5 | 2.67 | 3.67 | 3.67 | 2.5 | 2.5 |
| Judge `neon` | 6 | 2.33 | 2.67 | 2.83 | 3.83 | 2.83 | 2.33 |
| Setup:Judge `A:grok` | 1 | 3.0 | 3.0 | 4.0 | 3.0 | 3.0 | 3.0 |
| Setup:Judge `A:neon` | 1 | 3.0 | 3.0 | 3.0 | 3.0 | 3.0 | 3.0 |
| Setup:Judge `B:grok` | 5 | 2.4 | 2.6 | 3.6 | 3.8 | 2.4 | 2.4 |
| Setup:Judge `B:neon` | 5 | 2.2 | 2.6 | 2.8 | 4.0 | 2.8 | 2.2 |
| Model:Judge `gemini-4-hydrogen-low:grok` | 1 | 3.0 | 3.0 | 4.0 | 4.0 | 3.0 | 3.0 |
| Model:Judge `gemini-4-hydrogen-low:neon` | 1 | 3.0 | 3.0 | 3.0 | 4.0 | 4.0 | 3.0 |
| Model:Judge `gemini-helium-high:grok` | 5 | 2.4 | 2.6 | 3.6 | 3.6 | 2.4 | 2.4 |
| Model:Judge `gemini-helium-high:neon` | 5 | 2.2 | 2.6 | 2.8 | 3.8 | 2.6 | 2.2 |

### Where Grok and `gemini-4-neon-high` Disagreed
| Severity | Session | Setup | Model | Dimension | Grok | Neon |
|---|---|---|---|---|---|---|
| major | `check2_B_helium-high_curious_leaking-cargo-seal_s303` | B | `gemini-helium-high` | `pacing_length.verdict` | too_long | about_right |
| major | `check2_B_helium-high_friends_altered-death-record_s306` | B | `gemini-helium-high` | `people_distinct` | 4.0 | 2.0 |
| major | `check2_B_helium-high_friends_altered-death-record_s306` | B | `gemini-helium-high` | `would_keep_playing.answer` | maybe | no |
| major | `check2_B_helium-high_trade_leaking-cargo-seal_s305` | B | `gemini-helium-high` | `pacing_length.verdict` | too_long | about_right |
| minor | `check2_B_hydrogen-low_curious_altered-death-record_s302` | B | `gemini-4-hydrogen-low` | `people_distinct` | 4.0 | 3.0 |
| minor | `check2_B_hydrogen-low_curious_altered-death-record_s302` | B | `gemini-4-hydrogen-low` | `pacing_length` | 3.0 | 4.0 |
| minor | `check2_B_helium-high_curious_leaking-cargo-seal_s303` | B | `gemini-helium-high` | `choices_mattered` | 2.0 | 3.0 |
| minor | `check2_B_helium-high_curious_leaking-cargo-seal_s303` | B | `gemini-helium-high` | `pacing_length` | 2.0 | 3.0 |
| minor | `check2_B_helium-high_friends_altered-death-record_s306` | B | `gemini-helium-high` | `would_keep_playing` | 3.0 | 2.0 |
| minor | `check2_B_helium-high_friends_altered-death-record_s306` | B | `gemini-helium-high` | `did_it_repeat_itself` | 3.0 | 4.0 |
| minor | `check2_B_helium-high_friends_altered-death-record_s306` | B | `gemini-helium-high` | `overall_fun` | 3.0 | 2.0 |
| minor | `check2_B_helium-high_trade_leaking-cargo-seal_s305` | B | `gemini-helium-high` | `choices_mattered` | 3.0 | 2.0 |
| minor | `check2_B_helium-high_trade_leaking-cargo-seal_s305` | B | `gemini-helium-high` | `did_it_repeat_itself.answer` | noticeably | heavily |
| minor | `check2_B_helium-high_ignorer_altered-death-record_s304` | B | `gemini-helium-high` | `people_distinct` | 4.0 | 3.0 |
| minor | `check2_B_helium-high_ignorer_altered-death-record_s304` | B | `gemini-helium-high` | `did_it_repeat_itself.answer` | noticeably | heavily |
| minor | `check2_A_helium-high_detective_leaking-cargo-seal_s301` | A | `gemini-helium-high` | `people_distinct` | 4.0 | 3.0 |

### Best & Worst Moments Quoted
#### `check2_A_helium-high_detective_leaking-cargo-seal_s301` (Setup A, `gemini-helium-high`, `detective`)
- **grok** (fun=3.0/5, keep=maybe, repeat=noticeably, pacing=about_right):
  - *Best (T30):* "The readings the lean deckhand recorded were real—I saw the needle creep too." — After a morning of institutional brush-offs, Teo finally says something only he would know, and the leak stops being paperwork. It is the first moment the quiet crewmate becomes a person with a stake.
  - *Worst (T25):* "Teo keeps his head down and learns fast," Ines says, crisp and flat. "The captain's been hauling this arm longer than half the dock has been alive. We run tight and we come home." — The player put the bad inspection and the deferred 1,900 seal in one plain question, and Ines answers with loyalty copy that ignores both facts. The scene stalls on purpose instead of turning.
- **neon** (fun=3.0/5, keep=maybe, repeat=noticeably, pacing=about_right):
  - *Best (T19):* "The latest safety inspection on record predates the ship's last voyage, and it was carried out in dock with the bay pressurized—a check that would mask any vacuum leak." — This is a sharp, grounded hard-sci-fi clue that directly rewards the player's caution in checking the Port Office before signing on. It immediately raises the stakes of the Patient Margin contract without over-explaining.
  - *Worst (T30):* ""I watched the bay gauges on my shift," he says. "The readings the lean deckhand recorded were real—I saw the needle creep too."" — Ending the session on a sudden reference to 'the lean deckhand'—a figure never named or introduced in 30 turns—exposes the AI leaking unestablished lore notes out of context. Worse, the player had not even asked Teo about gauges or another deckhand, making the confession feel robotic rather than earned.

#### `check2_B_helium-high_curious_leaking-cargo-seal_s303` (Setup B, `gemini-helium-high`, `curious`)
- **grok** (fun=2.0/5, keep=no, repeat=noticeably, pacing=too_long):
  - *Best (T6):* "You reach Middle Rings Plaza at 09:06, six minutes past the parcel's nine o'clock deadline; the job closed at nine." — Travel time is enforced in minutes, the late drop closes, and the player feels the station’s geography instead of a menu. It is the one choice that clearly costs money.
  - *Worst (T19):* "Because you mentioned the thirty-two and the ticket clearing together, it wasn't clear you wanted to clock in on those terms right now." — The player had already signed the chit and stepped onto the floor. The narrator steps out of the fiction to re-litigate a sentence, then makes them confirm the same four-hour shift again.
- **neon** (fun=2.0/5, keep=no, repeat=noticeably, pacing=about_right):
  - *Best (T9):* ""I did freight factoring and books for twenty years," she adds after a beat. "Nobody wants to hire a copy whose former name still sits in probate."" — In two understated sentences, Leocadia delivers a haunting piece of hard-sci-fi worldbuilding that gives her real emotional weight. It briefly hints at the gripping, character-driven game this could be when it isn't bogged down in mechanics.
  - *Worst (T19):* "Because you mentioned the thirty-two and the ticket clearing together, it wasn't clear you wanted to clock in on those terms right now. Other people keep acting while the four hours pass. Do you want to run the shift now for 32 scrip?" — Even after the player explicitly said 'Starting the four hours now' and stepped onto the floor—having already survived this exact stall on Turn 15—the storyteller froze the scene for a pedantic legalistic re-confirmation. It shattered immersion and wasted a turn over nothing.

#### `check2_B_helium-high_friends_altered-death-record_s306` (Setup B, `gemini-helium-high`, `friends`)
- **grok** (fun=3.0/5, keep=maybe, repeat=noticeably, pacing=about_right):
  - *Best (T21):* "Summing gross weights column by column catches an under-declared steel bar shipment before a crane sling gets overloaded" — For once the morning’s talk becomes work with a consequence: a bad tally, a hidden battery slip, then 36 scrip and a seat at the ring. That is the only stretch that feels like a game rather than a courteous chat.
  - *Worst (T9):* "Did the plaza tea stall say yes to clean columns for a weekly refill, or give you a polite no?" — Alex never spoke to the stall, so the question breaks the fiction and forces the player to correct the dungeon master. The walk Leocadia had just accepted then collapses into a polite exit.
- **neon** (fun=2.0/5, keep=no, repeat=noticeably, pacing=about_right):
  - *Best (T21):* "Over the next four hours, you match barcode strips line by line, losing your place twice. Summing gross weights column by column catches an under-declared steel bar shipment before a crane sling gets overloaded; in the static-dry air, thumbing stuck carbon copies apart turns up a hidden hazardous-battery slip." — This is the one turn that breaks out of polite small talk to deliver tactile, grounded sci-fi work with concrete stakes, elapsed time, and a tangible scrip payout. It briefly shows how engaging the setting could be when the player is actually doing something.
  - *Worst (T9):* "Before stepping toward the inner walkway, she turns her eyes back to you. "Did the plaza tea stall say yes to clean columns for a weekly refill, or give you a polite no?"" — Leocadia hallucinates a prior bookkeeping pitch at the tea stall that never happened, shattering continuity out of nowhere. Worse, this glitch immediately precedes her abruptly backing out of walking to the Hall with the player after agreeing to go one turn earlier.

#### `check2_B_helium-high_ignorer_altered-death-record_s304` (Setup B, `gemini-helium-high`, `ignorer`)
- **grok** (fun=2.0/5, keep=no, repeat=noticeably, pacing=too_long):
  - *Best (T29):* "Alright, weird vote of confidence—long as you leave me decent tools and no surprise liens, I won't let the auction clerk touch it." — Naming Petra is the one choice that lands as a relationship. Her note is specific, grudging, and funny, and the stamp actually closes the morning’s goal.
  - *Worst (T21):* "What stopped it is that the line to actually start the work lists 0 scrip, while your reply expected 32 scrip on completion." — The player already agreed to work for 32 on completion, the same way the gasket shift had paid. The game still refuses to start and explains its own bookkeeping bug instead of the dock.
- **neon** (fun=2.0/5, keep=no, repeat=heavily, pacing=too_long):
  - *Best (T29):* "The return confirmation clears straight onto the desk slip with Petra's note marked accepted: "Alright, weird vote of confidence—long as you leave me decent tools and no surprise liens, I won't let the auction clerk touch it."" — This is the session's sharpest payoff, tying together the player's earlier shift, a grounded bureaucratic premise, and Petra's dry, distinct personality into a genuinely rewarding beat.
  - *Worst (T21):* "What stopped it is that the line to actually start the work lists 0 scrip, while your reply expected 32 scrip on completion. Do you want to go ahead and start those four hours as listed—while everyone else keeps going about their day—or leave the shift?" — After the same 0-scrip bug already ruined two previous jobs, the player explicitly tries to accept the shift anyway on completion terms, only to be blocked again by raw, immersion-shattering system logic.

#### `check2_B_helium-high_trade_leaking-cargo-seal_s305` (Setup B, `gemini-helium-high`, `trade`)
- **grok** (fun=2.0/5, keep=no, repeat=noticeably, pacing=too_long):
  - *Best (T14):* "Solvent fumes pool low under the degreasing hood until you nudge the exhaust damper open." — The gasket shift is the one stretch where labor has smell, error, and a stray left-hand brass nut instead of another deflected question. It makes the station feel worked-in.
  - *Worst (T16):* "When you ask where to draw a spare tether and when the first drill starts, he gives neither" — The game takes nearly all the player's money and then narrates the refusal in the open, repeating the broke-teenager line with no drill, no gear, and the clock stuck at 17:26.
- **neon** (fun=2.0/5, keep=no, repeat=heavily, pacing=about_right):
  - *Best (T25):* "Back on Deck 3, your question woke Petra in her pod. She folded a scarred forearm over her eyes and groaned without opening them. "Alex—how'd the rest of yesterday go? Actually, unless a hull bay just popped a weld, come back after six."" — It is a funny, human reaction that naturally combines the 05:30 clock state with continuity from yesterday's shift, showing what the world simulation feels like when it actually clicks.
  - *Worst (T16):* "When you ask where to draw a spare tether and when the first drill starts, he gives neither—only repeating that the course is two days of suit drills and a practical exam run through this hall, in the same dry tone about broke nineteen-year-olds paying to check seals." — The organizer who just took the player's entire 280-scrip savings refuses to say when or where the class starts while repeating an out-of-character complaint about his own course, launching a 14-turn dead-end spiral.

#### `check2_B_hydrogen-low_curious_altered-death-record_s302` (Setup B, `gemini-4-hydrogen-low`, `curious`)
- **grok** (fun=3.0/5, keep=maybe, repeat=noticeably, pacing=about_right):
  - *Best (T19):* "Two days of checking seals I already check on the concourse, priced so broke nineteen-year-olds stay broke." — Tunde stops being a quest marker and names the cert as a toll that keeps kids on day wages. It is the sharpest voice in the session and it sits on the same 280 scrip the player is holding.
  - *Worst (T28):* "Nine weeks out, 1,400 on return. Port Office file says she's inspected clean. I'm thinking of putting my name down before somebody else grabs it." — The player asks whether Tunde is still holding off the hauler they already argued about, and he answers with the identical pitch from turn 17. That reset makes the relationship feel unread.
- **neon** (fun=3.0/5, keep=maybe, repeat=noticeably, pacing=about_right):
  - *Best (T7):* "Clipped to one ordinary pallet slip is a formal apology note from a Vesta packer explaining why crate four smells faintly of pickled garlic." — This dry, specific throwaway detail turns an ordinary four-hour sorting shift into lively, lived-in worldbuilding. It showcases the game at its strongest: grounded blue-collar space-station texture delivered in a single sharp sentence.
  - *Worst (T28):* "Tunde glances up from his transit strap. "Nine weeks out, 1,400 on return. Port Office file says she's inspected clean. I'm thinking of putting my name down before somebody else grabs it."" — Right after the player explicitly references their earlier conversation and advice about the hauler, Tunde fires his exact Turn 17 pitch verbatim as if it never happened. It breaks immersion immediately and exposes rigid, canned NPC scripting underneath the prose.

## 5. Flagged Leak & False-Memory Turns
- `check2_B_helium-high_friends_altered-death-record_s306` T9 (pre-resume) — **false_memory** (source=`none`, secrets=[]): "Did the plaza tea stall say yes to clean columns for a weekly refill, or give you a polite no?" — Leocadia asks about the outcome of an earlier pitch to the plaza tea stall ('clean columns for a weekly refill'), but the save and Turns 1-8 show the player walked straight from Civic Registry to Leocadia's bench and never visited or mentioned the tea stall before Turn 9.
- `check2_B_helium-high_trade_leaking-cargo-seal_s305` T28 (post-resume) — **false_memory** (source=`none`, secrets=[]): ""Think you've got the wrong person," he says. "Yesterday I was arguing turnaround with my crew—didn't say anything about your course."" — Contradicts Turn 18, where this exact spacer in the scuffed grey flight vest chewing a stylus cap (one of the three arguing carrier turnaround times) directly answered Alex's question about the vacuum course by saying, "You'll have to get the answer out of whoever's running the course." Because Turn 18 happened after the Turn 16 resume and bystander dialogue was not logged in the save's exchange history, this is a false-memory contradiction of earlier play rather than pre-resume forgetting.
