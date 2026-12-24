"""Unit tests for the Ceres living station simulation (2180, 1.5M scale)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from methuselah.society import Station
from methuselah.society.content import load_content
from methuselah.society.engine import DEFAULT_START, MINUTES_PER_DAY, Simulation
from methuselah.society.shares import TOTAL_SHARES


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

    def test_snapshot_and_event_schema_2180_scale(self) -> None:
        st = Station.new(seed=7, residents=60, start=DEFAULT_START)
        st.advance(3 * MINUTES_PER_DAY)
        snap = st.snapshot()

        self.assertEqual(set(snap.keys()), EXPECTED_SNAPSHOT_KEYS)
        self.assertEqual(snap["schema"], 1)
        self.assertTrue(snap["time"].startswith("2180-08-"))
        self.assertEqual(snap["cost"]["model_calls"], 0)
        self.assertEqual(set(snap["totals"].keys()), EXPECTED_TOTAL_KEYS)
        self.assertEqual(set(snap["cost"].keys()), EXPECTED_COST_KEYS)
        self.assertEqual(snap["totals"]["population"], 1_500_000)
        self.assertEqual(len(snap["people"]), 60)
        self.assertEqual(len(snap["ships"]), 6)
        self.assertEqual(len(snap["goods"]), 4)

        self.assertEqual(set(snap["places"][0].keys()), EXPECTED_PLACE_KEYS)
        self.assertEqual(set(snap["people"][0].keys()), EXPECTED_PERSON_ROW_KEYS)
        self.assertEqual(set(snap["employers"][0].keys()), EXPECTED_EMPLOYER_KEYS)
        self.assertEqual(set(snap["ships"][0].keys()), EXPECTED_SHIP_KEYS)
        self.assertEqual(set(snap["goods"][0].keys()), EXPECTED_GOOD_KEYS)

        for ev in st.events_since(0, limit=50):
            self.assertEqual(set(ev.keys()), EXPECTED_EVENT_KEYS)
            self.assertNotIn("\n", ev["text"])

        self.assertIsNone(st.person("does-not-exist"))
        tunde = st.person("tunde-bhatt")
        self.assertIsNotNone(tunde)
        assert tunde is not None
        self.assertEqual(tunde["name"], "Tunde Bhatt")

    def test_written_residents_and_no_private_fields_leaked(self) -> None:
        bundle = load_content()
        self.assertEqual(len(bundle.residents), 29)
        st = Station.new(seed=11, residents=100, start=DEFAULT_START)
        snap_ids = {p["id"] for p in st.snapshot()["people"]}
        for r in bundle.residents:
            self.assertIn(r.id, snap_ids)
            detail = st.person(r.id)
            assert detail is not None
            self.assertEqual(detail["name"], r.name)
            self.assertEqual(detail["home"], r.home)
            self.assertEqual(detail["money"] + detail["deposit"], r.money)
            for private_key in ("knows", "topics", "wants", "life", "requests", "reactions", "greeting"):
                self.assertNotIn(private_key, detail)

    def test_no_content_facts_text_in_content_loader(self) -> None:
        content_py = (Path(__file__).resolve().parents[2] / "methuselah" / "society" / "content.py").read_text(encoding="utf-8")
        self.assertNotIn('/ "facts"', content_py)
        self.assertNotIn("'facts'", content_py)


class TestSocietyHistoryAndScale(unittest.TestCase):
    @staticmethod
    def _strip_cpu(snap: dict) -> dict:
        out = json.loads(json.dumps(snap))
        out["cost"].pop("cpu_seconds", None)
        out["cost"].pop("state_bytes", None)
        return out

    def test_lazy_promotion_exact_and_idempotent(self) -> None:
        sim = Simulation.new(seed=5, residents=80)
        sim.check_invariants()
        # Promote a shareholder cohort member
        sh_cid = next(cid for cid, c in sim.cohorts.items() if c.shares > 0 and c.count > 0)
        c_before = (sim.cohorts[sh_cid].count, sim.cohorts[sh_cid].money, sim.cohorts[sh_cid].deposit, sim.cohorts[sh_cid].shares)
        m_before = sim._total_internal_money()
        p = sim.person(f"grp:{sh_cid}:a1")
        assert p is not None
        c_after = (sim.cohorts[sh_cid].count, sim.cohorts[sh_cid].money, sim.cohorts[sh_cid].deposit, sim.cohorts[sh_cid].shares)
        self.assertEqual(c_after[0], c_before[0] - 1)
        self.assertEqual(c_after[1] + p["money"], c_before[1])
        self.assertEqual(c_after[2] + p["deposit"], c_before[2])
        self.assertEqual(c_after[3], c_before[3] - 1)
        self.assertEqual(sim._total_internal_money(), m_before)
        # Re-lookup returns same exact person without touching cohort again
        self.assertEqual(sim.person(f"grp:{sh_cid}:a1"), p)
        self.assertEqual(sim.cohorts[sh_cid].count, c_before[0] - 1)
        sim.check_invariants()

    def test_founding_shares_usna_finance_and_water_agreement(self) -> None:
        sim = Simulation.new(seed=1, residents=120)
        self.assertAlmostEqual(sim.usna_finance_start_share, 0.30, delta=0.01)
        self.assertEqual(sim.shares.total_shares(), TOTAL_SHARES)
        sim.shares.check_invariants(TOTAL_SHARES)
        self.assertIsNotNone(sim.water_contract)
        assert sim.water_contract is not None
        self.assertTrue(sim.water_contract.active)
        self.assertEqual(sim.water_contract.end_day, 365)

        sim.advance(366 * MINUTES_PER_DAY)
        sim.check_invariants()
        self.assertFalse(sim.water_contract.active)
        self.assertGreater(sim.water_contract.total_called, 0)
        tally = sim.shares.vote_tally()
        self.assertEqual(tally["total"], TOTAL_SHARES)
        self.assertGreater(tally["proxied_total"], 0)
        self.assertGreater(tally["duty_worked_total"], 0)
        self.assertGreater(tally["duty_hired_total"], 0)
        self.assertGreater(tally["inheritances"], 0)

    def test_one_step_equals_uneven_small_steps(self) -> None:
        total_minutes = 10 * MINUTES_PER_DAY + 37
        st_one = Station.new(seed=42, residents=120, start=DEFAULT_START)
        st_one.advance(total_minutes)

        st_many = Station.new(seed=42, residents=120, start=DEFAULT_START)
        steps = [7, 13, 29, 45, 61, 119, 180, 317, 600, 1440]
        remaining, i = total_minutes, 0
        while remaining > 0:
            s = min(steps[i % len(steps)], remaining)
            st_many.advance(s)
            remaining -= s
            i += 1

        self.assertEqual(self._strip_cpu(st_one.snapshot()), self._strip_cpu(st_many.snapshot()))
        self.assertEqual(st_one.events_since(0, limit=500), st_many.events_since(0, limit=500))
        self.assertEqual(st_one.person("tunde-bhatt"), st_many.person("tunde-bhatt"))

    def test_save_and_load_continue_identically(self) -> None:
        st_a = Station.new(seed=99, residents=120, start=DEFAULT_START)
        st_a.advance(35 * MINUTES_PER_DAY + 19)
        st_a.person(f"grp:{next(iter(st_a._sim.cohorts))}:s1")

        with tempfile.TemporaryDirectory() as td:
            save_path = Path(td) / "station.json"
            st_a.save(save_path)
            st_b = Station.load(save_path)

        self.assertEqual(self._strip_cpu(st_a.snapshot()), self._strip_cpu(st_b.snapshot()))
        for delta in (11, 49, 360, 7 * MINUTES_PER_DAY, 1440 * 10):
            st_a.advance(delta)
            st_b.advance(delta)
        self.assertEqual(self._strip_cpu(st_a.snapshot()), self._strip_cpu(st_b.snapshot()))
        self.assertEqual(st_a.events_since(0, limit=500), st_b.events_since(0, limit=500))
        st_a._sim.check_invariants()
        st_b._sim.check_invariants()

    def test_money_balance_and_non_negative_stocks_year_three_seeds(self) -> None:
        for seed in (1, 2, 3):
            sim = Simulation.new(seed=seed, residents=150)
            sim.advance(365 * MINUTES_PER_DAY)
            sim.check_invariants()
            tot = sim.snapshot()["totals"]
            self.assertEqual(tot["money_on_station"], sim.initial_money + tot["money_in"] - tot["money_out"])
            self.assertEqual(tot["population"], sim.expected_population)
            self.assertNotEqual(tot["population"], 1_500_000)

    def test_half_power_shock_creates_real_shortage(self) -> None:
        sim = Simulation.new(seed=1, residents=150, half_power_range=(10, 50))
        sim.advance(60 * MINUTES_PER_DAY)
        sim.check_invariants()
        self.assertGreater(sim.goods["power"].shortage_days, 0)
        self.assertGreater(sim.goods["power"].price, sim.goods["power"].base_price)


if __name__ == "__main__":
    unittest.main()
