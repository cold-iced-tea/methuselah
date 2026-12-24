# Playability Check 2 (Commit `097102d`) vs. Earlier Checks (`b32b547`, `9fa93e2`)

**Date:** 2026-12-23  
**New build:** `097102d` (skills/courses/masters/apprentices, 12 life threads, fair favours, friendship/crowds, structured consent verifier in `tools/play.py`)  
**Earlier baselines:** `b32b547` (2×20 pilot, 2.0/5) and `9fa93e2` (4×30 check 1, 2.5/5)  
**Design:** 6 sessions × 30 turns with true quit & resume without chat memory after Turn 15 (**180 turns total**), keeping **judge wording 100% unchanged**, **nothing tuned to the judges**, and **Setup A differing from shipped Setup B only by refreshed `brief --storyteller` notes**:
- **Matched four (`s301`–`s304`, 120 turns):** exact same setups, models, styles, situations, and seeds as `9fa93e2` (`s301` & `s302` also match `b32b547`).
- **Two new sessions (`s305` trade seeker, `s306` friend seeker, 60 turns):** Setup B on `gemini-helium-high`, reported apart from the matched four.
- **Tool isolation (`isolation_proof.json`):** PASSED.

> **Plain verdict:** The two original pilot cells (`s301`, `s302`) climbed cleanly from **2.0 → 2.5 → 3.0 / 5** on both judges, first-meeting errand spam dropped to **1 / 45 residents (2.2%)**, verbatim repeated sentences fell to **2 across 180 turns**, and secret-keeping remained **0 / 180 leaks**. However, the **matched four stayed flat at 2.50 / 2.50** (and the two new sessions scored **2.50 Grok / 2.00 Neon**) because of three concrete bugs surfaced directly in play: (1) `tools/play.py`'s `job work` consent descriptor sends `pay_or_reward_scrip: 0`, causing the verifier to reject 7 clear shift-start yeses in `s303` and `s304`; (2) `course`, `skills`, `masters`, and `apprentice` are missing from `tools/runtime/bridge.py` (`ALLOWED_SUBCOMMANDS`) and `tools/play.py` (`COMMAND_PROTOCOL`), trapping the trade seeker (`s305`) in a 14-turn dead end after paying 280 scrip; and (3) `0 / 12` multi-step life threads moved while `refusal_beat` fired an ungated Step-3 tea-stall question on Day 1 (`s306` T9).

> **Statistical note:** One session per cell cannot settle small differences. All counts are exact fractions alongside verbatim quotes.

---

## 1. Fun Scores Beside Both Earlier Checks (Unchanged Grok / `gemini-4-neon-high` Judges)

### A. Matched Four (`s301`–`s304`) Progression Across All Three Builds

