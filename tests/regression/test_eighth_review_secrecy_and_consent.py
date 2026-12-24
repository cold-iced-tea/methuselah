"""Eighth review reproducing tests: sealed secrecy leaks (records & life choose) and tools/play.py consent regressions."""

from __future__ import annotations

import json
import sqlite3
import unittest

import tools.play as play_mod
from methuselah.engine import Engine
from methuselah.world import effective_person_location
from tests.regression.third_review import CONTENT, ReviewCase


class TestEighthReviewSecrecyAndConsent(ReviewCase):
    def start_sealed(self, seed: int = 821) -> None:
        self.save = self.make_save_path()
        self.ok(
            "new",
            "--seed",
            str(seed),
            "--content",
            str(CONTENT),
            "--clock",
            "test",
            "--player",
            "Kash",
            "--sealed",
        )

    def test_02a_sealed_show_vague_prospectus_must_not_leak_unlearned_kestrel4_secret_on_board(self) -> None:
        """Finding 2a (HIGH): Showing Farid his own vague public prospectus on a sealed save must not publish the unlearned 12-year drift cutoff and 35% bank haircut."""
        self.start_sealed(seed=821)
        self.ok("wait", "--until", "09:00", "--through")
        self.ok("move", "claims-exchange")
        self.ok("talk", "farid-mensah", "--topic", "Kestrel-4")
        # Kash knows ONLY `kestrel4-prospectus-vague`, NOT the hidden 12-year drift cutoff or 35% discount.
        self.call("show", "prospectus", "--to", "farid-mensah")
        self.ok("wait", "45m", "--through")

        postings = self.ok("board", "claims-exchange")["postings"]
        blob = json.dumps(postings).lower()
        self.assertNotIn(
            "35% ore-price discount",
            blob,
            f"Showing vague public prospectus leaked unlearned Kestrel-4 secret onto public board: {postings}",
        )
        self.assertNotIn(
            "12-year defence-envelope cutoff disclosed",
            blob,
            f"Showing vague public prospectus disclosed unlearned 12-year drift cutoff on board: {postings}",
        )

    def test_02b_sealed_life_choose_must_refuse_unshared_life_turn(self) -> None:
        """Finding 2b (HIGH): On a sealed save, `life choose` must refuse a turn that the NPC has never shared with the player."""
        self.start_sealed(seed=822)
        self.ok("wait", "45d", "--through")

        conn = sqlite3.connect(self.save)
        conn.row_factory = sqlite3.Row
        try:
            target = None
            for r in conn.execute(
                "SELECT turn_id, person_id, facts_json FROM resident_life_turns WHERE status = 'active' ORDER BY created_event_seq ASC"
            ).fetchall():
                facts = json.loads(r["facts_json"] or "{}")
                if facts.get("choices"):
                    target = (str(r["turn_id"]), str(r["person_id"]), str(facts["choices"][0]["id"]))
                    break
        finally:
            conn.close()
        self.assertIsNotNone(target, "Expected at least one choice-bearing active life turn by Day 45")
        tid, npcid, cid = target

        # Make player a friend co-located with npcid WITHOUT npcid ever sharing `tid`.
        with Engine(self.save) as eng:
            with eng._write_tx():
                now = eng._current_time()
                eng._mark_person_met(npcid)
                eng.log.append(
                    sim_time=now,
                    event_type="relationship_updated",
                    actor_id=npcid,
                    visibility="private",
                    payload={"person_id": npcid, "target_id": "kash", "trust": 35, "trust_delta": 35, "kind": "friend", "note": "setup"},
                )
                npc_row = eng.conn.execute("SELECT * FROM people WHERE id = ?", (npcid,)).fetchone()
                nloc, _ = effective_person_location(eng.conn, npc_row, now)
                eng.log.append(
                    sim_time=now,
                    event_type="person_moved",
                    actor_id="kash",
                    location_id=nloc,
                    visibility="public",
                    payload={"person_id": "kash", "from_place_id": "wanjiru-counter", "to_place_id": nloc, "minutes": 0},
                )

        res = self.call("life", "choose", tid, cid)
        self.assertNotEqual(
            res.returncode,
            0,
            f"Unshared life turn '{tid}' was accepted by `life choose` on a sealed save and leaked its summary: {res.data}",
        )

    def test_06a_tools_play_contract_sign_must_require_consent_on_refusal(self) -> None:
        """Finding 6a (HIGH): Direct command `contract sign` binds loans/charters and must NOT pass on player refusal."""
        allowed, reason = play_mod.check_direct_command_allowed(
            ["contract", "sign", "contract-0001"],
            "No, don't sign that! I'm still reading the terms.",
            agree_quote=None,
            scene_json={"time": "2260-08-14T07:00:00Z"},
            verifier_fn=None,
        )
        self.assertFalse(
            allowed,
            f"`contract sign` bypassed consent gate on explicit refusal (reason={reason!r})",
        )

    def test_06b_tools_play_readonly_board_and_appointment_list_must_not_be_blocked_as_irreversible(self) -> None:
        """Finding 6b (HIGH): Read-only `board` and `appointment list` must be allowlisted, not blocked as irreversible."""
        for argv in (["board"], ["board", "docks-concourse"], ["appointment", "list"]):
            with self.subTest(argv=argv):
                desc = play_mod._direct_command_descriptor(argv, scene_json={"time": "2260-08-14T07:00:00Z"})
                self.assertIsNone(
                    desc,
                    f"Read-only command {argv!r} was blocked by consent gate with descriptor {desc!r}",
                )

    def test_06c_tools_play_appointment_go_descriptor_must_not_report_zero_minutes(self) -> None:
        """Finding 6c (HIGH): `appointment go` fast-forwards hours/days and must describe its real time cost to the consent verifier."""
        scene = {
            "time": "2260-08-14T07:00:00Z",
            "promises": [
                {
                    "id": "prom-0001",
                    "to": "Wanjiru Lindqvist",
                    "text": "Meet at wanjiru-counter tomorrow at 09:00",
                    "due_at": "2260-08-15T09:00:00Z",
                }
            ],
        }
        desc = play_mod._direct_command_descriptor(["appointment", "go", "prom-0001"], scene_json=scene)
        self.assertIsNotNone(desc)
        self.assertGreater(
            int((desc.get("cost") or {}).get("minutes") or 0),
            0,
            f"`appointment go` reported 0 minutes to the consent verifier despite jumping 26 hours: {desc}",
        )


if __name__ == "__main__":
    unittest.main()
