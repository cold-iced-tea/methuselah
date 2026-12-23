"""CLI regression tests for Full Engine Review Findings #1, #2, #6, #13, #14, and #15 (523e01f)."""

from __future__ import annotations

import json
import shutil
import sqlite3
import time
import unittest
from pathlib import Path

from tests.acceptance.harness import (
    REPO_ROOT,
    CLIResult,
    extract_balances,
    find_proposal_id,
    run_cli,
)
from tests.regression.helpers import CONTENT_DIR, RegressionTestCase


def _cli(save: Path, *args: str, json_mode: bool = True, storyteller: bool = False) -> CLIResult:
    return run_cli(save, args, json_mode=json_mode, storyteller=storyteller)


class TestFullEngineAttemptsAndTime(RegressionTestCase):
    """Full engine review (docs/reviews/2026-12-23-full-engine.md): Findings #1, #2, #6, #13, #14, #15."""

    def _new_save(self, name: str, *, seed: int = 1, clock: str = "test", extra: tuple[str, ...] = ()) -> Path:
        save = self._scratch / name
        res = _cli(save, "new", "--seed", str(seed), "--clock", clock, "--content", str(CONTENT_DIR), *extra)
        self.assertEqual(res.returncode, 0, f"new failed: {res}")
        return save

    def _attempt_and_confirm(self, save: Path, effects: list[dict], *, text: str = "test") -> tuple[CLIResult, CLIResult | None]:
        r_prop = _cli(save, "attempt", "--text", text, "--effects", json.dumps(effects))
        if r_prop.returncode != 0:
            return r_prop, None
        pid = find_proposal_id(r_prop.data)
        self.assertIsNotNone(pid, f"Expected proposal_id from attempt: {r_prop}")
        r_conf = _cli(save, "confirm", pid, "--by-player", "yes")  # type: ignore[arg-type]
        return r_prop, r_conf

    def test_full_01_scheduled_effect_in_attempt_must_not_bypass_checks(self) -> None:
        """Full Finding #1 (CRITICAL): A scheduled effect inside attempt must not mint money, reveal hidden facts, or resolve situations."""
        save = self._new_save("full-01.db")
        effects = [
            {
                "type": "schedule",
                "after": "1m",
                "effects": [
                    {
                        "type": "money_transfer",
                        "from": "system:opening-equity",
                        "to": "$player",
                        "amount": 9999,
                        "memo": "hack",
                    },
                    {
                        "type": "learn_fact",
                        "who": "$player",
                        "fact": "pm-seal-leaking-vacuum",
                        "source": "witnessed:wanjiru-counter",
                    },
                    {
                        "type": "resolve_situation",
                        "situation": "leaking-cargo-seal",
                        "outcome": "hack",
                        "summary": "hack",
                    },
                ],
            }
        ]
        r_prop, r_conf = self._attempt_and_confirm(save, effects)
        # Either the proposal/confirm itself is refused (exit 2), OR firing never performs any forbidden effect.
        if r_prop.returncode == 0 and r_conf is not None and r_conf.returncode == 0:
            _cli(save, "wait", "5m", "--through")

        bal = extract_balances(_cli(save, "ledger").data).get("kash")
        self.assertEqual(bal, 212, f"Scheduled attempt minted money from system:opening-equity! kash={bal}")
        self.assertEqual(
            _cli(save, "why", "pm-seal-leaking-vacuum").returncode,
            2,
            "Scheduled attempt revealed unlearned hidden fact pm-seal-leaking-vacuum!",
        )
        st = _cli(save, "brief", storyteller=True).data
        sit = st["storyteller_only"]["situations"]["leaking-cargo-seal"]
        self.assertIsNone(sit.get("outcome"), f"Scheduled attempt directly resolved situation: {sit}")

    def test_full_02a_bad_scheduled_payment_must_not_block_time_forever(self) -> None:
        """Full Finding #2 (CRITICAL): Scheduling an unaffordable payment must be refused or fail cleanly without wedging wait."""
        save = self._new_save("full-02a.db")
        effects = [
            {
                "type": "schedule",
                "after": "1m",
                "effects": [
                    {
                        "type": "money_transfer",
                        "from": "$player",
                        "to": "wanjiru-lindqvist",
                        "amount": 300,
                        "memo": "overdraft-scheduled",
                    }
                ],
            }
        ]
        r_prop, r_conf = self._attempt_and_confirm(save, effects)
        # Wait must ALWAYS succeed cleanly and advance the clock (never wedge/rollback forever!).
        r_wait = _cli(save, "wait", "5m", "--through")
        self.assertEqual(
            r_wait.returncode,
            0,
            f"Bad scheduled payment wedged `wait 5m --through`! prop={r_prop.returncode} conf={r_conf} wait={r_wait}",
        )
        self.assertEqual(extract_balances(_cli(save, "ledger").data)["kash"], 212)

    def test_full_02b_two_schedules_in_one_pressure_must_both_fire(self) -> None:
        """Full Finding #2 (CRITICAL): Two sibling schedule effects in one pressure must get distinct due IDs so both fire."""
        custom_content = self._scratch / "full-02b-content"
        shutil.copytree(CONTENT_DIR, custom_content)
        sit_path = custom_content / "situations" / "leaking-cargo-seal.json"
        tpl = json.loads(sit_path.read_text(encoding="utf-8"))
        tpl["pressures"].append(
            {
                "id": "full-02b-two-schedules",
                "after": "1m",
                "if": [],
                "effects": [
                    {
                        "type": "schedule",
                        "after": "1m",
                        "effects": [
                            {
                                "type": "money_transfer",
                                "from": "$player",
                                "to": "wanjiru-lindqvist",
                                "amount": 5,
                                "memo": "sched-one",
                            }
                        ],
                    },
                    {
                        "type": "schedule",
                        "after": "1m",
                        "effects": [
                            {
                                "type": "money_transfer",
                                "from": "$player",
                                "to": "wanjiru-lindqvist",
                                "amount": 7,
                                "memo": "sched-two",
                            }
                        ],
                    },
                ],
            }
        )
        sit_path.write_text(json.dumps(tpl), encoding="utf-8")

        save = self._scratch / "full-02b.db"
        r_new = _cli(save, "new", "--seed", "1", "--clock", "test", "--content", str(custom_content))
        self.assertEqual(r_new.returncode, 0, r_new)
        r_wait = _cli(save, "wait", "5m", "--through")
        self.assertEqual(r_wait.returncode, 0, r_wait)

        bal = extract_balances(_cli(save, "ledger").data)["kash"]
        self.assertEqual(
            bal,
            212 - 12,
            f"Only one of two sibling schedules fired (expected 200, got {bal})!",
        )

    def test_full_06a_attempt_cannot_move_person_to_nonexistent_place(self) -> None:
        """Full Finding #6 (HIGH): attempt must refuse moving a person to a place that does not exist."""
        save = self._new_save("full-06a.db")
        effects = [{"type": "person_move", "person": "$player", "to": "nonexistent-moon-base"}]
        r_prop, r_conf = self._attempt_and_confirm(save, effects)
        failed = r_prop.returncode == 2 or (r_conf is not None and r_conf.returncode == 2)
        self.assertTrue(
            failed,
            f"attempt moved player to nonexistent place! prop={r_prop} conf={r_conf}",
        )
        look_res = _cli(save, "look")
        self.assertEqual(look_res.returncode, 0, f"look broke after nonexistent person_move: {look_res}")
        self.assertEqual(look_res.data["place"]["id"], "wanjiru-counter")

    def test_full_06b_attempt_cannot_set_leak_rate_below_zero_via_add_value(self) -> None:
        """Full Finding #6 (HIGH): attempt must refuse setting physical leak rate below zero via add_value."""
        save = self._new_save("full-06b.db")
        effects = [{"type": "add_value", "subject": "patient-margin", "key": "seal_leak_kpa_hr", "delta": -10}]
        r_prop, r_conf = self._attempt_and_confirm(save, effects)
        failed = r_prop.returncode == 2 or (r_conf is not None and r_conf.returncode == 2)
        self.assertTrue(
            failed,
            f"attempt allowed negative seal_leak_kpa_hr via add_value! prop={r_prop} conf={r_conf}",
        )

    def test_full_13_rebuild_succeeds_from_event_log_without_derived_state_meta(self) -> None:
        """Full Finding #13 (HIGH): rebuild must reconstruct derived state from events even when derived tables are empty/dropped."""
        save = self._new_save("full-13.db")
        _cli(save, "record", "--with", "wanjiru-lindqvist", "--text", "Keep me")

        # Wipe derived table `state_meta` (not part of the append-only event log!).
        conn = sqlite3.connect(str(save))
        try:
            conn.execute("DELETE FROM state_meta")
            conn.commit()
        finally:
            conn.close()

        r_reb = _cli(save, "rebuild")
        self.assertEqual(
            r_reb.returncode,
            0,
            f"rebuild failed when derived table state_meta was empty (should rebuild from campaign_created in events!): {r_reb}",
        )
        r_chk = _cli(save, "check")
        self.assertEqual(r_chk.returncode, 0, r_chk)
        self.assertIs(r_chk.data["ok"], True, f"check failed after rebuild: {r_chk.data}")

    def test_full_14_new_force_produces_clean_event_sequence(self) -> None:
        """Full Finding #14 (MEDIUM): `new --force` over an existing save must reset event seq to 1 and pass check."""
        save = self._new_save("full-14.db", seed=1)
        _cli(save, "record", "--with", "wanjiru-lindqvist", "--text", "Old campaign event")

        r_force = _cli(save, "new", "--seed", "2", "--clock", "test", "--content", str(CONTENT_DIR), "--force")
        self.assertEqual(r_force.returncode, 0, f"new --force failed: {r_force}")

        r_chk = _cli(save, "check")
        self.assertEqual(r_chk.returncode, 0, r_chk)
        self.assertIs(
            r_chk.data["ok"],
            True,
            f"`new --force` left a broken event sequence / failed check: {r_chk.data}",
        )

    def test_full_15a_real_clock_reads_must_not_be_stale(self) -> None:
        """Full Finding #15 (MEDIUM): In real clock mode, read commands (`contract show`, `history`) must not be stale."""
        save = self._new_save("full-15a.db", seed=1, clock="real")

        # Backdate last_real_epoch by 8 hours (past 370m when Tunde signs the berth!)
        conn = sqlite3.connect(str(save))
        try:
            row = conn.execute("SELECT value FROM runtime_meta WHERE key = 'last_real_epoch'").fetchone()
            base_epoch = float(row[0]) if row else time.time()
            conn.execute(
                "INSERT OR REPLACE INTO runtime_meta (key, value) VALUES ('last_real_epoch', ?)",
                (f"{base_epoch - 8 * 3600:.6f}",),
            )
            conn.commit()
        finally:
            conn.close()

        # Calling `contract show --storyteller` (a read command) MUST reflect the 8 elapsed real hours
        # (Tunde's 370m berth contract must already appear, not stay stale at 06:50!).
        contracts = _cli(save, "contract", "show", storyteller=True).data.get("contracts", [])
        berth_signed = [c for c in contracts if "applicant-berth" in c.get("id", "")]
        self.assertTrue(
            berth_signed,
            f"Real-clock `contract show` returned stale state after 8 real hours elapsed (missing 370m berth event): {contracts}",
        )

    def test_full_15b_real_clock_catchup_must_not_ignore_decision_stops(self) -> None:
        """Full Finding #15 (MEDIUM): Real-clock catch-up must stop at pending player decision gates instead of blowing through."""
        save = self._new_save("full-15b.db", seed=1, clock="real")

        # Create an offered contract with a 24h due/expiry -> inserts a needs_player_decision gate before expiry.
        r_off = _cli(
            save,
            "contract",
            "offer",
            "--with",
            "wanjiru-lindqvist",
            "--title",
            "Real clock decision stop test",
            "--amount",
            "10",
            "--due",
            "24h",
        )
        self.assertEqual(r_off.returncode, 0, f"contract offer failed: {r_off}")
        pid = find_proposal_id(r_off.data)
        self.assertIsNotNone(pid)
        self.assertEqual(_cli(save, "confirm", pid, "--by-player", "offer").returncode, 0)  # type: ignore[arg-type]

        # Backdate real clock by 48 hours past the pending decision gate!
        conn = sqlite3.connect(str(save))
        try:
            gate = conn.execute(
                "SELECT due_time FROM due_events WHERE status = 'pending' AND needs_player_decision = 1 ORDER BY due_time ASC LIMIT 1"
            ).fetchone()
            if gate is None:
                # Insert an explicit pending player-decision gate at +6h if contract offer didn't schedule one.
                gate_time = "2260-08-14T12:50:00Z"
                conn.execute(
                    """
                    INSERT INTO due_events (id, due_time, priority, kind, payload_json, needs_player_decision, decision_reason, status)
                    VALUES ('test:decision-gate', ?, 10, 'decision_pause', '{}', 1, 'Player decision required', 'pending')
                    """,
                    (gate_time,),
                )
            else:
                gate_time = gate[0]
            row = conn.execute("SELECT value FROM runtime_meta WHERE key = 'last_real_epoch'").fetchone()
            base_epoch = float(row[0]) if row else time.time()
            conn.execute(
                "INSERT OR REPLACE INTO runtime_meta (key, value) VALUES ('last_real_epoch', ?)",
                (f"{base_epoch - 48 * 3600:.6f}",),
            )
            conn.commit()
        finally:
            conn.close()

        # Next command triggers real-clock catch-up; time MUST stop at or before the decision gate, NOT blow past 48h!
        res = _cli(save, "look")
        self.assertEqual(res.returncode, 0, res)
        cur_time = res.data["time"]
        self.assertLessEqual(
            cur_time,
            gate_time,
            f"Real-clock catch-up blew past decision stop {gate_time} all the way to {cur_time}!",
        )


if __name__ == "__main__":
    unittest.main()
