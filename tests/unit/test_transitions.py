"""Unit tests for Twelfth additions Parts 1, 2, and person/ship Parts 3 (methuselah/transitions.py)."""

from __future__ import annotations

import json
from pathlib import Path
import re
import unittest

from methuselah.engine import Engine
from methuselah.ledger import account_balance
from methuselah.obligations import offer_contract_now, sign_contract_now, verify_obligations
from methuselah.operations import transfer_money
from methuselah.queue import PRIORITY_PRESSURE, schedule_due_event
from methuselah.situations import run_outcome_effects
from methuselah.transitions import (
    book_ship_berth,
    person_dies,
    person_goes_missing,
    ship_departs,
    ship_grounds,
    ship_is_lost,
)
from tests.scratch import cleanup_scratch, make_test_scratch

REPO_ROOT = Path(__file__).resolve().parents[2]
REAL_CONTENT_DIR = REPO_ROOT / "content"
METHUSELAH_DIR = REPO_ROOT / "methuselah"


class TransitionsAndShockResilienceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = make_test_scratch(self.id(), "unit-transitions")

    def tearDown(self) -> None:
        cleanup_scratch(self.scratch)

    def _new_engine(self, name: str, *, seed: int = 1, recast: bool = False) -> Engine:
        save = self.scratch / f"{name}.db"
        eng = Engine(save)
        eng.new_campaign(seed=seed, content_dir=REAL_CONTENT_DIR, clock_mode="test", recast=recast)
        return eng

    def test_sole_writer_audit_no_other_module_emits_life_ship_or_crew_events(self) -> None:
        """Twelfth addition 1: only methuselah/transitions.py may emit life-state, ship, or crew events."""
        forbidden = re.compile(
            r"""event_type\s*=\s*["'](person_died|person_status_changed|person_boarded|"""
            r"""person_disembarked|ship_departed|ship_arrived|ship_lost|ship_status_changed|"""
            r"""ship_crew_added|ship_crew_removed|player_switched)["']"""
        )
        violations: list[str] = []
        for py in sorted(METHUSELAH_DIR.glob("*.py")):
            if py.name == "transitions.py":
                continue
            text = py.read_text(encoding="utf-8")
            for m in forbidden.finditer(text):
                line_no = text.count("\n", 0, m.start()) + 1
                violations.append(f"{py.name}:{line_no}: {m.group(0)}")
        self.assertEqual(violations, [], f"Transition events emitted outside transitions.py: {violations}")

    def test_dead_captain_killed_while_berthed_still_resolves_voyage_and_records_unpaid_fine(self) -> None:
        """Finding 1 variant + Twelfth addition 2: dead captain on Day 1 never strands ship or situation."""
        with self._new_engine("dead-captain-day1", seed=1) as eng:
            with eng._write_tx():
                person_dies(
                    eng.conn,
                    eng.log,
                    sim_time=eng._current_time(),
                    person_id="captain-oyelaran",
                    cause="dock accident",
                )
            eng.wait("70d", through=True)
            st = eng.brief(storyteller=True)["storyteller_only"]
            self.assertIn(st["ships"]["patient-margin"]["status"], ("arrived", "berthed", "lost"))
            self.assertTrue(st["situations"]["leaking-cargo-seal"]["resolved"])
            # Zero credit account created on deceased captain
            cred = eng.conn.execute(
                "SELECT 1 FROM accounts WHERE id = 'credit:captain-oyelaran'"
            ).fetchone()
            self.assertIsNone(cred)
            # Unpaid port fine was recorded as defaulted unpaid_charge
            unpaid = eng.conn.execute(
                "SELECT amount, status FROM obligations WHERE payer_id = 'captain-oyelaran' AND kind = 'unpaid_charge'"
            ).fetchone()
            self.assertIsNotNone(unpaid)
            self.assertEqual(unpaid["amount"], 250)
            self.assertEqual(unpaid["status"], "defaulted")
            chk = eng.check(storyteller=True)
            self.assertTrue(chk["ok"], chk)
            self.assertTrue(eng.rebuild()["ok"])

    def test_outcome_runner_records_unpaid_for_broke_and_dead_actors_without_aborting(self) -> None:
        """Twelfth addition 2: broke or dead actors in authored outcomes record unpaid charges and finish."""
        with self._new_engine("outcome-shocks", seed=1) as eng:
            with eng._write_tx():
                # Drain Tunde to 20 scrip; outcome asks for 100 without allow_debt, followed by a value set.
                bal = account_balance(eng.conn, "tunde-bhatt")
                transfer_money(
                    eng.conn,
                    eng.log,
                    sim_time=eng._current_time(),
                    from_account="tunde-bhatt",
                    to_account="kofi-venkataraman",
                    amount=bal - 20,
                    description="spend cash",
                )
                run_outcome_effects(
                    eng.conn,
                    eng.log,
                    effects=[
                        {
                            "type": "money_transfer",
                            "from": "tunde-bhatt",
                            "to": "civic:treasury",
                            "amount": 100,
                            "memo": "Dock penalty",
                        },
                        {"type": "set_value", "subject": "tunde-bhatt", "key": "after_penalty", "value": True},
                    ],
                    sim_time=eng._current_time(),
                    situation_id=None,
                    bindings={},
                    player_id="kash",
                    origin="test:shock-broke",
                )
            # Paid 20 available cash, recorded 80 unpaid, and ran the subsequent set_value!
            self.assertEqual(account_balance(eng.conn, "tunde-bhatt"), 0)
            unpaid = eng.conn.execute(
                "SELECT amount, status FROM obligations WHERE payer_id = 'tunde-bhatt' AND kind = 'unpaid_charge'"
            ).fetchone()
            self.assertIsNotNone(unpaid)
            self.assertEqual(unpaid["amount"], 80)
            self.assertEqual(unpaid["status"], "defaulted")
            attr = eng.conn.execute(
                "SELECT value_json FROM attributes WHERE subject_id = 'tunde-bhatt' AND key = 'after_penalty'"
            ).fetchone()
            self.assertEqual(json.loads(attr["value_json"]), True)
            self.assertTrue(eng.check(storyteller=True)["ok"])

    def test_failed_terminal_due_event_recovers_ship_instead_of_stranding_player(self) -> None:
        """Twelfth addition 2: a failing voyage_outcome event still lands an underway ship instead of stranding crew."""
        with self._new_engine("failed-voyage-recovery", seed=1) as eng:
            p = eng.propose_job_take("patient-margin-general-hand")
            eng.confirm(p["proposal_id"], by_player="yes")
            eng.wait("5d", through=True)
            self.assertEqual(eng.brief()["public"]["place"]["id"], "ship:patient-margin")

            # Inject a malformed voyage_outcome that fails inside _process_due_event
            with eng._write_tx():
                schedule_due_event(
                    eng.log,
                    sim_time=eng._current_time(),
                    due_id="test:bad-voyage-outcome",
                    due_time="2260-08-20T06:50:00Z",
                    priority=PRIORITY_PRESSURE,
                    kind="voyage_outcome",
                    payload={"ship_id": "patient-margin", "_malformed_payload_error": "simulated fault"},
                )
            eng.wait("2d", through=True)
            # Recovery landed Patient Margin and disembarked Kash cleanly; check passes!
            self.assertNotEqual(eng.brief()["public"]["place"]["id"], "ship:patient-margin")
            self.assertEqual(
                eng.brief(storyteller=True)["storyteller_only"]["ships"]["patient-margin"]["status"],
                "arrived",
            )
            chk = eng.check(storyteller=True)
            self.assertTrue(chk["ok"], chk)

    def test_person_goes_missing_clears_all_claims_and_passes_check(self) -> None:
        """Twelfth addition 1 & 3: person_goes_missing clears crew, berth, jobs, bunk, and balances cleanly."""
        with self._new_engine("person-missing", seed=1) as eng:
            with eng._write_tx():
                book_ship_berth(
                    eng.conn,
                    eng.log,
                    sim_time=eng._current_time(),
                    ship_id="patient-margin",
                    person_id="tunde-bhatt",
                )
                person_goes_missing(
                    eng.conn,
                    eng.log,
                    sim_time=eng._current_time(),
                    person_id="tunde-bhatt",
                    reason="vanished in transit",
                )
            pm_crew = eng.brief(storyteller=True)["storyteller_only"]["ships"]["patient-margin"]["crew"]
            self.assertNotIn("tunde-bhatt", pm_crew)
            self.assertEqual(account_balance(eng.conn, "tunde-bhatt"), 0)
            chk = eng.check(storyteller=True)
            self.assertTrue(chk["ok"], chk)
            self.assertTrue(eng.rebuild()["ok"])

    def test_grounding_ship_closes_deceased_insolvent_creditor_loan_and_cascades(self) -> None:
        """Finding 3 + Finding 8 variant: grounding a ship defaults its tab and closes dead debtor's partial loan."""
        with self._new_engine("ground-closes-dead-estate", seed=1) as eng:
            with eng._write_tx():
                c = offer_contract_now(
                    eng.conn,
                    eng.log,
                    sim_time=eng._current_time(),
                    proposer_id="kash",
                    counterparty_id="wanjiru-lindqvist",
                    title="Counter loan",
                    amount=100,
                    interest_pct=20.0,
                )
                sign_contract_now(
                    eng.conn,
                    eng.log,
                    sim_time=eng._current_time(),
                    contract_id=c["id"],
                    signer_id="wanjiru-lindqvist",
                )
                bal = account_balance(eng.conn, "wanjiru-lindqvist")
                transfer_money(
                    eng.conn,
                    eng.log,
                    sim_time=eng._current_time(),
                    from_account="wanjiru-lindqvist",
                    to_account="kofi-venkataraman",
                    amount=bal - 50,
                    description="spend down cash",
                )
                person_dies(
                    eng.conn,
                    eng.log,
                    sim_time=eng._current_time(),
                    person_id="wanjiru-lindqvist",
                    cause="accident",
                )
            # Partial loan remains active while Wanjiru's 640 Patient Margin tab is still open
            c_before = eng.conn.execute("SELECT status FROM contracts WHERE id = ?", (c["id"],)).fetchone()
            self.assertEqual(c_before["status"], "active")

            # Ground Patient Margin -> defaults 640 tab -> closes Wanjiru's insolvent estate immediately!
            with eng._write_tx():
                ship_grounds(eng.conn, eng.log, sim_time=eng._current_time(), ship_id="patient-margin")

            c_after = eng.conn.execute("SELECT status FROM contracts WHERE id = ?", (c["id"],)).fetchone()
            self.assertEqual(c_after["status"], "breached")
            self.assertEqual(account_balance(eng.conn, "wanjiru-lindqvist"), 0)
            pm = eng.brief(storyteller=True)["storyteller_only"]["ships"]["patient-margin"]
            self.assertEqual(pm["crew"], [])
            chk = eng.check(storyteller=True)
            self.assertTrue(chk["ok"], chk)
            self.assertTrue(eng.rebuild()["ok"])

    def test_cascading_dead_debtor_chain_closes_completely(self) -> None:
        """Finding 8 variant: A owes B, B owes C; B dies waiting on A; A dies broke -> both loans close cleanly."""
        with self._new_engine("dead-debtor-cascade", seed=1) as eng:
            with eng._write_tx():
                # Tunde lends 100@20% (=120) to Wanjiru; Kash lends 100@20% (=120) to Tunde.
                c_tw = offer_contract_now(
                    eng.conn,
                    eng.log,
                    sim_time=eng._current_time(),
                    proposer_id="tunde-bhatt",
                    counterparty_id="wanjiru-lindqvist",
                    title="Tunde to Wanjiru",
                    amount=100,
                    interest_pct=20.0,
                )
                sign_contract_now(
                    eng.conn, eng.log, sim_time=eng._current_time(), contract_id=c_tw["id"], signer_id="wanjiru-lindqvist"
                )
                c_kt = offer_contract_now(
                    eng.conn,
                    eng.log,
                    sim_time=eng._current_time(),
                    proposer_id="kash",
                    counterparty_id="tunde-bhatt",
                    title="Kash to Tunde",
                    amount=100,
                    interest_pct=20.0,
                )
                sign_contract_now(
                    eng.conn, eng.log, sim_time=eng._current_time(), contract_id=c_kt["id"], signer_id="tunde-bhatt"
                )
                # Drain both Tunde and Wanjiru to 0 cash; remove Wanjiru's ship tab by grounding Patient Margin first
                ship_grounds(eng.conn, eng.log, sim_time=eng._current_time(), ship_id="patient-margin")
                for pid in ("tunde-bhatt", "wanjiru-lindqvist"):
                    b = account_balance(eng.conn, pid)
                    if b > 0:
                        transfer_money(
                            eng.conn,
                            eng.log,
                            sim_time=eng._current_time(),
                            from_account=pid,
                            to_account="kofi-venkataraman",
                            amount=b,
                            description="drain",
                        )
                # Tunde dies first (still has open 120 receivable from alive Wanjiru -> Kash loan stays open)
                person_dies(
                    eng.conn, eng.log, sim_time=eng._current_time(), person_id="tunde-bhatt", cause="accident"
                )
                self.assertEqual(
                    eng.conn.execute("SELECT status FROM contracts WHERE id = ?", (c_kt["id"],)).fetchone()["status"],
                    "active",
                )
                # Now Wanjiru dies broke -> defaults Tunde's receivable -> cascades to default Tunde's loan to Kash!
                person_dies(
                    eng.conn, eng.log, sim_time=eng._current_time(), person_id="wanjiru-lindqvist", cause="accident"
                )
            self.assertEqual(
                eng.conn.execute("SELECT status FROM contracts WHERE id = ?", (c_tw["id"],)).fetchone()["status"],
                "breached",
            )
            self.assertEqual(
                eng.conn.execute("SELECT status FROM contracts WHERE id = ?", (c_kt["id"],)).fetchone()["status"],
                "breached",
            )
            chk = eng.check(storyteller=True)
            self.assertTrue(chk["ok"], chk)

    def test_verify_obligations_detects_person_and_ship_living_world_violations(self) -> None:
        """Twelfth addition 3: check detects dead crew, grounded crew, stranded ship, and unempty dead accounts."""
        with self._new_engine("invariants-person-ship", seed=1) as eng:
            # 1) Grounded ship with leftover crew + open ship_return obligation
            eng.conn.execute("UPDATE ships SET status = 'grounded' WHERE id = 'patient-margin'")
            errs = verify_obligations(eng.conn)
            self.assertTrue(any("Grounded ship patient-margin still has crew" in e for e in errs), errs)
            self.assertTrue(any("depends on grounded ship patient-margin" in e for e in errs), errs)

            # 2) Non-living person with non-zero balance and ship_id
            eng.conn.execute("UPDATE ships SET status = 'berthed' WHERE id = 'patient-margin'")
            eng.conn.execute("UPDATE people SET status = 'dead', ship_id = 'patient-margin' WHERE id = 'tunde-bhatt'")
            errs2 = verify_obligations(eng.conn)
            self.assertTrue(any("Non-living person tunde-bhatt" in e and "ship_id" in e for e in errs2), errs2)
            self.assertTrue(any("Non-living person tunde-bhatt" in e and "balance=" in e for e in errs2), errs2)

            # 3) Stranded player aboard underway ship with zero pending arrival/resolution events
            eng.conn.execute("UPDATE people SET status = 'alive', ship_id = NULL WHERE id = 'tunde-bhatt'")
            eng.conn.execute(
                "UPDATE ships SET status = 'departed', crew_ids_json = '[\"kash\"]', outbound_manifest_json = '[\"kash\"]' WHERE id = 'patient-margin'"
            )
            eng.conn.execute(
                "UPDATE people SET ship_id = 'patient-margin', location_id = 'ship:patient-margin' WHERE id = 'kash'"
            )
            eng.conn.execute("UPDATE due_events SET status = 'cancelled' WHERE status = 'pending'")
            errs3 = verify_obligations(eng.conn)
            self.assertTrue(any("stranded aboard underway ship patient-margin" in e for e in errs3), errs3)


if __name__ == "__main__":
    unittest.main()
