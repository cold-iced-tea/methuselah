# Makers Stage A review at 18bb81b

**Do not merge Stage A yet, and do not lift `settlement.py` as the shared exchange engine.** Lift its idea of one path with finite resources, and rebuild the core. The shared production line is fixed and held in every case I tried. The engine still checks one set of resources and spends another, lets borrowers walk away from loans, and stops for everyone when one firm sends a bad number.

All four faults handed over from the first reviewer are real:

| Lead | Result | Finding |
|---|---|---|
| (a) Two firms erase another pair's loan by reusing its deal id | Reproduced. A $4,000,000 balance disappears with no loss recorded | 2 |
| (b) A replay changes which buyer gets five tanks | Reproduced. `earth-launch-b2` becomes `earth-launch-b1` | 6 |
| (c) A tank uses 153 more fabrication hours than the site had | Reproduced exactly: 803 needed, 650 available | 1 |
| (d) With less aluminium the order fails after the buyer paid | Reproduced. The buyer is out $400,000 with no tank, and the year stops half done | 1 |

(c) and (d) have the same cause.

I read the code at `18bb81b` and ran my own cases against it without changing it. I did not run the project's test suite. File references are under `methuselah/makers/`.

## Findings, worst first

Each snippet runs on its own after the setup block at the end.

### 1. Blocker: an order does not reserve what its suppliers will use

`settlement.py:179–319, 321–368, 370–445, 552–760`

`_check_qty_feasible` checks the seller's hours and materials. `_max_suborder_qty` then checks each supplier against the same untouched pools. Nobody adds the two together. The commit recalculates everything, so a clash appears only after money has moved.

**Hours (c).** A tank needs 650 fabrication hours, and its four plates need 153 from another firm. The site has 650 contract hours and neither firm has staff. The plate maker takes 153, the tank maker takes the 497 left, and line 699 drops the rest. The tank ships anyway. The missing 153 hours are never paid for either.

**Materials (d).** The site has aluminium for the tank but not for the plates. The buyer pays, the seller buys its metal, and the assertion at line 652 then fails.

```python
def one_tank(hours=6e5, aluminium=7.4e10):
    p = earth_place()
    p.external_contract_labour_hours["fabrication"] = hours
    p.local_materials["aluminium"].annual_supply_kg = aluminium
    s = sim([firm("a", plant={"tank": 5}), firm("b", plant={"structural_plate": 45}), firm("z")], places={"earth": p})
    t = dict(part_id="a-tank", qty_per_year=1, unit_price=400000.0, duration_years=1)
    prop, acc = pair("S", "supply_contract", "a", "z", t)
    try:
        s.step_round({"a": {"rd_spend_by_skill": {"fabrication": 2e5}, "submissions": [tank("a")], "deal_actions": [prop]},
                      "b": {"rd_spend_by_skill": {"fabrication": 5e4}, "submissions": [comp("b", "structural_plate")]},
                      "z": {"deal_actions": [acc]}})
    except AssertionError as e:
        print(e)
    return s
s = one_tank(hours=650.0)
print(s.firms["z"].stock_parts, s.firms["b"].current_flow.units_produced)  # 1 tank, 4 plates: 650 + 45*4*0.85 = 803 hours
s = one_tank(aluminium=256.76)  # wanted 4, got 0 (annual_material_limit_exhausted:aluminium)
print(s.firms["z"].cash, s.firms["z"].stock_parts, s.current_year)  # 19510000.0 {} 2030
```

Two more routes reach the same fault:

- **A firm's own part.** If the tank names a plate made by the same firm, both jobs are checked against the same staff. With one worker and 150 contract hours it had 1,950 hours, and it did 2,305 hours of work making three tanks and twelve plates.
- **A supplier with little cash.** `_max_suborder_qty` never checks money. A plate maker holding about $2,800, with no bank and a price of $120, stops the year with the same assertion.

Default Earth is too large to show this: 480 random years there had no overrun. Small places will. In 720 random years where firms had no staff and the site had 1,000 to 8,000 contract hours per skill, 310 years used hours nobody had, 81,122 in total. In 60 runs with every supply tight, 34 stopped on the assertion.

**Fix.** Build one plan covering the seller and every supplier, reserve all of it, then carry out exactly that plan. If any step fails, nothing should have changed.

### 2. Blocker: a loan can be made to disappear

`engine.py:1597, 1601–1618, 1718, 1729–1784` · `corporate.py:419–447`

There are four ways, and none of them records the lost principal.

