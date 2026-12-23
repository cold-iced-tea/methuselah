"""Facts and per-person immutable knowledge claims with pre-lookup visibility filtering."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from methuselah.events import EventLog, canonical_json


class KnowledgeError(ValueError):
    """Raised when a knowledge operation violates provenance or visibility rules."""


def register_knowledge_handlers(event_log: EventLog) -> None:
    """Register event projectors for world facts and immutable per-person claims."""
    event_log.register("fact_recorded", _apply_fact_recorded)
    event_log.register("fact_updated", _apply_fact_updated)
    event_log.register("physical_value_changed", _apply_physical_value_changed)
    event_log.register("knowledge_claimed", _apply_knowledge_claimed)


def _apply_fact_recorded(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    about = p.get("about", [])
    subject_id = p.get("subject_id") or (about[0] if about else None)
    visibility = p.get("visibility")
    if visibility is None:
        visibility = "hidden" if p.get("hidden", False) else "public"
    conn.execute(
        """
        INSERT OR REPLACE INTO facts (
            id, category, visibility, subject_id, situation_id, about_json, summary,
            is_true, details_json, created_event_seq, updated_event_seq
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            p["fact_id"],
            p.get("category", "world"),
            visibility,
            subject_id,
            p.get("situation_id"),
            canonical_json(about),
            p["summary"],
            1 if p.get("is_true", True) else 0,
            canonical_json(p.get("details", {})),
            event["seq"],
            event["seq"],
        ),
    )


