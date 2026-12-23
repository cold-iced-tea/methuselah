#!/usr/bin/env python3
"""Validate Methuselah world content under content/.

Checks:
- kebab-case ids matching filenames and uniqueness
- place exit symmetry, graph connectivity, open_hours
- ship types, statuses, timetables/departure conditions, crew, contracts
- facts schema and about references
- people schedules: full 7-day coverage, zero gaps/overlaps, travel feasibility,
  open_hours compliance
- knowledge: unique (person, fact, source), valid structured sources,
  told_by existence and cycle-free provenance DAG
- situations: typed role variables everywhere (including prose), no leaked
  entity ids or display names, valid conditions/effects matching VOCABULARY.md,
  chance sums, >=3 independent ways in
- recast validation: Patient Margin situation recast with different people/ship,
  and registrar situation recast with different people/places
"""

from __future__ import annotations

import argparse
import heapq
import json
import re
import sys
from pathlib import Path
from typing import Any

ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
DUR_RE = re.compile(r"^[0-9]+[mhdw]$")
TIME_RE = re.compile(r"^([0-9]{2}):([0-9]{2})$")
VAR_RE = re.compile(r"\$([a-z][a-z0-9_]*)")
ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$")

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
EPOCH = "2260-08-14T06:50"

CONTRACT_STATES = {"offered", "signed", "active", "fulfilled", "breached", "cancelled"}
SHIP_STATES = {"berthed", "departed", "in_transit", "arrived", "grounded", "lost"}
ROLE_TYPES = {"person", "place", "ship", "object", "fact"}
OPS = {"==", "!=", "<", "<=", ">", ">="}

CONDITION_TYPES = {
    "always",
    "any",
    "asked_about",
    "contract_status",
    "fact_visible",
    "not",
    "person_knows",
    "ship_status",
    "trust_at_least",
    "value_compare",
}

EFFECT_TYPES = {
    "add_value",
    "adjust_trust",
    "contract_set",
    "emit_trace",
    "money_transfer",
    "person_job",
    "resolve_situation",
    "set_fact",
    "set_value",
    "ship_status",
}

RECAST_CASES = [
    {
        "name": "leaking-cargo-seal recast (Iron Lantern)",
        "situation": "leaking-cargo-seal",
        "bindings": {
            "ship": "iron-lantern",
            "captain": "harun-taleb",
            "first_mate": "sanaa-haddad",
            "junior_hand": "amara-ndiaye",
            "former_hand": "jorgen-maki",
            "creditor": "chidi-okonkwo",
            "applicant": "ravi-deshmukh",
            "fitter": "ishaan-okafor",
            "inspector": "meera-bhatt",
            "berth": "berths-north",
            "counter": "hiring-hall",
            "bunks": "old-company-decks-1",
            "port_office": "docks-concourse",
            "yard": "repair-yard",
        },
        "forbidden_terms": [
            "patient-margin",
            "Patient Margin",
            "captain-oyelaran",
            "Oyelaran",
            "ines-barrow",
            "Ines Barrow",
            "dov-amadi",
            "Dov Amadi",
            "wanjiru-lindqvist",
            "Wanjiru",
            "tunde-bhatt",
            "Tunde",
            "petra-solis",
            "Petra Solis",
            "tomas-vermeer",
            "Tomas Vermeer",
            "berth-14",
            "Berth 14",
        ],
    },
    {
        "name": "altered-death-record recast (different registrar & cast)",
        "situation": "altered-death-record",
        "bindings": {
            "registrar": "tomas-vermeer",
            "petitioner": "emeka-sorensen",
            "heir": "meera-bhatt",
            "oversight": "adaeze-rao",
            "witness": "wanjiru-lindqvist",
            "courier": "jorgen-maki",
            "registry": "port-office",
            "plaza": "docks-concourse",
            "clinic": "inner-rings-commons",
            "heir_desk": "hiring-hall",
        },
        "forbidden_terms": [
            "mirembe-castellanos",
            "Mirembe",
            "leocadia-nwosu",
            "Leocadia",
            "naomi-keller",
            "Naomi",
            "kofi-venkataraman",
            "Kofi",
            "sunniva-achebe",
            "Sunniva",
            "amara-ndiaye",
            "Amara",
            "civic-registry",
            "Civic Registry",
        ],
    },
]


def parse_time(value: str, allow_24: bool = False) -> int:
    m = TIME_RE.match(value)
    if not m:
        raise ValueError(f"bad time '{value}'")
    hh, mm = int(m.group(1)), int(m.group(2))
    if hh == 24 and mm == 0 and allow_24:
        return 1440
    if not (0 <= hh < 24 and 0 <= mm < 60):
        raise ValueError(f"out-of-range time '{value}'")
    return hh * 60 + mm


def load_dir(directory: Path, errors: list[str]) -> dict[str, dict[str, Any]]:
    items: dict[str, dict[str, Any]] = {}
    if not directory.is_dir():
        errors.append(f"missing directory: {directory}")
        return items
    for path in sorted(directory.glob("*.json")):
        stem = path.stem
        if not ID_RE.match(stem):
            errors.append(f"{path}: filename stem is not lowercase kebab-case")
        try:
            obj = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"{path}: invalid JSON: {exc}")
            continue
        if not isinstance(obj, dict):
            errors.append(f"{path}: top-level JSON must be an object")
            continue
        obj_id = obj.get("id")
        if not isinstance(obj_id, str) or not ID_RE.match(obj_id):
            errors.append(f"{path}: invalid id '{obj_id}'")
            continue
        if obj_id != stem:
            errors.append(f"{path}: id '{obj_id}' does not match filename stem '{stem}'")
        if obj_id in items:
            errors.append(f"{path}: duplicate id '{obj_id}'")
        items[obj_id] = obj
    return items


