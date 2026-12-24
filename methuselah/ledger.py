"""Double-entry ledger and debt tracking derived purely from events."""

from __future__ import annotations

import sqlite3
from typing import Any

from methuselah.events import EventLog


class LedgerError(ValueError):
    """Raised when a ledger operation violates accounting invariants."""


def register_ledger_handlers(event_log: EventLog) -> None:
    """Register event projectors for accounts, journal entries, and debts."""
    event_log.register("account_created", _apply_account_created)
    event_log.register("ledger_posted", _apply_ledger_posted)
    event_log.register("debt_created", _apply_debt_created)
    event_log.register("debt_reduced", _apply_debt_reduced)
    event_log.register("debt_defaulted", _apply_debt_defaulted)
    event_log.register("debt_settled_by_merger", _apply_debt_settled_by_merger)


def _apply_account_created(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        """
        INSERT INTO accounts (id, owner_type, owner_id, name, allow_negative, balance)
        VALUES (?, ?, ?, ?, ?, 0)
        """,
        (
            p["account_id"],
            p["owner_type"],
            p.get("owner_id"),
            p["name"],
            1 if p.get("allow_negative", False) else 0,
        ),
    )


def _apply_ledger_posted(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    lines = p["lines"]
    if len(lines) < 2:
        raise LedgerError("A double-entry journal entry requires at least two lines")
    total = sum(int(line["delta"]) for line in lines)
    if total != 0:
        raise LedgerError(f"Unbalanced ledger entry (sum={total})")

    cur = conn.execute(
        """
        INSERT INTO ledger_entries (event_seq, sim_time, entry_type, description)
        VALUES (?, ?, ?, ?)
        """,
        (
            event["seq"],
            event["sim_time"],
            p["entry_type"],
            p["description"],
        ),
    )
    entry_id = int(cur.lastrowid)

    for line in lines:
        account_id = line["account_id"]
        delta = int(line["delta"])
        row = conn.execute(
            "SELECT balance, allow_negative FROM accounts WHERE id = ?",
            (account_id,),
        ).fetchone()
        if row is None:
            raise LedgerError(f"Unknown ledger account: {account_id}")
        new_balance = int(row["balance"]) + delta
        if new_balance < 0 and not row["allow_negative"]:
            raise LedgerError(
                f"Insufficient funds in account {account_id}: "
                f"balance {row['balance']} + delta {delta} < 0"
            )
        conn.execute(
            "INSERT INTO ledger_lines (entry_id, account_id, delta) VALUES (?, ?, ?)",
            (entry_id, account_id, delta),
        )
        conn.execute(
            "UPDATE accounts SET balance = ? WHERE id = ?",
            (new_balance, account_id),
        )


def _apply_debt_created(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        """
        INSERT INTO debts (
            id, debtor_account_id, creditor_account_id, principal, remaining,
            interest_pct, reason, due_at, status, situation_id, contract_id,
            created_event_seq
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'open', ?, ?, ?)
        """,
        (
            p["debt_id"],
            p["debtor_account_id"],
            p["creditor_account_id"],
            int(p["amount"]),
            int(p["amount"]),
            float(p.get("interest_pct", 0.0)),
            p["reason"],
            p.get("due_at"),
            p.get("situation_id"),
            p.get("contract_id"),
            event["seq"],
        ),
    )
    if p.get("increment_counter"):
        row = conn.execute("SELECT value FROM state_meta WHERE key = 'next_debt_num'").fetchone()
        cur = int(row["value"]) if row else 1
        conn.execute(
            "INSERT OR REPLACE INTO state_meta (key, value) VALUES ('next_debt_num', ?)",
            (str(cur + 1),),
        )


def _apply_debt_reduced(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    debt_id = p["debt_id"]
    amount = int(p["amount"])
    row = conn.execute("SELECT remaining, status FROM debts WHERE id = ?", (debt_id,)).fetchone()
    if row is None:
        raise LedgerError(f"Unknown debt: {debt_id}")
    new_remaining = max(0, int(row["remaining"]) - amount)
    new_status = "paid" if new_remaining == 0 else row["status"]
    conn.execute(
        "UPDATE debts SET remaining = ?, status = ? WHERE id = ?",
        (new_remaining, new_status, debt_id),
    )


def _apply_debt_defaulted(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        "UPDATE debts SET status = 'defaulted' WHERE id = ? AND status = 'open'",
        (p["debt_id"],),
    )


def _apply_debt_settled_by_merger(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        "UPDATE debts SET remaining = 0, status = 'paid' WHERE id = ? AND status = 'open'",
        (p["debt_id"],),
    )


def account_balance(conn: sqlite3.Connection, account_id: str) -> int:
    row = conn.execute("SELECT balance FROM accounts WHERE id = ?", (account_id,)).fetchone()
    if row is None:
        raise LedgerError(f"Unknown ledger account: {account_id}")
    return int(row["balance"])


def verify_ledger(conn: sqlite3.Connection) -> list[str]:
    """Verify all double-entry accounting invariants."""
    errors: list[str] = []

    unbalanced = conn.execute(
        """
        SELECT entry_id, SUM(delta) AS s
        FROM ledger_lines
        GROUP BY entry_id
        HAVING s != 0
        """
    ).fetchall()
    for row in unbalanced:
        errors.append(f"Ledger entry {row['entry_id']} is unbalanced (sum={row['s']})")

    total_row = conn.execute("SELECT COALESCE(SUM(delta), 0) AS s FROM ledger_lines").fetchone()
    if int(total_row["s"]) != 0:
        errors.append(f"Global ledger sum is non-zero ({total_row['s']})")

    accounts = conn.execute("SELECT id, balance, allow_negative FROM accounts").fetchall()
    for acc in accounts:
        sum_row = conn.execute(
            "SELECT COALESCE(SUM(delta), 0) AS s FROM ledger_lines WHERE account_id = ?",
            (acc["id"],),
        ).fetchone()
        computed = int(sum_row["s"])
        if computed != int(acc["balance"]):
            errors.append(
                f"Account {acc['id']} balance mismatch: stored={acc['balance']}, lines={computed}"
            )
        if computed < 0 and not acc["allow_negative"]:
            errors.append(f"Account {acc['id']} has unauthorized negative balance {computed}")

    return errors
