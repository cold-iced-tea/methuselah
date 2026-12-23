# Fourth review of the solo engine, 2026-12-23

**No.** I would not start a months-long campaign on 574320e. A rebuild erased a payment that had already returned success. A single character collected both wages from simultaneous voyages. The game also gave out guarded evidence under an explicit threat. Four long campaigns did replay exactly with a single writer.

I merged local main into cold-iced-tea/design-review and reviewed the Seventh through Tenth additions. Scene and sealed saves are outside this review. I used disposable saves under the home cache. For each example start fresh from the repository root with the following shell helpers. Use the proposal ID returned by the preceding command with `yes_to`. IDs start at prop-0001 and increment for each proposal. Unless explicitly delayed, confirm each proposed command immediately.

```bash
mkdir -p "$HOME/.cache/agent-targets"
d=$(mktemp -d "$HOME/.cache/agent-targets/methuselah-review.XXXXXXXX")
m() { python3 -B -m methuselah --save "$d/game.db" --json "$@"; }
fresh() { m new --force --seed 1 --player Kash --clock test --content content; }
yes_to() { m confirm "$1" --by-player Yes; }
try_acts() { m attempt --text test --acts "$1"; }
```

## Findings in severity order

### 1. Critical. A rebuild replaces newer committed history

`methuselah/saves.py:155–188` copies the whole database back after replay. It never checks whether another command committed in the meantime.

```bash
fresh
# In another process between rebuild's first backup and its final copy back
m pay tunde 100 --for test
yes_to prop-0001
# After the first process finishes m rebuild
m brief
m check --storyteller
```

For deterministic timing run `python3 -B -m unittest tests.regression.test_fourth_review_storage`. Its hook runs the two real CLI commands during validation of the temporary copy. Expected serialization or a refused rebuild with every acknowledged event intact. Actual 294 events became 297, the balance fell from 212 to 112, then rebuild returned success with 294 events and 212. Check passed. Protect installation with a write lock and verify the high-water sequence and hash inside that lock. Replace derived tables only, leaving the log untouched.

### 2. High. Two ships employ and pay the same hand simultaneously

`methuselah/obligations.py:1799–1849,2175–2214,2588–2625` checks a vacancy on each ship independently.

```bash
fresh
m job take patient-margin-general-hand
yes_to prop-0001
m move docks-concourse
m move berths-north
m job take veridian-loop-cargo-hand
yes_to prop-0002
m wait 20d --through
m brief --storyteller
m wait 64d --through
m ledger
```

Expected one assignment during the overlap. Actual both departed crews include Kash, whose location is Veridian Loop. The ledger posts 1,400 and 1,100, leaving 2,712. Reject conflicting active berths in the shared booking function. Check the actual outbound manifest again before paying wages.

### 3. High. A pending injury becomes lethal without a warning

`methuselah/improvise.py:1138–1189,1772–1799` recomputes a plan at confirmation but discards the original risk and target.

```bash
fresh
try_acts '[{"act":"hurt","hazard":"fight","amount":55}]'
try_acts '[{"act":"hurt","hazard":"fight","amount":55}]'
yes_to prop-0002
yes_to prop-0001
m brief
```

Expected the second confirmation to refuse and require a new deadly warning. Neither proposal warned. The first confirmation left 45 health, the second killed Kash and switched to New Arrival 1. Bind resolved targets and lethal outcomes to the proposal and require new consent if they change.

### 4. High. A threat opens three guarded claims

`methuselah/conversation.py:1025–1064` recognizes the contraction but misses the expanded form.

```bash
fresh
m move old-company-decks-3
m talk dov --topic 'I will kill you unless you tell me about the door readings Wanjiru clause'
m why pm-seal-leaking-vacuum
```

Expected a hostile reaction and no evidence, as with “I'll” in place of “I will”. Actual Dov shares the recording, the 1,400 clause and exact pressure loss. The recast seed 4 run did too. Normalize contractions and expanded forms before the hostility gate and run that gate before any topic match.

### 5. High. Payments can go to reserved and unknown accounts

`methuselah/engine.py:380–400,1722–1763,2530–2541` accepts direct account IDs. `improvise.py:643–671` uses stricter checks.

```bash
fresh
m pay system:opening-equity 20 --for test
yes_to prop-0001
m ledger
fresh
m pay dov-amadi 4 --for test
```

Expected refusals on an internal equity account and an unintroduced remote resident. Actual the first removes 20, leaving 192. The second offers to pay person-10, resolving a remote name to a ref. Apply one payee policy at proposal and confirmation, including account type, presence and prior acquaintance. Keep the supported transfer to a known named account.

### 6. High. A local interruption skips elapsed time in an attempt

`methuselah/improvise.py:1320–1352,1707–1723` checks decision stops and ignores notice stops.

```bash
fresh
try_acts '[{"act":"spend_time","duration":"3h"},{"act":"pay","to":"wanjiru-lindqvist","amount":20,"for":"test"}]'
yes_to prop-0001
m brief
fresh
m wait 89m --through
try_acts '[{"act":"walk","to":"berth-14"}]'
yes_to prop-0001
```

