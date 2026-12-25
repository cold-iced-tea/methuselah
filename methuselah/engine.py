"""High-level Methuselah solo RPG simulation engine facade."""

from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Callable, Iterator

from methuselah import __version__
from methuselah.clock import (
    DEFAULT_START_TIME,
    add_duration,
    add_duration_spec,
    deterministic_float,
    format_human_time,
    format_sim_time,
    parse_days_spec,
    parse_duration_seconds,
    parse_sim_time,
    parse_time_of_day_minutes,
    seconds_between,
)
from methuselah.content_loader import ContentValidationError, load_content_bundle
from methuselah.db import close_connection, connect, init_schema, reset_derived_tables, snapshot_derived_state
from methuselah.details_and_requests import (
    SAFE_INVENTION_SUBJECTS,
    TERMINAL_REQUEST_STATUSES,
    apply_request_effects,
    check_request_conditions,
    encode_stored_detail,
    find_request_by_id,
    fire_thread_drift,
    is_request_active_now,
    is_request_eligible,
    person_details_list,
    person_remembered_answers,
    person_request_states,
    person_requests_defs,
    person_visible_requests,
    pick_answerable_request,
    player_request_exposure,
    record_noticed_requests,
    scene_noticed_requests,
    schedule_initial_thread_drifts,
    validate_person_detail,
)
from methuselah.events import EventLog
from methuselah.gateways import (
    SHIP_ARRIVAL_EVENT_KINDS,
    assert_on_station_for_action,
    change_trust,
    pay_or_charge,
    post_balanced_ledger,
    require_acting_person,
    spend_player_hours,
)
from methuselah.lives import fire_life_tick, resolve_life_turn_choice
from methuselah.friendship import (
    apply_kept_promise_trust,
    maybe_friend_comes_to_find_player,
    record_meal_sharing_rapport,
)
from methuselah.knowledge import (
    get_attribute,
    person_claims,
    person_knows,
    player_visible_fact_ids,
    player_visible_fact_lookup,
    register_knowledge_handlers,
    topic_matches,
    verify_knowledge,
)
from methuselah.ledger import account_balance, register_ledger_handlers, verify_ledger
from methuselah.obligations import (
    assert_valid_payee,
    can_npc_cover_hold_commitment,
    cancel_player_contract_offer,
    check_berth_conflict,
    evaluate_npc_contract_decision,
    handle_contract_expiry,
    handle_estate_release,
    handle_loan_due,
    offer_contract_now,
    handle_employer_revenue_tick,
    register_ship_contract_obligations,
    schedule_employer_revenue_tick,
    settle_shift_wages,
    sign_contract_now,
    validate_interest_rate,
    verify_obligations,
)
from methuselah.transitions import (
    book_ship_berth,
    handle_carrier_arrive,
    handle_carrier_depart,
    handle_independent_arrive,
    handle_independent_depart,
    handle_voyage_depart,
    handle_voyage_outcome,
    person_dies,
    person_leaves_workplace,
    release_ship_berth,
    ship_arrives,
)
from methuselah.operations import (
    RefusalError,
    ensure_account,
    grant_claim,
)
from methuselah.queue import (
    PRIORITY_CONTRACT,
    PRIORITY_OBLIGATION,
    PRIORITY_OUTCOME,
    PRIORITY_PRESSURE,
    PRIORITY_SCHEDULE,
    PRIORITY_SHIP,
    cancel_due_event,
    cancel_pending_by_prefix,
    mark_due_event_failed,
    mark_due_event_fired,
    next_due_event,
    register_queue_handlers,
    schedule_due_event,
)
from methuselah import company, deeds, improvise, saves
from methuselah.recap import build_recap, world_changes_since
from methuselah.refs import format_belief_for_player, person_ref_token, protect_player_text, resolve_person_tokens
from methuselah.situations import (
    _normalize_action_tokens,
    _required_facts_for_action,
    evaluate_all_conditions,
    evaluate_all_situations_resolutions,
    evaluate_willing_when_conditions,
    execute_effect,
    find_situation_action,
    fire_scheduled_effects,
    fire_situation_npc_action,
    fire_situation_pressure,
    fire_situation_trace,
    fire_situation_visit,
    instantiate_situation,
    list_available_actions,
    list_berth_inspection_actions,
    register_situation_handlers,
    render_prose,
    resolve_ref,
    trigger_default_outcome,
)
from methuselah.conversation import execute_talk, resolve_person_query
from methuselah.lodging import (
    _is_food_vendor,
    REFUSABLE,
    bunk_status_for_person,
    credit_bunk_nights,
    execute_payment,
    handle_due_event_living_costs_tick,
    living_status_for_person,
    refusals,
    register_lodging_handlers,
    resolve_lodging_purchase,
    schedule_initial_bunk_tick,
    schedule_initial_living_costs_tick,
    set_refusals,
)
from methuselah import courses as courses_mod
from methuselah import skills as skills_mod
from methuselah.time_flow import (
    active_commitments_summary,
    check_job_slot_and_window,
    clear_contract_decision_stops,
    commitments_at_risk,
    complete_shift,
    ensure_shift_completion_scheduled,
    forfeit_unattended_shifts,
    handle_due_event_bunk_night_tick,
    handle_due_event_job_expire,
    next_morning_0600,
    on_person_leaves_workplace_shifts,
    shift_attended_minutes,
    spend_time,
    validate_job_take,
    verify_shifts,
)
from methuselah.visibility import (
    filter_talk_response,
    format_contract,
    is_save_sealed,
    latest_belief_for_relay,
    lookup_resolvable_promise,
    lookup_viewer_proposal,
    lookup_visible_contract,
    met_person_ids,
    project_output_for_viewer,
    require_unsealed_for_storyteller,
    resolve_and_validate_payee,
    resolve_visible_action,
    sanitize_maintenance_error,
    validate_action_at_confirm,
    validate_live_interaction,
    view_act_list,
    view_backup_result,
    view_brief,
    view_check,
    view_contracts,
    view_history,
    view_jobs,
    view_ledger,
    view_look,
    view_people,
    view_promises,
    view_rebuild_result,
    view_scene,
    view_why,
)
from methuselah.world import (
    effective_person_location,
    effective_person_seen_as,
    format_open_hours,
    get_meta,
    is_place_open,
    next_schedule_transition,
    people_at_place,
    register_world_handlers,
    scheduled_location_at,
    shortest_path,
)

ALLOWED_ATTEMPT_EFFECTS = {
    "money_transfer",
    "contract_set",
    "person_job",
    "person_move",
    "person_moves",
    "learn_fact",
    "set_fact",
    "set_value",
    "add_value",
    "ship_status",
    "emit_trace",
    "adjust_trust",
    "schedule",
    "person_dies",
}

CIVIC_HEIR_OFFICES = {"civic-registry", "port-office"}


_DRINK_ONLY_RE = re.compile(r"\b(?:tea|coffee|drink|cup)\b", re.IGNORECASE)
_MEAL_FOOD_RE = re.compile(
    r"\b(?:bowl|noodles?|broth|meal|food|breakfast|lunch|dinner|supper|soup|plate|stew|rice)\b",
    re.IGNORECASE,
)


_IRREVERSIBLE_ACT_EFFECTS = frozenset(
    {
        "resolve_situation",
        "money_transfer",
        "contract_set",
        "ship_status",
        "person_dies",
        "person_job",
        "person_joins_crew",
        "set_fact",
        "add_value",
        "set_value",
        "adjust_trust",
    }
)


def _act_effects_are_irreversible(act_def: dict[str, Any], *, cost_money: int = 0) -> bool:
    """Return True iff an action's own engine effects or money cost mutate world state irreversibly."""
    if cost_money > 0:
        return True
    for ef in act_def.get("effects") or []:
        if isinstance(ef, dict) and str(ef.get("type") or "") in _IRREVERSIBLE_ACT_EFFECTS:
            return True
    return False


def _act_is_free_short_undoable(
    act_def: dict[str, Any],
    *,
    cost_money: int = 0,
    cost_minutes: int = 0,
    notice: str | None = None,
) -> bool:
    """Return True ONLY when an action is genuinely free, short (<30m), has no warning,
    and its effects only let the player observe/learn a fact without mutating world state,
    ending a situation, or disclosing anything to another person.
    """
    if int(cost_money or 0) > 0 or int(cost_minutes or 0) >= 30 or bool(notice):
        return False
    if _act_effects_are_irreversible(act_def, cost_money=cost_money):
        return False
    effects = act_def.get("effects") or []
    if not effects:
        return False
    for ef in effects:
        if not isinstance(ef, dict):
            return False
        etype = str(ef.get("type") or "").replace("-", "_")
        who = str(ef.get("who") or "$player")
        if etype not in ("learn_fact", "fact_learned") or who != "$player":
            return False
    return True


