"""Small self-contained content fixtures for engine unit tests."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def write_fixture_content(root: Path, *, include_extra_situations: bool = True) -> Path:
    """Create a small valid content directory conforming to docs/work-split.md."""
    for sub in ("places", "people", "facts", "ships", "situations"):
        (root / sub).mkdir(parents=True, exist_ok=True)

    world = {
        "start_time": "2260-08-14T06:50:00Z",
        "player_id": "kash",
        "start_place": "wanjirus-counter",
        "currency": "scrip",
        "accounts": [
            {"id": "dockyard-fitter", "name": "Dockyard Fitter", "owner_type": "entity"},
            {"id": "port-authority", "name": "Ceres Port Authority", "owner_type": "entity"},
        ],
        "jobs": [
            {
                "id": "wanjiru-counter-shift",
                "title": "Counter shift at Wanjiru's",
                "employer_id": "wanjiru-lindqvist",
                "location_id": "wanjirus-counter",
                "pay": 38,
                "duration_hours": 4,
                "job_kind": "shift",
                "repeatable": True,
                "notes": "Morning noodles counter shift, 38 scrip plus a meal.",
            },
            {
                "id": "clinic-parcel-run",
                "title": "Parcel to Sunniva's clinic",
                "employer_id": "wanjiru-lindqvist",
                "location_id": "wanjirus-counter",
                "destination_place_id": "rings-outer",
                "recipient_id": "sunniva-achebe",
                "pay": 15,
                "duration_hours": 1,
                "job_kind": "delivery",
                "repeatable": False,
                "notes": "Deliver parcel to Sunniva Achebe in the Outer Rings.",
            },
        ],
    }
    (root / "world.json").write_text(json.dumps(world, indent=2), encoding="utf-8")

    places = [
        {
            "id": "wanjirus-counter",
            "name": "Wanjiru's Noodle Counter",
            "district": "docks",
            "gravity_g": 0.03,
            "description": "A steam-warm counter bolted to a Docks bulkhead. Things fall slowly here.",
            "exits": [
                {"to": "berth-14", "minutes": 8},
                {"to": "old-company-decks", "minutes": 12},
                {"to": "port-office", "minutes": 10},
                {"to": "rings-outer", "minutes": 25},
                {"to": "rings-middle", "minutes": 20},
            ],
            "open_hours": "05:00-23:00",
        },
        {
            "id": "berth-14",
            "name": "Berth 14",
            "district": "docks",
            "gravity_g": 0.03,
            "description": "A cold independent-hauler berth near the outer airlocks.",
            "exits": [
                {"to": "wanjirus-counter", "minutes": 8},
                {"to": "old-company-decks", "minutes": 20},
                {"to": "port-office", "minutes": 10},
            ],
            "open_hours": "24h",
        },
        {
            "id": "old-company-decks",
            "name": "Old Company Decks, Deck 3",
            "district": "company-decks",
            "gravity_g": 0.03,
            "description": "First-generation bunk corridors. Cheapest beds on Ceres.",
            "exits": [
                {"to": "wanjirus-counter", "minutes": 12},
                {"to": "berth-14", "minutes": 20},
            ],
            "open_hours": "24h",
        },
        {
            "id": "port-office",
            "name": "Ceres Port Office",
            "district": "port-office",
            "gravity_g": 0.03,
            "description": "Public filings, ship manifests, berth logs, and civic registry.",
            "exits": [
                {"to": "wanjirus-counter", "minutes": 10},
                {"to": "berth-14", "minutes": 10},
                {"to": "rings-middle", "minutes": 15},
            ],
            "open_hours": "06:00-22:00",
        },
        {
            "id": "rings-middle",
            "name": "Middle Rings",
            "district": "rings",
            "gravity_g": 0.35,
            "description": "Spinning residential and civic decks, including the death registry.",
            "exits": [
                {"to": "wanjirus-counter", "minutes": 20},
                {"to": "port-office", "minutes": 15},
                {"to": "rings-outer", "minutes": 10},
            ],
            "open_hours": "24h",
        },
        {
            "id": "rings-outer",
            "name": "Outer Rings",
            "district": "rings",
            "gravity_g": 0.7,
            "description": "High-rent outer spin decks with the long-life centrifuge clinic.",
            "exits": [
                {"to": "wanjirus-counter", "minutes": 25},
                {"to": "rings-middle", "minutes": 10},
            ],
            "open_hours": "24h",
        },
    ]
    for p in places:
        (root / "places" / f"{p['id']}.json").write_text(json.dumps(p, indent=2), encoding="utf-8")

    facts = [
        {
            "id": "ceres-gravity",
            "statement": "Surface gravity on the Docks is 0.03 g; objects fall slowly.",
            "truth": True,
            "hidden": False,
            "about": ["wanjirus-counter"],
        },
        {
            "id": "pm-crew-tab",
            "statement": "The Patient Margin crew owes Wanjiru 640 scrip on an unpaid noodle tab.",
            "truth": True,
            "hidden": True,
            "about": ["patient-margin", "wanjiru-lindqvist"],
        },
        {
            "id": "pm-seal-leak",
            "statement": "The Patient Margin inner cargo door seal leaks in vacuum (0.2 to 1.1 kPa/h) and worsens each week.",
            "truth": True,
            "hidden": True,
            "about": ["patient-margin", "berth-14"],
            "details": {"leak_kpa_h": 0.2, "repaired": False},
        },
        {
            "id": "pm-inspection-stale",
            "statement": "The inspection filing on the Patient Margin predates its last voyage and was run pressurized in dock.",
            "truth": True,
            "hidden": False,
            "about": ["patient-margin", "port-office"],
        },
        {
            "id": "pm-dov-silence",
            "statement": "Dov Amadi signed a silence clause and is owed 1,400 scrip from his last voyage.",
            "truth": True,
            "hidden": True,
            "about": ["dov-amadi", "patient-margin"],
        },
        {
            "id": "pm-ship-overdue",
            "statement": "The Patient Margin is overdue and failed to report at its scheduled beacon.",
            "truth": True,
            "hidden": False,
            "about": ["patient-margin", "port-office"],
        },
        {
            "id": "pm-ship-lost",
            "statement": "The Patient Margin is posted lost in transit with all hands missing.",
            "truth": True,
            "hidden": False,
            "about": ["patient-margin", "port-office"],
        },
        {
            "id": "pm-ship-returned-damaged",
            "statement": "The Patient Margin limped back to Ceres with pressure-door damage and an open port inquiry.",
            "truth": True,
            "hidden": False,
            "about": ["patient-margin", "port-office"],
        },
        {
            "id": "pm-ship-returned-safe",
            "statement": "The Patient Margin returned intact to Berth 14 after its nine-week run.",
            "truth": True,
            "hidden": False,
            "about": ["patient-margin", "berth-14"],
        },
        {
            "id": "registry-date-altered",
            "statement": "Death registry entry 4419 was backdated by eleven days during an estate transfer.",
            "truth": True,
            "hidden": True,
            "about": ["mirembe-castellanos", "port-office"],
        },
        {
            "id": "registry-audit-opened",
            "statement": "A civic audit has opened into death registry entry 4419.",
            "truth": True,
            "hidden": False,
            "about": ["mirembe-castellanos", "port-office"],
        },
    ]
    for f in facts:
        (root / "facts" / f"{f['id']}.json").write_text(json.dumps(f, indent=2), encoding="utf-8")

    people = [
        {
            "id": "kash",
            "name": "Kash",
            "age": 28,
            "is_player": True,
            "home": "old-company-decks",
            "start_place": "wanjirus-counter",
            "job": None,
            "money": 212,
            "bunk_place": "old-company-decks",
            "bunk_paid_days": 6,
            "traits": ["new-arrival"],
            "skills": ["general-hand"],
            "wants": ["find work", "stay solvent"],
            "relationships": [],
            "schedule": [],
            "knows": [
                {"fact": "ceres-gravity", "source": "direct_observation", "willing_when": "always"}
            ],
        },
        {
            "id": "wanjiru-lindqvist",
            "name": "Wanjiru Lindqvist",
            "age": 45,
            "home": "wanjirus-counter",
            "job": {"title": "Noodle counter owner", "place": "wanjirus-counter", "pay": 0},
            "money": 2200,
            "traits": ["fair-lender", "observant"],
            "skills": ["lending", "cooking"],
            "wants": ["get paid what she is owed", "keep crews safe"],
            "relationships": [{"to": "kash", "kind": "customer", "note": "New arrival", "trust": 0}],
            "schedule": [
                {"days": "daily", "from": "05:30", "to": "22:00", "place": "wanjirus-counter", "activity": "tending counter"}
            ],
            "knows": [
                {"fact": "pm-crew-tab", "source": "ledger_record", "willing_when": "asked"},
                {"fact": "pm-inspection-stale", "source": "public_filing", "willing_when": "asked"},
            ],
        },
        {
            "id": "tunde-bhatt",
            "name": "Tunde Bhatt",
            "age": 19,
            "home": "old-company-decks",
            "job": {"title": "Dock loader", "place": "berth-14", "pay": 30},
            "money": 85,
            "traits": ["ambitious", "young"],
            "skills": ["loading", "general-hand"],
            "wants": ["ship berth"],
            "relationships": [],
            "schedule": [
                {"days": "daily", "from": "06:00", "to": "08:00", "place": "wanjirus-counter", "activity": "eating noodles"},
                {"days": "daily", "from": "08:00", "to": "17:00", "place": "berth-14", "activity": "loading cargo"},
                {"days": "daily", "from": "17:00", "to": "06:00", "place": "old-company-decks", "activity": "resting"},
            ],
            "knows": [],
        },
        {
            "id": "dov-amadi",
            "name": "Dov Amadi",
            "age": 50,
            "home": "old-company-decks",
            "job": {"title": "Former general hand", "place": "old-company-decks", "pay": 0},
            "money": 120,
            "traits": ["cautious", "experienced"],
            "skills": ["general-hand", "pressure-systems"],
            "wants": ["collect 1400 owed", "stay anonymous"],
            "relationships": [],
            "schedule": [
                {"days": "daily", "from": "00:00", "to": "24:00", "place": "old-company-decks", "activity": "waiting on pay"}
            ],
            "knows": [
                {
                    "fact": "pm-seal-leak",
                    "source": "direct_observation",
                    "willing_when": "asked",
                    "keep_source_private": True,
                },
                {
                    "fact": "pm-dov-silence",
                    "source": "self_action",
                    "willing_when": "asked",
                    "keep_source_private": True,
                },
            ],
        },
        {
            "id": "oyelaran",
            "name": "Captain Oyelaran",
            "age": 60,
            "home": "berth-14",
            "job": {"title": "Ship captain", "place": "berth-14", "pay": 0},
            "money": 600,
            "traits": ["proud", "tired"],
            "skills": ["command", "navigation"],
            "wants": ["make the nine-week run"],
            "relationships": [],
            "schedule": [
                {"days": "daily", "from": "07:00", "to": "21:00", "place": "berth-14", "activity": "overseeing ship"}
            ],
            "knows": [
                {"fact": "pm-seal-leak", "source": "direct_observation", "willing_when": "never"},
            ],
        },
        {
            "id": "ines-barrow",
            "name": "Ines Barrow",
            "age": 37,
            "home": "berth-14",
            "job": {"title": "First mate", "place": "berth-14", "pay": 0},
            "money": 310,
            "traits": ["pragmatic"],
            "skills": ["operations", "crew-management"],
            "wants": ["fill the last berth"],
            "relationships": [],
            "schedule": [
                {"days": "daily", "from": "08:00", "to": "09:00", "place": "wanjirus-counter", "activity": "breakfast"},
                {"days": "daily", "from": "09:00", "to": "22:00", "place": "berth-14", "activity": "ship prep"},
            ],
            "knows": [
                {"fact": "pm-seal-leak", "source": "direct_observation", "willing_when": "never"},
                {"fact": "pm-crew-tab", "source": "self_action", "willing_when": "asked"},
            ],
        },
        {
            "id": "teo",
            "name": "Teo",
            "age": 22,
            "home": "berth-14",
            "job": {"title": "Junior crew", "place": "berth-14", "pay": 0},
            "money": 95,
            "traits": ["nervous", "honest"],
            "skills": ["general-hand"],
            "wants": ["survive the voyage"],
            "relationships": [],
            "schedule": [
                {"days": "daily", "from": "08:00", "to": "09:00", "place": "wanjirus-counter", "activity": "breakfast"},
                {"days": "daily", "from": "09:00", "to": "22:00", "place": "berth-14", "activity": "deck checks"},
            ],
            "knows": [
                {"fact": "pm-seal-leak", "source": "direct_observation", "willing_when": "asked"},
            ],
        },
        {
            "id": "mirembe-castellanos",
            "name": "Mirembe Castellanos",
            "age": 61,
            "home": "rings-middle",
            "job": {"title": "Death registrar", "place": "port-office", "pay": 120},
            "money": 950,
            "traits": ["meticulous", "guarded"],
            "skills": ["registry", "law"],
            "wants": ["bury entry 4419"],
            "relationships": [],
            "schedule": [
                {"days": "mon-fri", "from": "08:00", "to": "18:00", "place": "port-office", "activity": "registrar desk"},
                {"days": "daily", "from": "18:00", "to": "08:00", "place": "rings-middle", "activity": "at home"},
            ],
            "knows": [
                {"fact": "registry-date-altered", "source": "self_action", "willing_when": "trusted"},
            ],
        },
        {
            "id": "farid-mensah",
            "name": "Farid Mensah",
            "age": 38,
            "home": "rings-middle",
            "job": {"title": "Claims broker", "place": "port-office", "pay": 90},
            "money": 1100,
            "traits": ["opportunistic", "connected"],
            "skills": ["brokerage", "claims"],
            "wants": ["leverage over civic officials"],
            "relationships": [],
            "schedule": [
                {"days": "daily", "from": "09:00", "to": "19:00", "place": "port-office", "activity": "brokering claims"},
            ],
            "knows": [
                {"fact": "registry-date-altered", "source": "public_filing", "willing_when": "asked"},
            ],
        },
        {
            "id": "sunniva-achebe",
            "name": "Sunniva Achebe",
            "age": 23,
            "home": "rings-outer",
            "job": {"title": "Clinic technician", "place": "rings-outer", "pay": 75},
            "money": 400,
            "traits": ["observant"],
            "skills": ["medical", "centrifuge"],
            "wants": ["save for her family"],
            "relationships": [],
            "schedule": [
                {"days": "daily", "from": "07:00", "to": "19:00", "place": "rings-outer", "activity": "centrifuge ward"},
            ],
            "knows": [],
        },
    ]
    for person in people:
        (root / "people" / f"{person['id']}.json").write_text(json.dumps(person, indent=2), encoding="utf-8")

    ships = [
        {
            "id": "patient-margin",
            "name": "Patient Margin",
            "kind": "independent",
            "berth": "berth-14",
            "captain": "oyelaran",
            "crew": ["oyelaran", "ines-barrow", "teo"],
            "berths": 4,
            "required_crew": 4,
            "route": {"destination": "Outer Belt Claims", "voyage_duration": "9w"},
            "departure_conditions": {"min_crew": 4, "earliest": "3d"},
            "contracts": [],
            "cargo_payout": 5000,
        },
        {
            "id": "solis-packet",
            "name": "MV Solis Packet",
            "kind": "scheduled",
            "berth": "port-office",
            "route": {"name": "Ceres-Vesta Packet", "destination": "Vesta Depot"},
            "timetable": {
                "cycle_hours": 504,
                "in_dock_hours": 96,
                "first_departure_at": "2260-08-18T12:00:00Z",
            },
            "crew": [],
            "berths": 12,
            "contracts": [],
        },
    ]
    for s in ships:
        (root / "ships" / f"{s['id']}.json").write_text(json.dumps(s, indent=2), encoding="utf-8")

    situations: list[dict[str, Any]] = [
        {
            "id": "failing-seal",
            "name": "The Leaking Door",
            "kind": "mechanical-hazard",
            "summary": "An independent hauler is about to sail with a failing cargo-bay pressure door seal.",
            "roles": [
                {"role": "ship", "type": "ship", "requires": {"kind": "independent"}, "cast": "patient-margin"},
                {"role": "captain", "type": "person", "requires": {"skills": ["command"]}, "cast": "oyelaran"},
                {"role": "first_mate", "type": "person", "requires": {"skills": ["operations"]}, "cast": "ines-barrow"},
                {"role": "junior_crew", "type": "person", "requires": {"skills": ["general-hand"]}, "cast": "teo"},
                {"role": "whistleblower", "type": "person", "requires": {"skills": ["pressure-systems"]}, "cast": "dov-amadi"},
                {"role": "applicant", "type": "person", "requires": {"skills": ["loading"]}, "cast": "tunde-bhatt"},
                {"role": "creditor", "type": "person", "requires": {"skills": ["lending"]}, "cast": "wanjiru-lindqvist"},
                {"role": "berth", "type": "place", "requires": {}, "cast": "berth-14"},
                {"role": "hub", "type": "place", "requires": {}, "cast": "wanjirus-counter"},
                {"role": "registry", "type": "place", "requires": {}, "cast": "port-office"},
            ],
            "hidden_facts": ["pm-seal-leak", "pm-crew-tab", "pm-dov-silence"],
            "ways_in": [
                {"place": "$hub", "description": "Unpaid crew tab on $creditor's slate and crew talk at breakfast."},
                {"place": "$registry", "description": "Public inspection filing predating the last voyage."},
                {"person": "$whistleblower", "description": "Former hand $whistleblower has the vacuum pressure readings."},
                {"place": "$berth", "description": "Visiting $ship at $berth and asking $junior_crew about the door."},
            ],
            "traces": [
                {
                    "when": "start",
                    "where_or_who": "$registry",
                    "fact": "pm-inspection-stale",
                    "title": "Public inspection filing: $ship",
                    "text": "$ship's last pressure-door inspection was logged in dock under full atmosphere before its previous voyage.",
                    "channel": "filing",
                },
                {
                    "when": "start",
                    "where_or_who": "$hub",
                    "fact": "pm-crew-tab",
                    "title": "Slate entry at $hub",
                    "text": "$ship's crew tab stands at 640 scrip unpaid.",
                    "channel": "tab",
                },
            ],
            "pressures": [
                {
                    "id": "applicant-signs",
                    "after": "6h10m",
                    "if": [
                        {"op": "ship_status", "ship": "$ship", "status": "docked"},
                        {"op": "not", "condition": {"op": "ship_crew_full", "ship": "$ship"}},
                        {"op": "person_status", "person": "$applicant", "status": "alive"},
                    ],
                    "effects": [
                        {"op": "person_joins_crew", "person": "$applicant", "ship": "$ship"},
                        {
                            "op": "trace_appears",
                            "where_or_who": "$berth",
                            "fact": "pm-inspection-stale",
                            "title": "Crew roster filled on $ship",
                            "text": "$applicant signed onto $ship as general hand for the nine-week run.",
                            "channel": "notice",
                        },
                    ],
                },
                {
                    "id": "ship-departs",
                    "after": "3d",
                    "if": [
                        {"op": "ship_status", "ship": "$ship", "status": "docked"},
                        {"op": "ship_crew_full", "ship": "$ship"},
                    ],
                    "effects": [
                        {"op": "ship_departs", "ship": "$ship", "voyage_duration": "9w"},
                    ],
                },
                {
                    "id": "seal-worsens-midvoyage",
                    "after": "35d",
                    "if": [
                        {"op": "ship_status", "ship": "$ship", "status": "underway"},
                        {"op": "physical_value", "target": "pm-seal-leak", "field": "repaired", "eq": False},
                    ],
                    "effects": [
                        {
                            "op": "physical_value_change",
                            "target": "pm-seal-leak",
                            "field": "leak_kpa_h",
                            "set": 1.1,
                            "summary": "$ship's inner cargo door seal leak has worsened to 1.1 kPa/h in vacuum.",
                        }
                    ],
                },
                {
                    "id": "voyage-repaired-return",
                    "after": "66d",
                    "if": [
                        {"op": "ship_status", "ship": "$ship", "status": "underway"},
                        {"op": "physical_value", "target": "pm-seal-leak", "field": "repaired", "eq": True},
                    ],
                    "effects": [
                        {"op": "ship_arrives", "ship": "$ship", "berth": "$berth", "condition": "nominal"},
                        {
                            "op": "trace_appears",
                            "where_or_who": "$registry",
                            "fact": "pm-ship-returned-safe",
                            "title": "Arrival logged: $ship",
                            "text": "$ship docked safely at $berth after completing its nine-week run.",
                            "channel": "filing",
                        },
                    ],
                },
                {
                    "id": "voyage-unrepaired-overdue",
                    "after": "70d",
                    "if": [
                        {"op": "ship_status", "ship": "$ship", "status": "underway"},
                        {"op": "physical_value", "target": "pm-seal-leak", "field": "repaired", "eq": False},
                    ],
                    "effects": [
                        {
                            "op": "trace_appears",
                            "where_or_who": "$registry",
                            "fact": "pm-ship-overdue",
                            "title": "Overdue notice: $ship",
                            "text": "$ship missed its scheduled return window at $berth.",
                            "channel": "filing",
                        },
                        {"op": "resolve_default"},
                    ],
                },
            ],
            "resolutions": [
                {
                    "id": "repaired-and-returned",
                    "if": [
                        {"op": "physical_value", "target": "pm-seal-leak", "field": "repaired", "eq": True},
                        {"op": "ship_status", "ship": "$ship", "status": "returned"},
                    ],
                    "effects": [
                        {"op": "set_status", "status": "resolved-safe"},
                    ],
                },
                {
                    "id": "seal-repaired-on-contract",
                    "only_effect_no_resolve": True,
                    "if": [
                        {
                            "op": "contract_status",
                            "subject": "$ship",
                            "contract_type": "repair-loan",
                            "status": "active",
                            "min_amount": 1900,
                        },
                        {"op": "physical_value", "target": "pm-seal-leak", "field": "repaired", "eq": False},
                    ],
                    "effects": [
                        {
                            "op": "physical_value_change",
                            "target": "pm-seal-leak",
                            "field": "repaired",
                            "set": True,
                            "summary": "$ship's inner cargo door seal was replaced by the dockyard fitter before departure.",
                        },
                        {
                            "op": "physical_value_change",
                            "target": "pm-seal-leak",
                            "field": "leak_kpa_h",
                            "set": 0.0,
                        },
                    ],
                },
            ],
            "default_outcomes": [
                {
                    "id": "lost-in-transit",
                    "chance": 0.6,
                    "effects": [
                        {"op": "ship_lost", "ship": "$ship", "reason": "Pressure door seal failure in vacuum"},
                        {
                            "op": "trace_appears",
                            "where_or_who": "$registry",
                            "fact": "pm-ship-lost",
                            "title": "Casualty bulletin: $ship lost",
                            "text": "$ship is posted lost in transit. $applicant and the crew are listed missing.",
                            "channel": "news",
                        },
                        {
                            "op": "trace_appears",
                            "where_or_who": "$hub",
                            "fact": "pm-ship-lost",
                            "title": "Defaulted tab at $hub",
                            "text": "$creditor struck through $ship's 640 scrip tab after the casualty bulletin.",
                            "channel": "tab",
                        },
                    ],
                },
                {
                    "id": "limped-home-damaged",
                    "chance": 0.4,
                    "effects": [
                        {"op": "ship_arrives", "ship": "$ship", "berth": "$berth", "condition": "damaged"},
                        {
                            "op": "trace_appears",
                            "where_or_who": "$registry",
                            "fact": "pm-ship-returned-damaged",
                            "title": "Port inquiry: $ship damaged arrival",
                            "text": "$ship returned late to $berth with a failed inner cargo door seal; port inquiry opened.",
                            "channel": "filing",
                        },
                    ],
                },
            ],
        }
    ]

    if include_extra_situations:
        situations.append(
            {
                "id": "altered-death-date",
                "name": "The Changed Date",
                "kind": "institutional-coverup",
                "summary": "A death registrar altered one date in thirty years, and a broker has found out.",
                "roles": [
                    {"role": "registrar", "type": "person", "requires": {"skills": ["registry"]}, "cast": "mirembe-castellanos"},
                    {"role": "broker", "type": "person", "requires": {"skills": ["brokerage"]}, "cast": "farid-mensah"},
                    {"role": "office", "type": "place", "requires": {}, "cast": "port-office"},
                ],
                "hidden_facts": ["registry-date-altered"],
                "ways_in": [
                    {"place": "$office", "description": "Cross-check death registry entry 4419 at $office."},
                    {"person": "$registrar", "description": "Earn $registrar's trust and ask about old estate disputes."},
                    {"person": "$broker", "description": "Ask $broker what leverage they hold over civic filings."},
                ],
                "traces": [],
                "pressures": [
                    {
                        "id": "hush-payment",
                        "after": "14d",
                        "if": [
                            {"op": "fact_is", "fact": "registry-date-altered", "truth": True},
                        ],
                        "effects": [
                            {
                                "op": "money_transfer",
                                "from": "$registrar",
                                "to": "$broker",
                                "amount": 200,
                                "reason": "Private brokerage fee",
                                "allow_default": True,
                            },
                            {"op": "resolve_default"},
                        ],
                    }
                ],
                "resolutions": [
                    {
                        "id": "exposed-to-public",
                        "if": [
                            {"op": "fact_is", "fact": "registry-date-altered", "hidden": False},
                        ],
                        "effects": [
                            {
                                "op": "trace_appears",
                                "where_or_who": "$office",
                                "fact": "registry-audit-opened",
                                "title": "Civic audit: entry 4419",
                                "text": "Public audit opened into $registrar's alteration of entry 4419.",
                                "channel": "filing",
                            },
                        ],
                    }
                ],
                "default_outcomes": [
                    {
                        "id": "audit-leaked",
                        "chance": 1.0,
                        "effects": [
                            {
                                "op": "trace_appears",
                                "where_or_who": "$office",
                                "fact": "registry-audit-opened",
                                "title": "Quiet inquiry: entry 4419",
                                "text": "An anonymous filing flagged a timestamp mismatch on entry 4419.",
                                "channel": "filing",
                            }
                        ],
                    }
                ],
            }
        )

    for sit in situations:
        (root / "situations" / f"{sit['id']}.json").write_text(json.dumps(sit, indent=2), encoding="utf-8")

    return root
