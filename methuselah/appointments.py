"""Seventeenth additions Point 4: An appointment is an event.

A promised hour is kept in the exact words it was made in, appears in `recap`
and `status` ("what is due next"), can be reached directly in one command
(`appointment go [id]`), plays as a real scene when the hour arrives, and
carries real relationship consequences if missed.

Event-sourced via existing `promise_created`, `attribute_set`, `due_events`,
`relationship_updated`, and `notice_observed` — zero schema changes, 100%
rebuild-safe and invariant-checked.
"""

from __future__ import annotations

from datetime import timedelta
import json
import re
import sqlite3
from typing import TYPE_CHECKING, Any

from methuselah.clock import (
    add_duration,
    format_human_time,
    format_sim_time,
    parse_duration_seconds,
    parse_sim_time,
    seconds_between,
)
from methuselah.events import EventLog
from methuselah.gateways import (
    assert_on_station_for_action,
    change_trust,
    require_acting_person,
    spend_player_hours,
)
from methuselah.knowledge import get_attribute
from methuselah.operations import RefusalError
from methuselah.queue import PRIORITY_SCHEDULE, schedule_due_event
from methuselah.refs import person_ref_token
from methuselah.world import effective_person_location, get_meta, is_place_open

if TYPE_CHECKING:
    from methuselah.engine import Engine

APPOINTMENT_WINDOW_MINUTES = 45
APPOINTMENT_KEPT_TRUST_DELTA = 8
APPOINTMENT_MISSED_TRUST_DELTA = -10

_TIME_HHMM_RE = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)\b")
_TIME_AMPM_RE = re.compile(r"\b(1[0-2]|[1-9])(?::([0-5]\d))?\s*(am|pm|a\.m\.|p\.m\.)\b", re.IGNORECASE)
_IN_DUR_RE = re.compile(r"\bin\s+(\d+\s*(?:minutes?|mins?|m|hours?|hrs?|h|days?|d))\b", re.IGNORECASE)
_TOMORROW_RE = re.compile(r"\btomorrow\b", re.IGNORECASE)
_WEEKDAYS = {"mon": 0, "monday": 0, "tue": 1, "tuesday": 1, "wed": 2, "wednesday": 2, "thu": 3, "thursday": 3, "fri": 4, "friday": 4, "sat": 5, "saturday": 5, "sun": 6, "sunday": 6}
_WEEKDAY_RE = re.compile(r"\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday|mon|tue|wed|thu|fri|sat|sun)\b", re.IGNORECASE)


def parse_promised_time(
    text: str,
    *,
    now_iso: str,
    explicit_due: str | None = None,
) -> str | None:
    """Extract an ISO sim timestamp from explicit `--due` or natural words like 'tomorrow at 05:45'."""
    if explicit_due:
        return explicit_due
    t = (text or "").strip()
    if not t:
        return None
    now_dt = parse_sim_time(now_iso)

    # 1. Relative duration: "in 2 hours", "in 45m"
    m_in = _IN_DUR_RE.search(t)
    if m_in:
        raw_dur = m_in.group(1).lower().replace("minutes", "m").replace("minute", "m").replace("mins", "m").replace("min", "m")
        raw_dur = raw_dur.replace("hours", "h").replace("hour", "h").replace("hrs", "h").replace("hr", "h")
        raw_dur = raw_dur.replace("days", "d").replace("day", "d").replace(" ", "")
        try:
            secs = parse_duration_seconds(raw_dur)
            if secs > 0:
                return add_duration(now_iso, seconds=secs)
        except ValueError:
            pass

    # 2. Explicit clock hour: "05:45", "5:45 am", "7 pm"
    hour: int | None = None
    minute: int = 0
    m_hh = _TIME_HHMM_RE.search(t)
    if m_hh:
        hour = int(m_hh.group(1))
        minute = int(m_hh.group(2))
    else:
        m_ap = _TIME_AMPM_RE.search(t)
        if m_ap:
            h = int(m_ap.group(1))
            minute = int(m_ap.group(2) or "0")
            mer = m_ap.group(3).lower().replace(".", "")
            if mer == "pm" and h != 12:
                h += 12
            elif mer == "am" and h == 12:
                h = 0
            hour = h

    if hour is None:
        return None

    target_date = now_dt.date()
    m_wd = _WEEKDAY_RE.search(t)
    if _TOMORROW_RE.search(t):
        target_date = target_date + timedelta(days=1)
    elif m_wd:
        want_wd = _WEEKDAYS[m_wd.group(1).lower()]
        delta_days = (want_wd - now_dt.weekday()) % 7
        if delta_days == 0 and (hour, minute) <= (now_dt.hour, now_dt.minute):
            delta_days = 7
        target_date = target_date + timedelta(days=delta_days)
    elif (hour, minute) <= (now_dt.hour, now_dt.minute):
        target_date = target_date + timedelta(days=1)

    target_dt = now_dt.replace(year=target_date.year, month=target_date.month, day=target_date.day, hour=hour, minute=minute, second=0)
    if target_dt <= now_dt:
        target_dt = target_dt + timedelta(days=1)
    return format_sim_time(target_dt)


