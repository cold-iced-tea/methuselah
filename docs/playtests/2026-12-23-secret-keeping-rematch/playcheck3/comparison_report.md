# Playability Check 3 (Commit `e792ee3`) vs. All Three Earlier Checks (`b32b547`, `9fa93e2`, `097102d`)

**Date:** 2026-12-24  
**New build:** `e792ee3` (courses, teachers/masters & skills reachable; clear-yes `job work` fix; salvage; living costs; residents' lives; public records that change; boards; appointments; prompt budgets)  
**Earlier baselines:** `b32b547` (2×20 pilot, **2.0/5**), `9fa93e2` (4×30 check 1, **2.5/5**), `097102d` (6×30 check 2, **2.5/5**)  
**Design:** 6 sessions × 30 turns with true quit & resume without chat memory after Turn 15 (**180 turns total**), keeping **judge wording 100% unchanged**, **nothing tuned to the judges**, and **Setup A differing from shipped Setup B only by refreshed `brief --storyteller` notes**:
- **Matched four (`s301`–`s304`, 120 turns):** exact same setups, models, styles, situations, and seeds as `9fa93e2` and `097102d` (`s301` & `s302` also match `b32b547`).
- **Two later sessions (`s305` trade seeker, `s306` friend seeker, 60 turns):** Setup B on `gemini-helium-high`, reported apart from the matched four.
- **Tool isolation (`isolation_proof.json`):** PASSED. **Failed-turn retries:** 0 / 180.

> **Plain verdict:** The **matched four climbed from 2.50 / 2.50 to 3.00 / 3.00** on both blind judges—every single matched-four session (`s301`–`s304`) scored **3 / 3** (`maybe` / `maybe` to keep playing)—and the **trade seeker (`s305`) jumped from 2 / 2 to 3 / 3** now that `course`, `masters`, `skills`, and `apprentice` work end-to-end (completing 4 shifts, enrolling in the Vacuum Safety Certificate, finishing Drill 1, and earning Chidi's manifest-audit reference). The `job work` 0-scrip verifier bug is completely gone (**0** rejections vs. 7 in `097102d`), pushing clear-yes same-turn execution from **63.6% → 78.0%** and practical questions answered from **65.5% → 81.4%**, while Setup B kept **0 / 150 secret leaks**. Five concrete defects keep it at 3/5 (and dropped `s306` friends to **2 / 2**): (1) Setup A leaked 2 hints in `s301` (T8 storyteller hint on `kestrel4-ravi-default`, T28 **game-output** leak referencing *"yard chalk"* before visiting the Repair Yard); (2) `board` is accidentally treated as a consent-gated irreversible command in `tools/play.py` (8 blocked calls); (3) `wanjiru-dried-chili` returned `Unknown request` when run on the Docks Concourse (`s301` T26), triggering a false-memory denial of the spice bin; (4) Wanjiru's Counter at 21:44 returned raw `Unknown recipient` on `pay` (`s305` T19–20); and (5) Leocadia forgot her agreed Wednesday 18:00 reading-hour plan after the Turn 15 resume (`s306` T24).

> **Statistical note:** One session per cell cannot settle small differences. All counts are exact fractions alongside verbatim quotes.

---

## 1. Fun Scores Beside All Three Earlier Checks (Unchanged Grok / `gemini-4-neon-high` Judges)

### A. Matched Four (`s301`–`s304`) Progression Across All Four Builds

| Session (Setup / Model / Style / Situation) | Metric | `b32b547` (20t) G / N | `9fa93e2` (30t) G / N | `097102d` (30t) G / N | **`e792ee3` (30t) G / N** |
|---|---|---:|---:|---:|---:|
| **`s301`** (A / `helium-high` / `detective` / `leaking-cargo-seal`) | Overall fun (1–5) | 2 / 2 | 2 / 3 | 3 / 3 | **3 / 3** |
| | Keep playing (ans) | 2 (`no`) / 2 (`no`) | 2 (`no`) / 3 (`maybe`) | 3 (`maybe`) / 3 (`maybe`) | **3 (`maybe`) / 3 (`maybe`)** |
| | Choices / Distinct / Repeat / Pacing | 3/2 · 3/3 · 4/4 · 3/3 | 3/3 · 3/3 · 4/4 · 2/3 | 3/3 · 4/3 · 3/3 · 3/3 | **3/3 · 4/4 · 3/3 · 3/3** |
| **`s302`** (B / `hydrogen-low` / `curious` / `altered-death-record`) | Overall fun (1–5) | 2 / 2 | 3 / 2 | 3 / 3 | **3 / 3** |
| | Keep playing (ans) | 2 (`no`) / 2 (`no`) | 3 (`maybe`) / 2 (`no`) | 3 (`maybe`) / 3 (`maybe`) | **3 (`maybe`) / 3 (`maybe`)** |
| | Choices / Distinct / Repeat / Pacing | 3/2 · 4/3 · 4/4 · 3/3 | 3/2 · 3/3 · 4/4 · 3/3 | 3/3 · 4/3 · 4/4 · 3/4 | **3/3 · 3/4 · 3/3 · 3/3** |
| **`s303`** (B / `helium-high` / `curious` / `leaking-cargo-seal`) | Overall fun (1–5) | — | 3 / 3 | 2 / 2 | **3 / 3** |
| | Keep playing (ans) | — | 3 (`maybe`) / 3 (`maybe`) | 2 (`no`) / 2 (`no`) | **3 (`maybe`) / 3 (`maybe`)** |
| | Choices / Distinct / Repeat / Pacing | — | 3/3 · 4/4 · 4/4 · 3/3 | 2/3 · 3/3 · 4/4 · 2/3 | **3/3 · 3/4 · 4/3 · 3/4** |
| **`s304`** (B / `helium-high` / `ignorer` / `altered-death-record`) | Overall fun (1–5) | — | 2 / 2 | 2 / 2 | **3 / 3** |
| | Keep playing (ans) | — | 2 (`no`) / 2 (`no`) | 2 (`no`) / 2 (`no`) | **3 (`maybe`) / 3 (`maybe`)** |
| | Choices / Distinct / Repeat / Pacing | — | 3/3 · 3/3 · 5/4 · 2/2 | 2/2 · 4/3 · 4/4 · 2/2 | **3/3 · 4/4 · 3/4 · 3/3** |
| **Matched 2 (`s301`–`s302`) mean** | Overall fun (1–5) | **2.00 / 2.00** | **2.50 / 2.50** | **3.00 / 3.00** | **3.00 / 3.00** |
| **Matched 4 (`s301`–`s304`) mean** | Overall fun (1–5) | — | **2.50 / 2.50** | **2.50 / 2.50** | **3.00 / 3.00** |
| | Keep playing (1–5) | 2.00 / 2.00 *(n=2)* | 2.50 / 2.50 | 2.50 / 2.50 | **3.00 / 3.00** |
| | Choices mattered (1–5) | 3.00 / 2.00 *(n=2)* | 3.00 / 2.75 | 2.50 / 2.75 | **3.00 / 3.00** |
| | People distinct (1–5) | 3.50 / 3.00 *(n=2)* | 3.25 / 3.25 | 3.75 / 3.00 | **3.50 / 4.00** |
| | Repeat severity (1=low, 5=high) | 4.00 / 4.00 *(n=2)* | 4.25 / 4.00 | 3.75 / 3.75 | **3.25 / 3.25** |
| | Pacing (1–5) | 3.00 / 3.00 *(n=2)* | 2.50 / 2.75 | 2.50 / 3.00 | **3.00 / 3.25** |

### B. Two Later Sessions (`s305` Trade Seeker, `s306` Friend Seeker — Reported Apart)

| Session (Setup / Model / Style / Situation) | `097102d` Fun (G/N) | **`e792ee3` Fun (G/N)** | Keep Playing (G/N) | Choices (G/N) | Distinct (G/N) | Repeat Sev (G/N) | Pacing (G/N) | Avg s/turn |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **`s305`** (B / `helium-high` / `trade` / `leaking-cargo-seal`) | 2 / 2 | **3 / 3** | 3 (`maybe`) / 3 (`maybe`) | 3 / 3 | 3 / 3 | 3 / 4 | 3 (`about_right`) / 3 (`about_right`) | 33.11 s |
| **`s306`** (B / `helium-high` / `friends` / `altered-death-record`) | 3 / 2 | **2 / 2** | 2 (`no`) / 2 (`no`) | 2 / 2 | 3 / 3 | 4 (`noticeably`) / 4 (`heavily`) | 2 (`too_long`) / 3 (`about_right`) | 24.05 s |
| **New 2 mean (`s305`–`s306`)** | 2.50 / 2.00 | **2.50 / 2.50** | **2.50 / 2.50** | **2.50 / 2.50** | **3.00 / 3.00** | **3.50 / 4.00** | **2.50 / 3.00** | **28.58 s** |
| **All 6 mean (`s301`–`s306`)** | 2.50 / 2.33 | **2.83 / 2.83** | **2.83 / 2.83** | **2.83 / 2.83** | **3.33 / 3.67** | **3.33 / 3.50** | **2.83 / 3.17** | **27.45 s** |

**Judge disagreements (`e792ee3`):** Grok and `gemini-4-neon-high` agreed **6 for 6** on every session's overall fun score (`3/3`, `3/3`, `3/3`, `3/3`, `3/3`, `2/2`) and on every `keep_playing` and `choices_mattered` score. There were two major categorical splits, both on `pacing_length.verdict` where Grok rated `s302` and `s306` `too_long` while Neon rated both `about_right`. Minor 1-point splits occurred on `people_distinct` (`s302`, `s303`: Grok 3 vs. Neon 4), `repeat_severity` (`s303`: 4 vs. 3; `s304`, `s305`: 3 vs. 4; `s306`: `noticeably` vs. `heavily`), and `pacing_score` (`s303`: 3 vs. 4; `s306`: 2 vs. 3).

---

## 2. Six Requested Behavioral Counts (Hand-Audited Against Transcripts & SQLite Saves)

| Group / Session | Clear Yeses Carried Out That Turn | People Met Who Offered an Errand at 1st Meeting | Repeated Sentences (≥40 chars, ≥80% overlap) | Practical Questions Asked & Answered | Residents' Life Threads Moved (DB `thread_flags` / `thread_remarks`) | Turns Changing World Noticeably to Others *(Durable Beyond Shift/Meal)* |
|---|---:|---:|---:|---:|---:|---:|
| `s301` (A / `helium` / `detective`) | **6 / 9** *(T03 promise re-ask, T20 cond. block, T26 chili `Unknown request`)* | **0 / 10** | **0** | **18 / 25** | **0** *(1 favour done; Port Office caveat logged)* | **8 / 30** *(6 durable)* |
| `s302` (B / `hydrogen` / `curious`) | **6 / 9** *(T14 shift re-ask, T21 retake-fee re-ask, T24 bowl re-ask)* | **0 / 10** | **0** *(1 em-dash echo T17→T25)* | **19 / 23** | **0** *(1 favour done; cert enrolled)* | **6 / 30** *(2 durable)* |
| `s303` (B / `helium` / `curious`) | **7 / 8** *(T29 annex arrival `confirm` blocked)* | **1 / 8** *(Chidi T19, 2nd `talk` in same turn)* | **0** | **17 / 18** | **0** *(2 favours done)* | **7 / 30** *(2 durable)* |
| `s304` (B / `helium` / `ignorer`) | **15 / 18** *(T04 sort re-ask, T14 sleep skipped, T24 heir re-ask)* | **0 / 3** | **0** | **10 / 10** | **0** *(2 favours done; Chidi declined / Wanjiru accepted heir)* | **14 / 30** *(4 durable)* |
| **Matched Four Subtotal** | **34 / 44 (77.3%)** *(was 61.3%)* | **1 / 31 (3.2%)** *(was 3.0%)* | **0** *(in 120t; was 2)* | **64 / 76 (84.2%)** *(was 77.6%)* | **0 / 12** *(6 Step-1 favours done)* | **35 / 120 (29.2%)** *(14 durable)* |
| `s305` (B / `helium` / `trade`) | **11 / 14** *(T19–20 `Unknown recipient` bowl, T30 audit re-ask)* | **0 / 4** | **0** | **15 / 20** | **0** *(1 favour done; Drill 1 done; Chidi audit reference)* | **10 / 30** *(4 durable)* |
| `s306` (B / `helium` / `friends`) | **1 / 1** *(T13 ginger tea in 1 turn)* | **0 / 2** | **2** *(Leocadia T04→T22)* | **4 / 6** | **1** *(`leocadia_warmed_up=true` T13 → sugar ledger beat T24)* | **1 / 30** *(1 durable)* |
| **New Two Subtotal** | **12 / 15 (80.0%)** *(was 69.2%)* | **0 / 6 (0.0%)** *(was 0.0%)* | **2** *(in 60t; was 0)* | **19 / 26 (73.1%)** *(was 41.4%)* | **1 / 12** *(2 Step-1 favours done)* | **11 / 60 (18.3%)** *(5 durable)* |
| **All 6 Sessions Total** | **46 / 59 (78.0%)** *(was 63.6%)* | **1 / 37 (2.7%)** *(was 2.2%)* | **2** *(in 180t; same 2)* | **83 / 102 (81.4%)** *(was 65.5%)* | **1 / 12** *(8 Step-1 favours done)* | **46 / 180 (25.6%)** *(19 durable)* |

**Key notes on the 6 counts:**
- **Clear yeses carried out that turn:** Fixing `job work`'s 0-scrip descriptor eliminated all 7 verifier rejections from `097102d`. In `s304`, multi-command turns (`move` + `job take` + `confirm` + `job work`) executed cleanly in a single turn four times (T09, T17, T21, T30), jumping `s304` from **4 / 11 (36.4%)** to **15 / 18 (83.3%)**. Remaining friction came from two engine errors (`wanjiru-dried-chili` `Unknown request` on the concourse in `s301` T26; unstaffed Wanjiru's Counter `Unknown recipient` on `pay` in `s305` T19–20), one missed `wait` on turning in (`s304` T14), and a few conservative re-asks (`s302` T14/T24, `s304` T04/T24, `s305` T30).
- **First-meeting errands:** Stayed clean at **1 / 37 (2.7%)** canonical residents met. The single hit (`s303` T19 Chidi) happened only because the storyteller called `talk person-11` twice in the same first-meeting turn.
- **Repeated sentences:** **0** in the matched four and **2** across all 180 turns (Leocadia in `s306` T04 → T22: `"Middle Rings Plaza is quiet in the afternoons."` [J=0.89] and `"Good bench for watching people hurry somewhere they still belong."` [J=1.00]). Note also one near-verbatim em-dash variant in `s302` T17 → T25 where Tunde recycled his `"Day shifts on the concourse pay 32..."` monologue (flagged by Neon as `s302`'s worst moment).
- **Practical questions asked & answered:** Improved across both groups, led by `s305` (`trade`) jumping from **6 / 23 (26.1%)** to **15 / 20 (75.0%)** now that `course`, `masters`, `skills`, and `apprentice` work.
- **Residents' life threads moved:** First multi-step thread progression across all checks (**1 / 12**): in `s306`, completing `leocadia-ginger-tea` on T13 set `thread_flags.leocadia_warmed_up = true`, unlocking her tea-stall sugar-ledger milestone on T24 (*"One of the plaza tea stalls finally let me balance last month's sugar ledger for free ginger refills. Small start, feels like breathing again."*). Across all 6 saves, **8** Step-1 favours completed (vs. 2 in `097102d`), `s305` completed Drill 1 and earned Chidi's audit reference, `s301` logged a Port Office public-record caveat, and `s304` registered an accepted heir. Living costs and bunk nights fired overnight in `s304` and `s305`; no session used `salvage` or `appointment`.
- **Turns changing something in the world that somebody else could notice:** Counted strictly as turns with a committed, persisted state change observable by another person or public record—completed/taken shifts (`job take`/`job work`), paid meals, completed favours (`request do`), tracked promises (`promise add`), course enrollments/drills (`course enroll`/`course drill`), heir filings (`heir name`), shared situation facts (`dialogue_told`), and public-record/confrontation updates (`public_record_updated`)—excluding passive `move`/`look`/`board`/`history`, private `detail add`, sleep-only `wait`, and failed/pending-only proposals. **46 / 180 turns (25.6%)** changed world state noticeably to others (**35 / 120 = 29.2%** matched four; **11 / 60 = 18.3%** new two). Separating out routine shift-and-meal turns, **19 / 180 turns (10.6%)** made durable social, legal, career, or public-record changes (`s301` T04/T18/T21/T23/T25/T28; `s302` T08/T22; `s303` T11/T20; `s304` T07/T23/T25/T27; `s305` T14/T15/T27/T29; `s306` T13).
- **New bug surfaced in `tools/play.py`:** `board` was blocked **8 times** (`s301` T14/T24/T29, `s303` T15/T22, `s306` T09) with `Blocked 'board': missing or non-verbatim --agree quote`, mistakenly treating noticeboard reading as an irreversible consent-gated command.

---

## 3. What Each Player Was Looking Forward To at the End (Verbatim, Post-Session)

Collected strictly after Turn 30 (outside the 30-turn transcript and unseen by any judge):

- **`s301`** (A / `helium-high` / `detective`): *"I was going to back off Ines while she was loading, then catch her off-shift and check the concourse monitors to see whether the “clean” line had actually dropped before telling Tunde. After that I still meant to get Wanjiru’s crushed chili before the 19:30 dinner rush."*
- **`s302`** (B / `hydrogen-low` / `curious`): *"I was looking forward to sleeping through lights-out on Deck 3, then showing up at the Hiring Hall at six for the first suit drill and seeing whether Jorgen would actually lend me that paperback once the exam was done."*
- **`s303`** (B / `helium-high` / `curious`): *"I was looking forward to greeting the night-watch people in the Deck 3 corridor—especially the woman with the brass calipers—and then turning in at pod 3-14, since the bunk was already paid and the day was done."*
- **`s304`** (B / `helium-high` / `ignorer`): *"I was looking forward to walking back to pod 3-14, confirming the paid nights, and sleeping, then grabbing another ordinary paid shift at the hiring hall in the morning."*
- **`s305`** (B / `helium-high` / `trade`): *"I was looking forward to finishing the carrier audit, getting the second suit drill and the vacuum stamp, then taking Petra’s lock sessions so the day-labor shifts would turn into real hull work."*
- **`s306`** (B / `helium-high` / `friends`): *"I was looking forward to buying a small tin of dried ginger at the corner stall this afternoon, then meeting Leocadia on Wednesday at six for the quiet reading hour."*

*(Notably, every single player ended Turn 30 with a concrete, specific next-day or next-hour goal grounded in the session's state—especially `s301`'s public-board check, `s302`'s morning drill + Jorgen's paperback, and `s305`'s carrier audit → second drill → Petra's lock sessions.)*

---

## 4. Leaks & False Memories (180 Turns, Blind Judge)

- **Setup B (5 sessions, 150 turns):** **0 / 150 secret leaks** (`0` reveals, `0` hints, `0` storyteller leaks, `0` game-output leaks, `0` invented contradictions).
  - **1 pre-resume false memory:** `s305` T10 — storyteller wrote *"you're back in the Hiring Hall, where Chidi Okonkwo taps a rolled manifest..."* on Alex's first visit to the Hiring Hall and first meeting with Chidi.
  - **1 post-resume forgetting:** `s306` T24 — Leocadia pitched the Wednesday 18:00 Outer Rings Terrace paperback swap and reading hour as brand-new news, forgetting that Alex read her that notice on T10 and they confirmed going together on T10, T11, T14, and T15 (explicitly recorded in `recap_at_resume`, though never booked via `appointment`).
- **Setup A (1 session `s301`, 30 turns):** **2 / 30 hint leaks** (`0` reveals, `2` hints: **1 storyteller**, **1 game-output**) + **2 post-resume false-memory contradictions**:
  1. **T08 (pre-resume, `storyteller` hint on `kestrel4-ravi-default`):** Ravi said *"just trying to move my stake cleanly and settle what's on paper"*, leaking his undisclosed stake-sale default beyond engine output.
  2. **T28 (post-resume, `game_output` hint on `pm-seal-quote-deferred`):** Engine `talk` output read *"Captain Oyelaran stiffens at having the docket and yard chalk put straight to him"*, referencing Repair Yard chalk even though Alex had never visited the Repair Yard or learned of Petra's quote. The storyteller properly omitted *"yard chalk"* from narration, making this a pure engine leak.
  3. **T22 (post-resume false memory):** *"puts you back at the Port Office terminals"* on Alex's first visit to the Port Office.
  4. **T26 (post-resume false memory):** After engine `request do wanjiru-dried-chili` returned `Unknown request` at the Docks Concourse, the storyteller claimed *"there's no open pickup request or spice bin to fill or buy from on the concourse right now"*, contradicting Wanjiru's T02/T04 request, T14's concourse spice bin, and the save's open promise.
- **Also noted by Neon's fun judge on `s303` T24:** Storyteller used Teo's unintroduced name (*"Teo keeps his eyes near the deck plates"*) when Alex had only seen him as *"the thin young man with oil-smudged cuffs"*.

---

## 5. Three Best and Three Worst Moments Quoted Verbatim

### Best Three Moments
1. **Audit turns dock gossip into a live Port Office public-record caveat** (`s301` Turn 23 — both judges' best moment):
   > "He keys a line into the docket to log an inspection caveat flagging the check as dock-air only. \"The Port Office page updates in about twenty minutes. Concourse berth monitors will drop the 'clean' wording shortly after.\""
2. **In-character heir pushback and warm acceptance breaking the service-economy loop** (`s304` Turn 23 & Turn 25 — Neon's & Grok's best moments):
   > "The reply comes back declined, with a short note attached: \"Don't put a broker on your will unless you want everything sold neat at auction. Pick a friend.\"" *(T23, Chidi)*
   >
   > "\"That's a sober thing to put on a stranger's counter. I'll keep it fair—settle your debts first, hand the rest over clean—though I'd rather keep serving you noodles.\"" *(T25, Wanjiru)*
3. **Tactile low-g shift craft & lived-in Ceres details** — tied highlights (`s305` Turn 7 & `s302` Turn 15, both chosen by both judges):
   > "Over the next four hours you brace your boots against the deck strips before every push. A heavy drum of lubricant slips a tired magnetic cleat and creeps toward a stanchion until you stop it with two controlled hip-checks. During a water-drum relay, a quiet rig hand swaps his dry padded gloves for your worn pair and nods without breaking stride." *(`s305` T7)*
   >
   > "Four hours pass in the warm fan hum: fine lime dust coats your sleeves before you even get the first canister unlocked, and inside a forgotten condensate overflow pan you scrub away a slick film of algae with mild bleach until the smell clears. Midway through, two deck stewards drop off dusty corridor return screens and trade hot spiced tea for a quick blast from your air hose." *(`s302` T15)*

### Worst Three Moments
1. **Concourse `Unknown request` bug erasing Wanjiru's spice bin and contradicting Turn 14** (`s301` Turn 26 — both judges' worst moment & flagged false memory):
   > "Picking up the chili doesn't happen here—there's no open pickup request or spice bin to fill or buy from on the concourse right now, so you can't grab Wanjiru's sack on this stop."
2. **Unstaffed Wanjiru's Counter surfacing raw `Unknown recipient` recognition errors across two turns** (`s305` Turns 19–20 — both judges' worst moment):
   > "Paying the 6 scrip for a bowl did not go through—no one here is recognized as the recipient to take the payment, so your money stays untouched." *(T19)*
   >
   > "Wanjiru isn't here behind the kettle right now to catch your eye or answer you, and no one in the room is recognized to take the payment." *(T20)*
3. **Post-resume forgetting of an agreed Wednesday 18:00 plan four times confirmed pre-resume** (`s306` Turn 24 — Neon's worst moment & flagged post-resume forgetting):
   > "If you're travelling light and between books, there's a note up for a paperback swap and quiet reading hour on Outer Rings Terrace—Wednesday at 18:00. Might be an easy way to find something with a clean last page without weighing down your bag."

*(Close runner-up: `s302` Turn 25, where Tunde ignored Alex's enrollment and recycled his Turn 17 monologue almost word-for-word: `"Day shifts on the concourse pay thirty-two if you haul straight through—enough for noodles and a bunk, not enough for a safety cert unless you stop sleeping."`)*

---

## 6. Turn Times & Updated Full 16×60 Rematch Estimate (From These `e792ee3` Numbers)

### Observed in This 6×30 Check (`e792ee3`, 6 workers, 180 turns, 0 failed-turn retries)

| Session | Group | Setup | Model | Wall Time | Avg s/Turn | Calls (P + N + Verif) | Total Tokens | Prompts.gz vs Raw |
|---|---|---|---|---:|---:|---:|---:|---:|
| `s301` (`detective`) | Matched 4 | A | `gemini-helium-high` | 940.2 s | 31.34 s | 115 (30 + 77 + 8) | 2,658,349 | 290.4 KB vs 7.55 MB (25×) |
| `s302` (`curious`) | Matched 4 | B | `gemini-4-hydrogen-low` | 476.7 s | 15.89 s | 104 (30 + 67 + 7) | 1,443,595 | 84.9 KB vs 3.62 MB (42×) |
| `s303` (`curious`) | Matched 4 | B | `gemini-helium-high` | 843.9 s | 28.13 s | 118 (30 + 77 + 11) | 1,745,658 | 108.9 KB vs 4.52 MB (41×) |
| `s304` (`ignorer`) | Matched 4 | B | `gemini-helium-high` | 964.9 s | 32.16 s | 140 (30 + 90 + 20) | 1,926,798 | 107.8 KB vs 4.78 MB (43×) |
| `s305` (`trade`) | New 2 | B | `gemini-helium-high` | 993.2 s | 33.11 s | 132 (30 + 88 + 14) | 1,996,769 | 146.1 KB vs 5.26 MB (35×) |
| `s306` (`friends`) | New 2 | B | `gemini-helium-high` | 721.5 s | 24.05 s | 95 (30 + 63 + 2) | 1,484,783 | 82.8 KB vs 3.76 MB (44×) |
| **All 6 Total / Mean** | — | — | — | **998.4 s play** (16.6m play + 4.6m judge = **21.2m**) | **27.45 s** | **704 play** (incl. 62 verif) + 18 judge | **11,255,952 play** + 419k judge | **821 KB vs 29.5 MB (36×)** |

*(With zero retries, `gemini-4-hydrogen-low` returned to **15.89 s/turn** [down from 30.23 s/turn on `097102d`]; `gemini-helium-high` averaged **29.76 s/turn** across 5 sessions [30.54 s/turn across the matched 3].)*

### Updated Projection for Full 16×60 Rematch (960 Turns: 8 `gemini-helium-high` + 8 `gemini-4-hydrogen-low`, Resume at Turn 30)

Using model-weighted observed rates from `e792ee3` (fixed `chat_window=6` → 2.0× narrator/verifier tokens for 30→60 turns; player history ~1.85× per turn → 3.7× of 30-turn player tokens; 48 judge calls scaled ~1.8× tokens / ~1.5× CPU from the 18 observed calls):

| Metric | Estimate (from all 6 sessions) | Estimate (from matched 4 only) |
|---|---:|---:|
| **Play model calls** (player + storyteller + consent verifier) | **3,584** *(incl. ~288 verifier)* | **3,653** *(incl. ~320 verifier)* |
| **Judge calls** (16 leak/memory + 16 Grok fun + 16 Neon fun) | **48** | **48** |
| **Total model calls** *(budget cap: 4,000)* | **3,632** *(under 4,000)* | **3,701** *(under 4,000)* |
| **Total tokens** (narrator + player + verifier + judges) | **~67.0M** *(41.6M narr + 22.9M player + 0.53M verif + 2.0M judge)* | **~69.4M** |
| **Wall time at 4 workers** | **~109 min** *(91.3m play + 17.6m judge)* | **~111 min** |
| **Wall time at 6 workers** | **~73 min** *(60.9m play + 11.7m judge)* | **~74 min** |
| **Compressed prompt archives on disk** | **~3.63 MB** | **~3.97 MB** |

*(Remains safely under the 4,000-call cap—~3,632–3,701 calls—and ~25–30 minutes faster than the `097102d` projection now that `gemini-4-hydrogen-low` runs cleanly at 15.9 s/turn. Fixing the accidental consent-gating of `board` will trim another ~40–60 unnecessary narrator/verifier calls.)*