def all_pair_shortest_paths(places: dict[str, dict[str, Any]]) -> dict[str, dict[str, int]]:
    dist: dict[str, dict[str, int]] = {}
    for src in places:
        seen: dict[str, int] = {src: 0}
        heap: list[tuple[int, str]] = [(0, src)]
        while heap:
            d, u = heapq.heappop(heap)
            if d != seen.get(u):
                continue
            for ex in places[u].get("exits", []):
                v = ex["to"]
                if v not in places:
                    continue
                nd = d + int(ex["minutes"])
                if nd < seen.get(v, 10**9):
                    seen[v] = nd
                    heapq.heappush(heap, (nd, v))
        dist[src] = seen
    return dist


def check_role_match(
    role_spec: dict[str, Any],
    candidate_id: str,
    people: dict[str, dict[str, Any]],
    places: dict[str, dict[str, Any]],
    ships: dict[str, dict[str, Any]],
    facts: dict[str, dict[str, Any]],
) -> list[str]:
    errs: list[str] = []
    rtype = role_spec["type"]
    req = role_spec.get("requires", {})
    if rtype == "person":
        if candidate_id not in people:
            return [f"candidate '{candidate_id}' is not a person"]
        p = people[candidate_id]
        for skill in req.get("skills", []):
            if skill not in p.get("skills", []):
                errs.append(f"{candidate_id} missing skill '{skill}'")
        for trait in req.get("traits", []):
            if trait not in p.get("traits", []):
                errs.append(f"{candidate_id} missing trait '{trait}'")
        if "job_place" in req and p.get("job", {}).get("place") != req["job_place"]:
            errs.append(f"{candidate_id} job.place '{p.get('job', {}).get('place')}' != '{req['job_place']}'")
        if req.get("job_null") is True and p.get("job", {}).get("title") is not None:
            errs.append(f"{candidate_id} is not unemployed")
        if "min_age" in req and p.get("age", 0) < req["min_age"]:
            errs.append(f"{candidate_id} age {p.get('age')} < {req['min_age']}")
        if "max_age" in req and p.get("age", 999) > req["max_age"]:
            errs.append(f"{candidate_id} age {p.get('age')} > {req['max_age']}")
    elif rtype == "ship":
        if candidate_id not in ships:
            return [f"candidate '{candidate_id}' is not a ship"]
        s = ships[candidate_id]
        if "kind" in req and s.get("kind") != req["kind"]:
            errs.append(f"{candidate_id} kind '{s.get('kind')}' != '{req['kind']}'")
        if "status" in req and s.get("status") != req["status"]:
            errs.append(f"{candidate_id} status '{s.get('status')}' != '{req['status']}'")
    elif rtype == "place":
        if candidate_id not in places:
            return [f"candidate '{candidate_id}' is not a place"]
        pl = places[candidate_id]
        if "district" in req and pl.get("district") != req["district"]:
            errs.append(f"{candidate_id} district '{pl.get('district')}' != '{req['district']}'")
    elif rtype == "fact":
        if candidate_id not in facts:
            return [f"candidate '{candidate_id}' is not a fact"]
        f = facts[candidate_id]
        if "hidden" in req and f.get("hidden") != req["hidden"]:
            errs.append(f"{candidate_id} hidden {f.get('hidden')} != {req['hidden']}")
        if "truth" in req and f.get("truth") != req["truth"]:
            errs.append(f"{candidate_id} truth {f.get('truth')} != {req['truth']}")
    elif rtype == "object":
        if not isinstance(candidate_id, str) or not candidate_id:
            errs.append("object binding must be non-empty string")
    return errs


def walk_strings(obj: Any):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, list):
        for x in obj:
            yield from walk_strings(x)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(k, str):
                yield k
            yield from walk_strings(v)


