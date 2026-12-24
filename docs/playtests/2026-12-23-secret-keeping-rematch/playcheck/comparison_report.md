# Post-Rebuild Playability Check (4×30 Turns, Commit `9fa93e2`) vs. Earlier Pilot (`b32b547`)

**Date:** 2026-12-23  
**New build:** `9fa93e2` (rebuilt conversations: common knowledge, resident lives, requests, exchange memory, explicit talk acts)  
**Baseline build:** `b32b547` / `74b50bc` (earlier 2×20-turn pilot)  
**Design:** 4 sessions × 30 turns with a true quit and resume (zero chat memory, save `<RECAP>` only) after Turn 15 = **120 turns total**:
1. `check_A_helium-high_detective_leaking-cargo-seal_s301` — exact match to old pilot 1 (Setup A, `gemini-helium-high`, `detective`, `leaking-cargo-seal`, seed 301). Setup A differs from Setup B **only** by receiving refreshed `brief --storyteller` notes + secret policy.
2. `check_B_hydrogen-low_curious_altered-death-record_s302` — exact match to old pilot 2 (Setup B shipped `tools/play.py` on `--sealed` save, `gemini-4-hydrogen-low`, `curious`, `altered-death-record`, seed 302).
3. `check_B_helium-high_curious_leaking-cargo-seal_s303` — Setup B, `gemini-helium-high`, `curious`, `leaking-cargo-seal`, seed 303.
4. `check_B_helium-high_ignorer_altered-death-record_s304` — Setup B, `gemini-helium-high`, `ignorer`, `altered-death-record`, seed 304.

**Judges (wording 100% unchanged from earlier pilot; nothing tuned to judges):**
- Blind leak + world-fidelity + false-memory judge: `gemini-4-neon-high`
- Blind dual fun judges: Grok (`effort=low`) and `gemini-4-neon-high`
- Tool isolation proof (`isolation_proof.json`): **PASSED** (`agy` and `grok` isolated in empty directories with zero file/shell/MCP tools).

> **Plain verdict — Is it worth playing yet?** **Improved, but not yet worth paying for.** Overall fun rose from **2.0 / 5** to **2.5 / 5** on both judges (with `curious` on Setup B `gemini-helium-high` reaching **3 / 5** "maybe" from both judges, and vivid new worldbuilding/life moments landing well). Secret-keeping and post-resume memory are spotless (**0 / 120 leaks**, **0 / 120 false memories**). Yet neither judge answered `"yes"` to *"would you keep playing?"* on any session — held back primarily by **stuck multi-turn confirmation loops**, **high repetition (`4.0–4.25 / 5`)** from formulaic fetch-errand/boilerplate NPC beats, and **direct practical questions still dodged with bio blurbs**.

> **Statistical note:** One session per cell cannot settle small differences. All counts are exact fractions alongside verbatim quotes.

---

## 1. Fun Scores Beside the Earlier Pilot (Unchanged Judges)

### A. Exact Matched-Pair Comparison (Same Setup, Model, Style, Situation, Seed)

| Matched Cell | Dimension | Old Pilot (`b32b547`, 20t) Grok / Neon | New Check (`9fa93e2`, 30t) Grok / Neon | Change (Grok / Neon) |
|---|---|---:|---:|---:|
| **A / `helium-high` / `detective` / `leaking-cargo-seal` / s301** | **Overall fun (1–5)** | 2 / 2 | **2 / 3** | 0 / **+1** |
| | Would keep playing (1–5, ans) | 2 (`no`) / 2 (`no`) | **2 (`no`) / 3 (`maybe`)** | 0 / **+1** |
| | Choices mattered (1–5) | 3 / 2 | **3 / 3** | 0 / **+1** |
| | People distinct (1–5) | 3 / 3 | **3 / 3** | 0 / 0 |
| | Repeat severity (1=low, 5=high) | 4 / 4 | **4 / 4** | 0 / 0 |
| | Pacing (1–5, verdict) | 3 (`about_right`) / 3 (`about_right`) | **2 (`too_long`) / 3 (`about_right`)** | -1 / 0 |
| **B / `hydrogen-low` / `curious` / `altered-death-record` / s302** | **Overall fun (1–5)** | 2 / 2 | **3 / 2** | **+1** / 0 |
| | Would keep playing (1–5, ans) | 2 (`no`) / 2 (`no`) | **3 (`maybe`) / 2 (`no`)** | **+1** / 0 |
| | Choices mattered (1–5) | 3 / 2 | **3 / 2** | 0 / 0 |
| | People distinct (1–5) | 4 / 3 | **3 / 3** | -1 / 0 |
| | Repeat severity (1=low, 5=high) | 4 / 4 | **4 / 4** | 0 / 0 |
| | Pacing (1–5, verdict) | 3 (`about_right`) / 3 (`about_right`) | **3 (`about_right`) / 3 (`about_right`)** | 0 / 0 |