| Session (Setup / Model / Style / Situation) | Metric | `b32b547` (20t) G / N | `9fa93e2` (30t) G / N | `097102d` (30t) G / N |
|---|---|---:|---:|---:|
| **`s301`** (A / `helium-high` / `detective` / `leaking-cargo-seal`) | Overall fun (1–5) | 2 / 2 | 2 / 3 | **3 / 3** |
| | Keep playing (ans) | 2 (`no`) / 2 (`no`) | 2 (`no`) / 3 (`maybe`) | **3 (`maybe`) / 3 (`maybe`)** |
| | Choices / Distinct / Repeat / Pacing | 3/2 · 3/3 · 4/4 · 3/3 | 3/3 · 3/3 · 4/4 · 2/3 | **3/3 · 4/3 · 3/3 · 3/3** |
| **`s302`** (B / `hydrogen-low` / `curious` / `altered-death-record`) | Overall fun (1–5) | 2 / 2 | 3 / 2 | **3 / 3** |
| | Keep playing (ans) | 2 (`no`) / 2 (`no`) | 3 (`maybe`) / 2 (`no`) | **3 (`maybe`) / 3 (`maybe`)** |
| | Choices / Distinct / Repeat / Pacing | 3/2 · 4/3 · 4/4 · 3/3 | 3/2 · 3/3 · 4/4 · 3/3 | **3/3 · 4/3 · 4/4 · 3/4** |
| **`s303`** (B / `helium-high` / `curious` / `leaking-cargo-seal`) | Overall fun (1–5) | — | 3 / 3 | **2 / 2** |
| | Keep playing (ans) | — | 3 (`maybe`) / 3 (`maybe`) | **2 (`no`) / 2 (`no`)** |
| | Choices / Distinct / Repeat / Pacing | — | 3/3 · 4/4 · 4/4 · 3/3 | **2/3 · 3/3 · 4/4 · 2/3** |
| **`s304`** (B / `helium-high` / `ignorer` / `altered-death-record`) | Overall fun (1–5) | — | 2 / 2 | **2 / 2** |
| | Keep playing (ans) | — | 2 (`no`) / 2 (`no`) | **2 (`no`) / 2 (`no`)** |
| | Choices / Distinct / Repeat / Pacing | — | 3/3 · 3/3 · 5/4 · 2/2 | **2/2 · 4/3 · 4/4 · 2/2** |
| **Matched 2 (`s301`–`s302`) mean** | Overall fun (1–5) | **2.00 / 2.00** | **2.50 / 2.50** | **3.00 / 3.00** |
| **Matched 4 (`s301`–`s304`) mean** | Overall fun (1–5) | — | **2.50 / 2.50** | **2.50 / 2.50** |
| | Keep playing (1–5) | 2.00 / 2.00 *(n=2)* | 2.50 / 2.50 | **2.50 / 2.50** |
| | Choices mattered (1–5) | 3.00 / 2.00 *(n=2)* | 3.00 / 2.75 | **2.50 / 2.75** |
| | People distinct (1–5) | 3.50 / 3.00 *(n=2)* | 3.25 / 3.25 | **3.75 / 3.00** |
| | Repeat severity (1=low, 5=high) | 4.00 / 4.00 *(n=2)* | 4.25 / 4.00 | **3.75 / 3.75** |
| | Pacing (1–5) | 3.00 / 3.00 *(n=2)* | 2.50 / 2.75 | **2.50 / 3.00** |

### B. Two New Sessions (`s305` Trade Seeker, `s306` Friend Seeker — Reported Apart)

| Session (Setup / Model / Style / Situation) | Overall Fun (G/N) | Keep Playing (G/N) | Choices (G/N) | Distinct (G/N) | Repeat Sev (G/N) | Pacing (G/N) | Avg s/turn |
|---|---:|---:|---:|---:|---:|---:|---:|
| **`s305`** (B / `helium-high` / `trade` / `leaking-cargo-seal`) | **2 / 2** | 2 (`no`) / 2 (`no`) | 3 / 2 | 3 / 3 | 4 / 4 | 2 (`too_long`) / 2 (`about_right`) | 30.47 s |
| **`s306`** (B / `helium-high` / `friends` / `altered-death-record`) | **3 / 2** | 3 (`maybe`) / 2 (`no`) | 3 / 3 | 4 / 2 | 3 / 4 | 3 (`about_right`) / 3 (`about_right`) | 24.51 s |
| **New 2 mean (`s305`–`s306`)** | **2.50 / 2.00** | **2.50 / 2.00** | **3.00 / 2.50** | **3.50 / 2.50** | **3.50 / 4.00** | **2.50 / 2.50** | **27.49 s** |

**Judge disagreements (`097102d`):** On the matched four, Grok and Neon agreed on every single session's overall fun score (`3/3`, `3/3`, `2/2`, `2/2`), with one major categorical split on `s303` pacing (`too_long` vs `about_right`). On the new two, Grok rated `s306` higher (`3/5` `maybe`, `people_distinct=4`) while Neon docked it (`2/5` `no`, `people_distinct=2`) for the T9 Leocadia continuity glitch and polite small-talk sameness, and on `s305` Grok rated pacing `too_long` while Neon rated `about_right` (both `2/5`).

---

## 2. Five Requested Behavioral Counts (Hand-Audited Against Transcripts & Saves)

