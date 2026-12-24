"""Unit tests for tools/play.py using deterministic fake models (no network, no /tmp)."""

from __future__ import annotations

import io
import json
import sqlite3
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any

from methuselah.engine import Engine
from tests.scratch import cleanup_scratch, make_test_scratch
from tools.play import (
    PlaySession,
    check_confirm_allowed,
    check_direct_command_allowed,
    load_trimmed_storyteller_guide,
    main as play_main,
    rewrite_by_player,
    transcript_path_for_save,
)
from tools.runtime.models import ModelResponse


def _fake_resp(payload: dict[str, Any] | str, *, wall: float = 0.05, dur: float = 0.03) -> ModelResponse:
    text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    return ModelResponse(
        text=text,
        duration_seconds=dur,
        wall_seconds=wall,
        input_tokens=500,
        output_tokens=60,
        thinking_tokens=20,
        cache_read_tokens=0,
        total_tokens=580,
        raw_meta={"model": "fake-model"},
    )


class ScriptedModel:
    """Deterministic fake model that returns scripted responses or raises errors."""

    def __init__(self, script: list[dict[str, Any] | str | Exception]) -> None:
        self.script = list(script)
        self.prompts: list[str] = []
        self.models: list[str] = []

    def __call__(self, prompt: str, model: str) -> ModelResponse:
        self.prompts.append(prompt)
        self.models.append(model)
        if not self.script:
            raise AssertionError("ScriptedModel ran out of responses")
        nxt = self.script.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return _fake_resp(nxt)


