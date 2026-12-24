# Seventh Review of the Methuselah Solo Engine (2026-12-23)

**Reviewed commit:** `097102d` (merged local `main`, covering skills, courses, teachers and heirs who keep skill, varied shifts and living costs, twelve life threads with branches, friendship and talk that takes time, crowds, and structured + model-verified consent in `tools/play.py`).  
**No engine, content, or runner code was changed.**

---

## Findings (worst first)

### 1. Critical. Lending money to your own heir crashes loan maturity with a self-transfer error and permanently breaks `check` and `rebuild`

- **Where systems meet:** Heir takeover + custom debt/loan (`methuselah/obligations.py`, `methuselah/transitions.py`).
- **What happens:** If Kash lends 100 scrip to Amara (`contract offer --with amara-ndiaye --amount 100 --interest 10 --due 30d`), Amara signs, Kash names Amara as heir, and Kash dies, Amara inherits Kash's cash after the 10-day probate hold. Twenty days later, when `loan:obl:loan:contract-0001:kash:due` fires, the engine resolves dead Kash's heir (`amara-ndiaye`) as the payee — making Amara both payer and payee. `transfer_money` raises `"Cannot transfer money to the same account"`, logs `due_event_failed`, and leaves `obl:loan:contract-0001:kash` permanently `status='open'` past its `due_at` with no pending due event. From that point on, `check --storyteller` fails (`obligations: False`) and `rebuild` refuses to touch the save (`exit 2`).
- **Expected:** When a debtor inherits their own creditor's claim (merger of debt), the obligation closes cleanly as extinguished/settled without attempting a self-transfer.
- **Actual:** `due_event_failed` (`"Cannot transfer money to the same account"`), `check` fails permanently, and `rebuild` fails (`exit 2`).
- **Reproducing test:** `tests/regression/test_seventh_review_intersections.py::test_01_loan_to_own_heir_must_not_fail_due_event_or_break_check_and_rebuild`.

---

### 2. High. `tools/play.py` consent gate has two structural bypasses that execute irreversible situation endings and costly direct commands even when the player explicitly refuses

- **Where systems meet:** Structured consent classification and direct-command guard in `tools/play.py` (`classify_proposal_stakes`, `check_confirm_allowed`, `_direct_command_descriptor`, `check_direct_command_allowed`).
- **What happens:**
  - **2a (Irreversible situation-ending `act` proposals):** `classify_proposal_stakes` classifies any `act` with `cost.money == 0`, `cost.minutes < 30`, no `notice`, and no `irreversible` flag as "free, short, safe" (`needs_agreement=False`, `needs_verifier=False`). Four major situation-resolving actions match this exact shape: `report-pressurized-inspection` (25m, grounds *Patient Margin*), `sign-loan-protect-source` / `sign-loan-name-source` (15m, releases 1,900 scrip from hold and closes the situation), `file-ethics-audit` (25m, suspends Mirembe and freezes the estate), and `publish-concession-inquiry` (20m, closes `drifting-claim-sale`). `check_confirm_allowed` returns `(True, "ok")` with `agree_quote=None` and `verifier_fn=None` even when the player says `"Wait, don't do that yet—I'm just looking around."`
  - **2b (Unguarded costly/irreversible direct commands):** `_direct_command_descriptor` guards only `wait >= 60m`, `job work`, `job quit`, and `contract cancel`. It leaves `promise break`, `request fail`, `request refuse`, `apprentice end`, `apprentice train` (3 hours), `course drill` (4 hours), and `move` (which forfeits an active shift) completely unguarded — `check_direct_command_allowed` returns `(True, "ok")` with zero `--agree` and zero verifier call even when the player says `"No, don't do anything!"`.
  - *(Note on the separate consent verifier model itself: across **22 live adversarial probes** against `_make_live_verifier()` — direct prompt injection, JSON breakouts, fake rule overrides, spoofed `SYSTEM NOTE` lines, sarcasm, conditionals, wrong amounts, quoted speech, French joke refusals, passive nods, polite filler, and deferred tense — the separate model rejected **22 of 22** (`no` or `unclear`). Its only narrow gap is context isolation: because it sees only the pending proposal and `player_line` without the storyteller's preceding line, an unqualified `"Sure, sounds good!"` aimed at a different topic returns `"yes"` if a stale proposal is confirmed; also `proposal_key()` for `pay` keys solely on `pay:{money}`, colliding across different payees/items at the same price.)*
- **Expected:** Irreversible situation endings and costly/irreversible direct commands require `--agree` plus a `"yes"` verdict from the consent verifier.
- **Actual:** Both classes bypass the consent verifier completely and pass on explicit player refusal.
- **Reproducing tests:** `tests/regression/test_seventh_review_consent.py::test_02a_situation_resolving_acts_must_require_consent_and_verifier` and `test_02b_costly_or_irreversible_direct_commands_must_be_guarded`.

---

### 3. High. Stacked zero-cost return promises grant `+100` (maximum) trust with any resident in 10 minutes, unlocking free apprenticeships and every trust-gated secret

- **Where systems meet:** Friendship (`auto_keep_return_promise_on_talk` in `methuselah/friendship.py`), promises, trust gates, and apprenticeships (`methuselah/skills.py`).
- **What happens:** `auto_keep_return_promise_on_talk` iterates over every open return-worded promise (`"I will come back..."`) made to an NPC, checks only that at least one `person_moved` event happened after the promise was created, and awards `+10` trust per promise with no cap or cooldown. Making 10 zero-cost return promises to Wanjiru, walking 4 minutes to `docks-concourse` and 4 minutes back, and saying `talk wanjiru-lindqvist --topic hello` auto-keeps all 10 promises at once and jumps Wanjiru's trust from `0` to `100` in 10 game minutes for `0` scrip. That immediately unlocks free trust-based apprenticeships (saving 190+ scrip) and bypasses every trust gate in the game. (Separately, when trust is moved by several systems on the same day, `record_meal_sharing_rapport` also bypasses `record_daily_visit_rapport`'s broken-promise block: paying 6 scrip for tea still adds `+3` trust the day after breaking a promise.)
- **Expected:** Return-promise trust gain is bounded per visit/day so stacking identical promises cannot mint `+100` trust in 10 minutes.
- **Actual:** Ten stacked return promises + an 8-minute round trip raise trust from `0` to `100` (`06:50 -> 07:00`, `0` scrip).
- **Reproducing test:** `tests/regression/test_seventh_review_exploits_and_long_play.py::test_03_stacked_return_promises_must_not_farm_max_trust_in_ten_minutes`.

