"""Regression tests for Findings #3, #10, #11, #12, and #13 (contracts, escrow, holds, ship loss, death)."""

from __future__ import annotations

import json
import unittest

from methuselah.clock import DEFAULT_START_TIME, add_duration_spec
from methuselah.ledger import LedgerError, account_balance, verify_ledger
from methuselah.operations import (
    RefusalError,
    breach_ship_loss_contracts,
    offer_contract_now,
    process_person_death,
    sign_contract_now,
    transfer_money,
)
from methuselah.queue import mark_due_event_fired, next_due_event
from methuselah.situations import (
    evaluate_situation_resolutions,
    execute_effect,
    fire_scheduled_effects,
    trigger_default_outcome,
)
from methuselah.world import get_meta
from tests.regression.helpers import (
    CONTENT_DIR,
    RegressionTestCase,
    bootstrap_from_content,
    open_engine_db,
)


class TestMoneyContractsAndDeathRegressions(RegressionTestCase):
    """Findings #3, #10, #11, #12, and #13 from docs/reviews/2026-12-23-engine-foundation.md."""

    def test_finding_03a_claim_sale_both_day14_endings_do_not_crash(self) -> None:
        """Finding #3 (CRITICAL): Both day-14 endings of drifting-claim-sale must succeed without crashing."""
        seen_outcomes: set[str] = set()
        for seed in range(1, 30):
            conn, log = open_engine_db(":memory:")
            try:
                bootstrap_from_content(conn, log, content_dir=CONTENT_DIR, seed=seed, instantiate_situations=True)
                sit_row = conn.execute(
                    "SELECT bindings_json FROM situations WHERE id = 'drifting-claim-sale'"
                ).fetchone()
                bindings = json.loads(sit_row["bindings_json"])
                sale_cid = bindings["claim_sale"]["id"]

                day14 = add_duration_spec(DEFAULT_START_TIME, "14d")
                outcome = trigger_default_outcome(conn, log, sim_time=day14, situation_id="drifting-claim-sale")
                self.assertIsNotNone(outcome)
                seen_outcomes.add(outcome)  # type: ignore[arg-type]
                c = conn.execute(
                    "SELECT status, amount, terms_text FROM contracts WHERE id = ?",
                    (sale_cid,),
                ).fetchone()
                self.assertIsNotNone(c, f"Expected contract {sale_cid} to be upserted by {outcome}")
                self.assertIn(c["status"], ("fulfilled", "breached"))
                self.assertIsNotNone(c["amount"])
                self.assertIsNotNone(c["terms_text"])
            finally:
                conn.close()
            if len(seen_outcomes) >= 2:
                break
        self.assertEqual(
            seen_outcomes,
            {"sale-closes-before-audit", "sale-collapses-default"},
            f"Expected both day-14 endings to succeed cleanly; saw {seen_outcomes}",
        )

    def test_finding_03b_protected_source_repair_ending_does_not_crash_on_silence_clause(self) -> None:
        """Finding #3 (CRITICAL): Protected-source repair resolution must not crash on the silence-clause contract."""
        conn, log = open_engine_db(":memory:")
        try:
            bootstrap_from_content(conn, log, content_dir=CONTENT_DIR, seed=42, instantiate_situations=True)
            t0 = DEFAULT_START_TIME
            sit_row = conn.execute(
                "SELECT bindings_json FROM situations WHERE id = 'leaking-cargo-seal'"
            ).fetchone()
            bindings = json.loads(sit_row["bindings_json"])
            repair_loan_cid = bindings["repair_loan"]["id"]
            silence_cid = bindings["silence_clause"]["id"]

            transfer_money(
                conn, log, sim_time=t0,
                from_account="kash", to_account=f"hold:{repair_loan_cid}",
                amount=200, description="Kash share",
            )
            transfer_money(
                conn, log, sim_time=t0,
                from_account="wanjiru-lindqvist", to_account=f"hold:{repair_loan_cid}",
                amount=1700, description="Wanjiru share",
            )
            execute_effect(
                conn,
                log,
                {"type": "contract_set", "contract": "$repair_loan", "status": "signed"},
                sim_time=t0,
                situation_id="leaking-cargo-seal",
                bindings=bindings,
                player_id="kash",
            )
            outcome = evaluate_situation_resolutions(conn, log, sim_time=t0, situation_id="leaking-cargo-seal")
            self.assertEqual(outcome, "repair-loan-source-protected")
            sc = conn.execute(
                "SELECT status, amount, terms_text FROM contracts WHERE id = ?",
                (silence_cid,),
            ).fetchone()
            self.assertIsNotNone(sc, f"Expected silence clause contract {silence_cid} to exist")
            self.assertEqual(sc["status"], "fulfilled")
            self.assertIsNotNone(sc["terms_text"])
        finally:
            conn.close()

    def test_finding_10_empty_escrow_must_not_pay_out(self) -> None:
        """Finding #10 (HIGH): An empty escrow account must never pay out funds or go negative."""
        conn, log = open_engine_db(":memory:")
        try:
            bootstrap_from_content(conn, log, content_dir=CONTENT_DIR, seed=42, instantiate_situations=False)
            t0 = DEFAULT_START_TIME
            kash_before = account_balance(conn, "kash")

            with self.assertRaises((RefusalError, LedgerError)):
                transfer_money(
                    conn,
                    log,
                    sim_time=t0,
                    from_account="escrow:claim-sale",
                    to_account="kash",
                    amount=777,
                    description="Attempt to drain unfunded escrow",
                    allow_default=False,
                )

            self.assertEqual(
                account_balance(conn, "kash"),
                kash_before,
                "Empty escrow paid out 777 scrip to Kash from nothing!",
            )
            self.assertEqual(verify_ledger(conn), [])
        finally:
            conn.close()

    def test_finding_11a_reusing_offer_id_must_not_redirect_held_money(self) -> None:
        """Finding #11 (HIGH): Reusing an existing offered contract id must be refused so held money cannot be redirected."""
        conn, log = open_engine_db(":memory:")
        try:
            bootstrap_from_content(conn, log, content_dir=CONTENT_DIR, seed=42, instantiate_situations=False)
            t0 = DEFAULT_START_TIME

            offer_contract_now(
                conn,
                log,
                sim_time=t0,
                contract_id="contract-loan-safe",
                proposer_id="kash",
                counterparty_id="captain-oyelaran",
                title="Seal repair loan",
                amount=200,
                payee_account_id="petra-solis",
            )
            self.assertEqual(account_balance(conn, "hold:contract-loan-safe"), 200)

            with self.assertRaises(RefusalError):
                offer_contract_now(
                    conn,
                    log,
                    sim_time=t0,
                    contract_id="contract-loan-safe",
                    proposer_id="tunde-bhatt",
                    counterparty_id="tunde-bhatt",
                    title="Hijack offer",
                    amount=0,
                    payee_account_id="tunde-bhatt",
                )
            row = conn.execute("SELECT payee_account_id FROM contracts WHERE id = 'contract-loan-safe'").fetchone()
            self.assertEqual(row["payee_account_id"], "petra-solis")
        finally:
            conn.close()

    def test_finding_11b_stranger_signature_must_not_release_held_money(self) -> None:
        """Finding #11 (HIGH): A stranger who is not a party to a contract must not be allowed to sign and release funds."""
        conn, log = open_engine_db(":memory:")
        try:
            bootstrap_from_content(conn, log, content_dir=CONTENT_DIR, seed=42, instantiate_situations=False)
            t0 = DEFAULT_START_TIME

            offer_contract_now(
                conn,
                log,
                sim_time=t0,
                contract_id="contract-loan-stranger",
                proposer_id="kash",
                counterparty_id="captain-oyelaran",
                title="Seal repair loan",
                amount=200,
                payee_account_id="petra-solis",
            )
            petra_before = account_balance(conn, "petra-solis")

            with self.assertRaises(RefusalError):
                sign_contract_now(
                    conn,
                    log,
                    sim_time=t0,
                    contract_id="contract-loan-stranger",
                    signer_id="sunniva-achebe",
                )
            self.assertEqual(account_balance(conn, "hold:contract-loan-stranger"), 200)
            self.assertEqual(account_balance(conn, "petra-solis"), petra_before)
            status = conn.execute("SELECT status FROM contracts WHERE id = 'contract-loan-stranger'").fetchone()["status"]
            self.assertEqual(status, "offered")
        finally:
            conn.close()

    def test_finding_12a_unsigned_loan_refunds_on_contributor_death(self) -> None:
        """Finding #12 (HIGH): An unsigned loan must cancel and refund depositors when a contributor dies."""
        conn, log = open_engine_db(":memory:")
        try:
            bootstrap_from_content(conn, log, content_dir=CONTENT_DIR, seed=42, instantiate_situations=True)
            t0 = DEFAULT_START_TIME
            log.append(
                sim_time=t0,
                event_type="heir_named",
                actor_id="kash",
                visibility="public",
                payload={"person_id": "kash", "heir_id": "sunniva-achebe"},
            )
            sunniva_before = account_balance(conn, "sunniva-achebe")
            wanjiru_before = account_balance(conn, "wanjiru-lindqvist")

            transfer_money(conn, log, sim_time=t0, from_account="kash", to_account="hold:contract-repair-loan", amount=200, description="Kash share")
            transfer_money(conn, log, sim_time=t0, from_account="wanjiru-lindqvist", to_account="hold:contract-repair-loan", amount=1700, description="Wanjiru share")
            execute_effect(
                conn,
                log,
                {
                    "type": "contract_set",
                    "contract": "contract-repair-loan",
                    "status": "offered",
                    "parties": ["wanjiru-lindqvist", "patient-margin"],
                    "amount": 1900,
                    "terms": "Repair loan hold",
                },
                sim_time=t0,
                situation_id="leaking-cargo-seal",
                bindings={},
                player_id="kash",
            )

            process_person_death(conn, log, sim_time=t0, person_id="kash", cause="accident")

            self.assertEqual(
                account_balance(conn, "hold:contract-repair-loan"),
                0,
                "Unsigned repair loan hold survived depositor Kash's death!",
            )
            self.assertEqual(account_balance(conn, "wanjiru-lindqvist"), wanjiru_before)
            self.assertEqual(account_balance(conn, "sunniva-achebe"), sunniva_before + 212)
        finally:
            conn.close()

    def test_finding_12b_unsigned_loan_refunds_on_ship_loss(self) -> None:
        """Finding #12 (HIGH): An unsigned loan linked to a ship must cancel and refund when the ship is lost."""
        conn, log = open_engine_db(":memory:")
        try:
            bootstrap_from_content(conn, log, content_dir=CONTENT_DIR, seed=42, instantiate_situations=True)
            t0 = DEFAULT_START_TIME
            kash_before = account_balance(conn, "kash")
            wanjiru_before = account_balance(conn, "wanjiru-lindqvist")

            transfer_money(conn, log, sim_time=t0, from_account="kash", to_account="hold:contract-repair-loan", amount=200, description="Kash share")
            transfer_money(conn, log, sim_time=t0, from_account="wanjiru-lindqvist", to_account="hold:contract-repair-loan", amount=1700, description="Wanjiru share")
            execute_effect(
                conn,
                log,
                {
                    "type": "contract_set",
                    "contract": "contract-repair-loan",
                    "status": "offered",
                    "parties": ["wanjiru-lindqvist", "patient-margin"],
                    "amount": 1900,
                    "terms": "Repair loan hold",
                },
                sim_time=t0,
                situation_id="leaking-cargo-seal",
                bindings={},
                player_id="kash",
            )

            breach_ship_loss_contracts(conn, log, sim_time=t0, ship_id="patient-margin")

            self.assertEqual(
                account_balance(conn, "hold:contract-repair-loan"),
                0,
                "Unsigned repair loan survived ship loss of patient-margin!",
            )
            self.assertEqual(account_balance(conn, "kash"), kash_before)
            self.assertEqual(account_balance(conn, "wanjiru-lindqvist"), wanjiru_before)
        finally:
            conn.close()

    def test_finding_12c_scheduled_player_payout_must_not_pay_unrelated_new_arrival(self) -> None:
        """Finding #12 (HIGH): Scheduled effects targeting $player must fix the intended person when scheduled."""
        conn, log = open_engine_db(":memory:")
        try:
            bootstrap_from_content(conn, log, content_dir=CONTENT_DIR, seed=42, instantiate_situations=False)
            t0 = DEFAULT_START_TIME
            execute_effect(
                conn,
                log,
                {
                    "type": "schedule",
                    "after": "63d",
                    "effects": [
                        {
                            "type": "money_transfer",
                            "from": "patient-margin",
                            "to": "$player",
                            "amount": 216,
                            "memo": "108 percent repayment of Kash's 200 share",
                            "allow_debt": True,
                        }
                    ],
                },
                sim_time=t0,
                situation_id="leaking-cargo-seal",
                bindings={},
                player_id="kash",
            )

            process_person_death(conn, log, sim_time=add_duration_spec(t0, "1d"), person_id="kash", cause="accident")
            new_player = get_meta(conn, "player_id")
            self.assertNotEqual(new_player, "kash")
            arrival_before = account_balance(conn, new_player)  # type: ignore[arg-type]

            day63 = add_duration_spec(t0, "63d")
            ev = next_due_event(conn, up_to_time=day63)
            self.assertIsNotNone(ev)
            mark_due_event_fired(log, sim_time=ev["due_time"], due_id=ev["id"])
            fire_scheduled_effects(conn, log, sim_time=ev["due_time"], payload=ev["payload"])

            self.assertEqual(
                account_balance(conn, new_player),  # type: ignore[arg-type]
                arrival_before,
                f"Scheduled repayment intended for Kash paid unrelated new arrival {new_player}!",
            )
        finally:
            conn.close()

    def test_finding_13_losing_ship_with_player_aboard_kills_player_and_passes_to_heir(self) -> None:
        """Finding #13 (HIGH): Losing a ship with the player aboard must kill the player and settle to heir."""
        conn, log = open_engine_db(":memory:")
        try:
            bootstrap_from_content(conn, log, content_dir=CONTENT_DIR, seed=42, instantiate_situations=False)
            t0 = DEFAULT_START_TIME

            # Kash names Sunniva as heir, joins Patient Margin crew, and the ship departs with Kash aboard.
            log.append(
                sim_time=t0,
                event_type="heir_named",
                actor_id="kash",
                visibility="public",
                payload={"person_id": "kash", "heir_id": "sunniva-achebe"},
            )
            log.append(
                sim_time=t0,
                event_type="ship_crew_added",
                actor_id="kash",
                visibility="public",
                payload={"ship_id": "patient-margin", "person_id": "kash"},
            )
            execute_effect(
                conn,
                log,
                {"type": "ship_status", "ship": "patient-margin", "status": "departed"},
                sim_time=add_duration_spec(t0, "3d"),
                situation_id=None,
                bindings={},
                player_id="kash",
            )
            kash_aboard = conn.execute("SELECT ship_id FROM people WHERE id = 'kash'").fetchone()["ship_id"]
            self.assertEqual(kash_aboard, "patient-margin")

            sunniva_before = account_balance(conn, "sunniva-achebe")

            # Ship is lost in transit!
            execute_effect(
                conn,
                log,
                {"type": "ship_status", "ship": "patient-margin", "status": "lost", "note": "Seal failed"},
                sim_time=add_duration_spec(t0, "63d"),
                situation_id=None,
                bindings={},
                player_id="kash",
            )

            kash_row = conn.execute("SELECT status, died_at FROM people WHERE id = 'kash'").fetchone()
            self.assertEqual(
                kash_row["status"],
                "dead",
                f"Losing ship with Kash aboard left Kash with status={kash_row['status']!r} instead of 'dead'!",
            )
            self.assertIsNotNone(kash_row["died_at"])
            self.assertEqual(
                get_meta(conn, "player_id"),
                "sunniva-achebe",
                "Player control did not pass to named heir Sunniva after ship loss killed Kash!",
            )
            self.assertEqual(account_balance(conn, "sunniva-achebe"), sunniva_before + 212)
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
