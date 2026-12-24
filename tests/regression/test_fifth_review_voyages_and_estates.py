"""Fifth review regression tests for Findings 1, 2, 3, and 8 (voyages, ship loss, grounding, and estates)."""

from __future__ import annotations

import json
import sqlite3
import unittest

from methuselah.engine import Engine
from methuselah.operations import transfer_money
from methuselah.situations import execute_effect
from tests.regression.third_review import (
    HAND,
    MARGIN,
    SEAL,
    TUNDE,
    WANJIRU,
    ReviewCase,
    credits,
    living_cost_paid,
)

CARGO = "veridian-loop-cargo-hand"


class TestFifthReviewVoyagesAndEstates(ReviewCase):
    """Confirmed faults 1, 2, 3, and 8 from docs/reviews/2026-12-23-fifth-review.md."""

    def try_acts(self, acts: list[dict]) -> dict:
        return self.do("attempt", "--text", "test", "--acts", json.dumps(acts))

    # ---------- Finding 1 (CRITICAL): Dead captain strands Patient Margin forever ----------

    def test_01_dead_captain_underway_must_not_strand_ship_and_player_forever(self) -> None:
        """Finding 1 (CRITICAL): Killing Captain Oyelaran underway must not abort arrival and trap Kash aboard forever."""
        self.start(seed=1)
        self.do("job", "take", HAND)
        self.wait("5d")
        self.assertEqual(self.public()["place"]["id"], f"ship:{MARGIN}")

        self.try_acts([{"act": "die", "who": "captain-oyelaran", "hazard": "fight"}])
        self.wait("70d")

        pm = self.world()["ships"][MARGIN]
        self.assertIn(
            pm["status"],
            ("arrived", "berthed", "lost"),
            f"Patient Margin remained stranded in status={pm['status']!r} after day 75",
        )
        self.assertTrue(
            self.world()["situations"][SEAL]["resolved"],
            "leaking-cargo-seal never resolved after dead-captain return",
        )
        self.assertNotEqual(
            self.public()["place"]["id"],
            f"ship:{MARGIN}",
            "Kash is permanently trapped aboard ship:patient-margin",
        )

    # ---------- Finding 2 (HIGH): Ship loss skips NPC crew estate settlement ----------

    def test_02_ship_loss_must_settle_lost_crew_estates_and_repay_player_loan(self) -> None:
        """Finding 2 (HIGH): When Patient Margin is lost with Tunde aboard, Tunde's estate must repay Kash's 120 loan."""
        self.start(seed=3)
        self.ok("talk", "tunde", "--topic", "hello")
        self.do("contract", "offer", "--with", TUNDE, "--title", "gear loan", "--amount", "100", "--interest", "20")
        self.ok("contract", "sign", "contract-0001", "--by", TUNDE)

        # On seed 3 Tunde signs Patient Margin at 13:00 Day 1, sails Day 3, and the ship is lost on Day 63.
        self.wait("70d")
        self.assertEqual(self.world()["ships"][MARGIN]["status"], "lost")

        ledger = self.ledger()
        self.assertEqual(
            ledger["balances"].get(TUNDE, 0),
            0,
            f"Lost crew member Tunde still holds {ledger['balances'].get(TUNDE)} scrip on a dead/missing account",
        )
        self.assertEqual(
            credits(ledger, "kash").count(120),
            1,
            f"Kash did not receive 120 scrip loan repayment when Tunde died on lost Patient Margin: {credits(ledger, 'kash')}",
        )
        self.assertEqual(
            ledger["balances"]["kash"],
            232 - living_cost_paid(ledger, "kash"),
            f"Kash balance mismatch after 120 scrip loan repayment and daily living costs (balance={ledger['balances']['kash']})",
        )
        contract = self.ok("contract", "show", "contract-0001")["contract"]
        self.assertEqual(contract["status"], "fulfilled")

    # ---------- Finding 3 (HIGH): Grounding a ship permanently locks out all ship berths ----------

    def test_03_grounded_ship_must_release_player_from_crew_so_other_berths_can_be_taken(self) -> None:
        """Finding 3 (HIGH): Reporting and grounding Patient Margin must not permanently block taking another berth."""
        self.start(seed=1)
        self.do("job", "take", HAND)
        self.ok("talk", "wanjiru", "--topic", "dov")
        self.ok("move", "old-company-decks-3")
        self.do("act", "talk-former-hand")
        self.ok("move", "wanjiru-counter")
        self.ok("move", "docks-concourse")
        self.ok("move", "port-office")
        self.do("act", "check-public-filing")
        self.do("act", "report-pressurized-inspection")

        pm = self.world()["ships"][MARGIN]
        self.assertEqual(pm["status"], "grounded")
        self.assertNotIn("kash", pm["crew"], "Grounded Patient Margin still lists Kash on its crew roster")

        self.ok("move", "docks-concourse")
        self.ok("move", "berths-north")
        take_vl = self.call("job", "take", CARGO)
        self.assertEqual(
            take_vl.returncode,
            0,
            f"Taking Veridian Loop berth after Patient Margin was grounded failed: {take_vl.combined_output}",
        )

    # ---------- Finding 8 (MEDIUM): Deceased debtor's loan stays active after pending receivable defaults ----------

    def test_08_deceased_debtor_loan_must_close_when_last_pending_receivable_defaults(self) -> None:
        """Finding 8 (MEDIUM): When a dead debtor's only pending receivable defaults on ship loss, partial loans must breach/default."""
        self.start(seed=1)
        self.ok("talk", "wanjiru", "--topic", "hello")
        self.do("contract", "offer", "--with", WANJIRU, "--title", "loan", "--amount", "100", "--interest", "20")
        self.ok("contract", "sign", "contract-0001", "--by", WANJIRU)

        with Engine(self.save) as eng:
            with eng._write_tx():
                transfer_money(
                    eng.conn,
                    eng.log,
                    sim_time=eng._current_time(),
                    from_account=WANJIRU,
                    to_account="kofi-venkataraman",
                    amount=1750,
                    description="Wanjiru spends cash before death",
                )

        # Wanjiru has 50 cash + 640 receivable on Patient Margin: 50 paid, 70 stays open awaiting ship return.
        self.try_acts([{"act": "die", "who": WANJIRU, "hazard": "fight"}])
        self.assertEqual(self.ok("contract", "show", "contract-0001")["contract"]["status"], "active")

        # Patient Margin sails and is lost, defaulting Wanjiru's 640 tab receivable (0 cash, 0 open receivables left).
        self.wait("5d")
        with Engine(self.save) as eng:
            with eng._write_tx():
                execute_effect(
                    eng.conn,
                    eng.log,
                    {"type": "ship_status", "ship": MARGIN, "status": "lost", "note": "Lost in transit"},
                    sim_time=eng._current_time(),
                    situation_id=SEAL,
                    bindings={},
                    player_id="kash",
                    origin="test:loss",
                )
        self.wait("10d")

        contract = self.ok("contract", "show", "contract-0001")["contract"]
        self.assertEqual(
            contract["status"],
            "breached",
            f"Contract stayed {contract['status']!r} on a dead insolvent estate with zero open receivables",
        )
        conn = sqlite3.connect(self.save)
        conn.row_factory = sqlite3.Row
        try:
            obl = conn.execute("SELECT status FROM obligations WHERE contract_id = 'contract-0001'").fetchone()
            debt = conn.execute("SELECT status FROM debts WHERE contract_id = 'contract-0001'").fetchone()
            self.assertEqual(obl["status"], "defaulted")
            self.assertEqual(debt["status"], "defaulted")
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
