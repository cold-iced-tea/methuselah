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
    OPEN_THING_LIFECYCLES,
    change_trust,
    ensure_all_lifecycles_registered,
    pay_or_charge,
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


def _iter_source_modules() -> list[tuple[str, Path, ast.AST]]:
    out: list[tuple[str, Path, ast.AST]] = []
    for path in sorted(METHUSELAH_DIR.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        out.append((path.stem, path, tree))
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


class TestGatewayStructuralInvariants(unittest.TestCase):
    """Static AST enforcement that no module bypasses the five gateways."""

    def test_structural_no_direct_time_advance_bypass(self) -> None:
        """Only gateways.py and Engine core clock methods (_sync_real_clock_if_needed, wait) may call _advance_to;
        only time_flow.py may emit event_type='time_advanced'."""
        allowed_advance_to_engine_funcs = {"_sync_real_clock_if_needed", "wait"}
        violations: list[str] = []

        for mod, path, tree in _iter_source_modules():
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    et = _event_type_kwarg(node)
                    if et == "time_advanced" and mod not in ("time_flow",):
                        violations.append(f"{path.name}:{node.lineno} emits event_type='time_advanced' directly")

            if mod == "gateways":
                continue
            if mod == "engine":
                for cls in (n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)):
                    for item in cls.body:
                        if isinstance(item, ast.FunctionDef) and item.name not in allowed_advance_to_engine_funcs:
                            for sub in ast.walk(item):
                                if isinstance(sub, ast.Call) and _call_name(sub) == "_advance_to":
                                    violations.append(
                                        f"{path.name}:{sub.lineno} ({item.name}) calls _advance_to directly instead of spend_player_hours"
                                    )
            else:
                for node in ast.walk(tree):
                    if isinstance(node, ast.Call) and _call_name(node) == "_advance_to":
                        violations.append(
                            f"{path.name}:{node.lineno} calls _advance_to directly instead of spend_player_hours"
                        )

        self.assertEqual(violations, [], "Direct time-advance bypasses found:\n" + "\n".join(violations))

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
        """Modules acting in an official/supervisor/captain/master/resident's name must call the acting-person gateway."""
        required_modules = {
            "salvage": {"require_acting_person", "resolve_acting_official"},
            "records": {"resolve_acting_official"},
            "appointments": {"require_acting_person"},
            "lives": {"require_acting_person"},
            "courses": {"require_acting_person"},
            "skills": {"require_acting_person"},
        }
        missing: list[str] = []
        for mod, needed in required_modules.items():
            path = METHUSELAH_DIR / f"{mod}.py"
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            called = {_call_name(n) for n in ast.walk(tree) if isinstance(n, ast.Call)}
            for fn in sorted(needed):
                if fn not in called:
                    missing.append(f"{path.name} does not call {fn} from methuselah.gateways")

        self.assertEqual(missing, [], "Missing acting-person gateway checks:\n" + "\n".join(missing))

    def test_structural_every_open_thing_table_is_registered_for_death_departure_takeover(self) -> None:
        """Every stateful table with a `status` column in db.py (and scheduled open processes) must register
        on_death, on_departure, and on_takeover in OPEN_THING_LIFECYCLES."""
        db_src = (METHUSELAH_DIR / "db.py").read_text(encoding="utf-8")
        tables_with_status: set[str] = set()
        for m in re.finditer(r"CREATE TABLE IF NOT EXISTS (\w+)\s*\((.*?)\);", db_src, re.S):
            tbl, body = m.group(1), m.group(2)
            if re.search(r"\bstatus\b", body):
                tables_with_status.add(tbl)

        # Core entity / infrastructure / permanent-credential tables (not open in-progress things).
        non_open_entity_tables = {"people", "ships", "situations", "due_events", "certificates"}
        expected_open_tables = (tables_with_status - non_open_entity_tables) | {
            "public_record_update",
            "lodging_and_living",
        }

        registered = registered_open_thing_tables()
        unregistered = sorted(expected_open_tables - registered)
        self.assertEqual(
            unregistered,
            [],
            f"Open stateful tables/processes missing from OPEN_THING_LIFECYCLES: {unregistered}",
        )

        # Verify every registered entry defines callable on_death, on_departure, and on_takeover
        ensure_all_lifecycles_registered()
        for name, entry in OPEN_THING_LIFECYCLES.items():
            self.assertTrue(callable(entry.on_death), f"{name} missing callable on_death")
            self.assertTrue(callable(entry.on_departure), f"{name} missing callable on_departure")
            self.assertTrue(callable(entry.on_takeover), f"{name} missing callable on_takeover")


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
