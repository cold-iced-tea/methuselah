"""Unit tests for Sixteenth additions: courses, certificates, bunks, skills, shift events, proof, masters, apprentices, and 1-year pace."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import tempfile
import unittest

from methuselah.cli import _format_text, main as cli_main
from methuselah.clock import add_duration, format_sim_time, parse_sim_time
from methuselah.engine import Engine
from methuselah.ledger import account_balance
from methuselah.operations import RefusalError, transfer_money
import re
from methuselah.skills import (
    APPRENTICE_INHERITANCE_FRACTION,
    RANK_ORDER,
    effective_skill_level,
    effective_skill_rank,
    effective_skill_state,
)
from methuselah.transitions import person_dies
from tools.validate_content import validate_content

CONTENT_DIR = Path(__file__).resolve().parents[2] / "content"


def _walk_to(eng: Engine, target: str) -> None:
    """Walk step-by-step along the shortest route to target."""
    from methuselah.world import shortest_path

    cur = eng._player_row()["location_id"]
    if cur == target:
        return
    sp = shortest_path(eng.conn, cur, target)
    assert sp is not None, f"No path from {cur} to {target}"
    for nxt in sp[1][1:]:
        eng.move(nxt)


def _advance_to_next_morning(eng: Engine, hour: int = 8) -> None:
    """Advance simulation time to the next calendar day at `hour`:00 UTC."""
    now = eng._current_time()
    dt = parse_sim_time(now)
    nxt_day = parse_sim_time(add_duration(format_sim_time(dt.replace(hour=hour, minute=0, second=0)), days=1))
    secs = int((nxt_day - dt).total_seconds())
    mins = max(1, (secs + 59) // 60)
    eng.wait(f"{mins}m", through=True)


def _work_one_shift(eng: Engine, job_id: str) -> dict:
    p = eng.propose_job_take(job_id)
    eng.confirm(p["proposal_id"])
    res = eng.job_work(job_id)
    while res.get("paused"):
        res = eng.job_work(job_id)
    return res


def _grant_player_cash(eng: Engine, amount: int) -> None:
    with eng._write_tx():
        transfer_money(
            eng.conn,
            eng.log,
            sim_time=eng._current_time(),
            from_account="system:opening-equity",
            to_account=eng._player_id(),
            amount=amount,
            description="Test stipend",
            entry_type="test_stipend",
            actor_id="system",
        )


class TestSkillsAndCourses(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # ---------- Part 1: Vacuum cert, bunk discovery, and validator usability rule ----------

    def test_vacuum_certificate_full_lifecycle_fail_retake_and_job_unlock(self) -> None:
        # Find one seed where attempt 1 fails so we test BOTH failure+retake and passing card issuance.
        fail_seed = None
        for cand_seed in range(1, 50):
            from methuselah.clock import deterministic_float

            # After 2 drills, vacuum-operations level is ~8-10 -> pass_prob ~0.82
            roll1 = deterministic_float(cand_seed, "kash", "vacuum-safety-cert", "exam", 1)
            if roll1 >= 0.88:
                fail_seed = cand_seed
                break
        self.assertIsNotNone(fail_seed, "Should find a deterministic seed that fails attempt 1")

        db = self.tmp_path / "vac.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=fail_seed, content_dir=CONTENT_DIR, clock_mode="test")
            # Cannot take certified job yet
            _walk_to(eng, "repair-yard")
            with self.assertRaises(RefusalError) as ctx:
                eng.propose_job_take("airlock-seal-check")
            self.assertIn("vacuum safety cert", str(ctx.exception).lower())

            # Cannot enroll while short on funds (start with 212, need 280)
            _walk_to(eng, "hiring-hall")
            with self.assertRaises(RefusalError):
                eng.propose_course_enroll("vacuum-safety-cert")

            # Earn/fund enough for 280 + 60 retake
            _grant_player_cash(eng, 200)
            bal_before = account_balance(eng.conn, eng._player_id())

            # Enroll via proposal + confirm (280 scrip paid through transfer_money)
            prop = eng.propose_course_enroll("vacuum-safety-cert")
            self.assertEqual(prop["cost"]["money"], 280)
            res = eng.confirm(prop["proposal_id"])
            self.assertEqual(res["result"]["fee_paid"], 280)
            self.assertEqual(account_balance(eng.conn, eng._player_id()), bal_before - 280)

            # Cannot sit exam before completing 2 days of drills
            with self.assertRaises(RefusalError):
                eng.course_exam("vacuum-safety-cert")

            # Drill day 1 (4h)
            d1 = eng.course_drill("vacuum-safety-cert")
            self.assertEqual(d1["drills_done"], 1)
            self.assertFalse(d1["ready_for_exam"])
            self.assertIsNotNone(d1["skill_progress"])

            # Cannot do day 2 drill on the same calendar day
            with self.assertRaises(RefusalError):
                eng.course_drill("vacuum-safety-cert")

            # Next day: drill day 2 (4h)
            _advance_to_next_morning(eng, 8)
            d2 = eng.course_drill("vacuum-safety-cert")
            self.assertEqual(d2["drills_done"], 2)
            self.assertTrue(d2["ready_for_exam"])

            # Exam attempt 1 fails with feedback on this seed
            ex1 = eng.course_exam("vacuum-safety-cert")
            self.assertFalse(ex1["passed"])
            self.assertEqual(ex1["attempt"], 1)
            self.assertEqual(ex1["next_retake_fee"], 60)

            # Retake requires proposal + confirm and charges 60 scrip
            bal_pre_retake = account_balance(eng.conn, eng._player_id())
            retake_prop = eng.course_exam("vacuum-safety-cert")
            self.assertIn("proposal_id", retake_prop)
            self.assertEqual(retake_prop["cost"]["money"], 60)
            ex2_conf = eng.confirm(retake_prop["proposal_id"])
            ex2 = ex2_conf["result"]
            self.assertEqual(account_balance(eng.conn, eng._player_id()), bal_pre_retake - 60)
            # Keep retaking if exceptionally unlucky, though attempt 2 has ~98% pass rate
            while not ex2["passed"]:
                rp = eng.course_exam("vacuum-safety-cert")
                ex2 = eng.confirm(rp["proposal_id"])["result"]
            self.assertTrue(ex2["passed"])
            self.assertTrue(ex2["card"]["card_number"].startswith("CER-VAC-"))
            self.assertTrue(ex2["card"]["issued_at"])
            self.assertTrue(ex2["card"]["expires_at"])

            # Certificate appears in skills_view and unlocks airlock-seal-check
            sv = eng.skills_view()
            self.assertTrue(any(c["certificate_id"] == "vacuum-safety-cert" for c in sv["certificates"]))

            _advance_to_next_morning(eng, 8)
            _walk_to(eng, "repair-yard")
            shift_res = _work_one_shift(eng, "airlock-seal-check")
            self.assertTrue(shift_res["completed"])
            self.assertGreaterEqual(shift_res["pay"], 76)

            chk = eng.check()
            self.assertTrue(chk["ok"], chk.get("errors"))

    def test_new_arrival_can_find_own_bunk_pod(self) -> None:
        db = self.tmp_path / "bunk.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=5, content_dir=CONTENT_DIR, clock_mode="test")
            st = eng.status()
            self.assertEqual(st["bunk"]["unit"], "Pod 3-14")
            self.assertEqual(st["bunk"]["place_id"], "old-company-decks-3")

            _walk_to(eng, "old-company-decks-3")
            lk = eng.look()
            self.assertIn("your_bunk", lk)
            self.assertEqual(lk["your_bunk"]["unit"], "Pod 3-14")
            self.assertIn("Pod 3-14", lk["your_bunk"]["summary"])

            sc = eng.scene()
            self.assertIn("your_bunk", sc)
            self.assertEqual(sc["your_bunk"]["unit"], "Pod 3-14")

            # After death with no heir, New Arrival 1 also gets a named pod unit
            with eng._write_tx():
                res = person_dies(eng.conn, eng.log, sim_time=eng._current_time(), person_id=eng._player_id())
            self.assertEqual(res["new_player_id"], "new-arrival-1")
            st2 = eng.status()
            self.assertEqual(st2["bunk"]["unit"], "Pod 3-15")
            _walk_to(eng, "old-company-decks-3")
            self.assertEqual(eng.look()["your_bunk"]["unit"], "Pod 3-15")
            self.assertTrue(eng.check()["ok"])

    def test_validator_refuses_unusable_course_price_job_or_bunk(self) -> None:
        # 1. Real content passes
        real_errs, _ = validate_content(CONTENT_DIR)
        self.assertEqual(real_errs, [])

        # 2. Copy content and inject unusable references
        bad_dir = self.tmp_path / "bad_content"
        shutil.copytree(CONTENT_DIR, bad_dir)

        # (a) Common certificate with no matching course
        (bad_dir / "common" / "ghost-ticket.json").write_text(
            json.dumps(
                {
                    "id": "ghost-ticket",
                    "category": "certificates",
                    "ask": ["ghost ticket"],
                    "account": "A ghost ticket costs 310 scrip at the Hiring Hall.",
                    "opinions": [
                        {"stance": "skeptical", "held_by": ["traits:cautious"], "says": "Never seen one issued."},
                        {"stance": "hopeful", "held_by": ["traits:practical"], "says": "Maybe next year."},
                    ],
                }
            ),
            encoding="utf-8",
        )
        # (b) Price mismatch on vacuum-safety-cert
        vac_common = json.loads((bad_dir / "common" / "vacuum-safety-cert.json").read_text(encoding="utf-8"))
        vac_common["account"] = vac_common["account"].replace("280 scrip", "999 scrip")
        (bad_dir / "common" / "vacuum-safety-cert.json").write_text(json.dumps(vac_common), encoding="utf-8")

        # (c) Missing bunk_unit in opening.json
        op = json.loads((bad_dir / "opening.json").read_text(encoding="utf-8"))
        op["player"]["bunk_unit"] = ""
        (bad_dir / "opening.json").write_text(json.dumps(op), encoding="utf-8")

        # (d) Repeatable shift job with too few shift events and unknown place
        (bad_dir / "jobs" / "broken-shift.json").write_text(
            json.dumps(
                {
                    "id": "broken-shift",
                    "title": "Broken shift",
                    "employer_id": "chidi-okonkwo",
                    "location_id": "nonexistent-deck",
                    "pay": 50,
                    "duration_hours": 4,
                    "job_kind": "shift",
                    "repeatable": True,
                    "skill_id": "cargo-handling",
                }
            ),
            encoding="utf-8",
        )

        # (e) Shift event naming a time of day without a time_of_day condition
        dl_pool = json.loads((bad_dir / "shift_events" / "dock-loading-shift.json").read_text(encoding="utf-8"))
        dl_pool["events"].append({"id": "dl-bad-tod", "kind": "rush", "text": "The afternoon rush jams bay one."})
        (bad_dir / "shift_events" / "dock-loading-shift.json").write_text(json.dumps(dl_pool), encoding="utf-8")

        errs, _ = validate_content(bad_dir)
        joined = "\n".join(errs)
        self.assertIn("ghost-ticket", joined)
        self.assertIn("999 scrip", joined)
        self.assertIn("bunk_unit", joined)
        self.assertIn("nonexistent-deck", joined)
        self.assertIn("need >= 62", joined)
        self.assertIn("dl-bad-tod", joined)

    # ---------- Part 2: Skills from doing, zero from waiting, staleness, words-only ----------

    def test_skills_grow_only_from_doing_decay_with_disuse_and_hide_numbers_in_play(self) -> None:
        db = self.tmp_path / "skills.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=7, content_dir=CONTENT_DIR, clock_mode="test")
            pid = eng._player_id()

            # Waiting 30 days gives ZERO skill gain
            eng.wait("30d", through=True)
            self.assertEqual(effective_skill_level(eng.conn, pid, "cargo-handling", eng._current_time()), 0.0)

            # Taking and quitting/walking away from a shift gives ZERO skill gain
            _walk_to(eng, "docks-concourse")
            p = eng.propose_job_take("dock-loading-shift")
            eng.confirm(p["proposal_id"])
            eng.move("wanjiru-counter")  # forfeits shift
            self.assertEqual(effective_skill_level(eng.conn, pid, "cargo-handling", eng._current_time()), 0.0)

            # Working 8 real shifts builds cargo-handling up to 'hand' (>= 20)
            _walk_to(eng, "docks-concourse")
            for _ in range(8):
                _advance_to_next_morning(eng, 9)
                res = _work_one_shift(eng, "dock-loading-shift")
                self.assertTrue(res["completed"])
            lvl_peak = effective_skill_level(eng.conn, pid, "cargo-handling", eng._current_time())
            self.assertGreaterEqual(lvl_peak, 20.0)
            self.assertEqual(effective_skill_rank(eng.conn, pid, "cargo-handling", eng._current_time()), "hand")

            # Player view has words only (no internal_level exposed)
            sv_player = eng.skills_view(storyteller=False)
            self.assertEqual(sv_player["skills"][0]["rank"], "hand")
            self.assertNotIn("internal_level", sv_player["skills"][0])

            # Long break (50 days unused): goes stale, decays, but NEVER below floor_level
            eng.wait("50d", through=True)
            stale_state = effective_skill_state(eng.conn, pid, "cargo-handling", eng._current_time())
            self.assertLess(stale_state["level"], lvl_peak)
            self.assertGreaterEqual(stale_state["level"], stale_state["floor_level"])
            self.assertGreater(stale_state["floor_level"], 0.0)
            self.assertIn(stale_state["staleness"], ("a little rusty", "rusty"))

            # A few days of work sharpen it back up rapidly
            for _ in range(3):
                _advance_to_next_morning(eng, 9)
                _work_one_shift(eng, "dock-loading-shift")
            lvl_sharp = effective_skill_level(eng.conn, pid, "cargo-handling", eng._current_time())
            self.assertGreaterEqual(lvl_sharp, lvl_peak)
            self.assertTrue(eng.check()["ok"])

    # ---------- Faults 1, 2, 3, 4, 5: First shift, 31-day whole-output no-repeat, time-of-day, no raw person-N ----------

    def test_first_shift_no_comeback_no_stranger_remark_time_of_day_and_no_raw_person_ids(self) -> None:
        db = self.tmp_path / "ansa51.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=51, content_dir=CONTENT_DIR, clock_mode="test", player_name="Ansa")

            # Fault 5: `next`, `masters`, and `job list` NEVER leak raw `person-N` in prose
            nxt_txt = _format_text("next", eng.status(include_suggestions=True))
            self.assertNotRegex(nxt_txt, r"\bperson-\d+\b")

            masters_data = eng.masters_list()
            masters_txt = _format_text("masters", masters_data)
            self.assertNotRegex(masters_txt, r"\bperson-\d+\b")
            self.assertIn("Heard via:", masters_txt)
            # Only public-reputation masters are listed for a new arrival, with ref in separate field
            self.assertTrue(all(m.get("heard_from") for m in masters_data["masters"]))
            self.assertTrue(all(m.get("ref", "").startswith("person-") for m in masters_data["masters"]))

            jobs_txt = _format_text("job", eng.job_list())
            self.assertNotRegex(jobs_txt, r"\bperson-\d+\b")

            # Fault 1 & 2: First shift as Ansa (never done cargo-handling before) at 07:54 morning
            _walk_to(eng, "docks-concourse")
            eng.wait("60m", through=True)  # ~07:54 morning
            first = _work_one_shift(eng, "dock-loading-shift")
            first_txt = _format_text("job", first)
            sp = first["skill_progress"]
            self.assertFalse(sp["sharpened"], "First shift must NEVER be told as a comeback")
            self.assertIsNone(sp["coworker_remark"], "Stranger must NEVER remark on shift 1")
            self.assertNotIn("again", first_txt.lower())
            self.assertNotIn("rust", first_txt.lower())
            self.assertNotIn("back in shape", first_txt.lower())
            self.assertNotIn("strapped water packs", first_txt.lower())
            self.assertNotIn("half the crew breaks", first_txt.lower())
            self.assertNotRegex(first_txt, r"\bperson-\d+\b")

            # Fault 4: Trying a second shift after working at 07:54 names the REAL slot ('morning'), NOT 'afternoon'
            with self.assertRaises(RefusalError) as ref_morn:
                eng.propose_job_take("dock-loading-shift")
            self.assertIn("morning shift (1/1)", str(ref_morn.exception).lower())
            self.assertNotIn("afternoon", str(ref_morn.exception).lower())

            # Fault 4: Next day at 01:54 AM ('night') -> no 'afternoon'/'morning'/'evening' events, refusal says 'night'
            _advance_to_next_morning(eng, 1)
            eng.wait("54m", through=True)  # 01:54
            night_res = _work_one_shift(eng, "dock-loading-shift")
            night_txt = _format_text("job", night_res)
            for se in night_res["shift_events"]:
                self.assertNotRegex(se["text"].lower(), r"\b(morning|afternoon|evening|lunch|noon)\b")
            self.assertNotRegex(night_txt, r"\bperson-\d+\b")
            with self.assertRaises(RefusalError) as ref_night:
                eng.propose_job_take("dock-loading-shift")
            self.assertIn("night shift (1/1)", str(ref_night.exception).lower())

            self.assertTrue(eng.check()["ok"])

    def _assert_thirty_one_daily_shifts_no_repeat(self, job_id: str, place_id: str, *, needs_unlock: bool) -> None:
        legacy_fixed_snippets = (
            "strapped water packs drifts two inches",
            "half the crew breaks against the rail",
            "steel spoon slips off a bowl rim",
            "six trays of flange bolts sort",
            "gray lint peels off the first cartridge",
            "clean curtain ties go onto the hook board",
        )
        with Engine(":memory:") as eng:
            eng.new_campaign(seed=51, content_dir=CONTENT_DIR, clock_mode="test", player_name="Ansa")
            if needs_unlock:
                pid = eng._player_id()
                now = eng._current_time()
                with eng._write_tx():
                    for cert_id in ("vacuum-safety-cert", "medical-fitness-stamp", "bot-operator-check", "piloting-ticket"):
                        eng.log.append(
                            sim_time=now,
                            event_type="certificate_issued",
                            actor_id="system",
                            location_id=place_id,
                            visibility="system",
                            payload={
                                "record_id": f"cert:{cert_id}:{pid}:test",
                                "certificate_id": cert_id,
                                "holder_id": pid,
                                "card_number": f"TEST-{cert_id}",
                                "issuer_place_id": place_id,
                                "expires_at": add_duration(now, days=730),
                            },
                        )
                    for sid in ("cargo-handling", "hull-and-seals", "life-support", "manifest-and-ledger", "vacuum-operations", "zero-g-rigging"):
                        eng.log.append(
                            sim_time=now,
                            event_type="skill_seeded",
                            actor_id="system",
                            visibility="system",
                            payload={"person_id": pid, "skill_id": sid, "level": 360.0, "peak_level": 360.0, "floor_level": 265.0},
                        )
            _walk_to(eng, place_id)
            seen_event_lines: list[str] = []
            day1_pay = None
            later_pay = None
            for day in range(31):
                if day > 0:
                    _advance_to_next_morning(eng, 9)
                res = _work_one_shift(eng, job_id)
                self.assertTrue(res["completed"], f"{job_id} day {day} failed")
                printed = _format_text("job", res)
                low_printed = printed.lower()
                for bad in legacy_fixed_snippets:
                    self.assertNotIn(bad, low_printed, f"{job_id} day {day} printed legacy fixed line: {bad}")
                self.assertNotRegex(printed, r"\bperson-\d+\b", f"{job_id} day {day} leaked raw person-N")
                bullet_lines = [ln.strip() for ln in printed.splitlines() if ln.startswith("  - ")]
                self.assertGreaterEqual(len(bullet_lines), 1, f"{job_id} day {day} missing event bullets")
                for bl in bullet_lines:
                    self.assertNotIn(bl, seen_event_lines, f"{job_id} repeated printed event line within 31 days: {bl}")
                    seen_event_lines.append(bl)
                if day == 0:
                    day1_pay = res["pay"]
                else:
                    later_pay = res["pay"]
            self.assertGreaterEqual(len(seen_event_lines), 61, f"{job_id}: expected >=61 unique printed event lines across 31 days")
            if not needs_unlock:
                self.assertGreater(later_pay, day1_pay, f"{job_id}: expected merit pay growth once reaching hand")
            self.assertTrue(eng.check()["ok"])

    def test_month_no_repeat_counter_shift(self) -> None:
        self._assert_thirty_one_daily_shifts_no_repeat("counter-shift", "wanjiru-counter", needs_unlock=False)

    def test_month_no_repeat_dock_loading_shift(self) -> None:
        self._assert_thirty_one_daily_shifts_no_repeat("dock-loading-shift", "docks-concourse", needs_unlock=False)

    def test_month_no_repeat_hall_freight_sorting(self) -> None:
        self._assert_thirty_one_daily_shifts_no_repeat("hall-freight-sorting", "hiring-hall", needs_unlock=False)

    def test_month_no_repeat_yard_gasket_prep(self) -> None:
        self._assert_thirty_one_daily_shifts_no_repeat("yard-gasket-prep", "repair-yard", needs_unlock=False)

    def test_month_no_repeat_air_filter_scrubbing(self) -> None:
        self._assert_thirty_one_daily_shifts_no_repeat("air-filter-scrubbing", "air-plant-annex", needs_unlock=False)

    def test_month_no_repeat_bunk_corridor_errands(self) -> None:
        self._assert_thirty_one_daily_shifts_no_repeat("bunk-corridor-errands", "old-company-decks-3", needs_unlock=False)

    def test_month_no_repeat_airlock_seal_check(self) -> None:
        self._assert_thirty_one_daily_shifts_no_repeat("airlock-seal-check", "repair-yard", needs_unlock=True)

    def test_month_no_repeat_concourse_rigging_lead(self) -> None:
        self._assert_thirty_one_daily_shifts_no_repeat("concourse-rigging-lead", "docks-concourse", needs_unlock=True)

    def test_month_no_repeat_hull_pressure_check(self) -> None:
        self._assert_thirty_one_daily_shifts_no_repeat("hull-pressure-check", "repair-yard", needs_unlock=True)

    def test_month_no_repeat_air_plant_valve_overhaul(self) -> None:
        self._assert_thirty_one_daily_shifts_no_repeat("air-plant-valve-overhaul", "air-plant-annex", needs_unlock=True)

    def test_month_no_repeat_manifest_audit_desk(self) -> None:
        self._assert_thirty_one_daily_shifts_no_repeat("manifest-audit-desk", "hiring-hall", needs_unlock=True)

    def test_month_no_repeat_pressure_weld_specialist(self) -> None:
        self._assert_thirty_one_daily_shifts_no_repeat("pressure-weld-specialist", "repair-yard", needs_unlock=True)

    def test_month_no_repeat_centrifuge_ward_orderly(self) -> None:
        self._assert_thirty_one_daily_shifts_no_repeat("centrifuge-ward-orderly", "clinic-spinning-ward", needs_unlock=True)

    def test_month_no_repeat_bot_bay_diagnostics(self) -> None:
        self._assert_thirty_one_daily_shifts_no_repeat("bot-bay-diagnostics", "old-company-decks-1", needs_unlock=True)

    def test_month_no_repeat_dock_tug_positioning(self) -> None:
        self._assert_thirty_one_daily_shifts_no_repeat("dock-tug-positioning", "berths-north", needs_unlock=True)

    # ---------- Part 4 & 5: Proof, Masters, Apprentices, and Heir Inheritance ----------

    def test_proof_gates_masters_apprenticeship_and_heir_inheritance(self) -> None:
        db = self.tmp_path / "appr.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=19, content_dir=CONTENT_DIR, clock_mode="test")
            pid = eng._player_id()

            # Masters list includes Repair Yard master for hull-and-seals
            ml = eng.masters_list(skill_id="hull-and-seals")["masters"]
            self.assertTrue(any(m["workplace"] == "Repair Yard" and m["rank"] == "master" for m in ml))

            # Unqualified player is refused on concourse-rigging-lead
            _walk_to(eng, "docks-concourse")
            with self.assertRaises(RefusalError):
                eng.propose_job_take("concourse-rigging-lead")

            # Completing 5 dock-loading-shift shifts unlocks concourse-rigging-lead via prior-work proof
            for _ in range(5):
                _advance_to_next_morning(eng, 9)
                _work_one_shift(eng, "dock-loading-shift")
            _advance_to_next_morning(eng, 9)
            lead_res = _work_one_shift(eng, "concourse-rigging-lead")
            self.assertTrue(lead_res["completed"])
            self.assertGreaterEqual(lead_res["pay"], 68)

            # Ask Petra Solis (meet her at Repair Yard first) with 0 fee and 0 trust -> refused in plain words
            _walk_to(eng, "repair-yard")
            _advance_to_next_morning(eng, 9)
            from methuselah.world import effective_person_location

            petra = eng.conn.execute("SELECT * FROM people WHERE id = 'petra-solis'").fetchone()
            ploc, _ = effective_person_location(eng.conn, petra, eng._current_time())
            _walk_to(eng, ploc)
            with eng._write_tx():
                eng._mark_person_met("petra-solis")
            with self.assertRaises(RefusalError) as ref_ctx:
                eng.propose_apprentice_ask("petra-solis", "hull-and-seals", fee=0)
            self.assertIn("scrip", str(ref_ctx.exception).lower())

            # Pay her standard fee (340 scrip) -> accepted!
            _grant_player_cash(eng, 400)
            ap = eng.propose_apprentice_ask("petra-solis", "hull-and-seals", fee=340)
            ac = eng.confirm(ap["proposal_id"])
            appr_id = ac["result"]["apprenticeship_id"]
            self.assertEqual(ac["result"]["reason_kind"], "fee")

            # Train 4 days with Petra -> builds hull-and-seals fast and earns Petra's written reference
            for day in range(4):
                if day > 0:
                    _advance_to_next_morning(eng, 9)
                tr = eng.apprentice_train(appr_id)
                self.assertEqual(tr["sessions_done"], day + 1)
            sv = eng.skills_view(storyteller=True)
            self.assertTrue(any("Petra" in r["from"] or "petra" in r["id"] for r in sv["references"]))
            hull_level_after_petra = effective_skill_level(eng.conn, pid, "hull-and-seals", eng._current_time())
            self.assertGreaterEqual(hull_level_after_petra, 18.0)

            # Now test HEIR INHERITANCE:
            # Player names Amara Ndiaye (station courier) as heir, takes her as apprentice in hull-and-seals, trains her, then dies!
            _advance_to_next_morning(eng, 8)
            amara = eng.conn.execute("SELECT * FROM people WHERE id = 'amara-ndiaye'").fetchone()
            aloc, _ = effective_person_location(eng.conn, amara, eng._current_time())
            _walk_to(eng, aloc)
            with eng._write_tx():
                eng._mark_person_met("amara-ndiaye")
            hp = eng.propose_heir_name("amara-ndiaye")
            eng.confirm(hp["proposal_id"])

            # Boost player's hull-and-seals via several shifts so lead over Amara is large & clear
            _walk_to(eng, "repair-yard")
            for _ in range(10):
                _advance_to_next_morning(eng, 9)
                _work_one_shift(eng, "yard-gasket-prep")

            # Meet Amara, take her as apprentice, run 1 training session
            amara = eng.conn.execute("SELECT * FROM people WHERE id = 'amara-ndiaye'").fetchone()
            aloc, _ = effective_person_location(eng.conn, amara, eng._current_time())
            _walk_to(eng, aloc)
            tp = eng.propose_apprentice_take("amara-ndiaye", "hull-and-seals")
            a_appr_id = eng.confirm(tp["proposal_id"])["result"]["apprenticeship_id"]
            eng.apprentice_train(a_appr_id)

            now = eng._current_time()
            master_hull = effective_skill_level(eng.conn, pid, "hull-and-seals", now)
            amara_hull_before = effective_skill_level(eng.conn, "amara-ndiaye", "hull-and-seals", now)
            expected_amara_hull = amara_hull_before + APPRENTICE_INHERITANCE_FRACTION * (master_hull - amara_hull_before)

            # Player dies -> Amara inherits 50% of player's lead in hull-and-seals,
            # and 0% of player's cargo-handling (which Amara was NOT apprenticed in!)
            amara_cargo_before = effective_skill_level(eng.conn, "amara-ndiaye", "cargo-handling", now)
            with eng._write_tx():
                death_res = person_dies(eng.conn, eng.log, sim_time=now, person_id=pid)
            self.assertEqual(death_res["new_player_id"], "amara-ndiaye")
            amara_hull_after = effective_skill_level(eng.conn, "amara-ndiaye", "hull-and-seals", eng._current_time())
            amara_cargo_after = effective_skill_level(eng.conn, "amara-ndiaye", "cargo-handling", eng._current_time())
            self.assertAlmostEqual(amara_hull_after, expected_amara_hull, places=2)
            self.assertAlmostEqual(amara_cargo_after, amara_cargo_before, places=2)
            self.assertTrue(eng.check()["ok"])

    def test_untrained_heir_starts_fresh_without_inheriting_skills(self) -> None:
        db = self.tmp_path / "untrained_heir.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=23, content_dir=CONTENT_DIR, clock_mode="test")
            pid = eng._player_id()
            _walk_to(eng, "repair-yard")
            for _ in range(10):
                _advance_to_next_morning(eng, 9)
                _work_one_shift(eng, "yard-gasket-prep")
            with eng._write_tx():
                eng._mark_person_met("amara-ndiaye")
            hp = eng.propose_heir_name("amara-ndiaye")
            eng.confirm(hp["proposal_id"])
            amara_before = effective_skill_level(eng.conn, "amara-ndiaye", "hull-and-seals", eng._current_time())
            with eng._write_tx():
                person_dies(eng.conn, eng.log, sim_time=eng._current_time(), person_id=pid)
            amara_after = effective_skill_level(eng.conn, "amara-ndiaye", "hull-and-seals", eng._current_time())
            self.assertEqual(amara_after, amara_before)
            self.assertTrue(eng.check()["ok"])

    # ---------- 1-Year Pace Simulations (engine charges all living costs: food, water/power, rent) ----------

    @staticmethod
    def _engine_living_breakdown(eng: Engine, pid: str) -> dict[str, int]:
        """Read exact engine-charged living costs from ledger + living_state."""
        from methuselah.lodging import living_status_for_person

        p_row = eng.conn.execute("SELECT * FROM people WHERE id = ?", (pid,)).fetchone()
        st = living_status_for_person(eng.conn, p_row)
        totals = st["totals"]
        return {
            "rations": int(totals["rations"]),
            "utilities": int(totals["utilities"]),
            "housing": int(totals["housing"]),
            "counter_tab": int(st["counter_tab"]),
            "charity_days": int(st["charity_days"]),
            "hunger": st["hunger"],
            "housing_status": st["housing"],
        }

    def test_one_year_pace_loader(self) -> None:
        loader_totals = {"wages": 0, "fees": 0}
        with Engine(":memory:") as eng:
            eng.new_campaign(seed=101, content_dir=CONTENT_DIR, clock_mode="test")
            pid = eng._player_id()
            certified = False
            enrolled = False
            drills_done = 0
            loader_months: list[dict] = []
            for day in range(360):
                if day > 0:
                    _advance_to_next_morning(eng, 8)
                if day % 7 < 5:
                    if not certified and not enrolled and account_balance(eng.conn, pid) >= 480:
                        _walk_to(eng, "hiring-hall")
                        ep = eng.propose_course_enroll("vacuum-safety-cert")
                        eng.confirm(ep["proposal_id"])
                        loader_totals["fees"] += 280
                        enrolled = True
                    elif enrolled and not certified and drills_done < 2:
                        _walk_to(eng, "hiring-hall")
                        eng.course_drill("vacuum-safety-cert")
                        drills_done += 1
                    elif enrolled and not certified and drills_done == 2 and account_balance(eng.conn, pid) >= 120:
                        _walk_to(eng, "hiring-hall")
                        ex = eng.course_exam("vacuum-safety-cert")
                        if "proposal_id" in ex:
                            loader_totals["fees"] += int(ex["cost"]["money"])
                            ex = eng.confirm(ex["proposal_id"])["result"]
                        if ex.get("passed"):
                            certified = True
                    else:
                        if certified and day % 5 == 0:
                            _walk_to(eng, "repair-yard")
                            w = _work_one_shift(eng, "airlock-seal-check")
                            loader_totals["wages"] += int(w["pay"])
                        else:
                            _walk_to(eng, "docks-concourse")
                            jlist = {j["id"]: j for j in eng.job_list()["available"]}
                            if jlist.get("concourse-rigging-lead", {}).get("qualified"):
                                w = _work_one_shift(eng, "concourse-rigging-lead")
                            else:
                                w = _work_one_shift(eng, "dock-loading-shift")
                            loader_totals["wages"] += int(w["pay"])
                if (day + 1) % 30 == 0:
                    now = eng._current_time()
                    loader_months.append(
                        {
                            "month": (day + 1) // 30,
                            "rank": effective_skill_rank(eng.conn, pid, "cargo-handling", now),
                            "level": effective_skill_level(eng.conn, pid, "cargo-handling", now),
                        }
                    )
            eng.wait("16h", through=True)  # capture Day 360 23:55 living tick
            liv = self._engine_living_breakdown(eng, pid)
            self.assertGreaterEqual(RANK_ORDER[loader_months[1]["rank"]], RANK_ORDER["competent"])
            self.assertEqual(loader_months[-1]["rank"], "expert")
            self.assertLess(loader_months[-1]["level"], 820.0)
            self.assertGreater(liv["rations"], 4000)
            self.assertGreater(liv["utilities"], 1000)
            self.assertGreater(liv["housing"], 6000)
            self.assertEqual(
                212 + loader_totals["wages"] - liv["rations"] - liv["utilities"] - liv["housing"] - loader_totals["fees"],
                account_balance(eng.conn, pid),
            )
            self.assertTrue(eng.check()["ok"])

    def test_one_year_pace_yard_hand(self) -> None:
        yard_totals = {"wages": 0, "fees": 0}
        with Engine(":memory:") as eng:
            eng.new_campaign(seed=102, content_dir=CONTENT_DIR, clock_mode="test")
            pid = eng._player_id()
            certified = False
            enrolled = False
            drills_done = 0
            appr_id = None
            yard_months: list[dict] = []
            for day in range(360):
                if day > 0:
                    _advance_to_next_morning(eng, 8)
                if day % 7 < 5:
                    if not certified and not enrolled and account_balance(eng.conn, pid) >= 480:
                        _walk_to(eng, "hiring-hall")
                        ep = eng.propose_course_enroll("vacuum-safety-cert")
                        eng.confirm(ep["proposal_id"])
                        yard_totals["fees"] += 280
                        enrolled = True
                    elif enrolled and not certified and drills_done < 2:
                        _walk_to(eng, "hiring-hall")
                        eng.course_drill("vacuum-safety-cert")
                        drills_done += 1
                    elif enrolled and not certified and drills_done == 2 and account_balance(eng.conn, pid) >= 120:
                        _walk_to(eng, "hiring-hall")
                        ex = eng.course_exam("vacuum-safety-cert")
                        if "proposal_id" in ex:
                            yard_totals["fees"] += int(ex["cost"]["money"])
                            ex = eng.confirm(ex["proposal_id"])["result"]
                        if ex.get("passed"):
                            certified = True
                    else:
                        _walk_to(eng, "repair-yard")
                        if certified and appr_id is None and day >= 60 and account_balance(eng.conn, pid) >= 560:
                            with eng._write_tx():
                                eng._mark_person_met("petra-solis")
                            try:
                                ap = eng.propose_apprentice_ask("petra-solis", "hull-and-seals", fee=340)
                                appr_id = eng.confirm(ap["proposal_id"])["result"]["apprenticeship_id"]
                                yard_totals["fees"] += 340
                            except RefusalError:
                                pass
                        if appr_id and day % 14 == 2:
                            try:
                                eng.apprentice_train(appr_id)
                            except RefusalError:
                                pass
                        else:
                            jlist = {j["id"]: j for j in eng.job_list()["available"]}
                            if jlist.get("pressure-weld-specialist", {}).get("qualified"):
                                w = _work_one_shift(eng, "pressure-weld-specialist")
                            elif jlist.get("hull-pressure-check", {}).get("qualified"):
                                w = _work_one_shift(eng, "hull-pressure-check")
                            else:
                                w = _work_one_shift(eng, "yard-gasket-prep")
                            yard_totals["wages"] += int(w["pay"])
                if (day + 1) % 30 == 0:
                    now = eng._current_time()
                    yard_months.append(
                        {
                            "month": (day + 1) // 30,
                            "rank": effective_skill_rank(eng.conn, pid, "hull-and-seals", now),
                            "level": effective_skill_level(eng.conn, pid, "hull-and-seals", now),
                        }
                    )
            eng.wait("16h", through=True)
            liv = self._engine_living_breakdown(eng, pid)
            self.assertGreaterEqual(RANK_ORDER[yard_months[1]["rank"]], RANK_ORDER["competent"])
            self.assertEqual(yard_months[-1]["rank"], "expert")
            self.assertGreater(yard_months[-1]["level"], 600.0)
            self.assertLess(yard_months[-1]["level"], 820.0)
            self.assertGreater(liv["rations"], 4000)
            self.assertGreater(liv["utilities"], 1000)
            self.assertGreater(liv["housing"], 6000)
            self.assertEqual(
                212 + yard_totals["wages"] - liv["rations"] - liv["utilities"] - liv["housing"] - yard_totals["fees"],
                account_balance(eng.conn, pid),
            )
            self.assertTrue(eng.check()["ok"])

    def test_one_year_pace_monthly_trade_hopper(self) -> None:
        hop_totals = {"wages": 0, "fees": 0}
        trades = [
            ("dock-loading-shift", "docks-concourse", "cargo-handling"),
            ("counter-shift", "wanjiru-counter", "galley-craft"),
            ("hall-freight-sorting", "hiring-hall", "manifest-and-ledger"),
            ("yard-gasket-prep", "repair-yard", "hull-and-seals"),
            ("air-filter-scrubbing", "air-plant-annex", "life-support"),
            ("bunk-corridor-errands", "old-company-decks-3", "station-stewardship"),
        ]
        with Engine(":memory:") as eng:
            eng.new_campaign(seed=103, content_dir=CONTENT_DIR, clock_mode="test")
            pid = eng._player_id()
            for day in range(360):
                if day > 0:
                    _advance_to_next_morning(eng, 9)
                if day % 7 < 5:
                    month_idx = day // 30
                    jid, place_id, _ = trades[month_idx % len(trades)]
                    _walk_to(eng, place_id)
                    w = _work_one_shift(eng, jid)
                    hop_totals["wages"] += int(w["pay"])
            eng.wait("16h", through=True)
            now = eng._current_time()
            liv = self._engine_living_breakdown(eng, pid)
            max_rank_ord = max(
                RANK_ORDER[effective_skill_rank(eng.conn, pid, sid, now)]
                for _, _, sid in trades
            )
            self.assertLess(max_rank_ord, RANK_ORDER["seasoned"])
            stale_any = any(
                effective_skill_state(eng.conn, pid, sid, now)["staleness"] != "sharp"
                for _, _, sid in trades
            )
            self.assertTrue(stale_any)
            self.assertGreater(liv["rations"], 3000)
            self.assertGreater(liv["utilities"], 800)
            self.assertEqual(
                212 + hop_totals["wages"] - liv["rations"] - liv["utilities"] - liv["housing"] - hop_totals["fees"],
                account_balance(eng.conn, pid),
            )
            self.assertTrue(eng.check()["ok"])

    def test_one_year_pace_do_nothing(self) -> None:
        """Fourth table: a player who does nothing for a year hits subsistence floor without surprise death and has a way back."""
        with Engine(":memory:") as eng:
            eng.new_campaign(seed=104, content_dir=CONTENT_DIR, clock_mode="test")
            pid = eng._player_id()
            for _month in range(12):
                eng.wait("30d", through=True)
            p_row = eng.conn.execute("SELECT status FROM people WHERE id = ?", (pid,)).fetchone()
            self.assertEqual(p_row["status"], "alive")
            self.assertEqual(account_balance(eng.conn, pid), 0)
            liv = self._engine_living_breakdown(eng, pid)
            self.assertEqual(liv["housing_status"], "shelter")
            self.assertEqual(liv["hunger"], "gaunt")
            self.assertEqual(liv["counter_tab"], 48)
            self.assertGreater(liv["charity_days"], 300)
            self.assertEqual(liv["rations"] + liv["utilities"] + liv["housing"], 212)

            # Verify the way back: work a shift (reduced pay while gaunt), eat a hot meal, pay down tab, reclaim bunk.
            _advance_to_next_morning(eng, 8)
            _walk_to(eng, "docks-concourse")
            w1 = _work_one_shift(eng, "dock-loading-shift")
            self.assertLess(int(w1["pay"]), 32, f"Expected hunger to lower shift pay: {w1}")
            self.assertGreaterEqual(int(w1["pay"]), 24)
            _walk_to(eng, "wanjiru-counter")
            eng.talk("wanjiru-lindqvist", topic="hello")
            pm = eng.propose_pay("wanjiru-lindqvist", 6, reason="hot broth bowl")
            eng.confirm(pm["proposal_id"])
            self.assertEqual(self._engine_living_breakdown(eng, pid)["hunger"], "fed")
            pt = eng.propose_pay("wanjiru-lindqvist", 10, reason="counter tab payment")
            eng.confirm(pt["proposal_id"])
            self.assertEqual(self._engine_living_breakdown(eng, pid)["counter_tab"], 38)
            _advance_to_next_morning(eng, 8)
            _walk_to(eng, "docks-concourse")
            w2 = _work_one_shift(eng, "dock-loading-shift")
            self.assertEqual(int(w2["pay"]), 32, "Once fed, full shift pay returns")
            _walk_to(eng, "old-company-decks-3")
            with eng._write_tx():
                eng._mark_person_met("jorgen-maki")
            pb = eng.propose_pay("jorgen-maki", 18, reason="bunk night", product="lodging", nights=1)
            eng.confirm(pb["proposal_id"])
            self.assertEqual(self._engine_living_breakdown(eng, pid)["housing_status"], "bunk")
            self.assertTrue(eng.check()["ok"])


if __name__ == "__main__":
    unittest.main()
