"""Findings 12, 13 and 15. Check raw output and the player's stored knowledge."""

from tests.regression.third_review import AMARA, SEAL, ReviewCase, death, pressure


class TestVisibility(ReviewCase):
    def person_ref(self, who):
        people = self.ok("people", "--all", storyteller=True)["people"]
        return next(p["ref"] for p in people if p["id"] == who)

    def test_12_unintroduced_recipient_stays_opaque_in_every_view(self):
        self.start()
        ref = self.person_ref(AMARA)
        proposal = self.call("pay", ref, "1", "--for", "postage")
        confirm = self.confirm(self.assert_ok(proposal))
        self.assert_ok(confirm)
        for result in (proposal, confirm, self.call("ledger"), self.call("history"), self.call("brief"),
                       self.call("people"), self.call("ledger", json_mode=False),
                       self.call("history", json_mode=False)):
            with self.subTest(command=result.cmd[-2:]):
                self.assert_ok(result)
                self.assert_no_hidden_leaks(result, forbidden=(AMARA, "Amara Ndiaye"))
        self.assertIn(ref, [p["ref"] for p in self.ok("people")["people"]])

    def test_12_jobs_do_not_publish_unmet_resident_ids(self):
        self.start()
        for json_mode in (True, False):
            with self.subTest(json_mode=json_mode):
                result = self.call("job", "list", json_mode=json_mode)
                self.assert_ok(result)
                self.assert_no_hidden_leaks(result, forbidden=("sunniva-achebe", "harun-taleb",
                                                              "captain-oyelaran", "sanaa-haddad"))

    def test_12_guessing_an_unseen_ref_does_not_identify_it(self):
        self.start()
        ref = self.person_ref("dov-amadi")
        for args in (("pay", ref, "1", "--for", "postage"), ("heir", "name", ref),
                     ("talk", ref, "--topic", "work")):
            with self.subTest(args=args):
                result = self.call(*args)
                self.assert_no_hidden_leaks(result, forbidden=("Dov Amadi", "dov-amadi"))
                self.assert_refused(result)

    def test_12_death_notice_keeps_cause_and_estate_private(self):
        self.start(death("1m", "$applicant"))
        response = self.call("wait", "1m", "--through")
        self.assert_ok(response)
        for result in (response, self.call("history"), self.call("brief"), self.call("ledger"),
                       self.call("history", json_mode=False)):
            self.assert_ok(result)
            self.assert_no_hidden_leaks(result, forbidden=("private medical detail", "estate_remainder",
                                                          "estate_destination", "debts_paid"))
        notice = self.ok("history", "--search", "Tunde Bhatt")["events"]
        self.assertTrue(notice)
        self.assertNotIn("145", str([e["payload"] for e in notice]))

    def test_13_recast_guard_covers_fallback_claims(self):
        for seed in (1, 4):
            with self.subTest(seed=seed):
                self.start(seed=seed, recast=True)
                roles = self.world()["situations"][SEAL]["bindings"]
                self.ok("move", roles["bunks"]["id"])
                reply = self.call("talk", roles["former_hand"]["id"], "--topic", "door")
                self.assert_ok(reply)
                fact = roles["leak_fact"]["id"]
                self.assert_no_hidden_leaks(reply, forbidden=(fact, "0.2 kPa", "leaks in vacuum"))
                self.assert_refused(self.call("why", fact))

    def test_13_action_cannot_bypass_a_conversation_refusal(self):
        self.start()
        self.ok("move", "old-company-decks-3")
        reply = self.call("talk", "dov", "--topic", "door readings clause")
        self.assert_ok(reply)
        self.assert_no_hidden_leaks(reply, forbidden=("0.2 kPa", "leaks in vacuum", "1,400"))
        facts = ("pm-seal-leaking-vacuum", "pm-dov-holds-readings", "pm-dov-silence-clause")
        for fact in facts:
            self.assert_refused(self.call("why", fact))
        action = self.call("act", "talk-former-hand")
        if action.returncode == 0:
            action = self.confirm(self.assert_ok(action))
        self.assertIn(action.returncode, (0, 2))
        self.assert_no_hidden_leaks(action, forbidden=facts)
        known = {c["fact"] for c in self.public()["known_facts"]}
        self.assertFalse(known.intersection(facts), known)
        # A real introduction should still open the route.
        self.ok("talk", "dov", "--topic", "Wanjiru door")
        self.ok("why", facts[0])

    def test_15_latest_privacy_wins_across_spellings_and_replay(self):
        fact = "pm-door-inspected-clean"

        def update(after, private):
            return pressure(after, {"type": "learn_fact", "who": "$player", "fact": fact,
                                    "source": "told_by:$applicant", "keep_source_private": private})

        self.start(update("10m", True), update("20m", False), update("30m", True))
        self.ok("talk", "tunde", "--topic", "door")
        self.assertIn("tunde", self.ok("why", fact)["chain"][-1]["source"].lower())
        for i, private in enumerate((True, False, True), 1):
            self.wait("10m")
            self.ok("rebuild")
            sources = [c["source"] for c in self.ok("why", fact)["chain"]]
            sources.extend(c["source"] for c in self.public()["known_facts"] if c["fact"] == fact)
            with self.subTest(update=i):
                self.assertTrue(sources)
                for source in sources:
                    self.assertEqual("tunde" in source.lower(), not private, sources)
