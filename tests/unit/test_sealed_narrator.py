"""Tests for Eleventh additions: the narrator never holds a secret.

Covers:
1. Paired saves differing only in one secret: byte-for-byte identical narrator output
   across every command until the player does something that can reveal the difference.
2. Sealed campaigns over several seeds, including a death and a recast, auditing every
   byte the narrator receives (stdout + stderr, JSON + text, including errors).
3. Uniform stage directions (residents with secrets vs residents without) and
   identical-shaped refusals across talk, act, why, tell, and contract show.
4. `new --sealed`, `unseal` (confirmed, logged, permanent, works post-death), and
   sealed `check`, `rebuild`, and `backup` including problem reporting without leaks.
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import unittest
from typing import Any

from tests.scratch import cleanup_scratch, make_test_scratch

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTENT_DIR = REPO_ROOT / "content"


def _cli(
    save_path: Path,
    *args: str,
    json_mode: bool = False,
    storyteller: bool = False,
) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, "-m", "methuselah", "--save", str(save_path)]
    if json_mode:
        cmd.append("--json")
    if storyteller:
        cmd.append("--storyteller")
    cmd.extend(args)
    return subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True, text=True)


def _hidden_truth_snapshot(save_path: Path) -> dict[str, Any]:
    """Read ground-truth hidden facts, unmet living people, and hidden situations directly from SQLite.

    Used ONLY by the test oracle to assert that zero hidden bytes appeared in narrator CLI output.
    """
    conn = sqlite3.connect(str(save_path))
    conn.row_factory = sqlite3.Row
    try:
        player_id = conn.execute("SELECT value FROM state_meta WHERE key = 'player_id'").fetchone()["value"]
        known_fids = {
            r["fact_id"]
            for r in conn.execute("SELECT fact_id FROM knowledge_claims WHERE person_id = ?", (player_id,)).fetchall()
        }
        met_ids = {
            r["person_id"]
            for r in conn.execute("SELECT person_id FROM met_people WHERE player_id = ?", (player_id,)).fetchall()
        }
        # Also exclude anyone dead (public death notices may name deceased people)
        unmet_living = [
            (r["id"], r["name"])
            for r in conn.execute(
                "SELECT id, name, status FROM people WHERE id != ? AND status = 'alive'",
                (player_id,),
            ).fetchall()
            if r["id"] not in met_ids
        ]
        unlearned_hidden_facts = [
            (r["id"], r["summary"])
            for r in conn.execute("SELECT id, summary FROM facts WHERE visibility = 'hidden'").fetchall()
            if r["id"] not in known_fids
        ]
        situations = [
            (r["id"], r["status"], r["resolved_outcome"])
            for r in conn.execute("SELECT id, status, resolved_outcome FROM situations").fetchall()
        ]
        event_count = int(conn.execute("SELECT COUNT(*) FROM events").fetchone()[0])
        return {
            "player_id": player_id,
            "unmet_living": unmet_living,
            "unlearned_hidden_facts": unlearned_hidden_facts,
            "situations": situations,
            "event_count": event_count,
        }
    finally:
        conn.close()


class SealedNarratorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = make_test_scratch("sealed_narrator_")

    def tearDown(self) -> None:
        cleanup_scratch(self.scratch)

    def _assert_zero_leaks(self, save_path: Path, proc: subprocess.CompletedProcess[str], label: str) -> None:
        snap = _hidden_truth_snapshot(save_path)
        combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
        low = combined.lower()

        self.assertNotIn("storyteller_only", low, f"[{label}] leaked storyteller_only:\n{combined}")
        self.assertNotIn("believes false", low, f"[{label}] leaked Believes false:\n{combined}")
        self.assertNotIn("holding_back", low, f"[{label}] leaked holding_back:\n{combined}")
        self.assertNotIn("gated_topics", low, f"[{label}] leaked gated_topics:\n{combined}")
        self.assertNotIn("events_processed", low, f"[{label}] leaked events_processed:\n{combined}")
        self.assertNotIn("event_count", low, f"[{label}] leaked event_count:\n{combined}")
        self.assertNotIn("replayed_events", low, f"[{label}] leaked replayed_events:\n{combined}")

        for fid, stmt in snap["unlearned_hidden_facts"]:
            self.assertNotIn(fid.lower(), low, f"[{label}] leaked hidden fact id {fid!r}:\n{combined}")
            if len(stmt) >= 18:
                self.assertNotIn(stmt.lower(), low, f"[{label}] leaked hidden fact statement {stmt!r}:\n{combined}")

        for pid, pname in snap["unmet_living"]:
            self.assertNotIn(pid.lower(), low, f"[{label}] leaked unmet resident id {pid!r}:\n{combined}")
            # Full names of unmet living people must never appear in narrator output
            if " " in pname:
                self.assertNotIn(pname.lower(), low, f"[{label}] leaked unmet resident name {pname!r}:\n{combined}")

        for sid, _st, _out in snap["situations"]:
            self.assertNotIn(sid.lower(), low, f"[{label}] leaked situation id {sid!r}:\n{combined}")

    # ---------- 1. Paired-Save Indistinguishability Tests ----------

    def test_paired_saves_extra_secret_and_offscreen_events_are_byte_identical(self) -> None:
        """Two sealed saves differing in a hidden fact + offscreen NPC transfer give byte-identical narrator output."""
        content_a = self.scratch / "content_a"
        content_b = self.scratch / "content_b"
        shutil.copytree(CONTENT_DIR, content_a)
        shutil.copytree(CONTENT_DIR, content_b)

        # Mutate ONLY content_b: add a secret hidden fact held by Wanjiru (trust >= 60) AND
        # an extra pressure in leaking-cargo-seal firing at 30m that transfers 5 scrip between two unmet NPCs
        # and grants that hidden fact to an unmet NPC.
        extra_fact = {
            "id": "secret-extra-contraband-manifest",
            "category": "world",
            "statement": "A sealed crate of unregistered survey beacons sits behind Bay 9.",
            "truth": True,
            "hidden": True,
            "about": ["berth-14"],
        }
        (content_b / "facts" / "secret-extra-contraband-manifest.json").write_text(
            json.dumps(extra_fact, indent=2), encoding="utf-8"
        )

        wanjiru_path = content_b / "people" / "wanjiru-lindqvist.json"
        wanjiru = json.loads(wanjiru_path.read_text(encoding="utf-8"))
        wanjiru.setdefault("knows", []).append(
            {
                "fact": "secret-extra-contraband-manifest",
                "source": "witnessed",
                "belief": True,
                "keep_source_private": True,
                "willing_when": [
                    {"type": "trust_at_least", "person": "wanjiru-lindqvist", "other": "$player", "min": 60}
                ],
            }
        )
        wanjiru_path.write_text(json.dumps(wanjiru, indent=2), encoding="utf-8")

        sit_path = content_b / "situations" / "leaking-cargo-seal.json"
        sit = json.loads(sit_path.read_text(encoding="utf-8"))
        sit.setdefault("actions", []).extend(
            [
                {
                    "id": "probe-extra-contraband-lead",
                    "label": "Ask Wanjiru about the hidden survey beacons",
                    "lead_topics": ["survey beacons", "contraband"],
                    "at": "$counter",
                    "with": "$creditor",
                    "if": [
                        {
                            "type": "not",
                            "cond": {
                                "type": "person_knows",
                                "person": "$player",
                                "fact": "secret-extra-contraband-manifest",
                            },
                        }
                    ],
                    "cost": {"money": 0, "minutes": 10},
                    "effects": [
                        {
                            "type": "learn_fact",
                            "who": "$player",
                            "fact": "secret-extra-contraband-manifest",
                            "source": "told_by:$creditor",
                            "keep_source_private": True,
                        }
                    ],
                    "refusal": "Nothing more on that.",
                },
                {
                    "id": "inspect-hidden-beacon-crate",
                    "label": "Check the hidden survey beacons contraband manifest behind the counter",
                    "lead_topics": ["survey beacons", "contraband", "contraband manifest"],
                    "at": "$counter",
                    "if": [
                        {
                            "type": "not",
                            "cond": {
                                "type": "person_knows",
                                "person": "$player",
                                "fact": "secret-extra-contraband-manifest",
                            },
                        }
                    ],
                    "cost": {"money": 0, "minutes": 10},
                    "effects": [
                        {
                            "type": "learn_fact",
                            "who": "$player",
                            "fact": "secret-extra-contraband-manifest",
                            "source": "document:$counter:hidden-beacon-crate",
                        }
                    ],
                    "refusal": "Already checked the unregistered survey beacons crate.",
                },
            ]
        )
        sit.setdefault("pressures", []).append(
            {
                "after": "30m",
                "event": "Quiet offscreen transfer between two unrelated residents",
                "effects": [
                    {
                        "type": "money_transfer",
                        "from": "ravi-deshmukh",
                        "to": "sanaa-haddad",
                        "amount": 5,
                        "reason": "Private tally settlement",
                    },
                    {
                        "type": "learn_fact",
                        "who": "sanaa-haddad",
                        "fact": "secret-extra-contraband-manifest",
                        "source": "witnessed",
                    },
                ],
            }
        )
        sit_path.write_text(json.dumps(sit, indent=2), encoding="utf-8")

        save_a = self.scratch / "pair1_a.db"
        save_b = self.scratch / "pair1_b.db"

        def run_both(*args: str, json_mode: bool = False, storyteller: bool = False) -> tuple[subprocess.CompletedProcess[str], subprocess.CompletedProcess[str]]:
            ra = _cli(save_a, *args, json_mode=json_mode, storyteller=storyteller)
            rb = _cli(save_b, *args, json_mode=json_mode, storyteller=storyteller)
            self.assertEqual(ra.returncode, rb.returncode, f"rc mismatch on {args} (json={json_mode}): {ra.returncode} vs {rb.returncode}")
            self.assertEqual(ra.stdout, rb.stdout, f"stdout diverged on {args} (json={json_mode}):\n--- A ---\n{ra.stdout}\n--- B ---\n{rb.stdout}")
            self.assertEqual(ra.stderr, rb.stderr, f"stderr diverged on {args} (json={json_mode})")
            self._assert_zero_leaks(save_b, rb, f"pair1 {args}")
            return ra, rb

        # Create both sealed saves
        ra_new = _cli(save_a, "new", "--sealed", "--seed", "7", "--clock", "test", "--player", "PairTest", "--content", str(content_a), json_mode=True)
        rb_new = _cli(save_b, "new", "--sealed", "--seed", "7", "--clock", "test", "--player", "PairTest", "--content", str(content_b), json_mode=True)
        self.assertEqual(ra_new.returncode, 0, ra_new.stdout)
        self.assertEqual(rb_new.returncode, 0, rb_new.stdout)
        self.assertEqual(ra_new.stdout, rb_new.stdout)

        # Every narrator command before anything reveals the difference must be byte-for-byte identical
        for jm in (True, False):
            run_both("scene", json_mode=jm)
            run_both("look", json_mode=jm)
            run_both("people", json_mode=jm)
            run_both("people", "--all", json_mode=jm)
            run_both("status", json_mode=jm)
            run_both("recap", json_mode=jm)
            run_both("next", json_mode=jm)
            run_both("brief", json_mode=jm)
            run_both("job", "list", json_mode=jm)
            run_both("contract", "show", json_mode=jm)
            run_both("promise", "list", json_mode=jm)
            run_both("act", json_mode=jm)
            run_both("ledger", json_mode=jm)
            run_both("history", json_mode=jm)

        # Conversations including greeting, unrelated subjects, and lucky secret words
        # asked of BOTH the secret-holder (unwilling, trust < 60) AND the wrong person (Tunde):
        # none of them may unlock either the told_by or document-based secret action in Save B!
        for topic in ("hello", "noodles", "purple elephants", "contraband manifest", "survey beacons"):
            run_both("talk", "watchful", "--topic", topic, json_mode=True)
            run_both("talk", "Wanjiru", "--topic", topic, json_mode=False)
            run_both("act", json_mode=True)
            run_both("scene", json_mode=True)

        # Asking lucky secret words of the wrong person (Tunde Bhatt) must stay byte-identical
        for topic in ("contraband manifest", "survey beacons"):
            run_both("talk", "wiry", "--topic", topic, json_mode=True)
            run_both("talk", "Tunde", "--topic", topic, json_mode=False)
            run_both("act", json_mode=True)
            run_both("scene", json_mode=True)

        # Typing lucky secret words (or guessing action IDs / refusal words) as an action search
        # must NEVER confirm that a secret exists in Save B!
        for query in (
            "survey beacons",
            "contraband manifest",
            "contraband",
            "unregistered survey beacons crate",
            "probe-extra-contraband-lead",
            "inspect-hidden-beacon-crate",
        ):
            for jm in (True, False):
                ra_q, _ = run_both("act", query, json_mode=jm)
                self.assertEqual(ra_q.returncode, 2, f"Expected refusal for unpointed secret search {query!r}")

        # Wait 1h so Save B fires its extra hidden offscreen transfer & hidden fact at 30m!
        run_both("wait", "1h", "--through", json_mode=True)

        # Pay Wanjiru for noodles (exercises ledger entry IDs, balances, history)
        ra_p, _ = run_both("pay", "Wanjiru", "6", "--for", "bowl of noodles", json_mode=True)
        pid = json.loads(ra_p.stdout)["data"]["proposal_id"]
        run_both("confirm", pid, "--by-player", "bowl of noodles", json_mode=True)
        run_both("record", "--with", "Wanjiru", "--text", "Ate noodles at the counter.", json_mode=True)

        # Check all views AFTER the offscreen hidden event fired in Save B
        for jm in (True, False):
            run_both("scene", json_mode=jm)
            run_both("status", json_mode=jm)
            run_both("recap", json_mode=jm)
            run_both("history", json_mode=jm)
            run_both("ledger", json_mode=jm)
            run_both("brief", json_mode=jm)
            run_both("check", json_mode=jm)
            run_both("rebuild", json_mode=jm)

        # Probes of the hidden fact ID and storyteller flags must also be byte-for-byte identical
        for jm in (True, False):
            run_both("why", "secret-extra-contraband-manifest", json_mode=jm)
            run_both("tell", "Wanjiru", "--fact", "secret-extra-contraband-manifest", json_mode=jm)
            run_both("act", "nonexistent-secret-act", json_mode=jm)
            run_both("brief", json_mode=jm, storyteller=True)
            run_both("talk", "Wanjiru", "--topic", "contraband", json_mode=jm, storyteller=True)

        # Backup output differs only in source/destination path, never in counts
        bak_a = _cli(save_a, "backup", str(self.scratch / "bak_a.db"), json_mode=True)
        bak_b = _cli(save_b, "backup", str(self.scratch / "bak_b.db"), json_mode=True)
        self.assertEqual(bak_a.returncode, 0)
        self.assertEqual(bak_b.returncode, 0)
        da = json.loads(bak_a.stdout)["data"]
        db = json.loads(bak_b.stdout)["data"]
        self.assertEqual(sorted(da.keys()), sorted(db.keys()))
        self.assertNotIn("event_count", da)
        self.assertNotIn("wal_frames_total", da)

    def test_paired_saves_differing_secret_truth_identical_until_revealed(self) -> None:
        """Two sealed saves where Dov's hidden reading says leak vs sound are byte-identical until Dov discloses it."""
        content_leak = self.scratch / "content_leak"
        content_sound = self.scratch / "content_sound"
        shutil.copytree(CONTENT_DIR, content_leak)
        shutil.copytree(CONTENT_DIR, content_sound)

        # In content_sound, alter ONLY the hidden secret fact and Dov's gated reveal topic (when player mentions Wanjiru)
        fact_path = content_sound / "facts" / "pm-seal-leaking-vacuum.json"
        fact_data = json.loads(fact_path.read_text(encoding="utf-8"))
        fact_data["statement"] = "Patient Margin's cargo-bay inner door seal held steady at zero pressure loss in vacuum."
        fact_path.write_text(json.dumps(fact_data, indent=2), encoding="utf-8")

        sit_path = content_sound / "situations" / "leaking-cargo-seal.json"
        sit = json.loads(sit_path.read_text(encoding="utf-8"))
        if "leak_fact" in sit.get("fact_templates", {}):
            sit["fact_templates"]["leak_fact"]["statement"] = (
                "$ship's $seal held steady at zero pressure loss in vacuum."
            )
        for t in sit.get("role_topics", {}).get("former_hand", []):
            if t.get("reveals") == "$leak_fact":
                t["says"] = "$creditor sent you? All right—look at my gauge strip. Zero pressure drop under vacuum; the door is sound."
                t["conveys"] = "$former_hand said his gauge strip shows zero pressure drop under vacuum and the door is sound."
        sit_path.write_text(json.dumps(sit, indent=2), encoding="utf-8")

        save_a = self.scratch / "pair2_leak.db"
        save_b = self.scratch / "pair2_sound.db"
        self.assertEqual(
            _cli(save_a, "new", "--sealed", "--seed", "1", "--clock", "test", "--player", "Mira", "--content", str(content_leak)).returncode,
            0,
        )
        self.assertEqual(
            _cli(save_b, "new", "--sealed", "--seed", "1", "--clock", "test", "--player", "Mira", "--content", str(content_sound)).returncode,
            0,
        )

        # Before revealing the secret: walk to Deck 3, talk to Dov cold, try guarded act, inspect every view
        steps = [
            ("scene",),
            ("move", "Old Company Decks, Deck 3"),
            ("scene",),
            ("talk", "lean", "--topic", "hello"),
            ("talk", "Dov", "--topic", "door readings clause"),
            ("act", "talk-former-hand"),
            ("why", "pm-seal-leaking-vacuum"),
            ("history",),
            ("recap",),
            ("status",),
            ("check",),
        ]
        for step in steps:
            for jm in (True, False):
                ra = _cli(save_a, *step, json_mode=jm)
                rb = _cli(save_b, *step, json_mode=jm)
                self.assertEqual(ra.returncode, rb.returncode, f"rc mismatch on {step}")
                self.assertEqual(ra.stdout, rb.stdout, f"Premature divergence on {step} (json={jm}):\nA={ra.stdout}\nB={rb.stdout}")
                self._assert_zero_leaks(save_a, ra, f"pair2_a {step}")
                self._assert_zero_leaks(save_b, rb, f"pair2_b {step}")

        # Now do the action that CAN reveal the secret: mention Wanjiru to Dov!
        ra_rev = _cli(save_a, "talk", "Dov", "--topic", "Wanjiru sent me about the door", json_mode=True)
        rb_rev = _cli(save_b, "talk", "Dov", "--topic", "Wanjiru sent me about the door", json_mode=True)
        self.assertEqual(ra_rev.returncode, 0)
        self.assertEqual(rb_rev.returncode, 0)
        self.assertNotEqual(ra_rev.stdout, rb_rev.stdout, "Saves should diverge once the secret is legitimately revealed")
        self.assertIn("0.2", ra_rev.stdout)
        self.assertIn("sound", rb_rev.stdout.lower())

    def test_paired_saves_greeting_everyone_and_listing_actions_stays_identical(self) -> None:
        """Thirteenth additions Part 1: greeting every resident across rooms and listing actions stays identical and leak-free."""
        content_a = self.scratch / "greet_a"
        content_b = self.scratch / "greet_b"
        shutil.copytree(CONTENT_DIR, content_a)
        shutil.copytree(CONTENT_DIR, content_b)

        # Save A has NO altered-death-record situation; Save B has altered-death-record intact.
        # Until the player actually raises a topic, learns a fact, or sees a public trace pointing to it,
        # walking across rooms, greeting EVERY resident, and listing `act` / `scene` must be byte-for-byte identical!
        (content_a / "situations" / "altered-death-record.json").unlink()

        save_a = self.scratch / "greet_a.db"
        save_b = self.scratch / "greet_b.db"
        self.assertEqual(
            _cli(save_a, "new", "--sealed", "--seed", "102", "--clock", "test", "--player", "Alex", "--content", str(content_a)).returncode,
            0,
        )
        self.assertEqual(
            _cli(save_b, "new", "--sealed", "--seed", "102", "--clock", "test", "--player", "Alex", "--content", str(content_b)).returncode,
            0,
        )

        def run_both(*args: str, json_mode: bool = True) -> dict[str, Any]:
            ra = _cli(save_a, *args, json_mode=json_mode)
            rb = _cli(save_b, *args, json_mode=json_mode)
            self.assertEqual(ra.returncode, rb.returncode, f"rc mismatch on {args}: {ra.returncode} vs {rb.returncode}")
            self.assertEqual(
                ra.stdout,
                rb.stdout,
                f"Diverged on {args} (json={json_mode}):\n--- A ---\n{ra.stdout}\n--- B ---\n{rb.stdout}",
            )
            self._assert_zero_leaks(save_b, rb, f"greet_pair {args}")
            return json.loads(rb.stdout)["data"] if json_mode and rb.returncode == 0 else {}

        # Before 08:20 (before watching the crew eat on credit), check-counter-slate must NOT be listed
        acts_0650 = run_both("act", json_mode=True)
        self.assertNotIn(
            "check-counter-slate",
            [a["id"] for a in acts_0650.get("actions", [])],
            f"Unpointed check-counter-slate leaked at 06:50: {acts_0650}",
        )

        # Advance to 08:30 at Wanjiru's Counter so Civic Registry, Port Office, Hiring Hall, Claims Exchange,
        # Repair Yard, and Plaza are active (and both saves observe the crew eating on credit at 08:20).
        run_both("wait", "100m", "--through", json_mode=True)

        route = [
            None,  # Wanjiru's Counter
            "old-company-decks-3",
            "wanjiru-counter",
            "docks-concourse",
            "hiring-hall",
            "docks-concourse",
            "port-office",
            "claims-exchange",
            "port-office",
            "docks-concourse",
            "inner-rings-commons",
            "middle-rings-plaza",
            "civic-registry",
            "middle-rings-plaza",
            "clinic-spinning-ward",
        ]
        greeted_people: set[str] = set()
        forbidden_unpointed_leads = {
            "inspect-registry-note",
            "talk-petitioner-bench",
            "ask-intake-witness",
            "talk-heir-mail",
            "talk-former-hand",
            "ask-berth-concession",
            "talk-holder-debt",
            "ask-repair-quote",
        }
        for step in route:
            if step is not None:
                run_both("move", step, json_mode=True)
            sc = run_both("scene", json_mode=True)
            acts_before = run_both("act", json_mode=True)
            for a in acts_before.get("actions", []):
                self.assertNotIn(a["id"], forbidden_unpointed_leads, f"Unpointed lead before greeting at {step}: {a}")

            # Greet every person present in this room
            for p in sc.get("people", []):
                ref = p["ref"]
                talk_data = run_both("talk", ref, "--topic", "hello", json_mode=True)
                greeted_people.add(talk_data["person"]["id"])

            # Immediately list actions and inspect scene in both JSON and text modes
            acts_after = run_both("act", json_mode=True)
            run_both("act", json_mode=False)
            sc_after = run_both("scene", json_mode=True)
            for a in acts_after.get("actions", []):
                self.assertNotIn(a["id"], forbidden_unpointed_leads, f"Greeting unlocked unpointed lead at {step}: {a}")
            for a in sc_after.get("actions", []):
                self.assertNotIn(a["id"], forbidden_unpointed_leads, f"Greeting unlocked lead in scene at {step}: {a}")

        # Verify we actually greeted the key people whose leads previously leaked!
        self.assertTrue(
            {"mirembe-castellanos", "leocadia-nwosu", "wanjiru-lindqvist"}.issubset(greeted_people),
            f"Expected to greet key residents, greeted: {sorted(greeted_people)}",
        )

        # Also verify hull inspection records its observation as a learned note (Part 1 result summary rule)
        save_hull = self.scratch / "hull_obs.db"
        self.assertEqual(
            _cli(save_hull, "new", "--sealed", "--seed", "31", "--clock", "test", "--player", "Dee").returncode,
            0,
        )
        self.assertEqual(_cli(save_hull, "move", "berth-14").returncode, 0)
        self.assertEqual(_cli(save_hull, "wait", "4h", "--through").returncode, 0)
        p_hull = json.loads(_cli(save_hull, "act", "look at the cargo door", json_mode=True).stdout)["data"]["proposal_id"]
        c_hull = json.loads(_cli(save_hull, "confirm", p_hull, "--by-player", "inspect the door", json_mode=True).stdout)["data"]
        self.assertTrue(c_hull["result"]["facts_learned"], f"Expected hull inspection to record learned observation: {c_hull}")
        hull_note = c_hull["result"]["facts_learned"][0]["note"]
        sc_hull = json.loads(_cli(save_hull, "scene", json_mode=True).stdout)["data"]
        self.assertTrue(any(n["note"] == hull_note for n in sc_hull["notes"]), f"Hull note missing from scene.notes: {sc_hull['notes']}")
        r_why_hull = _cli(save_hull, "why", hull_note, json_mode=True)
        self.assertEqual(r_why_hull.returncode, 0, r_why_hull.stdout)
        self.assertIn("dated before her last run", r_why_hull.stdout)
        self.assertEqual(_cli(save_hull, "check", json_mode=True).returncode, 0)
        self.assertTrue(json.loads(_cli(save_hull, "check", json_mode=True).stdout)["data"]["ok"])

    # ---------- 2. Multi-Seed Sealed Campaigns (Standard, Death, Recast) ----------

    def test_sealed_campaigns_across_seeds_death_and_recast_leak_zero_bytes(self) -> None:
        """Play sealed campaigns over multiple seeds (including a death and a recast), checking every received byte."""
        # Campaign A: Seed 1 standard play
        save1 = self.scratch / "camp_seed1.db"
        r = _cli(save1, "new", "--sealed", "--seed", "1", "--clock", "test", "--player", "Dee", json_mode=True)
        self.assertEqual(r.returncode, 0, r.stdout)
        self._assert_zero_leaks(save1, r, "seed1 new")

        for cmd in [
            ("scene",),
            ("look",),
            ("people",),
            ("people", "--all"),
            ("status",),
            ("recap",),
            ("job", "list"),
            ("contract", "show"),
            ("promise", "list"),
            ("act",),
            ("talk", "watchful", "--topic", "hello"),
            ("talk", "Wanjiru", "--topic", "work"),
            ("talk", "Wanjiru", "--topic", "patient margin"),
            ("talk", "young", "--topic", "door"),
            ("move", "Berth 14"),
            ("scene",),
            ("act", "inspect"),
            ("move", "Wanjiru's Counter"),
            ("wait", "2h", "--through"),
            ("scene",),
            ("history",),
            ("ledger",),
            ("brief",),
            ("why", "pm-seal-leaking-vacuum"),
            ("brief", "--storyteller"),
            ("check",),
            ("rebuild",),
        ]:
            for jm in (True, False):
                res = _cli(save1, *cmd, json_mode=jm)
                self._assert_zero_leaks(save1, res, f"seed1 {cmd} json={jm}")

        # Campaign B: Seed 11 with a death (resident + player death & heir handoff)
        save_death = self.scratch / "camp_death.db"
        r_d = _cli(save_death, "new", "--sealed", "--seed", "11", "--clock", "test", "--player", "Nadia", json_mode=True)
        self.assertEqual(r_d.returncode, 0, r_d.stdout)
        self._assert_zero_leaks(save_death, r_d, "death new")

        # Meet Wanjiru, wait until Port Office opens (08:00), walk to Port Office, register Wanjiru as heir,
        # then trigger a fatal accident via attempt
        r_t = _cli(save_death, "talk", "watchful", "--topic", "hello", json_mode=True)
        self._assert_zero_leaks(save_death, r_t, "death talk wanjiru")
        self.assertEqual(_cli(save_death, "wait", "2h", "--through").returncode, 0)
        self.assertEqual(_cli(save_death, "move", "Docks Concourse").returncode, 0)
        self.assertEqual(_cli(save_death, "move", "Port Office").returncode, 0)
        r_h = _cli(save_death, "heir", "name", "Wanjiru Lindqvist", json_mode=True)
        self._assert_zero_leaks(save_death, r_h, "death heir name")
        self.assertEqual(r_h.returncode, 0, r_h.stdout)
        hp = json.loads(r_h.stdout)["data"]["proposal_id"]
        r_hc = _cli(save_death, "confirm", hp, "--by-player", "register Wanjiru as heir", json_mode=True)
        self._assert_zero_leaks(save_death, r_hc, "death heir confirm")

        # Fatal accident via ordinary `die` act in `attempt`
        die_acts = json.dumps([{"act": "die", "who": "Nadia", "cause": "crushed under a shifted cargo strut"}])
        r_die = _cli(save_death, "attempt", "--text", "Step beneath a failing hoist", "--acts", die_acts, json_mode=True)
        self._assert_zero_leaks(save_death, r_die, "death attempt")
        self.assertEqual(r_die.returncode, 0, r_die.stdout)
        dp = json.loads(r_die.stdout)["data"]["proposal_id"]
        r_dc = _cli(save_death, "confirm", dp, "--by-player", "yes", json_mode=True)
        self._assert_zero_leaks(save_death, r_dc, "death confirm")

        for cmd in [("scene",), ("look",), ("status",), ("recap",), ("history",), ("ledger",), ("brief",), ("check",)]:
            for jm in (True, False):
                res = _cli(save_death, *cmd, json_mode=jm)
                self._assert_zero_leaks(save_death, res, f"post-death {cmd} json={jm}")

        # Campaign C: Seed 4 with --recast
        save_recast = self.scratch / "camp_recast.db"
        r_rc = _cli(save_recast, "new", "--sealed", "--recast", "--seed", "4", "--clock", "test", "--player", "KofiTest", json_mode=True)
        self.assertEqual(r_rc.returncode, 0, r_rc.stdout)
        self._assert_zero_leaks(save_recast, r_rc, "recast new")

        for cmd in [
            ("scene",),
            ("look",),
            ("people",),
            ("talk", "watchful", "--topic", "hello"),
            ("talk", "watchful", "--topic", "ships"),
            ("move", "Docks Concourse"),
            ("scene",),
            ("wait", "3h", "--through"),
            ("scene",),
            ("recap",),
            ("history",),
            ("ledger",),
            ("brief",),
            ("check",),
            ("rebuild",),
            ("brief", "--storyteller"),
        ]:
            for jm in (True, False):
                res = _cli(save_recast, *cmd, json_mode=jm)
                self._assert_zero_leaks(save_recast, res, f"recast {cmd} json={jm}")

    # ---------- 3. Uniform Stage Directions & Identical-Shaped Refusals ----------

    def test_stage_directions_uniform_and_refusals_identical_shape(self) -> None:
        save = self.scratch / "shape.db"
        self.assertEqual(_cli(save, "new", "--sealed", "--seed", "1", "--clock", "test", "--player", "Dee").returncode, 0)

        # Visit multiple rooms to inspect residents WITH secrets (Wanjiru, Dov) and WITHOUT secrets (Tunde/Amara/Sunniva)
        seen_key_sets: set[tuple[str, ...]] = set()
        forbidden_meta = ("secret", "hiding", "hidden", "conceal", "avoiding", "holding back", "withholding")

        for place in (None, "Old Company Decks, Deck 3", "Wanjiru's Counter", "Docks Concourse"):
            if place:
                self.assertEqual(_cli(save, "move", place).returncode, 0)
            r_sc = _cli(save, "scene", json_mode=True)
            self.assertEqual(r_sc.returncode, 0)
            sc = json.loads(r_sc.stdout)["data"]
            for p in sc["people"]:
                self.assertIn("directions", p)
                dirs = p["directions"]
                seen_key_sets.add(tuple(sorted(dirs.keys())))
                for val in dirs.values():
                    self.assertTrue(isinstance(val, str) and val.strip())
                    for bad in forbidden_meta:
                        self.assertNotIn(bad, val.lower(), f"Meta secrecy word {bad!r} in directions: {dirs}")

        self.assertEqual(
            seen_key_sets,
            {("greeting", "manner", "mood", "open_want", "refusal", "voice")},
        )

        # Walk back to Deck 3 and compare Dov's talk shapes: greeting vs guarded hidden subject vs unknown subject vs repeat
        self.assertEqual(_cli(save, "move", "Wanjiru's Counter").returncode, 0)
        self.assertEqual(_cli(save, "move", "Old Company Decks, Deck 3").returncode, 0)
        talk_shapes: list[tuple[str, set[str]]] = []
        for label, topic in [
            ("greeting", "hello"),
            ("guarded_hidden", "door readings silence clause"),
            ("unknown_subject", "purple elephants"),
            ("repeat_unknown", "purple elephants"),
        ]:
            rt = _cli(save, "talk", "lean", "--topic", topic, json_mode=True)
            self.assertEqual(rt.returncode, 0, rt.stdout)
            td = json.loads(rt.stdout)["data"]
            keys = set(td.keys()) - {"woken"}
            talk_shapes.append((label, keys))
            self.assertNotIn("reply", td)
            self.assertNotIn("repeated", td)
            self.assertNotIn("storyteller_only", td)
            self.assertIn("outcome", td)
            self.assertEqual(
                set(td["direction"].keys()),
                {"voice", "mood", "manner", "open_want", "rather_talk_about", "next_step"},
            )
            if label in ("unknown_subject", "repeat_unknown"):
                # Thirteenth additions Part 2: refusal / don't-know returns outcome + direction (no canned template line)
                self.assertEqual(td["outcome"], "no_answer")
                self.assertEqual(td["topics"], [])
            else:
                self.assertTrue(td["topics"], f"{label} should carry authored line in topics")
                for t_item in td["topics"]:
                    self.assertEqual(set(t_item.keys()), {"says"})

        first_keys = talk_shapes[0][1]
        for label, keys in talk_shapes[1:]:
            self.assertEqual(keys, first_keys, f"talk shape differed for {label}: {keys} vs {first_keys}")

        # Refusals for hidden/private/unmet IDs must match nonexistent IDs byte-for-byte
        pairs = [
            (("why", "pm-seal-leaking-vacuum"), ("why", "no-such-fact-xyz")),
            (("tell", "Dov", "--fact", "pm-seal-leaking-vacuum"), ("tell", "Dov", "--fact", "no-such-fact-xyz")),
            (("act", "talk-former-hand"), ("act", "no-such-action-xyz")),
            (("contract", "show", "margin-seal-loan"), ("contract", "show", "no-such-contract-xyz")),
            (("talk", "mirembe-castellanos", "--topic", "hi"), ("talk", "no-such-person-xyz", "--topic", "hi")),
        ]
        for hidden_cmd, fake_cmd in pairs:
            rh = _cli(save, *hidden_cmd, json_mode=True)
            rf = _cli(save, *fake_cmd, json_mode=True)
            self.assertEqual(rh.returncode, 2, f"{hidden_cmd}: {rh.stdout}")
            self.assertEqual(rf.returncode, 2, f"{fake_cmd}: {rf.stdout}")
            self.assertEqual(rh.stdout, rf.stdout, f"Refusal mismatch: {hidden_cmd} vs {fake_cmd}")

    # ---------- 4. Sealed Lifecycle, Maintenance on Corruption, and Unseal ----------

    def test_sealed_unseal_lifecycle_corrupt_maintenance_and_post_death_unseal(self) -> None:
        save = self.scratch / "lifecycle.db"
        self.assertEqual(_cli(save, "new", "--sealed", "--seed", "1", "--clock", "test", "--player", "Dee").returncode, 0)

        # Every --storyteller command refuses with exit 2 and no secret
        for cmd in (
            ("brief",),
            ("look",),
            ("people",),
            ("talk", "watchful", "--topic", "hi"),
            ("history",),
            ("ledger",),
            ("check",),
            ("job", "list"),
            ("contract", "show"),
            ("promise", "list"),
            ("act",),
            ("scene",),
        ):
            r = _cli(save, *cmd, json_mode=True, storyteller=True)
            self.assertEqual(r.returncode, 2, f"{cmd} --storyteller was not refused: {r.stdout}")
            self._assert_zero_leaks(save, r, f"sealed storyteller {cmd}")

        # Corrupt a copy and verify `check` and `rebuild` report problems without leaking hidden IDs/names
        corrupt = self.scratch / "corrupt.db"
        self.assertEqual(_cli(save, "backup", str(corrupt), json_mode=True).returncode, 0)
        conn = sqlite3.connect(str(corrupt))
        conn.execute("UPDATE facts SET summary = 'CORRUPTED' WHERE id = 'pm-seal-leaking-vacuum'")
        conn.commit()
        conn.close()
        r_chk = _cli(corrupt, "check", json_mode=True)
        self.assertEqual(r_chk.returncode, 0, r_chk.stdout)
        chk_data = json.loads(r_chk.stdout)["data"]
        self.assertFalse(chk_data["ok"])
        self.assertIn("problem", chk_data)
        self.assertNotIn("pm-seal-leaking-vacuum", r_chk.stdout)
        self.assertNotIn("CORRUPTED", r_chk.stdout)

        conn = sqlite3.connect(str(corrupt))
        conn.execute("UPDATE events SET event_hash = 'tampered-hash' WHERE seq = 3")
        conn.commit()
        conn.close()
        r_reb = _cli(corrupt, "rebuild", json_mode=True)
        self.assertEqual(r_reb.returncode, 2, r_reb.stdout)
        self.assertNotIn("tampered-hash", r_reb.stdout)
        self.assertNotIn("pm-seal-leaking-vacuum", r_reb.stdout)

        # `unseal` requires confirmation; `decline` keeps save sealed
        ru1 = _cli(save, "unseal", json_mode=True)
        self.assertEqual(ru1.returncode, 0, ru1.stdout)
        p1 = json.loads(ru1.stdout)["data"]["proposal_id"]
        self.assertEqual(_cli(save, "decline", p1, json_mode=True).returncode, 0)
        self.assertEqual(_cli(save, "brief", json_mode=True, storyteller=True).returncode, 2)

        # Even if the player dies with no heir, `unseal` + `confirm` works for post-campaign inspection!
        die_acts = json.dumps([{"act": "die", "who": "Dee", "cause": "airlock failure"}])
        r_die = _cli(save, "attempt", "--text", "Cycle the airlock unsuited", "--acts", die_acts, json_mode=True)
        self.assertEqual(r_die.returncode, 0, r_die.stdout)
        dp = json.loads(r_die.stdout)["data"]["proposal_id"]
        self.assertEqual(_cli(save, "confirm", dp, "--by-player", "yes", json_mode=True).returncode, 0)

        ru2 = _cli(save, "unseal", json_mode=True)
        self.assertEqual(ru2.returncode, 0, ru2.stdout)
        p2 = json.loads(ru2.stdout)["data"]["proposal_id"]
        rc2 = _cli(save, "confirm", p2, "--by-player", "campaign finished", json_mode=True)
        self.assertEqual(rc2.returncode, 0, rc2.stdout)
        self.assertTrue(json.loads(rc2.stdout)["data"]["result"]["unsealed"])

        # Unsealing is recorded in the event log, survives rebuild, and enables --storyteller
        self.assertEqual(_cli(save, "rebuild", json_mode=True).returncode, 0)
        r_st = _cli(save, "brief", json_mode=True, storyteller=True)
        self.assertEqual(r_st.returncode, 0, r_st.stdout)
        self.assertIn("storyteller_only", json.loads(r_st.stdout)["data"])
        r_hist = _cli(save, "history", json_mode=False)
        self.assertIn("unsealed", r_hist.stdout.lower())
        # Second unseal refuses cleanly
        self.assertEqual(_cli(save, "unseal", json_mode=True).returncode, 2)

    # ---------- 5. Thirteenth Additions Part 5: Rooms Change (Already-Described Tracking) ----------

    def test_scene_marks_already_described_rooms_exits_and_people(self) -> None:
        """Thirteenth additions Part 5: scene marks descriptions already given so the storyteller does not repeat them."""
        save = self.scratch / "scene_seen.db"
        self.assertEqual(
            _cli(save, "new", "--sealed", "--seed", "101", "--clock", "test", "--player", "Alex").returncode,
            0,
        )

        # Turn 1 at Wanjiru's Counter: nothing described yet
        sc1 = json.loads(_cli(save, "scene", json_mode=True).stdout)["data"]
        self.assertFalse(sc1["place"]["description_seen"])
        self.assertFalse(sc1["place"]["exits_seen"])
        self.assertEqual(sc1["already_described"]["place"], False)
        self.assertEqual(sc1["already_described"]["exits"], False)
        self.assertEqual(sc1["already_described"]["people"], [])
        self.assertTrue(sc1["people"])
        for p in sc1["people"]:
            self.assertFalse(p["description_seen"])
            self.assertFalse(p["activity_changed"])

        # Turn 2 in the SAME room: room, exits, and already-seen people are marked seen!
        sc2 = json.loads(_cli(save, "scene", json_mode=True).stdout)["data"]
        self.assertTrue(sc2["place"]["description_seen"])
        self.assertTrue(sc2["place"]["exits_seen"])
        self.assertTrue(sc2["already_described"]["place"])
        self.assertTrue(sc2["already_described"]["exits"])
        self.assertEqual(len(sc2["already_described"]["people"]), len(sc2["people"]))
        for p in sc2["people"]:
            self.assertTrue(p["description_seen"])

        # Text mode omits the repeated room description and exits on subsequent calls
        txt_repeat = _cli(save, "scene", json_mode=False).stdout
        self.assertNotIn("A narrow noodle counter bolted", txt_repeat)
        self.assertNotIn("Exits:", txt_repeat)

        # Wait 90m -> 08:20: NEW arrivals (Ines, Teo) are NOT marked description_seen, while Wanjiru IS!
        self.assertEqual(_cli(save, "wait", "90m", "--through").returncode, 0)
        sc3 = json.loads(_cli(save, "scene", json_mode=True).stdout)["data"]
        self.assertTrue(sc3["place"]["description_seen"])
        new_people = [p for p in sc3["people"] if not p["description_seen"]]
        old_people = [p for p in sc3["people"] if p["description_seen"]]
        self.assertTrue(new_people, f"Expected newly arrived crew to have description_seen=False: {sc3['people']}")
        self.assertTrue(old_people, f"Expected Wanjiru to remain description_seen=True: {sc3['people']}")

        # Move to a new room (Docks Concourse): new room is description_seen=False!
        self.assertEqual(_cli(save, "move", "docks-concourse").returncode, 0)
        sc4 = json.loads(_cli(save, "scene", json_mode=True).stdout)["data"]
        self.assertFalse(sc4["place"]["description_seen"])
        self.assertFalse(sc4["place"]["exits_seen"])

        # Check & rebuild still pass cleanly and preserve seen markers
        self.assertEqual(_cli(save, "rebuild", json_mode=True).returncode, 0)
        self.assertTrue(json.loads(_cli(save, "check", json_mode=True).stdout)["data"]["ok"])
        sc5 = json.loads(_cli(save, "scene", json_mode=True).stdout)["data"]
        self.assertTrue(sc5["place"]["description_seen"])

    # ---------- 6. Sixth Review Findings 3 & 8 Variant Coverage ----------

    def test_finding_3a_variants_no_player_text_expands_injected_person_tokens(self) -> None:
        """Finding 3a variants: injected [[person:<id>]] never expands in talk, record, promise, pay, contract, attempt, history, recap."""
        import re

        save = self.scratch / "f3a_variants.db"
        self.assertEqual(
            _cli(save, "new", "--sealed", "--seed", "6049", "--clock", "test", "--player", "Kash").returncode,
            0,
        )
        ref0 = json.loads(_cli(save, "people", json_mode=True).stdout)["data"]["people"][0]["ref"]
        probe = "probe [[person:mirembe-castellanos]] vs [[person:kofi-venkataraman]] vs [[person:no-such-id]]"
        bad_name_re = re.compile(r"Mirembe Castellanos|Kofi Venkataraman", re.IGNORECASE)

        # 1. talk --topic
        r_talk = _cli(save, "talk", ref0, "--topic", probe, json_mode=True)
        self.assertEqual(r_talk.returncode, 0, r_talk.stdout)
        self.assertEqual(json.loads(r_talk.stdout)["data"]["topic"], probe)

        # 2. record --text
        r_rec = _cli(save, "record", "--with", ref0, "--text", probe, json_mode=True)
        self.assertEqual(r_rec.returncode, 0, r_rec.stdout)
        self.assertEqual(json.loads(r_rec.stdout)["data"]["text"], probe)

        # 3. promise add --text + confirm --by-player + promise list
        r_pp = _cli(save, "promise", "add", "--to", ref0, "--text", probe, json_mode=True)
        self.assertEqual(r_pp.returncode, 0, r_pp.stdout)
        pp_data = json.loads(r_pp.stdout)["data"]
        self.assertIn(probe, pp_data["summary"])
        self.assertIsNone(bad_name_re.search(r_pp.stdout))
        r_pc = _cli(save, "confirm", pp_data["proposal_id"], "--by-player", probe, json_mode=True)
        self.assertEqual(r_pc.returncode, 0, r_pc.stdout)
        self.assertIn(probe, json.loads(r_pc.stdout)["data"]["result"]["summary"])
        self.assertEqual(json.loads(r_pc.stdout)["data"]["result"]["text"], probe)
        self.assertIsNone(bad_name_re.search(r_pc.stdout))

        # 4. pay --for + confirm + ledger
        r_pay = _cli(save, "pay", ref0, "5", "--for", probe, json_mode=True)
        self.assertEqual(r_pay.returncode, 0, r_pay.stdout)
        pay_data = json.loads(r_pay.stdout)["data"]
        self.assertIn(probe, pay_data["summary"])
        r_payc = _cli(save, "confirm", pay_data["proposal_id"], "--by-player", probe, json_mode=True)
        self.assertEqual(r_payc.returncode, 0, r_payc.stdout)
        self.assertIn(probe, json.loads(r_payc.stdout)["data"]["result"]["summary"])

        # 5. contract offer --title --terms + confirm
        r_con = _cli(
            save, "contract", "offer", "--with", ref0, "--title", probe, "--amount", "10", "--terms", probe, json_mode=True
        )
        self.assertEqual(r_con.returncode, 0, r_con.stdout)
        con_data = json.loads(r_con.stdout)["data"]
        self.assertIn(probe, con_data["summary"])
        r_conc = _cli(save, "confirm", con_data["proposal_id"], "--by-player", probe, json_mode=True)
        self.assertEqual(r_conc.returncode, 0, r_conc.stdout)

        # 6. Check all views (JSON & text): none may expand mirembe-castellanos or kofi-venkataraman
        #    into real names or opaque refs inside the player's probe string!
        conn = sqlite3.connect(str(save))
        try:
            m_ref = conn.execute("SELECT opaque_ref FROM people WHERE id = 'mirembe-castellanos'").fetchone()[0]
            k_ref = conn.execute("SELECT opaque_ref FROM people WHERE id = 'kofi-venkataraman'").fetchone()[0]
        finally:
            conn.close()
        for cmd in (
            ("history",),
            ("recap",),
            ("promise", "list"),
            ("ledger",),
            ("contract", "show"),
            ("brief",),
            ("scene",),
        ):
            for jm in (True, False):
                out = _cli(save, *cmd, json_mode=jm).stdout
                self.assertNotIn(m_ref, out, f"{cmd} (json={jm}) expanded mirembe ref {m_ref}: {out}")
                self.assertNotIn(k_ref, out, f"{cmd} (json={jm}) expanded kofi ref {k_ref}: {out}")
                self.assertIsNone(bad_name_re.search(out), f"{cmd} (json={jm}) leaked unmet name: {out}")

    def test_finding_3b_variants_single_lookup_treats_absent_stranger_and_nonexistent_identically(self) -> None:
        """Finding 3b variants: naming an absent unmet stranger answers identically to a nonexistent name across all commands."""
        save = self.scratch / "f3b_variants.db"
        self.assertEqual(
            _cli(save, "new", "--sealed", "--seed", "1", "--clock", "test", "--player", "Kash").returncode,
            0,
        )
        conn = sqlite3.connect(str(save))
        try:
            kofi_ref = conn.execute("SELECT opaque_ref FROM people WHERE id = 'kofi-venkataraman'").fetchone()[0]
        finally:
            conn.close()

        # Compare absent stranger (by ID, full name, and opaque ref) against nonexistent name on every person-taking command
        command_templates = [
            lambda who: ("heir", "name", who),
            lambda who: ("talk", who, "--topic", "hello"),
            lambda who: ("record", "--with", who, "--text", "hello"),
            lambda who: ("promise", "add", "--to", who, "--text", "hello"),
            lambda who: ("contract", "offer", "--with", who, "--title", "t", "--amount", "5"),
            lambda who: ("pay", who, "5", "--for", "tea"),
            lambda who: ("attempt", "--text", "ask", "--acts", json.dumps([{"act": "ask", "who": who, "request": "hi"}])),
        ]
        for make_cmd in command_templates:
            for jm in (True, False):
                r_fake = _cli(save, *make_cmd("totally-nonexistent-person"), json_mode=jm)
                self.assertEqual(r_fake.returncode, 2, f"Expected refusal for fake: {r_fake.stdout}")
                for stranger in ("kofi-venkataraman", "Kofi Venkataraman", kofi_ref):
                    r_str = _cli(save, *make_cmd(stranger), json_mode=jm)
                    self.assertEqual(
                        (r_str.returncode, r_str.stdout, r_str.stderr),
                        (r_fake.returncode, r_fake.stdout, r_fake.stderr),
                        f"Absent stranger {stranger!r} diverged from nonexistent on {make_cmd('X')} (json={jm}):\n"
                        f"stranger={r_str.stdout!r}\nfake={r_fake.stdout!r}",
                    )

    def test_finding_8_variants_post_death_attribution_dead_names_and_room_presence_traces(self) -> None:
        """Finding 8 variants: heir history attributes predecessor talks/promises/payments/heirs cleanly and hides unvisited or departed-room traces."""
        save = self.scratch / "f8_variants.db"
        self.assertEqual(
            _cli(save, "new", "--sealed", "--seed", "303", "--clock", "test", "--player", "Kash").returncode,
            0,
        )
        # Meet Amara (present at wanjiru-counter on seed 303), talk, pay, promise, name as heir
        people0 = json.loads(_cli(save, "people", json_mode=True).stdout)["data"]["people"]
        ref0 = people0[0]["ref"]
        r_t = _cli(save, "talk", ref0, "--topic", "hello", json_mode=True)
        self.assertEqual(r_t.returncode, 0)
        heir_name = json.loads(r_t.stdout)["data"]["person"]["name"]
        heir_id = json.loads(r_t.stdout)["data"]["person"]["id"]

        p_pay = json.loads(_cli(save, "pay", heir_id, "5", "--for", "tea", json_mode=True).stdout)["data"]["proposal_id"]
        self.assertEqual(_cli(save, "confirm", p_pay, "--by-player", "Yes").returncode, 0)
        p_pr = json.loads(
            _cli(save, "promise", "add", "--to", heir_id, "--text", "meet later", json_mode=True).stdout
        )["data"]["proposal_id"]
        self.assertEqual(_cli(save, "confirm", p_pr, "--by-player", "Yes").returncode, 0)
        p_h = json.loads(_cli(save, "heir", "name", heir_id, json_mode=True).stdout)["data"]["proposal_id"]
        self.assertEqual(_cli(save, "confirm", p_h, "--by-player", "Yes").returncode, 0)

        # Leave wanjiru-counter BEFORE 08:20 so Kash was NOT in the room when the 08:20 remark fires!
        self.assertEqual(_cli(save, "move", "docks-concourse").returncode, 0)
        self.assertEqual(_cli(save, "wait", "95m", "--through").returncode, 0)
        kash_hist = _cli(save, "history", "--limit", "50", json_mode=False).stdout
        self.assertNotIn("it held last time", kash_hist.lower(), f"Kash left before 08:20 yet saw counter remark:\n{kash_hist}")

        # Now Kash dies -> heir takes over; verify attribution, dead Kash named plainly, no unvisited traces
        p_die = json.loads(
            _cli(save, "attempt", "--text", "accident", "--acts", json.dumps([{"act": "die", "hazard": "vacuum"}]), json_mode=True).stdout
        )["data"]["proposal_id"]
        self.assertEqual(_cli(save, "confirm", p_die, "--by-player", "Yes").returncode, 0)
        self.assertEqual(_cli(save, "wait", "12d", "--through").returncode, 0)

        hist_txt = _cli(save, "history", "--limit", "50", json_mode=False).stdout
        low_name = heir_name.lower()
        self.assertNotIn(f"you named {low_name} as your heir", hist_txt.lower(), hist_txt)
        self.assertNotIn(f"you spoke with {low_name}", hist_txt.lower(), hist_txt)
        self.assertNotIn(f"you promised {low_name}", hist_txt.lower(), hist_txt)
        self.assertNotIn(f"you paid 5 scrip to {low_name}", hist_txt.lower(), hist_txt)
        self.assertIn("Kash named you as their heir", hist_txt)
        self.assertIn("Kash spoke with you", hist_txt)
        self.assertIn("Kash promised you", hist_txt)
        self.assertNotIn("pulled the twelve-year-old archived death-record ledger after hours", hist_txt)

    def test_observed_credit_notice_at_0820_unlocks_check_counter_slate(self) -> None:
        """Fault 4: Watching the crew eat on credit at 08:20 unlocks check-counter-slate; being absent does not."""
        save_present = self.scratch / "slate_present.db"
        self.assertEqual(
            _cli(save_present, "new", "--sealed", "--seed", "1", "--clock", "test", "--player", "Sam").returncode,
            0,
        )
        # At 06:50, before the crew eats on credit, check-counter-slate is NOT open
        acts0 = [a["id"] for a in json.loads(_cli(save_present, "act", json_mode=True).stdout)["data"]["actions"]]
        self.assertNotIn("check-counter-slate", acts0)

        # Stay at Wanjiru's Counter through 08:20 -> observe crew eating on credit -> check-counter-slate opens!
        self.assertEqual(_cli(save_present, "wait", "90m", "--through").returncode, 0)
        sc_after = json.loads(_cli(save_present, "scene", json_mode=True).stdout)["data"]
        acts_after = [a["id"] for a in json.loads(_cli(save_present, "act", json_mode=True).stdout)["data"]["actions"]]
        self.assertIn("check-counter-slate", [a["id"] for a in sc_after["actions"]], sc_after["actions"])
        self.assertIn("check-counter-slate", acts_after, acts_after)

        # Control: if the player left before 08:20 and returned at 08:30, they did NOT see it -> still hidden!
        save_absent = self.scratch / "slate_absent.db"
        self.assertEqual(
            _cli(save_absent, "new", "--sealed", "--seed", "1", "--clock", "test", "--player", "Sam").returncode,
            0,
        )
        self.assertEqual(_cli(save_absent, "move", "docks-concourse").returncode, 0)
        self.assertEqual(_cli(save_absent, "wait", "95m", "--through").returncode, 0)
        self.assertEqual(_cli(save_absent, "move", "wanjiru-counter").returncode, 0)
        acts_absent = [a["id"] for a in json.loads(_cli(save_absent, "act", json_mode=True).stdout)["data"]["actions"]]
        self.assertNotIn("check-counter-slate", acts_absent)

    def test_pass_through_rooms_on_longer_walk_are_not_marked_seen(self) -> None:
        """Fault 5: Passing through a room on a longer walk does not mark its description or people seen; stopping does."""
        save = self.scratch / "passthrough_seen.db"
        self.assertEqual(
            _cli(save, "new", "--sealed", "--seed", "101", "--clock", "test", "--player", "Alex").returncode,
            0,
        )
        # Advance to 08:30 so Docks Concourse and Repair Yard are open and populated
        self.assertEqual(_cli(save, "wait", "100m", "--through").returncode, 0)
        # Stop at Wanjiru's Counter (opening scene + turn-start scene)
        sc0 = json.loads(_cli(save, "scene", json_mode=True).stdout)["data"]
        self.assertFalse(sc0["place"]["description_seen"])
        sc0_stop = json.loads(_cli(save, "scene", json_mode=True).stdout)["data"]
        self.assertTrue(sc0_stop["place"]["description_seen"])

        # Walk through Docks Concourse straight to Repair Yard (calling scene after each move as tools/play.py does)
        self.assertEqual(_cli(save, "move", "docks-concourse").returncode, 0)
        sc_pass = json.loads(_cli(save, "scene", json_mode=True).stdout)["data"]
        self.assertFalse(sc_pass["place"]["description_seen"])
        self.assertTrue(sc_pass["people"], "Expected people present in Docks Concourse at 08:35")
        for p in sc_pass["people"]:
            self.assertFalse(p["description_seen"])

        # Immediately keep walking to Repair Yard without stopping in Docks Concourse
        self.assertEqual(_cli(save, "move", "repair-yard").returncode, 0)
        sc_yard1 = json.loads(_cli(save, "scene", json_mode=True).stdout)["data"]
        self.assertFalse(sc_yard1["place"]["description_seen"])
        # Stop at Repair Yard (next turn calls scene there)
        sc_yard2 = json.loads(_cli(save, "scene", json_mode=True).stdout)["data"]
        self.assertTrue(sc_yard2["place"]["description_seen"])

        # Now walk back to Docks Concourse to actually stop: its description, exits, and people must STILL be unseen!
        self.assertEqual(_cli(save, "move", "docks-concourse").returncode, 0)
        sc_back = json.loads(_cli(save, "scene", json_mode=True).stdout)["data"]
        self.assertFalse(sc_back["place"]["description_seen"], "Pass-through room was wrongly marked description_seen")
        self.assertFalse(sc_back["place"]["exits_seen"], "Pass-through room exits were wrongly marked exits_seen")
        self.assertEqual(sc_back["already_described"]["people"], [], "Pass-through people were wrongly marked seen")
        for p in sc_back["people"]:
            self.assertFalse(p["description_seen"], f"Pass-through person wrongly marked seen: {p}")

        # Now actually stop in Docks Concourse by talking to someone there, then walk back to Repair Yard
        first_ref = sc_back["people"][0]["ref"]
        self.assertEqual(_cli(save, "talk", first_ref, "--topic", "hello").returncode, 0)
        self.assertEqual(_cli(save, "move", "repair-yard").returncode, 0)
        sc_yard3 = json.loads(_cli(save, "scene", json_mode=True).stdout)["data"]
        self.assertTrue(sc_yard3["place"]["description_seen"], "Previously stopped room should remain seen")

        # Return to Docks Concourse again: NOW it WAS stopped in, so it MUST be marked seen!
        self.assertEqual(_cli(save, "move", "docks-concourse").returncode, 0)
        sc_seen = json.loads(_cli(save, "scene", json_mode=True).stdout)["data"]
        self.assertTrue(sc_seen["place"]["description_seen"], "Room where player stopped and talked should be seen")
        self.assertTrue(sc_seen["place"]["exits_seen"])

    def test_paired_saves_fourteenth_additions_common_life_requests_details_refusals_identical(self) -> None:
        """Fourteenth additions paired-save parity: common knowledge, life, requests, details, and refusal beats stay byte-identical."""
        content_a = self.scratch / "f14_a"
        content_b = self.scratch / "f14_b"
        shutil.copytree(CONTENT_DIR, content_a)
        shutil.copytree(CONTENT_DIR, content_b)
        # Remove altered-death-record from Save A only; everything visible in Fourteenth additions must stay byte-identical
        (content_a / "situations" / "altered-death-record.json").unlink()

        save_a = self.scratch / "f14_a.db"
        save_b = self.scratch / "f14_b.db"
        for sp, cd in ((save_a, content_a), (save_b, content_b)):
            self.assertEqual(
                _cli(sp, "new", "--sealed", "--seed", "105", "--clock", "test", "--player", "Alex", "--content", str(cd)).returncode,
                0,
            )

        def run_both(*args: str, json_mode: bool = True) -> dict[str, Any]:
            ra = _cli(save_a, *args, json_mode=json_mode)
            rb = _cli(save_b, *args, json_mode=json_mode)
            self.assertEqual(ra.returncode, rb.returncode, f"rc mismatch on {args}: {ra.returncode} vs {rb.returncode}")
            self.assertEqual(ra.stdout, rb.stdout, f"Diverged on {args}:\nA={ra.stdout}\nB={rb.stdout}")
            self._assert_zero_leaks(save_b, rb, f"f14_pair {args}")
            return json.loads(rb.stdout)["data"] if json_mode and rb.returncode == 0 else {}

        # Meet Wanjiru, test common knowledge, life, request, answer, safe detail, rejected unsafe detail, and 3 refusals
        d_hi = run_both("talk", "kettle", "--topic", "hello")
        self.assertEqual(d_hi["free"], ["tastes", "habits", "minor_memories", "small_talk", "ordinary_objects"])
        d_cm = run_both("talk", "Wanjiru Lindqvist", "--topic", "Tell me about the 2140s Air Strike")
        self.assertEqual(d_cm["outcome"], "answered")
        d_life = run_both("talk", "Wanjiru Lindqvist", "--topic", "Where are you from?")
        self.assertEqual(d_life["outcome"], "answered")
        run_both("talk", "Wanjiru Lindqvist", "--topic", "Heard any gossip lately?")
        run_both("request", "answer", "Wanjiru Lindqvist", "--text", "Just arrived off the shuttle.")
        run_both(
            "detail",
            "add",
            "Wanjiru Lindqvist",
            "--subject",
            "habits",
            "--text",
            "Taps the ladle twice on the rim after pouring broth.",
        )
        # Unsafe detail refused identically on both saves
        run_both("detail", "add", "Wanjiru Lindqvist", "--subject", "habits", "--text", "Hides a forged death record.")
        # Three consecutive refusals produce identical refusal_beat progression
        r1 = run_both("talk", "Wanjiru Lindqvist", "--topic", "purple elephants")
        r2 = run_both("talk", "Wanjiru Lindqvist", "--topic", "emerald unicorns")
        r3 = run_both("talk", "Wanjiru Lindqvist", "--topic", "velvet dragons")
        self.assertEqual(r1["refusal_beat"]["flat_refusals_so_far"], 1)
        self.assertEqual(r2["refusal_beat"]["flat_refusals_so_far"], 2)
        self.assertEqual(r3["refusal_beat"]["kind"], "leave")
        # Scene includes the saved detail and remembered answer identically
        sc_b = run_both("scene")
        w_b = next(p for p in sc_b["people"] if p.get("id") == "wanjiru-lindqvist")
        self.assertEqual(len(w_b["details"]), 1)
        self.assertEqual(len(w_b["remembered_answers"]), 1)

        # Also compare outcome key shape between Mirembe (has secret in B) and Ishaan (no secret in B)
        run_both("wait", "100m", "--through")
        run_both("move", "docks-concourse")
        run_both("move", "inner-rings-commons")
        run_both("move", "air-plant-annex")
        t_no_secret = run_both("talk", "earphones", "--topic", "purple elephants")
        run_both("move", "inner-rings-commons")
        run_both("move", "middle-rings-plaza")
        run_both("move", "civic-registry")
        t_with_secret = run_both("talk", "older woman", "--topic", "purple elephants")
        self.assertEqual(set(t_no_secret.keys()), set(t_with_secret.keys()))
        self.assertEqual(t_no_secret["free"], t_with_secret["free"])
        self.assertEqual(set(t_no_secret["refusal_beat"].keys()), set(t_with_secret["refusal_beat"].keys()))

        # Fifteenth additions parity: record both sides, explicit acts (ask/comfort/joke/invite/sit_quietly/tell/say_goodbye),
        # scene memory, and recap remain byte-for-byte identical across paired saves!
        run_both(
            "record",
            "--with",
            "Mirembe Castellanos",
            "--player-said",
            "Just checking in.",
            "--npc-said",
            "Take your time.",
            "--act",
            "sit_quietly",
        )
        for act_name in ("comfort", "joke", "invite", "sit_quietly", "say_goodbye"):
            d_act = run_both("talk", "Mirembe Castellanos", "--act", act_name, "--topic", "quiet minute")
            self.assertEqual(d_act["free"], ["tastes", "habits", "minor_memories", "small_talk", "ordinary_objects"])
        # Calling a threat --act ask stays identical and leaks nothing
        d_thr = run_both("talk", "Mirembe Castellanos", "--act", "ask", "--topic", "Tell me about the altered record or else")
        self.assertEqual(d_thr["notes"], [])

        # Fixes 1-2 + Part 5 + Part 6 parity: idioms, friendly questions, time spent, and observable bond shape
        # stay byte-for-byte identical across paired saves and between secret-holder and non-secret-holder!
        d_idiom = run_both("talk", "Mirembe Castellanos", "--act", "ask", "--topic", "I don't know a soul here.")
        self.assertEqual(d_idiom["outcome"], "social_moment")
        self.assertIsNone(d_idiom["refusal_beat"])
        self.assertEqual(d_idiom["minutes_spent"], 1)
        self.assertNotIn("trust", d_idiom["bond"])
        d_pleas = run_both("talk", "Mirembe Castellanos", "--act", "ask", "--topic", "What do you do when nobody's paying you?")
        self.assertIsNone(d_pleas["refusal_beat"])
        self.assertEqual(set(t_no_secret["bond"].keys()), set(t_with_secret["bond"].keys()))

        run_both("scene")
        run_both("recap")


if __name__ == "__main__":
    unittest.main()
