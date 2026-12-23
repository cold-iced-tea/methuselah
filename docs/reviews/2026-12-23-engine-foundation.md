# Engine foundation review, GPT-6.3 Astra, 2026-12-23
Reviewed engine commit 9dc9647. Every item was reproduced in memory at the Python level. Paths are relative to `methuselah/`.

1. CRITICAL. Replay loses fact links (situations.py:494-498, 43-64). Record the 24 facts, instantiate the three templates, reset and replay: 15 links become NULL. Fix: do the update in the `situation_instantiated` projector from logged fact ids.
2. CRITICAL. A failed rebuild commits half a state (db.py:421-429), because `executescript` commits. Fix: one explicit transaction, delete rows in reverse dependency order, reset derived sequences, replay inside it.
3. CRITICAL. Both day-14 endings of the claim sale crash (situations.py:985-1015, world.py:720-754): missing amount and terms reach `int(None)` and a NOT NULL column. The protected-source repair ending fails the same way on contract-silence-clause. Fix: omit absent optional keys, default only on insert, keep existing values on update.
4. HIGH. A caught projector error can destroy money (events.py:84-115, ledger.py:50-86). Fix: roll back the whole command before turning a failure into a refusal; savepoint around append plus projection.
5. HIGH. One long wait and split waits order tied effects differently (situations.py:1350-1356, queue.py:183-186; also situations.py:1322, operations.py:147). Fix: ids from originating rule, occurrence and a fixed-width ordinal, never from log length.
6. HIGH. Player lookups expose Dov and later truth changes (knowledge.py:242-262, 323-344). Fix: return only the viewer's own belief and disclosed source; exclude global about, details and truth.
7. HIGH. Leads leak between characters (world.py:125-131, 329-336, situations.py:1823-1835). Fix: key leads by observer.
8. HIGH. Claims can come from people who do not exist (content_loader.py:111-126, operations.py:306-311, knowledge.py:375-398). Fix: validate speaker and their own claim before each told_by grant.
9. MEDIUM. Second sources are dropped, and false facts are believed true by default (operations.py:312-333, knowledge.py:291-309).
10. HIGH. Empty escrow can pay out (operations.py:70-74, 124-129): 777 paid from nothing, ledger check clean. Fix: escrow never negative; overdraft only for named outside parties.
11. HIGH. Held money can be redirected by reusing an offer id, or released by a stranger's signature (operations.py:382-422, 502-530, world.py:677).
12. HIGH. An unsigned loan survives death and ship loss, and the refund can go to the wrong person (operations.py:760-768, 885-893, world.py:720-747, situations.py:1359-1365, 1553-1567). Fix: link all parties, depositors and ship; refund by recorded depositor; fix the intended person when an effect is scheduled.
13. HIGH. Losing a ship with the player aboard does not kill them (world.py:492-501, 561-575, situations.py:1264-1267, 1307-1319).
14. HIGH. A recast story keeps the original names and mismatched places (situations.py:272-286, 294-306, 334-350). Fix: bind ship-dependent roles together, render facts from bindings, reject unmet requirements instead of falling back.
15. MEDIUM. The opening date is ignored (content_loader.py:153-165).
