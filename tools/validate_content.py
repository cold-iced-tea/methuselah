#!/usr/bin/env python3
"""Validate Methuselah world content under content/.

Checks:
- kebab-case ids matching filenames and uniqueness
- place exit symmetry, graph connectivity, open_hours
- ship types, statuses, berth/yard, timetables/departure conditions, crew, contracts
- facts schema and about references
- people schedules: full 7-day coverage, zero gaps/overlaps, travel feasibility,
  open_hours compliance
- knowledge: unique (person, fact, source), valid structured sources,
  told_by existence and cycle-free provenance DAG
- opening.json: <=150 words, player-safe, known places/people exist
- situations: typed role variables everywhere (including fact_templates,
  contract roles/id_templates, actions, pressures, resolutions, outcomes,
  traces, ways_in, and prose), grouped `from` bindings resolved from ship files,
  no fallback when a role lacks a qualified candidate, >=3 independent ways in
- vocabulary parity with content/VOCABULARY.md (allowing reserved `person_dies`)
- BFS reachability search for every resolution from content/opening.json
- full-string recast rendering that fails if any replaced default-cast name,
  id, ship, or place remains anywhere in the recast output
"""

from __future__ import annotations

import argparse
import heapq
import json
import re
import sys
from collections import deque
from pathlib import Path
from typing import Any

ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
DUR_RE = re.compile(r"^[0-9]+[mhdw]$")
TIME_RE = re.compile(r"^([0-9]{2}):([0-9]{2})$")
VAR_RE = re.compile(r"\$([a-z][a-z0-9_]*(?:\.(?:first_name|berth_pay|berth_weeks))?)")
ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$")

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
EPOCH = "2260-08-14T06:50"

CONTRACT_STATES = {"offered", "signed", "active", "fulfilled", "breached", "cancelled"}
SHIP_STATES = {"berthed", "departed", "in_transit", "arrived", "grounded", "lost"}
ROLE_TYPES = {"person", "place", "ship", "object", "fact", "contract"}
OPS = {"==", "!=", "<", "<=", ">", ">="}

RESERVED_EFFECTS = {"person_dies"}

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
    "learn_fact",
    "money_transfer",
    "person_dies",
    "person_job",
    "person_joins_crew",
    "person_move",
    "resolve_situation",
    "schedule",
    "set_fact",
    "set_value",
    "ship_status",
}

