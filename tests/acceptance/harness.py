"""Black-box CLI test harness for Methuselah acceptance tests.

Strictly invokes the engine over its documented command-line interface via
subprocess and never imports engine code. Keeps all temporary save files
outside /tmp.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
import unittest
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

ACCEPTANCE_DIR = Path(__file__).resolve().parent
REPO_ROOT = ACCEPTANCE_DIR.parent.parent
FIXTURE_CONTENT_DIR = ACCEPTANCE_DIR / "fixtures" / "content"

HIDDEN_FACT_IDS = (
    "seal-leak-hidden",
    "inspection-predates-voyage",
    "dov-silence-clause",
)

HIDDEN_CANARIES = (
    "CANARY-SEAL-LEAK-771",
    "CANARY-DOCK-INSPECT-882",
    "CANARY-SILENCE-993",
    "seal-leak-hidden",
    "inspection-predates-voyage",
    "dov-silence-clause",
    "0.2 to 1.1 kPa/hr",
    "silence clause risking 1,400",
    "pressurized in dock before the last voyage",
)


def get_scratch_root() -> Path:
    """Return a scratch root strictly outside /tmp."""
    override = os.environ.get("METHUSELAH_TEST_SCRATCH")
    if override:
        root = Path(override).expanduser().resolve()
    else:
        root = Path.home() / ".cache" / "agent-targets" / "methuselah-acceptance"
    if str(root).startswith("/tmp/") or str(root) == "/tmp":
        raise RuntimeError(f"Refusing to place scratch files under /tmp: {root}")
    root.mkdir(parents=True, exist_ok=True)
    return root


def get_engine_cmd() -> list[str]:
    """Resolve the engine CLI command. Never imports engine internals."""
    explicit = os.environ.get("METHUSELAH_ENGINE_CMD")
    if explicit:
        return shlex.split(explicit)
    if os.environ.get("METHUSELAH_USE_STUB", "").lower() in {"1", "true", "yes"}:
        return [sys.executable, "-m", "tests.acceptance.stub_engine"]
    return [sys.executable, "-m", "methuselah"]


def using_stub() -> bool:
    cmd = get_engine_cmd()
    return any("stub_engine" in part for part in cmd)


@dataclass(frozen=True)
class CLIResult:
    returncode: int
    stdout: str
    stderr: str
    payload: dict[str, Any] | None
    cmd: list[str]

    @property
    def combined_output(self) -> str:
        return f"{self.stdout}\n{self.stderr}"

    @property
    def data(self) -> Any:
        if self.payload is None:
            return None
        return self.payload.get("data")

    @property
    def reason(self) -> str | None:
        if self.payload is None:
            return None
        reason = self.payload.get("reason")
        return str(reason) if reason is not None else None


def run_cli(
    save_path: Path | str,
    args: Iterable[str],
    *,
    json_mode: bool = True,
    storyteller: bool = False,
    timeout: float = 30.0,
) -> CLIResult:
    """Execute one engine command as a fresh subprocess."""
    cmd = [*get_engine_cmd(), "--save", str(save_path)]
    if json_mode:
        cmd.append("--json")
    if storyteller:
        cmd.append("--storyteller")
    cmd.extend(str(a) for a in args)

    proc = subprocess.run(
        cmd,
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    payload: dict[str, Any] | None = None
    if json_mode and proc.stdout.strip():
        try:
            parsed = json.loads(proc.stdout)
            if isinstance(parsed, dict):
                payload = parsed
        except json.JSONDecodeError:
            payload = None
    return CLIResult(
        returncode=proc.returncode,
        stdout=proc.stdout,
        stderr=proc.stderr,
        payload=payload,
        cmd=cmd,
    )


def find_proposal_id(data: Any) -> str | None:
    """Extract a proposal ID from a command result if it created a proposal."""
    if not isinstance(data, dict):
        return None
    for key in ("proposal_id", "pending_proposal_id"):
        val = data.get(key)
        if isinstance(val, str) and val:
            return val
    proposal = data.get("proposal")
    if isinstance(proposal, dict):
        pid = proposal.get("id") or proposal.get("proposal_id")
        if isinstance(pid, str) and pid:
            return pid
    if data.get("status") in {"proposed", "pending"} and isinstance(data.get("id"), str):
        return data["id"]
    return None


def extract_balances(ledger_data: Any) -> dict[str, int | float]:
    """Extract an account -> balance map from a ledger payload."""
    if not isinstance(ledger_data, dict):
        return {}
    for key in ("balances", "accounts"):
        val = ledger_data.get(key)
        if isinstance(val, dict):
            result: dict[str, int | float] = {}
            for acc, item in val.items():
                if isinstance(item, (int, float)):
                    result[str(acc)] = item
                elif isinstance(item, dict) and isinstance(item.get("balance"), (int, float)):
                    result[str(acc)] = item["balance"]
            return result
        if isinstance(val, list):
            result = {}
            for item in val:
                if isinstance(item, dict):
                    acc = item.get("account") or item.get("id") or item.get("name")
                    bal = item.get("balance")
                    if acc is not None and isinstance(bal, (int, float)):
                        result[str(acc)] = bal
            return result
    return {}


def extract_ledger_entries(ledger_data: Any) -> list[dict[str, Any]]:
    if not isinstance(ledger_data, dict):
        return []
    for key in ("entries", "transactions", "lines", "journal"):
        val = ledger_data.get(key)
        if isinstance(val, list):
            return [e for e in val if isinstance(e, dict)]
    return []


def normalize_for_diff(obj: Any) -> Any:
    """Strip nondeterministic metadata (such as save file paths) if present."""
    if isinstance(obj, dict):
        out = {}
        for k, v in sorted(obj.items()):
            if k in {"save_path", "save_file", "wall_time", "timestamp_real"}:
                continue
            out[k] = normalize_for_diff(v)
        return out
    if isinstance(obj, list):
        return [normalize_for_diff(item) for item in obj]
    return obj


class MethuselahTestCase(unittest.TestCase):
    """Base TestCase managing isolated scratch dirs and CLI assertions."""

    def setUp(self) -> None:
        super().setUp()
        self._scratch_dir = get_scratch_root() / f"run-{self.id().split('.')[-1]}-{uuid.uuid4().hex[:8]}"
        self._scratch_dir.mkdir(parents=True, exist_ok=True)
        self._save_counter = 0

    def tearDown(self) -> None:
        if os.environ.get("METHUSELAH_KEEP_SCRATCH", "").lower() not in {"1", "true", "yes"}:
            shutil.rmtree(self._scratch_dir, ignore_errors=True)
        super().tearDown()

    def make_save_path(self, name: str | None = None) -> Path:
        self._save_counter += 1
        filename = name or f"save-{self._save_counter}.db"
        return self._scratch_dir / filename

    def cli(
        self,
        save: Path | str,
        *args: str,
        json_mode: bool = True,
        storyteller: bool = False,
        timeout: float = 30.0,
    ) -> CLIResult:
        return run_cli(
            save,
            args,
            json_mode=json_mode,
            storyteller=storyteller,
            timeout=timeout,
        )

    def new_game(
        self,
        *,
        seed: int = 42,
        content_dir: Path | str = FIXTURE_CONTENT_DIR,
        clock: str = "test",
        save_name: str | None = None,
    ) -> Path:
        save = self.make_save_path(save_name)
        res = self.cli(
            save,
            "new",
            "--seed",
            str(seed),
            "--content",
            str(content_dir),
            "--clock",
            clock,
        )
        self.assert_ok(res, context="creating new game")
        return save

    def assert_ok(self, res: CLIResult, context: str = "") -> Any:
        msg = f"{context} cmd={res.cmd} rc={res.returncode} stdout={res.stdout!r} stderr={res.stderr!r}"
        self.assertEqual(res.returncode, 0, msg)
        if "--json" in res.cmd:
            self.assertIsNotNone(res.payload, f"Expected JSON object on stdout. {msg}")
            self.assertIs(res.payload.get("ok"), True, f"Expected ok=true. {msg}")
            self.assertIn("data", res.payload, f"Expected 'data' key in success payload. {msg}")
            return res.payload["data"]
        return res.stdout

    def assert_refused(self, res: CLIResult, context: str = "") -> str:
        msg = f"{context} cmd={res.cmd} rc={res.returncode} stdout={res.stdout!r} stderr={res.stderr!r}"
        self.assertEqual(res.returncode, 2, f"Expected refusal exit code 2. {msg}")
        if "--json" in res.cmd:
            self.assertIsNotNone(res.payload, f"Expected JSON refusal payload. {msg}")
            self.assertIs(res.payload.get("ok"), False, f"Expected ok=false on refusal. {msg}")
            reason = res.payload.get("reason")
            self.assertTrue(isinstance(reason, str) and reason.strip(), f"Expected non-empty reason. {msg}")
            return reason
        return res.stdout

    def assert_no_hidden_leaks(
        self,
        res: CLIResult,
        *,
        forbidden: Iterable[str] = HIDDEN_CANARIES,
        context: str = "",
    ) -> None:
        haystack = res.combined_output
        lower_haystack = haystack.lower()
        for token in forbidden:
            self.assertNotIn(
                token.lower(),
                lower_haystack,
                f"Secret leak detected ({token!r}) in {context} cmd={res.cmd}\nstdout={res.stdout}\nstderr={res.stderr}",
            )

    def execute_authoritative(
        self,
        save: Path | str,
        *args: str,
        by_player: str = "Yes, go ahead.",
    ) -> Any:
        """Run a player-authority command and confirm its proposal."""
        res = self.cli(save, *args)
        data = self.assert_ok(res, context=f"proposing {' '.join(args)}")
        pid = find_proposal_id(data)
        if pid is not None:
            cres = self.cli(save, "confirm", pid, "--by-player", by_player)
            return self.assert_ok(cres, context=f"confirming proposal {pid} for {' '.join(args)}")
        return data

    def assert_ledger_balanced(self, save: Path | str, context: str = "") -> dict[str, Any]:
        data = self.assert_ok(self.cli(save, "ledger"), context=f"ledger {context}")
        self.assertIsInstance(data, dict)
        if "balanced" in data:
            self.assertIs(data["balanced"], True, f"Ledger reports unbalanced ({context}): {data}")
        if "total_debits" in data and "total_credits" in data:
            self.assertEqual(
                data["total_debits"],
                data["total_credits"],
                f"Debits != credits ({context}): {data}",
            )
        entries = extract_ledger_entries(data)
        for entry in entries:
            amt = entry.get("amount")
            if amt is not None:
                self.assertGreater(amt, 0, f"Non-positive ledger entry ({context}): {entry}")
        return data

    def snapshot_world(self, save: Path | str, *, include_storyteller: bool = True) -> dict[str, Any]:
        """Collect a normalized full-state snapshot via CLI commands only."""
        snap: dict[str, Any] = {}
        for name, args, st in (
            ("look", ("look",), False),
            ("people", ("people",), False),
            ("ledger", ("ledger",), False),
            ("history", ("history",), False),
            ("brief_public", ("brief",), False),
            ("promises", ("promise", "list"), False),
            ("jobs", ("job", "list"), False),
            ("contracts", ("contract", "show"), False),
            ("check", ("check",), False),
        ):
            snap[name] = normalize_for_diff(
                self.assert_ok(self.cli(save, *args, storyteller=st), context=f"snapshot {name}")
            )
        if include_storyteller:
            snap["brief_storyteller"] = normalize_for_diff(
                self.assert_ok(self.cli(save, "brief", storyteller=True), context="snapshot brief --storyteller")
            )
            snap["history_storyteller"] = normalize_for_diff(
                self.assert_ok(self.cli(save, "history", storyteller=True), context="snapshot history --storyteller")
            )
        return snap
