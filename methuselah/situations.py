"""Data-driven situation engine implementing content/VOCABULARY.md and docs/work-split.md."""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from methuselah.clock import (
    add_duration,
    add_duration_spec,
    deterministic_float,
    deterministic_rng,
    parse_duration_seconds,
    parse_sim_time,
    format_sim_time,
)
from methuselah.events import EventLog, canonical_json
from methuselah.knowledge import get_attribute, person_knows, topic_matches
from methuselah.ledger import account_balance
from methuselah.operations import (
    RefusalError,
    breach_ship_loss_contracts,
    cancel_offered_ship_contracts,
    grant_claim,
    process_person_death,
    refund_hold_account,
    settle_ship_return_contracts,
    sign_contract_now,
    transfer_money,
)
from methuselah.queue import (
    PRIORITY_OUTCOME,
    PRIORITY_PRESSURE,
    cancel_due_event,
    cancel_pending_by_situation,
    schedule_due_event,
)
from methuselah.world import (
    effective_person_location,
    get_meta,
    people_at_place,
    scheduled_location_at,
    shortest_path,
)

_PROSE_VAR_RE = re.compile(r"\$([a-zA-Z0-9_]+)(?:\.(id|name))?")


def register_situation_handlers(event_log: EventLog) -> None:
    """Register pure event projectors for situations."""
    event_log.register("situation_instantiated", _apply_situation_instantiated)
    event_log.register("situation_var_set", _apply_situation_var_set)
    event_log.register("situation_rule_fired", _apply_situation_rule_fired)
    event_log.register("situation_status_changed", _apply_situation_status_changed)
    event_log.register("situation_resolved", _apply_situation_resolved)


def _apply_situation_instantiated(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        """
        INSERT OR REPLACE INTO situations (
            id, template_id, name, kind, status, resolved, resolved_outcome,
            resolved_summary, seed, started_at, bindings_json, vars_json,
            fired_rules_json, template_json
        ) VALUES (?, ?, ?, ?, 'active', 0, NULL, '', ?, ?, ?, ?, '[]', ?)
        """,
        (
            p["situation_id"],
            p["template_id"],
            p["name"],
            p.get("kind", "general"),
            int(p["seed"]),
            event["sim_time"],
            canonical_json(p["bindings"]),
            canonical_json(p.get("vars", {})),
            canonical_json(p["template"]),
        ),
    )
    for fid in p.get("linked_fact_ids", []):
        conn.execute(
            "UPDATE facts SET situation_id = ? WHERE id = ? AND (situation_id IS NULL OR situation_id = '')",
            (p["situation_id"], fid),
        )