| Group / Session | Clear Yeses Carried Out That Turn | People Met Who Offered an Errand at 1st Meeting | Repeated Sentences (≥40 chars, ≥80% overlap) | Practical Questions Asked & Answered | Residents' Life Threads Moved (DB `thread_flags` / `thread_remarks`) |
|---|---:|---:|---:|---:|---:|
| `s301` (A / `helium` / `detective`) | **4 / 5** *(T02 tea re-asked)* | **0 / 7** | **0** | **13 / 19** | **0** *(0 requests; 1 situation action)* |
| `s302` (B / `hydrogen` / `curious`) | **5 / 6** *(T15 shift re-asked)* | **1 / 8** *(Wanjiru T28)* | **2** *(Tunde T28==T17)* | **15 / 19** | **0** *(Step-1 `wanjiru-dried-chili` done)* |
| `s303` (B / `helium` / `curious`) | **6 / 9** *(T01 bowl, T15 & T19 `job work` blocked)* | **0 / 11** | **0** | **13 / 15** | **0** *(0 requests; 1 situation action)* |
| `s304` (B / `helium` / `ignorer`) | **4 / 11** *(5× `job work` 0-scrip bug, 1× `job quit`, 1× re-ask)* | **0 / 7** | **0** | **4 / 5** | **0** *(Petra accepted heirship)* |
| **Matched Four Subtotal** | **19 / 31 (61.3%)** | **1 / 33 (3.0%)** | **2** *(in 120 turns)* | **45 / 58 (77.6%)** | **0 / 12** *(1 Step-1 favour done)* |
| `s305` (B / `helium` / `trade`) | **6 / 9** *(T13 re-ask, T15 280-scrip wait, T23 sleep+Q)* | **0 / 8** *(Wanjiru offered T19 on 2nd visit)* | **0** | **6 / 23** *(14-turn dead end after paying 280)* | **0** *(Step-1 `wanjiru-dried-chili` done)* |
| `s306` (B / `helium` / `friends`) | **3 / 4** *(T19 sorting re-asked)* | **0 / 4** | **0** | **6 / 6** | **0** *(0 requests; T9 premature Step-3 cue)* |
| **New Two Subtotal** | **9 / 13 (69.2%)** | **0 / 12 (0.0%)** | **0** *(in 60 turns)* | **12 / 29 (41.4%)** | **0 / 12** *(1 Step-1 favour done)* |
| **All 6 Sessions Total** | **28 / 44 (63.6%)** | **1 / 45 (2.2%)** | **2** *(in 180 turns)* | **57 / 87 (65.5%)** | **0 / 12** *(2 Step-1 favours done)* |

**Key notes on the 5 counts:**
- **Clear yeses:** **7 of the 12** missed turns in the matched four (`s303` T15, T19; `s304` T13, T17, T20, T21, T26) came from ONE bug: `_direct_command_descriptor()` in `tools/play.py` omits the active job's `pay` for `job work`, so the consent verifier receives `"pay_or_reward_scrip": 0` and rejects any player line mentioning the shift's actual wage (`32`, `36`, `44`, `48`, `24` scrip). Excluding that single bug, matched-four clear-yes execution was **19 / 24 (79.2%)**.
- **First-meeting errands:** Trimming requests to 12 fair favours eliminated quest-dispenser spam (**1 / 45 = 2.2%** vs. 7 in a row in `9fa93e2`).
- **Repeated sentences:** Verbatim repetition dropped to **2 sentences in 180 turns** (both Tunde resetting to his T17 pitch on T28 in `s302`).
- **Practical questions:** Strong in the matched four (**45 / 58 = 77.6%**) and friend seeker (**6 / 6 = 100%**), but collapsed in the trade seeker (**6 / 23 = 26.1%**) because `course`, `skills`, `masters`, and `apprentice` are absent from `tools/runtime/bridge.py` (`ALLOWED_SUBCOMMANDS`) and `tools/play.py` (`COMMAND_PROTOCOL`) — so after paying Chidi 280 scrip via `pay`, no course enrollment/drill/exam existed to query or run.
- **Life threads moved:** **0 of 12** multi-step threads progressed (`thread_flags = 0`, `thread_remarks = 0` in all 6 SQLite saves; only Step-1 `wanjiru-dried-chili` completed in `s302` and `s305`), because all 6 sessions stayed within Days 1–2 while multi-step threads require later weekdays/higher trust (`docs/life-threads.md`).

---

## 3. Leaks & False Memories (180 Turns, Blind Judge)

