# Third review, GPT-6.3 Astra, 2026-12-23

I reviewed a git archive of 121ffc0447cd39513635495894e7f4087c4e0d82 against work-split through the Sixth additions and both earlier reports, reran the 15 full-review cases through the CLI with variations, and changed no workspace files.
Three intact campaigns rebuilt identically and continued identically, but the CLI still accepts a permanent time block, replaces world events, leaks secrets and settles obligations without the required voyage or payment.

Evidence and conventions
- Each run starts with python3 -m methuselah --json --save FILE new --seed 1 --clock test --content content unless specified, with the same prefix for subsequent commands, confirm ID --by-player test for proposals and --through on long waits unless testing stops
- A(effect) means attempt --text test --effects '[effect]' followed by confirm, S(effect) wraps it in {"type":"schedule","after":"1m","effects":[effect]}, D means A({"type":"person_dies","who":"$player","cause":"accident"})
- Loan path in order — move old-company-decks-3 → act talk-former-hand → move wanjiru-counter → move docks-concourse → move repair-yard → act ask-repair-quote → move docks-concourse → move wanjiru-counter → act offer-repair-loan, then for signed add move berth-14 → act sign-loan-protect-source
- E = methuselah/engine.py, S = situations.py, O = operations.py, V = visibility.py, W = world.py, L = content/situations/leaking-cargo-seal.json
- Campaign A, seed 1, counter work, private record and promise, death to Tunde, 24 weeks, 389 events • B, seed 7, crew loss to Amara, then her death and new arrival, 26 weeks, 393 events • C, seed 1, signed loan, 70 days, death to Wanjiru, another 20 weeks, 433 events
- All three passed check --storyteller and a separate rebuild of a closed-file copy with zero differences in every derived table, then wait 9d --through and look on both produced identical derived tables and full event rows • 12w versus 84 × 1d matched except sequence references, 72 extra events in the long wait

Earlier full review, by number
1–2 Original recursive mint/learn/resolve and 300 overspend refused, ordinary sibling schedules both fire, overspend after scheduling fails once without stalling • still unsafe for explicit IDs, omitted fields and deferred presence below
3 Original contract show, ledger, wrong-place act and day-four history search clean, loan view only total and own share, player check only ok • other leaks below
4 Walking away blocked act, tell and pay by ref, dead payee refused • incomplete time rechecks below
5 Direct hold transfers and remote custom signing refused • cross-hold payees still possible
6 Unknown place and single negative rate refused • batches and ship transitions still unsafe
7 False belief relayed unchanged from Tunde via Kash to Wanjiru • privacy changes still partial
8–9 Tunde as heir cannot see or keep Kash’s unrelated promises, read private transcript, confirm old proposals or auto-sign, and a dead Tunde does not sign
10 Unsigned 64-day refund and forced loss after repair signing fixed, ordinary repayment still wrong
11 Crew joins and resumes computed schedules, unpaid fulfilment persists
12 All 30 recast seeds loaded, completed former-hand and quote actions and passed check after 12 weeks • conversation and applicant failures below
13–15 Dropped state_meta rebuilt, new --force restarted at seq 1, real ledger read caught up and paused at 07:20 for a 07:50 deadline with scratch last_real_epoch moved back two hours • decision bypasses below

Findings, with smallest fixes

1 CRITICAL — S:2494–2505,1756–59 and E:1150–66
A(S({"type":"set_value","subject":"patient-margin","key":"seal_leak_kpa_hr"})) accepted without value → wait 2m and wait 1d --through repeatedly exit 1 with Internal error 'value', check green, rebuild preserves the jam
Require all fields and types recursively at admission and execution, convert malformed queued data to a terminal failed event within the existing savepoint

2 CRITICAL — S:1990–2001, queue.py:32
A({"type":"schedule","id":"sit:leaking-cargo-seal:default","after":"1m","effects":[{"type":"money_transfer","from":"$player","to":"tunde-bhatt","amount":1}]}) → wait 12w leaves ship departed forever and check green, two schedules with id x also silently lose the first
Generate IDs internally for improvised work, reject collisions with any pending rule

