"""Sixth review regression tests: sealed-save oracles ([[person:]] injection, remote heir) and post-death history/ledger."""

from __future__ import annotations

import json
import unittest

from tests.regression.third_review import CONTENT, ReviewCase


class TestSixthReviewSealedAndHistory(ReviewCase):
    """Confirmed faults 3 and 8 from docs/reviews/2026-12-23-sixth-review.md."""

    def start_sealed(self, seed: int) -> None:
        self.save = self.make_save_path()
        self.ok("new", "--seed", str(seed), "--content", str(CONTENT), "--clock", "test", "--player", "Kash", "--sealed")

    # ---------- Finding 3a (HIGH): [[person:<id>]] token injection oracle in player-authored text ----------

    def test_03a_player_authored_text_must_not_expand_injected_person_ref_tokens(self) -> None:
        """Finding 3a (HIGH): Typing [[person:<id>]] in talk/record/promise must not map hidden IDs to live opaque refs."""
        self.start_sealed(seed=6049)
        ref0 = self.ok("people")["people"][0]["ref"]
        probe = "check [[person:mirembe-castellanos]] vs [[person:does-not-exist]]"
        talk = self.ok("talk", ref0, "--topic", probe)
        echoed = str(talk.get("topic") or "")
        self.assertNotRegex(
            echoed,
            r"\bperson-\d+\b",
            f"Injected [[person:mirembe-castellanos]] was expanded into a live opaque ref in topic echo: {echoed!r}",
        )

    # ---------- Finding 3b (HIGH): Remote `heir name` oracle leaks absent unmet resident's ref and role ----------

    def test_03b_sealed_remote_heir_name_must_not_resolve_absent_unmet_resident_or_leak_role(self) -> None:
        """Finding 3b (HIGH): From wanjiru-counter having met nobody, `heir name kofi-venkataraman` must not reveal his ref or Council role."""
        self.start_sealed(seed=1)
        res = self.call("heir", "name", "kofi-venkataraman")
        self.assertEqual(
            res.returncode,
            2,
            f"Remote `heir name` resolved an absent unmet resident on a sealed save: {res.data}",
        )

    # ---------- Finding 8 (MEDIUM): Post-death history & ledger attribution, dead-Kash masking, and unvisited-room traces ----------

    def test_08a_heir_history_and_ledger_must_not_misattribute_heir_named_or_mask_dead_kash(self) -> None:
        """Finding 8a (MEDIUM): After Kash dies, Amara's history/ledger must not mask dead Kash as person-N or say 'You named amara ndiaye'."""
        self.start_sealed(seed=303)
        ref0 = self.ok("people")["people"][0]["ref"]
        self.do("heir", "name", ref0)
        self.do("attempt", "--text", "dock accident", "--acts", json.dumps([{"act": "die", "hazard": "vacuum"}]))
        self.wait("12d")

        ledger = self.ok("ledger")
        estate_entries = [e for e in ledger.get("entries", []) if e.get("type") == "estate_hold"]
        self.assertTrue(estate_entries)
        line_accounts = [ln.get("account", "") for ln in estate_entries[0].get("lines", [])]
        for acc in line_accounts:
            self.assertNotRegex(
                acc,
                r"^person-\d+$",
                f"Dead predecessor Kash was masked as opaque ref {acc!r} inside estate_hold ledger line: {estate_entries[0]}",
            )

        hist_text = self.call("history", "--limit", "50", json_mode=False).stdout
        self.assertNotIn(
            "You named amara ndiaye as your heir",
            hist_text,
            f"After heir switch to Amara, history misattributed Kash's heir_named event to 'You':\n{hist_text}",
        )

    def test_08b_sealed_history_must_not_report_unvisited_room_npc_trace_as_noticed(self) -> None:
        """Finding 8b (MEDIUM): History must not report an after-hours trace at Civic Registry as 'You noticed' when viewer never visited."""
        self.start_sealed(seed=303)
        ref0 = self.ok("people")["people"][0]["ref"]
        self.do("heir", "name", ref0)
        self.wait("40d")
        self.do("attempt", "--text", "dock accident", "--acts", json.dumps([{"act": "die", "hazard": "vacuum"}]))

        hist_text = self.call("history", "--limit", "50", json_mode=False).stdout
        self.assertNotIn(
            "pulled the twelve-year-old archived death-record ledger after hours",
            hist_text,
            f"History leaked an unvisited-room after-hours NPC trace at Civic Registry:\n{hist_text}",
        )


if __name__ == "__main__":
    unittest.main()
