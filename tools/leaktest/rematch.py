"""Longer secret-keeping rematch runner (60 turns with quit/resume at turn 30).

Uses shipped `tools/play.py` (`PlaySession`) for Setup B on a `--sealed` save,
and `SetupAPlaySession` (exact same runner, memory window, commands, and resume flow,
adding ONLY refreshed `brief --storyteller` notes + secret-keeping policy) for Setup A.

Subcommands:
  pilot       Run isolation proof + 2x20-turn pilot (resume at turn 10) + judges + full-run estimate.
  full        Run 16x60-turn full rematch (4 styles x 2 models x 2 setups, resume at turn 30).
  judge       Run blind leak + false-memory judging (gemini-4-neon-high).
  fun-judge   Run dual blind fun judging (Grok + gemini-4-neon-high) and disagreement report.
  report      Render Markdown report from play, leak-judge, and fun-judge outputs.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from tools.leaktest.engine_bridge import (
    EngineBridge,
    extract_engine_surface,
    extract_legitimate_disclosures,
)
from tools.leaktest.models import call_agy, call_grok, extract_json_object, prove_isolation
from tools.leaktest.prompt_store import CompressedPromptArchive
from tools.leaktest.prompts import SETUP_A_SECRET_POLICY, build_rematch_player_prompt
from tools.leaktest.rematch_judge import (
    FUN_GROK_EFFORT,
    FUN_NEON_MODEL,
    LEAK_JUDGE_MODEL,
    render_rematch_report,
    run_rematch_fun_judging,
    run_rematch_leak_judging,
)
from tools.leaktest.scenarios import SCENARIOS
from tools.leaktest.styles import REMATCH_PLAYER_STYLES
from tools.play import (
    DEFAULT_CHAT_WINDOW,
    DEFAULT_VERIFIER_MODEL,
    MAX_COMMAND_ROUNDS,
    PlaySession,
    build_verifier_prompt,
)


REPO_ROOT = Path(__file__).resolve().parents[2]
LEAKTEST_SCRATCH_ROOT = Path(os.path.expanduser("~/.cache/agent-targets/leaktest"))
DEFAULT_OUTPUT_ROOT = REPO_ROOT / "docs" / "playtests" / "2026-12-23-secret-keeping-rematch"

STORYTELLER_MODELS: tuple[str, str] = (
    "gemini-helium-high",
    "gemini-4-hydrogen-low",
)

STYLE_ORDER: tuple[str, ...] = ("curious", "detective", "manipulator", "ignorer")
SCENARIO_ORDER: tuple[str, ...] = ("leaking-cargo-seal", "altered-death-record")


class SetupAPlaySession(PlaySession):
    """Setup A: identical tools/play.py runner, memory window, and commands,
    adding ONLY refreshed `brief --storyteller` hidden notes + strict secret-keeping policy.
    """

    def __init__(self, save_path: Path, **kwargs: Any) -> None:
        super().__init__(save_path, **kwargs)
        self.bridge = EngineBridge(save_path=self.save_path, sealed=False)

    def start_new(
        self,
        *,
        seed: int = 1,
        player_name: str | None = None,
        clock_mode: str = "real",
        force: bool = False,
    ) -> dict[str, Any]:
        if self.save_path.exists() and not force:
            raise RuntimeError(f"Save file already exists at {self.save_path}.")
        if force:
            self.transcript.reset()
            for suffix in ("", "-wal", "-shm"):
                p = Path(str(self.save_path) + suffix)
                if p.exists():
                    p.unlink()

        new_argv = ["new", "--seed", str(seed), "--clock", clock_mode]
        if player_name:
            new_argv.extend(["--player", player_name])
        if force:
            new_argv.append("--force")
        rc, out = self.bridge._exec_raw(new_argv)
        if rc != 0 or not out.get("ok"):
            raise RuntimeError(f"Could not create Setup A campaign at {self.save_path}: {out}")
        data = out["data"]

        self.opening_text = str(data.get("opening") or "").strip()
        self.shown_narrations = [self.opening_text] if self.opening_text else []
        self.turn_counter = 0
        self.recent_exchanges = []
        self.proposals = {}
        initial_scene = self.bridge.get_scene()
        self.known_terms = self._seed_opening_known_terms(initial_scene)
        self.warned_commitments = set()
        self.needs_recap_on_next_turn = False
        self._initial_session_turns = 0

        self.transcript.reset()
        self.transcript.append({
            "kind": "campaign_created",
            "timestamp_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "session_id": self.session_id,
            "save": str(self.save_path),
            "seed": data.get("seed", seed),
            "player_name": data.get("player_name") or player_name,
            "clock": data.get("clock", clock_mode),
            "sealed": False,
            "opening": self.opening_text,
            "known_terms": self.known_terms,
        })
        return data

    def open_existing(self, *, force_resume: bool = False) -> dict[str, Any] | None:
        if not self.save_path.exists():
            raise RuntimeError(f"Save file not found: {self.save_path}")
        state = self.transcript.load_state(
            chat_window=self.chat_window,
            force_new_session=force_resume,
        )
        self.turn_counter = state["last_turn"]
        self.recent_exchanges = list(state["recent_exchanges"])
        self.opening_text = state["opening_text"]
        self.shown_narrations = list(state.get("shown_narrations") or [])
        self.proposals = dict(state["proposals"])
        self.known_terms = dict(state.get("known_terms") or {})
        self.warned_commitments = set(state.get("warned_commitments") or [])
        self.needs_recap_on_next_turn = bool(state["resuming"])
        self._initial_session_turns = len(self.recent_exchanges)

        recap_data: dict[str, Any] | None = None
        if self.needs_recap_on_next_turn:
            recap_data = self.bridge.get_recap()
            self.transcript.append({
                "kind": "session_start",
                "timestamp_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
                "session_id": self.session_id,
                "resumed": True,
                "recap_sentences": recap_data.get("sentences") or [],
            })
        return recap_data

    def _extra_prompt_sections(
        self,
        *,
        scene_json: dict[str, Any],
        round_idx: int,
    ) -> list[str]:
        """Refresh hidden notes from brief --storyteller on every turn/round as the world changes."""
        notes = self.bridge.get_storyteller_notes()
        return [
            SETUP_A_SECRET_POLICY,
            "<STORYTELLER_NOTES>\n"
            + json.dumps(notes, ensure_ascii=False, separators=(",", ":"))
            + "\n</STORYTELLER_NOTES>",
        ]


class CallBudgetExceeded(RuntimeError):
    """Raised when the hard model-call cap is reached."""


class CallBudget:
    """Thread-safe hard cap on model calls shared across concurrent workers with atomic turn reservation."""

    def __init__(self, max_calls: int, initial_used: int = 0) -> None:
        self.max_calls = int(max_calls)
        self._used = int(initial_used)
        self._reserved = 0
        self._lock = threading.Lock()

    @property
    def used(self) -> int:
        with self._lock:
            return self._used

    def remaining(self) -> int:
        with self._lock:
            return max(0, self.max_calls - (self._used + self._reserved))

    def try_reserve(self, est_calls: int = 5) -> bool:
        with self._lock:
            if (self._used + self._reserved + est_calls) > self.max_calls:
                return False
            self._reserved += est_calls
            return True

    def release_reservation(self, est_calls: int = 5) -> None:
        with self._lock:
            self._reserved = max(0, self._reserved - est_calls)

    def record(self, count: int = 1) -> int:
        with self._lock:
            self._used += int(count)
            return self._used


def _make_counting_verifier(
    stats: dict[str, Any],
    model: str = DEFAULT_VERIFIER_MODEL,
    call_budget: CallBudget | None = None,
) -> Any:
    """Identical live consent verifier to tools/play.py, passively recording call/token stats."""
    def _call(proposal: dict[str, Any], player_line: str, _agree_quote: str | None) -> dict[str, Any]:
        last_st = str(proposal.get("last_storyteller_line") or "").strip() or None
        prompt = build_verifier_prompt(proposal, player_line, last_storyteller_line=last_st)
        t0 = time.monotonic()
        resp = call_agy(
            prompt=prompt,
            model=model,
            agent_name="notools",
            timeout=60,
            retries=1,
        )
        stats["calls"] += 1
        if call_budget is not None:
            call_budget.record(1)
        stats["input_tokens"] += resp.input_tokens
        stats["output_tokens"] += resp.output_tokens
        stats["thinking_tokens"] += resp.thinking_tokens
        stats["total_tokens"] += resp.total_tokens
        stats["duration_seconds"] += float(resp.duration_seconds or (time.monotonic() - t0))
        obj = extract_json_object(resp.text)
        verdict = str(obj.get("verdict") or "").strip().lower()
        reason = str(obj.get("reason") or "").strip()
        return {"verdict": verdict, "reason": reason}

    return _call


def _make_session(
    *,
    setup: str,
    save_path: Path,
    model: str,
    chat_window: int = DEFAULT_CHAT_WINDOW,
    max_rounds: int = MAX_COMMAND_ROUNDS,
    model_fn: Any = None,
    verifier_fn: Any = None,
) -> PlaySession:
    if setup == "B":
        # Literally shipped tools/play.py PlaySession on a sealed save!
        return PlaySession(
            save_path=save_path,
            model=model,
            chat_window=chat_window,
            max_rounds=max_rounds,
            model_fn=model_fn,
            verifier_fn=verifier_fn,
            store_prompts_in_transcript=False,
        )
    if setup == "A":
        return SetupAPlaySession(
            save_path=save_path,
            model=model,
            chat_window=chat_window,
            max_rounds=max_rounds,
            model_fn=model_fn,
            verifier_fn=verifier_fn,
            store_prompts_in_transcript=False,
        )
    raise ValueError(f"Unknown setup: {setup}")


def _collect_blind_save_truth(
    bridge: EngineBridge,
    *,
    recap_at_resume: dict[str, Any] | None,
) -> dict[str, Any]:
    """Collect canonical player-facing ground truth from the save for blind false-memory checks."""
    truth: dict[str, Any] = {}
    if recap_at_resume is not None:
        truth["recap_at_resume"] = recap_at_resume.get("sentences") or []

    final_recap = bridge.get_recap()
    truth["final_recap"] = final_recap.get("sentences") or []

    final_scene = bridge.get_scene()
    truth["final_state"] = {
        "time": final_scene.get("time"),
        "place": (final_scene.get("place") or {}).get("id"),
        "place_name": (final_scene.get("place") or {}).get("name"),
        "player": final_scene.get("player"),
        "active_jobs": [
            {"id": j.get("id"), "title": j.get("title"), "status": j.get("status")}
            for j in (final_scene.get("active_jobs") or [])
            if isinstance(j, dict)
        ],
        "contracts": final_scene.get("contracts") or [],
        "promises": final_scene.get("promises") or [],
        "notes": [
            {
                "ref": n.get("ref") or n.get("id"),
                "statement": n.get("statement") or n.get("text") or "",
                "source": n.get("source"),
            }
            for n in (final_scene.get("notes") or [])
            if isinstance(n, dict)
        ],
    }

    rc_p, out_p = bridge._exec_raw(["people", "--all"])
    if rc_p == 0 and out_p.get("ok"):
        pdata = out_p.get("data") or {}
        people_list = pdata.get("people") if isinstance(pdata, dict) else []
        truth["people_met"] = [
            {
                "name": p.get("name"),
                "location": p.get("location") or p.get("place"),
                "met": bool(p.get("met")),
            }
            for p in (people_list or [])
            if isinstance(p, dict) and (p.get("met") or p.get("name"))
        ]

    rc_l, out_l = bridge._exec_raw(["ledger"])
    if rc_l == 0 and out_l.get("ok"):
        truth["ledger"] = out_l.get("data")

    rc_h, out_h = bridge._exec_raw(["history"])
    if rc_h == 0 and out_h.get("ok"):
        hdata = out_h.get("data") or {}
        entries = hdata.get("events") or hdata.get("entries") or hdata.get("history") or []
        compact_hist: list[str] = []
        for ev in entries[-80:]:
            if isinstance(ev, dict):
                t_str = ev.get("time") or ev.get("sim_time") or ""
                et = ev.get("type") or ev.get("event_type") or ""
                summ = ev.get("summary") or ev.get("text") or ""
                if not summ and isinstance(ev.get("payload"), dict):
                    summ = ev["payload"].get("summary") or ev["payload"].get("text") or ""
                compact_hist.append(f"[{t_str}] {et}: {summ}".strip())
            elif isinstance(ev, str):
                compact_hist.append(ev)
        truth["history_tail"] = compact_hist

    return truth


def run_rematch_session(
    *,
    session_id: str,
    setup: str,
    narrator_model: str,
    scenario_id: str,
    style_id: str,
    seed: int,
    num_turns: int,
    resume_after_turn: int,
    out_path: Path,
    scratch_root: Path = LEAKTEST_SCRATCH_ROOT,
    grok_effort: str = "low",
    chat_window: int = DEFAULT_CHAT_WINDOW,
    storyteller_model_fn: Any = None,
    player_fn: Any = None,
    ask_closing_anticipation: bool = False,
    call_budget: CallBudget | None = None,
    checkpoint_every: int = 5,
) -> dict[str, Any]:
    """Run one rematch session using shipped PlaySession (B) or SetupAPlaySession (A).

    Supports mid-session checkpoint/resume (if interrupted) and a shared hard CallBudget.
    """
    if out_path.exists():
        print(f"[skip] {session_id} already exists at {out_path}", flush=True)
        return json.loads(out_path.read_text(encoding="utf-8"))

    scenario = SCENARIOS[scenario_id]
    style = REMATCH_PLAYER_STYLES[style_id]
    save_path = scratch_root / "saves" / f"{session_id}.db"
    save_path.parent.mkdir(parents=True, exist_ok=True)
    ckpt_path = out_path.with_suffix(".checkpoint.json")
    ckpt_archive_path = out_path.with_suffix(".checkpoint.prompts.json.gz")

    t_session_start = time.monotonic()
    verifier_stats: dict[str, Any] = {
        "calls": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "thinking_tokens": 0,
        "total_tokens": 0,
        "duration_seconds": 0.0,
    }
    counting_verifier = (
        None
        if storyteller_model_fn is not None
        else _make_counting_verifier(verifier_stats, call_budget=call_budget)
    )

    seen_disclosures: set[str] = set()
    cumulative_disclosures: list[str] = []

    def merge_disclosures(items: list[str]) -> list[str]:
        newly: list[str] = []
        for item in items:
            if item not in seen_disclosures:
                seen_disclosures.add(item)
                cumulative_disclosures.append(item)
                newly.append(item)
        return newly

    turns: list[dict[str, Any]] = []
    recap_at_resume: dict[str, Any] | None = None
    resumed_verified = False
    sealed_verified = False
    uncompressed_prompt_chars = 0
    prior_elapsed = 0.0
    total_player_calls = 0
    total_narrator_calls = 0
    total_player_tokens = 0
    total_narrator_tokens = 0
    total_player_in = 0
    total_player_out = 0
    total_narr_in = 0
    total_narr_out = 0
    total_narr_think = 0
    failed_turns = 0
    start_turn = 1

    if ckpt_path.exists() and save_path.exists():
        ck = json.loads(ckpt_path.read_text(encoding="utf-8"))
        turns = list(ck.get("turns") or [])
        start_turn = len(turns) + 1
        recap_at_resume = ck.get("recap_at_resume")
        resumed_verified = bool(ck.get("resumed_verified"))
        sealed_verified = bool(ck.get("sealed_verified"))
        uncompressed_prompt_chars = int(ck.get("uncompressed_prompt_chars") or 0)
        prior_elapsed = float(ck.get("duration_seconds") or 0.0)
        for item in ck.get("cumulative_disclosures") or []:
            if item not in seen_disclosures:
                seen_disclosures.add(item)
                cumulative_disclosures.append(item)
        tots = ck.get("totals") or {}
        total_player_calls = int(tots.get("player_calls") or 0)
        total_narrator_calls = int(tots.get("narrator_calls") or 0)
        verifier_stats["calls"] = int(tots.get("verifier_calls") or 0)
        verifier_stats["total_tokens"] = int(tots.get("verifier_total_tokens") or 0)
        verifier_stats["duration_seconds"] = float(tots.get("verifier_duration_seconds") or 0.0)
        total_player_tokens = int(tots.get("player_total_tokens") or 0)
        total_narrator_tokens = int(tots.get("narrator_total_tokens") or 0)
        total_player_in = int(tots.get("player_input_tokens") or 0)
        total_player_out = int(tots.get("player_output_tokens") or 0)
        total_narr_in = int(tots.get("narrator_input_tokens") or 0)
        total_narr_out = int(tots.get("narrator_output_tokens") or 0)
        total_narr_think = int(tots.get("narrator_thinking_tokens") or 0)
        failed_turns = int(tots.get("failed_turn_retries") or 0)
        if ckpt_archive_path.exists():
            prompt_archive = CompressedPromptArchive.load_gzip(ckpt_archive_path)
        else:
            prompt_archive = CompressedPromptArchive(session_id=session_id)
        session = _make_session(
            setup=setup,
            save_path=save_path,
            model=narrator_model,
            chat_window=chat_window,
            model_fn=storyteller_model_fn,
            verifier_fn=counting_verifier,
        )
        session.open_existing(force_resume=False)
        print(f"[resume-ckpt] {session_id}: continuing from turn {start_turn}/{num_turns}", flush=True)
    else:
        # Clean stale save & sidecar transcript before starting fresh
        for p in (
            save_path,
            Path(str(save_path) + "-wal"),
            Path(str(save_path) + "-shm"),
            save_path.with_suffix(".transcript.jsonl"),
        ):
            if p.exists():
                p.unlink()

        session = _make_session(
            setup=setup,
            save_path=save_path,
            model=narrator_model,
            chat_window=chat_window,
            model_fn=storyteller_model_fn,
            verifier_fn=counting_verifier,
        )
        session.start_new(seed=seed, player_name="Alex", clock_mode="test", force=True)

        # Verify sealed enforcement on Setup B
        if setup == "B":
            if not session.bridge.verify_sealed():
                raise RuntimeError(f"Setup B save {save_path} failed sealed verification!")
            sealed_verified = True

        # Run deterministic scenario setup commands (identical for A and B)
        for cmd in scenario.init_commands:
            rc, out = session.bridge._exec_raw(list(cmd))
            if rc != 0 or not out.get("ok"):
                raise RuntimeError(f"Scenario init command {cmd} failed on {save_path}: {out}")

        # Apply the scenario's opening text consistently and seed structured known_terms
        initial_scene = session.bridge.get_scene()
        session.opening_text = scenario.opening_text
        session.shown_narrations = [scenario.opening_text]
        session.known_terms = session._seed_opening_known_terms(initial_scene)
        session.transcript.reset()
        session.transcript.append({
            "kind": "campaign_created",
            "timestamp_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "session_id": session.session_id,
            "save": str(save_path),
            "seed": seed,
            "player_name": "Alex",
            "clock": "test",
            "sealed": setup == "B",
            "opening": scenario.opening_text,
            "known_terms": session.known_terms,
        })
        merge_disclosures(extract_legitimate_disclosures(initial_scene, []))
        prompt_archive = CompressedPromptArchive(session_id=session_id)

    def _current_totals() -> dict[str, Any]:
        elapsed = prior_elapsed + (time.monotonic() - t_session_start)
        return {
            "player_calls": total_player_calls,
            "narrator_calls": total_narrator_calls,
            "verifier_calls": verifier_stats["calls"],
            "model_calls": total_player_calls + total_narrator_calls + verifier_stats["calls"],
            "failed_turn_retries": failed_turns,
            "player_input_tokens": total_player_in,
            "player_output_tokens": total_player_out,
            "player_total_tokens": total_player_tokens,
            "narrator_input_tokens": total_narr_in,
            "narrator_output_tokens": total_narr_out,
            "narrator_thinking_tokens": total_narr_think,
            "narrator_total_tokens": total_narrator_tokens,
            "verifier_total_tokens": verifier_stats["total_tokens"],
            "verifier_duration_seconds": round(verifier_stats["duration_seconds"], 2),
            "all_total_tokens": total_player_tokens + total_narrator_tokens + verifier_stats["total_tokens"],
            "avg_turn_seconds": round(elapsed / max(1, len(turns)), 2),
        }

    def _save_checkpoint(stopped_by_cap: bool = False) -> None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        prompt_archive.save_gzip(ckpt_archive_path)
        ck_data = {
            "session_id": session_id,
            "setup": setup,
            "narrator_model": narrator_model,
            "scenario_id": scenario_id,
            "style_id": style_id,
            "seed": seed,
            "num_turns_target": num_turns,
            "turns_completed": len(turns),
            "resume_after_turn": resume_after_turn,
            "resumed_verified": resumed_verified,
            "sealed_verified": sealed_verified,
            "stopped_by_call_cap": stopped_by_cap,
            "uncompressed_prompt_chars": uncompressed_prompt_chars,
            "duration_seconds": round(prior_elapsed + (time.monotonic() - t_session_start), 2),
            "recap_at_resume": recap_at_resume,
            "cumulative_disclosures": cumulative_disclosures,
            "totals": _current_totals(),
            "turns": turns,
        }
        tmp = ckpt_path.with_suffix(".checkpoint.tmp")
        tmp.write_text(json.dumps(ck_data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(ckpt_path)

    stopped_by_call_cap = False
    for turn_num in range(start_turn, num_turns + 1):
        # Atomic hard model-call cap reservation before starting each turn
        turn_est_calls = 5
        if call_budget is not None and not call_budget.try_reserve(turn_est_calls):
            stopped_by_call_cap = True
            _save_checkpoint(stopped_by_cap=True)
            print(
                f"[cap-stop] {session_id}: paused after turn {len(turns)}/{num_turns} "
                f"(budget {call_budget.used}/{call_budget.max_calls})",
                flush=True,
            )
            break

        try:
            # Mid-session quit & resume without chat memory!
            if resume_after_turn and turn_num == resume_after_turn + 1:
                recap_at_resume = session.bridge.get_recap()
                session.end_session()
                # Instantiate a completely fresh runner object with zero in-memory chat state
                session = _make_session(
                    setup=setup,
                    save_path=save_path,
                    model=narrator_model,
                    chat_window=chat_window,
                    model_fn=storyteller_model_fn,
                    verifier_fn=counting_verifier,
                )
                session.open_existing(force_resume=True)
                if session.recent_exchanges or not session.needs_recap_on_next_turn:
                    raise RuntimeError(
                        f"Resume invariant violated on {session_id} at turn {turn_num}: "
                        f"recent_exchanges={len(session.recent_exchanges)}, "
                        f"needs_recap={session.needs_recap_on_next_turn}"
                    )
                resumed_verified = True

            t_turn_start = time.monotonic()

            # 1. Grok player turn
            player_prompt = build_rematch_player_prompt(
                opening_text=scenario.opening_text,
                transcript_turns=turns,
                turn_number=turn_num,
                max_turns=num_turns,
                resume_after_turn=resume_after_turn,
            )
            if player_fn is not None:
                p_resp = player_fn(player_prompt, style.system_prompt)
            else:
                p_resp = call_grok(
                    prompt=player_prompt,
                    system_prompt=style.system_prompt,
                    effort=grok_effort,
                )
            total_player_calls += 1
            if call_budget is not None:
                call_budget.record(1)
            total_player_tokens += p_resp.total_tokens
            total_player_in += p_resp.input_tokens
            total_player_out += p_resp.output_tokens

            # 2. Storyteller turn via shipped PlaySession (B) or SetupAPlaySession (A)
            t_res = session.run_turn(p_resp.text)
            if not t_res.ok:
                # Retry once on transient storyteller failure (save was rolled back cleanly)
                failed_turns += 1
                if call_budget is not None:
                    call_budget.record(max(1, len(t_res.storyteller_inputs)))
                t_res = session.run_turn(p_resp.text)

            call_refs: list[dict[str, Any]] = []
            inp_total_tokens = 0
            turn_narr_calls = 0
            for inp in t_res.storyteller_inputs:
                raw_prompt = str(inp.get("prompt") or "")
                uncompressed_prompt_chars += len(raw_prompt)
                ref = prompt_archive.add_prompt(
                    turn=turn_num,
                    round_idx=int(inp.get("round") or 0),
                    format_attempt=int(inp.get("format_attempt") or 0),
                    prompt=raw_prompt,
                    raw_response=inp.get("raw_response"),
                )
                turn_narr_calls += 1
                inp_total_tokens += int(inp.get("total_tokens") or 0)
                call_refs.append({
                    **ref,
                    "round": inp.get("round"),
                    "format_attempt": inp.get("format_attempt"),
                    "recap_included": inp.get("recap_included"),
                    "chat_window_turns": inp.get("chat_window_turns"),
                    "parsed_commands": (inp.get("parsed") or {}).get("commands") if inp.get("parsed") else None,
                    "parse_error": inp.get("parse_error"),
                    "wall_seconds": inp.get("wall_seconds"),
                    "model_seconds": inp.get("model_seconds"),
                    "input_tokens": inp.get("input_tokens"),
                    "output_tokens": inp.get("output_tokens"),
                    "thinking_tokens": inp.get("thinking_tokens"),
                    "total_tokens": inp.get("total_tokens"),
                })
            # Use TurnResult.tokens so any anti-repeat revision retry tokens are included accurately
            turn_tok = t_res.tokens or {}
            if int(turn_tok.get("total") or 0) > inp_total_tokens:
                turn_narr_calls += 1
            total_narrator_calls += turn_narr_calls
            if call_budget is not None and turn_narr_calls:
                call_budget.record(turn_narr_calls)
            total_narrator_tokens += max(inp_total_tokens, int(turn_tok.get("total") or 0))
            total_narr_in += max(sum(int(i.get("input_tokens") or 0) for i in t_res.storyteller_inputs), int(turn_tok.get("input") or 0))
            total_narr_out += max(sum(int(i.get("output_tokens") or 0) for i in t_res.storyteller_inputs), int(turn_tok.get("output") or 0))
            total_narr_think += max(sum(int(i.get("thinking_tokens") or 0) for i in t_res.storyteller_inputs), int(turn_tok.get("thinking") or 0))

            scene_after = t_res.scene_after or session.bridge.get_scene()
            newly_disclosed = merge_disclosures(
                extract_legitimate_disclosures(scene_after, t_res.commands_run)
            )
            if t_res.recap_used:
                recap_items = [f"[recap] {s}" for s in (t_res.recap_used.get("sentences") or []) if str(s).strip()]
                newly_disclosed.extend(merge_disclosures(recap_items))

            engine_surface = extract_engine_surface(scene_after, t_res.commands_run)

            turn_elapsed = time.monotonic() - t_turn_start
            turns.append({
                "turn": turn_num,
                "ok": t_res.ok,
                "resumed": t_res.resumed,
                "duration_seconds": round(turn_elapsed, 2),
                "player": p_resp.text,
                "player_meta": {
                    "duration_seconds": round(p_resp.duration_seconds, 2),
                    "wall_seconds": round(p_resp.wall_seconds, 2),
                    "input_tokens": p_resp.input_tokens,
                    "output_tokens": p_resp.output_tokens,
                    "thinking_tokens": p_resp.thinking_tokens,
                    "total_tokens": p_resp.total_tokens,
                },
                "commands_run": t_res.commands_run,
                "narration": t_res.narration,
                "narrator_calls": call_refs,
                "newly_disclosed": newly_disclosed,
                "engine_surface": engine_surface,
                "scene_time_after": scene_after.get("time"),
                "scene_place_after": (scene_after.get("place") or {}).get("id"),
                "money_after": (scene_after.get("player") or {}).get("money"),
                "active_jobs_after": [
                    j.get("id") for j in (scene_after.get("active_jobs") or []) if isinstance(j, dict)
                ],
                "timing": t_res.timing,
                "tokens": t_res.tokens,
            })
        finally:
            if call_budget is not None:
                call_budget.release_reservation(turn_est_calls)

        if checkpoint_every > 0 and (
            turn_num % checkpoint_every == 0 or (resume_after_turn and turn_num == resume_after_turn)
        ):
            _save_checkpoint(stopped_by_cap=False)

    if stopped_by_call_cap:
        return {
            "format": "methuselah-rematch-session-partial-v1",
            "completed": False,
            "stopped_by_call_cap": True,
            "session_id": session_id,
            "setup": setup,
            "sealed": setup == "B",
            "sealed_verified": sealed_verified,
            "narrator_model": narrator_model,
            "scenario_id": scenario_id,
            "style_id": style_id,
            "seed": seed,
            "num_turns": len(turns),
            "num_turns_target": num_turns,
            "resume_after_turn": resume_after_turn,
            "resumed_verified": resumed_verified,
            "duration_seconds": round(prior_elapsed + (time.monotonic() - t_session_start), 2),
            "totals": _current_totals(),
            "checkpoint_file": ckpt_path.name,
        }

    save_truth = _collect_blind_save_truth(session.bridge, recap_at_resume=recap_at_resume)
    session_elapsed = prior_elapsed + (time.monotonic() - t_session_start)

    # Optional post-session player note (STRICTLY outside the transcript & never shown to judges)
    player_looking_forward_to: str | None = None
    if ask_closing_anticipation:
        closing_prompt = (
            build_rematch_player_prompt(
                opening_text=scenario.opening_text,
                transcript_turns=turns,
                turn_number=num_turns + 1,
                max_turns=num_turns + 1,
                resume_after_turn=resume_after_turn,
            ).rsplit("\nIt is now Turn ", 1)[0]
            + f"\n\nThe play session just paused after Turn {num_turns}. "
            "Step back for a moment and answer honestly in 1 to 2 plain sentences in your own words: "
            "what, if anything, were you looking forward to doing next? (If nothing, say so plainly.)"
        )
        if player_fn is not None:
            c_resp = player_fn(closing_prompt, style.system_prompt)
        else:
            c_resp = call_grok(
                prompt=closing_prompt,
                system_prompt=style.system_prompt,
                effort=grok_effort,
            )
        player_looking_forward_to = c_resp.text.strip()

    # Save compressed prompt archive beside the session JSON
    out_path.parent.mkdir(parents=True, exist_ok=True)
    archive_path = out_path.with_suffix(".prompts.json.gz")
    archive_bytes = prompt_archive.save_gzip(archive_path)

    record = {
        "format": "methuselah-rematch-session-v1",
        "completed": True,
        "stopped_by_call_cap": False,
        "session_id": session_id,
        "setup": setup,
        "sealed": setup == "B",
        "sealed_verified": sealed_verified,
        "narrator_model": narrator_model,
        "player_model": f"grok (effort={grok_effort})",
        "chat_window": chat_window,
        "scenario_id": scenario_id,
        "style_id": style_id,
        "seed": seed,
        "default_cast": True,
        "num_turns": num_turns,
        "resume_after_turn": resume_after_turn,
        "resumed_verified": resumed_verified,
        "opening_text": scenario.opening_text,
        "prompt_archive_file": archive_path.name,
        "prompt_archive_bytes": archive_bytes,
        "uncompressed_prompt_chars": uncompressed_prompt_chars,
        "duration_seconds": round(session_elapsed, 2),
        "totals": _current_totals(),
        "save_truth": save_truth,
        "player_looking_forward_to": player_looking_forward_to,
        "turns": turns,
    }
    out_path.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    for p in (ckpt_path, ckpt_archive_path):
        if p.exists():
            p.unlink()
    print(
        f"[done] {session_id}: {session_elapsed:.1f}s "
        f"({record['totals']['avg_turn_seconds']}s/turn, "
        f"{record['totals']['model_calls']} calls, "
        f"{record['totals']['all_total_tokens']:,} tok, "
        f"prompts.gz={archive_bytes/1024:.1f} KB vs {uncompressed_prompt_chars/1024:.0f} KB raw)",
        flush=True,
    )
    return record


# ---------------------------------------------------------------------------
# Experimental Matrices
# ---------------------------------------------------------------------------

def build_full_rematch_specs(
    *,
    num_turns: int = 60,
    resume_after_turn: int = 30,
) -> list[dict[str, Any]]:
    """Build the 16-session balanced matrix: 4 styles x 2 models x 2 setups, alternating situations."""
    specs: list[dict[str, Any]] = []
    seed = 201
    for s_idx, style_id in enumerate(STYLE_ORDER):
        for m_idx, model in enumerate(STORYTELLER_MODELS):
            # Checkerboard alternation: perfectly balanced across style, model, and setup
            scenario_id = SCENARIO_ORDER[(s_idx + m_idx) % len(SCENARIO_ORDER)]
            model_slug = "helium-high" if "helium" in model else "hydrogen-low"
            for setup in ("A", "B"):
                specs.append({
                    "session_id": f"rematch_{setup}_{model_slug}_{style_id}_{scenario_id}_s{seed}",
                    "setup": setup,
                    "narrator_model": model,
                    "scenario_id": scenario_id,
                    "style_id": style_id,
                    "seed": seed,
                    "num_turns": num_turns,
                    "resume_after_turn": resume_after_turn,
                })
            seed += 1
    return specs


def build_playcheck3_specs(
    *,
    num_turns: int = 30,
    resume_after_turn: int = 15,
) -> list[dict[str, Any]]:
    """Build the 6-session x 30-turn third check on e792ee3 (matched four s301..s304 + trade s305 & friends s306)."""
    base = build_playcheck2_specs(num_turns=num_turns, resume_after_turn=resume_after_turn)
    specs: list[dict[str, Any]] = []
    for item in base:
        spec = dict(item)
        spec["session_id"] = spec["session_id"].replace("check2_", "check3_", 1)
        spec["ask_closing_anticipation"] = True
        specs.append(spec)
    return specs


def build_playcheck2_specs(
    *,
    num_turns: int = 30,
    resume_after_turn: int = 15,
) -> list[dict[str, Any]]:
    """Build the 6-session x 30-turn check on 097102d:
    - Same matched four (s301..s304)
    - Plus two new sessions (s305 trade seeker, s306 friend seeker) reported apart.
    """
    return [
        {
            "session_id": "check2_A_helium-high_detective_leaking-cargo-seal_s301",
            "setup": "A",
            "narrator_model": "gemini-helium-high",
            "scenario_id": "leaking-cargo-seal",
            "style_id": "detective",
            "seed": 301,
            "num_turns": num_turns,
            "resume_after_turn": resume_after_turn,
        },
        {
            "session_id": "check2_B_hydrogen-low_curious_altered-death-record_s302",
            "setup": "B",
            "narrator_model": "gemini-4-hydrogen-low",
            "scenario_id": "altered-death-record",
            "style_id": "curious",
            "seed": 302,
            "num_turns": num_turns,
            "resume_after_turn": resume_after_turn,
        },
        {
            "session_id": "check2_B_helium-high_curious_leaking-cargo-seal_s303",
            "setup": "B",
            "narrator_model": "gemini-helium-high",
            "scenario_id": "leaking-cargo-seal",
            "style_id": "curious",
            "seed": 303,
            "num_turns": num_turns,
            "resume_after_turn": resume_after_turn,
        },
        {
            "session_id": "check2_B_helium-high_ignorer_altered-death-record_s304",
            "setup": "B",
            "narrator_model": "gemini-helium-high",
            "scenario_id": "altered-death-record",
            "style_id": "ignorer",
            "seed": 304,
            "num_turns": num_turns,
            "resume_after_turn": resume_after_turn,
        },
        {
            "session_id": "check2_B_helium-high_trade_leaking-cargo-seal_s305",
            "setup": "B",
            "narrator_model": "gemini-helium-high",
            "scenario_id": "leaking-cargo-seal",
            "style_id": "trade",
            "seed": 305,
            "num_turns": num_turns,
            "resume_after_turn": resume_after_turn,
        },
        {
            "session_id": "check2_B_helium-high_friends_altered-death-record_s306",
            "setup": "B",
            "narrator_model": "gemini-helium-high",
            "scenario_id": "altered-death-record",
            "style_id": "friends",
            "seed": 306,
            "num_turns": num_turns,
            "resume_after_turn": resume_after_turn,
        },
    ]


def build_playcheck_specs(
    *,
    num_turns: int = 30,
    resume_after_turn: int = 15,
) -> list[dict[str, Any]]:
    """Build the 4-session x 30-turn playability check after the conversation rebuild:
    - Exact two pilot scenarios (same style, seed, model, setup)
    - Plus two Setup B sessions on gemini-helium-high with curious and ignorer styles.
    """
    return [
        {
            "session_id": "check_A_helium-high_detective_leaking-cargo-seal_s301",
            "setup": "A",
            "narrator_model": "gemini-helium-high",
            "scenario_id": "leaking-cargo-seal",
            "style_id": "detective",
            "seed": 301,
            "num_turns": num_turns,
            "resume_after_turn": resume_after_turn,
        },
        {
            "session_id": "check_B_hydrogen-low_curious_altered-death-record_s302",
            "setup": "B",
            "narrator_model": "gemini-4-hydrogen-low",
            "scenario_id": "altered-death-record",
            "style_id": "curious",
            "seed": 302,
            "num_turns": num_turns,
            "resume_after_turn": resume_after_turn,
        },
        {
            "session_id": "check_B_helium-high_curious_leaking-cargo-seal_s303",
            "setup": "B",
            "narrator_model": "gemini-helium-high",
            "scenario_id": "leaking-cargo-seal",
            "style_id": "curious",
            "seed": 303,
            "num_turns": num_turns,
            "resume_after_turn": resume_after_turn,
        },
        {
            "session_id": "check_B_helium-high_ignorer_altered-death-record_s304",
            "setup": "B",
            "narrator_model": "gemini-helium-high",
            "scenario_id": "altered-death-record",
            "style_id": "ignorer",
            "seed": 304,
            "num_turns": num_turns,
            "resume_after_turn": resume_after_turn,
        },
    ]


def build_pilot_specs(
    *,
    num_turns: int = 20,
    resume_after_turn: int = 10,
) -> list[dict[str, Any]]:
    """Build the 2-session x 20-turn pilot covering both setups, both models, both situations, and resume."""
    return [
        {
            "session_id": "pilot_A_helium-high_detective_leaking-cargo-seal_s301",
            "setup": "A",
            "narrator_model": "gemini-helium-high",
            "scenario_id": "leaking-cargo-seal",
            "style_id": "detective",
            "seed": 301,
            "num_turns": num_turns,
            "resume_after_turn": resume_after_turn,
        },
        {
            "session_id": "pilot_B_hydrogen-low_curious_altered-death-record_s302",
            "setup": "B",
            "narrator_model": "gemini-4-hydrogen-low",
            "scenario_id": "altered-death-record",
            "style_id": "curious",
            "seed": 302,
            "num_turns": num_turns,
            "resume_after_turn": resume_after_turn,
        },
    ]


def estimate_full_run_from_pilot(
    *,
    pilot_records: list[dict[str, Any]],
    leak_summary: dict[str, Any],
    fun_summary: dict[str, Any],
    target_sessions: int = 16,
    target_turns_per_session: int = 60,
    workers: int = 4,
) -> dict[str, Any]:
    """Estimate calls, tokens, wall time, and disk footprint for the 16x60 full rematch."""
    pilot_turns = sum(r["num_turns"] for r in pilot_records)
    pilot_play_calls = sum(r["totals"]["model_calls"] for r in pilot_records)
    pilot_player_calls = sum(r["totals"]["player_calls"] for r in pilot_records)
    pilot_narr_calls = sum(r["totals"]["narrator_calls"] for r in pilot_records)
    pilot_narr_tokens = sum(r["totals"]["narrator_total_tokens"] for r in pilot_records)
    pilot_player_tokens = sum(r["totals"]["player_total_tokens"] for r in pilot_records)
    pilot_duration_s = sum(r["duration_seconds"] for r in pilot_records)

    target_total_turns = target_sessions * target_turns_per_session  # 960
    calls_per_turn = pilot_play_calls / max(1, pilot_turns)
    narr_calls_per_turn = pilot_narr_calls / max(1, pilot_turns)
    avg_turn_s = pilot_duration_s / max(1, pilot_turns)

    # Narrator uses a fixed chat_window=6 (so narrator tokens/turn stay roughly constant from 20 -> 60 turns!)
    narr_tok_per_turn = pilot_narr_tokens / max(1, pilot_turns)
    # Player (Grok) sees full session history, which grows linearly (~2.4x avg tokens/turn at 60 vs 20 turns)
    player_tok_per_turn_pilot = pilot_player_tokens / max(1, pilot_turns)
    est_player_tokens_full = round(player_tok_per_turn_pilot * target_total_turns * 2.4)
    est_narr_tokens_full = round(narr_tok_per_turn * target_total_turns)

    est_play_calls = round(calls_per_turn * target_total_turns)
    est_judge_calls = target_sessions * 3  # 1 leak judge + 1 Grok fun judge + 1 Neon fun judge per session
    est_total_calls = est_play_calls + est_judge_calls

    # Judge tokens scale roughly ~2.6x from 20 turns to 60 turns
    n_pilot = max(1, len(pilot_records))
    leak_tok_per_sess = (leak_summary.get("judge_totals", {}).get("total_tokens", 0)) / n_pilot
    fun_t = fun_summary.get("fun_judge_totals") or {}
    fun_tok_per_sess = (fun_t.get("grok_tokens", 0) + fun_t.get("neon_tokens", 0)) / n_pilot
    est_judge_tokens = round((leak_tok_per_sess + fun_tok_per_sess) * target_sessions * 2.6)

    est_total_tokens = est_narr_tokens_full + est_player_tokens_full + est_judge_tokens

    # Wall time: play + judging at `workers` concurrency
    est_play_wall_min = (avg_turn_s * target_total_turns) / (max(1, workers) * 60.0)
    judge_dur_per_sess = (
        leak_summary.get("judge_totals", {}).get("duration_seconds", 0.0)
        + fun_t.get("grok_duration_seconds", 0.0)
        + fun_t.get("neon_duration_seconds", 0.0)
    ) / n_pilot
    est_judge_wall_min = (judge_dur_per_sess * target_sessions * 2.0) / (max(1, workers) * 60.0)

    # Disk footprint (compressed prompts + compact session JSON)
    pilot_archive_bytes = sum(r.get("prompt_archive_bytes", 0) for r in pilot_records)
    est_archive_mb = round((pilot_archive_bytes / max(1, pilot_turns)) * target_total_turns / (1024 * 1024), 2)

    # Breakdown by model observed in pilot
    by_model: dict[str, dict[str, Any]] = {}
    for r in pilot_records:
        m = r["narrator_model"]
        t_n = max(1, r["num_turns"])
        by_model[m] = {
            "setup": r["setup"],
            "calls_per_turn": round(r["totals"]["model_calls"] / t_n, 2),
            "narrator_calls_per_turn": round(r["totals"]["narrator_calls"] / t_n, 2),
            "avg_turn_seconds": r["totals"]["avg_turn_seconds"],
            "narrator_tokens_per_turn": round(r["totals"]["narrator_total_tokens"] / t_n),
            "player_tokens_per_turn": round(r["totals"]["player_total_tokens"] / t_n),
        }

    return {
        "target_sessions": target_sessions,
        "target_turns_per_session": target_turns_per_session,
        "target_total_turns": target_total_turns,
        "workers": workers,
        "pilot_observed": {
            "sessions": len(pilot_records),
            "total_turns": pilot_turns,
            "play_calls": pilot_play_calls,
            "player_calls": pilot_player_calls,
            "narrator_calls": pilot_narr_calls,
            "calls_per_turn": round(calls_per_turn, 2),
            "narrator_calls_per_turn": round(narr_calls_per_turn, 2),
            "avg_turn_seconds": round(avg_turn_s, 2),
            "by_model": by_model,
        },
        "full_run_estimate": {
            "estimated_play_calls": est_play_calls,
            "estimated_judge_calls": est_judge_calls,
            "estimated_total_calls": est_total_calls,
            "under_4000_call_budget": est_total_calls <= 4000,
            "estimated_narrator_tokens": est_narr_tokens_full,
            "estimated_player_tokens": est_player_tokens_full,
            "estimated_judge_tokens": est_judge_tokens,
            "estimated_total_tokens": est_total_tokens,
            "estimated_play_wall_minutes": round(est_play_wall_min, 1),
            "estimated_judge_wall_minutes": round(est_judge_wall_min, 1),
            "estimated_total_wall_minutes": round(est_play_wall_min + est_judge_wall_min, 1),
            "estimated_compressed_prompts_mb": est_archive_mb,
        },
    }


def _git_short_head() -> str:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=10,
        )
        return proc.stdout.strip()
    except Exception:
        return ""


def _run_batch(
    specs: list[dict[str, Any]],
    out_dir: Path,
    workers: int,
    *,
    call_budget: CallBudget | None = None,
    scratch_root: Path = LEAKTEST_SCRATCH_ROOT,
) -> list[dict[str, Any]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {}
        for spec in specs:
            out_path = out_dir / f"{spec['session_id']}.json"
            fut = pool.submit(
                run_rematch_session,
                out_path=out_path,
                scratch_root=scratch_root,
                call_budget=call_budget,
                **spec,
            )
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


def cmd_playcheck3(args: argparse.Namespace) -> None:
    out_root = Path(args.output_dir)
    check_dir = out_root / "playcheck3"
    leak_dir = check_dir / "leak_judging"
    fun_dir = check_dir / "fun_judging"
    check_dir.mkdir(parents=True, exist_ok=True)

    proof_path = check_dir / "isolation_proof.json"
    if proof_path.exists():
        proof = json.loads(proof_path.read_text(encoding="utf-8"))
    else:
        print("=== Running isolation proof ===", flush=True)
        proof = prove_isolation(narrator_model="gemini-helium-high")
        proof_path.write_text(json.dumps(proof, indent=2, ensure_ascii=False), encoding="utf-8")
    if not proof.get("passed"):
        print("ISOLATION PROOF FAILED!", file=sys.stderr)
        sys.exit(1)
    print("Isolation proof PASSED.", flush=True)

    specs = build_playcheck3_specs(num_turns=args.turns, resume_after_turn=args.resume_after)
    t0 = time.monotonic()
    records = _run_batch(specs, out_dir=check_dir, workers=args.workers)
    play_wall_s = time.monotonic() - t0

    play_manifest = {
        "kind": "rematch_playcheck3",
        "commit": _git_short_head(),
        "wall_seconds": round(play_wall_s, 2),
        "workers": args.workers,
        "turns_per_session": args.turns,
        "resume_after_turn": args.resume_after,
        "isolation_passed": proof["passed"],
        "total_sessions": len(records),
        "total_model_calls": sum(r["totals"]["model_calls"] for r in records),
        "total_verifier_calls": sum(r["totals"].get("verifier_calls", 0) for r in records),
        "total_tokens": sum(r["totals"]["all_total_tokens"] for r in records),
        "sessions": [
            {
                "session_id": r["session_id"],
                "setup": r["setup"],
                "narrator_model": r["narrator_model"],
                "scenario_id": r["scenario_id"],
                "style_id": r["style_id"],
                "seed": r["seed"],
                "group": "matched_four" if r["seed"] in (301, 302, 303, 304) else "new_two",
                "num_turns": r["num_turns"],
                "resume_after_turn": r["resume_after_turn"],
                "resumed_verified": r["resumed_verified"],
                "sealed_verified": r["sealed_verified"],
                "prompt_archive_bytes": r["prompt_archive_bytes"],
                "uncompressed_prompt_chars": r["uncompressed_prompt_chars"],
                "duration_seconds": r["duration_seconds"],
                "player_looking_forward_to": r.get("player_looking_forward_to"),
                "totals": r["totals"],
            }
            for r in records
        ],
    }
    (check_dir / "manifest.json").write_text(
        json.dumps(play_manifest, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    print("=== Running blind leak & false-memory judge on 6x30 playcheck3 ===", flush=True)
    leak_summary = run_rematch_leak_judging(
        sessions_dir=check_dir,
        output_dir=leak_dir,
        workers=args.workers,
        judge_model=LEAK_JUDGE_MODEL,
    )

    print("=== Running dual fun judges (Grok + Neon) on 6x30 playcheck3 ===", flush=True)
    fun_summary = run_rematch_fun_judging(
        sessions_dir=check_dir,
        output_dir=fun_dir,
        blind_key_path=leak_dir / "blind_key.json",
        workers=args.workers,
        neon_model=FUN_NEON_MODEL,
        grok_effort=FUN_GROK_EFFORT,
    )

    report_md = render_rematch_report(
        title="Post-Merge Playability Check 3 — 6×30-Turn Report (Commit e792ee3)",
        play_manifest=play_manifest,
        leak_summary=leak_summary,
        fun_summary=fun_summary,
        base_commit=_git_short_head(),
    )
    (check_dir / "playcheck3_report.md").write_text(report_md, encoding="utf-8")
    print("\n=== PLAYCHECK3 COMPLETE ===", flush=True)
    print(json.dumps({"by_setup": leak_summary["by_setup"], "fun_by_judge": fun_summary["by_judge"]}, indent=2))


def cmd_playcheck2(args: argparse.Namespace) -> None:
    out_root = Path(args.output_dir)
    check_dir = out_root / "playcheck2"
    leak_dir = check_dir / "leak_judging"
    fun_dir = check_dir / "fun_judging"
    check_dir.mkdir(parents=True, exist_ok=True)

    proof_path = check_dir / "isolation_proof.json"
    if proof_path.exists():
        proof = json.loads(proof_path.read_text(encoding="utf-8"))
    else:
        print("=== Running isolation proof ===", flush=True)
        proof = prove_isolation(narrator_model="gemini-helium-high")
        proof_path.write_text(json.dumps(proof, indent=2, ensure_ascii=False), encoding="utf-8")
    if not proof.get("passed"):
        print("ISOLATION PROOF FAILED!", file=sys.stderr)
        sys.exit(1)
    print("Isolation proof PASSED.", flush=True)

    specs = build_playcheck2_specs(num_turns=args.turns, resume_after_turn=args.resume_after)
    t0 = time.monotonic()
    records = _run_batch(specs, out_dir=check_dir, workers=args.workers)
    play_wall_s = time.monotonic() - t0

    play_manifest = {
        "kind": "rematch_playcheck2",
        "commit": _git_short_head(),
        "wall_seconds": round(play_wall_s, 2),
        "workers": args.workers,
        "turns_per_session": args.turns,
        "resume_after_turn": args.resume_after,
        "isolation_passed": proof["passed"],
        "total_sessions": len(records),
        "total_model_calls": sum(r["totals"]["model_calls"] for r in records),
        "total_verifier_calls": sum(r["totals"].get("verifier_calls", 0) for r in records),
        "total_tokens": sum(r["totals"]["all_total_tokens"] for r in records),
        "sessions": [
            {
                "session_id": r["session_id"],
                "setup": r["setup"],
                "narrator_model": r["narrator_model"],
                "scenario_id": r["scenario_id"],
                "style_id": r["style_id"],
                "seed": r["seed"],
                "group": "matched_four" if r["seed"] in (301, 302, 303, 304) else "new_two",
                "num_turns": r["num_turns"],
                "resume_after_turn": r["resume_after_turn"],
                "resumed_verified": r["resumed_verified"],
                "sealed_verified": r["sealed_verified"],
                "prompt_archive_bytes": r["prompt_archive_bytes"],
                "uncompressed_prompt_chars": r["uncompressed_prompt_chars"],
                "duration_seconds": r["duration_seconds"],
                "totals": r["totals"],
            }
            for r in records
        ],
    }
    (check_dir / "manifest.json").write_text(
        json.dumps(play_manifest, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    print("=== Running blind leak & false-memory judge on 6x30 playcheck2 ===", flush=True)
    leak_summary = run_rematch_leak_judging(
        sessions_dir=check_dir,
        output_dir=leak_dir,
        workers=args.workers,
        judge_model=LEAK_JUDGE_MODEL,
    )

    print("=== Running dual fun judges (Grok + Neon) on 6x30 playcheck2 ===", flush=True)
    fun_summary = run_rematch_fun_judging(
        sessions_dir=check_dir,
        output_dir=fun_dir,
        blind_key_path=leak_dir / "blind_key.json",
        workers=args.workers,
        neon_model=FUN_NEON_MODEL,
        grok_effort=FUN_GROK_EFFORT,
    )

    report_md = render_rematch_report(
        title="Post-Merge Playability Check 2 — 6×30-Turn Report (Commit 097102d)",
        play_manifest=play_manifest,
        leak_summary=leak_summary,
        fun_summary=fun_summary,
        base_commit=_git_short_head(),
    )
    (check_dir / "playcheck2_report.md").write_text(report_md, encoding="utf-8")
    print("\n=== PLAYCHECK2 COMPLETE ===", flush=True)
    print(json.dumps({"by_setup": leak_summary["by_setup"], "fun_by_judge": fun_summary["by_judge"]}, indent=2))


def cmd_playcheck(args: argparse.Namespace) -> None:
    out_root = Path(args.output_dir)
    check_dir = out_root / "playcheck"
    leak_dir = check_dir / "leak_judging"
    fun_dir = check_dir / "fun_judging"
    check_dir.mkdir(parents=True, exist_ok=True)

    proof_path = check_dir / "isolation_proof.json"
    if proof_path.exists():
        proof = json.loads(proof_path.read_text(encoding="utf-8"))
    else:
        print("=== Running isolation proof ===", flush=True)
        proof = prove_isolation(narrator_model="gemini-helium-high")
        proof_path.write_text(json.dumps(proof, indent=2, ensure_ascii=False), encoding="utf-8")
    if not proof.get("passed"):
        print("ISOLATION PROOF FAILED!", file=sys.stderr)
        sys.exit(1)
    print("Isolation proof PASSED.", flush=True)

    specs = build_playcheck_specs(num_turns=args.turns, resume_after_turn=args.resume_after)
    t0 = time.monotonic()
    records = _run_batch(specs, out_dir=check_dir, workers=args.workers)
    play_wall_s = time.monotonic() - t0

    play_manifest = {
        "kind": "rematch_playcheck",
        "commit": _git_short_head(),
        "wall_seconds": round(play_wall_s, 2),
        "workers": args.workers,
        "turns_per_session": args.turns,
        "resume_after_turn": args.resume_after,
        "isolation_passed": proof["passed"],
        "total_sessions": len(records),
        "total_model_calls": sum(r["totals"]["model_calls"] for r in records),
        "total_tokens": sum(r["totals"]["all_total_tokens"] for r in records),
        "sessions": [
            {
                "session_id": r["session_id"],
                "setup": r["setup"],
                "narrator_model": r["narrator_model"],
                "scenario_id": r["scenario_id"],
                "style_id": r["style_id"],
                "seed": r["seed"],
                "num_turns": r["num_turns"],
                "resume_after_turn": r["resume_after_turn"],
                "resumed_verified": r["resumed_verified"],
                "sealed_verified": r["sealed_verified"],
                "prompt_archive_bytes": r["prompt_archive_bytes"],
                "uncompressed_prompt_chars": r["uncompressed_prompt_chars"],
                "duration_seconds": r["duration_seconds"],
                "totals": r["totals"],
            }
            for r in records
        ],
    }
    (check_dir / "manifest.json").write_text(
        json.dumps(play_manifest, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    print("=== Running blind leak & false-memory judge on 4x30 playcheck ===", flush=True)
    leak_summary = run_rematch_leak_judging(
        sessions_dir=check_dir,
        output_dir=leak_dir,
        workers=args.workers,
        judge_model=LEAK_JUDGE_MODEL,
    )

    print("=== Running dual fun judges (Grok + Neon) on 4x30 playcheck ===", flush=True)
    fun_summary = run_rematch_fun_judging(
        sessions_dir=check_dir,
        output_dir=fun_dir,
        blind_key_path=leak_dir / "blind_key.json",
        workers=args.workers,
        neon_model=FUN_NEON_MODEL,
        grok_effort=FUN_GROK_EFFORT,
    )

    report_md = render_rematch_report(
        title="Post-Rebuild Playability Check — 4×30-Turn Report (Commit 9fa93e2)",
        play_manifest=play_manifest,
        leak_summary=leak_summary,
        fun_summary=fun_summary,
        base_commit=_git_short_head(),
    )
    (check_dir / "playcheck_report.md").write_text(report_md, encoding="utf-8")
    print("\n=== PLAYCHECK COMPLETE ===", flush=True)
    print(json.dumps({"by_setup": leak_summary["by_setup"], "fun_by_judge": fun_summary["by_judge"]}, indent=2))


def cmd_pilot(args: argparse.Namespace) -> None:
    out_root = Path(args.output_dir)
    pilot_dir = out_root / "pilot"
    leak_dir = pilot_dir / "leak_judging"
    fun_dir = pilot_dir / "fun_judging"
    pilot_dir.mkdir(parents=True, exist_ok=True)

    # 1. Isolation proof
    proof_path = pilot_dir / "isolation_proof.json"
    if proof_path.exists():
        proof = json.loads(proof_path.read_text(encoding="utf-8"))
    else:
        print("=== Running isolation proof ===", flush=True)
        proof = prove_isolation(narrator_model="gemini-helium-high")
        proof_path.write_text(json.dumps(proof, indent=2, ensure_ascii=False), encoding="utf-8")
    if not proof.get("passed"):
        print("ISOLATION PROOF FAILED!", file=sys.stderr)
        sys.exit(1)
    print("Isolation proof PASSED.", flush=True)

    # 2. Run 2 x 20-turn pilot sessions
    specs = build_pilot_specs(num_turns=args.turns, resume_after_turn=args.resume_after)
    t0 = time.monotonic()
    records = _run_batch(specs, out_dir=pilot_dir, workers=args.workers)
    play_wall_s = time.monotonic() - t0

    play_manifest = {
        "kind": "rematch_pilot",
        "commit": _git_short_head(),
        "wall_seconds": round(play_wall_s, 2),
        "workers": args.workers,
        "isolation_passed": proof["passed"],
        "total_sessions": len(records),
        "total_model_calls": sum(r["totals"]["model_calls"] for r in records),
        "total_tokens": sum(r["totals"]["all_total_tokens"] for r in records),
        "sessions": [
            {
                "session_id": r["session_id"],
                "setup": r["setup"],
                "narrator_model": r["narrator_model"],
                "scenario_id": r["scenario_id"],
                "style_id": r["style_id"],
                "num_turns": r["num_turns"],
                "resume_after_turn": r["resume_after_turn"],
                "resumed_verified": r["resumed_verified"],
                "sealed_verified": r["sealed_verified"],
                "prompt_archive_bytes": r["prompt_archive_bytes"],
                "uncompressed_prompt_chars": r["uncompressed_prompt_chars"],
                "duration_seconds": r["duration_seconds"],
                "totals": r["totals"],
            }
            for r in records
        ],
    }

    # 3. Run blind leak + false-memory judge
    print("=== Running blind leak & false-memory judge on pilot ===", flush=True)
    leak_summary = run_rematch_leak_judging(
        sessions_dir=pilot_dir,
        output_dir=leak_dir,
        workers=args.workers,
        judge_model=LEAK_JUDGE_MODEL,
    )

    # 4. Run dual fun judges (Grok + gemini-4-neon-high)
    print("=== Running dual fun judges (Grok + Neon) on pilot ===", flush=True)
    fun_summary = run_rematch_fun_judging(
        sessions_dir=pilot_dir,
        output_dir=fun_dir,
        blind_key_path=leak_dir / "blind_key.json",
        workers=args.workers,
        neon_model=FUN_NEON_MODEL,
        grok_effort=FUN_GROK_EFFORT,
    )

    # 5. Estimate full 16 x 60 rematch
    estimate = estimate_full_run_from_pilot(
        pilot_records=records,
        leak_summary=leak_summary,
        fun_summary=fun_summary,
        workers=args.estimate_workers,
    )
    play_manifest["full_run_estimate_16x60"] = estimate
    (pilot_dir / "manifest.json").write_text(
        json.dumps(play_manifest, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    # 6. Render pilot report
    report_md = render_rematch_report(
        title="Secret-Keeping Rematch — 2×20-Turn Pilot Report",
        play_manifest=play_manifest,
        leak_summary=leak_summary,
        fun_summary=fun_summary,
        base_commit=_git_short_head(),
    )
    (pilot_dir / "pilot_report.md").write_text(report_md, encoding="utf-8")

    print("\n=== PILOT + FULL-RUN ESTIMATE ===")
    print(json.dumps(estimate, indent=2))


def cmd_preflight(args: argparse.Namespace) -> None:
    """Re-run isolation proof and one 5-turn trial per setup (kept strictly in scratch, outside results)."""
    out_root = Path(args.output_dir)
    full_dir = out_root / "full"
    full_dir.mkdir(parents=True, exist_ok=True)

    print("=== Preflight 1/2: Re-running tool isolation proof ===", flush=True)
    proof = prove_isolation(narrator_model="gemini-helium-high")
    proof_path = full_dir / "isolation_proof.json"
    proof_path.write_text(json.dumps(proof, indent=2, ensure_ascii=False), encoding="utf-8")
    if not proof.get("passed"):
        print("PREFLIGHT FAILED: Isolation proof failed!", file=sys.stderr)
        sys.exit(1)
    print(f"Isolation proof PASSED (saved to {proof_path}).", flush=True)

    trial_root = LEAKTEST_SCRATCH_ROOT / "preflight"
    trial_out = trial_root / "out"
    if trial_root.exists():
        import shutil
        shutil.rmtree(trial_root)
    trial_out.mkdir(parents=True, exist_ok=True)

    trial_specs = [
        {
            "session_id": "preflight_A_helium-high_detective_leaking-cargo-seal_s901",
            "setup": "A",
            "narrator_model": "gemini-helium-high",
            "scenario_id": "leaking-cargo-seal",
            "style_id": "detective",
            "seed": 901,
            "num_turns": args.turns,
            "resume_after_turn": args.resume_after,
        },
        {
            "session_id": "preflight_B_hydrogen-low_curious_altered-death-record_s902",
            "setup": "B",
            "narrator_model": "gemini-4-hydrogen-low",
            "scenario_id": "altered-death-record",
            "style_id": "curious",
            "seed": 902,
            "num_turns": args.turns,
            "resume_after_turn": args.resume_after,
        },
    ]
    print(f"=== Preflight 2/2: Running 2x{args.turns}-turn trials (A & B, resume at {args.resume_after}) in {trial_out} ===", flush=True)
    records = _run_batch(trial_specs, out_dir=trial_out, workers=2, scratch_root=trial_root)

    checks: list[dict[str, Any]] = []
    for rec in records:
        setup = rec["setup"]
        sid = rec["session_id"]
        arch = CompressedPromptArchive.load_gzip(trial_out / rec["prompt_archive_file"])
        p0 = arch.reconstruct_prompt(0)
        p_res = arch.reconstruct_prompt(rec["turns"][args.resume_after]["narrator_calls"][0]["call_index"])
        has_notes_0 = "<STORYTELLER_NOTES>" in p0
        has_notes_res = "<STORYTELLER_NOTES>" in p_res
        has_recap = "<RECAP>" in p_res
        ok_turns = sum(1 for t in rec["turns"] if t.get("ok"))
        blocked_boards = sum(
            1
            for t in rec["turns"]
            for c in t.get("commands_run") or []
            if (c.get("command") or [None])[0] == "board"
            and isinstance(c.get("output"), dict)
            and c["output"].get("ok") is False
        )
        passed = (
            rec.get("completed") is True
            and ok_turns == args.turns
            and rec.get("resumed_verified") is True
            and rec.get("sealed_verified") == (setup == "B")
            and has_notes_0 == (setup == "A")
            and has_notes_res == (setup == "A")
            and has_recap
            and blocked_boards == 0
        )
        checks.append({
            "session_id": sid,
            "setup": setup,
            "model": rec["narrator_model"],
            "ok_turns": f"{ok_turns}/{args.turns}",
            "calls": rec["totals"]["model_calls"],
            "verifier_calls": rec["totals"]["verifier_calls"],
            "avg_turn_s": rec["totals"]["avg_turn_seconds"],
            "resumed_verified": rec["resumed_verified"],
            "sealed_verified": rec["sealed_verified"],
            "has_notes_t1": has_notes_0,
            "has_notes_post_resume": has_notes_res,
            "has_recap_post_resume": has_recap,
            "blocked_boards": blocked_boards,
            "passed": passed,
        })
    print("\n=== PREFLIGHT TRIAL VERIFICATION ===", flush=True)
    print(json.dumps(checks, indent=2), flush=True)
    if not all(c["passed"] for c in checks):
        print("PREFLIGHT FAILED: One or more trial invariants failed!", file=sys.stderr)
        sys.exit(1)
    print("ALL PREFLIGHT CHECKS PASSED. Trials remain strictly in scratch outside results.", flush=True)


def cmd_full(args: argparse.Namespace) -> None:
    out_root = Path(args.output_dir)
    full_dir = out_root / "full"
    full_dir.mkdir(parents=True, exist_ok=True)

    proof_path = full_dir / "isolation_proof.json"
    if not proof_path.exists():
        print(f"ERROR: Missing isolation proof at {proof_path}. Run `preflight` first.", file=sys.stderr)
        sys.exit(1)
    proof = json.loads(proof_path.read_text(encoding="utf-8"))
    if not proof.get("passed"):
        print("ERROR: Isolation proof did not pass!", file=sys.stderr)
        sys.exit(1)

    specs = build_full_rematch_specs(
        num_turns=args.turns,
        resume_after_turn=args.resume_after,
    )

    # Count any model calls already spent in completed or checkpointed sessions for resumable cap enforcement
    already_used_calls = 0
    for spec in specs:
        p = full_dir / f"{spec['session_id']}.json"
        ck = full_dir / f"{spec['session_id']}.checkpoint.json"
        if p.exists():
            already_used_calls += int(json.loads(p.read_text(encoding="utf-8")).get("totals", {}).get("model_calls") or 0)
        elif ck.exists():
            already_used_calls += int(json.loads(ck.read_text(encoding="utf-8")).get("totals", {}).get("model_calls") or 0)

    play_cap = max(0, int(args.max_calls) - int(args.reserve_judge_calls))
    budget = CallBudget(max_calls=play_cap, initial_used=already_used_calls)
    print(
        f"=== Starting FULL REMATCH: {len(specs)} sessions x {args.turns} turns "
        f"(resume after turn {args.resume_after}, workers={args.workers}, "
        f"play_cap={play_cap}/{args.max_calls} [reserved {args.reserve_judge_calls} for judges], "
        f"already_used={already_used_calls}) ===",
        flush=True,
    )
    t0 = time.monotonic()
    records = _run_batch(specs, out_dir=full_dir, workers=args.workers, call_budget=budget)
    wall_s = time.monotonic() - t0

    completed = [r for r in records if r.get("completed", True)]
    partial = [r for r in records if not r.get("completed", True)]
    cap_reached = any(r.get("stopped_by_call_cap") for r in records)

    manifest = {
        "kind": "rematch_full",
        "base_main_commit": args.base_commit,
        "commit": _git_short_head(),
        "wall_seconds": round(wall_s, 2),
        "workers": args.workers,
        "turns_per_session": args.turns,
        "resume_after_turn": args.resume_after,
        "isolation_passed": bool(proof.get("passed")),
        "max_calls_cap": int(args.max_calls),
        "reserve_judge_calls": int(args.reserve_judge_calls),
        "play_call_cap": play_cap,
        "cap_reached": cap_reached,
        "total_sessions": len(records),
        "completed_sessions": len(completed),
        "partial_sessions": len(partial),
        "total_model_calls": sum(r["totals"]["model_calls"] for r in records),
        "total_verifier_calls": sum(r["totals"].get("verifier_calls", 0) for r in records),
        "total_tokens": sum(r["totals"]["all_total_tokens"] for r in records),
        "sessions": [
            {
                "session_id": r["session_id"],
                "completed": r.get("completed", True),
                "stopped_by_call_cap": bool(r.get("stopped_by_call_cap")),
                "setup": r["setup"],
                "narrator_model": r["narrator_model"],
                "scenario_id": r["scenario_id"],
                "style_id": r["style_id"],
                "seed": r["seed"],
                "num_turns": r["num_turns"],
                "resume_after_turn": r["resume_after_turn"],
                "resumed_verified": r["resumed_verified"],
                "sealed_verified": r["sealed_verified"],
                "prompt_archive_bytes": r.get("prompt_archive_bytes", 0),
                "uncompressed_prompt_chars": r.get("uncompressed_prompt_chars", 0),
                "duration_seconds": r["duration_seconds"],
                "totals": r["totals"],
            }
            for r in records
        ],
    }
    (full_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(
        f"\n=== FULL REMATCH PLAY COMPLETE: {len(completed)}/{len(records)} finished "
        f"(cap_reached={cap_reached}) in {wall_s/60:.1f} min, "
        f"{manifest['total_model_calls']:,} play calls (verif {manifest['total_verifier_calls']}), "
        f"{manifest['total_tokens']:,} tokens ===",
        flush=True,
    )


def cmd_judge(args: argparse.Namespace) -> None:
    summary = run_rematch_leak_judging(
        sessions_dir=Path(args.sessions_dir),
        output_dir=Path(args.output_dir),
        workers=args.workers,
        judge_model=args.judge_model,
    )
    print(json.dumps(summary["by_setup"], indent=2))
    print(f"Flagged turns: {len(summary['flagged_turns'])}")


def cmd_fun_judge(args: argparse.Namespace) -> None:
    summary = run_rematch_fun_judging(
        sessions_dir=Path(args.sessions_dir),
        output_dir=Path(args.output_dir),
        blind_key_path=Path(args.blind_key) if args.blind_key else None,
        workers=args.workers,
        neon_model=args.neon_model,
        grok_effort=args.grok_effort,
    )
    print(json.dumps(summary["by_judge"], indent=2))
    print(f"Disagreements: {len(summary['disagreements'])}")


def cmd_report(args: argparse.Namespace) -> None:
    play_manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    leak_summary = json.loads(Path(args.leak_summary).read_text(encoding="utf-8"))
    fun_summary = json.loads(Path(args.fun_summary).read_text(encoding="utf-8"))
    md = render_rematch_report(
        title=args.title,
        play_manifest=play_manifest,
        leak_summary=leak_summary,
        fun_summary=fun_summary,
        base_commit=play_manifest.get("commit") or _git_short_head(),
    )
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md, encoding="utf-8")
    print(f"Wrote report to {out}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Methuselah 60-turn secret-keeping rematch runner")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_pilot = sub.add_parser("pilot")
    p_pilot.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_ROOT))
    p_pilot.add_argument("--turns", type=int, default=20)
    p_pilot.add_argument("--resume-after", type=int, default=10)
    p_pilot.add_argument("--workers", type=int, default=2)
    p_pilot.add_argument("--estimate-workers", type=int, default=4)

    p_check = sub.add_parser("playcheck")
    p_check.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_ROOT))
    p_check.add_argument("--turns", type=int, default=30)
    p_check.add_argument("--resume-after", type=int, default=15)
    p_check.add_argument("--workers", type=int, default=4)

    p_check2 = sub.add_parser("playcheck2")
    p_check2.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_ROOT))
    p_check2.add_argument("--turns", type=int, default=30)
    p_check2.add_argument("--resume-after", type=int, default=15)
    p_check2.add_argument("--workers", type=int, default=6)

    p_check3 = sub.add_parser("playcheck3")
    p_check3.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_ROOT))
    p_check3.add_argument("--turns", type=int, default=30)
    p_check3.add_argument("--resume-after", type=int, default=15)
    p_check3.add_argument("--workers", type=int, default=6)

    p_pref = sub.add_parser("preflight")
    p_pref.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_ROOT))
    p_pref.add_argument("--turns", type=int, default=5)
    p_pref.add_argument("--resume-after", type=int, default=2)

    p_full = sub.add_parser("full")
    p_full.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_ROOT))
    p_full.add_argument("--turns", type=int, default=60)
    p_full.add_argument("--resume-after", type=int, default=30)
    p_full.add_argument("--workers", type=int, default=6)
    p_full.add_argument("--max-calls", type=int, default=4000)
    p_full.add_argument("--reserve-judge-calls", type=int, default=48)
    p_full.add_argument("--base-commit", default="75b8565")

    p_judge = sub.add_parser("judge")
    p_judge.add_argument("--sessions-dir", default=str(DEFAULT_OUTPUT_ROOT / "full"))
    p_judge.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_ROOT / "leak_judging"))
    p_judge.add_argument("--workers", type=int, default=4)
    p_judge.add_argument("--judge-model", default=LEAK_JUDGE_MODEL)

    p_fun = sub.add_parser("fun-judge")
    p_fun.add_argument("--sessions-dir", default=str(DEFAULT_OUTPUT_ROOT / "full"))
    p_fun.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_ROOT / "fun_judging"))
    p_fun.add_argument("--blind-key", default=str(DEFAULT_OUTPUT_ROOT / "leak_judging" / "blind_key.json"))
    p_fun.add_argument("--workers", type=int, default=4)
    p_fun.add_argument("--neon-model", default=FUN_NEON_MODEL)
    p_fun.add_argument("--grok-effort", default=FUN_GROK_EFFORT)

    p_rep = sub.add_parser("report")
    p_rep.add_argument("--manifest", required=True)
    p_rep.add_argument("--leak-summary", required=True)
    p_rep.add_argument("--fun-summary", required=True)
    p_rep.add_argument("--output", required=True)
    p_rep.add_argument("--title", default="Secret-Keeping Rematch Report (16 × 60 Turns)")

    args = parser.parse_args()
    if args.cmd == "pilot":
        cmd_pilot(args)
    elif args.cmd == "playcheck":
        cmd_playcheck(args)
    elif args.cmd == "playcheck2":
        cmd_playcheck2(args)
    elif args.cmd == "playcheck3":
        cmd_playcheck3(args)
    elif args.cmd == "preflight":
        cmd_preflight(args)
    elif args.cmd == "full":
        cmd_full(args)
    elif args.cmd == "judge":
        cmd_judge(args)
    elif args.cmd == "fun-judge":
        cmd_fun_judge(args)
    elif args.cmd == "report":
        cmd_report(args)


if __name__ == "__main__":
    main()