def _apply_situation_var_set(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    row = conn.execute("SELECT vars_json FROM situations WHERE id = ?", (p["situation_id"],)).fetchone()
    if row is None:
        return
    data = json.loads(row["vars_json"])
    data[p["name"]] = p["value"]
    conn.execute(
        "UPDATE situations SET vars_json = ? WHERE id = ?",
        (canonical_json(data), p["situation_id"]),
    )


def _apply_situation_rule_fired(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    row = conn.execute(
        "SELECT fired_rules_json FROM situations WHERE id = ?",
        (p["situation_id"],),
    ).fetchone()
    if row is None:
        return
    fired = json.loads(row["fired_rules_json"])
    if p["rule_id"] not in fired:
        fired.append(p["rule_id"])
    conn.execute(
        "UPDATE situations SET fired_rules_json = ? WHERE id = ?",
        (canonical_json(fired), p["situation_id"]),
    )


def _apply_situation_status_changed(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        "UPDATE situations SET status = ? WHERE id = ?",
        (p["status"], p["situation_id"]),
    )


def _apply_situation_resolved(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        """
        UPDATE situations
        SET resolved = 1, resolved_outcome = ?, resolved_summary = ?, status = ?
        WHERE id = ?
        """,
        (
            p["outcome_id"],
            p.get("summary", ""),
            p.get("status", f"resolved:{p['outcome_id']}"),
            p["situation_id"],
        ),
    )


# ---------- Typed variable ($role) binding & rendering ----------

def _matches_person_requires(person_row: sqlite3.Row, req: Any, conn: sqlite3.Connection) -> bool:
    if not req:
        return True
    if person_row["status"] != "alive":
        return False
    skills = set(json.loads(person_row["skills_json"]))
    traits = set(json.loads(person_row["traits_json"]))
    wants = set(json.loads(person_row["wants_json"]))
    tags = set(json.loads(person_row["tags_json"]))

    if isinstance(req, list):
        bag = skills | traits | tags
        return all(str(item) in bag for item in req)

    if "skills" in req:
        needed = req["skills"] if isinstance(req["skills"], list) else [req["skills"]]
        if not set(needed).issubset(skills):
            return False
    if "traits" in req:
        needed = req["traits"] if isinstance(req["traits"], list) else [req["traits"]]
        if not set(needed).issubset(traits):
            return False
    if "tags" in req:
        needed = req["tags"] if isinstance(req["tags"], list) else [req["tags"]]
        if not set(needed).issubset(tags):
            return False
    if "wants" in req:
        needed = req["wants"] if isinstance(req["wants"], list) else [req["wants"]]
        if not all(any(n.lower() in w.lower() for w in wants) for n in needed):
            return False
    if "job_place" in req and req["job_place"]:
        if person_row["job_place_id"] != req["job_place"]:
            return False
    if "job_null" in req:
        is_null = person_row["job_title"] is None or person_row["job_title"] == ""
        if bool(req["job_null"]) != is_null:
            return False
    if "job" in req and req["job"]:
        if str(req["job"]).lower() not in (person_row["job_title"] or "").lower():
            return False
    if "district" in req and req["district"]:
        if person_row["district"] != req["district"]:
            return False
    if "home" in req and req["home"]:
        if person_row["home_place_id"] != req["home"]:
            return False
    if "min_money" in req:
        if account_balance(conn, person_row["id"]) < int(req["min_money"]):
            return False
    if "has_debt" in req:
        has_d = (
            conn.execute(
                "SELECT 1 FROM debts WHERE debtor_account_id = ? AND status = 'open' LIMIT 1",
                (person_row["id"],),
            ).fetchone()
            is not None
        )
        if bool(req["has_debt"]) != has_d:
            return False
    if "max_age" in req and int(person_row["age"]) > int(req["max_age"]):
        return False
    if "min_age" in req and int(person_row["age"]) < int(req["min_age"]):
        return False
    return True


def _matches_place_requires(place_row: sqlite3.Row, req: Any) -> bool:
    if not req:
        return True
    tags = set(json.loads(place_row["tags_json"]))
    if isinstance(req, list):
        hay = (place_row["id"] + " " + place_row["name"] + " " + place_row["district"]).lower()
        return all((str(item) in tags or str(item).lower() in hay) for item in req)
    if "district" in req and place_row["district"] != req["district"]:
        return False
    if "tags" in req:
        needed = req["tags"] if isinstance(req["tags"], list) else [req["tags"]]
        if not set(needed).issubset(tags):
            return False
    return True


def _matches_ship_requires(ship_row: sqlite3.Row, req: Any) -> bool:
    if not req:
        return True
    if isinstance(req, list):
        return all(str(item) in (ship_row["ship_kind"], ship_row["status"]) for item in req)
    if "kind" in req and ship_row["ship_kind"] != req["kind"]:
        return False
    if "status" in req and ship_row["status"] != req["status"]:
        return False
    return True


def _matches_fact_requires(fact_row: sqlite3.Row, req: dict[str, Any]) -> bool:
    if not req:
        return True
    if "hidden" in req and (fact_row["visibility"] == "hidden") != bool(req["hidden"]):
        return False
    if "truth" in req and bool(fact_row["is_true"]) != bool(req["truth"]):
        return False
    return True


def _ship_meta_from_bundle(conn: sqlite3.Connection, ship_id: str) -> dict[str, Any]:
    raw = get_meta(conn, "content_bundle_json")
    if raw:
        try:
            bundle = json.loads(raw)
            for s in bundle.get("ships", []):
                if s.get("id") == ship_id:
                    return s
        except json.JSONDecodeError:
            pass
    return {}


def _resolve_grouped_from(
    conn: sqlite3.Connection,
    from_expr: str,
    bindings: dict[str, dict[str, str]],
) -> str | None:
    """Resolve VOCABULARY.md v4 `from` selectors like `$ship.berth`, `$ship.yard`, `$ship.crew.captain`."""
    if not from_expr.startswith("$"):
        return None
    parts = from_expr[1:].split(".")
    if len(parts) < 2:
        return None
    root_role = parts[0]
    if root_role not in bindings:
        return None
    root_id = bindings[root_role]["id"]
    root_type = bindings[root_role]["type"]
    if root_type == "person":
        prow = conn.execute("SELECT * FROM people WHERE id = ?", (root_id,)).fetchone()
        if prow is None:
            return None
        if parts[1] == "home":
            return prow["home_place_id"]
        if parts[1] == "job_place":
            return prow["job_place_id"]
        return None
    if root_type == "ship":
        ship_row = conn.execute("SELECT * FROM ships WHERE id = ?", (root_id,)).fetchone()
        ship_meta = _ship_meta_from_bundle(conn, root_id)
        if parts[1] == "berth":
            return (ship_row["berth_place_id"] if ship_row else None) or ship_meta.get("berth")
        if parts[1] == "yard":
            return ship_meta.get("yard") or (ship_row["berth_place_id"] if ship_row else None)
        if parts[1] == "crew" and len(parts) == 3:
            want_role = parts[2]
            for entry in ship_meta.get("crew", []):
                if isinstance(entry, dict) and entry.get("role") == want_role:
                    return entry.get("person")
            # Fallback to captain_id column if bundle lacked crew dicts
            if want_role == "captain" and ship_row and ship_row["captain_id"]:
                return ship_row["captain_id"]
            return None
        return ship_meta.get(parts[1])
    return None


def _render_id_template(template_str: str, bindings: dict[str, dict[str, str]]) -> str:
    """Substitute $role with bound entity IDs (never display names) for contract id_template."""
    def _repl(m: re.Match[str]) -> str:
        role = m.group(1)
        if role in bindings:
            return bindings[role]["id"]
        return m.group(0)
    return _PROSE_VAR_RE.sub(_repl, template_str)


def bind_situation_roles(
    conn: sqlite3.Connection,
    template: dict[str, Any],
    *,
    seed: int,
    situation_id: str,
    recast: bool = False,
    defer_fact_writes: bool = False,
) -> dict[str, dict[str, str]]:
    """Bind typed variables (person, place, ship, object, contract, fact) deterministically.

    Follows content/VOCABULARY.md v4:
    - Grouped `from` selectors (`$ship.berth`, `$ship.yard`, `$ship.crew.<role>`) bind directly
      from the bound entity and fail if missing or not matching `requires`.
    - Contract roles expand `id_template` using bound entity IDs.
    - Fact roles with `fact_templates` render recast-specific facts with substituted names.
    - Never falls back to unqualified candidates when `requires` cannot be satisfied.
    """
    role_specs = list(template.get("roles", []))
    for extra_type, key in (("place", "places"), ("ship", "ships"), ("object", "objects"), ("fact", "facts"), ("contract", "contracts")):
        extra = template.get(key)
        if isinstance(extra, list):
            for entry in extra:
                spec = dict(entry)
                spec.setdefault("type", extra_type)
                role_specs.append(spec)
        elif isinstance(extra, dict):
            for rname, rval in extra.items():
                if isinstance(rval, str):
                    role_specs.append({"role": rname, "type": extra_type, "cast": rval, "requires": {}})
                elif isinstance(rval, dict):
                    spec = dict(rval)
                    spec["role"] = rname
                    spec.setdefault("type", extra_type)
                    role_specs.append(spec)

    # Identify grouped roles that depend on a ship role so recast reserves them BEFORE free roles.
    ship_dependents: dict[str, list[dict[str, Any]]] = {}
    for spec in role_specs:
        frm = spec.get("from")
        if isinstance(frm, str) and frm.startswith("$"):
            root = frm[1:].split(".", 1)[0]
            ship_dependents.setdefault(root, []).append(spec)

    # Partition specs by dependency phase:
    # 1. ship -> 2. grouped `from` -> 3. free person -> 4. free place -> 5. object -> 6. contract -> 7. fact
    def _grouped_root_type(spec: dict[str, Any]) -> str:
        frm = str(spec.get("from", ""))
        root = frm[1:].split(".", 1)[0]
        return next((s.get("type", "person") for s in role_specs if s["role"] == root), "ship")

    ship_specs = [s for s in role_specs if s.get("type", "person") == "ship" and not s.get("from")]
    ship_grouped_specs = [s for s in role_specs if s.get("from") and _grouped_root_type(s) == "ship"]
    person_grouped_specs = [s for s in role_specs if s.get("from") and _grouped_root_type(s) == "person"]
    free_person_specs = [s for s in role_specs if s.get("type", "person") == "person" and not s.get("from")]
    free_place_specs = [s for s in role_specs if s.get("type", "person") == "place" and not s.get("from")]
    object_specs = [s for s in role_specs if s.get("type") == "object"]
    contract_specs = [s for s in role_specs if s.get("type") == "contract"]
    fact_specs = [s for s in role_specs if s.get("type") == "fact"]

    all_people = conn.execute(
        "SELECT * FROM people WHERE is_player = 0 AND status = 'alive' ORDER BY id ASC"
    ).fetchall()
    all_places = conn.execute("SELECT * FROM places ORDER BY id ASC").fetchall()
    all_ships = conn.execute("SELECT * FROM ships ORDER BY id ASC").fetchall()

    def _ship_satisfies_dependents(ship_role: str, ship_id: str) -> bool:
        deps = ship_dependents.get(ship_role, [])
        if not deps:
            return True
        tmp_bindings = {ship_role: {"type": "ship", "id": ship_id}}
        seen_people: set[str] = set()
        for dep in deps:
            cand_id = _resolve_grouped_from(conn, dep["from"], tmp_bindings)
            if not cand_id:
                return False
            dtype = dep.get("type", "person")
            dreq = dep.get("requires", {}) or {}
            if dtype == "person":
                if cand_id in seen_people:
                    return False
                prow = next((p for p in all_people if p["id"] == cand_id), None)
                if prow is None or not _matches_person_requires(prow, dreq, conn):
                    return False
                seen_people.add(cand_id)
            elif dtype == "place":
                plrow = next((p for p in all_places if p["id"] == cand_id), None)
                if plrow is None or not _matches_place_requires(plrow, dreq):
                    return False
        return True

    def _solve_distinct(
        specs: list[dict[str, Any]],
        candidates_map: dict[str, list[str]],
        already_used: set[str],
    ) -> dict[str, str] | None:
        """Deterministic MRV backtracking solver guaranteeing distinct assignments."""
        if not specs:
            return {}
        remaining = {s["role"] for s in specs}
        assigned: dict[str, str] = {}
        used = set(already_used)

        def _bt() -> bool:
            if not remaining:
                return True
            # MRV: pick role with fewest currently unused eligible candidates.
            best_role = min(
                sorted(remaining),
                key=lambda rn: sum(1 for c in candidates_map[rn] if c not in used),
            )
            avail = [c for c in candidates_map[best_role] if c not in used]
            if not avail:
                return False
            remaining.remove(best_role)
            for cand in avail:
                assigned[best_role] = cand
                used.add(cand)
                if _bt():
                    return True
                used.remove(cand)
                del assigned[best_role]
            remaining.add(best_role)
            return False

        return assigned if _bt() else None

    def _person_candidates_for(spec: dict[str, Any]) -> list[str]:
        role_name = spec["role"]
        req = spec.get("requires", {}) or {}
        preferred = spec.get("cast") or spec.get("preferred")
        cands = [r["id"] for r in all_people if _matches_person_requires(r, req, conn)]
        if preferred and not recast and preferred in cands:
            return [preferred] + [c for c in cands if c != preferred]
        rng = deterministic_rng(seed, situation_id, "bind", role_name)
        shuffled = list(cands)
        rng.shuffle(shuffled)
        return shuffled

    def _place_candidates_for(spec: dict[str, Any]) -> list[str]:
        role_name = spec["role"]
        req = spec.get("requires", {}) or {}
        preferred = spec.get("cast") or spec.get("preferred")
        cands = [r["id"] for r in all_places if _matches_place_requires(r, req)]
        if preferred and not recast and preferred in cands:
            return [preferred] + [c for c in cands if c != preferred]
        rng = deterministic_rng(seed, situation_id, "bind", role_name)
        shuffled = list(cands)
        rng.shuffle(shuffled)
        return shuffled

    def _ship_candidates_for(spec: dict[str, Any]) -> list[str]:
        role_name = spec["role"]
        req = spec.get("requires", {}) or {}
        preferred = spec.get("cast") or spec.get("preferred")
        cands = [
            r["id"]
            for r in all_ships
            if _matches_ship_requires(r, req) and _ship_satisfies_dependents(role_name, r["id"])
        ]
        if preferred and not recast and preferred in cands:
            return [preferred] + [c for c in cands if c != preferred]
        rng = deterministic_rng(seed, situation_id, "bind", role_name)
        shuffled = list(cands)
        rng.shuffle(shuffled)
        return shuffled

    person_cands = {s["role"]: _person_candidates_for(s) for s in free_person_specs}
    place_cands = {s["role"]: _place_candidates_for(s) for s in free_place_specs}
    ship_cands = {s["role"]: _ship_candidates_for(s) for s in ship_specs}

    # Verify every ship-free role has at least one qualified candidate upfront.
    for s in free_person_specs:
        if not person_cands[s["role"]]:
            raise ValueError(f"No eligible person found for role '{s['role']}' matching {s.get('requires', {})}")
    for s in free_place_specs:
        if not place_cands[s["role"]]:
            raise ValueError(f"No eligible place found for role '{s['role']}' matching {s.get('requires', {})}")
    for s in ship_specs:
        if not ship_cands[s["role"]]:
            raise ValueError(f"No eligible ship found for role '{s['role']}' matching {s.get('requires', {})}")

    # Solve ships -> grouped `from` -> free people -> free places with full backtracking.
    solved_bindings: dict[str, dict[str, str]] | None = None

    def _solve_ships(idx: int, cur_bindings: dict[str, dict[str, str]], used_ships: set[str]) -> bool:
        nonlocal solved_bindings
        if idx >= len(ship_specs):
            # Reserve all grouped `from` roles first so no free role can steal a ship's crew.
            trial = dict(cur_bindings)
            used_people: set[str] = set()
            used_places: set[str] = set()
            for gspec in ship_grouped_specs:
                rn = gspec["role"]
                gtype = gspec.get("type", "person")
                greq = gspec.get("requires", {}) or {}
                cid = _resolve_grouped_from(conn, gspec["from"], trial)
                if not cid:
                    return False
                if gtype == "person":
                    if cid in used_people:
                        return False
                    prow = next((p for p in all_people if p["id"] == cid), None)
                    if prow is None or not _matches_person_requires(prow, greq, conn):
                        return False
                    used_people.add(cid)
                    trial[rn] = {"type": "person", "id": cid}
                elif gtype == "place":
                    plrow = next((p for p in all_places if p["id"] == cid), None)
                    if plrow is None or not _matches_place_requires(plrow, greq):
                        return False
                    used_places.add(cid)
                    trial[rn] = {"type": "place", "id": cid}
            p_sol = _solve_distinct(free_person_specs, person_cands, used_people)
            if p_sol is None:
                return False
            for rn, pid in p_sol.items():
                trial[rn] = {"type": "person", "id": pid}
            # Resolve person-derived grouped places (e.g. $creditor.job_place, $former_hand.home).
            for gspec in person_grouped_specs:
                rn = gspec["role"]
                greq = gspec.get("requires", {}) or {}
                cid = _resolve_grouped_from(conn, gspec["from"], trial)
                if not cid:
                    return False
                plrow = next((p for p in all_places if p["id"] == cid), None)
                if plrow is None or not _matches_place_requires(plrow, greq):
                    return False
                used_places.add(cid)
                trial[rn] = {"type": "place", "id": cid}
            pl_sol = _solve_distinct(free_place_specs, place_cands, used_places)
            if pl_sol is None:
                return False
            for rn, plid in pl_sol.items():
                trial[rn] = {"type": "place", "id": plid}
            solved_bindings = trial
            return True

        sspec = ship_specs[idx]
        srn = sspec["role"]
        for cand_ship in ship_cands[srn]:
            if cand_ship in used_ships:
                continue
            cur_bindings[srn] = {"type": "ship", "id": cand_ship}
            used_ships.add(cand_ship)
            if _solve_ships(idx + 1, cur_bindings, used_ships):
                return True
            used_ships.remove(cand_ship)
            del cur_bindings[srn]
        return False

    if not _solve_ships(0, {}, set()):
        raise ValueError(f"Could not find a valid duplicate-free cast for situation '{situation_id}' (seed={seed})")

    assert solved_bindings is not None
    bindings: dict[str, dict[str, str]] = solved_bindings
    used_by_type: dict[str, set[str]] = {
        "person": {b["id"] for b in bindings.values() if b["type"] == "person"},
        "place": {b["id"] for b in bindings.values() if b["type"] == "place"},
        "ship": {b["id"] for b in bindings.values() if b["type"] == "ship"},
        "object": set(),
        "contract": set(),
        "fact": set(),
    }

    # Objects
    for spec in object_specs:
        role_name = spec["role"]
        preferred = spec.get("cast") or spec.get("preferred")
        obj_id = str(preferred or f"{situation_id}-{role_name}")
        bindings[role_name] = {
            "type": "object",
            "id": obj_id,
            "label": str(spec.get("label") or obj_id),
        }
        used_by_type["object"].add(obj_id)

    # Contracts (id_template expands $role to entity IDs; never leaves literal '$')
    for spec in contract_specs:
        role_name = spec["role"]
        preferred = spec.get("cast") or spec.get("preferred")
        id_tpl = spec.get("id_template")
        if preferred and not recast:
            cid = str(preferred)
        elif id_tpl:
            cid = _render_id_template(str(id_tpl), bindings)
        else:
            cid = str(preferred or f"contract-{situation_id}-{role_name.replace('_', '-')}")
        if "$" in cid:
            raise ValueError(f"Unresolved variable in contract id '{cid}' for role '{role_name}'")
        bindings[role_name] = {"type": "contract", "id": cid}
        used_by_type["contract"].add(cid)

    # Facts (rendered from fact_templates on recast; plus source claims so told_by works!)
    fact_templates = template.get("fact_templates") or {}
    rendered_facts_meta: list[dict[str, Any]] = []
    rendered_fact_claims: list[dict[str, Any]] = []
    default_person_cast = {
        s["role"]: (s.get("cast") or s.get("preferred"))
        for s in role_specs
        if s.get("type", "person") == "person" and (s.get("cast") or s.get("preferred"))
    }
    action_speakers_by_fact: dict[str, set[str]] = {}
    for act in template.get("actions", []):
        for eff in act.get("effects", []):
            if _verb(eff) in ("learn_fact", "fact_learned"):
                fref = str(eff.get("fact", ""))
                sref = str(eff.get("source", ""))
                if fref.startswith("$") and sref.startswith("told_by:$"):
                    action_speakers_by_fact.setdefault(fref[1:], set()).add(sref.split(":$", 1)[1])

    for spec in fact_specs:
        role_name = spec["role"]
        preferred = spec.get("cast") or spec.get("preferred")
        req = spec.get("requires", {}) or {}
        rng = deterministic_rng(seed, situation_id, "bind", role_name)
        if preferred and not recast:
            match = conn.execute("SELECT id FROM facts WHERE id = ?", (preferred,)).fetchone()
            if match:
                bindings[role_name] = {"type": "fact", "id": match["id"]}
                used_by_type["fact"].add(match["id"])
                continue
        if role_name in fact_templates:
            ft = fact_templates[role_name]
            anchor = next((b["id"] for b in bindings.values() if b["type"] in ("ship", "person")), f"s{seed}")
            new_fid = f"{situation_id}-{anchor}-{role_name.replace('_', '-')}"
            stmt = render_prose(ft["statement"], bindings, conn)
            about = [resolve_ref(a, bindings) for a in ft.get("about", [])]
            fmeta = {
                "fact_id": new_fid,
                "summary": stmt,
                "is_true": bool(ft.get("truth", True)),
                "hidden": bool(ft.get("hidden", True)),
                "about": about,
                "situation_id": situation_id,
            }
            rendered_facts_meta.append(fmeta)
            if not defer_fact_writes:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO facts (
                        id, category, visibility, subject_id, situation_id, about_json, summary,
                        is_true, details_json, created_event_seq, updated_event_seq
                    ) VALUES (?, 'situation', ?, ?, ?, ?, ?, ?, '{}', 0, 0)
                    """,
                    (
                        new_fid,
                        "hidden" if fmeta["hidden"] else "public",
                        about[0] if about else None,
                        situation_id,
                        canonical_json(about),
                        stmt,
                        1 if fmeta["is_true"] else 0,
                    ),
                )
            # Grant matching source claims on the rendered fact so speakers in recasts actually know it.
            granted_roles: set[str] = set()
            if preferred:
                for pr_role, def_pid in sorted(default_person_cast.items()):
                    if pr_role not in bindings:
                        continue
                    old_claim = conn.execute(
                        "SELECT source_type, source_detail, belief_bool, keep_source_private, willing_when_json "
                        "FROM knowledge_claims WHERE person_id = ? AND fact_id = ? ORDER BY id ASC LIMIT 1",
                        (def_pid, preferred),
                    ).fetchone()
                    if old_claim is not None and old_claim["source_type"] != "told_by":
                        src = old_claim["source_type"]
                        if old_claim["source_detail"]:
                            src = f"{src}:{old_claim['source_detail']}"
                        rendered_fact_claims.append({
                            "person_id": bindings[pr_role]["id"],
                            "fact_id": new_fid,
                            "source_type": old_claim["source_type"],
                            "belief": bool(old_claim["belief_bool"]) if old_claim["belief_bool"] is not None else fmeta["is_true"],
                            "keep_source_private": bool(old_claim["keep_source_private"]),
                            "willing_when": json.loads(old_claim["willing_when_json"]) if old_claim["willing_when_json"] else None,
                        })
                        granted_roles.add(pr_role)
            for sp_role in sorted(action_speakers_by_fact.get(role_name, set())):
                if sp_role in granted_roles or sp_role not in bindings:
                    continue
                rendered_fact_claims.append({
                    "person_id": bindings[sp_role]["id"],
                    "fact_id": new_fid,
                    "source_type": "witnessed",
                    "belief": fmeta["is_true"],
                    "keep_source_private": True,
                })
                granted_roles.add(sp_role)
            bindings[role_name] = {"type": "fact", "id": new_fid}
            used_by_type["fact"].add(new_fid)
            continue
        if preferred:
            match = conn.execute("SELECT id FROM facts WHERE id = ?", (preferred,)).fetchone()
            if match:
                bindings[role_name] = {"type": "fact", "id": match["id"]}
                used_by_type["fact"].add(match["id"])
                continue
        rows = conn.execute("SELECT * FROM facts ORDER BY id ASC").fetchall()
        pool = [r for r in rows if r["id"] not in used_by_type["fact"] and _matches_fact_requires(r, req)]
        if not pool:
            raise ValueError(f"No eligible fact found for role '{role_name}' matching {req}")
        chosen = rng.choice(pool)
        bindings[role_name] = {"type": "fact", "id": chosen["id"]}
        used_by_type["fact"].add(chosen["id"])

    if defer_fact_writes:
        bindings["_rendered_facts"] = rendered_facts_meta  # type: ignore[assignment]
        bindings["_rendered_fact_claims"] = rendered_fact_claims  # type: ignore[assignment]
    return bindings


def resolve_ref(
    value: Any,
    bindings: dict[str, dict[str, str]],
    player_id: str | None = None,
) -> Any:
    """Resolve '$role', '{role}', '$player', or embedded '$role' inside structured prefixes like 'told_by:$former_hand'."""
    if not isinstance(value, str):
        return value
    if value in ("$player", "{player}", "player") and player_id:
        return player_id
    if value.startswith("$"):
        key = value[1:]
        if key.endswith(".id"):
            key = key[:-3]
        if key in bindings:
            return bindings[key]["id"]
    if value.startswith("{") and value.endswith("}"):
        key = value[1:-1]
        if key in bindings:
            return bindings[key]["id"]
    if ":" in value and "$" in value:
        parts = value.split(":")
        resolved_parts = [resolve_ref(part, bindings, player_id) for part in parts]
        return ":".join(str(p) for p in resolved_parts)
    if value in bindings:
        return bindings[value]["id"]
    return value


def _display_name_for_binding(conn: sqlite3.Connection, b: dict[str, str]) -> str:
    btype = b["type"]
    bid = b["id"]
    if btype == "person":
        row = conn.execute("SELECT name FROM people WHERE id = ?", (bid,)).fetchone()
        return row["name"] if row else bid
    if btype == "place":
        row = conn.execute("SELECT name FROM places WHERE id = ?", (bid,)).fetchone()
        return row["name"] if row else bid
    if btype == "ship":
        row = conn.execute("SELECT name FROM ships WHERE id = ?", (bid,)).fetchone()
        return row["name"] if row else bid
    if btype == "object":
        return b.get("label") or bid
    return bid


def render_prose(
    text: str,
    bindings: dict[str, dict[str, str]],
    conn: sqlite3.Connection,
    player_id: str | None = None,
) -> str:
    """Substitute $role, $role.name, $role.id, and $player inside prose text."""
    def _repl(match: re.Match[str]) -> str:
        role = match.group(1)
        attr = match.group(2)
        if role == "player" and player_id:
            if attr == "id":
                return player_id
            row = conn.execute("SELECT name FROM people WHERE id = ?", (player_id,)).fetchone()
            return row["name"] if row else player_id
        if role not in bindings:
            return match.group(0)
        b = bindings[role]
        if attr == "id":
            return b["id"]
        return _display_name_for_binding(conn, b)

    return _PROSE_VAR_RE.sub(_repl, text)


# ---------- Instantiation ----------

def instantiate_situation(
    conn: sqlite3.Connection,
    event_log: EventLog,
    template: dict[str, Any],
    *,
    sim_time: str,
    seed: int,
    recast: bool = False,
) -> dict[str, Any]:
    """Instantiate a situation template into live world state and schedule its pressures & NPC actions."""
    situation_id = template["id"]
    player_id = get_meta(conn, "player_id", "kash") or "kash"
    bindings = bind_situation_roles(
        conn, template, seed=seed, situation_id=situation_id, recast=recast, defer_fact_writes=True
    )
    rendered_facts_meta = bindings.pop("_rendered_facts", [])  # type: ignore[arg-type]
    rendered_fact_claims = bindings.pop("_rendered_fact_claims", [])  # type: ignore[arg-type]
    initial_vars = dict(template.get("variables", {}))

    # Record any rendered recast facts through the event log BEFORE situation_instantiated links them
    for fmeta in rendered_facts_meta:
        event_log.append(
            sim_time=sim_time,
            event_type="fact_recorded",
            actor_id="system",
            visibility="system" if fmeta["hidden"] else "public",
            payload=fmeta,
        )

    # Seed knowledge claims for recast speakers so told_by actions and talk/why work seamlessly.
    for cmeta in rendered_fact_claims:
        grant_claim(
            conn,
            event_log,
            sim_time=sim_time,
            person_id=cmeta["person_id"],
            fact_id=cmeta["fact_id"],
            source_type=cmeta["source_type"],
            belief=cmeta["belief"],
            keep_source_private=cmeta.get("keep_source_private", False),
            willing_when=cmeta.get("willing_when"),
        )

    linked_fact_ids: list[str] = []
    for hf in template.get("hidden_facts", []):
        if isinstance(hf, str):
            fid = resolve_ref(hf, bindings, player_id)
            if conn.execute("SELECT 1 FROM facts WHERE id = ?", (fid,)).fetchone() is not None:
                linked_fact_ids.append(fid)

    event_log.append(
        sim_time=sim_time,
        event_type="situation_instantiated",
        actor_id="system",
        visibility="system",
        payload={
            "situation_id": situation_id,
            "template_id": template["id"],
            "name": render_prose(template.get("name", template["id"]), bindings, conn, player_id),
            "kind": template.get("kind", "general"),
            "seed": seed,
            "bindings": bindings,
            "vars": initial_vars,
            "linked_fact_ids": linked_fact_ids,
            "template": template,
        },
    )

    # Seed initial tracked values (`initial_values` from VOCABULARY.md)
    for iv in template.get("initial_values", []):
        subj = resolve_ref(iv["subject"], bindings, player_id)
        event_log.append(
            sim_time=sim_time,
            event_type="attribute_set",
            actor_id="system",
            visibility="system",
            payload={"subject_id": subj, "key": iv["key"], "value": iv["value"]},
        )

    # Ensure inline hidden facts exist
    for hf in template.get("hidden_facts", []):
        if isinstance(hf, dict):
            fid = hf["id"]
            if conn.execute("SELECT 1 FROM facts WHERE id = ?", (fid,)).fetchone() is None:
                event_log.append(
                    sim_time=sim_time,
                    event_type="fact_recorded",
                    actor_id="system",
                    visibility="system",
                    payload={
                        "fact_id": fid,
                        "summary": render_prose(hf.get("statement", hf.get("summary", fid)), bindings, conn, player_id),
                        "is_true": bool(hf.get("truth", True)),
                        "hidden": bool(hf.get("hidden", True)),
                        "about": [resolve_ref(a, bindings, player_id) for a in hf.get("about", [])],
                        "situation_id": situation_id,
                        "details": hf.get("details", {}),
                    },
                )

    # Materialize initial traces and schedule timed traces (ignore symbolic event labels like 'departed'/'resolved'/'lost')
    for idx, trace in enumerate(template.get("traces", [])):
        when = trace.get("when", "start")
        if when in ("start", "initial", "0m", "0s", None):
            _emit_trace(
                conn,
                event_log,
                sim_time=sim_time,
                situation_id=situation_id,
                bindings=bindings,
                trace=trace,
                suffix=f"init-{idx:04d}",
                player_id=player_id,
            )
        elif isinstance(when, str):
            try:
                due_time = add_duration_spec(sim_time, when)
            except ValueError:
                continue
            schedule_due_event(
                event_log,
                sim_time=sim_time,
                due_id=f"sit:{situation_id}:trace:{idx:04d}",
                due_time=due_time,
                priority=PRIORITY_PRESSURE,
                kind="situation_trace",
                payload={"situation_id": situation_id, "trace_index": idx},
                situation_id=situation_id,
            )

    # Schedule pressures on the single ordered due-event queue
    for idx, pressure in enumerate(template.get("pressures", [])):
        after = pressure.get("after")
        if after is None:
            continue
        due_time = add_duration_spec(sim_time, after)
        p_id = pressure.get("id", f"p{idx}")
        schedule_due_event(
            event_log,
            sim_time=sim_time,
            due_id=f"sit:{situation_id}:pressure:{idx}:{p_id}",
            due_time=due_time,
            priority=PRIORITY_PRESSURE,
            kind="situation_pressure",
            payload={"situation_id": situation_id, "pressure_index": idx},
            needs_player_decision=bool(pressure.get("needs_player_decision", False)),
            decision_reason=render_prose(pressure["decision_reason"], bindings, conn, player_id)
            if pressure.get("decision_reason")
            else None,
            situation_id=situation_id,
        )

    # Schedule NPC actions (`actions[].npc: {who, if, after}`)
    for idx, act in enumerate(template.get("actions", [])):
        npc_cfg = act.get("npc")
        if not isinstance(npc_cfg, dict) or not npc_cfg.get("after"):
            continue
        due_time = add_duration_spec(sim_time, npc_cfg["after"])
        act_id = act.get("id", f"act{idx}")
        schedule_due_event(
            event_log,
            sim_time=sim_time,
            due_id=f"sit:{situation_id}:npc_action:{idx}:{act_id}",
            due_time=due_time,
            priority=PRIORITY_PRESSURE,
            kind="situation_npc_action",
            payload={"situation_id": situation_id, "action_index": idx},
            situation_id=situation_id,
        )

    # Part F: validate casting playability and schedule visits for any meetings missing routine slots.
    ensure_meeting_schedules(
        conn,
        event_log,
        template,
        bindings,
        sim_time=sim_time,
        situation_id=situation_id,
        player_id=player_id,
    )

    # Schedule default deadline (`default_deadline`, `default_after`, `deadline`, or inferred from default_outcomes)
    default_after = (
        template.get("default_deadline")
        or template.get("default_after")
        or template.get("deadline")
    )
    if not default_after and template.get("default_outcomes"):
        # Infer from effect `after` durations inside default_outcomes (e.g., "12w" in fixture)
        for out in template.get("default_outcomes", []):
            for eff in out.get("effects", []):
                if eff.get("after"):
                    default_after = eff["after"]
                    break
            if default_after:
                break
    if default_after:
        schedule_due_event(
            event_log,
            sim_time=sim_time,
            due_id=f"sit:{situation_id}:default",
            due_time=add_duration_spec(sim_time, default_after),
            priority=PRIORITY_OUTCOME,
            kind="situation_default",
            payload={"situation_id": situation_id},
            situation_id=situation_id,
        )

    return dict(conn.execute("SELECT * FROM situations WHERE id = ?", (situation_id,)).fetchone())


# ---------- Condition (`if`, `willing_when`) evaluation ----------

def _verb(spec: dict[str, Any]) -> str:
    raw = spec.get("type") or spec.get("op") or spec.get("verb") or spec.get("action") or ""
    return str(raw).strip().lower().replace("-", "_")


def _compare_op(actual: Any, op_str: str, expected: Any) -> bool:
    if op_str in ("==", "eq"):
        return actual == expected
    if op_str in ("!=", "ne"):
        return actual != expected
    if actual is None:
        return False
    if op_str in ("<", "lt"):
        return actual < expected
    if op_str in ("<=", "lte"):
        return actual <= expected
    if op_str in (">", "gt"):
        return actual > expected
    if op_str in (">=", "gte"):
        return actual >= expected
    raise ValueError(f"Unsupported comparison op: {op_str!r}")


def _compare_dict_ops(actual: Any, spec: dict[str, Any]) -> bool:
    if "op" in spec and "value" in spec:
        return _compare_op(actual, str(spec["op"]), spec["value"])
    for key, op_str in (("eq", "=="), ("ne", "!="), ("lt", "<"), ("lte", "<="), ("gt", ">"), ("gte", ">=")):
        if key in spec:
            if not _compare_op(actual, op_str, spec[key]):
                return False
    return True


def evaluate_condition(
    conn: sqlite3.Connection,
    cond: dict[str, Any],
    *,
    bindings: dict[str, dict[str, str]] | None = None,
    sit_row: sqlite3.Row | dict[str, Any] | None = None,
    player_id: str = "kash",
    asked_topic: str | None = None,
) -> bool:
    """Evaluate one condition object from content/VOCABULARY.md or fixture syntax."""
    bindings = bindings or {}
    ctype = _verb(cond)

    if ctype == "always":
        return True

    if ctype == "not":
        inner = cond.get("cond") or cond.get("condition") or cond.get("if")
        return not evaluate_condition(
            conn, inner, bindings=bindings, sit_row=sit_row, player_id=player_id, asked_topic=asked_topic
        )

    if ctype == "any":
        subs = cond.get("conds") or cond.get("conditions") or []
        return any(
            evaluate_condition(
                conn, sub, bindings=bindings, sit_row=sit_row, player_id=player_id, asked_topic=asked_topic
            )
            for sub in subs
        )

    if ctype == "all":
        subs = cond.get("conds") or cond.get("conditions") or []
        return all(
            evaluate_condition(
                conn, sub, bindings=bindings, sit_row=sit_row, player_id=player_id, asked_topic=asked_topic
            )
            for sub in subs
        )

    if ctype == "asked_about":
        return topic_matches(str(cond.get("topic", "")), asked_topic)

    if ctype == "trust_at_least":
        person = resolve_ref(cond["person"], bindings, player_id)
        other = resolve_ref(cond["other"], bindings, player_id)
        rel = conn.execute(
            "SELECT trust FROM relationships WHERE person_id = ? AND target_id = ?",
            (person, other),
        ).fetchone()
        trust = int(rel["trust"]) if rel else 0
        return trust >= int(cond.get("min", 0))

    if ctype in ("fact_visible", "fact_is", "fact_set", "fact_true"):
        fid = resolve_ref(cond["fact"], bindings, player_id)
        row = conn.execute("SELECT is_true, visibility FROM facts WHERE id = ?", (fid,)).fetchone()
        if row is None:
            return False
        if "hidden" in cond and (row["visibility"] == "hidden") != bool(cond["hidden"]):
            return False
        if "truth" in cond and bool(row["is_true"]) != bool(cond["truth"]):
            return False
        return True

    if ctype in ("person_knows", "fact_learned", "knows"):
        pid = resolve_ref(cond["person"], bindings, player_id)
        fid = resolve_ref(cond["fact"], bindings, player_id)
        return person_knows(conn, pid, fid)

    if ctype in ("value_compare", "physical_value", "value_eq"):
        subj = resolve_ref(cond.get("subject") or cond.get("target") or cond.get("fact"), bindings, player_id)
        key = cond.get("key") or cond.get("field")
        actual = get_attribute(conn, subj, key)
        if actual is None and sit_row is not None:
            vars_dict = json.loads(sit_row["vars_json"])
            actual = vars_dict.get(key)
        if ctype == "value_eq":
            want = cond["value"]
            if actual is None and want is False:
                return True
            return actual == want
        if actual is None and cond.get("op") in ("==", "eq") and cond.get("value") is False:
            return True
        return _compare_dict_ops(actual, cond)

    if ctype == "contract_not_signed":
        cid = resolve_ref(cond["contract"], bindings, player_id)
        row = conn.execute("SELECT status FROM contracts WHERE id = ?", (cid,)).fetchone()
        return row is None or row["status"] not in ("signed", "active", "fulfilled")

    if ctype == "ship_in_dock":
        sid = resolve_ref(cond["ship"], bindings, player_id)
        row = conn.execute("SELECT status FROM ships WHERE id = ?", (sid,)).fetchone()
        return row is not None and row["status"] in ("berthed", "docked")

    if ctype in ("contract_status", "contract_state", "contract_signed", "contract_active"):
        status_want = cond.get("status") or cond.get("state")
        if ctype == "contract_signed" and not status_want:
            status_want = "signed"
        elif ctype == "contract_active" and not status_want:
            status_want = "active"
        statuses = status_want if isinstance(status_want, list) else ([status_want] if status_want else None)
        if ctype == "contract_state" and statuses == ["signed"]:
            statuses = ["signed", "active"]
        cid = resolve_ref(cond.get("contract") or cond.get("contract_id"), bindings, player_id)
        ctype_filter = cond.get("contract_type")
        subject = resolve_ref(cond.get("subject"), bindings, player_id)
        min_amt = cond.get("min_amount")

        rows = conn.execute("SELECT * FROM contracts").fetchall()
        for r in rows:
            if cid and r["id"] != cid:
                continue
            if ctype_filter and r["contract_type"] != ctype_filter:
                continue
            if subject and r["subject_id"] != subject and r["contingent_on_ship_id"] != subject:
                continue
            if statuses and r["status"] not in statuses:
                continue
            if min_amt is not None and int(r["amount"]) < int(min_amt):
                continue
            return True
        return False

    if ctype in ("balance", "money_at_least"):
        acc = resolve_ref(cond.get("person") or cond.get("account"), bindings, player_id)
        bal = account_balance(conn, acc)
        if "amount" in cond and "gte" not in cond and "op" not in cond:
            return bal >= int(cond["amount"])
        return _compare_dict_ops(bal, cond)

    if ctype == "debt_status":
        did = resolve_ref(cond["debt"], bindings, player_id)
        row = conn.execute("SELECT status FROM debts WHERE id = ?", (did,)).fetchone()
        return row is not None and row["status"] == cond["status"]

    if ctype in ("person_at", "person_location"):
        pid = resolve_ref(cond["person"], bindings, player_id)
        place = resolve_ref(cond["place"], bindings, player_id)
        row = conn.execute("SELECT * FROM people WHERE id = ?", (pid,)).fetchone()
        if row is None:
            return False
        loc, _ = effective_person_location(conn, row)
        return loc == place

    if ctype in ("person_status", "person_alive"):
        pid = resolve_ref(cond["person"], bindings, player_id)
        want = cond.get("status", "alive")
        row = conn.execute("SELECT status FROM people WHERE id = ?", (pid,)).fetchone()
        return row is not None and row["status"] == want

    if ctype == "person_job":
        pid = resolve_ref(cond["person"], bindings, player_id)
        row = conn.execute("SELECT job_title, ship_id FROM people WHERE id = ?", (pid,)).fetchone()
        if row is None:
            return False
        if "job" in cond and str(cond["job"]).lower() not in (row["job_title"] or "").lower():
            return False
        if "ship" in cond and row["ship_id"] != resolve_ref(cond["ship"], bindings, player_id):
            return False
        return True

    if ctype == "ship_status":
        sid = resolve_ref(cond["ship"], bindings, player_id)
        row = conn.execute("SELECT status, condition FROM ships WHERE id = ?", (sid,)).fetchone()
        if row is None:
            return False
        want = cond["status"]
        statuses = want if isinstance(want, list) else [want]
        # Treat equivalent status aliases gracefully
        alias_groups = [
            {"berthed", "docked"},
            {"departed", "in_transit", "underway"},
            {"arrived", "returned"},
        ]
        matched = row["status"] in statuses
        if not matched:
            for grp in alias_groups:
                if row["status"] in grp and any(s in grp for s in statuses):
                    matched = True
                    break
        if not matched:
            return False
        if "condition" in cond and row["condition"] != cond["condition"]:
            return False
        return True

    if ctype == "ship_crew_full":
        sid = resolve_ref(cond["ship"], bindings, player_id)
        row = conn.execute("SELECT required_crew, crew_ids_json FROM ships WHERE id = ?", (sid,)).fetchone()
        if row is None:
            return False
        crew = json.loads(row["crew_ids_json"])
        return len(crew) >= int(row["required_crew"])

    if ctype == "ship_crew_count":
        sid = resolve_ref(cond["ship"], bindings, player_id)
        row = conn.execute("SELECT crew_ids_json FROM ships WHERE id = ?", (sid,)).fetchone()
        if row is None:
            return False
        return _compare_dict_ops(len(json.loads(row["crew_ids_json"])), cond)

    if ctype == "ship_has_crew":
        sid = resolve_ref(cond["ship"], bindings, player_id)
        pid = resolve_ref(cond["person"], bindings, player_id)
        row = conn.execute("SELECT crew_ids_json FROM ships WHERE id = ?", (sid,)).fetchone()
        if row is None:
            return False
        return pid in json.loads(row["crew_ids_json"])

    if ctype == "situation_status":
        return sit_row is not None and sit_row["status"] == cond["status"]

    if ctype == "trace_exists":
        target = resolve_ref(cond.get("trace") or cond.get("fact"), bindings, player_id)
        row = conn.execute(
            "SELECT 1 FROM traces WHERE id = ? OR reveals_fact_id = ? LIMIT 1",
            (target, target),
        ).fetchone()
        return row is not None

    raise ValueError(f"Unsupported condition type: {ctype!r}")


def evaluate_all_conditions(
    conn: sqlite3.Connection,
    conditions: list[dict[str, Any]],
    *,
    bindings: dict[str, dict[str, str]] | None = None,
    sit_row: sqlite3.Row | dict[str, Any] | None = None,
    player_id: str = "kash",
    asked_topic: str | None = None,
) -> bool:
    return all(
        evaluate_condition(
            conn,
            c,
            bindings=bindings,
            sit_row=sit_row,
            player_id=player_id,
            asked_topic=asked_topic,
        )
        for c in conditions
    )


def evaluate_willing_when_conditions(
    willing_when: Any,
    *,
    conn: sqlite3.Connection,
    npc_id: str,
    player_id: str,
    asked_topic: str | None = None,
) -> bool:
    """Evaluate willing_when supporting VOCABULARY.md condition lists as well as simple strings."""
    if willing_when is None or willing_when is True:
        return True
    if willing_when is False:
        return False
    if isinstance(willing_when, list):
        return evaluate_all_conditions(
            conn,
            willing_when,
            bindings={},
            sit_row=None,
            player_id=player_id,
            asked_topic=asked_topic,
        )
    if isinstance(willing_when, dict):
        if "type" in willing_when or "op" in willing_when:
            return evaluate_condition(
                conn, willing_when, bindings={}, sit_row=None, player_id=player_id, asked_topic=asked_topic
            )
        # Legacy shorthand dict support
        rel = conn.execute(
            "SELECT trust FROM relationships WHERE person_id = ? AND target_id = ?",
            (npc_id, player_id),
        ).fetchone()
        trust = int(rel["trust"]) if rel else 0
        if "min_trust" in willing_when and trust < int(willing_when["min_trust"]):
            return False
        if "topic" in willing_when and not topic_matches(str(willing_when["topic"]), asked_topic):
            return False
        return True

    text = str(willing_when).strip().lower()
    rel = conn.execute(
        "SELECT trust FROM relationships WHERE person_id = ? AND target_id = ?",
        (npc_id, player_id),
    ).fetchone()
    trust = int(rel["trust"]) if rel else 0
    if text in ("always", "public", "yes", "true"):
        return True
    if text in ("never", "secret", "no", "false"):
        return False
    if text in ("asked", "if asked", "when asked"):
        return bool(asked_topic)
    if text in ("trusted", "likes", "liked"):
        return trust >= 1
    if text.startswith("topic:"):
        keywords = [kw.strip() for kw in text[6:].split(",") if kw.strip()]
        return any(topic_matches(kw, asked_topic) for kw in keywords)
    if "never" in text:
        return False
    if "ask" in text:
        return bool(asked_topic)
    return True


# ---------- Effect execution ----------

def _cancel_pending_ship_returns(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    ship_id: str,
) -> None:
    """Cancel pending voyage_outcome or scheduled_effects that would arrive/repay a lost ship."""
    rows = conn.execute(
        "SELECT id, kind, payload_json FROM due_events WHERE status = 'pending' AND kind IN ('voyage_outcome', 'scheduled_effects')"
    ).fetchall()
    for row in rows:
        try:
            payload = json.loads(row["payload_json"])
        except json.JSONDecodeError:
            continue
        if row["kind"] == "voyage_outcome":
            if payload.get("ship_id") == ship_id:
                event_log.append(
                    sim_time=sim_time,
                    event_type="due_event_cancelled",
                    actor_id="system",
                    visibility="system",
                    payload={"due_id": row["id"], "reason": "ship_lost"},
                )
        else:
            bindings = payload.get("bindings") or {}
            should_cancel = False
            for eff in payload.get("effects", []):
                if eff.get("type") in ("ship_status", "ship_arrives", "arrive_ship"):
                    target_ship = resolve_ref(eff.get("ship"), bindings)
                    if target_ship == ship_id and eff.get("status", "arrived") == "arrived":
                        should_cancel = True
                        break
            if should_cancel:
                event_log.append(
                    sim_time=sim_time,
                    event_type="due_event_cancelled",
                    actor_id="system",
                    visibility="system",
                    payload={"due_id": row["id"], "reason": "ship_lost"},
                )


def _kill_aboard_player_if_any(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    ship_id: str,
) -> None:
    """If an alive player is aboard a lost ship (via ship_id or crew list), kill them and settle their estate."""
    ship_row = conn.execute("SELECT name, crew_ids_json FROM ships WHERE id = ?", (ship_id,)).fetchone()
    ship_name = ship_row["name"] if ship_row else ship_id
    crew = set(json.loads(ship_row["crew_ids_json"])) if ship_row else set()
    players = conn.execute("SELECT id, ship_id FROM people WHERE is_player = 1 AND status = 'alive'").fetchall()
    for p in players:
        if p["ship_id"] == ship_id or p["id"] in crew:
            process_person_death(
                conn,
                event_log,
                sim_time=sim_time,
                person_id=p["id"],
                cause=f"lost aboard {ship_name}",
                official_cause=f"lost aboard {ship_name}",
            )


def _emit_trace(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    situation_id: str | None,
    bindings: dict[str, dict[str, str]],
    trace: dict[str, Any],
    suffix: str,
    player_id: str = "kash",
) -> None:
    target = resolve_ref(trace.get("where") or trace.get("where_or_who"), bindings, player_id)
    place_id = None
    person_id = None
    if target:
        if conn.execute("SELECT 1 FROM places WHERE id = ?", (target,)).fetchone():
            place_id = target
        elif conn.execute("SELECT 1 FROM people WHERE id = ?", (target,)).fetchone():
            person_id = target
        else:
            place_id = target
    fact_id = resolve_ref(trace.get("fact") or trace.get("reveals_fact_id"), bindings, player_id)
    title = render_prose(trace.get("title", "Notice"), bindings, conn, player_id)
    summary = render_prose(trace.get("text") or trace.get("summary") or title, bindings, conn, player_id)
    trace_id = trace.get("id") or f"trace-{situation_id or 'world'}-{suffix}"
    event_log.append(
        sim_time=sim_time,
        event_type="trace_added",
        actor_id="system",
        location_id=place_id,
        visibility=trace.get("visibility", "public"),
        payload={
            "trace_id": trace_id,
            "situation_id": situation_id,
            "place_id": place_id,
            "person_id": person_id,
            "channel": trace.get("channel") or trace.get("kind") or "notice",
            "visibility": trace.get("visibility", "public"),
            "title": title,
            "summary": summary,
            "reveals_fact_id": fact_id,
            "min_trust": int(trace.get("min_trust", 0)),
        },
    )


def execute_effect(
    conn: sqlite3.Connection,
    event_log: EventLog,
    effect: dict[str, Any],
    *,
    sim_time: str,
    situation_id: str | None,
    bindings: dict[str, dict[str, str]],
    player_id: str,
    origin: str = "world",
    effect_ordinal: int = 0,
    improvised: bool = False,
) -> None:
    """Execute one vocabulary effect through the append-only event log."""
    etype = _verb(effect)

    if etype in ("money_transfer", "transfer_money", "pay"):
        from_acc = resolve_ref(effect["from"], bindings, player_id)
        to_acc = resolve_ref(effect["to"], bindings, player_id)
        amt = int(effect["amount"])
        memo = render_prose(effect.get("memo") or effect.get("reason") or "Transfer", bindings, conn, player_id)
        allow_debt = bool(effect.get("allow_debt", effect.get("allow_default", False)))
        transfer_money(
            conn,
            event_log,
            sim_time=sim_time,
            from_account=from_acc,
            to_account=to_acc,
            amount=amt,
            description=memo,
            entry_type="situation_transfer",
            actor_id=from_acc,
            allow_default=allow_debt,
        )
        return

    if etype == "contract_set":
        cid = resolve_ref(effect["contract"], bindings, player_id)
        status = str(effect["status"])

        # If cancelling a contract that still has funds in its hold account, refund depositors automatically.
        if status == "cancelled":
            refund_hold_account(
                conn,
                event_log,
                sim_time=sim_time,
                hold_account_id=f"hold:{cid}",
                actor_id="system",
                reason="contract_cancelled",
            )

        payload_cs: dict[str, Any] = {
            "contract_id": cid,
            "status": status,
        }
        if situation_id is not None:
            payload_cs["situation_id"] = situation_id
        if "parties" in effect and effect["parties"] is not None:
            payload_cs["parties"] = [resolve_ref(p, bindings, player_id) for p in effect["parties"]]
            # Link ship if any party is a ship
            for party_id in payload_cs["parties"]:
                if conn.execute("SELECT 1 FROM ships WHERE id = ?", (party_id,)).fetchone():
                    payload_cs["subject_id"] = party_id
                    payload_cs["contingent_on_ship_id"] = party_id
                    break
        if "amount" in effect and effect["amount"] is not None:
            payload_cs["amount"] = int(effect["amount"])
        if "terms" in effect and effect["terms"] is not None:
            payload_cs["terms_text"] = render_prose(effect["terms"], bindings, conn, player_id)

        event_log.append(
            sim_time=sim_time,
            event_type="contract_upserted",
            actor_id="system",
            visibility="public",
            payload=payload_cs,
        )
        if status in ("signed", "active", "fulfilled", "breached", "cancelled"):
            cancel_due_event(
                event_log,
                sim_time=sim_time,
                due_id=f"contract:{cid}:decision_pause",
                reason=f"contract_{status}",
            )
            cancel_due_event(
                event_log,
                sim_time=sim_time,
                due_id=f"contract:{cid}:expire",
                reason=f"contract_{status}",
            )
        return

    if etype == "contract_sign":
        cid = resolve_ref(effect["contract"], bindings, player_id)
        by = resolve_ref(effect.get("by") or effect.get("person") or "system", bindings, player_id)
        row = conn.execute("SELECT status FROM contracts WHERE id = ?", (cid,)).fetchone()
        if row is not None and row["status"] in ("available", "offered"):
            event_log.append(
                sim_time=sim_time,
                event_type="contract_signed",
                actor_id=by,
                visibility="public",
                payload={"contract_id": cid, "signer_id": by},
            )
            # If this is a berth contract for a ship, add signer to crew
            c_row = conn.execute("SELECT contingent_on_ship_id, subject_id, contract_type FROM contracts WHERE id = ?", (cid,)).fetchone()
            ship_ref = c_row["contingent_on_ship_id"] or c_row["subject_id"] if c_row else None
            if ship_ref and c_row and "berth" in (c_row["contract_type"] or ""):
                event_log.append(
                    sim_time=sim_time,
                    event_type="ship_crew_added",
                    actor_id=by,
                    visibility="public",
                    payload={"ship_id": ship_ref, "person_id": by},
                )
        else:
            sign_contract_now(conn, event_log, sim_time=sim_time, contract_id=cid, signer_id=by)
        return

    if etype == "contract_fulfill":
        cid = resolve_ref(effect["contract"], bindings, player_id)
        rate = float(effect.get("repayment_rate", 1.08))
        # Record target repayment rate on the contract; settled when ship arrives (or now if already arrived)
        conn.execute("UPDATE contracts SET repayment_rate = ? WHERE id = ?", (rate, cid))
        return

    if etype == "contract_end":
        cid = resolve_ref(effect["contract"], bindings, player_id)
        status = effect.get("status", "fulfilled")
        if status == "cancelled":
            refund_hold_account(
                conn, event_log, sim_time=sim_time, hold_account_id=f"hold:{cid}", reason="contract_cancelled"
            )
        event_log.append(
            sim_time=sim_time,
            event_type="contract_ended",
            actor_id="system",
            visibility="public",
            payload={"contract_id": cid, "status": status, "reason": effect.get("reason", "situation")},
        )
        return

    if etype in ("person_job", "person_changes_job", "change_job"):
        pid = resolve_ref(effect["person"], bindings, player_id)
        place = resolve_ref(effect.get("place"), bindings, player_id) if effect.get("place") is not None else None
        title = render_prose(effect["title"], bindings, conn, player_id) if effect.get("title") is not None else None
        event_log.append(
            sim_time=sim_time,
            event_type="person_job_changed",
            actor_id=pid,
            location_id=place,
            visibility="public",
            payload={
                "person_id": pid,
                "title": title,
                "place_id": place,
                "pay": int(effect.get("pay", 0) or 0),
                "role": effect.get("role"),
            },
        )
        return

    if etype in ("person_moves", "move_person", "person_move"):
        pid = resolve_ref(effect["person"], bindings, player_id)
        dest = resolve_ref(effect.get("to") or effect.get("place"), bindings, player_id)
        act = render_prose(effect.get("activity", "occupied"), bindings, conn, player_id)
        p_row = conn.execute("SELECT is_player FROM people WHERE id = ?", (pid,)).fetchone()
        has_sched = (
            p_row is not None
            and not p_row["is_player"]
            and conn.execute("SELECT 1 FROM schedules WHERE person_id = ? LIMIT 1", (pid,)).fetchone() is not None
        )
        if effect.get("until"):
            until = add_duration_spec(sim_time, effect["until"])
            event_log.append(
                sim_time=sim_time,
                event_type="person_override_set",
                actor_id=pid,
                location_id=dest,
                visibility="public",
                payload={"person_id": pid, "location_id": dest, "activity": act, "until": until},
            )
        elif has_sched and scheduled_location_at(conn, pid, sim_time)[0] != dest:
            # Off-schedule move for a scheduled NPC: persist as an explicit override
            event_log.append(
                sim_time=sim_time,
                event_type="person_override_set",
                actor_id=pid,
                location_id=dest,
                visibility="public",
                payload={"person_id": pid, "location_id": dest, "activity": act, "until": None},
            )
        else:
            event_log.append(
                sim_time=sim_time,
                event_type="person_moved",
                actor_id=pid,
                location_id=dest,
                visibility="public",
                payload={"person_id": pid, "to_place_id": dest, "activity": act},
            )
        return

    if etype in ("person_joins_crew", "sign_crew"):
        pid = resolve_ref(effect["person"], bindings, player_id)
        sid = resolve_ref(effect["ship"], bindings, player_id)
        p_row = conn.execute("SELECT status FROM people WHERE id = ?", (pid,)).fetchone()
        if p_row is None or p_row["status"] != "alive":
            return
        event_log.append(
            sim_time=sim_time,
            event_type="ship_crew_added",
            actor_id=pid,
            visibility="public",
            payload={"ship_id": sid, "person_id": pid},
        )
        return

    if etype == "person_leaves_crew":
        pid = resolve_ref(effect["person"], bindings, player_id)
        sid = resolve_ref(effect["ship"], bindings, player_id)
        event_log.append(
            sim_time=sim_time,
            event_type="ship_crew_removed",
            actor_id=pid,
            visibility="public",
            payload={"ship_id": sid, "person_id": pid},
        )
        return

    if etype == "person_dies":
        pid = resolve_ref(effect.get("who") or effect.get("person"), bindings, player_id)
        cause = render_prose(effect.get("cause") or effect.get("reason") or "died", bindings, conn, player_id)
        official_cause = effect.get("official_cause")
        if official_cause is not None:
            official_cause = render_prose(str(official_cause), bindings, conn, player_id)
        elif effect.get("cause_official"):
            official_cause = cause
        process_person_death(conn, event_log, sim_time=sim_time, person_id=pid, cause=cause, official_cause=official_cause)
        return

    if etype == "person_status":
        pid = resolve_ref(effect["person"], bindings, player_id)
        status = effect["status"]
        if status == "dead":
            process_person_death(
                conn,
                event_log,
                sim_time=sim_time,
                person_id=pid,
                cause=render_prose(effect.get("reason", "died"), bindings, conn, player_id),
            )
        else:
            event_log.append(
                sim_time=sim_time,
                event_type="person_status_changed",
                actor_id=pid,
                visibility="public",
                payload={"person_id": pid, "status": status},
            )
        return

    if etype in ("learn_fact", "fact_learned"):
        pid = resolve_ref(effect.get("who") or effect.get("person"), bindings, player_id)
        fid = resolve_ref(effect["fact"], bindings, player_id)
        raw_src = resolve_ref(effect.get("source", "situation_event"), bindings, player_id)
        src_person = resolve_ref(effect.get("source_person"), bindings, player_id)
        belief = effect.get("belief")
        if isinstance(belief, str):
            belief = render_prose(belief, bindings, conn, player_id)
        grant_claim(
            conn,
            event_log,
            sim_time=sim_time,
            person_id=pid,
            fact_id=fid,
            source_type=str(raw_src),
            source_person_id=src_person,
            belief=belief,
            confidence=effect.get("confidence", "certain"),
            keep_source_private=bool(effect.get("keep_source_private", False)),
        )
        return

    if etype in ("set_fact", "fact_set"):
        fid = resolve_ref(effect["fact"], bindings, player_id)
        exists = conn.execute("SELECT 1 FROM facts WHERE id = ?", (fid,)).fetchone() is not None
        payload: dict[str, Any] = {"fact_id": fid}
        if "statement" in effect or "summary" in effect:
            payload["summary"] = render_prose(
                effect.get("statement", effect.get("summary", "")), bindings, conn, player_id
            )
        if "truth" in effect:
            payload["is_true"] = bool(effect["truth"])
        if "hidden" in effect:
            payload["hidden"] = bool(effect["hidden"])
        if "details" in effect:
            payload["details"] = effect["details"]
        if "about" in effect:
            payload["about"] = [resolve_ref(a, bindings, player_id) for a in effect["about"]]
        if exists:
            event_log.append(
                sim_time=sim_time,
                event_type="fact_updated",
                actor_id="system",
                visibility="public" if payload.get("hidden") is False else "system",
                payload=payload,
            )
        else:
            payload.setdefault("summary", fid)
            payload.setdefault("situation_id", situation_id)
            event_log.append(
                sim_time=sim_time,
                event_type="fact_recorded",
                actor_id="system",
                visibility="public" if payload.get("hidden") is False else "system",
                payload=payload,
            )
        return

    if etype == "set_value":
        subj = resolve_ref(effect["subject"], bindings, player_id)
        key = effect["key"]
        val = effect["value"]
        event_log.append(
            sim_time=sim_time,
            event_type="attribute_set",
            actor_id="system",
            visibility="system",
            payload={"subject_id": subj, "key": key, "value": val},
        )
        return

    if etype == "add_value":
        subj = resolve_ref(effect["subject"], bindings, player_id)
        key = effect["key"]
        cur = get_attribute(conn, subj, key, 0)
        new_val = round((cur or 0) + effect["delta"], 6) if isinstance(effect["delta"], float) else (cur or 0) + effect["delta"]
        event_log.append(
            sim_time=sim_time,
            event_type="attribute_set",
            actor_id="system",
            visibility="system",
            payload={"subject_id": subj, "key": key, "value": new_val},
        )
        return

    if etype in ("physical_value_change", "physical_value_changes", "change_physical_value", "set_physical_value"):
        target = resolve_ref(effect.get("target") or effect.get("fact") or effect.get("subject"), bindings, player_id)
        field = effect.get("field") or effect.get("key")
        old_val = get_attribute(conn, target, field)
        if "set" in effect:
            new_val = effect["set"]
        elif "delta" in effect:
            new_val = (old_val or 0) + effect["delta"]
        elif "multiply" in effect:
            new_val = (old_val or 0) * effect["multiply"]
        else:
            new_val = effect.get("value")
        fact_exists = conn.execute("SELECT 1 FROM facts WHERE id = ?", (target,)).fetchone() is not None
        payload: dict[str, Any] = {
            "fact_id": target if fact_exists else None,
            "subject_id": target,
            "situation_id": situation_id,
            "field": field,
            "old_value": old_val,
            "new_value": new_val,
        }
        if "summary" in effect:
            payload["summary"] = render_prose(effect["summary"], bindings, conn, player_id)
        event_log.append(
            sim_time=sim_time,
            event_type="physical_value_changed",
            actor_id="system",
            visibility="system",
            payload=payload,
        )
        if field == "seal_integrity" and new_val == "repaired":
            event_log.append(
                sim_time=sim_time,
                event_type="attribute_set",
                actor_id="system",
                visibility="system",
                payload={"subject_id": target, "key": "seal_repaired", "value": True},
            )
        return

    if etype == "ship_grounded":
        sid = resolve_ref(effect["ship"], bindings, player_id)
        event_log.append(
            sim_time=sim_time,
            event_type="ship_status_changed",
            actor_id="system",
            visibility="public",
            payload={"ship_id": sid, "status": "grounded", "note": "Grounded by port authority"},
        )
        # Cancel any offered contracts on this grounded ship and refund holds
        offered = conn.execute(
            "SELECT id FROM contracts WHERE status = 'offered' AND (subject_id = ? OR contingent_on_ship_id = ?)",
            (sid, sid),
        ).fetchall()
        for r in offered:
            refund_hold_account(conn, event_log, sim_time=sim_time, hold_account_id=f"hold:{r['id']}", reason="ship_grounded")
            event_log.append(
                sim_time=sim_time,
                event_type="contract_ended",
                actor_id="system",
                visibility="public",
                payload={"contract_id": r["id"], "status": "cancelled", "reason": "ship_grounded"},
            )
        return

    if etype == "ship_status":
        sid = resolve_ref(effect["ship"], bindings, player_id)
        status = str(effect["status"])
        cur_ship = conn.execute("SELECT status FROM ships WHERE id = ?", (sid,)).fetchone()
        if cur_ship is not None and cur_ship["status"] == "lost" and status != "lost":
            raise RefusalError(f"Cannot transition lost ship '{sid}' to '{status}'")
        note = render_prose(effect["note"], bindings, conn, player_id) if effect.get("note") else None
        payload = {"ship_id": sid, "status": status}
        if note is not None:
            payload["note"] = note
        if "condition" in effect:
            payload["condition"] = effect["condition"]
        event_log.append(
            sim_time=sim_time,
            event_type="ship_status_changed",
            actor_id="system",
            visibility="public",
            payload=payload,
        )
        if status == "lost":
            _cancel_pending_ship_returns(conn, event_log, sim_time=sim_time, ship_id=sid)
            _kill_aboard_player_if_any(conn, event_log, sim_time=sim_time, ship_id=sid)
            breach_ship_loss_contracts(conn, event_log, sim_time=sim_time, ship_id=sid)
        elif status in ("departed", "in_transit", "underway", "grounded"):
            cancel_offered_ship_contracts(conn, event_log, sim_time=sim_time, ship_id=sid, reason=f"ship_{status}")
        elif status == "arrived":
            settle_ship_return_contracts(conn, event_log, sim_time=sim_time, ship_id=sid, condition=effect.get("condition", "nominal"))
        return

    if etype in ("ship_departs", "depart_ship"):
        sid = resolve_ref(effect["ship"], bindings, player_id)
        ship = conn.execute("SELECT * FROM ships WHERE id = ?", (sid,)).fetchone()
        if ship is None:
            return
        if ship["status"] == "lost":
            raise RefusalError(f"Lost ship '{sid}' cannot depart")
        dur = effect.get("voyage_duration")
        expected_return = add_duration_spec(sim_time, dur) if dur else None
        event_log.append(
            sim_time=sim_time,
            event_type="ship_departed",
            actor_id="system",
            location_id=ship["berth_place_id"],
            visibility="public",
            payload={
                "ship_id": sid,
                "destination": effect.get("destination") or ship["destination"],
                "expected_return_at": expected_return,
            },
        )
        cancel_offered_ship_contracts(conn, event_log, sim_time=sim_time, ship_id=sid, reason="ship_departed")
        return

    if etype in ("ship_arrives", "arrive_ship"):
        sid = resolve_ref(effect["ship"], bindings, player_id)
        cur_ship = conn.execute("SELECT status FROM ships WHERE id = ?", (sid,)).fetchone()
        if cur_ship is not None and cur_ship["status"] == "lost":
            raise RefusalError(f"Lost ship '{sid}' cannot arrive")
        berth = resolve_ref(effect.get("berth"), bindings, player_id)
        if effect.get("after") and not effect.get("_scheduled_now"):
            due_time = add_duration_spec(sim_time, effect["after"])
            schedule_due_event(
                event_log,
                sim_time=sim_time,
                due_id=f"voyage:{sid}:return:{due_time}",
                due_time=due_time,
                priority=PRIORITY_PRESSURE,
                kind="voyage_outcome",
                payload={
                    "ship_id": sid,
                    "berth_place_id": berth,
                    "situation_id": situation_id,
                    "bindings": bindings,
                    "repaired": bool(get_attribute(conn, sid, "seal_repaired", False)),
                },
                situation_id=None,
            )
            return
        condition = effect.get("condition", "nominal")
        event_log.append(
            sim_time=sim_time,
            event_type="ship_arrived",
            actor_id="system",
            location_id=berth,
            visibility="public",
            payload={
                "ship_id": sid,
                "berth_place_id": berth,
                "condition": condition,
                "status": "arrived",
                "outcome": "returned",
            },
        )
        if effect.get("settle_contracts", True):
            settle_ship_return_contracts(conn, event_log, sim_time=sim_time, ship_id=sid, condition=condition)
        return

    if etype in ("ship_lost", "lose_ship"):
        sid = resolve_ref(effect["ship"], bindings, player_id)
        reason = render_prose(effect.get("reason", "Lost in transit"), bindings, conn, player_id)
        event_log.append(
            sim_time=sim_time,
            event_type="ship_lost",
            actor_id="system",
            visibility="public",
            payload={"ship_id": sid, "reason": reason, "outcome": "overdue"},
        )
        _cancel_pending_ship_returns(conn, event_log, sim_time=sim_time, ship_id=sid)
        _kill_aboard_player_if_any(conn, event_log, sim_time=sim_time, ship_id=sid)
        if effect.get("default_contracts", True):
            breach_ship_loss_contracts(conn, event_log, sim_time=sim_time, ship_id=sid)
        return

    if etype in ("emit_trace", "trace_appears", "add_trace"):
        det_suffix = f"{origin}:{sim_time}:{effect_ordinal:04d}"
        _emit_trace(
            conn,
            event_log,
            sim_time=sim_time,
            situation_id=situation_id,
            bindings=bindings,
            trace=effect,
            suffix=det_suffix,
            player_id=player_id,
        )
        return

    if etype == "adjust_trust":
        person = resolve_ref(effect["person"], bindings, player_id)
        other = resolve_ref(effect["other"], bindings, player_id)
        delta = int(effect["delta"])
        note = render_prose(effect.get("note", ""), bindings, conn, player_id)
        event_log.append(
            sim_time=sim_time,
            event_type="relationship_updated",
            actor_id=person,
            visibility="private",
            payload={"person_id": person, "target_id": other, "trust_delta": delta, "note": note},
        )
        return

    if etype == "schedule":
        due_time = add_duration_spec(sim_time, effect["after"])
        sched_id = effect.get("id") or f"sched:{origin}:{sim_time}:{effect_ordinal:04d}"
        # Bind $player at schedule time so later player succession/death cannot redirect scheduled payouts!
        pinned_bindings = dict(bindings)
        pinned_bindings["_scheduled_player"] = {"type": "person", "id": player_id}
        schedule_due_event(
            event_log,
            sim_time=sim_time,
            due_id=sched_id,
            due_time=due_time,
            priority=PRIORITY_PRESSURE,
            kind="scheduled_effects",
            payload={
                "origin_situation_id": situation_id,
                "origin_id": sched_id,
                "scheduled_player_id": player_id,
                "improvised": bool(improvised),
                "bindings": pinned_bindings,
                "if": effect.get("if", []),
                "effects": effect.get("effects", []),
            },
            situation_id=None,
        )
        return

    if etype == "resolve_situation":
        target_sit = resolve_ref(effect.get("situation") or situation_id, bindings, player_id)
        outcome_id = effect.get("outcome", "resolved")
        summary = render_prose(effect.get("summary", ""), bindings, conn, player_id)
        sit_row = conn.execute("SELECT resolved FROM situations WHERE id = ?", (target_sit,)).fetchone()
        if sit_row and not sit_row["resolved"]:
            event_log.append(
                sim_time=sim_time,
                event_type="situation_resolved",
                actor_id="system",
                visibility="system",
                payload={
                    "situation_id": target_sit,
                    "outcome_id": outcome_id,
                    "kind": "resolution",
                    "summary": summary,
                    "status": f"resolved:{outcome_id}",
                },
            )
            cancel_pending_by_situation(
                conn, event_log, sim_time=sim_time, situation_id=target_sit, reason="situation_resolved"
            )
        return

    if etype == "set_var":
        if situation_id:
            event_log.append(
                sim_time=sim_time,
                event_type="situation_var_set",
                actor_id="system",
                visibility="system",
                payload={"situation_id": situation_id, "name": effect["name"], "value": effect["value"]},
            )
        return

    if etype == "set_status":
        if situation_id:
            event_log.append(
                sim_time=sim_time,
                event_type="situation_status_changed",
                actor_id="system",
                visibility="system",
                payload={"situation_id": situation_id, "status": effect["status"]},
            )
        return

    if etype in ("resolve_default", "roll_default_outcome"):
        if situation_id:
            trigger_default_outcome(conn, event_log, sim_time=sim_time, situation_id=situation_id)
        return

    if etype == "post_job":
        next_job = int(get_meta(conn, "next_job_num", "1") or "1")
        job_id = effect.get("job_id") or f"job-{next_job:04d}"
        event_log.append(
            sim_time=sim_time,
            event_type="job_created",
            actor_id="system",
            location_id=resolve_ref(effect["location"], bindings, player_id),
            visibility="public",
            payload={
                "job_id": job_id,
                "title": render_prose(effect["title"], bindings, conn, player_id),
                "employer_id": resolve_ref(effect["employer"], bindings, player_id),
                "location_id": resolve_ref(effect["location"], bindings, player_id),
                "pay": int(effect["pay"]),
                "duration_hours": int(effect.get("duration_hours", 4)),
                "job_kind": effect.get("job_kind", "shift"),
                "repeatable": bool(effect.get("repeatable", False)),
                "situation_id": situation_id,
                "increment_counter": True,
            },
        )
        return

    raise ValueError(f"Unsupported effect type: {etype!r}")


# ---------- Pressures, NPC Actions, Scheduled Effects, Resolutions, Exclusive Default Outcomes ----------

def _pressure_actors_for_npc_check(
    conn: sqlite3.Connection,
    effects: list[dict[str, Any]],
    bindings: dict[str, dict[str, str]],
    player_id: str,
) -> set[str]:
    """Identify NPCs on whose behalf a pressure acts (signing contracts, taking jobs, joining crew)."""
    actors: set[str] = set()
    for eff in effects:
        etype = _verb(eff)
        if etype in ("person_joins_crew", "sign_crew", "person_job", "person_changes_job", "change_job", "person_moves", "person_move", "move_person"):
            pid = resolve_ref(eff.get("person"), bindings, player_id)
            if isinstance(pid, str) and conn.execute("SELECT 1 FROM people WHERE id = ?", (pid,)).fetchone():
                actors.add(pid)
        elif etype == "contract_sign":
            pid = resolve_ref(eff.get("by") or eff.get("person"), bindings, player_id)
            if isinstance(pid, str) and conn.execute("SELECT 1 FROM people WHERE id = ?", (pid,)).fetchone():
                actors.add(pid)
        elif etype == "contract_set" and str(eff.get("status", "")) == "signed":
            for party in eff.get("parties") or []:
                pid = resolve_ref(party, bindings, player_id)
                if isinstance(pid, str) and conn.execute("SELECT 1 FROM people WHERE id = ?", (pid,)).fetchone():
                    actors.add(pid)
    return actors


def fire_situation_pressure(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    situation_id: str,
    pressure_index: int,
) -> bool:
    """Evaluate and execute one scheduled pressure if situation is still unresolved."""
    sit = conn.execute("SELECT * FROM situations WHERE id = ?", (situation_id,)).fetchone()
    if sit is None or sit["resolved"]:
        return False
    template = json.loads(sit["template_json"])
    pressures = template.get("pressures", [])
    if pressure_index >= len(pressures):
        return False
    pressure = pressures[pressure_index]
    bindings = json.loads(sit["bindings_json"])
    player_id = get_meta(conn, "player_id", "kash") or "kash"

    # Never execute an NPC signing/job/crew pressure if the acting character is dead or currently player-controlled!
    acting_npcs = _pressure_actors_for_npc_check(conn, pressure.get("effects", []), bindings, player_id)
    for pid in acting_npcs:
        p_row = conn.execute("SELECT status, is_player FROM people WHERE id = ?", (pid,)).fetchone()
        if p_row is None or p_row["status"] != "alive" or p_row["is_player"]:
            return False

    if not evaluate_all_conditions(
        conn, pressure.get("if", []), bindings=bindings, sit_row=sit, player_id=player_id
    ):
        return False

    rule_id = pressure.get("id", f"pressure-{pressure_index}")
    event_log.append(
        sim_time=sim_time,
        event_type="situation_rule_fired",
        actor_id="system",
        visibility="system",
        payload={"situation_id": situation_id, "rule_id": rule_id},
    )
    for eff_idx, eff in enumerate(pressure.get("effects", [])):
        cur_sit = conn.execute("SELECT resolved FROM situations WHERE id = ?", (situation_id,)).fetchone()
        if cur_sit and cur_sit["resolved"]:
            break
        execute_effect(
            conn, event_log, eff,
            sim_time=sim_time, situation_id=situation_id, bindings=bindings, player_id=player_id,
            origin=f"sit:{situation_id}:p:{pressure_index:04d}", effect_ordinal=eff_idx,
        )

    evaluate_all_situations_resolutions(conn, event_log, sim_time=sim_time)
    return True


# ---------- Part F: Playable casting & scheduled meeting visits ----------

_DAYTIME_VISIT_MINUTES = (10 * 60, 11 * 60, 12 * 60 + 15, 14 * 60, 15 * 60 + 30, 9 * 60)


def _is_awake_non_transit(activity: str) -> bool:
    low = (activity or "").strip().lower()
    return not low.startswith("transit to ") and "sleeping" not in low


def is_person_present_for_meeting(
    conn: sqlite3.Connection,
    person_id: str,
    place_id: str,
    sim_time: str,
    *,
    allow_player: bool = False,
) -> bool:
    """Return True iff person_id is alive, not onboard a ship, and effectively at place_id at sim_time."""
    p_row = conn.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone()
    if p_row is None or p_row["status"] != "alive" or p_row["ship_id"] is not None:
        return False
    if not allow_player and p_row["is_player"]:
        return False
    loc, _ = effective_person_location(conn, p_row, sim_time)
    return loc == place_id


def find_scheduled_meeting_overlap(
    conn: sqlite3.Connection,
    person_id: str,
    place_id: str,
    start_iso: str,
    deadline_iso: str,
) -> tuple[str, str] | None:
    """Return the first awake, non-transit schedule overlap [ov_start, ov_end) in [start_iso, deadline_iso)."""
    start_dt = parse_sim_time(start_iso)
    deadline_dt = parse_sim_time(deadline_iso)
    if deadline_dt <= start_dt:
        return None
    slots = conn.execute(
        "SELECT days_json, from_minute, to_minute, activity FROM schedules "
        "WHERE person_id = ? AND location_id = ? ORDER BY from_minute ASC, id ASC",
        (person_id, place_id),
    ).fetchall()
    if not slots:
        return None
    day_count = min(8, (deadline_dt.date() - start_dt.date()).days + 1)
    for d_off in range(day_count):
        base_dt = start_dt.replace(hour=0, minute=0, second=0, microsecond=0)
        day_dt = parse_sim_time(add_duration(format_sim_time(base_dt), days=d_off))
        wd = day_dt.weekday()
        for slot in slots:
            if not _is_awake_non_transit(slot["activity"]):
                continue
            if wd not in set(json.loads(slot["days_json"])):
                continue
            slot_start = parse_sim_time(add_duration(format_sim_time(day_dt), minutes=int(slot["from_minute"])))
            slot_end = parse_sim_time(add_duration(format_sim_time(day_dt), minutes=int(slot["to_minute"])))
            ov_start = max(slot_start, start_dt)
            ov_end = min(slot_end, deadline_dt)
            if ov_end > ov_start:
                return format_sim_time(ov_start), format_sim_time(ov_end)
    return None


def is_scheduled_at_exact_time(
    conn: sqlite3.Connection,
    person_id: str,
    place_id: str,
    sim_time: str,
) -> bool:
    """Return True iff person_id has an awake, non-transit schedule entry at place_id at sim_time."""
    dt = parse_sim_time(sim_time)
    wd = dt.weekday()
    cur_m = dt.hour * 60 + dt.minute
    slots = conn.execute(
        "SELECT days_json, from_minute, to_minute, activity FROM schedules "
        "WHERE person_id = ? AND location_id = ?",
        (person_id, place_id),
    ).fetchall()
    for slot in slots:
        if not _is_awake_non_transit(slot["activity"]):
            continue
        if wd in set(json.loads(slot["days_json"])) and int(slot["from_minute"]) <= cur_m < int(slot["to_minute"]):
            return True
    return False


def required_action_meetings(
    template: dict[str, Any],
    bindings: dict[str, dict[str, str]],
    start_iso: str,
    player_id: str,
) -> list[dict[str, Any]]:
    """Collect required (person, place, deadline) meetings from a situation's actions."""
    default_after = (
        template.get("default_deadline")
        or template.get("default_after")
        or template.get("deadline")
        or "14d"
    )
    default_dl = add_duration_spec(start_iso, default_after)

    # Track earliest NPC deadline per (person_id, place_id) so player `with` actions
    # sharing that actor and place (e.g. warn-applicant) must be reachable before it fires.
    npc_deadlines: dict[tuple[str, str], str] = {}
    for act in template.get("actions", []):
        npc_cfg = act.get("npc")
        at_ref = act.get("at")
        if not (isinstance(npc_cfg, dict) and npc_cfg.get("after") and at_ref):
            continue
        place_id = resolve_ref(at_ref, bindings, player_id)
        fire_iso = add_duration_spec(start_iso, npc_cfg["after"])
        for ref in (npc_cfg.get("who"), act.get("with")):
            if not ref:
                continue
            pid = resolve_ref(ref, bindings, player_id)
            if not pid or pid == player_id:
                continue
            prev = npc_deadlines.get((pid, place_id))
            if prev is None or fire_iso < prev:
                npc_deadlines[(pid, place_id)] = fire_iso

    meetings: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str, bool, str]] = set()
    for act in template.get("actions", []):
        at_ref = act.get("at")
        if not at_ref:
            continue
        place_id = resolve_ref(at_ref, bindings, player_id)
        npc_cfg = act.get("npc")
        if isinstance(npc_cfg, dict) and npc_cfg.get("after"):
            fire_iso = add_duration_spec(start_iso, npc_cfg["after"])
            for ref in (npc_cfg.get("who"), act.get("with")):
                if not ref:
                    continue
                pid = resolve_ref(ref, bindings, player_id)
                if not pid or pid == player_id:
                    continue
                key = (pid, place_id, True, fire_iso)
                if key not in seen_keys:
                    seen_keys.add(key)
                    meetings.append({
                        "action_id": act.get("id", ""),
                        "person_id": pid,
                        "place_id": place_id,
                        "deadline_iso": fire_iso,
                        "fire_time_iso": fire_iso,
                        "must_be_at_deadline": True,
                    })
        else:
            with_ref = act.get("with")
            if not with_ref:
                continue
            pid = resolve_ref(with_ref, bindings, player_id)
            if not pid or pid == player_id:
                continue
            dl = npc_deadlines.get((pid, place_id), default_dl)
            if dl > default_dl:
                dl = default_dl
            key = (pid, place_id, False, dl)
            if key not in seen_keys:
                seen_keys.add(key)
                meetings.append({
                    "action_id": act.get("id", ""),
                    "person_id": pid,
                    "place_id": place_id,
                    "deadline_iso": dl,
                    "fire_time_iso": None,
                    "must_be_at_deadline": False,
                })
    return meetings


