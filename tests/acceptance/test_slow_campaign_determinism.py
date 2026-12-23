"""Slow acceptance suite (shard 4): 500+ action determinism and mid-campaign rebuild-and-continue."""

from __future__ import annotations

import concurrent.futures
import unittest

from tests.acceptance.harness import MethuselahTestCase, find_proposal_id


class TestSlowCampaignDeterminism(MethuselahTestCase):
    """Covers Test #6 at 500+ action scale + mid-campaign rebuild-and-continue equivalence."""

    def _run_500_action_script(self, save_name: str, *, rebuild_at_midpoint: bool) -> dict:
        save = self.new_game(seed=777, save_name=save_name)
        count = 0

        self.assert_ok(self.cli(save, "talk", "wanjiru-lindqvist", "--topic", "tab"))
        self.execute_authoritative(save, "job", "take", "counter-shift")
        count += 3

        for i in range(100):
            if rebuild_at_midpoint and i == 50:
                self.assert_ok(self.cli(save, "rebuild"))
            self.assert_ok(self.cli(save, "move", "berth-14"))
            self.assert_ok(self.cli(save, "move", "docks-counter"))
            self.assert_ok(self.cli(save, "record", "--with", "wanjiru-lindqvist", "--text", f"Det step {i}"))
            if i < 40:
                prop = self.assert_ok(self.cli(save, "pay", "wanjiru-lindqvist", "2", "--for", f"det-pay-{i}"))
                pid = find_proposal_id(prop)
                if pid:
                    self.assert_ok(self.cli(save, "confirm", pid, "--by-player", f"ok {i}"))
            else:
                self.assert_ok(self.cli(save, "look"))
                self.assert_ok(self.cli(save, "people"))
            # Round trip berth-14 <-> docks-counter takes 16m; wait 1424m so every day stays at 06:50 (counter open).
            self.assert_ok(self.cli(save, "wait", "1424m", "--through"))
            count += 6

        self.assertGreaterEqual(count, 500)
        snap = self.snapshot_world(save)
        self.assertIs(snap["check"]["ok"], True)
        return snap

    def test_500_action_determinism_and_mid_campaign_rebuild_continue(self) -> None:
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            f_live = pool.submit(self._run_500_action_script, "det-500-live.db", rebuild_at_midpoint=False)
            f_rebuilt = pool.submit(self._run_500_action_script, "det-500-rebuilt.db", rebuild_at_midpoint=True)
            snap_live = f_live.result()
            snap_rebuilt = f_rebuilt.result()
        self.assertEqual(
            snap_live,
            snap_rebuilt,
            "500+ action campaign diverged between identical seed runs (with midpoint rebuild-and-continue)!",
        )


if __name__ == "__main__":
    unittest.main()
