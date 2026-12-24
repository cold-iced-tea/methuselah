"""Unit tests for commitment protection (shifts, deliveries, drills, apprenticeships, life threads, passages)."""

from __future__ import annotations

import json
import sqlite3
import unittest
from pathlib import Path
from typing import Any

from methuselah.clock import seconds_between
from methuselah.engine import Engine
from methuselah.time_flow import commitments_at_risk
from tests.scratch import cleanup_scratch, make_test_scratch
from tools.play import PlaySession
from tools.runtime.models import ModelResponse


def _fake_resp(payload: dict[str, Any]) -> ModelResponse:
    return ModelResponse(
        text=json.dumps(payload, ensure_ascii=False),
        duration_seconds=0.02,
        wall_seconds=0.04,
        input_tokens=300,
        output_tokens=40,
        thinking_tokens=10,
        cache_read_tokens=0,
        total_tokens=350,
        raw_meta={"model": "fake"},
    )


class ScriptedModel:
    def __init__(self, script: list[dict[str, Any]]) -> None:
        self.script = list(script)
        self.prompts: list[str] = []

    def __call__(self, prompt: str, model: str) -> ModelResponse:
        self.prompts.append(prompt)
        return _fake_resp(self.script.pop(0))


class ScriptedVerifier:
    def __init__(self, default: str = "yes") -> None:
        self.default = default
        self.calls: list[dict[str, Any]] = []

    def __call__(self, proposal: dict[str, Any], player_line: str, agree_quote: str | None) -> dict[str, Any]:
        self.calls.append({"proposal": proposal, "player_line": player_line, "agree_quote": agree_quote})
        return {"verdict": self.default, "reason": f"scripted {self.default}"}


