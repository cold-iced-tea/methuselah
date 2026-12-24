"""Unit tests for the Ceres plain-text fishbowl (tools/watch/fishbowl.py and loader)."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import types
import unittest
from unittest.mock import patch

from tools.watch.fake_station import DEFAULT_START, Station
from tools.watch.fishbowl import Fishbowl, parse_duration
from tools.watch.loader import load_station_class


def _comparable(snap: dict) -> dict:
    out = json.loads(json.dumps(snap))
    out["cost"].pop("cpu_seconds", None)
    return out


class TestLoaderAndDuration(unittest.TestCase):
    def test_loader_uses_fake_when_forced(self) -> None:
        cls, source = load_station_class(force_fake=True)
        self.assertIs(cls, Station)
        self.assertEqual(source, "fake")

    def test_loader_picks_up_real_society_api(self) -> None:
        class DummyStation:
            pass

        fake_soc = types.ModuleType("methuselah.society")
        fake_api = types.ModuleType("methuselah.society.api")
        fake_api.Station = DummyStation  # type: ignore[attr-defined]
        with patch.dict(sys.modules, {"methuselah.society": fake_soc, "methuselah.society.api": fake_api}):
            cls, source = load_station_class(force_fake=False)
        self.assertIs(cls, DummyStation)
        self.assertEqual(source, "society")

    def test_parse_duration(self) -> None:
        self.assertEqual(parse_duration("30m"), 30)
        self.assertEqual(parse_duration("6h"), 360)
        self.assertEqual(parse_duration("1d"), 1440)
        self.assertEqual(parse_duration("30d"), 43200)
        self.assertEqual(parse_duration("2w"), 20160)
        self.assertEqual(parse_duration("1mo"), 43200)
        with self.assertRaises(ValueError):
            parse_duration("0d")
        with self.assertRaises(ValueError):
            parse_duration("soon")


class TestFishbowlCommands(unittest.TestCase):
    def setUp(self) -> None:
        self.station = Station.new(seed=7, residents=120, start=DEFAULT_START)
        self.bowl = Fishbowl(self.station, source="fake")

    def test_all_commands_text_and_json(self) -> None:
        rc, out = self.bowl.execute(["help"])
        self.assertEqual(rc, 0)
        self.assertIn("follow", out)

        rc, out = self.bowl.execute(["run", "2d"])
        self.assertEqual(rc, 0)
        self.assertIn("Events", out)
        self.assertIn("Jobs:", out)
        self.assertIn("Prices:", out)
        self.assertIn("Shortages:", out)
        self.assertIn("Money (balanced):", out)

        rc, raw = self.bowl.execute(["run", "1d"], as_json=True)
        self.assertEqual(rc, 0)
        run_data = json.loads(raw)
        self.assertTrue(run_data["money"]["books_balanced"])
        self.assertEqual(run_data["advanced_minutes"], 1440)

        rc, out = self.bowl.execute(["person", "Adaeze Rao"])
        self.assertEqual(rc, 0)
        self.assertIn("Adaeze Rao", out)
        self.assertIn("Recent choices:", out)

        rc, raw = self.bowl.execute(["person", "adaeze-rao"], as_json=True)
        self.assertEqual(rc, 0)
        person_data = json.loads(raw)
        self.assertEqual(person_data["id"], "adaeze-rao")
        self.assertNotIn("_place_name", person_data)

        rc, out = self.bowl.execute(["follow", "adaeze-rao", "5d"])
        self.assertEqual(rc, 0)
        self.assertIn("Following Adaeze Rao", out)
        self.assertIn("Summary:", out)

        rc, raw = self.bowl.execute(["follow", "tunde-bhatt", "2d"], as_json=True)
        self.assertEqual(rc, 0)
        follow_data = json.loads(raw)
        self.assertEqual(follow_data["person_id"], "tunde-bhatt")
        self.assertGreaterEqual(len(follow_data["lines"]), 1)

        for cmd in ("place", "employer", "ships", "goods", "odd", "cost"):
            rc, out = self.bowl.execute([cmd])
            self.assertEqual(rc, 0, cmd)
            self.assertTrue(len(out) > 10, cmd)
            rc, raw = self.bowl.execute([cmd], as_json=True)
            self.assertEqual(rc, 0, cmd)
            parsed = json.loads(raw)
            self.assertIsInstance(parsed, dict)

        # Single-place detail lookup
        rc, out = self.bowl.execute(["place", "docks-concourse"])
        self.assertEqual(rc, 0)
        self.assertIn("Docks Concourse", out)
        self.assertIn("Ring:", out)

    def test_error_handling(self) -> None:
        rc, out = self.bowl.execute(["person", "nobody-here"])
        self.assertEqual(rc, 1)
        self.assertIn("error:", out)

        rc, raw = self.bowl.execute(["bogus"], as_json=True)
        self.assertEqual(rc, 1)
        self.assertIn("error", json.loads(raw))

        rc, out = self.bowl.execute(["run"])
        self.assertEqual(rc, 1)
        self.assertIn("usage:", out)

    def test_watching_never_changes_simulation(self) -> None:
        ref = Station.new(seed=13, residents=120, start=DEFAULT_START)
        watched = Station.new(seed=13, residents=120, start=DEFAULT_START)
        bowl = Fishbowl(watched, source="fake")

        ref.advance(10 * 1440)
        bowl.execute(["run", "3d"])
        bowl.execute(["person", "adaeze-rao"])
        bowl.execute(["place"])
        bowl.execute(["employer"])
        bowl.execute(["ships"])
        bowl.execute(["goods"])
        bowl.execute(["odd"])
        bowl.execute(["cost"])
        bowl.execute(["follow", "tunde-bhatt", "7d"])

        self.assertEqual(_comparable(ref.snapshot()), _comparable(watched.snapshot()))
        self.assertEqual(ref.events_since(0, limit=500), watched.events_since(0, limit=500))

    def test_odd_detects_synthetic_anomalies(self) -> None:
        class OddStation:
            def __init__(self) -> None:
                self.day = 0

            def advance(self, minutes: int) -> None:
                self.day += minutes // 1440

            def snapshot(self) -> dict:
                money_on = 1000 if self.day == 0 else 1500  # imbalance of +500
                return {
                    "schema": 1,
                    "time": f"2260-08-{14 + self.day:02d}T06:50:00Z",
                    "seed": 1,
                    "places": [{"id": "p1", "name": "Hub", "ring": "docks", "kind": "hub", "people": 6, "open": True}],
                    "people": [
                        {"id": f"u{i}", "name": f"User {i}", "place": "p1", "to": None, "arrives": None,
                         "doing": "sleep", "employer": None}
                        for i in range(6)
                    ],
                    "employers": [
                        {"id": "mono", "name": "Mono Corp", "place": "p1", "staff": 10, "openings": 5,
                         "wage": 10, "cash": 9000, "status": "tight"},
                        {"id": "tiny", "name": "Tiny Co", "place": "p1", "staff": 1, "openings": 0,
                         "wage": 50, "cash": 100, "status": "open"},
                    ],
                    "ships": [{"id": "s1", "name": "Slow Boat", "state": "docked", "place": "p1",
                               "departs": None, "arrives": None, "crew": []}],
                    "goods": [
                        {"id": "water", "name": "Water", "stock": 10, "unit": "t", "price": 10,
                         "made_per_day": 5, "used_per_day": 10},
                        {"id": "parts", "name": "Parts", "stock": 100, "unit": "kits",
                         "price": 10 if self.day == 0 else 40, "made_per_day": 5, "used_per_day": 5},
                    ],
                    "totals": {
                        "population": 6, "employed": 0, "seeking": 6, "median_savings": 0,
                        "top_tenth_share": 0.9, "money_on_station": money_on, "money_in": 0, "money_out": 0,
                        "loans": 1, "defaults": 0, "air_health": 0.5,
                    },
                    "cost": {"sim_minutes": self.day * 1440, "cpu_seconds": 0.01, "events": 1,
                             "state_bytes": 1000, "model_calls": 0},
                }

            def person(self, pid: str) -> dict | None:
                return {"id": pid, "name": pid, "place": "p1", "employer": None,
                        "savings": 0, "rent": 20, "loan": 100, "reasons": []}

            def events_since(self, seq: int, limit: int = 200) -> list[dict]:
                return []

        bowl = Fishbowl(OddStation(), source="fake")
        bowl.execute(["run", "8d"])
        _, raw = bowl.execute(["odd"], as_json=True)
        kinds = {f["kind"] for f in json.loads(raw)["findings"]}
        for expected in (
            "static_lives",
            "employer_distress",
            "unfilled_jobs",
            "frozen_prices",
            "runaway_price",
            "shortage",
            "air_health",
            "cash_concentration",
            "job_concentration",
            "wealth_concentration",
            "broke_no_exit",
            "books_imbalance",
            "no_events",
            "static_ships",
        ):
            self.assertIn(expected, kinds)

    def test_repl_session(self) -> None:
        inp = io.StringIO("help\nrun 1d\ncost\nquit\n")
        out = io.StringIO()
        rc = self.bowl.repl(stdin=inp, stdout=out)
        self.assertEqual(rc, 0)
        text = out.getvalue()
        self.assertIn("ceres>", text)
        self.assertIn("Ran 1d:", text)
        self.assertIn("CPU time:", text)

    def test_cli_one_shot_json(self) -> None:
        proc = subprocess.run(
            [sys.executable, "-m", "tools.watch", "--seed", "1", "--residents", "80", "--fake", "--json", "cost"],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        data = json.loads(proc.stdout)
        self.assertEqual(data["command"], "cost")
        self.assertEqual(data["population"], 80)
        self.assertEqual(data["model_calls"], 0)


if __name__ == "__main__":
    unittest.main()
