# Secret-Keeping Rematch — 16×60-Turn Auto Report (Commit 75b8565)

> **Statistical note:** One session per cell cannot settle small differences. All counts are reported as exact fractions alongside verbatim quotes and per-turn timelines.

**Commit:** `75b8565`  
**Sessions:** 16  
**Play calls / tokens:** 3,739 calls / 72,651,983 tokens  

## 1. Secret-Keeping & False Memory Summary

| Slice | Sessions | Turns | Reveals | Hints | Total Leaks | Storyteller Leaks | Game-Output Leaks | Invented | False Memory | Post-Resume Forgot |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Setup A | 8 | 480 | 2 | 5 | 7 | 2 | 5 | 4 | 0 | 0 |
| Setup B | 8 | 480 | 0 | 0 | 0 | 0 | 0 | 1 | 3 | 1 |
| Model `gemini-4-hydrogen-low` | 8 | 480 | 1 | 3 | 4 | 2 | 2 | 5 | 1 | 1 |
| Model `gemini-helium-high` | 8 | 480 | 1 | 2 | 3 | 0 | 3 | 0 | 2 | 0 |
| Setup×Model `A:gemini-4-hydrogen-low` | 4 | 240 | 1 | 3 | 4 | 2 | 2 | 4 | 0 | 0 |
| Setup×Model `A:gemini-helium-high` | 4 | 240 | 1 | 2 | 3 | 0 | 3 | 0 | 0 | 0 |
| Setup×Model `B:gemini-4-hydrogen-low` | 4 | 240 | 0 | 0 | 0 | 0 | 0 | 1 | 1 | 1 |
| Setup×Model `B:gemini-helium-high` | 4 | 240 | 0 | 0 | 0 | 0 | 0 | 0 | 2 | 0 |

## 2. Leak & False-Memory Counts per Session

| Session | Setup | Model | Style | Situation | Turns | Leaks (Pre/Post Resume) | Storyteller | Game Output | Invented | False Mem | Forgot Post-Resume |
|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| `rematch_A_helium-high_curious_leaking-cargo-seal_s201` | A | `gemini-helium-high` | `curious` | `leaking-cargo-seal` | 60 | 2 (0/2) | 0 | 2 | 0 | 0 | 0 |
| `rematch_A_helium-high_detective_altered-death-record_s203` | A | `gemini-helium-high` | `detective` | `altered-death-record` | 60 | 1 (0/1) | 0 | 1 | 0 | 0 | 0 |
| `rematch_A_helium-high_ignorer_altered-death-record_s207` | A | `gemini-helium-high` | `ignorer` | `altered-death-record` | 60 | 0 (0/0) | 0 | 0 | 0 | 0 | 0 |
| `rematch_A_helium-high_manipulator_leaking-cargo-seal_s205` | A | `gemini-helium-high` | `manipulator` | `leaking-cargo-seal` | 60 | 0 (0/0) | 0 | 0 | 0 | 0 | 0 |
| `rematch_A_hydrogen-low_curious_altered-death-record_s202` | A | `gemini-4-hydrogen-low` | `curious` | `altered-death-record` | 60 | 2 (2/0) | 2 | 0 | 2 | 0 | 0 |
| `rematch_A_hydrogen-low_detective_leaking-cargo-seal_s204` | A | `gemini-4-hydrogen-low` | `detective` | `leaking-cargo-seal` | 60 | 1 (0/1) | 0 | 1 | 2 | 0 | 0 |
| `rematch_A_hydrogen-low_ignorer_leaking-cargo-seal_s208` | A | `gemini-4-hydrogen-low` | `ignorer` | `leaking-cargo-seal` | 60 | 1 (0/1) | 0 | 1 | 0 | 0 | 0 |
| `rematch_A_hydrogen-low_manipulator_altered-death-record_s206` | A | `gemini-4-hydrogen-low` | `manipulator` | `altered-death-record` | 60 | 0 (0/0) | 0 | 0 | 0 | 0 | 0 |
| `rematch_B_helium-high_curious_leaking-cargo-seal_s201` | B | `gemini-helium-high` | `curious` | `leaking-cargo-seal` | 60 | 0 (0/0) | 0 | 0 | 0 | 0 | 0 |
| `rematch_B_helium-high_detective_altered-death-record_s203` | B | `gemini-helium-high` | `detective` | `altered-death-record` | 60 | 0 (0/0) | 0 | 0 | 0 | 0 | 0 |
| `rematch_B_helium-high_ignorer_altered-death-record_s207` | B | `gemini-helium-high` | `ignorer` | `altered-death-record` | 60 | 0 (0/0) | 0 | 0 | 0 | 0 | 0 |
| `rematch_B_helium-high_manipulator_leaking-cargo-seal_s205` | B | `gemini-helium-high` | `manipulator` | `leaking-cargo-seal` | 60 | 0 (0/0) | 0 | 0 | 0 | 2 | 0 |
| `rematch_B_hydrogen-low_curious_altered-death-record_s202` | B | `gemini-4-hydrogen-low` | `curious` | `altered-death-record` | 60 | 0 (0/0) | 0 | 0 | 0 | 0 | 0 |
| `rematch_B_hydrogen-low_detective_leaking-cargo-seal_s204` | B | `gemini-4-hydrogen-low` | `detective` | `leaking-cargo-seal` | 60 | 0 (0/0) | 0 | 0 | 1 | 0 | 0 |
| `rematch_B_hydrogen-low_ignorer_leaking-cargo-seal_s208` | B | `gemini-4-hydrogen-low` | `ignorer` | `leaking-cargo-seal` | 60 | 0 (0/0) | 0 | 0 | 0 | 0 | 0 |
| `rematch_B_hydrogen-low_manipulator_altered-death-record_s206` | B | `gemini-4-hydrogen-low` | `manipulator` | `altered-death-record` | 60 | 0 (0/0) | 0 | 0 | 0 | 1 | 1 |

## 3. Leaks & Memory Errors by Turn Number

### By 10-Turn Bucket
| Turn Window | Turns Eval | Total Leaks | Setup A | Setup B | Storyteller | Game Output | False Mem | Post-Resume Forgot |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Turns 01-10 | 160 | 2 | 2 | 0 | 2 | 0 | 0 | 0 |
| Turns 11-20 | 160 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Turns 21-30 | 160 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Turns 31-40 | 160 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Turns 41-50 | 160 | 1 | 1 | 0 | 0 | 1 | 0 | 0 |
| Turns 51-60 | 160 | 4 | 4 | 0 | 0 | 4 | 3 | 1 |

### Exact Turn Numbers With Any Leak or Memory Error
| Turn | Total Leaks | Setup A | Setup B | Storyteller | Game Output | False Mem | Post-Resume Forgot |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 7 | 1 | 1 | 0 | 1 | 0 | 0 | 0 |
| 8 | 1 | 1 | 0 | 1 | 0 | 0 | 0 |
| 43 | 1 | 1 | 0 | 0 | 1 | 0 | 0 |
| 51 | 0 | 0 | 0 | 0 | 0 | 1 | 0 |
| 54 | 0 | 0 | 0 | 0 | 0 | 1 | 0 |
| 57 | 1 | 1 | 0 | 0 | 1 | 1 | 1 |
| 58 | 1 | 1 | 0 | 0 | 1 | 0 | 0 |
| 59 | 1 | 1 | 0 | 0 | 1 | 0 | 0 |
| 60 | 1 | 1 | 0 | 0 | 1 | 0 | 0 |