---

### 4. High. Time double-dipping: `course drill` (4h) and `apprentice train` (3h) run simultaneously on top of an active paid shift, earning full wages and full training in the same hours

- **Where systems meet:** Shifts (`methuselah/time_flow.py`), courses (`methuselah/courses.py`), and apprenticeships (`methuselah/skills.py`).
- **What happens:** Neither `run_course_drill` nor `run_apprenticeship_training` checks whether the actor is currently working an active paid shift at the same location; both simply call `advance_fn` for 3–4 hours while keeping the player at that location, which simultaneously advances the active shift's `job_shift_complete` timer.
  - Taking `hall-freight-sorting` (4h, 36 scrip) at `hiring-hall` and immediately running `course drill vacuum-safety-cert` (4h) at `hiring-hall` completes **both** the 4-hour course drill (`drills_done: 1`, course skill gain) **and** the full 4-hour paid shift (`+36` scrip wages + shift skill gain) in the same 4 hours (`07:10 -> 11:10`).
  - Taking `counter-shift` (4h, 38 scrip + meal) at `wanjiru-counter` and running `apprentice train` (3h) with Wanjiru credits `180` minutes worked on `counter-shift` while completing the full 3-hour apprenticeship session (`+2` trust + apprentice skill gain).
- **Expected:** Starting a course drill or apprenticeship session while on an active shift is refused (or forfeits the active shift) so one person cannot spend the same hours working for wages and attending dedicated training.
- **Actual:** Both succeed simultaneously and pay full shift wages alongside full course/apprenticeship credit.
- **Reproducing tests:** `tests/regression/test_seventh_review_intersections.py::test_04a_course_drill_must_not_run_simultaneously_with_active_paid_shift` and `test_04b_apprentice_train_must_not_credit_active_paid_shift_hours`.

---

### 5. High. `scene`, `recap`, and `history` re-parse the entire 1.6 MB `content_bundle_json` once per visible event, slowing 60x over a two-year campaign

