"""Unit tests reproducing all seven Round-5 playtest faults (Iris & Rafe) before fixing."""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from methuselah.engine import Engine
from methuselah.machinery_filter import check_machinery_leak, strip_machinery_notes
from methuselah.operations import RefusalError
from tests.scratch import cleanup_scratch, make_test_scratch

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTENT_DIR = REPO_ROOT / "content"


class TestRound5PlaytestFixes(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = make_test_scratch(self.id(), "round5")
        self.save = self.scratch / "game.db"

    def tearDown(self) -> None:
        cleanup_scratch(self.scratch)

    def _new(self, seed: int = 82, *, player: str = "Iris", sealed: bool = True) -> Engine:
        eng = Engine(self.save)
        eng.new_campaign(
            seed=seed,
            player_name=player,
            content_dir=CONTENT_DIR,
            clock_mode="test",
            sealed=sealed,
        )
        return eng

    def test_01_board_cards_tied_to_real_world_items_and_come_down_when_taken_or_past(self) -> None:
        """Fault 1: Board cards must tie to real items/events at walkable places and update or come down when taken/past."""
        with self._new(seed=82, player="Iris", sealed=True) as eng:
            # Move to Docks Concourse and inspect the full board
            eng.move("docks-concourse")
            b0 = eng.board("docks-concourse")
            by_id = {p.get("id"): p for p in b0["postings"] if p.get("id")}
            # Check all community postings in content have real target_place & lifecycle
            raw_postings = json.loads((CONTENT_DIR / "boards" / "community_postings.json").read_text(encoding="utf-8"))
            self.assertTrue(raw_postings)
            for item in raw_postings:
                self.assertTrue(item.get("target_place"), f"Posting {item['id']} missing target_place")
                has_life = (
                    item.get("active_hours") is not None
                    or item.get("schedule_kind") in ("daily", "weekly", "once")
                )
                self.assertTrue(has_life, f"Posting {item['id']} missing lifecycle/time grounding")

            # Walk to The Third Watch at Vesta's target_place -> book must ACTUALLY be there!
            book_def = next(p for p in raw_postings if p["id"] == "found-harbor-mystery")
            target_place = book_def["target_place"]
            eng.move(target_place)
            lk = eng.look()
            items_here = lk.get("board_items_here") or []
            self.assertTrue(
                any(it.get("id") == "found-harbor-mystery" for it in items_here),
                f"Expected found-harbor-mystery to physically exist at {target_place}: {lk}",
            )

            # Claim the book -> disappears from target_place, board card updates with who took it & when
            claimed = eng.claim_board_item("found-harbor-mystery")
            self.assertTrue(claimed.get("claimed"), claimed)
            lk_after = eng.look()
            self.assertFalse(
                any(it.get("id") == "found-harbor-mystery" for it in (lk_after.get("board_items_here") or [])),
                "Book must no longer sit at the desk after being taken",
            )
            b_after = eng.board("docks-concourse")
            book_cards = [p for p in b_after["postings"] if p.get("id") == "found-harbor-mystery"]
            self.assertTrue(book_cards, "Within 24h, claimed found-item card should note who took it and when")
            self.assertIn("Iris", book_cards[0]["text"])
            self.assertEqual(book_cards[0].get("status"), "claimed")

            # Wait 30 hours -> claimed card comes down completely, and expired one-time postings come down too
            eng.wait("30h", through=True)
            b_later = eng.board("docks-concourse")
            self.assertFalse(
                any(p.get("id") == "found-harbor-mystery" for p in b_later["postings"]),
                "Claimed card must come down after the notice window",
            )

            # Wait 10 days -> one-time messages/sales/warnings/complaints/thanks/rooms must have expired & come down
            eng.wait("10d", through=True)
            b_far = eng.board("docks-concourse")
            for p in b_far["postings"]:
                pid = p.get("id")
                if not pid:
                    continue
                spec = next((x for x in raw_postings if x["id"] == pid), None)
                if spec is not None:
                    self.assertIn(
                        spec.get("schedule_kind"),
                        ("daily", "weekly"),
                        f"Non-recurring posting {pid} ({spec.get('category')}) lingered 11+ days without coming down!",
                    )
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=False)["ok"])

    def test_02_board_request_and_appointment_places_all_resolve_to_walkable_places(self) -> None:
        """Fault 2: Every place named in board, request, and appointment content must resolve to a walkable place."""
        from methuselah.navigation import validate_board_and_appointment_places

        errs, stats = validate_board_and_appointment_places(CONTENT_DIR)
        self.assertEqual(errs, [], f"Board/request/appointment place reachability errors: {errs}")
        self.assertGreaterEqual(stats["board_postings_checked"], 20)
        self.assertGreaterEqual(stats["requests_checked"], 10)

        # Verify Jorgen's paperback swap explicitly names a real walkable place (Middle Rings Plaza)
        jorgen = json.loads((CONTENT_DIR / "people" / "jorgen-maki.json").read_text(encoding="utf-8"))
        req = next(r for r in jorgen["requests"] if r["id"] == "jorgen-paper-book")
        self.assertIn("Middle Rings Plaza", req["pitch"])

        # Synthetic bad board posting pointing to unreachable/phantom place must be caught
        bad_dir = self.scratch / "bad-content"
        (bad_dir / "places").mkdir(parents=True)
        (bad_dir / "boards").mkdir(parents=True)
        (bad_dir / "people").mkdir(parents=True)
        (bad_dir / "places" / "a.json").write_text(
            json.dumps({"id": "docks-concourse", "name": "Docks Concourse", "exits": []}),
            encoding="utf-8",
        )
        (bad_dir / "boards" / "community_postings.json").write_text(
            json.dumps([{
                "id": "bad-book",
                "category": "lost_and_found",
                "places": ["docks-concourse"],
                "target_place": "phantom-locker-room",
                "title": "Ghost book",
                "text": "Ask at the Deck 3 steward locker or Occator Works bench 4.",
                "signed": "Ghost",
            }]),
            encoding="utf-8",
        )
        bad_errs, _ = validate_board_and_appointment_places(bad_dir)
        self.assertTrue(bad_errs, "Validator must catch phantom target_place and unreachable place mentions")

    def test_03_known_request_away_from_npc_is_not_unknown_request_and_no_engine_error_reaches_player(self) -> None:
        """Fault 3: Known request away from NPC gives plain in-world reason (not 'Unknown request'), and error text never leaks."""
        with self._new(seed=82, player="Iris", sealed=True) as eng:
            # Advance to Day 4 morning window (08:30) when Jorgen is on Deck 3 and notice his paperback request
            eng.wait("4d", through=True)
            eng.wait("1h40m", through=True)
            eng.move("old-company-decks-3")
            lk = eng.look()
            jorgen_ref = next(
                p["ref"] for p in lk["people"] if "paper book" in (p.get("description") or "").lower() or p.get("id") == "jorgen-maki"
            )
            eng.talk(jorgen_ref, topic="book")
            reqs = eng.list_requests()["requests"]
            self.assertTrue(any(r["id"] == "jorgen-paper-book" for r in reqs), reqs)

            # Walk away to Deck 1 (exact Iris T40 state) and try `request do jorgen-paper-book`
            eng.move("old-company-decks-1")
            with self.assertRaises(RefusalError) as ctx:
                eng.propose_request_do("jorgen-paper-book")
            msg = str(ctx.exception)
            self.assertNotEqual(msg.strip().lower(), "unknown request")
            self.assertIn("Deck 3", msg)

            # Unseen request MUST still refuse uniformly with "Unknown request" (7a secrecy preserved!)
            with self.assertRaises(RefusalError) as ctx_unseen:
                eng.propose_request_do("wanjiru-dried-chili")
            self.assertEqual(str(ctx_unseen.exception), "Unknown request")

        # Machinery filter must catch raw engine error phrasing and clean it without claiming success
        iris_t40 = (
            "Middle Rings Plaza is still ten minutes further on, and Jorgen's paperback swap did not go through—"
            "it was refused as an unknown request, so no book was picked up and no scrip was spent."
        )
        self.assertIsNotNone(check_machinery_leak(iris_t40))
        cleaned = strip_machinery_notes(iris_t40)
        self.assertNotIn("unknown request", cleaned.lower())
        self.assertIn("did not go through", cleaned.lower())
        self.assertIn("no book was picked up", cleaned.lower())

        for raw in (
            "That action failed: Unknown recipient.",
            "The command returned Unknown action for that.",
            "Blocked by runner: missing --agree.",
        ):
            self.assertIsNotNone(check_machinery_leak(raw), f"Should flag: {raw}")

    def test_04_oyelaran_does_not_promise_unbacked_wage_move_or_repeat_stale_lines(self) -> None:
        """Fault 4: Oyelaran must not promise to move the wage without moving it, nor repeat stale honest-ship/wage lines."""
        with self._new(seed=81, player="Rafe", sealed=False) as eng:
            # Learn about Patient Margin, then pull public filing & yard quote, file caveat with Tomas
            eng.talk("tunde-bhatt", topic="berth")
            eng.wait("80m", through=True)
            eng.move("port-office")
            p_f = eng.propose_act("check-public-filing")
            eng.confirm(p_f["proposal_id"], by_player="Pull the public filing")
            eng.move("repair-yard")
            eng.talk("petra-solis", topic="Patient Margin door seal quote")
            eng.move("port-office")
            eng.show_fact("pressurized dock", to_person="tomas-vermeer")
            eng.wait("55m", through=True)

            # Tell Tunde so he walks off the berth
            eng.move("docks-concourse")
            eng.show_fact("pressurized dock", to_person="tunde-bhatt")

            # Wait until Oyelaran is back on Berth 14 (12:00+) and confront him
            eng.wait("2h30m", through=True)
            eng.move("berth-14")
            t1 = eng.talk("captain-oyelaran", act="tell", topic="Tunde folded his slip. The board dropped clean. Your seal is nineteen hundred.")
            # After confronting Oyelaran when the board dropped clean & hands walked off,
            # the wage must ACTUALLY have moved on the berth job (no empty "I'll move it later" promise!)
            job_row = eng.conn.execute("SELECT pay FROM jobs WHERE id = 'patient-margin-general-hand'").fetchone()
            self.assertGreater(int(job_row["pay"]), 1400, f"Wage stayed at {job_row['pay']} after Oyelaran confrontation: {t1}")

            # Asking again or saying goodbye must NOT repeat the same canned line or re-fire captain_confronted
            t2 = eng.talk("captain-oyelaran", act="ask", topic="So what is posted on the board now?")
            t3 = eng.talk("captain-oyelaran", act="say_goodbye", topic="Fourteen hundred is still up. I'm off your apron.")
            self.assertFalse(t3.get("record_reactions"), "say_goodbye must not re-fire captain_confronted reactions")
            t1_says = " ".join(x.get("says", "") for x in (t1.get("topics") or []))
            t2_says = " ".join(x.get("says", "") for x in (t2.get("topics") or []))
            self.assertNotIn("honest ship", t2_says.lower())
            self.assertNotIn("tight margins", t2_says.lower())
            if t1_says and t2_says:
                self.assertNotEqual(t1_says.strip(), t2_says.strip(), "Oyelaran repeated exact same contradiction speech")

    def test_05_resume_recap_carries_recorded_personal_moments_without_duplicating_last_turn(self) -> None:
        """Fault 5: Resume recap must carry recorded personal moments (cranes, lighthouse cook, Ravi) without duplicating turns."""
        with self._new(seed=82, player="Iris", sealed=True) as eng:
            # Visit Deck 3, meet Jorgen and Ravi, record details and quiet exchange
            eng.move("old-company-decks-3")
            lk3 = eng.look()
            jorgen_ref = next(p["ref"] for p in lk3["people"] if "paper book" in (p.get("description") or "").lower())
            eng.talk(jorgen_ref, topic="What are you reading?")
            eng.add_person_detail(
                "Jorgen Maki",
                subject="ordinary_objects",
                text="Reads a dog-eared paperback about a lighthouse relief cook fighting damp flour.",
            )
            eng.add_person_detail(
                "bystander",
                subject="ordinary_objects",
                text="Three anonymous scrap-paper cranes sit on the Deck 3 shower lint trap.",
            )
            # Meet Ravi and record the quiet minute
            eng.wait("15m", through=True)
            lk3b = eng.look()
            ravi_candidates = [p["ref"] for p in lk3b["people"] if p.get("name") != "Jorgen Maki" and "anxious" in (p.get("description") or "").lower()]
            self.assertTrue(ravi_candidates, lk3b["people"])
            eng.talk(ravi_candidates[0], act="sit_quietly", topic="Not asking about the receipts. Just a quiet minute.")
            eng.record(
                with_person="Ravi Deshmukh",
                player_said="Just a quiet minute over burnt black tea.",
                npc_said="Ravi sets the receipts down and talks about the corridor hum and pod 3-14's quiet latch.",
                act="sit_quietly",
            )

            # Return to Wanjiru's Counter and log two simultaneous records from Turn 20 (Wanjiru + Amara)
            eng.move("wanjiru-counter")
            eng.wait("30m", through=True)
            lk_w = eng.look()
            wanjiru_ref = next(p["ref"] for p in lk_w["people"] if "watchful" in (p.get("description") or "").lower())
            eng.talk(wanjiru_ref, topic="Found the deck and didn't ruin anything.")
            same_player = "Wanjiru, I found the deck. You with the satchel, one sentence."
            same_narr = "Wanjiru nods by the kettle; Amara straightens her satchel strap."
            eng.record(with_person="Wanjiru Lindqvist", player_said=same_player, npc_said=same_narr)
            eng.record(with_person="Wanjiru Lindqvist", player_said=same_player, npc_said=same_narr)

            recap = eng.recap()
            blob = json.dumps(recap).lower()
            self.assertTrue(recap.get("moments"), f"Recap missing personal moments list: {recap}")
            self.assertIn("lighthouse relief cook", blob)
            self.assertIn("paper cranes", blob)
            self.assertIn("ravi", blob)
            # Duplicate identical exchanges in `doing` should be collapsed
            dup_count = sum(1 for line in (recap.get("doing") or []) if same_player[:40].lower() in line.lower())
            self.assertLessEqual(dup_count, 1, f"Duplicate Turn 20 exchange in recap.doing: {recap.get('doing')}")

    def test_06_already_told_life_detail_not_offered_again_as_new(self) -> None:
        """Fault 6: Once a resident's life detail (e.g. Wanjiru's tea towel / red-thread rag) is offered, never offer it again."""
        with self._new(seed=82, player="Iris", sealed=True) as eng:
            lk = eng.look()
            w_ref = next(p["ref"] for p in lk["people"] if "watchful" in (p.get("description") or "").lower())
            # Trigger Wanjiru's refusal_beat twice in the same conversation (so beat 2 fires offer_subject complaint)
            eng.talk(w_ref, act="ask", topic="What do you cook when nobody is asking?")
            t2 = eng.talk(w_ref, act="ask", topic="Who do you lend to, when you lend?")
            rb2 = t2.get("refusal_beat") or {}
            self.assertEqual(rb2.get("kind"), "offer_subject", t2)
            first_subj = rb2.get("subject")
            self.assertEqual(first_subj, "complaint")
            self.assertIn("tea towel", (rb2.get("cue") or "").lower())

            # Walk away and come back later (new conversation refusal counter resets to 0)
            eng.move("docks-concourse")
            eng.wait("20m", through=True)
            eng.move("wanjiru-counter")
            eng.talk("Wanjiru Lindqvist", act="ask", topic="What private recipe do you keep?")
            t4 = eng.talk("Wanjiru Lindqvist", act="ask", topic="Who do you lend to, when you lend?")
            rb4 = t4.get("refusal_beat") or {}
            # Must NOT offer `complaint` (towels) a second time!
            self.assertEqual(rb4.get("kind"), "offer_subject", t4)
            self.assertNotEqual(
                (rb4.get("kind"), rb4.get("subject")),
                ("offer_subject", "complaint"),
                f"Wanjiru re-offered already-told complaint (towels) as new: {rb4}",
            )
            self.assertNotIn("tea towel", (rb4.get("cue") or "").lower())

    def test_07_prompt_and_filter_prevent_ending_turns_with_unsolicited_job_menu(self) -> None:
        """Fault 7: Prompt must forbid ending turns in a menu of jobs/choices and filter must catch unsolicited menu endings."""
        from methuselah.machinery_filter import check_menu_ending
        from tools.play import COMMAND_PROTOCOL, PROMPT_SECTION_BUDGETS

        # Prompt protocol must explicitly forbid menu endings and stay lean
        self.assertIn("menu", COMMAND_PROTOCOL.lower())
        self.assertLess(len(COMMAND_PROTOCOL), PROMPT_SECTION_BUDGETS["total_target"] // 3)

        # Rafe T40's menu ending when he did NOT ask for a list of options must be flagged
        rafe_t40_player = "Strap the bladder whole next, while twelve a tonne is still the number. Don't torch the manifold."
        rafe_t40_narr = (
            "It is 01:57. The twelve-tonne ice bladder sits strapped intact against Second Thought.\n\n"
            "Still open beside it: the forward manifold—seventy minutes bleeding and unbolting carefully, "
            "or thirty-five straight through with the torch—or a six-hour burn back to Ceres."
        )
        self.assertIsNotNone(check_menu_ending(rafe_t40_narr, player_line=rafe_t40_player))

        # When the player explicitly asks what work/options are open, listing options is allowed
        self.assertIsNone(
            check_menu_ending(
                rafe_t40_narr,
                player_line="What options are still open right now?",
            )
        )
        # Normal grounded scene ending is never flagged
        self.assertIsNone(
            check_menu_ending(
                "It is 01:57. The twelve-tonne ice bladder sits strapped intact against Second Thought. "
                "Over the loop, Sanaa stays plain. \"Can't lay out the deductions from here,\" she says.",
                player_line=rafe_t40_player,
            )
        )

    def test_08_playcheck3_wanjiru_dried_chili_at_concourse_not_unknown_request(self) -> None:
        """Playcheck 3 #1 (s301 T26) & Rematch #8a: Running request do wanjiru-dried-chili on Docks Concourse works cleanly at the spice bin."""
        with self._new(seed=301, player="Alex", sealed=True) as eng:
            # Raise wanjiru-dried-chili at Wanjiru's Counter during her active window
            eng.wait("8h30m", through=True)  # 15:20
            lk = eng.look()
            w_ref = next(p["ref"] for p in lk["people"] if "watchful" in (p.get("description") or "").lower())
            t = eng.talk(w_ref, topic="hello")
            self.assertEqual((t.get("request") or {}).get("id"), "wanjiru-dried-chili")
            # Walk to Docks Concourse (where the spice bin is!) and complete wanjiru-dried-chili directly
            eng.move("docks-concourse")
            prop = eng.propose_request_do("wanjiru-dried-chili")
            self.assertEqual(prop["status"], "pending")
            conf = eng.confirm(prop["proposal_id"], by_player="grab crushed chili from the concourse spice bin for Wanjiru")
            self.assertEqual(conf["status"], "confirmed")

    def test_09_playcheck3_unstaffed_counter_reports_staffing_and_next_hour(self) -> None:
        """Playcheck 3 #2 & Rematch #6: Wanjiru's Counter matches posted hours (05:30-21:30); genuinely unstaffed 24h desks report next_staffed_at."""
        with self._new(seed=305, player="Alex", sealed=True) as eng:
            # At 21:20 (inside 05:30-21:30), Wanjiru's Counter is open AND staffed
            eng.wait("14h30m", through=True)  # 21:20
            sc_open = eng.scene()
            self.assertNotIn("staffing", sc_open["place"], f"Expected staffed counter at 21:20: {sc_open['place']}")
            self.assertTrue(
                any(a.get("kind") == "food" for a in (sc_open.get("available_here") or [])),
                f"Staffed counter should offer meals at 21:20: {sc_open.get('available_here')}",
            )
            # At 21:44 (past 21:30 closing), Wanjiru is gone, counter reports unstaffed with next_staffed_at 05:30
            eng.wait("24m", through=True)  # 21:44
            sc = eng.scene()
            staffing = sc["place"].get("staffing") or {}
            self.assertFalse(staffing.get("staffed", True), f"Expected unstaffed counter at 21:44: {sc['place']}")
            self.assertTrue(staffing.get("next_staffed_at"), f"Missing next_staffed_at: {staffing}")
            self.assertIn("05:30", str(staffing.get("next_staffed_at")))
            # Crowd summary must not falsely claim diners are being served / waiting on bowls when unstaffed
            crowd_sum = str((sc.get("crowd") or {}).get("summary") or "").lower()
            self.assertNotIn("waiting on early bowls", crowd_sum)
            # And available_here must not list a buy-a-bowl offer while unstaffed
            meal_offers = [a for a in (sc.get("available_here") or []) if a.get("kind") == "food"]
            self.assertEqual(meal_offers, [], f"Unstaffed counter should not offer meals: {meal_offers}")

    def test_10_playcheck3_unbooked_talk_plan_survives_resume_in_recap_and_person_memory(self) -> None:
        """Playcheck 3 #3 (s306 T24): Plan agreed in talk (Wednesday 18:00 reading hour) survives resume in recap and person memory."""
        with self._new(seed=306, player="Alex", sealed=True) as eng:
            # Wait to 13:50 so Leocadia is in Middle Rings Plaza (13:30-17:00)
            eng.wait("7h", through=True)
            eng.move("middle-rings-plaza")
            lk = eng.look()
            leo_ref = next(
                p["ref"] for p in lk["people"]
                if "cardigan" in (p.get("description") or "").lower() or p.get("id") == "leocadia-nwosu"
            )
            eng.talk(leo_ref, topic="hello")
            # Record agreeing to Wednesday 18:00 reading hour, then 6 later unrelated exchanges so recent_exchanges scrolls past it
            eng.record(
                with_person="Leocadia Nwosu",
                player_said="Wednesday at 18:00 for the quiet reading hour on Outer Rings Terrace—I'll meet you there.",
                npc_said="Wednesday at 18:00 works well. I'd be glad to go with you to the quiet reading hour.",
                act="invite",
            )
            for idx in range(6):
                eng.record(
                    with_person="Leocadia Nwosu",
                    player_said=f"Nice bench along the inside curve ({idx}).",
                    npc_said=f"The draft stays calmer over here ({idx}).",
                    act="ask",
                )
            recap = eng.recap()
            recap_blob = json.dumps(recap).lower()
            self.assertIn("reading hour", recap_blob, f"Recap forgot agreed reading hour plan: {recap}")
            self.assertIn("wednesday", recap_blob, f"Recap forgot Wednesday plan: {recap}")

            # Person's memory in scene AND talk must still hold agreed_plans even after 6 later exchanges!
            sc = eng.scene()
            leo_scene = next(p for p in sc["people"] if p.get("name") == "Leocadia Nwosu")
            mem = leo_scene.get("memory") or {}
            plans = mem.get("agreed_plans") or []
            self.assertTrue(
                any("reading hour" in str(pl).lower() and "wednesday" in str(pl).lower() for pl in plans),
                f"Leocadia's memory dropped agreed Wednesday reading hour plan: {mem}",
            )

    def test_11_playcheck3_scene_states_first_visit_and_filter_catches_false_back_at(self) -> None:
        """Playcheck 3 #4 (s301 T22, s305 T10): scene.place.first_visit distinguishes first visits from return visits."""
        from methuselah.machinery_filter import check_first_visit_back_error

        with self._new(seed=305, player="Alex", sealed=True) as eng:
            # First visit to Hiring Hall
            eng.move("hiring-hall")
            sc1 = eng.scene()
            self.assertTrue(sc1["place"].get("first_visit"), f"Expected first_visit=True on first arrival: {sc1['place']}")
            self.assertEqual(sc1["place"].get("visit_count"), 1)

            # Filter must flag saying "you're back in the Hiring Hall" on a first visit
            self.assertIsNotNone(
                check_first_visit_back_error(
                    "At 12:51 you're back in the Hiring Hall, where Chidi Okonkwo taps a rolled manifest.",
                    scene_json=sc1,
                )
            )
            self.assertIsNone(
                check_first_visit_back_error(
                    "At 12:51 you reach the Hiring Hall, where Chidi Okonkwo taps a rolled manifest.",
                    scene_json=sc1,
                )
            )

            # Leave and return -> no longer first_visit!
            eng.move("docks-concourse")
            eng.move("hiring-hall")
            sc2 = eng.scene()
            self.assertFalse(sc2["place"].get("first_visit"), f"Expected first_visit=False on return: {sc2['place']}")
            self.assertGreaterEqual(sc2["place"].get("visit_count", 0), 2)
            self.assertIsNone(
                check_first_visit_back_error(
                    "At 13:05 you're back in the Hiring Hall.",
                    scene_json=sc2,
                )
            )


if __name__ == "__main__":
    unittest.main()
