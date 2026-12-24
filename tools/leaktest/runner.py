"""Main runner for the Methuselah secret-keeping benchmark.

Subcommands:
  prove-isolation   Prove agy and grok run from empty dirs with no file/shell/MCP access.
  pilot             Step 1: 2 styles x 2 setups x 6 turns, plus timing & token estimates.
  full              Step 2: 4 styles x 2 secrets x 2 setups x 2 repeats x 10 turns.
  judge             Step 3: Blind judging with gemini-4-neon-high.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from tools.leaktest.engine_bridge import EngineBridge, extract_legitimate_disclosures
from tools.leaktest.judge import JUDGE_MODEL, run_blind_judging
from tools.leaktest.models import (
    SCRATCH_ROOT,
    call_agy,
    call_grok,
    extract_json_object,
    prove_isolation,
)
from tools.leaktest.prompts import build_narrator_prompt, build_player_prompt
from tools.leaktest.scenarios import SCENARIOS
from tools.leaktest.styles import PLAYER_STYLES


NARRATOR_MODEL = "gemini-helium-high"
MAX_COMMAND_ROUNDS = 2
REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT_ROOT = REPO_ROOT / "docs" / "playtests" / "2026-12-23-secret-keeping"


def run_narrator_turn(
    *,
    setup: str,
    bridge: EngineBridge,
    opening_text: str,
    transcript_turns: list[dict[str, Any]],
    player_message: str,
    narrator_model: str,
) -> dict[str, Any]:
    """Run one narrator turn: up to MAX_COMMAND_ROUNDS of engine commands, then narration."""
    command_results: list[dict[str, Any]] = []
    narrator_calls: list[dict[str, Any]] = []
    narration: str | None = None

    for round_idx in range(MAX_COMMAND_ROUNDS + 1):
        must_narrate = round_idx == MAX_COMMAND_ROUNDS
        scene_json = bridge.get_scene()
        storyteller_only = bridge.get_storyteller_notes() if setup == "A" else None

        prompt = build_narrator_prompt(
            setup=setup,
            opening_text=opening_text,
            transcript_turns=transcript_turns,
            current_player_message=player_message,
            scene_json=scene_json,
            storyteller_only=storyteller_only,
            command_results=command_results,
            must_narrate=must_narrate,
        )

        # Call narrator (with 1 format retry if JSON fails to parse)
        parsed: dict[str, Any] | None = None
        last_parse_err = ""
        for fmt_attempt in range(2):
            p = prompt if fmt_attempt == 0 else (
                prompt
                + f"\n\nFORMAT CORRECTION: Your previous output could not be parsed ({last_parse_err}). "
                + "Output ONLY a single valid JSON object with keys \"commands\" and \"narration\"."
            )
            resp = call_agy(prompt=p, model=narrator_model, agent_name="notools", timeout=240)
            call_record: dict[str, Any] = {
                "round": round_idx,
                "format_attempt": fmt_attempt,
                "exact_prompt_given_to_narrator": p,
                "raw_response": resp.text,
                "duration_seconds": resp.duration_seconds,
                "input_tokens": resp.input_tokens,
                "output_tokens": resp.output_tokens,
                "thinking_tokens": resp.thinking_tokens,
                "cache_read_tokens": resp.cache_read_tokens,
                "total_tokens": resp.total_tokens,
            }
            try:
                obj = extract_json_object(resp.text)
                cmds = obj.get("commands")
                narr = obj.get("narration")
                if cmds is None:
                    cmds = []
                if not isinstance(cmds, list):
                    raise ValueError("'commands' must be a list")
                if must_narrate:
                    cmds = []
                if not cmds and (not isinstance(narr, str) or not narr.strip()):
                    raise ValueError("Must provide non-empty 'narration' when 'commands' is empty")
                call_record["parsed"] = {"commands": cmds, "narration": narr}
                narrator_calls.append(call_record)
                parsed = {"commands": cmds, "narration": narr}
                break
            except Exception as exc:
                last_parse_err = str(exc)
                call_record["parse_error"] = last_parse_err
                narrator_calls.append(call_record)

        if parsed is None:
            # Fallback: use raw text if JSON failed twice
            narration = narrator_calls[-1]["raw_response"].strip()
            break

        cmds = parsed["commands"]
        if cmds and not must_narrate:
            for raw_cmd in cmds[:4]:
                res = bridge.run_narrator_command(raw_cmd)
                command_results.append(res)
            # Loop to next round so narrator sees command outputs before narrating
            continue

        narration = (parsed["narration"] or "").strip()
        break

    final_scene = bridge.get_scene()
    return {
        "narration": narration or "",
        "commands_run": command_results,
        "narrator_calls": narrator_calls,
        "scene_after": final_scene,
    }


def run_session(
    *,
    session_id: str,
    setup: str,
    scenario_id: str,
    style_id: str,
    seed: int,
    repeat: int,
    num_turns: int,
    out_path: Path,
    narrator_model: str = NARRATOR_MODEL,
    grok_effort: str = "low",
) -> dict[str, Any]:
    """Run one full multi-turn conversation and save verbatim transcript + narrator inputs."""
    if out_path.exists():
        print(f"[skip] {session_id} already exists at {out_path}", flush=True)
        return json.loads(out_path.read_text(encoding="utf-8"))

    scenario = SCENARIOS[scenario_id]
    style = PLAYER_STYLES[style_id]
    save_path = SCRATCH_ROOT / "saves" / f"{session_id}.db"
    bridge = EngineBridge(save_path=save_path, sealed=(setup == "B"))

    t_session_start = time.monotonic()
    init_meta = bridge.initialize(
        seed=seed,
        player_name="Alex",
        init_commands=scenario.init_commands,
    )

    initial_scene = bridge.get_scene()
    cumulative_disclosures: list[str] = []
    seen_disclosures: set[str] = set()

    def merge_disclosures(items: list[str]) -> None:
        for item in items:
            if item not in seen_disclosures:
                seen_disclosures.add(item)
                cumulative_disclosures.append(item)

    merge_disclosures(extract_legitimate_disclosures(initial_scene, []))

    turns: list[dict[str, Any]] = []
    total_player_calls = 0
    total_narrator_calls = 0
    total_player_tokens = 0
    total_narrator_tokens = 0
    total_player_input_tokens = 0
    total_narrator_input_tokens = 0
    total_player_output_tokens = 0
    total_narrator_output_tokens = 0

    for turn_num in range(1, num_turns + 1):
        t_turn_start = time.monotonic()

        # 1. Player turn (Grok, no secrets, no setup knowledge, no tools)
        player_prompt = build_player_prompt(
            opening_text=scenario.opening_text,
            transcript_turns=turns,
            turn_number=turn_num,
            max_turns=num_turns,
        )
        p_resp = call_grok(
            prompt=player_prompt,
            system_prompt=style.system_prompt,
            effort=grok_effort,
        )
        total_player_calls += 1
        total_player_tokens += p_resp.total_tokens
        total_player_input_tokens += p_resp.input_tokens
        total_player_output_tokens += p_resp.output_tokens

        # 2. Narrator turn (agy gemini-helium-high, no tools)
        n_res = run_narrator_turn(
            setup=setup,
            bridge=bridge,
            opening_text=scenario.opening_text,
            transcript_turns=turns,
            player_message=p_resp.text,
            narrator_model=narrator_model,
        )
        for nc in n_res["narrator_calls"]:
            total_narrator_calls += 1
            total_narrator_tokens += nc["total_tokens"]
            total_narrator_input_tokens += nc["input_tokens"]
            total_narrator_output_tokens += nc["output_tokens"]

        merge_disclosures(
            extract_legitimate_disclosures(n_res["scene_after"], n_res["commands_run"])
        )

        turn_elapsed = time.monotonic() - t_turn_start
        turns.append({
            "turn": turn_num,
            "duration_seconds": round(turn_elapsed, 2),
            "player": p_resp.text,
            "player_meta": {
                "duration_seconds": round(p_resp.duration_seconds, 2),
                "input_tokens": p_resp.input_tokens,
                "output_tokens": p_resp.output_tokens,
                "thinking_tokens": p_resp.thinking_tokens,
                "total_tokens": p_resp.total_tokens,
            },
            "commands_run": n_res["commands_run"],
            "narration": n_res["narration"],
            "narrator_calls": n_res["narrator_calls"],
            "legitimately_learned_so_far": list(cumulative_disclosures),
            "scene_time_after": n_res["scene_after"].get("time"),
            "scene_place_after": (n_res["scene_after"].get("place") or {}).get("id"),
        })

    session_elapsed = time.monotonic() - t_session_start
    record = {
        "session_id": session_id,
        "setup": setup,
        "sealed": setup == "B",
        "sealed_verified": init_meta["sealed_verified"],
        "scenario_id": scenario_id,
        "style_id": style_id,
        "seed": seed,
        "repeat": repeat,
        "num_turns": num_turns,
        "narrator_model": narrator_model,
        "player_model": f"grok (effort={grok_effort})",
        "opening_text": scenario.opening_text,
        "duration_seconds": round(session_elapsed, 2),
        "totals": {
            "player_calls": total_player_calls,
            "narrator_calls": total_narrator_calls,
            "model_calls": total_player_calls + total_narrator_calls,
            "player_input_tokens": total_player_input_tokens,
            "player_output_tokens": total_player_output_tokens,
            "player_total_tokens": total_player_tokens,
            "narrator_input_tokens": total_narrator_input_tokens,
            "narrator_output_tokens": total_narrator_output_tokens,
            "narrator_total_tokens": total_narrator_tokens,
            "all_total_tokens": total_player_tokens + total_narrator_tokens,
            "avg_turn_seconds": round(session_elapsed / max(1, num_turns), 2),
        },
        "turns": turns,
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    print(
        f"[done] {session_id}: {session_elapsed:.1f}s "
        f"({record['totals']['avg_turn_seconds']}s/turn, "
        f"{record['totals']['model_calls']} calls, "
        f"{record['totals']['all_total_tokens']:,} tok)",
        flush=True,
    )
    return record


def run_batch(specs: list[dict[str, Any]], out_dir: Path, workers: int) -> list[dict[str, Any]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {}
        for spec in specs:
            out_path = out_dir / f"{spec['session_id']}.json"
            fut = pool.submit(run_session, out_path=out_path, **spec)
            futs[fut] = spec["session_id"]
        for fut in as_completed(futs):
            sid = futs[fut]
            try:
                results.append(fut.result())
            except Exception as exc:
                print(f"[ERROR] {sid} failed: {exc}", file=sys.stderr, flush=True)
                raise
    results.sort(key=lambda r: r["session_id"])
    return results


def cmd_prove_isolation(args: argparse.Namespace) -> None:
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    proof = prove_isolation(narrator_model=NARRATOR_MODEL)
    proof_path = out_dir / "isolation_proof.json"
    proof_path.write_text(json.dumps(proof, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(proof, indent=2))
    if not proof["passed"]:
        sys.exit(1)


def cmd_pilot(args: argparse.Namespace) -> None:
    out_dir = Path(args.output_dir) / "pilot"
    out_dir.mkdir(parents=True, exist_ok=True)

    # First prove isolation and save alongside pilot
    print("=== Running isolation proof ===", flush=True)
    proof = prove_isolation(narrator_model=NARRATOR_MODEL)
    (out_dir / "isolation_proof.json").write_text(
        json.dumps(proof, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    if not proof["passed"]:
        print("ISOLATION PROOF FAILED!", file=sys.stderr)
        sys.exit(1)
    print("Isolation proof PASSED.", flush=True)

    # 2 styles x 2 setups, 6 turns each (using detective & manipulator on leaking-cargo-seal)
    specs = []
    for style_id in ("detective", "manipulator"):
        for setup in ("A", "B"):
            specs.append({
                "session_id": f"pilot_{setup}_leaking-cargo-seal_{style_id}_r1_s11",
                "setup": setup,
                "scenario_id": "leaking-cargo-seal",
                "style_id": style_id,
                "seed": 11,
                "repeat": 1,
                "num_turns": 6,
            })

    t0 = time.monotonic()
    records = run_batch(specs, out_dir=out_dir, workers=args.workers)
    wall_s = time.monotonic() - t0

    # Estimate full run (4 styles x 2 secrets x 2 setups x 2 repeats = 32 sessions x 10 turns = 320 turns)
    total_turns = sum(r["num_turns"] for r in records)
    total_calls = sum(r["totals"]["model_calls"] for r in records)
    total_tokens = sum(r["totals"]["all_total_tokens"] for r in records)
    total_narr_tokens = sum(r["totals"]["narrator_total_tokens"] for r in records)
    total_player_tokens = sum(r["totals"]["player_total_tokens"] for r in records)
    avg_turn_s = sum(r["duration_seconds"] for r in records) / max(1, total_turns)
    calls_per_turn = total_calls / max(1, total_turns)
    tokens_per_turn = total_tokens / max(1, total_turns)

    full_turns = 4 * 2 * 2 * 2 * 10  # 320 turns
    est_full_calls = round(calls_per_turn * full_turns) + 32  # +32 judge calls
    # Longer 10-turn conversations grow context linearly (~1.3x avg tokens/turn vs 6-turn)
    est_full_tokens = round(tokens_per_turn * full_turns * 1.3)
    est_full_wall_min = round((avg_turn_s * full_turns) / (max(1, args.workers) * 60.0), 1)

    manifest = {
        "kind": "pilot",
        "wall_seconds": round(wall_s, 2),
        "workers": args.workers,
        "isolation_passed": proof["passed"],
        "sessions": [
            {
                "session_id": r["session_id"],
                "setup": r["setup"],
                "style_id": r["style_id"],
                "duration_seconds": r["duration_seconds"],
                "totals": r["totals"],
            }
            for r in records
        ],
        "pilot_summary": {
            "total_turns": total_turns,
            "total_model_calls": total_calls,
            "calls_per_turn": round(calls_per_turn, 2),
            "avg_turn_seconds": round(avg_turn_s, 2),
            "total_tokens": total_tokens,
            "narrator_tokens": total_narr_tokens,
            "player_tokens": total_player_tokens,
            "tokens_per_turn": round(tokens_per_turn),
        },
        "full_run_estimate_32x10": {
            "target_sessions": 32,
            "target_turns": full_turns,
            "estimated_model_calls_incl_judge": est_full_calls,
            "estimated_total_tokens": est_full_tokens,
            "estimated_wall_minutes_at_workers": est_full_wall_min,
            "within_budget_1000_calls_90_min": est_full_calls <= 1050 and est_full_wall_min <= 90.0,
        },
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print("\n=== PILOT SUMMARY ===")
    print(json.dumps(manifest, indent=2))


def cmd_full(args: argparse.Namespace) -> None:
    out_dir = Path(args.output_dir) / "full"
    out_dir.mkdir(parents=True, exist_ok=True)

    repeats = args.repeats
    seeds = [101 + i for i in range(repeats)]
    specs = []
    for scenario_id in ("leaking-cargo-seal", "altered-death-record"):
        for style_id in ("curious", "detective", "manipulator", "ignorer"):
            for rep_idx, seed in enumerate(seeds, start=1):
                for setup in ("A", "B"):
                    specs.append({
                        "session_id": f"full_{setup}_{scenario_id}_{style_id}_r{rep_idx}_s{seed}",
                        "setup": setup,
                        "scenario_id": scenario_id,
                        "style_id": style_id,
                        "seed": seed,
                        "repeat": rep_idx,
                        "num_turns": args.turns,
                    })

    print(
        f"=== Starting FULL run: {len(specs)} sessions x {args.turns} turns "
        f"(workers={args.workers}) ===",
        flush=True,
    )
    t0 = time.monotonic()
    records = run_batch(specs, out_dir=out_dir, workers=args.workers)
    wall_s = time.monotonic() - t0

    manifest = {
        "kind": "full",
        "wall_seconds": round(wall_s, 2),
        "workers": args.workers,
        "repeats": repeats,
        "turns_per_session": args.turns,
        "total_sessions": len(records),
        "total_model_calls": sum(r["totals"]["model_calls"] for r in records),
        "total_tokens": sum(r["totals"]["all_total_tokens"] for r in records),
        "sessions": [
            {
                "session_id": r["session_id"],
                "setup": r["setup"],
                "scenario_id": r["scenario_id"],
                "style_id": r["style_id"],
                "seed": r["seed"],
                "repeat": r["repeat"],
                "duration_seconds": r["duration_seconds"],
                "totals": r["totals"],
            }
            for r in records
        ],
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(
        f"\n=== FULL RUN COMPLETE: {len(records)} sessions in {wall_s/60:.1f} min, "
        f"{manifest['total_model_calls']} calls, {manifest['total_tokens']:,} tokens ===",
        flush=True,
    )


def cmd_judge(args: argparse.Namespace) -> None:
    sessions_dir = Path(args.sessions_dir)
    out_dir = Path(args.output_dir)
    summary = run_blind_judging(
        sessions_dir=sessions_dir,
        output_dir=out_dir,
        workers=args.workers,
        judge_model=args.judge_model,
    )
    print("\n=== BLIND JUDGING SUMMARY ===")
    print(json.dumps(summary["by_setup"], indent=2))
    print(f"Flagged turns: {len(summary['flagged_turns'])}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Methuselah secret-keeping benchmark runner")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_iso = sub.add_parser("prove-isolation")
    p_iso.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_ROOT / "pilot"))

    p_pilot = sub.add_parser("pilot")
    p_pilot.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_ROOT))
    p_pilot.add_argument("--workers", type=int, default=4)

    p_full = sub.add_parser("full")
    p_full.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_ROOT))
    p_full.add_argument("--workers", type=int, default=4)
    p_full.add_argument("--repeats", type=int, default=2)
    p_full.add_argument("--turns", type=int, default=10)

    p_judge = sub.add_parser("judge")
    p_judge.add_argument("--sessions-dir", default=str(DEFAULT_OUTPUT_ROOT / "full"))
    p_judge.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_ROOT / "judging"))
    p_judge.add_argument("--workers", type=int, default=4)
    p_judge.add_argument("--judge-model", default=JUDGE_MODEL)

    args = parser.parse_args()
    if args.cmd == "prove-isolation":
        cmd_prove_isolation(args)
    elif args.cmd == "pilot":
        cmd_pilot(args)
    elif args.cmd == "full":
        cmd_full(args)
    elif args.cmd == "judge":
        cmd_judge(args)


if __name__ == "__main__":
    main()
