"""Fourteenth additions: validated per-person details and personal requests."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from typing import Any

from methuselah.clock import (
    add_duration,
    is_minute_in_range,
    parse_days_spec,
    parse_sim_time,
    parse_time_of_day_minutes,
    weekday_and_minutes,
)
from methuselah.events import EventLog
from methuselah.knowledge import person_knows
from methuselah.operations import RefusalError
from methuselah.queue import cancel_due_event, cancel_pending_by_prefix, schedule_due_event
from methuselah.refs import person_ref_token, protect_player_text, unprotect_player_text
from methuselah.world import effective_person_location, get_meta

TERMINAL_REQUEST_STATUSES: frozenset[str] = frozenset({"done", "refused", "failed", "closed", "drifted"})
PRIORITY_THREAD_DRIFT = 65
PRIORITY_LIFE_THREAD_NEXT = 68
PRIORITY_LIFE_PULSE = 69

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


def person_details_list(
    conn: sqlite3.Connection,
    person_id: str,
    *,
    player_id: str | None = None,
) -> list[dict[str, Any]]:
    pid = player_id if player_id is not None else (get_meta(conn, "player_id") or "")
    rows = conn.execute(
        """
        SELECT id, subject, text, created_at
        FROM person_details
        WHERE person_id = ? AND player_id = ?
        ORDER BY created_event_seq ASC, id ASC
        """,
        (person_id, pid),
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


def person_request_states(
    conn: sqlite3.Connection,
    person_id: str,
    *,
    player_id: str | None = None,
    world: bool = False,
) -> dict[str, dict[str, Any]]:
    """Return request states for `person_id`.

    By default (`world=False`), scoped strictly to `player_id` (defaulting to the
    active player) via `player_request_log` so one player never inherits another
    player's raised/completed/refused requests. Pass `world=True` for world-level
    progression checks (eligibility, drift, conflict closing).
    """
    if world:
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
    pid = player_id if player_id is not None else (get_meta(conn, "player_id") or "")
    rows = conn.execute(
        """
        SELECT request_id, status, seen_via, raised_at, resolved_at, outcome_text
        FROM player_request_log
        WHERE player_id = ? AND person_id = ?
        """,
        (pid, person_id),
    ).fetchall()
    return {
        str(r["request_id"]): {
            "status": str(r["status"]),
            "seen_via": str(r["seen_via"] or "raised"),
            "raised_at": r["raised_at"],
            "resolved_at": r["resolved_at"],
            "outcome_text": str(r["outcome_text"] or ""),
        }
        for r in rows
    }


def player_request_exposure(
    conn: sqlite3.Connection,
    player_id: str,
    request_id: str,
) -> dict[str, Any] | None:
    """Return how and whether `player_id` has been exposed to `request_id` (raised/noticed/inherited)."""
    row = conn.execute(
        """
        SELECT request_id, person_id, status, seen_via, raised_at, resolved_at, outcome_text
        FROM player_request_log
        WHERE player_id = ? AND request_id = ?
        """,
        (player_id, request_id),
    ).fetchone()
    if row is None:
        return None
    return {
        "request_id": str(row["request_id"]),
        "person_id": str(row["person_id"]),
        "status": str(row["status"]),
        "seen_via": str(row["seen_via"] or "raised"),
        "raised_at": row["raised_at"],
        "resolved_at": row["resolved_at"],
        "outcome_text": str(row["outcome_text"] or ""),
    }


def record_noticed_requests(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    player_id: str,
    place_id: str,
    sim_time: str,
    noticed_list: list[dict[str, Any]],
) -> list[str]:
    """Record that `player_id` observed unspoken (`spoken: false`) request cues in `look`/`scene`."""
    recorded: list[str] = []
    if not player_id or not noticed_list:
        return recorded
    for item in noticed_list:
        rid = str(item.get("id") or "")
        if not rid:
            continue
        if player_request_exposure(conn, player_id, rid) is not None:
            continue
        found = find_request_by_id(conn, rid)
        if found is None:
            continue
        npc_row, _rd = found
        event_log.append(
            sim_time=sim_time,
            event_type="person_request_noticed",
            actor_id=player_id,
            location_id=place_id,
            visibility="private",
            payload={
                "request_id": rid,
                "person_id": str(npc_row["id"]),
                "player_id": player_id,
            },
        )
        recorded.append(rid)
    return recorded


def all_request_states(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    """Return status map for all person_requests across every resident."""
    rows = conn.execute(
        """
        SELECT request_id, person_id, status, raised_at, resolved_at, outcome_text
        FROM person_requests
        """
    ).fetchall()
    return {
        str(r["request_id"]): {
            "person_id": str(r["person_id"]),
            "status": str(r["status"]),
            "raised_at": r["raised_at"],
            "resolved_at": r["resolved_at"],
            "outcome_text": str(r["outcome_text"] or ""),
        }
        for r in rows
    }


def get_thread_flag(conn: sqlite3.Connection, flag: str) -> Any:
    row = conn.execute("SELECT value_json FROM thread_flags WHERE flag = ?", (flag,)).fetchone()
    if row is None:
        return None
    try:
        return json.loads(row["value_json"])
    except (ValueError, TypeError):
        return row["value_json"]


def place_notices_for_place(conn: sqlite3.Connection, place_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT notice_key, text, updated_at
        FROM place_notices
        WHERE place_id = ?
        ORDER BY updated_event_seq ASC, notice_key ASC
        """,
        (place_id,),
    ).fetchall()
    return [
        {
            "key": str(r["notice_key"]),
            "text": str(r["text"]),
            "updated_at": str(r["updated_at"]),
        }
        for r in rows
    ]