3 HIGH — db.py:428–444 and E:3295–3315
Hold sqlite3 reader BEGIN then SELECT count(*) FROM events on a new save, run CLI wait 1d to success, copy only the database with reader still open → copy has 283 events against live 297, previous day and check green • normal closed copies worked
Use SQLite backup for supported copying and report busy checkpoints, document raw copies only after all connections close
Separately pay tunde 100 --for test → wait 1h → simulate damage on scratch copy by deleting event 286 (ledger_posted) → check detects gap but rebuild exits 0 with data.ok false and changes Kash from 112 to 212
Verify chain before reset and validate replay before committing, roll back and exit nonzero on failure

4 HIGH — S:2404–15,2425–30,2555–65,1485–1527
From counter A(S({"type":"money_transfer","from":"dov-amadi","to":"$player","amount":80})) → wait 1m takes distant Dov’s whole balance, because deferred mode remains on when firing • A({"type":"contract_set","contract":"contract-pm-dov-silence","status":"active","parties":["$player","dov-amadi"]}) → contract show reveals private 1,400 clause
Validate presence at firing and permit only visible, authorized contract transitions with immutable parties, using contract operations

5 HIGH — E:2709–25, S:1756–74,2494–2528,1850–76,1598–1636
A(S({"type":"money_transfer","from":"$player","to":"wanjiru-lindqvist","amount":200})) quotes zero, wait 1m leaves 12, immediate type money-transfer alias does the same • two add_value effects in one attempt on patient-margin seal_leak_kpa_hr with delta -0.15 each turn 0.2 into −0.1
Normalize once, quote all immediate and contingent outflows and validate against state after each prior effect
job take patient-margin-general-hand → A({"type":"ship_status","ship":"patient-margin","status":"arrived"}) pays 1,400 at 06:50 without sailing, or instead wait 4d → A({"type":"person_move","person":"$player","to":"wanjiru-counter"}) → talk wanjiru succeeds while underway
Require a real departure per arrival, route improvised movement through normal aboard and location checks

6 HIGH — O:469–476,608–644, E:3017–3054, O:543–554
contract offer --with tunde --title one --amount 200 → contract offer --with wanjiru --title two --amount 5 --payee hold:contract-0001 → contract sign contract-0002 --by wanjiru → contract sign contract-0001 --by tunde refused with 205 held instead of 200, check green • same trick on the repair hold strands excess after signing
Disallow reserved accounts as payees at offer and release, verify deposited totals on every signing path
contract offer --with tunde --title stale --amount 200 --due 1h → wait 2h BEFORE confirm → confirm succeeds, wait 1m --through logs 07:50 after 08:50 and wait 12w leaves 200 offered with no expiry
Reject past deadlines on confirm and provide expiry/refund or withdrawal for unsigned custom offers

7 HIGH — E:1618–21,2464–2495,2839–50,3090–3135, O:601–611
One-hour custom offer as above confirmed immediately and signed by Tunde still pauses wait 2h at 07:20, move docks-concourse silently consumes the stop without --through • job take clinic-parcel → wait 3h before confirm accepts expired 09:00 parcel • first two loan actions → move wanjiru-counter → move berth-14 → wait 305m → act warn-applicant succeeds at 13:02 despite Tunde signing at 13:00
Cancel obsolete stops on all closure paths, respect stops throughout timed actions and re-evaluate actor, deadline, presence and conditions at completion

8 HIGH — L:274–279,447–459, E:2839–2879, O:807–902
wait 7h → Tunde signed but job list still offers the only general-hand berth, Kash can take it too • wait 12w on untouched seed 1 marks Tunde’s 1,400 berth, Dov’s 1,400 and Wanjiru’s 640 fulfilled, with only a captain fine posted after opening, Tunde still 145
Reserve the same job for both paths, post obligations once and require linked payment before fulfilment

