"""Unified obligations, contracts, holds, berths, estates, and voyage settlement (Part B & Part G).

Every monetary obligation (contracts, wages, tabs, loans, berth pay) has a payer, payee,
amount, due condition, and one stable id. Contract `fulfilled` status is derived solely
from posted ledger payments, never set directly by content. Voyage income arrives only
when a ship has actually departed and returned through the single voyage path shared by
independent haulers, scheduled carriers, and ship loss.
"""

from __future__ import annotations

import json
import math
import re
import sqlite3
from typing import Any

from methuselah.clock import (
    add_duration,
    add_duration_spec,
    deterministic_float,
    parse_duration_seconds,
    seconds_between,
)
from methuselah.events import EventLog, canonical_json
from methuselah.gateways import SHIP_ARRIVAL_EVENT_KINDS, change_trust, pay_or_charge, post_balanced_ledger
from methuselah.ledger import account_balance
from methuselah.lodging import default_opening_lodging, schedule_initial_bunk_tick
from methuselah.operations import RefusalError, ensure_account
from methuselah.refs import person_ref_token
from methuselah.queue import (
    PRIORITY_CONTRACT,
    PRIORITY_OBLIGATION,
    PRIORITY_PRESSURE,
    PRIORITY_SHIP,
    cancel_due_event,
    cancel_pending_by_prefix,
    schedule_due_event,
)
from methuselah.world import effective_person_location, get_meta

RESERVED_ACCOUNT_PREFIXES = ("hold:", "escrow:", "credit:", "system:", "civic:", "external:")
RESERVED_ACCOUNT_IDS = frozenset({"public-auction", "world-treasury", "treasury"})


# ---------- Event Projectors ----------


def register_obligation_handlers(event_log: EventLog) -> None:
    """Register event projectors for the derived `obligations` table."""
    event_log.register("obligation_created", _apply_obligation_created)
    event_log.register("obligation_relinked", _apply_obligation_relinked)
    event_log.register("obligation_paid", _apply_obligation_paid)
    event_log.register("obligation_settled_by_merger", _apply_obligation_settled_by_merger)
    event_log.register("obligation_status_changed", _apply_obligation_status_changed)
    event_log.register("obligation_estate_reassigned", _apply_obligation_estate_reassigned)
    event_log.register("contract_contributors_recorded", _apply_contract_contributors_recorded)


def _apply_contract_contributors_recorded(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        "UPDATE contracts SET contributors_json = ? WHERE id = ?",
        (canonical_json(p["contributors"]), p["contract_id"]),
    )


def _apply_obligation_created(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        """
        INSERT OR IGNORE INTO obligations (
            id, kind, contract_id, job_id, payer_id, payee_id, estate_owner_id,
            amount, paid_amount, due_kind, due_ship_id, due_at, status,
            reason, situation_id, debt_id, created_at, settled_at, created_event_seq
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, 'open', ?, ?, ?, ?, NULL, ?)
        """,
        (
            p["obligation_id"],
            p["kind"],
            p.get("contract_id"),
            p.get("job_id"),
            p["payer_id"],
            p["payee_id"],
            p.get("estate_owner_id"),
            int(p["amount"]),
            p.get("due_kind", "manual"),
            p.get("due_ship_id"),
            p.get("due_at"),
            p.get("reason", ""),
            p.get("situation_id"),
            p.get("debt_id"),
            event["sim_time"],
            event["seq"],
        ),
    )


def _apply_obligation_relinked(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        "UPDATE obligations SET contract_id = COALESCE(?, contract_id), job_id = COALESCE(?, job_id) WHERE id = ?",
        (p.get("contract_id"), p.get("job_id"), p["obligation_id"]),
    )


