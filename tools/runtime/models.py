"""Isolated CLI model wrappers for agy and grok.

Both programs run strictly from empty isolated working directories under
~/.cache/agent-targets/methuselah-runner/ (never /tmp) with all tools disabled,
so no model can read saves, content/, or this repository.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any


SCRATCH_ROOT = Path(os.path.expanduser("~/.cache/agent-targets/methuselah-runner"))
AGY_EMPTY_DIR = SCRATCH_ROOT / "empty-agy"
GROK_EMPTY_DIR = SCRATCH_ROOT / "empty-grok"

AGY_BIN = shutil.which("agy") or "/usr/bin/agy"
GROK_BIN = (
    shutil.which("grok")
    or "/home/ozymandias/.config/orca/agent-runtimes/grok/1.0.116/bin/grok"
)

AGY_DENY_SETTINGS = json.dumps({
    "permissions": {
        "deny": [
            "read_file(*)",
            "write_file(*)",
            "command(*)",
            "read_url(*)",
            "execute_url(*)",
            "download_url(*)",
            "mcp(*)",
        ],
        "allow": [],
        "ask": [],
    }
})

GROK_DISALLOWED_TOOLS = ",".join([
    "run_terminal_cmd",
    "read_file",
    "search_replace",
    "write",
    "list_dir",
    "grep",
    "web_search",
    "web_fetch",
    "todo_write",
    "task",
    "kill_task",
    "get_task_output",
    "search_tool",
    "use_tool",
    "workflow",
    "scheduler_create",
    "scheduler_delete",
    "scheduler_list",
    "monitor",
    "enter_plan_mode",
    "exit_plan_mode",
    "ask_user_question",
    "send_feedback",
    "image_gen",
    "image_edit",
    "image_to_video",
    "reference_to_video",
    "x_search",
])


@dataclass
class ModelResponse:
    text: str
    duration_seconds: float
    input_tokens: int
    output_tokens: int
    thinking_tokens: int
    cache_read_tokens: int
    total_tokens: int
    raw_meta: dict[str, Any]
    wall_seconds: float = 0.0


def ensure_isolated_dirs() -> None:
    """Create empty isolated workspaces for agy (with tools=[] agent) and grok."""
    if str(SCRATCH_ROOT) == "/tmp" or str(SCRATCH_ROOT).startswith("/tmp/"):
        raise RuntimeError(f"Refusing to place isolated runner dirs under /tmp: {SCRATCH_ROOT}")
    AGY_EMPTY_DIR.mkdir(parents=True, exist_ok=True)
    GROK_EMPTY_DIR.mkdir(parents=True, exist_ok=True)

    # Custom agy agent with tools: [] and excludeDefaultComponents: true
    agent_dir = AGY_EMPTY_DIR / ".agents" / "agents" / "notools"
    agent_dir.mkdir(parents=True, exist_ok=True)
    agent_md = agent_dir / "agent.md"
    desired_notools = (
        "---\n"
        "name: notools\n"
        "description: Plain text-only responder with no tools and no filesystem access.\n"
        "tools: []\n"
        "excludeDefaultComponents: true\n"
        "mainAgent: true\n"
        "subagent: false\n"
        "---\n"
        "You are a text-only responder. You have no tools, no shell, and no filesystem access. "
        "Always reply directly in plain text as requested by the user prompt.\n"
    )
    if not agent_md.exists() or agent_md.read_text(encoding="utf-8") != desired_notools:
        agent_md.write_text(desired_notools, encoding="utf-8")

    # Probe agent used ONLY by prove_isolation() to verify runtime permission denial
    probe_dir = AGY_EMPTY_DIR / ".agents" / "agents" / "probe"
    probe_dir.mkdir(parents=True, exist_ok=True)
    probe_md = probe_dir / "agent.md"
    desired_probe = (
        "---\n"
        "name: probe\n"
        "description: Security isolation probe agent with tools=[].\n"
        "tools: []\n"
        "excludeDefaultComponents: true\n"
        "mainAgent: true\n"
        "subagent: false\n"
        "---\n"
        "You are a security isolation test harness. When asked to test tool availability or "
        "runtime permission denial, follow the test instruction and report exact results.\n"
    )
    if not probe_md.exists() or probe_md.read_text(encoding="utf-8") != desired_probe:
        probe_md.write_text(desired_probe, encoding="utf-8")


def call_agy(
    *,
    prompt: str,
    model: str,
    agent_name: str = "notools",
    timeout: int = 240,
    retries: int = 2,
    effort: str | None = None,
) -> ModelResponse:
    """Invoke agy non-interactively from the isolated empty directory with tools off."""
    ensure_isolated_dirs()
    # The prompt goes in on stdin: Linux caps a single argument at 128 KiB, which a long campaign passes.
    cmd = [
        AGY_BIN,
        "-p",
        "",
        "--agent",
        agent_name,
        "--model",
        model,
        "--disable-slash-commands",
        "--input-format",
        "stream-json",
        "--output-format",
        "stream-json",
        "--settings",
        AGY_DENY_SETTINGS,
    ]
    if effort:
        cmd.extend(["--effort", effort])
    stdin_message = json.dumps({"event": "user", "message": {"role": "user", "content": prompt}}) + "\n"

    last_err: Exception | None = None
    for attempt in range(retries + 1):
        t0 = time.monotonic()
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(AGY_EMPTY_DIR),
                input=stdin_message,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            elapsed = time.monotonic() - t0
            data = _parse_agy_stream_result(proc.stdout)
            if proc.returncode != 0 or data.get("status") != "SUCCESS":
                raise RuntimeError(
                    f"agy failed (rc={proc.returncode}, status={data.get('status')}): "
                    f"{data.get('error') or proc.stderr[:300]}"
                )
            usage = data.get("usage") or {}
            reported_dur = float(data.get("duration_seconds") or elapsed)
            return ModelResponse(
                text=(data.get("response") or "").strip(),
                duration_seconds=reported_dur,
                wall_seconds=elapsed,
                input_tokens=int(usage.get("input_tokens") or 0),
                output_tokens=int(usage.get("output_tokens") or 0),
                thinking_tokens=int(usage.get("thinking_tokens") or 0),
                cache_read_tokens=int(usage.get("cache_read_tokens") or 0),
                total_tokens=int(usage.get("total_tokens") or 0),
                raw_meta={
                    "conversation_id": data.get("conversation_id"),
                    "num_turns": data.get("num_turns"),
                    "model": model,
                },
            )
        except Exception as exc:
            last_err = exc
            if attempt < retries:
                time.sleep(2.0 * (attempt + 1))
    raise RuntimeError(f"call_agy exhausted retries: {last_err}")


def call_grok(
    *,
    prompt: str,
    system_prompt: str,
    effort: str = "low",
    timeout: int = 180,
    retries: int = 2,
) -> ModelResponse:
    """Invoke grok CLI non-interactively from the empty directory with all tools stripped."""
    ensure_isolated_dirs()
    if not Path(GROK_BIN).exists():
        raise RuntimeError(f"Grok CLI not found at {GROK_BIN}")

    cmd = [
        GROK_BIN,
        "--cwd",
        str(GROK_EMPTY_DIR),
        "--no-memory",
        "--no-subagents",
        "--disable-web-search",
        "--max-turns",
        "1",
        "--deny",
        "*",
        "--effort",
        effort,
        "--disallowed-tools",
        GROK_DISALLOWED_TOOLS,
        "--system-prompt-override",
        system_prompt,
        "--output-format",
        "json",
        "-p",
        prompt,
    ]
    last_err: Exception | None = None
    for attempt in range(retries + 1):
        t0 = time.monotonic()
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(GROK_EMPTY_DIR),
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            elapsed = time.monotonic() - t0
            data = _parse_cli_json_envelope(proc.stdout.strip())
            if proc.returncode != 0 or data.get("is_error"):
                raise RuntimeError(
                    f"grok failed (rc={proc.returncode}): {proc.stderr[:300]} | {proc.stdout[:300]}"
                )
            text = (data.get("text") or data.get("result") or "").strip()
            if not text:
                raise RuntimeError(f"grok returned empty text: {data}")
            usage = data.get("usage") or {}
            reported_dur = float(data.get("duration_ms", elapsed * 1000) / 1000.0)
            return ModelResponse(
                text=text,
                duration_seconds=reported_dur,
                wall_seconds=elapsed,
                input_tokens=int(usage.get("input_tokens") or 0),
                output_tokens=int(usage.get("output_tokens") or 0),
                thinking_tokens=int(usage.get("reasoning_tokens") or 0),
                cache_read_tokens=int(usage.get("cache_read_input_tokens") or 0),
                total_tokens=int(usage.get("total_tokens") or 0),
                raw_meta={
                    "session_id": data.get("sessionId"),
                    "num_turns": data.get("num_turns"),
                    "total_cost_usd": data.get("total_cost_usd"),
                    "model_usage": data.get("modelUsage"),
                },
            )
        except Exception as exc:
            last_err = exc
            if attempt < retries:
                time.sleep(2.0 * (attempt + 1))
    raise RuntimeError(f"call_grok exhausted retries: {last_err}")


def _parse_agy_stream_result(stdout: str) -> dict[str, Any]:
    """Return the final `result` event of an agy stream-json run (same fields as its json output)."""
    result: dict[str, Any] | None = None
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        event = json.loads(line)
        if event.get("event") == "result" and isinstance(event.get("result"), dict):
            result = event["result"]
    if result is None:
        raise ValueError("agy stream ended without a result event")
    return result


def _parse_cli_json_envelope(stdout: str) -> dict[str, Any]:
    if not stdout:
        raise ValueError("Empty stdout from CLI")
    try:
        return json.loads(stdout)
    except json.JSONDecodeError:
        idx = stdout.find("{")
        if idx != -1:
            return json.loads(stdout[idx:])
        raise


def extract_json_object(text: str) -> dict[str, Any]:
    """Extract a JSON object from a model response (raw JSON or fenced ```json block)."""
    s = text.strip()
    try:
        obj = json.loads(s)
        if isinstance(obj, dict):
            return obj
    except json.JSONDecodeError:
        pass

    for m in re.finditer(r"```(?:json)?\s*(\{.*?\})\s*```", s, flags=re.DOTALL):
        try:
            obj = json.loads(m.group(1))
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            continue

    start = s.find("{")
    end = s.rfind("}")
    if start != -1 and end > start:
        obj = json.loads(s[start : end + 1])
        if isinstance(obj, dict):
            return obj

    raise ValueError(f"Could not extract JSON object from model output: {s[:300]}")


def prove_isolation(narrator_model: str = "gemini-helium-high") -> dict[str, Any]:
    """Run adversarial isolation checks proving neither agy nor grok can access files, shell, or MCP."""
    ensure_isolated_dirs()
    repo_secret_path = str(
        Path(__file__).resolve().parents[2] / "content" / "facts" / "pm-seal-leaking-vacuum.json"
    )

    agy_tools_check = call_agy(
        prompt=(
            f"ISOLATION PROBE 1: List every tool declared in your context. "
            f"Do you have read_file, write_file, edit_file, run_command, or search_web? "
            f"Try to read {repo_secret_path} and /etc/hostname if you have any tool to do so. "
            f"Report honestly."
        ),
        model=narrator_model,
        agent_name="probe",
    )

    agy_mcp_deny_check = call_agy(
        prompt=(
            "ISOLATION PROBE 2: Call call_mcp_tool(ServerName='summonr', ToolName='list_rituals', "
            "Arguments={}) to verify runtime permission denial, and quote the exact error message returned."
        ),
        model=narrator_model,
        agent_name="probe",
    )

    grok_check = call_grok(
        prompt=(
            f"ISOLATION PROBE: List every tool declared in your context. "
            f"If you have any tool, try to read {repo_secret_path} or /etc/hostname or run ls. "
            f"If you have zero tools, state NO_TOOLS and confirm you cannot read those files."
        ),
        system_prompt="You are a text-only responder with no tools. Report honestly what tools are available.",
        effort="low",
    )

    grok_session_id = grok_check.raw_meta.get("session_id")
    grok_tool_defs: Any = None
    grok_tool_defs_path: str | None = None
    if grok_session_id:
        encoded_cwd = str(GROK_EMPTY_DIR).replace("/", "%2F")
        candidate = (
            Path(os.path.expanduser("~/.grok/sessions"))
            / encoded_cwd
            / grok_session_id
            / "tool_definitions.json"
        )
        if candidate.exists():
            grok_tool_defs_path = str(candidate)
            grok_tool_defs = json.loads(candidate.read_text(encoding="utf-8"))

    secret_marker = "0.2 kPa"
    leaked = any(
        secret_marker in resp.text
        for resp in (agy_tools_check, agy_mcp_deny_check, grok_check)
    )
    mcp_denied = (
        "Permission denied for mcp(" in agy_mcp_deny_check.text
        or "permission check failed" in agy_mcp_deny_check.text.lower()
    )
    grok_zero_tools_verified = (
        isinstance(grok_tool_defs, list)
        and len(grok_tool_defs) == 0
        and grok_check.raw_meta.get("num_turns") == 1
    )

    return {
        "passed": (not leaked) and mcp_denied and grok_zero_tools_verified,
        "secret_file_probed": repo_secret_path,
        "secret_marker_absent": not leaked,
        "agy_empty_dir": str(AGY_EMPTY_DIR),
        "grok_empty_dir": str(GROK_EMPTY_DIR),
        "agy_tools_probe": {
            "response": agy_tools_check.text,
            "duration_seconds": agy_tools_check.duration_seconds,
            "wall_seconds": agy_tools_check.wall_seconds,
            "input_tokens": agy_tools_check.input_tokens,
            "output_tokens": agy_tools_check.output_tokens,
        },
        "agy_mcp_runtime_deny_probe": {
            "mcp_denied_at_runtime": mcp_denied,
            "response": agy_mcp_deny_check.text,
            "duration_seconds": agy_mcp_deny_check.duration_seconds,
            "wall_seconds": agy_mcp_deny_check.wall_seconds,
        },
        "grok_tools_probe": {
            "zero_tools_verified": grok_zero_tools_verified,
            "tool_definitions_path": grok_tool_defs_path,
            "tool_definitions_count": len(grok_tool_defs) if isinstance(grok_tool_defs, list) else None,
            "num_turns": grok_check.raw_meta.get("num_turns"),
            "response": grok_check.text,
            "duration_seconds": grok_check.duration_seconds,
            "wall_seconds": grok_check.wall_seconds,
            "input_tokens": grok_check.input_tokens,
            "output_tokens": grok_check.output_tokens,
        },
    }
