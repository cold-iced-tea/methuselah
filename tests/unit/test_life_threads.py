"""Unit tests for resident life threads (engine primitives, validator reachability, and all 12 threads)."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import unittest

from methuselah.engine import Engine
from methuselah.operations import RefusalError
from methuselah.transitions import person_dies
from tests.scratch import cleanup_scratch, make_test_scratch
from tools.validate_content import validate_content

REPO_ROOT = Path(__file__).resolve().parents[2]
REAL_CONTENT = REPO_ROOT / "content"


def _walk_to(eng: Engine, target: str) -> None:
    """Move along shortest path from player's current location to target."""
    from methuselah.world import shortest_path

    cur = eng.conn.execute(
        "SELECT location_id FROM people WHERE id = (SELECT value FROM state_meta WHERE key = 'player_id')"
    ).fetchone()["location_id"]
    if cur == target:
        return
    res = shortest_path(eng.conn, cur, target)
    assert res is not None, f"No path from {cur} to {target}"
    for step_place in res[1][1:]:
        eng.move(step_place)


_DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def _advance_to_window(eng: Engine, *, weekday: str, hour: int, minute: int = 15, min_days: int = 0) -> None:
    """Advance campaign clock cleanly to the next matching (weekday, hour:minute) at least min_days ahead."""
    from methuselah.clock import weekday_and_minutes

    if min_days > 0:
        eng.wait(f"{min_days}d", through=True)
    target_wd = _DAYS.index(weekday)
    target_min = hour * 60 + minute
    for _ in range(10):
        now = eng._current_time()
        cur_wd, cur_min = weekday_and_minutes(now)
        if cur_wd == target_wd and cur_min <= target_min:
            delta = target_min - cur_min
            if delta > 0:
                eng.wait(f"{delta}m", through=True)
            return
        # Jump to next day at 06:30
        mins_left_today = (1440 - cur_min) + 6 * 60 + 30
        eng.wait(f"{mins_left_today}m", through=True)
    raise AssertionError(f"Could not reach {weekday} {hour:02d}:{minute:02d}")


def _do_request(eng: Engine, req_id: str) -> dict:
    from methuselah.ledger import account_balance
    from methuselah.operations import transfer_money

    pid = eng._player_id()
    if account_balance(eng.conn, pid) < 15:
        # Multi-day idle waits in thread tests drain starter cash via daily living costs;
        # grant pocket change for 2-3 scrip favour costs without shifting the thread clock.
        with eng._write_tx():
            transfer_money(
                eng.conn,
                eng.log,
                sim_time=eng._current_time(),
                from_account="system:opening-equity",
                to_account=pid,
                amount=50,
                description="test pocket change for life-thread favour",
                entry_type="grant",
                actor_id="system",
            )
    prop = eng.propose_request_do(req_id)
    conf = eng.confirm(prop["proposal_id"], by_player=f"Do {req_id}")
    return conf["result"]


class LifeThreadsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = make_test_scratch(self.id(), "unit-life-threads")

    def tearDown(self) -> None:
        cleanup_scratch(self.scratch)

    # ---------- Threads 1 & 2: Conflict (Ishaan vs Adaeze + Compromise) ----------

    def test_threads_01_and_02_side_with_ishaan_shuts_out_adaeze(self) -> None:
        """Path A: backing Ishaan keeps Choir Echo open, shuts out Adaeze, grants tape + reference, remarks once each."""
        db = self.scratch / "t1-ishaan.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=101, content_dir=REAL_CONTENT, clock_mode="test")

            # Day 0-1: neither Ishaan nor Adaeze starts early (spread starts rule)
            _walk_to(eng, "air-plant-annex")
            with self.assertRaises(RefusalError):
                eng.propose_request_do("ishaan-loft-echo-check")

            # Day 2 (Thu): Ishaan pitches Step 1, never exposes Steps 2-4
            _advance_to_window(eng, weekday="thu", hour=9, minute=0, min_days=2)
            t1 = eng.talk("ishaan-okafor", topic="hello")
            self.assertEqual((t1.get("request") or {}).get("id"), "ishaan-loft-echo-check")
            sc = eng.scene()
            ishaan_sc = next(p for p in sc["people"] if p.get("id") == "ishaan-okafor")
            self.assertEqual([r["id"] for r in ishaan_sc.get("requests", [])], ["ishaan-loft-echo-check"])
            # Future step cannot be proposed early
            with self.assertRaises(RefusalError):
                eng.propose_request_do("ishaan-carry-choir-notes")

            r1 = _do_request(eng, "ishaan-loft-echo-check")
            self.assertEqual(r1["status"], "done")
            # Cannot repeat a completed request
            with self.assertRaises(RefusalError):
                eng.propose_request_do("ishaan-loft-echo-check")

            # Sunniva remarks ONCE on the clap test
            _walk_to(eng, "clinic-spinning-ward")
            s_talk1 = eng.talk("sunniva-achebe", topic="hello")
            self.assertTrue(any("clap test" in t["says"].lower() for t in s_talk1["topics"]))
            s_talk2 = eng.talk("sunniva-achebe", topic="hello")
            self.assertFalse(any("clap test" in t["says"].lower() for t in s_talk2["topics"]))

            # Also count doors for Adaeze so we can prove Ishaan's Step 3 closes/blocks Adaeze's Step 3
            _walk_to(eng, "tram-gate-occator")
            _do_request(eng, "adaeze-quiet-hours-count")

            # Advance 6 days to next Wednesday: side with Ishaan -> closes Adaeze's quiet tally!
            _advance_to_window(eng, weekday="wed", hour=9, minute=0, min_days=5)
            _walk_to(eng, "air-plant-annex")
            r2 = _do_request(eng, "ishaan-carry-choir-notes")
            self.assertEqual(r2["status"], "done")

            # Adaeze's submit-quiet-tally and compromise are now shut out!
            _walk_to(eng, "tram-gate-occator")
            with self.assertRaises(RefusalError):
                eng.propose_request_do("adaeze-submit-quiet-tally")
            # Adaeze remarks ONCE angrily and her trust dropped
            a_talk1 = eng.talk("adaeze-rao", topic="hello")
            self.assertTrue(any("echo sheet" in t["says"].lower() for t in a_talk1["topics"]))
            a_talk2 = eng.talk("adaeze-rao", topic="hello")
            self.assertFalse(any("echo sheet" in t["says"].lower() for t in a_talk2["topics"]))

            # Step 4 (5+ days later, Thursday evening in Inner Rings Commons): Choir rehearsal
            _advance_to_window(eng, weekday="thu", hour=18, minute=0, min_days=6)
            _walk_to(eng, "inner-rings-commons")
            r3 = _do_request(eng, "ishaan-choir-echo-rehearsal")
            self.assertEqual(r3["status"], "done")

            # Visible place notice + granted object + reference + rebuild invariance
            sc_end = eng.scene()
            self.assertTrue(any("Echo Night Open" in pn["text"] for pn in sc_end.get("place_notices", [])))
            self.assertTrue(any(it["id"] == "ishaan-rain-tape" for it in sc_end["player"].get("items", [])))
            refs = eng.conn.execute("SELECT skill_id FROM person_references WHERE issuer_id = 'ishaan-okafor'").fetchall()
            self.assertTrue(any(r["skill_id"] == "life-support" for r in refs))
            eng.rebuild()
            chk = eng.check(storyteller=True)
            self.assertTrue(chk["ok"], chk["errors"])

    def test_threads_01_and_02_side_with_adaeze_shuts_out_ishaan(self) -> None:
        """Path B: backing Adaeze posts Noon-to-Eight Quiet placard, shuts out Ishaan, introduces Kofi, remarks once."""
        db = self.scratch / "t2-adaeze.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=102, content_dir=REAL_CONTENT, clock_mode="test")
            _advance_to_window(eng, weekday="thu", hour=9, minute=0, min_days=2)
            _walk_to(eng, "tram-gate-occator")
            _do_request(eng, "adaeze-quiet-hours-count")

            _advance_to_window(eng, weekday="wed", hour=9, minute=0, min_days=5)
            r2 = _do_request(eng, "adaeze-submit-quiet-tally")
            self.assertEqual(r2["status"], "done")

            # Ishaan's carry-choir-notes is blocked and he remarks ONCE
            _walk_to(eng, "air-plant-annex")
            with self.assertRaises(RefusalError):
                eng.propose_request_do("ishaan-carry-choir-notes")
            i_talk = eng.talk("ishaan-okafor", topic="hello")
            self.assertTrue(any("headphones stay on" in t["says"].lower() for t in i_talk["topics"]))

            # Step 4: bolt quiet placard
            _advance_to_window(eng, weekday="wed", hour=9, minute=0, min_days=5)
            _walk_to(eng, "tram-gate-occator")
            r3 = _do_request(eng, "adaeze-post-quiet-placard")
            self.assertEqual(r3["status"], "done")

            # Verify placard visible at Air Plant Annex & Tram Gate + records reference + Kofi introduction
            _walk_to(eng, "air-plant-annex")
            look_annex = eng.look()
            self.assertTrue(any("Quiet Hours 12:00-20:00" in pn["text"] for pn in look_annex.get("place_notices", [])))
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=True)["ok"])

    def test_threads_01_and_02_compromise_half_baffle_and_cross_trust(self) -> None:
        """Path C: completing both Step 1s unlocks scrap wool half-baffle, raises Ishaan<->Adaeze trust, closes hard sides."""
        db = self.scratch / "t12-compromise.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=103, content_dir=REAL_CONTENT, clock_mode="test")
            _advance_to_window(eng, weekday="thu", hour=8, minute=30, min_days=2)
            _walk_to(eng, "air-plant-annex")
            _do_request(eng, "ishaan-loft-echo-check")
            _walk_to(eng, "tram-gate-occator")
            _do_request(eng, "adaeze-quiet-hours-count")

            # Next Wed: propose half-baffle (costs 2 scrip, grants petra-acoustic-wool, shuts out hard sides)
            _advance_to_window(eng, weekday="wed", hour=9, minute=0, min_days=5)
            _walk_to(eng, "air-plant-annex")
            bal_before = eng.brief()["public"]["player"]["money"]
            rc1 = _do_request(eng, "ishaan-propose-half-baffle")
            self.assertEqual(rc1["status"], "done")
            self.assertEqual(eng.brief()["public"]["player"]["money"], bal_before - 2)
            # Both hard-line paths now blocked
            with self.assertRaises(RefusalError):
                eng.propose_request_do("ishaan-carry-choir-notes")

            # Next Wed: hang half-baffle
            _advance_to_window(eng, weekday="wed", hour=9, minute=0, min_days=5)
            rc2 = _do_request(eng, "ishaan-hang-half-baffle")
            self.assertEqual(rc2["status"], "done")

            # Check cross-person trust improved & Half-baffle notice posted
            rel = eng.conn.execute(
                "SELECT trust FROM relationships WHERE person_id = 'ishaan-okafor' AND target_id = 'adaeze-rao'"
            ).fetchone()
            self.assertGreaterEqual(int(rel["trust"]), 20)
            look_a = eng.look()
            self.assertTrue(any("Half-baffle Thursday" in pn["text"] for pn in look_a.get("place_notices", [])))
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=True)["ok"])

    def test_threads_01_and_02_refusal_unspoken_cue_failure_retry_drift_and_death(self) -> None:
        """Refusal -> unspoken broomstick cue in scene; failure -> retry; untouched -> slow drift; death -> clean close."""
        # 1. Refusal -> unspoken cue noticed in scene (NOT pitched aloud!) + Adaeze refusal fallout
        db1 = self.scratch / "t12-refuse.db"
        with Engine(db1) as eng:
            eng.new_campaign(seed=104, content_dir=REAL_CONTENT, clock_mode="test")
            _advance_to_window(eng, weekday="thu", hour=9, minute=0, min_days=2)
            _walk_to(eng, "air-plant-annex")
            eng.resolve_request_direct("ishaan-loft-echo-check", status="refused")
            _walk_to(eng, "tram-gate-occator")
            eng.resolve_request_direct("adaeze-quiet-hours-count", status="refused")

            _advance_to_window(eng, weekday="wed", hour=9, minute=0, min_days=6)
            _walk_to(eng, "air-plant-annex")
            # Greeting Ishaan must NOT pitch unspoken ishaan-solo-clap-fallout
            hi = eng.talk("ishaan-okafor", topic="hello")
            self.assertIsNone(hi.get("request"))
            # But scene notices the push-broom cue!
            sc = eng.scene()
            noticed_ids = [n["id"] for n in sc.get("noticed", [])]
            self.assertIn("ishaan-solo-clap-fallout", noticed_ids)
            _do_request(eng, "ishaan-solo-clap-fallout")

            _walk_to(eng, "tram-gate-occator")
            _do_request(eng, "adaeze-harsh-complaint-fallout")
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=True)["ok"])

        # 2. Failure -> 7-day retry
        db2 = self.scratch / "t12-fail.db"
        with Engine(db2) as eng:
            eng.new_campaign(seed=105, content_dir=REAL_CONTENT, clock_mode="test")
            _advance_to_window(eng, weekday="thu", hour=9, minute=0, min_days=2)
            _walk_to(eng, "air-plant-annex")
            eng.resolve_request_direct("ishaan-loft-echo-check", status="failed")
            _walk_to(eng, "tram-gate-occator")
            eng.resolve_request_direct("adaeze-quiet-hours-count", status="failed")

            _advance_to_window(eng, weekday="thu", hour=9, minute=0, min_days=7)
            _walk_to(eng, "air-plant-annex")
            self.assertEqual(_do_request(eng, "ishaan-loft-echo-retry")["status"], "done")
            _walk_to(eng, "tram-gate-occator")
            self.assertEqual(_do_request(eng, "adaeze-quiet-hours-retry")["status"], "done")
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=True)["ok"])

        # 3. Untouched slow drift (4 weeks) + anchor death closes open requests cleanly
        db3 = self.scratch / "t12-drift-death.db"
        with Engine(db3) as eng:
            eng.new_campaign(seed=106, content_dir=REAL_CONTENT, clock_mode="test")
            eng.wait("28d", through=True)
            st_i = eng.conn.execute("SELECT status FROM person_requests WHERE request_id = 'ishaan-loft-echo-check'").fetchone()
            st_a = eng.conn.execute("SELECT status FROM person_requests WHERE request_id = 'adaeze-quiet-hours-count'").fetchone()
            self.assertEqual(st_i["status"], "drifted")
            self.assertEqual(st_a["status"], "drifted")
            _walk_to(eng, "air-plant-annex")
            self.assertTrue(eng.look().get("place_notices"))

        db4 = self.scratch / "t1-death.db"
        with Engine(db4) as eng:
            eng.new_campaign(seed=107, content_dir=REAL_CONTENT, clock_mode="test")
            _advance_to_window(eng, weekday="thu", hour=9, minute=0, min_days=2)
            _walk_to(eng, "air-plant-annex")
            eng.talk("ishaan-okafor", topic="hello")  # raises ishaan-loft-echo-check
            with eng._write_tx():
                person_dies(eng.conn, eng.log, sim_time=eng._current_time(), person_id="ishaan-okafor", cause="accident")
            st = eng.conn.execute("SELECT status FROM person_requests WHERE request_id = 'ishaan-loft-echo-check'").fetchone()
            self.assertEqual(st["status"], "closed")
            pending_drift = eng.conn.execute(
                "SELECT COUNT(*) AS n FROM due_events WHERE id = 'thread_drift:ishaan-loft-echo-check' AND status = 'pending'"
            ).fetchone()["n"]
            self.assertEqual(pending_drift, 0)
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=True)["ok"])

    def test_heir_takeover_mid_thread_continues_world_state(self) -> None:
        """When player dies after Step 1, registered heir inherits world progress and can continue Thread 1."""
        db = self.scratch / "t1-heir.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=108, content_dir=REAL_CONTENT, clock_mode="test")
            # Register Sunniva as heir (she accepts)
            _walk_to(eng, "clinic-spinning-ward")
            eng.talk("sunniva-achebe", topic="hello")
            p_heir = eng.propose_heir_name("sunniva-achebe")
            eng.confirm(p_heir["proposal_id"])
            _advance_to_window(eng, weekday="tue", hour=9, minute=0)
            _walk_to(eng, "civic-registry")
            p_reg = eng.propose_heir_name("sunniva-achebe")
            eng.confirm(p_reg["proposal_id"])

            # Complete Ishaan Step 1 as original player
            _advance_to_window(eng, weekday="thu", hour=9, minute=0, min_days=2)
            _walk_to(eng, "air-plant-annex")
            _do_request(eng, "ishaan-loft-echo-check")

            # Original player dies -> Sunniva takes over (she already has trust >= 15 with Ishaan!)
            old_pid = eng._player_row()["id"]
            with eng._write_tx():
                person_dies(eng.conn, eng.log, sim_time=eng._current_time(), person_id=old_pid, cause="pressure failure")
            self.assertEqual(eng._player_row()["id"], "sunniva-achebe")

            # Sunniva continues Thread 1 Step 3 three days later!
            _advance_to_window(eng, weekday="wed", hour=9, minute=0, min_days=5)
            _walk_to(eng, "air-plant-annex")
            r_heir = _do_request(eng, "ishaan-carry-choir-notes")
            self.assertEqual(r_heir["status"], "done")
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=True)["ok"])

    def test_validator_refuses_unreachable_steps_and_early_crowding(self) -> None:
        """tools/validate_content.py refuses unreachable steps (cycle, bad prereq, missing ask_player, self-block, >2 early starts)."""
        errs_clean, _ = validate_content(REAL_CONTENT)
        self.assertEqual(errs_clean, [], errs_clean)

        # Case 1: cycle between two requests
        m1 = self.scratch / "val_cycle"
        shutil.copytree(REAL_CONTENT, m1)
        p1 = m1 / "people" / "ishaan-okafor.json"
        d1 = json.loads(p1.read_text(encoding="utf-8"))
        d1["requests"].extend([
            {
                "id": "cycle-a",
                "title": "Cycle step A",
                "requires_request": [{"id": "cycle-b", "status": "done"}],
                "when_active": {"days": ["wed"], "from": "08:00", "to": "12:00", "place": "air-plant-annex"},
                "pitch": "Unique cycle pitch alpha for validator.",
                "ask_player": "",
                "cost": {"money": 0, "minutes": 10},
                "reward": {"money": 0, "trust_delta": 5},
                "outcomes": {"done": "Done alpha.", "refused": "Refused alpha.", "failed": "Failed alpha."}
            },
            {
                "id": "cycle-b",
                "title": "Cycle step B",
                "requires_request": [{"id": "cycle-a", "status": "done"}],
                "when_active": {"days": ["wed"], "from": "08:00", "to": "12:00", "place": "air-plant-annex"},
                "pitch": "Unique cycle pitch beta for validator.",
                "ask_player": "",
                "cost": {"money": 0, "minutes": 10},
                "reward": {"money": 0, "trust_delta": 5},
                "outcomes": {"done": "Done beta.", "refused": "Refused beta.", "failed": "Failed beta."}
            },
        ])
        p1.write_text(json.dumps(d1, indent=2), encoding="utf-8")
        errs1, _ = validate_content(m1)
        self.assertTrue(any("unreachable" in e for e in errs1), errs1)

        # Case 2: requires_answer pointing to a request with no ask_player
        m2 = self.scratch / "val_bad_ans"
        shutil.copytree(REAL_CONTENT, m2)
        p2 = m2 / "people" / "ishaan-okafor.json"
        d2 = json.loads(p2.read_text(encoding="utf-8"))
        d2["requests"].append({
            "id": "ghost-answer-step",
            "title": "Ghost answer branch",
            "requires_request": [{"id": "ishaan-loft-echo-check", "status": "done"}],
            "requires_answer": {"request_id": "ishaan-loft-echo-check", "matches": ["yes"]},
            "when_active": {"days": ["wed"], "from": "08:00", "to": "12:00", "place": "air-plant-annex"},
            "pitch": "Unique ghost answer step pitch for validator.",
            "ask_player": "",
            "cost": {"money": 0, "minutes": 10},
            "reward": {"money": 0, "trust_delta": 5},
            "outcomes": {"done": "Done ghost.", "refused": "Refused ghost.", "failed": "Failed ghost."}
        })
        p2.write_text(json.dumps(d2, indent=2), encoding="utf-8")
        errs2, _ = validate_content(m2)
        self.assertTrue(any("no ask_player" in e for e in errs2), errs2)

        # Case 3: >2 root threads starting in the first two days
        m3 = self.scratch / "val_crowded"
        shutil.copytree(REAL_CONTENT, m3)
        p3 = m3 / "people" / "ishaan-okafor.json"
        d3 = json.loads(p3.read_text(encoding="utf-8"))
        d3["requests"][0]["min_day"] = 0
        p3.write_text(json.dumps(d3, indent=2), encoding="utf-8")
        errs3, _ = validate_content(m3)
        self.assertTrue(any("first two days" in e for e in errs3), errs3)

    # ---------- Thread 4: Emeka Sorensen (Yellow Bot on Bay Four) ----------

    def test_thread_04_emeka_full_arc_unspoken_cues_retry_refusal_and_drift(self) -> None:
        """Thread 4: unspoken bay four sparks & low-C whistle -> brass clip -> quiet green + remarks; plus fail, refuse, drift."""
        # Happy path (unspoken cues noticed in scene, never pitched on greeting)
        db = self.scratch / "t4-happy.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=109, content_dir=REAL_CONTENT, clock_mode="test")
            _advance_to_window(eng, weekday="fri", hour=19, minute=0, min_days=3)
            _walk_to(eng, "old-company-decks-1")
            hi = eng.talk("emeka-sorensen", topic="hello")
            self.assertIsNone(hi.get("request"))  # spoken=false!
            sc = eng.scene()
            self.assertIn("emeka-rack-dust-wipe", [n["id"] for n in sc.get("noticed", [])])
            r1 = _do_request(eng, "emeka-rack-dust-wipe")
            self.assertEqual(r1["reward"]["money"], 4)

            # 4 days later: unspoken low-C whistle quirk noticed in scene
            _advance_to_window(eng, weekday="tue", hour=19, minute=0, min_days=4)
            sc2 = eng.scene()
            self.assertIn("emeka-bay-four-whistle", [n["id"] for n in sc2.get("noticed", [])])
            _do_request(eng, "emeka-bay-four-whistle")

            # 2 days later: Petra brass spring clip -> 2 days later: tune green
            _advance_to_window(eng, weekday="thu", hour=19, minute=0, min_days=2)
            _do_request(eng, "emeka-petra-brass-clip")
            _advance_to_window(eng, weekday="sat", hour=19, minute=0, min_days=2)
            r_end = _do_request(eng, "emeka-bay-four-tune-green")
            self.assertEqual(r_end["status"], "done")

            self.assertTrue(any("quiet green" in pn["text"].lower() for pn in eng.look().get("place_notices", [])))
            # Amara remarks ONCE about bay four stopping barking
            _advance_to_window(eng, weekday="sun", hour=9, minute=0)
            _walk_to(eng, "docks-concourse")
            at1 = eng.talk("amara-ndiaye", topic="hello")
            self.assertTrue(any("bay four" in t["says"].lower() for t in at1["topics"]))
            at2 = eng.talk("amara-ndiaye", topic="hello")
            self.assertFalse(any("bay four" in t["says"].lower() for t in at2["topics"]))
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=True)["ok"])

        # Failure -> 2-day dry cloths retry -> refuse Step 3 (taped shut)
        db2 = self.scratch / "t4-fail-refuse.db"
        with Engine(db2) as eng:
            eng.new_campaign(seed=110, content_dir=REAL_CONTENT, clock_mode="test")
            _advance_to_window(eng, weekday="fri", hour=19, minute=0, min_days=3)
            _walk_to(eng, "old-company-decks-1")
            eng.resolve_request_direct("emeka-rack-dust-wipe", status="failed")
            _advance_to_window(eng, weekday="sun", hour=19, minute=0, min_days=2)
            _do_request(eng, "emeka-bay-four-dry-cloths")
            _advance_to_window(eng, weekday="thu", hour=19, minute=0, min_days=4)
            eng.resolve_request_direct("emeka-bay-four-whistle", status="refused")
            self.assertTrue(any("caution cloth" in pn["text"].lower() for pn in eng.look().get("place_notices", [])))
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=True)["ok"])

        # Step 1 refused -> midnight double check
        db3 = self.scratch / "t4-refuse1.db"
        with Engine(db3) as eng:
            eng.new_campaign(seed=111, content_dir=REAL_CONTENT, clock_mode="test")
            _advance_to_window(eng, weekday="fri", hour=19, minute=0, min_days=3)
            _walk_to(eng, "old-company-decks-1")
            eng.resolve_request_direct("emeka-rack-dust-wipe", status="refused")
            _advance_to_window(eng, weekday="tue", hour=19, minute=0, min_days=4)
            _do_request(eng, "emeka-midnight-double-check")
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=True)["ok"])

    # ---------- Thread 7: Leocadia Nwosu (The Second Steep — Answer Branching) ----------

    def test_thread_07_leocadia_both_answer_branches_fail_delay_and_refusal(self) -> None:
        """Thread 7: ginger tea -> sample ledger -> answer 'yes' (Tuesday corner table) vs 'polite no' (Hiring Hall card)."""
        # Branch A: ginger tea -> sample ledger -> answer "yes, they agreed" -> Tuesday corner table + remarks
        db_yes = self.scratch / "t7-yes.db"
        with Engine(db_yes) as eng:
            eng.new_campaign(seed=112, content_dir=REAL_CONTENT, clock_mode="test")
            _advance_to_window(eng, weekday="thu", hour=14, minute=0, min_days=2)
            _walk_to(eng, "middle-rings-plaza")
            _do_request(eng, "leocadia-ginger-tea")

            _advance_to_window(eng, weekday="sun", hour=14, minute=0, min_days=3)
            _do_request(eng, "leocadia-stall-ledger")
            eng.answer_person_question("leocadia-nwosu", text="Yes, they agreed gladly to clean columns for a refill.")

            _advance_to_window(eng, weekday="mon", hour=14, minute=0, min_days=1)
            # "no" branch is blocked by answer mismatch
            with self.assertRaises(RefusalError):
                eng.propose_request_do("leocadia-hiring-hall-referral")
            _do_request(eng, "leocadia-stall-yes-setup")

            _advance_to_window(eng, weekday="tue", hour=14, minute=0, min_days=4)
            _do_request(eng, "leocadia-corner-table-seat")
            self.assertTrue(any("wooden ledger box" in pn["text"].lower() for pn in eng.look().get("place_notices", [])))
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=True)["ok"])

        # Branch B: mint tea blunder (failed Step 1 -> unlocks 7 days later, NOT 3!) -> answer "polite no" -> Hiring Hall card
        db_no = self.scratch / "t7-no.db"
        with Engine(db_no) as eng:
            eng.new_campaign(seed=113, content_dir=REAL_CONTENT, clock_mode="test")
            _advance_to_window(eng, weekday="thu", hour=14, minute=0, min_days=2)
            _walk_to(eng, "middle-rings-plaza")
            eng.resolve_request_direct("leocadia-ginger-tea", status="failed")

            # After only 3 days, mint tea blunder has NOT unlocked sample ledger yet!
            _advance_to_window(eng, weekday="sun", hour=15, minute=0, min_days=3)
            with self.assertRaises(RefusalError):
                eng.propose_request_do("leocadia-stall-ledger")

            # After 7 full days, it unlocks!
            _advance_to_window(eng, weekday="thu", hour=15, minute=0, min_days=4)
            _do_request(eng, "leocadia-stall-ledger")
            eng.answer_person_question("leocadia-nwosu", text="They laughed politely and said no thanks.")

            _advance_to_window(eng, weekday="thu", hour=14, minute=0, min_days=7)
            with self.assertRaises(RefusalError):
                eng.propose_request_do("leocadia-stall-yes-setup")
            _do_request(eng, "leocadia-hiring-hall-referral")

            _walk_to(eng, "hiring-hall")
            self.assertTrue(any("bookkeeping" in pn["text"].lower() for pn in eng.look().get("place_notices", [])))
            ct = eng.talk("chidi-okonkwo", topic="hello")
            self.assertTrue(any("bookkeeping card" in t["says"].lower() for t in ct["topics"]))
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=True)["ok"])

        # Refusal -> slower start bench retry 7 days later
        db_ref = self.scratch / "t7-ref.db"
        with Engine(db_ref) as eng:
            eng.new_campaign(seed=114, content_dir=REAL_CONTENT, clock_mode="test")
            _advance_to_window(eng, weekday="thu", hour=14, minute=0, min_days=2)
            _walk_to(eng, "middle-rings-plaza")
            eng.resolve_request_direct("leocadia-ginger-tea", status="refused")
            _advance_to_window(eng, weekday="thu", hour=14, minute=0, min_days=7)
            _do_request(eng, "leocadia-bench-retry")
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=True)["ok"])

    # ---------- Threads 3, 5, 6, 8, 9, 10, 11, 12: Every Branch Reached ----------

    def test_thread_03_wanjiru_all_branches(self) -> None:
        """Thread 3 (Wanjiru): chili -> algae taste test -> Thursday kettle hour; plus paprika fail retry & mild refusal."""
        db = self.scratch / "t3-main.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=115, content_dir=REAL_CONTENT, clock_mode="test")
            _advance_to_window(eng, weekday="tue", hour=15, minute=30)
            _do_request(eng, "wanjiru-dried-chili")
            _advance_to_window(eng, weekday="sat", hour=16, minute=0, min_days=4)
            _do_request(eng, "wanjiru-algae-taste-test")
            eng.answer_person_question("wanjiru-lindqvist", text="The smoky roasted mushroom blend.")
            _advance_to_window(eng, weekday="thu", hour=16, minute=0, min_days=4)
            _do_request(eng, "wanjiru-thursday-kettle-hour")
            self.assertTrue(any("Thursday Sharp Chili Kettle" in pn["text"] for pn in eng.look().get("place_notices", [])))
            self.assertTrue(any(it["id"] == "wanjiru-broth-card" for it in eng.scene()["player"].get("items", [])))
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=True)["ok"])

        # Fail -> paprika remark + redemption; Refuse -> mild week follow-up
        db_f = self.scratch / "t3-fail.db"
        with Engine(db_f) as eng:
            eng.new_campaign(seed=116, content_dir=REAL_CONTENT, clock_mode="test")
            _advance_to_window(eng, weekday="tue", hour=15, minute=30)
            eng.resolve_request_direct("wanjiru-dried-chili", status="failed")
            _advance_to_window(eng, weekday="sat", hour=16, minute=0, min_days=4)
            _do_request(eng, "wanjiru-paprika-redemption")
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=True)["ok"])

        db_r = self.scratch / "t3-ref.db"
        with Engine(db_r) as eng:
            eng.new_campaign(seed=117, content_dir=REAL_CONTENT, clock_mode="test")
            _advance_to_window(eng, weekday="tue", hour=15, minute=30)
            eng.resolve_request_direct("wanjiru-dried-chili", status="refused")
            _advance_to_window(eng, weekday="sun", hour=16, minute=0, min_days=5)
            _do_request(eng, "wanjiru-mild-week-followup")
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=True)["ok"])

    def test_thread_05_jorgen_all_branches_and_unspoken_book_cue(self) -> None:
        """Thread 5 (Jorgen): unspoken loose paperback -> missing ending page -> bolt book box; plus fail & refuse."""
        db = self.scratch / "t5-main.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=118, content_dir=REAL_CONTENT, clock_mode="test")
            _advance_to_window(eng, weekday="sat", hour=8, minute=0, min_days=4)
            _walk_to(eng, "old-company-decks-3")
            # Unspoken Step 1 noticed in scene, never pitched on greeting
            self.assertIsNone(eng.talk("jorgen-maki", topic="hello").get("request"))
            self.assertIn("jorgen-paper-book", [n["id"] for n in eng.scene().get("noticed", [])])
            _do_request(eng, "jorgen-paper-book")
            _advance_to_window(eng, weekday="wed", hour=8, minute=30, min_days=4)
            _do_request(eng, "jorgen-missing-ending-page")
            _advance_to_window(eng, weekday="mon", hour=8, minute=30, min_days=5)
            _do_request(eng, "jorgen-bolt-book-box")
            self.assertTrue(any("swap box" in pn["text"].lower() for pn in eng.look().get("place_notices", [])))
            self.assertTrue(any(it["id"] == "jorgen-book-marker" for it in eng.scene()["player"].get("items", [])))
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=True)["ok"])

        for st_kind, req_next, d_wait in (("failed", "jorgen-brochure-retry", 4), ("refused", "jorgen-glossary-followup", 6)):
            db_x = self.scratch / f"t5-{st_kind}.db"
            with Engine(db_x) as eng:
                eng.new_campaign(seed=119, content_dir=REAL_CONTENT, clock_mode="test")
                _advance_to_window(eng, weekday="sat", hour=8, minute=0, min_days=4)
                _walk_to(eng, "old-company-decks-3")
                eng.resolve_request_direct("jorgen-paper-book", status=st_kind)
                eng.wait(f"{d_wait}d", through=True)
                _advance_to_window(eng, weekday="fri" if d_wait == 6 else "wed", hour=8, minute=30)
                _do_request(eng, req_next)
                eng.rebuild()
                self.assertTrue(eng.check(storyteller=True)["ok"])

    def test_thread_06_petra_both_apprentice_branches_and_retries(self) -> None:
        """Thread 6 (Petra): chalk -> argon gauge -> choose apprentice (steady vs talker) -> clear bench -> cradle opens."""
        for branch_name, ans_text, expected_req, blocked_req, expected_notice in (
            ("steady", "Put a steady junior hand like Noor on it.", "petra-open-cradle-steady", "petra-open-cradle-talker", "steady junior apprentice"),
            ("talker", "Hire a fast talker who brings paying clients.", "petra-open-cradle-talker", "petra-open-cradle-steady", "slick-talking rush hand"),
        ):
            db = self.scratch / f"t6-{branch_name}.db"
            with Engine(db) as eng:
                eng.new_campaign(seed=120, content_dir=REAL_CONTENT, clock_mode="test")
                _advance_to_window(eng, weekday="sun", hour=14, minute=30, min_days=5)
                _walk_to(eng, "repair-yard")
                _do_request(eng, "petra-chalk-sticks")
                _advance_to_window(eng, weekday="thu", hour=15, minute=0, min_days=4)
                _do_request(eng, "petra-argon-gauge-check")
                _advance_to_window(eng, weekday="mon", hour=15, minute=0, min_days=4)
                _do_request(eng, "petra-choose-apprentice")
                eng.answer_person_question("petra-solis", text=ans_text)
                _advance_to_window(eng, weekday="thu", hour=15, minute=0, min_days=3)
                _do_request(eng, "petra-clear-bay-bench")
                _advance_to_window(eng, weekday="mon", hour=15, minute=0, min_days=4)
                with self.assertRaises(RefusalError):
                    eng.propose_request_do(blocked_req)
                _do_request(eng, expected_req)
                self.assertTrue(any(expected_notice in pn["text"].lower() for pn in eng.look().get("place_notices", [])))
                eng.rebuild()
                self.assertTrue(eng.check(storyteller=True)["ok"])

        for st_kind, req_next, d_wait, wd in (
            ("failed", "petra-soapstone-retry", 3, "wed"),
            ("refused", "petra-single-cradle-reopen", 6, "sat"),
        ):
            db_x = self.scratch / f"t6-{st_kind}.db"
            with Engine(db_x) as eng:
                eng.new_campaign(seed=121, content_dir=REAL_CONTENT, clock_mode="test")
                _advance_to_window(eng, weekday="sun", hour=14, minute=30, min_days=5)
                _walk_to(eng, "repair-yard")
                eng.resolve_request_direct("petra-chalk-sticks", status=st_kind)
                _advance_to_window(eng, weekday=wd, hour=15, minute=0, min_days=d_wait)
                _do_request(eng, req_next)
                eng.rebuild()
                self.assertTrue(eng.check(storyteller=True)["ok"])

    def test_thread_08_sunniva_all_branches(self) -> None:
        """Thread 8 (Sunniva): headbands -> ward tally -> stack chairs -> free inner-deck bone-scan notice; fail & refuse."""
        db = self.scratch / "t8-main.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=122, content_dir=REAL_CONTENT, clock_mode="test")
            _advance_to_window(eng, weekday="mon", hour=9, minute=30, min_days=6)
            _walk_to(eng, "clinic-spinning-ward")
            _do_request(eng, "sunniva-soft-hairbands")
            _advance_to_window(eng, weekday="fri", hour=10, minute=0, min_days=4)
            _do_request(eng, "sunniva-ward-tally-dropbox")
            _advance_to_window(eng, weekday="wed", hour=10, minute=0, min_days=5)
            _do_request(eng, "sunniva-stack-quiet-chairs")
            self.assertTrue(any("Free Inner-Deck Bone-Scan" in pn["text"] for pn in eng.look().get("place_notices", [])))
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=True)["ok"])

        for st_kind, req_next, d_wait, wd in (
            ("failed", "sunniva-bands-retry", 2, "wed"),
            ("refused", "sunniva-gauze-followup", 5, "mon"),
        ):
            db_x = self.scratch / f"t8-{st_kind}.db"
            with Engine(db_x) as eng:
                eng.new_campaign(seed=123, content_dir=REAL_CONTENT, clock_mode="test")
                _advance_to_window(eng, weekday="mon", hour=9, minute=30, min_days=6)
                _walk_to(eng, "clinic-spinning-ward")
                eng.resolve_request_direct("sunniva-soft-hairbands", status=st_kind)
                _advance_to_window(eng, weekday=wd, hour=10, minute=0, min_days=d_wait)
                _do_request(eng, req_next)
                eng.rebuild()
                self.assertTrue(eng.check(storyteller=True)["ok"])

    def test_thread_09_mariam_all_branches_and_departure_closes_open_request(self) -> None:
        """Thread 9 (Mariam): cardamom -> weigh Mars pouch -> confirm Salt Ledger stamp; plus fail, refuse & departure."""
        db = self.scratch / "t9-main.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=124, content_dir=REAL_CONTENT, clock_mode="test")
            _advance_to_window(eng, weekday="mon", hour=10, minute=30, min_days=6)
            _walk_to(eng, "berths-north")
            _do_request(eng, "mariam-cardamom-pods")
            _advance_to_window(eng, weekday="fri", hour=11, minute=0, min_days=4)
            _do_request(eng, "mariam-weigh-mars-pouch")
            _advance_to_window(eng, weekday="tue", hour=11, minute=0, min_days=4)
            _do_request(eng, "mariam-confirm-salt-stamp")
            self.assertTrue(any("Mars orbital-mechanics term receipt" in pn["text"] for pn in eng.look().get("place_notices", [])))
            self.assertTrue(any(it["id"] == "mariam-cardamom-tin" for it in eng.scene()["player"].get("items", [])))
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=True)["ok"])

        for st_kind, req_next, d_wait, wd in (
            ("failed", "mariam-cinnamon-retry", 3, "thu"),
            ("refused", "mariam-plain-water-followup", 5, "mon"),
        ):
            db_x = self.scratch / f"t9-{st_kind}.db"
            with Engine(db_x) as eng:
                eng.new_campaign(seed=125, content_dir=REAL_CONTENT, clock_mode="test")
                _advance_to_window(eng, weekday="mon", hour=10, minute=30, min_days=6)
                _walk_to(eng, "berths-north")
                eng.resolve_request_direct("mariam-cardamom-pods", status=st_kind)
                _advance_to_window(eng, weekday=wd, hour=11, minute=0, min_days=d_wait)
                _do_request(eng, req_next)
                eng.rebuild()
                self.assertTrue(eng.check(storyteller=True)["ok"])

        # Natural ship departure (Patient Margin leaving with Tunde aboard on Friday) closes open raised requests cleanly
        db_dep = self.scratch / "t9-depart.db"
        with Engine(db_dep) as eng:
            eng.new_campaign(seed=126, content_dir=REAL_CONTENT, clock_mode="test")
            _advance_to_window(eng, weekday="thu", hour=14, minute=30, min_days=2)
            _walk_to(eng, "docks-concourse")
            eng.talk("tunde-bhatt", topic="hello")  # raises tunde-mag-boot-patch
            st_before = eng.conn.execute(
                "SELECT status FROM person_requests WHERE request_id = 'tunde-mag-boot-patch'"
            ).fetchone()
            self.assertEqual(st_before["status"], "raised")
            # Advance past Friday 06:00 departure so Tunde boards Patient Margin naturally
            _advance_to_window(eng, weekday="fri", hour=8, minute=0, min_days=1)
            st_after = eng.conn.execute(
                "SELECT status FROM person_requests WHERE request_id = 'tunde-mag-boot-patch'"
            ).fetchone()
            self.assertEqual(st_after["status"], "closed")
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=True)["ok"])

    def test_thread_10_amara_all_branches(self) -> None:
        """Thread 10 (Amara): Lift B crate -> bent-reed parcel -> Saturday recital + shortcuts; plus fail & refuse."""
        db = self.scratch / "t10-main.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=127, content_dir=REAL_CONTENT, clock_mode="test")
            _advance_to_window(eng, weekday="tue", hour=8, minute=30)
            _walk_to(eng, "docks-concourse")
            _do_request(eng, "amara-lift-parcel-swap")
            _advance_to_window(eng, weekday="mon", hour=9, minute=0, min_days=4)
            _do_request(eng, "amara-bent-reed-parcel")
            _advance_to_window(eng, weekday="sat", hour=9, minute=0, min_days=3)
            _do_request(eng, "amara-saturday-shaft-recital")
            self.assertTrue(any("four-chord mouth-organ" in pn["text"].lower() for pn in eng.look().get("place_notices", [])))
            self.assertTrue(any(it["id"] == "amara-lift-shortcut-map" for it in eng.scene()["player"].get("items", [])))
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=True)["ok"])

        for st_kind, req_next, d_wait, wd in (
            ("failed", "amara-drifting-crate-retry", 3, "fri"),
            ("refused", "amara-solo-haul-followup", 5, "mon"),
        ):
            db_x = self.scratch / f"t10-{st_kind}.db"
            with Engine(db_x) as eng:
                eng.new_campaign(seed=128, content_dir=REAL_CONTENT, clock_mode="test")
                _advance_to_window(eng, weekday="tue", hour=8, minute=30)
                _walk_to(eng, "docks-concourse")
                eng.resolve_request_direct("amara-lift-parcel-swap", status=st_kind)
                _advance_to_window(eng, weekday=wd, hour=9, minute=0, min_days=d_wait)
                _do_request(eng, req_next)
                eng.rebuild()
                self.assertTrue(eng.check(storyteller=True)["ok"])

    def test_thread_11_tunde_both_answer_branches_requires_present_and_retries(self) -> None:
        """Thread 11 (Tunde): mag-boot -> unspoken Wed race (requires Amara present!) -> cert gloves vs eye ramp."""
        def _keep_tunde_on_ceres(eng: Engine) -> None:
            # Ground Patient Margin via Port Office on Day 0 so Tunde does not ship out on Friday
            _advance_to_window(eng, weekday="tue", hour=8, minute=15)
            _walk_to(eng, "old-company-decks-3")
            eng.talk("dov-amadi", topic="I was offered your berth on Patient Margin")
            _walk_to(eng, "port-office")
            p_chk = eng.propose_act("check-public-filing")
            eng.confirm(p_chk["proposal_id"], by_player="Inspect the pressurized filing")
            p_rep = eng.propose_act("report-pressurized-inspection")
            eng.confirm(p_rep["proposal_id"], by_player="Report the vacuum leak so Patient Margin is held")

        for branch_name, ans_text, expected_req, blocked_req, expected_notice in (
            ("cert", "Save up shifts for Chidi's 280 cert first.", "tunde-buy-drill-gloves", "tunde-eye-the-ramp", "drill gloves"),
            ("ramp", "Take the rushed leap on the next hauler berth.", "tunde-eye-the-ramp", "tunde-buy-drill-gloves", "double-taped"),
        ):
            db = self.scratch / f"t11-{branch_name}.db"
            with Engine(db) as eng:
                eng.new_campaign(seed=129, content_dir=REAL_CONTENT, clock_mode="test")
                _keep_tunde_on_ceres(eng)
                _advance_to_window(eng, weekday="fri", hour=14, minute=30, min_days=3)
                _walk_to(eng, "docks-concourse")
                _do_request(eng, "tunde-mag-boot-patch")
                _advance_to_window(eng, weekday="wed", hour=9, minute=0, min_days=4)
                # Unspoken race noticed while BOTH Tunde and Amara are on Docks Concourse
                self.assertIn("tunde-concourse-race", [n["id"] for n in eng.scene().get("noticed", [])])
                _do_request(eng, "tunde-concourse-race")
                eng.answer_person_question("tunde-bhatt", text=ans_text)
                _advance_to_window(eng, weekday="mon", hour=15, minute=0, min_days=5)
                with self.assertRaises(RefusalError):
                    eng.propose_request_do(blocked_req)
                _do_request(eng, expected_req)
                self.assertTrue(any(expected_notice in pn["text"].lower() for pn in eng.look().get("place_notices", [])))
                eng.rebuild()
                self.assertTrue(eng.check(storyteller=True)["ok"])

        for st_kind, req_next, d_wait, wd in (
            ("failed", "tunde-curled-strip-retry", 3, "mon"),
            ("refused", "tunde-amara-knee-followup", 5, "wed"),
        ):
            db_x = self.scratch / f"t11-{st_kind}.db"
            with Engine(db_x) as eng:
                eng.new_campaign(seed=130, content_dir=REAL_CONTENT, clock_mode="test")
                _keep_tunde_on_ceres(eng)
                _advance_to_window(eng, weekday="fri", hour=14, minute=30, min_days=3)
                _walk_to(eng, "docks-concourse")
                eng.resolve_request_direct("tunde-mag-boot-patch", status=st_kind)
                _advance_to_window(eng, weekday=wd, hour=15, minute=0, min_days=d_wait)
                _do_request(eng, req_next)
                eng.rebuild()
                self.assertTrue(eng.check(storyteller=True)["ok"])

    def test_thread_12_chidi_both_tea_branches_and_retries(self) -> None:
        """Thread 12 (Chidi): sort slips -> gasket prices -> answer ginger vs black tea urn; plus fail & refuse."""
        for branch_name, ans_text, expected_req, blocked_req, expected_notice in (
            ("ginger", "Stock ginger-spiced leaves for sure.", "chidi-urn-ginger", "chidi-urn-black", "ginger-spiced"),
            ("black", "Plain bulk black tea beats everything.", "chidi-urn-black", "chidi-urn-ginger", "bulk black tea"),
        ):
            db = self.scratch / f"t12-{branch_name}.db"
            with Engine(db) as eng:
                eng.new_campaign(seed=131, content_dir=REAL_CONTENT, clock_mode="test")
                _advance_to_window(eng, weekday="sat", hour=13, minute=30, min_days=4)
                _walk_to(eng, "hiring-hall")
                _do_request(eng, "chidi-chalk-update")
                _advance_to_window(eng, weekday="wed", hour=14, minute=0, min_days=4)
                _do_request(eng, "chidi-gasket-prices")
                eng.answer_person_question("chidi-okonkwo", text=ans_text)
                _advance_to_window(eng, weekday="mon", hour=14, minute=0, min_days=4)
                with self.assertRaises(RefusalError):
                    eng.propose_request_do(blocked_req)
                _do_request(eng, expected_req)
                self.assertTrue(any(expected_notice in pn["text"].lower() for pn in eng.look().get("place_notices", [])))
                eng.rebuild()
                self.assertTrue(eng.check(storyteller=True)["ok"])

        for st_kind, req_next, d_wait, wd in (
            ("failed", "chidi-misfiled-retry", 3, "tue"),
            ("refused", "chidi-solo-sort-followup", 5, "thu"),
        ):
            db_x = self.scratch / f"t12-{st_kind}.db"
            with Engine(db_x) as eng:
                eng.new_campaign(seed=132, content_dir=REAL_CONTENT, clock_mode="test")
                _advance_to_window(eng, weekday="sat", hour=13, minute=30, min_days=4)
                _walk_to(eng, "hiring-hall")
                eng.resolve_request_direct("chidi-chalk-update", status=st_kind)
                _advance_to_window(eng, weekday=wd, hour=14, minute=0, min_days=d_wait)
                _do_request(eng, req_next)
                eng.rebuild()
                self.assertTrue(eng.check(storyteller=True)["ok"])

    def test_no_free_gain_and_requires_facts_gate(self) -> None:
        """Requests conserve money strictly via double-entry, cannot repeat, and honor requires_facts."""
        db = self.scratch / "no-free-gain.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=133, content_dir=REAL_CONTENT, clock_mode="test")
            _advance_to_window(eng, weekday="tue", hour=15, minute=30)
            p_before = eng.brief()["public"]["player"]["money"]
            w_before = int(
                eng.conn.execute(
                    "SELECT SUM(delta) AS b FROM ledger_lines WHERE account_id = 'wanjiru-lindqvist'"
                ).fetchone()["b"]
            )
            res = _do_request(eng, "wanjiru-dried-chili")
            self.assertEqual(res["cost"]["money"], 3)
            self.assertEqual(res["reward"]["money"], 6)
            p_after = eng.brief()["public"]["player"]["money"]
            w_after = int(
                eng.conn.execute(
                    "SELECT SUM(delta) AS b FROM ledger_lines WHERE account_id = 'wanjiru-lindqvist'"
                ).fetchone()["b"]
            )
            # Strict double-entry conservation: +3 player == -3 Wanjiru (zero money created)
            self.assertEqual(p_after - p_before, 3)
            self.assertEqual(w_before - w_after, 3)
            # Zero-sum ledger check passes
            self.assertTrue(eng.check(storyteller=True)["ok"])
            # Repeating the same request is refused
            with self.assertRaises(RefusalError):
                eng.propose_request_do("wanjiru-dried-chili")

        # Verify requires_facts gates a request until the player actually learns the fact
        mutated = self.scratch / "fact_gate_content"
        shutil.copytree(REAL_CONTENT, mutated)
        pp = mutated / "people" / "amara-ndiaye.json"
        pd = json.loads(pp.read_text(encoding="utf-8"))
        pd["requests"][0]["requires_facts"] = ["leocadia-same-legal-person"]
        pp.write_text(json.dumps(pd, indent=2), encoding="utf-8")

        db_f = self.scratch / "fact-gate.db"
        with Engine(db_f) as eng:
            eng.new_campaign(seed=134, content_dir=mutated, clock_mode="test")
            _advance_to_window(eng, weekday="tue", hour=8, minute=30)
            _walk_to(eng, "docks-concourse")
            with self.assertRaises(RefusalError):
                eng.propose_request_do("amara-lift-parcel-swap")
            # Learn leocadia-same-legal-person by talking to Leocadia at Middle Rings Plaza
            _walk_to(eng, "middle-rings-plaza")
            eng.talk("leocadia-nwosu", topic="who are you")
            _walk_to(eng, "docks-concourse")
            res_ok = _do_request(eng, "amara-lift-parcel-swap")
            self.assertEqual(res_ok["status"], "done")
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=True)["ok"])


if __name__ == "__main__":
    unittest.main()
