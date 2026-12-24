"""Lossless deduplicated + gzip-compressed archive for storyteller prompts.

Replaces storing multi-megabyte repeated prompt prefixes in session JSON files.
Every storyteller prompt is split into logical `\n\n`-separated blocks, each block
is deduplicated by SHA-256 content hash across the entire session (so static
guides, command protocols, secret policies, and unchanged `<STORYTELLER_NOTES>`
or `<SCENE>` blocks are stored only once), and the resulting archive is written
with gzip compression (`.prompts.json.gz`).

`reconstruct_prompt()` reproduces any call's exact prompt string bit-for-bit.
"""

from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path
from typing import Any


class CompressedPromptArchive:
    """In-memory builder and reader for deduplicated, gzip-compressed prompts."""

    def __init__(self, session_id: str) -> None:
        self.session_id = session_id
        self.blocks: dict[str, str] = {}
        self.calls: list[dict[str, Any]] = []

    def add_prompt(
        self,
        *,
        turn: int,
        round_idx: int,
        format_attempt: int,
        prompt: str,
        raw_response: str | None = None,
    ) -> dict[str, Any]:
        """Deduplicate a prompt by block hash and return a compact reference record."""
        parts = prompt.split("\n\n")
        block_refs: list[str] = []
        for part in parts:
            digest = hashlib.sha256(part.encode("utf-8")).hexdigest()[:16]
            if digest not in self.blocks:
                self.blocks[digest] = part
            block_refs.append(digest)

        prompt_sha = hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:16]
        call_index = len(self.calls)
        entry: dict[str, Any] = {
            "call_index": call_index,
            "turn": turn,
            "round": round_idx,
            "format_attempt": format_attempt,
            "prompt_sha256": prompt_sha,
            "prompt_chars": len(prompt),
            "block_refs": block_refs,
        }
        if raw_response is not None:
            entry["raw_response"] = raw_response
        self.calls.append(entry)
        return {
            "call_index": call_index,
            "prompt_sha256": prompt_sha,
            "prompt_chars": len(prompt),
        }

    def reconstruct_prompt(self, call_index: int) -> str:
        """Reconstruct the exact original prompt string bit-for-bit."""
        entry = self.calls[call_index]
        text = "\n\n".join(self.blocks[ref] for ref in entry["block_refs"])
        got_sha = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
        if got_sha != entry["prompt_sha256"]:
            raise ValueError(
                f"Prompt checksum mismatch for call {call_index}: "
                f"expected {entry['prompt_sha256']}, got {got_sha}"
            )
        return text

    def to_dict(self) -> dict[str, Any]:
        return {
            "format": "methuselah-prompt-archive-v1",
            "session_id": self.session_id,
            "unique_blocks": len(self.blocks),
            "total_calls": len(self.calls),
            "blocks": self.blocks,
            "calls": self.calls,
        }

    def save_gzip(self, path: Path) -> int:
        """Write archive as gzip-compressed JSON and return compressed file size in bytes."""
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = json.dumps(self.to_dict(), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        with gzip.open(path, "wb", compresslevel=6) as f:
            f.write(raw)
        return path.stat().st_size

    @classmethod
    def load_gzip(cls, path: Path) -> CompressedPromptArchive:
        with gzip.open(path, "rb") as f:
            data = json.loads(f.read().decode("utf-8"))
        arch = cls(session_id=str(data.get("session_id") or ""))
        arch.blocks = dict(data.get("blocks") or {})
        arch.calls = list(data.get("calls") or [])
        return arch