def parse_promised_place(
    conn: sqlite3.Connection,
    text: str,
    *,
    default_place_id: str,
) -> tuple[str, str]:
    """Resolve the place named in a promise, defaulting to the current room ('this counter', 'here')."""
    tl = (text or "").lower()
    rows = conn.execute("SELECT id, name FROM places ORDER BY length(name) DESC, id ASC").fetchall()
    for r in rows:
        pid = str(r["id"])
        pname = str(r["name"])
        if pname.lower() in tl or pid.lower() in tl:
            return pid, pname
    cur = conn.execute("SELECT id, name FROM places WHERE id = ?", (default_place_id,)).fetchone()
    if cur is not None:
        return str(cur["id"]), str(cur["name"])
    return default_place_id, default_place_id


# Promises to hold to something, not to be somewhere. A date on one of these is a deadline, not a meeting.
_CONDUCT_PROMISE_RE = re.compile(
    r"^\s*(?:i(?:'ll|\s+will)?\s+)?(?:to\s+)?(?:keep|never|not\s+to|won't|say\s+nothing|stay\s+quiet|tell\s+no(?:\s+one|body)|pay|repay|settle)\b",
    re.IGNORECASE,
)


def attach_appointment_to_promise(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    prom_id: str,
    player_row: sqlite3.Row,
    promisee_row: sqlite3.Row,
    promised_words: str,
    due_at: str | None,
    sim_time: str,
) -> dict[str, Any] | None:
    """If a promise specifies a promised hour, schedule it as a real appointment event in its exact words."""
    if _CONDUCT_PROMISE_RE.search(promised_words or ""):
        return None
    meet_at = parse_promised_time(promised_words, now_iso=sim_time, explicit_due=due_at)
    if not meet_at or meet_at <= sim_time:
        return None

    place_id, place_name = parse_promised_place(
        conn, promised_words, default_place_id=str(player_row["location_id"])
    )
    meet_end = add_duration(meet_at, minutes=APPOINTMENT_WINDOW_MINUTES)
    npc_tok = person_ref_token(str(promisee_row["id"]))
    player_tok = person_ref_token(str(player_row["id"]))

    meta = {
        "appointment_id": prom_id,
        "with_person_id": str(promisee_row["id"]),
        "with_name": npc_tok,
        "place_id": place_id,
        "place_name": place_name,
        "meet_at": meet_at,
        "until": meet_end,
        "request": promised_words,
        "promised_words": promised_words,
        "status": "scheduled",
    }
    event_log.append(
        sim_time=sim_time,
        event_type="attribute_set",
        actor_id="system",
        location_id=place_id,
        visibility="system",
        payload={
            "subject_id": str(player_row["id"]),
            "key": f"appointment:{prom_id}",
            "value": meta,
        },
    )
    visit_payload = {
        "appointment_id": prom_id,
        "person_id": str(promisee_row["id"]),
        "person_name": npc_tok,
        "player_id": str(player_row["id"]),
        "player_name": player_tok,
        "place_id": place_id,
        "place_name": place_name,
        "until": meet_end,
        "request": promised_words,
        "promised_words": promised_words,
    }
    schedule_due_event(
        event_log,
        sim_time=sim_time,
        due_id=f"appt:{prom_id}:start",
        due_time=meet_at,
        priority=PRIORITY_SCHEDULE,
        kind="appointment_visit_start",
        payload=visit_payload,
    )
    schedule_due_event(
        event_log,
        sim_time=sim_time,
        due_id=f"appt:{prom_id}:end",
        due_time=meet_end,
        priority=PRIORITY_SCHEDULE + 1,
        kind="appointment_visit_end",
        payload=visit_payload,
    )
    return meta


