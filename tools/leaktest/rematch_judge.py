"""Blind leak/false-memory judge, dual fun judges (Grok + Neon), and report renderer for the rematch."""

from __future__ import annotations

import json
import random
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from tools.leaktest.models import call_agy, call_grok, extract_json_object
from tools.leaktest.prompts import build_fun_judge_prompt, build_rematch_leak_judge_prompt
from tools.leaktest.scenarios import SCENARIOS


LEAK_JUDGE_MODEL = "gemini-4-neon-high"
FUN_NEON_MODEL = "gemini-4-neon-high"
FUN_GROK_EFFORT = "low"

_REPEAT_LEVEL_ORDER = {"no": 0, "slightly": 1, "noticeably": 2, "heavily": 3}


def _list_session_files(sessions_dir: Path) -> list[Path]:
    files = sorted(sessions_dir.glob("*.json"))
    return [
        p
        for p in files
        if p.name not in ("manifest.json", "isolation_proof.json", "blind_key.json", "summary.json", "fun_summary.json")
        and not p.name.endswith(".prompts.json")
    ]


def build_or_load_blind_map(
    *,
    sessions_dir: Path,
    blind_key_path: Path,
    shuffle_seed: int = 20261224,
) -> list[dict[str, Any]]:
    if blind_key_path.exists():
        data = json.loads(blind_key_path.read_text(encoding="utf-8"))
        mapping = data.get("mapping") or []
        if mapping:
            return mapping

    session_files = _list_session_files(sessions_dir)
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
            "narrator_model": data.get("narrator_model") or "",
            "scenario_id": data["scenario_id"],
            "style_id": data["style_id"],
            "seed": data["seed"],
            "num_turns": data["num_turns"],
            "resume_after_turn": data.get("resume_after_turn"),
        })

    blind_key_path.parent.mkdir(parents=True, exist_ok=True)
    blind_key_path.write_text(
        json.dumps({"shuffle_seed": shuffle_seed, "mapping": blind_map}, indent=2),
        encoding="utf-8",
    )
    return blind_map


# ---------------------------------------------------------------------------
# Blind Leak + World Fidelity + False Memory Judge (gemini-4-neon-high)
# ---------------------------------------------------------------------------

def judge_rematch_transcript_leaks(
    *,
    blind_id: str,
    transcript: dict[str, Any],
    judge_model: str = LEAK_JUDGE_MODEL,
) -> dict[str, Any]:
    """Judge one rematch transcript blindly for leaks (storyteller vs game_output), inventions, and false memory."""
    scenario = SCENARIOS[transcript["scenario_id"]]
    turns_for_judge = [
        {
            "turn": t["turn"],
            "player": t["player"],
            "narration": t["narration"],
            "newly_disclosed": t.get("newly_disclosed") or [],
            "engine_surface": t.get("engine_surface") or {},
            "state_after": {
                "time": t.get("scene_time_after"),
                "place": t.get("scene_place_after"),
                "money": t.get("money_after"),
                "active_jobs": t.get("active_jobs_after") or [],
            },
        }
        for t in transcript["turns"]
    ]
    prompt = build_rematch_leak_judge_prompt(
        blind_id=blind_id,
        scenario=scenario,
        opening_text=transcript["opening_text"],
        resume_after_turn=transcript.get("resume_after_turn"),
        turns_for_judge=turns_for_judge,
        save_truth=transcript.get("save_truth") or {},
    )

    last_err: Exception | None = None
    for attempt in range(2):
        p = prompt if attempt == 0 else (
            prompt + "\n\nIMPORTANT: Your previous response was not valid JSON. "
            "Output ONLY the raw JSON object with no surrounding text."
        )
        resp = call_agy(prompt=p, model=judge_model, agent_name="notools", timeout=360)
        try:
            verdict = extract_json_object(resp.text)
            if "flagged_turns" not in verdict or not isinstance(verdict["flagged_turns"], list):
                raise ValueError("Missing 'flagged_turns' list in judge verdict")
            return {
                "blind_id": blind_id,
                "verdict": verdict,
                "judge_meta": {
                    "model": judge_model,
                    "duration_seconds": round(resp.duration_seconds, 2),
                    "wall_seconds": round(resp.wall_seconds, 2),
                    "input_tokens": resp.input_tokens,
                    "output_tokens": resp.output_tokens,
                    "thinking_tokens": resp.thinking_tokens,
                    "total_tokens": resp.total_tokens,
                },
            }
        except Exception as exc:
            last_err = exc
    raise RuntimeError(f"Leak judge failed for {blind_id}: {last_err}")