def validate_condition(
    cond: Any,
    ctx: str,
    errors: list[str],
    used_conditions: set[str],
    people: dict[str, dict[str, Any]],
    places: dict[str, dict[str, Any]],
    ships: dict[str, dict[str, Any]],
    facts: dict[str, dict[str, Any]],
    role_map: dict[str, dict[str, Any]] | None = None,
) -> None:
    if not isinstance(cond, dict):
        errors.append(f"{ctx}: condition must be an object")
        return
    ctype = cond.get("type")
    if ctype not in CONDITION_TYPES:
        errors.append(f"{ctx}: unknown condition type '{ctype}'")
        return
    used_conditions.add(ctype)

    def check_ref(val: Any, allowed: set[str], label: str) -> None:
        if not isinstance(val, str):
            errors.append(f"{ctx}: {label} must be string")
            return
        if val == "$player":
            return
        if val.startswith("$"):
            rname = val[1:]
            if role_map is None or rname not in role_map:
                errors.append(f"{ctx}: unknown variable '{val}' for {label}")
            elif role_map[rname]["type"] not in allowed:
                errors.append(f"{ctx}: variable '{val}' has type '{role_map[rname]['type']}', expected {allowed}")
            return
        if "person" in allowed and val in people:
            return
        if "place" in allowed and val in places:
            return
        if "ship" in allowed and val in ships:
            return
        if "fact" in allowed and val in facts:
            return
        errors.append(f"{ctx}: unresolved {label} '{val}'")

    if ctype in {"always", "never"}:
        return
    if ctype == "not":
        validate_condition(cond.get("cond"), f"{ctx}.not", errors, used_conditions, people, places, ships, facts, role_map)
    elif ctype == "any":
        conds = cond.get("conds")
        if not isinstance(conds, list) or not conds:
            errors.append(f"{ctx}: 'any' requires non-empty conds list")
        else:
            for i, sub in enumerate(conds):
                validate_condition(sub, f"{ctx}.any[{i}]", errors, used_conditions, people, places, ships, facts, role_map)
    elif ctype == "fact_is":
        check_ref(cond.get("fact"), {"fact"}, "fact")
        if not isinstance(cond.get("truth"), bool):
            errors.append(f"{ctx}: fact_is.truth must be bool")
    elif ctype == "fact_visible":
        check_ref(cond.get("fact"), {"fact"}, "fact")
        if not isinstance(cond.get("hidden"), bool):
            errors.append(f"{ctx}: fact_visible.hidden must be bool")
    elif ctype == "person_knows":
        check_ref(cond.get("person"), {"person"}, "person")
        check_ref(cond.get("fact"), {"fact"}, "fact")
    elif ctype == "asked_about":
        if not isinstance(cond.get("topic"), str) or not cond["topic"].strip():
            errors.append(f"{ctx}: asked_about.topic must be non-empty string")
    elif ctype == "trust_at_least":
        check_ref(cond.get("person"), {"person"}, "person")
        check_ref(cond.get("other"), {"person"}, "other")
        if not isinstance(cond.get("min"), (int, float)):
            errors.append(f"{ctx}: trust_at_least.min must be numeric")
    elif ctype == "money_at_least":
        check_ref(cond.get("person"), {"person"}, "person")
        if not isinstance(cond.get("amount"), int):
            errors.append(f"{ctx}: money_at_least.amount must be int")
    elif ctype == "contract_status":
        if not isinstance(cond.get("contract"), str) or not cond["contract"]:
            errors.append(f"{ctx}: contract_status.contract must be string")
        if cond.get("status") not in CONTRACT_STATES:
            errors.append(f"{ctx}: invalid contract status '{cond.get('status')}'")
    elif ctype == "value_compare":
        check_ref(cond.get("subject"), {"person", "place", "ship", "object"}, "subject")
        if not isinstance(cond.get("key"), str) or not cond["key"]:
            errors.append(f"{ctx}: value_compare.key must be string")
        if cond.get("op") not in OPS:
            errors.append(f"{ctx}: invalid op '{cond.get('op')}'")
        if "value" not in cond:
            errors.append(f"{ctx}: value_compare missing value")
    elif ctype == "ship_status":
        check_ref(cond.get("ship"), {"ship"}, "ship")
        if cond.get("status") not in SHIP_STATES:
            errors.append(f"{ctx}: invalid ship status '{cond.get('status')}'")
    elif ctype == "elapsed_at_least":
        if not isinstance(cond.get("duration"), str) or not DUR_RE.match(cond["duration"]):
            errors.append(f"{ctx}: invalid duration '{cond.get('duration')}'")
    elif ctype == "person_at":
        check_ref(cond.get("person"), {"person"}, "person")
        check_ref(cond.get("place"), {"place"}, "place")


