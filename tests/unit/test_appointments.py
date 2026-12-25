"""Unit tests for Seventeenth additions Point 4 (`methuselah/appointments.py`: an appointment is an event)."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import unittest

from methuselah.engine import Engine
from tests.scratch import cleanup_scratch, make_test_scratch

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTENT_DIR = REPO_ROOT / "content"


def _cli(save: Path, *args: str, storyteller: bool = False) -> tuple[int, dict]:
    cmd = [sys.executable, "-m", "methuselah", "--save", str(save), "--json"]
    if storyteller:
        cmd.append("--storyteller")
    cmd.extend(args)
    proc = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True)
    return proc.returncode, json.loads(proc.stdout)


class TestAppointmentsAsEvents(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = make_test_scratch(self.id(), "unit-appointments")
        self.save = self.scratch / "game.db"
        rc, d = _cli(self.save, "new", "--seed", "62", "--clock", "test", "--content", str(CONTENT_DIR), "--player", "Iris", "--sealed")
        self.assertEqual(rc, 0, d)

    def tearDown(self) -> None:
        cleanup_scratch(self.scratch)

    def test_a_promise_about_conduct_is_not_a_meeting(self) -> None:
        """Keeping a name off the paperwork by 18:00 has a deadline, but nobody waits at a table for it."""
        self.assertEqual(_cli(self.save, "talk", "wanjiru-lindqvist", "--topic", "hello")[0], 0)
        rc, d = _cli(self.save, "promise", "add", "--to", "wanjiru-lindqvist", "--text", "keep your name off the paperwork", "--due", "18:00")
        self.assertEqual(rc, 0, d)
        rc, d = _cli(self.save, "confirm", d["data"]["proposal_id"], "--by-player", "Yes")
        self.assertEqual(rc, 0, d)
        self.assertNotIn("appointment", d["data"]["result"])
        self.assertEqual([], _cli(self.save, "appointment", "list")[1]["data"]["appointments"])
        self.assertEqual(1, len(_cli(self.save, "promise", "list")[1]["data"]["promises"]))

    def test_iris_0545_promise_in_recap_due_next_and_go_straight_to_scene(self) -> None:
        """Iris promises Wanjiru 05:45 quiet ginger and scallion -> appears in recap & status -> `appointment go` plays it as a scene."""
        words = "Tomorrow, 05:45, this counter, quiet, ginger and scallion, no berth talk."
        self.assertEqual(_cli(self.save, "talk", "wanjiru-lindqvist", "--topic", "hello")[0], 0)
        rc_p, d_p = _cli(self.save, "promise", "add", "--to", "wanjiru-lindqvist", "--text", words)
        self.assertEqual(rc_p, 0, d_p)
        rc_c, d_c = _cli(self.save, "confirm", d_p["data"]["proposal_id"], "--by-player", "Yes, 05:45 quiet ginger and scallion")
        self.assertEqual(rc_c, 0, d_c)
        appt = d_c["data"]["result"].get("appointment")
        self.assertIsNotNone(appt, d_c)
        self.assertEqual(appt["meet_at"], "2260-08-15T05:45:00Z")
        self.assertEqual(appt["place_id"], "wanjiru-counter")

        # Walk away to Inner Rings Commons (like Iris did before resuming!)
        self.assertEqual(_cli(self.save, "move", "Inner Rings Commons")[0], 0)

        # 1) Recap contains the exact promised hour AND exact words!
        rc_r, d_r = _cli(self.save, "recap")
        self.assertEqual(rc_r, 0, d_r)
        recap_blob = " ".join(d_r["data"].get("sentences", []))
        self.assertIn("05:45", recap_blob)
        self.assertIn("ginger and scallion", recap_blob.lower())

        # 2) `status` due_next contains the appointment in its exact words!
        rc_s, d_s = _cli(self.save, "status")
        self.assertEqual(rc_s, 0, d_s)
        due_labels = " ".join(item["label"] for item in d_s["data"].get("due_next", []))
        self.assertIn("ginger and scallion", due_labels.lower())

        # 3) `appointment list` shows it cleanly
        rc_al, d_al = _cli(self.save, "appointment", "list")
        self.assertEqual(rc_al, 0, d_al)
        self.assertEqual(len(d_al["data"]["appointments"]), 1)

        with Engine(self.save) as eng:
            rel0 = eng.conn.execute(
                "SELECT trust FROM relationships WHERE person_id='wanjiru-lindqvist' AND target_id='iris'"
            ).fetchone()
            trust_before = int(rel0["trust"]) if rel0 else 0

        # 4) `appointment go` goes straight from Inner Rings Commons to Wanjiru's Counter at 05:45 and plays the scene!
        rc_go, d_go = _cli(self.save, "appointment", "go")
        self.assertEqual(rc_go, 0, d_go)
        self.assertTrue(d_go["data"]["arrived"], d_go)
        self.assertTrue(d_go["data"]["kept"], d_go)
        self.assertEqual(d_go["data"]["time"], "2260-08-15T05:45:00Z")
        self.assertIn("ginger and scallion", d_go["data"]["summary"].lower())

        # Scene right after arrival exposes `active_appointment` with exact promised words and Wanjiru present!
        rc_sc, d_sc = _cli(self.save, "scene")
        self.assertEqual(rc_sc, 0, d_sc)
        self.assertEqual(d_sc["data"]["place"]["id"], "wanjiru-counter")
        aa = d_sc["data"].get("active_appointment")
        self.assertIsNotNone(aa, d_sc["data"])
        self.assertIn("ginger and scallion", aa["promised_words"].lower())
        self.assertTrue(any(p.get("name") == "Wanjiru Lindqvist" for p in d_sc["data"]["people"]), d_sc["data"]["people"])

        with Engine(self.save) as eng:
            rel1 = eng.conn.execute(
                "SELECT trust FROM relationships WHERE person_id='wanjiru-lindqvist' AND target_id='iris'"
            ).fetchone()
            self.assertGreater(int(rel1["trust"]), trust_before)

        # Rebuild + check pass 100%!
        self.assertEqual(_cli(self.save, "rebuild")[0], 0)
        self.assertTrue(_cli(self.save, "check")[1]["data"]["ok"])

    def test_missing_promised_appointment_drops_trust_and_resident_remembers(self) -> None:
        """Missing the 05:45 appointment marks it missed, drops Wanjiru's trust, and she confronts Iris next talk."""
        words = "Tomorrow, 05:45, this counter, quiet, ginger and scallion, no berth talk."
        self.assertEqual(_cli(self.save, "talk", "wanjiru-lindqvist", "--topic", "hello")[0], 0)
        rc_p, d_p = _cli(self.save, "promise", "add", "--to", "wanjiru-lindqvist", "--text", words)
        self.assertEqual(_cli(self.save, "confirm", d_p["data"]["proposal_id"], "--by-player", "Yes")[0], 0)

        with Engine(self.save) as eng:
            rel0 = eng.conn.execute(
                "SELECT trust FROM relationships WHERE person_id='wanjiru-lindqvist' AND target_id='iris'"
            ).fetchone()
            trust_before = int(rel0["trust"]) if rel0 else 0

        # Walk to Inner Rings Commons and sleep/wait right past 05:45..06:30!
        self.assertEqual(_cli(self.save, "move", "Inner Rings Commons")[0], 0)
        self.assertEqual(_cli(self.save, "wait", "24h", "--through")[0], 0)

        # Promise is now missed and trust dropped!
        with Engine(self.save) as eng:
            pr = eng.conn.execute("SELECT status FROM promises WHERE id = 'prom-0001'").fetchone()
            self.assertEqual(pr["status"], "missed")
            rel1 = eng.conn.execute(
                "SELECT trust FROM relationships WHERE person_id='wanjiru-lindqvist' AND target_id='iris'"
            ).fetchone()
            self.assertLess(int(rel1["trust"]), trust_before)

        # Walking back and talking to Wanjiru surfaces the missed appointment!
        self.assertEqual(_cli(self.save, "move", "Wanjiru's Counter")[0], 0)
        rc_t, d_t = _cli(self.save, "talk", "wanjiru-lindqvist", "--topic", "hello")
        self.assertEqual(rc_t, 0, d_t)
        self.assertIn("missed_appointment", d_t["data"])
        all_says = " ".join(t["says"] for t in d_t["data"].get("topics", [])).lower()
        self.assertIn("didn't show", all_says)

        self.assertEqual(_cli(self.save, "rebuild")[0], 0)
        self.assertTrue(_cli(self.save, "check")[1]["data"]["ok"])


if __name__ == "__main__":
    unittest.main()
