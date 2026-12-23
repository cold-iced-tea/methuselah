"""Unit tests for Part C (methuselah/time_flow.py): one way to spend time, decision stops, re-checks, and shift attendance."""

from __future__ import annotations

from pathlib import Path
import unittest

from methuselah.engine import Engine
from methuselah.operations import RefusalError
from methuselah.time_flow import complete_shift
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


if __name__ == "__main__":
    unittest.main()
