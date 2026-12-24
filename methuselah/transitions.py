"""Unified person and ship state transitions (Twelfth additions, Part 1).

Every person life-state, boarding, disembarking, workplace-departure, and player-switch
transition, and every ship departure, arrival, grounding, loss, and crew-membership change,
passes through one function in this module. No other module changes a person's life state,
ship assignment, or crew membership.

Each transition explicitly accounts for every attached claim category:
  1. shifts (delegated to `methuselah.time_flow.on_person_*_shifts`)
  2. berths and crew lists
  3. bunk / lodging (delegated to `methuselah.lodging.on_person_*_lodging`)
  4. appointments (named hooks for `cold-iced-tea/acceptance-tests`)
  5. promises (named hooks for `cold-iced-tea/acceptance-tests`)
  6. contracts
  7. debts
  8. receivables
  9. holds
  10. offers (unsigned contracts and pending proposals)
  11. pending due events
  12. situation roles

Public person transitions:
  - person_dies
  - person_goes_missing
  - person_boards_ship
  - person_disembarks_ship
  - person_leaves_workplace
  - person_becomes_player

Public crew & berth transitions:
  - add_ship_crew
  - remove_ship_crew
  - book_ship_berth
  - release_ship_berth

Public ship transitions:
  - ship_departs
  - ship_arrives
  - ship_grounds
  - ship_is_lost

Voyage queue handlers (thin dispatchers over ship transitions):
  - schedule_voyage_return
  - handle_voyage_depart
  - handle_carrier_depart
  - handle_carrier_arrive
  - handle_voyage_outcome
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from methuselah.clock import (
    add_duration,
    add_duration_spec,
    deterministic_float,
    format_sim_time,
    parse_duration_seconds,
    parse_sim_time,
    seconds_between,
)
from methuselah.events import EventLog
from methuselah.gateways import dispatch_open_things, pay_or_charge
from methuselah.ledger import account_balance
from methuselah.lodging import (
    default_opening_lodging,
    on_person_becomes_player_lodging,
    on_person_boards_ship_lodging,
    on_person_dies_lodging,
    on_person_disembarks_ship_lodging,
    schedule_initial_bunk_tick,
)
from methuselah.obligations import (
    breach_ship_loss_contracts,
    cancel_contract_now,
    cancel_offered_ship_contracts,
    check_berth_conflict,
    create_obligation,
    extinguish_self_owed_obligations_and_debts,
    finalize_estate_if_closed,
    pay_obligation,
    resolve_receivable_destination,
    settle_dead_credit_line,
    settle_voyage_arrival,
)
from methuselah.operations import RefusalError, ensure_account
from methuselah.refs import person_ref_token
from methuselah.queue import (
    PRIORITY_CONTRACT,
    PRIORITY_PRESSURE,
    PRIORITY_SHIP,
    cancel_due_event,
    cancel_pending_by_prefix,
    schedule_due_event,
)
from methuselah.time_flow import (
    on_person_boards_ship_shifts,
    on_person_dies_shifts,
    on_person_leaves_workplace_shifts,
)
from methuselah.courses import on_person_dies_courses
from methuselah.details_and_requests import close_person_threads_on_unavailable
from methuselah.skills import (
    apply_apprentice_heir_inheritance,
    on_person_dies_skills_and_apprenticeships,
)
from methuselah.world import effective_person_location, get_meta


# =====================================================================
# Named hooks for appointment & promise claim handlers
# (Owned by branch cold-iced-tea/acceptance-tests; plug handlers here.)
# =====================================================================


def on_person_dies_appointments_and_promises(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    sim_time: str,
    reason: str = "person_died",
) -> None:
    """Release pending appointments, open promises, and situation cast visits on death/missing."""
    from methuselah.improvise import release_appointments_and_promises_for_person

    transition = "died" if reason == "person_died" else "missing"
    person_tok = person_ref_token(person_id)

    # Record a public notice for any living inviter whose scheduled guest just died/went missing.
    appt_rows = conn.execute(
        """
        SELECT payload_json FROM due_events
        WHERE status = 'pending' AND kind = 'appointment_visit_start'
        ORDER BY due_time ASC, priority ASC, id ASC
        """
    ).fetchall()
    for row in appt_rows:
        try:
            payload = json.loads(row["payload_json"] or "{}")
        except (ValueError, TypeError):
            continue
        if str(payload.get("person_id") or "") != person_id:
            continue
        inviter_id = str(payload.get("player_id") or "")
        if not inviter_id or inviter_id == person_id:
            continue
        inviter = conn.execute("SELECT status FROM people WHERE id = ?", (inviter_id,)).fetchone()
        if inviter is None or inviter["status"] != "alive":
            continue
        place_id = str(payload.get("place_id") or "")
        place_name = str(payload.get("place_name") or place_id)
        prom_id = str(payload.get("appointment_id") or "")
        verb = "died" if transition == "died" else "went missing"
        note_text = f"{person_tok} {verb} before the scheduled meeting at {place_name}."
        event_log.append(
            sim_time=sim_time,
            event_type="notice_observed",
            actor_id=inviter_id,
            location_id=place_id,
            visibility="public",
            payload={"text": note_text, "appointment_id": prom_id},
        )

    release_appointments_and_promises_for_person(
        conn,
        event_log,
        person_id=person_id,
        transition=transition,
        sim_time=sim_time,
        reason=(
            f"{person_tok} died before the scheduled meeting."
            if transition == "died"
            else f"{person_tok} went missing before the scheduled meeting."
        ),
    )

    visit_rows = conn.execute(
        """
        SELECT id, payload_json
        FROM due_events
        WHERE status = 'pending' AND kind IN ('situation_visit_start', 'situation_visit_end')
        ORDER BY due_time ASC, priority ASC, id ASC
        """
    ).fetchall()
    for row in visit_rows:
        try:
            payload = json.loads(row["payload_json"] or "{}")
        except (ValueError, TypeError):
            continue
        if str(payload.get("person_id") or "") == person_id:
            cancel_due_event(event_log, sim_time=sim_time, due_id=row["id"], reason=reason)


def on_person_boards_ship_appointments_and_promises(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    ship_id: str,
    sim_time: str,
) -> None:
    """Release pending station appointments when person_id boards a ship."""
    from methuselah.improvise import release_appointments_and_promises_for_person

    _ = ship_id
    release_appointments_and_promises_for_person(
        conn,
        event_log,
        person_id=person_id,
        transition="boarded",
        sim_time=sim_time,
    )


def on_person_leaves_workplace_appointments_and_promises(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    new_place_id: str,
    sim_time: str,
) -> None:
    """Hook: walking out of a shift workplace leaves future station appointments intact."""
    _ = (conn, event_log, person_id, new_place_id, sim_time)


def on_person_becomes_player_appointments_and_promises(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    previous_player_id: str | None,
    sim_time: str,
) -> None:
    """Cancel NPC-autopilot appointments where the new player was the invited guest."""
    from methuselah.improvise import release_appointments_and_promises_for_person

    _ = previous_player_id
    release_appointments_and_promises_for_person(
        conn,
        event_log,
        person_id=person_id,
        transition="became_player",
        sim_time=sim_time,
    )


# =====================================================================
# Internal claim-cleanup helpers shared across transitions
# =====================================================================


def _close_employer_jobs_for_departed_employer(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    employer_row: sqlite3.Row,
    reason: str,
) -> None:
    """Close open/active jobs offered by a deceased or missing employer and post earned shift wages."""
    person_id = str(employer_row["id"])
    person_name = str(employer_row["name"])
    employer_jobs = conn.execute(
        "SELECT * FROM jobs WHERE employer_id = ? AND status IN ('open', 'active') ORDER BY created_event_seq ASC",
        (person_id,),
    ).fetchall()
    for ej in employer_jobs:
        jid = ej["id"]
        if ej["job_kind"] == "berth" and ej["status"] == "active" and ej["subject_id"]:
            sh_row = conn.execute("SELECT status FROM ships WHERE id = ?", (ej["subject_id"],)).fetchone()
            if sh_row is not None and sh_row["status"] in ("departed", "in_transit", "underway"):
                # Ship is already underway; berth wages are settled from ship cargo proceeds on return.
                continue
        cancel_pending_by_prefix(
            conn, event_log, sim_time=sim_time, prefix=f"job:{jid}:shift:", reason=reason
        )
        for jprop in conn.execute(
            "SELECT id, params_json FROM proposals WHERE action_type = 'job_take' AND status = 'pending' ORDER BY created_event_seq ASC"
        ).fetchall():
            try:
                jp = json.loads(jprop["params_json"] or "{}")
            except json.JSONDecodeError:
                jp = {}
            if jp.get("job_id") == jid:
                event_log.append(
                    sim_time=sim_time,
                    event_type="proposal_cancelled",
                    actor_id="system",
                    visibility="system",
                    payload={"proposal_id": jprop["id"], "reason": reason},
                )

        if ej["status"] == "active" and ej["holder_id"]:
            worker_id = str(ej["holder_id"])
            if ej["job_kind"] == "berth" and ej["subject_id"]:
                release_ship_berth(
                    conn,
                    event_log,
                    sim_time=sim_time,
                    job_id=jid,
                    person_id=worker_id,
                    reason=reason,
                    location_id=ej["location_id"],
                )
            else:
                worker = conn.execute("SELECT * FROM people WHERE id = ?", (worker_id,)).fetchone()
                if (
                    worker is not None
                    and worker["status"] == "alive"
                    and ej["job_kind"] == "shift"
                    and int(ej["pay"]) > 0
                    and int(ej["duration_hours"]) > 0
                ):
                    taken_row = conn.execute(
                        """
                        SELECT seq, sim_time FROM events
                        WHERE event_type = 'job_taken' AND actor_id = ?
                          AND json_extract(payload_json, '$.job_id') = ?
                        ORDER BY seq DESC LIMIT 1
                        """,
                        (worker_id, jid),
                    ).fetchone()
                    elapsed_min = 0
                    if taken_row is not None:
                        w_loc, _ = effective_person_location(conn, worker, sim_time)
                        left_row = conn.execute(
                            """
                            SELECT 1 FROM events
                            WHERE seq > ? AND event_type = 'person_moved' AND actor_id = ?
                              AND COALESCE(location_id, '') != ?
                            LIMIT 1
                            """,
                            (int(taken_row["seq"]), worker_id, str(ej["location_id"])),
                        ).fetchone()
                        if left_row is None and w_loc == str(ej["location_id"]):
                            elapsed_min = max(0, int(seconds_between(str(taken_row["sim_time"]), sim_time) // 60))
                    total_min = int(ej["duration_hours"]) * 60
                    earned_min = min(total_min, max(int(ej["minutes_worked"] or 0), elapsed_min))
                    if earned_min > 0:
                        earned_pay = int(round(int(ej["pay"]) * earned_min / total_min))
                        if earned_pay > 0:
                            create_obligation(
                                conn,
                                event_log,
                                sim_time=sim_time,
                                obligation_id=f"obl:shift-earned:{jid}:{worker_id}:{sim_time}",
                                kind="shift_wage",
                                payer_id=person_id,
                                payee_id=worker_id,
                                amount=earned_pay,
                                due_kind="immediate",
                                job_id=jid,
                                reason=f"Earned wages ({earned_min}m) for {ej['title']} before employer's departure",
                            )
                event_log.append(
                    sim_time=sim_time,
                    event_type="person_job_changed",
                    actor_id=worker_id,
                    location_id=ej["location_id"],
                    visibility="public",
                    payload={"person_id": worker_id, "title": None, "place_id": None, "pay": 0},
                )

        note_verb = "died" if reason == "employer_died" else "went missing"
        event_log.append(
            sim_time=sim_time,
            event_type="job_ended",
            actor_id="system",
            location_id=ej["location_id"],
            visibility="public",
            payload={
                "job_id": jid,
                "status": "closed",
                "reason": reason,
                "outcome_note": f"Closed after {person_ref_token(person_id)} {note_verb}.",
            },
        )


def _remove_person_from_all_ship_crews(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    person_id: str,
    reason: str,
) -> None:
    """Ensure person_id is not listed in any ship's crew_ids_json."""
    for sh in conn.execute("SELECT id, crew_ids_json FROM ships ORDER BY id ASC").fetchall():
        crew = json.loads(sh["crew_ids_json"] or "[]")
        if person_id in crew:
            remove_ship_crew(
                conn,
                event_log,
                sim_time=sim_time,
                ship_id=str(sh["id"]),
                person_id=person_id,
                actor_id="system",
                reason=reason,
            )


