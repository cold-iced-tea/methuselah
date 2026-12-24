"""Safe stdlib JSON loaders for public content data under content/.

Never reads content/facts or any resident's private fields (knows, topics,
wants, life, requests, reactions, dialogue replies, or relationship notes).
"""

from __future__ import annotations

import heapq
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

CONTENT_ROOT = Path(__file__).resolve().parents[2] / "content"

DAY_NAMES = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
DAY_TO_INT = {d: i for i, d in enumerate(DAY_NAMES)}

# Only these fields may be read from content/people/*.json.
PUBLIC_PEOPLE_FIELDS = frozenset(
    {"id", "name", "age", "tier", "home", "job", "money", "skills", "relationships", "schedule"}
)

DISTRICT_TO_RING = {
    "docks": "docks",
    "company-decks": "company-decks",
    "inner-rings": "inner",
    "middle-rings": "middle",
    "outer-rings": "outer",
}

SKILL_ALIAS = {
    "cooking": "galley-craft",
    "dock-loading": "cargo-handling",
    "cargo-ops": "cargo-handling",
    "deck-work": "zero-g-rigging",
    "hull-repair": "hull-and-seals",
    "maintenance": "bot-maintenance",
    "medical-tech": "spin-ward-care",
    "records": "civic-records",
    "civic-law": "civic-records",
    "accounting": "manifest-and-ledger",
    "inspection": "hull-and-seals",
    "brokerage": "brokerage-and-escrow",
    "claims-law": "brokerage-and-escrow",
    "courier": "courier-craft",
    "errands": "station-stewardship",
    "piloting": "zero-g-rigging",
    "prospecting": "vacuum-operations",
    "management": "manifest-and-ledger",
    "negotiation": "brokerage-and-escrow",
    "politics": "civic-records",
}


def parse_hhmm(value: str) -> int:
    """Parse 'HH:MM' (including '24:00') into minutes since midnight."""
    h, m = value.split(":")
    return int(h) * 60 + int(m)


def parse_duration_days(value: str | None) -> int:
    """Parse durations like '9w', '14d', '18w' into integer days."""
    if not value:
        return 21
    s = value.strip().lower()
    if s.endswith("w"):
        return int(s[:-1]) * 7
    if s.endswith("d"):
        return int(s[:-1])
    return int(s)


@dataclass(slots=True)
class PlaceDef:
    id: str
    name: str
    ring: str
    district: str
    kind: str
    gravity_g: float
    open_days: int  # 7-bit mask (mon=bit 0)
    open_from: int  # minute of day
    open_to: int  # minute of day (1440 for 24:00)
    exits: tuple[tuple[str, int], ...]
    tags: tuple[str, ...]


@dataclass(slots=True)
class SkillDef:
    id: str
    name: str
    family: str
    apprentice_fee: int
    masters: tuple[str, ...]


@dataclass(slots=True)
class JobDef:
    id: str
    title: str
    employer_id: str
    location_id: str
    pay: int
    duration_hours: int
    skill_id: str
    difficulty: int
    includes_meal: bool


@dataclass(slots=True)
class ShipDef:
    id: str
    name: str
    kind: str
    berth: str
    yard: str
    route: str
    cycle_days: int
    next_departure: str
    voyage_days: int
    dock_stay_days: int
    crew: tuple[tuple[str, str | None], ...]
    open_berths: tuple[tuple[str, int, int], ...]  # (role, pay, voyage_days)


@dataclass(slots=True)
class ResidentDef:
    id: str
    name: str
    age: int
    tier: str
    home: str
    job_title: str | None
    job_place: str | None
    job_pay: int
    money: int
    skills: tuple[str, ...]
    relationships: tuple[tuple[str, str, int], ...]  # (to, kind, trust)
    work_from: int
    work_to: int
    sleep_from: int
    sleep_to: int


@dataclass(slots=True)
class ContentBundle:
    places: dict[str, PlaceDef]
    travel_minutes: dict[str, dict[str, int]]
    skills: dict[str, SkillDef]
    jobs: dict[str, JobDef]
    ships: dict[str, ShipDef]
    residents: list[ResidentDef]