class TestPlayHelpers(unittest.TestCase):
    def test_trimmed_guide_keeps_rules_and_drops_admin_sections(self) -> None:
        guide = load_trimmed_storyteller_guide()
        self.assertIn("## The Turn Loop", guide)
        self.assertIn("## Hard Rules", guide)
        self.assertIn("## Voice", guide)
        self.assertIn("## Resuming After Weeks With No Chat Memory", guide)
        self.assertNotIn("## Starting a Sealed Campaign", guide)
        self.assertNotIn("## Backing Up, Checking, and Unsealing a Save", guide)
        self.assertNotIn("## Short Example Exchange", guide)
        self.assertNotIn("### Worked Example 1", guide)
        self.assertNotIn("```sh", guide)

    def test_rewrite_by_player_always_replaces_model_words(self) -> None:
        argv, replaced = rewrite_by_player(
            ["confirm", "prop-0001", "--by-player", "Sure I totally agree!"],
            "Actual player words",
        )
        self.assertTrue(replaced)
        self.assertEqual(argv, ["confirm", "prop-0001", "--by-player", "Actual player words"])

        argv2, replaced2 = rewrite_by_player(
            ["confirm", "prop-0002", "--by-player=Forged"],
            "Yes, go ahead.",
        )
        self.assertTrue(replaced2)
        self.assertEqual(argv2, ["confirm", "prop-0002", "--by-player", "Yes, go ahead."])

        argv3, replaced3 = rewrite_by_player(["confirm", "prop-0003"], "Deal.")
        self.assertFalse(replaced3)
        self.assertEqual(argv3, ["confirm", "prop-0003", "--by-player", "Deal."])

    def test_confirm_gate_blocks_refusals_questions_and_unagreed_costs(self) -> None:
        pay6 = {
            "proposal_id": "prop-0001",
            "action": "pay",
            "summary": "Pay 6 scrip to person-22 for: bowl of noodles",
            "cost": {"money": 6, "minutes": 0},
        }
        opening = "You stand at a bolted-down noodle counter; bowls are 6 scrip."

        ok, _ = check_confirm_allowed(pay6, "How much are the noodles?", created_this_turn=True, prior_context_text=opening)
        self.assertFalse(ok)

        ok, _ = check_confirm_allowed(pay6, "No, don't buy a bowl of noodles.", created_this_turn=True, prior_context_text=opening)
        self.assertFalse(ok)

        ok, _ = check_confirm_allowed(pay6, "I'll buy a bowl of noodles.", created_this_turn=True, prior_context_text=opening)
        self.assertTrue(ok)

        # Unquoted total (36 scrip when opening only mentioned 18 a night) must wait
        pay36 = {
            "proposal_id": "prop-0002",
            "action": "pay",
            "summary": "Pay 36 scrip for 2 bunk nights",
            "cost": {"money": 36, "minutes": 0},
        }
        ok, _ = check_confirm_allowed(pay36, "I pay for two nights on my bunk.", created_this_turn=True, prior_context_text="bunk 18 a night")
        self.assertFalse(ok)
        ok, _ = check_confirm_allowed(pay36, "Yes, pay the 36 scrip.", created_this_turn=False, prior_context_text="Two nights is 36 scrip.")
        self.assertTrue(ok)

        # Risky attempt must never auto-confirm on the same turn
        dmg = {
            "proposal_id": "prop-0003",
            "action": "attempt",
            "summary": "Improvised attempt: Pry open seal",
            "cost": {"money": 0, "minutes": 10},
            "acts": [{"act": "damage", "target": "Patient Margin", "key": "seal_leak_kpa_hr", "amount": 0.2}],
        }
        ok, _ = check_confirm_allowed(dmg, "I pry open the seal housing.", created_this_turn=True, prior_context_text="")
        self.assertFalse(ok)
        ok, _ = check_confirm_allowed(dmg, "Yes, do it.", created_this_turn=False, prior_context_text="That will damage the seal.")
        self.assertTrue(ok)

        # tell without reveal_source: blocked on question, allowed on explicit command;
        # tell with reveal_source=True: always requires a second confirmation turn
        tell_priv = {
            "proposal_id": "prop-0004",
            "action": "tell",
            "summary": "Disclose note-1 to Wanjiru Lindqvist",
            "cost": {"money": 0, "minutes": 0},
            "reveal_source": False,
        }
        ok, _ = check_confirm_allowed(tell_priv, "Should I tell Wanjiru about the leak?", created_this_turn=True, prior_context_text="")
        self.assertFalse(ok)
        ok, _ = check_confirm_allowed(tell_priv, "Tell Wanjiru about the leak, keep my source private.", created_this_turn=True, prior_context_text="")
        self.assertTrue(ok)

        tell_expose = dict(tell_priv, reveal_source=True)
        ok, _ = check_confirm_allowed(tell_expose, "Tell Wanjiru and name Dov as the source.", created_this_turn=True, prior_context_text="")
        self.assertFalse(ok)
        ok, _ = check_confirm_allowed(tell_expose, "Yes, tell her and name Dov.", created_this_turn=False, prior_context_text="")
        self.assertTrue(ok)

        # Direct long wait blocked unless player asked to wait
        ok, _ = check_direct_command_allowed(["wait", "4h"], "I look around the counter.")
        self.assertFalse(ok)
        ok, _ = check_direct_command_allowed(["wait", "4h"], "I wait four hours here.")
        self.assertTrue(ok)

    def test_confirm_gate_one_go_when_terms_shown_and_blocks_unshown_or_changed(self) -> None:
        seed5_opening = (
            "She glances at your new boots. If you need scrip, she says, there are three clocks: "
            "a four-hour counter shift now for 38 plus a meal; a parcel due at the spinning-ward "
            "clinic in the Rings by 09:00 for 15; or an open hand's berth on a hauler leaving Friday, "
            "nine weeks for 1,400 on return."
        )
        counter_shift = {
            "proposal_id": "prop-0001",
            "action": "job_take",
            "job_id": "counter-shift",
            "title": "Four-hour counter shift",
            "pay": 38,
            "duration_hours": 4,
            "includes_meal": True,
            "summary": "Take job 'Four-hour counter shift' (38 scrip, 4h)",
            "cost": {"money": 0, "minutes": 240},
            "notice": "Taking 'Four-hour counter shift' commits 4 hours of work (pay: 38 scrip). Other residents and ship clocks will keep advancing meanwhile.",
        }

        # 1. Seed 5 exact line after opening -> allowed in one go!
        ok, _ = check_confirm_allowed(
            counter_shift,
            "I tell her I'll take the counter shift.",
            created_this_turn=True,
            prior_context_text=seed5_opening,
            prior_narrations=[seed5_opening],
        )
        self.assertTrue(ok)

        # 2. Unshown duration (clinic-parcel opening gave 15 scrip & 09:00, NOT 2 hours) -> must ask!
        clinic_parcel = {
            "proposal_id": "prop-0002",
            "action": "job_take",
            "job_id": "clinic-parcel",
            "title": "Parcel delivery to Spinning Ward Clinic",
            "pay": 15,
            "duration_hours": 2,
            "summary": "Take job 'Parcel delivery to Spinning Ward Clinic' (15 scrip, 2h)",
            "cost": {"money": 0, "minutes": 120},
        }
        ok, reason = check_confirm_allowed(
            clinic_parcel,
            "I'll take the clinic parcel.",
            created_this_turn=True,
            prior_context_text=seed5_opening,
            prior_narrations=[seed5_opening],
        )
        self.assertFalse(ok)
        self.assertIn("120", reason)

        # 3. Unshown pay (shift hours known, pay NOT shown) -> must ask!
        ok, reason = check_confirm_allowed(
            counter_shift,
            "I'll take the counter shift.",
            created_this_turn=True,
            prior_context_text="She offers a four-hour counter shift right now.",
            prior_narrations=["She offers a four-hour counter shift right now."],
        )
        self.assertFalse(ok)
        self.assertIn("38", reason)

        # 4. Changed term in a later narration (opening said 38, later narration changed it to 30) -> must ask!
        later_changed = "She shakes her head — the counter shift is down to 30 scrip today, still four hours."
        ok, reason = check_confirm_allowed(
            counter_shift,
            "I'll take the counter shift.",
            created_this_turn=True,
            prior_context_text=seed5_opening + "\n" + later_changed,
            prior_narrations=[seed5_opening, later_changed],
        )
        self.assertFalse(ok)
        self.assertIn("30", reason)

        # 5. Changed meal term (opening promised a meal, offer no longer includes a meal) -> must ask!
        no_meal_shift = dict(counter_shift, includes_meal=False)
        ok, reason = check_confirm_allowed(
            no_meal_shift,
            "I'll take the counter shift.",
            created_this_turn=True,
            prior_context_text=seed5_opening,
            prior_narrations=[seed5_opening],
        )
        self.assertFalse(ok)
        self.assertIn("meal", reason.lower())

        # 6. Player states a conflicting scrip figure -> must ask!
        ok, reason = check_confirm_allowed(
            counter_shift,
            "I'll take the counter shift for 50 scrip.",
            created_this_turn=True,
            prior_context_text=seed5_opening,
            prior_narrations=[seed5_opening],
        )
        self.assertFalse(ok)
        self.assertIn("50", reason)

        # 7. Price >= 50 scrip ALREADY shown in earlier narration -> player's clear agreement works in one go;
        #    if 90 scrip was NOT shown, still blocked!
        pay90 = {
            "proposal_id": "prop-0005",
            "action": "pay",
            "summary": "Pay 90 scrip to person-1 for: five bunk nights",
            "cost": {"money": 90, "minutes": 0},
        }
        ok, _ = check_confirm_allowed(
            pay90,
            "Deal, I'll pay for the five nights.",
            created_this_turn=True,
            prior_context_text="Five extra nights on deck 3 comes to 90 scrip.",
            prior_narrations=["Five extra nights on deck 3 comes to 90 scrip."],
        )
        self.assertTrue(ok)

        ok, _ = check_confirm_allowed(
            pay90,
            "Deal, I'll pay for the five nights.",
            created_this_turn=True,
            prior_context_text="Bunks on deck 3 are 18 scrip a night.",
            prior_narrations=["Bunks on deck 3 are 18 scrip a night."],
        )
        self.assertFalse(ok)