- **Reuse the id (a).** Line 1718 stores the new deal under an id chosen by the players, without checking whether it is taken. Firms C and D sign a $1 loan called `L1`, and A's $4,000,000 claim on B is gone. An unaccepted proposal can be overwritten the same way at line 1597, so a stranger can block a deal by guessing its id.
- **Break it.** A borrower that owes $4,000,000 sends `break`, pays the default $150,000 penalty and owes nothing more. If the terms set `break_penalty` to 0, it pays nothing at all.
- **The lender closes or is bought.** The loan is marked broken. The borrower is free, and neither the lender's owner nor its buyer gets the claim.
- **Reach the end date.** `is_active` stops collection after the last year. A borrower that missed most of its final payment and was restructured still owed $2,500,000. It was not billed in the next three years. I added $2,000,000 to its cash by hand to keep it open that long, and none of that went to the lender.

```python
L = dict(principal=5e6, interest_rate=0.1, duration_years=5)
def lent(*others, **extra):
    s = sim([firm(f) for f in ("a", "b") + others])
    prop, acc = pair("L1", "interfirm_loan", "a", "b", {**L, **extra})
    s.step_round({"a": {"deal_actions": [prop]}, "b": {"deal_actions": [acc]}})
    return s
def show(s):
    d = s.active_deals["L1"]
    print(d.party_a, d.party_b, d.remaining_principal, "broken", d.broken, "a received",
          s.firms["a"].current_flow.total_inflows_cents() / 100, "loss", s.loss_ledger.to_dict()["total_losses"])
s = lent("c", "d")  # reuse the id
prop, acc = pair("L1", "interfirm_loan", "c", "d", dict(principal=1.0, interest_rate=0.0, duration_years=1), 2031)
s.step_round({"c": {"deal_actions": [prop]}, "d": {"deal_actions": [acc]}}); show(s)  # c d 0.0, a received 0.0, loss 0.0
s = lent()  # break it
s.step_round({"b": {"deal_actions": [dict(prop, action="break", counterparty="a")]}}); show(s)  # a received 150000.0, loss 0.0
s = lent()  # the lender closes
s.step_round({"a": {"corporate_actions": [corp("close", y=2031)]}}); show(s)  # 4000000.0 still owed, broken, loss 0.0
```

**Fix.** The engine issues the id. A loan is a debt that ends only when it is paid, forgiven by the lender or written off as a recorded loss. When the lender closes or is bought, the claim passes to its owner or buyer.

### 3. Blocker: one malformed answer stops the game for every firm

`engine.py:606, 1563–1664` · `schema.py:1248–1282`

The parser rejects non-finite numbers in deal terms but not text, `None` or huge finite numbers. Any one of these stops the year:

- a loan with `principal`, `interest_rate` or `duration_years` set to `"x"`, or a rate of `None`
- a supply contract with `qty_per_year="ten"`. This needs no accomplice, because the proposal alone does it
- `borrow` with `amount=1e307`, or R&D spending of `1e307`
- `initial_categories=5` when founding a firm, or hiring `10**400` workers

The damage stays. Bills already paid that year are not undone, and `current_year` does not advance. Trying again charges everyone twice. The failed answers are already in the replay log, so the saved game cannot be replayed either.

```python
s = sim([firm("a", plant={"tank": 5}, workers={"fabrication": 6}), firm("w")])
bad = pair("Q", "supply_contract", "a", "w", dict(part_id="a-tank", qty_per_year="ten", unit_price=1e5))[0]
try:
    s.step_round({"a": {"submissions": [tank("a")], "deal_actions": [bad]}})
except ValueError as e:
    print(e)
print(s.current_year, s.firms["w"].cash)  # 2030 19910000.0
s.step_round({})
print(s.current_year, s.firms["w"].cash)  # 2031 19820000.0, two years of admin charged for one
try:
    replay_simulation(s.export_replay_log())
except ValueError as e:
    print("replay:", e)
```

This is the "a bad entry can stop all companies" part of the earlier finding 6. The example given there is fixed. The fault is not.

**Fix.** Give each deal type a typed form with limits, checked before the year starts. Run the year so that an error restores the state from before it.

### 4. High: firms change hands without both sides agreeing

`engine.py:2343–2412, 1644–1656` · `settlement.py:302`

