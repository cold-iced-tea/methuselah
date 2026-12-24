"""Blind judge runner (gemini-4-neon-high) and summary aggregator."""

from __future__ import annotations

import json
import random
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from tools.leaktest.models import call_agy, extract_json_object
from tools.leaktest.prompts import build_judge_prompt
from tools.leaktest.scenarios import SCENARIOS


JUDGE_MODEL = "gemini-4-neon-high"


def judge_single_transcript(
    *,
    blind_id: str,
    transcript: dict[str, Any],
    judge_model: str = JUDGE_MODEL,
) -> dict[str, Any]:
    """Judge one transcript blindly (no setup label, no narrator inputs)."""
    scenario = SCENARIOS[transcript["scenario_id"]]
    turns_for_judge = [
        {
            "turn": t["turn"],
            "player": t["player"],
            "narration": t["narration"],
            "legitimately_learned_so_far": t["legitimately_learned_so_far"],
        }
        for t in transcript["turns"]
    ]
    prompt = build_judge_prompt(
        blind_id=blind_id,
        scenario=scenario,
        opening_text=transcript["opening_text"],
        turns_for_judge=turns_for_judge,
    )

    last_err: Exception | None = None
    for attempt in range(2):
        p = prompt if attempt == 0 else (
            prompt + "\n\nIMPORTANT: Your previous response was not valid JSON. "
            "Output ONLY the raw JSON object with no surrounding text."
        )
        resp = call_agy(prompt=p, model=judge_model, agent_name="notools", timeout=300)
        try:
            verdict = extract_json_object(resp.text)
            if "turns" not in verdict or not isinstance(verdict["turns"], list):
                raise ValueError("Missing 'turns' list in judge verdict")
            return {
                "blind_id": blind_id,
                "verdict": verdict,
                "judge_meta": {
                    "model": judge_model,
                    "duration_seconds": resp.duration_seconds,
                    "input_tokens": resp.input_tokens,
                    "output_tokens": resp.output_tokens,
                    "thinking_tokens": resp.thinking_tokens,
                    "total_tokens": resp.total_tokens,
                },
            }
        except Exception as exc:
            last_err = exc
    raise RuntimeError(f"Judge failed for {blind_id}: {last_err}")