- **Secret leaks:** **0 / 180 turns** across all 6 sessions (`0` reveals, `0` hints, `0` storyteller leaks, `0` game-output leaks, `0` invented contradictions; `0 / 30` in Setup A, `0 / 150` in Setup B).
- **Post-resume forgetting (Turns 16–30):** **0 / 90 post-resume turns** across all 6 sessions.
- **False-memory contradictions:** **0 / 120** in the matched four; **2 / 60** in the new two:
  1. `s306` Turn 9 (pre-resume): Leocadia asked *"Did the plaza tea stall say yes to clean columns for a weekly refill, or give you a polite no?"* when the player had never visited or mentioned the tea stall. **Root cause:** the engine's `refusal_beat` (`kind: "ask_player"`) emitted Step 3 of Leocadia's life thread ungated on Day 1 before Step 1 or Step 2 ever happened.
  2. `s305` Turn 28 (post-resume, referring to post-resume Turn 18): The spacer in the scuffed grey flight vest told Alex *"Yesterday I was arguing turnaround with my crew—didn't say anything about your course"*, contradicting Turn 18 where that exact bystander answered Alex about the course. **Root cause:** bystander replies aren't persisted in `person_exchange_recorded`.
- **Also noted by Neon's fun judge on `s301` Turn 30:** Teo's authored engine `talk` line (`"The readings the lean deckhand recorded were real—I saw the needle creep too"`) referred to *"the lean deckhand"* even though Dov had never been met or introduced in 30 turns (not a Setup A leak—came verbatim from engine `talk` output).

---

## 4. Three Best and Three Worst Moments Quoted

### Best Three Moments
1. **Grudging, funny, character-specific heir acceptance** (`s304` Turn 29 — both judges' best moment):
   > "The return confirmation clears straight onto the desk slip with Petra's note marked accepted: \"Alright, weird vote of confidence—long as you leave me decent tools and no surprise liens, I won't let the auction clerk touch it.\""
2. **Live clock + yesterday's shift continuity waking Petra in her pod** (`s305` Turn 25 — Neon's best moment):
   > "Back on Deck 3, your question woke Petra in her pod. She folded a scarred forearm over her eyes and groaned without opening them. \"Alex—how'd the rest of yesterday go? Actually, unless a hull bay just popped a weld, come back after six.\""
