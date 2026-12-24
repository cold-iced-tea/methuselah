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

        # Two trust deltas totaling +12 (> 10 cap) or repeating same reason refused
        rc, d, _, _ = self._attempt(
            "Over-flatter Wanjiru",
            [
                {"act": "change_trust", "who": "Wanjiru Lindqvist", "delta": 6, "reason": "helped wipe counter"},
                {"act": "change_trust", "who": "Wanjiru Lindqvist", "delta": 6, "reason": "helped wipe counter"},
            ],
            confirm=False,
        )
        self.assertEqual(rc, 2, d)

        # Two negative trust deltas totaling -12 (> 10 cap) refused
        rc, d, _, _ = self._attempt(
            "Double insult",
            [
                {"act": "change_trust", "who": "Wanjiru Lindqvist", "delta": -6, "reason": "snapped at her"},
                {"act": "change_trust", "who": "Wanjiru Lindqvist", "delta": -6, "reason": "slammed cup down"},
            ],
            confirm=False,
        )
        self.assertEqual(rc, 2, d)

        # Walk to berth-14 so patient-margin is berthed here:
        # Before discovering the cargo-seal leak, repair/damage on seal_leak_kpa_hr is refused!
        self.assertEqual(_cli(self.save, "move", "Docks Concourse")[0], 0)
        self.assertEqual(_cli(self.save, "move", "Berth 14")[0], 0)
        rc, d, _, _ = self._attempt(
            "Over-repair undiscovered leak",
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

        # Ordinary physical bounds enforced sequentially on an existing visible object without leaking numbers
        self.assertEqual(_cli(self.save, "move", "Docks Concourse")[0], 0)
        self.assertEqual(_cli(self.save, "move", "Wanjiru's Counter")[0], 0)
        rc, d, _, _ = self._attempt(
            "Smash broth crates below zero",
            [
                {"act": "damage", "target": "broth crates", "key": "integrity", "amount": 60},
                {"act": "damage", "target": "broth crates", "key": "integrity", "amount": 60},
            ],
            confirm=False,
        )
        self.assertEqual(rc, 2, d)
        self.assertNotIn("100", d["reason"])
        self.assertNotIn("-20", d["reason"])

        # Valid damage on existing local object costs 15m and returns qualitative status (no hidden raw number)
        rc, d, rc2, d2 = self._attempt(
            "Crack a broth crate",
            [{"act": "damage", "target": "broth crates", "key": "integrity", "amount": 25}],
        )
        self.assertEqual(rc, 0, d)
        self.assertEqual(d["data"]["cost"]["minutes"], 15)
        self.assertEqual(rc2, 0, d2)
        self.assertEqual(d2["data"]["result"]["acts"][0]["status"], "damaged")
        self.assertNotIn("value", d2["data"]["result"]["acts"][0])
        with Engine(self.save) as eng:
            self.assertAlmostEqual(get_attribute(eng.conn, "object:broth-crates", "integrity"), 75.0, places=5)

        # Damaging Patient Margin remotely from another place is refused!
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

    def test_finding_05_fault_discovery_parity_no_hidden_numbers_and_paid_repair_path(self) -> None:
        """Sixth review Finding 5 variants: identical pre-discovery refusal, no numeric leaks, real paid repair."""
        # 1) Sealed save: before discovery, repair & damage give byte-for-byte identical refusals
        #    whether a fault exists (patient-margin) or does not (iron-lantern), for any amount!
        sealed = self.scratch / "sealed-f5.db"
        self.assertEqual(
            _cli(sealed, "new", "--seed", "1", "--clock", "test", "--content", str(CONTENT_DIR), "--sealed")[0],
            0,
        )
        self.assertEqual(_cli(sealed, "move", "Docks Concourse")[0], 0)
        self.assertEqual(_cli(sealed, "move", "Berth 14")[0], 0)

        pm_rep_small = _cli(
            sealed, "attempt", "--text", "fix", "--acts",
            json.dumps([{"act": "repair", "target": "patient-margin", "key": "seal_leak_kpa_hr", "amount": 0.05}]),
        )
        pm_rep_huge = _cli(
            sealed, "attempt", "--text", "fix", "--acts",
            json.dumps([{"act": "repair", "target": "patient-margin", "key": "seal_leak_kpa_hr", "amount": 99.0}]),
        )
        pm_dmg = _cli(
            sealed, "attempt", "--text", "pry", "--acts",
            json.dumps([{"act": "damage", "target": "patient-margin", "key": "seal_leak_kpa_hr", "amount": 0.5}]),
        )
        # Hidden seal object must also match nonexistent object refusal before discovery!
        seal_obj_ref = _cli(
            sealed, "attempt", "--text", "fix", "--acts",
            json.dumps([{"act": "repair", "target": "cargo-door-seal", "key": "integrity", "amount": 10}]),
        )
        fake_obj_ref = _cli(
            sealed, "attempt", "--text", "fix", "--acts",
            json.dumps([{"act": "repair", "target": "imaginary-valve", "key": "integrity", "amount": 10}]),
        )

        # Move to North Berths where iron-lantern has NO cargo-seal fault
        self.assertEqual(_cli(sealed, "move", "Docks Concourse")[0], 0)
        self.assertEqual(_cli(sealed, "move", "North Berths")[0], 0)
        il_rep = _cli(
            sealed, "attempt", "--text", "fix", "--acts",
            json.dumps([{"act": "repair", "target": "iron-lantern", "key": "seal_leak_kpa_hr", "amount": 0.05}]),
        )
        il_dmg = _cli(
            sealed, "attempt", "--text", "pry", "--acts",
            json.dumps([{"act": "damage", "target": "iron-lantern", "key": "seal_leak_kpa_hr", "amount": 0.5}]),
        )

        for res in (pm_rep_small, pm_rep_huge, pm_dmg, il_rep, il_dmg):
            self.assertEqual(res[0], 2, res)
            self.assertEqual(res[1]["reason"], il_rep[1]["reason"], (res, il_rep))
            self.assertNotIn("0.2", json.dumps(res[1]))
            self.assertNotIn("1900", json.dumps(res[1]))
        self.assertEqual(seal_obj_ref[0], 2)
        self.assertEqual(fake_obj_ref[0], 2)
        self.assertIn("No such object is here", seal_obj_ref[1]["reason"])
        self.assertIn("No such object is here", fake_obj_ref[1]["reason"])

        # 2) Recast seed 11: iron-lantern has the recast leak, patient-margin has NONE -> still identical before discovery!
        recast = self.scratch / "recast-f5.db"
        self.assertEqual(
            _cli(recast, "new", "--seed", "11", "--clock", "test", "--content", str(CONTENT_DIR), "--recast", "--sealed")[0],
            0,
        )
        self.assertEqual(_cli(recast, "move", "Docks Concourse")[0], 0)
        self.assertEqual(_cli(recast, "move", "Berth 14")[0], 0)
        rc_pm = _cli(
            recast, "attempt", "--text", "fix", "--acts",
            json.dumps([{"act": "repair", "target": "patient-margin", "key": "seal_leak_kpa_hr", "amount": 0.1}]),
        )
        self.assertEqual(_cli(recast, "move", "Docks Concourse")[0], 0)
        self.assertEqual(_cli(recast, "move", "North Berths")[0], 0)
        rc_il = _cli(
            recast, "attempt", "--text", "fix", "--acts",
            json.dumps([{"act": "repair", "target": "iron-lantern", "key": "seal_leak_kpa_hr", "amount": 0.1}]),
        )
        self.assertEqual(rc_pm[0], 2)
        self.assertEqual(rc_il[0], 2)
        self.assertEqual(rc_pm[1]["reason"], rc_il[1]["reason"])

        # 3) Discover the leak via Wanjiru lead -> Dov (WITHOUT learning quote yet):
        #    repair is refused WITHOUT leaking 1,900; cargo-door-seal is also refused; damage works (15m, no number)!
        self.assertEqual(_cli(self.save, "talk", "wanjiru-lindqvist", "--topic", "dov")[0], 0)
        self.assertEqual(_cli(self.save, "move", "old-company-decks-3")[0], 0)
        self.assertEqual(_cli(self.save, "wait", "70m", "--through")[0], 0)  # 08:10, Dov awake
        rc_tf, d_tf = _cli(self.save, "act", "talk-former-hand")
        self.assertEqual(rc_tf, 0, d_tf)
        self.assertEqual(_cli(self.save, "confirm", d_tf["data"]["proposal_id"], "--by-player", "Yes")[0], 0)
        self.assertEqual(_cli(self.save, "move", "Wanjiru's Counter")[0], 0)
        self.assertEqual(_cli(self.save, "move", "Docks Concourse")[0], 0)
        self.assertEqual(_cli(self.save, "move", "Berth 14")[0], 0)

        rc_noq, d_noq, _, _ = self._attempt(
            "Fix seal without yard quote",
            [{"act": "repair", "target": "patient-margin", "key": "seal_leak_kpa_hr", "amount": 0.2}],
            confirm=False,
        )
        self.assertEqual(rc_noq, 2, d_noq)
        self.assertNotIn("1900", json.dumps(d_noq))
        self.assertNotIn("1,900", json.dumps(d_noq))
        self.assertNotIn("0.2", json.dumps(d_noq))

        # Targeting cargo-door-seal directly also redirects to the same paid-repair gate!
        rc_sobj, d_sobj, _, _ = self._attempt(
            "Fix cargo-door-seal shortcut",
            [{"act": "repair", "target": "cargo-door-seal", "key": "integrity", "amount": 10}],
            confirm=False,
        )
        self.assertEqual(rc_sobj, 2, d_sobj)
        self.assertNotIn("1900", json.dumps(d_sobj))

        # Damaging discovered fault takes 15m and NEVER reveals the raw numeric value!
        rc_dm, d_dm, rc_dmc, d_dmc = self._attempt(
            "Loosen discovered seal",
            [{"act": "damage", "target": "patient-margin", "key": "seal_leak_kpa_hr", "amount": 0.3}],
        )
        self.assertEqual(rc_dm, 0, d_dm)
        self.assertEqual(d_dm["data"]["cost"]["minutes"], 15)
        self.assertEqual(rc_dmc, 0, d_dmc)
        self.assertNotIn("value", d_dmc["data"]["result"]["acts"][0])
        self.assertNotIn("0.5", json.dumps(d_dmc))
        self.assertEqual(d_dmc["data"]["result"]["acts"][0]["status"], "damaged")

        # 4) Learn Petra's quote at Repair Yard -> without 1,900 scrip, still refused for insufficient funds!
        self.assertEqual(_cli(self.save, "move", "Repair Yard")[0], 0)
        self.assertEqual(_cli(self.save, "talk", "petra-solis", "--topic", "quote repair seal")[0], 0)
        self.assertEqual(_cli(self.save, "move", "Berth 14")[0], 0)
        rc_poor, d_poor, _, _ = self._attempt(
            "Repair seal with only 212 scrip",
            [{"act": "repair", "target": "patient-margin", "key": "seal_leak_kpa_hr", "amount": 0.5}],
            confirm=False,
        )
        self.assertEqual(rc_poor, 2, d_poor)
        self.assertIn("insufficient funds", d_poor["reason"].lower())

        # 5) Fund player with 1,900 scrip cleanly via ledger opening credit (test setup) and run real paid repair:
        #    must quote 1900 scrip + 2880m (2d), pay Petra 1900, set seal_repaired=True & leak=0.0, never show raw number!
        with Engine(self.save) as eng:
            from methuselah.operations import transfer_money
            with eng._write_tx():
                transfer_money(
                    eng.conn, eng.log,
                    sim_time=eng._current_time(),
                    from_account="system:opening-equity",
                    to_account="kash",
                    amount=2000,
                    description="Test grant for paid repair verification",
                    entry_type="grant",
                    actor_id="system",
                )
            petra_before = account_balance(eng.conn, "petra-solis")
            kash_before = account_balance(eng.conn, "kash")

        rc_ok, d_ok, rc_okc, d_okc = self._attempt(
            "Commission full replacement cargo seal from Petra",
            [{"act": "repair", "target": "patient-margin", "key": "seal_leak_kpa_hr", "amount": 0.5}],
        )
        self.assertEqual(rc_ok, 0, d_ok)
        self.assertEqual(d_ok["data"]["cost"]["money"], 1900)
        self.assertEqual(d_ok["data"]["cost"]["minutes"], 2880)
        self.assertEqual(rc_okc, 0, d_okc)
        act_res = d_okc["data"]["result"]["acts"][0]
        self.assertEqual(act_res["status"], "repaired")
        self.assertEqual(act_res["paid"], 1900)
        self.assertEqual(act_res["minutes"], 2880)
        self.assertNotIn("value", act_res)

        with Engine(self.save) as eng:
            led_rep = eng.ledger(storyteller=True)
            kash_liv = sum(-ln["delta"] for e in led_rep["entries"] if e["type"] == "living_costs" for ln in e["lines"] if ln["account"] == "kash" and ln["delta"] < 0)
            petra_rev = sum(ln["delta"] for e in led_rep["entries"] if e["type"] == "employer_revenue" for ln in e["lines"] if ln["account"] == "petra-solis" and ln["delta"] > 0)
            self.assertEqual(account_balance(eng.conn, "petra-solis"), petra_before + 1900 + petra_rev)
            self.assertEqual(account_balance(eng.conn, "kash"), kash_before - 1900 - kash_liv)
            self.assertIs(get_attribute(eng.conn, "patient-margin", "seal_repaired"), True)
            self.assertAlmostEqual(get_attribute(eng.conn, "patient-margin", "seal_leak_kpa_hr"), 0.0, places=5)

        # Already repaired -> second repair refused cleanly
        rc_again, d_again, _, _ = self._attempt(
            "Repair already-fixed seal",
            [{"act": "repair", "target": "patient-margin", "key": "seal_leak_kpa_hr", "amount": 0.1}],
            confirm=False,
        )
        self.assertEqual(rc_again, 2, d_again)

        # 6) Ordinary repair bare-handed without tools/yard is refused; with spare-gasket succeeds (15m)
        save_obj = self.scratch / "obj-repair.db"
        self.assertEqual(_cli(save_obj, "new", "--seed", "1", "--clock", "test", "--content", str(CONTENT_DIR))[0], 0)
        rc_d1, d_d1 = _cli(
            save_obj, "attempt", "--text", "damage crate", "--acts",
            json.dumps([{"act": "damage", "target": "broth crates", "key": "integrity", "amount": 20}]),
        )
        self.assertEqual(_cli(save_obj, "confirm", d_d1["data"]["proposal_id"], "--by-player", "Yes")[0], 0)
        rc_bare, d_bare = _cli(
            save_obj, "attempt", "--text", "bare-handed fix", "--acts",
            json.dumps([{"act": "repair", "target": "broth crates", "key": "integrity", "amount": 10}]),
        )
        self.assertEqual(rc_bare, 2, d_bare)

        # 7) Remote asteroid objects (kestrel-4-rig) cannot be touched from Claims Exchange
        self.assertEqual(_cli(save_obj, "wait", "60m", "--through")[0], 0)  # Claims Exchange opens 08:00
        self.assertEqual(_cli(save_obj, "move", "Docks Concourse")[0], 0)
        self.assertEqual(_cli(save_obj, "move", "Claims Exchange")[0], 0)
        rc_rig, d_rig = _cli(
            save_obj, "attempt", "--text", "sabotage rig", "--acts",
            json.dumps([{"act": "damage", "target": "kestrel-4-rig", "key": "integrity", "amount": 10}]),
        )
        self.assertEqual(rc_rig, 2, d_rig)

        # Picking up spare-gasket from Repair Yard allows repairing the damaged broth crates (15m, qualitative status)
        self.assertEqual(_cli(save_obj, "move", "Docks Concourse")[0], 0)
        self.assertEqual(_cli(save_obj, "move", "Repair Yard")[0], 0)
        rc_tk, d_tk = _cli(
            save_obj, "attempt", "--text", "grab spare gasket", "--acts",
            json.dumps([{"act": "take", "object": "spare gasket"}]),
        )
        self.assertEqual(rc_tk, 0, d_tk)
        self.assertEqual(_cli(save_obj, "confirm", d_tk["data"]["proposal_id"], "--by-player", "Yes")[0], 0)
        self.assertEqual(_cli(save_obj, "move", "Docks Concourse")[0], 0)
        self.assertEqual(_cli(save_obj, "move", "Wanjiru's Counter")[0], 0)
        rc_fix, d_fix = _cli(
            save_obj, "attempt", "--text", "patch crate with gasket", "--acts",
            json.dumps([{"act": "repair", "target": "broth crates", "key": "integrity", "amount": 10}]),
        )
        self.assertEqual(rc_fix, 0, d_fix)
        self.assertEqual(d_fix["data"]["cost"]["minutes"], 15)
        rc_fixc, d_fixc = _cli(save_obj, "confirm", d_fix["data"]["proposal_id"], "--by-player", "Yes")
        self.assertEqual(rc_fixc, 0, d_fixc)
        self.assertEqual(d_fixc["data"]["result"]["acts"][0]["status"], "repaired")
        self.assertNotIn("value", d_fixc["data"]["result"]["acts"][0])

        # Rebuild + check on paid-repair save passes completely!
        self.assertEqual(_cli(self.save, "rebuild")[0], 0)
        self.assertTrue(_cli(self.save, "check", storyteller=True)[1]["data"]["ok"])

    def test_finding_07_change_trust_time_reason_diminishing_daily_cap_and_hostility(self) -> None:
        """Sixth review Finding 7 variants: time, reason, diminishing 6->3->1, daily cap 10, storyteller parity, hostility."""
        # 1) Missing or trivial reason refused — even with --storyteller!
        for bad_act in (
            {"act": "change_trust", "who": "wanjiru-lindqvist", "delta": 5},
            {"act": "change_trust", "who": "wanjiru-lindqvist", "delta": 5, "reason": "ok"},
        ):
            rc_b, d_b = _cli(
                self.save, "attempt", "--text", "grant trust", "--acts", json.dumps([bad_act]), storyteller=True
            )
            self.assertEqual(rc_b, 2, (bad_act, d_b))

        # 2) Three distinct positive trust attempts on Day 1: 6 -> 3 -> 1 (+30m each = 90m, total +10), 4th refused!
        reasons = [
            "helped stack broth crates before rush",
            "carried clean kettles from the back",
            "watched the counter while she checked stock",
        ]
        expected_deltas = [6, 3, 1]
        for reason, exp_delta in zip(reasons, expected_deltas):
            rc, d, rc2, d2 = self._attempt(
                reason,
                [{"act": "change_trust", "who": "wanjiru-lindqvist", "delta": 10, "reason": reason}],
            )
            self.assertEqual(rc, 0, d)
            self.assertEqual(d["data"]["cost"]["minutes"], 30)
            self.assertEqual(rc2, 0, d2)
            out = d2["data"]["result"]["acts"][0]
            self.assertEqual(out["delta"], exp_delta, out)
            self.assertEqual(out["minutes"], 30, out)

        with Engine(self.save) as eng:
            rel = eng.conn.execute(
                "SELECT trust FROM relationships WHERE person_id='wanjiru-lindqvist' AND target_id='kash'"
            ).fetchone()
            self.assertEqual(int(rel["trust"]), 10)
            self.assertEqual(eng._current_time(), "2260-08-14T08:20:00Z")

        # 4th attempt on same day refused!
        rc4, d4, _, _ = self._attempt(
            "extra praise",
            [{"act": "change_trust", "who": "wanjiru-lindqvist", "delta": 1, "reason": "praised her cooking"}],
            confirm=False,
        )
        self.assertEqual(rc4, 2, d4)

        # 3) Duplicate reason on same day refused for another NPC (Tunde)!
        save2 = self.scratch / "trust-variants.db"
        self.assertEqual(_cli(save2, "new", "--seed", "1", "--clock", "test", "--content", str(CONTENT_DIR))[0], 0)
        rc_a, d_a = _cli(
            save2, "attempt", "--text", "chat 1", "--acts",
            json.dumps([{"act": "change_trust", "who": "tunde-bhatt", "delta": 6, "reason": "shared hot tea"}]),
        )
        self.assertEqual(rc_a, 0, d_a)
        self.assertEqual(_cli(save2, "confirm", d_a["data"]["proposal_id"], "--by-player", "Yes")[0], 0)
        rc_dup, d_dup = _cli(
            save2, "attempt", "--text", "chat 2", "--acts",
            json.dumps([{"act": "change_trust", "who": "tunde-bhatt", "delta": 3, "reason": "  Shared  Hot Tea "}]),
        )
        self.assertEqual(rc_dup, 2, d_dup)

        # 4) Pre-queued proposals cannot bypass diminishing cap or daily limit!
        p1 = _cli(
            save2, "attempt", "--text", "p1", "--acts",
            json.dumps([{"act": "change_trust", "who": "wanjiru-lindqvist", "delta": 10, "reason": "reason alpha"}]),
        )[1]["data"]["proposal_id"]
        p2 = _cli(
            save2, "attempt", "--text", "p2", "--acts",
            json.dumps([{"act": "change_trust", "who": "wanjiru-lindqvist", "delta": 10, "reason": "reason beta"}]),
        )[1]["data"]["proposal_id"]
        p3 = _cli(
            save2, "attempt", "--text", "p3", "--acts",
            json.dumps([{"act": "change_trust", "who": "wanjiru-lindqvist", "delta": 10, "reason": "reason gamma"}]),
        )[1]["data"]["proposal_id"]
        p4 = _cli(
            save2, "attempt", "--text", "p4", "--acts",
            json.dumps([{"act": "change_trust", "who": "wanjiru-lindqvist", "delta": 10, "reason": "reason delta"}]),
        )[1]["data"]["proposal_id"]
        c1 = _cli(save2, "confirm", p1, "--by-player", "Yes")
        c2 = _cli(save2, "confirm", p2, "--by-player", "Yes")
        c3 = _cli(save2, "confirm", p3, "--by-player", "Yes")
        c4 = _cli(save2, "confirm", p4, "--by-player", "Yes")
        self.assertEqual(c1[0], 0, c1)
        self.assertEqual(c1[1]["data"]["result"]["acts"][0]["delta"], 6)
        self.assertEqual(c2[0], 0, c2)
        self.assertEqual(c2[1]["data"]["result"]["acts"][0]["delta"], 3)
        self.assertEqual(c3[0], 0, c3)
        self.assertEqual(c3[1]["data"]["result"]["acts"][0]["delta"], 1)
        self.assertEqual(c4[0], 2, c4)  # 4th pre-queued proposal refused at confirm!

        # 5) Next calendar day resets the daily limit cleanly!
        self.assertEqual(_cli(self.save, "wait", "24h", "--through")[0], 0)
        rc_d2, d_d2, rc_d2c, d_d2c = self._attempt(
            "Next day help",
            [{"act": "change_trust", "who": "wanjiru-lindqvist", "delta": 10, "reason": "helped open the shutter"}],
        )
        self.assertEqual(rc_d2, 0, d_d2)
        self.assertEqual(rc_d2c, 0, d_d2c)
        self.assertEqual(d_d2c["data"]["result"]["acts"][0]["delta"], 6)

        # 6) Hostile NPC (trust <= -15) refuses words-only positive trust, accepts with tangible pay/give!
        save3 = self.scratch / "trust-hostile.db"
        self.assertEqual(_cli(save3, "new", "--seed", "1", "--clock", "test", "--content", str(CONTENT_DIR))[0], 0)
        # Steal Wanjiru's credit slate -> caught -> Wanjiru trust = -15
        rc_st, d_st = _cli(
            save3, "attempt", "--text", "snatch", "--acts", json.dumps([{"act": "steal", "object": "credit slate"}])
        )
        self.assertEqual(d_st["data"]["cost"]["minutes"], 5)  # audit: steal costs 5m!
        self.assertEqual(_cli(save3, "confirm", d_st["data"]["proposal_id"], "--by-player", "Yes")[0], 0)

        rc_words, d_words = _cli(
            save3, "attempt", "--text", "apologize", "--acts",
            json.dumps([{"act": "change_trust", "who": "wanjiru-lindqvist", "delta": 4, "reason": "apologized"}]),
        )
        self.assertEqual(rc_words, 2, d_words)

        rc_amends, d_amends = _cli(
            save3, "attempt", "--text", "pay amends", "--acts",
            json.dumps([
                {"act": "pay", "to": "wanjiru-lindqvist", "amount": 10, "for": "amends for grabbing slate"},
                {"act": "change_trust", "who": "wanjiru-lindqvist", "delta": 4, "reason": "paid amends for grabbing slate"},
            ]),
        )
        self.assertEqual(rc_amends, 0, d_amends)
        self.assertEqual(_cli(save3, "confirm", d_amends["data"]["proposal_id"], "--by-player", "Yes")[0], 0)

        # 7) Audit: `ask` with `to` costs 5m, refuses low trust (<15), and refuses pulling Wanjiru off her post!
        rc_low, d_low = _cli(
            save3, "attempt", "--text", "lure tunde", "--acts",
            json.dumps([{"act": "ask", "who": "tunde-bhatt", "request": "step outside", "to": "Docks Concourse"}]),
        )
        self.assertEqual(rc_low, 0, d_low)
        self.assertEqual(d_low["data"]["cost"]["minutes"], 5)
        rc_lowc, d_lowc = _cli(save3, "confirm", d_low["data"]["proposal_id"], "--by-player", "Yes")
        self.assertEqual(rc_lowc, 0, d_lowc)
        self.assertFalse(d_lowc["data"]["result"]["acts"][0]["accepted"])

        # Even with trust >= 15 (self.save now has Wanjiru trust = 16), Wanjiru will not abandon her counter post!
        rc_post, d_post, rc_postc, d_postc = self._attempt(
            "Ask Wanjiru to leave her counter",
            [{"act": "ask", "who": "wanjiru-lindqvist", "request": "walk to concourse", "to": "Docks Concourse"}],
        )
        self.assertEqual(rc_post, 0, d_post)
        self.assertEqual(d_post["data"]["cost"]["minutes"], 5)
        self.assertEqual(rc_postc, 0, d_postc)
        self.assertFalse(d_postc["data"]["result"]["acts"][0]["accepted"])
        self.assertIn("post", d_postc["data"]["result"]["acts"][0]["response"].lower())

        # 8) Interrupted change_trust (NPC leaves during the 30m conversation) grants 0 trust!
        save4 = self.scratch / "trust-npc-leaves.db"
        self.assertEqual(_cli(save4, "new", "--seed", "1", "--clock", "test", "--content", str(CONTENT_DIR))[0], 0)
        # Tunde is at wanjiru-counter until 07:45; wait to 07:30 so a 30m chat (to 08:00) runs past his departure!
        self.assertEqual(_cli(save4, "wait", "40m", "--through")[0], 0)
        rc_lv, d_lv = _cli(
            save4, "attempt", "--text", "long chat", "--acts",
            json.dumps([{"act": "change_trust", "who": "tunde-bhatt", "delta": 6, "reason": "talked about cargo rigging"}]),
        )
        self.assertEqual(rc_lv, 0, d_lv)
        rc_lvc, d_lvc = _cli(save4, "confirm", d_lv["data"]["proposal_id"], "--by-player", "Yes")
        self.assertEqual(rc_lvc, 0, d_lvc)
        lv_out = d_lvc["data"]["result"]["acts"][0]
        self.assertEqual(lv_out["delta"], 0, lv_out)
        self.assertTrue(lv_out.get("stopped"), lv_out)
        with Engine(save4) as eng:
            rel_t = eng.conn.execute(
                "SELECT trust FROM relationships WHERE person_id='tunde-bhatt' AND target_id='kash'"
            ).fetchone()
            self.assertEqual(int(rel_t["trust"]) if rel_t else 0, 0)

        # Rebuild + check clean on all saves!
        for sv in (self.save, save2, save3, save4):
            self.assertEqual(_cli(sv, "rebuild")[0], 0)
            self.assertTrue(_cli(sv, "check", storyteller=True)[1]["data"]["ok"])


if __name__ == "__main__":
    unittest.main()
