"""Fifth review regression tests for Finding 9 (appointment lifecycle and player death)."""

from __future__ import annotations

import json
import unittest

from tests.regression.third_review import AMARA, TUNDE, ReviewCase


class TestFifthReviewAppointments(ReviewCase):
    """Confirmed fault 9 from docs/reviews/2026-12-23-fifth-review.md."""

    def try_acts(self, acts: list[dict]) -> dict:
        return self.do("attempt", "--text", "test", "--acts", json.dumps(acts))

    def test_09a_appointment_closes_after_window_ends(self) -> None:
        """Finding 9 (MEDIUM): After the 30-minute meeting window ends, the appointment must close in promises and recap."""
        self.start(seed=1)
        self.try_acts(
            [{"act": "ask", "who": "tunde", "request": "review plans", "meet_place": "berth-14", "meet_in": "1h"}]
        )
        self.ok("move", "berth-14")
        self.wait("52m")  # 07:50 arrived
        self.wait("40m")  # 08:30 (window ended at 08:20)

        open_promises = [p for p in self.ok("promise", "list")["promises"] if p["status"] == "open"]
        self.assertEqual(open_promises, [], f"Ended appointment remained open in promise list: {open_promises}")

        recap_promises = self.ok("recap").get("promises", [])
        self.assertEqual(recap_promises, [], f"Ended appointment remained open in recap: {recap_promises}")

    def test_09b_resident_is_not_summoned_to_meet_deceased_player(self) -> None:
        """Finding 9 (MEDIUM): If the player dies before an accepted meeting, the resident must not show up for them."""
        self.start(seed=1)
        self.ok("talk", "amara", "--topic", "hello")
        self.wait("10m")
        self.ok("move", "docks-concourse")
        self.ok("move", "port-office")
        self.do("heir", "name", AMARA)
        self.ok("move", "docks-concourse")
        self.ok("move", "wanjiru-counter")

        self.try_acts(
            [{"act": "ask", "who": "tunde", "request": "review plans", "meet_place": "berth-14", "meet_in": "1h"}]
        )
        self.try_acts([{"act": "die", "hazard": "vacuum"}])
        self.assertEqual(self.public()["player"]["id"], AMARA)

        self.ok("move", "berth-14")
        self.wait("55m")
        here_ids = {p["id"] for p in self.ok("people", storyteller=True)["people"]}
        self.assertNotIn(
            TUNDE,
            here_ids,
            f"Tunde still travelled to Berth 14 to meet deceased Kash: present={here_ids}",
        )


if __name__ == "__main__":
    unittest.main()
