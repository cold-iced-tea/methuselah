"""Eighth review reproducing tests: salvage transitions, zero-risk exploits, and non-departing berths."""

from __future__ import annotations

import json
import sqlite3
import unittest

from methuselah.engine import Engine
from methuselah.transitions import person_dies
from tests.regression.third_review import ReviewCase


class TestEighthReviewSalvageAndBerths(ReviewCase):
    def test_01a_salvage_return_must_not_pay_dead_captain_or_break_check(self) -> None:
        """Finding 1a (CRITICAL): `salvage return` after Sanaa Haddad dies must not pay a dead account or break `check`."""
        self.start(seed=801)
        self.ok("move", "repair-yard")
        self.do("salvage", "strip", "lot-valve-crates", "--mode", "careful")
        self.ok("move", "berths-north")
        self.do("salvage", "launch", "glass-kettle")
        self.do("salvage", "work", "manifold-bay", "--mode", "careful")

        with Engine(self.save) as eng:
            with eng._write_tx():
                person_dies(
                    eng.conn,
                    eng.log,
                    sim_time=eng._current_time(),
                    person_id="sanaa-haddad",
                    cause="stroke",
                    official_cause="stroke",
                )

        res = self.call("salvage", "return")
        if res.returncode == 0:
            pid = res.data["proposal_id"]
            self.call("confirm", pid)

        chk = self.ok("check", "--storyteller")
        self.assertTrue(
            chk["ok"],
            f"Returning from salvage after captain's death corrupted check invariants: {chk.get('errors')}",
        )
        conn = sqlite3.connect(self.save)
        try:
            sanaa_bal = conn.execute(
                "SELECT COALESCE(SUM(delta), 0) FROM ledger_lines WHERE account_id = 'sanaa-haddad'"
            ).fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(sanaa_bal, 0, f"Dead captain sanaa-haddad received balance={sanaa_bal} on salvage return")

    def test_01b_player_death_mid_salvage_must_close_active_salvage_run(self) -> None:
        """Finding 1b (CRITICAL): Player dying mid-salvage via `attempt die` must close `salvage_runs`."""
        self.start(seed=802)
        self.ok("move", "repair-yard")
        self.do("salvage", "strip", "lot-valve-crates", "--mode", "careful")
        self.ok("move", "berths-north")
        self.do("salvage", "launch", "glass-kettle")
        self.do(
            "attempt",
            "--text",
            "tether snaps during EVA",
            "--acts",
            json.dumps([{"act": "die", "cause": "tether snap"}]),
        )

        conn = sqlite3.connect(self.save)
        try:
            active_for_dead = conn.execute(
                "SELECT id, player_id, status FROM salvage_runs WHERE player_id = 'kash' AND status = 'active'"
            ).fetchall()
        finally:
            conn.close()
        self.assertEqual(
            active_for_dead,
            [],
            f"Dead player still holds active salvage_runs after person_dies: {active_for_dead}",
        )

    def test_01c_salvage_strip_must_refuse_when_supervisor_petra_is_dead(self) -> None:
        """Finding 1c (HIGH): Yard stripping supervised by Petra Solis must not run and award trust after Petra dies."""
        self.start(seed=803)
        with Engine(self.save) as eng:
            with eng._write_tx():
                person_dies(
                    eng.conn,
                    eng.log,
                    sim_time=eng._current_time(),
                    person_id="petra-solis",
                    cause="yard accident",
                    official_cause="yard accident",
                )
        self.ok("move", "repair-yard")
        res = self.call("salvage", "strip", "lot-valve-crates", "--mode", "careful")
        self.assertNotEqual(
            res.returncode,
            0,
            f"salvage strip succeeded even though supervisor Petra Solis is dead: {res.data}",
        )

    def test_05a_blind_careful_salvage_must_not_bypass_uninspected_hazard(self) -> None:
        """Finding 5a (HIGH): Working Glass Kettle's pressurized manifold-bay with 0 inspections must not safely yield 100% haul."""
        self.start(seed=804)
        self.ok("move", "repair-yard")
        self.do("salvage", "strip", "lot-valve-crates", "--mode", "careful")
        self.ok("move", "berths-north")
        self.do("salvage", "launch", "glass-kettle")
        # Never call `salvage inspect manifold-bay` — work it completely blind in careful mode!
        res = self.call("salvage", "work", "manifold-bay", "--mode", "careful")
        if res.returncode == 0:
            conf = self.ok("confirm", res.data["proposal_id"])
            work_res = conf.get("result") or conf
            self.assertTrue(
                bool(work_res.get("hazard_triggered")) or int(work_res.get("value_gained_scrip", 0)) < 240,
                f"Blind careful work on uninspected 4.2-bar pressurized bay bypassed the hazard completely: {work_res}",
            )

    def test_05b_heir_must_not_restrip_wreck_already_stripped_by_predecessor(self) -> None:
        """Finding 5b (HIGH): Once The Glass Kettle is stripped by Kash, heir Amara must not find it unstripped again."""
        self.start(seed=805)
        self.ok("talk", "amara-ndiaye", "--topic", "hello")
        self.ok("move", "repair-yard")
        self.do("salvage", "strip", "lot-valve-crates", "--mode", "careful")
        self.ok("move", "berths-north")
        self.do("salvage", "launch", "glass-kettle")
        self.do("salvage", "work", "manifold-bay", "--mode", "careful")
        self.do("salvage", "work", "aft-tank-collar", "--mode", "careful")
        self.do("salvage", "work", "pilot-cubby", "--mode", "careful")
        self.do("salvage", "decide", "kemi-osei-tin", "pocket-quietly")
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
        self.ok("wait", "11d", "--through")

        sv = self.ok("salvage", "status")
        gk = next(w for w in sv["wrecks"] if w["id"] == "glass-kettle")
        self.assertTrue(
            gk["completed"],
            f"Heir Amara sees already-stripped Glass Kettle as completed=False and can strip it all over again: {gk}",
        )

    def test_05c_empty_spare_hand_salvage_return_must_not_pay_stipend_for_zero_work(self) -> None:
        """Finding 5c (HIGH): Launching Glass Kettle and immediately returning with 0 work must not pay 60 scrip."""
        self.start(seed=806)
        self.ok("move", "repair-yard")
        self.do("salvage", "strip", "lot-valve-crates", "--mode", "careful")
        self.ok("move", "berths-north")
        bal_before = self.ok("status")["player"]["money"]
        self.do("salvage", "launch", "glass-kettle")
        ret = self.do("salvage", "return")
        res = ret.get("result") or ret
        self.assertEqual(
            int(res.get("player_haul_pay", 0)),
            0,
            f"Empty launch->return with 0 work paid free stipend: {res} (bal {bal_before} -> {res.get('balance')})",
        )

    def test_07_advertised_no_cert_berths_iron_lantern_and_second_thought_must_depart(self) -> None:
        """Finding 7 (HIGH): Taking advertised no-cert berth `iron-lantern-general-hand` must eventually depart and pay."""
        self.start(seed=807)
        self.ok("move", "berths-north")
        self.do("job", "take", "iron-lantern-general-hand")
        # Iron Lantern declares target_departure=2260-08-19T08:00 (Day 6) and a 6-week (42d) voyage.
        self.ok("wait", "60d", "--through")

        conn = sqlite3.connect(self.save)
        try:
            deps = conn.execute(
                "SELECT COUNT(*) FROM events WHERE event_type = 'ship_departed' AND json_extract(payload_json, '$.ship_id') = 'iron-lantern'"
            ).fetchone()[0]
        finally:
            conn.close()
        self.assertGreater(
            deps,
            0,
            "Iron Lantern never departed even 60 days after player took its advertised 6-week berth.",
        )


if __name__ == "__main__":
    unittest.main()
