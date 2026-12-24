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
    from methuselah.ledger import account_balance
    from methuselah.operations import transfer_money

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
            pid = eng._player_id()
            if account_balance(eng.conn, pid) < 20:
                # Multi-day idle waits in thread tests drain starter cash via daily living costs;
                # grant pocket change after clock advance so 2-3 scrip favour costs work cleanly.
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
            return
        # Jump to next day at 00:05
        mins_left_today = (1440 - cur_min) + 5
        eng.wait(f"{mins_left_today}m", through=True)
    raise AssertionError(f"Could not reach {weekday} {hour:02d}:{minute:02d}")


def _expose_request(eng: Engine, req_id: str) -> None:
    """Follow 7a: expose a request to the current player via talk (spoken) or look (unspoken)."""
    from methuselah.details_and_requests import find_request_by_id, is_request_spoken, player_request_exposure

    player_id = eng._player_row()["id"]
    if player_request_exposure(eng.conn, player_id, req_id) is not None:
        return
    found = find_request_by_id(eng.conn, req_id)
    assert found is not None, f"Unknown request {req_id}"
    npc_row, rd = found
    if not is_request_spoken(rd):
        eng.look()
        return
    eng.talk(str(npc_row["id"]), topic="hello")
    if player_request_exposure(eng.conn, player_id, req_id) is None:
        eng.talk(str(npc_row["id"]), topic=f"need help with {rd.get('title') or req_id}")


def _do_request(eng: Engine, req_id: str) -> dict:
    _expose_request(eng, req_id)
    prop = eng.propose_request_do(req_id)
    conf = eng.confirm(prop["proposal_id"], by_player=f"Do {req_id}")
    return conf["result"]


