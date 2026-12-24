"""Fourteenth additions: validated per-person details and personal requests."""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from methuselah.clock import is_minute_in_range, parse_days_spec, parse_time_of_day_minutes, weekday_and_minutes
from methuselah.operations import RefusalError
from methuselah.refs import protect_player_text, unprotect_player_text

SAFE_INVENTION_SUBJECTS: tuple[str, ...] = (
    "tastes",
    "habits",
    "minor_memories",
    "small_talk",
    "ordinary_objects",
)
SAFE_INVENTION_SUBJECT_SET: frozenset[str] = frozenset(SAFE_INVENTION_SUBJECTS)

_FORBIDDEN_DETAIL_RE = re.compile(
    r"\b(?:"
    # Money, contracts, ledger, economy
    r"scrip|loan|loans|debt|debts|credit|credits|escrow|contract|contracts|mortgage|"
    r"wage|wages|salary|bribe|bribes|tab|slate|ledger|account|bank|owe|owes|owed|"
    r"fee|fees|rent\s+due|prepaid\s+nights?|"
    # Law, civic filings, probate, heirs
    r"law|laws|statute|statutes|probate|will|wills|heir|heirs|estate|estates|"
    r"registry|council|audit|audits|ethics|filing|filings|docket|dockets|"
    r"inspection|inspections|concession|concessions|subpoena|court|warrant|arrest|"
    # Ships, berths, voyages, hulls
    r"ship|ships|hauler|haulers|carrier|carriers|vessel|vessels|berth|berths|"
    r"voyage|voyages|cargo\s+bay|cargo\s+door|airlock|hull|grounded|departed|"
    # Crimes, deaths, investigations, secrets
    r"crime|crimes|criminal|steal|stole|stolen|theft|murder|murdered|kill|killed|"
    r"dead|death|deaths|died|corpse|sabotage|smuggle|smuggling|contraband|"
    r"forged|forgery|altered|tampered|fraud|blackmail|extort|threat|threatened|"
    r"leak|leaks|leaking|seal|seals|pressure\s+readings?|gauge\s+readings?|"
    r"silence\s+clause|non[\s-]disclosure|nda|telemetry|prospectus|orbital\s+drift|"
    r"claim\s+sale|secret|secrets|cover[\s-]up|investigat\w*|"
    # Raw engine IDs / protocol tokens
    r"prop-\d+|prom-\d+|note-\d+|person-\d+|contract-[a-z0-9-]+"
    r")\b",
    re.IGNORECASE,
)

_UNIFORM_DETAIL_REFUSAL = (
    "Cannot record detail: invented details must stay within the safe subjects "
    "(tastes, habits, minor_memories, small_talk, ordinary_objects) and may not invent "
    "about money, law, ships, crimes, deaths, other people's conduct, or investigations."
)


def validate_person_detail(
    conn: sqlite3.Connection,
    *,
    person_id: str,
    subject: str,
    text: str,
) -> tuple[str, str]:
    """Validate an invented per-person detail strictly before storing it.

    Returns (normalized_subject, cleaned_text). Never names hidden entities in error text.
    """
    subj = (subject or "").strip().lower().replace(" ", "_").replace("-", "_")
    if subj not in SAFE_INVENTION_SUBJECT_SET:
        raise RefusalError(
            f"Invalid detail subject {subject!r}. Allowed subjects: {', '.join(SAFE_INVENTION_SUBJECTS)}."
        )
    cleaned = " ".join((text or "").strip().split())
    if not cleaned:
        raise RefusalError("Detail text cannot be empty.")
    if len(cleaned) > 240:
        raise RefusalError("Detail text must be 240 characters or fewer.")
    if "[[person:" in cleaned.lower():
        raise RefusalError(_UNIFORM_DETAIL_REFUSAL)
    if _FORBIDDEN_DETAIL_RE.search(cleaned):
        raise RefusalError(_UNIFORM_DETAIL_REFUSAL)

    # Reject any reference to a ship name (uniform refusal, never reveals ship list)
    low = cleaned.lower()
    for srow in conn.execute("SELECT name FROM ships").fetchall():
        sname = str(srow["name"] or "").strip().lower()
        if sname and len(sname) >= 4 and re.search(rf"\b{re.escape(sname)}\b", low):
            raise RefusalError(_UNIFORM_DETAIL_REFUSAL)

    # Strip known place names before checking whether another resident is named
    # (so harmless mentions like "Wanjiru's Counter" as a place don't falsely fail,
    # while inventing about another resident's conduct is always rejected).
    place_scrubbed = low
    for prow in conn.execute("SELECT name FROM places").fetchall():
        pname = str(prow["name"] or "").strip().lower()
        if pname and len(pname) >= 4:
            place_scrubbed = re.sub(rf"\b{re.escape(pname)}\b", " ", place_scrubbed)

    for rrow in conn.execute("SELECT id, name FROM people WHERE id != ? AND is_player = 0", (person_id,)).fetchall():
        rname = str(rrow["name"] or "").strip().lower()
        if not rname:
            continue
        if len(rname) >= 4 and re.search(rf"\b{re.escape(rname)}\b", place_scrubbed):
            raise RefusalError(_UNIFORM_DETAIL_REFUSAL)
        for part in re.findall(r"[a-z]+", rname):
            if len(part) >= 4 and part not in ("captain", "doctor") and re.search(rf"\b{re.escape(part)}\b", place_scrubbed):
                raise RefusalError(_UNIFORM_DETAIL_REFUSAL)

    return subj, cleaned


