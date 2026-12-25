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
import re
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
# Authoritative ship departure/arrival due-event kinds (single source of truth)
# ---------------------------------------------------------------------------

SHIP_DEPARTURE_EVENT_KINDS: tuple[str, ...] = (
    "ship_carrier_depart",
    "ship_voyage_depart",
    "ship_independent_depart",
)

SHIP_ARRIVAL_EVENT_KINDS: tuple[str, ...] = (
    "ship_carrier_arrive",
    "ship_voyage_arrive",
    "ship_independent_arrive",
)


# ---------------------------------------------------------------------------
# Authoritative location policy for EVERY public Engine command
# ---------------------------------------------------------------------------
# Valid policies:
#   - "station_only":     requires player alive and physically on Ceres (not on salvage or ship)
#   - "salvage_only":     requires an active salvage run out at a wreck
#   - "any_location":     permitted on station, on a salvage run, or underway aboard ship
#   - "meta_or_readonly": read-only queries, campaign lifecycle, diagnostics, and maintenance

ENGINE_COMMAND_LOCATION_POLICY: dict[str, tuple[str, str]] = {
    # Campaign lifecycle, diagnostics, and read-only views
    "close": ("meta_or_readonly", "Closes the SQLite connection."),
    "new_campaign": ("meta_or_readonly", "Initialises a new campaign database."),
    "load": ("meta_or_readonly", "Loads campaign state and reports current place."),
    "recap": ("meta_or_readonly", "Read-only summary of what the player knows."),
    "help_info": ("meta_or_readonly", "Read-only command reference."),
    "scene": ("meta_or_readonly", "Read-only view of the player's current scene."),
    "look": ("meta_or_readonly", "Read-only look at the current place or wreck."),
    "people": ("meta_or_readonly", "Read-only list of people known or present."),
    "commitments": ("meta_or_readonly", "Read-only list of upcoming shifts, passages, and appointments."),
    "appointment_list": ("meta_or_readonly", "Read-only list of open appointments."),
    "promise_list": ("meta_or_readonly", "Read-only list of promises."),
    "job_list": ("meta_or_readonly", "Read-only list of jobs and berths."),
    "course_list": ("meta_or_readonly", "Read-only list of courses and enrollments."),
    "salvage_status": ("meta_or_readonly", "Read-only salvage ladder, tickets, and active run status."),
    "skills_view": ("meta_or_readonly", "Read-only view of the player's skills."),
    "masters_list": ("meta_or_readonly", "Read-only list of known masters."),
    "contract_show": ("meta_or_readonly", "Read-only contract inspection."),
    "act_list": ("meta_or_readonly", "Read-only list of visible situation actions."),
    "list_person_details": ("meta_or_readonly", "Read-only list of recorded personal notes."),
    "list_requests": ("meta_or_readonly", "Read-only list of raised resident requests."),
    "status": ("meta_or_readonly", "Read-only character status."),
    "brief": ("meta_or_readonly", "Read-only brief summary."),
    "why": ("meta_or_readonly", "Read-only causal trace."),
    "history": ("meta_or_readonly", "Read-only event history."),
    "ledger": ("meta_or_readonly", "Read-only ledger view."),
    "check": ("meta_or_readonly", "Read-only invariant verification."),
    "backup": ("meta_or_readonly", "Creates a save backup."),
    "rebuild": ("meta_or_readonly", "Replays event log to rebuild read tables."),
    "repair": ("meta_or_readonly", "Repairs legacy broken saves."),
    "propose_unseal": ("meta_or_readonly", "Proposes unsealing a campaign save."),
    # Permitted anywhere (station, underway ship, or out on a salvage wreck)
    "wait": ("any_location", "Passes time on station, aboard ship, or on a wreck."),
    "talk": ("any_location", "Speaks with someone physically present (station, ship, or wreck)."),
    "record": ("any_location", "Records a spoken exchange with someone physically present."),
    "propose_deed": ("station_only", "A physical act in the room; planned and re-checked against who is there."),
    "pay_tonight": ("station_only", "Buys one bunk night at the pod door; requires being at the bunk."),
    "turned_out": ("station_only", "The place the player is in has shut and they step outside; requires being in a shut place."),
    "set_paying": ("station_only", "Refuses or resumes daily living costs; charges nothing by itself."),
    "standing": ("meta_or_readonly", "The player's own health, conduct flag, and doors shut to them."),
    "propose_attempt": ("any_location", "Improvised attempt; individual acts validate their own location/targets."),
    "confirm": ("any_location", "Confirms a pending proposal; each action branch re-validates live state."),
    "decline": ("any_location", "Declines a pending proposal."),
    # Salvage-run-only actions (out at a wreck aboard Second Thought)
    "salvage_inspect_compartment": ("salvage_only", "Inspects a compartment on the active wreck."),
    "propose_salvage_work": ("salvage_only", "Works a compartment on the active wreck."),
    "propose_salvage_decide": ("salvage_only", "Decides a discovered find on the active wreck."),
    "propose_salvage_return": ("salvage_only", "Burns back to Ceres from the active wreck and settles haul."),
    # Station-only actions (must enforce assert_on_station_for_action)
    "move": ("station_only", "Walks between Ceres station places."),
    "appointment_go": ("station_only", "Walks to and attends a Ceres station appointment."),
    "board": ("station_only", "Reads a physical Ceres station noticeboard."),
    "claim_board_item": ("station_only", "Picks up a physical item posted on a Ceres board."),
    "passerby_meet": ("station_only", "Meets a station passer-by at the current Ceres place."),
    "propose_pay": ("station_only", "Pays a Ceres resident, vendor, landlord, or civic office."),
    "propose_tell": ("station_only", "Discloses a known fact in person on station."),
    "show_fact": ("station_only", "Shows evidence to an official or resident on station."),
    "propose_promise_add": ("station_only", "Makes a new station promise or appointment."),
    "resolve_promise": ("station_only", "Marks a station promise kept or broken."),
    "propose_job_take": ("station_only", "Signs onto a Ceres shift, delivery, or berthed ship."),
    "job_quit": ("station_only", "Quits a Ceres shift, delivery, or unlaunched berth."),
    "job_work": ("station_only", "Works an active Ceres shift or delivers a parcel."),
    "propose_course_enroll": ("station_only", "Enrolls in a Ceres training course."),
    "course_drill": ("station_only", "Runs a Ceres course drill day."),
    "propose_course_exam": ("station_only", "Proposes sitting a Ceres course exam."),
    "course_exam": ("station_only", "Sits a Ceres course practical exam."),
    "propose_salvage_strip": ("station_only", "Strips a salvage lot at Petra's Repair Yard."),
    "salvage_inspect_filing": ("station_only", "Reads an official salvage filing at Claims Exchange."),
    "propose_salvage_ticket": ("station_only", "Buys a salvage ticket at Claims Exchange."),
    "propose_salvage_launch": ("station_only", "Launches Second Thought from North Berths."),
    "propose_apprentice_ask": ("station_only", "Requests an apprenticeship from a master on station."),
    "propose_apprentice_take": ("station_only", "Takes a resident as an apprentice on station."),
    "apprentice_train": ("station_only", "Runs an in-person apprenticeship training session."),
    "apprentice_end": ("station_only", "Ends an active station apprenticeship."),
    "propose_heir_name": ("station_only", "Declares or registers an heir under Ceres law."),
    "propose_contract_offer": ("station_only", "Offers a Ceres contract or escrow loan."),
    "contract_sign": ("station_only", "Signs or presents a Ceres contract."),
    "contract_cancel": ("station_only", "Cancels a pending Ceres contract offer."),
    "propose_act": ("station_only", "Performs a Ceres situation or berth inspection action."),
    "propose_life_choice": ("station_only", "Steps into a resident's active life turn on station."),
    "propose_request_do": ("station_only", "Completes a resident's personal request on station."),
    "resolve_request_direct": ("station_only", "Refuses or marks failed a resident's request on station."),
    "answer_person_question": ("station_only", "Answers a resident's question in person on station."),
    "add_person_detail": ("station_only", "Records a personal detail shared during a station interaction."),
}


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
    a deceased/missing person:
      - If the deceased still has unpaid estate payables (obligations or debts), routes the credit through
        `system:estate-clearing` and `settle_estate_receivable` so estate creditors are ALWAYS paid before
        probate hold, heir, or public auction.
      - Otherwise routes directly via `resolve_receivable_destination` inside the single balanced entry.
    """
    if not lines:
        raise RefusalError("Ledger entry must contain at least one line")
    total = sum(int(line["delta"]) for line in lines)
    if total != 0:
        raise RefusalError(f"Unbalanced ledger entry (sum={total})")

    resolved_lines: list[dict[str, Any]] = []
    pending_estate_settlements: list[tuple[str, int]] = []
    dead_payees_touched: list[str] = []

    if route_dead_payees:
        from methuselah.obligations import (
            _estate_unpaid_payables_total,
            finalize_estate_if_closed,
            resolve_receivable_destination,
            settle_estate_receivable,
        )

        for line in lines:
            acc = str(line["account_id"])
            delta = int(line["delta"])
            if delta > 0:
                p_row = conn.execute("SELECT status FROM people WHERE id = ?", (acc,)).fetchone()
                if p_row is not None and p_row["status"] != "alive":
                    dead_payees_touched.append(acc)
                    if _estate_unpaid_payables_total(conn, acc, include_defaulted_deficiency=True) > 0:
                        ensure_account(
                            conn,
                            event_log,
                            sim_time=sim_time,
                            account_id="system:estate-clearing",
                            owner_type="system",
                            owner_id="estate-clearing",
                            name="Estate Settlement Clearing",
                        )
                        pending_estate_settlements.append((acc, delta))
                        acc = "system:estate-clearing"
                    else:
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
    seq = event_log.last_seq()

    if pending_estate_settlements:
        from methuselah.obligations import finalize_estate_if_closed, settle_estate_receivable

        for dead_acc, amt in pending_estate_settlements:
            _, seq = settle_estate_receivable(
                conn,
                event_log,
                sim_time=sim_time,
                from_account="system:estate-clearing",
                original_payee_id=dead_acc,
                amount=amt,
                description=description,
                entry_type=entry_type,
                actor_id=actor_id,
                location_id=location_id,
            )
            finalize_estate_if_closed(conn, event_log, sim_time=sim_time, person_id=dead_acc)
    elif dead_payees_touched:
        from methuselah.obligations import finalize_estate_if_closed

        for dead_acc in dict.fromkeys(dead_payees_touched):
            finalize_estate_if_closed(conn, event_log, sim_time=sim_time, person_id=dead_acc)

    return seq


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


def sanitize_official_prose(
    conn: sqlite3.Connection,
    text: str,
    *,
    officials: tuple[tuple[str, str, str, str, bool], ...] = (
        ("naomi-keller", "Naomi Keller", "Naomi", "Claims Exchange", True),
        ("farid-mensah", "Farid Mensah", "Farid", "Claims Exchange", True),
        ("tomas-vermeer", "Tomas Vermeer", "Tomas", "Port Office", True),
        ("petra-solis", "Petra Solis", "Petra", "Repair Yard", True),
        ("sanaa-haddad", "Sanaa Haddad", "Sanaa", "Second Thought", False),
    ),
    sim_time: str | None = None,
) -> str:
    """Replace narrated actions of deceased, missing, or off-station officials with their office desk.

    Routes every official check through `resolve_acting_official` so authored settlement/record
    summaries never describe a dead official logging filings or reacting personally.
    """
    if not text:
        return text
    out = text
    for pid, full_name, first_name, office_title, req_on_station in officials:
        if full_name not in out and first_name not in out:
            continue
        alive, fallback = resolve_acting_official(
            conn,
            pid,
            office_title=office_title,
            sim_time=sim_time,
            require_on_station=req_on_station,
        )
        if alive:
            continue
        cap_fallback = fallback[0].upper() + fallback[1:]
        # Possessive/clause opening: "Naomi Keller's hands steady on ...; she logs ..." -> "The Claims Exchange desk logs ..."
        out = re.sub(
            rf"{re.escape(full_name)}'s[^;]*;\s*(?:she|he|they)\s+",
            f"{cap_fallback} ",
            out,
        )
        # Personal-reaction clause: "Farid Mensah whistles softly over the ephemeris, registers ..." -> "The Claims Exchange desk registers ..."
        out = re.sub(
            rf"{re.escape(full_name)}\s+whistles[^,]*,\s*",
            f"{cap_fallback} ",
            out,
        )
        # Sentence-start or mid-sentence full name
        out = re.sub(rf"(?:^|(?<=[.;!?]\s)){re.escape(full_name)}\b", cap_fallback, out)
        out = re.sub(rf"\b{re.escape(full_name)}\b", fallback, out)
        # Standalone first name (e.g. "Naomi and Sanaa" or "Sanaa notices ...")
        out = re.sub(rf"(?:^|(?<=[.;!?]\s)){re.escape(first_name)}\b", cap_fallback, out)
        out = re.sub(rf"\b{re.escape(first_name)}\b", fallback, out)
    return out


# ---------------------------------------------------------------------------
# 5. Open-thing lifecycle registry (death, departure, takeover, return)
# ---------------------------------------------------------------------------

LifecycleHandler = Callable[..., Any]


@dataclass(frozen=True)
class DeclaredNoop:
    """Explicitly documented no-op handler for an open-thing lifecycle transition.

    Replaces opaque dummy lambdas/functions so every no-op transition must state why
    nothing changes on death, departure, or takeover.
    """

    reason: str

    def __post_init__(self) -> None:
        if not isinstance(self.reason, str) or len(self.reason.strip()) < 15:
            raise ValueError("DeclaredNoop requires a substantive explanation (>= 15 chars)")

    def __call__(self, *args: Any, **kwargs: Any) -> None:
        return None


def no_op_lifecycle(reason: str) -> DeclaredNoop:
    """Declare an intentional no-op lifecycle transition with a mandatory domain reason."""
    return DeclaredNoop(reason=reason)


@dataclass(frozen=True)
class OpenThingLifecycle:
    name: str
    table_or_kind: str
    owner_module: str
    on_death: LifecycleHandler
    on_departure: LifecycleHandler
    on_takeover: LifecycleHandler
    on_return: LifecycleHandler | None = None
    covered_due_kinds: tuple[str, ...] = ()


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
    covered_due_kinds: tuple[str, ...] = (),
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
        covered_due_kinds=tuple(covered_due_kinds),
    )
    OPEN_THING_LIFECYCLES[name] = entry
    return entry


def registered_open_thing_tables() -> set[str]:
    """Return every DB table or open-state key covered by the open-thing lifecycle registry."""
    ensure_all_lifecycles_registered()
    return {entry.table_or_kind for entry in OPEN_THING_LIFECYCLES.values()}


def registered_due_event_kinds() -> set[str]:
    """Return every scheduled due_events kind covered by the open-thing lifecycle registry."""
    ensure_all_lifecycles_registered()
    kinds: set[str] = set()
    for entry in OPEN_THING_LIFECYCLES.values():
        kinds.update(entry.covered_due_kinds)
    return kinds


def ensure_all_lifecycles_registered() -> dict[str, OpenThingLifecycle]:
    """Idempotently register every open stateful entity and scheduled due-event kind across the engine."""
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
        on_person_dies_salvage_grants,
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
        on_departure=no_op_lifecycle("Owned salvage tickets remain valid property while the holder takes a voyage."),
        on_takeover=no_op_lifecycle("Salvage tickets are scoped per player_id and deceased holders' tickets close on death."),
    )

    # 2b. Delayed salvage insurer grants (scheduled due_event that owes money to the player)
    register_open_thing(
        name="salvage_post_return_grant",
        table_or_kind="salvage_post_return_grant",
        owner_module="methuselah.salvage",
        covered_due_kinds=("salvage_post_return_grant",),
        on_death=lambda conn, log, *, person_id, sim_time, reason, context: on_person_dies_salvage_grants(
            conn, log, person_id=person_id, sim_time=sim_time, reason=reason
        ),
        on_departure=no_op_lifecycle("Scheduled insurer reimbursement still pays into the living holder's account during a voyage."),
        on_takeover=no_op_lifecycle("Pending grant converts to an estate receivable obligation on death and settles at maturity."),
    )

    # 3. Active jobs (shifts, deliveries, berths)
    register_open_thing(
        name="jobs",
        table_or_kind="jobs",
        owner_module="methuselah.time_flow",
        covered_due_kinds=("job_shift_complete", "job_expire"),
        on_death=lambda conn, log, *, person_id, sim_time, reason, context: on_person_dies_shifts(
            conn, log, person_id=person_id, sim_time=sim_time
        ),
        on_departure=lambda conn, log, *, person_id, sim_time, reason, context: on_person_boards_ship_shifts(
            conn, log, person_id=person_id, ship_id=str(context.get("ship_id") or "second-thought"), sim_time=sim_time
        ),
        on_takeover=no_op_lifecycle("Jobs are bound to individual holder_id; deceased player jobs close in on_death."),
    )

    # 4. Appointments and promises
    register_open_thing(
        name="promises",
        table_or_kind="promises",
        owner_module="methuselah.improvise",
        covered_due_kinds=("appointment_visit_start", "appointment_visit_end"),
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
        covered_due_kinds=("life_tick",),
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
        on_departure=no_op_lifecycle("Enrolled course credit persists while the student sails and resumes upon return to Ceres."),
        on_takeover=no_op_lifecycle("Course enrollments are personal per person_id and are not inherited across takeover."),
    )

    # 7. Apprenticeships
    register_open_thing(
        name="apprenticeships",
        table_or_kind="apprenticeships",
        owner_module="methuselah.skills",
        on_death=lambda conn, log, *, person_id, sim_time, reason, context: on_person_dies_skills_and_apprenticeships(
            conn, log, person_id=person_id, sim_time=sim_time, reason=reason
        ),
        on_departure=no_op_lifecycle("Apprenticeships remain active across voyages; sessions require both parties present on station."),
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
        covered_due_kinds=("public_record_update",),
        on_death=lambda conn, log, *, person_id, sim_time, reason, context: on_official_unavailable_records(
            conn, log, person_id=person_id, sim_time=sim_time, reason=reason
        ),
        on_departure=lambda conn, log, *, person_id, sim_time, reason, context: on_official_unavailable_records(
            conn, log, person_id=person_id, sim_time=sim_time, reason=reason or "person_boarded"
        ),
        on_takeover=no_op_lifecycle("Public records belong to station offices and do not depend on which character is player."),
    )

    # 9. Bunk & daily living-cost ticks
    register_open_thing(
        name="lodging_and_living",
        table_or_kind="lodging_and_living",
        owner_module="methuselah.lodging",
        covered_due_kinds=("bunk_night_tick", "living_costs_tick"),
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
        covered_due_kinds=("thread_drift",),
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
        on_death=no_op_lifecycle("Request exposure log is historical per player_id; open threads close in person_requests.on_death."),
        on_departure=no_op_lifecycle("Player remembers raised resident requests while sailing; availability re-checks on return."),
        on_takeover=no_op_lifecycle("Player request exposure is scoped per player_id; heir handoff runs in person_requests.on_takeover."),
    )

    # 11. Obligations, debts, contracts (estate settlement + merger)
    register_open_thing(
        name="obligations",
        table_or_kind="obligations",
        owner_module="methuselah.obligations",
        covered_due_kinds=("estate_release", "employer_revenue_tick"),
        on_death=no_op_lifecycle("Core estate obligation settlement runs sequentially in transitions.person_dies Steps 5-9."),
        on_departure=no_op_lifecycle("Financial obligations remain binding while a party sails and settle on maturity or return."),
        on_takeover=lambda conn, log, *, person_id, sim_time, reason, context: extinguish_self_owed_obligations_and_debts(
            conn, log, sim_time=sim_time, reason="estate_inheritance_merger", location_id=context.get("location_id")
        ),
    )
    register_open_thing(
        name="debts",
        table_or_kind="debts",
        owner_module="methuselah.obligations",
        covered_due_kinds=("loan_due",),
        on_death=no_op_lifecycle("Core estate debt settlement and default-on-insolvency run in transitions.person_dies Steps 5-9."),
        on_departure=no_op_lifecycle("Debts and loan_due timers remain binding across voyages."),
        on_takeover=no_op_lifecycle("Self-owed debts merge via obligations.on_takeover calling extinguish_self_owed_obligations_and_debts."),
    )
    register_open_thing(
        name="contracts",
        table_or_kind="contracts",
        owner_module="methuselah.obligations",
        covered_due_kinds=("contract_expiry",),
        on_death=no_op_lifecycle("Open contract offers/holds involving a deceased party unwind in transitions.person_dies Steps 5-6."),
        on_departure=no_op_lifecycle("Signed contracts and berth agreements remain in force while sailing."),
        on_takeover=no_op_lifecycle("Contract status updates automatically via obligation settlement and merger on takeover."),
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
        on_departure=no_op_lifecycle("Pending proposals are re-validated live at confirm time and rejected if off-station."),
        on_takeover=lambda conn, log, *, person_id, sim_time, reason, context: (
            _cancel_proposals(conn, log, person_id=person_id, sim_time=sim_time, reason="player_switched", context=context)
            if context.get("previous_player_id")
            else None
        ),
    )

    # 13. Ship schedules, situation timers, and engine routine timers (world-level due events)
    register_open_thing(
        name="ship_voyage_schedules",
        table_or_kind="ship_voyage_schedules",
        owner_module="methuselah.transitions",
        covered_due_kinds=(
            *SHIP_DEPARTURE_EVENT_KINDS,
            *SHIP_ARRIVAL_EVENT_KINDS,
            "voyage_outcome",
        ),
        on_death=no_op_lifecycle("Ship schedules belong to vessels; crew death removes crew in transitions.person_dies without cancelling ship voyages."),
        on_departure=no_op_lifecycle("Ship departure is the event itself and triggers boarding/voyage scheduling."),
        on_takeover=no_op_lifecycle("Ship schedules are world-level vessel timetables independent of which character is player."),
    )
    register_open_thing(
        name="deed_consequences",
        table_or_kind="deed_consequences",
        owner_module="methuselah.deeds",
        covered_due_kinds=("word_travels", "deed_mend", "deed_fixed", "deed_missed", "fib_checked", "seal_noticed"),
        on_death=no_op_lifecycle("deeds.due checks who is alive: the dead do not heal, tell tales or miss their things, and talk about the dead still travels."),
        on_departure=no_op_lifecycle("Wounds mend, things get repaired and talk travels while somebody is away on a ship."),
        on_takeover=no_op_lifecycle("Each consequence names the player_id who did it, so an heir does not inherit bans, flags or grievances."),
    )
    register_open_thing(
        name="situation_due_events",
        table_or_kind="situation_due_events",
        owner_module="methuselah.situations",
        covered_due_kinds=(
            "situation_default",
            "situation_npc_action",
            "situation_pressure",
            "situation_trace",
            "situation_visit_start",
            "situation_visit_end",
            "scheduled_effects",
        ),
        on_death=no_op_lifecycle("Personal situation_visit_* events cancel in promises.on_death; world situations evaluate death rules directly."),
        on_departure=no_op_lifecycle("World situations continue advancing on station while any individual boards a ship."),
        on_takeover=no_op_lifecycle("Situations are world-level arcs independent of active player takeover."),
    )
    register_open_thing(
        name="engine_timers",
        table_or_kind="engine_timers",
        owner_module="methuselah.engine",
        covered_due_kinds=("schedule", "decision_pause"),
        on_death=no_op_lifecycle("Routine schedule ticks skip dead NPCs dynamically; contract decision pauses clear with contract cancellation."),
        on_departure=no_op_lifecycle("Routine schedule ticks skip off-station NPCs dynamically."),
        on_takeover=no_op_lifecycle("Engine routine schedule ticks and decision pauses operate across the active campaign world."),
    )

    # 14. Attribute/exchange-backed open state (non-status-table state)
    register_open_thing(
        name="board_claims",
        table_or_kind="board_claims",
        owner_module="methuselah.boards",
        on_death=no_op_lifecycle("Board claims record completed physical pickups whose public notice expires automatically after 24 hours."),
        on_departure=no_op_lifecycle("Board claims record completed physical pickups and do not depend on subsequent voyages."),
        on_takeover=no_op_lifecycle("Board claims are world-level pickup records unaffected by heir takeover."),
    )
    register_open_thing(
        name="agreed_talk_plans",
        table_or_kind="agreed_talk_plans",
        owner_module="methuselah.recap",
        on_death=no_op_lifecycle("extract_agreed_talk_plans dynamically filters out deceased/missing residents and stale past-date plans."),
        on_departure=no_op_lifecycle("Spoken plans with a travelling resident expire naturally once their target date passes."),
        on_takeover=no_op_lifecycle("Agreed plans query person_exchanges filtered by player_id = viewer_id, so heirs never inherit them."),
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

    # 3. Any pending salvage_post_return_grant for a dead/missing person must be backed by an open estate receivable obligation
    try:
        grant_rows = conn.execute(
            "SELECT id, payload_json FROM due_events WHERE status = 'pending' AND kind = 'salvage_post_return_grant'"
        ).fetchall()
        for gr in grant_rows:
            try:
                gp = json.loads(gr["payload_json"] or "{}")
            except (ValueError, TypeError):
                continue
            pid = str(gp.get("player_id") or "")
            if not pid:
                continue
            prow = conn.execute("SELECT status FROM people WHERE id = ?", (pid,)).fetchone()
            if prow is not None and str(prow["status"]) != "alive":
                obl_id = f"obl:{gr['id']}"
                orow = conn.execute("SELECT status FROM obligations WHERE id = ?", (obl_id,)).fetchone()
                if orow is None or str(orow["status"]) != "open":
                    errors.append(
                        f"Pending salvage_post_return_grant '{gr['id']}' for non-living '{pid}' lacks open estate receivable obligation '{obl_id}'"
                    )
    except sqlite3.OperationalError:
        pass

    return errors