class TestCommitmentsProtection(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = make_test_scratch(self.id())
        self.save_path = self.scratch / "commitments.db"

    def tearDown(self) -> None:
        cleanup_scratch(self.scratch)

    def test_paused_shift_no_partial_pay_warns_once_then_forfeits_with_boss_reaction(self) -> None:
        """Counter-shift (partial_pay=False): talk reminds, first move warns once, confirmed leave pays 0 & drops boss trust."""
        model = ScriptedModel([
            # Turn 1: Nora talks to Wanjiru as though the shift is wrapping up -> active_shift reminder injected!
            {"commands": [["talk", "Wanjiru Lindqvist", "--act", "tell", "--topic", "wrapping up now"]], "narration": None},
            {"commands": [], "narration": "Wanjiru reminds you there are still two and a half hours left on the shift."},
            # Turn 2: Model tries move (Round 0) and even retries move --agree in Round 1 -> BOTH blocked on Turn 2!
            {"commands": [["move", "old-company-decks-3"]], "narration": None},
            {"commands": [["move", "old-company-decks-3", "--agree", "head down to Deck 3"]], "narration": None},
            {"commands": [], "narration": "Wanjiru warns you that leaving now forfeits all 38 scrip and the hot meal."},
            # Turn 3: Player explicitly chooses to leave anyway -> allowed via verifier, 0 partial pay, trust drops!
            {"commands": [["move", "old-company-decks-3", "--agree", "I know, I'll take the loss and go"]], "narration": None},
            {"commands": [], "narration": "You untie the apron and walk out; Wanjiru is displeased."},
        ])
        verifier = ScriptedVerifier(default="yes")
        sess = PlaySession(self.save_path, model_fn=model, verifier_fn=verifier)
        sess.start_new(seed=1, player_name="Nora", clock_mode="test")

        # Take counter-shift and pause at 08:20 (90m worked, 150m remaining)
        sess.bridge.run_narrator_command(["talk", "kettle", "--act", "ask", "--topic", "hello"])
        p = sess.bridge.run_narrator_command(["job", "take", "counter-shift"])["output"]["data"]["proposal_id"]
        sess.bridge.run_narrator_command(["confirm", p, "--by-player", "take shift"])
        sess.bridge.run_narrator_command(["job", "work"])  # pauses at 08:20

        conn = sqlite3.connect(str(self.save_path))
        conn.row_factory = sqlite3.Row
        trust_before = int(
            (conn.execute("SELECT trust FROM relationships WHERE person_id = 'wanjiru-lindqvist' AND target_id = 'nora'").fetchone() or {"trust": 0})["trust"]
        )
        conn.close()

        # Turn 1: talk returns active_shift and prompt includes <ACTIVE_SHIFT_REMINDER>
        r1 = sess.run_turn("Once this pot's set and we're wrapped up, I'll head down to Deck 3.")
        self.assertTrue(r1.ok)
        talk_data = r1.commands_run[0]["output"]["data"]
        self.assertIn("active_shift", talk_data)
        self.assertTrue(talk_data["active_shift"]["employer_is_speaker"])
        self.assertGreater(talk_data["active_shift"]["minutes_remaining"], 100)
        self.assertFalse(talk_data["active_shift"]["partial_pay_allowed"])
        self.assertEqual(talk_data["active_shift"]["partial_pay_if_leave_now"], 0)
        self.assertIn("<ACTIVE_SHIFT_REMINDER>", model.prompts[1])

        # Turn 2: first move (and same-turn retry) blocked ONCE so shift is never lost accidentally
        r2 = sess.run_turn("I hang up the towel and head down to Deck 3.")
        self.assertTrue(r2.ok)
        self.assertTrue(r2.commands_run[0]["blocked_by_runner"])
        self.assertTrue(r2.commands_run[1]["blocked_by_runner"])
        self.assertIn("forfeits all 38 scrip", r2.commands_run[0]["output"]["reason"])
        self.assertEqual(r2.scene_after["place"]["id"], "wanjiru-counter")
        self.assertEqual(len(r2.scene_after["active_jobs"]), 1)

        # Turn 3: player explicitly chooses to leave after warning -> move runs, 0 scrip paid, Wanjiru trust drops!
        r3 = sess.run_turn("I know, I'll take the loss and go to Deck 3 anyway.")
        self.assertTrue(r3.ok)
        self.assertFalse(r3.commands_run[0]["rejected"], r3.commands_run)
        self.assertEqual(r3.scene_after["place"]["id"], "old-company-decks-3")
        self.assertEqual(r3.scene_after["player"]["money"], 212)
        self.assertEqual(r3.scene_after["active_jobs"], [])
        left_info = r3.commands_run[0]["output"]["data"]["shift_left_early"][0]
        self.assertEqual(left_info["partial_pay"], 0)
        self.assertIn("displeased", left_info["employer_reaction"])
        self.assertEqual(len(verifier.calls), 1)

        conn = sqlite3.connect(str(self.save_path))
        conn.row_factory = sqlite3.Row
        trust_after = int(
            conn.execute("SELECT trust FROM relationships WHERE person_id = 'wanjiru-lindqvist' AND target_id = 'nora'").fetchone()["trust"]
        )
        conn.close()
        self.assertLess(trust_after, trust_before)

    def test_paused_shift_with_partial_pay_pays_hours_worked_and_records_boss_displeasure(self) -> None:
        """dock-loading-shift (partial_pay=True, 32 scrip / 4h): leaving after 2h warns once, then pays 16 scrip & lowers boss trust."""
        model = ScriptedModel([
            # Turn 1: first move blocked once mentioning 16 scrip partial pay for 2h worked
            {"commands": [["move", "wanjiru-counter"]], "narration": None},
            {"commands": [], "narration": "You still have two hours left; leaving now pays 16 of 32 scrip."},
            # Turn 2: player confirms leaving -> moves, receives 16 scrip, Chidi trust drops
            {"commands": [["move", "wanjiru-counter", "--agree", "Pay me for the two hours and I'm off"]], "narration": None},
            {"commands": [], "narration": "Chidi pays 16 scrip for the two hours worked and frowns as you walk off."},
        ])
        verifier = ScriptedVerifier(default="yes")
        sess = PlaySession(self.save_path, model_fn=model, verifier_fn=verifier)
        sess.start_new(seed=1, player_name="Nora", clock_mode="test")
        sess.bridge.run_narrator_command(["move", "docks-concourse"])
        p = sess.bridge.run_narrator_command(["job", "take", "dock-loading-shift"])["output"]["data"]["proposal_id"]
        sess.bridge.run_narrator_command(["confirm", p, "--by-player", "take loading shift"])
        # Work/attend for 2 full hours (120m of 240m)
        sess.bridge.run_narrator_command(["wait", "120m", "--through"])

        r1 = sess.run_turn("I head back to Wanjiru's Counter.")
        self.assertTrue(r1.ok)
        self.assertTrue(r1.commands_run[0]["blocked_by_runner"])
        self.assertIn("16 scrip", r1.commands_run[0]["output"]["reason"])
        self.assertEqual(r1.scene_after["place"]["id"], "docks-concourse")

        r2 = sess.run_turn("Pay me for the two hours and I'm off to the counter.")
        self.assertTrue(r2.ok)
        self.assertFalse(r2.commands_run[0]["rejected"], r2.commands_run)
        self.assertEqual(r2.scene_after["place"]["id"], "wanjiru-counter")
        self.assertEqual(r2.scene_after["player"]["money"], 212 + 16)
        left_info = r2.commands_run[0]["output"]["data"]["shift_left_early"][0]
        self.assertEqual(left_info["partial_pay"], 16)
        self.assertTrue(left_info["partial_pay_allowed"])

        # Integrity check confirms ledger & obligations balance cleanly!
        chk = sess.bridge.check_integrity()
        self.assertTrue(chk["ok"], chk)

        conn = sqlite3.connect(str(self.save_path))
        conn.row_factory = sqlite3.Row
        chidi_trust = int(
            conn.execute("SELECT trust FROM relationships WHERE person_id = 'chidi-okonkwo' AND target_id = 'nora'").fetchone()["trust"]
        )
        conn.close()
        self.assertLess(chidi_trust, 0)

    def test_waiting_past_paused_shift_end_and_delivery_deadline_warn_once(self) -> None:
        # 1. Wait past a paused shift's end warns once
        model = ScriptedModel([
            {"commands": [["wait", "4h", "--agree", "wait four hours"]], "narration": None},
            {"commands": [], "narration": "Your counter shift still has time left; waiting four hours passes its end."},
        ])
        sess = PlaySession(self.save_path, model_fn=model, verifier_fn=ScriptedVerifier(default="yes"))
        sess.start_new(seed=1, player_name="Nora", clock_mode="test")
        p = sess.bridge.run_narrator_command(["job", "take", "counter-shift"])["output"]["data"]["proposal_id"]
        sess.bridge.run_narrator_command(["confirm", p, "--by-player", "take shift"])
        sess.bridge.run_narrator_command(["job", "work"])  # pauses at 08:20 (ends 10:50)

        r_wait = sess.run_turn("I wait four hours here.")
        self.assertTrue(r_wait.ok)
        self.assertTrue(r_wait.commands_run[0]["blocked_by_runner"])
        self.assertIn("Active shift", r_wait.commands_run[0]["output"]["reason"])

        # 2. Wait past active delivery deadline (clinic-parcel due 09:00) warns once
        del_save = self.scratch / "delivery.db"
        del_model = ScriptedModel([
            {"commands": [["wait", "3h", "--agree", "wait three hours"]], "narration": None},
            {"commands": [], "narration": "Waiting three hours will miss the 09:00 parcel deadline."},
            {"commands": [["wait", "3h", "--agree", "Yes, let it expire"]], "narration": None},
            {"commands": [], "narration": "Three hours pass and the parcel deadline expires."},
        ])
        del_sess = PlaySession(del_save, model_fn=del_model, verifier_fn=ScriptedVerifier(default="yes"))
        del_sess.start_new(seed=1, player_name="Nora", clock_mode="test")
        pd = del_sess.bridge.run_narrator_command(["job", "take", "clinic-parcel"])["output"]["data"]["proposal_id"]
        del_sess.bridge.run_narrator_command(["confirm", pd, "--by-player", "take parcel"])

        rd1 = del_sess.run_turn("I wait three hours.")
        self.assertTrue(rd1.commands_run[0]["blocked_by_runner"])
        self.assertIn("Delivery", rd1.commands_run[0]["output"]["reason"])
        rd2 = del_sess.run_turn("Yes, let it expire—I'll wait three hours anyway.")
        self.assertFalse(rd2.commands_run[0]["rejected"], rd2.commands_run)

    def test_course_drill_day_and_apprenticeship_session_warn_before_silent_loss(self) -> None:
        # 1. Course drill day: enroll in eva-safety-cert (Hiring Hall, open 06:00-20:00, 4h drill -> cutoff 16:00)
        with Engine(str(self.save_path)) as eng:
            eng.new_campaign(seed=1, player_name="Nora", clock_mode="test", sealed=True)
            pid = eng._player_id()
            # Give Nora enough scrip to enroll
            from methuselah.operations import ensure_account, transfer_money
            with eng._write_tx():
                ensure_account(
                    eng.conn, eng.log, sim_time=eng._current_time(),
                    account_id="civic:grant", owner_type="civic", owner_id="civic:grant", name="Test Grant",
                )
                transfer_money(
                    eng.conn, eng.log, sim_time=eng._current_time(),
                    from_account="civic:grant", to_account=pid, amount=500,
                    description="test grant", entry_type="stipend", actor_id="system", location_id="wanjiru-counter",
                    allow_default=True,
                )
            eng.move("docks-concourse")
            eng.move("hiring-hall")
            pe = eng.propose_course_enroll("vacuum-safety-cert")
            eng.confirm(pe["proposal_id"], by_player="enroll")

            # At 06:58, waiting 10h reaches 16:58 (past 16:00 cutoff for a 4h drill before 20:00 close!)
            c_risk = eng.commitments(for_wait="10h")
            self.assertTrue(
                any(r["kind"] == "course_drill" and r["course_id"] == "vacuum-safety-cert" for r in c_risk["at_risk"]),
                c_risk,
            )

        # Runner blocks that 10h wait once
        model = ScriptedModel([
            {"commands": [["wait", "10h", "--agree", "wait ten hours"]], "narration": None},
            {"commands": [], "narration": "Waiting ten hours misses today's drill window."},
        ])
        sess = PlaySession(self.save_path, model_fn=model, verifier_fn=ScriptedVerifier(default="yes"))
        sess.open_existing()
        r_course = sess.run_turn("I wait ten hours.")
        self.assertTrue(r_course.commands_run[0]["blocked_by_runner"])
        self.assertIn("drill day", r_course.commands_run[0]["output"]["reason"])

        # 2. Active apprenticeship session: crossing midnight or master departure warns once
        appr_save = self.scratch / "appr.db"
        with Engine(str(appr_save)) as eng:
            eng.new_campaign(seed=1, player_name="Nora", clock_mode="test", sealed=True)
            pid = eng._player_id()
            # Boost trust with Wanjiru so she accepts galley-craft apprenticeship
            with eng._write_tx():
                eng.log.append(
                    sim_time=eng._current_time(),
                    event_type="relationship_updated",
                    actor_id="wanjiru-lindqvist",
                    location_id="wanjiru-counter",
                    visibility="private",
                    payload={"person_id": "wanjiru-lindqvist", "target_id": pid, "trust": 30, "delta": 30, "kind": "friend", "note": "test"},
                )
            pa = eng.propose_apprentice_ask("wanjiru-lindqvist", "galley-craft", fee=0)
            eng.confirm(pa["proposal_id"], by_player="apprentice")

            # Waiting 18h crosses midnight without running today's 3h apprenticeship session
            a_risk = eng.commitments(for_wait="18h")
            self.assertTrue(
                any(r["kind"] == "apprenticeship" and r["skill_id"] == "galley-craft" for r in a_risk["at_risk"]),
                a_risk,
            )

        model_a = ScriptedModel([
            {"commands": [["wait", "18h", "--agree", "wait eighteen hours"]], "narration": None},
            {"commands": [], "narration": "Waiting until tomorrow skips today's apprenticeship session with Wanjiru."},
        ])
        sess_a = PlaySession(appr_save, model_fn=model_a, verifier_fn=ScriptedVerifier(default="yes"))
        sess_a.open_existing()
        ra = sess_a.run_turn("I wait eighteen hours.")
        self.assertTrue(ra.commands_run[0]["blocked_by_runner"])
        self.assertIn("apprenticeship", ra.commands_run[0]["output"]["reason"])

    def test_life_thread_drift_and_window_and_ship_passage_departure_warn_once(self) -> None:
        # 1. Raised life-thread step: waiting past its drift_after_days OR its open when_active window warns once!
        with Engine(str(self.save_path)) as eng:
            eng.new_campaign(seed=1, player_name="Nora", clock_mode="test", sealed=True)
            eng.wait("90m", through=True)  # 08:20
            eng.move("docks-concourse")
            # Talk to Amara Ndiaye to raise amara-lift-parcel-swap and commit to it via a promise/proposal
            eng.talk("satchel", act="ask", topic="need any help?")
            eng.propose_request_do("amara-lift-parcel-swap")
            # Waiting 11h jumps from ~08:25 to ~19:25 -> misses her open window, which closes at 18:30!
            w_risk = eng.commitments(for_wait="11h")
            self.assertTrue(
                any(r["kind"] == "life_thread" and r["request_id"] == "amara-lift-parcel-swap" for r in w_risk["at_risk"]),
                w_risk,
            )

            # Also check drift timer warning for an accepted root life-thread step (petra-chalk-sticks)
            eng.move("repair-yard")
            eng.talk("petra-solis", act="ask", topic="need any help?")
            pp_petra = eng.propose_promise_add(to_person="petra-solis", text="Fetch chalk sticks for Repair Yard")
            eng.confirm(pp_petra["proposal_id"], by_player="promised to help Petra with chalk sticks")
            # Accepted favours drift after 38 days, so waiting 45 days loses them.
            d_risk = eng.commitments(for_wait="45d")
            self.assertTrue(
                any(r["kind"] == "life_thread" for r in d_risk["at_risk"]),
                d_risk,
            )

        # 2. Booked ship passage about to depart: waiting across departure (or leaving berth within 60m) warns once!
        ship_save = self.scratch / "passage.db"
        with Engine(str(ship_save)) as eng:
            eng.new_campaign(seed=1, player_name="Nora", clock_mode="test", sealed=True)
            eng.move("docks-concourse")
            eng.move("berths-north")
            # Book open berth on scheduled carrier Veridian Loop (departs 2260-08-28T12:00:00Z)
            pb = eng.propose_job_take("veridian-loop-cargo-hand")
            eng.confirm(pb["proposal_id"], by_player="book berth")
            booked_ship_id = "veridian-loop"

            # Advance to 30 minutes before that booked ship departs
            dep_row = eng.conn.execute(
                """
                SELECT due_time FROM due_events
                WHERE status = 'pending' AND kind IN ('ship_voyage_depart', 'ship_carrier_depart')
                  AND json_extract(payload_json, '$.ship_id') = ?
                ORDER BY due_time ASC LIMIT 1
                """,
                (booked_ship_id,),
            ).fetchone()
            self.assertIsNotNone(dep_row)
            mins_to_dep = seconds_between(eng._current_time(), str(dep_row["due_time"])) // 60
            if mins_to_dep > 30:
                eng.wait(f"{mins_to_dep - 30}m", through=True)

            # Waiting 2h crosses departure -> passage warning!
            p_wait_risk = eng.commitments(for_wait="2h")
            self.assertTrue(any(r["kind"] == "passage" for r in p_wait_risk["at_risk"]), p_wait_risk)

            # Moving away from berth within 30m of departure -> passage warning!
            p_move_risk = eng.commitments(for_move="docks-concourse")
            self.assertTrue(any(r["kind"] == "passage" for r in p_move_risk["at_risk"]), p_move_risk)

        model_p = ScriptedModel([
            {"commands": [["wait", "2h", "--agree", "wait two hours"]], "narration": None},
            {"commands": [], "narration": "Your ship departs in thirty minutes; waiting two hours boards you off Ceres."},
        ])
        sess_p = PlaySession(ship_save, model_fn=model_p, verifier_fn=ScriptedVerifier(default="yes"))
        sess_p.open_existing()
        rp = sess_p.run_turn("I wait two hours at the berth.")
        self.assertTrue(rp.commands_run[0]["blocked_by_runner"])
        self.assertIn("passage", rp.commands_run[0]["output"]["reason"])

    def test_commitments_query_preserves_paired_save_parity(self) -> None:
        save_a = self.scratch / "pair_a.db"
        save_b = self.scratch / "pair_b.db"
        with Engine(str(save_a)) as eng_a, Engine(str(save_b)) as eng_b:
            eng_a.new_campaign(seed=1, player_name="Nora", clock_mode="test", sealed=True)
            eng_b.new_campaign(seed=1, player_name="Nora", clock_mode="test", sealed=True)
            eng_b.conn.execute("DELETE FROM situations")
            eng_b.conn.execute("DELETE FROM knowledge_claims WHERE fact_id IN (SELECT id FROM facts WHERE visibility = 'system')")
            eng_b.conn.execute("DELETE FROM facts WHERE visibility = 'system'")
            eng_b.conn.commit()

            for eng in (eng_a, eng_b):
                p = eng.propose_job_take("counter-shift")
                eng.confirm(p["proposal_id"], by_player="take shift")
                eng.wait("60m", through=True)
            self.assertEqual(eng_a.commitments(for_move="docks-concourse"), eng_b.commitments(for_move="docks-concourse"))
            self.assertEqual(eng_a.commitments(for_wait="4h"), eng_b.commitments(for_wait="4h"))


if __name__ == "__main__":
    unittest.main()