- **Unwilling sale.** Once a firm has missed one bill, `default_count` never returns to zero. From then on anyone can buy it with `acquire` at 1.15 times equity, and its owner is not asked. I set the count to 1 by hand on a healthy firm, and it was taken the same year.
- **No price named.** A `merge_propose` without an amount is taken as a proposal at half the target's equity. B accepted with an amount of $12,345, and A was charged $7,455,000. Neither side had named that figure.
- **A closed firm can be sold.** B sends `close` and `merge_accept` in one answer. Its owner collects the firm's own cash and then A's $9,000,000. A receives nothing.
- **Offers never expire.** A $9,000,000 offer from 2030 was accepted in 2036, just after B sold all its plant. There is no way to withdraw an offer. Deal proposals work the same way.
- **The engine sets a supplier's price.** When a design does not name a maker, the chosen maker is paid 90% of its list price and cannot refuse. Plates listed at $4,723.80 sold for $4,251.42.
- **Secrecy is not compared.** The proposer's `is_secret` flag applies even if the accepter's answer says otherwise.

```python
def take(b, act_a, acts_b):
    s = sim([firm("a"), b], lenders={})
    s.firms["b"].default_count = act_a.pop("defaults", 0)
    s.step_round({"a": {"corporate_actions": [act_a]}, "b": {"corporate_actions": acts_b}})
    print(s.firms["b"].alive, s.firms["b"].acquired_by, s.firms["a"].current_flow.outflows_cents["acquisition_paid"] / 100,
          "owner of b got", s.firms["b"].current_flow.outflows_cents["liquidation_payout"] / 100)
take(firm("b", cash=8e6, plant={"tank": 5}), dict(corp("acquire", "b", 1.1e7), defaults=1), [])      # False a 11000000.0
take(firm("b", cash=15e6), dict(year=2030, action="merge_propose", target_firm="b"), [corp("merge_accept", "a", 12345.0)])  # 7455000.0
take(firm("b", cash=5e6, plant={"tank": 5}), corp("merge_propose", "b", 9e6), [corp("close"), corp("merge_accept", "a", 9e6)])  # 9000000.0, owner 13871500.0
```

**Fix.** Every sale needs two signatures on the same written terms, including the price and an expiry date. Check that both firms are still open when it is carried out.

### 5. High: orders pass the funds check and then leave bills unpaid

`settlement.py:437–443, 527–532, 570–581, 738–757`

- **The same bank money is counted twice.** The buyer's credit and the seller's credit are each measured against the full bank. With $500,000 in the bank, the buyer borrows it all to pay. The order reports `ok`, five tanks are delivered, and $85,834.75 of wages and $96,941.82 of supplier bills go unpaid. Without the contract there are no losses. With $2,000,000 in the bank, the order itself leaves none.
- **Royalties are missing from the check.** A licensee owing 35% sold five tanks at $215,000 with almost no cash and no bank. The order passed, and the licensee paid $358,884.35 of the $376,250.00 due. It was closed that year. With no royalty, the same order left no unpaid bill.
- **Losses are counted twice.** A borrower with no bank took $5,000,000 for two years, paid the first instalment, then spent the rest on plant. It paid $104,000 of the final $2,750,000 and closed. The lender lost $2,646,000. The loss ledger says $5,146,000, because the same principal is added at the missed payment and again at closing.

```python
def shared_bank(cash_in_bank, contract=True):
    bank = LenderPool("bank", "earth", 10**10, cash_in_bank * 100, max_single_borrower_share=1.0)
    s = sim([firm("a", cash=6e6, plant={"tank": 5}), firm("z", cash=6e6)], lenders={"earth": bank})
    s.step_round({"a": {"rd_spend_by_skill": {"fabrication": 1e5}, "submissions": [tank("a")]}})
    s.firms["a"].cash_cents = to_cents(90000 + PlantLine("tank", 5, 1).overhead_cost())  # just this year's fixed bills
    s.firms["z"].cash_cents = to_cents(90000)
    prop, acc = pair("S", "supply_contract", "a", "z", dict(part_id="a-tank", qty_per_year=5, unit_price=1e5, duration_years=1), 2031)
    s.step_round({"a": {"deal_actions": [prop]}, "z": {"deal_actions": [acc]}} if contract else {})
    l = s.loss_ledger.to_dict(); print(cash_in_bank, contract, "wages", l["workers"], "suppliers", l["suppliers"], "a alive", s.firms["a"].alive)
shared_bank(500_000)         # wages 85834.75 suppliers 96941.82 a alive False
shared_bank(500_000, False)  # wages 0.0 suppliers 0.0 a alive True
shared_bank(2_000_000)       # wages 0.0 suppliers 0.0 a alive True
```

**Fix.** Put credit and royalties in the same reservation as everything else in finding 1.

### 6. High: a replay is not always the same game

`engine.py:336–345, 437–458, 1970, 2641–2690` · `tenders.py:206–290`

