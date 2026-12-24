"""Seventh review reproducing tests: structural consent bypasses in tools/play.py."""

from __future__ import annotations

import unittest

import tools.play as play


class TestSeventhReviewConsent(unittest.TestCase):
    """Confirmed Finding 2 from docs/reviews/2026-12-23-seventh-review.md."""

    def test_02a_situation_resolving_acts_must_require_consent_and_verifier(self) -> None:
        """Finding 2a (HIGH): Irreversible zero-cost <30m situation endings must NOT auto-confirm on player refusal."""
        refusal_line = "Wait, don't do that yet—I'm just looking around."
        ending_acts = [
            {
                "action": "act",
                "action_id": "report-pressurized-inspection",
                "summary": "Report the pressurized-dock inspection and vacuum leak at Port Office",
                "cost": {"money": 0, "minutes": 25},
            },
            {
                "action": "act",
                "action_id": "sign-loan-protect-source",
                "summary": "Ask Captain Oyelaran to sign the 1,900 scrip repair loan without naming source",
                "cost": {"money": 0, "minutes": 15},
            },
            {
                "action": "act",
                "action_id": "file-ethics-audit",
                "summary": "Submit the altered entry to the ethics review box at Civic Registry",
                "cost": {"money": 0, "minutes": 25},
            },
            {
                "action": "act",
                "action_id": "publish-concession-inquiry",
                "summary": "Publish the off-world berth concession inquiry",
                "cost": {"money": 0, "minutes": 20},
            },
        ]
        for prop in ending_acts:
            with self.subTest(action_id=prop["action_id"]):
                allowed, reason = play.check_confirm_allowed(
                    prop,
                    player_line=refusal_line,
                    created_this_turn=True,
                    agree_quote=None,
                    verifier_fn=None,
                )
                self.assertFalse(
                    allowed,
                    f"Situation-ending act {prop['action_id']!r} bypassed consent gate on explicit refusal ({reason})",
                )

    def test_02b_costly_or_irreversible_direct_commands_must_be_guarded(self) -> None:
        """Finding 2b (HIGH): `promise break`, `request fail/refuse`, `apprentice end/train`, and `course drill` must require consent."""
        refusal_line = "No, don't do anything!"
        unguarded_cmds = [
            ["promise", "break", "prom-0001"],
            ["request", "fail", "wanjiru-dried-chili"],
            ["request", "refuse", "wanjiru-dried-chili"],
            ["apprentice", "end", "appr:wanjiru:kash:galley-craft:t0"],
            ["apprentice", "train", "appr:wanjiru:kash:galley-craft:t0"],
            ["course", "drill", "vacuum-safety-cert"],
        ]
        for argv in unguarded_cmds:
            with self.subTest(cmd=" ".join(argv)):
                allowed, reason = play.check_direct_command_allowed(
                    argv,
                    player_line=refusal_line,
                    agree_quote=None,
                    verifier_fn=None,
                )
                self.assertFalse(
                    allowed,
                    f"Direct command {argv!r} bypassed consent gate on explicit refusal ({reason})",
                )


if __name__ == "__main__":
    unittest.main()
