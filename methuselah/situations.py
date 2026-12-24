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
from methuselah.obligations import (
    apply_contract_set,
    can_npc_cover_hold_commitment,
    create_obligation,
    reconcile_transfer_with_obligations,
    settle_credit_line_from_cash,
    settle_estate_receivable,
    sign_contract_now,
)
from methuselah.operations import (
    RefusalError,
    _auto_ensure_system_or_hold_account,
    grant_claim,
    transfer_money,
)
from methuselah.transitions import (
    book_ship_berth,
    person_dies,
    person_goes_missing,
    remove_ship_crew,
    schedule_voyage_return,
    set_person_life_status,
    set_ship_status,
    ship_arrives,
    ship_departs,
    ship_grounds,
    ship_is_lost,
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

_PROSE_VAR_RE = re.compile(r"\$([a-zA-Z0-9_]+)(?:\.(id|name|first_name|berth_pay|berth_weeks))?")

_WEEKS_WORDS = {
    1: "one week",
    2: "two weeks",
    3: "three weeks",
    4: "four weeks",
    5: "five weeks",
    6: "six weeks",
    7: "seven weeks",
    8: "eight weeks",
    9: "nine weeks",
    10: "ten weeks",
    11: "eleven weeks",
    12: "twelve weeks",
    14: "fourteen weeks",
    18: "eighteen weeks",
}


def _ship_berth_display(conn: sqlite3.Connection, ship_id: str) -> tuple[str, str]:
    """Return `(formatted_pay, weeks_phrase)` for a ship's open/primary berth."""
    job = conn.execute(
        "SELECT pay, duration_hours FROM jobs WHERE job_kind = 'berth' AND subject_id = ? ORDER BY created_event_seq ASC LIMIT 1",
        (ship_id,),
    ).fetchone()
    pay = int(job["pay"]) if job is not None else 0
    hours = int(job["duration_hours"]) if job is not None else 0
    if pay <= 0 or hours <= 0:
        srow = conn.execute("SELECT berths_json FROM ships WHERE id = ?", (ship_id,)).fetchone()
        if srow is not None:
            for b in json.loads(srow["berths_json"] or "[]"):
                if isinstance(b, dict):
                    pay = pay or int(b.get("pay") or 0)
                    vd = str(b.get("voyage_duration") or "")
                    if not hours and vd.endswith("w") and vd[:-1].isdigit():
                        hours = int(vd[:-1]) * 7 * 24
                    break
    weeks = max(1, round(hours / (7 * 24))) if hours > 0 else 9
    pay_str = f"{pay:,}" if pay > 0 else "1,400"
    weeks_str = _WEEKS_WORDS.get(weeks, f"{weeks} weeks")
    return pay_str, weeks_str


def _role_ask_keywords(
    conn: sqlite3.Connection,
    role_ref: str,
    bindings: dict[str, dict[str, str]],
) -> list[str]:
    """Expand a `$role` token in topic `ask` lists or `asked_about.topic` into matchable keywords."""
    if not role_ref.startswith("$"):
        return [role_ref]
    rname = role_ref[1:]
    b = bindings.get(rname)
    if b is None:
        return [role_ref]
    bid = str(b["id"])
    btype = str(b["type"])
    display = _display_name_for_binding(conn, b)
    out: list[str] = []

    def _add(tok: str) -> None:
        t = tok.strip().lower()
        if t and t not in out:
            out.append(t)

    _add(display)
    _add(bid)
    if btype == "person":
        words = [w for w in display.split() if w]
        if words:
            if words[0].lower() in ("captain", "dr", "dr.") and len(words) > 1:
                _add(words[1])
            else:
                _add(words[0])
            if len(words) >= 2 and words[-1].lower() not in ("captain", "dr", "dr."):
                _add(words[-1])
    return out


def _resolve_condition_refs(
    cond: Any,
    bindings: dict[str, dict[str, str]],
    conn: sqlite3.Connection,
    player_id: str | None = None,
) -> Any:
    """Resolve every `$role` reference inside a condition tree (preserving `$player`)."""
    if isinstance(cond, list):
        return [_resolve_condition_refs(c, bindings, conn, player_id) for c in cond]
    if not isinstance(cond, dict):
        return cond
    out = dict(cond)
    ctype = out.get("type")
    if ctype == "any" and isinstance(out.get("conds"), list):
        resolved_conds: list[Any] = []
        for sub in out["conds"]:
            rc = _resolve_condition_refs(sub, bindings, conn, player_id)
            if isinstance(rc, dict) and rc.get("type") == "any" and isinstance(rc.get("conds"), list):
                resolved_conds.extend(rc["conds"])
            else:
                resolved_conds.append(rc)
        out["conds"] = resolved_conds
        return out
    if ctype == "not" and "cond" in out:
        out["cond"] = _resolve_condition_refs(out["cond"], bindings, conn, player_id)
        return out
    if ctype == "asked_about" and isinstance(out.get("topic"), str) and out["topic"].startswith("$"):
        kws = _role_ask_keywords(conn, out["topic"], bindings)
        if len(kws) == 1:
            out["topic"] = kws[0]
            return out
        return {"type": "any", "conds": [{"type": "asked_about", "topic": k} for k in kws]}
    for field in ("person", "other", "fact", "ship", "contract", "subject"):
        val = out.get(field)
        if isinstance(val, str) and val.startswith("$") and val != "$player":
            out[field] = resolve_ref(val, bindings, player_id)
    return out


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

    def _person_satisfies_dependents(role_name: str, person_id: str) -> bool:
        trial = {role_name: {"type": "person", "id": person_id}}
        for dspec in person_grouped_specs:
            sel = str(dspec.get("from", ""))
            if not sel.startswith(f"${role_name}."):
                continue
            cid = _resolve_grouped_from(conn, sel, trial)
            if not cid:
                return False
            dreq = dspec.get("requires", {}) or {}
            plrow = next((p for p in all_places if p["id"] == cid), None)
            if plrow is None or not _matches_place_requires(plrow, dreq):
                return False
        return True

    def _person_candidates_for(spec: dict[str, Any]) -> list[str]:
        role_name = spec["role"]
        req = spec.get("requires", {}) or {}
        preferred = spec.get("cast") or spec.get("preferred")
        cands = [
            r["id"]
            for r in all_people
            if _matches_person_requires(r, req, conn) and _person_satisfies_dependents(role_name, r["id"])
        ]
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

    rendered_fact_jobs: list[tuple[str, str | None, str, dict[str, Any]]] = []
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
            bindings[role_name] = {"type": "fact", "id": new_fid}
            used_by_type["fact"].add(new_fid)
            rendered_fact_jobs.append((role_name, preferred, new_fid, fmeta))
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

    # Second pass: build rendered_fact_claims ONLY for legacy templates that lack explicit `role_claims`.
    if rendered_fact_jobs and not template.get("role_claims"):
        default_fact_to_new: dict[str, str] = {}
        for spec in fact_specs:
            pref_f = spec.get("cast") or spec.get("preferred")
            rn = spec["role"]
            if pref_f and rn in bindings:
                default_fact_to_new[str(pref_f)] = str(bindings[rn]["id"])

        default_person_to_new: dict[str, str] = {}
        default_first_name_to_new: dict[str, str] = {}
        for pr_role, def_pid in default_person_cast.items():
            if pr_role in bindings:
                new_pid = str(bindings[pr_role]["id"])
                default_person_to_new[str(def_pid)] = new_pid
                def_row = conn.execute("SELECT name FROM people WHERE id = ?", (def_pid,)).fetchone()
                new_row = conn.execute("SELECT name FROM people WHERE id = ?", (new_pid,)).fetchone()
                if def_row and new_row:
                    def_first = str(def_row["name"]).split()[0].lower()
                    new_first = str(new_row["name"]).split()[0].lower()
                    if def_first and new_first and def_first != new_first:
                        default_first_name_to_new[def_first] = new_first

        def _remap_guard(cond: Any) -> Any:
            if isinstance(cond, list):
                return [_remap_guard(c) for c in cond]
            if not isinstance(cond, dict):
                return cond
            out = dict(cond)
            ctype = out.get("type")
            if ctype == "any" and isinstance(out.get("conds"), list):
                remapped_conds: list[Any] = []
                for sub in out["conds"]:
                    rc = _remap_guard(sub)
                    remapped_conds.append(rc)
                    if isinstance(sub, dict) and sub.get("type") == "asked_about":
                        tok = str(sub.get("topic") or "").strip().lower()
                        if tok in default_first_name_to_new:
                            remapped_conds.append({"type": "asked_about", "topic": default_first_name_to_new[tok]})
                out["conds"] = remapped_conds
                return out
            if ctype == "not" and "cond" in out:
                out["cond"] = _remap_guard(out["cond"])
                return out
            if "person" in out and str(out["person"]) in default_person_to_new:
                out["person"] = default_person_to_new[str(out["person"])]
            if "other" in out and str(out["other"]) in default_person_to_new:
                out["other"] = default_person_to_new[str(out["other"])]
            if "fact" in out and str(out["fact"]) in default_fact_to_new:
                out["fact"] = default_fact_to_new[str(out["fact"])]
            return out

        def _combine_willing_when(base_ww: Any, topic_when: list[Any] | None) -> Any:
            if not topic_when:
                return base_ww
            combined: list[Any] = []
            if isinstance(base_ww, list):
                combined.extend(base_ww)
            elif isinstance(base_ww, dict):
                combined.append(base_ww)
            for tc in topic_when:
                if tc not in combined:
                    combined.append(tc)
            return combined

        for role_name, preferred, new_fid, fmeta in rendered_fact_jobs:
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
                        base_ww = json.loads(old_claim["willing_when_json"]) if old_claim["willing_when_json"] else None
                        topic_guard: list[Any] | None = None
                        def_person = conn.execute(
                            "SELECT topics_json FROM people WHERE id = ?",
                            (def_pid,),
                        ).fetchone()
                        if def_person is not None:
                            for t_entry in json.loads(def_person["topics_json"] or "[]"):
                                if t_entry.get("reveals") == preferred:
                                    tw = t_entry.get("when")
                                    if isinstance(tw, list) and tw and not all(
                                        isinstance(c, dict) and c.get("type") == "always" for c in tw
                                    ):
                                        topic_guard = _remap_guard(tw)
                                        break
                        eff_ww = _combine_willing_when(base_ww, topic_guard)
                        rendered_fact_claims.append({
                            "person_id": bindings[pr_role]["id"],
                            "fact_id": new_fid,
                            "source_type": old_claim["source_type"],
                            "belief": bool(old_claim["belief_bool"]) if old_claim["belief_bool"] is not None else fmeta["is_true"],
                            "keep_source_private": bool(old_claim["keep_source_private"]),
                            "willing_when": eff_ww,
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
        if attr == "berth_pay" and b["type"] == "ship":
            return _ship_berth_display(conn, b["id"])[0]
        if attr == "berth_weeks" and b["type"] == "ship":
            return _ship_berth_display(conn, b["id"])[1]
        if attr == "first_name" and b["type"] == "person":
            full = _display_name_for_binding(conn, b)
            parts = full.split()
            if len(parts) >= 2 and parts[0].lower() == "captain":
                return parts[1]
            return parts[0] if parts else full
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

    # Seed role-authored situation claims (`role_claims`) using ONE path for both default and recast casts!
    # Process direct sources first, then `told_by:$role` chains iteratively in topological order.
    pending_role_told: list[dict[str, Any]] = []
    for rc in template.get("role_claims", []):
        who_id = resolve_ref(rc["who"], bindings, player_id)
        fid = resolve_ref(rc["fact"], bindings, player_id)
        if conn.execute("SELECT 1 FROM facts WHERE id = ?", (fid,)).fetchone() is None:
            continue
        if conn.execute("SELECT 1 FROM people WHERE id = ?", (who_id,)).fetchone() is None:
            continue
        src = str(resolve_ref(rc.get("source", "personal"), bindings, player_id))
        ww = (
            _resolve_condition_refs(rc["willing_when"], bindings, conn, player_id)
            if rc.get("willing_when") is not None
            else None
        )
        learned_at = rc.get("learned_at")
        if learned_at:
            learned_at = format_sim_time(parse_sim_time(learned_at))
        entry_resolved = {
            "who_id": who_id,
            "fact_id": fid,
            "source": src,
            "belief": rc.get("belief"),
            "keep_source_private": bool(rc.get("keep_source_private", False)),
            "willing_when": ww,
            "learned_at": learned_at or sim_time,
        }
        if src.startswith("told_by:"):
            pending_role_told.append(entry_resolved)
        else:
            grant_claim(
                conn,
                event_log,
                sim_time=sim_time,
                person_id=who_id,
                fact_id=fid,
                source_type=src,
                belief=entry_resolved["belief"],
                keep_source_private=entry_resolved["keep_source_private"],
                willing_when=ww,
                visibility="system",
                learned_at=entry_resolved["learned_at"],
            )

    for _ in range(max(1, len(pending_role_told) + 1)):
        if not pending_role_told:
            break
        still_waiting: list[dict[str, Any]] = []
        progressed = False
        for item in pending_role_told:
            speaker = item["source"].split(":", 1)[1].strip()
            if person_knows(conn, speaker, item["fact_id"]):
                grant_claim(
                    conn,
                    event_log,
                    sim_time=sim_time,
                    person_id=item["who_id"],
                    fact_id=item["fact_id"],
                    source_type=item["source"],
                    belief=item["belief"],
                    keep_source_private=item["keep_source_private"],
                    willing_when=item["willing_when"],
                    visibility="system",
                    learned_at=item["learned_at"],
                )
                progressed = True
            else:
                still_waiting.append(item)
        pending_role_told = still_waiting
        if not progressed:
            break

    # Attach role-authored situation dialogue (`role_topics`) onto whoever fills each role!
    role_topics_map = template.get("role_topics") or {}
    if isinstance(role_topics_map, dict):
        for role_name, t_list in role_topics_map.items():
            if role_name not in bindings or not isinstance(t_list, list):
                continue
            target_pid = bindings[role_name]["id"]
            rendered_topics: list[dict[str, Any]] = []
            for t_entry in t_list:
                if not isinstance(t_entry, dict):
                    continue
                ask_out: list[str] = []
                for kw in t_entry.get("ask", []):
                    for expanded in _role_ask_keywords(conn, str(kw), bindings):
                        if expanded not in ask_out:
                            ask_out.append(expanded)
                rendered_topic: dict[str, Any] = {
                    "ask": ask_out,
                    "says": render_prose(str(t_entry.get("says", "")), bindings, conn, player_id),
                    "when": _resolve_condition_refs(
                        t_entry.get("when", [{"type": "always"}]),
                        bindings,
                        conn,
                        player_id,
                    ),
                    "reveals": (
                        resolve_ref(t_entry["reveals"], bindings, player_id)
                        if t_entry.get("reveals") is not None
                        else None
                    ),
                }
                if t_entry.get("conveys") is not None:
                    rendered_topic["conveys"] = render_prose(
                        str(t_entry["conveys"]), bindings, conn, player_id
                    )
                rendered_topics.append(rendered_topic)
            if rendered_topics:
                event_log.append(
                    sim_time=sim_time,
                    event_type="person_topics_added",
                    actor_id="system",
                    visibility="system",
                    payload={"person_id": target_pid, "situation_id": situation_id, "topics": rendered_topics},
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


def _record_unpaid_outcome_charge(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    obligation_id: str,
    payer_id: str,
    payee_id: str,
    amount: int,
    reason: str,
    status_reason: str,
    situation_id: str | None = None,
) -> None:
    """Record the unpaid portion of an authored outcome charge without extending credit to dead/broke accounts."""
    amt = int(amount)
    if amt <= 0:
        return
    oid = obligation_id
    suffix = 0
    while conn.execute("SELECT 1 FROM obligations WHERE id = ?", (oid,)).fetchone() is not None:
        suffix += 1
        oid = f"{obligation_id}:{suffix}"
    create_obligation(
        conn,
        event_log,
        sim_time=sim_time,
        obligation_id=oid,
        kind="unpaid_charge",
        payer_id=payer_id,
        payee_id=payee_id,
        amount=amt,
        due_kind="immediate",
        reason=reason,
        situation_id=situation_id,
    )
    event_log.append(
        sim_time=sim_time,
        event_type="obligation_status_changed",
        actor_id="system",
        visibility="system",
        payload={"obligation_id": oid, "status": "defaulted", "reason": status_reason},
    )


def run_outcome_effects(
    conn: sqlite3.Connection,
    event_log: EventLog,
    effects: list[dict[str, Any]],
    *,
    sim_time: str,
    situation_id: str | None,
    bindings: dict[str, dict[str, str]],
    player_id: str,
    origin: str = "world",
    stop_if_resolved: bool = False,
    scheduled_now_arrivals: bool = False,
    improvised: bool = False,
) -> None:
    """Execute an authored outcome's effects resiliently so shocks (dead/missing/broke actors) never jam the world.

    - Domain refusals (`RefusalError`) on a single sub-effect roll back only that sub-effect
      and log `outcome_effect_skipped`, allowing ship arrivals and situation resolutions to finish.
    - Structural/malformed errors (`KeyError`, `ValueError`, `TypeError`) still propagate so
      malformed queued events roll back atomically.
    """
    for eff_idx, eff in enumerate(effects):
        if stop_if_resolved and situation_id:
            cur_sit = conn.execute("SELECT resolved FROM situations WHERE id = ?", (situation_id,)).fetchone()
            if cur_sit and cur_sit["resolved"]:
                break
        eff_copy = dict(eff)
        if scheduled_now_arrivals and eff_copy.get("op") in ("ship_arrives", "arrive_ship") and eff_copy.get("after"):
            eff_copy["_scheduled_now"] = True
        sp_eff = f"sp_outcome_eff_{eff_idx}"
        conn.execute(f"SAVEPOINT {sp_eff}")
        try:
            execute_effect(
                conn,
                event_log,
                eff_copy,
                sim_time=sim_time,
                situation_id=situation_id,
                bindings=bindings,
                player_id=player_id,
                origin=origin,
                effect_ordinal=eff_idx,
                improvised=improvised,
                outcome_mode=True,
            )
            conn.execute(f"RELEASE SAVEPOINT {sp_eff}")
        except RefusalError as exc:
            conn.execute(f"ROLLBACK TO SAVEPOINT {sp_eff}")
            conn.execute(f"RELEASE SAVEPOINT {sp_eff}")
            event_log.append(
                sim_time=sim_time,
                event_type="outcome_effect_skipped",
                actor_id="system",
                visibility="system",
                payload={
                    "origin": origin,
                    "situation_id": situation_id,
                    "effect_ordinal": eff_idx,
                    "effect_type": _verb(eff_copy),
                    "reason": str(exc),
                },
            )
        except Exception:
            conn.execute(f"RELEASE SAVEPOINT {sp_eff}")
            raise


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
    outcome_mode: bool = False,
) -> None:
    """Execute one vocabulary effect through the append-only event log."""
    etype = _verb(effect)

    if etype in ("money_transfer", "transfer_money", "pay"):
        from_acc = resolve_ref(effect["from"], bindings, player_id)
        to_acc = resolve_ref(effect["to"], bindings, player_id)
        amt = int(effect["amount"])
        memo = render_prose(effect.get("memo") or effect.get("reason") or "Transfer", bindings, conn, player_id)
        allow_debt = bool(effect.get("allow_debt", effect.get("allow_default", False)))

        if outcome_mode:
            if amt <= 0 or from_acc == to_acc:
                return
            _auto_ensure_system_or_hold_account(conn, event_log, sim_time=sim_time, account_id=from_acc)
            _auto_ensure_system_or_hold_account(conn, event_log, sim_time=sim_time, account_id=to_acc)
            from_row = conn.execute(
                "SELECT id, balance, allow_negative FROM accounts WHERE id = ?",
                (from_acc,),
            ).fetchone()
            from_person = conn.execute(
                "SELECT status FROM people WHERE id = ?",
                (from_acc,),
            ).fetchone()
            if from_row is None:
                _record_unpaid_outcome_charge(
                    conn,
                    event_log,
                    sim_time=sim_time,
                    obligation_id=f"obl:unpaid:{origin}:{effect_ordinal}",
                    payer_id=from_acc,
                    payee_id=to_acc,
                    amount=amt,
                    reason=memo,
                    status_reason="payer_missing_account",
                    situation_id=situation_id,
                )
                return
            from_bal = int(from_row["balance"])
            is_non_living = from_person is not None and from_person["status"] != "alive"
            cannot_borrow = (
                is_non_living
                or not allow_debt
                or from_acc.startswith(("hold:", "escrow:"))
            )
            if from_bal < amt and not from_row["allow_negative"] and cannot_borrow:
                pay_now = max(0, min(from_bal, amt))
                if pay_now > 0:
                    _, ledger_seq = settle_estate_receivable(
                        conn,
                        event_log,
                        sim_time=sim_time,
                        from_account=from_acc,
                        original_payee_id=to_acc,
                        amount=pay_now,
                        description=memo,
                        entry_type="situation_transfer",
                        actor_id=from_acc,
                        allow_default=False,
                    )
                    reconcile_transfer_with_obligations(
                        conn,
                        event_log,
                        sim_time=sim_time,
                        from_account=from_acc,
                        to_account=to_acc,
                        amount=pay_now,
                        ledger_event_seq=ledger_seq,
                    )
                unpaid = amt - pay_now
                if unpaid > 0:
                    status_reason = (
                        f"payer_{from_person['status']}"
                        if is_non_living
                        else "insufficient_funds"
                    )
                    _record_unpaid_outcome_charge(
                        conn,
                        event_log,
                        sim_time=sim_time,
                        obligation_id=f"obl:unpaid:{origin}:{effect_ordinal}",
                        payer_id=from_acc,
                        payee_id=to_acc,
                        amount=unpaid,
                        reason=memo,
                        status_reason=status_reason,
                        situation_id=situation_id,
                    )
                return

        # Living NPC co-lender committing funds to a contract hold/escrow may bridge a short-term
        # till dip (e.g. after paying shift/parcel wages) through their merchant credit line.
        if (
            not allow_debt
            and not outcome_mode
            and from_acc != player_id
            and to_acc.startswith(("hold:", "escrow:"))
            and account_balance(conn, from_acc) < amt
            and can_npc_cover_hold_commitment(conn, from_acc, amt)
        ):
            allow_debt = True

        actual_to, ledger_seq = settle_estate_receivable(
            conn,
            event_log,
            sim_time=sim_time,
            from_account=from_acc,
            original_payee_id=to_acc,
            amount=amt,
            description=memo,
            entry_type="situation_transfer",
            actor_id=from_acc,
            allow_default=allow_debt,
        )
        if from_acc.startswith(("hold:", "escrow:")) and actual_to:
            settle_credit_line_from_cash(
                conn,
                event_log,
                sim_time=sim_time,
                account_id=actual_to,
                actor_id="system",
            )
        reconcile_transfer_with_obligations(
            conn,
            event_log,
            sim_time=sim_time,
            from_account=from_acc,
            to_account=to_acc,
            amount=amt,
            ledger_event_seq=ledger_seq,
        )
        return

    if etype == "contract_set":
        cid = resolve_ref(effect["contract"], bindings, player_id)
        status = str(effect["status"])
        parties_arg = (
            [resolve_ref(p, bindings, player_id) for p in effect["parties"]]
            if "parties" in effect and effect["parties"] is not None
            else None
        )
        if status in ("offered", "signed", "active"):
            check_parties = list(parties_arg or [])
            if not check_parties:
                ex_c = conn.execute("SELECT parties_json FROM contracts WHERE id = ?", (cid,)).fetchone()
                if ex_c and ex_c["parties_json"]:
                    check_parties = list(json.loads(ex_c["parties_json"]))
            for p_ref in check_parties:
                p_row = conn.execute("SELECT name, status FROM people WHERE id = ?", (p_ref,)).fetchone()
                if p_row is not None and p_row["status"] != "alive":
                    raise RefusalError(
                        f"Cannot establish that contract: a required party is {p_row['status']}."
                    )
        amount_arg = int(effect["amount"]) if "amount" in effect and effect["amount"] is not None else None
        terms_arg = (
            render_prose(effect["terms"], bindings, conn, player_id)
            if "terms" in effect and effect["terms"] is not None
            else None
        )
        apply_contract_set(
            conn,
            event_log,
            sim_time=sim_time,
            contract_id=cid,
            status=status,
            parties=parties_arg,
            amount=amount_arg,
            terms_text=terms_arg,
            situation_id=situation_id,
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
        row = conn.execute("SELECT * FROM contracts WHERE id = ?", (cid,)).fetchone()
        if row is not None and row["status"] == "available":
            ship_ref = row["contingent_on_ship_id"] or row["subject_id"]
            if ship_ref and "berth" in (row["contract_type"] or ""):
                book_ship_berth(
                    conn,
                    event_log,
                    sim_time=sim_time,
                    ship_id=ship_ref,
                    person_id=by,
                    contract_id=cid,
                    pay=int(row["amount"] or 0),
                    update_person_job=False,
                )
            event_log.append(
                sim_time=sim_time,
                event_type="contract_signed",
                actor_id=by,
                visibility="public",
                payload={"contract_id": cid, "signer_id": by},
            )
        else:
            sign_contract_now(conn, event_log, sim_time=sim_time, contract_id=cid, signer_id=by)
        return

    if etype == "contract_fulfill":
        cid = resolve_ref(effect["contract"], bindings, player_id)
        rate = float(effect.get("repayment_rate", 1.08))
        conn.execute("UPDATE contracts SET repayment_rate = ? WHERE id = ?", (rate, cid))
        return

    if etype == "contract_end":
        cid = resolve_ref(effect["contract"], bindings, player_id)
        status = effect.get("status", "fulfilled")
        apply_contract_set(
            conn,
            event_log,
            sim_time=sim_time,
            contract_id=cid,
            status=str(status),
            situation_id=situation_id,
        )
        return

    if etype in ("person_job", "person_changes_job", "change_job"):
        pid = resolve_ref(effect["person"], bindings, player_id)
        if outcome_mode:
            pr = conn.execute("SELECT status FROM people WHERE id = ?", (pid,)).fetchone()
            if pr is None or pr["status"] != "alive":
                return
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
        p_row = conn.execute("SELECT is_player, status FROM people WHERE id = ?", (pid,)).fetchone()
        if outcome_mode and (p_row is None or p_row["status"] != "alive"):
            return
        dest = resolve_ref(effect.get("to") or effect.get("place"), bindings, player_id)
        act = render_prose(effect.get("activity", "occupied"), bindings, conn, player_id)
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
        book_ship_berth(
            conn,
            event_log,
            sim_time=sim_time,
            ship_id=sid,
            person_id=pid,
            update_person_job=False,
        )
        return

    if etype == "person_leaves_crew":
        pid = resolve_ref(effect["person"], bindings, player_id)
        sid = resolve_ref(effect["ship"], bindings, player_id)
        remove_ship_crew(
            conn,
            event_log,
            sim_time=sim_time,
            ship_id=sid,
            person_id=pid,
            actor_id=pid,
            reason="left_crew",
        )
        return

    if etype == "person_dies":
        pid = resolve_ref(effect.get("who") or effect.get("person"), bindings, player_id)
        if outcome_mode:
            pr = conn.execute("SELECT status FROM people WHERE id = ?", (pid,)).fetchone()
            if pr is None or pr["status"] == "dead":
                return
        cause = render_prose(effect.get("cause") or effect.get("reason") or "died", bindings, conn, player_id)
        official_cause = effect.get("official_cause")
        if official_cause is not None:
            official_cause = render_prose(str(official_cause), bindings, conn, player_id)
        elif effect.get("cause_official"):
            official_cause = cause
        person_dies(conn, event_log, sim_time=sim_time, person_id=pid, cause=cause, official_cause=official_cause)
        return

    if etype == "person_status":
        pid = resolve_ref(effect["person"], bindings, player_id)
        status = str(effect["status"])
        if outcome_mode and status == "dead":
            pr = conn.execute("SELECT status FROM people WHERE id = ?", (pid,)).fetchone()
            if pr is None or pr["status"] == "dead":
                return
        set_person_life_status(
            conn,
            event_log,
            sim_time=sim_time,
            person_id=pid,
            status=status,
            reason=render_prose(effect.get("reason", status), bindings, conn, player_id),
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
        ship_grounds(conn, event_log, sim_time=sim_time, ship_id=sid)
        return

    if etype == "ship_status":
        sid = resolve_ref(effect["ship"], bindings, player_id)
        status = str(effect["status"])
        note = render_prose(effect["note"], bindings, conn, player_id) if effect.get("note") else None
        condition = str(effect["condition"]) if "condition" in effect else None
        set_ship_status(
            conn,
            event_log,
            sim_time=sim_time,
            ship_id=sid,
            status=status,
            note=note,
            condition=condition,
        )
        return

    if etype in ("ship_departs", "depart_ship"):
        sid = resolve_ref(effect["ship"], bindings, player_id)
        dur = effect.get("voyage_duration")
        expected_return = add_duration_spec(sim_time, dur) if dur else None
        ship_departs(
            conn,
            event_log,
            sim_time=sim_time,
            ship_id=sid,
            expected_return_at=expected_return,
            destination=effect.get("destination"),
        )
        return

    if etype in ("ship_arrives", "arrive_ship"):
        sid = resolve_ref(effect["ship"], bindings, player_id)
        berth = resolve_ref(effect.get("berth"), bindings, player_id)
        if effect.get("after") and not effect.get("_scheduled_now"):
            schedule_voyage_return(
                conn,
                event_log,
                sim_time=sim_time,
                ship_id=sid,
                after=effect["after"],
                berth_place_id=berth,
                situation_id=situation_id,
                bindings=bindings,
                repaired=bool(get_attribute(conn, sid, "seal_repaired", False)),
            )
            return
        condition = effect.get("condition", "nominal")
        ship_arrives(
            conn,
            event_log,
            sim_time=sim_time,
            ship_id=sid,
            berth_place_id=berth,
            condition=condition,
            status="arrived",
            outcome="returned",
            settle_obligations=bool(effect.get("settle_contracts", True)),
        )
        return

    if etype in ("ship_lost", "lose_ship"):
        sid = resolve_ref(effect["ship"], bindings, player_id)
        reason = render_prose(effect.get("reason", "Lost in transit"), bindings, conn, player_id)
        ship_is_lost(
            conn,
            event_log,
            sim_time=sim_time,
            ship_id=sid,
            reason=reason,
            outcome="overdue",
            default_contracts=bool(effect.get("default_contracts", True)),
        )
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
        from methuselah.gateways import change_trust

        person = resolve_ref(effect["person"], bindings, player_id)
        other = resolve_ref(effect["other"], bindings, player_id)
        delta = int(effect["delta"])
        note = render_prose(effect.get("note", ""), bindings, conn, player_id)
        change_trust(
            conn,
            event_log,
            sim_time=sim_time,
            npc_id=str(person),
            target_id=str(other),
            delta=delta,
            note=note,
            source="situation_effect",
        )
        return

    if etype == "schedule":
        due_time = add_duration_spec(sim_time, effect["after"])
        explicit_id = effect.get("id")
        if explicit_id:
            sched_id = str(explicit_id)
        else:
            base = f"sched:{origin}:{sim_time}"
            ordinal = int(effect_ordinal)
            sched_id = f"{base}:{ordinal:04d}"
            while conn.execute("SELECT 1 FROM due_events WHERE id = ?", (sched_id,)).fetchone() is not None:
                ordinal += 1
                sched_id = f"{base}:{ordinal:04d}"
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
        elif etype == "contract_set" and str(eff.get("status", "")) in ("signed", "active"):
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
    run_outcome_effects(
        conn,
        event_log,
        pressure.get("effects", []),
        sim_time=sim_time,
        situation_id=situation_id,
        bindings=bindings,
        player_id=player_id,
        origin=f"sit:{situation_id}:p:{pressure_index:04d}",
        stop_if_resolved=True,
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

    from methuselah.records import should_hold_npc_action
    hold_npc, _hold_reason = should_hold_npc_action(
        conn,
        situation_id=situation_id,
        template_id=str(sit["template_id"]),
        action_id=str(act.get("id") or ""),
        bindings=bindings,
    )
    if hold_npc:
        return False

    rule_id = f"npc-action:{act.get('id', action_index)}"
    event_log.append(
        sim_time=sim_time,
        event_type="situation_rule_fired",
        actor_id=who_id or "system",
        visibility="system",
        payload={"situation_id": situation_id, "rule_id": rule_id},
    )
    run_outcome_effects(
        conn,
        event_log,
        act.get("effects", []),
        sim_time=sim_time,
        situation_id=situation_id,
        bindings=bindings,
        player_id=player_id,
        origin=f"sit:{situation_id}:npc:{action_index:04d}",
    )

    evaluate_all_situations_resolutions(conn, event_log, sim_time=sim_time)
    return True


def fire_scheduled_effects(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    payload: dict[str, Any],
) -> bool:
    """Execute follow-on effects enqueued by a content `schedule` effect (even after resolution)."""
    if bool(payload.get("improvised", False)):
        raise RefusalError("Improvised scheduled effects are no longer supported")
    bindings = payload.get("bindings", {})
    origin_sit = payload.get("origin_situation_id")
    origin_id = payload.get("origin_id", f"sched:{origin_sit or 'world'}")
    # Use the player pinned at schedule time (never redirected to a later heir/arrival).
    player_id = payload.get("scheduled_player_id") or get_meta(conn, "player_id", "kash") or "kash"
    sit_row = (
        conn.execute("SELECT * FROM situations WHERE id = ?", (origin_sit,)).fetchone()
        if origin_sit
        else None
    )
    conds = payload.get("if", [])
    if conds and not evaluate_all_conditions(conn, conds, bindings=bindings, sit_row=sit_row, player_id=player_id):
        return False
    effects = payload.get("effects", [])
    run_outcome_effects(
        conn,
        event_log,
        effects,
        sim_time=sim_time,
        situation_id=origin_sit,
        bindings=bindings,
        player_id=player_id,
        origin=origin_id,
        improvised=False,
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

    # Execute effects resiliently (shocks like dead/missing/broke actors record unpaid charges instead of aborting)
    run_outcome_effects(
        conn,
        event_log,
        chosen.get("effects", []),
        sim_time=sim_time,
        situation_id=situation_id,
        bindings=bindings,
        player_id=player_id,
        origin=f"sit:{situation_id}:def:{outcome_id}",
        scheduled_now_arrivals=True,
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
            run_outcome_effects(
                conn,
                event_log,
                res.get("effects", []),
                sim_time=sim_time,
                situation_id=situation_id,
                bindings=bindings,
                player_id=player_id,
                origin=f"sit:{situation_id}:res:{res_id}",
            )
            sit = conn.execute("SELECT * FROM situations WHERE id = ?", (situation_id,)).fetchone()
            fired = set(json.loads(sit["fired_rules_json"]))
            continue

        summary = render_prose(res.get("summary", ""), bindings, conn, player_id)
        # Execute resolution effects resiliently (including any post-resolution `schedule` effects!)
        run_outcome_effects(
            conn,
            event_log,
            res.get("effects", []),
            sim_time=sim_time,
            situation_id=situation_id,
            bindings=bindings,
            player_id=player_id,
            origin=f"sit:{situation_id}:res:{res_id}",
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


def _lead_topic_matches_action(
    raised_topic: str,
    action: dict[str, Any],
    bindings: dict[str, dict[str, str]],
    conn: sqlite3.Connection,
    player_id: str,
) -> bool:
    """Return True if a substantive topic raised by the player points to this lead action.

    For lead actions whose target fact is hidden, a single casual everyday word (like 'yard',
    'repair', 'door', 'slate', 'clinic', 'mail') must NEVER prematurely expose the action.
    Require either:
      - naming a non-place bound entity of the target fact + >= 1 lead_topics hit, OR
      - matching a multi-word lead_topics phrase, OR
      - matching >= 2 distinct lead_topics terms.
    """
    from methuselah.knowledge import topic_matches

    topic_s = (raised_topic or "").strip()
    if not topic_s:
        return False
    target_facts = _extract_unlearned_target_facts(action.get("if", []), bindings, player_id)
    has_hidden_target = False
    target_entity_names: set[str] = set()
    place_ids = {str(r["id"]) for r in conn.execute("SELECT id FROM places").fetchall()}
    for fid in target_facts:
        frow = conn.execute("SELECT visibility, about_json FROM facts WHERE id = ?", (fid,)).fetchone()
        if frow is None:
            continue
        if str(frow["visibility"]) == "hidden":
            has_hidden_target = True
        try:
            about_ids = json.loads(frow["about_json"] or "[]")
        except (ValueError, TypeError):
            about_ids = []
        for aid in about_ids:
            aid_s = str(aid)
            if aid_s in place_ids:
                continue
            prow = conn.execute("SELECT name FROM people WHERE id = ?", (aid_s,)).fetchone()
            if prow is not None and prow["name"]:
                target_entity_names.add(str(prow["name"]).strip().lower())
                for pt in re.findall(r"[a-z]+", str(prow["name"]).lower()):
                    if len(pt) >= 3 and pt not in ("captain", "the", "and"):
                        target_entity_names.add(pt)
            else:
                srow = conn.execute("SELECT name FROM ships WHERE id = ?", (aid_s,)).fetchone()
                if srow is not None and srow["name"]:
                    target_entity_names.add(str(srow["name"]).strip().lower())
                else:
                    target_entity_names.add(aid_s.lower().replace("-", " "))
    # Also include non-place object bindings (e.g. kestrel-4)
    for b in bindings.values():
        if isinstance(b, dict) and b.get("type") in ("ship", "object") and b.get("id"):
            target_entity_names.add(str(b["id"]).lower().replace("-", " "))
            if b.get("label"):
                lbl = str(b["label"]).lower()
                if len(lbl.split()) <= 3:
                    target_entity_names.add(lbl)

    lead_topics = action.get("lead_topics")
    if isinstance(lead_topics, list) and lead_topics:
        rendered_lts = [
            render_prose(str(lt), bindings, conn, player_id).strip().lower()
            for lt in lead_topics
            if str(lt).strip()
        ]
        if not has_hidden_target:
            return any(topic_matches(lt, topic_s) for lt in rendered_lts)

        # Hidden target: match LITERALLY against topic_s (no synonym double-counting where one word
        # like 'filings' hits both 'filing' and 'docket' or 'quote' hits both 'quote' and 'estimate').
        topic_low = topic_s.lower().replace("-", " ").replace("_", " ")

        def _literal_hit(term: str) -> bool:
            t = term.replace("-", " ").replace("_", " ").strip()
            if not t:
                return False
            if " " in t:
                return bool(re.search(rf"\b{re.escape(t)}\b", topic_low))
            stem = t[:-1] if (len(t) >= 4 and t.endswith("s")) else t
            return bool(re.search(rf"\b{re.escape(stem)}(?:s|es|ed|ing)?\b", topic_low))

        literal_hits = [lt for lt in rendered_lts if _literal_hit(lt)]
        if not literal_hits:
            return False
        # Distinct multi-word lead phrase (excluding generic 'repair quote' which is handled by entity check)
        if any(" " in lt and lt != "repair quote" for lt in literal_hits):
            return True
        if len(set(literal_hits)) >= 2:
            return True
        if any(en and re.search(rf"\b{re.escape(en.replace('-', ' '))}\b", topic_low) for en in target_entity_names):
            return True
        return False

    # Fallback for custom/fixture actions without explicit lead_topics: require matching
    # substantive non-generic subject words from the action id/label (excluding person/place names).
    generic = {
        "talk", "ask", "question", "check", "pull", "press", "inspect", "read", "look",
        "about", "with", "from", "into", "their", "there", "where", "when", "what",
        "public", "file", "files", "open", "work", "here", "person", "place",
    }
    excluded_words: set[str] = set()
    for role_val in bindings.values():
        if isinstance(role_val, dict) and role_val.get("type") in ("person", "place"):
            lbl = str(role_val.get("label") or role_val.get("id") or "").lower()
            excluded_words.update(re.findall(r"[a-z0-9]+", lbl))
    label = render_prose(str(action.get("label") or action.get("id") or ""), bindings, conn, player_id)
    subj_words = [
        w
        for w in re.findall(r"[a-z0-9]+", f"{action.get('id', '')} {label}".lower())
        if len(w) >= 4 and w not in generic and w not in excluded_words
    ]
    return any(topic_matches(w, topic_s) for w in set(subj_words))


def is_lead_pointed(
    conn: sqlite3.Connection,
    *,
    action: dict[str, Any],
    bindings: dict[str, dict[str, str]],
    player_id: str,
    place_id: str,
) -> bool:
    """Check whether a trace seen, fact learned, or topic raised has pointed the player to this lead.

    Greeting someone or knowing a place exists is NEVER enough.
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
    at_id = resolve_ref(action.get("at"), bindings, player_id) if action.get("at") else None

    if action["id"] in pointed:
        return True
    for fid in target_facts:
        if f"fact:{fid}" in pointed or fid in pointed:
            return True

    # Check if any topic the player explicitly raised in conversation points to this lead
    for key in pointed:
        if key.startswith("topic:"):
            raised = key[len("topic:") :].strip()
            if raised and _lead_topic_matches_action(raised, action, bindings, conn, player_id):
                return True

    # Check if any notice the player physically observed at this place points to this lead
    # (e.g. watching the crew eat on credit at Wanjiru's Counter at 08:20 points to check-counter-slate).
    obs_rows = conn.execute(
        """
        SELECT payload_json FROM events
        WHERE event_type = ? AND actor_id = ? AND location_id = ?
        """,
        ("notice_observed", player_id, place_id),
    ).fetchall()
    for obs in obs_rows:
        try:
            op = json.loads(obs["payload_json"])
        except (ValueError, TypeError):
            continue
        obs_text = f"{op.get('title') or ''} {op.get('text') or ''}".strip()
        if obs_text and _lead_topic_matches_action(obs_text, action, bindings, conn, player_id):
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

    # Check if the player learned a related fact pointing to this lead's target entity:
    # - A hidden situation fact that shares a non-place entity AND either shares this action's
    #   place/person OR whose summary matches this action's lead topics, OR
    # - A ship-related fact that shares both the ship and this action's place (e.g. inspection claim -> port filing).
    # Learning a public berth advertisement or an unrelated crew tab MUST NOT prematurely expose
    # repair-yard quote leads or other unpointed hidden actions.
    place_ids = {str(r["id"]) for r in conn.execute("SELECT id FROM places").fetchall()}
    ship_ids = {str(r["id"]) for r in conn.execute("SELECT id FROM ships").fetchall()}
    with_id = resolve_ref(action.get("with"), bindings, player_id) if action.get("with") else None
    situation_fact_ids = {
        str(b["id"])
        for b in bindings.values()
        if isinstance(b, dict) and b.get("type") == "fact" and b.get("id")
    }
    target_non_place_about: set[str] = set()
    for fid in target_facts:
        frow = conn.execute("SELECT about_json FROM facts WHERE id = ?", (fid,)).fetchone()
        if frow is not None:
            target_non_place_about.update(set(json.loads(frow["about_json"])) - place_ids)

    if target_non_place_about:
        known_rows = conn.execute(
            """
            SELECT c.fact_id, f.about_json, f.summary, f.visibility FROM knowledge_claims c
            JOIN facts f ON f.id = c.fact_id
            WHERE c.person_id = ?
            """,
            (player_id,),
        ).fetchall()
        for kr in known_rows:
            fid = str(kr["fact_id"])
            full_about = set(json.loads(kr["about_json"]))
            non_place_about = full_about - place_ids
            if fid in situation_fact_ids and (non_place_about & target_non_place_about):
                if at_id and at_id in full_about:
                    return True
                if with_id and with_id in full_about:
                    return True
                if str(kr["visibility"]) == "hidden":
                    fsum = str(kr["summary"] or "").strip()
                    if fsum and _lead_topic_matches_action(fsum, action, bindings, conn, player_id):
                        return True
                    # A hidden mechanical/inspection/readings fact about the same ship points to the
                    # ship's other mechanical leads (e.g. pressurized filing -> yard quote), whereas
                    # an unrelated financial crew-tab fact does NOT prematurely expose the yard quote.
                    if (non_place_about & ship_ids & target_non_place_about) and re.search(
                        r"\b(?:seal|door|leak|inspection|pressuriz\w*|vacuum|readings|quote|gasket|silence)\b",
                        fsum,
                        re.IGNORECASE,
                    ):
                        return True
            if at_id and at_id in full_about and (non_place_about & ship_ids & target_non_place_about):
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
    # A dead or missing person cannot sign a contract, join a crew, or take a job.
    for pid in _pressure_actors_for_npc_check(conn, action.get("effects", []), bindings, player_id):
        p_row = conn.execute("SELECT status FROM people WHERE id = ?", (pid,)).fetchone()
        if p_row is None or p_row["status"] != "alive":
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
    # 2. Label/ID substring or normalized token overlap (never search hidden refusal prose!)
    q_words = _normalize_action_tokens(q_low)
    best: tuple[int, sqlite3.Row, dict[str, Any], dict[str, dict[str, str]]] | None = None
    for sit in rows:
        template = json.loads(sit["template_json"])
        bindings = json.loads(sit["bindings_json"])
        for act in template.get("actions", []):
            if act.get("npc"):
                continue
            label = render_prose(act.get("label", act["id"]), bindings, conn, player_id).lower()
            at_id = resolve_ref(act.get("at"), bindings, player_id) if act.get("at") else None
            score = 0
            if q_low in label or label in q_low:
                score = 100
            elif q_words:
                hay_words = _normalize_action_tokens(f"{act.get('id', '')} {label}")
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
