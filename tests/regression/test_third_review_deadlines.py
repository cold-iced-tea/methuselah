"""Findings 6 and 7. Escrow cannot be a payee and time must respect live conditions."""

from tests.regression.third_review import SEAL, TUNDE, ReviewCase


class TestDeadlines(ReviewCase):
    def setUp(self):
        super().setUp()
        self.start()

    def offer(self):
        self.ok("talk", "tunde", "--topic", "hello")
        return self.propose("contract", "offer", "--with", TUNDE, "--amount", "200",
                            "--title", "One hour", "--due", "1h")

    def test_06_reserved_payees_cannot_contaminate_another_hold(self):
        self.assert_ok(self.confirm(self.offer()))
        contract = self.ok("contract", "show")["contracts"][0]
        account = "hold:" + contract["id"]
        before = self.ledger()["balances"]
        self.assertEqual(before[account], 200)
        for payee in (account, "system:opening-equity"):
            with self.subTest(payee=payee):
                self.refuse_commitment("contract", "offer", "--with", TUNDE, "--title", "Other",
                                       "--amount", "5", "--payee", payee)
                self.assertEqual(self.ledger()["balances"], before)
        self.ok("contract", "sign", contract["id"], "--by", TUNDE)
        after = self.ledger()["balances"]
        self.assertEqual(after.get(account, 0), 0)
        self.assertEqual(after[TUNDE] - before[TUNDE], 200)

    def test_06_confirm_after_deadline_cannot_backdate_or_debit(self):
        offer = self.offer()
        self.wait("2h")
        before = self.ledger()
        result = self.confirm(offer)
        self.wait("1m")
        history = self.ok("history", "--limit", "40", storyteller=True)["events"]
        times = [e["time"] for e in history]
        with self.subTest("clock"):
            self.assertEqual(times, sorted(times))
        with self.subTest("money"):
            self.assertEqual(self.ledger(), before)
        self.assert_refused(result)

    def test_06_unsigned_due_offer_refunds_once(self):
        offer = self.offer()
        before = self.ledger()["balances"]["kash"]
        self.assert_ok(self.confirm(offer))
        self.assertEqual(self.ledger()["balances"]["kash"], before - 200)
        self.wait("2h")
        self.ok("rebuild")
        self.wait("1h")
        self.assertEqual(self.ledger()["balances"]["kash"], before)
        for row in self.ok("contract", "show")["contracts"]:
            self.assertNotEqual(row["status"], "offered")
            self.assertEqual(row["hold_balance"], 0)

    def test_07_signature_clears_the_unsigned_decision(self):
        self.assert_ok(self.confirm(self.offer()))
        cid = self.ok("contract", "show")["contracts"][0]["id"]
        self.ok("contract", "sign", cid, "--by", TUNDE)
        # Leave the counter before its 08:20 interruption.
        self.ok("move", "docks-concourse")
        start = self.public()["game_minute"]
        result = self.ok("wait", "2h")
        self.assertFalse(result["stopped_for_decision"], result)
        self.assertEqual(result["game_minute"] - start, 120)

    def test_07_move_cannot_consume_pending_decision(self):
        self.assert_ok(self.confirm(self.offer()))
        stop = self.ok("wait", "1h")
        self.assertTrue(stop["stopped_for_decision"], stop)
        move = self.call("move", "docks-concourse")
        self.assertIn(move.returncode, (0, 2))
        after = self.public()
        self.assertEqual(after["game_minute"], stop["game_minute"])
        self.assertEqual(after["place"]["id"], "wanjiru-counter")
        self.assertTrue(self.ok("wait", "1m")["stopped_for_decision"])

    def test_07_stale_parcel_proposal_never_becomes_active(self):
        proposal = self.propose("job", "take", "clinic-parcel")
        self.wait("3h")
        self.assert_refused(self.confirm(proposal))
        jobs = self.ok("job", "list")
        self.assertNotIn("clinic-parcel", [j["id"] for j in jobs["available"] + jobs["active"]])

    def test_07_warning_cannot_succeed_after_the_applicant_signs(self):
        self.ok("move", "old-company-decks-3")
        self.ok("talk", "dov", "--topic", "Wanjiru door")
        self.ok("move", "wanjiru-counter")
        self.ok("move", "berth-14")
        self.wait(f"{362 - self.public()['game_minute']}m")  # 12:52, eight minutes before signing
        # The engine may detect the conflict up front or when time elapses.
        result = self.call("act", "warn-applicant")
        if result.returncode == 0:
            proposal = self.assert_ok(result)
            self.assertGreater(proposal["cost"]["minutes"], 8)
            result = self.confirm(proposal)
        if result.returncode == 0:
            outcome = self.assert_ok(result)
            self.assertIsNot(outcome.get("result", {}).get("succeeded"), True, outcome)
        else:
            self.assert_refused(result)
        applicant_fact = self.world()["situations"][SEAL]["bindings"]["applicant_fact"]["id"]
        self.assertNotIn(applicant_fact, [c["fact"] for c in self.public()["known_facts"]])
