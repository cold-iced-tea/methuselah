"""Facts and per-person immutable knowledge claims with pre-lookup visibility filtering."""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from methuselah.events import EventLog, canonical_json


class KnowledgeError(ValueError):
    """Raised when a knowledge operation violates provenance or visibility rules."""


def register_knowledge_handlers(event_log: EventLog) -> None:
    """Register event projectors for world facts, tracked attributes, and immutable per-person claims."""
    event_log.register("fact_recorded", _apply_fact_recorded)
    event_log.register("fact_updated", _apply_fact_updated)
    event_log.register("facts_retired", _apply_facts_retired)
    event_log.register("physical_value_changed", _apply_physical_value_changed)
    event_log.register("attribute_set", _apply_attribute_set)
    event_log.register("knowledge_claimed", _apply_knowledge_claimed)


def _apply_fact_recorded(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    about = p.get("about", [])
    subject_id = p.get("subject_id") or (about[0] if about else None)
    visibility = p.get("visibility")
    if visibility is None:
        visibility = "hidden" if p.get("hidden", False) else "public"
    existing = conn.execute("SELECT opaque_ref FROM facts WHERE id = ?", (p["fact_id"],)).fetchone()
    opaque_ref = str(p.get("opaque_ref") or "").strip()
    if not opaque_ref and existing is not None and existing["opaque_ref"]:
        opaque_ref = str(existing["opaque_ref"])
    meta_row = conn.execute("SELECT value FROM state_meta WHERE key = 'next_note_ref_num'").fetchone()
    cur_num = int(meta_row["value"]) if (meta_row and str(meta_row["value"]).isdigit()) else 1
    if not opaque_ref:
        opaque_ref = f"note-{cur_num}"
        conn.execute(
            "INSERT OR REPLACE INTO state_meta (key, value) VALUES ('next_note_ref_num', ?)",
            (str(cur_num + 1),),
        )
    elif opaque_ref.startswith("note-"):
        tail = opaque_ref[5:]
        if tail.isdigit() and int(tail) >= cur_num:
            conn.execute(
                "INSERT OR REPLACE INTO state_meta (key, value) VALUES ('next_note_ref_num', ?)",
                (str(int(tail) + 1),),
            )
    conn.execute(
        """
        INSERT OR REPLACE INTO facts (
            id, opaque_ref, category, visibility, subject_id, situation_id, about_json, summary,
            is_true, details_json, created_event_seq, updated_event_seq
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            p["fact_id"],
            opaque_ref,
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


def _apply_facts_retired(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    """Remove obsolete default-cast facts and claims replaced during `--recast` setup."""
    for fid in event["payload"].get("fact_ids", []):
        if not fid:
            continue
        conn.execute("DELETE FROM knowledge_claims WHERE fact_id = ?", (fid,))
        conn.execute("DELETE FROM facts WHERE id = ?", (fid,))


def _apply_physical_value_changed(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    fact_id = p.get("fact_id")
    if fact_id:
        row = conn.execute("SELECT * FROM facts WHERE id = ?", (fact_id,)).fetchone()
        if row is not None:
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
    subject_id = p.get("subject_id") or fact_id
    if subject_id:
        conn.execute(
            """
            INSERT OR REPLACE INTO attributes (subject_id, key, value_json, updated_event_seq)
            VALUES (?, ?, ?, ?)
            """,
            (subject_id, p["field"], canonical_json(p["new_value"]), event["seq"]),
        )


def _apply_attribute_set(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        """
        INSERT OR REPLACE INTO attributes (subject_id, key, value_json, updated_event_seq)
        VALUES (?, ?, ?, ?)
        """,
        (p["subject_id"], p["key"], canonical_json(p["value"]), event["seq"]),
    )


def get_attribute(conn: sqlite3.Connection, subject_id: str, key: str, default: Any = None) -> Any:
    row = conn.execute(
        "SELECT value_json FROM attributes WHERE subject_id = ? AND key = ?",
        (subject_id, key),
    ).fetchone()
    if row is not None:
        return json.loads(row["value_json"])
    fact_row = conn.execute("SELECT details_json FROM facts WHERE id = ?", (subject_id,)).fetchone()
    if fact_row is not None:
        details = json.loads(fact_row["details_json"])
        if key in details:
            return details[key]
    return default


def parse_source_spec(source: str, source_person_id: str | None = None) -> tuple[str, str, str | None]:
    """Parse structured VOCABULARY.md source strings like 'told_by:petra-solis' or 'witnessed:patient-margin'."""
    text = (source or "").strip()
    if not text:
        return "", "", source_person_id
    if ":" in text:
        prefix, rest = text.split(":", 1)
        stype = prefix.strip().lower()
        if stype == "told_by":
            return "told_by", text, source_person_id or rest.strip()
        return stype, text, source_person_id
    return text.lower(), text, source_person_id


def _apply_knowledge_claimed(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    """Append an immutable knowledge claim for a person."""
    p = event["payload"]
    raw_source = p.get("source_type") or p.get("source") or ""
    source_type, source_detail, inferred_person = parse_source_spec(
        raw_source, p.get("source_person_id")
    )
    if not source_type:
        raise KnowledgeError("knowledge_claimed event requires source_type")
    if p.get("source_detail"):
        source_detail = p["source_detail"]
    # Finding 15: Always canonicalize `told_by` source identity per speaker so
    # ordinary `talk` and `learn_fact(source="told_by:<id>")` collapse to one source.
    if source_type == "told_by" and inferred_person:
        source_detail = f"told_by:{inferred_person}"

    fact_row = conn.execute(
        "SELECT id, summary, is_true FROM facts WHERE id = ?",
        (p["fact_id"],),
    ).fetchone()
    if fact_row is None:
        raise KnowledgeError(f"Unknown fact for knowledge_claimed: {p['fact_id']}")

    raw_belief = p.get("belief")
    belief_bool: int | None = None
    if raw_belief is None:
        belief_bool = 1 if bool(fact_row["is_true"]) else 0
        belief_text = fact_row["summary"] if belief_bool else f"Believes false: {fact_row['summary']}"
    elif isinstance(raw_belief, bool):
        belief_bool = 1 if raw_belief else 0
        belief_text = fact_row["summary"] if raw_belief else f"Believes false: {fact_row['summary']}"
    else:
        belief_text = str(raw_belief)
        if "belief_bool" in p and p["belief_bool"] is not None:
            belief_bool = 1 if p["belief_bool"] else 0

    if source_type == "told_by":
        if not inferred_person:
            raise KnowledgeError("told_by claim requires a source person")
        if inferred_person == p["person_id"]:
            raise KnowledgeError("A person cannot learn a fact via told_by themselves")
        has_people = conn.execute("SELECT 1 FROM people LIMIT 1").fetchone() is not None
        if has_people:
            speaker = conn.execute("SELECT id FROM people WHERE id = ?", (inferred_person,)).fetchone()
            if speaker is None:
                raise KnowledgeError(f"told_by speaker does not exist: {inferred_person}")
            if not person_knows(conn, inferred_person, p["fact_id"]):
                raise KnowledgeError(
                    f"told_by speaker {inferred_person} does not know fact {p['fact_id']}"
                )

    is_accurate = p.get("is_accurate")
    if is_accurate is None:
        if belief_bool is not None:
            is_accurate = bool(belief_bool) == bool(fact_row["is_true"])
        else:
            is_accurate = bool(fact_row["is_true"]) and (belief_text == fact_row["summary"])

    willing_when_json = (
        canonical_json(p["willing_when"])
        if "willing_when" in p and p["willing_when"] is not None
        else None
    )

    conn.execute(
        """
        INSERT INTO knowledge_claims (
            person_id, fact_id, belief, belief_bool, confidence, is_accurate,
            source_type, source_detail, source_person_id, keep_source_private,
            willing_when_json, source_event_seq, learned_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            p["person_id"],
            p["fact_id"],
            belief_text,
            belief_bool,
            p.get("confidence", "certain"),
            1 if is_accurate else 0,
            source_type,
            source_detail,
            inferred_person,
            1 if p.get("keep_source_private", False) else 0,
            willing_when_json,
            event["seq"],
            p.get("learned_at") or event["sim_time"],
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
            SELECT c.id, c.person_id, c.fact_id, c.belief, c.belief_bool, c.confidence, c.is_accurate,
                   c.source_type, c.source_detail, c.source_person_id, c.keep_source_private,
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
            SELECT c.id, c.person_id, c.fact_id, c.belief, c.belief_bool, c.confidence, c.is_accurate,
                   c.source_type, c.source_detail, c.source_person_id, c.keep_source_private,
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
        if item["belief_bool"] is not None:
            item["belief_bool"] = bool(item["belief_bool"])
        result.append(item)
    return result


def person_knows(conn: sqlite3.Connection, person_id: str, fact_id: str) -> bool:
    """Return True iff person_id holds at least one claim for fact_id."""
    row = conn.execute(
        "SELECT 1 FROM knowledge_claims WHERE person_id = ? AND fact_id = ? LIMIT 1",
        (person_id, fact_id),
    ).fetchone()
    return row is not None


def canonical_source_key(
    source_type: Any,
    source_detail: Any = "",
    source_person_id: Any = None,
) -> tuple[str, str, str]:
    """Canonicalize a claim's source identity (collapsing told_by spellings per speaker)."""
    st = str(source_type or "").strip().lower()
    sp = str(source_person_id or "").strip()
    sd = str(source_detail or "").strip()
    if st == "told_by" and sp:
        return ("told_by", f"told_by:{sp}", sp)
    if st == "told_by" and sd.lower().startswith("told_by:"):
        inferred = sd.split(":", 1)[1].strip()
        if inferred:
            return ("told_by", f"told_by:{inferred}", inferred)
    return (st, sd, sp)


def has_identical_claim(
    conn: sqlite3.Connection,
    *,
    person_id: str,
    fact_id: str,
    belief: str,
    source_type: str,
    source_detail: str = "",
    source_person_id: str | None = None,
    keep_source_private: bool | None = None,
) -> bool:
    """Check whether the LATEST claim for this canonical source already matches (Finding 15).

    Comparing only against the latest claim ensures privacy flips (private -> public -> private)
    are never suppressed by an older superseded historical row.
    """
    target_key = canonical_source_key(source_type, source_detail, source_person_id)
    rows = conn.execute(
        """
        SELECT id, belief, source_type, source_detail, source_person_id, keep_source_private
        FROM knowledge_claims
        WHERE person_id = ? AND fact_id = ?
        ORDER BY id DESC
        """,
        (person_id, fact_id),
    ).fetchall()
    latest_for_source = None
    for r in rows:
        if canonical_source_key(r["source_type"], r["source_detail"], r["source_person_id"]) == target_key:
            latest_for_source = r
            break
    if latest_for_source is None:
        return False
    if str(latest_for_source["belief"]) != str(belief):
        return False
    if keep_source_private is not None:
        if bool(latest_for_source["keep_source_private"]) != bool(keep_source_private):
            return False
    return True


def fact_note_ref(conn: sqlite3.Connection, fact_id: str) -> str:
    """Return the save-stable opaque note ref (e.g. 'note-4') for a fact."""
    row = conn.execute("SELECT opaque_ref FROM facts WHERE id = ?", (fact_id,)).fetchone()
    if row is not None and row["opaque_ref"]:
        return str(row["opaque_ref"])
    return fact_id


def resolve_visible_fact_id(
    conn: sqlite3.Connection,
    player_id: str,
    fact_query: str,
    *,
    storyteller: bool = False,
) -> str | None:
    """Resolve either a fact ID or an opaque note ref ('note-4') within the viewer's visible facts."""
    q = (fact_query or "").strip()
    if not q:
        return None
    q_low = q.lower()
    if storyteller:
        row = conn.execute(
            "SELECT id FROM facts WHERE id = ? OR lower(opaque_ref) = ? LIMIT 1",
            (q, q_low),
        ).fetchone()
        return str(row["id"]) if row is not None else None
    row = conn.execute(
        """
        SELECT f.id
        FROM facts f
        WHERE (f.id = ? OR lower(f.opaque_ref) = ?)
          AND (
              f.visibility = 'public'
              OR EXISTS (
                  SELECT 1 FROM knowledge_claims c
                  WHERE c.person_id = ? AND c.fact_id = f.id
              )
          )
        LIMIT 1
        """,
        (q, q_low, player_id),
    ).fetchone()
    return str(row["id"]) if row is not None else None


def player_visible_fact_lookup(
    conn: sqlite3.Connection,
    player_id: str,
    fact_id: str,
) -> dict[str, Any] | None:
    """Pre-lookup filtered fact lookup for player-safe commands.

    Accepts either a real fact_id or an opaque note ref (e.g. 'note-4').
    Returns ONLY the viewer's own belief and disclosed source (never global about,
    details, live truth, or private sources). Respects per-source privacy updates.
    Returns None for BOTH unknown IDs and unlearned hidden IDs.
    """
    real_fact_id = resolve_visible_fact_id(conn, player_id, fact_id, storyteller=False)
    if real_fact_id is None:
        return None
    note_ref = fact_note_ref(conn, real_fact_id)

    claims = person_claims(conn, player_id, real_fact_id)
    if claims:
        latest_by_source: dict[tuple[str, str, str], dict[str, Any]] = {}
        for c in claims:
            key = canonical_source_key(
                c.get("source_type"),
                c.get("source_detail"),
                c.get("source_person_id"),
            )
            latest_by_source[key] = c
        eff_claims = sorted(latest_by_source.values(), key=lambda c: int(c["id"]))
        non_priv = [c for c in eff_claims if not c["keep_source_private"]]
        chosen = non_priv[-1] if non_priv else eff_claims[-1]
        if chosen["keep_source_private"]:
            src = "private source"
        elif chosen["source_type"] == "told_by" and chosen.get("source_person_id"):
            src = f"told_by:{chosen['source_person_id']}"
        else:
            src = chosen.get("source_detail") or chosen["source_type"]
        return {
            "id": real_fact_id,
            "note": note_ref,
            "belief": claims[-1]["belief"],
            "source": src,
            "learned_at": chosen["learned_at"],
        }

    row = conn.execute(
        "SELECT id, summary FROM facts WHERE id = ? AND visibility = 'public'",
        (real_fact_id,),
    ).fetchone()
    if row is None:
        return None
    return {
        "id": row["id"],
        "note": note_ref,
        "belief": row["summary"],
        "source": "public",
        "learned_at": None,
    }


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


_TOPIC_SYNONYM_GROUPS: tuple[frozenset[str], ...] = (
    frozenset({"bot", "robot", "mech"}),
    frozenset({"bed", "bunk", "pod"}),
    frozenset({"price", "cost", "fee", "charge", "rate"}),
    frozenset({"wage", "pay", "salary"}),
    frozenset({"rumour", "rumor", "gossip"}),
    frozenset({"cert", "certificate", "license", "licence"}),
    frozenset({"mother", "mum", "mom"}),
    frozenset({"parcel", "package", "delivery"}),
    frozenset({"repair", "fix"}),
    frozenset({"recording", "reading", "readings", "log"}),
    frozenset({"quit", "left", "walked"}),
    frozenset({"defence", "defense"}),
    frozenset({"neighbour", "neighbor"}),
    frozenset({"filing", "docket"}),
    frozenset({"vessel", "hauler", "ship"}),
)

_TOPIC_SYNONYMS: dict[str, frozenset[str]] = {}
for _grp in _TOPIC_SYNONYM_GROUPS:
    for _word in _grp:
        _TOPIC_SYNONYMS[_word] = _grp


def _normalize_loose_phrase(text: str) -> str:
    """Normalize case, hyphens, underscores, punctuation, and whitespace for loose matching."""
    cleaned = re.sub(r"[-_/]+", " ", text.strip().lower())
    cleaned = re.sub(r"[^a-z0-9'\s]", " ", cleaned)
    return " ".join(cleaned.split())


def _loose_word_forms(word: str) -> set[str]:
    """Return canonical stem/plural variants of a word >= 3 chars (bot <-> bots, copy <-> copies, fee <-> fees)."""
    w = word.strip().lower()
    if not w:
        return set()
    forms = {w}
    if len(w) >= 3:
        if w.endswith("ies") and len(w) >= 4:
            forms.add(w[:-3] + "y")
        elif w.endswith("y") and len(w) >= 4 and w[-2] not in "aeiou":
            forms.add(w[:-1] + "ies")
        if w.endswith("es") and len(w) >= 4:
            forms.add(w[:-2])
            forms.add(w[:-1])
        elif w.endswith("s") and len(w) >= 4:
            forms.add(w[:-1])
        else:
            forms.add(w + "s")
            forms.add(w + "es")
    return forms


def topic_matches(cond_topic: str, asked_topic: str | None) -> bool:
    """Loose matching for asked_about topics: ignores case, hyphens, spaces, plurals, and common synonyms."""
    if not asked_topic:
        return False
    want_norm = _normalize_loose_phrase(cond_topic)
    asked_norm = _normalize_loose_phrase(asked_topic)
    if not want_norm:
        return True
    if not asked_norm:
        return False
    # Exact normalized phrase or substring match (e.g. "patient-margin" <-> "Patient Margin")
    if re.search(rf"\b{re.escape(want_norm)}\b", asked_norm):
        return True
    if " " in want_norm:
        # Multi-word phrase: allow simple plural on final word (e.g. "day rate" <-> "day rates")
        parts = want_norm.split()
        head = " ".join(parts[:-1])
        for tail_form in _loose_word_forms(parts[-1]):
            cand = f"{head} {tail_form}"
            if re.search(rf"\b{re.escape(cand)}\b", asked_norm):
                return True
        return False

    # Single word: match plurals/stems and common synonyms on word boundaries
    asked_tokens = set(asked_norm.split())
    asked_expanded: set[str] = set()
    for tok in asked_tokens:
        asked_expanded.update(_loose_word_forms(tok))
    want_forms = _loose_word_forms(want_norm)
    if want_forms & asked_expanded:
        return True
    for wf in list(want_forms):
        if wf in _TOPIC_SYNONYMS:
            syn_expanded: set[str] = set()
            for sw in _TOPIC_SYNONYMS[wf]:
                syn_expanded.update(_loose_word_forms(sw))
            if syn_expanded & asked_expanded:
                return True
    return False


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
        if row["source_type"] == "told_by":
            speaker_id = row["source_person_id"]
            if not speaker_id:
                errors.append(
                    f"Claim {row['id']} has source_type='told_by' without source_person_id"
                )
            elif speaker_id == row["person_id"]:
                errors.append(f"Claim {row['id']} has told_by pointing to self ({speaker_id})")
            else:
                has_people = conn.execute("SELECT 1 FROM people LIMIT 1").fetchone() is not None
                if has_people:
                    sp = conn.execute("SELECT id FROM people WHERE id = ?", (speaker_id,)).fetchone()
                    if sp is None:
                        errors.append(f"Claim {row['id']} cites non-existent speaker {speaker_id}")
                    else:
                        sp_claim = conn.execute(
                            """
                            SELECT 1 FROM knowledge_claims
                            WHERE person_id = ? AND fact_id = ? AND source_event_seq < ?
                            LIMIT 1
                            """,
                            (speaker_id, row["fact_id"], row["source_event_seq"]),
                        ).fetchone()
                        if sp_claim is None:
                            errors.append(
                                f"Claim {row['id']} cites speaker {speaker_id} who had no prior claim on {row['fact_id']}"
                            )
    return errors