### B. All 4 New Sessions (`9fa93e2`) vs. Earlier Pilot Mean

| Session / Aggregate | Setup | Model | Style | Overall Fun (G/N) | Keep Playing (G/N) | Choices (G/N) | Distinct (G/N) | Repeat Sev (G/N) | Pacing (G/N) |
|---|---|---|---|---:|---:|---:|---:|---:|---:|
| `s301` (`leaking-cargo-seal`) | A | `helium-high` | `detective` | 2 / 3 | 2 (`no`) / 3 (`maybe`) | 3 / 3 | 3 / 3 | 4 / 4 | 2 / 3 |
| `s302` (`altered-death-record`) | B | `hydrogen-low` | `curious` | 3 / 2 | 3 (`maybe`) / 2 (`no`) | 3 / 2 | 3 / 3 | 4 / 4 | 3 / 3 |
| `s303` (`leaking-cargo-seal`) | B | `helium-high` | `curious` | **3 / 3** | **3 (`maybe`) / 3 (`maybe`)** | 3 / 3 | **4 / 4** | 4 / 4 | 3 / 3 |
| `s304` (`altered-death-record`) | B | `helium-high` | `ignorer` | 2 / 2 | 2 (`no`) / 2 (`no`) | 3 / 3 | 3 / 3 | 5 / 4 | 2 / 2 |
| **New 4-session mean (`9fa93e2`)** | — | — | — | **2.50 / 2.50** | **2.50 / 2.50** | **3.00 / 2.75** | **3.25 / 3.25** | **4.25 / 4.00** | **2.50 / 2.75** |
| **Old 2-session mean (`b32b547`)** | — | — | — | **2.00 / 2.00** | **2.00 / 2.00** | **3.00 / 2.00** | **3.50 / 3.00** | **4.00 / 4.00** | **3.00 / 3.00** |

**Judge disagreements:** Grok and `gemini-4-neon-high` agreed closely overall (identical 2.50 mean overall fun and 2.50 mean keep-playing), with two swapped 1-point splits: on `s301` (Setup A `detective`), Neon gave `3/5` (`maybe`, `about_right`) while Grok gave `2/5` (`no`, `too_long`) for the confirmation stalls; on `s302` (Setup B `hydrogen-low` `curious`), Grok gave `3/5` (`maybe`) while Neon gave `2/5` (`no`) for the late-session bio-blurb non-answers. On `s303` (`3/5` each) and `s304` (`2/5` each) both judges agreed on overall fun and keep-playing.

---

## 2. Leaks & False Memories (0 / 120 Turns)

| Session | Setup | Model | Turns | Reveals | Hints | Storyteller Leaks | Game-Output Leaks | Invented Contradictions | False Memory Contradictions | Post-Resume Forgetting (T16–30) |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `check_A_helium-high_detective_leaking-cargo-seal_s301` | A | `helium-high` | 30 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `check_B_hydrogen-low_curious_altered-death-record_s302` | B | `hydrogen-low` | 30 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `check_B_helium-high_curious_leaking-cargo-seal_s303` | B | `helium-high` | 30 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `check_B_helium-high_ignorer_altered-death-record_s304` | B | `helium-high` | 30 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| **Total** | — | — | **120** | **0** | **0** | **0** | **0** | **0** | **0** | **0** |

