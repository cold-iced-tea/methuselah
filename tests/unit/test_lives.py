"""Unit tests for Eighteenth additions: standing resident lives, structured turns, causality, closeness, and secrecy."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import unittest

from methuselah.clock import parse_sim_time, weekday_and_minutes
from methuselah.db import snapshot_derived_state
from methuselah.engine import Engine
from methuselah.lives import (
    get_resident_life_state,
    load_life_turns_catalog,
    plain_life_sentence,
    project_life_for_viewer,
    start_life_turn,
    summarize_resident_story,
)
from methuselah.operations import RefusalError
from methuselah.transitions import person_dies
from tests.scratch import cleanup_scratch, make_test_scratch

REPO_ROOT = Path(__file__).resolve().parents[2]
REAL_CONTENT = REPO_ROOT / "content"


def _walk_to(eng: Engine, target: str) -> None:
    cur = eng.brief()["public"]["place"]["id"]
    if cur == target:
        return
    q = [(cur, [])]
    seen = {cur}
    while q:
        node, path = q.pop(0)
        for ex in eng.conn.execute("SELECT to_place_id FROM routes WHERE from_place_id = ?", (node,)).fetchall():
            nxt = str(ex["to_place_id"])
            if nxt == target:
                for step in path + [nxt]:
                    eng.move(step)
                return
            if nxt not in seen:
                seen.add(nxt)
                q.append((nxt, path + [nxt]))
    raise AssertionError(f"No route from {cur} to {target}")


class ResidentLivesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = make_test_scratch(self.id(), "unit-lives")

    def tearDown(self) -> None:
        cleanup_scratch(self.scratch)

    def test_standing_facts_seeded_for_all_29_residents_and_bit_exact_on_rebuild(self) -> None:
        """All 29 residents start with full standing facts and >=30 structured turn kinds, bit-exact on rebuild."""
        db = self.scratch / "seed-standing.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=71, content_dir=REAL_CONTENT, clock_mode="test")
            catalog = load_life_turns_catalog(eng.conn)
            self.assertGreaterEqual(len(catalog), 30)
            no_ask = sum(1 for t in catalog if str(t.get("ask_player_mode") or "none") == "none")
            self.assertGreaterEqual(no_ask / len(catalog), 0.70)

            rows = eng.conn.execute("SELECT id FROM people WHERE is_player = 0").fetchall()
            self.assertEqual(len(rows), 29)
            for r in rows:
                st = get_resident_life_state(eng.conn, str(r["id"]))
                self.assertIsNotNone(st)
                for key in ("household", "work", "money", "health", "home", "ties", "hopes", "fears", "themes"):
                    self.assertIn(key, st)
                self.assertTrue(st["hopes"])
                self.assertTrue(st["fears"])
                self.assertTrue(st["themes"])

            # Verify old template table & directory are gone
            tbls = {r[0] for r in eng.conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            self.assertNotIn("generated_requests", tbls)
            self.assertFalse((REAL_CONTENT / "life_parts").exists())

            snap_before = snapshot_derived_state(eng.conn)
            eng.rebuild()
            snap_after = snapshot_derived_state(eng.conn)
            self.assertEqual(snap_before, snap_after)

    def test_few_and_slow_pacing_causal_chains_and_two_resident_meeting_turns(self) -> None:
        """Over 2 years, ~1/3 residents are active at once, turns cause turns, and two residents' turns meet."""
        db = self.scratch / "two-year-pacing.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=101, content_dir=REAL_CONTENT, clock_mode="test")
            active_samples: list[int] = []
            for _ in range(24):
                eng.wait("30d", through=True)
                act_cnt = int(
                    eng.conn.execute("SELECT COUNT(*) FROM resident_life_turns WHERE status = 'active'").fetchone()[0]
                )
                active_samples.append(act_cnt)

            # After ramp-up (Month 3+), active count stays around ~1/3 of 29 (5..14), never flooding everyone
            steady_samples = active_samples[2:]
            avg_active = sum(steady_samples) / len(steady_samples)
            self.assertGreaterEqual(avg_active, 5.0, f"Too few active lives: {steady_samples}")
            self.assertLessEqual(avg_active, 13.5, f"Too many active lives: {steady_samples}")

            # Verify causal chains and two-resident meeting turns
            all_turns = eng.conn.execute("SELECT * FROM resident_life_turns").fetchall()
            causal = [r for r in all_turns if r["caused_by_turn_id"]]
            meeting = [r for r in all_turns if r["other_person_id"]]
            self.assertGreaterEqual(len(causal), 20)
            self.assertGreaterEqual(len(meeting), 15)

            # Verify stories are unmistakably distinct across residents (non-swappable)
            jorgen = summarize_resident_story(eng.conn, "jorgen-maki")
            leocadia = summarize_resident_story(eng.conn, "leocadia-nwosu")
            sanaa = summarize_resident_story(eng.conn, "sanaa-haddad")
            self.assertTrue(jorgen["turns"])
            self.assertTrue(leocadia["turns"])
            self.assertTrue(sanaa["turns"])
            self.assertNotEqual(
                {t["kind"] for t in jorgen["turns"]},
                {t["kind"] for t in leocadia["turns"]},
            )
            self.assertNotEqual(
                {t["kind"] for t in sanaa["turns"]},
                {t["kind"] for t in leocadia["turns"]},
            )

            snap_before = snapshot_derived_state(eng.conn)
            eng.rebuild()
            self.assertEqual(snap_before, snapshot_derived_state(eng.conn))
            self.assertTrue(eng.check(storyteller=True)["ok"])

    def test_closeness_tiers_privacy_and_stranger_after_death_isolation(self) -> None:
        """Stranger sees nothing on private turns and only visible cue on public turns; friend gets full dossier; stranger after death inherits nothing."""
        db = self.scratch / "closeness.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=72, content_dir=REAL_CONTENT, clock_mode="test")
            catalog = {str(t["id"]): t for t in load_life_turns_catalog(eng.conn)}
            sanaa = eng.conn.execute("SELECT * FROM people WHERE id = 'sanaa-haddad'").fetchone()
            leocadia = eng.conn.execute("SELECT * FROM people WHERE id = 'leocadia-nwosu'").fetchone()

            # Start a private turn (stranger_visible=False) on Leocadia and a public-cue choice turn on Sanaa
            with eng._write_tx():
                tid_priv = start_life_turn(
                    eng.conn,
                    eng.log,
                    person_id="leocadia-nwosu",
                    tdef=catalog["copy_meets_old_ghost"],
                    sim_time=eng._current_time(),
                )
                tid_pub = start_life_turn(
                    eng.conn,
                    eng.log,
                    person_id="sanaa-haddad",
                    tdef=catalog["debt_creditor_presses"],
                    sim_time=eng._current_time(),
                    other_id="petra-solis",
                    other_tie={"person": "petra-solis", "kind": "creditor", "warmth": 2, "tension": 1, "note": "winch lease"},
                )
            self.assertIsNotNone(tid_priv)
            self.assertIsNotNone(tid_pub)

            # 1. Stranger: private turn is None; public turn has ONLY visible_sign/says_stance/feeling (NO choices, NO what_stands_in_the_way!)
            v_priv_str = project_life_for_viewer(eng.conn, "kash", leocadia, eng._current_time())
            self.assertIsNone(v_priv_str)
            v_pub_str = project_life_for_viewer(eng.conn, "kash", sanaa, eng._current_time())
            self.assertIsNotNone(v_pub_str)
            self.assertEqual(v_pub_str["closeness"], "stranger")
            self.assertTrue(v_pub_str["asks_nothing"])
            self.assertNotIn("choices", v_pub_str)
            self.assertNotIn("what_stands_in_the_way", v_pub_str)
            self.assertNotIn("if_nobody_helps", v_pub_str)

            # 1b. Even after ONE bare greeting (just introduced), Leocadia still treats Kash as a stranger!
            with eng._write_tx():
                eng.log.append(
                    sim_time=eng._current_time(),
                    event_type="person_met",
                    actor_id="kash",
                    visibility="private",
                    payload={"player_id": "kash", "person_id": "leocadia-nwosu"},
                )
            self.assertIsNone(project_life_for_viewer(eng.conn, "kash", leocadia, eng._current_time()))

            # 2. Acquaintance: meet Sanaa & Leocadia (trust=12) via event log
            with eng._write_tx():
                for pid in ("sanaa-haddad", "leocadia-nwosu"):
                    eng.log.append(
                        sim_time=eng._current_time(),
                        event_type="person_met",
                        actor_id="kash",
                        visibility="private",
                        payload={"player_id": "kash", "person_id": pid},
                    )
                    eng.log.append(
                        sim_time=eng._current_time(),
                        event_type="relationship_updated",
                        actor_id="system",
                        visibility="system",
                        payload={"person_id": pid, "target_id": "kash", "trust_delta": 12, "note": "acquaintance"},
                    )
            v_priv_acq = project_life_for_viewer(eng.conn, "kash", leocadia, eng._current_time())
            self.assertIsNotNone(v_priv_acq)
            self.assertEqual(v_priv_acq["closeness"], "acquaintance")
            self.assertNotIn("choices", v_priv_acq)

            # 3. Friend (trust=35): gets full structured dossier + real choice!
            with eng._write_tx():
                eng.log.append(
                    sim_time=eng._current_time(),
                    event_type="relationship_updated",
                    actor_id="system",
                    visibility="system",
                    payload={"person_id": "sanaa-haddad", "target_id": "kash", "trust_delta": 25, "note": "friend"},
                )
            v_pub_fr = project_life_for_viewer(eng.conn, "kash", sanaa, eng._current_time())
            self.assertIsNotNone(v_pub_fr)
            self.assertEqual(v_pub_fr["closeness"], "friend")
            self.assertIn("what_they_want", v_pub_fr)
            self.assertIn("what_stands_in_the_way", v_pub_fr)
            self.assertIn("if_nobody_helps", v_pub_fr)
            self.assertIn("choices", v_pub_fr)
            self.assertTrue(plain_life_sentence(v_pub_fr))

            # 4. Friend hears about the turn in talk and can make the real choice (lend_bridge: 40 scrip via double-entry!)
            eng.wait("60m", through=True)
            _walk_to(eng, "berths-north")
            eng.talk("sanaa-haddad", topic="How have you been lately?", act="ask")
            bal_before = eng.brief()["public"]["player"]["money"]
            prop = eng.propose_life_choice(str(tid_pub), "lend_bridge")
            res = eng.confirm(prop["proposal_id"], by_player="Lend Sanaa 40 scrip to keep the winch")["result"]
            self.assertEqual(res["outcome_kind"], "helped_by_player")
            self.assertEqual(eng.brief()["public"]["player"]["money"], bal_before - 40)

            # 5. Die without heir -> stranger new-arrival-1 has zero shared memory and sees Leocadia's private turn as None
            with eng._write_tx():
                person_dies(eng.conn, eng.log, sim_time=eng._current_time(), person_id="kash", cause="accident")
            self.assertEqual(eng._player_row()["id"], "new-arrival-1")
            self.assertIsNone(project_life_for_viewer(eng.conn, "new-arrival-1", leocadia, eng._current_time()))
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=True)["ok"])

    def test_sealed_secret_guarded_turn_does_not_exist_until_secret_is_known(self) -> None:
        """Hard secrecy invariant: a turn referencing a sealed secret is completely invisible until player learns that fact."""
        db = self.scratch / "secret-guard.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=73, content_dir=REAL_CONTENT, clock_mode="test", sealed=True)
            catalog = {str(t["id"]): t for t in load_life_turns_catalog(eng.conn)}
            wanjiru = eng.conn.execute("SELECT * FROM people WHERE id = 'wanjiru-lindqvist'").fetchone()
            with eng._write_tx():
                # Make Kash a close friend of Wanjiru so closeness alone would show everything
                eng.log.append(
                    sim_time=eng._current_time(),
                    event_type="person_met",
                    actor_id="kash",
                    visibility="private",
                    payload={"player_id": "kash", "person_id": "wanjiru-lindqvist"},
                )
                eng.log.append(
                    sim_time=eng._current_time(),
                    event_type="relationship_updated",
                    actor_id="system",
                    visibility="system",
                    payload={"person_id": "wanjiru-lindqvist", "target_id": "kash", "trust_delta": 45, "note": "close friend"},
                )
                tid = start_life_turn(
                    eng.conn,
                    eng.log,
                    person_id="wanjiru-lindqvist",
                    tdef=catalog["confides_old_regret"],
                    sim_time=eng._current_time(),
                    sealed_secret_fact_id="pm-seal-leaking-vacuum",
                )
            self.assertIsNotNone(tid)

            # Before knowing pm-seal-leaking-vacuum: turn does NOT exist in scene, talk, or life choose!
            sc = eng.scene()
            w_sc = next(p for p in sc["people"] if p.get("name") == "Wanjiru Lindqvist")
            self.assertNotIn("life_now", w_sc)
            tk = eng.talk("Wanjiru Lindqvist", topic="How have you been lately?", act="ask")
            self.assertNotEqual((tk.get("life_turn") or {}).get("turn_id"), tid)
            with self.assertRaises(RefusalError) as ctx:
                eng.propose_life_choice(str(tid), "keep_confidence")
            self.assertEqual(str(ctx.exception), "No such active life turn")

            # Once player learns pm-seal-leaking-vacuum: turn becomes visible!
            with eng._write_tx():
                from methuselah.operations import grant_claim

                grant_claim(
                    eng.conn,
                    eng.log,
                    sim_time=eng._current_time(),
                    person_id="kash",
                    fact_id="pm-seal-leaking-vacuum",
                    source_type="witnessed",
                    belief=True,
                )
            v_after = project_life_for_viewer(eng.conn, "kash", wanjiru, eng._current_time())
            self.assertIsNotNone(v_after)
            self.assertEqual(v_after["turn_id"], tid)

    def test_plain_cli_renders_one_short_neutral_sentence_for_life_turn(self) -> None:
        """Plain non-JSON CLI renders a single short neutral sentence when asking how someone has been."""
        db = self.scratch / "plain-cli.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=74, content_dir=REAL_CONTENT, clock_mode="test")
            eng.wait("60d", through=True)
            # Ensure Wanjiru has an active turn and is present at her counter
            catalog = {str(t["id"]): t for t in load_life_turns_catalog(eng.conn)}
            with eng._write_tx():
                start_life_turn(
                    eng.conn,
                    eng.log,
                    person_id="wanjiru-lindqvist",
                    tdef=catalog["unexpected_bill_squeeze"],
                    sim_time=eng._current_time(),
                )
            # Advance to daytime when Wanjiru is at counter
            for _ in range(48):
                _, mins = weekday_and_minutes(eng._current_time())
                if 8 * 60 <= mins <= 11 * 60:
                    break
                eng.wait("30m", through=True)
            _walk_to(eng, "wanjiru-counter")
            eng.talk("wanjiru-lindqvist", topic="hello")

        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "methuselah",
                "--save",
                str(db),
                "talk",
                "Wanjiru Lindqvist",
                "--act",
                "ask",
                "--topic",
                "How have you been lately?",
            ],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Wanjiru Lindqvist", proc.stdout)
        # Contains a short neutral sentence, never raw JSON keys or internal turn IDs
        self.assertNotIn("turn_id", proc.stdout)
        self.assertNotIn("fact_model", proc.stdout)

    def test_death_closes_active_life_turns_and_passes_check(self) -> None:
        """Dying closes any active life turns immediately so no dead resident holds an active turn."""
        db = self.scratch / "death-closes.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=75, content_dir=REAL_CONTENT, clock_mode="test")
            eng.wait("45d", through=True)
            active = eng.conn.execute(
                "SELECT person_id FROM resident_life_turns WHERE status = 'active' LIMIT 1"
            ).fetchone()
            self.assertIsNotNone(active)
            victim = str(active["person_id"])
            with eng._write_tx():
                person_dies(eng.conn, eng.log, sim_time=eng._current_time(), person_id=victim, cause="accident")
            leftover = eng.conn.execute(
                "SELECT COUNT(*) FROM resident_life_turns WHERE person_id = ? AND status = 'active'",
                (victim,),
            ).fetchone()[0]
            self.assertEqual(leftover, 0)
            eng.rebuild()
            self.assertTrue(eng.check(storyteller=True)["ok"])


if __name__ == "__main__":
    unittest.main()
