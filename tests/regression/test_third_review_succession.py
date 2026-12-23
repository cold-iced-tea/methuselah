"""Findings 11 and 16. A shift requires attendance, a receivable follows its estate."""

from tests.regression.third_review import AMARA, ReviewCase, credits, death


class TestSuccession(ReviewCase):
    def register(self, who):
        self.ok("move", "docks-concourse")
        self.ok("move", "port-office")
        self.do("heir", "name", who)
        self.assertEqual(self.public()["player"]["heir"], who)
        self.ok("move", "docks-concourse")
        self.ok("move", "wanjiru-counter")

    def test_11_loan_receivable_survives_probate_and_rebuild(self):
        # A separate situation kills the lender after signing, before repayment.
        self.start(death("3h"), situation="altered-death-record")
        self.ok("talk", "amara", "--topic", "hello")
        self.wait("10m")  # Port office opens at 07:00.
        self.register(AMARA)
        self.sign_repair_loan()
        self.wait("12d")
        self.assertEqual(self.public()["player"]["id"], AMARA)
        self.assertEqual(self.ledger()["balances"]["kash"], 0)
        self.ok("rebuild")
        self.wait("12w")
        ledger = self.ledger()
        self.assertEqual(ledger["balances"]["kash"], 0, "A closed estate received the loan proceeds")
        self.assertEqual(credits(ledger, AMARA).count(216), 1)
        self.inspect_save()

    def test_11_work_and_wait_both_stop_paying_after_death(self):
        for command in ("wait", "work"):
            with self.subTest(command=command):
                self.start(death("1h"))
                self.ok("talk", "amara", "--topic", "hello")
                self.wait("10m")
                self.register(AMARA)
                self.do("job", "take", "counter-shift")
                if command == "work":
                    # job work can pause at a local interruption before the accident.
                    for _ in range(5):
                        self.ok("job", "work")
                        if self.public()["player"]["id"] != "kash":
                            break
                self.wait("5h")
                self.assertEqual(self.public()["player"]["id"], AMARA)
                ledger = self.ledger()
                self.assertEqual(ledger["balances"]["kash"], 0)
                self.assertNotIn(38, credits(ledger, "kash"))
                self.assertNotIn(38, credits(ledger, AMARA))

    def test_11_returning_at_clock_out_does_not_earn_four_hours(self):
        self.start()
        self.do("job", "take", "counter-shift")
        self.ok("move", "berth-14")
        self.wait("3h")
        self.ok("move", "wanjiru-counter")
        self.wait("1h")
        self.assertNotIn(38, credits(self.ledger(), "kash"))

    def test_11_attended_shift_pays_once_even_after_replay(self):
        self.start()
        self.do("job", "take", "counter-shift")
        self.wait("239m")
        self.assertNotIn(38, credits(self.ledger(), "kash"))
        self.wait("1m")
        self.assertEqual(credits(self.ledger(), "kash").count(38), 1)
        self.ok("rebuild")
        self.wait("4h")
        self.assertEqual(credits(self.ledger(), "kash").count(38), 1)

    def test_16_heir_keeps_real_location_on_switch_and_replay(self):
        self.start(death("570m"))
        self.wait("9h")  # Wanjiru is at her counter, away from her home. Dov declines to be an heir.
        person = self.ok("talk", "wanjiru", "--topic", "hello")["person"]
        self.register(person["id"])
        self.wait(f"{569 - self.public()['game_minute']}m")
        here = self.public()["place"]["id"]
        self.assertIn(person["id"], [p.get("id") for p in self.ok("people")["people"]])
        self.wait("1m")
        live = self.public()
        self.ok("rebuild")
        replay = self.public()
        self.assertEqual(live, replay)
        self.assertEqual(live["player"]["id"], person["id"])
        self.assertEqual(live["place"]["id"], here)
