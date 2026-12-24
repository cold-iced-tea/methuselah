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

    def test_bystander_exchanges_remembered_and_common_knowledge_not_repeated_or_overtaken(self) -> None:
        """s305 T18/T28 bystander memory + Marcus/Dee non-repeating/overtaken common knowledge & price speech."""
        save = self.scratch / "bystander-and-ck.db"
        with Engine(str(save)) as eng:
            eng.new_campaign(seed=1, player_name="Dee", clock_mode="test", sealed=True)

            # 1. Bystander exchanges are persisted via `record --with bystander` and surfaced in `scene.crowd.bystander_exchanges` & `recap`
            eng.wait("75m", through=True)
            eng.move("docks-concourse")
            eng.move("hiring-hall")
            eng.add_person_detail(
                "bystander",
                subject="habits",
                text="A spacer in a scuffed grey flight vest chewing a stylus cap beside the boards.",
            )
            rec = eng.record(
                with_person="bystander",
                player_said="Where do you draw a spare tether for Chidi's vacuum course?",
                npc_said="You'll have to get the answer out of whoever's running the course.",
                act="ask",
                subject="vacuum course tether",
            )
            self.assertTrue(rec.get("exchange_id"), rec)
            sc = eng.scene()
            bex = (sc.get("crowd") or {}).get("bystander_exchanges") or []
            self.assertEqual(len(bex), 1, sc.get("crowd"))
            self.assertIn("spare tether", bex[0]["player_said"])
            self.assertIn("whoever's running the course", bex[0]["npc_said"])
            rcp = eng.recap()
            self.assertTrue(
                any("bystander at Hiring Hall" in s for s in rcp.get("sentences", [])),
                rcp.get("sentences"),
            )

            # 2. Common knowledge (`vacuum-safety-cert`) told by Chidi is NOT repeated by Meera or after enrollment!
            chidi_ref = next(p["ref"] for p in sc["people"] if p.get("ref"))
            t1 = eng.talk(chidi_ref, topic="how does the vacuum safety certificate work?", act="ask")
            self.assertTrue(any("280" in str(tp.get("says") or "") for tp in t1.get("topics") or []), t1)

            # Enroll in vacuum-safety-cert so it is overtaken by events
            with eng._write_tx():
                from methuselah.operations import transfer_money
                transfer_money(
                    eng.conn, eng.log, sim_time=eng._current_time(),
                    from_account="wanjiru-lindqvist", to_account="dee", amount=100, description="stipend"
                )
            p_enr = eng.propose_course_enroll("vacuum-safety-cert")
            eng.confirm(p_enr["proposal_id"], by_player="Yes")

            # Now move to Port Office and ask Meera about filing for the vacuum safety certificate -> NO repeated 280 pitch!
            eng.move("docks-concourse")
            eng.move("port-office")
            sc_po = eng.scene()
            meera_ref = next(p["ref"] for p in sc_po["people"] if p.get("ref"))
            t_meera = eng.talk(
                meera_ref,
                topic="I enrolled in the vacuum safety certificate, is there a filing under Dee?",
                act="ask",
            )
            self.assertFalse(
                any("broke nineteen-year-olds" in str(tp.get("says") or "").lower() for tp in t_meera.get("topics") or []),
                f"Stale vacuum-safety-cert pitch repeated by Meera: {t_meera}",
            )

            # 3. Dee visits Deck 3 and returns to Wanjiru's Counter mentioning her bunk -> NO 1,400 price speech!
            eng.move("docks-concourse")
            eng.move("wanjiru-counter")
            eng.move("old-company-decks-3")
            eng.move("wanjiru-counter")
            eng.talk("kettle", topic="hello", act="ask")
            t_bunk = eng.talk("Wanjiru Lindqvist", topic="I found my bunk pod on Deck 3 and I am back now.", act="tell")
            self.assertFalse(
                any("1,400" in str(tp.get("says") or "") for tp in t_bunk.get("topics") or []),
                f"Wanjiru pasted 1,400 price speech over unrelated bunk update: {t_bunk}",
            )
            # Explicit price question STILL gets answered!
            t_price = eng.talk("Wanjiru Lindqvist", topic="How much do noodles and a bunk cost?", act="ask")
            self.assertTrue(
                any("18" in str(tp.get("says") or "") or "6" in str(tp.get("says") or "") for tp in t_price.get("topics") or []),
                t_price,
            )


if __name__ == "__main__":
    unittest.main()
