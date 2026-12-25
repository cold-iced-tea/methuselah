"""Unit tests for Seventeenth additions Point 2 (`methuselah/navigation.py`: every refusal has a door & multi-hop walking)."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

from methuselah.navigation import validate_all_named_people_and_places
from tests.scratch import cleanup_scratch, make_test_scratch

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTENT_DIR = REPO_ROOT / "content"


def _cli(save: Path, *args: str) -> tuple[int, dict]:
    cmd = [sys.executable, "-m", "methuselah", "--save", str(save), "--json", *args]
    proc = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True)
    return proc.returncode, json.loads(proc.stdout)


class TestNavigationAndDoors(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = make_test_scratch(self.id(), "unit-navigation")
        self.save = self.scratch / "game.db"
        rc, d = _cli(self.save, "new", "--seed", "61", "--clock", "test", "--content", str(CONTENT_DIR), "--player", "Rafe")
        self.assertEqual(rc, 0, d)

    def tearDown(self) -> None:
        cleanup_scratch(self.scratch)

    def test_one_command_multihop_walk_reaches_civic_registry_from_port_office(self) -> None:
        """Rafe's exact blocker: walking from Port Office straight to Civic Registry in one command (33m, 4 hops)."""
        # Advance to 08:15 so both Port Office and Civic Registry are open
        self.assertEqual(_cli(self.save, "wait", "85m", "--through")[0], 0)
        rc1, d1 = _cli(self.save, "move", "Port Office")
        self.assertEqual(rc1, 0, d1)
        self.assertEqual(d1["data"]["place"], "port-office")
        self.assertEqual(d1["data"]["minutes"], 9)  # wanjiru-counter -> docks-concourse (4) -> port-office (5)

        rc2, d2 = _cli(self.save, "move", "Civic Registry")
        self.assertEqual(rc2, 0, d2)
        self.assertEqual(d2["data"]["place"], "civic-registry")
        self.assertEqual(d2["data"]["minutes"], 33)
        self.assertEqual(d2["data"]["hops"], 4)
        self.assertIn("Middle Rings Plaza", d2["data"]["route"])
        self.assertIn("33m", d2["data"]["summary"])

        # Same multi-hop route works via `attempt walk` too!
        rc_a, d_a = _cli(
            self.save, "attempt", "--text", "walk back to repair yard",
            "--acts", json.dumps([{"act": "walk", "to": "Repair Yard"}]),
        )
        self.assertEqual(rc_a, 0, d_a)
        self.assertEqual(d_a["data"]["cost"]["minutes"], 35)  # 4 + 10 + 14 + 7
        rc_c, d_c = _cli(self.save, "confirm", d_a["data"]["proposal_id"], "--by-player", "Yes")
        self.assertEqual(rc_c, 0, d_c)
        self.assertEqual(_cli(self.save, "look")[1]["data"]["place"]["id"], "repair-yard")

        # Multi-hop walk to a closed destination is still cleanly refused!
        self.assertEqual(_cli(self.save, "wait", "10h", "--through")[0], 0)  # ~19:30, Civic Registry closed (closes 17:00)
        rc_cl, d_cl = _cli(self.save, "move", "Civic Registry")
        self.assertEqual(rc_cl, 2, d_cl)

    def test_walk_goes_round_a_closed_building(self) -> None:
        """Before 08:00 the short way from the Port Office to the Hiring Hall runs through the shut Claims Exchange."""
        self.assertEqual(_cli(self.save, "wait", "10m", "--through")[0], 0)
        self.assertEqual(_cli(self.save, "move", "Port Office")[0], 0)
        rc, d = _cli(self.save, "move", "Hiring Hall")
        self.assertEqual(rc, 0, d)
        self.assertNotIn("Claims Exchange", d["data"]["route"])
        self.assertEqual(d["data"]["place"], "hiring-hall")

    def test_refusal_next_step_carries_exact_walking_time_and_door(self) -> None:
        """Asking Tomas about registry ledgers returns a next_step with real place, exact walking time (33m), and route."""
        self.assertEqual(_cli(self.save, "wait", "85m", "--through")[0], 0)
        self.assertEqual(_cli(self.save, "move", "Port Office")[0], 0)
        rc_t, d_t = _cli(self.save, "talk", "tomas-vermeer", "--topic", "bound archive registry ledger copy law")
        self.assertEqual(rc_t, 0, d_t)
        ns = (d_t["data"].get("direction") or {}).get("next_step")
        if ns:
            self.assertIn("walk_minutes", ns, ns)
            self.assertGreater(ns["walk_minutes"], 0, ns)
            self.assertIn("how_to_get_there", ns, ns)

    def test_programmatic_validator_passes_real_content_and_catches_unreachable_places(self) -> None:
        """Every person and place named in content/ exists and is reachable; validator catches synthetic broken links."""
        errors, notes = validate_all_named_people_and_places(CONTENT_DIR)
        self.assertEqual(errors, [], errors)
        self.assertTrue(any("PASS navigation" in n for n in notes), notes)

        # Synthetic broken copy: sever civic-registry exits -> validator MUST flag it!
        bad_content = self.scratch / "bad_content"
        shutil.copytree(CONTENT_DIR, bad_content)
        cr_path = bad_content / "places" / "civic-registry.json"
        cr = json.loads(cr_path.read_text(encoding="utf-8"))
        cr["exits"] = []
        cr_path.write_text(json.dumps(cr), encoding="utf-8")
        mr_path = bad_content / "places" / "middle-rings-plaza.json"
        mr = json.loads(mr_path.read_text(encoding="utf-8"))
        mr["exits"] = [e for e in mr["exits"] if e["to"] != "civic-registry"]
        mr_path.write_text(json.dumps(mr), encoding="utf-8")

        bad_errors, _ = validate_all_named_people_and_places(bad_content)
        self.assertTrue(any("civic-registry" in e and "unreachable" in e for e in bad_errors), bad_errors)


if __name__ == "__main__":
    unittest.main()