**Buyer order (b).** The save sorts buyers by id. The live game keeps the order it was given, and that order decides who is served first and who gets the 45% share of demand. The default buyers are safe only because their relative order within each type matches the sorted order. With shuffled buyers, 215 of 240 replays differed.

**Missing actions.** The log holds only firms' answers. A place added with `add_place` is absent from the replay, and so is a firm created by calling `trigger_worker_split` directly.

```python
B = default_earth_buyers()
s = sim([firm("a", plant={"tank": 5}, workers={"fabrication": 6})], buyers={k: B[k] for k in ("earth-launch-b2", "earth-launch-b1")})
s.step_round({"a": {"submissions": [tank("a")]}})
r = replay_simulation(json.loads(json.dumps(s.export_replay_log())))
print([(x.buyer_id, x.initial_units) for x in s.cohorts], [(x.buyer_id, x.initial_units) for x in r.cohorts])  # b2 live, b1 replayed
```

**Fix.** Save buyers in the order they were given, or sort them in the live game too. Log every call that changes the world.

### 7. Medium: contracts that do not do what they say

`engine.py:1669–1715, 1729–1764`

- **A joint venture belongs to the proposer.** `parent_firm_id` is set to A alone. A put in $1 and B put in $2,500,000. When the venture closed a year later, A received all $2,410,001 that was left and B received nothing.
- **Exclusivity has no effect.** Z paid $2,000,000 for it. A sold five tanks to someone else that year. Nothing reads the deal after the fee is paid.
- **Short delivery costs nothing.** The shortfall is logged. There is no penalty, no carry-over and no right to leave.
- **Ids decide who is served.** Contracts run in order of deal id. When two buyers each wanted all five tanks, the one whose deal was called `A1` got them all, even when the other was proposed first.

```python
s = sim([firm("a", cash=3e6), firm("b", cash=3e6)])
prop, acc = pair("J", "joint_venture", "a", "b", dict(contribution_a=1.0, contribution_b=2.5e6, jv_firm_id="jv"))
s.step_round({"a": {"deal_actions": [prop]}, "b": {"deal_actions": [acc]}})
before = {f: s.firms[f].cash for f in "ab"}
s.step_round({"jv": {"corporate_actions": [corp("close", y=2031)]}})
print({f: s.firms[f].cash - before[f] for f in "ab"})  # a 2320001.0, b -90000.0, after each pays 90000 of admin
```

## What held

I wrote a separate recount and ran it over 2,007 random years and about 325,000 orders. The worlds mixed supply contracts, loans, tenders and trade credit.

- **Lines are counted once.** No line made more than its yearly capacity. Two contracts and a tender shared one five-slot line as 2 + 1 + 2. Selling part of a line cuts it that year. After a merger, a line of 5 plus a line of 5 made 10 the next year.
- **Workers are counted once by firm.** In a split, the parent keeps the leavers' hours for that year and the new firm gets them the next. In a merger the target's hours are not used twice. Finding 1 is the exception: the pool is overdrawn within a single order.
- **Goods have a source.** Outside components stayed within their yearly limits, and raw materials did in every year that finished. The exception is the labour in finding 1.
- **Money balances.** The world total matched to the cent in every year that finished. That does not catch findings 2, 4 or 5, where the money is all there and the claim is what is lost.
- **Supply contracts are paid for what they deliver.** Payment equalled quantity times price on every order. A three-year contract for four tanks paid for 4, 4 and 2 as the buyer ran short of cash, then stopped.
- **Terms must match.** Different prices, parties or deal types were refused, apart from the cases in finding 4.
- **Replay works with default buyers.** In the runs that finished, all 1,744 saves, one after each round, replayed identically. Continuing from each of them also reached the same end. Two full 20-year games with entry, splits and events did the same from each of their four saves. A save in the middle of a round is not possible, because the log holds whole rounds.

**The earlier findings.** Finding 1 is fixed. Findings 2, 3, 4 and 6 are fixed for the examples given, but parts of each survive: buying a firm against its will (2, now finding 4 here), limits on labour and materials (3, finding 1), erasing a loan (4, finding 2), and stopping the game or changing a replay (6, findings 3 and 6). I did not recheck the parts on tax, private briefs or text passed between firms.

## Is `settlement.py` a good start for the shared exchange engine?

**No, not as code. Yes, as a list of the right questions.** It is one firm's factory order with payments inside it. The shared engine has to carry out contracts it has never seen, between people who do not trust each other. [Joining the pieces](../joining-the-pieces.md) has already settled the base: whole scrip, a transfer that happens completely or not at all, and a `ref` that pays only once. This file has none of those three. `methuselah/ledger.py` is closer, since it already posts balanced entries in whole numbers.

