"""Unit tests for Seventeenth additions Point 6 (`methuselah/machinery_filter.py`: the machinery is never heard)."""

from __future__ import annotations

import unittest

from methuselah.machinery_filter import check_machinery_leak, strip_machinery_notes


class TestMachineryFilter(unittest.TestCase):
    def test_catches_and_strips_iris_turn_29_parenthetical_note(self) -> None:
        raw = (
            'The shopkeeper gives a short, dry smile and sets her cup beside a folded rag. '
            '"Tell him the cup doesn\'t ask for a posting," she says.\n\n'
            '(Note: recording a name for this passing shopkeeper did not go through—invented details '
            'for passersby are limited to safe subjects like tastes, habits, minor memories, small talk, '
            'and ordinary objects.)'
        )
        issue = check_machinery_leak(raw)
        self.assertIsNotNone(issue)
        cleaned = strip_machinery_notes(raw)
        self.assertIn("Tell him the cup doesn't ask for a posting", cleaned)
        self.assertNotIn("Note:", cleaned)
        self.assertNotIn("safe subjects", cleaned)
        self.assertNotIn("did not go through", cleaned)
        self.assertIsNone(check_machinery_leak(cleaned))

    def test_catches_internal_ids_and_recording_sentences_but_preserves_in_world_prose(self) -> None:
        leaky = "Tomas logged the line (System: prop-0001 was not recorded by the engine). Cannot record detail for bystander."
        self.assertIsNotNone(check_machinery_leak(leaky))
        cleaned = strip_machinery_notes(leaky)
        self.assertNotIn("prop-0001", cleaned)
        self.assertNotIn("Cannot record detail", cleaned)

        # Normal in-world mention of 'recorded' in a Port Office docket is completely untouched!
        good = "Tomas Vermeer checked the Port Office ledger where the inspection date was recorded last month."
        self.assertIsNone(check_machinery_leak(good))
        self.assertEqual(strip_machinery_notes(good), good)


if __name__ == "__main__":
    unittest.main()
