"""Unit tests for ordinary-act improvised attempts (`methuselah/improvise.py`, Part A)."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import unittest

from methuselah.engine import Engine
from methuselah.knowledge import get_attribute
from methuselah.ledger import account_balance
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


class TestImproviseOrdinaryActs(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = make_test_scratch(self.id(), "unit-improvise")
        self.save = self.scratch / "game.db"
        rc, d = _cli(self.save, "new", "--seed", "1", "--clock", "test", "--content", str(CONTENT_DIR))
        self.assertEqual(rc, 0, d)

    def tearDown(self) -> None:
        cleanup_scratch(self.scratch)

    def _attempt(self, text: str, acts: list[dict], *, confirm: bool = True) -> tuple[int, dict, int | None, dict | None]:
        rc, d = _cli(self.save, "attempt", "--text", text, "--acts", json.dumps(acts))
        if rc != 0 or not confirm:
            return rc, d, None, None
        pid = d["data"]["proposal_id"]
        rc2, d2 = _cli(self.save, "confirm", pid, "--by-player", "Yes")
        return rc, d, rc2, d2

    def test_raw_effects_and_forbidden_acts_are_refused(self) -> None:
        # Legacy --effects flag rejected with exit 2
        rc, d = _cli(
            self.save,
            "attempt",
            "--text",
            "legacy",
            "--effects",
            json.dumps([{"type": "money_transfer", "from": "$player", "to": "tunde-bhatt", "amount": 1}]),
        )
        self.assertEqual(rc, 2, d)
        self.assertIs(d["ok"], False)

        # Forbidden acts, raw types, scheduling, explicit IDs, contracts, ships, situations, facts
        forbidden = [
            [{"type": "money_transfer", "from": "$player", "to": "tunde-bhatt", "amount": 1}],
            [{"act": "schedule", "after": "1m"}],
            [{"act": "pay", "to": "tunde-bhatt", "amount": 1, "id": "sit:leaking-cargo-seal:default"}],
            [{"act": "pay", "to": "tunde-bhatt", "amount": 1, "due_id": "x"}],
            [{"act": "contract_set", "contract": "contract-pm-dov-silence"}],
            [{"act": "ship_status", "ship": "patient-margin"}],
            [{"act": "resolve_situation", "situation": "leaking-cargo-seal"}],
            [{"act": "learn_fact", "fact": "pm-seal-leaking-vacuum"}],
            [{"act": "set_fact", "fact": "pm-seal-leaking-vacuum"}],
            [{"act": "pay", "to": "hold:anything", "amount": 10}],
            [{"act": "pay", "to": "system:opening-equity", "amount": 10}],
            [{"act": "pay", "to": "kash", "amount": 10}],
            [{"act": "pay", "to": "tunde-bhatt", "amount": -5}],
            [{"act": "pay", "to": "tunde-bhatt", "amount": 0}],
            [{"act": "pay", "to": "dov-amadi", "amount": 10}],  # unmet absent person
            [],
        ]
        for bad in forbidden:
            with self.subTest(bad=bad):
                rc_b, d_b, _, _ = self._attempt("forbidden", bad, confirm=False)
                self.assertEqual(rc_b, 2, (bad, d_b))
                self.assertNotIn("dov", json.dumps(d_b).lower())

        # Check integrity untouched
        rc_c, d_c = _cli(self.save, "check", storyteller=True)
        self.assertEqual(rc_c, 0)
        self.assertTrue(d_c["data"]["ok"], d_c)

    def test_cumulative_money_trust_and_physical_bounds_enforced_sequentially(self) -> None:
        # Two payments exceeding 212 scrip refused at proposal
        rc, d, _, _ = self._attempt(
            "Overdraw across two payments",
            [
                {"act": "pay", "to": "Wanjiru Lindqvist", "amount": 150, "for": "part 1"},
                {"act": "pay", "to": "Tunde Bhatt", "amount": 100, "for": "part 2"},
            ],
            confirm=False,
        )
        self.assertEqual(rc, 2, d)

        # Two trust deltas totaling +12 (> 10 cap) refused
        rc, d, _, _ = self._attempt(
            "Over-flatter Wanjiru",
            [
                {"act": "change_trust", "who": "Wanjiru Lindqvist", "delta": 6},
                {"act": "change_trust", "who": "Wanjiru Lindqvist", "delta": 6},
            ],
            confirm=False,
        )
        self.assertEqual(rc, 2, d)

        # Walk to berth-14 so patient-margin is berthed here; two repairs of 0.15 on 0.2 leak refused!
        self.assertEqual(_cli(self.save, "move", "Docks Concourse")[0], 0)
        self.assertEqual(_cli(self.save, "move", "Berth 14")[0], 0)
        rc, d, _, _ = self._attempt(
            "Over-repair leak below zero",
            [
                {"act": "repair", "target": "Patient Margin", "key": "seal_leak_kpa_hr", "amount": 0.15},
                {"act": "repair", "target": "Patient Margin", "key": "seal_leak_kpa_hr", "amount": 0.15},
            ],
            confirm=False,
        )
        self.assertEqual(rc, 2, d)

        # Non-physical boolean situation flag cannot be modified via damage/repair
        rc, d, _, _ = self._attempt(
            "Flip seal_repaired boolean",
            [{"act": "repair", "target": "Patient Margin", "key": "seal_repaired", "amount": 1}],
            confirm=False,
        )
        self.assertEqual(rc, 2, d)

        # Valid damage + repair within declared range [0.0, 10.0] succeeds and updates attribute
        rc, d, rc2, d2 = self._attempt(
            "Pry seal slightly then tighten back",
            [
                {"act": "damage", "target": "Patient Margin", "key": "seal_leak_kpa_hr", "amount": 0.3},
                {"act": "repair", "target": "Patient Margin", "key": "seal_leak_kpa_hr", "amount": 0.1},
            ],
        )
        self.assertEqual(rc, 0, d)
        self.assertEqual(rc2, 0, d2)
        with Engine(self.save) as eng:
            self.assertAlmostEqual(get_attribute(eng.conn, "patient-margin", "seal_leak_kpa_hr"), 0.4, places=5)

        # Damaging Patient Margin remotely from another place is refused!
        self.assertEqual(_cli(self.save, "move", "Docks Concourse")[0], 0)
        rc, d, _, _ = self._attempt(
            "Remote damage",
            [{"act": "damage", "target": "Patient Margin", "key": "seal_leak_kpa_hr", "amount": 0.1}],
            confirm=False,
        )
        self.assertEqual(rc, 2, d)

    def test_ordinary_acts_walk_take_leave_give_ask_tell_hurt_and_cost_quoting(self) -> None:
        # 1) Take an object, walk to Docks Concourse, leave it; verify exact travel minutes quoted!
        rc, d, rc2, d2 = self._attempt(
            "Haul broth crates to Docks Concourse",
            [
                {"act": "take", "object": "broth crates"},
                {"act": "walk", "to": "Docks Concourse"},
                {"act": "leave", "object": "broth crates"},
                {"act": "spend_time", "duration": "10m"},
            ],
        )
        self.assertEqual(rc, 0, d)
        self.assertEqual(d["data"]["cost"]["money"], 0)
        self.assertEqual(d["data"]["cost"]["minutes"], 14)  # 4m walk + 10m spend_time
        self.assertEqual(rc2, 0, d2)

        # Leaving something you are not carrying is refused
        rc, d, _, _ = self._attempt(
            "Drop crates again",
            [{"act": "leave", "object": "broth crates"}],
            confirm=False,
        )
        self.assertEqual(rc, 2, d)

        # Walk back to counter: taking crates left at Docks Concourse from here is refused!
        self.assertEqual(_cli(self.save, "move", "wanjiru-counter")[0], 0)
        rc, d, _, _ = self._attempt(
            "Remote take",
            [{"act": "take", "object": "broth crates"}],
            confirm=False,
        )
        self.assertEqual(rc, 2, d)

        # 2) Ask Wanjiru to arrange a meeting in 2h -> creates open appointment/promise (no raw schedule!)
        rc, d, rc2, d2 = self._attempt(
            "Arrange meeting with Wanjiru",
            [
                {
                    "act": "ask",
                    "who": "Wanjiru Lindqvist",
                    "request": "discuss shift pay privately",
                    "meet_place": "Docks Concourse",
                    "meet_in": "2h",
                }
            ],
        )
        self.assertEqual(rc, 0, d)
        self.assertEqual(rc2, 0, d2)
        ask_out = d2["data"]["result"]["acts"][0]
        self.assertTrue(ask_out["accepted"], ask_out)
        self.assertIn("appointment_id", ask_out)
        rc_p, d_p = _cli(self.save, "promise", "list")
        self.assertEqual(rc_p, 0)
        self.assertTrue(any(p["id"] == ask_out["appointment_id"] for p in d_p["data"]["promises"]))

        # 3) Ask can be refused when trust is negative!
        rc, d, rc2, d2 = self._attempt(
            "Offend Tunde then ask a favor",
            [
                {"act": "change_trust", "who": "Tunde Bhatt", "delta": -10, "note": "rude"},
                {"act": "ask", "who": "Tunde Bhatt", "request": "carry my pack"},
            ],
        )
        self.assertEqual(rc, 0, d)
        self.assertEqual(rc2, 0, d2)
        self.assertFalse(d2["data"]["result"]["acts"][1]["accepted"])

        # 4) Take an existing unowned object and give it to Wanjiru; get hurt (minor injury); tell known fact
        self.assertEqual(_cli(self.save, "talk", "tunde-bhatt", "--topic", "door")[0], 0)
        rc, d, rc2, d2 = self._attempt(
            "Pass dock chalk, relay door news, and scrape knuckles",
            [
                {"act": "take", "object": "dock chalk"},
                {"act": "give", "to": "Wanjiru Lindqvist", "object": "dock chalk"},
                {"act": "tell", "to": "Wanjiru Lindqvist", "fact": "pm-door-inspected-clean"},
                {"act": "hurt", "who": "$player", "severity": "minor", "cause": "scraped knuckles on latch"},
            ],
        )
        self.assertEqual(rc, 0, d)
        self.assertEqual(rc2, 0, d2)
        with Engine(self.save) as eng:
            self.assertEqual(get_attribute(eng.conn, "kash", "health"), 90)
            tok = get_attribute(eng.conn, "object:dock-chalk", "state")
            self.assertEqual(tok["holder_id"], "wanjiru-lindqvist")

        # 5) Check rebuild + integrity pass completely
        self.assertEqual(_cli(self.save, "rebuild")[0], 0)
        rc_c, d_c = _cli(self.save, "check", storyteller=True)
        self.assertEqual(rc_c, 0)
        self.assertTrue(d_c["data"]["ok"], d_c)

    def test_die_returns_public_notice_without_leaking_unofficial_cause_or_estate(self) -> None:
        rc, d, rc2, d2 = self._attempt(
            "Tunde dies privately",
            [{"act": "die", "who": "tunde-bhatt", "cause": "SECRET-CAUSE-777"}],
        )
        self.assertEqual(rc, 0, d)
        self.assertEqual(rc2, 0, d2)
        blob = json.dumps(d2)
        self.assertNotIn("SECRET-CAUSE-777", blob)
        self.assertNotIn("145", blob)
        self.assertIn("Tunde Bhatt", blob)

    def test_walk_attempt_refused_while_aboard_underway_ship(self) -> None:
        self.assertEqual(_cli(self.save, "move", "Docks Concourse")[0], 0)
        self.assertEqual(_cli(self.save, "move", "Berth 14")[0], 0)
        rc_j, d_j = _cli(self.save, "job", "take", "patient-margin-general-hand")
        self.assertEqual(rc_j, 0, d_j)
        self.assertEqual(_cli(self.save, "confirm", d_j["data"]["proposal_id"], "--by-player", "Yes")[0], 0)
        self.assertEqual(_cli(self.save, "wait", "4d", "--through")[0], 0)

        rc, d, _, _ = self._attempt(
            "Try walking back to counter from space",
            [{"act": "walk", "to": "Wanjiru's Counter"}],
            confirm=False,
        )
        self.assertEqual(rc, 2, d)

    def test_danger_hazards_deadly_warning_and_plain_word_help_and_death(self) -> None:
        # 1) `help` and refused `attempt` list what can be attempted in plain words (no internal IDs!)
        rc_h, help_txt = _cli(self.save, "help", json_mode=False)
        self.assertEqual(rc_h, 0, help_txt)
        for word in ("pay", "walk", "ask", "hurt", "die", "vacuum", "machine", "fight", "neglect"):
            self.assertIn(word, help_txt.lower())
        self.assertNotIn("$player", help_txt)

        rc_ref, d_ref = _cli(self.save, "attempt", "--text", "bad", "--acts", json.dumps([{"act": "fly"}]))
        self.assertEqual(rc_ref, 2)
        self.assertIn("die", d_ref["reason"].lower())
        self.assertIn("hurt", d_ref["reason"].lower())
        self.assertNotIn("$player", d_ref["reason"])

        # 2) Machine, fight, and neglect injuries accumulate health loss; when lethal, proposal warns DEADLY before confirm!
        rc1, d1, rc1c, _ = self._attempt(
            "Caught sleeve in cargo winch",
            [{"act": "hurt", "who": "me", "hazard": "machine", "severity": "severe"}],
        )
        self.assertEqual(rc1, 0, d1)
        self.assertIsNone(d1["data"].get("notice"))  # 100 -> 50 health, non-deadly
        self.assertEqual(rc1c, 0)

        rc2, d2, rc2c, _ = self._attempt(
            "Missed sleep and water for days",
            [{"act": "hurt", "hazard": "neglect", "severity": "moderate"}],
        )
        self.assertEqual(rc2, 0, d2)
        self.assertIsNone(d2["data"].get("notice"))  # 50 -> 25 health, still alive
        self.assertEqual(rc2c, 0)

        # Next severe fight injury would drop 25 -> 0: proposal MUST warn deadly BEFORE confirming!
        rc3, d3, _, _ = self._attempt(
            "Bad dockside brawl",
            [{"act": "hurt", "hazard": "fight", "severity": "severe"}],
            confirm=False,
        )
        self.assertEqual(rc3, 0, d3)
        self.assertIn("deadly", str(d3["data"].get("notice", "")).lower())
        self.assertIn("kill", str(d3["data"].get("notice", "")).lower())

        # Confirming kills the player without ever using an internal name!
        rc3c, d3c = _cli(self.save, "confirm", d3["data"]["proposal_id"], "--by-player", "Accept fate")
        self.assertEqual(rc3c, 0, d3c)
        self.assertNotEqual(_cli(self.save, "brief")[1]["data"]["public"]["player"]["id"], "kash")

        # 3) Fresh player can also reach death directly via plain vacuum hazard without knowing any internal name
        rc4, d4, _, _ = self._attempt(
            "Step into unpressurized lock",
            [{"act": "die", "hazard": "vacuum"}],
            confirm=False,
        )
        self.assertEqual(rc4, 0, d4)
        self.assertIn("deadly", str(d4["data"].get("notice", "")).lower())
        rc4c, d4c = _cli(self.save, "confirm", d4["data"]["proposal_id"], "--by-player", "Open the lock")
        self.assertEqual(rc4c, 0, d4c)
        self.assertTrue(_cli(self.save, "check", storyteller=True)[1]["data"]["ok"])

    def test_heirs_react_accept_or_decline_change_trust_and_unaccepted_estate_auctions(self) -> None:
        # 1) Meet Wanjiru at counter first, then register Wanjiru (named_heir.accepts == True, trust_delta == +15) at Port Office:
        #    accurate office notice, Wanjiru reacts in her own voice, trust increases, and she reacts in `talk`!
        self.assertEqual(_cli(self.save, "talk", "Wanjiru Lindqvist", "--topic", "hello")[0], 0)
        self.assertEqual(_cli(self.save, "wait", "15m", "--through")[0], 0)
        self.assertEqual(_cli(self.save, "move", "Docks Concourse")[0], 0)
        self.assertEqual(_cli(self.save, "move", "Port Office")[0], 0)

        with Engine(self.save) as eng:
            rel0 = eng.conn.execute(
                "SELECT trust FROM relationships WHERE person_id='wanjiru-lindqvist' AND target_id='kash'"
            ).fetchone()
            w_trust_before = int(rel0["trust"]) if rel0 else 0

        rc_p, d_p = _cli(self.save, "heir", "name", "Wanjiru Lindqvist")
        self.assertEqual(rc_p, 0, d_p)
        self.assertIn("registers it", str(d_p["data"].get("notice", "")).lower())
        rc_c, d_c = _cli(self.save, "confirm", d_p["data"]["proposal_id"], "--by-player", "Register Wanjiru")
        self.assertEqual(rc_c, 0, d_c)
        res = d_c["data"]["result"]
        self.assertTrue(res["accepted"], res)
        self.assertTrue(res["registered"], res)
        self.assertIn("sober thing", res["says"].lower())

        with Engine(self.save) as eng:
            rel1 = eng.conn.execute(
                "SELECT trust FROM relationships WHERE person_id='wanjiru-lindqvist' AND target_id='kash'"
            ).fetchone()
            self.assertEqual(int(rel1["trust"]), w_trust_before + 15)

        # Walk back to Wanjiru's Counter -> talking to Wanjiru brings up her named_heir reaction!
        self.assertEqual(_cli(self.save, "move", "Docks Concourse")[0], 0)
        self.assertEqual(_cli(self.save, "move", "wanjiru-counter")[0], 0)
        rc_t, d_t = _cli(self.save, "talk", "Wanjiru Lindqvist", "--topic", "I registered you as my heir")
        self.assertEqual(rc_t, 0, d_t)
        self.assertTrue(any("sober thing" in t["says"].lower() for t in d_t["data"]["topics"]), d_t)

        # 2) Meet Dov Amadi on Deck 3 first, then name Dov Amadi (named_heir.accepts == False) -> Dov declines!
        #    Kash now has NO accepted heir, so on death Kash's estate goes to public auction!
        self.assertEqual(_cli(self.save, "move", "old-company-decks-3")[0], 0)
        self.assertEqual(_cli(self.save, "talk", "Dov Amadi", "--topic", "hello")[0], 0)
        self.assertEqual(_cli(self.save, "move", "wanjiru-counter")[0], 0)
        self.assertEqual(_cli(self.save, "move", "Docks Concourse")[0], 0)
        self.assertEqual(_cli(self.save, "move", "Port Office")[0], 0)
        rc_p2, d_p2 = _cli(self.save, "heir", "name", "Dov Amadi")
        self.assertEqual(rc_p2, 0, d_p2)
        rc_c2, d_c2 = _cli(self.save, "confirm", d_p2["data"]["proposal_id"], "--by-player", "Register Dov")
        self.assertEqual(rc_c2, 0, d_c2)
        res2 = d_c2["data"]["result"]
        self.assertFalse(res2["accepted"], res2)
        self.assertEqual(res2["status"], "declined")
        self.assertIsNone(res2["heir"])
        self.assertIn("keep my name off", res2["says"].lower())

        # Brief shows no accepted heir; dying auctions Kash's 212 scrip to public-auction!
        self.assertIsNone(_cli(self.save, "brief")[1]["data"]["public"]["player"]["heir"])
        rc_d, d_d, rc_dc, d_dc = self._attempt("Vacuum accident", [{"act": "die", "hazard": "vacuum"}])
        self.assertEqual(rc_d, 0, d_d)
        self.assertEqual(rc_dc, 0, d_dc)
        bals = _cli(self.save, "ledger", storyteller=True)[1]["data"]["balances"]
        self.assertEqual(bals["kash"], 0)
        self.assertEqual(bals["public-auction"], 212)
        self.assertNotEqual(_cli(self.save, "brief")[1]["data"]["public"]["player"]["id"], "dov-amadi")
        self.assertTrue(_cli(self.save, "check", storyteller=True)[1]["data"]["ok"])

    def test_taking_and_stealing_require_existing_objects_owners_and_witness_reactions(self) -> None:
        # 1) Cannot take or steal a nonexistent object or a non-portable fixture
        rc_none, d_none, _, _ = self._attempt("Take imaginary gold", [{"act": "take", "object": "imaginary gold"}], confirm=False)
        self.assertEqual(rc_none, 2, d_none)
        rc_fix, d_fix, _, _ = self._attempt("Steal bolted kettle", [{"act": "steal", "object": "soup kettle"}], confirm=False)
        self.assertEqual(rc_fix, 2, d_fix)

        # 2) Owned object (Wanjiru's credit slate) cannot be peacefully taken without permission
        rc_own, d_own, _, _ = self._attempt("Take Wanjiru's slate", [{"act": "take", "object": "credit slate"}], confirm=False)
        self.assertEqual(rc_own, 2, d_own)
        self.assertIn("steal", d_own["reason"].lower())

        # 3) Stealing Wanjiru's credit slate right in front of awake Wanjiru & Tunde -> caught, trust drops, witness trace posted!
        rc_s, d_s, rc_sc, d_sc = self._attempt("Snatch the credit slate", [{"act": "steal", "object": "credit slate"}])
        self.assertEqual(rc_s, 0, d_s)
        self.assertEqual(rc_sc, 0, d_sc)
        out = d_sc["data"]["result"]["acts"][0]
        self.assertFalse(out["stolen"], out)
        self.assertTrue(out["caught"], out)
        self.assertTrue(len(out["noticed_by"]) >= 2, out)  # Wanjiru + Tunde
        with Engine(self.save) as eng:
            w_rel = eng.conn.execute(
                "SELECT trust FROM relationships WHERE person_id='wanjiru-lindqvist' AND target_id='kash'"
            ).fetchone()
            t_rel = eng.conn.execute(
                "SELECT trust FROM relationships WHERE person_id='tunde-bhatt' AND target_id='kash'"
            ).fetchone()
            self.assertEqual(int(w_rel["trust"]), -15)
            self.assertEqual(int(t_rel["trust"]), -5)
        look_traces = [tr["text"] for tr in _cli(self.save, "look")[1]["data"].get("traces", [])]
        self.assertTrue(any("credit slate" in t.lower() for t in look_traces), look_traces)

        # 4) Hidden situation object (pressure-reading recording) cannot be stolen before learning it exists!
        self.assertEqual(_cli(self.save, "move", "old-company-decks-3")[0], 0)
        rc_hid, d_hid, _, _ = self._attempt(
            "Steal hidden recording",
            [{"act": "steal", "object": "pressure-reading-recording"}],
            confirm=False,
        )
        self.assertEqual(rc_hid, 2, d_hid)

        # 5) Stealing Jorgen's bunk ledger at 06:50 while Deck 3 residents are sleeping -> succeeds unnoticed!
        rc_sl, d_sl, rc_slc, d_slc = self._attempt("Slip away with bunk ledger", [{"act": "steal", "object": "bunk ledger"}])
        self.assertEqual(rc_sl, 0, d_sl)
        self.assertEqual(rc_slc, 0, d_slc)
        out2 = d_slc["data"]["result"]["acts"][0]
        self.assertTrue(out2["stolen"], out2)
        self.assertFalse(out2["caught"], out2)
        self.assertEqual(out2["noticed_by"], [], out2)
        with Engine(self.save) as eng:
            st = get_attribute(eng.conn, "object:bunk-ledger", "state")
            self.assertEqual(st["holder_id"], "kash")
            self.assertEqual(st["owner_id"], "jorgen-maki")
        self.assertTrue(_cli(self.save, "check", storyteller=True)[1]["data"]["ok"])

    def test_transition_handler_and_appointment_promise_queue_invariants(self) -> None:
        """Twelfth additions Part 3: transition handler cleans claims and check detects every violation."""
        from methuselah.improvise import (
            release_appointments_and_promises_for_person,
            verify_appointments_promises_and_queue,
        )

        # 1) Create an appointment with Tunde + a separate ordinary promise to Wanjiru.
        rc, d, rc2, d2 = self._attempt(
            "Meet Tunde at Berth 14",
            [{"act": "ask", "who": "tunde", "request": "review plans", "meet_place": "berth-14", "meet_in": "1h"}],
        )
        self.assertEqual(rc, 0, d)
        self.assertEqual(rc2, 0, d2)
        prom_id = d2["data"]["result"]["acts"][0]["appointment_id"]

        rc_p, d_p = _cli(self.save, "promise", "add", "--to", "wanjiru-lindqvist", "--text", "bring back tea")
        self.assertEqual(rc_p, 0, d_p)
        self.assertEqual(_cli(self.save, "confirm", d_p["data"]["proposal_id"], "--by-player", "Yes")[0], 0)

        # Transition `boarded` on Tunde: cancels station appointment & marks missed, keeps Wanjiru's promise open!
        with Engine(self.save) as eng:
            with eng._write_tx():
                res_b = release_appointments_and_promises_for_person(
                    eng.conn,
                    eng.log,
                    person_id="tunde-bhatt",
                    transition="boarded",
                    sim_time=eng._current_time(),
                )
            self.assertEqual(len(res_b["cancelled_due_events"]), 2)
            self.assertIn(prom_id, res_b["closed_promises"])
            self.assertEqual(verify_appointments_promises_and_queue(eng.conn), [])
            open_proms = eng.conn.execute("SELECT id FROM promises WHERE status = 'open'").fetchall()
            self.assertEqual(len(open_proms), 1)  # Wanjiru's non-appointment promise stays open

        # Transition `died` on Kash: closes remaining open promises too!
        with Engine(self.save) as eng:
            with eng._write_tx():
                res_d = release_appointments_and_promises_for_person(
                    eng.conn,
                    eng.log,
                    person_id="kash",
                    transition="died",
                    sim_time=eng._current_time(),
                )
            self.assertEqual(len(res_d["closed_promises"]), 1)
            self.assertEqual(verify_appointments_promises_and_queue(eng.conn), [])

        # 2) Verify `became_player` cancels pending NPC appointment where that person was the guest.
        save2 = self.scratch / "became-player.db"
        self.assertEqual(_cli(save2, "new", "--seed", "1", "--clock", "test", "--content", str(CONTENT_DIR))[0], 0)
        rc_a, d_a = _cli(
            save2,
            "attempt",
            "--text",
            "Meet Tunde",
            "--acts",
            json.dumps([{"act": "ask", "who": "tunde", "request": "plans", "meet_place": "berth-14", "meet_in": "1h"}]),
        )
        self.assertEqual(_cli(save2, "confirm", d_a["data"]["proposal_id"], "--by-player", "Yes")[0], 0)
        with Engine(save2) as eng:
            # First simulate Tunde becoming player WITHOUT cancelling -> verifier MUST catch it!
            eng.conn.execute("UPDATE people SET is_player = 1 WHERE id = 'tunde-bhatt'")
            errs = verify_appointments_promises_and_queue(eng.conn)
            self.assertTrue(any("summon current player" in e for e in errs), errs)
            # Now run handler -> clean!
            eng.conn.execute("UPDATE people SET is_player = 0 WHERE id = 'tunde-bhatt'")
            with eng._write_tx():
                release_appointments_and_promises_for_person(
                    eng.conn,
                    eng.log,
                    person_id="tunde-bhatt",
                    transition="became_player",
                    sim_time=eng._current_time(),
                )
            self.assertEqual(verify_appointments_promises_and_queue(eng.conn), [])

        # 3) Verify invariants catch dead person with open promise, overdue pending event, and past-window appointment.
        save3 = self.scratch / "invariants.db"
        self.assertEqual(_cli(save3, "new", "--seed", "1", "--clock", "test", "--content", str(CONTENT_DIR))[0], 0)
        rc_a3, d_a3 = _cli(
            save3,
            "attempt",
            "--text",
            "Meet Tunde",
            "--acts",
            json.dumps([{"act": "ask", "who": "tunde", "request": "plans", "meet_place": "berth-14", "meet_in": "1h"}]),
        )
        self.assertEqual(_cli(save3, "confirm", d_a3["data"]["proposal_id"], "--by-player", "Yes")[0], 0)
        with Engine(save3) as eng:
            # Mark Tunde dead directly in derived table without running transition handler
            eng.conn.execute("UPDATE people SET status = 'dead' WHERE id = 'tunde-bhatt'")
            errs = verify_appointments_promises_and_queue(eng.conn)
            self.assertTrue(any("Open promise" in e and "dead" in e for e in errs), errs)
            self.assertTrue(any("Pending personal due event" in e and "dead" in e for e in errs), errs)

            # Advance state_meta current_time past the meeting end without firing due events
            eng.conn.execute("UPDATE people SET status = 'alive' WHERE id = 'tunde-bhatt'")
            eng.conn.execute("UPDATE state_meta SET value = '2260-08-14T10:00:00Z' WHERE key = 'current_time'")
            errs2 = verify_appointments_promises_and_queue(eng.conn)
            self.assertTrue(any("past its end time" in e for e in errs2), errs2)
            self.assertTrue(any("Overdue pending due event" in e for e in errs2), errs2)


if __name__ == "__main__":
    unittest.main()
