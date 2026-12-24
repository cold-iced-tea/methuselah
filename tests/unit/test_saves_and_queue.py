"""Unit tests for safe backup, verified copy-based rebuild, and resilient queue handling (Part E)."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import unittest

from methuselah.engine import Engine
from methuselah.queue import PRIORITY_PRESSURE, schedule_due_event
from tests.scratch import cleanup_scratch, make_test_scratch

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTENT_DIR = REPO_ROOT / "content"


def _cli(save: Path, *args: str, json_mode: bool = True, storyteller: bool = False) -> tuple[int, dict | str]:
    cmd = [sys.executable, "-m", "methuselah", "--save", str(save)]
    if json_mode:
        cmd.append("--json")
    if storyteller:
        cmd.append("--storyteller")
    cmd.extend(args)
    proc = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True)
    if json_mode:
        return proc.returncode, json.loads(proc.stdout)
    return proc.returncode, proc.stdout


class TestSavesAndQueue(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = make_test_scratch(self.id(), "unit-saves")

    def tearDown(self) -> None:
        cleanup_scratch(self.scratch)

    def _new_save(self, name: str = "game.db") -> Path:
        save = self.scratch / name
        rc, d = _cli(save, "new", "--seed", "1", "--clock", "test", "--content", str(CONTENT_DIR))
        self.assertEqual(rc, 0, d)
        return save

    def test_backup_succeeds_with_open_reader_and_reports_busy_checkpoint(self) -> None:
        save = self._new_save("live.db")
        dest = self.scratch / "backup.db"

        reader = sqlite3.connect(str(save))
        try:
            reader.execute("BEGIN")
            before_count = reader.execute("SELECT COUNT(*) FROM events").fetchone()[0]

            rc_w, d_w = _cli(save, "wait", "1d", "--through")
            self.assertEqual(rc_w, 0, d_w)

            rc_b, d_b = _cli(save, "backup", str(dest))
            self.assertEqual(rc_b, 0, d_b)
            self.assertTrue(d_b["data"]["checkpoint_busy"], d_b)
            self.assertIn("warning", d_b["data"])
            self.assertGreater(d_b["data"]["event_count"], before_count)
        finally:
            reader.close()

        # Backup must be complete, valid, and match the live save!
        rc_cl, d_cl = _cli(save, "check", storyteller=True)
        rc_cb, d_cb = _cli(dest, "check", storyteller=True)
        self.assertEqual(rc_cb, 0, d_cb)
        self.assertTrue(d_cb["data"]["ok"], d_cb)
        self.assertEqual(d_cb["data"]["event_count"], d_cl["data"]["event_count"])
        self.assertEqual(_cli(dest, "brief")[1]["data"], _cli(save, "brief")[1]["data"])

        # Text output for backup is clean prose, never raw JSON
        dest2 = self.scratch / "backup-text.db"
        rc_t, txt = _cli(save, "backup", "--to", str(dest2), json_mode=False)
        self.assertEqual(rc_t, 0, txt)
        self.assertIn("Backup saved to", txt)
        self.assertFalse(txt.lstrip().startswith("{"))

        # Backing up onto the live save itself is refused
        rc_same, d_same = _cli(save, "backup", str(save))
        self.assertEqual(rc_same, 2, d_same)

    def test_rebuild_refuses_corrupted_chain_and_leaves_save_untouched(self) -> None:
        save = self._new_save("corrupt.db")
        rc_p, d_p = _cli(save, "pay", "tunde-bhatt", "100", "--for", "freight")
        self.assertEqual(rc_p, 0, d_p)
        self.assertEqual(_cli(save, "confirm", d_p["data"]["proposal_id"], "--by-player", "Yes")[0], 0)
        self.assertEqual(_cli(save, "wait", "1h", "--through")[0], 0)

        _, led_before = _cli(save, "ledger", storyteller=True)
        self.assertEqual(led_before["data"]["balances"]["kash"], 112)

        # Simulate damage: delete last ledger_posted event from the append-only log
        conn = sqlite3.connect(str(save))
        try:
            seq = conn.execute(
                "SELECT seq FROM events WHERE event_type = 'ledger_posted' ORDER BY seq DESC LIMIT 1"
            ).fetchone()[0]
            conn.execute("DELETE FROM events WHERE seq = ?", (seq,))
            conn.commit()
        finally:
            conn.close()

        rc_r, d_r = _cli(save, "rebuild")
        self.assertNotEqual(rc_r, 0, d_r)
        self.assertIs(d_r["ok"], False)

        # Original save must be completely untouched (Kash still 112, NOT 212!)
        _, led_after = _cli(save, "ledger", storyteller=True)
        self.assertEqual(led_after["data"]["balances"]["kash"], 112)
        self.assertEqual(led_after["data"], led_before["data"])

        # No leftover temporary rebuild files next to save
        leftovers = [p for p in self.scratch.iterdir() if ".rebuild-" in p.name]
        self.assertEqual(leftovers, [])

    def test_malformed_queued_work_fails_terminally_and_never_blocks_time(self) -> None:
        save = self._new_save("malformed.db")
        with Engine(save) as eng:
            with eng._write_tx():
                schedule_due_event(
                    eng.log,
                    sim_time=eng._current_time(),
                    due_id="bad:missing-value",
                    due_time="2260-08-14T06:51:00Z",
                    priority=PRIORITY_PRESSURE,
                    kind="scheduled_effects",
                    payload={
                        "effects": [
                            {"type": "money_transfer", "from": "wanjiru-lindqvist", "to": "tunde-bhatt", "amount": 5},
                            {"type": "set_value", "subject": "patient-margin", "key": "seal_leak_kpa_hr"},
                        ]
                    },
                )

        _, led_before = _cli(save, "ledger", storyteller=True)
        rc_w, d_w = _cli(save, "wait", "5m", "--through")
        self.assertEqual(rc_w, 0, d_w)
        # Partial payment rolled back cleanly inside savepoint
        _, led_after = _cli(save, "ledger", storyteller=True)
        self.assertEqual(led_after["data"], led_before["data"])

        # Subsequent waits advance normally and integrity check stays green!
        rc_w2, d_w2 = _cli(save, "wait", "1d", "--through")
        self.assertEqual(rc_w2, 0, d_w2)
        rc_c, d_c = _cli(save, "check", storyteller=True)
        self.assertEqual(rc_c, 0, d_c)
        self.assertTrue(d_c["data"]["ok"], d_c)

        conn = sqlite3.connect(str(save))
        try:
            row = conn.execute("SELECT status FROM due_events WHERE id = 'bad:missing-value'").fetchone()
            self.assertEqual(row[0], "failed")
        finally:
            conn.close()

    def test_duplicate_pending_queue_id_is_rejected(self) -> None:
        save = self._new_save("dup-queue.db")
        with Engine(save) as eng:
            with eng._write_tx():
                with self.assertRaises(ValueError):
                    schedule_due_event(
                        eng.log,
                        sim_time=eng._current_time(),
                        due_id="sit:leaking-cargo-seal:default",
                        due_time="2260-08-14T06:55:00Z",
                        priority=PRIORITY_PRESSURE,
                        kind="scheduled_effects",
                        payload={"effects": []},
                    )
        rc_c, d_c = _cli(save, "check", storyteller=True)
        self.assertEqual(rc_c, 0, d_c)
        self.assertTrue(d_c["data"]["ok"], d_c)

    def test_rebuild_runs_same_full_checks_as_check_including_obligations_and_queue(self) -> None:
        """Fifth review note: rebuild must validate obligations and appointment/queue invariants like check."""
        from unittest import mock
        from methuselah.operations import RefusalError
        import methuselah.saves as saves_mod

        save = self._new_save("full-check-rebuild.db")
        rc_c, d_c = _cli(save, "check", storyteller=True)
        self.assertEqual(rc_c, 0, d_c)
        self.assertIn("obligations", d_c["data"]["checks"])
        self.assertIn("appointments_and_queue", d_c["data"]["checks"])

        # If verify_obligations reports an error on the rebuilt copy, rebuild MUST fail and leave save untouched!
        with mock.patch.object(saves_mod, "verify_obligations", return_value=["synthetic obligation mismatch"]):
            with Engine(save) as eng:
                with self.assertRaises(RefusalError) as ctx:
                    eng.rebuild()
                self.assertIn("synthetic obligation mismatch", str(ctx.exception))

        # If verify_appointments_promises_and_queue reports an error, rebuild MUST also fail!
        with mock.patch.object(
            saves_mod,
            "verify_appointments_promises_and_queue",
            return_value=["synthetic overdue appointment"],
        ):
            with Engine(save) as eng:
                with self.assertRaises(RefusalError) as ctx:
                    eng.rebuild()
                self.assertIn("synthetic overdue appointment", str(ctx.exception))

        # Live save remains completely intact and healthy.
        rc_c2, d_c2 = _cli(save, "check", storyteller=True)
        self.assertEqual(rc_c2, 0, d_c2)
        self.assertTrue(d_c2["data"]["ok"], d_c2)


if __name__ == "__main__":
    unittest.main()
