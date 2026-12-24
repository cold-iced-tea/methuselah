"""Courses, suit drills, practical exams (with failure & retake), and dated certificate cards.

Sixteenth additions (Part 1):
- Every described certificate/course in content/courses/*.json can actually be enrolled in,
  drilled, examined, failed and retaken, and completed for a dated card that opens gated jobs.
- Uses the single payment path (`transfer_money`) and single time path (`spend_time` via callback).
"""

from __future__ import annotations

from functools import lru_cache
import json
import sqlite3
from typing import Any, Callable

from methuselah.clock import add_duration, deterministic_float, format_human_time
from methuselah.events import EventLog
from methuselah.gateways import assert_on_station_for_action, pay_or_charge, require_acting_person
from methuselah.ledger import account_balance
from methuselah.operations import RefusalError, ensure_account
from methuselah.refs import person_ref_token
from methuselah.skills import (
    RANK_ORDER,
    assert_body_available_for_activity,
    effective_skill_level,
    effective_skill_rank,
    record_skill_practice,
)
from methuselah.world import effective_person_location, format_open_hours, get_meta, is_place_open


def register_course_handlers(event_log: EventLog) -> None:
    """Register all course and certificate projectors."""
    event_log.register("course_enrolled", _apply_course_enrolled)
    event_log.register("course_drill_completed", _apply_course_drill_completed)
    event_log.register("course_exam_recorded", _apply_course_exam_recorded)
    event_log.register("certificate_issued", _apply_certificate_issued)
    event_log.register("course_enrollment_cancelled", _apply_course_enrollment_cancelled)


def _apply_course_enrolled(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        """
        INSERT OR REPLACE INTO course_enrollments (
            id, course_id, person_id, status, drills_done, drills_required,
            last_drill_day, exam_attempts, last_exam_note, enrolled_at, completed_at, fee_paid
        ) VALUES (?, ?, ?, 'enrolled', 0, ?, NULL, 0, '', ?, NULL, ?)
        """,
        (
            p["enrollment_id"],
            p["course_id"],
            p["person_id"],
            int(p.get("drills_required", 0)),
            event["sim_time"],
            int(p.get("fee_paid", 0)),
        ),
    )


def _apply_course_drill_completed(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        """
        UPDATE course_enrollments
        SET drills_done = drills_done + 1,
            last_drill_day = ?
        WHERE id = ?
        """,
        (str(event["sim_time"])[:10], p["enrollment_id"]),
    )