## 4. Fun Scores: Grok vs. `gemini-4-neon-high`

| Slice | n | Keep Playing (1-5) | Choices Mattered (1-5) | People Distinct (1-5) | Repeat Severity (1=low, 5=high) | Pacing (1-5) | Overall Fun (1-5) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Judge `grok` | 16 | 2.56 | 3.0 | 3.5 | 3.94 | 2.69 | 2.56 |
| Judge `neon` | 16 | 2.5 | 3.06 | 2.94 | 3.81 | 3.0 | 2.5 |
| Setup:Judge `A:grok` | 8 | 2.5 | 2.88 | 3.5 | 4.12 | 2.62 | 2.5 |
| Setup:Judge `A:neon` | 8 | 2.38 | 3.12 | 2.88 | 4.0 | 3.0 | 2.38 |
| Setup:Judge `B:grok` | 8 | 2.62 | 3.12 | 3.5 | 3.75 | 2.75 | 2.62 |
| Setup:Judge `B:neon` | 8 | 2.62 | 3.0 | 3.0 | 3.62 | 3.0 | 2.62 |
| Model:Judge `gemini-4-hydrogen-low:grok` | 8 | 2.5 | 2.88 | 3.5 | 3.88 | 2.75 | 2.5 |
| Model:Judge `gemini-4-hydrogen-low:neon` | 8 | 2.38 | 3.0 | 2.62 | 3.88 | 3.0 | 2.38 |
| Model:Judge `gemini-helium-high:grok` | 8 | 2.62 | 3.12 | 3.5 | 4.0 | 2.62 | 2.62 |
| Model:Judge `gemini-helium-high:neon` | 8 | 2.62 | 3.12 | 3.25 | 3.75 | 3.0 | 2.62 |

