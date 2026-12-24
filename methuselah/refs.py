"""Person-reference tokens and player-safe phrasing helpers.

Stored text (promises, proposals, notices, ledger descriptions, estate notes,
recaps, job outcomes) stores person references as `[[person:<id>]]` rather than
baking a person's real name or raw ID into prose at write time. The single
viewer projection (`methuselah.visibility.project_output_for_viewer`) expands
each token live at display time:
  - storyteller, self, met residents, or deceased/missing residents -> real name
  - unmet living residents -> opaque ref (`person-N`) or `mask_ref_override`
"""

from __future__ import annotations

import re
import sqlite3
from typing import Any

PERSON_REF_RE = re.compile(r"\[\[person:([a-zA-Z0-9_\-]+)\]\]")
_PROTECTED_TOKEN_RE = re.compile(r"\[\[(\\*)(person:)")
_BELIEVES_FALSE_RE = re.compile(r"(?i)\bbelieves false:\s*([^\n]+)")


def protect_player_text(text: str) -> str:
    """Escape literal `[[person:` sequences in player-written text so only engine-written tokens expand."""
    if not text or "[[" not in text:
        return text
    return _PROTECTED_TOKEN_RE.sub(lambda m: f"[[{m.group(1)}\\{m.group(2)}", text)


def unprotect_player_text(text: str) -> str:
    """Restore player-written `[[person:` sequences escaped by `protect_player_text`."""
    if not text or "[[\\" not in text:
        return text
    return _PROTECTED_TOKEN_RE.sub(
        lambda m: f"[[{m.group(1)[1:]}{m.group(2)}" if m.group(1) else m.group(0),
        text,
    )


def person_ref_token(person_id: str | None) -> str:
    """Return a stable stored reference token for a person ID."""
    pid = str(person_id or "").strip()
    if not pid:
        return "someone"
    if pid.startswith("[[person:") and pid.endswith("]]"):
        return pid
    return f"[[person:{pid}]]"


def format_belief_for_player(text: str) -> str:
    """Replace any `'Believes false: ...'` claim phrasing with plain `'Does not think ...'`."""
    if not text or "believes false:" not in text.lower():
        return text

    def _repl(match: re.Match[str]) -> str:
        inner = match.group(1).strip()
        if not inner:
            return "Does not think so"
        lowered = inner[0].lower() + inner[1:] if len(inner) > 1 and not inner[:2].isupper() else inner
        return f"Does not think {lowered}"

    return _BELIEVES_FALSE_RE.sub(_repl, text)


def load_people_projection_cache(
    conn: sqlite3.Connection,
    viewer_id: str,
) -> tuple[set[str], dict[str, tuple[str, str, str]]]:
    """Return `(met_ids, people_map)` where `people_map[pid] = (name, opaque_ref, status)`."""
    met_ids: set[str] = set()
    if viewer_id:
        try:
            met_ids = {
                str(r["person_id"])
                for r in conn.execute(
                    "SELECT person_id FROM met_people WHERE player_id = ?",
                    (viewer_id,),
                ).fetchall()
            }
        except sqlite3.Error:
            met_ids = set()
    people_map: dict[str, tuple[str, str, str]] = {}
    try:
        for r in conn.execute("SELECT id, name, opaque_ref, status FROM people").fetchall():
            people_map[str(r["id"])] = (
                str(r["name"] or ""),
                str(r["opaque_ref"] or "").strip(),
                str(r["status"] or "alive"),
            )
    except sqlite3.Error:
        people_map = {}
    return met_ids, people_map


def resolve_person_tokens_in_text(
    conn: sqlite3.Connection,
    viewer_id: str,
    text: str,
    *,
    storyteller: bool = False,
    met_ids: set[str] | None = None,
    people_map: dict[str, tuple[str, str, str]] | None = None,
    mask_ref_override: str | None = None,
) -> str:
    """Expand every unescaped engine `[[person:<id>]]` token in `text` for the current viewer."""
    if not text:
        return text
    if "[[person:" not in text:
        return unprotect_player_text(text)
    if met_ids is None or people_map is None:
        loaded_met, loaded_map = load_people_projection_cache(conn, viewer_id)
        if met_ids is None:
            met_ids = loaded_met
        if people_map is None:
            people_map = loaded_map

    def _repl(match: re.Match[str]) -> str:
        pid = match.group(1)
        info = people_map.get(pid)
        if info is None:
            return pid.replace("-", " ").replace("_", " ").strip()
        name, opaque_ref, status = info
        if storyteller or pid == viewer_id or pid in met_ids or status != "alive":
            return name or pid
        return mask_ref_override or opaque_ref or "someone"

    return unprotect_player_text(PERSON_REF_RE.sub(_repl, text))


def resolve_person_tokens(
    conn: sqlite3.Connection,
    viewer_id: str,
    data: Any,
    *,
    storyteller: bool = False,
    met_ids: set[str] | None = None,
    people_map: dict[str, tuple[str, str, str]] | None = None,
) -> Any:
    """Recursively expand `[[person:<id>]]` tokens across a dict/list/str structure."""
    if met_ids is None or people_map is None:
        met_ids, people_map = load_people_projection_cache(conn, viewer_id)

    def _walk(obj: Any) -> Any:
        if isinstance(obj, dict):
            return {k: _walk(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [_walk(v) for v in obj]
        if isinstance(obj, str):
            return resolve_person_tokens_in_text(
                conn,
                viewer_id,
                obj,
                storyteller=storyteller,
                met_ids=met_ids,
                people_map=people_map,
            )
        return obj

    return _walk(data)
