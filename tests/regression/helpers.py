"""Shared bootstrap helpers for Methuselah engine foundation regression tests."""

from __future__ import annotations

import os
import shutil
import sqlite3
import unittest
import uuid
from pathlib import Path
from typing import Any

from methuselah import __version__ as ENGINE_VERSION
from methuselah.clock import DEFAULT_START_TIME, parse_days_spec, parse_time_of_day_minutes
from methuselah.content_loader import load_content_bundle
from methuselah.db import connect, init_schema
from methuselah.events import EventLog
from methuselah.knowledge import register_knowledge_handlers
from methuselah.ledger import register_ledger_handlers
from methuselah.operations import ensure_account, grant_claim, transfer_money
from methuselah.queue import register_queue_handlers
from methuselah.situations import instantiate_situation, register_situation_handlers
from methuselah.world import register_world_handlers

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
CONTENT_DIR = REPO_ROOT / "content"


def get_regression_scratch_root() -> Path:
    override = os.environ.get("METHUSELAH_TEST_SCRATCH")
    if override:
        root = Path(override).expanduser().resolve()
    else:
        root = Path.home() / ".cache" / "agent-targets" / "methuselah-regression"
    if str(root) == "/tmp" or str(root).startswith("/tmp/"):
        raise RuntimeError(f"Refusing to place scratch files under /tmp: {root}")
    root.mkdir(parents=True, exist_ok=True)
    return root


def register_all_handlers(event_log: EventLog) -> None:
    register_ledger_handlers(event_log)
    register_knowledge_handlers(event_log)
    register_queue_handlers(event_log)
    register_world_handlers(event_log)
    register_situation_handlers(event_log)


def open_engine_db(db_path: str | Path = ":memory:") -> tuple[sqlite3.Connection, EventLog]:
    conn = connect(db_path)
    init_schema(conn)
    log = EventLog(conn)
    register_all_handlers(log)
    return conn, log