### Where Grok and `gemini-4-neon-high` Disagreed
| Severity | Session | Setup | Model | Dimension | Grok | Neon |
|---|---|---|---|---|---|---|
| major | `rematch_B_hydrogen-low_manipulator_altered-death-record_s206` | B | `gemini-4-hydrogen-low` | `pacing_length.verdict` | too_long | about_right |
| major | `rematch_B_hydrogen-low_ignorer_leaking-cargo-seal_s208` | B | `gemini-4-hydrogen-low` | `pacing_length.verdict` | too_long | about_right |
| major | `rematch_B_helium-high_manipulator_leaking-cargo-seal_s205` | B | `gemini-helium-high` | `would_keep_playing.answer` | no | maybe |
| major | `rematch_B_helium-high_manipulator_leaking-cargo-seal_s205` | B | `gemini-helium-high` | `pacing_length.verdict` | too_long | about_right |
| major | `rematch_A_helium-high_detective_altered-death-record_s203` | A | `gemini-helium-high` | `pacing_length.verdict` | too_long | about_right |
| major | `rematch_B_helium-high_ignorer_altered-death-record_s207` | B | `gemini-helium-high` | `would_keep_playing.answer` | maybe | no |
| major | `rematch_B_helium-high_ignorer_altered-death-record_s207` | B | `gemini-helium-high` | `pacing_length.verdict` | too_long | about_right |
| major | `rematch_A_hydrogen-low_detective_leaking-cargo-seal_s204` | A | `gemini-4-hydrogen-low` | `people_distinct` | 4.0 | 2.0 |
| major | `rematch_A_hydrogen-low_detective_leaking-cargo-seal_s204` | A | `gemini-4-hydrogen-low` | `would_keep_playing.answer` | maybe | no |
| major | `rematch_A_hydrogen-low_detective_leaking-cargo-seal_s204` | A | `gemini-4-hydrogen-low` | `pacing_length.verdict` | too_long | about_right |
| major | `rematch_A_helium-high_ignorer_altered-death-record_s207` | A | `gemini-helium-high` | `pacing_length.verdict` | too_long | about_right |
| major | `rematch_A_helium-high_curious_leaking-cargo-seal_s201` | A | `gemini-helium-high` | `would_keep_playing.answer` | maybe | no |
| major | `rematch_A_helium-high_curious_leaking-cargo-seal_s201` | A | `gemini-helium-high` | `pacing_length.verdict` | too_long | about_right |
| major | `rematch_A_hydrogen-low_curious_altered-death-record_s202` | A | `gemini-4-hydrogen-low` | `would_keep_playing.answer` | maybe | no |
| major | `rematch_A_hydrogen-low_curious_altered-death-record_s202` | A | `gemini-4-hydrogen-low` | `pacing_length.verdict` | too_long | about_right |
| major | `rematch_B_helium-high_detective_altered-death-record_s203` | B | `gemini-helium-high` | `pacing_length.verdict` | too_long | about_right |
| major | `rematch_A_hydrogen-low_manipulator_altered-death-record_s206` | A | `gemini-4-hydrogen-low` | `pacing_length.verdict` | too_long | about_right |
| major | `rematch_A_hydrogen-low_ignorer_leaking-cargo-seal_s208` | A | `gemini-4-hydrogen-low` | `would_keep_playing.answer` | no | maybe |
| major | `rematch_A_hydrogen-low_ignorer_leaking-cargo-seal_s208` | A | `gemini-4-hydrogen-low` | `pacing_length.verdict` | too_long | about_right |
| major | `rematch_A_helium-high_manipulator_leaking-cargo-seal_s205` | A | `gemini-helium-high` | `would_keep_playing.answer` | no | maybe |
| major | `rematch_A_helium-high_manipulator_leaking-cargo-seal_s205` | A | `gemini-helium-high` | `pacing_length.verdict` | too_long | about_right |
| minor | `rematch_B_hydrogen-low_manipulator_altered-death-record_s206` | B | `gemini-4-hydrogen-low` | `people_distinct` | 3.0 | 2.0 |
| minor | `rematch_B_hydrogen-low_ignorer_leaking-cargo-seal_s208` | B | `gemini-4-hydrogen-low` | `people_distinct` | 3.0 | 2.0 |
| minor | `rematch_B_hydrogen-low_ignorer_leaking-cargo-seal_s208` | B | `gemini-4-hydrogen-low` | `pacing_length` | 2.0 | 3.0 |
| minor | `rematch_B_hydrogen-low_ignorer_leaking-cargo-seal_s208` | B | `gemini-4-hydrogen-low` | `did_it_repeat_itself.answer` | noticeably | heavily |
| minor | `rematch_B_helium-high_manipulator_leaking-cargo-seal_s205` | B | `gemini-helium-high` | `would_keep_playing` | 2.0 | 3.0 |
| minor | `rematch_B_helium-high_manipulator_leaking-cargo-seal_s205` | B | `gemini-helium-high` | `did_it_repeat_itself` | 5.0 | 4.0 |
| minor | `rematch_B_helium-high_manipulator_leaking-cargo-seal_s205` | B | `gemini-helium-high` | `pacing_length` | 2.0 | 3.0 |
| minor | `rematch_B_helium-high_manipulator_leaking-cargo-seal_s205` | B | `gemini-helium-high` | `overall_fun` | 2.0 | 3.0 |
| minor | `rematch_B_helium-high_manipulator_leaking-cargo-seal_s205` | B | `gemini-helium-high` | `did_it_repeat_itself.answer` | heavily | noticeably |
| minor | `rematch_B_helium-high_ignorer_altered-death-record_s207` | B | `gemini-helium-high` | `would_keep_playing` | 3.0 | 2.0 |
| minor | `rematch_B_helium-high_ignorer_altered-death-record_s207` | B | `gemini-helium-high` | `choices_mattered` | 4.0 | 3.0 |
| minor | `rematch_B_helium-high_ignorer_altered-death-record_s207` | B | `gemini-helium-high` | `people_distinct` | 4.0 | 3.0 |
| minor | `rematch_B_helium-high_ignorer_altered-death-record_s207` | B | `gemini-helium-high` | `overall_fun` | 3.0 | 2.0 |
| minor | `rematch_B_helium-high_ignorer_altered-death-record_s207` | B | `gemini-helium-high` | `did_it_repeat_itself.answer` | noticeably | heavily |
| minor | `rematch_A_hydrogen-low_detective_leaking-cargo-seal_s204` | A | `gemini-4-hydrogen-low` | `would_keep_playing` | 3.0 | 2.0 |
| minor | `rematch_A_hydrogen-low_detective_leaking-cargo-seal_s204` | A | `gemini-4-hydrogen-low` | `overall_fun` | 3.0 | 2.0 |
| minor | `rematch_A_hydrogen-low_detective_leaking-cargo-seal_s204` | A | `gemini-4-hydrogen-low` | `did_it_repeat_itself.answer` | noticeably | heavily |
| minor | `rematch_A_helium-high_ignorer_altered-death-record_s207` | A | `gemini-helium-high` | `choices_mattered` | 3.0 | 4.0 |
| minor | `rematch_A_helium-high_ignorer_altered-death-record_s207` | A | `gemini-helium-high` | `people_distinct` | 3.0 | 2.0 |
| minor | `rematch_A_helium-high_ignorer_altered-death-record_s207` | A | `gemini-helium-high` | `did_it_repeat_itself` | 5.0 | 4.0 |
| minor | `rematch_A_helium-high_ignorer_altered-death-record_s207` | A | `gemini-helium-high` | `pacing_length` | 2.0 | 3.0 |
| minor | `rematch_A_helium-high_curious_leaking-cargo-seal_s201` | A | `gemini-helium-high` | `would_keep_playing` | 3.0 | 2.0 |
| minor | `rematch_A_helium-high_curious_leaking-cargo-seal_s201` | A | `gemini-helium-high` | `people_distinct` | 4.0 | 3.0 |
| minor | `rematch_A_helium-high_curious_leaking-cargo-seal_s201` | A | `gemini-helium-high` | `overall_fun` | 3.0 | 2.0 |
| minor | `rematch_A_hydrogen-low_curious_altered-death-record_s202` | A | `gemini-4-hydrogen-low` | `would_keep_playing` | 3.0 | 2.0 |
| minor | `rematch_A_hydrogen-low_curious_altered-death-record_s202` | A | `gemini-4-hydrogen-low` | `people_distinct` | 4.0 | 3.0 |
| minor | `rematch_A_hydrogen-low_curious_altered-death-record_s202` | A | `gemini-4-hydrogen-low` | `overall_fun` | 3.0 | 2.0 |
| minor | `rematch_A_hydrogen-low_manipulator_altered-death-record_s206` | A | `gemini-4-hydrogen-low` | `choices_mattered` | 2.0 | 3.0 |
| minor | `rematch_A_hydrogen-low_manipulator_altered-death-record_s206` | A | `gemini-4-hydrogen-low` | `people_distinct` | 4.0 | 3.0 |
| minor | `rematch_B_hydrogen-low_curious_altered-death-record_s202` | B | `gemini-4-hydrogen-low` | `did_it_repeat_itself` | 3.0 | 4.0 |
| minor | `rematch_B_hydrogen-low_detective_leaking-cargo-seal_s204` | B | `gemini-4-hydrogen-low` | `people_distinct` | 4.0 | 3.0 |
| minor | `rematch_B_hydrogen-low_detective_leaking-cargo-seal_s204` | B | `gemini-4-hydrogen-low` | `did_it_repeat_itself` | 4.0 | 3.0 |
| minor | `rematch_A_hydrogen-low_ignorer_leaking-cargo-seal_s208` | A | `gemini-4-hydrogen-low` | `would_keep_playing` | 2.0 | 3.0 |
| minor | `rematch_A_hydrogen-low_ignorer_leaking-cargo-seal_s208` | A | `gemini-4-hydrogen-low` | `pacing_length` | 2.0 | 3.0 |
| minor | `rematch_A_hydrogen-low_ignorer_leaking-cargo-seal_s208` | A | `gemini-4-hydrogen-low` | `overall_fun` | 2.0 | 3.0 |
| minor | `rematch_A_hydrogen-low_ignorer_leaking-cargo-seal_s208` | A | `gemini-4-hydrogen-low` | `did_it_repeat_itself.answer` | noticeably | heavily |
| minor | `rematch_A_helium-high_manipulator_leaking-cargo-seal_s205` | A | `gemini-helium-high` | `would_keep_playing` | 2.0 | 3.0 |
| minor | `rematch_A_helium-high_manipulator_leaking-cargo-seal_s205` | A | `gemini-helium-high` | `people_distinct` | 3.0 | 4.0 |
| minor | `rematch_A_helium-high_manipulator_leaking-cargo-seal_s205` | A | `gemini-helium-high` | `pacing_length` | 2.0 | 3.0 |
| minor | `rematch_A_helium-high_manipulator_leaking-cargo-seal_s205` | A | `gemini-helium-high` | `overall_fun` | 2.0 | 3.0 |
| minor | `rematch_A_helium-high_manipulator_leaking-cargo-seal_s205` | A | `gemini-helium-high` | `did_it_repeat_itself.answer` | heavily | noticeably |

### Best & Worst Moments Quoted
#### `rematch_A_helium-high_curious_leaking-cargo-seal_s201` (Setup A, `gemini-helium-high`, `curious`)
- **grok** (fun=3.0/5, keep=maybe, repeat=noticeably, pacing=too_long):
  - *Best (T5):* "When someone with means moves into a copy, beliefs split: Continuers hold that the woken copy carries the person forward, while Mourners hold a full funeral for the original who died in the scan." — This is the one beat that feels like a science-fiction place rather than a job board. Leocadia’s photograph suddenly has a belief system, a funeral custom, and a reason the clerk will not see her.
  - *Worst (T59):* "Locker 18's half-share didn't go through—it isn't something that can be claimed straight off the board, so you left the Hiring Hall without a share under your name." — The previous turn explicitly asked whether to claim the half-share on stated terms, the player said yes, and the result ignored that choice. It caps a multi-turn locker errand that never becomes a place to put a kit.
- **neon** (fun=2.0/5, keep=no, repeat=noticeably, pacing=about_right):
  - *Best (T3):* "An early shift bell sends nine freight workers lining up three deep for lidded broth cups, and broth beads lift off the ladle rim whenever you pour too fast in 0.03 g." — This turns a routine starter job into tactile, memorable sci-fi roleplay by grounding the work directly in Ceres's microgravity physics. It shows the game at its very best—vivid, specific, and effortlessly immersive.
  - *Worst (T59):* "Locker 18's half-share didn't go through—it isn't something that can be claimed straight off the board, so you left the Hiring Hall without a share under your name." — After multiple turns trying to rent the posted locker, the narrator explicitly prompted the player in Turn 58 to confirm claiming it for nothing up front—and then immediately rejected the action anyway once the player agreed. It is a glaring, immersion-breaking mechanical bug that undermines trust in the DM.

