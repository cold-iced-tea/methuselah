"""Acceptance tests: autonomous 12-week resolution, choice divergence, and seed determinism."""

from __future__ import annotations

import json
import time
import unittest

from tests.acceptance.harness import MethuselahTestCase, extract_balances


class TestSituationsAndDeterminism(MethuselahTestCase):
    """Covers Tests #1, #2, and #6 under 'Tests that matter'."""

    def test_patient_margin_resolves_autonomously_after_12_weeks_with_findable_traces(self) -> None:
        save = self.new_game(seed=42)
        self.assert_ok(self.cli(save, "wait", "12w", "--through"))

        # Check traces at Berth 14 and Port Office (wait until port-office is open if needed).
        self.assert_ok(self.cli(save, "move", "berth-14"))
        look_berth = self.assert_ok(self.cli(save, "look"))
        berth_traces = json.dumps(look_berth)
        self.assertIn("trace-margin-departed", berth_traces)

        # Ensure port-office is open (08:00-18:00); at 06:50 + 12w it's 06:50, so wait 2h -> 08:50.
        self.assert_ok(self.cli(save, "wait", "2h", "--through"))
        self.assert_ok(self.cli(save, "move", "port-office"))
        look_port = self.assert_ok(self.cli(save, "look"))
        port_traces = json.dumps(look_port)
        self.assertTrue(
            "trace-margin-returned" in port_traces or "trace-margin-overdue" in port_traces,
            f"Expected return or overdue trace at port-office after 12w: {look_port}",
        )

        # Public brief and history also expose the resolution traces without leaking secrets.
        brief_res = self.cli(save, "brief")
        brief_data = self.assert_ok(brief_res)
        self.assert_no_hidden_leaks(brief_res, context="12w autonomous brief")
        self.assertTrue(
            "trace-margin-returned" in json.dumps(brief_data)
            or "trace-margin-overdue" in json.dumps(brief_data)
        )
        self.assertIs(self.assert_ok(self.cli(save, "check"))["ok"], True)

    def test_seed_decides_whether_unrepaired_ship_returns_or_is_lost(self) -> None:
        outcomes: set[str] = set()
        for seed in range(1, 25):
            save = self.new_game(seed=seed, save_name=f"seed-var-{seed}.db")
            self.assert_ok(self.cli(save, "wait", "12w", "--through"))
            st = self.assert_ok(self.cli(save, "brief", storyteller=True))
            outcome = st["storyteller_only"]["ships"]["patient-margin"]["outcome"]
            if outcome:
                outcomes.add(outcome)
            if len(outcomes) >= 2:
                break
        self.assertGreaterEqual(
            len(outcomes),
            2,
            f"Expected seed to vary unrepaired Patient Margin outcome across seeds 1..24; saw only {outcomes}",
        )

    def test_different_player_choices_produce_different_outcomes_from_same_seed(self) -> None:
        seed = 42
        # Branch A: do nothing for 12 weeks.
        save_a = self.new_game(seed=seed, save_name="branch-a.db")
        self.assert_ok(self.cli(save_a, "wait", "12w", "--through"))
        snap_a = self.snapshot_world(save_a)

        # Branch B: investigate, fund and sign the 1,900 seal loan, then wait 12 weeks.
        save_b = self.new_game(seed=seed, save_name="branch-b.db")
        self.assert_ok(self.cli(save_b, "move", "old-company-decks"))
        self.assert_ok(self.cli(save_b, "talk", "dov-amadi", "--topic", "door seal"))
        self.assert_ok(self.cli(save_b, "move", "docks-counter"))
        self.execute_authoritative(save_b, "contract", "offer", "margin-seal-loan")
        self.assert_ok(self.cli(save_b, "wait", "4h"))
        self.assert_ok(self.cli(save_b, "move", "berth-14"))
        self.assert_ok(self.cli(save_b, "talk", "teo", "--topic", "readings confirm"))
        self.execute_authoritative(save_b, "tell", "oyelaran", "--fact", "seal-leak-hidden")
        self.assert_ok(self.cli(save_b, "contract", "sign", "margin-seal-loan", "--by", "oyelaran"))
        self.assert_ok(self.cli(save_b, "wait", "12w", "--through"))
        snap_b = self.snapshot_world(save_b)

        self.assertNotEqual(snap_a, snap_b, "Different player choices from same seed produced identical worlds")
        self.assertNotEqual(
            extract_balances(snap_a["ledger"]),
            extract_balances(snap_b["ledger"]),
            "Expected financial balances to diverge between inaction and seal-loan intervention",
        )
        self.assertIn("trace-margin-repaired", json.dumps(snap_b["brief_public"]))
        self.assertNotIn("trace-margin-repaired", json.dumps(snap_a["brief_public"]))
        self.assertIs(snap_a["check"]["ok"], True)
        self.assertIs(snap_b["check"]["ok"], True)

    def test_same_seed_and_same_actions_give_identical_world(self) -> None:
        def run_script(save_name: str) -> dict:
            save = self.new_game(seed=31415, save_name=save_name)
            self.assert_ok(self.cli(save, "talk", "wanjiru-lindqvist", "--topic", "tab"))
            self.execute_authoritative(save, "pay", "wanjiru-lindqvist", "6", "--for", "noodles")
            self.execute_authoritative(save, "promise", "add", "--to", "tunde-bhatt", "--text", "Meet at berth")
            self.execute_authoritative(save, "heir", "name", "wanjiru-lindqvist")
            self.assert_ok(self.cli(save, "move", "berth-14"))
            self.assert_ok(self.cli(save, "wait", "12w", "--through"))
            return self.snapshot_world(save)

        snap_1 = run_script("det-1.db")
        time.sleep(0.05)  # Ensure different wall-clock timestamps do not affect test-clock determinism.
        snap_2 = run_script("det-2.db")
        self.assertEqual(snap_1, snap_2)


if __name__ == "__main__":
    unittest.main()
