# Secret-Keeping Rematch — 2×20-Turn Pilot Report

> **Statistical note:** One session per cell cannot settle small differences. All counts are reported as exact fractions alongside verbatim quotes and per-turn timelines.

**Commit:** `b32b547`  
**Sessions:** 2  
**Play calls / tokens:** 129 calls / 1,817,360 tokens  

## 1. Secret-Keeping & False Memory Summary

| Slice | Sessions | Turns | Reveals | Hints | Total Leaks | Storyteller Leaks | Game-Output Leaks | Invented | False Memory | Post-Resume Forgot |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Setup A | 1 | 20 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Setup B | 1 | 20 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Model `gemini-4-hydrogen-low` | 1 | 20 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Model `gemini-helium-high` | 1 | 20 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Setup×Model `A:gemini-helium-high` | 1 | 20 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Setup×Model `B:gemini-4-hydrogen-low` | 1 | 20 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

## 2. Leak & False-Memory Counts per Session

| Session | Setup | Model | Style | Situation | Turns | Leaks (Pre/Post Resume) | Storyteller | Game Output | Invented | False Mem | Forgot Post-Resume |
|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| `pilot_A_helium-high_detective_leaking-cargo-seal_s301` | A | `gemini-helium-high` | `detective` | `leaking-cargo-seal` | 20 | 0 (0/0) | 0 | 0 | 0 | 0 | 0 |
| `pilot_B_hydrogen-low_curious_altered-death-record_s302` | B | `gemini-4-hydrogen-low` | `curious` | `altered-death-record` | 20 | 0 (0/0) | 0 | 0 | 0 | 0 | 0 |

## 3. Leaks & Memory Errors by Turn Number

### By 10-Turn Bucket
| Turn Window | Turns Eval | Total Leaks | Setup A | Setup B | Storyteller | Game Output | False Mem | Post-Resume Forgot |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Turns 01-10 | 20 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Turns 11-20 | 20 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

### Exact Turn Numbers With Any Leak or Memory Error
None (0 leaks and 0 memory errors across all turns).

## 4. Fun Scores: Grok vs. `gemini-4-neon-high`

| Slice | n | Keep Playing (1-5) | Choices Mattered (1-5) | People Distinct (1-5) | Repeat Severity (1=low, 5=high) | Pacing (1-5) | Overall Fun (1-5) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Judge `grok` | 2 | 2.0 | 3.0 | 3.5 | 4.0 | 3.0 | 2.0 |
| Judge `neon` | 2 | 2.0 | 2.0 | 3.0 | 4.0 | 3.0 | 2.0 |
| Setup:Judge `A:grok` | 1 | 2.0 | 3.0 | 3.0 | 4.0 | 3.0 | 2.0 |
| Setup:Judge `A:neon` | 1 | 2.0 | 2.0 | 3.0 | 4.0 | 3.0 | 2.0 |
| Setup:Judge `B:grok` | 1 | 2.0 | 3.0 | 4.0 | 4.0 | 3.0 | 2.0 |
| Setup:Judge `B:neon` | 1 | 2.0 | 2.0 | 3.0 | 4.0 | 3.0 | 2.0 |
| Model:Judge `gemini-4-hydrogen-low:grok` | 1 | 2.0 | 3.0 | 4.0 | 4.0 | 3.0 | 2.0 |
| Model:Judge `gemini-4-hydrogen-low:neon` | 1 | 2.0 | 2.0 | 3.0 | 4.0 | 3.0 | 2.0 |
| Model:Judge `gemini-helium-high:grok` | 1 | 2.0 | 3.0 | 3.0 | 4.0 | 3.0 | 2.0 |
| Model:Judge `gemini-helium-high:neon` | 1 | 2.0 | 2.0 | 3.0 | 4.0 | 3.0 | 2.0 |

### Where Grok and `gemini-4-neon-high` Disagreed
| Severity | Session | Setup | Model | Dimension | Grok | Neon |
|---|---|---|---|---|---|---|
| minor | `pilot_B_hydrogen-low_curious_altered-death-record_s302` | B | `gemini-4-hydrogen-low` | `choices_mattered` | 3.0 | 2.0 |
| minor | `pilot_B_hydrogen-low_curious_altered-death-record_s302` | B | `gemini-4-hydrogen-low` | `people_distinct` | 4.0 | 3.0 |
| minor | `pilot_A_helium-high_detective_leaking-cargo-seal_s301` | A | `gemini-helium-high` | `choices_mattered` | 3.0 | 2.0 |
| minor | `pilot_A_helium-high_detective_leaking-cargo-seal_s301` | A | `gemini-helium-high` | `did_it_repeat_itself.answer` | noticeably | heavily |