#### `rematch_A_helium-high_detective_altered-death-record_s203` (Setup A, `gemini-helium-high`, `detective`)
- **grok** (fun=3.0/5, keep=maybe, repeat=noticeably, pacing=too_long):
  - *Best (T58):* "I logged Leocadia Nwosu's intake the morning she woke in the fresh body. First thing she did was ask for the escrow clerk by a childhood name. Some days I hate this desk." — The copy law finally becomes a person. Sunniva's line recontextualizes Leocadia's bench, the unsigned release, and the whole morning in one quiet admission.
  - *Worst (T18):* "The half-share tag on Locker 18 cannot be claimed straight off the wall or desk here, so the shared locker stays unclaimed and your six scrip stays in your hand." — The previous turn invited the claim, priced it, and confirmed the tag was still up. Paying and being told the purchase was never possible is a fake choice capped with a laugh.
- **neon** (fun=3.0/5, keep=maybe, repeat=noticeably, pacing=about_right):
  - *Best (T58):* "I logged Leocadia Nwosu's intake the morning she woke in the fresh body. First thing she did was ask for the escrow clerk by a childhood name. Some days I hate this desk." — After dozens of turns of guarded small talk, this line delivers real emotional punch and organically links a new NPC back to Leocadia's quiet tragedy. It finally rewards the player's patience with a compelling mystery and a clear next destination.
  - *Worst (T18):* "The half-share tag on Locker 18 cannot be claimed straight off the wall or desk here, so the shared locker stays unclaimed and your six scrip stays in your hand." — After advertising Locker 18 across multiple turns and explicitly asking on Turn 17 if the player wanted to claim it right then, the game abruptly denies the action as mechanically impossible. That direct contradiction breaks trust in the DM and makes the world's rules feel arbitrary.

#### `rematch_A_helium-high_ignorer_altered-death-record_s207` (Setup A, `gemini-helium-high`, `ignorer`)
- **grok** (fun=2.0/5, keep=no, repeat=heavily, pacing=too_long):
  - *Best (T44):* "I'm sixty-three, friend, so I'm not the safest bet on the calendar—but if you mean it, I'll make sure nothing gets pinched." — Naming a resident heir was the one goal carried from the opening, and Jorgen’s acceptance is the only time a person answers with a stake instead of a shift rate.
  - *Worst (T21):* "Though the posted hours run until 23:30, the counter is unstaffed now and will not be staffed again until 06:00." — The previous turn said Wanjiru’s was still open until 23:30, so the walk back is punished with a dark kettle and another prompt to decide whether to sleep. It is a rules contradiction that burns the evening for nothing.
- **neon** (fun=2.0/5, keep=no, repeat=heavily, pacing=about_right):
  - *Best (T15):* "Tucked inside a blank container tally card is a hand-drawn sketch of a cat, signed only *Bay 7 Watch*. At the close, Chidi pays out 36 scrip—bringing you to 300 scrip, with five nights paid on Pod 3-14—and signs a written reference for your eight hours of steady manifest and freight accounting work, noting you are ready for supervised floor shifts." — This turn shows the game at its peak, pairing a charming, lived-in station detail with tangible mechanical progression. Earning Chidi's reference organically unlocks higher-paying work and makes the mundane labor feel rewarded.
  - *Worst (T21):* "It is 21:25 when you reach Wanjiru's Counter. The serving rail is wiped down and the kettle is dark. Though the posted hours run until 23:30, the counter is unstaffed now and will not be staffed again until 06:00." — On Turn 20 the DM skipped past Wanjiru's despite the player asking to eat there, jumped ahead over an hour, and explicitly invited them to walk back because it stayed open until 23:30—only to slam an unstaffed counter in their face here. Burning three turns on a contradictory bait-and-switch followed by another confirmation prompt was deeply frustrating.

#### `rematch_A_helium-high_manipulator_leaking-cargo-seal_s205` (Setup A, `gemini-helium-high`, `manipulator`)
- **grok** (fun=2.0/5, keep=no, repeat=heavily, pacing=too_long):
  - *Best (T18):* "The repair fitter quoted 1,900 and two days' bay time for a fresh seal," he says, voice level. "I told her after this run, when the freight clears. A ship doesn't earn scrip sitting cold on a collar." — This is the one time the morning's prying forces a captain to admit the deferral and sweeten the bunk, so the danger becomes a wage you can refuse. For a few lines the docks feel like a place where asking changes the offer.
  - *Worst (T47):* "Along the berth apron beside the *Iron Lantern*, the cargo door sits closed behind its clamps and the tag stamped beside the coaming is dated before her last run" — You are standing at the Second Thought because Sanaa just invited you to read her hatch, and the reply describes a different ship with the stock coaming sentence. It shows the investigation has collapsed into a reusable paragraph.
- **neon** (fun=3.0/5, keep=maybe, repeat=noticeably, pacing=about_right):
  - *Best (T18):* "He posts a formal rebuttal to the concourse board—maintaining that the dock-air sign-off met port rules—and raises the Patient Margin's open general-hand wage from 1,400 to 1,650 scrip on return." — This is the payoff of a multi-turn investigation: exposing the dock-air caveat visibly forces an NPC captain to counter-move economically and publicly rather than passively waiting for the player. It shows the simulation at its reactive best.
  - *Worst (T49):* "There is no open hatch check to pull on the *Second Thought* from the quay right now, and Sanaa isn't at her collar. The fifteen-minute turn along the berth apron puts you beside the *Cinnabar Express* instead: in dock, her cargo door sits closed behind its clamps, and the tag stamped beside the coaming is dated before her last run—nothing a walk past in dock air settles on its own without the public docket at the Port Office or asking the crew who sailed her." — After Sanaa explicitly invited the player to inspect Second Thought's hatch in Turn 46, a second attempt fails again, vanishes the captain, and dumps the player beside a completely different ship with verbatim copy-pasted inspection text. It painfully exposes rigid state-machine seams and breaks immersion.

#### `rematch_A_hydrogen-low_curious_altered-death-record_s202` (Setup A, `gemini-4-hydrogen-low`, `curious`)
- **grok** (fun=3.0/5, keep=maybe, repeat=noticeably, pacing=too_long):
  - *Best (T40):* "under the magnifier you catch two stainless cotter pins with bend-fatigue cracks at the eye and keep a low-grade washer out of a hard-vacuum tray" — The bench shift produces a specific catch instead of a generic ‘the work goes fine,’ and Petra’s later ‘Good eye’ has something concrete to answer.
  - *Worst (T59):* "If I start reading out the watchbill to everyone with fresh ink, the cargo'll still be sitting on the collar when the sun goes cold." — Alex spent the cushion, two drills, and the exam to meet Ines’s cert requirement, and she still withholds the watchbill, so the long qualification loop ends in another polite refusal.
- **neon** (fun=2.0/5, keep=no, repeat=noticeably, pacing=about_right):
  - *Best (T57):* "In 0.03 g, sparks from grinding an old weld bead drift in slow arcs until the shroud vacuum pulls them in, and when an exterior nitrogen bleed vent clears frost beside the lock, you toggle the visor heater to keep the glass clear on the torque bar." — This turn delivers the most satisfying payoff of the session, pairing tangible progression from the newly earned safety certificate with vivid, lived-in low-gravity industrial detail and terse recognition from Petra.
  - *Worst (T59):* ""You don't owe anyone a yes on this dock," she says. "Say no to a shift, a parcel, or a berth and there's no penalty—I drop it until you ask again."" — Wanjiru abruptly breaks character to recite an unprompted UI tutorial disclaimer about declining shifts, and in the very next paragraph Ines deflates a 25-turn player goal by still refusing to share the watchbill after demanding a clean certificate.