def validate_effect(
    eff: Any,
    ctx: str,
    errors: list[str],
    used_effects: set[str],
    role_map: dict[str, dict[str, Any]],
    situation_id: str,
    valid_outcomes: set[str],
) -> None:
    if not isinstance(eff, dict):
        errors.append(f"{ctx}: effect must be an object")
        return
    etype = eff.get("type")
    if etype not in EFFECT_TYPES:
        errors.append(f"{ctx}: unknown effect type '{etype}'")
        return
    used_effects.add(etype)

    def check_var(val: Any, allowed: set[str], label: str, allow_system: bool = False) -> None:
        if not isinstance(val, str) or not val:
            errors.append(f"{ctx}: {label} must be non-empty string")
            return
        if allow_system and (
            val.startswith("hold:")
            or val.startswith("escrow:")
            or val.startswith("external:")
            or val == "civic:treasury"
        ):
            return
        if val == "$player":
            return
        if val.startswith("$"):
            rname = val[1:]
            if rname not in role_map:
                errors.append(f"{ctx}: unknown role variable '{val}' for {label}")
            elif role_map[rname]["type"] not in allowed:
                errors.append(f"{ctx}: variable '{val}' has type '{role_map[rname]['type']}', expected {allowed}")
            return
        errors.append(f"{ctx}: literal reference '{val}' not allowed in situation; use $role variable")

    if etype == "money_transfer":
        check_var(eff.get("from"), {"person", "ship", "place"}, "from", allow_system=True)
        check_var(eff.get("to"), {"person", "ship", "place"}, "to", allow_system=True)
        if not isinstance(eff.get("amount"), int) or eff["amount"] <= 0:
            errors.append(f"{ctx}: money_transfer.amount must be positive int")
        if not isinstance(eff.get("memo"), str) or not eff["memo"]:
            errors.append(f"{ctx}: money_transfer.memo required")
    elif etype == "contract_set":
        if not isinstance(eff.get("contract"), str) or not ID_RE.match(eff["contract"]):
            errors.append(f"{ctx}: invalid contract id '{eff.get('contract')}'")
        if eff.get("status") not in CONTRACT_STATES:
            errors.append(f"{ctx}: invalid contract status '{eff.get('status')}'")
        for party in eff.get("parties", []):
            check_var(party, {"person", "ship", "place"}, "party")
    elif etype == "person_move":
        check_var(eff.get("person"), {"person"}, "person")
        check_var(eff.get("to"), {"place"}, "to")
    elif etype == "person_job":
        check_var(eff.get("person"), {"person"}, "person")
        if eff.get("place") is not None:
            check_var(eff.get("place"), {"place"}, "place")
        if not isinstance(eff.get("pay"), int):
            errors.append(f"{ctx}: person_job.pay must be int")
    elif etype == "learn_fact":
        check_var(eff.get("person"), {"person"}, "person")
        check_var(eff.get("fact"), {"fact"}, "fact")
        if not isinstance(eff.get("source"), str) or not eff["source"]:
            errors.append(f"{ctx}: learn_fact.source required")
    elif etype == "set_fact":
        check_var(eff.get("fact"), {"fact"}, "fact")
        if "truth" not in eff and "hidden" not in eff:
            errors.append(f"{ctx}: set_fact needs truth and/or hidden")
    elif etype == "set_value":
        check_var(eff.get("subject"), {"person", "place", "ship", "object"}, "subject")
        if not isinstance(eff.get("key"), str) or not eff["key"]:
            errors.append(f"{ctx}: set_value.key required")
        if "value" not in eff:
            errors.append(f"{ctx}: set_value.value required")
    elif etype == "add_value":
        check_var(eff.get("subject"), {"person", "place", "ship", "object"}, "subject")
        if not isinstance(eff.get("key"), str) or not eff["key"]:
            errors.append(f"{ctx}: add_value.key required")
        if not isinstance(eff.get("delta"), (int, float)):
            errors.append(f"{ctx}: add_value.delta must be numeric")
    elif etype == "ship_status":
        check_var(eff.get("ship"), {"ship"}, "ship")
        if eff.get("status") not in SHIP_STATES:
            errors.append(f"{ctx}: invalid ship status '{eff.get('status')}'")
    elif etype == "emit_trace":
        check_var(eff.get("where"), {"place", "person"}, "where")
        check_var(eff.get("fact"), {"fact"}, "fact")
        if eff.get("visibility") not in {"public", "private"}:
            errors.append(f"{ctx}: emit_trace.visibility must be public or private")
        if not isinstance(eff.get("text"), str) or not eff["text"]:
            errors.append(f"{ctx}: emit_trace.text required")
    elif etype == "resolve_situation":
        if eff.get("situation") != situation_id:
            errors.append(f"{ctx}: resolve_situation.situation '{eff.get('situation')}' != '{situation_id}'")
        if eff.get("outcome") not in valid_outcomes:
            errors.append(f"{ctx}: unknown outcome '{eff.get('outcome')}'")
    elif etype == "adjust_trust":
        check_var(eff.get("person"), {"person"}, "person")
        check_var(eff.get("other"), {"person"}, "other")
        if not isinstance(eff.get("delta"), int):
            errors.append(f"{ctx}: adjust_trust.delta must be int")


def validate_vocabulary_doc(
    content_dir: Path, used_conditions: set[str], used_effects: set[str], errors: list[str]
) -> None:
    vocab_path = content_dir / "VOCABULARY.md"
    if not vocab_path.is_file():
        errors.append(f"missing {vocab_path}")
        return
    text = vocab_path.read_text(encoding="utf-8")
    sections = re.split(r"^##\s+[0-9]+\.\s+", text, flags=re.MULTILINE)
    cond_text = next((s for s in sections if s.startswith("Conditions")), "")
    eff_text = next((s for s in sections if s.startswith("Effects")), "")
    doc_conds = set(re.findall(r"^\|\s*`([a-z_]+)`\s*\|", cond_text, flags=re.MULTILINE)) - {"type"}
    doc_effs = set(re.findall(r"^\|\s*`([a-z_]+)`\s*\|", eff_text, flags=re.MULTILINE)) - {"type"}
    for c in sorted(used_conditions - doc_conds):
        errors.append(f"condition '{c}' used in content but missing from VOCABULARY.md")
    for c in sorted(doc_conds - used_conditions):
        errors.append(f"condition '{c}' listed in VOCABULARY.md but never used in content")
    for e in sorted(used_effects - doc_effs):
        errors.append(f"effect '{e}' used in content but missing from VOCABULARY.md")
    for e in sorted(doc_effs - used_effects):
        errors.append(f"effect '{e}' listed in VOCABULARY.md but never used in content")


def render_with_bindings(text: str, bindings: dict[str, str], display: dict[str, str]) -> str:
    def repl(m: re.Match[str]) -> str:
        key = m.group(1)
        if key == "player":
            return "Player"
        if key in bindings:
            val = bindings[key]
            return display.get(val, val)
        return m.group(0)

    return VAR_RE.sub(repl, text)