def _apply_fact_updated(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    fact_id = p["fact_id"]
    row = conn.execute("SELECT * FROM facts WHERE id = ?", (fact_id,)).fetchone()
    if row is None:
        raise KnowledgeError(f"Cannot update unknown fact: {fact_id}")

    summary = p.get("summary", row["summary"])
    visibility = p.get("visibility")
    if visibility is None:
        if "hidden" in p:
            visibility = "hidden" if p["hidden"] else "public"
        else:
            visibility = row["visibility"]
    is_true = 1 if p.get("is_true", bool(row["is_true"])) else 0
    existing_details = json.loads(row["details_json"])
    if "details" in p and isinstance(p["details"], dict):
        existing_details.update(p["details"])
    about_json = canonical_json(p["about"]) if "about" in p else row["about_json"]

    conn.execute(
        """
        UPDATE facts
        SET summary = ?, visibility = ?, is_true = ?, details_json = ?,
            about_json = ?, updated_event_seq = ?
        WHERE id = ?
        """,
        (
            summary,
            visibility,
            is_true,
            canonical_json(existing_details),
            about_json,
            event["seq"],
            fact_id,
        ),
    )


def _apply_physical_value_changed(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    fact_id = p.get("fact_id")
    if not fact_id:
        return
    row = conn.execute("SELECT * FROM facts WHERE id = ?", (fact_id,)).fetchone()
    if row is None:
        return
    details = json.loads(row["details_json"])
    details[p["field"]] = p["new_value"]
    summary = p.get("summary", row["summary"])
    conn.execute(
        """
        UPDATE facts
        SET details_json = ?, summary = ?, updated_event_seq = ?
        WHERE id = ?
        """,
        (canonical_json(details), summary, event["seq"], fact_id),
    )


def _apply_knowledge_claimed(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    """Append an immutable knowledge claim for a person."""
    p = event["payload"]
    if not p.get("source_type"):
        raise KnowledgeError("knowledge_claimed event requires source_type")
    fact_row = conn.execute(
        "SELECT id, summary, is_true FROM facts WHERE id = ?",
        (p["fact_id"],),
    ).fetchone()
    if fact_row is None:
        raise KnowledgeError(f"Unknown fact for knowledge_claimed: {p['fact_id']}")

    belief = p.get("belief") or fact_row["summary"]
    is_accurate = p.get("is_accurate")
    if is_accurate is None:
        is_accurate = bool(fact_row["is_true"]) and (belief == fact_row["summary"])

    willing_when_json = (
        canonical_json(p["willing_when"])
        if "willing_when" in p and p["willing_when"] is not None
        else None
    )

    conn.execute(
        """
        INSERT INTO knowledge_claims (
            person_id, fact_id, belief, confidence, is_accurate,
            source_type, source_person_id, keep_source_private,
            willing_when_json, source_event_seq, learned_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            p["person_id"],
            p["fact_id"],
            belief,
            p.get("confidence", "certain"),
            1 if is_accurate else 0,
            p["source_type"],
            p.get("source_person_id"),
            1 if p.get("keep_source_private", False) else 0,
            willing_when_json,
            event["seq"],
            event["sim_time"],
        ),
    )


def person_claims(
    conn: sqlite3.Connection,
    person_id: str,
    fact_id: str | None = None,
) -> list[dict[str, Any]]:
    """Return immutable claims held by person_id (optionally filtered to one fact_id)."""
    if fact_id is not None:
        rows = conn.execute(
            """
            SELECT c.id, c.person_id, c.fact_id, c.belief, c.confidence, c.is_accurate,
                   c.source_type, c.source_person_id, c.keep_source_private,
                   c.willing_when_json, c.source_event_seq, c.learned_at,
                   f.category, f.visibility, f.subject_id, f.situation_id, f.about_json
            FROM knowledge_claims c
            JOIN facts f ON f.id = c.fact_id
            WHERE c.person_id = ? AND c.fact_id = ?
            ORDER BY c.id ASC
            """,
            (person_id, fact_id),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT c.id, c.person_id, c.fact_id, c.belief, c.confidence, c.is_accurate,
                   c.source_type, c.source_person_id, c.keep_source_private,
                   c.willing_when_json, c.source_event_seq, c.learned_at,
                   f.category, f.visibility, f.subject_id, f.situation_id, f.about_json
            FROM knowledge_claims c
            JOIN facts f ON f.id = c.fact_id
            WHERE c.person_id = ?
            ORDER BY c.id ASC
            """,
            (person_id,),
        ).fetchall()

    result = []
    for r in rows:
        item = dict(r)
        item["about"] = json.loads(item.pop("about_json"))
        ww = item.pop("willing_when_json")
        item["willing_when"] = json.loads(ww) if ww is not None else None
        item["keep_source_private"] = bool(item["keep_source_private"])
        item["is_accurate"] = bool(item["is_accurate"])
        result.append(item)
    return result


def person_knows(conn: sqlite3.Connection, person_id: str, fact_id: str) -> bool:
    """Return True iff person_id holds at least one claim for fact_id."""
    row = conn.execute(
        "SELECT 1 FROM knowledge_claims WHERE person_id = ? AND fact_id = ? LIMIT 1",
        (person_id, fact_id),
    ).fetchone()
    return row is not None


def has_identical_claim(
    conn: sqlite3.Connection,
    *,
    person_id: str,
    fact_id: str,
    belief: str,
    source_type: str,
    source_person_id: str | None,
) -> bool:
    """Check whether this exact claim already exists (avoids spamming identical repeats)."""
    row = conn.execute(
        """
        SELECT 1 FROM knowledge_claims
        WHERE person_id = ? AND fact_id = ? AND belief = ? AND source_type = ?
          AND COALESCE(source_person_id, '') = COALESCE(?, '')
        LIMIT 1
        """,
        (person_id, fact_id, belief, source_type, source_person_id),
    ).fetchone()
    return row is not None


def player_visible_fact_lookup(
    conn: sqlite3.Connection,
    player_id: str,
    fact_id: str,
) -> dict[str, Any] | None:
    """Pre-lookup filtered fact lookup for player-safe commands.

    Returns None for BOTH non-existent facts AND hidden facts the player has not learned,
    ensuring callers produce the exact same refusal for both.
    """
    row = conn.execute(
        """
        SELECT f.*
        FROM facts f
        WHERE f.id = ?
          AND (
              f.visibility = 'public'
              OR EXISTS (
                  SELECT 1 FROM knowledge_claims c
                  WHERE c.person_id = ? AND c.fact_id = f.id
              )
          )
        """,
        (fact_id, player_id),
    ).fetchone()
    if row is None:
        return None
    item = dict(row)
    item["about"] = json.loads(item.pop("about_json"))
    item["details"] = json.loads(item.pop("details_json"))
    item["is_true"] = bool(item["is_true"])
    return item


def player_visible_fact_ids(conn: sqlite3.Connection, player_id: str) -> set[str]:
    """Return the exact set of fact IDs visible to player_id (public or claimed)."""
    rows = conn.execute(
        """
        SELECT id FROM facts WHERE visibility = 'public'
        UNION
        SELECT fact_id AS id FROM knowledge_claims WHERE person_id = ?
        """,
        (player_id,),
    ).fetchall()
    return {r["id"] for r in rows}


def evaluate_willing_when(
    willing_when: Any,
    *,
    conn: sqlite3.Connection,
    npc_id: str,
    player_id: str,
    asked_topic: str | None = None,
) -> bool:
    """Determine whether an NPC is willing to share a claim with the player."""
    if willing_when is None or willing_when is True:
        return True
    if willing_when is False:
        return False

    rel = conn.execute(
        "SELECT trust FROM relationships WHERE person_id = ? AND target_id = ?",
        (npc_id, player_id),
    ).fetchone()
    trust = int(rel["trust"]) if rel else 0

    if isinstance(willing_when, dict):
        if "any" in willing_when:
            return any(
                evaluate_willing_when(
                    sub, conn=conn, npc_id=npc_id, player_id=player_id, asked_topic=asked_topic
                )
                for sub in willing_when["any"]
            )
        if "all" in willing_when:
            return all(
                evaluate_willing_when(
                    sub, conn=conn, npc_id=npc_id, player_id=player_id, asked_topic=asked_topic
                )
                for sub in willing_when["all"]
            )
        if any(k in willing_when for k in ("min_trust", "trust_min", "trust_gte")):
            threshold = int(
                willing_when.get(
                    "min_trust",
                    willing_when.get("trust_min", willing_when.get("trust_gte", 1)),
                )
            )
            if trust < threshold:
                return False
        if "player_knows" in willing_when:
            req = willing_when["player_knows"]
            reqs = req if isinstance(req, list) else [req]
            if not all(person_knows(conn, player_id, fid) for fid in reqs):
                return False
        if "topic" in willing_when:
            if not asked_topic or str(willing_when["topic"]).lower() not in asked_topic.lower():
                return False
        if willing_when.get("asked"):
            if not asked_topic:
                return False
        return True

    text = str(willing_when).strip().lower()
    if text in ("always", "public", "open", "anytime", "yes", "true"):
        return True
    if text in ("never", "secret", "no", "false", "refuse"):
        return False
    if text in ("asked", "if asked", "when asked", "on request"):
        return bool(asked_topic)
    if text in ("trusted", "likes", "liked", "friend", "friendly"):
        return trust >= 1
    if text in ("asked_or_trusted", "asked or trusted", "asked_or_likes", "asked or likes"):
        return bool(asked_topic) or trust >= 1
    if text.startswith("trust>=") or text.startswith("trust >="):
        threshold = int(text.split(">=", 1)[1].strip())
        return trust >= threshold
    if text.startswith("knows:") or text.startswith("player_knows:"):
        fid = text.split(":", 1)[1].strip()
        return person_knows(conn, player_id, fid)
    if "never" in text:
        return False
    if "trust" in text or "like" in text:
        if "or" in text and "ask" in text:
            return trust >= 1 or bool(asked_topic)
        return trust >= 1
    if "ask" in text:
        return bool(asked_topic)
    return True


def verify_knowledge(conn: sqlite3.Connection) -> list[str]:
    """Verify every knowledge claim has a valid source event and valid fact."""
    errors: list[str] = []
    rows = conn.execute("SELECT * FROM knowledge_claims").fetchall()
    for row in rows:
        if not row["source_type"]:
            errors.append(f"Claim {row['id']} missing source_type")
        ev = conn.execute(
            "SELECT seq FROM events WHERE seq = ?",
            (row["source_event_seq"],),
        ).fetchone()
        if ev is None:
            errors.append(
                f"Claim {row['id']} ({row['person_id']} -> {row['fact_id']}) "
                f"references missing event {row['source_event_seq']}"
            )
        fact = conn.execute("SELECT id FROM facts WHERE id = ?", (row["fact_id"],)).fetchone()
        if fact is None:
            errors.append(f"Claim {row['id']} references missing fact {row['fact_id']}")
        if row["source_type"] == "told_by" and not row["source_person_id"]:
            errors.append(
                f"Claim {row['id']} has source_type='told_by' without source_person_id"
            )
    return errors
