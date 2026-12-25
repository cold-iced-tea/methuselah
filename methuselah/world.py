"""World state projectors: places, travel graph, people, schedules, ships, jobs, contracts, promises, proposals."""

from __future__ import annotations

from datetime import timedelta
import heapq
import json
import sqlite3
from typing import Any

from methuselah.clock import (
    format_sim_time,
    is_minute_in_range,
    parse_days_spec,
    parse_sim_time,
    parse_time_of_day_minutes,
    weekday_and_minutes,
)
from methuselah.events import EventLog, canonical_json


def register_world_handlers(event_log: EventLog) -> None:
    """Register all world-entity event projectors."""
    event_log.register("campaign_created", _apply_campaign_created)
    event_log.register("campaign_unsealed", _apply_campaign_unsealed)
    event_log.register("time_advanced", _apply_time_advanced)
    event_log.register("hint_shown", _apply_hint_shown)
    event_log.register("lead_pointed", _apply_lead_pointed)
    event_log.register("place_added", _apply_place_added)
    event_log.register("route_added", _apply_route_added)
    event_log.register("person_added", _apply_person_added)
    event_log.register("person_topics_added", _apply_person_topics_added)
    event_log.register("person_met", _apply_person_met)
    event_log.register("person_moved", _apply_person_moved)
    event_log.register("person_override_set", _apply_person_override_set)
    event_log.register("person_override_cleared", _apply_person_override_cleared)
    event_log.register("person_job_changed", _apply_person_job_changed)
    event_log.register("person_status_changed", _apply_person_status_changed)
    event_log.register("person_died", _apply_person_died)
    event_log.register("person_boarded", _apply_person_boarded)
    event_log.register("person_disembarked", _apply_person_disembarked)
    event_log.register("heir_named", _apply_heir_named)
    event_log.register("player_switched", _apply_player_switched)
    event_log.register("relationship_updated", _apply_relationship_updated)
    event_log.register("ship_added", _apply_ship_added)
    event_log.register("ship_crew_added", _apply_ship_crew_added)
    event_log.register("ship_crew_removed", _apply_ship_crew_removed)
    event_log.register("ship_status_changed", _apply_ship_status_changed)
    event_log.register("ship_departed", _apply_ship_departed)
    event_log.register("ship_arrived", _apply_ship_arrived)
    event_log.register("ship_lost", _apply_ship_lost)
    event_log.register("job_created", _apply_job_created)
    event_log.register("job_taken", _apply_job_taken)
    event_log.register("job_progress", _apply_job_progress)
    event_log.register("job_ended", _apply_job_ended)
    event_log.register("job_worked", _apply_job_worked)
    event_log.register("meal_received", _apply_noop)
    event_log.register("notice_observed", _apply_noop)
    event_log.register("bunk_night_charged", _apply_bunk_night_charged)
    event_log.register("bunk_nights_added", _apply_bunk_nights_added)
    event_log.register("bunk_lodging_synced", _apply_bunk_lodging_synced)
    event_log.register("promise_created", _apply_promise_created)
    event_log.register("promise_resolved", _apply_promise_resolved)
    event_log.register("contract_offered", _apply_contract_offered)
    event_log.register("contract_upserted", _apply_contract_upserted)
    from methuselah.records import register_record_handlers
    register_record_handlers(event_log)
    event_log.register("contract_signed", _apply_contract_signed)
    event_log.register("contract_activated", _apply_contract_activated)
    event_log.register("contract_ended", _apply_contract_ended)
    event_log.register("hold_deposit_recorded", _apply_hold_deposit_recorded)
    event_log.register("hold_deposits_cleared", _apply_hold_deposits_cleared)
    event_log.register("proposal_created", _apply_proposal_created)
    event_log.register("proposal_confirmed", _apply_proposal_confirmed)
    event_log.register("proposal_declined", _apply_proposal_declined)
    event_log.register("proposal_cancelled", _apply_proposal_cancelled)
    event_log.register("trace_added", _apply_trace_added)
    event_log.register("transcript_recorded", _apply_noop)
    event_log.register("dialogue_talked", _apply_dialogue_talked)
    event_log.register("dialogue_told", _apply_noop)
    event_log.register("person_detail_recorded", _apply_person_detail_recorded)
    event_log.register("person_request_raised", _apply_person_request_raised)
    event_log.register("person_request_noticed", _apply_person_request_noticed)
    event_log.register("person_request_updated", _apply_person_request_updated)
    event_log.register("life_state_seeded", _apply_life_state_seeded)
    event_log.register("life_state_updated", _apply_life_state_updated)
    event_log.register("life_turn_started", _apply_life_turn_started)
    event_log.register("life_turn_resolved", _apply_life_turn_resolved)
    event_log.register("life_turn_shared", _apply_life_turn_shared)
    event_log.register("heir_knowledge_inherited", _apply_heir_knowledge_inherited)
    event_log.register("player_question_answered", _apply_player_question_answered)
    event_log.register("person_exchange_recorded", _apply_person_exchange_recorded)
    event_log.register("place_notice_set", _apply_place_notice_set)
    event_log.register("player_item_granted", _apply_player_item_granted)
    event_log.register("thread_flag_set", _apply_thread_flag_set)
    event_log.register("thread_remark_queued", _apply_thread_remark_queued)
    event_log.register("thread_remark_spoken", _apply_thread_remark_spoken)
    event_log.register("person_woken", _apply_noop)
    event_log.register("improvised_attempt_applied", _apply_noop)
    event_log.register("action_executed", _apply_action_executed)
    event_log.register("chance_rolled", _apply_noop)
    event_log.register("deed_done", _apply_noop)
    from methuselah.obligations import register_obligation_handlers
    register_obligation_handlers(event_log)
    from methuselah.salvage import register_salvage_handlers
    register_salvage_handlers(event_log)


