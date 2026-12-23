"""Unit tests for Ninth additions engine items: live jobs/notices, recap/ledger/wait, plain-phrase actions, and non-blocking early facts."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import unittest

from methuselah.engine import Engine
from methuselah.operations import grant_claim
from tests.scratch import cleanup_scratch, make_test_scratch

REPO_ROOT = Path(__file__).resolve().parents[2]
REAL_CONTENT = REPO_ROOT / "content"


class NinthAdditionsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = make_test_scratch(self.id(), "unit-ninth")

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

    def test_lost_ship_updates_jobs_and_supersedes_stale_notices_and_quit_never_relists_expired(self) -> None:
        db = self.scratch / "world_updates.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=32, content_dir=REAL_CONTENT, clock_mode="test", player_name="Dee")
            # Take clinic parcel before deadline, then let 12 weeks pass
            p = eng.propose_job_take("clinic-parcel")
            eng.confirm(p["proposal_id"])
            # Wait 12 weeks untouched -> Patient Margin is lost, parcel expired
            wait_res = eng.wait("12w", through=True)
            self.assertTrue(wait_res.get("world_changes"), "wait should name what changed")
            changes_blob = " ".join(wait_res["world_changes"]).lower()
            self.assertIn("patient margin", changes_blob)

            # Job list must NOT offer the lost ship berth or expired August parcel
            avail_ids = {j["id"] for j in eng.job_list()["available"]}
            self.assertNotIn("patient-margin-general-hand", avail_ids)
            self.assertNotIn("clinic-parcel", avail_ids)

            # At Wanjiru's Counter, the write-off notice supersedes the old unpaid 640 tab notice
            look_counter = eng.look()
            trace_texts = [t["text"].lower() for t in look_counter["traces"]]
            self.assertFalse(
                any("shows an unpaid 640" in t for t in trace_texts),
                f"Stale unpaid tab notice remained after loss: {trace_texts}",
            )
            self.assertTrue(eng.check()["ok"])

        # Also verify job_quit on an expired active job never relists it
        db2 = self.scratch / "quit_exp.db"
        with Engine(db2) as eng:
            eng.new_campaign(seed=32, content_dir=REAL_CONTENT, clock_mode="test")
            p = eng.propose_job_take("clinic-parcel")
            eng.confirm(p["proposal_id"])
            # Force job active past its due_at by setting due_at in the past via wait before expire?
            # Even better: create an active delivery past deadline by advancing 1m past due_at via direct job_quit check
            eng.conn.execute("UPDATE jobs SET due_at = '2260-08-14T06:00:00Z' WHERE id = 'clinic-parcel'")
            eng.job_quit("clinic-parcel")
            avail_ids = {j["id"] for j in eng.job_list()["available"]}
            self.assertNotIn("clinic-parcel", avail_ids)

    def test_recap_load_wait_and_dated_ledger_lines(self) -> None:
        db = self.scratch / "recap.db"
        self.assertEqual(
            self._cli(db, "new", "--seed", "32", "--content", "content", "--clock", "test", "--player", "Dee").returncode,
            0,
        )
        # Talk to Wanjiru, pay 6 for noodles, make a promise
        self.assertEqual(self._cli(db, "talk", "wanjiru-lindqvist", "--topic", "hello").returncode, 0)
        pid_pay = json.loads(
            self._cli(db, "pay", "wanjiru-lindqvist", "6", "--for", "hot bowl of noodles", json_mode=True).stdout
        )["data"]["proposal_id"]
        self.assertEqual(self._cli(db, "confirm", pid_pay).returncode, 0)

        pid_prom = json.loads(
            self._cli(db, "promise", "add", "--to", "wanjiru-lindqvist", "--text", "Return the bowl", json_mode=True).stdout
        )["data"]["proposal_id"]
        self.assertEqual(self._cli(db, "confirm", pid_prom).returncode, 0)

        # Ledger text must list dated transaction with reason!
        led_txt = self._cli(db, "ledger").stdout
        self.assertIn("Transactions:", led_txt)
        self.assertIn("-6 scrip", led_txt)
        self.assertIn("hot bowl of noodles", led_txt)

        # Wait 12w --through -> output names ship events
        wait_txt = self._cli(db, "wait", "12w", "--through").stdout
        self.assertIn("Patient Margin", wait_txt)

        # Recap and load both tell the returning player what changed, promises, money, and people met
        for cmd_name in ("recap", "load"):
            out = self._cli(db, cmd_name).stdout
            self.assertIn("206 scrip", out)
            self.assertIn("Return the bowl", out)
            self.assertIn("Wanjiru Lindqvist", out)
            self.assertIn("Patient Margin", out)
            # Zero hidden fact spoilers
            self.assertNotIn("0.2 kpa", out.lower())
            self.assertNotIn("pm-seal-leaking-vacuum", out.lower())

    def test_berth_door_at_1400_plain_phrase_docket_and_early_fact_never_locks_out_remaining_facts(self) -> None:
        db = self.scratch / "actions.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=31, content_dir=REAL_CONTENT, clock_mode="test", player_name="Dee")
            # Walk to Berth 14 and wait until 14:00 (when Ines is working on deck)
            eng.move("docks-concourse")
            eng.move("berth-14")
            eng.wait("7h", through=True)  # ~13:58 -> move to 14:05
            eng.wait("7m", through=True)

            # At 14:05 at Berth 14, looking at the hull/cargo door is listed AND matches plain phrase!
            acts = eng.act_list()["actions"]
            self.assertTrue(
                any("cargo door" in a["label"].lower() for a in acts),
                f"Expected cargo door inspection at 14:00 at Berth 14, got: {acts}",
            )
            prop_door = eng.propose_act("look at the cargo door")
            conf_door = eng.confirm(prop_door["proposal_id"])
            self.assertTrue(conf_door["result"]["succeeded"])
            self.assertIn("cargo door", conf_door["result"]["summary"].lower())
            self.assertNotIn("0.2 kpa", conf_door["result"]["summary"].lower())

            # Walk to Port Office and match `check-public-filing` via plain phrase "pull the docket"
            eng.move("docks-concourse")
            eng.move("port-office")
            prop_docket = eng.propose_act("pull the docket")
            self.assertEqual(prop_docket["action"], "act")
            conf_docket = eng.confirm(prop_docket["proposal_id"])
            self.assertTrue(conf_docket["result"]["succeeded"])
            self.assertEqual(conf_docket["result"]["action_id"], "check-public-filing")

            # Early fact test: even if player ALREADY knows pm-seal-leaking-vacuum, talk-former-hand
            # at Old Company Decks 3 remains available because readings & silence clause are still unlearned!
            with eng._write_tx():
                grant_claim(
                    eng.conn,
                    eng.log,
                    sim_time=eng._current_time(),
                    person_id="dee",
                    fact_id="pm-seal-leaking-vacuum",
                    source_type="told_by",
                    source_person_id="teo",
                    visibility="private",
                )
            eng.move("docks-concourse")
            eng.move("wanjiru-counter")
            eng.move("old-company-decks-3")
            # Wait until Dov is at Old Company Decks 3 (evening/morning, e.g. 20:00)
            eng.wait("6h", through=True)
            prop_dov = eng.propose_act("talk-former-hand")
            conf_dov = eng.confirm(prop_dov["proposal_id"])
            self.assertTrue(conf_dov["result"]["succeeded"])
            learned_ids = {f["fact"] for f in conf_dov["result"]["facts_learned"]}
            self.assertIn("pm-dov-holds-readings", learned_ids)
            self.assertIn("pm-dov-silence-clause", learned_ids)
            self.assertTrue(eng.check()["ok"])

    def test_unknown_command_prints_plain_sentence_never_argparse_usage_dump(self) -> None:
        db = self.scratch / "badcmd.db"
        res = self._cli(db, "hello")
        self.assertEqual(res.returncode, 1)
        self.assertIn("help", res.stdout.lower())
        self.assertNotIn("usage: methuselah", res.stdout.lower())
        self.assertNotIn("usage: methuselah", res.stderr.lower())


if __name__ == "__main__":
    unittest.main()
