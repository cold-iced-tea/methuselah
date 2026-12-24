"""Deterministic stand-in for methuselah.society.api.Station.

Matches the exact boundary specified in docs/living-station.md so tools/watch can
be built, tested, and measured before the real simulation package is merged.
Never reads content/facts or any private/secret person fields.
"""

from __future__ import annotations

import hashlib
import json
import random
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTENT_DIR = REPO_ROOT / "content"

DEFAULT_START = "2260-08-14T06:50:00Z"

# Map content/places districts into the visual ring layout from docs/world-bible.md.
DISTRICT_TO_RING = {
    "outer-rings": "outer-rings",
    "middle-rings": "middle-rings",
    "inner-rings": "inner-rings",
    "company-decks": "company-decks",
    "docks": "docks",
    "occator": "occator",
}

PLACE_KIND_OVERRIDES = {
    "air-plant-annex": "utility",
    "berth-14": "berth",
    "berths-north": "berth",
    "civic-registry": "civic",
    "claims-exchange": "market",
    "clinic-spinning-ward": "clinic",
    "docks-concourse": "hub",
    "hiring-hall": "market",
    "inner-rings-commons": "residential",
    "middle-rings-plaza": "residential",
    "old-company-decks-1": "residential",
    "old-company-decks-3": "residential",
    "outer-rings-terrace": "residential",
    "port-office": "civic",
    "repair-yard": "industrial",
    "tram-gate-occator": "industrial",
    "wanjiru-counter": "leisure",
}

# Fallback places if content/ is unavailable.
FALLBACK_PLACES = [
    {"id": "outer-rings-terrace", "name": "Outer Rings Terrace", "ring": "outer-rings", "kind": "residential"},
    {"id": "middle-rings-plaza", "name": "Middle Rings Plaza", "ring": "middle-rings", "kind": "residential"},
    {"id": "civic-registry", "name": "Civic Registry", "ring": "middle-rings", "kind": "civic"},
    {"id": "clinic-spinning-ward", "name": "Spinning Ward Clinic", "ring": "middle-rings", "kind": "clinic"},
    {"id": "inner-rings-commons", "name": "Inner Rings Commons", "ring": "inner-rings", "kind": "residential"},
    {"id": "air-plant-annex", "name": "Air Plant Annex", "ring": "inner-rings", "kind": "utility"},
    {"id": "old-company-decks-1", "name": "Old Company Decks, Deck 1", "ring": "company-decks", "kind": "residential"},
    {"id": "old-company-decks-3", "name": "Old Company Decks, Deck 3", "ring": "company-decks", "kind": "residential"},
    {"id": "docks-concourse", "name": "Docks Concourse", "ring": "docks", "kind": "hub"},
    {"id": "hiring-hall", "name": "Hiring Hall", "ring": "docks", "kind": "market"},
    {"id": "claims-exchange", "name": "Claims Exchange", "ring": "docks", "kind": "market"},
    {"id": "port-office", "name": "Port Office", "ring": "docks", "kind": "civic"},
    {"id": "repair-yard", "name": "Repair Yard", "ring": "docks", "kind": "industrial"},
    {"id": "wanjiru-counter", "name": "Wanjiru's Counter", "ring": "docks", "kind": "leisure"},
    {"id": "berths-north", "name": "North Berths", "ring": "docks", "kind": "berth"},
    {"id": "berth-14", "name": "Berth 14", "ring": "docks", "kind": "berth"},
    {"id": "tram-gate-occator", "name": "Occator Tram Gate", "ring": "occator", "kind": "industrial"},
]

# Naming pools drawn from the world bible's ancestry waves (African, South Asian, and mixed Belt).
GIVEN_NAMES = (
    "Amina", "Kofi", "Priya", "Tunde", "Zainab", "Rohan", "Nadia", "Chuka",
    "Meera", "Seyi", "Farah", "Arjun", "Wanjiru", "Idris", "Kavita", "Bram",
    "Laila", "Olu", "Sana", "Dev", "Tariq", "Ananya", "Yemi", "Sonia",
    "Kwame", "Neha", "Darius", "Hana", "Rafi", "Tessa", "Malik", "Ines",
    "Vikram", "Asha", "Jude", "Kenza", "Nikhil", "Binta", "Gideon", "Mira",
    "Soren", "Palesa", "Imran", "Lina", "Ade", "Tanvi", "Femi", "Oona",
)

FAMILY_NAMES = (
    "Okafor", "Bhatt", "Mensah", "Rao", "Abebe", "Deshmukh", "Ndiaye", "Keller",
    "Soro", "Achebe", "Haddad", "Patel", "Nwosu", "Vermeer", "Taleb", "Nair",
    "Kwame", "Solis", "Venkataraman", "Lindqvist", "Osei", "Iyer", "Diallo", "Barrow",
    "Maki", "Gupta", "Amadi", "Rahman", "Castellanos", "Sorensen", "Kulkarni", "Bello",
    "Choudhury", "Mbeki", "Hassan", "Reddy", "Boateng", "Sharma", "Kamara", "Silva",
)

AMBITIONS = (
    "Save enough for a berth outbound",
    "Buy into a small salvage share",
    "Move from the Inner Rings to Middle Rings",
    "Pay off a deck-pod loan before interest compounds",
    "Train up to supervisor grade at Occator",
    "Keep a steady shift and send scrip home",
    "Open a repair bench near the docks",
    "Qualify for a spinning-ward contract",
    "Build a reserve against air-tax hikes",
    "Stay close to crew and keep the ship flying",
)

