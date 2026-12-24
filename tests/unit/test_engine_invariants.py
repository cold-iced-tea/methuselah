"""Unit tests covering real-clock sync, person_dies via attempt, 10-day heir delay, and VOCABULARY v4 content."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import unittest

from methuselah.clock import DEFAULT_START_TIME, add_duration_spec
from methuselah.engine import Engine
from methuselah.ledger import account_balance
from methuselah.operations import RefusalError
from methuselah.situations import evaluate_situation_resolutions, execute_effect, trigger_default_outcome
from tests.scratch import cleanup_scratch, make_test_scratch

REPO_ROOT = Path(__file__).resolve().parents[2]
REAL_CONTENT_DIR = REPO_ROOT / "content"


class EngineInvariantsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = make_test_scratch(self.id(), "unit-invariants")

    def tearDown(self) -> None:
        cleanup_scratch(self.scratch)

    def test_real_clock_writes_explicit_time_advance_and_rebuilds_cleanly(self) -> None:
        now = [1000.0]
        save = self.scratch / "real-clock.db"
        with Engine(save, wall_clock=lambda: now[0]) as eng:
            eng.new_campaign(seed=42, content_dir=REAL_CONTENT_DIR, clock_mode="real")
            t0 = eng.load()["time"]
            # Simulate 600 real seconds passing
            now[0] += 600.0
            t1 = eng.look()["time"]
            self.assertEqual(t1, add_duration_spec(t0, "10m"))
            # Verify rebuild never touches wall clock even if wall clock jumps forward
            now[0] += 999999.0
            rb = eng.rebuild()
            self.assertTrue(rb["ok"])
            self.assertEqual(eng.check()["ok"], True)

    def test_attempt_person_dies_registered_heir_vs_10day_delay_vs_auction(self) -> None:
        # Case 1: Declared outside civic office -> 10-day delayed estate inheritance
        save_delay = self.scratch / "death-delay.db"
        with Engine(save_delay) as eng:
            eng.new_campaign(seed=42, content_dir=REAL_CONTENT_DIR, clock_mode="test")
            eng.move("docks-concourse")
            eng.move("inner-rings-commons")
            eng.move("middle-rings-plaza")
            eng.move("clinic-spinning-ward")
            eng.talk("Sunniva Achebe", topic="hello")
            p_heir = eng.propose_heir_name("Sunniva Achebe")
            eng.confirm(p_heir["proposal_id"], by_player="Name Sunniva")

            sun_before = eng.ledger(storyteller=True)["balances"]["sunniva-achebe"]
            p_die = eng.propose_attempt(
                text="Airlock failure kills Kash",
                acts=[{"act": "die", "who": "$player", "cause": "airlock failure"}],
            )
            eng.confirm(p_die["proposal_id"], by_player="Accept death")

            # Player control passes immediately to Sunniva, estate sits in hold for 10 days!
            b_now = eng.brief()["public"]
            self.assertEqual(b_now["player"]["id"], "sunniva-achebe")
            bals_mid = eng.ledger(storyteller=True)["balances"]
            self.assertEqual(bals_mid["kash"], 0)
            self.assertEqual(bals_mid["sunniva-achebe"], sun_before)
            self.assertEqual(bals_mid["hold:estate-kash"], 212)

            # After 10 days, estate releases to Sunniva!
            eng.wait("10d", through=True)
            led_post = eng.ledger(storyteller=True)
            bals_post = led_post["balances"]
            sun_liv = sum(-ln["delta"] for e in led_post["entries"] if e["type"] == "living_costs" for ln in e["lines"] if ln["account"] == "sunniva-achebe" and ln["delta"] < 0)
            sun_rev = sum(ln["delta"] for e in led_post["entries"] if e["type"] == "employer_revenue" for ln in e["lines"] if ln["account"] == "sunniva-achebe" and ln["delta"] > 0)
            self.assertEqual(bals_post["hold:estate-kash"], 0)
            self.assertEqual(bals_post["sunniva-achebe"], sun_before + 212 - sun_liv + sun_rev)
            self.assertTrue(eng.check()["ok"])

        # Case 2: Registered at port-office -> immediate inheritance
        save_reg = self.scratch / "death-reg.db"
        with Engine(save_reg) as eng:
            eng.new_campaign(seed=42, content_dir=REAL_CONTENT_DIR, clock_mode="test")
            eng.move("docks-concourse")
            eng.move("inner-rings-commons")
            eng.move("middle-rings-plaza")
            eng.move("clinic-spinning-ward")
            eng.talk("Sunniva Achebe", topic="hello")
            eng.move("middle-rings-plaza")
            eng.move("inner-rings-commons")
            eng.move("docks-concourse")
            eng.move("port-office")
            p_heir = eng.propose_heir_name("Sunniva Achebe")
            eng.confirm(p_heir["proposal_id"], by_player="Register Sunniva at port office")
            sun_before = eng.ledger(storyteller=True)["balances"]["sunniva-achebe"]
            p_die = eng.propose_attempt(
                text="Decompression kills Kash",
                acts=[{"act": "die", "who": "$player", "cause": "decompression"}],
            )
            eng.confirm(p_die["proposal_id"], by_player="Accept death")
            bals = eng.ledger(storyteller=True)["balances"]
            self.assertEqual(bals["kash"], 0)
            self.assertEqual(bals["sunniva-achebe"], sun_before + 212)
            self.assertTrue(eng.check()["ok"])

        # Case 3: No heir -> estate goes to public-auction, fresh arrival takes over
        save_auc = self.scratch / "death-auction.db"
        with Engine(save_auc) as eng:
            eng.new_campaign(seed=42, content_dir=REAL_CONTENT_DIR, clock_mode="test")
            p_die = eng.propose_attempt(
                text="Decompression kills Kash",
                acts=[{"act": "die", "who": "$player", "cause": "decompression"}],
            )
            eng.confirm(p_die["proposal_id"], by_player="Accept death")
            bals = eng.ledger(storyteller=True)["balances"]
            self.assertEqual(bals["kash"], 0)
            self.assertEqual(bals["public-auction"], 212)
            self.assertNotEqual(eng.brief()["public"]["player"]["id"], "kash")
            self.assertTrue(eng.check()["ok"])

    def test_v4_content_claim_sale_and_protected_repair_endings_succeed(self) -> None:
        """Verify Finding #3 against v4 templated contract IDs in content/."""
        seen: set[str] = set()
        for seed in range(1, 30):
            save = self.scratch / f"claim-{seed}.db"
            with Engine(save) as eng:
                eng.new_campaign(seed=seed, content_dir=REAL_CONTENT_DIR, clock_mode="test")
                with eng._write_tx():
                    out = trigger_default_outcome(
                        eng.conn,
                        eng.log,
                        sim_time=add_duration_spec(DEFAULT_START_TIME, "14d"),
                        situation_id="drifting-claim-sale",
                    )
                self.assertIsNotNone(out)
                seen.add(out)  # type: ignore[arg-type]
                c = eng.contract_show("contract-kestrel-4-sale", storyteller=True)["contract"]
                self.assertIn(c["status"], ("fulfilled", "breached"))
                self.assertTrue(eng.check()["ok"])
            if len(seen) >= 2:
                break
        self.assertEqual(seen, {"sale-closes-before-audit", "sale-collapses-default"})

        # Protected-source repair resolution with v4 templated contract IDs
        save_rep = self.scratch / "repair-v4.db"
        with Engine(save_rep) as eng:
            eng.new_campaign(seed=42, content_dir=REAL_CONTENT_DIR, clock_mode="test")
            # Walk full real content path: Counter (Wanjiru intro) -> Deck 3 (Dov) -> Repair Yard (Petra) -> Counter (offer) -> Berth 14 (sign)
            eng.talk("wanjiru-lindqvist", topic="dov")
            eng.move("old-company-decks-3")
            p1 = eng.propose_act("talk-former-hand")
            eng.confirm(p1["proposal_id"], by_player="Ask Dov")
            eng.move("wanjiru-counter")
            eng.move("docks-concourse")
            eng.wait("15m")
            eng.move("repair-yard")
            p2 = eng.propose_act("ask-repair-quote")
            eng.confirm(p2["proposal_id"], by_player="Ask Petra")
            eng.move("docks-concourse")
            eng.move("wanjiru-counter")
            p3 = eng.propose_act("offer-repair-loan")
            eng.confirm(p3["proposal_id"], by_player="Hold 200")
            eng.move("berth-14")
            p4 = eng.propose_act("sign-loan-protect-source")
            eng.confirm(p4["proposal_id"], by_player="Ask Oyelaran to sign without naming Dov")

            st = eng.brief(storyteller=True)["storyteller_only"]
            self.assertEqual(st["situations"]["leaking-cargo-seal"]["outcome"], "repair-loan-source-protected")
            sc = eng.contract_show("contract-patient-margin-silence-clause", storyteller=True)["contract"]
            self.assertEqual(sc["status"], "fulfilled")

            # Advance 12 weeks -> scheduled 108% repayment fires cleanly!
            eng.wait("12w", through=True)
            led_end = eng.ledger(storyteller=True)
            bals = led_end["balances"]
            kash_liv = sum(-ln["delta"] for e in led_end["entries"] if e["type"] == "living_costs" for ln in e["lines"] if ln["account"] == "kash" and ln["delta"] < 0)
            wanj_rev = sum(ln["delta"] for e in led_end["entries"] if e["type"] == "employer_revenue" for ln in e["lines"] if ln["account"] == "wanjiru-lindqvist" and ln["delta"] > 0)
            self.assertEqual(bals["kash"], 12 + 216 - kash_liv)
            self.assertEqual(bals["wanjiru-lindqvist"], 1836 + 640 + wanj_rev)
            self.assertTrue(eng.check()["ok"])


if __name__ == "__main__":
    unittest.main()
