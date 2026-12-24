"""Reproducing unit tests for Round-5 Playtest Faults (Marcus 1-5 and Dee 6-10).

Each test reproduces the underlying engine/content/runner fault observed in
docs/playtests/round-5/marcus.md and docs/playtests/round-5/dee.md.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

from methuselah.clock import add_duration, parse_sim_time
from methuselah.engine import Engine
from methuselah.ledger import account_balance
from methuselah.operations import RefusalError, ensure_account, transfer_money
from methuselah.skills import effective_skill_rank, skill_catalog
from methuselah.world import effective_person_location
from tools.play import (
    PlaySession,
    _COMMAND_USAGE_DOCS,
    build_verifier_prompt,
    check_confirm_allowed,
    proposal_key,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTENT_DIR = REPO_ROOT / "content"


def _grant_cash(eng: Engine, amount: int) -> None:
    with eng._write_tx():
        ensure_account(
            eng.conn,
            eng.log,
            sim_time=eng._current_time(),
            account_id="civic:test-grant",
            owner_type="civic",
            owner_id="civic:test-grant",
            name="Test Grant",
            allow_negative=True,
        )
        transfer_money(
            eng.conn,
            eng.log,
            sim_time=eng._current_time(),
            from_account="civic:test-grant",
            to_account=eng._player_id(),
            amount=amount,
            description="Test grant",
            entry_type="stipend",
            actor_id="system",
            location_id=eng._player_row()["location_id"],
            allow_default=True,
        )


def _advance_to_hour(eng: Engine, hour: int, minute: int = 0) -> None:
    cur = parse_sim_time(eng._current_time())
    target = cur.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= cur:
        target_iso = add_duration(target.strftime("%Y-%m-%dT%H:%M:%SZ"), days=1)
    else:
        target_iso = target.strftime("%Y-%m-%dT%H:%M:%SZ")
    secs = int((parse_sim_time(target_iso) - cur).total_seconds())
    eng.wait(f"{secs}s", through=True)


class TestRound5MarcusFaults(unittest.TestCase):
    """Marcus (learning a trade) — Faults 1 to 5."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.scratch = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_fault_01_teacher_at_workplace_when_promised_and_lesson_refused_in_bunk_aisle(self) -> None:
        """Fault 1: Petra must be at Repair Yard at 06:00, and lessons must run at the trade's workplace, not Deck 3."""
        db = self.scratch / "f1.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=62, content_dir=CONTENT_DIR, clock_mode="test", sealed=True, player_name="Marcus")
            _grant_cash(eng, 300)
            eng.move("repair-yard")
            _advance_to_hour(eng, 9, 0)
            # Meet Petra and start hull-and-seals apprenticeship
            eng.talk("petra-solis", act="ask", topic="work")
            prop = eng.propose_apprentice_ask("petra-solis", "hull-and-seals", fee=340)
            appr_id = eng.confirm(prop["proposal_id"], by_player="Take the 340 now.")["result"]["apprenticeship_id"]

            # Move to Deck 3 in the evening when Petra is off shift on Deck 3
            eng.move("old-company-decks-3")
            _advance_to_hour(eng, 20, 0)
            petra_row = eng.conn.execute("SELECT * FROM people WHERE id = 'petra-solis'").fetchone()
            ploc_evening, _ = effective_person_location(eng.conn, petra_row, eng._current_time())
            self.assertEqual(ploc_evening, "old-company-decks-3")

            # Training in Deck 3 bunk aisle MUST be refused: lessons belong at the trade's workplace (Repair Yard).
            with self.assertRaises(RefusalError) as ctx:
                eng.apprentice_train(appr_id)
            self.assertIn("repair yard", str(ctx.exception).lower())

            # Next morning at 06:00, Petra (whose yard opens at 06:00 and wake_reply says "after six") must be at Repair Yard.
            _advance_to_hour(eng, 6, 0)
            petra_row = eng.conn.execute("SELECT * FROM people WHERE id = 'petra-solis'").fetchone()
            ploc_0600, _ = effective_person_location(eng.conn, petra_row, eng._current_time())
            self.assertEqual(
                ploc_0600,
                "repair-yard",
                f"Expected Petra Solis at repair-yard at 06:00, found her at {ploc_0600}",
            )

            # And masters/apprenticeship views must expose each teacher's real scheduled bench hours.
            masters = eng.masters_list(skill_id="hull-and-seals")["masters"]
            self.assertTrue(masters)
            self.assertTrue(masters[0].get("bench_hours"), f"Missing bench_hours on master entry: {masters[0]}")

    def test_fault_02_apprenticeship_payment_one_clean_request_and_valid_commands(self) -> None:
        """Fault 2: Valid command syntax in available_here/docs, default qualifying fee when affordable, and single-turn confirm when fee was already shown."""
        # 1. Command usage docs in tools/play.py must use real CLI flags (--skill)
        self.assertIn("--skill", _COMMAND_USAGE_DOCS["masters"])
        self.assertIn("--skill", _COMMAND_USAGE_DOCS["apprentice"])

        db = self.scratch / "f2.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=62, content_dir=CONTENT_DIR, clock_mode="test", sealed=True, player_name="Marcus")
            _grant_cash(eng, 176)  # 212 + 176 = 388 scrip (exact Marcus balance on turn 10)
            eng.move("repair-yard")
            _advance_to_hour(eng, 9, 0)
            eng.talk("petra-solis", act="ask", topic="work")

            # 2. scene.available_here must emit an executable `apprentice ask` command with `--skill` and `--fee`
            sc = eng.scene()
            teacher_items = [
                it for it in sc.get("available_here") or []
                if it.get("kind") == "teacher" and it.get("skill") == "hull-and-seals"
            ]
            self.assertTrue(teacher_items, "Expected Petra's hull-and-seals teacher entry in available_here")
            cmd = teacher_items[0]["command"]
            self.assertIn("--skill", cmd, f"available_here teacher command missing --skill: {cmd}")
            self.assertIn("--fee", cmd, f"available_here teacher command missing --fee: {cmd}")

            # 3. Calling propose_apprentice_ask with fee omitted (None) when holding 388 scrip must NOT
            #    give the "you're short / earn my trust" refusal; it should propose the 340 scrip fee cleanly.
            prop = eng.propose_apprentice_ask("petra-solis", "hull-and-seals", fee=None)
            self.assertEqual(prop["status"], "pending")
            self.assertEqual(prop["cost"]["money"], 340)
            self.assertEqual(prop.get("master"), "petra-solis")
            self.assertEqual(prop.get("skill"), "hull-and-seals")
            self.assertEqual(proposal_key(prop), "apprentice:petra-solis:hull-and-seals")

            # 4. When 340 fee was already shown to the player, a clear yes confirms on the same turn (no 3-try loop).
            shown_snap = {
                "action": "apprentice_ask",
                "money": 340,
                "pay": 0,
                "minutes": 0,
                "irreversible": True,
                "dangerous": False,
            }
            ok, reason = check_confirm_allowed(
                prop,
                "I have 388. Take the 340 now and start the lessons.",
                created_this_turn=True,
                agree_quote="Take the 340 now and start the lessons.",
                shown_terms=shown_snap,
                last_storyteller_line="Petra's full fee for hull and seal fitting is 340 scrip.",
                verifier_fn=lambda _p, _l, _q: {"verdict": "yes", "reason": "Player explicitly agrees to pay 340."},
            )
            self.assertTrue(ok, f"Expected single-turn confirm when 340 fee was already shown: {reason}")

    def test_fault_03_written_reference_records_observed_standard_rank_sessions_and_date(self) -> None:
        """Fault 3: Written reference must record what the teacher actually saw (standard, rank, sessions, date), not quote its own label."""
        db = self.scratch / "f3.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=62, content_dir=CONTENT_DIR, clock_mode="test", sealed=True, player_name="Marcus")
            _grant_cash(eng, 300)
            eng.move("repair-yard")
            _advance_to_hour(eng, 9, 0)
            eng.talk("petra-solis", act="ask", topic="work")
            # Work two prep shifts + 3 guided sessions (like Marcus), reaching `hand` standing
            for _ in range(2):
                jp = eng.propose_job_take("yard-gasket-prep")
                eng.confirm(jp["proposal_id"], by_player="Take prep shift.")
                eng.job_work("yard-gasket-prep")
                _advance_to_hour(eng, 9, 0)

            prop = eng.propose_apprentice_ask("petra-solis", "hull-and-seals", fee=340)
            appr_id = eng.confirm(prop["proposal_id"], by_player="Start apprenticeship.")["result"]["apprenticeship_id"]

            for day in range(3):
                if day > 0:
                    _advance_to_hour(eng, 9, 0)
                eng.apprentice_train(appr_id)

            sv = eng.skills_view(storyteller=False)
            refs = [r for r in sv["references"] if r.get("skill_id") == "hull-and-seals"]
            self.assertEqual(len(refs), 1)
            note = refs[0]["note"]
            # Must NOT be the old generic tautology or quote a novice blunder cue
            self.assertNotEqual(
                note,
                "Written reference from Petra Solis vouching for steady work in hull and seals.",
            )
            low = note.lower()
            self.assertNotIn("sliver too wide", low)
            # Must contain concrete recorded details: sessions/hours, rank, date, and observed craft standard
            self.assertIn("3", note)
            self.assertIn("9", note)  # 3 sessions * 3h = 9 hours
            self.assertIn("hand", low)
            self.assertIn("august", low)
            self.assertTrue(
                any(w in low for w in ("gasket", "flange", "elastomer", "torque", "scrap", "seam")),
                f"Reference lacks concrete observed craft standard: {note}",
            )
            # Reference alone MUST now allow taking the pressurised-side bulkhead bench job without a vacuum cert!
            _advance_to_hour(eng, 9, 0)
            bp = eng.propose_job_take("pressurized-bulkhead-bench")
            self.assertEqual(bp["status"], "pending")

    def test_fault_04_every_trade_reference_opens_better_paid_job_and_vacuum_jobs_state_both_requirements(self) -> None:
        """Fault 4: Petra's reference alone opens a pressurised-side job; vacuum jobs state BOTH cert and skill/ref; NO trade is a dead end."""
        db = self.scratch / "f4.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=62, content_dir=CONTENT_DIR, clock_mode="test", sealed=True, player_name="Marcus")
            catalog = skill_catalog(eng.conn)
            jobs_rows = eng.conn.execute("SELECT * FROM jobs WHERE job_kind = 'shift'").fetchall()
            jobs_by_id = {str(r["id"]): r for r in jobs_rows}

            # 1. Live hull pressure-hold keeps vacuum-safety-cert AND explicitly states both requirements in notes
            hpc = jobs_by_id["hull-pressure-check"]
            hpc_req = json.loads(hpc["requires_json"])
            self.assertEqual(hpc_req.get("certificate"), "vacuum-safety-cert")
            self.assertIn("vacuum safety certificate", str(hpc["notes"]).lower())
            self.assertIn("reference", str(hpc["notes"]).lower())

            # 2. Every single trade's master reference MUST open at least one better-paid job on its own (no cert required)
            for sid, sdef in sorted(catalog.items()):
                masters = [str(m["person_id"]) for m in (sdef.get("masters") or []) if m.get("person_id")]
                self.assertTrue(masters, f"Skill {sid} has no masters")
                # Find baseline un-gated shift pay for this skill (0 if none)
                entry_pays = [
                    int(r["pay"])
                    for r in jobs_rows
                    if str(r["skill_id"] or "") == sid and (not r["requires_json"] or r["requires_json"] == "{}")
                ]
                baseline_pay = max(entry_pays) if entry_pays else 0

                for mid in masters:
                    opened_by_ref_alone = []
                    for r in jobs_rows:
                        req = json.loads(r["requires_json"] or "{}")
                        if not req:
                            continue
                        # Must NOT additionally require a certificate on top of the reference
                        if req.get("certificate"):
                            continue
                        ref_matches = False
                        if req.get("reference_from") == mid:
                            ref_matches = True
                        for cl in req.get("or_proof") or []:
                            if isinstance(cl, dict) and cl.get("reference_from") == mid:
                                cl_sid = cl.get("skill_id")
                                if cl_sid is None or cl_sid == sid:
                                    ref_matches = True
                        if ref_matches and int(r["pay"]) > baseline_pay:
                            opened_by_ref_alone.append((str(r["id"]), int(r["pay"])))

                    self.assertTrue(
                        opened_by_ref_alone,
                        f"Dead end for trade '{sid}' master '{mid}': reference opens NO better-paid job (baseline={baseline_pay}) without a separate certificate!",
                    )

    def test_fault_05_practice_hours_owed_is_numeric_and_master_answers_next_rank_standard(self) -> None:
        """Fault 5: Practice hours owed must be a concrete number and asking the master for owed hours / next standard must answer from engine state."""
        db = self.scratch / "f5.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=62, content_dir=CONTENT_DIR, clock_mode="test", sealed=True, player_name="Marcus")
            _grant_cash(eng, 300)
            eng.move("repair-yard")
            _advance_to_hour(eng, 9, 0)
            eng.talk("petra-solis", act="ask", topic="work")
            prop = eng.propose_apprentice_ask("petra-solis", "hull-and-seals", fee=340)
            appr_id = eng.confirm(prop["proposal_id"], by_player="Pay 340.")["result"]["apprenticeship_id"]

            # After 1 session (3h done, 6h owed toward reference)
            eng.apprentice_train(appr_id)
            sv = eng.skills_view(storyteller=False)
            appr = sv["apprenticeships"][0]
            self.assertEqual(appr.get("hours_done"), 3)
            self.assertEqual(appr.get("practice_hours_owed"), 6)
            self.assertEqual(appr.get("next_rank"), "hand")
            self.assertTrue(appr.get("next_rank_standard"), f"Missing next_rank_standard: {appr}")
            self.assertIsInstance(appr.get("estimated_sessions_to_next_rank"), int)
            self.assertGreaterEqual(appr["estimated_sessions_to_next_rank"], 1)
            self.assertIn("6", appr["owed_note"])

            # Asking Petra about owed hours and what standard she wants for the next rank must be answered from engine state
            t = eng.talk(
                "petra-solis",
                act="ask",
                topic="How many practice hours do I still owe you, and what standard are you waiting to see for the next rank?",
            )
            self.assertEqual(t["outcome"], "answered", f"Expected concrete answer from Petra, got: {t}")
            spoken = " ".join(str(x.get("says") or "") for x in t.get("topics") or [])
            self.assertIn("6", spoken)
            self.assertIn("hand", spoken.lower())
            self.assertTrue(
                any(w in spoken.lower() for w in ("scrap", "flange", "torque", "gauge", "gasket")),
                f"Petra's answer lacked concrete craft standard: {spoken}",
            )