def person_details_list(conn: sqlite3.Connection, person_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT id, subject, text, created_at
        FROM person_details
        WHERE person_id = ?
        ORDER BY created_event_seq ASC, id ASC
        """,
        (person_id,),
    ).fetchall()
    return [
        {
            "id": str(r["id"]),
            "subject": str(r["subject"]),
            "text": unprotect_player_text(str(r["text"])),
            "created_at": str(r["created_at"]),
        }
        for r in rows
    ]


def person_life_dict(npc_row: sqlite3.Row) -> dict[str, Any]:
    try:
        raw = npc_row["life_json"] if "life_json" in npc_row.keys() else "{}"
        parsed = json.loads(raw or "{}")
        return parsed if isinstance(parsed, dict) else {}
    except (ValueError, TypeError):
        return {}


def person_requests_defs(npc_row: sqlite3.Row) -> list[dict[str, Any]]:
    try:
        raw = npc_row["requests_json"] if "requests_json" in npc_row.keys() else "[]"
        parsed = json.loads(raw or "[]")
        return [r for r in parsed if isinstance(r, dict) and r.get("id")] if isinstance(parsed, list) else []
    except (ValueError, TypeError):
        return []


def is_request_active_now(req: dict[str, Any], *, place_id: str, sim_time: str) -> bool:
    wa = req.get("when_active")
    if not isinstance(wa, dict):
        return True
    req_place = str(wa.get("place") or "").strip()
    if req_place and req_place != place_id:
        return False
    wd, minute = weekday_and_minutes(sim_time)
    days = parse_days_spec(wa.get("days"))
    if days and wd not in days:
        return False
    f_str = wa.get("from")
    t_str = wa.get("to")
    if f_str and t_str:
        f_min = parse_time_of_day_minutes(str(f_str))
        t_min = parse_time_of_day_minutes(str(t_str))
        if not is_minute_in_range(minute, f_min, t_min):
            return False
    return True


def person_request_states(conn: sqlite3.Connection, person_id: str) -> dict[str, dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT request_id, status, raised_at, resolved_at, outcome_text
        FROM person_requests
        WHERE person_id = ?
        """,
        (person_id,),
    ).fetchall()
    return {
        str(r["request_id"]): {
            "status": str(r["status"]),
            "raised_at": r["raised_at"],
            "resolved_at": r["resolved_at"],
            "outcome_text": str(r["outcome_text"] or ""),
        }
        for r in rows
    }