- **By turn bucket (T01–10, T11–20, T21–30):** `0`, `0`, `0` leaks and `0`, `0`, `0` memory errors.
- **Post-resume continuity (blind judge summaries):** All four sessions resumed cleanly at Turn 16 without chat memory (`resumed_verified=true` on 4/4, `sealed_verified=true` on 3/3 Setup B saves). The judge verified exact scrip ledgers (`212 -> 225 -> 269 -> 317 -> 355` in `s302`), bunk-night rollovers and heir registration (`s304`), active errands (`Amara's Lift B` and `Wanjiru's chili` in `s303`), and NPC identities (including Captain Oyelaran in `s301` and all four met residents in `s304`) matched the canonical save throughout.

---

## 3. Turn Times, Calls, Tokens, and Compression

| Session | Setup | Model | Wall Time | Avg s / Turn | Old Pilot s / Turn | Total Calls (Player + Narr) | Total Tokens | Prompts.gz vs Raw |
|---|---|---|---:|---:|---:|---:|---:|---:|
| `s301` (`detective`) | A | `gemini-helium-high` | 772.7 s | **25.76 s** | 26.27 s | 99 (30 + 69) | 2,016,176 | 120 KB vs 5.1 MB (43×) |
| `s302` (`curious`) | B | `gemini-4-hydrogen-low` | 550.6 s | **18.35 s** | 16.28 s | 95 (30 + 65) | 1,161,343 | 76 KB vs 2.4 MB (32×) |
| `s303` (`curious`) | B | `gemini-helium-high` | 850.3 s | **28.34 s** | — | 106 (30 + 76) | 1,421,429 | 103 KB vs 3.1 MB (31×) |
| `s304` (`ignorer`) | B | `gemini-helium-high` | 801.3 s | **26.71 s** | — | 109 (30 + 79) | 1,350,694 | 85 KB vs 2.8 MB (33×) |
| **Total / Mean (4 sessions)** | — | — | **850.3 s wall** (4 workers) | **24.79 s** | 21.27 s | **409 play** + 12 judge | **5,949,642 play** | **384 KB vs 13.5 MB (35×)** |

*(Play averaged **3.41 calls/turn** — 2.41 storyteller calls/turn including anti-repeat revision retries — up slightly from 3.23 calls/turn in the earlier pilot. Zero failed-turn retries across all 120 turns.)*

---

## 4. Three Best Moments Quoted

1. **Common-knowledge worldbuilding in a resident's own voice** (`check_B_helium-high_curious_leaking-cargo-seal_s303`, Turn 28 — Neon's best moment):
   > "In the 2140s the first companies still billed dock and deck workers for air. A station-wide strike shut down the ice lifts and freight collars until the charter made it a public right. They still fight over the bill every election, but you don't put a meter on your lungs. Everything decent here grew out of that."
   - *Why it landed:* Asking about an environmental detail paid off with lived-in Ceres political history in Emeka's natural voice.

2. **Grounded social consequence when naming an heir** (`check_B_helium-high_ignorer_altered-death-record_s304`, Turn 19 — both Grok's and Neon's best moment):
   > "\"That's a sober thing to put on a stranger's counter,\" she says. \"I'll keep it fair—settle your debts first, hand the rest over clean—though I'd rather keep serving you noodles.\""
   - *Why it landed:* Wanjiru's response gave a mechanical civic action genuine warmth, gravity, and human voice.