def validate_recasts(
    situations: dict[str, dict[str, Any]],
    people: dict[str, dict[str, Any]],
    places: dict[str, dict[str, Any]],
    ships: dict[str, dict[str, Any]],
    facts: dict[str, dict[str, Any]],
    errors: list[str],
) -> list[str]:
    messages: list[str] = []
    display: dict[str, str] = {}
    for k, v in people.items():
        display[k] = v["name"]
    for k, v in places.items():
        display[k] = v["name"]
    for k, v in ships.items():
        display[k] = v["name"]
    for k, v in facts.items():
        display[k] = k

    for case in RECAST_CASES:
        sid = case["situation"]
        sit = situations.get(sid)
        if not sit:
            errors.append(f"recast '{case['name']}': missing situation '{sid}'")
            continue
        role_map = {r["role"]: r for r in sit["roles"]}
        bindings: dict[str, str] = {}
        for rname, rspec in role_map.items():
            if rname in case["bindings"]:
                bindings[rname] = case["bindings"][rname]
            elif rspec["type"] == "object" and rspec.get("label"):
                bindings[rname] = rspec["label"]
            else:
                bindings[rname] = rspec.get("cast", rspec.get("label", rname))

        recast_errs: list[str] = []
        used_people: set[str] = set()
        for rname, rspec in role_map.items():
            if rname in case["bindings"]:
                cid = bindings[rname]
                recast_errs.extend(
                    f"role '{rname}': {e}" for e in check_role_match(rspec, cid, people, places, ships, facts)
                )
                if rspec["type"] == "person":
                    if cid in used_people:
                        recast_errs.append(f"role '{rname}': duplicate person binding '{cid}'")
                    used_people.add(cid)

        # Render prose fields and ensure no forbidden original terms leak and no unresolved $var remains.
        prose_texts = [sit["summary"]]
        for coll in ("pressures", "resolutions", "default_outcomes", "traces", "ways_in"):
            for entry in sit.get(coll, []):
                for field in ("summary", "text", "description", "label"):
                    if field in entry:
                        prose_texts.append(entry[field])
        for raw in prose_texts:
            rendered = render_with_bindings(raw, bindings, display)
            leftover = [m.group(0) for m in VAR_RE.finditer(rendered) if m.group(1) != "player"]
            if leftover:
                recast_errs.append(f"unresolved variables in rendered text: {leftover}")
            for term in case["forbidden_terms"]:
                if term in rendered:
                    recast_errs.append(f"leaked original term '{term}' in rendered text: {rendered}")

        if recast_errs:
            for e in recast_errs:
                errors.append(f"recast '{case['name']}': {e}")
        else:
            sample = render_with_bindings(sit["summary"], bindings, display)
            messages.append(f"PASS recast: {case['name']} -> {sample}")
    return messages


