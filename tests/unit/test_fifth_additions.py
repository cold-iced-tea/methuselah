"""Unit tests covering Fifth additions: computed schedules, guarded topics, appearance, opening offers, and prose CLI."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

from methuselah.engine import Engine
from tests.scratch import cleanup_scratch, make_test_scratch

REPO_ROOT = Path(__file__).resolve().parents[2]
REAL_CONTENT = REPO_ROOT / "content"


class FifthAdditionsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = make_test_scratch(self.id(), "unit-fifth")

    def tearDown(self) -> None:
        cleanup_scratch(self.scratch)

    def _cli(self, db: Path, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "methuselah", "--save", str(db), *args],
            capture_output=True,
            text=True,
            cwd=str(REPO_ROOT),
        )

    def test_computed_schedules_keep_12_week_log_small_and_accurate(self) -> None:
        db = self.scratch / "sched.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=42, content_dir=REAL_CONTENT, clock_mode="test")
            # At 06:50, Wanjiru is running the counter at wanjiru-counter
            look_am = eng.look(storyteller=True)
            am_ids = {p["id"] for p in look_am["people"]}
            self.assertIn("wanjiru-lindqvist", am_ids)

            # Wait 14h -> 20:50: Wanjiru is off shift at middle-rings-plaza (computed, no routine move event logged)
            eng.wait("14h", through=True)
            look_pm = eng.look(storyteller=True)
            pm_ids = {p["id"] for p in look_pm["people"]}
            self.assertNotIn("wanjiru-lindqvist", pm_ids)
            routine_moves = eng.conn.execute(
                "SELECT COUNT(*) AS n FROM events WHERE event_type = 'person_moved' AND actor_id = 'wanjiru-lindqvist'"
            ).fetchone()["n"]
            self.assertEqual(routine_moves, 0)

            # Wait 12w total -> hundreds of events at most, never tens of thousands
            eng.wait("12w", through=True)
            chk = eng.check(storyteller=True)
            self.assertTrue(chk["ok"], chk["errors"])
            self.assertLess(chk["event_count"], 900)

    def test_appearance_guarded_topics_full_utterance_and_storyteller_talk(self) -> None:
        db = self.scratch / "talk.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=42, content_dir=REAL_CONTENT, clock_mode="test")
            look_data = eng.look()
            wanjiru_view = next(p for p in look_data["people"] if "watchful woman" in p["display"].lower())
            # Stranger view uses appearance and opaque ref, never id or job title
            self.assertNotIn("id", wanjiru_view)
            self.assertTrue(wanjiru_view["ref"].startswith("person-"))
            self.assertNotIn("counter owner", wanjiru_view["display"].lower())

            # Asking Wanjiru about work returns her topic voice AND open offers
            t_work = eng.talk("wanjiru-lindqvist", topic="work")
            self.assertTrue(t_work["topics"])
            self.assertIn("three clocks", t_work["topics"][0]["says"].lower())
            offer_ids = {o["id"] for o in t_work["general"]["offers"]}
            self.assertTrue({"counter-shift", "clinic-parcel", "patient-margin-general-hand"}.issubset(offer_ids))
            self.assertNotIn("storyteller_only", t_work)

            # Asking Wanjiru with --storyteller exposes wants and holding_back
            t_st = eng.talk("wanjiru-lindqvist", topic="work", storyteller=True)
            self.assertIn("storyteller_only", t_st)
            self.assertTrue(t_st["storyteller_only"]["wants"])
            self.assertTrue(t_st["storyteller_only"]["holding_back"])

            # Walk to Old Company Decks 3 and talk to Dov
            eng.move("old-company-decks-3")
            # Cold stranger asking about the seal gets deflected and learns ZERO hidden facts
            cold = eng.talk("dov-amadi", topic="seal")
            self.assertTrue(cold["topics"])
            self.assertIn("don't know you", cold["topics"][0]["says"].lower())
            self.assertEqual(cold["shared"], [])

            # Telling Dov the full context ("Wanjiru offered me your berth on the Patient Margin, why did you quit over the seal?")
            warm = eng.talk(
                "dov-amadi",
                topic="Wanjiru offered me your berth on the Patient Margin, why did you quit over the seal?",
            )
            self.assertTrue(warm["topics"])
            self.assertTrue(any("0.2 kpa" in t["says"].lower() for t in warm["topics"]))
            self.assertIn("0.2 kpa", warm["topics"][0]["says"].lower())
            # Player-facing talk returns an opaque note ref (no raw fact id), accepted by why
            self.assertNotIn("pm-seal-leaking-vacuum", json.dumps(warm))
            self.assertTrue(warm["notes"])
            note_ref = warm["notes"][0]["note"]
            self.assertTrue(note_ref.startswith("note-"))
            self.assertEqual(eng.why(note_ref)["fact"], "pm-seal-leaking-vacuum")

    def test_all_three_opening_offers_real_from_first_minute(self) -> None:
        # 1. Counter shift
        db1 = self.scratch / "shift.db"
        with Engine(db1) as eng:
            eng.new_campaign(seed=42, content_dir=REAL_CONTENT, clock_mode="test")
            p = eng.propose_job_take("counter-shift")
            eng.confirm(p["proposal_id"])
            res1 = eng.job_work("counter-shift")
            # Shift pauses at 08:20 when the mutter happens at Wanjiru's Counter, then resumes to completion
            self.assertTrue(res1["paused"])
            res = eng.job_work("counter-shift")
            self.assertEqual(res["pay"], 38)
            self.assertEqual(res["hours"], 4)
            self.assertTrue(res["meal_included"])
            self.assertEqual(eng.brief()["public"]["player"]["money"], 250)
            self.assertTrue(eng.check()["ok"])

        # 2. Clinic parcel delivery (due by 09:00 to Sunniva at Spinning Ward Clinic)
        db2 = self.scratch / "parcel.db"
        with Engine(db2) as eng:
            eng.new_campaign(seed=42, content_dir=REAL_CONTENT, clock_mode="test")
            p = eng.propose_job_take("clinic-parcel")
            eng.confirm(p["proposal_id"])
            # Walk shortest path: wanjiru-counter -> docks-concourse -> middle-rings-plaza -> inner-rings-commons -> clinic-spinning-ward
            # Let's discover shortest path dynamically from routes
            from methuselah.world import shortest_path
            _, path = shortest_path(eng.conn, "wanjiru-counter", "clinic-spinning-ward")
            for step_place in path[1:]:
                eng.move(step_place)
            res = eng.job_work("clinic-parcel")
            self.assertEqual(res["pay"], 15)
            self.assertEqual(res["delivered_to"], "sunniva-achebe")
            self.assertTrue(res["completed"])
            self.assertEqual(eng.brief()["public"]["player"]["money"], 227)
            self.assertTrue(eng.check()["ok"])

        # 3. Patient Margin open berth (taken minute 0, seal repaired, paid 1,400 on return)
        db3 = self.scratch / "berth.db"
        with Engine(db3) as eng:
            eng.new_campaign(seed=42, content_dir=REAL_CONTENT, clock_mode="test")
            p = eng.propose_job_take("patient-margin-general-hand")
            eng.confirm(p["proposal_id"])
            # Repair the seal so Patient Margin returns safely (ask Wanjiru about Dov first so Dov opens up)
            eng.talk("wanjiru-lindqvist", topic="dov")
            eng.move("old-company-decks-3")
            p = eng.propose_act("talk-former-hand")
            eng.confirm(p["proposal_id"])
            eng.wait("1h")
            eng.move("wanjiru-counter")
            eng.move("docks-concourse")
            eng.move("repair-yard")
            p = eng.propose_act("ask-repair-quote")
            eng.confirm(p["proposal_id"])
            eng.move("docks-concourse")
            eng.move("wanjiru-counter")
            p = eng.propose_act("offer-repair-loan")
            eng.confirm(p["proposal_id"])
            eng.move("docks-concourse")
            eng.move("berth-14")
            p = eng.propose_act("sign-loan-protect-source")
            eng.confirm(p["proposal_id"])
            eng.wait("12w", through=True)
            # Player started with 212, lent 200, repaid 216 (+16 net -> 228), plus 1,400 berth wage, minus station living costs!
            led_end = eng.ledger(storyteller=True)
            kash_liv = sum(-ln["delta"] for e in led_end["entries"] if e["type"] == "living_costs" for ln in e["lines"] if ln["account"] == "kash" and ln["delta"] < 0)
            self.assertEqual(eng.brief()["public"]["player"]["money"], 1628 - kash_liv)
            job_row = eng.conn.execute("SELECT status FROM jobs WHERE id = 'patient-margin-general-hand'").fetchone()
            self.assertEqual(job_row["status"], "completed")
            self.assertTrue(eng.check()["ok"])

    def test_text_output_is_readable_prose_never_raw_json(self) -> None:
        db = self.scratch / "prose.db"
        commands = [
            ("new", "--seed", "42", "--content", "content", "--clock", "test"),
            ("load",),
            ("help",),
            ("look",),
            ("people",),
            ("talk", "wanjiru-lindqvist", "--topic", "work"),
            ("talk", "wanjiru-lindqvist", "--topic", "work", "--storyteller"),
            ("record", "--with", "wanjiru-lindqvist", "--text", "Spoke at the counter."),
            ("job", "list"),
            ("job", "take", "counter-shift"),
            ("confirm", "prop-0001"),
            ("contract", "show"),
            ("promise", "list"),
            ("act",),
            ("move", "docks-concourse"),
            ("wait", "10m"),
            ("brief",),
            ("brief", "--storyteller"),
            ("history",),
            ("ledger",),
            ("check",),
            ("rebuild",),
        ]
        for args in commands:
            res = self._cli(db, *args)
            self.assertEqual(res.returncode, 0, f"Command {args} failed: {res.stdout} {res.stderr}")
            out = res.stdout.strip()
            self.assertTrue(out, f"Empty stdout for {args}")
            self.assertFalse(out.startswith("{") or out.startswith("["), f"Raw JSON output for {args}: {out[:120]}")
            with self.assertRaises(json.JSONDecodeError, msg=f"Stdout parsed as JSON for {args}"):
                json.loads(out)
        # Human-readable time format in prose output (not raw ISO 2260-08-14T06:50:00Z)
        look_txt = self._cli(db, "look").stdout
        self.assertIn("Tuesday 14 August,", look_txt)
        self.assertNotIn("T06:50:00Z", look_txt)

    def test_ambiguous_woman_refusal_and_waking_sleeping_npc(self) -> None:
        db = self.scratch / "liveplay.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=42, content_dir=REAL_CONTENT, clock_mode="test")
            # Wait 90m -> 08:20 when both Wanjiru and Ines Barrow are at wanjiru-counter
            eng.wait("90m")
            from methuselah.operations import RefusalError
            with self.assertRaises(RefusalError) as ctx:
                eng.talk("the woman", topic="work")
            msg = str(ctx.exception).lower()
            self.assertIn("more than one", msg)
            self.assertIn("watchful woman", msg)
            self.assertIn("compact woman", msg)
            # Must NOT leak unmet names
            self.assertNotIn("ines barrow", msg)

            # Move to old-company-decks-3 at night when Dov is sleeping (00:00-06:00)
            eng.move("old-company-decks-3")
            eng.wait("18h")  # 02:20 next morning -> Dov is sleeping
            woke = eng.talk("dov-amadi", topic="self")
            self.assertIn("woken", woke)
            self.assertIn("sleep", woke["woken"]["previous_activity"].lower())
            woke_evs = eng.conn.execute(
                "SELECT COUNT(*) AS n FROM events WHERE event_type = 'person_woken'"
            ).fetchone()["n"]
            self.assertEqual(woke_evs, 1)
            self.assertTrue(eng.check()["ok"])

    def test_readable_history_job_next_step_and_single_file_wal_copy(self) -> None:
        db = self.scratch / "journal.db"
        self.assertEqual(self._cli(db, "new", "--seed", "42", "--content", "content", "--clock", "test").returncode, 0)
        self.assertEqual(self._cli(db, "job", "take", "counter-shift").returncode, 0)
        conf_out = self._cli(db, "confirm", "prop-0001").stdout
        self.assertIn("Next:", conf_out)
        self.assertIn("job work counter-shift", conf_out)

        hist_out = self._cli(db, "history").stdout
        self.assertIn("Tuesday 14 August", hist_out)
        self.assertNotIn("[trace_added]", hist_out)
        self.assertNotIn("claims-exchange", hist_out)
        self.assertNotIn("#", hist_out)

        # Copying ONLY the .db file (without -wal/-shm) must produce a complete, valid save!
        copy_db = self.scratch / "journal-copy.db"
        shutil.copyfile(db, copy_db)
        with Engine(copy_db) as copied:
            chk = copied.check(storyteller=True)
            self.assertTrue(chk["ok"], chk["errors"])
            self.assertGreater(chk["event_count"], 50)


if __name__ == "__main__":
    unittest.main()
