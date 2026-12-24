"""Seventh review reproducing tests: heir-loan self-transfer crash, shift+training time double-dip, and thread/heir leaks."""

from __future__ import annotations

import json
import sqlite3
import unittest

from tests.regression.third_review import AMARA, CONTENT, WANJIRU, ReviewCase


class TestSeventhReviewIntersections(ReviewCase):
    """Confirmed Findings 1, 4, and 7 from docs/reviews/2026-12-23-seventh-review.md."""

    def start_sealed(self, seed: int = 1) -> None:
        self.save = self.make_save_path()
        self.ok("new", "--seed", str(seed), "--content", str(CONTENT), "--clock", "test", "--player", "Kash", "--sealed")

    # ---------- Finding 1 (CRITICAL): Loan to own heir crashes on maturity with self-transfer & breaks check/rebuild ----------

    def test_01_loan_to_own_heir_must_not_fail_due_event_or_break_check_and_rebuild(self) -> None:
        """Finding 1 (CRITICAL): Lending to your heir and dying must settle/extinguish cleanly instead of failing with self-transfer."""
        self.start(seed=1)
        self.ok("talk", AMARA, "--topic", "hello")
        # Lend 100 scrip to Amara (due in 30d), have Amara sign, name Amara heir, and die.
        self.do(
            "contract", "offer", "--with", AMARA, "--title", "heir-loan",
            "--amount", "100", "--interest", "10", "--due", "30d",
        )
        self.ok("contract", "sign", "contract-0001", "--by", AMARA)
        self.do("heir", "name", AMARA)
        self.do("attempt", "--text", "airlock accident", "--acts", json.dumps([{"act": "die", "hazard": "vacuum"}]))

        # Wait past 10-day probate and 30-day loan maturity.
        self.wait("35d")

        chk = self.ok("check", storyteller=True)
        self.assertTrue(
            chk["ok"],
            f"Loan to own heir failed on maturity and broke check: {chk.get('errors')}",
        )
        reb = self.call("rebuild")
        self.assertEqual(
            reb.returncode,
            0,
            f"Save cannot be rebuilt after loan-to-heir maturity self-transfer failure: {reb.reason}",
        )

    # ---------- Finding 4 (HIGH): `course drill` and `apprentice train` double-dip hours with an active paid shift ----------

    def test_04a_course_drill_must_not_run_simultaneously_with_active_paid_shift(self) -> None:
        """Finding 4a (HIGH): Running a 4h `course drill` at hiring-hall must not also complete and pay a 4h paid shift."""
        self.start(seed=1)
        # Earn scrip on Veridian Loop so Kash can afford vacuum-safety-cert (280 scrip) at hiring-hall.
        self.ok("move", "docks-concourse")
        self.ok("move", "berths-north")
        self.do("job", "take", "veridian-loop-cargo-hand")
        self.wait("85d")

        self.ok("move", "docks-concourse")
        self.ok("move", "hiring-hall")
        self.do("course", "enroll", "vacuum-safety-cert")
        self.do("job", "take", "hall-freight-sorting")

        bal_before = self.ok("status")["player"]["money"]
        drill_res = self.call("course", "drill", "vacuum-safety-cert")
        bal_after = self.ok("status")["player"]["money"]

        # Either the drill must be refused while on shift, or taking the drill must forfeit shift pay.
        self.assertFalse(
            drill_res.returncode == 0 and bal_after > bal_before,
            f"4h course drill simultaneously completed and paid active 4h shift ({bal_before} -> {bal_after} scrip)",
        )

    def test_04b_apprentice_train_must_not_credit_active_paid_shift_hours(self) -> None:
        """Finding 4b (HIGH): Running a 3h `apprentice train` session must not also credit 180 worked minutes on an active shift."""
        self.start(seed=1)
        self.ok("talk", WANJIRU, "--topic", "hello")
        # Earn enough scrip via 1 dock shift + noodles? Simpler: earn Wanjiru trust or pay fee via Veridian Loop.
        self.ok("move", "docks-concourse")
        self.ok("move", "berths-north")
        self.do("job", "take", "veridian-loop-cargo-hand")
        self.wait("85d")
        self.ok("move", "docks-concourse")
        self.ok("move", "wanjiru-counter")

        appr_res = self.do("apprentice", "ask", WANJIRU, "--skill", "galley-craft", "--fee", "190")
        appr_id = appr_res["result"]["apprenticeship_id"]
        self.do("job", "take", "counter-shift")

        train_res = self.call("apprentice", "train", appr_id)
        jobs = self.ok("status")["jobs"]
        worked_mins = jobs[0]["minutes_worked"] if jobs else 240
        self.assertFalse(
            train_res.returncode == 0 and worked_mins >= 180,
            f"3h apprenticeship training simultaneously credited {worked_mins}m of paid shift work",
        )

    # ---------- Finding 7 (MEDIUM): Unspoken `request do` on sealed save & cross-player `request list` ----------

    def test_07a_sealed_request_do_must_refuse_unspoken_request_before_npc_raises_it(self) -> None:
        """Finding 7a (MEDIUM): On a sealed save, `request do wanjiru-dried-chili` must not succeed when never spoken/listed."""
        self.start_sealed(seed=1)
        self.wait("500m")  # 15:10 — active window, but Kash has never talked to Wanjiru or seen the request!
        self.assertEqual(self.ok("request", "list")["requests"], [])

        res = self.call("request", "do", "wanjiru-dried-chili")
        self.assertEqual(
            res.returncode,
            2,
            f"Unspoken, unlisted request was proposed directly by guessed ID on a sealed save: {res.data}",
        )

    def test_07b_new_arrival_stranger_must_not_inherit_dead_players_request_list(self) -> None:
        """Finding 7b (MEDIUM): A brand-new arrival who never met Wanjiru must not see dead Kash's completed request in `request list`."""
        self.start_sealed(seed=1)
        self.wait("500m")
        # Finding 7a: she must raise it first, so the dead player really did know of it.
        self.ok("talk", "wanjiru-lindqvist", "--act", "ask", "--topic", "need any help?")
        self.do("request", "do", "wanjiru-dried-chili")
        self.do("attempt", "--text", "accident", "--acts", json.dumps([{"act": "die", "hazard": "vacuum"}]))

        # Brand-new stranger new-arrival-1 has met 0 people.
        self.assertEqual(self.ok("status")["player"]["id"], "new-arrival-1")
        reqs = self.ok("request", "list")["requests"]
        self.assertEqual(
            reqs,
            [],
            f"Brand-new stranger inherited dead Kash's completed request history in `request list`: {reqs}",
        )


if __name__ == "__main__":
    unittest.main()
