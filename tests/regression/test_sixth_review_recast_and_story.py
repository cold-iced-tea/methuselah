"""Sixth review regression tests: recast story/willingness breaks and opening-job questline soft-lock."""

from __future__ import annotations

import json
import sqlite3
import unittest

from tests.regression.third_review import CONTENT, ReviewCase


class TestSixthReviewRecastAndStory(ReviewCase):
    """Confirmed faults 1, 4, and 6 from docs/reviews/2026-12-23-sixth-review.md."""

    # ---------- Finding 1 (HIGH): Recast willing_when still requires retired default facts & uncast IDs ----------

    def test_01_recast_willing_when_must_not_reference_retired_facts_or_uncast_roles(self) -> None:
        """Finding 1 (HIGH): On --recast, facts_retired deletes default facts, but recast claims still gate on them."""
        self.start(seed=11, recast=True)
        with sqlite3.connect(str(self.save)) as conn:
            conn.row_factory = sqlite3.Row
            retired: set[str] = set()
            for r in conn.execute("SELECT payload_json FROM events WHERE event_type = 'facts_retired'").fetchall():
                retired.update(json.loads(r["payload_json"]).get("fact_ids", []))
            self.assertTrue(retired, "Expected --recast seed 11 to emit facts_retired")

            broken_retired: list[tuple[str, str, list[str]]] = []
            for r in conn.execute(
                "SELECT person_id, fact_id, willing_when_json FROM knowledge_claims "
                "WHERE fact_id LIKE 'altered-death-record-%' OR fact_id LIKE 'leaking-cargo-seal-%' "
                "OR fact_id LIKE 'drifting-claim-sale-%'"
            ).fetchall():
                w = str(r["willing_when_json"] or "")
                hits = [rf for rf in sorted(retired) if rf in w]
                if hits:
                    broken_retired.append((str(r["person_id"]), str(r["fact_id"]), hits))

        self.assertEqual(
            broken_retired,
            [],
            f"Recast knowledge_claims still gate disclosure on retired (deleted) default facts: {broken_retired}",
        )

    # ---------- Finding 4 (HIGH): Opening job drains Wanjiru below her 1,700 repair-loan share ----------

    def test_04_working_wanjirus_opening_shift_must_not_block_offer_repair_loan(self) -> None:
        """Finding 4 (HIGH): Taking Wanjiru's opening counter-shift must not break offer-repair-loan with Insufficient funds."""
        self.start(seed=101)
        # Work Wanjiru's opening counter shift (+38 scrip -> Kash has 250 >= 200, Wanjiru drops 1700 -> 1662)
        self.do("job", "take", "counter-shift")
        self.wait("4h")
        self.assertGreaterEqual(self.ok("status")["player"]["money"], 200)

        # Follow normal investigation path to unlock offer-repair-loan
        self.ok("talk", "wanjiru-lindqvist", "--topic", "dov")
        self.ok("move", "berth-14")
        self.wait("190m")  # past 14:00 for hull inspection
        self.do("act", "inspect-hull-patient-margin")
        self.ok("move", "wanjiru-counter")
        self.ok("move", "old-company-decks-3")
        self.ok("talk", "dov-amadi", "--topic", "door seal leak")
        self.ok("move", "wanjiru-counter")
        self.ok("move", "docks-concourse")
        self.ok("move", "repair-yard")
        self.ok("talk", "petra-solis", "--topic", "quote repair seal")
        self.ok("move", "docks-concourse")
        self.ok("move", "wanjiru-counter")

        prop = self.propose("act", "offer-repair-loan")
        res = self.confirm(prop)
        self.assertEqual(
            res.returncode,
            0,
            f"offer-repair-loan failed after working Wanjiru's opening shift (Kash has >=200 scrip): {res.reason}",
        )

    # ---------- Finding 6 (HIGH): Recast NPCs still speak hardcoded default-cast topics with dangling reveals ----------

    def test_06_recast_dialogue_must_not_speak_contradictory_default_cast_plot(self) -> None:
        """Finding 6 (HIGH): When leaking-cargo-seal is recast to Iron Lantern + Chidi, uncast Wanjiru must not claim the 640-scrip tab."""
        self.start(seed=11, recast=True)
        with sqlite3.connect(str(self.save)) as conn:
            bindings = json.loads(
                conn.execute("SELECT bindings_json FROM situations WHERE id = 'leaking-cargo-seal'").fetchone()[0]
            )
        self.assertNotEqual(bindings["ship"]["id"], "patient-margin")
        self.assertNotEqual(bindings["creditor"]["id"], "wanjiru-lindqvist")

        talk = self.ok("talk", "wanjiru-lindqvist", "--topic", "tab")
        spoken = " ".join(str(t.get("says", "")) for t in talk.get("topics") or [])
        self.assertNotIn(
            "640",
            spoken,
            f"Uncast Wanjiru still claimed the retired 640-scrip Patient Margin tab on a recast world: {spoken!r}",
        )


if __name__ == "__main__":
    unittest.main()
