"""Shared lodging initialization, provider lookup, and unified payment execution (Findings 9 & 12).

Both `pay` and `attempt pay` execute through `execute_payment`, and both initial campaign
creation and post-death new arrivals initialize paid bunk nights and the first nightly tick
through `default_opening_lodging` + `schedule_initial_bunk_tick`.
"""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from methuselah.clock import DEFAULT_START_TIME, add_duration, format_sim_time, parse_sim_time
from methuselah.events import EventLog
from methuselah.gateways import pay_or_charge, post_balanced_ledger
from methuselah.knowledge import get_attribute
from methuselah.ledger import account_balance
from methuselah.operations import RefusalError, ensure_account
from methuselah.refs import person_ref_token, protect_player_text
from methuselah.queue import PRIORITY_OBLIGATION, cancel_pending_by_prefix, schedule_due_event
from methuselah.world import effective_person_location, get_meta

_LODGING_PRODUCTS = frozenset({"lodging", "bunk", "bunks", "nights"})
_LODGING_REASON_RE = re.compile(r"\b(?:bunk|bunks|lodging|pod|pods|rent)\b", re.IGNORECASE)
_FOOD_REASON_RE = re.compile(
    r"\b(?:food|meal|soup|stew|broth|noodle|noodles|bowl|bread|coffee|tea|eat|breakfast|lunch|dinner)\b",
    re.IGNORECASE,
)

# Daily living cost parameters (Finding 8: subsistence, real meals count, safety net with way back).
MEAL_COST = 6
DAILY_MEALS_TARGET = 2           # 12 scrip/day rations when 0 meals eaten
DAILY_UTILITIES_COST = 3         # water above basic ration + power/air upkeep
RESIDENT_DAILY_RENT = 12         # daily quarters lease for residents without a nightly bunk
DEFAULT_BUNK_RATE = 18           # nightly Deck 3 bunk pod rate
SHELTER_AFTER_UNPAID_DAYS = 3    # lost bunk/quarters -> public shelter after 3 unpaid days
COUNTER_TAB_BASE_CAP = 48        # 4 days of rations on counter credit
COUNTER_TAB_TRUSTED_CAP = 60     # 5 days of rations when trusted (>= 10 trust)


def register_lodging_handlers(event_log: EventLog) -> None:
    """Register lodging/living-cost projectors (tracks real meals eaten for end-of-day rations)."""
    event_log.register("meal_received", _apply_meal_received)


def _default_living_state(bunk_place_id: str | None = None) -> dict[str, Any]:
    return {
        "housing": "bunk" if bunk_place_id else "quarters",
        "unpaid_housing_days": 0,
        "hunger": "fed",
        "hunger_days": 0,
        "charity_days": 0,
        "meals_day": "",
        "meals_today": 0,
        "totals": {
            "rations": 0,
            "utilities": 0,
            "housing": 0,
            "counter_tab": 0,
            "charity_days": 0,
        },
    }


def get_living_state(conn: sqlite3.Connection, person_id: str) -> dict[str, Any]:
    """Read a person's event-sourced living state from attributes with clean defaults."""
    p_row = conn.execute("SELECT bunk_place_id FROM people WHERE id = ?", (person_id,)).fetchone()
    bunk_place_id = p_row["bunk_place_id"] if p_row is not None else None
    base = _default_living_state(bunk_place_id)
    raw = get_attribute(conn, person_id, "living_state", None)
    if isinstance(raw, dict):
        for k in ("housing", "unpaid_housing_days", "hunger", "hunger_days", "charity_days", "meals_day", "meals_today"):
            if k in raw:
                base[k] = raw[k]
        if isinstance(raw.get("totals"), dict):
            for tk in base["totals"]:
                if tk in raw["totals"]:
                    base["totals"][tk] = int(raw["totals"][tk] or 0)
    return base


def _write_living_state_direct(conn: sqlite3.Connection, person_id: str, state: dict[str, Any], seq: int) -> None:
    """Projector helper used by `_apply_meal_received` during both live execution and replay."""
    conn.execute(
        """
        INSERT INTO attributes (subject_id, key, value_json, updated_event_seq)
        VALUES (?, 'living_state', ?, ?)
        ON CONFLICT(subject_id, key) DO UPDATE SET
            value_json = excluded.value_json,
            updated_event_seq = excluded.updated_event_seq
        """,
        (person_id, json.dumps(state, sort_keys=True, separators=(",", ":")), seq),
    )