def _days_mask(days: list[str] | None) -> int:
    if not days:
        return 0b1111111
    mask = 0
    for d in days:
        idx = DAY_TO_INT.get(d.lower()[:3])
        if idx is not None:
            mask |= 1 << idx
    return mask


def _compute_all_pairs_travel(places: dict[str, PlaceDef]) -> dict[str, dict[str, int]]:
    dist_map: dict[str, dict[str, int]] = {}
    for src in places:
        dists: dict[str, int] = {src: 0}
        pq: list[tuple[int, str]] = [(0, src)]
        while pq:
            cost, node = heapq.heappop(pq)
            if cost > dists.get(node, 10**9):
                continue
            pdef = places.get(node)
            if not pdef:
                continue
            for nxt, w in pdef.exits:
                nc = cost + w
                if nc < dists.get(nxt, 10**9):
                    dists[nxt] = nc
                    heapq.heappush(pq, (nc, nxt))
        dist_map[src] = dists
    return dist_map


def _load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _extract_schedule_windows(schedule: list[dict[str, Any]]) -> tuple[int, int, int, int]:
    """Infer generic sleep and work hour windows without exposing activity text."""
    sleep_from, sleep_to = 22 * 60, 6 * 60
    work_from, work_to = 8 * 60, 16 * 60
    found_sleep = False
    found_work = False
    for entry in schedule:
        raw_from = entry.get("from")
        raw_to = entry.get("to")
        if not raw_from or not raw_to:
            continue
        f_min = parse_hhmm(raw_from)
        t_min = parse_hhmm(raw_to)
        # Only inspect seen_as/activity words to classify block kind (never stored or emitted)
        hint = (entry.get("seen_as") or entry.get("activity") or "").lower()
        if not found_sleep and ("sleep" in hint or "off watch" in hint or "bunk" in hint):
            if f_min < 12 * 60 and t_min <= 12 * 60:
                sleep_to = t_min
                found_sleep = True
        elif not found_work and t_min > f_min and (t_min - f_min) >= 180:
            if "transit" not in hint and "sleep" not in hint and "off watch" not in hint:
                work_from = f_min
                work_to = min(t_min, f_min + 8 * 60)
                found_work = True
    if sleep_to >= 240:
        sleep_from = (sleep_to - 8 * 60) % 1440
    return work_from, work_to, sleep_from, sleep_to


