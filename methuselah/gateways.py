"""Single gateways for time, trust, money, acting officials, and open-thing lifecycles.

Every module in `methuselah` must route these five cross-cutting invariants through here
rather than mutating the clock, relationships, ledger, official actions, or open state directly:

  1. Spending the player's hours (`spend_player_hours`, `assert_on_station_for_action`)
  2. Changing trust (`change_trust`)
  3. Paying or charging someone (`pay_or_charge`, `post_balanced_ledger`)
  4. Acting in a person's name (`require_acting_person`, `resolve_acting_official`)
  5. Open-thing lifecycle transitions (`register_open_thing`, `dispatch_person_death`,
     `dispatch_person_departure`, `dispatch_person_return`, `dispatch_player_takeover`)
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import sqlite3
from typing import TYPE_CHECKING, Any, Callable

from methuselah.clock import add_duration, seconds_between
from methuselah.events import EventLog
from methuselah.operations import RefusalError, ensure_account, transfer_money
from methuselah.refs import person_ref_token
from methuselah.world import effective_person_location, get_meta

if TYPE_CHECKING:
    from methuselah.engine import Engine


# ---------------------------------------------------------------------------
# 1. Spending the player's hours (single time & body-availability gateway)
# ---------------------------------------------------------------------------


def _active_salvage_run_row(conn: sqlite3.Connection, player_id: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM salvage_runs WHERE player_id = ? AND status = 'active' ORDER BY updated_event_seq DESC LIMIT 1",
        (player_id,),
    ).fetchone()


def assert_on_station_for_action(
    conn: sqlite3.Connection,
    player_id: str,
    *,
    action_label: str,
    allow_on_salvage: bool = False,
    allow_aboard_ship: bool = False,
) -> sqlite3.Row:
    """Verify `player_id` is alive and physically on Ceres (not underway aboard ship or out on a wreck)."""
    player = conn.execute("SELECT * FROM people WHERE id = ?", (player_id,)).fetchone()
    if player is None or player["status"] != "alive":
        raise RefusalError(f"Cannot {action_label} while deceased")
    if not allow_aboard_ship and player["ship_id"] is not None:
        raise RefusalError(f"Cannot {action_label} while aboard an underway ship")
    if not allow_on_salvage and _active_salvage_run_row(conn, player_id) is not None:
        raise RefusalError(
            f"Cannot {action_label} while out on a salvage run aboard Second Thought; finish or return to Ceres first."
        )
    return player


def spend_player_hours(
    engine: "Engine",
    *,
    activity: str,
    reason: str,
    minutes: int | None = None,
    target_time: str | None = None,
    check_body: bool = True,
    allow_on_salvage: bool = False,
    allow_aboard_ship: bool = False,
    allow_active_shift: bool = False,
    through: bool = False,
    stop_on_notices: bool = False,
    actor_id: str | None = None,
    expected_place: str | None = None,
    deadline: str | None = None,
    on_complete: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Single gateway for advancing the clock for a player activity.

    Enforces:
      - Player is alive and on station (unless `allow_on_salvage` / `allow_aboard_ship`).
      - One body does one thing at a time via `assert_body_available_for_activity`
        whenever `check_body=True` and `not allow_active_shift`.
      - Advances the clock through `engine._advance_to(...)`.
    """
    from methuselah.skills import assert_body_available_for_activity

    pid = actor_id or engine._player_id()
    now = engine._current_time()
    assert_on_station_for_action(
        engine.conn,
        pid,
        action_label=activity.replace("_", " "),
        allow_on_salvage=allow_on_salvage,
        allow_aboard_ship=allow_aboard_ship,
    )

    if target_time is None:
        mins = max(0, int(minutes or 0))
        target = add_duration(now, minutes=mins)
    else:
        target = target_time
        mins = max(0, seconds_between(now, target) // 60)

    if check_body and not allow_active_shift:
        assert_body_available_for_activity(
            engine.conn,
            person_id=pid,
            activity=activity,
            duration_minutes=max(1, mins),
            sim_time=now,
            allow_active_shift=False,
        )

    return engine._advance_to(
        target,
        through=through,
        stop_on_notices=stop_on_notices,
        reason=reason,
        actor_id=pid,
        expected_place=expected_place,
        deadline=deadline,
        on_complete=on_complete,
    )


# ---------------------------------------------------------------------------
# 2. Changing trust (single relationship/trust gateway)
# ---------------------------------------------------------------------------


def _source_trust_gained_today(
    conn: sqlite3.Connection,
    npc_id: str,
    target_id: str,
    day_prefix: str,
    source_tag: str,
) -> int:
    rows = conn.execute(
        """
        SELECT payload_json FROM events
        WHERE event_type = 'relationship_updated' AND sim_time LIKE ?
        ORDER BY seq ASC
        """,
        (f"{day_prefix}%",),
    ).fetchall()
    total = 0
    for r in rows:
        try:
            p = json.loads(r["payload_json"])
        except (ValueError, TypeError):
            continue
        if p.get("person_id") != npc_id or p.get("target_id") != target_id:
            continue
        if str(p.get("source") or "") != source_tag and not str(p.get("note") or "").startswith(source_tag):
            continue
        d = int(p.get("trust_delta") if p.get("trust_delta") is not None else p.get("delta", 0))
        if d > 0:
            total += d
    return total


def change_trust(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    npc_id: str,
    target_id: str,
    delta: int,
    sim_time: str,
    note: str = "",
    location_id: str | None = None,
    actor_id: str | None = None,
    visibility: str = "private",
    source: str = "",
    kind: str | None = None,
    max_daily_for_source: int | None = None,
    allow_dead_npc: bool = False,
) -> tuple[int, int]:
    """Single gateway for ALL relationship/trust mutations.

    Enforces:
      - Dead or missing NPCs never gain or change trust (unless `allow_dead_npc=True`).
      - All positive trust gains toward the player pass through `apply_capped_trust_gain`
        (enforcing `DAILY_TRUST_GAIN_CAP = 18` across ALL sources combined per NPC per day).
      - Optional per-source daily cap (`max_daily_for_source`, e.g. appointments).
      - Negative deltas are applied cleanly and clamped to [-100, 100].
    """
    from methuselah.friendship import apply_capped_trust_gain

    rel = conn.execute(
        "SELECT trust, kind FROM relationships WHERE person_id = ? AND target_id = ?",
        (npc_id, target_id),
    ).fetchone()
    cur_t = int(rel["trust"]) if rel is not None else 0

    if not allow_dead_npc:
        npc_row = conn.execute("SELECT status FROM people WHERE id = ?", (npc_id,)).fetchone()
        if npc_row is not None and npc_row["status"] != "alive":
            return 0, cur_t

    req_delta = int(delta)
    if req_delta == 0:
        return 0, cur_t

    if req_delta > 0:
        if max_daily_for_source is not None and source:
            used_src = _source_trust_gained_today(conn, npc_id, target_id, sim_time[:10], source)
            left_src = max(0, int(max_daily_for_source) - used_src)
            req_delta = min(req_delta, left_src)
            if req_delta <= 0:
                return 0, cur_t
        tagged_note = note if (not source or note.startswith(source)) else f"{source}: {note}" if note else source
        return apply_capped_trust_gain(
            conn,
            event_log,
            sim_time=sim_time,
            npc_id=npc_id,
            target_id=target_id,
            delta=req_delta,
            note=tagged_note,
            location_id=location_id,
            visibility=visibility,
            actor_id=actor_id,
        )

    new_t = max(-100, min(100, cur_t + req_delta))
    rel_kind = kind or (str(rel["kind"]) if (rel is not None and rel["kind"]) else "acquaintance")
    payload: dict[str, Any] = {
        "person_id": npc_id,
        "target_id": target_id,
        "trust": new_t,
        "trust_delta": req_delta,
        "kind": rel_kind,
        "note": note,
    }
    if source:
        payload["source"] = source
    event_log.append(
        sim_time=sim_time,
        event_type="relationship_updated",
        actor_id=actor_id if actor_id is not None else npc_id,
        location_id=location_id,
        visibility=visibility,
        payload=payload,
    )
    return req_delta, new_t


# ---------------------------------------------------------------------------
# 3. Paying or charging someone (single money / ledger gateway)
# ---------------------------------------------------------------------------


def pay_or_charge(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    from_account: str,
    to_account: str,
    amount: int,
    sim_time: str,
    description: str,
    entry_type: str = "transfer",
    actor_id: str | None = None,
    location_id: str | None = None,
    visibility: str = "public",
    allow_default: bool = False,
    debt_id: str | None = None,
    route_dead_payee: bool = True,
    allow_dead_payer: bool = False,
) -> tuple[str, int]:
    """Single gateway for paying or charging any account.

    Enforces:
      - Dead or missing people cannot be charged unless `allow_dead_payer=True` (estate settlement),
        and `allow_default` is NEVER allowed on a dead/missing person.
      - Payments to a dead or missing person are NEVER deposited into their dead account:
        when `route_dead_payee=True` (default), routes cleanly through `settle_estate_receivable`
        (settling estate debts first, then probate hold / living heir / public auction);
        when `route_dead_payee=False`, raises `RefusalError`.
    """
    amt = int(amount)
    if amt <= 0:
        raise RefusalError("Payment amount must be positive")

    from_person = conn.execute("SELECT status FROM people WHERE id = ?", (from_account,)).fetchone()
    if from_person is not None and from_person["status"] != "alive":
        if not allow_dead_payer:
            raise RefusalError(f"Cannot charge deceased or missing person {person_ref_token(from_account)}")
        if allow_default:
            raise RefusalError("Cannot extend credit to a deceased or missing account")

    to_person = conn.execute("SELECT status FROM people WHERE id = ?", (to_account,)).fetchone()
    if to_person is not None and to_person["status"] != "alive":
        if not route_dead_payee:
            raise RefusalError(f"Cannot pay deceased or missing person {person_ref_token(to_account)}")
        from methuselah.obligations import settle_estate_receivable

        return settle_estate_receivable(
            conn,
            event_log,
            sim_time=sim_time,
            from_account=from_account,
            original_payee_id=to_account,
            amount=amt,
            description=description,
            entry_type=entry_type,
            actor_id=actor_id,
            location_id=location_id,
            allow_default=allow_default,
            debt_id=debt_id,
        )

    transfer_money(
        conn,
        event_log,
        sim_time=sim_time,
        from_account=from_account,
        to_account=to_account,
        amount=amt,
        description=description,
        entry_type=entry_type,
        actor_id=actor_id,
        location_id=location_id,
        visibility=visibility,
        allow_default=allow_default,
        debt_id=debt_id,
    )
    return to_account, event_log.last_seq()


def post_balanced_ledger(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    entry_type: str,
    description: str,
    lines: list[dict[str, Any]],
    actor_id: str = "system",
    location_id: str | None = None,
    visibility: str = "public",
    route_dead_payees: bool = True,
) -> int:
    """Single gateway for multi-line balanced ledger entries (opening equity, bundled living costs, hold refunds).

    Verifies zero-sum balance and automatically re-routes any positive credit (`delta > 0`) targeting
    a deceased/missing person through `resolve_receivable_destination` so dead accounts never receive funds.
    """
    if not lines:
        raise RefusalError("Ledger entry must contain at least one line")
    total = sum(int(line["delta"]) for line in lines)
    if total != 0:
        raise RefusalError(f"Unbalanced ledger entry (sum={total})")

    resolved_lines: list[dict[str, Any]] = []
    if route_dead_payees:
        from methuselah.obligations import resolve_receivable_destination

        for line in lines:
            acc = str(line["account_id"])
            delta = int(line["delta"])
            if delta > 0:
                p_row = conn.execute("SELECT status FROM people WHERE id = ?", (acc,)).fetchone()
                if p_row is not None and p_row["status"] != "alive":
                    dest, _ = resolve_receivable_destination(
                        conn, event_log, sim_time=sim_time, original_payee_id=acc
                    )
                    acc = dest
            resolved_lines.append({"account_id": acc, "delta": delta})
    else:
        resolved_lines = [{"account_id": str(l["account_id"]), "delta": int(l["delta"])} for l in lines]

    event_log.append(
        sim_time=sim_time,
        event_type="ledger_posted",
        actor_id=actor_id,
        location_id=location_id,
        visibility=visibility,
        payload={
            "entry_type": entry_type,
            "description": description,
            "lines": resolved_lines,
        },
    )
    return event_log.last_seq()


# ---------------------------------------------------------------------------
# 4. Acting in a person's name (alive, present, and in that office)
# ---------------------------------------------------------------------------


def _person_holds_office(
    conn: sqlite3.Connection,
    person_row: sqlite3.Row,
    office: str,
    *,
    subject_id: str | None = None,
) -> bool:
    pid = str(person_row["id"])
    off = office.strip().lower()
    if off == "salvage_supervisor":
        return pid == "petra-solis"
    if off == "salvage_captain":
        sh = conn.execute("SELECT captain_id, status FROM ships WHERE id = 'second-thought'").fetchone()
        if sh is not None:
            return str(sh["captain_id"] or "") == pid and str(sh["status"] or "") not in ("lost", "grounded")
        return pid == "sanaa-haddad"
    if off == "ship_captain" and subject_id:
        sh = conn.execute("SELECT captain_id FROM ships WHERE id = ?", (subject_id,)).fetchone()
        return sh is not None and str(sh["captain_id"] or "") == pid
    if off == "apprentice_master":
        return True
    if off == "course_instructor":
        return True
    if off == "employer" and subject_id:
        j = conn.execute("SELECT employer_id FROM jobs WHERE id = ?", (subject_id,)).fetchone()
        return j is not None and str(j["employer_id"] or "") == pid
    return True


def require_acting_person(
    conn: sqlite3.Connection,
    person_id: str,
    *,
    sim_time: str,
    action_label: str,
    required_place_id: str | None = None,
    must_be_present: bool = False,
    required_office: str | None = None,
    subject_id: str | None = None,
    allow_off_station: bool = False,
) -> sqlite3.Row:
    """Verify a person may act in their own name right now: alive, on station, present if required, and in office."""
    person = conn.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone()
    tok = person_ref_token(person_id) if person is not None else person_id
    if person is None or person["status"] != "alive":
        raise RefusalError(f"Cannot {action_label}: {tok} is no longer available.")
    if not allow_off_station and person["ship_id"] is not None:
        raise RefusalError(f"Cannot {action_label}: {tok} is currently off-station aboard a ship.")
    if required_office and not _person_holds_office(conn, person, required_office, subject_id=subject_id):
        raise RefusalError(f"Cannot {action_label}: {tok} no longer holds that office.")
    if must_be_present and required_place_id:
        loc_id, _ = effective_person_location(conn, person, sim_time)
        if loc_id != required_place_id:
            raise RefusalError(f"Cannot {action_label}: {tok} is not here right now.")
    return person


def resolve_acting_official(
    conn: sqlite3.Connection,
    person_id: str | None,
    *,
    office_title: str,
    sim_time: str | None = None,
    require_on_station: bool = True,
) -> tuple[bool, str]:
    """Check whether a named official can act in delayed/institutional updates.

    Returns `(True, person_ref_token(person_id))` when the official is alive (and on station
    if `require_on_station=True`), or `(False, f'the {office_title} desk')` when deceased,
    missing, or off-station so delayed records/boards never narrate a ghost acting.
    """
    if not person_id:
        return False, f"the {office_title} desk"
    row = conn.execute("SELECT id, status, ship_id FROM people WHERE id = ?", (person_id,)).fetchone()
    if row is None or row["status"] != "alive":
        return False, f"the {office_title} desk"
    if require_on_station and row["ship_id"] is not None:
        return False, f"the {office_title} desk"
    return True, person_ref_token(str(row["id"]))


# ---------------------------------------------------------------------------
# 5. Open-thing lifecycle registry (death, departure, takeover, return)
# ---------------------------------------------------------------------------

LifecycleHandler = Callable[..., Any]


@dataclass(frozen=True)
class OpenThingLifecycle:
    name: str
    table_or_kind: str
    owner_module: str
    on_death: LifecycleHandler
    on_departure: LifecycleHandler
    on_takeover: LifecycleHandler
    on_return: LifecycleHandler | None = None


OPEN_THING_LIFECYCLES: dict[str, OpenThingLifecycle] = {}
_LIFECYCLES_INITIALIZED = False


def register_open_thing(
    *,
    name: str,
    table_or_kind: str,
    owner_module: str,
    on_death: LifecycleHandler,
    on_departure: LifecycleHandler,
    on_takeover: LifecycleHandler,
    on_return: LifecycleHandler | None = None,
) -> OpenThingLifecycle:
    """Register how an open stateful entity responds to death/missing, departure, takeover, and return."""
    if not callable(on_death) or not callable(on_departure) or not callable(on_takeover):
        raise ValueError(f"Open thing '{name}' must provide callable on_death, on_departure, and on_takeover handlers")
    entry = OpenThingLifecycle(
        name=name,
        table_or_kind=table_or_kind,
        owner_module=owner_module,
        on_death=on_death,
        on_departure=on_departure,
        on_takeover=on_takeover,
        on_return=on_return,
    )
    OPEN_THING_LIFECYCLES[name] = entry
    return entry


def registered_open_thing_tables() -> set[str]:
    """Return every DB table or due-event kind covered by the open-thing lifecycle registry."""
    ensure_all_lifecycles_registered()
    return {entry.table_or_kind for entry in OPEN_THING_LIFECYCLES.values()}


def _noop_lifecycle(*args: Any, **kwargs: Any) -> None:
    return None


def ensure_all_lifecycles_registered() -> dict[str, OpenThingLifecycle]:
    """Idempotently register every open stateful entity across the engine."""
    global _LIFECYCLES_INITIALIZED
    if _LIFECYCLES_INITIALIZED:
        return OPEN_THING_LIFECYCLES

    from methuselah.courses import on_person_dies_courses
    from methuselah.details_and_requests import close_person_threads_on_unavailable, on_heir_takeover
    from methuselah.lives import (
        on_person_becomes_player_lives,
        on_person_disembarks_ship_lives,
        on_person_unavailable,
    )
    from methuselah.lodging import (
        on_person_becomes_player_lodging,
        on_person_boards_ship_lodging,
        on_person_dies_lodging,
        on_person_disembarks_ship_lodging,
    )
    from methuselah.obligations import extinguish_self_owed_obligations_and_debts
    from methuselah.records import on_official_unavailable_records
    from methuselah.salvage import (
        on_person_becomes_player_salvage,
        on_person_departs_salvage,
        on_person_dies_salvage,
        on_person_dies_salvage_tickets,
    )
    from methuselah.skills import (
        apply_apprentice_heir_inheritance,
        on_person_dies_skills_and_apprenticeships,
    )
    from methuselah.time_flow import on_person_boards_ship_shifts, on_person_dies_shifts
    from methuselah.transitions import (
        on_person_becomes_player_appointments_and_promises,
        on_person_boards_ship_appointments_and_promises,
        on_person_dies_appointments_and_promises,
    )

    # 1. Active salvage runs
    register_open_thing(
        name="salvage_runs",
        table_or_kind="salvage_runs",
        owner_module="methuselah.salvage",
        on_death=lambda conn, log, *, person_id, sim_time, reason, context: on_person_dies_salvage(
            conn, log, person_id=person_id, sim_time=sim_time, reason=reason
        ),
        on_departure=lambda conn, log, *, person_id, sim_time, reason, context: on_person_departs_salvage(
            conn, log, person_id=person_id, sim_time=sim_time, reason=reason, ship_id=context.get("ship_id")
        ),
        on_takeover=lambda conn, log, *, person_id, sim_time, reason, context: on_person_becomes_player_salvage(
            conn, log, new_player_id=person_id, previous_player_id=context.get("previous_player_id"), sim_time=sim_time
        ),
    )

    # 2. Owned salvage tickets
    register_open_thing(
        name="salvage_tickets",
        table_or_kind="salvage_tickets",
        owner_module="methuselah.salvage",
        on_death=lambda conn, log, *, person_id, sim_time, reason, context: on_person_dies_salvage_tickets(
            conn, log, person_id=person_id, sim_time=sim_time, reason=reason
        ),
        on_departure=_noop_lifecycle,
        on_takeover=_noop_lifecycle,
    )

    # 3. Active jobs (shifts, deliveries, berths)
    register_open_thing(
        name="jobs",
        table_or_kind="jobs",
        owner_module="methuselah.time_flow",
        on_death=lambda conn, log, *, person_id, sim_time, reason, context: on_person_dies_shifts(
            conn, log, person_id=person_id, sim_time=sim_time
        ),
        on_departure=lambda conn, log, *, person_id, sim_time, reason, context: on_person_boards_ship_shifts(
            conn, log, person_id=person_id, ship_id=str(context.get("ship_id") or "second-thought"), sim_time=sim_time
        ),
        on_takeover=_noop_lifecycle,
    )

    # 4. Appointments and promises
    register_open_thing(
        name="promises",
        table_or_kind="promises",
        owner_module="methuselah.improvise",
        on_death=lambda conn, log, *, person_id, sim_time, reason, context: on_person_dies_appointments_and_promises(
            conn,
            log,
            person_id=person_id,
            sim_time=sim_time,
            reason=reason or "person_died",
        ),
        on_departure=lambda conn, log, *, person_id, sim_time, reason, context: on_person_boards_ship_appointments_and_promises(
            conn,
            log,
            person_id=person_id,
            ship_id=str(context.get("ship_id") or "second-thought"),
            sim_time=sim_time,
        ),
        on_takeover=lambda conn, log, *, person_id, sim_time, reason, context: on_person_becomes_player_appointments_and_promises(
            conn,
            log,
            person_id=person_id,
            previous_player_id=context.get("previous_player_id"),
            sim_time=sim_time,
        ),
    )

    # 5. Standing resident life turns
    register_open_thing(
        name="resident_life_turns",
        table_or_kind="resident_life_turns",
        owner_module="methuselah.lives",
        on_death=lambda conn, log, *, person_id, sim_time, reason, context: on_person_unavailable(
            conn, log, person_id=person_id, sim_time=sim_time, reason=reason
        ),
        on_departure=lambda conn, log, *, person_id, sim_time, reason, context: on_person_unavailable(
            conn, log, person_id=person_id, sim_time=sim_time, reason=reason or "person_boarded"
        ),
        on_takeover=lambda conn, log, *, person_id, sim_time, reason, context: on_person_becomes_player_lives(
            conn, log, person_id=person_id, sim_time=sim_time
        ),
        on_return=lambda conn, log, *, person_id, sim_time, reason, context: (
            on_person_disembarks_ship_lives(
                conn, log, person_id=person_id, ship_id=str(context.get("ship_id") or ""), sim_time=sim_time
            )
            if not context.get("is_player") and context.get("ship_id")
            else None
        ),
    )

    # 6. Course enrollments & drills
    register_open_thing(
        name="course_enrollments",
        table_or_kind="course_enrollments",
        owner_module="methuselah.courses",
        on_death=lambda conn, log, *, person_id, sim_time, reason, context: on_person_dies_courses(
            conn, log, person_id=person_id, sim_time=sim_time, reason=reason
        ),
        on_departure=_noop_lifecycle,
        on_takeover=_noop_lifecycle,
    )

    # 7. Apprenticeships
    register_open_thing(
        name="apprenticeships",
        table_or_kind="apprenticeships",
        owner_module="methuselah.skills",
        on_death=lambda conn, log, *, person_id, sim_time, reason, context: on_person_dies_skills_and_apprenticeships(
            conn, log, person_id=person_id, sim_time=sim_time, reason=reason
        ),
        on_departure=_noop_lifecycle,
        on_takeover=lambda conn, log, *, person_id, sim_time, reason, context: (
            apply_apprentice_heir_inheritance(
                conn,
                log,
                deceased_id=str(context["previous_player_id"]),
                heir_id=person_id,
                sim_time=sim_time,
            )
            if context.get("previous_player_id") and context.get("via") == "heir"
            else None
        ),
    )

    # 8. Delayed public records in progress
    register_open_thing(
        name="public_record_update",
        table_or_kind="public_record_update",
        owner_module="methuselah.records",
        on_death=lambda conn, log, *, person_id, sim_time, reason, context: on_official_unavailable_records(
            conn, log, person_id=person_id, sim_time=sim_time, reason=reason
        ),
        on_departure=lambda conn, log, *, person_id, sim_time, reason, context: on_official_unavailable_records(
            conn, log, person_id=person_id, sim_time=sim_time, reason=reason or "person_boarded"
        ),
        on_takeover=_noop_lifecycle,
    )

    # 9. Bunk & daily living-cost ticks
    register_open_thing(
        name="lodging_and_living",
        table_or_kind="lodging_and_living",
        owner_module="methuselah.lodging",
        on_death=lambda conn, log, *, person_id, sim_time, reason, context: on_person_dies_lodging(
            conn, log, person_id=person_id, sim_time=sim_time
        ),
        on_departure=lambda conn, log, *, person_id, sim_time, reason, context: on_person_boards_ship_lodging(
            conn, log, person_id=person_id, ship_id=str(context.get("ship_id") or "second-thought"), sim_time=sim_time
        ),
        on_takeover=lambda conn, log, *, person_id, sim_time, reason, context: on_person_becomes_player_lodging(
            conn, log, person_id=person_id, sim_time=sim_time
        ),
        on_return=lambda conn, log, *, person_id, sim_time, reason, context: on_person_disembarks_ship_lodging(
            conn, log, person_id=person_id, sim_time=sim_time
        ),
    )

    # 10. Resident requests & threads
    register_open_thing(
        name="person_requests",
        table_or_kind="person_requests",
        owner_module="methuselah.details_and_requests",
        on_death=lambda conn, log, *, person_id, sim_time, reason, context: close_person_threads_on_unavailable(
            conn, log, person_id=person_id, sim_time=sim_time, reason=reason
        ),
        on_departure=lambda conn, log, *, person_id, sim_time, reason, context: close_person_threads_on_unavailable(
            conn, log, person_id=person_id, sim_time=sim_time, reason=reason or "person_boarded"
        ),
        on_takeover=lambda conn, log, *, person_id, sim_time, reason, context: (
            on_heir_takeover(
                conn,
                log,
                deceased_id=str(context["previous_player_id"]),
                heir_id=person_id,
                sim_time=sim_time,
                location_id=context.get("location_id"),
            )
            if context.get("previous_player_id") and context.get("via") == "heir"
            else None
        ),
    )
    register_open_thing(
        name="player_request_log",
        table_or_kind="player_request_log",
        owner_module="methuselah.details_and_requests",
        on_death=_noop_lifecycle,
        on_departure=_noop_lifecycle,
        on_takeover=_noop_lifecycle,  # Scoped per player_id; handled alongside person_requests on takeover
    )

    # 11. Obligations, debts, contracts (estate settlement + merger)
    register_open_thing(
        name="obligations",
        table_or_kind="obligations",
        owner_module="methuselah.obligations",
        on_death=_noop_lifecycle,  # Core estate settlement runs in transitions.person_dies Step 6-9
        on_departure=_noop_lifecycle,
        on_takeover=lambda conn, log, *, person_id, sim_time, reason, context: extinguish_self_owed_obligations_and_debts(
            conn, log, sim_time=sim_time, reason="estate_inheritance_merger", location_id=context.get("location_id")
        ),
    )
    register_open_thing(
        name="debts",
        table_or_kind="debts",
        owner_module="methuselah.obligations",
        on_death=_noop_lifecycle,
        on_departure=_noop_lifecycle,
        on_takeover=_noop_lifecycle,
    )
    register_open_thing(
        name="contracts",
        table_or_kind="contracts",
        owner_module="methuselah.obligations",
        on_death=_noop_lifecycle,
        on_departure=_noop_lifecycle,
        on_takeover=_noop_lifecycle,
    )

    # 12. Pending proposals
    def _cancel_proposals(
        conn: sqlite3.Connection,
        log: EventLog,
        *,
        person_id: str,
        sim_time: str,
        reason: str,
        context: dict[str, Any],
    ) -> None:
        target_pid = str(context.get("previous_player_id") or person_id)
        rows = conn.execute(
            "SELECT id FROM proposals WHERE proposer_id = ? AND status = 'pending' ORDER BY created_event_seq ASC",
            (target_pid,),
        ).fetchall()
        for pr in rows:
            log.append(
                sim_time=sim_time,
                event_type="proposal_cancelled",
                actor_id="system",
                visibility="system",
                payload={"proposal_id": pr["id"], "reason": reason},
            )

    register_open_thing(
        name="proposals",
        table_or_kind="proposals",
        owner_module="methuselah.transitions",
        on_death=_cancel_proposals,
        on_departure=_noop_lifecycle,
        on_takeover=lambda conn, log, *, person_id, sim_time, reason, context: (
            _cancel_proposals(conn, log, person_id=person_id, sim_time=sim_time, reason="player_switched", context=context)
            if context.get("previous_player_id")
            else None
        ),
    )

    _LIFECYCLES_INITIALIZED = True
    return OPEN_THING_LIFECYCLES


def dispatch_open_things(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    transition: str,
    person_id: str,
    sim_time: str,
    reason: str = "",
    context: dict[str, Any] | None = None,
    names: tuple[str, ...] | None = None,
) -> None:
    """Invoke registered open-thing handlers for `death`, `departure`, `takeover`, or `return`."""
    ensure_all_lifecycles_registered()
    ctx = dict(context or {})
    selected = (
        [OPEN_THING_LIFECYCLES[n] for n in names if n in OPEN_THING_LIFECYCLES]
        if names is not None
        else list(OPEN_THING_LIFECYCLES.values())
    )
    for entry in selected:
        fn = {
            "death": entry.on_death,
            "departure": entry.on_departure,
            "takeover": entry.on_takeover,
            "return": entry.on_return,
        }.get(transition)
        if fn is not None:
            fn(conn, event_log, person_id=person_id, sim_time=sim_time, reason=reason, context=ctx)


# ---------------------------------------------------------------------------
# 6. Cross-cutting open-thing invariant verification (called by Engine.check)
# ---------------------------------------------------------------------------


def verify_open_things(conn: sqlite3.Connection) -> list[str]:
    """Verify invariants across open salvage runs, resident life turns, and station living ticks."""
    errors: list[str] = []

    # 1. No active salvage run may belong to a dead/missing player or captain
    try:
        bad_runs = conn.execute(
            """
            SELECT r.id, r.player_id, r.captain_id, p.status AS p_status, c.status AS c_status
            FROM salvage_runs r
            LEFT JOIN people p ON p.id = r.player_id
            LEFT JOIN people c ON c.id = r.captain_id
            WHERE r.status = 'active'
              AND (COALESCE(p.status, 'missing') != 'alive' OR COALESCE(c.status, 'missing') != 'alive')
            """
        ).fetchall()
        for r in bad_runs:
            errors.append(
                f"Active salvage_run '{r['id']}' has non-living participant "
                f"(player={r['player_id']}:{r['p_status']}, captain={r['captain_id']}:{r['c_status']})"
            )
    except sqlite3.OperationalError:
        pass

    # 2. No active resident life turn may belong to the active player, a dead/missing resident,
    #    or reference a dead/missing other_person_id
    try:
        bad_turns = conn.execute(
            """
            SELECT t.turn_id, t.person_id, t.other_person_id,
                   p.status AS p_status, p.is_player AS p_is_player,
                   o.status AS o_status
            FROM resident_life_turns t
            LEFT JOIN people p ON p.id = t.person_id
            LEFT JOIN people o ON o.id = t.other_person_id
            WHERE t.status = 'active'
              AND (
                  COALESCE(p.is_player, 0) = 1
                  OR COALESCE(p.status, 'missing') != 'alive'
                  OR (t.other_person_id IS NOT NULL AND o.id IS NOT NULL AND o.status != 'alive')
              )
            """
        ).fetchall()
        for t in bad_turns:
            errors.append(
                f"Active resident_life_turn '{t['turn_id']}' invalid "
                f"(person={t['person_id']}:{t['p_status']}/player={t['p_is_player']}, "
                f"other={t['other_person_id']}:{t['o_status']})"
            )
    except sqlite3.OperationalError:
        pass

    return errors
