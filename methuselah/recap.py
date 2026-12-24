"""Player-safe session recap for returning players (`recap` and `load`, Ninth additions)."""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from methuselah.clock import DEFAULT_START_TIME, format_human_time, seconds_between
from methuselah.knowledge import get_attribute
from methuselah.ledger import account_balance
from methuselah.refs import person_ref_token, protect_player_text
from methuselah.time_flow import shift_attended_minutes
from methuselah.visibility import (
    _build_viewer_projection_context,
    met_person_ids,
    project_output_for_viewer,
    view_contracts,
    view_history,
    view_ledger,
    view_promises,
)
from methuselah.world import get_meta


_NON_NOUN_TOPIC_FIRST_WORDS = frozenset({
    "i", "i'm", "im", "i'll", "i've", "we", "we're", "you", "you're", "my",
    "hello", "hi", "hey", "morning", "afternoon", "evening", "good",
    "thanks", "thank", "sorry", "please", "excuse",
    "how", "what", "who", "where", "when", "why", "which",
    "do", "does", "did", "can", "could", "will", "would", "should",
    "is", "are", "was", "were", "have", "has", "had",
    "tell", "ask", "need", "want", "looking", "just", "yes", "no", "yeah", "nope",
})


def format_talk_summary_sentence(
    who: str,
    raw_topic: str,
    *,
    when_short: str | None = None,
    npc_initiated: bool = False,
    you_subject: bool = False,
    protect_text: bool = True,
) -> str:
    """Format a `dialogue_talked` recap/history line as a grammatical English sentence."""
    cleaned = " ".join((raw_topic or "").strip().split())
    suffix = f" ({when_short})" if when_short else ""
    if not cleaned:
        if npc_initiated:
            return f"{who} spoke with you{suffix}."
        prefix = "You spoke" if you_subject else "Spoke"
        return f"{prefix} with {who}{suffix}."

    # Decide if `cleaned` is a compact noun phrase suitable for "about <topic>",
    # versus a full sentence, question, or greeting that should be quoted cleanly.
    has_clause_punct = any(ch in cleaned for ch in ("?", "!", ".", ",", ";", ":", '"'))
    words = cleaned.split()
    first_word = re.sub(r"^[^a-zA-Z']+|[^a-zA-Z']+$", "", words[0]).lower() if words else ""
    is_noun_topic = (
        not has_clause_punct
        and len(cleaned) <= 48
        and len(words) <= 6
        and first_word not in _NON_NOUN_TOPIC_FIRST_WORDS
    )

    shown = protect_player_text(cleaned[:140]) if protect_text else cleaned[:140]
    if is_noun_topic:
        if npc_initiated:
            return f"{who} spoke with you about {shown}{suffix}."
        prefix = "You spoke" if you_subject else "Spoke"
        return f"{prefix} with {who} about {shown}{suffix}."

    if npc_initiated:
        return f'{who} spoke with you, saying "{shown}"{suffix}.'
    prefix = "You spoke" if you_subject else "Spoke"
    return f'{prefix} with {who}, saying "{shown}"{suffix}.'


def _name_for_entity(conn: sqlite3.Connection, entity_id: str | None) -> str:
    if not entity_id:
        return "someone"
    s = str(entity_id).strip()
    if s.startswith("bystander:"):
        pid = s.split(":", 1)[1].strip()
        prow = conn.execute("SELECT name FROM places WHERE id = ?", (pid,)).fetchone()
        pname = str(prow["name"]) if (prow is not None and prow["name"]) else pid.replace("-", " ")
        return f"a bystander at {pname}"
    if s.startswith(("person-", "note-")) and s.split("-", 1)[1].isdigit():
        return s
    p_row = conn.execute("SELECT id FROM people WHERE id = ?", (s,)).fetchone()
    if p_row is not None:
        return person_ref_token(p_row["id"])
    for tbl in ("ships", "places", "accounts"):
        row = conn.execute(f"SELECT name FROM {tbl} WHERE id = ?", (s,)).fetchone()
        if row is not None and row["name"]:
            return str(row["name"])
    return s.replace("-", " ").replace("_", " ").strip()