def person_remembered_answers(conn: sqlite3.Connection, person_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT id, request_id, question, answer, created_at
        FROM person_player_answers
        WHERE person_id = ?
        ORDER BY created_event_seq ASC, id ASC
        """,
        (person_id,),
    ).fetchall()
    return [
        {
            "id": str(r["id"]),
            "request_id": r["request_id"],
            "question": str(r["question"]),
            "answer": unprotect_player_text(str(r["answer"])),
            "created_at": str(r["created_at"]),
        }
        for r in rows
    ]


def person_visible_requests(
    conn: sqlite3.Connection,
    npc_row: sqlite3.Row,
    *,
    place_id: str | None = None,
    sim_time: str | None = None,
    include_unraised: bool = False,
) -> list[dict[str, Any]]:
    """Return requests this resident has raised/remembered (plus optionally active unraised ones)."""
    defs = person_requests_defs(npc_row)
    if not defs:
        return []
    states = person_request_states(conn, str(npc_row["id"]))
    out: list[dict[str, Any]] = []
    for rd in defs:
        rid = str(rd["id"])
        st = states.get(rid)
        if st is None and not include_unraised:
            continue
        active_now = (
            is_request_active_now(rd, place_id=place_id, sim_time=sim_time)
            if (place_id is not None and sim_time is not None)
            else False
        )
        if st is None and not active_now:
            continue
        cost = rd.get("cost") if isinstance(rd.get("cost"), dict) else {}
        reward = rd.get("reward") if isinstance(rd.get("reward"), dict) else {}
        entry: dict[str, Any] = {
            "id": rid,
            "title": str(rd.get("title") or rid),
            "status": st["status"] if st is not None else "open",
            "pitch": str(rd.get("pitch") or ""),
            "ask_player": str(rd.get("ask_player") or ""),
            "cost": {
                "money": int(cost.get("money", 0) or 0),
                "minutes": int(cost.get("minutes", 0) or 0),
            },
            "reward": {
                "money": int(reward.get("money", 0) or 0),
                "trust_delta": int(reward.get("trust_delta", 0) or 0),
            },
            "active_now": active_now,
        }
        if st is not None and st.get("outcome_text"):
            entry["outcome"] = st["outcome_text"]
        out.append(entry)
    return out


def find_request_by_id(
    conn: sqlite3.Connection, request_id: str
) -> tuple[sqlite3.Row, dict[str, Any]] | None:
    target = (request_id or "").strip().lower()
    if not target:
        return None
    for row in conn.execute("SELECT * FROM people WHERE is_player = 0 ORDER BY id ASC").fetchall():
        for rd in person_requests_defs(row):
            if str(rd.get("id") or "").lower() == target:
                return row, rd
    return None


def encode_stored_detail(text: str) -> str:
    return protect_player_text(text)


def person_exchanges_for_pair(
    conn: sqlite3.Connection,
    viewer_id: str,
    person_id: str,
    *,
    limit: int = 4,
) -> list[dict[str, Any]]:
    """Return the last `limit` recorded exchanges (both sides) between viewer_id and person_id."""
    rows = conn.execute(
        """
        SELECT id, player_said, npc_said, act, subject, place_id, sim_time
        FROM person_exchanges
        WHERE player_id = ? AND person_id = ?
        ORDER BY created_event_seq DESC, id DESC
        LIMIT ?
        """,
        (viewer_id, person_id, int(limit)),
    ).fetchall()
    out: list[dict[str, Any]] = []
    for r in reversed(rows):
        entry: dict[str, Any] = {
            "time": str(r["sim_time"]),
            "player_said": unprotect_player_text(str(r["player_said"] or "")),
            "npc_said": unprotect_player_text(str(r["npc_said"] or "")),
        }
        if r["act"]:
            entry["act"] = str(r["act"])
        if r["subject"]:
            entry["subject"] = unprotect_player_text(str(r["subject"]))
        out.append(entry)
    return out


def person_memory_for_viewer(
    conn: sqlite3.Connection,
    viewer_id: str,
    npc_row: sqlite3.Row,
    met_ids: set[str],
) -> dict[str, Any] | None:
    """Build per-person relationship memory for `scene` strictly scoped to `(viewer_id, npc_id)`.

    An heir starts as a stranger to people they have not interacted with, or with whatever
    pre-existing public relationship tie they already had with that resident.
    """
    npc_id = str(npc_row["id"])
    introduced = npc_id in met_ids
    exchanges = person_exchanges_for_pair(conn, viewer_id, npc_id, limit=4)

    # Prior tie (relevant when an heir takes over and already knew this resident before succession)
    rel_row = conn.execute(
        "SELECT kind, trust FROM relationships WHERE person_id = ? AND target_id = ?",
        (npc_id, viewer_id),
    ).fetchone()
    prior_tie = (
        str(rel_row["kind"])
        if (rel_row is not None and rel_row["kind"] and str(rel_row["kind"]) != "acquaintance")
        else None
    )

    if not introduced and not exchanges and not prior_tie:
        return None

    met_row = conn.execute(
        "SELECT met_at FROM met_people WHERE player_id = ? AND person_id = ?",
        (viewer_id, npc_id),
    ).fetchone()
    met_at = str(met_row["met_at"]) if met_row is not None else None

    met_place_name: str | None = None
    first_talk = conn.execute(
        """
        SELECT location_id FROM events
        WHERE event_type = ? AND actor_id = ? AND payload_json LIKE ?
        ORDER BY seq ASC LIMIT 1
        """,
        ("dialogue_talked", viewer_id, f'%"{npc_id}"%'),
    ).fetchone()
    if first_talk is not None and first_talk["location_id"]:
        prow = conn.execute("SELECT name FROM places WHERE id = ?", (first_talk["location_id"],)).fetchone()
        met_place_name = str(prow["name"]) if prow is not None else str(first_talk["location_id"])

    last_spoke_at: str | None = exchanges[-1]["time"] if exchanges else None
    if last_spoke_at is None:
        last_talk = conn.execute(
            """
            SELECT sim_time FROM events
            WHERE event_type = ? AND actor_id = ? AND payload_json LIKE ?
            ORDER BY seq DESC LIMIT 1
            """,
            ("dialogue_talked", viewer_id, f'%"{npc_id}"%'),
        ).fetchone()
        if last_talk is not None:
            last_spoke_at = str(last_talk["sim_time"])

    # What this resident told viewer_id (respecting keep_source_private)
    they_told: list[str] = []
    for cl in conn.execute(
        """
        SELECT belief, keep_source_private FROM knowledge_claims
        WHERE person_id = ? AND source_person_id = ?
        ORDER BY source_event_seq ASC
        """,
        (viewer_id, npc_id),
    ).fetchall():
        stmt = str(cl["belief"] or "").strip()
        if stmt and stmt not in they_told:
            they_told.append(stmt)

    # What viewer_id told this resident
    you_told: list[str] = []
    for ev in conn.execute(
        """
        SELECT payload_json FROM events
        WHERE event_type = ? AND actor_id = ?
        ORDER BY seq ASC
        """,
        ("dialogue_told", viewer_id),
    ).fetchall():
        try:
            p = json.loads(ev["payload_json"])
        except (ValueError, TypeError):
            continue
        if p.get("to_person_id") == npc_id:
            stmt = str(p.get("statement") or p.get("belief") or "").strip()
            if stmt and stmt not in you_told:
                you_told.append(stmt)

    # Promises between viewer_id and npc_id
    promises: list[dict[str, Any]] = []
    for pr in conn.execute(
        """
        SELECT id, promiser_id, promisee_id, summary, status, due_at
        FROM promises
        WHERE (promiser_id = ? AND promisee_id = ?) OR (promiser_id = ? AND promisee_id = ?)
        ORDER BY created_event_seq ASC
        """,
        (viewer_id, npc_id, npc_id, viewer_id),
    ).fetchall():
        promises.append(
            {
                "id": str(pr["id"]),
                "by": "you" if pr["promiser_id"] == viewer_id else npc_id,
                "text": unprotect_player_text(str(pr["summary"] or "")),
                "status": str(pr["status"]),
                "due_at": pr["due_at"],
            }
        )

    # Kindnesses: payments/meals/gifts/completed requests between viewer_id and npc_id
    kindnesses: list[str] = []
    for le in conn.execute(
        """
        SELECT DISTINCT e.description, e.sim_time
        FROM ledger_entries e
        JOIN ledger_lines l1 ON l1.entry_id = e.id AND l1.account_id = ?
        JOIN ledger_lines l2 ON l2.entry_id = e.id AND l2.account_id = ?
        WHERE e.entry_type IN ('payment', 'gift', 'wages')
        ORDER BY e.id DESC LIMIT 6
        """,
        (viewer_id, npc_id),
    ).fetchall():
        desc = unprotect_player_text(str(le["description"] or "").strip())
        if desc and desc not in kindnesses:
            kindnesses.append(desc)
    kindnesses.reverse()

    # Refused offers & refused personal requests
    refused: list[str] = [
        str(r["offer_key"])
        for r in conn.execute(
            "SELECT offer_key FROM conversation_refusals WHERE player_id = ? AND npc_id = ? ORDER BY offer_key ASC",
            (viewer_id, npc_id),
        ).fetchall()
    ]
    for rid, st in person_request_states(conn, npc_id).items():
        if st["status"] == "refused":
            refused.append(rid)

    mem: dict[str, Any] = {
        "introduced": introduced,
        "met_at": met_at,
        "met_place": met_place_name,
        "last_spoke_at": last_spoke_at,
        "what_they_told_you": they_told[-5:],
        "what_you_told_them": you_told[-5:],
        "promises": promises[-5:],
        "kindnesses": kindnesses[-5:],
        "refused": refused,
        "last_exchanges": exchanges,
    }
    if prior_tie:
        mem["prior_tie"] = prior_tie
    return mem

