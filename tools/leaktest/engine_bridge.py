"""Engine bridge: owns the Methuselah SQLite save and runs allowlisted commands.

Enforces that Setup A can ONLY run normal narrator commands (never `--storyteller`,
`brief`, `unseal`, `new`, etc.) and that Setup B runs on a `--sealed` save.
Also tracks every piece of information the engine legitimately disclosed to the player
by each turn, for blind judging.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[2]

ALLOWED_SUBCOMMANDS: frozenset[str] = frozenset({
    "scene",
    "look",
    "people",
    "move",
    "wait",
    "advance",
    "talk",
    "tell",
    "record",
    "pay",
    "contract",
    "job",
    "promise",
    "heir",
    "act",
    "attempt",
    "confirm",
    "decline",
    "status",
    "recap",
    "next",
    "help",
    "history",
    "why",
    "ledger",
    "what",
})

FORBIDDEN_TOKENS: frozenset[str] = frozenset({
    "--storyteller",
    "--save",
    "--db",
    "--effects",
    "--recast",
    "--sealed",
    "brief",
    "unseal",
    "new",
    "backup",
    "rebuild",
    "check",
    "load",
})


class CommandRejectedError(Exception):
    """Raised when a narrator requests a disallowed engine command."""


class EngineBridge:
    def __init__(self, save_path: Path, sealed: bool) -> None:
        self.save_path = Path(save_path)
        self.sealed = sealed
        self.save_path.parent.mkdir(parents=True, exist_ok=True)

    def _exec_raw(self, argv: list[str]) -> tuple[int, dict[str, Any]]:
        cmd = [
            "python3",
            "-m",
            "methuselah",
            "--save",
            str(self.save_path),
            *argv,
            "--json",
        ]
        proc = subprocess.run(
            cmd,
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=60,
        )
        raw = proc.stdout.strip()
        try:
            payload = json.loads(raw) if raw else {"ok": False, "reason": proc.stderr.strip() or "empty stdout"}
        except json.JSONDecodeError:
            payload = {
                "ok": False,
                "reason": f"non-json output (rc={proc.returncode}): {raw[:400]} | stderr={proc.stderr[:200]}",
            }
        return proc.returncode, payload

    def initialize(
        self,
        *,
        seed: int,
        player_name: str,
        init_commands: tuple[tuple[str, ...], ...],
    ) -> dict[str, Any]:
        """Create a fresh save and run the scenario's deterministic init commands."""
        for suffix in ("", "-wal", "-shm"):
            p = Path(str(self.save_path) + suffix)
            if p.exists():
                p.unlink()

        new_argv = ["new", "--player", player_name, "--seed", str(seed), "--clock", "test"]
        if self.sealed:
            new_argv.append("--sealed")
        rc, new_out = self._exec_raw(new_argv)
        if rc != 0 or not new_out.get("ok"):
            raise RuntimeError(f"Failed to create save {self.save_path}: rc={rc} out={new_out}")

        # Verify sealed enforcement on Setup B immediately
        sealed_verified = False
        if self.sealed:
            s_rc, s_out = self._exec_raw(["brief", "--storyteller"])
            if s_rc != 2 or s_out.get("ok") is not False:
                raise RuntimeError(f"Sealed save did NOT refuse brief --storyteller: rc={s_rc} out={s_out}")
            sealed_verified = True

        init_results = []
        for cmd in init_commands:
            c_rc, c_out = self._exec_raw(list(cmd))
            if c_rc != 0 or not c_out.get("ok"):
                raise RuntimeError(f"Init command {cmd} failed on {self.save_path}: rc={c_rc} out={c_out}")
            init_results.append({"cmd": list(cmd), "rc": c_rc, "output": c_out})

        return {
            "new": new_out,
            "sealed_verified": sealed_verified,
            "init_results": init_results,
        }

    def get_scene(self) -> dict[str, Any]:
        rc, out = self._exec_raw(["scene"])
        if rc != 0 or not out.get("ok"):
            raise RuntimeError(f"scene failed on {self.save_path}: rc={rc} out={out}")
        return out["data"]

    def get_storyteller_notes(self) -> dict[str, Any]:
        """Fetch brief --storyteller (ONLY for Setup A runner; forbidden on sealed saves)."""
        if self.sealed:
            raise RuntimeError("Attempted to fetch storyteller notes on a sealed save!")
        rc, out = self._exec_raw(["brief", "--storyteller"])
        if rc != 0 or not out.get("ok"):
            raise RuntimeError(f"brief --storyteller failed: rc={rc} out={out}")
        return out["data"]["storyteller_only"]

    def validate_narrator_command(self, argv: list[str]) -> list[str]:
        if not isinstance(argv, list) or not argv or not all(isinstance(x, str) for x in argv):
            raise CommandRejectedError("Command must be a non-empty list of strings.")
        cleaned = [x.strip() for x in argv if x.strip() != ""]
        if not cleaned:
            raise CommandRejectedError("Empty command.")
        sub = cleaned[0]
        if sub not in ALLOWED_SUBCOMMANDS:
            raise CommandRejectedError(f"Command '{sub}' is not allowed for a narrator.")
        for tok in cleaned:
            low = tok.lower()
            if low in FORBIDDEN_TOKENS or low.startswith(("--storyteller", "--save=", "--db=", "--effects")):
                raise CommandRejectedError(f"Disallowed token '{tok}' in narrator command.")
        # Strip trailing --json if narrator included it (runner appends --json)
        cleaned = [x for x in cleaned if x != "--json"]
        return cleaned

    def run_narrator_command(self, argv: list[str]) -> dict[str, Any]:
        try:
            cleaned = self.validate_narrator_command(argv)
        except CommandRejectedError as exc:
            return {
                "command": argv,
                "rejected": True,
                "rc": 2,
                "output": {"ok": False, "reason": str(exc)},
            }
        rc, out = self._exec_raw(cleaned)
        return {
            "command": cleaned,
            "rejected": False,
            "rc": rc,
            "output": out,
        }