def world_changes_since(
    conn: sqlite3.Connection,
    viewer_id: str,
    since_time: str,
    *,
    since_seq: int = 0,
) -> list[str]:
    """Return player-visible world-change summary lines from events since `since_time` in O(k) time."""
    now = get_meta(conn, "current_time", DEFAULT_START_TIME) or DEFAULT_START_TIME
    rows = conn.execute(
        """
        SELECT seq, sim_time, event_type, actor_id, location_id, visibility, payload_json
        FROM events
        WHERE seq > ? AND sim_time >= ?
          AND event_type IN (
              'ship_departed', 'ship_arrived', 'ship_lost', 'ship_status_changed',
              'person_died', 'notice_observed', 'trace_added', 'job_ended'
          )
        ORDER BY seq ASC
        """,
        (int(since_seq), since_time),
    ).fetchall()
    if not rows:
        return []

    player_row = conn.execute("SELECT location_id FROM people WHERE id = ?", (viewer_id,)).fetchone()
    player_loc = str(player_row["location_id"]) if player_row is not None else ""
    changes: list[str] = []
    seen_change_keys: set[str] = set()

    for r in rows:
        etype = str(r["event_type"])
        vis = str(r["visibility"] or "public")
        actor = str(r["actor_id"] or "")
        if vis == "system":
            continue
        if vis == "private" and actor != viewer_id:
            continue
        p = json.loads(r["payload_json"])
        when_short = format_human_time(str(r["sim_time"] or now))
        line: str | None = None

        if etype == "ship_departed":
            sname = _name_for_entity(conn, p.get("ship_id"))
            line = f"{sname} departed on {when_short}."
        elif etype == "ship_arrived":
            sname = _name_for_entity(conn, p.get("ship_id"))
            line = f"{sname} arrived on {when_short}."
        elif etype == "ship_lost":
            sname = _name_for_entity(conn, p.get("ship_id"))
            line = f"{sname} was posted overdue and presumed lost ({when_short})."
        elif etype == "ship_status_changed":
            sname = _name_for_entity(conn, p.get("ship_id"))
            st = str(p.get("status") or "")
            if st in ("grounded", "lost", "departed", "arrived"):
                line = f"{sname} status changed to {st} ({when_short})."
        elif etype == "person_died":
            dname = p.get("name") or _name_for_entity(conn, p.get("person_id"))
            cause = p.get("official_cause")
            line = (
                f"{dname} died ({cause}) on {p.get('date') or when_short}."
                if cause
                else f"{dname} died on {p.get('date') or when_short}."
            )
        elif etype == "notice_observed":
            if actor != viewer_id:
                continue
            txt = str(p.get("text") or "").strip()
            if txt:
                line = f"You noticed ({when_short}): {txt}"
        elif etype == "trace_added":
            t_vis = str(p.get("visibility") or "public")
            t_place = str(p.get("place_id") or r["location_id"] or "")
            if t_vis != "public":
                continue
            if p.get("channel") != "death_notice" and t_place and player_loc and t_place != player_loc:
                continue
            txt = str(p.get("summary") or p.get("title") or "").strip()
            if txt:
                line = f"Notice ({when_short}): {txt}"
        elif etype == "job_ended" and p.get("status") == "expired":
            if actor not in (viewer_id, "system", ""):
                continue
            jname = _name_for_entity(conn, p.get("job_id"))
            line = f"Job offer expired ({when_short}): {jname}."

        if line and line not in seen_change_keys:
            seen_change_keys.add(line)
            changes.append(line)

    if not changes:
        return []
    projected = project_output_for_viewer(conn, viewer_id, {"changes": changes[-8:]}, storyteller=False)
    return list(projected.get("changes") or [])


_AGREED_PLAN_TIME_RE = re.compile(
    r"\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|tomorrow|tonight|"
    r"this\s+evening|next\s+week|[01]?\d:[0-5]\d|at\s+(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve))\b",
    re.IGNORECASE,
)
_AGREED_PLAN_EVENT_RE = re.compile(
    r"\b(?:reading\s+hour|chess|meet|go\s+with\s+you|together|still\s+stands|works\s+well|"
    r"see\s+you|count\s+me\s+in|i'll\s+be\s+there|i'll\s+meet|deal|plan|agreed|join\s+you)\b",
    re.IGNORECASE,
)


