"""Unit tests for Seventh additions: playable shifts, expiry, bunk nights, narrative outputs, status/next, and player naming."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import unittest

from methuselah.engine import Engine
from methuselah.operations import RefusalError
from tests.scratch import cleanup_scratch, make_test_scratch

REPO_ROOT = Path(__file__).resolve().parents[2]
REAL_CONTENT = REPO_ROOT / "content"


class SeventhAdditionsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = make_test_scratch(self.id(), "unit-seventh")

    def tearDown(self) -> None:
        cleanup_scratch(self.scratch)

    def _cli(self, db: Path | None, *args: str, json_mode: bool = False) -> subprocess.CompletedProcess[str]:
        cmd = [sys.executable, "-m", "methuselah"]
        if json_mode:
            cmd.append("--json")
        if db is not None:
            cmd.extend(["--save", str(db)])
        cmd.extend(args)
        return subprocess.run(cmd, capture_output=True, text=True, cwd=str(REPO_ROOT))

    def test_dee_replay_shift_stops_at_0820_pays_38_once_gives_meal_and_blocks_repeat_and_closed_hours(self) -> None:
        """Dee replay: counter shift pauses at 08:20 mutter, resumes for 38 + meal once, refuses second shift same day & after hours."""
        db = self.scratch / "dee.db"
        res_new = self._cli(
            db, "new", "--seed", "1", "--content", "content", "--clock", "test", "--player", "Dee"
        )
        self.assertEqual(res_new.returncode, 0, res_new.stdout + res_new.stderr)
        self.assertIn("Dee", res_new.stdout)
        self.assertNotIn("kash", res_new.stdout.lower())

        # Take counter shift
        r_take = self._cli(db, "job", "take", "counter-shift", json_mode=True)
        self.assertEqual(r_take.returncode, 0)
        prop_id = json.loads(r_take.stdout)["data"]["proposal_id"]
        r_conf = self._cli(db, "confirm", prop_id)
        self.assertEqual(r_conf.returncode, 0)
        self.assertNotIn("Succeeded: True", r_conf.stdout)
        self.assertNotIn("kash", r_conf.stdout.lower())

        # Start working shift at 06:50 -> must stop at 08:20 with the mutter overheard!
        r_work1 = self._cli(db, "job", "work", "counter-shift", json_mode=True)
        self.assertEqual(r_work1.returncode, 0)
        w1 = json.loads(r_work1.stdout)["data"]
        self.assertTrue(w1["paused"])
        self.assertFalse(w1["completed"])
        self.assertEqual(w1["time"], "2260-08-14T08:20:00Z")
        self.assertEqual(w1["minutes_worked"], 90)
        self.assertEqual(w1["minutes_remaining"], 150)
        self.assertTrue(any("it held last time" in n["text"].lower() for n in w1["notices"]))
        self.assertTrue(w1["beats"], "Expected playable in-shift beat before 08:20")

        # Money has NOT been paid yet mid-shift
        st_mid = json.loads(self._cli(db, "status", json_mode=True).stdout)["data"]
        self.assertEqual(st_mid["player"]["money"], 212)
        self.assertEqual(st_mid["jobs"][0]["minutes_worked"], 90)

        # Resume shift -> completes at 10:50, pays 38 ONCE, records hot meal, ends cleanly
        r_work2 = self._cli(db, "job", "work", "counter-shift")
        self.assertEqual(r_work2.returncode, 0)
        self.assertIn("38 scrip", r_work2.stdout)
        self.assertIn("hot meal", r_work2.stdout.lower())
        self.assertIn("250 scrip", r_work2.stdout)

        with Engine(db) as eng:
            # Paid 38 once, meal recorded, job no longer active
            self.assertEqual(eng.status()["player"]["money"], 250)
            self.assertEqual(eng.status()["jobs"], [])
            meal_cnt = eng.conn.execute(
                "SELECT COUNT(*) AS n FROM events WHERE event_type = 'meal_received' AND actor_id = 'dee'"
            ).fetchone()["n"]
            self.assertEqual(meal_cnt, 1)

            # Second shift on the same day is refused (max_per_day = 1)
            with self.assertRaises(RefusalError) as ctx_same:
                eng.propose_job_take("counter-shift")
            self.assertIn("already worked today", str(ctx_same.exception).lower())

            # Wait into late evening next day (22:24) where 4h shift crosses 23:30 closing -> refused!
            eng.wait("35h34m", through=True)  # 2260-08-15T22:24:00Z
            with self.assertRaises(RefusalError) as ctx_closed:
                eng.propose_job_take("counter-shift")
            self.assertIn("closed", str(ctx_closed.exception).lower())
            self.assertTrue(eng.check()["ok"])

    def test_cole_replay_parcel_expires_at_0900_and_wanjiru_knows_outcome(self) -> None:
        """Cole replay: clinic parcel due 09:00 is gone at 09:01 and Wanjiru records how it ended."""
        db = self.scratch / "cole.db"
        res_new = self._cli(
            db, "new", "--seed", "1", "--content", "content", "--clock", "test", "--player", "Cole"
        )
        self.assertEqual(res_new.returncode, 0)
        self.assertNotIn("kash", res_new.stdout.lower())

        with Engine(db) as eng:
            open_ids = {j["id"] for j in eng.job_list()["available"]}
            self.assertIn("clinic-parcel", open_ids)

            # Advance past 09:00 to 09:01 (passing through the 08:20 mutter)
            eng.wait("131m", through=True)  # 06:50 + 131m = 09:01
            self.assertEqual(eng.status()["time"], "2260-08-14T09:01:00Z")

            # Parcel is gone from open jobs and taking it is refused
            open_ids_after = {j["id"] for j in eng.job_list()["available"]}
            self.assertNotIn("clinic-parcel", open_ids_after)
            with self.assertRaises(RefusalError):
                eng.propose_job_take("clinic-parcel")

            # Employer (Wanjiru) knows how the parcel ended
            row = eng.conn.execute(
                "SELECT value_json FROM attributes WHERE subject_id = 'wanjiru-lindqvist' AND key = 'job_outcome:clinic-parcel'"
            ).fetchone()
            self.assertIsNotNone(row)
            outcome = json.loads(row["value_json"])
            self.assertEqual(outcome["status"], "expired")
            self.assertTrue(eng.check()["ok"])

    def test_bunk_nights_countdown_warning_at_one_consequence_at_zero_and_replenish(self) -> None:
        """Bunk nights count down 6 -> 1 (warning) -> 0 (locked consequence), shown in look at home & ledger, restored on pay."""
        db = self.scratch / "bunk.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=1, content_dir=REAL_CONTENT, clock_mode="test", player_name="Dee")
            eng.move("old-company-decks-3")

            # At start: 6 paid nights shown in look at home and ledger
            look0 = eng.look()
            self.assertEqual(look0["bunk"]["nights_left"], 6)
            self.assertIsNone(look0["bunk"]["warning"])
            led0 = eng.ledger()
            self.assertEqual(led0["bunk"]["nights_left"], 6)

            # Advance 5 nights -> 1 night left with warning!
            eng.wait("5d", through=True)
            look1 = eng.look()
            self.assertEqual(look1["bunk"]["nights_left"], 1)
            self.assertIn("1 paid night", (look1["bunk"]["warning"] or "").lower())
            led1 = eng.ledger()
            self.assertEqual(led1["bunk"]["nights_left"], 1)
            self.assertIsNotNone(led1["bunk"]["warning"])

            # Advance 1 more night -> 0 nights left, locked consequence!
            eng.wait("1d", through=True)
            look0_left = eng.look()
            self.assertEqual(look0_left["bunk"]["nights_left"], 0)
            self.assertTrue(look0_left["bunk"]["locked"])
            self.assertIn("locked", (look0_left["bunk"]["warning"] or "").lower())

            # Pay Jorgen 36 scrip for 2 bunk nights -> restored & unlocked!
            prop = eng.propose_pay("jorgen-maki", 36, reason="two bunk nights")
            conf = eng.confirm(prop["proposal_id"])
            self.assertEqual(conf["result"]["bunk_nights_added"], 2)
            self.assertIn("added 2 bunk nights", conf["result"]["summary"].lower())

            look_paid = eng.look()
            self.assertEqual(look_paid["bunk"]["nights_left"], 2)
            self.assertFalse(look_paid["bunk"]["locked"])
            self.assertTrue(eng.check()["ok"])

    def test_confirm_says_what_happened_never_succeeded_true(self) -> None:
        """Actions and payments print plain English results including learned facts; never 'Succeeded: True'."""
        db = self.scratch / "say.db"
        self.assertEqual(
            self._cli(db, "new", "--seed", "1", "--content", "content", "--clock", "test", "--player", "Dee").returncode,
            0,
        )
        # Point the counter lead via Wanjiru first, then check the counter slate (act check-counter-slate)
        self.assertEqual(self._cli(db, "talk", "wanjiru-lindqvist", "--topic", "dov").returncode, 0)
        r_act = self._cli(db, "act", "check-counter-slate", json_mode=True)
        self.assertEqual(r_act.returncode, 0, r_act.stdout + r_act.stderr)
        pid = json.loads(r_act.stdout)["data"]["proposal_id"]
        r_conf = self._cli(db, "confirm", pid)
        self.assertEqual(r_conf.returncode, 0)
        self.assertNotIn("Succeeded: True", r_conf.stdout)
        self.assertNotIn("Action id:", r_conf.stdout)
        self.assertIn("640 scrip", r_conf.stdout)

        # Pay for a bowl of noodles
        r_pay = self._cli(db, "pay", "wanjiru-lindqvist", "6", "--for", "hot bowl of noodles", json_mode=True)
        self.assertEqual(r_pay.returncode, 0)
        pid2 = json.loads(r_pay.stdout)["data"]["proposal_id"]
        r_conf2 = self._cli(db, "confirm", pid2)
        self.assertEqual(r_conf2.returncode, 0)
        self.assertIn("Paid 6 scrip", r_conf2.stdout)
        self.assertIn("206 scrip", r_conf2.stdout)
        self.assertIn("meal recorded", r_conf2.stdout.lower())

    def test_status_next_what_can_i_do_help_and_zero_kash(self) -> None:
        """status prints one screen; next / what can I do add 3 verb suggestions (no plot); --help works; zero kash."""
        # --help exits 0 without --save
        r_help = self._cli(None, "--help")
        self.assertEqual(r_help.returncode, 0)
        self.assertIn("status", r_help.stdout.lower())

        db = self.scratch / "status.db"
        self.assertEqual(
            self._cli(db, "new", "--seed", "1", "--content", "content", "--clock", "test", "--player", "Dee").returncode,
            0,
        )
        for cmd_args in (("status",), ("next",), ("what", "can", "I", "do"), ("what can I do",), ("ledger",), ("brief",), ("look",)):
            res = self._cli(db, *cmd_args)
            self.assertEqual(res.returncode, 0, f"{cmd_args} failed: {res.stdout} {res.stderr}")
            self.assertNotIn("kash", res.stdout.lower(), f"Leaked 'kash' in {cmd_args}: {res.stdout}")

        r_st = self._cli(db, "status")
        for needle in ("Time:", "Place:", "Money: 212 scrip", "Bunk: 6 paid nights", "Jobs:", "Promises:", "Debts:", "Due next:"):
            self.assertIn(needle, r_st.stdout)

        r_next = self._cli(db, "next", json_mode=True)
        next_data = json.loads(r_next.stdout)["data"]
        self.assertEqual(len(next_data["suggestions"]), 3)
        sug_blob = " ".join(next_data["suggestions"]).lower()
        for forbidden in ("seal", "leak", "0.2 kpa", "640", "dov", "loan"):
            self.assertNotIn(forbidden, sug_blob)


if __name__ == "__main__":
    unittest.main()
