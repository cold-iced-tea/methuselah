"""Shared event-sourced atomic operations for accounts, transfers, and knowledge claims.

Contract, hold, berth, voyage, and estate operations live in `methuselah.obligations`
and are re-exported here for compatibility.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from methuselah.events import EventLog
from methuselah.knowledge import has_identical_claim, parse_source_spec, person_knows
from methuselah.ledger import account_balance
from methuselah.world import get_meta


class RefusalError(Exception):
    """Raised when the simulation world refuses an impossible or invalid action (exit code 2)."""


def ensure_account(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    account_id: str,
    owner_type: str = "entity",
    owner_id: str | None = None,
    name: str | None = None,
    allow_negative: bool = False,
) -> None:
    row = conn.execute("SELECT id FROM accounts WHERE id = ?", (account_id,)).fetchone()
    if row is not None:
        return
    event_log.append(
        sim_time=sim_time,
        event_type="account_created",
        actor_id="system",
        visibility="system",
        payload={
            "account_id": account_id,
            "owner_type": owner_type,
            "owner_id": owner_id or account_id,
            "name": name or account_id,
            "allow_negative": allow_negative,
        },
    )


def _auto_ensure_system_or_hold_account(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    account_id: str,
) -> None:
    """Create standard VOCABULARY.md accounts on demand.

    Escrow and hold accounts NEVER allow negative balances; overdraft is permitted
    only for named outside system parties (external:*, civic:*, system:*).
    """
    if conn.execute("SELECT 1 FROM accounts WHERE id = ?", (account_id,)).fetchone() is not None:
        return
    if account_id.startswith("hold:"):
        ensure_account(
            conn, event_log, sim_time=sim_time, account_id=account_id,
            owner_type="hold", owner_id=account_id[5:], name=f"Hold {account_id[5:]}", allow_negative=False,
        )
    elif account_id.startswith("escrow:"):
        ensure_account(
            conn, event_log, sim_time=sim_time, account_id=account_id,
            owner_type="escrow", owner_id=account_id[7:], name=f"Escrow {account_id[7:]}", allow_negative=False,
        )
    elif account_id.startswith("civic:") or account_id.startswith("external:") or account_id.startswith("system:"):
        ensure_account(
            conn, event_log, sim_time=sim_time, account_id=account_id,
            owner_type="system", owner_id=account_id, name=account_id, allow_negative=True,
        )


def transfer_money(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    from_account: str,
    to_account: str,
    amount: int,
    description: str,
    entry_type: str = "transfer",
    actor_id: str | None = None,
    location_id: str | None = None,
    visibility: str = "public",
    allow_default: bool = False,
    debt_id: str | None = None,
) -> bool:
    """Execute a balanced double-entry transfer.

    If allow_default is True and from_account lacks sufficient cash, covers the shortfall
    through a dedicated credit-line account `credit:<from_account>` plus an open debt record
    so recipient is paid while cash accounts stay non-negative and the ledger remains 0-sum.
    """
    if amount <= 0:
        raise RefusalError("Payment amount must be positive")
    if from_account == to_account:
        raise RefusalError("Cannot transfer money to the same account")

    _auto_ensure_system_or_hold_account(conn, event_log, sim_time=sim_time, account_id=from_account)
    _auto_ensure_system_or_hold_account(conn, event_log, sim_time=sim_time, account_id=to_account)

    from_row = conn.execute(
        "SELECT id, balance, allow_negative FROM accounts WHERE id = ?",
        (from_account,),
    ).fetchone()
    if from_row is None:
        raise RefusalError(f"Unknown payer account: {from_account}")
    to_row = conn.execute("SELECT id FROM accounts WHERE id = ?", (to_account,)).fetchone()
    if to_row is None:
        raise RefusalError(f"Unknown recipient account: {to_account}")

    from_bal = int(from_row["balance"])
    lines: list[dict[str, Any]]
    if from_bal < amount and not from_row["allow_negative"]:
        # Escrow and hold accounts can NEVER overdraw or use credit lines — they hold deposited funds only.
        if not allow_default or from_account.startswith(("hold:", "escrow:")):
            player_meta = conn.execute("SELECT value FROM state_meta WHERE key = 'player_id'").fetchone()
            active_player = str(player_meta["value"]) if player_meta else ""
            if from_account == active_player:
                raise RefusalError(f"Insufficient funds: have {from_bal} scrip, need {amount}")
            raise RefusalError("Insufficient funds")
        dead_payer = conn.execute(
            "SELECT status FROM people WHERE id = ? AND status != 'alive'",
            (from_account,),
        ).fetchone()
        if dead_payer is not None:
            raise RefusalError("Cannot extend credit to a deceased account")
        shortfall = amount - max(0, from_bal)
        credit_acc = f"credit:{from_account}"
        ensure_account(
            conn,
            event_log,
            sim_time=sim_time,
            account_id=credit_acc,
            owner_type="credit_line",
            owner_id=from_account,
            name=f"Credit line for {from_account}",
            allow_negative=True,
        )
        lines = []
        if from_bal > 0:
            lines.append({"account_id": from_account, "delta": -from_bal})
        lines.append({"account_id": credit_acc, "delta": -shortfall})
        lines.append({"account_id": to_account, "delta": amount})

        next_debt = int(get_meta(conn, "next_debt_num", "1") or "1")
        did = debt_id or f"debt-credit-{next_debt:06d}"
        event_log.append(
            sim_time=sim_time,
            event_type="ledger_posted",
            actor_id=actor_id or from_account,
            location_id=location_id,
            visibility=visibility,
            payload={
                "entry_type": entry_type,
                "description": description,
                "lines": lines,
            },
        )
        event_log.append(
            sim_time=sim_time,
            event_type="debt_created",
            actor_id=actor_id or from_account,
            location_id=location_id,
            visibility=visibility,
            payload={
                "debt_id": did,
                "debtor_account_id": from_account,
                "creditor_account_id": credit_acc,
                "amount": shortfall,
                "reason": f"Credit shortfall: {description}",
                "increment_counter": debt_id is None,
            },
        )
    else:
        event_log.append(
            sim_time=sim_time,
            event_type="ledger_posted",
            actor_id=actor_id or from_account,
            location_id=location_id,
            visibility=visibility,
            payload={
                "entry_type": entry_type,
                "description": description,
                "lines": [
                    {"account_id": from_account, "delta": -amount},
                    {"account_id": to_account, "delta": amount},
                ],
            },
        )
        if debt_id:
            event_log.append(
                sim_time=sim_time,
                event_type="debt_reduced",
                actor_id=actor_id or from_account,
                location_id=location_id,
                visibility=visibility,
                payload={"debt_id": debt_id, "amount": amount},
            )

    # Track contract hold deposits and clear them when emptied so cancellation can auto-refund accurately.
    if to_account.startswith("hold:") and not to_account.startswith("hold:estate-"):
        event_log.append(
            sim_time=sim_time,
            event_type="hold_deposit_recorded",
            actor_id="system",
            visibility="system",
            payload={
                "hold_account_id": to_account,
                "depositor_account_id": from_account,
                "amount": amount,
            },
        )
    if from_account.startswith("hold:") and not from_account.startswith("hold:estate-"):
        if account_balance(conn, from_account) == 0:
            event_log.append(
                sim_time=sim_time,
                event_type="hold_deposits_cleared",
                actor_id="system",
                visibility="system",
                payload={"hold_account_id": from_account},
            )
        else:
            event_log.append(
                sim_time=sim_time,
                event_type="hold_deposit_recorded",
                actor_id="system",
                visibility="system",
                payload={
                    "hold_account_id": from_account,
                    "depositor_account_id": to_account,
                    "amount": -amount,
                },
            )
    return True


def grant_claim(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    person_id: str,
    fact_id: str,
    source_type: str,
    source_person_id: str | None = None,
    belief: Any = None,
    confidence: str = "certain",
    keep_source_private: bool = False,
    willing_when: Any = None,
    visibility: str = "private",
    location_id: str | None = None,
    learned_at: str | None = None,
) -> dict[str, Any] | None:
    """Append an immutable knowledge claim unless the exact same claim already exists."""
    fact_row = conn.execute("SELECT summary, is_true FROM facts WHERE id = ?", (fact_id,)).fetchone()
    if fact_row is None:
        raise RefusalError(f"Unknown fact: {fact_id}")

    parsed_type, source_detail, inferred_person = parse_source_spec(source_type, source_person_id)

    if parsed_type == "told_by":
        if not inferred_person:
            raise RefusalError("told_by claim requires a valid speaker")
        if inferred_person == person_id:
            raise RefusalError("A person cannot learn a fact via told_by themselves")
        has_people = conn.execute("SELECT 1 FROM people LIMIT 1").fetchone() is not None
        if has_people:
            sp = conn.execute("SELECT id FROM people WHERE id = ?", (inferred_person,)).fetchone()
            if sp is None:
                raise RefusalError(f"Unknown speaker for told_by claim: {inferred_person}")
            if not person_knows(conn, inferred_person, fact_id):
                raise RefusalError(f"Speaker {inferred_person} does not know fact {fact_id}")

    if belief is None and parsed_type == "told_by" and inferred_person:
        sp_claim = conn.execute(
            """
            SELECT belief, belief_bool FROM knowledge_claims
            WHERE person_id = ? AND fact_id = ?
            ORDER BY id DESC LIMIT 1
            """,
            (inferred_person, fact_id),
        ).fetchone()
        if sp_claim is not None:
            belief = bool(sp_claim["belief_bool"]) if sp_claim["belief_bool"] is not None else sp_claim["belief"]

    if isinstance(belief, bool):
        actual_belief = fact_row["summary"] if belief else f"Believes false: {fact_row['summary']}"
        belief_bool: bool | None = belief
        is_accurate = belief == bool(fact_row["is_true"])
    elif belief is None:
        default_truth = bool(fact_row["is_true"])
        actual_belief = fact_row["summary"] if default_truth else f"Believes false: {fact_row['summary']}"
        belief_bool = default_truth
        is_accurate = True
    else:
        actual_belief = str(belief)
        belief_bool = None
        is_accurate = bool(fact_row["is_true"]) and (actual_belief == fact_row["summary"])

    if has_identical_claim(
        conn,
        person_id=person_id,
        fact_id=fact_id,
        belief=actual_belief,
        source_type=parsed_type,
        source_detail=source_detail,
        source_person_id=inferred_person,
        keep_source_private=keep_source_private,
    ):
        return None

    return event_log.append(
        sim_time=sim_time,
        event_type="knowledge_claimed",
        actor_id=person_id,
        location_id=location_id,
        visibility=visibility,
        payload={
            "person_id": person_id,
            "fact_id": fact_id,
            "belief": actual_belief,
            "belief_bool": belief_bool,
            "confidence": confidence,
            "is_accurate": is_accurate,
            "source_type": parsed_type,
            "source_detail": source_detail,
            "source_person_id": inferred_person,
            "keep_source_private": keep_source_private,
            "willing_when": willing_when,
            "learned_at": learned_at or sim_time,
        },
    )


_OBLIGATION_EXPORTS = frozenset({
    "breach_ship_loss_contracts",
    "cancel_contract_now",
    "cancel_offered_ship_contracts",
    "offer_contract_now",
    "refund_hold_account",
    "settle_ship_return_contracts",
    "sign_contract_now",
})

_TRANSITION_EXPORTS = frozenset({
    "person_dies",
    "process_person_death",
})


def __getattr__(name: str) -> Any:
    if name in _TRANSITION_EXPORTS:
        from methuselah import transitions
        return getattr(transitions, name)
    if name in _OBLIGATION_EXPORTS:
        from methuselah import obligations
        return getattr(obligations, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
