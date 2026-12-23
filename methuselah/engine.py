"""High-level Methuselah solo RPG simulation engine facade."""

from __future__ import annotations

from contextlib import contextmanager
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
    format_sim_time,
    parse_days_spec,
    parse_duration_seconds,
    parse_sim_time,
    parse_time_of_day_minutes,
    seconds_between,
)
from methuselah.content_loader import ContentValidationError, load_content_bundle
from methuselah.db import connect, init_schema, reset_derived_tables, snapshot_derived_state
from methuselah.events import EventLog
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
from methuselah.operations import (
    RefusalError,
    breach_ship_loss_contracts,
    cancel_contract_now,
    ensure_account,
    grant_claim,
    offer_contract_now,
    process_person_death,
    refund_hold_account,
    settle_ship_return_contracts,
    sign_contract_now,
    transfer_money,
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
from methuselah.situations import (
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
    instantiate_situation,
    list_available_actions,
    register_situation_handlers,
    render_prose,
    resolve_ref,
    trigger_default_outcome,
    validate_improvised_effects,
)
from methuselah.world import (
    effective_person_location,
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


def build_event_log(conn: sqlite3.Connection) -> EventLog:
    """Create an EventLog with all engine projectors registered."""
    log = EventLog(conn)
    register_ledger_handlers(log)
    register_knowledge_handlers(log)
    register_queue_handlers(log)
    register_world_handlers(log)
    register_situation_handlers(log)
    return log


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
        self.conn.close()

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
            self._advance_to(target, through=False, reason="real_clock")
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

    def _mark_lead_pointed(self, lead_key: str) -> None:
        pid = self._player_id()
        row = self.conn.execute(
            "SELECT 1 FROM pointed_leads WHERE observer_id = ? AND lead_key = ?",
            (pid, lead_key),
        ).fetchone()
        if row is None:
            self.log.append(
                sim_time=self._current_time(),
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
        q = query.strip()
        q_low = q.lower()
        player = self._player_row()
        here = player["location_id"]
        now = self._current_time()
        rows = self.conn.execute("SELECT * FROM people ORDER BY id ASC").fetchall()
        met_ids = {
            r["person_id"]
            for r in self.conn.execute(
                "SELECT person_id FROM met_people WHERE player_id = ?",
                (player["id"],),
            ).fetchall()
        }

        def _safe_label(r: sqlite3.Row) -> str:
            if r["id"] in met_ids:
                return f"{r['name']} ({r['appearance']})" if r["appearance"] else r["name"]
            return r["appearance"] or f"a resident in their {(int(r['age']) // 10) * 10}s"

        # 1. Exact ID
        for r in rows:
            if r["id"] == q or r["id"].lower() == q_low:
                return r
        # 2. Exact name
        for r in rows:
            if r["name"].lower() == q_low:
                return r
        # 3. Exact appearance / description match (preferring present)
        desc_exact = [r for r in rows if r["appearance"] and r["appearance"].lower() == q_low]
        if len(desc_exact) == 1:
            return desc_exact[0]
        if len(desc_exact) > 1 and prefer_here:
            here_only = [r for r in desc_exact if effective_person_location(self.conn, r, now)[0] == here]
            if len(here_only) == 1:
                return here_only[0]

        # 4. Article-stripped substring and token match on name / appearance / job_title (preferring present)
        q_core = re.sub(r"^(?:the|a|an)\s+", "", q_low).strip()
        stop_words = {"the", "a", "an", "of", "in", "at", "by", "on", "to", "with", "who", "is"}
        q_tokens = [w for w in re.findall(r"[a-z0-9]+", q_core) if w not in stop_words]

        def _matches(r: sqlite3.Row) -> bool:
            hay = " ".join(
                filter(None, [r["name"], r["appearance"], r["job_title"] or "", r["role"]])
            ).lower()
            if q_low in hay:
                return True
            if q_core and q_core in hay:
                return True
            if q_tokens and all(re.search(rf"\b{re.escape(tok)}", hay) for tok in q_tokens):
                return True
            return False

        here_matches = [
            r
            for r in rows
            if r["status"] == "alive"
            and r["id"] != player["id"]
            and effective_person_location(self.conn, r, now)[0] == here
            and _matches(r)
        ]
        if prefer_here and len(here_matches) == 1:
            return here_matches[0]
        if prefer_here and len(here_matches) > 1:
            descs = "; ".join(_safe_label(m) for m in here_matches[:5])
            raise RefusalError(f"'{query}' could mean more than one person here: {descs}")
        all_matches = [r for r in rows if _matches(r)]
        if len(all_matches) == 1:
            return all_matches[0]
        if len(all_matches) > 1:
            descs = "; ".join(_safe_label(m) for m in all_matches[:5])
            raise RefusalError(f"'{query}' could mean more than one person: {descs}")
        raise RefusalError(f"Unknown person: {query}")

    def _resolve_account_or_person(self, query: str) -> tuple[str, sqlite3.Row | None]:
        """Resolve a payment target to (account_id, person_row_or_None)."""
        q = query.strip()
        # Direct account match
        acc = self.conn.execute("SELECT id FROM accounts WHERE id = ?", (q,)).fetchone()
        if acc is not None:
            person = self.conn.execute("SELECT * FROM people WHERE id = ?", (q,)).fetchone()
            return acc["id"], person
        # Try person resolution by name/description
        try:
            person = self._resolve_person(q, prefer_here=True)
            return person["id"], person
        except RefusalError:
            pass
        # Try account by name substring
        rows = self.conn.execute("SELECT id, name FROM accounts ORDER BY id ASC").fetchall()
        matches = [r for r in rows if q.lower() == r["name"].lower() or q.lower() in r["name"].lower()]
        if len(matches) == 1:
            aid = matches[0]["id"]
            person = self.conn.execute("SELECT * FROM people WHERE id = ?", (aid,)).fetchone()
            return aid, person
        raise RefusalError(f"Unknown recipient: {query}")

    # ---------- Campaign creation (`new`) ----------

    def new_campaign(
        self,
        *,
        seed: int = 1,
        content_dir: str | Path = "content",
        clock_mode: str = "real",
        player_name: str = "Kash",
        recast: bool = False,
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

            # Determine player id and start place
            player_def = next(
                (p for p in bundle["people"] if p.get("is_player") or p["id"] == bundle.get("player_id")),
                None,
            )
            player_id = player_def["id"] if player_def else (bundle.get("player_id") or "kash")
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

            # 2. Facts
            for fact in bundle["facts"]:
                self.log.append(
                    sim_time=start_time,
                    event_type="fact_recorded",
                    actor_id="system",
                    visibility="system" if fact.get("hidden", False) else "public",
                    payload={
                        "fact_id": fact["id"],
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
                bunk_days = p.get("bunk_paid_days")
                bunk_until = add_duration(start_time, days=int(bunk_days)) if bunk_days else None

                self.log.append(
                    sim_time=start_time,
                    event_type="person_added",
                    actor_id="system",
                    location_id=init_loc,
                    visibility="system",
                    payload={
                        "id": pid,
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
                        "bunk_paid_until": bunk_until,
                        "appearance": appearance,
                        "traits": p.get("traits", []),
                        "wants": p.get("wants", []),
                        "skills": p.get("skills", []),
                        "tags": p.get("tags", []),
                        "topics": p.get("topics", []),
                        "schedules": sched_rows,
                        "relationships": p.get("relationships", []),
                    },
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
                        "name": player_name,
                        "age": 28,
                        "home": bunk_place or start_place,
                        "start_place": start_place,
                        "job": op_player.get("job"),
                        "money": int(op_player.get("money", 212)),
                        "bunk_place": bunk_place or start_place,
                        "bunk_paid_days": int(op_player.get("bunk_nights_paid", 6)),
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
                self.log.append(
                    sim_time=start_time,
                    event_type="ledger_posted",
                    actor_id="system",
                    visibility="system",
                    payload={
                        "entry_type": "opening",
                        "description": "Initial world balances",
                        "lines": opening_lines,
                    },
                )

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

            # 5. Seed Jobs (explicit content jobs + standard dock counter shift / open ship berths)
            seeded_job_ids: set[str] = set()
            for j in bundle.get("jobs", []):
                jid = j["id"]
                seeded_job_ids.add(jid)
                due_at = j.get("due_at")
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
                        "due_at": due_at,
                        "destination_place_id": j.get("destination_place_id"),
                        "recipient_id": j.get("recipient_id"),
                        "notes": j.get("notes", ""),
                    },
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
                                "duration_hours": 24 * 63,
                                "job_kind": "berth",
                                "subject_id": ship["id"],
                                "notes": b.get("note", ""),
                            },
                        )
                        seeded_job_ids.add(jid)

            # 6. Routine NPC schedules are computed on read via effective_person_location (not logged on due_events).

            # 7. Instantiate situations
            for sit_tpl in bundle["situations"]:
                instantiate_situation(
                    self.conn,
                    self.log,
                    sit_tpl,
                    sim_time=start_time,
                    seed=int(seed),
                    recast=recast,
                )

            self._update_real_clock_anchor()

        return {
            "seed": int(seed),
            "clock": clock_mode,
            "time": start_time,
            "game_minute": 0,
            "player": player_id,
            "place": start_place,
            "opening": opening.get("text", ""),
        }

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

    def _process_due_event(self, ev: dict[str, Any]) -> None:
        due_time = ev["due_time"]
        kind = ev["kind"]
        p = ev["payload"]

        sp_name = "sp_due_event"
        self.conn.execute(f"SAVEPOINT {sp_name}")
        try:
            mark_due_event_fired(self.log, sim_time=due_time, due_id=ev["id"])
            self._execute_due_event_body(ev, due_time, kind, p)
            self.conn.execute(f"RELEASE SAVEPOINT {sp_name}")
        except (RefusalError, ValueError) as exc:
            self.conn.execute(f"ROLLBACK TO SAVEPOINT {sp_name}")
            self.conn.execute(f"RELEASE SAVEPOINT {sp_name}")
            mark_due_event_failed(
                self.log,
                sim_time=due_time,
                due_id=ev["id"],
                kind=kind,
                reason=str(exc),
            )

    def _execute_due_event_body(self, ev: dict[str, Any], due_time: str, kind: str, p: dict[str, Any]) -> None:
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

        if kind == "ship_carrier_depart":
            sid = p["ship_id"]
            cycle_hours = int(p["cycle_hours"])
            in_dock_hours = int(p["in_dock_hours"])
            voyage_h = max(24, cycle_hours - in_dock_hours)
            arrive_time = add_duration(due_time, hours=voyage_h)
            self.log.append(
                sim_time=due_time,
                event_type="ship_departed",
                actor_id="system",
                visibility="public",
                payload={"ship_id": sid, "expected_return_at": arrive_time},
            )
            schedule_due_event(
                self.log,
                sim_time=due_time,
                due_id=f"ship:{sid}:arrive:{p['cycle_index']}",
                due_time=arrive_time,
                priority=PRIORITY_SHIP,
                kind="ship_carrier_arrive",
                payload=p,
            )
            return

        if kind == "ship_carrier_arrive":
            sid = p["ship_id"]
            next_idx = int(p["cycle_index"]) + 1
            next_dep = add_duration(due_time, hours=int(p["in_dock_hours"]))
            self.log.append(
                sim_time=due_time,
                event_type="ship_arrived",
                actor_id="system",
                visibility="public",
                payload={"ship_id": sid, "status": "berthed", "condition": "nominal"},
            )
            schedule_due_event(
                self.log,
                sim_time=due_time,
                due_id=f"ship:{sid}:depart:{next_idx}",
                due_time=next_dep,
                priority=PRIORITY_SHIP,
                kind="ship_carrier_depart",
                payload={
                    "ship_id": sid,
                    "cycle_index": next_idx,
                    "cycle_hours": int(p["cycle_hours"]),
                    "in_dock_hours": int(p["in_dock_hours"]),
                },
            )
            return

        if kind == "contract_expiry":
            cid = p["contract_id"]
            row = self.conn.execute("SELECT status FROM contracts WHERE id = ?", (cid,)).fetchone()
            if row and row["status"] == "offered":
                cancel_contract_now(
                    self.conn,
                    self.log,
                    sim_time=due_time,
                    contract_id=cid,
                    actor_id="system",
                    reason="offer_expired",
                )
            return

        if kind == "estate_release":
            hold_acc = p["hold_account_id"]
            heir_id = p["heir_id"]
            bal = account_balance(self.conn, hold_acc)
            if bal > 0:
                heir_row = self.conn.execute(
                    "SELECT status FROM people WHERE id = ?",
                    (heir_id,),
                ).fetchone()
                dest = heir_id if (heir_row and heir_row["status"] == "alive") else "public-auction"
                transfer_money(
                    self.conn,
                    self.log,
                    sim_time=due_time,
                    from_account=hold_acc,
                    to_account=dest,
                    amount=bal,
                    description=f"Delayed 10-day probate estate release from {p['deceased_name']}",
                    entry_type="inheritance",
                    actor_id="system",
                )
            return

        if kind == "voyage_outcome":
            sid = p["ship_id"]
            ship = self.conn.execute("SELECT * FROM ships WHERE id = ?", (sid,)).fetchone()
            if ship is None or ship["status"] in ("grounded", "lost"):
                return
            seed = int(get_meta(self.conn, "seed", "1") or "1")
            repaired = bool(p.get("repaired"))
            roll = deterministic_float(seed, sid, "voyage_outcome", "repaired" if repaired else "unrepaired")
            threshold = 0.80 if repaired else 0.50
            returned = roll < threshold
            outcome = "returned" if returned else "overdue"
            self.log.append(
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
            berth = p.get("berth_place_id") or ship["berth_place_id"]
            port_place = "port-office" if self.conn.execute("SELECT 1 FROM places WHERE id = 'port-office'").fetchone() else berth
            if returned:
                self.log.append(
                    sim_time=due_time,
                    event_type="ship_arrived",
                    actor_id="system",
                    location_id=berth,
                    visibility="public",
                    payload={"ship_id": sid, "berth_place_id": berth, "condition": "nominal", "status": "arrived", "outcome": "returned"},
                )
                settle_ship_return_contracts(self.conn, self.log, sim_time=due_time, ship_id=sid, condition="nominal")
                if self.conn.execute("SELECT 1 FROM facts WHERE id = 'trace-margin-returned'").fetchone():
                    self.log.append(
                        sim_time=due_time,
                        event_type="trace_added",
                        actor_id="system",
                        location_id=port_place,
                        visibility="public",
                        payload={
                            "trace_id": f"trace-{sid}-returned",
                            "situation_id": p.get("situation_id"),
                            "place_id": port_place,
                            "channel": "filing",
                            "visibility": "public",
                            "title": f"Arrival logged: {ship['name']}",
                            "summary": f"{ship['name']} returned to Ceres after its nine-week run.",
                            "reveals_fact_id": "trace-margin-returned",
                        },
                    )
            else:
                self.log.append(
                    sim_time=due_time,
                    event_type="ship_lost",
                    actor_id="system",
                    visibility="public",
                    payload={"ship_id": sid, "reason": "Failed to return from voyage", "outcome": "overdue"},
                )
                from methuselah.situations import _kill_aboard_player_if_any
                _kill_aboard_player_if_any(self.conn, self.log, sim_time=due_time, ship_id=sid)
                breach_ship_loss_contracts(self.conn, self.log, sim_time=due_time, ship_id=sid)
                if self.conn.execute("SELECT 1 FROM facts WHERE id = 'trace-margin-overdue'").fetchone():
                    self.log.append(
                        sim_time=due_time,
                        event_type="trace_added",
                        actor_id="system",
                        location_id=port_place,
                        visibility="public",
                        payload={
                            "trace_id": f"trace-{sid}-overdue",
                            "situation_id": p.get("situation_id"),
                            "place_id": port_place,
                            "channel": "filing",
                            "visibility": "public",
                            "title": f"Overdue notice: {ship['name']}",
                            "summary": f"{ship['name']} is overdue and presumed lost in transit.",
                            "reveals_fact_id": "trace-margin-overdue",
                        },
                    )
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

        if kind == "situation_trace":
            fire_situation_trace(
                self.conn,
                self.log,
                sim_time=due_time,
                situation_id=p["situation_id"],
                trace_index=int(p["trace_index"]),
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

        if kind == "job_shift_complete":
            jid = p["job_id"]
            pid = p["person_id"]
            job = self.conn.execute("SELECT * FROM jobs WHERE id = ?", (jid,)).fetchone()
            holder = self.conn.execute("SELECT * FROM people WHERE id = ?", (pid,)).fetchone()
            if (
                job is None
                or holder is None
                or job["status"] != "active"
                or job["holder_id"] != pid
                or holder["status"] != "alive"
            ):
                return
            if holder["location_id"] != job["location_id"]:
                return
            pay = int(job["pay"])
            if pay > 0:
                transfer_money(
                    self.conn,
                    self.log,
                    sim_time=due_time,
                    from_account=job["employer_id"],
                    to_account=pid,
                    amount=pay,
                    description=f"Wages for {job['title']}",
                    entry_type="wages",
                    actor_id=job["employer_id"],
                    location_id=job["location_id"],
                    allow_default=True,
                )
            self.log.append(
                sim_time=due_time,
                event_type="job_worked",
                actor_id=pid,
                location_id=job["location_id"],
                visibility="public",
                payload={
                    "job_id": jid,
                    "hours": int(job["duration_hours"]),
                    "pay": pay,
                    "complete_job": not bool(job["repeatable"]),
                },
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

    def _advance_to(
        self,
        target_time: str,
        *,
        through: bool = False,
        reason: str = "wait",
    ) -> dict[str, Any]:
        """Advance clock to target_time by draining due_events in (due_time, priority, id) order."""
        start = self._current_time()
        processed = 0
        stopped_for_decision = False
        stop_reason: str | None = None

        while True:
            nxt = next_due_event(self.conn, up_to_time=target_time)
            if nxt is None:
                break
            if nxt["needs_player_decision"] and not through:
                stopped_for_decision = True
                stop_reason = nxt["decision_reason"] or f"Decision needed before {nxt['kind']}"
                if nxt["due_time"] > self._current_time():
                    self.log.append(
                        sim_time=nxt["due_time"],
                        event_type="time_advanced",
                        actor_id="system",
                        visibility="system",
                        payload={"from_time": self._current_time(), "to_time": nxt["due_time"], "reason": "decision_pause"},
                    )
                break
            self._process_due_event(nxt)
            processed += 1

        if not stopped_for_decision and target_time > self._current_time():
            self.log.append(
                sim_time=target_time,
                event_type="time_advanced",
                actor_id="system",
                visibility="system",
                payload={"from_time": self._current_time(), "to_time": target_time, "reason": reason},
            )

        return {
            "from_time": start,
            "time": self._current_time(),
            "game_minute": self._game_minute(),
            "events_processed": processed,
            "stopped_for_decision": stopped_for_decision,
            "stop_reason": stop_reason,
        }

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
                "place": player["location_id"],
                "money": account_balance(self.conn, player["id"]),
            }

    def help_info(self) -> dict[str, Any]:
        """Plain-language player help with zero spoilers."""
        return {
            "summary": "You can look around, walk to nearby places, talk to people, take jobs, trade scrip, make promises, check your records, or try your own ideas.",
            "commands": [
                {"command": "look", "description": "See where you are, who is here, open hours, and walking times."},
                {"command": "people", "description": "See who is here or who you know on Ceres."},
                {"command": "move <place>", "description": "Walk to a neighboring place by name or ID."},
                {"command": "wait <duration>", "description": "Let time pass (for example 30m, 4h, 2d, 12w). Add --through to pass pauses."},
                {"command": "talk <person> --topic <text>", "description": "Ask someone present about a topic in your own words."},
                {"command": "tell <person> --fact <id>", "description": "Share a fact you know with someone present (creates a proposal)."},
                {"command": "act [action]", "description": "List actions you can take here now, or propose one by ID or plain words."},
                {"command": "attempt --text <text> --effects <json>", "description": "Propose an improvised action using world rules."},
                {"command": "pay <person> <amount> --for <reason>", "description": "Propose paying scrip to someone."},
                {"command": "job list|take|work|quit", "description": "Inspect, accept, work, or leave jobs."},
                {"command": "contract show|offer|sign", "description": "Inspect, offer, or sign contracts."},
                {"command": "promise list|add|keep|break", "description": "Track commitments you have made."},
                {"command": "heir name <person>", "description": "Declare your heir (takes legal effect at the civic registry or port office)."},
                {"command": "confirm <id> / decline <id>", "description": "Approve or drop a pending proposal."},
                {"command": "history / why <fact> / ledger", "description": "Review what happened, how you learned a fact, and your accounts."},
            ],
        }

    def _public_traces_at(self, place_id: str | None = None) -> list[dict[str, Any]]:
        """Return only player-safe traces (public fact or already known by player)."""
        player_id = self._player_id()
        vis_facts = player_visible_fact_ids(self.conn, player_id)
        if place_id is not None:
            rows = self.conn.execute(
                "SELECT * FROM traces WHERE place_id = ? AND visibility = 'public' ORDER BY created_event_seq ASC",
                (place_id,),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM traces WHERE visibility = 'public' ORDER BY created_event_seq ASC"
            ).fetchall()

        out: list[dict[str, Any]] = []
        for r in rows:
            fid = r["reveals_fact_id"]
            if fid and fid not in vis_facts:
                continue
            out.append(
                {
                    "id": r["id"],
                    "place": r["place_id"],
                    "channel": r["channel"],
                    "title": r["title"],
                    "text": r["summary"],
                    "fact": fid,
                    "time": r["created_at"],
                }
            )
        return out

    def _player_facing_person_view(
        self,
        person_row: sqlite3.Row,
        met_ids: set[str],
        *,
        activity: str | None = None,
    ) -> dict[str, Any]:
        pid = person_row["id"]
        is_met = pid in met_ids
        desc = person_row["appearance"] or f"a resident in their {(int(person_row['age']) // 10) * 10}s"
        return {
            "id": pid,
            "display": person_row["name"] if is_met else desc,
            "name": person_row["name"] if is_met else None,
            "description": desc,
            "met": is_met,
            "activity": activity if activity is not None else person_row["activity"],
        }

    def look(self, *, target: str | None = None) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            place_id = player["location_id"]
            place = self.conn.execute("SELECT * FROM places WHERE id = ?", (place_id,)).fetchone()
            if place is None:
                return {
                    "time": self._current_time(),
                    "game_minute": self._game_minute(),
                    "place": {"id": place_id, "name": place_id, "description": "Aboard ship in transit.", "open_hours": "24h", "exits": []},
                    "people": [],
                    "ships": [],
                    "traces": [],
                }

            exit_rows = self.conn.execute(
                """
                SELECT r.to_place_id, r.travel_minutes, p.name, p.open_hours_json
                FROM routes r
                JOIN places p ON p.id = r.to_place_id
                WHERE r.from_place_id = ?
                ORDER BY r.travel_minutes ASC, p.id ASC
                """,
                (place_id,),
            ).fetchall()
            exits = [
                {
                    "to": er["to_place_id"],
                    "name": er["name"],
                    "minutes": int(er["travel_minutes"]),
                    "open_hours": format_open_hours(er["open_hours_json"]),
                }
                for er in exit_rows
            ]

            met_ids = {
                r["person_id"]
                for r in self.conn.execute(
                    "SELECT person_id FROM met_people WHERE player_id = ?",
                    (player["id"],),
                ).fetchall()
            }

            now = self._current_time()
            present = people_at_place(self.conn, place_id, now, exclude_id=player["id"])
            people_here = [self._player_facing_person_view(r, met_ids, activity=act) for r, _, act in present]

            ship_rows = self.conn.execute(
                "SELECT id, name, ship_kind, status, destination FROM ships WHERE berth_place_id = ? AND status IN ('berthed', 'arrived', 'grounded', 'docked') ORDER BY id ASC",
                (place_id,),
            ).fetchall()
            ships_here = [dict(s) for s in ship_rows]

            traces_here = self._public_traces_at(place_id)
            # Mark any public trace seen here as pointing to its fact
            for tr in traces_here:
                if tr.get("fact"):
                    self._mark_lead_pointed(f"fact:{tr['fact']}")

            result: dict[str, Any] = {
                "time": self._current_time(),
                "game_minute": self._game_minute(),
                "place": {
                    "id": place["id"],
                    "name": place["name"],
                    "district": place["district"],
                    "gravity_g": place["gravity_g"],
                    "description": place["description"],
                    "open_hours": format_open_hours(place["open_hours_json"]),
                    "exits": exits,
                },
                "people": people_here,
                "ships": ships_here,
                "traces": traces_here,
            }

            # In the first hour, include known_places from opening.json with walking times and open_hours
            if self._game_minute() <= 60:
                bundle = json.loads(get_meta(self.conn, "content_bundle_json", "{}") or "{}")
                opening = bundle.get("opening") or {}
                known_place_ids = opening.get("known_places") or []
                if known_place_ids:
                    known_places = []
                    for kpid in known_place_ids:
                        kp = self.conn.execute("SELECT * FROM places WHERE id = ?", (kpid,)).fetchone()
                        if kp is None:
                            continue
                        sp = shortest_path(self.conn, place_id, kpid)
                        known_places.append(
                            {
                                "id": kp["id"],
                                "name": kp["name"],
                                "minutes": sp[0] if sp else None,
                                "open_hours": format_open_hours(kp["open_hours_json"]),
                            }
                        )
                    result["known_places"] = known_places

            return result

    def people(self, *, show_all: bool = False) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            met_ids = {
                r["person_id"]
                for r in self.conn.execute(
                    "SELECT person_id FROM met_people WHERE player_id = ?",
                    (player["id"],),
                ).fetchall()
            }
            now = self._current_time()
            people_list = []
            if show_all:
                rows = self.conn.execute(
                    "SELECT * FROM people WHERE id != ? ORDER BY id ASC",
                    (player["id"],),
                ).fetchall()
                for r in rows:
                    loc, act = effective_person_location(self.conn, r, now)
                    view = self._player_facing_person_view(r, met_ids, activity=act)
                    view["status"] = r["status"]
                    if loc == player["location_id"]:
                        view["here"] = True
                    people_list.append(view)
            else:
                for r, _, act in people_at_place(self.conn, player["location_id"], now, exclude_id=player["id"]):
                    people_list.append(self._player_facing_person_view(r, met_ids, activity=act))
            return {
                "time": self._current_time(),
                "place": player["location_id"],
                "people": people_list,
            }

    def move(self, destination_query: str) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            if player["status"] != "alive":
                raise RefusalError("Cannot move while deceased")
            if player["ship_id"] is not None:
                raise RefusalError("Cannot walk away while aboard an underway ship")

            dest = self._resolve_place(destination_query)
            if dest["id"] == player["location_id"]:
                raise RefusalError(f"You are already at {dest['name']}")

            route = self.conn.execute(
                "SELECT travel_minutes FROM routes WHERE from_place_id = ? AND to_place_id = ?",
                (player["location_id"], dest["id"]),
            ).fetchone()
            if route is None:
                raise RefusalError(
                    f"{dest['name']} is not directly reachable from here; move via a connected exit"
                )

            minutes = int(route["travel_minutes"])
            arrival_time = add_duration(self._current_time(), minutes=minutes)
            open_ok, open_reason = is_place_open(dest, arrival_time)
            if not open_ok:
                raise RefusalError(open_reason)

            # Advance clock through travel time (processing any due events along the way)
            self._advance_to(arrival_time, through=True, reason=f"move:{dest['id']}")

            self.log.append(
                sim_time=self._current_time(),
                event_type="person_moved",
                actor_id=player["id"],
                location_id=dest["id"],
                visibility="public",
                payload={
                    "person_id": player["id"],
                    "from_place_id": player["location_id"],
                    "to_place_id": dest["id"],
                    "minutes": minutes,
                    "activity": "arrived",
                },
            )
            self._update_real_clock_anchor()
            return {
                "place": dest["id"],
                "name": dest["name"],
                "minutes": minutes,
                "time": self._current_time(),
                "game_minute": self._game_minute(),
            }

    def wait(self, duration_spec: str, *, through: bool = False) -> dict[str, Any]:
        try:
            seconds = parse_duration_seconds(duration_spec)
        except ValueError as exc:
            raise RefusalError(str(exc)) from exc
        if seconds <= 0:
            raise RefusalError("Wait duration must be positive")

        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            target = add_duration(self._current_time(), seconds=seconds)
            res = self._advance_to(target, through=through, reason=f"wait:{duration_spec}")
            self._update_real_clock_anchor()
            return res

    def talk(self, person_query: str, *, topic: str = "", storyteller: bool = False) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            npc = self._resolve_person(person_query, prefer_here=True)
            if npc["id"] == player["id"]:
                raise RefusalError("You cannot hold a conversation with yourself")
            if npc["status"] != "alive":
                raise RefusalError(f"{npc['name']} is not available to talk")
            now = self._current_time()
            npc_loc, npc_act = effective_person_location(self.conn, npc, now)
            if npc_loc != player["location_id"]:
                raise RefusalError(f"{npc['name']} is not here")

            woken_info: dict[str, Any] | None = None
            if "sleep" in npc_act.lower():
                prev_act = npc_act
                reaction = (
                    f"{npc['name']} stirs from sleep, blinking groggily and rubbing a hand over their face "
                    f"before focusing on you."
                )
                self.log.append(
                    sim_time=now,
                    event_type="person_woken",
                    actor_id=player["id"],
                    location_id=player["location_id"],
                    visibility="public",
                    payload={
                        "person_id": npc["id"],
                        "previous_activity": prev_act,
                        "reaction": reaction,
                    },
                )
                self.log.append(
                    sim_time=now,
                    event_type="person_override_set",
                    actor_id=npc["id"],
                    location_id=npc_loc,
                    visibility="system",
                    payload={
                        "person_id": npc["id"],
                        "location_id": npc_loc,
                        "activity": "awake, just woken",
                        "until": add_duration(now, minutes=15),
                    },
                )
                npc_act = "awake, just woken"
                woken_info = {
                    "person": npc["name"],
                    "previous_activity": prev_act,
                    "reaction": reaction,
                }

            self._mark_person_met(npc["id"])
            self._mark_lead_pointed(f"person:{npc['id']}")
            if topic:
                self._mark_lead_pointed(f"topic:{topic.lower()}")

            self.log.append(
                sim_time=now,
                event_type="dialogue_talked",
                actor_id=player["id"],
                location_id=player["location_id"],
                visibility="public",
                payload={"person_id": npc["id"], "topic": topic},
            )

            # 1. Evaluate conversational `topics` (VOCABULARY.md v5) against the FULL player utterance
            raw_topics = json.loads(npc["topics_json"] or "[]")
            claims = person_claims(self.conn, npc["id"])
            claims_by_fact: dict[str, list[dict[str, Any]]] = {}
            for cl in claims:
                claims_by_fact.setdefault(cl["fact_id"], []).append(cl)

            def _ask_matches(entry: dict[str, Any], asked: str) -> bool:
                asks = entry.get("ask") or []
                if not asked.strip():
                    return any(str(w).strip().lower() in ("", "self", "hello", "greeting") for w in asks)
                return any(topic_matches(str(w), asked) for w in asks)

            matched_topics: list[dict[str, Any]] = []
            gated_topic_facts: set[str] = set()
            held_back_topics: list[dict[str, Any]] = []
            shared: list[dict[str, Any]] = []
            seen_facts: set[str] = set()

            for entry in raw_topics:
                when_conds = entry.get("when", [{"type": "always"}])
                when_ok = evaluate_willing_when_conditions(
                    when_conds,
                    conn=self.conn,
                    npc_id=npc["id"],
                    player_id=player["id"],
                    asked_topic=topic,
                )
                rev = entry.get("reveals")
                if not when_ok:
                    if rev:
                        gated_topic_facts.add(str(rev))
                        held_back_topics.append(
                            {
                                "ask": entry.get("ask", []),
                                "reveals": rev,
                                "when": when_conds,
                            }
                        )
                    continue
                if not _ask_matches(entry, topic):
                    continue
                matched_topics.append(
                    {
                        "says": entry.get("says", ""),
                        "reveals": rev,
                        "_priority": (1 if rev else 0, max((len(str(w)) for w in (entry.get("ask") or []) if topic_matches(str(w), topic)), default=0)),
                    }
                )
                if rev and str(rev) not in seen_facts:
                    fid = str(rev)
                    if self.conn.execute("SELECT 1 FROM facts WHERE id = ?", (fid,)).fetchone() is not None:
                        npc_cl = claims_by_fact.get(fid, [None])[-1]
                        keep_priv = bool(npc_cl["keep_source_private"]) if npc_cl else False
                        belief_val = (
                            npc_cl["belief_bool"]
                            if (npc_cl and npc_cl["belief_bool"] is not None)
                            else (npc_cl["belief"] if npc_cl else None)
                        )
                        if person_knows(self.conn, npc["id"], fid):
                            grant_claim(
                                self.conn,
                                self.log,
                                sim_time=now,
                                person_id=player["id"],
                                fact_id=fid,
                                source_type="told_by",
                                source_person_id=npc["id"],
                                belief=belief_val,
                                keep_source_private=keep_priv,
                                visibility="private",
                                location_id=player["location_id"],
                            )
                        else:
                            grant_claim(
                                self.conn,
                                self.log,
                                sim_time=now,
                                person_id=player["id"],
                                fact_id=fid,
                                source_type=f"conversation:{npc['id']}",
                                belief=belief_val,
                                keep_source_private=keep_priv,
                                visibility="private",
                                location_id=player["location_id"],
                            )
                        seen_facts.add(fid)
                        self._mark_lead_pointed(f"fact:{fid}")
                        f_about = self.conn.execute("SELECT about_json, summary FROM facts WHERE id = ?", (fid,)).fetchone()
                        if f_about:
                            for about_id in json.loads(f_about["about_json"]):
                                self._mark_lead_pointed(f"about:{about_id}")
                        shared.append(
                            {
                                "fact": fid,
                                "statement": npc_cl["belief"] if npc_cl else (f_about["summary"] if f_about else fid),
                                "keep_source_private": keep_priv,
                            }
                        )

            # 2. Evaluate willing `knows` claims (skipping facts currently gated/deflected by guarded topics)
            held_back_claims: list[dict[str, Any]] = []
            for cl in claims:
                fid = cl["fact_id"]
                if fid in seen_facts:
                    continue
                if fid in gated_topic_facts:
                    held_back_claims.append(
                        {
                            "fact": fid,
                            "statement": cl["belief"],
                            "keep_source_private": bool(cl["keep_source_private"]),
                            "reason": "guarded_by_topic",
                        }
                    )
                    continue
                willing = evaluate_willing_when_conditions(
                    cl["willing_when"],
                    conn=self.conn,
                    npc_id=npc["id"],
                    player_id=player["id"],
                    asked_topic=topic,
                )
                if not willing:
                    held_back_claims.append(
                        {
                            "fact": fid,
                            "statement": cl["belief"],
                            "keep_source_private": bool(cl["keep_source_private"]),
                            "willing_when": cl["willing_when"],
                        }
                    )
                    continue
                seen_facts.add(fid)
                keep_priv = bool(cl["keep_source_private"])
                grant_claim(
                    self.conn,
                    self.log,
                    sim_time=now,
                    person_id=player["id"],
                    fact_id=fid,
                    source_type="told_by",
                    source_person_id=npc["id"],
                    belief=cl["belief_bool"] if cl["belief_bool"] is not None else cl["belief"],
                    keep_source_private=keep_priv,
                    visibility="private",
                    location_id=player["location_id"],
                )
                self._mark_lead_pointed(f"fact:{fid}")
                for about_id in cl.get("about", []):
                    self._mark_lead_pointed(f"about:{about_id}")
                shared.append(
                    {
                        "fact": fid,
                        "statement": cl["belief"],
                        "keep_source_private": keep_priv,
                    }
                )

            # 3. General player-safe material the storyteller can always voice (job, activity, place, open offers)
            place_row = self.conn.execute("SELECT * FROM places WHERE id = ?", (player["location_id"],)).fetchone()
            exit_rows = self.conn.execute(
                """
                SELECT r.to_place_id, r.travel_minutes, p.name, p.open_hours_json
                FROM routes r
                JOIN places p ON p.id = r.to_place_id
                WHERE r.from_place_id = ?
                ORDER BY r.travel_minutes ASC, p.id ASC
                """,
                (player["location_id"],),
            ).fetchall()
            open_jobs = self.conn.execute(
                """
                SELECT id, title, pay, duration_hours, job_kind, notes, employer_id, location_id
                FROM jobs
                WHERE status = 'open'
                  AND (employer_id = ? OR location_id = ?)
                ORDER BY id ASC
                """,
                (npc["id"], player["location_id"]),
            ).fetchall()
            offers = [
                {
                    "id": j["id"],
                    "title": j["title"],
                    "pay": int(j["pay"]),
                    "duration_hours": int(j["duration_hours"]),
                    "kind": j["job_kind"],
                    "notes": j["notes"],
                }
                for j in open_jobs
            ]
            if npc["id"] == "wanjiru-lindqvist":
                seen_offer_ids = {o["id"] for o in offers}
                for bj in self.conn.execute(
                    "SELECT id, title, pay, duration_hours, job_kind, notes FROM jobs WHERE status = 'open' AND job_kind = 'berth' ORDER BY id ASC"
                ).fetchall():
                    if bj["id"] not in seen_offer_ids:
                        offers.append(
                            {
                                "id": bj["id"],
                                "title": bj["title"],
                                "pay": int(bj["pay"]),
                                "duration_hours": int(bj["duration_hours"]),
                                "kind": bj["job_kind"],
                                "notes": bj["notes"],
                            }
                        )

            general: dict[str, Any] = {
                "job": npc["job_title"] or None,
                "activity": npc_act,
                "place": {
                    "id": place_row["id"],
                    "name": place_row["name"],
                    "open_hours": format_open_hours(place_row["open_hours_json"]),
                    "exits": [
                        {"to": er["to_place_id"], "name": er["name"], "minutes": int(er["travel_minutes"])}
                        for er in exit_rows
                    ],
                }
                if place_row
                else None,
                "offers": offers,
            }

            matched_topics.sort(key=lambda item: item["_priority"], reverse=True)
            matched_topics_out = [{"says": item["says"], "reveals": item["reveals"]} for item in matched_topics]

            # Auto-complete an active delivery job when talking to the recipient at the destination about the delivery
            delivery_completed: dict[str, Any] | None = None
            topic_low = topic.lower()
            delivery_words = ("parcel", "deliver", "delivery", "package", "wanjiru", "drop", "here")
            if not topic_low or any(w in topic_low for w in delivery_words):
                deliv_rows = self.conn.execute(
                    """
                    SELECT * FROM jobs
                    WHERE status = 'active' AND job_kind = 'delivery' AND holder_id = ?
                      AND destination_place_id = ?
                    ORDER BY created_event_seq ASC
                    """,
                    (player["id"], player["location_id"]),
                ).fetchall()
                for djob in deliv_rows:
                    if djob["recipient_id"] and djob["recipient_id"] != npc["id"]:
                        continue
                    if djob["due_at"] and now > djob["due_at"]:
                        continue
                    pay = int(djob["pay"])
                    if pay > 0:
                        transfer_money(
                            self.conn,
                            self.log,
                            sim_time=now,
                            from_account=djob["employer_id"],
                            to_account=player["id"],
                            amount=pay,
                            description=f"Delivery payment for {djob['title']}",
                            entry_type="wages",
                            actor_id=djob["employer_id"],
                            location_id=player["location_id"],
                            allow_default=True,
                        )
                    self.log.append(
                        sim_time=now,
                        event_type="job_worked",
                        actor_id=player["id"],
                        location_id=player["location_id"],
                        visibility="public",
                        payload={"job_id": djob["id"], "hours": 0, "minutes": 0, "pay": pay, "complete_job": True},
                    )
                    self.log.append(
                        sim_time=now,
                        event_type="person_job_changed",
                        actor_id=player["id"],
                        visibility="public",
                        payload={"person_id": player["id"], "title": None, "place_id": None, "pay": 0},
                    )
                    delivery_completed = {
                        "job_id": djob["id"],
                        "title": djob["title"],
                        "recipient": npc["name"],
                        "pay": pay,
                    }
                    break

            evaluate_all_situations_resolutions(self.conn, self.log, sim_time=now)
            resp: dict[str, Any] = {
                "person": {
                    "id": npc["id"],
                    "name": npc["name"],
                    "appearance": npc["appearance"],
                    "activity": npc_act,
                },
                "topic": topic,
                "topics": matched_topics_out,
                "shared": shared,
                "general": general,
                "time": now,
            }
            if woken_info is not None:
                resp["woken"] = woken_info
            if delivery_completed is not None:
                resp["delivery_completed"] = delivery_completed
            if storyteller:
                rel_row = self.conn.execute(
                    "SELECT trust FROM relationships WHERE person_id = ? AND target_id = ?",
                    (npc["id"], player["id"]),
                ).fetchone()
                resp["storyteller_only"] = {
                    "holding_back": held_back_claims,
                    "gated_topics": held_back_topics,
                    "wants": json.loads(npc["wants_json"] or "[]"),
                    "trust_toward_player": int(rel_row["trust"]) if rel_row else 0,
                }
            return resp

    def record(self, *, with_person: str, text: str) -> dict[str, Any]:
        """Record a freeform transcript entry only. Never changes money, facts, or contracts."""
        if not text.strip():
            raise RefusalError("Transcript text cannot be empty")
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            npc = self._resolve_person(with_person, prefer_here=True)
            now = self._current_time()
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
                "with": npc["id"],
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
        return out

    def propose_pay(self, recipient_query: str, amount: int, *, reason: str) -> dict[str, Any]:
        if amount <= 0:
            raise RefusalError("Payment amount must be positive")
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            acc_id, person = self._resolve_account_or_person(recipient_query)
            if acc_id == player["id"]:
                raise RefusalError("Cannot pay yourself")
            if acc_id.startswith(("hold:", "escrow:")):
                raise RefusalError("Only contract operations may touch hold or escrow accounts")
            if person is not None:
                if person["status"] == "dead":
                    raise RefusalError(f"{person['name']} cannot receive payment")
                # Present person OR paying by named account/name from anywhere (Fourth additions)
                is_named = (
                    recipient_query.strip().lower() == person["id"].lower()
                    or recipient_query.strip().lower() == person["name"].lower()
                )
                if effective_person_location(self.conn, person, self._current_time())[0] != player["location_id"] and not is_named:
                    raise RefusalError(f"{person['name']} is not here")
            bal = account_balance(self.conn, player["id"])
            if bal < amount:
                raise RefusalError(f"Insufficient funds: have {bal} scrip, need {amount}")
            target_label = person["name"] if person else acc_id
            require_present = person is not None and not (
                recipient_query.strip().lower() == person["id"].lower()
                or recipient_query.strip().lower() == person["name"].lower()
            )
            return self._create_proposal(
                action_type="pay",
                summary=f"Pay {amount} scrip to {target_label} for: {reason}",
                params={"to_account": acc_id, "amount": amount, "reason": reason, "require_present": require_present},
                cost={"money": amount, "minutes": 0},
            )

    def propose_tell(self, person_query: str, *, fact_id: str, reveal_source: bool = False) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            # Pre-lookup visibility filter BEFORE checking fact details:
            # unknown ID and unlearned hidden ID produce the exact same refusal!
            fact = player_visible_fact_lookup(self.conn, player["id"], fact_id)
            if fact is None or not person_knows(self.conn, player["id"], fact_id):
                raise RefusalError("Unknown fact")
            npc = self._resolve_person(person_query, prefer_here=True)
            if npc["id"] == player["id"]:
                raise RefusalError("Cannot tell yourself")
            if npc["status"] != "alive":
                raise RefusalError(f"{npc['name']} is not available")
            if effective_person_location(self.conn, npc, self._current_time())[0] != player["location_id"]:
                raise RefusalError(f"{npc['name']} is not here")
            return self._create_proposal(
                action_type="tell",
                summary=f"Disclose {fact_id} to {npc['name']}",
                params={"to_person_id": npc["id"], "fact_id": fact_id, "reveal_source": reveal_source},
                cost={"money": 0, "minutes": 0},
            )

    def propose_promise_add(self, *, to_person: str, text: str, due: str | None = None) -> dict[str, Any]:
        if not text.strip():
            raise RefusalError("Promise text cannot be empty")
        due_at = None
        if due:
            try:
                parse_duration_seconds(due)
            except ValueError as exc:
                raise RefusalError(str(exc)) from exc
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            npc = self._resolve_person(to_person, prefer_here=True)
            if npc["id"] == player["id"]:
                raise RefusalError("Cannot make a promise to yourself")
            if due:
                due_at = add_duration_spec(self._current_time(), due)
            return self._create_proposal(
                action_type="promise_add",
                summary=f"Promise {npc['name']}: {text}",
                params={"to_person_id": npc["id"], "text": text, "due_at": due_at},
                cost={"money": 0, "minutes": 0},
            )

    def resolve_promise(self, promise_id: str, *, status: str, note: str = "") -> dict[str, Any]:
        if status not in ("kept", "broken"):
            raise RefusalError(f"Invalid promise status: {status}")
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            row = self.conn.execute("SELECT * FROM promises WHERE id = ?", (promise_id,)).fetchone()
            if row is None:
                raise RefusalError(f"Unknown promise: {promise_id}")
            if row["status"] != "open":
                raise RefusalError(f"Promise {promise_id} is already {row['status']}")
            now = self._current_time()
            self.log.append(
                sim_time=now,
                event_type="promise_resolved",
                actor_id=self._player_id(),
                visibility="public",
                payload={"promise_id": promise_id, "status": status, "note": note},
            )
            delta = 10 if status == "kept" else -15
            self.log.append(
                sim_time=now,
                event_type="relationship_updated",
                actor_id=row["promisee_id"],
                visibility="private",
                payload={
                    "person_id": row["promisee_id"],
                    "target_id": row["promiser_id"],
                    "trust_delta": delta,
                    "note": f"Promise {status}: {row['summary']}",
                },
            )
            return {"promise_id": promise_id, "status": status, "time": now}

    def promise_list(self, *, open_only: bool = False) -> dict[str, Any]:
        self._sync_real_clock_for_read()
        with self._read_tx():
            self._ensure_loaded()
            if open_only:
                rows = self.conn.execute("SELECT * FROM promises WHERE status = 'open' ORDER BY created_event_seq ASC").fetchall()
            else:
                rows = self.conn.execute("SELECT * FROM promises ORDER BY created_event_seq ASC").fetchall()
            return {
                "promises": [
                    {
                        "id": r["id"],
                        "by": r["promiser_id"],
                        "to": r["promisee_id"],
                        "text": r["summary"],
                        "status": r["status"],
                        "due_at": r["due_at"],
                        "created_at": r["created_at"],
                    }
                    for r in rows
                ]
            }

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
            job = self._resolve_job(job_id, status="open")
            actual_id = job["id"]
            if job["job_kind"] == "berth" and job["subject_id"]:
                ship = self.conn.execute("SELECT status, name FROM ships WHERE id = ?", (job["subject_id"],)).fetchone()
                if ship is not None and ship["status"] not in ("berthed", "docked"):
                    raise RefusalError(f"{ship['name']} is not berthed and cannot take new hands (status: {ship['status']})")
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
            if job_id:
                row = self._resolve_job(job_id, status="active", holder_id=player["id"])
            else:
                row = self.conn.execute(
                    "SELECT * FROM jobs WHERE holder_id = ? AND status = 'active' ORDER BY created_event_seq ASC LIMIT 1",
                    (player["id"],),
                ).fetchone()
            if row is None:
                raise RefusalError("You have no active job to quit")
            if row["job_kind"] == "berth" and row["subject_id"] and player["ship_id"] == row["subject_id"]:
                raise RefusalError("You cannot quit a berth while already underway aboard ship")
            now = self._current_time()
            cancel_pending_by_prefix(
                self.conn, self.log, sim_time=now, prefix=f"job:{row['id']}:shift:", reason="job_quit"
            )
            self.log.append(
                sim_time=now,
                event_type="job_ended",
                actor_id=player["id"],
                location_id=player["location_id"],
                visibility="public",
                payload={"job_id": row["id"], "status": "open", "reason": "quit"},
            )
            if row["job_kind"] == "berth" and row["subject_id"]:
                self.log.append(
                    sim_time=now,
                    event_type="ship_crew_removed",
                    actor_id=player["id"],
                    visibility="public",
                    payload={"ship_id": row["subject_id"], "person_id": player["id"]},
                )
                self.log.append(
                    sim_time=now,
                    event_type="attribute_set",
                    actor_id="system",
                    visibility="system",
                    payload={"subject_id": row["subject_id"], "key": "applicant_signed", "value": False},
                )
            self.log.append(
                sim_time=now,
                event_type="person_job_changed",
                actor_id=player["id"],
                visibility="public",
                payload={"person_id": player["id"], "title": None, "place_id": None, "pay": 0},
            )
            return {"job_id": row["id"], "status": "quit", "time": now}

    def job_work(self, job_id: str | None = None) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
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
                self._advance_to(add_duration(now, minutes=5), through=True, reason=f"job_deliver:{row['id']}")
                now = self._current_time()
                pay = int(row["pay"])
                if pay > 0:
                    transfer_money(
                        self.conn,
                        self.log,
                        sim_time=now,
                        from_account=row["employer_id"],
                        to_account=player["id"],
                        amount=pay,
                        description=f"Delivery payment for {row['title']}",
                        entry_type="wages",
                        actor_id=row["employer_id"],
                        location_id=player["location_id"],
                        allow_default=True,
                    )
                self.log.append(
                    sim_time=now,
                    event_type="job_worked",
                    actor_id=player["id"],
                    location_id=player["location_id"],
                    visibility="public",
                    payload={"job_id": row["id"], "hours": 0, "minutes": 5, "pay": pay, "complete_job": True},
                )
                self.log.append(
                    sim_time=now,
                    event_type="person_job_changed",
                    actor_id=player["id"],
                    visibility="public",
                    payload={"person_id": player["id"], "title": None, "place_id": None, "pay": 0},
                )
                return {"job_id": row["id"], "delivered_to": recipient_id, "minutes": 5, "pay": pay, "completed": True, "time": now}

            if row["location_id"] != player["location_id"]:
                raise RefusalError(f"You must be at {row['location_id']} to work this shift")
            cancel_pending_by_prefix(
                self.conn, self.log, sim_time=self._current_time(), prefix=f"job:{row['id']}:shift:", reason="worked_explicitly"
            )
            hours = int(row["duration_hours"])
            target_time = add_duration(self._current_time(), hours=hours)
            self._advance_to(target_time, through=True, reason=f"job_work:{row['id']}")
            now = self._current_time()
            pay = int(row["pay"])
            if pay > 0:
                transfer_money(
                    self.conn,
                    self.log,
                    sim_time=now,
                    from_account=row["employer_id"],
                    to_account=player["id"],
                    amount=pay,
                    description=f"Wages for {row['title']}",
                    entry_type="wages",
                    actor_id=row["employer_id"],
                    location_id=player["location_id"],
                    allow_default=True,
                )
            self.log.append(
                sim_time=now,
                event_type="job_worked",
                actor_id=player["id"],
                location_id=player["location_id"],
                visibility="public",
                payload={"job_id": row["id"], "hours": hours, "pay": pay, "complete_job": not bool(row["repeatable"])},
            )
            return {"job_id": row["id"], "hours": hours, "pay": pay, "time": now}

    def job_list(self) -> dict[str, Any]:
        self._sync_real_clock_for_read()
        with self._read_tx():
            self._ensure_loaded()
            player = self._player_row()
            player_id = player["id"]
            here = player["location_id"]
            avail = self.conn.execute(
                """
                SELECT * FROM jobs
                WHERE status = 'open'
                ORDER BY
                    CASE WHEN location_id = ? THEN 0 ELSE 1 END,
                    CASE WHEN job_kind = 'shift' THEN 0 WHEN job_kind = 'delivery' THEN 1 ELSE 2 END,
                    id ASC
                """,
                (here,),
            ).fetchall()
            active = self.conn.execute(
                "SELECT * FROM jobs WHERE status = 'active' AND holder_id = ? ORDER BY id ASC",
                (player_id,),
            ).fetchall()
            def _fmt(r: sqlite3.Row) -> dict[str, Any]:
                item: dict[str, Any] = {
                    "id": r["id"],
                    "title": r["title"],
                    "employer": r["employer_id"],
                    "place": r["location_id"],
                    "pay": int(r["pay"]),
                    "duration_hours": int(r["duration_hours"]),
                    "kind": r["job_kind"],
                    "status": r["status"],
                }
                if r["destination_place_id"]:
                    item["destination"] = r["destination_place_id"]
                if r["recipient_id"]:
                    item["recipient"] = r["recipient_id"]
                if r["due_at"]:
                    item["due_at"] = r["due_at"]
                if r["notes"]:
                    item["notes"] = r["notes"]
                return item
            return {
                "available": [_fmt(r) for r in avail],
                "active": [_fmt(r) for r in active],
            }

    def propose_heir_name(self, person_query: str) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            heir = self._resolve_person(person_query, prefer_here=False)
            if heir["id"] == player["id"]:
                raise RefusalError("You cannot name yourself as your own heir")
            if heir["status"] != "alive":
                raise RefusalError(f"{heir['name']} is not alive and cannot be named heir")
            at_office = player["location_id"] in CIVIC_HEIR_OFFICES
            notice = None
            if not self._has_seen_hint("heir_explanation"):
                notice = (
                    "Under Ceres law, naming an heir here records your intent; registering at the "
                    "Civic Registry or Port Office gives it immediate legal effect. If you die before "
                    "registering, your declared heir inherits after a ten-day probate delay. Without an heir, "
                    "your remaining estate goes to public auction."
                )
                self._mark_hint_shown("heir_explanation")
            return self._create_proposal(
                action_type="heir_name",
                summary=f"Name {heir['name']} as heir ({'registered' if at_office else 'declared intent'})",
                params={"heir_id": heir["id"], "registered": at_office},
                cost={"money": 0, "minutes": 0},
                notice=notice,
            )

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
            now = self._current_time()

            if contract_id:
                existing = self.conn.execute("SELECT * FROM contracts WHERE id = ?", (contract_id,)).fetchone()
                if existing is None:
                    raise RefusalError(f"Unknown contract: {contract_id}")
                if existing["status"] != "available":
                    raise RefusalError(
                        f"Contract '{contract_id}' cannot be offered in state '{existing['status']}'"
                    )
                if existing["expires_at"] and now >= existing["expires_at"]:
                    raise RefusalError(f"Deadline for contract '{contract_id}' has passed")
                contributors = json.loads(existing["contributors_json"])
                player_share = 0
                for c in contributors:
                    bal = account_balance(self.conn, c["account_id"])
                    if bal < int(c["amount"]):
                        raise RefusalError(
                            f"Insufficient funds for {c['account_id']}: has {bal}, needs {c['amount']}"
                        )
                    if c["account_id"] == player["id"]:
                        player_share = int(c["amount"])
                return self._create_proposal(
                    action_type="contract_offer",
                    summary=f"Offer contract '{contract_id}' ({existing['amount']} scrip held in escrow)",
                    params={"contract_id": contract_id},
                    cost={"money": player_share, "minutes": 0},
                )

            if not counterparty or not title:
                raise RefusalError("Specify an existing contract ID or --with and --title")
            cp = self._resolve_person(counterparty, prefer_here=True)
            if amount > 0 and account_balance(self.conn, player["id"]) < amount:
                raise RefusalError(f"Insufficient funds: have {account_balance(self.conn, player['id'])}, need {amount}")
            due_at = add_duration_spec(now, due) if due else None
            return self._create_proposal(
                action_type="contract_offer",
                summary=f"Offer custom contract '{title}' to {cp['name']} ({amount} scrip)",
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
            row = self.conn.execute("SELECT * FROM contracts WHERE id = ?", (contract_id,)).fetchone()
            if row is None:
                raise RefusalError(f"Unknown contract: {contract_id}")

            if by is not None:
                signer = self._resolve_person(by, prefer_here=False)
                if signer["id"] == player["id"]:
                    # Player signing -> proposal
                    return self._propose_player_contract_sign(row, player)
                # NPC signing an offered contract (e.g. --by oyelaran)
                if signer["status"] != "alive":
                    raise RefusalError(f"{signer['name']} is not alive and cannot sign")
                if row["status"] != "offered":
                    raise RefusalError(f"Contract '{contract_id}' must be offered before signing (state: {row['status']})")
                if row["counterparty_id"] and signer["id"] != row["counterparty_id"]:
                    raise RefusalError(f"{signer['name']} is not an authorized signer for '{contract_id}'")
                now = self._current_time()
                signer_loc, _ = effective_person_location(self.conn, signer, now)
                if signer_loc != player["location_id"]:
                    raise RefusalError(f"{signer['name']} is not here to sign '{contract_id}'")
                res = sign_contract_now(
                    self.conn,
                    self.log,
                    sim_time=now,
                    contract_id=contract_id,
                    signer_id=signer["id"],
                    location_id=signer_loc,
                )
                evaluate_all_situations_resolutions(self.conn, self.log, sim_time=now)
                return {"contract": self._format_contract(self.conn.execute("SELECT * FROM contracts WHERE id = ?", (contract_id,)).fetchone())}

            return self._propose_player_contract_sign(row, player)

    def _propose_player_contract_sign(self, row: sqlite3.Row, player: sqlite3.Row) -> dict[str, Any]:
        cid = row["id"]
        if row["status"] not in ("offered", "available"):
            raise RefusalError(f"Contract '{cid}' cannot be signed in state '{row['status']}'")
        if row["contract_type"] == "escrow-loan" and row["status"] == "available":
            raise RefusalError(f"Contract '{cid}' must be offered before it can be signed")
        return self._create_proposal(
            action_type="contract_sign",
            summary=f"Sign contract '{cid}' ({row['title']})",
            params={"contract_id": cid},
            cost={"money": 0, "minutes": 0},
        )

    def _format_contract(self, row: sqlite3.Row) -> dict[str, Any]:
        hold_acc = row["hold_account_id"] or f"hold:{row['id']}"
        hold_row = self.conn.execute("SELECT balance FROM accounts WHERE id = ?", (hold_acc,)).fetchone()
        hold_bal = int(hold_row["balance"]) if hold_row else 0
        signed_by_list = json.loads(row["signed_by_json"])
        signed_by = signed_by_list[-1] if signed_by_list else None
        return {
            "id": row["id"],
            "title": row["title"],
            "type": row["contract_type"],
            "state": row["status"],
            "status": row["status"],
            "amount": int(row["amount"]),
            "hold_balance": hold_bal,
            "repayment_rate": float(row["repayment_rate"]),
            "loss_recorded": int(row["loss_recorded"]),
            "parties": json.loads(row["parties_json"]),
            "signed_by": signed_by,
            "signed_by_list": signed_by_list,
            "terms": row["terms_text"],
            "expires_at": row["expires_at"],
        }

    def contract_show(self, contract_id: str | None = None) -> dict[str, Any]:
        self._sync_real_clock_for_read()
        with self._read_tx():
            self._ensure_loaded()
            if contract_id:
                row = self.conn.execute("SELECT * FROM contracts WHERE id = ?", (contract_id,)).fetchone()
                if row is None:
                    raise RefusalError(f"Unknown contract: {contract_id}")
                return {"contract": self._format_contract(row)}
            rows = self.conn.execute("SELECT * FROM contracts ORDER BY id ASC").fetchall()
            return {"contracts": [self._format_contract(r) for r in rows]}

    # ---------- Situation Actions (`act`) and Improvised Attempts (`attempt`) ----------

    def act_list(self) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            acts = list_available_actions(
                self.conn,
                player_id=player["id"],
                place_id=player["location_id"],
                include_unpointed_leads=False,
            )
            return {
                "place": player["location_id"],
                "time": self._current_time(),
                "actions": acts,
            }

    def propose_act(self, action_query: str) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            found = find_situation_action(
                self.conn,
                action_query,
                player_id=player["id"],
                place_id=player["location_id"],
            )
            if found is None:
                raise RefusalError("Unknown action")
            sit, act, bindings = found

            # Pre-lookup knowledge gate: an action gated on unlearned facts gives the EXACT SAME refusal as unknown!
            req_facts = _required_facts_for_action(act, bindings, player["id"])
            if any(not person_knows(self.conn, player["id"], fid) for fid in req_facts):
                raise RefusalError("Unknown action")

            at_id = resolve_ref(act.get("at"), bindings, player["id"]) if act.get("at") else None
            if at_id and at_id != player["location_id"]:
                raise RefusalError(
                    render_prose(act.get("refusal", f"You are not in the right place for {act['id']}."), bindings, self.conn, player["id"])
                )
            with_id = resolve_ref(act.get("with"), bindings, player["id"]) if act.get("with") else None
            if with_id:
                w_row = self.conn.execute("SELECT * FROM people WHERE id = ?", (with_id,)).fetchone()
                w_loc = effective_person_location(self.conn, w_row, self._current_time())[0] if w_row is not None else None
                if w_row is None or w_row["status"] != "alive" or w_loc != player["location_id"]:
                    raise RefusalError(
                        render_prose(act.get("refusal", "The required person is not present here."), bindings, self.conn, player["id"])
                    )

            if not evaluate_all_conditions(
                self.conn, act.get("if", []), bindings=bindings, sit_row=sit, player_id=player["id"]
            ):
                raise RefusalError(
                    render_prose(act.get("refusal", "That action is not available right now."), bindings, self.conn, player["id"])
                )

            cost = act.get("cost") or {}
            cost_money = int(cost.get("money", 0))
            cost_minutes = int(cost.get("minutes", 0))
            # Third additions: cost.money is an affordability check ONLY (never charged by itself!)
            if cost_money > 0 and account_balance(self.conn, player["id"]) < cost_money:
                raise RefusalError(
                    render_prose(
                        act.get("refusal", f"Insufficient funds: need {cost_money} scrip."),
                        bindings,
                        self.conn,
                        player["id"],
                    )
                )

            label = render_prose(act.get("label", act["id"]), bindings, self.conn, player["id"])
            return self._create_proposal(
                action_type="act",
                summary=label,
                params={"situation_id": sit["id"], "action_id": act["id"]},
                cost={"money": cost_money, "minutes": cost_minutes},
            )

    def _validate_attempt_effects(self, effects: Any, player: sqlite3.Row) -> list[dict[str, Any]]:
        return validate_improvised_effects(
            self.conn,
            effects,
            player_id=player["id"],
            place_id=player["location_id"],
            at_time=self._current_time(),
            depth=0,
            is_deferred=False,
        )

    def propose_attempt(self, *, text: str, effects: list[dict[str, Any]]) -> dict[str, Any]:
        if not text.strip():
            raise RefusalError("Attempt text cannot be empty")
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            validated = self._validate_attempt_effects(effects, player)
            player_outflow = sum(
                int(e["amount"])
                for e in validated
                if str(e.get("type", "")).lower() == "money_transfer"
                and (e.get("from") == "$player" or e.get("from") == player["id"])
            )
            return self._create_proposal(
                action_type="attempt",
                summary=f"Improvised attempt: {text}",
                params={"text": text, "effects": validated},
                cost={"money": player_outflow, "minutes": 0},
                improvised=True,
            )

    def confirm(self, proposal_id: str, *, by_player: str = "") -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            prop = self.conn.execute("SELECT * FROM proposals WHERE id = ?", (proposal_id,)).fetchone()
            if prop is None:
                raise RefusalError(f"Unknown proposal: {proposal_id}")
            if prop["status"] != "pending":
                raise RefusalError(f"Proposal {proposal_id} is already {prop['status']}")

            player = self._player_row()
            if player["status"] != "alive":
                raise RefusalError("Cannot confirm actions while deceased")
            now = self._current_time()
            atype = prop["action_type"]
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
                to_acc = params["to_account"]
                amt = int(params["amount"])
                if to_acc == player["id"]:
                    raise RefusalError("Cannot pay yourself")
                if to_acc.startswith(("hold:", "escrow:")):
                    raise RefusalError("Only contract operations may touch hold or escrow accounts")
                p_row = self.conn.execute("SELECT * FROM people WHERE id = ?", (to_acc,)).fetchone()
                if p_row is not None:
                    if p_row["status"] != "alive":
                        raise RefusalError(f"{p_row['name']} cannot receive payment")
                    if params.get("require_present") and effective_person_location(self.conn, p_row, now)[0] != player["location_id"]:
                        raise RefusalError(f"{p_row['name']} is no longer here")
                if account_balance(self.conn, player["id"]) < amt:
                    raise RefusalError(f"Insufficient funds: have {account_balance(self.conn, player['id'])} scrip, need {amt}")
                transfer_money(
                    self.conn,
                    self.log,
                    sim_time=now,
                    from_account=player["id"],
                    to_account=to_acc,
                    amount=amt,
                    description=params["reason"],
                    entry_type="payment",
                    actor_id=player["id"],
                    location_id=player["location_id"],
                )
                result = {"paid": amt, "to": to_acc, "reason": params["reason"]}

            elif atype == "tell":
                npc_id = params["to_person_id"]
                fid = params["fact_id"]
                npc = self.conn.execute("SELECT * FROM people WHERE id = ?", (npc_id,)).fetchone()
                if npc is None or effective_person_location(self.conn, npc, now)[0] != player["location_id"]:
                    raise RefusalError("Recipient is no longer present")
                if not person_knows(self.conn, player["id"], fid):
                    raise RefusalError("Unknown fact")
                self._mark_person_met(npc_id)
                self.log.append(
                    sim_time=now,
                    event_type="dialogue_told",
                    actor_id=player["id"],
                    location_id=player["location_id"],
                    visibility="public",
                    payload={"to_person_id": npc_id, "fact_id": fid, "reveal_source": bool(params.get("reveal_source"))},
                )
                # Claim transferred to recipient cites the player (NEVER exposing a private upstream source!)
                grant_claim(
                    self.conn,
                    self.log,
                    sim_time=now,
                    person_id=npc_id,
                    fact_id=fid,
                    source_type="told_by",
                    source_person_id=player["id"],
                    keep_source_private=False,
                    visibility="private",
                    location_id=player["location_id"],
                )
                result = {"told": npc_id, "fact": fid}

            elif atype == "promise_add":
                promisee = self.conn.execute("SELECT * FROM people WHERE id = ?", (params["to_person_id"],)).fetchone()
                if promisee is None or promisee["status"] != "alive":
                    raise RefusalError("Recipient is no longer available")
                if effective_person_location(self.conn, promisee, now)[0] != player["location_id"]:
                    raise RefusalError(f"{promisee['name']} is no longer here")
                next_num = int(get_meta(self.conn, "next_promise_num", "1") or "1")
                prom_id = f"prom-{next_num:04d}"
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
                        "summary": params["text"],
                        "due_at": params.get("due_at"),
                    },
                )
                result = {"promise_id": prom_id, "to": params["to_person_id"], "text": params["text"]}

            elif atype == "job_take":
                jid = params["job_id"]
                job = self.conn.execute("SELECT * FROM jobs WHERE id = ?", (jid,)).fetchone()
                if job is None or job["status"] != "open":
                    raise RefusalError(f"Job '{jid}' is no longer open")
                if job["job_kind"] == "berth" and job["subject_id"]:
                    ship = self.conn.execute("SELECT status, name FROM ships WHERE id = ?", (job["subject_id"],)).fetchone()
                    if ship is not None and ship["status"] not in ("berthed", "docked"):
                        raise RefusalError(f"{ship['name']} is no longer berthed")
                self.log.append(
                    sim_time=now,
                    event_type="job_taken",
                    actor_id=player["id"],
                    location_id=player["location_id"],
                    visibility="public",
                    payload={"job_id": jid, "person_id": player["id"]},
                )
                if job["job_kind"] == "shift" and int(job["duration_hours"]) > 0:
                    schedule_due_event(
                        self.log,
                        sim_time=now,
                        due_id=f"job:{jid}:shift:{now}",
                        due_time=add_duration(now, hours=int(job["duration_hours"])),
                        priority=PRIORITY_OBLIGATION,
                        kind="job_shift_complete",
                        payload={"job_id": jid, "person_id": player["id"]},
                    )
                if job["job_kind"] == "berth" and job["subject_id"]:
                    self.log.append(
                        sim_time=now,
                        event_type="ship_crew_added",
                        actor_id=player["id"],
                        visibility="public",
                        payload={"ship_id": job["subject_id"], "person_id": player["id"]},
                    )
                    self.log.append(
                        sim_time=now,
                        event_type="attribute_set",
                        actor_id="system",
                        visibility="system",
                        payload={"subject_id": job["subject_id"], "key": "applicant_signed", "value": True},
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
                result = {"job_id": jid, "title": job["title"], "kind": job["job_kind"]}

            elif atype == "heir_name":
                heir_id = params["heir_id"]
                heir = self.conn.execute("SELECT * FROM people WHERE id = ?", (heir_id,)).fetchone()
                if heir is None or heir["status"] != "alive":
                    raise RefusalError("Named heir is no longer alive")
                registered = player["location_id"] in CIVIC_HEIR_OFFICES
                self.log.append(
                    sim_time=now,
                    event_type="heir_named",
                    actor_id=player["id"],
                    location_id=player["location_id"],
                    visibility="public",
                    payload={"person_id": player["id"], "heir_id": heir_id, "registered": registered},
                )
                result = {"heir": heir_id, "registered": registered}

            elif atype == "contract_offer":
                cid = params.get("contract_id")
                if cid:
                    row = self.conn.execute("SELECT * FROM contracts WHERE id = ?", (cid,)).fetchone()
                    if row is None or row["status"] != "available":
                        raise RefusalError(f"Contract '{cid}' is no longer available to offer")
                    if row["expires_at"] and now >= row["expires_at"]:
                        raise RefusalError(f"Deadline for '{cid}' has passed")
                    contributors = json.loads(row["contributors_json"])
                    total = sum(int(c["amount"]) for c in contributors)
                    hold_acc = row["hold_account_id"] or f"hold:{cid}"
                    if total > 0:
                        ensure_account(
                            self.conn, self.log, sim_time=now, account_id=hold_acc,
                            owner_type="hold", owner_id=cid, name=f"Hold {cid}",
                        )
                        lines = []
                        for c in contributors:
                            bal = account_balance(self.conn, c["account_id"])
                            if bal < int(c["amount"]):
                                raise RefusalError(f"Insufficient funds in {c['account_id']}")
                            lines.append({"account_id": c["account_id"], "delta": -int(c["amount"])})
                        lines.append({"account_id": hold_acc, "delta": total})
                        self.log.append(
                            sim_time=now,
                            event_type="ledger_posted",
                            actor_id=player["id"],
                            location_id=player["location_id"],
                            visibility="public",
                            payload={
                                "entry_type": "contract_hold",
                                "description": f"Hold {total} scrip for {cid}",
                                "lines": lines,
                            },
                        )
                        for c in contributors:
                            self.log.append(
                                sim_time=now,
                                event_type="hold_deposit_recorded",
                                actor_id="system",
                                visibility="system",
                                payload={"hold_account_id": hold_acc, "depositor_account_id": c["account_id"], "amount": int(c["amount"])},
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
                    cp_row = self.conn.execute("SELECT status, name FROM people WHERE id = ?", (params["counterparty_id"],)).fetchone()
                    if cp_row is not None and cp_row["status"] != "alive":
                        raise RefusalError(f"{cp_row['name']} is not alive")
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
                if row is None or row["status"] not in ("offered", "available"):
                    raise RefusalError(f"Contract '{cid}' cannot be signed")
                if row["status"] == "available":
                    self.log.append(
                        sim_time=now,
                        event_type="contract_signed",
                        actor_id=player["id"],
                        location_id=player["location_id"],
                        visibility="public",
                        payload={"contract_id": cid, "signer_id": player["id"]},
                    )
                    if row["contract_type"] == "crew-berth" and row["subject_id"]:
                        self.log.append(
                            sim_time=now,
                            event_type="ship_crew_added",
                            actor_id=player["id"],
                            visibility="public",
                            payload={"ship_id": row["subject_id"], "person_id": player["id"]},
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
                sit_id = params["situation_id"]
                act_id = params["action_id"]
                sit = self.conn.execute("SELECT * FROM situations WHERE id = ?", (sit_id,)).fetchone()
                if sit is None or sit["resolved"]:
                    raise RefusalError("That situation is already resolved")
                template = json.loads(sit["template_json"])
                bindings = json.loads(sit["bindings_json"])
                act = next((a for a in template.get("actions", []) if a.get("id") == act_id), None)
                if act is None:
                    raise RefusalError("Unknown action")
                # Re-check EVERY precondition at confirm time (Finding #4): knowledge, place, person presence, conditions, affordability!
                req_facts = _required_facts_for_action(act, bindings, player["id"])
                if any(not person_knows(self.conn, player["id"], fid) for fid in req_facts):
                    raise RefusalError("Unknown action")
                at_id = resolve_ref(act.get("at"), bindings, player["id"]) if act.get("at") else None
                if at_id and at_id != player["location_id"]:
                    raise RefusalError(
                        render_prose(act.get("refusal", f"You are no longer in the right place for {act['id']}."), bindings, self.conn, player["id"])
                    )
                with_id = resolve_ref(act.get("with"), bindings, player["id"]) if act.get("with") else None
                if with_id:
                    w_row = self.conn.execute("SELECT * FROM people WHERE id = ?", (with_id,)).fetchone()
                    w_loc = effective_person_location(self.conn, w_row, now)[0] if w_row is not None else None
                    if w_row is None or w_row["status"] != "alive" or w_loc != player["location_id"]:
                        raise RefusalError(
                            render_prose(act.get("refusal", "The required person is no longer present here."), bindings, self.conn, player["id"])
                        )
                if not evaluate_all_conditions(
                    self.conn, act.get("if", []), bindings=bindings, sit_row=sit, player_id=player["id"]
                ):
                    raise RefusalError(render_prose(act.get("refusal", "Conditions no longer met."), bindings, self.conn, player["id"]))

                cost = act.get("cost") or {}
                cost_money = int(cost.get("money", 0))
                cost_minutes = int(cost.get("minutes", 0))
                if cost_money > 0 and account_balance(self.conn, player["id"]) < cost_money:
                    raise RefusalError(f"Insufficient funds: need {cost_money} scrip")

                if cost_minutes > 0:
                    self._advance_to(add_duration(now, minutes=cost_minutes), through=True, reason=f"act:{act_id}")
                    now = self._current_time()

                # Optional chance roll (resolved and recorded in log, independent of log seq)
                succeeded = True
                if act.get("chance") is not None:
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
                result = {"action_id": act_id, "succeeded": succeeded, "minutes": cost_minutes}

            elif atype == "attempt":
                effects = self._validate_attempt_effects(params["effects"], player)
                self.log.append(
                    sim_time=now,
                    event_type="improvised_attempt_applied",
                    actor_id=player["id"],
                    location_id=player["location_id"],
                    visibility="public",
                    payload={"text": params["text"], "improvised": True, "effects_count": len(effects)},
                )
                death_result = None
                for eff_idx, eff in enumerate(effects):
                    etype = str(eff.get("type", "")).lower().replace("-", "_")
                    if etype == "person_dies":
                        who = player["id"] if eff.get("who") == "$player" else str(eff.get("who"))
                        death_result = process_person_death(
                            self.conn, self.log, sim_time=now, person_id=who, cause=str(eff.get("cause", "died"))
                        )
                    else:
                        execute_effect(
                            self.conn, self.log, eff,
                            sim_time=now, situation_id=None, bindings={}, player_id=player["id"],
                            origin=f"attempt:{proposal_id}", effect_ordinal=eff_idx, improvised=True,
                        )
                result = {"improvised": True, "text": params["text"]}
                if death_result:
                    result["death"] = death_result

            # Cancel contract decision pause if contract was just signed
            if atype == "contract_sign":
                cancel_due_event(
                    self.log, sim_time=self._current_time(),
                    due_id=f"contract:{params['contract_id']}:decision_pause", reason="contract_signed",
                )

            evaluate_all_situations_resolutions(self.conn, self.log, sim_time=self._current_time())
            self._update_real_clock_anchor()
            return {
                "proposal_id": proposal_id,
                "status": "confirmed",
                "by_player": by_player,
                "result": result,
                "time": self._current_time(),
            }

    def decline(self, proposal_id: str, *, by_player: str = "") -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            prop = self.conn.execute("SELECT * FROM proposals WHERE id = ?", (proposal_id,)).fetchone()
            if prop is None:
                raise RefusalError(f"Unknown proposal: {proposal_id}")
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

    # ---------- Brief, History, Why, Ledger, Check, Rebuild ----------

    def _safe_player_source_label(self, claim: dict[str, Any]) -> str:
        if claim["keep_source_private"]:
            return "private source"
        if claim["source_type"] == "told_by" and claim.get("source_person_id"):
            return f"told_by:{claim['source_person_id']}"
        return claim.get("source_detail") or claim["source_type"]

    def brief(self, *, storyteller: bool = False) -> dict[str, Any]:
        with self._write_tx():
            self._ensure_loaded()
            self._sync_real_clock_if_needed()
            player = self._player_row()
            place_id = player["location_id"]
            place = self.conn.execute("SELECT * FROM places WHERE id = ?", (place_id,)).fetchone()

            met_ids = {
                r["person_id"]
                for r in self.conn.execute(
                    "SELECT person_id FROM met_people WHERE player_id = ?",
                    (player["id"],),
                ).fetchall()
            }
            now = self._current_time()
            present = people_at_place(self.conn, place_id, now, exclude_id=player["id"])

            active_job = self.conn.execute(
                "SELECT id, title FROM jobs WHERE holder_id = ? AND status = 'active' ORDER BY created_event_seq ASC LIMIT 1",
                (player["id"],),
            ).fetchone()

            # Group player's known facts; prefer non-private claim when both private and public confirmation exist!
            raw_claims = person_claims(self.conn, player["id"])
            by_fact: dict[str, list[dict[str, Any]]] = {}
            for cl in raw_claims:
                by_fact.setdefault(cl["fact_id"], []).append(cl)
            known_facts = []
            for fid, clist in by_fact.items():
                non_priv = [c for c in clist if not c["keep_source_private"]]
                chosen = non_priv[-1] if non_priv else clist[-1]
                known_facts.append(
                    {
                        "fact": fid,
                        "belief": chosen["belief"],
                        "source": self._safe_player_source_label(chosen),
                        "time": chosen["learned_at"],
                    }
                )

            open_promises = [
                {
                    "id": r["id"],
                    "to": r["promisee_id"],
                    "text": r["summary"],
                    "due_at": r["due_at"],
                }
                for r in self.conn.execute(
                    "SELECT * FROM promises WHERE status = 'open' ORDER BY created_event_seq ASC"
                ).fetchall()
            ]
            pending_proposals = [
                {"id": r["id"], "action": r["action_type"], "summary": r["summary"]}
                for r in self.conn.execute(
                    "SELECT * FROM proposals WHERE status = 'pending' ORDER BY created_event_seq ASC"
                ).fetchall()
            ]

            public_section = {
                "time": self._current_time(),
                "game_minute": self._game_minute(),
                "place": {
                    "id": place["id"] if place else place_id,
                    "name": place["name"] if place else place_id,
                    "open_hours": format_open_hours(place["open_hours_json"]) if place else "24h",
                },
                "player": {
                    "id": player["id"],
                    "name": player["name"],
                    "money": account_balance(self.conn, player["id"]),
                    "place": place_id,
                    "job": active_job["id"] if active_job else None,
                    "heir": player["heir_id"],
                    "heir_registered": bool(player["heir_registered"]),
                    "bunk_paid_until": player["bunk_paid_until"],
                },
                "people": [self._player_facing_person_view(r, met_ids, activity=act) for r, _, act in present],
                "known_facts": known_facts,
                "promises": open_promises,
                "traces": self._public_traces_at(),
                "pending_proposals": pending_proposals,
            }

            if not storyteller:
                return {"public": public_section}

            # Storyteller-only section: full hidden facts, all knowledge claims, ship & situation internals
            all_knowledge: dict[str, list[dict[str, Any]]] = {}
            all_people = self.conn.execute("SELECT id FROM people ORDER BY id ASC").fetchall()
            for pr in all_people:
                pid = pr["id"]
                all_knowledge[pid] = [
                    {
                        "fact": c["fact_id"],
                        "belief": c["belief"],
                        "source": c["source_detail"] or c["source_type"],
                        "source_person": c["source_person_id"],
                        "time": c["learned_at"],
                        "keep_source_private": c["keep_source_private"],
                        "accurate": c["is_accurate"],
                    }
                    for c in person_claims(self.conn, pid)
                ]

            hidden_facts = [
                {
                    "id": r["id"],
                    "summary": r["summary"],
                    "truth": bool(r["is_true"]),
                    "about": json.loads(r["about_json"]),
                    "details": json.loads(r["details_json"]),
                }
                for r in self.conn.execute("SELECT * FROM facts WHERE visibility = 'hidden' ORDER BY id ASC").fetchall()
            ]

            ships_map: dict[str, Any] = {}
            for s in self.conn.execute("SELECT * FROM ships ORDER BY id ASC").fetchall():
                sid = s["id"]
                seal_rep = bool(get_attribute(self.conn, sid, "seal_repaired", False))
                ships_map[sid] = {
                    "id": sid,
                    "name": s["name"],
                    "kind": s["ship_kind"],
                    "status": s["status"],
                    "outcome": s["outcome"],
                    "condition": s["condition"],
                    "berth": s["berth_place_id"],
                    "crew": json.loads(s["crew_ids_json"]),
                    "seal_repaired": seal_rep,
                }

            situations_map: dict[str, Any] = {}
            for sit in self.conn.execute("SELECT * FROM situations ORDER BY id ASC").fetchall():
                situations_map[sit["id"]] = {
                    "id": sit["id"],
                    "name": sit["name"],
                    "status": sit["status"],
                    "resolved": bool(sit["resolved"]),
                    "outcome": sit["resolved_outcome"],
                    "summary": sit["resolved_summary"],
                    "bindings": json.loads(sit["bindings_json"]),
                }

            all_traces = [
                {
                    "id": r["id"],
                    "situation_id": r["situation_id"],
                    "place": r["place_id"],
                    "person": r["person_id"],
                    "visibility": r["visibility"],
                    "text": r["summary"],
                    "fact": r["reveals_fact_id"],
                    "time": r["created_at"],
                }
                for r in self.conn.execute("SELECT * FROM traces ORDER BY created_event_seq ASC").fetchall()
            ]

            return {
                "public": public_section,
                "storyteller_only": {
                    "all_knowledge": all_knowledge,
                    "hidden_facts": hidden_facts,
                    "ships": ships_map,
                    "situations": situations_map,
                    "traces": all_traces,
                },
            }

    def why(self, fact_id: str, *, storyteller: bool = False) -> dict[str, Any]:
        self._sync_real_clock_for_read()
        with self._read_tx():
            self._ensure_loaded()
            player_id = self._player_id()

            if not storyteller:
                # Pre-lookup visibility filter: unknown ID and unlearned hidden ID give IDENTICAL refusal!
                fact = player_visible_fact_lookup(self.conn, player_id, fact_id)
                if fact is None:
                    raise RefusalError("Unknown fact")
                my_claims = person_claims(self.conn, player_id, fact_id)
                non_priv = [c for c in my_claims if not c["keep_source_private"]]
                visible_claims = non_priv if non_priv else my_claims
                chain = [
                    {
                        "belief": c["belief"],
                        "source": self._safe_player_source_label(c),
                        "time": c["learned_at"],
                        "event_seq": c["source_event_seq"],
                    }
                    for c in visible_claims
                ]
                return {
                    "fact": fact_id,
                    "statement": fact["belief"],
                    "chain": chain,
                }

            # Storyteller view: full fact + claims across all residents
            f_row = self.conn.execute("SELECT * FROM facts WHERE id = ?", (fact_id,)).fetchone()
            if f_row is None:
                raise RefusalError("Unknown fact")
            all_claims = self.conn.execute(
                "SELECT * FROM knowledge_claims WHERE fact_id = ? ORDER BY id ASC",
                (fact_id,),
            ).fetchall()
            claims_by_person: dict[str, list[dict[str, Any]]] = {}
            for c in all_claims:
                claims_by_person.setdefault(c["person_id"], []).append(
                    {
                        "belief": c["belief"],
                        "source": c["source_detail"] or c["source_type"],
                        "source_person": c["source_person_id"],
                        "keep_source_private": bool(c["keep_source_private"]),
                        "time": c["learned_at"],
                        "event_seq": c["source_event_seq"],
                    }
                )
            return {
                "fact": fact_id,
                "statement": f_row["summary"],
                "truth": bool(f_row["is_true"]),
                "hidden": f_row["visibility"] == "hidden",
                "created_event_seq": f_row["created_event_seq"],
                "updated_event_seq": f_row["updated_event_seq"],
                "claims_by_person": claims_by_person,
            }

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
            player_id = self._player_id()
            vis_facts = player_visible_fact_ids(self.conn, player_id)

            # Pre-lookup check for --about when not storyteller:
            # If --about is a hidden unlearned fact, return empty result identical to an unknown ID!
            if not storyteller and about:
                hidden_check = self.conn.execute(
                    "SELECT id FROM facts WHERE id = ? AND visibility = 'hidden'",
                    (about,),
                ).fetchone()
                if hidden_check is not None and about not in vis_facts:
                    return {"events": [], "total": 0}

            rows = self.conn.execute("SELECT * FROM events ORDER BY seq ASC").fetchall()
            matched: list[dict[str, Any]] = []
            # Skip pure boilerplate/wait events in player-facing history so wait granularity matches cleanly!
            player_visible_types = {
                "transcript_recorded",
                "dialogue_talked",
                "dialogue_told",
                "proposal_confirmed",
                "ledger_posted",
                "promise_created",
                "promise_resolved",
                "job_taken",
                "job_ended",
                "job_worked",
                "contract_offered",
                "contract_signed",
                "contract_activated",
                "contract_ended",
                "contract_upserted",
                "heir_named",
                "person_died",
                "player_switched",
                "ship_departed",
                "ship_arrived",
                "ship_lost",
                "ship_status_changed",
                "trace_added",
                "action_executed",
                "improvised_attempt_applied",
                "person_moved",
            }
            for r in rows:
                etype = r["event_type"]
                payload = json.loads(r["payload_json"])
                if not storyteller:
                    if r["visibility"] != "public" or etype not in player_visible_types:
                        continue
                    # Never expose NPC-only moves in player history (prevents schedule churn differences)
                    if etype == "person_moved" and r["actor_id"] != player_id:
                        continue
                    # Never expose traces tied to unlearned hidden facts!
                    if etype == "trace_added":
                        rfid = payload.get("reveals_fact_id")
                        if rfid and rfid not in vis_facts:
                            continue
                    # Never expose told facts if hidden and unlearned by current player (e.g. after heir switch)
                    if etype == "dialogue_told":
                        if payload.get("fact_id") not in vis_facts:
                            continue

                entry = {
                    "seq": int(r["seq"]),
                    "time": r["sim_time"],
                    "type": etype,
                    "actor": r["actor_id"],
                    "place": r["location_id"],
                    "payload": payload,
                }
                blob = json.dumps(entry).lower()
                if about and about.lower() not in blob:
                    continue
                if search and search.lower() not in blob:
                    continue
                matched.append(entry)

            if limit and len(matched) > limit:
                matched = matched[-limit:]
            return {"events": matched, "total": len(matched)}

    def ledger(self, *, storyteller: bool = False) -> dict[str, Any]:
        self._sync_real_clock_for_read()
        with self._read_tx():
            self._ensure_loaded()
            accounts = self.conn.execute("SELECT id, name, owner_type, balance FROM accounts ORDER BY id ASC").fetchall()
            balances = {a["id"]: int(a["balance"]) for a in accounts}

            entries_rows = self.conn.execute(
                "SELECT id, event_seq, sim_time, entry_type, description FROM ledger_entries ORDER BY id ASC"
            ).fetchall()
            entries: list[dict[str, Any]] = []
            total_debits = 0
            total_credits = 0
            for er in entries_rows:
                lines = self.conn.execute(
                    "SELECT account_id, delta FROM ledger_lines WHERE entry_id = ? ORDER BY id ASC",
                    (er["id"],),
                ).fetchall()
                debits = sum(-int(l["delta"]) for l in lines if int(l["delta"]) < 0)
                credits = sum(int(l["delta"]) for l in lines if int(l["delta"]) > 0)
                total_debits += debits
                total_credits += credits
                entries.append(
                    {
                        "id": int(er["id"]),
                        "seq": int(er["event_seq"]),
                        "time": er["sim_time"],
                        "type": er["entry_type"],
                        "description": er["description"],
                        "amount": credits,
                        "lines": [{"account": l["account_id"], "delta": int(l["delta"])} for l in lines],
                    }
                )

            debts = [
                dict(d)
                for d in self.conn.execute("SELECT * FROM debts ORDER BY created_event_seq ASC").fetchall()
            ]
            errs = verify_ledger(self.conn)
            return {
                "balanced": len(errs) == 0 and total_debits == total_credits,
                "total_debits": total_debits,
                "total_credits": total_credits,
                "balances": balances,
                "entries": entries,
                "debts": debts,
            }

    def check(self) -> dict[str, Any]:
        """Verify event hash chain, double-entry ledger, knowledge provenance, and exact rebuild equality."""
        with self._read_tx():
            self._ensure_loaded()
            chain_errors = self.log.verify_chain()
            ledger_errors = verify_ledger(self.conn)
            knowledge_errors = verify_knowledge(self.conn)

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

            all_errors = chain_errors + ledger_errors + knowledge_errors + rebuild_errors
            return {
                "ok": len(all_errors) == 0,
                "event_count": self.log.last_seq(),
                "checks": {
                    "event_chain": len(chain_errors) == 0,
                    "ledger": len(ledger_errors) == 0,
                    "knowledge": len(knowledge_errors) == 0,
                    "rebuild_matches_live": len(rebuild_errors) == 0,
                },
                "errors": all_errors,
            }

    def rebuild(self) -> dict[str, Any]:
        """Wipe all derived tables and reconstruct state strictly from the append-only event log."""
        ev_tbl = self.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='events'"
        ).fetchone()
        if ev_tbl is None:
            raise RefusalError("Save file has no events table; cannot rebuild")
        has_campaign = self.conn.execute(
            "SELECT 1 FROM events WHERE event_type = 'campaign_created' LIMIT 1"
        ).fetchone()
        if has_campaign is None:
            raise RefusalError("Event log has no campaign_created event; cannot rebuild")

        init_schema(self.conn)
        with self._write_tx():
            reset_derived_tables(self.conn)
            count = self.log.replay_all()
        chk = self.check()
        return {
            "replayed_events": count,
            "ok": chk["ok"],
            "errors": chk["errors"],
        }
