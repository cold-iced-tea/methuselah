"""Shared event-sourced atomic operations for money, holds, contracts, ships, knowledge, and death."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from methuselah.clock import add_duration_spec
from methuselah.events import EventLog
from methuselah.knowledge import has_identical_claim, parse_source_spec, person_knows
from methuselah.ledger import account_balance
from methuselah.queue import (
    PRIORITY_CONTRACT,
    cancel_due_event,
    cancel_pending_by_prefix,
    schedule_due_event,
)
from methuselah.world import effective_person_location, get_meta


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

    # Track hold deposits and clear them when emptied so cancellation can auto-refund accurately.
    if to_account.startswith("hold:"):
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
    if from_account.startswith("hold:"):
        if account_balance(conn, from_account) == 0:
            event_log.append(
                sim_time=sim_time,
                event_type="hold_deposits_cleared",
                actor_id="system",
                visibility="system",
                payload={"hold_account_id": from_account},
            )
        else:
            # Record partial withdrawal against the matching depositor if applicable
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


def refund_hold_account(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    hold_account_id: str,
    actor_id: str = "system",
    reason: str = "cancelled",
    location_id: str | None = None,
) -> int:
    """Refund any remaining funds sitting in hold:<contract_id> back to original depositors."""
    row = conn.execute("SELECT balance FROM accounts WHERE id = ?", (hold_account_id,)).fetchone()
    if row is None or int(row["balance"]) <= 0:
        return 0
    held = int(row["balance"])

    dep_rows = conn.execute(
        """
        SELECT depositor_account_id, SUM(amount) AS total
        FROM hold_deposits
        WHERE hold_account_id = ?
        GROUP BY depositor_account_id
        HAVING SUM(amount) > 0
        ORDER BY MIN(id) ASC
        """,
        (hold_account_id,),
    ).fetchall()

    if not dep_rows:
        return 0

    lines: list[dict[str, Any]] = [{"account_id": hold_account_id, "delta": -held}]
    remaining = held
    for idx, dr in enumerate(dep_rows):
        share = int(dr["total"])
        amt = min(share, remaining) if idx < len(dep_rows) - 1 else remaining
        if amt > 0:
            dest_acc = dr["depositor_account_id"]
            # If the depositor has died, route their refund to their living heir or public-auction
            p_row = conn.execute("SELECT status, heir_id FROM people WHERE id = ?", (dest_acc,)).fetchone()
            if p_row is not None and p_row["status"] == "dead":
                if p_row["heir_id"]:
                    h_row = conn.execute("SELECT id FROM people WHERE id = ? AND status = 'alive'", (p_row["heir_id"],)).fetchone()
                    dest_acc = h_row["id"] if h_row else "public-auction"
                else:
                    dest_acc = "public-auction"
                ensure_account(conn, event_log, sim_time=sim_time, account_id=dest_acc, owner_type="system", name=dest_acc)
            lines.append({"account_id": dest_acc, "delta": amt})
            remaining -= amt

    if remaining != 0:
        return 0

    event_log.append(
        sim_time=sim_time,
        event_type="ledger_posted",
        actor_id=actor_id,
        location_id=location_id,
        visibility="public",
        payload={
            "entry_type": "contract_refund",
            "description": f"Refund held funds from {hold_account_id} ({reason})",
            "lines": lines,
        },
    )
    event_log.append(
        sim_time=sim_time,
        event_type="hold_deposits_cleared",
        actor_id="system",
        visibility="system",
        payload={"hold_account_id": hold_account_id},
    )
    return held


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


def offer_contract_now(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    proposer_id: str,
    counterparty_id: str,
    title: str,
    contract_id: str | None = None,
    contract_type: str = "custom",
    amount: int = 0,
    interest_pct: float = 0.0,
    contributors: list[dict[str, Any]] | None = None,
    payee_account_id: str | None = None,
    subject_id: str | None = None,
    situation_id: str | None = None,
    contingent_on_ship_id: str | None = None,
    due_at: str | None = None,
    expires_at: str | None = None,
    condition_text: str = "",
    terms_text: str = "",
    location_id: str | None = None,
) -> dict[str, Any]:
    """Create an offered contract and move promised funds into a dedicated hold account."""
    increment = contract_id is None
    if contract_id is None:
        next_num = int(get_meta(conn, "next_contract_num", "1") or "1")
        contract_id = f"contract-{next_num:04d}"
    else:
        existing_c = conn.execute("SELECT status FROM contracts WHERE id = ?", (contract_id,)).fetchone()
        if existing_c is not None:
            raise RefusalError(f"Contract '{contract_id}' already exists (status: {existing_c['status']})")

    contrib_list = list(contributors) if contributors else []
    if not contrib_list and amount > 0:
        contrib_list = [{"account_id": proposer_id, "amount": int(amount)}]

    total_amount = sum(int(c["amount"]) for c in contrib_list) if contrib_list else int(amount)
    for c in contrib_list:
        c["amount"] = int(c["amount"])
        if c["amount"] <= 0:
            raise RefusalError("Contributor amount must be positive")
        c["repayment_amount"] = int(
            c.get("repayment_amount", round(c["amount"] * (1.0 + float(interest_pct) / 100.0)))
        )
        bal = account_balance(conn, c["account_id"])
        if bal < c["amount"]:
            player_meta = conn.execute("SELECT value FROM state_meta WHERE key = 'player_id'").fetchone()
            active_player = str(player_meta["value"]) if player_meta else ""
            if c["account_id"] == active_player:
                raise RefusalError(
                    f"Insufficient funds for contract hold: have {bal} scrip, need {c['amount']}"
                )
            raise RefusalError("Insufficient funds for contract hold")

    if payee_account_id:
        payee_row = conn.execute("SELECT id FROM accounts WHERE id = ?", (payee_account_id,)).fetchone()
        if payee_row is None:
            raise RefusalError(f"Unknown payee account: {payee_account_id}")

    hold_account_id = f"hold:{contract_id}" if total_amount > 0 else None
    if hold_account_id:
        ensure_account(
            conn,
            event_log,
            sim_time=sim_time,
            account_id=hold_account_id,
            owner_type="hold",
            owner_id=contract_id,
            name=f"Hold account for {contract_id}",
        )
        lines = [{"account_id": c["account_id"], "delta": -c["amount"]} for c in contrib_list]
        lines.append({"account_id": hold_account_id, "delta": total_amount})
        event_log.append(
            sim_time=sim_time,
            event_type="ledger_posted",
            actor_id=proposer_id,
            location_id=location_id,
            visibility="public",
            payload={
                "entry_type": "contract_hold",
                "description": f"Hold funds for {contract_id}: {title}",
                "lines": lines,
            },
        )
        for c in contrib_list:
            event_log.append(
                sim_time=sim_time,
                event_type="hold_deposit_recorded",
                actor_id="system",
                visibility="system",
                payload={
                    "hold_account_id": hold_account_id,
                    "depositor_account_id": c["account_id"],
                    "amount": c["amount"],
                },
            )

    event_log.append(
        sim_time=sim_time,
        event_type="contract_offered",
        actor_id=proposer_id,
        location_id=location_id,
        visibility="public",
        payload={
            "contract_id": contract_id,
            "contract_type": contract_type,
            "title": title,
            "proposer_id": proposer_id,
            "counterparty_id": counterparty_id,
            "parties": [proposer_id, counterparty_id],
            "payee_account_id": payee_account_id or counterparty_id,
            "hold_account_id": hold_account_id,
            "subject_id": subject_id,
            "situation_id": situation_id,
            "contingent_on_ship_id": contingent_on_ship_id,
            "amount": total_amount,
            "interest_pct": float(interest_pct),
            "contributors": contrib_list,
            "due_at": due_at,
            "expires_at": expires_at,
            "condition_text": condition_text,
            "terms_text": terms_text,
            "signed_by": [proposer_id],
            "increment_counter": increment,
        },
    )

    if expires_at:
        schedule_due_event(
            event_log,
            sim_time=sim_time,
            due_id=f"contract:{contract_id}:expire",
            due_time=expires_at,
            priority=PRIORITY_CONTRACT,
            kind="contract_expiry",
            payload={"contract_id": contract_id},
        )

    return dict(conn.execute("SELECT * FROM contracts WHERE id = ?", (contract_id,)).fetchone())


def sign_contract_now(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    contract_id: str,
    signer_id: str,
    location_id: str | None = None,
) -> dict[str, Any]:
    """Sign an offered contract, release held funds to the payee, and create repayment debts."""
    row = conn.execute("SELECT * FROM contracts WHERE id = ?", (contract_id,)).fetchone()
    if row is None:
        raise RefusalError(f"Unknown contract: {contract_id}")
    if row["status"] != "offered":
        raise RefusalError(f"Contract {contract_id} cannot be signed in state '{row['status']}'")

    # Reject unauthorized strangers or non-living signers trying to sign and release held funds!
    parties = set(json.loads(row["parties_json"] or "[]"))
    authorized = {row["counterparty_id"]} | (parties - {row["proposer_id"]})
    if signer_id != "system":
        if signer_id not in authorized:
            raise RefusalError(f"{signer_id} is not authorized to sign contract {contract_id}")
        s_row = conn.execute("SELECT status FROM people WHERE id = ?", (signer_id,)).fetchone()
        if s_row is not None and s_row["status"] != "alive":
            raise RefusalError(f"{signer_id} is not alive and cannot sign contract {contract_id}")

    hold_account_id = row["hold_account_id"]
    payee_account_id = row["payee_account_id"] or row["counterparty_id"]
    contributors = json.loads(row["contributors_json"])

    # Verify exact hold deposits are intact before signing!
    expected_hold = sum(int(c["amount"]) for c in contributors) if contributors else (int(row["amount"]) if hold_account_id else 0)
    if hold_account_id and expected_hold > 0:
        acc_row = conn.execute("SELECT balance FROM accounts WHERE id = ?", (hold_account_id,)).fetchone()
        held = int(acc_row["balance"]) if acc_row else 0
        if held != expected_hold:
            raise RefusalError(
                f"Hold account {hold_account_id} has {held} scrip, expected exact deposit of {expected_hold}"
            )

    event_log.append(
        sim_time=sim_time,
        event_type="contract_signed",
        actor_id=signer_id,
        location_id=location_id,
        visibility="public",
        payload={"contract_id": contract_id, "signer_id": signer_id},
    )

    cancel_due_event(
        event_log,
        sim_time=sim_time,
        due_id=f"contract:{contract_id}:expire",
        reason="contract_signed",
    )

    if hold_account_id and conn.execute("SELECT 1 FROM accounts WHERE id = ?", (hold_account_id,)).fetchone():
        held = account_balance(conn, hold_account_id)
        if held > 0:
            ensure_account(
                conn,
                event_log,
                sim_time=sim_time,
                account_id=payee_account_id,
                owner_type="entity",
                name=payee_account_id,
            )
            event_log.append(
                sim_time=sim_time,
                event_type="ledger_posted",
                actor_id=signer_id,
                location_id=location_id,
                visibility="public",
                payload={
                    "entry_type": "contract_release",
                    "description": f"Release held funds for {contract_id} to {payee_account_id}",
                    "lines": [
                        {"account_id": hold_account_id, "delta": -held},
                        {"account_id": payee_account_id, "delta": held},
                    ],
                },
            )
            event_log.append(
                sim_time=sim_time,
                event_type="hold_deposits_cleared",
                actor_id="system",
                visibility="system",
                payload={"hold_account_id": hold_account_id},
            )

    is_loan = float(row["interest_pct"]) > 0 or "loan" in row["contract_type"].lower()
    if is_loan and contributors:
        debtor_account = row["contingent_on_ship_id"] or row["counterparty_id"]
        ensure_account(
            conn,
            event_log,
            sim_time=sim_time,
            account_id=debtor_account,
            owner_type="ship" if row["contingent_on_ship_id"] else "entity",
            owner_id=debtor_account,
            name=debtor_account,
        )
        for idx, c in enumerate(contributors, start=1):
            repay = int(
                c.get("repayment_amount", round(int(c["amount"]) * (1.0 + float(row["interest_pct"]) / 100.0)))
            )
            debt_id = f"debt-{contract_id}-{idx}"
            event_log.append(
                sim_time=sim_time,
                event_type="debt_created",
                actor_id=signer_id,
                location_id=location_id,
                visibility="public",
                payload={
                    "debt_id": debt_id,
                    "debtor_account_id": debtor_account,
                    "creditor_account_id": c["account_id"],
                    "amount": repay,
                    "interest_pct": float(row["interest_pct"]),
                    "reason": f"Repayment for {contract_id}: {row['title']}",
                    "due_at": row["due_at"],
                    "situation_id": row["situation_id"],
                    "contract_id": contract_id,
                },
            )

    event_log.append(
        sim_time=sim_time,
        event_type="contract_activated",
        actor_id=signer_id,
        location_id=location_id,
        visibility="public",
        payload={"contract_id": contract_id},
    )

    return dict(conn.execute("SELECT * FROM contracts WHERE id = ?", (contract_id,)).fetchone())


def cancel_contract_now(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    contract_id: str,
    actor_id: str = "system",
    reason: str = "cancelled",
    location_id: str | None = None,
) -> dict[str, Any]:
    """Cancel an offered contract and refund 100% of held funds to depositors."""
    row = conn.execute("SELECT * FROM contracts WHERE id = ?", (contract_id,)).fetchone()
    if row is None:
        raise RefusalError(f"Unknown contract: {contract_id}")
    if row["status"] != "offered":
        raise RefusalError(f"Only offered contracts can be cancelled (state is '{row['status']}')")

    hold_account_id = row["hold_account_id"] or f"hold:{contract_id}"
    refund_hold_account(
        conn,
        event_log,
        sim_time=sim_time,
        hold_account_id=hold_account_id,
        actor_id=actor_id,
        reason=reason,
        location_id=location_id,
    )

    cancel_due_event(
        event_log,
        sim_time=sim_time,
        due_id=f"contract:{contract_id}:expire",
        reason=reason,
    )
    event_log.append(
        sim_time=sim_time,
        event_type="contract_ended",
        actor_id=actor_id,
        location_id=location_id,
        visibility="public",
        payload={"contract_id": contract_id, "status": "cancelled", "reason": reason},
    )
    return dict(conn.execute("SELECT * FROM contracts WHERE id = ?", (contract_id,)).fetchone())


def cancel_offered_ship_contracts(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    ship_id: str,
    reason: str = "ship_departed",
) -> list[str]:
    """Cancel and 100% refund all unsigned offered contracts linked to ship_id."""
    offered_all = conn.execute(
        "SELECT id, subject_id, contingent_on_ship_id, parties_json FROM contracts WHERE status = 'offered' ORDER BY created_event_seq ASC"
    ).fetchall()
    cancelled: list[str] = []
    for row in offered_all:
        parties = json.loads(row["parties_json"] or "[]")
        if row["subject_id"] == ship_id or row["contingent_on_ship_id"] == ship_id or ship_id in parties:
            cancel_contract_now(
                conn,
                event_log,
                sim_time=sim_time,
                contract_id=row["id"],
                actor_id="system",
                reason=reason,
            )
            cancelled.append(row["id"])
    return cancelled


def settle_ship_return_contracts(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    ship_id: str,
    condition: str = "nominal",
) -> None:
    """Settle cargo repayment contracts and ship debts when a ship returns."""
    ship_row = conn.execute("SELECT status FROM ships WHERE id = ?", (ship_id,)).fetchone()
    if ship_row is not None and ship_row["status"] == "lost":
        return
    ensure_account(
        conn,
        event_log,
        sim_time=sim_time,
        account_id=ship_id,
        owner_type="ship",
        owner_id=ship_id,
        name=ship_id,
    )

    active_contracts = conn.execute(
        """
        SELECT * FROM contracts
        WHERE status IN ('signed', 'active')
          AND (contingent_on_ship_id = ? OR subject_id = ?)
        ORDER BY created_event_seq ASC
        """,
        (ship_id, ship_id),
    ).fetchall()

    open_debts = conn.execute(
        """
        SELECT * FROM debts
        WHERE status = 'open' AND debtor_account_id = ?
        ORDER BY created_event_seq ASC
        """,
        (ship_id,),
    ).fetchall()

    active_berth_jobs = conn.execute(
        """
        SELECT * FROM jobs
        WHERE status = 'active' AND job_kind = 'berth' AND subject_id = ? AND holder_id IS NOT NULL
        ORDER BY created_event_seq ASC
        """,
        (ship_id,),
    ).fetchall()

    total_due = sum(int(d["remaining"]) for d in open_debts) + sum(int(j["pay"]) for j in active_berth_jobs)
    if condition == "nominal" and total_due > 0:
        cur_bal = account_balance(conn, ship_id)
        cargo_revenue = max(0, total_due - cur_bal)
        if cargo_revenue > 0:
            ensure_account(
                conn,
                event_log,
                sim_time=sim_time,
                account_id="external:cargo-settlement",
                owner_type="system",
                name="External Belt Cargo Settlement",
                allow_negative=True,
            )
            transfer_money(
                conn,
                event_log,
                sim_time=sim_time,
                from_account="external:cargo-settlement",
                to_account=ship_id,
                amount=cargo_revenue,
                description=f"Cargo proceeds for {ship_id}",
                entry_type="cargo_proceeds",
                actor_id="system",
            )

    for debt in open_debts:
        amt = int(debt["remaining"])
        if amt <= 0:
            continue
        if condition == "nominal" and account_balance(conn, ship_id) >= amt:
            transfer_money(
                conn,
                event_log,
                sim_time=sim_time,
                from_account=ship_id,
                to_account=debt["creditor_account_id"],
                amount=amt,
                description=f"Repayment from {ship_id} cargo: {debt['reason']}",
                entry_type="loan_repayment",
                actor_id="system",
                debt_id=debt["id"],
            )

    if condition == "nominal":
        for bj in active_berth_jobs:
            holder = conn.execute("SELECT id, status FROM people WHERE id = ?", (bj["holder_id"],)).fetchone()
            if holder is None or holder["status"] != "alive":
                continue
            wage = int(bj["pay"])
            if wage > 0:
                transfer_money(
                    conn,
                    event_log,
                    sim_time=sim_time,
                    from_account=ship_id,
                    to_account=holder["id"],
                    amount=wage,
                    description=f"Voyage berth wages for {bj['title']}",
                    entry_type="wages",
                    actor_id=ship_id,
                    allow_default=True,
                )
            event_log.append(
                sim_time=sim_time,
                event_type="job_worked",
                actor_id=holder["id"],
                visibility="public",
                payload={"job_id": bj["id"], "hours": int(bj["duration_hours"]), "pay": wage, "complete_job": True},
            )
            event_log.append(
                sim_time=sim_time,
                event_type="person_job_changed",
                actor_id=holder["id"],
                visibility="public",
                payload={"person_id": holder["id"], "title": None, "place_id": None, "pay": 0},
            )

    for contract in active_contracts:
        unpaid = conn.execute(
            "SELECT COUNT(*) AS n FROM debts WHERE contract_id = ? AND status = 'open'",
            (contract["id"],),
        ).fetchone()["n"]
        if unpaid == 0 and condition == "nominal":
            event_log.append(
                sim_time=sim_time,
                event_type="contract_ended",
                actor_id="system",
                visibility="public",
                payload={"contract_id": contract["id"], "status": "fulfilled", "reason": "ship_returned"},
            )


def breach_ship_loss_contracts(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    ship_id: str,
) -> None:
    """Record losses and breach active contracts contingent on a lost ship; refund unsigned offers."""
    offered_all = conn.execute(
        "SELECT id, subject_id, contingent_on_ship_id, parties_json FROM contracts WHERE status = 'offered' ORDER BY created_event_seq ASC"
    ).fetchall()
    for row in offered_all:
        parties = json.loads(row["parties_json"] or "[]")
        if row["subject_id"] == ship_id or row["contingent_on_ship_id"] == ship_id or ship_id in parties:
            cancel_contract_now(
                conn,
                event_log,
                sim_time=sim_time,
                contract_id=row["id"],
                actor_id="system",
                reason="ship_lost",
            )

    active_all = conn.execute(
        "SELECT id, amount, subject_id, contingent_on_ship_id, parties_json FROM contracts WHERE status IN ('signed', 'active') ORDER BY created_event_seq ASC"
    ).fetchall()
    active = [
        r
        for r in active_all
        if r["subject_id"] == ship_id
        or r["contingent_on_ship_id"] == ship_id
        or ship_id in json.loads(r["parties_json"] or "[]")
    ]
    for row in active:
        debts = conn.execute(
            "SELECT id FROM debts WHERE contract_id = ? AND status = 'open' ORDER BY created_event_seq ASC",
            (row["id"],),
        ).fetchall()
        for d in debts:
            event_log.append(
                sim_time=sim_time,
                event_type="debt_defaulted",
                actor_id="system",
                visibility="public",
                payload={"debt_id": d["id"], "reason": "ship_lost"},
            )
        event_log.append(
            sim_time=sim_time,
            event_type="contract_ended",
            actor_id="system",
            visibility="public",
            payload={
                "contract_id": row["id"],
                "status": "breached",
                "loss_recorded": int(row["amount"]),
                "reason": "ship_lost_recorded_loss",
            },
        )

    other_debts = conn.execute(
        "SELECT id FROM debts WHERE debtor_account_id = ? AND status = 'open' ORDER BY created_event_seq ASC",
        (ship_id,),
    ).fetchall()
    for d in other_debts:
        event_log.append(
            sim_time=sim_time,
            event_type="debt_defaulted",
            actor_id="system",
            visibility="public",
            payload={"debt_id": d["id"], "reason": "ship_lost"},
        )

    berth_jobs = conn.execute(
        "SELECT id FROM jobs WHERE status = 'active' AND job_kind = 'berth' AND subject_id = ? ORDER BY created_event_seq ASC",
        (ship_id,),
    ).fetchall()
    for bj in berth_jobs:
        event_log.append(
            sim_time=sim_time,
            event_type="job_ended",
            actor_id="system",
            visibility="public",
            payload={"job_id": bj["id"], "status": "ended", "reason": "ship_lost"},
        )


def process_person_death(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    person_id: str,
    cause: str = "died",
    official_cause: str | None = None,
) -> dict[str, Any]:
    """Handle death: fix time of death, end jobs and unsigned offers, settle debts, pass estate to heir or auction."""
    person = conn.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone()
    if person is None:
        raise RefusalError(f"Unknown person: {person_id}")
    if person["status"] == "dead":
        raise RefusalError(f"{person['name']} is already dead")

    was_player = bool(person["is_player"])
    heir_id = person["heir_id"]
    loc_id, _ = effective_person_location(conn, person, sim_time)
    death_date = sim_time[:10]
    stated_cause = (official_cause or "").strip() or None

    # 1. Fix time of death and post a public death notice (name, date, and cause ONLY if officially stated)
    died_payload: dict[str, Any] = {
        "person_id": person_id,
        "name": person["name"],
        "date": death_date,
        "cause": cause,
    }
    if stated_cause:
        died_payload["official_cause"] = stated_cause

    event_log.append(
        sim_time=sim_time,
        event_type="person_died",
        actor_id=person_id,
        location_id=loc_id,
        visibility="public",
        payload=died_payload,
    )

    notice_place = (
        "civic-registry"
        if conn.execute("SELECT 1 FROM places WHERE id = 'civic-registry'").fetchone()
        else loc_id
    )
    notice_summary = (
        f"{person['name']} died on {death_date} (cause: {stated_cause})."
        if stated_cause
        else f"{person['name']} died on {death_date}."
    )
    event_log.append(
        sim_time=sim_time,
        event_type="trace_added",
        actor_id="system",
        location_id=notice_place,
        visibility="public",
        payload={
            "trace_id": f"death-notice-{person_id}",
            "situation_id": None,
            "place_id": notice_place,
            "person_id": person_id,
            "channel": "death_notice",
            "visibility": "public",
            "title": f"Death notice: {person['name']}",
            "summary": notice_summary,
            "reveals_fact_id": None,
            "min_trust": 0,
        },
    )

    cancel_pending_by_prefix(
        conn, event_log, sim_time=sim_time, prefix=f"sched:{person_id}:", reason="person_died"
    )

    # 2. End active jobs held by the dead person
    held_jobs = conn.execute(
        "SELECT id FROM jobs WHERE holder_id = ? AND status = 'active' ORDER BY created_event_seq ASC",
        (person_id,),
    ).fetchall()
    for j in held_jobs:
        cancel_pending_by_prefix(
            conn, event_log, sim_time=sim_time, prefix=f"job:{j['id']}:shift:", reason="holder_died"
        )
        event_log.append(
            sim_time=sim_time,
            event_type="job_ended",
            actor_id="system",
            location_id=loc_id,
            visibility="public",
            payload={"job_id": j["id"], "status": "open", "reason": "holder_died"},
        )

    # 3. Cancel pending proposals and unsigned contract offers (refunding held funds)
    pending_props = conn.execute(
        "SELECT id FROM proposals WHERE proposer_id = ? AND status = 'pending' ORDER BY created_event_seq ASC",
        (person_id,),
    ).fetchall()
    for pr in pending_props:
        event_log.append(
            sim_time=sim_time,
            event_type="proposal_cancelled",
            actor_id="system",
            visibility="system",
            payload={"proposal_id": pr["id"], "reason": "proposer_died"},
        )

    # Cancel ALL offered contracts involving the deceased (proposer, counterparty, party, OR hold depositor)
    offered_rows = conn.execute(
        "SELECT id, proposer_id, counterparty_id, parties_json, hold_account_id FROM contracts WHERE status = 'offered' ORDER BY created_event_seq ASC"
    ).fetchall()
    for c in offered_rows:
        parties = json.loads(c["parties_json"] or "[]")
        hold_acc = c["hold_account_id"] or f"hold:{c['id']}"
        dep_sum_row = conn.execute(
            "SELECT COALESCE(SUM(amount), 0) AS s FROM hold_deposits WHERE hold_account_id = ? AND depositor_account_id = ?",
            (hold_acc, person_id),
        ).fetchone()
        is_depositor = dep_sum_row is not None and int(dep_sum_row["s"]) > 0
        if person_id in (c["proposer_id"], c["counterparty_id"]) or person_id in parties or is_depositor:
            cancel_contract_now(
                conn,
                event_log,
                sim_time=sim_time,
                contract_id=c["id"],
                actor_id="system",
                reason="party_died",
                location_id=loc_id,
            )

    # 4. Settle open debts from the estate
    open_debts = conn.execute(
        "SELECT * FROM debts WHERE debtor_account_id = ? AND status = 'open' ORDER BY created_event_seq ASC",
        (person_id,),
    ).fetchall()
    debts_paid = 0
    for d in open_debts:
        estate_bal = account_balance(conn, person_id)
        remaining = int(d["remaining"])
        if estate_bal <= 0:
            event_log.append(
                sim_time=sim_time,
                event_type="debt_defaulted",
                actor_id="system",
                visibility="public",
                payload={"debt_id": d["id"], "reason": "estate_exhausted"},
            )
            continue
        pay_amt = min(estate_bal, remaining)
        transfer_money(
            conn,
            event_log,
            sim_time=sim_time,
            from_account=person_id,
            to_account=d["creditor_account_id"],
            amount=pay_amt,
            description=f"Estate debt settlement for {person['name']}: {d['reason']}",
            entry_type="estate_settlement",
            actor_id="system",
            debt_id=d["id"],
        )
        debts_paid += pay_amt
        if pay_amt < remaining:
            event_log.append(
                sim_time=sim_time,
                event_type="debt_defaulted",
                actor_id="system",
                visibility="public",
                payload={"debt_id": d["id"], "reason": "estate_shortfall"},
            )

    # 5. Transfer remaining estate to named living heir, or to public auction
    remainder = account_balance(conn, person_id)
    heir_row = None
    if heir_id:
        heir_row = conn.execute(
            "SELECT * FROM people WHERE id = ? AND status = 'alive'",
            (heir_id,),
        ).fetchone()

    estate_destination = "public-auction"
    new_player_id: str | None = None
    heir_registered = bool(person["heir_registered"])

    if heir_row is not None:
        estate_destination = heir_row["id"]
        if remainder > 0:
            if heir_registered:
                transfer_money(
                    conn,
                    event_log,
                    sim_time=sim_time,
                    from_account=person_id,
                    to_account=heir_row["id"],
                    amount=remainder,
                    description=f"Estate inheritance from {person['name']}",
                    entry_type="inheritance",
                    actor_id="system",
                )
            else:
                # Declared intent outside civic registry/port office: 10-day delay via estate hold account.
                estate_hold = f"hold:estate-{person_id}"
                ensure_account(
                    conn,
                    event_log,
                    sim_time=sim_time,
                    account_id=estate_hold,
                    owner_type="hold",
                    owner_id=person_id,
                    name=f"Delayed estate hold for {person['name']}",
                )
                transfer_money(
                    conn,
                    event_log,
                    sim_time=sim_time,
                    from_account=person_id,
                    to_account=estate_hold,
                    amount=remainder,
                    description=f"Estate of {person['name']} held 10 days pending probate for declared heir {heir_row['name']}",
                    entry_type="estate_hold",
                    actor_id="system",
                )
                schedule_due_event(
                    event_log,
                    sim_time=sim_time,
                    due_id=f"estate:{person_id}:release",
                    due_time=add_duration_spec(sim_time, "10d"),
                    priority=PRIORITY_CONTRACT,
                    kind="estate_release",
                    payload={
                        "hold_account_id": estate_hold,
                        "heir_id": heir_row["id"],
                        "deceased_name": person["name"],
                        "amount": remainder,
                    },
                )
        if was_player:
            new_player_id = heir_row["id"]
            cancel_pending_by_prefix(
                conn, event_log, sim_time=sim_time, prefix=f"sched:{new_player_id}:", reason="became_player"
            )
            event_log.append(
                sim_time=sim_time,
                event_type="player_switched",
                actor_id="system",
                location_id=heir_row["location_id"],
                visibility="public",
                payload={
                    "previous_player_id": person_id,
                    "new_player_id": new_player_id,
                    "via": "heir",
                },
            )
    else:
        ensure_account(
            conn,
            event_log,
            sim_time=sim_time,
            account_id="public-auction",
            owner_type="system",
            name="Ceres Public Estate Auction",
            allow_negative=False,
        )
        if remainder > 0:
            transfer_money(
                conn,
                event_log,
                sim_time=sim_time,
                from_account=person_id,
                to_account="public-auction",
                amount=remainder,
                description=f"Unclaimed estate of {person['name']} sent to public auction",
                entry_type="estate_auction",
                actor_id="system",
            )
        if was_player:
            arrival_num = int(get_meta(conn, "next_arrival_num", "1") or "1")
            new_player_id = f"new-arrival-{arrival_num}"
            start_place = get_meta(conn, "start_place") or loc_id
            if start_place.startswith("ship:"):
                place_row = conn.execute("SELECT id FROM places ORDER BY id ASC LIMIT 1").fetchone()
                start_place = place_row["id"] if place_row else start_place
            event_log.append(
                sim_time=sim_time,
                event_type="person_added",
                actor_id="system",
                location_id=start_place,
                visibility="public",
                payload={
                    "id": new_player_id,
                    "name": f"New Arrival {arrival_num}",
                    "age": 24,
                    "home_place_id": start_place,
                    "location_id": start_place,
                    "activity": "arriving",
                    "is_player": True,
                    "bunk_place_id": start_place,
                    "bunk_paid_until": add_duration_spec(sim_time, "6d"),
                    "traits": ["new-arrival"],
                },
            )
            ensure_account(
                conn,
                event_log,
                sim_time=sim_time,
                account_id=new_player_id,
                owner_type="person",
                owner_id=new_player_id,
                name=f"New Arrival {arrival_num}",
            )
            ensure_account(
                conn,
                event_log,
                sim_time=sim_time,
                account_id="system:opening-equity",
                owner_type="system",
                name="Opening Equity",
                allow_negative=True,
            )
            transfer_money(
                conn,
                event_log,
                sim_time=sim_time,
                from_account="system:opening-equity",
                to_account=new_player_id,
                amount=212,
                description="Opening scrip for new arrival",
                entry_type="opening",
                actor_id="system",
            )
            event_log.append(
                sim_time=sim_time,
                event_type="player_switched",
                actor_id="system",
                location_id=start_place,
                visibility="public",
                payload={
                    "previous_player_id": person_id,
                    "new_player_id": new_player_id,
                    "via": "public_auction_new_arrival",
                    "increment_arrival_num": True,
                },
            )

    return {
        "deceased_id": person_id,
        "died_at": sim_time,
        "cause": cause,
        "debts_paid": debts_paid,
        "estate_remainder": remainder,
        "estate_destination": estate_destination,
        "new_player_id": new_player_id,
    }