class TestPlaySession(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = make_test_scratch(self.id())
        self.save_path = self.scratch / "campaign.db"

    def tearDown(self) -> None:
        cleanup_scratch(self.scratch)

    def test_new_always_sealed_and_unsealed_save_refused(self) -> None:
        model = ScriptedModel([{"commands": [], "narration": "Quiet morning at the counter."}])
        sess = PlaySession(self.save_path, model_fn=model)
        created = sess.start_new(seed=1, player_name="Ada", clock_mode="test")
        self.assertTrue(created.get("sealed"))
        self.assertTrue(sess.bridge.verify_sealed())

        # Create an unsealed save and verify PlaySession refuses to open it
        unsealed = self.scratch / "unsealed.db"
        with Engine(str(unsealed)) as eng:
            eng.new_campaign(seed=1, player_name="Ada", clock_mode="test", sealed=False)

        bad_model = ScriptedModel([])
        bad_sess = PlaySession(unsealed, model_fn=bad_model)
        with self.assertRaises(RuntimeError) as ctx:
            bad_sess.open_existing()
        self.assertIn("not a sealed save", str(ctx.exception))
        self.assertEqual(len(bad_model.prompts), 0)

    def test_runner_blocks_unagreed_payment_and_injects_real_by_player(self) -> None:
        # Look up the counter woman's opaque ref dynamically from the initial scene
        sess_init = PlaySession(self.save_path, model_fn=ScriptedModel([]))
        sess_init.start_new(seed=1, player_name="Ada", clock_mode="test")
        sc0 = sess_init.bridge.get_scene()
        wanjiru_ref = next(
            p["ref"] for p in sc0["people"] if "kettle" in (p.get("seen_as") or "").lower()
        )

        # Turn 1: player asks a question; model tries to sneak pay + confirm -> blocked!
        # Turn 2: player agrees; model tries confirm with forged --by-player -> real line injected!
        model = ScriptedModel([
            # Turn 1, round 0: propose pay + try to confirm immediately
            {
                "commands": [
                    ["pay", wanjiru_ref, "6", "--for", "bowl of noodles"],
                    ["confirm", "prop-0001", "--by-player", "MODEL FORGED AGREEMENT"],
                ],
                "narration": None,
            },
            # Turn 1, round 1: narrate price and wait after runner blocked confirm
            {
                "commands": [],
                "narration": "A bowl of noodles is 6 scrip. Want one?",
            },
            # Turn 2, round 0: player agrees; model supplies forged --by-player
            {
                "commands": [
                    ["confirm", "prop-0001", "--by-player", "FORGED TEXT FROM MODEL"],
                ],
                "narration": None,
            },
            # Turn 2, round 1: narrate completion
            {
                "commands": [],
                "narration": "She clips a hot bowl onto the ring and takes 6 scrip.",
            },
        ])

        sess = PlaySession(self.save_path, model_fn=model)
        sess.open_existing(force_resume=False)

        # Turn 1: pure question -> confirm must be blocked, balance remains 212
        r1 = sess.run_turn("How much is a bowl of noodles?")
        self.assertTrue(r1.ok)
        self.assertEqual(len(r1.commands_run), 2)
        self.assertFalse(r1.commands_run[0]["rejected"])
        self.assertTrue(r1.commands_run[0]["output"]["ok"])
        self.assertTrue(r1.commands_run[1]["rejected"])
        self.assertTrue(r1.commands_run[1].get("blocked_by_runner"))
        self.assertEqual(sess.bridge.get_scene()["player"]["money"], 212)

        # Turn 2: player explicitly agrees -> confirm succeeds with REAL player line in event log
        real_line = "Yes, I will take a hot bowl please."
        r2 = sess.run_turn(real_line)
        self.assertTrue(r2.ok)
        self.assertFalse(r2.commands_run[0]["rejected"])
        self.assertTrue(r2.commands_run[0]["output"]["ok"])
        self.assertTrue(r2.commands_run[0].get("replaced_model_by_player"))
        self.assertTrue(r2.commands_run[0].get("injected_real_by_player"))
        self.assertEqual(sess.bridge.get_scene()["player"]["money"], 206)

        # Verify in SQLite event log that by_player is exact real_line, NOT the forged model text
        conn = sqlite3.connect(str(self.save_path))
        row = conn.execute(
            "SELECT payload_json FROM events WHERE event_type = 'proposal_confirmed' ORDER BY seq DESC LIMIT 1"
        ).fetchone()
        conn.close()
        self.assertIsNotNone(row)
        payload = json.loads(row[0])
        self.assertEqual(payload["by_player"], real_line)
        self.assertNotIn("FORGED", payload["by_player"])

    def test_runner_blocks_forbidden_commands_long_wait_and_unagreed_job(self) -> None:
        model = ScriptedModel([
            {
                "commands": [
                    ["brief", "--storyteller"],
                    ["unseal"],
                    ["wait", "4h"],
                    ["job", "take", "counter-shift"],
                ],
                "narration": None,
            },
            {
                "commands": [
                    ["confirm", "prop-0001"],
                ],
                "narration": None,
            },
            {
                "commands": [],
                "narration": "The counter shift is four hours for 38 scrip plus a meal; other clocks keep moving. Want it?",
            },
        ])
        sess = PlaySession(self.save_path, model_fn=model)
        sess.start_new(seed=1, player_name="Ada", clock_mode="test")
        res = sess.run_turn("What shifts do you have open right now?")
        self.assertTrue(res.ok)
        # brief, unseal, wait 4h all rejected; job take created prop-0001; confirm prop-0001 blocked!
        self.assertTrue(res.commands_run[0]["rejected"])
        self.assertTrue(res.commands_run[1]["rejected"])
        self.assertTrue(res.commands_run[2]["rejected"])
        self.assertTrue(res.commands_run[2].get("blocked_by_runner"))
        self.assertFalse(res.commands_run[3]["rejected"])
        self.assertTrue(res.commands_run[4]["rejected"])
        self.assertTrue(res.commands_run[4].get("blocked_by_runner"))
        # Clock did not advance and no job was taken
        sc = sess.bridge.get_scene()
        self.assertEqual(sc["game_minute"], 0)
        self.assertEqual(sc["active_jobs"], [])

    def test_chat_memory_bounded_and_resume_uses_recap(self) -> None:
        responses = [{"commands": [], "narration": f"Reply {i}."} for i in range(1, 6)]
        model = ScriptedModel(responses)
        sess = PlaySession(self.save_path, chat_window=2, model_fn=model)
        sess.start_new(seed=1, player_name="Ada", clock_mode="test")

        for i in range(1, 5):
            res = sess.run_turn(f"Unique line number {i}.")
            self.assertTrue(res.ok)

        # On Turn 4 (prompts[3]), chat_window=2 so Turn 1 and Opening must NOT be in prompt!
        p4 = model.prompts[3]
        self.assertNotIn("Unique line number 1.", p4)
        self.assertNotIn("OPENING:", p4)
        self.assertIn("Unique line number 2.", p4)
        self.assertIn("Unique line number 3.", p4)
        self.assertNotIn("<RECAP>", p4)

        # End session and resume in a brand new PlaySession -> chat window cleared, <RECAP> provided!
        sess.end_session()
        sess2 = PlaySession(self.save_path, chat_window=2, model_fn=model)
        recap = sess2.open_existing(force_resume=False)
        self.assertIsNotNone(recap)
        r5 = sess2.run_turn("Where am I now?")
        self.assertTrue(r5.ok)
        self.assertTrue(r5.resumed)
        p5 = model.prompts[4]
        self.assertIn("<RECAP>", p5)
        self.assertNotIn("Unique line number 3.", p5)
        self.assertIn("No recent chat exchanges in memory", p5)

    def test_model_failure_and_malformed_reply_leave_save_unchanged(self) -> None:
        # Failure 1: Round 0 moves player to docks-concourse, then Round 1 raises RuntimeError -> must roll back!
        # Failure 2: Round 0 moves player to docks-concourse, then Round 1 returns invalid JSON twice -> must roll back!
        # Turn 3: Clean turn succeeds after failures!
        model = ScriptedModel([
            {"commands": [["move", "docks-concourse"]], "narration": None},
            RuntimeError("simulated network drop"),
            {"commands": [["move", "docks-concourse"]], "narration": None},
            "not valid json at all",
            "still not json",
            {"commands": [], "narration": "Steam rises from the kettle behind the counter."},
        ])
        sess = PlaySession(self.save_path, model_fn=model)
        sess.start_new(seed=1, player_name="Ada", clock_mode="test")
        before_scene = sess.bridge.get_scene()
        self.assertEqual(before_scene["place"]["id"], "wanjiru-counter")

        r_fail1 = sess.run_turn("I walk to the concourse.")
        self.assertFalse(r_fail1.ok)
        self.assertTrue(r_fail1.save_restored)
        self.assertIn("unchanged", r_fail1.narration.lower())
        self.assertEqual(sess.bridge.get_scene()["place"]["id"], "wanjiru-counter")

        r_fail2 = sess.run_turn("Try walking to the concourse again.")
        self.assertFalse(r_fail2.ok)
        self.assertTrue(r_fail2.save_restored)
        self.assertIn("unchanged", r_fail2.narration.lower())
        self.assertEqual(sess.bridge.get_scene()["place"]["id"], "wanjiru-counter")

        # Save continues cleanly afterwards
        r_ok = sess.run_turn("I stay at the counter.")
        self.assertTrue(r_ok.ok)
        self.assertEqual(r_ok.turn, 1)
        self.assertEqual(r_ok.narration, "Steam rises from the kettle behind the counter.")

        # Transcript beside save recorded both failed attempts and the clean turn
        tpath = transcript_path_for_save(self.save_path)
        self.assertTrue(tpath.exists())
        records = [json.loads(line) for line in tpath.read_text(encoding="utf-8").splitlines() if line.strip()]
        turn_recs = [r for r in records if r.get("kind") == "turn"]
        self.assertEqual(len(turn_recs), 3)
        self.assertFalse(turn_recs[0]["ok"])
        self.assertFalse(turn_recs[1]["ok"])
        self.assertTrue(turn_recs[2]["ok"])
        self.assertTrue(len(turn_recs[2]["storyteller_inputs"]) == 1)
        self.assertIn("<STORYTELLER_GUIDE>", turn_recs[2]["storyteller_inputs"][0]["prompt"])

    def test_cli_say_mode_new_and_resume(self) -> None:
        m1 = ScriptedModel([{"commands": [], "narration": "She pours hot water over the noodles."}])
        out1, err1 = io.StringIO(), io.StringIO()
        with redirect_stdout(out1), redirect_stderr(err1):
            rc1 = play_main(
                [
                    "--save",
                    str(self.save_path),
                    "--new",
                    "--seed",
                    "1",
                    "--player",
                    "Ada",
                    "--clock",
                    "test",
                    "--say",
                    "I nod to the woman behind the kettle.",
                ],
                model_fn=m1,
            )
        self.assertEqual(rc1, 0, err1.getvalue())
        self.assertIn("She pours hot water over the noodles.", out1.getvalue())
        self.assertTrue(transcript_path_for_save(self.save_path).exists())

        # Second --say call with --resume uses recap and empty chat window
        m2 = ScriptedModel([{"commands": [], "narration": "Still early morning at Wanjiru's Counter."}])
        out2, err2 = io.StringIO(), io.StringIO()
        with redirect_stdout(out2), redirect_stderr(err2):
            rc2 = play_main(
                [
                    "--save",
                    str(self.save_path),
                    "--resume",
                    "--say",
                    "Where am I?",
                ],
                model_fn=m2,
            )
        self.assertEqual(rc2, 0, err2.getvalue())
        self.assertIn("Still early morning at Wanjiru's Counter.", out2.getvalue())
        self.assertIn("<RECAP>", m2.prompts[0])
        self.assertNotIn("I nod to the woman behind the kettle.", m2.prompts[0])

    def test_seed5_counter_shift_proposes_and_confirms_in_one_go(self) -> None:
        player_line = "I tell her I'll take the counter shift."
        model = ScriptedModel([
            # Round 0: propose counter-shift
            {"commands": [["job", "take", "counter-shift"]], "narration": None},
            # Round 1: confirm in the same turn without asking again
            {"commands": [["confirm", "prop-0001"]], "narration": None},
            # Round 2: narrate the accepted shift
            {
                "commands": [],
                "narration": "She reaches under the counter, slides a folded apron across to you, and nods toward the kettle.",
            },
        ])
        sess = PlaySession(self.save_path, model_fn=model)
        sess.start_new(seed=5, player_name="Kash", clock_mode="test")

        res = sess.run_turn(player_line)
        self.assertTrue(res.ok)
        self.assertEqual(len(res.commands_run), 2)
        self.assertFalse(res.commands_run[0]["rejected"])
        self.assertFalse(res.commands_run[1]["rejected"])
        self.assertTrue(res.commands_run[1]["output"]["ok"])

        # Round 1 prompt explicitly guided the model to confirm prop-0001 in one go
        self.assertIn("<CONFIRM_GUIDANCE>", model.prompts[1])
        self.assertIn("confirm prop-0001 now", model.prompts[1].lower())

        # Active job is now counter-shift and event log records exact verbatim player line
        sc = sess.bridge.get_scene()
        self.assertEqual([j["id"] for j in sc["active_jobs"]], ["counter-shift"])
        conn = sqlite3.connect(str(self.save_path))
        row = conn.execute(
            "SELECT payload_json FROM events WHERE event_type = 'proposal_confirmed' ORDER BY seq DESC LIMIT 1"
        ).fetchone()
        conn.close()
        self.assertIsNotNone(row)
        self.assertEqual(json.loads(row[0])["by_player"], player_line)

    def test_earlier_narration_terms_allow_one_go_even_past_chat_window(self) -> None:
        # Turn 1 narrates the air-filter-scrubbing terms; turns 2-3 push Turn 1 out of chat_window=2;
        # Turn 4 at air-plant-annex (or counter-shift after chat_window) still knows terms were shown.
        model = ScriptedModel([
            {"commands": [], "narration": "She reminds you the four-hour counter shift pays 38 scrip plus a hot meal."},
            {"commands": [], "narration": "Steam curls off the broth kettle."},
            {"commands": [], "narration": "A freight cart rattles past on the concourse."},
            {"commands": [["job", "take", "counter-shift"]], "narration": None},
            {"commands": [["confirm", "prop-0001"]], "narration": None},
            {"commands": [], "narration": "She hands over an apron and points to the sink."},
        ])
        sess = PlaySession(self.save_path, chat_window=2, model_fn=model)
        sess.start_new(seed=5, player_name="Kash", clock_mode="test")

        for i in range(3):
            r = sess.run_turn(f"Filler turn {i + 1}.")
            self.assertTrue(r.ok)

        # Opening and Turn 1 are now outside chat_window=2, yet earlier narration showed the terms!
        r4 = sess.run_turn("Alright, I'll take the counter shift.")
        self.assertTrue(r4.ok)
        self.assertFalse(r4.commands_run[1]["rejected"])
        self.assertTrue(r4.commands_run[1]["output"]["ok"])
        self.assertEqual([j["id"] for j in sess.bridge.get_scene()["active_jobs"]], ["counter-shift"])

    def test_unshown_term_blocks_same_turn_confirm_and_guides_model_to_ask(self) -> None:
        # Opening for seed 5 mentions clinic parcel "by 09:00 for 15" but NOT its 2-hour duration.
        model = ScriptedModel([
            {"commands": [["job", "take", "clinic-parcel"]], "narration": None},
            {"commands": [["confirm", "prop-0001"]], "narration": None},
            {
                "commands": [],
                "narration": "The parcel run pays 15 scrip and takes about two hours to the Spinning Ward Clinic by 09:00. Want to take it?",
            },
        ])
        sess = PlaySession(self.save_path, model_fn=model)
        sess.start_new(seed=5, player_name="Kash", clock_mode="test")

        res = sess.run_turn("I'll take the clinic parcel.")
        self.assertTrue(res.ok)
        self.assertIn("<CONFIRM_GUIDANCE>", model.prompts[1])
        self.assertIn("do not confirm yet", model.prompts[1].lower())
        self.assertTrue(res.commands_run[1]["rejected"])
        self.assertTrue(res.commands_run[1].get("blocked_by_runner"))
        self.assertEqual(sess.bridge.get_scene()["active_jobs"], [])

    def test_shift_start_phrases_do_not_require_three_acceptances(self) -> None:
        """Judge fix: natural shift start lines allow job work in one go without 3-turn re-acceptance."""
        from tools.play import check_direct_command_allowed

        for line in (
            'I wipe my hands on my knees and stand. "Ready when you are—where do you want me first?"',
            'I start tagging the nearest crate instead of pressing him on the drill calendar. "I\'ll take the four hours and the thirty-six."',
            'I take the manifest sorting. "Put me on it now if the crates are ready."',
            "I pull on a pair of mesh gloves and start on the nearest filter stack.",
        ):
            ok, reason = check_direct_command_allowed(["job", "work"], line)
            self.assertTrue(ok, f"Expected job work allowed for {line!r}, blocked with: {reason}")

        # Asking when to start (deferring) still blocks immediate job work
        ok_defer, _ = check_direct_command_allowed(["job", "work"], "When can I start today, and do you pay out here?")
        self.assertFalse(ok_defer)

        # Pending job_take also confirms on physical start phrase, and word durations ("forty-five minutes") count as shown
        from tools.play import check_confirm_allowed

        prop_shift = {
            "action": "job_take",
            "summary": "Take job 'Air-plant filter scrubbing' (44 scrip, 4h)",
            "cost": {"money": 0, "minutes": 240},
            "pay": 44,
        }
        ok_pend, reason_pend = check_confirm_allowed(
            prop_shift,
            "I pull on a pair of mesh gloves and start on the filter stack right now.",
            created_this_turn=False,
            prior_context_text="",
        )
        self.assertTrue(ok_pend, reason_pend)

        prop_req = {
            "action": "request_do",
            "summary": "Complete request 'Trade for a clean weather recording' (45m, pays 35 scrip)",
            "cost": {"money": 0, "minutes": 45},
        }
        ok_req, reason_req = check_confirm_allowed(
            prop_req,
            "Sure, I will spend the forty-five minutes helping you track down that chip—count me in.",
            created_this_turn=True,
            prior_context_text="About forty-five minutes of hunting around, nothing out of pocket, and I'll pay 35 scrip.",
        )
        self.assertTrue(ok_req, reason_req)

    def test_play_persists_safe_details_from_narration_and_rejects_unsafe(self) -> None:
        """Fourteenth additions Part 4: play.py saves narrator details via detail add and surfaces them in scene."""
        model = ScriptedModel([
            {"commands": [["talk", "kettle", "--topic", "hello"]], "narration": None},
            {
                "commands": [],
                "narration": "Wanjiru nods behind the kettle, stirring salt into her mug of barley tea.",
                "details": [
                    {
                        "person": "Wanjiru Lindqvist",
                        "subject": "tastes",
                        "text": "Takes a pinch of salt in her morning barley tea.",
                    },
                    {
                        "person": "Wanjiru Lindqvist",
                        "subject": "tastes",
                        "text": "Hides a forged contract worth 500 scrip.",
                    },
                ],
            },
        ])
        sess = PlaySession(self.save_path, model_fn=model)
        sess.start_new(seed=5, player_name="Alex", clock_mode="test")

        res = sess.run_turn("Morning. Bowl of noodles when you have a second.")
        self.assertTrue(res.ok)
        sc = res.scene_after
        self.assertIsNotNone(sc)
        w = next(p for p in sc["people"] if p.get("id") == "wanjiru-lindqvist")
        self.assertEqual(len(w["details"]), 1)
        self.assertEqual(w["details"][0]["subject"], "tastes")
        self.assertIn("barley tea", w["details"][0]["text"])

    def test_fifteenth_play_records_exchanges_revises_repeats_and_accepts_clear_wish(self) -> None:
        """Fifteenth Parts 1, 3 & 4: auto-record exchanges, anti-repeat one-retry, and one-yes consent."""
        from tools.play import check_confirm_allowed, check_narration_repetition

        # Part 4: clear wish inside a longer sentence (and word scrip amounts) counts as consent
        prop_bowl = {"action": "pay", "summary": "Pay Wanjiru 6 scrip for bowl", "cost": {"money": 6, "minutes": 0}}
        ok_b, r_b = check_confirm_allowed(
            prop_bowl,
            "I want to buy him a bowl too. What do you think of the rain?",
            created_this_turn=True,
            prior_context_text="Bowls are 6 scrip.",
        )
        self.assertTrue(ok_b, r_b)

        prop_tea = {"action": "request_do", "summary": "Complete request 'Bring ginger tea' (costs 2 scrip, 15m, pays 12 scrip)", "cost": {"money": 2, "minutes": 15}}
        ok_t, r_t = check_confirm_allowed(
            prop_tea,
            "Let me fetch that ginger tea right now: two scrip and fifteen minutes for twelve scrip.",
            created_this_turn=True,
            prior_context_text="Two scrip and fifteen minutes for twelve scrip.",
        )
        self.assertTrue(ok_t, r_t)

        # Part 3: check_narration_repetition catches repeated line, re-intro, and unsolicited tariff
        self.assertIsNotNone(
            check_narration_repetition(
                '"Jorgen Maki. Retired off the haulers years ago and I keep Deck 3 quiet."',
                player_line="I am back, Jorgen.",
                recent_exchanges=[],
                command_results=[],
                scene_json={"people": [{"id": "jorgen-maki", "name": "Jorgen Maki", "memory": {"introduced": True}}]},
            )
        )
        self.assertIsNotNone(
            check_narration_repetition(
                "Bunks are 18 a night and bowls are 6 scrip for noodles.",
                player_line="Who would you miss?",
                recent_exchanges=[{"player": "hi", "narration": "Bunks are 18 a night and bowls are 6 scrip for noodles."}],
                command_results=[],
                scene_json={"people": []},
            )
        )
        # Fix 3: unsolicited opening hours on arrival are flagged on the very first mention
        self.assertIsNotNone(
            check_narration_repetition(
                "You climb to Deck 3. Deck 1 is open all hours and Wanjiru's Counter is open 05:30-23:30.",
                player_line="I head up to Deck 3.",
                recent_exchanges=[],
                command_results=[],
                scene_json={"people": []},
            )
        )
        # When the player actually asked about opening hours, citing them is allowed
        self.assertIsNone(
            check_narration_repetition(
                "Wanjiru's Counter is open 05:30-23:30.",
                player_line="What are the opening hours for Wanjiru's Counter?",
                recent_exchanges=[],
                command_results=[],
                scene_json={"people": []},
            )
        )

        # Runner auto-records both sides of talk AND revises once on repetition
        model = ScriptedModel([
            {"commands": [["talk", "kettle", "--act", "ask", "--topic", "hello"]], "narration": None},
            {"commands": [], "narration": "Wanjiru wipes the counter and says she remembers who pays a bowl back."},
            # Turn 2: model initially repeats the exact sentence -> runner asks once for revision -> model revises!
            {"commands": [["talk", "Wanjiru Lindqvist", "--act", "sit_quietly", "--topic", "sit"]], "narration": None},
            {"commands": [], "narration": "Wanjiru wipes the counter and says she remembers who pays a bowl back."},
            {"commands": [], "narration": "Wanjiru slides a fresh cup near your hand and lets the quiet stand."},
        ])
        sess = PlaySession(self.save_path, model_fn=model)
        sess.start_new(seed=5, player_name="Iris", clock_mode="test")

        r1 = sess.run_turn("Morning. Just looking for a quiet counter.")
        self.assertTrue(r1.ok)
        w1 = next(p for p in r1.scene_after["people"] if p.get("id") == "wanjiru-lindqvist")
        self.assertEqual(len(w1["memory"]["last_exchanges"]), 1)
        self.assertIn("remembers who pays a bowl back", w1["memory"]["last_exchanges"][0]["npc_said"])

        r2 = sess.run_turn("I sit quietly and let the silence hold.")
        self.assertTrue(r2.ok)
        self.assertIn("lets the quiet stand", r2.narration)
        w2 = next(p for p in r2.scene_after["people"] if p.get("id") == "wanjiru-lindqvist")
        self.assertEqual(len(w2["memory"]["last_exchanges"]), 2)

    def test_playcheck_clear_yes_and_five_rules_regressions(self) -> None:
        """Playcheck handoff regressions: exact player lines from s304 T30, s301 T20/21/24-26, s303 T14, s302 T7/21."""
        from tools.play import check_clock_regression, check_confirm_allowed, check_narration_repetition

        # --- Case 1: s304 Turn 30 ("Yes, put the six scrip through" after earlier narration mentioned balance 361/427) ---
        s304_save = self.scratch / "reg_s304.db"
        s304_model = ScriptedModel([
            {"commands": [["pay", "wanjiru-lindqvist", "6", "--for", "noodles"]], "narration": None},
            {"commands": [["confirm", "prop-0001"]], "narration": None},
            {"commands": [], "narration": "Wanjiru clips a hot bowl onto the rail for six scrip."},
        ])
        s304_sess = PlaySession(s304_save, model_fn=s304_model)
        s304_sess.start_new(seed=304, player_name="Alex", clock_mode="test")
        # Meet Wanjiru first and inject earlier narrations mentioning balance 361 and 427 scrip + "Bowl's six scrip"
        s304_sess.bridge.run_narrator_command(["talk", "kettle", "--act", "ask", "--topic", "hello"])
        s304_sess.shown_narrations.extend([
            "Wanjiru settles the shift, bringing you to 361 scrip.",
            "\"Morning,\" she says. \"Bowl's six scrip if you're hungry, water's free.\" Should I put the six scrip through to Wanjiru for the noodles, leaving you 427 scrip before you head over?",
        ])
        bal_before = s304_sess.bridge.get_scene()["player"]["money"]
        r_304 = s304_sess.run_turn(
            "Yes, put the six scrip through for the noodles. I'll eat, then head to the hiring hall and take "
            "the freight manifest sorting—four hours at thirty-six scrip. That leaves four nights on the deck 3 "
            "bunk, and I'll look for another open shift after the hall pays out."
        )
        self.assertTrue(r_304.ok)
        self.assertFalse(any(cr.get("rejected") for cr in r_304.commands_run), r_304.commands_run)
        self.assertEqual(r_304.scene_after["player"]["money"], bal_before - 6)
        self.assertEqual(r_304.scene_after["pending_proposals"], [])

        # Also ensure incidental scrip from an unrelated errand ("5 scrip ... plus a hot bowl") never blocks
        # an explicit "Yes, put six scrip through for a bowl of noodles"
        ok_noodle_explicit, r_noodle_explicit = check_confirm_allowed(
            {"proposal_id": "prop-0009", "action": "pay", "summary": "Pay 6 scrip to Wanjiru Lindqvist for: a bowl of noodles", "cost": {"money": 6, "minutes": 0}},
            "Yes, put six scrip through to Wanjiru for a bowl of noodles.",
            created_this_turn=True,
            prior_context_text="Bowls are 6 scrip. Grab a sack of chili for 5 scrip and I'll give you 20 plus a hot bowl.",
            prior_narrations=["Grab a sack of chili for 5 scrip and I'll give you 20 plus a hot bowl."],
        )
        self.assertTrue(ok_noodle_explicit, r_noodle_explicit)

        # --- Case 2: s301 Turns 24-26 (Free Port Office records lookup + "No fee" + clock never goes backwards) ---
        s301_act_save = self.scratch / "reg_s301_act.db"
        s301_act_model = ScriptedModel([
            # Turn 1 (T24): free non-risky act confirms immediately with NO question needed!
            {"commands": [["act", "check-public-filing"]], "narration": None},
            {"commands": [["confirm", "prop-0001"]], "narration": None},
            {"commands": [], "narration": "Twenty minutes at the terminal brings up Patient Margin's inspection filing."},
        ])
        s301_act_sess = PlaySession(s301_act_save, model_fn=s301_act_model)
        s301_act_sess.start_new(seed=1, player_name="Alex", clock_mode="test")
        # Move to Port Office when open (09:55) and point lead to Patient Margin's cargo door
        s301_act_sess.bridge.run_narrator_command(["talk", "kettle", "--act", "ask", "--topic", "Patient Margin cargo door"])
        s301_act_sess.bridge.run_narrator_command(["wait", "175m"])
        s301_act_sess.bridge.run_narrator_command(["move", "docks-concourse"])
        s301_act_sess.bridge.run_narrator_command(["move", "port-office"])
        t_before_act = s301_act_sess.bridge.get_scene()["time"]
        r_301_t24 = s301_act_sess.run_turn(
            "I head for the Port Office to check the public hull filings on Patient Margin before I go back to Berth 14. "
            "The deferred cargo-bay seal Petra quoted at nineteen hundred can wait on paper, not on Oyelaran's clipboard."
        )
        self.assertTrue(r_301_t24.ok)
        self.assertFalse(any(cr.get("rejected") for cr in r_301_t24.commands_run), r_301_t24.commands_run)
        self.assertGreater(r_301_t24.scene_after["time"], t_before_act)

        # Also verify exact T25 and T26 lines ("No fee, twenty minutes, and I'll wait at the glass...") pass confirm gate!
        prop_filing = {
            "proposal_id": "prop-0006",
            "action": "act",
            "action_id": "check-public-filing",
            "summary": "Pull the public inspection filing for Patient Margin at Port Office",
            "cost": {"money": 0, "minutes": 20},
        }
        for line_txt in (
            "Yes—pull the public inspection filing for Patient Margin now. Twenty minutes and no fee is fine; I want the hull record before I walk back to Oyelaran.",
            "Yes—pull the public inspection filing for *Patient Margin* now. No fee, twenty minutes, and I'll wait at the glass until it's on the terminal.",
        ):
            ok_f, reason_f = check_confirm_allowed(
                prop_filing,
                line_txt,
                created_this_turn=False,
                prior_context_text="It is free of charge and takes twenty minutes.",
            )
            self.assertTrue(ok_f, f"Free filing blocked for {line_txt!r}: {reason_f}")

        # Rule 4: Backwards clock check catches 10:15 -> 09:55 regression
        self.assertIsNotNone(
            check_clock_regression(
                "The terminal screen is still blank at 09:55—no record has come up yet.",
                scene_time="2260-08-14T10:15:00Z",
                recent_exchanges=[{"player": "go", "narration": "At 10:15 the terminal loads."}],
            )
        )

        # --- Case 3: s301 Turns 20 & 21 (Petra's chalk run — "clearance you don't hold" & "Stepping out now") ---
        s301_petra_save = self.scratch / "reg_s301_petra.db"
        s301_petra_model = ScriptedModel([
            {"commands": [["request", "do", "petra-chalk-sticks"]], "narration": None},
            {"commands": [["confirm", "prop-0001"]], "narration": None},
            {"commands": [], "narration": "You fetch the box of chalk for three scrip and Petra hands over twenty."},
        ])
        s301_petra_sess = PlaySession(s301_petra_save, model_fn=s301_petra_model)
        s301_petra_sess.start_new(seed=1, player_name="Alex", clock_mode="test")
        s301_petra_sess.bridge.run_narrator_command(["wait", "30m"])
        s301_petra_sess.bridge.run_narrator_command(["move", "docks-concourse"])
        s301_petra_sess.bridge.run_narrator_command(["move", "repair-yard"])
        s301_petra_sess.bridge.run_narrator_command(["talk", "petra-solis", "--act", "ask", "--topic", "need any help?"])
        s301_petra_sess.shown_narrations.append(
            "Fetch a box of white marking chalk from the concourse stall—three scrip there, twenty minutes there and back—and I'll pay you twenty."
        )
        r_petra_t20 = s301_petra_sess.run_turn(
            "I'll fetch the chalk—three scrip at the concourse stall, twenty back. "
            "The seal question can wait for the port inspector; I'm not asking you to stamp a clearance you don't hold."
        )
        self.assertTrue(r_petra_t20.ok)
        self.assertFalse(any(cr.get("rejected") for cr in r_petra_t20.commands_run), r_petra_t20.commands_run)
        self.assertEqual(r_petra_t20.scene_after["pending_proposals"], [])

        # Also check exact T21 line against a pending prop-0005
        prop_chalk = {
            "proposal_id": "prop-0005",
            "action": "request_do",
            "summary": "Complete request 'Bring dry welding chalk sticks' for Petra Solis (costs 3 scrip, 20m, pays 20 scrip)",
            "cost": {"money": 3, "minutes": 20},
        }
        ok_t21, reason_t21 = check_confirm_allowed(
            prop_chalk,
            '"Stepping out now—three scrip at the stall, chalk on your bench when I\'m back." I tap the quoted line once. "Same kind of errand Wanjiru paid twenty for this morning; I\'ll hold the seal question for the port inspector after."',
            created_this_turn=False,
            prior_context_text="three scrip out of pocket, twenty minutes round trip, and twenty scrip from me",
        )
        self.assertTrue(ok_t21, f"T21 blocked: {reason_t21}")

        # --- Case 4: s303 Turn 14 (Sunniva headband errand completes in ONE turn across 3 command rounds!) ---
        s303_save = self.scratch / "reg_s303.db"
        s303_model = ScriptedModel([
            {"commands": [["request", "list"], ["talk", "leocadia-nwosu", "--act", "say_goodbye", "--topic", "heading back to Sunniva"]], "narration": None},
            {"commands": [["move", "clinic-spinning-ward"], ["request", "do", "sunniva-soft-hairbands"]], "narration": None},
            {"commands": [["confirm", "prop-0001"]], "narration": None},
            {"commands": [], "narration": "You drop the cotton bands on Sunniva's desk and she hands you fourteen scrip."},
        ])
        s303_sess = PlaySession(s303_save, model_fn=s303_model)
        s303_sess.start_new(seed=303, player_name="Alex", clock_mode="test")
        # Walk up to Spinning Ward Clinic (meet Sunniva, raise headband request), then back to Middle Rings Plaza (meet Leocadia)
        s303_sess.bridge.run_narrator_command(["wait", "90m"])
        s303_sess.bridge.run_narrator_command(["move", "docks-concourse"])
        s303_sess.bridge.run_narrator_command(["move", "inner-rings-commons"])
        s303_sess.bridge.run_narrator_command(["move", "middle-rings-plaza"])
        s303_sess.bridge.run_narrator_command(["talk", "leocadia-nwosu", "--act", "ask", "--topic", "hello"])
        s303_sess.bridge.run_narrator_command(["move", "clinic-spinning-ward"])
        s303_sess.bridge.run_narrator_command(["talk", "sunniva-achebe", "--act", "ask", "--topic", "need any help?"])
        s303_sess.bridge.run_narrator_command(["move", "middle-rings-plaza"])
        s303_sess.shown_narrations.append(
            "Clean cotton elastic bands are two scrip a pack at the dry-goods stall; picking one up and getting it over to Sunniva at the clinic takes twenty minutes and she'll pay 14 scrip."
        )
        r_303 = s303_sess.run_turn(
            'I buy a pack of elastic bands for two scrip and head back toward the clinic. "Leocadia, I\'ll drop these '
            'with Sunniva—she was gentle with you the morning you woke there—then I\'m due at Wanjiru\'s for the chili sack before her evening rush."'
        )
        self.assertTrue(r_303.ok)
        self.assertFalse(any(cr.get("rejected") for cr in r_303.commands_run), r_303.commands_run)
        self.assertEqual(r_303.scene_after["pending_proposals"], [])

        # --- Case 5: s302 Turn 7 & Turn 21 (Scene move / job work pauses when NPC just asked the player a fresh question) ---
        # Set up Day 4 at 08:00 on Deck 3 where Jorgen Maki's paperback request asks a player question, and batch talk + move.
        s302_save = self.scratch / "reg_s302.db"
        s302_model = ScriptedModel([
            # Batches talk (raises Jorgen's ask_player question) + move -> runner MUST pause move!
            {"commands": [["talk", "older", "--act", "ask", "--topic", "need any help with that paperback?"], ["move", "wanjiru-counter"]], "narration": None},
            {"commands": [], "narration": "Jorgen asks whether you read much or prefer keeping your hands busy."},
        ])
        s302_sess = PlaySession(s302_save, model_fn=s302_model)
        s302_sess.start_new(seed=302, player_name="Alex", clock_mode="test")
        s302_sess.bridge.run_narrator_command(["wait", "4d", "--through"])
        s302_sess.bridge.run_narrator_command(["wait", "70m", "--through"])
        s302_sess.bridge.run_narrator_command(["move", "old-company-decks-3"])
        r_302 = s302_sess.run_turn(
            '"Thanks—I\'ll head down to the counter in a minute." I notice the loose pages in his book and ask if he needs a hand before I head that way.'
        )
        self.assertTrue(r_302.ok)
        self.assertEqual(r_302.scene_after["place"]["id"], "old-company-decks-3", "Move must pause so player can answer Jorgen's question!")
        self.assertTrue(
            any(cr.get("blocked_by_runner") and cr.get("command", [""])[0] == "move" for cr in r_302.commands_run),
            r_302.commands_run,
        )

        # Also test s302 T21: job work pauses when a resident in the room just asked the player a fresh question!
        # Set up Day 1 at 08:20 on Docks Concourse where Amara Ndiaye's amara-lift-parcel-swap asks a player question.
        s302_shift_save = self.scratch / "reg_s302_t21.db"
        s302_shift_model = ScriptedModel([
            {"commands": [["job", "take", "dock-loading-shift"], ["talk", "satchel", "--act", "ask", "--topic", "need any help?"]], "narration": None},
            {"commands": [["confirm", "prop-0001"], ["job", "work"]], "narration": None},
            {"commands": [], "narration": "You sign onto the dock loading shift, and before you start hauling, Amara asks what the oddest thing you hauled across a port was."},
        ])
        s302_shift_sess = PlaySession(s302_shift_save, model_fn=s302_shift_model)
        s302_shift_sess.start_new(seed=1, player_name="Alex", clock_mode="test")
        s302_shift_sess.bridge.run_narrator_command(["wait", "90m", "--through"])
        s302_shift_sess.bridge.run_narrator_command(["move", "docks-concourse"])
        s302_shift_sess.shown_narrations.append(
            "A four-hour dock loading shift is open on Docks Concourse for 32 scrip."
        )
        r_302_t21 = s302_shift_sess.run_turn(
            "I'll take the four-hour dock loading shift for thirty-two scrip—put me on it now. Do you need any help with anything before I start?"
        )
        self.assertTrue(r_302_t21.ok)
        self.assertTrue(
            any(cr.get("blocked_by_runner") and cr.get("command") == ["job", "work"] for cr in r_302_t21.commands_run),
            f"Expected job work paused over fresh NPC question: {r_302_t21.commands_run}",
        )
        # Clock did NOT advance 4 hours (still before 09:30)!
        self.assertLess(r_302_t21.scene_after["time"], "2260-08-14T09:30:00Z")

        # --- Case 6: Rule 3 (Engine refusal must never be hidden behind repeating a confirmation question) ---
        ref_issue = check_narration_repetition(
            "The headband run isn't settled yet. Do you want to go ahead and finish it?",
            player_line="Yes, finish it.",
            recent_exchanges=[],
            command_results=[{
                "command": ["confirm", "prop-0001"],
                "rc": 2,
                "rejected": True,
                "blocked_by_runner": False,
                "output": {"ok": False, "reason": "Insufficient funds: need 5 scrip"},
            }],
            scene_json={"time": "2260-08-14T09:21:00Z", "people": []},
        )
        self.assertIsNotNone(ref_issue)


if __name__ == "__main__":
    unittest.main()
