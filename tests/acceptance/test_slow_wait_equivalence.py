"""Slow acceptance suite (shard 1): wait 12w in one step vs 84 daily waits and mixed steps."""

from __future__ import annotations

import unittest
from typing import Any

from tests.acceptance.harness import MethuselahTestCase


def _strip_log_seq(obj: Any) -> Any:
    """Compare derived world state without coupling to raw event-log sequence numbers."""
    if isinstance(obj, dict):
        return {
            k: _strip_log_seq(v)
            for k, v in obj.items()
            if k not in {"seq", "event_seq", "event_count", "created_event_seq"}
        }
    if isinstance(obj, list):
        return [_strip_log_seq(item) for item in obj]
    return obj


def _world_state_projection(snap: dict[str, Any]) -> dict[str, Any]:
    """Extract comparable derived world state across different wait granularities."""
    return _strip_log_seq(
        {
            "look": snap["look"],
            "people": snap["people"],
            "ledger": snap["ledger"],
            "history": snap["history"],
            "brief_public": snap["brief_public"],
            "brief_storyteller": snap["brief_storyteller"],
            "promises": snap["promises"],
            "jobs": snap["jobs"],
            "contracts": snap["contracts"],
        }
    )


class TestSlowWaitEquivalence(MethuselahTestCase):
    """Verifies ordered event queue equivalence: 12w single wait == 84 x 1d waits == mixed steps."""

    def test_wait_12w_single_step_equals_84_daily_waits(self) -> None:
        seed = 42
        save_single = self.new_game(seed=seed, save_name="wait-12w-single.db")
        save_daily = self.new_game(seed=seed, save_name="wait-84x1d.db")

        self.assert_ok(self.cli(save_single, "wait", "12w", "--through"), context="single wait 12w")

        for day in range(84):
            self.assert_ok(self.cli(save_daily, "wait", "1d", "--through"), context=f"daily wait day {day + 1}/84")

        snap_single = self.snapshot_world(save_single)
        snap_daily = self.snapshot_world(save_daily)
        self.assertEqual(
            _world_state_projection(snap_single),
            _world_state_projection(snap_daily),
            "World state after single `wait 12w` diverged from 84 sequential `wait 1d` commands!",
        )
        self.assertIs(snap_single["check"]["ok"], True)
        self.assertIs(snap_daily["check"]["ok"], True)

    def test_wait_12w_single_step_equals_mixed_granular_steps(self) -> None:
        seed = 17
        save_single = self.new_game(seed=seed, save_name="wait-mixed-single.db")
        save_mixed = self.new_game(seed=seed, save_name="wait-mixed-steps.db")

        self.assert_ok(self.cli(save_single, "wait", "12w", "--through"))

        # Exact sum: 6h + 18h (=1d) + 2d (=3d) + 4d (=1w) + 11 * 1w (=12w).
        steps = ["6h", "18h", "2d", "4d"] + ["1w"] * 11
        for idx, dur in enumerate(steps):
            self.assert_ok(self.cli(save_mixed, "wait", dur, "--through"), context=f"mixed step {idx} ({dur})")

        snap_single = self.snapshot_world(save_single)
        snap_mixed = self.snapshot_world(save_mixed)
        self.assertEqual(
            _world_state_projection(snap_single),
            _world_state_projection(snap_mixed),
            "World state after single `wait 12w` diverged from mixed-step waits totaling 12w!",
        )
        self.assertIs(snap_single["check"]["ok"], True)
        self.assertIs(snap_mixed["check"]["ok"], True)


if __name__ == "__main__":
    unittest.main()
