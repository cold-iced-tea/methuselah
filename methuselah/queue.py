"""Single ordered due-event queue derived from the append-only event log."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from methuselah.events import EventLog, canonical_json

# Lower number runs earlier at the exact same sim_time.
PRIORITY_CONTRACT = 10
PRIORITY_SCHEDULE = 20
PRIORITY_SHIP = 30
PRIORITY_PRESSURE = 40
PRIORITY_OUTCOME = 50
PRIORITY_OBLIGATION = 60


def register_queue_handlers(event_log: EventLog) -> None:
    """Register event projectors for the single ordered due-event queue."""
    event_log.register("due_event_scheduled", _apply_due_event_scheduled)
    event_log.register("due_event_fired", _apply_due_event_fired)
    event_log.register("due_event_cancelled", _apply_due_event_cancelled)
    event_log.register("due_event_failed", _apply_due_event_failed)


def _apply_due_event_scheduled(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    due_id = p["due_id"]
    existing = conn.execute(
        "SELECT status FROM due_events WHERE id = ?",
        (due_id,),
    ).fetchone()
    if existing is not None and existing["status"] == "pending":
        raise ValueError(f"Duplicate pending due event id: {due_id}")
    conn.execute(
        """
        INSERT OR REPLACE INTO due_events (
            id, due_time, priority, kind, payload_json,
            needs_player_decision, decision_reason, situation_id, status
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending')
        """,
        (
            due_id,
            p["due_time"],
            int(p["priority"]),
            p["kind"],
            canonical_json(p.get("payload", {})),
            1 if p.get("needs_player_decision", False) else 0,
            p.get("decision_reason"),
            p.get("situation_id"),
        ),
    )


def _apply_due_event_fired(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        "UPDATE due_events SET status = 'fired' WHERE id = ?",
        (p["due_id"],),
    )


def _apply_due_event_cancelled(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        "UPDATE due_events SET status = 'cancelled' WHERE id = ? AND status = 'pending'",
        (p["due_id"],),
    )


def _apply_due_event_failed(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        "UPDATE due_events SET status = 'failed' WHERE id = ? AND status = 'pending'",
        (p["due_id"],),
    )


def schedule_due_event(
    event_log: EventLog,
    *,
    sim_time: str,
    due_id: str,
    due_time: str,
    priority: int,
    kind: str,
    payload: dict[str, Any],
    needs_player_decision: bool = False,
    decision_reason: str | None = None,
    situation_id: str | None = None,
) -> dict[str, Any]:
    """Append a due_event_scheduled event to enqueue work at due_time."""
    existing = event_log.conn.execute(
        "SELECT status FROM due_events WHERE id = ?",
        (due_id,),
    ).fetchone()
    if existing is not None and existing["status"] == "pending":
        raise ValueError(f"Due event id '{due_id}' is already pending on the queue")
    return event_log.append(
        sim_time=sim_time,
        event_type="due_event_scheduled",
        actor_id="system",
        visibility="system",
        payload={
            "due_id": due_id,
            "due_time": due_time,
            "priority": int(priority),
            "kind": kind,
            "payload": payload,
            "needs_player_decision": bool(needs_player_decision),
            "decision_reason": decision_reason,
            "situation_id": situation_id,
        },
    )


def mark_due_event_fired(
    event_log: EventLog,
    *,
    sim_time: str,
    due_id: str,
) -> dict[str, Any]:
    return event_log.append(
        sim_time=sim_time,
        event_type="due_event_fired",
        actor_id="system",
        visibility="system",
        payload={"due_id": due_id},
    )


def cancel_due_event(
    event_log: EventLog,
    *,
    sim_time: str,
    due_id: str,
    reason: str = "",
) -> dict[str, Any]:
    return event_log.append(
        sim_time=sim_time,
        event_type="due_event_cancelled",
        actor_id="system",
        visibility="system",
        payload={"due_id": due_id, "reason": reason},
    )


def mark_due_event_failed(
    event_log: EventLog,
    *,
    sim_time: str,
    due_id: str,
    kind: str = "",
    reason: str = "",
) -> dict[str, Any]:
    return event_log.append(
        sim_time=sim_time,
        event_type="due_event_failed",
        actor_id="system",
        visibility="system",
        payload={"due_id": due_id, "kind": kind, "reason": reason},
    )


def cancel_pending_by_situation(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    situation_id: str,
    reason: str = "situation_resolved",
) -> list[str]:
    rows = conn.execute(
        """
        SELECT id FROM due_events
        WHERE status = 'pending' AND situation_id = ?
        ORDER BY due_time ASC, priority ASC, id ASC
        """,
        (situation_id,),
    ).fetchall()
    cancelled: list[str] = []
    for row in rows:
        cancel_due_event(event_log, sim_time=sim_time, due_id=row["id"], reason=reason)
        cancelled.append(row["id"])
    return cancelled


def cancel_pending_by_prefix(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    prefix: str,
    reason: str = "",
) -> list[str]:
    rows = conn.execute(
        """
        SELECT id FROM due_events
        WHERE status = 'pending' AND id LIKE ?
        ORDER BY due_time ASC, priority ASC, id ASC
        """,
        (f"{prefix}%",),
    ).fetchall()
    cancelled: list[str] = []
    for row in rows:
        cancel_due_event(event_log, sim_time=sim_time, due_id=row["id"], reason=reason)
        cancelled.append(row["id"])
    return cancelled


def next_due_event(
    conn: sqlite3.Connection,
    *,
    up_to_time: str | None = None,
) -> dict[str, Any] | None:
    """Fetch the next pending due event sorted by (due_time, priority, id)."""
    if up_to_time is not None:
        row = conn.execute(
            """
            SELECT * FROM due_events
            WHERE status = 'pending' AND due_time <= ?
            ORDER BY due_time ASC, priority ASC, id ASC
            LIMIT 1
            """,
            (up_to_time,),
        ).fetchone()
    else:
        row = conn.execute(
            """
            SELECT * FROM due_events
            WHERE status = 'pending'
            ORDER BY due_time ASC, priority ASC, id ASC
            LIMIT 1
            """
        ).fetchone()
    if row is None:
        return None
    item = dict(row)
    raw_payload = item.pop("payload_json")
    try:
        parsed = json.loads(raw_payload)
        if not isinstance(parsed, dict):
            item["payload"] = {"_malformed_payload_error": "Queued payload must be a JSON object"}
        else:
            item["payload"] = parsed
    except (ValueError, TypeError) as exc:
        item["payload"] = {"_malformed_payload_error": f"Malformed queued payload JSON: {exc}"}
    item["needs_player_decision"] = bool(item["needs_player_decision"])
    return item