class _ScriptedModel:
    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self._responses = list(responses)

    def __call__(self, _prompt: str, _model: str) -> Any:
        from tools.runtime.models import ModelResponse

        payload = self._responses.pop(0) if self._responses else {"commands": [], "narration": "Done."}
        return ModelResponse(
            text=json.dumps(payload),
            duration_seconds=0.01,
            wall_seconds=0.01,
            input_tokens=0,
            output_tokens=0,
            thinking_tokens=0,
            cache_read_tokens=0,
            total_tokens=0,
            raw_meta={},
        )


class TestRound5DeeFaults(unittest.TestCase):
    """Dee (a quiet life) — Faults 6 to 10."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.scratch = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_fault_06_plain_statement_to_start_known_open_job_and_near_misses(self) -> None:
        """Fault 6: Plain statement to start a known open job (including after sleep+walk in same turn) succeeds; near misses, spending, and contracts still ask."""
        # 1. Verifier prompt must carry completed_this_turn steps and the known-open-job rule
        sample_prop = {
            "action": "job_take",
            "job_id": "counter-shift",
            "summary": "Take job 'Four-hour counter shift' (38 scrip, 4h)",
            "cost": {"money": 0, "minutes": 240},
            "pay": 38,
            "completed_this_turn": [
                "Walked to Old Company Decks, Deck 3",
                "Slept/waited until 06:30",
                "Walked to Wanjiru's Counter (now 06:42)",
            ],
        }
        vprompt = build_verifier_prompt(
            sample_prop,
            "i am going to pod 3-14 to sleep until half past six, then i will come back for the morning shift.",
            last_storyteller_line="Half past six is fine, Dee.",
        )
        self.assertIn("COMPLETED EARLIER THIS TURN", vprompt)
        self.assertIn("06:30", vprompt)
        self.assertIn("known", vprompt.lower())

        # 2. Full PlaySession reproduction of Dee Turn 40: sleep -> walk back -> job take -> confirm!
        db = self.scratch / "f6.db"
        seen_verifier_props: list[dict[str, Any]] = []

        def _capturing_verifier(prop: dict[str, Any], player_line: str, _q: str | None) -> dict[str, Any]:
            seen_verifier_props.append(dict(prop))
            if prop.get("action") == "wait":
                return {"verdict": "yes", "reason": "Player explicitly asked to sleep until 06:30."}
            if prop.get("action") == "job_take":
                # Only approve if the runner actually passed completed_this_turn showing sleep+walk ran!
                steps = prop.get("completed_this_turn") or []
                if any("wait" in s.lower() or "06:30" in s.lower() for s in steps) and any("wanjiru" in s.lower() for s in steps):
                    return {"verdict": "yes", "reason": "Sleep and walk already ran; player stated plainly they are back for the morning shift."}
                return {"verdict": "no", "reason": "No completed steps context; looks deferred."}
            return {"verdict": "no", "reason": "Default strict refusal."}

        model = _ScriptedModel([
            {
                "commands": [
                    ["move", "old-company-decks-3"],
                    ["wait", "--until", "06:30", "--agree", "sleep until half past six"],
                    ["move", "wanjiru-counter"],
                    ["job", "take", "counter-shift"],
                ],
                "narration": None,
            },
            {
                "commands": [
                    ["confirm", "prop-0001", "--agree", "then i will come back for the morning shift"],
                ],
                "narration": None,
            },
            {
                "commands": [],
                "narration": "You wake at 06:30, reach Wanjiru's Counter at 06:42, and step onto the morning shift.",
            },
        ])
        sess = PlaySession(db, model_fn=model, verifier_fn=_capturing_verifier)
        sess.start_new(seed=61, player_name="Dee", clock_mode="test")
        res = sess.run_turn(
            "you dont need anything, and i am not in the way. "
            "i am going to pod 3-14 to sleep until half past six, then i will come back for the morning shift."
        )
        self.assertTrue(res.ok, res.error)
        confirm_cmds = [c for c in res.commands_run if c["command"] and c["command"][0] == "confirm"]
        self.assertTrue(confirm_cmds, "Expected confirm command to run")
        self.assertFalse(
            confirm_cmds[0].get("rejected"),
            f"Dee turn-40 confirm was wrongly blocked: {confirm_cmds[0]}",
        )
        job_vprops = [p for p in seen_verifier_props if p.get("action") == "job_take"]
        self.assertTrue(job_vprops and job_vprops[0].get("completed_this_turn"))

        # 3. Negative / near-miss cases MUST STILL BE BLOCKED (consent not weakened!)
        # 3a. Spending scrip with unshown price -> blocked before even reaching verifier
        unshown_pay = {
            "action": "pay",
            "to": "petra-solis",
            "summary": "Pay 340 scrip to Petra Solis for tools",
            "cost": {"money": 340, "minutes": 0},
        }
        ok_pay, _ = check_confirm_allowed(
            unshown_pay,
            "I'm back for the shift.",
            created_this_turn=True,
            agree_quote="I'm back for the shift.",
            shown_terms=None,
            verifier_fn=lambda _p, _l, _q: {"verdict": "yes", "reason": "stub"},
        )
        self.assertFalse(ok_pay, "Unshown spending MUST still be blocked")

        # 3b. Contract signing created this turn -> always_wait_turn MUST still block
        contract_prop = {
            "action": "contract_sign",
            "summary": "Sign 200-scrip repair loan",
            "cost": {"money": 200, "minutes": 0},
            "irreversible": True,
        }
        ok_contract, _ = check_confirm_allowed(
            contract_prop,
            "Yes, sign it now.",
            created_this_turn=True,
            agree_quote="Yes, sign it now.",
            shown_terms={"action": "contract_sign", "money": 200, "pay": 0, "minutes": 0, "irreversible": True, "dangerous": False},
            verifier_fn=lambda _p, _l, _q: {"verdict": "yes", "reason": "stub"},
        )
        self.assertFalse(ok_contract, "Newly created contract_sign MUST still wait a turn")

        # 3c. Near-miss hedging on a known job ("maybe I'll do the morning shift") -> verifier 'unclear' MUST block
        known_job_prop = {
            "action": "job_take",
            "job_id": "counter-shift",
            "summary": "Take job 'Four-hour counter shift' (38 scrip, 4h)",
            "cost": {"money": 0, "minutes": 240},
            "pay": 38,
        }
        ok_hedge, _ = check_confirm_allowed(
            known_job_prop,
            "Maybe I'll come back for the morning shift if I feel up to it.",
            created_this_turn=True,
            agree_quote="come back for the morning shift",
            shown_terms={"action": "job_take", "money": 0, "pay": 38, "minutes": 240, "irreversible": False, "dangerous": False},
            verifier_fn=lambda _p, _l, _q: {"verdict": "unclear", "reason": "Player hedged with 'maybe' and 'if I feel up to it'."},
        )
        self.assertFalse(ok_hedge, "Hedged near-miss MUST still ask")

        # 3d. Unnamed / unshown job ("I'll take whatever work you have") -> unshown terms MUST block
        unshown_job = {
            "action": "job_take",
            "job_id": "yard-gasket-prep",
            "summary": "Take job 'Repair yard gasket and bolt prep' (48 scrip, 4h)",
            "cost": {"money": 0, "minutes": 240},
            "pay": 48,
        }
        ok_unshown, _ = check_confirm_allowed(
            unshown_job,
            "I'm here for whatever shift is open.",
            created_this_turn=True,
            agree_quote="I'm here for whatever shift is open.",
            shown_terms=None,
            verifier_fn=lambda _p, _l, _q: {"verdict": "yes", "reason": "stub"},
        )
        self.assertFalse(ok_unshown, "Unnamed job whose terms were not shown MUST still ask")

    def test_fault_07_learned_rules_surface_in_shift_events_and_ambient_wait(self) -> None:
        """Fault 7: Rules learned from residents (like Wanjiru's red-thread rag rule) should actually matter in subsequent waits or shifts, and NOT fire before learned."""
        # Case A: Negative control — before learning Wanjiru's complaint, waiting 15m does NOT fire the red-thread rag moment
        db_unlearned = self.scratch / "f7_unlearned.db"
        with Engine(db_unlearned) as eng:
            eng.new_campaign(seed=61, content_dir=CONTENT_DIR, clock_mode="test", sealed=True, player_name="Dee")
            w_res = eng.wait("15m", through=True)
            notices_txt = " ".join(str(n.get("text") or "") for n in w_res.get("notices") or []).lower()
            self.assertNotIn("red thread", notices_txt)

        # Case B: After learning Wanjiru's complaint (red-thread rag rule), waiting 15m at the counter gives Dee the moment to use it (once, non-repeating!)
        db_learned = self.scratch / "f7_learned.db"
        with Engine(db_learned) as eng:
            eng.new_campaign(seed=61, content_dir=CONTENT_DIR, clock_mode="test", sealed=True, player_name="Dee")
            t = eng.talk("wanjiru-lindqvist", act="ask", topic="what annoys or bothers you most behind the counter?")
            spoken = " ".join(str(x.get("says") or "") for x in t.get("topics") or []).lower()
            self.assertIn("red thread", spoken, f"Expected Wanjiru to share red-thread complaint: {t}")

            w1 = eng.wait("15m", through=True)
            notices_1 = " ".join(str(n.get("text") or "") for n in w1.get("notices") or []).lower()
            self.assertIn(
                "red thread",
                notices_1,
                f"Expected learned red-thread rag rule to surface during afternoon/counter wait; got notices={w1.get('notices')}",
            )
            # Must not spam on immediate next wait (31-day no-repeat window)
            w2 = eng.wait("15m", through=True)
            notices_2 = " ".join(str(n.get("text") or "") for n in w2.get("notices") or []).lower()
            self.assertNotIn("red thread", notices_2)

        # Case C: Also surfaces during a worked shift when not yet triggered
        db_shift = self.scratch / "f7_shift.db"
        with Engine(db_shift) as eng:
            eng.new_campaign(seed=61, content_dir=CONTENT_DIR, clock_mode="test", sealed=True, player_name="Dee")
            eng.talk("wanjiru-lindqvist", act="ask", topic="what bothers you most at the counter?")
            jp = eng.propose_job_take("counter-shift")
            eng.confirm(jp["proposal_id"], by_player="Take counter shift.")
            work_res = eng.job_work("counter-shift")
            all_shift_texts = [
                str(e.get("text") or "")
                for e in (work_res.get("beats") or []) + (work_res.get("shift_events") or [])
            ]
            if work_res.get("paused"):
                work_res = eng.job_work("counter-shift")
                all_shift_texts.extend(
                    str(e.get("text") or "")
                    for e in (work_res.get("beats") or []) + (work_res.get("shift_events") or [])
                )
            se_texts = " ".join(all_shift_texts).lower()
            self.assertIn(
                "red thread",
                se_texts,
                f"Expected learned red-thread rule to appear in counter-shift events: {all_shift_texts}",
            )

    def test_fault_08_present_friend_with_recent_shared_history_carries_reunion_cue(self) -> None:
        """Fault 8: Crossing paths the next morning with someone you shared recent history with (like Tunde) carries a reunion cue in scene."""
        db = self.scratch / "f8.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=61, content_dir=CONTENT_DIR, clock_mode="test", sealed=True, player_name="Dee")
            # Day 1 morning: Dee meets Tunde at Wanjiru's Counter and talks about staying off the ship & taking the counter shift
            eng.talk("person-1", act="ask", topic="I'm Dee. You went quiet about the hauler. I don't want the ship.")
            eng.record(
                with_person="tunde-bhatt",
                text="Talked about staying off the ship.",
                player_said="I don't want the ship.",
                npc_said="Nothing wrong with skipping the ship; sticking station-side too.",
            )
            eng.talk("tunde-bhatt", act="ask", topic="Is working Wanjiru's counter a good idea when I'm new?")
            eng.record(
                with_person="tunde-bhatt",
                text="Talked about Wanjiru's counter shift.",
                player_said="Is working Wanjiru's counter a good idea?",
                npc_said="Beats hauling on the concourse, good way to pick up faces.",
            )

            # Sleep overnight on Deck 3 and return to Wanjiru's Counter at 06:42 next morning when Tunde is there
            eng.move("old-company-decks-3")
            _advance_to_hour(eng, 6, 30)
            eng.move("wanjiru-counter")
            sc = eng.scene()
            tunde_entry = next((p for p in sc.get("people") or [] if p.get("id") == "tunde-bhatt"), None)
            self.assertIsNotNone(tunde_entry, f"Expected Tunde Bhatt at Wanjiru's Counter at 06:42; people={sc.get('people')}")
            mem = tunde_entry.get("memory") or {}
            self.assertTrue(
                mem.get("reunion_cue"),
                f"Expected memory.reunion_cue=True for Tunde with recent shared history: {mem}",
            )
            self.assertTrue(
                mem.get("recent_shared_history"),
                f"Expected concrete recent_shared_history summary for Tunde: {mem}",
            )
            cues = (mem.get("bond") or {}).get("visible_cues") or []
            self.assertTrue(
                any("acknowledg" in c.lower() or "recent" in c.lower() for c in cues),
                f"Expected acknowledgement cue in Tunde's bond.visible_cues: {cues}",
            )

    def test_fault_09_unexplained_dialogue_lines_fixed_and_findable(self) -> None:
        """Fault 9: Wanjiru never says 'take my advice' before giving advice, and 'It held last time' has real discoverable answers."""
        db = self.scratch / "f9.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=61, content_dir=CONTENT_DIR, clock_mode="test", sealed=True, player_name="Dee")
            # 1. Wanjiru's 640 crew tab line must NOT say "take my advice"
            t_tab = eng.talk(
                "wanjiru-lindqvist",
                act="ask",
                topic="The Patient Margin owes 640 scrip on the unpaid galley tab on your slate, did I read it right?",
            )
            spoken_w = " ".join(str(x.get("says") or "") for x in t_tab.get("topics") or [])
            self.assertIn("640", spoken_w)
            self.assertNotIn("take my advice", spoken_w.lower(), f"Wanjiru still says 'take my advice' before any advice: {spoken_w}")

            # 2. At 08:20, Ines Barrow and Teo are at Wanjiru's Counter and 'it held last time' is overheard.
            #    Asking Teo about "it held last time" must give a concrete findable thread (the inner cargo door & Ines),
            #    and following that door clue to Ines gets her reply about the door/inspection; once trusted, Teo explains the seal leak!
            eng.wait("90m", through=True)  # 08:20
            t_teo = eng.talk(
                "teo",
                act="ask",
                topic="Somebody muttered 'it held last time'—are you okay, what held?",
            )
            self.assertEqual(t_teo["outcome"], "answered", f"Teo gave no_answer to 'it held last time': {t_teo}")
            teo_says = " ".join(str(x.get("says") or "") for x in t_teo.get("topics") or []).lower()
            self.assertIn("door", teo_says, f"Teo's answer didn't identify the inner cargo door: {teo_says}")

            # Following Teo's clue about the inner cargo door to Ines gets her concrete answer
            t_ines = eng.talk(
                "ines-barrow",
                act="ask",
                topic="Teo mentioned the inner cargo door—what happened with the door?",
            )
            self.assertEqual(t_ines["outcome"], "answered", f"Ines gave no_answer to door follow-up: {t_ines}")
            ines_says = " ".join(str(x.get("says") or "") for x in t_ines.get("topics") or []).lower()
            self.assertIn("door", ines_says)

            # Once Teo trusts the player, asking about 'it held last time' explains the inner cargo door seal & gauge readings
            with eng._write_tx():
                eng.log.append(
                    sim_time=eng._current_time(),
                    event_type="relationship_updated",
                    actor_id="teo",
                    location_id="wanjiru-counter",
                    visibility="private",
                    payload={"person_id": "teo", "target_id": eng._player_id(), "trust": 20, "trust_delta": 20, "kind": "friend", "note": "test"},
                )
            t_teo_trusted = eng.talk(
                "teo",
                act="ask",
                topic="Please tell me straight—what did 'it held last time' mean?",
            )
            self.assertEqual(t_teo_trusted["outcome"], "answered")
            teo_trusted_says = " ".join(str(x.get("says") or "") for x in t_teo_trusted.get("topics") or []).lower()
            self.assertIn("seal", teo_trusted_says)
            self.assertIn("gauge", teo_trusted_says)

    def test_fault_10_daily_living_costs_charged_and_stated_briefly_on_wait(self) -> None:
        """Fault 10: Overnight living costs are accurately charged (accounting for meals eaten) and stated once, briefly, on wait without interrupting waits."""
        # Case A: Dee eats 2 meals (counter shift meal + 6-scrip bowl), sleeps overnight -> 3 scrip utilities taken and reported briefly
        db_dee = self.scratch / "f10_dee.db"
        with Engine(db_dee) as eng:
            eng.new_campaign(seed=61, content_dir=CONTENT_DIR, clock_mode="test", sealed=True, player_name="Dee")
            pid = eng._player_id()
            # Shift #1 (+38 scrip + hot meal #1 -> 250 scrip)
            jp = eng.propose_job_take("counter-shift")
            eng.confirm(jp["proposal_id"], by_player="Take counter shift.")
            r1 = eng.job_work("counter-shift")
            if r1.get("paused"):
                eng.job_work("counter-shift")
            # Buy hot bowl of noodles (-6 scrip + hot meal #2 -> 244 scrip)
            pp = eng.propose_pay("wanjiru-lindqvist", 6, reason="hot bowl of noodles")
            eng.confirm(pp["proposal_id"], by_player="Pay 6 for noodles.")
            self.assertEqual(account_balance(eng.conn, pid), 244)

            eng.move("old-company-decks-3")
            w_res = eng.wait("until 06:30")
            self.assertFalse(w_res.get("stopped_for_notice"), "Living costs must NOT interrupt wait!")
            self.assertEqual(account_balance(eng.conn, pid), 241, "Expected 3 scrip water/power charged overnight (2 meals covered rations)")
            self.assertTrue(
                w_res.get("living_costs_summary"),
                f"Expected brief living_costs_summary in wait result: {w_res}",
            )
            self.assertIn("3", str(w_res["living_costs_summary"]))

        # Case B: Marcus eats 0 meals on Day 1, sleeps overnight -> 15 scrip (12 rations + 3 water/power) stated briefly
        db_marcus = self.scratch / "f10_marcus.db"
        with Engine(db_marcus) as eng:
            eng.new_campaign(seed=62, content_dir=CONTENT_DIR, clock_mode="test", sealed=True, player_name="Marcus")
            pid = eng._player_id()
            eng.move("old-company-decks-3")
            w_res = eng.wait("until 06:00")
            self.assertFalse(w_res.get("stopped_for_notice"))
            self.assertEqual(account_balance(eng.conn, pid), 212 - 15)
            summary = str(w_res.get("living_costs_summary") or "")
            self.assertIn("15", summary, f"Expected 15 scrip in living_costs_summary: {w_res}")
            self.assertIn("rations", summary.lower())


if __name__ == "__main__":
    unittest.main()