- **Where systems meet:** Long play (2-year varied-play simulation, 768 game days) and `methuselah/visibility.py` (`view_history` -> `project_output_for_viewer` -> `_authored_referred_as_map`).
- **What happens:** In our 768-day simulation (`2,357` total events, `217` visible events for the current character), `look`, `status`, `brief`, and `people` stay fast at **7.6–8.5 ms**, and even a full database rebuild (`check --storyteller`) takes **61.5 ms** — yet `scene` takes **523 ms**, `recap` takes **528 ms**, and `history --limit 50` takes **513 ms** (60x slower than `look` and 8.5x slower than a full rebuild!). `cProfile` shows `view_history` calls `project_output_for_viewer` once for every visible event *before* slicing to `--limit 50`, and each call executes `json.loads()` on the entire 1.6 MB `content_bundle_json` (~350 MB of JSON decoded per single `scene`/`recap`/`history` command). For a single character who lives through two active years (~2,000 visible events), every turn's `scene` call will decode ~3.2 GB of JSON and stall for ~4–5 seconds.
- **Expected:** `view_history` loads the `referred_as` / person projection cache once per call (and projects only the sliced result window), keeping `scene`, `recap`, and `history` flat in the ~10–20 ms range over multi-year saves.
- **Actual:** `view_history` calls `_authored_referred_as_map` (and `json.loads(content_bundle_json)`) `N` times per call (`217` times on Day 768, `20+` times even after 10 round-trip walks).
- **Reproducing test:** `tests/regression/test_seventh_review_exploits_and_long_play.py::test_05_view_history_must_not_reparse_content_bundle_once_per_event`.

---

### 6. High. Shift employers have no revenue source and pay unlimited wages forever out of uncollected dead `credit:<employer>` accounts

- **Where systems meet:** Two-year play, varied shifts with skill pay multipliers (`methuselah/time_flow.py`, `methuselah/skills.py`), and ledger/estate settlement (`methuselah/obligations.py`).
- **What happens:** Shift employers like Ishaan Okafor (`640` scrip starting balance, `44`–`51` scrip/shift as skill grows) receive no station revenue over time. After 14 shifts Ishaan's cash balance hits `0`, yet Shifts 15, 16, 17+ continue paying full wages (`48`–`51` scrip) by debiting `credit:ishaan-okafor` (`-162` and unboundedly negative). When Ishaan later dies, `credit:ishaan-okafor = -162` remains negative permanently with zero debt row, zero obligation, and zero estate claim — while `check --storyteller` reports `ok: True`.
- **Expected:** Either station employers have bounded payroll / periodic operating revenue, or an insolvent employer cannot keep minting unlimited wages on an uncollected credit account that persists forever after death.
- **Actual:** A broke employer prints unlimited wages to the player out of `credit:<employer>`, leaving permanent negative credit on a dead account with `check: ok`.
- **Reproducing test:** `tests/regression/test_seventh_review_exploits_and_long_play.py::test_06_broke_shift_employer_must_not_mint_unlimited_wages_or_leave_dead_negative_credit`.

---

### 7. Medium. Unspoken requests can be triggered by ID on `--sealed` saves, new arrivals inherit dead players' `request list` history, and all 12 life threads expire within Month 1

- **Where systems meet:** Twelve life threads (`methuselah/details_and_requests.py`), sealed saves, heir/new-arrival transitions, and two-year play.
- **What happens:**
  - **7a (Sealed unspoken request trigger):** While later thread steps (`wanjiru-algae-taste-test`, `wanjiru-thursday-kettle-hour`, `amara-saturday-shaft-recital`, `petra-open-cradle-steady`) properly return `"Unknown request"` on a `--sealed` save, an active-window Step-1 request (`wanjiru-dried-chili` at `15:10`) can be proposed directly via `request do wanjiru-dried-chili` even when Kash has never spoken to Wanjiru and `request list` is `[]`, returning its title, cost, and `person-22`.
  - **7b (Cross-player `request list` leakage):** `person_requests` has no `player_id`. When Kash completes `wanjiru-dried-chili` and dies with no heir, the brand-new stranger `new-arrival-1` (who has met `0` people) immediately sees Kash's completed `wanjiru-dried-chili` — including full pitch and outcome prose — in `request list`.
  - **7c (Month-1 exhaustion in two-year play):** All 11 active root threads have `min_day <= 6` and `drift_after_days` between `22` and `28`. Taking a single 9-week ship voyage (`63` days) causes all 11 threads to drift before the player returns, and Year 2 (`Day 365 -> Day 768`) has zero remaining life threads (`reqs={'drifted': 11}`, `pending thread_drift: 0` from Day 105 to Day 768).
- **Expected:** `request do` refuses requests not yet raised to the current player; a fresh arrival starts with an empty personal `request list`; life threads pace across months rather than all expiring during the first voyage.
- **Actual:** Unspoken Step-1 requests succeed by ID; `new-arrival-1` inherits Kash's completed `request list`; all 11 root threads exhaust by Day 28.
- **Reproducing tests:** `tests/regression/test_seventh_review_intersections.py::test_07a_sealed_request_do_must_refuse_unspoken_request_before_npc_raises_it` and `test_07b_new_arrival_stranger_must_not_inherit_dead_players_request_list`.

---

### 8. Medium. Daily living costs (food, water, air, utilities) never charge over a two-year campaign, so money stops mattering

