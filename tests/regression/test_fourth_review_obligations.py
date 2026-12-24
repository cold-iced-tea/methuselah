"""Fourth review regression tests for Findings 2, 8, and 10 (obligations, berths, dead employers, estates, check)."""

from __future__ import annotations

import json
import sqlite3
import unittest

from methuselah.obligations import verify_obligations
from methuselah.operations import RefusalError, transfer_money
from methuselah.engine import Engine
from tests.regression.third_review import (
    HAND,
    MARGIN,
    TUNDE,
    WANJIRU,
    ReviewCase,
    credits,
    living_cost_paid,
)

LOOP = "veridian-loop"
CARGO = "veridian-loop-cargo-hand"


class TestFourthReviewObligations(ReviewCase):
    """Findings 2, 8, and 10 from docs/reviews/2026-12-23-fourth-review.md plus variants."""

    def try_acts(self, acts: list[dict]) -> dict:
        return self.do("attempt", "--text", "test", "--acts", json.dumps(acts))

    # ---------- Finding 2: Two ships employ and pay the same hand simultaneously ----------

    def test_02_cannot_book_and_collect_wages_from_two_ships_at_once(self) -> None:
        self.start()
        self.do("job", "take", HAND)
        self.ok("move", "docks-concourse")
        self.ok("move", "berths-north")
        self.refuse_commitment("job", "take", CARGO)

        self.wait("20d")
        ships = self.world()["ships"]
        self.assertIn("kash", ships[MARGIN]["crew"])
        self.assertNotIn("kash", ships[LOOP]["crew"])

        self.wait("64d")
        ledger = self.ledger()
        self.assertEqual(credits(ledger, "kash").count(1400), 1)
        self.assertNotIn(1100, credits(ledger, "kash"))
        self.assertEqual(ledger["balances"]["kash"], 212 + 1400 - living_cost_paid(ledger, "kash"))
        self.inspect_save()

    def test_02_variant_two_pending_berth_proposals_cannot_both_confirm(self) -> None:
        self.start()
        p1 = self.propose("job", "take", HAND)
        self.ok("move", "docks-concourse")
        self.ok("move", "berths-north")
        p2 = self.propose("job", "take", CARGO)

        self.assert_ok(self.confirm(p1))
        self.assert_refused(self.confirm(p2))
        self.assertNotIn("kash", self.world()["ships"][LOOP]["crew"])
        self.inspect_save()

    def test_02_variant_quit_first_berth_then_book_second_succeeds(self) -> None:
        self.start()
        self.do("job", "take", HAND)
        self.ok("job", "quit", HAND)
        self.ok("move", "docks-concourse")
        self.ok("move", "berths-north")
        self.do("job", "take", CARGO)

        self.wait("20d")
        ships = self.world()["ships"]
        self.assertNotIn("kash", ships[MARGIN]["crew"])
        self.assertIn("kash", ships[LOOP]["crew"])

        self.wait("64d")
        ledger = self.ledger()
        self.assertNotIn(1400, credits(ledger, "kash"))
        self.assertEqual(credits(ledger, "kash").count(1100), 1)
        self.assertEqual(ledger["balances"]["kash"], 212 + 1100 - living_cost_paid(ledger, "kash"))
        self.inspect_save()

    def test_02_variant_outbound_manifest_gates_wage_payout(self) -> None:
        """Even if a stray berth obligation exists for a person not on the outbound manifest, arrival must not pay it."""
        self.start()
        # Tunde books patient-margin at 370m and sails at 4270m; Kash never joins patient-margin.
        self.wait("5d")
        self.assertIn(TUNDE, self.world()["ships"][MARGIN]["crew"])
        self.assertNotIn("kash", self.world()["ships"][MARGIN]["crew"])
        # Inject an unmanifested berth_wage obligation for Kash on patient-margin and verify arrival cancels it without paying.
        with Engine(self.save) as eng:
            with eng._write_tx():
                eng.log.append(
                    sim_time=eng._current_time(),
                    event_type="obligation_created",
                    actor_id="system",
                    visibility="system",
                    payload={
                        "obligation_id": "obl:berth:stray-kash",
                        "kind": "berth_wage",
                        "contract_id": None,
                        "job_id": None,
                        "payer_id": MARGIN,
                        "payee_id": "kash",
                        "estate_owner_id": None,
                        "amount": 1400,
                        "due_kind": "ship_return",
                        "due_ship_id": MARGIN,
                        "due_at": None,
                        "reason": "Stray unmanifested berth wage",
                        "situation_id": None,
                        "debt_id": None,
                    },
                )
        self.wait("12w")
        ledger = self.ledger()
        self.assertNotIn(1400, credits(ledger, "kash"))
        self.assertEqual(credits(ledger, TUNDE).count(1400), 1)
        self.inspect_save()

    # ---------- Finding 8: Dead employer continues borrowing to fund new shifts ----------

    def test_08_dead_employer_closes_offers_and_never_borrows_for_wages(self) -> None:
        self.start()
        self.do("job", "take", "counter-shift")
        self.try_acts([{"act": "die", "who": "wanjiru", "hazard": "fight"}])
        self.wait("4h")
        self.wait("1d")
        self.refuse_commitment("job", "take", "counter-shift")
        self.wait("4h")

        ledger = self.ledger()
        self.assertEqual(ledger["balances"].get(f"credit:{WANJIRU}", 0), 0)
        self.assertFalse(
            [d for d in ledger["debts"] if d["debtor_account_id"] == WANJIRU and d["status"] == "open"]
        )
        self.assertNotIn(38, credits(ledger, "kash"))
        self.assertEqual(ledger["balances"].get("public-auction", 0), 1700)
        self.assertNotIn("counter-shift", [j["id"] for j in self.ok("job", "list")["available"]])
        self.inspect_save()

    def test_08_variant_earned_shift_work_settled_from_estate_before_distribution(self) -> None:
        self.start()
        self.do("job", "take", "counter-shift")
        # Work 2 full hours (half of 4h shift = 19 scrip earned) before employer dies.
        self.wait("2h")
        self.try_acts([{"act": "die", "who": "wanjiru", "hazard": "fight"}])
        self.wait("4h")

        ledger = self.ledger()
        self.assertEqual(ledger["balances"].get(f"credit:{WANJIRU}", 0), 0)
        self.assertEqual(ledger["balances"][WANJIRU], 0)
        # Earned pro-rata wage (19 scrip) settled from Wanjiru's cash before auction distribution.
        self.assertEqual(credits(ledger, "kash").count(19), 1)
        self.assertNotIn(38, credits(ledger, "kash"))
        self.assertEqual(ledger["balances"]["public-auction"], 1700 - 19)
        self.assertNotIn("counter-shift", [j["id"] for j in self.ok("job", "list")["available"] + self.ok("job", "list")["active"]])
        self.inspect_save()

    def test_08_variant_dead_employer_closes_delivery_and_refuses_credit_transfer(self) -> None:
        self.start()
        self.do("job", "take", "clinic-parcel")
        self.try_acts([{"act": "die", "who": "wanjiru", "hazard": "fight"}])
        jobs = self.ok("job", "list")
        self.assertNotIn("clinic-parcel", [j["id"] for j in jobs["available"] + jobs["active"]])

        # Direct credit creation on a dead account must be refused at the ledger layer.
        with Engine(self.save) as eng:
            with eng._write_tx():
                with self.assertRaises(RefusalError):
                    transfer_money(
                        eng.conn,
                        eng.log,
                        sim_time=eng._current_time(),
                        from_account=WANJIRU,
                        to_account="kash",
                        amount=50,
                        description="Illegal credit against deceased employer",
                        allow_default=True,
                    )
        self.inspect_save()

    # ---------- Finding 10: Estate repayment closes debt, obligation, and contract + check agrees ----------

    def test_10_estate_loan_repayment_closes_debt_obligation_and_contract(self) -> None:
        self.start()
        self.ok("talk", "tunde", "--topic", "hello")
        self.do("contract", "offer", "--with", TUNDE, "--title", "loan", "--amount", "100", "--interest", "20")
        self.ok("contract", "sign", "contract-0001", "--by", TUNDE)
        self.try_acts([{"act": "die", "who": "tunde", "hazard": "fight"}])

        ledger = self.ledger()
        self.assertEqual(ledger["balances"]["kash"], 232)
        self.assertEqual(ledger["balances"][TUNDE], 0)
        self.assertEqual(ledger["balances"]["public-auction"], 145 + 100 - 120)
        loan_debts = [d for d in ledger["debts"] if d.get("contract_id") == "contract-0001"]
        self.assertEqual(len(loan_debts), 1)
        self.assertEqual(loan_debts[0]["status"], "paid")
        self.assertEqual(loan_debts[0]["remaining"], 0)

        contract = self.ok("contract", "show", "contract-0001")["contract"]
        self.assertEqual(contract["status"], "fulfilled")

        recap = self.ok("recap")
        active_contracts = [c for c in recap.get("contracts", []) if c.get("id") == "contract-0001" and c.get("status") in ("offered", "signed", "active")]
        self.assertEqual(active_contracts, [], f"Paid contract still shown active in recap: {recap}")

        conn = sqlite3.connect(self.save)
        conn.row_factory = sqlite3.Row
        try:
            obls = conn.execute("SELECT * FROM obligations WHERE contract_id = 'contract-0001'").fetchall()
            self.assertEqual(len(obls), 1)
            self.assertEqual(obls[0]["status"], "paid")
            self.assertEqual(int(obls[0]["paid_amount"]), 120)
        finally:
            conn.close()

        self.inspect_save()
        self.ok("rebuild")
        self.inspect_save()

    def test_10_variant_partial_estate_shortfall_breaches_contract_and_defaults_all_records(self) -> None:
        self.start()
        self.ok("talk", "tunde", "--topic", "hello")
        # Kash lends 200 at 20% (repayment 240); Tunde pays 200 to Wanjiru so Tunde only has 145 left when dying.
        self.do("contract", "offer", "--with", TUNDE, "--title", "big loan", "--amount", "200", "--interest", "20")
        self.ok("contract", "sign", "contract-0001", "--by", TUNDE)
        with Engine(self.save) as eng:
            with eng._write_tx():
                transfer_money(
                    eng.conn,
                    eng.log,
                    sim_time=eng._current_time(),
                    from_account=TUNDE,
                    to_account=WANJIRU,
                    amount=200,
                    description="Tunde spends loan proceeds",
                )
        self.try_acts([{"act": "die", "who": "tunde", "hazard": "fight"}])

        ledger = self.ledger()
        self.assertEqual(ledger["balances"][TUNDE], 0)
        self.assertEqual(ledger["balances"]["kash"], 12 + 145)
        self.assertEqual(ledger["balances"].get(f"credit:{TUNDE}", 0), 0)

        loan_debts = [d for d in ledger["debts"] if d.get("contract_id") == "contract-0001"]
        self.assertEqual(len(loan_debts), 1)
        self.assertEqual(loan_debts[0]["status"], "defaulted")
        self.assertEqual(loan_debts[0]["remaining"], 95)

        contract = self.ok("contract", "show", "contract-0001")["contract"]
        self.assertEqual(contract["status"], "breached")
        self.assertEqual(contract["loss_recorded"], 95)

        conn = sqlite3.connect(self.save)
        conn.row_factory = sqlite3.Row
        try:
            obls = conn.execute("SELECT * FROM obligations WHERE contract_id = 'contract-0001'").fetchall()
            self.assertEqual(len(obls), 1)
            self.assertEqual(obls[0]["status"], "defaulted")
            self.assertEqual(int(obls[0]["paid_amount"]), 145)
        finally:
            conn.close()

        self.inspect_save()
        self.ok("rebuild")
        self.inspect_save()

    def test_08_variant_pending_job_proposal_cancelled_when_employer_dies(self) -> None:
        self.start()
        p_job = self.propose("job", "take", "counter-shift")
        self.try_acts([{"act": "die", "who": "wanjiru", "hazard": "fight"}])
        self.assert_refused(self.confirm(p_job))
        self.inspect_save()

    def test_08_variant_cash_poor_dead_employer_pays_only_available_cash_without_credit(self) -> None:
        self.start()
        self.do("job", "take", "counter-shift")
        self.wait("2h")
        # Drain Wanjiru down to 10 scrip before death (earned pro-rata wage is 19 scrip).
        with Engine(self.save) as eng:
            with eng._write_tx():
                transfer_money(
                    eng.conn,
                    eng.log,
                    sim_time=eng._current_time(),
                    from_account=WANJIRU,
                    to_account="tunde-bhatt",
                    amount=1690,
                    description="Wanjiru spends cash before dying",
                )
        self.try_acts([{"act": "die", "who": "wanjiru", "hazard": "fight"}])
        self.wait("4h")
        ledger = self.ledger()
        self.assertEqual(ledger["balances"].get(f"credit:{WANJIRU}", 0), 0)
        self.assertEqual(ledger["balances"][WANJIRU], 0)
        self.assertEqual(credits(ledger, "kash").count(10), 1)
        self.assertNotIn(19, credits(ledger, "kash"))
        self.assertNotIn(38, credits(ledger, "kash"))
        self.inspect_save()

    def test_10_variant_delayed_receivable_finishes_partial_estate_loan_and_closes_contract(self) -> None:
        """If a deceased debtor has a pending receivable, partial debt stays open and closes all 3 records when receivable arrives."""
        self.start()
        self.ok("talk", "tunde", "--topic", "hello")
        # Kash lends 200 at 20% (repayment 240); Tunde spends 200 (leaving 145 cash), has a 100 receivable due later, then dies.
        self.do("contract", "offer", "--with", TUNDE, "--title", "loan", "--amount", "200", "--interest", "20")
        self.ok("contract", "sign", "contract-0001", "--by", TUNDE)
        with Engine(self.save) as eng:
            with eng._write_tx():
                now = eng._current_time()
                transfer_money(
                    eng.conn, eng.log, sim_time=now,
                    from_account=TUNDE, to_account=WANJIRU, amount=200, description="Tunde spends cash",
                )
                eng.log.append(
                    sim_time=now,
                    event_type="obligation_created",
                    actor_id="system",
                    visibility="system",
                    payload={
                        "obligation_id": "obl:receivable:tunde-bonus",
                        "kind": "custom",
                        "contract_id": None,
                        "job_id": None,
                        "payer_id": WANJIRU,
                        "payee_id": TUNDE,
                        "estate_owner_id": None,
                        "amount": 150,
                        "due_kind": "manual",
                        "due_ship_id": None,
                        "due_at": None,
                        "reason": "Pending receivable owed to Tunde",
                        "situation_id": None,
                        "debt_id": None,
                    },
                )
        self.try_acts([{"act": "die", "who": "tunde", "hazard": "fight"}])
        # Mid-state: 145 paid, 95 still open awaiting Tunde's receivable; contract still active and check passes.
        self.assertEqual(self.ok("contract", "show", "contract-0001")["contract"]["status"], "active")
        self.inspect_save()

        # Now Wanjiru pays the 150 receivable owed to Tunde's estate -> 95 finishes Kash's loan, 55 goes to auction!
        with Engine(self.save) as eng:
            with eng._write_tx():
                from methuselah.obligations import pay_obligation
                pay_obligation(eng.conn, eng.log, sim_time=eng._current_time(), obligation_id="obl:receivable:tunde-bonus")

        self.assertEqual(self.ok("contract", "show", "contract-0001")["contract"]["status"], "fulfilled")
        ledger = self.ledger()
        self.assertEqual(ledger["balances"]["kash"], 12 + 145 + 95)
        self.assertEqual(ledger["balances"]["public-auction"], 55)
        self.inspect_save()
        self.ok("rebuild")
        self.inspect_save()

    def test_10_variant_check_detects_debt_obligation_contract_disagreement(self) -> None:
        self.start()
        self.ok("talk", "tunde", "--topic", "hello")
        self.do("contract", "offer", "--with", TUNDE, "--title", "loan", "--amount", "100", "--interest", "20")
        self.ok("contract", "sign", "contract-0001", "--by", TUNDE)

        # Simulate the exact Finding 10 corruption in derived state: debt marked paid while obligation open & contract active.
        conn = sqlite3.connect(self.save)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("UPDATE debts SET status = 'paid', remaining = 0 WHERE contract_id = 'contract-0001'")
            conn.commit()
            errs = verify_obligations(conn)
            self.assertTrue(errs, "verify_obligations must detect paid debt disagreeing with open obligation/active contract")

            # Also test obligation paid while contract still active
            conn.execute("UPDATE obligations SET status = 'paid', paid_amount = amount WHERE contract_id = 'contract-0001'")
            conn.commit()
            errs2 = verify_obligations(conn)
            self.assertTrue(errs2, "verify_obligations must detect paid obligation disagreeing with active contract")
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