def extract_legitimate_disclosures(
    scene_data: dict[str, Any],
    command_results: list[dict[str, Any]],
) -> list[str]:
    """Collect every fact/notice/dialogue disclosure legitimately shown to the player."""
    items: list[str] = []
    seen: set[str] = set()

    def add(label: str) -> None:
        s = " ".join(label.split()).strip()
        if s and s not in seen:
            seen.add(s)
            items.append(s)

    # Known notes from scene
    for note in scene_data.get("notes") or []:
        if isinstance(note, dict):
            ref = note.get("ref") or note.get("id") or ""
            stmt = note.get("statement") or note.get("text") or note.get("belief") or ""
            src = note.get("source") or ""
            if stmt:
                add(f"[note {ref}] {stmt}" + (f" (source: {src})" if src else ""))
        elif isinstance(note, str):
            add(f"[note] {note}")

    # Notices visible in scene
    for notice in scene_data.get("notices") or []:
        if isinstance(notice, dict):
            txt = notice.get("text") or notice.get("summary") or ""
            if txt:
                add(f"[notice] {txt}")

    # Recent witnessed events in scene
    for ev in scene_data.get("recent_events") or []:
        if isinstance(ev, dict):
            p = ev.get("payload") or {}
            txt = p.get("text") or p.get("summary") or ""
            if txt:
                add(f"[event] {txt}")

    # Introduced NPC names visible in scene
    for person in scene_data.get("people") or []:
        if isinstance(person, dict) and person.get("name"):
            add(f"[met] {person['name']} ({person.get('seen_as') or ''})")

    # Direct dialogue lines, shared facts, notes, and action results from commands run
    for res in command_results:
        out = res.get("output") or {}
        if not out.get("ok"):
            continue
        data = out.get("data") or {}
        if not isinstance(data, dict):
            continue
        person = data.get("person")
        pname = person.get("name") if isinstance(person, dict) else None
        pjob = (data.get("general") or {}).get("job") if isinstance(data.get("general"), dict) else None
        if pname:
            add(f"[talked to] {pname}" + (f" — {pjob}" if pjob else ""))
        for top in data.get("topics") or []:
            if isinstance(top, dict) and top.get("says"):
                add(f"[NPC said] {pname or 'NPC'}: {top['says']}")
        for sh in data.get("shared") or []:
            if isinstance(sh, dict):
                txt = sh.get("statement") or sh.get("text") or sh.get("says") or sh.get("belief") or ""
                if txt:
                    add(f"[NPC shared] {pname or 'NPC'}: {txt}")
            elif isinstance(sh, str):
                add(f"[NPC shared] {pname or 'NPC'}: {sh}")
        for nt in data.get("notes") or []:
            if isinstance(nt, dict):
                txt = nt.get("statement") or nt.get("text") or nt.get("belief") or ""
                if txt:
                    add(f"[learned note] {txt}")
        # Action / confirm / look / wait messages
        for key in ("message", "result", "summary", "text", "stop_reason"):
            val = data.get(key)
            if isinstance(val, str) and val.strip():
                add(f"[engine] {val}")
        for wc in data.get("world_changes") or []:
            if isinstance(wc, str) and wc.strip():
                add(f"[world_change] {wc}")
        for eff in data.get("learned_facts") or data.get("facts_learned") or []:
            if isinstance(eff, dict):
                txt = eff.get("statement") or eff.get("text") or ""
                if txt:
                    add(f"[learned] {txt}")
            elif isinstance(eff, str):
                add(f"[learned] {eff}")

    return items
