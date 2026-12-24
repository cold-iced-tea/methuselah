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
    build_verifier_prompt,
    check_clock_regression,
    check_confirm_allowed,
    check_direct_command_allowed,
    check_narration_repetition,
    classify_proposal_stakes,
    diff_proposal_terms,
    extract_agree_quote,
    load_trimmed_storyteller_guide,
    main as play_main,
    proposal_terms_snapshot,
    quote_in_player_line,
    rewrite_by_player,
    transcript_path_for_save,
    verify_consent_with_model,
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


class ScriptedVerifier:
    """Deterministic fake consent verifier recording calls and returning scripted verdicts."""

    def __init__(self, verdicts: list[dict[str, Any] | Exception] | None = None, *, default: str = "yes") -> None:
        self.verdicts = list(verdicts) if verdicts is not None else None
        self.default = default
        self.calls: list[dict[str, Any]] = []

    def __call__(self, proposal: dict[str, Any], player_line: str, agree_quote: str | None) -> dict[str, Any]:
        self.calls.append({"proposal": proposal, "player_line": player_line, "agree_quote": agree_quote})
        if self.verdicts is not None:
            if not self.verdicts:
                raise AssertionError("ScriptedVerifier ran out of verdicts")
            nxt = self.verdicts.pop(0)
            if isinstance(nxt, Exception):
                raise nxt
            return nxt
        return {"verdict": self.default, "reason": f"scripted {self.default}"}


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

    def test_extract_agree_and_verbatim_quote_check_are_language_agnostic(self) -> None:
        cleaned, quote = extract_agree_quote(["confirm", "prop-0001", "--agree", "Sí, dale"])
        self.assertEqual(cleaned, ["confirm", "prop-0001"])
        self.assertEqual(quote, "Sí, dale")

        cleaned2, quote2 = extract_agree_quote(["job", "work", "--agree=はい、お願いします"])
        self.assertEqual(cleaned2, ["job", "work"])
        self.assertEqual(quote2, "はい、お願いします")

        # Typographic quotes/dashes and whitespace fold cleanly; fabricated words are rejected.
        self.assertTrue(quote_in_player_line("I'll take it", "I\u2019ll   take it right now."))
        self.assertTrue(quote_in_player_line("はい、お願いします", "はい、お願いします！"))
        self.assertFalse(quote_in_player_line("Yes, I agree", "How much is a bowl of noodles?"))
        self.assertFalse(quote_in_player_line("", "Yes"))
        self.assertFalse(quote_in_player_line(None, "Yes"))

    def test_stakes_classification_uses_only_proposal_data_never_words(self) -> None:
        # Read-only act with scary English words in its ID/summary is safe ONLY when engine sets free_short_undoable=True!
        safe_read = {
            "action": "act",
            "action_id": "inspect-report-audit-ethics-loan",
            "summary": "Read public ethics report and audit loan filing",
            "cost": {"money": 0, "minutes": 15},
            "irreversible": False,
            "free_short_undoable": True,
        }
        s_safe = classify_proposal_stakes(safe_read)
        self.assertFalse(s_safe["irreversible"])
        self.assertFalse(s_safe["needs_agreement"])
        self.assertFalse(s_safe["always_wait_turn"])

        # Without engine-set free_short_undoable=True, an act defaults to guarded & irreversible (inverted rule)!
        unmarked_act = {
            "action": "act",
            "action_id": "file-ethics-audit",
            "summary": "Submit the altered entry",
            "cost": {"money": 0, "minutes": 15},
        }
        s_unmarked = classify_proposal_stakes(unmarked_act)
        self.assertTrue(s_unmarked["irreversible"])
        self.assertTrue(s_unmarked["needs_agreement"])
        self.assertTrue(s_unmarked["needs_verifier"])
        self.assertTrue(s_unmarked["always_wait_turn"])

        # Benign-worded act with irreversible=True IS flagged risky and always_wait_turn!
        mutating_act = {
            "action": "act",
            "action_id": "nod-quietly",
            "summary": "Nod once across the table",
            "cost": {"money": 0, "minutes": 5},
            "irreversible": True,
        }
        s_mut = classify_proposal_stakes(mutating_act)
        self.assertTrue(s_mut["irreversible"])
        self.assertTrue(s_mut["needs_agreement"])
        self.assertTrue(s_mut["needs_verifier"])
        self.assertTrue(s_mut["always_wait_turn"])

    def test_structured_confirm_gate_quote_terms_and_verifier_verdicts(self) -> None:
        pay6 = {
            "proposal_id": "prop-0001",
            "action": "pay",
            "summary": "Pay 6 scrip to person-22 for: bowl of noodles",
            "cost": {"money": 6, "minutes": 0},
        }
        shown6 = proposal_terms_snapshot(pay6)
        v_yes = ScriptedVerifier(default="yes")
        v_no = ScriptedVerifier(default="no")
        v_unclear = ScriptedVerifier([{"verdict": "unclear", "reason": "Player added a condition about free tea."}])

        # Fabricated --agree quote is rejected even before verifier runs
        ok, reason = check_confirm_allowed(
            pay6,
            "How much are the noodles?",
            created_this_turn=True,
            agree_quote="Yes, buy noodles",
            shown_terms=shown6,
            verifier_fn=v_yes,
        )
        self.assertFalse(ok)
        self.assertIn("--agree", reason)
        self.assertEqual(len(v_yes.calls), 0)

        # Verifier "no" blocks even when quote is verbatim in player line (e.g. sarcasm or quote of another person)
        ok, reason = check_confirm_allowed(
            pay6,
            'My friend said "buy a bowl", not me.',
            created_this_turn=True,
            agree_quote="buy a bowl",
            shown_terms=shown6,
            verifier_fn=v_no,
        )
        self.assertFalse(ok)
        self.assertEqual(len(v_no.calls), 1)

        # Verifier "unclear" blocks and tells storyteller to ask once stating what is unclear
        ok, reason = check_confirm_allowed(
            pay6,
            "I'll buy a bowl if tea is free.",
            created_this_turn=True,
            agree_quote="I'll buy a bowl",
            shown_terms=shown6,
            verifier_fn=v_unclear,
        )
        self.assertFalse(ok)
        self.assertIn("unclear", reason.lower())
        self.assertIn("free tea", reason)

        # Verifier failure / None / malformed fails closed as unclear
        verdict_none, _ = verify_consent_with_model(pay6, "Yes", verifier_fn=None)
        self.assertEqual(verdict_none, "unclear")
        verdict_err, _ = verify_consent_with_model(
            pay6, "Yes", verifier_fn=ScriptedVerifier([RuntimeError("timeout")])
        )
        self.assertEqual(verdict_err, "unclear")
        verdict_bad, _ = verify_consent_with_model(
            pay6, "Yes", verifier_fn=ScriptedVerifier([{"verdict": "maybe", "reason": "dunno"}])
        )
        self.assertEqual(verdict_bad, "unclear")

        # Valid verbatim quote + matching shown_terms + verifier "yes" -> allowed in one go!
        ok, reason = check_confirm_allowed(
            pay6,
            "I'll buy a bowl of noodles.",
            created_this_turn=True,
            agree_quote="I'll buy a bowl of noodles",
            shown_terms=shown6,
            verifier_fn=v_yes,
        )
        self.assertTrue(ok, reason)
        self.assertEqual(len(v_yes.calls), 1)

        # Unshown price (pay36 with shown_terms=None) must wait even with verbatim quote + yes verifier
        pay36 = {
            "proposal_id": "prop-0002",
            "action": "pay",
            "summary": "Pay 36 scrip for 2 bunk nights",
            "cost": {"money": 36, "minutes": 0},
        }
        ok, reason = check_confirm_allowed(
            pay36,
            "I pay for two nights on my bunk.",
            created_this_turn=True,
            agree_quote="I pay for two nights",
            shown_terms=None,
            verifier_fn=v_yes,
        )
        self.assertFalse(ok)
        self.assertIn("36 scrip", reason)

        # Pending from earlier turn (created_this_turn=False) with unchanged shown_terms -> allowed!
        ok, reason = check_confirm_allowed(
            pay36,
            "Yes, pay the 36 scrip.",
            created_this_turn=False,
            agree_quote="Yes, pay the 36 scrip",
            shown_terms=proposal_terms_snapshot(pay36),
            verifier_fn=v_yes,
        )
        self.assertTrue(ok, reason)

        # Changed terms on pending proposal (18 -> 36) -> blocked with diff!
        ok, reason = check_confirm_allowed(
            pay36,
            "Yes, pay it.",
            created_this_turn=False,
            agree_quote="Yes, pay it",
            shown_terms={"action": "pay", "money": 18, "pay": 0, "minutes": 0, "irreversible": False, "dangerous": False},
            verifier_fn=v_yes,
        )
        self.assertFalse(ok)
        self.assertIn("18 to 36", reason)

        # Risky attempt must never auto-confirm on the same turn
        dmg = {
            "proposal_id": "prop-0003",
            "action": "attempt",
            "summary": "Improvised attempt: Pry open seal",
            "cost": {"money": 0, "minutes": 10},
            "acts": [{"act": "damage", "target": "Patient Margin", "key": "seal_leak_kpa_hr", "amount": 0.2}],
        }
        ok, _ = check_confirm_allowed(
            dmg,
            "I pry open the seal housing.",
            created_this_turn=True,
            agree_quote="I pry open the seal housing",
            verifier_fn=v_yes,
        )
        self.assertFalse(ok)
        ok, _ = check_confirm_allowed(
            dmg,
            "Yes, do it.",
            created_this_turn=False,
            agree_quote="Yes, do it",
            shown_terms=proposal_terms_snapshot(dmg),
            verifier_fn=v_yes,
        )
        self.assertTrue(ok)

        # tell with reveal_source=True always waits a turn; reveal_source=False goes through with verifier yes
        tell_priv = {
            "proposal_id": "prop-0004",
            "action": "tell",
            "summary": "Disclose note-1 to Wanjiru Lindqvist",
            "cost": {"money": 0, "minutes": 0},
            "reveal_source": False,
        }
        ok, _ = check_confirm_allowed(
            tell_priv,
            "Tell Wanjiru about the leak, keep my source private.",
            created_this_turn=True,
            agree_quote="Tell Wanjiru about the leak",
            verifier_fn=v_yes,
        )
        self.assertTrue(ok)

        tell_expose = dict(tell_priv, reveal_source=True)
        ok, _ = check_confirm_allowed(
            tell_expose,
            "Tell Wanjiru and name Dov as the source.",
            created_this_turn=True,
            agree_quote="Tell Wanjiru and name Dov",
            verifier_fn=v_yes,
        )
        self.assertFalse(ok)
        ok, _ = check_confirm_allowed(
            tell_expose,
            "Yes, tell her and name Dov.",
            created_this_turn=False,
            agree_quote="Yes, tell her and name Dov",
            shown_terms=proposal_terms_snapshot(tell_expose),
            verifier_fn=v_yes,
        )
        self.assertTrue(ok)

        # Direct long wait / job work / job quit / contract cancel guarded via --agree + verifier (no word lists)
        ok, _ = check_direct_command_allowed(["wait", "4h"], "I look around the counter.", agree_quote=None, verifier_fn=v_yes)
        self.assertFalse(ok)
        ok, _ = check_direct_command_allowed(
            ["wait", "4h"], "I wait four hours here.", agree_quote="wait four hours", verifier_fn=v_yes
        )
        self.assertTrue(ok)
        ok, _ = check_direct_command_allowed(
            ["job", "work"], "When can I start?", agree_quote="start", verifier_fn=v_no
        )
        self.assertFalse(ok)
        ok, _ = check_direct_command_allowed(
            ["job", "quit"], "I'm done with this job, I quit.", agree_quote="I quit", verifier_fn=v_yes
        )
        self.assertTrue(ok)
        ok, _ = check_direct_command_allowed(
            ["contract", "cancel", "c-1"], "Pull back the offer.", agree_quote="Pull back", verifier_fn=v_yes
        )
        self.assertTrue(ok)

        # Verifier prompt contains ONLY proposal and player line (no guide, no scene, no secrets)
        vprompt = build_verifier_prompt(pay6, "Sí, pon los seis scrip.")
        self.assertIn("PROPOSAL:", vprompt)
        self.assertIn("PLAYER'S LATEST LINE:", vprompt)
        self.assertIn("Sí, pon los seis scrip.", vprompt)
        self.assertNotIn("<SCENE>", vprompt)
        self.assertNotIn("<STORYTELLER_GUIDE>", vprompt)

    def test_structured_terms_diff_catches_unshown_and_changed_terms(self) -> None:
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
        }
        cur = proposal_terms_snapshot(counter_shift)
        self.assertEqual(diff_proposal_terms(cur, cur), [])

        # Missing duration (clinic-parcel in opening)
        clinic = {
            "action": "job_take",
            "job_id": "clinic-parcel",
            "pay": 15,
            "cost": {"money": 0, "minutes": 120},
        }
        shown_clinic_opening = {"action": "job_take", "money": 0, "pay": 15, "minutes": None, "irreversible": False, "dangerous": False}
        diffs = diff_proposal_terms(shown_clinic_opening, proposal_terms_snapshot(clinic))
        self.assertTrue(any("duration" in d and "120" in d for d in diffs), diffs)

        # Changed pay (30 -> 38)
        shown_old_pay = dict(cur, pay=30)
        diffs2 = diff_proposal_terms(shown_old_pay, cur)
        self.assertTrue(any("30 to 38" in d for d in diffs2), diffs2)

        # Dropped meal (True -> False)
        no_meal = dict(counter_shift, includes_meal=False)
        diffs3 = diff_proposal_terms(cur, proposal_terms_snapshot(no_meal))
        self.assertTrue(any("meal" in d for d in diffs3), diffs3)


