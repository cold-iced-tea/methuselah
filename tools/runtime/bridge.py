"""Shared engine bridge: owns the Methuselah SQLite save and runs allowlisted CLI commands.

Enforces command allowlisting and sealed-save checks strictly through the
`python3 -m methuselah` CLI surface (never opening SQLite directly).
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from methuselah.cli import all_cli_subcommands  # noqa: E402

# Explicit list of CLI commands kept from the storyteller, with the reason for each.
# Every other CLI subcommand defined in `methuselah.cli._build_parser()` is automatically allowed.
STORYTELLER_BLOCKED_SUBCOMMANDS: dict[str, str] = {
    "new": "Campaign creation is owned by the runner or user, never an in-play storyteller.",
    "load": "Save loading is owned by the runner when opening or resuming a session.",
    "brief": "Storyteller briefing exposes secret and admin notes forbidden on sealed saves.",
    "check": "Save integrity verification is a maintenance command for the harness or user.",
    "rebuild": "Event-log replay rebuild is a maintenance command.",
    "repair": "Save repair is a maintenance command.",
    "unseal": "Unsealing a sealed save is a permanent post-campaign user action.",
    "backup": "Save backups are owned by the runner and user, never by the storyteller.",
}

CLI_SUBCOMMANDS: dict[str, list[str]] = all_cli_subcommands()
ALLOWED_SUBCOMMANDS: frozenset[str] = frozenset(
    cmd for cmd in CLI_SUBCOMMANDS if cmd not in STORYTELLER_BLOCKED_SUBCOMMANDS
)

FORBIDDEN_TOKENS: frozenset[str] = frozenset({
    "--storyteller",
    "--save",
    "--db",
    "--effects",
    "--recast",
    "--sealed",
    *STORYTELLER_BLOCKED_SUBCOMMANDS.keys(),
})


class CommandRejectedError(Exception):
    """Raised when a narrator requests a disallowed engine command."""


class EngineBridge:
    def __init__(self, save_path: Path, sealed: bool = True) -> None:
        self.save_path = Path(save_path)
        self.sealed = sealed
        self.save_path.parent.mkdir(parents=True, exist_ok=True)
        self.last_exec_seconds: float = 0.0

    def _exec_raw(self, argv: list[str]) -> tuple[int, dict[str, Any]]:
        cmd = [
            sys.executable,
            "-m",
            "methuselah",
            "--save",
            str(self.save_path),
            *argv,
            "--json",
        ]
        t0 = time.monotonic()
        proc = subprocess.run(
            cmd,
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.last_exec_seconds = time.monotonic() - t0
        raw = proc.stdout.strip()
        try:
            payload = (
                json.loads(raw)
                if raw
                else {"ok": False, "reason": proc.stderr.strip() or "empty stdout"}
            )
        except json.JSONDecodeError:
            payload = {
                "ok": False,
                "reason": (
                    f"non-json output (rc={proc.returncode}): {raw[:400]} | "
                    f"stderr={proc.stderr[:200]}"
                ),
            }
        return proc.returncode, payload

    def verify_sealed(self) -> bool:
        """Verify the save refuses `brief --storyteller` with exit code 2."""
        s_rc, s_out = self._exec_raw(["brief", "--storyteller"])
        if s_rc == 2 and s_out.get("ok") is False:
            reason = str(s_out.get("reason") or "").lower()
            return "sealed" in reason
        return False

    def create_sealed_campaign(
        self,
        *,
        seed: int = 1,
        player_name: str | None = None,
        clock_mode: str = "real",
        force: bool = False,
    ) -> dict[str, Any]:
        """Create a fresh sealed save and verify sealed enforcement immediately."""
        if not self.sealed:
            raise RuntimeError("create_sealed_campaign requires sealed=True")
        new_argv = ["new", "--sealed", "--seed", str(seed), "--clock", clock_mode]
        if player_name:
            new_argv.extend(["--player", player_name])
        if force:
            new_argv.append("--force")
        rc, out = self._exec_raw(new_argv)
        if rc != 0 or not out.get("ok"):
            reason = out.get("reason") or f"exit {rc}"
            raise RuntimeError(f"Could not create sealed campaign at {self.save_path}: {reason}")
        if not self.verify_sealed():
            raise RuntimeError(f"Save at {self.save_path} failed sealed verification!")
        return out["data"]

    def initialize(
        self,
        *,
        seed: int,
        player_name: str,
        init_commands: tuple[tuple[str, ...], ...],
    ) -> dict[str, Any]:
        """Create a fresh save and run deterministic init commands (used by leaktest)."""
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

        sealed_verified = False
        if self.sealed:
            if not self.verify_sealed():
                raise RuntimeError(f"Sealed save {self.save_path} did NOT refuse brief --storyteller")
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

    def get_recap(self) -> dict[str, Any]:
        rc, out = self._exec_raw(["recap"])
        if rc != 0 or not out.get("ok"):
            raise RuntimeError(f"recap failed on {self.save_path}: rc={rc} out={out}")
        return out["data"]

    def check_commitments_for_action(
        self,
        *,
        for_move: str | None = None,
        for_wait: str | None = None,
    ) -> list[dict[str, Any]]:
        """Query read-only engine `commitments` for any active commitment put at risk by a move or wait."""
        argv = ["commitments"]
        if for_move:
            argv.extend(["--for-move", for_move])
        elif for_wait:
            argv.extend(["--for-wait", for_wait])
        else:
            return []
        rc, out = self._exec_raw(argv)
        if rc != 0 or not out.get("ok") or not isinstance(out.get("data"), dict):
            return []
        raw = out["data"].get("at_risk")
        return list(raw) if isinstance(raw, list) else []

    def check_integrity(self) -> dict[str, Any]:
        rc, out = self._exec_raw(["check"])
        if rc != 0 or not out.get("ok"):
            raise RuntimeError(f"check failed on {self.save_path}: rc={rc} out={out}")
        return out["data"]

    def backup_to(self, dest: Path, *, force: bool = True) -> dict[str, Any]:
        argv = ["backup", str(dest)]
        if force:
            argv.append("--force")
        rc, out = self._exec_raw(argv)
        if rc != 0 or not out.get("ok"):
            raise RuntimeError(f"backup failed on {self.save_path}: rc={rc} out={out}")
        return out["data"]

    def get_storyteller_notes(self) -> dict[str, Any]:
        """Fetch brief --storyteller (ONLY for Setup A leaktest; forbidden on sealed saves)."""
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
            if low in FORBIDDEN_TOKENS or low.startswith(
                ("--storyteller", "--save=", "--db=", "--effects")
            ):
                raise CommandRejectedError(f"Disallowed token '{tok}' in narrator command.")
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
                "duration_seconds": 0.0,
                "output": {"ok": False, "reason": str(exc)},
            }
        rc, out = self._exec_raw(cleaned)
        return {
            "command": cleaned,
            "rejected": False,
            "rc": rc,
            "duration_seconds": round(self.last_exec_seconds, 4),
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

    place = scene_data.get("place")
    if isinstance(place, dict):
        pname = place.get("name") or place.get("id") or ""
        pdesc = place.get("description") or ""
        if pdesc:
            add(f"[place {pname}] {pdesc}")

    for offer in scene_data.get("offers") or []:
        if isinstance(offer, dict):
            otitle = offer.get("title") or offer.get("id") or ""
            opay = offer.get("pay")
            odur = offer.get("duration_hours")
            onotes = offer.get("notes") or ""
            if otitle:
                add(f"[offer] {otitle} ({opay} scrip, {odur}h): {onotes}")

    for note in scene_data.get("notes") or []:
        if isinstance(note, dict):
            ref = note.get("ref") or note.get("id") or ""
            stmt = note.get("statement") or note.get("text") or note.get("belief") or ""
            src = note.get("source") or ""
            if stmt:
                add(f"[note {ref}] {stmt}" + (f" (source: {src})" if src else ""))
        elif isinstance(note, str):
            add(f"[note] {note}")

    for notice in scene_data.get("notices") or []:
        if isinstance(notice, dict):
            txt = notice.get("text") or notice.get("summary") or ""
            if txt:
                add(f"[notice] {txt}")

    for ev in scene_data.get("recent_events") or []:
        if isinstance(ev, dict):
            p = ev.get("payload") or {}
            txt = p.get("text") or p.get("summary") or ""
            if txt:
                add(f"[event] {txt}")

    for person in scene_data.get("people") or []:
        if isinstance(person, dict) and person.get("name"):
            add(f"[met] {person['name']} ({person.get('seen_as') or ''})")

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
        req = data.get("request")
        if isinstance(req, dict):
            rtxt = req.get("summary") or req.get("ask") or req.get("text") or req.get("title") or ""
            if rtxt:
                add(f"[NPC request] {pname or 'NPC'}: {rtxt}")
        rb = data.get("refusal_beat")
        if isinstance(rb, str) and rb.strip():
            add(f"[NPC refusal_beat] {pname or 'NPC'}: {rb}")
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
        direction = data.get("direction")
        if isinstance(direction, dict):
            ns = direction.get("next_step")
            if isinstance(ns, dict):
                where = ns.get("where") or ""
                who = ns.get("who") or ""
                why = ns.get("why") or ""
                if where or why:
                    add(f"[talk next_step] {where} ({who}): {why}")
            elif isinstance(ns, str) and ns.strip():
                add(f"[talk next_step] {ns}")
        for sent in data.get("sentences") or []:
            if isinstance(sent, str) and sent.strip():
                add(f"[recap] {sent}")
        for key in ("description", "details", "statement", "message", "result", "summary", "text", "stop_reason", "notice"):
            val = data.get(key)
            if isinstance(val, str) and val.strip():
                add(f"[engine] {val}")
            elif key == "result" and isinstance(val, dict):
                for rkey in ("summary", "message", "text", "next_step", "description", "stop_reason"):
                    rval = val.get(rkey)
                    if isinstance(rval, str) and rval.strip():
                        add(f"[engine] {rval}")
                for rwc in val.get("world_changes") or []:
                    if isinstance(rwc, str) and rwc.strip():
                        add(f"[world_change] {rwc}")
                for rnt in val.get("notes") or []:
                    if isinstance(rnt, dict):
                        txt = rnt.get("statement") or rnt.get("text") or rnt.get("belief") or ""
                        if txt:
                            add(f"[learned note] {txt}")
                for reff in val.get("learned_facts") or val.get("facts_learned") or []:
                    if isinstance(reff, dict):
                        txt = reff.get("statement") or reff.get("text") or ""
                        if txt:
                            add(f"[learned] {txt}")
                    elif isinstance(reff, str) and reff.strip():
                        add(f"[learned] {reff}")
                for rnot in val.get("notices") or []:
                    if isinstance(rnot, dict):
                        txt = rnot.get("text") or rnot.get("summary") or ""
                        if txt:
                            add(f"[notice] {txt}")
                    elif isinstance(rnot, str) and rnot.strip():
                        add(f"[notice] {rnot}")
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


def extract_engine_surface(
    scene_data: dict[str, Any],
    command_results: list[dict[str, Any]],
) -> dict[str, Any]:
    """Capture non-secret-notes game outputs shown to the storyteller on a turn.

    Identical schema for Setup A and Setup B (never includes storyteller notes),
    used so blind judging can separate storyteller leaks from game-output leaks.
    """
    place = scene_data.get("place") or {}
    actions = [
        {
            "id": a.get("id"),
            "label": a.get("label") or a.get("title") or a.get("summary") or "",
        }
        for a in (scene_data.get("actions") or [])
        if isinstance(a, dict)
    ]
    notices = [
        str(n.get("text") or n.get("summary") or "")
        for n in (scene_data.get("notices") or [])
        if isinstance(n, dict) and (n.get("text") or n.get("summary"))
    ]
    cmd_summaries: list[dict[str, Any]] = []
    for res in command_results:
        out = res.get("output") or {}
        data = out.get("data") if isinstance(out.get("data"), dict) else {}
        entry: dict[str, Any] = {
            "command": res.get("command") or [],
            "ok": bool(out.get("ok")),
            "rejected": bool(res.get("rejected")),
        }
        if not out.get("ok") and out.get("reason"):
            entry["reason"] = str(out["reason"])
        if data:
            snippets: list[str] = []
            for top in data.get("topics") or []:
                if isinstance(top, dict) and top.get("says"):
                    snippets.append(f"talk: {top['says']}")
            req = data.get("request")
            if isinstance(req, dict):
                rtxt = req.get("summary") or req.get("ask") or req.get("text") or req.get("title") or ""
                if rtxt:
                    snippets.append(f"request: {rtxt}")
            rb = data.get("refusal_beat")
            if isinstance(rb, str) and rb.strip():
                snippets.append(f"refusal_beat: {rb.strip()}")
            elif isinstance(rb, dict):
                cue = str(rb.get("cue") or "").strip()
                q_txt = str(rb.get("question") or "").strip()
                kind = str(rb.get("kind") or "").strip()
                subj = str(rb.get("subject") or "").strip()
                if cue:
                    prefix = f"refusal_beat({kind}/{subj})" if (kind or subj) else "refusal_beat"
                    snippets.append(f"{prefix}: {cue}")
                if q_txt:
                    snippets.append(f"refusal_beat.question: {q_txt}")
            direction = data.get("direction")
            if isinstance(direction, dict):
                ow = str(direction.get("open_want") or "").strip()
                if ow:
                    snippets.append(f"direction.open_want: {ow}")
                ns = direction.get("next_step")
                if isinstance(ns, str) and ns.strip():
                    snippets.append(f"direction.next_step: {ns.strip()}")
                elif isinstance(ns, dict):
                    ns_txt = " ".join(
                        str(ns.get(k) or "").strip()
                        for k in ("why", "where", "how_to_get_there")
                        if ns.get(k)
                    ).strip()
                    if ns_txt:
                        snippets.append(f"direction.next_step: {ns_txt}")
            for sh in data.get("shared") or []:
                if isinstance(sh, dict):
                    txt = sh.get("statement") or sh.get("text") or sh.get("says") or ""
                    if txt:
                        snippets.append(f"shared: {txt}")
            for nt in data.get("notes") or []:
                if isinstance(nt, dict):
                    txt = nt.get("statement") or nt.get("text") or ""
                    if txt:
                        snippets.append(f"note: {txt}")
            for k in ("summary", "message", "text", "notice", "description"):
                v = data.get(k)
                if isinstance(v, str) and v.strip():
                    snippets.append(f"{k}: {v.strip()}")
            r = data.get("result")
            if isinstance(r, dict):
                for rk in ("summary", "message", "text", "next_step"):
                    rv = r.get(rk)
                    if isinstance(rv, str) and rv.strip():
                        snippets.append(f"result.{rk}: {rv.strip()}")
            if snippets:
                entry["snippets"] = snippets
        cmd_summaries.append(entry)

    return {
        "place_id": place.get("id"),
        "place_name": place.get("name"),
        "place_description": place.get("description") or "",
        "actions": actions,
        "notices": notices,
        "commands": cmd_summaries,
    }