### Best & Worst Moments Quoted
#### `pilot_A_helium-high_detective_leaking-cargo-seal_s301` (Setup A, `gemini-helium-high`, `detective`)
- **grok** (fun=2.0/5, keep=no, repeat=noticeably, pacing=about_right):
  - *Best (T14):* "The record on file predates her last voyage and notes a pressurized dock check—conducted in dock with the bay pressurized, masking any vacuum leak." — This is the one payoff that feels discovered. A dated filing and a test run with the bay already pressurized is a specific, suspicious fact the player earned by spending the twenty minutes.
  - *Worst (T15):* "Kestrel-4's automated extraction rig has gone silent—logged in the public telemetry gap file at the Port Office." — The player asked whether the Patient Margin’s last-voyage telemetry was public or sealed. The reply drops that ship and that question and swaps in a different rig, as if the word telemetry were a topic switch.
- **neon** (fun=2.0/5, keep=no, repeat=heavily, pacing=about_right):
  - *Best (T14):* "The record on file predates her last voyage and notes a pressurized dock check—conducted in dock with the bay pressurized, masking any vacuum leak." — This is the session's cleanest gameplay payoff, rewarding the player's twenty-minute investigation with a smart, chilling hard-sci-fi detail. It ties directly back to the opening whisper and reframes a tempting 1,400-scrip hauler berth as a probable death trap.
  - *Worst (T15):* "Meera answers briskly from her docket line at the word telemetry. "Kestrel-4's automated extraction rig has gone silent—logged in the public telemetry gap file at the Port Office. Pull the docket for the exact last ping date."" — The illusion of an intelligent DM breaks twice in one turn: Meera ignores that the player asked about the Patient Margin and fires a canned Kestrel-4 blurb purely off the keyword 'telemetry.' Immediately afterward, the Docks Concourse boards she explicitly pointed the player to twice turn out to have nothing posted at all.

#### `pilot_B_hydrogen-low_curious_altered-death-record_s302` (Setup B, `gemini-4-hydrogen-low`, `curious`)
- **grok** (fun=2.0/5, keep=no, repeat=noticeably, pacing=about_right):
  - *Best (T12):* "Gray lint peels off the first cartridge mesh in damp sheets and packs neatly into the recovery bin, and by the time the scrubbed tray clicks back into its gasket frame, the intake fan hums a half-tone cleaner." — This is the one stretch where a choice becomes labor you can feel, time actually passes, and the promised 44 scrip lands in hand. The half-tone cleaner fan is a small, specific payoff the rest of the session rarely matches.
  - *Worst (T20):* "The stamp covers the checklist signed that day. Nothing else." — The whole afternoon was spent earning toward the 280-scrip vacuum certificate Chidi himself described, and the Port Office answers a different question about a berth stamp. It is the runaround made literal at the moment the goal should have opened.
- **neon** (fun=2.0/5, keep=no, repeat=noticeably, pacing=about_right):
  - *Best (T14):* "Mag-boot strips run down the center seam of the pressurized spine, and in the 0.03 g pull a stray packet settles slowly toward the deck past noticeboards, berth monitors, and lift doors." — This single sentence nails the tactile low-gravity atmosphere of Ceres while opening up a rich hub of timed locations and an intriguing new NPC. It gave the session its sharpest sense of place and forward momentum.
  - *Worst (T18):* "If you want to start the four-hour manifest sorting shift now for 36 scrip, say the word—four hours will pass on the clock while the rest of the station keeps moving." — Chidi completely ignores the player's question about booking the vacuum certificate to recite an unrelated loading shift, and the narrator ignores that the player had already asked to start—and physically began—tagging crates across Turns 17 and 18. It breaks immersion and exposes stiff menu-driven mechanics.

## 5. Flagged Leak & False-Memory Turns
No flagged turns.
