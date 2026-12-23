"""Unified obligations, contracts, holds, berths, estates, and voyage settlement (Part B & Part G).

Every monetary obligation (contracts, wages, tabs, loans, berth pay) has a payer, payee,
amount, due condition, and one stable id. Contract `fulfilled` status is derived solely
from posted ledger payments, never set directly by content. Voyage income arrives only
when a ship has actually departed and returned through the single voyage path shared by
independent haulers, scheduled carriers, and ship loss.
"""

from __future__ import annotations

import json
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
from methuselah.ledger import account_balance
from methuselah.lodging import default_opening_lodging, schedule_initial_bunk_tick
from methuselah.operations import RefusalError, ensure_account, transfer_money
from methuselah.queue import (
    PRIORITY_CONTRACT,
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
            name=f"Delayed estate hold for {p_row['name']}",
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
        return estate_hold, f"Estate receivable for {p_row['name']} (held pending probate)"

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
        return dest, f"Estate receivable for {p_row['name']} (unclaimed, sent to public auction)"

    return dest, f"Estate receivable from {p_row['name']}"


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
    p_row = conn.execute("SELECT * FROM people WHERE id = ?", (original_payee_id,)).fetchone()
    if p_row is None or p_row["status"] == "alive":
        transfer_money(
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
        )
        return original_payee_id, event_log.last_seq()

    remaining_to_distribute = int(amount)
    last_seq = event_log.last_seq()

    # Pay any open obligations owed by the deceased's estate first (keeps debt, obligation, and contract in sync).
    open_estate_obls = conn.execute(
        "SELECT * FROM obligations WHERE payer_id = ? AND status = 'open' ORDER BY created_event_seq ASC",
        (original_payee_id,),
    ).fetchall()
    for eo in open_estate_obls:
        if remaining_to_distribute <= 0:
            break
        need = int(eo["amount"]) - int(eo["paid_amount"])
        if need <= 0:
            continue
        pay_part = min(remaining_to_distribute, need)
        cred_dest, _ = resolve_receivable_destination(
            conn, event_log, sim_time=sim_time, original_payee_id=eo["payee_id"]
        )
        transfer_money(
            conn,
            event_log,
            sim_time=sim_time,
            from_account=from_account,
            to_account=cred_dest,
            amount=pay_part,
            description=f"Estate settlement from {p_row['name']} receivable: {eo['reason']}",
            entry_type="estate_settlement",
            actor_id=actor_id or "system",
            location_id=location_id,
            allow_default=allow_default,
            debt_id=eo["debt_id"],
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
            },
        )
        if eo["contract_id"]:
            maybe_derive_contract_fulfilled(conn, event_log, sim_time=sim_time, contract_id=eo["contract_id"])
        remaining_to_distribute -= pay_part

    # Pay any remaining unlinked open debts still owed by the deceased's estate.
    open_estate_debts = conn.execute(
        "SELECT * FROM debts WHERE debtor_account_id = ? AND status = 'open' ORDER BY created_event_seq ASC",
        (original_payee_id,),
    ).fetchall()
    for ed in open_estate_debts:
        if remaining_to_distribute <= 0:
            break
        need = int(ed["remaining"])
        if need <= 0:
            continue
        pay_part = min(remaining_to_distribute, need)
        cred_dest, _ = resolve_receivable_destination(
            conn, event_log, sim_time=sim_time, original_payee_id=ed["creditor_account_id"]
        )
        transfer_money(
            conn,
            event_log,
            sim_time=sim_time,
            from_account=from_account,
            to_account=cred_dest,
            amount=pay_part,
            description=f"Estate debt settlement from {p_row['name']} receivable: {ed['reason']}",
            entry_type="estate_settlement",
            actor_id=actor_id or "system",
            location_id=location_id,
            allow_default=allow_default,
            debt_id=ed["id"],
        )
        last_seq = event_log.last_seq()
        remaining_to_distribute -= pay_part

    dest, note = resolve_receivable_destination(
        conn, event_log, sim_time=sim_time, original_payee_id=original_payee_id
    )
    if remaining_to_distribute > 0:
        full_desc = f"{note}: {description}" if note else description
        transfer_money(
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
    return dest, last_seq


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
    if conn.execute("SELECT 1 FROM accounts WHERE id = ?", (hold_acc,)).fetchone() is None:
        return
    bal = account_balance(conn, hold_acc)
    if bal <= 0:
        return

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
    transfer_money(
        conn,
        event_log,
        sim_time=due_time,
        from_account=hold_acc,
        to_account=dest,
        amount=bal,
        description=f"Delayed 10-day probate estate release from {deceased_name}",
        entry_type="inheritance" if dest != "public-auction" else "estate_auction",
        actor_id="system",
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
        create_obligation(
            conn,
            event_log,
            sim_time=sim_time,
            obligation_id=obl_id,
            kind="loan_repayment",
            payer_id=debtor_account,
            payee_id=cred,
            amount=repay,
            due_kind="ship_return" if ship_id else "manual",
            due_ship_id=ship_id,
            due_at=contract_row["due_at"],
            contract_id=cid,
            reason=f"108 percent repayment for {cid}" if abs(repayment_rate - 1.08) < 1e-6 else f"Repayment for {cid}",
            situation_id=situation_id or contract_row["situation_id"],
            debt_id=debt_id,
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
        for o in conn.execute(
            "SELECT id, debt_id FROM obligations WHERE contract_id = ? AND status = 'open'",
            (contract_id,),
        ).fetchall():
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
                ar = conn.execute("SELECT status FROM contracts WHERE id = ?", (alias_cid,)).fetchone()
                if ar is not None and ar["status"] in ("signed", "active"):
                    event_log.append(
                        sim_time=sim_time,
                        event_type="contract_ended",
                        actor_id="system",
                        visibility="public",
                        payload={"contract_id": alias_cid, "status": "breached", "reason": "contract_breached"},
                    )

    elif write_status == "cancelled":
        for alias_cid in _aliased_contract_ids(conn, c_row):
            if alias_cid != contract_id:
                ar = conn.execute("SELECT status FROM contracts WHERE id = ?", (alias_cid,)).fetchone()
                if ar is not None and ar["status"] in ("offered", "signed", "active"):
                    event_log.append(
                        sim_time=sim_time,
                        event_type="contract_ended",
                        actor_id="system",
                        visibility="public",
                        payload={"contract_id": alias_cid, "status": "cancelled", "reason": "contract_cancelled"},
                    )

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
            event_log.append(
                sim_time=sim_time,
                event_type="ledger_posted",
                actor_id=signer_id,
                location_id=location_id,
                visibility="public",
                payload={
                    "entry_type": "contract_release",
                    "description": f"Release held funds for {contract_id} to {dest_payee}",
                    "lines": [
                        {"account_id": hold_account_id, "delta": -held},
                        {"account_id": dest_payee, "delta": held},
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
    is_loan = float(c_row["interest_pct"]) > 0 or "loan" in (c_row["contract_type"] or "").lower()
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
    for o in conn.execute(
        "SELECT id FROM obligations WHERE contract_id = ? AND status = 'open'",
        (contract_id,),
    ).fetchall():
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


def book_ship_berth(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    ship_id: str,
    person_id: str,
    job_id: str | None = None,
    contract_id: str | None = None,
    pay: int | None = None,
    location_id: str | None = None,
    update_person_job: bool = True,
) -> dict[str, Any]:
    """Reserve a single ship berth slot for person_id across both `job take` and NPC/situation paths."""
    person = conn.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone()
    if person is None or person["status"] != "alive":
        raise RefusalError(f"{person_id} is not alive and cannot book a berth")
    ship = conn.execute("SELECT * FROM ships WHERE id = ?", (ship_id,)).fetchone()
    if ship is None:
        raise RefusalError(f"Unknown ship: {ship_id}")
    if ship["status"] not in ("berthed", "docked"):
        raise RefusalError(f"{ship['name']} is not berthed and cannot take new hands (status: {ship['status']})")
    check_berth_conflict(conn, ship_id, person_id)

    berth_job: sqlite3.Row | None = None
    if job_id is not None:
        berth_job = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if berth_job is None:
            raise RefusalError(f"Unknown berth job: {job_id}")
        if berth_job["status"] != "open" and berth_job["holder_id"] != person_id:
            raise RefusalError(f"Berth '{job_id}' is already filled or closed")
    else:
        all_ship_berths = conn.execute(
            "SELECT * FROM jobs WHERE job_kind = 'berth' AND subject_id = ? ORDER BY created_event_seq ASC",
            (ship_id,),
        ).fetchall()
        if all_ship_berths:
            # Reuse if person_id already holds one of this ship's berths; else require an open slot!
            berth_job = next((j for j in all_ship_berths if j["holder_id"] == person_id and j["status"] == "active"), None)
            if berth_job is None:
                berth_job = next((j for j in all_ship_berths if j["status"] == "open"), None)
            if berth_job is None:
                raise RefusalError(f"All open berths on {ship['name']} are already filled")

    actual_job_id = berth_job["id"] if berth_job is not None else None
    wage = int(berth_job["pay"]) if berth_job is not None else int(pay or 0)
    berth_place = location_id or (berth_job["location_id"] if berth_job is not None else ship["berth_place_id"])
    job_title = berth_job["title"] if berth_job is not None else f"General hand, {ship['name']}"

    if berth_job is not None and berth_job["status"] == "open":
        event_log.append(
            sim_time=sim_time,
            event_type="job_taken",
            actor_id=person_id,
            location_id=berth_place,
            visibility="public",
            payload={"job_id": actual_job_id, "person_id": person_id},
        )

    event_log.append(
        sim_time=sim_time,
        event_type="ship_crew_added",
        actor_id=person_id,
        visibility="public",
        payload={"ship_id": ship_id, "person_id": person_id},
    )

    if update_person_job:
        event_log.append(
            sim_time=sim_time,
            event_type="person_job_changed",
            actor_id=person_id,
            location_id=berth_place,
            visibility="public",
            payload={
                "person_id": person_id,
                "title": job_title,
                "place_id": berth_place,
                "pay": wage,
            },
        )

    if wage > 0:
        # Check if a berth contract already exists for this ship + person (e.g. from applicant-takes-berth)
        linked_cid = contract_id
        if not linked_cid:
            c_match = conn.execute(
                """
                SELECT id, parties_json FROM contracts
                WHERE (contingent_on_ship_id = ? OR subject_id = ?)
                  AND status IN ('signed', 'active')
                  AND id LIKE '%berth%'
                ORDER BY created_event_seq DESC
                """,
                (ship_id, ship_id),
            ).fetchall()
            for cm in c_match:
                if person_id in json.loads(cm["parties_json"] or "[]"):
                    linked_cid = str(cm["id"])
                    break
        obl_id = f"obl:berth:{actual_job_id or ship_id}:{person_id}"
        # If contract_set already created an open berth_wage obligation for this ship+person, keep one obligation!
        existing_b = conn.execute(
            """
            SELECT id FROM obligations
            WHERE kind = 'berth_wage' AND due_ship_id = ? AND payee_id = ? AND status = 'open'
            LIMIT 1
            """,
            (ship_id, person_id),
        ).fetchone()
        if existing_b is None:
            create_obligation(
                conn,
                event_log,
                sim_time=sim_time,
                obligation_id=obl_id,
                kind="berth_wage",
                payer_id=ship_id,
                payee_id=person_id,
                amount=wage,
                due_kind="ship_return",
                due_ship_id=ship_id,
                contract_id=linked_cid,
                job_id=actual_job_id,
                reason=f"Voyage berth wages for {job_title}",
            )
        elif actual_job_id or linked_cid:
            event_log.append(
                sim_time=sim_time,
                event_type="obligation_relinked",
                actor_id="system",
                visibility="system",
                payload={"obligation_id": existing_b["id"], "contract_id": linked_cid, "job_id": actual_job_id},
            )

    return {
        "ship_id": ship_id,
        "job_id": actual_job_id,
        "person_id": person_id,
        "pay": wage,
        "title": job_title,
    }


def release_ship_berth(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    job_id: str,
    person_id: str,
    reason: str = "quit",
    location_id: str | None = None,
) -> None:
    """Release a booked berth before departure, cancelling its open berth_wage obligation."""
    job = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if job is None:
        raise RefusalError(f"Unknown job: {job_id}")
    ship_id = job["subject_id"]
    person = conn.execute("SELECT ship_id FROM people WHERE id = ?", (person_id,)).fetchone()
    if ship_id and person is not None and person["ship_id"] == ship_id:
        raise RefusalError("You cannot quit a berth while already underway aboard ship")

    ship = conn.execute("SELECT status FROM ships WHERE id = ?", (ship_id,)).fetchone() if ship_id else None
    new_job_status = "open" if (ship is None or ship["status"] in ("berthed", "docked")) else "ended"

    event_log.append(
        sim_time=sim_time,
        event_type="job_ended",
        actor_id=person_id,
        location_id=location_id,
        visibility="public",
        payload={"job_id": job_id, "status": new_job_status, "reason": reason},
    )
    if ship_id:
        event_log.append(
            sim_time=sim_time,
            event_type="ship_crew_removed",
            actor_id=person_id,
            visibility="public",
            payload={"ship_id": ship_id, "person_id": person_id},
        )
        for o in conn.execute(
            """
            SELECT id FROM obligations
            WHERE kind = 'berth_wage' AND due_ship_id = ? AND payee_id = ? AND status = 'open'
            """,
            (ship_id, person_id),
        ).fetchall():
            event_log.append(
                sim_time=sim_time,
                event_type="obligation_status_changed",
                actor_id="system",
                visibility="system",
                payload={"obligation_id": o["id"], "status": "cancelled", "reason": reason},
            )
    event_log.append(
        sim_time=sim_time,
        event_type="person_job_changed",
        actor_id=person_id,
        visibility="public",
        payload={"person_id": person_id, "title": None, "place_id": None, "pay": 0},
    )


# ---------- Unified Voyage Path (Haulers, Scheduled Carriers, and Loss) ----------


def cancel_pending_ship_events(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    ship_id: str,
    reason: str = "ship_lost",
) -> None:
    """Cancel ALL pending due events for ship_id (haulers, scheduled carriers, and scheduled effects)."""
    rows = conn.execute(
        """
        SELECT id, kind, payload_json
        FROM due_events
        WHERE status = 'pending'
          AND kind IN (
              'voyage_outcome',
              'ship_carrier_depart',
              'ship_carrier_arrive',
              'ship_voyage_depart',
              'ship_voyage_arrive',
              'scheduled_effects'
          )
        ORDER BY due_time ASC, priority ASC, id ASC
        """
    ).fetchall()
    for row in rows:
        try:
            payload = json.loads(row["payload_json"])
        except json.JSONDecodeError:
            continue
        kind = row["kind"]
        if kind != "scheduled_effects":
            if payload.get("ship_id") == ship_id:
                event_log.append(
                    sim_time=sim_time,
                    event_type="due_event_cancelled",
                    actor_id="system",
                    visibility="system",
                    payload={"due_id": row["id"], "reason": reason},
                )
        else:
            bindings = payload.get("bindings") or {}
            should_cancel = False
            for eff in payload.get("effects", []):
                et = str(eff.get("type") or eff.get("op") or "").lower().replace("-", "_")
                if et in ("ship_status", "ship_arrives", "arrive_ship", "ship_departs", "depart_ship"):
                    raw_ship = eff.get("ship")
                    target_ship = raw_ship
                    if isinstance(raw_ship, str) and raw_ship.startswith("$"):
                        b = bindings.get(raw_ship[1:])
                        target_ship = b["id"] if isinstance(b, dict) else b
                    if target_ship == ship_id and eff.get("status", "arrived") != "lost":
                        should_cancel = True
                        break
            if should_cancel:
                event_log.append(
                    sim_time=sim_time,
                    event_type="due_event_cancelled",
                    actor_id="system",
                    visibility="system",
                    payload={"due_id": row["id"], "reason": reason},
                )


def kill_aboard_player_if_any(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    ship_id: str,
) -> None:
    """If an alive player is aboard a lost ship, kill them and settle their estate."""
    ship_row = conn.execute("SELECT name, crew_ids_json FROM ships WHERE id = ?", (ship_id,)).fetchone()
    ship_name = ship_row["name"] if ship_row else ship_id
    crew = set(json.loads(ship_row["crew_ids_json"])) if ship_row else set()
    players = conn.execute("SELECT id, ship_id FROM people WHERE is_player = 1 AND status = 'alive'").fetchall()
    for p in players:
        if p["ship_id"] == ship_id or p["id"] in crew:
            process_person_death(
                conn,
                event_log,
                sim_time=sim_time,
                person_id=p["id"],
                cause=f"lost aboard {ship_name}",
                official_cause=f"lost aboard {ship_name}",
            )


def depart_ship(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    ship_id: str,
    expected_return_at: str | None = None,
    destination: str | None = None,
    note: str | None = None,
    location_id: str | None = None,
) -> bool:
    """Unified ship departure for independent haulers and scheduled carriers."""
    ship = conn.execute("SELECT * FROM ships WHERE id = ?", (ship_id,)).fetchone()
    if ship is None:
        raise RefusalError(f"Unknown ship: {ship_id}")
    if ship["status"] == "lost":
        raise RefusalError(f"Lost ship '{ship_id}' cannot depart")
    if ship["status"] == "grounded":
        raise RefusalError(f"Grounded ship '{ship_id}' cannot depart")
    if ship["status"] in ("departed", "in_transit", "underway"):
        return False

    # Build the actual outbound manifest: never board dead crew or anyone already underway on another ship.
    raw_crew = json.loads(ship["crew_ids_json"] or "[]")
    manifest: list[str] = []
    for pid in raw_crew:
        p_row = conn.execute("SELECT status, ship_id FROM people WHERE id = ?", (pid,)).fetchone()
        if p_row is None or p_row["status"] != "alive":
            continue
        if p_row["ship_id"] is not None and p_row["ship_id"] != ship_id:
            # Already underway aboard another vessel — drop from this ship's roster and cancel unboarded berth obligations.
            event_log.append(
                sim_time=sim_time,
                event_type="ship_crew_removed",
                actor_id="system",
                visibility="public",
                payload={"ship_id": ship_id, "person_id": pid},
            )
            for bj in conn.execute(
                "SELECT id FROM jobs WHERE job_kind = 'berth' AND subject_id = ? AND holder_id = ? AND status = 'active'",
                (ship_id, pid),
            ).fetchall():
                event_log.append(
                    sim_time=sim_time,
                    event_type="job_ended",
                    actor_id="system",
                    visibility="public",
                    payload={"job_id": bj["id"], "status": "closed", "reason": "missed_departure"},
                )
            for ob in conn.execute(
                "SELECT id FROM obligations WHERE kind = 'berth_wage' AND due_ship_id = ? AND payee_id = ? AND status = 'open'",
                (ship_id, pid),
            ).fetchall():
                event_log.append(
                    sim_time=sim_time,
                    event_type="obligation_status_changed",
                    actor_id="system",
                    visibility="system",
                    payload={"obligation_id": ob["id"], "status": "cancelled", "reason": "missed_departure"},
                )
            continue
        manifest.append(pid)

    payload: dict[str, Any] = {
        "ship_id": ship_id,
        "destination": destination or ship["destination"],
        "expected_return_at": expected_return_at,
        "manifest": manifest,
    }
    if note is not None:
        payload["note"] = note

    event_log.append(
        sim_time=sim_time,
        event_type="ship_departed",
        actor_id="system",
        location_id=location_id or ship["berth_place_id"],
        visibility="public",
        payload=payload,
    )
    cancel_offered_ship_contracts(conn, event_log, sim_time=sim_time, ship_id=ship_id, reason="ship_departed")
    return True


def arrive_ship(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    ship_id: str,
    berth_place_id: str | None = None,
    condition: str = "nominal",
    status: str = "arrived",
    outcome: str = "returned",
    note: str | None = None,
    settle_obligations: bool = True,
) -> bool:
    """Unified ship arrival. Requires a real prior departure before docking or generating income."""
    ship = conn.execute("SELECT * FROM ships WHERE id = ?", (ship_id,)).fetchone()
    if ship is None:
        raise RefusalError(f"Unknown ship: {ship_id}")
    if ship["status"] == "lost":
        raise RefusalError(f"Lost ship '{ship_id}' cannot arrive")
    if ship["status"] not in ("departed", "in_transit", "underway") or not ship["departed_at"]:
        raise RefusalError(f"Ship '{ship_id}' cannot arrive without having departed")

    # Capture actual outbound manifest and currently aboard crew BEFORE ship_arrived clears them.
    manifest_ids = set(json.loads(ship["outbound_manifest_json"] or "[]"))
    aboard_ids = {
        str(r["id"])
        for r in conn.execute("SELECT id FROM people WHERE ship_id = ?", (ship_id,)).fetchall()
    }
    eligible_crew = (manifest_ids & aboard_ids) if manifest_ids else aboard_ids

    berth = berth_place_id or ship["berth_place_id"]
    payload: dict[str, Any] = {
        "ship_id": ship_id,
        "berth_place_id": berth,
        "condition": condition,
        "status": status,
        "outcome": outcome,
    }
    if note is not None:
        payload["note"] = note

    event_log.append(
        sim_time=sim_time,
        event_type="ship_arrived",
        actor_id="system",
        location_id=berth,
        visibility="public",
        payload=payload,
    )
    if settle_obligations:
        settle_voyage_arrival(
            conn,
            event_log,
            sim_time=sim_time,
            ship_id=ship_id,
            condition=condition,
            eligible_crew=eligible_crew,
        )
    return True


def lose_ship(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    ship_id: str,
    reason: str = "Lost in transit",
    outcome: str = "overdue",
    default_contracts: bool = True,
) -> bool:
    """Unified ship loss: cancels all future carrier/voyage events, kills aboard player, records losses."""
    ship = conn.execute("SELECT * FROM ships WHERE id = ?", (ship_id,)).fetchone()
    if ship is None:
        raise RefusalError(f"Unknown ship: {ship_id}")
    if ship["status"] == "lost":
        return False

    event_log.append(
        sim_time=sim_time,
        event_type="ship_lost",
        actor_id="system",
        visibility="public",
        payload={"ship_id": ship_id, "reason": reason, "outcome": outcome},
    )
    cancel_pending_ship_events(conn, event_log, sim_time=sim_time, ship_id=ship_id, reason="ship_lost")
    kill_aboard_player_if_any(conn, event_log, sim_time=sim_time, ship_id=ship_id)
    if default_contracts:
        breach_ship_loss_contracts(conn, event_log, sim_time=sim_time, ship_id=ship_id)
    return True


def ground_ship(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    ship_id: str,
    note: str = "Grounded by port authority",
) -> bool:
    """Ground a ship, cancelling pending voyage/carrier departures and refunding unsigned offers."""
    ship = conn.execute("SELECT * FROM ships WHERE id = ?", (ship_id,)).fetchone()
    if ship is None:
        raise RefusalError(f"Unknown ship: {ship_id}")
    if ship["status"] == "lost":
        raise RefusalError(f"Cannot ground lost ship '{ship_id}'")

    event_log.append(
        sim_time=sim_time,
        event_type="ship_status_changed",
        actor_id="system",
        visibility="public",
        payload={"ship_id": ship_id, "status": "grounded", "note": note},
    )
    cancel_pending_ship_events(conn, event_log, sim_time=sim_time, ship_id=ship_id, reason="ship_grounded")
    cancel_offered_ship_contracts(conn, event_log, sim_time=sim_time, ship_id=ship_id, reason="ship_grounded")
    return True


def schedule_voyage_return(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    ship_id: str,
    after: str,
    berth_place_id: str | None = None,
    situation_id: str | None = None,
    bindings: dict[str, Any] | None = None,
    repaired: bool = False,
) -> None:
    """Schedule a voyage outcome; if the ship is still berthed, schedule its departure first."""
    due_time = add_duration_spec(sim_time, after)
    ship = conn.execute("SELECT status FROM ships WHERE id = ?", (ship_id,)).fetchone()
    if ship is not None and ship["status"] in ("berthed", "docked"):
        dep_secs = min(48 * 3600, max(60, parse_duration_seconds(after) // 4))
        dep_time = add_duration(sim_time, minutes=max(1, dep_secs // 60))
        if dep_time < due_time:
            schedule_due_event(
                event_log,
                sim_time=sim_time,
                due_id=f"voyage:{ship_id}:depart:{dep_time}",
                due_time=dep_time,
                priority=PRIORITY_SHIP,
                kind="ship_voyage_depart",
                payload={"ship_id": ship_id, "expected_return_at": due_time},
            )
    schedule_due_event(
        event_log,
        sim_time=sim_time,
        due_id=f"voyage:{ship_id}:return:{due_time}",
        due_time=due_time,
        priority=PRIORITY_PRESSURE,
        kind="voyage_outcome",
        payload={
            "ship_id": ship_id,
            "berth_place_id": berth_place_id,
            "situation_id": situation_id,
            "bindings": bindings or {},
            "repaired": bool(repaired),
        },
        situation_id=None,
    )


def handle_voyage_depart(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    due_time: str,
    payload: dict[str, Any],
) -> None:
    sid = payload["ship_id"]
    ship = conn.execute("SELECT status FROM ships WHERE id = ?", (sid,)).fetchone()
    if ship is None or ship["status"] not in ("berthed", "docked"):
        return
    depart_ship(
        conn,
        event_log,
        sim_time=due_time,
        ship_id=sid,
        expected_return_at=payload.get("expected_return_at"),
    )


def handle_carrier_depart(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    due_time: str,
    payload: dict[str, Any],
) -> None:
    """Scheduled carrier departure via the unified voyage path."""
    sid = payload["ship_id"]
    ship = conn.execute("SELECT status FROM ships WHERE id = ?", (sid,)).fetchone()
    if ship is None or ship["status"] in ("lost", "grounded"):
        return
    cycle_hours = int(payload["cycle_hours"])
    in_dock_hours = int(payload["in_dock_hours"])
    voyage_h = max(24, cycle_hours - in_dock_hours)
    arrive_time = add_duration(due_time, hours=voyage_h)
    depart_ship(
        conn,
        event_log,
        sim_time=due_time,
        ship_id=sid,
        expected_return_at=arrive_time,
    )
    schedule_due_event(
        event_log,
        sim_time=due_time,
        due_id=f"ship:{sid}:arrive:{payload['cycle_index']}",
        due_time=arrive_time,
        priority=PRIORITY_SHIP,
        kind="ship_carrier_arrive",
        payload=payload,
    )


def handle_carrier_arrive(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    due_time: str,
    payload: dict[str, Any],
) -> None:
    """Scheduled carrier arrival via the unified voyage settlement path + next cycle scheduling."""
    sid = payload["ship_id"]
    ship = conn.execute("SELECT status, departed_at FROM ships WHERE id = ?", (sid,)).fetchone()
    if ship is None or ship["status"] in ("lost", "grounded") or not ship["departed_at"]:
        return
    arrive_ship(
        conn,
        event_log,
        sim_time=due_time,
        ship_id=sid,
        status="berthed",
        condition="nominal",
        outcome="returned",
        settle_obligations=True,
    )
    next_idx = int(payload["cycle_index"]) + 1
    next_dep = add_duration(due_time, hours=int(payload["in_dock_hours"]))
    schedule_due_event(
        event_log,
        sim_time=due_time,
        due_id=f"ship:{sid}:depart:{next_idx}",
        due_time=next_dep,
        priority=PRIORITY_SHIP,
        kind="ship_carrier_depart",
        payload={
            "ship_id": sid,
            "cycle_index": next_idx,
            "cycle_hours": int(payload["cycle_hours"]),
            "in_dock_hours": int(payload["in_dock_hours"]),
        },
    )


def handle_voyage_outcome(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    due_time: str,
    payload: dict[str, Any],
) -> None:
    """Resolve a deterministic voyage return/loss roll via the unified voyage path."""
    sid = payload["ship_id"]
    ship = conn.execute("SELECT * FROM ships WHERE id = ?", (sid,)).fetchone()
    if ship is None or ship["status"] in ("grounded", "lost"):
        return
    seed = int(get_meta(conn, "seed", "1") or "1")
    repaired = bool(payload.get("repaired"))
    roll = deterministic_float(seed, sid, "voyage_outcome", "repaired" if repaired else "unrepaired")
    threshold = 0.80 if repaired else 0.50
    returned = roll < threshold
    outcome = "returned" if returned else "overdue"
    event_log.append(
        sim_time=due_time,
        event_type="chance_rolled",
        actor_id="system",
        visibility="system",
        payload={
            "domain": "voyage_outcome",
            "ship_id": sid,
            "seed": seed,
            "roll": roll,
            "repaired": repaired,
            "selected_outcome": outcome,
        },
    )
    berth = payload.get("berth_place_id") or ship["berth_place_id"]
    port_place = (
        "port-office"
        if conn.execute("SELECT 1 FROM places WHERE id = 'port-office'").fetchone()
        else berth
    )
    if returned:
        arrive_ship(
            conn,
            event_log,
            sim_time=due_time,
            ship_id=sid,
            berth_place_id=berth,
            condition="nominal",
            status="arrived",
            outcome="returned",
            settle_obligations=True,
        )
        if conn.execute("SELECT 1 FROM facts WHERE id = 'trace-margin-returned'").fetchone():
            event_log.append(
                sim_time=due_time,
                event_type="trace_added",
                actor_id="system",
                location_id=port_place,
                visibility="public",
                payload={
                    "trace_id": f"trace-{sid}-returned",
                    "situation_id": payload.get("situation_id"),
                    "place_id": port_place,
                    "channel": "filing",
                    "visibility": "public",
                    "title": f"Arrival logged: {ship['name']}",
                    "summary": f"{ship['name']} returned to Ceres after its nine-week run.",
                    "reveals_fact_id": "trace-margin-returned",
                },
            )
    else:
        lose_ship(
            conn,
            event_log,
            sim_time=due_time,
            ship_id=sid,
            reason="Failed to return from voyage",
            outcome="overdue",
            default_contracts=True,
        )
        if conn.execute("SELECT 1 FROM facts WHERE id = 'trace-margin-overdue'").fetchone():
            event_log.append(
                sim_time=due_time,
                event_type="trace_added",
                actor_id="system",
                location_id=port_place,
                visibility="public",
                payload={
                    "trace_id": f"trace-{sid}-overdue",
                    "situation_id": payload.get("situation_id"),
                    "place_id": port_place,
                    "channel": "filing",
                    "visibility": "public",
                    "title": f"Overdue notice: {ship['name']}",
                    "summary": f"{ship['name']} is overdue and presumed lost in transit.",
                    "reveals_fact_id": "trace-margin-overdue",
                },
            )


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
        event_log.append(
            sim_time=sim_time,
            event_type="ship_crew_removed",
            actor_id="system",
            visibility="public",
            payload={"ship_id": ship_id, "person_id": holder_id},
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

    for o in conn.execute(
        """
        SELECT id, debt_id FROM obligations
        WHERE status = 'open' AND (due_ship_id = ? OR payer_id = ?)
        ORDER BY created_event_seq ASC
        """,
        (ship_id, ship_id),
    ).fetchall():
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


# ---------- Death, Estate Settlement, & Part G Heir Location Capture ----------


def process_person_death(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    person_id: str,
    cause: str = "died",
    official_cause: str | None = None,
) -> dict[str, Any]:
    """Handle death: fix time, end jobs & unsigned offers, assign debts/receivables to estate, switch player."""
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

    # 1. Fix time of death and post public death notice (cause ONLY if officially stated)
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

    # 2. End active jobs held by the dead person (and cancel uncompleted berth obligations)
    held_jobs = conn.execute(
        "SELECT id, job_kind, subject_id FROM jobs WHERE holder_id = ? AND status = 'active' ORDER BY created_event_seq ASC",
        (person_id,),
    ).fetchall()
    for j in held_jobs:
        cancel_pending_by_prefix(
            conn, event_log, sim_time=sim_time, prefix=f"job:{j['id']}:shift:", reason="holder_died"
        )
        new_j_status = "open"
        if j["job_kind"] == "berth" and j["subject_id"]:
            sh = conn.execute("SELECT status FROM ships WHERE id = ?", (j["subject_id"],)).fetchone()
            if sh is not None and sh["status"] not in ("berthed", "docked"):
                new_j_status = "ended"
            else:
                event_log.append(
                    sim_time=sim_time,
                    event_type="ship_crew_removed",
                    actor_id="system",
                    visibility="public",
                    payload={"ship_id": j["subject_id"], "person_id": person_id},
                )
            for o in conn.execute(
                "SELECT id FROM obligations WHERE kind = 'berth_wage' AND due_ship_id = ? AND payee_id = ? AND status = 'open'",
                (j["subject_id"], person_id),
            ).fetchall():
                event_log.append(
                    sim_time=sim_time,
                    event_type="obligation_status_changed",
                    actor_id="system",
                    visibility="system",
                    payload={"obligation_id": o["id"], "status": "cancelled", "reason": "holder_died"},
                )
        event_log.append(
            sim_time=sim_time,
            event_type="job_ended",
            actor_id="system",
            location_id=loc_id,
            visibility="public",
            payload={"job_id": j["id"], "status": new_j_status, "reason": "holder_died"},
        )

    # 2b. Close open/active jobs offered by the deceased employer and post earned shift wages BEFORE estate distribution.
    employer_jobs = conn.execute(
        "SELECT * FROM jobs WHERE employer_id = ? AND status IN ('open', 'active') ORDER BY created_event_seq ASC",
        (person_id,),
    ).fetchall()
    for ej in employer_jobs:
        jid = ej["id"]
        if ej["job_kind"] == "berth" and ej["status"] == "active" and ej["subject_id"]:
            sh_row = conn.execute("SELECT status FROM ships WHERE id = ?", (ej["subject_id"],)).fetchone()
            if sh_row is not None and sh_row["status"] in ("departed", "in_transit", "underway"):
                # Ship is already underway; berth wages are settled from ship cargo proceeds on return.
                continue
        cancel_pending_by_prefix(
            conn, event_log, sim_time=sim_time, prefix=f"job:{jid}:shift:", reason="employer_died"
        )
        # Cancel any pending proposals to take this employer's job.
        for jprop in conn.execute(
            "SELECT id, params_json FROM proposals WHERE action_type = 'job_take' AND status = 'pending' ORDER BY created_event_seq ASC"
        ).fetchall():
            try:
                jp = json.loads(jprop["params_json"] or "{}")
            except json.JSONDecodeError:
                jp = {}
            if jp.get("job_id") == jid:
                event_log.append(
                    sim_time=sim_time,
                    event_type="proposal_cancelled",
                    actor_id="system",
                    visibility="system",
                    payload={"proposal_id": jprop["id"], "reason": "employer_died"},
                )

        if ej["status"] == "active" and ej["holder_id"]:
            worker_id = str(ej["holder_id"])
            if ej["job_kind"] == "berth" and ej["subject_id"]:
                release_ship_berth(
                    conn,
                    event_log,
                    sim_time=sim_time,
                    job_id=jid,
                    person_id=worker_id,
                    reason="employer_died",
                    location_id=ej["location_id"],
                )
            else:
                worker = conn.execute("SELECT * FROM people WHERE id = ?", (worker_id,)).fetchone()
                if (
                    worker is not None
                    and worker["status"] == "alive"
                    and ej["job_kind"] == "shift"
                    and int(ej["pay"]) > 0
                    and int(ej["duration_hours"]) > 0
                ):
                    taken_row = conn.execute(
                        """
                        SELECT seq, sim_time FROM events
                        WHERE event_type = 'job_taken' AND actor_id = ?
                          AND json_extract(payload_json, '$.job_id') = ?
                        ORDER BY seq DESC LIMIT 1
                        """,
                        (worker_id, jid),
                    ).fetchone()
                    elapsed_min = 0
                    if taken_row is not None:
                        w_loc, _ = effective_person_location(conn, worker, sim_time)
                        left_row = conn.execute(
                            """
                            SELECT 1 FROM events
                            WHERE seq > ? AND event_type = 'person_moved' AND actor_id = ?
                              AND COALESCE(location_id, '') != ?
                            LIMIT 1
                            """,
                            (int(taken_row["seq"]), worker_id, str(ej["location_id"])),
                        ).fetchone()
                        if left_row is None and w_loc == str(ej["location_id"]):
                            elapsed_min = max(0, int(seconds_between(str(taken_row["sim_time"]), sim_time) // 60))
                    total_min = int(ej["duration_hours"]) * 60
                    earned_min = min(total_min, max(int(ej["minutes_worked"] or 0), elapsed_min))
                    if earned_min > 0:
                        earned_pay = int(round(int(ej["pay"]) * earned_min / total_min))
                        if earned_pay > 0:
                            create_obligation(
                                conn,
                                event_log,
                                sim_time=sim_time,
                                obligation_id=f"obl:shift-earned:{jid}:{worker_id}:{sim_time}",
                                kind="shift_wage",
                                payer_id=person_id,
                                payee_id=worker_id,
                                amount=earned_pay,
                                due_kind="immediate",
                                job_id=jid,
                                reason=f"Earned wages ({earned_min}m) for {ej['title']} before employer's death",
                            )
                event_log.append(
                    sim_time=sim_time,
                    event_type="person_job_changed",
                    actor_id=worker_id,
                    location_id=ej["location_id"],
                    visibility="public",
                    payload={"person_id": worker_id, "title": None, "place_id": None, "pay": 0},
                )

        event_log.append(
            sim_time=sim_time,
            event_type="job_ended",
            actor_id="system",
            location_id=ej["location_id"],
            visibility="public",
            payload={
                "job_id": jid,
                "status": "closed",
                "reason": "employer_died",
                "outcome_note": f"Closed after {person['name']} died.",
            },
        )

    # 3. Cancel pending proposals and unsigned contract offers (refunding deceased's share to their estate account first)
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
                direct_to_dying_id=person_id,
            )

    # 4. Reassign open obligations (receivables & payables) to the deceased's estate
    for o in conn.execute(
        "SELECT id FROM obligations WHERE status = 'open' AND (payee_id = ? OR payer_id = ?) ORDER BY created_event_seq ASC",
        (person_id, person_id),
    ).fetchall():
        event_log.append(
            sim_time=sim_time,
            event_type="obligation_estate_reassigned",
            actor_id="system",
            visibility="system",
            payload={"obligation_id": o["id"], "estate_owner_id": person_id},
        )

    # 5. Settle open estate obligations (routing through pay_obligation so debt, obligation, and contract stay in sync),
    # then settle any remaining unlinked open debts from the estate.
    has_open_receivables = (
        conn.execute(
            "SELECT 1 FROM obligations WHERE status = 'open' AND payee_id = ? LIMIT 1",
            (person_id,),
        ).fetchone()
        is not None
    )
    debts_paid = 0
    breached_contract_losses: dict[str, int] = {}

    open_obligations = conn.execute(
        "SELECT * FROM obligations WHERE payer_id = ? AND status = 'open' ORDER BY created_event_seq ASC",
        (person_id,),
    ).fetchall()
    for o in open_obligations:
        estate_bal = account_balance(conn, person_id)
        remaining = int(o["amount"]) - int(o["paid_amount"])
        if remaining <= 0:
            continue
        if estate_bal <= 0:
            if not has_open_receivables:
                event_log.append(
                    sim_time=sim_time,
                    event_type="obligation_status_changed",
                    actor_id="system",
                    visibility="system",
                    payload={"obligation_id": o["id"], "status": "defaulted", "reason": "estate_exhausted"},
                )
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
                    breached_contract_losses[cid] = breached_contract_losses.get(cid, 0) + remaining
            continue

        pay_amt = min(estate_bal, remaining)
        paid = pay_obligation(
            conn,
            event_log,
            sim_time=sim_time,
            obligation_id=o["id"],
            amount=pay_amt,
            description=f"Estate debt settlement for {person['name']}: {o['reason']}",
            entry_type="estate_settlement",
            actor_id="system",
            allow_default=False,
        )
        debts_paid += paid
        shortfall = remaining - paid
        if shortfall > 0 and not has_open_receivables:
            event_log.append(
                sim_time=sim_time,
                event_type="obligation_status_changed",
                actor_id="system",
                visibility="system",
                payload={"obligation_id": o["id"], "status": "defaulted", "reason": "estate_shortfall"},
            )
            if o["debt_id"]:
                event_log.append(
                    sim_time=sim_time,
                    event_type="debt_defaulted",
                    actor_id="system",
                    visibility="public",
                    payload={"debt_id": o["debt_id"], "reason": "estate_shortfall"},
                )
            if o["contract_id"]:
                cid = str(o["contract_id"])
                breached_contract_losses[cid] = breached_contract_losses.get(cid, 0) + shortfall

    for cid, loss_amt in sorted(breached_contract_losses.items()):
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

    # Settle any remaining open debts not linked to an obligation (e.g., direct credit lines).
    open_debts = conn.execute(
        "SELECT * FROM debts WHERE debtor_account_id = ? AND status = 'open' ORDER BY created_event_seq ASC",
        (person_id,),
    ).fetchall()
    for d in open_debts:
        estate_bal = account_balance(conn, person_id)
        remaining = int(d["remaining"])
        if estate_bal <= 0:
            if not has_open_receivables:
                event_log.append(
                    sim_time=sim_time,
                    event_type="debt_defaulted",
                    actor_id="system",
                    visibility="public",
                    payload={"debt_id": d["id"], "reason": "estate_exhausted"},
                )
            continue
        pay_amt = min(estate_bal, remaining)
        cred_dest, _ = resolve_receivable_destination(
            conn, event_log, sim_time=sim_time, original_payee_id=d["creditor_account_id"]
        )
        transfer_money(
            conn,
            event_log,
            sim_time=sim_time,
            from_account=person_id,
            to_account=cred_dest,
            amount=pay_amt,
            description=f"Estate debt settlement for {person['name']}: {d['reason']}",
            entry_type="estate_settlement",
            actor_id="system",
            debt_id=d["id"],
        )
        debts_paid += pay_amt
        if pay_amt < remaining and not has_open_receivables:
            event_log.append(
                sim_time=sim_time,
                event_type="debt_defaulted",
                actor_id="system",
                visibility="public",
                payload={"debt_id": d["id"], "reason": "estate_shortfall"},
            )

    # 6. Transfer remaining cash estate to living heir (or 10-day probate hold) or public auction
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
        if heir_registered:
            if remainder > 0:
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
            if remainder > 0 or has_open_receivables:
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
                if remainder > 0:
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
                        "deceased_id": person_id,
                        "deceased_name": person["name"],
                        "amount": remainder,
                    },
                )
        if was_player:
            # Part G (Finding 16): Capture heir's effective scheduled location BEFORE switching control!
            # Keep activity neutral so private NPC schedule text is never exposed in public history.
            heir_loc, _ = effective_person_location(conn, heir_row, sim_time)
            new_player_id = heir_row["id"]
            cancel_pending_by_prefix(
                conn, event_log, sim_time=sim_time, prefix=f"sched:{new_player_id}:", reason="became_player"
            )
            event_log.append(
                sim_time=sim_time,
                event_type="player_switched",
                actor_id="system",
                location_id=heir_loc,
                visibility="public",
                payload={
                    "previous_player_id": person_id,
                    "new_player_id": new_player_id,
                    "via": "heir",
                    "location_id": heir_loc,
                    "activity": "active",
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
            lodging = default_opening_lodging(
                conn,
                sim_time=sim_time,
                fallback_place_id=start_place,
            )
            cancel_pending_by_prefix(
                conn,
                event_log,
                sim_time=sim_time,
                prefix=f"bunk:{person_id}:",
                reason="person_died",
            )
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
                    "home_place_id": lodging["bunk_place_id"],
                    "location_id": start_place,
                    "activity": "arriving",
                    "is_player": True,
                    "bunk_place_id": lodging["bunk_place_id"],
                    "bunk_paid_until": lodging["bunk_paid_until"],
                    "bunk_nights_left": lodging["bunk_nights_left"],
                    "bunk_nightly_rate": lodging["bunk_nightly_rate"],
                    "bunk_overdue_nights": lodging["bunk_overdue_nights"],
                    "traits": ["new-arrival"],
                },
            )
            schedule_initial_bunk_tick(
                event_log,
                person_id=new_player_id,
                nights_left=lodging["bunk_nights_left"],
                sim_time=sim_time,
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
                    "location_id": start_place,
                    "activity": "arriving",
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

    # 5. No dead person may hold an active berth job, and no person may hold >1 active berth simultaneously
    for j in conn.execute(
        """
        SELECT j.id, j.holder_id
        FROM jobs j
        JOIN people p ON p.id = j.holder_id
        WHERE j.status = 'active' AND j.job_kind = 'berth' AND p.status != 'alive'
        """
    ).fetchall():
        errors.append(f"Non-living person {j['holder_id']} still holds active berth job {j['id']}")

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

    seen_crew_ship: dict[str, str] = {}
    for sh in conn.execute("SELECT id, crew_ids_json FROM ships WHERE status != 'lost' ORDER BY id ASC").fetchall():
        for pid in json.loads(sh["crew_ids_json"] or "[]"):
            p_row = conn.execute("SELECT status FROM people WHERE id = ?", (pid,)).fetchone()
            if p_row is None or p_row["status"] != "alive":
                continue
            if pid in seen_crew_ship and seen_crew_ship[pid] != sh["id"]:
                errors.append(
                    f"Person {pid} is listed on crew of both {seen_crew_ship[pid]} and {sh['id']}"
                )
            else:
                seen_crew_ship[pid] = str(sh["id"])

    # 6. No open or active job may belong to a deceased employer (except an active berth on an already-underway ship)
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
        errors.append(f"Job {ej['id']} remains {ej['status']} for deceased employer {ej['employer_id']}")

    return errors
