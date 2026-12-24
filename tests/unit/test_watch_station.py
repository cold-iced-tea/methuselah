"""Unit tests for the Ceres watch stand-in Station (tools/watch/fake_station.py)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tools.watch.fake_station import DEFAULT_START, Station

REQUIRED_SNAPSHOT_KEYS = {
    "schema", "time", "seed", "places", "people",
    "employers", "ships", "goods", "totals", "cost",
}
REQUIRED_TOTALS_KEYS = {
    "population", "employed", "seeking", "median_savings",
    "top_tenth_share", "money_on_station", "money_in", "money_out",
    "loans", "defaults", "air_health",
}
REQUIRED_COST_KEYS = {"sim_minutes", "cpu_seconds", "events", "state_bytes", "model_calls"}


def _comparable(snap: dict) -> dict:
    out = json.loads(json.dumps(snap))
    out["cost"].pop("cpu_seconds", None)
    return out


class TestFakeStation(unittest.TestCase):
    def test_snapshot_contract_and_named_residents(self) -> None:
        st = Station.new(seed=7, residents=120, start=DEFAULT_START)
        snap = st.snapshot()
        self.assertEqual(snap["schema"], 1)
        self.assertTrue(REQUIRED_SNAPSHOT_KEYS.issubset(snap.keys()))
        self.assertTrue(REQUIRED_TOTALS_KEYS.issubset(snap["totals"].keys()))
        self.assertTrue(REQUIRED_COST_KEYS.issubset(snap["cost"].keys()))
        self.assertEqual(snap["totals"]["population"], 120)
        self.assertEqual(len(snap["people"]), 120)
        self.assertEqual(snap["cost"]["model_calls"], 0)
        self.assertGreaterEqual(len(snap["places"]), 10)
        self.assertGreaterEqual(len(snap["ships"]), 1)
        self.assertGreaterEqual(len(snap["employers"]), 1)
        self.assertGreaterEqual(len(snap["goods"]), 4)
        # Named resident from content/people appears.
        ids = {p["id"] for p in snap["people"]}
        self.assertIn("adaeze-rao", ids)
        self.assertIn("wanjiru-lindqvist", ids)

    def test_advance_chunk_determinism(self) -> None:
        a = Station.new(seed=42, residents=150, start=DEFAULT_START)
        b = Station.new(seed=42, residents=150, start=DEFAULT_START)

        a.advance(2880)  # 2 days in one jump
        for chunk in [15, 45, 60, 120, 180, 300, 720, 1440]:
            b.advance(chunk)

        self.assertEqual(_comparable(a.snapshot()), _comparable(b.snapshot()))
        self.assertEqual(a.events_since(0), b.events_since(0))

    def test_observing_never_changes_result(self) -> None:
        clean = Station.new(seed=11, residents=100, start=DEFAULT_START)
        watched = Station.new(seed=11, residents=100, start=DEFAULT_START)

        for step in (30, 90, 360, 1440):
            clean.advance(step)
            watched.advance(step)
            snap = watched.snapshot()
            _ = watched.events_since(0, limit=50)
            _ = watched.person(snap["people"][0]["id"])
            _ = watched.person(snap["people"][-1]["id"])
            _ = watched.person("nonexistent-id")

        self.assertEqual(_comparable(clean.snapshot()), _comparable(watched.snapshot()))
        self.assertEqual(clean.events_since(0), watched.events_since(0))

    def test_whole_scrip_conservation_over_month(self) -> None:
        st = Station.new(seed=5, residents=250, start=DEFAULT_START)
        s0 = st.snapshot()
        initial_money = s0["totals"]["money_on_station"]
        self.assertEqual(s0["totals"]["money_in"], 0)
        self.assertEqual(s0["totals"]["money_out"], 0)

        st.advance(30 * 24 * 60)
        s1 = st.snapshot()
        t = s1["totals"]
        self.assertIsInstance(t["money_on_station"], int)
        self.assertIsInstance(t["money_in"], int)
        self.assertIsInstance(t["money_out"], int)
        self.assertEqual(t["money_on_station"], initial_money + t["money_in"] - t["money_out"])
        self.assertGreater(t["money_in"], 0)

    def test_person_detail_and_reasons(self) -> None:
        st = Station.new(seed=3, residents=80, start=DEFAULT_START)
        st.advance(4 * 1440)
        snap = st.snapshot()
        pid = snap["people"][0]["id"]
        detail = st.person(pid)
        self.assertIsNotNone(detail)
        assert detail is not None
        self.assertEqual(detail["id"], pid)
        self.assertIn("money", detail)
        self.assertIn("deposit", detail)
        self.assertIn("health", detail)
        self.assertGreaterEqual(detail["health"], 0)
        self.assertLessEqual(detail["health"], 100)
        self.assertIn("ties", detail)
        self.assertIn("loans", detail)
        self.assertIn("recent_choices", detail)
        self.assertGreaterEqual(len(detail["recent_choices"]), 1)
        self.assertIn("day", detail["recent_choices"][0])
        self.assertIn("reason", detail["recent_choices"][0])
        if detail["ties"]:
            self.assertIn("to", detail["ties"][0])
            self.assertIn("trust", detail["ties"][0])
        self.assertIsNone(st.person("missing-person-id"))

    def test_events_since_filters_and_caps(self) -> None:
        st = Station.new(seed=9, residents=100, start=DEFAULT_START)
        st.advance(5 * 1440)
        all_events = st.events_since(0, limit=200)
        self.assertGreater(len(all_events), 3)
        cutoff = all_events[1]["seq"]
        after = st.events_since(cutoff, limit=2)
        self.assertLessEqual(len(after), 2)
        self.assertTrue(all(ev["seq"] > cutoff for ev in after))

    def test_save_load_round_trip(self) -> None:
        st = Station.new(seed=19, residents=90, start=DEFAULT_START)
        st.advance(720)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "station.json"
            st.save(path)
            loaded = Station.load(path)
        self.assertEqual(_comparable(st.snapshot()), _comparable(loaded.snapshot()))
        st.advance(1440)
        loaded.advance(1440)
        self.assertEqual(_comparable(st.snapshot()), _comparable(loaded.snapshot()))

    def test_no_content_facts_leak(self) -> None:
        facts_dir = Path(__file__).resolve().parents[2] / "content" / "facts"
        secret_tokens: list[str] = []
        if facts_dir.is_dir():
            for fp in sorted(facts_dir.glob("*.json")):
                data = json.loads(fp.read_text(encoding="utf-8"))
                summary = data.get("summary") or ""
                if len(summary) > 25:
                    secret_tokens.append(summary[:40])
        st = Station.new(seed=1, residents=60, start=DEFAULT_START)
        st.advance(1440)
        blob = json.dumps({
            "snap": st.snapshot(),
            "events": st.events_since(0, limit=200),
            "people": [st.person(p["id"]) for p in st.snapshot()["people"][:30]],
        })
        for tok in secret_tokens:
            self.assertNotIn(tok, blob)

    def test_five_thousand_residents_month_jump_fast(self) -> None:
        st = Station.new(seed=1, residents=5000, start=DEFAULT_START)
        st.advance(30 * 24 * 60)
        snap = st.snapshot()
        self.assertEqual(snap["totals"]["population"], 5000)
        self.assertEqual(snap["cost"]["sim_minutes"], 43200)

    def test_no_duplicate_names_with_written_residents(self) -> None:
        st = Station.new(seed=1, residents=500, start=DEFAULT_START)
        names = [p["name"].lower() for p in st.snapshot()["people"]]
        self.assertEqual(names.count("tunde bhatt"), 1)


if __name__ == "__main__":
    unittest.main()
