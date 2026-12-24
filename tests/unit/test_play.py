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


if __name__ == "__main__":
    unittest.main()
