"""Findings 5 and 8–10. Check real bookings and ledger postings across voyage boundaries."""

from tests.regression.third_review import HAND, MARGIN, TUNDE, WANJIRU, ReviewCase, credits, pressure

LOOP = "veridian-loop"
CARGO = "veridian-loop-cargo-hand"


class TestVoyages(ReviewCase):
    def test_08_one_open_berth_cannot_be_booked_twice(self):
        self.start()
        self.wait("7h")
        self.assertIn(TUNDE, self.world()["ships"][MARGIN]["crew"])
        with self.subTest("advertising"):
            self.assertNotIn(HAND, [j["id"] for j in self.ok("job", "list")["available"]])
        self.refuse_commitment("job", "take", HAND)

    def test_08_every_fulfilled_wage_and_tab_has_a_payment(self):
        self.start()
        self.wait("5d")
        self.assertIn(TUNDE, self.world()["ships"][MARGIN]["crew"])
        self.assertNotIn(1400, credits(self.ledger(), TUNDE))
        self.wait("12w")
        self.assertIn(self.world()["ships"][MARGIN]["status"], ("arrived", "berthed"))
        ledger = self.ledger()
        contracts = self.ok("contract", "show", storyteller=True)["contracts"]
        for payee, amount in ((TUNDE, 1400), ("dov-amadi", 1400), (WANJIRU, 640)):
            with self.subTest(payee=payee):
                paid = credits(ledger, payee).count(amount)
                fulfilled = [c for c in contracts if payee in c["parties"] and MARGIN in c["parties"]
                             and c["amount"] == amount and c["status"] == "fulfilled"]
                if payee == TUNDE or fulfilled:
                    self.assertEqual(paid, 1, fulfilled)
                self.assertLessEqual(len(fulfilled), 1, "Duplicate obligation for one payment")

    def test_09_repair_repayment_requires_sailing_and_cargo(self):
        self.start()
        self.sign_repair_loan()
        self.wait("5d")
        with self.subTest("sailed"):
            self.assertIn(self.world()["ships"][MARGIN]["status"], ("departed", "in_transit", "underway"))
        self.assertNotIn(216, credits(self.ledger(), "kash"))
        self.wait("12w")
        self.assertIn(self.world()["ships"][MARGIN]["status"], ("arrived", "berthed"))
        ledger = self.ledger()
        self.assertEqual(credits(ledger, "kash").count(216), 1)
        self.assertEqual(credits(ledger, WANJIRU).count(1836), 1)
        self.assertEqual(ledger["balances"].get("credit:patient-margin", 0), 0,
                         "Loan repayment was financed by a new credit line")
        self.assertFalse([d for d in ledger["debts"] if d["debtor_account_id"] == MARGIN
                          and d["status"] == "open" and d["remaining"]])

    def test_09_only_the_booked_hand_receives_wages(self):
        self.start()
        self.sign_repair_loan()
        self.do("job", "take", HAND)
        self.wait("5d")
        crew = self.world()["ships"][MARGIN]["crew"]
        self.assertIn("kash", crew)
        self.assertNotIn(TUNDE, crew)
        self.wait("12w")
        ledger = self.ledger()
        self.assertEqual(credits(ledger, "kash").count(1400), 1)
        self.assertNotIn(1400, credits(ledger, TUNDE))

    def board_carrier(self, *pressures):
        self.start(*pressures)
        self.ok("move", "docks-concourse")
        self.ok("move", "berths-north")
        self.do("job", "take", CARGO)
        self.wait("20d")
        self.assertIn("kash", self.world()["ships"][LOOP]["crew"])
        self.assertNotIn(1100, credits(self.ledger(), "kash"))
        self.assert_refused(self.call("move", "docks-concourse"))

    def test_10_carrier_pays_once_and_releases_the_worker(self):
        self.board_carrier()
        self.wait("64d")
        self.assertIn(self.world()["ships"][LOOP]["status"], ("berthed", "arrived"))
        with self.subTest("wage"):
            self.assertEqual(credits(self.ledger(), "kash").count(1100), 1)
        with self.subTest("job ended"):
            self.assertNotIn(CARGO, [j["id"] for j in self.ok("job", "list")["active"]])
        self.ok("rebuild")
        self.wait("12d")
        self.assertNotIn("kash", self.world()["ships"][LOOP]["crew"])
        self.assertEqual(self.public()["place"]["id"], "berths-north")
        self.assertEqual(credits(self.ledger(), "kash").count(1100), 1)

    def test_10_loss_cancels_all_later_carrier_cycles(self):
        self.board_carrier(pressure("21d", {"type": "ship_status", "ship": LOOP, "status": "lost"}))
        self.wait("2d")
        self.assertEqual(self.world()["ships"][LOOP]["status"], "lost")
        self.assertNotEqual(self.public()["player"]["id"], "kash")
        self.ok("rebuild")
        for duration in ("62d", "12d"):
            self.wait(duration)
            with self.subTest(day=duration):
                self.assertEqual(self.world()["ships"][LOOP]["status"], "lost")
                self.assertNotIn(1100, credits(self.ledger(), "kash"))