def _pick_visit_window(
    start_iso: str,
    earliest_iso: str,
    deadline_iso: str,
    *,
    fire_time_iso: str | None,
    existing_windows: list[tuple[str, str]],
) -> tuple[str, str] | None:
    """Pick a conflict-free [visit_start, visit_end] inside [earliest_iso, deadline_iso]."""
    earliest_dt = parse_sim_time(earliest_iso)
    deadline_dt = parse_sim_time(deadline_iso)

    def _overlaps(vs: str, ve: str) -> bool:
        return any(vs < ex_e and ve > ex_s for ex_s, ex_e in existing_windows)

    if fire_time_iso is not None:
        fire_dt = parse_sim_time(fire_time_iso)
        if earliest_dt > fire_dt:
            return None
        v_start = max(earliest_dt, parse_sim_time(add_duration(fire_time_iso, minutes=-45)))
        v_end = parse_sim_time(add_duration(fire_time_iso, minutes=15))
        return format_sim_time(v_start), format_sim_time(v_end)

    if earliest_dt >= deadline_dt:
        return None
    start_dt = parse_sim_time(start_iso)
    day_count = min(8, (deadline_dt.date() - start_dt.date()).days + 1)
    base_dt = start_dt.replace(hour=0, minute=0, second=0, microsecond=0)
    for d_off in range(day_count):
        day_iso = add_duration(format_sim_time(base_dt), days=d_off)
        for mins in _DAYTIME_VISIT_MINUTES:
            cand_s = add_duration(day_iso, minutes=mins)
            cand_e = add_duration(day_iso, minutes=mins + 90)
            if cand_s < earliest_iso or cand_s >= deadline_iso:
                continue
            if cand_e > deadline_iso:
                cand_e = deadline_iso
            if cand_e <= cand_s or _overlaps(cand_s, cand_e):
                continue
            return cand_s, cand_e

    # Tight deadline fallback: schedule right after travel arrives.
    fallback_e = add_duration(earliest_iso, minutes=60)
    if fallback_e > deadline_iso:
        fallback_e = deadline_iso
    if fallback_e <= earliest_iso:
        return None
    return earliest_iso, fallback_e