def _apply_obligation_paid(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    oid = p["obligation_id"]
    row = conn.execute("SELECT amount, paid_amount, status FROM obligations WHERE id = ?", (oid,)).fetchone()
    if row is None:
        return
    new_paid = int(row["paid_amount"]) + int(p["amount"])
    new_status = "paid" if new_paid >= int(row["amount"]) else row["status"]
    settled_at = event["sim_time"] if new_status == "paid" else None
    conn.execute(
        "UPDATE obligations SET paid_amount = ?, status = ?, settled_at = COALESCE(?, settled_at) WHERE id = ?",
        (new_paid, new_status, settled_at, oid),
    )


def _apply_obligation_settled_by_merger(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    oid = p["obligation_id"]
    row = conn.execute("SELECT amount, status FROM obligations WHERE id = ?", (oid,)).fetchone()
    if row is None or row["status"] != "open":
        return
    conn.execute(
        "UPDATE obligations SET paid_amount = ?, status = 'paid', settled_at = ? WHERE id = ?",
        (int(row["amount"]), event["sim_time"], oid),
    )


def _apply_obligation_status_changed(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    new_status = str(p["status"])
    if new_status == "paid":
        raise ValueError("obligation status 'paid' can only be set via obligation_paid with a posted payment")
    conn.execute(
        "UPDATE obligations SET status = ?, settled_at = ? WHERE id = ? AND status = 'open'",
        (new_status, event["sim_time"], p["obligation_id"]),
    )


def _apply_obligation_estate_reassigned(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        "UPDATE obligations SET estate_owner_id = ? WHERE id = ?",
        (p["estate_owner_id"], p["obligation_id"]),
    )


# ---------- Reserved Account & Hold Integrity Guards ----------


def is_reserved_account(account_id: str | None) -> bool:
    """Return True if account_id is an internal/reserved ledger account that may never be named as a payee."""
    if not account_id:
        return False
    acc = str(account_id).strip()
    if acc in RESERVED_ACCOUNT_IDS:
        return True
    return acc.startswith(RESERVED_ACCOUNT_PREFIXES)


def assert_valid_payee(conn: sqlite3.Connection, payee_account_id: str) -> None:
    """Refuse reserved/system/hold/escrow/credit accounts or unknown accounts as contract payees."""
    if is_reserved_account(payee_account_id):
        raise RefusalError(f"Reserved account '{payee_account_id}' cannot be named as a payee")
    row = conn.execute(
        "SELECT id, owner_type FROM accounts WHERE id = ?",
        (payee_account_id,),
    ).fetchone()
    if row is None:
        raise RefusalError(f"Unknown payee account: {payee_account_id}")
    if row["owner_type"] in ("hold", "escrow", "credit_line", "system"):
        raise RefusalError(f"Reserved account '{payee_account_id}' cannot be named as a payee")


def verify_hold_integrity(
    conn: sqlite3.Connection,
    hold_account_id: str,
    expected_amount: int,
) -> int:
    """Verify hold account balance and recorded deposits match expected_amount exactly."""
    acc_row = conn.execute("SELECT balance FROM accounts WHERE id = ?", (hold_account_id,)).fetchone()
    held = int(acc_row["balance"]) if acc_row else 0
    dep_row = conn.execute(
        "SELECT COALESCE(SUM(amount), 0) AS s FROM hold_deposits WHERE hold_account_id = ?",
        (hold_account_id,),
    ).fetchone()
    recorded = int(dep_row["s"]) if dep_row else 0
    if expected_amount > 0:
        if held != expected_amount:
            raise RefusalError(
                f"Hold account {hold_account_id} has {held} scrip, expected exact deposit of {expected_amount}"
            )
        if recorded != held:
            raise RefusalError(
                f"Hold account {hold_account_id} deposit total ({recorded}) does not match held balance ({held})"
            )
    elif held != 0 or recorded != 0:
        raise RefusalError(
            f"Hold account {hold_account_id} has unexpected held balance ({held}) or deposits ({recorded})"
        )
    return held


# ---------- Estate Routing (Debts & Receivables) ----------


def _is_probate_pending(conn: sqlite3.Connection, person_row: sqlite3.Row, sim_time: str) -> bool:
    """Return True if a deceased person is still within their 10-day unregistered heir probate window."""
    pid = person_row["id"]
    pending = conn.execute(
        "SELECT 1 FROM due_events WHERE id = ? AND status = 'pending'",
        (f"estate:{pid}:release",),
    ).fetchone()
    if pending is not None:
        return True
    if not person_row["heir_registered"] and person_row["heir_id"] and person_row["died_at"]:
        release_time = add_duration_spec(person_row["died_at"], "10d")
        if sim_time < release_time:
            heir = conn.execute(
                "SELECT id FROM people WHERE id = ? AND status = 'alive'",
                (person_row["heir_id"],),
            ).fetchone()
            if heir is not None:
                return True
    return False


def resolve_living_heir(conn: sqlite3.Connection, person_id: str) -> str:
    """Walk the heir chain (cycle-safe) to the first living heir, or 'public-auction'."""
    cur = person_id
    visited: set[str] = set()
    while cur and cur not in visited:
        visited.add(cur)
        row = conn.execute(
            "SELECT id, status, heir_id FROM people WHERE id = ?",
            (cur,),
        ).fetchone()
        if row is None:
            return "public-auction"
        if row["status"] == "alive":
            return str(row["id"])
        cur = row["heir_id"]
    return "public-auction"


def resolve_receivable_destination(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    original_payee_id: str,
) -> tuple[str, str | None]:
    """Return (destination_account_id, estate_note) routing dead payees through their estate.

    - Living person or non-person account -> (original_payee_id, None)
    - Deceased person in active 10-day probate -> (hold:estate-<id>, note)
    - Deceased person past probate (or registered heir) -> (living heir or public-auction, note)
    """
    p_row = conn.execute("SELECT * FROM people WHERE id = ?", (original_payee_id,)).fetchone()
    if p_row is None or p_row["status"] == "alive":
        return original_payee_id, None

    if _is_probate_pending(conn, p_row, sim_time):
        estate_hold = f"hold:estate-{original_payee_id}"
        ensure_account(
            conn,
            event_log,
            sim_time=sim_time,
            account_id=estate_hold,
            owner_type="hold",
            owner_id=original_payee_id,
            name=f"Delayed estate hold for {person_ref_token(original_payee_id)}",
        )
        # Ensure release event exists if death happened with 0 immediate cash
        existing_ev = conn.execute(
            "SELECT 1 FROM due_events WHERE id = ? AND status = 'pending'",
            (f"estate:{original_payee_id}:release",),
        ).fetchone()
        if existing_ev is None and p_row["died_at"]:
            schedule_due_event(
                event_log,
                sim_time=sim_time,
                due_id=f"estate:{original_payee_id}:release",
                due_time=add_duration_spec(p_row["died_at"], "10d"),
                priority=PRIORITY_CONTRACT,
                kind="estate_release",
                payload={
                    "hold_account_id": estate_hold,
                    "heir_id": p_row["heir_id"],
                    "deceased_id": original_payee_id,
                    "deceased_name": p_row["name"],
                },
            )
        return estate_hold, f"Estate receivable for {person_ref_token(original_payee_id)} (held pending probate)"

    dest = resolve_living_heir(conn, original_payee_id)
    if dest == "public-auction":
        ensure_account(
            conn,
            event_log,
            sim_time=sim_time,
            account_id="public-auction",
            owner_type="system",
            name="Ceres Public Estate Auction",
            allow_negative=False,
        )
        return dest, f"Estate receivable for {person_ref_token(original_payee_id)} (unclaimed, sent to public auction)"

    return dest, f"Estate receivable from {person_ref_token(original_payee_id)}"


def _estate_unpaid_payables_total(
    conn: sqlite3.Connection,
    person_id: str,
    *,
    exclude_beneficiary_id: str | None = None,
    include_defaulted_deficiency: bool = False,
) -> int:
    """Return total unpaid open obligations + unlinked open debts owed by a deceased/missing person.

    When `exclude_beneficiary_id` is given, excludes payables whose effective beneficiary IS
    `exclude_beneficiary_id` (mutual offset / merger between an heir and the deceased estate).
    When `include_defaulted_deficiency=True`, also counts unpaid balances on defaulted estate claims
    so unexpected late funds pay unpaid creditors before any heir receives a windfall.
    """
    total = 0
    obl_where = (
        "payer_id = ? AND (status = 'open' OR (status = 'defaulted' AND paid_amount < amount))"
        if include_defaulted_deficiency
        else "payer_id = ? AND status = 'open'"
    )
    for o in conn.execute(
        f"SELECT payee_id, amount, paid_amount FROM obligations WHERE {obl_where}",
        (person_id,),
    ).fetchall():
        rem = max(0, int(o["amount"]) - int(o["paid_amount"]))
        if rem <= 0:
            continue
        if exclude_beneficiary_id:
            ep = str(o["payee_id"])
            if ep == exclude_beneficiary_id or resolve_living_heir(conn, ep) == exclude_beneficiary_id:
                continue
        total += rem
    debt_where = (
        "d.debtor_account_id = ? AND (d.status = 'open' OR (d.status = 'defaulted' AND d.remaining > 0))"
        if include_defaulted_deficiency
        else "d.debtor_account_id = ? AND d.status = 'open'"
    )
    linked_where = (
        "o.debt_id = d.id AND (o.status = 'open' OR (o.status = 'defaulted' AND o.paid_amount < o.amount))"
        if include_defaulted_deficiency
        else "o.debt_id = d.id AND o.status = 'open'"
    )
    for d in conn.execute(
        f"""
        SELECT d.creditor_account_id, d.remaining
        FROM debts d
        WHERE {debt_where}
          AND NOT EXISTS (
              SELECT 1 FROM obligations o WHERE {linked_where}
          )
        """,
        (person_id,),
    ).fetchall():
        rem = max(0, int(d["remaining"]))
        if rem <= 0:
            continue
        if exclude_beneficiary_id:
            ec = str(d["creditor_account_id"])
            if ec == exclude_beneficiary_id or resolve_living_heir(conn, ec) == exclude_beneficiary_id:
                continue
        total += rem
    return total


def _is_obligation_self_owed_for_merger(
    conn: sqlite3.Connection,
    *,
    payer_id: str,
    payee_id: str,
    sim_time: str,
    ignore_probate: bool = False,
) -> tuple[bool, str]:
    """Return (True, reason_detail) iff payer_id has come to owe themselves on a claim held by payee_id.

    A claim merges when:
      - payer_id == payee_id directly, OR
      - payee_id is deceased/missing, probate is closed (or ignore_probate=True),
        payee_id's estate has no remaining unpaid payables to third parties, and
        resolve_living_heir(conn, payee_id) == payer_id.
    """
    if not payer_id or not payee_id:
        return False, ""
    if payer_id == payee_id:
        return True, f"Self-owed obligation on {person_ref_token(payer_id)} closed as settled by merger."
    p_row = conn.execute("SELECT * FROM people WHERE id = ?", (payee_id,)).fetchone()
    if p_row is None or p_row["status"] == "alive":
        return False, ""
    if not ignore_probate and _is_probate_pending(conn, p_row, sim_time):
        return False, ""
    if resolve_living_heir(conn, payee_id) != payer_id:
        return False, ""
    if _estate_unpaid_payables_total(conn, payee_id, exclude_beneficiary_id=payer_id) > 0:
        return False, ""
    return (
        True,
        f"Debt merged and settled: {person_ref_token(payer_id)} inherited the claim of {person_ref_token(payee_id)}.",
    )


def settle_obligation_by_merger(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    obligation_row: sqlite3.Row,
    reason: str = "debt_merger",
    detail: str | None = None,
    location_id: str | None = None,
) -> int:
    """Close an open obligation as settled by merger (debtor became creditor) with no self-transfer."""
    oid = str(obligation_row["id"])
    cur = conn.execute("SELECT * FROM obligations WHERE id = ?", (oid,)).fetchone()
    if cur is None or cur["status"] != "open":
        return 0
    remaining = max(0, int(cur["amount"]) - int(cur["paid_amount"]))
    payer_id = str(cur["payer_id"])
    payee_id = str(cur["payee_id"])
    note = detail or (
        f"Debt merged and settled: {person_ref_token(payer_id)} came to owe themselves "
        f"(claim originally held by {person_ref_token(payee_id)})."
    )
    event_log.append(
        sim_time=sim_time,
        event_type="obligation_settled_by_merger",
        actor_id="system",
        location_id=location_id,
        visibility="public",
        payload={
            "obligation_id": oid,
            "kind": cur["kind"],
            "payer_id": payer_id,
            "original_payee_id": payee_id,
            "merged_amount": remaining,
            "contract_id": cur["contract_id"],
            "debt_id": cur["debt_id"],
            "reason": reason,
            "summary": note,
        },
    )
    if cur["debt_id"]:
        d_row = conn.execute("SELECT status FROM debts WHERE id = ?", (cur["debt_id"],)).fetchone()
        if d_row is not None and d_row["status"] == "open":
            event_log.append(
                sim_time=sim_time,
                event_type="debt_settled_by_merger",
                actor_id="system",
                location_id=location_id,
                visibility="public",
                payload={
                    "debt_id": cur["debt_id"],
                    "debtor_account_id": payer_id,
                    "original_creditor_id": payee_id,
                    "merged_amount": remaining,
                    "reason": reason,
                    "summary": note,
                },
            )
    cancel_due_event(
        event_log,
        sim_time=sim_time,
        due_id=f"loan:{oid}:due",
        reason=reason,
    )
    if cur["contract_id"]:
        maybe_derive_contract_fulfilled(
            conn, event_log, sim_time=sim_time, contract_id=str(cur["contract_id"])
        )
    if payee_id != payer_id:
        p_payee = conn.execute("SELECT status FROM people WHERE id = ?", (payee_id,)).fetchone()
        if p_payee is not None and p_payee["status"] != "alive":
            # Also extinguish any mutual counter-obligations owed BY the deceased estate TO payer_id (sole heir).
            mutual_obls = conn.execute(
                "SELECT * FROM obligations WHERE payer_id = ? AND status = 'open' ORDER BY created_event_seq ASC",
                (payee_id,),
            ).fetchall()
            for mo in mutual_obls:
                mo_payee = str(mo["payee_id"])
                if mo_payee == payer_id or resolve_living_heir(conn, mo_payee) == payer_id:
                    settle_obligation_by_merger(
                        conn,
                        event_log,
                        sim_time=sim_time,
                        obligation_row=mo,
                        reason=reason,
                        detail=(
                            f"Mutual debt offset and merged on inheritance between "
                            f"{person_ref_token(payer_id)} and estate of {person_ref_token(payee_id)}."
                        ),
                        location_id=location_id,
                    )
            finalize_estate_if_closed(conn, event_log, sim_time=sim_time, person_id=payee_id)
    return remaining


def extinguish_self_owed_obligations_and_debts(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    reason: str = "debt_merger",
    location_id: str | None = None,
    ignore_probate: bool = False,
) -> dict[str, Any]:
    """Scan all open obligations and unlinked debts and close any where debtor came to owe themselves.

    Covers loans, wages, fees, tabs, contracts, apprenticeship debts, and individual shares of
    joint debts (without affecting third-party co-lenders).
    """
    merged_obligations: list[str] = []
    merged_debts: list[str] = []
    contracts_checked: set[str] = set()

    # Iterate to fixed point in case closing one estate receivable unblocks another merger.
    while True:
        progressed = False
        open_obls = conn.execute(
            "SELECT * FROM obligations WHERE status = 'open' ORDER BY created_event_seq ASC"
        ).fetchall()
        for obl in open_obls:
            ok, detail = _is_obligation_self_owed_for_merger(
                conn,
                payer_id=str(obl["payer_id"]),
                payee_id=str(obl["payee_id"]),
                sim_time=sim_time,
                ignore_probate=ignore_probate,
            )
            if ok:
                settle_obligation_by_merger(
                    conn,
                    event_log,
                    sim_time=sim_time,
                    obligation_row=obl,
                    reason=reason,
                    detail=detail,
                    location_id=location_id,
                )
                merged_obligations.append(str(obl["id"]))
                if obl["contract_id"]:
                    contracts_checked.add(str(obl["contract_id"]))
                progressed = True

        open_debts = conn.execute(
            """
            SELECT d.* FROM debts d
            WHERE d.status = 'open'
              AND NOT EXISTS (
                  SELECT 1 FROM obligations o WHERE o.debt_id = d.id AND o.status = 'open'
              )
            ORDER BY d.created_event_seq ASC
            """
        ).fetchall()
        for d in open_debts:
            ok, detail = _is_obligation_self_owed_for_merger(
                conn,
                payer_id=str(d["debtor_account_id"]),
                payee_id=str(d["creditor_account_id"]),
                sim_time=sim_time,
                ignore_probate=ignore_probate,
            )
            if ok:
                event_log.append(
                    sim_time=sim_time,
                    event_type="debt_settled_by_merger",
                    actor_id="system",
                    location_id=location_id,
                    visibility="public",
                    payload={
                        "debt_id": str(d["id"]),
                        "debtor_account_id": str(d["debtor_account_id"]),
                        "original_creditor_id": str(d["creditor_account_id"]),
                        "merged_amount": int(d["remaining"]),
                        "reason": reason,
                        "summary": detail,
                    },
                )
                merged_debts.append(str(d["id"]))
                if d["contract_id"]:
                    contracts_checked.add(str(d["contract_id"]))
                    maybe_derive_contract_fulfilled(
                        conn, event_log, sim_time=sim_time, contract_id=str(d["contract_id"])
                    )
                cred = str(d["creditor_account_id"])
                p_cred = conn.execute("SELECT status FROM people WHERE id = ?", (cred,)).fetchone()
                if p_cred is not None and p_cred["status"] != "alive":
                    finalize_estate_if_closed(conn, event_log, sim_time=sim_time, person_id=cred)
                progressed = True

        if not progressed:
            break

    return {
        "merged_obligations": merged_obligations,
        "merged_debts": merged_debts,
        "contracts_checked": sorted(contracts_checked),
    }


def settle_estate_receivable(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    from_account: str,
    original_payee_id: str,
    amount: int,
    description: str,
    entry_type: str = "estate_receivable",
    actor_id: str | None = None,
    location_id: str | None = None,
    allow_default: bool = False,
    debt_id: str | None = None,
) -> tuple[str, int]:
    """Pay an amount owed to original_payee_id, routing through their estate if deceased.

    If original_payee_id is deceased and still has unpaid estate obligations/debts, settles
    those first before passing the remainder to probate hold, heir, or public auction.
    Returns (actual_primary_recipient, ledger_event_seq).
    """
    if from_account == original_payee_id:
        if debt_id:
            event_log.append(
                sim_time=sim_time,
                event_type="debt_reduced",
                actor_id=actor_id or "system",
                location_id=location_id,
                visibility="public",
                payload={"debt_id": debt_id, "amount": amount, "reason": "debt_merger"},
            )
        return original_payee_id, event_log.last_seq()

    p_row = conn.execute("SELECT * FROM people WHERE id = ?", (original_payee_id,)).fetchone()
    if p_row is None or p_row["status"] == "alive":
        pay_or_charge(
            conn,
            event_log,
            sim_time=sim_time,
            from_account=from_account,
            to_account=original_payee_id,
            amount=amount,
            description=description,
            entry_type=entry_type,
            actor_id=actor_id,
            location_id=location_id,
            allow_default=allow_default,
            debt_id=debt_id,
            route_dead_payee=False,
            allow_dead_payer=True,
        )
        return original_payee_id, event_log.last_seq()

    remaining_to_distribute = int(amount)
    last_seq = event_log.last_seq()

    # Pay any open obligations (and any unpaid deficiency on defaulted estate obligations) owed by the deceased first.
    open_estate_obls = conn.execute(
        """
        SELECT * FROM obligations
        WHERE payer_id = ? AND (status = 'open' OR (status = 'defaulted' AND paid_amount < amount))
        ORDER BY CASE WHEN status = 'open' THEN 0 ELSE 1 END, created_event_seq ASC
        """,
        (original_payee_id,),
    ).fetchall()
    for eo in open_estate_obls:
        if remaining_to_distribute <= 0:
            break
        need = int(eo["amount"]) - int(eo["paid_amount"])
        if need <= 0:
            continue
        pay_part = min(remaining_to_distribute, need)
        if str(eo["payee_id"]) == from_account:
            cred_dest = from_account
        else:
            cred_dest, _ = resolve_receivable_destination(
                conn, event_log, sim_time=sim_time, original_payee_id=eo["payee_id"]
            )
        if cred_dest == from_account:
            # Mutual offset / merger: from_account is also the estate creditor, so settle without self-transfer.
            if eo["debt_id"]:
                event_log.append(
                    sim_time=sim_time,
                    event_type="debt_reduced",
                    actor_id=actor_id or "system",
                    location_id=location_id,
                    visibility="public",
                    payload={"debt_id": eo["debt_id"], "amount": pay_part, "reason": "debt_merger"},
                )
            last_seq = event_log.last_seq()
        else:
            pay_or_charge(
                conn,
                event_log,
                sim_time=sim_time,
                from_account=from_account,
                to_account=cred_dest,
                amount=pay_part,
                description=f"Estate settlement from {person_ref_token(original_payee_id)} receivable: {eo['reason']}",
                entry_type="estate_settlement",
                actor_id=actor_id or "system",
                location_id=location_id,
                allow_default=allow_default,
                debt_id=eo["debt_id"],
                route_dead_payee=False,
                allow_dead_payer=True,
            )
            last_seq = event_log.last_seq()
        event_log.append(
            sim_time=sim_time,
            event_type="obligation_paid",
            actor_id="system",
            location_id=location_id,
            visibility="system",
            payload={
                "obligation_id": eo["id"],
                "amount": pay_part,
                "ledger_event_seq": last_seq,
                "actual_payee_id": cred_dest,
                "merged": cred_dest == from_account,
            },
        )
        eo_after = conn.execute("SELECT status FROM obligations WHERE id = ?", (eo["id"],)).fetchone()
        if eo_after is not None and eo_after["status"] == "paid":
            cancel_due_event(
                event_log,
                sim_time=sim_time,
                due_id=f"loan:{eo['id']}:due",
                reason="obligation_paid",
            )
        if eo["contract_id"]:
            maybe_derive_contract_fulfilled(conn, event_log, sim_time=sim_time, contract_id=eo["contract_id"])
        remaining_to_distribute -= pay_part

    # Pay any remaining unlinked open or defaulted-deficiency debts still owed by the deceased's estate.
    open_estate_debts = conn.execute(
        """
        SELECT d.* FROM debts d
        WHERE d.debtor_account_id = ?
          AND (d.status = 'open' OR (d.status = 'defaulted' AND d.remaining > 0))
          AND NOT EXISTS (
              SELECT 1 FROM obligations o
              WHERE o.debt_id = d.id AND (o.status = 'open' OR (o.status = 'defaulted' AND o.paid_amount < o.amount))
          )
        ORDER BY CASE WHEN d.status = 'open' THEN 0 ELSE 1 END, d.created_event_seq ASC
        """,
        (original_payee_id,),
    ).fetchall()
    for ed in open_estate_debts:
        if remaining_to_distribute <= 0:
            break
        need = int(ed["remaining"])
        if need <= 0:
            continue
        pay_part = min(remaining_to_distribute, need)
        if str(ed["creditor_account_id"]) == from_account:
            cred_dest = from_account
        else:
            cred_dest, _ = resolve_receivable_destination(
                conn, event_log, sim_time=sim_time, original_payee_id=ed["creditor_account_id"]
            )
        if cred_dest == from_account:
            event_log.append(
                sim_time=sim_time,
                event_type="debt_reduced",
                actor_id=actor_id or "system",
                location_id=location_id,
                visibility="public",
                payload={"debt_id": ed["id"], "amount": pay_part, "reason": "debt_merger"},
            )
            last_seq = event_log.last_seq()
        else:
            pay_or_charge(
                conn,
                event_log,
                sim_time=sim_time,
                from_account=from_account,
                to_account=cred_dest,
                amount=pay_part,
                description=f"Estate debt settlement from {person_ref_token(original_payee_id)} receivable: {ed['reason']}",
                entry_type="estate_settlement",
                actor_id=actor_id or "system",
                location_id=location_id,
                allow_default=allow_default,
                debt_id=ed["id"],
                route_dead_payee=False,
                allow_dead_payer=True,
            )
            last_seq = event_log.last_seq()
        remaining_to_distribute -= pay_part

    dest, note = resolve_receivable_destination(
        conn, event_log, sim_time=sim_time, original_payee_id=original_payee_id
    )
    if remaining_to_distribute > 0:
        if dest == from_account:
            # Debtor inherited their own creditor's claim: extinguish the self-owed share by merger.
            if debt_id:
                event_log.append(
                    sim_time=sim_time,
                    event_type="debt_reduced",
                    actor_id=actor_id or "system",
                    location_id=location_id,
                    visibility="public",
                    payload={"debt_id": debt_id, "amount": amount, "reason": "debt_merger"},
                )
            last_seq = event_log.last_seq()
        else:
            full_desc = f"{note}: {description}" if note else description
            pay_or_charge(
                conn,
                event_log,
                sim_time=sim_time,
                from_account=from_account,
                to_account=dest,
                amount=remaining_to_distribute,
                description=full_desc,
                entry_type=entry_type,
                actor_id=actor_id or "system",
                location_id=location_id,
                allow_default=allow_default,
                debt_id=debt_id if remaining_to_distribute == amount else None,
                route_dead_payee=False,
                allow_dead_payer=True,
            )
            last_seq = event_log.last_seq()
            if debt_id and remaining_to_distribute < amount:
                event_log.append(
                    sim_time=sim_time,
                    event_type="debt_reduced",
                    actor_id=actor_id or "system",
                    location_id=location_id,
                    visibility="public",
                    payload={"debt_id": debt_id, "amount": amount},
                )
    elif debt_id:
        event_log.append(
            sim_time=sim_time,
            event_type="debt_reduced",
            actor_id=actor_id or "system",
            location_id=location_id,
            visibility="public",
            payload={"debt_id": debt_id, "amount": amount},
        )
    finalize_estate_if_closed(conn, event_log, sim_time=sim_time, person_id=original_payee_id)
    return dest, last_seq


# ---------- Ceres Interest Limits, Merchant Working Capital, & NPC Contract Decisions ----------

CERES_MIN_INTEREST_PCT = 0.0
CERES_GOING_INTEREST_PCT = 10.0
CERES_MAX_INTEREST_PCT = 50.0


def validate_interest_rate(interest_pct: float) -> float:
    """Enforce Ceres interest floor (0%) and statutory legal ceiling (50%)."""
    try:
        rate = float(interest_pct)
    except (TypeError, ValueError) as exc:
        raise RefusalError("Interest rate must be a number") from exc
    if math.isnan(rate) or math.isinf(rate):
        raise RefusalError("Interest rate must be a finite percentage")
    if rate < CERES_MIN_INTEREST_PCT:
        raise RefusalError(f"Interest rate cannot be negative (minimum on Ceres is {CERES_MIN_INTEREST_PCT:g}%)")
    if rate > CERES_MAX_INTEREST_PCT:
        raise RefusalError(
            f"Interest rate {rate:g}% exceeds the Ceres legal ceiling of {CERES_MAX_INTEREST_PCT:g}%"
        )
    return rate


def can_npc_cover_hold_commitment(
    conn: sqlite3.Connection,
    account_id: str,
    amount: int,
) -> bool:
    """Return True iff a living NPC co-lender has enough cash or solvent working capital for a hold commitment.

    Living station merchants and creditors may bridge a short-term till dip (e.g. after paying
    shift or parcel wages) against their open receivables or working-capital line. Never applies
    to dead/missing accounts or to the player.
    """
    amt = int(amount)
    if amt <= 0:
        return True
    p_row = conn.execute("SELECT status, is_player FROM people WHERE id = ?", (account_id,)).fetchone()
    if p_row is None or p_row["status"] != "alive" or p_row["is_player"]:
        return False
    cash = account_balance(conn, account_id)
    if cash >= amt:
        return True
    receivables = int(
        conn.execute(
            "SELECT COALESCE(SUM(amount - paid_amount), 0) AS s FROM obligations WHERE status = 'open' AND payee_id = ?",
            (account_id,),
        ).fetchone()["s"]
    )
    open_debt = int(
        conn.execute(
            "SELECT COALESCE(SUM(remaining), 0) AS s FROM debts WHERE status = 'open' AND debtor_account_id = ?",
            (account_id,),
        ).fetchone()["s"]
    )
    if cash + receivables - open_debt >= amt:
        return True
    shortfall = amt - max(0, cash)
    return cash >= amt // 2 and shortfall <= max(200, amt // 4) and open_debt <= max(200, amt // 4)


def settle_credit_line_from_cash(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    account_id: str,
    actor_id: str = "system",
    location_id: str | None = None,
) -> int:
    """Repay open working-capital `credit:<account_id>` debts automatically when cash returns."""
    p_row = conn.execute("SELECT status FROM people WHERE id = ?", (account_id,)).fetchone()
    if p_row is None or p_row["status"] != "alive":
        return 0
    credit_acc = f"credit:{account_id}"
    open_lines = conn.execute(
        """
        SELECT id, remaining, reason FROM debts
        WHERE status = 'open' AND debtor_account_id = ? AND creditor_account_id = ?
        ORDER BY created_event_seq ASC
        """,
        (account_id, credit_acc),
    ).fetchall()
    total_repaid = 0
    for d in open_lines:
        bal = account_balance(conn, account_id)
        rem = int(d["remaining"])
        if bal <= 0 or rem <= 0:
            break
        pay_amt = min(bal, rem)
        pay_or_charge(
            conn,
            event_log,
            sim_time=sim_time,
            from_account=account_id,
            to_account=credit_acc,
            amount=pay_amt,
            description=f"Repay working credit line: {d['reason']}",
            entry_type="credit_repayment",
            actor_id=actor_id,
            location_id=location_id,
            debt_id=d["id"],
            allow_dead_payer=True,
        )
        total_repaid += pay_amt
    return total_repaid


def evaluate_npc_contract_decision(
    conn: sqlite3.Connection,
    contract_row: sqlite3.Row,
    npc_row: sqlite3.Row,
    *,
    sim_time: str,
) -> tuple[bool, str]:
    """Autonomous NPC decision on whether to sign an offered contract.

    Evaluates terms (principal, interest, payee, maturity), what the NPC can afford,
    their need, trust toward the proposer, and the going rate on Ceres. Returns
    `(accepts, explanation_in_words)`.
    """
    npc_id = str(npc_row["id"])
    npc_name = person_ref_token(npc_id)
    proposer_id = str(contract_row["proposer_id"] or "")
    contract_type = str(contract_row["contract_type"] or "custom").lower()
    title = str(contract_row["title"] or "")
    terms_text = str(contract_row["terms_text"] or "")
    amount = int(contract_row["amount"] or 0)
    interest_pct = float(contract_row["interest_pct"] or 0.0)
    repayment_rate = float(contract_row["repayment_rate"] or (1.0 + interest_pct / 100.0))
    payee_id = str(contract_row["payee_account_id"] or contract_row["counterparty_id"] or npc_id)
    ship_id = contract_row["contingent_on_ship_id"] or contract_row["subject_id"]
    due_at = contract_row["due_at"]

    if math.isnan(interest_pct) or math.isinf(interest_pct) or interest_pct < CERES_MIN_INTEREST_PCT:
        return False, f"{npc_name} refuses to sign: negative or invalid interest terms are not valid on Ceres."
    if interest_pct > CERES_MAX_INTEREST_PCT:
        return (
            False,
            f"{npc_name} refuses to sign: {interest_pct:g}% interest violates Ceres's {CERES_MAX_INTEREST_PCT:g}% legal ceiling.",
        )

    rel = conn.execute(
        "SELECT trust FROM relationships WHERE person_id = ? AND target_id = ?",
        (npc_id, proposer_id),
    ).fetchone()
    trust = int(rel["trust"]) if rel is not None else 0

    # Authored ship-escrow contracts (e.g. margin-seal-loan at 8% repaid from cargo on return)
    if contract_type == "escrow-loan" or (ship_id and conn.execute("SELECT 1 FROM ships WHERE id = ?", (ship_id,)).fetchone()):
        sh = conn.execute("SELECT name, status FROM ships WHERE id = ?", (ship_id,)).fetchone() if ship_id else None
        if sh is not None and sh["status"] in ("lost", "grounded"):
            return False, f"{npc_name} refuses to sign: {sh['name']} is {sh['status']} and cannot sail."
        if trust < -25:
            return False, f"{npc_name} refuses to sign: they will not enter an escrow contract with someone they distrust."
        if interest_pct > 25.0:
            return (
                False,
                f"{npc_name} refuses to sign: {interest_pct:g}% is far above the going {CERES_GOING_INTEREST_PCT:g}% harbor rate for ship escrow.",
            )
        return True, f"{npc_name} reviews the ship escrow terms ({interest_pct:g}% on return) and agrees to sign."

    is_loan = (
        interest_pct > 0.0
        or repayment_rate > 1.0
        or "loan" in contract_type
        or "loan" in title.lower()
        or "loan" in terms_text.lower()
    )

    if trust < 0:
        return False, f"{npc_name} refuses to sign: they do not trust you enough to sign a deal with you."

    if not is_loan:
        if amount > 0 and payee_id != npc_id:
            return False, f"{npc_name} refuses to sign: the payment is directed to another account."
        return True, f"{npc_name} accepts the terms and signs."

    # Loan terms evaluation
    if payee_id != npc_id:
        return (
            False,
            f"{npc_name} refuses to sign: they will not take on debt when the loan funds go to someone else.",
        )

    contributors = json.loads(contract_row["contributors_json"] or "[]")
    eff_rate = repayment_rate if repayment_rate > 1.0 else (1.0 + interest_pct / 100.0)
    if contributors:
        repay_total = sum(
            int(c.get("repayment_amount", round(int(c["amount"]) * eff_rate)))
            for c in contributors
        )
    else:
        repay_total = int(round(amount * eff_rate))

    if amount <= 0 and repay_total > 0:
        return False, f"{npc_name} refuses to sign: the contract demands repayment without advancing principal."

    npc_cash = account_balance(conn, npc_id)
    open_debt = int(
        conn.execute(
            "SELECT COALESCE(SUM(remaining), 0) AS s FROM debts WHERE status = 'open' AND debtor_account_id = ?",
            (npc_id,),
        ).fetchone()["s"]
    )
    unlinked_obl = int(
        conn.execute(
            "SELECT COALESCE(SUM(amount - paid_amount), 0) AS s FROM obligations WHERE status = 'open' AND payer_id = ? AND debt_id IS NULL",
            (npc_id,),
        ).fetchone()["s"]
    )
    existing_debt = open_debt + unlinked_obl
    open_receivables = int(
        conn.execute(
            "SELECT COALESCE(SUM(amount - paid_amount), 0) AS s FROM obligations WHERE status = 'open' AND payee_id = ?",
            (npc_id,),
        ).fetchone()["s"]
    )
    job_income = int(
        conn.execute(
            "SELECT COALESCE(SUM(pay), 0) AS s FROM jobs WHERE status = 'active' AND holder_id = ?",
            (npc_id,),
        ).fetchone()["s"]
    )

    has_cash_need = npc_cash < 150 or existing_debt > npc_cash
    if npc_cash >= 500 and amount > 150 and not has_cash_need:
        base_max_rate = 12.0
    else:
        base_max_rate = 20.0
    trust_bonus = min(10.0, max(0.0, trust / 5.0))
    max_acceptable_rate = min(30.0, base_max_rate + trust_bonus)

    if interest_pct > max_acceptable_rate:
        return (
            False,
            f"{npc_name} refuses to sign: {interest_pct:g}% interest is too steep compared to the {CERES_GOING_INTEREST_PCT:g}% going rate on Ceres.",
        )

    proceeds = amount if payee_id == npc_id else 0
    interest_cost = max(0, repay_total - proceeds)
    total_capacity = npc_cash + proceeds + open_receivables + job_income

    if existing_debt + repay_total > total_capacity:
        return (
            False,
            f"{npc_name} refuses to sign: they cannot afford {repay_total} scrip in repayment on top of their current obligations.",
        )
    if interest_cost > npc_cash + open_receivables + job_income:
        return (
            False,
            f"{npc_name} refuses to sign: the {interest_cost} scrip interest charge is more than they can cover.",
        )
    if due_at:
        secs_to_due = seconds_between(sim_time, str(due_at))
        if secs_to_due <= 7 * 86400 and (npc_cash + proceeds) < repay_total:
            return (
                False,
                f"{npc_name} refuses to sign: they will not have {repay_total} scrip on hand by the due date.",
            )

    return (
        True,
        f"{npc_name} reviews the terms ({amount} scrip at {interest_pct:g}%, repay {repay_total}) and agrees to sign.",
    )


def handle_loan_due(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    due_time: str,
    payload: dict[str, Any],
) -> None:
    """Process a loan obligation at its maturity due_at: collect full repayment or record default."""
    obl_id = str(payload.get("obligation_id") or "")
    if not obl_id:
        return
    obl = conn.execute("SELECT * FROM obligations WHERE id = ?", (obl_id,)).fetchone()
    if obl is None or obl["status"] != "open":
        return
    remaining = int(obl["amount"]) - int(obl["paid_amount"])
    if remaining <= 0:
        return

    payer_id = str(obl["payer_id"])
    payee_id = str(obl["payee_id"])
    cid = obl["contract_id"]

    # Finding 1 (debt merger): if payer has come to owe themselves (directly or by inheriting
    # a deceased creditor's claim with no unpaid estate payables), close cleanly as settled.
    self_owed, merger_detail = _is_obligation_self_owed_for_merger(
        conn, payer_id=payer_id, payee_id=payee_id, sim_time=due_time
    )
    if self_owed:
        settle_obligation_by_merger(
            conn,
            event_log,
            sim_time=due_time,
            obligation_row=obl,
            reason="estate_inheritance_merger",
            detail=merger_detail,
        )
        return

    bal = account_balance(conn, payer_id)
    payer_row = conn.execute("SELECT status, name FROM people WHERE id = ?", (payer_id,)).fetchone()
    payer_alive = payer_row is None or payer_row["status"] == "alive"

    # If payer inherited a deceased creditor's claim that still has third-party estate payables,
    # payer only needs cash for the creditor's estate payables; the surplus owed back to payer merges.
    payee_row_chk = conn.execute("SELECT * FROM people WHERE id = ?", (payee_id,)).fetchone()
    cash_needed = remaining
    if (
        payee_row_chk is not None
        and payee_row_chk["status"] != "alive"
        and not _is_probate_pending(conn, payee_row_chk, due_time)
        and resolve_living_heir(conn, payee_id) == payer_id
    ):
        estate_need = _estate_unpaid_payables_total(conn, payee_id, exclude_beneficiary_id=payer_id)
        cash_needed = min(remaining, estate_need)

    if payer_alive and bal >= cash_needed:
        pay_obligation(
            conn,
            event_log,
            sim_time=due_time,
            obligation_id=obl_id,
            amount=remaining,
            description=f"Loan repayment at maturity for {cid or obl_id}",
            entry_type="loan_repayment",
            actor_id=payer_id,
            allow_default=False,
        )
        return

    pay_now = max(0, min(bal, remaining)) if (payer_alive and bal > 0) else 0
    if pay_now > 0:
        pay_obligation(
            conn,
            event_log,
            sim_time=due_time,
            obligation_id=obl_id,
            amount=pay_now,
            description=f"Partial loan repayment at maturity for {cid or obl_id}",
            entry_type="loan_repayment",
            actor_id=payer_id,
            allow_default=False,
        )
    shortfall = remaining - pay_now
    if shortfall > 0:
        event_log.append(
            sim_time=due_time,
            event_type="obligation_status_changed",
            actor_id="system",
            visibility="system",
            payload={
                "obligation_id": obl_id,
                "status": "defaulted",
                "reason": "loan_defaulted_at_maturity",
            },
        )
        if obl["debt_id"]:
            event_log.append(
                sim_time=due_time,
                event_type="debt_defaulted",
                actor_id="system",
                visibility="public",
                payload={"debt_id": obl["debt_id"], "reason": "loan_defaulted_at_maturity"},
            )
        if cid:
            c_row = conn.execute("SELECT status FROM contracts WHERE id = ?", (cid,)).fetchone()
            if c_row is not None and c_row["status"] in ("signed", "active"):
                event_log.append(
                    sim_time=due_time,
                    event_type="contract_ended",
                    actor_id="system",
                    visibility="public",
                    payload={
                        "contract_id": cid,
                        "status": "breached",
                        "loss_recorded": int(shortfall),
                        "reason": "loan_defaulted_at_maturity",
                    },
                )
        payee_row = conn.execute("SELECT status FROM people WHERE id = ?", (payee_id,)).fetchone()
        if payer_row is not None and payer_row["status"] == "alive" and payee_row is not None and payee_row["status"] == "alive":
            change_trust(
                conn,
                event_log,
                sim_time=due_time,
                npc_id=str(payee_id),
                target_id=str(payer_id),
                delta=-15,
                note=f"Defaulted on loan at maturity ({shortfall} scrip unpaid).",
                actor_id=str(payee_id),
                visibility="private",
                source="loan_default",
            )
        finalize_estate_if_closed(conn, event_log, sim_time=due_time, person_id=payee_id)
        if not payer_alive:
            finalize_estate_if_closed(conn, event_log, sim_time=due_time, person_id=payer_id)


def finalize_estate_if_closed(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    person_id: str,
    _visited: set[str] | None = None,
) -> bool:
    """Close an insolvent deceased/missing estate once its last open receivable closes.

    When a non-living person has zero remaining open receivables:
      1. Applies any remaining cash on their account to open estate payables.
      2. Defaults all remaining unpaid estate obligations and unlinked debts, breaching
         their linked active contracts with recorded losses.
      3. Drains any remaining cash to probate hold, living heir, or public auction so the
         dead account ends at balance 0.
      4. Cascades to any already-dead payees whose receivables just defaulted.
    """
    visited = _visited if _visited is not None else set()
    if person_id in visited:
        return False
    visited.add(person_id)

    person = conn.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone()
    if person is None or person["status"] == "alive":
        return False

    has_open_rec = (
        conn.execute(
            "SELECT 1 FROM obligations WHERE status = 'open' AND payee_id = ? LIMIT 1",
            (person_id,),
        ).fetchone()
        is not None
    )
    if not has_open_rec:
        has_open_rec = (
            conn.execute(
                """
                SELECT 1 FROM debts d
                WHERE d.status = 'open' AND d.creditor_account_id = ?
                  AND NOT EXISTS (
                      SELECT 1 FROM obligations o
                      WHERE o.debt_id = d.id AND o.status != 'open'
                  )
                LIMIT 1
                """,
                (person_id,),
            ).fetchone()
            is not None
        )
    if has_open_rec:
        return False

    affected_payees: set[str] = set()
    breached_losses: dict[str, int] = {}
    changed = False

    # 1. Settle or default all remaining open estate obligations owed by person_id
    for o in conn.execute(
        "SELECT * FROM obligations WHERE payer_id = ? AND status = 'open' ORDER BY created_event_seq ASC",
        (person_id,),
    ).fetchall():
        remaining = int(o["amount"]) - int(o["paid_amount"])
        if remaining <= 0:
            continue
        changed = True
        bal = account_balance(conn, person_id)
        paid = 0
        if bal > 0:
            paid = pay_obligation(
                conn,
                event_log,
                sim_time=sim_time,
                obligation_id=o["id"],
                amount=min(bal, remaining),
                description=f"Final estate settlement for {person_ref_token(person_id)}: {o['reason']}",
                entry_type="estate_settlement",
                actor_id="system",
                allow_default=False,
            )
        shortfall = remaining - paid
        if shortfall > 0:
            cancel_due_event(
                event_log,
                sim_time=sim_time,
                due_id=f"loan:{o['id']}:due",
                reason="estate_exhausted",
            )
            event_log.append(
                sim_time=sim_time,
                event_type="obligation_status_changed",
                actor_id="system",
                visibility="system",
                payload={"obligation_id": o["id"], "status": "defaulted", "reason": "estate_exhausted"},
            )
            affected_payees.add(str(o["payee_id"]))
            if o["debt_id"]:
                event_log.append(
                    sim_time=sim_time,
                    event_type="debt_defaulted",
                    actor_id="system",
                    visibility="public",
                    payload={"debt_id": o["debt_id"], "reason": "estate_exhausted"},
                )
            if o["contract_id"]:
                cid = str(o["contract_id"])
                breached_losses[cid] = breached_losses.get(cid, 0) + shortfall

    # 2. Settle or default any remaining unlinked open debts owed by person_id
    for d in conn.execute(
        "SELECT * FROM debts WHERE debtor_account_id = ? AND status = 'open' ORDER BY created_event_seq ASC",
        (person_id,),
    ).fetchall():
        remaining = int(d["remaining"])
        if remaining <= 0:
            continue
        changed = True
        bal = account_balance(conn, person_id)
        pay_amt = min(bal, remaining) if bal > 0 else 0
        if pay_amt > 0:
            cred_dest, _ = resolve_receivable_destination(
                conn, event_log, sim_time=sim_time, original_payee_id=d["creditor_account_id"]
            )
            pay_or_charge(
                conn,
                event_log,
                sim_time=sim_time,
                from_account=person_id,
                to_account=cred_dest,
                amount=pay_amt,
                description=f"Final estate debt settlement for {person_ref_token(person_id)}: {d['reason']}",
                entry_type="estate_settlement",
                actor_id="system",
                debt_id=d["id"],
                route_dead_payee=False,
                allow_dead_payer=True,
            )
        shortfall = remaining - pay_amt
        if shortfall > 0:
            event_log.append(
                sim_time=sim_time,
                event_type="debt_defaulted",
                actor_id="system",
                visibility="public",
                payload={"debt_id": d["id"], "reason": "estate_exhausted"},
            )
            affected_payees.add(str(d["creditor_account_id"]))
            if d["contract_id"]:
                cid = str(d["contract_id"])
                breached_losses[cid] = breached_losses.get(cid, 0) + shortfall

    for cid, loss_amt in sorted(breached_losses.items()):
        c_row = conn.execute("SELECT status FROM contracts WHERE id = ?", (cid,)).fetchone()
        if c_row is not None and c_row["status"] in ("signed", "active"):
            event_log.append(
                sim_time=sim_time,
                event_type="contract_ended",
                actor_id="system",
                visibility="public",
                payload={
                    "contract_id": cid,
                    "status": "breached",
                    "loss_recorded": int(loss_amt),
                    "reason": "estate_shortfall",
                },
            )

    # 2b. Settle or write off any negative credit:<person_id> line before distributing leftover cash
    if settle_dead_credit_line(conn, event_log, sim_time=sim_time, person_id=person_id):
        changed = True

    # 3. Drain any leftover cash on the dead account so it ends at 0
    leftover = account_balance(conn, person_id)
    if leftover > 0:
        changed = True
        dest, note = resolve_receivable_destination(
            conn, event_log, sim_time=sim_time, original_payee_id=person_id
        )
        if dest != person_id:
            pay_or_charge(
                conn,
                event_log,
                sim_time=sim_time,
                from_account=person_id,
                to_account=dest,
                amount=leftover,
                description=note or f"Final estate distribution for {person_ref_token(person_id)}",
                entry_type="estate_settlement",
                actor_id="system",
                route_dead_payee=False,
                allow_dead_payer=True,
            )

    # 4. Cascade to any deceased payees whose receivables just defaulted
    for payee_id in sorted(affected_payees):
        if payee_id != person_id:
            finalize_estate_if_closed(
                conn, event_log, sim_time=sim_time, person_id=payee_id, _visited=visited
            )

    return changed


def handle_estate_release(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    due_time: str,
    payload: dict[str, Any],
) -> None:
    """Release a deceased person's 10-day delayed estate hold to the living heir or public auction."""
    hold_acc = payload["hold_account_id"]
    heir_id = payload.get("heir_id")
    deceased_id = payload.get("deceased_id") or hold_acc.removeprefix("hold:estate-")
    deceased_name = payload.get("deceased_name", deceased_id)
    if conn.execute("SELECT 1 FROM accounts WHERE id = ?", (hold_acc,)).fetchone() is not None:
        bal = account_balance(conn, hold_acc)
        if bal > 0:
            dest = resolve_living_heir(conn, heir_id) if heir_id else "public-auction"
            if dest == "public-auction":
                ensure_account(
                    conn,
                    event_log,
                    sim_time=due_time,
                    account_id="public-auction",
                    owner_type="system",
                    name="Ceres Public Estate Auction",
                    allow_negative=False,
                )
            pay_or_charge(
                conn,
                event_log,
                sim_time=due_time,
                from_account=hold_acc,
                to_account=dest,
                amount=bal,
                description=f"Delayed 10-day probate estate release from {person_ref_token(deceased_id)}",
                entry_type="inheritance" if dest != "public-auction" else "estate_auction",
                actor_id="system",
                route_dead_payee=False,
            )
    # Once probate ends, any claim where the heir owed the deceased merges cleanly as settled.
    extinguish_self_owed_obligations_and_debts(
        conn,
        event_log,
        sim_time=due_time,
        reason="estate_inheritance_merger",
    )


# ---------- Core Obligations API ----------


def _find_duplicate_obligation(
    conn: sqlite3.Connection,
    *,
    obligation_id: str,
    kind: str,
    payer_id: str,
    payee_id: str,
    amount: int,
    due_ship_id: str | None,
    contract_id: str | None,
    job_id: str | None,
) -> sqlite3.Row | None:
    by_id = conn.execute("SELECT * FROM obligations WHERE id = ?", (obligation_id,)).fetchone()
    if by_id is not None:
        return by_id
    if job_id:
        by_job = conn.execute(
            "SELECT * FROM obligations WHERE job_id = ? AND payee_id = ? AND status = 'open'",
            (job_id, payee_id),
        ).fetchone()
        if by_job is not None:
            return by_job
    if kind in ("tab", "silence_pay", "berth_wage") and due_ship_id:
        by_ship = conn.execute(
            """
            SELECT * FROM obligations
            WHERE kind = ? AND payer_id = ? AND payee_id = ? AND due_ship_id = ? AND amount = ?
              AND status IN ('open', 'paid')
            LIMIT 1
            """,
            (kind, payer_id, payee_id, due_ship_id, int(amount)),
        ).fetchone()
        if by_ship is not None:
            return by_ship
    if kind == "silence_pay":
        by_sil = conn.execute(
            """
            SELECT * FROM obligations
            WHERE kind = 'silence_pay' AND payer_id = ? AND payee_id = ? AND amount = ?
              AND status IN ('open', 'paid')
            LIMIT 1
            """,
            (payer_id, payee_id, int(amount)),
        ).fetchone()
        if by_sil is not None:
            return by_sil
    if contract_id:
        by_c = conn.execute(
            """
            SELECT * FROM obligations
            WHERE contract_id = ? AND payer_id = ? AND payee_id = ? AND kind = ?
              AND status IN ('open', 'paid')
            LIMIT 1
            """,
            (contract_id, payer_id, payee_id, kind),
        ).fetchone()
        if by_c is not None:
            return by_c
    return None


def create_obligation(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    obligation_id: str,
    kind: str,
    payer_id: str,
    payee_id: str,
    amount: int,
    due_kind: str = "manual",
    due_ship_id: str | None = None,
    due_at: str | None = None,
    contract_id: str | None = None,
    job_id: str | None = None,
    reason: str = "",
    situation_id: str | None = None,
    debt_id: str | None = None,
) -> str:
    """Post an obligation once (idempotent & deduplicated across ship/situation aliases)."""
    amt = int(amount)
    if amt <= 0:
        return obligation_id
    dup = _find_duplicate_obligation(
        conn,
        obligation_id=obligation_id,
        kind=kind,
        payer_id=payer_id,
        payee_id=payee_id,
        amount=amt,
        due_ship_id=due_ship_id,
        contract_id=contract_id,
        job_id=job_id,
    )
    if dup is not None:
        # If a situation contract supersedes a ship-seeded alias contract for the exact same obligation,
        # relink the single obligation to the active contract and retire the superseded alias so only one
        # contract can ever become fulfilled for one payment.
        old_cid = dup["contract_id"]
        if contract_id and old_cid and old_cid != contract_id:
            event_log.append(
                sim_time=sim_time,
                event_type="obligation_relinked",
                actor_id="system",
                visibility="system",
                payload={"obligation_id": dup["id"], "contract_id": contract_id, "job_id": job_id},
            )
            old_c = conn.execute("SELECT status FROM contracts WHERE id = ?", (old_cid,)).fetchone()
            if old_c is not None and old_c["status"] in ("offered", "signed", "active"):
                event_log.append(
                    sim_time=sim_time,
                    event_type="contract_ended",
                    actor_id="system",
                    visibility="system",
                    payload={"contract_id": old_cid, "status": "cancelled", "reason": f"superseded_by:{contract_id}"},
                )
        elif (contract_id and not old_cid) or (job_id and not dup["job_id"]):
            event_log.append(
                sim_time=sim_time,
                event_type="obligation_relinked",
                actor_id="system",
                visibility="system",
                payload={"obligation_id": dup["id"], "contract_id": contract_id, "job_id": job_id},
            )
        return str(dup["id"])

    estate_owner = None
    p_row = conn.execute("SELECT status FROM people WHERE id = ?", (payee_id,)).fetchone()
    if p_row is not None and p_row["status"] == "dead":
        estate_owner = payee_id

    event_log.append(
        sim_time=sim_time,
        event_type="obligation_created",
        actor_id="system",
        visibility="system",
        payload={
            "obligation_id": obligation_id,
            "kind": kind,
            "contract_id": contract_id,
            "job_id": job_id,
            "payer_id": payer_id,
            "payee_id": payee_id,
            "estate_owner_id": estate_owner,
            "amount": amt,
            "due_kind": due_kind,
            "due_ship_id": due_ship_id,
            "due_at": due_at,
            "reason": reason,
            "situation_id": situation_id,
            "debt_id": debt_id,
        },
    )
    # If the obligation is already self-owed at creation (e.g. payer == payee or dead payee's heir == payer),
    # immediately settle it by merger so no self-owed obligation ever remains open.
    self_owed, merger_detail = _is_obligation_self_owed_for_merger(
        conn, payer_id=payer_id, payee_id=payee_id, sim_time=sim_time
    )
    if self_owed:
        created_row = conn.execute("SELECT * FROM obligations WHERE id = ?", (obligation_id,)).fetchone()
        if created_row is not None:
            settle_obligation_by_merger(
                conn,
                event_log,
                sim_time=sim_time,
                obligation_row=created_row,
                reason="debt_merger",
                detail=merger_detail,
            )
    return obligation_id


def _aliased_contract_ids(
    conn: sqlite3.Connection,
    contract_row: sqlite3.Row,
) -> list[str]:
    """Find any ship-seeded or situation-templated contract representing the exact same obligation.

    For example, `contract-pm-tab-wanjiru` (from patient-margin.json) and
    `contract-patient-margin-crew-tab` (from leaking-cargo-seal.json) share the same
    ship, counterparty, and amount.
    """
    cid = str(contract_row["id"])
    ship_id = contract_row["contingent_on_ship_id"] or contract_row["subject_id"]
    if not ship_id:
        return [cid]
    parties = set(json.loads(contract_row["parties_json"] or "[]"))
    amt = int(contract_row["amount"] or 0)
    if amt <= 0 or not parties:
        return [cid]
    result = [cid]
    others = conn.execute(
        """
        SELECT id, parties_json, amount, status
        FROM contracts
        WHERE id != ? AND amount = ? AND (contingent_on_ship_id = ? OR subject_id = ?)
        ORDER BY id ASC
        """,
        (cid, amt, ship_id, ship_id),
    ).fetchall()
    for o in others:
        o_parties = set(json.loads(o["parties_json"] or "[]"))
        if o_parties == parties:
            result.append(str(o["id"]))
    return result


def maybe_derive_contract_fulfilled(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    contract_id: str | None,
) -> bool:
    """Derive contract status='fulfilled' strictly from posted payments on its obligations."""
    if not contract_id:
        return False
    row = conn.execute("SELECT * FROM contracts WHERE id = ?", (contract_id,)).fetchone()
    if row is None or row["status"] not in ("signed", "active"):
        return False

    obls = conn.execute(
        "SELECT * FROM obligations WHERE contract_id = ? AND status != 'cancelled'",
        (contract_id,),
    ).fetchall()
    if not obls:
        return False
    if any(o["status"] != "paid" for o in obls):
        return False

    open_debts = conn.execute(
        "SELECT COUNT(*) AS n FROM debts WHERE contract_id = ? AND status = 'open'",
        (contract_id,),
    ).fetchone()["n"]
    if int(open_debts) > 0:
        return False

    expected_amt = int(row["amount"] or 0)
    total_paid = sum(int(o["paid_amount"]) for o in obls)
    if expected_amt > 0 and total_paid < expected_amt:
        return False

    event_log.append(
        sim_time=sim_time,
        event_type="contract_ended",
        actor_id="system",
        visibility="public",
        payload={
            "contract_id": contract_id,
            "status": "fulfilled",
            "reason": "payment_posted",
        },
    )
    return True


def pay_obligation(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    obligation_id: str,
    amount: int | None = None,
    description: str | None = None,
    entry_type: str | None = None,
    actor_id: str | None = None,
    location_id: str | None = None,
    allow_default: bool = False,
) -> int:
    """Pay an open obligation through the ledger (routing dead payees to estate) and derive fulfilment."""
    obl = conn.execute("SELECT * FROM obligations WHERE id = ?", (obligation_id,)).fetchone()
    if obl is None or obl["status"] != "open":
        return 0
    remaining = int(obl["amount"]) - int(obl["paid_amount"])
    if remaining <= 0:
        return 0
    pay_amt = remaining if amount is None else min(int(amount), remaining)
    if pay_amt <= 0:
        return 0

    # If the debtor has come to owe themselves, close cleanly by merger with no self-transfer.
    self_owed, merger_detail = _is_obligation_self_owed_for_merger(
        conn, payer_id=str(obl["payer_id"]), payee_id=str(obl["payee_id"]), sim_time=sim_time
    )
    if self_owed:
        return settle_obligation_by_merger(
            conn,
            event_log,
            sim_time=sim_time,
            obligation_row=obl,
            reason="debt_merger",
            detail=merger_detail,
            location_id=location_id,
        )

    etype = entry_type or {
        "loan_repayment": "loan_repayment",
        "berth_wage": "wages",
        "shift_wage": "wages",
        "delivery_wage": "wages",
        "tab": "tab_settlement",
        "silence_pay": "contract_payment",
    }.get(obl["kind"], "obligation_payment")
    desc = description or obl["reason"] or f"Settlement of {obligation_id}"

    actual_payee, ledger_seq = settle_estate_receivable(
        conn,
        event_log,
        sim_time=sim_time,
        from_account=obl["payer_id"],
        original_payee_id=obl["payee_id"],
        amount=pay_amt,
        description=desc,
        entry_type=etype,
        actor_id=actor_id or obl["payer_id"],
        location_id=location_id,
        allow_default=allow_default,
        debt_id=obl["debt_id"],
    )
    event_log.append(
        sim_time=sim_time,
        event_type="obligation_paid",
        actor_id=actor_id or "system",
        location_id=location_id,
        visibility="system",
        payload={
            "obligation_id": obligation_id,
            "amount": pay_amt,
            "ledger_event_seq": ledger_seq,
            "actual_payee_id": actual_payee,
        },
    )
    after_obl = conn.execute("SELECT status FROM obligations WHERE id = ?", (obligation_id,)).fetchone()
    if after_obl is not None and after_obl["status"] == "paid":
        cancel_due_event(
            event_log,
            sim_time=sim_time,
            due_id=f"loan:{obligation_id}:due",
            reason="obligation_paid",
        )
    if actual_payee:
        settle_credit_line_from_cash(
            conn,
            event_log,
            sim_time=sim_time,
            account_id=actual_payee,
            actor_id="system",
            location_id=location_id,
        )
    if obl["contract_id"]:
        maybe_derive_contract_fulfilled(conn, event_log, sim_time=sim_time, contract_id=obl["contract_id"])
    return pay_amt


def reconcile_transfer_with_obligations(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    from_account: str,
    to_account: str,
    amount: int,
    ledger_event_seq: int,
) -> list[str]:
    """Link an explicit posted money_transfer to matching open obligations and derive fulfilment."""
    amt = int(amount)
    if amt <= 0:
        return []
    matched: list[str] = []
    # Exact payer + payee match first (e.g., holder -> charter_pilot, ship -> former_hand, heir -> petitioner)
    rows = conn.execute(
        """
        SELECT * FROM obligations
        WHERE status = 'open' AND payer_id = ? AND payee_id = ?
        ORDER BY created_event_seq ASC
        """,
        (from_account, to_account),
    ).fetchall()
    # External buyer/probate settlement matching an open contract obligation where payee matches
    if not rows and from_account.startswith("external:"):
        rows = conn.execute(
            """
            SELECT * FROM obligations
            WHERE status = 'open' AND payee_id = ? AND (amount - paid_amount) = ?
            ORDER BY created_event_seq ASC
            """,
            (to_account, amt),
        ).fetchall()

    left = amt
    for r in rows:
        if left <= 0:
            break
        need = int(r["amount"]) - int(r["paid_amount"])
        if need <= 0:
            continue
        applied = min(left, need)
        event_log.append(
            sim_time=sim_time,
            event_type="obligation_paid",
            actor_id="system",
            visibility="system",
            payload={
                "obligation_id": r["id"],
                "amount": applied,
                "ledger_event_seq": ledger_event_seq,
                "actual_payee_id": to_account,
            },
        )
        r_after = conn.execute("SELECT status FROM obligations WHERE id = ?", (r["id"],)).fetchone()
        if r_after is not None and r_after["status"] == "paid":
            cancel_due_event(
                event_log,
                sim_time=sim_time,
                due_id=f"loan:{r['id']}:due",
                reason="obligation_paid",
            )
        if r["debt_id"]:
            event_log.append(
                sim_time=sim_time,
                event_type="debt_reduced",
                actor_id="system",
                visibility="public",
                payload={"debt_id": r["debt_id"], "amount": applied},
            )
        left -= applied
        matched.append(str(r["id"]))
        if r["contract_id"]:
            maybe_derive_contract_fulfilled(conn, event_log, sim_time=sim_time, contract_id=r["contract_id"])
    return matched


def _infer_contract_parties_and_kind(
    conn: sqlite3.Connection,
    *,
    contract_id: str,
    parties: list[str],
    terms_text: str,
    contract_type: str,
    ship_id: str | None,
) -> tuple[str, str, str, str, str | None]:
    """Return (kind, payer_id, payee_id, due_kind, due_ship_id) for a monetary contract."""
    low_id = contract_id.lower()
    low_terms = (terms_text or "").lower()
    low_type = (contract_type or "").lower()

    if "tab" in low_id or "galley tab" in low_terms or "provisions tab" in low_terms:
        payer = ship_id or (parties[0] if parties else "system")
        payee = next((p for p in parties if p != payer), parties[-1] if parties else payer)
        return "tab", payer, payee, "ship_return", ship_id
    if "silence" in low_id or "non-disclosure" in low_terms:
        payer = ship_id or (parties[0] if parties else "system")
        payee = next((p for p in parties if p != payer), parties[-1] if parties else payer)
        return "silence_pay", payer, payee, "manual", None
    if "berth" in low_id or "berth" in low_type:
        payer = ship_id or (parties[0] if parties else "system")
        payee = next((p for p in parties if p != payer), parties[-1] if parties else payer)
        return "berth_wage", payer, payee, "ship_return", ship_id
    if "loan" in low_id or "loan" in low_type:
        payer = ship_id or (parties[1] if len(parties) > 1 else (parties[0] if parties else "system"))
        payee = next((p for p in parties if p != payer), parties[0] if parties else payer)
        return "loan_repayment", payer, payee, ("ship_return" if ship_id else "manual"), ship_id
    if "release" in low_id or "probate" in low_terms:
        payee = parties[0] if parties else "system"
        return "contract_payment", "external:probate-estate", payee, "manual", None
    if "sale" in low_id and "claim" in low_terms:
        payee = parties[0] if parties else "system"
        return "contract_payment", "external:claim-buyer", payee, "manual", None

    payer = parties[0] if len(parties) >= 1 else "system"
    payee = parties[1] if len(parties) >= 2 else payer
    return "contract_payment", payer, payee, "manual", None


def register_ship_contract_obligations(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    ship_id: str,
    contract_id: str,
    parties: list[str],
    amount: int,
    terms_text: str,
    contract_type: str = "custom",
    status: str = "active",
) -> None:
    """Create initial obligation record for a seeded active monetary ship contract."""
    if status not in ("signed", "active") or int(amount) <= 0:
        return
    kind, payer_id, payee_id, due_kind, due_ship_id = _infer_contract_parties_and_kind(
        conn,
        contract_id=contract_id,
        parties=parties,
        terms_text=terms_text,
        contract_type=contract_type,
        ship_id=ship_id,
    )
    if kind == "loan_repayment":
        return
    create_obligation(
        conn,
        event_log,
        sim_time=sim_time,
        obligation_id=f"obl:{kind}:{contract_id}",
        kind=kind,
        payer_id=payer_id,
        payee_id=payee_id,
        amount=int(amount),
        due_kind=due_kind,
        due_ship_id=due_ship_id,
        contract_id=contract_id,
        reason=terms_text or f"Contract {contract_id}",
    )


def _extract_repayment_rate(terms_text: str, existing_rate: float = 1.0) -> float:
    if existing_rate and existing_rate > 1.0:
        return float(existing_rate)
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:%|percent)", terms_text or "", re.IGNORECASE)
    if m:
        pct = float(m.group(1))
        if pct >= 100.0:
            return pct / 100.0
    return 1.0


def _capture_contributors_from_hold(
    conn: sqlite3.Connection,
    hold_account_id: str,
    repayment_rate: float,
) -> list[dict[str, Any]]:
    rows = conn.execute(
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
    return [
        {
            "account_id": str(r["depositor_account_id"]),
            "amount": int(r["total"]),
            "repayment_amount": int(round(int(r["total"]) * repayment_rate)),
        }
        for r in rows
    ]


def _ensure_loan_repayment_obligations(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    contract_row: sqlite3.Row,
    contributors: list[dict[str, Any]],
    repayment_rate: float,
    situation_id: str | None = None,
) -> None:
    """Create one ship_return loan_repayment obligation (and linked debt) per contributor."""
    cid = str(contract_row["id"])
    ship_id = contract_row["contingent_on_ship_id"] or contract_row["subject_id"]
    debtor_account = ship_id or contract_row["counterparty_id"]
    ensure_account(
        conn,
        event_log,
        sim_time=sim_time,
        account_id=debtor_account,
        owner_type="ship" if ship_id else "entity",
        owner_id=debtor_account,
        name=debtor_account,
    )
    interest_pct = round(max(0.0, (repayment_rate - 1.0) * 100.0), 4)
    for idx, c in enumerate(contributors, start=1):
        cred = str(c["account_id"])
        repay = int(c.get("repayment_amount", round(int(c["amount"]) * repayment_rate)))
        if repay <= 0:
            continue
        obl_id = f"obl:loan:{cid}:{cred}"
        if conn.execute("SELECT 1 FROM obligations WHERE id = ?", (obl_id,)).fetchone() is not None:
            continue
        debt_id = f"debt-{cid}-{idx}"
        if conn.execute("SELECT 1 FROM debts WHERE id = ?", (debt_id,)).fetchone() is None:
            event_log.append(
                sim_time=sim_time,
                event_type="debt_created",
                actor_id="system",
                visibility="public",
                payload={
                    "debt_id": debt_id,
                    "debtor_account_id": debtor_account,
                    "creditor_account_id": cred,
                    "amount": repay,
                    "interest_pct": interest_pct,
                    "reason": f"Repayment for {cid}: {contract_row['title']}",
                    "due_at": contract_row["due_at"],
                    "situation_id": situation_id or contract_row["situation_id"],
                    "contract_id": cid,
                },
            )
        due_kind = "ship_return" if ship_id else ("due_date" if contract_row["due_at"] else "manual")
        create_obligation(
            conn,
            event_log,
            sim_time=sim_time,
            obligation_id=obl_id,
            kind="loan_repayment",
            payer_id=debtor_account,
            payee_id=cred,
            amount=repay,
            due_kind=due_kind,
            due_ship_id=ship_id,
            due_at=contract_row["due_at"],
            contract_id=cid,
            reason=f"108 percent repayment for {cid}" if abs(repayment_rate - 1.08) < 1e-6 else f"Repayment for {cid}",
            situation_id=situation_id or contract_row["situation_id"],
            debt_id=debt_id,
        )
        if due_kind == "due_date" and contract_row["due_at"]:
            loan_due_id = f"loan:{obl_id}:due"
            if conn.execute("SELECT 1 FROM due_events WHERE id = ? AND status = 'pending'", (loan_due_id,)).fetchone() is None:
                schedule_due_event(
                    event_log,
                    sim_time=sim_time,
                    due_id=loan_due_id,
                    due_time=str(contract_row["due_at"]),
                    priority=PRIORITY_OBLIGATION,
                    kind="loan_due",
                    payload={"obligation_id": obl_id, "contract_id": cid},
                )


def _has_recent_matching_payment(
    conn: sqlite3.Connection,
    *,
    payer_id: str,
    payee_id: str,
    amount: int,
    sim_time: str,
) -> int | None:
    """Return ledger event_seq if a matching payment to payee_id already posted at or before sim_time."""
    row = conn.execute(
        """
        SELECT le.event_seq
        FROM ledger_entries le
        JOIN ledger_lines l_in ON l_in.entry_id = le.id AND l_in.account_id = ? AND l_in.delta = ?
        JOIN ledger_lines l_out ON l_out.entry_id = le.id AND l_out.delta < 0
        WHERE le.sim_time = ?
          AND (l_out.account_id = ? OR l_out.account_id = ? OR l_out.account_id LIKE 'external:%')
        ORDER BY le.id DESC
        LIMIT 1
        """,
        (payee_id, int(amount), sim_time, payer_id, f"credit:{payer_id}"),
    ).fetchone()
    return int(row["event_seq"]) if row is not None else None


def apply_contract_set(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    contract_id: str,
    status: str,
    parties: list[str] | None = None,
    amount: int | None = None,
    terms_text: str | None = None,
    situation_id: str | None = None,
) -> dict[str, Any]:
    """Unified handler for situation `contract_set` effects.

    Enforces hold deposit verification on signing, auto-refund on cancel, loan repayment
    obligation creation on activation, and derived-only `fulfilled` status.
    """
    existing = conn.execute("SELECT * FROM contracts WHERE id = ?", (contract_id,)).fetchone()
    eff_parties = (
        list(parties)
        if parties is not None
        else (json.loads(existing["parties_json"] or "[]") if existing else [])
    )
    eff_amount = int(amount) if amount is not None else (int(existing["amount"]) if existing else 0)
    eff_terms = terms_text if terms_text is not None else (existing["terms_text"] if existing else "")

    ship_id = existing["contingent_on_ship_id"] if existing else None
    if not ship_id:
        for pid in eff_parties:
            if conn.execute("SELECT 1 FROM ships WHERE id = ?", (pid,)).fetchone():
                ship_id = pid
                break

    hold_acc = (existing["hold_account_id"] if existing and existing["hold_account_id"] else f"hold:{contract_id}")
    has_hold_acc = conn.execute("SELECT 1 FROM accounts WHERE id = ?", (hold_acc,)).fetchone() is not None
    existing_rate = float(existing["repayment_rate"]) if existing else 1.0
    rate = _extract_repayment_rate(eff_terms, existing_rate)
    existing_contribs = json.loads(existing["contributors_json"] or "[]") if existing else []

    # Capture contributors from hold deposits before they are released!
    captured_contribs = _capture_contributors_from_hold(conn, hold_acc, rate) if has_hold_acc else []
    contribs = captured_contribs or existing_contribs

    if status == "cancelled":
        if has_hold_acc:
            refund_hold_account(
                conn,
                event_log,
                sim_time=sim_time,
                hold_account_id=hold_acc,
                actor_id="system",
                reason="contract_cancelled",
            )
        cancel_due_event(event_log, sim_time=sim_time, due_id=f"contract:{contract_id}:expire", reason="contract_cancelled")
        cancel_due_event(event_log, sim_time=sim_time, due_id=f"contract:{contract_id}:decision_pause", reason="contract_cancelled")
        for o in conn.execute(
            "SELECT id FROM obligations WHERE contract_id = ? AND status = 'open'",
            (contract_id,),
        ).fetchall():
            event_log.append(
                sim_time=sim_time,
                event_type="obligation_status_changed",
                actor_id="system",
                visibility="system",
                payload={"obligation_id": o["id"], "status": "cancelled", "reason": "contract_cancelled"},
            )

    if status == "signed" and has_hold_acc:
        expected = sum(int(c["amount"]) for c in contribs) if contribs else eff_amount
        if expected > 0 and account_balance(conn, hold_acc) > 0:
            verify_hold_integrity(conn, hold_acc, expected)

    # Never allow content to set `fulfilled` directly on a monetary contract without a posted payment!
    requested_fulfilled = status == "fulfilled"
    write_status = status
    if requested_fulfilled and eff_amount > 0:
        write_status = "active" if (existing is None or existing["status"] not in ("fulfilled",)) else existing["status"]

    payload_cs: dict[str, Any] = {
        "contract_id": contract_id,
        "status": write_status,
    }
    if situation_id is not None:
        payload_cs["situation_id"] = situation_id
    if parties is not None:
        payload_cs["parties"] = eff_parties
    if ship_id is not None:
        payload_cs["subject_id"] = ship_id
        payload_cs["contingent_on_ship_id"] = ship_id
    if amount is not None:
        payload_cs["amount"] = eff_amount
    if terms_text is not None:
        payload_cs["terms_text"] = eff_terms
    if rate > 1.0:
        payload_cs["repayment_rate"] = rate
        payload_cs["interest_pct"] = round((rate - 1.0) * 100.0, 4)

    event_log.append(
        sim_time=sim_time,
        event_type="contract_upserted",
        actor_id="system",
        visibility="public",
        payload=payload_cs,
    )
    if contribs:
        event_log.append(
            sim_time=sim_time,
            event_type="contract_contributors_recorded",
            actor_id="system",
            visibility="system",
            payload={"contract_id": contract_id, "contributors": contribs},
        )

    if write_status in ("signed", "active", "breached", "cancelled"):
        cancel_due_event(event_log, sim_time=sim_time, due_id=f"contract:{contract_id}:expire", reason=f"contract_{write_status}")
        cancel_due_event(event_log, sim_time=sim_time, due_id=f"contract:{contract_id}:decision_pause", reason=f"contract_{write_status}")

    c_row = conn.execute("SELECT * FROM contracts WHERE id = ?", (contract_id,)).fetchone()
    assert c_row is not None

    if write_status in ("signed", "active") and eff_amount > 0:
        kind, payer_id, payee_id, due_kind, due_ship_id = _infer_contract_parties_and_kind(
            conn,
            contract_id=contract_id,
            parties=eff_parties,
            terms_text=eff_terms,
            contract_type=c_row["contract_type"],
            ship_id=ship_id,
        )
        if kind == "loan_repayment" and contribs:
            if write_status == "active":
                _ensure_loan_repayment_obligations(
                    conn,
                    event_log,
                    sim_time=sim_time,
                    contract_row=c_row,
                    contributors=contribs,
                    repayment_rate=rate,
                    situation_id=situation_id,
                )
        elif kind != "berth_wage":
            oid = create_obligation(
                conn,
                event_log,
                sim_time=sim_time,
                obligation_id=f"obl:{kind}:{contract_id}",
                kind=kind,
                payer_id=payer_id,
                payee_id=payee_id,
                amount=eff_amount,
                due_kind=due_kind,
                due_ship_id=due_ship_id,
                contract_id=contract_id,
                reason=eff_terms or f"Contract {contract_id}",
                situation_id=situation_id,
            )
            if requested_fulfilled:
                seq = _has_recent_matching_payment(
                    conn, payer_id=payer_id, payee_id=payee_id, amount=eff_amount, sim_time=sim_time
                )
                if seq is not None:
                    obl_now = conn.execute("SELECT status, paid_amount, amount FROM obligations WHERE id = ?", (oid,)).fetchone()
                    if obl_now is not None and obl_now["status"] == "open":
                        rem = int(obl_now["amount"]) - int(obl_now["paid_amount"])
                        if rem > 0:
                            event_log.append(
                                sim_time=sim_time,
                                event_type="obligation_paid",
                                actor_id="system",
                                visibility="system",
                                payload={
                                    "obligation_id": oid,
                                    "amount": rem,
                                    "ledger_event_seq": seq,
                                    "actual_payee_id": payee_id,
                                },
                            )
                maybe_derive_contract_fulfilled(conn, event_log, sim_time=sim_time, contract_id=contract_id)
        else:
            # Berth contract: link any open berth_wage obligation on this ship+payee to this contract_id
            obl_b = conn.execute(
                "SELECT id FROM obligations WHERE kind = 'berth_wage' AND due_ship_id = ? AND payee_id = ? AND status = 'open' LIMIT 1",
                (ship_id, payee_id),
            ).fetchone()
            if obl_b is None:
                create_obligation(
                    conn,
                    event_log,
                    sim_time=sim_time,
                    obligation_id=f"obl:berth:{contract_id}",
                    kind="berth_wage",
                    payer_id=payer_id,
                    payee_id=payee_id,
                    amount=eff_amount,
                    due_kind="ship_return",
                    due_ship_id=ship_id,
                    contract_id=contract_id,
                    reason=eff_terms or f"Berth wage {contract_id}",
                    situation_id=situation_id,
                )

    elif write_status == "breached":
        affected_payees: set[str] = set()
        for o in conn.execute(
            "SELECT id, debt_id, payee_id FROM obligations WHERE contract_id = ? AND status = 'open'",
            (contract_id,),
        ).fetchall():
            affected_payees.add(str(o["payee_id"]))
            cancel_due_event(event_log, sim_time=sim_time, due_id=f"loan:{o['id']}:due", reason="contract_breached")
            event_log.append(
                sim_time=sim_time,
                event_type="obligation_status_changed",
                actor_id="system",
                visibility="system",
                payload={"obligation_id": o["id"], "status": "defaulted", "reason": "contract_breached"},
            )
            if o["debt_id"]:
                event_log.append(
                    sim_time=sim_time,
                    event_type="debt_defaulted",
                    actor_id="system",
                    visibility="public",
                    payload={"debt_id": o["debt_id"], "reason": "contract_breached"},
                )
        # Also mark aliased contracts breached (e.g., silence clause / crew tab)
        for alias_cid in _aliased_contract_ids(conn, c_row):
            if alias_cid != contract_id:
                for ao in conn.execute(
                    "SELECT id, debt_id, payee_id FROM obligations WHERE contract_id = ? AND status = 'open'",
                    (alias_cid,),
                ).fetchall():
                    affected_payees.add(str(ao["payee_id"]))
                    event_log.append(
                        sim_time=sim_time,
                        event_type="obligation_status_changed",
                        actor_id="system",
                        visibility="system",
                        payload={"obligation_id": ao["id"], "status": "defaulted", "reason": "contract_breached"},
                    )
                    if ao["debt_id"]:
                        event_log.append(
                            sim_time=sim_time,
                            event_type="debt_defaulted",
                            actor_id="system",
                            visibility="public",
                            payload={"debt_id": ao["debt_id"], "reason": "contract_breached"},
                        )
                ar = conn.execute("SELECT status FROM contracts WHERE id = ?", (alias_cid,)).fetchone()
                if ar is not None and ar["status"] in ("signed", "active"):
                    event_log.append(
                        sim_time=sim_time,
                        event_type="contract_ended",
                        actor_id="system",
                        visibility="public",
                        payload={"contract_id": alias_cid, "status": "breached", "reason": "contract_breached"},
                    )
        for pid in sorted(affected_payees):
            finalize_estate_if_closed(conn, event_log, sim_time=sim_time, person_id=pid)

    elif write_status == "cancelled":
        affected_payees_c: set[str] = set()
        for o in conn.execute(
            "SELECT id, payee_id FROM obligations WHERE contract_id = ? AND status = 'open'",
            (contract_id,),
        ).fetchall():
            affected_payees_c.add(str(o["payee_id"]))
            cancel_due_event(event_log, sim_time=sim_time, due_id=f"loan:{o['id']}:due", reason="contract_cancelled")
            event_log.append(
                sim_time=sim_time,
                event_type="obligation_status_changed",
                actor_id="system",
                visibility="system",
                payload={"obligation_id": o["id"], "status": "cancelled", "reason": "contract_cancelled"},
            )
        for alias_cid in _aliased_contract_ids(conn, c_row):
            if alias_cid != contract_id:
                for ao in conn.execute(
                    "SELECT id, payee_id FROM obligations WHERE contract_id = ? AND status = 'open'",
                    (alias_cid,),
                ).fetchall():
                    affected_payees_c.add(str(ao["payee_id"]))
                    event_log.append(
                        sim_time=sim_time,
                        event_type="obligation_status_changed",
                        actor_id="system",
                        visibility="system",
                        payload={"obligation_id": ao["id"], "status": "cancelled", "reason": "contract_cancelled"},
                    )
                ar = conn.execute("SELECT status FROM contracts WHERE id = ?", (alias_cid,)).fetchone()
                if ar is not None and ar["status"] in ("offered", "signed", "active"):
                    event_log.append(
                        sim_time=sim_time,
                        event_type="contract_ended",
                        actor_id="system",
                        visibility="public",
                        payload={"contract_id": alias_cid, "status": "cancelled", "reason": "contract_cancelled"},
                    )
        for pid in sorted(affected_payees_c):
            finalize_estate_if_closed(conn, event_log, sim_time=sim_time, person_id=pid)

    return dict(conn.execute("SELECT * FROM contracts WHERE id = ?", (contract_id,)).fetchone())


# ---------- Holds & Contracts (Offer / Sign / Cancel / Refund) ----------


def refund_hold_account(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    hold_account_id: str,
    actor_id: str = "system",
    reason: str = "cancelled",
    location_id: str | None = None,
    direct_to_dying_id: str | None = None,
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
            orig_acc = str(dr["depositor_account_id"])
            if direct_to_dying_id and orig_acc == direct_to_dying_id:
                dest_acc = orig_acc
            else:
                dest_acc, _ = resolve_receivable_destination(
                    conn, event_log, sim_time=sim_time, original_payee_id=orig_acc
                )
            lines.append({"account_id": dest_acc, "delta": amt})
            remaining -= amt

    if remaining != 0:
        return 0

    post_balanced_ledger(
        conn,
        event_log,
        sim_time=sim_time,
        entry_type="contract_refund",
        description=f"Refund held funds from {hold_account_id} ({reason})",
        lines=lines,
        actor_id=actor_id,
        location_id=location_id,
        visibility="public",
        route_dead_payees=True,
    )
    event_log.append(
        sim_time=sim_time,
        event_type="hold_deposits_cleared",
        actor_id="system",
        visibility="system",
        payload={"hold_account_id": hold_account_id},
    )
    for line in lines[1:]:
        dest_id = str(line["account_id"])
        if dest_id != direct_to_dying_id:
            settle_credit_line_from_cash(
                conn,
                event_log,
                sim_time=sim_time,
                account_id=dest_id,
                actor_id="system",
                location_id=location_id,
            )
    return held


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
    """Create an offered contract, validate payee & deadlines, and move promised funds into hold."""
    validate_interest_rate(interest_pct)
    if amount < 0:
        raise RefusalError("Contract amount cannot be negative")
    if due_at is not None and due_at <= sim_time:
        raise RefusalError("Contract deadline has already passed")
    effective_expires = expires_at if expires_at is not None else due_at
    if effective_expires is not None and effective_expires <= sim_time:
        raise RefusalError("Contract deadline has already passed")

    resolved_payee = payee_account_id or counterparty_id
    assert_valid_payee(conn, resolved_payee)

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

    player_meta = conn.execute("SELECT value FROM state_meta WHERE key = 'player_id'").fetchone()
    active_player = str(player_meta["value"]) if player_meta else ""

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
            if c["account_id"] == active_player:
                raise RefusalError(
                    f"Insufficient funds for contract hold: have {bal} scrip, need {c['amount']}"
                )
            if not can_npc_cover_hold_commitment(conn, str(c["account_id"]), c["amount"]):
                raise RefusalError("Insufficient funds for contract hold")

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
        for c in contrib_list:
            cid_acc = str(c["account_id"])
            c_amt = int(c["amount"])
            use_working_credit = (
                cid_acc != active_player
                and account_balance(conn, cid_acc) < c_amt
                and can_npc_cover_hold_commitment(conn, cid_acc, c_amt)
            )
            pay_or_charge(
                conn,
                event_log,
                sim_time=sim_time,
                from_account=cid_acc,
                to_account=hold_account_id,
                amount=c_amt,
                description=f"Hold funds for {contract_id}: {title}",
                entry_type="contract_hold",
                actor_id=proposer_id,
                location_id=location_id,
                allow_default=use_working_credit,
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
            "payee_account_id": resolved_payee,
            "hold_account_id": hold_account_id,
            "subject_id": subject_id,
            "situation_id": situation_id,
            "contingent_on_ship_id": contingent_on_ship_id,
            "amount": total_amount,
            "interest_pct": float(interest_pct),
            "contributors": contrib_list,
            "due_at": due_at,
            "expires_at": effective_expires,
            "condition_text": condition_text,
            "terms_text": terms_text,
            "signed_by": [proposer_id],
            "increment_counter": increment,
        },
    )

    if effective_expires:
        schedule_due_event(
            event_log,
            sim_time=sim_time,
            due_id=f"contract:{contract_id}:expire",
            due_time=effective_expires,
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
    """Sign an offered contract, verify payee & hold integrity, release funds, and post obligations."""
    row = conn.execute("SELECT * FROM contracts WHERE id = ?", (contract_id,)).fetchone()
    if row is None:
        raise RefusalError(f"Unknown contract: {contract_id}")
    if row["status"] != "offered":
        raise RefusalError(f"Contract {contract_id} cannot be signed in state '{row['status']}'")
    if row["expires_at"] and sim_time > row["expires_at"]:
        raise RefusalError(f"Contract {contract_id} offer has expired")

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
    assert_valid_payee(conn, payee_account_id)

    contributors = json.loads(row["contributors_json"] or "[]")
    expected_hold = (
        sum(int(c["amount"]) for c in contributors)
        if contributors
        else (int(row["amount"]) if hold_account_id else 0)
    )
    if hold_account_id and expected_hold > 0:
        verify_hold_integrity(conn, hold_account_id, expected_hold)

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
    cancel_due_event(
        event_log,
        sim_time=sim_time,
        due_id=f"contract:{contract_id}:decision_pause",
        reason="contract_signed",
    )

    if hold_account_id and conn.execute("SELECT 1 FROM accounts WHERE id = ?", (hold_account_id,)).fetchone():
        held = account_balance(conn, hold_account_id)
        if held > 0:
            dest_payee, _ = resolve_receivable_destination(
                conn, event_log, sim_time=sim_time, original_payee_id=payee_account_id
            )
            dest_is_person = conn.execute("SELECT 1 FROM people WHERE id = ?", (dest_payee,)).fetchone() is not None
            dest_label = person_ref_token(dest_payee) if dest_is_person else dest_payee
            post_balanced_ledger(
                conn,
                event_log,
                sim_time=sim_time,
                entry_type="contract_release",
                description=f"Release held funds for {contract_id} to {dest_label}",
                lines=[
                    {"account_id": hold_account_id, "delta": -held},
                    {"account_id": dest_payee, "delta": held},
                ],
                actor_id=signer_id,
                location_id=location_id,
                visibility="public",
                route_dead_payees=True,
            )
            event_log.append(
                sim_time=sim_time,
                event_type="hold_deposits_cleared",
                actor_id="system",
                visibility="system",
                payload={"hold_account_id": hold_account_id},
            )

    event_log.append(
        sim_time=sim_time,
        event_type="contract_activated",
        actor_id=signer_id,
        location_id=location_id,
        visibility="public",
        payload={"contract_id": contract_id},
    )

    c_row = conn.execute("SELECT * FROM contracts WHERE id = ?", (contract_id,)).fetchone()
    assert c_row is not None
    is_loan = (
        float(c_row["interest_pct"]) > 0
        or float(c_row["repayment_rate"]) > 1.0
        or "loan" in (c_row["contract_type"] or "").lower()
        or "loan" in (c_row["title"] or "").lower()
    )
    if is_loan and contributors:
        rate = float(c_row["repayment_rate"]) if float(c_row["repayment_rate"]) > 1.0 else (1.0 + float(c_row["interest_pct"]) / 100.0)
        _ensure_loan_repayment_obligations(
            conn,
            event_log,
            sim_time=sim_time,
            contract_row=c_row,
            contributors=contributors,
            repayment_rate=rate,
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
    direct_to_dying_id: str | None = None,
) -> dict[str, Any]:
    """Cancel an offered contract, refund 100% of held funds, and clear expiry/decision stops."""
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
        direct_to_dying_id=direct_to_dying_id,
    )

    cancel_due_event(
        event_log,
        sim_time=sim_time,
        due_id=f"contract:{contract_id}:expire",
        reason=reason,
    )
    cancel_due_event(
        event_log,
        sim_time=sim_time,
        due_id=f"contract:{contract_id}:decision_pause",
        reason=reason,
    )
    affected_payees: set[str] = set()
    for o in conn.execute(
        "SELECT id, payee_id FROM obligations WHERE contract_id = ? AND status = 'open'",
        (contract_id,),
    ).fetchall():
        affected_payees.add(str(o["payee_id"]))
        cancel_due_event(event_log, sim_time=sim_time, due_id=f"loan:{o['id']}:due", reason=reason)
        event_log.append(
            sim_time=sim_time,
            event_type="obligation_status_changed",
            actor_id="system",
            visibility="system",
            payload={"obligation_id": o["id"], "status": "cancelled", "reason": reason},
        )
    event_log.append(
        sim_time=sim_time,
        event_type="contract_ended",
        actor_id=actor_id,
        location_id=location_id,
        visibility="public",
        payload={"contract_id": contract_id, "status": "cancelled", "reason": reason},
    )
    for pid in sorted(affected_payees):
        if pid != direct_to_dying_id:
            finalize_estate_if_closed(conn, event_log, sim_time=sim_time, person_id=pid)
    return dict(conn.execute("SELECT * FROM contracts WHERE id = ?", (contract_id,)).fetchone())


def cancel_player_contract_offer(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    contract_id: str,
    player_id: str,
    location_id: str | None = None,
) -> dict[str, Any]:
    """Allow the proposer (or depositor) to withdraw an unsigned offered contract and refund funds."""
    row = conn.execute("SELECT * FROM contracts WHERE id = ?", (contract_id,)).fetchone()
    if row is None:
        raise RefusalError("Unknown contract")
    if row["status"] != "offered":
        raise RefusalError(f"Only unsigned offered contracts can be withdrawn (state is '{row['status']}')")
    hold_acc = row["hold_account_id"] or f"hold:{contract_id}"
    is_dep = (
        conn.execute(
            "SELECT 1 FROM hold_deposits WHERE hold_account_id = ? AND depositor_account_id = ? LIMIT 1",
            (hold_acc, player_id),
        ).fetchone()
        is not None
    )
    if row["proposer_id"] != player_id and not is_dep:
        raise RefusalError("Only the proposer may withdraw this unsigned offer")
    return cancel_contract_now(
        conn,
        event_log,
        sim_time=sim_time,
        contract_id=contract_id,
        actor_id=player_id,
        reason="withdrawn_by_proposer",
        location_id=location_id,
    )


def handle_contract_expiry(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    due_time: str,
    contract_id: str,
) -> None:
    """Expire an unsigned offered contract at its deadline and refund held funds."""
    row = conn.execute("SELECT status FROM contracts WHERE id = ?", (contract_id,)).fetchone()
    if row and row["status"] == "offered":
        cancel_contract_now(
            conn,
            event_log,
            sim_time=due_time,
            contract_id=contract_id,
            actor_id="system",
            reason="offer_expired",
        )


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


# ---------- Single-Slot Ship Berths ----------


def check_berth_conflict(
    conn: sqlite3.Connection,
    ship_id: str,
    person_id: str,
) -> None:
    """Refuse booking person_id onto ship_id if they already hold an active berth or crew slot on another ship."""
    person = conn.execute("SELECT name, status, ship_id FROM people WHERE id = ?", (person_id,)).fetchone()
    if person is None or person["status"] != "alive":
        raise RefusalError(f"{person_id} is not alive and cannot book a berth")
    if person["ship_id"] is not None and person["ship_id"] != ship_id:
        other = conn.execute("SELECT name FROM ships WHERE id = ?", (person["ship_id"],)).fetchone()
        other_name = other["name"] if other else person["ship_id"]
        raise RefusalError(f"{person['name']} is currently underway aboard {other_name} and cannot take another berth")

    other_berth = conn.execute(
        """
        SELECT id, title, subject_id
        FROM jobs
        WHERE job_kind = 'berth' AND status = 'active' AND holder_id = ?
          AND COALESCE(subject_id, '') != ?
        LIMIT 1
        """,
        (person_id, ship_id),
    ).fetchone()
    if other_berth is not None:
        other_ship = (
            conn.execute("SELECT name FROM ships WHERE id = ?", (other_berth["subject_id"],)).fetchone()
            if other_berth["subject_id"]
            else None
        )
        other_label = other_ship["name"] if other_ship else (other_berth["subject_id"] or other_berth["title"])
        raise RefusalError(
            f"{person['name']} already holds an active berth on {other_label} ({other_berth['id']}); quit that berth first"
        )

    for sh in conn.execute(
        "SELECT id, name, crew_ids_json FROM ships WHERE id != ? AND status != 'lost'",
        (ship_id,),
    ).fetchall():
        crew_ids = json.loads(sh["crew_ids_json"] or "[]")
        if person_id in crew_ids:
            raise RefusalError(
                f"{person['name']} is already assigned to the crew of {sh['name']} and cannot serve on two ships at once"
            )



# Ship/berth/voyage transitions now live in methuselah.transitions.

def settle_voyage_arrival(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    ship_id: str,
    condition: str = "nominal",
    eligible_crew: set[str] | None = None,
) -> None:
    """Settle ship_return obligations, ship debts, and completed berth jobs on a real arrival."""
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

    # 1. Gather all open voyage-contingent obligations for this ship, checking outbound manifest for berth wages!
    raw_due_obligations = conn.execute(
        """
        SELECT * FROM obligations
        WHERE status = 'open' AND payer_id = ? AND due_kind = 'ship_return' AND due_ship_id = ?
        ORDER BY created_event_seq ASC
        """,
        (ship_id, ship_id),
    ).fetchall()
    due_obligations: list[sqlite3.Row] = []
    for o in raw_due_obligations:
        if o["kind"] == "berth_wage" and eligible_crew is not None and o["payee_id"] not in eligible_crew:
            event_log.append(
                sim_time=sim_time,
                event_type="obligation_status_changed",
                actor_id="system",
                visibility="system",
                payload={"obligation_id": o["id"], "status": "cancelled", "reason": "not_on_outbound_manifest"},
            )
            if o["contract_id"]:
                c_unb = conn.execute("SELECT status FROM contracts WHERE id = ?", (o["contract_id"],)).fetchone()
                if c_unb is not None and c_unb["status"] in ("offered", "signed", "active"):
                    event_log.append(
                        sim_time=sim_time,
                        event_type="contract_ended",
                        actor_id="system",
                        visibility="public",
                        payload={"contract_id": o["contract_id"], "status": "cancelled", "reason": "not_on_outbound_manifest"},
                    )
            continue
        due_obligations.append(o)
    covered_debt_ids = {o["debt_id"] for o in due_obligations if o["debt_id"]}
    covered_berth_jobs = {o["job_id"] for o in due_obligations if o["job_id"]}
    covered_berth_holders = {o["payee_id"] for o in due_obligations if o["kind"] == "berth_wage"}

    # 2. Any open ship debts not already represented in due_obligations (e.g., credit-line shortfalls)
    extra_debts = [
        d
        for d in conn.execute(
            "SELECT * FROM debts WHERE status = 'open' AND debtor_account_id = ? ORDER BY created_event_seq ASC",
            (ship_id,),
        ).fetchall()
        if d["id"] not in covered_debt_ids
    ]

    # 3. Active berth jobs on this ship (verify outbound manifest before paying wages!)
    active_berth_jobs = conn.execute(
        """
        SELECT * FROM jobs
        WHERE status = 'active' AND job_kind = 'berth' AND subject_id = ? AND holder_id IS NOT NULL
        ORDER BY created_event_seq ASC
        """,
        (ship_id,),
    ).fetchall()
    uncovered_berth_jobs = [
        j
        for j in active_berth_jobs
        if j["id"] not in covered_berth_jobs
        and j["holder_id"] not in covered_berth_holders
        and (eligible_crew is None or j["holder_id"] in eligible_crew)
    ]

    # 4. Bring in cargo proceeds covering actual voyage obligations & ship debts when nominal
    total_due = (
        sum(max(0, int(o["amount"]) - int(o["paid_amount"])) for o in due_obligations)
        + sum(max(0, int(d["remaining"])) for d in extra_debts)
        + sum(max(0, int(j["pay"])) for j in uncovered_berth_jobs)
    )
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
            pay_or_charge(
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

    # 5. Pay due obligations (automatically routes dead payees through estate and derives contract fulfilled!)
    if condition == "nominal":
        for obl in due_obligations:
            rem = int(obl["amount"]) - int(obl["paid_amount"])
            if rem <= 0 or account_balance(conn, ship_id) < rem:
                continue
            pay_obligation(
                conn,
                event_log,
                sim_time=sim_time,
                obligation_id=obl["id"],
                actor_id="system",
            )

        # 6. Pay extra open ship debts (e.g., pre-voyage credit shortfall or legacy debt)
        touched_contracts: set[str] = set()
        for debt in extra_debts:
            amt = int(debt["remaining"])
            if amt <= 0 or account_balance(conn, ship_id) < amt:
                continue
            settle_estate_receivable(
                conn,
                event_log,
                sim_time=sim_time,
                from_account=ship_id,
                original_payee_id=debt["creditor_account_id"],
                amount=amt,
                description=f"Repayment from {ship_id} cargo: {debt['reason']}",
                entry_type="loan_repayment",
                actor_id="system",
                debt_id=debt["id"],
            )
            if debt["contract_id"]:
                touched_contracts.add(str(debt["contract_id"]))
        for cid in sorted(touched_contracts):
            # Derive fulfilled if all debts on that contract are now paid
            open_n = conn.execute(
                "SELECT COUNT(*) AS n FROM debts WHERE contract_id = ? AND status = 'open'",
                (cid,),
            ).fetchone()["n"]
            c_row = conn.execute("SELECT status FROM contracts WHERE id = ?", (cid,)).fetchone()
            if int(open_n) == 0 and c_row is not None and c_row["status"] in ("signed", "active"):
                event_log.append(
                    sim_time=sim_time,
                    event_type="contract_ended",
                    actor_id="system",
                    visibility="public",
                    payload={"contract_id": cid, "status": "fulfilled", "reason": "payment_posted"},
                )

        # 7. Pay any uncovered active berth jobs (safety fallback if booked without an obligation)
        for bj in uncovered_berth_jobs:
            wage = int(bj["pay"])
            if wage > 0 and account_balance(conn, ship_id) >= wage:
                settle_estate_receivable(
                    conn,
                    event_log,
                    sim_time=sim_time,
                    from_account=ship_id,
                    original_payee_id=bj["holder_id"],
                    amount=wage,
                    description=f"Voyage berth wages for {bj['title']}",
                    entry_type="wages",
                    actor_id=ship_id,
                )

    # 8. Complete active berth jobs and remove temporary berth crew from the ship so they aren't carried out again!
    from methuselah.transitions import remove_ship_crew

    for bj in active_berth_jobs:
        holder_id = bj["holder_id"]
        was_manifested = eligible_crew is None or holder_id in eligible_crew
        wage = int(bj["pay"]) if (condition == "nominal" and was_manifested) else 0
        event_log.append(
            sim_time=sim_time,
            event_type="job_worked",
            actor_id=holder_id,
            visibility="public",
            payload={
                "job_id": bj["id"],
                "hours": int(bj["duration_hours"]) if was_manifested else 0,
                "pay": wage,
                "complete_job": True,
            },
        )
        remove_ship_crew(
            conn,
            event_log,
            sim_time=sim_time,
            ship_id=ship_id,
            person_id=str(holder_id),
            actor_id="system",
            reason="voyage_completed",
        )
        event_log.append(
            sim_time=sim_time,
            event_type="person_job_changed",
            actor_id=holder_id,
            visibility="public",
            payload={"person_id": holder_id, "title": None, "place_id": None, "pay": 0},
        )


def settle_ship_return_contracts(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    ship_id: str,
    condition: str = "nominal",
) -> None:
    """Backward-compatible alias delegating to the unified voyage settlement path."""
    settle_voyage_arrival(conn, event_log, sim_time=sim_time, ship_id=ship_id, condition=condition)


def breach_ship_loss_contracts(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    ship_id: str,
) -> None:
    """Record losses, default obligations/debts, breach active contracts, and refund unsigned offers on ship loss."""
    cancel_offered_ship_contracts(conn, event_log, sim_time=sim_time, ship_id=ship_id, reason="ship_lost")
    affected_payees: set[str] = set()

    for o in conn.execute(
        """
        SELECT id, debt_id, payee_id FROM obligations
        WHERE status = 'open' AND (due_ship_id = ? OR payer_id = ?)
        ORDER BY created_event_seq ASC
        """,
        (ship_id, ship_id),
    ).fetchall():
        affected_payees.add(str(o["payee_id"]))
        event_log.append(
            sim_time=sim_time,
            event_type="obligation_status_changed",
            actor_id="system",
            visibility="system",
            payload={"obligation_id": o["id"], "status": "defaulted", "reason": "ship_lost"},
        )
        if o["debt_id"]:
            event_log.append(
                sim_time=sim_time,
                event_type="debt_defaulted",
                actor_id="system",
                visibility="public",
                payload={"debt_id": o["debt_id"], "reason": "ship_lost"},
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
            "SELECT id, creditor_account_id FROM debts WHERE contract_id = ? AND status = 'open' ORDER BY created_event_seq ASC",
            (row["id"],),
        ).fetchall()
        for d in debts:
            affected_payees.add(str(d["creditor_account_id"]))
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
        "SELECT id, creditor_account_id FROM debts WHERE debtor_account_id = ? AND status = 'open' ORDER BY created_event_seq ASC",
        (ship_id,),
    ).fetchall()
    for d in other_debts:
        affected_payees.add(str(d["creditor_account_id"]))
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

    # Finding 8: Re-evaluate any deceased/missing creditor whose pending receivable just defaulted.
    for pid in sorted(affected_payees):
        finalize_estate_if_closed(conn, event_log, sim_time=sim_time, person_id=pid)


# Person death/missing/player-switch transitions now live in methuselah.transitions.

# ---------- Integrity Verification ----------


def verify_obligations(conn: sqlite3.Connection) -> list[str]:
    """Verify obligation, hold, berth, employer, and debt/obligation/contract agreement invariants."""
    errors: list[str] = []
    # 1. Every hold:* account balance must equal recorded hold_deposits sum (except estate holds which are direct transfers)
    for acc in conn.execute("SELECT id, balance FROM accounts WHERE id LIKE 'hold:%'").fetchall():
        aid = str(acc["id"])
        if aid.startswith("hold:estate-"):
            continue
        dep_sum = int(
            conn.execute(
                "SELECT COALESCE(SUM(amount), 0) AS s FROM hold_deposits WHERE hold_account_id = ?",
                (aid,),
            ).fetchone()["s"]
        )
        if int(acc["balance"]) != dep_sum:
            errors.append(f"Hold account {aid} balance ({acc['balance']}) != recorded deposits ({dep_sum})")

    # 2. No paid obligation may have paid_amount < amount
    for obl in conn.execute("SELECT id, amount, paid_amount FROM obligations WHERE status = 'paid' AND paid_amount < amount").fetchall():
        errors.append(f"Obligation {obl['id']} marked paid with paid_amount={obl['paid_amount']} < amount={obl['amount']}")

    # 3. Debt <-> Obligation agreement
    for obl in conn.execute("SELECT * FROM obligations WHERE debt_id IS NOT NULL").fetchall():
        debt = conn.execute("SELECT * FROM debts WHERE id = ?", (obl["debt_id"],)).fetchone()
        if debt is None:
            errors.append(f"Obligation {obl['id']} references missing debt {obl['debt_id']}")
            continue
        expected_rem = max(0, int(obl["amount"]) - int(obl["paid_amount"]))
        if int(debt["remaining"]) != expected_rem:
            errors.append(
                f"Obligation {obl['id']} remaining ({expected_rem}) disagrees with debt {debt['id']} remaining ({debt['remaining']})"
            )
        if obl["status"] in ("open", "paid", "defaulted") and debt["status"] != obl["status"]:
            errors.append(
                f"Obligation {obl['id']} status ({obl['status']}) disagrees with debt {debt['id']} status ({debt['status']})"
            )
        if obl["status"] == "cancelled" and debt["status"] == "open":
            errors.append(f"Cancelled obligation {obl['id']} still has open debt {debt['id']}")

    # 4. Obligation / Debt <-> Contract agreement
    for c in conn.execute("SELECT * FROM contracts ORDER BY id ASC").fetchall():
        cid = str(c["id"])
        c_status = str(c["status"])
        c_amt = int(c["amount"] or 0)
        obls = conn.execute(
            "SELECT * FROM obligations WHERE contract_id = ? AND status != 'cancelled'",
            (cid,),
        ).fetchall()
        debts = conn.execute(
            "SELECT * FROM debts WHERE contract_id = ?",
            (cid,),
        ).fetchall()
        if obls:
            all_paid = all(o["status"] == "paid" for o in obls)
            any_defaulted = any(o["status"] == "defaulted" for o in obls)
            any_open = any(o["status"] == "open" for o in obls)
            total_paid = sum(int(o["paid_amount"]) for o in obls)
            open_debts = [d for d in debts if d["status"] == "open"]
            if all_paid and not open_debts and total_paid >= c_amt and c_status in ("signed", "active"):
                errors.append(
                    f"Contract {cid} is still '{c_status}' although all obligations ({len(obls)}) are paid"
                )
            if c_status == "fulfilled" and c_amt > 0:
                if any_open or any_defaulted or open_debts or total_paid < c_amt:
                    errors.append(
                        f"Contract {cid} is 'fulfilled' but obligations/debts are not fully paid "
                        f"(paid={total_paid}/{c_amt}, open_obls={any_open}, defaulted={any_defaulted}, open_debts={len(open_debts)})"
                    )
            if any_defaulted and c_status in ("signed", "active", "fulfilled"):
                errors.append(
                    f"Contract {cid} is '{c_status}' despite defaulted obligation(s)"
                )
        elif debts:
            all_debts_paid = all(d["status"] == "paid" for d in debts)
            any_debt_defaulted = any(d["status"] == "defaulted" for d in debts)
            any_debt_open = any(d["status"] == "open" for d in debts)
            if all_debts_paid and c_amt > 0 and c_status in ("signed", "active"):
                errors.append(
                    f"Contract {cid} is still '{c_status}' although all linked debts are paid"
                )
            if c_status == "fulfilled" and (any_debt_open or any_debt_defaulted):
                errors.append(
                    f"Contract {cid} is 'fulfilled' despite open or defaulted linked debts"
                )
            if any_debt_defaulted and c_status in ("signed", "active", "fulfilled"):
                errors.append(
                    f"Contract {cid} is '{c_status}' despite defaulted linked debt(s)"
                )

    # 5. Nobody dead or missing holds ANY live job, berth, ship assignment, crew slot, offer, proposal, or schedule tick
    for j in conn.execute(
        """
        SELECT j.id, j.holder_id, j.job_kind
        FROM jobs j
        JOIN people p ON p.id = j.holder_id
        WHERE j.status = 'active' AND p.status != 'alive'
        """
    ).fetchall():
        errors.append(f"Non-living person {j['holder_id']} still holds active {j['job_kind']} job {j['id']}")

    for dup_holder in conn.execute(
        """
        SELECT holder_id, COUNT(*) AS n
        FROM jobs
        WHERE status = 'active' AND job_kind = 'berth' AND holder_id IS NOT NULL
        GROUP BY holder_id
        HAVING COUNT(*) > 1
        """
    ).fetchall():
        errors.append(f"Person {dup_holder['holder_id']} holds {dup_holder['n']} simultaneous active berth jobs")

    # Dead/missing people cannot hold pending proposals or unsigned offered contracts
    for pr in conn.execute(
        """
        SELECT pr.id, pr.proposer_id, p.status
        FROM proposals pr
        JOIN people p ON p.id = pr.proposer_id
        WHERE pr.status = 'pending' AND p.status != 'alive'
        """
    ).fetchall():
        errors.append(f"Non-living person {pr['proposer_id']} ({pr['status']}) still holds pending proposal {pr['id']}")

    for c_off in conn.execute(
        "SELECT id, proposer_id, counterparty_id, parties_json FROM contracts WHERE status = 'offered'"
    ).fetchall():
        party_ids = set(json.loads(c_off["parties_json"] or "[]"))
        if c_off["proposer_id"]:
            party_ids.add(str(c_off["proposer_id"]))
        if c_off["counterparty_id"]:
            party_ids.add(str(c_off["counterparty_id"]))
        for pid in sorted(party_ids):
            pr = conn.execute("SELECT status FROM people WHERE id = ?", (pid,)).fetchone()
            if pr is not None and pr["status"] != "alive":
                errors.append(
                    f"Unsigned offered contract {c_off['id']} still references non-living party {pid} ({pr['status']})"
                )

    # 6. No open or active job may belong to a deceased/missing employer (except an active berth on an underway ship)
    for ej in conn.execute(
        """
        SELECT j.id, j.employer_id, j.job_kind, j.status, j.subject_id
        FROM jobs j
        JOIN people p ON p.id = j.employer_id
        WHERE j.status IN ('open', 'active') AND p.status != 'alive'
        """
    ).fetchall():
        if ej["job_kind"] == "berth" and ej["status"] == "active" and ej["subject_id"]:
            sh = conn.execute("SELECT status FROM ships WHERE id = ?", (ej["subject_id"],)).fetchone()
            if sh is not None and sh["status"] in ("departed", "in_transit", "underway"):
                continue
        errors.append(f"Job {ej['id']} remains {ej['status']} for non-living employer {ej['employer_id']}")

    # 7. Crew lists, ship_id, and ship status agreement (Twelfth additions part 3)
    ships_by_id: dict[str, sqlite3.Row] = {
        str(sh["id"]): sh
        for sh in conn.execute("SELECT * FROM ships ORDER BY id ASC").fetchall()
    }
    seen_crew_ship: dict[str, str] = {}
    for sid, sh in ships_by_id.items():
        sh_status = str(sh["status"])
        crew_ids = json.loads(sh["crew_ids_json"] or "[]")
        manifest_ids = json.loads(sh["outbound_manifest_json"] or "[]")
        if sh_status in ("grounded", "lost"):
            if crew_ids:
                errors.append(f"{sh_status.capitalize()} ship {sid} still has crew listed: {crew_ids}")
            open_berths = conn.execute(
                "SELECT id FROM jobs WHERE job_kind = 'berth' AND subject_id = ? AND status IN ('open', 'active')",
                (sid,),
            ).fetchall()
            if open_berths:
                errors.append(
                    f"{sh_status.capitalize()} ship {sid} still has open/active berth jobs: {[r['id'] for r in open_berths]}"
                )
        for pid in crew_ids:
            p_row = conn.execute("SELECT status FROM people WHERE id = ?", (pid,)).fetchone()
            if p_row is None or p_row["status"] != "alive":
                errors.append(f"Non-living person {pid} is still listed on crew of ship {sid}")
                continue
            if pid in seen_crew_ship and seen_crew_ship[pid] != sid:
                errors.append(
                    f"Person {pid} is listed on crew of both {seen_crew_ship[pid]} and {sid}"
                )
            else:
                seen_crew_ship[pid] = sid
        if sh_status in ("departed", "in_transit", "underway"):
            for pid in manifest_ids:
                p_row = conn.execute("SELECT status, ship_id, location_id FROM people WHERE id = ?", (pid,)).fetchone()
                if p_row is not None and p_row["status"] == "alive":
                    if p_row["ship_id"] != sid or p_row["location_id"] != f"ship:{sid}":
                        errors.append(
                            f"Manifest crew member {pid} on underway ship {sid} has ship_id={p_row['ship_id']!r}, location_id={p_row['location_id']!r}"
                        )

    for p_row in conn.execute("SELECT id, status, ship_id, location_id, is_player FROM people ORDER BY id ASC").fetchall():
        pid = str(p_row["id"])
        p_status = str(p_row["status"])
        p_ship = p_row["ship_id"]
        p_loc = str(p_row["location_id"] or "")
        if p_status != "alive" and p_ship is not None:
            errors.append(f"Non-living person {pid} ({p_status}) still has ship_id={p_ship!r}")
        if p_ship is not None:
            sh = ships_by_id.get(str(p_ship))
            if sh is None:
                errors.append(f"Person {pid} references unknown ship_id={p_ship!r}")
            else:
                if sh["status"] not in ("departed", "in_transit", "underway"):
                    errors.append(
                        f"Person {pid} has ship_id={p_ship!r} although ship status is {sh['status']!r}"
                    )
                if p_loc != f"ship:{p_ship}":
                    errors.append(
                        f"Person {pid} aboard ship {p_ship} has mismatched location_id={p_loc!r}"
                    )
                if p_status == "alive" and pid not in json.loads(sh["crew_ids_json"] or "[]"):
                    errors.append(f"Person {pid} is aboard ship {p_ship} but missing from its crew_ids_json")
        elif p_status == "alive" and p_loc.startswith("ship:"):
            errors.append(f"Living person {pid} has location_id={p_loc!r} while ship_id is NULL")

    # 8. Every open obligation has a live path to being paid, defaulted, or expired
    current_time = get_meta(conn, "current_time") or ""
    for obl in conn.execute("SELECT * FROM obligations WHERE status = 'open' ORDER BY id ASC").fetchall():
        if obl["due_at"] and current_time and str(obl["due_at"]) < current_time:
            errors.append(
                f"Open obligation {obl['id']} is past its due_at={obl['due_at']} (now={current_time})"
            )
        if obl["due_kind"] == "due_date" and obl["due_at"]:
            loan_due_id = f"loan:{obl['id']}:due"
            if conn.execute("SELECT 1 FROM due_events WHERE id = ? AND status = 'pending'", (loan_due_id,)).fetchone() is None:
                errors.append(
                    f"Open due-date obligation {obl['id']} is missing pending due event {loan_due_id}"
                )
        if obl["due_kind"] == "ship_return" and obl["due_ship_id"]:
            sh = ships_by_id.get(str(obl["due_ship_id"]))
            if sh is None or sh["status"] in ("lost", "grounded"):
                sh_st = sh["status"] if sh is not None else "missing"
                errors.append(
                    f"Open ship_return obligation {obl['id']} depends on {sh_st} ship {obl['due_ship_id']}"
                )
        payer_p = conn.execute("SELECT status FROM people WHERE id = ?", (obl["payer_id"],)).fetchone()
        if payer_p is not None and payer_p["status"] != "alive":
            has_rec = (
                conn.execute(
                    "SELECT 1 FROM obligations WHERE status = 'open' AND payee_id = ? LIMIT 1",
                    (obl["payer_id"],),
                ).fetchone()
                is not None
            )
            if not has_rec:
                errors.append(
                    f"Open obligation {obl['id']} is owed by non-living {obl['payer_id']} with no open receivables"
                )
        self_owed_chk, _ = _is_obligation_self_owed_for_merger(
            conn, payer_id=str(obl["payer_id"]), payee_id=str(obl["payee_id"]), sim_time=current_time
        )
        if self_owed_chk:
            errors.append(
                f"Open obligation {obl['id']} is self-owed by {obl['payer_id']} (payee={obl['payee_id']}) and must be settled by merger"
            )

    # Check unlinked open debts for self-owed merger invariant
    for d in conn.execute(
        """
        SELECT d.* FROM debts d
        WHERE d.status = 'open'
          AND NOT EXISTS (SELECT 1 FROM obligations o WHERE o.debt_id = d.id AND o.status = 'open')
        ORDER BY d.id ASC
        """
    ).fetchall():
        self_owed_d, _ = _is_obligation_self_owed_for_merger(
            conn,
            payer_id=str(d["debtor_account_id"]),
            payee_id=str(d["creditor_account_id"]),
            sim_time=current_time,
        )
        if self_owed_d:
            errors.append(
                f"Open debt {d['id']} is self-owed by {d['debtor_account_id']} (creditor={d['creditor_account_id']}) and must be settled by merger"
            )

    # 9. Dead/missing accounts must be empty once their last receivable closes, with no open debts or dead credit lines left
    for dp in conn.execute("SELECT id, status FROM people WHERE status != 'alive' ORDER BY id ASC").fetchall():
        dpid = str(dp["id"])
        has_rec = (
            conn.execute(
                "SELECT 1 FROM obligations WHERE status = 'open' AND payee_id = ? LIMIT 1",
                (dpid,),
            ).fetchone()
            is not None
        )
        if not has_rec:
            acc = conn.execute("SELECT balance FROM accounts WHERE id = ?", (dpid,)).fetchone()
            if acc is not None and int(acc["balance"]) != 0:
                errors.append(
                    f"Non-living person {dpid} ({dp['status']}) still holds balance={acc['balance']} with no open receivables"
                )
            credit_acc = conn.execute("SELECT balance FROM accounts WHERE id = ?", (f"credit:{dpid}",)).fetchone()
            if credit_acc is not None and int(credit_acc["balance"]) != 0:
                errors.append(
                    f"Non-living person {dpid} ({dp['status']}) still has non-zero credit:{dpid} balance={credit_acc['balance']}"
                )
            open_d = conn.execute(
                "SELECT id FROM debts WHERE debtor_account_id = ? AND status = 'open'",
                (dpid,),
            ).fetchall()
            if open_d:
                errors.append(
                    f"Non-living person {dpid} ({dp['status']}) still has open debt(s) {[r['id'] for r in open_d]} with no open receivables"
                )

    # 10. Active player liveness and non-stranded progress invariant (Twelfth additions part 3)
    player_id = get_meta(conn, "player_id")
    if player_id:
        pl = conn.execute("SELECT id, status, ship_id, location_id FROM people WHERE id = ?", (player_id,)).fetchone()
        if pl is None or pl["status"] != "alive":
            errors.append(f"Active player {player_id!r} is missing or not alive")
        elif pl["ship_id"] is not None:
            psid = str(pl["ship_id"])
            psh = ships_by_id.get(psid)
            if psh is None or psh["status"] not in ("departed", "in_transit", "underway"):
                errors.append(f"Active player {player_id} is stuck on non-underway ship {psid}")
            else:
                has_return_event = False
                ret_kinds = (
                    "voyage_outcome",
                    *SHIP_ARRIVAL_EVENT_KINDS,
                    "scheduled_effects",
                    "situation_default",
                    "situation_pressure",
                )
                ret_ph = ",".join("?" for _ in ret_kinds)
                for ev_row in conn.execute(
                    f"""
                    SELECT kind, payload_json FROM due_events
                    WHERE status = 'pending'
                      AND kind IN ({ret_ph})
                    """,
                    ret_kinds,
                ).fetchall():
                    if ev_row["kind"] in ("situation_default", "situation_pressure"):
                        has_return_event = True
                        break
                    try:
                        ep = json.loads(ev_row["payload_json"] or "{}")
                    except (ValueError, TypeError):
                        continue
                    if ep.get("ship_id") == psid or ev_row["kind"] == "scheduled_effects":
                        has_return_event = True
                        break
                if not has_return_event:
                    errors.append(
                        f"Active player {player_id} is stranded aboard underway ship {psid} with no pending arrival or resolution event"
                    )
        else:
            place_ok = conn.execute(
                "SELECT 1 FROM places WHERE id = ?",
                (pl["location_id"],),
            ).fetchone()
            if place_ok is None and conn.execute("SELECT 1 FROM places LIMIT 1").fetchone() is not None:
                errors.append(f"Active player {player_id} is at unknown location {pl['location_id']!r}")

    return errors


def repair_save_obligations(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
) -> dict[str, Any]:
    """Repair an already-broken save with stuck self-owed obligations/debts or dead negative credit lines.

    Appends corrective merger/writeoff events to the append-only event log (preserving hash chain
    integrity) so both `check` and `rebuild` pass afterwards.
    """
    res = extinguish_self_owed_obligations_and_debts(
        conn,
        event_log,
        sim_time=sim_time,
        reason="debt_merger_repair",
    )
    # Also settle any remaining stuck self-owed obligations where creditor's estate still owes a third party
    # and the due event already fired and failed past due_at.
    settled_partial: list[str] = []
    for obl in conn.execute(
        "SELECT * FROM obligations WHERE status = 'open' ORDER BY created_event_seq ASC"
    ).fetchall():
        due_at = obl["due_at"]
        if due_at and str(due_at) < sim_time:
            payer_id = str(obl["payer_id"])
            payee_id = str(obl["payee_id"])
            p_payee = conn.execute("SELECT * FROM people WHERE id = ?", (payee_id,)).fetchone()
            if (
                p_payee is not None
                and p_payee["status"] != "alive"
                and resolve_living_heir(conn, payee_id) == payer_id
            ):
                handle_loan_due(
                    conn,
                    event_log,
                    due_time=sim_time,
                    payload={"obligation_id": str(obl["id"])},
                )
                settled_partial.append(str(obl["id"]))

    # Clean up any deceased accounts left with dead negative credit:<id> balances.
    cleared_dead_credits: list[str] = []
    for dp in conn.execute("SELECT id FROM people WHERE status != 'alive' ORDER BY id ASC").fetchall():
        dpid = str(dp["id"])
        if settle_dead_credit_line(conn, event_log, sim_time=sim_time, person_id=dpid):
            cleared_dead_credits.append(dpid)
        finalize_estate_if_closed(conn, event_log, sim_time=sim_time, person_id=dpid)

    return {
        "repaired": bool(
            res["merged_obligations"]
            or res["merged_debts"]
            or settled_partial
            or cleared_dead_credits
        ),
        "merged_obligations": res["merged_obligations"] + settled_partial,
        "merged_debts": res["merged_debts"],
        "contracts_checked": res["contracts_checked"],
        "cleared_dead_credits": cleared_dead_credits,
    }


# ---------- Employer Operating Revenue & Payroll Solvency (Seventh Review Finding 6) ----------

EMPLOYER_REVENUE_SOURCES: dict[str, dict[str, Any]] = {
    "ishaan-okafor": {
        "source_account": "civic:station-utilities",
        "source_name": "Ceres Station Air & Utilities Contract",
        "owner_type": "civic",
        "cycle_amount": 440,
        "reserve_cap": 900,
        "memo": "Air-plant maintenance & utilities contract settlement",
    },
    "petra-solis": {
        "source_account": "external:ship-repair-clients",
        "source_name": "Dockside Ship Repair Contracts",
        "owner_type": "external",
        "cycle_amount": 660,
        "reserve_cap": 1500,
        "memo": "Ship repair yard client billings",
    },
    "chidi-okonkwo": {
        "source_account": "external:carrier-stevedoring",
        "source_name": "Carrier Stevedoring & Freight Account",
        "owner_type": "external",
        "cycle_amount": 420,
        "reserve_cap": 2150,
        "memo": "Carrier stevedoring and manifest clearing receipts",
    },
    "wanjiru-lindqvist": {
        "source_account": "external:counter-customers",
        "source_name": "Dockside Counter Customers",
        "owner_type": "external",
        "cycle_amount": 250,
        "reserve_cap": 1700,
        "memo": "Dockside noodle counter customer receipts",
    },
    "ibrahim-soro": {
        "source_account": "civic:port-authority",
        "source_name": "Port Authority Tug & Berthing Fees",
        "owner_type": "civic",
        "cycle_amount": 720,
        "reserve_cap": 1800,
        "memo": "North Berths tug dispatch and berthing fee settlement",
    },
    "emeka-sorensen": {
        "source_account": "civic:station-utilities",
        "source_name": "Ceres Station Air & Utilities Contract",
        "owner_type": "civic",
        "cycle_amount": 340,
        "reserve_cap": 600,
        "memo": "Deck 1 cargo-bot maintenance contract settlement",
    },
    "jorgen-maki": {
        "source_account": "external:bunk-tenants",
        "source_name": "Deck 3 Bunk & Corridor Rentals",
        "owner_type": "external",
        "cycle_amount": 160,
        "reserve_cap": 540,
        "memo": "Deck 3 bunk pod and corridor tenant receipts",
    },
    "sunniva-achebe": {
        "source_account": "civic:spinning-ward-clinic",
        "source_name": "Spinning Ward Medical Budget",
        "owner_type": "civic",
        "cycle_amount": 340,
        "reserve_cap": 650,
        "memo": "Spinning Ward clinic operating grant",
    },
}


def schedule_employer_revenue_tick(
    event_log: EventLog,
    *,
    sim_time: str,
    days_ahead: int = 3,
) -> str:
    """Schedule the next periodic station employer revenue settlement tick."""
    next_t = add_duration(sim_time, days=days_ahead)
    schedule_due_event(
        event_log,
        sim_time=sim_time,
        due_id=f"economy:employer_revenue:{next_t}",
        due_time=next_t,
        priority=PRIORITY_OBLIGATION,
        kind="employer_revenue_tick",
        payload={},
    )
    return next_t


def _open_back_wages_for_employer(conn: sqlite3.Connection, employer_id: str) -> list[sqlite3.Row]:
    return conn.execute(
        """
        SELECT * FROM obligations
        WHERE payer_id = ? AND kind IN ('shift_wage', 'delivery_wage') AND status = 'open'
        ORDER BY created_event_seq ASC
        """,
        (employer_id,),
    ).fetchall()


def settle_employer_back_wages(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    employer_id: str,
    sim_time: str,
    location_id: str | None = None,
) -> int:
    """Apply an employer's available cash to any open back-wage obligations owed to workers."""
    paid_total = 0
    for obl in _open_back_wages_for_employer(conn, employer_id):
        bal = account_balance(conn, employer_id)
        if bal <= 0:
            break
        rem = max(0, int(obl["amount"]) - int(obl["paid_amount"]))
        if rem <= 0:
            continue
        pay_now = min(bal, rem)
        paid_total += pay_obligation(
            conn,
            event_log,
            sim_time=sim_time,
            obligation_id=str(obl["id"]),
            amount=pay_now,
            description=f"Back wages settled: {obl['reason']}",
            entry_type="wages",
            actor_id=employer_id,
            location_id=location_id,
            allow_default=False,
        )
    # Reopen payroll if back wages are cleared and cash covers at least one shift.
    if not _open_back_wages_for_employer(conn, employer_id):
        from methuselah.knowledge import get_attribute

        if get_attribute(conn, employer_id, "payroll_paused", False):
            min_job = conn.execute(
                "SELECT MIN(pay) AS mp, location_id FROM jobs WHERE employer_id = ? AND job_kind IN ('shift', 'delivery') AND status = 'open'",
                (employer_id,),
            ).fetchone()
            min_pay = int(min_job["mp"] or 0) if min_job and min_job["mp"] is not None else 0
            if account_balance(conn, employer_id) >= min_pay:
                event_log.append(
                    sim_time=sim_time,
                    event_type="attribute_set",
                    actor_id="system",
                    visibility="system",
                    payload={"subject_id": employer_id, "key": "payroll_paused", "value": False},
                )
                emp_row = conn.execute("SELECT name, job_place_id FROM people WHERE id = ?", (employer_id,)).fetchone()
                place_id = (min_job["location_id"] if min_job else None) or (emp_row["job_place_id"] if emp_row else None)
                if emp_row is not None and place_id:
                    event_log.append(
                        sim_time=sim_time,
                        event_type="trace_added",
                        actor_id="system",
                        location_id=place_id,
                        visibility="public",
                        payload={
                            "trace_id": f"payroll-resumed:{employer_id}:{sim_time}",
                            "situation_id": None,
                            "place_id": place_id,
                            "person_id": employer_id,
                            "channel": "workplace_notice",
                            "visibility": "public",
                            "title": f"Payroll resumed: {emp_row['name']}",
                            "summary": f"{emp_row['name']} settled payroll accounts and reopened shift slots.",
                            "reveals_fact_id": None,
                            "min_trust": 0,
                        },
                    )
    return paid_total


def handle_employer_revenue_tick(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    due_time: str,
) -> dict[str, int]:
    """Pay weekly operating income from named customer/contract accounts to living station employers."""
    paid_by_emp: dict[str, int] = {}
    emp_rows = conn.execute(
        """
        SELECT DISTINCT j.employer_id, p.name, p.status, p.is_player, p.job_place_id
        FROM jobs j
        JOIN people p ON p.id = j.employer_id
        WHERE j.job_kind IN ('shift', 'delivery')
          AND j.status IN ('open', 'active')
          AND p.status = 'alive'
          AND p.is_player = 0
        ORDER BY j.employer_id ASC
        """
    ).fetchall()
    for er in emp_rows:
        emp_id = str(er["employer_id"])
        cfg = EMPLOYER_REVENUE_SOURCES.get(emp_id)
        if cfg is None:
            continue
        cur_bal = account_balance(conn, emp_id)
        back_wages_due = sum(
            max(0, int(o["amount"]) - int(o["paid_amount"]))
            for o in _open_back_wages_for_employer(conn, emp_id)
        )
        cap = int(cfg["reserve_cap"])
        cycle_amt = int(cfg["cycle_amount"])
        headroom = max(0, (cap + back_wages_due) - cur_bal)
        inflow = min(cycle_amt, headroom)
        if inflow > 0:
            src_acc = str(cfg["source_account"])
            ensure_account(
                conn,
                event_log,
                sim_time=due_time,
                account_id=src_acc,
                owner_type=str(cfg["owner_type"]),
                owner_id=src_acc,
                name=str(cfg["source_name"]),
                allow_negative=True,
            )
            pay_or_charge(
                conn,
                event_log,
                sim_time=due_time,
                from_account=src_acc,
                to_account=emp_id,
                amount=inflow,
                description=str(cfg["memo"]),
                entry_type="employer_revenue",
                actor_id="system",
                location_id=er["job_place_id"],
                visibility="system",
                allow_default=False,
            )
            paid_by_emp[emp_id] = inflow
            settle_credit_line_from_cash(
                conn, event_log, sim_time=due_time, account_id=emp_id, actor_id="system"
            )
            settle_employer_back_wages(
                conn, event_log, employer_id=emp_id, sim_time=due_time, location_id=er["job_place_id"]
            )

    schedule_employer_revenue_tick(event_log, sim_time=due_time)
    return paid_by_emp


def check_employer_solvency_for_job(
    conn: sqlite3.Connection,
    job: sqlite3.Row,
    *,
    estimated_pay: int | None = None,
) -> None:
    """Refuse hiring for a shift/delivery when the employer owes unpaid back wages or lacks payroll cash."""
    if job["job_kind"] not in ("shift", "delivery"):
        return
    emp_id = str(job["employer_id"] or "")
    if not emp_id:
        return
    emp_row = conn.execute("SELECT name, status FROM people WHERE id = ?", (emp_id,)).fetchone()
    if emp_row is None:
        return
    if emp_row["status"] != "alive":
        raise RefusalError(f"Offer '{job['title']}' is closed because {emp_row['name']} is no longer alive")
    need = int(estimated_pay) if estimated_pay is not None else int(job["pay"] or 0)
    if need <= 0:
        return
    open_back = _open_back_wages_for_employer(conn, emp_id)
    if open_back:
        raise RefusalError(
            f"{emp_row['name']} is short on payroll (owes back wages) and has cut slots for '{job['title']}' until funds come in"
        )
    bal = account_balance(conn, emp_id)
    if bal < need:
        raise RefusalError(
            f"{emp_row['name']} is short on payroll right now and has paused hiring for '{job['title']}' until funds come in"
        )


def settle_shift_wages(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    job: sqlite3.Row,
    person_id: str,
    pay: int,
    sim_time: str,
    location_id: str,
    kind: str = "shift_wage",
) -> dict[str, Any]:
    """Pay shift or delivery wages from real employer cash — never minting unlimited credit.

    If an employer runs short mid-shift, pays all available cash immediately, records the
    shortfall as a real back-wage obligation + debt owed to the worker due in 7d, pauses
    future shift slots, and emits a public workplace notice so people hear of it.
    """
    amt = int(pay)
    if amt <= 0:
        return {"paid_now": 0, "shortfall": 0, "obligation_id": None}

    emp_id = str(job["employer_id"])
    job_id = str(job["id"])
    obl_id = f"obl:{kind}:{job_id}:{person_id}:{sim_time}"
    due_at = add_duration(sim_time, days=7)

    emp_bal = account_balance(conn, emp_id)
    if emp_bal >= amt:
        create_obligation(
            conn,
            event_log,
            sim_time=sim_time,
            obligation_id=obl_id,
            kind=kind,
            payer_id=emp_id,
            payee_id=person_id,
            amount=amt,
            due_kind="on_shift_complete",
            job_id=job_id,
            reason=f"Wages for {job['title']}",
        )
        paid = pay_obligation(
            conn,
            event_log,
            sim_time=sim_time,
            obligation_id=obl_id,
            amount=amt,
            description=f"Wages for {job['title']}",
            entry_type="wages",
            actor_id=emp_id,
            location_id=location_id,
            allow_default=False,
        )
        from methuselah.lodging import resume_daily_living_tick_if_needed

        resume_daily_living_tick_if_needed(conn, event_log, person_id=person_id, sim_time=sim_time)
        return {"paid_now": paid, "shortfall": 0, "obligation_id": obl_id}

    # Employer genuinely ran short: create a real debt + due-date back-wage obligation for the shortfall!
    pay_now = max(0, emp_bal)
    shortfall = amt - pay_now
    next_debt = int(get_meta(conn, "next_debt_num", "1") or "1")
    debt_id = f"debt-wage-{next_debt:06d}"
    event_log.append(
        sim_time=sim_time,
        event_type="debt_created",
        actor_id=emp_id,
        location_id=location_id,
        visibility="public",
        payload={
            "debt_id": debt_id,
            "debtor_account_id": emp_id,
            "creditor_account_id": person_id,
            "amount": amt,
            "interest_pct": 0.0,
            "reason": f"Unpaid back wages for {job['title']}",
            "due_at": due_at,
            "increment_counter": True,
        },
    )
    create_obligation(
        conn,
        event_log,
        sim_time=sim_time,
        obligation_id=obl_id,
        kind=kind,
        payer_id=emp_id,
        payee_id=person_id,
        amount=amt,
        due_kind="due_date",
        due_at=due_at,
        job_id=job_id,
        reason=f"Back wages for {job['title']}",
        debt_id=debt_id,
    )
    if pay_now > 0:
        pay_obligation(
            conn,
            event_log,
            sim_time=sim_time,
            obligation_id=obl_id,
            amount=pay_now,
            description=f"Partial wages for {job['title']} ({shortfall} scrip owed as back wages)",
            entry_type="wages",
            actor_id=emp_id,
            location_id=location_id,
            allow_default=False,
        )
    # Schedule due event for the unpaid back wages so they settle or default cleanly in 7 days.
    obl_now = conn.execute("SELECT status FROM obligations WHERE id = ?", (obl_id,)).fetchone()
    if obl_now is not None and obl_now["status"] == "open":
        schedule_due_event(
            event_log,
            sim_time=sim_time,
            due_id=f"loan:{obl_id}:due",
            due_time=due_at,
            priority=PRIORITY_OBLIGATION,
            kind="loan_due",
            payload={"obligation_id": obl_id, "contract_id": None},
        )
    event_log.append(
        sim_time=sim_time,
        event_type="attribute_set",
        actor_id="system",
        visibility="system",
        payload={"subject_id": emp_id, "key": "payroll_paused", "value": True},
    )
    emp_row = conn.execute("SELECT name FROM people WHERE id = ?", (emp_id,)).fetchone()
    emp_name = emp_row["name"] if emp_row else emp_id
    place_row = conn.execute("SELECT name FROM places WHERE id = ?", (location_id,)).fetchone()
    place_name = place_row["name"] if place_row else location_id
    event_log.append(
        sim_time=sim_time,
        event_type="trace_added",
        actor_id="system",
        location_id=location_id,
        visibility="public",
        payload={
            "trace_id": f"payroll-shortfall:{emp_id}:{sim_time}",
            "situation_id": None,
            "place_id": location_id,
            "person_id": emp_id,
            "channel": "workplace_notice",
            "visibility": "public",
            "title": f"Payroll shortfall at {place_name}",
            "summary": (
                f"{emp_name} came up short on payroll at {place_name} "
                f"(paid {pay_now} of {amt} scrip; {shortfall} scrip owed as back wages) "
                f"and cut shift slots until funds come in."
            ),
            "reveals_fact_id": None,
            "min_trust": 0,
        },
    )
    return {"paid_now": pay_now, "shortfall": shortfall, "obligation_id": obl_id, "debt_id": debt_id}


def settle_dead_credit_line(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    person_id: str,
) -> bool:
    """Close any remaining negative credit:<person_id> balance on a deceased/missing person's estate."""
    credit_acc = f"credit:{person_id}"
    c_row = conn.execute("SELECT balance FROM accounts WHERE id = ?", (credit_acc,)).fetchone()
    if c_row is None:
        return False
    bal = int(c_row["balance"])
    if bal >= 0:
        return False
    owed = -bal
    # Apply any remaining cash on the dead account first.
    cash = account_balance(conn, person_id) if conn.execute("SELECT 1 FROM accounts WHERE id = ?", (person_id,)).fetchone() else 0
    paid_from_cash = min(max(0, cash), owed)
    if paid_from_cash > 0:
        pay_or_charge(
            conn,
            event_log,
            sim_time=sim_time,
            from_account=person_id,
            to_account=credit_acc,
            amount=paid_from_cash,
            description=f"Estate cash applied to close credit line for {person_ref_token(person_id)}",
            entry_type="estate_settlement",
            actor_id="system",
            allow_dead_payer=True,
        )
        owed -= paid_from_cash
    if owed > 0:
        ensure_account(
            conn,
            event_log,
            sim_time=sim_time,
            account_id="system:bad-debt-writeoff",
            owner_type="system",
            name="Uncollectable Estate Credit Write-off",
            allow_negative=True,
        )
        pay_or_charge(
            conn,
            event_log,
            sim_time=sim_time,
            from_account="system:bad-debt-writeoff",
            to_account=credit_acc,
            amount=owed,
            description=f"Uncollectable estate credit line write-off for {person_ref_token(person_id)}",
            entry_type="estate_writeoff",
            actor_id="system",
        )
    # Default any still-open credit-line debts for this deceased account.
    for d in conn.execute(
        "SELECT id FROM debts WHERE debtor_account_id = ? AND creditor_account_id = ? AND status = 'open'",
        (person_id, credit_acc),
    ).fetchall():
        event_log.append(
            sim_time=sim_time,
            event_type="debt_defaulted",
            actor_id="system",
            visibility="public",
            payload={"debt_id": d["id"], "reason": "estate_exhausted"},
        )
    return True


_TRANSITION_REEXPORTS = frozenset({
    "add_ship_crew",
    "arrive_ship",
    "book_ship_berth",
    "cancel_pending_ship_events",
    "depart_ship",
    "ground_ship",
    "handle_carrier_arrive",
    "handle_carrier_depart",
    "handle_voyage_depart",
    "handle_voyage_outcome",
    "lose_ship",
    "person_becomes_player",
    "person_boards_ship",
    "person_dies",
    "person_disembarks_ship",
    "person_goes_missing",
    "person_leaves_workplace",
    "process_person_death",
    "release_ship_berth",
    "remove_ship_crew",
    "schedule_voyage_return",
    "ship_arrives",
    "ship_departs",
    "ship_grounds",
    "ship_is_lost",
})


def __getattr__(name: str) -> Any:
    if name in _TRANSITION_REEXPORTS:
        from methuselah import transitions
        return getattr(transitions, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
