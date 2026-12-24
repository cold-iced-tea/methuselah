"""Ninth review reproducing tests: merge seams, gateway bypasses, and sealed-save leaks against 75b8565."""

from __future__ import annotations

import json
import sqlite3
import unittest

import tools.play as play_mod
from methuselah.clock import seconds_between
from methuselah.engine import Engine
from methuselah.gateways import post_balanced_ledger
from methuselah.obligations import create_obligation
from methuselah.transitions import person_dies
from tests.regression.third_review import CONTENT, ReviewCase


class TestNinthReviewSeamsAndGateways(ReviewCase):
    def start_sealed(self, seed: int = 901) -> None:
        self.save = self.make_save_path()
        self.ok(
            "new",
            "--seed",
            str(seed),
            "--content",
            str(CONTENT),
            "--clock",
            "test",
            "--player",
            "Kash",
            "--sealed",
        )

    # ---------- Finding 1 (HIGH): records.py leaks unlearned dock-air inspection on quote-only confrontation ----------

    def test_01a_sealed_show_quote_only_to_captain_must_not_leak_unlearned_dock_air_inspection(self) -> None:
        """Finding 1a (HIGH): Showing ONLY Petra's 1,900-scrip yard quote to Captain Oyelaran must not mention the unlearned dock-air inspection."""
        self.start_sealed(seed=931)
        self.ok("move", "repair-yard")
        self.ok("talk", "petra-solis", "--topic", "Patient Margin door seal quote")
        self.ok("wait", "--until", "09:00", "--through")
        self.ok("move", "berth-14")
        res = self.ok("show", "1900 quote", "--to", "captain-oyelaran")
        blob = json.dumps(res).lower()
        self.assertNotIn(
            "dock-air",
            blob,
            f"Showing ONLY yard quote to Captain Oyelaran leaked unlearned dock-air inspection on sealed save: {res}",
        )

    def test_01b_sealed_show_quote_only_to_tunde_must_not_leak_unlearned_dock_air_inspection(self) -> None:
        """Finding 1b (HIGH): Showing ONLY Petra's yard quote to Tunde Bhatt must not make Tunde cite the unlearned dock-air Port Office check."""
        self.start_sealed(seed=932)
        self.ok("talk", "tunde-bhatt", "--topic", "hello")
        self.ok("move", "repair-yard")
        self.ok("talk", "petra-solis", "--topic", "Patient Margin door seal quote")
        self.ok("move", "wanjiru-counter")
        self.ok("show", "1900 quote", "--to", "tunde-bhatt")
        tk = self.ok("talk", "tunde-bhatt", "--topic", "Patient Margin berth")
        blob = json.dumps(tk).lower()
        self.assertNotIn(
            "dock air",
            blob,
            f"Showing ONLY yard quote to Tunde leaked unlearned dock-air Port Office check on sealed save: {tk}",
        )

    # ---------- Finding 2 (HIGH): `board --category ... claim` bypasses consent gate ----------

    def test_02_board_claim_with_leading_category_flag_must_still_require_consent(self) -> None:
        """Finding 2 (HIGH): Placing `--category` before `claim` must NOT bypass `board claim`'s guarded consent mark."""
        argv = ["board", "--category", "lost_and_found", "claim", "found-wool-cuff-warmer"]
        allowed, reason = play_mod.check_direct_command_allowed(
            argv,
            "No, leave it where it is—don't take anything!",
            agree_quote=None,
            scene_json={"time": "2260-08-14T07:00:00Z"},
            verifier_fn=None,
        )
        self.assertFalse(
            allowed,
            f"`board --category ... claim` bypassed the consent gate on explicit refusal (reason={reason!r})",
        )

    # ---------- Finding 3 (HIGH): `assert_body_available_for_activity` forgets `ship_independent_depart` ----------

    def test_03_yard_strip_must_refuse_when_overlapping_independent_ship_departure(self) -> None:
        """Finding 3 (HIGH): Starting a 3h yard strip 1h before Iron Lantern departs must be refused, not finish & pay in deep space."""
        self.start(seed=933)
        self.ok("move", "berths-north")
        self.do("job", "take", "iron-lantern-general-hand")

        conn = sqlite3.connect(self.save)
        try:
            dep_t = conn.execute(
                "SELECT due_time FROM due_events WHERE kind = 'ship_independent_depart' AND status = 'pending'"
            ).fetchone()[0]
        finally:
            conn.close()

        now_t = self.ok("status")["time"]
        mins_to_pre = (seconds_between(now_t, dep_t) // 60) - 60
        self.ok("wait", f"{mins_to_pre}m", "--through")
        self.ok("move", "repair-yard")

        res = self.call("salvage", "strip", "lot-valve-crates", "--mode", "careful")
        if res.returncode == 0:
            self.call("confirm", res.data["proposal_id"])
            conn = sqlite3.connect(self.save)
            try:
                p_row = conn.execute("SELECT ship_id FROM people WHERE id = 'kash'").fetchone()
                strips = conn.execute("SELECT id, pay FROM salvage_yard_log WHERE player_id = 'kash'").fetchall()
            finally:
                conn.close()
            self.fail(
                f"3h salvage strip ran across Iron Lantern departure and paid on Ceres while ship_id={p_row[0]!r}: {strips}"
            )

    # ---------- Finding 4 (HIGH): Delayed salvage insurer grant vanishes on death & leaves pending due_event ----------

    def test_04_delayed_salvage_insurer_grant_must_not_vanish_on_player_death(self) -> None:
        """Finding 4 (HIGH): If the player dies before their earned 72h salvage insurer reimbursement arrives, it must settle to their heir/estate instead of vanishing."""
        self.start(seed=934)
        self.ok("talk", "amara-ndiaye", "--topic", "hello")
        self.ok("move", "repair-yard")
        self.do("salvage", "strip", "lot-valve-crates", "--mode", "careful")
        self.ok("move", "berths-north")
        self.do("salvage", "launch", "glass-kettle")
        self.ok("salvage", "inspect", "manifold-bay")
        self.do("salvage", "work", "manifold-bay", "--mode", "careful")
        self.ok("salvage", "inspect", "pilot-cubby")
        self.do("salvage", "work", "pilot-cubby", "--mode", "careful")
        self.do("salvage", "decide", "kemi-osei-tin", "report-and-return")
        self.do("salvage", "return")

        self.ok("wait", "--until", "09:00", "--through")
        self.ok("move", "civic-registry")
        self.do("heir", "name", "amara-ndiaye")
        self.do(
            "attempt",
            "--text",
            "fatal accident",
            "--acts",
            json.dumps([{"act": "die", "cause": "airlock"}]),
        )
        self.ok("wait", "12d", "--through")

        conn = sqlite3.connect(self.save)
        try:
            paid = conn.execute(
                "SELECT COUNT(*) FROM events WHERE event_type = 'ledger_posted' AND payload_json LIKE '%salvage_insurer_grant%'"
            ).fetchone()[0]
        finally:
            conn.close()
        self.assertGreater(
            paid,
            0,
            "Earned 90-scrip salvage_insurer_grant silently vanished when Kash died before the 72h timer fired instead of paying heir Amara.",
        )

    # ---------- Finding 5 (MEDIUM): Station actions while out on salvage wreck & dead Naomi on salvage return ----------

    def test_05a_out_on_salvage_wreck_must_refuse_ceres_job_take_and_heir_name(self) -> None:
        """Finding 5a (MEDIUM): While out on Glass Kettle aboard Second Thought, Ceres station commands `job take` and `heir name` must be refused."""
        self.start(seed=935)
        self.ok("move", "repair-yard")
        self.do("salvage", "strip", "lot-valve-crates", "--mode", "careful")
        self.ok("move", "berths-north")
        self.do("salvage", "launch", "glass-kettle")

        r_job = self.call("job", "take", "second-thought-rigger")
        self.assertNotEqual(
            r_job.returncode,
            0,
            f"`job take second-thought-rigger` succeeded while out on Glass Kettle: {r_job.data}",
        )
        r_heir = self.call("heir", "name", "sanaa-haddad")
        self.assertNotEqual(
            r_heir.returncode,
            0,
            f"`heir name` succeeded while out on Glass Kettle: {r_heir.data}",
        )

    def test_05b_salvage_return_must_not_narrate_dead_naomi_keller_logging_the_filing(self) -> None:
        """Finding 5b (MEDIUM): If Naomi Keller died before `salvage return`, settlement prose must not narrate dead Naomi logging the filing."""
        self.start(seed=936)
        self.ok("move", "repair-yard")
        self.do("salvage", "strip", "lot-valve-crates", "--mode", "careful")
        self.ok("move", "berths-north")
        self.do("salvage", "launch", "glass-kettle")
        self.ok("salvage", "inspect", "pilot-cubby")
        self.do("salvage", "work", "pilot-cubby", "--mode", "careful")
        self.do("salvage", "decide", "kemi-osei-tin", "report-and-return")

        with Engine(self.save) as eng:
            with eng._write_tx():
                person_dies(
                    eng.conn,
                    eng.log,
                    sim_time=eng._current_time(),
                    person_id="naomi-keller",
                    cause="accident",
                    official_cause="accident",
                )

        ret = self.do("salvage", "return")
        res = ret.get("result") or ret
        blob = json.dumps(res.get("find_settlements") or []).lower()
        self.assertNotIn(
            "naomi keller logs",
            blob,
            f"Dead Naomi Keller was narrated logging the salvage filing on return: {res.get('find_settlements')}",
        )

    # ---------- Finding 6 (MEDIUM): Stale/dead `recap` agreed plans & `post_balanced_ledger` skipping estate creditors ----------

    def test_06a_recap_agreed_plans_must_not_list_dead_person_sixty_days_later(self) -> None:
        """Finding 6a (MEDIUM): `recap` agreed plans must not keep reminding the player to meet a dead resident 60 days later."""
        self.start(seed=937)
        self.ok("talk", "wanjiru-lindqvist", "--topic", "Thursday reading hour")
        self.ok(
            "record",
            "--with",
            "wanjiru-lindqvist",
            "--player-said",
            "Let's meet Thursday at 18:00 for reading hour together",
            "--npc-said",
            "Sounds good, I'll meet you Thursday at 18:00.",
        )
        with Engine(self.save) as eng:
            with eng._write_tx():
                person_dies(
                    eng.conn,
                    eng.log,
                    sim_time=eng._current_time(),
                    person_id="wanjiru-lindqvist",
                    cause="accident",
                    official_cause="accident",
                )
        self.ok("wait", "60d", "--through")
        recap = self.ok("recap")
        agreed = [s for s in recap.get("sentences", []) if s.startswith("Agreed plans:")]
        self.assertEqual(
            agreed,
            [],
            f"Recap still lists an agreed plan with dead Wanjiru 60 days later: {agreed}",
        )

    def test_06b_post_balanced_ledger_to_dead_payee_must_pay_estate_creditors_before_heir(self) -> None:
        """Finding 6b (MEDIUM): `post_balanced_ledger` routing money to a dead person must pay unpaid estate creditors before the heir."""
        self.start(seed=938)
        with Engine(self.save) as eng:
            with eng._write_tx():
                now = eng._current_time()
                eng.log.append(
                    sim_time=now,
                    event_type="heir_named",
                    actor_id="amara-ndiaye",
                    visibility="public",
                    payload={
                        "person_id": "amara-ndiaye",
                        "heir_id": "chidi-okonkwo",
                        "registered": True,
                        "accepted": True,
                    },
                )
                create_obligation(
                    eng.conn,
                    eng.log,
                    sim_time=now,
                    obligation_id="obl:test:amara_owes_wanjiru",
                    kind="loan",
                    payer_id="amara-ndiaye",
                    payee_id="wanjiru-lindqvist",
                    amount=500,
                    due_kind="manual",
                    reason="test debt",
                )
                person_dies(eng.conn, eng.log, sim_time=now, person_id="amara-ndiaye", cause="accident")
                bal_w_before = eng.conn.execute(
                    "SELECT COALESCE(SUM(delta), 0) FROM ledger_lines WHERE account_id = 'wanjiru-lindqvist'"
                ).fetchone()[0]
                bal_c_before = eng.conn.execute(
                    "SELECT COALESCE(SUM(delta), 0) FROM ledger_lines WHERE account_id = 'chidi-okonkwo'"
                ).fetchone()[0]
                post_balanced_ledger(
                    eng.conn,
                    eng.log,
                    sim_time=now,
                    entry_type="test_refund",
                    description="Refund to dead Amara",
                    lines=[
                        {"account_id": "civic:treasury", "delta": -100},
                        {"account_id": "amara-ndiaye", "delta": 100},
                    ],
                )
                bal_w_after = eng.conn.execute(
                    "SELECT COALESCE(SUM(delta), 0) FROM ledger_lines WHERE account_id = 'wanjiru-lindqvist'"
                ).fetchone()[0]
                bal_c_after = eng.conn.execute(
                    "SELECT COALESCE(SUM(delta), 0) FROM ledger_lines WHERE account_id = 'chidi-okonkwo'"
                ).fetchone()[0]

        self.assertGreater(
            bal_w_after - bal_w_before,
            0,
            f"post_balanced_ledger sent 100 scrip straight to heir Chidi (+{bal_c_after - bal_c_before}) while unpaid creditor Wanjiru got +{bal_w_after - bal_w_before}.",
        )


if __name__ == "__main__":
    unittest.main()
