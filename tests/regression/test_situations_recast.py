"""Regression tests for Finding #14 (recast stories keeping original names, mismatched places, fallback)."""

from __future__ import annotations

import json
import unittest

from methuselah.situations import bind_situation_roles
from tests.regression.helpers import (
    CONTENT_DIR,
    RegressionTestCase,
    bootstrap_from_content,
    open_engine_db,
)


class TestSituationsRecastRegressions(RegressionTestCase):
    """Finding #14 (HIGH) from docs/reviews/2026-12-23-engine-foundation.md."""

    def test_finding_14_unmet_role_requirements_must_be_rejected_instead_of_falling_back(self) -> None:
        """Finding #14 (HIGH): Role binding must reject unmet requirements rather than silently falling back."""
        conn, log = open_engine_db(":memory:")
        try:
            bootstrap_from_content(conn, log, content_dir=CONTENT_DIR, seed=42, instantiate_situations=False)
            impossible_template = {
                "id": "impossible-recast-test",
                "summary": "Test unmet role requirement.",
                "roles": [
                    {
                        "role": "specialist",
                        "type": "person",
                        "requires": {"skills": ["nonexistent-quantum-surgery-skill"]},
                    }
                ],
                "ways_in": ["a", "b", "c"],
            }
            with self.assertRaises(
                ValueError,
                msg="bind_situation_roles silently fell back to an unqualified person when requirements were unmet!",
            ):
                bind_situation_roles(
                    conn,
                    impossible_template,
                    seed=42,
                    situation_id="impossible-recast-test",
                    recast=True,
                )
        finally:
            conn.close()

    def test_finding_14_recast_binds_ship_berth_consistently_and_renders_facts_without_original_names(self) -> None:
        """Finding #14 (HIGH): Recasting leaking-cargo-seal must align $ship/$berth and not keep original names in facts."""
        conn, log = open_engine_db(":memory:")
        try:
            bundle = bootstrap_from_content(conn, log, content_dir=CONTENT_DIR, seed=99, instantiate_situations=False)
            template = next(s for s in bundle["situations"] if s["id"] == "leaking-cargo-seal")

            # Search for a seed where recast picks a different independent ship than patient-margin.
            found_recast = False
            for seed in range(1, 30):
                bindings = bind_situation_roles(
                    conn,
                    template,
                    seed=seed,
                    situation_id="leaking-cargo-seal",
                    recast=True,
                )
                ship_id = bindings["ship"]["id"]
                berth_id = bindings["berth"]["id"]
                ship_row = conn.execute("SELECT name, berth_place_id FROM ships WHERE id = ?", (ship_id,)).fetchone()
                self.assertEqual(
                    berth_id,
                    ship_row["berth_place_id"],
                    f"Recast bound $ship={ship_id} (berth={ship_row['berth_place_id']}) with mismatched $berth={berth_id}!",
                )
                if ship_id != "patient-margin":
                    found_recast = True
                    # Fact bound to $leak_fact must not still hardcode 'Patient Margin' when recast to another ship!
                    leak_fact_id = bindings["leak_fact"]["id"]
                    fact_row = conn.execute("SELECT summary FROM facts WHERE id = ?", (leak_fact_id,)).fetchone()
                    self.assertNotIn(
                        "Patient Margin",
                        fact_row["summary"],
                        f"Recast to {ship_row['name']} kept original 'Patient Margin' in bound leak fact: {fact_row['summary']}",
                    )
                    break

            self.assertTrue(found_recast, "Expected at least one seed in 1..29 to recast to a ship other than patient-margin")
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
