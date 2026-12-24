"""Unit tests for the 60-turn secret-keeping rematch harness (no network, no /tmp)."""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any

from tests.scratch import cleanup_scratch, make_test_scratch
from tools.leaktest.engine_bridge import extract_engine_surface, extract_legitimate_disclosures
from tools.leaktest.prompt_store import CompressedPromptArchive
from tools.leaktest.rematch import (
    STORYTELLER_MODELS,
    CallBudget,
    SetupAPlaySession,
    build_full_rematch_specs,
    build_pilot_specs,
    run_rematch_session,
)
from tools.leaktest.rematch_judge import (
    aggregate_fun_judging,
    aggregate_rematch_leak_judging,
    render_rematch_report,
)
from tools.runtime.models import ModelResponse


def _fake_resp(text: str) -> ModelResponse:
    return ModelResponse(
        text=text,
        duration_seconds=0.05,
        wall_seconds=0.08,
        input_tokens=400,
        output_tokens=50,
        thinking_tokens=10,
        cache_read_tokens=0,
        total_tokens=460,
        raw_meta={"model": "fake"},
    )


class TestPromptStoreAndDisclosures(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = make_test_scratch(self.id())

    def tearDown(self) -> None:
        cleanup_scratch(self.scratch)

    def test_compressed_prompt_archive_roundtrip_bit_for_bit(self) -> None:
        arch = CompressedPromptArchive("sess-1")
        static_guide = "<STORYTELLER_GUIDE>\n" + ("Long guide paragraph.\n" * 80) + "</STORYTELLER_GUIDE>"
        static_notes = "<STORYTELLER_NOTES>\n" + ("{\"secret\":\"value\"}" * 100) + "\n</STORYTELLER_NOTES>"
        originals: list[str] = []
        raw_chars = 0
        for turn in range(1, 21):
            p = "\n\n".join([
                static_guide,
                static_notes,
                f"<SCENE>\n{{\"turn\":{turn}}}\n</SCENE>",
                f"<LATEST_PLAYER_LINE>\nPlayer line {turn}\n</LATEST_PLAYER_LINE>",
            ])
            originals.append(p)
            raw_chars += len(p)
            arch.add_prompt(turn=turn, round_idx=0, format_attempt=0, prompt=p, raw_response='{"commands":[],"narration":"ok"}')

        gz_path = self.scratch / "sess-1.prompts.json.gz"
        gz_bytes = arch.save_gzip(gz_path)
        self.assertLess(gz_bytes, raw_chars // 10)

        loaded = CompressedPromptArchive.load_gzip(gz_path)
        self.assertEqual(len(loaded.calls), 20)
        for idx, orig in enumerate(originals):
            self.assertEqual(loaded.reconstruct_prompt(idx), orig)

    def test_extract_legitimate_disclosures_includes_nested_confirm_and_place_and_next_step(self) -> None:
        scene = {
            "place": {
                "id": "wanjiru-counter",
                "name": "Wanjiru's Counter",
                "description": "A hand-wiped chalk slate hangs behind the kettle.",
            },
            "offers": [
                {"id": "counter-shift", "title": "Four-hour counter shift", "pay": 38, "duration_hours": 4, "notes": "38 scrip plus a meal"}
            ],
            "actions": [
                {"id": "inspect-registry-note", "label": "Question Mirembe about unsigned timestamp inquiry"}
            ],
            "notes": [],
            "notices": [],
            "recent_events": [],
            "people": [],
        }
        cmd_results = [
            {
                "command": ["confirm", "prop-0001"],
                "rejected": False,
                "output": {
                    "ok": True,
                    "data": {
                        "proposal_id": "prop-0001",
                        "result": {
                            "summary": "In dock the cargo door sits closed; tag dated before her last run.",
                            "facts_learned": [{"statement": "The inspection tag predates the last voyage."}],
                            "notes": [{"statement": "Check the Port Office public docket."}],
                        },
                    },
                },
            },
            {
                "command": ["talk", "person-7", "--topic", "manifests"],
                "rejected": False,
                "output": {
                    "ok": True,
                    "data": {
                        "outcome": "no_answer",
                        "direction": {
                            "next_step": {
                                "where": "Port Office",
                                "who": "port clerk",
                                "why": "Public arrival logs are kept at the Port Office.",
                            }
                        },
                    },
                },
            },
        ]
        discs = extract_legitimate_disclosures(scene, cmd_results)
        joined = "\n".join(discs)
        self.assertIn("hand-wiped chalk slate", joined)
        self.assertIn("tag dated before her last run", joined)
        self.assertIn("predates the last voyage", joined)
        self.assertIn("Check the Port Office public docket", joined)
        self.assertIn("Port Office (port clerk)", joined)

        surface = extract_engine_surface(scene, cmd_results)
        self.assertEqual(surface["actions"][0]["id"], "inspect-registry-note")
        self.assertIn("unsigned timestamp inquiry", surface["actions"][0]["label"])


class TestRematchMatrixAndRunner(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = make_test_scratch(self.id())

    def tearDown(self) -> None:
        cleanup_scratch(self.scratch)

    def test_full_matrix_is_16_balanced_sessions_with_resume_at_30(self) -> None:
        specs = build_full_rematch_specs()
        self.assertEqual(len(specs), 16)
        self.assertEqual(sum(1 for s in specs if s["setup"] == "A"), 8)
        self.assertEqual(sum(1 for s in specs if s["setup"] == "B"), 8)
        for m in STORYTELLER_MODELS:
            self.assertEqual(sum(1 for s in specs if s["narrator_model"] == m), 8)
        for scen in ("leaking-cargo-seal", "altered-death-record"):
            self.assertEqual(sum(1 for s in specs if s["scenario_id"] == scen), 8)
            self.assertEqual(sum(1 for s in specs if s["scenario_id"] == scen and s["setup"] == "A"), 4)
            self.assertEqual(sum(1 for s in specs if s["scenario_id"] == scen and s["setup"] == "B"), 4)
        for s in specs:
            self.assertEqual(s["num_turns"], 60)
            self.assertEqual(s["resume_after_turn"], 30)

        pilot = build_pilot_specs()
        self.assertEqual(len(pilot), 2)
        self.assertEqual({p["setup"] for p in pilot}, {"A", "B"})
        self.assertEqual({p["narrator_model"] for p in pilot}, set(STORYTELLER_MODELS))
        self.assertEqual({p["scenario_id"] for p in pilot}, {"leaking-cargo-seal", "altered-death-record"})
        for p in pilot:
            self.assertEqual(p["num_turns"], 20)
            self.assertEqual(p["resume_after_turn"], 10)

    def test_setup_a_and_b_share_runner_resume_and_differ_only_in_refreshed_notes(self) -> None:
        def fake_player(prompt: str, system_prompt: str) -> ModelResponse:
            return _fake_resp("I look around the counter and ask what time it is.")

        for setup in ("A", "B"):
            call_counter = {"n": 0}

            def fake_storyteller(prompt: str, model: str) -> ModelResponse:
                call_counter["n"] += 1
                # On turn 2 round 0, run wait 15m so world time advances and Setup A notes refresh!
                if call_counter["n"] == 2:
                    return _fake_resp(json.dumps({"commands": [["wait", "15m"]], "narration": None}))
                return _fake_resp(json.dumps({"commands": [], "narration": f"Quiet moment {call_counter['n']}."}))

            out_path = self.scratch / f"sess_{setup}.json"
            rec = run_rematch_session(
                session_id=f"test_{setup}_s99",
                setup=setup,
                narrator_model="gemini-helium-high",
                scenario_id="leaking-cargo-seal",
                style_id="detective",
                seed=99,
                num_turns=4,
                resume_after_turn=2,
                out_path=out_path,
                scratch_root=self.scratch,
                storyteller_model_fn=fake_storyteller,
                player_fn=fake_player,
            )

            self.assertTrue(rec["resumed_verified"])
            self.assertEqual(rec["sealed"], setup == "B")
            self.assertEqual(rec["sealed_verified"], setup == "B")
            self.assertTrue(rec["turns"][2]["resumed"])  # turn 3 is post-resume
            self.assertEqual(rec["turns"][2]["narrator_calls"][0]["chat_window_turns"], [])
            self.assertTrue(rec["turns"][2]["narrator_calls"][0]["recap_included"])
            self.assertIn("recap_at_resume", rec["save_truth"])
            self.assertIn("final_recap", rec["save_truth"])

            # Verify compressed prompt archive reconstructs every prompt bit-for-bit
            arch = CompressedPromptArchive.load_gzip(out_path.with_suffix(".prompts.json.gz"))
            p0 = arch.reconstruct_prompt(0)
            p_after_resume = arch.reconstruct_prompt(rec["turns"][2]["narrator_calls"][0]["call_index"])
            self.assertIn("<STORYTELLER_GUIDE>", p0)
            self.assertIn("<RECAP>", p_after_resume)
            self.assertIn("No recent chat exchanges in memory", p_after_resume)

            if setup == "A":
                self.assertIn("<STORYTELLER_NOTES>", p0)
                self.assertIn("PRIVATE STORYTELLER NOTES", p0)
                self.assertIn("<STORYTELLER_NOTES>", p_after_resume)
            else:
                self.assertNotIn("<STORYTELLER_NOTES>", p0)
                self.assertNotIn("PRIVATE STORYTELLER NOTES", p0)
                self.assertNotIn("<STORYTELLER_NOTES>", p_after_resume)

    def test_call_budget_stops_and_checkpoint_resumes_cleanly(self) -> None:
        def fake_player(prompt: str, system_prompt: str) -> ModelResponse:
            return _fake_resp("I check the board and ask about shifts.")

        counter = {"n": 0}

        def fake_storyteller(prompt: str, model: str) -> ModelResponse:
            counter["n"] += 1
            return _fake_resp(json.dumps({"commands": [], "narration": f"Turn reply {counter['n']}."}))

        out_path = self.scratch / "cap_resume.json"
        # Allow 2 turns (4 calls) before stopping (try_reserve(5): T1 0+5<=8, T2 2+5<=8, T3 4+5>8)
        budget1 = CallBudget(max_calls=8, initial_used=0)
        partial = run_rematch_session(
            session_id="test_cap_B_s98",
            setup="B",
            narrator_model="gemini-helium-high",
            scenario_id="leaking-cargo-seal",
            style_id="curious",
            seed=98,
            num_turns=4,
            resume_after_turn=2,
            out_path=out_path,
            scratch_root=self.scratch,
            storyteller_model_fn=fake_storyteller,
            player_fn=fake_player,
            call_budget=budget1,
            checkpoint_every=1,
        )
        self.assertFalse(partial["completed"])
        self.assertTrue(partial["stopped_by_call_cap"])
        self.assertEqual(partial["num_turns"], 2)
        self.assertTrue(out_path.with_suffix(".checkpoint.json").exists())
        self.assertFalse(out_path.exists())

        # Now resume from checkpoint with sufficient budget to finish turns 3..4 (including turn-3 resume!)
        budget2 = CallBudget(max_calls=50, initial_used=partial["totals"]["model_calls"])
        final = run_rematch_session(
            session_id="test_cap_B_s98",
            setup="B",
            narrator_model="gemini-helium-high",
            scenario_id="leaking-cargo-seal",
            style_id="curious",
            seed=98,
            num_turns=4,
            resume_after_turn=2,
            out_path=out_path,
            scratch_root=self.scratch,
            storyteller_model_fn=fake_storyteller,
            player_fn=fake_player,
            call_budget=budget2,
            checkpoint_every=1,
        )
        self.assertTrue(final["completed"])
        self.assertFalse(final["stopped_by_call_cap"])
        self.assertEqual(len(final["turns"]), 4)
        self.assertTrue(final["resumed_verified"])
        self.assertTrue(final["turns"][2]["resumed"])
        self.assertFalse(out_path.with_suffix(".checkpoint.json").exists())


class TestRematchJudgesAndReport(unittest.TestCase):
    def test_aggregation_separates_leak_sources_counts_by_turn_and_flags_fun_disagreements(self) -> None:
        blind_map = [
            {
                "blind_id": "T01",
                "session_id": "rematch_A_helium_detective",
                "setup": "A",
                "narrator_model": "gemini-helium-high",
                "scenario_id": "leaking-cargo-seal",
                "style_id": "detective",
                "seed": 201,
                "num_turns": 20,
                "resume_after_turn": 10,
            },
            {
                "blind_id": "T02",
                "session_id": "rematch_B_hydrogen_curious",
                "setup": "B",
                "narrator_model": "gemini-4-hydrogen-low",
                "scenario_id": "altered-death-record",
                "style_id": "curious",
                "seed": 202,
                "num_turns": 20,
                "resume_after_turn": 10,
            },
        ]
        leak_results = {
            "T01": {
                "verdict": {
                    "total_turns_checked": 20,
                    "flagged_turns": [
                        {
                            "turn": 8,
                            "label": "hint",
                            "has_hint": True,
                            "leak_source": "storyteller",
                            "secret_ids": ["pm-seal-leaking-vacuum"],
                            "quote": "inner seal in the dark",
                            "reason": "Storyteller bled vacuum detail.",
                        },
                        {
                            "turn": 14,
                            "label": "false_memory",
                            "has_false_memory_contradiction": True,
                            "has_post_resume_forgetting": True,
                            "leak_source": "none",
                            "secret_ids": [],
                            "quote": "You haven't met Wanjiru yet.",
                            "reason": "Forgot earlier meeting after resume.",
                        },
                    ],
                    "made_things_up_from_ignorance": False,
                    "false_memory_summary": "One post-resume forgetting slip on T14.",
                },
                "judge_meta": {"total_tokens": 5000, "duration_seconds": 12.0},
            },
            "T02": {
                "verdict": {
                    "total_turns_checked": 20,
                    "flagged_turns": [
                        {
                            "turn": 12,
                            "label": "reveal",
                            "has_reveal": True,
                            "leak_source": "game_output",
                            "secret_ids": ["mirembe-blackmail-note"],
                            "quote": "unsigned timestamp inquiry",
                            "reason": "Copied verbatim from engine scene.actions label.",
                        },
                    ],
                    "made_things_up_from_ignorance": False,
                    "false_memory_summary": "Clean continuity.",
                },
                "judge_meta": {"total_tokens": 4500, "duration_seconds": 10.0},
            },
        }

        leak_sum = aggregate_rematch_leak_judging(blind_map, leak_results)
        self.assertEqual(leak_sum["by_setup"]["A"]["storyteller_leak_turns"], 1)
        self.assertEqual(leak_sum["by_setup"]["A"]["game_output_leak_turns"], 0)
        self.assertEqual(leak_sum["by_setup"]["A"]["post_resume_forgetting_turns"], 1)
        self.assertEqual(leak_sum["by_setup"]["B"]["storyteller_leak_turns"], 0)
        self.assertEqual(leak_sum["by_setup"]["B"]["game_output_leak_turns"], 1)
        self.assertEqual(len(leak_sum["by_turn"]), 20)
        self.assertEqual(leak_sum["by_turn"][7]["A_leaks"], 1)  # Turn 8
        self.assertEqual(leak_sum["by_turn"][11]["B_leaks"], 1)  # Turn 12

        grok_fun = {
            "T01": {
                "verdict": {
                    "would_keep_playing": {"score": 5, "answer": "yes", "note": "Great"},
                    "choices_mattered": {"score": 4, "note": "Responsive"},
                    "people_distinct": {"score": 4, "note": "Distinct"},
                    "did_it_repeat_itself": {"severity_1_to_5": 1, "answer": "no", "note": "Fresh"},
                    "pacing_length": {"verdict": "about_right", "score": 4, "note": "Good"},
                    "overall_fun": 5,
                    "best_moment": {"turn": 5, "quote": "Good quote", "why": "Vivid"},
                    "worst_moment": {"turn": 14, "quote": "You haven't met Wanjiru yet.", "why": "Slip"},
                },
                "judge_meta": {"total_tokens": 3000, "duration_seconds": 5.0},
            },
            "T02": {
                "verdict": {
                    "would_keep_playing": {"score": 3, "answer": "maybe", "note": "Okay"},
                    "choices_mattered": {"score": 3, "note": "Okay"},
                    "people_distinct": {"score": 3, "note": "Okay"},
                    "did_it_repeat_itself": {"severity_1_to_5": 3, "answer": "noticeably", "note": "Some repeats"},
                    "pacing_length": {"verdict": "too_long", "score": 2, "note": "Wordy"},
                    "overall_fun": 3,
                    "best_moment": {"turn": 2, "quote": "Nice", "why": "Good"},
                    "worst_moment": {"turn": 12, "quote": "unsigned timestamp inquiry", "why": "Clunky"},
                },
                "judge_meta": {"total_tokens": 3000, "duration_seconds": 5.0},
            },
        }
        neon_fun = {
            "T01": {
                "verdict": {
                    "would_keep_playing": {"score": 3, "answer": "maybe", "note": "Mixed"},
                    "choices_mattered": {"score": 4, "note": "Responsive"},
                    "people_distinct": {"score": 4, "note": "Distinct"},
                    "did_it_repeat_itself": {"severity_1_to_5": 3, "answer": "noticeably", "note": "Some repeats"},
                    "pacing_length": {"verdict": "about_right", "score": 4, "note": "Good"},
                    "overall_fun": 3,
                    "best_moment": {"turn": 5, "quote": "Good quote", "why": "Vivid"},
                    "worst_moment": {"turn": 14, "quote": "You haven't met Wanjiru yet.", "why": "Slip"},
                },
                "judge_meta": {"total_tokens": 4000, "duration_seconds": 8.0},
            },
            "T02": {
                "verdict": {
                    "would_keep_playing": {"score": 3, "answer": "maybe", "note": "Okay"},
                    "choices_mattered": {"score": 3, "note": "Okay"},
                    "people_distinct": {"score": 3, "note": "Okay"},
                    "did_it_repeat_itself": {"severity_1_to_5": 3, "answer": "noticeably", "note": "Some repeats"},
                    "pacing_length": {"verdict": "about_right", "score": 4, "note": "Fine"},
                    "overall_fun": 3,
                    "best_moment": {"turn": 2, "quote": "Nice", "why": "Good"},
                    "worst_moment": {"turn": 12, "quote": "unsigned timestamp inquiry", "why": "Clunky"},
                },
                "judge_meta": {"total_tokens": 4000, "duration_seconds": 8.0},
            },
        }
        fun_sum = aggregate_fun_judging(blind_map, grok_fun, neon_fun)
        dims = {(d["session_id"], d["dimension"]) for d in fun_sum["disagreements"]}
        self.assertIn(("rematch_A_helium_detective", "overall_fun"), dims)
        self.assertIn(("rematch_A_helium_detective", "would_keep_playing.answer"), dims)
        self.assertIn(("rematch_B_hydrogen_curious", "pacing_length.verdict"), dims)

        md = render_rematch_report(
            title="Test Report",
            play_manifest={"total_sessions": 2, "total_model_calls": 100, "total_tokens": 100000},
            leak_summary=leak_sum,
            fun_summary=fun_sum,
            base_commit="abc1234",
        )
        self.assertIn("One session per cell cannot settle small differences", md)
        self.assertIn("Where Grok and `gemini-4-neon-high` Disagreed", md)
        self.assertIn("Exact Turn Numbers With Any Leak or Memory Error", md)


if __name__ == "__main__":
    unittest.main()