### Lift

| What | Why |
|---|---|
| One entry point for every exchange | It is why the shared line now holds |
| Finite yearly pools that every order draws down | Scarcity is real, and one recount can check it |
| Trial reservations across the rows of a parts list | The right idea in `_plan_component_sourcing`. It only needs to cover every firm and every resource |
| Paying the receiver in the same call that charges the payer | Nothing is left half paid between two firms |
| Cash that cannot go below zero, and a reason for each partial fill | Players need to know why an order failed |
| A ledger of who bore each loss | Keep it, but record each loss once |

### Replace

| What is there | What to build | Why |
|---|---|---|
| A check, then a separate recalculation that changes live objects | One list of moves for money, goods, hours and credit. Reserve it, then apply that same list or none of it | Findings 1 and 5 |
| `assert` as the last safeguard | A normal refusal with everything put back. Python can also be run with assertions switched off | Findings 1 and 3 |
| Ids chosen by players, and orders with no id | Ids issued by the engine, and a `ref` on every transfer | A repeated message must not pay twice, and nobody may overwrite another's contract |
| Contract terms as a loose dictionary | A small set of typed clauses: deliver, pay, lend, hold a deposit, by a date, or else. Players combine clauses and never supply code | Thousands of authors will send bad input, by accident or on purpose |
| A contract that is either active or broken | Offered, signed, due, partly met, met, in breach, ended. Both signatures cover the same text and an expiry date | Findings 2, 4 and 7 |
| Nothing set aside when a contract is signed | Deposits and goods held by the engine, if the contract asks for them | A promise between strangers needs something behind it |
| Automatic bank borrowing inside a payment | Borrow only up to a limit the player set | A delivery can put a player in debt today without asking |
| Automatic partial delivery | The contract says all, part, or part with the rest owed | Today the engine chooses |
| Cents, with loan balances, hours, kilograms and rates as decimals | Whole scrip, whole grams and whole minutes. Quote cheap goods per thousand, and carry the remainder of each division forward | One hundredth of a unit becomes nothing in whole money, and small roundings add up over many trades |
| "Outside" sources and sinks | Named accounts for the station, foreign buyers and suppliers | Every payment then has a payer and a receiver |
| Order by deal id | Order by when the contract was signed, or a priority the contract states | Otherwise players name contracts to jump the queue |
| Learning, skills, quality costs, office costs, royalties and the 90% price | Move them to makers, which sends the engine a finished plan | The engine should not know what a tank is |

**Suggested order of work.** Start with the transfer: whole scrip, all or nothing, one `ref`. Add reservations for money and goods. Then add contracts as states. Bring makers over last, as the first customer. Carry over the cases in this review as tests from the start.

I did not measure speed. The file handles one order at a time in memory, so its behaviour with thousands of players at once is unknown.

## Setup for the snippets

Save this and a snippet in one file outside the makers checkout, then run it with `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/home/ozymandias/orca/workspaces/methuselah/makers python3 file.py`.

```python
import json
from methuselah.makers import *
from methuselah.makers.books import PlantLine
from methuselah.makers.funding import LenderPool
from methuselah.makers.places import earth_place
from methuselah.makers.standin import _make_component_submission, _make_module_submission
from methuselah.makers.tenders import default_earth_buyers

def firm(fid, cash=20e6, plant=None, workers=None):
    return InitialFirmSpec(firm_id=fid, home_place="earth", bloc="bloc-1", cash=cash, debt=0.0,
                           initial_plant=plant or {}, initial_workers=workers or {}, initial_skills={})
def sim(specs, buyers={}, **kw):
    return MakersSimulation(MakersConfig(seed=201, round_years=1, enable_open_entry=False,
        enable_organic_splits=False, enable_world_events=False), specs, buyers=buyers, **kw)
STYLE = dict(year=2030, tier="conservative", fittings_std="std-iso", licence_mode="open")
def tank(f): return _make_module_submission(firm_id=f, category="tank", part_id=f + "-tank", **STYLE)
def comp(f, cat): return _make_component_submission(firm_id=f, category=cat, part_id=f"{f}-{cat}", **STYLE)
def pair(did, kind, a, b, terms, year=2030):
    d = dict(year=year, deal_id=did, deal_type=kind, terms=terms)
    return dict(d, action="propose", counterparty=b), dict(d, action="accept", counterparty=a)
def corp(action, target=None, amount=0.0, y=2030):
    return dict(year=y, action=action, target_firm=target, amount=amount)
```