EMPLOYER_TEMPLATES = (
    ("occator-ice", "Occator Ice Authority", "tram-gate-occator", 118, 0.24),
    ("air-public-works", "Ceres Air & Water Works", "air-plant-annex", 64, 0.08),
    ("port-authority", "Ceres Port Authority", "port-office", 72, 0.09),
    ("north-stevedores", "North Berth Stevedores", "docks-concourse", 38, 0.14),
    ("solis-repair", "Solis Hull & Seal Yard", "repair-yard", 68, 0.09),
    ("claims-syndicate", "Belt Claims Exchange", "claims-exchange", 76, 0.07),
    ("hiring-coop", "Docks Hiring Hall Co-op", "hiring-hall", 48, 0.06),
    ("spinning-clinic", "Spinning Ward Clinic", "clinic-spinning-ward", 56, 0.06),
    ("civic-registry-office", "Civic Registry", "civic-registry", 88, 0.05),
    ("wanjiru-noodles", "Wanjiru's Noodle Counter", "wanjiru-counter", 42, 0.05),
    ("company-decks-leasing", "Old Company Decks", "old-company-decks-1", 40, 0.07),
)

FALLBACK_SHIPS = (
    ("cinnabar-express", "Cinnabar Express", "berths-north", 180, 420),
    ("iron-lantern", "Iron Lantern", "berths-north", 240, 600),
    ("patient-margin", "Patient Margin", "berth-14", 300, 720),
    ("salt-ledger", "Salt Ledger", "berths-north", 210, 480),
    ("second-thought", "Second Thought", "berths-north", 150, 360),
    ("veridian-loop", "Veridian Loop", "berths-north", 270, 540),
)

LEISURE_PLACES = (
    "wanjiru-counter",
    "docks-concourse",
    "middle-rings-plaza",
    "inner-rings-commons",
    "outer-rings-terrace",
)

HOME_PLACES = (
    ("outer-rings-terrace", 0.16, 48),
    ("middle-rings-plaza", 0.28, 30),
    ("inner-rings-commons", 0.26, 20),
    ("old-company-decks-1", 0.14, 15),
    ("old-company-decks-3", 0.16, 12),
)

SKILLS = (
    "ice-ops", "eva-rigging", "hull-welding", "air-systems",
    "manifest-clerking", "medical-tech", "claims-law", "loading", "hospitality",
)

TRANSIT_MINUTES = 22
TRAVEL_SPEED_THRESHOLD = 18


