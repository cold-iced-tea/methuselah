"""The player's games: one folder each, kept in the user's data folder and never in the repository.

    <data>/methuselah/saves/<id>/game.db      the engine's save
    <data>/methuselah/saves/<id>/story.jsonl  the text the player has seen
    <data>/methuselah/saves/<id>/meta.json    name, last played, preferences
    <data>/methuselah/put-away/<id>/          games the player put away; nothing is ever deleted
    <data>/methuselah/feedback.md             notes written with the feedback key
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import time
from pathlib import Path
from typing import Any

from methuselah.engine import Engine

CONTENT = Path(__file__).resolve().parents[2] / "content"
_ID = re.compile(r"^[a-z0-9-]{6,60}$")


def data_dir() -> Path:
    override = os.environ.get("METHUSELAH_DATA")
    if override:
        return Path(override).expanduser()
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "Methuselah"
    base = os.environ.get("XDG_DATA_HOME") or "~/.local/share"
    return Path(base).expanduser() / "methuselah"


class Saves:
    def __init__(self, root: Path | None = None) -> None:
        self.root = Path(root) if root else data_dir()
        self.dir = self.root / "saves"
        self.away = self.root / "put-away"
        self.dir.mkdir(parents=True, exist_ok=True)

    def folder(self, save_id: str) -> Path:
        if not _ID.match(str(save_id)):
            raise KeyError("No such game.")
        path = self.dir / save_id
        if not (path / "game.db").is_file():
            raise KeyError("No such game.")
        return path

    def listing(self) -> list[dict[str, Any]]:
        out = []
        for path in self.dir.iterdir():
            if not (path / "game.db").is_file() or not (path / "meta.json").is_file():
                continue
            try:
                meta = json.loads((path / "meta.json").read_text("utf-8"))
            except ValueError:
                meta = {}
            out.append({"id": path.name, "name": meta.get("name") or path.name, "time": meta.get("time"), "place": meta.get("place"),
                        "money": meta.get("money"), "played": meta.get("played") or 0, "started": meta.get("started") or 0})
        out.sort(key=lambda m: -float(m["played"]))
        return out

    def _free_name(self, wanted: str) -> str:
        name = " ".join(str(wanted or "").split())[:60] or "First life"
        have = {m["name"] for m in self.listing()}
        if name not in have:
            return name
        n = 2
        while f"{name} {n}" in have:
            n += 1
        return f"{name} {n}"

    def create(self, name: str = "", *, player: str = "", seed: int | None = None) -> str:
        """Start a new life in its own folder. Older games are not touched."""
        label = self._free_name(name or player)
        slug = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")[:30] or "life"
        save_id = f"{slug}-{secrets.token_hex(3)}"
        building = self.dir / f".new-{save_id}"
        building.mkdir()
        try:
            eng = Engine(building / "game.db")
            try:
                eng.new_campaign(
                    seed=seed if seed is not None else secrets.randbelow(2**31 - 1) + 1, content_dir=CONTENT, clock_mode="test",
                    player_name=" ".join(player.split())[:60] or None, sealed=True,
                )
                start = eng._current_time()
            finally:
                eng.close()
            opening = json.loads((CONTENT / "opening.json").read_text("utf-8")).get("text", "")
            now = time.time()
            meta = {"name": label, "started": now, "played": now, "time": start, "opening": opening, "prefs": {}}
            (building / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), "utf-8")
            building.replace(self.dir / save_id)
        except BaseException:
            shutil.rmtree(building, ignore_errors=True)
            raise
        return save_id

    def rename(self, save_id: str, name: str) -> None:
        path = self.folder(save_id) / "meta.json"
        meta = json.loads(path.read_text("utf-8"))
        meta["name"] = " ".join(str(name).split())[:60] or meta.get("name")
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=1), "utf-8")
        tmp.replace(path)

    def put_away(self, save_id: str) -> Path:
        """Take a game off the list. The files are moved, not deleted."""
        src = self.folder(save_id)
        self.away.mkdir(parents=True, exist_ok=True)
        dst = self.away / src.name
        src.replace(dst)
        return dst

    def feedback(self, text: str, context: dict[str, Any]) -> Path:
        path = self.root / "feedback.md"
        out = [f"## {time.strftime('%Y-%m-%d %H:%M')}: {context.get('game')}", "", *[f"> {x}" for x in text.strip().splitlines()], ""]
        out.append(f"Game time {context.get('time')}, at {context.get('place')}. Save `{context.get('save')}`.")
        if context.get("log"):
            out += ["", "Last on screen:", "", *[f"- {x}" for x in context["log"]]]
        if context.get("actions"):
            out += ["", "Last actions:", "", *[f"- `{x}`" for x in context["actions"]]]
        with path.open("a", encoding="utf-8") as fh:
            fh.write("\n".join(out) + "\n\n")
        return path