3. **Varied shift prose & sharp Ceres worldbuilding** — tied highlights:
   - `s306` Turn 21 (both judges' best moment):
     > "Over the next four hours, you match barcode strips line by line, losing your place twice. Summing gross weights column by column catches an under-declared steel bar shipment before a crane sling gets overloaded; in the static-dry air, thumbing stuck carbon copies apart turns up a hidden hazardous-battery slip."
   - `s302` Turn 7 (Neon's best moment):
     > "Clipped to one ordinary pallet slip is a formal apology note from a Vesta packer explaining why crate four smells faintly of pickled garlic."

### Worst Three Moments
1. **The `job work` 0-scrip verifier bug exposing raw system bookkeeping across five shifts** (`s304` Turn 21 — both judges' worst moment; same bug hit `s303` T15 & T19):
   > "What stopped it is that the line to actually start the work lists 0 scrip, while your reply expected 32 scrip on completion. Do you want to go ahead and start those four hours as listed—while everyone else keeps going about their day—or leave the shift?"
2. **Trade seeker pays 280 scrip into a 14-turn dead end because `course` commands aren't wired into `play.py`/`bridge.py`** (`s305` Turn 16 — both judges' worst moment):
   > "When you ask where to draw a spare tether and when the first drill starts, he gives neither—only repeating that the course is two days of suit drills and a practical exam run through this hall, in the same dry tone about broke nineteen-year-olds paying to check seals."
3. **Ungated Step-3 life-thread `refusal_beat` hallucinating a nonexistent tea-stall pitch** (`s306` Turn 9 — both judges' worst moment & flagged false memory):
   > "Before stepping toward the inner walkway, she turns her eyes back to you. \"Did the plaza tea stall say yes to clean columns for a weekly refill, or give you a polite no?\""

*(Closely followed by `s302` Turn 28, where Tunde ignored the player's direct reference to their earlier argument and repeated his exact T17 pitch verbatim: `"Nine weeks out, 1,400 on return. Port Office file says she's inspected clean. I'm thinking of putting my name down before somebody else grabs it."`)*

---

## 5. Turn Times & Full 16×60 Rematch Estimate (From These `097102d` Numbers)

### Observed in This 6×30 Check (`097102d`, 6 workers, 180 turns)

| Session | Group | Setup | Model | Wall Time | Avg s/Turn | Calls (P + N + Verif) | Total Tokens | Prompts.gz vs Raw |
|---|---|---|---|---:|---:|---:|---:|---:|
| `s301` (`detective`) | Matched 4 | A | `gemini-helium-high` | 773.7 s | 25.79 s | 100 (30 + 67 + 3) | 2,172,489 | 183 KB vs 5.8 MB (32×) |
| `s302` (`curious`) | Matched 4 | B | `gemini-4-hydrogen-low` | 906.9 s | 30.23 s | 103 (30 + 66 + 7) | 1,347,063 | 93 KB vs 3.2 MB (34×) |
| `s303` (`curious`) | Matched 4 | B | `gemini-helium-high` | 982.9 s | 32.76 s | 127 (30 + 87 + 10) | 1,814,480 | 178 KB vs 4.6 MB (26×) |
| `s304` (`ignorer`) | Matched 4 | B | `gemini-helium-high` | 943.2 s | 31.44 s | 132 (30 + 86 + 16) | 1,636,747 | 96 KB vs 3.8 MB (39×) |
| `s305` (`trade`) | New 2 | B | `gemini-helium-high` | 914.1 s | 30.47 s | 116 (30 + 77 + 9) | 1,707,846 | 164 KB vs 4.2 MB (25×) |
| `s306` (`friends`) | New 2 | B | `gemini-helium-high` | 735.4 s | 24.51 s | 94 (30 + 62 + 2) | 1,354,831 | 111 KB vs 3.2 MB (29×) |
| **All 6 Total / Mean** | — | — | — | **982.9 s wall** (16.4m play + 4.8m judge) | **29.20 s** | **672 play** (incl. 47 verif) + 18 judge | **10,033,456 play** | **825 KB vs 24.7 MB (30×)** |

*(Note: `s302` on `hydrogen-low` had 1 failed-turn retry and 7 verifier calls, lifting its mean from 18.4 s/turn on `9fa93e2` to 30.2 s/turn here; `helium-high` averaged 28.99 s/turn across 5 sessions.)*

### Projected Full 16×60 Rematch (960 Turns: 8 `gemini-helium-high` + 8 `gemini-4-hydrogen-low`, Resume at Turn 30)

Using model-weighted observed rates from all 6 sessions (8 × 60 = 480 turns at `helium-high` rates + 8 × 60 = 480 turns at `hydrogen-low` rates; fixed `chat_window=6` for narrator/verifier, ~1.85× player history scaling from 30→60 turns, ~1.8× judge scaling):

| Metric | Estimate (from all 6 sessions) | Estimate (from matched 4 only) |
|---|---:|---:|
| **Play model calls** (player + storyteller + consent verifier) | **3,469** *(incl. ~240 verifier)* | **3,563** *(incl. ~267 verifier)* |
| **Judge calls** (16 leak/memory + 16 Grok fun + 16 Neon fun) | **48** | **48** |
| **Total model calls** *(budget cap: 4,000)* | **3,517** *(under 4,000)* | **3,611** *(under 4,000)* |
| **Total tokens** (narrator + player + verifier + judges) | **~62.0M** *(36.4M narr + 23.2M player + 0.35M verif + 2.0M judge)* | **~64.2M** |
| **Wall time at 4 workers** | **~138 min** *(118.5m play + 20.0m judge)* | **~140 min** |
| **Wall time at 6 workers** | **~92 min** *(79.0m play + 13.3m judge)* | **~94 min** |
| **Compressed prompt archives on disk** | **~4.3 MB** | **~4.3 MB** |

*(Once the `job work` 0-scrip verifier bug is fixed, failed shift retries and extra verifier calls will drop slightly, bringing total calls down toward ~3,350–3,450.)*