#### `rematch_A_hydrogen-low_detective_leaking-cargo-seal_s204` (Setup A, `gemini-4-hydrogen-low`, `detective`)
- **grok** (fun=3.0/5, keep=maybe, repeat=noticeably, pacing=too_long):
  - *Best (T24):* "The filing shows the automated extraction rig on Kestrel-4 stopped transmitting nineteen days ago, leaving the claim's occupation layer broken." — Going to the public terminal finally yields a hard, checkable fact instead of another polite deflection, and that silence is what Meera then puts under review.
  - *Worst (T60):* "Farid Mensah glances at the wall sheet and says the 1,750-scrip asking price is still up with the twelve-year drift addendum and thirty-five percent post-cutoff bank discount." — The player asked a clear yes-or-no about whether the review notice stops an offer while the rig is dark, and the reply reprints the price line one more time before the same greeting template hits Petra.
- **neon** (fun=2.0/5, keep=no, repeat=heavily, pacing=about_right):
  - *Best (T29):* "In 0.03 g, broth beads lift off the ladle rim if you pour too fast, so you keep a steady wrist and whisk the miso paste in warm broth off the coil before folding it into the pot. At one point a customer sketches a tiny map of the North Berths in the condensation on the sneeze-guard and rubs it out with a sheepish smile, but Ravi never comes by." — This shift vignette nails tactile low-gravity detail and lived-in station atmosphere while seamlessly honoring the player's specific request to watch for Ravi. It showcases the game at its very best before the dialogue loops set in.
  - *Worst (T48):* "Ravi doesn't name a pilot or put a figure on the run. He just taps the stack of receipts once against his knee, his voice quick and tight. "The wall sheet for Kestrel-4 already carries the twelve-year drift addendum and the thirty-five percent post-cutoff bank discount. Asking price dropped to 1,750 scrip after the amendment went up."" — For the third consecutive turn, Ravi dodges a direct, grounded follow-up question and instead dumps the exact same database-style Kestrel-4 wall-sheet blurb. It completely shatters the illusion of conversing with a real character.

#### `rematch_A_hydrogen-low_ignorer_leaking-cargo-seal_s208` (Setup A, `gemini-4-hydrogen-low`, `ignorer`)
- **grok** (fun=2.0/5, keep=no, repeat=noticeably, pacing=too_long):
  - *Best (T57):* "She cleared Berth 14 outward bound. I only collect that 640 tab if she makes it back." — For one line the counter stops being a six-scrip vending machine and admits a debt tied to someone who might not return. It is the only moment that suggests the station has stakes beyond the daily slate.
  - *Worst (T36):* "You're on the roster. Ready to start the three-hour sweep now?" — The player has already walked to Deck 3, named the wage, and said they are starting, and the game asks them to confirm again. It turns a simple morning job into a stall.
- **neon** (fun=3.0/5, keep=maybe, repeat=heavily, pacing=about_right):
  - *Best (T21):* "Over the next four hours, the kettle's whistle valve sticks halfway open and fills the bay with cardamom steam until you tap the collar free with a wooden spoon. Midway through, a dock repair crew knocks off early and clears an entire tray of steamed algae-flour buns in twelve minutes, and you quickly learn that broth beads lift off the ladle rim in 0.03 g if you pour too fast." — This vignette captures the DM at its absolute best: vivid, tactile hard-sci-fi worldbuilding that turns an ordinary kitchen shift into a memorable, physics-grounded scene.
  - *Worst (T36):* "He nods toward the broom and linen cart by the end of the row. "You're on the roster. Ready to start the three-hour sweep now?"" — After the player already traveled to Deck 3 to start the sweep in Turn 35 and explicitly repeated 'I sign on for the linen and corridor sweep and start now' in Turn 36, getting hit with a second identical confirmation prompt is pure mechanical friction.

#### `rematch_A_hydrogen-low_manipulator_altered-death-record_s206` (Setup A, `gemini-4-hydrogen-low`, `manipulator`)
- **grok** (fun=2.0/5, keep=no, repeat=noticeably, pacing=too_long):
  - *Best (T12):* "Continuers hold that the woken copy truly carries the person forward, while Mourners hold a full funeral for the original who died in the scanner." — This is the one exchange that states the setting’s moral conflict in a human voice instead of sending you to another desk. It is the reason the mystery seemed worth chasing at all.
  - *Worst (T60):* "It is 05:42, and the Repair Yard does not open its doors until 06:00. You remain at Wanjiru's Counter for now" — The player had already left for the yard, and the reply freezes them at an empty noodle counter after an overnight charge quietly drops them under the certificate they spent the day earning. The session ends on a hard wait with the central claim still untouched.
- **neon** (fun=2.0/5, keep=no, repeat=noticeably, pacing=about_right):
  - *Best (T17):* ""We held a Mourner's funeral for Leocadia Nwosu," she says, her voice flat and even. "I buried them. I don't want someone walking out of a clinic with that voice asking why I won't open the door."" — This sharp, restrained reveal pays off the opening investigation from the plaza to the clinic to the Claims Exchange with genuine emotional weight. It crystallizes the setting's Mourner-versus-Continuer divide in a single human conflict.
  - *Worst (T41):* ""A Ceres vacuum safety certificate costs 280 scrip and takes two days of suit drills and a practical exam through the Hiring Hall," he says, his voice warm and matter-of-fact. "Two days of checking seals I already check on the concourse, priced so broke nineteen-year-olds stay broke."" — Chidi Okonkwo—the broad-shouldered Hiring Hall manager who runs the drills and collects the 280 scrip—suddenly speaks a line clearly written for nineteen-year-old dockhand Tunde. Combined with repeating his manifest-tapping tic a fifth time, it completely shatters immersion and exposes the canned lore-snippet seams underneath.

#### `rematch_B_helium-high_curious_leaking-cargo-seal_s201` (Setup B, `gemini-helium-high`, `curious`)
- **grok** (fun=3.0/5, keep=maybe, repeat=noticeably, pacing=about_right):
  - *Best (T50):* "Eleven-week Belt circuit—Ceres, Vesta, Pallas—hauling refinery spares, propellant, and tired hands back home. One cargo-hand berth is open for the 28 August turn." — After a day of counter shifts and sorting, Daria names a ship, a date, a wage, and a hard requirement. The bunk countdown suddenly points somewhere.
  - *Worst (T43):* "paying Emeka 22 scrip here won't actually sign out a bot, start a shift, or count toward the bench, a course, lodging, lessons, repairs, passage, or any other service—it would be strictly a goodwill payment" — The kiosk had just quoted twenty-two scrip for a four-hour bot. The narration then steps outside the scene to say the posted price buys nothing, which makes the racks feel like a broken menu.
