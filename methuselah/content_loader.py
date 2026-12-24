"""Content directory loader and validator conforming to docs/work-split.md and content/VOCABULARY.md."""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

from methuselah.clock import DEFAULT_START_TIME

KEBAB_ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class ContentValidationError(ValueError):
    """Raised when a content directory fails schema or referential validation."""


def _load_json_dir(directory: Path) -> list[dict[str, Any]]:
    if not directory.exists():
        return []
    items: list[dict[str, Any]] = []
    for path in sorted(directory.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ContentValidationError(f"Invalid JSON in {path}: {exc}") from exc
        if not isinstance(data, dict):
            raise ContentValidationError(f"{path} must contain a single JSON object")
        items.append(data)
    return items


def _check_id(obj: dict[str, Any], kind: str) -> str:
    oid = obj.get("id")
    if not isinstance(oid, str) or not KEBAB_ID_RE.match(oid):
        raise ContentValidationError(
            f"{kind} has invalid id {oid!r}: must be lowercase kebab-case"
        )
    return oid


def load_content_bundle(content_dir: str | Path) -> dict[str, Any]:
    """Load and validate content/ into a self-contained JSON-serializable bundle.

    This bundle is stored inside the save on `new` so later edits to `content/`
    never alter an existing campaign.
    """
    root = Path(content_dir)
    if not root.exists() or not root.is_dir():
        raise ContentValidationError(f"Content directory not found: {root}")

    world_cfg: dict[str, Any] = {}
    world_path = root / "world.json"
    if world_path.exists():
        try:
            world_cfg = json.loads(world_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ContentValidationError(f"Invalid JSON in {world_path}: {exc}") from exc

    opening_cfg: dict[str, Any] | None = None
    opening_path = root / "opening.json"
    if opening_path.exists():
        try:
            opening_cfg = json.loads(opening_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ContentValidationError(f"Invalid JSON in {opening_path}: {exc}") from exc

    places = _load_json_dir(root / "places")
    people = _load_json_dir(root / "people")
    facts = _load_json_dir(root / "facts")
    ships = _load_json_dir(root / "ships")
    situations = _load_json_dir(root / "situations")
    jobs = _load_json_dir(root / "jobs")
    debts = _load_json_dir(root / "debts")
    accounts = _load_json_dir(root / "accounts")
    skills = _load_json_dir(root / "skills")
    courses = _load_json_dir(root / "courses")
    shift_events = _load_json_dir(root / "shift_events")
    common = _load_json_dir(root / "common")
    life_turns = _load_json_dir(root / "life_turns")
    salvage_dir = root / "salvage"
    salvage_cfg: dict[str, Any] = {}
    if salvage_dir.is_dir():
        wm_p = salvage_dir / "water-market.json"
        yl_p = salvage_dir / "yard-lots.json"
        if wm_p.exists():
            salvage_cfg["water_market"] = json.loads(wm_p.read_text(encoding="utf-8"))
        if yl_p.exists():
            salvage_cfg["yard_lots"] = json.loads(yl_p.read_text(encoding="utf-8"))
        salvage_cfg["wrecks"] = _load_json_dir(salvage_dir / "wrecks")

    if not places:
        raise ContentValidationError(f"No place files found in {root / 'places'}")

    place_ids: set[str] = set()
    for p in places:
        pid = _check_id(p, "place")
        if pid in place_ids:
            raise ContentValidationError(f"Duplicate place id: {pid}")
        if not p.get("name"):
            raise ContentValidationError(f"Place {pid} missing name")
        place_ids.add(pid)

    for p in places:
        for ex in p.get("exits", []):
            target = ex.get("to")
            if target not in place_ids:
                raise ContentValidationError(
                    f"Place {p['id']} exit points to unknown place {target!r}"
                )
            if int(ex.get("minutes", 0)) < 0:
                raise ContentValidationError(
                    f"Place {p['id']} exit to {target} has negative minutes"
                )

    fact_ids: set[str] = set()
    for f in facts:
        fid = _check_id(f, "fact")
        if fid in fact_ids:
            raise ContentValidationError(f"Duplicate fact id: {fid}")
        if "statement" not in f and "summary" not in f:
            raise ContentValidationError(f"Fact {fid} missing statement")
        fact_ids.add(fid)

    person_ids: set[str] = set()
    for person in people:
        pid = _check_id(person, "person")
        if pid in person_ids:
            raise ContentValidationError(f"Duplicate person id: {pid}")
        if not person.get("name"):
            raise ContentValidationError(f"Person {pid} missing name")
        home = person.get("home")
        if home and home not in place_ids:
            raise ContentValidationError(f"Person {pid} home {home!r} is not a known place")
        for slot in person.get("schedule", []):
            if slot.get("place") not in place_ids:
                raise ContentValidationError(
                    f"Person {pid} schedule references unknown place {slot.get('place')!r}"
                )
        person_ids.add(pid)

    # Validate initial told_by claims across people (speaker exists, not self, holds fact, acyclic)
    knows_map: dict[str, set[str]] = {
        p["id"]: {k["fact"] for k in p.get("knows", []) if isinstance(k, dict) and k.get("fact")}
        for p in people
    }
    told_edges: dict[tuple[str, str], str] = {}
    for person in people:
        pid = person["id"]
        for know in person.get("knows", []):
            src = str(know.get("source", ""))
            fid = know.get("fact")
            if src.startswith("told_by:"):
                speaker = src.split(":", 1)[1].strip()
                if speaker not in person_ids:
                    raise ContentValidationError(
                        f"Person {pid} knows {fid} from non-existent speaker '{speaker}'"
                    )
                if speaker == pid:
                    raise ContentValidationError(
                        f"Person {pid} cannot know {fid} via told_by self"
                    )
                if fid not in knows_map.get(speaker, set()):
                    raise ContentValidationError(
                        f"Person {pid} knows {fid} from '{speaker}', who does not know {fid}"
                    )
                told_edges[(pid, fid)] = speaker
    for (start_p, fid) in told_edges:
        seen = {start_p}
        cur = told_edges[(start_p, fid)]
        while (cur, fid) in told_edges:
            if cur in seen:
                raise ContentValidationError(f"Cyclic told_by provenance on fact {fid} involving {cur}")
            seen.add(cur)
            cur = told_edges[(cur, fid)]

    ship_ids: set[str] = set()
    for s in ships:
        sid = _check_id(s, "ship")
        if sid in ship_ids:
            raise ContentValidationError(f"Duplicate ship id: {sid}")
        if s.get("kind", "independent") not in ("scheduled", "independent"):
            raise ContentValidationError(f"Ship {sid} has invalid kind {s.get('kind')!r}")
        berth = s.get("berth") or s.get("berth_place") or s.get("berth_place_id")
        if berth and berth not in place_ids:
            raise ContentValidationError(f"Ship {sid} berth {berth!r} is not a known place")
        ship_ids.add(sid)

    situation_ids: set[str] = set()
    for sit in situations:
        sid = _check_id(sit, "situation")
        if sid in situation_ids:
            raise ContentValidationError(f"Duplicate situation id: {sid}")
        ways_in = sit.get("ways_in", [])
        if not isinstance(ways_in, list) or len(ways_in) < 3:
            raise ContentValidationError(
                f"Situation {sid} must define at least 3 ways_in "
                f"(found {len(ways_in) if isinstance(ways_in, list) else 0})"
            )
        situation_ids.add(sid)

    common_ids: set[str] = set()
    for c in common:
        cid = _check_id(c, "common")
        if cid in common_ids:
            raise ContentValidationError(f"Duplicate common knowledge id: {cid}")
        if not c.get("account") or not isinstance(c.get("ask"), list) or not c["ask"]:
            raise ContentValidationError(f"Common knowledge {cid} missing ask or account")
        common_ids.add(cid)

    start_time = world_cfg.get("start_time")
    if not start_time and opening_cfg:
        start_time = opening_cfg.get("start_time") or opening_cfg.get("epoch")
    if not start_time and situations and situations[0].get("starts_at"):
        start_time = situations[0]["starts_at"]
    if not start_time:
        start_time = DEFAULT_START_TIME

    start_place = world_cfg.get("start_place")
    if not start_place and opening_cfg:
        start_place = opening_cfg.get("start_place") or opening_cfg.get("place")
    if not start_place:
        for preferred in ("wanjiru-counter", "docks-counter", "wanjirus-counter", "docks-concourse"):
            if preferred in place_ids:
                start_place = preferred
                break
    if not start_place:
        start_place = places[0]["id"]

    return {
        "start_time": start_time,
        "player_id": world_cfg.get("player_id"),
        "start_place": start_place,
        "currency": world_cfg.get("currency", "scrip"),
        "opening": opening_cfg,
        "places": places,
        "people": people,
        "facts": facts,
        "ships": ships,
        "situations": situations,
        "jobs": jobs or world_cfg.get("jobs", []),
        "debts": debts or world_cfg.get("debts", []),
        "accounts": accounts or world_cfg.get("accounts", []),
        "skills": skills or world_cfg.get("skills", []),
        "courses": courses or world_cfg.get("courses", []),
        "shift_events": shift_events or world_cfg.get("shift_events", []),
        "common": common,
        "life_turns": life_turns,
        "salvage": salvage_cfg,
    }
