"""Acceptance tests: double-entry ledger conservation, 1,900 escrow hold/release/refund, and heir after death."""

from __future__ import annotations

import json
import unittest

from tests.acceptance.harness import HIDDEN_CANARIES, MethuselahTestCase, extract_balances


class TestMoneyContractsAndDeath(MethuselahTestCase):
    """Covers money conservation, the 1,900 seal-loan hold/release/refund reference test, and death/heir."""

    def _find_repaired_seed(self, *, want_outcome: str) -> int:
        """Deterministically find a seed producing the desired repaired-voyage outcome."""
        for seed in range(1, 50):
            save = self.new_game(seed=seed, save_name=f"probe-{want_outcome}-{seed}.db")
            self.execute_authoritative(save, "contract", "offer", "margin-seal-loan")
            self.assert_ok(self.cli(save, "move", "berth-14"))
            self.assert_ok(self.cli(save, "contract", "sign", "margin-seal-loan", "--by", "oyelaran"))
            self.assert_ok(self.cli(save, "wait", "12w", "--through"))
            st = self.assert_ok(self.cli(save, "brief", storyteller=True))
            outcome = st["storyteller_only"]["ships"]["patient-margin"]["outcome"]
            if outcome == want_outcome:
                return seed
        self.fail(f"Could not find a seed yielding repaired outcome {want_outcome!r} in seeds 1..49")

    def test_ledger_conservation_across_payments_and_refusals(self) -> None:
        save = self.new_game(seed=42)
        initial_ledger = self.assert_ledger_balanced(save, "initial")
        initial_balances = extract_balances(initial_ledger)
        initial_sum = sum(initial_balances.values())

        # Valid payments
        self.execute_authoritative(save, "pay", "wanjiru-lindqvist", "6", "--for", "noodles")
        self.execute_authoritative(save, "pay", "tunde-bhatt", "15", "--for", "parcel-runner")

        # Invalid payments must be refused and leave ledger untouched
        mid_ledger = self.assert_ledger_balanced(save, "after valid pays")
        for bad_args in (
            ("pay", "wanjiru-lindqvist", "0", "--for", "zero"),
            ("pay", "wanjiru-lindqvist", "-10", "--for", "negative"),
            ("pay", "wanjiru-lindqvist", "5000", "--for", "overdraft"),
            ("pay", "kash", "5", "--for", "self"),
            ("pay", "unknown-npc", "5", "--for", "ghost"),
        ):
            self.assert_refused(self.cli(save, *bad_args), context=f"bad pay {bad_args}")

        after_ledger = self.assert_ledger_balanced(save, "after refused pays")
        self.assertEqual(mid_ledger, after_ledger)
        after_balances = extract_balances(after_ledger)
        self.assertEqual(sum(after_balances.values()), initial_sum)
        self.assertEqual(after_balances["kash"], initial_balances["kash"] - 21)
        self.assertEqual(after_balances["wanjiru-lindqvist"], initial_balances["wanjiru-lindqvist"] + 6)
        self.assertEqual(after_balances["tunde-bhatt"], initial_balances["tunde-bhatt"] + 15)
        self.assertIs(self.assert_ok(self.cli(save, "check"))["ok"], True)

    def test_1900_hold_release_to_fitter_and_108_percent_repayment(self) -> None:
        seed = self._find_repaired_seed(want_outcome="returned")
        save = self.new_game(seed=seed)

        b0 = extract_balances(self.assert_ledger_balanced(save, "start"))
        self.assertEqual(b0["kash"], 212)
        self.assertEqual(b0["wanjiru-lindqvist"], 1700)
        fitter_start = b0["dock-fitter"]

        # 1) Offer seal loan (confirm) -> Kash's 200 and Wanjiru's 1,700 move into hold account.
        self.execute_authoritative(save, "contract", "offer", "margin-seal-loan")
        b_held = extract_balances(self.assert_ledger_balanced(save, "held"))
        self.assertEqual(b_held["kash"], 12)
        self.assertEqual(b_held["wanjiru-lindqvist"], 0)
        self.assertEqual(b_held["hold:margin-seal-loan"], 1900)
        self.assertEqual(b_held["dock-fitter"], fitter_start)

        c_offered = self.assert_ok(self.cli(save, "contract", "show", "margin-seal-loan"))["contract"]
        self.assertEqual(c_offered["state"], "offered")
        self.assertEqual(c_offered["hold_balance"], 1900)

        # 2) Oyelaran signs -> full 1,900 released from hold to fitter.
        self.assert_ok(self.cli(save, "move", "berth-14"))
        self.assert_ok(self.cli(save, "contract", "sign", "margin-seal-loan", "--by", "oyelaran"))
        b_signed = extract_balances(self.assert_ledger_balanced(save, "signed"))
        self.assertEqual(b_signed["hold:margin-seal-loan"], 0)
        self.assertEqual(b_signed["dock-fitter"], fitter_start + 1900)
        c_active = self.assert_ok(self.cli(save, "contract", "show", "margin-seal-loan"))["contract"]
        self.assertEqual(c_active["state"], "active")

        # 3) Wait 12 weeks -> ship returns, 108% repaid from cargo revenue (216 to Kash, 1,836 to Wanjiru).
        self.assert_ok(self.cli(save, "wait", "12w", "--through"))
        led_final = self.assert_ledger_balanced(save, "fulfilled")
        b_final = extract_balances(led_final)
        kash_liv = sum(-ln["delta"] for e in led_final["entries"] if e["type"] == "living_costs" for ln in e["lines"] if ln["account"] == "kash" and ln["delta"] < 0)
        wanj_rev = sum(ln["delta"] for e in led_final["entries"] if e["type"] == "employer_revenue" for ln in e["lines"] if ln["account"] == "wanjiru-lindqvist" and ln["delta"] > 0)
        kash_credits = [ln["delta"] for e in led_final["entries"] if e["type"] != "opening" for ln in e["lines"] if ln["account"] == "kash" and ln["delta"] > 0]
        self.assertIn(216, kash_credits)
        self.assertEqual(b_final["kash"], 12 + 216 - kash_liv)
        self.assertEqual(b_final["wanjiru-lindqvist"], 1836 + wanj_rev)
        self.assertEqual(b_final["hold:margin-seal-loan"], 0)
        c_final = self.assert_ok(self.cli(save, "contract", "show", "margin-seal-loan"))["contract"]
        self.assertEqual(c_final["state"], "fulfilled")
        self.assertIs(self.assert_ok(self.cli(save, "check"))["ok"], True)

    def test_1900_hold_release_and_recorded_loss_when_ship_does_not_return(self) -> None:
        seed = self._find_repaired_seed(want_outcome="overdue")
        save = self.new_game(seed=seed)

        self.execute_authoritative(save, "contract", "offer", "margin-seal-loan")
        self.assert_ok(self.cli(save, "move", "berth-14"))
        self.assert_ok(self.cli(save, "contract", "sign", "margin-seal-loan", "--by", "oyelaran"))
        self.assert_ok(self.cli(save, "wait", "12w", "--through"))

        led_final = self.assert_ledger_balanced(save, "lost")
        b_final = extract_balances(led_final)
        kash_liv = sum(-ln["delta"] for e in led_final["entries"] if e["type"] == "living_costs" for ln in e["lines"] if ln["account"] == "kash" and ln["delta"] < 0)
        wanj_rev = sum(ln["delta"] for e in led_final["entries"] if e["type"] == "employer_revenue" for ln in e["lines"] if ln["account"] == "wanjiru-lindqvist" and ln["delta"] > 0)
        # No repayment when ship is lost; Kash keeps remaining 12 minus living costs, Wanjiru gets only counter revenue.
        self.assertEqual(b_final["kash"], 12 - kash_liv)
        self.assertEqual(b_final["wanjiru-lindqvist"], wanj_rev)
        self.assertEqual(b_final["hold:margin-seal-loan"], 0)

        c_final = self.assert_ok(self.cli(save, "contract", "show", "margin-seal-loan"))["contract"]
        self.assertEqual(c_final["state"], "breached")
        self.assertEqual(c_final["loss_recorded"], 1900)
        self.assertIs(self.assert_ok(self.cli(save, "check"))["ok"], True)

    def test_1900_hold_refunded_when_oyelaran_does_not_sign_and_wait_decision_stop(self) -> None:
        save = self.new_game(seed=42)
        b0 = extract_balances(self.assert_ledger_balanced(save, "start"))

        self.execute_authoritative(save, "contract", "offer", "margin-seal-loan")
        b_held = extract_balances(self.assert_ledger_balanced(save, "held"))
        self.assertEqual(b_held["hold:margin-seal-loan"], 1900)
        self.assertEqual(b_held["kash"], 12)
        self.assertEqual(b_held["wanjiru-lindqvist"], 0)

        # Waiting WITHOUT --through must stop before expiry because player decision is pending!
        w_stop = self.assert_ok(self.cli(save, "wait", "4d"))
        self.assertIs(w_stop.get("stopped_for_decision"), True, f"Expected wait to pause for decision: {w_stop}")
        self.assertTrue(w_stop.get("stop_reason"), f"Expected stop_reason: {w_stop}")

        # Waiting WITH --through crosses departure; unsigned offer cancels and refunds full 1,900.
        self.assert_ok(self.cli(save, "wait", "4d", "--through"))
        led_refund = self.assert_ledger_balanced(save, "refunded")
        b_refund = extract_balances(led_refund)
        kash_liv = sum(-ln["delta"] for e in led_refund["entries"] if e["type"] == "living_costs" for ln in e["lines"] if ln["account"] == "kash" and ln["delta"] < 0)
        wanj_rev = sum(ln["delta"] for e in led_refund["entries"] if e["type"] == "employer_revenue" for ln in e["lines"] if ln["account"] == "wanjiru-lindqvist" and ln["delta"] > 0)
        self.assertEqual(b_refund["hold:margin-seal-loan"], 0)
        self.assertEqual(b_refund["kash"], b0["kash"] - kash_liv)
        self.assertEqual(b_refund["wanjiru-lindqvist"], b0["wanjiru-lindqvist"] + wanj_rev)
        self.assertEqual(b_refund["dock-fitter"], b0["dock-fitter"])
        c_after = self.assert_ok(self.cli(save, "contract", "show", "margin-seal-loan"))["contract"]
        self.assertEqual(c_after["state"], "cancelled")
        self.assertIs(self.assert_ok(self.cli(save, "check"))["ok"], True)

    def test_heir_inherits_estate_but_keeps_only_own_knowledge_after_death(self) -> None:
        save = self.new_game(seed=42)

        # Kash learns a public fact + hidden seal leak, takes a job, opens an unsigned offer, registers Sunniva as heir at port-office.
        self.assert_ok(self.cli(save, "talk", "wanjiru-lindqvist", "--topic", "tab"))
        self.assert_ok(self.cli(save, "move", "old-company-decks"))
        self.assert_ok(self.cli(save, "talk", "dov-amadi", "--topic", "door seal"))
        # Verify Kash knows seal-leak-hidden before death.
        self.assert_ok(self.cli(save, "why", "seal-leak-hidden"))
        # Meet Sunniva Achebe at the clinic before registering her as heir at the port office.
        self.assert_ok(self.cli(save, "move", "rings-clinic"))
        self.assert_ok(self.cli(save, "talk", "sunniva-achebe", "--topic", "hello"))
        self.assert_ok(self.cli(save, "move", "old-company-decks"))

        self.assert_ok(self.cli(save, "move", "docks-counter"))
        self.execute_authoritative(save, "job", "take", "counter-shift")
        self.execute_authoritative(save, "contract", "offer", "margin-seal-loan")
        self.assert_ok(self.cli(save, "wait", "2h", "--through"))
        self.assert_ok(self.cli(save, "move", "port-office"))
        self.execute_authoritative(save, "heir", "name", "sunniva-achebe")

        b_pre = extract_balances(self.assert_ledger_balanced(save, "pre-death"))
        sunniva_pre = b_pre["sunniva-achebe"]

        # Trigger player death via documented ordinary-act attempt with die, then confirm!
        death_acts = [{"act": "die", "who": "$player", "cause": "decompression"}]
        self.execute_authoritative(
            save,
            "attempt",
            "--text",
            "Airlock seal fails during dock transit",
            "--acts",
            json.dumps(death_acts),
            by_player="Confirm decompression death.",
        )

        # Unsigned offer must be cancelled/refunded, Kash's full estate transferred to Sunniva, hold == 0.
        b_post = extract_balances(self.assert_ledger_balanced(save, "post-death"))
        self.assertEqual(b_post["hold:margin-seal-loan"], 0)
        self.assertEqual(b_post["kash"], 0)
        self.assertEqual(b_post["sunniva-achebe"], sunniva_pre + 212)
        self.assertEqual(b_post["wanjiru-lindqvist"], 1700)

        # Heir keeps ONLY her own knowledge (clinic-centrifuge-fact), NOT Kash's learned facts!
        self.assert_ok(self.cli(save, "why", "clinic-centrifuge-fact"))
        self.assert_refused(self.cli(save, "why", "seal-leak-hidden"), context="heir must not know hidden seal-leak-hidden")
        tab_res = self.cli(save, "why", "margin-crew-tab")
        if tab_res.returncode == 0:
            self.assertEqual(
                tab_res.data.get("chain", []),
                [],
                f"Heir inherited Kash's claim chain for margin-crew-tab: {tab_res.data}",
            )
        else:
            self.assert_refused(tab_res, context="heir must not know margin-crew-tab")

        brief_res = self.cli(save, "brief")
        brief_data = self.assert_ok(brief_res, context="heir brief")
        self.assertEqual(brief_data["public"]["player"]["id"], "sunniva-achebe")
        self.assert_no_hidden_leaks(brief_res, forbidden=HIDDEN_CANARIES, context="heir brief")
        self.assertIs(self.assert_ok(self.cli(save, "check"))["ok"], True)

    def test_death_without_heir_auctions_estate_and_starts_fresh_arrival(self) -> None:
        save = self.new_game(seed=42)
        self.assert_ok(self.cli(save, "move", "old-company-decks"))
        self.assert_ok(self.cli(save, "talk", "dov-amadi", "--topic", "door seal"))

        death_acts = [{"act": "die", "who": "$player", "cause": "decompression"}]
        self.execute_authoritative(
            save,
            "attempt",
            "--text",
            "Airlock seal fails with no heir registered",
            "--acts",
            json.dumps(death_acts),
            by_player="Confirm death without heir.",
        )

        brief_res = self.cli(save, "brief")
        brief_data = self.assert_ok(brief_res, context="new arrival brief")
        self.assertNotEqual(brief_data["public"]["player"]["id"], "kash")

        b_post = extract_balances(self.assert_ledger_balanced(save, "auction"))
        self.assertEqual(b_post["kash"], 0)
        auction_bal = b_post.get("public-auction", b_post.get("civic:public-auction", b_post.get("system:public-auction", 0)))
        self.assertEqual(auction_bal, 212, f"Expected Kash's 212 scrip estate to go to public auction: {b_post}")
        self.assert_refused(self.cli(save, "why", "seal-leak-hidden"))
        self.assert_no_hidden_leaks(brief_res, context="new arrival brief")
        self.assertIs(self.assert_ok(self.cli(save, "check"))["ok"], True)


if __name__ == "__main__":
    unittest.main()