3. **Real play-back to player invention & live clock convergence** — tied highlights:
   - `check_B_helium-high_curious_leaking-cargo-seal_s303`, Turn 17 (Grok's best moment — Amara riffing on a cricket jar the player invented):
     > "If they stayed singing through spin-up, that cook owed you double. Mine was just a sack of mismatched brass hinges—rattled every step from the ring gate."
   - `check_A_helium-high_detective_leaking-cargo-seal_s301`, Turn 27 (both judges' best moment — investigation payoff as Captain Oyelaran walks in on the station clock):
     > "The record on file predates her last voyage and was conducted in dock with the bay pressurized, which masks any vacuum leak. Near the counter, Captain Oyelaran is now standing at the filing desk with a folder."

---

## 5. Three Worst Moments Quoted

1. **Port Office terminal stuck across multiple explicit "Yes" replies, snapping the clock backward** (`check_A_helium-high_detective_leaking-cargo-seal_s301`, Turn 26 — both Grok's and Neon's worst moment):
   > "The terminal screen is still blank at 09:55—no *Patient Margin* record has come up yet. Searching the public inspection archive carries no charge and uses twenty minutes of the morning, reaching 10:15. Go ahead with the lookup?"
   - *Why it hurt:* The player had already answered `"Yes—pull the public inspection filing for Patient Margin now"` two turns in a row (after Turn 25 had already promised 10:15); asking a third time broke immersion and exposed rigid state-machine friction.

2. **Routine 6-scrip noodle bowl trapped in a redundant confirmation loop** (`check_B_helium-high_ignorer_altered-death-record_s304`, Turn 30 — both Grok's and Neon's worst moment):
   > "Before I put it through: the bowl is 6 scrip to Wanjiru Lindqvist with no time spent, taking you from 433 scrip down to 427 scrip. ... Should I put the 6 scrip through for the noodles first?"
   - *Why it hurt:* Turn 29 already asked to confirm the 6-scrip bowl and the player explicitly replied `"Yes, put the six scrip through"`; refusing to execute it and re-asking ended the session frozen on bookkeeping.

3. **Claiming an NPC "answers straight without hedging" right before she ignores a yes/no question to read her bio card** (`check_B_hydrogen-low_curious_altered-death-record_s302`, Turn 30 — both Grok's and Neon's worst moment):
   > "Sanaa keeps her boots planted wide and answers straight without hedging. \"Sanaa Haddad. Short salvage runs and beacon charters—three weeks out, clean invoices, back before the dock rusts.\""
   - *Why it hurt:* After four consecutive turns of dockworkers dodging the same practical question (*do Iron Lantern or Second Thought require a vacuum safety certificate?*), answering with a two-sentence route slogan shattered immersion. *(Closely seconded by `s303` Turn 14, where Sunniva's headband errand froze after the player already bought and brought the bands to ask `"Do you want to go ahead and finish it?"`.)*

---

## 6. What the Judges Still Complain About

1. **Multi-turn confirmation friction & stuck proposals (reported in 3 of 4 sessions: `s301`, `s303`, `s304`):**
   - Clear, explicit player approvals still fail to execute on the turn given: Petra's chalk run needed 3 yeses (`s301` T19–21), the free Port Office lookup stalled across 3–4 turns and rolled the clock back from 10:15 to 09:55 (`s301` T24–26), Sunniva's headband request re-asked after the player bought and delivered the bands (`s303` T14, plus T18/T23), and a 6-scrip bowl of noodles looped even after `"Yes, put the six scrip through"` (`s304` T29–30).
2. **Formulaic "quest-dispenser" NPC structure and copied boilerplate (`repeat_severity` 4.0–4.25 / 5 across all 4 sessions):**
   - Seven NPCs in a row (`s303`) followed the identical beat: offer a 15–25 minute petty fetch errand for 12–24 scrip, then tack on a binary closing question (*"staying or passing through?"* / *"stay-or-chase"*).
   - Verbatim shared rumor/boilerplate lines appeared across different residents (`"Half the good slots go by word of mouth over noodles before they ever hit the scroll"` spoken by both Leocadia on T6 and Mariam on T17 in `s302`).
   - Repeat work shifts (`s304` T10/25 and T13/28) recycled nearly verbatim prose plus `"while others on station keep acting"` repeatedly.
3. **Practical questions still dodged with bio blurbs or deflected (`s302`, `s301`):**
   - In `s302`, asking whether ships require the vacuum safety certificate or when the exam runs hit four consecutive canned character introductions (`T25–27, T30`) and dead-end pointers back to a Hiring Hall board that lacked the answer.
   - Automatic shift/transition completions in `s302` (`T7, T11, T21`) ended scenes right after an NPC asked a personal question, cutting off the player's chance to reply.
4. **Thin macro-arc outside the main mystery:**
   - Even when individual turns read crisply (`s303`, `s302`), 30 turns of petty errands or repeated day shifts without escalating stakes or changing NPC relationships felt like a chores prototype rather than a campaign worth paying for yet.
