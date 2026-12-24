"""Unit tests for the Ceres plain-text fishbowl against stand-in and real Station."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from methuselah.society.api import Station as RealStation
from tools.watch.fake_station import DEFAULT_START, Station as FakeStation
from tools.watch.fishbowl import Fishbowl, parse_duration
from tools.watch.loader import load_station_class


def _comparable(snap: dict) -> dict:
    out = json.loads(json.dumps(snap))
    out["cost"].pop("cpu_seconds", None)
    return out


class TestLoaderAndDuration(unittest.TestCase):
    def test_loader_uses_fake_when_forced(self) -> None:
        cls, source = load_station_class(force_fake=True)
        self.assertIs(cls, FakeStation)
        self.assertEqual(source, "fake")

    def test_loader_picks_up_real_society_api(self) -> None:
        cls, source = load_station_class(force_fake=False)
        self.assertIs(cls, RealStation)
        self.assertEqual(source, "society")

    def test_loader_handles_stub_module(self) -> None:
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


class TestFishbowlStandIn(unittest.TestCase):
    def setUp(self) -> None:
        self.station = FakeStation.new(seed=7, residents=120, start=DEFAULT_START)
        self.bowl = Fishbowl(self.station, source="fake")

    def test_all_commands_text_and_json(self) -> None:
        rc, out = self.bowl.execute(["help"])
        self.assertEqual(rc, 0)
        self.assertIn("follow", out)

        rc, out = self.bowl.execute(["run", "2d"])
        self.assertEqual(rc, 0)
        self.assertIn("Jobs:", out)
        self.assertIn("Money:", out)
        self.assertIn("Events (", out)

        rc, raw = self.bowl.execute(["run", "1d"], as_json=True)
        self.assertEqual(rc, 0)
        run_data = json.loads(raw)
        self.assertTrue(run_data["money"]["books_balanced"])
        self.assertEqual(run_data["advanced_minutes"], 1440)

        rc, out = self.bowl.execute(["person", "Adaeze Rao"])
        self.assertEqual(rc, 0)
        self.assertIn("Adaeze Rao", out)
        self.assertIn("Recent choices:", out)
        self.assertNotIn("000%", out)

        rc, raw = self.bowl.execute(["person", "adaeze-rao"], as_json=True)
        self.assertEqual(rc, 0)
        person_data = json.loads(raw)
        self.assertEqual(person_data["id"], "adaeze-rao")
        self.assertNotIn("_place_name", person_data)

        for cmd in ("place", "employer", "ships", "goods", "odd", "cost"):
            rc, out = self.bowl.execute([cmd])
            self.assertEqual(rc, 0, cmd)
            self.assertTrue(len(out) > 10, cmd)
            rc, raw = self.bowl.execute([cmd], as_json=True)
            self.assertEqual(rc, 0, cmd)
            self.assertIsInstance(json.loads(raw), dict)

        rc, out = self.bowl.execute(["place", "docks-concourse"])
        self.assertEqual(rc, 0)
        self.assertIn("Docks Concourse", out)
        self.assertIn("Ring:", out)

    def test_follow_uses_scratch_copy_and_leaves_station_unchanged(self) -> None:
        before_snap = _comparable(self.station.snapshot())
        before_events = self.station.events_since(0, limit=500)

        rc, out = self.bowl.execute(["follow", "tunde-bhatt", "10d"])
        self.assertEqual(rc, 0)
        self.assertIn("scratch copy", out)
        self.assertNotIn("money —", out)

        after_snap = _comparable(self.station.snapshot())
        after_events = self.station.events_since(0, limit=500)
        self.assertEqual(before_snap, after_snap)
        self.assertEqual(before_events, after_events)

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
        ref = FakeStation.new(seed=13, residents=120, start=DEFAULT_START)
        watched = FakeStation.new(seed=13, residents=120, start=DEFAULT_START)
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
        bowl.execute(["run", "7d"])

        self.assertEqual(_comparable(ref.snapshot()), _comparable(watched.snapshot()))
        self.assertEqual(ref.events_since(0, limit=500), watched.events_since(0, limit=500))

    def test_odd_detects_synthetic_anomalies(self) -> None:
        class OddStation:
            def __init__(self, day: int = 0) -> None:
                self.day = day

            def advance(self, minutes: int) -> None:
                self.day += minutes // 1440

            def save(self, path: str | Path) -> None:
                Path(path).write_text(json.dumps({"day": self.day}), encoding="utf-8")

            @classmethod
            def load(cls, path: str | Path) -> "OddStation":
                return cls(json.loads(Path(path).read_text(encoding="utf-8"))["day"])

            def snapshot(self) -> dict:
                money_on = 1000 if self.day == 0 else 1500
                return {
                    "schema": 1,
                    "time": f"2260-08-{14 + min(15, self.day):02d}T06:50:00Z",
                    "seed": 1,
                    "places": [{"id": "p1", "name": "Hub", "ring": "docks", "kind": "hub", "people": 6, "open": True}],
                    "people": [
                        {"id": f"u{i}", "name": f"User {i}", "place": "p1", "to": None, "arrives": None,
                         "doing": "sleep", "employer": None}
                        for i in range(6)
                    ],
                    "employers": [
                        {"id": "mono", "name": "Mono Corp", "place": "p1", "staff": 10, "openings": 5,
                         "wage": 10, "cash": 9000, "status": "strained"},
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
                        "loans": 1, "defaults": 0, "air_health": 50.0,
                    },
                    "cost": {"sim_minutes": self.day * 1440, "cpu_seconds": 0.01, "events": 1,
                             "state_bytes": 1000, "model_calls": 0},
                }

            def person(self, pid: str) -> dict | None:
                return {"id": pid, "name": pid, "place": "p1", "employer": None,
                        "money": 0, "deposit": 0, "rent": 20,
                        "loans": [{"id": 1, "remaining": 100, "daily_payment": 5, "missed_days": 1}],
                        "health": 80, "ties": [], "recent_choices": []}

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

    def test_cli_save_load_and_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            save_path = Path(tmp) / "station.json"
            p1 = subprocess.run(
                [sys.executable, "-m", "tools.watch", "--seed", "1", "--residents", "80", "--fake",
                 "--save", str(save_path), "--json", "run", "2d"],
                capture_output=True, text=True, timeout=10, check=True,
            )
            r1 = json.loads(p1.stdout)
            self.assertTrue(save_path.is_file())
            self.assertEqual(r1["advanced_minutes"], 2880)

            p2 = subprocess.run(
                [sys.executable, "-m", "tools.watch", "--fake", "--load", str(save_path), "--json", "cost"],
                capture_output=True, text=True, timeout=10, check=True,
            )
            c2 = json.loads(p2.stdout)
            self.assertEqual(c2["sim_minutes"], 2880)
            self.assertEqual(c2["population"], 80)


class TestRealSocietyStation(unittest.TestCase):
    """Run every fishbowl command against the real methuselah.society.api.Station."""

    def test_every_command_against_real_station(self) -> None:
        station = RealStation.new(seed=1, residents=500, start=DEFAULT_START)
        bowl = Fishbowl(station, source="society")

        rc, out = bowl.execute(["run", "1d"])
        self.assertEqual(rc, 0)
        self.assertIn("books balanced", out)

        rc, out = bowl.execute(["run", "30d"])
        self.assertEqual(rc, 0)
        self.assertIn("books balanced", out)
        # Groups events so a month fits in one terminal screen (~24 lines).
        self.assertLessEqual(len(out.splitlines()), 24)

        # Check person formatting against real fields (health, ties, recent_choices, money).
        rc, out = bowl.execute(["person", "Adaeze Rao"])
        self.assertEqual(rc, 0)
        self.assertIn("Health:  100%", out)
        self.assertNotIn("10000%", out)
        self.assertIn("Kofi Venkataraman", out)
        self.assertIn("Ishaan Okafor", out)
        self.assertNotIn("None", out)

        # Choices depend on how the economy went, so ask about someone who made one.
        chooser = next(
            p["id"] for p in station.snapshot()["people"]
            if (station.person(p["id"]) or {}).get("recent_choices")
        )
        rc, out = bowl.execute(["person", chooser])
        self.assertEqual(rc, 0)
        self.assertIn("[day ", out)
        self.assertNotIn("Decision", out)

        # Follow must run on a scratch copy and show real money (never a dash).
        time_before = station.snapshot()["time"]
        min_before = station.snapshot()["cost"]["sim_minutes"]
        rc, out = bowl.execute(["follow", "tunde-bhatt", "30d"])
        self.assertEqual(rc, 0)
        self.assertIn("scratch copy", out)
        self.assertIn("Summary: money ", out)
        self.assertNotIn("Summary: money —", out)
        self.assertEqual(station.snapshot()["time"], time_before)
        self.assertEqual(station.snapshot()["cost"]["sim_minutes"], min_before)

        for cmd in ("place", "employer", "ships", "goods", "cost"):
            rc, out = bowl.execute([cmd])
            self.assertEqual(rc, 0, cmd)
            self.assertTrue(out.strip(), cmd)

        # odd must compare across different hours and not falsely flag sleeping residents.
        rc, raw_odd = bowl.execute(["odd"], as_json=True)
        self.assertEqual(rc, 0)
        odd_data = json.loads(raw_odd)
        self.assertEqual(odd_data["life_check"], "diurnal-scratch")
        finding_kinds = {f["kind"] for f in odd_data["findings"]}
        self.assertNotIn("static_lives", finding_kinds)


if __name__ == "__main__":
    unittest.main()