# Recast cases omit roles derived via `from` (captain, first_mate, junior_hand,
# berth, yard, counter, bunks, port_office for leaking-cargo-seal; registry for
# altered-death-record) so the validator proves grouped bindings come directly
# from the bound ship or person.
RECAST_CASES = [
    {
        "name": "leaking-cargo-seal recast (Iron Lantern)",
        "situation": "leaking-cargo-seal",
        "bindings": {
            "ship": "iron-lantern",
            "former_hand": "jorgen-maki",
            "creditor": "chidi-okonkwo",
            "applicant": "ravi-deshmukh",
            "fitter": "ishaan-okafor",
            "inspector": "meera-bhatt",
        },
        "forbidden_terms": [
            "patient-margin",
            "Patient Margin",
            "captain-oyelaran",
            "Oyelaran",
            "ines-barrow",
            "Ines Barrow",
            "Ines",
            "teo",
            "Teo",
            "dov-amadi",
            "Dov Amadi",
            "Dov",
            "wanjiru-lindqvist",
            "Wanjiru",
            "tunde-bhatt",
            "Tunde",
            "petra-solis",
            "Petra Solis",
            "Petra",
            "tomas-vermeer",
            "Tomas Vermeer",
            "Tomas",
            "berth-14",
            "Berth 14",
            "wanjiru-counter",
            "Wanjiru's Counter",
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
            "plaza": "docks-concourse",
            "clinic": "clinic-spinning-ward",
            "heir_desk": "hiring-hall",
        },
        "forbidden_terms": [
            "mirembe-castellanos",
            "Mirembe",
            "leocadia-nwosu",
            "Leocadia",
            "Nwosu",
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
            "middle-rings-plaza",
            "Middle Rings Plaza",
            "claims-exchange",
            "Claims Exchange",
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
        for tag in req.get("tags", []):
            if tag not in pl.get("tags", []):
                errs.append(f"{candidate_id} missing tag '{tag}'")
    elif rtype == "fact":
        if candidate_id not in facts:
            return [f"candidate '{candidate_id}' is not a fact"]
        f = facts[candidate_id]
        if "hidden" in req and f.get("hidden") != req["hidden"]:
            errs.append(f"{candidate_id} hidden {f.get('hidden')} != {req['hidden']}")
        if "truth" in req and f.get("truth") != req["truth"]:
            errs.append(f"{candidate_id} truth {f.get('truth')} != {req['truth']}")
    elif rtype in {"object", "contract"}:
        if not isinstance(candidate_id, str) or not candidate_id:
            errs.append(f"{rtype} binding must be non-empty string")
    return errs


def qualified_candidates(
    role_spec: dict[str, Any],
    people: dict[str, dict[str, Any]],
    places: dict[str, dict[str, Any]],
    ships: dict[str, dict[str, Any]],
    facts: dict[str, dict[str, Any]],
) -> list[str]:
    pool: dict[str, dict[str, Any]]
    rtype = role_spec["type"]
    if rtype == "person":
        pool = people
    elif rtype == "place":
        pool = places
    elif rtype == "ship":
        pool = ships
    elif rtype == "fact":
        pool = facts
    else:
        return [role_spec.get("cast", role_spec.get("label", role_spec["role"]))]
    return [cid for cid in pool if not check_role_match(role_spec, cid, people, places, ships, facts)]


def resolve_from_selector(
    selector: str,
    bindings: dict[str, str],
    ships: dict[str, dict[str, Any]],
    people: dict[str, dict[str, Any]] | None = None,
) -> tuple[str | None, str | None]:
    if not selector.startswith("$") or "." not in selector:
        return None, f"invalid from selector '{selector}'"
    parts = selector[1:].split(".")
    src_role = parts[0]
    src_id = bindings.get(src_role)
    if people and src_id and src_id in people:
        p = people[src_id]
        if len(parts) == 2 and parts[1] == "home":
            val = p.get("home")
            if isinstance(val, str) and val:
                return val, None
            return None, f"person '{src_id}' missing home"
        if len(parts) == 2 and parts[1] == "job_place":
            val = p.get("job", {}).get("place")
            if isinstance(val, str) and val:
                return val, None
            return None, f"person '{src_id}' missing job.place"
    if not src_id or src_id not in ships:
        return None, f"from selector '{selector}' requires bound ship or person role '${src_role}'"
    ship = ships[src_id]
    if len(parts) == 2:
        val = ship.get(parts[1])
        if not isinstance(val, str) or not val:
            return None, f"ship '{src_id}' missing string field '{parts[1]}' for '{selector}'"
        return val, None
    if len(parts) == 3 and parts[1] == "crew":
        crew_role = parts[2]
        for member in ship.get("crew", []):
            if member.get("role") == crew_role:
                person = member.get("person")
                if not isinstance(person, str) or not person:
                    return None, f"ship '{src_id}' crew role '{crew_role}' is vacant/null"
                return person, None
        return None, f"ship '{src_id}' has no crew role '{crew_role}'"
    return None, f"unsupported from selector '{selector}'"


def resolve_bindings(
    sit: dict[str, Any],
    overrides: dict[str, str],
    people: dict[str, dict[str, Any]],
    places: dict[str, dict[str, Any]],
    ships: dict[str, dict[str, Any]],
    facts: dict[str, dict[str, Any]],
) -> tuple[dict[str, str], list[str]]:
    """Resolve situation roles strictly: no fallback on missing/unqualified bindings."""
    errs: list[str] = []
    roles = sit.get("roles", [])
    role_map = {r["role"]: r for r in roles}
    bindings: dict[str, str] = {}

    # Pass 1: primary roles without `from` and non-contract roles.
    for r in roles:
        rname = r["role"]
        if r.get("from") or r["type"] == "contract":
            continue
        if rname in overrides:
            cid = overrides[rname]
        elif "cast" in r:
            cid = r["cast"]
        elif r["type"] == "object" and r.get("label"):
            cid = r["label"]
        else:
            errs.append(f"role '{rname}': missing binding (no fallback permitted)")
            continue
        match_errs = check_role_match(r, cid, people, places, ships, facts)
        if match_errs:
            errs.extend(f"role '{rname}': {e}" for e in match_errs)
        bindings[rname] = cid

    # Pass 2: grouped bindings via `from` (ship-derived before person-derived).
    for r in sorted(
        (x for x in roles if x.get("from")),
        key=lambda x: 0 if role_map.get(x["from"][1:].split(".", 1)[0], {}).get("type") == "ship" else 1,
    ):
        rname = r["role"]
        sel = r.get("from")
        if rname in overrides:
            cid = overrides[rname]
        else:
            cid, sel_err = resolve_from_selector(sel, bindings, ships, people)
            if sel_err:
                errs.append(f"role '{rname}': {sel_err}")
                continue
        assert cid is not None
        match_errs = check_role_match(r, cid, people, places, ships, facts)
        if match_errs:
            errs.extend(f"role '{rname}' (from {sel}): {e}" for e in match_errs)
        bindings[rname] = cid

    # Pass 3: contract roles via id_template rendered with entity IDs.
    for r in roles:
        rname = r["role"]
        if r["type"] != "contract":
            continue
        tmpl = r.get("id_template")
        if not isinstance(tmpl, str) or not tmpl:
            errs.append(f"role '{rname}': contract role requires id_template")
            continue

        def repl_id(m: re.Match[str]) -> str:
            key = m.group(1)
            return bindings.get(key, m.group(0))

        rendered_id = VAR_RE.sub(repl_id, tmpl)
        if "$" in rendered_id:
            errs.append(f"role '{rname}': unresolved variable in id_template '{rendered_id}'")
        elif not ID_RE.match(rendered_id):
            errs.append(f"role '{rname}': rendered contract id '{rendered_id}' is not kebab-case")
        bindings[rname] = rendered_id

    # Verify distinct people across person roles.
    used_people: dict[str, str] = {}
    for r in roles:
        if r["type"] == "person" and r["role"] in bindings:
            pid = bindings[r["role"]]
            if pid in used_people:
                errs.append(
                    f"role '{r['role']}': duplicate person binding '{pid}' (also bound to '{used_people[pid]}')"
                )
            else:
                used_people[pid] = r["role"]

    # Check every non-from, non-contract, non-object role has >= 1 qualified candidate.
    for r in roles:
        if r.get("from") or r["type"] in {"contract", "object"}:
            continue
        cands = qualified_candidates(r, people, places, ships, facts)
        if not cands:
            errs.append(f"role '{r['role']}': no qualified candidate exists in content")

    # Sanity check: ensure every role in role_map was bound.
    for rname in role_map:
        if rname not in bindings:
            errs.append(f"role '{rname}': left unbound")
    return bindings, errs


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
    objects: set[str] | None = None,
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
        if "object" in allowed and objects and val in objects:
            return
        errors.append(f"{ctx}: unresolved {label} '{val}'")

    if ctype == "always":
        return
    if ctype == "not":
        validate_condition(cond.get("cond"), f"{ctx}.not", errors, used_conditions, people, places, ships, facts, role_map, objects)
    elif ctype == "any":
        conds = cond.get("conds")
        if not isinstance(conds, list) or not conds:
            errors.append(f"{ctx}: 'any' requires non-empty conds list")
        else:
            for i, sub in enumerate(conds):
                validate_condition(sub, f"{ctx}.any[{i}]", errors, used_conditions, people, places, ships, facts, role_map, objects)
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
    elif ctype == "contract_status":
        if role_map is not None:
            check_ref(cond.get("contract"), {"contract"}, "contract")
        elif not isinstance(cond.get("contract"), str) or not cond["contract"]:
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
        if allow_system and val.startswith("hold:"):
            target = val[5:]
            if target.startswith("$") and target[1:] in role_map and role_map[target[1:]]["type"] == "contract":
                return
            errors.append(f"{ctx}: hold account '{val}' must reference a $contract role variable")
            return
        if allow_system and (
            val.startswith("escrow:")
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
        check_var(eff.get("contract"), {"contract"}, "contract")
        if eff.get("status") not in CONTRACT_STATES:
            errors.append(f"{ctx}: invalid contract status '{eff.get('status')}'")
        for party in eff.get("parties", []):
            check_var(party, {"person", "ship", "place"}, "party")
    elif etype == "person_job":
        check_var(eff.get("person"), {"person"}, "person")
        if eff.get("place") is not None:
            check_var(eff.get("place"), {"place"}, "place")
        if not isinstance(eff.get("pay"), int):
            errors.append(f"{ctx}: person_job.pay must be int")
    elif etype == "person_move":
        check_var(eff.get("person"), {"person"}, "person")
        check_var(eff.get("to"), {"place"}, "to")
    elif etype == "person_joins_crew":
        check_var(eff.get("person"), {"person"}, "person")
        check_var(eff.get("ship"), {"ship"}, "ship")
    elif etype == "person_dies":
        check_var(eff.get("who"), {"person"}, "who")
        if not isinstance(eff.get("cause"), str) or not eff["cause"].strip():
            errors.append(f"{ctx}: person_dies.cause required")
    elif etype == "learn_fact":
        check_var(eff.get("who"), {"person"}, "who")
        check_var(eff.get("fact"), {"fact"}, "fact")
        if not isinstance(eff.get("source"), str) or not eff["source"]:
            errors.append(f"{ctx}: learn_fact.source required")
        if "belief" in eff and not isinstance(eff["belief"], bool):
            errors.append(f"{ctx}: learn_fact.belief must be bool")
        if "keep_source_private" in eff and not isinstance(eff["keep_source_private"], bool):
            errors.append(f"{ctx}: learn_fact.keep_source_private must be bool")
    elif etype == "schedule":
        if not isinstance(eff.get("after"), str) or not DUR_RE.match(eff["after"]):
            errors.append(f"{ctx}: schedule.after invalid duration '{eff.get('after')}'")
        for ci, cond in enumerate(eff.get("if", [])):
            validate_condition(cond, f"{ctx}.schedule.if[{ci}]", errors, set(), {}, {}, {}, {}, role_map)
        sub_effects = eff.get("effects")
        if not isinstance(sub_effects, list) or not sub_effects:
            errors.append(f"{ctx}: schedule.effects must be a non-empty list")
        else:
            for si, sub in enumerate(sub_effects):
                validate_effect(sub, f"{ctx}.schedule[{si}]", errors, used_effects, role_map, situation_id, valid_outcomes)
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
    for e in sorted((doc_effs - used_effects) - RESERVED_EFFECTS):
        errors.append(f"effect '{e}' listed in VOCABULARY.md but never used in content")


def _ship_berth_display(ship_obj: dict[str, Any] | None) -> tuple[str, str]:
    if not ship_obj:
        return "1,400", "nine weeks"
    berths = ship_obj.get("berths") or []
    berth = next((b for b in berths if isinstance(b, dict) and b.get("status") == "open"), None)
    if berth is None and berths and isinstance(berths[0], dict):
        berth = berths[0]
    pay = int(berth.get("pay", 1400)) if berth else 1400
    dur = str(berth.get("voyage_duration", "9w") or "9w") if berth else "9w"
    words = {
        1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six",
        7: "seven", 8: "eight", 9: "nine", 10: "ten", 11: "eleven", 12: "twelve",
    }
    m = re.match(r"^(\d+)([wd])$", dur)
    if m:
        n = int(m.group(1))
        unit = "week" if m.group(2) == "w" else "day"
        num_s = words.get(n, str(n))
        weeks_s = f"{num_s} {unit}" if n == 1 else f"{num_s} {unit}s"
    else:
        weeks_s = dur
    return f"{pay:,}", weeks_s


def render_with_bindings(
    text: str,
    bindings: dict[str, str],
    display: dict[str, str],
    ships: dict[str, dict[str, Any]] | None = None,
) -> str:
    def repl(m: re.Match[str]) -> str:
        key = m.group(1)
        if key == "player":
            return "Player"
        if "." in key:
            rname, prop = key.split(".", 1)
            if prop == "first_name" and rname in bindings:
                full = display.get(bindings[rname], bindings[rname])
                parts = full.split()
                if len(parts) >= 2 and parts[0].lower() == "captain":
                    return parts[1]
                return parts[0] if parts else full
            if rname in bindings and ships and bindings[rname] in ships:
                pay_s, weeks_s = _ship_berth_display(ships[bindings[rname]])
                if prop == "berth_pay":
                    return pay_s
                if prop == "berth_weeks":
                    return weeks_s
            return m.group(0)
        if key in bindings:
            val = bindings[key]
            return display.get(val, val)
        return m.group(0)

    return VAR_RE.sub(repl, text)


def validate_opening(
    content_dir: Path,
    places: dict[str, dict[str, Any]],
    people: dict[str, dict[str, Any]],
    errors: list[str],
    notes: list[str],
) -> dict[str, Any]:
    path = content_dir / "opening.json"
    if not path.is_file():
        errors.append(f"missing {path}")
        return {"money": 212, "known_facts": []}
    try:
        opening = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        errors.append(f"{path}: invalid JSON: {exc}")
        return {"money": 212, "known_facts": []}
    text = opening.get("text", "")
    words = text.split()
    if len(words) > 150:
        errors.append(f"opening.json: text has {len(words)} words (max 150)")
    if not text.strip().endswith("?"):
        errors.append("opening.json: text must end on a question/moment where the player acts")
    player = opening.get("player", {})
    if player.get("known_facts"):
        errors.append("opening.json: new player must start with known_facts: []")
    if opening.get("start_place") not in places:
        errors.append(f"opening.json: unknown start_place '{opening.get('start_place')}'")
    if player.get("bunk_place") not in places:
        errors.append(f"opening.json: unknown bunk_place '{player.get('bunk_place')}'")
    for pl in opening.get("known_places", []):
        if pl not in places:
            errors.append(f"opening.json: unknown known_place '{pl}'")
    for ent in opening.get("present_by_description", []):
        if ent.get("id") not in people:
            errors.append(f"opening.json: unknown present person '{ent.get('id')}'")
    lower_text = text.lower()
    if "asked for work" in lower_text:
        errors.append("opening.json: text must not assume the player already 'asked for work'")
    for term in ("seal", "leak", "640", "silence clause", "pressurized", "dov", "recording", "last hand", "patient margin"):
        if term in lower_text:
            errors.append(f"opening.json: hidden/spoiling term '{term}' found in player-facing text")
    notes.append(f"PASS opening.json: {len(words)} words, {len(opening.get('known_places', []))} known places, no hidden facts.")
    return player


def _eval_cond(cond: dict[str, Any], state: dict[str, Any]) -> bool:
    ctype = cond["type"]
    if ctype == "always":
        return True
    if ctype == "not":
        return not _eval_cond(cond["cond"], state)
    if ctype == "any":
        return any(_eval_cond(c, state) for c in cond["conds"])
    if ctype == "fact_visible":
        return state["hidden"].get(cond["fact"], True) == cond["hidden"]
    if ctype == "person_knows":
        return cond["fact"] in state["knows"].get(cond["person"], frozenset())
    if ctype == "contract_status":
        return state["contracts"].get(cond["contract"]) == cond["status"]
    if ctype == "ship_status":
        return state["ships"].get(cond["ship"], "berthed") == cond["status"]
    if ctype == "value_compare":
        cur = state["values"].get((cond["subject"], cond["key"]))
        target = cond["value"]
        op = cond["op"]
        if cur is None:
            return False
        if op == "==":
            return cur == target
        if op == "!=":
            return cur != target
        if op == "<":
            return cur < target
        if op == "<=":
            return cur <= target
        if op == ">":
            return cur > target
        if op == ">=":
            return cur >= target
    if ctype == "trust_at_least":
        return state["trust"].get((cond["person"], cond["other"]), 0) >= cond["min"]
    return False


def _state_key(state: dict[str, Any]) -> tuple[Any, ...]:
    return (
        state["money"],
        tuple(sorted(state["hidden"].items())),
        tuple(sorted((p, tuple(sorted(fs))) for p, fs in state["knows"].items())),
        tuple(sorted(state["contracts"].items())),
        tuple(sorted(state["ships"].items())),
        tuple(sorted(state["values"].items())),
        tuple(sorted(state["balances"].items())),
    )


def _apply_action(state: dict[str, Any], action: dict[str, Any]) -> dict[str, Any] | None:
    cost_money = action.get("cost", {}).get("money", 0)
    if state["money"] < cost_money:
        return None
    effects = action.get("effects", [])
    # Per contract: cost.money is affordability check only; money_transfer moves funds.
    nxt = {
        "money": state["money"],
        "hidden": dict(state["hidden"]),
        "knows": {k: set(v) for k, v in state["knows"].items()},
        "contracts": dict(state["contracts"]),
        "ships": dict(state["ships"]),
        "values": dict(state["values"]),
        "trust": dict(state["trust"]),
        "balances": dict(state["balances"]),
    }

    for eff in effects:
        et = eff["type"]
        if et == "learn_fact":
            nxt["knows"].setdefault(eff["who"], set()).add(eff["fact"])
        elif et == "set_fact":
            if "hidden" in eff:
                nxt["hidden"][eff["fact"]] = eff["hidden"]
        elif et == "contract_set":
            nxt["contracts"][eff["contract"]] = eff["status"]
        elif et == "set_value":
            nxt["values"][(eff["subject"], eff["key"])] = eff["value"]
        elif et == "add_value":
            k = (eff["subject"], eff["key"])
            nxt["values"][k] = nxt["values"].get(k, 0) + eff["delta"]
        elif et == "ship_status":
            nxt["ships"][eff["ship"]] = eff["status"]
        elif et == "adjust_trust":
            k = (eff["person"], eff["other"])
            nxt["trust"][k] = max(-100, min(100, nxt["trust"].get(k, 0) + eff["delta"]))
        elif et == "money_transfer":
            amt = eff["amount"]
            src, dst = eff["from"], eff["to"]
            if src == "$player":
                if nxt["money"] < amt:
                    return None
                nxt["money"] -= amt
            elif not eff.get("allow_debt") and nxt["balances"].get(src, 0) < amt:
                return None
            else:
                nxt["balances"][src] = nxt["balances"].get(src, 0) - amt
            if dst == "$player":
                nxt["money"] += amt
            else:
                nxt["balances"][dst] = nxt["balances"].get(dst, 0) + amt
    return nxt


def _check_reachability_for_binding(
    label: str,
    sit: dict[str, Any],
    bindings: dict[str, str],
    player_start: dict[str, Any],
    people: dict[str, dict[str, Any]],
    facts: dict[str, dict[str, Any]],
    errors: list[str],
    notes: list[str],
) -> None:
    role_map = {r["role"]: r for r in sit["roles"]}
    hidden: dict[str, bool] = {}
    for rname, rspec in role_map.items():
        if rspec["type"] == "fact":
            fid = bindings[rname]
            hidden[f"${rname}"] = facts[fid]["hidden"]
    ships_state = {f"${rname}": "berthed" for rname, rspec in role_map.items() if rspec["type"] == "ship"}
    values = {(iv["subject"], iv["key"]): iv["value"] for iv in sit.get("initial_values", [])}
    balances = {
        f"${rname}": people[bindings[rname]]["money"]
        for rname, rspec in role_map.items()
        if rspec["type"] == "person"
    }
    init_state = {
        "money": int(player_start.get("money", 212)),
        "hidden": hidden,
        "knows": {"$player": set(player_start.get("known_facts", []))},
        "contracts": {},
        "ships": ships_state,
        "values": values,
        "trust": {},
        "balances": balances,
    }
    player_actions = [a for a in sit.get("actions", []) if not a.get("npc")]
    target_ids = [r["id"] for r in sit.get("resolutions", [])]
    found: dict[str, list[str]] = {}
    found_money: dict[str, int] = {}

    q: deque[tuple[dict[str, Any], list[str]]] = deque([(init_state, [])])
    seen = {_state_key(init_state)}
    max_states = 4000
    while q and len(found) < len(target_ids) and len(seen) <= max_states:
        state, path = q.popleft()
        matched = None
        for res in sit.get("resolutions", []):
            if all(_eval_cond(c, state) for c in res.get("if", [])):
                matched = res["id"]
                break
        if matched is not None:
            if matched not in found:
                found[matched] = path
                found_money[matched] = state["money"]
            continue
        if len(path) >= 8:
            continue
        for act in player_actions:
            if not all(_eval_cond(c, state) for c in act.get("if", [])):
                continue
            nxt = _apply_action(state, act)
            if nxt is None:
                continue
            key = _state_key(nxt)
            if key not in seen:
                seen.add(key)
                q.append((nxt, path + [act["id"]]))

    for rid in target_ids:
        if rid not in found:
            errors.append(f"reachability '{label}': resolution '{rid}' is NOT reachable from new-player start")
        else:
            steps = " -> ".join(found[rid])
            notes.append(f"PASS reachability [{label}] {rid}: {steps} (money left: {found_money[rid]})")


def _check_term_leak(term: str, rendered: str) -> bool:
    if len(term) <= 3 and term.isalpha():
        return re.search(rf"\b{re.escape(term)}\b", rendered) is not None
    return term in rendered


def validate_recasts(
    situations: dict[str, dict[str, Any]],
    people: dict[str, dict[str, Any]],
    places: dict[str, dict[str, Any]],
    ships: dict[str, dict[str, Any]],
    facts: dict[str, dict[str, Any]],
    player_start: dict[str, Any],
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

        bindings, bind_errs = resolve_bindings(sit, case["bindings"], people, places, ships, facts)
        if bind_errs:
            for e in bind_errs:
                errors.append(f"recast '{case['name']}': {e}")
            continue

        role_map = {r["role"]: r for r in sit["roles"]}
        # Use object labels for human prose, entity display names for people/places/ships,
        # and rendered contract IDs for contract roles.
        render_map = dict(bindings)
        for rname, rspec in role_map.items():
            if rspec["type"] == "object" and rspec.get("label"):
                render_map[rname] = rspec["label"]

        # Render EVERY string in the situation (except roles metadata).
        recast_errs: list[str] = []
        sit_payload = {k: v for k, v in sit.items() if k != "roles"}
        for raw in walk_strings(sit_payload):
            rendered = render_with_bindings(raw, render_map, display, ships)
            leftover = [m.group(0) for m in VAR_RE.finditer(rendered) if m.group(1) != "player"]
            if leftover:
                recast_errs.append(f"unresolved variables in rendered text: {leftover} ({raw})")
            for term in case["forbidden_terms"]:
                if _check_term_leak(term, rendered):
                    recast_errs.append(f"leaked default-cast term '{term}' in rendered text: {rendered}")

        # Also check resolved contract IDs for leaked default-cast terms.
        for rname, rspec in role_map.items():
            if rspec["type"] == "contract":
                cid = bindings[rname]
                for term in case["forbidden_terms"]:
                    if _check_term_leak(term, cid):
                        recast_errs.append(f"leaked default-cast term '{term}' in contract id '{cid}'")

        if recast_errs:
            for e in recast_errs:
                errors.append(f"recast '{case['name']}': {e}")
        else:
            sample = render_with_bindings(sit["summary"], render_map, display, ships)
            grouped = [
                f"{r['role']}={bindings[r['role']]}" for r in sit["roles"] if r.get("from")
            ]
            messages.append(f"PASS recast: {case['name']} [grouped: {', '.join(grouped)}] -> {sample}")
            _check_reachability_for_binding(
                case["name"], sit, bindings, player_start, people, facts, errors, messages
            )
    return messages


JOB_KINDS = {"shift", "delivery", "berth"}
APPEARANCE_TITLE_WORDS = {
    "captain",
    "first mate",
    "deckhand",
    "purser",
    "master",
    "registrar",
    "inspector",
    "broker",
    "supervisor",
    "mechanic",
    "technician",
    "council member",
    "clerk",
    "welder",
    "courier",
    "loader",
    "pilot",
    "fitter",
    "owner",
}


def _resolve_role_condition(
    cond: dict[str, Any],
    bindings: dict[str, str],
) -> dict[str, Any]:
    """Resolve $role variables in a situation role_topic condition against bindings."""
    out = dict(cond)
    ctype = out.get("type")
    if ctype == "not" and isinstance(out.get("cond"), dict):
        out["cond"] = _resolve_role_condition(out["cond"], bindings)
        return out
    if ctype == "any" and isinstance(out.get("conds"), list):
        out["conds"] = [_resolve_role_condition(c, bindings) for c in out["conds"] if isinstance(c, dict)]
        return out
    for key in ("person", "other", "fact", "ship", "subject", "contract"):
        val = out.get(key)
        if isinstance(val, str) and val.startswith("$") and val != "$player":
            rname = val[1:]
            if rname in bindings:
                out[key] = bindings[rname]
    return out


def validate_no_situation_leaks_in_residents(
    situations: dict[str, dict[str, Any]],
    people: dict[str, dict[str, Any]],
    places: dict[str, dict[str, Any]],
    ships: dict[str, dict[str, Any]],
    jobs: dict[str, dict[str, Any]],
    errors: list[str],
    notes: list[str],
) -> None:
    """Enforce that no resident line in content/people/ mentions a situation-only fact, person, or place."""
    sit_fact_ids: set[str] = set()
    sit_objects: set[str] = set()
    sit_people: set[str] = set()
    sit_ships: set[str] = set()
    sit_places: set[str] = set()
    sit_co_stars: dict[str, set[str]] = {}

    for sit in situations.values():
        cast_people = {
            str(r["cast"]) for r in sit.get("roles", []) if r.get("type") == "person" and r.get("cast")
        }
        for cp in cast_people:
            sit_co_stars.setdefault(cp, set()).update(cast_people - {cp})
        for r in sit.get("roles", []):
            rtype = r.get("type")
            cast = r.get("cast")
            if rtype == "fact" and isinstance(cast, str) and cast:
                sit_fact_ids.add(cast)
            elif rtype == "object":
                if isinstance(cast, str) and cast:
                    sit_objects.add(cast)
                lbl = r.get("label")
                if isinstance(lbl, str) and lbl:
                    sit_objects.add(lbl)
            elif rtype == "person" and isinstance(cast, str) and cast:
                sit_people.add(cast)
            elif rtype == "ship" and isinstance(cast, str) and cast:
                sit_ships.add(cast)
            elif rtype == "place" and isinstance(cast, str) and cast:
                sit_places.add(cast)

    job_people: set[str] = set()
    for job in jobs.values():
        if job.get("employer_id"):
            job_people.add(str(job["employer_id"]))
        if job.get("recipient_id"):
            job_people.add(str(job["recipient_id"]))

    crew_by_person: dict[str, set[str]] = {}
    ship_by_person: dict[str, str] = {}
    for shid, sh in ships.items():
        members = {str(m["person"]) for m in sh.get("crew", []) if m.get("person")}
        for m in members:
            crew_by_person[m] = members
            ship_by_person[m] = shid

    # Places that are situation-specific rather than general public/civic/job landmarks:
    # private ship berths (tags include "berth") and private brokerage desks (tags include "exchange").
    restricted_sit_places: set[str] = set()
    for plid in sit_places:
        pl = places.get(plid, {})
        tags = set(pl.get("tags", []))
        if tags & {"berth", "exchange"}:
            restricted_sit_places.add(plid)

    def _matches_term(term: str, text: str) -> bool:
        if len(term) <= 3 and term.isalpha():
            return re.search(rf"\b{re.escape(term)}\b", text) is not None
        return re.search(rf"\b{re.escape(term)}\b", text, re.IGNORECASE) is not None

    checked_lines = 0
    for pid, pe in sorted(people.items()):
        # 1. Static knows must never carry situation-only facts.
        for kidx, claim in enumerate(pe.get("knows", [])):
            fid = claim.get("fact")
            if fid in sit_fact_ids:
                errors.append(
                    f"person '{pid}': knows[{kidx}] carries situation-only fact '{fid}' (move to situation role_claims)"
                )

        own_rels = {str(r["to"]) for r in pe.get("relationships", []) if r.get("to")}
        own_crew = crew_by_person.get(pid, set())
        own_ship = ship_by_person.get(pid)
        own_places = {pe.get("home"), pe.get("job", {}).get("place")}
        co_stars = sit_co_stars.get(pid, set())

        # Determine which situation-cast people are allowed to be named in this resident's static lines.
        allowed_people: set[str] = {pid} | own_crew | job_people
        for rel_id in own_rels:
            if rel_id not in co_stars:
                allowed_people.add(rel_id)
        # Allow permanent workplace colleagues who share a public station desk even if co-cast.
        own_job_place = pe.get("job", {}).get("place")
        if own_job_place:
            for other_pid, other_pe in people.items():
                if other_pid in own_rels and other_pe.get("job", {}).get("place") == own_job_place:
                    allowed_people.add(other_pid)

        # Build allowed full names so shared surnames (e.g. Meera Bhatt vs Tunde Bhatt) do not false-positive.
        allowed_full_names = [
            str(people[ap].get("name") or "")
            for ap in allowed_people
            if ap in people and people[ap].get("name")
        ]

        lines: list[tuple[str, str]] = [
            (field, str(pe.get(field) or ""))
            for field in ("greeting", "refusal_reply", "repeat_reply", "wake_reply")
        ]
        for tidx, topic in enumerate(pe.get("topics", [])):
            if not isinstance(topic, dict):
                continue
            rev = topic.get("reveals")
            if rev in sit_fact_ids:
                errors.append(
                    f"person '{pid}': topics[{tidx}] reveals situation-only fact '{rev}' (move to situation role_topics)"
                )
            for widx, wcond in enumerate(topic.get("when", [])):
                wstr = json.dumps(wcond)
                for sf in sit_fact_ids:
                    if sf in wstr:
                        errors.append(
                            f"person '{pid}': topics[{tidx}].when[{widx}] references situation-only fact '{sf}'"
                        )
            lines.append((f"topics[{tidx}].says", str(topic.get("says") or "")))
            if isinstance(topic.get("conveys"), str):
                lines.append((f"topics[{tidx}].conveys", topic["conveys"]))

        for label, raw_text in lines:
            if not raw_text:
                continue
            checked_lines += 1
            for sf in sit_fact_ids:
                if sf in raw_text:
                    errors.append(
                        f"person '{pid}': {label} mentions situation-only fact '{sf}'"
                    )
            for obj_term in sit_objects:
                if _matches_term(obj_term, raw_text):
                    errors.append(
                        f"person '{pid}': {label} mentions situation-only object '{obj_term}'"
                    )
            for shid in sit_ships:
                if shid == own_ship:
                    continue
                sh_name = str(ships[shid].get("name") or "")
                for term in (shid, sh_name):
                    if term and _matches_term(term, raw_text):
                        errors.append(
                            f"person '{pid}': {label} mentions situation-only ship '{term}'"
                        )
            for plid in restricted_sit_places:
                if plid in own_places:
                    continue
                pl_name = str(places[plid].get("name") or "")
                for term in (plid, pl_name):
                    if term and _matches_term(term, raw_text):
                        errors.append(
                            f"person '{pid}': {label} mentions situation-only place '{term}'"
                        )
            # Strip allowed full names before checking forbidden situation-cast person names.
            scrubbed = raw_text
            for aname in sorted(allowed_full_names, key=len, reverse=True):
                scrubbed = re.sub(rf"\b{re.escape(aname)}\b", "", scrubbed, flags=re.IGNORECASE)
            for spid in sit_people:
                if spid in allowed_people or spid not in people:
                    continue
                sp_name = str(people[spid].get("name") or "")
                terms = [spid, sp_name] + [
                    w for w in sp_name.split() if len(w) >= 3 and w.lower() not in {"captain", "the"}
                ]
                for term in terms:
                    if term and _matches_term(term, scrubbed):
                        errors.append(
                            f"person '{pid}': {label} mentions situation-only person '{term}' ({spid})"
                        )
                        break

    notes.append(f"PASS resident-line isolation: {checked_lines} resident lines checked for situation-only leaks.")


def validate_situation_role_claims_and_topics(
    sid: str,
    sit: dict[str, Any],
    role_map: dict[str, dict[str, Any]],
    default_bindings: dict[str, str],
    people: dict[str, dict[str, Any]],
    places: dict[str, dict[str, Any]],
    ships: dict[str, dict[str, Any]],
    facts: dict[str, dict[str, Any]],
    known_by_person: dict[str, set[str]],
    used_conditions: set[str],
    errors: list[str],
) -> dict[str, list[dict[str, Any]]]:
    """Validate situation role_claims and role_topics and return rendered default-cast topics per person."""
    rendered_topics_by_person: dict[str, list[dict[str, Any]]] = {}
    role_knows: dict[str, set[str]] = {}
    told_edges: list[tuple[str, str, str]] = []
    seen_claims: set[tuple[str, str, str]] = set()
    belief_by_role_fact: dict[tuple[str, str], bool] = {}

    for cidx, claim in enumerate(sit.get("role_claims", [])):
        ctx = f"situation '{sid}'.role_claims[{cidx}]"
        if not isinstance(claim, dict):
            errors.append(f"{ctx}: must be an object")
            continue
        who = claim.get("who", "")
        fact_ref = claim.get("fact", "")
        src = claim.get("source", "")
        if not isinstance(who, str) or not who.startswith("$") or who[1:] not in role_map or role_map[who[1:]]["type"] != "person":
            errors.append(f"{ctx}: who '{who}' must be a $person role variable")
            continue
        if not isinstance(fact_ref, str) or not fact_ref.startswith("$") or fact_ref[1:] not in role_map or role_map[fact_ref[1:]]["type"] != "fact":
            errors.append(f"{ctx}: fact '{fact_ref}' must be a $fact role variable")
            continue
        if not isinstance(src, str) or ":" not in src:
            errors.append(f"{ctx}: invalid source '{src}'")
            continue
        who_role = who[1:]
        fact_role = fact_ref[1:]
        if (who_role, fact_role, src) in seen_claims:
            errors.append(f"{ctx}: duplicate role claim ({who}, {fact_ref}, {src})")
        seen_claims.add((who_role, fact_role, src))
        role_knows.setdefault(who_role, set()).add(fact_role)
        belief_by_role_fact[(who_role, fact_role)] = bool(claim.get("belief", True))

        learned_at = claim.get("learned_at", EPOCH)
        if not isinstance(learned_at, str) or not ISO_RE.match(learned_at) or learned_at > EPOCH:
            errors.append(f"{ctx}: invalid learned_at '{learned_at}'")

        prefix, rest = src.split(":", 1)
        if prefix == "witnessed":
            if not rest.startswith("$") or rest[1:] not in role_map or role_map[rest[1:]]["type"] not in {"place", "ship"}:
                errors.append(f"{ctx}: witnessed source '{src}' must reference a $place or $ship role")
        elif prefix == "told_by":
            if not rest.startswith("$") or rest[1:] not in role_map or role_map[rest[1:]]["type"] != "person" or rest[1:] == who_role:
                errors.append(f"{ctx}: told_by source '{src}' must reference another $person role")
            else:
                told_edges.append((who_role, rest[1:], fact_role))
        elif prefix == "document":
            parts = rest.split(":", 1)
            if len(parts) != 2 or not parts[0].startswith("$") or parts[0][1:] not in role_map or role_map[parts[0][1:]]["type"] != "place" or not parts[1]:
                errors.append(f"{ctx}: document source '{src}' must use document:$place:label")
        elif prefix in {"overheard", "public"}:
            if not rest.startswith("$") or rest[1:] not in role_map or role_map[rest[1:]]["type"] != "place":
                errors.append(f"{ctx}: {prefix} source '{src}' must reference a $place role")
        elif prefix == "personal":
            if not rest:
                errors.append(f"{ctx}: personal source '{src}' needs label")
        else:
            errors.append(f"{ctx}: unknown source prefix '{prefix}' in '{src}'")

        for widx, wcond in enumerate(claim.get("willing_when", [])):
            validate_condition(
                wcond,
                f"{ctx}.willing_when[{widx}]",
                errors,
                used_conditions,
                people,
                places,
                ships,
                facts,
                role_map,
            )

        if who_role in default_bindings and fact_role in default_bindings:
            known_by_person.setdefault(default_bindings[who_role], set()).add(default_bindings[fact_role])

    for listener, speaker, frole in told_edges:
        if frole not in role_knows.get(speaker, set()):
            errors.append(
                f"situation '{sid}'.role_claims: '${listener}' told '${frole}' by '${speaker}', who does not know it"
            )
    adj: dict[tuple[str, str], list[str]] = {}
    for listener, speaker, frole in told_edges:
        adj.setdefault((listener, frole), []).append(speaker)
    for listener, _, frole in told_edges:
        visiting: set[str] = set()
        visited: set[str] = set()

        def _dfs(node: str) -> None:
            if node in visiting:
                errors.append(f"situation '{sid}'.role_claims: cycle for '${frole}' involving '${node}'")
                return
            if node in visited:
                return
            visiting.add(node)
            for nxt in adj.get((node, frole), []):
                _dfs(nxt)
            visiting.remove(node)
            visited.add(node)

        _dfs(listener)

    display: dict[str, str] = {}
    for k, v in people.items():
        display[k] = v["name"]
    for k, v in places.items():
        display[k] = v["name"]
    for k, v in ships.items():
        display[k] = v["name"]
    for k in facts:
        display[k] = k
    render_map = dict(default_bindings)
    for rname, rspec in role_map.items():
        if rspec["type"] == "object" and rspec.get("label"):
            render_map[rname] = rspec["label"]

    role_topics = sit.get("role_topics", {})
    if role_topics and not isinstance(role_topics, dict):
        errors.append(f"situation '{sid}': role_topics must be an object")
        return rendered_topics_by_person

    ftemplates = sit.get("fact_templates", {})
    for rname, tlist in sorted(role_topics.items()):
        if rname not in role_map or role_map[rname]["type"] != "person":
            errors.append(f"situation '{sid}'.role_topics: '{rname}' is not a person role")
            continue
        if not isinstance(tlist, list):
            errors.append(f"situation '{sid}'.role_topics.{rname}: must be a list")
            continue
        default_pid = default_bindings.get(rname)
        for tidx, topic in enumerate(tlist):
            ctx = f"situation '{sid}'.role_topics.{rname}[{tidx}]"
            if not isinstance(topic, dict):
                errors.append(f"{ctx}: must be an object")
                continue
            ask = topic.get("ask")
            if not isinstance(ask, list) or not ask or not all(isinstance(w, str) and w.strip() for w in ask):
                errors.append(f"{ctx}.ask: must be a non-empty list of strings")
            else:
                ask_low = {w.strip().lower() for w in ask}
                matched_domains = sorted(d for d, keys in _TOPIC_DOMAINS.items() if ask_low & keys)
                if len(matched_domains) > 1:
                    errors.append(f"{ctx}.ask: bundles multiple domains {matched_domains}")
            says = topic.get("says")
            if not isinstance(says, str) or not says.strip():
                errors.append(f"{ctx}.says: must be a non-empty string")
            when = topic.get("when", [])
            if not isinstance(when, list):
                errors.append(f"{ctx}.when: must be a list")
            else:
                for widx, wcond in enumerate(when):
                    validate_condition(
                        wcond,
                        f"{ctx}.when[{widx}]",
                        errors,
                        used_conditions,
                        people,
                        places,
                        ships,
                        facts,
                        role_map,
                    )
            rev = topic.get("reveals")
            conveys = topic.get("conveys")
            if rev is not None:
                if not isinstance(rev, str) or not rev.startswith("$") or rev[1:] not in role_map or role_map[rev[1:]]["type"] != "fact":
                    errors.append(f"{ctx}.reveals: '{rev}' must be a $fact role variable")
                else:
                    frole = rev[1:]
                    if frole not in role_knows.get(rname, set()):
                        errors.append(f"{ctx}: reveals '{rev}' that '${rname}' does not know in role_claims")
                    ft = ftemplates.get(frole, {})
                    if ft.get("hidden") is True:
                        if not when or all(isinstance(c, dict) and c.get("type") == "always" for c in when):
                            errors.append(f"{ctx}: reveals hidden fact '{rev}' unconditionally")
                    if not isinstance(conveys, str) or not conveys.strip():
                        errors.append(f"{ctx}: reveals '{rev}' without non-empty 'conveys' string")
                    elif default_pid and isinstance(says, str) and says.strip():
                        r_says = render_with_bindings(says, render_map, display, ships)
                        r_conveys = render_with_bindings(conveys, render_map, display, ships)
                        c_low = r_conveys.lower()
                        s_low = r_says.lower()
                        if "believes false" in c_low:
                            errors.append(f"{ctx}.conveys: must not contain 'Believes false'")
                        says_nums = set(re.findall(r"\b\d[\d,\.]*\b", r_says))
                        for num in re.findall(r"\b\d[\d,\.]*\b", r_conveys):
                            if num not in says_nums:
                                errors.append(f"{ctx}.conveys: mentions number '{num}' not spoken in says")
                        for word_num in ("twelve", "nineteen", "thirteen", "thirty-three", "forty-one"):
                            if re.search(rf"\b{re.escape(word_num)}\b", c_low) and not re.search(
                                rf"\b{re.escape(word_num)}\b", s_low
                            ):
                                errors.append(f"{ctx}.conveys: mentions '{word_num}' not spoken in says")
                        speaker_name = str(people.get(default_pid, {}).get("name") or "")
                        c_no_speaker = (
                            re.sub(rf"\b{re.escape(speaker_name)}\b", "", r_conveys, flags=re.IGNORECASE)
                            if speaker_name
                            else r_conveys
                        )
                        for other_pid, other_pe in people.items():
                            if other_pid == default_pid:
                                continue
                            other_name = str(other_pe.get("name") or "")
                            if not other_name:
                                continue
                            for part in [other_name] + [w for w in other_name.split() if len(w) >= 3 and w.lower() != "captain"]:
                                if re.search(rf"\b{re.escape(part)}\b", c_no_speaker, re.IGNORECASE) and not re.search(
                                    rf"\b{re.escape(part)}\b", r_says, re.IGNORECASE
                                ):
                                    errors.append(
                                        f"{ctx}.conveys: names '{part}' ({other_pid}) not spoken in says"
                                    )
                        if belief_by_role_fact.get((rname, frole)) is False:
                            if c_low.startswith(("does not think", "doesn't think")):
                                errors.append(f"{ctx}.conveys: exposes private belief instead of spoken claim")
            elif conveys is not None:
                errors.append(f"{ctx}: sets 'conveys' without 'reveals'")

            if default_pid and isinstance(says, str):
                rendered_topics_by_person.setdefault(default_pid, []).append(
                    {
                        "ask": [render_with_bindings(a, render_map, display, ships) for a in (ask or []) if isinstance(a, str)],
                        "says": render_with_bindings(says, render_map, display, ships),
                        "when": [_resolve_role_condition(c, default_bindings) for c in (when or []) if isinstance(c, dict)],
                        "reveals": default_bindings.get(rev[1:]) if isinstance(rev, str) and rev.startswith("$") else rev,
                    }
                )
    return rendered_topics_by_person


def validate_jobs(
    content_dir: Path,
    places: dict[str, dict[str, Any]],
    people: dict[str, dict[str, Any]],
    errors: list[str],
    notes: list[str],
    facts: dict[str, dict[str, Any]] | None = None,
) -> None:
    jobs_dir = content_dir / "jobs"
    if not jobs_dir.is_dir():
        return
    jobs = load_dir(jobs_dir, errors)
    for jid, job in sorted(jobs.items()):
        if job.get("employer_id") not in people:
            errors.append(f"job '{jid}': unknown employer_id '{job.get('employer_id')}'")
        if job.get("location_id") not in places:
            errors.append(f"job '{jid}': unknown location_id '{job.get('location_id')}'")
        if job.get("destination_place_id") and job["destination_place_id"] not in places:
            errors.append(f"job '{jid}': unknown destination_place_id '{job['destination_place_id']}'")
        if job.get("recipient_id") and job["recipient_id"] not in people:
            errors.append(f"job '{jid}': unknown recipient_id '{job['recipient_id']}'")
        if not isinstance(job.get("pay"), int) or job["pay"] < 0:
            errors.append(f"job '{jid}': invalid pay '{job.get('pay')}'")
        dur_h = job.get("duration_hours")
        if not isinstance(dur_h, int) or dur_h <= 0:
            errors.append(f"job '{jid}': invalid duration_hours '{dur_h}'")
        if job.get("job_kind") not in JOB_KINDS:
            errors.append(f"job '{jid}': invalid job_kind '{job.get('job_kind')}'")
        if "slot" in job and (not isinstance(job["slot"], str) or not job["slot"].strip()):
            errors.append(f"job '{jid}': invalid slot '{job.get('slot')}'")
        if "max_per_day" in job and (not isinstance(job["max_per_day"], int) or job["max_per_day"] <= 0):
            errors.append(f"job '{jid}': invalid max_per_day '{job.get('max_per_day')}'")
        if "includes_meal" in job and not isinstance(job["includes_meal"], bool):
            errors.append(f"job '{jid}': includes_meal must be bool")
        if "open_hours_required" in job and not isinstance(job["open_hours_required"], bool):
            errors.append(f"job '{jid}': open_hours_required must be bool")
        if "partial_pay" in job and not isinstance(job["partial_pay"], bool):
            errors.append(f"job '{jid}': partial_pay must be bool")
        if "expires_at" in job and job["expires_at"] is not None:
            if not isinstance(job["expires_at"], str) or not ISO_RE.match(job["expires_at"]):
                errors.append(f"job '{jid}': invalid expires_at '{job.get('expires_at')}'")
        if "events" in job:
            evs = job["events"]
            if not isinstance(evs, list):
                errors.append(f"job '{jid}': events must be a list")
            else:
                max_min = (dur_h * 60) if isinstance(dur_h, int) and dur_h > 0 else 0
                for eidx, ev in enumerate(evs):
                    if not isinstance(ev, dict):
                        errors.append(f"job '{jid}': events[{eidx}] must be an object")
                        continue
                    at_m = ev.get("at_minute")
                    if not isinstance(at_m, int) or at_m <= 0 or (max_min and at_m >= max_min):
                        errors.append(f"job '{jid}': events[{eidx}].at_minute '{at_m}' must be in (0, {max_min})")
                    if not isinstance(ev.get("text"), str) or not ev["text"].strip():
                        errors.append(f"job '{jid}': events[{eidx}].text must be a non-empty string")
                    ev_fact = ev.get("fact")
                    if ev_fact is not None and facts is not None and ev_fact not in facts:
                        errors.append(f"job '{jid}': events[{eidx}].fact unknown fact '{ev_fact}'")
    notes.append(f"PASS jobs/: {len(jobs)} explicit job file(s) validated.")


_TOPIC_DOMAINS: dict[str, set[str]] = {
    "earth": {"earth"},
    "long_life": {"long life", "long-life"},
    "copies": {"copy", "copies"},
    "heirs": {"heir", "heirs"},
}


_REACTION_KINDS: dict[str, set[str]] = {
    "threat": {"stand_firm", "call_port_office", "yield_once", "spread_word"},
    "lie": {"challenge", "refuse", "call_port_office", "spread_word"},
    "insult": {"dismiss", "refuse", "spread_word", "call_port_office"},
}


def validate_person_topics(
    pid: str,
    pe: dict[str, Any],
    known_facts: set[str],
    ships: dict[str, dict[str, Any]],
    facts: dict[str, dict[str, Any]],
    people: dict[str, dict[str, Any]],
    places: dict[str, dict[str, Any]],
    used_conditions: set[str],
    errors: list[str],
    wake_seen: dict[str, str] | None = None,
    objects: set[str] | None = None,
) -> None:
    app = pe.get("appearance")
    if not isinstance(app, str) or not app.strip():
        errors.append(f"person '{pid}': missing appearance string")
    else:
        app_low = app.lower()
        for sh in ships.values():
            sname = sh.get("name", "")
            if sname and sname.lower() in app_low:
                errors.append(f"person '{pid}': appearance leaks ship name '{sname}'")
        for word in APPEARANCE_TITLE_WORDS:
            if re.search(rf"\b{re.escape(word)}\b", app_low):
                errors.append(f"person '{pid}': appearance leaks job title word '{word}'")

    for field in ("greeting", "refusal_reply", "repeat_reply", "wake_reply"):
        val = pe.get(field)
        if not isinstance(val, str) or not val.strip():
            errors.append(f"person '{pid}': missing non-empty '{field}' string")

    referred_as = pe.get("referred_as")
    if not isinstance(referred_as, str) or not referred_as.strip():
        errors.append(f"person '{pid}': missing non-empty 'referred_as' string")
    else:
        ra_low = referred_as.lower()
        if re.search(r"\bperson-\d+\b", ra_low):
            errors.append(f"person '{pid}': referred_as must not contain opaque ref")
        pname_own = str(pe.get("name") or "").strip()
        if pname_own and pname_own.lower() in ra_low:
            errors.append(f"person '{pid}': referred_as must not contain resident's own name '{pname_own}'")
        for sh in ships.values():
            sname = sh.get("name", "")
            if sname and sname.lower() in ra_low:
                errors.append(f"person '{pid}': referred_as leaks ship name '{sname}'")
        for bad_term in SENSITIVE_ACTIVITY_TERMS:
            if bad_term in ra_low:
                errors.append(f"person '{pid}': referred_as leaks sensitive term '{bad_term}'")
    wake = pe.get("wake_reply")
    if wake_seen is not None and isinstance(wake, str) and wake.strip():
        norm_wake = " ".join(wake.lower().split())
        if norm_wake in wake_seen:
            errors.append(f"person '{pid}': wake_reply duplicates '{wake_seen[norm_wake]}'")
        else:
            wake_seen[norm_wake] = pid

    stage_dirs = pe.get("stage_directions")
    if not isinstance(stage_dirs, dict):
        errors.append(f"person '{pid}': missing stage_directions object")
    else:
        sd_required = ("voice", "mood", "open_want", "manner")
        sd_forbidden_meta = ("secret", "hiding", "hidden", "conceal", "avoiding", "holding back", "withholding")
        ship_names = [sh.get("name", "").lower() for sh in ships.values() if sh.get("name")]
        for sdk in sd_required:
            sdv = stage_dirs.get(sdk)
            if not isinstance(sdv, str) or not sdv.strip():
                errors.append(f"person '{pid}': missing non-empty stage_directions.{sdk}")
                continue
            sdv_low = sdv.lower()
            for sn in ship_names:
                if sn in sdv_low:
                    errors.append(f"person '{pid}': stage_directions.{sdk} leaks ship name '{sn}'")
            for bad_term in SENSITIVE_ACTIVITY_TERMS:
                if bad_term in sdv_low:
                    errors.append(f"person '{pid}': stage_directions.{sdk} leaks sensitive term '{bad_term}'")
            for meta_term in sd_forbidden_meta:
                if meta_term in sdv_low:
                    errors.append(f"person '{pid}': stage_directions.{sdk} hints at secrecy ('{meta_term}')")

    reactions = pe.get("reactions")
    if not isinstance(reactions, dict):
        errors.append(f"person '{pid}': missing reactions object")
    else:
        for rkey, allowed_kinds in _REACTION_KINDS.items():
            rentry = reactions.get(rkey)
            if not isinstance(rentry, dict):
                errors.append(f"person '{pid}': missing reactions.{rkey}")
                continue
            if rentry.get("kind") not in allowed_kinds:
                errors.append(f"person '{pid}': reactions.{rkey}.kind '{rentry.get('kind')}' not in {sorted(allowed_kinds)}")
            td = rentry.get("trust_delta")
            if not isinstance(td, int) or td >= 0:
                errors.append(f"person '{pid}': reactions.{rkey}.trust_delta must be negative int, got '{td}'")
            rsays = rentry.get("says")
            if not isinstance(rsays, str) or not rsays.strip():
                errors.append(f"person '{pid}': reactions.{rkey}.says must be a non-empty string")
        nh = reactions.get("named_heir")
        if not isinstance(nh, dict):
            errors.append(f"person '{pid}': missing reactions.named_heir")
        else:
            if not isinstance(nh.get("accepts"), bool):
                errors.append(f"person '{pid}': reactions.named_heir.accepts must be bool")
            if not isinstance(nh.get("trust_delta"), int):
                errors.append(f"person '{pid}': reactions.named_heir.trust_delta must be int")
            nsays = nh.get("says")
            if not isinstance(nsays, str) or not nsays.strip():
                errors.append(f"person '{pid}': reactions.named_heir.says must be a non-empty string")

    topics = pe.get("topics")
    if not isinstance(topics, list):
        errors.append(f"person '{pid}': missing topics list")
        return
    min_topics = 6 if pe.get("tier") == "named" else 3
    if len(topics) < min_topics:
        errors.append(f"person '{pid}': has {len(topics)} topics (tier '{pe.get('tier')}' requires >= {min_topics})")

    for tidx, topic in enumerate(topics):
        if not isinstance(topic, dict):
            errors.append(f"person '{pid}': topics[{tidx}] must be an object")
            continue
        ask = topic.get("ask")
        if not isinstance(ask, list) or not ask or not all(isinstance(w, str) and w.strip() for w in ask):
            errors.append(f"person '{pid}': topics[{tidx}].ask must be a non-empty list of strings")
        else:
            ask_low = {w.strip().lower() for w in ask}
            matched_domains = sorted(d for d, keys in _TOPIC_DOMAINS.items() if ask_low & keys)
            if len(matched_domains) > 1:
                errors.append(
                    f"person '{pid}': topics[{tidx}].ask bundles multiple domains {matched_domains}"
                )
        says = topic.get("says")
        if not isinstance(says, str) or not says.strip():
            errors.append(f"person '{pid}': topics[{tidx}].says must be a non-empty string")
        when = topic.get("when", [])
        if not isinstance(when, list):
            errors.append(f"person '{pid}': topics[{tidx}].when must be a list")
        else:
            for widx, wcond in enumerate(when):
                validate_condition(
                    wcond,
                    f"person '{pid}'.topics[{tidx}].when[{widx}]",
                    errors,
                    used_conditions,
                    people,
                    places,
                    ships,
                    facts,
                    objects=objects,
                )
        reveals = topic.get("reveals")
        conveys = topic.get("conveys")
        if reveals is not None:
            if reveals not in facts:
                errors.append(f"person '{pid}': topics[{tidx}].reveals unknown fact '{reveals}'")
            elif reveals not in known_facts:
                errors.append(
                    f"person '{pid}': topics[{tidx}].reveals fact '{reveals}' that speaker does not know"
                )
            elif facts[reveals].get("hidden") is True:
                if not when or all(isinstance(c, dict) and c.get("type") == "always" for c in when):
                    errors.append(
                        f"person '{pid}': topics[{tidx}] reveals hidden fact '{reveals}' unconditionally (when: always)"
                    )
            if not isinstance(conveys, str) or not conveys.strip():
                errors.append(
                    f"person '{pid}': topics[{tidx}] reveals '{reveals}' but is missing non-empty 'conveys' string"
                )
            elif isinstance(says, str) and says.strip():
                conveys_low = conveys.lower()
                says_low = says.lower()
                if "believes false" in conveys_low:
                    errors.append(f"person '{pid}': topics[{tidx}].conveys must not contain 'Believes false'")
                if reveals in conveys_low:
                    errors.append(f"person '{pid}': topics[{tidx}].conveys must not contain raw fact id '{reveals}'")
                # Every numeric figure in conveys must appear in says
                says_nums = set(re.findall(r"\b\d[\d,\.]*\b", says))
                for num in re.findall(r"\b\d[\d,\.]*\b", conveys):
                    if num not in says_nums:
                        errors.append(
                            f"person '{pid}': topics[{tidx}].conveys mentions number '{num}' not spoken in says"
                        )
                for word_num in ("twelve", "nineteen", "thirteen", "thirty-three", "forty-one"):
                    if re.search(rf"\b{re.escape(word_num)}\b", conveys_low) and not re.search(
                        rf"\b{re.escape(word_num)}\b", says_low
                    ):
                        errors.append(
                            f"person '{pid}': topics[{tidx}].conveys mentions '{word_num}' not spoken in says"
                        )
                # Every other resident's name mentioned in conveys (ignoring speaker's own attribution name)
                # must appear in says.
                speaker_name = str(pe.get("name") or "")
                conveys_without_speaker = (
                    re.sub(rf"\b{re.escape(speaker_name)}\b", "", conveys, flags=re.IGNORECASE)
                    if speaker_name
                    else conveys
                )
                for other_pid, other_pe in people.items():
                    if other_pid == pid:
                        continue
                    other_name = str(other_pe.get("name") or "")
                    if not other_name:
                        continue
                    for part in [other_name] + [w for w in other_name.split() if len(w) >= 3 and w.lower() != "captain"]:
                        if re.search(rf"\b{re.escape(part)}\b", conveys_without_speaker, re.IGNORECASE) and not re.search(
                            rf"\b{re.escape(part)}\b", says, re.IGNORECASE
                        ):
                            errors.append(
                                f"person '{pid}': topics[{tidx}].conveys names '{part}' ({other_pid}) not spoken in says"
                            )
                # If speaker privately disbelieves the fact, conveys must never expose disbelief
                # unless the spoken words themselves deny/negate it.
                know_entry = next(
                    (k for k in pe.get("knows", []) if isinstance(k, dict) and k.get("fact") == reveals),
                    None,
                )
                if know_entry and know_entry.get("belief") is False:
                    if conveys_low.startswith(("does not think", "doesn't think")):
                        errors.append(
                            f"person '{pid}': topics[{tidx}].conveys exposes private belief ('{conveys[:40]}...') instead of spoken claim"
                        )
        elif conveys is not None:
            errors.append(
                f"person '{pid}': topics[{tidx}] sets 'conveys' without 'reveals'"
            )


SENSITIVE_ACTIVITY_TERMS = [
    "telemetry gap",
    "concession",
    "keeping low",
    "away from dock",
    "on the tab",
    "credit slate",
    "payment ledger",
    "checking his balance",
    "claim receipt",
    "rig log",
    "seal",
    "gasket",
    "gauge",
    "inspection",
    "pressure test",
    "pressure trunk",
    "vacuum manifold",
    "kestrel-4",
    "patient margin",
    "dock fee",
    "silence clause",
    "blackmail",
    "altered",
    "bookkeeping",
    "clearance",
    "court packet",
    "light-delay",
    "estate filing",
    "escrow packet",
    "refinery dispatch",
    "bunk payment",
]


def validate_schedule_seen_as(
    pid: str,
    idx: int,
    entry: dict[str, Any],
    ships: dict[str, dict[str, Any]],
    errors: list[str],
) -> None:
    act = entry.get("activity", "")
    act_low = act.lower()
    seen_as = entry.get("seen_as")
    matched = [t for t in SENSITIVE_ACTIVITY_TERMS if t in act_low]
    ship_names = [sh.get("name", "").lower() for sh in ships.values() if sh.get("name")]
    if any(sn in act_low for sn in ship_names if sn in {"patient margin"}):
        matched.append("ship-name")

    if matched and (not isinstance(seen_as, str) or not seen_as.strip()):
        errors.append(
            f"person '{pid}': schedule[{idx}] activity mentions hidden/sensitive term(s) {matched} without seen_as"
        )
    if seen_as is not None:
        if not isinstance(seen_as, str) or not seen_as.strip():
            errors.append(f"person '{pid}': schedule[{idx}].seen_as must be a non-empty string")
        else:
            seen_low = seen_as.lower()
            leaked = [t for t in SENSITIVE_ACTIVITY_TERMS if t in seen_low]
            for sn in ship_names:
                if sn in seen_low:
                    leaked.append(sn)
            if leaked:
                errors.append(
                    f"person '{pid}': schedule[{idx}].seen_as leaks sensitive term(s) {leaked}: '{seen_as}'"
                )


def validate_ship_crews(
    ships: dict[str, dict[str, Any]],
    people: dict[str, dict[str, Any]],
    errors: list[str],
) -> None:
    """Enforce crew uniqueness across ships, matching job, and matching berth schedule."""
    assigned_ship: dict[str, str] = {}
    for sid, sh in sorted(ships.items()):
        crew = sh.get("crew", [])
        named_crew = [m.get("person") for m in crew if m.get("person") is not None]
        if sh.get("kind") == "scheduled" and not named_crew:
            errors.append(f"ship '{sid}': scheduled carrier must have at least one named crew member")
        berth = sh.get("berth")
        sname = sh.get("name", "")
        for member in crew:
            cp = member.get("person")
            if cp is None:
                continue
            if cp not in people:
                continue
            if cp in assigned_ship:
                other = assigned_ship[cp]
                errors.append(f"ship '{sid}': crew member '{cp}' already serves on ship '{other}'")
            else:
                assigned_ship[cp] = sid
            person = people[cp]
            job = person.get("job", {})
            if job.get("place") != berth:
                errors.append(
                    f"ship '{sid}': crew member '{cp}' job.place '{job.get('place')}' does not match berth '{berth}'"
                )
            title = job.get("title") or ""
            if sname and sname.lower() not in title.lower():
                errors.append(
                    f"ship '{sid}': crew member '{cp}' job.title '{title}' does not name ship '{sname}'"
                )
            # Check person's schedule places them at the ship's berth every day (>= 240m/day).
            minutes_at_berth = {d: 0 for d in DAYS}
            for entry in person.get("schedule", []):
                if entry.get("place") == berth and not entry.get("activity", "").startswith("Transit to "):
                    try:
                        dur = parse_time(entry["to"], allow_24=True) - parse_time(entry["from"])
                    except (KeyError, ValueError):
                        continue
                    for d in entry.get("days", []):
                        if d in minutes_at_berth:
                            minutes_at_berth[d] += max(0, dur)
            short_days = [d for d in DAYS if minutes_at_berth[d] < 240]
            if short_days:
                errors.append(
                    f"ship '{sid}': crew member '{cp}' spends <4h at berth '{berth}' on {short_days}"
                )


def validate_content(content_dir: Path) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    notes: list[str] = []

    places = load_dir(content_dir / "places", errors)
    ships = load_dir(content_dir / "ships", errors)
    facts = load_dir(content_dir / "facts", errors)
    people = load_dir(content_dir / "people", errors)
    situations = load_dir(content_dir / "situations", errors)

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

    # 1. Places.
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
        if "yard" in sh and sh.get("yard") not in places:
            errors.append(f"ship '{sid}': unknown yard '{sh.get('yard')}'")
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

    # 2b. Ship crew uniqueness, job match, and berth schedule consistency.
    validate_ship_crews(ships, people, errors)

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

    # 4. People.
    known_by_person: dict[str, set[str]] = {}
    told_edges: list[tuple[str, str, str]] = []

    known_objects = {
        str(r["cast"])
        for sit in situations.values()
        for r in sit.get("roles", [])
        if r.get("type") == "object" and r.get("cast")
    }
    seen_request_ids: set[str] = set()
    wake_seen: dict[str, str] = {}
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

        day_slots: dict[int, list[tuple[int, int, str, str]]] = {i: [] for i in range(7)}
        for idx, entry in enumerate(pe.get("schedule", [])):
            validate_schedule_seen_as(pid, idx, entry, ships, errors)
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

        validate_person_topics(
            pid,
            pe,
            known_by_person[pid],
            ships,
            facts,
            people,
            places,
            used_conditions,
            errors,
            wake_seen,
            known_objects,
        )
        validate_person_life_and_requests(
            pid,
            pe,
            people,
            places,
            situations,
            facts,
            seen_request_ids,
            errors,
        )

    for listener, speaker, fid in told_edges:
        if fid not in known_by_person.get(speaker, set()):
            errors.append(f"knowledge: '{listener}' told '{fid}' by '{speaker}', who does not know it")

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
    forbidden_name_parts: set[str] = set()
    for oid, obj in people.items():
        forbidden_literals.add(oid)
        forbidden_literals.add(obj["name"])
        for w in str(obj["name"]).split():
            if len(w) >= 3 and w.lower() not in {"captain", "the"}:
                forbidden_name_parts.add(w.lower())
    for oid, obj in ships.items():
        forbidden_literals.add(oid)
        forbidden_literals.add(obj["name"])
    for oid, obj in places.items():
        forbidden_literals.add(oid)
        forbidden_literals.add(obj["name"])

    jobs = load_dir(content_dir / "jobs", errors) if (content_dir / "jobs").is_dir() else {}
    player_start = validate_opening(content_dir, places, people, errors, notes)
    validate_jobs(content_dir, places, people, errors, notes, facts)
    validate_no_situation_leaks_in_residents(situations, people, places, ships, jobs, errors, notes)
    extra_topics_by_person: dict[str, list[dict[str, Any]]] = {}

    for sid, sit in sorted(situations.items()):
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

        default_bindings, bind_errs = resolve_bindings(sit, {}, people, places, ships, facts)
        for err in bind_errs:
            errors.append(f"situation '{sid}' default binding: {err}")

        # Validate fact_templates cover all fact roles and use $role variables only.
        fact_roles = {r["role"] for r in roles if r["type"] == "fact"}
        ftemplates = sit.get("fact_templates", {})
        for fr in sorted(fact_roles):
            ft = ftemplates.get(fr)
            if not isinstance(ft, dict):
                errors.append(f"situation '{sid}': missing fact_templates entry for fact role '{fr}'")
                continue
            if not isinstance(ft.get("statement"), str) or not ft["statement"].strip():
                errors.append(f"situation '{sid}'.fact_templates.{fr}: empty statement")
            if not isinstance(ft.get("truth"), bool):
                errors.append(f"situation '{sid}'.fact_templates.{fr}: truth must be bool")
            if not isinstance(ft.get("hidden"), bool):
                errors.append(f"situation '{sid}'.fact_templates.{fr}: hidden must be bool")
            about = ft.get("about", [])
            if not isinstance(about, list) or not about:
                errors.append(f"situation '{sid}'.fact_templates.{fr}: about must be non-empty list")
            for a in about:
                if not isinstance(a, str) or not a.startswith("$") or a[1:] not in role_map:
                    errors.append(f"situation '{sid}'.fact_templates.{fr}: about entry '{a}' must be a $role variable")
        for extra in sorted(set(ftemplates) - fact_roles):
            errors.append(f"situation '{sid}': unknown fact_templates entry '{extra}'")

        for hf in sit.get("hidden_facts", []):
            if not isinstance(hf, str) or not hf.startswith("$") or hf[1:] not in role_map:
                errors.append(f"situation '{sid}': hidden_fact '{hf}' must be a $fact role variable")
            elif role_map[hf[1:]]["type"] != "fact":
                errors.append(f"situation '{sid}': hidden_fact '{hf}' must have role type 'fact'")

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

        outcomes = sit.get("default_outcomes", [])
        if not outcomes:
            errors.append(f"situation '{sid}': missing default_outcomes")
        else:
            total = sum(o.get("chance", 0) for o in outcomes)
            if abs(total - 1.0) > 1e-6:
                errors.append(f"situation '{sid}': default_outcomes chances sum to {total} (expected 1.0)")

        valid_outcomes = {r["id"] for r in sit.get("resolutions", [])} | {o["id"] for o in outcomes}

        for iv in sit.get("initial_values", []):
            subj = iv.get("subject", "")
            if not subj.startswith("$") or subj[1:] not in role_map:
                errors.append(f"situation '{sid}': initial_values subject '{subj}' must be role variable")

        seen_actions: set[str] = set()
        for act in sit.get("actions", []):
            aid = act.get("id")
            if not isinstance(aid, str) or not ID_RE.match(aid) or aid in seen_actions:
                errors.append(f"situation '{sid}': invalid or duplicate action id '{aid}'")
                continue
            seen_actions.add(aid)
            at = act.get("at", "")
            if not at.startswith("$") or at[1:] not in role_map or role_map[at[1:]]["type"] != "place":
                errors.append(f"situation '{sid}'.action[{aid}]: 'at' must be a $place role variable")
            w = act.get("with")
            if w is not None:
                if not isinstance(w, str) or not w.startswith("$") or w[1:] not in role_map or role_map[w[1:]]["type"] != "person":
                    errors.append(f"situation '{sid}'.action[{aid}]: 'with' must be a $person role variable")
                elif at.startswith("$") and at[1:] in default_bindings and w[1:] in default_bindings:
                    target_place = default_bindings[at[1:]]
                    person_obj = people.get(default_bindings[w[1:]], {})
                    scheduled_places = {e["place"] for e in person_obj.get("schedule", [])}
                    if target_place not in scheduled_places:
                        errors.append(
                            f"situation '{sid}'.action[{aid}]: '{default_bindings[w[1:]]}' is never scheduled at '{target_place}'"
                        )
            cost = act.get("cost", {})
            if not isinstance(cost, dict) or not isinstance(cost.get("money", 0), int) or cost.get("money", 0) < 0:
                errors.append(f"situation '{sid}'.action[{aid}]: invalid cost.money")
            if not isinstance(cost.get("minutes", 0), int) or cost.get("minutes", 0) < 0:
                errors.append(f"situation '{sid}'.action[{aid}]: invalid cost.minutes")
            if "chance" in act and not (isinstance(act["chance"], (int, float)) and 0 < act["chance"] <= 1):
                errors.append(f"situation '{sid}'.action[{aid}]: invalid chance")
            if not isinstance(act.get("refusal"), str) or not act["refusal"].strip():
                errors.append(f"situation '{sid}'.action[{aid}]: missing refusal")
            if w is not None and "npc" not in act:
                t_ask = act.get("talk_ask")
                t_says = act.get("talk_says")
                if not isinstance(t_ask, list) or not t_ask or not all(isinstance(x, str) and x.strip() for x in t_ask):
                    errors.append(
                        f"situation '{sid}'.action[{aid}]: player action with '{w}' must declare non-empty talk_ask list"
                    )
                if not isinstance(t_says, str) or not t_says.strip():
                    errors.append(
                        f"situation '{sid}'.action[{aid}]: player action with '{w}' must declare non-empty talk_says string"
                    )
                else:
                    for vname in VAR_RE.findall(t_says):
                        if vname not in role_map:
                            errors.append(
                                f"situation '{sid}'.action[{aid}].talk_says: unknown role variable '${vname}'"
                            )
            if "npc" in act:
                npc = act["npc"]
                who = npc.get("who", "")
                if not who.startswith("$") or who[1:] not in role_map or role_map[who[1:]]["type"] != "person":
                    errors.append(f"situation '{sid}'.action[{aid}].npc: invalid who '{who}'")
                if not DUR_RE.match(npc.get("after", "")):
                    errors.append(f"situation '{sid}'.action[{aid}].npc: invalid after '{npc.get('after')}'")
                for c in npc.get("if", []):
                    validate_condition(c, f"situation '{sid}'.action[{aid}].npc", errors, used_conditions, people, places, ships, facts, role_map)
            for c in act.get("if", []):
                validate_condition(c, f"situation '{sid}'.action[{aid}]", errors, used_conditions, people, places, ships, facts, role_map)
            for e in act.get("effects", []):
                validate_effect(e, f"situation '{sid}'.action[{aid}]", errors, used_effects, role_map, sid, valid_outcomes)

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

        sit_without_roles = {k: v for k, v in sit.items() if k != "roles"}
        for s in walk_strings(sit_without_roles):
            for m in VAR_RE.finditer(s):
                vname = m.group(1)
                if "." in vname:
                    base_role, prop = vname.split(".", 1)
                    if prop == "first_name":
                        if base_role not in role_map or role_map[base_role]["type"] != "person":
                            errors.append(f"situation '{sid}': invalid person property variable '${vname}' in '{s}'")
                    elif base_role not in role_map or role_map[base_role]["type"] != "ship":
                        errors.append(f"situation '{sid}': invalid ship property variable '${vname}' in '{s}'")
                elif vname != "player" and vname not in role_map:
                    errors.append(f"situation '{sid}': undeclared variable '${vname}' in '{s}'")
            for lit in forbidden_literals:
                if _check_term_leak(lit, s):
                    errors.append(f"situation '{sid}': literal entity '{lit}' found in '{s}'")
            s_low = s.lower()
            for npart in forbidden_name_parts:
                if re.search(rf"\b{re.escape(npart)}\b", s_low):
                    errors.append(f"situation '{sid}': literal resident name token '{npart}' found in '{s}'")

        sit_rendered_topics = validate_situation_role_claims_and_topics(
            sid,
            sit,
            role_map,
            default_bindings,
            people,
            places,
            ships,
            facts,
            known_by_person,
            used_conditions,
            errors,
        )
        for tpid, tlist in sit_rendered_topics.items():
            extra_topics_by_person.setdefault(tpid, []).extend(tlist)

        if not bind_errs:
            _check_reachability_for_binding(
                f"{sid} default", sit, default_bindings, player_start, people, facts, errors, notes
            )
            _validate_default_meeting_schedules(sid, sit, default_bindings, people, errors, notes)

    validate_vocabulary_doc(content_dir, used_conditions, used_effects, errors)
    validate_common_knowledge(content_dir, situations, facts, ships, errors, notes)
    validate_usable_skills_courses_and_jobs(content_dir, places, people, errors, notes)
    validate_no_duplicate_spoken_lines(people, content_dir, errors, notes)
    validate_life_threads(people, places, ships, situations, facts, errors, notes)
    validate_life_turns(content_dir, people, places, situations, facts, errors, notes)
    validate_salvage_content(content_dir, places, people, errors, notes)
    _validate_topic_freshness(people, ships, facts, errors, notes, extra_topics_by_person)
    repo_root_str = str(Path(__file__).resolve().parents[1])
    if repo_root_str not in sys.path:
        sys.path.insert(0, repo_root_str)
    from methuselah.navigation import validate_all_named_people_and_places
    nav_errors, nav_notes = validate_all_named_people_and_places(content_dir)
    errors.extend(nav_errors)
    notes.extend(nav_notes)
    notes.extend(validate_recasts(situations, people, places, ships, facts, player_start, errors))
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


_COMMON_CATEGORIES = {
    "air-strike",
    "copies-law",
    "companies",
    "rent",
    "work",
    "certificates",
    "ships-routes",
    "places",
    "food",
    "religion-funerals",
    "earth",
    "scandals",
}

_HIDDEN_HINT_PHRASES = (
    "0.2 kpa",
    "1.1 kpa",
    "seal leak",
    "leaking seal",
    "silence clause",
    "pressurized in dock",
    "640 scrip",
    "crew tab",
    "1,900",
    "nineteen days",
    "altered death",
    "altered one death",
    "timestamp inquiry",
    "unsigned inquiry",
    "unsigned note",
    "dock concession",
    "machine overrun",
    "1,200 note",
    "1,200 scrip",
    "nine payments",
    "1,260",
    "320 scrip",
    "deferred berth fee",
)


def _check_no_situation_or_secret_hints(
    text: str,
    ctx: str,
    situations: dict[str, dict[str, Any]],
    facts: dict[str, dict[str, Any]],
    errors: list[str],
    *,
    forbid_situation_ships: bool = False,
    ships: dict[str, dict[str, Any]] | None = None,
) -> None:
    low = text.lower()
    for sid in situations:
        if sid in low:
            errors.append(f"{ctx}: mentions situation id '{sid}'")
    for fid, fa in facts.items():
        if fa.get("hidden") and fid in low:
            errors.append(f"{ctx}: mentions hidden fact id '{fid}'")
    for phrase in _HIDDEN_HINT_PHRASES:
        if phrase in low:
            errors.append(f"{ctx}: hints at hidden/situation phrase '{phrase}'")
    if forbid_situation_ships and ships:
        sit_ships = {
            str(r["cast"])
            for sit in situations.values()
            for r in sit.get("roles", [])
            if r.get("type") == "ship" and r.get("cast")
        }
        for sh_id in sit_ships:
            sh = ships.get(sh_id)
            if sh and sh["name"].lower() in low:
                errors.append(f"{ctx}: names active-situation ship '{sh['name']}'")


def validate_common_knowledge(
    content_dir: Path,
    situations: dict[str, dict[str, Any]],
    facts: dict[str, dict[str, Any]],
    ships: dict[str, dict[str, Any]],
    errors: list[str],
    notes: list[str],
) -> None:
    common_dir = content_dir / "common"
    if not common_dir.is_dir():
        errors.append(f"missing {common_dir}")
        return
    entries = load_dir(common_dir, errors)
    seen_cats: set[str] = set()
    for cid, entry in sorted(entries.items()):
        cat = entry.get("category")
        if cat not in _COMMON_CATEGORIES:
            errors.append(f"common '{cid}': invalid category '{cat}'")
        else:
            seen_cats.add(cat)
        ask = entry.get("ask")
        if not isinstance(ask, list) or not ask or not all(isinstance(w, str) and w.strip() for w in ask):
            errors.append(f"common '{cid}': ask must be a non-empty list of strings")
        acc = entry.get("account")
        if not isinstance(acc, str) or not acc.strip():
            errors.append(f"common '{cid}': account must be a non-empty string")
        else:
            _check_no_situation_or_secret_hints(
                acc, f"common '{cid}'.account", situations, facts, errors,
                forbid_situation_ships=True, ships=ships,
            )
        ops = entry.get("opinions")
        if not isinstance(ops, list) or not (2 <= len(ops) <= 3):
            errors.append(f"common '{cid}': opinions must have 2 to 3 entries")
        else:
            for oidx, o in enumerate(ops):
                if not isinstance(o, dict):
                    errors.append(f"common '{cid}': opinions[{oidx}] must be an object")
                    continue
                if not isinstance(o.get("stance"), str) or not ID_RE.match(o["stance"]):
                    errors.append(f"common '{cid}': opinions[{oidx}].stance must be kebab-case")
                hb = o.get("held_by")
                if not isinstance(hb, list) or not hb:
                    errors.append(f"common '{cid}': opinions[{oidx}].held_by must be non-empty list")
                else:
                    for sel in hb:
                        if not isinstance(sel, str) or ":" not in sel or sel.split(":", 1)[0] not in {"traits", "skills", "districts", "people"}:
                            errors.append(f"common '{cid}': opinions[{oidx}].held_by invalid selector '{sel}'")
                osays = o.get("says")
                if not isinstance(osays, str) or not osays.strip():
                    errors.append(f"common '{cid}': opinions[{oidx}].says must be a non-empty string")
                else:
                    _check_no_situation_or_secret_hints(
                        osays, f"common '{cid}'.opinions[{oidx}]", situations, facts, errors,
                        forbid_situation_ships=True, ships=ships,
                    )
    missing_cats = sorted(_COMMON_CATEGORIES - seen_cats)
    if missing_cats:
        errors.append(f"common/: missing categories {missing_cats}")
    notes.append(f"PASS common/: {len(entries)} entries across {len(seen_cats)} categories, zero situation/secret hints.")


_CERT_LORE_ONLY_IDS = frozenset({"dock-pass-flags", "course-exam-schedule"})
_SCRIP_PRICE_RE = re.compile(r"\b(\d{2,4})\s+scrip\b", re.IGNORECASE)
_NAMED_COURSE_RE = re.compile(r"\b(certificate|cert|course|exam|stamp|ticket)\b", re.IGNORECASE)
_NAMED_JOB_RE = re.compile(r"\b(shift|job)\b", re.IGNORECASE)
_TIME_OF_DAY_BUCKETS = ("morning", "afternoon", "evening", "night")
_TIME_OF_DAY_WORD_RE = re.compile(
    r"\b(morning|afternoon|evening|night|noon|midnight|lunch|dawn|dusk|breakfast|dinner|supper)\b",
    re.IGNORECASE,
)


def validate_usable_skills_courses_and_jobs(
    content_dir: Path,
    places: dict[str, dict[str, Any]],
    people: dict[str, dict[str, Any]],
    errors: list[str],
    notes: list[str],
) -> None:
    """Sixteenth additions (Part 1 & 3): refuse content naming a price, course, job, or place with no way to use it."""
    opening: dict[str, Any] = {}
    opening_path = content_dir / "opening.json"
    if opening_path.is_file():
        try:
            opening = json.loads(opening_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            opening = {}
    skills = load_dir(content_dir / "skills", errors) if (content_dir / "skills").is_dir() else {}
    courses = load_dir(content_dir / "courses", errors) if (content_dir / "courses").is_dir() else {}
    jobs = load_dir(content_dir / "jobs", errors) if (content_dir / "jobs").is_dir() else {}
    pools = load_dir(content_dir / "shift_events", errors) if (content_dir / "shift_events").is_dir() else {}

    # 1. Opening bunk unit must be specified so a new arrival can find their own bunk.
    op_player = opening.get("player") or {}
    if not str(op_player.get("bunk_unit") or "").strip():
        errors.append("opening.json: player.bunk_unit must be a non-empty bunk identifier (e.g. 'Pod 3-14')")

    # 2. Validate skills & masters.
    valid_ranks = {"novice", "hand", "competent", "seasoned", "expert", "master"}
    for sid, sdef in sorted(skills.items()):
        if not sdef.get("name") or not sdef.get("family"):
            errors.append(f"skill '{sid}': must define name and family")
        for sup in sdef.get("supports") or []:
            if sup not in skills:
                errors.append(f"skill '{sid}': supports unknown skill '{sup}'")
        for m in sdef.get("masters") or []:
            pid = m.get("person_id")
            if pid not in people:
                errors.append(f"skill '{sid}': master '{pid}' is not a known person")
        for pr in sdef.get("practitioners") or []:
            pid = pr.get("person_id")
            if pid not in people:
                errors.append(f"skill '{sid}': practitioner '{pid}' is not a known person")

    # 3. Validate courses (location, examiner, skill, price > 0, and at least one usable unlocked job).
    for cid, cdef in sorted(courses.items()):
        if cdef.get("location_id") not in places:
            errors.append(f"course '{cid}': unknown location_id '{cdef.get('location_id')}'")
        if cdef.get("examiner_id") and cdef.get("examiner_id") not in people:
            errors.append(f"course '{cid}': unknown examiner_id '{cdef.get('examiner_id')}'")
        if cdef.get("skill_id") and cdef.get("skill_id") not in skills:
            errors.append(f"course '{cid}': unknown skill_id '{cdef.get('skill_id')}'")
        if not isinstance(cdef.get("price"), int) or int(cdef["price"]) <= 0:
            errors.append(f"course '{cid}': price must be a positive integer")
        unlocks = cdef.get("unlocks_jobs") or []
        if not unlocks:
            errors.append(f"course '{cid}': has no usable unlocked jobs")
        for ujid in unlocks:
            if ujid not in jobs:
                errors.append(f"course '{cid}': unlocks unknown job '{ujid}'")

    # 4. Validate jobs (place, employer, skill, proof requirements, and >= 62 eligible lowest-rank shift events per time-of-day bucket).
    events_by_job_tod: dict[str, dict[str, set[str]]] = {}
    for pool_id, pool in sorted(pools.items()):
        jids = pool.get("job_ids") or []
        evs = pool.get("events") or []
        if not jids:
            errors.append(f"shift_events '{pool_id}': must declare non-empty job_ids")
        seen_in_pool: set[str] = set()
        eligible_by_tod: dict[str, set[str]] = {b: set() for b in _TIME_OF_DAY_BUCKETS}
        for ev in evs:
            eid = ev.get("id")
            if not isinstance(eid, str) or not eid:
                errors.append(f"shift_events '{pool_id}': event missing id")
                continue
            if eid in seen_in_pool:
                errors.append(f"shift_events '{pool_id}': duplicate event id '{eid}'")
            seen_in_pool.add(eid)
            text_blob = f"{ev.get('text', '')} {ev.get('skilled_notice', '')}"
            req_tod = ev.get("time_of_day")
            if _TIME_OF_DAY_WORD_RE.search(text_blob) and not req_tod:
                errors.append(
                    f"shift_events '{pool_id}'.{eid}: names a time of day without a 'time_of_day' condition"
                )
            if req_tod:
                allowed = [req_tod] if isinstance(req_tod, str) else list(req_tod)
                bad_b = [b for b in allowed if b not in _TIME_OF_DAY_BUCKETS]
                if bad_b:
                    errors.append(f"shift_events '{pool_id}'.{eid}: invalid time_of_day bucket(s) {bad_b}")
            else:
                allowed = list(_TIME_OF_DAY_BUCKETS)
            min_r = ev.get("min_rank")
            if not min_r or min_r == "novice":
                for b in allowed:
                    if b in eligible_by_tod:
                        eligible_by_tod[b].add(eid)
        for jid in jids:
            if jid not in jobs:
                errors.append(f"shift_events '{pool_id}': references unknown job '{jid}'")
            else:
                jmap = events_by_job_tod.setdefault(jid, {b: set() for b in _TIME_OF_DAY_BUCKETS})
                for b in _TIME_OF_DAY_BUCKETS:
                    jmap[b].update(eligible_by_tod[b])

    for jid, jdef in sorted(jobs.items()):
        if jdef.get("location_id") not in places:
            errors.append(f"job '{jid}': unknown location_id '{jdef.get('location_id')}'")
        if jdef.get("employer_id") not in people:
            errors.append(f"job '{jid}': unknown employer_id '{jdef.get('employer_id')}'")
        if jdef.get("skill_id") and jdef.get("skill_id") not in skills:
            errors.append(f"job '{jid}': unknown skill_id '{jdef.get('skill_id')}'")
        if jdef.get("destination_place_id") and jdef.get("destination_place_id") not in places:
            errors.append(f"job '{jid}': unknown destination_place_id '{jdef.get('destination_place_id')}'")
        if jdef.get("recipient_id") and jdef.get("recipient_id") not in people:
            errors.append(f"job '{jid}': unknown recipient_id '{jdef.get('recipient_id')}'")

        reqs = jdef.get("requires") or {}
        if isinstance(reqs, dict):
            clauses = []
            for k in ("certificate", "skill", "reference_from", "min_completed_jobs", "apprentice_of"):
                if k in reqs:
                    clauses.append({k: reqs[k]})
            for cl in reqs.get("or_proof") or []:
                if isinstance(cl, dict):
                    clauses.append(cl)
            for cl in clauses:
                if "certificate" in cl and cl["certificate"] not in courses:
                    errors.append(f"job '{jid}': requires unknown certificate '{cl['certificate']}'")
                if "skill" in cl:
                    sk = cl["skill"]
                    if sk.get("id") not in skills:
                        errors.append(f"job '{jid}': requires unknown skill '{sk.get('id')}'")
                    if sk.get("min_rank") not in valid_ranks:
                        errors.append(f"job '{jid}': requires invalid min_rank '{sk.get('min_rank')}'")
                if "reference_from" in cl and cl["reference_from"] not in people:
                    errors.append(f"job '{jid}': requires reference from unknown person '{cl['reference_from']}'")
                if "apprentice_of" in cl and cl["apprentice_of"] not in people:
                    errors.append(f"job '{jid}': requires apprenticeship with unknown person '{cl['apprentice_of']}'")
                if "min_completed_jobs" in cl and cl["min_completed_jobs"].get("job_id") not in jobs:
                    errors.append(f"job '{jid}': requires unknown prior job '{cl['min_completed_jobs'].get('job_id')}'")

        if jdef.get("job_kind", "shift") == "shift" and jdef.get("repeatable"):
            jmap = events_by_job_tod.get(jid, {b: set() for b in _TIME_OF_DAY_BUCKETS})
            for b in _TIME_OF_DAY_BUCKETS:
                ev_count = len(jmap[b])
                if ev_count < 62:
                    errors.append(
                        f"job '{jid}': repeatable shift job has only {ev_count} lowest-rank shift events "
                        f"for '{b}' (need >= 62 so a 31-day month never repeats)"
                    )

    # 5. Cross-check common knowledge for named certificates/courses, jobs, prices, and places with no way to use them.
    common_dir = content_dir / "common"
    if common_dir.is_dir():
        common_entries = load_dir(common_dir, [])
        all_job_pays = {int(j.get("pay", 0)) for j in jobs.values()}
        bunk_rate = int(op_player.get("bunk_nightly_rate", 18) or 18)
        for cid, entry in sorted(common_entries.items()):
            acc = str(entry.get("account") or "")
            cat = entry.get("category")

            # Explicit structured references (usable_course, usable_job, usable_place) must resolve.
            if entry.get("usable_course") and entry["usable_course"] not in courses:
                errors.append(f"common '{cid}': names course '{entry['usable_course']}' with no course file")
            if entry.get("usable_job") and entry["usable_job"] not in jobs:
                errors.append(f"common '{cid}': names job '{entry['usable_job']}' with no job file")
            if entry.get("usable_place") and entry["usable_place"] not in places:
                errors.append(f"common '{cid}': names place '{entry['usable_place']}' with no place file")

            # Every described certificate/course in category 'certificates' (except conduct-flag lore) must be usable.
            if cat == "certificates" and cid not in _CERT_LORE_ONLY_IDS:
                if cid not in courses:
                    errors.append(
                        f"common '{cid}': describes a certificate/course with no usable course in content/courses/{cid}.json"
                    )
                else:
                    course_price = int(courses[cid]["price"])
                    for m in _SCRIP_PRICE_RE.finditer(acc):
                        cited = int(m.group(1))
                        if cited != course_price:
                            errors.append(
                                f"common '{cid}': cites price {cited} scrip but course '{cid}' charges {course_price} scrip"
                            )

            # Check station-day-shifts prices match real jobs, and deck-3-bunks matches bunk_nightly_rate.
            if cid == "deck-3-bunks":
                m = _SCRIP_PRICE_RE.search(acc)
                if m and int(m.group(1)) != bunk_rate:
                    errors.append(
                        f"common '{cid}': cites {m.group(1)} scrip/night but opening bunk_nightly_rate is {bunk_rate}"
                    )
            if cid == "station-day-shifts":
                for expected_pay in (24, 32, 36, 38, 44, 48):
                    if str(expected_pay) in acc and expected_pay not in all_job_pays:
                        errors.append(
                            f"common '{cid}': names a {expected_pay}-scrip shift with no matching job in content/jobs/"
                        )

            # General usability check: if an entry names a specific price alongside a course/exam/certificate
            # in any category other than historical/rent/work-lore, verify a matching course or job honors that price.
            if cat not in ("rent", "ships-routes", "food", "scandals", "companies", "earth", "air-strike", "copies-law", "religion-funerals", "places"):
                if _NAMED_COURSE_RE.search(acc) and _SCRIP_PRICE_RE.search(acc) and cid not in courses:
                    prices_found = [int(m.group(1)) for m in _SCRIP_PRICE_RE.finditer(acc)]
                    course_prices = {int(c["price"]) for c in courses.values()}
                    if not any(p in course_prices for p in prices_found):
                        errors.append(
                            f"common '{cid}': names a priced course/certificate ({prices_found} scrip) with no usable course"
                        )

    notes.append(
        f"PASS skills/courses/jobs: {len(skills)} skills, {len(courses)} courses, "
        f"{len(jobs)} jobs, {sum(len(p.get('events') or []) for p in pools.values())} shift events."
    )


def validate_person_life_and_requests(
    pid: str,
    pe: dict[str, Any],
    people: dict[str, dict[str, Any]],
    places: dict[str, dict[str, Any]],
    situations: dict[str, dict[str, Any]],
    facts: dict[str, dict[str, Any]],
    seen_request_ids: set[str],
    errors: list[str],
) -> None:
    lf = pe.get("life")
    if not isinstance(lf, dict):
        errors.append(f"person '{pid}': missing life object")
    else:
        for fld in ("origin", "complaint", "pleasure", "ambition", "proud_of"):
            val = lf.get(fld)
            if not isinstance(val, str) or not val.strip():
                errors.append(f"person '{pid}': life.{fld} must be a non-empty string")
            else:
                _check_no_situation_or_secret_hints(val, f"person '{pid}'.life.{fld}", situations, facts, errors)
        likes = lf.get("likes")
        dislikes = lf.get("dislikes")
        if not isinstance(likes, list) or not likes or any(x not in people or x == pid for x in likes):
            errors.append(f"person '{pid}': life.likes must be non-empty list of valid other person IDs")
        if not isinstance(dislikes, list) or not dislikes or any(x not in people or x == pid for x in dislikes):
            errors.append(f"person '{pid}': life.dislikes must be non-empty list of valid other person IDs")
        if isinstance(likes, list) and isinstance(dislikes, list) and (set(likes) & set(dislikes)):
            errors.append(f"person '{pid}': life.likes and life.dislikes overlap")
        ops = lf.get("opinions")
        if not isinstance(ops, list) or len(ops) < 2:
            errors.append(f"person '{pid}': life.opinions must have >= 2 entries")
        else:
            for oidx, o in enumerate(ops):
                if not isinstance(o, dict) or o.get("about") not in people or o.get("about") == pid:
                    errors.append(f"person '{pid}': life.opinions[{oidx}].about invalid")
                elif not isinstance(o.get("says"), str) or not o["says"].strip():
                    errors.append(f"person '{pid}': life.opinions[{oidx}].says must be non-empty")
                else:
                    _check_no_situation_or_secret_hints(o["says"], f"person '{pid}'.life.opinions[{oidx}]", situations, facts, errors)
                if not isinstance(o.get("trust_min"), int):
                    errors.append(f"person '{pid}': life.opinions[{oidx}].trust_min must be int")
        goss = lf.get("gossip")
        if not isinstance(goss, list) or not goss:
            errors.append(f"person '{pid}': life.gossip must be non-empty list")
        else:
            for gidx, g in enumerate(goss):
                if not isinstance(g, dict):
                    errors.append(f"person '{pid}': life.gossip[{gidx}] must be an object")
                    continue
                if not isinstance(g.get("ask"), list) or not g["ask"]:
                    errors.append(f"person '{pid}': life.gossip[{gidx}].ask must be non-empty list")
                if not isinstance(g.get("says"), str) or not g["says"].strip():
                    errors.append(f"person '{pid}': life.gossip[{gidx}].says must be non-empty")
                else:
                    _check_no_situation_or_secret_hints(g["says"], f"person '{pid}'.life.gossip[{gidx}]", situations, facts, errors)
                if not isinstance(g.get("accurate"), bool):
                    errors.append(f"person '{pid}': life.gossip[{gidx}].accurate must be bool")
                if not isinstance(g.get("trust_min"), int):
                    errors.append(f"person '{pid}': life.gossip[{gidx}].trust_min must be int")

    reqs = pe.get("requests")
    if not isinstance(reqs, list):
        errors.append(f"person '{pid}': requests must be a list")
        return
    if not reqs:
        return
    for ridx, r in enumerate(reqs):
        if not isinstance(r, dict):
            errors.append(f"person '{pid}': requests[{ridx}] must be an object")
            continue
        rid = r.get("id")
        if not isinstance(rid, str) or not ID_RE.match(rid):
            errors.append(f"person '{pid}': requests[{ridx}].id invalid '{rid}'")
        elif rid in seen_request_ids:
            errors.append(f"person '{pid}': duplicate request id '{rid}'")
        else:
            seen_request_ids.add(rid)
        wa = r.get("when_active")
        if not isinstance(wa, dict) or wa.get("place") not in places:
            errors.append(f"person '{pid}': requests[{ridx}].when_active invalid")
        else:
            r_days = set(wa.get("days", []))
            r_from = parse_time(wa["from"])
            r_to = parse_time(wa["to"], allow_24=True)
            r_place = wa["place"]
            # Must overlap with an actual awake non-transit slot in the person's schedule
            overlaps = False
            for s in pe.get("schedule", []):
                if s.get("place") != r_place or not _is_awake_slot(s):
                    continue
                if not (r_days & set(s.get("days", []))):
                    continue
                sf = parse_time(s["from"])
                st = parse_time(s["to"], allow_24=True)
                if min(st, r_to) > max(sf, r_from):
                    overlaps = True
                    break
            if not overlaps:
                errors.append(
                    f"person '{pid}': request '{rid}' when_active {r_place} {wa['from']}-{wa['to']} does not overlap schedule"
                )
        for fld in ("title", "pitch"):
            if not isinstance(r.get(fld), str) or not r[fld].strip():
                errors.append(f"person '{pid}': requests[{ridx}].{fld} must be non-empty")
            else:
                _check_no_situation_or_secret_hints(r[fld], f"person '{pid}'.requests[{ridx}].{fld}", situations, facts, errors)
        ap = r.get("ask_player", "")
        if not isinstance(ap, str):
            errors.append(f"person '{pid}': requests[{ridx}].ask_player must be a string")
        elif ap.strip():
            _check_no_situation_or_secret_hints(ap, f"person '{pid}'.requests[{ridx}].ask_player", situations, facts, errors)
        cost = r.get("cost")
        if not isinstance(cost, dict) or not isinstance(cost.get("money"), int) or cost["money"] < 0 or not isinstance(cost.get("minutes"), int) or cost["minutes"] < 0:
            errors.append(f"person '{pid}': requests[{ridx}].cost invalid")
        rew = r.get("reward")
        if not isinstance(rew, dict) or not isinstance(rew.get("money"), int) or rew["money"] < 0 or not isinstance(rew.get("trust_delta"), int):
            errors.append(f"person '{pid}': requests[{ridx}].reward invalid")
        elif isinstance(cost, dict) and isinstance(cost.get("money"), int):
            if rew["money"] > 12:
                errors.append(f"person '{pid}': request '{rid}' pays {rew['money']} scrip (max 12 for a favour)")
            if rew["money"] - cost["money"] > 8:
                errors.append(
                    f"person '{pid}': request '{rid}' nets {rew['money'] - cost['money']} scrip (max 8 net for a favour)"
                )
        outs = r.get("outcomes")
        if not isinstance(outs, dict) or not all(isinstance(outs.get(k), str) and outs[k].strip() for k in ("done", "refused", "failed")):
            errors.append(f"person '{pid}': requests[{ridx}].outcomes must define done, refused, failed")


_DUP_STOPWORDS = {
    "the", "a", "an", "is", "are", "to", "of", "in", "on", "at", "for", "and",
    "or", "but", "with", "you", "your", "i", "my", "me", "it", "that", "this",
    "not", "no", "be", "if", "as", "so", "by", "from", "up", "out", "off",
    "get", "got", "have", "has", "had", "will", "would", "can", "just",
}


def _person_overlaps_window(
    pe: dict[str, Any],
    place_id: str,
    days: set[str],
    r_from: int,
    r_to: int,
) -> bool:
    for s in pe.get("schedule", []):
        if s.get("place") != place_id or not _is_awake_slot(s):
            continue
        if not (days & set(s.get("days", []))):
            continue
        sf = parse_time(s["from"])
        st = parse_time(s["to"], allow_24=True)
        if min(st, r_to) > max(sf, r_from):
            return True
    return False


def validate_life_threads(
    people: dict[str, dict[str, Any]],
    places: dict[str, dict[str, Any]],
    ships: dict[str, dict[str, Any]],
    situations: dict[str, dict[str, Any]],
    facts: dict[str, dict[str, Any]],
    errors: list[str],
    notes: list[str],
) -> None:
    """Validate multi-step resident life threads: conditions, effects, spread starts, and full reachability."""
    valid_statuses = {"done", "refused", "failed", "drifted", "closed", "any_resolved"}
    all_reqs: dict[str, tuple[str, dict[str, Any]]] = {}
    for pid, pe in sorted(people.items()):
        for rd in pe.get("requests", []):
            if isinstance(rd, dict) and isinstance(rd.get("id"), str):
                all_reqs[rd["id"]] = (pid, rd)

    if not all_reqs:
        return

    full_resident_names = [
        str(pe.get("name") or "")
        for pe in people.values()
        if " " in str(pe.get("name") or "")
    ]

    def _iter_prereqs(rd: dict[str, Any]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        rr = rd.get("requires_request")
        if isinstance(rr, dict):
            out.append(rr)
        elif isinstance(rr, list):
            out.extend(x for x in rr if isinstance(x, dict))
        ra = rd.get("requires_any_request")
        if isinstance(ra, list):
            out.extend(x for x in ra if isinstance(x, dict))
        return out

    # 1. Schema, reference, schedule, and effect validation
    valid_schedule_ids: set[str] = set()
    for rid, (pid, rd) in sorted(all_reqs.items()):
        pe = people[pid]
        ctx = f"person '{pid}'.request '{rid}'"
        if "spoken" in rd and not isinstance(rd["spoken"], bool):
            errors.append(f"{ctx}: spoken must be bool")
        if rd.get("spoken") is False:
            cue = rd.get("scene_cue")
            if not isinstance(cue, str) or not cue.strip():
                errors.append(f"{ctx}: spoken=false requires non-empty scene_cue")
            else:
                _check_no_situation_or_secret_hints(cue, f"{ctx}.scene_cue", situations, facts, errors)
        if "min_day" in rd and (not isinstance(rd["min_day"], (int, float)) or rd["min_day"] < 0):
            errors.append(f"{ctx}: min_day must be non-negative number")
        if "trust_min" in rd and (not isinstance(rd["trust_min"], int) or not (-100 <= rd["trust_min"] <= 100)):
            errors.append(f"{ctx}: trust_min must be int in [-100, 100]")
        if "drift_after_days" in rd and (
            not isinstance(rd["drift_after_days"], (int, float)) or rd["drift_after_days"] <= 0
        ):
            errors.append(f"{ctx}: drift_after_days must be positive number")
        nd = rd.get("next_drift")
        if nd is not None:
            if not isinstance(nd, dict) or nd.get("request_id") not in all_reqs:
                errors.append(f"{ctx}: next_drift.request_id unknown '{nd}'")

        # Check when_active + requires_present overlap
        wa = rd.get("when_active")
        sched_ok = False
        if isinstance(wa, dict) and wa.get("place") in places:
            r_days = set(wa.get("days", []))
            r_from = parse_time(wa["from"])
            r_to = parse_time(wa["to"], allow_24=True)
            r_place = wa["place"]
            sched_ok = _person_overlaps_window(pe, r_place, r_days, r_from, r_to)
            for other_pid in rd.get("requires_present", []) or []:
                if other_pid not in people or other_pid == pid:
                    errors.append(f"{ctx}: requires_present invalid person '{other_pid}'")
                    sched_ok = False
                elif not _person_overlaps_window(people[other_pid], r_place, r_days, r_from, r_to):
                    errors.append(
                        f"{ctx}: requires_present '{other_pid}' never overlaps {r_place} {wa['from']}-{wa['to']}"
                    )
                    sched_ok = False
        if sched_ok:
            valid_schedule_ids.add(rid)

        # Check prerequisites
        for pre in _iter_prereqs(rd):
            prid = pre.get("id")
            if prid not in all_reqs or prid == rid:
                errors.append(f"{ctx}: prerequisite references unknown/self request '{prid}'")
            st_val = pre.get("status", "done")
            st_list = [st_val] if isinstance(st_val, str) else (st_val if isinstance(st_val, list) else [])
            if not st_list or any(s not in valid_statuses for s in st_list):
                errors.append(f"{ctx}: prerequisite '{prid}' invalid status '{st_val}'")
            if "after_days" in pre and (not isinstance(pre["after_days"], (int, float)) or pre["after_days"] < 0):
                errors.append(f"{ctx}: prerequisite '{prid}' invalid after_days '{pre['after_days']}'")

        # Check blocks_request and closes_requests
        for blk in rd.get("blocks_request", []) or []:
            bid = blk if isinstance(blk, str) else (blk.get("id") if isinstance(blk, dict) else None)
            if bid not in all_reqs or bid == rid:
                errors.append(f"{ctx}: blocks_request invalid target '{blk}'")
        for crid in rd.get("closes_requests", []) or []:
            if crid not in all_reqs or crid == rid:
                errors.append(f"{ctx}: closes_requests invalid target '{crid}'")

        # Check requires_facts
        for fid in rd.get("requires_facts", []) or []:
            if fid not in facts:
                errors.append(f"{ctx}: requires_facts unknown fact '{fid}'")

        # Check requires_answer
        rans = rd.get("requires_answer")
        if rans is not None:
            if not isinstance(rans, dict):
                errors.append(f"{ctx}: requires_answer must be an object")
            else:
                arid = rans.get("request_id")
                if arid is not None:
                    if arid not in all_reqs:
                        errors.append(f"{ctx}: requires_answer references unknown request '{arid}'")
                    elif not str(all_reqs[arid][1].get("ask_player") or "").strip():
                        errors.append(
                            f"{ctx}: requires_answer references '{arid}' which has no ask_player question"
                        )

        # Check requires_events references
        for evc in rd.get("requires_events", []) or []:
            if not isinstance(evc, dict):
                errors.append(f"{ctx}: requires_events entry must be object")
                continue
            et = evc.get("type")
            if et == "ship_status" and evc.get("ship") not in ships:
                errors.append(f"{ctx}: requires_events unknown ship '{evc.get('ship')}'")
            elif et == "person_alive" and evc.get("person") not in people:
                errors.append(f"{ctx}: requires_events unknown person '{evc.get('person')}'")
            elif et not in {"thread_flag", "ship_status", "person_alive", "has_object"}:
                errors.append(f"{ctx}: requires_events unknown type '{et}'")

        # Check effects
        for ekey in ("done_effects", "refuse_effects", "fail_effects", "drift_effects"):
            elist = rd.get(ekey)
            if elist is None:
                continue
            if not isinstance(elist, list):
                errors.append(f"{ctx}.{ekey}: must be a list")
                continue
            for eidx, eff in enumerate(elist):
                ectx = f"{ctx}.{ekey}[{eidx}]"
                if not isinstance(eff, dict):
                    errors.append(f"{ectx}: must be object")
                    continue
                et = eff.get("type")
                if et == "place_notice":
                    if eff.get("place") not in places:
                        errors.append(f"{ectx}: unknown place '{eff.get('place')}'")
                    nt = eff.get("text")
                    if not isinstance(nt, str) or not nt.strip():
                        errors.append(f"{ectx}: place_notice.text required")
                    else:
                        _check_no_situation_or_secret_hints(nt, ectx, situations, facts, errors)
                        for fn in full_resident_names:
                            if re.search(rf"\b{re.escape(fn)}\b", nt, re.IGNORECASE):
                                errors.append(f"{ectx}: place_notice names full resident '{fn}' (use first name or role)")
                elif et == "grant_object":
                    if not isinstance(eff.get("id"), str) or not eff["id"].strip():
                        errors.append(f"{ectx}: grant_object.id required")
                    if not isinstance(eff.get("label"), str) or not eff["label"].strip():
                        errors.append(f"{ectx}: grant_object.label required")
                elif et == "adjust_trust":
                    if eff.get("person") not in people:
                        errors.append(f"{ectx}: adjust_trust unknown person '{eff.get('person')}'")
                    oth = eff.get("other")
                    if oth != "$player" and oth not in people:
                        errors.append(f"{ectx}: adjust_trust unknown other '{oth}'")
                    if not isinstance(eff.get("delta"), int):
                        errors.append(f"{ectx}: adjust_trust.delta must be int")
                elif et == "introduction":
                    if eff.get("target") not in people or eff.get("target") == pid:
                        errors.append(f"{ectx}: introduction invalid target '{eff.get('target')}'")
                elif et == "reference":
                    iss = eff.get("issuer", pid)
                    if iss not in people:
                        errors.append(f"{ectx}: reference unknown issuer '{iss}'")
                elif et == "set_flag":
                    if not isinstance(eff.get("flag"), str) or not eff["flag"].strip():
                        errors.append(f"{ectx}: set_flag.flag required")
                elif et == "bystander_remark":
                    bp = eff.get("person")
                    bt = eff.get("text")
                    if bp not in people or (bp == pid and ekey != "drift_effects"):
                        errors.append(f"{ectx}: bystander_remark invalid person '{bp}'")
                    if not isinstance(bt, str) or not bt.strip():
                        errors.append(f"{ectx}: bystander_remark.text required")
                    else:
                        _check_no_situation_or_secret_hints(bt, ectx, situations, facts, errors)
                        for fn in full_resident_names:
                            if re.search(rf"\b{re.escape(fn)}\b", bt, re.IGNORECASE):
                                errors.append(f"{ectx}: bystander_remark names full resident '{fn}' (use first name)")
                else:
                    errors.append(f"{ectx}: unknown effect type '{et}'")

    # 2. Spread-starts check: at most 2 root Step-1 threads in the first two days (min_day < 2)
    early_roots: list[str] = []
    root_days: list[float] = []
    for rid, (pid, rd) in sorted(all_reqs.items()):
        if not rd.get("requires_request") and not rd.get("requires_any_request"):
            md = float(rd.get("min_day", 0) or 0)
            root_days.append(md)
            if md < 2.0:
                early_roots.append(rid)
            st_cfg = rd.get("start_triggers")
            if st_cfg is not None:
                if not isinstance(st_cfg, dict):
                    errors.append(f"request '{rid}'.start_triggers must be an object")
                else:
                    for tlist_k in ("any", "all"):
                        for trig in st_cfg.get(tlist_k) or []:
                            if not isinstance(trig, dict):
                                errors.append(f"request '{rid}'.start_triggers.{tlist_k} entries must be objects")
                                continue
                            ttype = trig.get("type")
                            if ttype not in ("met_any", "trust_any", "talked_times", "situation_resolved", "ship_status", "ship_arrived_any", "shift_completed_any", "thread_flag"):
                                errors.append(f"request '{rid}'.start_triggers unknown type '{ttype}'")
                            if trig.get("person") and trig["person"] not in people:
                                errors.append(f"request '{rid}'.start_triggers references unknown person '{trig['person']}'")
                            for pp in trig.get("people") or []:
                                if pp not in people:
                                    errors.append(f"request '{rid}'.start_triggers references unknown person '{pp}'")
                            if trig.get("ship") and trig["ship"] not in ships:
                                errors.append(f"request '{rid}'.start_triggers references unknown ship '{trig['ship']}'")
                            if trig.get("situation") and trig["situation"] not in situations:
                                errors.append(f"request '{rid}'.start_triggers references unknown situation '{trig['situation']}'")
    if len(early_roots) > 2:
        errors.append(
            f"life threads: {len(early_roots)} root threads start in the first two days ({', '.join(early_roots)}); max 2 allowed"
        )
    if len(root_days) >= 10:
        beyond_m1 = sum(1 for d in root_days if d >= 30.0)
        beyond_m4 = sum(1 for d in root_days if d >= 120.0)
        if beyond_m1 < 4 or beyond_m4 < 2:
            errors.append(
                f"life threads: root threads must spread across the first 6 months (found {beyond_m1} >= day 30, {beyond_m4} >= day 120)"
            )

    # 3. Forward reachability check — refuse ANY step that can never be reached!
    reachable: set[str] = set()
    reachable_states: set[tuple[str, str]] = set()
    reachable_flags: dict[str, set[Any]] = {}
    reachable_objects: set[str] = set()
    drift_targets: set[str] = set()

    def _entry_satisfied(pre: dict[str, Any]) -> bool:
        prid = str(pre.get("id") or "")
        st_val = pre.get("status", "done")
        if st_val == "any_resolved":
            return any((prid, s) in reachable_states for s in ("done", "refused", "failed", "drifted", "closed"))
        wants = [st_val] if isinstance(st_val, str) else list(st_val)
        return any((prid, s) in reachable_states for s in wants)

    def _self_contradicts_block(rd: dict[str, Any]) -> bool:
        # Check if an AND requires_request demands a state that blocks_request forbids
        rr = rd.get("requires_request") or []
        if isinstance(rr, dict):
            rr = [rr]
        req_demands: dict[str, set[str]] = {}
        for pre in rr:
            if not isinstance(pre, dict):
                continue
            prid = str(pre.get("id") or "")
            sv = pre.get("status", "done")
            req_demands[prid] = {sv} if isinstance(sv, str) else set(sv)
        for blk in rd.get("blocks_request", []) or []:
            if isinstance(blk, str):
                bid, bsts = blk, {"done", "accepted"}
            elif isinstance(blk, dict):
                bid = str(blk.get("id") or "")
                bs = blk.get("status", ["done", "accepted"])
                bsts = {bs} if isinstance(bs, str) else set(bs)
            else:
                continue
            if bid in req_demands and req_demands[bid] and req_demands[bid].issubset(bsts):
                return True
        return False

    def _record_reachable(rid: str, rd: dict[str, Any]) -> None:
        reachable.add(rid)
        for st in ("done", "refused", "failed"):
            reachable_states.add((rid, st))
        if rd.get("drift_after_days") or rid in drift_targets:
            reachable_states.add((rid, "drifted"))
        nd = rd.get("next_drift")
        if isinstance(nd, dict) and nd.get("request_id"):
            drift_targets.add(str(nd["request_id"]))
        for ekey in ("done_effects", "refuse_effects", "fail_effects", "drift_effects"):
            for eff in rd.get(ekey) or []:
                if not isinstance(eff, dict):
                    continue
                if eff.get("type") == "set_flag" and eff.get("flag"):
                    reachable_flags.setdefault(str(eff["flag"]), set()).add(eff.get("value", True))
                elif eff.get("type") == "grant_object" and eff.get("id") and ekey != "drift_effects":
                    reachable_objects.add(str(eff["id"]))

    changed = True
    while changed:
        changed = False
        for rid, (pid, rd) in sorted(all_reqs.items()):
            if rid in reachable or rid not in valid_schedule_ids:
                continue
            if _self_contradicts_block(rd):
                continue
            rr = rd.get("requires_request") or []
            if isinstance(rr, dict):
                rr = [rr]
            if any(isinstance(pre, dict) and not _entry_satisfied(pre) for pre in rr):
                continue
            ra = rd.get("requires_any_request") or []
            if ra and not any(isinstance(pre, dict) and _entry_satisfied(pre) for pre in ra):
                continue
            rans = rd.get("requires_answer")
            if isinstance(rans, dict) and rans.get("request_id"):
                if str(rans["request_id"]) not in reachable:
                    continue
            events_ok = True
            for evc in rd.get("requires_events") or []:
                if not isinstance(evc, dict):
                    continue
                et = evc.get("type")
                if et == "thread_flag":
                    if evc.get("value") not in reachable_flags.get(str(evc.get("flag") or ""), set()):
                        events_ok = False
                        break
                elif et == "has_object":
                    if str(evc.get("object") or "") not in reachable_objects:
                        events_ok = False
                        break
            if not events_ok:
                continue
            _record_reachable(rid, rd)
            changed = True

    for rid, (pid, rd) in sorted(all_reqs.items()):
        if rid not in reachable:
            errors.append(f"person '{pid}': request '{rid}' is unreachable (cannot be reached from start)")

    notes.append(
        f"PASS life threads: {len(all_reqs)} request step(s) validated across "
        f"{len({pid for pid, _ in all_reqs.values()})} residents "
        f"({len(early_roots)} starting in first 2 days, 100% reachable)."
    )


def validate_life_turns(
    content_dir: Path,
    people: dict[str, dict[str, Any]],
    places: dict[str, dict[str, Any]],
    situations: dict[str, dict[str, Any]],
    facts: dict[str, dict[str, Any]],
    errors: list[str],
    notes: list[str],
) -> None:
    """Validate Eighteenth additions: standing life profiles on residents and structured life turns."""
    turns_dir = content_dir / "life_turns"
    if not turns_dir.is_dir():
        errors.append("life_turns: missing content/life_turns/ directory")
        return

    turns: list[dict[str, Any]] = []
    for p in sorted(turns_dir.glob("*.json")):
        try:
            obj = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"life_turns/{p.name}: invalid JSON ({exc})")
            continue
        if isinstance(obj.get("turns"), list):
            turns.extend(t for t in obj["turns"] if isinstance(t, dict))

    if len(turns) < 30:
        errors.append(f"life_turns: requires at least 30 distinct structured turn kinds (found {len(turns)})")

    turn_ids: set[str] = set()
    no_ask_count = 0
    for td in turns:
        tid = str(td.get("id") or "").strip()
        if not tid:
            errors.append("life_turns: turn entry missing id")
            continue
        if tid in turn_ids:
            errors.append(f"life_turns: duplicate turn id '{tid}'")
        turn_ids.add(tid)
        if not td.get("domain"):
            errors.append(f"life_turns '{tid}': missing domain")
        fm = td.get("fact_model")
        if not isinstance(fm, dict):
            errors.append(f"life_turns '{tid}': missing structured fact_model")
            continue
        for req_k in ("change_type", "feeling", "acquaintance_stance", "friend_stance", "if_unhelped_aspect"):
            if not str(fm.get(req_k) or "").strip():
                errors.append(f"life_turns '{tid}': fact_model missing '{req_k}'")
            else:
                _check_no_situation_or_secret_hints(str(fm[req_k]), f"life_turns.{tid}.{req_k}", situations, facts, errors)
        if fm.get("stranger_cue"):
            _check_no_situation_or_secret_hints(str(fm["stranger_cue"]), f"life_turns.{tid}.stranger_cue", situations, facts, errors)
        if str(td.get("ask_player_mode") or "none") == "none":
            no_ask_count += 1
        elif str(td.get("ask_player_mode")) == "choice":
            if not isinstance(td.get("player_choices"), list) or len(td["player_choices"]) < 2:
                errors.append(f"life_turns '{tid}': choice turn must define at least 2 player_choices")

    if turns and (no_ask_count / len(turns)) < 0.70:
        errors.append(f"life_turns: most turns must ask nothing of the player ({no_ask_count}/{len(turns)})")

    for td in turns:
        tid = str(td.get("id") or "")
        for cf in td.get("causal_from") or []:
            if cf not in turn_ids:
                errors.append(f"life_turns '{tid}': causal_from references unknown turn '{cf}'")
        cons = td.get("consequences") if isinstance(td.get("consequences"), dict) else {}
        for nc in cons.get("next_candidates") or []:
            if nc not in turn_ids:
                errors.append(f"life_turns '{tid}': next_candidates references unknown turn '{nc}'")

    # Validate standing profiles across all residents
    standing_count = 0
    for pid, pdoc in sorted(people.items()):
        life = pdoc.get("life") if isinstance(pdoc.get("life"), dict) else {}
        st = life.get("standing")
        if not isinstance(st, dict):
            errors.append(f"people/{pid}.json: life.standing missing (required by Eighteenth additions)")
            continue
        standing_count += 1
        for k in ("household", "work", "money", "health", "home", "ties", "hopes", "fears"):
            if k not in st:
                errors.append(f"people/{pid}.json: life.standing missing '{k}'")
        if not (life.get("themes") or []):
            errors.append(f"people/{pid}.json: life.themes missing")
        for tie in st.get("ties") or []:
            if isinstance(tie, dict):
                tp = str(tie.get("person") or "")
                if tp and not tp.startswith("external:") and tp not in people:
                    errors.append(f"people/{pid}.json: life.standing.ties references unknown person '{tp}'")
                if tie.get("note"):
                    _check_no_situation_or_secret_hints(str(tie["note"]), f"people.{pid}.standing.ties", situations, facts, errors)
        for txt in (
            *(st.get("hopes") or []),
            *(st.get("fears") or []),
            str((st.get("work") or {}).get("detail") or ""),
            str((st.get("money") or {}).get("obligation") or ""),
            str((st.get("health") or {}).get("detail") or ""),
            str((st.get("home") or {}).get("detail") or ""),
            str(life.get("anchor") or ""),
        ):
            if isinstance(txt, str) and txt.strip():
                _check_no_situation_or_secret_hints(txt, f"people.{pid}.standing", situations, facts, errors)

    notes.append(
        f"PASS life_turns: {len(turns)} structured turn kinds ({no_ask_count} ask nothing), "
        f"{standing_count}/{len(people)} resident standing profiles validated."
    )


def validate_no_duplicate_spoken_lines(
    people: dict[str, dict[str, Any]],
    content_dir: Path,
    errors: list[str],
    notes: list[str],
) -> None:
    """Refuse exact or near-duplicate spoken lines across different residents (and common/ opinions)."""
    from collections import defaultdict

    with_reqs = sum(1 for pe in people.values() if pe.get("requests"))
    if with_reqs > len(people) // 2:
        errors.append(
            f"requests: {with_reqs}/{len(people)} residents carry open requests (most people should want nothing from a stranger)"
        )

    def _norm(s: str) -> str:
        return " ".join(re.findall(r"[a-z0-9]+", s.lower()))

    def _toks(s: str) -> set[str]:
        return {w for w in re.findall(r"[a-z0-9]+", s.lower()) if w not in _DUP_STOPWORDS and len(w) >= 3}

    sents: list[tuple[str, str, str, str, set[str]]] = []
    for pid, d in sorted(people.items()):
        blobs: list[tuple[str, str]] = [(f"topic[{i}]", str(t.get("says", ""))) for i, t in enumerate(d.get("topics", []))]
        for k in ("greeting", "refusal_reply", "repeat_reply", "wake_reply"):
            blobs.append((k, str(d.get(k, ""))))
        for rk, rv in (d.get("reactions") or {}).items():
            if isinstance(rv, dict):
                blobs.append((f"rx.{rk}", str(rv.get("says", ""))))
        lf = d.get("life") or {}
        for i, o in enumerate(lf.get("opinions", [])):
            blobs.append((f"life.op[{i}]", str(o.get("says", ""))))
        for i, g in enumerate(lf.get("gossip", [])):
            blobs.append((f"life.gos[{i}]", str(g.get("says", ""))))
        for i, r in enumerate(d.get("requests", [])):
            blobs.append((f"req[{i}].pitch", str(r.get("pitch", ""))))
            if r.get("ask_player"):
                blobs.append((f"req[{i}].ask", str(r.get("ask_player", ""))))
            for ok, ov in (r.get("outcomes") or {}).items():
                blobs.append((f"req[{i}].{ok}", str(ov)))
        for loc, txt in blobs:
            for s in re.split(r"(?<=[.!?])\s+", txt.strip()):
                ns = _norm(s)
                ts = _toks(s)
                if len(ns) >= 25 and len(ts) >= 4:
                    sents.append((pid, loc, s, ns, ts))

    seen_exact: dict[str, tuple[str, str, str]] = {}
    for pid, loc, s, ns, _ in sents:
        prev = seen_exact.get(ns)
        if prev is not None and prev[0] != pid:
            errors.append(f"duplicate spoken line: {pid}.{loc} matches {prev[0]}.{prev[1]}: '{s}'")
        elif prev is None:
            seen_exact[ns] = (pid, loc, s)

    inv: dict[str, list[int]] = defaultdict(list)
    for idx, (_, _, _, _, ts) in enumerate(sents):
        for w in ts:
            inv[w].append(idx)

    reported: set[tuple[str, str]] = set()
    for i, (aw, al, as_, na, ta) in enumerate(sents):
        if len(ta) < 5:
            continue
        cands: dict[int, int] = defaultdict(int)
        for w in ta:
            for j in inv[w]:
                if j > i:
                    cands[j] += 1
        for j, ov in cands.items():
            bw, bl, bs_, nb, tb = sents[j]
            if aw == bw or na == nb or len(tb) < 5:
                continue
            jacc = ov / len(ta | tb)
            if jacc >= 0.72:
                pair = (f"{aw}.{al}", f"{bw}.{bl}")
                if pair not in reported:
                    reported.add(pair)
                    errors.append(
                        f"near-duplicate spoken line (Jaccard {jacc:.2f}): {aw}.{al} ~ {bw}.{bl}: '{as_}' vs '{bs_}'"
                    )

    common_dir = content_dir / "common"
    common_seen: dict[str, str] = {}
    if common_dir.is_dir():
        for cp in sorted(common_dir.glob("*.json")):
            cd = json.loads(cp.read_text(encoding="utf-8"))
            cid = cd.get("id", cp.stem)
            for oi, o in enumerate(cd.get("opinions", [])):
                ns = _norm(str(o.get("says", "")))
                if not ns:
                    continue
                if ns in common_seen:
                    errors.append(f"duplicate common opinion: {cid}.opinions[{oi}] matches {common_seen[ns]}")
                else:
                    common_seen[ns] = f"{cid}.opinions[{oi}]"

    notes.append(
        f"PASS voice-uniqueness: {len(sents)} spoken sentences across {len(people)} residents "
        f"({with_reqs} with open requests), {len(common_seen)} common opinions, 0 exact/near duplicates."
    )


def _dur_to_minutes(spec: str) -> int:
    m = DUR_RE.match(spec)
    if not m:
        return 0
    val = int(spec[:-1])
    unit = spec[-1]
    if unit == "m":
        return val
    if unit == "h":
        return val * 60
    if unit == "d":
        return val * 1440
    if unit == "w":
        return val * 7 * 1440
    return 0


def _is_awake_slot(entry: dict[str, Any]) -> bool:
    act = str(entry.get("activity", "")).strip().lower()
    return not act.startswith("transit to ") and "sleeping" not in act


def _validate_default_meeting_schedules(
    sid: str,
    sit: dict[str, Any],
    bindings: dict[str, str],
    people: dict[str, dict[str, Any]],
    errors: list[str],
    notes: list[str],
) -> None:
    """Verify every default-cast meeting is scheduled before its deadline and NPC actors are present at fire time."""
    epoch_day = 1  # Tuesday 2260-08-14
    epoch_min = 6 * 60 + 50  # 410
    default_dl_min = _dur_to_minutes(sit.get("default_deadline", "14d")) or 14 * 1440

    def has_overlap(pid: str, place_id: str, horizon_min: int) -> bool:
        pe = people.get(pid)
        if not pe:
            return False
        max_d = min(8, (epoch_min + horizon_min) // 1440 + 2)
        for entry in pe.get("schedule", []):
            if entry.get("place") != place_id or not _is_awake_slot(entry):
                continue
            fm = parse_time(entry["from"])
            tm = parse_time(entry["to"], allow_24=True)
            days = set(entry.get("days", []))
            for d_off in range(max_d):
                if DAYS[(epoch_day + d_off) % 7] not in days:
                    continue
                abs_s = d_off * 1440 + fm - epoch_min
                abs_e = d_off * 1440 + tm - epoch_min
                if abs_e > 0 and abs_s < horizon_min:
                    return True
        return False

    def is_present_at(pid: str, place_id: str, offset_min: int) -> bool:
        pe = people.get(pid)
        if not pe:
            return False
        t = epoch_min + offset_min
        dname = DAYS[(epoch_day + t // 1440) % 7]
        m = t % 1440
        for entry in pe.get("schedule", []):
            if entry.get("place") != place_id or not _is_awake_slot(entry):
                continue
            if dname in entry.get("days", []):
                if parse_time(entry["from"]) <= m < parse_time(entry["to"], allow_24=True):
                    return True
        return False

    npc_deadlines: dict[tuple[str, str], int] = {}
    for act in sit.get("actions", []):
        npc = act.get("npc")
        at_ref = act.get("at", "")
        if not (isinstance(npc, dict) and npc.get("after") and at_ref.startswith("$")):
            continue
        place_id = bindings[at_ref[1:]]
        off_min = _dur_to_minutes(npc["after"])
        for ref in (npc.get("who", ""), act.get("with", "")):
            if ref and ref.startswith("$") and ref != "$player":
                pid = bindings[ref[1:]]
                prev = npc_deadlines.get((pid, place_id))
                if prev is None or off_min < prev:
                    npc_deadlines[(pid, place_id)] = off_min

    checked = 0
    for act in sit.get("actions", []):
        aid = act.get("id", "?")
        at_ref = act.get("at", "")
        if not at_ref.startswith("$"):
            continue
        place_id = bindings[at_ref[1:]]
        npc = act.get("npc")
        if isinstance(npc, dict) and npc.get("after"):
            off_min = _dur_to_minutes(npc["after"])
            for label, ref in (("npc.who", npc.get("who", "")), ("with", act.get("with", ""))):
                if ref and ref.startswith("$") and ref != "$player":
                    pid = bindings[ref[1:]]
                    checked += 1
                    if not is_present_at(pid, place_id, off_min):
                        errors.append(
                            f"situation '{sid}'.action[{aid}]: {label} '{pid}' is not scheduled "
                            f"(awake, non-transit) at '{place_id}' at +{npc['after']}"
                        )
        else:
            with_ref = act.get("with", "")
            if with_ref and with_ref.startswith("$") and with_ref != "$player":
                pid = bindings[with_ref[1:]]
                horizon = min(default_dl_min, npc_deadlines.get((pid, place_id), default_dl_min))
                checked += 1
                if not has_overlap(pid, place_id, horizon):
                    errors.append(
                        f"situation '{sid}'.action[{aid}]: '{pid}' has no awake, non-transit slot "
                        f"at '{place_id}' before +{horizon}m"
                    )
    notes.append(f"PASS meetings [{sid} default]: {checked} meeting check(s) scheduled before deadline.")


def _eval_topic_cond(cond: dict[str, Any], state: dict[str, Any]) -> bool:
    ctype = cond["type"]
    if ctype in ("asked_about", "trust_at_least"):
        return True
    if ctype == "not":
        return not _eval_topic_cond(cond["cond"], state)
    if ctype == "any":
        return any(_eval_topic_cond(c, state) for c in cond["conds"])
    return _eval_cond(cond, state)


def _validate_topic_freshness(
    people: dict[str, dict[str, Any]],
    ships: dict[str, dict[str, Any]],
    facts: dict[str, dict[str, Any]],
    errors: list[str],
    notes: list[str],
    extra_topics_by_person: dict[str, list[dict[str, Any]]] | None = None,
) -> None:
    """Ninth additions: verify people's topics carry `when` guards and do not contradict post-ending / 12w states."""
    unconditional_stale_phrases = (
        "leaves friday",
        "leaving friday",
        "fills her last spot",
        "tied up at berth 14",
        "due tuesday 09:00",
        "nineteen days",
        "closes in ten days",
        "24 august",
        "19 august",
        "28 august",
        "after this run",
        "after the next voyage",
        "in good standing",
        "by friday",
        "in two weeks",
        "next friday's manifest",
        "my open deckhand berth",
        "cargo-hand berth open",
    )

    combined_topics: dict[str, list[dict[str, Any]]] = {}
    for pid, pe in sorted(people.items()):
        tlist = list(pe.get("topics", []))
        if extra_topics_by_person and pid in extra_topics_by_person:
            tlist.extend(extra_topics_by_person[pid])
        combined_topics[pid] = tlist

    for pid, tlist in sorted(combined_topics.items()):
        for tidx, topic in enumerate(tlist):
            when = topic.get("when", [])
            is_uncond = not when or all(isinstance(c, dict) and c.get("type") == "always" for c in when)
            if not is_uncond:
                continue
            low = topic.get("says", "").lower()
            for phrase in unconditional_stale_phrases:
                if phrase in low:
                    errors.append(
                        f"person '{pid}': topics[{tidx}] uses time-bound phrase '{phrase}' without a `when` guard"
                    )

    base_ships = {sid: "berthed" for sid in ships}
    base_hidden = {fid: bool(fa.get("hidden", True)) for fid, fa in facts.items()}
    base_values = {
        ("patient-margin", "seal_repaired"): False,
        ("kestrel-4", "rig_online"): False,
        ("kestrel-4", "disclosed"): False,
        ("kestrel-4", "sale_closed"): False,
        ("civic-registry", "self_disclosed"): False,
        ("civic-registry", "meeting_held"): False,
        ("civic-registry", "audit_filed"): False,
    }

    def mk_state(
        *,
        ship_overrides: dict[str, str] | None = None,
        val_overrides: dict[tuple[str, str], Any] | None = None,
        hidden_overrides: dict[str, bool] | None = None,
    ) -> dict[str, Any]:
        sh = dict(base_ships)
        if ship_overrides:
            sh.update(ship_overrides)
        vs = dict(base_values)
        if val_overrides:
            vs.update(val_overrides)
        hi = dict(base_hidden)
        if hidden_overrides:
            hi.update(hidden_overrides)
        return {
            "money": 212,
            "hidden": hi,
            "knows": {},
            "contracts": {},
            "ships": sh,
            "values": vs,
            "trust": {},
            "balances": {},
        }

    scenarios = [
        ("leaking-cargo-seal/repaired", mk_state(val_overrides={("patient-margin", "seal_repaired"): True}), [
            "after this run", "after the next voyage", "until after this run", "pushed it off until after",
        ]),
        ("leaking-cargo-seal/grounded", mk_state(
            ship_overrides={"patient-margin": "grounded"},
            hidden_overrides={"pm-seal-leaking-vacuum": False},
        ), [
            "leaves friday", "leaving friday", "fills her last spot", "open hand's berth",
            "ready to seal once the crew list closes", "thinking of putting my name down",
            "telling her about friday", "after this run", "after the next voyage",
            "open berth is a general hand",
        ]),
        ("leaking-cargo-seal/12w-lost", mk_state(
            ship_overrides={
                "patient-margin": "lost",
                "veridian-loop": "arrived",
                "cinnabar-express": "departed",
                "salt-ledger": "departed",
                "iron-lantern": "in_transit",
            },
        ), [
            "leaves friday", "leaving friday", "fills her last spot", "tied up at berth 14",
            "open hand's berth", "open berth is a general hand", "after this run",
            "after the next voyage", "only see that money if the ship sails",
            "only collect that 640 tab if she makes it back", "28 august", "24 august",
            "19 august", "my open deckhand berth", "cargo-hand berth open",
            "nineteen days", "due tuesday 09:00", "closes in ten days",
        ]),
        ("leaking-cargo-seal/12w-departed", mk_state(
            ship_overrides={
                "patient-margin": "in_transit",
                "veridian-loop": "in_transit",
                "cinnabar-express": "in_transit",
                "salt-ledger": "in_transit",
            },
        ), [
            "leaves friday", "leaving friday", "fills her last spot", "tied up at berth 14",
            "28 august", "24 august", "19 august", "cargo-hand berth open",
        ]),
        ("drifting-claim-sale/rig-restarted", mk_state(val_overrides={("kestrel-4", "rig_online"): True}), [
            "stopped calling home", "has gone silent", "nineteen days",
        ]),
        ("drifting-claim-sale/disclosed", mk_state(val_overrides={("kestrel-4", "disclosed"): True}), [
            "in good standing", "prospectus sits right there",
        ]),
        ("drifting-claim-sale/12w-sale-closed", mk_state(val_overrides={("kestrel-4", "sale_closed"): True}), [
            "in good standing", "prospectus sits right there", "trying to scrape up a short charter",
            "waiting until closing day", "nineteen days", "until closing day",
        ]),
        ("altered-death-record/voluntary-correction", mk_state(val_overrides={("civic-registry", "self_disclosed"): True}), [
            "closes in ten days",
        ]),
        ("altered-death-record/meeting-held", mk_state(val_overrides={("civic-registry", "meeting_held"): True}), [
            "closes in ten days", "still waiting on her signature", "still needs my signature",
        ]),
        ("altered-death-record/audit-frozen", mk_state(val_overrides={("civic-registry", "audit_filed"): True}), [
            "closes in ten days",
        ]),
    ]

    checked = 0
    for sc_name, state, forbidden in scenarios:
        for pid, tlist in sorted(combined_topics.items()):
            for tidx, topic in enumerate(tlist):
                when = topic.get("when", [])
                if not all(_eval_topic_cond(c, state) for c in when):
                    continue
                checked += 1
                low = topic.get("says", "").lower()
                for phrase in forbidden:
                    if phrase in low:
                        errors.append(
                            f"freshness [{sc_name}] person '{pid}' topics[{tidx}] says stale phrase '{phrase}'"
                        )
    notes.append(f"PASS freshness: {len(scenarios)} post-ending/12w states checked ({checked} topic evaluations).")


def validate_salvage_content(
    content_dir: Path,
    places: dict[str, dict[str, Any]],
    people: dict[str, dict[str, Any]],
    errors: list[str],
    notes: list[str],
) -> None:
    """Validate content/salvage/ (water-market, yard-lots, and distinct authored wrecks)."""
    sdir = content_dir / "salvage"
    if not sdir.is_dir():
        return
    skills = load_dir(content_dir / "skills", errors) if (content_dir / "skills").is_dir() else {}

    wm_path = sdir / "water-market.json"
    if not wm_path.exists():
        errors.append("salvage: missing water-market.json")
    else:
        wm = json.loads(wm_path.read_text(encoding="utf-8"))
        if int(wm.get("base_ice_price", 0)) <= 0 or int(wm.get("base_propellant_price", 0)) <= 0:
            errors.append("salvage/water-market.json: base prices must be positive")
        if not isinstance(wm.get("shifts"), list) or len(wm["shifts"]) < 3:
            errors.append("salvage/water-market.json: must define at least 3 market shifts")

    yl_path = sdir / "yard-lots.json"
    if not yl_path.exists():
        errors.append("salvage: missing yard-lots.json")
    else:
        yl = json.loads(yl_path.read_text(encoding="utf-8"))
        if yl.get("place_id") not in places:
            errors.append(f"salvage/yard-lots.json: unknown place_id {yl.get('place_id')!r}")
        if yl.get("supervisor_id") not in people:
            errors.append(f"salvage/yard-lots.json: unknown supervisor_id {yl.get('supervisor_id')!r}")
        seen_lots: set[str] = set()
        for lot in yl.get("lots") or []:
            lid = str(lot.get("id") or "")
            if not ID_RE.match(lid) or lid in seen_lots:
                errors.append(f"salvage/yard-lots.json: invalid or duplicate lot id {lid!r}")
            seen_lots.add(lid)
            if skills and lot.get("skill_id") not in skills:
                errors.append(f"salvage/yard-lots.json: lot '{lid}' unknown skill_id {lot.get('skill_id')!r}")
            for mode in ("careful", "fast"):
                if not isinstance(lot.get(mode), dict) or int(lot[mode].get("minutes", 0)) <= 0:
                    errors.append(f"salvage/yard-lots.json: lot '{lid}' missing valid '{mode}' block")

    wrecks = load_dir(sdir / "wrecks", errors)
    if len(wrecks) < 3:
        errors.append(f"salvage/wrecks: expected at least 3 authored wrecks, found {len(wrecks)}")
    seen_dockets: set[str] = set()
    for wid, w in sorted(wrecks.items()):
        filing = w.get("official_filing") or {}
        docket = str(filing.get("docket") or "")
        if not docket or docket in seen_dockets:
            errors.append(f"salvage/wrecks/{wid}.json: missing or duplicate official_filing.docket")
        seen_dockets.add(docket)
        st = w.get("sealed_truth") or {}
        if not st.get("real_cause") or not st.get("paper_contradiction"):
            errors.append(f"salvage/wrecks/{wid}.json: sealed_truth must state real_cause and paper_contradiction")
        comps = w.get("compartments") or []
        if len(comps) < 2:
            errors.append(f"salvage/wrecks/{wid}.json: must have at least 2 compartments")
        has_find = False
        has_hazard = False
        for c in comps:
            cid = str(c.get("id") or "")
            if not ID_RE.match(cid):
                errors.append(f"salvage/wrecks/{wid}.json: invalid compartment id {cid!r}")
            if skills and c.get("inspect_skill") not in skills:
                errors.append(f"salvage/wrecks/{wid}.json: compartment '{cid}' unknown inspect_skill {c.get('inspect_skill')!r}")
            if isinstance(c.get("hazard"), dict):
                has_hazard = True
                if not c["hazard"].get("tell"):
                    errors.append(f"salvage/wrecks/{wid}.json: hazard on '{cid}' must have a visible tell")
            hf = c.get("hidden_find")
            if isinstance(hf, dict):
                has_find = True
                if len(hf.get("choices") or []) < 2:
                    errors.append(f"salvage/wrecks/{wid}.json: hidden_find on '{cid}' must offer at least 2 choices")
                for ch in hf.get("choices") or []:
                    for npc_id in (ch.get("trust_deltas") or {}):
                        if npc_id not in people:
                            errors.append(f"salvage/wrecks/{wid}.json: unknown trust_deltas person {npc_id!r}")
        if not has_hazard:
            errors.append(f"salvage/wrecks/{wid}.json: must include at least one telegraphed hazard")
        if not has_find:
            errors.append(f"salvage/wrecks/{wid}.json: must include at least one hidden_find choice")
    notes.append(f"PASS salvage: {len(wrecks)} distinct wrecks, yard lots, and water market validated.")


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
