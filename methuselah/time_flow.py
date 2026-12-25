"""Unified time-advancement, live completion re-checks, and shift attendance rules (Part C).

Every timed command (`wait`, `move`, `act`, `job work`, delivery, and real-clock catch-up)
advances simulation time through `spend_time`. That guarantees:
- Pending player decision gates are respected and never silently consumed.
- Obsolete contract decision stops are cancelled on every closure path.
- Actor liveness/identity, location, deadlines, and live preconditions are re-checked at completion.
- Shift completion passes through one shared hook (`complete_shift`) requiring continuous attendance.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any, Callable

from methuselah.clock import (
    DEFAULT_START_TIME,
    add_duration,
    format_human_time,
    format_sim_time,
    parse_sim_time,
    seconds_between,
)
from methuselah.events import EventLog
from methuselah.gateways import SHIP_DEPARTURE_EVENT_KINDS
from methuselah.knowledge import get_attribute
from methuselah.ledger import account_balance
from methuselah.lodging import living_work_multiplier, next_morning_0600, verify_lodging
from methuselah.obligations import (
    check_berth_conflict,
    check_employer_solvency_for_job,
    create_obligation,
    pay_obligation,
    settle_shift_wages,
)
from methuselah.operations import RefusalError
from methuselah.refs import person_ref_token
from methuselah.skills import (
    check_job_proof,
    effective_skill_rank,
    maybe_grant_reference,
    record_skill_practice,
    select_shift_events,
    skill_pay_multiplier,
    time_of_day_bucket,
)
from methuselah.queue import (
    PRIORITY_OBLIGATION,
    cancel_due_event,
    cancel_pending_by_prefix,
    next_due_event,
    schedule_due_event,
)
from methuselah.world import effective_person_location, format_open_hours, get_meta, is_place_open

# Optional wage payout hook type for obligations.py integration:
#   hook(conn, event_log, *, job, person_id, sim_time) -> None
WagePayoutHook = Callable[..., None]


def shift_attended_minutes(
    conn: sqlite3.Connection,
    job: sqlite3.Row,
    person_id: str,
    sim_time: str,
) -> int:
    """Derive attended minutes on an active shift from continuous presence since `job_taken`."""
    total_min = max(1, int(job["duration_hours"]) * 60)
    recorded = int(job["minutes_worked"] or 0)
    taken_row = conn.execute(
        """
        SELECT sim_time FROM events
        WHERE event_type = 'job_taken' AND actor_id = ?
          AND json_extract(payload_json, '$.job_id') = ?
        ORDER BY seq DESC LIMIT 1
        """,
        (person_id, job["id"]),
    ).fetchone()
    if taken_row is None:
        return min(total_min, max(0, recorded))
    elapsed = max(0, seconds_between(taken_row["sim_time"], sim_time) // 60)
    return min(total_min, max(recorded, elapsed))


def ensure_shift_completion_scheduled(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    job_id: str,
    person_id: str,
    sim_time: str,
    remaining_minutes: int,
) -> str:
    """Ensure exactly one pending shift-completion due event exists for an active shift."""
    pending = conn.execute(
        """
        SELECT id, due_time FROM due_events
        WHERE id LIKE ? AND status = 'pending'
        ORDER BY due_time ASC, id ASC LIMIT 1
        """,
        (f"job:{job_id}:shift:%",),
    ).fetchone()
    if pending is not None:
        return str(pending["due_time"])
    target_time = add_duration(sim_time, minutes=max(0, int(remaining_minutes)))
    due_id = f"job:{job_id}:shift:{sim_time}"
    schedule_due_event(
        event_log,
        sim_time=sim_time,
        due_id=due_id,
        due_time=target_time,
        priority=PRIORITY_OBLIGATION,
        kind="job_shift_complete",
        payload={"job_id": job_id, "person_id": person_id},
    )
    return target_time


def check_place_open_for_span(
    place_row: sqlite3.Row | None,
    start_time: str,
    minutes: int,
) -> tuple[bool, str]:
    """Return (True, '') iff place_row stays open across [start_time, start_time + minutes)."""
    if place_row is None or minutes <= 0:
        return True, ""
    step = 0
    end_check = max(0, minutes - 1)
    while True:
        check_ts = add_duration(start_time, minutes=min(step, end_check))
        ok, _ = is_place_open(place_row, check_ts)
        if not ok:
            return False, (
                f"{place_row['name']} is closed during that shift "
                f"(open {format_open_hours(place_row['open_hours_json'])})"
            )
        if step >= end_check:
            break
        step = min(step + 30, end_check)
    return True, ""


def check_job_slot_and_window(
    conn: sqlite3.Connection,
    job: sqlite3.Row,
    sim_time: str,
    *,
    person_id: str | None = None,
    remaining_minutes: int | None = None,
) -> None:
    """Enforce job expiry, non-self employment, employer liveness, daily slot limits, and open-hours windows."""
    if job["status"] == "expired" or (job["due_at"] and sim_time > job["due_at"]):
        raise RefusalError(f"Offer '{job['title']}' has expired")
    if person_id is not None and job["employer_id"] == person_id:
        raise RefusalError(f"You cannot hire yourself for your own job '{job['title']}'")
    emp_row = conn.execute(
        "SELECT status, name FROM people WHERE id = ?",
        (job["employer_id"],),
    ).fetchone()
    if emp_row is not None and emp_row["status"] != "alive":
        raise RefusalError(f"Offer '{job['title']}' is closed because {emp_row['name']} is no longer alive")
    if job["job_kind"] == "shift":
        today = sim_time[:10]
        max_day = int(job["max_per_day"] or 1)
        done_today = (
            int(job["completed_today_count"] or 0)
            if job["last_completed_day"] == today
            else 0
        )
        if done_today >= max_day:
            last_ev = conn.execute(
                """
                SELECT sim_time FROM events
                WHERE event_type = 'job_worked'
                  AND json_extract(payload_json, '$.job_id') = ?
                  AND substr(sim_time, 1, 10) = ?
                ORDER BY seq DESC LIMIT 1
                """,
                (job["id"], today),
            ).fetchone()
            if last_ev is not None:
                shift_start = add_duration(str(last_ev["sim_time"]), hours=-int(job["duration_hours"] or 4))
                real_slot = time_of_day_bucket(shift_start)
            else:
                real_slot = time_of_day_bucket(sim_time)
            raise RefusalError(
                f"You have already worked today's {real_slot} shift ({done_today}/{max_day}); "
                f"the next slot opens tomorrow"
            )
        if int(job["open_hours_required"] or 0):
            place_row = conn.execute(
                "SELECT * FROM places WHERE id = ?", (job["location_id"],)
            ).fetchone()
            span = remaining_minutes if remaining_minutes is not None else int(job["duration_hours"]) * 60
            ok, reason = check_place_open_for_span(place_row, sim_time, span)
            if not ok:
                raise RefusalError(reason)


def validate_job_take(
    conn: sqlite3.Connection,
    job: sqlite3.Row | None,
    *,
    player_row: sqlite3.Row,
    sim_time: str,
) -> None:
    """Single shared precondition validator for both `propose_job_take` and `confirm(job_take)`."""
    if player_row["status"] != "alive":
        raise RefusalError("Cannot take jobs while deceased")
    if job is None or job["status"] != "open":
        jid = job["id"] if job is not None else "unknown"
        raise RefusalError(f"Job '{jid}' is no longer open")
    pid = str(player_row["id"])
    from methuselah.deeds import check_hire

    check_hire(conn, pid, job, sim_time)
    check_job_slot_and_window(conn, job, sim_time, person_id=pid)
    proof_ok, missing_proof = check_job_proof(conn, job, pid, sim_time)
    if not proof_ok:
        raise RefusalError(
            f"You lack the required proof for '{job['title']}': needs {'; '.join(missing_proof)}"
        )
    if job["job_kind"] in ("shift", "delivery"):
        sk_id = job["skill_id"] if "skill_id" in job.keys() else None
        est_rank = effective_skill_rank(conn, pid, str(sk_id), sim_time) if sk_id else "novice"
        est_pay = int(round(int(job["pay"] or 0) * skill_pay_multiplier(est_rank))) if sk_id else int(job["pay"] or 0)
        check_employer_solvency_for_job(conn, job, estimated_pay=est_pay)
    if job["job_kind"] == "shift":
        if player_row["ship_id"] is not None:
            raise RefusalError(f"Cannot take station shift '{job['title']}' while aboard ship")
        if player_row["location_id"] != job["location_id"]:
            place_row = conn.execute(
                "SELECT name FROM places WHERE id = ?",
                (job["location_id"],),
            ).fetchone()
            place_label = (
                f"{place_row['name']} ({job['location_id']})"
                if place_row is not None
                else str(job["location_id"])
            )
            raise RefusalError(f"You must be at {place_label} to take '{job['title']}'")
        existing_shift = conn.execute(
            """
            SELECT id, title FROM jobs
            WHERE status = 'active' AND job_kind = 'shift' AND holder_id = ?
            ORDER BY created_event_seq ASC LIMIT 1
            """,
            (pid,),
        ).fetchone()
        if existing_shift is not None:
            raise RefusalError(
                f"You already have an active shift ('{existing_shift['title']}'); "
                f"finish or quit it before taking another"
            )
    if job["job_kind"] == "berth" and job["subject_id"]:
        ship = conn.execute(
            "SELECT status, name FROM ships WHERE id = ?",
            (job["subject_id"],),
        ).fetchone()
        if ship is None or ship["status"] not in ("berthed", "docked"):
            sname = ship["name"] if ship is not None else str(job["subject_id"])
            sstatus = ship["status"] if ship is not None else "unknown"
            raise RefusalError(
                f"{sname} is not berthed and cannot take new hands (status: {sstatus})"
            )
        check_berth_conflict(conn, str(job["subject_id"]), pid)


def clear_contract_decision_stops(
    event_log: EventLog,
    *,
    contract_id: str,
    sim_time: str,
    reason: str,
) -> None:
    """Cancel any pending player decision pause associated with contract_id."""
    cancel_due_event(
        event_log,
        sim_time=sim_time,
        due_id=f"contract:{contract_id}:decision_pause",
        reason=reason,
    )


def shift_early_leave_terms(
    conn: sqlite3.Connection,
    job: sqlite3.Row,
    person_id: str,
    sim_time: str,
) -> dict[str, Any]:
    """Compute exact remaining time, pro-rata pay (from job.partial_pay), and boss trust impact."""
    duration_hours = max(1, int(job["duration_hours"] or 1))
    total_min = duration_hours * 60
    worked_min = shift_attended_minutes(conn, job, person_id, sim_time)
    remaining_min = max(0, total_min - worked_min)

    base_pay = int(job["pay"] or 0)
    skill_id = job["skill_id"] if "skill_id" in job.keys() else None
    rank_now = effective_skill_rank(conn, person_id, str(skill_id), sim_time) if skill_id else "novice"
    full_pay = int(round(base_pay * skill_pay_multiplier(rank_now))) if skill_id else base_pay

    partial_allowed = bool(job["partial_pay"]) if "partial_pay" in job.keys() else False
    completed_hours = worked_min // 60
    if partial_allowed and completed_hours >= 1 and remaining_min > 0:
        partial_pay_now = int((full_pay * completed_hours) // duration_hours)
    else:
        partial_pay_now = 0
    lost_pay = max(0, full_pay - partial_pay_now)
    includes_meal = bool(job["meal_included"])

    pending = conn.execute(
        """
        SELECT due_time FROM due_events
        WHERE id LIKE ? AND status = 'pending'
        ORDER BY due_time ASC, id ASC LIMIT 1
        """,
        (f"job:{job['id']}:shift:%",),
    ).fetchone()
    ends_at = str(pending["due_time"]) if pending is not None else add_duration(sim_time, minutes=remaining_min)

    boss_trust_delta = -4 if worked_min >= 60 else -6
    return {
        "job_id": str(job["id"]),
        "title": str(job["title"]),
        "location_id": str(job["location_id"]),
        "employer_id": str(job["employer_id"]),
        "duration_hours": duration_hours,
        "worked_minutes": worked_min,
        "remaining_minutes": remaining_min,
        "ends_at": ends_at,
        "full_pay": full_pay,
        "partial_pay_allowed": partial_allowed,
        "completed_hours": completed_hours,
        "partial_pay_if_leave_now": partial_pay_now,
        "lost_pay_if_leave_now": lost_pay,
        "includes_meal": includes_meal,
        "boss_trust_delta": boss_trust_delta,
        "paused": worked_min > 0 and remaining_min > 0,
    }


def _fmt_minutes_human(minutes: int) -> str:
    m = max(0, int(minutes))
    h, rem = divmod(m, 60)
    if h and rem:
        return f"{h}h {rem}m"
    if h:
        return f"{h}h"
    return f"{rem}m"


def forfeit_unattended_shifts(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    new_place_id: str,
    sim_time: str,
    pay_partial_for_hours: bool = True,
    details_out: list[dict[str, Any]] | None = None,
    reason: str = "left_workplace",
) -> list[str]:
    """End any active shift when its holder leaves the workplace.

    Where the job's own data allows partial hourly pay (`partial_pay = 1`) and the worker
    has completed at least 1 full hour before walking off, pays pro-rata wages via the
    obligations path; always records the boss's reaction and trust impact.
    """
    rows = conn.execute(
        """
        SELECT * FROM jobs
        WHERE status = 'active' AND job_kind = 'shift' AND holder_id = ? AND location_id != ?
        ORDER BY created_event_seq ASC
        """,
        (person_id, new_place_id),
    ).fetchall()
    forfeited: list[str] = []
    for job in rows:
        jid = str(job["id"])
        terms = shift_early_leave_terms(conn, job, person_id, sim_time)
        cancel_pending_by_prefix(
            conn, event_log, sim_time=sim_time, prefix=f"job:{jid}:shift:", reason=reason
        )
        next_status = "open" if int(job["repeatable"] or 0) else "abandoned"
        if job["due_at"] and sim_time > job["due_at"]:
            next_status = "expired"

        partial_wage = terms["partial_pay_if_leave_now"] if pay_partial_for_hours else 0
        if partial_wage > 0:
            obl_id = create_obligation(
                conn,
                event_log,
                sim_time=sim_time,
                obligation_id=f"obl:shift_partial:{jid}:{person_id}:{sim_time}",
                kind="shift_wage",
                payer_id=job["employer_id"],
                payee_id=person_id,
                amount=partial_wage,
                due_kind="immediate",
                job_id=jid,
                reason=f"Partial wages ({terms['completed_hours']}h) for {job['title']}",
            )
            pay_obligation(
                conn,
                event_log,
                sim_time=sim_time,
                obligation_id=obl_id,
                description=f"Partial wages ({terms['completed_hours']}h) for {job['title']}",
                entry_type="wages",
                actor_id=job["employer_id"],
                location_id=job["location_id"],
                allow_default=True,
            )

        emp_id = str(job["employer_id"] or "")
        emp_tok = person_ref_token(emp_id) if emp_id else "the boss"
        trust_delta = 0
        if emp_id and emp_id != person_id and terms["remaining_minutes"] > 0:
            emp_row = conn.execute("SELECT status FROM people WHERE id = ?", (emp_id,)).fetchone()
            if emp_row is not None and emp_row["status"] == "alive":
                from methuselah.gateways import change_trust

                trust_delta = terms["boss_trust_delta"]
                change_trust(
                    conn,
                    event_log,
                    sim_time=sim_time,
                    npc_id=emp_id,
                    target_id=person_id,
                    delta=trust_delta,
                    note=f"Walked off {job['title']} with {_fmt_minutes_human(terms['remaining_minutes'])} left",
                    location_id=job["location_id"],
                    actor_id=emp_id,
                    visibility="private",
                    source="shift_walkoff",
                )

        if partial_wage > 0:
            employer_reaction = (
                f"{emp_tok} paid {partial_wage} scrip for {terms['completed_hours']}h worked "
                f"(out of {terms['full_pay']} scrip) and took a dim view of leaving with "
                f"{_fmt_minutes_human(terms['remaining_minutes'])} still on the clock."
            )
            outcome_note = (
                f"Left workplace at {format_human_time(sim_time)} with "
                f"{_fmt_minutes_human(terms['remaining_minutes'])} left; paid {partial_wage} scrip for "
                f"{terms['completed_hours']}h worked."
            )
        else:
            meal_bit = " and no meal" if terms["includes_meal"] else ""
            employer_reaction = (
                f"{emp_tok} paid nothing{meal_bit} for the unfinished shift and was displeased "
                f"you walked off with {_fmt_minutes_human(terms['remaining_minutes'])} left."
            )
            outcome_note = (
                f"Left workplace at {format_human_time(sim_time)} with "
                f"{_fmt_minutes_human(terms['remaining_minutes'])} left; shift forfeited (0 scrip)."
            )

        event_log.append(
            sim_time=sim_time,
            event_type="job_ended",
            actor_id=person_id,
            location_id=job["location_id"],
            visibility="public",
            payload={
                "job_id": jid,
                "status": next_status,
                "reason": reason,
                "worked_minutes": terms["worked_minutes"],
                "remaining_minutes": terms["remaining_minutes"],
                "partial_pay": partial_wage,
                "employer_reaction": employer_reaction,
                "outcome_note": outcome_note,
            },
        )
        event_log.append(
            sim_time=sim_time,
            event_type="person_job_changed",
            actor_id=person_id,
            location_id=job["location_id"],
            visibility="public",
            payload={"person_id": person_id, "title": None, "place_id": None, "pay": 0},
        )
        event_log.append(
            sim_time=sim_time,
            event_type="attribute_set",
            actor_id="system",
            visibility="system",
            payload={
                "subject_id": job["employer_id"],
                "key": f"job_outcome:{jid}",
                "value": {
                    "status": "left_early",
                    "at": sim_time,
                    "by": person_id,
                    "worked_minutes": terms["worked_minutes"],
                    "remaining_minutes": terms["remaining_minutes"],
                    "partial_pay": partial_wage,
                },
            },
        )
        if emp_id and emp_id != person_id and terms["remaining_minutes"] > 0:
            from methuselah.deeds import let_down

            let_down(conn, event_log, npc_id=emp_id, player_id=person_id, now=sim_time, kind="walked out",
                     did=f"walked out of a shift with {_fmt_minutes_human(terms['remaining_minutes'])} to go", place=str(job["location_id"]))
        if details_out is not None:
            details_out.append(
                {
                    "job_id": jid,
                    "title": terms["title"],
                    "employer_id": emp_id,
                    "employer": emp_tok,
                    "worked_minutes": terms["worked_minutes"],
                    "remaining_minutes": terms["remaining_minutes"],
                    "partial_pay_allowed": terms["partial_pay_allowed"],
                    "partial_pay": partial_wage,
                    "full_pay": terms["full_pay"],
                    "lost_meal": terms["includes_meal"],
                    "employer_reaction": employer_reaction,
                }
            )
        forfeited.append(jid)
    return forfeited


def on_person_leaves_workplace_shifts(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    new_place_id: str,
    sim_time: str,
    details_out: list[dict[str, Any]] | None = None,
) -> list[str]:
    """Transition handler: leaving a workplace ends any active station shift there (with partial pay where allowed)."""
    return forfeit_unattended_shifts(
        conn,
        event_log,
        person_id=person_id,
        new_place_id=new_place_id,
        sim_time=sim_time,
        pay_partial_for_hours=True,
        details_out=details_out,
    )


def on_person_boards_ship_shifts(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    ship_id: str,
    sim_time: str,
) -> list[str]:
    """Transition handler: boarding a departing ship forfeits any active station shift."""
    return forfeit_unattended_shifts(
        conn,
        event_log,
        person_id=person_id,
        new_place_id=f"ship:{ship_id}",
        sim_time=sim_time,
        pay_partial_for_hours=False,
    )


def _player_committed_to_request(
    conn: sqlite3.Connection,
    *,
    player_id: str,
    npc_id: str,
    request_id: str,
    rd: dict[str, Any],
) -> bool:
    """Return True only when this player has actually accepted/committed to a raised errand.

    Merely hearing an NPC mention an errand in passing must NEVER trigger bedtime/wait warnings.
    Counts as committed if:
      - a pending `request_do` proposal exists for this request_id, OR
      - the player holds an open promise to this NPC, OR
      - this is step >= 2 of a thread where the player already completed/failed an earlier step.
    """
    exp = conn.execute(
        """
        SELECT status, seen_via FROM player_request_log
        WHERE player_id = ? AND request_id = ? LIMIT 1
        """,
        (player_id, request_id),
    ).fetchone()
    if exp is None or str(exp["status"]) != "raised":
        return False

    # 1. Pending proposal for this request_id
    for prow in conn.execute(
        "SELECT params_json FROM proposals WHERE status = 'pending' AND action_type = 'request_do'"
    ).fetchall():
        try:
            pp = json.loads(prow["params_json"] or "{}")
            if str(pp.get("request_id") or "") == request_id:
                return True
        except (ValueError, TypeError):
            continue

    # 2. Open promise from player to this NPC
    prom = conn.execute(
        "SELECT 1 FROM promises WHERE promiser_id = ? AND promisee_id = ? AND status = 'open' LIMIT 1",
        (player_id, npc_id),
    ).fetchone()
    if prom is not None:
        return True

    # 3. Step >= 2 of a thread where this player actively engaged in an earlier step
    if int(rd.get("step", 1) or 1) >= 2:
        prior = conn.execute(
            """
            SELECT 1 FROM player_request_log
            WHERE player_id = ? AND person_id = ? AND status IN ('done', 'failed')
            LIMIT 1
            """,
            (player_id, npc_id),
        ).fetchone()
        if prior is not None:
            return True

    return False


def active_commitments_summary(
    conn: sqlite3.Connection,
    player_id: str,
    sim_time: str,
) -> list[dict[str, Any]]:
    """Return a player-safe summary of all currently active commitments from engine tables."""
    items: list[dict[str, Any]] = []
    today = sim_time[:10]

    # 1. Active shifts & deliveries
    for job in conn.execute(
        "SELECT * FROM jobs WHERE status = 'active' AND holder_id = ? ORDER BY created_event_seq ASC",
        (player_id,),
    ).fetchall():
        kind = str(job["job_kind"])
        if kind == "shift":
            terms = shift_early_leave_terms(conn, job, player_id, sim_time)
            items.append(
                {
                    "kind": "shift",
                    "key": f"shift:{job['id']}",
                    "job_id": str(job["id"]),
                    "title": terms["title"],
                    "place_id": terms["location_id"],
                    "employer": person_ref_token(terms["employer_id"]),
                    "minutes_worked": terms["worked_minutes"],
                    "minutes_remaining": terms["remaining_minutes"],
                    "ends_at": terms["ends_at"],
                    "full_pay": terms["full_pay"],
                    "partial_pay_allowed": terms["partial_pay_allowed"],
                    "partial_pay_if_leave_now": terms["partial_pay_if_leave_now"],
                    "includes_meal": terms["includes_meal"],
                    "paused": terms["paused"],
                }
            )
        elif kind == "delivery" and job["due_at"]:
            items.append(
                {
                    "kind": "delivery",
                    "key": f"delivery:{job['id']}",
                    "job_id": str(job["id"]),
                    "title": str(job["title"]),
                    "destination": str(job["destination_place_id"] or job["location_id"]),
                    "pay": int(job["pay"] or 0),
                    "due_at": str(job["due_at"]),
                }
            )
        elif kind == "berth" and job["subject_id"]:
            ship = conn.execute("SELECT * FROM ships WHERE id = ?", (job["subject_id"],)).fetchone()
            if ship is not None and ship["status"] in ("berthed", "docked"):
                dep_placeholders = ",".join("?" for _ in SHIP_DEPARTURE_EVENT_KINDS)
                dep = conn.execute(
                    f"""
                    SELECT due_time FROM due_events
                    WHERE status = 'pending' AND kind IN ({dep_placeholders})
                      AND json_extract(payload_json, '$.ship_id') = ?
                    ORDER BY due_time ASC LIMIT 1
                    """,
                    (*SHIP_DEPARTURE_EVENT_KINDS, ship["id"]),
                ).fetchone()
                if dep is not None:
                    items.append(
                        {
                            "kind": "passage",
                            "key": f"passage:{ship['id']}:{dep['due_time']}",
                            "ship_id": str(ship["id"]),
                            "ship_name": str(ship["name"]),
                            "destination": str(ship["destination"] or ""),
                            "berth_place_id": str(ship["berth_place_id"] or ""),
                            "departs_at": str(dep["due_time"]),
                        }
                    )

    # 2. Enrolled courses (drill days / practical exam)
    from methuselah.courses import course_catalog

    catalog = course_catalog(conn)
    for enr in conn.execute(
        "SELECT * FROM course_enrollments WHERE person_id = ? AND status = 'enrolled' ORDER BY enrolled_at ASC",
        (player_id,),
    ).fetchall():
        cid = str(enr["course_id"])
        cdef = catalog.get(cid)
        if not cdef:
            continue
        drills_done = int(enr["drills_done"] or 0)
        drills_req = int(enr["drills_required"] or 0)
        needs_drill = drills_done < drills_req
        items.append(
            {
                "kind": "course_drill" if needs_drill else "course_exam",
                "key": f"course:{cid}:{today}",
                "course_id": cid,
                "course_name": str(cdef["name"]),
                "location_id": str(cdef["location_id"]),
                "drills_done": drills_done,
                "drills_required": drills_req,
                "done_today": str(enr["last_drill_day"] or "") == today if needs_drill else False,
                "span_minutes": int(cdef.get("drill_hours", 4)) * 60 if needs_drill else int(cdef.get("exam_minutes", 120)),
            }
        )

    # 3. Active apprenticeships
    for appr in conn.execute(
        """
        SELECT * FROM apprenticeships
        WHERE status = 'active' AND (master_id = ? OR apprentice_id = ?)
        ORDER BY started_at ASC
        """,
        (player_id, player_id),
    ).fetchall():
        other_id = str(appr["master_id"]) if str(appr["apprentice_id"]) == player_id else str(appr["apprentice_id"])
        other = conn.execute("SELECT status FROM people WHERE id = ?", (other_id,)).fetchone()
        if other is None or other["status"] != "alive":
            continue
        items.append(
            {
                "kind": "apprenticeship",
                "key": f"apprenticeship:{appr['id']}:{today}",
                "apprenticeship_id": str(appr["id"]),
                "skill_id": str(appr["skill_id"]),
                "other_person": person_ref_token(other_id),
                "sessions_done": int(appr["sessions_done"] or 0),
                "done_today": str(appr["last_session_day"] or "") == today,
                "session_hours": 3,
            }
        )

    # 4. Raised life-thread steps in progress (ONLY when actually accepted/committed by this player!)
    from methuselah.details_and_requests import find_request_by_id, is_request_active_now

    for rrow in conn.execute(
        "SELECT request_id, person_id FROM person_requests WHERE status = 'raised' ORDER BY updated_event_seq ASC"
    ).fetchall():
        rid = str(rrow["request_id"])
        found = find_request_by_id(conn, rid)
        if found is None:
            continue
        npc_row, rd = found
        if npc_row["status"] != "alive":
            continue
        if not _player_committed_to_request(
            conn, player_id=player_id, npc_id=str(npc_row["id"]), request_id=rid, rd=rd
        ):
            continue
        drift_ev = conn.execute(
            "SELECT due_time FROM due_events WHERE id = ? AND status = 'pending' LIMIT 1",
            (f"thread_drift:{rid}",),
        ).fetchone()
        wa = rd.get("when_active") if isinstance(rd.get("when_active"), dict) else {}
        req_place = str(wa.get("place") or "")
        win_open_now = bool(wa) and is_request_active_now(
            rd, place_id=req_place or str(npc_row["location_id"]), sim_time=sim_time
        )
        items.append(
            {
                "kind": "life_thread",
                "key": f"thread:{rid}",
                "request_id": rid,
                "title": str(rd.get("title") or rid),
                "person": person_ref_token(str(npc_row["id"])),
                "drift_at": str(drift_ev["due_time"]) if drift_ev is not None else None,
                "window_open_now": win_open_now,
                "window_closes_at": str(wa.get("to")) if (win_open_now and wa.get("to")) else None,
            }
        )

    # 5. Active salvage run out at a wreck
    from methuselah.salvage import active_run_view

    srun = active_run_view(conn, player_id, sim_time)
    if srun is not None:
        items.append(
            {
                "kind": "salvage_run",
                "key": f"salvage:{srun['run_id']}",
                "run_id": srun["run_id"],
                "wreck_id": srun["wreck_id"],
                "wreck_name": srun["wreck_name"],
                "transit_back_hours": srun["transit_back_hours"],
            }
        )

    return items


def commitments_at_risk(
    conn: sqlite3.Connection,
    player_id: str,
    *,
    sim_time: str,
    action_kind: str,
    target_place_id: str | None = None,
    target_time: str | None = None,
) -> list[dict[str, Any]]:
    """Return every active commitment that executing `move` or `wait` would silently end, forfeit, or miss.

    Purely driven by engine tables and job/course/apprenticeship/thread/ship data (zero word lists).
    """
    player = conn.execute("SELECT * FROM people WHERE id = ?", (player_id,)).fetchone()
    if player is None or player["status"] != "alive":
        return []
    cur_loc = str(player["location_id"])
    eff_target_time = target_time or sim_time
    today = sim_time[:10]
    risks: list[dict[str, Any]] = []

    # 1. Active shifts & deliveries
    for job in conn.execute(
        "SELECT * FROM jobs WHERE status = 'active' AND holder_id = ? ORDER BY created_event_seq ASC",
        (player_id,),
    ).fetchall():
        jid = str(job["id"])
        kind = str(job["job_kind"])
        if kind == "shift":
            terms = shift_early_leave_terms(conn, job, player_id, sim_time)
            if terms["remaining_minutes"] <= 0:
                continue
            emp_id = terms["employer_id"]
            emp_tok = person_ref_token(emp_id)
            emp_row = conn.execute("SELECT * FROM people WHERE id = ?", (emp_id,)).fetchone()
            emp_loc = effective_person_location(conn, emp_row, sim_time)[0] if emp_row is not None else None
            boss_present = bool(emp_row is not None and emp_row["status"] == "alive" and emp_loc == cur_loc)
            rem_s = _fmt_minutes_human(terms["remaining_minutes"])
            worked_s = _fmt_minutes_human(terms["worked_minutes"])

            if action_kind == "move" and target_place_id and target_place_id != terms["location_id"]:
                if terms["partial_pay_allowed"] and terms["partial_pay_if_leave_now"] > 0:
                    cost_line = (
                        f"leaving now pays {terms['partial_pay_if_leave_now']} scrip for "
                        f"{terms['completed_hours']}h worked instead of the full {terms['full_pay']} scrip"
                    )
                elif terms["partial_pay_allowed"]:
                    cost_line = (
                        f"leaving before completing a full hour pays 0 scrip instead of {terms['full_pay']} scrip"
                    )
                else:
                    meal_s = " and the included meal" if terms["includes_meal"] else ""
                    cost_line = (
                        f"this shift does not pay partial hours, so leaving now forfeits all "
                        f"{terms['full_pay']} scrip{meal_s}"
                    )
                risks.append(
                    {
                        "kind": "shift",
                        "key": f"shift:{jid}",
                        "job_id": jid,
                        "title": terms["title"],
                        "employer": emp_tok,
                        "boss_present": boss_present,
                        "minutes_worked": terms["worked_minutes"],
                        "minutes_remaining": terms["remaining_minutes"],
                        "ends_at": terms["ends_at"],
                        "full_pay": terms["full_pay"],
                        "partial_pay_allowed": terms["partial_pay_allowed"],
                        "partial_pay_if_leave_now": terms["partial_pay_if_leave_now"],
                        "includes_meal": terms["includes_meal"],
                        "warning": (
                            f"Active shift '{terms['title']}' still has {rem_s} left "
                            f"({worked_s} worked, finishes at {format_human_time(terms['ends_at'])}); "
                            f"{cost_line}, and {emp_tok} will take a dim view of walking off."
                        ),
                    }
                )
            elif action_kind == "wait" and eff_target_time > sim_time:
                shift_end = terms["ends_at"]
                closes_early = False
                if int(job["open_hours_required"] or 0):
                    prow = conn.execute("SELECT * FROM places WHERE id = ?", (terms["location_id"],)).fetchone()
                    if prow is not None:
                        ok_span, _ = check_place_open_for_span(prow, sim_time, terms["remaining_minutes"])
                        closes_early = not ok_span
                expires_during = bool(job["due_at"] and sim_time < str(job["due_at"]) <= eff_target_time)
                waits_past_end = eff_target_time > shift_end
                if waits_past_end or closes_early or expires_during:
                    if cur_loc != terms["location_id"]:
                        w_msg = (
                            f"Waiting until {format_human_time(eff_target_time)} runs past active shift "
                            f"'{terms['title']}' while away from the workplace, forfeiting {terms['full_pay']} scrip."
                        )
                    else:
                        w_msg = (
                            f"Active shift '{terms['title']}' still has {rem_s} remaining "
                            f"(ends at {format_human_time(shift_end)}); waiting until "
                            f"{format_human_time(eff_target_time)} passes its end instead of working or wrapping it up."
                        )
                    risks.append(
                        {
                            "kind": "shift",
                            "key": f"shift_wait:{jid}",
                            "job_id": jid,
                            "title": terms["title"],
                            "employer": emp_tok,
                            "boss_present": boss_present,
                            "minutes_worked": terms["worked_minutes"],
                            "minutes_remaining": terms["remaining_minutes"],
                            "ends_at": shift_end,
                            "full_pay": terms["full_pay"],
                            "partial_pay_allowed": terms["partial_pay_allowed"],
                            "partial_pay_if_leave_now": terms["partial_pay_if_leave_now"],
                            "includes_meal": terms["includes_meal"],
                            "warning": w_msg,
                        }
                    )
        elif kind == "delivery" and job["due_at"]:
            due_at = str(job["due_at"])
            if sim_time <= due_at < eff_target_time:
                risks.append(
                    {
                        "kind": "delivery",
                        "key": f"delivery:{jid}",
                        "job_id": jid,
                        "title": str(job["title"]),
                        "due_at": due_at,
                        "pay": int(job["pay"] or 0),
                        "warning": (
                            f"Delivery '{job['title']}' ({int(job['pay'] or 0)} scrip) is due at "
                            f"{format_human_time(due_at)}; proceeding to {format_human_time(eff_target_time)} "
                            f"will miss the deadline and forfeit the delivery."
                        ),
                    }
                )

    # 2. Course drill day / practical exam window lost today
    from methuselah.courses import course_catalog

    catalog = course_catalog(conn)
    for enr in conn.execute(
        "SELECT * FROM course_enrollments WHERE person_id = ? AND status = 'enrolled' ORDER BY enrolled_at ASC",
        (player_id,),
    ).fetchall():
        cid = str(enr["course_id"])
        cdef = catalog.get(cid)
        if not cdef:
            continue
        drills_done = int(enr["drills_done"] or 0)
        drills_req = int(enr["drills_required"] or 0)
        needs_drill = drills_done < drills_req
        if needs_drill and str(enr["last_drill_day"] or "") == today:
            continue
        span_min = int(cdef.get("drill_hours", 4)) * 60 if needs_drill else int(cdef.get("exam_minutes", 120))
        cplace = conn.execute("SELECT * FROM places WHERE id = ?", (cdef["location_id"],)).fetchone()
        if cplace is None:
            continue
        open_now, _ = check_place_open_for_span(cplace, sim_time, span_min)
        if not open_now:
            continue
        still_open_after = (
            eff_target_time[:10] == today
            and check_place_open_for_span(cplace, eff_target_time, span_min)[0]
        )
        if not still_open_after:
            step_label = (
                f"drill day {drills_done + 1} of {drills_req} ({int(cdef.get('drill_hours', 4))}h)"
                if needs_drill
                else f"the practical exam ({span_min}m)"
            )
            risks.append(
                {
                    "kind": "course_drill" if needs_drill else "course_exam",
                    "key": f"course:{cid}:{today}",
                    "course_id": cid,
                    "course_name": str(cdef["name"]),
                    "location_id": str(cdef["location_id"]),
                    "warning": (
                        f"Enrolled course '{cdef['name']}' still has time for {step_label} at "
                        f"{cplace['name']} today; advancing to {format_human_time(eff_target_time)} "
                        f"misses today's open window (open {format_open_hours(cplace['open_hours_json'])})."
                    ),
                }
            )

    # 3. Active apprenticeship session window lost today
    from methuselah.world import next_schedule_transition

    for appr in conn.execute(
        """
        SELECT * FROM apprenticeships
        WHERE status = 'active' AND (master_id = ? OR apprentice_id = ?)
        ORDER BY started_at ASC
        """,
        (player_id, player_id),
    ).fetchall():
        if str(appr["last_session_day"] or "") == today:
            continue
        aid = str(appr["id"])
        sid = str(appr["skill_id"])
        other_id = str(appr["master_id"]) if str(appr["apprentice_id"]) == player_id else str(appr["apprentice_id"])
        other = conn.execute("SELECT * FROM people WHERE id = ?", (other_id,)).fetchone()
        if other is None or other["status"] != "alive":
            continue
        other_loc, _ = effective_person_location(conn, other, sim_time)
        other_tok = person_ref_token(other_id)
        crosses_day = eff_target_time[:10] != today
        leaves_shared_room = False
        if other_loc == cur_loc and eff_target_time > sim_time:
            nxt = next_schedule_transition(conn, other_id, sim_time)
            if nxt is not None and nxt[0] <= eff_target_time and nxt[1] != cur_loc:
                leaves_shared_room = True
            prow = conn.execute("SELECT * FROM places WHERE id = ?", (cur_loc,)).fetchone()
            if prow is not None and is_place_open(prow, sim_time)[0] and not is_place_open(prow, eff_target_time)[0]:
                leaves_shared_room = True
        if crosses_day or leaves_shared_room:
            reason_bit = (
                f"{other_tok} leaves or the room closes before {format_human_time(eff_target_time)}"
                if leaves_shared_room and not crosses_day
                else f"advancing to {format_human_time(eff_target_time)} skips past today's session day"
            )
            risks.append(
                {
                    "kind": "apprenticeship",
                    "key": f"apprenticeship:{aid}:{today}",
                    "apprenticeship_id": aid,
                    "skill_id": sid,
                    "other_person": other_tok,
                    "warning": (
                        f"Your daily 3h {sid.replace('-', ' ')} apprenticeship session with {other_tok} "
                        f"has not been run today; {reason_bit}."
                    ),
                }
            )

    # 4. Raised life-thread step in progress (ONLY when actually accepted/committed by this player!)
    from methuselah.details_and_requests import find_request_by_id, is_request_active_now

    for rrow in conn.execute(
        "SELECT request_id, person_id FROM person_requests WHERE status = 'raised' ORDER BY updated_event_seq ASC"
    ).fetchall():
        rid = str(rrow["request_id"])
        found = find_request_by_id(conn, rid)
        if found is None:
            continue
        npc_row, rd = found
        if npc_row["status"] != "alive":
            continue
        if not _player_committed_to_request(
            conn, player_id=player_id, npc_id=str(npc_row["id"]), request_id=rid, rd=rd
        ):
            continue
        npc_tok = person_ref_token(str(npc_row["id"]))
        title = str(rd.get("title") or rid)

        drift_ev = conn.execute(
            "SELECT due_time FROM due_events WHERE id = ? AND status = 'pending' LIMIT 1",
            (f"thread_drift:{rid}",),
        ).fetchone()
        if drift_ev is not None and sim_time < str(drift_ev["due_time"]) <= eff_target_time:
            risks.append(
                {
                    "kind": "life_thread",
                    "key": f"thread_drift:{rid}",
                    "request_id": rid,
                    "title": title,
                    "person": npc_tok,
                    "drift_at": str(drift_ev["due_time"]),
                    "warning": (
                        f"Life-thread request '{title}' for {npc_tok} will drift closed at "
                        f"{format_human_time(str(drift_ev['due_time']))}; advancing to "
                        f"{format_human_time(eff_target_time)} will lose it permanently."
                    ),
                }
            )
            continue

        wa = rd.get("when_active") if isinstance(rd.get("when_active"), dict) else {}
        if wa and eff_target_time > sim_time:
            req_place = str(wa.get("place") or str(npc_row["location_id"]))
            if is_request_active_now(rd, place_id=req_place, sim_time=sim_time) and not is_request_active_now(
                rd, place_id=req_place, sim_time=eff_target_time
            ):
                closes_txt = f" (closes at {wa['to']})" if wa.get("to") else ""
                risks.append(
                    {
                        "kind": "life_thread",
                        "key": f"thread_window:{rid}:{today}",
                        "request_id": rid,
                        "title": title,
                        "person": npc_tok,
                        "window_closes_at": wa.get("to"),
                        "warning": (
                            f"Life-thread step '{title}' with {npc_tok} is open right now{closes_txt}; "
                            f"advancing to {format_human_time(eff_target_time)} will miss this window."
                        ),
                    }
                )

    # 5. Booked ship passage / berth about to depart
    seen_ships: set[str] = set()
    for srow in conn.execute(
        "SELECT * FROM ships WHERE status IN ('berthed', 'docked') ORDER BY id ASC"
    ).fetchall():
        sid = str(srow["id"])
        crew_ids = json.loads(srow["crew_ids_json"] or "[]")
        has_berth_job = (
            conn.execute(
                "SELECT 1 FROM jobs WHERE job_kind = 'berth' AND subject_id = ? AND holder_id = ? AND status = 'active' LIMIT 1",
                (sid, player_id),
            ).fetchone()
            is not None
        )
        if player_id not in crew_ids and not has_berth_job:
            continue
        if sid in seen_ships:
            continue
        seen_ships.add(sid)
        dep_placeholders = ",".join("?" for _ in SHIP_DEPARTURE_EVENT_KINDS)
        dep = conn.execute(
            f"""
            SELECT due_time FROM due_events
            WHERE status = 'pending' AND kind IN ({dep_placeholders})
              AND json_extract(payload_json, '$.ship_id') = ?
            ORDER BY due_time ASC LIMIT 1
            """,
            (*SHIP_DEPARTURE_EVENT_KINDS, sid),
        ).fetchone()
        if dep is None:
            continue
        dep_time = str(dep["due_time"])
        crosses_dep = sim_time < dep_time <= eff_target_time
        leaving_berth_imminent = (
            action_kind == "move"
            and target_place_id
            and srow["berth_place_id"]
            and cur_loc == str(srow["berth_place_id"])
            and target_place_id != cur_loc
            and 0 < seconds_between(sim_time, dep_time) <= 3600
        )
        if crosses_dep or leaving_berth_imminent:
            dest_txt = f" for {srow['destination']}" if srow["destination"] else ""
            if crosses_dep:
                p_msg = (
                    f"Your booked passage aboard {srow['name']}{dest_txt} departs at "
                    f"{format_human_time(dep_time)}; proceeding to {format_human_time(eff_target_time)} "
                    f"will board you off Ceres for the voyage (and forfeit any active station shift)."
                )
            else:
                mins_left = max(1, seconds_between(sim_time, dep_time) // 60)
                p_msg = (
                    f"Your booked passage aboard {srow['name']}{dest_txt} departs in {mins_left}m "
                    f"({format_human_time(dep_time)}); leaving the berth now cuts it close."
                )
            risks.append(
                {
                    "kind": "passage",
                    "key": f"passage:{sid}:{dep_time}",
                    "ship_id": sid,
                    "ship_name": str(srow["name"]),
                    "departs_at": dep_time,
                    "warning": p_msg,
                }
            )

    # 6. Open promises with due_at & open appointments crossed during wait/move
    if eff_target_time > sim_time:
        for prow in conn.execute(
            "SELECT * FROM promises WHERE promiser_id = ? AND status = 'open' AND due_at IS NOT NULL ORDER BY due_at ASC",
            (player_id,),
        ).fetchall():
            due_at = str(prow["due_at"])
            if sim_time < due_at <= eff_target_time:
                to_tok = person_ref_token(str(prow["promisee_id"]))
                risks.append(
                    {
                        "kind": "promise",
                        "key": f"promise:{prow['id']}",
                        "promise_id": str(prow["id"]),
                        "to": to_tok,
                        "due_at": due_at,
                        "warning": (
                            f"Your promise to {to_tok} ('{prow['summary']}') is due at "
                            f"{format_human_time(due_at)}; advancing to {format_human_time(eff_target_time)} "
                            f"will pass its deadline."
                        ),
                    }
                )
        for arow in conn.execute(
            """
            SELECT id, due_time, payload_json FROM due_events
            WHERE status = 'pending' AND kind = 'appointment_visit_start'
            ORDER BY due_time ASC
            """
        ).fetchall():
            sched_at = str(arow["due_time"])
            if sim_time < sched_at <= eff_target_time:
                try:
                    ap = json.loads(arow["payload_json"] or "{}")
                except (ValueError, TypeError):
                    ap = {}
                if str(ap.get("player_id") or "") != player_id:
                    continue
                other_id = str(ap.get("person_id") or "")
                other_tok = person_ref_token(other_id) if other_id else "someone"
                place_lbl = str(ap.get("place_name") or ap.get("place_id") or "the meeting spot")
                risks.append(
                    {
                        "kind": "appointment",
                        "key": f"appointment:{arow['id']}",
                        "appointment_id": str(arow["id"]),
                        "with_person": other_tok,
                        "scheduled_at": sched_at,
                        "place_id": str(ap.get("place_id") or ""),
                        "warning": (
                            f"You have a scheduled meeting with {other_tok} at {place_lbl} at "
                            f"{format_human_time(sched_at)}; advancing to {format_human_time(eff_target_time)} "
                            f"passes it."
                        ),
                    }
                )

    return risks


def on_person_dies_shifts(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    sim_time: str,
) -> list[str]:
    """Transition handler: close active shifts held by a dying/missing worker and cancel their shift timers."""
    rows = conn.execute(
        """
        SELECT * FROM jobs
        WHERE status = 'active' AND job_kind = 'shift' AND holder_id = ?
        ORDER BY created_event_seq ASC
        """,
        (person_id,),
    ).fetchall()
    closed: list[str] = []
    for job in rows:
        jid = job["id"]
        cancel_pending_by_prefix(
            conn, event_log, sim_time=sim_time, prefix=f"job:{jid}:shift:", reason="worker_died"
        )
        next_status = "open" if int(job["repeatable"] or 0) else "ended"
        if job["due_at"] and sim_time > job["due_at"]:
            next_status = "expired"
        emp = conn.execute("SELECT status FROM people WHERE id = ?", (job["employer_id"],)).fetchone()
        if emp is not None and emp["status"] != "alive":
            next_status = "closed"
        event_log.append(
            sim_time=sim_time,
            event_type="job_ended",
            actor_id=person_id,
            location_id=job["location_id"],
            visibility="public",
            payload={
                "job_id": jid,
                "status": next_status,
                "reason": "worker_died",
                "outcome_note": f"Worker died at {format_human_time(sim_time)}.",
            },
        )
        closed.append(jid)
    return closed


def verify_shifts(conn: sqlite3.Connection) -> list[str]:
    """Check living-world shift and job invariants (Twelfth additions part 3)."""
    errors: list[str] = []
    now = get_meta(conn, "current_time", DEFAULT_START_TIME) or DEFAULT_START_TIME
    active_shifts_by_holder: dict[str, list[str]] = {}

    for j in conn.execute("SELECT * FROM jobs ORDER BY id ASC").fetchall():
        jid = j["id"]
        status = j["status"]
        holder_id = j["holder_id"]
        emp_id = j["employer_id"]

        if status in ("open", "active") and j["due_at"] and j["due_at"] < now:
            errors.append(
                f"Shift invariant: job '{jid}' ({status}) is overdue past due_at={j['due_at']} (now={now})"
            )

        if status in ("open", "active") and j["job_kind"] in ("shift", "delivery"):
            emp = conn.execute("SELECT status FROM people WHERE id = ?", (emp_id,)).fetchone()
            if emp is not None and emp["status"] != "alive":
                errors.append(
                    f"Shift invariant: {status} {j['job_kind']} '{jid}' has non-living employer '{emp_id}' ({emp['status']})"
                )

        if status == "active":
            if not holder_id:
                errors.append(f"Shift invariant: active job '{jid}' has no holder_id")
                continue
            holder = conn.execute(
                "SELECT status, ship_id, location_id FROM people WHERE id = ?",
                (holder_id,),
            ).fetchone()
            if holder is None or holder["status"] != "alive":
                errors.append(
                    f"Shift invariant: non-living person '{holder_id}' holds active job '{jid}'"
                )
                continue
            if j["job_kind"] == "shift":
                active_shifts_by_holder.setdefault(str(holder_id), []).append(str(jid))
                if holder_id == emp_id:
                    errors.append(
                        f"Shift invariant: active shift '{jid}' has worker equal to employer '{holder_id}'"
                    )
                if holder["ship_id"] is not None:
                    errors.append(
                        f"Shift invariant: active station shift '{jid}' holder '{holder_id}' is aboard ship '{holder['ship_id']}'"
                    )
                elif holder["location_id"] != j["location_id"]:
                    errors.append(
                        f"Shift invariant: active shift '{jid}' holder '{holder_id}' is at '{holder['location_id']}' "
                        f"instead of workplace '{j['location_id']}'"
                    )
                has_timer = conn.execute(
                    "SELECT 1 FROM due_events WHERE kind = 'job_shift_complete' AND status = 'pending' AND id LIKE ? LIMIT 1",
                    (f"job:{jid}:shift:%",),
                ).fetchone()
                if has_timer is None:
                    errors.append(
                        f"Shift invariant: active shift '{jid}' held by '{holder_id}' has no pending job_shift_complete timer"
                    )

    for hid, jids in sorted(active_shifts_by_holder.items()):
        if len(jids) > 1:
            errors.append(
                f"Shift invariant: worker '{hid}' holds simultaneous active shifts {jids}"
            )

    for ev in conn.execute(
        "SELECT id, due_time, payload_json FROM due_events WHERE kind = 'job_shift_complete' AND status = 'pending'"
    ).fetchall():
        p = json.loads(ev["payload_json"])
        pid = p.get("person_id")
        jid = p.get("job_id")
        holder = conn.execute("SELECT status FROM people WHERE id = ?", (pid,)).fetchone() if pid else None
        if holder is None or holder["status"] != "alive":
            errors.append(
                f"Shift invariant: non-living person '{pid}' has pending job_shift_complete '{ev['id']}'"
            )
        j_row = conn.execute("SELECT status, holder_id FROM jobs WHERE id = ?", (jid,)).fetchone() if jid else None
        if j_row is None or j_row["status"] != "active" or j_row["holder_id"] != pid:
            errors.append(
                f"Shift invariant: pending job_shift_complete '{ev['id']}' does not match an active shift held by '{pid}'"
            )
        if ev["due_time"] < now:
            errors.append(
                f"Shift invariant: overdue pending job_shift_complete '{ev['id']}' due at {ev['due_time']} (now={now})"
            )

    return errors


def verify_work_and_lodging(conn: sqlite3.Connection) -> list[str]:
    """Verify all shift, job, and lodging living-world invariants."""
    return verify_shifts(conn) + verify_lodging(conn)


def _close_unfinishable_shift(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    job: sqlite3.Row,
    person_id: str,
    sim_time: str,
    reason: str,
    note: str,
) -> None:
    """Close an active shift that can no longer complete so it never strands without a timer."""
    jid = str(job["id"])
    cancel_pending_by_prefix(
        conn, event_log, sim_time=sim_time, prefix=f"job:{jid}:shift:", reason=reason
    )
    next_status = "open" if int(job["repeatable"] or 0) else "abandoned"
    if job["due_at"] and sim_time > job["due_at"]:
        next_status = "expired"
    emp_row = conn.execute("SELECT status FROM people WHERE id = ?", (job["employer_id"],)).fetchone()
    if emp_row is not None and emp_row["status"] != "alive":
        next_status = "closed"
    event_log.append(
        sim_time=sim_time,
        event_type="job_ended",
        actor_id=person_id,
        location_id=job["location_id"],
        visibility="public",
        payload={
            "job_id": jid,
            "status": next_status,
            "reason": reason,
            "outcome_note": note,
        },
    )
    event_log.append(
        sim_time=sim_time,
        event_type="person_job_changed",
        actor_id=person_id,
        location_id=job["location_id"],
        visibility="public",
        payload={"person_id": person_id, "title": None, "place_id": None, "pay": 0},
    )


def complete_shift(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    job_id: str,
    person_id: str,
    sim_time: str,
    started_seq: int | None = None,
    pay_wages_hook: WagePayoutHook | None = None,
) -> dict[str, Any] | None:
    """Single shift-completion hook: enforces attendance/liveness/slots and pays via obligations.py.

    Returns completion metadata dict on success, or None if attendance/life/slot checks fail
    (closing any unfinishable active shift cleanly so no shift strands without a completion timer).
    """
    job = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    holder = conn.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone()
    if job is None or job["status"] != "active" or job["holder_id"] != person_id:
        return None
    if holder is None or holder["status"] != "alive":
        _close_unfinishable_shift(
            conn,
            event_log,
            job=job,
            person_id=person_id,
            sim_time=sim_time,
            reason="worker_unavailable",
            note=f"Shift closed at {format_human_time(sim_time)} because worker is unavailable.",
        )
        return None
    if holder["ship_id"] is not None:
        _close_unfinishable_shift(
            conn,
            event_log,
            job=job,
            person_id=person_id,
            sim_time=sim_time,
            reason="boarded_ship",
            note=f"Shift forfeited at {format_human_time(sim_time)} because worker boarded ship.",
        )
        return None
    if job["employer_id"] == person_id:
        _close_unfinishable_shift(
            conn,
            event_log,
            job=job,
            person_id=person_id,
            sim_time=sim_time,
            reason="self_employed",
            note=f"Shift closed at {format_human_time(sim_time)} (self-employment disallowed).",
        )
        return None
    emp_row = conn.execute("SELECT status FROM people WHERE id = ?", (job["employer_id"],)).fetchone()
    if emp_row is not None and emp_row["status"] != "alive":
        _close_unfinishable_shift(
            conn,
            event_log,
            job=job,
            person_id=person_id,
            sim_time=sim_time,
            reason="employer_unavailable",
            note=f"Shift closed at {format_human_time(sim_time)} because employer is unavailable.",
        )
        return None
    workplace = str(job["location_id"])
    cur_loc, _ = effective_person_location(conn, holder, sim_time)
    if cur_loc != workplace:
        _close_unfinishable_shift(
            conn,
            event_log,
            job=job,
            person_id=person_id,
            sim_time=sim_time,
            reason="left_workplace",
            note=f"Worker not at workplace at {format_human_time(sim_time)}; shift forfeited.",
        )
        return None

    # Verify continuous attendance since the shift began (never left the workplace during the shift).
    since_seq = started_seq
    if since_seq is None:
        row_seq = conn.execute(
            """
            SELECT MAX(seq) AS s FROM events
            WHERE event_type IN ('job_taken', 'job_worked') AND actor_id = ?
              AND json_extract(payload_json, '$.job_id') = ?
            """,
            (person_id, job_id),
        ).fetchone()
        since_seq = int(row_seq["s"]) if (row_seq is not None and row_seq["s"] is not None) else 0

    left_row = conn.execute(
        """
        SELECT 1 FROM events
        WHERE seq > ? AND event_type = 'person_moved' AND actor_id = ?
          AND COALESCE(location_id, '') != ?
        LIMIT 1
        """,
        (since_seq, person_id, workplace),
    ).fetchone()
    if left_row is not None:
        _close_unfinishable_shift(
            conn,
            event_log,
            job=job,
            person_id=person_id,
            sim_time=sim_time,
            reason="left_workplace",
            note=f"Left workplace during shift before {format_human_time(sim_time)}; shift forfeited.",
        )
        return None

    today = sim_time[:10]
    max_day = int(job["max_per_day"] or 1)
    done_today = (
        int(job["completed_today_count"] or 0)
        if job["last_completed_day"] == today
        else 0
    )
    if done_today >= max_day:
        _close_unfinishable_shift(
            conn,
            event_log,
            job=job,
            person_id=person_id,
            sim_time=sim_time,
            reason="daily_limit_reached",
            note=f"Daily shift limit already reached by {format_human_time(sim_time)}.",
        )
        return None

    base_pay = int(job["pay"])
    skill_id = job["skill_id"] if "skill_id" in job.keys() else None
    difficulty = int(job["difficulty"] or 1) if "difficulty" in job.keys() else 1
    rank_before = effective_skill_rank(conn, person_id, str(skill_id), sim_time) if skill_id else "novice"
    pay = int(round(base_pay * skill_pay_multiplier(rank_before))) if skill_id else base_pay
    hunger_mult, _ = living_work_multiplier(conn, person_id)
    if hunger_mult < 1.0 and pay > 0:
        pay = max(1, int(round(pay * hunger_mult)))
    meal_included = bool(job["meal_included"])
    if pay_wages_hook is not None:
        pay_wages_hook(conn, event_log, job=job, person_id=person_id, sim_time=sim_time)
    elif pay > 0:
        settle_shift_wages(
            conn,
            event_log,
            job=job,
            person_id=person_id,
            pay=pay,
            sim_time=sim_time,
            location_id=workplace,
            kind="shift_wage",
        )

    already_drawn_row = conn.execute(
        """
        SELECT COUNT(*) AS c FROM events
        WHERE seq > ? AND event_type = 'shift_event_recorded' AND actor_id = ?
          AND json_extract(payload_json, '$.job_id') = ?
        """,
        (since_seq, person_id, job_id),
    ).fetchone()
    already_drawn = int(already_drawn_row["c"]) if already_drawn_row is not None else 0
    draw_count = max(1, 2 - already_drawn)
    shift_start_ts = add_duration(sim_time, hours=-int(job["duration_hours"] or 4))

    shift_events = select_shift_events(
        conn,
        event_log,
        person_id=person_id,
        job_id=job_id,
        skill_id=str(skill_id) if skill_id else None,
        rank=rank_before,
        sim_time=sim_time,
        location_id=workplace,
        count=draw_count,
        shift_time=shift_start_ts,
    )
    skill_progress = None
    if skill_id:
        skill_progress = record_skill_practice(
            conn,
            event_log,
            person_id=person_id,
            skill_id=str(skill_id),
            difficulty=difficulty,
            hours=float(job["duration_hours"]),
            sim_time=sim_time,
            location_id=workplace,
            source=f"shift:{job_id}",
            employer_id=job["employer_id"],
        )

    if meal_included:
        event_log.append(
            sim_time=sim_time,
            event_type="meal_received",
            actor_id=person_id,
            location_id=job["location_id"],
            visibility="public",
            payload={
                "job_id": job_id,
                "employer_id": job["employer_id"],
                "description": f"Hot meal included with {job['title']}",
            },
        )
    event_log.append(
        sim_time=sim_time,
        event_type="job_worked",
        actor_id=person_id,
        location_id=job["location_id"],
        visibility="public",
        payload={
            "job_id": job_id,
            "hours": int(job["duration_hours"]),
            "pay": pay,
            "base_pay": base_pay,
            "meal_included": meal_included,
            "completed_day": today,
            "reset_to_open": bool(job["repeatable"]),
            "complete_job": not bool(job["repeatable"]),
            "outcome_note": f"Completed at {format_human_time(sim_time)}.",
            "shift_events": shift_events,
            "skill_progress": skill_progress,
        },
    )
    reference_granted = maybe_grant_reference(
        conn,
        event_log,
        person_id=person_id,
        issuer_id=str(job["employer_id"]),
        skill_id=str(skill_id) if skill_id else None,
        job_id=job_id,
        sim_time=sim_time,
        location_id=workplace,
    )
    event_log.append(
        sim_time=sim_time,
        event_type="person_job_changed",
        actor_id=person_id,
        location_id=job["location_id"],
        visibility="public",
        payload={"person_id": person_id, "title": None, "place_id": None, "pay": 0},
    )
    event_log.append(
        sim_time=sim_time,
        event_type="attribute_set",
        actor_id="system",
        visibility="system",
        payload={
            "subject_id": job["employer_id"],
            "key": f"job_outcome:{job_id}",
            "value": {"status": "completed", "at": sim_time, "by": person_id},
        },
    )
    cancel_pending_by_prefix(
        conn, event_log, sim_time=sim_time, prefix=f"job:{job_id}:shift:", reason="shift_completed"
    )
    bal = account_balance(conn, person_id)
    meal_part = " and got a hot meal" if meal_included else ""
    merit_part = f" (includes {pay - base_pay} scrip skill merit)" if pay > base_pay else ""
    summary = (
        f"Finished {job['title']} ({int(job['duration_hours'])}h). "
        f"You were paid {pay} scrip{merit_part}{meal_part} (balance: {bal} scrip)."
    )
    return {
        "job_id": job_id,
        "pay": pay,
        "base_pay": base_pay,
        "meal_included": meal_included,
        "balance": bal,
        "shift_events": shift_events,
        "skill_progress": skill_progress,
        "reference_granted": reference_granted,
        "summary": summary,
    }


def handle_due_event_job_expire(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    job_id: str,
    due_time: str,
    player_id: str,
    player_location: str,
    notices_out: list[dict[str, Any]] | None = None,
) -> None:
    """Expire an open or active job when its deadline passes and record the outcome on its employer."""
    job = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if job is None or job["status"] not in ("open", "active"):
        return
    prev_holder = job["holder_id"]
    cancel_pending_by_prefix(
        conn, event_log, sim_time=due_time, prefix=f"job:{job_id}:shift:", reason="deadline_passed"
    )
    event_log.append(
        sim_time=due_time,
        event_type="job_ended",
        actor_id=prev_holder or "system",
        location_id=job["location_id"],
        visibility="public",
        payload={
            "job_id": job_id,
            "status": "expired",
            "reason": "deadline_passed",
            "outcome_note": (f"Never done by {format_human_time(due_time)}." if prev_holder else f"Offer expired at {format_human_time(due_time)}."),
        },
    )
    if prev_holder:
        event_log.append(
            sim_time=due_time,
            event_type="person_job_changed",
            actor_id=prev_holder,
            visibility="public",
            payload={"person_id": prev_holder, "title": None, "place_id": None, "pay": 0},
        )
    event_log.append(
        sim_time=due_time,
        event_type="attribute_set",
        actor_id="system",
        visibility="system",
        payload={
            "subject_id": job["employer_id"],
            "key": f"job_outcome:{job_id}",
            "value": {"status": "expired", "at": due_time, "by": prev_holder},
        },
    )
    if prev_holder == player_id and notices_out is not None:
        notices_out.append(
            {
                "time": due_time,
                "place": player_location,
                "text": missed_words(conn, job),
            }
        )
        from methuselah.deeds import let_down

        parcel = job["job_kind"] == "delivery"
        let_down(conn, event_log, npc_id=str(job["employer_id"] or ""), player_id=player_id, now=due_time, kind="lost parcel" if parcel else "never did it",
                 did="kept a parcel you had been trusted with" if parcel else "took a job and never did it", place=str(job["location_id"]),
                 delta=-10 if parcel else -6)


def missed_words(conn: sqlite3.Connection, job: sqlite3.Row) -> str:
    """What the player is told when something they had agreed to do runs out of time."""
    boss = person_ref_token(str(job["employer_id"])) if job["employer_id"] else "Whoever gave it to you"
    if job["job_kind"] != "delivery":
        return f"Too late for {job['title']}. {boss} was counting on you."
    to = conn.execute("SELECT name FROM places WHERE id = ?", (job["destination_place_id"] or job["location_id"],)).fetchone()
    return (f"The parcel never got to {to['name'] if to else 'where it was going'} in time. A runner finds you and takes it back without a word. "
            f"{boss} trusted you with it, and will not forget.")


def handle_due_event_bunk_night_tick(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    due_time: str,
    player_id: str,
    notices_out: list[dict[str, Any]] | None = None,
) -> None:
    """Charge one paid bunk night at 06:00 while nights remain, emitting warnings at 1 and lockout at 0."""
    person = conn.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone()
    if person is None or person["status"] != "alive" or person["ship_id"] is not None:
        return
    nights = int(person["bunk_nights_left"] or 0)
    if nights <= 0:
        return
    nights_after = nights - 1
    overdue_after = 1 if nights_after == 0 else 0
    new_until = add_duration(due_time, days=nights_after) if nights_after > 0 else due_time
    bunk_place = person["bunk_place_id"] or person["location_id"]
    event_log.append(
        sim_time=due_time,
        event_type="bunk_night_charged",
        actor_id=person_id,
        location_id=bunk_place,
        visibility="public",
        payload={
            "person_id": person_id,
            "nights_after": nights_after,
            "overdue_nights": overdue_after,
            "bunk_paid_until": new_until,
            "place_id": bunk_place,
        },
    )
    if nights_after == 0:
        event_log.append(
            sim_time=due_time,
            event_type="attribute_set",
            actor_id="system",
            visibility="system",
            payload={"subject_id": person_id, "key": "bunk_locked", "value": True},
        )
    else:
        next_tick = add_duration(due_time, hours=24)
        schedule_due_event(
            event_log,
            sim_time=due_time,
            due_id=f"bunk:{person_id}:{next_tick}",
            due_time=next_tick,
            priority=PRIORITY_OBLIGATION,
            kind="bunk_night_tick",
            payload={"person_id": person_id},
        )
    # Somebody who pays night by night runs out every morning; that is the arrangement, not news.
    if person_id == player_id and notices_out is not None and not get_attribute(conn, person_id, "rent_nightly", False):
        if nights_after == 1:
            notices_out.append(
                {
                    "time": due_time,
                    "place": bunk_place,
                    "text": "Warning: only 1 paid night remains on your bunk.",
                }
            )
        elif nights_after == 0:
            notices_out.append(
                {
                    "time": due_time,
                    "place": bunk_place,
                    "text": "Your paid bunk nights have run out; your bunk is locked until you pay.",
                }
            )


def spend_time(
    conn: sqlite3.Connection,
    event_log: EventLog,
    target_time: str,
    *,
    process_due_event: Callable[[dict[str, Any], list[dict[str, Any]]], None],
    through: bool = False,
    reason: str = "wait",
    stop_on_notices: bool = True,
    actor_id: str | None = None,
    expected_place: str | None = None,
    deadline: str | None = None,
    on_complete: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Single time-advancement entry point for all timed commands.

    Drains due_events up to target_time in (due_time, priority, id) order, stops at pending
    player decisions (never consuming them unless `through=True`) and local notices (when
    `stop_on_notices=True` and `not through`), then runs live completion re-checks for actor,
    place, deadline, and caller-supplied conditions.
    """
    start = get_meta(conn, "current_time", DEFAULT_START_TIME) or DEFAULT_START_TIME
    start_epoch = get_meta(conn, "start_time", DEFAULT_START_TIME) or DEFAULT_START_TIME
    processed = 0
    stopped_for_decision = False
    stopped_for_notice = False
    stop_reason: str | None = None
    notices: list[dict[str, Any]] = []

    effective_target = target_time

    while True:
        nxt = next_due_event(conn, up_to_time=effective_target)
        if nxt is None:
            break
        if nxt["needs_player_decision"] and not through:
            stopped_for_decision = True
            stop_reason = nxt["decision_reason"] or f"Decision needed before {nxt['kind']}"
            cur_now = get_meta(conn, "current_time", DEFAULT_START_TIME) or DEFAULT_START_TIME
            if nxt["due_time"] > cur_now:
                event_log.append(
                    sim_time=nxt["due_time"],
                    event_type="time_advanced",
                    actor_id="system",
                    visibility="system",
                    payload={"from_time": cur_now, "to_time": nxt["due_time"], "reason": "decision_pause"},
                )
            break
        before_notices = len(notices)
        process_due_event(nxt, notices)
        processed += 1
        if not through and stop_on_notices and len(notices) > before_notices:
            if not stopped_for_notice:
                stopped_for_notice = True
                stop_reason = notices[-1]["text"]
            # Tighten target to this exact timestamp so any remaining non-decision events
            # ALSO due at the exact same instant (e.g., appointment end, bunk tick, expiry)
            # are drained before pausing, preventing stale same-timestamp pending events.
            if nxt["due_time"] < effective_target:
                effective_target = nxt["due_time"]

    cur_now = get_meta(conn, "current_time", DEFAULT_START_TIME) or DEFAULT_START_TIME
    if stopped_for_notice and not stopped_for_decision and effective_target > cur_now:
        event_log.append(
            sim_time=effective_target,
            event_type="time_advanced",
            actor_id="system",
            visibility="system",
            payload={"from_time": cur_now, "to_time": effective_target, "reason": "notice_pause"},
        )
        cur_now = effective_target
    elif not stopped_for_decision and not stopped_for_notice and target_time > cur_now:
        event_log.append(
            sim_time=target_time,
            event_type="time_advanced",
            actor_id="system",
            visibility="system",
            payload={"from_time": cur_now, "to_time": target_time, "reason": reason},
        )
        cur_now = target_time

    recheck_ok = True
    recheck_reason: str | None = None
    if not stopped_for_decision and not stopped_for_notice:
        if actor_id is not None:
            active_pid = get_meta(conn, "player_id", "kash") or "kash"
            actor_row = conn.execute(
                "SELECT status, location_id, ship_id FROM people WHERE id = ?",
                (actor_id,),
            ).fetchone()
            if actor_row is None or actor_row["status"] != "alive" or active_pid != actor_id:
                recheck_ok = False
                recheck_reason = "Actor is no longer alive or active"
            elif expected_place is not None and actor_row["location_id"] != expected_place:
                recheck_ok = False
                recheck_reason = "You are no longer in the required place"
        if recheck_ok and deadline is not None and cur_now > deadline:
            recheck_ok = False
            recheck_reason = f"Deadline ({format_human_time(deadline)}) passed before completion"
        if recheck_ok and on_complete is not None:
            try:
                on_complete(cur_now)
            except RefusalError as exc:
                recheck_ok = False
                recheck_reason = str(exc)

    game_minute = max(0, seconds_between(start_epoch, cur_now) // 60)
    out: dict[str, Any] = {
        "from_time": start,
        "time": cur_now,
        "game_minute": game_minute,
        "events_processed": processed,
        "stopped_for_decision": stopped_for_decision,
        "stopped_for_notice": stopped_for_notice,
        "stop_reason": stop_reason,
        "recheck_ok": recheck_ok,
        "recheck_reason": recheck_reason,
    }
    if notices:
        out["notices"] = notices
    return out
