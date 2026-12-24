"""Unit tests for Seventeenth additions Point 3 (`methuselah/boards.py`: boards carry life, not only wages)."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import unittest

from tests.scratch import cleanup_scratch, make_test_scratch

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTENT_DIR = REPO_ROOT / "content"


def _cli(save: Path, *args: str) -> tuple[int, dict]:
    cmd = [sys.executable, "-m", "methuselah", "--save", str(save), "--json", *args]
    proc = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True)
    return proc.returncode, json.loads(proc.stdout)


class TestLivingBoards(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = make_test_scratch(self.id(), "unit-boards")
        self.save = self.scratch / "game.db"
        rc, d = _cli(self.save, "new", "--seed", "62", "--clock", "test", "--content", str(CONTENT_DIR), "--player", "Iris", "--sealed")
        self.assertEqual(rc, 0, d)

    def tearDown(self) -> None:
        cleanup_scratch(self.scratch)

    def test_concourse_board_carries_non_wage_life_and_rotates_daily(self) -> None:
        """Iris checking noticeboards on Docks Concourse finds lost things, names, music, rooms, sales, and daily rotation."""
        self.assertEqual(_cli(self.save, "move", "Docks Concourse")[0], 0)
        rc1, d1 = _cli(self.save, "board")
        self.assertEqual(rc1, 0, d1)
        posts_day1 = d1["data"]["postings"]
        self.assertGreaterEqual(len(posts_day1), 5, posts_day1)
        cats_day1 = {p["category"] for p in posts_day1}
        non_wage_cats = {"lost_and_found", "names", "rooms", "music_and_gatherings", "warnings", "complaints", "thanks", "for_sale"}
        self.assertGreaterEqual(len(cats_day1 & non_wage_cats), 4, cats_day1)

        # `scene` at Docks Concourse also includes `board`!
        rc_sc, d_sc = _cli(self.save, "scene")
        self.assertEqual(rc_sc, 0, d_sc)
        self.assertTrue(d_sc["data"].get("board"), d_sc["data"])

        # Waiting 24h rotates the daily selection deterministically!
        self.assertEqual(_cli(self.save, "wait", "24h", "--through")[0], 0)
        rc2, d2 = _cli(self.save, "board")
        self.assertEqual(rc2, 0, d2)
        ids_day1 = [p.get("id") for p in posts_day1 if p.get("id")]
        ids_day2 = [p.get("id") for p in d2["data"]["postings"] if p.get("id")]
        self.assertNotEqual(ids_day1, ids_day2)

    def test_board_reflects_live_public_corrections_and_world_news_without_leaking_secrets(self) -> None:
        """Public filing caveats and public world news appear on the concourse board; sealed secrets never leak."""
        self.assertEqual(_cli(self.save, "talk", "tunde-bhatt", "--topic", "berth patient margin")[0], 0)
        self.assertEqual(_cli(self.save, "move", "Port Office")[0], 0)
        rc_f, d_f = _cli(self.save, "act", "inspection")
        self.assertEqual(rc_f, 0, d_f)
        self.assertEqual(_cli(self.save, "confirm", d_f["data"]["proposal_id"], "--by-player", "Yes")[0], 0)
        self.assertEqual(_cli(self.save, "wait", "25m", "--through")[0], 0)
        self.assertEqual(_cli(self.save, "show", "pressurized dock", "--to", "tomas-vermeer")[0], 0)

        # Wait 1h so caveat hits Port Office & concourse berth board
        self.assertEqual(_cli(self.save, "wait", "1h", "--through")[0], 0)
        self.assertEqual(_cli(self.save, "move", "Docks Concourse")[0], 0)
        rc_b, d_b = _cli(self.save, "board")
        self.assertEqual(rc_b, 0, d_b)
        posts = d_b["data"]["postings"]
        self.assertTrue(any(p["category"] == "correction" and "patient margin" in p["text"].lower() for p in posts), posts)
        blob = json.dumps(d_b).lower()
        self.assertNotIn("dov", blob)
        self.assertNotIn("0.2", blob)

        self.assertEqual(_cli(self.save, "rebuild")[0], 0)
        self.assertTrue(_cli(self.save, "check")[1]["data"]["ok"])


if __name__ == "__main__":
    unittest.main()