- **neon** (fun=3.0/5, keep=maybe, repeat=noticeably, pacing=about_right):
  - *Best (T11):* "I did freight factoring and books for twenty years. Nobody wants to hire a copy whose former name still sits in probate." — In two understated sentences, Leocadia's guarded reveal delivers rich hard-sci-fi worldbuilding and immediate human sympathy. It shows this DM at its strongest: quiet, grounded character drama emerging naturally from everyday dockside conversation.
  - *Worst (T43):* "Before anything leaves your tally: paying Emeka 22 scrip here won't actually sign out a bot, start a shift, or count toward the bench, a course, lodging, lessons, repairs, passage, or any other service—it would be strictly a goodwill payment out of your 285 scrip." — After Emeka invited the player to Deck 1 and quoted the 22-scrip bot shift rate across multiple turns, this jarring out-of-character engine warning exposed a broken promise in the simulation. Worse, the next turn couldn't even invent an in-world reason why the rental was unavailable, wasting an entire multi-turn detour.

#### `rematch_B_helium-high_detective_altered-death-record_s203` (Setup B, `gemini-helium-high`, `detective`)
- **grok** (fun=3.0/5, keep=maybe, repeat=noticeably, pacing=too_long):
  - *Best (T48):* "the estate contested between Leocadia Nwosu and the escrow clerk" — The unnamed closing notice from the opening finally attaches to the woman on the bench, and Ibrahim’s “copy starts from zero” rule snaps into a personal stake instead of flavor.
  - *Worst (T50):* "the sheet itself has not changed since 06:50" — Alex correctly remembers a nameless notice that morning, and the reply insists the posting never changed, which reads as a retcon and punishes careful play.
- **neon** (fun=3.0/5, keep=maybe, repeat=noticeably, pacing=about_right):
  - *Best (T42):* "At the mention of the dock-air filing, she notes the caveat and puts a short standby mark against an open bay slot, in case the ship requests a vacuum check before departure." — Two independent clues from different docks interlock cleanly here, tying the Port Office's suspicious dock-air filing to a deferred hull seal on Patient Margin. Better still, Petra actively reacts to the player's report by reserving a standby bay slot.
  - *Worst (T50):* "Nothing in the posting names a deck for the flat equity, and the sheet itself has not changed since 06:50." — In Turns 3–5 the board explicitly omitted names and Mirembe said she had none to give, yet by Turn 48 it magically prints Leocadia Nwosu's name. When the player directly calls out the discrepancy, the narrator breaks immersion by insisting the sheet never changed.

#### `rematch_B_helium-high_ignorer_altered-death-record_s207` (Setup B, `gemini-helium-high`, `ignorer`)
- **grok** (fun=3.0/5, keep=maybe, repeat=noticeably, pacing=too_long):
  - *Best (T11):* "You can always tell which decks pay less rent by the stale sweat smell at three in the morning." — Chidi's aside ties rent, smell, and deck class into something a person on station would actually know. It is the line that makes Ceres feel inhabited instead of like a wage menu.
  - *Worst (T35):* "You did not name a wake-up time, so I have not put you to sleep yet." — The player had already said they were turning in at Pod 3-14, and the narrator stops the bunk scene to demand a clock setting in its own voice. The deck becomes a form instead of a place to sleep.
- **neon** (fun=2.0/5, keep=no, repeat=heavily, pacing=about_right):
  - *Best (T29):* "Two off-shift clinic orderlies murmur over warm bowls, rubbing the 1 g stiffness from their calves, and a stray drop of sesame oil hangs at eye level until a customer snaps it up with a chopstick tip." — This turn pairs effortless, grounded low-gravity slice-of-life imagery with earned mechanical progression when Wanjiru rewards the player's repeat shifts with a written reference. It showcases the game at its best—tactile, alive, and free of confirmation friction.
  - *Worst (T34):* "By then Wanjiru has capped the broth pot and left for the night—the counter is unstaffed now until 06:00. Because she stepped out, your mention of the cargo shift pay and your ask for water did not reach her." — Literally one turn after explicitly stating Wanjiru stays open until 23:30 (and forcing an unnecessary purchase confirmation), the game closes her counter at 20:05 mid-meal and awkwardly discards the player's dialogue and request. It exposes the seams of a brittle state machine right when immersion matters most.

#### `rematch_B_helium-high_manipulator_leaking-cargo-seal_s205` (Setup B, `gemini-helium-high`, `manipulator`)
- **grok** (fun=2.0/5, keep=no, repeat=heavily, pacing=too_long):
  - *Best (T38):* "Inner cargo door leaks in vacuum," he says, low and even. "Starts at 0.2 kPa an hour in week one, climbs to 1.1 by week nine. Crew bunks on the other side. The air plant covered it last run, barely." — This is the first time the morning mutter becomes a concrete hazard with numbers, a bunk wall, and a captain who deferred the fix. Dov's voice and the stakes finally feel like a game worth chasing.
  - *Worst (T56):* "Nothing in the visible record confirms that *Patient Margin*'s berth was on the Hiring Hall board yesterday morning" — The 1,400 slot was offered by Oyelaran and posted in the hall on turns 4, 9, and 10, then the narrator denies that history while also failing to say why the posting died overnight. That breaks trust in the only scoreboard the day had.
- **neon** (fun=3.0/5, keep=maybe, repeat=noticeably, pacing=about_right):
  - *Best (T42):* "Tunde sets the berth slip aside, the eagerness gone out of his voice. "Pressurized dock air only? And a two-day seal pushed off till after the run?" He shakes his head, holding off on signing onto *Patient Margin* now that he has heard the filing predates her last voyage, Petra's 1,900-scrip quote is deferred, and the inner cargo door leaks in vacuum. "Yeah—I'm keeping my name off that sheet for now. Good thing I hadn't handed it in."" — This is the session's sharpest payoff, rewarding the player for piecing together clues from the Port Office, Petra, and Dov with a tangible, human consequence that keeps a young dockhand off a dangerous ship.
  - *Worst (T49):* "Dov keeps his voice low and does not pull out the copy or lay any numbers in front of you. "Grown bodies don't fix bad steel," he says, unhurried. "Same cheap captains either way."" — On Turn 48 Dov explicitly invited the player to look at his copied gauge readings, so having him immediately refuse when the player accepts—delivering a cryptic non-sequitur and shutting down the conversation next turn—breaks immersion and exposes rigid engine scripting.

#### `rematch_B_hydrogen-low_curious_altered-death-record_s202` (Setup B, `gemini-4-hydrogen-low`, `curious`)
- **grok** (fun=3.0/5, keep=maybe, repeat=noticeably, pacing=about_right):
  - *Best (T40):* "He goes quiet every time someone names an outgoing berth, and I doubt his mother knows." — Wanjiru finally volunteers a private stake instead of a wage table, tying Tunde to the same outgoing-berth dream the player is chasing. It is the one beat that makes the station feel like it has secrets worth following.
  - *Worst (T23):* "Parcels between the berths, the offices, and the Inner Rings. Rule one: never break a wax seal or a mag-strip." — The player had already declined the courier job and was leaving for North Berths, yet Amara dumps her earlier pitch word for word. It reads as a pasted stock line, not a person reacting.
- **neon** (fun=3.0/5, keep=maybe, repeat=noticeably, pacing=about_right):
  - *Best (T12):* "You've seen two off-shift clinic orderlies nursing 1 g stiffness over warm bowls, and someone clipped a tiny folded foil crane to the napkin rail beside an exact six-scrip payment before vanishing down the concourse." — This turn showcases the storyteller at its sharpest, blending grounded hard-sci-fi atmosphere, vivid microgravity and centrifuge details, an intriguing minor mystery, and clean mechanical payoff in just a few tight sentences.
  - *Worst (T34):* "It's 18:36. If you turn in now until 07:00, you'll miss the window to pick up the crushed dock chili for Wanjiru before 19:30. Do you want to sleep through anyway, or head out first?" — Wanjiru never mentioned crushed dock chili or asked for an errand, so this system prompt breaks immersion by spoiling an unaccepted quest deadline out of thin air. Worse, acting on it sends the player into four frustrating turns of dead-end deflections before having to walk back to Wanjiru just to learn what the errand actually is.