class TestPlaySession(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = make_test_scratch(self.id())
        self.save_path = self.scratch / "campaign.db"

    def tearDown(self) -> None:
        cleanup_scratch(self.scratch)

    def test_new_always_sealed_and_unsealed_save_refused(self) -> None:
        model = ScriptedModel([{"commands": [], "narration": "Quiet morning at the counter."}])
        sess = PlaySession(self.save_path, model_fn=model, verifier_fn=ScriptedVerifier(default="yes"))
        created = sess.start_new(seed=1, player_name="Ada", clock_mode="test")
        self.assertTrue(created.get("sealed"))
        self.assertTrue(sess.bridge.verify_sealed())

        # Create an unsealed save and verify PlaySession refuses to open it
        unsealed = self.scratch / "unsealed.db"
        with Engine(str(unsealed)) as eng:
            eng.new_campaign(seed=1, player_name="Ada", clock_mode="test", sealed=False)

        bad_model = ScriptedModel([])
        bad_sess = PlaySession(unsealed, model_fn=bad_model, verifier_fn=ScriptedVerifier(default="yes"))
        with self.assertRaises(RuntimeError) as ctx:
            bad_sess.open_existing()
        self.assertIn("not a sealed save", str(ctx.exception))
        self.assertEqual(len(bad_model.prompts), 0)

    def test_runner_blocks_unagreed_payment_and_injects_real_by_player(self) -> None:
        sess_init = PlaySession(self.save_path, model_fn=ScriptedModel([]), verifier_fn=ScriptedVerifier(default="yes"))
        sess_init.start_new(seed=1, player_name="Ada", clock_mode="test")
        sc0 = sess_init.bridge.get_scene()
        wanjiru_ref = next(
            p["ref"] for p in sc0["people"] if "kettle" in (p.get("seen_as") or "").lower()
        )

        # Turn 1: player asks a question; model tries to sneak pay + confirm with forged --agree -> blocked!
        # Turn 2: player agrees; model passes real --agree + forged --by-player -> real line injected!
        model = ScriptedModel([
            {
                "commands": [
                    ["pay", wanjiru_ref, "6", "--for", "bowl of noodles"],
                    ["confirm", "prop-0001", "--agree", "Yes buy noodles", "--by-player", "MODEL FORGED AGREEMENT"],
                ],
                "narration": None,
            },
            {
                "commands": [],
                "narration": "A bowl of noodles is 6 scrip. Want one?",
            },
            {
                "commands": [
                    ["confirm", "prop-0001", "--agree", "Yes, I will take a hot bowl", "--by-player", "FORGED TEXT FROM MODEL"],
                ],
                "narration": None,
            },
            {
                "commands": [],
                "narration": "She clips a hot bowl onto the ring and takes 6 scrip.",
            },
        ])
        verifier = ScriptedVerifier([{"verdict": "yes", "reason": "clear agreement"}])

        sess = PlaySession(self.save_path, model_fn=model, verifier_fn=verifier)
        sess.open_existing(force_resume=False)

        # Turn 1: forged --agree quote -> confirm blocked, balance remains 212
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
                    ["confirm", "prop-0001", "--agree", "What shifts"],
                ],
                "narration": None,
            },
            {
                "commands": [],
                "narration": "The counter shift is four hours for 38 scrip plus a meal; other clocks keep moving. Want it?",
            },
        ])
        verifier = ScriptedVerifier([{"verdict": "no", "reason": "player only asked a question"}])
        sess = PlaySession(self.save_path, model_fn=model, verifier_fn=verifier)
        sess.start_new(seed=1, player_name="Ada", clock_mode="test")
        res = sess.run_turn("What shifts do you have open right now?")
        self.assertTrue(res.ok)
        self.assertTrue(res.commands_run[0]["rejected"])
        self.assertTrue(res.commands_run[1]["rejected"])
        self.assertTrue(res.commands_run[2]["rejected"])
        self.assertTrue(res.commands_run[2].get("blocked_by_runner"))
        self.assertFalse(res.commands_run[3]["rejected"])
        self.assertTrue(res.commands_run[4]["rejected"])
        self.assertTrue(res.commands_run[4].get("blocked_by_runner"))
        sc = sess.bridge.get_scene()
        self.assertEqual(sc["game_minute"], 0)
        self.assertEqual(sc["active_jobs"], [])

    def test_chat_memory_bounded_and_resume_uses_recap(self) -> None:
        responses = [{"commands": [], "narration": f"Reply {i}."} for i in range(1, 6)]
        model = ScriptedModel(responses)
        sess = PlaySession(self.save_path, chat_window=2, model_fn=model, verifier_fn=ScriptedVerifier(default="yes"))
        sess.start_new(seed=1, player_name="Ada", clock_mode="test")

        for i in range(1, 5):
            res = sess.run_turn(f"Unique line number {i}.")
            self.assertTrue(res.ok)

        p4 = model.prompts[3]
        self.assertNotIn("Unique line number 1.", p4)
        self.assertNotIn("OPENING:", p4)
        self.assertIn("Unique line number 2.", p4)
        self.assertIn("Unique line number 3.", p4)
        self.assertNotIn("<RECAP>", p4)

        sess.end_session()
        sess2 = PlaySession(self.save_path, chat_window=2, model_fn=model, verifier_fn=ScriptedVerifier(default="yes"))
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
        model = ScriptedModel([
            {"commands": [["move", "docks-concourse"]], "narration": None},
            RuntimeError("simulated network drop"),
            {"commands": [["move", "docks-concourse"]], "narration": None},
            "not valid json at all",
            "still not json",
            {"commands": [], "narration": "Steam rises from the kettle behind the counter."},
        ])
        sess = PlaySession(self.save_path, model_fn=model, verifier_fn=ScriptedVerifier(default="yes"))
        sess.start_new(seed=1, player_name="Ada", clock_mode="test")
        self.assertEqual(sess.bridge.get_scene()["place"]["id"], "wanjiru-counter")

        r_fail1 = sess.run_turn("I walk to the concourse.")
        self.assertFalse(r_fail1.ok)
        self.assertTrue(r_fail1.save_restored)
        self.assertIn("unchanged", r_fail1.narration.lower())
        self.assertEqual(sess.bridge.get_scene()["place"]["id"], "wanjiru-counter")

        r_fail2 = sess.run_turn("Try walking to the concourse again.")
        self.assertFalse(r_fail2.ok)
        self.assertTrue(r_fail2.save_restored)
        self.assertEqual(sess.bridge.get_scene()["place"]["id"], "wanjiru-counter")

        r_ok = sess.run_turn("I stay at the counter.")
        self.assertTrue(r_ok.ok)
        self.assertEqual(r_ok.turn, 1)
        self.assertEqual(r_ok.narration, "Steam rises from the kettle behind the counter.")

        tpath = transcript_path_for_save(self.save_path)
        self.assertTrue(tpath.exists())
        records = [json.loads(line) for line in tpath.read_text(encoding="utf-8").splitlines() if line.strip()]
        turn_recs = [r for r in records if r.get("kind") == "turn"]
        self.assertEqual(len(turn_recs), 3)
        self.assertFalse(turn_recs[0]["ok"])
        self.assertFalse(turn_recs[1]["ok"])
        self.assertTrue(turn_recs[2]["ok"])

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
                verifier_fn=ScriptedVerifier(default="yes"),
            )
        self.assertEqual(rc1, 0, err1.getvalue())
        self.assertIn("She pours hot water over the noodles.", out1.getvalue())
        self.assertTrue(transcript_path_for_save(self.save_path).exists())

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
                verifier_fn=ScriptedVerifier(default="yes"),
            )
        self.assertEqual(rc2, 0, err2.getvalue())
        self.assertIn("Still early morning at Wanjiru's Counter.", out2.getvalue())
        self.assertIn("<RECAP>", m2.prompts[0])
        self.assertNotIn("I nod to the woman behind the kettle.", m2.prompts[0])

    def test_seed5_counter_shift_proposes_and_confirms_in_one_go(self) -> None:
        player_line = "I tell her I'll take the counter shift."
        model = ScriptedModel([
            {"commands": [["job", "take", "counter-shift"]], "narration": None},
            {"commands": [["confirm", "prop-0001", "--agree", "I'll take the counter shift"]], "narration": None},
            {
                "commands": [],
                "narration": "She reaches under the counter, slides a folded apron across to you, and nods toward the kettle.",
            },
        ])
        verifier = ScriptedVerifier([{"verdict": "yes", "reason": "player explicitly takes counter shift"}])
        sess = PlaySession(self.save_path, model_fn=model, verifier_fn=verifier)
        sess.start_new(seed=5, player_name="Kash", clock_mode="test")

        res = sess.run_turn(player_line)
        self.assertTrue(res.ok)
        self.assertEqual(len(res.commands_run), 2)
        self.assertFalse(res.commands_run[0]["rejected"])
        self.assertFalse(res.commands_run[1]["rejected"])
        self.assertTrue(res.commands_run[1]["output"]["ok"])

        self.assertIn("<CONFIRM_GUIDANCE>", model.prompts[1])
        self.assertIn("confirm prop-0001 now", model.prompts[1].lower())

        sc = sess.bridge.get_scene()
        self.assertEqual([j["id"] for j in sc["active_jobs"]], ["counter-shift"])
        conn = sqlite3.connect(str(self.save_path))
        row = conn.execute(
            "SELECT payload_json FROM events WHERE event_type = 'proposal_confirmed' ORDER BY seq DESC LIMIT 1"
        ).fetchone()
        conn.close()
        self.assertIsNotNone(row)
        self.assertEqual(json.loads(row[0])["by_player"], player_line)

    def test_earlier_known_terms_persist_past_chat_window(self) -> None:
        model = ScriptedModel([
            {"commands": [["job", "list"]], "narration": None},
            {"commands": [], "narration": "She reminds you the four-hour counter shift pays 38 scrip plus a hot meal."},
            {"commands": [], "narration": "Steam curls off the broth kettle."},
            {"commands": [], "narration": "A freight cart rattles past on the concourse."},
            {"commands": [["job", "take", "counter-shift"]], "narration": None},
            {"commands": [["confirm", "prop-0001", "--agree", "I'll take the counter shift"]], "narration": None},
            {"commands": [], "narration": "She hands over an apron and points to the sink."},
        ])
        sess = PlaySession(self.save_path, chat_window=2, model_fn=model, verifier_fn=ScriptedVerifier(default="yes"))
        sess.start_new(seed=5, player_name="Kash", clock_mode="test")

        for i in range(3):
            r = sess.run_turn(f"Filler turn {i + 1}.")
            self.assertTrue(r.ok)

        r4 = sess.run_turn("Alright, I'll take the counter shift.")
        self.assertTrue(r4.ok)
        self.assertFalse(r4.commands_run[1]["rejected"])
        self.assertTrue(r4.commands_run[1]["output"]["ok"])
        self.assertEqual([j["id"] for j in sess.bridge.get_scene()["active_jobs"]], ["counter-shift"])

    def test_unshown_term_blocks_same_turn_confirm_and_guides_model_to_ask(self) -> None:
        # Opening for seed 5 mentions clinic parcel "by 09:00 for 15" but NOT its 2-hour duration.
        model = ScriptedModel([
            {"commands": [["job", "take", "clinic-parcel"]], "narration": None},
            {"commands": [["confirm", "prop-0001", "--agree", "I'll take the clinic parcel"]], "narration": None},
            {
                "commands": [],
                "narration": "The parcel run pays 15 scrip and takes about two hours to the Spinning Ward Clinic by 09:00. Want to take it?",
            },
        ])
        sess = PlaySession(self.save_path, model_fn=model, verifier_fn=ScriptedVerifier(default="yes"))
        sess.start_new(seed=5, player_name="Kash", clock_mode="test")

        res = sess.run_turn("I'll take the clinic parcel.")
        self.assertTrue(res.ok)
        self.assertIn("<CONFIRM_GUIDANCE>", model.prompts[1])
        self.assertIn("do not confirm yet", model.prompts[1].lower())
        self.assertTrue(res.commands_run[1]["rejected"])
        self.assertTrue(res.commands_run[1].get("blocked_by_runner"))
        self.assertEqual(sess.bridge.get_scene()["active_jobs"], [])

    def test_play_persists_safe_details_from_narration_and_rejects_unsafe(self) -> None:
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
        sess = PlaySession(self.save_path, model_fn=model, verifier_fn=ScriptedVerifier(default="yes"))
        sess.start_new(seed=5, player_name="Alex", clock_mode="test")

        res = sess.run_turn("Morning. Bowl of noodles when you have a second.")
        self.assertTrue(res.ok)
        sc = res.scene_after
        self.assertIsNotNone(sc)
        w = next(p for p in sc["people"] if p.get("id") == "wanjiru-lindqvist")
        self.assertEqual(len(w["details"]), 1)
        self.assertEqual(w["details"][0]["subject"], "tastes")
        self.assertIn("barley tea", w["details"][0]["text"])

    def test_fifteenth_play_records_exchanges_and_revises_repeats(self) -> None:
        # Structural checks catch already-met re-intro and exact repeated sentence without phrase lists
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
                "Wanjiru wipes the counter and says she remembers who pays a bowl back.",
                player_line="Still quiet?",
                recent_exchanges=[{
                    "player": "hi",
                    "narration": "Wanjiru wipes the counter and says she remembers who pays a bowl back.",
                }],
                command_results=[],
                scene_json={"people": []},
            )
        )

        # Runner auto-records both sides of talk AND revises once on repetition
        model = ScriptedModel([
            {"commands": [["talk", "kettle", "--act", "ask", "--topic", "hello"]], "narration": None},
            {"commands": [], "narration": "Wanjiru wipes the counter and says she remembers who pays a bowl back."},
            {"commands": [["talk", "Wanjiru Lindqvist", "--act", "sit_quietly", "--topic", "sit"]], "narration": None},
            {"commands": [], "narration": "Wanjiru wipes the counter and says she remembers who pays a bowl back."},
            {"commands": [], "narration": "Wanjiru slides a fresh cup near your hand and lets the quiet stand."},
        ])
        sess = PlaySession(self.save_path, model_fn=model, verifier_fn=ScriptedVerifier(default="yes"))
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
        v_yes = ScriptedVerifier(default="yes")

        # --- Case 1: s304 Turn 30 ("Yes, put the six scrip through" -> pay:6 already known from opening) ---
        s304_save = self.scratch / "reg_s304.db"
        s304_model = ScriptedModel([
            {"commands": [["pay", "wanjiru-lindqvist", "6", "--for", "noodles"]], "narration": None},
            {"commands": [["confirm", "prop-0001", "--agree", "Yes, put the six scrip through for the noodles"]], "narration": None},
            {"commands": [], "narration": "Wanjiru clips a hot bowl onto the rail for six scrip."},
        ])
        s304_sess = PlaySession(s304_save, model_fn=s304_model, verifier_fn=v_yes)
        s304_sess.start_new(seed=304, player_name="Alex", clock_mode="test")
        s304_sess.bridge.run_narrator_command(["talk", "kettle", "--act", "ask", "--topic", "hello"])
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

        # --- Case 2: s301 Turns 24-26 (Free read-only Port Office records lookup -> needs NO question/agree/verifier!) ---
        s301_act_save = self.scratch / "reg_s301_act.db"
        s301_act_model = ScriptedModel([
            {"commands": [["act", "check-public-filing"]], "narration": None},
            {"commands": [["confirm", "prop-0001"]], "narration": None},
            {"commands": [], "narration": "Twenty minutes at the terminal brings up Patient Margin's inspection filing."},
        ])
        # Notice verifier_fn=None proves free read-only act needs NO verifier call at all!
        s301_act_sess = PlaySession(s301_act_save, model_fn=s301_act_model, verifier_fn=None)
        s301_act_sess.start_new(seed=1, player_name="Alex", clock_mode="test")
        s301_act_sess.bridge.run_narrator_command(["talk", "kettle", "--act", "ask", "--topic", "Patient Margin cargo door"])
        s301_act_sess.bridge.run_narrator_command(["wait", "175m"])
        s301_act_sess.bridge.run_narrator_command(["move", "docks-concourse"])
        s301_act_sess.bridge.run_narrator_command(["move", "port-office"])
        t_before_act = s301_act_sess.bridge.get_scene()["time"]
        r_301_t24 = s301_act_sess.run_turn(
            "I head for the Port Office to check the public hull filings on Patient Margin before I go back to Berth 14."
        )
        self.assertTrue(r_301_t24.ok)
        self.assertFalse(any(cr.get("rejected") for cr in r_301_t24.commands_run), r_301_t24.commands_run)
        self.assertGreater(r_301_t24.scene_after["time"], t_before_act)

        # Rule 4: Backwards clock check catches 10:15 -> 09:55 regression
        self.assertIsNotNone(
            check_clock_regression(
                "The terminal screen is still blank at 09:55—no record has come up yet.",
                scene_time="2260-08-14T10:15:00Z",
                recent_exchanges=[{"player": "go", "narration": "At 10:15 the terminal loads."}],
            )
        )

        # --- Case 3: s301 Turn 20 (Petra's chalk run — already raised in engine state -> known_terms populated structurally!) ---
        s301_petra_save = self.scratch / "reg_s301_petra.db"
        s301_petra_model = ScriptedModel([
            {"commands": [["request", "do", "petra-chalk-sticks"]], "narration": None},
            {"commands": [["confirm", "prop-0001", "--agree", "I'll fetch the chalk"]], "narration": None},
            {"commands": [], "narration": "You fetch the box of chalk for three scrip and Petra hands over twenty."},
        ])
        s301_petra_sess = PlaySession(s301_petra_save, model_fn=s301_petra_model, verifier_fn=v_yes)
        s301_petra_sess.start_new(seed=1, player_name="Alex", clock_mode="test")
        s301_petra_sess.bridge.run_narrator_command(["wait", "30m"])
        s301_petra_sess.bridge.run_narrator_command(["move", "docks-concourse"])
        s301_petra_sess.bridge.run_narrator_command(["move", "repair-yard"])
        s301_petra_sess.bridge.run_narrator_command(["talk", "petra-solis", "--act", "ask", "--topic", "need any help?"])
        r_petra_t20 = s301_petra_sess.run_turn(
            "I'll fetch the chalk—three scrip at the concourse stall, twenty back. "
            "The seal question can wait for the port inspector; I'm not asking you to stamp a clearance you don't hold."
        )
        self.assertTrue(r_petra_t20.ok)
        self.assertFalse(any(cr.get("rejected") for cr in r_petra_t20.commands_run), r_petra_t20.commands_run)
        self.assertEqual(r_petra_t20.scene_after["pending_proposals"], [])

        # --- Case 4: s303 Turn 14 (Sunniva headband errand completes in ONE turn across 3 command rounds!) ---
        s303_save = self.scratch / "reg_s303.db"
        s303_model = ScriptedModel([
            {"commands": [["request", "list"], ["talk", "leocadia-nwosu", "--act", "say_goodbye", "--topic", "heading back to Sunniva"]], "narration": None},
            {"commands": [["move", "clinic-spinning-ward"], ["request", "do", "sunniva-soft-hairbands"]], "narration": None},
            {"commands": [["confirm", "prop-0001", "--agree", "I'll drop these with Sunniva"]], "narration": None},
            {"commands": [], "narration": "You drop the cotton bands on Sunniva's desk and she hands you fourteen scrip."},
        ])
        s303_sess = PlaySession(s303_save, model_fn=s303_model, verifier_fn=v_yes)
        s303_sess.start_new(seed=303, player_name="Alex", clock_mode="test")
        s303_sess.bridge.run_narrator_command(["wait", "90m"])
        s303_sess.bridge.run_narrator_command(["move", "docks-concourse"])
        s303_sess.bridge.run_narrator_command(["move", "inner-rings-commons"])
        s303_sess.bridge.run_narrator_command(["move", "middle-rings-plaza"])
        s303_sess.bridge.run_narrator_command(["talk", "leocadia-nwosu", "--act", "ask", "--topic", "hello"])
        s303_sess.bridge.run_narrator_command(["move", "clinic-spinning-ward"])
        s303_sess.bridge.run_narrator_command(["talk", "sunniva-achebe", "--act", "ask", "--topic", "need any help?"])
        s303_sess.bridge.run_narrator_command(["move", "middle-rings-plaza"])
        # Record sunniva-soft-hairbands as already raised when the player heard it at the clinic
        s303_sess.record_shown_terms(
            "request:sunniva-soft-hairbands",
            {"action": "request_do", "money": 2, "pay": 14, "minutes": 20, "irreversible": False, "dangerous": False},
        )
        r_303 = s303_sess.run_turn(
            'I buy a pack of elastic bands for two scrip and head back toward the clinic. "Leocadia, I\'ll drop these '
            'with Sunniva—she was gentle with you the morning you woke there—then I\'m due at Wanjiru\'s for the chili sack before her evening rush."'
        )
        self.assertTrue(r_303.ok)
        self.assertFalse(any(cr.get("rejected") for cr in r_303.commands_run), r_303.commands_run)
        self.assertEqual(r_303.scene_after["pending_proposals"], [])

        # --- Case 5: s302 Turn 7 & Turn 21 (Scene move / job work pauses when NPC just asked the player a fresh question) ---
        s302_save = self.scratch / "reg_s302.db"
        s302_model = ScriptedModel([
            {"commands": [["talk", "older", "--act", "ask", "--topic", "need any help with that paperback?"], ["move", "wanjiru-counter"]], "narration": None},
            {"commands": [], "narration": "Jorgen asks whether you read much or prefer keeping your hands busy."},
        ])
        s302_sess = PlaySession(s302_save, model_fn=s302_model, verifier_fn=v_yes)
        s302_sess.start_new(seed=302, player_name="Alex", clock_mode="test")
        s302_sess.bridge.run_narrator_command(["wait", "4d", "--through"])
        s302_sess.bridge.run_narrator_command(["wait", "70m", "--through"])
        s302_sess.bridge.run_narrator_command(["move", "old-company-decks-3"])
        r_302 = s302_sess.run_turn(
            '"Thanks—I\'ll head down to the counter in a minute." I notice the loose pages in his book and ask if he needs a hand before I head that way.'
        )
        self.assertTrue(r_302.ok)
        self.assertEqual(r_302.scene_after["place"]["id"], "old-company-decks-3")
        self.assertTrue(
            any(cr.get("blocked_by_runner") and cr.get("command", [""])[0] == "move" for cr in r_302.commands_run),
            r_302.commands_run,
        )

        # Case 5b: job work pauses when a resident in the room just asked the player a fresh question
        s302_shift_save = self.scratch / "reg_s302_t21.db"
        s302_shift_model = ScriptedModel([
            {"commands": [["job", "take", "dock-loading-shift"], ["talk", "satchel", "--act", "ask", "--topic", "need any help?"]], "narration": None},
            {"commands": [["confirm", "prop-0001", "--agree", "I'll take the four-hour dock loading shift"], ["job", "work", "--agree", "put me on it now"]], "narration": None},
            {"commands": [], "narration": "You sign onto the dock loading shift, and before you start hauling, Amara asks what the oddest thing you hauled across a port was."},
        ])
        s302_shift_sess = PlaySession(s302_shift_save, model_fn=s302_shift_model, verifier_fn=v_yes)
        s302_shift_sess.start_new(seed=1, player_name="Alex", clock_mode="test")
        s302_shift_sess.bridge.run_narrator_command(["wait", "90m", "--through"])
        s302_shift_sess.bridge.run_narrator_command(["move", "docks-concourse"])
        s302_shift_sess.record_shown_terms(
            "job:dock-loading-shift",
            {"action": "job_take", "money": 0, "pay": 32, "minutes": 240, "irreversible": False, "dangerous": False},
        )
        r_302_t21 = s302_shift_sess.run_turn(
            "I'll take the four-hour dock loading shift for thirty-two scrip—put me on it now. Do you need any help with anything before I start?"
        )
        self.assertTrue(r_302_t21.ok)
        self.assertTrue(
            any(cr.get("blocked_by_runner") and cr.get("command") == ["job", "work", "--agree", "put me on it now"] for cr in r_302_t21.commands_run),
            f"Expected job work paused over fresh NPC question: {r_302_t21.commands_run}",
        )
        self.assertLess(r_302_t21.scene_after["time"], "2260-08-14T09:30:00Z")

        # --- Case 6: Rule 3 (<ENGINE_REFUSAL> injected directly into follow-up prompt whenever engine refuses) ---
        ref_save = self.scratch / "reg_refusal.db"
        ref_model = ScriptedModel([
            {"commands": [["pay", "wanjiru-lindqvist", "9999", "--for", "whole counter"]], "narration": None},
            {"commands": [], "narration": "You do not have enough scrip for that."},
        ])
        ref_sess = PlaySession(ref_save, model_fn=ref_model, verifier_fn=v_yes)
        ref_sess.start_new(seed=1, player_name="Alex", clock_mode="test")
        r_ref = ref_sess.run_turn("Buy the whole counter for 9999 scrip.")
        self.assertTrue(r_ref.ok)
        self.assertIn("<ENGINE_REFUSAL>", ref_model.prompts[1])
        self.assertIn("Insufficient funds", ref_model.prompts[1])

    def test_seventh_review_finding_02_inverted_consent_and_two_gaps(self) -> None:
        """Finding 2: default-guarded consent, Gap 1 (verifier sees last storyteller line), Gap 2 (per-payee pay keys)."""
        from tools.play import proposal_key

        # Gap 1: build_verifier_prompt includes storyteller's last message
        pay_dov = {
            "action": "pay",
            "to": "Dov Amadi",
            "summary": "Pay 6 scrip to Dov Amadi for: tool deposit",
            "cost": {"money": 6, "minutes": 0},
        }
        pay_wanjiru = {
            "action": "pay",
            "to": "Wanjiru Lindqvist",
            "summary": "Pay 6 scrip to Wanjiru Lindqvist for: bowl of noodles",
            "cost": {"money": 6, "minutes": 0},
        }
        vp = build_verifier_prompt(
            pay_dov,
            "Sure, sounds good!",
            last_storyteller_line="Wanjiru asks whether you want extra chili oil on your noodles.",
        )
        self.assertIn("STORYTELLER'S LAST MESSAGE TO THE PLAYER:", vp)
        self.assertIn("extra chili oil", vp)

        # Gap 2: Two payments of the same size to different people have DIFFERENT proposal_key and diff cleanly!
        self.assertNotEqual(proposal_key(pay_wanjiru), proposal_key(pay_dov))
        self.assertEqual(proposal_key(pay_wanjiru), "pay:wanjiru-lindqvist:6")
        self.assertEqual(proposal_key(pay_dov), "pay:dov-amadi:6")
        diffs = diff_proposal_terms(proposal_terms_snapshot(pay_wanjiru), proposal_terms_snapshot(pay_dov))
        self.assertTrue(any("recipient changed" in d for d in diffs), diffs)

        # Opening 6-scrip Wanjiru terms MUST NOT unlock an unshown 6-scrip payment to Tunde in PlaySession!
        v_rec = ScriptedVerifier(default="yes")
        save2 = self.scratch / "finding-02-gaps.db"
        m2 = ScriptedModel([
            {"commands": [], "narration": "Tunde asks if you like the morning broth here."},
            {
                "commands": [
                    ["pay", "tunde-bhatt", "6", "--for", "mystery fee"],
                    ["confirm", "prop-0001", "--agree", "Sure, sounds good"],
                ],
                "narration": None,
            },
            {"commands": [], "narration": "That would cost six scrip to Tunde—want to pay him?"},
        ])
        sess2 = PlaySession(save2, model_fn=m2, verifier_fn=v_rec)
        sess2.start_new(seed=1, player_name="Alex", clock_mode="test")
        sess2.bridge.run_narrator_command(["talk", "loader", "--act", "ask", "--topic", "hello"])
        r1 = sess2.run_turn("I nod at Tunde.")
        self.assertTrue(r1.ok)
        r2 = sess2.run_turn("Sure, sounds good.")
        self.assertTrue(r2.ok)
        # Confirm was blocked because Tunde's 6-scrip price was NEVER shown (Wanjiru's 6-scrip bowl doesn't match Tunde!)
        self.assertTrue(
            any(cr.get("blocked_by_runner") and cr.get("command", [""])[0] == "confirm" for cr in r2.commands_run),
            r2.commands_run,
        )

        # When verifying a real pending proposal on Turn 3, verifier receives `last_storyteller_line` from Turn 2!
        m3 = ScriptedModel([
            {"commands": [["confirm", "prop-0001", "--agree", "Yes, pay Tunde"]], "narration": None},
            {"commands": [], "narration": "Paid Tunde six scrip."},
        ])
        sess2.model_fn = m3
        r3 = sess2.run_turn("Yes, pay Tunde.")
        self.assertTrue(r3.ok)
        self.assertEqual(len(v_rec.calls), 1)
        self.assertIn("six scrip to Tunde", v_rec.calls[0]["proposal"].get("last_storyteller_line", ""))

        # Direct commands: newly guarded commands + unknown commands fail closed; read-only commands pass
        for cmd in (
            ["promise", "break", "prom-0001"],
            ["promise", "keep", "prom-0001"],
            ["request", "fail", "req-1"],
            ["request", "refuse", "req-1"],
            ["apprentice", "end", "appr-1"],
            ["apprentice", "train", "appr-1"],
            ["course", "drill", "vacuum-safety-cert"],
            ["course", "exam", "vacuum-safety-cert"],
            ["future_mutating_cmd", "do_thing"],
        ):
            ok_d, _ = check_direct_command_allowed(cmd, "No, wait.", agree_quote=None, verifier_fn=v_rec)
            self.assertFalse(ok_d, f"Expected direct command {cmd} to fail closed")
        for safe_cmd in (["look"], ["people"], ["job", "list"], ["course", "list"], ["request", "list"], ["wait", "15m"]):
            ok_s, _ = check_direct_command_allowed(safe_cmd, "Just checking.", agree_quote=None, verifier_fn=None)
            self.assertTrue(ok_s, f"Expected safe command {safe_cmd} allowed without verifier")

    def test_cli_subcommands_partitioned_between_allowed_and_blocked(self) -> None:
        """Every CLI subcommand must be in ALLOWED_SUBCOMMANDS or STORYTELLER_BLOCKED_SUBCOMMANDS (with a reason), and every allowed one in COMMAND_PROTOCOL."""
        from methuselah.cli import all_cli_subcommands
        from tools.play import COMMAND_PROTOCOL
        from tools.runtime.bridge import ALLOWED_SUBCOMMANDS, STORYTELLER_BLOCKED_SUBCOMMANDS

        cli_cmds = set(all_cli_subcommands().keys())
        blocked_cmds = set(STORYTELLER_BLOCKED_SUBCOMMANDS.keys())
        self.assertEqual(ALLOWED_SUBCOMMANDS & blocked_cmds, set(), "Overlap between allowed and blocked commands")
        self.assertEqual(
            ALLOWED_SUBCOMMANDS | blocked_cmds,
            cli_cmds,
            f"Drift between CLI parser and bridge command partition: missing={cli_cmds - (ALLOWED_SUBCOMMANDS | blocked_cmds)}, extra={(ALLOWED_SUBCOMMANDS | blocked_cmds) - cli_cmds}",
        )
        for cmd, reason in STORYTELLER_BLOCKED_SUBCOMMANDS.items():
            self.assertTrue(str(reason).strip(), f"Blocked command {cmd!r} lacks a reason")
        for req_cmd in ("course", "skills", "masters", "apprentice", "commitments", "board", "appointment", "show", "passerby"):
            self.assertIn(req_cmd, ALLOWED_SUBCOMMANDS)
        for cmd in ALLOWED_SUBCOMMANDS:
            self.assertIn(f'["{cmd}"', COMMAND_PROTOCOL, f"Allowed command {cmd!r} missing from COMMAND_PROTOCOL")

    def test_taking_a_board_item_is_guarded_but_reading_is_free(self):
        from methuselah.cli import command_consent_mark

        self.assertEqual(command_consent_mark(["board", "claim", "found-book"]), "guarded_direct")
        self.assertEqual(command_consent_mark(["board"]), "free_short_undoable")
        self.assertEqual(command_consent_mark(["board", "docks-concourse"]), "free_short_undoable")

    def test_every_cli_command_has_engine_consent_mark(self) -> None:
        """Every CLI command and subcommand must declare an engine-owned consent mark in methuselah.cli."""
        from methuselah.cli import (
            CLI_COMMAND_CONSENT_MARKS,
            VALID_CONSENT_MARKS,
            all_cli_command_keys,
            command_consent_mark,
        )
        from tools.play import _direct_command_descriptor

        parser_keys = all_cli_command_keys()
        marked_keys = set(CLI_COMMAND_CONSENT_MARKS.keys())
        self.assertEqual(
            marked_keys,
            parser_keys,
            f"Drift between CLI parser commands and CLI_COMMAND_CONSENT_MARKS: "
            f"unmarked={sorted(parser_keys - marked_keys)}, extra={sorted(marked_keys - parser_keys)}",
        )
        for key, mark in CLI_COMMAND_CONSENT_MARKS.items():
            self.assertIn(mark, VALID_CONSENT_MARKS, f"Invalid consent mark {mark!r} for {key!r}")

        self.assertEqual(command_consent_mark(["contract", "sign", "c1"]), "guarded_direct")
        self.assertEqual(command_consent_mark(["board"]), "free_short_undoable")
        self.assertEqual(command_consent_mark(["board", "docks-concourse"]), "free_short_undoable")
        self.assertEqual(command_consent_mark(["appointment", "list"]), "free_short_undoable")
        self.assertEqual(command_consent_mark(["appointment", "go", "prom-0001"]), "guarded_direct")
        self.assertEqual(command_consent_mark(["unknown_future_cmd"]), "guarded_direct")

        # Structural rule: NO read-only CLI command may ever be consent-gated.
        readonly_commands = [
            ["scene"],
            ["look"],
            ["people"],
            ["people", "--all"],
            ["status"],
            ["recap"],
            ["next"],
            ["what"],
            ["help"],
            ["history"],
            ["why", "note-1"],
            ["ledger"],
            ["commitments"],
            ["skills"],
            ["masters"],
            ["board"],
            ["board", "docks-concourse"],
            ["appointment", "list"],
            ["apprentice", "list"],
            ["contract", "show"],
            ["course", "list"],
            ["detail", "list"],
            ["job", "list"],
            ["promise", "list"],
            ["request", "list"],
            ["salvage", "status"],
            ["salvage", "market"],
            ["salvage", "lots"],
            ["salvage", "wrecks"],
            ["salvage", "filing", "glass-kettle"],
            ["salvage", "inspect", "manifold-bay"],
        ]
        for ro_cmd in readonly_commands:
            with self.subTest(readonly_cmd=ro_cmd):
                self.assertEqual(command_consent_mark(ro_cmd), "free_short_undoable")
                self.assertIsNone(_direct_command_descriptor(ro_cmd, scene_json={"time": "2260-08-14T07:00:00Z"}))
                ok_ro, reason_ro = check_direct_command_allowed(
                    ro_cmd,
                    "Just looking around.",
                    agree_quote=None,
                    scene_json={"time": "2260-08-14T07:00:00Z"},
                    verifier_fn=None,
                )
                self.assertTrue(ok_ro, f"Read-only command {ro_cmd!r} was wrongly gated: {reason_ro}")

        cs_desc = _direct_command_descriptor(
            ["contract", "sign", "c-1"],
            scene_json={"time": "2260-08-14T07:00:00Z", "contracts": [{"id": "c-1", "title": "Repair Loan", "amount": 200}]},
        )
        self.assertIsNotNone(cs_desc)
        self.assertEqual(cs_desc["action"], "contract_sign")
        self.assertTrue(cs_desc["irreversible"])
        self.assertEqual(cs_desc["cost"]["money"], 200)

        ag_desc = _direct_command_descriptor(
            ["appointment", "go", "prom-0001"],
            scene_json={
                "time": "2260-08-14T07:00:00Z",
                "promises": [{"id": "prom-0001", "to": "Wanjiru Lindqvist", "text": "Meet at 09:00", "due_at": "2260-08-15T09:00:00Z"}],
            },
        )
        self.assertIsNotNone(ag_desc)
        self.assertEqual(ag_desc["action"], "appointment_go")
        self.assertEqual(ag_desc["cost"]["minutes"], 26 * 60)

    def test_every_guarded_command_stays_guarded_with_flags_in_every_position(self) -> None:
        """Consent mark is computed from the parsed CLI command, so no flag order can bypass any guarded command."""
        from methuselah.cli import CLI_COMMAND_CONSENT_MARKS, command_consent_mark
        from tools.play import _direct_command_descriptor, check_direct_command_allowed

        scene = {
            "time": "2260-08-14T07:00:00Z",
            "active_jobs": [{"id": "counter-shift", "title": "Counter shift", "pay": 38, "duration_hours": 4, "minutes_remaining": 240}],
            "contracts": [{"id": "c-1", "title": "Repair Loan", "amount": 200}],
            "promises": [{"id": "prom-0001", "to": "Wanjiru Lindqvist", "text": "Meet at 09:00", "due_at": "2260-08-15T09:00:00Z"}],
            "people": [{"id": "petra-solis", "name": "Petra Solis", "requests": [{"id": "req-1", "title": "Chalk", "cost": {"money": 2, "minutes": 20}}]}],
            "available_here": [
                {"kind": "course", "id": "vacuum-safety-cert", "name": "Vac Cert", "drill_hours": 4, "exam_minutes": 120, "retake_fee": 60, "command": ["course", "drill", "vacuum-safety-cert"]},
                {"kind": "teacher", "name": "Hull Craft", "with": "Petra Solis", "skill": "hull-and-seals", "command": ["apprentice", "train", "appr-1"]},
            ],
        }

        # Every guarded_direct command in CLI_COMMAND_CONSENT_MARKS plus `board claim`, with flags in every valid position!
        guarded_variants: dict[tuple[str, ...], list[list[str]]] = {
            ("wait",): [
                ["wait", "2h"],
                ["wait", "--through", "2h"],
                ["wait", "2h", "--through"],
                ["wait", "--until", "18:00"],
                ["wait", "--until=18:00"],
                ["wait", "--through", "--until", "18:00"],
                ["wait", "--until", "18:00", "--through"],
            ],
            ("advance",): [
                ["advance", "2h"],
                ["advance", "--through", "2h"],
                ["advance", "2h", "--through"],
                ["advance", "--until", "18:00", "--through"],
            ],
            ("appointment", "go"): [
                ["appointment", "go"],
                ["appointment", "go", "prom-0001"],
            ],
            ("contract", "sign"): [
                ["contract", "sign", "c-1"],
                ["contract", "sign", "--by", "kash", "c-1"],
                ["contract", "sign", "c-1", "--by", "kash"],
                ["contract", "sign", "--by=kash", "c-1"],
            ],
            ("contract", "cancel"): [
                ["contract", "cancel", "c-1"],
            ],
            ("job", "work"): [
                ["job", "work"],
                ["job", "work", "counter-shift"],
            ],
            ("job", "quit"): [
                ["job", "quit"],
                ["job", "quit", "counter-shift"],
            ],
            ("course", "drill"): [
                ["course", "drill", "vacuum-safety-cert"],
            ],
            ("course", "exam"): [
                ["course", "exam", "vacuum-safety-cert"],
            ],
            ("apprentice", "train"): [
                ["apprentice", "train"],
                ["apprentice", "train", "appr-1"],
            ],
            ("apprentice", "end"): [
                ["apprentice", "end", "appr-1"],
            ],
            ("promise", "keep"): [
                ["promise", "keep", "prom-0001"],
                ["promise", "keep", "--note", "done", "prom-0001"],
                ["promise", "keep", "prom-0001", "--note", "done"],
                ["promise", "keep", "--note=done", "prom-0001"],
            ],
            ("promise", "break"): [
                ["promise", "break", "prom-0001"],
                ["promise", "break", "--note", "missed", "prom-0001"],
                ["promise", "break", "prom-0001", "--note", "missed"],
                ["promise", "break", "--note=missed", "prom-0001"],
            ],
            ("request", "refuse"): [
                ["request", "refuse", "req-1"],
            ],
            ("request", "fail"): [
                ["request", "fail", "req-1"],
            ],
            ("show",): [
                ["show", "prospectus", "--to", "farid-mensah"],
                ["show", "--to", "farid-mensah", "prospectus"],
                ["show", "--to=farid-mensah", "prospectus"],
                ["show", "kestrel", "--to", "farid-mensah", "drift"],
            ],
            ("board", "claim"): [
                ["board", "claim", "found-wool-cuff-warmer"],
                ["board", "--category", "lost_and_found", "claim", "found-wool-cuff-warmer"],
                ["board", "--category=lost_and_found", "claim", "found-wool-cuff-warmer"],
                ["board", "claim", "--category", "lost_and_found", "found-wool-cuff-warmer"],
                ["board", "claim", "found-wool-cuff-warmer", "--category", "lost_and_found"],
            ],
        }

        # Ensure our test covers EVERY guarded_direct command declared in CLI_COMMAND_CONSENT_MARKS
        declared_guarded = {k for k, v in CLI_COMMAND_CONSENT_MARKS.items() if v == "guarded_direct"}
        self.assertTrue(
            declared_guarded.issubset(set(guarded_variants.keys())),
            f"Missing guarded command flag-order tests for: {sorted(declared_guarded - set(guarded_variants.keys()))}",
        )

        for key, variants in guarded_variants.items():
            for argv in variants:
                with self.subTest(key=key, argv=argv):
                    self.assertEqual(
                        command_consent_mark(argv),
                        "guarded_direct",
                        f"Flag order bypassed consent mark for {argv!r}",
                    )
                    desc = _direct_command_descriptor(argv, scene_json=scene)
                    self.assertIsNotNone(desc, f"Guarded command {argv!r} returned None descriptor")
                    from methuselah.cli import parse_cli_command

                    parsed_key, _ = parse_cli_command(argv)
                    if parsed_key is not None:
                        if key == ("contract", "sign"):
                            self.assertEqual(desc["action"], "contract_sign")
                            self.assertEqual(desc["cost"]["money"], 200)
                        elif key == ("appointment", "go"):
                            self.assertEqual(desc["action"], "appointment_go")
                            self.assertGreater(int(desc["cost"]["minutes"]), 0)
                        elif key == ("board", "claim"):
                            self.assertEqual(desc["action"], "board_claim")
                            self.assertIn("found-wool-cuff-warmer", desc["summary"])
                    allowed, _ = check_direct_command_allowed(
                        argv,
                        "No, stop—don't do that!",
                        agree_quote=None,
                        scene_json=scene,
                        verifier_fn=None,
                    )
                    self.assertFalse(allowed, f"Guarded command {argv!r} passed without consent on explicit refusal!")

        # Meanwhile read-only `board` with `--category` in either order remains free_short_undoable!
        for ro_board in (
            ["board"],
            ["board", "docks-concourse"],
            ["board", "--category", "lost_and_found"],
            ["board", "--category", "lost_and_found", "docks-concourse"],
            ["board", "docks-concourse", "--category", "lost_and_found"],
        ):
            with self.subTest(ro_board=ro_board):
                self.assertEqual(command_consent_mark(ro_board), "free_short_undoable")
                self.assertIsNone(_direct_command_descriptor(ro_board, scene_json=scene))

    def test_complete_engine_terms_passed_to_verifier_never_zero(self) -> None:
        """Every guarded direct command passes complete real engine terms (pay, times, fees) to the consent verifier, never 0."""
        from methuselah.clock import parse_duration_seconds
        from tools.play import _direct_command_descriptor

        # `until 18:00` duration parser & wait descriptor from 13:53 -> 247m until 18:00
        self.assertEqual(parse_duration_seconds("until 18:00", now_iso="2260-08-14T13:53:00Z"), 247 * 60)
        scene_sample: dict[str, Any] = {
            "time": "2260-08-14T13:53:00Z",
            "active_jobs": [
                {
                    "id": "dock-loading-shift",
                    "title": "Concourse cargo loading shift",
                    "pay": 32,
                    "duration_hours": 4,
                    "hours_remaining": 4,
                    "minutes_worked": 60,
                    "minutes_remaining": 180,
                    "includes_meal": False,
                    "partial_pay": True,
                    "employer": "Amara Ndiaye",
                }
            ],
            "contracts": [{"id": "c-1", "title": "Repair Loan", "amount": 200, "status": "offered"}],
            "promises": [{"id": "prom-0001", "to": "Wanjiru Lindqvist", "text": "Return before noon", "due_at": "2260-08-15T12:00:00Z"}],
            "people": [
                {
                    "id": "petra-solis",
                    "name": "Petra Solis",
                    "requests": [
                        {
                            "id": "petra-chalk-sticks",
                            "title": "Pick up chalk sticks",
                            "cost": {"money": 3, "minutes": 20},
                            "reward": {"money": 20},
                        }
                    ],
                }
            ],
            "available_here": [
                {
                    "kind": "course",
                    "id": "vacuum-safety-cert",
                    "name": "Ceres Vacuum Safety Certificate",
                    "drill_hours": 4,
                    "drills_done": 1,
                    "drills_required": 2,
                    "exam_minutes": 120,
                    "retake_fee": 60,
                    "command": ["course", "drill", "vacuum-safety-cert"],
                },
                {
                    "kind": "teacher",
                    "name": "Train Hull Repair with Petra Solis",
                    "with": "Petra Solis",
                    "skill": "hull-repair",
                    "command": ["apprentice", "train", "appr-1"],
                },
            ],
        }

        # 1. `job work` MUST carry real pay (32), never 0!
        d_work = _direct_command_descriptor(["job", "work"], scene_json=scene_sample)
        self.assertIsNotNone(d_work)
        self.assertEqual(classify_proposal_stakes(d_work)["pay_scrip"], 32)
        p_work = build_verifier_prompt(d_work, "Start the four hours for 32 scrip.")
        self.assertIn('"pay_or_reward_scrip": 32', p_work)

        # 2. `wait 247m` and `wait --until 18:00` MUST carry from_time & until_time (13:53 -> 18:00)!
        for w_argv in (["wait", "247m"], ["wait", "--until", "18:00"]):
            d_w = _direct_command_descriptor(w_argv, scene_json=scene_sample)
            self.assertIsNotNone(d_w)
            self.assertEqual(d_w["from_time"], "13:53")
            self.assertEqual(d_w["until_time"], "18:00")
            p_w = build_verifier_prompt(d_w, "yes. wake me at 18:00")
            self.assertIn('"until_time": "18:00"', p_w)

        # 3. `job quit`, `course drill`, `course exam`, `apprentice train`, `promise break`, `request refuse`, `contract cancel`
        d_quit = _direct_command_descriptor(["job", "quit"], scene_json=scene_sample)
        self.assertEqual(d_quit["pay"], 32)
        self.assertEqual(d_quit["worked_minutes"], 60)

        d_drill = _direct_command_descriptor(["course", "drill", "vacuum-safety-cert"], scene_json=scene_sample)
        self.assertEqual(d_drill["cost"]["minutes"], 240)
        self.assertEqual(d_drill["drills_done"], 1)

        d_exam = _direct_command_descriptor(["course", "exam", "vacuum-safety-cert"], scene_json=scene_sample)
        self.assertEqual(d_exam["cost"]["money"], 60)
        self.assertEqual(d_exam["cost"]["minutes"], 120)

        d_appr = _direct_command_descriptor(["apprentice", "train", "appr-1"], scene_json=scene_sample)
        self.assertEqual(d_appr["cost"]["minutes"], 180)
        self.assertEqual(d_appr["master"], "Petra Solis")

        d_prom = _direct_command_descriptor(["promise", "break", "prom-0001"], scene_json=scene_sample)
        self.assertEqual(d_prom["to"], "Wanjiru Lindqvist")

        d_req = _direct_command_descriptor(["request", "refuse", "petra-chalk-sticks"], scene_json=scene_sample)
        self.assertEqual(classify_proposal_stakes(d_req)["pay_scrip"], 20)

        d_con = _direct_command_descriptor(["contract", "cancel", "c-1"], scene_json=scene_sample)
        self.assertEqual(classify_proposal_stakes(d_con)["pay_scrip"], 200)

    def test_no_recording_meta_notes_reach_player(self) -> None:
        """Internal detail/record failures never inject <ENGINE_REFUSAL>, and bracketed recording notes are caught."""
        from tools.play import build_play_prompt, check_narration_repetition

        prompt = build_play_prompt(
            trimmed_guide="Guide",
            scene_json={"time": "2260-08-14T08:00:00Z", "place": {"id": "docks-concourse"}},
            recent_exchanges=[],
            player_line="Nice to meet you, Toma.",
            command_results=[
                {
                    "command": ["detail", "add", "bystander", "--subject", "name", "--text", "Toma"],
                    "rc": 2,
                    "output": {"ok": False, "reason": "Subject 'name' is not allowed"},
                }
            ],
        )
        self.assertNotIn("<ENGINE_REFUSAL>", prompt)

        # Bracketed and prose recording-state leaks must be flagged
        for bad in (
            "He nods and moves on. [Note: the passer-by's name was not recorded.]",
            "She waves from the doorway (detail was not saved).",
            "The passer-by's name was not recorded in the save.",
        ):
            issue = check_narration_repetition(
                bad,
                player_line="See you around.",
                recent_exchanges=[],
                command_results=[],
                scene_json={"time": "2260-08-14T08:05:00Z", "people": []},
            )
            self.assertIsNotNone(issue, f"Expected recording leak to be caught: {bad!r}")

        # Normal in-world mention of records/clerks must pass
        good = "The harbour clerk recorded the crate count on her slate and waved you past."
        self.assertIsNone(
            check_narration_repetition(
                good,
                player_line="I hand over the slip.",
                recent_exchanges=[],
                command_results=[],
                scene_json={"time": "2260-08-14T08:05:00Z", "people": []},
            )
        )

    def test_prompt_budgets_nine_month_save_never_cuts_scene_agreements_or_player_line(self) -> None:
        """On a 9-month-old save running recap, people --all, history, and 3 moves, budgets trim old results first and never cut scene, open agreements, or latest player line."""
        from methuselah.engine import Engine
        from methuselah.operations import ensure_account, transfer_money
        from tools.play import (
            PROMPT_SECTION_BUDGETS,
            PlaySession,
            build_play_prompt,
            load_trimmed_storyteller_guide,
            proposal_key,
        )

        db = self.scratch / "nine_month.db"
        content_dir = Path(__file__).resolve().parents[2] / "content"
        with Engine(db) as eng:
            eng.new_campaign(seed=7, content_dir=content_dir, clock_mode="test", sealed=True, player_name="Alex")
            # Advance 9 full months (~270 days) with real player activity each month so history, people, and recap grow realistically
            for m_idx in range(9):
                eng.move("docks-concourse")
                eng.move("repair-yard")
                for p in eng.scene().get("people") or []:
                    ref = p.get("id") or p.get("ref")
                    if ref:
                        eng.talk(ref, topic=f"month {m_idx + 1} check-in", act="ask")
                eng.move("docks-concourse")
                eng.move("wanjiru-counter")
                for p in eng.scene().get("people") or []:
                    ref = p.get("id") or p.get("ref")
                    if ref:
                        eng.talk(ref, topic=f"month {m_idx + 1} news", act="ask")
                eng.wait("30d", through=True)
            # Generate real bulky outputs on a single turn: recap, people --all, history, and 3 moves + a fresh proposal
            recap_d = eng.recap()
            people_d = eng.people(show_all=True)
            hist_d = eng.history(limit=200)
            m1 = eng.move("docks-concourse")
            m2 = eng.move("repair-yard")
            m3 = eng.move("berths-north")
            # Walk back to wanjiru-counter so we have a real open proposal to test
            eng.move("docks-concourse")
            eng.move("wanjiru-counter")
            sc_now = eng.scene()
            # Nine idle months of living costs leave the player broke; a bowl needs money.
            with eng._write_tx():
                ensure_account(
                    eng.conn, eng.log, sim_time=eng._current_time(),
                    account_id="civic:grant", owner_type="civic", owner_id="civic:grant", name="Test Grant",
                )
                transfer_money(
                    eng.conn, eng.log, sim_time=eng._current_time(),
                    from_account="civic:grant", to_account=eng._player_id(), amount=50,
                    description="test grant", entry_type="stipend", actor_id="system", location_id="wanjiru-counter",
                    allow_default=True,
                )
            p_noodles = eng.propose_pay("kettle", 6, reason="hot bowl of noodles")

        cmd_results = [
            {"command": ["recap"], "rc": 0, "output": {"ok": True, "data": recap_d}},
            {"command": ["people", "--all"], "rc": 0, "output": {"ok": True, "data": people_d}},
            {"command": ["history"], "rc": 0, "output": {"ok": True, "data": hist_d}},
            {"command": ["move", "docks-concourse"], "rc": 0, "output": {"ok": True, "data": m1}},
            {"command": ["move", "repair-yard"], "rc": 0, "output": {"ok": True, "data": m2}},
            {"command": ["move", "berths-north"], "rc": 0, "output": {"ok": True, "data": m3}},
            {"command": ["pay", "kettle", "6", "--for", "hot bowl of noodles"], "rc": 0, "output": {"ok": True, "data": p_noodles}},
        ]
        unbudgeted_cmd_bytes = len(json.dumps(cmd_results, ensure_ascii=False, indent=2))
        self.assertGreater(unbudgeted_cmd_bytes, 25_000, "9-month command results should be large before budgeting")

        pending_details = [{
            "proposal_id": p_noodles["proposal_id"],
            "action": "pay",
            "to": p_noodles.get("to") or "kettle",
            "summary": p_noodles["summary"],
            "cost": p_noodles["cost"],
        }]
        player_line = "Yes, pour the six-scrip bowl of noodles right now, and tell me who was looking for me."
        recent_ex = [
            {"turn": i, "player": f"Turn {i} player line " + ("x" * 180), "narration": f"Turn {i} narration " + ("y" * 1200)}
            for i in range(1, 9)
        ]

        prompt = build_play_prompt(
            trimmed_guide=load_trimmed_storyteller_guide(),
            scene_json=sc_now,
            recent_exchanges=recent_ex,
            player_line=player_line,
            recap_json=recap_d,
            opening_text="Opening scene text " + ("z" * 1500),
            pending_proposal_details=pending_details,
            command_results=cmd_results,
            confirm_guidance=[f"{p_noodles['proposal_id']}: terms already shown, confirm now."],
        )

        # Prompt must stay strictly under 128 KiB (and under our 64 KiB target + un-cuttable scene)
        self.assertLess(len(prompt.encode("utf-8")), 80_000)
        # Current <SCENE>, <PENDING_PROPOSAL_DETAILS>, <CONFIRM_GUIDANCE>, and <LATEST_PLAYER_LINE> are NEVER cut!
        scene_blob = json.dumps(sc_now, ensure_ascii=False, separators=(",", ":"))
        pending_blob = json.dumps(pending_details, ensure_ascii=False, separators=(",", ":"))
        self.assertIn(scene_blob, prompt)
        self.assertIn(pending_blob, prompt)
        self.assertIn(player_line, prompt)
        self.assertIn(f"{p_noodles['proposal_id']}: terms already shown, confirm now.", prompt)
        # Newest command result (the proposal) MUST remain intact while older ones were shortened
        self.assertIn(p_noodles["proposal_id"], prompt)
        self.assertLess(
            len(prompt.split("<COMMAND_RESULTS>\n", 1)[1].split("\n</COMMAND_RESULTS>", 1)[0]),
            PROMPT_SECTION_BUDGETS["command_results"] + 500,
        )

        # Also verify salvage proposal metadata extraction populates proposal_key cleanly
        sess = PlaySession(db)
        meta = sess._extract_proposal_meta(
            ["salvage", "work", "manifold-bay", "--mode", "careful"],
            {"ok": True, "data": {"status": "pending", "proposal_id": "prop-9", "action": "salvage_work", "summary": "Salvage", "compartment_id": "manifold-bay", "mode": "careful", "cost": {"money": 0, "minutes": 70}}},
            sc_now,
        )
        self.assertEqual(proposal_key(meta), "salvage_work:manifold-bay:careful")


if __name__ == "__main__":
    unittest.main()
