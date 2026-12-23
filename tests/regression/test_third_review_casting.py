"""Finding 14. Runtime reachability at both berths, including a displaced applicant."""

import json

from tests.regression.third_review import CONTENT, MARGIN, SEAL, TUNDE, ReviewCase, pressure


class TestCasting(ReviewCase):
    def test_14_each_cast_allows_an_actual_warning_before_signing(self):
        # Isolate meeting feasibility from the former hand's disclosure rules.
        reading = pressure("1m", {"type": "learn_fact", "who": "$player", "fact": "$leak_fact",
                                  "source": "document:pressure-test"})
        for seed in (1, 2, 6):
            with self.subTest(seed=seed):
                self.start(reading, seed=seed, recast=True)
                roles = self.world()["situations"][SEAL]["bindings"]
                applicant = roles["applicant"]["id"]
                berth = roles["berth"]["id"]
                self.ok("move", "docks-concourse")
                self.ok("move", berth)
                self.ok("why", roles["leak_fact"]["id"])
                minute = self.public()["game_minute"]
                # Try the starts of authored visits plus possible special visits
                # around the 12:15–13:00 interview, leaving ten minutes to warn.
                resident = json.loads((CONTENT / "people" / f"{applicant}.json").read_text())
                candidates = {minute, 325, 355, 359}
                for slot in resident["schedule"]:
                    if slot["place"] == berth:
                        h, m = map(int, slot["from"].split(":"))
                        candidates.add(h * 60 + m - 410)  # Start at 06:50
                for target in sorted(t for t in candidates if minute <= t < 360):
                    if target > minute:
                        minute = self.wait(f"{target - minute}m")["game_minute"]
                    people = self.ok("people", storyteller=True)["people"]
                    if applicant in {p["id"] for p in people}:
                        self.do("act", "warn-applicant")
                        self.assertLess(self.public()["game_minute"], 370)
                        self.ok("why", roles["applicant_fact"]["id"])
                        break
                else:
                    self.fail(f"{applicant} could not be warned at {berth} before the 13:00 signing")

    def test_14_absent_applicant_cannot_sign_remotely(self):
        # A world event keeps Tunde at the counter through the entire interview.
        away = {"type": "person_move", "person": "$applicant", "to": "$counter", "until": "2h"}
        self.start(pressure("360m", away))
        self.wait("369m")
        present = self.ok("people", storyteller=True)["people"]
        self.assertIn(TUNDE, [p["id"] for p in present])
        self.wait("2m")
        self.assertNotIn(TUNDE, self.world()["ships"][MARGIN]["crew"])
        signed = [c for c in self.ok("contract", "show", storyteller=True)["contracts"]
                  if TUNDE in c["parties"] and MARGIN in c["parties"]
                  and c["status"] in ("signed", "active")]
        self.assertFalse(signed)