def _cancel_pending_ship_events(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    ship_id: str,
    reason: str = "ship_lost",
) -> None:
    """Cancel ALL pending due events for ship_id (haulers, scheduled carriers, and scheduled effects)."""
    rows = conn.execute(
        """
        SELECT id, kind, payload_json
        FROM due_events
        WHERE status = 'pending'
          AND kind IN (
              'voyage_outcome',
              'ship_carrier_depart',
              'ship_carrier_arrive',
              'ship_voyage_depart',
              'ship_voyage_arrive',
              'ship_independent_depart',
              'ship_independent_arrive',
              'scheduled_effects'
          )
        ORDER BY due_time ASC, priority ASC, id ASC
        """
    ).fetchall()
    for row in rows:
        try:
            payload = json.loads(row["payload_json"])
        except json.JSONDecodeError:
            continue
        kind = row["kind"]
        if kind != "scheduled_effects":
            if payload.get("ship_id") == ship_id:
                cancel_due_event(event_log, sim_time=sim_time, due_id=row["id"], reason=reason)
        else:
            bindings = payload.get("bindings") or {}
            should_cancel = False
            for eff in payload.get("effects", []):
                et = str(eff.get("type") or eff.get("op") or "").lower().replace("-", "_")
                if et in ("ship_status", "ship_arrives", "arrive_ship", "ship_departs", "depart_ship"):
                    raw_ship = eff.get("ship")
                    target_ship = raw_ship
                    if isinstance(raw_ship, str) and raw_ship.startswith("$"):
                        b = bindings.get(raw_ship[1:])
                        target_ship = b["id"] if isinstance(b, dict) else b
                    if target_ship == ship_id and eff.get("status", "arrived") != "lost":
                        should_cancel = True
                        break
            if should_cancel:
                cancel_due_event(event_log, sim_time=sim_time, due_id=row["id"], reason=reason)


# =====================================================================
# Crew membership & single-slot berth transitions
# =====================================================================


def add_ship_crew(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    ship_id: str,
    person_id: str,
    actor_id: str | None = None,
) -> None:
    """Add a living person to a ship's crew roster after checking exclusivity."""
    row = conn.execute("SELECT status, crew_ids_json FROM ships WHERE id = ?", (ship_id,)).fetchone()
    if row is None:
        raise RefusalError(f"Unknown ship: {ship_id}")
    if row["status"] in ("lost", "grounded"):
        raise RefusalError(f"Cannot assign crew to {row['status']} ship '{ship_id}'")
    check_berth_conflict(conn, ship_id, person_id)
    crew = json.loads(row["crew_ids_json"] or "[]")
    if person_id in crew:
        return
    event_log.append(
        sim_time=sim_time,
        event_type="ship_crew_added",
        actor_id=actor_id or person_id,
        visibility="public",
        payload={"ship_id": ship_id, "person_id": person_id},
    )


def remove_ship_crew(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    ship_id: str,
    person_id: str,
    actor_id: str = "system",
    reason: str = "crew_removed",
) -> None:
    """Remove a person from a ship's crew roster (sole writer of `ship_crew_removed`)."""
    row = conn.execute("SELECT crew_ids_json FROM ships WHERE id = ?", (ship_id,)).fetchone()
    if row is None:
        return
    crew = json.loads(row["crew_ids_json"] or "[]")
    p_row = conn.execute("SELECT ship_id FROM people WHERE id = ?", (person_id,)).fetchone()
    if person_id not in crew and (p_row is None or p_row["ship_id"] != ship_id):
        return
    event_log.append(
        sim_time=sim_time,
        event_type="ship_crew_removed",
        actor_id=actor_id,
        visibility="public",
        payload={"ship_id": ship_id, "person_id": person_id, "reason": reason},
    )


def book_ship_berth(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    ship_id: str,
    person_id: str,
    job_id: str | None = None,
    contract_id: str | None = None,
    pay: int | None = None,
    location_id: str | None = None,
    update_person_job: bool = True,
) -> dict[str, Any]:
    """Reserve a single ship berth slot for person_id across both `job take` and NPC/situation paths."""
    person = conn.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone()
    if person is None or person["status"] != "alive":
        raise RefusalError(f"{person_id} is not alive and cannot book a berth")
    ship = conn.execute("SELECT * FROM ships WHERE id = ?", (ship_id,)).fetchone()
    if ship is None:
        raise RefusalError(f"Unknown ship: {ship_id}")
    if ship["status"] not in ("berthed", "docked"):
        raise RefusalError(f"{ship['name']} is not berthed and cannot take new hands (status: {ship['status']})")
    check_berth_conflict(conn, ship_id, person_id)

    berth_job: sqlite3.Row | None = None
    if job_id is not None:
        berth_job = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if berth_job is None:
            raise RefusalError(f"Unknown berth job: {job_id}")
        if berth_job["status"] != "open" and berth_job["holder_id"] != person_id:
            raise RefusalError(f"Berth '{job_id}' is already filled or closed")
    else:
        all_ship_berths = conn.execute(
            "SELECT * FROM jobs WHERE job_kind = 'berth' AND subject_id = ? ORDER BY created_event_seq ASC",
            (ship_id,),
        ).fetchall()
        if all_ship_berths:
            berth_job = next((j for j in all_ship_berths if j["holder_id"] == person_id and j["status"] == "active"), None)
            if berth_job is None:
                berth_job = next((j for j in all_ship_berths if j["status"] == "open"), None)
            if berth_job is None:
                raise RefusalError(f"All open berths on {ship['name']} are already filled")

    actual_job_id = berth_job["id"] if berth_job is not None else None
    wage = int(berth_job["pay"]) if berth_job is not None else int(pay or 0)
    berth_place = location_id or (berth_job["location_id"] if berth_job is not None else ship["berth_place_id"])
    job_title = berth_job["title"] if berth_job is not None else f"General hand, {ship['name']}"

    if berth_job is not None and berth_job["status"] == "open":
        event_log.append(
            sim_time=sim_time,
            event_type="job_taken",
            actor_id=person_id,
            location_id=berth_place,
            visibility="public",
            payload={"job_id": actual_job_id, "person_id": person_id},
        )

    add_ship_crew(
        conn,
        event_log,
        sim_time=sim_time,
        ship_id=ship_id,
        person_id=person_id,
        actor_id=person_id,
    )

    if update_person_job:
        event_log.append(
            sim_time=sim_time,
            event_type="person_job_changed",
            actor_id=person_id,
            location_id=berth_place,
            visibility="public",
            payload={
                "person_id": person_id,
                "title": job_title,
                "place_id": berth_place,
                "pay": wage,
            },
        )

    if wage > 0:
        linked_cid = contract_id
        if not linked_cid:
            c_match = conn.execute(
                """
                SELECT id, parties_json FROM contracts
                WHERE (contingent_on_ship_id = ? OR subject_id = ?)
                  AND status IN ('signed', 'active')
                  AND id LIKE '%berth%'
                ORDER BY created_event_seq DESC
                """,
                (ship_id, ship_id),
            ).fetchall()
            for cm in c_match:
                if person_id in json.loads(cm["parties_json"] or "[]"):
                    linked_cid = str(cm["id"])
                    break
        obl_id = f"obl:berth:{actual_job_id or ship_id}:{person_id}"
        existing_b = conn.execute(
            """
            SELECT id FROM obligations
            WHERE kind = 'berth_wage' AND due_ship_id = ? AND payee_id = ? AND status = 'open'
            LIMIT 1
            """,
            (ship_id, person_id),
        ).fetchone()
        if existing_b is None:
            create_obligation(
                conn,
                event_log,
                sim_time=sim_time,
                obligation_id=obl_id,
                kind="berth_wage",
                payer_id=ship_id,
                payee_id=person_id,
                amount=wage,
                due_kind="ship_return",
                due_ship_id=ship_id,
                contract_id=linked_cid,
                job_id=actual_job_id,
                reason=f"Voyage berth wages for {job_title}",
            )
        elif actual_job_id or linked_cid:
            event_log.append(
                sim_time=sim_time,
                event_type="obligation_relinked",
                actor_id="system",
                visibility="system",
                payload={"obligation_id": existing_b["id"], "contract_id": linked_cid, "job_id": actual_job_id},
            )

    # Schedule departure for independent ships whose advertised berth was just booked (Finding 7).
    _schedule_independent_ship_departure_if_needed(
        conn,
        event_log,
        ship=ship,
        berth_job=berth_job,
        sim_time=sim_time,
    )

    return {
        "ship_id": ship_id,
        "job_id": actual_job_id,
        "person_id": person_id,
        "pay": wage,
        "title": job_title,
    }


def _ship_has_pending_departure(conn: sqlite3.Connection, ship_id: str) -> bool:
    """Return True if `ship_id` already has any pending departure on the due-event queue."""
    rows = conn.execute(
        """
        SELECT kind, payload_json FROM due_events
        WHERE status = 'pending'
          AND kind IN (
              'ship_carrier_depart',
              'ship_voyage_depart',
              'ship_independent_depart',
              'scheduled_effects',
              'situation_pressure'
          )
        """
    ).fetchall()
    for r in rows:
        try:
            p = json.loads(r["payload_json"] or "{}")
        except (ValueError, TypeError):
            continue
        k = str(r["kind"])
        if k in ("ship_carrier_depart", "ship_voyage_depart", "ship_independent_depart"):
            if str(p.get("ship_id") or "") == ship_id:
                return True
        elif k == "scheduled_effects":
            bindings = p.get("bindings") or {}
            for eff in p.get("effects") or []:
                et = str(eff.get("type") or eff.get("op") or "").lower().replace("-", "_")
                if et in ("ship_departs", "depart_ship") or (et == "ship_status" and eff.get("status") == "departed"):
                    raw_s = eff.get("ship")
                    ts = raw_s
                    if isinstance(raw_s, str) and raw_s.startswith("$"):
                        b = bindings.get(raw_s[1:])
                        ts = b["id"] if isinstance(b, dict) else b
                    if str(ts or "") == ship_id:
                        return True
        elif k == "situation_pressure":
            sid = str(p.get("situation_id") or "")
            if not sid:
                continue
            srow = conn.execute("SELECT template_id, bindings_json, resolved FROM situations WHERE id = ?", (sid,)).fetchone()
            if srow is not None and not srow["resolved"] and str(srow["template_id"]) == "leaking-cargo-seal":
                try:
                    sb = json.loads(srow["bindings_json"] or "{}")
                except (ValueError, TypeError):
                    continue
                bound_ship = sb.get("ship")
                bound_sid = bound_ship.get("id") if isinstance(bound_ship, dict) else bound_ship
                if str(bound_sid or "") == ship_id:
                    return True
    return False