def _apply_course_exam_recorded(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    passed = bool(p.get("passed", False))
    fee_add = int(p.get("retake_fee", 0))
    if passed:
        conn.execute(
            """
            UPDATE course_enrollments
            SET exam_attempts = exam_attempts + 1,
                last_exam_note = ?,
                status = 'completed',
                completed_at = ?,
                fee_paid = fee_paid + ?
            WHERE id = ?
            """,
            (str(p.get("note", "")), event["sim_time"], fee_add, p["enrollment_id"]),
        )
    else:
        conn.execute(
            """
            UPDATE course_enrollments
            SET exam_attempts = exam_attempts + 1,
                last_exam_note = ?,
                fee_paid = fee_paid + ?
            WHERE id = ?
            """,
            (str(p.get("note", "")), fee_add, p["enrollment_id"]),
        )


def _apply_certificate_issued(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        """
        INSERT OR REPLACE INTO certificates (
            id, certificate_id, holder_id, card_number, issuer_place_id,
            examiner_id, issued_at, expires_at, status
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'valid')
        """,
        (
            p["record_id"],
            p["certificate_id"],
            p["holder_id"],
            p["card_number"],
            p["issuer_place_id"],
            p.get("examiner_id"),
            event["sim_time"],
            p.get("expires_at"),
        ),
    )


def _apply_course_enrollment_cancelled(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        "UPDATE course_enrollments SET status = 'cancelled' WHERE id = ? AND status = 'enrolled'",
        (p["enrollment_id"],),
    )


# ---------- Catalog & lookup helpers ----------


@lru_cache(maxsize=16)
def _parse_courses_json(raw: str) -> dict[str, dict[str, Any]]:
    try:
        items = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    if isinstance(items, dict):
        items = items.get("courses") or []
    return {
        str(c["id"]): c
        for c in items
        if isinstance(c, dict) and c.get("id")
    }


def course_catalog(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    raw = get_meta(conn, "courses_bundle_json")
    if raw is None:
        raw = get_meta(conn, "content_bundle_json", "{}") or "{}"
    return _parse_courses_json(raw)


def resolve_course(conn: sqlite3.Connection, query: str) -> dict[str, Any]:
    catalog = course_catalog(conn)
    q = query.strip().lower()
    if q in catalog:
        return catalog[q]
    matches = [
        c
        for cid, c in catalog.items()
        if q in cid.lower() or q in str(c.get("name", "")).lower()
    ]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        names = ", ".join(m["id"] for m in matches)
        raise RefusalError(f"Ambiguous course '{query}'; matches: {names}")
    raise RefusalError(f"Unknown course '{query}'")


def has_valid_certificate(
    conn: sqlite3.Connection,
    person_id: str,
    certificate_id: str,
    sim_time: str,
) -> bool:
    row = conn.execute(
        """
        SELECT expires_at FROM certificates
        WHERE holder_id = ? AND certificate_id = ? AND status = 'valid'
        ORDER BY issued_at DESC LIMIT 1
        """,
        (person_id, certificate_id),
    ).fetchone()
    if row is None:
        return False
    if row["expires_at"] and sim_time > row["expires_at"]:
        return False
    return True


def certificates_for_person(
    conn: sqlite3.Connection,
    person_id: str,
    sim_time: str,
) -> list[dict[str, Any]]:
    catalog = course_catalog(conn)
    rows = conn.execute(
        "SELECT * FROM certificates WHERE holder_id = ? ORDER BY issued_at ASC, id ASC",
        (person_id,),
    ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        cid = str(r["certificate_id"])
        cdef = catalog.get(cid) or {}
        expired = bool(r["expires_at"] and sim_time > r["expires_at"])
        out.append(
            {
                "certificate_id": cid,
                "name": str(cdef.get("name", cid)),
                "card_number": str(r["card_number"]),
                "issuer_place_id": str(r["issuer_place_id"]),
                "issued_at": str(r["issued_at"]),
                "expires_at": r["expires_at"],
                "status": "expired" if expired else str(r["status"]),
            }
        )
    return out


def list_courses(
    conn: sqlite3.Connection,
    person_id: str,
    sim_time: str,
) -> list[dict[str, Any]]:
    """Return player-safe course catalog with enrollment and certificate status."""
    catalog = course_catalog(conn)
    out: list[dict[str, Any]] = []
    for cid, c in sorted(catalog.items()):
        place = conn.execute("SELECT name, open_hours_json FROM places WHERE id = ?", (c["location_id"],)).fetchone()
        place_name = place["name"] if place else c["location_id"]
        enr = conn.execute(
            """
            SELECT * FROM course_enrollments
            WHERE person_id = ? AND course_id = ? AND status = 'enrolled'
            ORDER BY enrolled_at DESC LIMIT 1
            """,
            (person_id, cid),
        ).fetchone()
        certified = has_valid_certificate(conn, person_id, cid, sim_time)
        entry: dict[str, Any] = {
            "id": cid,
            "name": str(c["name"]),
            "location_id": str(c["location_id"]),
            "location_name": place_name,
            "open_hours": format_open_hours(place["open_hours_json"]) if place else "24h",
            "price": int(c["price"]),
            "retake_fee": int(c.get("retake_fee", 0)),
            "drills_required": int(c.get("drills_required", 0)),
            "drill_hours": int(c.get("drill_hours", 4)),
            "exam_minutes": int(c.get("exam_minutes", 120)),
            "skill_id": c.get("skill_id"),
            "description": str(c.get("description", "")),
            "certified": certified,
            "enrollment": None,
        }
        if enr is not None:
            entry["enrollment"] = {
                "id": str(enr["id"]),
                "status": str(enr["status"]),
                "drills_done": int(enr["drills_done"]),
                "drills_required": int(enr["drills_required"]),
                "exam_attempts": int(enr["exam_attempts"]),
                "last_exam_note": str(enr["last_exam_note"] or ""),
                "ready_for_exam": int(enr["drills_done"]) >= int(enr["drills_required"]),
            }
        out.append(entry)
    return out


# ---------- Enroll, Drill, and Exam (with Failure & Retake) ----------


def _check_course_prerequisites(
    conn: sqlite3.Connection,
    course: dict[str, Any],
    person_id: str,
    sim_time: str,
) -> None:
    reqs = course.get("prerequisites") or {}
    if not isinstance(reqs, dict):
        return
    if "certificate" in reqs:
        req_cert = str(reqs["certificate"])
        if not has_valid_certificate(conn, person_id, req_cert, sim_time):
            raise RefusalError(f"You must hold a valid {req_cert.replace('-', ' ')} first")
    if "skill" in reqs:
        sk = reqs["skill"]
        sid = str(sk["id"])
        min_rank = str(sk.get("min_rank", "competent"))
        cur = effective_skill_rank(conn, person_id, sid, sim_time)
        if RANK_ORDER.get(cur, 0) < RANK_ORDER.get(min_rank, 0):
            raise RefusalError(
                f"Course '{course['name']}' requires {min_rank} standing in {sid.replace('-', ' ')} (currently {cur})"
            )


def validate_course_enroll(
    conn: sqlite3.Connection,
    course_query: str,
    *,
    person_row: sqlite3.Row,
    sim_time: str,
) -> dict[str, Any]:
    """Shared live validator for `propose_course_enroll` and `confirm(course_enroll)`."""
    if person_row["status"] != "alive":
        raise RefusalError("Cannot enroll in courses while deceased")
    if person_row["ship_id"] is not None:
        raise RefusalError("Cannot enroll in a station course while aboard ship")

    course = resolve_course(conn, course_query)
    cid = str(course["id"])
    pid = str(person_row["id"])
    loc = str(course["location_id"])
    if person_row["location_id"] != loc:
        prow = conn.execute("SELECT name FROM places WHERE id = ?", (loc,)).fetchone()
        pname = f"{prow['name']} ({loc})" if prow else loc
        raise RefusalError(f"You must be at {pname} to enroll in {course['name']}")

    place_row = conn.execute("SELECT * FROM places WHERE id = ?", (loc,)).fetchone()
    if place_row is not None:
        ok, reason = is_place_open(place_row, sim_time)
        if not ok:
            raise RefusalError(reason)

    if has_valid_certificate(conn, pid, cid, sim_time):
        raise RefusalError(f"You already hold a valid {course['name']}")

    existing = conn.execute(
        "SELECT id FROM course_enrollments WHERE person_id = ? AND course_id = ? AND status = 'enrolled' LIMIT 1",
        (pid, cid),
    ).fetchone()
    if existing is not None:
        raise RefusalError(f"You are already enrolled in {course['name']}")

    _check_course_prerequisites(conn, course, pid, sim_time)

    price = int(course["price"])
    bal = account_balance(conn, pid)
    if bal < price:
        raise RefusalError(f"Insufficient funds: have {bal} scrip, need {price} scrip for {course['name']}")

    return course


def enroll_in_course(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    course_query: str,
    person_row: sqlite3.Row,
    sim_time: str,
) -> dict[str, Any]:
    """Charge the course fee through `transfer_money` and create the active enrollment."""
    course = validate_course_enroll(conn, course_query, person_row=person_row, sim_time=sim_time)
    cid = str(course["id"])
    pid = str(person_row["id"])
    price = int(course["price"])
    issuer_account = str(course.get("issuer_account") or "civic:port-authority")
    issuer_name = str(course.get("issuer_name") or "Ceres Port Authority")

    ensure_account(
        conn,
        event_log,
        sim_time=sim_time,
        account_id=issuer_account,
        owner_type="civic",
        owner_id=issuer_account,
        name=issuer_name,
    )
    assert_on_station_for_action(conn, pid, action_label="enroll in a course")
    if course.get("instructor_id"):
        require_acting_person(
            conn,
            str(course["instructor_id"]),
            sim_time=sim_time,
            action_label=f"enroll in {course['name']}",
            required_office="course_instructor",
        )
    pay_or_charge(
        conn,
        event_log,
        sim_time=sim_time,
        from_account=pid,
        to_account=issuer_account,
        amount=price,
        description=f"Course enrollment: {course['name']}",
        entry_type="course_fee",
        actor_id=pid,
        location_id=course["location_id"],
    )

    enr_id = f"enr:{cid}:{pid}:{sim_time}"
    drills_req = int(course.get("drills_required", 0))
    event_log.append(
        sim_time=sim_time,
        event_type="course_enrolled",
        actor_id=pid,
        location_id=course["location_id"],
        visibility="public",
        payload={
            "enrollment_id": enr_id,
            "course_id": cid,
            "person_id": pid,
            "drills_required": drills_req,
            "fee_paid": price,
        },
    )
    bal_after = account_balance(conn, pid)
    if drills_req > 0:
        next_step = (
            f"Run `course drill {cid}` here across {drills_req} "
            f"{'day' if drills_req == 1 else 'days'} ({int(course.get('drill_hours', 4))}h each), "
            f"then sit the exam with `course exam {cid}`."
        )
    else:
        next_step = f"Run `course exam {cid}` here to complete your check ({int(course.get('exam_minutes', 30))}m)."

    return {
        "enrollment_id": enr_id,
        "course_id": cid,
        "course_name": course["name"],
        "fee_paid": price,
        "balance": bal_after,
        "drills_required": drills_req,
        "summary": f"Enrolled in {course['name']} for {price} scrip (balance: {bal_after} scrip).",
        "next_step": next_step,
    }


def run_course_drill(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    course_query: str,
    person_row: sqlite3.Row,
    sim_time: str,
    advance_fn: Callable[..., dict[str, Any]],
) -> dict[str, Any]:
    """Complete one scheduled drill day for an enrolled course."""
    if person_row["status"] != "alive" or person_row["ship_id"] is not None:
        raise RefusalError("You must be alive and on the station to run a course drill")

    course = resolve_course(conn, course_query)
    cid = str(course["id"])
    pid = str(person_row["id"])
    enr = conn.execute(
        "SELECT * FROM course_enrollments WHERE person_id = ? AND course_id = ? AND status = 'enrolled' LIMIT 1",
        (pid, cid),
    ).fetchone()
    if enr is None:
        raise RefusalError(f"You are not enrolled in {course['name']}; enroll first")

    drills_done = int(enr["drills_done"])
    drills_req = int(enr["drills_required"])
    if drills_done >= drills_req:
        raise RefusalError(
            f"All {drills_req} required drills for {course['name']} are complete; take the exam with `course exam {cid}`"
        )

    loc = str(course["location_id"])
    if person_row["location_id"] != loc:
        prow = conn.execute("SELECT name FROM places WHERE id = ?", (loc,)).fetchone()
        pname = f"{prow['name']} ({loc})" if prow else loc
        raise RefusalError(f"You must be at {pname} to run drills for {course['name']}")

    today = sim_time[:10]
    if enr["last_drill_day"] == today:
        raise RefusalError(
            f"You have already completed today's drill for {course['name']}; return tomorrow for the next drill day"
        )

    drill_hours = int(course.get("drill_hours", 4))
    assert_body_available_for_activity(
        conn,
        pid,
        activity=f"running a course drill for {course['name']}",
        sim_time=sim_time,
        duration_minutes=drill_hours * 60,
        allow_active_shift=False,
        is_self=True,
    )
    place_row = conn.execute("SELECT * FROM places WHERE id = ?", (loc,)).fetchone()
    if place_row is not None:
        from methuselah.time_flow import check_place_open_for_span

        ok, reason = check_place_open_for_span(place_row, sim_time, drill_hours * 60)
        if not ok:
            raise RefusalError(reason)

    target_time = add_duration(sim_time, hours=drill_hours)
    adv = advance_fn(
        target_time,
        through=False,
        stop_on_notices=False,
        reason=f"course_drill:{cid}",
        actor_id=pid,
        expected_place=loc,
    )
    if adv.get("stopped_for_decision"):
        raise RefusalError(adv.get("stop_reason") or "A pending decision must be resolved first")
    if not adv.get("recheck_ok", True):
        raise RefusalError(adv.get("recheck_reason") or "Drill could not be completed")
    now = adv["time"]

    # Re-check liveness, station presence, and location after time passes
    p_after = conn.execute("SELECT status, ship_id, location_id FROM people WHERE id = ?", (pid,)).fetchone()
    if p_after is None or p_after["status"] != "alive" or p_after["ship_id"] is not None or str(p_after["location_id"]) != loc:
        raise RefusalError("Drill could not finish because you are no longer on station at the training site")

    event_log.append(
        sim_time=now,
        event_type="course_drill_completed",
        actor_id=pid,
        location_id=loc,
        visibility="public",
        payload={
            "enrollment_id": enr["id"],
            "course_id": cid,
            "drill_number": drills_done + 1,
            "hours": drill_hours,
        },
    )

    skill_progress = None
    if course.get("skill_id"):
        skill_progress = record_skill_practice(
            conn,
            event_log,
            person_id=pid,
            skill_id=str(course["skill_id"]),
            difficulty=int(course.get("drill_difficulty", 2)),
            hours=float(drill_hours),
            sim_time=now,
            location_id=loc,
            source=f"course_drill:{cid}",
            employer_id=course.get("examiner_id"),
        )

    done_after = drills_done + 1
    drill_notes = course.get("drill_notes") or []
    note = (
        str(drill_notes[min(done_after - 1, len(drill_notes) - 1)])
        if drill_notes
        else f"Completed drill day {done_after} of {drills_req} for {course['name']}."
    )
    ready = done_after >= drills_req
    next_step = (
        f"Drills complete; run `course exam {cid}` here to take the practical exam."
        if ready
        else f"Return tomorrow for drill day {done_after + 1} of {drills_req} (`course drill {cid}`)."
    )
    return {
        "course_id": cid,
        "course_name": course["name"],
        "drills_done": done_after,
        "drills_required": drills_req,
        "ready_for_exam": ready,
        "hours": drill_hours,
        "drill_note": note,
        "skill_progress": skill_progress,
        "summary": f"{note} ({done_after}/{drills_req} drills done).",
        "next_step": next_step,
        "time": now,
    }


def validate_course_exam(
    conn: sqlite3.Connection,
    course_query: str,
    *,
    person_row: sqlite3.Row,
    sim_time: str,
) -> tuple[dict[str, Any], sqlite3.Row, int]:
    """Validate course exam eligibility and return (course, enrollment_row, retake_fee_due)."""
    if person_row["status"] != "alive" or person_row["ship_id"] is not None:
        raise RefusalError("You must be alive and on the station to take a course exam")

    course = resolve_course(conn, course_query)
    cid = str(course["id"])
    pid = str(person_row["id"])
    enr = conn.execute(
        "SELECT * FROM course_enrollments WHERE person_id = ? AND course_id = ? AND status = 'enrolled' LIMIT 1",
        (pid, cid),
    ).fetchone()
    if enr is None:
        if has_valid_certificate(conn, pid, cid, sim_time):
            raise RefusalError(f"You already hold a valid {course['name']}")
        raise RefusalError(f"You are not enrolled in {course['name']}; enroll first")

    drills_done = int(enr["drills_done"])
    drills_req = int(enr["drills_required"])
    if drills_done < drills_req:
        raise RefusalError(
            f"Complete all {drills_req} drill days before the exam ({drills_done}/{drills_req} done)"
        )

    loc = str(course["location_id"])
    if person_row["location_id"] != loc:
        prow = conn.execute("SELECT name FROM places WHERE id = ?", (loc,)).fetchone()
        pname = f"{prow['name']} ({loc})" if prow else loc
        raise RefusalError(f"You must be at {pname} to sit the exam for {course['name']}")

    exam_minutes = int(course.get("exam_minutes", 120))
    assert_body_available_for_activity(
        conn,
        pid,
        activity=f"sitting the exam for {course['name']}",
        sim_time=sim_time,
        duration_minutes=exam_minutes,
        allow_active_shift=False,
        is_self=True,
    )
    place_row = conn.execute("SELECT * FROM places WHERE id = ?", (loc,)).fetchone()
    if place_row is not None:
        from methuselah.time_flow import check_place_open_for_span

        ok, reason = check_place_open_for_span(place_row, sim_time, exam_minutes)
        if not ok:
            raise RefusalError(reason)

    attempts = int(enr["exam_attempts"] or 0)
    retake_fee = int(course.get("retake_fee", 0)) if attempts > 0 else 0
    if retake_fee > 0:
        bal = account_balance(conn, pid)
        if bal < retake_fee:
            raise RefusalError(
                f"Insufficient funds for retake fee: have {bal} scrip, need {retake_fee} scrip"
            )
    return course, enr, retake_fee


def run_course_exam(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    course_query: str,
    person_row: sqlite3.Row,
    sim_time: str,
    advance_fn: Callable[..., dict[str, Any]],
) -> dict[str, Any]:
    """Sit the practical exam for an enrolled course (can fail and be retaken; issues dated card on pass)."""
    course, enr, retake_fee = validate_course_exam(
        conn, course_query, person_row=person_row, sim_time=sim_time
    )
    cid = str(course["id"])
    pid = str(person_row["id"])
    loc = str(course["location_id"])
    attempts_before = int(enr["exam_attempts"] or 0)
    attempt_num = attempts_before + 1

    if retake_fee > 0:
        issuer_account = str(course.get("issuer_account") or "civic:port-authority")
        issuer_name = str(course.get("issuer_name") or "Ceres Port Authority")
        ensure_account(
            conn,
            event_log,
            sim_time=sim_time,
            account_id=issuer_account,
            owner_type="civic",
            owner_id=issuer_account,
            name=issuer_name,
        )
        pay_or_charge(
            conn,
            event_log,
            sim_time=sim_time,
            from_account=pid,
            to_account=issuer_account,
            amount=retake_fee,
            description=f"Exam retake fee: {course['name']} (attempt {attempt_num})",
            entry_type="course_retake_fee",
            actor_id=pid,
            location_id=loc,
        )

    exam_minutes = int(course.get("exam_minutes", 120))
    target_time = add_duration(sim_time, minutes=exam_minutes)
    adv = advance_fn(
        target_time,
        through=False,
        stop_on_notices=False,
        reason=f"course_exam:{cid}",
        actor_id=pid,
        expected_place=loc,
    )
    if adv.get("stopped_for_decision"):
        raise RefusalError(adv.get("stop_reason") or "A pending decision must be resolved first")
    if not adv.get("recheck_ok", True):
        raise RefusalError(adv.get("recheck_reason") or "Exam could not be completed")
    now = adv["time"]

    # Re-check liveness, station presence, and location after time passes
    p_after = conn.execute("SELECT status, ship_id, location_id FROM people WHERE id = ?", (pid,)).fetchone()
    if p_after is None or p_after["status"] != "alive" or p_after["ship_id"] is not None or str(p_after["location_id"]) != loc:
        raise RefusalError("Exam could not finish because you are no longer on station at the exam venue")

    # Deterministic pass/fail roll weighted by skill level and attempt count
    skill_id = course.get("skill_id")
    eff_lvl = effective_skill_level(conn, pid, str(skill_id), now) if skill_id else 0.0
    base_pass = float(course.get("base_pass_chance", 0.72))
    skill_bonus = min(0.24, eff_lvl / 90.0)
    retake_bonus = 0.16 * attempts_before
    pass_prob = min(0.99, max(0.25, base_pass + skill_bonus + retake_bonus))

    seed = int(get_meta(conn, "seed", "1") or "1")
    roll = deterministic_float(seed, pid, cid, "exam", attempt_num)
    passed = roll < pass_prob

    event_log.append(
        sim_time=now,
        event_type="chance_rolled",
        actor_id=pid,
        visibility="system",
        payload={
            "domain": f"course_exam:{cid}:attempt:{attempt_num}",
            "seed": seed,
            "roll": roll,
            "threshold": round(pass_prob, 4),
            "succeeded": passed,
        },
    )

    skill_progress = None
    if skill_id:
        skill_progress = record_skill_practice(
            conn,
            event_log,
            person_id=pid,
            skill_id=str(skill_id),
            difficulty=int(course.get("exam_difficulty", 2)),
            hours=max(0.5, exam_minutes / 60.0),
            sim_time=now,
            location_id=loc,
            source=f"course_exam:{cid}",
            employer_id=course.get("examiner_id"),
        )

    if passed:
        prefix = str(course.get("card_prefix") or "CER-CERT")
        year = now[:4]
        seq_count = int(
            conn.execute("SELECT COUNT(*) FROM certificates WHERE certificate_id = ?", (cid,)).fetchone()[0]
        ) + 1
        card_number = f"{prefix}-{year}-{seq_count:04d}"
        validity_days = int(course.get("validity_days", 730))
        expires_at = add_duration(now, days=validity_days) if validity_days > 0 else None
        pass_note = str(course.get("pass_note") or f"Passed practical exam for {course['name']}.")

        event_log.append(
            sim_time=now,
            event_type="course_exam_recorded",
            actor_id=pid,
            location_id=loc,
            visibility="public",
            payload={
                "enrollment_id": enr["id"],
                "course_id": cid,
                "attempt": attempt_num,
                "passed": True,
                "retake_fee": retake_fee,
                "note": pass_note,
            },
        )
        event_log.append(
            sim_time=now,
            event_type="certificate_issued",
            actor_id=course.get("examiner_id") or "system",
            location_id=loc,
            visibility="public",
            payload={
                "record_id": f"cert:{cid}:{pid}:{now}",
                "certificate_id": cid,
                "holder_id": pid,
                "card_number": card_number,
                "issuer_place_id": loc,
                "examiner_id": course.get("examiner_id"),
                "expires_at": expires_at,
            },
        )
        # Days 2-5 echo: earning a real certificate gets noticed once by dockside contacts who care
        cert_name = str(course.get("name") or cid)
        cert_remark_targets: list[tuple[str, str, list[str]]] = [
            (
                "wanjiru-lindqvist",
                f"Saw your name cleared the {cert_name} practical — half the counter crowd takes two tries at that.",
                ["cert", "certificate", "berth", "work", "exam", "shift"],
            )
        ]
        if cid == "vacuum-safety-cert":
            cert_remark_targets.append(
                (
                    "daria-osei",
                    f"Heard you cleared your {cert_name} ({card_number}) — puts you straight on the eligible list for Veridian Loop's cargo-hand berth.",
                    ["berth", "veridian", "cert", "certificate", "cargo", "ship"],
                )
            )
        for target_npc, rtxt, rtopics in cert_remark_targets:
            rem_id = f"cert-remark:{cid}:{pid}:{target_npc}"
            if (
                conn.execute("SELECT 1 FROM people WHERE id = ? AND status = 'alive'", (target_npc,)).fetchone() is not None
                and conn.execute("SELECT 1 FROM thread_remarks WHERE id = ?", (rem_id,)).fetchone() is None
            ):
                event_log.append(
                    sim_time=now,
                    event_type="thread_remark_queued",
                    actor_id="system",
                    location_id=loc,
                    visibility="system",
                    payload={
                        "remark_id": rem_id,
                        "request_id": rem_id,
                        "person_id": target_npc,
                        "target_player_id": pid,
                        "text": rtxt,
                        "topics": rtopics,
                    },
                )
        exp_txt = f", valid until {expires_at[:10]}" if expires_at else ""
        summary = (
            f"Passed the {course['name']} exam on attempt {attempt_num}. "
            f"Issued dated card {card_number} ({now[:10]}{exp_txt}). {pass_note}"
        )
        return {
            "course_id": cid,
            "course_name": course["name"],
            "passed": True,
            "attempt": attempt_num,
            "retake_fee_paid": retake_fee,
            "card": {
                "certificate_id": cid,
                "card_number": card_number,
                "issued_at": now,
                "expires_at": expires_at,
            },
            "skill_progress": skill_progress,
            "summary": summary,
            "time": now,
        }

    fail_notes = course.get("fail_notes") or [
        "Timing slipped on the pressure-seal check; the examiner marked a fail."
    ]
    fail_note = str(fail_notes[(attempt_num - 1) % len(fail_notes)])
    event_log.append(
        sim_time=now,
        event_type="course_exam_recorded",
        actor_id=pid,
        location_id=loc,
        visibility="public",
        payload={
            "enrollment_id": enr["id"],
            "course_id": cid,
            "attempt": attempt_num,
            "passed": False,
            "retake_fee": retake_fee,
            "note": fail_note,
        },
    )
    next_retake = int(course.get("retake_fee", 0))
    fee_bit = f" for a {next_retake} scrip retake fee" if next_retake > 0 else ""
    summary = (
        f"Failed the {course['name']} exam (attempt {attempt_num}): {fail_note} "
        f"You can retake the exam here{fee_bit}."
    )
    return {
        "course_id": cid,
        "course_name": course["name"],
        "passed": False,
        "attempt": attempt_num,
        "retake_fee_paid": retake_fee,
        "next_retake_fee": next_retake,
        "failure_note": fail_note,
        "skill_progress": skill_progress,
        "summary": summary,
        "next_step": f"Run `course exam {cid}` here to retake{fee_bit}.",
        "time": now,
    }


def on_person_dies_courses(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    sim_time: str,
    reason: str = "person_died",
) -> None:
    """Cancel active course enrollments when a person dies or goes missing."""
    rows = conn.execute(
        "SELECT id FROM course_enrollments WHERE person_id = ? AND status = 'enrolled' ORDER BY id ASC",
        (person_id,),
    ).fetchall()
    for r in rows:
        event_log.append(
            sim_time=sim_time,
            event_type="course_enrollment_cancelled",
            actor_id="system",
            visibility="system",
            payload={"enrollment_id": r["id"], "reason": reason},
        )


def verify_courses(conn: sqlite3.Connection) -> list[str]:
    """Integrity checks for courses and certificates (run by `check` and `rebuild`)."""
    errors: list[str] = []
    for e in conn.execute("SELECT * FROM course_enrollments ORDER BY id").fetchall():
        if int(e["drills_done"]) < 0 or int(e["fee_paid"]) < 0 or int(e["exam_attempts"]) < 0:
            errors.append(f"Course invariant: enrollment '{e['id']}' has negative counters")
        if e["status"] == "enrolled":
            prow = conn.execute("SELECT status FROM people WHERE id = ?", (e["person_id"],)).fetchone()
            if prow is None or prow["status"] != "alive":
                errors.append(
                    f"Course invariant: non-living person '{e['person_id']}' has active enrollment '{e['id']}'"
                )
    for c in conn.execute("SELECT * FROM certificates ORDER BY id").fetchall():
        if c["expires_at"] and c["expires_at"] < c["issued_at"]:
            errors.append(f"Certificate invariant: '{c['id']}' expires before issued_at")
    return errors
