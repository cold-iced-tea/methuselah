"""Structural AST and behavioral tests for the five central engine gateways (Eighth review).

Reads every Python module under `methuselah/` and fails immediately if any module bypasses:
  1. Spending the player's hours (`spend_player_hours`)
  2. Changing trust (`change_trust`)
  3. Paying or charging someone (`pay_or_charge` / `post_balanced_ledger`)
  4. Acting in a person's name (`require_acting_person` / `resolve_acting_official`)
  5. Open-thing lifecycle registration (`OPEN_THING_LIFECYCLES` for death, departure, takeover)
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
import re
import sqlite3
import tempfile
import unittest

from methuselah.engine import Engine
from methuselah.friendship import DAILY_TRUST_GAIN_CAP
from methuselah.gateways import (
    DeclaredNoop,
    ENGINE_COMMAND_LOCATION_POLICY,
    OPEN_THING_LIFECYCLES,
    OpenThingLifecycle,
    SHIP_ARRIVAL_EVENT_KINDS,
    SHIP_DEPARTURE_EVENT_KINDS,
    change_trust,
    ensure_all_lifecycles_registered,
    pay_or_charge,
    registered_due_event_kinds,
    registered_open_thing_tables,
    require_acting_person,
    resolve_acting_official,
)
from methuselah.ledger import account_balance
from methuselah.operations import RefusalError
from methuselah.transitions import person_dies
from methuselah.world import shortest_path

REPO_ROOT = Path(__file__).resolve().parents[2]
METHUSELAH_DIR = REPO_ROOT / "methuselah"
CONTENT_DIR = REPO_ROOT / "content"


def _walk_to(eng: Engine, dest: str) -> None:
    cur = eng.scene()["place"]["id"]
    if cur == dest:
        return
    sp = shortest_path(eng.conn, cur, dest)
    assert sp is not None, f"No path from {cur} to {dest}"
    for hop in sp[1][1:]:
        eng.move(hop)


def _iter_source_modules(*, include_soak: bool = False) -> list[tuple[str, Path, ast.AST]]:
    out: list[tuple[str, Path, ast.AST]] = []
    for path in sorted(METHUSELAH_DIR.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        out.append((path.stem, path, tree))
    if include_soak:
        soak_path = REPO_ROOT / "tools" / "soak.py"
        if soak_path.is_file():
            out.append(("soak", soak_path, ast.parse(soak_path.read_text(encoding="utf-8"), filename=str(soak_path))))
    return out


def _event_type_kwarg(node: ast.Call) -> str | None:
    for kw in node.keywords:
        if kw.arg == "event_type" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
            return kw.value.value
    return None


def _call_name(node: ast.Call) -> str:
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return ""


def _is_trivial_noop_callable(fn: object) -> bool:
    """Return True if a non-DeclaredNoop callable is a dummy lambda/function returning None."""
    if not callable(fn) or isinstance(fn, DeclaredNoop):
        return False
    code = getattr(fn, "__code__", None)
    if code is None:
        return False
    # Bytecode of `def f(*a, **k): return None` / `lambda *a, **k: None` has only None in co_consts and no names/attrs
    if code.co_names == () and code.co_freevars == () and code.co_consts in ((None,), (code.co_consts[0], None)):
        if len(code.co_consts) == 1 and code.co_consts[0] is None:
            return True
    return False


# Explicit, narrow allowlist for callers that legitimately pass `check_body=False` to `spend_player_hours`.
ALLOWED_CHECK_BODY_FALSE_CALLERS: frozenset[tuple[str, str]] = frozenset({
    ("engine", "_execute_move_in_tx"),  # Short station walk; commitments_at_risk / shift-leave handled separately
    ("engine", "talk"),                 # 1-minute conversation turn
    ("engine", "show_fact"),            # 2-minute showing of a document/fact
    ("engine", "job_work"),             # Shift already ran assert_body_available_for_activity before starting
    ("engine", "confirm"),              # 15-minute counter meal eaten on pay confirm
})


def check_time_advance_invariants(
    modules: list[tuple[str, Path, ast.AST]],
) -> list[str]:
    """Check time-advance, check_body=False allowlist, and single departure/arrival kind constants."""
    allowed_advance_to_engine_funcs = {"_sync_real_clock_if_needed", "wait", "_advance_to"}
    violations: list[str] = []

    def _walk_functions(tree: ast.AST) -> list[tuple[str, ast.FunctionDef]]:
        fns: list[tuple[str, ast.FunctionDef]] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                fns.append((node.name, node))
        return fns

    for mod, path, tree in modules:
        # 1. Direct event_type='time_advanced' ban
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                if _event_type_kwarg(node) == "time_advanced" and mod not in ("time_flow",):
                    violations.append(f"{path.name}:{node.lineno} emits event_type='time_advanced' directly")

        # 2. Direct _advance_to CALL OR ATTRIBUTE REFERENCE ban (catches `advance_fn=self._advance_to`!)
        if mod != "gateways":
            if mod == "engine":
                for cls in (n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)):
                    for item in cls.body:
                        if isinstance(item, ast.FunctionDef) and item.name not in allowed_advance_to_engine_funcs:
                            for sub in ast.walk(item):
                                if isinstance(sub, ast.Attribute) and sub.attr == "_advance_to":
                                    violations.append(
                                        f"{path.name}:{sub.lineno} ({item.name}) references _advance_to directly instead of spend_player_hours"
                                    )
            else:
                for node in ast.walk(tree):
                    if isinstance(node, ast.Attribute) and node.attr == "_advance_to":
                        violations.append(
                            f"{path.name}:{node.lineno} references _advance_to directly instead of spend_player_hours"
                        )
                    elif isinstance(node, ast.Call) and _call_name(node) == "_advance_to":
                        violations.append(
                            f"{path.name}:{node.lineno} calls _advance_to directly instead of spend_player_hours"
                        )

        # 3. `spend_player_hours(..., check_body=False)` allowlist enforcement
        if mod != "gateways":
            for fn_name, fn_node in _walk_functions(tree):
                for sub in ast.walk(fn_node):
                    if isinstance(sub, ast.Call) and _call_name(sub) == "spend_player_hours":
                        for kw in sub.keywords:
                            if kw.arg == "check_body" and isinstance(kw.value, ast.Constant) and kw.value.value is False:
                                if (mod, fn_name) not in ALLOWED_CHECK_BODY_FALSE_CALLERS:
                                    violations.append(
                                        f"{path.name}:{sub.lineno} ({fn_name}) passes check_body=False outside allowlist"
                                    )

        # 4. Single departure/arrival kind constant enforcement
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                s = node.value
                if re.search(r"(?<![a-zA-Z0-9_])voyage_depart(?![a-zA-Z0-9_])", s):
                    violations.append(
                        f"{path.name}:{node.lineno} contains misspelled departure kind literal 'voyage_depart'"
                    )
                if mod != "gateways":
                    # Ban hardcoded SQL `IN (...)` listing multiple ship_*_depart or ship_*_arrive kinds
                    dep_hits = [k for k in SHIP_DEPARTURE_EVENT_KINDS if k in s]
                    arr_hits = [k for k in SHIP_ARRIVAL_EVENT_KINDS if k in s]
                    if len(dep_hits) >= 2:
                        violations.append(
                            f"{path.name}:{node.lineno} hardcodes multiple departure kinds {dep_hits} instead of SHIP_DEPARTURE_EVENT_KINDS"
                        )
                    if len(arr_hits) >= 2:
                        violations.append(
                            f"{path.name}:{node.lineno} hardcodes multiple arrival kinds {arr_hits} instead of SHIP_ARRIVAL_EVENT_KINDS"
                        )
            elif mod != "gateways" and isinstance(node, (ast.Tuple, ast.List, ast.Set)):
                str_elems = {
                    e.value for e in node.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)
                }
                dep_in = sorted(str_elems & set(SHIP_DEPARTURE_EVENT_KINDS))
                arr_in = sorted(str_elems & set(SHIP_ARRIVAL_EVENT_KINDS))
                if len(dep_in) >= 2:
                    violations.append(
                        f"{path.name}:{node.lineno} hardcodes departure-kind collection {dep_in} instead of SHIP_DEPARTURE_EVENT_KINDS"
                    )
                if len(arr_in) >= 2:
                    violations.append(
                        f"{path.name}:{node.lineno} hardcodes arrival-kind collection {arr_in} instead of SHIP_ARRIVAL_EVENT_KINDS"
                    )

        # 5. Mandatory readers of SHIP_DEPARTURE_EVENT_KINDS
        required_dep_readers = {
            "skills": {"assert_body_available_for_activity"},
            "time_flow": {"active_commitments_summary", "commitments_at_risk"},
        }
        if mod in required_dep_readers:
            fn_map = {name: node for name, node in _walk_functions(tree)}
            for req_fn in sorted(required_dep_readers[mod]):
                fnode = fn_map.get(req_fn)
                if fnode is None:
                    violations.append(f"{path.name} missing required function {req_fn}")
                    continue
                names_used = {n.id for n in ast.walk(fnode) if isinstance(n, ast.Name)}
                if "SHIP_DEPARTURE_EVENT_KINDS" not in names_used:
                    violations.append(
                        f"{path.name}:{fnode.lineno} ({req_fn}) does not read SHIP_DEPARTURE_EVENT_KINDS from methuselah.gateways"
                    )

    return violations


def check_acting_person_invariants(
    modules: list[tuple[str, Path, ast.AST]],
) -> list[str]:
    """Per-function check that official-acting functions route through acting-person gateways and never hardcode dead-official prose."""
    required_fn_calls: dict[tuple[str, str], set[str]] = {
        ("salvage", "validate_yard_strip"): {"require_acting_person", "assert_on_station_for_action"},
        ("salvage", "execute_yard_strip"): {"require_acting_person"},
        ("salvage", "validate_launch_run"): {"require_acting_person", "assert_on_station_for_action"},
        ("salvage", "execute_decide_find"): {"sanitize_official_prose"},
        ("salvage", "execute_return_from_wreck"): {"resolve_acting_official", "sanitize_official_prose"},
        ("records", "_fire_cargo_seal_stage"): {"resolve_acting_official"},
        ("records", "_fire_claim_sale_stage"): {"resolve_acting_official"},
        ("appointments", "go_to_appointment"): {"require_acting_person", "assert_on_station_for_action"},
        ("lives", "resolve_life_turn_choice"): {"require_acting_person"},
        ("courses", "enroll_in_course"): {"require_acting_person", "assert_on_station_for_action"},
        ("skills", "start_apprenticeship"): {"require_acting_person", "assert_on_station_for_action"},
        ("skills", "run_apprenticeship_training"): {"require_acting_person"},
    }
    forbidden_official_prose_patterns = (
        re.compile(r"\bNaomi\s+Keller\s+logs\b", re.IGNORECASE),
        re.compile(r"\bFarid\s+Mensah\s+(?:logs|whistles|registers)\b", re.IGNORECASE),
        re.compile(r"\bTomas\s+Vermeer\s+logs\b", re.IGNORECASE),
        re.compile(r"\bPetra\s+Solis\s+logs\b", re.IGNORECASE),
    )

    mod_map = {mod: (path, tree) for mod, path, tree in modules}
    violations: list[str] = []

    for (mod, fn_name), needed_calls in sorted(required_fn_calls.items()):
        if mod not in mod_map:
            violations.append(f"Module {mod}.py missing")
            continue
        path, tree = mod_map[mod]
        fnode = next((n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == fn_name), None)
        if fnode is None:
            violations.append(f"{path.name} missing required function {fn_name}")
            continue
        called = {_call_name(n) for n in ast.walk(fnode) if isinstance(n, ast.Call)}
        for req in sorted(needed_calls):
            if req not in called:
                violations.append(f"{path.name}:{fnode.lineno} ({fn_name}) does not call {req}")

    # Verify recap.extract_agreed_talk_plans checks resident liveness (`status != 'alive'`)
    if "recap" in mod_map:
        rpath, rtree = mod_map["recap"]
        fnode = next(
            (n for n in ast.walk(rtree) if isinstance(n, ast.FunctionDef) and n.name == "extract_agreed_talk_plans"),
            None,
        )
        if fnode is None:
            violations.append("recap.py missing extract_agreed_talk_plans")
        else:
            consts = {n.value for n in ast.walk(fnode) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
            if "alive" not in consts or not any("status" in c for c in consts):
                violations.append(
                    f"{rpath.name}:{fnode.lineno} (extract_agreed_talk_plans) does not filter out non-living residents"
                )

    # Verify no prose-producing module outside gateways.py hardcodes named officials acting directly
    for mod in ("salvage", "records", "boards", "recap"):
        if mod not in mod_map:
            continue
        path, tree = mod_map[mod]
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                for pat in forbidden_official_prose_patterns:
                    if pat.search(node.value):
                        violations.append(
                            f"{path.name}:{node.lineno} hardcodes named official acting directly: {node.value!r}"
                        )

    return violations


def check_open_thing_registry_invariants(
    modules: list[tuple[str, Path, ast.AST]],
    db_src: str,
    lifecycles: dict[str, OpenThingLifecycle],
) -> list[str]:
    """Verify every status table, every scheduled due_event kind, and attribute/exchange open state is registered
    with real handlers or explicitly justified DeclaredNoop reasons."""
    violations: list[str] = []

    # 1. Every DB table with a `status` column (excluding non-open entity/archive tables)
    tables_with_status: set[str] = set()
    for m in re.finditer(r"CREATE TABLE IF NOT EXISTS (\w+)\s*\((.*?)\);", db_src, re.S):
        tbl, body = m.group(1), m.group(2)
        if re.search(r"\bstatus\b", body):
            tables_with_status.add(tbl)
    non_open_entity_tables = {"people", "ships", "situations", "due_events", "certificates"}
    expected_tables = (tables_with_status - non_open_entity_tables) | {
        "public_record_update",
        "lodging_and_living",
        "salvage_post_return_grant",
        "board_claims",
        "agreed_talk_plans",
    }
    reg_tables = {e.table_or_kind for e in lifecycles.values()}
    for missing_tbl in sorted(expected_tables - reg_tables):
        violations.append(f"Open stateful table/state '{missing_tbl}' is missing from OPEN_THING_LIFECYCLES")

    # 2. Every `schedule_due_event(..., kind=...)` literal across methuselah/*.py
    scheduled_kinds: set[str] = set()
    for _mod, _path, tree in modules:
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and _call_name(node) == "schedule_due_event":
                for kw in node.keywords:
                    if kw.arg == "kind" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                        scheduled_kinds.add(kw.value.value)
    reg_due_kinds: set[str] = set()
    for entry in lifecycles.values():
        reg_due_kinds.update(entry.covered_due_kinds)
    for missing_kind in sorted(scheduled_kinds - reg_due_kinds):
        violations.append(
            f"Scheduled due_event kind '{missing_kind}' is not covered by any entry in OPEN_THING_LIFECYCLES"
        )

    # 3. Forbid bare `_noop_lifecycle` in gateways.py source
    for mod, path, tree in modules:
        if mod == "gateways":
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef) and node.name == "_noop_lifecycle":
                    violations.append(f"{path.name}:{node.lineno} still defines bare _noop_lifecycle")

    # 4. Every registered handler must be either a real non-trivial handler OR an explicit DeclaredNoop(reason>=15)
    must_have_real_on_death = {
        "salvage_runs",
        "salvage_tickets",
        "salvage_post_return_grant",
        "jobs",
        "promises",
        "resident_life_turns",
        "course_enrollments",
        "apprenticeships",
        "public_record_update",
        "lodging_and_living",
        "person_requests",
        "proposals",
    }
    for name, entry in sorted(lifecycles.items()):
        for slot_name in ("on_death", "on_departure", "on_takeover"):
            fn = getattr(entry, slot_name)
            if not callable(fn):
                violations.append(f"OPEN_THING_LIFECYCLES['{name}'].{slot_name} is not callable")
            elif isinstance(fn, DeclaredNoop):
                if len(fn.reason.strip()) < 15:
                    violations.append(f"OPEN_THING_LIFECYCLES['{name}'].{slot_name} DeclaredNoop reason too short")
            elif _is_trivial_noop_callable(fn):
                violations.append(
                    f"OPEN_THING_LIFECYCLES['{name}'].{slot_name} is an undeclared no-op; use no_op_lifecycle(reason=...)"
                )
        if name in must_have_real_on_death and isinstance(entry.on_death, DeclaredNoop):
            violations.append(
                f"OPEN_THING_LIFECYCLES['{name}'].on_death cannot be DeclaredNoop; it must actively settle or close on death"
            )

    return violations


def check_engine_command_location_policy(
    engine_tree: ast.AST,
    salvage_tree: ast.AST,
    policy: dict[str, tuple[str, str]],
) -> list[str]:
    """Verify every public Engine command is classified in ENGINE_COMMAND_LOCATION_POLICY and every station_only
    command enforces assert_on_station_for_action."""
    valid_policies = {"station_only", "salvage_only", "any_location", "meta_or_readonly"}
    violations: list[str] = []

    engine_cls = next((n for n in ast.walk(engine_tree) if isinstance(n, ast.ClassDef) and n.name == "Engine"), None)
    if engine_cls is None:
        return ["Engine class not found in methuselah/engine.py"]

    public_methods: dict[str, ast.FunctionDef] = {
        item.name: item
        for item in engine_cls.body
        if isinstance(item, ast.FunctionDef) and not item.name.startswith("_")
    }
    salvage_fns: dict[str, ast.FunctionDef] = {
        item.name: item for item in ast.walk(salvage_tree) if isinstance(item, ast.FunctionDef)
    }

    for mname in sorted(set(public_methods) - set(policy)):
        violations.append(f"Public Engine method '{mname}' is not classified in ENGINE_COMMAND_LOCATION_POLICY")
    for pname in sorted(set(policy) - set(public_methods)):
        violations.append(f"ENGINE_COMMAND_LOCATION_POLICY contains unknown Engine method '{pname}'")

    for mname, (kind, reason) in sorted(policy.items()):
        if kind not in valid_policies:
            violations.append(f"ENGINE_COMMAND_LOCATION_POLICY['{mname}'] has invalid policy {kind!r}")
        if not isinstance(reason, str) or len(reason.strip()) < 10:
            violations.append(f"ENGINE_COMMAND_LOCATION_POLICY['{mname}'] needs a clear reason (>=10 chars)")
        if kind == "station_only" and mname in public_methods:
            mnode = public_methods[mname]
            direct_calls = {_call_name(n) for n in ast.walk(mnode) if isinstance(n, ast.Call)}
            has_guard = "assert_on_station_for_action" in direct_calls
            if not has_guard:
                # Allow 1-hop delegation to a salvage_mod helper that itself calls assert_on_station_for_action
                for sub in ast.walk(mnode):
                    if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute):
                        if isinstance(sub.func.value, ast.Name) and sub.func.value.id == "salvage_mod":
                            target_fn = salvage_fns.get(sub.func.attr)
                            if target_fn is not None:
                                sub_calls = {_call_name(c) for c in ast.walk(target_fn) if isinstance(c, ast.Call)}
                                if "assert_on_station_for_action" in sub_calls:
                                    has_guard = True
                                    break
            if not has_guard:
                violations.append(
                    f"Engine.{mname} is classified 'station_only' but does not enforce assert_on_station_for_action"
                )

    return violations


class TestGatewayStructuralInvariants(unittest.TestCase):
    """Tightened static AST enforcement that no module bypasses the five gateways or location policies."""

    def test_structural_no_direct_time_advance_bypass(self) -> None:
        """Tightened: catches _advance_to calls AND bound-method references, unauthorized check_body=False,
        and any partial/hardcoded ship departure or arrival kind lists."""
        violations = check_time_advance_invariants(_iter_source_modules(include_soak=True))
        self.assertEqual(violations, [], "Direct time-advance / departure-kind bypasses found:\n" + "\n".join(violations))

    def test_structural_no_direct_trust_mutation_bypass(self) -> None:
        """Only gateways.py and friendship.py may emit event_type='relationship_updated' or call apply_capped_trust_gain."""
        allowed_trust_emitters = {"gateways", "friendship"}
        violations: list[str] = []

        for mod, path, tree in _iter_source_modules():
            if mod in allowed_trust_emitters:
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    et = _event_type_kwarg(node)
                    if et == "relationship_updated":
                        violations.append(
                            f"{path.name}:{node.lineno} emits event_type='relationship_updated' directly instead of change_trust"
                        )
                    if _call_name(node) == "apply_capped_trust_gain":
                        violations.append(
                            f"{path.name}:{node.lineno} calls apply_capped_trust_gain directly instead of change_trust"
                        )

        self.assertEqual(violations, [], "Direct trust-mutation bypasses found:\n" + "\n".join(violations))

    def test_structural_no_direct_ledger_or_transfer_money_bypass(self) -> None:
        """Only operations.py and gateways.py may emit event_type='ledger_posted' or call transfer_money directly."""
        allowed_money_mods = {"operations", "gateways"}
        violations: list[str] = []

        for mod, path, tree in _iter_source_modules():
            if mod in allowed_money_mods:
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    et = _event_type_kwarg(node)
                    if et == "ledger_posted":
                        violations.append(
                            f"{path.name}:{node.lineno} emits event_type='ledger_posted' directly instead of pay_or_charge/post_balanced_ledger"
                        )
                    if _call_name(node) == "transfer_money":
                        violations.append(
                            f"{path.name}:{node.lineno} calls transfer_money directly instead of pay_or_charge"
                        )

        self.assertEqual(violations, [], "Direct money/ledger bypasses found:\n" + "\n".join(violations))

    def test_structural_acting_person_gateway_used_by_official_modules(self) -> None:
        """Tightened: inspects each official-acting function individually (not module-wide), checks recap liveness,
        and bans hardcoded named-official action prose."""
        violations = check_acting_person_invariants(_iter_source_modules())
        self.assertEqual(violations, [], "Missing acting-person gateway checks:\n" + "\n".join(violations))

    def test_structural_every_open_thing_table_is_registered_for_death_departure_takeover(self) -> None:
        """Tightened: scans DB status tables, ALL scheduled due_event kinds, and attribute/exchange open state;
        forbids undeclared no-ops and requires DeclaredNoop(reason=...) for every intentional no-op."""
        ensure_all_lifecycles_registered()
        db_src = (METHUSELAH_DIR / "db.py").read_text(encoding="utf-8")
        violations = check_open_thing_registry_invariants(
            _iter_source_modules(), db_src, OPEN_THING_LIFECYCLES
        )
        self.assertEqual(violations, [], "Open-thing lifecycle violations:\n" + "\n".join(violations))

    def test_structural_every_engine_command_classified_in_location_policy(self) -> None:
        """Finding 5 structural invariant: every public Engine command must be sorted into station_only,
        salvage_only, any_location, or meta_or_readonly, and every station_only command must enforce
        assert_on_station_for_action."""
        engine_tree = ast.parse((METHUSELAH_DIR / "engine.py").read_text(encoding="utf-8"))
        salvage_tree = ast.parse((METHUSELAH_DIR / "salvage.py").read_text(encoding="utf-8"))
        violations = check_engine_command_location_policy(
            engine_tree, salvage_tree, ENGINE_COMMAND_LOCATION_POLICY
        )
        self.assertEqual(violations, [], "Engine command location-policy violations:\n" + "\n".join(violations))

    def test_structural_mutation_proofs_catch_removed_protections(self) -> None:
        """Prove every tightened structural test FAILS immediately when the protection it checks is removed."""
        # Mutation proof 1a: removing SHIP_DEPARTURE_EVENT_KINDS from skills.assert_body_available_for_activity
        bad_skills = ast.parse(
            "def assert_body_available_for_activity(conn):\n"
            "    q = \"SELECT * FROM due_events WHERE kind IN ('ship_carrier_depart', 'voyage_depart')\"\n"
        )
        v1a = check_time_advance_invariants([("skills", Path("skills.py"), bad_skills)])
        self.assertTrue(any("voyage_depart" in v or "SHIP_DEPARTURE_EVENT_KINDS" in v for v in v1a), v1a)

        # Mutation proof 1b: passing bound method self._advance_to as a callback or unauthorized check_body=False
        bad_engine_time = ast.parse(
            "class Engine:\n"
            "    def course_drill(self):\n"
            "        return run(advance_fn=self._advance_to)\n"
            "    def rogue_activity(self):\n"
            "        return spend_player_hours(self, activity='rogue', minutes=60, check_body=False)\n"
        )
        v1b = check_time_advance_invariants([("engine", Path("engine.py"), bad_engine_time)])
        self.assertTrue(any("_advance_to" in v for v in v1b), v1b)
        self.assertTrue(any("check_body=False" in v for v in v1b), v1b)

        # Mutation proof 2: hardcoding dead Naomi logging in salvage.execute_return_from_wreck without sanitize_official_prose
        bad_salvage = ast.parse(
            "def validate_yard_strip(): pass\n"
            "def execute_yard_strip(): pass\n"
            "def validate_launch_run(): pass\n"
            "def execute_decide_find(): pass\n"
            "def execute_return_from_wreck():\n"
            "    return 'Naomi Keller logs a clean chain of custody.'\n"
        )
        v2 = check_acting_person_invariants([("salvage", Path("salvage.py"), bad_salvage)])
        self.assertTrue(any("sanitize_official_prose" in v for v in v2), v2)
        self.assertTrue(any("Naomi Keller logs" in v for v in v2), v2)

        # Mutation proof 3a: unregistered scheduled due_event kind + bare undeclared no-op handler
        ensure_all_lifecycles_registered()
        db_src = (METHUSELAH_DIR / "db.py").read_text(encoding="utf-8")
        mods_with_new_due = _iter_source_modules() + [
            ("rogue", Path("rogue.py"), ast.parse("schedule_due_event(log, due_id='x', due_time='t', kind='rogue_payout', priority=1, sim_time='t', payload={})"))
        ]
        mutated_lifecycles = dict(OPEN_THING_LIFECYCLES)
        mutated_lifecycles["salvage_tickets"] = OpenThingLifecycle(
            name="salvage_tickets",
            table_or_kind="salvage_tickets",
            owner_module="methuselah.salvage",
            on_death=OPEN_THING_LIFECYCLES["salvage_tickets"].on_death,
            on_departure=lambda *a, **k: None,
            on_takeover=OPEN_THING_LIFECYCLES["salvage_tickets"].on_takeover,
        )
        v3 = check_open_thing_registry_invariants(mods_with_new_due, db_src, mutated_lifecycles)
        self.assertTrue(any("rogue_payout" in v for v in v3), v3)
        self.assertTrue(any("undeclared no-op" in v for v in v3), v3)

        # Mutation proof 4: adding an unclassified Engine command or stripping assert_on_station_for_action from a station_only command
        bad_engine_cmd = ast.parse(
            "class Engine:\n"
            "    def propose_heir_name(self, q):\n"
            "        return q\n"
            "    def brand_new_command(self):\n"
            "        return True\n"
        )
        v4 = check_engine_command_location_policy(
            bad_engine_cmd,
            ast.parse(""),
            {"propose_heir_name": ("station_only", "Names an heir under Ceres law.")},
        )
        self.assertTrue(any("brand_new_command" in v for v in v4), v4)
        self.assertTrue(any("propose_heir_name" in v and "assert_on_station_for_action" in v for v in v4), v4)


class TestGatewayBehaviorAndVariants(unittest.TestCase):
    """Behavioral and variant tests for all five gateways and eighth-review findings."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="methuselah_gw_")
        self.tmp_dir = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _new_game(self, name: str = "gw.db", seed: int = 901) -> Path:
        db = self.tmp_dir / name
        with Engine(db) as eng:
            eng.new_campaign(seed=seed, content_dir=CONTENT_DIR, clock_mode="test", player_name="Kash")
        return db

    def test_pay_or_charge_routes_dead_payee_to_estate_and_blocks_charging_dead_payer(self) -> None:
        db = self._new_game("dead_pay.db", seed=901)
        with Engine(db) as eng:
            with eng._write_tx():
                now = eng._current_time()
                person_dies(eng.conn, eng.log, sim_time=now, person_id="sanaa-haddad", cause="stroke")
                # Paying dead Sanaa routes to public auction/estate — never into dead account!
                dest, _ = pay_or_charge(
                    eng.conn,
                    eng.log,
                    sim_time=now,
                    from_account="external:cargo-settlement",
                    to_account="sanaa-haddad",
                    amount=150,
                    description="Late salvage payout",
                    entry_type="salvage_settlement",
                    actor_id="system",
                )
                self.assertNotEqual(dest, "sanaa-haddad")
                self.assertEqual(account_balance(eng.conn, "sanaa-haddad"), 0)

                # Charging a dead person without allow_dead_payer refuses immediately!
                with self.assertRaises(RefusalError):
                    pay_or_charge(
                        eng.conn,
                        eng.log,
                        sim_time=now,
                        from_account="sanaa-haddad",
                        to_account="kash",
                        amount=10,
                        description="Illegal charge on dead account",
                    )
            self.assertTrue(eng.check(storyteller=True)["ok"])

    def test_change_trust_ignores_dead_npc_and_caps_combined_sources(self) -> None:
        db = self._new_game("trust_cap.db", seed=902)
        with Engine(db) as eng:
            with eng._write_tx():
                now = eng._current_time()
                # Dead NPC cannot gain trust
                person_dies(eng.conn, eng.log, sim_time=now, person_id="petra-solis", cause="accident")
                d_dead, _ = change_trust(
                    eng.conn,
                    eng.log,
                    sim_time=now,
                    npc_id="petra-solis",
                    target_id="kash",
                    delta=10,
                    note="dead trust attempt",
                    source="test",
                )
                self.assertEqual(d_dead, 0)

                # Combined positive sources toward Wanjiru stay capped at DAILY_TRUST_GAIN_CAP (18)
                d1, _ = change_trust(
                    eng.conn, eng.log, sim_time=now, npc_id="wanjiru-lindqvist", target_id="kash",
                    delta=8, note="kept appt 1", source="appointment_kept", max_daily_for_source=8,
                )
                d2, _ = change_trust(
                    eng.conn, eng.log, sim_time=now, npc_id="wanjiru-lindqvist", target_id="kash",
                    delta=8, note="kept appt 2", source="appointment_kept", max_daily_for_source=8,
                )
                d3, _ = change_trust(
                    eng.conn, eng.log, sim_time=now, npc_id="wanjiru-lindqvist", target_id="kash",
                    delta=20, note="life turn boost", source="life_turn",
                )
                self.assertEqual(d1, 8)
                self.assertEqual(d2, 0)
                self.assertLessEqual(d1 + d2 + d3, DAILY_TRUST_GAIN_CAP)

    def test_require_acting_person_enforces_alive_present_and_office(self) -> None:
        db = self._new_game("acting.db", seed=903)
        with Engine(db) as eng:
            now = eng._current_time()
            # Petra is alive at repair-yard, NOT at docks-concourse
            with self.assertRaises(RefusalError):
                require_acting_person(
                    eng.conn,
                    "petra-solis",
                    sim_time=now,
                    action_label="inspect seals",
                    required_place_id="docks-concourse",
                    must_be_present=True,
                )
            # Wrong office refused
            with self.assertRaises(RefusalError):
                require_acting_person(
                    eng.conn,
                    "wanjiru-lindqvist",
                    sim_time=now,
                    action_label="supervise yard strip",
                    required_office="salvage_supervisor",
                )
            # Dead official resolves to office desk, never dead person
            with eng._write_tx():
                person_dies(eng.conn, eng.log, sim_time=now, person_id="tomas-vermeer", cause="accident")
            alive, label = resolve_acting_official(eng.conn, "tomas-vermeer", office_title="Port Office")
            self.assertFalse(alive)
            self.assertEqual(label, "the Port Office desk")

    def test_both_advertised_no_cert_berths_depart_return_and_pay_full_wages(self) -> None:
        """Finding 7 variant: BOTH iron-lantern-general-hand (950 scrip, 6w) and second-thought-rigger (600 scrip, 3w)
        depart, return, disembark, pay full berth wages, and pass check + rebuild."""
        for job_id, ship_id, expected_pay, wait_spec in (
            ("iron-lantern-general-hand", "iron-lantern", 950, "55d"),
            ("second-thought-rigger", "second-thought", 600, "35d"),
        ):
            with self.subTest(job_id=job_id):
                db = self._new_game(f"berth_{ship_id}.db", seed=904)
                with Engine(db) as eng:
                    _walk_to(eng, "berths-north")
                    prop = eng.propose_job_take(job_id)
                    eng.confirm(prop["proposal_id"], by_player="Sign on")
                    eng.wait(wait_spec, through=True)

                    deps = eng.conn.execute(
                        "SELECT COUNT(*) FROM events WHERE event_type = 'ship_departed' AND json_extract(payload_json, '$.ship_id') = ?",
                        (ship_id,),
                    ).fetchone()[0]
                    arrs = eng.conn.execute(
                        "SELECT COUNT(*) FROM events WHERE event_type = 'ship_arrived' AND json_extract(payload_json, '$.ship_id') = ?",
                        (ship_id,),
                    ).fetchone()[0]
                    self.assertGreaterEqual(deps, 1, f"{ship_id} never departed")
                    self.assertGreaterEqual(arrs, 1, f"{ship_id} never returned")

                    wage_paid = eng.conn.execute(
                        """
                        SELECT COALESCE(SUM(ll.delta), 0)
                        FROM ledger_lines ll
                        JOIN ledger_entries le ON le.id = ll.entry_id
                        WHERE ll.account_id = 'kash' AND ll.delta > 0 AND le.entry_type = 'wages'
                        """
                    ).fetchone()[0]
                    self.assertEqual(int(wage_paid), expected_pay, f"{ship_id} did not pay {expected_pay} berth wages")
                    self.assertIsNone(eng._player_row()["ship_id"])
                    self.assertTrue(eng.check(storyteller=True)["ok"])
                    eng.rebuild()
                    self.assertTrue(eng.check(storyteller=True)["ok"])

    def test_dead_tomas_petra_and_captain_do_not_act_as_ghosts_in_cargo_seal_records(self) -> None:
        """Finding 8 variant: killing Tomas, Petra, and Captain Oyelaran after triggering Patient Margin records
        attributes Port Office/yard updates to office desks and cancels dead captain's personal rebuttal."""
        db = self._new_game("ghost_cargo.db", seed=61)
        with Engine(db) as eng:
            eng.talk("tunde-bhatt", topic="berth patient margin")
            eng.wait("until 08:00", through=True)
            _walk_to(eng, "port-office")
            p_act = eng.propose_act("inspection")
            eng.confirm(p_act["proposal_id"], by_player="Pull inspection filing")
            eng.show_fact("pressurized dock inspection", to_person="tomas-vermeer")
            with eng._write_tx():
                now = eng._current_time()
                for pid in ("tomas-vermeer", "petra-solis", "captain-oyelaran"):
                    person_dies(eng.conn, eng.log, sim_time=now, person_id=pid, cause="accident")
            eng.wait("24h", through=True)
            traces = eng.conn.execute(
                "SELECT channel, title, summary FROM traces WHERE channel IN ('port-office', 'yard', 'berth-board')"
            ).fetchall()
            self.assertTrue(traces, "Expected public record traces to post via office desks")
            for tr in traces:
                s_low = str(tr["summary"]).lower()
                self.assertNotIn("tomas-vermeer", s_low)
                self.assertNotIn("petra-solis", s_low)
                self.assertNotIn("captain-oyelaran", s_low)
                self.assertNotIn("rebuttal", s_low, f"Dead captain posted personal rebuttal: {dict(tr)}")
            self.assertTrue(eng.check(storyteller=True)["ok"])

    def test_delivery_for_broke_employer_uses_real_back_wages_not_credit_minting(self) -> None:
        """Hidden bypass caught by structural audit (conversation.py:4174): completing a delivery when the employer
        is broke must post real back-wages via settle_shift_wages instead of allow_default=True credit minting."""
        db = self._new_game("broke_deliv.db", seed=1)
        with Engine(db) as eng:
            prop = eng.propose_job_take("clinic-parcel")
            eng.confirm(prop["proposal_id"], by_player="Take parcel")
            # Drain Wanjiru to 0 scrip after taking delivery
            with eng._write_tx():
                bal = account_balance(eng.conn, "wanjiru-lindqvist")
                if bal > 0:
                    pay_or_charge(
                        eng.conn, eng.log, sim_time=eng._current_time(),
                        from_account="wanjiru-lindqvist", to_account="civic:port-authority",
                        amount=bal, description="drain for test",
                    )
            _walk_to(eng, "clinic-spinning-ward")
            eng.talk("sunniva-achebe", topic="parcel delivery")
            # Verify ZERO credit:wanjiru-lindqvist balance was minted and back-wages obligation exists!
            cred_row = eng.conn.execute(
                "SELECT balance FROM accounts WHERE id = 'credit:wanjiru-lindqvist'"
            ).fetchone()
            cred_bal = int(cred_row["balance"]) if cred_row is not None else 0
            self.assertEqual(cred_bal, 0, "Delivery wage minted credit line on broke employer!")
            back_obl = eng.conn.execute(
                "SELECT amount FROM obligations WHERE payer_id = 'wanjiru-lindqvist' AND payee_id = 'kash' AND kind = 'delivery_wage' AND status = 'open'"
            ).fetchone()
            self.assertIsNotNone(back_obl, "Expected real open back-wage obligation for broke employer delivery")
            self.assertEqual(int(back_obl["amount"]), 15)
            self.assertTrue(eng.check(storyteller=True)["ok"])


if __name__ == "__main__":
    unittest.main()
