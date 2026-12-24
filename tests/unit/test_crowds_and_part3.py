"""Unit tests for Part 3: public crowds, crowd bystanders, recap sentences, and repeat_reply time-neutrality."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

from methuselah.cli import _format_text
from methuselah.crowds import crowd_for_place
from methuselah.engine import Engine
from methuselah.operations import RefusalError
from methuselah.recap import format_talk_summary_sentence
from tests.scratch import cleanup_scratch, make_test_scratch


REPO_ROOT = Path(__file__).resolve().parents[2]


class TestCrowdsAndPart3(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = make_test_scratch(self.id())
        self.save_path = self.scratch / "part3.db"

    def tearDown(self) -> None:
        cleanup_scratch(self.scratch)

    def test_docks_concourse_at_0655_weekday_has_crowd_in_look_people_and_scene(self) -> None:
        with Engine(str(self.save_path)) as eng:
            eng.new_campaign(seed=1, player_name="Alex", clock_mode="test", sealed=True)
            eng.wait("1m")
            eng.move("docks-concourse")
            # Now Tue 14 Aug 2260, 06:55 at Docks Concourse
            ppl = eng.people()
            lk = eng.look()
            sc = eng.scene()

            self.assertEqual(ppl["place"], "docks-concourse")
            self.assertEqual(ppl["people"], [])
            self.assertIn("crowd", ppl)
            self.assertEqual(ppl["crowd"]["level"], "busy")
            self.assertEqual(ppl["crowd"]["hour_band"], "early_shift")
            self.assertTrue(ppl["crowd"]["summary"])

            ppl_text = _format_text("people", ppl)
            self.assertNotIn("Nobody else is here.", ppl_text)
            self.assertIn(ppl["crowd"]["summary"], ppl_text)

            self.assertIn("crowd", lk)
            self.assertEqual(lk["crowd"]["summary"], ppl["crowd"]["summary"])
            lk_text = _format_text("look", lk)
            self.assertIn("Crowd:", lk_text)
            self.assertIn(lk["crowd"]["summary"], lk_text)

            self.assertIn("crowd", sc)
            self.assertEqual(sc["crowd"]["summary"], ppl["crowd"]["summary"])

    def test_crowd_never_repeats_same_line_twice_in_a_week_for_any_place(self) -> None:
        band_hours = ("06:55", "10:00", "13:30", "17:00", "20:30", "02:15")
        with Engine(str(self.save_path)) as eng:
            eng.new_campaign(seed=7, player_name="Alex", clock_mode="test", sealed=True)
            places = eng.conn.execute("SELECT * FROM places ORDER BY id ASC").fetchall()
            self.assertGreaterEqual(len(places), 17)

            for pl in places:
                seen_in_week: list[str] = []
                for day in range(14, 21):  # 7 consecutive days: Tue 14 Aug .. Mon 20 Aug 2260
                    for hhmm in band_hours:
                        sim_t = f"2260-08-{day:02d}T{hhmm}:00Z"
                        c = crowd_for_place(eng.conn, pl, sim_t)
                        if c is not None:
                            seen_in_week.append(c["summary"])
                self.assertEqual(
                    len(seen_in_week),
                    len(set(seen_in_week)),
                    f"Place {pl['id']} repeated a crowd line within a 7-day week!",
                )
                self.assertGreaterEqual(len(seen_in_week), 12, f"Place {pl['id']} had too few open slots")
                if pl["id"] == "docks-concourse":
                    self.assertEqual(len(seen_in_week), 42)

            # Closed place (Port Office at 02:15) returns no crowd
            port_office = next(p for p in places if p["id"] == "port-office")
            self.assertIsNone(crowd_for_place(eng.conn, port_office, "2260-08-14T02:15:00Z"))

    def test_invented_crowd_bystander_uses_detail_rules_and_never_touches_core_tables(self) -> None:
        with Engine(str(self.save_path)) as eng:
            eng.new_campaign(seed=1, player_name="Alex", clock_mode="test", sealed=True)
            eng.move("docks-concourse")

            before_people = eng.conn.execute("SELECT COUNT(*) FROM people").fetchone()[0]
            before_ledger = eng.conn.execute("SELECT COUNT(*) FROM ledger_entries").fetchone()[0]
            before_contracts = eng.conn.execute("SELECT COUNT(*) FROM contracts").fetchone()[0]
            before_facts = eng.conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0]

            # Safe invented passerby succeeds and surfaces in look, people, scene, and detail list
            added = eng.add_person_detail(
                "bystander",
                subject="habits",
                text="Maro, an off-watch tug hand who taps the lift frame twice before stepping in.",
            )
            self.assertEqual(added["bystander_place"], "docks-concourse")
            self.assertFalse(added["duplicate"])

            # Unsafe invented bystander (money/ship/crime/other resident) is refused cleanly
            for bad_text in (
                "An off-watch clerk who owes 40 scrip on a loan.",
                "A passerby who saw Patient Margin leaking.",
                "A friend who says Wanjiru Lindqvist keeps a secret ledger.",
            ):
                with self.assertRaises(RefusalError):
                    eng.add_person_detail("bystander", subject="small_talk", text=bad_text)

            # Core engine tables remain untouched
            self.assertEqual(eng.conn.execute("SELECT COUNT(*) FROM people").fetchone()[0], before_people)
            self.assertEqual(eng.conn.execute("SELECT COUNT(*) FROM ledger_entries").fetchone()[0], before_ledger)
            self.assertEqual(eng.conn.execute("SELECT COUNT(*) FROM contracts").fetchone()[0], before_contracts)
            self.assertEqual(eng.conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0], before_facts)

            # Surfaces in look, people, scene, and persists across rebuild
            lk = eng.look()
            sc = eng.scene()
            ppl = eng.people()
            self.assertEqual(len(lk["crowd"]["bystanders"]), 1)
            self.assertIn("Maro", lk["crowd"]["bystanders"][0]["text"])
            self.assertEqual(lk["crowd"]["bystanders"], sc["crowd"]["bystanders"])
            self.assertEqual(lk["crowd"]["bystanders"], ppl["crowd"]["bystanders"])

            eng.rebuild()
            sc_after = eng.scene()
            self.assertEqual(len(sc_after["crowd"]["bystanders"]), 1)
            self.assertIn("Maro", sc_after["crowd"]["bystanders"][0]["text"])

    def test_recap_talk_sentence_is_grammatical_for_sentences_and_noun_topics(self) -> None:
        s1 = format_talk_summary_sentence(
            "Wanjiru Lindqvist",
            "I am new here, how are you this morning?",
            when_short="Tue 14 Aug 2260, 06:51",
        )
        self.assertNotIn("about I am new here", s1)
        self.assertEqual(
            s1,
            'Spoke with Wanjiru Lindqvist, saying "I am new here, how are you this morning?" (Tue 14 Aug 2260, 06:51).',
        )

        s2 = format_talk_summary_sentence(
            "Wanjiru Lindqvist",
            "Patient Margin",
            when_short="Tue 14 Aug 2260, 06:51",
        )
        self.assertEqual(
            s2,
            "Spoke with Wanjiru Lindqvist about Patient Margin (Tue 14 Aug 2260, 06:51).",
        )

        # End-to-end recap check after direct CLI-style talk without `record`
        with Engine(str(self.save_path)) as eng:
            eng.new_campaign(seed=1, player_name="Alex", clock_mode="test", sealed=True)
            eng.talk("kettle", topic="I am new here, how are you this morning?")
            rec = eng.recap()
            joined = " ".join(rec["sentences"])
            self.assertNotIn("about I am new here", joined)
            self.assertIn('saying "I am new here, how are you this morning?"', joined)

    def test_all_residents_repeat_reply_avoid_hardcoded_short_elapsed_time(self) -> None:
        bad_time_re = re.compile(
            r"\b(?:a\s+minute\s+ago|a\s+moment\s+ago|minutes?\s+ago|just\s+now|"
            r"once\s+today|since\s+you\s+sat\s+down|just\s+read\s+you|strapping\s+the\s+pouch)\b",
            re.IGNORECASE,
        )
        people_dir = REPO_ROOT / "content" / "people"
        files = sorted(people_dir.glob("*.json"))
        self.assertGreaterEqual(len(files), 25)
        offenders: list[str] = []
        for fp in files:
            data = json.loads(fp.read_text(encoding="utf-8"))
            rr = str(data.get("repeat_reply") or "")
            if bad_time_re.search(rr):
                offenders.append(f"{fp.name}: {rr!r}")
        self.assertEqual(offenders, [], f"repeat_reply hardcodes short elapsed time: {offenders}")

    def test_crowds_and_bystanders_keep_paired_save_parity(self) -> None:
        save_a = self.scratch / "pair_a.db"
        save_b = self.scratch / "pair_b.db"
        with Engine(str(save_a)) as eng_a, Engine(str(save_b)) as eng_b:
            eng_a.new_campaign(seed=1, player_name="Alex", clock_mode="test", sealed=True)
            eng_b.new_campaign(seed=1, player_name="Alex", clock_mode="test", sealed=True)
            # Strip all hidden situations/facts from save_b to create a secret-free paired save
            eng_b.conn.execute("DELETE FROM situations")
            eng_b.conn.execute("DELETE FROM knowledge_claims WHERE fact_id IN (SELECT id FROM facts WHERE visibility = 'system')")
            eng_b.conn.execute("DELETE FROM facts WHERE visibility = 'system'")
            eng_b.conn.commit()

            for eng in (eng_a, eng_b):
                eng.wait("1m")
                eng.move("docks-concourse")
            self.assertEqual(eng_a.people(), eng_b.people())
            self.assertEqual(eng_a.look(), eng_b.look())
            self.assertEqual(eng_a.scene(), eng_b.scene())

            for eng in (eng_a, eng_b):
                eng.add_person_detail(
                    "bystander",
                    subject="tastes",
                    text="Kira, a ring courier who always carries a dented ginger-tea flask.",
                )
            self.assertEqual(eng_a.people(), eng_b.people())
            self.assertEqual(eng_a.look(), eng_b.look())
            self.assertEqual(eng_a.scene(), eng_b.scene())


if __name__ == "__main__":
    unittest.main()