def _apply_noop(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    return None


def _apply_dialogue_talked(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    from methuselah.conversation import apply_dialogue_talked

    apply_dialogue_talked(conn, event)


def _apply_action_executed(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    """Record observations disclosed by non-situation actions (e.g. hull inspection) as learned facts."""
    p = event["payload"]
    if not p.get("succeeded") or p.get("situation_id") is not None:
        return
    act_id = str(p.get("action_id") or "")
    if not act_id.startswith("inspect-hull-"):
        return
    actor_id = str(event.get("actor_id") or "")
    if not actor_id:
        return
    ship_id = act_id[len("inspect-hull-") :]
    ship = conn.execute("SELECT id, name FROM ships WHERE id = ?", (ship_id,)).fetchone()
    if ship is None:
        return
    attr = conn.execute(
        "SELECT value_json FROM attributes WHERE subject_id = ? AND key = 'seal_repaired'",
        (ship_id,),
    ).fetchone()
    repaired = bool(json.loads(attr["value_json"])) if attr is not None else False
    fact_id = f"obs:inspect-hull-{ship_id}-repaired" if repaired else f"obs:inspect-hull-{ship_id}"
    if repaired:
        summary = (
            f"The plating and newly fitted door gasket on {ship['name']} sit tight and evenly dogged."
        )
    else:
        summary = (
            f"In dock the cargo door of {ship['name']} sits closed behind its clamps; "
            f"the tag stamped beside the coaming is dated before her last run."
        )
    existing_fact = conn.execute("SELECT opaque_ref FROM facts WHERE id = ?", (fact_id,)).fetchone()
    if existing_fact is None:
        cur_num = int(get_meta(conn, "next_note_ref_num", "1") or "1")
        opaque_ref = f"note-{cur_num}"
        _set_meta(conn, "next_note_ref_num", str(cur_num + 1))
        conn.execute(
            """
            INSERT INTO facts (
                id, opaque_ref, category, visibility, subject_id, situation_id, about_json,
                summary, is_true, details_json, created_event_seq, updated_event_seq
            ) VALUES (?, ?, 'observation', 'hidden', ?, NULL, ?, ?, 1, '{}', ?, ?)
            """,
            (
                fact_id,
                opaque_ref,
                ship_id,
                canonical_json([ship_id]),
                summary,
                event["seq"],
                event["seq"],
            ),
        )
    already = conn.execute(
        "SELECT 1 FROM knowledge_claims WHERE person_id = ? AND fact_id = ? LIMIT 1",
        (actor_id, fact_id),
    ).fetchone()
    if already is None:
        loc = str(event.get("location_id") or "")
        src_detail = f"witnessed:{loc}" if loc else "witnessed"
        conn.execute(
            """
            INSERT INTO knowledge_claims (
                person_id, fact_id, belief, belief_bool, confidence, is_accurate,
                source_type, source_detail, source_person_id, keep_source_private,
                willing_when_json, source_event_seq, learned_at
            ) VALUES (?, ?, ?, 1, 'certain', 1, 'witnessed', ?, NULL, 0, NULL, ?, ?)
            """,
            (
                actor_id,
                fact_id,
                summary,
                src_detail,
                event["seq"],
                event["sim_time"],
            ),
        )


def _set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO state_meta (key, value) VALUES (?, ?)",
        (key, value),
    )


def get_meta(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    row = conn.execute("SELECT value FROM state_meta WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def _apply_campaign_created(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    _set_meta(conn, "seed", str(p["seed"]))
    _set_meta(conn, "engine_version", str(p["engine_version"]))
    _set_meta(conn, "clock_mode", str(p["clock_mode"]))
    _set_meta(conn, "start_time", str(p["start_time"]))
    _set_meta(conn, "current_time", str(p["start_time"]))
    _set_meta(conn, "player_id", str(p["player_id"]))
    _set_meta(conn, "start_place", str(p["start_place"]))
    _set_meta(conn, "currency", str(p.get("currency", "scrip")))
    _set_meta(conn, "sealed", "1" if p.get("sealed") else "0")
    bundle = dict(p["content_bundle"])
    skills_b = bundle.pop("skills", [])
    courses_b = bundle.pop("courses", [])
    shift_events_b = bundle.pop("shift_events", [])
    salvage_b = bundle.pop("salvage", {})
    _set_meta(conn, "content_bundle_json", canonical_json(bundle))
    _set_meta(conn, "skills_bundle_json", canonical_json(skills_b))
    _set_meta(conn, "courses_bundle_json", canonical_json(courses_b))
    _set_meta(conn, "shift_events_bundle_json", canonical_json(shift_events_b))
    _set_meta(conn, "salvage_bundle_json", canonical_json(salvage_b))
    for cm in (p["content_bundle"].get("common") or []):
        conn.execute(
            """
            INSERT OR REPLACE INTO common_knowledge (id, category, ask_json, account, opinions_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                str(cm["id"]),
                str(cm.get("category") or ""),
                canonical_json(cm.get("ask") or []),
                str(cm.get("account") or ""),
                canonical_json(cm.get("opinions") or []),
            ),
        )
    _set_meta(conn, "seen_hints_json", "[]")
    _set_meta(conn, "pointed_leads_json", "[]")
    _set_meta(conn, "next_proposal_num", "1")
    _set_meta(conn, "next_contract_num", "1")
    _set_meta(conn, "next_promise_num", "1")
    _set_meta(conn, "next_debt_num", "1")
    _set_meta(conn, "next_trace_num", "1")
    _set_meta(conn, "next_job_num", "1")
    _set_meta(conn, "next_arrival_num", "1")
    _set_meta(conn, "next_person_ref_num", "1")
    _set_meta(conn, "next_note_ref_num", "1")


def _apply_campaign_unsealed(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    _set_meta(conn, "sealed", "0")


def _apply_time_advanced(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    _set_meta(conn, "current_time", str(p["to_time"]))


def _apply_hint_shown(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    hints = json.loads(get_meta(conn, "seen_hints_json", "[]") or "[]")
    if p["hint"] not in hints:
        hints.append(p["hint"])
    _set_meta(conn, "seen_hints_json", canonical_json(hints))


def _apply_lead_pointed(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    observer_id = p.get("observer_id") or event.get("actor_id") or get_meta(conn, "player_id", "kash") or "kash"
    conn.execute(
        "INSERT OR IGNORE INTO pointed_leads (observer_id, lead_key) VALUES (?, ?)",
        (observer_id, p["lead_key"]),
    )


def _apply_place_added(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    open_hours = p.get("open_hours")
    conn.execute(
        """
        INSERT OR REPLACE INTO places (id, name, district, gravity_g, description, open_hours_json, tags_json)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            p["id"],
            p["name"],
            p.get("district", ""),
            float(p.get("gravity_g", 0.03)),
            p.get("description", ""),
            canonical_json(open_hours) if open_hours is not None else None,
            canonical_json(p.get("tags", [])),
        ),
    )


def _apply_route_added(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        """
        INSERT OR REPLACE INTO routes (from_place_id, to_place_id, travel_minutes)
        VALUES (?, ?, ?)
        """,
        (p["from_place_id"], p["to_place_id"], int(p["travel_minutes"])),
    )


def _apply_person_added(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    opaque_ref = str(p.get("opaque_ref") or "").strip()
    cur_ref_num = int(get_meta(conn, "next_person_ref_num", "1") or "1")
    if not opaque_ref:
        opaque_ref = f"person-{cur_ref_num}"
        _set_meta(conn, "next_person_ref_num", str(cur_ref_num + 1))
    elif opaque_ref.startswith("person-"):
        tail = opaque_ref[7:]
        if tail.isdigit() and int(tail) >= cur_ref_num:
            _set_meta(conn, "next_person_ref_num", str(int(tail) + 1))

    conn.execute(
        """
        INSERT OR REPLACE INTO people (
            id, opaque_ref, name, age, remembered_age, role, job_title, job_place_id, job_pay,
            district, home_place_id, location_id, activity, status, died_at, ship_id,
            is_player, bunk_place_id, bunk_unit, bunk_paid_until, bunk_nights_left, bunk_nightly_rate, bunk_overdue_nights, heir_id,
            public_bio, appearance, greeting, refusal_reply, repeat_reply, wake_reply,
            private_notes, traits_json, wants_json, skills_json, tags_json, topics_json,
            life_json, requests_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            p["id"],
            opaque_ref,
            p["name"],
            int(p.get("age", 25)),
            p.get("remembered_age"),
            p.get("role", ""),
            p.get("job_title"),
            p.get("job_place_id"),
            int(p.get("job_pay", 0) or 0),
            p.get("district", ""),
            p["home_place_id"],
            p["location_id"],
            p.get("activity", "idle"),
            p.get("status", "alive"),
            p.get("ship_id"),
            1 if p.get("is_player", False) else 0,
            p.get("bunk_place_id"),
            str(p.get("bunk_unit") or ("Pod 3-14" if p.get("bunk_place_id") else "")),
            p.get("bunk_paid_until"),
            int(p.get("bunk_nights_left", 0) or 0),
            int(p.get("bunk_nightly_rate", 18) or 18),
            int(p.get("bunk_overdue_nights", 0) or 0),
            p.get("heir_id"),
            p.get("public_bio", ""),
            p.get("appearance", ""),
            p.get("greeting", ""),
            p.get("refusal_reply", ""),
            p.get("repeat_reply", ""),
            p.get("wake_reply", ""),
            p.get("private_notes", ""),
            canonical_json(p.get("traits", [])),
            canonical_json(p.get("wants", [])),
            canonical_json(p.get("skills", [])),
            canonical_json(p.get("tags", [])),
            canonical_json(p.get("topics", [])),
            canonical_json(p.get("life", {})),
            canonical_json(p.get("requests", [])),
        ),
    )
    for slot in p.get("schedules", []):
        conn.execute(
            """
            INSERT INTO schedules (person_id, days_json, from_minute, to_minute, location_id, activity, seen_as)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                p["id"],
                canonical_json(sorted(slot["days"])),
                int(slot["from_minute"]),
                int(slot["to_minute"]),
                slot["location_id"],
                slot["activity"],
                slot.get("seen_as"),
            ),
        )
    for rel in p.get("relationships", []):
        conn.execute(
            """
            INSERT OR REPLACE INTO relationships (person_id, target_id, trust, kind, note)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                p["id"],
                rel["to"],
                max(-100, min(100, int(rel.get("trust", 0)))),
                rel.get("kind", "acquaintance"),
                rel.get("note", ""),
            ),
        )


def _apply_person_topics_added(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    """Append situation-rendered role topics after a resident's baseline `topics_json`."""
    p = event["payload"]
    pid = p["person_id"]
    new_topics = p.get("topics") or []
    if not new_topics:
        return
    row = conn.execute("SELECT topics_json FROM people WHERE id = ?", (pid,)).fetchone()
    if row is None:
        return
    existing = json.loads(row["topics_json"] or "[]")
    existing.extend(new_topics)
    conn.execute(
        "UPDATE people SET topics_json = ? WHERE id = ?",
        (canonical_json(existing), pid),
    )


def _apply_person_met(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        "INSERT OR IGNORE INTO met_people (player_id, person_id, met_at) VALUES (?, ?, ?)",
        (p["player_id"], p["person_id"], event["sim_time"]),
    )


def _apply_person_detail_recorded(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    cur_num = int(get_meta(conn, "next_detail_num", "1") or "1")
    did = str(p.get("detail_id") or f"det-{cur_num}")
    if did.startswith("det-") and did[4:].isdigit() and int(did[4:]) >= cur_num:
        _set_meta(conn, "next_detail_num", str(int(did[4:]) + 1))
    else:
        _set_meta(conn, "next_detail_num", str(cur_num + 1))
    player_id = str(p.get("player_id") or event.get("actor_id") or get_meta(conn, "player_id") or "")
    conn.execute(
        """
        INSERT OR REPLACE INTO person_details (id, person_id, player_id, subject, text, created_at, created_event_seq)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            did,
            str(p["person_id"]),
            player_id,
            str(p["subject"]),
            str(p["text"]),
            event["sim_time"],
            int(event["seq"]),
        ),
    )


def _apply_person_request_raised(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    rid = str(p["request_id"])
    person_id = str(p["person_id"])
    player_id = str(p.get("player_id") or get_meta(conn, "player_id") or "")
    existing = conn.execute(
        "SELECT status FROM person_requests WHERE request_id = ?",
        (rid,),
    ).fetchone()
    if existing is None or existing["status"] not in ("done", "refused", "failed", "accepted", "closed", "drifted"):
        conn.execute(
            """
            INSERT OR REPLACE INTO person_requests (
                request_id, person_id, status, raised_at, resolved_at, outcome_text, updated_event_seq
            ) VALUES (?, ?, 'raised', ?, NULL, '', ?)
            """,
            (rid, person_id, event["sim_time"], int(event["seq"])),
        )
    if player_id:
        ex_p = conn.execute(
            "SELECT status FROM player_request_log WHERE player_id = ? AND request_id = ?",
            (player_id, rid),
        ).fetchone()
        if ex_p is None or ex_p["status"] not in ("done", "refused", "failed", "closed", "drifted"):
            conn.execute(
                """
                INSERT OR REPLACE INTO player_request_log (
                    player_id, request_id, person_id, status, seen_via, raised_at, resolved_at, outcome_text, updated_event_seq
                ) VALUES (?, ?, ?, 'raised', 'raised', ?, NULL, '', ?)
                """,
                (player_id, rid, person_id, event["sim_time"], int(event["seq"])),
            )


def _apply_person_request_noticed(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    rid = str(p["request_id"])
    person_id = str(p["person_id"])
    player_id = str(p.get("player_id") or event.get("actor_id") or get_meta(conn, "player_id") or "")
    if not player_id:
        return
    ex_p = conn.execute(
        "SELECT status FROM player_request_log WHERE player_id = ? AND request_id = ?",
        (player_id, rid),
    ).fetchone()
    if ex_p is not None:
        return
    conn.execute(
        """
        INSERT INTO player_request_log (
            player_id, request_id, person_id, status, seen_via, raised_at, resolved_at, outcome_text, updated_event_seq
        ) VALUES (?, ?, ?, 'noticed', 'noticed', ?, NULL, '', ?)
        """,
        (player_id, rid, person_id, event["sim_time"], int(event["seq"])),
    )


def _apply_person_request_updated(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    rid = str(p["request_id"])
    person_id = str(p["person_id"])
    status = str(p["status"])
    outcome_text = str(p.get("outcome_text") or "")
    existing = conn.execute(
        "SELECT raised_at FROM person_requests WHERE request_id = ?",
        (rid,),
    ).fetchone()
    raised_at = existing["raised_at"] if existing is not None else event["sim_time"]
    resolved_at = event["sim_time"] if status in ("done", "refused", "failed", "closed", "drifted") else None
    conn.execute(
        """
        INSERT OR REPLACE INTO person_requests (
            request_id, person_id, status, raised_at, resolved_at, outcome_text, updated_event_seq
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            rid,
            person_id,
            status,
            raised_at,
            resolved_at,
            outcome_text,
            int(event["seq"]),
        ),
    )
    player_id = str(p.get("player_id") or "")
    if not player_id and status in ("done", "refused", "failed"):
        act = str(event.get("actor_id") or "")
        if act and act != "system" and act != person_id:
            player_id = act
    if player_id and status in ("done", "refused", "failed", "raised"):
        ex_p = conn.execute(
            "SELECT seen_via, raised_at FROM player_request_log WHERE player_id = ? AND request_id = ?",
            (player_id, rid),
        ).fetchone()
        seen_via = str(ex_p["seen_via"]) if ex_p is not None else "raised"
        p_raised = ex_p["raised_at"] if ex_p is not None else raised_at
        conn.execute(
            """
            INSERT OR REPLACE INTO player_request_log (
                player_id, request_id, person_id, status, seen_via, raised_at, resolved_at, outcome_text, updated_event_seq
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                player_id,
                rid,
                person_id,
                status,
                seen_via,
                p_raised,
                resolved_at,
                outcome_text,
                int(event["seq"]),
            ),
        )
    elif status in ("closed", "drifted"):
        # Only update players who already had this request raised or noticed; never leak to players who never saw it.
        conn.execute(
            """
            UPDATE player_request_log
            SET status = ?, resolved_at = ?, outcome_text = ?, updated_event_seq = ?
            WHERE request_id = ? AND status IN ('raised', 'noticed')
            """,
            (status, resolved_at, outcome_text, int(event["seq"]), rid),
        )


def _apply_life_state_seeded(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    items = p.get("states") if isinstance(p.get("states"), list) else [p]
    for item in items:
        if not isinstance(item, dict) or not item.get("person_id"):
            continue
        person_id = str(item["person_id"])
        conn.execute(
            """
            INSERT OR REPLACE INTO resident_life_state (
                person_id, household_json, work_json, money_json, health_json, home_json,
                ties_json, hopes_json, fears_json, themes_json, anchor_text,
                quiet_until, updated_at, updated_event_seq
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                person_id,
                canonical_json(item.get("household") or {}),
                canonical_json(item.get("work") or {}),
                canonical_json(item.get("money") or {}),
                canonical_json(item.get("health") or {}),
                canonical_json(item.get("home") or {}),
                canonical_json(item.get("ties") or []),
                canonical_json(item.get("hopes") or []),
                canonical_json(item.get("fears") or []),
                canonical_json(item.get("themes") or []),
                str(item.get("anchor_text") or ""),
                item.get("quiet_until"),
                event["sim_time"],
                int(event["seq"]),
            ),
        )


def _apply_life_state_updated(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    person_id = str(p["person_id"])
    row = conn.execute("SELECT * FROM resident_life_state WHERE person_id = ?", (person_id,)).fetchone()
    if row is None:
        return
    col_map = {
        "household": "household_json",
        "work": "work_json",
        "money": "money_json",
        "health": "health_json",
        "home": "home_json",
        "ties": "ties_json",
        "hopes": "hopes_json",
        "fears": "fears_json",
        "themes": "themes_json",
    }
    sets: list[str] = ["updated_at = ?", "updated_event_seq = ?"]
    vals: list[Any] = [event["sim_time"], int(event["seq"])]
    for field_name, col_name in col_map.items():
        if field_name in p:
            sets.append(f"{col_name} = ?")
            vals.append(canonical_json(p[field_name]))
    if "anchor_text" in p:
        sets.append("anchor_text = ?")
        vals.append(str(p["anchor_text"] or ""))
    if "quiet_until" in p:
        sets.append("quiet_until = ?")
        vals.append(p["quiet_until"])
    vals.append(person_id)
    conn.execute(f"UPDATE resident_life_state SET {', '.join(sets)} WHERE person_id = ?", tuple(vals))


def _apply_life_turn_started(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    items = p.get("turns") if isinstance(p.get("turns"), list) else [p]
    for item in items:
        if not isinstance(item, dict) or not item.get("turn_id"):
            continue
        conn.execute(
            """
            INSERT OR REPLACE INTO resident_life_turns (
                turn_id, person_id, other_person_id, kind, domain, status,
                caused_by_turn_id, caused_by_reason, started_at, resolve_due_at,
                resolved_at, resolution_kind, resolution_summary, facts_json,
                sealed_secret_fact_id, created_event_seq, updated_event_seq
            ) VALUES (?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, NULL, '', '', ?, ?, ?, ?)
            """,
            (
                str(item["turn_id"]),
                str(item["person_id"]),
                str(item["other_person_id"]) if item.get("other_person_id") else None,
                str(item["kind"]),
                str(item["domain"]),
                str(item["caused_by_turn_id"]) if item.get("caused_by_turn_id") else None,
                str(item.get("caused_by_reason") or ""),
                event["sim_time"],
                item.get("resolve_due_at"),
                canonical_json(item.get("facts") or {}),
                str(item["sealed_secret_fact_id"]) if item.get("sealed_secret_fact_id") else None,
                int(event["seq"]),
                int(event["seq"]),
            ),
        )


def _apply_life_turn_resolved(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    items = p.get("resolutions") if isinstance(p.get("resolutions"), list) else [p]
    for item in items:
        if not isinstance(item, dict) or not item.get("turn_id"):
            continue
        tid = str(item["turn_id"])
        row = conn.execute("SELECT facts_json FROM resident_life_turns WHERE turn_id = ?", (tid,)).fetchone()
        if row is None:
            continue
        facts_obj = item.get("facts")
        facts_json = row["facts_json"] if facts_obj is None else canonical_json(facts_obj)
        conn.execute(
            """
            UPDATE resident_life_turns
            SET status = ?,
                resolved_at = ?,
                resolution_kind = ?,
                resolution_summary = ?,
                facts_json = ?,
                updated_event_seq = ?
            WHERE turn_id = ?
            """,
            (
                str(item.get("status") or "resolved"),
                event["sim_time"],
                str(item.get("resolution_kind") or "settled"),
                str(item.get("resolution_summary") or ""),
                facts_json,
                int(event["seq"]),
                tid,
            ),
        )
        for su in item.get("state_updates") or []:
            if isinstance(su, dict) and su.get("person_id"):
                _apply_life_state_updated(
                    conn,
                    {
                        "sim_time": event["sim_time"],
                        "seq": event["seq"],
                        "payload": su,
                    },
                )


def _apply_life_turn_shared(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        """
        INSERT OR IGNORE INTO life_turn_shared (
            player_id, turn_id, person_id, closeness_tier, shared_at, shared_event_seq
        ) VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            str(p["player_id"]),
            str(p["turn_id"]),
            str(p["person_id"]),
            str(p["closeness_tier"]),
            event["sim_time"],
            int(event["seq"]),
        ),
    )


def _apply_heir_knowledge_inherited(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    heir_id = str(p["heir_id"])
    deceased_id = str(p["deceased_id"])
    seq = int(event["seq"])
    sim_time = event["sim_time"]

    # 1. Non-private facts plausibly told to the heir before death
    for claim in p.get("claims") or []:
        fid = str(claim["fact_id"])
        exists = conn.execute(
            "SELECT 1 FROM knowledge_claims WHERE person_id = ? AND fact_id = ? LIMIT 1",
            (heir_id, fid),
        ).fetchone()
        if exists is not None:
            continue
        conn.execute(
            """
            INSERT INTO knowledge_claims (
                person_id, fact_id, belief, belief_bool, confidence, is_accurate,
                source_type, source_detail, source_person_id, keep_source_private,
                willing_when_json, source_event_seq, learned_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'heir_told', ?, ?, 0, NULL, ?, ?)
            """,
            (
                heir_id,
                fid,
                str(claim["belief"]),
                claim.get("belief_bool"),
                str(claim.get("confidence") or "certain"),
                int(claim.get("is_accurate", 1)),
                str(claim.get("source_detail") or f"Told by {deceased_id}"),
                deceased_id,
                seq,
                sim_time,
            ),
        )

    # 2. Safe personal details noted by predecessor
    for det in p.get("details") or []:
        did = str(det["id"])
        conn.execute(
            """
            INSERT OR IGNORE INTO person_details (
                id, person_id, player_id, subject, text, created_at, created_event_seq
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                did,
                str(det["person_id"]),
                heir_id,
                str(det["subject"]),
                str(det["text"]),
                sim_time,
                seq,
            ),
        )

    # 3. Physical keepsake story items from predecessor's estate
    for item in p.get("items") or []:
        conn.execute(
            """
            INSERT OR IGNORE INTO player_items (
                player_id, item_id, label, note, source_person_id, source_request_id, granted_at, created_event_seq
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                heir_id,
                str(item["item_id"]),
                str(item["label"]),
                str(item.get("note") or ""),
                item.get("source_person_id"),
                item.get("source_request_id"),
                sim_time,
                seq,
            ),
        )

    # 4. Completed errands predecessor plausibly told the heir about (never open/unasked requests!)
    for rq in p.get("completed_requests") or []:
        conn.execute(
            """
            INSERT OR IGNORE INTO player_request_log (
                player_id, request_id, person_id, status, seen_via, raised_at, resolved_at, outcome_text, updated_event_seq
            ) VALUES (?, ?, ?, ?, 'told_by_predecessor', ?, ?, ?, ?)
            """,
            (
                heir_id,
                str(rq["request_id"]),
                str(rq["person_id"]),
                str(rq["status"]),
                rq.get("raised_at"),
                rq.get("resolved_at"),
                str(rq.get("outcome_text") or ""),
                seq,
            ),
        )


def _apply_place_notice_set(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        """
        INSERT OR REPLACE INTO place_notices (
            place_id, notice_key, text, source_request_id, updated_at, updated_event_seq
        ) VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            str(p["place_id"]),
            str(p["notice_key"]),
            str(p["text"]),
            p.get("source_request_id"),
            event["sim_time"],
            int(event["seq"]),
        ),
    )


def _apply_player_item_granted(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        """
        INSERT OR REPLACE INTO player_items (
            player_id, item_id, label, note, source_person_id, source_request_id, granted_at, created_event_seq
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            str(p["player_id"]),
            str(p["item_id"]),
            str(p["label"]),
            str(p.get("note") or ""),
            p.get("source_person_id"),
            p.get("source_request_id"),
            event["sim_time"],
            int(event["seq"]),
        ),
    )


def _apply_thread_flag_set(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        """
        INSERT OR REPLACE INTO thread_flags (flag, value_json, updated_at, updated_event_seq)
        VALUES (?, ?, ?, ?)
        """,
        (
            str(p["flag"]),
            canonical_json(p.get("value")),
            event["sim_time"],
            int(event["seq"]),
        ),
    )


def _apply_thread_remark_queued(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        """
        INSERT OR REPLACE INTO thread_remarks (
            id, person_id, request_id, text, topics_json, target_player_id,
            spoken_at, spoken_to_player_id, created_at, created_event_seq
        ) VALUES (?, ?, ?, ?, ?, ?, NULL, NULL, ?, ?)
        """,
        (
            str(p["remark_id"]),
            str(p["person_id"]),
            str(p["request_id"]),
            str(p["text"]),
            canonical_json(p.get("topics") or []),
            p.get("target_player_id"),
            event["sim_time"],
            int(event["seq"]),
        ),
    )


def _apply_thread_remark_spoken(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    rem_id = str(p["remark_id"])
    pid = p.get("player_id")
    if pid:
        conn.execute(
            """
            INSERT OR IGNORE INTO thread_remark_seen (remark_id, player_id, spoken_at)
            VALUES (?, ?, ?)
            """,
            (rem_id, str(pid), event["sim_time"]),
        )
        row = conn.execute("SELECT target_player_id FROM thread_remarks WHERE id = ?", (rem_id,)).fetchone()
        # Personal remarks (targeted at one player) close once spoken; world remarks stay available for other players once each.
        if row is not None and row["target_player_id"] is not None:
            conn.execute(
                """
                UPDATE thread_remarks
                SET spoken_at = ?, spoken_to_player_id = ?
                WHERE id = ? AND spoken_at IS NULL
                """,
                (event["sim_time"], str(pid), rem_id),
            )
    else:
        conn.execute(
            """
            UPDATE thread_remarks
            SET spoken_at = ?, spoken_to_player_id = NULL
            WHERE id = ? AND spoken_at IS NULL
            """,
            (event["sim_time"], rem_id),
        )


def _apply_player_question_answered(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    cur_num = int(get_meta(conn, "next_answer_num", "1") or "1")
    aid = str(p.get("answer_id") or f"ans-{cur_num}")
    if aid.startswith("ans-") and aid[4:].isdigit() and int(aid[4:]) >= cur_num:
        _set_meta(conn, "next_answer_num", str(int(aid[4:]) + 1))
    else:
        _set_meta(conn, "next_answer_num", str(cur_num + 1))
    player_id = str(p.get("player_id") or event.get("actor_id") or get_meta(conn, "player_id") or "")
    conn.execute(
        """
        INSERT OR REPLACE INTO person_player_answers (
            id, person_id, player_id, request_id, question, answer, created_at, created_event_seq
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            aid,
            str(p["person_id"]),
            player_id,
            p.get("request_id"),
            str(p.get("question") or ""),
            str(p["answer"]),
            event["sim_time"],
            int(event["seq"]),
        ),
    )


def _apply_person_exchange_recorded(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    cur_num = int(get_meta(conn, "next_exchange_num", "1") or "1")
    ex_id = str(p.get("exchange_id") or f"ex-{cur_num}")
    if ex_id.startswith("ex-") and ex_id[3:].isdigit() and int(ex_id[3:]) >= cur_num:
        _set_meta(conn, "next_exchange_num", str(int(ex_id[3:]) + 1))
    else:
        _set_meta(conn, "next_exchange_num", str(cur_num + 1))
    player_id = str(p.get("player_id") or event.get("actor_id") or "")
    conn.execute(
        """
        INSERT OR REPLACE INTO person_exchanges (
            id, player_id, person_id, player_said, npc_said, act, subject, place_id, sim_time, created_event_seq
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            ex_id,
            player_id,
            str(p["person_id"]),
            str(p.get("player_said") or ""),
            str(p.get("npc_said") or ""),
            str(p.get("act") or ""),
            str(p.get("subject") or ""),
            str(p.get("place_id") or event.get("location_id") or ""),
            event["sim_time"],
            int(event["seq"]),
        ),
    )


def _apply_person_moved(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        "UPDATE people SET location_id = ?, activity = COALESCE(?, activity) WHERE id = ?",
        (p["to_place_id"], p.get("activity"), p["person_id"]),
    )


def _apply_person_override_set(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        """
        UPDATE people
        SET override_location_id = ?, override_activity = ?, override_until = ?,
            location_id = ?, activity = ?
        WHERE id = ?
        """,
        (
            p["location_id"],
            p.get("activity", "occupied"),
            p.get("until"),
            p["location_id"],
            p.get("activity", "occupied"),
            p["person_id"],
        ),
    )


def _apply_person_override_cleared(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        """
        UPDATE people
        SET override_location_id = NULL, override_activity = NULL, override_until = NULL
        WHERE id = ?
        """,
        (p["person_id"],),
    )


def _apply_person_job_changed(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        """
        UPDATE people
        SET job_title = ?, job_place_id = ?, job_pay = ?, role = COALESCE(?, role)
        WHERE id = ?
        """,
        (
            p.get("title"),
            p.get("place_id"),
            int(p.get("pay", 0) or 0),
            p.get("role"),
            p["person_id"],
        ),
    )


def _apply_person_status_changed(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    status = p["status"]
    if status != "alive":
        conn.execute(
            """
            UPDATE people
            SET status = ?, ship_id = NULL,
                override_location_id = NULL, override_activity = NULL, override_until = NULL
            WHERE id = ?
            """,
            (status, p["person_id"]),
        )
    else:
        conn.execute(
            "UPDATE people SET status = ? WHERE id = ?",
            (status, p["person_id"]),
        )


def _apply_person_died(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        """
        UPDATE people
        SET status = 'dead', died_at = ?, activity = 'deceased', ship_id = NULL,
            override_location_id = NULL, override_activity = NULL, override_until = NULL
        WHERE id = ?
        """,
        (event["sim_time"], p["person_id"]),
    )


def _apply_person_boarded(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    ship_id = p["ship_id"]
    conn.execute(
        """
        UPDATE people
        SET ship_id = ?, location_id = ?, activity = 'aboard_ship',
            override_location_id = NULL, override_activity = NULL, override_until = NULL
        WHERE id = ? AND status = 'alive' AND (ship_id IS NULL OR ship_id = ?)
        """,
        (ship_id, f"ship:{ship_id}", p["person_id"], ship_id),
    )


def _apply_person_disembarked(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        """
        UPDATE people
        SET ship_id = NULL, location_id = COALESCE(?, home_place_id),
            activity = COALESCE(?, 'disembarked'),
            override_location_id = NULL, override_activity = NULL, override_until = NULL
        WHERE id = ? AND status = 'alive'
        """,
        (p.get("place_id"), p.get("activity"), p["person_id"]),
    )


def _apply_heir_named(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        "UPDATE people SET heir_id = ?, heir_registered = ? WHERE id = ?",
        (p.get("heir_id"), 1 if p.get("registered", True) else 0, p["person_id"]),
    )


def _apply_player_switched(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    new_pid = p["new_player_id"]
    conn.execute("UPDATE people SET is_player = 0 WHERE is_player = 1")
    loc = p.get("location_id") or event.get("location_id")
    act = p.get("activity")
    if loc:
        conn.execute(
            """
            UPDATE people
            SET is_player = 1,
                location_id = ?,
                activity = COALESCE(?, activity),
                override_location_id = NULL,
                override_activity = NULL,
                override_until = NULL
            WHERE id = ?
            """,
            (loc, act, new_pid),
        )
    else:
        conn.execute("UPDATE people SET is_player = 1 WHERE id = ?", (new_pid,))
    _set_meta(conn, "player_id", new_pid)
    if p.get("increment_arrival_num"):
        cur = int(get_meta(conn, "next_arrival_num", "1") or "1")
        _set_meta(conn, "next_arrival_num", str(cur + 1))


def _apply_relationship_updated(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    row = conn.execute(
        "SELECT trust, kind, note FROM relationships WHERE person_id = ? AND target_id = ?",
        (p["person_id"], p["target_id"]),
    ).fetchone()
    if row is None:
        trust = int(p.get("trust", p.get("trust_delta", 0)))
        kind = p.get("kind", "acquaintance")
        note = p.get("note", "")
    else:
        trust = int(p["trust"]) if "trust" in p else int(row["trust"]) + int(p.get("trust_delta", 0))
        kind = p.get("kind", row["kind"])
        note = p.get("note", row["note"])
    trust = max(-100, min(100, trust))
    conn.execute(
        """
        INSERT OR REPLACE INTO relationships (person_id, target_id, trust, kind, note)
        VALUES (?, ?, ?, ?, ?)
        """,
        (p["person_id"], p["target_id"], trust, kind, note),
    )


def _apply_ship_added(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    crew = list(p.get("crew_ids", []))
    berths_list = p.get("berths_list", [])
    conn.execute(
        """
        INSERT OR REPLACE INTO ships (
            id, name, ship_kind, berth_place_id, status, captain_id,
            berths, berths_json, required_crew, crew_ids_json, route_json,
            departure_conditions_json, destination, voyage_hours,
            departed_at, expected_return_at, condition, notes
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            p["id"],
            p["name"],
            p["ship_kind"],
            p.get("berth_place_id"),
            p.get("status", "berthed"),
            p.get("captain_id"),
            int(p.get("berths", len(berths_list))),
            canonical_json(berths_list),
            int(p.get("required_crew", len(crew))),
            canonical_json(crew),
            canonical_json(p.get("route", {})),
            canonical_json(p.get("departure_conditions", {})),
            p.get("destination"),
            int(p.get("voyage_hours", 0)),
            p.get("departed_at"),
            p.get("expected_return_at"),
            p.get("condition", "nominal"),
            p.get("notes", ""),
        ),
    )
    if p.get("timetable"):
        tt = p["timetable"]
        conn.execute(
            """
            INSERT INTO ship_timetable (
                ship_id, route_name, destination, cycle_hours, in_dock_hours, first_departure_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                p["id"],
                tt.get("route_name", p["name"]),
                tt.get("destination", p.get("destination", "Off-map")),
                int(tt["cycle_hours"]),
                int(tt["in_dock_hours"]),
                tt["first_departure_at"],
            ),
        )


def _apply_ship_crew_added(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    row = conn.execute("SELECT crew_ids_json FROM ships WHERE id = ?", (p["ship_id"],)).fetchone()
    if row is None:
        return
    crew = json.loads(row["crew_ids_json"])
    if p["person_id"] not in crew:
        crew.append(p["person_id"])
    conn.execute(
        "UPDATE ships SET crew_ids_json = ? WHERE id = ?",
        (canonical_json(crew), p["ship_id"]),
    )


def _apply_ship_crew_removed(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    row = conn.execute("SELECT crew_ids_json FROM ships WHERE id = ?", (p["ship_id"],)).fetchone()
    if row is None:
        return
    crew = [cid for cid in json.loads(row["crew_ids_json"]) if cid != p["person_id"]]
    conn.execute(
        "UPDATE ships SET crew_ids_json = ? WHERE id = ?",
        (canonical_json(crew), p["ship_id"]),
    )
    conn.execute(
        "UPDATE people SET ship_id = NULL WHERE id = ? AND ship_id = ?",
        (p["person_id"], p["ship_id"]),
    )


def _apply_ship_status_changed(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    ship_id = p["ship_id"]
    status = p["status"]
    note = p.get("note")
    if "condition" in p:
        conn.execute(
            "UPDATE ships SET status = ?, condition = ?, notes = COALESCE(?, notes) WHERE id = ?",
            (status, p["condition"], note, ship_id),
        )
    else:
        conn.execute(
            "UPDATE ships SET status = ?, notes = COALESCE(?, notes) WHERE id = ?",
            (status, note, ship_id),
        )

    row = conn.execute(
        "SELECT berth_place_id, crew_ids_json FROM ships WHERE id = ?",
        (ship_id,),
    ).fetchone()
    if row is None:
        return
    crew = json.loads(row["crew_ids_json"])
    if status in ("departed", "in_transit", "underway"):
        conn.execute("UPDATE ships SET departed_at = COALESCE(departed_at, ?) WHERE id = ?", (event["sim_time"], ship_id))
        conn.execute(
            """
            UPDATE jobs
            SET status = 'closed', outcome_note = ?
            WHERE job_kind = 'berth' AND subject_id = ? AND status = 'open'
            """,
            (f"Ship {status}.", ship_id),
        )
        manifest = p.get("manifest") if isinstance(p.get("manifest"), list) else crew
        boarded: list[str] = []
        for person_id in manifest:
            cur = conn.execute(
                """
                UPDATE people
                SET ship_id = ?, location_id = ?, activity = 'aboard_ship',
                    override_location_id = NULL, override_activity = NULL, override_until = NULL
                WHERE id = ? AND status = 'alive' AND (ship_id IS NULL OR ship_id = ?)
                """,
                (ship_id, f"ship:{ship_id}", person_id, ship_id),
            )
            if cur.rowcount > 0:
                boarded.append(person_id)
        conn.execute(
            "UPDATE ships SET outbound_manifest_json = ? WHERE id = ?",
            (canonical_json(boarded), ship_id),
        )
    if status == "grounded":
        conn.execute(
            """
            UPDATE jobs
            SET status = 'closed', holder_id = NULL, outcome_note = 'Ship grounded.'
            WHERE job_kind = 'berth' AND subject_id = ? AND status IN ('open', 'active')
            """,
            (ship_id,),
        )
    if status in ("arrived", "berthed", "returned"):
        if status == "arrived":
            conn.execute("UPDATE ships SET outcome = COALESCE(?, outcome, 'returned') WHERE id = ?", (p.get("outcome"), ship_id))
        conn.execute("UPDATE ships SET outbound_manifest_json = '[]' WHERE id = ?", (ship_id,))
        berth = p.get("berth_place_id") or row["berth_place_id"]
        for person_id in crew:
            conn.execute(
                """
                UPDATE people
                SET ship_id = NULL, location_id = COALESCE(?, home_place_id), activity = 'disembarked',
                    override_location_id = NULL, override_activity = NULL, override_until = NULL
                WHERE id = ? AND ship_id = ? AND status = 'alive'
                """,
                (berth, person_id, ship_id),
            )
    elif status in ("lost", "overdue"):
        conn.execute("UPDATE ships SET outcome = COALESCE(?, 'overdue'), outbound_manifest_json = '[]' WHERE id = ?", (p.get("outcome"), ship_id))
        conn.execute(
            """
            UPDATE jobs
            SET status = 'closed', holder_id = NULL, outcome_note = 'Ship lost.'
            WHERE job_kind = 'berth' AND subject_id = ? AND status IN ('open', 'active')
            """,
            (ship_id,),
        )


def _apply_ship_departed(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    ship_id = p["ship_id"]
    conn.execute(
        """
        UPDATE ships
        SET status = 'departed', departed_at = ?, expected_return_at = ?,
            destination = COALESCE(?, destination),
            notes = COALESCE(?, notes)
        WHERE id = ?
        """,
        (event["sim_time"], p.get("expected_return_at"), p.get("destination"), p.get("note"), ship_id),
    )
    conn.execute(
        """
        UPDATE jobs
        SET status = 'closed', outcome_note = 'Ship departed.'
        WHERE job_kind = 'berth' AND subject_id = ? AND status = 'open'
        """,
        (ship_id,),
    )
    row = conn.execute("SELECT crew_ids_json FROM ships WHERE id = ?", (ship_id,)).fetchone()
    if row:
        manifest = p.get("manifest") if isinstance(p.get("manifest"), list) else json.loads(row["crew_ids_json"])
        boarded: list[str] = []
        for person_id in manifest:
            cur = conn.execute(
                """
                UPDATE people
                SET ship_id = ?, location_id = ?, activity = 'aboard_ship',
                    override_location_id = NULL, override_activity = NULL, override_until = NULL
                WHERE id = ? AND status = 'alive' AND (ship_id IS NULL OR ship_id = ?)
                """,
                (ship_id, f"ship:{ship_id}", person_id, ship_id),
            )
            if cur.rowcount > 0:
                boarded.append(person_id)
        conn.execute(
            "UPDATE ships SET outbound_manifest_json = ? WHERE id = ?",
            (canonical_json(boarded), ship_id),
        )


def _apply_ship_arrived(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    ship_id = p["ship_id"]
    row = conn.execute(
        "SELECT berth_place_id, crew_ids_json FROM ships WHERE id = ?",
        (ship_id,),
    ).fetchone()
    if row is None:
        return
    berth = p.get("berth_place_id") or row["berth_place_id"]
    condition = p.get("condition", "nominal")
    status = p.get("status", "arrived")
    conn.execute(
        """
        UPDATE ships
        SET status = ?, berth_place_id = ?, condition = ?, outcome = COALESCE(?, 'returned'),
            departed_at = NULL, expected_return_at = NULL, outbound_manifest_json = '[]',
            notes = COALESCE(?, notes)
        WHERE id = ?
        """,
        (status, berth, condition, p.get("outcome"), p.get("note"), ship_id),
    )
    for person_id in json.loads(row["crew_ids_json"]):
        conn.execute(
            """
            UPDATE people
            SET ship_id = NULL, location_id = COALESCE(?, home_place_id), activity = 'disembarked',
                override_location_id = NULL, override_activity = NULL, override_until = NULL
            WHERE id = ? AND ship_id = ? AND status = 'alive'
            """,
            (berth, person_id, ship_id),
        )


def _apply_ship_lost(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    ship_id = p["ship_id"]
    conn.execute(
        "UPDATE ships SET status = 'lost', condition = 'lost', outcome = COALESCE(?, 'overdue'), outbound_manifest_json = '[]' WHERE id = ?",
        (p.get("outcome"), ship_id),
    )
    conn.execute(
        """
        UPDATE jobs
        SET status = 'closed', holder_id = NULL, outcome_note = 'Ship lost.'
        WHERE job_kind = 'berth' AND subject_id = ? AND status IN ('open', 'active')
        """,
        (ship_id,),
    )


def _apply_job_created(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    notes = str(p.get("notes", ""))
    meal_inc = (
        bool(p["includes_meal"])
        if "includes_meal" in p
        else (bool(p["meal_included"]) if "meal_included" in p else ("meal" in notes.lower()))
    )
    open_req = (
        bool(p["open_hours_required"])
        if "open_hours_required" in p
        else (p.get("job_kind", "shift") == "shift")
    )
    partial_pay = bool(p.get("partial_pay", False))
    conn.execute(
        """
        INSERT OR REPLACE INTO jobs (
            id, title, employer_id, location_id, pay, duration_hours, minutes_worked, job_kind,
            repeatable, meal_included, partial_pay, slot, max_per_day, completed_today_count, open_hours_required,
            events_json, skill_id, difficulty, requires_json, last_completed_day, due_at,
            destination_place_id, recipient_id, subject_id,
            situation_id, status, holder_id, notes, outcome_note, created_event_seq
        ) VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, '', ?)
        """,
        (
            p["job_id"],
            p["title"],
            p["employer_id"],
            p["location_id"],
            int(p["pay"]),
            int(p.get("duration_hours", 4)),
            p.get("job_kind", "shift"),
            1 if p.get("repeatable", False) else 0,
            1 if meal_inc else 0,
            1 if partial_pay else 0,
            p.get("slot"),
            int(p.get("max_per_day", 1) or 1),
            1 if open_req else 0,
            canonical_json(p.get("events", [])),
            p.get("skill_id"),
            int(p.get("difficulty", 1) or 1),
            canonical_json(p.get("requires", {})),
            p.get("due_at"),
            p.get("destination_place_id"),
            p.get("recipient_id"),
            p.get("subject_id"),
            p.get("situation_id"),
            p.get("status", "open"),
            p.get("holder_id"),
            notes,
            event["seq"],
        ),
    )
    if p.get("increment_counter"):
        cur = int(get_meta(conn, "next_job_num", "1") or "1")
        _set_meta(conn, "next_job_num", str(cur + 1))


def _apply_job_taken(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        "UPDATE jobs SET status = 'active', holder_id = ?, minutes_worked = 0 WHERE id = ?",
        (p["person_id"], p["job_id"]),
    )


def _apply_job_progress(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        "UPDATE jobs SET minutes_worked = ? WHERE id = ?",
        (int(p["minutes_worked"]), p["job_id"]),
    )


def _apply_job_ended(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        "UPDATE jobs SET status = ?, holder_id = NULL, minutes_worked = 0, outcome_note = COALESCE(?, outcome_note) WHERE id = ?",
        (p.get("status", "ended"), p.get("outcome_note"), p["job_id"]),
    )


def _apply_job_worked(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    completed_day = p.get("completed_day") or str(event["sim_time"])[:10]
    row = conn.execute(
        "SELECT last_completed_day, completed_today_count FROM jobs WHERE id = ?",
        (p["job_id"],),
    ).fetchone()
    if row is not None and row["last_completed_day"] == completed_day:
        new_count = int(row["completed_today_count"] or 0) + 1
    else:
        new_count = 1
    if p.get("complete_job"):
        conn.execute(
            """
            UPDATE jobs
            SET status = 'completed', holder_id = NULL, minutes_worked = 0,
                last_completed_day = ?, completed_today_count = ?, outcome_note = COALESCE(?, outcome_note)
            WHERE id = ?
            """,
            (completed_day, new_count, p.get("outcome_note"), p["job_id"]),
        )
    elif p.get("reset_to_open"):
        conn.execute(
            """
            UPDATE jobs
            SET status = 'open', holder_id = NULL, minutes_worked = 0,
                last_completed_day = ?, completed_today_count = ?, outcome_note = COALESCE(?, outcome_note)
            WHERE id = ?
            """,
            (completed_day, new_count, p.get("outcome_note"), p["job_id"]),
        )
    else:
        conn.execute(
            "UPDATE jobs SET minutes_worked = 0, last_completed_day = ?, completed_today_count = ? WHERE id = ?",
            (completed_day, new_count, p["job_id"]),
        )


def _apply_bunk_night_charged(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    pid = p["person_id"]
    nights_after = int(p["nights_after"])
    overdue_after = int(p.get("overdue_nights", 0))
    conn.execute(
        "UPDATE people SET bunk_nights_left = ?, bunk_overdue_nights = ?, bunk_paid_until = COALESCE(?, bunk_paid_until) WHERE id = ?",
        (nights_after, overdue_after, p.get("bunk_paid_until"), pid),
    )


def _apply_bunk_nights_added(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    pid = p["person_id"]
    nights_after = int(p["nights_after"])
    conn.execute(
        """
        UPDATE people
        SET bunk_nights_left = ?,
            bunk_overdue_nights = 0,
            bunk_paid_until = COALESCE(?, bunk_paid_until),
            bunk_place_id = COALESCE(?, bunk_place_id)
        WHERE id = ?
        """,
        (nights_after, p.get("bunk_paid_until"), p.get("bunk_place_id"), pid),
    )


def _apply_bunk_lodging_synced(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    pid = p["person_id"]
    conn.execute(
        """
        UPDATE people
        SET bunk_paid_until = COALESCE(?, bunk_paid_until),
            bunk_place_id = COALESCE(?, bunk_place_id)
        WHERE id = ?
        """,
        (p.get("bunk_paid_until"), p.get("bunk_place_id"), pid),
    )


def _apply_promise_created(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        """
        INSERT INTO promises (
            id, promiser_id, promisee_id, summary, due_at, status, note,
            created_at, resolved_at, created_event_seq
        ) VALUES (?, ?, ?, ?, ?, 'open', '', ?, NULL, ?)
        """,
        (
            p["promise_id"],
            p["promiser_id"],
            p["promisee_id"],
            p["summary"],
            p.get("due_at"),
            event["sim_time"],
            event["seq"],
        ),
    )
    cur = int(get_meta(conn, "next_promise_num", "1") or "1")
    _set_meta(conn, "next_promise_num", str(cur + 1))


def _apply_promise_resolved(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        "UPDATE promises SET status = ?, note = ?, resolved_at = ? WHERE id = ?",
        (p["status"], p.get("note", ""), event["sim_time"], p["promise_id"]),
    )


def _apply_contract_offered(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    cid = p["contract_id"]
    existing = conn.execute("SELECT id, status FROM contracts WHERE id = ?", (cid,)).fetchone()
    if existing is not None:
        raise ValueError(f"Contract '{cid}' already exists in state '{existing['status']}'")
    parties = p.get("parties") or [p["proposer_id"], p["counterparty_id"]]
    conn.execute(
        """
        INSERT INTO contracts (
            id, contract_type, title, proposer_id, counterparty_id, parties_json,
            payee_account_id, hold_account_id, subject_id, situation_id,
            contingent_on_ship_id, amount, interest_pct, repayment_rate, loss_recorded,
            contributors_json, due_at, expires_at, condition_text, terms_text, status,
            signed_by_json, created_at, signed_at, ended_at, created_event_seq
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, ?)
        """,
        (
            cid,
            p.get("contract_type", "custom"),
            p["title"],
            p["proposer_id"],
            p["counterparty_id"],
            canonical_json(parties),
            p.get("payee_account_id"),
            p.get("hold_account_id"),
            p.get("subject_id"),
            p.get("situation_id"),
            p.get("contingent_on_ship_id"),
            int(p.get("amount", 0)),
            float(p.get("interest_pct", 0.0)),
            float(p.get("repayment_rate", 1.0 + float(p.get("interest_pct", 0.0)) / 100.0)),
            canonical_json(p.get("contributors", [])),
            p.get("due_at"),
            p.get("expires_at"),
            p.get("condition_text", ""),
            p.get("terms_text", ""),
            p.get("status", "offered"),
            canonical_json(p.get("signed_by", [p["proposer_id"]])),
            event["sim_time"],
            event["seq"],
        ),
    )
    if p.get("increment_counter", True):
        cur = int(get_meta(conn, "next_contract_num", "1") or "1")
        _set_meta(conn, "next_contract_num", str(cur + 1))


def _apply_contract_upserted(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    cid = p["contract_id"]
    existing = conn.execute("SELECT * FROM contracts WHERE id = ?", (cid,)).fetchone()
    status = p["status"]
    if existing is None:
        parties = p.get("parties") if isinstance(p.get("parties"), list) else []
        proposer = parties[0] if len(parties) >= 1 else (p.get("proposer_id") or "system")
        counterparty = parties[1] if len(parties) >= 2 else (p.get("counterparty_id") or proposer)
        signed_at = event["sim_time"] if status in ("signed", "active") else None
        ended_at = event["sim_time"] if status in ("fulfilled", "breached", "cancelled") else None
        amount = int(p["amount"]) if p.get("amount") is not None else 0
        terms_text = str(p["terms_text"]) if p.get("terms_text") is not None else ""
        conn.execute(
            """
            INSERT INTO contracts (
                id, contract_type, title, proposer_id, counterparty_id, parties_json,
                payee_account_id, hold_account_id, subject_id, situation_id,
                contingent_on_ship_id, amount, interest_pct, repayment_rate, loss_recorded,
                contributors_json, due_at, expires_at, condition_text, terms_text, status,
                signed_by_json, created_at, signed_at, ended_at, created_event_seq
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                cid,
                p.get("contract_type") or "custom",
                p.get("title") or cid,
                proposer,
                counterparty,
                canonical_json(parties),
                p.get("payee_account_id"),
                p.get("hold_account_id") or f"hold:{cid}",
                p.get("subject_id"),
                p.get("situation_id"),
                p.get("contingent_on_ship_id"),
                amount,
                float(p["interest_pct"]) if p.get("interest_pct") is not None else 0.0,
                float(p["repayment_rate"]) if p.get("repayment_rate") is not None else 1.0,
                canonical_json(p.get("contributors") or []),
                p.get("due_at"),
                p.get("expires_at"),
                str(p["condition_text"]) if p.get("condition_text") is not None else "",
                terms_text,
                status,
                canonical_json(parties if status in ("signed", "active", "fulfilled") else []),
                event["sim_time"],
                signed_at,
                ended_at,
                event["seq"],
            ),
        )
    else:
        parties_json = (
            canonical_json(p["parties"])
            if "parties" in p and p["parties"] is not None
            else existing["parties_json"]
        )
        amount = (
            int(p["amount"])
            if "amount" in p and p["amount"] is not None
            else int(existing["amount"])
        )
        terms_text = (
            str(p["terms_text"])
            if "terms_text" in p and p["terms_text"] is not None
            else existing["terms_text"]
        )
        subject_id = (
            p["subject_id"]
            if "subject_id" in p and p["subject_id"] is not None
            else existing["subject_id"]
        )
        ship_id = (
            p["contingent_on_ship_id"]
            if "contingent_on_ship_id" in p and p["contingent_on_ship_id"] is not None
            else existing["contingent_on_ship_id"]
        )
        contributors_json = (
            canonical_json(p["contributors"])
            if "contributors" in p and p["contributors"] is not None
            else existing["contributors_json"]
        )
        interest_pct = (
            float(p["interest_pct"])
            if "interest_pct" in p and p["interest_pct"] is not None
            else float(existing["interest_pct"])
        )
        repayment_rate = (
            float(p["repayment_rate"])
            if "repayment_rate" in p and p["repayment_rate"] is not None
            else float(existing["repayment_rate"])
        )
        signed_at = event["sim_time"] if status == "signed" and not existing["signed_at"] else existing["signed_at"]
        ended_at = event["sim_time"] if status in ("fulfilled", "breached", "cancelled") else existing["ended_at"]
        conn.execute(
            """
            UPDATE contracts
            SET status = ?, parties_json = ?, amount = ?, terms_text = ?,
                subject_id = ?, contingent_on_ship_id = ?, contributors_json = ?,
                interest_pct = ?, repayment_rate = ?, signed_at = ?, ended_at = ?
            WHERE id = ?
            """,
            (
                status,
                parties_json,
                amount,
                terms_text,
                subject_id,
                ship_id,
                contributors_json,
                interest_pct,
                repayment_rate,
                signed_at,
                ended_at,
                cid,
            ),
        )


def _apply_contract_signed(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    row = conn.execute(
        "SELECT signed_by_json FROM contracts WHERE id = ?",
        (p["contract_id"],),
    ).fetchone()
    if row is None:
        return
    signed_by = json.loads(row["signed_by_json"])
    signer = p["signer_id"]
    if signer not in signed_by:
        signed_by.append(signer)
    conn.execute(
        """
        UPDATE contracts
        SET status = 'signed', signed_by_json = ?, signed_at = ?
        WHERE id = ?
        """,
        (canonical_json(signed_by), event["sim_time"], p["contract_id"]),
    )


def _apply_contract_activated(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        "UPDATE contracts SET status = 'active' WHERE id = ?",
        (p["contract_id"],),
    )


def _apply_contract_ended(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    loss = int(p.get("loss_recorded", 0))
    if loss > 0:
        conn.execute(
            "UPDATE contracts SET status = ?, loss_recorded = ?, ended_at = ? WHERE id = ?",
            (p["status"], loss, event["sim_time"], p["contract_id"]),
        )
    else:
        conn.execute(
            "UPDATE contracts SET status = ?, ended_at = ? WHERE id = ?",
            (p["status"], event["sim_time"], p["contract_id"]),
        )


def _apply_hold_deposit_recorded(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        """
        INSERT INTO hold_deposits (hold_account_id, depositor_account_id, amount, event_seq)
        VALUES (?, ?, ?, ?)
        """,
        (p["hold_account_id"], p["depositor_account_id"], int(p["amount"]), event["seq"]),
    )


def _apply_hold_deposits_cleared(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        "DELETE FROM hold_deposits WHERE hold_account_id = ?",
        (p["hold_account_id"],),
    )


def _apply_proposal_created(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        """
        INSERT INTO proposals (
            id, action_type, proposer_id, summary, params_json, improvised,
            status, by_player_text, created_at, resolved_at, created_event_seq
        ) VALUES (?, ?, ?, ?, ?, ?, 'pending', '', ?, NULL, ?)
        """,
        (
            p["proposal_id"],
            p["action_type"],
            p["proposer_id"],
            p["summary"],
            canonical_json(p["params"]),
            1 if p.get("improvised", False) else 0,
            event["sim_time"],
            event["seq"],
        ),
    )
    cur = int(get_meta(conn, "next_proposal_num", "1") or "1")
    _set_meta(conn, "next_proposal_num", str(cur + 1))


def _apply_proposal_confirmed(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        """
        UPDATE proposals
        SET status = 'confirmed', by_player_text = ?, resolved_at = ?
        WHERE id = ?
        """,
        (p.get("by_player", ""), event["sim_time"], p["proposal_id"]),
    )


def _apply_proposal_declined(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        """
        UPDATE proposals
        SET status = 'declined', by_player_text = ?, resolved_at = ?
        WHERE id = ?
        """,
        (p.get("by_player", ""), event["sim_time"], p["proposal_id"]),
    )


def _apply_proposal_cancelled(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        """
        UPDATE proposals
        SET status = 'cancelled', resolved_at = ?
        WHERE id = ? AND status = 'pending'
        """,
        (event["sim_time"], p["proposal_id"]),
    )


def _apply_trace_added(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        """
        INSERT OR REPLACE INTO traces (
            id, situation_id, place_id, person_id, channel, visibility,
            title, summary, reveals_fact_id, min_trust, created_at, created_event_seq
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            p["trace_id"],
            p.get("situation_id"),
            p.get("place_id"),
            p.get("person_id"),
            p.get("channel", "notice"),
            p.get("visibility", "public"),
            p.get("title", "Notice"),
            p["summary"],
            p.get("reveals_fact_id"),
            int(p.get("min_trust", 0)),
            event["sim_time"],
            event["seq"],
        ),
    )
    if p.get("increment_counter", False):
        cur = int(get_meta(conn, "next_trace_num", "1") or "1")
        _set_meta(conn, "next_trace_num", str(cur + 1))


# ---------- Navigation, open hours, and schedule computation ----------

def shortest_path(
    conn: sqlite3.Connection,
    from_place_id: str,
    to_place_id: str,
) -> tuple[int, list[str]] | None:
    """Compute shortest travel time in minutes and path between two places."""
    if from_place_id == to_place_id:
        return 0, [from_place_id]
    rows = conn.execute(
        "SELECT from_place_id, to_place_id, travel_minutes FROM routes"
    ).fetchall()
    adj: dict[str, list[tuple[str, int]]] = {}
    for r in rows:
        adj.setdefault(r["from_place_id"], []).append((r["to_place_id"], int(r["travel_minutes"])))

    pq: list[tuple[int, str, list[str]]] = [(0, from_place_id, [from_place_id])]
    best: dict[str, int] = {from_place_id: 0}
    while pq:
        dist, node, path = heapq.heappop(pq)
        if node == to_place_id:
            return dist, path
        if dist > best.get(node, 10**9):
            continue
        for nxt, weight in sorted(adj.get(node, [])):
            nd = dist + weight
            if nd < best.get(nxt, 10**9):
                best[nxt] = nd
                heapq.heappush(pq, (nd, nxt, path + [nxt]))
    return None


def format_open_hours(open_hours_json: str | None) -> str:
    """Format open_hours_json into a concise human-readable string."""
    if not open_hours_json:
        return "24h"
    oh = json.loads(open_hours_json) if isinstance(open_hours_json, str) else open_hours_json
    if oh is None:
        return "24h"
    if isinstance(oh, str):
        return oh
    if isinstance(oh, dict):
        frm = oh.get("from", oh.get("open", "00:00"))
        to = oh.get("to", oh.get("close", "24:00"))
        days = oh.get("days")
        if days and isinstance(days, list) and len(days) < 7:
            return f"{','.join(days)} {frm}-{to}"
        return f"{frm}-{to}"
    if isinstance(oh, list) and len(oh) == 2:
        return f"{oh[0]}-{oh[1]}"
    return "24h"


def is_place_open(place_row: sqlite3.Row | dict[str, Any], sim_time: str) -> tuple[bool, str]:
    """Evaluate place open_hours against sim_time."""
    raw = place_row["open_hours_json"]
    if not raw:
        return True, ""
    oh = json.loads(raw) if isinstance(raw, str) else raw
    if oh is None:
        return True, ""
    if isinstance(oh, str):
        text = oh.strip().lower()
        if text in ("24/7", "24h", "always", "00:00-24:00", "all"):
            return True, ""
        if "-" in text:
            left, right = text.split("-", 1)
            start_m = parse_time_of_day_minutes(left)
            end_m = parse_time_of_day_minutes(right)
            _, cur_m = weekday_and_minutes(sim_time)
            if is_minute_in_range(cur_m, start_m, end_m):
                return True, ""
            return False, f"{place_row['name']} is closed (open {oh})"
        return True, ""
    if isinstance(oh, dict):
        if "days" in oh:
            wd, _ = weekday_and_minutes(sim_time)
            if wd not in parse_days_spec(oh["days"]):
                return False, f"{place_row['name']} is closed today"
        start_val = oh.get("from", oh.get("open"))
        end_val = oh.get("to", oh.get("close"))
        if start_val is not None and end_val is not None:
            start_m = parse_time_of_day_minutes(start_val)
            end_m = parse_time_of_day_minutes(end_val)
            _, cur_m = weekday_and_minutes(sim_time)
            if not is_minute_in_range(cur_m, start_m, end_m):
                return False, f"{place_row['name']} is closed at this hour (open {start_val}-{end_val})"
        return True, ""
    if isinstance(oh, list) and len(oh) == 2:
        start_m = parse_time_of_day_minutes(oh[0])
        end_m = parse_time_of_day_minutes(oh[1])
        _, cur_m = weekday_and_minutes(sim_time)
        if is_minute_in_range(cur_m, start_m, end_m):
            return True, ""
        return False, f"{place_row['name']} is closed at this hour"
    return True, ""


def scheduled_location_at(
    conn: sqlite3.Connection,
    person_id: str,
    sim_time: str,
) -> tuple[str, str]:
    """Return (location_id, activity) prescribed by a person's routine schedule at sim_time."""
    person = conn.execute(
        "SELECT home_place_id, override_location_id, override_activity, override_until FROM people WHERE id = ?",
        (person_id,),
    ).fetchone()
    if person is None:
        raise ValueError(f"Unknown person: {person_id}")
    if person["override_location_id"] and (
        person["override_until"] is None or sim_time < person["override_until"]
    ):
        return person["override_location_id"], person["override_activity"] or "occupied"

    wd, cur_m = weekday_and_minutes(sim_time)
    slots = conn.execute(
        "SELECT days_json, from_minute, to_minute, location_id, activity FROM schedules WHERE person_id = ? ORDER BY id ASC",
        (person_id,),
    ).fetchall()
    for slot in slots:
        days = set(json.loads(slot["days_json"]))
        if wd in days and is_minute_in_range(cur_m, int(slot["from_minute"]), int(slot["to_minute"])):
            return slot["location_id"], slot["activity"]
    return person["home_place_id"], "at_home"


def effective_person_location(
    conn: sqlite3.Connection,
    person_row: sqlite3.Row | dict[str, Any],
    sim_time: str | None = None,
) -> tuple[str, str]:
    """Compute a person's current (location_id, activity) without logging routine schedule churn.

    Precedence:
    1. Player, non-alive, or currently aboard an underway ship -> stored (location_id, activity).
    2. Active off-schedule override (override_until is None or sim_time < override_until) -> override.
    3. Routine weekly schedule slots (if any exist for this person) -> computed from schedule at sim_time.
    4. Unscheduled NPC -> stored (location_id, activity).
    """
    if (
        person_row["is_player"]
        or person_row["status"] != "alive"
        or person_row["ship_id"] is not None
    ):
        return str(person_row["location_id"]), str(person_row["activity"])

    now = sim_time or get_meta(conn, "current_time") or ""
    if person_row["override_location_id"] and (
        person_row["override_until"] is None or (now and now < person_row["override_until"])
    ):
        return str(person_row["override_location_id"]), str(person_row["override_activity"] or "occupied")

    if now:
        slots = conn.execute(
            "SELECT days_json, from_minute, to_minute, location_id, activity FROM schedules WHERE person_id = ? ORDER BY id ASC",
            (person_row["id"],),
        ).fetchall()
        if slots:
            wd, cur_m = weekday_and_minutes(now)
            for slot in slots:
                days = set(json.loads(slot["days_json"]))
                if wd in days and is_minute_in_range(cur_m, int(slot["from_minute"]), int(slot["to_minute"])):
                    return str(slot["location_id"]), str(slot["activity"])
            return str(person_row["home_place_id"]), "at_home"

    return str(person_row["location_id"]), str(person_row["activity"])


def effective_person_seen_as(
    conn: sqlite3.Connection,
    person_row: sqlite3.Row | dict[str, Any],
    sim_time: str | None = None,
) -> str:
    """Compute what a stranger onlooker sees a person doing, NEVER falling back to private activity.

    Uses the active schedule entry's `seen_as` when present; otherwise falls back to the
    person's job (at their workplace, without ship names) or a neutral phrase.
    """
    if person_row["status"] != "alive":
        return "deceased" if person_row["status"] == "dead" else str(person_row["status"])
    if person_row["ship_id"] is not None:
        return "aboard ship"

    now = sim_time or get_meta(conn, "current_time") or ""
    loc, _ = effective_person_location(conn, person_row, now)

    has_override = bool(
        person_row["override_location_id"]
        and (person_row["override_until"] is None or (now and now < person_row["override_until"]))
    )
    if not person_row["is_player"] and not has_override and now:
        slots = conn.execute(
            "SELECT days_json, from_minute, to_minute, location_id, seen_as FROM schedules WHERE person_id = ? ORDER BY id ASC",
            (person_row["id"],),
        ).fetchall()
        if slots:
            wd, cur_m = weekday_and_minutes(now)
            for slot in slots:
                days = set(json.loads(slot["days_json"]))
                if wd in days and is_minute_in_range(cur_m, int(slot["from_minute"]), int(slot["to_minute"])):
                    if slot["seen_as"]:
                        return str(slot["seen_as"])
                    break

    job_title = (person_row["job_title"] or "").strip()
    if job_title and loc == person_row["job_place_id"]:
        role_part = job_title.split(",", 1)[0].strip().lower()
        if role_part:
            return f"at work ({role_part})"
    return "around here"


def people_at_place(
    conn: sqlite3.Connection,
    place_id: str,
    sim_time: str | None = None,
    *,
    exclude_id: str | None = None,
) -> list[tuple[sqlite3.Row, str, str]]:
    """Return alive people effectively present at place_id at sim_time as (row, location_id, activity)."""
    now = sim_time or get_meta(conn, "current_time") or ""
    rows = conn.execute(
        "SELECT * FROM people WHERE status = 'alive' ORDER BY id ASC"
    ).fetchall()
    result: list[tuple[sqlite3.Row, str, str]] = []
    for r in rows:
        if exclude_id is not None and r["id"] == exclude_id:
            continue
        loc, act = effective_person_location(conn, r, now)
        if loc == place_id:
            result.append((r, loc, act))
    return result


def next_schedule_transition(
    conn: sqlite3.Connection,
    person_id: str,
    after_time: str,
) -> tuple[str, str, str] | None:
    """Compute the earliest timestamp > after_time where person's scheduled (location, activity) changes."""
    person = conn.execute(
        "SELECT status, ship_id, is_player, home_place_id, override_location_id, override_until FROM people WHERE id = ?",
        (person_id,),
    ).fetchone()
    if person is None or person["status"] != "alive" or person["ship_id"] is not None or person["is_player"]:
        return None

    slots = conn.execute(
        "SELECT days_json, from_minute, to_minute, location_id, activity FROM schedules WHERE person_id = ? ORDER BY id ASC",
        (person_id,),
    ).fetchall()

    dt_after = parse_sim_time(after_time)
    day0 = dt_after.replace(hour=0, minute=0, second=0, microsecond=0)
    candidates: set[str] = set()

    if person["override_until"] and person["override_until"] > after_time:
        candidates.add(person["override_until"])

    if slots:
        for day_offset in range(0, 8):
            base_day = day0 + timedelta(days=day_offset)
            wd = base_day.weekday()
            for slot in slots:
                days = set(json.loads(slot["days_json"]))
                if wd not in days:
                    continue
                for minute_mark in (int(slot["from_minute"]), int(slot["to_minute"])):
                    ts = format_sim_time(base_day + timedelta(minutes=minute_mark))
                    if ts > after_time:
                        candidates.add(ts)

    if not candidates:
        return None

    cur_loc, cur_act = scheduled_location_at(conn, person_id, after_time)
    for ts in sorted(candidates):
        new_loc, new_act = scheduled_location_at(conn, person_id, ts)
        if (new_loc, new_act) != (cur_loc, cur_act):
            return ts, new_loc, new_act
    return None