def ensure_meeting_schedules(
    conn: sqlite3.Connection,
    event_log: EventLog,
    template: dict[str, Any],
    bindings: dict[str, dict[str, str]],
    *,
    sim_time: str,
    situation_id: str,
    player_id: str,
) -> list[dict[str, str]]:
    """Verify every cast meeting is travel-feasible before its deadline and schedule visits if missing."""
    meetings = sorted(
        required_action_meetings(template, bindings, sim_time, player_id),
        key=lambda m: (0 if m["must_be_at_deadline"] else 1, m["deadline_iso"], m["action_id"]),
    )
    scheduled_visits: list[dict[str, str]] = []
    person_windows: dict[str, list[tuple[str, str, str]]] = {}

    for idx, m in enumerate(meetings):
        pid = m["person_id"]
        place_id = m["place_id"]
        deadline_iso = m["deadline_iso"]
        fire_time_iso = m["fire_time_iso"]
        must_at_dl = bool(m["must_be_at_deadline"])

        p_row = conn.execute("SELECT * FROM people WHERE id = ?", (pid,)).fetchone()
        if p_row is None or p_row["status"] != "alive" or p_row["is_player"]:
            raise ValueError(
                f"Unplayable cast for situation '{situation_id}': "
                f"actor '{pid}' for action '{m['action_id']}' is unavailable"
            )
        cur_loc, _ = effective_person_location(conn, p_row, sim_time)
        path_info = shortest_path(conn, cur_loc, place_id)
        if path_info is None:
            raise ValueError(
                f"Unplayable cast for situation '{situation_id}': "
                f"no route from '{cur_loc}' to '{place_id}' for '{pid}' (action '{m['action_id']}')"
            )
        travel_min = path_info[0]
        earliest_iso = add_duration(sim_time, minutes=travel_min)
        if earliest_iso > deadline_iso:
            raise ValueError(
                f"Unplayable cast for situation '{situation_id}': "
                f"'{pid}' needs {travel_min}m to reach '{place_id}' before deadline {deadline_iso}"
            )

        if must_at_dl:
            if is_scheduled_at_exact_time(conn, pid, place_id, fire_time_iso):
                continue
        else:
            if find_scheduled_meeting_overlap(conn, pid, place_id, sim_time, deadline_iso) is not None:
                continue
            if any(
                vp == place_id and vs < deadline_iso and ve > sim_time
                for vs, ve, vp in person_windows.get(pid, [])
            ):
                continue

        window = _pick_visit_window(
            sim_time,
            earliest_iso,
            deadline_iso,
            fire_time_iso=fire_time_iso,
            existing_windows=[(vs, ve) for vs, ve, _ in person_windows.get(pid, [])],
        )
        if window is None:
            raise ValueError(
                f"Unplayable cast for situation '{situation_id}': "
                f"no visit window for '{pid}' at '{place_id}' before {deadline_iso}"
            )
        visit_start, visit_end = window
        person_windows.setdefault(pid, []).append((visit_start, visit_end, place_id))

        place_row = conn.execute("SELECT name FROM places WHERE id = ?", (place_id,)).fetchone()
        place_name = place_row["name"] if place_row else place_id
        activity = f"Waiting near {place_name}"
        visit_payload = {
            "situation_id": situation_id,
            "person_id": pid,
            "location_id": place_id,
            "activity": activity,
            "until": visit_end,
        }
        if visit_start <= sim_time:
            fire_situation_visit(conn, event_log, sim_time=sim_time, payload=visit_payload, is_end=False)
        else:
            schedule_due_event(
                event_log,
                sim_time=sim_time,
                due_id=f"sit:{situation_id}:visit:{idx:04d}:start",
                due_time=visit_start,
                priority=PRIORITY_PRESSURE - 1,
                kind="situation_visit_start",
                payload=visit_payload,
                needs_player_decision=False,
                situation_id=situation_id,
            )
        schedule_due_event(
            event_log,
            sim_time=sim_time,
            due_id=f"sit:{situation_id}:visit:{idx:04d}:end",
            due_time=visit_end,
            priority=PRIORITY_PRESSURE + 1,
            kind="situation_visit_end",
            payload=visit_payload,
            needs_player_decision=False,
            situation_id=situation_id,
        )
        scheduled_visits.append(visit_payload)
    return scheduled_visits


