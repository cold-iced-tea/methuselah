"""Unit tests for Part B (obligations, holds, berths, estates, voyages) and Part G (heir replay location)."""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from methuselah.clock import DEFAULT_START_TIME, add_duration_spec
from methuselah.engine import Engine
from methuselah.ledger import account_balance
from methuselah.obligations import (
    apply_contract_set,
    arrive_ship,
    assert_valid_payee,
    book_ship_berth,
    depart_ship,
    is_reserved_account,
    lose_ship,
    offer_contract_now,
    pay_obligation,
    process_person_death,
    sign_contract_now,
    verify_hold_integrity,
)
from methuselah.operations import RefusalError, transfer_money
from methuselah.situations import evaluate_situation_resolutions, execute_effect
from tests.scratch import cleanup_scratch, make_test_scratch

REPO_ROOT = Path(__file__).resolve().parents[2]
REAL_CONTENT_DIR = REPO_ROOT / "content"


class ObligationsAndVoyagesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = make_test_scratch(self.id(), "unit-obligations")

    def tearDown(self) -> None:
        cleanup_scratch(self.scratch)

    def _new_engine(self, name: str, *, seed: int = 1, recast: bool = False) -> Engine:
        save = self.scratch / f"{name}.db"
        eng = Engine(save)
        eng.new_campaign(seed=seed, content_dir=REAL_CONTENT_DIR, clock_mode="test", recast=recast)
        return eng

    def _complete_repair_loan_sign(self, eng: Engine) -> None:
        eng.talk("wanjiru-lindqvist", topic="dov")
        eng.move("old-company-decks-3")
        p1 = eng.propose_act("talk-former-hand")
        eng.confirm(p1["proposal_id"], by_player="yes")
        eng.move("wanjiru-counter")
        eng.move("docks-concourse")
        eng.wait("15m", through=True)
        eng.move("repair-yard")
        p2 = eng.propose_act("ask-repair-quote")
        eng.confirm(p2["proposal_id"], by_player="yes")
        eng.move("docks-concourse")
        eng.move("wanjiru-counter")
        p3 = eng.propose_act("offer-repair-loan")
        eng.confirm(p3["proposal_id"], by_player="yes")
        eng.move("berth-14")
        p4 = eng.propose_act("sign-loan-protect-source")
        eng.confirm(p4["proposal_id"], by_player="yes")

    def test_reserved_payees_refused_and_hold_integrity_checked(self) -> None:
        with self._new_engine("reserved-payees") as eng:
            p1 = eng.propose_contract_offer(counterparty="tunde-bhatt", title="One", amount=100, due="2h")
            res = eng.confirm(p1["proposal_id"], by_player="yes")
            cid = res["result"]["contract"]["id"]
            hold_acc = f"hold:{cid}"

            for bad in (hold_acc, "escrow:fake", "system:opening-equity", "credit:kash", "public-auction", "civic:treasury", "external:cargo-settlement"):
                self.assertTrue(is_reserved_account(bad))
                with self.assertRaises(RefusalError):
                    eng.propose_contract_offer(counterparty="tunde-bhatt", title="Bad", amount=5, payee=bad)

            # Direct low-level offer_contract_now also refuses reserved payees
            with eng._write_tx():
                with self.assertRaises(RefusalError):
                    offer_contract_now(
                        eng.conn,
                        eng.log,
                        sim_time=eng._current_time(),
                        proposer_id="kash",
                        counterparty_id="tunde-bhatt",
                        title="Direct bad",
                        amount=5,
                        payee_account_id=hold_acc,
                    )
                self.assertEqual(verify_hold_integrity(eng.conn, hold_acc, 100), 100)

            self.assertTrue(eng.check(storyteller=True)["ok"])

    def test_stale_offer_refused_and_custom_offer_expiry_and_cancel(self) -> None:
        with self._new_engine("offer-expiry-cancel") as eng:
            eng.talk("tunde-bhatt", topic="hello")
            # 1) Past deadline rejected on confirm
            p_stale = eng.propose_contract_offer(counterparty="tunde-bhatt", title="Stale", amount=100, due="1h")
            eng.wait("2h", through=True)
            with self.assertRaises(RefusalError):
                eng.confirm(p_stale["proposal_id"], by_player="yes")
            self.assertEqual(eng.ledger(storyteller=True)["balances"]["kash"], 212)

            # 2) Unsigned offer with --due auto-refunds on expiry and survives rebuild
            p_exp = eng.propose_contract_offer(counterparty="tunde-bhatt", title="Expires", amount=100, due="1h")
            c_exp = eng.confirm(p_exp["proposal_id"], by_player="yes")["result"]["contract"]["id"]
            self.assertEqual(eng.ledger(storyteller=True)["balances"]["kash"], 112)
            eng.wait("2h", through=True)
            self.assertEqual(eng.ledger(storyteller=True)["balances"]["kash"], 212)
            self.assertEqual(eng.contract_show(c_exp)["contract"]["status"], "cancelled")
            self.assertTrue(eng.rebuild()["ok"])

            # 3) Unsigned offer without --due can be withdrawn via contract cancel
            p_open = eng.propose_contract_offer(counterparty="tunde-bhatt", title="No due", amount=50)
            c_open = eng.confirm(p_open["proposal_id"], by_player="yes")["result"]["contract"]["id"]
            self.assertEqual(eng.ledger(storyteller=True)["balances"]["kash"], 162)
            cancelled = eng.contract_cancel(c_open)["contract"]
            self.assertEqual(cancelled["status"], "cancelled")
            self.assertEqual(cancelled["hold_balance"], 0)
            self.assertEqual(eng.ledger(storyteller=True)["balances"]["kash"], 212)
            self.assertTrue(eng.check(storyteller=True)["ok"])

    def test_fulfilled_derived_only_from_posted_payment(self) -> None:
        with self._new_engine("derived-fulfilled") as eng:
            now = eng._current_time()
            with eng._write_tx():
                # Attempting to set a 500-scrip contract 'fulfilled' with no payment must keep it 'active'
                c = apply_contract_set(
                    eng.conn,
                    eng.log,
                    sim_time=now,
                    contract_id="contract-unpaid-test",
                    status="fulfilled",
                    parties=["wanjiru-lindqvist", "tunde-bhatt"],
                    amount=500,
                    terms_text="Test obligation requiring payment",
                )
                self.assertEqual(c["status"], "active")

                # Posting payment through obligation automatically derives 'fulfilled'
                obl = eng.conn.execute(
                    "SELECT id FROM obligations WHERE contract_id = 'contract-unpaid-test'"
                ).fetchone()
                self.assertIsNotNone(obl)
                paid = pay_obligation(eng.conn, eng.log, sim_time=now, obligation_id=obl["id"])
                self.assertEqual(paid, 500)

            c_after = eng.contract_show("contract-unpaid-test", storyteller=True)["contract"]
            self.assertEqual(c_after["status"], "fulfilled")
            self.assertTrue(eng.check(storyteller=True)["ok"])

    def test_drifting_claim_rig_charter_waits_for_day14_payment_before_fulfilled(self) -> None:
        with self._new_engine("rig-charter") as eng:
            # Resolve drifting-claim-sale via rig-restarted-occupation-saved
            with eng._write_tx():
                now = eng._current_time()
                eng.log.append(
                    sim_time=now,
                    event_type="attribute_set",
                    actor_id="system",
                    visibility="system",
                    payload={"subject_id": "kestrel-4", "key": "rig_online", "value": True},
                )
                out = evaluate_situation_resolutions(eng.conn, eng.log, sim_time=now, situation_id="drifting-claim-sale")
                self.assertEqual(out, "rig-restarted-occupation-saved")

            # Immediately after resolution, charter is active (NOT fulfilled before 14d payment!)
            c_mid = eng.contract_show("contract-second-thought-rig-charter", storyteller=True)["contract"]
            self.assertEqual(c_mid["status"], "active")

            # After 14 days when 600 scrip posts from holder to charter pilot, it derives fulfilled!
            eng.wait("15d", through=True)
            c_done = eng.contract_show("contract-second-thought-rig-charter", storyteller=True)["contract"]
            self.assertEqual(c_done["status"], "fulfilled")
            self.assertTrue(eng.check(storyteller=True)["ok"])

    def test_ship_cannot_arrive_without_departing_and_recast_voyage_settles_cleanly(self) -> None:
        with self._new_engine("no-arrival-without-departure") as eng:
            with eng._write_tx():
                with self.assertRaises(RefusalError):
                    arrive_ship(
                        eng.conn,
                        eng.log,
                        sim_time=eng._current_time(),
                        ship_id="patient-margin",
                    )

        # Signed repair loan on default cast departs at day 2 and settles on return with 0 open ship debts
        with self._new_engine("signed-loan-voyage") as eng:
            self._complete_repair_loan_sign(eng)
            eng.wait("3d", through=True)
            ship_mid = eng.brief(storyteller=True)["storyteller_only"]["ships"]["patient-margin"]
            self.assertEqual(ship_mid["status"], "departed")
            eng.wait("65d", through=True)
            led = eng.ledger(storyteller=True)
            kash_liv = sum(-ln["delta"] for e in led["entries"] if e["type"] == "living_costs" for ln in e["lines"] if ln["account"] == "kash" and ln["delta"] < 0)
            wanj_rev = sum(ln["delta"] for e in led["entries"] if e["type"] == "employer_revenue" for ln in e["lines"] if ln["account"] == "wanjiru-lindqvist" and ln["delta"] > 0)
            self.assertEqual(led["balances"]["kash"], 12 + 216 - kash_liv)
            self.assertEqual(led["balances"]["wanjiru-lindqvist"], 1836 + 640 + wanj_rev)
            self.assertEqual(led["balances"].get("credit:patient-margin", 0), 0)
            open_pm_debts = [d for d in led["debts"] if d["debtor_account_id"] == "patient-margin" and d["status"] == "open"]
            self.assertEqual(open_pm_debts, [])
            self.assertTrue(eng.check(storyteller=True)["ok"])

    def test_berth_single_slot_and_quit_releases_obligation(self) -> None:
        with self._new_engine("berth-single-slot") as eng:
            p = eng.propose_job_take("patient-margin-general-hand")
            eng.confirm(p["proposal_id"], by_player="yes")
            # Second booking by another person must be refused
            with eng._write_tx():
                with self.assertRaises(RefusalError):
                    book_ship_berth(
                        eng.conn,
                        eng.log,
                        sim_time=eng._current_time(),
                        ship_id="patient-margin",
                        person_id="tunde-bhatt",
                    )
            # Quitting before departure cancels the open berth_wage obligation and reopens the berth
            eng.job_quit("patient-margin-general-hand")
            open_b = eng.conn.execute(
                "SELECT COUNT(*) AS n FROM obligations WHERE kind = 'berth_wage' AND status = 'open'"
            ).fetchone()["n"]
            self.assertEqual(open_b, 0)
            avail_ids = [j["id"] for j in eng.job_list()["available"]]
            self.assertIn("patient-margin-general-hand", avail_ids)
            self.assertTrue(eng.check(storyteller=True)["ok"])

    def test_scheduled_carrier_settles_berth_once_and_loss_cancels_cycles(self) -> None:
        with self._new_engine("carrier-cycle") as eng:
            eng.move("docks-concourse")
            eng.move("berths-north")
            p = eng.propose_job_take("veridian-loop-cargo-hand")
            eng.confirm(p["proposal_id"], by_player="yes")
            eng.wait("20d", through=True)
            self.assertEqual(eng.brief()["public"]["place"]["id"], "ship:veridian-loop")
            eng.wait("64d", through=True)
            led_v1 = eng.ledger(storyteller=True)
            kash_liv1 = sum(-ln["delta"] for e in led_v1["entries"] if e["type"] == "living_costs" for ln in e["lines"] if ln["account"] == "kash" and ln["delta"] < 0)
            self.assertEqual(led_v1["balances"]["kash"], 212 + 1100 - kash_liv1)
            self.assertEqual(eng.job_list()["active"], [])
            # Next cycle 12d later must NOT carry Kash away again
            eng.wait("12d", through=True)
            self.assertEqual(eng.brief()["public"]["place"]["id"], "berths-north")
            led_v2 = eng.ledger(storyteller=True)
            kash_liv2 = sum(-ln["delta"] for e in led_v2["entries"] if e["type"] == "living_costs" for ln in e["lines"] if ln["account"] == "kash" and ln["delta"] < 0)
            self.assertEqual(led_v2["balances"]["kash"], 212 + 1100 - kash_liv2)
            self.assertTrue(eng.rebuild()["ok"])

        with self._new_engine("carrier-loss") as eng:
            eng.move("docks-concourse")
            eng.move("berths-north")
            p = eng.propose_job_take("veridian-loop-cargo-hand")
            eng.confirm(p["proposal_id"], by_player="yes")
            eng.wait("20d", through=True)
            with eng._write_tx():
                lose_ship(eng.conn, eng.log, sim_time=eng._current_time(), ship_id="veridian-loop", reason="hull breach")
            self.assertTrue(eng.rebuild()["ok"])
            eng.wait("90d", through=True)
            self.assertEqual(eng.brief(storyteller=True)["storyteller_only"]["ships"]["veridian-loop"]["status"], "lost")
            self.assertTrue(eng.check(storyteller=True)["ok"])

    def test_estate_receivable_during_and_after_probate_and_heir_chain(self) -> None:
        # Unregistered heir (10-day probate delay): receivable arrives at day 63 (after probate) -> goes to Amara
        with self._new_engine("estate-after-probate") as eng:
            eng.talk("amara-ndiaye", topic="hello")
            self._complete_repair_loan_sign(eng)
            p_heir = eng.propose_heir_name("amara-ndiaye")
            eng.confirm(p_heir["proposal_id"], by_player="yes")
            amara_start = eng.ledger(storyteller=True)["balances"]["amara-ndiaye"]
            with eng._write_tx():
                process_person_death(eng.conn, eng.log, sim_time=eng._current_time(), person_id="kash", cause="accident")
            # Day 5 (mid-probate): 12 scrip still held in hold:estate-kash
            eng.wait("5d", through=True)
            self.assertEqual(eng.ledger(storyteller=True)["balances"]["hold:estate-kash"], 12)
            # Day 12 (post-probate): Amara has +12 minus resident living costs
            eng.wait("7d", through=True)
            led_d12 = eng.ledger(storyteller=True)
            amara_liv1 = sum(-ln["delta"] for e in led_d12["entries"] if e["type"] == "living_costs" for ln in e["lines"] if ln["account"] == "amara-ndiaye" and ln["delta"] < 0)
            self.assertEqual(led_d12["balances"]["hold:estate-kash"], 0)
            self.assertEqual(led_d12["balances"]["amara-ndiaye"], amara_start + 12 - amara_liv1)
            # Day 70 (post-voyage return): 216 receivable routes to Amara, dead Kash stays 0
            eng.wait("60d", through=True)
            led_d72 = eng.ledger(storyteller=True)
            bals = led_d72["balances"]
            amara_liv2 = sum(-ln["delta"] for e in led_d72["entries"] if e["type"] == "living_costs" for ln in e["lines"] if ln["account"] == "amara-ndiaye" and ln["delta"] < 0)
            self.assertEqual(bals["kash"], 0)
            self.assertEqual(bals["amara-ndiaye"], amara_start + 12 + 216 - amara_liv2)
            self.assertTrue(eng.rebuild()["ok"])

        # Unregistered heir: receivable arriving DURING the 10-day probate window goes into hold:estate-kash
        with self._new_engine("estate-during-probate") as eng:
            p_heir = eng.propose_heir_name("amara-ndiaye")
            eng.confirm(p_heir["proposal_id"], by_player="yes")
            amara_start = eng.ledger(storyteller=True)["balances"]["amara-ndiaye"]
            with eng._write_tx():
                process_person_death(eng.conn, eng.log, sim_time=eng._current_time(), person_id="kash", cause="accident")
            eng.wait("3d", through=True)
            with eng._write_tx():
                execute_effect(
                    eng.conn,
                    eng.log,
                    {"type": "money_transfer", "from": "wanjiru-lindqvist", "to": "kash", "amount": 50, "memo": "Late settlement"},
                    sim_time=eng._current_time(),
                    situation_id=None,
                    bindings={},
                    player_id="amara-ndiaye",
                )
            bals_mid = eng.ledger(storyteller=True)["balances"]
            self.assertEqual(bals_mid["kash"], 0)
            self.assertEqual(bals_mid["hold:estate-kash"], 212 + 50)
            eng.wait("8d", through=True)
            led_end = eng.ledger(storyteller=True)
            bals_end = led_end["balances"]
            amara_liv3 = sum(-ln["delta"] for e in led_end["entries"] if e["type"] == "living_costs" for ln in e["lines"] if ln["account"] == "amara-ndiaye" and ln["delta"] < 0)
            self.assertEqual(bals_end["hold:estate-kash"], 0)
            self.assertEqual(bals_end["amara-ndiaye"], amara_start + 212 + 50 - amara_liv3)
            self.assertTrue(eng.check(storyteller=True)["ok"])

    def test_part_g_heir_location_preserved_on_switch_and_replay(self) -> None:
        with self._new_engine("part-g-heir-loc") as eng:
            p_heir = eng.propose_heir_name("wanjiru-lindqvist")
            eng.confirm(p_heir["proposal_id"], by_player="yes")
            eng.wait("9h", through=True)
            # Wanjiru is working at her counter, away from her home in the Middle Rings.
            talk_res = eng.talk("wanjiru-lindqvist", topic="hi")
            self.assertEqual(talk_res["person"]["id"], "wanjiru-lindqvist")
            with eng._write_tx():
                process_person_death(eng.conn, eng.log, sim_time=eng._current_time(), person_id="kash", cause="accident")
            live_brief = eng.brief()["public"]
            self.assertEqual(live_brief["player"]["id"], "wanjiru-lindqvist")
            self.assertEqual(live_brief["place"]["id"], "wanjiru-counter")
            self.assertTrue(eng.rebuild()["ok"])
            rebuilt_brief = eng.brief()["public"]
            self.assertEqual(rebuilt_brief["player"]["id"], "wanjiru-lindqvist")
            self.assertEqual(rebuilt_brief["place"]["id"], "wanjiru-counter")
            self.assertTrue(eng.check(storyteller=True)["ok"])

    def test_dead_party_cannot_sign_situation_contract(self) -> None:
        """Soak seed 50186 regression: a dead holder cannot enter a new charter contract."""
        from methuselah.engine import RefusalError
        from methuselah.operations import grant_claim

        with self._new_engine("dead-contract-party") as eng:
            # Teach player both required facts for arrange-rig-charter
            with eng._write_tx():
                grant_claim(
                    eng.conn,
                    eng.log,
                    sim_time=eng._current_time(),
                    person_id="kash",
                    fact_id="kestrel4-occupation-lapse",
                    source_type="document",
                )
                grant_claim(
                    eng.conn,
                    eng.log,
                    sim_time=eng._current_time(),
                    person_id="kash",
                    fact_id="kestrel4-ravi-default",
                    source_type="told_by",
                    source_person_id="ravi-deshmukh",
                )
            eng.move("docks-concourse")
            eng.move("hiring-hall")
            # Available while holder ravi-deshmukh is alive
            acts_before = [a["id"] for a in eng.act_list()["actions"]]
            self.assertIn("arrange-rig-charter", acts_before)
            # Holder dies
            with eng._write_tx():
                process_person_death(
                    eng.conn,
                    eng.log,
                    sim_time=eng._current_time(),
                    person_id="ravi-deshmukh",
                    cause="vacuum",
                )
            acts_after = [a["id"] for a in eng.act_list()["actions"]]
            self.assertNotIn("arrange-rig-charter", acts_after)
            with self.assertRaises(RefusalError):
                eng.propose_act("arrange-rig-charter")
            self.assertTrue(eng.check(storyteller=True)["ok"])


if __name__ == "__main__":
    unittest.main()
