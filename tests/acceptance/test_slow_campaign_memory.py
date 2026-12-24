"""Slow acceptance suite (shard 3): early facts, promises, and records retrievable after 500+ actions."""

from __future__ import annotations

import json
import unittest

from tests.acceptance.harness import MethuselahTestCase, find_proposal_id


class TestSlowCampaignMemory(MethuselahTestCase):
    """Covers Test #4: early facts and promises retrievable by brief/history/why after 500+ actions."""

    def test_early_facts_promises_and_records_retrievable_after_500_plus_actions(self) -> None:
        save = self.new_game(seed=602, save_name="campaign-500-memory.db")

        # --- Early planted state (actions 1..15) ---
        self.assert_ok(self.cli(save, "talk", "wanjiru-lindqvist", "--topic", "tab"))
        self.execute_authoritative(save, "pay", "wanjiru-lindqvist", "6", "--for", "EARLY-PAYMENT-ANCHOR-703")
        self.execute_authoritative(
            save,
            "promise",
            "add",
            "--to",
            "wanjiru-lindqvist",
            "--text",
            "EARLY-OPEN-PROMISE-ANCHOR-701",
        )
        self.execute_authoritative(
            save,
            "promise",
            "add",
            "--to",
            "tunde-bhatt",
            "--text",
            "EARLY-KEPT-PROMISE-ANCHOR-702",
        )
        promises = self.assert_ok(self.cli(save, "promise", "list"))["promises"]
        kept_id = next(p["id"] for p in promises if "EARLY-KEPT-PROMISE-ANCHOR-702" in p["text"])
        self.assert_ok(self.cli(save, "promise", "keep", kept_id))

        # Meet Sunniva Achebe at the clinic before naming her heir so her identity is known to the viewer.
        self.assert_ok(self.cli(save, "move", "old-company-decks"))
        self.assert_ok(self.cli(save, "move", "rings-clinic"))
        self.assert_ok(self.cli(save, "talk", "sunniva-achebe", "--topic", "hello"))
        self.assert_ok(self.cli(save, "move", "old-company-decks"))
        self.assert_ok(self.cli(save, "move", "docks-counter"))

        self.execute_authoritative(save, "heir", "name", "sunniva-achebe")
        self.assert_ok(
            self.cli(save, "record", "--with", "wanjiru-lindqvist", "--text", "EARLY-TRANSCRIPT-ANCHOR-704")
        )

        # Learn seal-leak-hidden from Teo at Berth 14 (without touching Dov, so dov-silence-clause stays unlearned!).
        self.assert_ok(self.cli(save, "wait", "4h"))
        self.assert_ok(self.cli(save, "move", "berth-14"))
        self.assert_ok(self.cli(save, "talk", "teo", "--topic", "readings gauge confirm"))
        self.assert_ok(self.cli(save, "move", "docks-counter"))

        # --- 500+ intervening actions ---
        # Round trip old-company-decks <-> docks-counter takes 24m; waiting 1416m keeps each cycle at the same morning hour.
        intervening = 0
        for step in range(102):
            self.assert_ok(self.cli(save, "move", "old-company-decks"))
            self.assert_ok(self.cli(save, "move", "docks-counter"))
            self.assert_ok(self.cli(save, "record", "--with", "wanjiru-lindqvist", "--text", f"Filler entry {step}"))
            self.assert_ok(self.cli(save, "wait", "1416m", "--through"))
            self.assert_ok(self.cli(save, "look"))
            intervening += 5

        self.assertGreaterEqual(intervening, 500)

        # --- Late retrieval checks after 500+ intervening actions ---
        brief_res = self.cli(save, "brief")
        brief_data = self.assert_ok(brief_res, context="late brief")
        brief_blob = json.dumps(brief_data)

        # Early open promise, early learned facts, and early named heir are all intact in brief!
        self.assertIn("EARLY-OPEN-PROMISE-ANCHOR-701", brief_blob)
        self.assertIn("margin-crew-tab", brief_blob)
        self.assertIn("seal-leak-hidden", brief_blob)
        self.assertEqual(brief_data["public"]["player"]["heir"], "sunniva-achebe")

        # Unlearned hidden fact (dov-silence-clause) STILL never leaks after 500+ actions!
        self.assert_no_hidden_leaks(
            brief_res,
            forbidden=("CANARY-SILENCE-993", "dov-silence-clause", "CANARY-DOCK-INSPECT-882"),
            context="late brief unlearned secrets",
        )

        # Early transcript, early payment memo, and both promises are retrievable via `history --search`!
        for anchor in (
            "EARLY-OPEN-PROMISE-ANCHOR-701",
            "EARLY-KEPT-PROMISE-ANCHOR-702",
            "EARLY-PAYMENT-ANCHOR-703",
            "EARLY-TRANSCRIPT-ANCHOR-704",
        ):
            h = self.assert_ok(self.cli(save, "history", "--search", anchor), context=f"history search {anchor}")
            self.assertIn(anchor, json.dumps(h), f"Early anchor {anchor} lost from history after 500+ actions!")

        # Early learned facts still traceable via `why`!
        why_tab = self.assert_ok(self.cli(save, "why", "margin-crew-tab"))
        self.assertIn("wanjiru-lindqvist", json.dumps(why_tab))
        why_leak = self.assert_ok(self.cli(save, "why", "seal-leak-hidden"))
        self.assertIn("teo", json.dumps(why_leak).lower())
        self.assertNotIn("dov", json.dumps(why_leak).lower())

        # Unlearned hidden fact still gives refusal in `why`.
        self.assert_refused(self.cli(save, "why", "dov-silence-clause"))

        self.assertIs(self.assert_ok(self.cli(save, "check"))["ok"], True)


if __name__ == "__main__":
    unittest.main()
