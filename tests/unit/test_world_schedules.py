"""Unit tests for content loading, places, schedules, ships, and the single due-event queue."""

from __future__ import annotations

from pathlib import Path
import shutil
import unittest

from methuselah.clock import DEFAULT_START_TIME, add_duration_spec, parse_days_spec, parse_time_of_day_minutes
from methuselah.content_loader import ContentValidationError, load_content_bundle
from methuselah.db import connect, init_schema, reset_derived_tables, snapshot_derived_state
from methuselah.events import EventLog
from methuselah.knowledge import register_knowledge_handlers
from methuselah.ledger import register_ledger_handlers
from methuselah.queue import (
    PRIORITY_CONTRACT,
    PRIORITY_PRESSURE,
    PRIORITY_SCHEDULE,
    mark_due_event_fired,
    next_due_event,
    register_queue_handlers,
    schedule_due_event,
)
from methuselah.world import (
    is_place_open,
    next_schedule_transition,
    register_world_handlers,
    scheduled_location_at,
    shortest_path,
)
from tests.unit.fixtures import write_fixture_content

SCRATCH_ROOT = Path(__file__).resolve().parents[2] / ".unit-scratch" / "world-schedules"


class WorldSchedulesTests(unittest.TestCase):
    def setUp(self) -> None:
        if SCRATCH_ROOT.exists():
            shutil.rmtree(SCRATCH_ROOT)
        SCRATCH_ROOT.mkdir(parents=True, exist_ok=True)
        self.content_dir = write_fixture_content(SCRATCH_ROOT / "content")
        self.conn = connect(":memory:")
        init_schema(self.conn)
        self.log = EventLog(self.conn)
        register_ledger_handlers(self.log)
        register_knowledge_handlers(self.log)
        register_queue_handlers(self.log)
        register_world_handlers(self.log)

    def tearDown(self) -> None:
        self.conn.close()
        if SCRATCH_ROOT.exists():
            shutil.rmtree(SCRATCH_ROOT)

    def test_content_loader_validates_bundle(self) -> None:
        bundle = load_content_bundle(self.content_dir)
        self.assertEqual(bundle["player_id"], "kash")
        self.assertEqual(len(bundle["places"]), 6)
        self.assertEqual(len(bundle["people"]), 10)
        self.assertEqual(len(bundle["ships"]), 2)
        self.assertEqual(len(bundle["situations"]), 2)

        # Reject invalid situation with < 3 ways_in
        bad_sit = self.content_dir / "situations" / "bad-sit.json"
        bad_sit.write_text(
            '{"id":"bad-sit","summary":"bad","roles":[],"hidden_facts":[],"pressures":[],"default_outcomes":[],"traces":[],"ways_in":["only-one"],"resolutions":[]}',
            encoding="utf-8",
        )
        with self.assertRaises(ContentValidationError):
            load_content_bundle(self.content_dir)

    def test_navigation_open_hours_and_schedules(self) -> None:
        bundle = load_content_bundle(self.content_dir)
        t0 = DEFAULT_START_TIME
        for place in bundle["places"]:
            self.log.append(sim_time=t0, event_type="place_added", payload=place)
            for ex in place.get("exits", []):
                self.log.append(
                    sim_time=t0,
                    event_type="route_added",
                    payload={
                        "from_place_id": place["id"],
                        "to_place_id": ex["to"],
                        "travel_minutes": ex["minutes"],
                    },
                )

        # Direct and multi-hop shortest path
        self.assertEqual(shortest_path(self.conn, "wanjirus-counter", "berth-14"), (8, ["wanjirus-counter", "berth-14"]))
        self.assertEqual(
            shortest_path(self.conn, "old-company-decks", "port-office"),
            (22, ["old-company-decks", "wanjirus-counter", "port-office"]),
        )

        # Open hours check: port office is 06:00-22:00
        po = self.conn.execute("SELECT * FROM places WHERE id = 'port-office'").fetchone()
        self.assertTrue(is_place_open(po, "2260-08-14T06:50:00Z")[0])
        self.assertFalse(is_place_open(po, "2260-08-14T23:30:00Z")[0])

        # Seed Tunde with schedule
        tunde = [p for p in bundle["people"] if p["id"] == "tunde-bhatt"][0]
        sched = [
            {
                "days": sorted(parse_days_spec(s["days"])),
                "from_minute": parse_time_of_day_minutes(s["from"]),
                "to_minute": parse_time_of_day_minutes(s["to"]),
                "location_id": s["place"],
                "activity": s["activity"],
            }
            for s in tunde["schedule"]
        ]
        self.log.append(
            sim_time=t0,
            event_type="person_added",
            payload={
                "id": "tunde-bhatt",
                "name": "Tunde Bhatt",
                "age": 19,
                "home_place_id": "old-company-decks",
                "location_id": "wanjirus-counter",
                "activity": "eating noodles",
                "schedules": sched,
            },
        )
        self.assertEqual(
            scheduled_location_at(self.conn, "tunde-bhatt", "2260-08-14T06:50:00Z"),
            ("wanjirus-counter", "eating noodles"),
        )
        self.assertEqual(
            next_schedule_transition(self.conn, "tunde-bhatt", "2260-08-14T06:50:00Z"),
            ("2260-08-14T08:00:00Z", "berth-14", "loading cargo"),
        )
        self.assertEqual(
            next_schedule_transition(self.conn, "tunde-bhatt", "2260-08-14T08:00:00Z"),
            ("2260-08-14T17:00:00Z", "old-company-decks", "resting"),
        )

    def test_single_ordered_due_event_queue_and_rebuild(self) -> None:
        t0 = DEFAULT_START_TIME
        t1 = add_duration_spec(t0, "1h")
        t2 = add_duration_spec(t0, "2h")

        # Schedule out of order with ties on time and priority
        schedule_due_event(
            self.log, sim_time=t0, due_id="b-pressure", due_time=t1, priority=PRIORITY_PRESSURE, kind="pressure", payload={}
        )
        schedule_due_event(
            self.log, sim_time=t0, due_id="z-sched", due_time=t1, priority=PRIORITY_SCHEDULE, kind="schedule", payload={}
        )
        schedule_due_event(
            self.log, sim_time=t0, due_id="a-sched", due_time=t1, priority=PRIORITY_SCHEDULE, kind="schedule", payload={}
        )
        schedule_due_event(
            self.log, sim_time=t0, due_id="c-contract", due_time=t2, priority=PRIORITY_CONTRACT, kind="contract", payload={}
        )

        # Must pop strictly by (due_time, priority, id)
        order = []
        while True:
            nxt = next_due_event(self.conn, up_to_time=t2)
            if nxt is None:
                break
            order.append(nxt["id"])
            mark_due_event_fired(self.log, sim_time=nxt["due_time"], due_id=nxt["id"])

        self.assertEqual(order, ["a-sched", "z-sched", "b-pressure", "c-contract"])

        # Rebuild equals live state
        live = snapshot_derived_state(self.conn)
        reset_derived_tables(self.conn)
        self.log.replay_all()
        self.assertEqual(live, snapshot_derived_state(self.conn))


if __name__ == "__main__":
    unittest.main()