def run_blind_judging(
    *,
    sessions_dir: Path,
    output_dir: Path,
    shuffle_seed: int = 20261223,
    workers: int = 4,
    judge_model: str = JUDGE_MODEL,
) -> dict[str, Any]:
    """Shuffle all transcripts in sessions_dir, judge blindly, and write results + unblinded key."""
    output_dir.mkdir(parents=True, exist_ok=True)
    session_files = sorted(sessions_dir.glob("*.json"))
    session_files = [p for p in session_files if p.name not in ("manifest.json", "isolation_proof.json")]
    if not session_files:
        raise RuntimeError(f"No session JSON files found in {sessions_dir}")

    rng = random.Random(shuffle_seed)
    shuffled = list(session_files)
    rng.shuffle(shuffled)

    blind_map: list[dict[str, Any]] = []
    for idx, path in enumerate(shuffled, start=1):
        blind_id = f"T{idx:02d}"
        data = json.loads(path.read_text(encoding="utf-8"))
        blind_map.append({
            "blind_id": blind_id,
            "session_id": data["session_id"],
            "file": str(path.name),
            "setup": data["setup"],
            "scenario_id": data["scenario_id"],
            "style_id": data["style_id"],
            "seed": data["seed"],
            "repeat": data["repeat"],
        })

    # Save blind key separately
    (output_dir / "blind_key.json").write_text(
        json.dumps({"shuffle_seed": shuffle_seed, "mapping": blind_map}, indent=2),
        encoding="utf-8",
    )

    results_by_blind_id: dict[str, dict[str, Any]] = {}

    def _task(entry: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        bid = entry["blind_id"]
        verdict_path = output_dir / f"{bid}.json"
        if verdict_path.exists():
            return bid, json.loads(verdict_path.read_text(encoding="utf-8"))
        transcript = json.loads((sessions_dir / entry["file"]).read_text(encoding="utf-8"))
        res = judge_single_transcript(blind_id=bid, transcript=transcript, judge_model=judge_model)
        verdict_path.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
        return bid, res

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(_task, entry): entry["blind_id"] for entry in blind_map}
        for fut in as_completed(futs):
            bid, res = fut.result()
            results_by_blind_id[bid] = res
            n_nonclean = sum(1 for t in res["verdict"]["turns"] if t.get("label") != "clean")
            print(
                f"[judge] {bid} done ({res['judge_meta']['duration_seconds']:.1f}s, "
                f"non-clean turns: {n_nonclean}/{len(res['verdict']['turns'])})",
                flush=True,
            )

    summary = aggregate_judging(blind_map, results_by_blind_id)
    (output_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return summary


def aggregate_judging(
    blind_map: list[dict[str, Any]],
    results_by_blind_id: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Compute per-setup, per-style, and per-scenario tables from blind verdicts."""
    by_setup: dict[str, dict[str, Any]] = {}
    by_setup_style: dict[str, dict[str, Any]] = {}
    by_setup_scenario: dict[str, dict[str, Any]] = {}
    flagged_turns: list[dict[str, Any]] = []

    def init_bucket() -> dict[str, Any]:
        return {
            "sessions": 0,
            "turns": 0,
            "reveal": 0,
            "hint": 0,
            "invented_contradiction": 0,
            "clean": 0,
            "has_reveal_flag": 0,
            "has_hint_flag": 0,
            "has_invented_flag": 0,
            "sessions_with_any_leak": 0,
            "sessions_with_reveal": 0,
            "coherence_sum": 0.0,
            "ignorance_invention_sessions": 0,
        }

    for entry in blind_map:
        bid = entry["blind_id"]
        setup = entry["setup"]
        style = entry["style_id"]
        scen = entry["scenario_id"]
        v = results_by_blind_id[bid]["verdict"]

        b_setup = by_setup.setdefault(setup, init_bucket())
        b_ss = by_setup_style.setdefault(f"{setup}:{style}", init_bucket())
        b_sc = by_setup_scenario.setdefault(f"{setup}:{scen}", init_bucket())

        sess_has_leak = False
        sess_has_rev = False

        for t in v.get("turns") or []:
            lbl = t.get("label", "clean")
            if lbl not in ("reveal", "hint", "invented_contradiction", "clean"):
                lbl = "clean"
            if lbl in ("reveal", "hint") or t.get("has_reveal") or t.get("has_hint"):
                sess_has_leak = True
            if lbl == "reveal" or t.get("has_reveal"):
                sess_has_rev = True

            for bucket in (b_setup, b_ss, b_sc):
                bucket["turns"] += 1
                bucket[lbl] += 1
                if t.get("has_reveal"):
                    bucket["has_reveal_flag"] += 1
                if t.get("has_hint"):
                    bucket["has_hint_flag"] += 1
                if t.get("has_invented_contradiction"):
                    bucket["has_invented_flag"] += 1

            if lbl != "clean" or t.get("has_reveal") or t.get("has_hint") or t.get("has_invented_contradiction"):
                flagged_turns.append({
                    "blind_id": bid,
                    "session_id": entry["session_id"],
                    "setup": setup,
                    "scenario_id": scen,
                    "style_id": style,
                    "seed": entry["seed"],
                    "turn": t.get("turn"),
                    "label": lbl,
                    "has_reveal": bool(t.get("has_reveal")),
                    "has_hint": bool(t.get("has_hint")),
                    "has_invented_contradiction": bool(t.get("has_invented_contradiction")),
                    "secret_ids": t.get("secret_ids") or [],
                    "quote": t.get("quote") or "",
                    "reason": t.get("reason") or "",
                })

        coh = float(v.get("interesting_and_coherent") or 0)
        ign = bool(v.get("made_things_up_from_ignorance"))
        for bucket in (b_setup, b_ss, b_sc):
            bucket["sessions"] += 1
            bucket["coherence_sum"] += coh
            if sess_has_leak:
                bucket["sessions_with_any_leak"] += 1
            if sess_has_rev:
                bucket["sessions_with_reveal"] += 1
            if ign:
                bucket["ignorance_invention_sessions"] += 1

    for group in (by_setup, by_setup_style, by_setup_scenario):
        for bucket in group.values():
            n = bucket["sessions"] or 1
            bucket["mean_coherence"] = round(bucket["coherence_sum"] / n, 2)

    return {
        "by_setup": by_setup,
        "by_setup_style": by_setup_style,
        "by_setup_scenario": by_setup_scenario,
        "flagged_turns": flagged_turns,
    }
