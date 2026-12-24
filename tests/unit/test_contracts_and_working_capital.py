"""Unit tests for sixth-review Findings 2 & 4: NPC contract decisions, interest bounds, loan maturity, and working capital."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import unittest

from methuselah.engine import Engine
from methuselah.ledger import account_balance
from methuselah.obligations import (
    CERES_MAX_INTEREST_PCT,
    can_npc_cover_hold_commitment,
    offer_contract_now,
    verify_obligations,
)
from methuselah.operations import RefusalError, transfer_money
from methuselah.transitions import person_dies, ship_grounds
from tests.regression.third_review import CONTENT, TUNDE, WANJIRU, ReviewCase, employer_rev_received
from tests.scratch import cleanup_scratch, make_test_scratch


class ContractsAndWorkingCapitalTests(ReviewCase):
    """Comprehensive tests and variants for Findings 2 and 4."""

    def test_interest_floor_and_ceres_legal_ceiling(self) -> None:
        self.start(seed=1)
        self.ok("talk", WANJIRU, "--topic", "hello")

        for bad_rate in ("-1", "-200", "50.1", "100", "200000"):
            with self.subTest(interest=bad_rate):
                r = self.call(
                    "contract", "offer", "--with", WANJIRU, "--title", "bad-rate",
                    "--amount", "10", "--interest", bad_rate,
                )
                self.assertEqual(r.returncode, 2, f"Expected refusal for interest={bad_rate}: {r.data}")

        # Direct offer_contract_now also enforces NaN/Inf and bounds
        with Engine(self.save) as eng:
            for bad_val in (-0.1, float("nan"), float("inf"), CERES_MAX_INTEREST_PCT + 1.0):
                with self.subTest(direct_interest=bad_val):
                    with eng._write_tx():
                        with self.assertRaises(RefusalError):
                            offer_contract_now(
                                eng.conn,
                                eng.log,
                                sim_time=eng._current_time(),
                                proposer_id="kash",
                                counterparty_id=WANJIRU,
                                title="bad-direct",
                                amount=10,
                                interest_pct=bad_val,
                            )

    def test_npc_refuses_predatory_hostile_unaffordable_and_redirected_loans_in_words(self) -> None:
        self.start(seed=1)
        self.ok("talk", WANJIRU, "--topic", "hello")
        self.ok("talk", TUNDE, "--topic", "hello")

        # 1) Predatory rate within the 50% statutory cap (45%) -> Wanjiru refuses in words!
        self.do("contract", "offer", "--with", WANJIRU, "--title", "steep-loan", "--amount", "10", "--interest", "45")
        r_steep = self.call("contract", "sign", "contract-0001", "--by", WANJIRU)
        self.assertEqual(r_steep.returncode, 2, r_steep.data)
        self.assertIn("going rate", r_steep.reason.lower())
        self.ok("contract", "cancel", "contract-0001")

        # 2) Third-party payee redirect -> Tunde refuses to borrow money paid to someone else!
        self.do(
            "contract", "offer", "--with", TUNDE, "--title", "redirect-loan",
            "--amount", "20", "--interest", "10", "--payee", WANJIRU,
        )
        r_redir = self.call("contract", "sign", "contract-0002", "--by", TUNDE)
        self.assertEqual(r_redir.returncode, 2, r_redir.data)
        self.assertIn("someone else", r_redir.reason.lower())
        self.ok("contract", "cancel", "contract-0002")

        # 3) Wealthy resident without cash need offered a large loan above going rate (200 @ 20%) -> refuses!
        self.do("contract", "offer", "--with", WANJIRU, "--title", "big-loan", "--amount", "200", "--interest", "20")
        r_big = self.call("contract", "sign", "contract-0003", "--by", WANJIRU)
        self.assertEqual(r_big.returncode, 2, r_big.data)
        self.assertIn("going rate", r_big.reason.lower())
        self.ok("contract", "cancel", "contract-0003")

        # 4) Unaffordable short-term loan (drain Tunde to 5 cash, offer 100 @ 20% = 120 due in 1h) -> refuses!
        with Engine(self.save) as eng:
            with eng._write_tx():
                bal = account_balance(eng.conn, TUNDE)
                transfer_money(
                    eng.conn,
                    eng.log,
                    sim_time=eng._current_time(),
                    from_account=TUNDE,
                    to_account="kofi-venkataraman",
                    amount=bal - 5,
                    description="drain tunde",
                )
        self.do(
            "contract", "offer", "--with", TUNDE, "--title", "short-unaffordable",
            "--amount", "100", "--interest", "20", "--due", "1h",
        )
        r_aff = self.call("contract", "sign", "contract-0004", "--by", TUNDE)
        self.assertEqual(r_aff.returncode, 2, r_aff.data)
        self.assertTrue("afford" in r_aff.reason.lower() or "cover" in r_aff.reason.lower(), r_aff.reason)
        self.ok("contract", "cancel", "contract-0004")

        # 5) Negative trust -> refuses even a gentle 10% loan!
        self.do(
            "attempt", "--text", "insult wanjiru",
            "--acts", json.dumps([{"act": "change_trust", "who": WANJIRU, "delta": -10, "reason": "insulted wanjiru"}]),
        )
        self.do("contract", "offer", "--with", WANJIRU, "--title", "fair-loan", "--amount", "10", "--interest", "10")
        r_trust = self.call("contract", "sign", "contract-0005", "--by", WANJIRU)
        self.assertEqual(r_trust.returncode, 2, r_trust.data)
        self.assertIn("trust", r_trust.reason.lower())
        self.ok("contract", "cancel", "contract-0005")

        self.assertTrue(self.ok("check", storyteller=True)["ok"])

    def test_sealed_npc_contract_refusal_does_not_leak_unmet_name(self) -> None:
        self.save = self.make_save_path()
        self.ok("new", "--seed", "1", "--content", str(CONTENT), "--clock", "test", "--player", "Kash", "--sealed")
        here = self.ok("people")["people"]
        unmet_ref = here[0]["ref"]
        self.do("contract", "offer", "--with", unmet_ref, "--title", "steep-loan", "--amount", "10", "--interest", "45")
        r = self.call("contract", "sign", "contract-0001", "--by", unmet_ref)
        self.assertEqual(r.returncode, 2, r.data)
        self.assertNotIn("Wanjiru", r.combined_output)
        self.assertNotIn("Tunde", r.combined_output)
        self.assertIn("going rate", r.reason.lower())

    def test_zero_percent_loan_and_maturity_repayment_vs_partial_default(self) -> None:
        # Part A: 0% interest loan with --due 1h creates real obligation and repays full principal at maturity
        self.start(seed=1)
        self.ok("talk", WANJIRU, "--topic", "hello")
        self.do(
            "contract", "offer", "--with", WANJIRU, "--title", "zero-pct-loan",
            "--amount", "50", "--interest", "0", "--due", "1h",
        )
        self.ok("contract", "sign", "contract-0001", "--by", WANJIRU)
        self.assertEqual(self.ledger()["balances"]["kash"], 162)
        self.wait("2h")
        self.assertEqual(self.ledger()["balances"]["kash"], 212)
        self.assertEqual(self.ok("contract", "show", "contract-0001")["contract"]["status"], "fulfilled")
        self.assertTrue(self.ok("check", storyteller=True)["ok"])
        self.assertTrue(self.ok("rebuild")["ok"])

        # Part B: Debtor spends down before maturity -> pays available cash, defaults shortfall, breaches contract, loses trust
        self.start(seed=1)
        self.ok("talk", TUNDE, "--topic", "hello")
        self.do(
            "contract", "offer", "--with", TUNDE, "--title", "due-loan",
            "--amount", "50", "--interest", "20", "--due", "1h",
        )
        self.ok("contract", "sign", "contract-0001", "--by", TUNDE)
        # Tunde now has 195 cash and owes 60 at 07:50; drain Tunde down to 15 cash before maturity!
        with Engine(self.save) as eng:
            with eng._write_tx():
                bal = account_balance(eng.conn, TUNDE)
                transfer_money(
                    eng.conn,
                    eng.log,
                    sim_time=eng._current_time(),
                    from_account=TUNDE,
                    to_account="kofi-venkataraman",
                    amount=bal - 15,
                    description="Tunde spent cash before loan due",
                )
        self.wait("2h")
        # Kash received 15 partial payment (212 - 50 + 15 = 177); remaining 45 defaulted and contract breached!
        self.assertEqual(self.ledger()["balances"]["kash"], 177)
        self.assertEqual(self.ledger()["balances"][TUNDE], 0)
        c_show = self.ok("contract", "show", "contract-0001")["contract"]
        self.assertEqual(c_show["status"], "breached")
        with sqlite3.connect(str(self.save)) as conn:
            conn.row_factory = sqlite3.Row
            obl = conn.execute("SELECT status, paid_amount FROM obligations WHERE contract_id = 'contract-0001'").fetchone()
            debt = conn.execute("SELECT status, remaining FROM debts WHERE contract_id = 'contract-0001'").fetchone()
            self.assertEqual(obl["status"], "defaulted")
            self.assertEqual(obl["paid_amount"], 15)
            self.assertEqual(debt["status"], "defaulted")
            self.assertEqual(debt["remaining"], 45)
        self.assertTrue(self.ok("check", storyteller=True)["ok"])
        self.assertTrue(self.ok("rebuild")["ok"])

    def test_verify_obligations_detects_overdue_open_loan_and_missing_due_event(self) -> None:
        self.start(seed=1)
        self.ok("talk", WANJIRU, "--topic", "hello")
        self.do(
            "contract", "offer", "--with", WANJIRU, "--title", "check-loan",
            "--amount", "10", "--interest", "10", "--due", "1h",
        )
        self.ok("contract", "sign", "contract-0001", "--by", WANJIRU)
        with Engine(self.save) as eng:
            eng.conn.execute("UPDATE due_events SET status = 'cancelled' WHERE kind = 'loan_due'")
            errs1 = verify_obligations(eng.conn)
            self.assertTrue(any("missing pending due event" in e for e in errs1), errs1)

            eng.conn.execute("UPDATE state_meta SET value = '2260-08-14T09:00:00Z' WHERE key = 'current_time'")
            errs2 = verify_obligations(eng.conn)
            self.assertTrue(any("past its due_at" in e for e in errs2), errs2)

    def test_working_wanjirus_jobs_then_offer_cancel_and_repay_repair_loan(self) -> None:
        """Finding 4 variants: working both counter-shift & clinic-parcel never breaks offer-repair-loan; refund & return clear working credit."""
        self.start(seed=101)
        # 1) Deliver clinic-parcel (+15) AND work counter-shift (+38) -> Wanjiru drops 1700 -> 1647, Kash has 265
        from methuselah.world import shortest_path

        self.do("job", "take", "clinic-parcel")
        with Engine(self.save) as eng:
            _, to_clinic = shortest_path(eng.conn, "wanjiru-counter", "clinic-spinning-ward")
            _, back_counter = shortest_path(eng.conn, "clinic-spinning-ward", "wanjiru-counter")
        for pl in to_clinic[1:]:
            self.ok("move", pl)
        self.ok("job", "work", "clinic-parcel")
        for pl in back_counter[1:]:
            self.ok("move", pl)
        self.do("job", "take", "counter-shift")
        self.wait("4h")
        self.assertEqual(self.ledger()["balances"][WANJIRU], 1647)

        # Unlock offer-repair-loan (Dov is at old-company-decks-3 before 14:00; Petra is at repair-yard!)
        self.ok("talk", WANJIRU, "--topic", "dov")
        self.ok("move", "old-company-decks-3")
        self.ok("talk", "dov-amadi", "--topic", "door seal leak")
        self.ok("move", "wanjiru-counter")
        self.ok("move", "docks-concourse")
        self.ok("move", "repair-yard")
        self.ok("talk", "petra-solis", "--topic", "quote repair seal")
        self.ok("move", "docks-concourse")
        self.ok("move", "wanjiru-counter")

        # 2) Offer repair loan -> succeeds using 53-scrip merchant credit bridge!
        self.do("act", "offer-repair-loan")
        led_held = self.ledger()
        self.assertEqual(led_held["balances"].get("hold:contract-patient-margin-repair-loan"), 1900)
        self.assertEqual(led_held["balances"].get(f"credit:{WANJIRU}"), -53)
        self.assertTrue(self.ok("check", storyteller=True)["ok"])

        # 3) Cancel repair loan -> refunds 1,700 to Wanjiru and auto-clears the 53-scrip credit line!
        self.do("act", "cancel-repair-loan")
        led_canc = self.ledger()
        self.assertEqual(led_canc["balances"][WANJIRU], 1647)
        self.assertEqual(led_canc["balances"].get(f"credit:{WANJIRU}", 0), 0)
        self.assertTrue(self.ok("check", storyteller=True)["ok"])

        # 4) Offer again, sign repair loan, wait for Patient Margin return -> 1,836 + 640 - 53 + counter revenue, credit line 0!
        self.do("act", "offer-repair-loan")
        self.ok("move", "berth-14")
        self.do("act", "sign-loan-protect-source")
        self.wait("70d")
        led_done = self.ledger()
        self.assertEqual(led_done["balances"][WANJIRU], 1836 + 640 - 53 + employer_rev_received(led_done, WANJIRU))
        self.assertEqual(led_done["balances"].get(f"credit:{WANJIRU}", 0), 0)
        self.assertTrue(self.ok("check", storyteller=True)["ok"])
        self.assertTrue(self.ok("rebuild")["ok"])

    def test_working_capital_never_applies_to_dead_or_insolvent_npc_or_player(self) -> None:
        self.start(seed=1)
        with Engine(self.save) as eng:
            # Player never qualifies
            self.assertFalse(can_npc_cover_hold_commitment(eng.conn, "kash", 500))
            # Solvent Wanjiru qualifies even if cash dips below 1700
            self.assertTrue(can_npc_cover_hold_commitment(eng.conn, WANJIRU, 1700))
            # Grounding Patient Margin removes her 640 receivable; draining cash to 0 makes her insolvent -> False!
            with eng._write_tx():
                ship_grounds(eng.conn, eng.log, sim_time=eng._current_time(), ship_id="patient-margin")
                bal = account_balance(eng.conn, WANJIRU)
                transfer_money(
                    eng.conn,
                    eng.log,
                    sim_time=eng._current_time(),
                    from_account=WANJIRU,
                    to_account="kofi-venkataraman",
                    amount=bal,
                    description="drain wanjiru",
                )
            self.assertFalse(can_npc_cover_hold_commitment(eng.conn, WANJIRU, 1700))
            # Dead NPC never qualifies
            with eng._write_tx():
                person_dies(eng.conn, eng.log, sim_time=eng._current_time(), person_id=TUNDE, cause="accident")
            self.assertFalse(can_npc_cover_hold_commitment(eng.conn, TUNDE, 100))


if __name__ == "__main__":
    unittest.main()
