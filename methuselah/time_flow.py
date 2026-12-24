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


def forfeit_unattended_shifts(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    new_place_id: str,
    sim_time: str,
) -> list[str]:
    """Cancel any active shift when its holder leaves the workplace (continuous attendance rule)."""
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
        jid = job["id"]
        cancel_pending_by_prefix(
            conn, event_log, sim_time=sim_time, prefix=f"job:{jid}:shift:", reason="left_workplace"
        )
        next_status = "open" if int(job["repeatable"] or 0) else "abandoned"
        if job["due_at"] and sim_time > job["due_at"]:
            next_status = "expired"
        event_log.append(
            sim_time=sim_time,
            event_type="job_ended",
            actor_id=person_id,
            location_id=job["location_id"],
            visibility="public",
            payload={
                "job_id": jid,
                "status": next_status,
                "reason": "left_workplace",
                "outcome_note": f"Left workplace at {format_human_time(sim_time)}; shift forfeited.",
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
                "value": {"status": "abandoned", "at": sim_time, "by": person_id},
            },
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
) -> list[str]:
    """Transition handler: leaving a workplace immediately forfeits any active station shift there."""
    return forfeit_unattended_shifts(
        conn,
        event_log,
        person_id=person_id,
        new_place_id=new_place_id,
        sim_time=sim_time,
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
    )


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
            "outcome_note": f"Offer expired at {format_human_time(due_time)}.",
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
                "text": f"The deadline for {job['title']} passed; the offer has expired.",
            }
        )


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
    if person_id == player_id and notices_out is not None:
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