def fire_situation_visit(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    payload: dict[str, Any],
    is_end: bool = False,
) -> bool:
    """Start or end a scheduled cast visit without overriding later moves, crew joins, or death."""
    pid = payload["person_id"]
    place_id = payload["location_id"]
    until = payload["until"]
    p_row = conn.execute(
        "SELECT status, is_player, ship_id, override_location_id, override_until FROM people WHERE id = ?",
        (pid,),
    ).fetchone()
    if p_row is None or p_row["status"] != "alive" or p_row["is_player"] or p_row["ship_id"] is not None:
        return False
    if is_end:
        if p_row["override_location_id"] != place_id or p_row["override_until"] != until:
            return False
        event_log.append(
            sim_time=sim_time,
            event_type="person_override_cleared",
            actor_id=pid,
            location_id=place_id,
            visibility="system",
            payload={"person_id": pid},
        )
        return True
    event_log.append(
        sim_time=sim_time,
        event_type="person_override_set",
        actor_id=pid,
        location_id=place_id,
        visibility="public",
        payload={
            "person_id": pid,
            "location_id": place_id,
            "activity": payload.get("activity", "Waiting nearby"),
            "until": until,
        },
    )
    return True


def fire_situation_npc_action(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    situation_id: str,
    action_index: int,
) -> bool:
    """Execute a scheduled NPC action (`actions[].npc`) if its conditions and presence hold."""
    sit = conn.execute("SELECT * FROM situations WHERE id = ?", (situation_id,)).fetchone()
    if sit is None or sit["resolved"]:
        return False
    template = json.loads(sit["template_json"])
    actions = template.get("actions", [])
    if action_index >= len(actions):
        return False
    act = actions[action_index]
    npc_cfg = act.get("npc") or {}
    bindings = json.loads(sit["bindings_json"])
    player_id = get_meta(conn, "player_id", "kash") or "kash"

    who_id = resolve_ref(npc_cfg.get("who"), bindings, player_id)
    if who_id:
        p_row = conn.execute("SELECT status, is_player FROM people WHERE id = ?", (who_id,)).fetchone()
        if p_row is None or p_row["status"] != "alive" or p_row["is_player"]:
            return False

    at_place_id = resolve_ref(act.get("at"), bindings, player_id) if act.get("at") else None
    with_id = resolve_ref(act.get("with"), bindings, player_id) if act.get("with") else None
    if at_place_id:
        if who_id and not is_person_present_for_meeting(conn, who_id, at_place_id, sim_time):
            return False
        if with_id and with_id != who_id and not is_person_present_for_meeting(conn, with_id, at_place_id, sim_time):
            return False

    conds = npc_cfg.get("if", act.get("if", []))
    if not evaluate_all_conditions(conn, conds, bindings=bindings, sit_row=sit, player_id=player_id):
        return False

    rule_id = f"npc-action:{act.get('id', action_index)}"
    event_log.append(
        sim_time=sim_time,
        event_type="situation_rule_fired",
        actor_id=who_id or "system",
        visibility="system",
        payload={"situation_id": situation_id, "rule_id": rule_id},
    )
    for eff_idx, eff in enumerate(act.get("effects", [])):
        execute_effect(
            conn, event_log, eff,
            sim_time=sim_time, situation_id=situation_id, bindings=bindings, player_id=player_id,
            origin=f"sit:{situation_id}:npc:{action_index:04d}", effect_ordinal=eff_idx,
        )

    evaluate_all_situations_resolutions(conn, event_log, sim_time=sim_time)
    return True