def _schedule_independent_ship_departure_if_needed(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    ship: sqlite3.Row,
    berth_job: sqlite3.Row | None,
    sim_time: str,
) -> str | None:
    """Schedule a real departure & return for an independent ship when its advertised berth is booked."""
    ship_id = str(ship["id"])
    if str(ship["ship_kind"] or "") != "independent":
        return None
    if str(ship["status"] or "") not in ("berthed", "docked"):
        return None
    if _ship_has_pending_departure(conn, ship_id):
        return None

    try:
        dep_cond = json.loads(ship["departure_conditions_json"] or "{}")
    except (ValueError, TypeError):
        dep_cond = {}

    voyage_hours = int(ship["voyage_hours"] or 0)
    if voyage_hours <= 0 and berth_job is not None and int(berth_job["duration_hours"] or 0) >= 24:
        voyage_hours = int(berth_job["duration_hours"])
    if voyage_hours <= 0 and dep_cond.get("voyage_duration"):
        voyage_hours = max(24, parse_duration_seconds(str(dep_cond["voyage_duration"])) // 3600)
    if voyage_hours <= 0:
        # Check berth metadata from ship's route string (e.g. "6 weeks", "3 weeks") as fallback
        route_s = str(ship["destination"] or "")
        import re as _re
        m_w = _re.search(r"(\d+)\s*weeks?", route_s, _re.IGNORECASE)
        if m_w:
            voyage_hours = int(m_w.group(1)) * 7 * 24
        else:
            voyage_hours = 336

    dep_time: str | None = None
    raw_target = dep_cond.get("target_departure")
    if raw_target:
        try:
            cand = format_sim_time(parse_sim_time(str(raw_target)))
            if cand >= add_duration(sim_time, hours=2):
                dep_time = cand
        except Exception:
            dep_time = None
    if not dep_time:
        dep_time = add_duration(sim_time, hours=24)

    due_id = f"ship:{ship_id}:independent_depart:{dep_time}"
    existing = conn.execute("SELECT 1 FROM due_events WHERE id = ? AND status = 'pending'", (due_id,)).fetchone()
    if existing is not None:
        return dep_time
    schedule_due_event(
        event_log,
        sim_time=sim_time,
        due_id=due_id,
        due_time=dep_time,
        priority=PRIORITY_SHIP,
        kind="ship_independent_depart",
        payload={"ship_id": ship_id, "voyage_hours": voyage_hours},
    )
    return dep_time


def release_ship_berth(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    job_id: str,
    person_id: str,
    reason: str = "quit",
    location_id: str | None = None,
) -> None:
    """Release a booked berth before departure, removing crew membership and cancelling open berth wages."""
    job = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if job is None:
        raise RefusalError(f"Unknown job: {job_id}")
    ship_id = job["subject_id"]
    person = conn.execute("SELECT ship_id FROM people WHERE id = ?", (person_id,)).fetchone()
    if ship_id and person is not None and person["ship_id"] == ship_id:
        raise RefusalError("You cannot quit a berth while already underway aboard ship")

    ship = conn.execute("SELECT status FROM ships WHERE id = ?", (ship_id,)).fetchone() if ship_id else None
    new_job_status = "open" if (ship is None or ship["status"] in ("berthed", "docked")) else "ended"

    event_log.append(
        sim_time=sim_time,
        event_type="job_ended",
        actor_id=person_id,
        location_id=location_id,
        visibility="public",
        payload={"job_id": job_id, "status": new_job_status, "reason": reason},
    )
    if ship_id:
        remove_ship_crew(
            conn,
            event_log,
            sim_time=sim_time,
            ship_id=str(ship_id),
            person_id=person_id,
            actor_id=person_id,
            reason=reason,
        )
        for o in conn.execute(
            """
            SELECT id FROM obligations
            WHERE kind = 'berth_wage' AND due_ship_id = ? AND payee_id = ? AND status = 'open'
            """,
            (ship_id, person_id),
        ).fetchall():
            event_log.append(
                sim_time=sim_time,
                event_type="obligation_status_changed",
                actor_id="system",
                visibility="system",
                payload={"obligation_id": o["id"], "status": "cancelled", "reason": reason},
            )
        # If no active berth holders remain on this independent ship, cancel its berth-triggered departure.
        rem_holders = conn.execute(
            "SELECT 1 FROM jobs WHERE job_kind = 'berth' AND subject_id = ? AND status = 'active' LIMIT 1",
            (ship_id,),
        ).fetchone()
        if rem_holders is None:
            cancel_pending_by_prefix(
                conn,
                event_log,
                sim_time=sim_time,
                prefix=f"ship:{ship_id}:independent_depart:",
                reason="berth_released",
            )
    event_log.append(
        sim_time=sim_time,
        event_type="person_job_changed",
        actor_id=person_id,
        visibility="public",
        payload={"person_id": person_id, "title": None, "place_id": None, "pay": 0},
    )


# =====================================================================
# Person transitions (6)
# =====================================================================


def person_leaves_workplace(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    new_place_id: str,
    sim_time: str,
    reason: str = "left_workplace",
    details_out: list[dict[str, Any]] | None = None,
) -> list[str]:
    """Unified transition when a person walks out of a workplace (or leaves for another place).

    Claims handled:
      - shifts: delegated to `time_flow.on_person_leaves_workplace_shifts`.
      - appointments and promises: delegated to `on_person_leaves_workplace_appointments_and_promises`.
      - berths/crew, bunk, contracts, debts, receivables, holds, offers, pending due events,
        situation roles: unaffected by walking away from a shift workplace.
    """
    _ = reason
    forfeited = on_person_leaves_workplace_shifts(
        conn,
        event_log,
        person_id=person_id,
        new_place_id=new_place_id,
        sim_time=sim_time,
        details_out=details_out,
    )
    on_person_leaves_workplace_appointments_and_promises(
        conn,
        event_log,
        person_id=person_id,
        new_place_id=new_place_id,
        sim_time=sim_time,
    )
    return forfeited


def person_boards_ship(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    person_id: str,
    ship_id: str,
) -> bool:
    """Unified transition when a living person boards a departing/underway ship.

    Claims handled:
      - shifts: delegated to `time_flow.on_person_boards_ship_shifts`.
      - berths and crew lists: ensures `person_id` is in `ship.crew_ids_json`, sets
        `people.ship_id = ship_id` and `location_id = ship:<ship_id>`, clears overrides.
      - bunk: delegated to `lodging.on_person_boards_ship_lodging`.
      - appointments and promises: delegated to `on_person_boards_ship_appointments_and_promises`.
      - pending due events: cancels `sched:<person_id>:*` station routine ticks and bunk ticks.
      - contracts, debts, receivables, holds, offers, situation roles: retained.
    """
    person = conn.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone()
    if person is None or person["status"] != "alive":
        return False
    if person["ship_id"] is not None and person["ship_id"] != ship_id:
        return False

    ship_place = f"ship:{ship_id}"
    # 1. Dispatch registered departure lifecycle handlers for all open things (shifts, lodging, promises, lives, salvage, records, requests).
    cancel_pending_by_prefix(
        conn, event_log, sim_time=sim_time, prefix=f"sched:{person_id}:", reason="boarded_ship"
    )
    dispatch_open_things(
        conn,
        event_log,
        transition="departure",
        person_id=person_id,
        sim_time=sim_time,
        reason="boarded_ship",
        context={"ship_id": ship_id},
    )

    # 3. Ensure person is on the ship's crew roster and mark aboard via person_boarded.
    ship_row = conn.execute("SELECT crew_ids_json FROM ships WHERE id = ?", (ship_id,)).fetchone()
    if ship_row is not None and person_id not in json.loads(ship_row["crew_ids_json"] or "[]"):
        add_ship_crew(conn, event_log, sim_time=sim_time, ship_id=ship_id, person_id=person_id, actor_id="system")

    if person["ship_id"] != ship_id:
        event_log.append(
            sim_time=sim_time,
            event_type="person_boarded",
            actor_id=person_id,
            location_id=ship_place,
            visibility="system",
            payload={"person_id": person_id, "ship_id": ship_id},
        )
    return True


def person_disembarks_ship(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    person_id: str,
    ship_id: str,
    destination_place_id: str | None = None,
    remove_from_crew: bool = False,
    reason: str = "disembarked",
) -> bool:
    """Unified transition when a living person disembarks from a ship back onto the station.

    Claims handled:
      - berths and crew lists: clears `people.ship_id`, sets `location_id` to berth/home,
        clears overrides; optionally removes from `ship.crew_ids_json` if `remove_from_crew`.
      - bunk: delegated to `lodging.on_person_disembarks_ship_lodging` (resumes nightly ticks).
      - shifts, appointments, promises, contracts, debts, receivables, holds, offers,
        pending due events, situation roles: restored to station presence.
    """
    person = conn.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone()
    if person is None:
        return False

    ship = conn.execute("SELECT berth_place_id FROM ships WHERE id = ?", (ship_id,)).fetchone()
    dest = destination_place_id or (ship["berth_place_id"] if ship is not None else None) or person["home_place_id"]

    if person["status"] == "alive" and person["ship_id"] == ship_id:
        event_log.append(
            sim_time=sim_time,
            event_type="person_disembarked",
            actor_id=person_id,
            location_id=dest,
            visibility="system",
            payload={
                "person_id": person_id,
                "ship_id": ship_id,
                "place_id": dest,
                "activity": "disembarked",
            },
        )

    if remove_from_crew:
        remove_ship_crew(
            conn,
            event_log,
            sim_time=sim_time,
            ship_id=ship_id,
            person_id=person_id,
            actor_id="system",
            reason=reason,
        )

    dispatch_open_things(
        conn,
        event_log,
        transition="return",
        person_id=person_id,
        sim_time=sim_time,
        reason=reason,
        context={
            "ship_id": ship_id,
            "is_player": bool(int(person["is_player"] or 0) == 1),
        },
    )
    return True


def person_becomes_player(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    new_player_id: str | None = None,
    previous_player_id: str | None = None,
    via: str = "heir",
    fallback_location_id: str | None = None,
) -> str:
    """Unified transition when player control transfers to a living heir or a fresh New Arrival.

    Claims handled:
      - bunk: delegated to `lodging.on_person_becomes_player_lodging` (and `default_opening_lodging`
        for New Arrivals); cancels previous player's bunk ticks via `on_person_dies_lodging`.
      - appointments and promises: delegated to `on_person_becomes_player_appointments_and_promises`.
      - pending due events: cancels the new player's NPC `sched:<new>:*` routine ticks.
      - location/ship: captures the heir's live scheduled location before switching control
        so replay matches exactly (Part G).
      - shifts, berths/crew, contracts, debts, receivables, holds, offers, situation roles:
        preserved for the living heir (who keeps only their own knowledge).
    """
    if previous_player_id:
        on_person_dies_lodging(
            conn,
            event_log,
            person_id=previous_player_id,
            sim_time=sim_time,
        )

    heir_row: sqlite3.Row | None = None
    if new_player_id:
        heir_row = conn.execute(
            "SELECT * FROM people WHERE id = ? AND status = 'alive'",
            (new_player_id,),
        ).fetchone()

    if heir_row is not None:
        actual_id = str(heir_row["id"])
        heir_loc, _ = effective_person_location(conn, heir_row, sim_time)
        cancel_pending_by_prefix(
            conn, event_log, sim_time=sim_time, prefix=f"sched:{actual_id}:", reason="became_player"
        )
        event_log.append(
            sim_time=sim_time,
            event_type="player_switched",
            actor_id="system",
            location_id=heir_loc,
            visibility="public",
            payload={
                "previous_player_id": previous_player_id,
                "new_player_id": actual_id,
                "via": via,
                "location_id": heir_loc,
                "activity": "active",
            },
        )
        dispatch_open_things(
            conn,
            event_log,
            transition="takeover",
            person_id=actual_id,
            sim_time=sim_time,
            reason="became_player",
            context={
                "previous_player_id": previous_player_id,
                "via": via,
                "location_id": heir_loc,
            },
        )
        return actual_id

    # Spawn a fresh New Arrival when there is no living heir.
    arrival_num = int(get_meta(conn, "next_arrival_num", "1") or "1")
    actual_id = f"new-arrival-{arrival_num}"
    start_place = get_meta(conn, "start_place") or fallback_location_id or ""
    if not start_place or start_place.startswith("ship:"):
        place_row = conn.execute("SELECT id FROM places ORDER BY id ASC LIMIT 1").fetchone()
        start_place = str(place_row["id"]) if place_row else start_place
    lodging = default_opening_lodging(
        conn,
        sim_time=sim_time,
        fallback_place_id=start_place,
        arrival_num=arrival_num,
    )
    event_log.append(
        sim_time=sim_time,
        event_type="person_added",
        actor_id="system",
        location_id=start_place,
        visibility="public",
        payload={
            "id": actual_id,
            "name": f"New Arrival {arrival_num}",
            "age": 24,
            "home_place_id": lodging["bunk_place_id"],
            "location_id": start_place,
            "activity": "arriving",
            "is_player": True,
            "bunk_place_id": lodging["bunk_place_id"],
            "bunk_unit": lodging["bunk_unit"],
            "bunk_paid_until": lodging["bunk_paid_until"],
            "bunk_nights_left": lodging["bunk_nights_left"],
            "bunk_nightly_rate": lodging["bunk_nightly_rate"],
            "bunk_overdue_nights": lodging["bunk_overdue_nights"],
            "traits": ["new-arrival"],
        },
    )
    schedule_initial_bunk_tick(
        event_log,
        person_id=actual_id,
        nights_left=lodging["bunk_nights_left"],
        sim_time=sim_time,
    )
    ensure_account(
        conn,
        event_log,
        sim_time=sim_time,
        account_id=actual_id,
        owner_type="person",
        owner_id=actual_id,
        name=f"New Arrival {arrival_num}",
    )
    ensure_account(
        conn,
        event_log,
        sim_time=sim_time,
        account_id="system:opening-equity",
        owner_type="system",
        name="Opening Equity",
        allow_negative=True,
    )
    pay_or_charge(
        conn,
        event_log,
        sim_time=sim_time,
        from_account="system:opening-equity",
        to_account=actual_id,
        amount=212,
        description="Opening scrip for new arrival",
        entry_type="opening",
        actor_id="system",
    )
    event_log.append(
        sim_time=sim_time,
        event_type="player_switched",
        actor_id="system",
        location_id=start_place,
        visibility="public",
        payload={
            "previous_player_id": previous_player_id,
            "new_player_id": actual_id,
            "via": "public_auction_new_arrival",
            "location_id": start_place,
            "activity": "arriving",
            "increment_arrival_num": True,
        },
    )
    dispatch_open_things(
        conn,
        event_log,
        transition="takeover",
        person_id=actual_id,
        sim_time=sim_time,
        reason="became_player",
        context={
            "previous_player_id": previous_player_id,
            "via": "public_auction_new_arrival",
            "location_id": start_place,
        },
    )
    return actual_id


def person_dies(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    person_id: str,
    cause: str = "died",
    official_cause: str | None = None,
) -> dict[str, Any]:
    """Unified transition when any person (player or NPC) dies.

    Claims handled:
      - life state: fixes `died_at`, sets `status='dead'`, clears `ship_id` and overrides,
        posts public death notice trace (cause included only if officially stated).
      - shifts: active held shifts closed via `time_flow.on_person_dies_shifts`; employer's
        open/active jobs closed (except active berths on underway ships), pending `job_take`
        proposals cancelled, and pro-rata earned `shift_wage` obligations posted before estate
        distribution.
      - berths and crew lists: removes `person_id` from EVERY ship's `crew_ids_json`, ends
        held berth jobs, cancels open `berth_wage` obligations.
      - bunk: cancels all pending `bunk:<person_id>:*` via `lodging.on_person_dies_lodging`.
      - appointments and promises: delegated to `on_person_dies_appointments_and_promises`.
      - offers and holds: cancels pending proposals by `person_id` and cancels unsigned
        `offered` contracts (refunding holds to estate / depositors).
      - contracts, debts, receivables: reassigns open obligations to estate; settles open
        estate obligations via `pay_obligation` (and unlinked debts); defaults unpaid
        payables & breaches contracts when no open receivables remain; cascades
        `finalize_estate_if_closed` to any deceased payees whose receivables just defaulted;
        distributes remainder to living registered heir, 10-day probate hold, or
        `public-auction` (leaving account at 0).
      - pending due events: cancels `sched:<person_id>:*`, `bunk:<person_id>:*`,
        shift timers, appointments, and situation visits.
      - situation roles: preserved as historical bindings; outcome runner handles dead roles.
      - player control: if `was_player`, transfers control via `person_becomes_player`.
    """
    person = conn.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone()
    if person is None:
        raise RefusalError(f"Unknown person: {person_id}")
    if person["status"] == "dead":
        raise RefusalError(f"{person['name']} is already dead")

    was_player = bool(person["is_player"])
    heir_id = person["heir_id"]
    loc_id, _ = effective_person_location(conn, person, sim_time)
    death_date = sim_time[:10]
    stated_cause = (official_cause or "").strip() or None

    # 1. Fix time of death and post public death notice (cause ONLY if officially stated)
    died_payload: dict[str, Any] = {
        "person_id": person_id,
        "name": person["name"],
        "date": death_date,
        "cause": cause,
    }
    if stated_cause:
        died_payload["official_cause"] = stated_cause

    event_log.append(
        sim_time=sim_time,
        event_type="person_died",
        actor_id=person_id,
        location_id=loc_id,
        visibility="public",
        payload=died_payload,
    )

    notice_place = (
        "civic-registry"
        if conn.execute("SELECT 1 FROM places WHERE id = 'civic-registry'").fetchone()
        else loc_id
    )
    notice_summary = (
        f"{person['name']} died on {death_date} (cause: {stated_cause})."
        if stated_cause
        else f"{person['name']} died on {death_date}."
    )
    event_log.append(
        sim_time=sim_time,
        event_type="trace_added",
        actor_id="system",
        location_id=notice_place,
        visibility="public",
        payload={
            "trace_id": f"death-notice-{person_id}",
            "situation_id": None,
            "place_id": notice_place,
            "person_id": person_id,
            "channel": "death_notice",
            "visibility": "public",
            "title": f"Death notice: {person['name']}",
            "summary": notice_summary,
            "reveals_fact_id": None,
            "min_trust": 0,
        },
    )

    # 2. Cancel personal due events and dispatch ALL registered open-thing death handlers
    #    (salvage runs/tickets, lodging/living, appointments/promises, life turns, courses,
    #    apprenticeships, public records in progress, requests, shifts, proposals).
    cancel_pending_by_prefix(
        conn, event_log, sim_time=sim_time, prefix=f"sched:{person_id}:", reason="person_died"
    )
    dispatch_open_things(
        conn,
        event_log,
        transition="death",
        person_id=person_id,
        sim_time=sim_time,
        reason="person_died",
        context={"location_id": loc_id},
    )

    # 3. End held deliveries/berths and crew rosters (active shifts already closed via open-thing dispatch)

    held_other = conn.execute(
        "SELECT id, job_kind, subject_id FROM jobs WHERE holder_id = ? AND status = 'active' ORDER BY created_event_seq ASC",
        (person_id,),
    ).fetchall()
    for j in held_other:
        cancel_pending_by_prefix(
            conn, event_log, sim_time=sim_time, prefix=f"job:{j['id']}:shift:", reason="holder_died"
        )
        new_j_status = "open"
        if j["job_kind"] == "berth" and j["subject_id"]:
            sh = conn.execute("SELECT status FROM ships WHERE id = ?", (j["subject_id"],)).fetchone()
            if sh is not None and sh["status"] not in ("berthed", "docked"):
                new_j_status = "ended"
            for o in conn.execute(
                "SELECT id FROM obligations WHERE kind = 'berth_wage' AND due_ship_id = ? AND payee_id = ? AND status = 'open'",
                (j["subject_id"], person_id),
            ).fetchall():
                event_log.append(
                    sim_time=sim_time,
                    event_type="obligation_status_changed",
                    actor_id="system",
                    visibility="system",
                    payload={"obligation_id": o["id"], "status": "cancelled", "reason": "holder_died"},
                )
        event_log.append(
            sim_time=sim_time,
            event_type="job_ended",
            actor_id="system",
            location_id=loc_id,
            visibility="public",
            payload={"job_id": j["id"], "status": new_j_status, "reason": "holder_died"},
        )
    _remove_person_from_all_ship_crews(
        conn, event_log, sim_time=sim_time, person_id=person_id, reason="person_died"
    )

    # 4. Close open/active jobs offered by the deceased employer and post earned shift wages BEFORE estate distribution.
    _close_employer_jobs_for_departed_employer(
        conn, event_log, sim_time=sim_time, employer_row=person, reason="employer_died"
    )

    # 5. Cancel pending proposals and unsigned contract offers (refunding deceased's share to their estate first)
    pending_props = conn.execute(
        "SELECT id FROM proposals WHERE proposer_id = ? AND status = 'pending' ORDER BY created_event_seq ASC",
        (person_id,),
    ).fetchall()
    for pr in pending_props:
        event_log.append(
            sim_time=sim_time,
            event_type="proposal_cancelled",
            actor_id="system",
            visibility="system",
            payload={"proposal_id": pr["id"], "reason": "proposer_died"},
        )

    offered_rows = conn.execute(
        "SELECT id, proposer_id, counterparty_id, parties_json, hold_account_id FROM contracts WHERE status = 'offered' ORDER BY created_event_seq ASC"
    ).fetchall()
    for c in offered_rows:
        parties = json.loads(c["parties_json"] or "[]")
        hold_acc = c["hold_account_id"] or f"hold:{c['id']}"
        dep_sum_row = conn.execute(
            "SELECT COALESCE(SUM(amount), 0) AS s FROM hold_deposits WHERE hold_account_id = ? AND depositor_account_id = ?",
            (hold_acc, person_id),
        ).fetchone()
        is_depositor = dep_sum_row is not None and int(dep_sum_row["s"]) > 0
        if person_id in (c["proposer_id"], c["counterparty_id"]) or person_id in parties or is_depositor:
            cancel_contract_now(
                conn,
                event_log,
                sim_time=sim_time,
                contract_id=c["id"],
                actor_id="system",
                reason="party_died",
                location_id=loc_id,
                direct_to_dying_id=person_id,
            )

    # 6. Reassign open obligations (receivables & payables) to the deceased's estate
    for o in conn.execute(
        "SELECT id FROM obligations WHERE status = 'open' AND (payee_id = ? OR payer_id = ?) ORDER BY created_event_seq ASC",
        (person_id, person_id),
    ).fetchall():
        event_log.append(
            sim_time=sim_time,
            event_type="obligation_estate_reassigned",
            actor_id="system",
            visibility="system",
            payload={"obligation_id": o["id"], "estate_owner_id": person_id},
        )

    # 7. Settle open estate obligations (through pay_obligation so debt/obligation/contract stay in sync)
    debts_paid = 0
    breached_contract_losses: dict[str, int] = {}
    affected_payees: set[str] = set()

    open_obligations = conn.execute(
        "SELECT * FROM obligations WHERE payer_id = ? AND status = 'open' ORDER BY created_event_seq ASC",
        (person_id,),
    ).fetchall()
    for o in open_obligations:
        cur_o = conn.execute("SELECT * FROM obligations WHERE id = ?", (o["id"],)).fetchone()
        if cur_o is None or cur_o["status"] != "open":
            continue
        remaining = int(cur_o["amount"]) - int(cur_o["paid_amount"])
        if remaining <= 0:
            continue
        total_paid_for_o = 0
        while remaining > 0:
            estate_bal = account_balance(conn, person_id)
            if estate_bal <= 0:
                break
            pay_amt = min(estate_bal, remaining)
            paid = pay_obligation(
                conn,
                event_log,
                sim_time=sim_time,
                obligation_id=o["id"],
                amount=pay_amt,
                description=f"Estate debt settlement for {person_ref_token(person_id)}: {o['reason']}",
                entry_type="estate_settlement",
                actor_id="system",
                allow_default=False,
            )
            if paid <= 0:
                break
            debts_paid += paid
            total_paid_for_o += paid
            cur_o = conn.execute("SELECT * FROM obligations WHERE id = ?", (o["id"],)).fetchone()
            if cur_o is None or cur_o["status"] != "open":
                remaining = 0
                break
            remaining = int(cur_o["amount"]) - int(cur_o["paid_amount"])

        if remaining > 0:
            still_has_receivables = (
                conn.execute(
                    "SELECT 1 FROM obligations WHERE status = 'open' AND payee_id = ? LIMIT 1",
                    (person_id,),
                ).fetchone()
                is not None
            )
            if not still_has_receivables:
                reason_code = "estate_exhausted" if total_paid_for_o == 0 else "estate_shortfall"
                cancel_due_event(
                    event_log, sim_time=sim_time, due_id=f"loan:{o['id']}:due", reason=reason_code
                )
                event_log.append(
                    sim_time=sim_time,
                    event_type="obligation_status_changed",
                    actor_id="system",
                    visibility="system",
                    payload={"obligation_id": o["id"], "status": "defaulted", "reason": reason_code},
                )
                affected_payees.add(str(o["payee_id"]))
                if o["debt_id"]:
                    event_log.append(
                        sim_time=sim_time,
                        event_type="debt_defaulted",
                        actor_id="system",
                        visibility="public",
                        payload={"debt_id": o["debt_id"], "reason": reason_code},
                    )
                if o["contract_id"]:
                    cid = str(o["contract_id"])
                    breached_contract_losses[cid] = breached_contract_losses.get(cid, 0) + remaining

    for cid, loss_amt in sorted(breached_contract_losses.items()):
        c_row = conn.execute("SELECT status FROM contracts WHERE id = ?", (cid,)).fetchone()
        if c_row is not None and c_row["status"] in ("signed", "active"):
            event_log.append(
                sim_time=sim_time,
                event_type="contract_ended",
                actor_id="system",
                visibility="public",
                payload={
                    "contract_id": cid,
                    "status": "breached",
                    "loss_recorded": int(loss_amt),
                    "reason": "estate_shortfall",
                },
            )

    # Settle any remaining open debts not linked to an obligation (e.g., direct credit lines).
    has_open_receivables = (
        conn.execute(
            "SELECT 1 FROM obligations WHERE status = 'open' AND payee_id = ? LIMIT 1",
            (person_id,),
        ).fetchone()
        is not None
    )
    open_debts = conn.execute(
        """
        SELECT d.* FROM debts d
        WHERE d.debtor_account_id = ? AND d.status = 'open'
          AND NOT EXISTS (
              SELECT 1 FROM obligations o WHERE o.debt_id = d.id AND o.status = 'open'
          )
        ORDER BY d.created_event_seq ASC
        """,
        (person_id,),
    ).fetchall()
    for d in open_debts:
        estate_bal = account_balance(conn, person_id)
        remaining = int(d["remaining"])
        if estate_bal <= 0:
            if not has_open_receivables:
                event_log.append(
                    sim_time=sim_time,
                    event_type="debt_defaulted",
                    actor_id="system",
                    visibility="public",
                    payload={"debt_id": d["id"], "reason": "estate_exhausted"},
                )
                affected_payees.add(str(d["creditor_account_id"]))
            continue
        pay_amt = min(estate_bal, remaining)
        cred_dest, _ = resolve_receivable_destination(
            conn, event_log, sim_time=sim_time, original_payee_id=d["creditor_account_id"]
        )
        pay_or_charge(
            conn,
            event_log,
            sim_time=sim_time,
            from_account=person_id,
            to_account=cred_dest,
            amount=pay_amt,
            description=f"Estate debt settlement for {person_ref_token(person_id)}: {d['reason']}",
            entry_type="estate_settlement",
            actor_id="system",
            debt_id=d["id"],
            route_dead_payee=False,
            allow_dead_payer=True,
        )
        debts_paid += pay_amt
        if pay_amt < remaining and not has_open_receivables:
            event_log.append(
                sim_time=sim_time,
                event_type="debt_defaulted",
                actor_id="system",
                visibility="public",
                payload={"debt_id": d["id"], "reason": "estate_shortfall"},
            )
            affected_payees.add(str(d["creditor_account_id"]))

    # 8. Transfer remaining cash estate to living heir (or 10-day probate hold) or public auction
    remainder = account_balance(conn, person_id)
    heir_row = None
    if heir_id:
        heir_row = conn.execute(
            "SELECT * FROM people WHERE id = ? AND status = 'alive'",
            (heir_id,),
        ).fetchone()

    estate_destination = "public-auction"
    new_player_id: str | None = None
    heir_registered = bool(person["heir_registered"])

    if heir_row is not None:
        estate_destination = str(heir_row["id"])
        if heir_registered:
            if remainder > 0:
                pay_or_charge(
                    conn,
                    event_log,
                    sim_time=sim_time,
                    from_account=person_id,
                    to_account=heir_row["id"],
                    amount=remainder,
                    description=f"Estate inheritance from {person_ref_token(person_id)}",
                    entry_type="inheritance",
                    actor_id="system",
                    allow_dead_payer=True,
                )
        else:
            if remainder > 0 or has_open_receivables:
                estate_hold = f"hold:estate-{person_id}"
                ensure_account(
                    conn,
                    event_log,
                    sim_time=sim_time,
                    account_id=estate_hold,
                    owner_type="hold",
                    owner_id=person_id,
                    name=f"Delayed estate hold for {person_ref_token(person_id)}",
                )
                if remainder > 0:
                    pay_or_charge(
                        conn,
                        event_log,
                        sim_time=sim_time,
                        from_account=person_id,
                        to_account=estate_hold,
                        amount=remainder,
                        description=f"Estate of {person_ref_token(person_id)} held 10 days pending probate for declared heir {person_ref_token(heir_row['id'])}",
                        entry_type="estate_hold",
                        actor_id="system",
                        allow_dead_payer=True,
                    )
                existing_release = conn.execute(
                    "SELECT 1 FROM due_events WHERE id = ? AND status = 'pending'",
                    (f"estate:{person_id}:release",),
                ).fetchone()
                if existing_release is None:
                    schedule_due_event(
                        event_log,
                        sim_time=sim_time,
                        due_id=f"estate:{person_id}:release",
                        due_time=add_duration_spec(sim_time, "10d"),
                        priority=PRIORITY_CONTRACT,
                        kind="estate_release",
                        payload={
                            "hold_account_id": estate_hold,
                            "heir_id": heir_row["id"],
                            "deceased_id": person_id,
                            "deceased_name": person["name"],
                            "amount": remainder,
                        },
                    )
        if was_player:
            new_player_id = person_becomes_player(
                conn,
                event_log,
                sim_time=sim_time,
                new_player_id=str(heir_row["id"]),
                previous_player_id=person_id,
                via="heir",
                fallback_location_id=loc_id,
            )
    else:
        ensure_account(
            conn,
            event_log,
            sim_time=sim_time,
            account_id="public-auction",
            owner_type="system",
            name="Ceres Public Estate Auction",
            allow_negative=False,
        )
        if remainder > 0:
            pay_or_charge(
                conn,
                event_log,
                sim_time=sim_time,
                from_account=person_id,
                to_account="public-auction",
                amount=remainder,
                description=f"Unclaimed estate of {person_ref_token(person_id)} sent to public auction",
                entry_type="estate_auction",
                actor_id="system",
                allow_dead_payer=True,
            )
        if was_player:
            new_player_id = person_becomes_player(
                conn,
                event_log,
                sim_time=sim_time,
                new_player_id=None,
                previous_player_id=person_id,
                via="public_auction_new_arrival",
                fallback_location_id=loc_id,
            )

    # 9. Close any dead credit line, extinguish self-owed inherited claims, finalize this estate if its
    #    own receivables closed during settlement, and cascade estate finalization.
    if not has_open_receivables:
        settle_dead_credit_line(conn, event_log, sim_time=sim_time, person_id=person_id)
    extinguish_self_owed_obligations_and_debts(
        conn,
        event_log,
        sim_time=sim_time,
        reason="estate_inheritance_merger",
        location_id=loc_id,
    )
    finalize_estate_if_closed(conn, event_log, sim_time=sim_time, person_id=person_id)
    for payee_id in sorted(affected_payees):
        if payee_id != person_id:
            finalize_estate_if_closed(conn, event_log, sim_time=sim_time, person_id=payee_id)

    return {
        "deceased_id": person_id,
        "died_at": sim_time,
        "cause": cause,
        "debts_paid": debts_paid,
        "estate_remainder": remainder,
        "estate_destination": estate_destination,
        "new_player_id": new_player_id,
    }


def person_goes_missing(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    person_id: str,
    reason: str = "missing",
    settle_estate: bool = True,
) -> dict[str, Any]:
    """Unified transition when a person goes missing (separate from ship-loss deaths).

    Claims handled:
      - life state: sets `status='missing'`, clears `ship_id` and station overrides.
      - shifts: active held shifts closed via `time_flow.on_person_dies_shifts`; employer's
        open/active jobs closed (except underway berths) and earned shift wages posted.
      - berths and crew lists: removes from all ship crews, ends held berth jobs, cancels
        open `berth_wage` obligations.
      - bunk: cancels all pending `bunk:<person_id>:*` via `lodging.on_person_dies_lodging`.
      - appointments and promises: delegated to `on_person_dies_appointments_and_promises`.
      - offers and holds: cancels pending proposals and unsigned `offered` contracts (refunding holds).
      - contracts, debts, receivables: if `settle_estate`, closes/defaults estate payables when no
        receivables remain and drains cash via `finalize_estate_if_closed`.
      - pending due events: cancels `sched:<person_id>:*`, `bunk:<person_id>:*`, shift timers,
        appointments, and cast visits.
      - situation roles: preserved historically; outcome runner handles missing actors gracefully.
      - player control: if `was_player`, transfers control via `person_becomes_player`.
    """
    person = conn.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone()
    if person is None:
        raise RefusalError(f"Unknown person: {person_id}")
    if person["status"] != "alive":
        return {"person_id": person_id, "status": person["status"], "changed": False}

    was_player = bool(person["is_player"])
    heir_id = person["heir_id"]
    loc_id, _ = effective_person_location(conn, person, sim_time)

    event_log.append(
        sim_time=sim_time,
        event_type="person_status_changed",
        actor_id=person_id,
        location_id=loc_id,
        visibility="public",
        payload={"person_id": person_id, "status": "missing", "reason": reason},
    )

    cancel_pending_by_prefix(
        conn, event_log, sim_time=sim_time, prefix=f"sched:{person_id}:", reason="person_missing"
    )
    dispatch_open_things(
        conn,
        event_log,
        transition="death",
        person_id=person_id,
        sim_time=sim_time,
        reason="person_missing",
        context={"location_id": loc_id},
    )
    held_other = conn.execute(
        "SELECT id, job_kind, subject_id FROM jobs WHERE holder_id = ? AND status = 'active' ORDER BY created_event_seq ASC",
        (person_id,),
    ).fetchall()
    for j in held_other:
        cancel_pending_by_prefix(
            conn, event_log, sim_time=sim_time, prefix=f"job:{j['id']}:shift:", reason="holder_missing"
        )
        new_j_status = "open"
        if j["job_kind"] == "berth" and j["subject_id"]:
            sh = conn.execute("SELECT status FROM ships WHERE id = ?", (j["subject_id"],)).fetchone()
            if sh is not None and sh["status"] not in ("berthed", "docked"):
                new_j_status = "ended"
            for o in conn.execute(
                "SELECT id FROM obligations WHERE kind = 'berth_wage' AND due_ship_id = ? AND payee_id = ? AND status = 'open'",
                (j["subject_id"], person_id),
            ).fetchall():
                event_log.append(
                    sim_time=sim_time,
                    event_type="obligation_status_changed",
                    actor_id="system",
                    visibility="system",
                    payload={"obligation_id": o["id"], "status": "cancelled", "reason": "holder_missing"},
                )
        event_log.append(
            sim_time=sim_time,
            event_type="job_ended",
            actor_id="system",
            location_id=loc_id,
            visibility="public",
            payload={"job_id": j["id"], "status": new_j_status, "reason": "holder_missing"},
        )
    _remove_person_from_all_ship_crews(
        conn, event_log, sim_time=sim_time, person_id=person_id, reason="person_missing"
    )
    _close_employer_jobs_for_departed_employer(
        conn, event_log, sim_time=sim_time, employer_row=person, reason="employer_missing"
    )

    for pr in conn.execute(
        "SELECT id FROM proposals WHERE proposer_id = ? AND status = 'pending' ORDER BY created_event_seq ASC",
        (person_id,),
    ).fetchall():
        event_log.append(
            sim_time=sim_time,
            event_type="proposal_cancelled",
            actor_id="system",
            visibility="system",
            payload={"proposal_id": pr["id"], "reason": "proposer_missing"},
        )
    for c in conn.execute(
        "SELECT id, proposer_id, counterparty_id, parties_json, hold_account_id FROM contracts WHERE status = 'offered' ORDER BY created_event_seq ASC"
    ).fetchall():
        parties = json.loads(c["parties_json"] or "[]")
        hold_acc = c["hold_account_id"] or f"hold:{c['id']}"
        dep_sum_row = conn.execute(
            "SELECT COALESCE(SUM(amount), 0) AS s FROM hold_deposits WHERE hold_account_id = ? AND depositor_account_id = ?",
            (hold_acc, person_id),
        ).fetchone()
        is_depositor = dep_sum_row is not None and int(dep_sum_row["s"]) > 0
        if person_id in (c["proposer_id"], c["counterparty_id"]) or person_id in parties or is_depositor:
            cancel_contract_now(
                conn,
                event_log,
                sim_time=sim_time,
                contract_id=c["id"],
                actor_id="system",
                reason="party_missing",
                location_id=loc_id,
                direct_to_dying_id=person_id,
            )

    if settle_estate:
        finalize_estate_if_closed(conn, event_log, sim_time=sim_time, person_id=person_id)
        settle_dead_credit_line(conn, event_log, sim_time=sim_time, person_id=person_id)
    extinguish_self_owed_obligations_and_debts(
        conn,
        event_log,
        sim_time=sim_time,
        reason="estate_inheritance_merger",
        location_id=loc_id,
    )

    new_player_id: str | None = None
    if was_player:
        new_player_id = person_becomes_player(
            conn,
            event_log,
            sim_time=sim_time,
            new_player_id=heir_id,
            previous_player_id=person_id,
            via="heir" if heir_id else "public_auction_new_arrival",
            fallback_location_id=loc_id,
        )

    return {
        "person_id": person_id,
        "status": "missing",
        "changed": True,
        "new_player_id": new_player_id,
    }


def set_person_life_status(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    person_id: str,
    status: str,
    reason: str = "",
) -> dict[str, Any]:
    """Single router for changing a person's life status (sole writer of `person_status_changed`)."""
    st = str(status).strip().lower()
    if st == "dead":
        return person_dies(conn, event_log, sim_time=sim_time, person_id=person_id, cause=reason or "died")
    if st == "missing":
        return person_goes_missing(conn, event_log, sim_time=sim_time, person_id=person_id, reason=reason or "missing")
    event_log.append(
        sim_time=sim_time,
        event_type="person_status_changed",
        actor_id=person_id,
        visibility="public",
        payload={"person_id": person_id, "status": st},
    )
    return {"person_id": person_id, "status": st}


# =====================================================================
# Ship transitions (4)
# =====================================================================


def ship_departs(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    ship_id: str,
    expected_return_at: str | None = None,
    destination: str | None = None,
    note: str | None = None,
    location_id: str | None = None,
) -> bool:
    """Unified ship departure for independent haulers and scheduled carriers.

    Claims handled:
      - berths and crew lists: validates outbound manifest (drops dead/missing crew or
        anyone already underway on another ship, closing unboarded berth jobs and cancelling
        unboarded `berth_wage` obligations); closes unfilled `open` berth jobs.
      - boarding (shifts, bunk, schedules, appointments): calls `person_boards_ship` for
        every crew member on the outbound manifest.
      - offers and holds: cancels unsigned offered contracts contingent on `ship_id` (refunding holds).
      - contracts, debts, receivables, promises, pending due events, situation roles:
        active voyage obligations remain open until return or loss.
    """
    ship = conn.execute("SELECT * FROM ships WHERE id = ?", (ship_id,)).fetchone()
    if ship is None:
        raise RefusalError(f"Unknown ship: {ship_id}")
    if ship["status"] == "lost":
        raise RefusalError(f"Lost ship '{ship_id}' cannot depart")
    if ship["status"] == "grounded":
        raise RefusalError(f"Grounded ship '{ship_id}' cannot depart")
    if ship["status"] in ("departed", "in_transit", "underway"):
        return False

    raw_crew = json.loads(ship["crew_ids_json"] or "[]")
    manifest: list[str] = []
    for pid in raw_crew:
        p_row = conn.execute("SELECT status, ship_id FROM people WHERE id = ?", (pid,)).fetchone()
        if p_row is None or p_row["status"] != "alive":
            remove_ship_crew(
                conn, event_log, sim_time=sim_time, ship_id=ship_id, person_id=pid, reason="not_alive"
            )
            continue
        if p_row["ship_id"] is not None and p_row["ship_id"] != ship_id:
            remove_ship_crew(
                conn, event_log, sim_time=sim_time, ship_id=ship_id, person_id=pid, reason="missed_departure"
            )
            for bj in conn.execute(
                "SELECT id FROM jobs WHERE job_kind = 'berth' AND subject_id = ? AND holder_id = ? AND status = 'active'",
                (ship_id, pid),
            ).fetchall():
                event_log.append(
                    sim_time=sim_time,
                    event_type="job_ended",
                    actor_id="system",
                    visibility="public",
                    payload={"job_id": bj["id"], "status": "closed", "reason": "missed_departure"},
                )
            for ob in conn.execute(
                "SELECT id FROM obligations WHERE kind = 'berth_wage' AND due_ship_id = ? AND payee_id = ? AND status = 'open'",
                (ship_id, pid),
            ).fetchall():
                event_log.append(
                    sim_time=sim_time,
                    event_type="obligation_status_changed",
                    actor_id="system",
                    visibility="system",
                    payload={"obligation_id": ob["id"], "status": "cancelled", "reason": "missed_departure"},
                )
            continue
        manifest.append(pid)

    # Board every person on the outbound manifest via the single person_boards_ship transition.
    for pid in manifest:
        person_boards_ship(conn, event_log, sim_time=sim_time, person_id=pid, ship_id=ship_id)

    payload: dict[str, Any] = {
        "ship_id": ship_id,
        "destination": destination or ship["destination"],
        "expected_return_at": expected_return_at,
        "manifest": manifest,
    }
    if note is not None:
        payload["note"] = note

    event_log.append(
        sim_time=sim_time,
        event_type="ship_departed",
        actor_id="system",
        location_id=location_id or ship["berth_place_id"],
        visibility="public",
        payload=payload,
    )
    cancel_offered_ship_contracts(conn, event_log, sim_time=sim_time, ship_id=ship_id, reason="ship_departed")
    from methuselah.lives import on_ship_departs_lives

    on_ship_departs_lives(conn, event_log, ship_id=ship_id, crew_ids=manifest, sim_time=sim_time)
    return True


def ship_arrives(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    ship_id: str,
    berth_place_id: str | None = None,
    condition: str = "nominal",
    status: str = "arrived",
    outcome: str = "returned",
    note: str | None = None,
    settle_obligations: bool = True,
) -> bool:
    """Unified ship arrival. Requires a real prior departure before docking or generating income.

    Claims handled:
      - berths and crew lists: captures actual outbound manifest & aboard crew; disembarks
        every living person aboard via `person_disembarks_ship`; completes active berth jobs
        and removes temporary berth hands from `crew_ids_json`.
      - bunk: disembarking people resume nightly 06:00 bunk charges via `person_disembarks_ship`.
      - contracts, debts, receivables: settles `ship_return` obligations (loans, tabs, berth
        wages) from cargo proceeds on nominal return, routing deceased payees through estate
        settlement and deriving `contracts.status = 'fulfilled'`.
      - shifts, appointments, promises, holds, offers, pending due events, situation roles:
        station presence restored cleanly.
    """
    ship = conn.execute("SELECT * FROM ships WHERE id = ?", (ship_id,)).fetchone()
    if ship is None:
        raise RefusalError(f"Unknown ship: {ship_id}")
    if ship["status"] == "lost":
        raise RefusalError(f"Lost ship '{ship_id}' cannot arrive")
    if ship["status"] not in ("departed", "in_transit", "underway") or not ship["departed_at"]:
        raise RefusalError(f"Ship '{ship_id}' cannot arrive without having departed")

    manifest_ids = set(json.loads(ship["outbound_manifest_json"] or "[]"))
    aboard_rows = conn.execute(
        "SELECT id FROM people WHERE ship_id = ? AND status = 'alive' ORDER BY id ASC",
        (ship_id,),
    ).fetchall()
    aboard_ids = {str(r["id"]) for r in aboard_rows}
    eligible_crew = (manifest_ids & aboard_ids) if manifest_ids else aboard_ids

    berth = berth_place_id or ship["berth_place_id"]
    payload: dict[str, Any] = {
        "ship_id": ship_id,
        "berth_place_id": berth,
        "condition": condition,
        "status": status,
        "outcome": outcome,
    }
    if note is not None:
        payload["note"] = note

    event_log.append(
        sim_time=sim_time,
        event_type="ship_arrived",
        actor_id="system",
        location_id=berth,
        visibility="public",
        payload=payload,
    )

    for pid in sorted(aboard_ids):
        person_disembarks_ship(
            conn,
            event_log,
            sim_time=sim_time,
            person_id=pid,
            ship_id=ship_id,
            destination_place_id=berth,
            remove_from_crew=False,
            reason="ship_arrived",
        )

    if settle_obligations:
        settle_voyage_arrival(
            conn,
            event_log,
            sim_time=sim_time,
            ship_id=ship_id,
            condition=condition,
            eligible_crew=eligible_crew,
        )
    return True


def ship_grounds(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    ship_id: str,
    note: str = "Grounded by port authority",
) -> bool:
    """Unified ship grounding transition: releases every crew/berth claim and closes stranded obligations.

    Claims handled:
      - berths and crew lists: disembarks anyone aboard; closes all open/active berth jobs
        (clearing active holders' `person_job_changed`); removes ALL crew from `crew_ids_json`
        so former hands and crew can take other berths.
      - pending due events: cancels all pending ship departure/arrival/voyage events.
      - offers and holds: cancels & refunds unsigned offered contracts contingent on `ship_id`.
      - contracts, debts, receivables: cancels open `berth_wage` obligations (and linked berth
        contracts); defaults remaining open `ship_return` obligations/debts on `ship_id` and
        breaches linked active contracts so no obligation is stranded waiting on a grounded ship;
        cascades `finalize_estate_if_closed` to any deceased payees whose receivables just closed.
      - bunk, shifts, appointments, promises, situation roles: disembarking player resumes bunk ticks.
    """
    ship = conn.execute("SELECT * FROM ships WHERE id = ?", (ship_id,)).fetchone()
    if ship is None:
        raise RefusalError(f"Unknown ship: {ship_id}")
    if ship["status"] == "lost":
        raise RefusalError(f"Cannot ground lost ship '{ship_id}'")

    berth = ship["berth_place_id"]

    aboard_rows = conn.execute(
        "SELECT id FROM people WHERE ship_id = ? AND status = 'alive' ORDER BY id ASC",
        (ship_id,),
    ).fetchall()
    for row in aboard_rows:
        person_disembarks_ship(
            conn,
            event_log,
            sim_time=sim_time,
            person_id=str(row["id"]),
            ship_id=ship_id,
            destination_place_id=berth,
            remove_from_crew=False,
            reason="ship_grounded",
        )

    berth_jobs = conn.execute(
        """
        SELECT id, holder_id, location_id
        FROM jobs
        WHERE job_kind = 'berth' AND subject_id = ? AND status IN ('open', 'active')
        ORDER BY created_event_seq ASC
        """,
        (ship_id,),
    ).fetchall()
    crew_ids = list(json.loads(ship["crew_ids_json"] or "[]"))

    event_log.append(
        sim_time=sim_time,
        event_type="ship_status_changed",
        actor_id="system",
        location_id=berth,
        visibility="public",
        payload={"ship_id": ship_id, "status": "grounded", "note": note},
    )

    for bj in berth_jobs:
        if bj["holder_id"]:
            event_log.append(
                sim_time=sim_time,
                event_type="person_job_changed",
                actor_id=str(bj["holder_id"]),
                location_id=bj["location_id"],
                visibility="public",
                payload={"person_id": str(bj["holder_id"]), "title": None, "place_id": None, "pay": 0},
            )
    for cid in crew_ids:
        remove_ship_crew(
            conn,
            event_log,
            sim_time=sim_time,
            ship_id=ship_id,
            person_id=str(cid),
            actor_id="system",
            reason="ship_grounded",
        )

    _cancel_pending_ship_events(conn, event_log, sim_time=sim_time, ship_id=ship_id, reason="ship_grounded")
    cancel_offered_ship_contracts(conn, event_log, sim_time=sim_time, ship_id=ship_id, reason="ship_grounded")

    affected_payees: set[str] = set()
    breached_contracts: set[str] = set()
    cancelled_contracts: set[str] = set()

    for o in conn.execute(
        """
        SELECT id, kind, payee_id, debt_id, contract_id
        FROM obligations
        WHERE status = 'open' AND (due_ship_id = ? OR payer_id = ?)
        ORDER BY created_event_seq ASC
        """,
        (ship_id, ship_id),
    ).fetchall():
        affected_payees.add(str(o["payee_id"]))
        if o["kind"] == "berth_wage":
            event_log.append(
                sim_time=sim_time,
                event_type="obligation_status_changed",
                actor_id="system",
                visibility="system",
                payload={"obligation_id": o["id"], "status": "cancelled", "reason": "ship_grounded"},
            )
            if o["contract_id"]:
                cancelled_contracts.add(str(o["contract_id"]))
        else:
            event_log.append(
                sim_time=sim_time,
                event_type="obligation_status_changed",
                actor_id="system",
                visibility="system",
                payload={"obligation_id": o["id"], "status": "defaulted", "reason": "ship_grounded"},
            )
            if o["debt_id"]:
                event_log.append(
                    sim_time=sim_time,
                    event_type="debt_defaulted",
                    actor_id="system",
                    visibility="public",
                    payload={"debt_id": o["debt_id"], "reason": "ship_grounded"},
                )
            if o["contract_id"]:
                breached_contracts.add(str(o["contract_id"]))

    for cid in sorted(cancelled_contracts):
        c_row = conn.execute("SELECT status FROM contracts WHERE id = ?", (cid,)).fetchone()
        if c_row is not None and c_row["status"] in ("offered", "signed", "active"):
            event_log.append(
                sim_time=sim_time,
                event_type="contract_ended",
                actor_id="system",
                visibility="public",
                payload={"contract_id": cid, "status": "cancelled", "reason": "ship_grounded"},
            )

    for cid in sorted(breached_contracts):
        c_row = conn.execute("SELECT status, amount FROM contracts WHERE id = ?", (cid,)).fetchone()
        if c_row is not None and c_row["status"] in ("signed", "active"):
            event_log.append(
                sim_time=sim_time,
                event_type="contract_ended",
                actor_id="system",
                visibility="public",
                payload={
                    "contract_id": cid,
                    "status": "breached",
                    "loss_recorded": int(c_row["amount"] or 0),
                    "reason": "ship_grounded",
                },
            )

    for d in conn.execute(
        "SELECT id, creditor_account_id FROM debts WHERE debtor_account_id = ? AND status = 'open' ORDER BY created_event_seq ASC",
        (ship_id,),
    ).fetchall():
        event_log.append(
            sim_time=sim_time,
            event_type="debt_defaulted",
            actor_id="system",
            visibility="public",
            payload={"debt_id": d["id"], "reason": "ship_grounded"},
        )
        affected_payees.add(str(d["creditor_account_id"]))

    for payee_id in sorted(affected_payees):
        finalize_estate_if_closed(conn, event_log, sim_time=sim_time, person_id=payee_id)

    return True


def ship_is_lost(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    ship_id: str,
    reason: str = "Lost in transit",
    outcome: str = "overdue",
    default_contracts: bool = True,
) -> bool:
    """Unified ship loss transition: a ship lost with people aboard is that many deaths.

    Claims handled:
      - pending due events: cancels all future voyage/carrier/scheduled ship events.
      - offers, holds, contracts, debts, receivables: cancels unsigned offers, defaults
        ship-contingent obligations/debts, breaches active ship contracts, and cascades
        `finalize_estate_if_closed` to deceased payees whose receivables just defaulted.
      - berths and crew lists: ends active berth jobs; removes any non-aboard crew from
        `crew_ids_json`; kills EVERY living person aboard (`people.ship_id == ship_id`) via
        `person_dies` (NPCs first, then player), settling every lost crew member's estate,
        repaying their creditors, clearing their crew slots/jobs/bunks/appointments, and
        transferring player control if the player was aboard.
      - situation roles: preserved historically; outcome runner handles dead crew gracefully.
    """
    ship = conn.execute("SELECT * FROM ships WHERE id = ?", (ship_id,)).fetchone()
    if ship is None:
        raise RefusalError(f"Unknown ship: {ship_id}")
    if ship["status"] == "lost":
        return False

    ship_name = str(ship["name"])
    aboard_rows = conn.execute(
        """
        SELECT id FROM people
        WHERE ship_id = ? AND status = 'alive'
        ORDER BY is_player ASC, id ASC
        """,
        (ship_id,),
    ).fetchall()
    aboard_ids = [str(r["id"]) for r in aboard_rows]
    aboard_set = set(aboard_ids)
    crew_ids = list(json.loads(ship["crew_ids_json"] or "[]"))
    ashore_crew = [str(cid) for cid in crew_ids if str(cid) not in aboard_set]

    event_log.append(
        sim_time=sim_time,
        event_type="ship_lost",
        actor_id="system",
        visibility="public",
        payload={"ship_id": ship_id, "reason": reason, "outcome": outcome},
    )
    _cancel_pending_ship_events(conn, event_log, sim_time=sim_time, ship_id=ship_id, reason="ship_lost")

    if default_contracts:
        breach_ship_loss_contracts(conn, event_log, sim_time=sim_time, ship_id=ship_id)
    else:
        cancel_offered_ship_contracts(conn, event_log, sim_time=sim_time, ship_id=ship_id, reason="ship_lost")

    for cid in ashore_crew:
        remove_ship_crew(
            conn,
            event_log,
            sim_time=sim_time,
            ship_id=ship_id,
            person_id=cid,
            actor_id="system",
            reason="ship_lost",
        )

    loss_cause = f"lost aboard {ship_name}"
    for pid in aboard_ids:
        p_now = conn.execute("SELECT status FROM people WHERE id = ?", (pid,)).fetchone()
        if p_now is not None and p_now["status"] == "alive":
            person_dies(
                conn,
                event_log,
                sim_time=sim_time,
                person_id=pid,
                cause=loss_cause,
                official_cause=loss_cause,
            )

    return True


def set_ship_status(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    ship_id: str,
    status: str,
    note: str | None = None,
    condition: str | None = None,
) -> bool:
    """Single router for ship status changes (sole writer of `ship_status_changed`)."""
    st = str(status).strip().lower()
    if st == "lost":
        return ship_is_lost(
            conn,
            event_log,
            sim_time=sim_time,
            ship_id=ship_id,
            reason=note or "Lost in transit",
            outcome="overdue",
            default_contracts=True,
        )
    if st == "grounded":
        return ship_grounds(
            conn,
            event_log,
            sim_time=sim_time,
            ship_id=ship_id,
            note=note or "Grounded by port authority",
        )
    if st in ("departed", "in_transit", "underway"):
        return ship_departs(conn, event_log, sim_time=sim_time, ship_id=ship_id, note=note)
    if st == "arrived":
        return ship_arrives(
            conn,
            event_log,
            sim_time=sim_time,
            ship_id=ship_id,
            condition=condition or "nominal",
            status="arrived",
            outcome="returned",
            note=note,
            settle_obligations=True,
        )
    cur_ship = conn.execute("SELECT status FROM ships WHERE id = ?", (ship_id,)).fetchone()
    if cur_ship is not None and cur_ship["status"] == "lost":
        raise RefusalError(f"Cannot transition lost ship '{ship_id}' to '{st}'")
    payload: dict[str, Any] = {"ship_id": ship_id, "status": st}
    if note is not None:
        payload["note"] = note
    if condition is not None:
        payload["condition"] = condition
    event_log.append(
        sim_time=sim_time,
        event_type="ship_status_changed",
        actor_id="system",
        visibility="public",
        payload=payload,
    )
    return True


# =====================================================================
# Voyage queue handlers (dispatchers over ship transitions)
# =====================================================================


def schedule_voyage_return(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    ship_id: str,
    after: str,
    berth_place_id: str | None = None,
    situation_id: str | None = None,
    bindings: dict[str, Any] | None = None,
    repaired: bool = False,
) -> None:
    """Schedule a voyage outcome; if the ship is still berthed, schedule its departure first."""
    due_time = add_duration_spec(sim_time, after)
    ship = conn.execute("SELECT status FROM ships WHERE id = ?", (ship_id,)).fetchone()
    if ship is not None and ship["status"] in ("berthed", "docked"):
        dep_secs = min(48 * 3600, max(60, parse_duration_seconds(after) // 4))
        dep_time = add_duration(sim_time, minutes=max(1, dep_secs // 60))
        if dep_time < due_time:
            schedule_due_event(
                event_log,
                sim_time=sim_time,
                due_id=f"voyage:{ship_id}:depart:{dep_time}",
                due_time=dep_time,
                priority=PRIORITY_SHIP,
                kind="ship_voyage_depart",
                payload={"ship_id": ship_id, "expected_return_at": due_time},
            )
    schedule_due_event(
        event_log,
        sim_time=sim_time,
        due_id=f"voyage:{ship_id}:return:{due_time}",
        due_time=due_time,
        priority=PRIORITY_PRESSURE,
        kind="voyage_outcome",
        payload={
            "ship_id": ship_id,
            "berth_place_id": berth_place_id,
            "situation_id": situation_id,
            "bindings": bindings or {},
            "repaired": bool(repaired),
        },
        situation_id=None,
    )


def handle_voyage_depart(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    due_time: str,
    payload: dict[str, Any],
) -> None:
    sid = payload["ship_id"]
    ship = conn.execute("SELECT status FROM ships WHERE id = ?", (sid,)).fetchone()
    if ship is None or ship["status"] not in ("berthed", "docked"):
        return
    ship_departs(
        conn,
        event_log,
        sim_time=due_time,
        ship_id=sid,
        expected_return_at=payload.get("expected_return_at"),
    )


def handle_carrier_depart(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    due_time: str,
    payload: dict[str, Any],
) -> None:
    """Scheduled carrier departure via the unified ship_departs transition."""
    sid = payload["ship_id"]
    ship = conn.execute("SELECT status FROM ships WHERE id = ?", (sid,)).fetchone()
    if ship is None or ship["status"] in ("lost", "grounded"):
        return
    cycle_hours = int(payload["cycle_hours"])
    in_dock_hours = int(payload["in_dock_hours"])
    voyage_h = max(24, cycle_hours - in_dock_hours)
    arrive_time = add_duration(due_time, hours=voyage_h)
    ship_departs(
        conn,
        event_log,
        sim_time=due_time,
        ship_id=sid,
        expected_return_at=arrive_time,
    )
    schedule_due_event(
        event_log,
        sim_time=due_time,
        due_id=f"ship:{sid}:arrive:{payload['cycle_index']}",
        due_time=arrive_time,
        priority=PRIORITY_SHIP,
        kind="ship_carrier_arrive",
        payload=payload,
    )


def handle_carrier_arrive(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    due_time: str,
    payload: dict[str, Any],
) -> None:
    """Scheduled carrier arrival via the unified ship_arrives transition + next cycle."""
    sid = payload["ship_id"]
    ship = conn.execute("SELECT status, departed_at FROM ships WHERE id = ?", (sid,)).fetchone()
    if ship is None or ship["status"] in ("lost", "grounded") or not ship["departed_at"]:
        return
    ship_arrives(
        conn,
        event_log,
        sim_time=due_time,
        ship_id=sid,
        status="berthed",
        condition="nominal",
        outcome="returned",
        settle_obligations=True,
    )
    next_idx = int(payload["cycle_index"]) + 1
    next_dep = add_duration(due_time, hours=int(payload["in_dock_hours"]))
    schedule_due_event(
        event_log,
        sim_time=due_time,
        due_id=f"ship:{sid}:depart:{next_idx}",
        due_time=next_dep,
        priority=PRIORITY_SHIP,
        kind="ship_carrier_depart",
        payload={
            "ship_id": sid,
            "cycle_index": next_idx,
            "cycle_hours": int(payload["cycle_hours"]),
            "in_dock_hours": int(payload["in_dock_hours"]),
        },
    )


def handle_independent_depart(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    due_time: str,
    payload: dict[str, Any],
) -> None:
    """Independent ship departure triggered by a booked berth (Iron Lantern, Second Thought, etc.)."""
    sid = str(payload["ship_id"])
    ship = conn.execute("SELECT * FROM ships WHERE id = ?", (sid,)).fetchone()
    if ship is None or ship["status"] not in ("berthed", "docked"):
        return
    # Do not depart Second Thought out from under an active salvage run; defer 24h cleanly.
    if sid == "second-thought":
        try:
            active_run = conn.execute(
                "SELECT 1 FROM salvage_runs WHERE status = 'active' LIMIT 1"
            ).fetchone()
        except sqlite3.OperationalError:
            active_run = None
        if active_run is not None:
            next_t = add_duration(due_time, hours=24)
            schedule_due_event(
                event_log,
                sim_time=due_time,
                due_id=f"ship:{sid}:independent_depart:{next_t}",
                due_time=next_t,
                priority=PRIORITY_SHIP,
                kind="ship_independent_depart",
                payload=payload,
            )
            return

    voyage_hours = max(24, int(payload.get("voyage_hours") or ship["voyage_hours"] or 336))
    arrive_time = add_duration(due_time, hours=voyage_hours)
    ship_departs(
        conn,
        event_log,
        sim_time=due_time,
        ship_id=sid,
        expected_return_at=arrive_time,
    )
    schedule_due_event(
        event_log,
        sim_time=due_time,
        due_id=f"ship:{sid}:independent_arrive:{arrive_time}",
        due_time=arrive_time,
        priority=PRIORITY_SHIP,
        kind="ship_independent_arrive",
        payload={"ship_id": sid},
    )


def handle_independent_arrive(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    due_time: str,
    payload: dict[str, Any],
) -> None:
    """Independent ship return via unified ship_arrives + berth wage settlement."""
    sid = str(payload["ship_id"])
    ship = conn.execute("SELECT status, departed_at FROM ships WHERE id = ?", (sid,)).fetchone()
    if ship is None or ship["status"] in ("lost", "grounded") or not ship["departed_at"]:
        return
    ship_arrives(
        conn,
        event_log,
        sim_time=due_time,
        ship_id=sid,
        status="berthed",
        condition="nominal",
        outcome="returned",
        settle_obligations=True,
    )


def handle_voyage_outcome(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    due_time: str,
    payload: dict[str, Any],
) -> None:
    """Resolve a deterministic voyage return/loss roll via unified ship transitions."""
    sid = payload["ship_id"]
    ship = conn.execute("SELECT * FROM ships WHERE id = ?", (sid,)).fetchone()
    if ship is None or ship["status"] in ("grounded", "lost"):
        return
    seed = int(get_meta(conn, "seed", "1") or "1")
    repaired = bool(payload.get("repaired"))
    roll = deterministic_float(seed, sid, "voyage_outcome", "repaired" if repaired else "unrepaired")
    threshold = 0.80 if repaired else 0.50
    returned = roll < threshold
    outcome = "returned" if returned else "overdue"
    event_log.append(
        sim_time=due_time,
        event_type="chance_rolled",
        actor_id="system",
        visibility="system",
        payload={
            "domain": "voyage_outcome",
            "ship_id": sid,
            "seed": seed,
            "roll": roll,
            "repaired": repaired,
            "selected_outcome": outcome,
        },
    )
    berth = payload.get("berth_place_id") or ship["berth_place_id"]
    port_place = (
        "port-office"
        if conn.execute("SELECT 1 FROM places WHERE id = 'port-office'").fetchone()
        else berth
    )
    if returned:
        ship_arrives(
            conn,
            event_log,
            sim_time=due_time,
            ship_id=sid,
            berth_place_id=berth,
            condition="nominal",
            status="arrived",
            outcome="returned",
            settle_obligations=True,
        )
        if conn.execute("SELECT 1 FROM facts WHERE id = 'trace-margin-returned'").fetchone():
            event_log.append(
                sim_time=due_time,
                event_type="trace_added",
                actor_id="system",
                location_id=port_place,
                visibility="public",
                payload={
                    "trace_id": f"trace-{sid}-returned",
                    "situation_id": payload.get("situation_id"),
                    "place_id": port_place,
                    "channel": "filing",
                    "visibility": "public",
                    "title": f"Arrival logged: {ship['name']}",
                    "summary": f"{ship['name']} returned to Ceres after its nine-week run.",
                    "reveals_fact_id": "trace-margin-returned",
                },
            )
    else:
        ship_is_lost(
            conn,
            event_log,
            sim_time=due_time,
            ship_id=sid,
            reason="Failed to return from voyage",
            outcome="overdue",
            default_contracts=True,
        )
        if conn.execute("SELECT 1 FROM facts WHERE id = 'trace-margin-overdue'").fetchone():
            event_log.append(
                sim_time=due_time,
                event_type="trace_added",
                actor_id="system",
                location_id=port_place,
                visibility="public",
                payload={
                    "trace_id": f"trace-{sid}-overdue",
                    "situation_id": payload.get("situation_id"),
                    "place_id": port_place,
                    "channel": "filing",
                    "visibility": "public",
                    "title": f"Overdue notice: {ship['name']}",
                    "summary": f"{ship['name']} is overdue and presumed lost in transit.",
                    "reveals_fact_id": "trace-margin-overdue",
                },
            )


# =====================================================================
# Compatibility aliases (single implementation lives above)
# =====================================================================

process_person_death = person_dies
depart_ship = ship_departs
arrive_ship = ship_arrives
ground_ship = ship_grounds
lose_ship = ship_is_lost
cancel_pending_ship_events = _cancel_pending_ship_events

__all__ = [
    # Person transitions
    "person_dies",
    "person_goes_missing",
    "person_boards_ship",
    "person_disembarks_ship",
    "person_leaves_workplace",
    "person_becomes_player",
    # Crew & berth transitions
    "add_ship_crew",
    "remove_ship_crew",
    "book_ship_berth",
    "release_ship_berth",
    # Ship transitions
    "ship_departs",
    "ship_arrives",
    "ship_grounds",
    "ship_is_lost",
    "set_person_life_status",
    "set_ship_status",
    # Appointment/promise named hooks
    "on_person_dies_appointments_and_promises",
    "on_person_boards_ship_appointments_and_promises",
    "on_person_leaves_workplace_appointments_and_promises",
    "on_person_becomes_player_appointments_and_promises",
    # Voyage queue handlers
    "schedule_voyage_return",
    "handle_voyage_depart",
    "handle_carrier_depart",
    "handle_carrier_arrive",
    "handle_independent_depart",
    "handle_independent_arrive",
    "handle_voyage_outcome",
    # Compatibility aliases
    "process_person_death",
    "depart_ship",
    "arrive_ship",
    "ground_ship",
    "lose_ship",
    "cancel_pending_ship_events",
]
