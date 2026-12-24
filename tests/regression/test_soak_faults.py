"""Regression tests for soak-discovered faults (docs/reviews/2026-12-23-soak.md and 500-seed sweeps)."""

from __future__ import annotations

import json
import sqlite3
import unittest

from tests.regression.third_review import AMARA, WANJIRU, ReviewCase


class TestSoakFaults(ReviewCase):
    """Plain CLI regression tests for every soak-review fault and extra soak-discovered fault."""

    def _assert_check_and_rebuild_clean(self) -> None:
        chk = self.ok("check", "--storyteller")
        self.assertTrue(chk["ok"], f"check --storyteller failed: {chk.get('errors')}")
        self.assertEqual(chk["errors"], [])
        self.ok("rebuild")

    # ---------- Soak Review Fault 1: Remote or late-confirmed shift take ----------

    def test_01_shift_cannot_be_taken_remotely_from_another_place(self) -> None:
        """Fault 1: `job take` on a station shift from a different location must be refused at proposal time."""
        self.start(seed=1060)
        # Kash starts at wanjiru-counter; dock-loading-shift is at docks-concourse.
        self.assert_refused(self.call("job", "take", "dock-loading-shift"))
        self.assertEqual(self.ok("job", "list")["active"], [])
        self._assert_check_and_rebuild_clean()

    def test_01b_shift_proposal_confirmed_after_leaving_workplace_is_refused(self) -> None:
        """Fault 1: Proposing a shift at the workplace then confirming after moving away must be refused."""
        self.start(seed=1)
        prop = self.ok("job", "take", "counter-shift")
        pid = prop["proposal_id"]
        self.ok("move", "berth-14")
        self.assert_refused(self.call("confirm", pid, "--by-player", "Yes"))
        self.assertEqual(self.ok("job", "list")["active"], [])
        self._assert_check_and_rebuild_clean()

    def test_01c_shift_proposal_confirmed_after_open_hours_is_refused(self) -> None:
        """Fault 1: Confirming a shift proposal late (past closing/open-hours span) re-checks live conditions."""
        self.start(seed=1)
        prop = self.ok("job", "take", "counter-shift")
        pid = prop["proposal_id"]
        self.wait("14h")  # 20:50 -> 4h shift runs past 22:00 closing
        self.assert_refused(self.call("confirm", pid, "--by-player", "Yes"))
        self.assertEqual(self.ok("job", "list")["active"], [])
        self._assert_check_and_rebuild_clean()

    # ---------- Soak Review Fault 2: Closing an appointment promise releases its timers ----------

    def test_02_promise_break_on_appointment_cancels_timers_and_prevents_visit(self) -> None:
        """Fault 2: Breaking an appointment promise must cancel its start/end due events and stop the visit."""
        self.start(seed=22)
        ask = self.do(
            "attempt",
            "--text",
            "arrange meeting",
            "--acts",
            json.dumps(
                [
                    {
                        "act": "ask",
                        "who": "wanjiru",
                        "request": "review plans",
                        "meet_place": "docks-concourse",
                        "meet_in": "30m",
                    }
                ]
            ),
        )
        prom_id = ask["result"]["acts"][0]["appointment_id"]
        self.ok("promise", "break", prom_id)

        conn = sqlite3.connect(self.save)
        try:
            pending = conn.execute(
                "SELECT id FROM due_events WHERE status = 'pending' AND id LIKE ?",
                (f"appt:{prom_id}:%",),
            ).fetchall()
            self.assertEqual(pending, [], f"Orphaned appointment due events left after promise break: {pending}")
        finally:
            conn.close()

        self._assert_check_and_rebuild_clean()

        # Waiting past the meeting time must NOT summon Wanjiru to docks-concourse.
        self.wait("40m")
        self.ok("move", "docks-concourse")
        conn = sqlite3.connect(self.save)
        try:
            ov = conn.execute(
                "SELECT override_location_id FROM people WHERE id = ?",
                (WANJIRU,),
            ).fetchone()
            self.assertIsNotNone(ov)
            self.assertNotEqual(ov[0], "docks-concourse")
        finally:
            conn.close()
        self._assert_check_and_rebuild_clean()

    def test_02b_promise_keep_and_mid_visit_break_release_timers_and_override(self) -> None:
        """Fault 2: Keeping an appointment or breaking it mid-visit cancels remaining timers and clears override."""
        # Case A: promise keep before start
        self.start(seed=22)
        ask = self.do(
            "attempt",
            "--text",
            "arrange meeting",
            "--acts",
            json.dumps(
                [
                    {
                        "act": "ask",
                        "who": "wanjiru",
                        "request": "review plans",
                        "meet_place": "docks-concourse",
                        "meet_in": "30m",
                    }
                ]
            ),
        )
        prom_id = ask["result"]["acts"][0]["appointment_id"]
        self.ok("promise", "keep", prom_id)
        self._assert_check_and_rebuild_clean()

        # Case B: promise break mid-visit (after start fired, before end fires)
        self.start(seed=22)
        ask2 = self.do(
            "attempt",
            "--text",
            "arrange meeting",
            "--acts",
            json.dumps(
                [
                    {
                        "act": "ask",
                        "who": "wanjiru",
                        "request": "review plans",
                        "meet_place": "docks-concourse",
                        "meet_in": "30m",
                    }
                ]
            ),
        )
        prom_id2 = ask2["result"]["acts"][0]["appointment_id"]
        self.wait("35m")  # start fired at +30m, end is at +60m
        self.ok("promise", "break", prom_id2)

        conn = sqlite3.connect(self.save)
        try:
            pending = conn.execute(
                "SELECT id FROM due_events WHERE status = 'pending' AND id LIKE ?",
                (f"appt:{prom_id2}:%",),
            ).fetchall()
            self.assertEqual(pending, [], f"Orphaned end timer left after mid-visit break: {pending}")
            ov = conn.execute(
                "SELECT override_location_id, override_until FROM people WHERE id = ?",
                (WANJIRU,),
            ).fetchone()
            self.assertIsNotNone(ov)
            self.assertIsNone(ov[0], f"Guest override was not cleared on mid-visit break: {ov}")
        finally:
            conn.close()
        self._assert_check_and_rebuild_clean()

    # ---------- Soak Review Fault 3: Simultaneous active shifts ----------

    def test_03_cannot_hold_multiple_active_shifts_simultaneously(self) -> None:
        """Fault 3: A worker already holding an active shift cannot take a second shift."""
        self.start(seed=1116)
        self.do("job", "take", "counter-shift")

        # Proposing another shift (even at the same or another workplace) must be refused.
        self.assert_refused(self.call("job", "take", "counter-shift"))
        self.assert_refused(self.call("job", "take", "hall-freight-sorting"))

        # Even if a proposal existed before taking a shift, confirming the second shift must be refused.
        self.start(seed=1116)
        p1 = self.ok("job", "take", "counter-shift")["proposal_id"]
        p2 = self.ok("job", "take", "counter-shift")["proposal_id"]
        self.ok("confirm", p1, "--by-player", "Yes")
        self.assert_refused(self.call("confirm", p2, "--by-player", "Yes"))

        active_shifts = [j for j in self.ok("job", "list")["active"] if j.get("kind") == "shift"]
        self.assertEqual(len(active_shifts), 1)
        self._assert_check_and_rebuild_clean()

    # ---------- Extra Fault 4 (unseen soak seed 5483): Notice pause at same timestamp skips co-scheduled end ----------

    def test_04_notice_pause_drains_same_timestamp_events_before_stopping(self) -> None:
        """Extra Fault 4 (seed 5483): Pausing on a notice at timestamp T must still drain other events due at T."""
        self.start(seed=1)
        # At 06:50, schedule prom_one at docks-concourse in 1h -> [07:50, 08:20].
        a1 = self.do(
            "attempt",
            "--text",
            "meeting one",
            "--acts",
            json.dumps(
                [
                    {
                        "act": "ask",
                        "who": "tunde",
                        "request": "talk cargo",
                        "meet_place": "docks-concourse",
                        "meet_in": "1h",
                    }
                ]
            ),
        )
        prom_one = a1["result"]["acts"][0]["appointment_id"]
        # Pass 30m while staying at wanjiru-counter -> now 07:20.
        self.do(
            "attempt",
            "--text",
            "wait half hour",
            "--acts",
            json.dumps([{"act": "spend_time", "duration": "30m"}]),
        )
        # Schedule prom_two at wanjiru-counter in 1h -> starts at 08:20 (exact end of prom_one!).
        self.do(
            "attempt",
            "--text",
            "meeting two",
            "--acts",
            json.dumps(
                [
                    {
                        "act": "ask",
                        "who": "amara",
                        "request": "check manifests",
                        "meet_place": "wanjiru-counter",
                        "meet_in": "1h",
                    }
                ]
            ),
        )
        # Spend 3h without --through: prom_two:start emits a notice at 08:20 and pauses spend_time.
        # prom_one:end is ALSO due at 08:20 and MUST be drained before returning!
        self.do(
            "attempt",
            "--text",
            "wait for meeting",
            "--acts",
            json.dumps([{"act": "spend_time", "duration": "3h"}]),
        )

        conn = sqlite3.connect(self.save)
        try:
            row = conn.execute("SELECT status FROM promises WHERE id = ?", (prom_one,)).fetchone()
            self.assertIsNotNone(row)
            self.assertNotEqual(
                row[0],
                "open",
                f"Appointment {prom_one} remained open past its end time when a co-scheduled notice paused spend_time",
            )
        finally:
            conn.close()
        self._assert_check_and_rebuild_clean()

    def test_05_confirm_rechecks_live_conditions_on_late_promise_and_contract_proposals(self) -> None:
        """Confirm re-checks live conditions via shared validators for promise_add and contract_offer."""
        self.start(seed=1)
        # Promise proposed with 30m deadline, then waited past deadline -> confirm must refuse.
        p_prom = self.ok("promise", "add", "--to", "wanjiru", "--text", "Bring wrench", "--due", "30m")
        self.wait("45m")
        self.assert_refused(self.call("confirm", p_prom["proposal_id"], "--by-player", "Yes"))

        # Custom contract proposed for 100 scrip, then player spends down below 100 -> confirm must refuse.
        p_con = self.ok(
            "contract",
            "offer",
            "--with",
            "wanjiru",
            "--title",
            "Side loan",
            "--amount",
            "200",
            "--due",
            "2d",
        )
        self.do("pay", "wanjiru", "50", "--for", "tea and snacks")
        self.assert_refused(self.call("confirm", p_con["proposal_id"], "--by-player", "Yes"))
        self._assert_check_and_rebuild_clean()


if __name__ == "__main__":
    unittest.main()
