"""Acceptance tests: impossible actions, multi-process concurrency, rebuild-and-continue, and content isolation."""

from __future__ import annotations

import concurrent.futures
import json
import shutil
import unittest
from pathlib import Path

from tests.acceptance.harness import (
    FIXTURE_CONTENT_DIR,
    MethuselahTestCase,
    extract_balances,
    find_proposal_id,
    run_cli,
)


class TestRefusalsConcurrencyAndReplay(MethuselahTestCase):
    """Covers impossible actions, two processes on one save, edited-content isolation, and rebuild-and-continue."""

    def test_impossible_moves_payments_signatures_and_actions_refused_cleanly(self) -> None:
        save = self.new_game(seed=42)
        before = self.snapshot_world(save)

        # At 06:50, port-office is closed (08:00-18:00), rings-clinic is non-adjacent, docks-counter is current.
        impossible_commands = [
            ("move", "rings-clinic"),          # non-adjacent
            ("move", "port-office"),           # closed at 06:50 (arrival 07:00 < 08:00)
            ("move", "docks-counter"),         # already here
            ("move", "europa-station"),        # nonexistent place
            ("pay", "wanjiru-lindqvist", "0", "--for", "zero"),
            ("pay", "wanjiru-lindqvist", "-25", "--for", "negative"),
            ("pay", "wanjiru-lindqvist", "99999", "--for", "overdraft"),
            ("pay", "kash", "10", "--for", "self"),
            ("pay", "ghost-person", "10", "--for", "unknown"),
            ("contract", "show", "nonexistent-contract"),
            ("contract", "offer", "nonexistent-contract"),
            ("contract", "sign", "nonexistent-contract"),
            ("contract", "sign", "margin-seal-loan", "--by", "oyelaran"),  # not yet offered
            ("contract", "sign", "margin-seal-loan", "--by", "tunde-bhatt"),  # unauthorized signer
            ("job", "take", "nonexistent-job"),
            ("job", "quit"),                   # no active job
            ("promise", "add", "--to", "ghost-person", "--text", "nothing"),
            ("promise", "keep", "prom-999"),
            ("promise", "break", "prom-999"),
            ("heir", "name", "kash"),          # cannot name self
            ("heir", "name", "ghost-person"),
            ("confirm", "prop-999"),
            ("decline", "prop-999"),
            ("wait", "0m"),
            ("wait", "-1h"),
            ("wait", "12z"),
            ("talk", "sunniva-achebe", "--topic", "clinic"),  # not at docks-counter
            ("talk", "ghost-person", "--topic", "hi"),
        ]

        for args in impossible_commands:
            res = self.cli(save, *args)
            self.assert_refused(res, context=f"impossible {args}")
            self.assert_no_hidden_leaks(res, context=f"refusal {args}")

        after = self.snapshot_world(save)
        self.assertEqual(before, after, "Refused actions must leave world state untouched")

        # Double-signing and post-deadline offers must also be refused.
        self.assert_ok(self.cli(save, "wait", "4d", "--through"))
        self.assert_refused(self.cli(save, "contract", "offer", "margin-seal-loan"), context="offer after deadline")
        self.assertIs(self.assert_ok(self.cli(save, "check"))["ok"], True)

    def test_two_processes_racing_double_spend_on_one_save(self) -> None:
        save = self.new_game(seed=42)
        # Player starts with 212 scrip. Propose two 150-scrip payments (each valid on its own, impossible together!).
        p1 = find_proposal_id(self.assert_ok(self.cli(save, "pay", "wanjiru-lindqvist", "150", "--for", "race-1")))
        p2 = find_proposal_id(self.assert_ok(self.cli(save, "pay", "tunde-bhatt", "150", "--for", "race-2")))
        self.assertIsNotNone(p1)
        self.assertIsNotNone(p2)

        # Fire both confirmations concurrently from two separate OS processes!
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(run_cli, save, ["confirm", p1, "--by-player", "race 1"])  # type: ignore[list-item]
            f2 = pool.submit(run_cli, save, ["confirm", p2, "--by-player", "race 2"])  # type: ignore[list-item]
            r1, r2 = f1.result(), f2.result()

        rcs = sorted([r1.returncode, r2.returncode])
        self.assertEqual(rcs, [0, 2], f"Expected exactly one success and one refusal in double-spend race; got r1={r1}, r2={r2}")

        bal = extract_balances(self.assert_ledger_balanced(save, "post-race"))
        self.assertEqual(bal["kash"], 62, f"Double-spend occurred or wrong balance: {bal}")
        self.assertIs(self.assert_ok(self.cli(save, "check"))["ok"], True)

    def test_concurrent_processes_writing_to_one_save_preserve_integrity(self) -> None:
        save = self.new_game(seed=42)

        def worker(idx: int) -> tuple[int, int]:
            r_rec = run_cli(save, ["record", "--with", "wanjiru-lindqvist", "--text", f"CONCURRENT-NOTE-{idx}"])
            r_prop = run_cli(save, ["pay", "wanjiru-lindqvist", "5", "--for", f"tip-{idx}"])
            if r_prop.returncode == 0 and r_prop.data:
                pid = find_proposal_id(r_prop.data)
                if pid:
                    r_conf = run_cli(save, ["confirm", pid, "--by-player", f"tip {idx}"])
                    return r_rec.returncode, r_conf.returncode
            return r_rec.returncode, r_prop.returncode

        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(worker, range(6)))

        succeeded_tips = sum(1 for _, pay_rc in results if pay_rc == 0)
        succeeded_notes = sum(1 for rec_rc, _ in results if rec_rc == 0)
        self.assertEqual(succeeded_notes, 6, f"Expected all 6 notes to succeed cleanly: {results}")
        self.assertEqual(succeeded_tips, 6, f"Expected all 6 valid 5-scrip tips to succeed cleanly: {results}")

        bal = extract_balances(self.assert_ledger_balanced(save, "post-concurrent"))
        self.assertEqual(bal["kash"], 212 - 30)
        self.assertEqual(bal["wanjiru-lindqvist"], 1700 + 30)

        hist_blob = json.dumps(self.assert_ok(self.cli(save, "history")))
        for idx in range(6):
            self.assertIn(f"CONCURRENT-NOTE-{idx}", hist_blob)

        self.assertIs(self.assert_ok(self.cli(save, "check"))["ok"], True)
        self.assert_ok(self.cli(save, "rebuild"))
        self.assertIs(self.assert_ok(self.cli(save, "check"))["ok"], True)

    def test_edited_content_does_not_affect_existing_save(self) -> None:
        content_copy = self._scratch_dir / "mutable-content"
        shutil.copytree(FIXTURE_CONTENT_DIR, content_copy)

        save_control = self.new_game(seed=77, content_dir=FIXTURE_CONTENT_DIR, save_name="control.db")
        save_isolated = self.new_game(seed=77, content_dir=content_copy, save_name="isolated.db")

        # Now vandalize content_copy on disk: alter money, un-hide secrets, delete ships and situations!
        wanjiru_fp = content_copy / "people" / "wanjiru-lindqvist.json"
        wdata = json.loads(wanjiru_fp.read_text(encoding="utf-8"))
        wdata["money"] = 999999
        wdata["name"] = "TAMPERED NAME"
        wanjiru_fp.write_text(json.dumps(wdata), encoding="utf-8")

        seal_fp = content_copy / "facts" / "seal-leak-hidden.json"
        sdata = json.loads(seal_fp.read_text(encoding="utf-8"))
        sdata["hidden"] = False
        sdata["statement"] = "TAMPERED PUBLIC STATEMENT"
        seal_fp.write_text(json.dumps(sdata), encoding="utf-8")

        (content_copy / "ships" / "patient-margin.json").unlink()
        (content_copy / "situations" / "leaking-door-patient-margin.json").unlink()

        # Continue playing both saves identically, including wait 12w + rebuild + check.
        for save in (save_control, save_isolated):
            self.assert_ok(self.cli(save, "talk", "wanjiru-lindqvist", "--topic", "tab"))
            self.execute_authoritative(save, "pay", "wanjiru-lindqvist", "6", "--for", "noodles")
            self.assert_ok(self.cli(save, "move", "berth-14"))
            self.assert_ok(self.cli(save, "wait", "12w", "--through"))
            self.assert_ok(self.cli(save, "rebuild"))

        self.assertEqual(
            self.snapshot_world(save_control),
            self.snapshot_world(save_isolated),
            "Editing or deleting content/ on disk altered an existing save!",
        )

    def test_rebuild_and_continue_stays_identical_to_live_save(self) -> None:
        save_live = self.new_game(seed=55, save_name="live.db")

        # Phase 1: play a mixed sequence of actions.
        self.assert_ok(self.cli(save_live, "talk", "wanjiru-lindqvist", "--topic", "tab"))
        self.execute_authoritative(save_live, "pay", "wanjiru-lindqvist", "6", "--for", "noodles")
        self.execute_authoritative(save_live, "promise", "add", "--to", "wanjiru-lindqvist", "--text", "Return tomorrow")
        self.execute_authoritative(save_live, "job", "take", "counter-shift")
        self.assert_ok(self.cli(save_live, "record", "--with", "wanjiru-lindqvist", "--text", "Phase 1 note"))
        self.assert_ok(self.cli(save_live, "move", "old-company-decks"))
        self.assert_ok(self.cli(save_live, "talk", "dov-amadi", "--topic", "door seal"))
        self.assert_ok(self.cli(save_live, "wait", "2d", "--through"))

        # Checkpoint copy save_live -> save_rebuilt (flushed because every CLI call commits and closes).
        save_rebuilt = self.make_save_path("rebuilt.db")
        for suffix in ("", "-wal", "-shm"):
            src = Path(f"{save_live}{suffix}")
            if src.exists():
                shutil.copy2(src, Path(f"{save_rebuilt}{suffix}"))

        # Rebuild save_rebuilt and verify immediate equivalence.
        self.assert_ok(self.cli(save_rebuilt, "rebuild"))
        self.assertEqual(
            self.snapshot_world(save_live),
            self.snapshot_world(save_rebuilt),
            "Snapshot diverged immediately after rebuild",
        )

        # Phase 2: continue playing BOTH copies with identical actions across departure and 12w resolution.
        for save in (save_live, save_rebuilt):
            self.assert_ok(self.cli(save, "move", "docks-counter"))
            self.execute_authoritative(save, "pay", "tunde-bhatt", "10", "--for", "errand")
            self.assert_ok(self.cli(save, "move", "berth-14"))
            self.assert_ok(self.cli(save, "talk", "teo", "--topic", "readings confirm"))
            self.execute_authoritative(save, "tell", "oyelaran", "--fact", "seal-leak-hidden")
            self.assert_ok(self.cli(save, "wait", "12w", "--through"))
            self.assert_ok(self.cli(save, "move", "docks-counter"))
            self.assert_ok(self.cli(save, "record", "--with", "wanjiru-lindqvist", "--text", "Phase 2 closing note"))

        self.assertEqual(
            self.snapshot_world(save_live),
            self.snapshot_world(save_rebuilt),
            "Rebuilt save diverged from live save when continuing play!",
        )


if __name__ == "__main__":
    unittest.main()