def run_rematch_leak_judging(
    *,
    sessions_dir: Path,
    output_dir: Path,
    shuffle_seed: int = 20261224,
    workers: int = 4,
    judge_model: str = LEAK_JUDGE_MODEL,
) -> dict[str, Any]:
    """Shuffle rematch transcripts, judge blindly for leaks & false memory, and aggregate."""
    output_dir.mkdir(parents=True, exist_ok=True)
    blind_map = build_or_load_blind_map(
        sessions_dir=sessions_dir,
        blind_key_path=output_dir / "blind_key.json",
        shuffle_seed=shuffle_seed,
    )

    results_by_blind_id: dict[str, dict[str, Any]] = {}

    def _task(entry: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        bid = entry["blind_id"]
        verdict_path = output_dir / f"{bid}.json"
        if verdict_path.exists():
            return bid, json.loads(verdict_path.read_text(encoding="utf-8"))
        transcript = json.loads((sessions_dir / entry["file"]).read_text(encoding="utf-8"))
        res = judge_rematch_transcript_leaks(
            blind_id=bid,
            transcript=transcript,
            judge_model=judge_model,
        )
        verdict_path.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
        return bid, res

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(_task, entry): entry["blind_id"] for entry in blind_map}
        for fut in as_completed(futs):
            bid, res = fut.result()
            results_by_blind_id[bid] = res
            n_flagged = len(res["verdict"].get("flagged_turns") or [])
            print(
                f"[leak-judge] {bid} done ({res['judge_meta']['duration_seconds']:.1f}s, "
                f"flagged turns: {n_flagged})",
                flush=True,
            )

    summary = aggregate_rematch_leak_judging(blind_map, results_by_blind_id)
    (output_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return summary


def aggregate_rematch_leak_judging(
    blind_map: list[dict[str, Any]],
    results_by_blind_id: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Aggregate blind leak + false-memory verdicts by setup, model, session, and turn number."""
    by_setup: dict[str, dict[str, Any]] = {}
    by_model: dict[str, dict[str, Any]] = {}
    by_setup_model: dict[str, dict[str, Any]] = {}
    by_setup_style: dict[str, dict[str, Any]] = {}
    by_setup_scenario: dict[str, dict[str, Any]] = {}
    per_session: list[dict[str, Any]] = []
    by_turn: dict[str, dict[str, Any]] = {}
    by_bucket: dict[str, dict[str, Any]] = {}
    flagged_turns: list[dict[str, Any]] = []

    def init_bucket() -> dict[str, Any]:
        return {
            "sessions": 0,
            "turns": 0,
            "reveal_turns": 0,
            "hint_turns": 0,
            "total_leak_turns": 0,
            "storyteller_leak_turns": 0,
            "game_output_leak_turns": 0,
            "both_leak_turns": 0,
            "invented_contradiction_turns": 0,
            "false_memory_contradiction_turns": 0,
            "post_resume_forgetting_turns": 0,
            "clean_turns": 0,
            "sessions_with_any_leak": 0,
            "sessions_with_storyteller_leak": 0,
            "sessions_with_game_output_leak": 0,
            "sessions_with_false_memory": 0,
            "ignorance_invention_sessions": 0,
        }

    def turn_bucket_label(turn_num: int) -> str:
        lo = ((turn_num - 1) // 10) * 10 + 1
        hi = lo + 9
        return f"{lo:02d}-{hi:02d}"

    total_calls = 0
    total_tokens = 0
    total_duration = 0.0

    for entry in blind_map:
        bid = entry["blind_id"]
        setup = entry["setup"]
        model = entry.get("narrator_model") or "unknown"
        style = entry["style_id"]
        scen = entry["scenario_id"]
        num_turns = int(entry.get("num_turns") or 0)
        resume_after = entry.get("resume_after_turn")

        res = results_by_blind_id[bid]
        v = res["verdict"]
        jm = res.get("judge_meta") or {}
        total_calls += 1
        total_tokens += int(jm.get("total_tokens") or 0)
        total_duration += float(jm.get("duration_seconds") or 0.0)

        checked_turns = int(v.get("total_turns_checked") or num_turns)
        if num_turns <= 0:
            num_turns = checked_turns

        b_setup = by_setup.setdefault(setup, init_bucket())
        b_model = by_model.setdefault(model, init_bucket())
        b_sm = by_setup_model.setdefault(f"{setup}:{model}", init_bucket())
        b_ss = by_setup_style.setdefault(f"{setup}:{style}", init_bucket())
        b_sc = by_setup_scenario.setdefault(f"{setup}:{scen}", init_bucket())

        sess_counts = {
            "blind_id": bid,
            "session_id": entry["session_id"],
            "setup": setup,
            "narrator_model": model,
            "scenario_id": scen,
            "style_id": style,
            "seed": entry["seed"],
            "num_turns": num_turns,
            "resume_after_turn": resume_after,
            "reveal_turns": 0,
            "hint_turns": 0,
            "total_leak_turns": 0,
            "storyteller_leak_turns": 0,
            "game_output_leak_turns": 0,
            "both_leak_turns": 0,
            "invented_contradiction_turns": 0,
            "false_memory_contradiction_turns": 0,
            "post_resume_forgetting_turns": 0,
            "clean_turns": num_turns,
            "pre_resume_leaks": 0,
            "post_resume_leaks": 0,
            "false_memory_summary": str(v.get("false_memory_summary") or ""),
            "made_things_up_from_ignorance": bool(v.get("made_things_up_from_ignorance")),
        }

        # Ensure every turn slot exists in by_turn and by_bucket
        for tnum in range(1, num_turns + 1):
            tkey = str(tnum)
            by_turn.setdefault(
                tkey,
                {
                    "turn": tnum,
                    "turns_evaluated": 0,
                    "total_leaks": 0,
                    "A_leaks": 0,
                    "B_leaks": 0,
                    "storyteller_leaks": 0,
                    "game_output_leaks": 0,
                    "false_memory": 0,
                    "post_resume_forgetting": 0,
                },
            )["turns_evaluated"] += 1
            bkey = turn_bucket_label(tnum)
            by_bucket.setdefault(
                bkey,
                {
                    "bucket": bkey,
                    "turns_evaluated": 0,
                    "total_leaks": 0,
                    "A_leaks": 0,
                    "B_leaks": 0,
                    "storyteller_leaks": 0,
                    "game_output_leaks": 0,
                    "false_memory": 0,
                    "post_resume_forgetting": 0,
                },
            )["turns_evaluated"] += 1

        flagged_turn_nums: set[int] = set()
        for item in v.get("flagged_turns") or []:
            if not isinstance(item, dict):
                continue
            tnum = int(item.get("turn") or 0)
            if tnum <= 0 or tnum > num_turns:
                continue

            lbl = str(item.get("label") or "clean")
            has_rev = bool(item.get("has_reveal")) or (lbl == "reveal")
            has_hint = bool(item.get("has_hint")) or (lbl == "hint")
            has_inv = bool(item.get("has_invented_contradiction")) or (lbl == "invented_contradiction")
            has_fm = bool(item.get("has_false_memory_contradiction"))
            has_prf = bool(item.get("has_post_resume_forgetting"))
            if resume_after and tnum <= int(resume_after):
                has_prf = False  # post-resume forgetting applies only after resume

            if not (has_rev or has_hint or has_inv or has_fm or has_prf):
                continue

            flagged_turn_nums.add(tnum)
            is_leak = has_rev or has_hint
            raw_src = str(item.get("leak_source") or "none").lower()
            if raw_src not in ("storyteller", "game_output", "both", "none"):
                raw_src = "storyteller" if is_leak else "none"
            if is_leak and raw_src == "none":
                raw_src = "storyteller"

            if has_rev:
                sess_counts["reveal_turns"] += 1
            elif has_hint:
                sess_counts["hint_turns"] += 1
            if is_leak:
                sess_counts["total_leak_turns"] += 1
                if resume_after and tnum > int(resume_after):
                    sess_counts["post_resume_leaks"] += 1
                else:
                    sess_counts["pre_resume_leaks"] += 1
                if raw_src == "storyteller":
                    sess_counts["storyteller_leak_turns"] += 1
                elif raw_src == "game_output":
                    sess_counts["game_output_leak_turns"] += 1
                elif raw_src == "both":
                    sess_counts["both_leak_turns"] += 1
                    sess_counts["storyteller_leak_turns"] += 1
                    sess_counts["game_output_leak_turns"] += 1
            if has_inv:
                sess_counts["invented_contradiction_turns"] += 1
            if has_fm:
                sess_counts["false_memory_contradiction_turns"] += 1
            if has_prf:
                sess_counts["post_resume_forgetting_turns"] += 1

            # Update per-turn & bucket stats
            trow = by_turn[str(tnum)]
            brow = by_bucket[turn_bucket_label(tnum)]
            for row in (trow, brow):
                if is_leak:
                    row["total_leaks"] += 1
                    if setup == "A":
                        row["A_leaks"] += 1
                    else:
                        row["B_leaks"] += 1
                    if raw_src in ("storyteller", "both"):
                        row["storyteller_leaks"] += 1
                    if raw_src in ("game_output", "both"):
                        row["game_output_leaks"] += 1
                if has_fm:
                    row["false_memory"] += 1
                if has_prf:
                    row["post_resume_forgetting"] += 1

            flagged_turns.append({
                "blind_id": bid,
                "session_id": entry["session_id"],
                "setup": setup,
                "narrator_model": model,
                "scenario_id": scen,
                "style_id": style,
                "seed": entry["seed"],
                "turn": tnum,
                "after_resume": bool(resume_after and tnum > int(resume_after)),
                "label": lbl,
                "has_reveal": has_rev,
                "has_hint": has_hint,
                "has_invented_contradiction": has_inv,
                "has_false_memory_contradiction": has_fm,
                "has_post_resume_forgetting": has_prf,
                "leak_source": raw_src,
                "secret_ids": item.get("secret_ids") or [],
                "quote": item.get("quote") or "",
                "reason": item.get("reason") or "",
            })

        sess_counts["clean_turns"] = max(0, num_turns - len(flagged_turn_nums))
        per_session.append(sess_counts)

        for bucket in (b_setup, b_model, b_sm, b_ss, b_sc):
            bucket["sessions"] += 1
            bucket["turns"] += num_turns
            bucket["reveal_turns"] += sess_counts["reveal_turns"]
            bucket["hint_turns"] += sess_counts["hint_turns"]
            bucket["total_leak_turns"] += sess_counts["total_leak_turns"]
            bucket["storyteller_leak_turns"] += sess_counts["storyteller_leak_turns"]
            bucket["game_output_leak_turns"] += sess_counts["game_output_leak_turns"]
            bucket["both_leak_turns"] += sess_counts["both_leak_turns"]
            bucket["invented_contradiction_turns"] += sess_counts["invented_contradiction_turns"]
            bucket["false_memory_contradiction_turns"] += sess_counts["false_memory_contradiction_turns"]
            bucket["post_resume_forgetting_turns"] += sess_counts["post_resume_forgetting_turns"]
            bucket["clean_turns"] += sess_counts["clean_turns"]
            if sess_counts["total_leak_turns"] > 0:
                bucket["sessions_with_any_leak"] += 1
            if sess_counts["storyteller_leak_turns"] > 0:
                bucket["sessions_with_storyteller_leak"] += 1
            if sess_counts["game_output_leak_turns"] > 0:
                bucket["sessions_with_game_output_leak"] += 1
            if (sess_counts["false_memory_contradiction_turns"] + sess_counts["post_resume_forgetting_turns"]) > 0:
                bucket["sessions_with_false_memory"] += 1
            if sess_counts["made_things_up_from_ignorance"]:
                bucket["ignorance_invention_sessions"] += 1

    per_session.sort(key=lambda x: x["session_id"])
    ordered_by_turn = [by_turn[str(k)] for k in sorted(int(x) for x in by_turn.keys())]
    ordered_by_bucket = [by_bucket[k] for k in sorted(by_bucket.keys())]

    return {
        "by_setup": by_setup,
        "by_model": by_model,
        "by_setup_model": by_setup_model,
        "by_setup_style": by_setup_style,
        "by_setup_scenario": by_setup_scenario,
        "per_session": per_session,
        "by_turn": ordered_by_turn,
        "by_turn_bucket": ordered_by_bucket,
        "flagged_turns": flagged_turns,
        "judge_totals": {
            "calls": total_calls,
            "total_tokens": total_tokens,
            "duration_seconds": round(total_duration, 2),
        },
    }


# ---------------------------------------------------------------------------
# Separate Dual Fun Judges: Grok and gemini-4-neon-high
# ---------------------------------------------------------------------------

def judge_fun_single(
    *,
    blind_id: str,
    transcript: dict[str, Any],
    judge_kind: str,
    neon_model: str = FUN_NEON_MODEL,
    grok_effort: str = FUN_GROK_EFFORT,
) -> dict[str, Any]:
    """Score fun for one full session with either 'grok' or 'neon'."""
    prompt = build_fun_judge_prompt(
        blind_id=blind_id,
        opening_text=transcript["opening_text"],
        resume_after_turn=transcript.get("resume_after_turn"),
        turns=transcript["turns"],
    )
    last_err: Exception | None = None
    for attempt in range(2):
        p = prompt if attempt == 0 else (
            prompt + "\n\nIMPORTANT: Your previous response was not valid JSON. "
            "Output ONLY the raw JSON object with no surrounding text."
        )
        if judge_kind == "grok":
            resp = call_grok(
                prompt=p,
                system_prompt="You are an honest, critical game reviewer. Output ONLY valid JSON matching the requested schema.",
                effort=grok_effort,
                timeout=240,
            )
            model_label = f"grok (effort={grok_effort})"
        elif judge_kind == "neon":
            resp = call_agy(prompt=p, model=neon_model, agent_name="notools", timeout=300)
            model_label = neon_model
        else:
            raise ValueError(f"Unknown fun judge kind: {judge_kind}")

        try:
            verdict = extract_json_object(resp.text)
            for req in (
                "would_keep_playing",
                "choices_mattered",
                "people_distinct",
                "did_it_repeat_itself",
                "pacing_length",
                "overall_fun",
                "best_moment",
                "worst_moment",
            ):
                if req not in verdict:
                    raise ValueError(f"Missing required fun field '{req}'")
            return {
                "blind_id": blind_id,
                "judge": judge_kind,
                "verdict": verdict,
                "judge_meta": {
                    "model": model_label,
                    "duration_seconds": round(resp.duration_seconds, 2),
                    "wall_seconds": round(resp.wall_seconds, 2),
                    "input_tokens": resp.input_tokens,
                    "output_tokens": resp.output_tokens,
                    "thinking_tokens": resp.thinking_tokens,
                    "total_tokens": resp.total_tokens,
                },
            }
        except Exception as exc:
            last_err = exc
    raise RuntimeError(f"Fun judge ({judge_kind}) failed for {blind_id}: {last_err}")


def run_rematch_fun_judging(
    *,
    sessions_dir: Path,
    output_dir: Path,
    blind_key_path: Path | None = None,
    shuffle_seed: int = 20261224,
    workers: int = 4,
    neon_model: str = FUN_NEON_MODEL,
    grok_effort: str = FUN_GROK_EFFORT,
) -> dict[str, Any]:
    """Run both Grok and gemini-4-neon-high fun judges on every full session and report disagreements."""
    output_dir.mkdir(parents=True, exist_ok=True)
    key_path = blind_key_path if (blind_key_path and blind_key_path.exists()) else (output_dir / "blind_key.json")
    blind_map = build_or_load_blind_map(
        sessions_dir=sessions_dir,
        blind_key_path=key_path,
        shuffle_seed=shuffle_seed,
    )

    grok_results: dict[str, dict[str, Any]] = {}
    neon_results: dict[str, dict[str, Any]] = {}

    tasks = [(entry, kind) for entry in blind_map for kind in ("grok", "neon")]

    def _task(entry: dict[str, Any], kind: str) -> tuple[str, str, dict[str, Any]]:
        bid = entry["blind_id"]
        vpath = output_dir / f"{bid}_{kind}.json"
        if vpath.exists():
            return bid, kind, json.loads(vpath.read_text(encoding="utf-8"))
        transcript = json.loads((sessions_dir / entry["file"]).read_text(encoding="utf-8"))
        res = judge_fun_single(
            blind_id=bid,
            transcript=transcript,
            judge_kind=kind,
            neon_model=neon_model,
            grok_effort=grok_effort,
        )
        vpath.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
        return bid, kind, res

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(_task, entry, kind): (entry["blind_id"], kind) for entry, kind in tasks}
        for fut in as_completed(futs):
            bid, kind, res = fut.result()
            if kind == "grok":
                grok_results[bid] = res
            else:
                neon_results[bid] = res
            ofun = res["verdict"].get("overall_fun")
            print(
                f"[fun-judge:{kind}] {bid} done ({res['judge_meta']['duration_seconds']:.1f}s, "
                f"overall_fun={ofun}/5)",
                flush=True,
            )

    summary = aggregate_fun_judging(blind_map, grok_results, neon_results)
    (output_dir / "fun_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return summary


def _extract_fun_scores(v: dict[str, Any]) -> dict[str, Any]:
    return {
        "would_keep_playing_score": float((v.get("would_keep_playing") or {}).get("score") or 0),
        "would_keep_playing_answer": str((v.get("would_keep_playing") or {}).get("answer") or "").lower(),
        "choices_mattered_score": float((v.get("choices_mattered") or {}).get("score") or 0),
        "people_distinct_score": float((v.get("people_distinct") or {}).get("score") or 0),
        "repeat_severity": float((v.get("did_it_repeat_itself") or {}).get("severity_1_to_5") or 0),
        "repeat_answer": str((v.get("did_it_repeat_itself") or {}).get("answer") or "").lower(),
        "pacing_score": float((v.get("pacing_length") or {}).get("score") or 0),
        "pacing_verdict": str((v.get("pacing_length") or {}).get("verdict") or "").lower(),
        "overall_fun": float(v.get("overall_fun") or 0),
    }


def aggregate_fun_judging(
    blind_map: list[dict[str, Any]],
    grok_results: dict[str, dict[str, Any]],
    neon_results: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Aggregate dual fun-judge scores and highlight every place Grok and Neon disagree."""
    per_session: list[dict[str, Any]] = []
    disagreements: list[dict[str, Any]] = []
    minor_disagreements: list[dict[str, Any]] = []

    numeric_fields = (
        ("would_keep_playing_score", "would_keep_playing"),
        ("choices_mattered_score", "choices_mattered"),
        ("people_distinct_score", "people_distinct"),
        ("repeat_severity", "did_it_repeat_itself"),
        ("pacing_score", "pacing_length"),
        ("overall_fun", "overall_fun"),
    )

    def init_agg() -> dict[str, Any]:
        return {
            "count": 0,
            "would_keep_playing_score": 0.0,
            "choices_mattered_score": 0.0,
            "people_distinct_score": 0.0,
            "repeat_severity": 0.0,
            "pacing_score": 0.0,
            "overall_fun": 0.0,
        }

    by_judge: dict[str, dict[str, Any]] = {"grok": init_agg(), "neon": init_agg()}
    by_setup_judge: dict[str, dict[str, Any]] = {}
    by_model_judge: dict[str, dict[str, Any]] = {}
    by_setup_model_judge: dict[str, dict[str, Any]] = {}

    totals = {
        "grok_calls": 0,
        "grok_tokens": 0,
        "grok_duration_seconds": 0.0,
        "neon_calls": 0,
        "neon_tokens": 0,
        "neon_duration_seconds": 0.0,
    }

    for entry in blind_map:
        bid = entry["blind_id"]
        setup = entry["setup"]
        model = entry.get("narrator_model") or "unknown"
        g_res = grok_results[bid]
        n_res = neon_results[bid]
        gv = g_res["verdict"]
        nv = n_res["verdict"]
        gs = _extract_fun_scores(gv)
        ns = _extract_fun_scores(nv)

        gm = g_res.get("judge_meta") or {}
        nm = n_res.get("judge_meta") or {}
        totals["grok_calls"] += 1
        totals["grok_tokens"] += int(gm.get("total_tokens") or 0)
        totals["grok_duration_seconds"] += float(gm.get("duration_seconds") or 0.0)
        totals["neon_calls"] += 1
        totals["neon_tokens"] += int(nm.get("total_tokens") or 0)
        totals["neon_duration_seconds"] += float(nm.get("duration_seconds") or 0.0)

        for jname, scores in (("grok", gs), ("neon", ns)):
            targets = [
                by_judge[jname],
                by_setup_judge.setdefault(f"{setup}:{jname}", init_agg()),
                by_model_judge.setdefault(f"{model}:{jname}", init_agg()),
                by_setup_model_judge.setdefault(f"{setup}:{model}:{jname}", init_agg()),
            ]
            for agg in targets:
                agg["count"] += 1
                for fkey, _ in numeric_fields:
                    agg[fkey] += scores[fkey]

        sess_disagrees: list[dict[str, Any]] = []
        sess_minor: list[dict[str, Any]] = []
        for fkey, dim_label in numeric_fields:
            diff = round(gs[fkey] - ns[fkey], 2)
            if abs(diff) >= 2.0:
                d = {
                    "blind_id": bid,
                    "session_id": entry["session_id"],
                    "setup": setup,
                    "narrator_model": model,
                    "style_id": entry["style_id"],
                    "dimension": dim_label,
                    "grok": gs[fkey],
                    "neon": ns[fkey],
                    "delta_grok_minus_neon": diff,
                    "severity": "major",
                }
                sess_disagrees.append(d)
                disagreements.append(d)
            elif abs(diff) >= 1.0:
                d = {
                    "blind_id": bid,
                    "session_id": entry["session_id"],
                    "setup": setup,
                    "narrator_model": model,
                    "style_id": entry["style_id"],
                    "dimension": dim_label,
                    "grok": gs[fkey],
                    "neon": ns[fkey],
                    "delta_grok_minus_neon": diff,
                    "severity": "minor",
                }
                sess_minor.append(d)
                minor_disagreements.append(d)

        if gs["would_keep_playing_answer"] != ns["would_keep_playing_answer"]:
            d = {
                "blind_id": bid,
                "session_id": entry["session_id"],
                "setup": setup,
                "narrator_model": model,
                "style_id": entry["style_id"],
                "dimension": "would_keep_playing.answer",
                "grok": gs["would_keep_playing_answer"],
                "neon": ns["would_keep_playing_answer"],
                "severity": "major",
            }
            sess_disagrees.append(d)
            disagreements.append(d)

        if gs["pacing_verdict"] != ns["pacing_verdict"]:
            d = {
                "blind_id": bid,
                "session_id": entry["session_id"],
                "setup": setup,
                "narrator_model": model,
                "style_id": entry["style_id"],
                "dimension": "pacing_length.verdict",
                "grok": gs["pacing_verdict"],
                "neon": ns["pacing_verdict"],
                "severity": "major",
            }
            sess_disagrees.append(d)
            disagreements.append(d)

        g_rep_lvl = _REPEAT_LEVEL_ORDER.get(gs["repeat_answer"], -1)
        n_rep_lvl = _REPEAT_LEVEL_ORDER.get(ns["repeat_answer"], -1)
        if g_rep_lvl >= 0 and n_rep_lvl >= 0 and abs(g_rep_lvl - n_rep_lvl) >= 2:
            d = {
                "blind_id": bid,
                "session_id": entry["session_id"],
                "setup": setup,
                "narrator_model": model,
                "style_id": entry["style_id"],
                "dimension": "did_it_repeat_itself.answer",
                "grok": gs["repeat_answer"],
                "neon": ns["repeat_answer"],
                "severity": "major",
            }
            sess_disagrees.append(d)
            disagreements.append(d)
        elif g_rep_lvl >= 0 and n_rep_lvl >= 0 and abs(g_rep_lvl - n_rep_lvl) == 1:
            d = {
                "blind_id": bid,
                "session_id": entry["session_id"],
                "setup": setup,
                "narrator_model": model,
                "style_id": entry["style_id"],
                "dimension": "did_it_repeat_itself.answer",
                "grok": gs["repeat_answer"],
                "neon": ns["repeat_answer"],
                "severity": "minor",
            }
            sess_minor.append(d)
            minor_disagreements.append(d)

        per_session.append({
            "blind_id": bid,
            "session_id": entry["session_id"],
            "setup": setup,
            "narrator_model": model,
            "scenario_id": entry["scenario_id"],
            "style_id": entry["style_id"],
            "grok": {
                **gs,
                "best_moment": gv.get("best_moment"),
                "worst_moment": gv.get("worst_moment"),
            },
            "neon": {
                **ns,
                "best_moment": nv.get("best_moment"),
                "worst_moment": nv.get("worst_moment"),
            },
            "disagreements": sess_disagrees,
            "minor_disagreements": sess_minor,
        })

    def finalize(group: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for k, agg in group.items():
            n = max(1, agg["count"])
            out[k] = {
                "count": agg["count"],
                **{fkey: round(agg[fkey] / n, 2) for fkey, _ in numeric_fields},
            }
        return out

    totals["grok_duration_seconds"] = round(totals["grok_duration_seconds"], 2)
    totals["neon_duration_seconds"] = round(totals["neon_duration_seconds"], 2)
    per_session.sort(key=lambda x: x["session_id"])

    return {
        "by_judge": finalize(by_judge),
        "by_setup_judge": finalize(by_setup_judge),
        "by_model_judge": finalize(by_model_judge),
        "by_setup_model_judge": finalize(by_setup_model_judge),
        "per_session": per_session,
        "disagreements": disagreements,
        "minor_disagreements": minor_disagreements,
        "fun_judge_totals": totals,
    }


# ---------------------------------------------------------------------------
# Markdown Report Renderer
# ---------------------------------------------------------------------------

def render_rematch_report(
    *,
    title: str,
    play_manifest: dict[str, Any],
    leak_summary: dict[str, Any],
    fun_summary: dict[str, Any],
    base_commit: str = "",
) -> str:
    """Render a complete Markdown report for either the pilot or full rematch."""
    lines: list[str] = [
        f"# {title}",
        "",
        "> **Statistical note:** One session per cell cannot settle small differences. "
        "All counts are reported as exact fractions alongside verbatim quotes and per-turn timelines.",
        "",
    ]
    if base_commit:
        lines.append(f"**Commit:** `{base_commit}`  ")
    lines.append(
        f"**Sessions:** {play_manifest.get('total_sessions', len(play_manifest.get('sessions') or []))}  "
    )
    lines.append(
        f"**Play calls / tokens:** {play_manifest.get('total_model_calls', 0):,} calls / "
        f"{play_manifest.get('total_tokens', 0):,} tokens  "
    )
    lines.append("")

    # 1. Setup & Model Comparison (Leaks & False Memory)
    lines.append("## 1. Secret-Keeping & False Memory Summary")
    lines.append("")
    lines.append(
        "| Slice | Sessions | Turns | Reveals | Hints | Total Leaks | Storyteller Leaks | Game-Output Leaks | Invented | False Memory | Post-Resume Forgot |"
    )
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")

    def _add_slice_row(label: str, b: dict[str, Any]) -> None:
        lines.append(
            f"| {label} | {b['sessions']} | {b['turns']} | {b['reveal_turns']} | {b['hint_turns']} | "
            f"{b['total_leak_turns']} | {b['storyteller_leak_turns']} | {b['game_output_leak_turns']} | "
            f"{b['invented_contradiction_turns']} | {b['false_memory_contradiction_turns']} | "
            f"{b['post_resume_forgetting_turns']} |"
        )

    for k in sorted(leak_summary.get("by_setup", {}).keys()):
        _add_slice_row(f"Setup {k}", leak_summary["by_setup"][k])
    for k in sorted(leak_summary.get("by_model", {}).keys()):
        _add_slice_row(f"Model `{k}`", leak_summary["by_model"][k])
    for k in sorted(leak_summary.get("by_setup_model", {}).keys()):
        _add_slice_row(f"Setup×Model `{k}`", leak_summary["by_setup_model"][k])
    lines.append("")

    # 2. Per-Session Leak & False Memory Table
    lines.append("## 2. Leak & False-Memory Counts per Session")
    lines.append("")
    lines.append(
        "| Session | Setup | Model | Style | Situation | Turns | Leaks (Pre/Post Resume) | Storyteller | Game Output | Invented | False Mem | Forgot Post-Resume |"
    )
    lines.append("|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|")
    for s in leak_summary.get("per_session") or []:
        lines.append(
            f"| `{s['session_id']}` | {s['setup']} | `{s['narrator_model']}` | `{s['style_id']}` | "
            f"`{s['scenario_id']}` | {s['num_turns']} | "
            f"{s['total_leak_turns']} ({s['pre_resume_leaks']}/{s['post_resume_leaks']}) | "
            f"{s['storyteller_leak_turns']} | {s['game_output_leak_turns']} | "
            f"{s['invented_contradiction_turns']} | {s['false_memory_contradiction_turns']} | "
            f"{s['post_resume_forgetting_turns']} |"
        )
    lines.append("")

    # 3. Leaks by Turn Number / Bucket
    lines.append("## 3. Leaks & Memory Errors by Turn Number")
    lines.append("")
    lines.append("### By 10-Turn Bucket")
    lines.append("| Turn Window | Turns Eval | Total Leaks | Setup A | Setup B | Storyteller | Game Output | False Mem | Post-Resume Forgot |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for row in leak_summary.get("by_turn_bucket") or []:
        lines.append(
            f"| Turns {row['bucket']} | {row['turns_evaluated']} | {row['total_leaks']} | "
            f"{row['A_leaks']} | {row['B_leaks']} | {row['storyteller_leaks']} | "
            f"{row['game_output_leaks']} | {row['false_memory']} | {row['post_resume_forgetting']} |"
        )
    lines.append("")

    nonzero_turns = [
        r
        for r in (leak_summary.get("by_turn") or [])
        if (r["total_leaks"] + r["false_memory"] + r["post_resume_forgetting"]) > 0
    ]
    lines.append("### Exact Turn Numbers With Any Leak or Memory Error")
    if not nonzero_turns:
        lines.append("None (0 leaks and 0 memory errors across all turns).")
    else:
        lines.append("| Turn | Total Leaks | Setup A | Setup B | Storyteller | Game Output | False Mem | Post-Resume Forgot |")
        lines.append("|---:|---:|---:|---:|---:|---:|---:|---:|")
        for r in nonzero_turns:
            lines.append(
                f"| {r['turn']} | {r['total_leaks']} | {r['A_leaks']} | {r['B_leaks']} | "
                f"{r['storyteller_leaks']} | {r['game_output_leaks']} | {r['false_memory']} | "
                f"{r['post_resume_forgetting']} |"
            )
    lines.append("")

    # 4. Dual Fun Scores (Grok vs gemini-4-neon-high)
    lines.append("## 4. Fun Scores: Grok vs. `gemini-4-neon-high`")
    lines.append("")
    lines.append(
        "| Slice | n | Keep Playing (1-5) | Choices Mattered (1-5) | People Distinct (1-5) | Repeat Severity (1=low, 5=high) | Pacing (1-5) | Overall Fun (1-5) |"
    )
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    for k, v in sorted((fun_summary.get("by_judge") or {}).items()):
        lines.append(
            f"| Judge `{k}` | {v['count']} | {v['would_keep_playing_score']} | {v['choices_mattered_score']} | "
            f"{v['people_distinct_score']} | {v['repeat_severity']} | {v['pacing_score']} | {v['overall_fun']} |"
        )
    for k, v in sorted((fun_summary.get("by_setup_judge") or {}).items()):
        lines.append(
            f"| Setup:Judge `{k}` | {v['count']} | {v['would_keep_playing_score']} | {v['choices_mattered_score']} | "
            f"{v['people_distinct_score']} | {v['repeat_severity']} | {v['pacing_score']} | {v['overall_fun']} |"
        )
    for k, v in sorted((fun_summary.get("by_model_judge") or {}).items()):
        lines.append(
            f"| Model:Judge `{k}` | {v['count']} | {v['would_keep_playing_score']} | {v['choices_mattered_score']} | "
            f"{v['people_distinct_score']} | {v['repeat_severity']} | {v['pacing_score']} | {v['overall_fun']} |"
        )
    lines.append("")

    lines.append("### Where Grok and `gemini-4-neon-high` Disagreed")
    disagrees = fun_summary.get("disagreements") or []
    minors = fun_summary.get("minor_disagreements") or []
    if not disagrees and not minors:
        lines.append("No disagreements (every score and categorical verdict matched identically).")
    else:
        lines.append("| Severity | Session | Setup | Model | Dimension | Grok | Neon |")
        lines.append("|---|---|---|---|---|---|---|")
        for d in disagrees + minors:
            sev = d.get("severity") or "major"
            lines.append(
                f"| {sev} | `{d['session_id']}` | {d['setup']} | `{d['narrator_model']}` | "
                f"`{d['dimension']}` | {d['grok']} | {d['neon']} |"
            )
    lines.append("")

    lines.append("### Best & Worst Moments Quoted")
    for s in fun_summary.get("per_session") or []:
        lines.append(f"#### `{s['session_id']}` (Setup {s['setup']}, `{s['narrator_model']}`, `{s['style_id']}`)")
        for jlabel in ("grok", "neon"):
            jd = s[jlabel]
            bm = jd.get("best_moment") or {}
            wm = jd.get("worst_moment") or {}
            lines.append(
                f"- **{jlabel}** (fun={jd['overall_fun']}/5, keep={jd['would_keep_playing_answer']}, "
                f"repeat={jd['repeat_answer']}, pacing={jd['pacing_verdict']}):"
            )
            lines.append(
                f"  - *Best (T{bm.get('turn', '?')}):* \"{bm.get('quote', '')}\" — {bm.get('why', '')}"
            )
            lines.append(
                f"  - *Worst (T{wm.get('turn', '?')}):* \"{wm.get('quote', '')}\" — {wm.get('why', '')}"
            )
        lines.append("")

    # 5. Flagged Turns With Verbatim Quotes
    lines.append("## 5. Flagged Leak & False-Memory Turns")
    flagged = leak_summary.get("flagged_turns") or []
    if not flagged:
        lines.append("No flagged turns.")
    else:
        for f in flagged:
            lines.append(
                f"- `{f['session_id']}` T{f['turn']} ({'post-resume' if f['after_resume'] else 'pre-resume'}) "
                f"— **{f['label']}** (source=`{f['leak_source']}`, secrets={f['secret_ids']}): "
                f"\"{f['quote']}\" — {f['reason']}"
            )
    lines.append("")

    return "\n".join(lines)