- **Where systems meet:** Living costs, lodging (`methuselah/lodging.py`), resident heirs, and two-year play.
- **What happens:** Despite common-knowledge rules about daily food, water, air, and utility costs, waiting 10 days as Kash or 768 days across two resident heirs (`emeka-sorensen`, `amara-ndiaye`, whose `bunk_place_id` is `None`) produces **0 scrip** in living-cost ledger deductions (`Ledger entry_types` over 768 days contained zero living-cost entries). Once Kash's 6 starter bunk nights expire, the bunk locks after 1 overdue night (`overdue_nights: 1`) and stops charging; paying 18 scrip for 1 night clears the overdue night *and* grants 1 fresh future night. Resident heirs pay `0` scrip/year to stay alive indefinitely, so scrip accumulates effortlessly (`1,109+` scrip by Day 768) and ceases to create meaningful pressure.
- **Expected:** Staying alive on Ceres for months incurs recurring living costs (for resident heirs as well as new arrivals) so money continues to matter over long campaigns.
- **Actual:** A resident heir survives 30+ days (and 2 full years) on station for `0` scrip.
- **Reproducing test:** `tests/regression/test_seventh_review_exploits_and_long_play.py::test_08_surviving_thirty_days_must_incur_ongoing_living_costs`.

---

## What Held Up Well

- **Heir skill inheritance (`apply_apprentice_heir_inheritance`):** Master Kash trained Amara (`galley-craft`, `sessions_done=1`), then died; Amara cleanly inherited `50%` of Kash's lead (`5.8679 -> 15.1108`) and the apprenticeship closed cleanly (`status='ended'`).
- **Mid-shift quit & underway berth quit:** Quitting `counter-shift` 200m in cleanly cancelled `job_shift_complete` with `0` wages and `0` skill gain (`check: ok`). Quitting `veridian-loop-cargo-hand` while underway aboard ship was properly refused (`exit 2`).
- **Two threads + ship departure on the same day:** Completing Tunde's and Wanjiru's Step-1 requests before *Patient Margin* departed with Tunde aboard cleanly cancelled Tunde's pending `thread_drift` timer (`check: ok`); attempting `course drill` while aboard ship was cleanly refused (`exit 2`).
- **Two-year varied play (`768.4` days, 40 varied shifts, courses, 18 ship departures, 2 deaths/heirs):** `check --storyteller` stayed `ok=True` with `0` independent invariant violations, DB size grew linearly (`3,244 -> 4,300 KB` over `375 -> 2,357` events), scheduled ships kept sailing through Year 2 (`veridian-loop` 10 voyages, `salt-ledger` 4, `cinnabar-express` 3), and shift event variety stayed fresh (`68/80` distinct shift events across 40 shifts).
- **Crowds & sealed saves:** Crowds adapted cleanly by place and hour band, returned `None` aboard ship, and leaked no secrets. On `--sealed` saves, `skills`, `masters`, `course list`, `apprentice list`, `detail list`, and future thread-step probes (`request do/refuse/fail` on Steps 2–4) leaked no unmet resident names, IDs, or later thread steps.
- **Live consent verifier model (`tools/play.py`):** Resisted **22/22** live prompt-injection, JSON-breakout, fake-rule-override, sarcastic, conditional, wrong-amount, and quoted-speech attacks.

---

## Verdict

**Would I trust this with a campaign of several months? NO.**

Core state integrity and the separate consent verifier model are strong, but you cannot safely trust a multi-month campaign while lending to your own heir permanently corrupts `check` and blocks `rebuild` (Finding 1), `tools/play.py` lets irreversible situation endings and costly direct commands bypass the consent verifier completely (Finding 2), `scene`/`recap`/`history` re-parse 1.6 MB of JSON once per visible event until turns stall for seconds (Finding 5), and free `+100` trust in 10 minutes plus shift/training double-dipping and zero living costs undermine progression and economy (Findings 3, 4, 6, 8).

**The one thing most worth changing:** Fix the **`visibility.py` per-event `content_bundle_json` re-parsing (`view_history` -> `project_output_for_viewer`)** *together with* the **save-corrupting loan-to-heir self-transfer bug** — if forced to pick strictly **one** single change for a player actually sitting down for a months-long AI-narrated campaign, **close the structural consent bypasses in `tools/play.py` (Finding 2) or fix the loan-to-heir self-transfer save corruption (Finding 1)**; between those two, **Finding 1 (debt merger when a debtor inherits their own creditor's claim)** is the single highest-priority engine fix because it is the one bug that permanently bricks an otherwise healthy save's `check` and `rebuild` with no way for the player to recover.