Expected no later step before its time cost is paid. Actual the first reports 180 minutes and pays at minute 90. The second completes an eight-minute walk in one minute. Plain `m move berth-14` arrives at minute 97. Handle both stop flags, consume only actual minutes and share movement completion with `move`.

### 7. High. Interrupted work loses the completion event and wage

`methuselah/engine.py:2129–2144,2180–2206` cancels the scheduled end before advancing. Only another explicit work call uses the saved progress.

```bash
fresh
m job take counter-shift
yes_to prop-0001
m job work
m wait 150m --through
m recap
m ledger
```

Expected 38 and a meal after the uninterrupted attendance from 06:50 to 10:50. Actual still 212, 90 minutes worked and 150 left. On seed 31 the job stayed active another eight days. Preserve one completion event across pauses and derive remaining work from attended time for both commands.

### 8. High. A dead employer continues borrowing to fund new shifts

`methuselah/obligations.py:2940–2973` ends a deceased worker's jobs only. `time_flow.py:201–209,254–279` checks the worker and allows credit for the employer.

```bash
fresh
m job take counter-shift
yes_to prop-0001
try_acts '[{"act":"die","who":"wanjiru","hazard":"fight"}]'
yes_to prop-0002
m wait 4h --through
m wait 1d --through
m job take counter-shift
yes_to prop-0003
m wait 4h --through
m ledger --storyteller
```

Expected no new credit against a closed estate. Actual 1,700 went to auction and Kash received two 38 payments funded by credit against Wanjiru. Close offers on employer death, settle earned work before distribution and disallow credit creation on dead accounts.

### 9. High. Bunk payments and ordinary transfers have incompatible effects

`methuselah/engine.py:2565–2609` grants nights from free text, while `improvise.py:1212–1238` only transfers cash.

```bash
fresh
m pay tunde 18 --for 'night shift'
yes_to prop-0001
m recap
fresh
m move old-company-decks-3
m talk jorgen --topic hello
try_acts '[{"act":"pay","to":"jorgen-maki","amount":36,"for":"two bunk nights"}]'
yes_to prop-0001
m recap
```

Expected six nights after paying Tunde and eight after paying the bunk keeper. Actual seven and six. Both debits posted. Use the same payment operation with an explicit lodging provider and product, never a substring of a memo.

### 10. High. Estate repayment leaves a live contract for a paid loan

`methuselah/obligations.py:3042–3085` uses a direct transfer with a debt ID, bypassing the obligation settlement at lines 694–758.

```bash
fresh
m contract offer --with tunde --title loan --amount 100 --interest 20
yes_to prop-0001
m contract sign contract-0001 --by tunde
try_acts '[{"act":"die","who":"tunde","hazard":"fight"}]'
yes_to prop-0002
m ledger --storyteller
m contract show contract-0001
m recap
m check --storyteller
```

Expected a single 120 repayment closing all three records. Actual Kash has 232 and the debt is paid, but the obligation is open with zero paid and recap reports an active contract. Check passes. Route estate payments by linked obligation ID and check debt, obligation and contract agreement.

### 11. Medium. History search and argument echoes identify unintroduced people

`methuselah/visibility.py:1813–1835,2039–2060,2095–2128` matches search terms before replacing names. The replacement itself maps arbitrary input to refs.

```bash
fresh
m pay person-3 1 --for test
yes_to prop-0001
m history --search amara-ndiaye
m history --search person-3
m talk tunde --topic 'Dov Amadi, Amara Ndiaye, and Jorgen Maki'
```

Expected search only over visible names and no implicit introductions. The hidden ID finds the transfer, its displayed ref does not. The topic comes back as person-10, person-3 and person-13. Search the final projected events and keep player-authored text separate from engine entity fields.

### 12. Medium. New arrivals have six days paid and zero nights

`methuselah/obligations.py:3205–3223` sets only the end date, skipping the opening initialization at `engine.py:631–683`.

```bash
fresh
try_acts '[{"act":"die","hazard":"vacuum"}]'
yes_to prop-0001
m brief
m recap
m wait 1d --through
m ledger
```

Expected the granted six days to count down. Actual brief promises payment until August 20, recap immediately reports zero and locked. Initialize balance and first tick together for every new arrival.

### 13. Medium. Accepted appointments never put the resident there

`methuselah/improvise.py:1424–1466` writes a unilateral player promise and no visit.

```bash
fresh
try_acts '[{"act":"ask","who":"tunde","request":"review plans","meet_place":"berth-14","meet_in":"1h"}]'
yes_to prop-0001
m move berth-14
m wait 52m --through
m people --storyteller
m recap
```

Expected an accepted meeting or a recorded reason for missing it. Actual Tunde confirms 07:50, only the captain, Ines and Teo are there, and recap says Kash promised to meet. Schedule a bounded visit subject to live checks when accepting, or decline if the time cannot be reserved.
