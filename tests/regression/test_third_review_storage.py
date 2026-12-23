"""Findings 1–3. Only corrupt disposable test saves, always recover through the CLI."""

import json
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

from tests.regression.third_review import MARGIN, SEAL, ReviewCase, pressure


class TestStorage(ReviewCase):
    def test_01_malformed_queued_work_fails_once_and_time_continues(self):
        # Emulate a legacy save, even if new now rejects invalid content up front.
        schedule = {"type": "schedule", "after": "1m", "effects": [
            {"type": "money_transfer", "from": "$creditor", "to": "$applicant", "amount": 5},
            {"type": "set_value", "subject": "$ship", "key": "seal_leak_kpa_hr", "value": 0.1}
        ]}
        self.start(pressure("1m", schedule))
        self.wait("1m")
        before = self.ledger()
        with closing(sqlite3.connect(self.save)) as conn, conn:
            due_id, raw = conn.execute(
                "SELECT id, payload_json FROM due_events WHERE kind='scheduled_effects' "
                "AND status='pending' ORDER BY due_time LIMIT 1"
            ).fetchone()
            payload = json.loads(raw)
            del payload["effects"][-1]["value"]
            conn.execute("UPDATE due_events SET payload_json=? WHERE id=?", (json.dumps(payload), due_id))
        self.wait("2m")
        self.assertEqual(self.ledger(), before, "The failed work left a partial payment")
        self.wait("1d")
        self.assertEqual(self.public()["game_minute"], 1443)
        events = self.ok("history", "--search", due_id, storyteller=True)["events"]
        failures = [e for e in events if e["type"] == "due_event_failed"]
        self.assertEqual(len(failures), 1, events)

    def test_02_simultaneous_consequences_do_not_replace_each_other_or_departure(self):
        # Same origin, same time, different consequences. Both must survive a replay.
        notices = ["left tide marker", "right tide marker"]
        schedules = [
            {"type": "schedule", "after": "1m", "effects": [
                {"type": "emit_trace", "where": "$counter", "text": text, "visibility": "public"}
            ]}
            for text in notices
        ]
        self.start(pressure("1m", *schedules))
        self.wait("1m")
        self.ok("rebuild")
        self.wait("12w")
        world = self.world()
        for text in notices:
            self.assertEqual([row["text"] for row in world["traces"]].count(text), 1)
        self.assertTrue(world["situations"][SEAL]["resolved"])
        self.assertNotIn(world["ships"][MARGIN]["status"], {"departed", "in_transit"})
        self.inspect_save()

    def test_03_rebuild_refuses_log_gap_without_replacing_live_state(self):
        self.start()
        self.do("pay", "tunde", "100", "--for", "freight")
        self.wait("1h")
        before = self.ledger()
        self.assertEqual(before["balances"]["kash"], 112)
        with closing(sqlite3.connect(self.save)) as conn, conn:
            deleted = conn.execute(
                "DELETE FROM events WHERE seq=? AND event_type='ledger_posted'",
                (before["entries"][-1]["seq"],),
            )
            self.assertEqual(deleted.rowcount, 1)
        self.assertFalse(self.ok("check")["ok"])
        result = self.call("rebuild")
        with self.subTest("exit status"):
            self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.ledger(), before, "A failed rebuild replaced the live ledger")

    def test_03_backup_includes_committed_changes_while_reader_holds_old_snapshot(self):
        self.start()
        copy = self.make_save_path("backup.db")
        # A reader pins the original snapshot. The writer can be waiting for a
        # close-time WAL checkpoint even though its transaction already committed.
        with ThreadPoolExecutor(max_workers=1) as pool, closing(sqlite3.connect(self.save)) as reader:
            reader.execute("BEGIN")
            count = "SELECT count(*) FROM events"
            original = reader.execute(count).fetchone()[0]
            writer = pool.submit(self.wait, "1d")
            with closing(sqlite3.connect(self.save)) as observer:
                deadline = time.monotonic() + 3
                while observer.execute(count).fetchone()[0] == original:
                    if writer.done():
                        writer.result()
                    self.assertLess(time.monotonic(), deadline, "No committed time advance")
                    time.sleep(0.02)
            self.assertEqual(reader.execute(count).fetchone()[0], original)
            self.ok("backup", str(copy))
        writer.result()
        self.assertEqual(self.public()["game_minute"], 1440)
        self.assertEqual(self.assert_ok(self.cli(copy, "brief")), self.ok("brief"))
        self.assertEqual(self.assert_ok(self.cli(copy, "check")), {"ok": True})
