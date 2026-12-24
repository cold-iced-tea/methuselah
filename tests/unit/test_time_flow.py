"""Unit tests for Part C (methuselah/time_flow.py): one way to spend time, decision stops, re-checks, and shift attendance."""

from __future__ import annotations

from pathlib import Path
import unittest

from methuselah.engine import Engine
from methuselah.lodging import (
    bunk_status_for_person,
    on_person_boards_ship_lodging,
    on_person_dies_lodging,
    on_person_disembarks_ship_lodging,
    verify_lodging,
)
from methuselah.operations import RefusalError
from methuselah.time_flow import (
    complete_shift,
    on_person_boards_ship_shifts,
    on_person_dies_shifts,
    verify_shifts,
    verify_work_and_lodging,
)
from tests.scratch import cleanup_scratch, make_test_scratch

REPO_ROOT = Path(__file__).resolve().parents[2]
REAL_CONTENT = REPO_ROOT / "content"


class TimeFlowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = make_test_scratch(self.id(), "unit-time-flow")

    def tearDown(self) -> None:
        cleanup_scratch(self.scratch)

    def test_move_respects_pending_decision_and_npc_sign_clears_it(self) -> None:
        db = self.scratch / "decision.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=1, content_dir=REAL_CONTENT, clock_mode="test")
            eng.talk("tunde-bhatt", topic="hello")
            prop = eng.propose_contract_offer(
                counterparty="tunde-bhatt", title="One hour", amount=50, due="1h"
            )
            conf = eng.confirm(prop["proposal_id"])
            cid = conf["result"]["contract"]["id"]

            # Wait hits decision pause at 07:20
            stop = eng.wait("1h")
            self.assertTrue(stop["stopped_for_decision"])
            stop_minute = stop["game_minute"]

            # Move must NOT consume the pending decision
            with self.assertRaises(RefusalError):
                eng.move("docks-concourse")
            self.assertEqual(eng.brief()["public"]["game_minute"], stop_minute)
            self.assertEqual(eng.brief()["public"]["place"]["id"], "wanjiru-counter")
            self.assertTrue(eng.wait("1m")["stopped_for_decision"])

            # NPC signing clears the pending decision stop
            eng.contract_sign(cid, by="tunde-bhatt")
            eng.move("docks-concourse")
            res = eng.wait("2h")
            self.assertFalse(res["stopped_for_decision"])
            self.assertTrue(eng.check()["ok"])

    def test_continuous_attendance_forfeits_shift_when_leaving_workplace(self) -> None:
        db = self.scratch / "attendance.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=1, content_dir=REAL_CONTENT, clock_mode="test")
            prop = eng.propose_job_take("counter-shift")
            eng.confirm(prop["proposal_id"])

            # Leaving wanjiru-counter forfeits the active shift immediately
            eng.move("docks-concourse")
            self.assertEqual(eng.status()["jobs"], [])

            # Returning and waiting out the original 4 hours must NOT pay 38 scrip
            eng.wait("3h", through=True)
            eng.move("wanjiru-counter")
            eng.wait("2h", through=True)
            self.assertEqual(eng.brief()["public"]["player"]["money"], 212)
            self.assertTrue(eng.check()["ok"])

    def test_complete_shift_hook_delegates_wage_payout_to_obligations_caller(self) -> None:
        db = self.scratch / "hook.db"
        called: list[tuple[str, str, int]] = []

        def fake_obligations_hook(conn, event_log, *, job, person_id, sim_time):
            called.append((job["id"], person_id, int(job["pay"])))

        with Engine(db) as eng:
            eng.new_campaign(seed=1, content_dir=REAL_CONTENT, clock_mode="test")
            prop = eng.propose_job_take("counter-shift")
            eng.confirm(prop["proposal_id"])
            with eng._write_tx():
                comp = complete_shift(
                    eng.conn,
                    eng.log,
                    job_id="counter-shift",
                    person_id="kash",
                    sim_time=eng._current_time(),
                    pay_wages_hook=fake_obligations_hook,
                )
            self.assertIsNotNone(comp)
            self.assertEqual(called, [("counter-shift", "kash", 38)])
            # Because custom hook handled payout, default transfer did NOT also run
            self.assertEqual(eng.brief()["public"]["player"]["money"], 212)
            # Calling complete_shift a second time returns None (job is no longer active / already done today)
            with eng._write_tx():
                again = complete_shift(
                    eng.conn,
                    eng.log,
                    job_id="counter-shift",
                    person_id="kash",
                    sim_time=eng._current_time(),
                    pay_wages_hook=fake_obligations_hook,
                )
            self.assertIsNone(again)
            self.assertTrue(eng.check()["ok"])

    def test_lodging_transition_handlers_and_resident_heir_bunk_purchase(self) -> None:
        db = self.scratch / "lodging_handlers.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=1, content_dir=REAL_CONTENT, clock_mode="test")
            with eng._write_tx():
                on_person_boards_ship_lodging(
                    eng.conn, eng.log, person_id="kash", ship_id="patient-margin", sim_time=eng._current_time()
                )
            pending_board = eng.conn.execute(
                "SELECT id FROM due_events WHERE kind = 'bunk_night_tick' AND status = 'pending' AND id LIKE 'bunk:kash:%'"
            ).fetchall()
            self.assertEqual(pending_board, [])

            # Disembarking restarts the 06:00 bunk tick and refreshes bunk_paid_until
            with eng._write_tx():
                on_person_disembarks_ship_lodging(
                    eng.conn, eng.log, person_id="kash", sim_time="2260-10-16T06:50:00Z"
                )
            pending_ret = eng.conn.execute(
                "SELECT id, due_time FROM due_events WHERE kind = 'bunk_night_tick' AND status = 'pending' AND id LIKE 'bunk:kash:%'"
            ).fetchall()
            self.assertEqual(len(pending_ret), 1)
            self.assertEqual(pending_ret[0]["due_time"], "2260-10-17T06:00:00Z")

            # Dying cancels the pending bunk tick cleanly
            with eng._write_tx():
                on_person_dies_lodging(
                    eng.conn, eng.log, person_id="kash", sim_time="2260-10-16T07:00:00Z"
                )
            pending_dead = eng.conn.execute(
                "SELECT id FROM due_events WHERE kind = 'bunk_night_tick' AND status = 'pending' AND id LIKE 'bunk:kash:%'"
            ).fetchall()
            self.assertEqual(pending_dead, [])

            # Resident without bunk_place_id is never locked out of None bunk
            amara = eng.conn.execute("SELECT * FROM people WHERE id = 'amara-ndiaye'").fetchone()
            amara_bunk = bunk_status_for_person(eng.conn, amara)
            self.assertIsNone(amara_bunk["place_id"])
            self.assertFalse(amara_bunk["locked"])
            self.assertIsNone(amara_bunk["warning"])

    def test_lodging_resumed_at_day_63_locks_bunk_by_day_70(self) -> None:
        """Once disembarkation resumes bunk ticks on Day 63 with 4 nights left, Day 70 has 0 nights and locked=True."""
        db = self.scratch / "day70_bunk.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=1, content_dir=REAL_CONTENT, clock_mode="test")
            p = eng.propose_job_take("patient-margin-general-hand")
            eng.confirm(p["proposal_id"])
            # Wait through Day 63 return (2260-10-16T06:50:00Z) where 4 nights remain
            eng.wait("63d", through=True)
            self.assertEqual(eng.status()["bunk"]["nights_left"], 4)
            # Simulate transitions.py invoking on_person_disembarks_ship_lodging on arrival
            with eng._write_tx():
                on_person_disembarks_ship_lodging(
                    eng.conn, eng.log, person_id="kash", sim_time=eng._current_time()
                )
            # Uninterrupted wait to Day 70 (7 more days on station) counts 4 -> 0 and locks the bunk
            eng.wait("7d", through=True)
            bunk_day_70 = eng.status()["bunk"]
            self.assertEqual(bunk_day_70["nights_left"], 0)
            self.assertTrue(bunk_day_70["locked"])
            self.assertTrue(eng.check()["ok"])

    def test_shift_transition_handlers_and_invariants_catch_faults(self) -> None:
        db = self.scratch / "invariants.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=1, content_dir=REAL_CONTENT, clock_mode="test")
            prop = eng.propose_job_take("counter-shift")
            eng.confirm(prop["proposal_id"])
            self.assertEqual(verify_work_and_lodging(eng.conn), [])

            # Boarding a ship forfeits the active station shift cleanly
            with eng._write_tx():
                forfeited = on_person_boards_ship_shifts(
                    eng.conn, eng.log, person_id="kash", ship_id="veridian-loop", sim_time=eng._current_time()
                )
            self.assertEqual(forfeited, ["counter-shift"])
            self.assertEqual(eng.status()["jobs"], [])
            self.assertEqual(verify_work_and_lodging(eng.conn), [])

            # Re-take shift, then worker death closes shift and timer cleanly
            prop2 = eng.propose_job_take("counter-shift")
            eng.confirm(prop2["proposal_id"])
            with eng._write_tx():
                closed = on_person_dies_shifts(eng.conn, eng.log, person_id="kash", sim_time=eng._current_time())
            self.assertEqual(closed, ["counter-shift"])
            self.assertEqual(verify_shifts(eng.conn), [])

            # Deliberately corrupt lodging tick -> verify_lodging catches missing tick
            eng.conn.execute("DELETE FROM due_events WHERE kind = 'bunk_night_tick'")
            lodging_errs = verify_lodging(eng.conn)
            self.assertTrue(any("no pending bunk_night_tick" in e for e in lodging_errs), lodging_errs)

            # Deliberately corrupt active shift without timer -> verify_shifts catches it
            eng.conn.execute("UPDATE jobs SET status = 'active', holder_id = 'kash' WHERE id = 'counter-shift'")
            shift_errs = verify_shifts(eng.conn)
            self.assertTrue(any("no pending job_shift_complete" in e for e in shift_errs), shift_errs)


if __name__ == "__main__":
    unittest.main()
