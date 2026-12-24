"""Player-safe session recap for returning players (`recap` and `load`, Ninth additions)."""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from methuselah.clock import DEFAULT_START_TIME, format_human_time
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
        elif etype == "person_exchange_recorded":
            who = _cached_entity_name(p.get("person_id"))
            ps = protect_player_text(str(p.get("player_said") or "").strip()[:140])
            ns = protect_player_text(str(p.get("npc_said") or "").strip()[:180])
            if ps and ns:
                recent_actions.append(f"With {who} ({when_short}): you said \"{ps}\"; they answered \"{ns}\"")
            elif ns:
                recent_actions.append(f"{who} told you ({when_short}): \"{ns}\"")
            elif ps:
                recent_actions.append(f"Spoke with {who} ({when_short}): \"{ps}\"")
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

    # People met
    met_ids = sorted(recap_ctx.met_ids)
    people_met = [_cached_entity_name(mid) for mid in met_ids]

    if changes:
        sentences.append("What changed: " + " ".join(changes[-6:]))
    if doing:
        sentences.append("What you were doing: " + " ".join(doing))
    if promise_lines:
        sentences.append("Promises: " + " ".join(promise_lines))
    if obligation_lines:
        sentences.append("Money & agreements: " + " ".join(obligation_lines))
    if people_met:
        sentences.append("People you have met: " + ", ".join(people_met) + ".")

    result = {
        "time": now,
        "place": {"id": place_id, "name": place_name},
        "money": money,
        "bunk_nights_left": nights_left,
        "changes": changes[-8:],
        "doing": doing,
        "promises": promise_lines,
        "obligations": obligation_lines,
        "people_met": people_met,
        "sentences": sentences,
    }
    return project_output_for_viewer(conn, viewer_id, result, storyteller=False, _ctx=recap_ctx)
