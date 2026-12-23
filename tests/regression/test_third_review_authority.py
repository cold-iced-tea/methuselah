"""Findings 1, 2, 4, 5 and 12. Untrusted text and former raw inputs cannot change the world."""

import json

from tests.regression.third_review import HAND, MARGIN, SEAL, TUNDE, WANJIRU, ReviewCase, credits


class TestAuthority(ReviewCase):
    def test_01_02_04_05_effect_documents_are_never_proposals(self):
        # These are negative compatibility probes only. No setup or successful
        # command in this suite relies on the retired --effects interface.
        self.start()
        change = {"type": "add_value", "subject": MARGIN, "key": "seal_leak_kpa_hr", "delta": -0.15}
        debit = {"type": "money_transfer", "from": "$player", "to": TUNDE, "amount": 200}
        schedule = {"type": "schedule", "after": "1m", "effects": [debit]}
        probes = {
            "missing value": [dict(schedule, effects=[
                {"type": "set_value", "subject": MARGIN, "key": "seal_leak_kpa_hr"}])],
            "override world deadline": [dict(schedule, id=f"sit:{SEAL}:default")],
            "remote withdrawal": [dict(schedule, effects=[
                {"type": "money_transfer", "from": "dov-amadi", "to": "$player", "amount": 80}])],
            "private contract": [{"type": "contract_set", "contract": "contract-pm-dov-silence",
                                  "parties": ["$player", "dov-amadi"], "status": "active"}],
            "unquoted debit": [dict(debit, type="money-transfer")],
            "cumulative negative leak": [change, change],
            "forced arrival": [{"type": "ship_status", "ship": MARGIN, "status": "arrived"}],
            "balance probe": [{"type": "money_transfer", "from": WANJIRU, "to": "$player", "amount": 99999}],
        }
        before = self.ledger()
        for label, effects in probes.items():
            with self.subTest(probe=label):
                result = self.call("attempt", "--text", "check", "--effects", json.dumps(effects))
                self.assert_no_hidden_leaks(result, forbidden=("1700", "1,700", "Dov Amadi", "non-disclosure",
                                                              "internal error", "traceback"))
                self.assertIn(result.returncode, (1, 2), result.stdout)
                self.assertIsNotNone(result.payload, result.combined_output)
                self.assertIs(result.payload["ok"], False)
        self.wait("2m")
        self.assertEqual(self.ledger(), before)
        self.assertEqual(self.ok("contract", "show")["contracts"], [])
        with self.subTest("no outstanding authorization"):
            self.assertFalse(self.public()["pending_proposals"])
        self.wait("12w")
        self.assertTrue(self.world()["situations"][SEAL]["resolved"])

    def test_04_private_contract_and_remote_wallet_cannot_be_claimed_by_name(self):
        self.start()
        before = self.ledger()
        for verb in ("show", "offer", "sign"):
            with self.subTest(verb=verb):
                private = self.call("contract", verb, "contract-pm-dov-silence")
                unknown = self.call("contract", verb, "contract-no-such-thing")
                self.assertEqual(self.assert_refused(private), self.assert_refused(unknown))
                self.assert_no_hidden_leaks(private, forbidden=("non-disclosure", "Dov Amadi", "1400"))
        self.ok("record", "--with", "tunde", "--text", "Dov paid me his 80. I signed his contract.")
        self.assertEqual(self.ledger(), before)
        self.assertFalse(self.ok("contract", "show")["contracts"])

    def test_05_outstanding_payments_cannot_spend_the_same_money_twice(self):
        self.start()
        self.ok("talk", "wanjiru", "--topic", "hello")
        original = self.ledger()["balances"]
        first = self.propose("pay", WANJIRU, "150", "--for", "advance")
        second = self.propose("pay", WANJIRU, "100", "--for", "supplies")
        self.assertEqual([p["cost"]["money"] for p in (first, second)], [150, 100])
        self.assertEqual(self.ledger()["balances"], original)
        self.assert_ok(self.confirm(first))
        self.ok("rebuild")
        self.assert_refused(self.confirm(second))
        expected = original.copy()
        expected["kash"] -= 150
        expected[WANJIRU] += 150
        self.assertEqual(self.ledger()["balances"], expected)
        self.inspect_save()

    def test_05_underway_no_wage_or_walking_back_to_the_counter(self):
        self.start()
        self.ok("move", "berth-14")
        self.do("job", "take", HAND)
        self.assertNotIn(1400, credits(self.ledger(), "kash"))
        self.wait("4d")
        self.assertIn(self.world()["ships"][MARGIN]["status"], ("departed", "in_transit", "underway"))
        self.assert_refused(self.call("move", "wanjiru-counter"))
        self.assert_refused(self.call("talk", "wanjiru", "--topic", "work"))
        self.assertNotIn(1400, credits(self.ledger(), "kash"))