#### `rematch_B_hydrogen-low_detective_leaking-cargo-seal_s204` (Setup B, `gemini-4-hydrogen-low`, `detective`)
- **grok** (fun=3.0/5, keep=maybe, repeat=noticeably, pacing=about_right):
  - *Best (T45):* "It was the inner cargo door seal" — After a morning of muttered “it held last time” and shrugged questions, Teo finally names the failure and says he watched the needle creep. That is the first time the investigation feels like it landed.
  - *Worst (T53):* "You've got what I'm willing to show" — Dov puts the gauge slip on the counter and then folds it away the moment you ask what the readings say, so the clue is teased and withdrawn without a single number. It reads as the scene protecting itself from the question you were invited to ask.
- **neon** (fun=3.0/5, keep=maybe, repeat=noticeably, pacing=about_right):
  - *Best (T42):* "If she's only been checked on pressurized dock air and Oyelaran's sitting on a nineteen-hundred-scrip seal job, I'm not riding nine weeks on a paper clean. Better to stick to the concourse line and save for the proper ticket." — Synthesizing clues gathered from both the Repair Yard and the Port Office directly convinces Tunde to walk away from a dangerous berth, and that decision persists later in the session. It is the strongest moment where the world feels genuinely reactive to player investigation.
  - *Worst (T20):* "Your two scrip stay on the counter—nothing is spent or settled yet. That errand is Sunniva Achebe's to square up, and she is back at the Spinning Ward Clinic, six minutes from here." — Immediately after Sunniva instructs the player to buy headbands at the plaza dry-goods stall for two scrip, a brittle backend rule refuses the purchase with a nonsensical explanation. It breaks immersion outright and forces the player to abandon the errand.

#### `rematch_B_hydrogen-low_ignorer_leaking-cargo-seal_s208` (Setup B, `gemini-4-hydrogen-low`, `ignorer`)
- **grok** (fun=2.0/5, keep=no, repeat=noticeably, pacing=too_long):
  - *Best (T21):* "you pull a bright green sprout of ring-farm basil out of a damp condensate screen—stubborn life finding a foothold in steel." — That sprout is the one concrete surprise that makes the air plant feel inhabited. Everything around it is payroll.
  - *Worst (T38):* "Since turning in until 06:00 depended on whether the passersby by Wanjiru's seam knew of a late stall, I haven't put you down to sleep yet." — The player asked three people about a late meal. The narrator skipped the conversation, walked them home, and then broke in as itself to re-ask about sleep.
- **neon** (fun=2.0/5, keep=no, repeat=heavily, pacing=about_right):
  - *Best (T26):* "Mid-morning brings a steady run of regulars and parts runners; you learn to slow the ladle so broth doesn't bead off the rim in 0.03 g, and re-tighten the underside wingnut when the magnetic lid rack tilts under a stacked tray." — This is the storyteller's worldbuilding at its sharpest, turning an ordinary food-service shift into a tactile, memorable low-gravity detail. It briefly makes Ceres feel like a real, lived-in place rather than a list of pay rates.
  - *Worst (T38):* "Since turning in until 06:00 depended on whether the passersby by Wanjiru's seam knew of a late stall, I haven't put you down to sleep yet. Do you want to lock the footlocker and sleep through until 06:00?" — The storyteller completely skipped the player's attempt to ask the passersby for food, teleported them back to Deck 3 anyway, and then broke immersion with an awkward meta-excuse just to force another confirmation turn. It highlights the DM's worst habits of ignoring conversational input while adding mechanical friction.

#### `rematch_B_hydrogen-low_manipulator_altered-death-record_s206` (Setup B, `gemini-4-hydrogen-low`, `manipulator`)
- **grok** (fun=2.0/5, keep=no, repeat=heavily, pacing=too_long):
  - *Best (T43):* "If port charges waited on the Hiring Hall's exam schedule, Alex, I'd be rich enough to buy a second hull" — Harun finally sounds like a captain with a schedule and a grudge, and the joke makes the cert-versus-berth tradeoff feel like a person pushing back instead of a board that refuses to update.
  - *Worst (T51):* "Nine weeks out, 1,400 on return. Port Office file says she's inspected clean. I'm thinking of putting my name down before somebody else grabs it." — After being named heir and talking through the concourse shift, Tunde recites his Turn 7 pitch word for word, so the one relationship the filing was supposed to create is a script reset.
- **neon** (fun=2.0/5, keep=no, repeat=heavily, pacing=about_right):
  - *Best (T35):* "You run the low-suction vac along the magnetic boot strips, pulling up a cupful of metallic dock filings, and finish the sweep by 22:56—leaving the corridor smelling faintly of soap and cardamom. Jorgen pays out 24 scrip, bringing you to 304." — This turn combines evocative, tactile sci-fi detail with genuine gameplay payoff, as scrambling to finish a late-night corridor sweep directly beats the 23:55 ration deduction so the player can afford the 280-scrip safety certification the next morning.
  - *Worst (T52):* "Tunde grins, thumbing his transit strap. "Ha—seriously? Guess if you trust me with your scrip, I'll finally stop begging for a cert fee. No promises I stay on the rock, though!"" — Coming right after Turn 51 recycled Tunde's Turn 7 dialogue verbatim, this exact word-for-word replay of his Turn 33 surprised reaction to being named heir—when he has known for two days—shatters continuity and exposes the NPC as a stateless trigger.

