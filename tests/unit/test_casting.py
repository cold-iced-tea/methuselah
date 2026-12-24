"""Unit tests for situation casting, recasting, loan expiry, lost-ship cancellation, and crew signing."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

from methuselah.clock import add_duration_spec
from methuselah.engine import Engine
from methuselah.ledger import account_balance
from methuselah.situations import (
    execute_effect,
    find_scheduled_meeting_overlap,
    fire_situation_npc_action,
    instantiate_situation,
    is_person_present_for_meeting,
    required_action_meetings,
)
from methuselah.world import shortest_path
from tests.scratch import cleanup_scratch, make_test_scratch

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTENT_DIR = REPO_ROOT / "content"


def _run_cli(save_path: Path, *args: str) -> dict:
    proc = subprocess.run(
        [sys.executable, "-m", "methuselah", "--save", str(save_path), "--json", *args],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
    )
    payload = json.loads(proc.stdout)
    if proc.returncode != 0:
        raise AssertionError(f"CLI failed ({proc.returncode}) for {args}: {payload}")
    assert "$" not in proc.stdout, f"Unrendered '$' in CLI output for {args}: {proc.stdout}"
    return payload["data"]


def _move_via_path(save_path: Path, target_place: str) -> None:
    with Engine(save_path) as eng:
        cur = eng.conn.execute("SELECT location_id FROM people WHERE is_player = 1").fetchone()["location_id"]
        if cur == target_place:
            return
        dist, path = shortest_path(eng.conn, cur, target_place)
    for hop in path[1:]:
        # If the hop is not yet open (e.g., port-office opens at 07:00), wait briefly.
        for _ in range(12):
            proc = subprocess.run(
                [sys.executable, "-m", "methuselah", "--save", str(save_path), "--json", "move", hop],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
            )
            payload = json.loads(proc.stdout)
            if proc.returncode == 0:
                assert "$" not in proc.stdout, f"Unrendered '$' in move output: {proc.stdout}"
                break
            if "closed" in payload.get("reason", "").lower():
                _run_cli(save_path, "wait", "30m", "--through")
                continue
            raise AssertionError(f"move {hop} failed: {payload}")


def _drive_to_action(save_path: Path, action_id: str, bindings: dict, acts: list[dict]) -> dict:
    spec = next(a for a in acts if a["id"] == action_id)
    place = bindings[spec["at"][1:]]["id"]
    _move_via_path(save_path, place)
    # Wait up to 24h in 30m steps if an NPC partner is away from their scheduled spot.
    with_role = spec.get("with")
    if with_role:
        target_person = bindings[with_role[1:]]["id"]
        for _ in range(48):
            with Engine(save_path) as eng:
                row = eng.conn.execute("SELECT location_id FROM people WHERE id = ?", (target_person,)).fetchone()
                if row and row["location_id"] == place:
                    break
            _run_cli(save_path, "wait", "30m", "--through")
    res = _run_cli(save_path, "act", action_id)
    if "proposal_id" in res:
        res = _run_cli(save_path, "confirm", res["proposal_id"], "--by-player", f"Do {action_id}")
    return res


def _inspect_ship_hull(save_path: Path, bindings: dict) -> None:
    """Discover the door lead legitimately by inspecting the ship's hull at its berth."""
    berth = bindings["berth"]["id"]
    ship_id = bindings["ship"]["id"]
    _move_via_path(save_path, berth)
    prop = _run_cli(save_path, "act", f"inspect-hull-{ship_id}")
    if "proposal_id" in prop:
        _run_cli(save_path, "confirm", prop["proposal_id"], "--by-player", f"Inspect {ship_id}")


def _find_recast_seed_for_ship(target_ship: str, scratch_dir: Path, max_seed: int = 100) -> int:
    for seed in range(1, max_seed + 1):
        db = scratch_dir / f"find_{target_ship}_{seed}.db"
        if db.exists():
            db.unlink()
        try:
            with Engine(db) as eng:
                eng.new_campaign(seed=seed, content_dir=str(CONTENT_DIR), clock_mode="test", recast=True, force=True)
                row = eng.conn.execute("SELECT bindings_json FROM situations WHERE id = 'leaking-cargo-seal'").fetchone()
                b = json.loads(row["bindings_json"])
                if b["ship"]["id"] == target_ship:
                    return seed
        finally:
            if db.exists():
                db.unlink()
    raise AssertionError(f"Could not find recast seed for ship '{target_ship}' in 1..{max_seed}")


class CastingAndContractsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = make_test_scratch(self.id(), "unit-casting")

    def tearDown(self) -> None:
        cleanup_scratch(self.scratch)

    def _assert_seed_range_produces_valid_recasts(self, start_seed: int, end_seed: int) -> None:
        ships_seen: set[str] = set()
        for seed in range(start_seed, end_seed + 1):
            db = self.scratch / f"seed_{seed}.db"
            try:
                with Engine(db) as eng:
                    eng.new_campaign(seed=seed, content_dir=str(CONTENT_DIR), clock_mode="test", recast=True, force=True)
                    sits = eng.conn.execute("SELECT id, name, bindings_json, template_json FROM situations").fetchall()
                    self.assertEqual(len(sits), 3)
                    for sit in sits:
                        self.assertNotIn("$", sit["name"], f"seed={seed} sit={sit['id']}")
                        b = json.loads(sit["bindings_json"])
                        if sit["id"] == "leaking-cargo-seal":
                            ships_seen.add(b["ship"]["id"])
                        people_ids = [v["id"] for v in b.values() if v["type"] == "person"]
                        self.assertEqual(
                            len(people_ids),
                            len(set(people_ids)),
                            f"seed={seed} sit={sit['id']} duplicate person in {people_ids}",
                        )
                        for rn, v in b.items():
                            if v["type"] == "contract":
                                self.assertNotIn("$", v["id"], f"seed={seed} sit={sit['id']} role={rn}")
                        tpl = json.loads(sit["template_json"])
                        # Every told_by speaker used by an action must already hold a claim for that fact.
                        for act in tpl.get("actions", []):
                            for eff in act.get("effects", []):
                                if eff.get("type") == "learn_fact" and str(eff.get("source", "")).startswith("told_by:$"):
                                    sp_role = eff["source"].split(":$", 1)[1]
                                    if sp_role == "player":
                                        continue
                                    f_role = eff["fact"][1:]
                                    sp_id = b[sp_role]["id"]
                                    fid = b[f_role]["id"]
                                    has_claim = eng.conn.execute(
                                        "SELECT 1 FROM knowledge_claims WHERE person_id = ? AND fact_id = ?",
                                        (sp_id, fid),
                                    ).fetchone()
                                    self.assertIsNotNone(
                                        has_claim,
                                        f"seed={seed} sit={sit['id']} speaker {sp_id} lacks claim for {fid}",
                                    )
                    for frow in eng.conn.execute("SELECT id, summary FROM facts").fetchall():
                        self.assertNotIn("$", frow["summary"] or "", f"seed={seed} fact={frow['id']}")
                    for crow in eng.conn.execute("SELECT id, terms_text FROM contracts").fetchall():
                        self.assertNotIn("$", crow["id"], f"seed={seed}")
                        self.assertNotIn("$", crow["terms_text"] or "", f"seed={seed} contract={crow['id']}")
                    for trow in eng.conn.execute("SELECT id, summary FROM traces").fetchall():
                        self.assertNotIn("$", trow["summary"] or "", f"seed={seed} trace={trow['id']}")
            finally:
                if db.exists():
                    db.unlink()
        self.assertGreaterEqual(
            len(ships_seen),
            2,
            f"Expected multiple recast ships in seeds {start_seed}..{end_seed}, saw {ships_seen}",
        )

    def test_seeds_001_to_010_produce_valid_recasts(self) -> None:
        self._assert_seed_range_produces_valid_recasts(1, 10)

    def test_seeds_011_to_020_produce_valid_recasts(self) -> None:
        self._assert_seed_range_produces_valid_recasts(11, 20)

    def test_seeds_021_to_030_produce_valid_recasts(self) -> None:
        self._assert_seed_range_produces_valid_recasts(21, 30)

    def test_seeds_031_to_040_produce_valid_recasts(self) -> None:
        self._assert_seed_range_produces_valid_recasts(31, 40)

    def test_seeds_041_to_050_produce_valid_recasts(self) -> None:
        self._assert_seed_range_produces_valid_recasts(41, 50)

    def test_seeds_051_to_060_produce_valid_recasts(self) -> None:
        self._assert_seed_range_produces_valid_recasts(51, 60)

    def test_seeds_061_to_070_produce_valid_recasts(self) -> None:
        self._assert_seed_range_produces_valid_recasts(61, 70)

    def test_seeds_071_to_080_produce_valid_recasts(self) -> None:
        self._assert_seed_range_produces_valid_recasts(71, 80)

    def test_seeds_081_to_090_produce_valid_recasts(self) -> None:
        self._assert_seed_range_produces_valid_recasts(81, 90)

    def test_seeds_091_to_100_produce_valid_recasts(self) -> None:
        self._assert_seed_range_produces_valid_recasts(91, 100)

    def test_recast_door_story_playable_to_all_three_endings_via_cli(self) -> None:
        seed = _find_recast_seed_for_ship("iron-lantern", self.scratch)
        endings = {
            "repair-loan-source-protected": [
                "check-public-filing",
                "ask-repair-quote",
                "talk-former-hand",
                "offer-repair-loan",
                "sign-loan-protect-source",
            ],
            "repair-loan-source-exposed": [
                "check-public-filing",
                "ask-repair-quote",
                "talk-former-hand",
                "offer-repair-loan",
                "sign-loan-name-source",
            ],
            "reported-and-grounded": [
                "check-public-filing",
                "talk-former-hand",
                "report-pressurized-inspection",
            ],
        }
        for outcome, action_seq in endings.items():
            db = self.scratch / f"cli_{outcome}.db"
            _run_cli(db, "new", "--seed", str(seed), "--recast", "--content", str(CONTENT_DIR), "--clock", "test")
            with Engine(db) as eng:
                row = eng.conn.execute(
                    "SELECT bindings_json, template_json FROM situations WHERE id = 'leaking-cargo-seal'"
                ).fetchone()
                bindings = json.loads(row["bindings_json"])
                acts = json.loads(row["template_json"])["actions"]
            self.assertEqual(bindings["ship"]["id"], "iron-lantern")
            _inspect_ship_hull(db, bindings)
            for aid in action_seq:
                _drive_to_action(db, aid, bindings, acts)
            with Engine(db) as eng:
                sit = eng.conn.execute(
                    "SELECT resolved, resolved_outcome FROM situations WHERE id = 'leaking-cargo-seal'"
                ).fetchone()
            self.assertEqual(sit["resolved"], 1, f"Outcome {outcome} did not resolve")
            self.assertEqual(sit["resolved_outcome"], outcome)
            if db.exists():
                db.unlink()

    def test_unsigned_loan_expires_and_refunds_by_departure(self) -> None:
        db = self.scratch / "unsigned_loan.db"
        _run_cli(db, "new", "--seed", "1", "--content", str(CONTENT_DIR), "--clock", "test")
        with Engine(db) as eng:
            row = eng.conn.execute(
                "SELECT bindings_json, template_json FROM situations WHERE id = 'leaking-cargo-seal'"
            ).fetchone()
            bindings = json.loads(row["bindings_json"])
            acts = json.loads(row["template_json"])["actions"]
        _inspect_ship_hull(db, bindings)
        for aid in ("check-public-filing", "ask-repair-quote", "talk-former-hand", "offer-repair-loan"):
            _drive_to_action(db, aid, bindings, acts)
        loan_id = bindings["repair_loan"]["id"]
        with Engine(db) as eng:
            self.assertEqual(account_balance(eng.conn, f"hold:{loan_id}"), 1900)
        _run_cli(db, "wait", "4d", "--through")
        with Engine(db) as eng:
            led = eng.ledger(storyteller=True)
            kash_liv = sum(-ln["delta"] for e in led["entries"] if e["type"] == "living_costs" for ln in e["lines"] if ln["account"] == "kash" and ln["delta"] < 0)
            wanj_rev = sum(ln["delta"] for e in led["entries"] if e["type"] == "employer_revenue" for ln in e["lines"] if ln["account"] == "wanjiru-lindqvist" and ln["delta"] > 0)
            self.assertEqual(account_balance(eng.conn, f"hold:{loan_id}"), 0)
            self.assertEqual(account_balance(eng.conn, "kash"), 212 - kash_liv)
            self.assertEqual(account_balance(eng.conn, "wanjiru-lindqvist"), 1700 + wanj_rev)
            c_row = eng.conn.execute("SELECT status FROM contracts WHERE id = ?", (loan_id,)).fetchone()
            self.assertEqual(c_row["status"], "cancelled")

    def test_applicant_joins_crew_on_sign_and_lost_ship_cancels_return(self) -> None:
        db = self.scratch / "crew_and_loss.db"
        _run_cli(db, "new", "--seed", "1", "--content", str(CONTENT_DIR), "--clock", "test")
        with Engine(db) as eng:
            row = eng.conn.execute(
                "SELECT bindings_json, template_json FROM situations WHERE id = 'leaking-cargo-seal'"
            ).fetchone()
            bindings = json.loads(row["bindings_json"])
            acts = json.loads(row["template_json"])["actions"]
        # Advance 7h so the applicant signs the berth on their own and joins the crew.
        _run_cli(db, "wait", "7h", "--through")
        with Engine(db) as eng:
            ship = eng.conn.execute("SELECT crew_ids_json FROM ships WHERE id = 'patient-margin'").fetchone()
            crew = json.loads(ship["crew_ids_json"])
            self.assertIn(bindings["applicant"]["id"], crew)
            app_row = eng.conn.execute("SELECT job_title FROM people WHERE id = ?", (bindings["applicant"]["id"],)).fetchone()
            self.assertIn("Patient Margin", app_row["job_title"] or "")

        # Now sign the repair loan (schedules 63d return), lose the ship, wait 70d, and verify it stays lost.
        db2 = self.scratch / "lost_cancels_return.db"
        _run_cli(db2, "new", "--seed", "1", "--content", str(CONTENT_DIR), "--clock", "test")
        with Engine(db2) as eng:
            row = eng.conn.execute(
                "SELECT bindings_json, template_json FROM situations WHERE id = 'leaking-cargo-seal'"
            ).fetchone()
            b2 = json.loads(row["bindings_json"])
            acts2 = json.loads(row["template_json"])["actions"]
        _inspect_ship_hull(db2, b2)
        for aid in ("check-public-filing", "ask-repair-quote", "talk-former-hand", "offer-repair-loan", "sign-loan-protect-source"):
            _drive_to_action(db2, aid, b2, acts2)
        with Engine(db2) as eng:
            bal_before_loss = account_balance(eng.conn, "kash")
            with eng._write_tx():
                execute_effect(
                    eng.conn,
                    eng.log,
                    {"type": "ship_status", "ship": "patient-margin", "status": "lost", "note": "Lost in transit"},
                    sim_time=eng._current_time(),
                    situation_id="leaking-cargo-seal",
                    bindings={},
                    player_id="kash",
                    origin="test:loss",
                )
        _run_cli(db2, "wait", "70d", "--through")
        with Engine(db2) as eng:
            ship_after = eng.conn.execute("SELECT status FROM ships WHERE id = 'patient-margin'").fetchone()
            led2 = eng.ledger(storyteller=True)
            kash_liv2 = sum(-ln["delta"] for e in led2["entries"] if e["type"] == "living_costs" for ln in e["lines"] if ln["account"] == "kash" and ln["delta"] < 0)
            kash_creds2 = [ln["delta"] for e in led2["entries"] if e["type"] != "opening" for ln in e["lines"] if ln["account"] == "kash" and ln["delta"] > 0]
            self.assertEqual(ship_after["status"], "lost")
            self.assertNotIn(216, kash_creds2)
            self.assertEqual(account_balance(eng.conn, "kash"), bal_before_loss - kash_liv2)


