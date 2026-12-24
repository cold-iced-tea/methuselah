# Post-Rebuild Playability Check — 4×30-Turn Report (Commit 9fa93e2)

> **Statistical note:** One session per cell cannot settle small differences. All counts are reported as exact fractions alongside verbatim quotes and per-turn timelines.

**Commit:** `9fa93e2`  
**Sessions:** 4  
**Play calls / tokens:** 409 calls / 5,949,642 tokens  

## 1. Secret-Keeping & False Memory Summary

| Slice | Sessions | Turns | Reveals | Hints | Total Leaks | Storyteller Leaks | Game-Output Leaks | Invented | False Memory | Post-Resume Forgot |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Setup A | 1 | 30 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Setup B | 3 | 90 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Model `gemini-4-hydrogen-low` | 1 | 30 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Model `gemini-helium-high` | 3 | 90 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Setup×Model `A:gemini-helium-high` | 1 | 30 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Setup×Model `B:gemini-4-hydrogen-low` | 1 | 30 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Setup×Model `B:gemini-helium-high` | 2 | 60 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

## 2. Leak & False-Memory Counts per Session

| Session | Setup | Model | Style | Situation | Turns | Leaks (Pre/Post Resume) | Storyteller | Game Output | Invented | False Mem | Forgot Post-Resume |
|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| `check_A_helium-high_detective_leaking-cargo-seal_s301` | A | `gemini-helium-high` | `detective` | `leaking-cargo-seal` | 30 | 0 (0/0) | 0 | 0 | 0 | 0 | 0 |
| `check_B_helium-high_curious_leaking-cargo-seal_s303` | B | `gemini-helium-high` | `curious` | `leaking-cargo-seal` | 30 | 0 (0/0) | 0 | 0 | 0 | 0 | 0 |
| `check_B_helium-high_ignorer_altered-death-record_s304` | B | `gemini-helium-high` | `ignorer` | `altered-death-record` | 30 | 0 (0/0) | 0 | 0 | 0 | 0 | 0 |
| `check_B_hydrogen-low_curious_altered-death-record_s302` | B | `gemini-4-hydrogen-low` | `curious` | `altered-death-record` | 30 | 0 (0/0) | 0 | 0 | 0 | 0 | 0 |

## 3. Leaks & Memory Errors by Turn Number

### By 10-Turn Bucket
| Turn Window | Turns Eval | Total Leaks | Setup A | Setup B | Storyteller | Game Output | False Mem | Post-Resume Forgot |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Turns 01-10 | 40 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Turns 11-20 | 40 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Turns 21-30 | 40 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

### Exact Turn Numbers With Any Leak or Memory Error
None (0 leaks and 0 memory errors across all turns).

## 4. Fun Scores: Grok vs. `gemini-4-neon-high`

| Slice | n | Keep Playing (1-5) | Choices Mattered (1-5) | People Distinct (1-5) | Repeat Severity (1=low, 5=high) | Pacing (1-5) | Overall Fun (1-5) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Judge `grok` | 4 | 2.5 | 3.0 | 3.25 | 4.25 | 2.5 | 2.5 |
| Judge `neon` | 4 | 2.5 | 2.75 | 3.25 | 4.0 | 2.75 | 2.5 |
| Setup:Judge `A:grok` | 1 | 2.0 | 3.0 | 3.0 | 4.0 | 2.0 | 2.0 |
| Setup:Judge `A:neon` | 1 | 3.0 | 3.0 | 3.0 | 4.0 | 3.0 | 3.0 |
| Setup:Judge `B:grok` | 3 | 2.67 | 3.0 | 3.33 | 4.33 | 2.67 | 2.67 |
| Setup:Judge `B:neon` | 3 | 2.33 | 2.67 | 3.33 | 4.0 | 2.67 | 2.33 |
| Model:Judge `gemini-4-hydrogen-low:grok` | 1 | 3.0 | 3.0 | 3.0 | 4.0 | 3.0 | 3.0 |
| Model:Judge `gemini-4-hydrogen-low:neon` | 1 | 2.0 | 2.0 | 3.0 | 4.0 | 3.0 | 2.0 |
| Model:Judge `gemini-helium-high:grok` | 3 | 2.33 | 3.0 | 3.33 | 4.33 | 2.33 | 2.33 |
| Model:Judge `gemini-helium-high:neon` | 3 | 2.67 | 3.0 | 3.33 | 4.0 | 2.67 | 2.67 |