def bootstrap_from_content(
    conn: sqlite3.Connection,
    log: EventLog,
    *,
    content_dir: Path = CONTENT_DIR,
    seed: int = 42,
    instantiate_situations: bool = True,
    recast: bool = False,
) -> dict[str, Any]:
    """Bootstrap a complete world in SQLite from a content directory using engine projectors."""
    bundle = load_content_bundle(content_dir)
    sim_time = bundle["start_time"] or DEFAULT_START_TIME
    player_id = bundle.get("player_id") or "kash"
    start_place = bundle["start_place"]

    log.append(
        sim_time=sim_time,
        event_type="campaign_created",
        actor_id="system",
        visibility="system",
        payload={
            "seed": seed,
            "engine_version": ENGINE_VERSION,
            "clock_mode": "test",
            "start_time": sim_time,
            "player_id": player_id,
            "start_place": start_place,
            "currency": bundle.get("currency", "scrip"),
            "content_bundle": bundle,
        },
    )

    ensure_account(
        conn,
        log,
        sim_time=sim_time,
        account_id="system:equity",
        owner_type="system",
        name="World Equity",
        allow_negative=True,
    )

    for place in bundle["places"]:
        log.append(
            sim_time=sim_time,
            event_type="place_added",
            actor_id="system",
            visibility="system",
            payload=place,
        )
    for place in bundle["places"]:
        for ex in place.get("exits", []):
            log.append(
                sim_time=sim_time,
                event_type="route_added",
                actor_id="system",
                visibility="system",
                payload={
                    "from_place_id": place["id"],
                    "to_place_id": ex["to"],
                    "travel_minutes": int(ex["minutes"]),
                },
            )

    # Add player
    opening_player = (bundle.get("opening") or {}).get("player", {})
    player_money = int(opening_player.get("money", 212))
    log.append(
        sim_time=sim_time,
        event_type="person_added",
        actor_id="system",
        visibility="system",
        payload={
            "id": player_id,
            "name": "Kash",
            "age": 26,
            "home_place_id": opening_player.get("bunk_place") or start_place,
            "location_id": start_place,
            "is_player": True,
            "bunk_place_id": opening_player.get("bunk_place"),
        },
    )
    ensure_account(
        conn,
        log,
        sim_time=sim_time,
        account_id=player_id,
        owner_type="person",
        owner_id=player_id,
        name="Kash",
    )
    if player_money > 0:
        transfer_money(
            conn,
            log,
            sim_time=sim_time,
            from_account="system:equity",
            to_account=player_id,
            amount=player_money,
            description="Initial player funds",
            entry_type="opening_balance",
            actor_id="system",
        )

    # Add NPCs and their accounts/initial balances
    for person in bundle["people"]:
        pid = person["id"]
        job = person.get("job") or {}
        scheds = []
        for s in person.get("schedule", []):
            scheds.append(
                {
                    "days": sorted(parse_days_spec(s["days"])),
                    "from_minute": parse_time_of_day_minutes(s["from"]),
                    "to_minute": parse_time_of_day_minutes(s["to"]),
                    "location_id": s["place"],
                    "activity": s.get("activity", "idle"),
                }
            )
        log.append(
            sim_time=sim_time,
            event_type="person_added",
            actor_id="system",
            visibility="system",
            payload={
                "id": pid,
                "name": person["name"],
                "age": person.get("age", 30),
                "job_title": job.get("title"),
                "job_place_id": job.get("place"),
                "job_pay": job.get("pay", 0) or 0,
                "home_place_id": person.get("home") or start_place,
                "location_id": (scheds[0]["location_id"] if scheds else person.get("home") or start_place),
                "traits": person.get("traits", []),
                "skills": person.get("skills", []),
                "wants": person.get("wants", []),
                "relationships": person.get("relationships", []),
                "schedules": scheds,
            },
        )
        ensure_account(
            conn,
            log,
            sim_time=sim_time,
            account_id=pid,
            owner_type="person",
            owner_id=pid,
            name=person["name"],
        )
        money = int(person.get("money", 0) or 0)
        if money > 0:
            transfer_money(
                conn,
                log,
                sim_time=sim_time,
                from_account="system:equity",
                to_account=pid,
                amount=money,
                description=f"Initial funds for {pid}",
                entry_type="opening_balance",
                actor_id="system",
            )

    # Add ships and accounts
    for ship in bundle["ships"]:
        sid = ship["id"]
        crew_ids = [
            c["person"]
            for c in ship.get("crew", [])
            if isinstance(c, dict) and c.get("person")
        ]
        berths_list = ship.get("berths", [])
        raw_tt = ship.get("timetable")
        tt = None
        if isinstance(raw_tt, dict):
            tt = {
                "route_name": ship.get("route", ship["name"]),
                "destination": ship.get("route", "Off-map"),
                "cycle_hours": int(raw_tt.get("cycle_hours", int(raw_tt.get("cycle_days", 30)) * 24)),
                "in_dock_hours": int(raw_tt.get("in_dock_hours", int(raw_tt.get("dock_stay_days", 7)) * 24)),
                "first_departure_at": raw_tt.get("first_departure_at") or raw_tt.get("next_departure") or sim_time,
            }
        log.append(
            sim_time=sim_time,
            event_type="ship_added",
            actor_id="system",
            visibility="system",
            payload={
                "id": sid,
                "name": ship["name"],
                "ship_kind": ship.get("kind", "independent"),
                "berth_place_id": ship.get("berth"),
                "status": ship.get("status", "berthed"),
                "route": ship.get("route", ""),
                "crew_ids": crew_ids,
                "berths": len(berths_list),
                "berths_list": berths_list,
                "timetable": tt,
                "departure_conditions": ship.get("departure_conditions"),
            },
        )
        ensure_account(
            conn,
            log,
            sim_time=sim_time,
            account_id=sid,
            owner_type="ship",
            owner_id=sid,
            name=ship["name"],
        )

    # Record facts
    for fact in bundle["facts"]:
        log.append(
            sim_time=sim_time,
            event_type="fact_recorded",
            actor_id="system",
            visibility="system",
            payload={
                "fact_id": fact["id"],
                "summary": fact.get("statement") or fact.get("summary") or fact["id"],
                "is_true": bool(fact.get("truth", True)),
                "hidden": bool(fact.get("hidden", False)),
                "about": fact.get("about", []),
            },
        )

    # Seed initial NPC claims in topological order (direct sources before told_by chains)
    pending_told: list[tuple[str, dict[str, Any]]] = []
    for person in bundle["people"]:
        pid = person["id"]
        for k in person.get("knows", []):
            src = str(k["source"])
            if src.startswith("told_by:"):
                pending_told.append((pid, k))
                continue
            grant_claim(
                conn,
                log,
                sim_time=sim_time,
                person_id=pid,
                fact_id=k["fact"],
                source_type=src,
                belief=k.get("belief", True),
                keep_source_private=bool(k.get("keep_source_private", False)),
                willing_when=k.get("willing_when"),
                learned_at=k.get("learned_at") or sim_time,
            )
    for _ in range(max(1, len(pending_told) + 1)):
        if not pending_told:
            break
        nxt_pending: list[tuple[str, dict[str, Any]]] = []
        for pid, k in pending_told:
            src = str(k["source"])
            speaker = src.split(":", 1)[1].strip()
            has_sp = conn.execute(
                "SELECT 1 FROM knowledge_claims WHERE person_id = ? AND fact_id = ? LIMIT 1",
                (speaker, k["fact"]),
            ).fetchone()
            if has_sp is not None:
                grant_claim(
                    conn,
                    log,
                    sim_time=sim_time,
                    person_id=pid,
                    fact_id=k["fact"],
                    source_type=src,
                    belief=k.get("belief", True),
                    keep_source_private=bool(k.get("keep_source_private", False)),
                    willing_when=k.get("willing_when"),
                    learned_at=k.get("learned_at") or sim_time,
                )
            else:
                nxt_pending.append((pid, k))
        pending_told = nxt_pending

    if instantiate_situations:
        for sit in bundle["situations"]:
            instantiate_situation(
                conn,
                log,
                sit,
                sim_time=sim_time,
                seed=seed,
                recast=recast,
            )

    conn.commit()
    return bundle


class RegressionTestCase(unittest.TestCase):
    """Base TestCase with scratch directory outside /tmp."""

    def setUp(self) -> None:
        super().setUp()
        self._scratch = (
            get_regression_scratch_root()
            / f"{self.id().split('.')[-1]}-{uuid.uuid4().hex[:8]}"
        )
        self._scratch.mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        shutil.rmtree(self._scratch, ignore_errors=True)
        super().tearDown()
