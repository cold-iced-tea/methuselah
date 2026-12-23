"""Regression tests for Findings #1, #2, #4, #5, and #15 (replay, atomicity, ordering, opening date)."""

from __future__ import annotations

import json
import sqlite3
import unittest
from pathlib import Path

from methuselah.clock import DEFAULT_START_TIME, add_duration_spec
from methuselah.content_loader import load_content_bundle
from methuselah.db import connect, reset_derived_tables, snapshot_derived_state
from methuselah.events import EventLog
from methuselah.knowledge import get_attribute
from methuselah.ledger import LedgerError, account_balance, verify_ledger
from methuselah.operations import ensure_account, transfer_money
from methuselah.queue import next_due_event, mark_due_event_fired
from methuselah.situations import execute_effect, fire_scheduled_effects
from tests.regression.helpers import (
    CONTENT_DIR,
    RegressionTestCase,
    bootstrap_from_content,
    open_engine_db,
    register_all_handlers,
)


class TestReplayAndStorageRegressions(RegressionTestCase):
    """Findings #1, #2, #4, #5, and #15 from docs/reviews/2026-12-23-engine-foundation.md."""

    def test_finding_01_replay_preserves_fact_situation_links(self) -> None:
        """Finding #1 (CRITICAL): Replay must preserve all facts.situation_id links."""
        conn, log = open_engine_db(":memory:")
        try:
            bootstrap_from_content(conn, log, content_dir=CONTENT_DIR, seed=42, instantiate_situations=True)

            live_links = {
                r["id"]: r["situation_id"]
                for r in conn.execute("SELECT id, situation_id FROM facts ORDER BY id ASC").fetchall()
            }
            linked_before = {fid: sid for fid, sid in live_links.items() if sid is not None}
            self.assertGreaterEqual(
                len(linked_before),
                15,
                f"Expected at least 15 facts linked to situations before replay, found {len(linked_before)}",
            )
            snap_before = snapshot_derived_state(conn)

            reset_derived_tables(conn)
            log.replay_all()

            replayed_links = {
                r["id"]: r["situation_id"]
                for r in conn.execute("SELECT id, situation_id FROM facts ORDER BY id ASC").fetchall()
            }
            self.assertEqual(
                replayed_links,
                live_links,
                "Replay lost facts.situation_id links (became NULL after reset + replay)",
            )
            self.assertEqual(snapshot_derived_state(conn), snap_before)
        finally:
            conn.close()

    def test_finding_02_failed_rebuild_must_not_commit_half_state(self) -> None:
        """Finding #2 (CRITICAL): A rebuild that fails mid-replay must leave prior committed state intact."""
        db_path = self._scratch / "rebuild-atomic.db"
        conn, log = open_engine_db(db_path)
        try:
            bootstrap_from_content(conn, log, content_dir=CONTENT_DIR, seed=42, instantiate_situations=False)
            conn.commit()
            expected_people_count = conn.execute("SELECT COUNT(*) FROM people").fetchone()[0]
            expected_kash_bal = account_balance(conn, "kash")
            self.assertGreater(expected_people_count, 10)
            self.assertEqual(expected_kash_bal, 212)

            # Register a failing projector so replay aborts partway through.
            def _boom(_conn: sqlite3.Connection, _event: dict) -> None:
                raise RuntimeError("Simulated mid-replay failure")

            log.register("person_added", _boom)

            with self.assertRaises(RuntimeError):
                try:
                    reset_derived_tables(conn)
                    log.replay_all()
                except Exception:
                    conn.rollback()
                    raise
        finally:
            conn.close()

        # Re-open fresh connection: prior committed state must NOT have been wiped or half-committed!
        verify_conn = connect(db_path)
        try:
            actual_people_count = verify_conn.execute("SELECT COUNT(*) FROM people").fetchone()[0]
            self.assertEqual(
                actual_people_count,
                expected_people_count,
                "Failed rebuild committed a wiped/half-rebuilt derived state instead of rolling back atomically!",
            )
            self.assertEqual(account_balance(verify_conn, "kash"), expected_kash_bal)
        finally:
            verify_conn.close()

    def test_finding_04_caught_projector_error_must_not_destroy_money(self) -> None:
        """Finding #4 (HIGH): A failed ledger projection must roll back atomically and never destroy money."""
        conn, log = open_engine_db(":memory:")
        try:
            t0 = DEFAULT_START_TIME
            ensure_account(conn, log, sim_time=t0, account_id="system:equity", owner_type="system", allow_negative=True)
            ensure_account(conn, log, sim_time=t0, account_id="kash", owner_type="person", owner_id="kash")
            transfer_money(
                conn,
                log,
                sim_time=t0,
                from_account="system:equity",
                to_account="kash",
                amount=212,
                description="Opening",
            )
            conn.commit()
            seq_before = log.last_seq()

            # Line 1 debits kash by 100; line 2 fails on nonexistent recipient account.
            with self.assertRaises(LedgerError):
                log.append(
                    sim_time=t0,
                    event_type="ledger_posted",
                    actor_id="kash",
                    payload={
                        "entry_type": "transfer",
                        "description": "Transfer to missing account",
                        "lines": [
                            {"account_id": "kash", "delta": -100},
                            {"account_id": "nonexistent-account", "delta": 100},
                        ],
                    },
                )

            # After catching the error, kash's money, ledger balance, and event log must all be uncorrupted!
            self.assertEqual(
                account_balance(conn, "kash"),
                212,
                "Caught projector error destroyed 100 scrip from kash's balance!",
            )
            self.assertEqual(
                verify_ledger(conn),
                [],
                f"Caught projector error left ledger unbalanced: {verify_ledger(conn)}",
            )
            self.assertEqual(
                log.last_seq(),
                seq_before,
                "Failed event remained appended to event log after projector failure!",
            )
        finally:
            conn.close()

    def test_finding_05_long_wait_and_split_waits_order_tied_scheduled_effects_identically(self) -> None:
        """Finding #5 (HIGH): Tied scheduled effects must fire in the same order regardless of log length / wait splits."""
        def run_scenario(*, extra_wait_steps_before_first: int) -> str | None:
            conn, log = open_engine_db(":memory:")
            try:
                t0 = DEFAULT_START_TIME
                log.append(
                    sim_time=t0,
                    event_type="campaign_created",
                    actor_id="system",
                    visibility="system",
                    payload={
                        "seed": 42,
                        "engine_version": "0.1",
                        "clock_mode": "test",
                        "start_time": t0,
                        "player_id": "kash",
                        "start_place": "counter",
                        "currency": "scrip",
                        "content_bundle": {},
                    },
                )
                # Simulate split waits appending time_advanced events before scheduling effects,
                # pushing log.last_seq() across the 9 -> 10 digit boundary!
                cur_t = t0
                for step in range(extra_wait_steps_before_first):
                    cur_t = add_duration_spec(cur_t, "1m")
                    log.append(
                        sim_time=cur_t,
                        event_type="time_advanced",
                        actor_id="system",
                        visibility="system",
                        payload={"from_time": t0, "to_time": cur_t},
                    )

                # Schedule two effects at the exact same due_time and priority:
                # First sets winner="first", second sets winner="second" (so last writer wins).
                # If due IDs use unpadded log.last_seq(), seq 9 vs seq 10 sorts "10" BEFORE "9"!
                eff_first = {
                    "type": "schedule",
                    "after": "1d",
                    "effects": [{"type": "set_value", "subject": "contest", "key": "winner", "value": "first"}],
                }
                eff_second = {
                    "type": "schedule",
                    "after": "1d",
                    "effects": [{"type": "set_value", "subject": "contest", "key": "winner", "value": "second"}],
                }
                execute_effect(conn, log, eff_first, sim_time=cur_t, situation_id="sit-a", bindings={}, player_id="kash")
                execute_effect(conn, log, eff_second, sim_time=cur_t, situation_id="sit-a", bindings={}, player_id="kash")

                target_t = add_duration_spec(cur_t, "2d")
                while True:
                    ev = next_due_event(conn, up_to_time=target_t)
                    if ev is None:
                        break
                    mark_due_event_fired(log, sim_time=ev["due_time"], due_id=ev["id"])
                    if ev["kind"] == "scheduled_effects":
                        fire_scheduled_effects(conn, log, sim_time=ev["due_time"], payload=ev["payload"])
                return get_attribute(conn, "contest", "winner")
            finally:
                conn.close()

        # In single-step (seq 2 & 3), first fires then second -> winner is "second".
        # With 7 extra split wait events before scheduling, first gets seq 9 and second gets seq 10:
        # lexicographically "...-10" < "...-9", flipping the firing order to winner == "first"!
        winner_long = run_scenario(extra_wait_steps_before_first=0)
        winner_split = run_scenario(extra_wait_steps_before_first=7)
        self.assertEqual(winner_long, "second")
        self.assertEqual(
            winner_split,
            winner_long,
            f"Tied scheduled effects reversed order under split waits: long={winner_long!r}, split={winner_split!r}",
        )

    def test_finding_15_opening_json_epoch_date_is_respected(self) -> None:
        """Finding #15 (MEDIUM): load_content_bundle must use opening.json's 'epoch' as campaign start_time."""
        cdir = self._scratch / "content-epoch"
        (cdir / "places").mkdir(parents=True)
        (cdir / "places" / "dock.json").write_text(
            json.dumps({"id": "dock", "name": "Dock", "description": "A dock", "exits": []}),
            encoding="utf-8",
        )
        custom_epoch = "2261-03-20T11:15"
        (cdir / "opening.json").write_text(
            json.dumps(
                {
                    "id": "opening",
                    "epoch": custom_epoch,
                    "start_place": "dock",
                    "text": "You step onto the dock.",
                }
            ),
            encoding="utf-8",
        )

        bundle = load_content_bundle(cdir)
        self.assertTrue(
            str(bundle["start_time"]).startswith(custom_epoch),
            f"opening.json epoch {custom_epoch!r} was ignored; got start_time={bundle['start_time']!r}",
        )


if __name__ == "__main__":
    unittest.main()