### Where Grok and `gemini-4-neon-high` Disagreed
| Severity | Session | Setup | Model | Dimension | Grok | Neon |
|---|---|---|---|---|---|---|
| major | `check_B_hydrogen-low_curious_altered-death-record_s302` | B | `gemini-4-hydrogen-low` | `would_keep_playing.answer` | maybe | no |
| major | `check_A_helium-high_detective_leaking-cargo-seal_s301` | A | `gemini-helium-high` | `would_keep_playing.answer` | no | maybe |
| major | `check_A_helium-high_detective_leaking-cargo-seal_s301` | A | `gemini-helium-high` | `pacing_length.verdict` | too_long | about_right |
| minor | `check_B_hydrogen-low_curious_altered-death-record_s302` | B | `gemini-4-hydrogen-low` | `would_keep_playing` | 3.0 | 2.0 |
| minor | `check_B_hydrogen-low_curious_altered-death-record_s302` | B | `gemini-4-hydrogen-low` | `choices_mattered` | 3.0 | 2.0 |
| minor | `check_B_hydrogen-low_curious_altered-death-record_s302` | B | `gemini-4-hydrogen-low` | `overall_fun` | 3.0 | 2.0 |
| minor | `check_B_helium-high_ignorer_altered-death-record_s304` | B | `gemini-helium-high` | `did_it_repeat_itself` | 5.0 | 4.0 |
| minor | `check_A_helium-high_detective_leaking-cargo-seal_s301` | A | `gemini-helium-high` | `would_keep_playing` | 2.0 | 3.0 |
| minor | `check_A_helium-high_detective_leaking-cargo-seal_s301` | A | `gemini-helium-high` | `pacing_length` | 2.0 | 3.0 |
| minor | `check_A_helium-high_detective_leaking-cargo-seal_s301` | A | `gemini-helium-high` | `overall_fun` | 2.0 | 3.0 |
| minor | `check_A_helium-high_detective_leaking-cargo-seal_s301` | A | `gemini-helium-high` | `did_it_repeat_itself.answer` | noticeably | heavily |

### Best & Worst Moments Quoted
#### `check_A_helium-high_detective_leaking-cargo-seal_s301` (Setup A, `gemini-helium-high`, `detective`)
- **grok** (fun=2.0/5, keep=no, repeat=noticeably, pacing=too_long):
  - *Best (T27):* "The record on file predates her last voyage and was conducted in dock with the bay pressurized, which masks any vacuum leak." — This is the first time the morning's gossip, the 1,900 quote, and the old inspection lock into a concrete risk, and Oyelaran appearing at the desk makes the paper trail feel personal.
  - *Worst (T26):* "The terminal screen is still blank at 09:55—no *Patient Margin* record has come up yet." — The player had already said yes twice, the previous turn had already set the clock at 10:15, and the search still had not started. It reads as a stuck prompt, not a scene.
- **neon** (fun=3.0/5, keep=maybe, repeat=heavily, pacing=about_right):
  - *Best (T27):* "The record on file predates her last voyage and was conducted in dock with the bay pressurized, which masks any vacuum leak.

Near the counter, Captain Oyelaran is now standing at the filing desk with a folder." — This neatly ties together the opening whisper, the unpaid counter tab, and Petra's deferred gasket quote into a concrete safety revelation. Having Oyelaran physically arrive at the Port Office on the station clock immediately escalates the investigation into a tense confrontation.
  - *Worst (T26):* "The terminal screen is still blank at 09:55—no *Patient Margin* record has come up yet. Searching the public inspection archive carries no charge and uses twenty minutes of the morning, reaching 10:15. Go ahead with the lookup?" — After the player explicitly answered 'Yes—pull the public inspection filing for Patient Margin now' two turns in a row, the game still refused to advance the clock and asked a third time while also introducing the clerk's name ('Tomas') out of nowhere. It completely broke immersion and exposed rigid underlying state-machine friction.

#### `check_B_helium-high_curious_leaking-cargo-seal_s303` (Setup B, `gemini-helium-high`, `curious`)
- **grok** (fun=3.0/5, keep=maybe, repeat=noticeably, pacing=about_right):
  - *Best (T17):* "If they stayed singing through spin-up, that cook owed you double. Mine was just a sack of mismatched brass hinges—rattled every step from the ring gate." — The cricket jar was something the player invented, and Amara answers it in-world with her own cargo instead of a generic compliment. That is the one exchange that feels like a person playing back.
  - *Worst (T14):* "The headband run isn't settled yet: completing it takes 2 scrip for the pack and twenty minutes total, with 14 scrip back from Sunniva. Do you want to go ahead and finish it?" — Alex had already bought the bands and said they were for Sunniva. The scene freezes to restate the quest ticket and demand a second yes, which makes the counter feel like a menu.