def _parse_iso(ts: str) -> datetime:
    cleaned = ts.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _format_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _stable_hash(seed: int, key: str) -> int:
    digest = hashlib.blake2b(f"{seed}:{key}".encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(digest, "big")


def _load_places() -> list[dict[str, Any]]:
    places_dir = CONTENT_DIR / "places"
    if not places_dir.is_dir():
        return [dict(p) for p in FALLBACK_PLACES]
    out: list[dict[str, Any]] = []
    for path in sorted(places_dir.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        pid = data.get("id")
        if not pid:
            continue
        district = data.get("district", "docks")
        ring = DISTRICT_TO_RING.get(district, "docks")
        if pid == "tram-gate-occator":
            ring = "occator"
        kind = PLACE_KIND_OVERRIDES.get(pid, "district")
        out.append({
            "id": pid,
            "name": data.get("name", pid),
            "ring": ring,
            "kind": kind,
        })
    return out if out else [dict(p) for p in FALLBACK_PLACES]


def _load_public_named_residents(valid_places: set[str]) -> list[dict[str, Any]]:
    """Load strictly public identity/job/home/money/skills/ties from content/people.

    Never reads knows, facts, or secret fields.
    """
    people_dir = CONTENT_DIR / "people"
    if not people_dir.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for path in sorted(people_dir.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        pid = data.get("id")
        name = data.get("name")
        if not pid or not name:
            continue
        home = data.get("home")
        if home not in valid_places:
            home = "middle-rings-plaza"
        job = data.get("job") or {}
        job_place = job.get("place")
        if job_place not in valid_places:
            job_place = None
        # Only take plain numeric savings if present.
        raw_money = data.get("money", 350)
        savings = int(raw_money) if isinstance(raw_money, (int, float)) else 350
        raw_skills = data.get("skills") or {}
        skills: dict[str, int] = {}
        if isinstance(raw_skills, dict):
            for sk, val in raw_skills.items():
                if isinstance(sk, str) and isinstance(val, (int, float)):
                    skills[sk] = max(0, min(5, int(val)))
        elif isinstance(raw_skills, list):
            for sk in raw_skills:
                if isinstance(sk, str):
                    skills[sk] = 2
        # Public relationship targets only (never private opinions/secrets).
        ties: list[str] = []
        raw_rels = data.get("relationships") or {}
        if isinstance(raw_rels, dict):
            for target_id in sorted(raw_rels.keys()):
                if isinstance(target_id, str):
                    ties.append(target_id)
        elif isinstance(raw_rels, list):
            for item in raw_rels:
                if isinstance(item, dict) and isinstance(item.get("person"), str):
                    ties.append(item["person"])
                elif isinstance(item, str):
                    ties.append(item)
        out.append({
            "id": pid,
            "name": name,
            "home": home,
            "job_place": job_place,
            "job_title": job.get("title") or "Resident",
            "savings": max(0, savings),
            "skills": skills,
            "ties": ties[:6],
        })
    return out


def _load_ship_templates() -> list[tuple[str, str, str, int, int]]:
    ships_dir = CONTENT_DIR / "ships"
    if not ships_dir.is_dir():
        return list(FALLBACK_SHIPS)
    out: list[tuple[str, str, str, int, int]] = []
    for idx, path in enumerate(sorted(ships_dir.glob("*.json"))):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        sid = data.get("id")
        if not sid:
            continue
        berth = data.get("berth") or "berths-north"
        dock_hours = 6 + (idx % 4) * 3
        trip_hours = 24 + (idx % 3) * 18
        out.append((sid, data.get("name", sid), berth, dock_hours * 60, trip_hours * 60))
    return out if out else list(FALLBACK_SHIPS)


def _median_int(values: list[int]) -> int:
    if not values:
        return 0
    s = sorted(values)
    n = len(s)
    mid = n // 2
    if n % 2:
        return s[mid]
    return (s[mid - 1] + s[mid]) // 2


def _top_tenth_share(values: list[int]) -> float:
    if not values:
        return 0.0
    total = sum(v for v in values if v > 0)
    if total <= 0:
        return 0.0
    s = sorted((v for v in values if v > 0), reverse=True)
    k = max(1, len(s) // 10)
    return round(sum(s[:k]) / total, 4)


class Station:
    """Stand-in living station matching docs/living-station.md."""

    def __init__(self, state: dict[str, Any]) -> None:
        self._state = state
        self._start_dt = _parse_iso(state["start"])
        self._place_ids = {p["id"] for p in state["places"]}
        self._place_by_id = {p["id"]: p for p in state["places"]}
        self._employer_by_id = {e["id"]: e for e in state["employers"]}
        self._person_index = {p["id"]: i for i, p in enumerate(state["people"])}
        self._cpu_seconds = float(state.get("cpu_seconds", 0.0))

    @classmethod
    def new(cls, seed: int = 1, residents: int = 500, start: str = DEFAULT_START) -> "Station":
        if residents < 1:
            raise ValueError("residents must be >= 1")
        rng = random.Random(seed)
        places = _load_places()
        valid_places = {p["id"] for p in places}
        place_to_employer: dict[str, str] = {}

        employers: list[dict[str, Any]] = []
        for eid, ename, eplace, wage, weight in EMPLOYER_TEMPLATES:
            if eplace not in valid_places:
                eplace = places[0]["id"]
            target_staff = max(2, int(round(residents * weight)))
            cash = max(15000, target_staff * wage * 22)
            employers.append({
                "id": eid,
                "name": ename,
                "place": eplace,
                "staff": 0,
                "target_staff": target_staff,
                "openings": 0,
                "wage": wage,
                "cash": cash,
                "status": "open",
            })
            place_to_employer.setdefault(eplace, eid)

        # Named residents first (strictly public fields).
        named = _load_public_named_residents(valid_places)
        people: list[dict[str, Any]] = []
        used_ids: set[str] = set()

        for raw in named[:residents]:
            pid = raw["id"]
            used_ids.add(pid)
            shift_start = rng.choice((6, 7, 8, 14, 22))
            emp_id = place_to_employer.get(raw["job_place"]) if raw["job_place"] else None
            work_place = raw["job_place"] if emp_id else None
            people.append({
                "id": pid,
                "name": raw["name"],
                "home": raw["home"],
                "employer": emp_id,
                "work_place": work_place,
                "job_title": raw["job_title"] if emp_id else "Seeking work",
                "savings": raw["savings"],
                "shift_start": shift_start,
                "shift_len": 8,
                "health": rng.randint(78, 100),
                "ambition": rng.choice(AMBITIONS),
                "skills": raw["skills"] or {rng.choice(SKILLS): rng.randint(250, 700)},
                "ties": raw["ties"],
                "leisure_place": rng.choice([p for p in LEISURE_PLACES if p in valid_places]),
                "rent": next((r for hp, _, r in HOME_PLACES if hp == raw["home"]), 20),
                "loan": 0,
                "age": rng.randint(20, 62),
                "written": True,
                "reasons": [
                    {
                        "day": 0,
                        "reason": (
                            f"Kept current post at {work_place}; steady shift covers deck rent."
                            if emp_id
                            else "Watching the Hiring Hall; no matching opening yet."
                        ),
                    }
                ],
                "ship_id": None,
                "phase": rng.randint(0, 59),
            })

        # Fill remaining population from world-bible naming pools.
        home_choices = [hp for hp, _, _ in HOME_PLACES if hp in valid_places]
        home_weights = [w for hp, w, _ in HOME_PLACES if hp in valid_places]
        emp_ids = [e["id"] for e in employers]
        emp_weights = [e["target_staff"] for e in employers]
        emp_map = {e["id"]: e for e in employers}
        valid_leisure = [p for p in LEISURE_PLACES if p in valid_places]
        used_names = {p["name"].lower() for p in people}

        remaining = residents - len(people)
        for i in range(remaining):
            pid = f"res-{i + 1:05d}"
            while pid in used_ids:
                pid = f"{pid}x"
            used_ids.add(pid)
            name = f"{rng.choice(GIVEN_NAMES)} {rng.choice(FAMILY_NAMES)}"
            for _ in range(12):
                if name.lower() not in used_names:
                    break
                name = f"{rng.choice(GIVEN_NAMES)} {rng.choice(FAMILY_NAMES)}"
            used_names.add(name.lower())
            home = rng.choices(home_choices, weights=home_weights, k=1)[0]
            rent = next((r for hp, _, r in HOME_PLACES if hp == home), 20)
            employed = rng.random() < 0.86
            if employed:
                emp_id = rng.choices(emp_ids, weights=emp_weights, k=1)[0]
                work_place = emp_map[emp_id]["place"]
                job_title = f"Shift hand, {emp_map[emp_id]['name']}"
            else:
                emp_id = None
                work_place = None
                job_title = "Seeking work"
            # Right-skewed savings (no cap/evening out).
            roll = rng.random()
            if roll < 0.12:
                savings = rng.randint(10, 140)
            elif roll < 0.82:
                savings = rng.randint(150, 950)
            elif roll < 0.97:
                savings = rng.randint(950, 4200)
            else:
                savings = rng.randint(4200, 28000)
            shift_start = rng.choices((6, 7, 8, 14, 22), weights=(3, 2, 2, 3, 2), k=1)[0]
            loan = rng.randint(120, 600) if rng.random() < 0.14 else 0
            people.append({
                "id": pid,
                "name": name,
                "home": home,
                "employer": emp_id,
                "work_place": work_place,
                "job_title": job_title,
                "savings": savings,
                "shift_start": shift_start,
                "shift_len": 8,
                "health": rng.randint(68, 100),
                "ambition": rng.choice(AMBITIONS),
                "skills": {rng.choice(SKILLS): rng.randint(150, 800)},
                "ties": [],
                "leisure_place": rng.choice(valid_leisure),
                "rent": rent,
                "loan": loan,
                "age": rng.randint(18, 58),
                "written": False,
                "reasons": [
                    {
                        "day": 0,
                        "reason": (
                            f"Working at {emp_map[emp_id]['name']} ({emp_map[emp_id]['wage']} scrip/day vs {rent} rent)."
                            if emp_id
                            else f"Checking Hiring Hall boards; savings cover {max(1, savings // max(1, rent + 10))} days."
                        ),
                    }
                ],
                "ship_id": None,
                "phase": rng.randint(0, 59),
            })

        # Assign a few symmetric local ties among generated people.
        total_p = len(people)
        named_ids = {p["id"] for p in named[:residents]}
        for idx, person in enumerate(people):
            if not person["ties"] and total_p > 1:
                t1 = people[(idx + 1) % total_p]["id"]
                t2 = people[(idx + 7) % total_p]["id"]
                person["ties"] = [t1] if total_p == 2 else [t1, t2]
            else:
                person["ties"] = [t for t in person["ties"] if t in used_ids or t in named_ids]

        # Ships & crew assignment.
        ship_templates = _load_ship_templates()
        ships: list[dict[str, Any]] = []
        berth_people = [p for p in people if p["work_place"] in ("berths-north", "berth-14", "docks-concourse")]
        cursor = 0
        for s_idx, (sid, sname, berth, dock_min, away_min) in enumerate(ship_templates):
            if berth not in valid_places:
                berth = "berths-north" if "berths-north" in valid_places else places[0]["id"]
            crew: list[str] = []
            for _ in range(min(4, max(1, len(berth_people) // max(1, len(ship_templates))))):
                if cursor < len(berth_people):
                    crew.append(berth_people[cursor]["id"])
                    berth_people[cursor]["ship_id"] = sid
                    cursor += 1
            # Stagger initial cycle offsets so ships are visibly docked, outbound, away, and inbound.
            cycle = dock_min + 120 + away_min + 120
            offset = (s_idx * cycle // max(1, len(ship_templates))) % cycle
            ships.append({
                "id": sid,
                "name": sname,
                "berth": berth,
                "dock_min": dock_min,
                "transit_min": 120,
                "away_min": away_min,
                "offset": offset,
                "crew": crew,
            })

        # Sync employer staff counts.
        staff_counts: dict[str, int] = {e["id"]: 0 for e in employers}
        for p in people:
            if p["employer"] in staff_counts:
                staff_counts[p["employer"]] += 1
        for e in employers:
            e["staff"] = staff_counts[e["id"]]
            e["openings"] = max(0, e["target_staff"] - e["staff"])

        scale = max(1.0, residents / 500.0)
        goods = [
            {"id": "water", "name": "Water", "stock": int(42000 * scale), "unit": "t", "price": 12,
             "made_per_day": int(3400 * scale), "used_per_day": int(3100 * scale)},
            {"id": "propellant", "name": "Propellant", "stock": int(18500 * scale), "unit": "t", "price": 28,
             "made_per_day": int(1450 * scale), "used_per_day": int(1320 * scale)},
            {"id": "food", "name": "Food", "stock": int(9600 * scale), "unit": "crates", "price": 19,
             "made_per_day": int(480 * scale), "used_per_day": int(940 * scale)},
            {"id": "parts", "name": "Parts", "stock": int(3200 * scale), "unit": "kits", "price": 64,
             "made_per_day": int(140 * scale), "used_per_day": int(170 * scale)},
            {"id": "power", "name": "Power", "stock": int(14000 * scale), "unit": "MWh", "price": 9,
             "made_per_day": int(2200 * scale), "used_per_day": int(2080 * scale)},
        ]

        # Closed books: civic_reserve holds station treasury and lender deposits.
        civic_reserve = max(25000, int(residents * 180))
        money_on_station = (
            civic_reserve
            + sum(e["cash"] for e in employers)
            + sum(p["savings"] for p in people)
        )

        loans = sum(1 for p in people if p["loan"] > 0)
        events = [
            {
                "seq": 1,
                "time": _format_iso(_parse_iso(start)),
                "kind": "station",
                "place": "docks-concourse" if "docks-concourse" in valid_places else places[0]["id"],
                "people": [people[0]["id"]] if people else [],
                "employers": [employers[0]["id"]] if employers else [],
                "text": f"Ceres watch opened with {residents} residents across {len(places)} districts.",
            }
        ]

        state = {
            "schema": 1,
            "seed": int(seed),
            "start": _format_iso(_parse_iso(start)),
            "sim_minutes": 0,
            "places": places,
            "employers": employers,
            "people": people,
            "ships": ships,
            "goods": goods,
            "civic_reserve": civic_reserve,
            "money_in": 0,
            "money_out": 0,
            "initial_money": money_on_station,
            "defaults": 0,
            "air_health": 94.0,
            "events": events,
            "next_seq": 2,
            "cpu_seconds": 0.0,
        }
        return cls(state)

    def _current_dt(self) -> datetime:
        return self._start_dt + timedelta(minutes=self._state["sim_minutes"])

    def _current_iso(self) -> str:
        return _format_iso(self._current_dt())

    def _ship_status(self, ship: dict[str, Any], sim_minutes: int) -> tuple[str, str | None, str | None, str | None]:
        dock = ship["dock_min"]
        tr = ship["transit_min"]
        away = ship["away_min"]
        cycle = dock + tr + away + tr
        pos = (sim_minutes + ship["offset"]) % cycle
        berth = ship["berth"]
        if pos < dock:
            rem = dock - pos
            departs = _format_iso(self._start_dt + timedelta(minutes=sim_minutes + rem))
            return "docked", berth, departs, None
        pos -= dock
        if pos < tr:
            rem = tr + away + tr - pos
            arrives = _format_iso(self._start_dt + timedelta(minutes=sim_minutes + rem))
            return "outbound", berth, None, arrives
        pos -= tr
        if pos < away:
            rem = away + tr - pos
            arrives = _format_iso(self._start_dt + timedelta(minutes=sim_minutes + rem))
            return "away", None, None, arrives
        pos -= away
        rem = tr - pos
        arrives = _format_iso(self._start_dt + timedelta(minutes=sim_minutes + rem))
        return "inbound", berth, None, arrives

    def _add_event(self, at_minutes: int, kind: str, place: str | None,
                   people: list[str], employers: list[str], text: str) -> None:
        seq = self._state["next_seq"]
        self._state["next_seq"] = seq + 1
        self._state["events"].append({
            "seq": seq,
            "time": _format_iso(self._start_dt + timedelta(minutes=at_minutes)),
            "kind": kind,
            "place": place,
            "people": people,
            "employers": employers,
            "text": text,
        })
        # Bound history to avoid unbounded memory growth.
        if len(self._state["events"]) > 600:
            del self._state["events"][:-600]

    def _hourly_tick(self, at_minutes: int) -> None:
        st = self._state
        hour_idx = at_minutes // 60
        # Check ship departures and arrivals exactly on boundary hours.
        for ship in st["ships"]:
            dock = ship["dock_min"]
            tr = ship["transit_min"]
            away = ship["away_min"]
            cycle = dock + tr + away + tr
            prev_pos = (at_minutes - 60 + ship["offset"]) % cycle
            curr_pos = (at_minutes + ship["offset"]) % cycle
            # Crossed departure boundary.
            if prev_pos < dock <= curr_pos or (curr_pos < prev_pos and prev_pos < dock):
                self._add_event(
                    at_minutes, "ship", ship["berth"], ship["crew"][:2], [],
                    f"{ship['name']} undocked from {self._place_by_id[ship['berth']]['name']}.",
                )
            # Crossed arrival (docking) boundary.
            elif prev_pos > curr_pos:
                self._add_event(
                    at_minutes, "ship", ship["berth"], ship["crew"][:2], [],
                    f"{ship['name']} docked at {self._place_by_id[ship['berth']]['name']}.",
                )

        # Hourly goods production/consumption and mild price movement.
        for g in st["goods"]:
            net = (g["made_per_day"] - g["used_per_day"]) / 24.0
            # Deterministic small demand ripple by hour.
            wave = ((_stable_hash(st["seed"], f"{g['id']}:{hour_idx}") % 21) - 10) * 0.01
            delta = int(round(net + wave * max(10, g["used_per_day"] / 24.0)))
            g["stock"] = max(0, g["stock"] + delta)

        # Every 6 hours, nudge air health subtly based on parts stock.
        if hour_idx % 6 == 0:
            parts = next((g for g in st["goods"] if g["id"] == "parts"), None)
            if parts and parts["stock"] > 500:
                st["air_health"] = round(min(100.0, st["air_health"] + 0.4 - (0.6 if hour_idx % 24 == 0 else 0.0)), 1)
            else:
                st["air_health"] = round(max(42.0, st["air_health"] - 1.5), 1)

    def _daily_tick(self, at_minutes: int) -> None:
        st = self._state
        day = at_minutes // 1440
        seed = st["seed"]
        emp_map = self._employer_by_id
        time_iso = _format_iso(self._start_dt + timedelta(minutes=at_minutes))

        # 1. Off-station exports bring whole scrip in; imports send whole scrip out.
        export_rev = 0
        import_cost = 0
        for g in st["goods"]:
            if g["id"] in ("water", "propellant"):
                qty = max(1, int(g["made_per_day"] * 0.14))
                sold = min(qty, g["stock"])
                g["stock"] -= sold
                export_rev += sold * g["price"]
            elif g["id"] in ("food", "parts"):
                target = g["used_per_day"] * 8
                if g["stock"] < target:
                    buy = max(1, (target - g["stock"]) // 4)
                    cost = buy * g["price"]
                    if st["civic_reserve"] + export_rev >= cost:
                        g["stock"] += buy
                        import_cost += cost
            # Adjust price slightly toward stock pressure.
            ratio = g["stock"] / max(1, g["used_per_day"] * 10)
            if ratio < 0.7:
                g["price"] = min(240, g["price"] + 1)
            elif ratio > 1.6 and g["price"] > 4:
                g["price"] -= 1

        st["civic_reserve"] += export_rev - import_cost
        st["money_in"] += export_rev
        st["money_out"] += import_cost

        # Replenish employers with export share from civic reserve (closed transfer).
        if export_rev > 0:
            for eid in ("occator-ice", "port-authority", "air-public-works", "solis-repair"):
                emp = emp_map.get(eid)
                if emp:
                    share = export_rev // 5
                    if st["civic_reserve"] >= share:
                        st["civic_reserve"] -= share
                        emp["cash"] += share

        # 2. Payroll, rent, living costs (strict whole-scrip transfers inside Ceres).
        total_people = len(st["people"])
        living_cost = max(6, next((g["price"] for g in st["goods"] if g["id"] == "food"), 19) // 2)
        landlord = emp_map.get("company-decks-leasing") or st["employers"][0]
        food_vendor = emp_map.get("wanjiru-noodles") or st["employers"][0]

        defaults_today = 0
        for p in st["people"]:
            emp_id = p["employer"]
            if emp_id and emp_id in emp_map:
                emp = emp_map[emp_id]
                wage = emp["wage"]
                if emp["cash"] >= wage:
                    emp["cash"] -= wage
                    p["savings"] += wage
                    emp["status"] = "open"
                else:
                    emp["status"] = "tight"
                    # Short-cash employer trims one worker deterministically if unable to pay.
                    if (_stable_hash(seed, f"layoff:{day}:{p['id']}") % 100) < 18:
                        p["employer"] = None
                        p["work_place"] = None
                        p["job_title"] = "Seeking work"
                        emp["staff"] = max(0, emp["staff"] - 1)
                        emp["openings"] = max(0, emp["target_staff"] - emp["staff"])
                        self._record_reason(
                            p, day,
                            f"Left {emp['name']}: missed payroll on day {day}.",
                        )

            # Rent transfer to landlord (or civic reserve).
            rent = p["rent"]
            if p["savings"] >= rent:
                p["savings"] -= rent
                landlord["cash"] += rent
            elif p["loan"] == 0 and st["civic_reserve"] >= rent * 5:
                st["civic_reserve"] -= rent * 5
                p["savings"] += rent * 5
                p["loan"] += rent * 5
                self._record_reason(
                    p, day,
                    f"Took a rent loan of {rent * 5} scrip; savings fell below {rent} rent.",
                )

            # Food transfer.
            meal = min(p["savings"], living_cost)
            p["savings"] -= meal
            food_vendor["cash"] += meal

            # Loan repayment or default.
            if p["loan"] > 0:
                repay = min(p["loan"], 12)
                if p["savings"] >= repay:
                    p["savings"] -= repay
                    st["civic_reserve"] += repay
                    p["loan"] -= repay
                elif (_stable_hash(seed, f"default:{day}:{p['id']}") % 100) < 6:
                    p["loan"] = 0
                    st["defaults"] += 1
                    defaults_today += 1
                    self._record_reason(
                        p, day,
                        "Defaulted on loan after covering food and rent.",
                    )

        # 3. Hiring & wage movement for employers with openings.
        hires_today = 0
        open_employers = [e for e in st["employers"] if e["openings"] > 0 and e["cash"] >= e["wage"] * 5]
        if open_employers:
            for e in open_employers:
                if e["openings"] >= max(2, e["target_staff"] // 10) and e["wage"] < 220:
                    e["wage"] += 2
            # Seekers pick best-paying open employer deterministically.
            seekers = [p for p in st["people"] if p["employer"] is None]
            for p in seekers[:max(3, total_people // 60)]:
                choice = open_employers[_stable_hash(seed, f"hire:{day}:{p['id']}") % len(open_employers)]
                if choice["openings"] <= 0:
                    continue
                p["employer"] = choice["id"]
                p["work_place"] = choice["place"]
                p["job_title"] = f"Shift hand, {choice['name']}"
                choice["staff"] += 1
                choice["openings"] = max(0, choice["target_staff"] - choice["staff"])
                hires_today += 1
                self._record_reason(
                    p, day,
                    f"Hired by {choice['name']} at {choice['wage']} scrip/day near {self._place_by_id[choice['place']]['name']}.",
                )
                if hires_today <= 2:
                    self._add_event(
                        at_minutes, "job", choice["place"], [p["id"]], [choice["id"]],
                        f"{p['name']} took a shift with {choice['name']} at {choice['wage']} scrip.",
                    )

        if defaults_today > 0:
            self._add_event(
                at_minutes, "finance", "claims-exchange", [], [],
                f"{defaults_today} resident loan{'s' if defaults_today != 1 else ''} defaulted during daily settlement.",
            )

        # Daily summary event every few days or when notable.
        if day % 3 == 0 and export_rev > 0:
            self._add_event(
                at_minutes, "trade", "port-office", [], ["occator-ice"],
                f"Off-station buyers settled {export_rev:,} scrip for water and propellant.",
            )

    @staticmethod
    def _record_reason(person: dict[str, Any], day: int, reason: str) -> None:
        person["reasons"].append({"day": int(day), "reason": reason})
        if len(person["reasons"]) > 8:
            del person["reasons"][:-8]

    def advance(self, minutes: int) -> None:
        if minutes < 0:
            raise ValueError("minutes must be >= 0")
        if minutes == 0:
            return
        t0 = time.perf_counter()
        start_m = self._state["sim_minutes"]
        end_m = start_m + int(minutes)

        # Fire every exact hourly and daily boundary strictly in (start_m, end_m]
        # so advancing in one jump or many small chunks runs the exact same ticks.
        next_hour = ((start_m // 60) + 1) * 60
        while next_hour <= end_m:
            self._hourly_tick(next_hour)
            if next_hour % 1440 == 0:
                self._daily_tick(next_hour)
            next_hour += 60

        self._state["sim_minutes"] = end_m
        self._cpu_seconds += time.perf_counter() - t0
        self._state["cpu_seconds"] = self._cpu_seconds

    def _person_live_state(self, p: dict[str, Any], sim_minutes: int,
                           ship_states: dict[str, tuple[str, str | None, str | None, str | None]]) -> dict[str, Any]:
        # Crew on outbound/away/inbound ships are off-station.
        sid = p.get("ship_id")
        if sid and sid in ship_states:
            s_state, s_place, _, s_arrives = ship_states[sid]
            if s_state != "docked":
                return {
                    "id": p["id"],
                    "name": p["name"],
                    "place": s_place or "berths-north",
                    "to": None,
                    "arrives": s_arrives,
                    "doing": "away",
                    "employer": p["employer"],
                }

        tod = sim_minutes % 1440
        shift_start = p["shift_start"] * 60
        shift_len = p["shift_len"] * 60
        home = p["home"]
        work = p["work_place"] or "hiring-hall"
        leisure = p["leisure_place"]
        phase = p["phase"]

        # Shift windows (wrap safely around midnight).
        def in_window(t: int, start: int, length: int) -> int:
            """Return offset in [0, length) if inside window, else -1."""
            off = (t - start) % 1440
            return off if off < length else -1

        work_start = (shift_start + phase) % 1440
        commute_to_work = (work_start - TRANSIT_MINUTES) % 1440
        commute_home = (work_start + shift_len) % 1440
        leisure_start = (commute_home + TRANSIT_MINUTES + 30) % 1440
        commute_to_leisure = (leisure_start - TRANSIT_MINUTES) % 1440
        leisure_len = 150
        commute_sleep = (leisure_start + leisure_len) % 1440

        day = sim_minutes // 1440
        # Small deterministic sick/train variation per day.
        day_roll = _stable_hash(self._state["seed"], f"mood:{day}:{p['id']}") % 100
        is_sick = day_roll < 2
        is_train = (not is_sick) and day_roll < 6

        if is_sick:
            return {
                "id": p["id"], "name": p["name"], "place": home,
                "to": None, "arrives": None, "doing": "sick", "employer": p["employer"],
            }

        def transit(src: str, dst: str, off: int) -> dict[str, Any]:
            if src == dst:
                return {
                    "id": p["id"], "name": p["name"], "place": src,
                    "to": None, "arrives": None, "doing": "leisure", "employer": p["employer"],
                }
            rem = TRANSIT_MINUTES - off
            arr = _format_iso(self._start_dt + timedelta(minutes=sim_minutes + rem))
            return {
                "id": p["id"], "name": p["name"], "place": src,
                "to": dst, "arrives": arr, "doing": "travel", "employer": p["employer"],
            }

        off = in_window(tod, commute_to_work, TRANSIT_MINUTES)
        if off >= 0:
            return transit(home, work, off)
        off = in_window(tod, work_start, shift_len)
        if off >= 0:
            doing = "train" if (is_train or not p["employer"]) else "work"
            return {
                "id": p["id"], "name": p["name"], "place": work,
                "to": None, "arrives": None, "doing": doing, "employer": p["employer"],
            }
        off = in_window(tod, commute_home, TRANSIT_MINUTES)
        if off >= 0:
            return transit(work, home, off)
        off = in_window(tod, commute_to_leisure, TRANSIT_MINUTES)
        if off >= 0:
            return transit(home, leisure, off)
        off = in_window(tod, leisure_start, leisure_len)
        if off >= 0:
            return {
                "id": p["id"], "name": p["name"], "place": leisure,
                "to": None, "arrives": None, "doing": "leisure", "employer": p["employer"],
            }
        off = in_window(tod, commute_sleep, TRANSIT_MINUTES)
        if off >= 0:
            return transit(leisure, home, off)
        return {
            "id": p["id"], "name": p["name"], "place": home,
            "to": None, "arrives": None, "doing": "sleep", "employer": p["employer"],
        }

    def snapshot(self) -> dict[str, Any]:
        st = self._state
        sim_minutes = st["sim_minutes"]
        ship_states: dict[str, tuple[str, str | None, str | None, str | None]] = {}
        ships_out: list[dict[str, Any]] = []
        for s in st["ships"]:
            s_state, s_place, departs, arrives = self._ship_status(s, sim_minutes)
            ship_states[s["id"]] = (s_state, s_place, departs, arrives)
            ships_out.append({
                "id": s["id"],
                "name": s["name"],
                "state": s_state,
                "place": s_place,
                "departs": departs,
                "arrives": arrives,
                "crew": list(s["crew"]),
            })

        people_out: list[dict[str, Any]] = []
        place_counts: dict[str, int] = {p["id"]: 0 for p in st["places"]}
        savings_list: list[int] = []
        employed = 0
        loans = 0
        for p in st["people"]:
            live = self._person_live_state(p, sim_minutes, ship_states)
            people_out.append(live)
            if live["doing"] != "away" and live["place"] in place_counts:
                place_counts[live["place"]] += 1
            savings_list.append(p["savings"])
            if p["employer"]:
                employed += 1
            if p["loan"] > 0:
                loans += 1

        places_out = [
            {
                "id": pl["id"],
                "name": pl["name"],
                "ring": pl["ring"],
                "kind": pl["kind"],
                "people": place_counts.get(pl["id"], 0),
                "open": True,
            }
            for pl in st["places"]
        ]

        employers_out = [
            {
                "id": e["id"],
                "name": e["name"],
                "place": e["place"],
                "staff": e["staff"],
                "openings": e["openings"],
                "wage": e["wage"],
                "cash": e["cash"],
                "status": e["status"],
            }
            for e in st["employers"]
        ]

        goods_out = [dict(g) for g in st["goods"]]
        money_on_station = (
            st["civic_reserve"]
            + sum(e["cash"] for e in st["employers"])
            + sum(p["savings"] for p in st["people"])
        )

        # Estimate serialized state size cheaply without re-encoding 5,000 people every poll.
        state_bytes = len(st["people"]) * 260 + len(st["events"]) * 180 + 4096

        return {
            "schema": 1,
            "time": self._current_iso(),
            "seed": st["seed"],
            "places": places_out,
            "people": people_out,
            "employers": employers_out,
            "ships": ships_out,
            "goods": goods_out,
            "totals": {
                "population": len(st["people"]),
                "employed": employed,
                "seeking": len(st["people"]) - employed,
                "median_savings": _median_int(savings_list),
                "top_tenth_share": _top_tenth_share(savings_list),
                "money_on_station": money_on_station,
                "money_in": st["money_in"],
                "money_out": st["money_out"],
                "loans": loans,
                "defaults": st["defaults"],
                "air_health": st["air_health"],
            },
            "cost": {
                "sim_minutes": sim_minutes,
                "cpu_seconds": round(self._cpu_seconds, 4),
                "events": st["next_seq"] - 1,
                "state_bytes": state_bytes,
                "model_calls": 0,
            },
        }

    def person(self, person_id: str) -> dict[str, Any] | None:
        idx = self._person_index.get(person_id)
        if idx is None:
            return None
        p = self._state["people"][idx]
        sim_minutes = self._state["sim_minutes"]
        ship_states = {s["id"]: self._ship_status(s, sim_minutes) for s in self._state["ships"]}
        live = self._person_live_state(p, sim_minutes, ship_states)
        emp = self._employer_by_id.get(p["employer"]) if p["employer"] else None
        tie_info = [
            {"to": tid, "kind": "tie", "trust": 25}
            for tid in p["ties"]
            if tid in self._person_index
        ]
        loans_info = (
            [{"id": idx + 1, "remaining": p["loan"], "daily_payment": min(p["loan"], 12), "missed_days": 0}]
            if p["loan"] > 0
            else []
        )
        health_val = p["health"]
        if isinstance(health_val, float) and health_val <= 1.5:
            health_val = round(health_val * 100)
        return {
            "id": p["id"],
            "name": p["name"],
            "age": p.get("age", 30),
            "written": bool(p.get("written", False)),
            "home": p["home"],
            "place": live["place"],
            "to": live["to"],
            "arrives": live["arrives"],
            "doing": live["doing"],
            "employer": p["employer"],
            "job_title": p["job_title"],
            "wage": emp["wage"] if emp else 0,
            "money": p["savings"],
            "deposit": 0,
            "health": int(health_val),
            "sick_days": 0,
            "seeking": p["employer"] is None,
            "ambition": p["ambition"],
            "skills": dict(p["skills"]),
            "ties": tie_info,
            "owns_bot": False,
            "bot_payments_left": 0,
            "rent_arrears": 0,
            "credit_score": 100 if p["loan"] == 0 else 75,
            "loans": loans_info,
            "recent_choices": list(reversed(p["reasons"])),
        }

    def events_since(self, seq: int, limit: int = 200) -> list[dict[str, Any]]:
        out = [dict(ev) for ev in self._state["events"] if ev["seq"] > seq]
        return out[:max(0, int(limit))]

    def save(self, path: str | Path) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(self._state, separators=(",", ":")), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> "Station":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(data)