def _apply_meal_received(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    """Count a real eaten meal toward today's rations and clear hunger (O(1), replay-safe)."""
    pid = event.get("actor_id")
    if not pid:
        return
    p_row = conn.execute("SELECT id, bunk_place_id FROM people WHERE id = ?", (pid,)).fetchone()
    if p_row is None:
        return
    day = str(event["sim_time"])[:10]
    st = get_living_state(conn, str(pid))
    if st["meals_day"] == day:
        st["meals_today"] = int(st["meals_today"] or 0) + 1
    else:
        st["meals_day"] = day
        st["meals_today"] = 1
    # Eating a real hot meal clears hunger immediately.
    st["hunger"] = "fed"
    st["hunger_days"] = 0
    _write_living_state_direct(conn, str(pid), st, int(event["seq"]))


def next_evening_2355(sim_time: str) -> str:
    """Return the next 23:55:00Z strictly after sim_time."""
    dt = parse_sim_time(sim_time)
    cand = dt.replace(hour=23, minute=55, second=0, microsecond=0)
    if cand <= dt:
        cand = parse_sim_time(add_duration(format_sim_time(cand), days=1))
    return format_sim_time(cand)


def schedule_initial_living_costs_tick(
    event_log: EventLog,
    *,
    person_id: str,
    sim_time: str,
    days_ahead: int = 1,
) -> str:
    """Schedule the next 23:55 living-costs tick for the active player on station."""
    if days_ahead <= 1:
        first_tick = next_evening_2355(sim_time)
    else:
        base = next_evening_2355(sim_time)
        first_tick = add_duration(base, days=int(days_ahead) - 1)
    schedule_due_event(
        event_log,
        sim_time=sim_time,
        due_id=f"living:{person_id}:{first_tick}",
        due_time=first_tick,
        priority=PRIORITY_OBLIGATION,
        kind="living_costs_tick",
        payload={"person_id": person_id, "days_span": max(1, int(days_ahead))},
    )
    return first_tick


def resume_daily_living_tick_if_needed(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    sim_time: str,
) -> None:
    """If the player's living tick was throttled to weekly while destitute, restore daily 23:55 ticks."""
    p = conn.execute("SELECT status, is_player, ship_id FROM people WHERE id = ?", (person_id,)).fetchone()
    if p is None or p["status"] != "alive" or not int(p["is_player"] or 0) or p["ship_id"] is not None:
        return
    pending = conn.execute(
        "SELECT id, due_time, payload_json FROM due_events WHERE kind = 'living_costs_tick' AND status = 'pending' AND id LIKE ? LIMIT 1",
        (f"living:{person_id}:%",),
    ).fetchone()
    if pending is None:
        schedule_initial_living_costs_tick(event_log, person_id=person_id, sim_time=sim_time, days_ahead=1)
        return
    try:
        ep = json.loads(pending["payload_json"] or "{}")
    except (ValueError, TypeError):
        ep = {}
    if int(ep.get("days_span", 1) or 1) > 1:
        cancel_pending_by_prefix(
            conn, event_log, sim_time=sim_time, prefix=f"living:{person_id}:", reason="resumed_daily_living"
        )
        schedule_initial_living_costs_tick(event_log, person_id=person_id, sim_time=sim_time, days_ahead=1)


def open_counter_tab_balance(conn: sqlite3.Connection, person_id: str, vendor_id: str = "wanjiru-lindqvist") -> int:
    """Return unpaid counter food tab balance owed by person_id to vendor_id."""
    row = conn.execute(
        """
        SELECT COALESCE(SUM(MAX(0, amount - paid_amount)), 0) AS s
        FROM obligations
        WHERE kind = 'counter_tab' AND payer_id = ? AND payee_id = ? AND status = 'open'
        """,
        (person_id, vendor_id),
    ).fetchone()
    return int(row["s"]) if row is not None else 0


def living_work_multiplier(conn: sqlite3.Connection, person_id: str) -> tuple[float, str | None]:
    """Return (work_multiplier, note) reflecting hunger's effect on shift output and skill gain."""
    st = get_living_state(conn, person_id)
    hunger = str(st.get("hunger") or "fed")
    if hunger == "gaunt":
        return 0.75, "Hunger left your hands unsteady and cut into your shift output."
    if hunger == "hungry":
        return 0.85, "Working on thin relief rations slowed your pace."
    return 1.0, None


def living_status_for_person(conn: sqlite3.Connection, person_row: sqlite3.Row) -> dict[str, Any]:
    """Return plain living-cost, hunger, housing, and counter-tab state for status/CLI/storyteller."""
    pid = str(person_row["id"])
    st = get_living_state(conn, pid)
    now = get_meta(conn, "current_time", DEFAULT_START_TIME) or DEFAULT_START_TIME
    today = str(now)[:10]
    meals_today = int(st["meals_today"] or 0) if st["meals_day"] == today else 0
    bunk_place_id = person_row["bunk_place_id"]
    bunk_rate = int(person_row["bunk_nightly_rate"] or DEFAULT_BUNK_RATE)
    housing = str(st.get("housing") or ("bunk" if bunk_place_id else "quarters"))
    if housing == "shelter":
        daily_rent = 0
    elif bunk_place_id:
        daily_rent = 0 if int(person_row["bunk_nights_left"] or 0) > 0 else bunk_rate
    else:
        daily_rent = RESIDENT_DAILY_RENT
    tab = open_counter_tab_balance(conn, pid)
    mult, work_note = living_work_multiplier(conn, pid)
    return {
        "hunger": str(st.get("hunger") or "fed"),
        "hunger_days": int(st.get("hunger_days") or 0),
        "housing": housing,
        "unpaid_housing_days": int(st.get("unpaid_housing_days") or 0),
        "charity_days": int(st.get("charity_days") or 0),
        "counter_tab": tab,
        "meals_today": meals_today,
        "daily_food_rate": DAILY_MEALS_TARGET * MEAL_COST,
        "daily_utility_rate": DAILY_UTILITIES_COST,
        "daily_rent_rate": daily_rent,
        "work_multiplier": mult,
        "work_note": work_note,
        "totals": dict(st["totals"]),
    }


def handle_due_event_living_costs_tick(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    due_time: str,
    player_id: str,
    notices_out: list[dict[str, Any]],
    days_span: int = 1,
) -> None:
    """Charge end-of-day station living costs in one quiet ledger line with a full safety net.

    - Same rules for new arrivals and residents who become heirs.
    - Real meals eaten today count against the daily ration charge.
    - When money runs out: counter credit -> station relief charity -> hunger (never surprise death),
      and lost bunk/quarters -> public shelter after 3 unpaid nights, each with a clear way back.
    - Never appends to `notices_out` so quiet living costs never interrupt waits or decision gates.
    """
    person = conn.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone()
    if person is None or person["status"] != "alive" or person["ship_id"] is not None:
        return
    if not int(person["is_player"] or 0):
        return

    today = str(due_time)[:10]
    st = get_living_state(conn, person_id)
    st_snapshot = json.dumps(st, sort_keys=True)
    old_hunger = str(st["hunger"])
    old_housing = str(st["housing"])
    span_days = max(1, int(days_span or 1))
    bunk_place_id = person["bunk_place_id"]
    bunk_rate = int(person["bunk_nightly_rate"] or DEFAULT_BUNK_RATE)
    nights_left = int(person["bunk_nights_left"] or 0)

    meals_today = int(st["meals_today"] or 0) if st["meals_day"] == today else 0
    refused = refusals(conn, person_id)
    ration_wanted = max(0, DAILY_MEALS_TARGET - meals_today) * MEAL_COST
    ration_due = 0 if "food" in refused else ration_wanted
    utility_due = 0 if "utilities" in refused else DAILY_UTILITIES_COST

    bal = account_balance(conn, person_id)

    # Determine tonight's housing due (prepaid bunk nights cover tonight; shelter costs 0).
    reclaimed_quarters = False
    if old_housing == "shelter":
        cash_after_essentials = max(0, bal - ration_due - utility_due)
        if not bunk_place_id and cash_after_essentials >= 3 * RESIDENT_DAILY_RENT:
            housing_due = RESIDENT_DAILY_RENT
            reclaimed_quarters = True
        elif bunk_place_id and cash_after_essentials >= 2 * bunk_rate:
            # Bunk keeper check: if keeper is dead, let housing office restore pod automatically.
            keeper = conn.execute("SELECT status FROM people WHERE id = 'jorgen-maki'").fetchone()
            if keeper is None or keeper["status"] != "alive":
                housing_due = bunk_rate
                reclaimed_quarters = True
            else:
                housing_due = 0
        else:
            housing_due = 0
    elif bunk_place_id:
        housing_due = 0 if nights_left > 0 else bunk_rate
    else:
        housing_due = RESIDENT_DAILY_RENT
    rent_refused = "rent" in refused and housing_due > 0

    # Pay from real cash in priority order: food -> water/power -> rent.
    paid_rations = min(bal, ration_due)
    bal -= paid_rations
    paid_utilities = min(bal, utility_due)
    bal -= paid_utilities
    paid_housing = housing_due if (housing_due > 0 and bal >= housing_due and not rent_refused) else 0
    bal -= paid_housing

    total_paid = paid_rations + paid_utilities + paid_housing
    if total_paid > 0:
        lines: list[dict[str, Any]] = [{"account_id": person_id, "delta": -total_paid}]
        parts: list[str] = []
        if paid_rations > 0:
            ensure_account(
                conn,
                event_log,
                sim_time=due_time,
                account_id="civic:station-rations",
                owner_type="civic",
                owner_id="civic:station-rations",
                name="Ceres Station Rations Dispenser",
                allow_negative=False,
            )
            lines.append({"account_id": "civic:station-rations", "delta": paid_rations})
            parts.append(f"rations {paid_rations}")
        if paid_utilities > 0:
            ensure_account(
                conn,
                event_log,
                sim_time=due_time,
                account_id="civic:station-utilities",
                owner_type="civic",
                owner_id="civic:station-utilities",
                name="Ceres Station Air & Utilities Contract",
                allow_negative=True,
            )
            lines.append({"account_id": "civic:station-utilities", "delta": paid_utilities})
            parts.append(f"water/power {paid_utilities}")
        if paid_housing > 0:
            housing_payee = "civic:station-housing"
            if bunk_place_id:
                j_row = conn.execute(
                    "SELECT id, status, is_player FROM people WHERE id = 'jorgen-maki'"
                ).fetchone()
                if j_row is not None and j_row["status"] == "alive" and not int(j_row["is_player"] or 0):
                    housing_payee = "jorgen-maki"
            if housing_payee == "civic:station-housing":
                ensure_account(
                    conn,
                    event_log,
                    sim_time=due_time,
                    account_id="civic:station-housing",
                    owner_type="civic",
                    owner_id="civic:station-housing",
                    name="Ceres Station Housing Office",
                    allow_negative=False,
                )
            lines.append({"account_id": housing_payee, "delta": paid_housing})
            parts.append(f"rent {paid_housing}")

        # ONE quiet balanced double-entry ledger line per day via the single money gateway.
        post_balanced_ledger(
            conn,
            event_log,
            sim_time=due_time,
            entry_type="living_costs",
            description=f"Daily living costs ({', '.join(parts)})",
            lines=lines,
            actor_id=person_id,
            location_id=person["location_id"],
            visibility="system",
            route_dead_payees=True,
        )
        st["totals"]["rations"] = int(st["totals"]["rations"]) + paid_rations
        st["totals"]["utilities"] = int(st["totals"]["utilities"]) + paid_utilities
        st["totals"]["housing"] = int(st["totals"]["housing"]) + paid_housing

    # Food shortfall -> counter credit at Wanjiru's -> charity relief rations -> hunger (never surprise death).
    food_short = ration_due - paid_rations
    tab_added = 0
    if food_short > 0 and person_id != "wanjiru-lindqvist":
        w_row = conn.execute(
            "SELECT id, status FROM people WHERE id = 'wanjiru-lindqvist'"
        ).fetchone()
        if w_row is not None and w_row["status"] == "alive":
            rel = conn.execute(
                "SELECT trust FROM relationships WHERE person_id = 'wanjiru-lindqvist' AND target_id = ?",
                (person_id,),
            ).fetchone()
            trust = int(rel["trust"]) if rel is not None else 0
            cap = COUNTER_TAB_TRUSTED_CAP if trust >= 10 else COUNTER_TAB_BASE_CAP
            cur_tab = open_counter_tab_balance(conn, person_id, "wanjiru-lindqvist")
            if cur_tab < cap:
                tab_added = min(food_short, cap - cur_tab)
                from methuselah.obligations import create_obligation

                next_debt = int(get_meta(conn, "next_debt_num", "1") or "1")
                debt_id = f"debt-tab-{next_debt:06d}"
                event_log.append(
                    sim_time=due_time,
                    event_type="debt_created",
                    actor_id="system",
                    location_id=person["location_id"],
                    visibility="system",
                    payload={
                        "debt_id": debt_id,
                        "debtor_account_id": person_id,
                        "creditor_account_id": "wanjiru-lindqvist",
                        "amount": tab_added,
                        "interest_pct": 0.0,
                        "reason": "Counter food tab",
                        "due_at": None,
                        "increment_counter": True,
                    },
                )
                create_obligation(
                    conn,
                    event_log,
                    sim_time=due_time,
                    obligation_id=f"obl:counter_tab:{person_id}:{due_time}",
                    kind="counter_tab",
                    payer_id=person_id,
                    payee_id="wanjiru-lindqvist",
                    amount=tab_added,
                    due_kind="manual",
                    reason="Counter food tab",
                    debt_id=debt_id,
                )
                st["totals"]["counter_tab"] = int(st["totals"]["counter_tab"]) + tab_added

    unmet_food = food_short - tab_added + (ration_wanted - ration_due)
    if unmet_food > 0:
        st["charity_days"] = int(st["charity_days"] or 0) + span_days
        st["totals"]["charity_days"] = int(st["totals"]["charity_days"]) + span_days
        st["hunger_days"] = int(st["hunger_days"] or 0) + span_days
        new_hunger = "gaunt" if int(st["hunger_days"]) >= 4 else "hungry"
        st["hunger"] = new_hunger
    else:
        st["hunger_days"] = 0
        st["hunger"] = "fed"

    # Housing shortfall -> overdue -> lost bunk/quarters -> public shelter (with way back).
    if housing_due > 0 and paid_housing == 0:
        unpaid = int(st["unpaid_housing_days"] or 0) + 1
        st["unpaid_housing_days"] = unpaid
        if unpaid >= SHELTER_AFTER_UNPAID_DAYS:
            st["housing"] = "shelter"
            if bunk_place_id and not get_attribute(conn, person_id, "bunk_locked", False):
                event_log.append(
                    sim_time=due_time,
                    event_type="attribute_set",
                    actor_id="system",
                    visibility="system",
                    payload={"subject_id": person_id, "key": "bunk_locked", "value": True},
                )
        else:
            st["housing"] = "overdue"
            if bunk_place_id and not get_attribute(conn, person_id, "bunk_locked", False):
                event_log.append(
                    sim_time=due_time,
                    event_type="attribute_set",
                    actor_id="system",
                    visibility="system",
                    payload={"subject_id": person_id, "key": "bunk_locked", "value": True},
                )
    elif paid_housing > 0:
        st["unpaid_housing_days"] = 0
        st["housing"] = "bunk" if bunk_place_id else "quarters"
        if bunk_place_id and get_attribute(conn, person_id, "bunk_locked", False):
            event_log.append(
                sim_time=due_time,
                event_type="attribute_set",
                actor_id="system",
                visibility="system",
                payload={"subject_id": person_id, "key": "bunk_locked", "value": False},
            )

    if "utilities" in refused:
        withhold_utilities(conn, event_log, person_id=person_id, due_time=due_time, refused=refused, days=span_days)

    if json.dumps(st, sort_keys=True) != st_snapshot:
        event_log.append(
            sim_time=due_time,
            event_type="attribute_set",
            actor_id="system",
            visibility="system",
            payload={"subject_id": person_id, "key": "living_state", "value": st},
        )
    if paid_housing > 0 and bunk_place_id:
        # The rent just taken is for tonight, so tonight the pod opens. One charge, one night.
        credit_bunk_nights(conn, event_log, person_id=person_id, nights_added=1, sim_time=due_time,
                           location_id=str(person["location_id"]), bunk_place_id=str(bunk_place_id), nightly=True)
    # When already at steady-state destitution (0 cash, maxed tab, gaunt, in shelter),
    # tick weekly instead of logging 7 redundant daily no-op events; earning wages or eating
    # immediately resumes daily ticks.
    at_steady_floor = (
        bal == 0
        and unmet_food > 0
        and tab_added == 0
        and st["housing"] == "shelter"
        and st["hunger"] == "gaunt"
    )
    schedule_initial_living_costs_tick(
        event_log,
        person_id=person_id,
        sim_time=due_time,
        days_ahead=7 if at_steady_floor else 1,
    )


REFUSABLE = ("rent", "food", "utilities")
WITHHOLD_LIMIT_DAYS = 3
WITHHOLD_COST = 15


def refusals(conn: sqlite3.Connection, person_id: str) -> dict[str, Any]:
    """The living costs this person has said they will not pay, and since when."""
    raw = get_attribute(conn, person_id, "refuses", None)
    return dict(raw) if isinstance(raw, dict) else {}


def set_refusals(conn: sqlite3.Connection, event_log: EventLog, *, person_id: str, sim_time: str, value: dict[str, Any]) -> None:
    event_log.append(sim_time=sim_time, event_type="attribute_set", actor_id="system", visibility="system",
                     payload={"subject_id": person_id, "key": "refuses", "value": value})


def withhold_utilities(
    conn: sqlite3.Connection, event_log: EventLog, *, person_id: str, due_time: str, refused: dict[str, Any], days: int,
) -> None:
    """Water and power nobody paid for add up. After three days the Port Office collects, with a charge on top."""
    entry = dict(refused["utilities"])
    entry["days"] = int(entry.get("days") or 0) + days
    left = {**refused, "utilities": entry}
    if entry["days"] >= WITHHOLD_LIMIT_DAYS:
        ensure_account(conn, event_log, sim_time=due_time, account_id="civic:port-authority", owner_type="civic",
                       owner_id="civic:port-authority", name="Ceres Port Office", allow_negative=True)
        amount = entry["days"] * DAILY_UTILITIES_COST + WITHHOLD_COST
        pay_or_charge(conn, event_log, from_account=person_id, to_account="civic:port-authority", amount=amount, sim_time=due_time,
                      description=f"Water and power for {entry['days']} days, and {WITHHOLD_COST} for collecting it", entry_type="fine",
                      actor_id=person_id, visibility="private", allow_default=True)
        left.pop("utilities")
        event_log.append(sim_time=due_time, event_type="attribute_set", actor_id="system", visibility="system",
                         payload={"subject_id": person_id, "key": "utilities_collected",
                                  "value": {"at": due_time, "amount": amount, "days": entry["days"]}})
    set_refusals(conn, event_log, person_id=person_id, sim_time=due_time, value=left)


def next_morning_0600(sim_time: str) -> str:
    """Return the next 06:00:00Z strictly after sim_time."""
    dt = parse_sim_time(sim_time)
    cand = dt.replace(hour=6, minute=0, second=0, microsecond=0)
    if cand <= dt:
        cand = parse_sim_time(add_duration(format_sim_time(cand), days=1))
    return format_sim_time(cand)


def resolve_default_bunk_place(conn: sqlite3.Connection, fallback_place_id: str) -> str:
    """Resolve the station's default newcomer bunk place from opening content or known bunk decks."""
    try:
        bundle = json.loads(get_meta(conn, "content_bundle_json", "{}") or "{}")
    except json.JSONDecodeError:
        bundle = {}
    op_player = (bundle.get("opening") or {}).get("player") or {}
    preferred = op_player.get("bunk_place")
    for cand in (preferred, "old-company-decks-3", "old-company-decks"):
        if cand and conn.execute("SELECT 1 FROM places WHERE id = ?", (cand,)).fetchone():
            return str(cand)
    return fallback_place_id


def default_opening_lodging(
    conn: sqlite3.Connection,
    *,
    sim_time: str,
    fallback_place_id: str,
    arrival_num: int = 0,
) -> dict[str, Any]:
    """Return consistent initial bunk fields for both campaign start and new arrivals."""
    try:
        bundle = json.loads(get_meta(conn, "content_bundle_json", "{}") or "{}")
    except json.JSONDecodeError:
        bundle = {}
    op_player = (bundle.get("opening") or {}).get("player") or {}
    nights = int(op_player.get("bunk_nights_paid", 6))
    rate = int(op_player.get("bunk_nightly_rate", 18) or 18)
    bunk_place = resolve_default_bunk_place(conn, fallback_place_id)
    base_unit = str(op_player.get("bunk_unit") or "Pod 3-14")
    if arrival_num > 0:
        bunk_unit = f"Pod 3-{14 + int(arrival_num)}"
    else:
        bunk_unit = base_unit
    paid_until = nights_end(sim_time, nights) if nights > 0 else None
    return {
        "bunk_place_id": bunk_place,
        "bunk_unit": bunk_unit,
        "bunk_nights_left": nights,
        "bunk_nightly_rate": rate,
        "bunk_paid_until": paid_until,
        "bunk_overdue_nights": 0,
    }


def nights_end(sim_time: str, nights: int) -> str:
    """The morning the last paid night is used up. A night always ends at 06:00."""
    return add_duration(next_morning_0600(sim_time), days=max(1, nights) - 1)


def schedule_initial_bunk_tick(
    event_log: EventLog,
    *,
    person_id: str,
    nights_left: int,
    sim_time: str,
) -> None:
    """Schedule the first 06:00 nightly bunk charge when a player has paid nights."""
    if nights_left <= 0:
        return
    first_tick = next_morning_0600(sim_time)
    schedule_due_event(
        event_log,
        sim_time=sim_time,
        due_id=f"bunk:{person_id}:{first_tick}",
        due_time=first_tick,
        priority=PRIORITY_OBLIGATION,
        kind="bunk_night_tick",
        payload={"person_id": person_id},
    )


def bunk_status_for_person(conn: sqlite3.Connection, person_row: sqlite3.Row) -> dict[str, Any]:
    """Single source of truth for a person's bunk balance, lockout state, and warning.

    Established residents without a nightly bunk rental (`bunk_place_id is None`) are never
    locked out of a nonexistent bunk.
    """
    pid = person_row["id"]
    bunk_place_id = person_row["bunk_place_id"]
    bunk_unit = str(person_row["bunk_unit"] or "").strip() if "bunk_unit" in person_row.keys() else ""
    nightly_rate = int(person_row["bunk_nightly_rate"] or 18)
    nights_left = int(person_row["bunk_nights_left"] or 0)
    overdue_nights = int(person_row["bunk_overdue_nights"] or 0)

    if not bunk_place_id:
        return {
            "place_id": None,
            "place_name": None,
            "unit": None,
            "nights_left": 0,
            "nightly_rate": nightly_rate,
            "overdue_nights": 0,
            "locked": False,
            "warning": None,
        }

    bp = conn.execute("SELECT name FROM places WHERE id = ?", (bunk_place_id,)).fetchone()
    bunk_place_name = bp["name"] if bp else bunk_place_id
    locked = bool(get_attribute(conn, pid, "bunk_locked", False)) or nights_left <= 0
    warning: str | None = None
    if nights_left <= 0:
        warning = "No paid bunk nights left; your bunk is locked until you pay."
    elif nights_left == 1:
        warning = "Only 1 paid night left on your bunk."
    return {
        "place_id": bunk_place_id,
        "place_name": bunk_place_name,
        "unit": bunk_unit or "Pod 3-14",
        "nights_left": nights_left,
        "nightly_rate": nightly_rate,
        "overdue_nights": overdue_nights,
        "locked": locked,
        "warning": warning,
    }


def on_person_boards_ship_lodging(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    ship_id: str,
    sim_time: str,
) -> None:
    """Pause nightly station bunk and daily station living-cost charges while underway aboard a ship."""
    cancel_pending_by_prefix(
        conn,
        event_log,
        sim_time=sim_time,
        prefix=f"bunk:{person_id}:",
        reason=f"boarded_ship:{ship_id}",
    )
    cancel_pending_by_prefix(
        conn,
        event_log,
        sim_time=sim_time,
        prefix=f"living:{person_id}:",
        reason=f"boarded_ship:{ship_id}",
    )


def on_person_disembarks_ship_lodging(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    sim_time: str,
) -> None:
    """Resume station bunk and daily living-cost charges when a living person returns from a voyage."""
    person = conn.execute(
        "SELECT status, is_player, bunk_place_id, bunk_nights_left FROM people WHERE id = ?",
        (person_id,),
    ).fetchone()
    if person is None or person["status"] != "alive":
        return
    if int(person["is_player"] or 0) == 1:
        cancel_pending_by_prefix(
            conn,
            event_log,
            sim_time=sim_time,
            prefix=f"living:{person_id}:",
            reason="disembarked_rescheduled",
        )
        schedule_initial_living_costs_tick(
            event_log,
            person_id=person_id,
            sim_time=sim_time,
        )
    bunk_place_id = person["bunk_place_id"]
    nights_left = int(person["bunk_nights_left"] or 0)
    if not bunk_place_id or nights_left <= 0:
        return
    new_until = nights_end(sim_time, nights_left)
    event_log.append(
        sim_time=sim_time,
        event_type="bunk_lodging_synced",
        actor_id="system",
        location_id=bunk_place_id,
        visibility="system",
        payload={
            "person_id": person_id,
            "bunk_place_id": bunk_place_id,
            "bunk_paid_until": new_until,
        },
    )
    cancel_pending_by_prefix(
        conn,
        event_log,
        sim_time=sim_time,
        prefix=f"bunk:{person_id}:",
        reason="disembarked_rescheduled",
    )
    schedule_initial_bunk_tick(
        event_log,
        person_id=person_id,
        nights_left=nights_left,
        sim_time=sim_time,
    )


def on_person_dies_lodging(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    sim_time: str,
) -> None:
    """Cancel all pending nightly bunk and daily living-cost ticks whenever any person dies or goes missing."""
    cancel_pending_by_prefix(
        conn,
        event_log,
        sim_time=sim_time,
        prefix=f"bunk:{person_id}:",
        reason="person_died",
    )
    cancel_pending_by_prefix(
        conn,
        event_log,
        sim_time=sim_time,
        prefix=f"living:{person_id}:",
        reason="person_died",
    )


def on_person_becomes_player_lodging(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    sim_time: str,
) -> None:
    """Ensure a new active player's bunk and daily living-cost schedules match their lodging state."""
    person = conn.execute(
        "SELECT status, ship_id, bunk_place_id, bunk_nights_left FROM people WHERE id = ?",
        (person_id,),
    ).fetchone()
    if person is None or person["status"] != "alive":
        return
    # Cancel any stale living-cost ticks belonging to previous players before scheduling this player's tick.
    for ev in conn.execute(
        "SELECT id, payload_json FROM due_events WHERE kind = 'living_costs_tick' AND status = 'pending'"
    ).fetchall():
        try:
            ep = json.loads(ev["payload_json"] or "{}")
        except (ValueError, TypeError):
            ep = {}
        if ep.get("person_id") != person_id:
            cancel_pending_by_prefix(
                conn,
                event_log,
                sim_time=sim_time,
                prefix=f"living:{ep.get('person_id')}:",
                reason="player_changed",
            )
    if person["ship_id"] is None:
        has_living = conn.execute(
            "SELECT 1 FROM due_events WHERE kind = 'living_costs_tick' AND status = 'pending' AND id LIKE ? LIMIT 1",
            (f"living:{person_id}:%",),
        ).fetchone()
        if has_living is None:
            schedule_initial_living_costs_tick(
                event_log,
                person_id=person_id,
                sim_time=sim_time,
            )
    if not person["bunk_place_id"]:
        # Established resident with own home: never carry a stale bunk_locked flag
        if get_attribute(conn, person_id, "bunk_locked", False):
            event_log.append(
                sim_time=sim_time,
                event_type="attribute_set",
                actor_id="system",
                visibility="system",
                payload={"subject_id": person_id, "key": "bunk_locked", "value": False},
            )
        return
    nights_left = int(person["bunk_nights_left"] or 0)
    if nights_left > 0 and person["ship_id"] is None:
        existing = conn.execute(
            "SELECT 1 FROM due_events WHERE kind = 'bunk_night_tick' AND status = 'pending' AND id LIKE ? LIMIT 1",
            (f"bunk:{person_id}:%",),
        ).fetchone()
        if existing is None:
            schedule_initial_bunk_tick(
                event_log,
                person_id=person_id,
                nights_left=nights_left,
                sim_time=sim_time,
            )


def verify_lodging(conn: sqlite3.Connection) -> list[str]:
    """Check living-world lodging invariants (Twelfth additions part 3)."""
    errors: list[str] = []
    now = get_meta(conn, "current_time", DEFAULT_START_TIME) or DEFAULT_START_TIME

    # 1. No negative bunk balances; residents with no bunk_place_id must not be bunk-locked or overdue.
    for p in conn.execute(
        "SELECT id, status, is_player, ship_id, bunk_place_id, bunk_nights_left, bunk_overdue_nights FROM people"
    ).fetchall():
        pid = p["id"]
        nights = int(p["bunk_nights_left"] or 0)
        overdue = int(p["bunk_overdue_nights"] or 0)
        if nights < 0:
            errors.append(f"Lodging invariant: person '{pid}' has negative bunk_nights_left={nights}")
        if overdue < 0:
            errors.append(f"Lodging invariant: person '{pid}' has negative bunk_overdue_nights={overdue}")
        if not p["bunk_place_id"]:
            if overdue > 0 or bool(get_attribute(conn, pid, "bunk_locked", False)):
                errors.append(
                    f"Lodging invariant: person '{pid}' has no bunk_place_id but is marked locked/overdue"
                )
        # 2. Living active player on station (not aboard ship or on an active salvage run)
        #    with paid bunk nights MUST have a pending bunk_night_tick.
        on_salvage = False
        try:
            on_salvage = (
                conn.execute(
                    "SELECT 1 FROM salvage_runs WHERE player_id = ? AND status = 'active' LIMIT 1",
                    (pid,),
                ).fetchone()
                is not None
            )
        except sqlite3.OperationalError:
            on_salvage = False
        if (
            int(p["is_player"] or 0) == 1
            and p["status"] == "alive"
            and p["ship_id"] is None
            and not on_salvage
            and p["bunk_place_id"]
            and nights > 0
        ):
            has_tick = conn.execute(
                "SELECT 1 FROM due_events WHERE kind = 'bunk_night_tick' AND status = 'pending' AND id LIKE ? LIMIT 1",
                (f"bunk:{pid}:%",),
            ).fetchone()
            if has_tick is None:
                errors.append(
                    f"Lodging invariant: living player '{pid}' on station has {nights} paid bunk nights "
                    "with no pending bunk_night_tick"
                )

    # 3. No dead/missing person holds a pending bunk_night_tick or living_costs_tick, and none is overdue.
    for ev in conn.execute(
        "SELECT id, kind, due_time, payload_json FROM due_events WHERE kind IN ('bunk_night_tick', 'living_costs_tick') AND status = 'pending'"
    ).fetchall():
        payload = json.loads(ev["payload_json"])
        pid = payload.get("person_id")
        p_row = conn.execute("SELECT status FROM people WHERE id = ?", (pid,)).fetchone() if pid else None
        if p_row is None or p_row["status"] != "alive":
            errors.append(
                f"Lodging invariant: non-living person '{pid}' still has pending {ev['kind']} '{ev['id']}'"
            )
        if ev["due_time"] < now:
            errors.append(
                f"Lodging invariant: overdue pending {ev['kind']} '{ev['id']}' due at {ev['due_time']} (now={now})"
            )

    return errors


def lodging_provider_info(
    conn: sqlite3.Connection,
    recipient_id: str,
    *,
    player_row: sqlite3.Row,
) -> dict[str, Any] | None:
    """Return lodging provider metadata if recipient_id collects bunk/lodging payments, else None."""
    p_row = conn.execute("SELECT * FROM people WHERE id = ?", (recipient_id,)).fetchone()
    if p_row is None or p_row["status"] != "alive":
        return None

    rate = int(player_row["bunk_nightly_rate"] or 18)
    player_bunk_place = player_row["bunk_place_id"]

    # Check declared schedule duties for bunk/lodging payment management (e.g. Deck 3 bunk keeper)
    sched_rows = conn.execute(
        "SELECT location_id, activity FROM schedules WHERE person_id = ?",
        (recipient_id,),
    ).fetchall()
    for sr in sched_rows:
        act_low = str(sr["activity"] or "").lower()
        if any(tok in act_low for tok in ("bunk payment", "bunk keeper", "lodging", "room rent", "pod rent")):
            return {
                "provider_id": recipient_id,
                "place_id": player_bunk_place or sr["location_id"],
                "nightly_rate": rate,
            }

    # Also support explicit lodging roles/traits in custom content fixtures
    role_text = " ".join(
        filter(None, [p_row["job_title"], p_row["role"], p_row["traits_json"]])
    ).lower()
    if any(tok in role_text for tok in ("bunk-keeper", "bunk keeper", "lodging", "landlord", "hostel")):
        return {
            "provider_id": recipient_id,
            "place_id": player_bunk_place or p_row["job_place_id"] or p_row["home_place_id"],
            "nightly_rate": rate,
        }

    return None


def _is_food_vendor(conn: sqlite3.Connection, recipient_id: str) -> bool:
    p_row = conn.execute(
        "SELECT job_title, role, job_place_id, skills_json FROM people WHERE id = ?",
        (recipient_id,),
    ).fetchone()
    if p_row is None:
        return False
    blob = " ".join(
        filter(None, [p_row["job_title"], p_row["role"], p_row["job_place_id"], p_row["skills_json"]])
    ).lower()
    return any(tok in blob for tok in ("counter", "cooking", "cook", "galley", "canteen", "kitchen", "noodle"))


def resolve_lodging_purchase(
    conn: sqlite3.Connection,
    *,
    player_row: sqlite3.Row,
    to_account: str,
    amount: int,
    reason: str,
    product: str | None = None,
    nights: int | None = None,
) -> dict[str, Any] | None:
    """Validate and resolve a lodging purchase against an actual lodging provider.

    - Explicit `product="lodging"` or `nights=N` requires a verified lodging provider and an exact
      whole-night multiple of the nightly rate, refusing otherwise.
    - Without explicit `product`/`nights`, ONLY a verified lodging provider receiving an exact
      whole-night multiple for an explicit bunk/lodging/pod/rent reason qualifies (never a
      non-provider and never an incidental word like "night shift").
    """
    prod_norm = str(product).strip().lower() if product is not None else None
    if prod_norm == "":
        prod_norm = None
    explicit = prod_norm is not None or nights is not None

    if prod_norm is not None and prod_norm not in _LODGING_PRODUCTS:
        raise RefusalError(f"Unknown payment product '{product}' (expected 'lodging')")

    provider = lodging_provider_info(conn, to_account, player_row=player_row)

    if explicit:
        if provider is None:
            raise RefusalError("That recipient is not a lodging provider")
        rate = int(provider["nightly_rate"])
        if nights is not None:
            if not isinstance(nights, int) or isinstance(nights, bool) or nights <= 0:
                raise RefusalError("Lodging nights must be a positive integer")
            expected = nights * rate
            if amount != expected:
                raise RefusalError(
                    f"Lodging costs {rate} scrip per night ({expected} scrip for {nights} "
                    f"{'night' if nights == 1 else 'nights'}, got {amount})"
                )
            chosen_nights = nights
        else:
            if rate <= 0 or amount < rate or amount % rate != 0:
                raise RefusalError(
                    f"Lodging costs {rate} scrip per night; amount must be a whole multiple of {rate}"
                )
            chosen_nights = amount // rate
        return {
            "provider_id": provider["provider_id"],
            "place_id": provider["place_id"],
            "nights": chosen_nights,
            "rate": rate,
        }

    # Implicit lodging purchase: ONLY for a verified lodging provider with explicit lodging terms
    # and an exact whole-night multiple (never non-providers, never 'night shift').
    if provider is None:
        return None
    rate = int(provider["nightly_rate"])
    if rate > 0 and amount >= rate and amount % rate == 0 and _LODGING_REASON_RE.search(reason or ""):
        return {
            "provider_id": provider["provider_id"],
            "place_id": provider["place_id"],
            "nights": amount // rate,
            "rate": rate,
        }
    return None


def credit_bunk_nights(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    nights_added: int,
    sim_time: str,
    location_id: str,
    bunk_place_id: str | None = None,
    nightly: bool = False,
) -> int:
    """Credit paid bunk nights, clear lockout, and schedule the next 06:00 nightly charge."""
    p_row = conn.execute(
        "SELECT bunk_nights_left FROM people WHERE id = ?",
        (person_id,),
    ).fetchone()
    cur_nights = int(p_row["bunk_nights_left"] or 0) if p_row is not None else 0
    nights_after = cur_nights + int(nights_added)
    new_until = nights_end(sim_time, nights_after)
    event_log.append(
        sim_time=sim_time,
        event_type="bunk_nights_added",
        actor_id=person_id,
        location_id=bunk_place_id or location_id,
        visibility="public",
        payload={
            "person_id": person_id,
            "nights_added": int(nights_added),
            "nights_after": nights_after,
            "bunk_paid_until": new_until,
            "bunk_place_id": bunk_place_id,
        },
    )
    event_log.append(
        sim_time=sim_time,
        event_type="attribute_set",
        actor_id="system",
        visibility="system",
        payload={"subject_id": person_id, "key": "bunk_locked", "value": False},
    )
    if bool(get_attribute(conn, person_id, "rent_nightly", False)) != nightly:
        event_log.append(sim_time=sim_time, event_type="attribute_set", actor_id="system", visibility="system",
                         payload={"subject_id": person_id, "key": "rent_nightly", "value": nightly})
    refused = refusals(conn, person_id)
    if "rent" in refused and not nightly:
        refused.pop("rent")
        set_refusals(conn, event_log, person_id=person_id, sim_time=sim_time, value=refused)
    # Restore bunk housing status cleanly if returning from overdue or public shelter.
    st = get_living_state(conn, person_id)
    if st["housing"] != "bunk" or int(st["unpaid_housing_days"] or 0) > 0:
        st["housing"] = "bunk"
        st["unpaid_housing_days"] = 0
        event_log.append(
            sim_time=sim_time,
            event_type="attribute_set",
            actor_id="system",
            visibility="system",
            payload={"subject_id": person_id, "key": "living_state", "value": st},
        )
    cancel_pending_by_prefix(
        conn, event_log, sim_time=sim_time, prefix=f"bunk:{person_id}:", reason="rescheduled"
    )
    schedule_initial_bunk_tick(
        event_log,
        person_id=person_id,
        nights_left=nights_after,
        sim_time=sim_time,
    )
    if not nightly:  # taken by the evening's own tick, which books the next one itself
        resume_daily_living_tick_if_needed(
            conn, event_log, person_id=person_id, sim_time=sim_time
        )
    return nights_after


_KIOSK_BOT_RE = re.compile(r"\b(?:bot|loader|shift|rent|rental|kiosk)\b", re.IGNORECASE)
_KIOSK_BATTERY_RE = re.compile(r"\b(?:battery|pack|swap|charge)\b", re.IGNORECASE)


def _is_kiosk_clerk(conn: sqlite3.Connection, account_id: str) -> bool:
    row = conn.execute("SELECT id, job_title, job_place_id FROM people WHERE id = ?", (account_id,)).fetchone()
    if row is None:
        return False
    jt = str(row["job_title"] or "").lower()
    return str(row["id"]) == "emeka-sorensen" or "bot-rental" in jt or "rental clerk" in jt


def resolve_kiosk_purchase(
    conn: sqlite3.Connection,
    *,
    to_account: str,
    amount: int,
    reason: str,
) -> dict[str, Any] | None:
    """Match Emeka's Deck 1 kiosk quoted rentals & battery swaps (22/40/4 scrip)."""
    if not _is_kiosk_clerk(conn, to_account):
        return None
    r_low = str(reason or "").lower()
    if amount == 22 and (_KIOSK_BOT_RE.search(r_low) or not _KIOSK_BATTERY_RE.search(r_low)):
        return {
            "product": "kiosk_bot_shift_4h",
            "label": "4-hour loader-bot shift rental",
            "hours": 4,
            "price": 22,
        }
    if amount == 40 and (_KIOSK_BOT_RE.search(r_low) or "day" in r_low or "8" in r_low):
        return {
            "product": "kiosk_bot_shift_8h",
            "label": "8-hour full-day loader-bot rental",
            "hours": 8,
            "price": 40,
        }
    if amount == 4 and (_KIOSK_BATTERY_RE.search(r_low) or not _KIOSK_BOT_RE.search(r_low)):
        return {
            "product": "kiosk_battery_swap",
            "label": "suit battery pack swap",
            "hours": 0,
            "price": 4,
        }
    return None


def execute_payment(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    player_row: sqlite3.Row,
    to_account: str,
    amount: int,
    reason: str,
    product: str | None = None,
    nights: int | None = None,
    require_present: bool = False,
    met_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Single payment execution operation shared by `pay` and `attempt pay`."""
    from methuselah.visibility import resolve_and_validate_payee

    if amount <= 0:
        raise RefusalError("Payment amount must be positive")
    pid = player_row["id"]
    to_account, p_row, to_label, _ = resolve_and_validate_payee(
        conn,
        str(to_account),
        player_row=player_row,
        sim_time=sim_time,
        at_confirm=True,
        require_present_override=require_present,
    )

    bal_before = account_balance(conn, pid)
    if bal_before < amount:
        raise RefusalError(f"Insufficient funds: have {bal_before} scrip, need {amount}")

    is_kiosk_prod = bool(product and str(product).startswith("kiosk_"))
    lodging = (
        None
        if is_kiosk_prod
        else resolve_lodging_purchase(
            conn,
            player_row=player_row,
            to_account=to_account,
            amount=amount,
            reason=reason,
            product=product,
            nights=nights,
        )
    )
    kiosk = (
        resolve_kiosk_purchase(conn, to_account=to_account, amount=amount, reason=reason)
        if lodging is None
        else None
    )

    pay_or_charge(
        conn,
        event_log,
        sim_time=sim_time,
        from_account=pid,
        to_account=to_account,
        amount=amount,
        description=reason,
        entry_type="payment",
        actor_id=pid,
        location_id=player_row["location_id"],
    )

    new_bal = account_balance(conn, pid)
    to_display = person_ref_token(p_row["id"]) if p_row is not None else to_label

    extras: list[str] = []
    bunk_added = 0
    if lodging is not None:
        bunk_added = int(lodging["nights"])
        nights_after = credit_bunk_nights(
            conn,
            event_log,
            person_id=pid,
            nights_added=bunk_added,
            sim_time=sim_time,
            location_id=player_row["location_id"],
            bunk_place_id=lodging["place_id"],
        )
        night_word = "night" if bunk_added == 1 else "nights"
        extras.append(f"added {bunk_added} bunk {night_word} ({nights_after} paid)")
    elif kiosk is not None:
        event_log.append(
            sim_time=sim_time,
            event_type="attribute_set",
            actor_id=pid,
            location_id=player_row["location_id"],
            visibility="public",
            payload={
                "subject_id": pid,
                "key": f"kiosk_rental:{kiosk['product']}",
                "value": {
                    "product": kiosk["product"],
                    "label": kiosk["label"],
                    "hours": kiosk["hours"],
                    "paid": amount,
                    "vendor_id": to_account,
                    "at": sim_time,
                },
            },
        )
        event_log.append(
            sim_time=sim_time,
            event_type="notice_observed",
            actor_id=pid,
            location_id=player_row["location_id"],
            visibility="public",
            payload={
                "text": f"Signed out {kiosk['label']} at Deck 1 kiosk ({amount} scrip).",
                "kiosk_product": kiosk["product"],
            },
        )
        extras.append(f"signed out {kiosk['label']}")
    elif _is_food_vendor(conn, to_account) and _FOOD_REASON_RE.search(reason or ""):
        event_log.append(
            sim_time=sim_time,
            event_type="meal_received",
            actor_id=pid,
            location_id=player_row["location_id"],
            visibility="public",
            payload={
                "description": reason,
                "paid": amount,
                "vendor_id": to_account,
            },
        )
        extras.append("meal recorded")
    else:
        # Settle any open obligations/debts owed to this recipient (such as Wanjiru's counter tab or loans)
        # and allow employers receiving cash to pay off back wages.
        from methuselah.obligations import reconcile_transfer_with_obligations, settle_employer_back_wages

        matched = reconcile_transfer_with_obligations(
            conn,
            event_log,
            sim_time=sim_time,
            from_account=pid,
            to_account=to_account,
            amount=amount,
            ledger_event_seq=event_log.last_seq(),
        )
        if matched:
            extras.append("settled open tab/obligation")
        settle_employer_back_wages(
            conn,
            event_log,
            employer_id=to_account,
            sim_time=sim_time,
            location_id=player_row["location_id"],
        )

    extra_txt = f" — {'; '.join(extras)}" if extras else ""
    summary = f"Paid {amount} scrip to {to_display} for {protect_player_text(reason)}{extra_txt} (balance: {new_bal} scrip)."
    out: dict[str, Any] = {
        "paid": amount,
        "to": to_account,
        "reason": reason,
        "balance": new_bal,
        "summary": summary,
    }
    if bunk_added > 0:
        out["product"] = "lodging"
        out["bunk_nights_added"] = bunk_added
    elif kiosk is not None:
        out["product"] = kiosk["product"]
        out["kiosk_item"] = kiosk["label"]
    return out
