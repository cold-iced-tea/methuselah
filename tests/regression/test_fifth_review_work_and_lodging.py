"""Fifth review regression tests for Findings 4, 5, 6, 7, and 10 (lodging, shifts, movement, and heirs)."""

from __future__ import annotations

import json
import sqlite3
import unittest

from methuselah.clock import seconds_between
from tests.regression.third_review import AMARA, HAND, WANJIRU, ReviewCase, credits

CARGO = "veridian-loop-cargo-hand"


class TestFifthReviewWorkAndLodging(ReviewCase):
    """Confirmed faults 4, 5, 6, 7, and 10 from docs/reviews/2026-12-23-fifth-review.md."""

    def try_acts(self, acts: list[dict]) -> dict:
        return self.do("attempt", "--text", "test", "--acts", json.dumps(acts))

    # ---------- Finding 4 (HIGH): Bunk nightly charges freeze permanently after a ship voyage ----------

    def test_04_bunk_nights_must_resume_counting_down_after_ship_voyage(self) -> None:
        """Finding 4 (HIGH): Returning from a ship voyage must restart daily bunk charges instead of freezing at 4 forever."""
        self.start(seed=1)
        self.do("job", "take", HAND)
        self.wait("63d")

        bunk_at_return = self.ok("status")["bunk"]
        self.assertEqual(bunk_at_return["nights_left"], 4)

        # Spend 5 more days back on station: 4 paid nights must count down to 0 and lock!
        self.wait("5d")
        bunk_after = self.ok("status")["bunk"]
        self.assertEqual(
            bunk_after["nights_left"],
            0,
            f"Bunk nights stayed frozen at {bunk_after['nights_left']} five days after returning to station",
        )
        self.assertTrue(bunk_after["locked"])

    # ---------- Finding 5 (HIGH): Walking away before shift end still pays full wages ----------

    def test_05_leaving_shift_during_final_minutes_must_forfeit_wages(self) -> None:
        """Finding 5 (HIGH): Starting a walk away from the counter 5m before shift completion must not pay 38 scrip."""
        for mode in ("move", "attempt_walk"):
            with self.subTest(mode=mode):
                self.start(seed=1)
                self.do("job", "take", "counter-shift")
                self.wait("235m")  # 10:45 (5 minutes before 10:50 shift end)

                if mode == "move":
                    self.ok("move", "berth-14")  # 8-minute walk -> arrives 10:53
                else:
                    self.try_acts([{"act": "walk", "to": "berth-14"}])

                ledger = self.ledger()
                self.assertEqual(
                    ledger["balances"]["kash"],
                    212,
                    f"{mode} starting 5m before shift end still paid full shift wage (balance={ledger['balances']['kash']})",
                )
                self.assertNotIn(38, credits(ledger, "kash"))

    # ---------- Finding 6 (HIGH): Boarding a ship leaves an active shift stuck active ----------

    def test_06_boarding_ship_must_forfeit_active_station_shift(self) -> None:
        """Finding 6 (HIGH): Departing aboard Veridian Loop during counter-shift must forfeit the shift immediately."""
        self.start(seed=1)
        self.ok("move", "docks-concourse")
        self.ok("move", "berths-north")
        self.do("job", "take", CARGO)
        self.ok("move", "docks-concourse")
        self.ok("move", "wanjiru-counter")

        # Wait to 11:00 on 2260-08-28, one hour before Veridian Loop departs at 12:00.
        cur_time = self.public()["time"]
        mins = seconds_between(cur_time, "2260-08-28T11:00:00Z") // 60
        self.wait(f"{mins}m")
        self.do("job", "take", "counter-shift")

        # 5 hours later Kash is underway aboard ship:veridian-loop; counter-shift must no longer be active.
        self.wait("5h")
        self.assertEqual(self.public()["place"]["id"], "ship:veridian-loop")
        active_ids = [j["id"] for j in self.ok("job", "list")["active"]]
        self.assertNotIn(
            "counter-shift",
            active_ids,
            f"Active station shift remained stuck active after boarding ship: {active_ids}",
        )

    # ---------- Finding 7 (HIGH): Resident heirs inherit into a locked None bunk ----------

    def test_07_resident_heir_must_not_inherit_locked_none_bunk_or_leave_dead_tick_pending(self) -> None:
        """Finding 7 (HIGH): Resident heir Amara must not show a locked None bunk, and Kash's bunk tick must cancel."""
        self.start(seed=1)
        self.ok("talk", "amara", "--topic", "hello")
        self.wait("10m")
        self.ok("move", "docks-concourse")
        self.ok("move", "port-office")
        self.do("heir", "name", AMARA)
        self.try_acts([{"act": "die", "hazard": "vacuum"}])

        self.assertEqual(self.public()["player"]["id"], AMARA)
        bunk = self.ok("status")["bunk"]
        self.assertFalse(
            bunk["locked"] and bunk["place_id"] is None,
            f"Resident heir Amara immediately shows locked bunk with place_id=None: {bunk}",
        )

        conn = sqlite3.connect(self.save)
        try:
            stale = conn.execute(
                "SELECT id FROM due_events WHERE kind = 'bunk_night_tick' AND status = 'pending' AND id LIKE 'bunk:kash:%'"
            ).fetchall()
            self.assertEqual(stale, [], f"Deceased Kash still has pending bunk_night_tick due events: {stale}")
        finally:
            conn.close()

    # ---------- Finding 10 (MEDIUM): Employer-turned-player can take own shift and fail ----------

    def test_10_employer_who_inherits_player_control_must_not_take_and_jam_own_shift(self) -> None:
        """Finding 10 (MEDIUM): Wanjiru inheriting control must not take counter-shift only to fail with self-transfer."""
        self.start(seed=1)
        self.ok("talk", WANJIRU, "--topic", "hello")
        self.wait("10m")
        self.ok("move", "docks-concourse")
        self.ok("move", "port-office")
        self.do("heir", "name", WANJIRU)
        self.ok("move", "docks-concourse")
        self.ok("move", "wanjiru-counter")
        self.try_acts([{"act": "die", "hazard": "vacuum"}])
        self.assertEqual(self.public()["player"]["id"], WANJIRU)

        take_res = self.call("job", "take", "counter-shift")
        if take_res.returncode == 0:
            self.assert_ok(self.confirm(self.assert_ok(take_res)))
            self.wait("4h")
            hist = self.ok("history", "--limit", "50", storyteller=True)["events"]
            failed = [e for e in hist if e["type"] == "due_event_failed"]
            self.assertEqual(failed, [], f"Self-employed shift failed on completion: {failed}")
            active_ids = [j["id"] for j in self.ok("job", "list")["active"]]
            self.assertNotIn("counter-shift", active_ids, "Self-employed shift remained stuck active after 4h")
        else:
            self.assert_refused(take_res)


if __name__ == "__main__":
    unittest.main()
