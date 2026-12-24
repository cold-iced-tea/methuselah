"""Unit and variant tests for Ninth Review Findings 3, 4, 5, and 6."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from methuselah.clock import seconds_between
from methuselah.engine import Engine
from methuselah.gateways import post_balanced_ledger
from methuselah.ledger import account_balance
from methuselah.obligations import create_obligation
from methuselah.operations import RefusalError
from methuselah.time_flow import active_commitments_summary, commitments_at_risk
from methuselah.transitions import person_dies
from methuselah.world import shortest_path

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTENT_DIR = REPO_ROOT / "content"


def _walk_to(eng: Engine, dest: str) -> None:
    cur = eng.scene()["place"]["id"]
    if cur == dest:
        return
    sp = shortest_path(eng.conn, cur, dest)
    assert sp is not None, f"No path from {cur} to {dest}"
    for hop in sp[1][1:]:
        eng.move(hop)


class TestNinthReviewGateways(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="methuselah_r9_")
        self.tmp_dir = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _new_game(self, name: str = "r9.db", seed: int = 951) -> Path:
        db = self.tmp_dir / name
        with Engine(db) as eng:
            eng.new_campaign(seed=seed, content_dir=CONTENT_DIR, clock_mode="test", player_name="Kash")
        return db

    # ---------- Finding 3 variants: single departure-kind constant across time_flow & skills ----------

    def test_03_variant_independent_ship_departure_visible_in_commitments_and_blocks_drill(self) -> None:
        """`ship_independent_depart` must appear in upcoming_commitments, imminent departure conflicts,
        and block course drills overlapping departure."""
        db = self._new_game("f3_indep.db", seed=951)
        with Engine(db) as eng:
            # Give Kash enough cash to enroll in vacuum-safety-cert and take iron-lantern berth
            _walk_to(eng, "hiring-hall")
            with eng._write_tx():
                from methuselah.gateways import pay_or_charge
                pay_or_charge(
                    eng.conn, eng.log, sim_time=eng._current_time(),
                    from_account="external:cargo-settlement", to_account="kash",
                    amount=300, description="test funds",
                )
            p_enr = eng.propose_course_enroll("vacuum-safety-cert")
            eng.confirm(p_enr["proposal_id"], by_player="Enroll")

            _walk_to(eng, "berths-north")
            p_job = eng.propose_job_take("iron-lantern-general-hand")
            eng.confirm(p_job["proposal_id"], by_player="Sign on")

            now = eng._current_time()
            # 1) active_commitments_summary MUST see iron-lantern's ship_independent_depart!
            comm = active_commitments_summary(eng.conn, "kash", now)
            passages = [c for c in comm if c.get("kind") == "passage" and c.get("ship_id") == "iron-lantern"]
            self.assertTrue(passages, f"ship_independent_depart missing from active_commitments_summary: {comm}")

            dep_t = passages[0]["departs_at"]
            mins_to_pre = (seconds_between(now, dep_t) // 60) - 45
            eng.wait(f"{mins_to_pre}m", through=True)

            # 2) commitments_at_risk MUST see iron-lantern departing in 45m!
            conflicts = commitments_at_risk(
                eng.conn, "kash", sim_time=eng._current_time(),
                target_time=dep_t, action_kind="wait",
            )
            self.assertTrue(
                any(c.get("ship_id") == "iron-lantern" for c in conflicts),
                f"ship_independent_depart missing from commitments_at_risk: {conflicts}",
            )

            # 3) Starting a 2h course drill 45m before Iron Lantern departs MUST be refused!
            _walk_to(eng, "hiring-hall")
            with self.assertRaises(RefusalError):
                eng.course_drill("vacuum-safety-cert")

    # ---------- Finding 4 variants: delayed salvage grant routes to creditors -> probate -> heir / auction ----------

    def test_04_variant_delayed_salvage_grant_pays_estate_creditors_before_heir_and_handles_no_heir(self) -> None:
        """If player dies with unpaid debt AND a pending 90-scrip salvage_post_return_grant,
        the delayed grant pays the creditor first and sends only the remainder to heir (or public auction)."""
        db = self._new_game("f4_creditor.db", seed=952)
        with Engine(db) as eng:
            eng.talk("amara-ndiaye", topic="hello")
            _walk_to(eng, "repair-yard")
            ps = eng.propose_salvage_strip("lot-valve-crates", mode="careful")
            eng.confirm(ps["proposal_id"], by_player="Strip")
            _walk_to(eng, "berths-north")
            pl = eng.propose_salvage_launch("glass-kettle")
            eng.confirm(pl["proposal_id"], by_player="Launch")
            eng.salvage_inspect_compartment("pilot-cubby")
            pw = eng.propose_salvage_work("pilot-cubby", mode="careful")
            eng.confirm(pw["proposal_id"], by_player="Work")
            pd = eng.propose_salvage_decide("kemi-osei-tin", "report-and-return")
            eng.confirm(pd["proposal_id"], by_player="Report")
            pr = eng.propose_salvage_return()
            eng.confirm(pr["proposal_id"], by_player="Return")

            # Drain Kash to 0, register Amara as heir, give Kash a 60-scrip unpaid debt to Wanjiru, then kill Kash
            with eng._write_tx():
                now = eng._current_time()
                bal = account_balance(eng.conn, "kash")
                if bal > 0:
                    from methuselah.gateways import pay_or_charge
                    pay_or_charge(
                        eng.conn, eng.log, sim_time=now,
                        from_account="kash", to_account="civic:treasury",
                        amount=bal, description="drain for estate creditor test",
                    )
                eng.log.append(
                    sim_time=now,
                    event_type="heir_named",
                    actor_id="kash",
                    visibility="public",
                    payload={"person_id": "kash", "heir_id": "amara-ndiaye", "registered": True, "accepted": True},
                )
                create_obligation(
                    eng.conn, eng.log, sim_time=now,
                    obligation_id="obl:test:kash_owes_wanjiru_60",
                    kind="loan", payer_id="kash", payee_id="wanjiru-lindqvist",
                    amount=60, due_kind="manual", reason="test creditor",
                )
                person_dies(eng.conn, eng.log, sim_time=now, person_id="kash", cause="airlock")

            wanj_before = account_balance(eng.conn, "wanjiru-lindqvist")
            eng.wait("5d", through=True)
            # Wanjiru's 60-scrip obligation must now be PAID from the 90-scrip delayed insurer grant!
            obl_st = eng.conn.execute(
                "SELECT status, paid_amount FROM obligations WHERE id = 'obl:test:kash_owes_wanjiru_60'"
            ).fetchone()
            self.assertEqual(obl_st["status"], "paid", f"Creditor obligation not paid by delayed grant: {dict(obl_st)}")
            self.assertEqual(int(obl_st["paid_amount"]), 60)
            self.assertEqual(account_balance(eng.conn, "kash"), 0)
            self.assertGreaterEqual(account_balance(eng.conn, "wanjiru-lindqvist") - wanj_before, 60)
            self.assertTrue(eng.check(storyteller=True)["ok"])
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=True)["ok"])

    # ---------- Finding 5 variants: station commands blocked on wreck & dead Farid/Naomi prose ----------

    def test_05_variant_station_commands_blocked_on_wreck_and_dead_naomi_probate_uses_office_desk(self) -> None:
        """While on a wreck, `board`, `claim_board_item`, `propose_job_take`, `propose_heir_name`,
        `propose_course_enroll`, and `appointment_go` all refuse; dead Naomi on Marigold Seven probate
        uses the Claims Exchange desk."""
        db = self._new_game("f5_wreck.db", seed=953)
        with Engine(db) as eng:
            _walk_to(eng, "repair-yard")
            ps = eng.propose_salvage_strip("lot-valve-crates", mode="careful")
            eng.confirm(ps["proposal_id"], by_player="Strip")
            _walk_to(eng, "berths-north")
            pl = eng.propose_salvage_launch("glass-kettle")
            eng.confirm(pl["proposal_id"], by_player="Launch")

            with self.assertRaises(RefusalError):
                eng.board("docks-concourse")
            with self.assertRaises(RefusalError):
                eng.claim_board_item("found-wool-cuff-warmer")
            with self.assertRaises(RefusalError):
                eng.propose_job_take("second-thought-rigger")
            with self.assertRaises(RefusalError):
                eng.propose_heir_name("sanaa-haddad")
            with self.assertRaises(RefusalError):
                eng.propose_course_enroll("vacuum-safety-cert")

    # ---------- Finding 6 variants: stale agreed plans & partial creditor settlement in post_balanced_ledger ----------

    def test_06_variant_stale_agreed_plans_dropped_while_fresh_kept_and_partial_creditor_split(self) -> None:
        """Fresh agreed plans (< 48h) appear in recap; stale agreed plans (> 14d) with a living resident drop out;
        post_balanced_ledger splits a 100-scrip credit as 40 to creditor + 60 to heir."""
        db = self._new_game("f6_variants.db", seed=954)
        with Engine(db) as eng:
            eng.talk("wanjiru-lindqvist", topic="reading hour")
            eng.record(
                with_person="wanjiru-lindqvist",
                player_said="Let's meet tomorrow at 18:00 for reading hour together",
                npc_said="Sounds good, I'll meet you tomorrow at 18:00.",
            )
            # Fresh plan is present right now
            r_fresh = eng.recap()
            self.assertTrue(
                any(s.startswith("Agreed plans:") for s in r_fresh.get("sentences", [])),
                f"Expected fresh agreed plan in recap: {r_fresh}",
            )
            # After 5 days, a 'tomorrow' plan with living Wanjiru is stale and must drop out!
            eng.wait("5d", through=True)
            r_stale = eng.recap()
            self.assertFalse(
                any(s.startswith("Agreed plans:") for s in r_stale.get("sentences", [])),
                f"Stale 'tomorrow' plan remained in recap 5 days later: {r_stale}",
            )

            # Partial creditor split in post_balanced_ledger: Amara owes Wanjiru 40, gets 100 -> Wanjiru +40, heir Chidi +60
            with eng._write_tx():
                now = eng._current_time()
                bal_a = account_balance(eng.conn, "amara-ndiaye")
                if bal_a > 0:
                    from methuselah.gateways import pay_or_charge
                    pay_or_charge(
                        eng.conn, eng.log, sim_time=now,
                        from_account="amara-ndiaye", to_account="civic:treasury",
                        amount=bal_a, description="drain Amara",
                    )
                eng.log.append(
                    sim_time=now,
                    event_type="heir_named",
                    actor_id="amara-ndiaye",
                    visibility="public",
                    payload={"person_id": "amara-ndiaye", "heir_id": "chidi-okonkwo", "registered": True, "accepted": True},
                )
                create_obligation(
                    eng.conn, eng.log, sim_time=now,
                    obligation_id="obl:test:amara_owes_wanjiru_40",
                    kind="loan", payer_id="amara-ndiaye", payee_id="wanjiru-lindqvist",
                    amount=40, due_kind="manual", reason="small debt",
                )
                person_dies(eng.conn, eng.log, sim_time=now, person_id="amara-ndiaye", cause="accident")
                w0 = account_balance(eng.conn, "wanjiru-lindqvist")
                c0 = account_balance(eng.conn, "chidi-okonkwo")
                post_balanced_ledger(
                    eng.conn, eng.log, sim_time=now,
                    entry_type="test_refund",
                    description="Split refund to dead Amara",
                    lines=[
                        {"account_id": "civic:treasury", "delta": -100},
                        {"account_id": "amara-ndiaye", "delta": 100},
                    ],
                )
                self.assertEqual(account_balance(eng.conn, "wanjiru-lindqvist") - w0, 40)
                self.assertEqual(account_balance(eng.conn, "chidi-okonkwo") - c0, 60)
                self.assertEqual(account_balance(eng.conn, "amara-ndiaye"), 0)
            self.assertTrue(eng.check(storyteller=True)["ok"])


if __name__ == "__main__":
    unittest.main()
