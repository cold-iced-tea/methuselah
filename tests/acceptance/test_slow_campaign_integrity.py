"""Slow acceptance suite (shard 2): 500+ scripted actions across sessions, rebuild, ledger, and epistemic audit."""

from __future__ import annotations

import unittest

from tests.acceptance.harness import MethuselahTestCase, extract_balances, find_proposal_id


class TestSlowCampaignIntegrity(MethuselahTestCase):
    """Covers Test #3: 500+ actions across sessions -> rebuild == live, balanced ledger, sourced knowledge."""

    def test_500_plus_actions_rebuild_ledger_and_knowledge_integrity(self) -> None:
        save = self.new_game(seed=501, save_name="campaign-500-integrity.db")
        b0 = extract_balances(self.assert_ledger_balanced(save, "start"))
        initial_sum = sum(b0.values())

        action_count = 0

        # Meet Tunde while he is present at the counter on Day 0 so later remote named
        # payment proposals to him satisfy Finding 5's prior-acquaintance payee policy.
        self.assert_ok(self.cli(save, "talk", "tunde-bhatt", "--topic", "hello"))
        action_count += 1

        # Run 520+ diverse CLI actions across fresh subprocess invocations.
        # Cycle: move <-> docks-counter / old-company-decks / berth-14, record, talk, pay+confirm, decline, promise, wait.
        for cycle in range(52):
            # 1-2: move out and back
            self.assert_ok(self.cli(save, "move", "berth-14"))
            self.assert_ok(self.cli(save, "move", "docks-counter"))
            action_count += 2

            # 3: record transcript
            self.assert_ok(self.cli(save, "record", "--with", "wanjiru-lindqvist", "--text", f"Session log cycle {cycle}"))
            action_count += 1

            # 4: talk to Wanjiru (if open) or look
            if cycle % 2 == 0:
                self.assert_ok(self.cli(save, "look"))
            else:
                self.assert_ok(self.cli(save, "people"))
            action_count += 1

            # 5-6: small confirmed payment while cash remains (days 0..5), else check status -> 2 CLI actions
            if cycle < 6:
                prop = self.assert_ok(self.cli(save, "pay", "wanjiru-lindqvist", "1", "--for", f"tea-cycle-{cycle}"))
                pid = find_proposal_id(prop)
                if pid:
                    self.assert_ok(self.cli(save, "confirm", pid, "--by-player", f"Tea {cycle}"))
                    action_count += 1
                action_count += 1
            else:
                self.assert_ok(self.cli(save, "status"))
                self.assert_ok(self.cli(save, "people"))
                action_count += 2

            # 7-8: proposed and declined action (must leave state clean)
            if cycle < 6:
                dprop = self.assert_ok(self.cli(save, "pay", "tunde-bhatt", "5", "--for", f"declined-{cycle}"))
            else:
                dprop = self.assert_ok(self.cli(save, "promise", "add", "--to", "wanjiru-lindqvist", "--text", f"declined-{cycle}"))
            dpid = find_proposal_id(dprop)
            if dpid:
                self.assert_ok(self.cli(save, "decline", dpid))
                action_count += 1
            action_count += 1

            # 9-10: wait 1424m (keeps daily cycle at 06:50 after 16m round trip) and check/brief periodically
            self.assert_ok(self.cli(save, "wait", "1424m", "--through"))
            if cycle in {15, 35}:
                self.assert_ok(self.cli(save, "rebuild"))
                self.assertIs(self.assert_ok(self.cli(save, "check"))["ok"], True)
            else:
                self.assert_ok(self.cli(save, "brief"))
            action_count += 2

        self.assertGreaterEqual(action_count, 500, f"Expected >= 500 actions, ran {action_count}")

        # Verify rebuild equals live state!
        snap_before = self.snapshot_world(save)
        self.assert_ok(self.cli(save, "rebuild"))
        snap_after = self.snapshot_world(save)
        self.assertEqual(snap_before, snap_after, "State after rebuild diverged from live state after 500+ actions!")

        # Verify ledger conservation and balance (accounting for real daily living costs & employer revenue)!
        ledger = self.assert_ledger_balanced(save, "post-500")
        balances = extract_balances(ledger)
        kash_liv = sum(-ln["delta"] for e in ledger["entries"] if e["type"] == "living_costs" for ln in e["lines"] if ln["account"] == "kash" and ln["delta"] < 0)
        wanj_rev = sum(ln["delta"] for e in ledger["entries"] if e["type"] == "employer_revenue" for ln in e["lines"] if ln["account"] == "wanjiru-lindqvist" and ln["delta"] > 0)
        self.assertEqual(sum(balances.values()), initial_sum)
        self.assertEqual(balances["kash"], b0["kash"] - 6 - kash_liv)
        self.assertEqual(balances["wanjiru-lindqvist"], b0["wanjiru-lindqvist"] + 6 + wanj_rev)

        # Verify NO person knows anything without a valid source!
        all_knowledge = snap_after["brief_storyteller"]["storyteller_only"]["all_knowledge"]
        for person_id, claims in all_knowledge.items():
            for claim in claims:
                self.assertTrue(
                    isinstance(claim.get("source"), str) and claim["source"].strip(),
                    f"Missing knowledge source for {person_id} after 500+ actions: {claim}",
                )
                self.assertIsNotNone(claim.get("time"))

        self.assertIs(snap_after["check"]["ok"], True)


if __name__ == "__main__":
    unittest.main()