ALLOWED_IMPROVISED_EFFECTS = {
    "money_transfer",
    "contract_set",
    "person_job",
    "person_move",
    "person_moves",
    "learn_fact",
    "set_fact",
    "set_value",
    "add_value",
    "ship_status",
    "emit_trace",
    "adjust_trust",
    "schedule",
    "person_dies",
}

ALLOWED_IMPROVISED_CONDITIONS = {
    "always",
    "not",
    "any",
    "all",
    "trust_at_least",
    "fact_visible",
    "fact_is",
    "fact_set",
    "fact_true",
    "person_knows",
    "fact_learned",
    "knows",
    "value_compare",
    "physical_value",
    "value_eq",
    "contract_status",
    "contract_state",
    "contract_signed",
    "contract_active",
    "contract_not_signed",
    "balance",
    "money_at_least",
    "debt_status",
    "person_at",
    "person_location",
    "person_status",
    "person_alive",
    "person_job",
    "ship_status",
    "ship_in_dock",
    "ship_crew_full",
    "ship_crew_count",
    "ship_has_crew",
    "trace_exists",
}


def _validate_improvised_conditions(
    conn: sqlite3.Connection,
    conds: Any,
    *,
    player_id: str,
    depth: int = 0,
) -> None:
    if depth > 4:
        raise RefusalError("Improvised condition nesting too deep")
    if conds is None:
        return
    if not isinstance(conds, list):
        raise RefusalError("Scheduled conditions must be a list")
    for cond in conds:
        if not isinstance(cond, dict):
            raise RefusalError("Each condition must be a JSON object")
        ctype = _verb(cond)
        if ctype not in ALLOWED_IMPROVISED_CONDITIONS:
            raise RefusalError(f"Unsupported condition in improvised attempt: {ctype!r}")
        if ctype == "not":
            inner = cond.get("cond") or cond.get("condition") or cond.get("if")
            if not isinstance(inner, dict):
                raise RefusalError("Invalid 'not' condition")
            _validate_improvised_conditions(conn, [inner], player_id=player_id, depth=depth + 1)
        elif ctype in ("any", "all"):
            subs = cond.get("conds") or cond.get("conditions")
            _validate_improvised_conditions(conn, subs, player_id=player_id, depth=depth + 1)
        elif ctype in ("fact_visible", "fact_is", "fact_set", "fact_true", "person_knows", "fact_learned", "knows"):
            fid = str(cond.get("fact", ""))
            f_row = conn.execute("SELECT visibility FROM facts WHERE id = ?", (fid,)).fetchone()
            if f_row is None or (f_row["visibility"] == "hidden" and not person_knows(conn, player_id, fid)):
                raise RefusalError("Unknown fact")