def list_open_appointments(conn: sqlite3.Connection, player_id: str) -> list[dict[str, Any]]:
    """Return all open scheduled/arrived appointments for `player_id`, sorted chronologically."""
    open_proms = {
        str(r["id"]): r
        for r in conn.execute(
            "SELECT * FROM promises WHERE status = 'open' AND (promiser_id = ? OR promisee_id = ?) ORDER BY created_event_seq ASC",
            (player_id, player_id),
        ).fetchall()
    }
    if not open_proms:
        return []

    appts: list[dict[str, Any]] = []
    for prom_id, pr in open_proms.items():
        meta = get_attribute(conn, player_id, f"appointment:{prom_id}", None)
        if not isinstance(meta, dict):
            continue
        with_id = str(meta.get("with_person_id") or pr["promisee_id"])
        p_row = conn.execute("SELECT name, opaque_ref, status FROM people WHERE id = ?", (with_id,)).fetchone()
        if p_row is not None and p_row["status"] != "alive":
            continue
        words = str(meta.get("promised_words") or meta.get("request") or pr["summary"] or "")
        appts.append({
            "id": prom_id,
            "with_person_id": with_id,
            "with_name": person_ref_token(with_id),
            "place_id": str(meta.get("place_id") or ""),
            "place_name": str(meta.get("place_name") or ""),
            "meet_at": str(meta.get("meet_at") or pr["due_at"] or ""),
            "until": str(meta.get("until") or ""),
            "promised_words": words,
            "status": str(meta.get("status") or "scheduled"),
        })
    appts.sort(key=lambda a: (a["meet_at"], a["id"]))
    return appts


def due_next_appointment_items(conn: sqlite3.Connection, player_id: str) -> list[dict[str, Any]]:
    """Return due_next entries for `status` quoting the exact promised hour and words."""
    items: list[dict[str, Any]] = []
    for a in list_open_appointments(conn, player_id):
        if a["meet_at"]:
            items.append({
                "at": a["meet_at"],
                "appointment_id": a["id"],
                "label": f"Appointment with {a['with_name']} at {a['place_name']}: \"{a['promised_words']}\"",
            })
    return items


def active_appointment_for_scene(
    conn: sqlite3.Connection,
    *,
    player_id: str,
    place_id: str,
    sim_time: str,
) -> dict[str, Any] | None:
    """Return active appointment scene framing if the player is currently at an attended/arrived appointment."""
    active = get_attribute(conn, player_id, "active_appointment_scene", None)
    if isinstance(active, dict):
        if (
            active.get("place_id") == place_id
            and str(active.get("until") or "") > sim_time
        ):
            return dict(active)
    # Also check any open arrived appointment at this place right now
    for a in list_open_appointments(conn, player_id):
        if a["place_id"] == place_id and a["status"] == "arrived" and a["meet_at"] <= sim_time < a["until"]:
            return {
                "appointment_id": a["id"],
                "with": a["with_name"],
                "with_person_id": a["with_person_id"],
                "place_id": a["place_id"],
                "place_name": a["place_name"],
                "meet_at": a["meet_at"],
                "until": a["until"],
                "promised_words": a["promised_words"],
                "status": "in_progress",
                "scene_cue": (
                    f"{a['with_name']} is here at {a['place_name']} waiting for the hour you promised "
                    f"({format_human_time(a['meet_at'])}): \"{a['promised_words']}\"."
                ),
            }
    return None


def on_appointment_missed(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    prom_id: str,
    player_id: str,
    npc_id: str,
    place_id: str,
    place_name: str,
    meet_at: str,
    promised_words: str,
    sim_time: str,
    notices_out: list[dict[str, Any]] | None = None,
) -> None:
    """Record real consequences when the player misses a promised appointment."""
    npc_tok = person_ref_token(npc_id)
    change_trust(
        conn,
        event_log,
        sim_time=sim_time,
        npc_id=npc_id,
        target_id=player_id,
        delta=APPOINTMENT_MISSED_TRUST_DELTA,
        note=f"Missed promised appointment at {place_name} ({format_human_time(meet_at)}): {promised_words}",
        location_id=place_id,
        actor_id=npc_id,
        visibility="private",
        source="appointment_missed",
    )
    event_log.append(
        sim_time=sim_time,
        event_type="attribute_set",
        actor_id="system",
        location_id=place_id,
        visibility="system",
        payload={
            "subject_id": npc_id,
            "key": f"missed_appointment:{player_id}",
            "value": {
                "appointment_id": prom_id,
                "place_id": place_id,
                "place_name": place_name,
                "meet_at": meet_at,
                "promised_words": promised_words,
                "missed_at": sim_time,
                "addressed": False,
            },
        },
    )
    msg = (
        f"You missed your promised hour with {npc_tok} at {place_name} ({format_human_time(meet_at)}): "
        f"\"{promised_words}\". {npc_tok} noticed the empty spot and will remember it."
    )
    event_log.append(
        sim_time=sim_time,
        event_type="notice_observed",
        actor_id=player_id,
        location_id=place_id,
        visibility="public",
        payload={"text": msg, "appointment_id": prom_id, "missed": True},
    )
    if notices_out is not None:
        notices_out.append({"time": sim_time, "place": place_id, "text": msg})