def player_items_list(conn: sqlite3.Connection, player_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT item_id, label, note, source_person_id, granted_at
        FROM player_items
        WHERE player_id = ?
        ORDER BY created_event_seq ASC, item_id ASC
        """,
        (player_id,),
    ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        entry: dict[str, Any] = {
            "id": str(r["item_id"]),
            "label": str(r["label"]),
            "note": str(r["note"] or ""),
            "granted_at": str(r["granted_at"]),
        }
        if r["source_person_id"]:
            entry["from"] = person_ref_token(str(r["source_person_id"]))
        out.append(entry)
    return out


def is_request_spoken(rd: dict[str, Any]) -> bool:
    return rd.get("spoken", True) is not False


def _elapsed_days(start_iso: str, end_iso: str) -> float:
    return (parse_sim_time(end_iso) - parse_sim_time(start_iso)).total_seconds() / 86400.0


def _person_available_on_ceres(conn: sqlite3.Connection, npc_row: sqlite3.Row) -> bool:
    if str(npc_row["status"] or "") != "alive":
        return False
    ship_id = npc_row["ship_id"] if "ship_id" in npc_row.keys() else None
    if ship_id:
        srow = conn.execute("SELECT status FROM ships WHERE id = ?", (str(ship_id),)).fetchone()
        if srow is not None and str(srow["status"]) in ("departed", "in_transit", "underway", "lost"):
            return False
    return True


def _matches_prereq_entry(
    entry: dict[str, Any],
    all_states: dict[str, dict[str, Any]],
    *,
    sim_time: str,
) -> bool:
    req_id = str(entry.get("id") or "")
    if not req_id:
        return False
    st = all_states.get(req_id)
    if st is None:
        return False
    want = entry.get("status", "done")
    if isinstance(want, str):
        want_set = TERMINAL_REQUEST_STATUSES if want == "any_resolved" else {want}
    elif isinstance(want, list):
        want_set = {str(x) for x in want}
    else:
        want_set = {"done"}
    if st["status"] not in want_set:
        return False
    after_days = entry.get("after_days")
    if after_days is not None:
        anchor_ts = st.get("resolved_at") or st.get("raised_at")
        if not anchor_ts:
            return False
        if _elapsed_days(str(anchor_ts), sim_time) < float(after_days):
            return False
    return True


def _is_blocked_by_conflicts(
    rd: dict[str, Any],
    all_states: dict[str, dict[str, Any]],
) -> bool:
    blocks = rd.get("blocks_request") or []
    for blk in blocks:
        if isinstance(blk, str):
            st = all_states.get(blk)
            if st is not None and st["status"] in ("done", "accepted"):
                return True
        elif isinstance(blk, dict):
            bid = str(blk.get("id") or "")
            want = blk.get("status", ["done", "accepted"])
            want_set = {want} if isinstance(want, str) else {str(x) for x in want}
            st = all_states.get(bid)
            if st is not None and st["status"] in want_set:
                return True
    return False


def _matches_answer_condition(
    conn: sqlite3.Connection,
    cond: dict[str, Any],
    *,
    default_person_id: str,
) -> bool:
    req_id = cond.get("request_id")
    person_id = str(cond.get("person_id") or default_person_id)
    if req_id:
        row = conn.execute(
            """
            SELECT answer FROM person_player_answers
            WHERE request_id = ?
            ORDER BY created_event_seq DESC, id DESC LIMIT 1
            """,
            (str(req_id),),
        ).fetchone()
    else:
        row = conn.execute(
            """
            SELECT answer FROM person_player_answers
            WHERE person_id = ?
            ORDER BY created_event_seq DESC, id DESC LIMIT 1
            """,
            (person_id,),
        ).fetchone()
    if row is None:
        return False
    ans_text = unprotect_player_text(str(row["answer"] or "")).lower()
    matches = cond.get("matches")
    if isinstance(matches, list) and matches:
        if not any(re.search(rf"\b{re.escape(str(m).lower())}\b", ans_text) or str(m).lower() in ans_text for m in matches):
            return False
    not_matches = cond.get("not_matches")
    if isinstance(not_matches, list) and not_matches:
        if any(re.search(rf"\b{re.escape(str(m).lower())}\b", ans_text) or str(m).lower() in ans_text for m in not_matches):
            return False
    return True


def _start_trigger_satisfied(
    conn: sqlite3.Connection,
    trigger: dict[str, Any],
    *,
    player_id: str | None,
) -> bool:
    ttype = str(trigger.get("type") or "")
    if ttype == "met_any":
        if not player_id:
            return False
        people_ids = [str(x) for x in (trigger.get("people") or []) if x]
        if not people_ids:
            return False
        qmarks = ",".join("?" for _ in people_ids)
        row = conn.execute(
            f"SELECT 1 FROM met_people WHERE player_id = ? AND person_id IN ({qmarks}) LIMIT 1",
            (player_id, *people_ids),
        ).fetchone()
        return row is not None
    if ttype == "trust_any":
        if not player_id:
            return False
        people_ids = [str(x) for x in (trigger.get("people") or []) if x]
        tmin = int(trigger.get("min", 8) or 8)
        if not people_ids:
            return False
        qmarks = ",".join("?" for _ in people_ids)
        row = conn.execute(
            f"SELECT 1 FROM relationships WHERE target_id = ? AND person_id IN ({qmarks}) AND trust >= ? LIMIT 1",
            (player_id, *people_ids, tmin),
        ).fetchone()
        return row is not None
    if ttype == "situation_resolved":
        sid = str(trigger.get("situation") or "")
        if sid:
            row = conn.execute("SELECT resolved FROM situations WHERE id = ?", (sid,)).fetchone()
            return bool(row is not None and int(row["resolved"] or 0) == 1)
        row = conn.execute("SELECT 1 FROM situations WHERE resolved = 1 LIMIT 1").fetchone()
        return row is not None
    if ttype == "ship_status":
        sid = str(trigger.get("ship") or "")
        statuses = trigger.get("statuses") or ([trigger.get("status")] if trigger.get("status") else [])
        st_set = {str(s) for s in statuses if s}
        row = conn.execute("SELECT status FROM ships WHERE id = ?", (sid,)).fetchone()
        return bool(row is not None and str(row["status"]) in st_set)
    if ttype == "ship_arrived_any":
        row = conn.execute("SELECT 1 FROM events WHERE event_type = 'ship_arrived' LIMIT 1").fetchone()
        return row is not None
    if ttype == "shift_completed_any":
        if not player_id:
            return False
        row = conn.execute(
            "SELECT 1 FROM events WHERE event_type = 'job_worked' AND actor_id = ? LIMIT 1",
            (player_id,),
        ).fetchone()
        return row is not None
    if ttype == "talked_times":
        if not player_id:
            return False
        target_pid = str(trigger.get("person") or "")
        min_n = int(trigger.get("min", 3) or 3)
        if not target_pid:
            return False
        cnt = int(
            conn.execute(
                """
                SELECT COUNT(*) FROM events
                WHERE event_type = 'dialogue_talked' AND actor_id = ?
                  AND json_extract(payload_json, '$.person_id') = ?
                """,
                (player_id, target_pid),
            ).fetchone()[0]
        )
        return cnt >= min_n
    if ttype == "thread_flag":
        return get_thread_flag(conn, str(trigger.get("flag") or "")) == trigger.get("value", True)
    return False


def check_request_conditions(
    conn: sqlite3.Connection,
    npc_row: sqlite3.Row,
    rd: dict[str, Any],
    *,
    player_id: str | None,
    place_id: str | None,
    sim_time: str,
    check_schedule: bool = True,
) -> tuple[bool, str]:
    """Evaluate all eligibility conditions for a personal request / life-thread step."""
    if not _person_available_on_ceres(conn, npc_row):
        return False, "anchor_unavailable"

    if check_schedule and place_id is not None:
        if not is_request_active_now(rd, place_id=place_id, sim_time=sim_time):
            return False, "outside_schedule"

    min_day = rd.get("min_day")
    if min_day is not None:
        start_time = get_meta(conn, "start_time", "2260-08-14T06:50:00Z") or "2260-08-14T06:50:00Z"
        elapsed = _elapsed_days(start_time, sim_time)
        if elapsed < float(min_day):
            # Optional event/acquaintance start_triggers can open a thread earlier when the player
            # has met relevant people or witnessed world events, without blocking calendar pacing.
            st_cfg = rd.get("start_triggers")
            unlocked_early = False
            if isinstance(st_cfg, dict):
                early_min = float(st_cfg.get("min_day", 0) or 0)
                if elapsed >= early_min:
                    any_trigs = st_cfg.get("any") or []
                    all_trigs = st_cfg.get("all") or []
                    any_ok = (not any_trigs) or any(
                        isinstance(t, dict) and _start_trigger_satisfied(conn, t, player_id=player_id)
                        for t in any_trigs
                    )
                    all_ok = all(
                        isinstance(t, dict) and _start_trigger_satisfied(conn, t, player_id=player_id)
                        for t in all_trigs
                    )
                    if (any_trigs or all_trigs) and any_ok and all_ok:
                        unlocked_early = True
            if not unlocked_early:
                return False, "too_early"

    all_states = all_request_states(conn)

    if _is_blocked_by_conflicts(rd, all_states):
        return False, "blocked_by_conflict"

    req_list = rd.get("requires_request") or []
    if isinstance(req_list, dict):
        req_list = [req_list]
    for entry in req_list:
        if isinstance(entry, dict) and not _matches_prereq_entry(entry, all_states, sim_time=sim_time):
            return False, "missing_prerequisite"

    req_any = rd.get("requires_any_request") or []
    if req_any:
        if not any(
            isinstance(entry, dict) and _matches_prereq_entry(entry, all_states, sim_time=sim_time)
            for entry in req_any
        ):
            return False, "missing_prerequisite"

    trust_min = rd.get("trust_min")
    if trust_min is not None and player_id:
        rel = conn.execute(
            "SELECT trust FROM relationships WHERE person_id = ? AND target_id = ?",
            (str(npc_row["id"]), player_id),
        ).fetchone()
        cur_trust = int(rel["trust"]) if rel is not None else 0
        if cur_trust < int(trust_min):
            return False, "insufficient_trust"

    req_facts = rd.get("requires_facts") or []
    if req_facts and player_id:
        for fid in req_facts:
            if not person_knows(conn, player_id, str(fid)):
                return False, "missing_fact"

    req_present = rd.get("requires_present") or []
    if req_present and place_id is not None:
        for other_pid in req_present:
            orow = conn.execute("SELECT * FROM people WHERE id = ?", (str(other_pid),)).fetchone()
            if orow is None or not _person_available_on_ceres(conn, orow):
                return False, "required_person_absent"
            oloc, _ = effective_person_location(conn, orow, sim_time)
            if oloc != place_id:
                return False, "required_person_absent"

    req_events = rd.get("requires_events") or []
    for ev_cond in req_events:
        if not isinstance(ev_cond, dict):
            continue
        etype = str(ev_cond.get("type") or "")
        if etype == "thread_flag":
            val = get_thread_flag(conn, str(ev_cond.get("flag") or ""))
            if val != ev_cond.get("value"):
                return False, "missing_event_flag"
        elif etype == "ship_status":
            srow = conn.execute("SELECT status FROM ships WHERE id = ?", (str(ev_cond.get("ship") or ""),)).fetchone()
            if srow is None or str(srow["status"]) != str(ev_cond.get("status") or ""):
                return False, "ship_status_mismatch"
        elif etype == "person_alive":
            prow = conn.execute("SELECT status FROM people WHERE id = ?", (str(ev_cond.get("person") or ""),)).fetchone()
            if prow is None or str(prow["status"]) != "alive":
                return False, "person_not_alive"
        elif etype == "has_object":
            if not player_id:
                return False, "missing_object"
            item_row = conn.execute(
                "SELECT 1 FROM player_items WHERE player_id = ? AND item_id = ?",
                (player_id, str(ev_cond.get("object") or "")),
            ).fetchone()
            if item_row is None:
                return False, "missing_object"

    req_ans = rd.get("requires_answer")
    if isinstance(req_ans, dict):
        if not _matches_answer_condition(conn, req_ans, default_person_id=str(npc_row["id"])):
            return False, "answer_branch_mismatch"

    return True, "ok"


def is_request_eligible(
    conn: sqlite3.Connection,
    npc_row: sqlite3.Row,
    rd: dict[str, Any],
    *,
    player_id: str | None,
    place_id: str | None,
    sim_time: str,
    check_schedule: bool = True,
) -> bool:
    """True when request is unresolved in the world and satisfies every thread condition right now."""
    rid = str(rd.get("id") or "")
    st = person_request_states(conn, str(npc_row["id"]), world=True).get(rid)
    if st is not None and st["status"] in TERMINAL_REQUEST_STATUSES:
        return False
    ok, _ = check_request_conditions(
        conn,
        npc_row,
        rd,
        player_id=player_id,
        place_id=place_id,
        sim_time=sim_time,
        check_schedule=check_schedule,
    )
    return ok


def request_can_reach_player(
    conn: sqlite3.Connection,
    npc_row: sqlite3.Row,
    rd: dict[str, Any],
    *,
    player_id: str | None,
    place_id: str | None,
    sim_time: str,
    allow_unspoken: bool = False,
) -> bool:
    """Single canonical gate for EVERY path by which a request's words can reach a player.

    Ensures pitch, ask_player, refusal_beat questions, and scene cues can NEVER surface
    a future or ineligible thread step before its prerequisites, schedule, and spoken/unspoken
    rules hold.
    """
    if not allow_unspoken and not is_request_spoken(rd):
        return False
    return is_request_eligible(
        conn,
        npc_row,
        rd,
        player_id=player_id,
        place_id=place_id,
        sim_time=sim_time,
        check_schedule=True,
    )


def pick_eligible_request_question(
    conn: sqlite3.Connection,
    npc_row: sqlite3.Row,
    *,
    player_id: str,
    place_id: str,
    sim_time: str,
) -> tuple[dict[str, Any], str] | None:
    """Return `(rd, ask_player_text)` ONLY for a request already raised/noticed for `player_id`
    or currently passing `request_can_reach_player` (never leaking future thread steps!)."""
    defs = person_requests_defs(npc_row)
    if not defs:
        return None
    answered_qs = {a["question"] for a in person_remembered_answers(conn, str(npc_row["id"]), player_id=player_id)}
    player_states = person_request_states(conn, str(npc_row["id"]), player_id=player_id, world=False)
    for rd in defs:
        q = str(rd.get("ask_player") or "").strip()
        if not q or q in answered_qs:
            continue
        rid = str(rd["id"])
        pst = player_states.get(rid)
        if pst is not None and pst["status"] in ("raised", "noticed", "done"):
            return rd, q
        if request_can_reach_player(
            conn,
            npc_row,
            rd,
            player_id=player_id,
            place_id=place_id,
            sim_time=sim_time,
            allow_unspoken=False,
        ):
            return rd, q
    return None


def scene_noticed_requests(
    conn: sqlite3.Connection,
    viewer_id: str,
    place_id: str,
    sim_time: str,
) -> list[dict[str, Any]]:
    """Return unspoken (`spoken: false`) eligible requests noticed right now at `place_id`."""
    noticed: list[dict[str, Any]] = []
    rows = conn.execute(
        "SELECT * FROM people WHERE is_player = 0 AND status = 'alive' ORDER BY id ASC"
    ).fetchall()
    for prow in rows:
        if not _person_available_on_ceres(conn, prow):
            continue
        loc, _ = effective_person_location(conn, prow, sim_time)
        if loc != place_id:
            continue
        defs = person_requests_defs(prow)
        if not defs:
            continue
        states = person_request_states(conn, str(prow["id"]), world=True)
        for rd in defs:
            if is_request_spoken(rd):
                continue
            rid = str(rd["id"])
            st = states.get(rid)
            if st is not None and st["status"] in TERMINAL_REQUEST_STATUSES:
                continue
            if not request_can_reach_player(
                conn, prow, rd, player_id=viewer_id, place_id=place_id, sim_time=sim_time, allow_unspoken=True
            ):
                continue
            cue = str(rd.get("scene_cue") or rd.get("pitch") or rd.get("title") or "").strip()
            cost = rd.get("cost") if isinstance(rd.get("cost"), dict) else {}
            reward = rd.get("reward") if isinstance(rd.get("reward"), dict) else {}
            noticed.append(
                {
                    "id": rid,
                    "person": person_ref_token(str(prow["id"])),
                    "title": str(rd.get("title") or rid),
                    "cue": cue,
                    "cost": {
                        "money": int(cost.get("money", 0) or 0),
                        "minutes": int(cost.get("minutes", 0) or 0),
                    },
                    "reward": {
                        "money": int(reward.get("money", 0) or 0),
                        "trust_delta": int(reward.get("trust_delta", 0) or 0),
                    },
                }
            )
    return noticed


def pick_answerable_request(
    conn: sqlite3.Connection,
    npc_row: sqlite3.Row,
    *,
    player_id: str,
    place_id: str,
    sim_time: str,
    request_id: str | None = None,
) -> dict[str, Any] | None:
    """Choose the right request on `npc_row` to attach `player_id`'s answer to."""
    defs = person_requests_defs(npc_row)
    if not defs:
        return None
    states = person_request_states(conn, str(npc_row["id"]), player_id=player_id, world=False)
    if request_id:
        if request_id not in states:
            return None
        found = next((r for r in defs if str(r.get("id")) == request_id), None)
        if found is not None:
            return found
    answered_ids = {
        str(a["request_id"])
        for a in person_remembered_answers(conn, str(npc_row["id"]), player_id=player_id)
        if a.get("request_id")
    }
    # 1. Currently raised/noticed/done request with ask_player that this player has not yet answered
    raised_with_q = [
        r
        for r in defs
        if str(r.get("ask_player") or "").strip()
        and str(r["id"]) in states
        and states[str(r["id"])]["status"] in ("raised", "noticed", "done")
        and str(r["id"]) not in answered_ids
    ]
    if raised_with_q:
        return raised_with_q[-1]
    # 2. Any request with ask_player that was raised/noticed/done for this player
    any_raised_q = [
        r
        for r in defs
        if str(r.get("ask_player") or "").strip() and str(r["id"]) in states
    ]
    if any_raised_q:
        return any_raised_q[-1]
    return None


def apply_request_effects(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    npc_row: sqlite3.Row,
    rd: dict[str, Any],
    player_id: str | None,
    place_id: str | None,
    sim_time: str,
    outcome_kind: str,
) -> dict[str, Any]:
    """Execute structured world/relationship/item/notice/remark effects for a thread step outcome."""
    rid = str(rd["id"])
    npc_id = str(npc_row["id"])
    effects_key = {
        "done": "done_effects",
        "refused": "refuse_effects",
        "failed": "fail_effects",
        "drifted": "drift_effects",
    }.get(outcome_kind, "")
    effects = rd.get(effects_key) if effects_key else None
    if not isinstance(effects, list):
        effects = []

    applied_summary: dict[str, list[Any]] = {
        "place_notices": [],
        "items": [],
        "references": [],
        "introductions": [],
        "trust_changes": [],
        "closed_requests": [],
    }

    # Cancel any pending slow drift on this request once resolved by player
    if outcome_kind in ("done", "refused", "failed"):
        cancel_due_event(
            event_log,
            sim_time=sim_time,
            due_id=f"thread_drift:{rid}",
            reason=f"request_{outcome_kind}",
        )

    for eff in effects:
        if not isinstance(eff, dict):
            continue
        etype = str(eff.get("type") or "")
        if etype == "place_notice":
            p_id = str(eff.get("place") or place_id or "")
            n_key = str(eff.get("key") or f"thread:{rid}")
            n_text = str(eff.get("text") or "").strip()
            if p_id and n_text:
                event_log.append(
                    sim_time=sim_time,
                    event_type="place_notice_set",
                    actor_id=npc_id,
                    location_id=p_id,
                    visibility="system" if outcome_kind == "drifted" else "public",
                    payload={
                        "place_id": p_id,
                        "notice_key": n_key,
                        "text": n_text,
                        "source_request_id": rid,
                    },
                )
                applied_summary["place_notices"].append({"place": p_id, "key": n_key, "text": n_text})
        elif etype == "grant_object":
            if player_id and outcome_kind != "drifted":
                item_id = str(eff.get("id") or f"item-{rid}")
                label = str(eff.get("label") or item_id)
                note = str(eff.get("note") or "")
                event_log.append(
                    sim_time=sim_time,
                    event_type="player_item_granted",
                    actor_id=npc_id,
                    location_id=place_id,
                    visibility="private",
                    payload={
                        "player_id": player_id,
                        "item_id": item_id,
                        "label": label,
                        "note": note,
                        "source_person_id": npc_id,
                        "source_request_id": rid,
                    },
                )
                applied_summary["items"].append({"id": item_id, "label": label, "note": note})
        elif etype == "adjust_trust":
            src = str(eff.get("person") or npc_id)
            dst_raw = str(eff.get("other") or "$player")
            dst = player_id if dst_raw == "$player" else dst_raw
            delta = int(eff.get("delta", 0) or 0)
            note = str(eff.get("note") or f"Thread outcome: {rid}")
            if src and dst and src != dst and delta != 0:
                src_row = conn.execute("SELECT status FROM people WHERE id = ?", (src,)).fetchone()
                dst_row = conn.execute("SELECT status FROM people WHERE id = ?", (dst,)).fetchone()
                if src_row is not None and dst_row is not None and src_row["status"] == "alive":
                    cur_rel = conn.execute(
                        "SELECT trust, kind FROM relationships WHERE person_id = ? AND target_id = ?",
                        (src, dst),
                    ).fetchone()
                    cur_t = int(cur_rel["trust"]) if cur_rel is not None else 0
                    new_t = max(-100, min(100, cur_t + delta))
                    event_log.append(
                        sim_time=sim_time,
                        event_type="relationship_updated",
                        actor_id=src,
                        location_id=place_id,
                        visibility="private",
                        payload={
                            "person_id": src,
                            "target_id": dst,
                            "trust": new_t,
                            "delta": delta,
                            "kind": cur_rel["kind"] if cur_rel is not None else "acquaintance",
                            "note": note,
                        },
                    )
                    applied_summary["trust_changes"].append(
                        {"person": person_ref_token(src), "other": person_ref_token(dst), "delta": delta}
                    )
        elif etype == "introduction":
            target = str(eff.get("target") or "")
            delta = int(eff.get("trust_delta", 10) or 0)
            note = str(eff.get("note") or f"Introduced by {npc_row['name']}")
            if player_id and target and target != player_id and outcome_kind != "drifted":
                trow = conn.execute("SELECT status FROM people WHERE id = ?", (target,)).fetchone()
                if trow is not None and trow["status"] == "alive":
                    cur_rel = conn.execute(
                        "SELECT trust, kind FROM relationships WHERE person_id = ? AND target_id = ?",
                        (target, player_id),
                    ).fetchone()
                    cur_t = int(cur_rel["trust"]) if cur_rel is not None else 0
                    new_t = max(-100, min(100, cur_t + delta))
                    event_log.append(
                        sim_time=sim_time,
                        event_type="relationship_updated",
                        actor_id=target,
                        location_id=place_id,
                        visibility="private",
                        payload={
                            "person_id": target,
                            "target_id": player_id,
                            "trust": new_t,
                            "delta": delta,
                            "kind": cur_rel["kind"] if cur_rel is not None else "acquaintance",
                            "note": note,
                        },
                    )
                    ref_id = f"ref-intro-{rid}-{target}"
                    event_log.append(
                        sim_time=sim_time,
                        event_type="reference_granted",
                        actor_id=npc_id,
                        location_id=place_id,
                        visibility="private",
                        payload={
                            "reference_id": ref_id,
                            "person_id": player_id,
                            "issuer_id": npc_id,
                            "skill_id": None,
                            "job_id": None,
                            "note": note,
                        },
                    )
                    applied_summary["introductions"].append({"target": person_ref_token(target), "note": note})
        elif etype == "reference":
            if player_id and outcome_kind != "drifted":
                issuer = str(eff.get("issuer") or npc_id)
                skill_id = eff.get("skill_id")
                note = str(eff.get("note") or f"Reference from {npc_row['name']}")
                ref_id = f"ref-thread-{rid}"
                event_log.append(
                    sim_time=sim_time,
                    event_type="reference_granted",
                    actor_id=issuer,
                    location_id=place_id,
                    visibility="private",
                    payload={
                        "reference_id": ref_id,
                        "person_id": player_id,
                        "issuer_id": issuer,
                        "skill_id": str(skill_id) if skill_id else None,
                        "job_id": None,
                        "note": note,
                    },
                )
                applied_summary["references"].append({"from": person_ref_token(issuer), "skill_id": skill_id, "note": note})
        elif etype == "set_flag":
            fname = str(eff.get("flag") or "")
            if fname:
                event_log.append(
                    sim_time=sim_time,
                    event_type="thread_flag_set",
                    actor_id=npc_id,
                    location_id=place_id,
                    visibility="system",
                    payload={"flag": fname, "value": eff.get("value", True)},
                )
        elif etype == "bystander_remark":
            b_pid = str(eff.get("person") or "")
            b_text = str(eff.get("text") or "").strip()
            b_topics = eff.get("topics") if isinstance(eff.get("topics"), list) else []
            # World/drift news is audible once per player (`target_player_id=None`); personal remarks
            # referencing "you" stay scoped to the player who caused them so strangers aren't misaddressed.
            audience = str(eff.get("audience") or "")
            target_pid = None if (outcome_kind == "drifted" or audience == "world" or not player_id) else player_id
            if b_pid and b_text:
                brow = conn.execute("SELECT status FROM people WHERE id = ?", (b_pid,)).fetchone()
                if brow is not None and brow["status"] == "alive":
                    rem_id = f"rem-{rid}-{outcome_kind}-{b_pid}"
                    event_log.append(
                        sim_time=sim_time,
                        event_type="thread_remark_queued",
                        actor_id="system",
                        location_id=None,
                        visibility="system",
                        payload={
                            "remark_id": rem_id,
                            "person_id": b_pid,
                            "request_id": rid,
                            "text": b_text,
                            "topics": [str(t) for t in b_topics],
                            "target_player_id": target_pid,
                        },
                    )

    # Mutual exclusion: close conflicting requests when this step completes or drifts
    if outcome_kind in ("done", "drifted"):
        to_close: list[str] = [str(x) for x in (rd.get("closes_requests") or [])]
        # Also detect any other request that lists `rid` in its `blocks_request`
        all_states = all_request_states(conn)
        for prow in conn.execute("SELECT * FROM people WHERE is_player = 0 ORDER BY id ASC").fetchall():
            for other_rd in person_requests_defs(prow):
                orid = str(other_rd["id"])
                if orid == rid or orid in to_close:
                    continue
                if _is_blocked_by_conflicts(other_rd, {**all_states, rid: {"person_id": npc_id, "status": outcome_kind, "raised_at": sim_time, "resolved_at": sim_time, "outcome_text": ""}}):
                    st_other = all_states.get(orid)
                    if st_other is not None and st_other["status"] == "raised":
                        to_close.append(orid)
        for crid in to_close:
            found_other = find_request_by_id(conn, crid)
            if found_other is None:
                continue
            other_row, other_rd = found_other
            st_other = all_request_states(conn).get(crid)
            cancel_due_event(
                event_log,
                sim_time=sim_time,
                due_id=f"thread_drift:{crid}",
                reason=f"closed_by:{rid}",
            )
            if st_other is not None and st_other["status"] in TERMINAL_REQUEST_STATUSES:
                continue
            if st_other is not None and st_other["status"] == "raised":
                close_text = str(
                    (other_rd.get("outcomes") or {}).get("closed")
                    or f"Settled another way before {other_rd.get('title') or crid} went through."
                )
                event_log.append(
                    sim_time=sim_time,
                    event_type="person_request_updated",
                    actor_id=str(other_row["id"]),
                    location_id=place_id,
                    visibility="system",
                    payload={
                        "request_id": crid,
                        "person_id": str(other_row["id"]),
                        "status": "closed",
                        "outcome_text": close_text,
                    },
                )
                applied_summary["closed_requests"].append(crid)
                # When a resident's competing thread is closed by conflict, their life moves on too.
                if str(other_row["id"]) != npc_id:
                    other_circ = _infer_next_circumstance(conn, str(other_row["id"]), other_rd, "closed")
                    schedule_life_thread_next(
                        conn,
                        event_log,
                        person_id=str(other_row["id"]),
                        sim_time=sim_time,
                        circumstance=other_circ,
                    )

    # If no further step on `npc_row` waits on `rid` with `outcome_kind`, this chapter has ended:
    # record the resulting circumstance and schedule a new chapter drawn from changed circumstances.
    if outcome_kind in ("done", "refused", "failed", "drifted"):
        has_followup = _request_has_followup(npc_row, rid, outcome_kind)
        if not has_followup:
            next_circ = _infer_next_circumstance(conn, npc_id, rd, outcome_kind)
            event_log.append(
                sim_time=sim_time,
                event_type="thread_flag_set",
                actor_id="system",
                location_id=place_id,
                visibility="system",
                payload={"flag": f"circ:{npc_id}", "value": next_circ},
            )
            schedule_life_thread_next(
                conn,
                event_log,
                person_id=npc_id,
                sim_time=sim_time,
                circumstance=next_circ,
            )

    return applied_summary


def _load_life_parts(conn: sqlite3.Connection) -> dict[str, Any]:
    """Load reusable life-thread parts (circumstances, needs, details) from the campaign bundle."""
    raw = get_meta(conn, "content_bundle_json")
    if not raw:
        return {}
    try:
        bundle = json.loads(raw)
    except (ValueError, TypeError):
        return {}
    parts_list = bundle.get("life_parts") or []
    if not isinstance(parts_list, list) or not parts_list:
        return {}
    out: dict[str, Any] = {"circumstances": {}, "authored_flag_map": {}, "templates": [], "residents": {}}
    for item in parts_list:
        if not isinstance(item, dict):
            continue
        iid = str(item.get("id") or "")
        if iid == "life-parts-circumstances" or "circumstances" in item:
            out["circumstances"] = dict(item.get("circumstances") or {})
            out["authored_flag_map"] = dict(item.get("authored_flag_map") or {})
        if iid == "life-parts-needs" or "templates" in item:
            out["templates"] = list(item.get("templates") or [])
        if iid == "life-parts-details" or "residents" in item:
            out["residents"] = dict(item.get("residents") or {})
    return out


def _request_has_followup(npc_row: sqlite3.Row, req_id: str, outcome_kind: str) -> bool:
    """Return True if another request on `npc_row` directly depends on `(req_id, outcome_kind)`."""
    for other in person_requests_defs(npc_row):
        if str(other.get("id")) == req_id:
            continue
        for key in ("requires_request", "requires_any_request"):
            entries = other.get(key) or []
            if isinstance(entries, dict):
                entries = [entries]
            for entry in entries:
                if not isinstance(entry, dict) or str(entry.get("id") or "") != req_id:
                    continue
                want = entry.get("status", "done")
                want_set = {want} if isinstance(want, str) else {str(x) for x in (want or [])}
                if outcome_kind in want_set or "any_resolved" in want_set:
                    return True
    return False


def _infer_next_circumstance(
    conn: sqlite3.Connection,
    person_id: str,
    rd: dict[str, Any],
    outcome_kind: str,
) -> str:
    """Derive a resident's next life circumstance from the concrete ending of their previous thread."""
    parts = _load_life_parts(conn)
    circumstances = parts.get("circumstances") or {}
    # 1. Explicit next_circumstances on the completed/generated request spec
    nc_map = rd.get("next_circumstances")
    if isinstance(nc_map, dict) and nc_map.get(outcome_kind):
        cand = str(nc_map[outcome_kind])
        if not circumstances or cand in circumstances:
            return cand
    # 2. Check authored outcome flags in thread_flags (e.g. loft_echo_outcome:choir_echo_open)
    flag_map = parts.get("authored_flag_map") or {}
    for ef in (rd.get("done_effects") or []) + (rd.get("drift_effects") or []):
        if isinstance(ef, dict) and ef.get("type") == "set_flag":
            fkey = str(ef.get("flag") or "")
            fval = get_thread_flag(conn, fkey)
            if fval is not None:
                mapped = flag_map.get(f"{fkey}:{fval}")
                if mapped:
                    return str(mapped)
    # 3. Also check well-known shared flags for Ishaan / Adaeze conflict
    if person_id in ("ishaan-okafor", "adaeze-rao"):
        loft_val = get_thread_flag(conn, "loft_echo_outcome")
        if loft_val is not None and f"loft_echo_outcome:{loft_val}" in flag_map:
            return str(flag_map[f"loft_echo_outcome:{loft_val}"])
        if outcome_kind == "closed":
            return "aftermath_quiet_enforced" if person_id == "ishaan-okafor" else "aftermath_civic_friction"
    # 4. Outcome-kind default
    defaults = {
        "done": "aftermath_new_routine",
        "drifted": "aftermath_drifted_helper",
        "refused": "aftermath_refused_solo",
        "failed": "aftermath_failed_patch",
        "closed": "aftermath_civic_friction",
    }
    return defaults.get(outcome_kind, "aftermath_seasonal_check")


def _det_int(seed: int, *tokens: Any) -> int:
    raw = f"{seed}:" + ":".join(str(t) for t in tokens)
    h = hashlib.sha256(raw.encode("utf-8")).digest()
    return int.from_bytes(h[:8], "big")


def _resident_has_open_thread(conn: sqlite3.Connection, person_id: str) -> bool:
    """True if `person_id` currently has an unresolved authored or generated request waiting."""
    prow = conn.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone()
    if prow is None:
        return False
    world_st = person_request_states(conn, person_id, world=True)
    for rd in person_requests_defs(prow):
        rid = str(rd.get("id") or "")
        st = world_st.get(rid)
        if st is not None and st["status"] == "raised":
            return True
    # Also check if a root request still has a pending thread_drift timer
    row = conn.execute(
        """
        SELECT 1 FROM due_events
        WHERE status = 'pending' AND kind = 'thread_drift'
          AND json_extract(payload_json, '$.person_id') = ?
        LIMIT 1
        """,
        (person_id,),
    ).fetchone()
    return row is not None


def _pick_resident_active_window(
    conn: sqlite3.Connection,
    person_id: str,
) -> tuple[list[str], str, str, str, str] | None:
    """Pick a real non-sleeping, non-transit schedule slot for `person_id`."""
    rows = conn.execute(
        """
        SELECT days_json, from_minute, to_minute, location_id, activity
        FROM schedules
        WHERE person_id = ?
        ORDER BY (to_minute - from_minute) DESC, from_minute ASC
        """,
        (person_id,),
    ).fetchall()
    day_names = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    best = None
    for r in rows:
        act = str(r["activity"] or "").lower()
        if any(w in act for w in ("sleep", "transit", "walk", "bunk pod")):
            continue
        f_min = int(r["from_minute"])
        t_min = int(r["to_minute"])
        if t_min - f_min < 60:
            continue
        place_id = str(r["location_id"] or "")
        prow = conn.execute("SELECT name FROM places WHERE id = ?", (place_id,)).fetchone()
        if prow is None:
            continue
        try:
            raw_days = json.loads(r["days_json"] or "[]")
        except (ValueError, TypeError):
            raw_days = []
        days_list = [day_names[int(d)] if isinstance(d, int) and 0 <= d < 7 else str(d).lower()[:3] for d in raw_days]
        if not days_list:
            days_list = list(day_names)
        f_str = f"{f_min // 60:02d}:{f_min % 60:02d}"
        t_str = f"{min(t_min, 23 * 60 + 55) // 60:02d}:{min(t_min, 23 * 60 + 55) % 60:02d}"
        best = (days_list, f_str, t_str, place_id, str(prow["name"]))
        break
    if best is not None:
        return best
    prow = conn.execute("SELECT home_place_id FROM people WHERE id = ?", (person_id,)).fetchone()
    if prow is None:
        return None
    pl = conn.execute("SELECT id, name FROM places WHERE id = ?", (str(prow["home_place_id"]),)).fetchone()
    if pl is None:
        return None
    return (list(day_names), "09:00", "17:00", str(pl["id"]), str(pl["name"]))


def schedule_life_thread_next(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    sim_time: str,
    circumstance: str,
    delay_days: int | None = None,
) -> bool:
    """Schedule a future `life_thread_next` generation event for `person_id` when parts are available."""
    parts = _load_life_parts(conn)
    if not parts.get("templates") or person_id not in (parts.get("residents") or {}):
        return False
    prow = conn.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone()
    if prow is None or int(prow["is_player"] or 0) == 1 or not _person_available_on_ceres(conn, prow):
        return False
    # Avoid stacking multiple pending generations for the same resident
    existing = conn.execute(
        """
        SELECT 1 FROM due_events
        WHERE status = 'pending' AND kind = 'life_thread_next'
          AND id LIKE ?
        LIMIT 1
        """,
        (f"life_thread_next:{person_id}:%",),
    ).fetchone()
    if existing is not None:
        return False
    gen_count = int(
        conn.execute(
            "SELECT COUNT(DISTINCT thread_id) FROM generated_requests WHERE person_id = ?",
            (person_id,),
        ).fetchone()[0]
    )
    next_idx = gen_count + 1
    seed = int(get_meta(conn, "seed", "1") or "1")
    if delay_days is None:
        delay_days = 58 + (_det_int(seed, person_id, next_idx, "delay") % 35)
    due_time = add_duration(sim_time, hours=max(24, int(delay_days) * 24))
    schedule_due_event(
        event_log,
        sim_time=sim_time,
        due_id=f"life_thread_next:{person_id}:{next_idx}",
        due_time=due_time,
        priority=PRIORITY_LIFE_THREAD_NEXT,
        kind="life_thread_next",
        payload={
            "person_id": person_id,
            "gen_index": next_idx,
            "circumstance": circumstance,
        },
    )
    return True


def _normalize_sentence_key(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]+", " ", (text or "").lower())).strip()


def _existing_request_sentences(conn: sqlite3.Connection) -> set[str]:
    """Collect normalized pitch/title/cue/outcome sentences across all requests to prevent repetition."""
    seen: set[str] = set()
    for prow in conn.execute("SELECT requests_json FROM people WHERE is_player = 0").fetchall():
        try:
            rlist = json.loads(prow["requests_json"] or "[]")
        except (ValueError, TypeError):
            continue
        for rd in rlist:
            if not isinstance(rd, dict):
                continue
            for k in ("title", "pitch", "scene_cue", "ask_player"):
                v = str(rd.get(k) or "").strip()
                if v:
                    seen.add(_normalize_sentence_key(v))
    return seen


def fire_life_thread_next(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    gen_index: int,
    circumstance: str,
    due_time: str,
) -> bool:
    """Materialize a new 2-step life thread for `person_id` from reusable `content/life_parts/`."""
    parts = _load_life_parts(conn)
    templates = parts.get("templates") or []
    circ_map = parts.get("circumstances") or {}
    res_map = parts.get("residents") or {}
    if not templates or person_id not in res_map:
        return False

    prow = conn.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone()
    if prow is None or int(prow["is_player"] or 0) == 1 or not _person_available_on_ceres(conn, prow):
        return False
    if _resident_has_open_thread(conn, person_id):
        return False

    win = _pick_resident_active_window(conn, person_id)
    if win is None:
        return False
    days_list, from_str, to_str, place_id, place_name = win

    r_kit = res_map[person_id]
    seed = int(get_meta(conn, "seed", "1") or "1")
    resident_first = str(prow["name"]).split()[0]

    # Pick a living, on-Ceres partner (prefer resident's listed partners, fall back to any living kit resident)
    partner_row = None
    candidate_partners = list(r_kit.get("partners") or []) + [
        pid for pid in sorted(res_map.keys()) if pid != person_id and pid not in (r_kit.get("partners") or [])
    ]
    # Rotate partner selection across gen_index so different colleagues appear over time
    preferred_list = [p for p in (r_kit.get("partners") or []) if p != person_id]
    if preferred_list:
        rot = (_det_int(seed, person_id, gen_index, "partner")) % len(preferred_list)
        ordered_partners = preferred_list[rot:] + preferred_list[:rot] + [
            p for p in candidate_partners if p not in preferred_list
        ]
    else:
        ordered_partners = candidate_partners
    for cand_pid in ordered_partners:
        c_row = conn.execute("SELECT * FROM people WHERE id = ?", (cand_pid,)).fetchone()
        if c_row is not None and int(c_row["is_player"] or 0) == 0 and _person_available_on_ceres(conn, c_row):
            partner_row = c_row
            break
    if partner_row is None:
        return False
    partner_id = str(partner_row["id"])
    partner_first = str(partner_row["name"]).split()[0]

    # Track already-used templates/fixtures for this person and sentences across the whole campaign
    used_tpls_person = {
        str(r["template_id"])
        for r in conn.execute(
            "SELECT DISTINCT template_id FROM generated_requests WHERE person_id = ?",
            (person_id,),
        ).fetchall()
    }
    used_tpl_detail_global = {
        (str(r["template_id"]), str(r["detail_id"]))
        for r in conn.execute("SELECT DISTINCT template_id, detail_id FROM generated_requests").fetchall()
    }
    used_fixtures_person = {
        str(r["detail_id"]).split("|")[0]
        for r in conn.execute(
            "SELECT DISTINCT detail_id FROM generated_requests WHERE person_id = ?",
            (person_id,),
        ).fetchall()
        if r["detail_id"]
    }
    used_sentences = _existing_request_sentences(conn)

    circ_key = circumstance if circumstance in circ_map else "aftermath_seasonal_check"
    circ_cfg = circ_map.get(circ_key) or next(iter(circ_map.values()))
    tpl_by_id = {str(t["id"]): t for t in templates if isinstance(t, dict) and t.get("id")}

    # Prioritize templates matched to this circumstance, avoiding repeats for this person
    pref_ids = [str(tid) for tid in (circ_cfg.get("preferred_templates") or []) if str(tid) in tpl_by_id]
    all_ids = [str(t["id"]) for t in templates if isinstance(t, dict) and t.get("id")]
    rot_all = _det_int(seed, person_id, gen_index, "tpl") % max(1, len(all_ids))
    rotated_all = all_ids[rot_all:] + all_ids[:rot_all]
    ordered_tpl_ids = [tid for tid in pref_ids if tid not in used_tpls_person] + [
        tid for tid in rotated_all if tid not in used_tpls_person and tid not in pref_ids
    ]
    if not ordered_tpl_ids:
        # Exhausted all 16 templates for this one resident (~8+ years): stop cleanly rather than repeating
        return False

    fixtures = list(r_kit.get("fixtures") or ["corridor bench"])
    tools = list(r_kit.get("tools") or ["brass wrench"])
    supplies = list(r_kit.get("supplies") or ["spare pack"])
    records = list(r_kit.get("records") or ["shift sheet"])
    hooks = list(circ_cfg.get("hooks") or ["Things shifted around here lately—"])

    # Prefer fixtures not yet used for this resident
    unused_fix = [f for f in fixtures if f not in used_fixtures_person]
    fix_pool = unused_fix if unused_fix else fixtures
    fix_idx = _det_int(seed, person_id, gen_index, "fix") % len(fix_pool)
    tool_idx = _det_int(seed, person_id, gen_index, "tool") % len(tools)
    sup_idx = _det_int(seed, person_id, gen_index, "sup") % len(supplies)
    rec_idx = _det_int(seed, person_id, gen_index, "rec") % len(records)
    hook_idx = _det_int(seed, person_id, gen_index, "hook") % len(hooks)

    chosen_tpl = None
    chosen_vars: dict[str, str] = {}
    chosen_detail_key = ""
    for cand_tid in ordered_tpl_ids:
        tpl = tpl_by_id[cand_tid]
        for attempt in range(len(fix_pool) * len(hooks)):
            fx = fix_pool[(fix_idx + attempt) % len(fix_pool)]
            tl = tools[(tool_idx + attempt) % len(tools)]
            sp = supplies[(sup_idx + attempt) % len(supplies)]
            rc = records[(rec_idx + attempt) % len(records)]
            hk_raw = hooks[(hook_idx + attempt) % len(hooks)]
            detail_key = f"{fx}|{tl}|{sp}|{rc}"
            if (cand_tid, detail_key) in used_tpl_detail_global:
                continue
            hk = hk_raw.format(partner=partner_first, resident=resident_first, place_name=place_name)
            # Fair-favour money cap + insolvency guard
            bal_row = conn.execute("SELECT balance FROM accounts WHERE id = ?", (person_id,)).fetchone()
            npc_bal = int(bal_row["balance"]) if bal_row is not None else 0
            cost_m = int(tpl.get("cost_money", 0) or 0)
            rew_m = int(tpl.get("reward_money", 0) or 0)
            if npc_bal < max(40, rew_m + 10):
                rew_m = 0
                if cost_m > 0:
                    cost_m = 0
            pay_phrase = f"{rew_m} scrip" if rew_m > 0 else "a good turn"
            fmt_vars = {
                "resident": resident_first,
                "partner": partner_first,
                "fixture": fx,
                "tool": tl,
                "supply": sp,
                "record": rc,
                "place_name": place_name,
                "hook": hk,
                "pay_phrase": pay_phrase,
                "_cost_m": str(cost_m),
                "_rew_m": str(rew_m),
            }
            cand_title = str(tpl["title_tpl"]).format(**fmt_vars)
            cand_pitch = str(tpl["pitch_tpl"]).format(**fmt_vars)
            if (
                _normalize_sentence_key(cand_title) in used_sentences
                or _normalize_sentence_key(cand_pitch) in used_sentences
            ):
                continue
            chosen_tpl = tpl
            chosen_vars = fmt_vars
            chosen_detail_key = detail_key
            break
        if chosen_tpl is not None:
            break

    if chosen_tpl is None:
        return False

    cost_m = int(chosen_vars["_cost_m"])
    rew_m = int(chosen_vars["_rew_m"])
    cost_min = int(chosen_tpl.get("cost_minutes", 15) or 15)
    rew_trust = int(chosen_tpl.get("reward_trust", 10) or 10)
    drift_days = int(chosen_tpl.get("drift_after_days", 40) or 40)
    tid = str(chosen_tpl["id"])
    thread_id = f"gen-{person_id}-g{gen_index}-{tid}"
    step1_id = f"gen-{person_id}-g{gen_index}-s1"
    step2_id = f"gen-{person_id}-g{gen_index}-s2"
    step2_alt_id = f"gen-{person_id}-g{gen_index}-s2b"
    notice_key = f"gen:{person_id}:g{gen_index}"
    when_active = {
        "days": days_list,
        "from": from_str,
        "to": to_str,
        "place": place_id,
    }
    next_circs = dict(chosen_tpl.get("next_circumstances") or {})

    step1: dict[str, Any] = {
        "id": step1_id,
        "thread": thread_id,
        "step": 1,
        "generated": True,
        "source_circumstance": circ_key,
        "spoken": bool(chosen_tpl.get("spoken", True)),
        "title": str(chosen_tpl["title_tpl"]).format(**chosen_vars),
        "when_active": when_active,
        "pitch": str(chosen_tpl["pitch_tpl"]).format(**chosen_vars),
        "ask_player": str(chosen_tpl.get("ask_tpl") or "").format(**chosen_vars) if chosen_tpl.get("has_question") else "",
        "cost": {"money": cost_m, "minutes": cost_min},
        "reward": {"money": rew_m, "trust_delta": rew_trust},
        "drift_after_days": drift_days,
        "next_circumstances": next_circs,
        "outcomes": {
            "done": str(chosen_tpl["done_tpl"]).format(**chosen_vars),
            "refused": str(chosen_tpl["refused_tpl"]).format(**chosen_vars),
            "failed": str(chosen_tpl["failed_tpl"]).format(**chosen_vars),
            "drift": str(chosen_tpl["drift_tpl"]).format(**chosen_vars),
        },
        "drift_effects": [
            {
                "type": "place_notice",
                "place": place_id,
                "key": notice_key,
                "text": str(chosen_tpl["drift_notice_tpl"]).format(**chosen_vars),
            },
            {
                "type": "adjust_trust",
                "person": person_id,
                "other": partner_id,
                "delta": 6,
                "note": f"{partner_first} stepped in while {resident_first} needed a hand.",
            },
            {
                "type": "bystander_remark",
                "person": person_id,
                "audience": "world",
                "topics": [chosen_vars["fixture"].split()[-1], partner_first.lower(), chosen_vars["tool"].split()[-1]],
                "text": str(chosen_tpl["drift_anchor_remark_tpl"]).format(**chosen_vars),
            },
            {
                "type": "bystander_remark",
                "person": partner_id,
                "audience": "world",
                "topics": [resident_first.lower(), chosen_vars["fixture"].split()[-1], place_id.split("-")[0]],
                "text": str(chosen_tpl["drift_partner_remark_tpl"]).format(**chosen_vars),
            },
        ],
    }
    if not step1["spoken"] and chosen_tpl.get("scene_cue_tpl"):
        step1["scene_cue"] = str(chosen_tpl["scene_cue_tpl"]).format(**chosen_vars)

    step2_rew_m = 2 if rew_m >= 2 else 0
    reqs_out: list[dict[str, Any]] = [step1]

    if chosen_tpl.get("has_question") and chosen_tpl.get("step2_alt_title_tpl"):
        kw = [str(k) for k in (chosen_tpl.get("answer_keywords") or ["yes"])]
        step2_a: dict[str, Any] = {
            "id": step2_id,
            "thread": thread_id,
            "step": 2,
            "generated": True,
            "requires_request": [{"id": step1_id, "status": "done", "after_days": 3}],
            "requires_answer": {"request_id": step1_id, "matches": kw},
            "blocks_request": [step2_alt_id],
            "closes_requests": [step2_alt_id],
            "title": str(chosen_tpl["step2_title_tpl"]).format(**chosen_vars),
            "when_active": when_active,
            "pitch": str(chosen_tpl["step2_pitch_tpl"]).format(**chosen_vars),
            "ask_player": "",
            "cost": {"money": 0, "minutes": 15},
            "reward": {"money": step2_rew_m, "trust_delta": 10},
            "next_circumstances": next_circs,
            "outcomes": {
                "done": str(chosen_tpl["step2_done_tpl"]).format(**chosen_vars),
                "refused": f"{resident_first} nods calmly. 'No trouble—I'll wrap up the last step myself.'",
                "failed": f"The finish slipped slightly on the {chosen_vars['fixture']}, though {resident_first} shrugs it off.",
            },
            "done_effects": [
                {
                    "type": "place_notice",
                    "place": place_id,
                    "key": notice_key,
                    "text": str(chosen_tpl["step2_notice_tpl"]).format(**chosen_vars),
                },
                {
                    "type": "bystander_remark",
                    "person": partner_id,
                    "audience": "world",
                    "topics": [resident_first.lower(), chosen_vars["fixture"].split()[-1]],
                    "text": str(chosen_tpl["step2_partner_remark_tpl"]).format(**chosen_vars),
                },
            ],
        }
        step2_b: dict[str, Any] = {
            "id": step2_alt_id,
            "thread": thread_id,
            "step": 2,
            "generated": True,
            "requires_request": [{"id": step1_id, "status": "done", "after_days": 3}],
            "requires_answer": {"request_id": step1_id, "not_matches": kw},
            "blocks_request": [step2_id],
            "closes_requests": [step2_id],
            "title": str(chosen_tpl["step2_alt_title_tpl"]).format(**chosen_vars),
            "when_active": when_active,
            "pitch": str(chosen_tpl["step2_alt_pitch_tpl"]).format(**chosen_vars),
            "ask_player": "",
            "cost": {"money": 0, "minutes": 15},
            "reward": {"money": step2_rew_m, "trust_delta": 10},
            "next_circumstances": next_circs,
            "outcomes": {
                "done": str(chosen_tpl["step2_alt_done_tpl"]).format(**chosen_vars),
                "refused": f"{resident_first} packs the {chosen_vars['tool']} back onto the rail. 'Fair enough—I'll close it out later.'",
                "failed": f"The alternate latch jammed once on the {chosen_vars['fixture']} before settling.",
            },
            "done_effects": [
                {
                    "type": "place_notice",
                    "place": place_id,
                    "key": notice_key,
                    "text": str(chosen_tpl["step2_alt_notice_tpl"]).format(**chosen_vars),
                },
                {
                    "type": "bystander_remark",
                    "person": partner_id,
                    "audience": "world",
                    "topics": [resident_first.lower(), chosen_vars["fixture"].split()[-1]],
                    "text": str(chosen_tpl["step2_alt_partner_remark_tpl"]).format(**chosen_vars),
                },
            ],
        }
        reqs_out.extend([step2_a, step2_b])
    else:
        step2: dict[str, Any] = {
            "id": step2_id,
            "thread": thread_id,
            "step": 2,
            "generated": True,
            "requires_request": [{"id": step1_id, "status": "done", "after_days": 3}],
            "title": str(chosen_tpl["step2_title_tpl"]).format(**chosen_vars),
            "when_active": when_active,
            "pitch": str(chosen_tpl["step2_pitch_tpl"]).format(**chosen_vars),
            "ask_player": "",
            "cost": {"money": 0, "minutes": 15},
            "reward": {"money": step2_rew_m, "trust_delta": 10},
            "next_circumstances": next_circs,
            "outcomes": {
                "done": str(chosen_tpl["step2_done_tpl"]).format(**chosen_vars),
                "refused": f"{resident_first} waves it off easily. 'No bother—I'll finish tidying the {chosen_vars['fixture']} myself.'",
                "failed": f"The follow-up on the {chosen_vars['fixture']} came up slightly short, though {resident_first} took it in stride.",
            },
            "done_effects": [
                {
                    "type": "place_notice",
                    "place": place_id,
                    "key": notice_key,
                    "text": str(chosen_tpl["step2_notice_tpl"]).format(**chosen_vars),
                },
                {
                    "type": "bystander_remark",
                    "person": partner_id,
                    "audience": "world",
                    "topics": [resident_first.lower(), chosen_vars["fixture"].split()[-1]],
                    "text": str(chosen_tpl["step2_partner_remark_tpl"]).format(**chosen_vars),
                },
            ],
        }
        reqs_out.append(step2)

    event_log.append(
        sim_time=due_time,
        event_type="life_thread_generated",
        actor_id="system",
        location_id=place_id,
        visibility="system",
        payload={
            "person_id": person_id,
            "thread_id": thread_id,
            "gen_index": gen_index,
            "source_circumstance": circ_key,
            "template_id": tid,
            "detail_id": chosen_detail_key,
            "requests": reqs_out,
        },
    )
    # Schedule slow world drift for Step 1 so untouched generated threads also resolve to a named partner!
    drift_due = add_duration(due_time, hours=max(24, drift_days * 24))
    schedule_due_event(
        event_log,
        sim_time=due_time,
        due_id=f"thread_drift:{step1_id}",
        due_time=drift_due,
        priority=PRIORITY_THREAD_DRIFT,
        kind="thread_drift",
        payload={"request_id": step1_id, "person_id": person_id},
    )
    return True


def fire_life_pulse(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    quarter_index: int,
    due_time: str,
) -> int:
    """Quarterly station life pulse: ensures >= 5 living residents have fresh needs under way each quarter."""
    parts = _load_life_parts(conn)
    res_map = parts.get("residents") or {}
    if not res_map or not parts.get("templates"):
        return 0

    # Schedule next quarter's pulse 90 days later
    next_q = int(quarter_index) + 1
    schedule_due_event(
        event_log,
        sim_time=due_time,
        due_id=f"life_pulse:q{next_q}",
        due_time=add_duration(due_time, hours=90 * 24),
        priority=PRIORITY_LIFE_PULSE,
        kind="life_pulse",
        payload={"quarter_index": next_q},
    )

    # Count living residents who already started a generated thread in the last 30 days or have one pending within 45 days
    recent_cut = add_duration(due_time, hours=-30 * 24)
    soon_cut = add_duration(due_time, hours=45 * 24)
    active_soon: set[str] = set()
    for gr in conn.execute(
        "SELECT DISTINCT person_id FROM generated_requests WHERE created_at >= ?",
        (recent_cut,),
    ).fetchall():
        active_soon.add(str(gr["person_id"]))
    for drow in conn.execute(
        "SELECT payload_json, due_time FROM due_events WHERE status = 'pending' AND kind = 'life_thread_next'"
    ).fetchall():
        try:
            pl = json.loads(drow["payload_json"] or "{}")
            if pl.get("person_id") and str(drow["due_time"]) <= soon_cut:
                active_soon.add(str(pl["person_id"]))
        except (ValueError, TypeError):
            pass

    target_count = 6
    if len(active_soon) >= target_count:
        return 0

    # Residents who already have ANY pending life_thread_next or open thread are skipped for new scheduling
    busy_people: set[str] = set(active_soon)
    for drow in conn.execute(
        "SELECT payload_json FROM due_events WHERE status = 'pending' AND kind IN ('life_thread_next', 'thread_drift')"
    ).fetchall():
        try:
            pl = json.loads(drow["payload_json"] or "{}")
            if pl.get("person_id"):
                busy_people.add(str(pl["person_id"]))
        except (ValueError, TypeError):
            pass

    seed = int(get_meta(conn, "seed", "1") or "1")
    fallback_circs = [
        "aftermath_seasonal_check",
        "aftermath_worn_gear",
        "aftermath_schedule_clash",
        "aftermath_record_backlog",
        "aftermath_short_supply",
        "aftermath_new_contact",
    ]
    # Rank idle living residents by fewest generated threads so secondary residents (Kofi, Meera, Dov, Harun) rotate in
    idle: list[tuple[int, int, str]] = []
    for pid in sorted(res_map.keys()):
        if pid in busy_people:
            continue
        prow = conn.execute("SELECT * FROM people WHERE id = ?", (pid,)).fetchone()
        if prow is None or int(prow["is_player"] or 0) == 1 or not _person_available_on_ceres(conn, prow):
            continue
        cnt = int(
            conn.execute(
                "SELECT COUNT(DISTINCT thread_id) FROM generated_requests WHERE person_id = ?",
                (pid,),
            ).fetchone()[0]
        )
        tie = _det_int(seed, quarter_index, pid) % 10000
        idle.append((cnt, tie, pid))
    idle.sort()

    scheduled = 0
    for idx, (_cnt, _tie, pid) in enumerate(idle):
        if len(active_soon) + scheduled >= target_count:
            break
        saved_circ = get_thread_flag(conn, f"circ:{pid}")
        circ = str(saved_circ) if isinstance(saved_circ, str) and saved_circ else fallback_circs[(quarter_index + idx) % len(fallback_circs)]
        delay_d = 4 + idx * 7
        if schedule_life_thread_next(conn, event_log, person_id=pid, sim_time=due_time, circumstance=circ, delay_days=delay_d):
            scheduled += 1
    return scheduled


def schedule_initial_thread_drifts(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    start_time: str,
) -> int:
    """Enqueue slow autonomous world-drift events for Step-1 life threads and quarterly life pulses."""
    scheduled = 0
    for prow in conn.execute("SELECT * FROM people WHERE is_player = 0 ORDER BY id ASC").fetchall():
        for rd in person_requests_defs(prow):
            # Only root requests (no requires_request / requires_any_request) get initial drift timers
            if rd.get("requires_request") or rd.get("requires_any_request"):
                continue
            drift_days = rd.get("drift_after_days")
            if drift_days is None:
                continue
            min_day = float(rd.get("min_day", 0) or 0)
            total_hours = max(24, int(round((min_day + float(drift_days)) * 24)))
            due_time = add_duration(start_time, hours=total_hours)
            rid = str(rd["id"])
            schedule_due_event(
                event_log,
                sim_time=start_time,
                due_id=f"thread_drift:{rid}",
                due_time=due_time,
                priority=PRIORITY_THREAD_DRIFT,
                kind="thread_drift",
                payload={"request_id": rid, "person_id": str(prow["id"])},
            )
            scheduled += 1
    # Start quarterly station pulse at Day 92 (Q2 onward) when reusable life_parts are loaded
    parts = _load_life_parts(conn)
    if parts.get("templates") and parts.get("residents"):
        schedule_due_event(
            event_log,
            sim_time=start_time,
            due_id="life_pulse:q2",
            due_time=add_duration(start_time, hours=92 * 24),
            priority=PRIORITY_LIFE_PULSE,
            kind="life_pulse",
            payload={"quarter_index": 2},
        )
    return scheduled


def fire_thread_drift(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    request_id: str,
    due_time: str,
) -> bool:
    """Slowly advance an untouched life thread when the player never intervened."""
    found = find_request_by_id(conn, request_id)
    if found is None:
        return False
    npc_row, rd = found
    if not _person_available_on_ceres(conn, npc_row):
        return False
    all_states = all_request_states(conn)
    st = all_states.get(request_id)
    if st is not None and st["status"] in TERMINAL_REQUEST_STATUSES:
        return False
    if _is_blocked_by_conflicts(rd, all_states):
        return False

    outcomes = rd.get("outcomes") if isinstance(rd.get("outcomes"), dict) else {}
    drift_text = str(outcomes.get("drift") or f"{npc_row['name']} moved ahead without waiting.")
    npc_loc, _ = effective_person_location(conn, npc_row, due_time)
    event_log.append(
        sim_time=due_time,
        event_type="person_request_updated",
        actor_id=str(npc_row["id"]),
        location_id=npc_loc,
        visibility="system",
        payload={
            "request_id": request_id,
            "person_id": str(npc_row["id"]),
            "status": "drifted",
            "outcome_text": drift_text,
        },
    )
    apply_request_effects(
        conn,
        event_log,
        npc_row=npc_row,
        rd=rd,
        player_id=None,
        place_id=npc_loc,
        sim_time=due_time,
        outcome_kind="drifted",
    )
    next_drift = rd.get("next_drift")
    if isinstance(next_drift, dict) and next_drift.get("request_id"):
        nrid = str(next_drift["request_id"])
        nfound = find_request_by_id(conn, nrid)
        if nfound is not None:
            nrows, _ = nfound
            ndays = max(1, int(next_drift.get("after_days", 14) or 14))
            ndue = add_duration(due_time, hours=ndays * 24)
            schedule_due_event(
                event_log,
                sim_time=due_time,
                due_id=f"thread_drift:{nrid}",
                due_time=ndue,
                priority=PRIORITY_THREAD_DRIFT,
                kind="thread_drift",
                payload={"request_id": nrid, "person_id": str(nrows["id"])},
            )
    return True


def close_person_threads_on_unavailable(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    sim_time: str,
    reason: str = "person_died",
) -> list[str]:
    """Close open life-thread requests and cancel drift timers when an anchor dies, goes missing, or departs."""
    prow = conn.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone()
    if prow is None:
        return []
    defs = person_requests_defs(prow)
    states = person_request_states(conn, person_id, world=True)
    closed: list[str] = []
    name = str(prow["name"] or person_id)

    cancel_pending_by_prefix(
        conn,
        event_log,
        sim_time=sim_time,
        prefix=f"life_thread_next:{person_id}:",
        reason=reason,
    )

    for rd in defs:
        rid = str(rd["id"])
        cancel_due_event(
            event_log,
            sim_time=sim_time,
            due_id=f"thread_drift:{rid}",
            reason=reason,
        )
        st = states.get(rid)
        if st is not None and st["status"] == "raised":
            if reason == "person_died":
                msg = f"Closed after {name}'s death."
            elif reason == "person_missing":
                msg = f"Closed after {name} went missing."
            else:
                msg = f"{name} left Ceres before this could be finished."
            event_log.append(
                sim_time=sim_time,
                event_type="person_request_updated",
                actor_id="system",
                location_id=None,
                visibility="system",
                payload={
                    "request_id": rid,
                    "person_id": person_id,
                    "status": "closed",
                    "outcome_text": msg,
                },
            )
            closed.append(rid)

    # Clear unspoken bystander remarks queued for a dead/missing resident
    if reason in ("person_died", "person_missing"):
        for rrow in conn.execute(
            "SELECT id FROM thread_remarks WHERE person_id = ? AND spoken_at IS NULL",
            (person_id,),
        ).fetchall():
            event_log.append(
                sim_time=sim_time,
                event_type="thread_remark_spoken",
                actor_id="system",
                location_id=None,
                visibility="system",
                payload={"remark_id": str(rrow["id"]), "player_id": None},
            )
    return closed


def on_heir_takeover(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    deceased_id: str,
    heir_id: str,
    sim_time: str,
    location_id: str | None = None,
) -> dict[str, int]:
    """Transfer what `deceased_id` plausibly told or left to their named `heir_id`.

    Never called for strangers (`public_auction_new_arrival`), who start knowing nothing.
    Respects `keep_source_private=1` (sworn secrets are not copied) and never copies
    unasked/open requests (preserving 7a so residents still raise open requests themselves).
    """
    dec_row = conn.execute("SELECT name FROM people WHERE id = ?", (deceased_id,)).fetchone()
    dec_name = str(dec_row["name"]) if dec_row is not None else deceased_id

    heir_known_facts = {
        str(r["fact_id"])
        for r in conn.execute("SELECT fact_id FROM knowledge_claims WHERE person_id = ?", (heir_id,)).fetchall()
    }
    claims_out: list[dict[str, Any]] = []
    seen_fids: set[str] = set()
    for cl in conn.execute(
        """
        SELECT fact_id, belief, belief_bool, confidence, is_accurate
        FROM knowledge_claims
        WHERE person_id = ? AND keep_source_private = 0
        ORDER BY source_event_seq ASC
        """,
        (deceased_id,),
    ).fetchall():
        fid = str(cl["fact_id"])
        if fid in heir_known_facts or fid in seen_fids:
            continue
        seen_fids.add(fid)
        claims_out.append(
            {
                "fact_id": fid,
                "belief": str(cl["belief"]),
                "belief_bool": cl["belief_bool"],
                "confidence": str(cl["confidence"] or "certain"),
                "is_accurate": int(cl["is_accurate"] or 1),
                "source_detail": f"Told by {dec_name} before their death",
            }
        )

    details_out: list[dict[str, Any]] = []
    for det in conn.execute(
        """
        SELECT id, person_id, subject, text
        FROM person_details
        WHERE player_id = ? AND person_id != ?
        ORDER BY created_event_seq ASC
        """,
        (deceased_id, heir_id),
    ).fetchall():
        details_out.append(
            {
                "id": f"{det['id']}:heir:{heir_id}",
                "person_id": str(det["person_id"]),
                "subject": str(det["subject"]),
                "text": str(det["text"]),
            }
        )

    items_out: list[dict[str, Any]] = []
    for it in conn.execute(
        """
        SELECT item_id, label, note, source_person_id, source_request_id
        FROM player_items
        WHERE player_id = ?
        ORDER BY created_event_seq ASC
        """,
        (deceased_id,),
    ).fetchall():
        items_out.append(
            {
                "item_id": str(it["item_id"]),
                "label": str(it["label"]),
                "note": str(it["note"] or ""),
                "source_person_id": it["source_person_id"],
                "source_request_id": it["source_request_id"],
            }
        )

    completed_reqs: list[dict[str, Any]] = []
    for rq in conn.execute(
        """
        SELECT request_id, person_id, status, raised_at, resolved_at, outcome_text
        FROM player_request_log
        WHERE player_id = ? AND status = 'done' AND person_id != ?
        ORDER BY updated_event_seq ASC
        """,
        (deceased_id, heir_id),
    ).fetchall():
        completed_reqs.append(
            {
                "request_id": str(rq["request_id"]),
                "person_id": str(rq["person_id"]),
                "status": str(rq["status"]),
                "raised_at": rq["raised_at"],
                "resolved_at": rq["resolved_at"],
                "outcome_text": str(rq["outcome_text"] or ""),
            }
        )

    if claims_out or details_out or items_out or completed_reqs:
        event_log.append(
            sim_time=sim_time,
            event_type="heir_knowledge_inherited",
            actor_id="system",
            location_id=location_id,
            visibility="system",
            payload={
                "deceased_id": deceased_id,
                "heir_id": heir_id,
                "claims": claims_out,
                "details": details_out,
                "items": items_out,
                "completed_requests": completed_reqs,
            },
        )
    return {
        "claims": len(claims_out),
        "details": len(details_out),
        "items": len(items_out),
        "completed_requests": len(completed_reqs),
    }


def consume_thread_remark(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    npc_id: str,
    player_id: str,
    topic: str,
    sim_time: str,
    place_id: str,
) -> str | None:
    """Return and mark spoken one queued remark for `npc_id` visible to `player_id` (once per player)."""
    rows = conn.execute(
        """
        SELECT id, text, topics_json
        FROM thread_remarks
        WHERE person_id = ?
          AND spoken_at IS NULL
          AND (target_player_id IS NULL OR target_player_id = ?)
          AND id NOT IN (SELECT remark_id FROM thread_remark_seen WHERE player_id = ?)
        ORDER BY created_event_seq ASC, id ASC
        """,
        (npc_id, player_id, player_id),
    ).fetchall()
    if not rows:
        return None
    topic_low = (topic or "").lower()
    chosen = None
    if topic_low:
        for r in rows:
            try:
                tlist = json.loads(r["topics_json"] or "[]")
            except (ValueError, TypeError):
                tlist = []
            if tlist and any(str(tok).lower() in topic_low for tok in tlist):
                chosen = r
                break
    if chosen is None:
        chosen = rows[0]
    event_log.append(
        sim_time=sim_time,
        event_type="thread_remark_spoken",
        actor_id=npc_id,
        location_id=place_id,
        visibility="private",
        payload={"remark_id": str(chosen["id"]), "player_id": player_id},
    )
    return str(chosen["text"])


def person_remembered_answers(
    conn: sqlite3.Connection,
    person_id: str,
    *,
    player_id: str | None = None,
) -> list[dict[str, Any]]:
    pid = player_id if player_id is not None else (get_meta(conn, "player_id") or "")
    rows = conn.execute(
        """
        SELECT id, request_id, question, answer, created_at
        FROM person_player_answers
        WHERE person_id = ? AND player_id = ?
        ORDER BY created_event_seq ASC, id ASC
        """,
        (person_id, pid),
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
    viewer_id: str | None = None,
    place_id: str | None = None,
    sim_time: str | None = None,
    include_unraised: bool = False,
) -> list[dict[str, Any]]:
    """Return requests this resident has raised/noticed/completed with `viewer_id` (never leaking others' history)."""
    defs = person_requests_defs(npc_row)
    if not defs:
        return []
    states = person_request_states(conn, str(npc_row["id"]), player_id=viewer_id, world=False)
    world_states = person_request_states(conn, str(npc_row["id"]), world=True)
    out: list[dict[str, Any]] = []
    for rd in defs:
        rid = str(rd["id"])
        st = states.get(rid)
        if st is None and not include_unraised:
            continue
        if st is not None and st["status"] == "drifted":
            # Offscreen silent drift stays out of active request lists unless explicitly discussed
            continue
        wst = world_states.get(rid)
        world_terminal = wst is not None and wst["status"] in TERMINAL_REQUEST_STATUSES
        eligible_now = (
            (not world_terminal)
            and is_request_eligible(
                conn,
                npc_row,
                rd,
                player_id=viewer_id,
                place_id=place_id,
                sim_time=sim_time,
                check_schedule=True,
            )
            if (place_id is not None and sim_time is not None)
            else False
        )
        if st is None:
            if not eligible_now:
                continue
            if not is_request_spoken(rd):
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
            "active_now": eligible_now,
        }
        if not is_request_spoken(rd):
            entry["spoken"] = False
            if rd.get("scene_cue"):
                entry["scene_cue"] = str(rd["scene_cue"])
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
                "text": str(pr["summary"] or ""),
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
    for rid, st in person_request_states(conn, npc_id, player_id=viewer_id, world=False).items():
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