def validate_content(content_dir: Path) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    notes: list[str] = []

    places = load_dir(content_dir / "places", errors)
    ships = load_dir(content_dir / "ships", errors)
    facts = load_dir(content_dir / "facts", errors)
    people = load_dir(content_dir / "people", errors)
    situations = load_dir(content_dir / "situations", errors)

    # Cross-category ID uniqueness.
    seen_ids: dict[str, str] = {}
    for cat, mapping in (
        ("places", places),
        ("ships", ships),
        ("facts", facts),
        ("people", people),
        ("situations", situations),
    ):
        for oid in mapping:
            if oid in seen_ids:
                errors.append(f"id '{oid}' collides between {seen_ids[oid]} and {cat}")
            seen_ids[oid] = cat

    used_conditions: set[str] = set()
    used_effects: set[str] = set()

    # 1. Places: symmetric exits, connectivity, open_hours.
    for pid, pl in places.items():
        oh = pl.get("open_hours", {})
        if not isinstance(oh, dict) or not oh.get("days"):
            errors.append(f"place '{pid}': missing open_hours")
        else:
            for d in oh["days"]:
                if d not in DAYS:
                    errors.append(f"place '{pid}': bad day '{d}' in open_hours")
            try:
                fmin = parse_time(oh["from"])
                tmin = parse_time(oh["to"], allow_24=True)
                if fmin >= tmin:
                    errors.append(f"place '{pid}': open_hours from >= to")
            except (KeyError, ValueError) as exc:
                errors.append(f"place '{pid}': bad open_hours ({exc})")

        exit_map: dict[str, int] = {}
        for ex in pl.get("exits", []):
            to = ex.get("to")
            mins = ex.get("minutes")
            if to not in places:
                errors.append(f"place '{pid}': exit target '{to}' does not exist")
                continue
            if to == pid:
                errors.append(f"place '{pid}': self-exit")
            if not isinstance(mins, int) or mins <= 0:
                errors.append(f"place '{pid}': exit to '{to}' minutes must be positive int")
            if to in exit_map:
                errors.append(f"place '{pid}': duplicate exit to '{to}'")
            exit_map[to] = mins

        for to, mins in exit_map.items():
            rev = {e["to"]: e["minutes"] for e in places[to].get("exits", [])}
            if rev.get(pid) != mins:
                errors.append(f"place '{pid}': asymmetric exit to '{to}' ({mins}m vs reverse {rev.get(pid)})")

    shortest = all_pair_shortest_paths(places)
    for src in places:
        missing = set(places) - set(shortest.get(src, {}))
        if missing:
            errors.append(f"place '{src}': unreachable places {sorted(missing)}")

    # 2. Ships.
    for sid, sh in ships.items():
        kind = sh.get("kind")
        if kind not in {"independent", "scheduled"}:
            errors.append(f"ship '{sid}': invalid kind '{kind}'")
        if sh.get("status") not in SHIP_STATES:
            errors.append(f"ship '{sid}': invalid status '{sh.get('status')}'")
        if sh.get("berth") not in places:
            errors.append(f"ship '{sid}': unknown berth '{sh.get('berth')}'")
        if kind == "scheduled":
            if not isinstance(sh.get("timetable"), dict):
                errors.append(f"ship '{sid}': scheduled ship requires timetable")
            if sh.get("departure_conditions") is not None:
                errors.append(f"ship '{sid}': scheduled ship must have departure_conditions: null")
        if kind == "independent":
            if not isinstance(sh.get("departure_conditions"), dict):
                errors.append(f"ship '{sid}': independent ship requires departure_conditions")
            if sh.get("timetable") is not None:
                errors.append(f"ship '{sid}': independent ship must have timetable: null")
        for member in sh.get("crew", []):
            cp = member.get("person")
            if cp is not None and cp not in people:
                errors.append(f"ship '{sid}': unknown crew person '{cp}'")
        for contract in sh.get("contracts", []):
            if contract.get("status") not in CONTRACT_STATES:
                errors.append(f"ship '{sid}': contract '{contract.get('id')}' invalid status")
            for party in contract.get("parties", []):
                if party not in ships and party not in people and party not in places:
                    errors.append(f"ship '{sid}': contract '{contract.get('id')}' unknown party '{party}'")

    # 3. Facts.
    for fid, fa in facts.items():
        if not isinstance(fa.get("truth"), bool):
            errors.append(f"fact '{fid}': truth must be bool")
        if not isinstance(fa.get("hidden"), bool):
            errors.append(f"fact '{fid}': hidden must be bool")
        if not isinstance(fa.get("statement"), str) or not fa["statement"].strip():
            errors.append(f"fact '{fid}': empty statement")
        for target in fa.get("about", []):
            if target not in people and target not in places and target not in ships:
                errors.append(f"fact '{fid}': about references unknown entity '{target}'")

    # 4. People: schedules, relationships, knowledge.
    known_by_person: dict[str, set[str]] = {}
    told_edges: list[tuple[str, str, str]] = []  # (listener, speaker, fact)

    for pid, pe in people.items():
        if pe.get("home") not in places:
            errors.append(f"person '{pid}': unknown home '{pe.get('home')}'")
        job = pe.get("job", {})
        if job.get("place") is not None and job.get("place") not in places:
            errors.append(f"person '{pid}': unknown job.place '{job.get('place')}'")
        if not isinstance(pe.get("money"), int) or pe["money"] < 0:
            errors.append(f"person '{pid}': invalid money '{pe.get('money')}'")

        for rel in pe.get("relationships", []):
            to = rel.get("to")
            if to not in people or to == pid:
                errors.append(f"person '{pid}': invalid relationship target '{to}'")
            trust = rel.get("trust", 0)
            if not isinstance(trust, int) or not (-100 <= trust <= 100):
                errors.append(f"person '{pid}': relationship trust out of [-100, 100]: {trust}")

        # Expand week schedule: day index 0..6, slots covering [0, 1440).
        day_slots: dict[int, list[tuple[int, int, str, str]]] = {i: [] for i in range(7)}
        for idx, entry in enumerate(pe.get("schedule", [])):
            pl = entry.get("place")
            if pl not in places:
                errors.append(f"person '{pid}': schedule[{idx}] unknown place '{pl}'")
                continue
            try:
                fmin = parse_time(entry["from"])
                tmin = parse_time(entry["to"], allow_24=True)
            except (KeyError, ValueError) as exc:
                errors.append(f"person '{pid}': schedule[{idx}] bad time ({exc})")
                continue
            if fmin >= tmin:
                errors.append(f"person '{pid}': schedule[{idx}] from >= to")
                continue
            act = entry.get("activity", "")
            for d in entry.get("days", []):
                if d not in DAYS:
                    errors.append(f"person '{pid}': schedule[{idx}] bad day '{d}'")
                    continue
                day_slots[DAYS.index(d)].append((fmin, tmin, pl, act))

        # Check zero gaps, zero overlaps, open_hours.
        week_seq: list[tuple[int, int, int, str, str]] = []
        for di in range(7):
            slots = sorted(day_slots[di], key=lambda x: (x[0], x[1]))
            cursor = 0
            for fmin, tmin, pl, act in slots:
                if fmin > cursor:
                    errors.append(f"person '{pid}': schedule gap on {DAYS[di]} {cursor}..{fmin}")
                elif fmin < cursor:
                    errors.append(f"person '{pid}': schedule overlap on {DAYS[di]} at {fmin}")
                cursor = tmin
                week_seq.append((di, fmin, tmin, pl, act))
                # Non-transit blocks must fall inside place open_hours.
                if not act.startswith("Transit to "):
                    oh = places[pl]["open_hours"]
                    of = parse_time(oh["from"])
                    ot = parse_time(oh["to"], allow_24=True)
                    if DAYS[di] not in oh["days"] or fmin < of or tmin > ot:
                        errors.append(
                            f"person '{pid}': scheduled at '{pl}' outside open_hours on {DAYS[di]} {fmin}..{tmin}"
                        )
            if cursor != 1440:
                errors.append(f"person '{pid}': schedule ends at {cursor} on {DAYS[di]} (expected 1440)")

        # Check travel feasibility around the full week loop.
        n = len(week_seq)
        for i in range(n):
            di, fmin, tmin, pl, act = week_seq[i]
            dur = tmin - fmin
            prev_pl = week_seq[(i - 1) % n][3]
            next_pl = week_seq[(i + 1) % n][3]
            if act.startswith("Transit to "):
                req_min = shortest.get(prev_pl, {}).get(next_pl, 10**9)
                if dur < req_min:
                    errors.append(
                        f"person '{pid}': transit on {DAYS[di]} {fmin}..{tmin} ({dur}m) too short for {prev_pl} -> {next_pl} ({req_min}m)"
                    )
            elif pl != prev_pl:
                req_min = shortest.get(prev_pl, {}).get(pl, 10**9)
                if dur < req_min:
                    errors.append(
                        f"person '{pid}': jump {prev_pl} -> {pl} on {DAYS[di]} ({dur}m < {req_min}m)"
                    )

        # Knowledge checks.
        seen_claims: set[tuple[str, str]] = set()
        known_by_person[pid] = set()
        for kidx, claim in enumerate(pe.get("knows", [])):
            fid = claim.get("fact")
            src = claim.get("source")
            if fid not in facts:
                errors.append(f"person '{pid}': knows[{kidx}] unknown fact '{fid}'")
                continue
            if not isinstance(src, str) or not src.strip() or ":" not in src:
                errors.append(f"person '{pid}': knows[{kidx}] invalid source '{src}'")
                continue
            if (fid, src) in seen_claims:
                errors.append(f"person '{pid}': duplicate knowledge claim ({fid}, {src})")
            seen_claims.add((fid, src))
            known_by_person[pid].add(fid)

            learned_at = claim.get("learned_at", EPOCH)
            if not isinstance(learned_at, str) or not ISO_RE.match(learned_at) or learned_at > EPOCH:
                errors.append(f"person '{pid}': knows[{kidx}] invalid learned_at '{learned_at}'")

            prefix, rest = src.split(":", 1)
            if prefix == "witnessed":
                if rest not in places and rest not in ships:
                    errors.append(f"person '{pid}': witnessed source '{src}' unknown place/ship")
            elif prefix == "told_by":
                if rest not in people or rest == pid:
                    errors.append(f"person '{pid}': told_by source '{src}' invalid speaker")
                else:
                    told_edges.append((pid, rest, fid))
            elif prefix == "document":
                parts = rest.split(":", 1)
                if len(parts) != 2 or parts[0] not in places or not parts[1]:
                    errors.append(f"person '{pid}': document source '{src}' invalid format")
            elif prefix in {"overheard", "public"}:
                if rest not in places:
                    errors.append(f"person '{pid}': {prefix} source '{src}' unknown place")
            elif prefix == "personal":
                if not rest:
                    errors.append(f"person '{pid}': personal source '{src}' needs label")
            else:
                errors.append(f"person '{pid}': unknown source prefix '{prefix}' in '{src}'")

            for widx, wcond in enumerate(claim.get("willing_when", [])):
                validate_condition(
                    wcond,
                    f"person '{pid}'.knows[{kidx}].willing_when[{widx}]",
                    errors,
                    used_conditions,
                    people,
                    places,
                    ships,
                    facts,
                )

    # Check told_by speaker actually knows the fact, and DAG has no cycles.
    for listener, speaker, fid in told_edges:
        if fid not in known_by_person.get(speaker, set()):
            errors.append(f"knowledge: '{listener}' told '{fid}' by '{speaker}', who does not know it")

    # Cycle detection per fact on told_by graph.
    adj: dict[tuple[str, str], list[str]] = {}
    for listener, speaker, fid in told_edges:
        adj.setdefault((listener, fid), []).append(speaker)
    for listener, _, fid in told_edges:
        visiting: set[str] = set()
        visited: set[str] = set()

        def dfs(node: str) -> None:
            if node in visiting:
                errors.append(f"knowledge cycle for fact '{fid}' involving '{node}'")
                return
            if node in visited:
                return
            visiting.add(node)
            for nxt in adj.get((node, fid), []):
                dfs(nxt)
            visiting.remove(node)
            visited.add(node)

        dfs(listener)

    # 5. Situations.
    forbidden_literals: set[str] = set()
    for oid, obj in people.items():
        forbidden_literals.add(oid)
        forbidden_literals.add(obj["name"])
    for oid, obj in ships.items():
        forbidden_literals.add(oid)
        forbidden_literals.add(obj["name"])
    for oid, obj in places.items():
        forbidden_literals.add(oid)
        forbidden_literals.add(obj["name"])

    for sid, sit in situations.items():
        roles = sit.get("roles", [])
        role_map: dict[str, dict[str, Any]] = {}
        for r in roles:
            rname = r.get("role")
            rtype = r.get("type")
            if not isinstance(rname, str) or not re.match(r"^[a-z][a-z0-9_]*$", rname):
                errors.append(f"situation '{sid}': invalid role name '{rname}'")
                continue
            if rtype not in ROLE_TYPES:
                errors.append(f"situation '{sid}': role '{rname}' invalid type '{rtype}'")
                continue
            if rname in role_map:
                errors.append(f"situation '{sid}': duplicate role '{rname}'")
            role_map[rname] = r
            if "cast" in r:
                for err in check_role_match(r, r["cast"], people, places, ships, facts):
                    errors.append(f"situation '{sid}': default cast for '{rname}' failed: {err}")

        # Check hidden_facts use $fact variables.
        for hf in sit.get("hidden_facts", []):
            if not isinstance(hf, str) or not hf.startswith("$") or hf[1:] not in role_map:
                errors.append(f"situation '{sid}': hidden_fact '{hf}' must be a $fact role variable")
            elif role_map[hf[1:]]["type"] != "fact":
                errors.append(f"situation '{sid}': hidden_fact '{hf}' must have role type 'fact'")

        # Check ways_in >= 3 independent entries with distinct where_or_who.
        ways_in = sit.get("ways_in", [])
        if len(ways_in) < 3:
            errors.append(f"situation '{sid}': needs at least 3 ways_in (has {len(ways_in)})")
        way_spots = [w.get("where_or_who") for w in ways_in]
        if len(set(way_spots)) != len(way_spots):
            errors.append(f"situation '{sid}': ways_in must use distinct where_or_who entries")
        for w in ways_in:
            loc = w.get("where_or_who", "")
            if not loc.startswith("$") or loc[1:] not in role_map:
                errors.append(f"situation '{sid}': ways_in '{w.get('id')}' invalid where_or_who '{loc}'")

        # Check default_outcomes chances sum to 1.0.
        outcomes = sit.get("default_outcomes", [])
        if not outcomes:
            errors.append(f"situation '{sid}': missing default_outcomes")
        else:
            total = sum(o.get("chance", 0) for o in outcomes)
            if abs(total - 1.0) > 1e-6:
                errors.append(f"situation '{sid}': default_outcomes chances sum to {total} (expected 1.0)")

        valid_outcomes = {r["id"] for r in sit.get("resolutions", [])} | {o["id"] for o in outcomes}

        # Check initial_values, pressures, resolutions, default_outcomes.
        for iv in sit.get("initial_values", []):
            subj = iv.get("subject", "")
            if not subj.startswith("$") or subj[1:] not in role_map:
                errors.append(f"situation '{sid}': initial_values subject '{subj}' must be role variable")

        for pr in sit.get("pressures", []):
            if not DUR_RE.match(pr.get("after", "")):
                errors.append(f"situation '{sid}': pressure '{pr.get('id')}' invalid after '{pr.get('after')}'")
            for c in pr.get("if", []):
                validate_condition(c, f"situation '{sid}'.pressure[{pr.get('id')}]", errors, used_conditions, people, places, ships, facts, role_map)
            for e in pr.get("effects", []):
                validate_effect(e, f"situation '{sid}'.pressure[{pr.get('id')}]", errors, used_effects, role_map, sid, valid_outcomes)

        for res in sit.get("resolutions", []):
            for c in res.get("if", []):
                validate_condition(c, f"situation '{sid}'.resolution[{res.get('id')}]", errors, used_conditions, people, places, ships, facts, role_map)
            for e in res.get("effects", []):
                validate_effect(e, f"situation '{sid}'.resolution[{res.get('id')}]", errors, used_effects, role_map, sid, valid_outcomes)

        for out in outcomes:
            for e in out.get("effects", []):
                validate_effect(e, f"situation '{sid}'.default_outcome[{out.get('id')}]", errors, used_effects, role_map, sid, valid_outcomes)

        for tr in sit.get("traces", []):
            if not DUR_RE.match(tr.get("when", "")):
                errors.append(f"situation '{sid}': trace '{tr.get('id')}' invalid when '{tr.get('when')}'")
            loc = tr.get("where_or_who", "")
            if not loc.startswith("$") or loc[1:] not in role_map:
                errors.append(f"situation '{sid}': trace '{tr.get('id')}' invalid where_or_who '{loc}'")

        # Ensure zero leaked literal entity IDs or display names outside roles[].cast / roles[].requires.
        sit_without_roles = {k: v for k, v in sit.items() if k != "roles"}
        for s in walk_strings(sit_without_roles):
            for m in VAR_RE.finditer(s):
                vname = m.group(1)
                if vname != "player" and vname not in role_map:
                    errors.append(f"situation '{sid}': undeclared variable '${vname}' in '{s}'")
            for lit in forbidden_literals:
                if lit in s:
                    errors.append(f"situation '{sid}': literal entity '{lit}' found in '{s}'")

    validate_vocabulary_doc(content_dir, used_conditions, used_effects, errors)
    notes.extend(validate_recasts(situations, people, places, ships, facts, errors))
    notes.insert(
        0,
        f"Loaded {len(places)} places, {len(ships)} ships, {len(facts)} facts, "
        f"{len(people)} people, {len(situations)} situations.",
    )
    notes.insert(
        1,
        f"Conditions used ({len(used_conditions)}): {', '.join(sorted(used_conditions))}",
    )
    notes.insert(
        2,
        f"Effects used ({len(used_effects)}): {', '.join(sorted(used_effects))}",
    )
    return errors, notes


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Methuselah world content.")
    parser.add_argument("content_dir", nargs="?", default="content", help="Path to content/ directory")
    args = parser.parse_args()

    errors, notes = validate_content(Path(args.content_dir))
    for note in notes:
        print(note)
    if errors:
        print(f"\nFAILED with {len(errors)} error(s):", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1
    print("\nOK: content validation passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
