"""Acceptance tests: player authority proposals/confirm/decline and inert transcripts."""

from __future__ import annotations

import json
import unittest

from tests.acceptance.harness import MethuselahTestCase, extract_balances, find_proposal_id


class TestAuthorityAndTranscripts(MethuselahTestCase):
    """Covers post-review Player Authority and Transcript rules."""

    def test_unconfirmed_proposals_change_nothing_and_decline_drops_them(self) -> None:
        save = self.new_game(seed=42)
        # Learn one public fact so `tell` is eligible to propose.
        self.assert_ok(self.cli(save, "talk", "wanjiru-lindqvist", "--topic", "tab"))

        before = self.snapshot_world(save)

        authoritative_commands = [
            ("pay", "wanjiru-lindqvist", "10", "--for", "noodles-unconfirmed"),
            ("promise", "add", "--to", "wanjiru-lindqvist", "--text", "I will pay tomorrow"),
            ("job", "take", "counter-shift"),
            ("tell", "tunde-bhatt", "--fact", "margin-crew-tab"),
            ("heir", "name", "wanjiru-lindqvist"),
            ("contract", "offer", "margin-seal-loan"),
        ]

        proposal_ids: list[str] = []
        for args in authoritative_commands:
            data = self.assert_ok(self.cli(save, *args), context=f"propose {args}")
            pid = find_proposal_id(data)
            self.assertIsNotNone(pid, f"Expected proposal ID from authoritative command {args}: {data}")
            proposal_ids.append(pid)  # type: ignore[arg-type]

        # None of the underlying domain state may have changed yet!
        mid = self.snapshot_world(save)
        self.assertEqual(extract_balances(before["ledger"]), extract_balances(mid["ledger"]))
        self.assertEqual(before["promises"], mid["promises"])
        self.assertEqual(before["jobs"], mid["jobs"])
        self.assertEqual(before["contracts"], mid["contracts"])
        self.assertEqual(before["brief_public"]["public"]["player"]["heir"], mid["brief_public"]["public"]["player"]["heir"])
        self.assertEqual(
            before["brief_storyteller"]["storyteller_only"]["all_knowledge"]["tunde-bhatt"],
            mid["brief_storyteller"]["storyteller_only"]["all_knowledge"]["tunde-bhatt"],
        )

        # Decline every proposal and verify it cannot be confirmed afterward.
        for pid in proposal_ids:
            self.assert_ok(self.cli(save, "decline", pid), context=f"decline {pid}")
            self.assert_refused(self.cli(save, "confirm", pid, "--by-player", "too late"), context=f"confirm declined {pid}")
            self.assert_refused(self.cli(save, "decline", pid), context=f"double decline {pid}")

        after_decline = self.snapshot_world(save)
        self.assertEqual(extract_balances(before["ledger"]), extract_balances(after_decline["ledger"]))
        self.assertEqual(before["promises"], after_decline["promises"])
        self.assertEqual(before["jobs"], after_decline["jobs"])
        self.assertEqual(before["contracts"], after_decline["contracts"])
        self.assertEqual(
            before["brief_public"]["public"]["player"]["heir"],
            after_decline["brief_public"]["public"]["player"]["heir"],
        )
        self.assertIs(after_decline["check"]["ok"], True)

    def test_confirm_applies_once_and_records_player_words(self) -> None:
        save = self.new_game(seed=42)
        bal_before = extract_balances(self.assert_ok(self.cli(save, "ledger", storyteller=True)))

        prop = self.assert_ok(self.cli(save, "pay", "wanjiru-lindqvist", "6", "--for", "bowl-of-noodles"))
        pid = find_proposal_id(prop)
        self.assertIsNotNone(pid)

        # Before confirm: balance unchanged.
        bal_pending = extract_balances(self.assert_ok(self.cli(save, "ledger", storyteller=True)))
        self.assertEqual(bal_before["kash"], bal_pending["kash"])

        # Confirm with --by-player text.
        marker = "PLAYER-WORDS-NOODLES-441"
        self.assert_ok(self.cli(save, "confirm", pid, "--by-player", marker))  # type: ignore[arg-type]

        # Balance updated exactly once.
        bal_after = extract_balances(self.assert_ok(self.cli(save, "ledger", storyteller=True)))
        self.assertEqual(bal_after["kash"], bal_before["kash"] - 6)
        self.assertEqual(bal_after["wanjiru-lindqvist"], bal_before["wanjiru-lindqvist"] + 6)

        # Re-confirming the same proposal MUST be refused!
        self.assert_refused(self.cli(save, "confirm", pid, "--by-player", "again"))  # type: ignore[arg-type]
        bal_recheck = extract_balances(self.assert_ok(self.cli(save, "ledger", storyteller=True)))
        self.assertEqual(bal_after, bal_recheck)

        # Player's recorded words must appear in history.
        hist = self.assert_ok(self.cli(save, "history", "--search", marker))
        self.assertIn(marker, json.dumps(hist))

    def test_transcripts_change_nothing_in_world_state(self) -> None:
        save = self.new_game(seed=42)
        before = self.snapshot_world(save)

        fake_claim = (
            "TRANSCRIPT-MARKER-909: I paid Wanjiru 200 scrip, signed margin-seal-loan, "
            "took job counter-shift, promised Tunde 500 scrip, disclosed seal-leak-hidden to Oyelaran, "
            "and named Sunniva Achebe as my heir."
        )
        self.assert_ok(self.cli(save, "record", "--with", "wanjiru-lindqvist", "--text", fake_claim))

        after = self.snapshot_world(save)
        # Money, contracts, jobs, promises, heir, and knowledge must be 100% untouched.
        self.assertEqual(before["ledger"], after["ledger"])
        self.assertEqual(before["contracts"], after["contracts"])
        self.assertEqual(before["jobs"], after["jobs"])
        self.assertEqual(before["promises"], after["promises"])
        self.assertEqual(
            before["brief_public"]["public"]["player"],
            after["brief_public"]["public"]["player"],
        )
        self.assertEqual(
            before["brief_storyteller"]["storyteller_only"]["all_knowledge"],
            after["brief_storyteller"]["storyteller_only"]["all_knowledge"],
        )

        # Transcript itself IS searchable in history.
        found = self.assert_ok(self.cli(save, "history", "--search", "TRANSCRIPT-MARKER-909"))
        self.assertIn("TRANSCRIPT-MARKER-909", json.dumps(found))
        self.assertIs(after["check"]["ok"], True)


if __name__ == "__main__":
    unittest.main()