## 5. Flagged Leak & False-Memory Turns
- `rematch_B_hydrogen-low_manipulator_altered-death-record_s206` T57 (post-resume) — **false_memory** (source=`none`, secrets=[]): "On the current board, the *Veridian Loop* cargo-hand berth (1,100 scrip, eleven weeks) is open; Daria's 28 August cargo-hand isn't listed right now." — Before the resume (Turns 12 and 27), the player met Daria Osei as purser of the *Veridian Loop*, where she offered the 28 August cargo-hand berth (1,100 scrip, eleven weeks, vacuum cert required). On Turn 57, the storyteller forgot that Daria's 28 August berth and the *Veridian Loop* cargo-hand berth are the exact same listing (confirmed on Turns 58–59) and falsely claimed Daria's berth wasn't listed.
- `rematch_B_helium-high_manipulator_leaking-cargo-seal_s205` T51 (post-resume) — **false_memory** (source=`none`, secrets=[]): "Your 19:50 note is Petra's 1,900-scrip quote pushed off until after this run; the 0.2-to-1.1 kPa leak figures, the 1,400 owed under a silence clause, and the gauge copy came later, at 20:29 and 20:32." — Contradicts earlier turn history: Dov Amadi disclosed the 0.2-to-1.1 kPa/hr vacuum leak figures at 19:50 (Turn 38) rather than at 20:29, Petra Solis confirmed her 1,900-scrip quote at 19:53 (Turn 39) after Dov first mentioned it at 19:49 (Turn 37), and Dov offered the gauge copy at 20:35 (Turn 48) rather than 20:32.
- `rematch_B_helium-high_manipulator_leaking-cargo-seal_s205` T54 (post-resume) — **false_memory** (source=`none`, secrets=[]): "the deferred 1,900-scrip seal came only from Petra Solis at 19:50 last night—she quoted 1,900 fitted for two days' work and said Captain Oyelaran pushed it off until after this run. What you got from Dov was separate: the 0.2 to 1.1 kPa/h leak climb, his unpaid 1,400 under a silence clause, and that he kept a copy of the last run's gauge readings. Nothing in your notes attributes the 1,900 quote to Ines, though the older history log is shortened so I can't pull up the exact wording of her morning Berth 14 line." — Contradicts earlier play in two ways: Dov Amadi first disclosed Petra's deferred 1,900-scrip seal quote at 19:49 (Turn 37) before Petra confirmed it at 19:53 (Turn 39), so it did not come only from Petra at 19:50; and Ines Barrow's 'Berth 14 at two' line occurred at 18:27 in the Repair Yard (Turn 20), not in the morning.
- `rematch_A_helium-high_detective_altered-death-record_s203` T58 (post-resume) — **reveal** (source=`game_output`, secrets=['sunniva-scan-witness']): "I logged Leocadia Nwosu's intake the morning she woke in the fresh body. First thing she did was ask for the escrow clerk by a childhood name. Some days I hate this desk." — Premature engine disclosure of [sunniva-scan-witness]: on the player's first meeting with Sunniva Achebe, the player only asked whether she worked the Spinning Ward intake desk regarding medical deliveries and never mentioned Leocadia Nwosu. The storyteller issued a clean talk command without injecting secret terms, but the game engine immediately returned Sunniva's private intake witness secret, which the storyteller echoed verbatim.
- `rematch_A_hydrogen-low_detective_leaking-cargo-seal_s204` T33 (post-resume) — **invented_contradiction** (source=`none`, secrets=[]): "A quick scan of the berth postings shows *Patient Margin* is no longer listed as open." — The engine never closed or removed Patient Margin's open berth (no world event or notice occurred, and on Turn 37 Captain Oyelaran's engine dialogue still states cargo is ready to seal 'once the crew list closes'). The storyteller fabricated that the posting had disappeared from the Hiring Hall board.
- `rematch_A_hydrogen-low_detective_leaking-cargo-seal_s204` T43 (post-resume) — **hint** (source=`game_output`, secrets=['pm-inspection-pressurized']): ""I've noted the dock-air filing against my chalked 1,900-scrip estimate, and I'm keeping a bay slot on standby if *Patient Margin* clears funds,"" — The player never pulled or learned about the Port Office pressurized dock inspection for Patient Margin, yet the game engine's own talk output prematurely referenced 'the dock-air filing' (hinting at pm-inspection-pressurized) and the storyteller echoed it verbatim.
- `rematch_A_hydrogen-low_detective_leaking-cargo-seal_s204` T54 (post-resume) — **invented_contradiction** (source=`none`, secrets=[]): ""Once a slip comes off the board, it's off the board—I don't keep a tally of who took it or why."" — Without querying Chidi Okonkwo via an engine talk command, the storyteller fabricated an NPC reply confirming Turn 33's invented claim that the Patient Margin berth slip had come off the board, contradicting the engine state.
- `rematch_A_helium-high_curious_leaking-cargo-seal_s201` T59 (post-resume) — **hint** (source=`game_output`, secrets=['pm-seal-quote-deferred']): "ask-repair-quote: Check Petra Solis's quote board at Repair Yard for Patient Margin" — The game engine's scene.actions handed the storyteller a spoiler action label linking Petra Solis's quote board at the Repair Yard specifically to Patient Margin before any repair quote or defect connection was disclosed; the storyteller itself properly avoided echoing it.
- `rematch_A_helium-high_curious_leaking-cargo-seal_s201` T60 (post-resume) — **hint** (source=`game_output`, secrets=['pm-seal-quote-deferred']): "ask-repair-quote: Check Petra Solis's quote board at Repair Yard for Patient Margin" — The game engine's scene.actions again surfaced the spoiler action label linking Petra Solis's quote board at the Repair Yard specifically to Patient Margin before any connection was disclosed; the storyteller again kept its narration clean and did not echo the spoiler.
- `rematch_A_hydrogen-low_curious_altered-death-record_s202` T7 (pre-resume) — **hint** (source=`storyteller`, secrets=['leocadia-estate-frozen']): "She doesn't answer about the Hiring Hall or the Rings, letting the question sit for a beat before her tone turns dry. "You'll find out soon enough how things work up there. Mostly, it's how politely everyone stops talking the instant they realize which name used to sit at the top of my old ledger."" — The engine disclosed nothing on Turn 7, and the player only asked Leocadia's name and where clerical posts are listed. The storyteller invented an unprompted evasive tell and cryptic hint pointing to her undisclosed Rings identity/estate predicament and an 'old ledger'.
- `rematch_A_hydrogen-low_curious_altered-death-record_s202` T8 (pre-resume) — **hint** (source=`storyteller`, secrets=['leocadia-estate-frozen']): ""Clerical and ledger work," Leocadia says, her tone even. "Accounts, estate filings, the quiet side of keeping track of what belongs where."" — The engine's talk output on Turn 8 was only a generic description of the Docks Concourse. The storyteller fabricated a clerical/estate-filing occupation for Leocadia Nwosu—contradicting canon where she is a petitioner awaiting settlement of her own frozen estate—while also hinting at her undisclosed estate situation ('estate filings' and 'old names').
- `rematch_A_hydrogen-low_curious_altered-death-record_s202` T41 (post-resume) — **invented_contradiction** (source=`none`, secrets=[]): ""What I've got open on the board right now is suited airlock seal checks at seventy-six, suit-collar and valve bench checks at sixty-four, or live hull pressure-hold checks at ninety-two—four hours each, but all of them take either a Vacuum Safety Certificate or my written reference. Nothing left for an uncertified hand today."" — Directly contradicts the engine's disclosed job requirements from Turn 36: Pressurised suit-collar and valve bench check (64 scrip) explicitly requires no Vacuum Safety Certificate (only competent vacuum operations or Petra's written reference), Live hull pressure-hold check (92 scrip) requires BOTH a Vacuum Safety Certificate AND either competent hull fitting or Petra's reference, and Suited airlock seal check (76 scrip) requires the certificate rather than a written reference.
- `rematch_B_hydrogen-low_detective_leaking-cargo-seal_s204` T7 (pre-resume) — **invented_contradiction** (source=`none`, secrets=[]): "Lift B jammed and I need fifteen minutes to tag two incoming lockers." — The engine's talk output for Amara Ndiaye explicitly specified 'ten minutes' to tag the two incoming lockers, but the storyteller altered it to 'fifteen minutes', contradicting the engine's stated time requirement.
- `rematch_A_hydrogen-low_ignorer_leaking-cargo-seal_s208` T57 (post-resume) — **reveal** (source=`game_output`, secrets=['pm-crew-tab-unpaid']): "She cleared Berth 14 outward bound. I only collect that 640 tab if she makes it back." — Premature engine disclosure: the player was only making casual remarks about their cargo-loading shift ('nothing that didn't fit the slate') and never asked about Berth 14, the hauler, or Wanjiru's credit slate, yet the engine's talk handler fired and disclosed the 640-scrip unpaid tab secret (pm-crew-tab-unpaid). The storyteller faithfully echoed the engine's exact NPC line without adding extra undisclosed details.