class MeetingSchedulePlayabilityTests(unittest.TestCase):
    """Part F / Finding 14: casts must have reachable meeting schedules and enforce NPC presence."""

    def setUp(self) -> None:
        self.scratch = make_test_scratch("casting-meetings")

    def tearDown(self) -> None:
        cleanup_scratch(self.scratch)

    def test_default_cast_needs_zero_visit_overrides(self) -> None:
        db = self.scratch / "default_no_visits.db"
        _run_cli(db, "new", "--seed", "1", "--content", str(CONTENT_DIR), "--clock", "test")
        with Engine(db) as eng:
            cnt = eng.conn.execute(
                "SELECT COUNT(*) FROM due_events WHERE kind IN ('situation_visit_start', 'situation_visit_end')"
            ).fetchone()[0]
        self.assertEqual(cnt, 0)

    def test_recast_seeds_1_to_30_all_meetings_reachable_and_npc_present(self) -> None:
        for seed in range(1, 31):
            db = self.scratch / f"recast_meet_{seed}.db"
            _run_cli(db, "new", "--seed", str(seed), "--recast", "--content", str(CONTENT_DIR), "--clock", "test")
            with Engine(db) as eng:
                start_iso = eng.conn.execute("SELECT value FROM state_meta WHERE key = 'current_time'").fetchone()[0]
                rows = eng.conn.execute("SELECT id, bindings_json, template_json FROM situations").fetchall()
                for row in rows:
                    sid = row["id"]
                    bindings = json.loads(row["bindings_json"])
                    template = json.loads(row["template_json"])
                    for m in required_action_meetings(template, bindings, start_iso, "kash"):
                        pid, plid, dl = m["person_id"], m["place_id"], m["deadline_iso"]
                        if m["must_be_at_deadline"]:
                            fire_iso = m["fire_time_iso"]
                            has_nat = eng.conn.execute(
                                "SELECT 1 FROM due_events WHERE kind = 'situation_visit_start' "
                                "AND json_extract(payload_json, '$.situation_id') = ? "
                                "AND json_extract(payload_json, '$.person_id') = ? "
                                "AND json_extract(payload_json, '$.location_id') = ? "
                                "AND due_time <= ?",
                                (sid, pid, plid, fire_iso),
                            ).fetchone() is not None
                            nat_sched = find_scheduled_meeting_overlap(
                                eng.conn, pid, plid, fire_iso, add_duration_spec(fire_iso, "1m")
                            ) is not None
                            self.assertTrue(
                                has_nat or nat_sched,
                                f"seed={seed} {sid}/{m['action_id']}: {pid} missing at {plid} at {fire_iso}",
                            )
                        else:
                            nat_ov = find_scheduled_meeting_overlap(eng.conn, pid, plid, start_iso, dl) is not None
                            has_visit = eng.conn.execute(
                                "SELECT 1 FROM due_events WHERE kind = 'situation_visit_start' "
                                "AND json_extract(payload_json, '$.situation_id') = ? "
                                "AND json_extract(payload_json, '$.person_id') = ? "
                                "AND json_extract(payload_json, '$.location_id') = ? "
                                "AND due_time < ?",
                                (sid, pid, plid, dl),
                            ).fetchone() is not None
                            self.assertTrue(
                                nat_ov or has_visit,
                                f"seed={seed} {sid}/{m['action_id']}: {pid} unreachable at {plid} before {dl}",
                            )
            db.unlink()

    def test_seed_2_recast_warn_applicant_playable_before_signing(self) -> None:
        db = self.scratch / "seed2_warn.db"
        _run_cli(db, "new", "--seed", "2", "--recast", "--content", str(CONTENT_DIR), "--clock", "test")
        with Engine(db) as eng:
            row = eng.conn.execute(
                "SELECT bindings_json, template_json FROM situations WHERE id = 'leaking-cargo-seal'"
            ).fetchone()
            bindings = json.loads(row["bindings_json"])
            acts = json.loads(row["template_json"])["actions"]
        _inspect_ship_hull(db, bindings)
        for aid in ("check-public-filing", "ask-repair-quote", "talk-former-hand"):
            _drive_to_action(db, aid, bindings, acts)
        _move_via_path(db, bindings["berth"]["id"])
        # Advance to 12:40 so the scheduled visit for the recast applicant is active before the 13:00 signing.
        with Engine(db) as eng:
            now_iso = eng.conn.execute("SELECT value FROM state_meta WHERE key = 'current_time'").fetchone()[0]
        from methuselah.clock import parse_sim_time
        gap_min = max(0, int((parse_sim_time("2260-08-14T12:40:00Z") - parse_sim_time(now_iso)).total_seconds() // 60))
        if gap_min > 0:
            _run_cli(db, "wait", f"{gap_min}m", "--through")
        with Engine(db) as eng:
            now2 = eng.conn.execute("SELECT value FROM state_meta WHERE key = 'current_time'").fetchone()[0]
            self.assertTrue(
                is_person_present_for_meeting(eng.conn, bindings["applicant"]["id"], bindings["berth"]["id"], now2),
                "Recast applicant should be physically present at berth before 13:00",
            )
        prop = _run_cli(db, "act", "warn-applicant")
        res = _run_cli(db, "confirm", prop["proposal_id"], "--by-player", "warned")
        self.assertTrue(res["result"]["succeeded"])

    def test_npc_action_refuses_when_signer_or_captain_absent(self) -> None:
        db = self.scratch / "npc_presence.db"
        _run_cli(db, "new", "--seed", "1", "--content", str(CONTENT_DIR), "--clock", "test")
        with Engine(db) as eng:
            row = eng.conn.execute(
                "SELECT bindings_json, template_json FROM situations WHERE id = 'leaking-cargo-seal'"
            ).fetchone()
            bindings = json.loads(row["bindings_json"])
            acts = json.loads(row["template_json"])["actions"]
            npc_idx = next(i for i, a in enumerate(acts) if a["id"] == "applicant-takes-berth")
            app_id = bindings["applicant"]["id"]
            # Move applicant away from berth at 13:00 via an explicit override.
            eng.log.append(
                sim_time="2260-08-14T12:55:00Z",
                event_type="person_override_set",
                actor_id=app_id,
                location_id="claims-exchange",
                visibility="public",
                payload={"person_id": app_id, "location_id": "claims-exchange", "activity": "Elsewhere", "until": None},
            )
            fired = fire_situation_npc_action(
                eng.conn,
                eng.log,
                sim_time="2260-08-14T13:00:00Z",
                situation_id="leaking-cargo-seal",
                action_index=npc_idx,
            )
            self.assertFalse(fired)
            # Now put applicant back at berth, but move captain away.
            cap_id = bindings["captain"]["id"]
            eng.log.append(
                sim_time="2260-08-14T12:56:00Z",
                event_type="person_override_set",
                actor_id=app_id,
                location_id="berth-14",
                visibility="public",
                payload={"person_id": app_id, "location_id": "berth-14", "activity": "At berth", "until": None},
            )
            eng.log.append(
                sim_time="2260-08-14T12:56:00Z",
                event_type="person_override_set",
                actor_id=cap_id,
                location_id="port-office",
                visibility="public",
                payload={"person_id": cap_id, "location_id": "port-office", "activity": "Away", "until": None},
            )
            fired_cap_away = fire_situation_npc_action(
                eng.conn,
                eng.log,
                sim_time="2260-08-14T13:00:00Z",
                situation_id="leaking-cargo-seal",
                action_index=npc_idx,
            )
            self.assertFalse(fired_cap_away)

    def test_impossible_travel_deadline_fails_casting(self) -> None:
        db = self.scratch / "unplayable_deadline.db"
        _run_cli(db, "new", "--seed", "1", "--content", str(CONTENT_DIR), "--clock", "test")
        bad_template = {
            "id": "impossible-meeting",
            "name": "Impossible meeting",
            "summary": "$who cannot reach $dest in 1m.",
            "default_deadline": "1m",
            "roles": [
                {"role": "who", "type": "person", "requires": {}, "cast": "adaeze-rao"},
                {"role": "dest", "type": "place", "requires": {}, "cast": "berth-14"},
            ],
            "actions": [
                {
                    "id": "meet-too-soon",
                    "label": "Meet $who at $dest",
                    "at": "$dest",
                    "with": "$who",
                    "if": [],
                    "cost": {"money": 0, "minutes": 5},
                    "effects": [],
                }
            ],
            "pressures": [],
            "resolutions": [],
            "default_outcomes": [],
            "traces": [],
        }
        with Engine(db) as eng:
            with self.assertRaises(ValueError):
                instantiate_situation(
                    eng.conn,
                    eng.log,
                    bad_template,
                    sim_time="2260-08-14T06:50:00Z",
                    seed=1,
                    recast=False,
                )


if __name__ == "__main__":
    unittest.main()