9 HIGH — L:327–365, S:1873–76, O:816–858
Signed loan → wait 5d still berthed → wait 59d arrived with departed_at NULL and 2,692 open credit debt for 1,836 + 216 + 640, although loan fulfilled • taking the berth right after signing adds another 1,400 to Tunde as well as Kash even though Tunde never joined
Schedule actual departure after repairs, tie settlement to arrival with proceeds covering the actual contracts and pay only the booked holder

10 HIGH — E:1201–1253, S:1342–1376
job take veridian-loop-cargo-hand → wait 20d → wait 64d leaves 212 and job active after return, another 12d carries Kash out again unpaid • insert A({"type":"ship_status","ship":"veridian-loop","status":"lost"}) after day 20 and the carrier still returns at day 84 with Kash dead and Daria missing
Use shared arrival settlement and remove completed crew, cancel and guard carrier cycles on loss

11 HIGH — L:340–350, O:1167–1248, E:2464–2495,1414–1445
Signed loan → heir name amara → D → wait 12w pays 216 to dead Kash after probate, Amara gets only 12 • heir name amara → job take counter-shift → A(schedule D after 1h) → job work credits dead Kash 38, while wait 4h correctly credits zero • taking shift, leaving for 3h then returning by hour four earns full pay
Route outstanding receivables through estate, use one shift completion path with continuous attendance, current holder and life checks

12 HIGH — V:196–209,874–934,1167–1190, E:2134–41,2523–27,2779,3170–72, S:2411–12
Seed 1 pay person-3 1 --for test → confirm and ledger print amara-ndiaye while people still shows met false, pay person-10 1 --for test and heir name person-10 reveal Dov remotely, job list gives unmet IDs • oversized improvised transfer from wanjiru-lindqvist prints exact 1,700 balance, D on Tunde returns unofficial cause and estate 145 to player
Restrict matching to known or present people/accounts, project refs through every response including ledger and errors, return public death notice only and generic insufficient-funds refusals for others

13 HIGH — S:658–691, E:1743–56,1825–44, L:121–136
new --seed 4 --recast → move old-company-decks-3 → talk dov --topic door deflects and simultaneously shares leaking-cargo-seal-patient-margin-leak-fact, seed 1 recast Jorgen shares it too • default cast talk dov --topic "door readings clause" refuses all three, then act talk-former-hand gives all three without trust or evidence
Bind topic guards with rendered claims and apply one disclosure predicate to topic, fallback and equivalent action

14 HIGH — S:430–441,2196–2217, L:151–164,255–279
20 of seeds 1–30 recast applicants lack any schedule slot at their assigned berth • seed 2 --recast → first two loan actions → move wanjiru-counter → move berth-14 → wait 5h → act warn-applicant unknown at 12:47, Ravi at claims-exchange, one hour later signed anyway
Require a reachable meeting before deadline during casting or schedule a visit, enforce location and signer presence on NPC execution

15 MEDIUM — knowledge.py:148–159,317–349, V:62–75
talk tunde --topic door → A({"type":"learn_fact","who":"$player","fact":"pm-door-inspected-clean","source":"told_by:tunde-bhatt","keep_source_private":true}) → why still names Tunde because ordinary talk stored source_detail told_by • same explicit source_person with privacy true then false stays private because any historical match suppresses the update
Canonicalize told_by identity per speaker and deduplicate against only the latest claim for that source

16 MEDIUM — O:1233–46, W:344–350,1125–36
heir name dov → wait 9h → talk dov --topic hi succeeds at counter → D → brief places Dov back on Deck 3 at the same minute
Capture the heir’s effective location in player_switched before changing control and project it on replay

Months-long campaign — No, until queued work and rebuild/copy are recoverable, improvised and timed actions enforce live authority and costs, contracts/voyages/wages settle through one estate-aware path, and viewer filtering plus recast knowledge and schedules hold across every entry point.
