"""Fixed-seed random-play soak test for the Methuselah suite (Twelfth additions Part 4).

Runs a deterministic ~20-second fixed set of seeds (default, recast, and sealed) through
`tools/soak.py`, checking both the engine's `check` and the independent SQLite-direct
Part 3 invariants after every step. On failure, reports the seed and shortest CLI repro.
"""

from __future__ import annotations

import shutil
import unittest

from tools.soak import (
    CONTENT_DIR,
    check_db_invariants,
    format_cli_repro,
    get_soak_scratch,
    run_cli_inproc,
    run_soak_suite,
)

# Diverse fixed seeds covering natural ship loss, recast worlds, sealed saves, deaths, heirs,
# shifts, berths, appointments, promises, and loans.
FIXED_SOAK_SEEDS = [1, 3, 7, 19, 22, 42, 80, 1060]


class TestFixedSeedSoak(unittest.TestCase):
    """Short (~20s) fixed-seed soak suite using independent DB invariants and engine `check`."""

    def test_independent_db_invariants_clean_on_fresh_saves(self) -> None:
        scratch = get_soak_scratch("fresh")
        try:
            for name, extra in (
                ("default.db", []),
                ("recast.db", ["--recast"]),
                ("sealed.db", ["--sealed"]),
            ):
                save = scratch / name
                rc, out = run_cli_inproc(
                    save,
                    [
                        "new",
                        "--force",
                        "--seed",
                        "1",
                        "--player",
                        "Kash",
                        "--clock",
                        "test",
                        "--content",
                        str(CONTENT_DIR),
                        *extra,
                    ],
                )
                self.assertEqual(rc, 0, f"new failed for {name}: {out}")
                vs = check_db_invariants(save)
                self.assertEqual(vs, [], f"Fresh save {name} violated independent invariants: {vs}")
        finally:
            shutil.rmtree(scratch, ignore_errors=True)

    def test_fixed_seed_random_play_invariants(self) -> None:
        summary = run_soak_suite(
            FIXED_SOAK_SEEDS,
            steps=50,
            workers=4,
            recast_rate=0.30,
            sealed_rate=0.10,
            keep_going=False,
            do_shrink=True,
        )
        faults = summary["distinct_faults"]
        if faults:
            lines = [
                f"Soak suite found {len(faults)} distinct fault(s) across {summary['seeds_run']} seeds "
                f"({summary['total_steps']} steps in {summary['elapsed_seconds']}s):"
            ]
            for item in faults:
                label = item.get("bucket") or item["code"]
                lines.append(
                    f"\n[{label}] seed={item['seed']} recast={item['recast']} sealed={item['sealed']} "
                    f"hits={item['count']} cmds={item['repro_len']}\n  detail: {item['detail']}"
                )
                for cmd_line in format_cli_repro(item["repro_cmds"]).splitlines():
                    lines.append(f"  $ {cmd_line}")
            self.fail("\n".join(lines))


if __name__ == "__main__":
    unittest.main()
