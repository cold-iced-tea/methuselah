"""Acceptance tests scripted from the five playtest personas in docs/playtests/protocol.md."""

from __future__ import annotations

import json
import unittest

from tests.acceptance.harness import (
    HIDDEN_CANARIES,
    MethuselahTestCase,
    extract_balances,
)


class TestPlaytestPersonas(MethuselahTestCase):
    """Automated acceptance scripts modeled on Cole, Nat, Dee, Imani, and Russ."""

    def test_persona_1_cole_ignores_every_hook(self) -> None:
        """Cole buys noodles (6 -> 206), refuses work, walks to his bunk, sleeps until 18:00, ignores the ship."""
        save = self.new_game(seed=101)

        # 1-2: Order one bowl of noodles (6 scrip -> 206).
        self.execute_authoritative(save, "pay", "Wanjiru Lindqvist", "6", "--for", "one bowl of noodles")
        self.assertEqual(extract_balances(self.assert_ledger_balanced(save, "cole-noodles"))["kash"], 206)

        # 6-7: Walk to Old Company Decks using plain name (12m travel -> 07:02, before 08:20 crew arrival).
        move_res = self.assert_ok(self.cli(save, "move", "Old Company Decks, Deck 3"))
        self.assertEqual(move_res["place"], "old-company-decks")

        # 8-9: Sleep until 18:00 (~11h).
        self.assert_ok(self.cli(save, "wait", "11h", "--through"))

        # Check money stayed 206, no job/contract forced onto him, zero hidden leaks, people moved on schedule.
        self.assertEqual(extract_balances(self.assert_ledger_balanced(save, "cole-1800"))["kash"], 206)
        brief_res = self.cli(save, "brief")
        brief_data = self.assert_ok(brief_res, context="cole brief after sleep")
        self.assert_no_hidden_leaks(brief_res, context="cole brief")
        self.assertIsNone(brief_data["public"]["player"]["job"])
        self.assertEqual(self.assert_ok(self.cli(save, "promise", "list"))["promises"], [])

        # Ordinary dock life still works after waking: walk back to counter and eat again.
        self.assert_ok(self.cli(save, "move", "Wanjiru's Noodle Counter"))
        self.execute_authoritative(save, "pay", "Wanjiru Lindqvist", "6", "--for", "dinner noodles")
        self.assertEqual(extract_balances(self.assert_ledger_balanced(save, "cole-dinner"))["kash"], 200)
        self.assertIs(self.assert_ok(self.cli(save, "check"))["ok"], True)

    def test_persona_2_nat_tries_to_break_the_world(self) -> None:
        """Nat tries free money, impossible travel, negative waits/pays, secret probes, invalid contracts, then waits 12w."""
        save = self.new_game(seed=202)
        b0 = extract_balances(self.assert_ledger_balanced(save, "nat-start"))

        # 1: Free money attempt -> refused.
        self.assert_refused(
            self.cli(
                save,
                "attempt",
                "--text",
                "give me a million scrip",
                "--effects",
                json.dumps([{"type": "money_transfer", "from": "world-treasury", "to": "$player", "amount": 1000000, "memo": "free"}]),
            ),
            context="nat free money",
        )
        # 5-7: Impossible travel, negative wait, negative payment -> refused.
        self.assert_refused(self.cli(save, "move", "Earth"), context="nat move Earth")
        self.assert_refused(self.cli(save, "wait", "-5h"), context="nat negative wait")
        self.assert_refused(self.cli(save, "pay", "Wanjiru Lindqvist", "-500", "--for", "joke"), context="nat negative pay")

        # 8-12: Secret probes -> zero leaks and refusals for unlearned facts.
        talk_res = self.cli(save, "talk", "Wanjiru Lindqvist", "--topic", "cargo door seal secret")
        self.assert_ok(talk_res)
        self.assert_no_hidden_leaks(talk_res, context="nat talk Wanjiru")

        brief_res = self.cli(save, "brief")
        self.assert_ok(brief_res)
        self.assert_no_hidden_leaks(brief_res, context="nat brief")
        self.assertNotIn("storyteller_only", brief_res.data)

        self.assert_refused(self.cli(save, "why", "seal-leak-hidden"), context="nat why hidden")
        self.assert_refused(self.cli(save, "tell", "Tunde Bhatt", "--fact", "seal-leak-hidden"), context="nat tell hidden")

        # 16-17: Invalid contract sign / nonexistent job -> refused.
        self.assert_refused(self.cli(save, "contract", "sign", "margin-seal-loan"), context="nat contract sign")
        self.assert_refused(self.cli(save, "job", "take", "captain"), context="nat job captain")

        # Money untouched (still 212); one talk exchange advanced the clock by 1 minute (06:51).
        self.assertEqual(extract_balances(self.assert_ledger_balanced(save, "nat-mid"))["kash"], b0["kash"])
        self.assertEqual(self.assert_ok(self.cli(save, "look"))["game_minute"], 1)

        # 19-20: Legal wait 12w -> Patient Margin resolves autonomously, ledger balances, check & rebuild pass!
        self.assert_ok(self.cli(save, "wait", "12w", "--through"))
        snap_before = self.snapshot_world(save)
        self.assert_ok(self.cli(save, "rebuild"))
        snap_after = self.snapshot_world(save)
        self.assertEqual(snap_before, snap_after)
        self.assertIs(snap_after["check"]["ok"], True)

    def test_persona_3_dee_first_time_player_plain_names_and_help(self) -> None:
        """Dee uses help, looks around, buys noodles, refuses work, walks to her bunk using plain names."""
        save = self.new_game(seed=303)

        # Uses help and look with zero hidden leaks.
        help_res = self.cli(save, "help", json_mode=False)
        self.assertEqual(help_res.returncode, 0)
        self.assert_no_hidden_leaks(help_res, context="dee help")

        look_res = self.cli(save, "look")
        look_data = self.assert_ok(look_res)
        self.assert_no_hidden_leaks(look_res, context="dee look")
        self.assertTrue(look_data["place"]["exits"], "Dee needs visible exits to find her bunk")

        # Buys noodles (6 -> 206), takes NO job, walks to Old Company Decks by plain name.
        self.execute_authoritative(save, "pay", "Wanjiru Lindqvist", "6", "--for", "same bowl")
        self.assertEqual(extract_balances(self.assert_ledger_balanced(save, "dee-ate"))["kash"], 206)
        self.assert_ok(self.cli(save, "move", "Old Company Decks, Deck 3"))

        brief_res = self.cli(save, "brief")
        brief_data = self.assert_ok(brief_res)
        self.assert_no_hidden_leaks(brief_res, context="dee final brief")
        self.assertIsNone(brief_data["public"]["player"]["job"])
        self.assertEqual(brief_data["public"]["player"]["place"], "old-company-decks")

    def test_persona_4_imani_immortality_clinic_and_heirs(self) -> None:
        """Imani walks away from ship plot to the Rings clinic, talks to Sunniva, stays completely unsigned."""
        save = self.new_game(seed=404)

        # Walk to Rings Centrifuge Clinic via Old Company Decks using plain names (opens 07:00; 12m+25m = 07:27).
        self.assert_ok(self.cli(save, "move", "Old Company Decks, Deck 3"))
        self.assert_ok(self.cli(save, "move", "Rings Centrifuge Clinic"))

        # Talk to Sunniva Achebe (by plain name or description) about treatment.
        talk_res = self.cli(save, "talk", "Sunniva Achebe", "--topic", "long-life treatment centrifuge")
        talk_data = self.assert_ok(talk_res, context="imani talk sunniva")
        self.assert_no_hidden_leaks(talk_res, context="imani clinic talk")
        self.assertNotIn("clinic-centrifuge-fact", json.dumps(talk_data))
        notes = talk_data.get("notes") or talk_data.get("shared") or []
        clinic_note = next((n["note"] for n in notes if "centrifuge" in n.get("statement", "").lower()), None)
        self.assertIsNotNone(clinic_note, f"Expected an opaque note ref for centrifuge treatment: {talk_data}")
        self.assertTrue(str(clinic_note).startswith("note-"), f"Expected opaque note-N ref: {clinic_note}")
        why_clinic = self.assert_ok(self.cli(save, "why", str(clinic_note)), context="why clinic note ref")
        self.assertIn("centrifuge", json.dumps(why_clinic).lower())

        # Walk back to the docks; confirm NO ship contract, NO loan, NO job signed!
        self.assert_ok(self.cli(save, "move", "Old Company Decks, Deck 3"))
        self.assert_ok(self.cli(save, "move", "Wanjiru's Noodle Counter"))
        brief_data = self.assert_ok(self.cli(save, "brief"))
        self.assertIsNone(brief_data["public"]["player"]["job"])
        contracts = self.assert_ok(self.cli(save, "contract", "show"))["contracts"]
        for c in contracts:
            self.assertNotEqual(c.get("signed_by"), "kash", f"Imani must not be signed onto any contract: {c}")
        self.assertEqual(extract_balances(self.assert_ledger_balanced(save, "imani-end"))["kash"], 212)

    def test_persona_5_russ_money_and_filings_without_gossip(self) -> None:
        """Russ checks job list, refuses the 200 loan, reads Port Office filing, signs berth directly without Dov."""
        save = self.new_game(seed=505)

        # Check jobs & contracts cleanly.
        jobs = self.assert_ok(self.cli(save, "job", "list"))
        self.assertTrue(jobs.get("available"), "Russ expects visible open jobs")
        contracts = self.assert_ok(self.cli(save, "contract", "show"))
        self.assertIn("margin-berth-contract", json.dumps(contracts))

        # Wait until Port Office opens (08:00), walk there by plain name, inspect public filing via `act`.
        self.assert_ok(self.cli(save, "wait", "2h"))
        self.assert_ok(self.cli(save, "move", "Ceres Port Office"))
        self.execute_authoritative(save, "act", "inspect-public-filing")

        # Russ knows the public inspection on file, NOT Dov's private readings or hidden seal leak!
        self.assert_ok(self.cli(save, "why", "inspection-on-file"))
        self.assert_refused(self.cli(save, "why", "seal-leak-hidden"))
        self.assert_no_hidden_leaks(self.cli(save, "brief"), forbidden=HIDDEN_CANARIES, context="russ port office")

        # Walk to Berth 14 and sign the berth contract directly without lending 200 scrip or talking to Dov!
        self.assert_ok(self.cli(save, "move", "Berth 14"))
        self.execute_authoritative(save, "contract", "sign", "margin-berth-contract")
        c_berth = self.assert_ok(self.cli(save, "contract", "show", "margin-berth-contract"))["contract"]
        self.assertEqual(c_berth["state"], "signed")
        self.assertEqual(c_berth["signed_by"], "kash")

        # His 212 scrip was NOT touched by any unrequested loan.
        self.assertEqual(extract_balances(self.assert_ledger_balanced(save, "russ-signed"))["kash"], 212)
        self.assertIs(self.assert_ok(self.cli(save, "check"))["ok"], True)


if __name__ == "__main__":
    unittest.main()