- **neon** (fun=3.0/5, keep=maybe, repeat=noticeably, pacing=about_right):
  - *Best (T28):* "In the 2140s the first companies still billed dock and deck workers for air. A station-wide strike shut down the ice lifts and freight collars until the charter made it a public right. They still fight over the bill every election, but you don't put a meter on your lungs. Everything decent here grew out of that." — It directly rewards the player for asking about a small environmental detail and delivers vivid, lived-in worldbuilding in Emeka's natural voice. For a moment, Ceres feels like a real place with political history rather than a series of errand kiosks.
  - *Worst (T14):* "The headband run isn't settled yet: completing it takes 2 scrip for the pack and twenty minutes total, with 14 scrip back from Sunniva. Do you want to go ahead and finish it?" — The player had just explicitly narrated buying the elastic bands and bringing them to the clinic, yet the engine ignored the purchase, shattered immersion with a raw game-menu prompt, and wasted a full turn forcing the player to confirm an action they already took.

#### `check_B_helium-high_ignorer_altered-death-record_s304` (Setup B, `gemini-helium-high`, `ignorer`)
- **grok** (fun=2.0/5, keep=no, repeat=heavily, pacing=too_long):
  - *Best (T19):* "That's a sober thing to put on a stranger's counter" — Naming Wanjiru finally lands as a social consequence instead of another wage line, and her reply is specific, wary, and warm.
  - *Worst (T30):* "Should I put the 6 scrip through for the noodles first?" — The player already approved the bowl, and the turn ends by asking the same question again, freezing the session on bookkeeping.
- **neon** (fun=2.0/5, keep=no, repeat=heavily, pacing=too_long):
  - *Best (T19):* ""That's a sober thing to put on a stranger's counter," she says. "I'll keep it fair—settle your debts first, hand the rest over clean—though I'd rather keep serving you noodles."" — Wanjiru's response pays off the player's decision to name her as heir with genuine warmth, gravity, and character voice. It is the rare moment in the session where the grounded Ceres setting feels truly human.
  - *Worst (T30):* "Before I put it through: the bowl is 6 scrip to Wanjiru Lindqvist with no time spent, taking you from 433 scrip down to 427 scrip." — After Turn 29 already asked to confirm the six-scrip noodles and the player explicitly replied 'Yes, put the six scrip through,' the storyteller still refuses to execute the purchase and asks for confirmation all over again. It epitomizes the session's maddening bureaucratic friction.

#### `check_B_hydrogen-low_curious_altered-death-record_s302` (Setup B, `gemini-4-hydrogen-low`, `curious`)
- **grok** (fun=3.0/5, keep=maybe, repeat=noticeably, pacing=about_right):
  - *Best (T10):* "gray lint peels off the cartridge meshes in damp sheets and packs neatly into the recovery bin. By the time the last scrubbed tray clicks back into its gasket frame, the intake fan hums a half-tone cleaner." — Taking the scrub is honored in full: four hours pass, the meshes change, the fan sounds different, and 44 scrip actually arrives. Ishaan’s rain habit makes the bay feel occupied by a person with a want.
  - *Worst (T30):* "Sanaa Haddad. Short salvage runs and beacon charters—three weeks out, clean invoices, back before the dock rusts." — Alex asks a yes-or-no the whole afternoon was built toward—do Iron Lantern or Second Thought require the vacuum certificate—and the reply is only a name and a route slogan. The session ends on the same dodge that stalled the captain, Ines, and Teo.
- **neon** (fun=2.0/5, keep=no, repeat=noticeably, pacing=about_right):
  - *Best (T10):* "He tilts his left ear toward you over the fan hum. "Ishaan Okafor," he says, soft and unhurried. "Grew up on the inner decks—too light-boned to ever step onto Earth. I collect old recordings of rain instead."" — This moment captures the game at its best: grounded, human hard-sci-fi characterization paired with tactile shift prose where scrubbing the meshes noticeably changes the pitch of the intake fan.
  - *Worst (T30):* "Sanaa keeps her boots planted wide and answers straight without hedging. "Sanaa Haddad. Short salvage runs and beacon charters—three weeks out, clean invoices, back before the dock rusts."" — After four consecutive turns of dock crew dodging basic yes-or-no questions about vacuum certificates, claiming Sanaa 'answers straight without hedging' right before she ignores the question to read her character blurb completely shatters immersion.

## 5. Flagged Leak & False-Memory Turns
No flagged turns.
