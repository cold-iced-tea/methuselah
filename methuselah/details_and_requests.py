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
