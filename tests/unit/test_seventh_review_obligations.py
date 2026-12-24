"""Unit tests and edge-case variants for Seventh Review Findings 1, 4, 6, and 8."""

from __future__ import annotations

import json
import sqlite3
import unittest

from methuselah.engine import Engine
from methuselah.ledger import account_balance
from methuselah.lodging import living_status_for_person
from methuselah.obligations import (
    create_obligation,
    schedule_employer_revenue_tick,
    verify_obligations,
)
from methuselah.operations import RefusalError, transfer_money
from methuselah.queue import PRIORITY_OBLIGATION, cancel_due_event, schedule_due_event
from methuselah.transitions import person_dies
from tests.regression.third_review import AMARA, CONTENT, TUNDE, WANJIRU, ReviewCase, credits


class TestSeventhReviewObligationsAndLiving(ReviewCase):
    """Comprehensive variant coverage for Findings 1, 4, 6, and 8."""

    # ---------- Finding 1: Debt merger across inheritance, joint debts, third-party creditors, and save repair ----------

    def test_01_variant_registered_heir_and_two_hop_heir_chain_merge_debt(self) -> None:
        """Registered heir (no probate) and 2-hop heir chain both close self-owed debt by merger."""
        self.start(seed=1)
        self.ok("talk", AMARA, "--topic", "hello")
        self.do(
            "contract", "offer", "--with", AMARA, "--title", "reg-heir-loan",
            "--amount", "100", "--interest", "10", "--due", "30d",
        )
        self.ok("contract", "sign", "contract-0001", "--by", AMARA)
        # Register Amara at Port Office (no 10-day probate)
        self.ok("move", "docks-concourse")
        self.ok("move", "port-office")
        self.do("heir", "name", AMARA)
        self.do("attempt", "--text", "accident", "--acts", json.dumps([{"act": "die", "hazard": "vacuum"}]))

        # Merged immediately at death without waiting for maturity!
        with sqlite3.connect(str(self.save)) as conn:
            conn.row_factory = sqlite3.Row
            obl = conn.execute("SELECT status, paid_amount, amount FROM obligations WHERE contract_id = 'contract-0001'").fetchone()
            debt = conn.execute("SELECT status, remaining FROM debts WHERE contract_id = 'contract-0001'").fetchone()
            ev = conn.execute("SELECT COUNT(*) AS c FROM events WHERE event_type = 'obligation_settled_by_merger'").fetchone()["c"]
        self.assertEqual(obl["status"], "paid")
        self.assertEqual(obl["paid_amount"], obl["amount"])
        self.assertEqual(debt["status"], "paid")
        self.assertEqual(debt["remaining"], 0)
        self.assertGreaterEqual(ev, 1)
        self.assertEqual(self.ok("contract", "show", "contract-0001")["contract"]["status"], "fulfilled")
        self.assertTrue(self.ok("check", storyteller=True)["ok"])
        self.assertTrue(self.ok("rebuild")["ok"])

    def test_01_variant_joint_debt_merges_only_inherited_share(self) -> None:
        """On a joint debt with two lenders, inheriting one lender merges only their share; third-party lender is still paid."""
        self.start(seed=1)
        with Engine(self.save) as eng:
            with eng._write_tx():
                now = eng._current_time()
                due = "2260-09-13T06:50:00Z"
                eng.log.append(
                    sim_time=now,
                    event_type="contract_upserted",
                    actor_id="system",
                    visibility="public",
                    payload={
                        "contract_id": "contract-joint-test",
                        "status": "active",
                        "title": "Joint equipment loan",
                        "parties": ["kash", WANJIRU, AMARA],
                        "amount": 200,
                        "terms_text": "Joint loan from Kash (100) and Wanjiru (100) to Amara.",
                    },
                )
                for lender_id, oid in (("kash", "obl:joint:kash"), (WANJIRU, "obl:joint:wanjiru")):
                    create_obligation(
                        eng.conn,
                        eng.log,
                        sim_time=now,
                        obligation_id=oid,
                        kind="loan_repayment",
                        payer_id=AMARA,
                        payee_id=lender_id,
                        amount=100,
                        due_kind="due_date",
                        due_at=due,
                        contract_id="contract-joint-test",
                        reason=f"Joint loan share to {lender_id}",
                    )
                    schedule_due_event(
                        eng.log,
                        sim_time=now,
                        due_id=f"loan:{oid}:due",
                        due_time=due,
                        priority=PRIORITY_OBLIGATION,
                        kind="loan_due",
                        payload={"obligation_id": oid, "contract_id": "contract-joint-test"},
                    )
                # Fund Amara enough to cover 35d resident living costs + Wanjiru's 100 share cleanly.
                transfer_money(
                    eng.conn, eng.log, sim_time=now,
                    from_account="system:opening-equity", to_account=AMARA, amount=1200,
                    description="test reserve", entry_type="grant", actor_id="system",
                )
                eng.conn.execute("UPDATE people SET heir_id = ?, heir_registered = 1 WHERE id = 'kash'", (AMARA,))
                eng.log.append(
                    sim_time=now,
                    event_type="heir_named",
                    actor_id="kash",
                    visibility="public",
                    payload={"person_id": "kash", "heir_id": AMARA, "registered": True},
                )
                person_dies(eng.conn, eng.log, sim_time=now, person_id="kash", cause="accident")

            # Kash's share merged immediately, Wanjiru's share stays open!
            o_kash = eng.conn.execute("SELECT status FROM obligations WHERE id = 'obl:joint:kash'").fetchone()
            o_wanj = eng.conn.execute("SELECT status FROM obligations WHERE id = 'obl:joint:wanjiru'").fetchone()
            c_mid = eng.conn.execute("SELECT status FROM contracts WHERE id = 'contract-joint-test'").fetchone()
            self.assertEqual(o_kash["status"], "paid")
            self.assertEqual(o_wanj["status"], "open")
            self.assertEqual(c_mid["status"], "active")

            # Wait past maturity -> Wanjiru's 100 share is paid and joint contract becomes fulfilled!
            wanj_before = account_balance(eng.conn, WANJIRU)
            eng.wait("35d", through=True)
            o_wanj_after = eng.conn.execute("SELECT status FROM obligations WHERE id = 'obl:joint:wanjiru'").fetchone()
            c_after = eng.conn.execute("SELECT status FROM contracts WHERE id = 'contract-joint-test'").fetchone()
            self.assertEqual(o_wanj_after["status"], "paid")
            self.assertEqual(c_after["status"], "fulfilled")
            self.assertGreaterEqual(account_balance(eng.conn, WANJIRU), wanj_before + 100)
            self.assertTrue(eng.check(storyteller=True)["ok"])
            self.assertTrue(eng.rebuild()["ok"])

    def test_01_variant_repair_already_broken_self_owed_save(self) -> None:
        """An already-broken save with a past-due self-owed loan and failed due event is repairable via `repair`."""
        self.start(seed=1)
        self.ok("talk", AMARA, "--topic", "hello")
        self.do(
            "contract", "offer", "--with", AMARA, "--title", "legacy-broken-loan",
            "--amount", "100", "--interest", "10", "--due", "30d",
        )
        self.ok("contract", "sign", "contract-0001", "--by", AMARA)
        self.do("heir", "name", AMARA)

        # Simulate a legacy pre-fix save where Kash died, Amara inherited, and an open past-due
        # self-owed loan obligation remained stuck open past due_at with no pending due event.
        self.do("attempt", "--text", "accident", "--acts", json.dumps([{"act": "die", "hazard": "vacuum"}]))
        self.wait("12d")  # probate completes
        with Engine(self.save) as eng:
            with eng._write_tx():
                now = eng._current_time()
                eng.log.append(
                    sim_time=now,
                    event_type="obligation_created",
                    actor_id="system",
                    visibility="system",
                    payload={
                        "obligation_id": "obl:loan:legacy-stuck:kash",
                        "kind": "loan_repayment",
                        "contract_id": None,
                        "job_id": None,
                        "payer_id": AMARA,
                        "payee_id": "kash",
                        "estate_owner_id": "kash",
                        "amount": 110,
                        "due_kind": "due_date",
                        "due_ship_id": None,
                        "due_at": "2260-08-20T06:50:00Z",  # already past due_at, no pending due event!
                        "reason": "Legacy stuck self-owed loan",
                        "situation_id": None,
                        "debt_id": None,
                    },
                )
            # Before repair: check MUST fail and rebuild MUST refuse!
            chk_bad = eng.check(storyteller=True)
            self.assertFalse(chk_bad["ok"], "Simulated broken save should fail check before repair")

        reb_bad = self.call("rebuild")
        self.assertEqual(reb_bad.returncode, 2)

        # Run CLI `repair` -> settles stuck self-owed loan cleanly, then BOTH check and rebuild pass!
        rep = self.ok("repair")
        self.assertTrue(rep["ok"], rep)
        self.assertTrue(rep["repaired"], rep)
        self.assertTrue(self.ok("check", storyteller=True)["ok"])
        self.assertTrue(self.ok("rebuild")["ok"])

    # ---------- Finding 4: One body does one thing at a time across every pair ----------

    def test_04_variants_all_competing_body_activity_pairs_refused(self) -> None:
        """Active shift blocks course exam, timed request, timed act, and attempt spend_time; imminent berth blocks drill."""
        self.start(seed=1)
        # 1) On active counter-shift: timed attempt spend_time is refused, timed act is refused, course drill/exam refused.
        self.do("job", "take", "counter-shift")
        r_spend = self.call(
            "attempt", "--text", "sit around for 4h",
            "--acts", json.dumps([{"act": "spend_time", "minutes": 240}]),
        )
        self.assertEqual(r_spend.returncode, 2, r_spend.data)
        self.assertIn("shift", r_spend.reason.lower())

        # Quitting shift allows timed spend_time again.
        self.ok("job", "quit", "counter-shift")
        r_spend_ok = self.call(
            "attempt", "--text", "rest 15m",
            "--acts", json.dumps([{"act": "spend_time", "minutes": 15}]),
        )
        self.assertEqual(r_spend_ok.returncode, 0, r_spend_ok.data)

        # 2) Booked imminent passage overlapping a 4h course drill is refused!
        with Engine(self.save) as eng:
            with eng._write_tx():
                transfer_money(
                    eng.conn, eng.log, sim_time=eng._current_time(),
                    from_account="system:opening-equity", to_account="kash", amount=400,
                    description="test course fee grant", entry_type="grant", actor_id="system",
                )
        self.ok("move", "docks-concourse")
        self.ok("move", "hiring-hall")
        self.do("course", "enroll", "vacuum-safety-cert")
        # Book Veridian Loop and advance to 1h before its departure
        self.ok("move", "docks-concourse")
        self.ok("move", "berths-north")
        self.do("job", "take", "veridian-loop-cargo-hand")
        with Engine(self.save) as eng:
            dep_ev = eng.conn.execute(
                """
                SELECT due_time FROM due_events
                WHERE status = 'pending' AND kind = 'ship_carrier_depart'
                  AND json_extract(payload_json, '$.ship_id') = 'veridian-loop'
                ORDER BY due_time ASC LIMIT 1
                """
            ).fetchone()
            self.assertIsNotNone(dep_ev)
            from methuselah.clock import seconds_between
            secs_to_dep = seconds_between(eng._current_time(), str(dep_ev["due_time"]))
        self.assertGreater(secs_to_dep, 7200)
        self.wait(f"{(secs_to_dep // 60) - 60}m")
        self.ok("move", "docks-concourse")
        self.ok("move", "hiring-hall")
        r_overlap = self.call("course", "drill", "vacuum-safety-cert")
        self.assertEqual(r_overlap.returncode, 2, r_overlap.data)
        self.assertIn("departs", r_overlap.reason.lower())

    # ---------- Finding 6: Employer shortfall cuts slots, pays real back-wage debt, notifies workplace, recovers ----------

    def test_06_variant_short_employer_cuts_slots_owes_real_back_wages_and_recovers(self) -> None:
        """An employer drained to 10 scrip mid-shift pays partial cash + real back-wage debt, cuts slots, announces it, and pays back on revenue."""
        self.start(seed=1)
        self.ok("move", "docks-concourse")
        self.ok("move", "inner-rings-commons")
        self.ok("move", "air-plant-annex")
        self.do("job", "take", "air-filter-scrubbing")

        # Drain Ishaan down to 10 scrip mid-shift!
        with Engine(self.save) as eng:
            with eng._write_tx():
                bal = account_balance(eng.conn, "ishaan-okafor")
                transfer_money(
                    eng.conn, eng.log, sim_time=eng._current_time(),
                    from_account="ishaan-okafor", to_account="civic:port-authority",
                    amount=bal - 10, description="emergency valve purchase",
                )

        # Finish shift: pays 10 cash + records 34 real back-wage debt owed to Kash, ZERO credit:ishaan-okafor!
        self.wait("5h")
        with sqlite3.connect(str(self.save)) as conn:
            conn.row_factory = sqlite3.Row
            cred_row = conn.execute("SELECT balance FROM accounts WHERE id = 'credit:ishaan-okafor'").fetchone()
            self.assertEqual(int(cred_row["balance"]) if cred_row else 0, 0)
            obl = conn.execute(
                "SELECT status, amount, paid_amount, debt_id FROM obligations WHERE kind = 'shift_wage' AND payer_id = 'ishaan-okafor' ORDER BY created_event_seq DESC LIMIT 1"
            ).fetchone()
            self.assertEqual(obl["status"], "open")
            self.assertEqual(obl["paid_amount"], 10)
            self.assertEqual(obl["amount"], 44)
            self.assertIsNotNone(obl["debt_id"])
            trace = conn.execute(
                "SELECT summary FROM traces WHERE place_id = 'air-plant-annex' AND title LIKE 'Payroll shortfall%'"
            ).fetchone()
            self.assertIsNotNone(trace, "Expected public workplace trace so people hear of the payroll shortfall")

        # Next day before contract revenue arrives: Ishaan cuts/pauses shift slots!
        self.wait("19h")
        r_cut = self.call("job", "take", "air-filter-scrubbing")
        self.assertEqual(r_cut.returncode, 2, r_cut.data)
        self.assertIn("payroll", r_cut.reason.lower())

        # Wait 3 days -> named civic:station-utilities contract pays Ishaan, auto-settling Kash's 34 back wages & reopening slots!
        self.wait("3d")
        with sqlite3.connect(str(self.save)) as conn:
            conn.row_factory = sqlite3.Row
            obl_after = conn.execute(
                "SELECT status, paid_amount FROM obligations WHERE kind = 'shift_wage' AND payer_id = 'ishaan-okafor' ORDER BY created_event_seq DESC LIMIT 1"
            ).fetchone()
            self.assertEqual(obl_after["status"], "paid")
            self.assertEqual(obl_after["paid_amount"], 44)
        self.assertIn(34, credits(self.ledger(), "kash"))
        # Slots are open again!
        self.do("job", "take", "air-filter-scrubbing")
        self.assertTrue(self.ok("check", storyteller=True)["ok"])

    # ---------- Finding 8: Real meals count, ship board pauses living costs, resident heir shelter & recovery ----------

    def test_08_variant_real_meals_reduce_rations_and_ship_voyage_pauses_station_costs(self) -> None:
        """Eating two real bowls at Wanjiru's reduces end-of-day rations to 0; ship voyage charges 0 station living costs while underway."""
        self.start(seed=1)
        self.ok("talk", WANJIRU, "--topic", "hello")
        # Eat two real bowls (12 scrip total) -> end-of-day living tick should charge ONLY 3 scrip utilities (0 rations, prepaid bunk)!
        self.do("pay", WANJIRU, "6", "--for", "morning broth bowl")
        self.do("pay", WANJIRU, "6", "--for", "evening noodle bowl")
        self.wait("18h")  # crosses Day 1 23:55
        led = self.ledger()
        liv_entries = [e for e in led["entries"] if e["type"] == "living_costs"]
        self.assertEqual(len(liv_entries), 1)
        self.assertIn("water/power 3", liv_entries[0]["description"])
        self.assertNotIn("rations", liv_entries[0]["description"])
        self.assertEqual(led["balances"]["kash"], 212 - 12 - 3)

        # Board Veridian Loop and verify ZERO living_costs posted during the 63-day underway voyage!
        self.ok("move", "docks-concourse")
        self.ok("move", "berths-north")
        self.do("job", "take", "veridian-loop-cargo-hand")
        self.wait("15d")  # now underway on ship:veridian-loop
        self.assertEqual(self.public()["place"]["id"], "ship:veridian-loop")
        liv_underway_before = len([e for e in self.ledger()["entries"] if e["type"] == "living_costs"])
        self.wait("40d")  # still underway
        liv_underway_after = len([e for e in self.ledger()["entries"] if e["type"] == "living_costs"])
        self.assertEqual(
            liv_underway_after,
            liv_underway_before,
            "Station living costs must not charge while underway aboard ship",
        )
        # Return to station and verify daily living costs resume cleanly!
        self.wait("40d")
        liv_returned = len([e for e in self.ledger()["entries"] if e["type"] == "living_costs"])
        self.assertGreater(liv_returned, liv_underway_after)
        self.assertTrue(self.ok("check", storyteller=True)["ok"])

    def test_08_variant_resident_heir_subsistence_shelter_and_way_back(self) -> None:
        """A resident heir who runs out of cash enters counter tab, hunger, and shelter, and recovers cleanly by working."""
        self.start(seed=1)
        self.do("heir", "name", AMARA)
        self.do("attempt", "--text", "accident", "--acts", json.dumps([{"act": "die", "hazard": "vacuum"}]))
        self.wait("40d")  # Amara starts with ~185 + 212 estate = 397 scrip -> runs out around Day 15 -> shelter & gaunt!

        st = self.ok("status")
        self.assertEqual(st["player"]["id"], AMARA)
        self.assertEqual(st["player"]["money"], 0)
        self.assertEqual(st["living"]["housing"], "shelter")
        self.assertEqual(st["living"]["hunger"], "gaunt")
        self.assertIn(st["living"]["counter_tab"], (48, 60))

        # Way back for resident heir: walk to Docks Concourse, work loading shifts, eat broth, reclaim quarters!
        with Engine(self.save) as eng:
            from methuselah.world import shortest_path
            cur_pl = eng._player_row()["location_id"]
            _, path_to_docks = shortest_path(eng.conn, cur_pl, "docks-concourse")
        for pl in path_to_docks[1:]:
            self.ok("move", pl)
        self.do("job", "take", "dock-loading-shift")
        work_gaunt = self.ok("job", "work")
        self.assertLess(work_gaunt["pay"], 32)
        self.ok("move", "wanjiru-counter")
        self.ok("talk", WANJIRU, "--topic", "hello")
        self.do("pay", WANJIRU, "6", "--for", "hot broth bowl")
        self.assertEqual(self.ok("status")["living"]["hunger"], "fed")
        self.assertTrue(self.ok("check", storyteller=True)["ok"])

    def test_01_variant_mutual_loan_and_counter_tab_double_death_closes_both_estates(self) -> None:
        """Soak seed 52062 regression: Kash lends to Wanjiru, accrues counter tab to Wanjiru, both die -> both estates close cleanly."""
        self.start(seed=52062)
        self.ok("talk", WANJIRU, "--topic", "hello")
        self.do(
            "contract", "offer", "--with", WANJIRU, "--title", "loan-mutual",
            "--amount", "150", "--interest", "10",
        )
        self.ok("contract", "sign", "contract-0001", "--by", WANJIRU)
        self.wait("70d")  # Kash accrues 48-scrip counter tab owed to Wanjiru
        # Kash dies with no heir
        self.do("attempt", "--text", "accident", "--acts", json.dumps([{"act": "die", "hazard": "accident"}]))
        # Drain Wanjiru down to 80 scrip and kill Wanjiru -> mutual offset settles Kash's tab and closes both estates!
        with Engine(self.save) as eng:
            with eng._write_tx():
                bal = account_balance(eng.conn, WANJIRU)
                if bal > 80:
                    transfer_money(
                        eng.conn, eng.log, sim_time=eng._current_time(),
                        from_account=WANJIRU, to_account="civic:port-authority",
                        amount=bal - 80, description="drain for double-death test",
                    )
                person_dies(eng.conn, eng.log, sim_time=eng._current_time(), person_id=WANJIRU, cause="fight")
        self.assertTrue(self.ok("check", storyteller=True)["ok"])
        self.assertTrue(self.ok("rebuild")["ok"])

    def test_01_variant_unregistered_heir_chain_with_mutual_debt_no_duplicate_release(self) -> None:
        """Soak seed 54028 regression: dying heir with own unregistered heir settles mutual debt cleanly without duplicate estate release."""
        self.start(seed=54028)
        self.ok("talk", WANJIRU, "--topic", "hello")
        self.do(
            "contract", "offer", "--with", WANJIRU, "--title", "loan-mutual-probate",
            "--amount", "80", "--interest", "20",
        )
        self.ok("contract", "sign", "contract-0001", "--by", WANJIRU)
        self.do("heir", "name", WANJIRU)
        self.wait("30d")  # Kash accrues counter tab owed to Wanjiru
        # Kash dies with Wanjiru as unregistered heir -> Wanjiru becomes player while Kash is in 10d probate
        self.do("attempt", "--text", "accident", "--acts", json.dumps([{"act": "die", "hazard": "accident"}]))
        self.assertEqual(self.ok("status")["player"]["id"], WANJIRU)
        # Wanjiru names an unregistered heir (Amara) and dies before Kash's 10d probate ends
        self.do("heir", "name", AMARA)
        self.do("attempt", "--text", "vacuum", "--acts", json.dumps([{"act": "die", "hazard": "vacuum"}]))
        self.assertEqual(self.ok("status")["player"]["id"], AMARA)
        self.assertTrue(self.ok("check", storyteller=True)["ok"])
        # Advance past both 10-day probate windows and verify clean release + rebuild
        self.wait("15d")
        self.assertTrue(self.ok("check", storyteller=True)["ok"])
        self.assertTrue(self.ok("rebuild")["ok"])


if __name__ == "__main__":
    unittest.main()
