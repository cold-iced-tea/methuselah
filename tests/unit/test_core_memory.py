"""Unit tests for the append-only event log, double-entry ledger, and immutable knowledge claims."""

from __future__ import annotations

import unittest

from methuselah.clock import (
    DEFAULT_START_TIME,
    add_duration_spec,
    parse_days_spec,
    parse_duration_seconds,
    parse_time_of_day_minutes,
)
from methuselah.db import connect, init_schema, reset_derived_tables, snapshot_derived_state
from methuselah.events import EventLog
from methuselah.knowledge import (
    KnowledgeError,
    person_claims,
    person_knows,
    player_visible_fact_lookup,
    register_knowledge_handlers,
    verify_knowledge,
)
from methuselah.ledger import (
    LedgerError,
    account_balance,
    register_ledger_handlers,
    verify_ledger,
)


class CoreMemoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn = connect(":memory:")
        init_schema(self.conn)
        self.log = EventLog(self.conn)
        register_ledger_handlers(self.log)
        register_knowledge_handlers(self.log)

    def tearDown(self) -> None:
        self.conn.close()

    def test_duration_and_schedule_parsers(self) -> None:
        self.assertEqual(parse_duration_seconds("90m"), 5400)
        self.assertEqual(parse_duration_seconds("4h"), 14400)
        self.assertEqual(parse_duration_seconds("2d"), 172800)
        self.assertEqual(parse_duration_seconds("12w"), 12 * 7 * 86400)
        self.assertEqual(parse_duration_seconds("6h10m"), 6 * 3600 + 600)
        self.assertEqual(
            add_duration_spec(DEFAULT_START_TIME, "90m"),
            "2260-08-14T08:20:00Z",
        )
        self.assertEqual(parse_time_of_day_minutes("06:30"), 390)
        self.assertEqual(parse_time_of_day_minutes(22), 1320)
        self.assertEqual(parse_days_spec("mon-fri"), {0, 1, 2, 3, 4})
        self.assertEqual(parse_days_spec("daily"), {0, 1, 2, 3, 4, 5, 6})
        self.assertEqual(parse_days_spec(["sat", "sun"]), {5, 6})

    def test_event_hash_chain_and_tamper_detection(self) -> None:
        self.log.append(
            sim_time=DEFAULT_START_TIME,
            event_type="account_created",
            payload={"account_id": "sys:equity", "owner_type": "system", "name": "Equity", "allow_negative": True},
        )
        self.log.append(
            sim_time=DEFAULT_START_TIME,
            event_type="account_created",
            payload={"account_id": "person:kash", "owner_type": "person", "owner_id": "kash", "name": "Kash"},
        )
        self.assertEqual(self.log.verify_chain(), [])

        # Tamper with event 2 payload directly in SQLite and confirm check catches it.
        self.conn.execute(
            "UPDATE events SET payload_json = '{\"tampered\":true}' WHERE seq = 2"
        )
        errors = self.log.verify_chain()
        self.assertTrue(any("event_hash mismatch" in e for e in errors))

    def test_double_entry_ledger_hold_and_refusal(self) -> None:
        t0 = DEFAULT_START_TIME
        for acc in [
            {"account_id": "sys:equity", "owner_type": "system", "name": "Equity", "allow_negative": True},
            {"account_id": "kash", "owner_type": "person", "owner_id": "kash", "name": "Kash"},
            {"account_id": "wanjiru", "owner_type": "person", "owner_id": "wanjiru", "name": "Wanjiru"},
            {"account_id": "hold:c1", "owner_type": "hold", "owner_id": "c1", "name": "Hold c1"},
            {"account_id": "fitter", "owner_type": "entity", "owner_id": "fitter", "name": "Fitter"},
        ]:
            self.log.append(sim_time=t0, event_type="account_created", payload=acc)

        self.log.append(
            sim_time=t0,
            event_type="ledger_posted",
            payload={
                "entry_type": "opening",
                "description": "Opening balances",
                "lines": [
                    {"account_id": "sys:equity", "delta": -1944},
                    {"account_id": "kash", "delta": 244},
                    {"account_id": "wanjiru", "delta": 1700},
                ],
            },
        )

        # Unbalanced entry rejected
        with self.assertRaises(LedgerError):
            self.log.append(
                sim_time=t0,
                event_type="ledger_posted",
                payload={
                    "entry_type": "bad",
                    "description": "Unbalanced",
                    "lines": [
                        {"account_id": "kash", "delta": -10},
                        {"account_id": "wanjiru", "delta": 5},
                    ],
                },
            )
        self.conn.rollback()

        # Re-seed clean DB for hold + release test
        self.conn.close()
        self.setUp()
        for acc in [
            {"account_id": "sys:equity", "owner_type": "system", "name": "Equity", "allow_negative": True},
            {"account_id": "kash", "owner_type": "person", "owner_id": "kash", "name": "Kash"},
            {"account_id": "wanjiru", "owner_type": "person", "owner_id": "wanjiru", "name": "Wanjiru"},
            {"account_id": "hold:c1", "owner_type": "hold", "owner_id": "c1", "name": "Hold c1"},
            {"account_id": "fitter", "owner_type": "entity", "owner_id": "fitter", "name": "Fitter"},
        ]:
            self.log.append(sim_time=t0, event_type="account_created", payload=acc)

        self.log.append(
            sim_time=t0,
            event_type="ledger_posted",
            payload={
                "entry_type": "opening",
                "description": "Opening balances",
                "lines": [
                    {"account_id": "sys:equity", "delta": -1944},
                    {"account_id": "kash", "delta": 244},
                    {"account_id": "wanjiru", "delta": 1700},
                ],
            },
        )
        # Hold 200 + 1700 -> 1900 in hold:c1
        self.log.append(
            sim_time=t0,
            event_type="ledger_posted",
            payload={
                "entry_type": "contract_hold",
                "description": "Hold funds for repair",
                "lines": [
                    {"account_id": "kash", "delta": -200},
                    {"account_id": "wanjiru", "delta": -1700},
                    {"account_id": "hold:c1", "delta": 1900},
                ],
            },
        )
        self.assertEqual(account_balance(self.conn, "kash"), 44)
        self.assertEqual(account_balance(self.conn, "wanjiru"), 0)
        self.assertEqual(account_balance(self.conn, "hold:c1"), 1900)

        # Release 1900 to fitter
        self.log.append(
            sim_time=t0,
            event_type="ledger_posted",
            payload={
                "entry_type": "contract_release",
                "description": "Release repair funds to fitter",
                "lines": [
                    {"account_id": "hold:c1", "delta": -1900},
                    {"account_id": "fitter", "delta": 1900},
                ],
            },
        )
        self.assertEqual(account_balance(self.conn, "hold:c1"), 0)
        self.assertEqual(account_balance(self.conn, "fitter"), 1900)
        self.assertEqual(verify_ledger(self.conn), [])

    def test_immutable_claims_pre_lookup_filtering_and_rebuild(self) -> None:
        t0 = DEFAULT_START_TIME
        t1 = add_duration_spec(t0, "30m")
        t2 = add_duration_spec(t0, "60m")

        self.log.append(
            sim_time=t0,
            event_type="fact_recorded",
            payload={
                "fact_id": "seal-leak",
                "summary": "Inner cargo door seal leaks in vacuum.",
                "hidden": True,
                "is_true": True,
                "about": ["patient-margin"],
            },
        )
        self.log.append(
            sim_time=t0,
            event_type="fact_recorded",
            payload={
                "fact_id": "ceres-gravity",
                "summary": "Ceres surface gravity is 0.03 g.",
                "hidden": False,
                "is_true": True,
                "about": ["ceres"],
            },
        )

        # Before learning, hidden fact and nonexistent fact both return None from pre-lookup filter.
        self.assertIsNone(player_visible_fact_lookup(self.conn, "kash", "seal-leak"))
        self.assertIsNone(player_visible_fact_lookup(self.conn, "kash", "does-not-exist"))
        self.assertIsNotNone(player_visible_fact_lookup(self.conn, "kash", "ceres-gravity"))

        # Dov and Teo hold the same fact from different sources; Dov asks to keep source private.
        self.log.append(
            sim_time=t0,
            event_type="knowledge_claimed",
            payload={
                "person_id": "dov",
                "fact_id": "seal-leak",
                "belief": "The inner door leaks 1.1 kPa/h by week nine.",
                "source_type": "direct_observation",
            },
        )
        self.log.append(
            sim_time=t1,
            event_type="knowledge_claimed",
            payload={
                "person_id": "kash",
                "fact_id": "seal-leak",
                "belief": "The inner door leaks in vacuum.",
                "source_type": "told_by",
                "source_person_id": "dov",
                "keep_source_private": True,
            },
        )
        self.log.append(
            sim_time=t2,
            event_type="knowledge_claimed",
            payload={
                "person_id": "kash",
                "fact_id": "seal-leak",
                "belief": "Teo confirmed he watched the pressure gauge drop.",
                "source_type": "told_by",
                "source_person_id": "teo",
                "keep_source_private": False,
            },
        )

        self.assertTrue(person_knows(self.conn, "kash", "seal-leak"))
        self.assertIsNotNone(player_visible_fact_lookup(self.conn, "kash", "seal-leak"))
        kash_claims = person_claims(self.conn, "kash", "seal-leak")
        self.assertEqual(len(kash_claims), 2)
        self.assertEqual(kash_claims[0]["source_person_id"], "dov")
        self.assertTrue(kash_claims[0]["keep_source_private"])
        self.assertEqual(kash_claims[1]["source_person_id"], "teo")
        self.assertFalse(kash_claims[1]["keep_source_private"])
        self.assertEqual(verify_knowledge(self.conn), [])

        # Missing source_type fails
        with self.assertRaises(KnowledgeError):
            self.log.append(
                sim_time=t2,
                event_type="knowledge_claimed",
                payload={"person_id": "teo", "fact_id": "seal-leak", "source_type": ""},
            )
        self.conn.rollback()

        # Verify exact derived-state rebuild from event log alone
        live_snapshot = snapshot_derived_state(self.conn)
        reset_derived_tables(self.conn)
        self.log.replay_all()
        rebuilt_snapshot = snapshot_derived_state(self.conn)
        self.assertEqual(live_snapshot, rebuilt_snapshot)


if __name__ == "__main__":
    unittest.main()