def load_content(root: Path | None = None) -> ContentBundle:
    base = root or CONTENT_ROOT

    places: dict[str, PlaceDef] = {}
    for p in sorted((base / "places").glob("*.json")):
        d = _load_json(p)
        oh = d.get("open_hours") or {}
        tags = tuple(d.get("tags") or ())
        district = str(d.get("district") or "docks")
        exits = tuple((str(e["to"]), int(e["minutes"])) for e in d.get("exits") or [])
        places[d["id"]] = PlaceDef(
            id=d["id"],
            name=d["name"],
            ring=DISTRICT_TO_RING.get(district, district),
            district=district,
            kind=tags[0] if tags else "place",
            gravity_g=float(d.get("gravity_g", 0.03)),
            open_days=_days_mask(oh.get("days")),
            open_from=parse_hhmm(oh.get("from", "00:00")),
            open_to=parse_hhmm(oh.get("to", "24:00")),
            exits=exits,
            tags=tags,
        )

    travel_minutes = _compute_all_pairs_travel(places)

    skills: dict[str, SkillDef] = {}
    for p in sorted((base / "skills").glob("*.json")):
        d = _load_json(p)
        masters = tuple(str(m["person_id"]) for m in d.get("masters") or [] if m.get("person_id"))
        skills[d["id"]] = SkillDef(
            id=d["id"],
            name=d["name"],
            family=str(d.get("family") or "general"),
            apprentice_fee=int(d.get("apprentice_fee", 200)),
            masters=masters,
        )

    jobs: dict[str, JobDef] = {}
    for p in sorted((base / "jobs").glob("*.json")):
        d = _load_json(p)
        jobs[d["id"]] = JobDef(
            id=d["id"],
            title=d["title"],
            employer_id=str(d.get("employer_id") or ""),
            location_id=str(d.get("location_id") or ""),
            pay=int(d.get("pay", 32)),
            duration_hours=int(d.get("duration_hours", 4)),
            skill_id=str(d.get("skill_id") or "cargo-handling"),
            difficulty=int(d.get("difficulty", 1)),
            includes_meal=bool(d.get("includes_meal", False)),
        )

    ships: dict[str, ShipDef] = {}
    for p in sorted((base / "ships").glob("*.json")):
        d = _load_json(p)
        tt = d.get("timetable")
        dc = d.get("departure_conditions")
        berths = d.get("berths") or []
        default_voyage = 42
        open_berths: list[tuple[str, int, int]] = []
        for b in berths:
            vd = parse_duration_days(b.get("voyage_duration"))
            default_voyage = vd
            if b.get("status") == "open":
                open_berths.append((str(b.get("role", "hand")), int(b.get("pay", 800)), vd))
        if tt:
            cycle_days = int(tt.get("cycle_days", 90))
            next_dep = str(tt.get("next_departure", "2260-08-21T08:00"))
            voyage_days = parse_duration_days(tt.get("outbound_duration"))
            dock_stay = int(tt.get("dock_stay_days", 14))
        else:
            next_dep = str((dc or {}).get("target_departure", "2260-08-20T08:00"))
            voyage_days = default_voyage
            dock_stay = 14 if d.get("kind") == "independent" else 10
            cycle_days = voyage_days + dock_stay
        crew = tuple(
            (str(c.get("role", "crew")), c.get("person"))
            for c in d.get("crew") or []
        )
        ships[d["id"]] = ShipDef(
            id=d["id"],
            name=d["name"],
            kind=str(d.get("kind", "independent")),
            berth=str(d.get("berth", "berths-north")),
            yard=str(d.get("yard", "repair-yard")),
            route=str(d.get("route", "")),
            cycle_days=cycle_days,
            next_departure=next_dep,
            voyage_days=voyage_days,
            dock_stay_days=dock_stay,
            crew=crew,
            open_berths=tuple(open_berths),
        )

    residents: list[ResidentDef] = []
    for p in sorted((base / "people").glob("*.json")):
        raw = _load_json(p)
        d = {k: raw[k] for k in PUBLIC_PEOPLE_FIELDS if k in raw}
        job = d.get("job") or {}
        mapped_skills: list[str] = []
        for s in d.get("skills") or []:
            sid = s if s in skills else SKILL_ALIAS.get(s, s)
            if sid in skills and sid not in mapped_skills:
                mapped_skills.append(sid)
        # Keep only (to, kind, trust) — deliberately drop private relationship notes.
        rels = tuple(
            (str(r["to"]), str(r.get("kind", "acquaintance")), int(r.get("trust", 0)))
            for r in d.get("relationships") or []
            if r.get("to")
        )
        wf, wt, sf, st = _extract_schedule_windows(d.get("schedule") or [])
        residents.append(
            ResidentDef(
                id=str(d["id"]),
                name=str(d["name"]),
                age=int(d.get("age", 30)),
                tier=str(d.get("tier", "minor")),
                home=str(d.get("home", "old-company-decks-3")),
                job_title=job.get("title"),
                job_place=job.get("place"),
                job_pay=int(job.get("pay") or 0),
                money=int(d.get("money") or 0),
                skills=tuple(mapped_skills),
                relationships=rels,
                work_from=wf,
                work_to=wt,
                sleep_from=sf,
                sleep_to=st,
            )
        )

    return ContentBundle(
        places=places,
        travel_minutes=travel_minutes,
        skills=skills,
        jobs=jobs,
        ships=ships,
        residents=residents,
    )
