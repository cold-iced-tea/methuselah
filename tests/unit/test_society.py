"""Unit tests for the Ceres living station simulation (methuselah.society)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

from methuselah.society import Station
from methuselah.society.content import load_content
from methuselah.society.engine import MINUTES_PER_DAY, Simulation


EXPECTED_SNAPSHOT_KEYS = {
    "schema", "time", "seed", "places", "people",
    "employers", "ships", "goods", "totals", "cost",
}
EXPECTED_PLACE_KEYS = {"id", "name", "ring", "kind", "people", "open"}
EXPECTED_PERSON_ROW_KEYS = {"id", "name", "place", "to", "arrives", "doing", "employer"}
EXPECTED_EMPLOYER_KEYS = {"id", "name", "place", "staff", "openings", "wage", "cash", "status"}
EXPECTED_SHIP_KEYS = {"id", "name", "state", "place", "departs", "arrives", "crew"}
EXPECTED_GOOD_KEYS = {"id", "name", "stock", "unit", "price", "made_per_day", "used_per_day"}
EXPECTED_TOTAL_KEYS = {
    "population", "employed", "seeking", "median_savings", "top_tenth_share",
    "money_on_station", "money_in", "money_out", "loans", "defaults", "air_health",
}
EXPECTED_COST_KEYS = {"sim_minutes", "cpu_seconds", "events", "state_bytes", "model_calls"}
EXPECTED_EVENT_KEYS = {"seq", "time", "kind", "place", "people", "employers", "text"}


class TestSocietyBoundary(unittest.TestCase):
    def test_no_campaign_engine_imports(self) -> None:
        # Check none of methuselah.society modules import campaign engine modules
        pkg_dir = Path(__file__).resolve().parents[2] / "methuselah" / "society"
        forbidden = (
            "methuselah.world", "methuselah.engine", "methuselah.saves",
            "methuselah.ledger", "methuselah.visibility", "methuselah.lives",
            "methuselah.skills", "methuselah.obligations", "methuselah.salvage",
        )
        for py in pkg_dir.glob("*.py"):
            src = py.read_text(encoding="utf-8")
            for mod in forbidden:
                self.assertNotIn(mod, src, f"{py.name} must not reference {mod}")

    def test_snapshot_and_event_schema(self) -> None:
        st = Station.new(seed=7, residents=60, start="2260-08-14T00:00:00Z")
        st.advance(3 * MINUTES_PER_DAY)
        snap = st.snapshot()

        self.assertEqual(set(snap.keys()), EXPECTED_SNAPSHOT_KEYS)
        self.assertEqual(snap["schema"], 1)
        self.assertEqual(snap["seed"], 7)
        self.assertEqual(snap["cost"]["model_calls"], 0)
        self.assertEqual(set(snap["totals"].keys()), EXPECTED_TOTAL_KEYS)
        self.assertEqual(set(snap["cost"].keys()), EXPECTED_COST_KEYS)

        self.assertGreaterEqual(len(snap["places"]), 17)
        self.assertEqual(len(snap["people"]), 60)
        self.assertEqual(len(snap["ships"]), 6)
        self.assertEqual(len(snap["goods"]), 4)

        self.assertEqual(set(snap["places"][0].keys()), EXPECTED_PLACE_KEYS)
        self.assertEqual(set(snap["people"][0].keys()), EXPECTED_PERSON_ROW_KEYS)
        self.assertEqual(set(snap["employers"][0].keys()), EXPECTED_EMPLOYER_KEYS)
        self.assertEqual(set(snap["ships"][0].keys()), EXPECTED_SHIP_KEYS)
        self.assertEqual(set(snap["goods"][0].keys()), EXPECTED_GOOD_KEYS)

        valid_doing = {"work", "sleep", "travel", "leisure", "train", "sick", "away"}
        for p in snap["people"]:
            self.assertIn(p["doing"], valid_doing)

        valid_ship_states = {"docked", "outbound", "away", "inbound"}
        for s in snap["ships"]:
            self.assertIn(s["state"], valid_ship_states)

        events = st.events_since(0, limit=50)
        self.assertTrue(len(events) > 0)
        for ev in events:
            self.assertEqual(set(ev.keys()), EXPECTED_EVENT_KEYS)
            self.assertIsInstance(ev["text"], str)
            self.assertNotIn("\n", ev["text"])

        self.assertIsNone(st.person("does-not-exist"))
        tunde = st.person("tunde-bhatt")
        self.assertIsNotNone(tunde)
        assert tunde is not None
        self.assertEqual(tunde["name"], "Tunde Bhatt")
        self.assertIn("recent_choices", tunde)

    def test_written_residents_and_no_private_fields_leaked(self) -> None:
        bundle = load_content()
        self.assertEqual(len(bundle.residents), 29)
        st = Station.new(seed=11, residents=100, start="2260-08-14T00:00:00Z")
        snap = st.snapshot()
        snap_ids = {p["id"] for p in snap["people"]}
        for r in bundle.residents:
            self.assertIn(r.id, snap_ids)
            detail = st.person(r.id)
            assert detail is not None
            self.assertEqual(detail["name"], r.name)
            self.assertEqual(detail["home"], r.home)
            self.assertEqual(detail["money"] + detail["deposit"], r.money)
            # Ensure private fields never enter person() output
            for private_key in ("knows", "topics", "wants", "life", "requests", "reactions", "greeting"):
                self.assertNotIn(private_key, detail)

    def test_no_content_facts_text_in_content_loader(self) -> None:
        content_py = (Path(__file__).resolve().parents[2] / "methuselah" / "society" / "content.py").read_text(encoding="utf-8")
        # Only check code references, not docstring mentions
        self.assertNotIn('/ "facts"', content_py)
        self.assertNotIn("'facts'", content_py)


class TestSocietyDeterminismAndInvariants(unittest.TestCase):
    @staticmethod
    def _strip_cpu(snap: dict) -> dict:
        out = json.loads(json.dumps(snap))
        out["cost"].pop("cpu_seconds", None)
        out["cost"].pop("state_bytes", None)
        return out

    def test_one_step_equals_uneven_small_steps(self) -> None:
        total_minutes = 14 * MINUTES_PER_DAY + 37
        st_one = Station.new(seed=42, residents=120, start="2260-08-14T00:00:00Z")
        st_one.advance(total_minutes)

        st_many = Station.new(seed=42, residents=120, start="2260-08-14T00:00:00Z")
        steps = [7, 13, 29, 45, 61, 119, 180, 317, 600, 1440]
        remaining = total_minutes
        i = 0
        while remaining > 0:
            s = min(steps[i % len(steps)], remaining)
            st_many.advance(s)
            remaining -= s
            i += 1

        self.assertEqual(self._strip_cpu(st_one.snapshot()), self._strip_cpu(st_many.snapshot()))
        self.assertEqual(st_one.events_since(0, limit=500), st_many.events_since(0, limit=500))
        self.assertEqual(st_one.person("tunde-bhatt"), st_many.person("tunde-bhatt"))

    def test_save_and_load_continue_identically(self) -> None:
        st_a = Station.new(seed=99, residents=120, start="2260-08-14T00:00:00Z")
        st_a.advance(10 * MINUTES_PER_DAY + 19)

        with tempfile.TemporaryDirectory() as td:
            save_path = Path(td) / "station.json"
            st_a.save(save_path)
            st_b = Station.load(save_path)

        self.assertEqual(self._strip_cpu(st_a.snapshot()), self._strip_cpu(st_b.snapshot()))

        # Continue both identically across uneven steps
        for delta in (11, 49, 360, 7 * MINUTES_PER_DAY, 1440 * 10):
            st_a.advance(delta)
            st_b.advance(delta)

        self.assertEqual(self._strip_cpu(st_a.snapshot()), self._strip_cpu(st_b.snapshot()))
        self.assertEqual(st_a.events_since(0, limit=500), st_b.events_since(0, limit=500))
        st_a._sim.check_invariants()
        st_b._sim.check_invariants()

    def test_money_balance_and_non_negative_stocks_year_three_seeds(self) -> None:
        for seed in (1, 2, 3):
            sim = Simulation.new(seed=seed, residents=500)
            sim.advance(365 * MINUTES_PER_DAY)
            sim.check_invariants()
            snap = sim.snapshot()
            tot = snap["totals"]
            self.assertEqual(
                tot["money_on_station"],
                sim.initial_money + tot["money_in"] - tot["money_out"],
            )
            for g in snap["goods"]:
                self.assertGreaterEqual(g["stock"], 0)
            # Confirm ships cycled and voyages completed
            self.assertGreater(sum(s.voyages_done for s in sim.ships.values()), 0)

    def test_written_resident_paid_on_open_ship_berth(self) -> None:
        sim = Simulation.new(seed=1, residents=150)
        sim.advance(90 * MINUTES_PER_DAY)
        sim.check_invariants()
        # Tunde starts with ambition save-for-berth and should have collected voyage pay
        tunde = sim.person("tunde-bhatt")
        assert tunde is not None
        reasons = [c["reason"] for c in tunde["recent_choices"]]
        self.assertTrue(
            any("collected" in r and "voyage pay" in r for r in reasons),
            f"Expected Tunde to be paid on voyage return; got {reasons}",
        )


if __name__ == "__main__":
    unittest.main()