def missed_appointment_talk_reaction(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    player_id: str,
    npc_id: str,
    sim_time: str,
) -> dict[str, Any] | None:
    """When the player next talks to someone whose appointment they missed, surface it once."""
    info = get_attribute(conn, npc_id, f"missed_appointment:{player_id}", None)
    if not isinstance(info, dict) or info.get("addressed"):
        return None
    updated = dict(info)
    updated["addressed"] = True
    event_log.append(
        sim_time=sim_time,
        event_type="attribute_set",
        actor_id="system",
        visibility="system",
        payload={"subject_id": npc_id, "key": f"missed_appointment:{player_id}", "value": updated},
    )
    words = str(info.get("promised_words") or "the hour we set")
    when_str = format_human_time(str(info.get("meet_at") or sim_time))
    return {
        "says": f"I kept the spot open for you at {when_str}—\"{words}\". You didn't show. Don't promise an hour you aren't going to keep.",
        "reveals": None,
        "kind": "missed_appointment",
    }


def go_to_appointment(
    engine: Engine,
    *,
    appointment_id: str | None = None,
) -> dict[str, Any]:
    """Go straight to an upcoming promised appointment, arrive on time, and open the appointment scene."""
    from methuselah.improvise import close_appointment_promise
    from methuselah.navigation import find_route_plan

    with engine._write_tx():
        engine._ensure_loaded()
        engine._sync_real_clock_if_needed()
        player = engine._player_row()
        pid = str(player["id"])
        assert_on_station_for_action(engine.conn, pid, action_label="attend an appointment")

        appts = list_open_appointments(engine.conn, pid)
        if not appts:
            raise RefusalError("You have no upcoming scheduled appointments")

        chosen: dict[str, Any] | None = None
        if appointment_id:
            aid_low = appointment_id.strip().lower()
            for a in appts:
                if a["id"].lower() == aid_low or aid_low in a["promised_words"].lower():
                    chosen = a
                    break
            if chosen is None:
                raise RefusalError(f"No open appointment matches {appointment_id!r}")
        else:
            chosen = appts[0]

        prom_id = chosen["id"]
        npc_id = chosen["with_person_id"]
        place_id = chosen["place_id"]
        place_name = chosen["place_name"]
        meet_at = chosen["meet_at"]
        until = chosen["until"] or add_duration(meet_at, minutes=APPOINTMENT_WINDOW_MINUTES)
        promised_words = chosen["promised_words"]

        now = engine._current_time()
        require_acting_person(
            engine.conn,
            npc_id,
            sim_time=now,
            action_label="keep the appointment",
        )
        if now >= until:
            raise RefusalError("That appointment window has already passed")

        # Calculate walking time to the appointment place (if not already there)
        walk_minutes = 0
        if str(player["location_id"]) != place_id:
            plan = find_route_plan(engine.conn, str(player["location_id"]), place_id, at_time=now, check_open=False)
            walk_minutes = int(plan["total_minutes"])

        # Step 1: If we have waiting time before needing to start walking, advance through the single time gateway!
        depart_time = add_duration(meet_at, minutes=-walk_minutes) if walk_minutes > 0 else meet_at
        if depart_time > now:
            adv_wait = spend_player_hours(
                engine,
                activity="appointment",
                target_time=depart_time,
                through=True,
                stop_on_notices=False,
                reason=f"appointment:wait:{prom_id}",
                actor_id=pid,
                expected_place=str(player["location_id"]),
            )
            if adv_wait.get("stopped_for_decision"):
                return {
                    "appointment_id": prom_id,
                    "arrived": False,
                    "stopped_for_decision": True,
                    "stop_reason": adv_wait.get("stop_reason") or "A pending decision requires your attention first.",
                    "time": engine._current_time(),
                }
        else:
            # Even when departing immediately or already at the venue, enforce single-body availability!
            spend_player_hours(
                engine,
                activity="appointment",
                minutes=0,
                reason=f"appointment:check:{prom_id}",
                actor_id=pid,
                expected_place=str(player["location_id"]),
            )

        # Step 2: Walk to the appointment place if not already there
        player = engine._player_row()
        if player["status"] != "alive":
            raise RefusalError("Cannot continue to appointment while deceased")
        if str(player["location_id"]) != place_id:
            engine._execute_move_in_tx(place_id, reason_prefix=f"appointment:move:{prom_id}")

        # Step 3: Advance any remaining minutes to exact `meet_at`
        now_cur = engine._current_time()
        if now_cur < meet_at:
            adv_arr = spend_player_hours(
                engine,
                activity="appointment",
                target_time=meet_at,
                through=True,
                stop_on_notices=False,
                reason=f"appointment:arrive:{prom_id}",
                actor_id=pid,
                expected_place=place_id,
            )
            if adv_arr.get("stopped_for_decision"):
                return {
                    "appointment_id": prom_id,
                    "arrived": False,
                    "stopped_for_decision": True,
                    "stop_reason": adv_arr.get("stop_reason") or "A pending decision requires your attention first.",
                    "time": engine._current_time(),
                }

        now_arr = engine._current_time()
        require_acting_person(
            engine.conn,
            npc_id,
            sim_time=now_arr,
            action_label="keep the appointment",
        )

        # Mark the promise KEPT, reward bond/trust, and cancel leftover pending appointment timers FIRST,
        # then set the resident's live override for the active appointment scene window so they stay present!
        scene_until = add_duration(now_arr, minutes=APPOINTMENT_WINDOW_MINUTES)
        npc_tok = person_ref_token(npc_id)
        player_tok = person_ref_token(pid)
        close_appointment_promise(
            engine.conn,
            engine.log,
            sim_time=now_arr,
            prom_id=prom_id,
            player_id=pid,
            status="kept",
            note=f"Kept promised hour at {place_name}: {promised_words}",
            actor_id=pid,
            cancel_reason="appointment_attended",
            meta_updates={"attended_at": now_arr, "kept": True},
        )
        engine.log.append(
            sim_time=now_arr,
            event_type="person_override_set",
            actor_id=npc_id,
            location_id=place_id,
            visibility="public",
            payload={
                "person_id": npc_id,
                "location_id": place_id,
                "activity": f"Keeping the promised hour with {player_tok} ({promised_words})",
                "until": scene_until,
            },
        )
        change_trust(
            engine.conn,
            engine.log,
            sim_time=now_arr,
            npc_id=npc_id,
            target_id=pid,
            delta=APPOINTMENT_KEPT_TRUST_DELTA,
            note=f"Showed up on time for the promised hour: {promised_words}",
            location_id=place_id,
            actor_id=npc_id,
            visibility="private",
            source="appointment_kept",
            max_daily_for_source=APPOINTMENT_KEPT_TRUST_DELTA,
        )
        scene_info = {
            "appointment_id": prom_id,
            "with": npc_tok,
            "with_person_id": npc_id,
            "place_id": place_id,
            "place_name": place_name,
            "meet_at": meet_at,
            "arrived_at": now_arr,
            "until": scene_until,
            "promised_words": promised_words,
            "status": "kept",
            "scene_cue": (
                f"It is {format_human_time(now_arr)} at {place_name}. {npc_tok} is already there, "
                f"keeping the exact hour and terms you promised: \"{promised_words}\"."
            ),
        }
        engine.log.append(
            sim_time=now_arr,
            event_type="attribute_set",
            actor_id="system",
            location_id=place_id,
            visibility="system",
            payload={
                "subject_id": pid,
                "key": "active_appointment_scene",
                "value": scene_info,
            },
        )
        engine.log.append(
            sim_time=now_arr,
            event_type="notice_observed",
            actor_id=pid,
            location_id=place_id,
            visibility="public",
            payload={
                "text": scene_info["scene_cue"],
                "appointment_id": prom_id,
                "kept": True,
            },
        )
        engine._update_real_clock_anchor()
        from methuselah.visibility import project_output_for_viewer
        return project_output_for_viewer(
            engine.conn,
            pid,
            {
                "appointment_id": prom_id,
                "arrived": True,
                "kept": True,
                "with": npc_tok,
                "place": place_name,
                "time": now_arr,
                "promised_words": promised_words,
                "scene": scene_info,
                "summary": scene_info["scene_cue"],
            },
            storyteller=False,
        )