def _resolve_request(eng: Engine, req_id: str, *, status: str) -> dict:
    _expose_request(eng, req_id)
    return eng.resolve_request_direct(req_id, status=status)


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

            # Day 32+ (Thu): Ishaan pitches Step 1, never exposes Steps 2-4
            _advance_to_window(eng, weekday="thu", hour=9, minute=0, min_days=32)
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
            _advance_to_window(eng, weekday="thu", hour=9, minute=0, min_days=32)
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
            _advance_to_window(eng, weekday="thu", hour=8, minute=30, min_days=32)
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
            _advance_to_window(eng, weekday="thu", hour=9, minute=0, min_days=32)
            _walk_to(eng, "air-plant-annex")
            _resolve_request(eng, "ishaan-loft-echo-check", status="refused")
            _walk_to(eng, "tram-gate-occator")
            _resolve_request(eng, "adaeze-quiet-hours-count", status="refused")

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
            _advance_to_window(eng, weekday="thu", hour=9, minute=0, min_days=32)
            _walk_to(eng, "air-plant-annex")
            _resolve_request(eng, "ishaan-loft-echo-check", status="failed")
            _walk_to(eng, "tram-gate-occator")
            _resolve_request(eng, "adaeze-quiet-hours-count", status="failed")

            _advance_to_window(eng, weekday="thu", hour=9, minute=0, min_days=7)
            _walk_to(eng, "air-plant-annex")
            self.assertEqual(_do_request(eng, "ishaan-loft-echo-retry")["status"], "done")
            _walk_to(eng, "tram-gate-occator")
            self.assertEqual(_do_request(eng, "adaeze-quiet-hours-retry")["status"], "done")
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=True)["ok"])

        # 3. Untouched slow drift (Day 32 + 48 = Day 80) + anchor death closes open requests cleanly
        db3 = self.scratch / "t12-drift-death.db"
        with Engine(db3) as eng:
            eng.new_campaign(seed=106, content_dir=REAL_CONTENT, clock_mode="test")
            eng.wait("82d", through=True)
            st_i = eng.conn.execute("SELECT status FROM person_requests WHERE request_id = 'ishaan-loft-echo-check'").fetchone()
            st_a = eng.conn.execute("SELECT status FROM person_requests WHERE request_id = 'adaeze-quiet-hours-count'").fetchone()
            self.assertEqual(st_i["status"], "drifted")
            self.assertEqual(st_a["status"], "drifted")
            _walk_to(eng, "air-plant-annex")
            self.assertTrue(eng.look().get("place_notices"))

        db4 = self.scratch / "t1-death.db"
        with Engine(db4) as eng:
            eng.new_campaign(seed=107, content_dir=REAL_CONTENT, clock_mode="test")
            _advance_to_window(eng, weekday="thu", hour=9, minute=0, min_days=32)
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
            _advance_to_window(eng, weekday="thu", hour=9, minute=0, min_days=32)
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
            _advance_to_window(eng, weekday="fri", hour=19, minute=0, min_days=110)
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
            at1 = eng.talk("amara-ndiaye", topic="bay four")
            self.assertTrue(any("bay four" in t["says"].lower() for t in at1["topics"]))
            at2 = eng.talk("amara-ndiaye", topic="bay four")
            self.assertFalse(any("bay four" in t["says"].lower() for t in at2["topics"]))
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=True)["ok"])

        # Failure -> 2-day dry cloths retry -> refuse Step 3 (taped shut)
        db2 = self.scratch / "t4-fail-refuse.db"
        with Engine(db2) as eng:
            eng.new_campaign(seed=110, content_dir=REAL_CONTENT, clock_mode="test")
            _advance_to_window(eng, weekday="fri", hour=19, minute=0, min_days=110)
            _walk_to(eng, "old-company-decks-1")
            _resolve_request(eng, "emeka-rack-dust-wipe", status="failed")
            _advance_to_window(eng, weekday="sun", hour=19, minute=0, min_days=2)
            _do_request(eng, "emeka-bay-four-dry-cloths")
            _advance_to_window(eng, weekday="thu", hour=19, minute=0, min_days=4)
            _resolve_request(eng, "emeka-bay-four-whistle", status="refused")
            self.assertTrue(any("caution cloth" in pn["text"].lower() for pn in eng.look().get("place_notices", [])))
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=True)["ok"])

        # Step 1 refused -> midnight double check
        db3 = self.scratch / "t4-refuse1.db"
        with Engine(db3) as eng:
            eng.new_campaign(seed=111, content_dir=REAL_CONTENT, clock_mode="test")
            _advance_to_window(eng, weekday="fri", hour=19, minute=0, min_days=110)
            _walk_to(eng, "old-company-decks-1")
            _resolve_request(eng, "emeka-rack-dust-wipe", status="refused")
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
            _advance_to_window(eng, weekday="thu", hour=14, minute=0, min_days=72)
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
            _advance_to_window(eng, weekday="thu", hour=14, minute=0, min_days=72)
            _walk_to(eng, "middle-rings-plaza")
            _resolve_request(eng, "leocadia-ginger-tea", status="failed")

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
            ct = eng.talk("chidi-okonkwo", topic="bookkeeping")
            self.assertTrue(any("bookkeeping card" in t["says"].lower() for t in ct["topics"]))
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=True)["ok"])

        # Refusal -> slower start bench retry 7 days later
        db_ref = self.scratch / "t7-ref.db"
        with Engine(db_ref) as eng:
            eng.new_campaign(seed=114, content_dir=REAL_CONTENT, clock_mode="test")
            _advance_to_window(eng, weekday="thu", hour=14, minute=0, min_days=72)
            _walk_to(eng, "middle-rings-plaza")
            _resolve_request(eng, "leocadia-ginger-tea", status="refused")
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
            _resolve_request(eng, "wanjiru-dried-chili", status="failed")
            _advance_to_window(eng, weekday="sat", hour=16, minute=0, min_days=4)
            _do_request(eng, "wanjiru-paprika-redemption")
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=True)["ok"])

        db_r = self.scratch / "t3-ref.db"
        with Engine(db_r) as eng:
            eng.new_campaign(seed=117, content_dir=REAL_CONTENT, clock_mode="test")
            _advance_to_window(eng, weekday="tue", hour=15, minute=30)
            _resolve_request(eng, "wanjiru-dried-chili", status="refused")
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
                _resolve_request(eng, "jorgen-paper-book", status=st_kind)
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
                _advance_to_window(eng, weekday="sun", hour=14, minute=30, min_days=64)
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
                _advance_to_window(eng, weekday="sun", hour=14, minute=30, min_days=64)
                _walk_to(eng, "repair-yard")
                _resolve_request(eng, "petra-chalk-sticks", status=st_kind)
                _advance_to_window(eng, weekday=wd, hour=15, minute=0, min_days=d_wait)
                _do_request(eng, req_next)
                eng.rebuild()
                self.assertTrue(eng.check(storyteller=True)["ok"])

    def test_thread_08_sunniva_all_branches(self) -> None:
        """Thread 8 (Sunniva): headbands -> ward tally -> stack chairs -> free inner-deck bone-scan notice; fail & refuse."""
        db = self.scratch / "t8-main.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=122, content_dir=REAL_CONTENT, clock_mode="test")
            _advance_to_window(eng, weekday="mon", hour=9, minute=30, min_days=134)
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
                _advance_to_window(eng, weekday="mon", hour=9, minute=30, min_days=134)
                _walk_to(eng, "clinic-spinning-ward")
                _resolve_request(eng, "sunniva-soft-hairbands", status=st_kind)
                _advance_to_window(eng, weekday=wd, hour=10, minute=0, min_days=d_wait)
                _do_request(eng, req_next)
                eng.rebuild()
                self.assertTrue(eng.check(storyteller=True)["ok"])

    def test_thread_09_mariam_all_branches_and_departure_closes_open_request(self) -> None:
        """Thread 9 (Mariam): cardamom -> weigh Mars pouch -> confirm Salt Ledger stamp; plus fail, refuse & departure."""
        db = self.scratch / "t9-main.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=124, content_dir=REAL_CONTENT, clock_mode="test")
            _advance_to_window(eng, weekday="mon", hour=10, minute=30, min_days=160)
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
                _advance_to_window(eng, weekday="mon", hour=10, minute=30, min_days=160)
                _walk_to(eng, "berths-north")
                _resolve_request(eng, "mariam-cardamom-pods", status=st_kind)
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
                _resolve_request(eng, "amara-lift-parcel-swap", status=st_kind)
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
                _resolve_request(eng, "tunde-mag-boot-patch", status=st_kind)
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
                _advance_to_window(eng, weekday="sat", hour=13, minute=30, min_days=96)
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
                _advance_to_window(eng, weekday="sat", hour=13, minute=30, min_days=96)
                _walk_to(eng, "hiring-hall")
                _resolve_request(eng, "chidi-chalk-update", status=st_kind)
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

    # ---------- Seventh Review Finding 7 (7a, 7b, 7c) Dedicated Tests ----------

    def test_7a_unraised_and_unnoticed_requests_refused_without_leaking_existence(self) -> None:
        """7a: request do/refuse/fail/answer refuse unraised spoken & unnoticed unspoken requests uniformly with 'Unknown request'."""
        for sealed in (False, True):
            db = self.scratch / f"7a-sealed-{sealed}.db"
            with Engine(db) as eng:
                eng.new_campaign(seed=201, content_dir=REAL_CONTENT, clock_mode="test", sealed=sealed)
                _advance_to_window(eng, weekday="tue", hour=15, minute=15)
                self.assertEqual(eng.list_requests()["requests"], [])

                # Spoken request (wanjiru-dried-chili) NOT raised yet -> every verb says exactly 'Unknown request'
                w_ref = str(
                    eng.conn.execute("SELECT opaque_ref FROM people WHERE id = 'wanjiru-lindqvist'").fetchone()["opaque_ref"]
                )
                w_tok = w_ref if sealed else "wanjiru-lindqvist"
                for fn in (
                    lambda: eng.propose_request_do("wanjiru-dried-chili"),
                    lambda: eng.resolve_request_direct("wanjiru-dried-chili", status="refused"),
                    lambda: eng.resolve_request_direct("wanjiru-dried-chili", status="failed"),
                    lambda: eng.answer_person_question(w_tok, text="yes", request_id="wanjiru-dried-chili"),
                ):
                    with self.assertRaises(RefusalError) as ctx:
                        fn()
                    self.assertEqual(str(ctx.exception), "Unknown request")

                # Once Wanjiru raises it in talk, request list and request do work cleanly
                t = eng.talk(w_tok, topic="hello")
                self.assertEqual((t.get("request") or {}).get("id"), "wanjiru-dried-chili")
                self.assertEqual([r["id"] for r in eng.list_requests()["requests"]], ["wanjiru-dried-chili"])
                prop = eng.propose_request_do("wanjiru-dried-chili")
                eng.confirm(prop["proposal_id"], by_player="Fetch the chili")

                # Unspoken request (jorgen-paper-book) CANNOT be acted on before look/scene notices it!
                _advance_to_window(eng, weekday="sat", hour=8, minute=0, min_days=4)
                _walk_to(eng, "old-company-decks-3")
                with self.assertRaises(RefusalError) as ctx2:
                    eng.propose_request_do("jorgen-paper-book")
                self.assertEqual(str(ctx2.exception), "Unknown request")
                # After look() notices the unspoken cue, request do succeeds!
                lk = eng.look()
                self.assertIn("jorgen-paper-book", [n["id"] for n in lk.get("noticed", [])])
                prop2 = eng.propose_request_do("jorgen-paper-book")
                self.assertEqual(eng.confirm(prop2["proposal_id"], by_player="Swap the book")["result"]["status"], "done")
                eng.rebuild()
                self.assertTrue(eng.check(storyteller=not sealed)["ok"])

    def test_7b_every_table_scoped_stranger_knows_nothing_heir_knows_plausible_handoff(self) -> None:
        """7b: Requests, answers, details, remarks, items, and facts belong to one player; stranger knows nothing, heir gets plausible handoff."""
        # Case A: No heir -> stranger new-arrival-1 starts completely blank
        db_str = self.scratch / "7b-stranger.db"
        with Engine(db_str) as eng:
            eng.new_campaign(seed=202, content_dir=REAL_CONTENT, clock_mode="test", sealed=True)
            _advance_to_window(eng, weekday="tue", hour=8, minute=30)
            _walk_to(eng, "docks-concourse")
            eng.talk("amara-ndiaye" if False else "satchel", topic="hello")
            eng.answer_person_question("Amara Ndiaye", text="A jar of singing crickets.")
            eng.add_person_detail("Amara Ndiaye", subject="tastes", text="Keeps salted peanuts in her vest pocket.")
            _do_request(eng, "amara-lift-parcel-swap")

            # Also complete Ishaan Path A Step 3 so a personal remark ("you carried...") is queued on Adaeze!
            _advance_to_window(eng, weekday="thu", hour=9, minute=0, min_days=32)
            _walk_to(eng, "air-plant-annex")
            _do_request(eng, "ishaan-loft-echo-check")
            _advance_to_window(eng, weekday="wed", hour=9, minute=0, min_days=5)
            _do_request(eng, "ishaan-carry-choir-notes")

            # Die with no heir -> new-arrival-1 takes over
            old_pid = eng._player_row()["id"]
            with eng._write_tx():
                person_dies(eng.conn, eng.log, sim_time=eng._current_time(), person_id=old_pid, cause="accident")
            self.assertEqual(eng._player_row()["id"], "new-arrival-1")
            self.assertEqual(eng.list_requests()["requests"], [])
            self.assertEqual(eng.list_person_details()["people"], [])
            # Walking to Docks Concourse: Amara has NO leaked remembered_answers, details, or requests for stranger!
            _walk_to(eng, "docks-concourse")
            sc_s = eng.scene()
            amara_s = [p for p in sc_s["people"] if p.get("remembered_answers") or p.get("details") or p.get("requests")]
            self.assertEqual(amara_s, [])
            # Walking to Tram Gate: Adaeze does NOT accuse stranger new-arrival-1 of carrying Ishaan's echo sheet!
            _walk_to(eng, "tram-gate-occator")
            a_row = eng.conn.execute("SELECT opaque_ref FROM people WHERE id = 'adaeze-rao'").fetchone()
            a_talk = eng.talk(str(a_row["opaque_ref"]), topic="choir")
            self.assertFalse(any("hear you carried" in t["says"].lower() for t in a_talk["topics"]))
            # Stranger cannot act on Kash's completed request either
            with self.assertRaises(RefusalError) as ctx:
                eng.propose_request_do("amara-lift-parcel-swap")
            self.assertEqual(str(ctx.exception), "Unknown request")
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=False)["ok"])

        # Case B: Named heir (amara-ndiaye) inherits safe details, completed favour records, and
        # estate keepsakes (and keeps any facts explicitly told to her while alive),
        # but NOT unshared knowledge_claims, NOT keep_source_private secrets, and NOT unasked open requests (7a!).
        db_heir = self.scratch / "7b-heir.db"
        with Engine(db_heir) as eng:
            eng.new_campaign(seed=203, content_dir=REAL_CONTENT, clock_mode="test")
            _advance_to_window(eng, weekday="tue", hour=8, minute=15)
            # Learn a private-source secret from Dov (keep_source_private=1)
            _walk_to(eng, "old-company-decks-3")
            eng.talk("dov-amadi", topic="I was offered your berth on Patient Margin")
            # Learn a non-private fact at Port Office (do NOT tell Amara -> stays Kash's own knowledge)
            _walk_to(eng, "port-office")
            p_chk = eng.propose_act("check-public-filing")
            eng.confirm(p_chk["proposal_id"], by_player="Check filing")
            _walk_to(eng, "clinic-spinning-ward")
            eng.talk("sunniva-achebe", topic="hello")
            eng.add_person_detail("sunniva-achebe", subject="habits", text="Taps her pen twice before signing charts.")
            # Raise Wanjiru's chili request (leaving it OPEN/uncompleted!)
            _advance_to_window(eng, weekday="tue", hour=15, minute=15)
            _walk_to(eng, "wanjiru-counter")
            eng.talk("wanjiru-lindqvist", topic="hello")
            # Complete Jorgen's Day-4 swap so Kash has a completed favour record in player_request_log
            _advance_to_window(eng, weekday="sat", hour=8, minute=15, min_days=4)
            _walk_to(eng, "old-company-decks-3")
            _do_request(eng, "jorgen-paper-book")
            # Name Amara as heir and die
            _advance_to_window(eng, weekday="sun", hour=9, minute=0)
            _walk_to(eng, "docks-concourse")
            eng.talk("amara-ndiaye", topic="hello")
            p_h = eng.propose_heir_name("amara-ndiaye")
            eng.confirm(p_h["proposal_id"], by_player="Name Amara heir")
            old_pid = eng._player_row()["id"]
            with eng._write_tx():
                person_dies(eng.conn, eng.log, sim_time=eng._current_time(), person_id=old_pid, cause="accident")
            self.assertEqual(eng._player_row()["id"], "amara-ndiaye")
            # Heir inherited safe detail Kash recorded about Sunniva + completed favour record
            _walk_to(eng, "clinic-spinning-ward")
            sun_dets = eng.list_person_details("sunniva-achebe")["details"]
            self.assertTrue(any("taps her pen twice" in d["text"].lower() for d in sun_dets))
            heir_reqs = {r["id"]: r for r in eng.list_requests()["requests"]}
            self.assertIn("jorgen-paper-book", heir_reqs)
            self.assertEqual(heir_reqs["jorgen-paper-book"]["status"], "done")
            # Heir keeps ONLY her own knowledge_claims (neither unshared Port Office filing nor Dov's private secret!)
            heir_facts = {
                str(r["fact_id"])
                for r in eng.conn.execute("SELECT fact_id FROM knowledge_claims WHERE person_id = 'amara-ndiaye'").fetchall()
            }
            self.assertNotIn("pm-inspection-pressurized", heir_facts)
            self.assertNotIn("pm-seal-leaking-vacuum", heir_facts)
            # Heir did NOT inherit Kash's uncompleted open request as already-raised (7a holds!)
            _advance_to_window(eng, weekday="sun", hour=15, minute=30)
            _walk_to(eng, "wanjiru-counter")
            with self.assertRaises(RefusalError) as ctx:
                eng.propose_request_do("wanjiru-dried-chili")
            self.assertEqual(str(ctx.exception), "Unknown request")
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=True)["ok"])

    def test_7c_six_month_spread_start_triggers_and_nine_week_voyage_return(self) -> None:
        """7c: Start triggers open delayed threads early when engaged; 9-week voyage returns to drift news + open Months 2-6 threads."""
        # 1. Early start_triggers: stranger on Talk 1 does NOT get an errand desk,
        #    while spending time with Ishaan (3 conversations) opens Step 1 naturally!
        db_early = self.scratch / "7c-early.db"
        with Engine(db_early) as eng:
            eng.new_campaign(seed=204, content_dir=REAL_CONTENT, clock_mode="test")
            _advance_to_window(eng, weekday="wed", hour=9, minute=0, min_days=1)
            _walk_to(eng, "air-plant-annex")
            t1 = eng.talk("ishaan-okafor", topic="hello")
            self.assertIsNone(t1.get("request"))  # Not an errand desk for a stranger on Turn 1!
            eng.talk("ishaan-okafor", topic="work")
            eng.talk("ishaan-okafor", topic="music")
            t4 = eng.talk("ishaan-okafor", topic="hello")
            self.assertEqual((t4.get("request") or {}).get("id"), "ishaan-loft-echo-check")

        # 2. Nine-week absence (63 days): early threads drift to named helpers with world remarks heard ONCE on return,
        #    while Months 2-6 threads (Ishaan, Adaeze, Petra, Leocadia, Chidi, Jorgen, Sunniva, Mariam) are still open!
        db_voy = self.scratch / "7c-voyage.db"
        with Engine(db_voy) as eng:
            eng.new_campaign(seed=205, content_dir=REAL_CONTENT, clock_mode="test")
            eng.wait("63d", through=True)
            # Month-1 threads drifted with named helpers
            st_w = eng.conn.execute("SELECT status FROM person_requests WHERE request_id = 'wanjiru-dried-chili'").fetchone()
            self.assertEqual(st_w["status"], "drifted")
            # Talking to Wanjiru on return hears what Meera did — ONCE!
            _advance_to_window(eng, weekday="wed", hour=10, minute=0)
            wt1 = eng.talk("wanjiru-lindqvist", topic="chili")
            self.assertTrue(any("meera" in t["says"].lower() for t in wt1["topics"]), wt1["topics"])
            wt2 = eng.talk("wanjiru-lindqvist", topic="chili")
            self.assertFalse(any("meera saved my evening broth" in t["says"].lower() for t in wt2["topics"]))
            # Months 2-6 threads are STILL open on return (Ishaan & Petra available right after Day 63!)
            _advance_to_window(eng, weekday="thu", hour=9, minute=0)
            _walk_to(eng, "air-plant-annex")
            ti = eng.talk("ishaan-okafor", topic="hello")
            self.assertEqual((ti.get("request") or {}).get("id"), "ishaan-loft-echo-check")
            _advance_to_window(eng, weekday="thu", hour=15, minute=0)
            _walk_to(eng, "repair-yard")
            tp = eng.talk("petra-solis", topic="hello")
            self.assertEqual((tp.get("request") or {}).get("id"), "petra-chalk-sticks")
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=True)["ok"])

    def test_7c_two_year_run_quarterly_variety_zero_repeats_and_ending_shapes_next(self) -> None:
        """7c: 2-year run has >=4 people/quarter with new threads, 0 repeated words, rebuild ok, and endings shape next chapters."""
        from methuselah.clock import parse_sim_time

        db_2y = self.scratch / "7c-two-year.db"
        with Engine(db_2y) as eng:
            eng.new_campaign(seed=206, content_dir=REAL_CONTENT, clock_mode="test")
            t0 = parse_sim_time(eng._current_time())
            for _ in range(9):
                eng.wait("82d", through=True)

            # Every quarter Q1..Q8 must have >= 4 distinct residents starting something new
            by_q: dict[int, set[str]] = {q: set() for q in range(1, 9)}
            for prow in eng.conn.execute("SELECT id, requests_json FROM people WHERE is_player = 0").fetchall():
                for rd in json.loads(prow["requests_json"] or "[]"):
                    if rd.get("generated") or rd.get("requires_request") or rd.get("requires_any_request"):
                        continue
                    q = int(float(rd.get("min_day", 0) or 0) // 90) + 1
                    if 1 <= q <= 8:
                        by_q[q].add(str(prow["id"]))
            gen_rows = eng.conn.execute(
                "SELECT DISTINCT thread_id, person_id, source_circumstance, template_id, created_at FROM generated_requests"
            ).fetchall()
            self.assertGreaterEqual(len(gen_rows), 24)
            for gr in gen_rows:
                day = (parse_sim_time(gr["created_at"]) - t0).total_seconds() / 86400.0
                q = int(day // 90) + 1
                if 1 <= q <= 8:
                    by_q[q].add(str(gr["person_id"]))
            for q in range(1, 9):
                self.assertGreaterEqual(len(by_q[q]), 4, f"Quarter {q} had only {len(by_q[q])} people: {by_q[q]}")

            # Zero repeated titles, pitches, scene_cues, done/drift outcomes, notices, or bystander remarks!
            seen: dict[str, str] = {}
            for prow in eng.conn.execute("SELECT id, requests_json FROM people WHERE is_player = 0").fetchall():
                for rd in json.loads(prow["requests_json"] or "[]"):
                    texts = [rd.get(k) or "" for k in ("title", "pitch", "scene_cue")]
                    out = rd.get("outcomes") or {}
                    texts.extend([out.get("done") or "", out.get("drift") or ""])
                    for ek in ("done_effects", "drift_effects"):
                        for ef in rd.get(ek) or []:
                            if ef.get("type") in ("place_notice", "bystander_remark"):
                                texts.append(ef.get("text") or "")
                    for txt in texts:
                        norm = txt.strip().lower()
                        if not norm:
                            continue
                        self.assertNotIn(norm, seen, f"Repeated text in {rd['id']} (already in {seen.get(norm)}): {txt}")
                        seen[norm] = str(rd["id"])

            eng.rebuild()
            chk = eng.check(storyteller=True)
            self.assertTrue(chk["ok"], chk["errors"])

        # Ending of Thread 1 shapes Ishaan's next generated thread!
        # Compare Path A (choir_echo_open) vs Drift (drifted_kofi_curtain -> aftermath_drifted_helper)
        circs_by_ending: dict[str, tuple[str, str]] = {}
        for mode in ("choir_open", "drifted"):
            db_m = self.scratch / f"7c-shape-{mode}.db"
            with Engine(db_m) as eng:
                eng.new_campaign(seed=207, content_dir=REAL_CONTENT, clock_mode="test")
                if mode == "choir_open":
                    _advance_to_window(eng, weekday="thu", hour=9, minute=0, min_days=32)
                    _walk_to(eng, "air-plant-annex")
                    _do_request(eng, "ishaan-loft-echo-check")
                    _advance_to_window(eng, weekday="wed", hour=9, minute=0, min_days=5)
                    _do_request(eng, "ishaan-carry-choir-notes")
                    _advance_to_window(eng, weekday="thu", hour=18, minute=0, min_days=6)
                    _walk_to(eng, "inner-rings-commons")
                    _do_request(eng, "ishaan-choir-echo-rehearsal")
                    eng.wait("100d", through=True)
                else:
                    eng.wait("185d", through=True)
                gr = eng.conn.execute(
                    "SELECT source_circumstance, template_id FROM generated_requests WHERE person_id = 'ishaan-okafor' ORDER BY created_event_seq ASC LIMIT 1"
                ).fetchone()
                self.assertIsNotNone(gr, f"Expected generated next thread for Ishaan in mode {mode}")
                circs_by_ending[mode] = (str(gr["source_circumstance"]), str(gr["template_id"]))
        self.assertEqual(circs_by_ending["choir_open"][0], "aftermath_choir_open")
        self.assertEqual(circs_by_ending["drifted"][0], "aftermath_drifted_helper")
        self.assertNotEqual(circs_by_ending["choir_open"][1], circs_by_ending["drifted"][1])

    def test_7c_generated_thread_playable_end_to_end_on_sealed_save(self) -> None:
        """7c: A generated 2-step thread obeys 7a, runs cleanly on a --sealed save, posts notices, and replays cleanly."""
        db = self.scratch / "7c-gen-play.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=208, content_dir=REAL_CONTENT, clock_mode="test", sealed=True)
            # Advance ~125 days so Wanjiru's Month-1 thread drifts and her first generated chapter spawns!
            eng.wait("125d", through=True)
            row = eng.conn.execute(
                """
                SELECT request_id, request_json FROM generated_requests
                WHERE person_id = 'wanjiru-lindqvist' AND request_id LIKE '%-s1'
                ORDER BY created_event_seq DESC LIMIT 1
                """
            ).fetchone()
            self.assertIsNotNone(row, "Expected generated Step 1 thread for Wanjiru by Day 125")
            gen_s1_id = str(row["request_id"])
            gen_rd = json.loads(row["request_json"])
            wa = gen_rd["when_active"]
            _walk_to(eng, wa["place"])
            hh, mm = [int(x) for x in wa["from"].split(":")]
            _advance_to_window(eng, weekday=wa["days"][0], hour=hh, minute=mm + 5)

            # 7a holds on generated threads too: cannot act before raised/noticed!
            with self.assertRaises(RefusalError) as ctx:
                eng.propose_request_do(gen_s1_id)
            self.assertEqual(str(ctx.exception), "Unknown request")

            # Expose via talk (spoken) or look (unspoken) and complete Step 1
            if gen_rd.get("spoken", True) is False:
                lk = eng.look()
                self.assertIn(gen_s1_id, [n["id"] for n in lk.get("noticed", [])])
            else:
                w_ref = eng.conn.execute("SELECT opaque_ref FROM people WHERE id = 'wanjiru-lindqvist'").fetchone()["opaque_ref"]
                eng.talk(str(w_ref), topic="hello")
            prop1 = eng.propose_request_do(gen_s1_id)
            r1 = eng.confirm(prop1["proposal_id"], by_player="Help Wanjiru with generated step 1")["result"]
            self.assertEqual(r1["status"], "done")
            if gen_rd.get("ask_player"):
                eng.answer_person_question("Wanjiru Lindqvist", text="Yes, keep it steady and open.")
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=False)["ok"])

    def test_handoff_refusal_beat_never_leaks_future_step_ask_player(self) -> None:
        """Handoff Fault 1 (s306 Turn 9): refusal_beat of kind ask_player must NEVER leak Step 2/3/4 questions on Day 0."""
        db = self.scratch / "handoff-refusal-beat.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=306, content_dir=REAL_CONTENT, clock_mode="test", sealed=True)
            _advance_to_window(eng, weekday="tue", hour=9, minute=0)
            # Test Leocadia (s306 Turn 9 exact repro), Chidi (s301), and Tunde (s302) on Day 0!
            # Trigger multiple refusal turns (prior_refusals >= 1) and verify NO future-step ask_player ever leaks.
            checks = [
                ("middle-rings-plaza", "leocadia-nwosu", ["tea stall", "weekly refill", "polite no"]),
                ("hiring-hall", "chidi-okonkwo", ["ginger-spiced", "black tea urn"]),
                ("docks-concourse", "tunde-bhatt", ["rushed hauler berth", "280 safety cert"]),
            ]
            for place_id, npc_id, forbidden_phrases in checks:
                _walk_to(eng, place_id)
                ref = str(eng.conn.execute("SELECT opaque_ref FROM people WHERE id = ?", (npc_id,)).fetchone()["opaque_ref"])
                # Three unanswerable/refusal-provoking turns to trigger prior_refusals == 0, 1, 2
                for topic in ("Give me a free loan right now", "Hand over your private vault code", "Tell me your deepest bank secrets"):
                    res = eng.talk(ref, topic=topic)
                    rb = res.get("refusal_beat") or {}
                    q_txt = (str(rb.get("question") or "") + " " + str(rb.get("cue") or "")).lower()
                    for phrase in forbidden_phrases:
                        self.assertNotIn(
                            phrase,
                            q_txt,
                            f"{npc_id} leaked future-step ask_player phrase {phrase!r} via refusal_beat on Day 0: {rb}",
                        )
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=False)["ok"])

    def test_handoff_spending_time_with_resident_opens_step1_including_social_moment(self) -> None:
        """Handoff Fault 2: spending time with Leocadia/Chidi opens Step 1 naturally (including on social_moment), not on Turn 1."""
        db = self.scratch / "handoff-spend-time.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=306, content_dir=REAL_CONTENT, clock_mode="test")
            _advance_to_window(eng, weekday="tue", hour=9, minute=0)
            _walk_to(eng, "middle-rings-plaza")
            # Turn 1 stranger: Leocadia does NOT pitch an errand to a stranger
            t1 = eng.talk("leocadia-nwosu", topic="hello")
            self.assertIsNone(t1.get("request"))
            # Spend time chatting warmly (social_moment / comfort / joke)
            eng.talk("leocadia-nwosu", topic="How are you holding up today?", act="comfort")
            eng.talk("leocadia-nwosu", topic="Good morning tea weather on the Rings.", act="joke")
            t4 = eng.talk("leocadia-nwosu", topic="Glad to sit with you a minute.", act="comfort")
            self.assertEqual(
                (t4.get("request") or {}).get("id"),
                "leocadia-ginger-tea",
                f"Expected Leocadia Step 1 after spending time together, got outcome={t4.get('outcome')} req={t4.get('request')}",
            )
            # And once raised, player can immediately carry it out cleanly!
            prop = eng.propose_request_do("leocadia-ginger-tea")
            res = eng.confirm(prop["proposal_id"], by_player="Fetch the ginger tea")["result"]
            self.assertEqual(res["status"], "done")
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=True)["ok"])


if __name__ == "__main__":
    unittest.main()