def _subject_exists(conn: sqlite3.Connection, subject_id: str) -> bool:
    for table in ("ships", "people", "places", "contracts", "facts", "situations"):
        if conn.execute(f"SELECT 1 FROM {table} WHERE id = ?", (subject_id,)).fetchone() is not None:
            return True
    return False


def validate_improvised_effects(
    conn: sqlite3.Connection,
    effects: Any,
    *,
    player_id: str,
    place_id: str,
    at_time: str,
    depth: int = 0,
    is_deferred: bool = False,
    sim_balances: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    """Recursively validate improvised attempt effects (both at proposal/confirm time and when scheduled effects fire)."""
    if depth > 4:
        raise RefusalError("Improvised schedule nesting too deep")
    if not isinstance(effects, list) or not effects:
        raise RefusalError("Attempt effects must be a non-empty JSON list")

    present_ids = {r["id"] for r, _, _ in people_at_place(conn, place_id, at_time)}
    if sim_balances is None:
        sim_balances = {}

    def _bal(acc: str) -> int:
        if acc not in sim_balances:
            row = conn.execute("SELECT balance FROM accounts WHERE id = ?", (acc,)).fetchone()
            if row is None:
                raise RefusalError(f"Unknown account: {acc}")
            sim_balances[acc] = int(row["balance"])
        return sim_balances[acc]

    for eff in effects:
        if not isinstance(eff, dict):
            raise RefusalError("Each attempt effect must be a JSON object")
        etype = str(eff.get("type") or eff.get("op") or "").strip().lower().replace("-", "_")
        if etype in ("resolve_situation", "resolve_default", "roll_default_outcome"):
            raise RefusalError("attempt cannot resolve a situation directly; change conditions instead")
        if etype not in ALLOWED_IMPROVISED_EFFECTS:
            raise RefusalError(f"Unsupported vocabulary effect in attempt: {etype!r}")

        if etype == "schedule":
            after = eff.get("after")
            if after is None:
                raise RefusalError("schedule effect requires 'after' duration")
            try:
                secs = parse_duration_seconds(after)
            except ValueError as exc:
                raise RefusalError(f"Invalid schedule duration: {exc}") from exc
            if secs <= 0:
                raise RefusalError("schedule duration must be positive")
            _validate_improvised_conditions(conn, eff.get("if", []), player_id=player_id, depth=depth + 1)
            validate_improvised_effects(
                conn,
                eff.get("effects"),
                player_id=player_id,
                place_id=place_id,
                at_time=at_time,
                depth=depth + 1,
                is_deferred=True,
                sim_balances=sim_balances,
            )

        elif etype == "money_transfer":
            if eff.get("allow_debt") or eff.get("allow_default"):
                raise RefusalError("attempt cannot create money via allow_debt")
            amt = eff.get("amount")
            if not isinstance(amt, int) or isinstance(amt, bool) or amt <= 0:
                raise RefusalError("money_transfer amount must be a positive integer")
            src = player_id if eff.get("from") == "$player" else str(eff.get("from", ""))
            dst = player_id if eff.get("to") == "$player" else str(eff.get("to", ""))
            if src == dst:
                raise RefusalError("Cannot transfer money to the same account")
            # Only contract operations may touch hold or escrow accounts!
            if src.startswith(("hold:", "escrow:")) or dst.startswith(("hold:", "escrow:")):
                raise RefusalError("Only contract operations may touch hold or escrow accounts")
            # Cannot mint from system/world/external/civic accounts
            if src.startswith(("system:", "external:", "civic:", "world-")) or src in ("world-treasury", "treasury"):
                raise RefusalError("attempt cannot pull money from system or world accounts")
            src_row = conn.execute("SELECT id, allow_negative FROM accounts WHERE id = ?", (src,)).fetchone()
            if src_row is None or src_row["allow_negative"]:
                raise RefusalError(f"Cannot transfer from unauthorized or unknown account: {src}")
            if not conn.execute("SELECT 1 FROM accounts WHERE id = ?", (dst,)).fetchone():
                raise RefusalError(f"Unknown recipient account: {dst}")
            # Reject transfers involving dead people
            src_person = conn.execute("SELECT id, status FROM people WHERE id = ?", (src,)).fetchone()
            if src_person is not None and src_person["status"] != "alive":
                raise RefusalError(f"{src} is not alive")
            dst_person = conn.execute("SELECT id, status FROM people WHERE id = ?", (dst,)).fetchone()
            if dst_person is not None and dst_person["status"] != "alive":
                raise RefusalError(f"{dst} cannot receive payment")
            if src != player_id and src_person is not None and not is_deferred:
                if src not in present_ids:
                    raise RefusalError(f"{src} is not present here")
            if _bal(src) < amt:
                raise RefusalError(f"Insufficient funds in {src}: have {_bal(src)}, need {amt}")
            sim_balances[src] -= amt
            if dst in sim_balances:
                sim_balances[dst] += amt

        elif etype == "contract_set":
            cid = str(eff.get("contract", ""))
            if not cid:
                raise RefusalError("contract_set requires a contract id")
            status = str(eff.get("status", ""))
            if status not in ("offered", "signed", "active", "fulfilled", "breached", "cancelled"):
                raise RefusalError(f"Invalid contract status: {status!r}")
            existing = conn.execute("SELECT status, hold_account_id FROM contracts WHERE id = ?", (cid,)).fetchone()
            if existing is not None and existing["hold_account_id"]:
                raise RefusalError("Contracts with held funds must use contract offer/sign/cancel commands")

        elif etype in ("person_move", "person_moves"):
            who = player_id if eff.get("person") == "$player" else str(eff.get("person", ""))
            dest = str(eff.get("to") or eff.get("place") or "")
            p_row = conn.execute("SELECT id, status FROM people WHERE id = ?", (who,)).fetchone()
            if p_row is None:
                raise RefusalError(f"Unknown person: {who}")
            if p_row["status"] != "alive":
                raise RefusalError(f"{who} is not alive and cannot move")
            pl_row = conn.execute("SELECT id FROM places WHERE id = ?", (dest,)).fetchone()
            if pl_row is None:
                raise RefusalError(f"Unknown place: {dest}")
            if who != player_id and not is_deferred and who not in present_ids:
                raise RefusalError(f"{who} is not present here")

        elif etype == "person_job":
            who = player_id if eff.get("person") == "$player" else str(eff.get("person", ""))
            p_row = conn.execute("SELECT id, status FROM people WHERE id = ?", (who,)).fetchone()
            if p_row is None:
                raise RefusalError(f"Unknown person: {who}")
            if p_row["status"] != "alive":
                raise RefusalError(f"{who} is not alive")
            if eff.get("place") is not None:
                pl_row = conn.execute("SELECT id FROM places WHERE id = ?", (str(eff["place"]),)).fetchone()
                if pl_row is None:
                    raise RefusalError(f"Unknown place: {eff['place']}")

        elif etype == "set_fact":
            fid = str(eff.get("fact", ""))
            f_row = conn.execute("SELECT visibility FROM facts WHERE id = ?", (fid,)).fetchone()
            if f_row is None or (f_row["visibility"] == "hidden" and not person_knows(conn, player_id, fid)):
                raise RefusalError("Unknown fact")

        elif etype == "learn_fact":
            who = player_id if eff.get("who") == "$player" else str(eff.get("who", ""))
            fid = str(eff.get("fact", ""))
            f_row = conn.execute("SELECT visibility FROM facts WHERE id = ?", (fid,)).fetchone()
            if f_row is None or (f_row["visibility"] == "hidden" and not person_knows(conn, player_id, fid)):
                raise RefusalError("Unknown fact")
            if who != player_id and not is_deferred and who not in present_ids:
                raise RefusalError(f"{who} is not present here")

        elif etype == "emit_trace":
            fid = str(eff.get("fact", ""))
            if fid:
                f_row = conn.execute("SELECT visibility FROM facts WHERE id = ?", (fid,)).fetchone()
                if f_row is None or (f_row["visibility"] == "hidden" and not person_knows(conn, player_id, fid)):
                    raise RefusalError("Unknown fact")

        elif etype == "adjust_trust":
            person = player_id if eff.get("person") == "$player" else str(eff.get("person", ""))
            if person != player_id and not is_deferred and person not in present_ids:
                raise RefusalError(f"{person} is not present here")

        elif etype == "person_dies":
            who = player_id if eff.get("who") == "$player" else str(eff.get("who", ""))
            p_row = conn.execute("SELECT * FROM people WHERE id = ?", (who,)).fetchone()
            if p_row is None:
                raise RefusalError(f"Unknown person: {who}")
            if p_row["status"] == "dead":
                raise RefusalError(f"{who} is already dead")
            if who != player_id and not is_deferred and effective_person_location(conn, p_row, at_time)[0] != place_id:
                raise RefusalError(f"{who} is not present here")
            if not str(eff.get("cause", "")).strip():
                raise RefusalError("person_dies requires a cause")

        elif etype == "set_value":
            subj = player_id if eff.get("subject") == "$player" else str(eff.get("subject", ""))
            if not subj or not _subject_exists(conn, subj):
                raise RefusalError(f"Unknown subject: {subj}")
            key = str(eff.get("key", ""))
            val = eff.get("value")
            if ("leak" in key or key.endswith("_kpa_hr") or key.endswith("_rate")) and isinstance(val, (int, float)) and not isinstance(val, bool) and val < 0:
                raise RefusalError("Physical leak rate cannot be negative")

        elif etype == "add_value":
            subj = player_id if eff.get("subject") == "$player" else str(eff.get("subject", ""))
            if not subj or not _subject_exists(conn, subj):
                raise RefusalError(f"Unknown subject: {subj}")
            key = str(eff.get("key", ""))
            delta = eff.get("delta")
            if not isinstance(delta, (int, float)) or isinstance(delta, bool):
                raise RefusalError("add_value requires a numeric delta")
            cur = get_attribute(conn, subj, key, 0)
            new_val = (cur or 0) + delta
            if ("leak" in key or key.endswith("_kpa_hr") or key.endswith("_rate")) and new_val < 0:
                raise RefusalError("Physical leak rate cannot be negative")

        elif etype == "ship_status":
            sid = str(eff.get("ship", ""))
            s_row = conn.execute("SELECT status FROM ships WHERE id = ?", (sid,)).fetchone()
            if s_row is None:
                raise RefusalError(f"Unknown ship: {sid}")
            new_status = str(eff.get("status", ""))
            if new_status not in ("berthed", "departed", "in_transit", "arrived", "grounded", "lost"):
                raise RefusalError(f"Invalid ship status: {new_status!r}")
            if s_row["status"] == "lost" and new_status != "lost":
                raise RefusalError("Cannot restore a lost ship by fiat")

    return effects


def fire_scheduled_effects(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    payload: dict[str, Any],
) -> bool:
    """Execute follow-on effects enqueued by a `schedule` effect (even after resolution)."""
    bindings = payload.get("bindings", {})
    origin_sit = payload.get("origin_situation_id")
    origin_id = payload.get("origin_id", f"sched:{origin_sit or 'world'}")
    # Use the player pinned at schedule time (never redirected to a later heir/arrival).
    player_id = payload.get("scheduled_player_id") or get_meta(conn, "player_id", "kash") or "kash"
    is_improvised = bool(payload.get("improvised", False))
    sit_row = (
        conn.execute("SELECT * FROM situations WHERE id = ?", (origin_sit,)).fetchone()
        if origin_sit
        else None
    )
    conds = payload.get("if", [])
    if is_improvised:
        _validate_improvised_conditions(conn, conds, player_id=player_id)
    if conds and not evaluate_all_conditions(conn, conds, bindings=bindings, sit_row=sit_row, player_id=player_id):
        return False
    effects = payload.get("effects", [])
    if is_improvised:
        p_row = conn.execute("SELECT location_id FROM people WHERE id = ?", (player_id,)).fetchone()
        place_id = p_row["location_id"] if p_row else ""
        validate_improvised_effects(
            conn,
            effects,
            player_id=player_id,
            place_id=place_id,
            at_time=sim_time,
            is_deferred=True,
        )
    for eff_idx, eff in enumerate(effects):
        execute_effect(
            conn, event_log, eff,
            sim_time=sim_time, situation_id=origin_sit, bindings=bindings, player_id=player_id,
            origin=f"{origin_id}:{eff_idx:04d}", effect_ordinal=eff_idx, improvised=is_improvised,
        )
    evaluate_all_situations_resolutions(conn, event_log, sim_time=sim_time)
    return True


def fire_situation_trace(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    situation_id: str,
    trace_index: int,
) -> bool:
    sit = conn.execute("SELECT * FROM situations WHERE id = ?", (situation_id,)).fetchone()
    if sit is None:
        return False
    template = json.loads(sit["template_json"])
    traces = template.get("traces", [])
    if trace_index >= len(traces):
        return False
    bindings = json.loads(sit["bindings_json"])
    player_id = get_meta(conn, "player_id", "kash") or "kash"
    _emit_trace(
        conn, event_log, sim_time=sim_time, situation_id=situation_id,
        bindings=bindings, trace=traces[trace_index], suffix=f"timed-{trace_index}", player_id=player_id,
    )
    return True


def trigger_default_outcome(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    situation_id: str,
) -> str | None:
    """Resolve an unresolved situation via exclusive weighted first-match default_outcomes."""
    sit = conn.execute("SELECT * FROM situations WHERE id = ?", (situation_id,)).fetchone()
    if sit is None or sit["resolved"]:
        return None

    template = json.loads(sit["template_json"])
    outcomes = template.get("default_outcomes", [])
    if not outcomes:
        return None
    bindings = json.loads(sit["bindings_json"])
    player_id = get_meta(conn, "player_id", "kash") or "kash"

    eligible = [
        (idx, out)
        for idx, out in enumerate(outcomes)
        if evaluate_all_conditions(conn, out.get("if", []), bindings=bindings, sit_row=sit, player_id=player_id)
    ]
    if not eligible:
        return None

    seed = int(sit["seed"])
    roll = deterministic_float(seed, situation_id, "default_outcome")
    total_chance = sum(float(out.get("chance", 1.0)) for _, out in eligible)
    target = roll * total_chance if total_chance > 0 else 0.0

    chosen_idx, chosen = eligible[-1]
    acc = 0.0
    for idx, out in eligible:
        acc += float(out.get("chance", 1.0))
        if target < acc:
            chosen_idx, chosen = idx, out
            break

    outcome_id = chosen.get("id", f"default-{chosen_idx}")
    summary = render_prose(chosen.get("summary", ""), bindings, conn, player_id)

    event_log.append(
        sim_time=sim_time,
        event_type="chance_rolled",
        actor_id="system",
        visibility="system",
        payload={
            "situation_id": situation_id,
            "domain": "default_outcome",
            "seed": seed,
            "roll": roll,
            "selected_outcome": outcome_id,
        },
    )

    # Execute effects first (note: VOCABULARY.md outcomes may include schedule + resolve_situation!)
    for eff_idx, eff in enumerate(chosen.get("effects", [])):
        eff_copy = dict(eff)
        if eff_copy.get("op") in ("ship_arrives", "arrive_ship") and eff_copy.get("after"):
            eff_copy["_scheduled_now"] = True
        execute_effect(
            conn, event_log, eff_copy,
            sim_time=sim_time, situation_id=situation_id, bindings=bindings, player_id=player_id,
            origin=f"sit:{situation_id}:def:{outcome_id}", effect_ordinal=eff_idx,
        )

    # Ensure resolved even if outcome effects omitted explicit resolve_situation
    after_row = conn.execute("SELECT resolved FROM situations WHERE id = ?", (situation_id,)).fetchone()
    if after_row and not after_row["resolved"]:
        event_log.append(
            sim_time=sim_time,
            event_type="situation_resolved",
            actor_id="system",
            visibility="system",
            payload={
                "situation_id": situation_id,
                "outcome_id": outcome_id,
                "kind": "default_outcome",
                "roll": roll,
                "summary": summary,
                "status": f"resolved:{outcome_id}",
            },
        )
        cancel_pending_by_situation(
            conn, event_log, sim_time=sim_time, situation_id=situation_id, reason="situation_resolved"
        )
    return outcome_id


def evaluate_situation_resolutions(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    situation_id: str,
) -> str | None:
    """Evaluate exclusive first-match resolutions for one active situation."""
    sit = conn.execute("SELECT * FROM situations WHERE id = ?", (situation_id,)).fetchone()
    if sit is None or sit["resolved"]:
        return None

    template = json.loads(sit["template_json"])
    bindings = json.loads(sit["bindings_json"])
    fired = set(json.loads(sit["fired_rules_json"]))
    player_id = get_meta(conn, "player_id", "kash") or "kash"

    for idx, res in enumerate(template.get("resolutions", [])):
        res_id = res.get("id", f"resolution-{idx}")
        resolves = not bool(res.get("only_effect_no_resolve", False)) and res.get("resolves", True)
        if not resolves and res_id in fired:
            continue
        if not evaluate_all_conditions(conn, res.get("if", []), bindings=bindings, sit_row=sit, player_id=player_id):
            continue

        if not resolves:
            event_log.append(
                sim_time=sim_time,
                event_type="situation_rule_fired",
                actor_id="system",
                visibility="system",
                payload={"situation_id": situation_id, "rule_id": res_id},
            )
            for eff in res.get("effects", []):
                execute_effect(
                    conn, event_log, eff,
                    sim_time=sim_time, situation_id=situation_id, bindings=bindings, player_id=player_id,
                )
            sit = conn.execute("SELECT * FROM situations WHERE id = ?", (situation_id,)).fetchone()
            fired = set(json.loads(sit["fired_rules_json"]))
            continue

        summary = render_prose(res.get("summary", ""), bindings, conn, player_id)
        # Execute resolution effects (including any post-resolution `schedule` effects!)
        for eff_idx, eff in enumerate(res.get("effects", [])):
            execute_effect(
                conn, event_log, eff,
                sim_time=sim_time, situation_id=situation_id, bindings=bindings, player_id=player_id,
                origin=f"sit:{situation_id}:res:{res_id}", effect_ordinal=eff_idx,
            )
        after_row = conn.execute("SELECT resolved FROM situations WHERE id = ?", (situation_id,)).fetchone()
        if after_row and not after_row["resolved"]:
            event_log.append(
                sim_time=sim_time,
                event_type="situation_resolved",
                actor_id="system",
                visibility="system",
                payload={
                    "situation_id": situation_id,
                    "outcome_id": res_id,
                    "kind": "resolution",
                    "summary": summary,
                    "status": f"resolved:{res_id}",
                },
            )
            cancel_pending_by_situation(
                conn, event_log, sim_time=sim_time, situation_id=situation_id, reason="situation_resolved"
            )
        return res_id

    return None


def evaluate_all_situations_resolutions(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
) -> list[tuple[str, str]]:
    """Evaluate resolutions across all active situations in deterministic ID order."""
    rows = conn.execute(
        "SELECT id FROM situations WHERE resolved = 0 ORDER BY id ASC"
    ).fetchall()
    resolved_list: list[tuple[str, str]] = []
    for r in rows:
        outcome = evaluate_situation_resolutions(conn, event_log, sim_time=sim_time, situation_id=r["id"])
        if outcome:
            resolved_list.append((r["id"], outcome))
    return resolved_list


# ---------- Situation Action Discovery & Lead Filtering ----------

def _extract_required_player_facts(conditions: list[dict[str, Any]], bindings: dict[str, dict[str, str]], player_id: str) -> set[str]:
    """Extract all fact IDs that appear inside positive `person_knows($player, $fact)` conditions."""
    facts: set[str] = set()
    for cond in conditions:
        ctype = _verb(cond)
        if ctype in ("person_knows", "fact_learned", "knows"):
            who = resolve_ref(cond.get("person"), bindings, player_id)
            if who == player_id:
                facts.add(resolve_ref(cond["fact"], bindings, player_id))
        elif ctype in ("any", "all"):
            facts.update(_extract_required_player_facts(cond.get("conds") or cond.get("conditions") or [], bindings, player_id))
    return facts


def _extract_unlearned_target_facts(conditions: list[dict[str, Any]], bindings: dict[str, dict[str, str]], player_id: str) -> set[str]:
    """If an action's ONLY condition(s) are `not person_knows($player, X)`, return those target fact IDs (indicating a lead)."""
    if not conditions:
        return set()
    targets: set[str] = set()
    for cond in conditions:
        if _verb(cond) != "not":
            return set()
        inner = cond.get("cond") or cond.get("condition") or {}
        if _verb(inner) not in ("person_knows", "fact_learned", "knows"):
            return set()
        who = resolve_ref(inner.get("person"), bindings, player_id)
        if who != player_id:
            return set()
        targets.add(resolve_ref(inner["fact"], bindings, player_id))
    return targets


def is_lead_action(action: dict[str, Any], bindings: dict[str, dict[str, str]], player_id: str) -> bool:
    """True if the action's only condition is that the player does not know something yet."""
    conds = action.get("if", [])
    return len(_extract_unlearned_target_facts(conds, bindings, player_id)) > 0


def is_lead_pointed(
    conn: sqlite3.Connection,
    *,
    action: dict[str, Any],
    bindings: dict[str, dict[str, str]],
    player_id: str,
    place_id: str,
) -> bool:
    """Check whether a trace, sign, or conversation has pointed the player to this lead action.

    Knowing a place exists is NOT enough.
    """
    # Explicit `lead_pointed_by` list on action (used by acceptance fixtures)
    if "lead_pointed_by" in action:
        for fid in action["lead_pointed_by"]:
            rfid = resolve_ref(fid, bindings, player_id)
            if person_knows(conn, player_id, rfid):
                return True

    pointed = {
        r["lead_key"]
        for r in conn.execute(
            "SELECT lead_key FROM pointed_leads WHERE observer_id = ?",
            (player_id,),
        ).fetchall()
    }
    target_facts = _extract_unlearned_target_facts(action.get("if", []), bindings, player_id)
    with_id = resolve_ref(action.get("with"), bindings, player_id) if action.get("with") else None
    at_id = resolve_ref(action.get("at"), bindings, player_id) if action.get("at") else None

    if action["id"] in pointed:
        return True
    if with_id and (f"person:{with_id}" in pointed or with_id in pointed):
        return True
    for fid in target_facts:
        if f"fact:{fid}" in pointed or fid in pointed:
            return True

    # Check if any public trace seen at this place points to one of the target facts
    for fid in target_facts:
        row = conn.execute(
            """
            SELECT t.id FROM traces t
            LEFT JOIN facts f ON f.id = t.reveals_fact_id
            WHERE t.place_id = ? AND t.reveals_fact_id = ?
              AND t.visibility = 'public'
              AND (f.id IS NULL OR f.visibility = 'public')
            LIMIT 1
            """,
            (place_id, fid),
        ).fetchone()
        if row is not None:
            return True

    # Check if player already learned any fact whose `about` overlaps with this action's target/person/place
    known_rows = conn.execute(
        """
        SELECT f.about_json FROM knowledge_claims c
        JOIN facts f ON f.id = c.fact_id
        WHERE c.person_id = ?
        """,
        (player_id,),
    ).fetchall()
    for kr in known_rows:
        about = set(json.loads(kr["about_json"]))
        if with_id and with_id in about:
            return True
        if at_id and at_id in about:
            return True

    return False


def _required_facts_for_action(
    action: dict[str, Any],
    bindings: dict[str, dict[str, str]],
    player_id: str,
) -> set[str]:
    req = _extract_required_player_facts(action.get("if", []), bindings, player_id)
    for fid in action.get("requires_facts", []):
        req.add(resolve_ref(fid, bindings, player_id))
    return req


def _action_taught_player_facts(
    action: dict[str, Any],
    bindings: dict[str, dict[str, str]],
    player_id: str,
) -> set[str]:
    """Return all fact IDs that this action's learn_fact effects teach to the player."""
    taught: set[str] = set()
    for eff in action.get("effects", []):
        if _verb(eff) in ("learn_fact", "fact_learned"):
            who = resolve_ref(eff.get("who", "$player"), bindings, player_id)
            if who == player_id and eff.get("fact"):
                taught.add(resolve_ref(eff["fact"], bindings, player_id))
    return taught


def evaluate_action_conditions(
    conn: sqlite3.Connection,
    action: dict[str, Any],
    *,
    bindings: dict[str, dict[str, str]],
    sit_row: sqlite3.Row | None,
    player_id: str,
) -> bool:
    """Evaluate action conditions so learning one fact early never locks out other facts an action teaches."""
    conds = action.get("if", [])
    taught = _action_taught_player_facts(action, bindings, player_id)
    for cond in conds:
        if len(taught) > 1 and _verb(cond) == "not":
            inner = cond.get("cond") or cond.get("condition") or {}
            if _verb(inner) in ("person_knows", "fact_learned", "knows"):
                who = resolve_ref(inner.get("person"), bindings, player_id)
                fid = resolve_ref(inner.get("fact"), bindings, player_id)
                if who == player_id and fid in taught:
                    if not any(not person_knows(conn, player_id, tf) for tf in taught):
                        return False
                    continue
        if not evaluate_condition(conn, cond, bindings=bindings, sit_row=sit_row, player_id=player_id):
            return False
    return True


def _normalize_action_tokens(text: str) -> set[str]:
    """Tokenize and normalize action queries/labels for loose plain-phrase matching."""
    stop = {"the", "a", "an", "for", "and", "with", "from", "into", "about", "of", "at", "on", "to", "in", "by", "this", "that"}
    synonyms: dict[str, str] = {
        "docket": "filing",
        "dockets": "filing",
        "file": "filing",
        "files": "filing",
        "filings": "filing",
        "record": "filing",
        "records": "filing",
        "paperwork": "filing",
        "inspection": "filing",
        "door": "hull",
        "doors": "hull",
        "hatch": "hull",
        "bay": "hull",
        "look": "inspect",
        "check": "inspect",
        "examine": "inspect",
        "read": "inspect",
        "pull": "inspect",
        "slate": "tab",
        "board": "tab",
        "credit": "tab",
        "bill": "tab",
        "quote": "estimate",
        "quotes": "estimate",
        "readings": "recording",
        "reading": "recording",
        "gauges": "recording",
        "gauge": "recording",
        "telemetry": "log",
        "logs": "log",
        "charter": "rig",
        "prospectus": "claim",
        "disclosure": "claim",
        "amend": "claim",
        "audit": "ethics",
        "correction": "correct",
        "witness": "intake",
        "scan": "intake",
        "mail": "letter",
        "letters": "letter",
    }
    raw = re.findall(r"[a-z0-9]+", text.lower())
    out: set[str] = set()
    for w in raw:
        if len(w) < 2 or w in stop:
            continue
        stem = w[:-1] if (len(w) > 4 and w.endswith("s") and not w.endswith("ss")) else w
        out.add(stem)
        if w in synonyms:
            out.add(synonyms[w])
        if stem in synonyms:
            out.add(synonyms[stem])
    return out


def list_berth_inspection_actions(
    conn: sqlite3.Connection,
    *,
    player_id: str,
    place_id: str,
    sim_time: str | None = None,
) -> list[dict[str, Any]]:
    """General rule: any berthed ship with awake crew at its berth can have its hull/cargo door inspected."""
    ships = conn.execute(
        "SELECT * FROM ships WHERE berth_place_id = ? AND status = 'berthed' ORDER BY id ASC",
        (place_id,),
    ).fetchall()
    if not ships:
        return []
    present = people_at_place(conn, place_id, sim_time, exclude_id=player_id)
    awake_crew_ids = {
        r["id"]
        for r, _, act in present
        if r["status"] == "alive" and "sleep" not in str(act or "").lower()
    }
    if not awake_crew_ids:
        return []
    out: list[dict[str, Any]] = []
    for ship in ships:
        crew_ids = set(json.loads(ship["crew_ids_json"] or "[]"))
        if ship["captain_id"]:
            crew_ids.add(ship["captain_id"])
        if not (crew_ids & awake_crew_ids):
            continue
        out.append(
            {
                "id": f"inspect-hull-{ship['id']}",
                "situation_id": None,
                "ship_id": ship["id"],
                "label": f"Inspect the hull and cargo door of {ship['name']}",
                "at": place_id,
                "with": None,
                "cost": {"money": 0, "minutes": 15},
            }
        )
    return out


def list_available_actions(
    conn: sqlite3.Connection,
    *,
    player_id: str,
    place_id: str,
    include_unpointed_leads: bool = False,
) -> list[dict[str, Any]]:
    """Return situation actions (and general berth inspections) the player can take here and now."""
    present_ids = {r["id"] for r, _, _ in people_at_place(conn, place_id)}
    rows = conn.execute("SELECT * FROM situations WHERE resolved = 0 ORDER BY id ASC").fetchall()
    available: list[dict[str, Any]] = []

    for sit in rows:
        template = json.loads(sit["template_json"])
        bindings = json.loads(sit["bindings_json"])
        for act in template.get("actions", []):
            if act.get("npc") and not act.get("player_allowed", False):
                continue
            at_id = resolve_ref(act.get("at"), bindings, player_id) if act.get("at") else None
            if at_id and at_id != place_id:
                continue
            with_id = resolve_ref(act.get("with"), bindings, player_id) if act.get("with") else None
            if with_id and with_id not in present_ids:
                continue

            req_facts = _required_facts_for_action(act, bindings, player_id)
            if any(not person_knows(conn, player_id, fid) for fid in req_facts):
                continue

            if not evaluate_action_conditions(conn, act, bindings=bindings, sit_row=sit, player_id=player_id):
                continue

            if not include_unpointed_leads and is_lead_action(act, bindings, player_id):
                if not is_lead_pointed(conn, action=act, bindings=bindings, player_id=player_id, place_id=place_id):
                    continue

            cost = act.get("cost") or {}
            available.append(
                {
                    "id": act["id"],
                    "situation_id": sit["id"],
                    "label": render_prose(act.get("label", act["id"]), bindings, conn, player_id),
                    "at": at_id,
                    "with": with_id,
                    "cost": {
                        "money": int(cost.get("money", 0)),
                        "minutes": int(cost.get("minutes", 0)),
                    },
                }
            )

    available.extend(list_berth_inspection_actions(conn, player_id=player_id, place_id=place_id))
    return available


def find_situation_action(
    conn: sqlite3.Connection,
    query: str,
    *,
    player_id: str = "kash",
    place_id: str | None = None,
) -> tuple[sqlite3.Row, dict[str, Any], dict[str, dict[str, str]]] | None:
    """Find an action by id or plain-word label/phrase across unresolved situations."""
    rows = conn.execute("SELECT * FROM situations WHERE resolved = 0 ORDER BY id ASC").fetchall()
    q_low = query.strip().lower()
    # 1. Exact ID match
    for sit in rows:
        template = json.loads(sit["template_json"])
        bindings = json.loads(sit["bindings_json"])
        for act in template.get("actions", []):
            if act.get("id") == query or act.get("id", "").lower() == q_low:
                return sit, act, bindings
    # 2. Label/ID/refusal substring or normalized token overlap (preferring eligible actions at current place)
    q_words = _normalize_action_tokens(q_low)
    best: tuple[int, sqlite3.Row, dict[str, Any], dict[str, dict[str, str]]] | None = None
    for sit in rows:
        template = json.loads(sit["template_json"])
        bindings = json.loads(sit["bindings_json"])
        for act in template.get("actions", []):
            if act.get("npc"):
                continue
            label = render_prose(act.get("label", act["id"]), bindings, conn, player_id).lower()
            refusal = render_prose(act.get("refusal", ""), bindings, conn, player_id).lower()
            at_id = resolve_ref(act.get("at"), bindings, player_id) if act.get("at") else None
            score = 0
            if q_low in label or label in q_low:
                score = 100
            elif q_words:
                hay_words = _normalize_action_tokens(f"{act.get('id', '')} {label} {refusal}")
                overlap = len(q_words & hay_words)
                if overlap >= 2 or (overlap == len(q_words) and overlap >= 1):
                    score = overlap * 15
            if score > 0:
                if place_id and at_id == place_id:
                    score += 60
                    if evaluate_action_conditions(conn, act, bindings=bindings, sit_row=sit, player_id=player_id):
                        score += 30
                    if is_lead_pointed(conn, action=act, bindings=bindings, player_id=player_id, place_id=place_id):
                        score += 20
                if best is None or score > best[0]:
                    best = (score, sit, act, bindings)
    if best is not None:
        return best[1], best[2], best[3]
    return None
