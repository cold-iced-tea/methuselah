"""Append-only event log with hash chain verification and replay dispatch."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from typing import Any, Callable

GENESIS_HASH = "0" * 64


def canonical_json(obj: Any) -> str:
    """Serialize data deterministically for storage and hashing."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def compute_event_hash(
    prev_hash: str,
    sim_time: str,
    event_type: str,
    actor_id: str | None,
    location_id: str | None,
    visibility: str,
    payload_json: str,
) -> str:
    """Compute SHA-256 chain hash for an event."""
    h = hashlib.sha256()
    parts = [
        prev_hash,
        sim_time,
        event_type,
        actor_id or "",
        location_id or "",
        visibility,
        payload_json,
    ]
    h.update("\x1e".join(parts).encode("utf-8"))
    return h.hexdigest()


class EventLog:
    """Manages append-only events and dispatches them to state projectors."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self._handlers: dict[str, list[Callable[[sqlite3.Connection, dict[str, Any]], None]]] = {}

    def register(
        self,
        event_type: str,
        handler: Callable[[sqlite3.Connection, dict[str, Any]], None],
    ) -> None:
        """Register a pure projector handler for an event type."""
        self._handlers.setdefault(event_type, []).append(handler)

    def last_hash(self) -> str:
        row = self.conn.execute(
            "SELECT event_hash FROM events ORDER BY seq DESC LIMIT 1"
        ).fetchone()
        return row["event_hash"] if row else GENESIS_HASH

    def last_seq(self) -> int:
        row = self.conn.execute("SELECT MAX(seq) AS m FROM events").fetchone()
        return int(row["m"]) if row and row["m"] is not None else 0

    def append(
        self,
        *,
        sim_time: str,
        event_type: str,
        payload: dict[str, Any],
        actor_id: str | None = None,
        location_id: str | None = None,
        visibility: str = "public",
        apply: bool = True,
    ) -> dict[str, Any]:
        """Atomically append an event and project it into derived tables using a savepoint."""
        payload_json = canonical_json(payload)
        sp_name = f"ev_append_{id(self)}"
        self.conn.execute(f"SAVEPOINT {sp_name}")
        try:
            prev_hash = self.last_hash()
            event_hash = compute_event_hash(
                prev_hash, sim_time, event_type, actor_id, location_id, visibility, payload_json
            )
            cur = self.conn.execute(
                """
                INSERT INTO events (
                    sim_time, event_type, actor_id, location_id, visibility,
                    payload_json, prev_hash, event_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sim_time,
                    event_type,
                    actor_id,
                    location_id,
                    visibility,
                    payload_json,
                    prev_hash,
                    event_hash,
                ),
            )
            event = {
                "seq": int(cur.lastrowid),
                "sim_time": sim_time,
                "event_type": event_type,
                "actor_id": actor_id,
                "location_id": location_id,
                "visibility": visibility,
                "payload": json.loads(payload_json),
                "prev_hash": prev_hash,
                "event_hash": event_hash,
            }
            if apply:
                self.apply_event(event)
            self.conn.execute(f"RELEASE SAVEPOINT {sp_name}")
            return event
        except BaseException:
            self.conn.execute(f"ROLLBACK TO SAVEPOINT {sp_name}")
            self.conn.execute(f"RELEASE SAVEPOINT {sp_name}")
            raise

    def apply_event(self, event: dict[str, Any]) -> None:
        """Apply a single event to all registered handlers."""
        handlers = self._handlers.get(event["event_type"], [])
        for handler in handlers:
            handler(self.conn, event)

    def iter_events(self, since_seq: int = 0) -> list[dict[str, Any]]:
        """Read events in sequence order."""
        rows = self.conn.execute(
            "SELECT * FROM events WHERE seq > ? ORDER BY seq ASC",
            (since_seq,),
        ).fetchall()
        result = []
        for r in rows:
            result.append(
                {
                    "seq": int(r["seq"]),
                    "sim_time": r["sim_time"],
                    "event_type": r["event_type"],
                    "actor_id": r["actor_id"],
                    "location_id": r["location_id"],
                    "visibility": r["visibility"],
                    "payload": json.loads(r["payload_json"]),
                    "payload_json": r["payload_json"],
                    "prev_hash": r["prev_hash"],
                    "event_hash": r["event_hash"],
                }
            )
        return result

    def replay_all(self) -> int:
        """Replay every event in the log through registered projectors."""
        events = self.iter_events()
        for ev in events:
            self.apply_event(ev)
        return len(events)

    def verify_chain(self) -> list[str]:
        """Verify monotonic sequence numbers and SHA-256 hash chain."""
        errors: list[str] = []
        expected_prev = GENESIS_HASH
        expected_seq = 1
        for ev in self.iter_events():
            if ev["seq"] != expected_seq:
                errors.append(
                    f"Event sequence gap: expected {expected_seq}, found {ev['seq']}"
                )
            if ev["prev_hash"] != expected_prev:
                errors.append(f"Event {ev['seq']} prev_hash mismatch")
            recomputed = compute_event_hash(
                ev["prev_hash"],
                ev["sim_time"],
                ev["event_type"],
                ev["actor_id"],
                ev["location_id"],
                ev["visibility"],
                ev["payload_json"],
            )
            if recomputed != ev["event_hash"]:
                errors.append(f"Event {ev['seq']} event_hash mismatch (corrupted payload)")
            expected_prev = ev["event_hash"]
            expected_seq = ev["seq"] + 1
        return errors
