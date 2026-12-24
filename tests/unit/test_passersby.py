"""Unit tests for Seventeenth additions Point 5 (`methuselah/passersby.py`: a stranger can become someone)."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import unittest

from methuselah.engine import Engine
from methuselah.ledger import account_balance
from tests.scratch import cleanup_scratch, make_test_scratch

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTENT_DIR = REPO_ROOT / "content"


def _cli(save: Path, *args: str) -> tuple[int, dict]:
    cmd = [sys.executable, "-m", "methuselah", "--save", str(save), "--json", *args]
    proc = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True)
    return proc.returncode, json.loads(proc.stdout)


class TestPassersbyBecomingResidents(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = make_test_scratch(self.id(), "unit-passersby")
        self.save = self.scratch / "game.db"
        rc, d = _cli(self.save, "new", "--seed", "62", "--clock", "test", "--content", str(CONTENT_DIR), "--player", "Iris", "--sealed")
        self.assertEqual(rc, 0, d)

    def tearDown(self) -> None:
        cleanup_scratch(self.scratch)

    def test_passerby_gets_name_place_hours_persists_and_cannot_be_exploited(self) -> None:
        """Iris stays with the Inner Rings shopkeeper, asks her name -> gets name, hours, returns next day, holds no secrets or gain."""
        self.assertEqual(_cli(self.save, "wait", "100m", "--through")[0], 0)  # 08:30
        self.assertEqual(_cli(self.save, "move", "Inner Rings Commons")[0], 0)

        # Save a small stoop detail first (ceramic tea cup) -> must carry over onto the named resident!
        rc_d, d_d = _cli(
            self.save, "detail", "add", "bystander",
            "--subject", "ordinary_objects",
            "--text", "Drinks roasted-barley tea from a ceramic cup that sits steady on the wood jamb.",
        )
        self.assertEqual(rc_d, 0, d_d)

        # Ask her name -> promoted cleanly into a real resident!
        rc_p, d_p = _cli(
            self.save, "passerby", "meet",
            "--role", "hinge and latch shopkeeper",
            "--detail", "Sweeps grit from the door track every morning",
        )
        self.assertEqual(rc_p, 0, d_p)
        pid = d_p["data"]["person_id"]
        pname = d_p["data"]["name"]
        self.assertTrue(pname and " " in pname, d_p)
        self.assertEqual(d_p["data"]["place"], "inner-rings-commons")
        self.assertIn("-", d_p["data"]["hours"])

        # Present in `scene` with her carried-over ceramic-cup detail, and answers `talk` in Ceres ways!
        rc_sc, d_sc = _cli(self.save, "scene")
        self.assertEqual(rc_sc, 0, d_sc)
        found = [p for p in d_sc["data"]["people"] if p.get("name") == pname]
        self.assertEqual(len(found), 1, d_sc["data"]["people"])
        dets = " ".join(x["text"] for x in found[0].get("details", []))
        self.assertIn("ceramic cup", dets.lower())

        rc_t, d_t = _cli(self.save, "talk", pname, "--topic", "tea cup hours")
        self.assertEqual(rc_t, 0, d_t)
        self.assertIn(pname.lower(), json.dumps(d_t).lower())

        # Cannot be used for financial gain (0 scrip, refuses commercial loans, declines heir)!
        with Engine(self.save) as eng:
            self.assertEqual(account_balance(eng.conn, pid), 0)
            claims = eng.conn.execute("SELECT 1 FROM knowledge_claims WHERE person_id = ?", (pid,)).fetchall()
            self.assertEqual(claims, [])  # holds NO secrets!

        rc_loan, d_loan = _cli(
            self.save, "contract", "offer",
            "--with", pname, "--title", "exploit-loan", "--amount", "10", "--interest", "10",
        )
        self.assertEqual(rc_loan, 2, d_loan)

        # Leave for Docks Concourse, wait 24 hours, come back to Inner Rings Commons -> SHE IS STILL THERE!
        self.assertEqual(_cli(self.save, "move", "Docks Concourse")[0], 0)
        self.assertEqual(_cli(self.save, "wait", "24h", "--through")[0], 0)
        self.assertEqual(_cli(self.save, "move", "Inner Rings Commons")[0], 0)
        rc_sc2, d_sc2 = _cli(self.save, "scene")
        self.assertEqual(rc_sc2, 0, d_sc2)
        self.assertTrue(any(p.get("name") == pname for p in d_sc2["data"]["people"]), d_sc2["data"]["people"])

        # Rebuild + check pass 100%!
        self.assertEqual(_cli(self.save, "rebuild")[0], 0)
        self.assertTrue(_cli(self.save, "check")[1]["data"]["ok"])


if __name__ == "__main__":
    unittest.main()