def _slugify_player_id(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    return slug or "player"


def build_event_log(conn: sqlite3.Connection) -> EventLog:
    """Create an EventLog with all engine projectors registered."""
    log = EventLog(conn)
    register_ledger_handlers(log)
    register_knowledge_handlers(log)
    register_queue_handlers(log)
    register_world_handlers(log)
    register_lodging_handlers(log)
    register_situation_handlers(log)
    skills_mod.register_skill_handlers(log)
    courses_mod.register_course_handlers(log)
    return log


def berth_requires(berth: dict[str, Any]) -> dict[str, Any]:
    """What a berth asks for, as the rule that is checked. A posting that says it in words means it."""
    if isinstance(berth.get("requires"), dict):
        return dict(berth["requires"])
    return {"certificate": "vacuum-safety-cert"} if re.search(r"(?i)\brequires\b.*\bvacuum safety certificate\b", str(berth.get("note") or "")) else {}


class Engine:
    """Manages a Methuselah SQLite campaign save file with atomic event-sourced commands."""

    def __init__(
        self,
        save_path: str | Path,
        *,
        wall_clock: Callable[[], float] | None = None,
    ) -> None:
        self.save_path = Path(save_path) if str(save_path) != ":memory:" else save_path
        self.conn = connect(save_path)
        self.log = build_event_log(self.conn)
        self._wall_clock = wall_clock or time.time

    def close(self) -> None:
        close_connection(self.conn)

    def __enter__(self) -> Engine:
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()

    @contextmanager
    def _write_tx(self) -> Iterator[None]:
        """Acquire an immediate SQLite write lock with retry on busy contention."""
        for attempt in range(40):
            try:
                self.conn.execute("BEGIN IMMEDIATE")
                break
            except sqlite3.OperationalError as exc:
                if "locked" in str(exc).lower() and attempt < 39:
                    time.sleep(0.02 * (attempt + 1))
                    continue
                raise
        try:
            yield
            self.conn.execute("COMMIT")
        except BaseException:
            if self.conn.in_transaction:
                self.conn.execute("ROLLBACK")
            raise

    @contextmanager
    def _read_tx(self) -> Iterator[None]:
        self.conn.execute("BEGIN DEFERRED")
        try:
            yield
            self.conn.execute("COMMIT")
        except BaseException:
            if self.conn.in_transaction:
                self.conn.execute("ROLLBACK")
            raise

    def _ensure_loaded(self) -> None:
        row = self.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='state_meta'"
        ).fetchone()
        if row is None or get_meta(self.conn, "seed") is None:
            raise RefusalError("Save file is not initialized; run `new` first")

    def _current_time(self) -> str:
        return get_meta(self.conn, "current_time", DEFAULT_START_TIME) or DEFAULT_START_TIME

    def _start_time(self) -> str:
        return get_meta(self.conn, "start_time", DEFAULT_START_TIME) or DEFAULT_START_TIME

    def _game_minute(self) -> int:
        return max(0, seconds_between(self._start_time(), self._current_time()) // 60)

    def _player_id(self) -> str:
        return get_meta(self.conn, "player_id", "kash") or "kash"

    def _player_row(self) -> sqlite3.Row:
        row = self.conn.execute("SELECT * FROM people WHERE id = ?", (self._player_id(),)).fetchone()
        if row is None:
            raise RefusalError("Active player record not found")
        return row

    def _sync_real_clock_if_needed(self) -> None:
        """In real clock mode, record elapsed wall-clock time as an explicit event before running a command."""
        if get_meta(self.conn, "clock_mode") != "real":
            return
        now_epoch = self._wall_clock()
        row = self.conn.execute("SELECT value FROM runtime_meta WHERE key = 'last_real_epoch'").fetchone()
        if row is None:
            self.conn.execute(
                "INSERT OR REPLACE INTO runtime_meta (key, value) VALUES ('last_real_epoch', ?)",
                (f"{now_epoch:.6f}",),
            )
            return
        last_epoch = float(row["value"])
        elapsed = int(now_epoch - last_epoch)
        if elapsed > 0:
            target = add_duration(self._current_time(), seconds=elapsed)
            # Respect pending player decision gates during real-clock catch-up (Finding #15)
            self._advance_to(target, through=False, reason="real_clock", stop_on_notices=False)
            self.conn.execute(
                "INSERT OR REPLACE INTO runtime_meta (key, value) VALUES ('last_real_epoch', ?)",
                (f"{now_epoch:.6f}",),
            )

    def _sync_real_clock_for_read(self) -> None:
        """Catch up real clock before read commands so reads are never stale."""
        row = self.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='state_meta'"
        ).fetchone()
        if row is not None and get_meta(self.conn, "clock_mode") == "real":
            with self._write_tx():
                self._ensure_loaded()
                self._sync_real_clock_if_needed()

    def _update_real_clock_anchor(self) -> None:
        if get_meta(self.conn, "clock_mode") == "real":
            self.conn.execute(
                "INSERT OR REPLACE INTO runtime_meta (key, value) VALUES ('last_real_epoch', ?)",
                (f"{self._wall_clock():.6f}",),
            )

    def _has_seen_hint(self, hint: str) -> bool:
        hints = json.loads(get_meta(self.conn, "seen_hints_json", "[]") or "[]")
        return hint in hints

    def _mark_hint_shown(self, hint: str) -> None:
        if not self._has_seen_hint(hint):
            self.log.append(
                sim_time=self._current_time(),
                event_type="hint_shown",
                actor_id="system",
                visibility="system",
                payload={"hint": hint},
            )

    def _mark_lead_pointed(self, lead_key: str, *, sim_time: str | None = None) -> None:
        pid = self._player_id()
        row = self.conn.execute(
            "SELECT 1 FROM pointed_leads WHERE observer_id = ? AND lead_key = ?",
            (pid, lead_key),
        ).fetchone()
        if row is None:
            self.log.append(
                sim_time=sim_time or self._current_time(),
                event_type="lead_pointed",
                actor_id=pid,
                visibility="private",
                payload={"observer_id": pid, "lead_key": lead_key},
            )

    def _mark_person_met(self, person_id: str) -> None:
        pid = self._player_id()
        row = self.conn.execute(
            "SELECT 1 FROM met_people WHERE player_id = ? AND person_id = ?",
            (pid, person_id),
        ).fetchone()
        if row is None:
            self.log.append(
                sim_time=self._current_time(),
                event_type="person_met",
                actor_id=pid,
                visibility="private",
                payload={"player_id": pid, "person_id": person_id},
            )

    # ---------- Entity resolution (ID, plain name, or observable description) ----------

    def _resolve_place(self, query: str) -> sqlite3.Row:
        q = query.strip()
        q_low = q.lower()
        rows = self.conn.execute("SELECT * FROM places ORDER BY id ASC").fetchall()
        for r in rows:
            if r["id"] == q or r["id"].lower() == q_low:
                return r
        for r in rows:
            if r["name"].lower() == q_low:
                return r
        matches = [r for r in rows if q_low in r["name"].lower() or q_low in r["id"].lower()]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            names = ", ".join(m["name"] for m in matches[:4])
            raise RefusalError(f"Ambiguous place '{query}'; matches: {names}")
        raise RefusalError(f"Unknown place: {query}")

    def _resolve_person(self, query: str, *, prefer_here: bool = True) -> sqlite3.Row:
        return resolve_person_query(
            self.conn,
            query,
            player_row=self._player_row(),
            sim_time=self._current_time(),
            prefer_here=prefer_here,
        )

    # ---------- Campaign creation (`new`) ----------

    def new_campaign(
        self,
        *,
        seed: int = 1,
        content_dir: str | Path = "content",
        clock_mode: str = "real",
        player_name: str | None = None,
        recast: bool = False,
        sealed: bool = False,
        force: bool = False,
    ) -> dict[str, Any]:
        """Create a brand-new campaign save embedding the full validated content bundle."""
        if clock_mode not in ("test", "real"):
            raise RefusalError(f"Invalid clock mode '{clock_mode}': expected 'test' or 'real'")
        try:
            bundle = load_content_bundle(content_dir)
        except ContentValidationError as exc:
            raise RefusalError(f"Invalid content directory: {exc}") from exc

        if str(self.save_path) != ":memory:" and Path(self.save_path).exists():
            if not force:
                existing = self.conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name='events'"
                ).fetchone()
                if existing is not None:
                    cnt = self.conn.execute("SELECT COUNT(*) AS n FROM events").fetchone()["n"]
                    if cnt > 0:
                        raise RefusalError(f"Save file already exists: {self.save_path}")

        init_schema(self.conn)
        with self._write_tx():
            if force:
                self.conn.execute("DELETE FROM events")
                if self.conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sqlite_sequence'"
                ).fetchone():
                    self.conn.execute("DELETE FROM sqlite_sequence WHERE name = 'events'")
                reset_derived_tables(self.conn)

            start_time = format_sim_time(parse_sim_time(bundle["start_time"]))
            opening = bundle.get("opening") or {}
            if opening.get("epoch"):
                start_time = format_sim_time(parse_sim_time(opening["epoch"]))

            # Determine player id, display name, and start place
            player_def = next(
                (p for p in bundle["people"] if p.get("is_player") or p["id"] == bundle.get("player_id")),
                None,
            )
            npc_ids = {p["id"] for p in bundle["people"] if not p.get("is_player")}
            if player_name is not None and player_name.strip():
                display_name = player_name.strip()
                slug = _slugify_player_id(display_name)
                if player_def and player_def["id"] == slug:
                    player_id = player_def["id"]
                elif slug in npc_ids:
                    player_id = f"player-{slug}"
                else:
                    player_id = slug
                if player_def and player_def["id"] != player_id:
                    player_def = None
            else:
                player_id = player_def["id"] if player_def else (bundle.get("player_id") or "kash")
                display_name = player_def["name"] if player_def else "Kash"
            start_place = opening.get("start_place") or bundle["start_place"]
            if player_def and player_def.get("start_place"):
                start_place = player_def["start_place"]

            self.log.append(
                sim_time=start_time,
                event_type="campaign_created",
                actor_id="system",
                location_id=start_place,
                visibility="system",
                payload={
                    "seed": int(seed),
                    "engine_version": __version__,
                    "clock_mode": clock_mode,
                    "start_time": start_time,
                    "player_id": player_id,
                    "start_place": start_place,
                    "currency": bundle.get("currency", "scrip"),
                    "sealed": bool(sealed),
                    "content_bundle": bundle,
                },
            )

            # System equity & standard accounts
            for sys_acc in (
                {"account_id": "system:opening-equity", "owner_type": "system", "name": "Opening Equity", "allow_negative": True},
                {"account_id": "external:cargo-settlement", "owner_type": "system", "name": "External Cargo Settlement", "allow_negative": True},
                {"account_id": "civic:treasury", "owner_type": "system", "name": "Ceres Civic Treasury", "allow_negative": True},
                {"account_id": "public-auction", "owner_type": "system", "name": "Ceres Public Estate Auction", "allow_negative": False},
            ):
                self.log.append(sim_time=start_time, event_type="account_created", actor_id="system", visibility="system", payload=sys_acc)

            for extra_acc in bundle.get("accounts", []):
                self.log.append(
                    sim_time=start_time,
                    event_type="account_created",
                    actor_id="system",
                    visibility="system",
                    payload={
                        "account_id": extra_acc["id"],
                        "owner_type": extra_acc.get("owner_type", "entity"),
                        "owner_id": extra_acc["id"],
                        "name": extra_acc.get("name", extra_acc["id"]),
                        "allow_negative": bool(extra_acc.get("allow_negative", False)),
                    },
                )

            # 1. Places and routes
            for place in bundle["places"]:
                self.log.append(
                    sim_time=start_time,
                    event_type="place_added",
                    actor_id="system",
                    visibility="system",
                    payload=place,
                )
            for place in bundle["places"]:
                for ex in place.get("exits", []):
                    self.log.append(
                        sim_time=start_time,
                        event_type="route_added",
                        actor_id="system",
                        visibility="system",
                        payload={
                            "from_place_id": place["id"],
                            "to_place_id": ex["to"],
                            "travel_minutes": int(ex["minutes"]),
                        },
                    )

            # 2. Facts (assign deterministic, seed-shuffled opaque note refs `note-1`..`note-N`,
            # ranking public facts before hidden facts so hidden facts never shift public note refs)
            ranked_facts = sorted(
                bundle["facts"],
                key=lambda fact: (
                    1 if fact.get("hidden", False) else 0,
                    hashlib.sha256(f"{int(seed)}:note-ref:{fact['id']}".encode("utf-8")).hexdigest(),
                    fact["id"],
                ),
            )
            note_ref_map = {fact["id"]: f"note-{idx}" for idx, fact in enumerate(ranked_facts, start=1)}
            for fact in bundle["facts"]:
                self.log.append(
                    sim_time=start_time,
                    event_type="fact_recorded",
                    actor_id="system",
                    visibility="system" if fact.get("hidden", False) else "public",
                    payload={
                        "fact_id": fact["id"],
                        "opaque_ref": note_ref_map.get(fact["id"], ""),
                        "category": fact.get("category", "world"),
                        "summary": fact.get("statement", fact.get("summary", fact["id"])),
                        "is_true": bool(fact.get("truth", True)),
                        "hidden": bool(fact.get("hidden", False)),
                        "about": fact.get("about", []),
                        "details": fact.get("details", {}),
                    },
                )

            # Build appearance lookup from opening.json
            opening_descs = {
                ent["id"]: ent["description"]
                for ent in opening.get("present_by_description", [])
                if isinstance(ent, dict) and ent.get("id") and ent.get("description")
            }

            # 3. People, opening balances, schedules, and initial knowledge claims
            opening_lines: list[dict[str, Any]] = []
            opening_total = 0

            # Assign deterministic, save-stable opaque refs (`person-1`..`person-N`) shuffled by seed
            all_initial_pids = [p["id"] for p in bundle["people"]]
            if player_def is None and player_id not in all_initial_pids:
                all_initial_pids.append(player_id)
            ranked_pids = sorted(
                all_initial_pids,
                key=lambda pid: (
                    hashlib.sha256(f"{int(seed)}:person-ref:{pid}".encode("utf-8")).hexdigest(),
                    pid,
                ),
            )
            opaque_ref_map = {pid: f"person-{idx}" for idx, pid in enumerate(ranked_pids, start=1)}

            def _seed_person(p: dict[str, Any], is_player_flag: bool) -> None:
                nonlocal opening_total
                pid = p["id"]
                job_raw = p.get("job")
                job_title = job_raw.get("title") if isinstance(job_raw, dict) else (str(job_raw) if job_raw else None)
                job_place = job_raw.get("place") if isinstance(job_raw, dict) else None
                job_pay = int(job_raw.get("pay", 0) or 0) if isinstance(job_raw, dict) else 0

                sched_rows = []
                for slot in p.get("schedule", []):
                    sched_rows.append(
                        {
                            "days": sorted(parse_days_spec(slot.get("days"))),
                            "from_minute": parse_time_of_day_minutes(slot["from"]),
                            "to_minute": parse_time_of_day_minutes(slot["to"]),
                            "location_id": slot["place"],
                            "activity": slot.get("activity", "occupied"),
                            "seen_as": slot.get("seen_as"),
                        }
                    )

                home = p.get("home") or start_place
                init_loc = p.get("start_place") or (start_place if is_player_flag else home)
                init_act = "arrived" if is_player_flag else "idle"
                if not is_player_flag and sched_rows:
                    # Evaluate initial schedule slot at start_time
                    from methuselah.clock import is_minute_in_range, weekday_and_minutes
                    wd, cur_m = weekday_and_minutes(start_time)
                    for sl in sched_rows:
                        if wd in sl["days"] and is_minute_in_range(cur_m, sl["from_minute"], sl["to_minute"]):
                            init_loc = sl["location_id"]
                            init_act = sl["activity"]
                            break

                appearance = (
                    p.get("appearance")
                    or opening_descs.get(pid)
                    or p.get("description")
                    or f"a resident in their {(int(p.get('age', 25)) // 10) * 10}s"
                )

                bunk_place = p.get("bunk_place")
                bunk_unit = str(p.get("bunk_unit") or ("Pod 3-14" if bunk_place else ""))
                bunk_days = p.get("bunk_paid_days")
                bunk_nights_left = int(bunk_days) if bunk_days is not None else 0
                bunk_nightly_rate = int(p.get("bunk_nightly_rate", 18) or 18)
                bunk_until = add_duration(start_time, days=bunk_nights_left) if bunk_nights_left > 0 else None

                self.log.append(
                    sim_time=start_time,
                    event_type="person_added",
                    actor_id="system",
                    location_id=init_loc,
                    visibility="system",
                    payload={
                        "id": pid,
                        "opaque_ref": opaque_ref_map.get(pid, ""),
                        "name": p["name"],
                        "age": int(p.get("age", 25)),
                        "remembered_age": p.get("remembered_age"),
                        "role": job_title or "",
                        "job_title": job_title,
                        "job_place_id": job_place,
                        "job_pay": job_pay,
                        "district": p.get("district", ""),
                        "home_place_id": home,
                        "location_id": init_loc,
                        "activity": init_act,
                        "is_player": is_player_flag,
                        "bunk_place_id": bunk_place,
                        "bunk_unit": bunk_unit,
                        "bunk_paid_until": bunk_until,
                        "bunk_nights_left": bunk_nights_left,
                        "bunk_nightly_rate": bunk_nightly_rate,
                        "bunk_overdue_nights": 0,
                        "appearance": appearance,
                        "greeting": p.get("greeting", ""),
                        "refusal_reply": p.get("refusal_reply", ""),
                        "repeat_reply": p.get("repeat_reply", ""),
                        "wake_reply": p.get("wake_reply", ""),
                        "traits": p.get("traits", []),
                        "wants": p.get("wants", []),
                        "skills": p.get("skills", []),
                        "tags": p.get("tags", []),
                        "topics": p.get("topics", []),
                        "life": p.get("life", {}),
                        "requests": p.get("requests", []),
                        "schedules": sched_rows,
                        "relationships": p.get("relationships", []),
                    },
                )
                if is_player_flag and bunk_nights_left > 0:
                    schedule_initial_bunk_tick(
                        self.log,
                        person_id=pid,
                        nights_left=bunk_nights_left,
                        sim_time=start_time,
                    )
                if is_player_flag:
                    schedule_initial_living_costs_tick(
                        self.log,
                        person_id=pid,
                        sim_time=start_time,
                    )
                self.log.append(
                    sim_time=start_time,
                    event_type="account_created",
                    actor_id="system",
                    visibility="system",
                    payload={
                        "account_id": pid,
                        "owner_type": "person",
                        "owner_id": pid,
                        "name": p["name"],
                        "allow_negative": False,
                    },
                )
                money = int(p.get("money", 0) or 0)
                if money > 0:
                    opening_lines.append({"account_id": pid, "delta": money})
                    opening_total += money

            for person in bundle["people"]:
                _seed_person(person, person["id"] == player_id)

            if player_def is None:
                op_player = opening.get("player") or {}
                bunk_place = op_player.get("bunk_place")
                if not bunk_place:
                    for cand in ("old-company-decks-3", "old-company-decks"):
                        if self.conn.execute("SELECT 1 FROM places WHERE id = ?", (cand,)).fetchone():
                            bunk_place = cand
                            break
                _seed_person(
                    {
                        "id": player_id,
                        "name": display_name,
                        "age": 28,
                        "home": bunk_place or start_place,
                        "start_place": start_place,
                        "job": op_player.get("job"),
                        "money": int(op_player.get("money", 212)),
                        "bunk_place": bunk_place or start_place,
                        "bunk_unit": str(op_player.get("bunk_unit") or "Pod 3-14"),
                        "bunk_paid_days": int(op_player.get("bunk_nights_paid", 6)),
                        "bunk_nightly_rate": int(op_player.get("bunk_nightly_rate", 18)),
                        "traits": ["new-arrival"],
                        "skills": ["general-hand"],
                        "wants": ["stay-solvent"],
                        "schedule": [],
                        "knows": [],
                    },
                    True,
                )

            if opening_lines:
                opening_lines.insert(0, {"account_id": "system:opening-equity", "delta": -opening_total})
                post_balanced_ledger(
                    self.conn,
                    self.log,
                    sim_time=start_time,
                    entry_type="opening",
                    description="Initial world balances",
                    lines=opening_lines,
                    actor_id="system",
                    visibility="system",
                    route_dead_payees=False,
                )

            skills_mod.seed_initial_skills(self.conn, self.log, bundle, start_time)

            # Seed initial knowledge claims in topological order (direct sources before told_by chains)
            pending_told: list[tuple[str, dict[str, Any]]] = []
            for person in bundle["people"]:
                pid = person["id"]
                for know in person.get("knows", []):
                    fid = know["fact"]
                    if self.conn.execute("SELECT 1 FROM facts WHERE id = ?", (fid,)).fetchone() is None:
                        continue
                    src = str(know.get("source", "background"))
                    if src.startswith("told_by:"):
                        pending_told.append((pid, know))
                        continue
                    learned_at = know.get("learned_at")
                    if learned_at:
                        learned_at = format_sim_time(parse_sim_time(learned_at))
                    grant_claim(
                        self.conn,
                        self.log,
                        sim_time=start_time,
                        person_id=pid,
                        fact_id=fid,
                        source_type=src,
                        belief=know.get("belief"),
                        keep_source_private=bool(know.get("keep_source_private", False)),
                        willing_when=know.get("willing_when"),
                        visibility="system",
                        learned_at=learned_at or start_time,
                    )

            # Resolve told_by claims iteratively so multi-hop told_by chains succeed in order
            for _ in range(max(1, len(pending_told) + 1)):
                if not pending_told:
                    break
                still_waiting: list[tuple[str, dict[str, Any]]] = []
                progressed = False
                for pid, know in pending_told:
                    fid = know["fact"]
                    src = str(know.get("source", ""))
                    speaker = src.split(":", 1)[1].strip()
                    if person_knows(self.conn, speaker, fid):
                        learned_at = know.get("learned_at")
                        if learned_at:
                            learned_at = format_sim_time(parse_sim_time(learned_at))
                        grant_claim(
                            self.conn,
                            self.log,
                            sim_time=start_time,
                            person_id=pid,
                            fact_id=fid,
                            source_type=src,
                            belief=know.get("belief"),
                            keep_source_private=bool(know.get("keep_source_private", False)),
                            willing_when=know.get("willing_when"),
                            visibility="system",
                            learned_at=learned_at or start_time,
                        )
                        progressed = True
                    else:
                        still_waiting.append((pid, know))
                pending_told = still_waiting
                if not progressed:
                    break
            if pending_told:
                bad_pid, bad_know = pending_told[0]
                raise RefusalError(
                    f"Unresolvable told_by claim for {bad_pid} on {bad_know.get('fact')} from {bad_know.get('source')}"
                )

            # Seed player's initial known_facts from opening.json (if any)
            for fid in (opening.get("player") or {}).get("known_facts", []):
                if self.conn.execute("SELECT 1 FROM facts WHERE id = ?", (fid,)).fetchone() is not None:
                    grant_claim(
                        self.conn,
                        self.log,
                        sim_time=start_time,
                        person_id=player_id,
                        fact_id=fid,
                        source_type="personal:arrival",
                        visibility="private",
                    )

            # 4. Ships, ship accounts, ship timetables, and ship contracts/berths
            for ship in bundle["ships"]:
                sid = ship["id"]
                crew_raw = ship.get("crew", [])
                crew_ids: list[str] = []
                captain_id = ship.get("captain")
                for c in crew_raw:
                    if isinstance(c, str):
                        crew_ids.append(c)
                    elif isinstance(c, dict):
                        if c.get("person"):
                            crew_ids.append(c["person"])
                            if c.get("role") == "captain" and not captain_id:
                                captain_id = c["person"]
                if not captain_id and crew_ids:
                    captain_id = crew_ids[0]

                berth_place = ship.get("berth") or ship.get("berth_place")
                if not berth_place:
                    for cand in ("berth-14", "berths-north", "port-office"):
                        if self.conn.execute("SELECT 1 FROM places WHERE id = ?", (cand,)).fetchone():
                            berth_place = cand
                            break

                berths_raw = ship.get("berths", [])
                berths_list = berths_raw if isinstance(berths_raw, list) else []
                dep_cond = ship.get("departure_conditions") or {}
                required_crew = int(
                    ship.get("required_crew")
                    or dep_cond.get("min_crew")
                    or len(crew_raw)
                )

                tt_raw = ship.get("timetable")
                timetable_norm: dict[str, Any] | None = None
                if isinstance(tt_raw, dict):
                    if "cycle_days" in tt_raw:
                        cycle_hours = int(tt_raw["cycle_days"]) * 24
                        in_dock_hours = int(tt_raw.get("dock_stay_days", 4)) * 24
                        first_dep = format_sim_time(parse_sim_time(tt_raw["next_departure"]))
                    elif "cycle_hours" in tt_raw:
                        cycle_hours = int(tt_raw["cycle_hours"])
                        in_dock_hours = int(tt_raw.get("in_dock_hours", 48))
                        first_dep = format_sim_time(parse_sim_time(tt_raw["first_departure_at"]))
                    elif "depart_every" in tt_raw:
                        cycle_hours = max(24, parse_duration_seconds(tt_raw["depart_every"]) // 3600)
                        in_dock_hours = min(48, cycle_hours // 4)
                        first_dep = add_duration_spec(start_time, tt_raw.get("first_departure_after", "2d"))
                    else:
                        cycle_hours = 336
                        in_dock_hours = 48
                        first_dep = add_duration_spec(start_time, "4d")
                    timetable_norm = {
                        "route_name": ship.get("name", sid),
                        "destination": str(ship.get("route", "Off-map")),
                        "cycle_hours": cycle_hours,
                        "in_dock_hours": in_dock_hours,
                        "first_departure_at": first_dep,
                    }

                voyage_hours = 0
                if dep_cond.get("voyage_duration"):
                    voyage_hours = parse_duration_seconds(dep_cond["voyage_duration"]) // 3600
                elif isinstance(ship.get("route"), dict) and ship["route"].get("voyage_duration"):
                    voyage_hours = parse_duration_seconds(ship["route"]["voyage_duration"]) // 3600
                elif berths_list and isinstance(berths_list[0], dict) and berths_list[0].get("voyage_duration"):
                    voyage_hours = parse_duration_seconds(str(berths_list[0]["voyage_duration"])) // 3600

                self.log.append(
                    sim_time=start_time,
                    event_type="ship_added",
                    actor_id="system",
                    location_id=berth_place,
                    visibility="system",
                    payload={
                        "id": sid,
                        "name": ship["name"],
                        "ship_kind": ship.get("kind", "independent"),
                        "berth_place_id": berth_place,
                        "status": ship.get("status", "berthed"),
                        "captain_id": captain_id,
                        "berths": len(berths_list) if berths_list else int(berths_raw or 0),
                        "berths_list": berths_list,
                        "required_crew": required_crew,
                        "crew_ids": crew_ids,
                        "route": ship.get("route", {}),
                        "departure_conditions": dep_cond,
                        "destination": str(ship.get("route", "")),
                        "voyage_hours": voyage_hours,
                        "timetable": timetable_norm,
                    },
                )
                ensure_account(
                    self.conn,
                    self.log,
                    sim_time=start_time,
                    account_id=sid,
                    owner_type="ship",
                    owner_id=sid,
                    name=ship["name"],
                )

                # Schedule carrier timetable on the single ordered due-event queue
                if timetable_norm and ship.get("kind") == "scheduled":
                    schedule_due_event(
                        self.log,
                        sim_time=start_time,
                        due_id=f"ship:{sid}:depart:0",
                        due_time=timetable_norm["first_departure_at"],
                        priority=PRIORITY_SHIP,
                        kind="ship_carrier_depart",
                        payload={
                            "ship_id": sid,
                            "cycle_index": 0,
                            "cycle_hours": timetable_norm["cycle_hours"],
                            "in_dock_hours": timetable_norm["in_dock_hours"],
                        },
                    )

                # Seed ship contracts (templates like margin-seal-loan/margin-berth-contract or active contracts)
                for c in ship.get("contracts", []):
                    cid = c["id"]
                    c_kind = c.get("kind", "custom")
                    c_status = c.get("status")
                    if c_status is None:
                        c_status = "available"
                    contributors = []
                    if c.get("player_share") and c.get("lender") and c.get("lender_share"):
                        rate = float(c.get("repayment_rate", 1.08))
                        contributors = [
                            {
                                "account_id": player_id,
                                "amount": int(c["player_share"]),
                                "repayment_amount": round(int(c["player_share"]) * rate),
                            },
                            {
                                "account_id": c["lender"],
                                "amount": int(c["lender_share"]),
                                "repayment_amount": round(int(c["lender_share"]) * rate),
                            },
                        ]
                    expires_at = add_duration_spec(start_time, c["deadline"]) if c.get("deadline") else None
                    repay_rate = float(c.get("repayment_rate", 1.0))
                    interest_pct = round((repay_rate - 1.0) * 100.0, 4) if repay_rate > 1.0 else 0.0
                    counterparty = c.get("signer") or (c["parties"][1] if c.get("parties") and len(c["parties"]) > 1 else (captain_id or sid))
                    proposer = c.get("lender") or (c["parties"][0] if c.get("parties") else sid)
                    self.log.append(
                        sim_time=start_time,
                        event_type="contract_offered",
                        actor_id="system",
                        visibility="system",
                        payload={
                            "contract_id": cid,
                            "contract_type": c_kind,
                            "title": c.get("title") or cid,
                            "proposer_id": proposer,
                            "counterparty_id": counterparty,
                            "parties": c.get("parties") or [proposer, counterparty],
                            "payee_account_id": c.get("payee") or counterparty,
                            "hold_account_id": f"hold:{cid}" if contributors else None,
                            "subject_id": sid,
                            "contingent_on_ship_id": sid,
                            "amount": int(c.get("amount", 0)),
                            "interest_pct": interest_pct,
                            "repayment_rate": repay_rate,
                            "contributors": contributors,
                            "expires_at": expires_at,
                            "terms_text": c.get("terms", ""),
                            "status": c_status,
                            "signed_by": [],
                            "increment_counter": False,
                        },
                    )
                    register_ship_contract_obligations(
                        self.conn,
                        self.log,
                        sim_time=start_time,
                        ship_id=sid,
                        contract_id=cid,
                        parties=c.get("parties") or [proposer, counterparty],
                        amount=int(c.get("amount", 0)),
                        terms_text=c.get("terms", ""),
                        contract_type=c_kind,
                        status=c_status,
                    )

            # 5. Seed Jobs (explicit content jobs + standard dock counter shift / open ship berths)
            seeded_job_ids: set[str] = set()
            for j in bundle.get("jobs", []):
                jid = j["id"]
                seeded_job_ids.add(jid)
                due_at = j.get("due_at") or j.get("expires_at")
                if due_at:
                    due_at = format_sim_time(parse_sim_time(due_at))
                elif j.get("job_kind") == "delivery":
                    m_due = re.search(r"\bby\s+(\d{1,2}:\d{2})\b", str(j.get("notes", "")))
                    if m_due:
                        day_prefix = start_time[:10]
                        hh, mm = m_due.group(1).split(":")
                        due_at = format_sim_time(parse_sim_time(f"{day_prefix}T{int(hh):02d}:{int(mm):02d}"))
                self.log.append(
                    sim_time=start_time,
                    event_type="job_created",
                    actor_id="system",
                    location_id=j["location_id"],
                    visibility="system",
                    payload={
                        "job_id": jid,
                        "title": j["title"],
                        "employer_id": j["employer_id"],
                        "location_id": j["location_id"],
                        "pay": int(j["pay"]),
                        "duration_hours": int(j.get("duration_hours", 4)),
                        "job_kind": j.get("job_kind", "shift"),
                        "repeatable": bool(j.get("repeatable", False)),
                        "includes_meal": bool(j["includes_meal"]) if "includes_meal" in j else ("meal" in str(j.get("notes", "")).lower()),
                        "partial_pay": bool(j.get("partial_pay", False)),
                        "slot": j.get("slot"),
                        "max_per_day": int(j.get("max_per_day", 1) or 1),
                        "open_hours_required": bool(j["open_hours_required"]) if "open_hours_required" in j else (j.get("job_kind", "shift") == "shift"),
                        "events": j.get("events", []),
                        "skill_id": j.get("skill_id"),
                        "difficulty": int(j.get("difficulty", 1) or 1),
                        "requires": j.get("requires", {}),
                        "due_at": due_at,
                        "destination_place_id": j.get("destination_place_id"),
                        "recipient_id": j.get("recipient_id"),
                        "notes": j.get("notes", ""),
                    },
                )
                if due_at:
                    schedule_due_event(
                        self.log,
                        sim_time=start_time,
                        due_id=f"job:{jid}:expire",
                        due_time=due_at,
                        priority=PRIORITY_OBLIGATION,
                        kind="job_expire",
                        payload={"job_id": jid},
                    )

            if "counter-shift" not in seeded_job_ids:
                counter_place = None
                for cand in ("docks-counter", "wanjiru-counter"):
                    if self.conn.execute("SELECT 1 FROM places WHERE id = ?", (cand,)).fetchone():
                        counter_place = cand
                        break
                employer = (
                    "wanjiru-lindqvist"
                    if self.conn.execute("SELECT 1 FROM people WHERE id = 'wanjiru-lindqvist'").fetchone()
                    else None
                )
                if counter_place and employer:
                    self.log.append(
                        sim_time=start_time,
                        event_type="job_created",
                        actor_id="system",
                        location_id=counter_place,
                        visibility="system",
                        payload={
                            "job_id": "counter-shift",
                            "title": "Four-hour counter shift",
                            "employer_id": employer,
                            "location_id": counter_place,
                            "pay": 38,
                            "duration_hours": 4,
                            "job_kind": "shift",
                            "repeatable": True,
                            "includes_meal": True,
                            "slot": "morning",
                            "max_per_day": 1,
                            "open_hours_required": True,
                            "notes": "4-hour counter shift, 38 scrip plus a meal.",
                        },
                    )
                    seeded_job_ids.add("counter-shift")

            # Also expose open ship berths as jobs
            for ship in bundle["ships"]:
                berth_place = ship.get("berth") or start_place
                captain_id = ship.get("captain")
                if not captain_id:
                    for c_ent in ship.get("crew", []):
                        if isinstance(c_ent, dict) and c_ent.get("role") == "captain" and c_ent.get("person"):
                            captain_id = c_ent["person"]
                            break
                if not captain_id:
                    captain_id = ship["id"]
                berths_raw = ship.get("berths", [])
                if isinstance(berths_raw, list):
                    for idx, b in enumerate(berths_raw):
                        if not isinstance(b, dict):
                            continue
                        is_open = b.get("status", "open") == "open" and b.get("filled_by") is None
                        if not is_open:
                            continue
                        jid = b.get("id") or f"{ship['id']}-{b.get('role', f'berth-{idx}')}"
                        if jid in seeded_job_ids:
                            continue
                        vd_raw = b.get("voyage_duration") or ship.get("voyage_duration")
                        if vd_raw:
                            try:
                                dur_hours = max(1, int(parse_duration_seconds(str(vd_raw)) // 3600))
                            except Exception:
                                dur_hours = 24 * 63
                        else:
                            dur_hours = 24 * 63
                        self.log.append(
                            sim_time=start_time,
                            event_type="job_created",
                            actor_id="system",
                            location_id=berth_place,
                            visibility="system",
                            payload={
                                "job_id": jid,
                                "title": f"{b.get('role', 'general hand')} on {ship['name']}",
                                "employer_id": captain_id,
                                "location_id": berth_place,
                                "pay": int(b.get("pay", 1400)),
                                "duration_hours": dur_hours,
                                "job_kind": "berth",
                                "subject_id": ship["id"],
                                "notes": b.get("note", ""),
                                **({"requires": berth_requires(b)} if berth_requires(b) else {}),
                            },
                        )
                        seeded_job_ids.add(jid)

            # 6. Routine NPC schedules are computed on read via effective_person_location (not logged on due_events).

            # 6b. Schedule weekly operating revenue for station employers so ordinary payroll holds over years.
            if seeded_job_ids:
                schedule_employer_revenue_tick(self.log, sim_time=start_time)

            # 7. Instantiate situations (on --recast, skip any situation with no valid cast
            # rather than forcing an absurd place or failing the whole campaign).
            instantiated_sits: list[dict[str, Any]] = []
            cast_failures: list[str] = []
            for sit_idx, sit_tpl in enumerate(bundle["situations"]):
                sp = f"sp_inst_sit_{sit_idx}"
                self.conn.execute(f"SAVEPOINT {sp}")
                try:
                    inst = instantiate_situation(
                        self.conn,
                        self.log,
                        sit_tpl,
                        sim_time=start_time,
                        seed=int(seed),
                        recast=recast,
                    )
                    self.conn.execute(f"RELEASE SAVEPOINT {sp}")
                    instantiated_sits.append(inst)
                except ValueError as exc:
                    self.conn.execute(f"ROLLBACK TO SAVEPOINT {sp}")
                    self.conn.execute(f"RELEASE SAVEPOINT {sp}")
                    if not recast:
                        raise
                    cast_failures.append(f"{sit_tpl.get('id')}: {exc}")
            if recast and bundle["situations"] and not instantiated_sits:
                raise RefusalError(
                    "No situation could be validly cast for this seed: " + "; ".join(cast_failures)
                )

            # On --recast, retire obsolete default-cast situation facts (and their stale default-cast
            # claims) that were replaced by newly rendered recast facts, so uncast residents do not
            # carry phantom knowledge from the default cast.
            if recast:
                bound_fact_ids: set[str] = set()
                replaced_defaults: set[str] = set()
                for sit_tpl in bundle["situations"]:
                    s_row = self.conn.execute(
                        "SELECT bindings_json FROM situations WHERE id = ?",
                        (sit_tpl["id"],),
                    ).fetchone()
                    if s_row is None:
                        continue
                    s_bindings = json.loads(s_row["bindings_json"] or "{}")
                    for spec in sit_tpl.get("roles", []):
                        if spec.get("type") != "fact":
                            continue
                        rname = spec.get("role")
                        bound_fid = str((s_bindings.get(rname) or {}).get("id") or "")
                        if bound_fid:
                            bound_fact_ids.add(bound_fid)
                        def_fid = str(spec.get("cast") or spec.get("preferred") or "")
                        if def_fid and bound_fid and def_fid != bound_fid:
                            replaced_defaults.add(def_fid)
                retired = sorted(replaced_defaults - bound_fact_ids)
                if retired:
                    self.log.append(
                        sim_time=start_time,
                        event_type="facts_retired",
                        actor_id="system",
                        visibility="system",
                        payload={"fact_ids": retired},
                    )

            # Build cast-aware opening text so recast worlds never reference uncast ships/pay/people.
            opening_text = str(opening.get("text", ""))
            if recast and opening_text:
                lcs_row = self.conn.execute(
                    "SELECT bindings_json FROM situations WHERE id = 'leaking-cargo-seal'"
                ).fetchone()
                if lcs_row is not None:
                    lcs_bindings = json.loads(lcs_row["bindings_json"] or "{}")
                    bound_ship = (lcs_bindings.get("ship") or {}).get("id")
                    bound_app = (lcs_bindings.get("applicant") or {}).get("id")
                    if bound_ship:
                        from methuselah.situations import _ship_berth_display
                        pay_str, weeks_str = _ship_berth_display(self.conn, str(bound_ship))
                        opening_text = re.sub(
                            r"(?:nine|six|three|eleven|\d+)\s+weeks\s+for\s+[\d,]+\s+on\s+return",
                            f"{weeks_str} for {pay_str} on return",
                            opening_text,
                        )
                    present_at_start = {
                        p[0]["id"] for p in people_at_place(self.conn, start_place, start_time, exclude_id=player_id)
                    }
                    if not bound_app or bound_app not in present_at_start:
                        opening_text = opening_text.replace("\n\nAt the last one, the loader goes still.", "")
                else:
                    opening_text = opening_text.replace("\n\nAt the last one, the loader goes still.", "")

            # Schedule slow autonomous world drift for untouched multi-step life threads
            schedule_initial_thread_drifts(self.conn, self.log, start_time=start_time)

            self._update_real_clock_anchor()

        out_new: dict[str, Any] = {
            "seed": int(seed),
            "clock": clock_mode,
            "time": start_time,
            "game_minute": 0,
            "player": player_id,
            "player_name": display_name,
            "place": start_place,
            "opening": opening_text,
        }
        if sealed:
            out_new["sealed"] = True
        return out_new

    # ---------- Single ordered due-event queue processing ----------

    def _schedule_next_npc_move(self, person_id: str, after_time: str) -> None:
        nxt = next_schedule_transition(self.conn, person_id, after_time)
        if nxt is None:
            return
        ts, new_loc, new_act = nxt
        schedule_due_event(
            self.log,
            sim_time=after_time,
            due_id=f"sched:{person_id}:{ts}",
            due_time=ts,
            priority=PRIORITY_SCHEDULE,
            kind="schedule",
            payload={"person_id": person_id, "to_place_id": new_loc, "activity": new_act},
        )

    def _process_due_event(
        self, ev: dict[str, Any], *, notices_out: list[dict[str, Any]] | None = None
    ) -> None:
        due_time = ev["due_time"]
        kind = ev["kind"]
        p = ev["payload"]

        sp_name = "sp_due_event"
        self.conn.execute(f"SAVEPOINT {sp_name}")
        try:
            if not isinstance(p, dict):
                raise ValueError("Malformed queued event payload (expected object)")
            if "_malformed_payload_error" in p:
                raise ValueError(str(p["_malformed_payload_error"]))
            mark_due_event_fired(self.log, sim_time=due_time, due_id=ev["id"])
            self._execute_due_event_body(ev, due_time, kind, p, notices_out=notices_out)
            self.conn.execute(f"RELEASE SAVEPOINT {sp_name}")
        except (
            RefusalError,
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
            LookupError,
            ArithmeticError,
            sqlite3.IntegrityError,
        ) as exc:
            self.conn.execute(f"ROLLBACK TO SAVEPOINT {sp_name}")
            self.conn.execute(f"RELEASE SAVEPOINT {sp_name}")
            mark_due_event_failed(
                self.log,
                sim_time=due_time,
                due_id=ev["id"],
                kind=kind,
                reason=str(exc),
            )
            self._recover_after_failed_due_event(ev, due_time, kind, p, str(exc))

    def _recover_after_failed_due_event(
        self,
        ev: dict[str, Any],
        due_time: str,
        kind: str,
        payload: Any,
        reason: str,
    ) -> None:
        """Ensure a failed terminal due event never strands a ship, person, or situation forever."""
        if not isinstance(payload, dict):
            return
        sp_rec = "sp_due_recover"
        self.conn.execute(f"SAVEPOINT {sp_rec}")
        try:
            if kind in ("voyage_outcome", *SHIP_ARRIVAL_EVENT_KINDS):
                sid = payload.get("ship_id")
                if isinstance(sid, str) and sid:
                    sh = self.conn.execute(
                        "SELECT status, departed_at, berth_place_id FROM ships WHERE id = ?",
                        (sid,),
                    ).fetchone()
                    if sh is not None and sh["status"] in ("departed", "in_transit", "underway") and sh["departed_at"]:
                        ship_arrives(
                            self.conn,
                            self.log,
                            sim_time=due_time,
                            ship_id=sid,
                            berth_place_id=payload.get("berth_place_id") or sh["berth_place_id"],
                            condition="damaged",
                            status="arrived",
                            outcome="returned_after_fault",
                            note=f"Emergency arrival after scheduled event failure ({reason}).",
                            settle_obligations=False,
                        )
            elif kind == "situation_default":
                sit_id = payload.get("situation_id")
                if isinstance(sit_id, str) and sit_id:
                    sit = self.conn.execute(
                        "SELECT resolved, bindings_json FROM situations WHERE id = ?",
                        (sit_id,),
                    ).fetchone()
                    if sit is not None and not sit["resolved"]:
                        # Land any bound underway ship that has no other pending arrival event.
                        try:
                            bindings = json.loads(sit["bindings_json"] or "{}")
                        except (ValueError, TypeError):
                            bindings = {}
                        for b in bindings.values():
                            if isinstance(b, dict) and b.get("type") == "ship" and b.get("id"):
                                bsid = str(b["id"])
                                sh = self.conn.execute(
                                    "SELECT status, departed_at, berth_place_id FROM ships WHERE id = ?",
                                    (bsid,),
                                ).fetchone()
                                if sh is not None and sh["status"] in ("departed", "in_transit", "underway") and sh["departed_at"]:
                                    ship_arrives(
                                        self.conn,
                                        self.log,
                                        sim_time=due_time,
                                        ship_id=bsid,
                                        berth_place_id=sh["berth_place_id"],
                                        condition="damaged",
                                        status="arrived",
                                        outcome="returned_after_fault",
                                        note=f"Emergency return after situation deadline failure ({reason}).",
                                        settle_obligations=False,
                                    )
                        self.log.append(
                            sim_time=due_time,
                            event_type="situation_resolved",
                            actor_id="system",
                            visibility="system",
                            payload={
                                "situation_id": sit_id,
                                "outcome_id": "failed_default",
                                "kind": "default_outcome",
                                "summary": f"Situation closed after scheduled outcome fault: {reason}",
                                "status": "resolved:failed_default",
                            },
                        )
                        from methuselah.queue import cancel_pending_by_situation
                        cancel_pending_by_situation(
                            self.conn, self.log, sim_time=due_time, situation_id=sit_id, reason="situation_resolved"
                        )
            self.conn.execute(f"RELEASE SAVEPOINT {sp_rec}")
        except Exception:
            self.conn.execute(f"ROLLBACK TO SAVEPOINT {sp_rec}")
            self.conn.execute(f"RELEASE SAVEPOINT {sp_rec}")

    def _execute_due_event_body(
        self,
        ev: dict[str, Any],
        due_time: str,
        kind: str,
        p: dict[str, Any],
        *,
        notices_out: list[dict[str, Any]] | None = None,
    ) -> None:
        if kind == "schedule":
            pid = p["person_id"]
            person = self.conn.execute(
                "SELECT status, ship_id, is_player, override_until FROM people WHERE id = ?",
                (pid,),
            ).fetchone()
            if person is None or person["status"] != "alive" or person["ship_id"] is not None or person["is_player"]:
                return
            if person["override_until"] and due_time >= person["override_until"]:
                self.log.append(
                    sim_time=due_time,
                    event_type="person_override_cleared",
                    actor_id="system",
                    visibility="system",
                    payload={"person_id": pid},
                )
            loc, act = scheduled_location_at(self.conn, pid, due_time)
            self.log.append(
                sim_time=due_time,
                event_type="person_moved",
                actor_id=pid,
                location_id=loc,
                visibility="system",
                payload={"person_id": pid, "to_place_id": loc, "activity": act},
            )
            self._schedule_next_npc_move(pid, due_time)
            return

        if deeds.due(self, kind, due_time, p, notices_out):
            return

        if kind == "ship_carrier_depart":
            handle_carrier_depart(self.conn, self.log, due_time=due_time, payload=p)
            return

        if kind == "ship_carrier_arrive":
            handle_carrier_arrive(self.conn, self.log, due_time=due_time, payload=p)
            return

        if kind == "ship_voyage_depart":
            handle_voyage_depart(self.conn, self.log, due_time=due_time, payload=p)
            return

        if kind == "ship_independent_depart":
            handle_independent_depart(self.conn, self.log, due_time=due_time, payload=p)
            return

        if kind == "ship_independent_arrive":
            handle_independent_arrive(self.conn, self.log, due_time=due_time, payload=p)
            return

        if kind == "contract_expiry":
            handle_contract_expiry(self.conn, self.log, due_time=due_time, contract_id=p["contract_id"])
            return

        if kind == "loan_due":
            handle_loan_due(self.conn, self.log, due_time=due_time, payload=p)
            return

        if kind == "estate_release":
            handle_estate_release(self.conn, self.log, due_time=due_time, payload=p)
            return

        if kind == "voyage_outcome":
            handle_voyage_outcome(self.conn, self.log, due_time=due_time, payload=p)
            return

        if kind == "situation_pressure":
            fire_situation_pressure(
                self.conn,
                self.log,
                sim_time=due_time,
                situation_id=p["situation_id"],
                pressure_index=int(p["pressure_index"]),
            )
            return

        if kind == "situation_npc_action":
            fire_situation_npc_action(
                self.conn,
                self.log,
                sim_time=due_time,
                situation_id=p["situation_id"],
                action_index=int(p["action_index"]),
            )
            return

        if kind == "situation_visit_start":
            fire_situation_visit(self.conn, self.log, sim_time=due_time, payload=p, is_end=False)
            return

        if kind == "situation_visit_end":
            fire_situation_visit(self.conn, self.log, sim_time=due_time, payload=p, is_end=True)
            return

        if kind == "appointment_visit_start":
            improvise.fire_appointment_visit(
                self.conn, self.log, sim_time=due_time, payload=p, is_end=False, notices_out=notices_out
            )
            return

        if kind == "appointment_visit_end":
            improvise.fire_appointment_visit(
                self.conn, self.log, sim_time=due_time, payload=p, is_end=True, notices_out=notices_out
            )
            return

        if kind == "public_record_update":
            from methuselah.records import fire_public_record_update
            fire_public_record_update(self.conn, self.log, due_time=due_time, payload=p, notices_out=notices_out)
            return

        if kind == "situation_trace":
            before_seq = self.log.last_seq()
            fire_situation_trace(
                self.conn,
                self.log,
                sim_time=due_time,
                situation_id=p["situation_id"],
                trace_index=int(p["trace_index"]),
            )
            player = self._player_row()
            if player["status"] == "alive" and player["ship_id"] is None:
                new_traces = self.conn.execute(
                    """
                    SELECT payload_json, location_id FROM events
                    WHERE seq > ? AND event_type = 'trace_added'
                    ORDER BY seq ASC
                    """,
                    (before_seq,),
                ).fetchall()
                for tr_ev in new_traces:
                    tp = json.loads(tr_ev["payload_json"])
                    if tp.get("visibility", "public") != "public":
                        continue
                    tr_place = tp.get("place_id") or tr_ev["location_id"]
                    if tr_place != player["location_id"]:
                        continue
                    summary_text = str(tp.get("summary") or tp.get("title") or "").strip()
                    if not summary_text:
                        continue
                    self.log.append(
                        sim_time=due_time,
                        event_type="notice_observed",
                        actor_id=player["id"],
                        location_id=tr_place,
                        visibility="public",
                        payload={
                            "place_id": tr_place,
                            "title": tp.get("title") or "",
                            "text": summary_text,
                        },
                    )
                    rfid = tp.get("reveals_fact_id")
                    if rfid:
                        self._mark_lead_pointed(f"fact:{rfid}", sim_time=due_time)
                    if notices_out is not None:
                        notices_out.append(
                            {"time": due_time, "place": tr_place, "text": summary_text}
                        )
            return

        if kind == "situation_default":
            trigger_default_outcome(
                self.conn,
                self.log,
                sim_time=due_time,
                situation_id=p["situation_id"],
            )
            return

        if kind == "job_expire":
            handle_due_event_job_expire(
                self.conn,
                self.log,
                job_id=p["job_id"],
                due_time=due_time,
                player_id=self._player_id(),
                player_location=self._player_row()["location_id"],
                notices_out=notices_out,
            )
            return

        if kind == "bunk_night_tick":
            handle_due_event_bunk_night_tick(
                self.conn,
                self.log,
                person_id=p["person_id"],
                due_time=due_time,
                player_id=self._player_id(),
                notices_out=notices_out,
            )
            return

        if kind == "living_costs_tick":
            handle_due_event_living_costs_tick(
                self.conn,
                self.log,
                person_id=p["person_id"],
                due_time=due_time,
                player_id=self._player_id(),
                notices_out=notices_out,
                days_span=int(p.get("days_span", 1) or 1),
            )
            return

        if kind == "employer_revenue_tick":
            handle_employer_revenue_tick(
                self.conn,
                self.log,
                due_time=due_time,
            )
            return

        if kind == "salvage_post_return_grant":
            from methuselah import salvage as salvage_mod

            salvage_mod.handle_due_event_salvage_post_return_grant(
                self.conn,
                self.log,
                payload=p,
                sim_time=due_time,
            )
            return

        if kind == "job_shift_complete":
            complete_shift(
                self.conn,
                self.log,
                job_id=p["job_id"],
                person_id=p["person_id"],
                sim_time=due_time,
            )
            return

        if kind == "scheduled_effects":
            fire_scheduled_effects(
                self.conn,
                self.log,
                sim_time=due_time,
                payload=p,
            )
            return

        if kind == "thread_drift":
            fire_thread_drift(
                self.conn,
                self.log,
                request_id=str(p["request_id"]),
                due_time=due_time,
            )
            return

        if kind == "life_tick":
            fire_life_tick(
                self.conn,
                self.log,
                tick_index=int(p.get("tick_index", 1) or 1),
                due_time=due_time,
            )
            return

    def _advance_to(
        self,
        target_time: str,
        *,
        through: bool = False,
        reason: str = "wait",
        stop_on_notices: bool = True,
        actor_id: str | None = None,
        expected_place: str | None = None,
        deadline: str | None = None,
        on_complete: Callable[[str], None] | None = None,
    ) -> dict[str, Any]:
        """Delegate all time advancement to the single `spend_time` path in `time_flow.py`."""
        return spend_time(
            self.conn,
            self.log,
            target_time,
            process_due_event=lambda ev, notices: self._process_due_event(ev, notices_out=notices),
            through=through,
            reason=reason,
            stop_on_notices=stop_on_notices,
            actor_id=actor_id,
            expected_place=expected_place,
            deadline=deadline,
            on_complete=on_complete,
        )

    # ---------- Commands ----------

    def load(self) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            return {
                "seed": int(get_meta(self.conn, "seed", "0") or "0"),
                "clock": get_meta(self.conn, "clock_mode"),
                "time": self._current_time(),
                "game_minute": self._game_minute(),
                "player": player["id"],
                "player_name": player["name"],
                "place": player["location_id"],
                "money": account_balance(self.conn, player["id"]),
                "recap": build_recap(self.conn, player["id"]),
            }

    def recap(self, *, since_time: str | None = None) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            return build_recap(self.conn, self._player_id(), since_time=since_time)

    def help_info(self) -> dict[str, Any]:
        """Plain-language player help with zero spoilers."""
        return {
            "summary": "You can look around, walk to nearby places, talk to people, take jobs, trade scrip, make promises, check your records, or try your own ideas.",
            "commands": [
                {"command": "status", "description": "See time, place, scrip, bunk nights, jobs, promises, debts, and what is due next."},
                {"command": "recap", "description": "Catch up in plain sentences on what changed, what you were doing, promises, and money."},
                {"command": "next / what can I do", "description": "See your status along with three plain things you can try right now."},
                {"command": "scene", "description": "See the full current scene: place, exits, people present, offers, promises, contracts, recent events, and actions."},
                {"command": "look", "description": "See where you are, who is here, open hours, and walking times."},
                {"command": "people", "description": "See who is here or who you know on Ceres."},
                {"command": "move <place>", "description": "Walk to a neighboring place by name or ID."},
                {"command": "wait <duration>", "description": "Let time pass (for example 30m, 4h, 2d, 12w). Add --through to pass pauses."},
                {"command": "talk <person> --topic <text>", "description": "Ask someone present about a topic in your own words."},
                {"command": "tell <person> --fact <id>", "description": "Share a fact you know with someone present (creates a proposal)."},
                {"command": "act [action]", "description": "List actions you can take here now, or propose one by ID or plain words."},
                {"command": "attempt --text <text> --acts <json>", "description": "Propose an improvised action from ordinary acts: pay, give, tell, walk, ask, take, steal, leave, spend_time, change_trust, damage, repair, hurt, or die."},
                {"command": "pay <person> <amount> --for <reason>", "description": "Propose paying scrip to someone."},
                {"command": "job list|take|work|quit", "description": "Inspect, accept, work, or leave jobs."},
                {"command": "course list|enroll|drill|exam", "description": "Inspect courses, enroll for a fee, run suit drills, and sit certification exams."},
                {"command": "skills / masters", "description": "Review your standing, certificates, references, and recognized masters on Ceres."},
                {"command": "apprentice list|ask|take|train|end", "description": "Train under a master, take an apprentice, or run a training session."},
                {"command": "contract show|offer|sign", "description": "Inspect, offer, or sign contracts."},
                {"command": "promise list|add|keep|break", "description": "Track commitments you have made."},
                {"command": "heir name <person>", "description": "Declare your heir (takes legal effect at the civic registry or port office)."},
                {"command": "confirm <id> / decline <id>", "description": "Approve or drop a pending proposal."},
                {"command": "history / why <fact> / ledger", "description": "Review what happened, how you learned a fact, and your accounts."},
                {"command": "unseal", "description": "Propose permanently unsealing a sealed campaign save (for post-campaign inspection)."},
                {"command": "backup <dest>", "description": "Make a safe SQLite backup copy of this save file."},
            ],
            "can_attempt": improvise.PLAIN_ATTEMPT_GUIDE,
        }

    def scene(self) -> dict[str, Any]:
        """Return the narrator's single player-safe view of the current scene."""
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            result, trace_fact_ids = view_scene(
                self.conn,
                player,
                self._current_time(),
                self._game_minute(),
            )
            for fid in trace_fact_ids:
                self._mark_lead_pointed(f"fact:{fid}")
            record_noticed_requests(
                self.conn,
                self.log,
                player_id=player["id"],
                place_id=player["location_id"],
                sim_time=self._current_time(),
                noticed_list=result.get("noticed") or [],
            )
            bk = bunk_status_for_person(self.conn, player)
            if bk.get("place_id") and bk["place_id"] == player["location_id"]:
                n_left = int(bk["nights_left"])
                n_word = "night" if n_left == 1 else "nights"
                lock_txt = " (locked until paid)" if bk.get("locked") else ""
                result["your_bunk"] = {
                    "unit": bk["unit"],
                    "place_id": bk["place_id"],
                    "place_name": bk["place_name"],
                    "nights_left": n_left,
                    "nightly_rate": bk["nightly_rate"],
                    "locked": bk["locked"],
                    "summary": f"Your bunk is {bk['unit']} here ({n_left} paid {n_word} left{lock_txt}).",
                }
            return result

    def look(self, *, target: str | None = None, storyteller: bool = False) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            require_unsealed_for_storyteller(self.conn, storyteller=storyteller)
            self._sync_real_clock_if_needed()
            player = self._player_row()
            result, trace_fact_ids = view_look(
                self.conn,
                player["id"],
                player["location_id"],
                self._current_time(),
                self._game_minute(),
                storyteller=storyteller,
            )
            for fid in trace_fact_ids:
                self._mark_lead_pointed(f"fact:{fid}")
            record_noticed_requests(
                self.conn,
                self.log,
                player_id=player["id"],
                place_id=player["location_id"],
                sim_time=self._current_time(),
                noticed_list=result.get("noticed") or [],
            )
            bk = bunk_status_for_person(self.conn, player)
            if bk.get("place_id") and bk["place_id"] == player["location_id"]:
                n_left = int(bk["nights_left"])
                n_word = "night" if n_left == 1 else "nights"
                lock_txt = " (locked until paid)" if bk.get("locked") else ""
                result["your_bunk"] = {
                    "unit": bk["unit"],
                    "place_id": bk["place_id"],
                    "place_name": bk["place_name"],
                    "nights_left": n_left,
                    "nightly_rate": bk["nightly_rate"],
                    "locked": bk["locked"],
                    "summary": f"Your bunk is {bk['unit']} here ({n_left} paid {n_word} left{lock_txt}).",
                }
            return result

    def people(self, *, show_all: bool = False, storyteller: bool = False) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            require_unsealed_for_storyteller(self.conn, storyteller=storyteller)
            self._sync_real_clock_if_needed()
            player = self._player_row()
            return view_people(
                self.conn,
                player["id"],
                player["location_id"],
                self._current_time(),
                show_all=show_all,
                storyteller=storyteller,
            )

    def _execute_move_in_tx(self, destination_query: str, *, reason_prefix: str = "move", uninvited: bool = False) -> dict[str, Any]:
        """Single shared movement path used by `move`, improvised `walk`, and following or sneaking (`uninvited`)."""
        player = self._player_row()
        if player["status"] != "alive":
            raise RefusalError("Cannot move while deceased")
        if player["ship_id"] is not None:
            raise RefusalError("Cannot walk away while aboard an underway ship")
        from methuselah.salvage import active_salvage_run
        if active_salvage_run(self.conn, str(player["id"])) is not None:
            raise RefusalError("You are out on an active salvage wreck aboard Second Thought; use `salvage return` to head back to Ceres.")

        dest = self._resolve_place(destination_query)
        if dest["id"] == player["location_id"]:
            raise RefusalError(f"You are already at {dest['name']}")
        if not uninvited:
            deeds.check_door(self.conn, str(player["id"]), dest, self._current_time())

        from methuselah.navigation import find_route_plan
        route_plan = find_route_plan(
            self.conn,
            str(player["location_id"]),
            str(dest["id"]),
            at_time=self._current_time(),
            check_open=not uninvited,
        )
        minutes = int(route_plan["total_minutes"])
        arrival_time = str(route_plan["arrival_time"])

        # Continuous attendance: leaving the workplace ends any active station shift at departure
        # (paying partial hourly wages where the job allows it and recording the boss's reaction;
        # rolled back automatically if a pending decision gate blocks the move during `_advance_to`).
        left_shift_details: list[dict[str, Any]] = []
        person_leaves_workplace(
            self.conn,
            self.log,
            person_id=player["id"],
            new_place_id=dest["id"],
            sim_time=self._current_time(),
            details_out=left_shift_details,
        )

        # Advance clock through travel time via the single time gateway (never bypasses pending decisions)
        adv = spend_player_hours(
            self,
            activity="move",
            target_time=arrival_time,
            check_body=False,
            through=False,
            stop_on_notices=False,
            reason=f"{reason_prefix}:{dest['id']}",
            actor_id=player["id"],
            expected_place=player["location_id"],
        )
        if adv.get("stopped_for_decision"):
            raise RefusalError(adv.get("stop_reason") or "A pending decision must be resolved first")
        if not adv.get("recheck_ok", True):
            raise RefusalError(adv.get("recheck_reason") or "Cannot complete move")
        now = adv["time"]
        open_ok_after, open_reason_after = is_place_open(dest, now)
        if not open_ok_after and not uninvited:
            raise RefusalError(open_reason_after)

        self.log.append(
            sim_time=now,
            event_type="person_moved",
            actor_id=player["id"],
            location_id=dest["id"],
            visibility="public",
            payload={
                "person_id": player["id"],
                "from_place_id": player["location_id"],
                "to_place_id": dest["id"],
                "minutes": minutes,
                "route": route_plan["route_ids"],
                "activity": "arrived",
            },
        )
        out_move: dict[str, Any] = {
            "place": dest["id"],
            "name": dest["name"],
            "minutes": minutes,
            "hops": len(route_plan["hops"]),
            "route": route_plan["route_names"],
            "summary": route_plan["summary"],
            "time": self._current_time(),
            "game_minute": self._game_minute(),
        }
        if left_shift_details:
            out_move["shift_left_early"] = project_output_for_viewer(
                self.conn, player["id"], left_shift_details, storyteller=False
            )
        friend_visit = maybe_friend_comes_to_find_player(
            self.conn,
            self.log,
            player_id=player["id"],
            place_id=dest["id"],
            sim_time=self._current_time(),
        )
        if friend_visit is not None:
            out_move["friend_visit"] = {
                "person": friend_visit["name"],
                "place": friend_visit["place"],
                "note": f"{friend_visit['name']} spots you at {friend_visit['place']} and walks over to check in.",
            }
        return out_move

    def _spend_station_hours_fn(self, activity: str) -> Callable[..., dict[str, Any]]:
        """Return an `advance_fn` callback routed strictly through `spend_player_hours`."""
        def _adv(
            target_time: str,
            *,
            through: bool = False,
            stop_on_notices: bool = False,
            reason: str = "",
            actor_id: str | None = None,
            expected_place: str | None = None,
            deadline: str | None = None,
            on_complete: Callable[[str], None] | None = None,
        ) -> dict[str, Any]:
            return spend_player_hours(
                self,
                activity=activity,
                target_time=target_time,
                check_body=True,
                through=through,
                stop_on_notices=stop_on_notices,
                reason=reason or activity,
                actor_id=actor_id,
                expected_place=expected_place,
                deadline=deadline,
                on_complete=on_complete,
            )

        return _adv

    def move(self, destination_query: str) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            assert_on_station_for_action(self.conn, self._player_id(), action_label="move around Ceres")
            out = self._execute_move_in_tx(destination_query, reason_prefix="move")
            self._update_real_clock_anchor()
            return out

    def commitments(
        self,
        *,
        for_move: str | None = None,
        for_wait: str | None = None,
    ) -> dict[str, Any]:
        """Read-only player-safe inspection of active commitments and any put at risk by a move or wait."""
        self._sync_real_clock_for_read()
        with self._read_tx():
            self._ensure_loaded()
            player = self._player_row()
            pid = str(player["id"])
            now = self._current_time()
            active = active_commitments_summary(self.conn, pid, now)
            at_risk: list[dict[str, Any]] = []
            if for_move:
                try:
                    dest = self._resolve_place(for_move)
                except RefusalError:
                    dest = None
                if dest is not None and dest["id"] != player["location_id"]:
                    route = self.conn.execute(
                        "SELECT travel_minutes FROM routes WHERE from_place_id = ? AND to_place_id = ?",
                        (player["location_id"], dest["id"]),
                    ).fetchone()
                    if route is not None:
                        arr_time = add_duration(now, minutes=int(route["travel_minutes"]))
                        at_risk = commitments_at_risk(
                            self.conn,
                            pid,
                            sim_time=now,
                            action_kind="move",
                            target_place_id=str(dest["id"]),
                            target_time=arr_time,
                        )
            elif for_wait:
                try:
                    secs = parse_duration_seconds(for_wait, now_iso=now)
                except ValueError:
                    secs = 0
                if secs > 0:
                    target_time = add_duration(now, seconds=secs)
                    at_risk = commitments_at_risk(
                        self.conn,
                        pid,
                        sim_time=now,
                        action_kind="wait",
                        target_time=target_time,
                    )
            out = {
                "time": now,
                "active": active,
                "at_risk": at_risk,
            }
            return project_output_for_viewer(self.conn, pid, out, storyteller=False)

    def wait(self, duration_spec: str, *, through: bool = False) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            start_ts = self._current_time()
            try:
                seconds = parse_duration_seconds(duration_spec, now_iso=start_ts)
            except ValueError as exc:
                raise RefusalError(str(exc)) from exc
            if seconds <= 0:
                raise RefusalError("Wait duration must be positive")
            target = add_duration(start_ts, seconds=seconds)
            before_seq = self.log.last_seq()
            res = self._advance_to(target, through=through, reason=f"wait:{duration_spec}")
            if not res.get("stopped_for_decision"):
                player_now = self._player_row()
                if player_now["status"] == "alive" and player_now["ship_id"] is None:
                    learned_moment = skills_mod.maybe_ambient_learned_moment(
                        self.conn,
                        self.log,
                        player_id=player_now["id"],
                        place_id=player_now["location_id"],
                        sim_time=self._current_time(),
                        waited_seconds=seconds,
                    )
                    if learned_moment is not None:
                        res.setdefault("notices", []).append(learned_moment)
                    friend_visit = maybe_friend_comes_to_find_player(
                        self.conn,
                        self.log,
                        player_id=player_now["id"],
                        place_id=player_now["location_id"],
                        sim_time=self._current_time(),
                    )
                    if friend_visit is not None:
                        note_txt = f"{friend_visit['name']} spots you at {friend_visit['place']} and walks over to check in."
                        res.setdefault("notices", []).append(
                            {"time": self._current_time(), "place": player_now["location_id"], "text": note_txt}
                        )
                        res["friend_visit"] = {
                            "person": friend_visit["name"],
                            "place": friend_visit["place"],
                            "note": note_txt,
                        }
            # Summarize any daily living costs quietly charged during this wait (without interrupting waits).
            pid_now = self._player_id()
            lc_rows = self.conn.execute(
                """
                SELECT sim_time, payload_json FROM events
                WHERE seq > ? AND event_type = 'ledger_posted' AND actor_id = ?
                ORDER BY seq ASC
                """,
                (before_seq, pid_now),
            ).fetchall()
            lc_items: list[dict[str, Any]] = []
            lc_total = 0
            for lr in lc_rows:
                try:
                    lp = json.loads(lr["payload_json"])
                except (ValueError, TypeError):
                    continue
                if lp.get("entry_type") != "living_costs":
                    continue
                amt = 0
                for ln in lp.get("lines") or []:
                    if str(ln.get("account_id") or "") == pid_now and int(ln.get("delta") or 0) < 0:
                        amt += -int(ln["delta"])
                if amt > 0:
                    lc_total += amt
                    lc_items.append({
                        "time": str(lr["sim_time"]),
                        "amount": amt,
                        "description": str(lp.get("description") or f"Daily living costs ({amt} scrip)"),
                    })
            if lc_items:
                res["living_costs_taken"] = lc_items
                if len(lc_items) == 1:
                    desc = lc_items[0]["description"]
                    amt = lc_items[0]["amount"]
                    meal_note = "; meals covered rations" if "rations" not in desc.lower() else ""
                    res["living_costs_summary"] = f"Overnight living costs: {amt} scrip ({desc}{meal_note})."
                else:
                    res["living_costs_summary"] = (
                        f"Daily living costs over {len(lc_items)} days: {lc_total} scrip total."
                    )
            if res.get("events_processed", 0) > 0:
                changes = world_changes_since(self.conn, self._player_id(), start_ts, since_seq=before_seq)
                if changes:
                    res["world_changes"] = changes
            self._update_real_clock_anchor()
            return res

    def _departed_people_after_clock(
        self,
        *,
        player_id: str,
        place_id: str,
        present_before: dict[str, sqlite3.Row],
        after_time: str,
        speaker_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Return viewer-safe entries for anyone present before who left this room during the exchange."""
        present_after = {
            str(r["id"])
            for r, _, _ in people_at_place(self.conn, place_id, after_time, exclude_id=player_id)
        }
        met_ids = met_person_ids(self.conn, player_id)
        departed: list[dict[str, Any]] = []
        for pid in sorted(present_before.keys()):
            if pid in present_after:
                continue
            prow = self.conn.execute("SELECT * FROM people WHERE id = ?", (pid,)).fetchone()
            if prow is None or prow["status"] != "alive":
                continue
            label = (
                str(prow["name"])
                if pid in met_ids
                else str(prow["opaque_ref"] or prow["appearance"] or "someone")
            )
            entry: dict[str, Any] = {
                "person": label,
                "ref": prow["opaque_ref"],
                "note": (
                    "excused themselves and headed off"
                    if speaker_id and pid == speaker_id
                    else "left the room"
                ),
            }
            if speaker_id and pid == speaker_id:
                entry["was_speaker"] = True
            departed.append(entry)
        return departed

    def talk(
        self,
        person_query: str,
        *,
        topic: str = "",
        act: str | None = None,
        subject: str = "",
        storyteller: bool = False,
    ) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            require_unsealed_for_storyteller(self.conn, storyteller=storyteller)
            self._sync_real_clock_if_needed()
            player = self._player_row()
            npc = self._resolve_person(person_query, prefer_here=True)
            start_time = self._current_time()
            present_before = {
                str(r["id"]): r
                for r, _, _ in people_at_place(
                    self.conn, player["location_id"], start_time, exclude_id=player["id"]
                )
            }
            before_talk_seq = self.log.last_seq()
            known_before_talk = {
                str(r["fact_id"])
                for r in self.conn.execute(
                    "SELECT DISTINCT fact_id FROM knowledge_claims WHERE person_id = ?",
                    (player["id"],),
                ).fetchall()
            }
            cold = deeds.cold_shoulder(self.conn, self.log, npc=npc, player_id=str(player["id"]), now=start_time) if str(npc["id"]) in present_before else None
            if cold is not None:
                spend_player_hours(self, activity="talk", target_time=add_duration(start_time, minutes=1), check_body=False, allow_aboard_ship=True,
                                   allow_on_salvage=True, reason=f"talk:{npc['id']}")
                return project_output_for_viewer(
                    self.conn, str(player["id"]),
                    {"person": {"ref": str(npc["opaque_ref"])}, "outcome": "cold", "topic": topic, "cold": cold, "topics": [], "time": self._current_time(),
                     "minutes_spent": 1},
                    storyteller=False,
                )
            heard_say = deeds.remark(self.conn, self.log, npc=npc, player_id=str(player["id"]), now=start_time) if str(npc["id"]) in present_before else None
            resp = execute_talk(
                self.conn,
                self.log,
                player_row=player,
                npc=npc,
                sim_time=start_time,
                topic=topic or subject,
                act=act,
                subject=subject,
                storyteller=storyteller,
                mark_person_met=self._mark_person_met,
                mark_lead_pointed=self._mark_lead_pointed,
            )
            if heard_say:
                resp["remark"] = project_output_for_viewer(self.conn, str(player["id"]), {"says": heard_say}, storyteller=False)["says"]
            from methuselah.records import contradiction_talk_context, on_fact_shown, on_talk_about_known_facts
            told_fids = [
                str(json.loads(r["payload_json"]).get("fact_id") or "")
                for r in self.conn.execute(
                    "SELECT payload_json FROM events WHERE seq > ? AND event_type = 'dialogue_told'",
                    (before_talk_seq,),
                ).fetchall()
            ]
            told_fids = [f for f in told_fids if f]
            rec_reacts: list[dict[str, Any]] = []
            if told_fids:
                rec_reacts.extend(
                    on_fact_shown(
                        self.conn,
                        self.log,
                        player_id=str(player["id"]),
                        recipient_id=str(npc["id"]),
                        fact_ids=told_fids,
                        sim_time=start_time,
                        place_id=str(player["location_id"]),
                    )
                )
            if not rec_reacts and str(act or "").strip().lower() != "say_goodbye":
                rec_reacts.extend(
                    on_talk_about_known_facts(
                        self.conn,
                        self.log,
                        player_id=str(player["id"]),
                        recipient_id=str(npc["id"]),
                        topic=topic or subject,
                        sim_time=start_time,
                        place_id=str(player["location_id"]),
                        known_before=known_before_talk,
                    )
                )
            if rec_reacts:
                resp["record_reactions"] = rec_reacts
                # When a resident takes concrete action on the public record right now, surface it directly!
                # If talk already returned a spoken disclosure (`shared`), keep it alongside the reaction
                # so spoken text always matches every shared note.
                react_entry = {"says": " ".join(r["summary"] for r in rec_reacts), "reveals": None}
                if resp.get("shared") and resp.get("topics"):
                    resp["topics"] = list(resp["topics"]) + [react_entry]
                else:
                    resp["topics"] = [react_entry]
                resp["outcome"] = "answered"
            contra = contradiction_talk_context(
                self.conn,
                npc_id=str(npc["id"]),
                topic=topic or subject,
                player_id=str(player["id"]),
            )
            if not rec_reacts and contra is not None and contra.get("suppress_stale_cards"):
                resp["contradiction_update"] = contra
                if contra.get("already_stated") or not contra.get("says"):
                    # Suppress stale pre-contradiction cards without repeating the same speech verbatim
                    resp["topics"] = [
                        t for t in (resp.get("topics") or [])
                        if not any(
                            phrase in str(t.get("says") or "").lower()
                            for phrase in ("honest ship", "tight margins", "inspected clean", "prospectus", "addendum for", "drift")
                        )
                    ]
                    if not resp["topics"] and resp.get("outcome") == "answered":
                        resp["outcome"] = "repeated"
                elif resp.get("outcome") in ("answered", "repeated", "no_answer", "told"):
                    resp["topics"] = [{"says": contra["says"], "reveals": None}]
                    resp["outcome"] = "answered"
                    ckey = str(contra.get("contra_key") or "").strip()
                    if ckey:
                        self.log.append(
                            sim_time=start_time,
                            event_type="dialogue_talked",
                            actor_id=str(player["id"]),
                            location_id=str(player["location_id"]),
                            visibility="system",
                            payload={
                                "person_id": str(npc["id"]),
                                "topic": "",
                                "delivered_topics": [ckey],
                            },
                        )
            heir_reply = improvise.heir_talk_reaction(
                self, player_id=player["id"], npc_id=npc["id"], topic=topic, now=start_time
            )
            if heir_reply is not None:
                entry = {"says": heir_reply["says"]} if not storyteller else heir_reply
                resp.setdefault("topics", []).insert(0, entry)
            from methuselah.appointments import missed_appointment_talk_reaction
            missed_reply = missed_appointment_talk_reaction(
                self.conn, self.log, player_id=str(player["id"]), npc_id=str(npc["id"]), sim_time=start_time
            )
            if missed_reply is not None:
                resp.setdefault("topics", []).insert(0, missed_reply)
                resp["missed_appointment"] = missed_reply

            place_row = self.conn.execute("SELECT * FROM places WHERE id = ?", (player["location_id"],)).fetchone()
            if str(npc["id"]) in present_before and str(act or "").strip().lower() not in ("threaten", "insult"):
                resp.update(project_output_for_viewer(
                    self.conn, str(player["id"]),
                    company.after_talk(self.conn, self.log, npc=npc, player_id=str(player["id"]), place=place_row, resp=resp, topic=topic or subject, now=start_time),
                    storyteller=False,
                ))

            # Fifteenth Part 5: Talk takes time (1m ordinary exchange; 3m for a longer story / quiet sit / comfort)
            norm_act_s = re.sub(r"[\s-]+", "_", str(act or "").strip().lower())
            utterance_len = len((topic or subject or "").strip())
            talk_minutes = 3 if (norm_act_s in ("sit_quietly", "comfort") or utterance_len >= 120) else 1
            adv = spend_player_hours(
                self,
                activity="talk",
                target_time=add_duration(start_time, minutes=talk_minutes),
                check_body=False,
                allow_aboard_ship=True,
                allow_on_salvage=True,
                through=False,
                stop_on_notices=False,
                reason=f"talk:{npc['id']}",
            )
            after_time = self._current_time()
            actual_minutes = max(0, seconds_between(start_time, after_time) // 60)
            resp["minutes_spent"] = actual_minutes
            resp["time"] = after_time
            departed = self._departed_people_after_clock(
                player_id=player["id"],
                place_id=player["location_id"],
                present_before=present_before,
                after_time=after_time,
                speaker_id=str(npc["id"]),
            )
            if departed:
                resp["departed"] = departed
            if adv.get("notices"):
                resp["notices"] = adv["notices"]
            if isinstance(resp.get("direction"), dict) and isinstance(resp["direction"].get("next_step"), dict):
                from methuselah.navigation import enrich_next_step_door
                resp["direction"]["next_step"] = enrich_next_step_door(
                    self.conn,
                    from_place_id=str(player["location_id"]),
                    next_step=resp["direction"]["next_step"],
                    at_time=after_time,
                )
            self._update_real_clock_anchor()
            return resp

    def record(
        self,
        *,
        with_person: str,
        text: str = "",
        player_said: str = "",
        npc_said: str = "",
        act: str = "",
        subject: str = "",
    ) -> dict[str, Any]:
        """Record a freeform transcript entry or both sides of a spoken exchange.

        Never changes money, facts, or contracts.
        """
        has_exchange = bool(player_said.strip() or npc_said.strip())
        if not has_exchange and not text.strip():
            raise RefusalError("Transcript text cannot be empty")
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            now = self._current_time()
            wp_low = (with_person or "").strip().lower()
            is_bystander = wp_low in ("bystander", "crowd", "passerby") or wp_low.startswith("bystander:")
            if is_bystander:
                target_pid = (
                    wp_low if wp_low.startswith("bystander:") else f"bystander:{player['location_id']}"
                )
                with_label = target_pid
                npc = None
            else:
                npc = self._resolve_person(with_person, prefer_here=True)
                target_pid = str(npc["id"])
                met_ids = met_person_ids(self.conn, player["id"])
                with_label = npc["id"] if npc["id"] in met_ids else (npc["opaque_ref"] or npc["id"])

            if has_exchange:
                if target_pid == player["id"]:
                    raise RefusalError("Cannot record an exchange with yourself")
                next_ex_num = int(get_meta(self.conn, "next_exchange_num", "1") or "1")
                ex_id = f"ex-{next_ex_num}"
                p_clean = " ".join(player_said.strip().split())[:400]
                n_clean = " ".join(npc_said.strip().split())[:600]
                s_clean = " ".join(subject.strip().split())[:200]
                self.log.append(
                    sim_time=now,
                    event_type="person_exchange_recorded",
                    actor_id=player["id"],
                    location_id=player["location_id"],
                    visibility="public",
                    payload={
                        "exchange_id": ex_id,
                        "player_id": player["id"],
                        "person_id": target_pid,
                        "player_said": encode_stored_detail(p_clean),
                        "npc_said": encode_stored_detail(n_clean),
                        "act": str(act or "").strip().lower()[:32],
                        "subject": encode_stored_detail(s_clean) if s_clean else "",
                        "place_id": player["location_id"],
                    },
                )
                self._update_real_clock_anchor()
                out: dict[str, Any] = {
                    "exchange_id": ex_id,
                    "with": with_label,
                    "player_said": p_clean,
                    "npc_said": n_clean,
                    "time": now,
                }
                if act:
                    out["act"] = str(act).strip().lower()
                if s_clean:
                    out["subject"] = s_clean
                return project_output_for_viewer(self.conn, player["id"], out, storyteller=False)

            if npc is None:
                raise RefusalError("Use --player-said / --npc-said when recording a bystander exchange")
            validate_live_interaction(self.conn, player, npc, sim_time=now, verb="record")
            ev = self.log.append(
                sim_time=now,
                event_type="transcript_recorded",
                actor_id=player["id"],
                location_id=player["location_id"],
                visibility="public",
                payload={"with_person_id": npc["id"], "text": text},
            )
            return {
                "seq": ev["seq"],
                "with": with_label,
                "text": text,
                "time": now,
            }

    # ---------- Proposal Creation & Confirm / Decline ----------

    def _create_proposal(
        self,
        *,
        action_type: str,
        summary: str,
        params: dict[str, Any],
        cost: dict[str, Any],
        improvised: bool = False,
        notice: str | None = None,
        irreversible: bool = False,
        free_short_undoable: bool = False,
        extra_fields: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        next_num = int(get_meta(self.conn, "next_proposal_num", "1") or "1")
        pid = f"prop-{next_num:04d}"
        now = self._current_time()
        player_id = self._player_id()
        self.log.append(
            sim_time=now,
            event_type="proposal_created",
            actor_id=player_id,
            location_id=self._player_row()["location_id"],
            visibility="private",
            payload={
                "proposal_id": pid,
                "action_type": action_type,
                "proposer_id": player_id,
                "summary": summary,
                "params": params,
                "improvised": improvised,
            },
        )
        out: dict[str, Any] = {
            "proposal_id": pid,
            "status": "pending",
            "action": action_type,
            "summary": summary,
            "cost": cost,
        }
        if improvised:
            out["improvised"] = True
        if notice:
            out["notice"] = notice
        if irreversible:
            out["irreversible"] = True
        if free_short_undoable:
            out["free_short_undoable"] = True
        if extra_fields:
            for k, v in extra_fields.items():
                if k not in out and v is not None:
                    out[k] = v
        return project_output_for_viewer(self.conn, player_id, out, storyteller=False)

    def propose_pay(
        self,
        recipient_query: str,
        amount: int,
        *,
        reason: str,
        product: str | None = None,
        nights: int | None = None,
    ) -> dict[str, Any]:
        if amount <= 0:
            raise RefusalError("Payment amount must be positive")
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            assert_on_station_for_action(self.conn, str(player["id"]), action_label="pay someone on Ceres")
            acc_id, _person, target_label, require_present = resolve_and_validate_payee(
                self.conn,
                recipient_query,
                player_row=player,
                sim_time=self._current_time(),
                at_confirm=False,
            )
            lodging_plan = resolve_lodging_purchase(
                self.conn,
                player_row=player,
                to_account=acc_id,
                amount=amount,
                reason=reason,
                product=product,
                nights=nights,
            )

            # Prevent money from vanishing into words (Marcus 280-scrip fix):
            # 1. Lodging reason aimed at a real lodging provider with a non-multiple of nightly rate -> refuse with right way.
            #    (Paying a non-provider without --product lodging / --nights falls through to the goodwill-only notice below.)
            if lodging_plan is None and re.search(r"\b(?:bunk|bunks|lodging|pod|pods|rent)\b", reason or "", re.IGNORECASE):
                from methuselah.lodging import lodging_provider_info

                lprov = lodging_provider_info(self.conn, acc_id, player_row=player)
                if lprov is not None:
                    rate = int(lprov["nightly_rate"])
                    raise RefusalError(
                        f"Bunk lodging costs {rate} scrip per night; pay an exact multiple of {rate} with --nights (e.g. {rate} for 1 night)."
                    )

            # 1b. Deck 1 bot-rental kiosk rentals & battery swaps (22/40/4 scrip) — check BEFORE course matcher
            # so paying Emeka 22 scrip for a 4h loader-bot shift is not mistaken for bot-operator-check enrollment.
            from methuselah.lodging import resolve_kiosk_purchase

            kiosk_plan = (
                resolve_kiosk_purchase(self.conn, to_account=acc_id, amount=amount, reason=reason)
                if lodging_plan is None
                else None
            )

            # 2. Course / certificate payment -> convert to real `course enroll` or refuse with the right command.
            reason_low = (reason or "").strip().lower()
            matched_course: dict[str, Any] | None = None
            if kiosk_plan is None:
                for cid, cdef in courses_mod.course_catalog(self.conn).items():
                    cname_low = str(cdef.get("name") or "").lower()
                    c_tokens = [
                        cid.replace("-", " "),
                        cname_low,
                    ]
                    if cid == "vacuum-safety-cert":
                        c_tokens.extend(["vacuum safety", "vacuum cert", "suit drill", "safety certificate"])
                    elif cid == "bot-operator-check":
                        c_tokens.extend(["bot operator", "loader-bot", "bot check"])
                    elif cid == "medical-fitness-stamp":
                        c_tokens.extend(["medical fitness", "medical stamp", "fitness stamp"])
                    elif cid == "piloting-ticket":
                        c_tokens.extend(["piloting ticket", "pilot ticket"])
                    if any(tok and tok in reason_low for tok in c_tokens):
                        matched_course = cdef
                        break
            if matched_course is not None:
                cid = str(matched_course["id"])
                c_price = int(matched_course["price"])
                c_loc = str(matched_course["location_id"])
                c_examiner = str(matched_course.get("examiner_id") or "")
                c_issuer = str(matched_course.get("issuer_account") or "")
                if acc_id in (c_examiner, c_issuer) and player["location_id"] == c_loc and amount == c_price:
                    # Convert directly into the real course enrollment proposal so confirming enrolls & starts drills!
                    course = courses_mod.validate_course_enroll(
                        self.conn, cid, person_row=player, sim_time=self._current_time()
                    )
                    return self._create_proposal(
                        action_type="course_enroll",
                        summary=f"Enroll in {course['name']} for {c_price} scrip",
                        params={"course_id": cid, "price": c_price},
                        cost={"money": c_price, "minutes": 0},
                    )
                if acc_id in (c_examiner, c_issuer):
                    raise RefusalError(
                        f"Do not use plain pay for {matched_course['name']} ({c_price} scrip); "
                        f"at {c_loc} use: course enroll {cid} (or course exam {cid} for a retake)."
                    )
                raise RefusalError(
                    f"{target_label} does not run {matched_course['name']}; "
                    f"enroll at {c_loc} for {c_price} scrip using: course enroll {cid}."
                )

            # 3. Apprenticeship / teaching / lessons payment -> refuse with exact `apprentice ask` command.
            if re.search(
                r"\b(?:apprentice|apprenticeship|lessons?|tuition|mentoring|coaching|shop\s+talk|bench\s+time)\b",
                reason_low,
            ):
                from methuselah.skills import RANK_ORDER, effective_skill_rank, skill_catalog

                taught_skills: list[str] = []
                if _person is not None:
                    now_ts = self._current_time()
                    for sk_row in self.conn.execute(
                        "SELECT skill_id FROM person_skills WHERE person_id = ? ORDER BY level DESC",
                        (_person["id"],),
                    ).fetchall():
                        rk = effective_skill_rank(self.conn, str(_person["id"]), str(sk_row["skill_id"]), now_ts)
                        if RANK_ORDER.get(rk, 0) >= RANK_ORDER["expert"]:
                            taught_skills.append(str(sk_row["skill_id"]))
                if taught_skills:
                    chosen_sk = taught_skills[0]
                    sk_cat = skill_catalog(self.conn)
                    for sid in taught_skills:
                        sname = str((sk_cat.get(sid) or {}).get("name") or sid).lower()
                        if sid in reason_low or sname in reason_low:
                            chosen_sk = sid
                            break
                    raise RefusalError(
                        f"Do not use plain pay for training with {target_label}; "
                        f"use: apprentice ask {target_label} --skill {chosen_sk} --fee {amount}."
                    )
                raise RefusalError(
                    f"{target_label} does not sell lessons or shop talk through plain payment; "
                    "check available teachers in scene or with `masters`."
                )

            # 4. Discovered ship fault repair payment -> refuse with exact repair path (strictly gated by player knowledge!)
            if re.search(r"\b(?:seal\s+repair|hull\s+repair|cargo\s+seal|repair\s+loan|fix\s+the\s+seal)\b", reason_low):
                from methuselah.improvise import _physical_fault_context

                for srow in self.conn.execute(
                    "SELECT id, name FROM ships WHERE status IN ('berthed', 'docked')"
                ).fetchall():
                    fctx = _physical_fault_context(self.conn, subj_id=str(srow["id"]), key="seal_leak_kpa_hr")
                    if fctx is None:
                        continue
                    disc_fid = fctx.get("discovery_fact_id")
                    if not disc_fid or not person_knows(self.conn, player["id"], str(disc_fid)):
                        continue
                    if acc_id == str(fctx.get("fitter_id") or ""):
                        raise RefusalError(
                            f"Do not use plain pay for the {srow['name']} seal repair; "
                            "use the repair action in `act` or `attempt` with a `repair` act."
                        )

            bal = account_balance(self.conn, player["id"])
            if bal < amount:
                raise RefusalError(f"Insufficient funds: have {bal} scrip, need {amount}")

            # 5. If this is neither lodging, kiosk rental/swap, nor a meal/drink from a food vendor, warn clearly that it buys only goodwill!
            is_food_purchase = _is_food_vendor(self.conn, acc_id) and bool(
                _MEAL_FOOD_RE.search(reason or "") or _DRINK_ONLY_RE.search(reason or "")
            )
            goodwill_notice: str | None = None
            if lodging_plan is None and kiosk_plan is None and not is_food_purchase:
                goodwill_notice = (
                    "Goodwill transfer only: this payment buys no course, lodging, lesson, repair, passage, "
                    "or engine service—only goodwill. Tell the player plainly before confirming."
                )

            pay_params: dict[str, Any] = {
                "to_account": acc_id,
                "amount": amount,
                "reason": reason,
                "require_present": require_present,
            }
            if product is not None:
                pay_params["product"] = product
            elif lodging_plan is not None:
                pay_params["product"] = "lodging"
            elif kiosk_plan is not None:
                pay_params["product"] = kiosk_plan["product"]
            if nights is not None:
                pay_params["nights"] = nights
            target_ref = person_ref_token(_person["id"]) if _person is not None else target_label
            return self._create_proposal(
                action_type="pay",
                summary=f"Pay {amount} scrip to {target_ref} for: {protect_player_text(reason)}",
                params=pay_params,
                cost={"money": amount, "minutes": 0},
                notice=goodwill_notice,
                extra_fields={"to": target_ref, "reason": protect_player_text(reason)},
            )

    def _validate_tell_live(
        self,
        player: sqlite3.Row,
        npc: sqlite3.Row | None,
        fact_id: str,
        *,
        sim_time: str,
    ) -> sqlite3.Row:
        """Shared live validator for `propose_tell` and `confirm(tell)`."""
        fact = player_visible_fact_lookup(self.conn, player["id"], fact_id)
        if fact is None or not person_knows(self.conn, player["id"], fact["id"]):
            raise RefusalError("Unknown fact")
        validate_live_interaction(self.conn, player, npc, sim_time=sim_time, verb="tell")
        return fact

    def propose_tell(self, person_query: str, *, fact_id: str, reveal_source: bool = False) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            assert_on_station_for_action(self.conn, str(player["id"]), action_label="disclose a fact on Ceres")
            # Pre-lookup visibility filter BEFORE checking fact details:
            # unknown ID and unlearned hidden ID produce the exact same refusal!
            fact = player_visible_fact_lookup(self.conn, player["id"], fact_id)
            if fact is None or not person_knows(self.conn, player["id"], fact["id"]):
                raise RefusalError("Unknown fact")
            npc = self._resolve_person(person_query, prefer_here=True)
            fact = self._validate_tell_live(player, npc, fact["id"], sim_time=self._current_time())
            real_fact_id = fact["id"]
            display_fact = fact["note"] if fact_id.strip().lower() == fact["note"].lower() else fact_id
            return self._create_proposal(
                action_type="tell",
                summary=f"Disclose {display_fact} to {person_ref_token(npc['id'])}",
                params={"to_person_id": npc["id"], "fact_id": real_fact_id, "reveal_source": reveal_source},
                cost={"money": 0, "minutes": 0},
            )

    def show_fact(self, fact_query: str, *, to_person: str) -> dict[str, Any]:
        """Show known fact(s) directly to someone present, moving public records when it is their business."""
        from methuselah.records import execute_show_fact
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            assert_on_station_for_action(self.conn, str(player["id"]), action_label="show a fact on Ceres")
            now = self._current_time()
            npc = self._resolve_person(to_person, prefer_here=True)
            out = execute_show_fact(
                self.conn,
                self.log,
                player_row=player,
                recipient_row=npc,
                fact_query=fact_query,
                sim_time=now,
            )
            spend_player_hours(
                self,
                activity="show",
                target_time=add_duration(now, minutes=2),
                check_body=False,
                allow_aboard_ship=True,
                allow_on_salvage=True,
                through=False,
                stop_on_notices=False,
                reason=f"show:{npc['id']}",
            )
            out["time"] = self._current_time()
            self._update_real_clock_anchor()
            return project_output_for_viewer(self.conn, player["id"], out, storyteller=False)

    def _validate_promise_add_live(
        self,
        player: sqlite3.Row,
        promisee: sqlite3.Row | None,
        *,
        text: str,
        due_at: str | None,
        sim_time: str,
    ) -> sqlite3.Row:
        """Shared live validator for `propose_promise_add` and `confirm(promise_add)`."""
        if not text.strip():
            raise RefusalError("Promise text cannot be empty")
        if promisee is None or promisee["status"] != "alive":
            raise RefusalError("Recipient is no longer available")
        if promisee["id"] == player["id"]:
            raise RefusalError("Cannot make a promise to yourself")
        if due_at is not None and due_at <= sim_time:
            raise RefusalError("Promise deadline has already passed")
        return promisee

    def propose_promise_add(self, *, to_person: str, text: str, due: str | None = None) -> dict[str, Any]:
        if not text.strip():
            raise RefusalError("Promise text cannot be empty")
        due_at = None
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            assert_on_station_for_action(self.conn, str(player["id"]), action_label="make a station promise")
            now = self._current_time()
            npc = self._resolve_person(to_person, prefer_here=True)
            if due:
                try:
                    due_at = add_duration_spec(now, due)
                except ValueError as exc:
                    raise RefusalError(str(exc)) from exc
            else:
                from methuselah.appointments import parse_promised_time
                due_at = parse_promised_time(text, now_iso=now)
            self._validate_promise_add_live(player, npc, text=text, due_at=due_at, sim_time=now)
            return self._create_proposal(
                action_type="promise_add",
                summary=f"Promise {person_ref_token(npc['id'])}: {protect_player_text(text)}",
                params={"to_person_id": npc["id"], "text": text, "due_at": due_at},
                cost={"money": 0, "minutes": 0},
            )

    def appointment_list(self) -> dict[str, Any]:
        """Return all open scheduled appointments in the exact words they were made in."""
        from methuselah.appointments import list_open_appointments
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            pid = self._player_id()
            appts = list_open_appointments(self.conn, pid)
            return project_output_for_viewer(
                self.conn, pid, {"appointments": appts, "time": self._current_time()}, storyteller=False
            )

    def appointment_go(self, appointment_id: str | None = None) -> dict[str, Any]:
        """Go straight to an upcoming appointment, arrive on time, and play it as a scene."""
        from methuselah.appointments import go_to_appointment
        with self._read_tx():
            self._ensure_loaded()
            assert_on_station_for_action(self.conn, self._player_id(), action_label="attend a station appointment")
        return go_to_appointment(self, appointment_id=appointment_id)

    def board(self, place_query: str | None = None, *, category: str | None = None) -> dict[str, Any]:
        """Read today's living noticeboard at the current place (or named place)."""
        from methuselah.boards import build_board_for_place
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            assert_on_station_for_action(self.conn, str(player["id"]), action_label="read Ceres station noticeboards")
            now = self._current_time()
            if place_query and place_query.strip():
                pl = self._resolve_place(place_query.strip())
                place_id = str(pl["id"])
            else:
                place_id = str(player["location_id"])
            out = build_board_for_place(self.conn, place_id=place_id, sim_time=now, category=category, compact=False)
            return project_output_for_viewer(self.conn, player["id"], out, storyteller=False)

    def claim_board_item(self, posting_id: str) -> dict[str, Any]:
        """Pick up / claim a live claimable item posted on the station boards when at its location."""
        from methuselah.boards import claim_board_item as _claim_board_item
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            assert_on_station_for_action(self.conn, str(player["id"]), action_label="claim a station board item")
            now = self._current_time()
            out = _claim_board_item(
                self.conn,
                self.log,
                player_row=player,
                posting_id=posting_id,
                sim_time=now,
            )
            self._update_real_clock_anchor()
            return project_output_for_viewer(self.conn, player["id"], out, storyteller=False)

    def passerby_meet(self, *, role: str = "", detail: str = "") -> dict[str, Any]:
        """Promote a lingering passer-by at the current place into a named resident with hours."""
        from methuselah.passersby import promote_passerby
        with self._read_tx():
            self._ensure_loaded()
            assert_on_station_for_action(self.conn, self._player_id(), action_label="meet a station passer-by")
        return promote_passerby(self, role=role, detail=detail)

    def resolve_promise(self, promise_id: str, *, status: str, note: str = "") -> dict[str, Any]:
        if status not in ("kept", "broken"):
            raise RefusalError(f"Invalid promise status: {status}")
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            assert_on_station_for_action(self.conn, self._player_id(), action_label="resolve a station promise")
            row = lookup_resolvable_promise(self.conn, self._player_id(), promise_id)
            if row["status"] != "open":
                raise RefusalError(f"Promise {promise_id} is already {row['status']}")
            now = self._current_time()
            improvise.close_appointment_promise(
                self.conn,
                self.log,
                sim_time=now,
                prom_id=promise_id,
                player_id=str(row["promiser_id"]),
                status=status,
                note=note,
                actor_id=self._player_id(),
                cancel_reason=f"promise_{status}",
            )
            if status == "kept":
                apply_kept_promise_trust(
                    self.conn,
                    self.log,
                    promise_id=promise_id,
                    promiser_id=str(row["promiser_id"]),
                    promisee_id=str(row["promisee_id"]),
                    created_seq=int(row["created_event_seq"]),
                    summary=str(row["summary"] or ""),
                    sim_time=now,
                )
            else:
                change_trust(
                    self.conn,
                    self.log,
                    sim_time=now,
                    npc_id=str(row["promisee_id"]),
                    target_id=str(row["promiser_id"]),
                    delta=-15,
                    note=f"Promise broken: {row['summary']}",
                    source="promise_broken",
                )
            return {"promise_id": promise_id, "status": status, "time": now}

    def promise_list(self, *, open_only: bool = False, storyteller: bool = False) -> dict[str, Any]:
        self._sync_real_clock_for_read()
        with self._read_tx():
            self._ensure_loaded()
            require_unsealed_for_storyteller(self.conn, storyteller=storyteller)
            vid = self._player_id()
            out = view_promises(
                self.conn,
                vid,
                open_only=open_only,
                storyteller=storyteller,
            )
            return project_output_for_viewer(self.conn, vid, out, storyteller=storyteller)

    def _resolve_job(
        self,
        query: str,
        *,
        status: str | None = None,
        holder_id: str | None = None,
    ) -> sqlite3.Row:
        q = query.strip()
        q_low = q.lower()
        sql = "SELECT * FROM jobs WHERE 1=1"
        params: list[Any] = []
        if status is not None:
            sql += " AND status = ?"
            params.append(status)
        if holder_id is not None:
            sql += " AND holder_id = ?"
            params.append(holder_id)
        sql += " ORDER BY id ASC"
        rows = self.conn.execute(sql, tuple(params)).fetchall()
        for r in rows:
            if r["id"] == q or r["id"].lower() == q_low:
                return r
        for r in rows:
            if r["title"].lower() == q_low:
                return r
        matches = [
            r
            for r in rows
            if q_low in r["id"].lower()
            or q_low in r["title"].lower()
            or q_low in (r["notes"] or "").lower()
        ]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            ids = ", ".join(m["id"] for m in matches[:4])
            raise RefusalError(f"Ambiguous job '{query}'; matches: {ids}")
        if status is not None:
            any_row = self.conn.execute("SELECT id, status FROM jobs WHERE id = ?", (q,)).fetchone()
            if any_row is not None:
                raise RefusalError(f"Job '{any_row['id']}' is not {status} (status: {any_row['status']})")
        raise RefusalError(f"Unknown job: {query}")

    def propose_job_take(self, job_id: str) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            assert_on_station_for_action(self.conn, str(player["id"]), action_label="take a Ceres job or berth")
            job = self._resolve_job(job_id, status="open")
            actual_id = job["id"]
            now = self._current_time()
            validate_job_take(self.conn, job, player_row=player, sim_time=now)
            notice = None
            if int(job["duration_hours"]) >= 2 and not self._has_seen_hint("job_commitment"):
                notice = (
                    f"Taking '{job['title']}' commits {job['duration_hours']} hours of work "
                    f"(pay: {job['pay']} scrip). Other residents and ship clocks will keep advancing meanwhile."
                )
                self._mark_hint_shown("job_commitment")
            return self._create_proposal(
                action_type="job_take",
                summary=f"Take job '{job['title']}' ({job['pay']} scrip, {job['duration_hours']}h)",
                params={"job_id": actual_id},
                cost={"money": 0, "minutes": int(job["duration_hours"]) * 60},
                notice=notice,
            )

    def job_quit(self, job_id: str | None = None) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            assert_on_station_for_action(self.conn, str(player["id"]), action_label="quit a Ceres job")
            if job_id:
                row = self._resolve_job(job_id, status="active", holder_id=player["id"])
            else:
                row = self.conn.execute(
                    "SELECT * FROM jobs WHERE holder_id = ? AND status = 'active' ORDER BY created_event_seq ASC LIMIT 1",
                    (player["id"],),
                ).fetchone()
            if row is None:
                raise RefusalError("You have no active job to quit")
            now = self._current_time()
            if row["job_kind"] == "shift":
                # Giving up a shift and walking out of the door are the same act, and are paid the same.
                left: list[dict[str, Any]] = []
                forfeit_unattended_shifts(self.conn, self.log, person_id=player["id"], new_place_id="", sim_time=now, details_out=left, reason="quit")
                return project_output_for_viewer(
                    self.conn, player["id"], {"job_id": row["id"], "status": "quit", "time": now, "shift_left_early": left}, storyteller=False)
            cancel_pending_by_prefix(
                self.conn, self.log, sim_time=now, prefix=f"job:{row['id']}:shift:", reason="job_quit"
            )
            if row["job_kind"] == "berth":
                release_ship_berth(
                    self.conn,
                    self.log,
                    sim_time=now,
                    job_id=row["id"],
                    person_id=player["id"],
                    reason="quit",
                    location_id=player["location_id"],
                )
            else:
                quit_status = "open"
                quit_note = f"Quit at {format_human_time(now)}."
                if row["due_at"] and now > row["due_at"]:
                    quit_status = "expired"
                    quit_note = f"Quit after deadline ({format_human_time(row['due_at'])})."
                self.log.append(
                    sim_time=now,
                    event_type="job_ended",
                    actor_id=player["id"],
                    location_id=player["location_id"],
                    visibility="public",
                    payload={"job_id": row["id"], "status": quit_status, "reason": "quit", "outcome_note": quit_note},
                )
                self.log.append(
                    sim_time=now,
                    event_type="person_job_changed",
                    actor_id=player["id"],
                    visibility="public",
                    payload={"person_id": player["id"], "title": None, "place_id": None, "pay": 0},
                )
                deeds.let_down(
                    self.conn, self.log, npc_id=str(row["employer_id"] or ""), player_id=str(player["id"]), now=now, kind="gave up", delta=-4,
                    did="gave back a parcel you had said you would carry" if row["job_kind"] == "delivery" else "gave up a job you had taken",
                    place=str(row["location_id"]))
            return {"job_id": row["id"], "status": "quit", "time": now}

    def pay_tonight(self) -> dict[str, Any]:
        """Pay for tonight at the slot by the pod door. The bunk keeper need not be there."""
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            assert_on_station_for_action(self.conn, str(player["id"]), action_label="pay for a bunk")
            if not player["bunk_place_id"] or player["location_id"] != player["bunk_place_id"]:
                raise RefusalError("You pay for your pod where your pod is")
            if int(player["bunk_nights_left"] or 0) > 0:
                raise RefusalError("Tonight is already paid for")
            now, rate = self._current_time(), int(player["bunk_nightly_rate"] or 18)
            if account_balance(self.conn, str(player["id"])) < rate:
                raise RefusalError(f"A night costs {rate} scrip, and you do not have it")
            keeper = self.conn.execute("SELECT status, is_player FROM people WHERE id = 'jorgen-maki'").fetchone()
            payee = "jorgen-maki" if keeper is not None and keeper["status"] == "alive" and not keeper["is_player"] else "civic:station-housing"
            if payee.startswith("civic:"):
                ensure_account(self.conn, self.log, sim_time=now, account_id=payee, owner_type="civic", owner_id=payee, name="Ceres Station Housing Office",
                               allow_negative=False)
            pay_or_charge(self.conn, self.log, from_account=str(player["id"]), to_account=payee, amount=rate, sim_time=now, description="One bunk night",
                          entry_type="payment", actor_id=str(player["id"]), location_id=player["location_id"])
            credit_bunk_nights(self.conn, self.log, person_id=str(player["id"]), nights_added=1, sim_time=now, location_id=str(player["location_id"]),
                               bunk_place_id=str(player["bunk_place_id"]))
            return {"paid": rate, "nights": 1, "time": now}

    def turned_out(self) -> dict[str, Any]:
        """Leave a place that has just shut, because you are asked to."""
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            assert_on_station_for_action(self.conn, self._player_id(), action_label="be asked to leave")
            return deeds.turned_out(self)

    def set_paying(self, *, refuse: list[str] | None = None, resume: bool = False) -> dict[str, Any]:
        """Say which living costs you will not pay, or go back to paying them."""
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player, now = self._player_row(), self._current_time()
            assert_on_station_for_action(self.conn, str(player["id"]), action_label="argue about bills")
            cur = {} if resume else refusals(self.conn, str(player["id"]))
            for item in refuse or []:
                if item not in REFUSABLE:
                    raise RefusalError("There is no such bill")
                cur.setdefault(item, {"at": now})
            set_refusals(self.conn, self.log, person_id=str(player["id"]), sim_time=now, value=cur)
            return {"refusing": sorted(cur), "time": now}

    def job_work(self, job_id: str | None = None) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            assert_on_station_for_action(self.conn, str(player["id"]), action_label="work a Ceres shift or delivery")
            if job_id:
                row = self._resolve_job(job_id, status="active", holder_id=player["id"])
            else:
                active_rows = self.conn.execute(
                    "SELECT * FROM jobs WHERE holder_id = ? AND status = 'active' ORDER BY created_event_seq ASC",
                    (player["id"],),
                ).fetchall()
                row = None
                for cand in active_rows:
                    target_loc = cand["destination_place_id"] if cand["job_kind"] == "delivery" else cand["location_id"]
                    if target_loc == player["location_id"]:
                        row = cand
                        break
                if row is None and active_rows:
                    row = active_rows[0]
            if row is None:
                raise RefusalError("No active job to work")

            if row["job_kind"] == "berth":
                ship_name = row["subject_id"] or "the ship"
                if row["subject_id"]:
                    sr = self.conn.execute("SELECT name, status FROM ships WHERE id = ?", (row["subject_id"],)).fetchone()
                    if sr:
                        ship_name = sr["name"]
                raise RefusalError(
                    f"Your berth on {ship_name} is active; voyage wages are paid automatically when the ship returns"
                )

            if row["job_kind"] == "delivery":
                skills_mod.assert_body_available_for_activity(
                    self.conn,
                    player["id"],
                    activity=f"delivering {row['title']}",
                    sim_time=self._current_time(),
                    duration_minutes=5,
                    allow_active_shift=False,
                    is_self=True,
                )
                dest_id = row["destination_place_id"] or row["location_id"]
                if player["location_id"] != dest_id:
                    dest_row = self.conn.execute("SELECT name FROM places WHERE id = ?", (dest_id,)).fetchone()
                    dest_label = f"{dest_row['name']} ({dest_id})" if dest_row else dest_id
                    raise RefusalError(f"You must be at {dest_label} to deliver {row['title']}")
                now = self._current_time()
                if row["due_at"] and now > row["due_at"]:
                    raise RefusalError(f"Delivery deadline ({row['due_at']}) has already passed")
                recipient_id = row["recipient_id"]
                if recipient_id:
                    rec = self.conn.execute("SELECT * FROM people WHERE id = ?", (recipient_id,)).fetchone()
                    if rec is None or rec["status"] != "alive":
                        raise RefusalError(f"Recipient {recipient_id} is unavailable")
                    rec_loc, _ = effective_person_location(self.conn, rec, now)
                    if rec_loc != player["location_id"]:
                        raise RefusalError(f"{rec['name']} is not here to receive the delivery right now")
                    self._mark_person_met(rec["id"])
                adv_del = spend_player_hours(
                    self,
                    activity="delivery",
                    target_time=add_duration(now, minutes=5),
                    check_body=True,
                    through=False,
                    stop_on_notices=False,
                    reason=f"job_deliver:{row['id']}",
                    actor_id=player["id"],
                    expected_place=player["location_id"],
                    deadline=row["due_at"],
                )
                if adv_del.get("stopped_for_decision"):
                    raise RefusalError(adv_del.get("stop_reason") or "A pending decision must be resolved first")
                if not adv_del.get("recheck_ok", True):
                    raise RefusalError(adv_del.get("recheck_reason") or "Delivery could not be completed")
                now = adv_del["time"]
                cancel_due_event(
                    self.log, sim_time=now, due_id=f"job:{row['id']}:expire", reason="delivered"
                )
                pay = int(row["pay"])
                if pay > 0:
                    settle_shift_wages(
                        self.conn,
                        self.log,
                        job=row,
                        person_id=player["id"],
                        pay=pay,
                        sim_time=now,
                        location_id=player["location_id"],
                        kind="delivery_wage",
                    )
                self.log.append(
                    sim_time=now,
                    event_type="job_worked",
                    actor_id=player["id"],
                    location_id=player["location_id"],
                    visibility="public",
                    payload={
                        "job_id": row["id"],
                        "hours": 0,
                        "minutes": 5,
                        "pay": pay,
                        "completed_day": now[:10],
                        "complete_job": True,
                        "outcome_note": f"Delivered at {format_human_time(now)}.",
                    },
                )
                self.log.append(
                    sim_time=now,
                    event_type="person_job_changed",
                    actor_id=player["id"],
                    visibility="public",
                    payload={"person_id": player["id"], "title": None, "place_id": None, "pay": 0},
                )
                if recipient_id:
                    self._mark_person_met(recipient_id)
                self.log.append(
                    sim_time=now,
                    event_type="attribute_set",
                    actor_id="system",
                    visibility="system",
                    payload={
                        "subject_id": row["employer_id"],
                        "key": f"job_outcome:{row['id']}",
                        "value": {
                            "status": "delivered",
                            "at": now,
                            "by": player["id"],
                            "recipient": recipient_id,
                        },
                    },
                )
                rec_name = recipient_id or "the recipient"
                if recipient_id:
                    r_row = self.conn.execute("SELECT name FROM people WHERE id = ?", (recipient_id,)).fetchone()
                    if r_row:
                        rec_name = r_row["name"]
                del_skill_prog = None
                if "skill_id" in row.keys() and row["skill_id"]:
                    del_skill_prog = skills_mod.record_skill_practice(
                        self.conn,
                        self.log,
                        person_id=player["id"],
                        skill_id=str(row["skill_id"]),
                        difficulty=int(row["difficulty"] or 1) if "difficulty" in row.keys() else 1,
                        hours=1.5,
                        sim_time=now,
                        location_id=player["location_id"],
                        source=f"delivery:{row['id']}",
                        employer_id=row["employer_id"],
                    )
                bal = account_balance(self.conn, player["id"])
                return {
                    "job_id": row["id"],
                    "title": row["title"],
                    "delivered_to": recipient_id,
                    "recipient_name": rec_name,
                    "minutes": 5,
                    "pay": pay,
                    "balance": bal,
                    "completed": True,
                    "skill_progress": del_skill_prog,
                    "summary": f"Delivered {row['title']} to {rec_name}. You were paid {pay} scrip (balance: {bal} scrip).",
                    "time": now,
                }

            if row["location_id"] != player["location_id"]:
                raise RefusalError(f"You must be at {row['location_id']} to work this shift")
            start_now = self._current_time()
            hours = int(row["duration_hours"])
            total_min = max(1, hours * 60)
            worked_before = shift_attended_minutes(self.conn, row, player["id"], start_now)
            remaining_min = max(0, total_min - worked_before)
            skills_mod.assert_body_available_for_activity(
                self.conn,
                player["id"],
                activity=f"working {row['title']}",
                sim_time=start_now,
                duration_minutes=max(1, remaining_min),
                allow_active_shift=True,
                is_self=True,
            )
            check_job_slot_and_window(
                self.conn, row, start_now, person_id=player["id"], remaining_minutes=max(1, remaining_min)
            )

            # Preserve the single shift-completion due event across pauses so resuming via either
            # `job work` or `wait` completes and pays through the exact same scheduled path.
            target_time = ensure_shift_completion_scheduled(
                self.conn,
                self.log,
                job_id=row["id"],
                person_id=player["id"],
                sim_time=start_now,
                remaining_minutes=remaining_min,
            )
            before_seq = self.log.last_seq()
            adv = spend_player_hours(
                self,
                activity="shift_work",
                target_time=target_time,
                check_body=False,
                through=False,
                stop_on_notices=True,
                reason=f"job_work:{row['id']}",
                actor_id=player["id"],
                expected_place=row["location_id"],
            )
            now = adv["time"]
            if not adv.get("recheck_ok", True):
                return {
                    "job_id": row["id"],
                    "title": row["title"],
                    "paused": False,
                    "completed": False,
                    "pay": 0,
                    "summary": adv.get("recheck_reason") or "Shift could not be completed.",
                    "time": now,
                }
            elapsed_min = max(0, seconds_between(start_now, now) // 60)
            worked_after = min(total_min, worked_before + elapsed_min)

            # Only draw an in-shift beat when pausing mid-shift (from the non-repeating shift event pool,
            # never printing legacy fixed per-job lines beside drawn events).
            beats: list[dict[str, Any]] = []
            if (adv.get("stopped_for_notice") or adv.get("stopped_for_decision")) and worked_after < total_min:
                rem_left = total_min - worked_after
                skill_id = row["skill_id"] if "skill_id" in row.keys() else None
                rank_now = (
                    skills_mod.effective_skill_rank(self.conn, player["id"], str(skill_id), now)
                    if skill_id
                    else "novice"
                )
                drawn_mid = skills_mod.select_shift_events(
                    self.conn,
                    self.log,
                    person_id=player["id"],
                    job_id=row["id"],
                    skill_id=str(skill_id) if skill_id else None,
                    rank=rank_now,
                    sim_time=now,
                    location_id=row["location_id"],
                    count=1,
                    shift_time=start_now,
                )
                for dm in drawn_mid:
                    beats.append({"at_minute": worked_after, "text": dm["text"]})
                self.log.append(
                    sim_time=now,
                    event_type="job_progress",
                    actor_id=player["id"],
                    location_id=player["location_id"],
                    visibility="public",
                    payload={
                        "job_id": row["id"],
                        "minutes_worked": worked_after,
                        "elapsed_minutes": elapsed_min,
                        "remaining_minutes": rem_left,
                    },
                )
                return {
                    "job_id": row["id"],
                    "title": row["title"],
                    "paused": True,
                    "completed": False,
                    "minutes_worked": worked_after,
                    "minutes_remaining": rem_left,
                    "beats": beats,
                    "notices": adv.get("notices", []),
                    "stop_reason": adv.get("stop_reason"),
                    "summary": (
                        f"Paused {row['title']} after {worked_after}m ({rem_left}m left): "
                        f"{adv.get('stop_reason') or 'something caught your attention'}."
                    ),
                    "next_step": f"Run `job work {row['id']}` (or wait {rem_left}m here) to finish the remaining {rem_left} minutes of your shift.",
                    "time": now,
                }

            # Check if the single scheduled completion due event already completed & paid the shift during `_advance_to`.
            worked_ev = self.conn.execute(
                """
                SELECT payload_json FROM events
                WHERE seq > ? AND event_type = 'job_worked' AND actor_id = ?
                  AND json_extract(payload_json, '$.job_id') = ?
                ORDER BY seq DESC LIMIT 1
                """,
                (before_seq, player["id"], row["id"]),
            ).fetchone()
            if worked_ev is not None:
                wp = json.loads(worked_ev["payload_json"])
                pay_amt = int(wp.get("pay", row["pay"]))
                base_pay_amt = int(wp.get("base_pay", row["pay"]))
                meal_inc = bool(wp.get("meal_included", row["meal_included"]))
                bal = account_balance(self.conn, player["id"])
                meal_part = " and got a hot meal" if meal_inc else ""
                merit_part = f" (includes {pay_amt - base_pay_amt} scrip skill merit)" if pay_amt > base_pay_amt else ""
                ref_ev = self.conn.execute(
                    """
                    SELECT payload_json FROM events
                    WHERE seq > ? AND event_type = 'reference_granted'
                      AND json_extract(payload_json, '$.person_id') = ?
                    ORDER BY seq DESC LIMIT 1
                    """,
                    (before_seq, player["id"]),
                ).fetchone()
                comp = {
                    "pay": pay_amt,
                    "base_pay": base_pay_amt,
                    "meal_included": meal_inc,
                    "balance": bal,
                    "shift_events": wp.get("shift_events") or [],
                    "skill_progress": wp.get("skill_progress"),
                    "reference_granted": json.loads(ref_ev["payload_json"]) if ref_ev is not None else None,
                    "summary": (
                        f"Finished {row['title']} ({hours}h). "
                        f"You were paid {pay_amt} scrip{merit_part}{meal_part} (balance: {bal} scrip)."
                    ),
                }
            else:
                comp = complete_shift(self.conn, self.log, job_id=row["id"], person_id=player["id"], sim_time=now)
                if comp is None:
                    return {
                        "job_id": row["id"],
                        "title": row["title"],
                        "paused": False,
                        "completed": False,
                        "pay": 0,
                        "summary": "Shift could not be completed.",
                        "time": now,
                    }
            out_work = {
                "job_id": row["id"],
                "title": row["title"],
                "hours": hours,
                "minutes_worked": total_min,
                "minutes_remaining": 0,
                "pay": comp["pay"],
                "base_pay": comp.get("base_pay", int(row["pay"])),
                "meal_included": comp["meal_included"],
                "meal": f"Hot meal included with {row['title']}" if comp["meal_included"] else None,
                "balance": comp["balance"],
                "completed": True,
                "paused": False,
                "beats": beats,
                "shift_events": comp.get("shift_events") or [],
                "skill_progress": comp.get("skill_progress"),
                "reference_granted": comp.get("reference_granted"),
                "notices": adv.get("notices", []),
                "summary": comp["summary"],
                "time": now,
            }
            return project_output_for_viewer(self.conn, player["id"], out_work, storyteller=False)

    def job_list(self, *, storyteller: bool = False) -> dict[str, Any]:
        self._sync_real_clock_for_read()
        with self._read_tx():
            self._ensure_loaded()
            require_unsealed_for_storyteller(self.conn, storyteller=storyteller)
            pid = self._player_id()
            now = self._current_time()
            data = view_jobs(self.conn, pid, storyteller=storyteller)
            for bucket in ("available", "active"):
                for item in data.get(bucket) or []:
                    jrow = self.conn.execute("SELECT * FROM jobs WHERE id = ?", (item["id"],)).fetchone()
                    if jrow is None:
                        continue
                    item["skill_id"] = jrow["skill_id"] if "skill_id" in jrow.keys() else None
                    item["difficulty"] = int(jrow["difficulty"] or 1) if "difficulty" in jrow.keys() else 1
                    req_raw = jrow["requires_json"] if "requires_json" in jrow.keys() else "{}"
                    item["requires_proof"] = bool(req_raw and req_raw != "{}")
                    ok_p, missing_p = skills_mod.check_job_proof(self.conn, jrow, pid, now)
                    item["qualified"] = ok_p
                    item["missing_proof"] = missing_p
            return project_output_for_viewer(self.conn, pid, data, storyteller=storyteller)

    # ---------- Courses, Skills, Masters, and Apprenticeships (Sixteenth additions) ----------

    def course_list(self) -> dict[str, Any]:
        self._sync_real_clock_for_read()
        with self._read_tx():
            self._ensure_loaded()
            pid = self._player_id()
            now = self._current_time()
            return project_output_for_viewer(
                self.conn,
                pid,
                {
                    "time": now,
                    "courses": courses_mod.list_courses(self.conn, pid, now),
                },
                storyteller=False,
            )

    def propose_course_enroll(self, course_query: str) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            assert_on_station_for_action(self.conn, str(player["id"]), action_label="enroll in a Ceres course")
            now = self._current_time()
            course = courses_mod.validate_course_enroll(
                self.conn, course_query, person_row=player, sim_time=now
            )
            price = int(course["price"])
            summary = f"Enroll in {course['name']} for {price} scrip"
            return self._create_proposal(
                action_type="course_enroll",
                summary=summary,
                params={"course_id": course["id"], "price": price},
                cost={"money": price, "minutes": 0},
            )

    # ---------- Salvage Trade (thin delegation to methuselah.salvage) ----------

    def salvage_status(self) -> dict[str, Any]:
        from methuselah import salvage as salvage_mod

        self._sync_real_clock_for_read()
        with self._read_tx():
            self._ensure_loaded()
            pid = self._player_id()
            now = self._current_time()
            return project_output_for_viewer(
                self.conn,
                pid,
                salvage_mod.view_salvage_status(self.conn, pid, now),
                storyteller=False,
            )

    def propose_salvage_strip(self, lot_query: str, *, mode: str = "careful") -> dict[str, Any]:
        from methuselah import salvage as salvage_mod

        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            now = self._current_time()
            lot, mode_norm = salvage_mod.validate_yard_strip(self.conn, player, lot_query, mode, now)
            cfg = lot[mode_norm]
            mins = int(cfg["minutes"])
            pay = int(cfg["base_pay"])
            bonus = int(cfg.get("bonus_pay", 0))
            summary = (
                f"Strip yard salvage lot '{lot['name']}' ({mode_norm}, {mins}m, "
                f"{pay} scrip{f' + up to {bonus} bonus' if bonus else ''})"
            )
            return self._create_proposal(
                action_type="salvage_strip",
                summary=summary,
                params={"lot_id": lot["id"], "mode": mode_norm},
                cost={"money": 0, "minutes": mins},
                extra_fields={"pay": pay, "lot_id": lot["id"], "mode": mode_norm},
            )

    def salvage_inspect_filing(self, wreck_query: str) -> dict[str, Any]:
        from methuselah import salvage as salvage_mod

        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            now = self._current_time()
            res = salvage_mod.execute_inspect_filing(
                self.conn,
                self.log,
                player_row=player,
                wreck_query=wreck_query,
                sim_time=now,
                advance_fn=lambda target_t, reason="salvage_filing": spend_player_hours(
                    self,
                    activity="salvage_filing",
                    target_time=target_t,
                    check_body=True,
                    through=False,
                    stop_on_notices=False,
                    reason=reason,
                ),
            )
            self._update_real_clock_anchor()
            return project_output_for_viewer(self.conn, player["id"], res, storyteller=False)

    def propose_salvage_ticket(self, wreck_query: str) -> dict[str, Any]:
        from methuselah import salvage as salvage_mod

        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            now = self._current_time()
            wreck, price, blind_bid = salvage_mod.validate_buy_ticket(self.conn, player, wreck_query, now)
            filing = wreck.get("official_filing") or {}
            notice = (
                "Blind bid: you have not read the official salvage filing yet."
                if blind_bid
                else None
            )
            return self._create_proposal(
                action_type="salvage_ticket",
                summary=f"Buy salvage ticket for {wreck['name']} ({filing.get('docket', '')}) for {price} scrip",
                params={"wreck_id": wreck["id"], "price": price},
                cost={"money": price, "minutes": 0},
                notice=notice,
                extra_fields={"wreck_id": wreck["id"], "blind_bid": blind_bid},
            )

    def propose_salvage_launch(self, wreck_query: str) -> dict[str, Any]:
        from methuselah import salvage as salvage_mod

        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            now = self._current_time()
            wreck, role, share_pct = salvage_mod.validate_launch_run(self.conn, player, wreck_query, now)
            transit_h = int(wreck.get("transit_hours_one_way", 6))
            stipend_txt = f" + {salvage_mod.SPARE_HAND_STIPEND} scrip stipend" if role == "spare_hand" else ""
            return self._create_proposal(
                action_type="salvage_launch",
                summary=(
                    f"Launch salvage run to {wreck['name']} aboard Second Thought with Sanaa Haddad "
                    f"({transit_h}h burn each way, {share_pct}% share{stipend_txt})"
                ),
                params={"wreck_id": wreck["id"], "role": role, "share_pct": share_pct},
                cost={"money": 0, "minutes": transit_h * 60},
                extra_fields={"wreck_id": wreck["id"], "role": role, "share_pct": share_pct},
            )

    def salvage_inspect_compartment(self, comp_query: str) -> dict[str, Any]:
        from methuselah import salvage as salvage_mod

        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            now = self._current_time()
            res = salvage_mod.execute_inspect_compartment(
                self.conn,
                self.log,
                player_row=player,
                comp_query=comp_query,
                sim_time=now,
                advance_fn=lambda target_t, reason="salvage_inspect": spend_player_hours(
                    self,
                    activity="salvage_inspect",
                    target_time=target_t,
                    check_body=True,
                    allow_on_salvage=True,
                    through=False,
                    stop_on_notices=False,
                    reason=reason,
                ),
            )
            self._update_real_clock_anchor()
            return project_output_for_viewer(self.conn, player["id"], res, storyteller=False)

    def propose_salvage_work(self, comp_query: str, *, mode: str = "careful") -> dict[str, Any]:
        from methuselah import salvage as salvage_mod

        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            _run, wreck, comp, mode_norm, notice = salvage_mod.validate_work_compartment(
                self.conn, player, comp_query, mode
            )
            act_cfg = comp["careful"] if mode_norm == "careful" else comp["greedy"]
            mins = int(act_cfg.get("minutes", 45))
            return self._create_proposal(
                action_type="salvage_work",
                summary=f"Salvage {comp['name']} on {wreck['name']} ({mode_norm}, {mins}m)",
                params={"compartment_id": comp["id"], "mode": mode_norm},
                cost={"money": 0, "minutes": mins},
                notice=notice,
                extra_fields={"compartment_id": comp["id"], "mode": mode_norm},
            )

    def propose_salvage_decide(self, find_query: str, choice_query: str) -> dict[str, Any]:
        from methuselah import salvage as salvage_mod

        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            _run, _wreck, hf, ch = salvage_mod.validate_decide_find(
                self.conn, player, find_query, choice_query
            )
            payout = int(ch.get("payout_scrip", 0))
            extra: dict[str, Any] = {"find_id": hf["id"], "choice_id": ch["id"]}
            if payout > 0:
                extra["pay"] = payout
            return self._create_proposal(
                action_type="salvage_decide",
                summary=f"{hf['title']}: {ch['label']}",
                params={"find_id": hf["id"], "choice_id": ch["id"]},
                cost={"money": 0, "minutes": 0},
                extra_fields=extra,
            )

    def propose_salvage_return(self) -> dict[str, Any]:
        from methuselah import salvage as salvage_mod

        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            now = self._current_time()
            run_v = salvage_mod.active_run_view(self.conn, str(player["id"]), now)
            if run_v is None:
                raise RefusalError("You are not currently out on a salvage run.")
            if run_v["pending_finds"]:
                names = ", ".join(pf["id"] for pf in run_v["pending_finds"])
                raise RefusalError(f"Decide what to do with your discovered find ({names}) before returning to Ceres.")
            transit_h = int(run_v["transit_back_hours"])
            est = run_v["settlement_estimate"]
            est_word = "estimated " if est["estimate_fields"] else ""
            summary = (
                f"Return to Ceres aboard Second Thought from {run_v['wreck_name']} ({transit_h}h burn) and settle haul: "
                f"{est_word}gross {est['gross_haul_scrip']} scrip "
                f"({est['hardware_scrip']} fixed hardware + {est['water_tonnes']}t water at {est['water_price_scrip_per_t']}/t), "
                f"bunkering 0 scrip, your {est['share_pct']}% share {est_word}{est['player_share_scrip']}"
                + (f" + {est['stipend_scrip']} stipend" if est["stipend_scrip"] else "")
                + (f" minus {est['damage_bill_scrip']} suit bill" if est["damage_bill_scrip"] else "")
                + f" = {est_word}{est['expected_net_scrip']} scrip net."
            )
            return self._create_proposal(
                action_type="salvage_return",
                summary=summary,
                params={"wreck_id": run_v["wreck_id"]},
                cost={"money": 0, "minutes": transit_h * 60},
                extra_fields={"wreck_id": run_v["wreck_id"], "settlement_estimate": est},
            )

    def course_drill(self, course_query: str) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            assert_on_station_for_action(self.conn, str(player["id"]), action_label="run a course drill")
            now = self._current_time()
            res = courses_mod.run_course_drill(
                self.conn,
                self.log,
                course_query=course_query,
                person_row=player,
                sim_time=now,
                advance_fn=self._spend_station_hours_fn("course_drill"),
            )
            self._update_real_clock_anchor()
            return project_output_for_viewer(self.conn, player["id"], res, storyteller=False)

    def propose_course_exam(self, course_query: str) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            assert_on_station_for_action(self.conn, str(player["id"]), action_label="sit a course exam")
            now = self._current_time()
            course, enr, retake_fee = courses_mod.validate_course_exam(
                self.conn, course_query, person_row=player, sim_time=now
            )
            attempt = int(enr["exam_attempts"] or 0) + 1
            fee_txt = f" ({retake_fee} scrip retake fee)" if retake_fee > 0 else ""
            summary = f"Sit practical exam for {course['name']} (attempt {attempt}){fee_txt}"
            return self._create_proposal(
                action_type="course_exam",
                summary=summary,
                params={"course_id": course["id"], "retake_fee": retake_fee},
                cost={"money": retake_fee, "minutes": int(course.get("exam_minutes", 120))},
            )

    def course_exam(self, course_query: str) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            assert_on_station_for_action(self.conn, str(player["id"]), action_label="sit a course exam")
            now = self._current_time()
            course, enr, retake_fee = courses_mod.validate_course_exam(
                self.conn, course_query, person_row=player, sim_time=now
            )
            if retake_fee > 0:
                attempt = int(enr["exam_attempts"] or 0) + 1
                summary = f"Retake practical exam for {course['name']} (attempt {attempt}, {retake_fee} scrip retake fee)"
                return self._create_proposal(
                    action_type="course_exam",
                    summary=summary,
                    params={"course_id": course["id"], "retake_fee": retake_fee},
                    cost={"money": retake_fee, "minutes": int(course.get("exam_minutes", 120))},
                )
            res = courses_mod.run_course_exam(
                self.conn,
                self.log,
                course_query=course_query,
                person_row=player,
                sim_time=now,
                advance_fn=self._spend_station_hours_fn("course_exam"),
            )
            self._update_real_clock_anchor()
            return project_output_for_viewer(self.conn, player["id"], res, storyteller=False)

    def skills_view(self, *, storyteller: bool = False) -> dict[str, Any]:
        self._sync_real_clock_for_read()
        with self._read_tx():
            self._ensure_loaded()
            require_unsealed_for_storyteller(self.conn, storyteller=storyteller)
            pid = self._player_id()
            now = self._current_time()
            data = skills_mod.view_skills_for_person(self.conn, pid, now, storyteller=storyteller)
            data["time"] = now
            return project_output_for_viewer(self.conn, pid, data, storyteller=storyteller)

    def masters_list(self, *, skill_id: str | None = None, storyteller: bool = False) -> dict[str, Any]:
        self._sync_real_clock_for_read()
        with self._read_tx():
            self._ensure_loaded()
            require_unsealed_for_storyteller(self.conn, storyteller=storyteller)
            pid = self._player_id()
            now = self._current_time()
            out = {
                "time": now,
                "masters": skills_mod.list_masters(
                    self.conn, now, viewer_id=pid, skill_id=skill_id, storyteller=storyteller
                ),
            }
            return project_output_for_viewer(self.conn, pid, out, storyteller=storyteller)

    def propose_apprentice_ask(
        self,
        master_query: str,
        skill_id: str,
        *,
        fee: int | None = None,
    ) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            assert_on_station_for_action(self.conn, str(player["id"]), action_label="request an apprenticeship")
            now = self._current_time()
            master = self._resolve_person(master_query, prefer_here=True)
            m_loc, _ = effective_person_location(self.conn, master, now)
            if m_loc != player["location_id"]:
                raise RefusalError(f"{person_ref_token(master['id'])} is not here right now; speak with them in person")
            decision = skills_mod.evaluate_apprenticeship_request(
                self.conn,
                master_row=master,
                apprentice_row=player,
                skill_id=skill_id,
                fee=int(fee) if fee is not None else None,
                sim_time=now,
                player_is_master=False,
            )
            if not decision["accepted"]:
                raise RefusalError(
                    resolve_person_tokens(self.conn, player["id"], str(decision["reply"]))
                )
            actual_fee = int(decision.get("fee", 0))
            if actual_fee > 0 and account_balance(self.conn, player["id"]) < actual_fee:
                raise RefusalError(
                    f"Insufficient funds: have {account_balance(self.conn, player['id'])} scrip, need {actual_fee} scrip"
                )
            fee_txt = f" for {actual_fee} scrip" if actual_fee > 0 else f" ({decision['reason_kind']})"
            summary = f"Start {skill_id} apprenticeship under {person_ref_token(master['id'])}{fee_txt}"
            prop = self._create_proposal(
                action_type="apprentice_ask",
                summary=summary,
                params={
                    "master_id": master["id"],
                    "skill_id": skill_id,
                    "fee": actual_fee,
                },
                cost={"money": actual_fee, "minutes": 0},
            )
            prop["master"] = str(master["id"])
            prop["skill"] = str(skill_id)
            prop["fee"] = actual_fee
            return prop

    def propose_apprentice_take(
        self,
        person_query: str,
        skill_id: str,
    ) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            assert_on_station_for_action(self.conn, str(player["id"]), action_label="take on an apprentice")
            now = self._current_time()
            apprentice = self._resolve_person(person_query, prefer_here=True)
            a_loc, _ = effective_person_location(self.conn, apprentice, now)
            if a_loc != player["location_id"]:
                raise RefusalError(f"{person_ref_token(apprentice['id'])} is not here right now; speak with them in person")
            decision = skills_mod.evaluate_apprenticeship_request(
                self.conn,
                master_row=player,
                apprentice_row=apprentice,
                skill_id=skill_id,
                fee=0,
                sim_time=now,
                player_is_master=True,
            )
            if not decision["accepted"]:
                raise RefusalError(
                    resolve_person_tokens(self.conn, player["id"], str(decision["reply"]))
                )
            summary = f"Take {person_ref_token(apprentice['id'])} as your {skill_id} apprentice"
            return self._create_proposal(
                action_type="apprentice_take",
                summary=summary,
                params={
                    "apprentice_id": apprentice["id"],
                    "skill_id": skill_id,
                },
                cost={"money": 0, "minutes": 0},
            )

    def apprentice_train(self, apprenticeship_id: str | None = None) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            assert_on_station_for_action(self.conn, str(player["id"]), action_label="run an apprenticeship session")
            now = self._current_time()
            aid = apprenticeship_id
            if not aid:
                row = self.conn.execute(
                    """
                    SELECT id FROM apprenticeships
                    WHERE status = 'active' AND (apprentice_id = ? OR master_id = ?)
                    ORDER BY started_at ASC LIMIT 1
                    """,
                    (player["id"], player["id"]),
                ).fetchone()
                if row is None:
                    raise RefusalError("You have no active apprenticeship to train")
                aid = str(row["id"])
            res = skills_mod.run_apprenticeship_training(
                self.conn,
                self.log,
                apprenticeship_id=aid,
                actor_row=player,
                sim_time=now,
                advance_fn=self._spend_station_hours_fn("apprentice_train"),
            )
            self._update_real_clock_anchor()
            return project_output_for_viewer(self.conn, player["id"], res, storyteller=False)

    def apprentice_end(self, apprenticeship_id: str) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            assert_on_station_for_action(self.conn, str(player["id"]), action_label="end an apprenticeship")
            now = self._current_time()
            row = self.conn.execute(
                "SELECT * FROM apprenticeships WHERE id = ? AND status = 'active'",
                (apprenticeship_id,),
            ).fetchone()
            if row is None or player["id"] not in (row["master_id"], row["apprentice_id"]):
                raise RefusalError(f"Active apprenticeship '{apprenticeship_id}' not found")
            self.log.append(
                sim_time=now,
                event_type="apprenticeship_ended",
                actor_id=player["id"],
                location_id=player["location_id"],
                visibility="public",
                payload={"apprenticeship_id": apprenticeship_id, "status": "ended", "reason": "ended_by_party"},
            )
            return {
                "apprenticeship_id": apprenticeship_id,
                "status": "ended",
                "time": now,
            }

    def _validate_heir_name_live(self, player: sqlite3.Row, heir: sqlite3.Row | None) -> sqlite3.Row:
        """Shared live validator for `propose_heir_name` and `confirm(heir_name)`."""
        if heir is None or heir["status"] != "alive":
            name = heir["name"] if heir is not None else "Named heir"
            raise RefusalError(f"{name} is not alive and cannot be named heir")
        if heir["id"] == player["id"]:
            raise RefusalError("You cannot name yourself as your own heir")
        return heir

    def propose_heir_name(self, person_query: str) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            assert_on_station_for_action(self.conn, str(player["id"]), action_label="name an heir under Ceres law")
            heir = self._resolve_person(person_query, prefer_here=True)
            self._validate_heir_name_live(player, heir)
            at_office = player["location_id"] in CIVIC_HEIR_OFFICES
            notice = None
            if not self._has_seen_hint("heir_explanation"):
                if at_office:
                    notice = (
                        "Filing an heir at this office registers it with immediate legal effect once they accept. "
                        "They will hear about it and may accept or decline. Without an accepted heir, "
                        "your remaining estate goes to public auction."
                    )
                else:
                    notice = (
                        "Under Ceres law, naming an heir here records your intent; registering at the "
                        "Civic Registry or Port Office gives it immediate legal effect. They will hear about it "
                        "and may accept or decline. If you die with an accepted declared heir before registering, "
                        "they inherit after a ten-day probate delay; without an accepted heir, your remaining "
                        "estate goes to public auction."
                    )
                self._mark_hint_shown("heir_explanation")
            return self._create_proposal(
                action_type="heir_name",
                summary=f"Name {person_ref_token(heir['id'])} as heir ({'registered' if at_office else 'declared intent'})",
                params={"heir_id": heir["id"], "registered": at_office},
                cost={"money": 0, "minutes": 0},
                notice=notice,
            )

    def _validate_existing_contract_offer_live(
        self,
        player: sqlite3.Row,
        contract_id: str,
        *,
        sim_time: str,
        require_visible: bool = False,
    ) -> tuple[sqlite3.Row, list[dict[str, Any]], int]:
        """Shared live validator for offering an existing contract (propose + confirm)."""
        if require_visible:
            existing = lookup_visible_contract(self.conn, player["id"], contract_id)
        else:
            existing = self.conn.execute("SELECT * FROM contracts WHERE id = ?", (contract_id,)).fetchone()
            if existing is None:
                raise RefusalError(f"Contract '{contract_id}' is no longer available to offer")
        if existing["status"] != "available":
            raise RefusalError(
                f"Contract '{contract_id}' cannot be offered in state '{existing['status']}'"
            )
        if existing["expires_at"] and sim_time >= existing["expires_at"]:
            raise RefusalError(f"Deadline for contract '{contract_id}' has passed")
        if existing["counterparty_id"]:
            cp_row = self.conn.execute(
                "SELECT status, name FROM people WHERE id = ?",
                (existing["counterparty_id"],),
            ).fetchone()
            if cp_row is not None and cp_row["status"] != "alive":
                raise RefusalError(f"{cp_row['name']} is not alive and cannot be offered '{contract_id}'")
        contributors = json.loads(existing["contributors_json"])
        player_share = 0
        for c in contributors:
            cid_acc = str(c["account_id"])
            need = int(c["amount"])
            bal = account_balance(self.conn, cid_acc)
            if bal < need:
                if cid_acc == player["id"]:
                    raise RefusalError(
                        f"Insufficient funds: have {bal} scrip, need {need}"
                    )
                if not can_npc_cover_hold_commitment(self.conn, cid_acc, need):
                    raise RefusalError(
                        f"Insufficient funds for {cid_acc}: has {bal}, needs {need}"
                    )
            if cid_acc == player["id"]:
                player_share = need
        return existing, contributors, player_share

    def _validate_custom_contract_offer_live(
        self,
        player: sqlite3.Row,
        cp: sqlite3.Row | None,
        *,
        title: str | None,
        amount: int,
        interest_pct: float = 0.0,
        payee: str | None,
        due_at: str | None,
        sim_time: str,
    ) -> sqlite3.Row:
        """Shared live validator for offering a custom contract (propose + confirm)."""
        if not title:
            raise RefusalError("Specify an existing contract ID or --with and --title")
        if cp is None or cp["status"] != "alive":
            name = cp["name"] if cp is not None else "Counterparty"
            raise RefusalError(f"{name} is not alive")
        if cp["id"] == player["id"]:
            raise RefusalError("Cannot offer a contract to yourself")
        if amount < 0:
            raise RefusalError("Contract amount cannot be negative")
        validate_interest_rate(interest_pct)
        resolved_payee = payee or cp["id"]
        assert_valid_payee(self.conn, resolved_payee)
        if due_at is not None and due_at <= sim_time:
            raise RefusalError("Contract deadline has already passed")
        if amount > 0:
            bal = account_balance(self.conn, player["id"])
            if bal < amount:
                raise RefusalError(f"Insufficient funds: have {bal}, need {amount}")
        return cp

    def propose_contract_offer(
        self,
        contract_id: str | None = None,
        *,
        counterparty: str | None = None,
        title: str | None = None,
        amount: int = 0,
        interest_pct: float = 0.0,
        payee: str | None = None,
        due: str | None = None,
        terms: str = "",
    ) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            assert_on_station_for_action(self.conn, str(player["id"]), action_label="offer a Ceres contract")
            now = self._current_time()

            if contract_id:
                existing, _contributors, player_share = self._validate_existing_contract_offer_live(
                    player, contract_id, sim_time=now, require_visible=True
                )
                return self._create_proposal(
                    action_type="contract_offer",
                    summary=f"Offer contract '{contract_id}' ({existing['amount']} scrip held in escrow)",
                    params={"contract_id": contract_id},
                    cost={"money": player_share, "minutes": 0},
                )

            if not counterparty or not title:
                raise RefusalError("Specify an existing contract ID or --with and --title")
            cp = self._resolve_person(counterparty, prefer_here=True)
            from methuselah.passersby import refuse_if_passerby_gain
            refuse_if_passerby_gain(self.conn, str(cp["id"]), verb="contract")
            try:
                due_at = add_duration_spec(now, due) if due else None
            except ValueError as exc:
                raise RefusalError(str(exc)) from exc
            self._validate_custom_contract_offer_live(
                player,
                cp,
                title=title,
                amount=amount,
                interest_pct=interest_pct,
                payee=payee,
                due_at=due_at,
                sim_time=now,
            )
            return self._create_proposal(
                action_type="contract_offer",
                summary=f"Offer custom contract '{protect_player_text(title)}' to {person_ref_token(cp['id'])} ({amount} scrip)",
                params={
                    "contract_id": None,
                    "counterparty_id": cp["id"],
                    "title": title,
                    "amount": amount,
                    "interest_pct": interest_pct,
                    "payee": payee,
                    "due_at": due_at,
                    "terms": terms,
                },
                cost={"money": amount, "minutes": 0},
            )

    def contract_sign(self, contract_id: str, *, by: str | None = None) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            assert_on_station_for_action(self.conn, str(player["id"]), action_label="sign a Ceres contract")
            row = lookup_visible_contract(self.conn, player["id"], contract_id)

            if by is not None:
                signer = self._resolve_person(by, prefer_here=False)
                if signer["id"] == player["id"]:
                    # Player signing -> proposal
                    return self._propose_player_contract_sign(row, player)
                # Present the offered contract to the NPC for their own decision (player cannot sign for them)
                if signer["status"] != "alive":
                    raise RefusalError(f"{signer['name']} is not alive and cannot sign")
                if row["status"] != "offered":
                    raise RefusalError(f"Contract '{contract_id}' must be offered before signing (state: {row['status']})")
                if row["counterparty_id"] and signer["id"] != row["counterparty_id"]:
                    raise RefusalError(f"{signer['name']} is not an authorized signer for '{contract_id}'")
                now = self._current_time()
                from methuselah.passersby import refuse_if_passerby_gain
                refuse_if_passerby_gain(self.conn, str(signer["id"]), verb="contract")
                signer_loc, _ = effective_person_location(self.conn, signer, now)
                if signer_loc != player["location_id"]:
                    raise RefusalError(f"{signer['name']} is not here to sign '{contract_id}'")
                accepts, decision_text = evaluate_npc_contract_decision(
                    self.conn,
                    row,
                    signer,
                    sim_time=now,
                )
                if not accepts:
                    raise RefusalError(decision_text)
                res = sign_contract_now(
                    self.conn,
                    self.log,
                    sim_time=now,
                    contract_id=contract_id,
                    signer_id=signer["id"],
                    location_id=signer_loc,
                )
                evaluate_all_situations_resolutions(self.conn, self.log, sim_time=now)
                return {
                    "contract": self._format_contract(self.conn.execute("SELECT * FROM contracts WHERE id = ?", (contract_id,)).fetchone()),
                    "decision": decision_text,
                }

            return self._propose_player_contract_sign(row, player)

    def _validate_player_contract_sign_live(
        self,
        row: sqlite3.Row | None,
        player: sqlite3.Row,
        *,
        sim_time: str,
    ) -> sqlite3.Row:
        """Shared live validator for `_propose_player_contract_sign` and `confirm(contract_sign)`."""
        if row is None:
            raise RefusalError("Contract cannot be signed")
        cid = row["id"]
        if row["status"] not in ("offered", "available"):
            raise RefusalError(f"Contract '{cid}' cannot be signed in state '{row['status']}'")
        if row["contract_type"] == "escrow-loan" and row["status"] == "available":
            raise RefusalError(f"Contract '{cid}' must be offered before it can be signed")
        if row["expires_at"] and sim_time > row["expires_at"]:
            raise RefusalError(f"Contract '{cid}' offer has expired")
        if row["status"] == "available" and row["contract_type"] == "crew-berth" and row["subject_id"]:
            ship = self.conn.execute(
                "SELECT status, name FROM ships WHERE id = ?",
                (row["subject_id"],),
            ).fetchone()
            if ship is None or ship["status"] not in ("berthed", "docked"):
                sname = ship["name"] if ship is not None else str(row["subject_id"])
                raise RefusalError(f"{sname} is not berthed and cannot sign new crew")
            check_berth_conflict(self.conn, str(row["subject_id"]), str(player["id"]))
        elif row["status"] == "offered":
            parties = set(json.loads(row["parties_json"] or "[]"))
            authorized = {row["counterparty_id"]} | (parties - {row["proposer_id"]})
            if player["id"] not in authorized:
                raise RefusalError(f"{player['id']} is not authorized to sign contract {cid}")
        return row

    def _propose_player_contract_sign(self, row: sqlite3.Row, player: sqlite3.Row) -> dict[str, Any]:
        row = self._validate_player_contract_sign_live(row, player, sim_time=self._current_time())
        cid = row["id"]
        return self._create_proposal(
            action_type="contract_sign",
            summary=f"Sign contract '{cid}' ({row['title']})",
            params={"contract_id": cid},
            cost={"money": 0, "minutes": 0},
        )

    def _format_contract(self, row: sqlite3.Row) -> dict[str, Any]:
        return format_contract(self.conn, row, viewer_id=self._player_id())

    def contract_cancel(self, contract_id: str) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            assert_on_station_for_action(self.conn, str(player["id"]), action_label="cancel a Ceres contract")
            lookup_visible_contract(self.conn, player["id"], contract_id)
            now = self._current_time()
            cancel_player_contract_offer(
                self.conn,
                self.log,
                sim_time=now,
                contract_id=contract_id,
                player_id=player["id"],
                location_id=player["location_id"],
            )
            return {
                "contract": self._format_contract(
                    self.conn.execute("SELECT * FROM contracts WHERE id = ?", (contract_id,)).fetchone()
                )
            }

    def contract_show(self, contract_id: str | None = None, *, storyteller: bool = False) -> dict[str, Any]:
        self._sync_real_clock_for_read()
        with self._read_tx():
            self._ensure_loaded()
            require_unsealed_for_storyteller(self.conn, storyteller=storyteller)
            vid = self._player_id()
            out = view_contracts(
                self.conn,
                vid,
                contract_id,
                storyteller=storyteller,
            )
            return project_output_for_viewer(self.conn, vid, out, storyteller=storyteller)

    # ---------- Situation Actions (`act`) and Improvised Attempts (`attempt`) ----------

    def act_list(self, *, storyteller: bool = False) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            require_unsealed_for_storyteller(self.conn, storyteller=storyteller)
            self._sync_real_clock_if_needed()
            player = self._player_row()
            return view_act_list(
                self.conn,
                player["id"],
                player["location_id"],
                self._current_time(),
                storyteller=storyteller,
            )

    def _match_berth_inspection(self, query: str, player_id: str, place_id: str, sim_time: str) -> dict[str, Any] | None:
        q_low = query.strip().lower()
        cands = list_berth_inspection_actions(self.conn, player_id=player_id, place_id=place_id, sim_time=sim_time)
        # 1. Exact action ID match first
        for cand in cands:
            if cand["id"].lower() == q_low:
                return cand
        # Never fuzzy-match a specific inspect-hull-<ship> ID onto a different ship!
        if q_low.startswith("inspect-hull-"):
            return None

        # 2. If the player named a specific ship from the world, ONLY allow matching that ship
        all_ships = self.conn.execute("SELECT id, name FROM ships").fetchall()
        named_ship_ids: set[str] = set()
        for sr in all_ships:
            sid = str(sr["id"]).lower()
            sname = str(sr["name"] or "").strip().lower()
            if sid in q_low or (sname and sname in q_low):
                named_ship_ids.add(sid)
        if named_ship_ids:
            for cand in cands:
                if str(cand.get("ship_id") or "").lower() in named_ship_ids:
                    return cand
            return None

        # 3. General hull check without naming another ship (strip generic words before fuzzy match)
        generic_hull = {"inspect", "hull", "cargo", "door", "ship", "berth", "check", "seal", "look", "over", "the", "for"}
        q_toks = _normalize_action_tokens(q_low)
        q_specific = q_toks - generic_hull
        for cand in cands:
            if q_low in cand["label"].lower():
                return cand
            if q_specific:
                ship_toks = _normalize_action_tokens(f"{cand['id']} {cand['label']}") - generic_hull
                if q_specific <= ship_toks or len(q_specific & ship_toks) >= 2:
                    return cand
        # Single berthed ship at this berth and pure generic "inspect hull" / "inspect" query
        if len(cands) == 1 and q_toks and not q_specific and (q_toks & {"inspect", "hull", "door", "seal"}):
            return cands[0]
        return None

    def _validate_berth_inspection_live(
        self,
        ship_id: str,
        player: sqlite3.Row,
    ) -> sqlite3.Row:
        """Shared live validator for berth hull inspection (propose + confirm)."""
        ship_row = self.conn.execute("SELECT * FROM ships WHERE id = ?", (ship_id,)).fetchone()
        if ship_row is None or ship_row["status"] != "berthed" or ship_row["berth_place_id"] != player["location_id"]:
            raise RefusalError("That ship is no longer berthed here")
        return ship_row

    def propose_act(self, action_query: str) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            assert_on_station_for_action(self.conn, str(player["id"]), action_label="perform a station action")
            now = self._current_time()
            try:
                sit, act, bindings, cost_money, cost_minutes = resolve_visible_action(
                    self.conn,
                    action_query,
                    viewer_id=player["id"],
                    place_id=player["location_id"],
                    sim_time=now,
                )
            except RefusalError:
                berth_act = self._match_berth_inspection(action_query, player["id"], player["location_id"], now)
                if berth_act is None:
                    raise
                self._validate_berth_inspection_live(berth_act["ship_id"], player)
                berth_mins = int(berth_act["cost"]["minutes"])
                return self._create_proposal(
                    action_type="act",
                    summary=berth_act["label"],
                    params={
                        "situation_id": None,
                        "action_id": berth_act["id"],
                        "berth_ship_id": berth_act["ship_id"],
                        "label": berth_act["label"],
                        "cost_minutes": berth_mins,
                    },
                    cost={"money": 0, "minutes": berth_mins},
                    free_short_undoable=(berth_mins < 30),
                )
            label = render_prose(act.get("label", act["id"]), bindings, self.conn, player["id"])
            if cost_minutes > 0:
                skills_mod.assert_body_available_for_activity(
                    self.conn,
                    player["id"],
                    activity=label,
                    sim_time=now,
                    duration_minutes=cost_minutes,
                    allow_active_shift=False,
                    is_self=True,
                )
            fsu = _act_is_free_short_undoable(
                act,
                cost_money=cost_money,
                cost_minutes=cost_minutes,
            )
            return self._create_proposal(
                action_type="act",
                summary=label,
                params={"situation_id": sit["id"], "action_id": act["id"]},
                cost={"money": cost_money, "minutes": cost_minutes},
                irreversible=_act_effects_are_irreversible(act, cost_money=cost_money),
                free_short_undoable=fsu,
            )

    def propose_attempt(self, *, text: str, acts: list[dict[str, Any]]) -> dict[str, Any]:
        return improvise.propose_attempt(self, text=text, acts=acts)

    def propose_deed(self, *, deed: dict[str, Any]) -> dict[str, Any]:
        """Put a physical act to the player with its likely cost. Small harmless ones need no second yes."""
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            assert_on_station_for_action(self.conn, str(player["id"]), action_label="do that")
            clean = {k: str(deed[k])[:200] for k in deeds.FIELDS if deed.get(k)}
            room, plan = deeds.plan(self, clean, player, self._current_time())
            kind = deeds.KINDS[plan["kind"]]
            serious = kind.ask and int(plan["weight"]) >= 8
            return self._create_proposal(
                action_type="deed",
                summary=deeds.tell_act(plan),
                params={"deed": clean},
                cost={"money": 0, "minutes": deeds.minutes_for(room, plan)},
                free_short_undoable=not serious,
                extra_fields={"stakes": deeds.forecast(room, plan) if serious else None, "deed": plan["kind"]},
            )

    def standing(self) -> dict[str, Any]:
        """The player's own condition: health, drink, conduct flag, and doors shut to them."""
        return project_output_for_viewer(self.conn, self._player_id(), deeds.standing(self), storyteller=False)

    def propose_unseal(self) -> dict[str, Any]:
        """Propose permanently unsealing a sealed save (requires `confirm`)."""
        with self._write_tx():
            self._ensure_loaded()
            if not is_save_sealed(self.conn):
                raise RefusalError("This save is not sealed")
            return self._create_proposal(
                action_type="unseal",
                summary="Permanently unseal this save so storyteller views can be used after the campaign",
                params={},
                cost={"money": 0, "minutes": 0},
                notice="Unsealing is permanent, is recorded in the event log, and is meant for after the campaign.",
            )

    def confirm(self, proposal_id: str, *, by_player: str = "") -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            prop = lookup_viewer_proposal(self.conn, player["id"], proposal_id)
            if prop["status"] != "pending":
                raise RefusalError(f"Proposal {proposal_id} is already {prop['status']}")
            atype = prop["action_type"]
            if player["status"] != "alive" and atype != "unseal":
                raise RefusalError("Cannot confirm actions while deceased")
            now = self._current_time()
            params = json.loads(prop["params_json"])
            result: dict[str, Any] = {}

            # Mark confirmed first (atomic with execution; rollback on any refusal!)
            self.log.append(
                sim_time=now,
                event_type="proposal_confirmed",
                actor_id=player["id"],
                location_id=player["location_id"],
                visibility="public",
                payload={"proposal_id": proposal_id, "by_player": by_player, "action_type": atype},
            )

            if atype == "pay":
                pay_reason = str(params["reason"])
                pay_to = str(params["to_account"])
                present_before_pay = {
                    str(r["id"]): r
                    for r, _, _ in people_at_place(
                        self.conn, player["location_id"], now, exclude_id=player["id"]
                    )
                }
                result = execute_payment(
                    self.conn,
                    self.log,
                    sim_time=now,
                    player_row=player,
                    to_account=pay_to,
                    amount=int(params["amount"]),
                    reason=pay_reason,
                    product=params.get("product"),
                    nights=params.get("nights"),
                    require_present=bool(params.get("require_present")),
                    met_ids=met_person_ids(self.conn, player["id"]),
                )
                # Fifteenth Part 5 & Part 6: A hot bowl/meal takes ~10m (tea ~5m) and warms rapport
                if _is_food_vendor(self.conn, pay_to):
                    record_meal_sharing_rapport(
                        self.conn,
                        self.log,
                        player_id=player["id"],
                        payee_id=pay_to,
                        place_id=player["location_id"],
                        sim_time=now,
                        reason=pay_reason,
                    )
                    meal_mins = (
                        10
                        if _MEAL_FOOD_RE.search(pay_reason)
                        else (5 if _DRINK_ONLY_RE.search(pay_reason) else 0)
                    )
                    if meal_mins > 0:
                        adv_meal = spend_player_hours(
                            self,
                            activity="meal",
                            target_time=add_duration(now, minutes=meal_mins),
                            check_body=False,
                            allow_aboard_ship=True,
                            through=False,
                            stop_on_notices=False,
                            reason=f"meal:{pay_to}",
                        )
                        after_meal = self._current_time()
                        spent_meal = max(0, seconds_between(now, after_meal) // 60)
                        if spent_meal > 0:
                            result["minutes_spent"] = spent_meal
                            result["time"] = after_meal
                        dep_meal = self._departed_people_after_clock(
                            player_id=player["id"],
                            place_id=player["location_id"],
                            present_before=present_before_pay,
                            after_time=after_meal,
                        )
                        if dep_meal:
                            result["departed"] = dep_meal
                        if adv_meal.get("notices"):
                            result["notices"] = adv_meal["notices"]

            elif atype == "tell":
                npc_id = params["to_person_id"]
                fid = params["fact_id"]
                npc = self.conn.execute("SELECT * FROM people WHERE id = ?", (npc_id,)).fetchone()
                self._validate_tell_live(player, npc, fid, sim_time=now)
                self.log.append(
                    sim_time=now,
                    event_type="dialogue_told",
                    actor_id=player["id"],
                    location_id=player["location_id"],
                    visibility="public",
                    payload={"to_person_id": npc_id, "fact_id": fid, "reveal_source": bool(params.get("reveal_source"))},
                )
                # Claim transferred to recipient cites the player and relays the player's own belief
                reveal_src = bool(params.get("reveal_source"))
                relayed = latest_belief_for_relay(self.conn, player["id"], fid, reveal_source=reveal_src)
                if relayed is None:
                    raise RefusalError("Unknown fact")
                grant_claim(
                    self.conn,
                    self.log,
                    sim_time=now,
                    person_id=npc_id,
                    fact_id=fid,
                    source_type="told_by",
                    source_person_id=player["id"],
                    belief=relayed[0],
                    keep_source_private=False,
                    visibility="private",
                    location_id=player["location_id"],
                )
                from methuselah.records import on_fact_shown
                rec_reacts = on_fact_shown(
                    self.conn,
                    self.log,
                    player_id=str(player["id"]),
                    recipient_id=str(npc_id),
                    fact_ids=[fid],
                    sim_time=now,
                    place_id=str(player["location_id"]),
                )
                result = {
                    "told": npc_id,
                    "fact": fid,
                    "summary": f"You told {person_ref_token(npc_id)}: {format_belief_for_player(relayed[1])}",
                }
                if rec_reacts:
                    result["record_reactions"] = rec_reacts
                    result["summary"] = result["summary"] + " " + " ".join(r["summary"] for r in rec_reacts)

            elif atype == "promise_add":
                promisee = self.conn.execute("SELECT * FROM people WHERE id = ?", (params["to_person_id"],)).fetchone()
                promisee = self._validate_promise_add_live(
                    player,
                    promisee,
                    text=str(params.get("text") or ""),
                    due_at=params.get("due_at"),
                    sim_time=now,
                )
                next_num = int(get_meta(self.conn, "next_promise_num", "1") or "1")
                prom_id = f"prom-{next_num:04d}"
                safe_prom_text = protect_player_text(str(params["text"]))
                self.log.append(
                    sim_time=now,
                    event_type="promise_created",
                    actor_id=player["id"],
                    location_id=player["location_id"],
                    visibility="public",
                    payload={
                        "promise_id": prom_id,
                        "promiser_id": player["id"],
                        "promisee_id": params["to_person_id"],
                        "summary": safe_prom_text,
                        "due_at": params.get("due_at"),
                    },
                )
                result = {
                    "promise_id": prom_id,
                    "to": params["to_person_id"],
                    "text": safe_prom_text,
                    "summary": f"Recorded promise ({prom_id}) to {person_ref_token(promisee['id'])}: {safe_prom_text}",
                }
                from methuselah.appointments import attach_appointment_to_promise
                appt_meta = attach_appointment_to_promise(
                    self.conn,
                    self.log,
                    prom_id=prom_id,
                    player_row=player,
                    promisee_row=promisee,
                    promised_words=safe_prom_text,
                    due_at=params.get("due_at"),
                    sim_time=now,
                )
                if appt_meta is not None:
                    result["appointment"] = appt_meta

            elif atype == "job_take":
                jid = params["job_id"]
                job = self.conn.execute("SELECT * FROM jobs WHERE id = ?", (jid,)).fetchone()
                validate_job_take(self.conn, job, player_row=player, sim_time=now)
                if job["job_kind"] == "berth" and job["subject_id"]:
                    book_ship_berth(
                        self.conn,
                        self.log,
                        sim_time=now,
                        ship_id=job["subject_id"],
                        person_id=player["id"],
                        job_id=jid,
                        location_id=job["location_id"],
                    )
                else:
                    self.log.append(
                        sim_time=now,
                        event_type="job_taken",
                        actor_id=player["id"],
                        location_id=player["location_id"],
                        visibility="public",
                        payload={"job_id": jid, "person_id": player["id"]},
                    )
                    if job["job_kind"] == "shift" and int(job["duration_hours"]) > 0:
                        ensure_shift_completion_scheduled(
                            self.conn,
                            self.log,
                            job_id=jid,
                            person_id=player["id"],
                            sim_time=now,
                            remaining_minutes=int(job["duration_hours"]) * 60,
                        )
                    self.log.append(
                        sim_time=now,
                        event_type="person_job_changed",
                        actor_id=player["id"],
                        location_id=job["location_id"],
                        visibility="public",
                        payload={
                            "person_id": player["id"],
                            "title": job["title"],
                            "place_id": job["location_id"],
                            "pay": int(job["pay"]),
                        },
                    )
                loc_row = self.conn.execute("SELECT name FROM places WHERE id = ?", (job["location_id"],)).fetchone()
                loc_name = loc_row["name"] if loc_row else job["location_id"]
                if job["job_kind"] == "shift":
                    next_step = (
                        f"You are on shift at {loc_name}. Stay here and run `job work {jid}` "
                        f"(or wait {int(job['duration_hours'])}h) to finish the shift and earn {int(job['pay'])} scrip."
                    )
                elif job["job_kind"] == "delivery":
                    dest_id = job["destination_place_id"] or job["location_id"]
                    dest_row = self.conn.execute("SELECT name FROM places WHERE id = ?", (dest_id,)).fetchone()
                    dest_name = dest_row["name"] if dest_row else dest_id
                    rec_name = person_ref_token(job["recipient_id"]) if job["recipient_id"] else "the recipient"
                    due_note = f" before {format_human_time(job['due_at'])}" if job["due_at"] else ""
                    next_step = (
                        f"Walk to {dest_name} and talk to {rec_name} about the parcel (or run `job work {jid}`)"
                        f"{due_note} to complete delivery and earn {int(job['pay'])} scrip."
                    )
                elif job["job_kind"] == "berth":
                    ship_name = job["subject_id"] or "the ship"
                    if job["subject_id"]:
                        s_row = self.conn.execute("SELECT name FROM ships WHERE id = ?", (job["subject_id"],)).fetchone()
                        if s_row:
                            ship_name = s_row["name"]
                    next_step = (
                        f"You are signed onto {ship_name}'s crew at {loc_name}. "
                        f"Be ready before departure; {int(job['pay'])} scrip is paid automatically on return."
                    )
                else:
                    next_step = f"Go to {loc_name} and run `job work {jid}` to work this job."
                result = {
                    "job_id": jid,
                    "title": job["title"],
                    "kind": job["job_kind"],
                    "summary": f"Took {job['title']} ({int(job['pay'])} scrip).",
                    "next_step": next_step,
                }

            elif atype == "heir_name":
                heir_id = params["heir_id"]
                heir = self.conn.execute("SELECT * FROM people WHERE id = ?", (heir_id,)).fetchone()
                heir = self._validate_heir_name_live(player, heir)
                registered = player["location_id"] in CIVIC_HEIR_OFFICES
                result = improvise.confirm_heir_name(
                    self,
                    player=player,
                    heir=heir,
                    registered=registered,
                    now=now,
                )

            elif atype == "contract_offer":
                cid = params.get("contract_id")
                if cid:
                    row, contributors, _player_share = self._validate_existing_contract_offer_live(
                        player, cid, sim_time=now, require_visible=False
                    )
                    total = sum(int(c["amount"]) for c in contributors)
                    hold_acc = row["hold_account_id"] or f"hold:{cid}"
                    if total > 0:
                        ensure_account(
                            self.conn, self.log, sim_time=now, account_id=hold_acc,
                            owner_type="hold", owner_id=cid, name=f"Hold {cid}",
                        )
                        for c in contributors:
                            c_acc = str(c["account_id"])
                            c_amt = int(c["amount"])
                            use_credit = (
                                c_acc != player["id"]
                                and account_balance(self.conn, c_acc) < c_amt
                                and can_npc_cover_hold_commitment(self.conn, c_acc, c_amt)
                            )
                            pay_or_charge(
                                self.conn,
                                self.log,
                                sim_time=now,
                                from_account=c_acc,
                                to_account=hold_acc,
                                amount=c_amt,
                                description=f"Hold {c_amt} scrip for {cid}",
                                entry_type="contract_hold",
                                actor_id=player["id"],
                                location_id=player["location_id"],
                                allow_default=use_credit,
                            )
                    self.log.append(
                        sim_time=now,
                        event_type="contract_upserted",
                        actor_id=player["id"],
                        location_id=player["location_id"],
                        visibility="public",
                        payload={"contract_id": cid, "status": "offered"},
                    )
                    if row["expires_at"]:
                        # Pause wait right before expiry unless --through is passed
                        pause_time = add_duration(row["expires_at"], minutes=-30)
                        if pause_time <= now:
                            pause_time = row["expires_at"]
                        schedule_due_event(
                            self.log,
                            sim_time=now,
                            due_id=f"contract:{cid}:decision_pause",
                            due_time=pause_time,
                            priority=PRIORITY_CONTRACT - 1,
                            kind="decision_pause",
                            payload={"contract_id": cid},
                            needs_player_decision=True,
                            decision_reason=f"Contract '{cid}' offer is unsigned and expires at {row['expires_at']}",
                        )
                        schedule_due_event(
                            self.log,
                            sim_time=now,
                            due_id=f"contract:{cid}:expire",
                            due_time=row["expires_at"],
                            priority=PRIORITY_CONTRACT,
                            kind="contract_expiry",
                            payload={"contract_id": cid},
                        )
                    result = {"contract": self._format_contract(self.conn.execute("SELECT * FROM contracts WHERE id = ?", (cid,)).fetchone())}
                else:
                    cp_row = self.conn.execute("SELECT * FROM people WHERE id = ?", (params["counterparty_id"],)).fetchone()
                    self._validate_custom_contract_offer_live(
                        player,
                        cp_row,
                        title=params.get("title"),
                        amount=int(params.get("amount", 0)),
                        interest_pct=float(params.get("interest_pct", 0.0)),
                        payee=params.get("payee"),
                        due_at=params.get("due_at"),
                        sim_time=now,
                    )
                    created = offer_contract_now(
                        self.conn,
                        self.log,
                        sim_time=now,
                        proposer_id=player["id"],
                        counterparty_id=params["counterparty_id"],
                        title=params["title"],
                        amount=int(params.get("amount", 0)),
                        interest_pct=float(params.get("interest_pct", 0.0)),
                        payee_account_id=params.get("payee"),
                        due_at=params.get("due_at"),
                        terms_text=params.get("terms", ""),
                        location_id=player["location_id"],
                    )
                    if params.get("due_at"):
                        pause_time = add_duration(params["due_at"], minutes=-30)
                        if pause_time <= now:
                            pause_time = params["due_at"]
                        schedule_due_event(
                            self.log,
                            sim_time=now,
                            due_id=f"contract:{created['id']}:decision_pause",
                            due_time=pause_time,
                            priority=PRIORITY_CONTRACT - 1,
                            kind="decision_pause",
                            payload={"contract_id": created["id"]},
                            needs_player_decision=True,
                            decision_reason=f"Contract '{created['id']}' is due at {params['due_at']}",
                        )
                    result = {"contract": self._format_contract(self.conn.execute("SELECT * FROM contracts WHERE id = ?", (created["id"],)).fetchone())}

            elif atype == "contract_sign":
                cid = params["contract_id"]
                row = self.conn.execute("SELECT * FROM contracts WHERE id = ?", (cid,)).fetchone()
                row = self._validate_player_contract_sign_live(row, player, sim_time=now)
                if row["status"] == "available":
                    if row["contract_type"] == "crew-berth" and row["subject_id"]:
                        book_ship_berth(
                            self.conn,
                            self.log,
                            sim_time=now,
                            ship_id=row["subject_id"],
                            person_id=player["id"],
                            contract_id=cid,
                            pay=int(row["amount"] or 0),
                            location_id=player["location_id"],
                        )
                    self.log.append(
                        sim_time=now,
                        event_type="contract_signed",
                        actor_id=player["id"],
                        location_id=player["location_id"],
                        visibility="public",
                        payload={"contract_id": cid, "signer_id": player["id"]},
                    )
                else:
                    sign_contract_now(
                        self.conn,
                        self.log,
                        sim_time=now,
                        contract_id=cid,
                        signer_id=player["id"],
                        location_id=player["location_id"],
                    )
                result = {"contract": self._format_contract(self.conn.execute("SELECT * FROM contracts WHERE id = ?", (cid,)).fetchone())}

            elif atype == "act":
                if params.get("berth_ship_id"):
                    ship_id = params["berth_ship_id"]
                    act_id = params["action_id"]
                    cost_minutes = int(params.get("cost_minutes", 15))
                    ship_row = self._validate_berth_inspection_live(ship_id, player)
                    adv_b = spend_player_hours(
                        self,
                        activity="berth_inspection",
                        target_time=add_duration(now, minutes=cost_minutes),
                        check_body=True,
                        through=False,
                        stop_on_notices=False,
                        reason=f"act:{act_id}",
                        actor_id=player["id"],
                        expected_place=player["location_id"],
                    )
                    if adv_b.get("stopped_for_decision"):
                        raise RefusalError(adv_b.get("stop_reason") or "A pending decision must be resolved first")
                    now = adv_b["time"]
                    ship_after = self.conn.execute("SELECT * FROM ships WHERE id = ?", (ship_id,)).fetchone()
                    succeeded = bool(
                        adv_b.get("recheck_ok", True)
                        and ship_after is not None
                        and ship_after["status"] == "berthed"
                        and ship_after["berth_place_id"] == player["location_id"]
                    )
                    self.log.append(
                        sim_time=now,
                        event_type="action_executed",
                        actor_id=player["id"],
                        location_id=player["location_id"],
                        visibility="public",
                        payload={"situation_id": None, "action_id": act_id, "succeeded": succeeded},
                    )
                    if succeeded:
                        self._mark_lead_pointed(f"about:{ship_id}")
                        for srow in self.conn.execute("SELECT bindings_json FROM situations WHERE resolved = 0").fetchall():
                            sb = json.loads(srow["bindings_json"])
                            if any(b.get("type") == "ship" and b.get("id") == ship_id for b in sb.values()):
                                if "inspection_fact" in sb:
                                    self._mark_lead_pointed(f"fact:{sb['inspection_fact']['id']}")
                        repaired = bool(get_attribute(self.conn, ship_id, "seal_repaired", False))
                        if repaired:
                            summary = (
                                f"You inspect the hull and cargo door of {ship_after['name']} ({cost_minutes}m). "
                                f"The plating and newly fitted door gasket sit tight and evenly dogged."
                            )
                        else:
                            summary = (
                                f"You walk the berth apron beside {ship_after['name']} ({cost_minutes}m). "
                                f"In dock the cargo door sits closed behind its clamps; the tag stamped beside the "
                                f"coaming is dated before her last run. Check the public docket at the Port Office "
                                f"or ask the crew who sailed her."
                            )
                    else:
                        summary = f"Could not finish inspecting {ship_row['name']} ({adv_b.get('recheck_reason') or 'conditions changed'})."
                    result = {
                        "action_id": act_id,
                        "label": params.get("label") or act_id,
                        "succeeded": succeeded,
                        "minutes": cost_minutes,
                        "facts_learned": [],
                        "summary": summary,
                    }
                else:
                    sit_id = params["situation_id"]
                    act_id = params["action_id"]
                    sit, act, bindings, cost_money, cost_minutes = validate_action_at_confirm(
                        self.conn,
                        situation_id=sit_id,
                        action_id=act_id,
                        viewer_id=player["id"],
                        place_id=player["location_id"],
                        sim_time=now,
                    )

                    recheck_failed_reason: str | None = None
                    if cost_minutes > 0:
                        skills_mod.assert_body_available_for_activity(
                            self.conn,
                            player["id"],
                            activity=act.get("id", "that action"),
                            sim_time=now,
                            duration_minutes=cost_minutes,
                            allow_active_shift=False,
                            is_self=True,
                        )
                        adv_act = spend_player_hours(
                            self,
                            activity=act.get("id", "situation_act"),
                            target_time=add_duration(now, minutes=cost_minutes),
                            check_body=True,
                            allow_aboard_ship=True,
                            through=False,
                            stop_on_notices=False,
                            reason=f"act:{act_id}",
                            actor_id=player["id"],
                            expected_place=player["location_id"],
                            on_complete=lambda t: validate_action_at_confirm(
                                self.conn,
                                situation_id=sit_id,
                                action_id=act_id,
                                viewer_id=player["id"],
                                place_id=player["location_id"],
                                sim_time=t,
                            ),
                        )
                        if adv_act.get("stopped_for_decision"):
                            raise RefusalError(adv_act.get("stop_reason") or "A pending decision must be resolved first")
                        now = adv_act["time"]
                        if not adv_act.get("recheck_ok", True):
                            recheck_failed_reason = adv_act.get("recheck_reason") or "Conditions changed before completion"

                    # Optional chance roll (resolved and recorded in log, independent of log seq)
                    succeeded = recheck_failed_reason is None
                    if succeeded and act.get("chance") is not None:
                        seed = int(get_meta(self.conn, "seed", "1") or "1")
                        roll = deterministic_float(seed, sit_id, act_id, now)
                        succeeded = roll < float(act["chance"])
                        self.log.append(
                            sim_time=now,
                            event_type="chance_rolled",
                            actor_id=player["id"],
                            visibility="system",
                            payload={"domain": f"act:{act_id}", "seed": seed, "roll": roll, "succeeded": succeeded},
                        )

                    known_before = {c["fact_id"] for c in person_claims(self.conn, player["id"])}
                    bal_before = account_balance(self.conn, player["id"])
                    rendered_label = render_prose(act.get("label", act_id), bindings, self.conn, player["id"])

                    self.log.append(
                        sim_time=now,
                        event_type="action_executed",
                        actor_id=player["id"],
                        location_id=player["location_id"],
                        visibility="public",
                        payload={"situation_id": sit_id, "action_id": act_id, "succeeded": succeeded},
                    )
                    if succeeded:
                        for eff_idx, eff in enumerate(act.get("effects", [])):
                            execute_effect(
                                self.conn, self.log, eff,
                                sim_time=now, situation_id=sit_id, bindings=bindings, player_id=player["id"],
                                origin=f"act:{sit_id}:{act_id}", effect_ordinal=eff_idx,
                            )
                        from methuselah.records import on_action_executed
                        on_action_executed(
                            self.conn,
                            self.log,
                            situation_id=sit_id,
                            action_id=act_id,
                            player_id=str(player["id"]),
                            place_id=str(player["location_id"]),
                            sim_time=now,
                        )
                    facts_learned: list[dict[str, str]] = []
                    if succeeded:
                        seen_new: set[str] = set()
                        for cl in person_claims(self.conn, player["id"]):
                            fid = cl["fact_id"]
                            if fid not in known_before and fid not in seen_new:
                                seen_new.add(fid)
                                facts_learned.append({"fact": fid, "statement": str(cl["belief"])})
                    bal_after = account_balance(self.conn, player["id"])
                    bal_delta = bal_after - bal_before
                    time_bit = f" ({cost_minutes}m)" if cost_minutes > 0 else ""
                    if not succeeded:
                        fail_detail = f" ({recheck_failed_reason})" if recheck_failed_reason else ""
                        summary = (
                            f"Tried to {rendered_label[0].lower() + rendered_label[1:] if rendered_label else act_id}"
                            f"{time_bit}, but it did not succeed{fail_detail}."
                        )
                    else:
                        parts = [f"{rendered_label}{time_bit}."]
                        if bal_delta < 0:
                            parts.append(f"Spent {-bal_delta} scrip (balance: {bal_after} scrip).")
                        elif bal_delta > 0:
                            parts.append(f"Received {bal_delta} scrip (balance: {bal_after} scrip).")
                        if facts_learned:
                            learned_txt = " ".join(fl["statement"] for fl in facts_learned)
                            parts.append(f"Learned: {learned_txt}")
                        summary = " ".join(parts)
                    result = {
                        "action_id": act_id,
                        "label": rendered_label,
                        "succeeded": succeeded,
                        "minutes": cost_minutes,
                        "facts_learned": facts_learned,
                        "summary": summary,
                    }

            elif atype == "attempt":
                result = improvise.confirm_attempt(
                    self,
                    proposal_id=proposal_id,
                    params=params,
                    player=player,
                    now=now,
                )

            elif atype == "deed":
                result = deeds.perform_deed(self, deed=params["deed"], player=player, now=now)

            elif atype == "course_enroll":
                result = courses_mod.enroll_in_course(
                    self.conn,
                    self.log,
                    course_query=params["course_id"],
                    person_row=player,
                    sim_time=now,
                )

            elif atype == "course_exam":
                result = courses_mod.run_course_exam(
                    self.conn,
                    self.log,
                    course_query=params["course_id"],
                    person_row=player,
                    sim_time=now,
                    advance_fn=self._spend_station_hours_fn("course_exam"),
                )

            elif atype == "apprentice_ask":
                master = self.conn.execute("SELECT * FROM people WHERE id = ?", (params["master_id"],)).fetchone()
                if master is None or master["status"] != "alive":
                    raise RefusalError("That master is no longer available")
                m_loc, _ = effective_person_location(self.conn, master, now)
                if m_loc != player["location_id"]:
                    raise RefusalError(f"{person_ref_token(master['id'])} is no longer here")
                result = skills_mod.start_apprenticeship(
                    self.conn,
                    self.log,
                    master_row=master,
                    apprentice_row=player,
                    skill_id=params["skill_id"],
                    fee=int(params.get("fee", 0)),
                    sim_time=now,
                    location_id=player["location_id"],
                    player_is_master=False,
                )

            elif atype == "apprentice_take":
                apprentice = self.conn.execute("SELECT * FROM people WHERE id = ?", (params["apprentice_id"],)).fetchone()
                if apprentice is None or apprentice["status"] != "alive":
                    raise RefusalError("That person is no longer available")
                a_loc, _ = effective_person_location(self.conn, apprentice, now)
                if a_loc != player["location_id"]:
                    raise RefusalError(f"{person_ref_token(apprentice['id'])} is no longer here")
                result = skills_mod.start_apprenticeship(
                    self.conn,
                    self.log,
                    master_row=player,
                    apprentice_row=apprentice,
                    skill_id=params["skill_id"],
                    fee=0,
                    sim_time=now,
                    location_id=player["location_id"],
                    player_is_master=True,
                )

            elif atype == "unseal":
                if not is_save_sealed(self.conn):
                    raise RefusalError("This save is already unsealed")
                self.log.append(
                    sim_time=now,
                    event_type="campaign_unsealed",
                    actor_id=player["id"],
                    location_id=player["location_id"],
                    visibility="public",
                    payload={"by_player": by_player},
                )
                result = {
                    "unsealed": True,
                    "summary": "This save is now permanently unsealed. Storyteller views are enabled.",
                }

            elif atype == "life_choice":
                from methuselah.lives import _turn_shared_tiers

                if "friend" not in _turn_shared_tiers(self.conn, str(player["id"]), str(params["turn_id"])):
                    raise RefusalError("No such active life turn")
                result = resolve_life_turn_choice(
                    self.conn,
                    self.log,
                    player_id=player["id"],
                    turn_id=str(params["turn_id"]),
                    choice_id=str(params["choice_id"]),
                    sim_time=now,
                    place_id=player["location_id"],
                )

            elif atype == "request_do":
                from methuselah.details_and_requests import request_action_places

                req_id = str(params["request_id"])
                found = find_request_by_id(self.conn, req_id)
                if found is None:
                    raise RefusalError("Unknown request")
                npc_row, rd = found
                npc_loc, _ = effective_person_location(self.conn, npc_row, now)
                fetch_places = request_action_places(self.conn, rd)
                at_fetch_place = str(player["location_id"]) in fetch_places
                if npc_row["status"] != "alive" or npc_row["ship_id"] is not None:
                    raise RefusalError("The person who made that request is no longer here")
                if npc_loc != player["location_id"] and not at_fetch_place:
                    raise RefusalError("The person who made that request is no longer here")
                exp = player_request_exposure(self.conn, player["id"], req_id)
                if exp is None or exp["seen_via"] not in ("raised", "noticed"):
                    raise RefusalError("Unknown request")
                states = person_request_states(self.conn, str(npc_row["id"]), world=True)
                st = states.get(req_id)
                if st is not None and st["status"] in TERMINAL_REQUEST_STATUSES:
                    raise RefusalError(f"Request '{req_id}' is already {st['status']}")
                ok_cond, cond_reason = check_request_conditions(
                    self.conn,
                    npc_row,
                    rd,
                    player_id=player["id"],
                    place_id=player["location_id"],
                    sim_time=now,
                    check_schedule=False,
                )
                if not ok_cond:
                    raise RefusalError(f"Request '{req_id}' is no longer available ({cond_reason})")
                cost = rd.get("cost") if isinstance(rd.get("cost"), dict) else {}
                reward = rd.get("reward") if isinstance(rd.get("reward"), dict) else {}
                cost_money = int(cost.get("money", 0) or 0)
                cost_minutes = int(cost.get("minutes", 0) or 0)
                reward_money = int(reward.get("money", 0) or 0)
                trust_delta = int(reward.get("trust_delta", 0) or 0)
                if cost_money > 0 and account_balance(self.conn, player["id"]) < cost_money:
                    raise RefusalError(
                        f"Insufficient funds: need {cost_money} scrip, have {account_balance(self.conn, player['id'])} scrip"
                    )
                if cost_minutes > 0:
                    skills_mod.assert_body_available_for_activity(
                        self.conn,
                        player["id"],
                        activity=f"working on request '{req_id}'",
                        sim_time=now,
                        duration_minutes=cost_minutes,
                        allow_active_shift=False,
                        is_self=True,
                    )
                    adv_req = spend_player_hours(
                        self,
                        activity=f"request:{req_id}",
                        target_time=add_duration(now, minutes=cost_minutes),
                        check_body=True,
                        through=False,
                        stop_on_notices=False,
                        reason=f"request:{req_id}",
                        actor_id=player["id"],
                        expected_place=player["location_id"],
                    )
                    if adv_req.get("stopped_for_decision"):
                        raise RefusalError(adv_req.get("stop_reason") or "A pending decision must be resolved first")
                    now = adv_req["time"]
                if cost_money > 0:
                    pay_or_charge(
                        self.conn,
                        self.log,
                        sim_time=now,
                        from_account=player["id"],
                        to_account=str(npc_row["id"]),
                        amount=cost_money,
                        description=f"Request cost: {rd.get('title') or req_id}",
                        entry_type="payment",
                        actor_id=player["id"],
                        location_id=player["location_id"],
                    )
                paid_reward = 0
                if reward_money > 0:
                    npc_bal = account_balance(self.conn, str(npc_row["id"]))
                    paid_reward = min(reward_money, max(0, npc_bal))
                    if paid_reward > 0:
                        pay_or_charge(
                            self.conn,
                            self.log,
                            sim_time=now,
                            from_account=str(npc_row["id"]),
                            to_account=player["id"],
                            amount=paid_reward,
                            description=f"Request reward: {rd.get('title') or req_id}",
                            entry_type="payment",
                            actor_id=str(npc_row["id"]),
                            location_id=player["location_id"],
                        )
                if trust_delta != 0:
                    applied_td, _ = change_trust(
                        self.conn,
                        self.log,
                        sim_time=now,
                        npc_id=str(npc_row["id"]),
                        target_id=str(player["id"]),
                        delta=trust_delta,
                        note=f"Completed request: {rd.get('title') or req_id}",
                        location_id=player["location_id"],
                        source="request_completed",
                    )
                    trust_delta = applied_td
                outcomes = rd.get("outcomes") if isinstance(rd.get("outcomes"), dict) else {}
                done_line = str(outcomes.get("done") or f"Completed {rd.get('title') or req_id}.")
                self.log.append(
                    sim_time=now,
                    event_type="person_request_updated",
                    actor_id=player["id"],
                    location_id=player["location_id"],
                    visibility="public",
                    payload={
                        "request_id": req_id,
                        "person_id": str(npc_row["id"]),
                        "player_id": player["id"],
                        "status": "done",
                        "outcome_text": done_line,
                    },
                )
                eff_summary = apply_request_effects(
                    self.conn,
                    self.log,
                    npc_row=npc_row,
                    rd=rd,
                    player_id=player["id"],
                    place_id=player["location_id"],
                    sim_time=now,
                    outcome_kind="done",
                )
                result = {
                    "request_id": req_id,
                    "title": str(rd.get("title") or req_id),
                    "person": person_ref_token(str(npc_row["id"])),
                    "status": "done",
                    "outcome": done_line,
                    "cost": {"money": cost_money, "minutes": cost_minutes},
                    "reward": {"money": paid_reward, "trust_delta": trust_delta},
                    "effects": eff_summary,
                    "balance": account_balance(self.conn, player["id"]),
                    "summary": done_line,
                }

            elif atype == "salvage_strip":
                from methuselah import salvage as salvage_mod

                result = salvage_mod.execute_yard_strip(
                    self.conn,
                    self.log,
                    player_row=player,
                    lot_id=str(params["lot_id"]),
                    mode=str(params.get("mode", "careful")),
                    sim_time=now,
                    advance_fn=lambda target_t, reason="salvage_strip": spend_player_hours(
                        self,
                        activity="salvage_strip",
                        target_time=target_t,
                        check_body=True,
                        through=False,
                        stop_on_notices=False,
                        reason=reason,
                    ),
                )

            elif atype == "salvage_ticket":
                from methuselah import salvage as salvage_mod

                result = salvage_mod.execute_buy_ticket(
                    self.conn,
                    self.log,
                    player_row=player,
                    wreck_id=str(params["wreck_id"]),
                    sim_time=now,
                )

            elif atype == "salvage_launch":
                from methuselah import salvage as salvage_mod

                result = salvage_mod.execute_launch_run(
                    self.conn,
                    self.log,
                    player_row=player,
                    wreck_id=str(params["wreck_id"]),
                    sim_time=now,
                    advance_fn=lambda target_t, reason="salvage_launch": spend_player_hours(
                        self,
                        activity="salvage_launch",
                        target_time=target_t,
                        check_body=True,
                        allow_on_salvage=True,
                        through=False,
                        stop_on_notices=False,
                        reason=reason,
                    ),
                )

            elif atype == "salvage_work":
                from methuselah import salvage as salvage_mod

                result = salvage_mod.execute_work_compartment(
                    self.conn,
                    self.log,
                    player_row=player,
                    comp_id=str(params["compartment_id"]),
                    mode=str(params.get("mode", "careful")),
                    sim_time=now,
                    advance_fn=lambda target_t, reason="salvage_work": spend_player_hours(
                        self,
                        activity="salvage_work",
                        target_time=target_t,
                        check_body=True,
                        allow_on_salvage=True,
                        through=False,
                        stop_on_notices=False,
                        reason=reason,
                    ),
                    kill_player_fn=lambda player_id, cause, sim_time: person_dies(
                        self.conn,
                        self.log,
                        sim_time=sim_time,
                        person_id=player_id,
                        cause=cause,
                        official_cause=cause,
                    ),
                )

            elif atype == "salvage_decide":
                from methuselah import salvage as salvage_mod

                result = salvage_mod.execute_decide_find(
                    self.conn,
                    self.log,
                    player_row=player,
                    find_id=str(params["find_id"]),
                    choice_id=str(params["choice_id"]),
                    sim_time=now,
                )

            elif atype == "salvage_return":
                from methuselah import salvage as salvage_mod

                result = salvage_mod.execute_return_from_wreck(
                    self.conn,
                    self.log,
                    player_row=player,
                    sim_time=now,
                    advance_fn=lambda target_t, reason="salvage_return": spend_player_hours(
                        self,
                        activity="salvage_return",
                        target_time=target_t,
                        check_body=True,
                        allow_on_salvage=True,
                        through=False,
                        stop_on_notices=False,
                        reason=reason,
                    ),
                )

            # Cancel contract decision pause if contract was just signed
            if atype == "contract_sign":
                clear_contract_decision_stops(
                    self.log,
                    contract_id=params["contract_id"],
                    sim_time=self._current_time(),
                    reason="contract_signed",
                )

            evaluate_all_situations_resolutions(self.conn, self.log, sim_time=self._current_time())
            self._update_real_clock_anchor()
            out = {
                "proposal_id": proposal_id,
                "status": "confirmed",
                "by_player": by_player,
                "result": result,
                "time": self._current_time(),
            }
            return project_output_for_viewer(self.conn, self._player_id(), out, storyteller=False)

    def decline(self, proposal_id: str, *, by_player: str = "") -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            prop = lookup_viewer_proposal(self.conn, self._player_id(), proposal_id)
            if prop["status"] != "pending":
                raise RefusalError(f"Proposal {proposal_id} is already {prop['status']}")
            now = self._current_time()
            self.log.append(
                sim_time=now,
                event_type="proposal_declined",
                actor_id=self._player_id(),
                visibility="private",
                payload={"proposal_id": proposal_id, "by_player": by_player},
            )
            return {"proposal_id": proposal_id, "status": "declined", "time": now}

    # ---------- Fourteenth Additions: Per-Person Details & Personal Requests ----------

    def add_person_detail(self, person_query: str, *, subject: str, text: str) -> dict[str, Any]:
        """Validate and store a small invented personal detail on a resident or a crowd bystander.

        Never touches ledger, contracts, obligations, facts, or situations.
        """
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            assert_on_station_for_action(self.conn, str(player["id"]), action_label="record a personal detail on Ceres")
            now = self._current_time()
            q_low = (person_query or "").strip().lower()
            if q_low in ("bystander", "crowd", "passerby"):
                place_id = str(player["location_id"])
                place_row = self.conn.execute("SELECT * FROM places WHERE id = ?", (place_id,)).fetchone()
                from methuselah.crowds import crowd_for_place
                if place_row is None or crowd_for_place(self.conn, place_row, now) is None:
                    raise RefusalError("No public crowd is present here right now.")
                target_pid = f"bystander:{place_id}"
                subj, cleaned = validate_person_detail(
                    self.conn, person_id=target_pid, subject=subject, text=text
                )
                existing = person_details_list(self.conn, target_pid)
                for d in existing:
                    if d["subject"] == subj and d["text"].lower() == cleaned.lower():
                        return {
                            "bystander_place": place_id,
                            "detail": d,
                            "duplicate": True,
                            "time": now,
                        }
                next_det_num = int(get_meta(self.conn, "next_detail_num", "1") or "1")
                det_id = f"det-{next_det_num}"
                self.log.append(
                    sim_time=now,
                    event_type="person_detail_recorded",
                    actor_id=player["id"],
                    location_id=place_id,
                    visibility="public",
                    payload={
                        "detail_id": det_id,
                        "person_id": target_pid,
                        "player_id": player["id"],
                        "subject": subj,
                        "text": encode_stored_detail(cleaned),
                    },
                )
                self._update_real_clock_anchor()
                out = {
                    "bystander_place": place_id,
                    "detail": {
                        "id": det_id,
                        "subject": subj,
                        "text": cleaned,
                        "created_at": now,
                    },
                    "duplicate": False,
                    "time": now,
                }
                return project_output_for_viewer(self.conn, player["id"], out, storyteller=False)

            npc = self._resolve_person(person_query, prefer_here=True)
            if npc["id"] == player["id"]:
                raise RefusalError("Details are recorded for residents, not the player.")
            subj, cleaned = validate_person_detail(
                self.conn, person_id=str(npc["id"]), subject=subject, text=text
            )
            existing = person_details_list(self.conn, str(npc["id"]))
            for d in existing:
                if d["subject"] == subj and d["text"].lower() == cleaned.lower():
                    return {
                        "person": {"id": npc["id"], "ref": npc["opaque_ref"], "name": npc["name"]},
                        "detail": d,
                        "duplicate": True,
                        "time": now,
                    }
            next_det_num = int(get_meta(self.conn, "next_detail_num", "1") or "1")
            det_id = f"det-{next_det_num}"
            self.log.append(
                sim_time=now,
                event_type="person_detail_recorded",
                actor_id=player["id"],
                location_id=player["location_id"],
                visibility="public",
                payload={
                    "detail_id": det_id,
                    "person_id": str(npc["id"]),
                    "player_id": player["id"],
                    "subject": subj,
                    "text": encode_stored_detail(cleaned),
                },
            )
            self._update_real_clock_anchor()
            out = {
                "person": {"id": npc["id"], "ref": npc["opaque_ref"], "name": npc["name"]},
                "detail": {
                    "id": det_id,
                    "subject": subj,
                    "text": cleaned,
                    "created_at": now,
                },
                "duplicate": False,
                "time": now,
            }
            return project_output_for_viewer(self.conn, player["id"], out, storyteller=False)

    def list_person_details(self, person_query: str | None = None) -> dict[str, Any]:
        with self._read_tx():
            self._ensure_loaded()
            player = self._player_row()
            met_ids = met_person_ids(self.conn, player["id"])
            now = self._current_time()
            if person_query:
                if person_query.strip().lower() in ("bystander", "crowd", "passerby"):
                    place_id = str(player["location_id"])
                    out = {
                        "bystander_place": place_id,
                        "details": person_details_list(self.conn, f"bystander:{place_id}"),
                        "safe_subjects": list(SAFE_INVENTION_SUBJECTS),
                        "time": now,
                    }
                    return project_output_for_viewer(self.conn, player["id"], out, storyteller=False)
                npc = self._resolve_person(person_query, prefer_here=True)
                out = {
                    "person": {"id": npc["id"], "ref": npc["opaque_ref"], "name": npc["name"]},
                    "details": person_details_list(self.conn, str(npc["id"])),
                    "safe_subjects": list(SAFE_INVENTION_SUBJECTS),
                    "time": now,
                }
                return project_output_for_viewer(self.conn, player["id"], out, storyteller=False)
            items: list[dict[str, Any]] = []
            for prow in self.conn.execute("SELECT * FROM people WHERE is_player = 0 ORDER BY id ASC").fetchall():
                pid = str(prow["id"])
                if pid not in met_ids:
                    loc, _ = effective_person_location(self.conn, prow, now)
                    if prow["status"] != "alive" or loc != player["location_id"]:
                        continue
                dets = person_details_list(self.conn, pid)
                if dets:
                    items.append(
                        {
                            "person": pid if pid in met_ids else prow["opaque_ref"],
                            "name": prow["name"] if pid in met_ids else prow["opaque_ref"],
                            "details": dets,
                        }
                    )
            bystander_dets = person_details_list(self.conn, f"bystander:{player['location_id']}")
            res_out: dict[str, Any] = {
                "people": items,
                "safe_subjects": list(SAFE_INVENTION_SUBJECTS),
                "time": now,
            }
            if bystander_dets:
                res_out["bystanders"] = bystander_dets
            return project_output_for_viewer(
                self.conn,
                player["id"],
                res_out,
                storyteller=False,
            )

    def list_requests(self) -> dict[str, Any]:
        with self._read_tx():
            self._ensure_loaded()
            player = self._player_row()
            now = self._current_time()
            met_ids = met_person_ids(self.conn, player["id"])
            out_reqs: list[dict[str, Any]] = []
            for prow in self.conn.execute("SELECT * FROM people WHERE is_player = 0 ORDER BY id ASC").fetchall():
                pid = str(prow["id"])
                loc, _ = effective_person_location(self.conn, prow, now)
                here = prow["status"] == "alive" and loc == player["location_id"]
                for req in person_visible_requests(
                    self.conn,
                    prow,
                    viewer_id=player["id"],
                    place_id=player["location_id"] if here else None,
                    sim_time=now,
                    include_unraised=False,
                ):
                    req_copy = dict(req)
                    req_copy["person"] = pid if pid in met_ids else prow["opaque_ref"]
                    req_copy["person_name"] = prow["name"] if pid in met_ids else prow["opaque_ref"]
                    out_reqs.append(req_copy)
            return project_output_for_viewer(
                self.conn,
                player["id"],
                {"requests": out_reqs, "time": now},
                storyteller=False,
            )

    def propose_life_choice(self, turn_id: str, choice_id: str) -> dict[str, Any]:
        """Propose a player choice on a friend's active choice-bearing life turn."""
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            assert_on_station_for_action(self.conn, str(player["id"]), action_label="step into a resident's life turn")
            now = self._current_time()
            from methuselah.lives import closeness_tier_for_viewer, _turn_is_secret_blocked, _turn_shared_tiers

            row = self.conn.execute(
                "SELECT * FROM resident_life_turns WHERE turn_id = ? AND status = 'active'",
                (turn_id,),
            ).fetchone()
            if (
                row is None
                or _turn_is_secret_blocked(self.conn, player["id"], row)
                or "friend" not in _turn_shared_tiers(self.conn, str(player["id"]), turn_id)
            ):
                raise RefusalError("No such active life turn")
            npc_row = self.conn.execute("SELECT * FROM people WHERE id = ?", (str(row["person_id"]),)).fetchone()
            if npc_row is None or npc_row["status"] != "alive":
                raise RefusalError("That person is not available")
            npc_loc, _ = effective_person_location(self.conn, npc_row, now)
            if npc_loc != player["location_id"]:
                raise RefusalError("You need to be with them to do that")
            if closeness_tier_for_viewer(self.conn, player["id"], npc_row, now) != "friend":
                raise RefusalError("They have not opened up to you enough for that")
            facts = json.loads(row["facts_json"] or "{}")
            chosen = next((c for c in (facts.get("choices") or []) if str(c.get("id")) == choice_id), None)
            if chosen is None:
                raise RefusalError("Unknown choice for this situation")
            cost_money = int(chosen.get("cost_money", 0) or 0)
            if cost_money > 0 and account_balance(self.conn, player["id"]) < cost_money:
                raise RefusalError(
                    f"Insufficient funds: need {cost_money} scrip, have {account_balance(self.conn, player['id'])} scrip"
                )
            label = str(chosen.get("label") or choice_id)
            cost_s = f" (costs {cost_money} scrip)" if cost_money > 0 else ""
            summary = f"Step in for {person_ref_token(str(npc_row['id']))}: {label}{cost_s}"
            prop = self._create_proposal(
                action_type="life_choice",
                summary=summary,
                params={"turn_id": turn_id, "choice_id": choice_id, "person_id": str(npc_row["id"])},
                cost={"money": cost_money, "minutes": 0},
            )
            self._update_real_clock_anchor()
            out = {
                "proposal_id": prop["proposal_id"],
                "status": "pending",
                "action": "life_choice",
                "turn_id": turn_id,
                "choice_id": choice_id,
                "summary": summary,
                "cost": {"money": cost_money, "minutes": 0},
            }
            return project_output_for_viewer(self.conn, player["id"], out, storyteller=False)

    def propose_request_do(self, request_id: str) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            assert_on_station_for_action(self.conn, str(player["id"]), action_label="take on a resident's request")
            now = self._current_time()
            found = find_request_by_id(self.conn, request_id)
            if found is None:
                raise RefusalError("Unknown request")
            npc_row, rd = found
            # 7a: Check player exposure FIRST so unraised/unnoticed requests still refuse uniformly
            # with "Unknown request" without leaking existence, while already-known requests give a
            # truthful in-world explanation when the resident is elsewhere or unavailable!
            exp = player_request_exposure(self.conn, player["id"], str(rd["id"]))
            if exp is None or exp["seen_via"] not in ("raised", "noticed"):
                raise RefusalError("Unknown request")
            world_states = person_request_states(self.conn, str(npc_row["id"]), world=True)
            wst = world_states.get(str(rd["id"]))
            if exp["status"] in TERMINAL_REQUEST_STATUSES:
                raise RefusalError(f"That favour is already {exp['status']}.")
            if wst is not None and wst["status"] in TERMINAL_REQUEST_STATUSES:
                raise RefusalError(f"That favour is already {wst['status']}.")
            npc_loc, _ = effective_person_location(self.conn, npc_row, now)
            if npc_row["status"] != "alive" or npc_row["ship_id"] is not None:
                raise RefusalError(
                    resolve_person_tokens(
                        self.conn,
                        player["id"],
                        f"{person_ref_token(str(npc_row['id']))} is no longer here to take that back.",
                    )
                )
            from methuselah.details_and_requests import request_action_places

            fetch_places = request_action_places(self.conn, rd)
            at_fetch_place = str(player["location_id"]) in fetch_places
            if npc_loc != player["location_id"] and not at_fetch_place:
                pl_row = self.conn.execute("SELECT name FROM places WHERE id = ?", (npc_loc,)).fetchone()
                npc_place_name = str(pl_row["name"]) if pl_row is not None else str(npc_loc)
                walk_hint = ""
                try:
                    from methuselah.navigation import find_route_plan
                    plan = find_route_plan(self.conn, str(player["location_id"]), str(npc_loc), at_time=now, check_open=False)
                    walk_hint = f" ({plan['total_minutes']}m away)"
                except Exception:
                    pass
                raise RefusalError(
                    resolve_person_tokens(
                        self.conn,
                        player["id"],
                        f"{person_ref_token(str(npc_row['id']))} is not here right now—they are at {npc_place_name}{walk_hint}. "
                        f"Head back to {npc_place_name} to hand this over and settle up; nothing was spent yet.",
                    )
                )
            ok_cond, cond_reason = check_request_conditions(
                self.conn,
                npc_row,
                rd,
                player_id=player["id"],
                place_id=player["location_id"],
                sim_time=now,
                check_schedule=False,
            )
            if not ok_cond:
                raise RefusalError(cond_reason or "That favour is not open right now.")
            cost = rd.get("cost") if isinstance(rd.get("cost"), dict) else {}
            reward = rd.get("reward") if isinstance(rd.get("reward"), dict) else {}
            cost_money = int(cost.get("money", 0) or 0)
            cost_minutes = int(cost.get("minutes", 0) or 0)
            reward_money = int(reward.get("money", 0) or 0)
            if cost_minutes > 0:
                skills_mod.assert_body_available_for_activity(
                    self.conn,
                    player["id"],
                    activity=f"working on request '{rd['id']}'",
                    sim_time=now,
                    duration_minutes=cost_minutes,
                    allow_active_shift=False,
                    is_self=True,
                )
            if cost_money > 0 and account_balance(self.conn, player["id"]) < cost_money:
                raise RefusalError(
                    f"Insufficient funds: need {cost_money} scrip, have {account_balance(self.conn, player['id'])} scrip"
                )
            title = str(rd.get("title") or rd["id"])
            parts = []
            if cost_money > 0:
                parts.append(f"costs {cost_money} scrip")
            if cost_minutes > 0:
                parts.append(f"{cost_minutes}m")
            if reward_money > 0:
                parts.append(f"pays {reward_money} scrip")
            detail_s = f" ({', '.join(parts)})" if parts else ""
            summary = f"Complete request '{title}' for {person_ref_token(str(npc_row['id']))}{detail_s}"
            prop = self._create_proposal(
                action_type="request_do",
                summary=summary,
                params={"request_id": str(rd["id"]), "person_id": str(npc_row["id"])},
                cost={"money": cost_money, "minutes": cost_minutes},
            )
            self._update_real_clock_anchor()
            out = {
                "proposal_id": prop["proposal_id"],
                "status": "pending",
                "action": "request_do",
                "request_id": str(rd["id"]),
                "title": title,
                "summary": summary,
                "cost": {"money": cost_money, "minutes": cost_minutes},
                "reward": {"money": reward_money, "trust_delta": int(reward.get("trust_delta", 0) or 0)},
            }
            return project_output_for_viewer(self.conn, player["id"], out, storyteller=False)

    def resolve_request_direct(self, request_id: str, *, status: str) -> dict[str, Any]:
        """Refuse or mark failed an active/raised personal request so the resident remembers it."""
        if status not in ("refused", "failed"):
            raise RefusalError("Request status must be 'refused' or 'failed'")
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            assert_on_station_for_action(self.conn, str(player["id"]), action_label="resolve a resident's request")
            now = self._current_time()
            found = find_request_by_id(self.conn, request_id)
            if found is None:
                raise RefusalError("Unknown request")
            npc_row, rd = found
            npc_loc, _ = effective_person_location(self.conn, npc_row, now)
            # 7a: Cannot refuse or fail a request this player has never had raised or noticed.
            exp = player_request_exposure(self.conn, player["id"], str(rd["id"]))
            if exp is None or exp["seen_via"] not in ("raised", "noticed"):
                raise RefusalError("Unknown request")
            world_states = person_request_states(self.conn, str(npc_row["id"]), world=True)
            wst = world_states.get(str(rd["id"]))
            here = npc_row["status"] == "alive" and npc_loc == player["location_id"]
            if exp["status"] in TERMINAL_REQUEST_STATUSES:
                raise RefusalError(f"That request is already {exp['status']}.")
            if wst is not None and wst["status"] in TERMINAL_REQUEST_STATUSES:
                raise RefusalError(f"That request is already {wst['status']}.")
            ok_cond, _ = check_request_conditions(
                self.conn,
                npc_row,
                rd,
                player_id=player["id"],
                place_id=player["location_id"] if here else None,
                sim_time=now,
                check_schedule=False,
            )
            if not ok_cond and status == "failed":
                raise RefusalError("That request is no longer active.")
            outcomes = rd.get("outcomes") if isinstance(rd.get("outcomes"), dict) else {}
            outcome_text = str(outcomes.get(status) or f"Request '{rd.get('title') or rd['id']}' marked {status}.")
            self.log.append(
                sim_time=now,
                event_type="person_request_updated",
                actor_id=player["id"],
                location_id=player["location_id"],
                visibility="public",
                payload={
                    "request_id": str(rd["id"]),
                    "person_id": str(npc_row["id"]),
                    "player_id": player["id"],
                    "status": status,
                    "outcome_text": outcome_text,
                },
            )
            if status == "failed":
                npc_id_s = str(npc_row["id"])
                has_authored_trust = any(
                    isinstance(ef, dict)
                    and ef.get("type") == "adjust_trust"
                    and str(ef.get("person") or "") == npc_id_s
                    and str(ef.get("other") or "$player") in ("$player", str(player["id"]))
                    for ef in (rd.get("fail_effects") or [])
                )
                if not has_authored_trust:
                    change_trust(
                        self.conn,
                        self.log,
                        sim_time=now,
                        npc_id=npc_id_s,
                        target_id=player["id"],
                        delta=-8,
                        note=f"Request failed: {rd.get('title') or rd['id']}",
                        location_id=player["location_id"],
                        actor_id=npc_id_s,
                        visibility="private",
                        source="request_failed",
                    )
            eff_summary = apply_request_effects(
                self.conn,
                self.log,
                npc_row=npc_row,
                rd=rd,
                player_id=player["id"],
                place_id=player["location_id"],
                sim_time=now,
                outcome_kind=status,
            )
            self._update_real_clock_anchor()
            out = {
                "request_id": str(rd["id"]),
                "title": str(rd.get("title") or rd["id"]),
                "person": person_ref_token(str(npc_row["id"])),
                "status": status,
                "outcome": outcome_text,
                "effects": eff_summary,
                "time": now,
            }
            return project_output_for_viewer(self.conn, player["id"], out, storyteller=False)

    def answer_person_question(
        self, person_query: str, *, text: str, request_id: str | None = None
    ) -> dict[str, Any]:
        """Record the player's answer to a question a resident asked so that resident remembers it."""
        cleaned = " ".join((text or "").strip().split())
        if not cleaned:
            raise RefusalError("Answer text cannot be empty.")
        if len(cleaned) > 300:
            raise RefusalError("Answer text must be 300 characters or fewer.")
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            assert_on_station_for_action(self.conn, str(player["id"]), action_label="answer a resident's question")
            npc = self._resolve_person(person_query, prefer_here=True)
            now = self._current_time()
            validate_live_interaction(self.conn, player, npc, sim_time=now, verb="talk")
            chosen_req = pick_answerable_request(
                self.conn,
                npc,
                player_id=player["id"],
                place_id=player["location_id"],
                sim_time=now,
                request_id=request_id,
            )
            if request_id and chosen_req is None:
                raise RefusalError("Unknown request")
            asked = company.BY_ID.get(str(company.book(self.conn, str(npc["id"]), str(player["id"])).get("open") or "")) if chosen_req is None or not request_id else None
            if asked:
                chosen_req = None
            question_text = asked[1] if asked else str((chosen_req or {}).get("ask_player") or "A question they asked you")
            req_id_val = str(chosen_req["id"]) if chosen_req else None
            next_ans_num = int(get_meta(self.conn, "next_answer_num", "1") or "1")
            ans_id = f"ans-{next_ans_num}"
            self.log.append(
                sim_time=now,
                event_type="player_question_answered",
                actor_id=player["id"],
                location_id=player["location_id"],
                visibility="public",
                payload={
                    "answer_id": ans_id,
                    "person_id": str(npc["id"]),
                    "player_id": player["id"],
                    "request_id": req_id_val,
                    "question": question_text,
                    "answer": encode_stored_detail(cleaned),
                },
            )
            place_row = self.conn.execute("SELECT * FROM places WHERE id = ?", (player["location_id"],)).fetchone()
            taken = company.answered(self.conn, self.log, npc=npc, player_id=str(player["id"]), place=place_row, text=cleaned, now=now)
            self._update_real_clock_anchor()
            met_ids = met_person_ids(self.conn, player["id"])
            person_out = (
                {"id": npc["id"], "ref": npc["opaque_ref"], "name": npc["name"]}
                if str(npc["id"]) in met_ids
                else {
                    "ref": npc["opaque_ref"],
                    "name": skills_mod.describe_person_naturally(
                        self.conn, player["id"], str(npc["id"]), capitalize=False
                    ),
                }
            )
            out = {
                "answer_id": ans_id,
                "person": person_out,
                "request_id": req_id_val,
                "question": question_text,
                "answer": cleaned,
                "reaction": taken["does"],
                "time": now,
            }
            return project_output_for_viewer(self.conn, player["id"], out, storyteller=False)

    # ---------- Brief, History, Why, Ledger, Check, Rebuild ----------

    def status(self, *, include_suggestions: bool = False) -> dict[str, Any]:
        """Return one-screen player status (and optional three plain verb suggestions for `next`/`what can I do`)."""
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            pid = player["id"]
            now = self._current_time()
            place_id = player["location_id"]
            place = self.conn.execute("SELECT * FROM places WHERE id = ?", (place_id,)).fetchone()
            place_name = place["name"] if place else place_id
            money = account_balance(self.conn, pid)

            bunk_info = bunk_status_for_person(self.conn, player)
            bunk_place_id = bunk_info["place_id"]
            bunk_place_name = bunk_info["place_name"]
            nights_left = bunk_info["nights_left"]
            nightly_rate = bunk_info["nightly_rate"]
            overdue_nights = bunk_info["overdue_nights"]
            bunk_locked = bunk_info["locked"]
            bunk_warning = bunk_info["warning"]

            active_jobs_rows = self.conn.execute(
                "SELECT * FROM jobs WHERE status = 'active' AND holder_id = ? ORDER BY created_event_seq ASC",
                (pid,),
            ).fetchall()
            jobs_out: list[dict[str, Any]] = []
            due_items: list[dict[str, Any]] = []
            for j in active_jobs_rows:
                total_m = int(j["duration_hours"]) * 60
                worked_m = (
                    shift_attended_minutes(self.conn, j, pid, now)
                    if j["job_kind"] == "shift"
                    else int(j["minutes_worked"] or 0)
                )
                rem_m = max(0, total_m - worked_m) if j["job_kind"] == "shift" else 0
                jobs_out.append(
                    {
                        "id": j["id"],
                        "title": j["title"],
                        "kind": j["job_kind"],
                        "place": j["location_id"],
                        "destination": j["destination_place_id"],
                        "pay": int(j["pay"]),
                        "minutes_worked": worked_m,
                        "minutes_remaining": rem_m,
                        "due_at": j["due_at"],
                    }
                )
                if j["due_at"]:
                    due_items.append({"at": j["due_at"], "label": f"Job deadline: {j['title']}"})

            from methuselah.appointments import due_next_appointment_items
            appt_due = due_next_appointment_items(self.conn, pid)
            appt_ids_in_due = {item["appointment_id"] for item in appt_due}
            due_items.extend(appt_due)
            promises_out = view_promises(self.conn, pid, open_only=True, storyteller=False)["promises"]
            for pr in promises_out:
                if pr.get("due_at") and pr["id"] not in appt_ids_in_due:
                    due_items.append({"at": pr["due_at"], "label": f"Promise: {pr['text']}"})

            ledger_data = view_ledger(self.conn, pid, storyteller=False)
            debts_out = [d for d in ledger_data.get("debts", []) if d.get("status") == "open"]
            for d in debts_out:
                if d.get("due_at"):
                    due_items.append({"at": d["due_at"], "label": f"Debt: {d['remaining']} scrip ({d['reason']})"})

            contracts_data = view_contracts(self.conn, pid, storyteller=False)["contracts"]
            for c in contracts_data:
                if c.get("status") in ("offered", "active") and c.get("expires_at"):
                    due_items.append({"at": c["expires_at"], "label": f"Contract {c['title']} ({c['status']})"})

            if nights_left > 0 and player["bunk_paid_until"]:
                due_items.append(
                    {"at": player["bunk_paid_until"], "label": f"Bunk paid nights run out ({nights_left} left)"}
                )
            due_items.sort(key=lambda item: item["at"])

            out: dict[str, Any] = {
                "time": now,
                "game_minute": self._game_minute(),
                "place": {
                    "id": place_id,
                    "name": place_name,
                    "open_hours": format_open_hours(place["open_hours_json"]) if place else "24h",
                },
                "player": {
                    "id": pid,
                    "name": player["name"],
                    "money": money,
                    "heir": player["heir_id"],
                    "heir_registered": bool(player["heir_registered"]),
                },
                "bunk": {
                    "place_id": bunk_place_id,
                    "place_name": bunk_place_name,
                    "unit": bunk_info.get("unit"),
                    "nights_left": nights_left,
                    "nightly_rate": nightly_rate,
                    "overdue_nights": overdue_nights,
                    "locked": bunk_locked,
                    "warning": bunk_warning,
                },
                "living": living_status_for_person(self.conn, player),
                "jobs": jobs_out,
                "promises": promises_out,
                "debts": debts_out,
                "due_next": due_items[:5],
            }

            if include_suggestions:
                suggestions: list[str] = []
                # Purely verb/room-grounded suggestions, never plot hints
                for j in jobs_out:
                    if j["kind"] == "shift":
                        suggestions.append(f"job work {j['id']}  — work on your active shift")
                    elif j["kind"] == "delivery":
                        if j.get("destination") and j["destination"] != place_id:
                            sp = shortest_path(self.conn, place_id, j["destination"])
                            if sp and len(sp[1]) > 1:
                                suggestions.append(f"move {sp[1][1]}  — walk toward your delivery")
                        else:
                            suggestions.append(f"job work {j['id']}  — hand over your delivery")
                if bunk_place_id and nights_left <= 1:
                    suggestions.append(f"pay <bunk keeper> {nightly_rate} --for 'bunk night'  — pay for another bunk night")
                present = people_at_place(self.conn, place_id, now, exclude_id=pid)
                if present:
                    met_ids = met_person_ids(self.conn, pid)
                    first_p = present[0][0]
                    if first_p["id"] in met_ids:
                        p_target = first_p["name"]
                    else:
                        p_target = first_p["appearance"] or f"a resident in their {(int(first_p['age']) // 10) * 10}s"
                    suggestions.append(f"talk \"{p_target}\" --topic \"hello\"  — speak with {p_target}")
                if not jobs_out:
                    suggestions.append("job list  — see open shifts and deliveries")
                exits = self.conn.execute(
                    """
                    SELECT r.to_place_id, r.travel_minutes, p.name
                    FROM routes r JOIN places p ON p.id = r.to_place_id
                    WHERE r.from_place_id = ?
                    ORDER BY r.travel_minutes ASC, p.id ASC
                    LIMIT 1
                    """,
                    (place_id,),
                ).fetchall()
                if exits:
                    ex = exits[0]
                    suggestions.append(f"move {ex['to_place_id']}  — walk to {ex['name']} ({int(ex['travel_minutes'])}m)")
                suggestions.append("look  — check who is here, open hours, and exits")
                suggestions.append("ledger  — review your scrip and paid bunk nights")
                # Deduplicate while keeping order, take exactly 3
                deduped: list[str] = []
                for s in suggestions:
                    if s not in deduped:
                        deduped.append(s)
                    if len(deduped) == 3:
                        break
                out["suggestions"] = deduped
            return project_output_for_viewer(self.conn, pid, out, storyteller=False)

    def brief(self, *, storyteller: bool = False) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            require_unsealed_for_storyteller(self.conn, storyteller=storyteller)
            self._sync_real_clock_if_needed()
            player = self._player_row()
            out = view_brief(
                self.conn,
                player,
                self._current_time(),
                self._game_minute(),
                storyteller=storyteller,
            )
            return project_output_for_viewer(self.conn, player["id"], out, storyteller=storyteller)

    def why(self, fact_id: str, *, storyteller: bool = False) -> dict[str, Any]:
        self._sync_real_clock_for_read()
        with self._read_tx():
            self._ensure_loaded()
            require_unsealed_for_storyteller(self.conn, storyteller=storyteller)
            return view_why(self.conn, self._player_id(), fact_id, storyteller=storyteller)

    def history(
        self,
        *,
        about: str | None = None,
        search: str | None = None,
        storyteller: bool = False,
        limit: int = 200,
    ) -> dict[str, Any]:
        self._sync_real_clock_for_read()
        with self._read_tx():
            self._ensure_loaded()
            require_unsealed_for_storyteller(self.conn, storyteller=storyteller)
            return view_history(
                self.conn,
                self._player_id(),
                about=about,
                search=search,
                storyteller=storyteller,
                limit=limit,
            )

    def ledger(self, *, storyteller: bool = False) -> dict[str, Any]:
        self._sync_real_clock_for_read()
        with self._read_tx():
            self._ensure_loaded()
            require_unsealed_for_storyteller(self.conn, storyteller=storyteller)
            vid = self._player_id()
            out = view_ledger(self.conn, vid, storyteller=storyteller)
            return project_output_for_viewer(self.conn, vid, out, storyteller=storyteller)

    def check(self, *, storyteller: bool = False) -> dict[str, Any]:
        """Verify event hash chain, ledger, knowledge, obligations, work/lodging, appointments/queue, and rebuild equality."""
        with self._read_tx():
            self._ensure_loaded()
            require_unsealed_for_storyteller(self.conn, storyteller=storyteller)
            sealed = is_save_sealed(self.conn)
            checks, all_errors = saves.run_full_integrity_checks(self.conn, self.log)

            # Rebuild into a fresh in-memory SQLite DB and compare every derived table row-for-row!
            live_snap = snapshot_derived_state(self.conn)
            mem_conn = connect(":memory:")
            try:
                init_schema(mem_conn)
                mem_log = build_event_log(mem_conn)
                for ev in self.log.iter_events():
                    mem_log.apply_event(ev)
                rebuilt_snap = snapshot_derived_state(mem_conn)
            finally:
                mem_conn.close()

            rebuild_errors: list[str] = []
            for table, live_rows in live_snap.items():
                if rebuilt_snap.get(table) != live_rows:
                    rebuild_errors.append(
                        f"Derived table '{table}' differs from event-log rebuild "
                        f"(live={len(live_rows)} rows, rebuilt={len(rebuilt_snap.get(table, []))} rows)"
                    )

            checks["rebuild_matches_live"] = len(rebuild_errors) == 0
            all_errors = all_errors + rebuild_errors
            full_result = {
                "ok": len(all_errors) == 0,
                "event_count": self.log.last_seq(),
                "checks": checks,
                "errors": all_errors,
            }
            return view_check(full_result, storyteller=storyteller, sealed=sealed)

    def backup(self, destination: str | Path) -> dict[str, Any]:
        """Create a complete SQLite backup copy of the save file."""
        sealed = is_save_sealed(self.conn)
        try:
            res = saves.backup_save(self.conn, self.save_path, destination)
        except RefusalError as exc:
            if sealed:
                raise RefusalError(sanitize_maintenance_error(str(exc), sealed=True)) from exc
            raise
        return view_backup_result(res, sealed=sealed)

    def rebuild(self) -> dict[str, Any]:
        """Verify chain first, rebuild on a copy, validate, and replace the save only if valid."""
        sealed = is_save_sealed(self.conn)
        try:
            res = saves.safe_rebuild(self.conn, self.save_path, build_event_log_fn=build_event_log)
        except RefusalError as exc:
            if sealed:
                raise RefusalError(sanitize_maintenance_error(str(exc), sealed=True)) from exc
            raise
        return view_rebuild_result(res, sealed=sealed)

    def repair(self) -> dict[str, Any]:
        """Repair stuck self-owed obligations/debts or dead credit lines by appending clean merger events."""
        from methuselah.obligations import repair_save_obligations

        sealed = is_save_sealed(self.conn)
        chain_errs = self.log.verify_chain()
        if chain_errs:
            msg = f"Event log integrity check failed; cannot repair: {'; '.join(chain_errs[:3])}"
            raise RefusalError(sanitize_maintenance_error(msg, sealed=True) if sealed else msg)
        with self._write_tx():
            self._ensure_loaded()
            now = self._current_time()
            rep = repair_save_obligations(self.conn, self.log, sim_time=now)
        chk = self.check(storyteller=True)
        out = {
            "ok": bool(chk["ok"]),
            "repaired": bool(rep["repaired"]),
            "merged_obligations": rep["merged_obligations"],
            "merged_debts": rep["merged_debts"],
            "contracts_checked": rep["contracts_checked"],
            "cleared_dead_credits": rep["cleared_dead_credits"],
            "errors": chk.get("errors", []),
        }
        if sealed:
            return {
                "ok": out["ok"],
                "repaired": out["repaired"],
                "merged_count": len(out["merged_obligations"]) + len(out["merged_debts"]),
            }
        return out