_AGREED_PLAN_NEAR_TIME_RE = re.compile(
    r"\b(?:tomorrow|tonight|this\s+evening)\b",
    re.IGNORECASE,
)
_AGREED_PLAN_WEEKDAY_RE = re.compile(
    r"\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
    re.IGNORECASE,
)


def extract_agreed_talk_plans(
    conn: sqlite3.Connection,
    viewer_id: str,
    *,
    person_id: str | None = None,
    limit: int = 4,
) -> list[str]:
    """Extract informal plans agreed in spoken exchanges (`person_exchanges`) that were never formally booked.

    Strictly derived from recorded player exchanges — never invented.
    Automatically omits deceased/missing residents and stale past-date plans.
    """
    now = get_meta(conn, "current_time", DEFAULT_START_TIME) or DEFAULT_START_TIME
    if person_id:
        rows = conn.execute(
            """
            SELECT pe.person_id, pe.player_said, pe.npc_said, pe.sim_time, p.status AS person_status
            FROM person_exchanges pe
            LEFT JOIN people p ON p.id = pe.person_id
            WHERE pe.player_id = ? AND pe.person_id = ?
            ORDER BY pe.created_event_seq ASC
            """,
            (viewer_id, person_id),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT pe.person_id, pe.player_said, pe.npc_said, pe.sim_time, p.status AS person_status
            FROM person_exchanges pe
            LEFT JOIN people p ON p.id = pe.person_id
            WHERE pe.player_id = ?
            ORDER BY pe.created_event_seq ASC
            """,
            (viewer_id,),
        ).fetchall()

    plans: list[str] = []
    seen_keys: set[tuple[str, str]] = set()
    for r in rows:
        pid = str(r["person_id"] or "")
        if not pid or pid.startswith("bystander:"):
            continue
        # Never remind the player to meet a deceased or missing resident
        if r["person_status"] is not None and str(r["person_status"]) != "alive":
            continue
        ps = " ".join(str(r["player_said"] or "").strip().split())
        ns = " ".join(str(r["npc_said"] or "").strip().split())
        both = f"{ps} {ns}"
        if not (_AGREED_PLAN_TIME_RE.search(both) and _AGREED_PLAN_EVENT_RE.search(both)):
            continue
        # Require agreement/engagement from the resident as well as the player
        if not (_AGREED_PLAN_EVENT_RE.search(ns) or _AGREED_PLAN_TIME_RE.search(ns)):
            continue
        # Drop stale past-date plans so old exchanges stop haunting recap
        ex_time = str(r["sim_time"] or DEFAULT_START_TIME)
        age_secs = seconds_between(ex_time, now)
        if age_secs > 14 * 86400:
            continue
        if _AGREED_PLAN_NEAR_TIME_RE.search(both) and age_secs > 48 * 3600:
            continue
        if _AGREED_PLAN_WEEKDAY_RE.search(both) and not re.search(r"\bnext\s+week\b", both, re.IGNORECASE) and age_secs > 8 * 86400:
            continue
        # Build a concise summary anchored to the recorded words
        snippet = protect_player_text((ps if _AGREED_PLAN_TIME_RE.search(ps) else ns)[:150])
        time_toks = sorted({m.group(0).lower() for m in _AGREED_PLAN_TIME_RE.finditer(both)})
        dedup_key = (pid, " ".join(time_toks[:2]))
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)
        who = person_ref_token(pid)
        when_short = format_human_time(ex_time)
        plans.append(f'Agreed with {who} ({when_short}): "{snippet}"')
    return plans[-limit:]


def build_recap(
    conn: sqlite3.Connection,
    viewer_id: str,
    *,
    since_time: str | None = None,
) -> dict[str, Any]:
    """Summarize in plain sentences what the player knows changed, owes/is owed, promised, and was doing."""
    now = get_meta(conn, "current_time", DEFAULT_START_TIME) or DEFAULT_START_TIME
    player = conn.execute("SELECT * FROM people WHERE id = ?", (viewer_id,)).fetchone()
    if player is None:
        return {"time": now, "sentences": ["No active character found."]}

    recap_ctx = _build_viewer_projection_context(conn, viewer_id)
    entity_name_cache: dict[str, str] = {}
    job_title_cache: dict[str, str] = {}

    def _cached_entity_name(eid: str | None) -> str:
        if not eid:
            return "someone"
        key = str(eid).strip()
        cached = entity_name_cache.get(key)
        if cached is not None:
            return cached
        if key in recap_ctx.all_person_ids:
            val = person_ref_token(key)
        else:
            val = _name_for_entity(conn, key)
        entity_name_cache[key] = val
        return val

    def _cached_job_title(jid: str | None) -> str:
        if not jid:
            return "job"
        key = str(jid)
        cached = job_title_cache.get(key)
        if cached is not None:
            return cached
        jrow = conn.execute("SELECT title FROM jobs WHERE id = ?", (key,)).fetchone()
        val = str(jrow["title"]) if jrow else _cached_entity_name(key)
        job_title_cache[key] = val
        return val

    place_id = player["location_id"]
    place_name = _cached_entity_name(place_id)
    money = account_balance(conn, viewer_id)
    nights_left = int(player["bunk_nights_left"] or 0)
    bunk_place = player["bunk_place_id"]
    bunk_name = _cached_entity_name(bunk_place) if bunk_place else None
    bunk_locked = bool(get_attribute(conn, viewer_id, "bunk_locked", False)) or nights_left <= 0

    sentences: list[str] = [
        f"It is {format_human_time(now)} at {place_name}. You have {money} scrip."
    ]
    if bunk_place:
        if bunk_locked or nights_left <= 0:
            sentences.append(
                f"Your paid bunk nights at {bunk_name} have run out; your bunk is locked until you pay."
            )
        elif nights_left == 1:
            sentences.append(f"You have 1 paid night left on your bunk at {bunk_name}.")
        else:
            sentences.append(f"You have {nights_left} paid nights left on your bunk at {bunk_name}.")

    # Player-safe history only (strictly routed through visibility.py, reusing per-call context)
    hist = view_history(conn, viewer_id, storyteller=False, limit=400, _ctx=recap_ctx)["events"]
    if since_time:
        hist = [ev for ev in hist if ev.get("time", "") >= since_time]

    exchange_keys: set[tuple[str, str]] = {
        (str(r["person_id"]), str(r["sim_time"]))
        for r in conn.execute(
            "SELECT person_id, sim_time FROM person_exchanges WHERE player_id = ?",
            (viewer_id,),
        ).fetchall()
    }

    changes: list[str] = []
    seen_change_keys: set[str] = set()
    recent_actions: list[str] = []
    seen_exchange_sigs: set[tuple[str, str]] = set()
    detail_moments: list[tuple[str, str]] = []  # (subject_key, line)
    earlier_person_moments: list[tuple[str, str]] = []  # (person_id, line)
    last_doing_people: set[str] = set()

    for ev in hist:
        etype = ev.get("type", "")
        p = ev.get("payload") or {}
        when_short = format_human_time(ev.get("time", now))
        if etype == "ship_departed":
            sname = _cached_entity_name(p.get("ship_id"))
            line = f"{sname} departed on {when_short}."
            if line not in seen_change_keys:
                seen_change_keys.add(line)
                changes.append(line)
        elif etype == "ship_arrived":
            sname = _cached_entity_name(p.get("ship_id"))
            line = f"{sname} arrived on {when_short}."
            if line not in seen_change_keys:
                seen_change_keys.add(line)
                changes.append(line)
        elif etype == "ship_lost":
            sname = _cached_entity_name(p.get("ship_id"))
            line = f"{sname} was posted overdue and presumed lost ({when_short})."
            if line not in seen_change_keys:
                seen_change_keys.add(line)
                changes.append(line)
        elif etype == "ship_status_changed":
            sname = _cached_entity_name(p.get("ship_id"))
            st = str(p.get("status") or "")
            if st in ("grounded", "lost", "departed", "arrived"):
                line = f"{sname} status changed to {st} ({when_short})."
                if line not in seen_change_keys:
                    seen_change_keys.add(line)
                    changes.append(line)
        elif etype == "person_died":
            dname = p.get("name") or _cached_entity_name(p.get("person_id"))
            cause = p.get("cause")
            line = f"{dname} died ({cause}) on {p.get('date') or when_short}." if cause else f"{dname} died on {p.get('date') or when_short}."
            if line not in seen_change_keys:
                seen_change_keys.add(line)
                changes.append(line)
        elif etype == "notice_observed":
            txt = str(p.get("text") or "").strip()
            if txt:
                line = f"You noticed ({when_short}): {txt}"
                if line not in seen_change_keys:
                    seen_change_keys.add(line)
                    changes.append(line)
        elif etype == "trace_added":
            txt = str(p.get("summary") or p.get("title") or "").strip()
            if txt:
                line = f"Notice ({when_short}): {txt}"
                if line not in seen_change_keys:
                    seen_change_keys.add(line)
                    changes.append(line)
        elif etype == "job_ended" and p.get("status") == "expired":
            jname = _cached_entity_name(p.get("job_id"))
            line = f"Job offer expired ({when_short}): {jname}."
            if line not in seen_change_keys:
                seen_change_keys.add(line)
                changes.append(line)
        elif etype == "person_detail_recorded":
            raw_pid = str(p.get("person_id") or "")
            dtxt = protect_player_text(str(p.get("text") or "").strip()[:150])
            if dtxt:
                if raw_pid.startswith("bystander:"):
                    place_label = _cached_entity_name(raw_pid.split(":", 1)[1])
                    dline = f"At {place_label}: {dtxt}"
                else:
                    who = _cached_entity_name(raw_pid)
                    dline = f"With {who}: {dtxt}"
                detail_moments.append((f"detail:{raw_pid}:{dtxt[:32].lower()}", dline))
        elif etype == "person_exchange_recorded":
            raw_pid = str(p.get("person_id") or "")
            who = _cached_entity_name(raw_pid)
            ps = protect_player_text(str(p.get("player_said") or "").strip()[:140])
            ns = protect_player_text(str(p.get("npc_said") or "").strip()[:180])
            sig = (str(ev.get("time") or ""), ps[:80].lower())
            if sig in seen_exchange_sigs:
                continue
            seen_exchange_sigs.add(sig)
            if ps and ns:
                ex_line = f"With {who} ({when_short}): you said \"{ps}\"; they answered \"{ns}\""
            elif ns:
                ex_line = f"{who} told you ({when_short}): \"{ns}\""
            elif ps:
                ex_line = f"Spoke with {who} ({when_short}): \"{ps}\""
            else:
                ex_line = ""
            if ex_line:
                recent_actions.append(ex_line)
                if raw_pid and not raw_pid.startswith("bystander:"):
                    short_m = protect_player_text((ns or ps)[:140])
                    earlier_person_moments.append((raw_pid, f'With {who} ({when_short}): "{short_m}"'))
        elif etype == "meal_received":
            desc = protect_player_text(str(p.get("description") or "had a meal").strip())
            recent_actions.append(f"Meal ({when_short}): {desc}.")
        elif etype == "person_request_updated":
            who = _cached_entity_name(p.get("person_id"))
            st_r = str(p.get("status") or "updated")
            out_txt = str(p.get("outcome_text") or "").strip()[:140]
            if out_txt:
                recent_actions.append(f"Request for {who} ({st_r}, {when_short}): {out_txt}")
            else:
                recent_actions.append(f"Request for {who} marked {st_r} ({when_short}).")
        elif etype == "dialogue_talked":
            ev_actor = str(ev.get("actor") or "")
            raw_topic = str(p.get("topic") or "").strip()
            if ev_actor and ev_actor != viewer_id:
                who_actor = _cached_entity_name(ev_actor)
                recent_actions.append(
                    format_talk_summary_sentence(
                        who_actor, raw_topic, when_short=when_short, npc_initiated=True
                    )
                )
            else:
                who = _cached_entity_name(p.get("person_id"))
                # Skip pasting raw player line when a full two-sided exchange was already recorded for this turn
                if (str(p.get("person_id") or ""), str(ev.get("time") or "")) not in exchange_keys:
                    recent_actions.append(
                        format_talk_summary_sentence(
                            who, raw_topic, when_short=when_short, npc_initiated=False
                        )
                    )
        elif etype == "job_taken":
            jtitle = _cached_job_title(p.get("job_id"))
            recent_actions.append(f"Took job {jtitle} ({when_short}).")
        elif etype == "job_worked":
            jtitle = _cached_job_title(p.get("job_id"))
            recent_actions.append(f"Finished {jtitle} for {int(p.get('pay', 0))} scrip ({when_short}).")

    # Active jobs
    active_jobs = conn.execute(
        "SELECT * FROM jobs WHERE status = 'active' AND holder_id = ? ORDER BY created_event_seq ASC",
        (viewer_id,),
    ).fetchall()
    doing: list[str] = []
    for j in active_jobs:
        if j["job_kind"] == "shift":
            total_m = int(j["duration_hours"]) * 60
            worked_m = shift_attended_minutes(conn, j, viewer_id, now)
            doing.append(
                f"Active shift: {j['title']} at {_cached_entity_name(j['location_id'])} "
                f"({worked_m}m worked, {max(0, total_m - worked_m)}m left)."
            )
        elif j["job_kind"] == "delivery":
            due_bit = f" by {format_human_time(j['due_at'])}" if j["due_at"] else ""
            doing.append(
                f"Active delivery: {j['title']} to {_cached_entity_name(j['recipient_id'])} "
                f"at {_cached_entity_name(j['destination_place_id'])}{due_bit}."
            )
        else:
            doing.append(f"Active job: {j['title']} ({int(j['pay'])} scrip).")
    if not doing and recent_actions:
        doing.extend(recent_actions[-3:])

    # Open promises & scheduled appointments
    open_promises = view_promises(conn, viewer_id, open_only=True, storyteller=False)["promises"]
    promise_lines: list[str] = []
    for pr in open_promises:
        to_name = _cached_entity_name(pr["to"])
        due_bit = f" (due {format_human_time(pr['due_at'])})" if pr.get("due_at") else ""
        appt = get_attribute(conn, viewer_id, f"appointment:{pr['id']}", None)
        if isinstance(appt, dict):
            place_label = appt.get("place_name") or _cached_entity_name(appt.get("place_id"))
            req_label = protect_player_text(str(appt.get("promised_words") or appt.get("request") or pr["text"] or ""))
            st_label = appt.get("status") or "scheduled"
            when_iso = appt.get("meet_at") or pr.get("due_at")
            when_bit = f" at {format_human_time(when_iso)}" if when_iso else ""
            promise_lines.append(
                f'Appointment with {to_name} at {place_label}{when_bit}: "{req_label}" ({st_label}).'
            )
        else:
            pr_text = str(pr.get("text") or "")
            if pr.get("by") and pr["by"] != viewer_id:
                by_name = _cached_entity_name(pr["by"])
                promise_lines.append(f"{by_name} promised you: {pr_text}{due_bit}.")
            else:
                promise_lines.append(f"You promised {to_name}: {pr_text}{due_bit}.")

    # Open debts and visible active/offered contracts
    ledger_view = view_ledger(conn, viewer_id, storyteller=False)
    obligation_lines: list[str] = []
    for d in ledger_view.get("debts", []):
        if d.get("status") != "open":
            continue
        if d["debtor_account_id"] == viewer_id:
            cred = _cached_entity_name(d["creditor_account_id"])
            obligation_lines.append(f"You owe {cred} {int(d['remaining'])} scrip ({d['reason']}).")
        elif d["creditor_account_id"] == viewer_id:
            debtor = _cached_entity_name(d["debtor_account_id"])
            obligation_lines.append(f"{debtor} owes you {int(d['remaining'])} scrip ({d['reason']}).")

    contracts_view = view_contracts(conn, viewer_id, storyteller=False)["contracts"]
    for c in contracts_view:
        if c.get("status") in ("offered", "active", "signed"):
            share = c.get("your_share")
            share_bit = f" (your share: {share} scrip)" if share else ""
            obligation_lines.append(
                f"Contract '{protect_player_text(str(c['title']))}' is {c['status']} for {int(c['amount'])} scrip{share_bit}."
            )

    # Recorded personal moments (Fault 5) & informal plans agreed in talk (Playcheck 3 #3)
    doing_blob = " ".join(doing).lower()
    moments: list[str] = []
    seen_moment_keys: set[str] = set()
    # 1. Include up to 2 distinct recorded personal details (e.g. lighthouse cook, paper cranes)
    for dkey, dline in reversed(detail_moments):
        if len(moments) >= 2:
            break
        if dkey not in seen_moment_keys:
            seen_moment_keys.add(dkey)
            moments.append(dline)
    # 2. Include up to 2 earlier distinct-person spoken moments not already shown in `doing`
    seen_moment_people: set[str] = set()
    for pid_m, mline in reversed(earlier_person_moments):
        if len(moments) >= 4:
            break
        if pid_m in seen_moment_people:
            continue
        if person_ref_token(pid_m).lower() in doing_blob:
            continue
        seen_moment_people.add(pid_m)
        moments.append(mline)
    moments.reverse()

    agreed_plans = extract_agreed_talk_plans(conn, viewer_id, limit=4)

    # People met & ship/berth links for met ship crew (so post-resume never loses e.g. Daria Osei <-> Veridian Loop)
    from methuselah.visibility import _ship_links_by_person_id

    met_ids = sorted(recap_ctx.met_ids)
    people_met = [_cached_entity_name(mid) for mid in met_ids]
    ship_links_map = _ship_links_by_person_id(conn)
    known_ship_links: list[str] = []
    seen_ship_link_pairs: set[tuple[str, str]] = set()
    for mid in met_ids:
        sl = ship_links_map.get(mid)
        if not sl or not sl.get("open_berths"):
            continue
        key = (mid, str(sl["ship_id"]))
        if key in seen_ship_link_pairs:
            continue
        seen_ship_link_pairs.add(key)
        prow = conn.execute("SELECT job_title, role FROM people WHERE id = ?", (mid,)).fetchone()
        role_lbl = str((prow["job_title"] or prow["role"] or "crew") if prow else "crew")
        dep = sl.get("departs_at")
        dep_bit = f", departs {format_human_time(str(dep))}" if dep else ""
        berth_bits = []
        for bid in sl["open_berths"]:
            b_row = conn.execute("SELECT title, pay FROM jobs WHERE id = ?", (bid,)).fetchone()
            if b_row:
                berth_bits.append(f"{b_row['title']} ({int(b_row['pay'])} scrip)")
        berth_str = f"; open berth: {', '.join(berth_bits)}" if berth_bits else ""
        known_ship_links.append(
            f"{_cached_entity_name(mid)} ({role_lbl}) is with {sl['ship_name']}{dep_bit}{berth_str}."
        )

    if changes:
        sentences.append("What changed: " + " ".join(changes[-6:]))
    if doing:
        sentences.append("What you were doing: " + " ".join(doing))
    if moments:
        sentences.append("Personal moments remembered: " + " ".join(moments))
    if agreed_plans:
        sentences.append("Agreed plans: " + " ".join(agreed_plans))
    if promise_lines:
        sentences.append("Promises: " + " ".join(promise_lines))
    if obligation_lines:
        sentences.append("Money & agreements: " + " ".join(obligation_lines))
    if known_ship_links:
        sentences.append("Ship & berth links: " + " ".join(known_ship_links))
    if people_met:
        sentences.append("People you have met: " + ", ".join(people_met) + ".")

    result = {
        "time": now,
        "place": {"id": place_id, "name": place_name},
        "money": money,
        "bunk_nights_left": nights_left,
        "changes": changes[-8:],
        "doing": doing,
        "moments": moments,
        "agreed_plans": agreed_plans,
        "promises": promise_lines,
        "obligations": obligation_lines,
        "ship_links": known_ship_links,
        "people_met": people_met,
        "sentences": sentences,
    }
    return project_output_for_viewer(conn, viewer_id, result, storyteller=False, _ctx=recap_ctx)
