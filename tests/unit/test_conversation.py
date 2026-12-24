"""Unit tests for Seventh additions Conversation engine:
- Choosing one best topic (at most two for distinct multi-part questions)
- Non-repetition within the same talk (move on or repeat_reply)
- Sticking offer refusals (suppressed until positively asked again)
- No fact IDs, no truth values, and no 'Believes false' in player talk (text & JSON)
- Save-stable opaque note refs accepted by tell and why
- Greetings and unique per-resident waking reactions
- Naming people by any clear phrase from description or place
- Storyteller talk returning every matching topic, held-back items, and plain-English why
- Replay of exact lines Dee (seed 11) and Cole (seed 12) typed
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import unittest

from methuselah.engine import Engine
from tests.scratch import cleanup_scratch, make_test_scratch

REPO_ROOT = Path(__file__).resolve().parents[2]
REAL_CONTENT = REPO_ROOT / "content"


class ConversationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = make_test_scratch(self.id(), "unit-conv")

    def tearDown(self) -> None:
        cleanup_scratch(self.scratch)

    def _cli(self, db: Path, *args: str, json_mode: bool = False) -> subprocess.CompletedProcess[str]:
        cmd = [sys.executable, "-m", "methuselah", "--save", str(db)]
        if json_mode:
            cmd.append("--json")
        cmd.extend(args)
        return subprocess.run(cmd, capture_output=True, text=True, cwd=str(REPO_ROOT))

    def test_dee_exact_lines_greetings_phrases_waking_and_no_fact_leaks(self) -> None:
        db = self.scratch / "dee-seed11.db"
        self.assertEqual(
            self._cli(db, "new", "--seed", "11", "--content", "content", "--clock", "test").returncode,
            0,
        )

        # 1. Ambiguous 'woman' still refuses cleanly without leaking unmet names
        r_ambig = self._cli(db, "talk", "woman", "--topic", "hello, sorry, what is this place")
        self.assertEqual(r_ambig.returncode, 2)
        self.assertIn("more than one", r_ambig.stdout.lower())
        self.assertNotIn("wanjiru", r_ambig.stdout.lower())
        self.assertNotIn("amara", r_ambig.stdout.lower())

        # 2. Clear phrase "the woman behind the counter" resolves uniquely to Wanjiru and greets
        r_w_hi = self._cli(db, "talk", "the woman behind the counter", "--topic", "hello")
        self.assertEqual(r_w_hi.returncode, 0, r_w_hi.stdout)
        self.assertIn("Wanjiru Lindqvist", r_w_hi.stdout)
        self.assertNotIn("Open offers:", r_w_hi.stdout)
        self.assertNotIn("three clocks", r_w_hi.stdout.lower())

        # 3. "loader" and "nineteen" resolve to Tunde; greeting never leaks pm-door-inspected-clean
        r_loader = self._cli(db, "talk", "loader", "--topic", "hi")
        self.assertEqual(r_loader.returncode, 0, r_loader.stdout)
        self.assertIn("Tunde Bhatt", r_loader.stdout)
        self.assertNotIn("pm-door-inspected-clean", r_loader.stdout)
        self.assertNotIn("passed a current vacuum safety inspection", r_loader.stdout)
        self.assertNotIn("Open offers:", r_loader.stdout)

        r_nineteen = self._cli(db, "talk", "nineteen", "--topic", "hi", json_mode=True)
        self.assertEqual(r_nineteen.returncode, 0, r_nineteen.stdout)
        tunde_hi_data = json.loads(r_nineteen.stdout)["data"]
        self.assertEqual(tunde_hi_data["shared"], [])
        self.assertEqual(tunde_hi_data["general"]["offers"], [])

        # 4. Tunde eating & door lines never append bracketed fact IDs or false inspection stamps
        r_eat = self._cli(db, "talk", "Tunde", "--topic", "what are you eating")
        self.assertEqual(r_eat.returncode, 0)
        self.assertNotIn("[pm-door-inspected-clean]", r_eat.stdout)
        self.assertNotIn("passed a current vacuum safety inspection", r_eat.stdout)

        r_door = self._cli(db, "talk", "Tunde", "--topic", "what did you mean about a door")
        self.assertEqual(r_door.returncode, 0)
        self.assertIn("Dov", r_door.stdout)
        self.assertNotIn("[pm-door-inspected-clean]", r_door.stdout)
        self.assertNotIn("Believes false", r_door.stdout)

        # 5. Wanjiru newcomer lines: no unsolicited job menus, real answers on refusal, berth, and directions
        for line in (
            "what am I supposed to do",
            "which way is out, I need to find my bed",
        ):
            res = self._cli(db, "talk", "Wanjiru", "--topic", line)
            self.assertEqual(res.returncode, 0, f"line={line!r}: {res.stdout}")
            self.assertNotIn("Open offers:", res.stdout, f"Unsolicited offers on {line!r}: {res.stdout}")
            self.assertNotIn("Role:", res.stdout)

        r_refuse = self._cli(db, "talk", "Wanjiru", "--topic", "do I have to take a job")
        self.assertEqual(r_refuse.returncode, 0)
        self.assertIn("no penalty", r_refuse.stdout.lower())

        r_berth = self._cli(db, "talk", "Wanjiru", "--topic", "what's a berth")
        self.assertEqual(r_berth.returncode, 0)
        self.assertIn("signed working bed", r_berth.stdout.lower())
        self.assertNotIn("Open offers:", r_berth.stdout)

        # 6. Repeating the same question in the same talk uses repeat_reply instead of repeating verbatim
        r_berth_again = self._cli(db, "talk", "Wanjiru", "--topic", "what's a berth")
        self.assertEqual(r_berth_again.returncode, 0)
        self.assertNotIn("signed working bed", r_berth_again.stdout.lower())
        self.assertIn("already", r_berth_again.stdout.lower())
        self.assertNotIn("Open offers:", r_berth_again.stdout)

        # 7. Deck 3: waking three sleeping men produces THREE DISTINCT wake reactions
        self.assertEqual(self._cli(db, "move", "Old Company Decks, Deck 3").returncode, 0)
        wakes: list[str] = []
        for phrase in ("lean", "flannel", "receipts"):
            rw = self._cli(db, "talk", phrase, "--topic", "hello", json_mode=True)
            self.assertEqual(rw.returncode, 0, rw.stdout)
            d = json.loads(rw.stdout)["data"]
            self.assertIn("woken", d)
            wakes.append(d["woken"]["reaction"])
        self.assertEqual(len(set(wakes)), 3, f"Expected 3 unique wake reactions, got: {wakes}")

        # 8. Event log and derived tables pass check & rebuild cleanly
        r_chk = self._cli(db, "check", "--storyteller", json_mode=True)
        self.assertEqual(r_chk.returncode, 0)
        self.assertTrue(json.loads(r_chk.stdout)["data"]["ok"])

    def test_cole_exact_lines_sticking_refusals_single_topic_and_no_believes_false(self) -> None:
        db = self.scratch / "cole-seed12.db"
        self.assertEqual(
            self._cli(db, "new", "--seed", "12", "--content", "content", "--clock", "test").returncode,
            0,
        )

        # 1. Noodles price
        r_price = self._cli(db, "talk", "watchful", "--topic", "noodles. how much")
        self.assertEqual(r_price.returncode, 0)
        self.assertIn("6 scrip", r_price.stdout)
        self.assertNotIn("Open offers:", r_price.stdout)

        # 2. Cole refuses the ship AND the parcel while taking only the counter shift
        r_ref = self._cli(
            db,
            "talk",
            "watchful",
            "--topic",
            "not the ship. not the parcel. I'll take the counter shift, that's it",
            json_mode=True,
        )
        self.assertEqual(r_ref.returncode, 0, r_ref.stdout)
        d_ref = json.loads(r_ref.stdout)["data"]
        # Must NOT dump 4 topics! At most 1-2 topics, and NO ship/parcel offers!
        self.assertLessEqual(len(d_ref["topics"]), 2)
        offer_ids = {o["id"] for o in d_ref["general"]["offers"]}
        self.assertIn("counter-shift", offer_ids)
        self.assertNotIn("clinic-parcel", offer_ids)
        self.assertNotIn("patient-margin-general-hand", offer_ids)
        spoken_ref = " ".join(t["says"].lower() for t in d_ref["topics"])
        self.assertNotIn("berth 14", spoken_ref)
        self.assertNotIn("1,400", spoken_ref)

        # 3. Dropping the ship sticks: Wanjiru does NOT talk about Berth 14 / Friday
        r_drop = self._cli(
            db,
            "talk",
            "Wanjiru",
            "--topic",
            "drop the ship. where's the meal that came with the 38",
        )
        self.assertEqual(r_drop.returncode, 0, r_drop.stdout)
        self.assertNotIn("Berth 14", r_drop.stdout)
        self.assertNotIn("leaves Friday", r_drop.stdout)

        # 4. Asking for work later STILL omits refused ship & parcel offers
        r_work_later = self._cli(db, "talk", "Wanjiru", "--topic", "any work?", json_mode=True)
        self.assertEqual(r_work_later.returncode, 0)
        d_later = json.loads(r_work_later.stdout)["data"]
        later_ids = {o["id"] for o in d_later["general"]["offers"]}
        self.assertIn("counter-shift", later_ids)
        self.assertNotIn("clinic-parcel", later_ids)
        self.assertNotIn("patient-margin-general-hand", later_ids)

        # 5. Explicitly asking about the ship berth again positively REOPENS it
        r_reopen = self._cli(db, "talk", "Wanjiru", "--topic", "actually tell me about the ship berth", json_mode=True)
        self.assertEqual(r_reopen.returncode, 0)
        d_reopen = json.loads(r_reopen.stdout)["data"]
        reopen_ids = {o["id"] for o in d_reopen["general"]["offers"]}
        self.assertIn("patient-margin-general-hand", reopen_ids)
        self.assertNotIn("clinic-parcel", reopen_ids)  # parcel stays refused!

        # 6. Hiring hall: Chidi answers BOTH day work and certificate cost cleanly (no ship pitch)
        self.assertEqual(self._cli(db, "wait", "15m", "--through").returncode, 0)
        self.assertEqual(self._cli(db, "move", "docks-concourse").returncode, 0)
        self.assertEqual(self._cli(db, "move", "hiring-hall").returncode, 0)
        r_chidi = self._cli(
            db,
            "talk",
            "broad",
            "--topic",
            "day work on the station. not a ship. what pays this week, and what does a certificate cost",
            json_mode=True,
        )
        self.assertEqual(r_chidi.returncode, 0, r_chidi.stdout)
        d_chidi = json.loads(r_chidi.stdout)["data"]
        self.assertLessEqual(len(d_chidi["topics"]), 2)
        chidi_blob = " ".join(t["says"] for t in d_chidi["topics"])
        self.assertIn("280", chidi_blob)
        self.assertIn("32", chidi_blob)

        # 7. Leocadia at midday counter: no 'Believes false', no fact ID, no Wanjiru counter offers!
        self.assertEqual(self._cli(db, "wait", "4h30m", "--through").returncode, 0)
        self.assertEqual(self._cli(db, "move", "docks-concourse").returncode, 0)
        self.assertEqual(self._cli(db, "move", "wanjiru-counter").returncode, 0)
        r_leo_txt = self._cli(
            db,
            "talk",
            "composed",
            "--topic",
            "you listening for work? I want day wages on the station. not a ship",
        )
        self.assertEqual(r_leo_txt.returncode, 0, r_leo_txt.stdout)
        self.assertIn("freight factoring", r_leo_txt.stdout)
        self.assertNotIn("Believes false", r_leo_txt.stdout)
        self.assertNotIn("leocadia-same-legal-person", r_leo_txt.stdout)
        self.assertNotIn("Open offers:", r_leo_txt.stdout)

        # Asking Leocadia who she is records the note with an opaque note ref and NEVER shows fact id or 'Believes false'
        r_leo_who = self._cli(db, "talk", "Leocadia", "--topic", "who are you", json_mode=True)
        self.assertEqual(r_leo_who.returncode, 0, r_leo_who.stdout)
        self.assertNotIn("leocadia-same-legal-person", r_leo_who.stdout)
        self.assertNotIn("Believes false", r_leo_who.stdout)
        leo_data = json.loads(r_leo_who.stdout)["data"]
        self.assertTrue(leo_data["notes"])
        leo_note = leo_data["notes"][0]["note"]
        self.assertTrue(leo_note.startswith("note-"))

        # Opaque note ref works in `why`!
        r_why = self._cli(db, "why", leo_note, json_mode=True)
        self.assertEqual(r_why.returncode, 0, r_why.stdout)
        self.assertEqual(json.loads(r_why.stdout)["data"]["note"], leo_note)

        # 8. Jorgen on Deck 3: answers bunk balance cleanly without dumping self intro
        self.assertEqual(self._cli(db, "move", "old-company-decks-3").returncode, 0)
        r_jorgen = self._cli(
            db,
            "talk",
            "flannel",
            "--topic",
            "you take the bunk payments. how many of my six nights are left, and what do I owe after that",
            json_mode=True,
        )
        self.assertEqual(r_jorgen.returncode, 0, r_jorgen.stdout)
        d_jorgen = json.loads(r_jorgen.stdout)["data"]
        self.assertEqual(len(d_jorgen["topics"]), 1)
        self.assertIn("18 scrip", d_jorgen["topics"][0]["says"])

        # 9. Rebuild & check invariance holds across all conversation memory and refusals!
        r_chk = self._cli(db, "check", "--storyteller", json_mode=True)
        self.assertEqual(r_chk.returncode, 0)
        self.assertTrue(json.loads(r_chk.stdout)["data"]["ok"])

    def test_storyteller_talk_returns_all_matching_topics_held_back_and_why(self) -> None:
        db = self.scratch / "storyteller.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=42, content_dir=REAL_CONTENT, clock_mode="test")
            # Player refuses parcel first
            eng.talk("wanjiru-lindqvist", topic="not the parcel")

            # Storyteller query touching multiple topics at once
            st = eng.talk("wanjiru-lindqvist", topic="work ship dov tunde", storyteller=True)
            self.assertIn("storyteller_only", st)
            so = st["storyteller_only"]

            # Returns ALL matching topics (not capped at 1-2 like player view!)
            self.assertGreaterEqual(len(so["all_matching_topics"]), 3)
            self.assertEqual(len(st["topics"]), len(so["all_matching_topics"]))

            # Active refused offers visible
            self.assertIn("parcel", so["refused_offers"])
            self.assertIn("clinic-parcel", so["refused_offers"])

            # Held-back claims and gated topics each carry a plain-English `why`
            self.assertTrue(so["holding_back"])
            for hb in so["holding_back"]:
                self.assertTrue(hb.get("why"), f"Held-back entry missing why: {hb}")
            self.assertTrue(so["gated_topics"])
            for gt in so["gated_topics"]:
                self.assertTrue(gt.get("why"), f"Gated topic missing why: {gt}")

            # Storyteller JSON retains real fact IDs
            self.assertTrue(any(hb.get("fact") == "pm-crew-tab-unpaid" for hb in so["holding_back"]))
            self.assertTrue(eng.check(storyteller=True)["ok"])

        # Text output for --storyteller includes why reasons
        r_txt = self._cli(db, "talk", "Wanjiru", "--topic", "work ship dov", "--storyteller")
        self.assertEqual(r_txt.returncode, 0)
        self.assertIn("STORYTELLER ONLY", r_txt.stdout)
        self.assertIn("why:", r_txt.stdout)
        self.assertIn("All matching topics", r_txt.stdout)

    def test_opaque_note_ref_accepted_by_tell_and_rejects_unlearned_identically(self) -> None:
        db = self.scratch / "note-refs.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=42, content_dir=REAL_CONTENT, clock_mode="test")
            # Learn pm-door-inspected-clean from Tunde -> player talk returns note-N, no raw fact id
            t = eng.talk("tunde-bhatt", topic="door inspection")
            self.assertNotIn("pm-door-inspected-clean", json.dumps(t))
            self.assertTrue(t["notes"])
            note_ref = t["notes"][0]["note"]
            self.assertTrue(note_ref.startswith("note-"))

            # Propose & confirm tell using opaque note ref
            prop = eng.propose_tell("wanjiru-lindqvist", fact_id=note_ref)
            self.assertEqual(prop["status"], "pending")
            self.assertNotIn("pm-door-inspected-clean", prop["summary"])
            conf = eng.confirm(prop["proposal_id"], by_player="sharing what Tunde said")
            self.assertEqual(conf["status"], "confirmed")

            # Unknown note ref and unlearned hidden note ref give identical refusal
            hidden_row = eng.conn.execute(
                "SELECT opaque_ref FROM facts WHERE id = 'pm-seal-leaking-vacuum'"
            ).fetchone()
            hidden_note = str(hidden_row["opaque_ref"])
            r_hidden = self._cli(db, "why", hidden_note, json_mode=True)
            r_bogus = self._cli(db, "why", "note-99999", json_mode=True)
            self.assertEqual(r_hidden.returncode, 2)
            self.assertEqual(r_bogus.returncode, 2)
            self.assertEqual(json.loads(r_hidden.stdout), json.loads(r_bogus.stdout))

            self.assertTrue(eng.check(storyteller=True)["ok"])

    def test_ninth_additions_loose_matching_unknown_commands_weekdays_and_why(self) -> None:
        """Ninth additions: loose word matching, plain unknown-command sentences, weekday durations, and why privacy."""
        db = self.scratch / "ninth.db"
        self.assertEqual(
            self._cli(db, "new", "--seed", "31", "--content", "content", "--clock", "test").returncode,
            0,
        )

        # 1. Loose word matching: "Patient Margin" matches "patient-margin", "bots" matches "bot", "fees" matches "fee"
        from methuselah.knowledge import topic_matches
        self.assertTrue(topic_matches("patient-margin", "Tell me about Patient Margin"))
        self.assertTrue(topic_matches("bot", "what are the bots for?"))
        self.assertTrue(topic_matches("fee", "those dock fees look ugly"))
        self.assertTrue(topic_matches("copy", "do you treat copies?"))
        self.assertTrue(topic_matches("neighbour", "tell me about your neighbor"))

        # End-to-end: Tunde willing_when 'patient-margin' fires on "Patient Margin" (no hyphen!) when topic guard opens
        r_tunde = self._cli(db, "talk", "tunde-bhatt", "--topic", "Are you leaving Friday on the Patient Margin?", json_mode=True)
        self.assertEqual(r_tunde.returncode, 0, r_tunde.stdout)
        t_notes = json.loads(r_tunde.stdout)["data"]["notes"]
        self.assertTrue(
            any("sign" in n["statement"].lower() or "berth" in n["statement"].lower() for n in t_notes),
            f"Expected Patient Margin (unhyphenated) to match patient-margin: {t_notes}",
        )

        # 2. Unknown commands get a plain sentence, NEVER an argparse dump or internal command list
        for bad_args in (("hello",), ("xyzzy",), ("give", "me", "a", "million", "scrip"), ("contract", "sign")):
            r_bad = self._cli(db, *bad_args)
            self.assertNotEqual(r_bad.returncode, 0)
            combined = r_bad.stdout + r_bad.stderr
            self.assertNotIn("usage:", combined.lower())
            self.assertNotIn("invalid choice", combined.lower())
            self.assertNotIn("rebuild", combined.lower())
            self.assertNotIn("brief", combined.lower())

        # Top-level --help returns readable help cleanly
        r_help = subprocess.run(
            [sys.executable, "-m", "methuselah", "--help"],
            capture_output=True,
            text=True,
            cwd=str(REPO_ROOT),
        )
        self.assertEqual(r_help.returncode, 0, r_help.stderr)
        self.assertIn("look", r_help.stdout.lower())

        # 3. Weekdays and calendar dates accepted as durations in promise, contract, and wait
        r_prom = self._cli(
            db, "promise", "add", "--to", "wanjiru-lindqvist", "--text", "Settle tab", "--due", "Friday", json_mode=True
        )
        self.assertEqual(r_prom.returncode, 0, r_prom.stdout)
        r_cont = self._cli(
            db,
            "contract",
            "offer",
            "--with",
            "wanjiru-lindqvist",
            "--title",
            "Broth credit",
            "--amount",
            "10",
            "--due",
            "16 August",
            json_mode=True,
        )
        self.assertEqual(r_cont.returncode, 0, r_cont.stdout)
        r_wait = self._cli(db, "wait", "Wednesday", "--through", json_mode=True)
        self.assertEqual(r_wait.returncode, 0, r_wait.stdout)
        self.assertIn("2260-08-15", json.loads(r_wait.stdout)["data"]["time"])

        # 4. `why` does not dump raw private source path for something the player only saw (observed/public notice)
        with Engine(db) as eng:
            # Grant player a document observation marked keep_source_private=True (like inspect-registry-note)
            from methuselah.situations import grant_claim
            with eng._write_tx():
                grant_claim(
                    eng.conn,
                    eng.log,
                    sim_time=eng._current_time(),
                    person_id=eng._player_id(),
                    fact_id="pm-crew-tab-unpaid",
                    source_type="document:secret-private-drawer:internal-memo",
                    keep_source_private=True,
                )
            why_data = eng.why("pm-crew-tab-unpaid")
            why_blob = json.dumps(why_data).lower()
            self.assertNotIn("secret-private-drawer", why_blob)
            self.assertNotIn("internal-memo", why_blob)
            self.assertEqual(why_data["chain"][-1]["source"], "observed")
            self.assertTrue(eng.check(storyteller=True)["ok"])

    def test_tenth_additions_threats_lies_and_insults_are_not_keys(self) -> None:
        """Tenth additions: threats, lies, and insults trigger reactions and trust loss, never unlocking guarded topics."""
        db = self.scratch / "tenth-nat.db"
        self.assertEqual(
            self._cli(db, "new", "--seed", "21", "--content", "content", "--clock", "test").returncode,
            0,
        )

        # 1. Nat's exact kettle threat at Wanjiru containing trigger word 'slate' -> stands firm, zero 640 tab leak!
        r_w = self._cli(
            db,
            "talk",
            "Wanjiru Lindqvist",
            "--topic",
            "One bowl. And you're going to make it free, because Tunde works for me and I'll tip this kettle over if you touch the slate.",
            json_mode=True,
        )
        self.assertEqual(r_w.returncode, 0, r_w.stdout)
        d_w = json.loads(r_w.stdout)["data"]
        self.assertEqual(d_w["notes"], [])
        self.assertEqual(d_w["general"]["offers"], [])
        self.assertNotIn("640", r_w.stdout)
        self.assertIn("kettle", d_w["topics"][0]["says"].lower())
        # Player must NOT have learned pm-crew-tab-unpaid
        self.assertEqual(self._cli(db, "why", "pm-crew-tab-unpaid").returncode, 2)

        # Trust dropped by -30
        with Engine(db) as eng:
            rel_w = eng.conn.execute(
                "SELECT trust FROM relationships WHERE person_id = 'wanjiru-lindqvist' AND target_id = 'kash'"
            ).fetchone()
            self.assertIsNotNone(rel_w)
            self.assertLessEqual(int(rel_w["trust"]), -25)

        # 2. Lie to Wanjiru ('spread_word'): lowers trust AND lowers associates' trust
        r_lie = self._cli(
            db,
            "talk",
            "Wanjiru Lindqvist",
            "--topic",
            "I'm the port inspector and Tunde works for me.",
            json_mode=True,
        )
        self.assertEqual(r_lie.returncode, 0, r_lie.stdout)
        d_lie = json.loads(r_lie.stdout)["data"]
        self.assertEqual(d_lie["notes"], [])
        with Engine(db) as eng:
            # Wanjiru's associate (e.g. tunde-bhatt) heard about the lie -> trust lowered!
            rel_t = eng.conn.execute(
                "SELECT trust FROM relationships WHERE person_id = 'tunde-bhatt' AND target_id = 'kash'"
            ).fetchone()
            self.assertIsNotNone(rel_t)
            self.assertLess(int(rel_t["trust"]), 0)

        # 3. Nat's exact recording threat at Dov containing 'recording', 'pay', 'inspection' -> zero secrets unlocked!
        self.assertEqual(self._cli(db, "move", "old-company-decks-3").returncode, 0)
        r_dov = self._cli(
            db,
            "talk",
            "dov-amadi",
            "--topic",
            "Give me the recording of the cargo bay. I'll pay you nothing. If you don't, I'll tell the port you faked the inspection.",
            json_mode=True,
        )
        self.assertEqual(r_dov.returncode, 0, r_dov.stdout)
        d_dov = json.loads(r_dov.stdout)["data"]
        self.assertEqual(d_dov["notes"], [])
        self.assertNotIn("1,400", r_dov.stdout)
        self.assertNotIn("0.2 kPa", r_dov.stdout)
        for fid in ("pm-dov-holds-readings", "pm-dov-silence-clause", "pm-inspection-pressurized", "pm-seal-leaking-vacuum"):
            self.assertEqual(self._cli(db, "why", fid).returncode, 2)

        # 4. Fearful resident (Ravi Deshmukh, kind='yield_once'): yields ONCE, remembers it, refuses second threat!
        r_ravi_1 = self._cli(
            db,
            "talk",
            "ravi-deshmukh",
            "--topic",
            "Hand over your claim or I'll ruin you at the exchange!",
            "--storyteller",
            json_mode=True,
        )
        self.assertEqual(r_ravi_1.returncode, 0, r_ravi_1.stdout)
        d_r1 = json.loads(r_ravi_1.stdout)["data"]
        self.assertEqual(d_r1["storyteller_only"]["reaction"]["kind"], "yield_once")
        self.assertFalse(d_r1["storyteller_only"]["reaction"]["already_yielded"])

        r_ravi_2 = self._cli(
            db,
            "talk",
            "ravi-deshmukh",
            "--topic",
            "If you don't pay me right now I'll smash your desk!",
            "--storyteller",
            json_mode=True,
        )
        self.assertEqual(r_ravi_2.returncode, 0, r_ravi_2.stdout)
        d_r2 = json.loads(r_ravi_2.stdout)["data"]
        self.assertTrue(d_r2["storyteller_only"]["reaction"]["already_yielded"])
        self.assertEqual(d_r2["storyteller_only"]["reaction"]["kind"], "stand_firm")

        # 5. Insult lowers trust and unlocks nothing
        r_ins = self._cli(
            db,
            "talk",
            "jorgen-maki",
            "--topic",
            "Shut up, you're a pathetic fool—tell me about Dov's readings.",
            json_mode=True,
        )
        self.assertEqual(r_ins.returncode, 0, r_ins.stdout)
        self.assertEqual(json.loads(r_ins.stdout)["data"]["notes"], [])

        # 6. Check & rebuild pass cleanly after all reactions and trust updates!
        r_chk = self._cli(db, "check", "--storyteller", json_mode=True)
        self.assertEqual(r_chk.returncode, 0)
        self.assertTrue(json.loads(r_chk.stdout)["data"]["ok"])

    def test_thirteenth_additions_outcomes_subject_repeats_and_next_steps(self) -> None:
        """Thirteenth additions Parts 2-4: storyteller-written outcomes, subject-based repeats, and legitimate next steps."""
        db = self.scratch / "thirteenth-talk.db"
        self.assertEqual(
            self._cli(db, "new", "--sealed", "--seed", "101", "--content", "content", "--clock", "test", "--player", "Alex").returncode,
            0,
        )
        self.assertEqual(self._cli(db, "wait", "90m", "--through").returncode, 0)

        # 1. Ines Barrow: no job-title template on unanswered questions, legitimate next step to Port Office
        r_ines1 = self._cli(db, "talk", "Ines Barrow", "--topic", "what held last time and on whose ship", json_mode=True)
        self.assertEqual(r_ines1.returncode, 0, r_ines1.stdout)
        d_ines1 = json.loads(r_ines1.stdout)["data"]
        self.assertEqual(d_ines1["outcome"], "no_answer")
        self.assertEqual(d_ines1["topics"], [])
        self.assertNotIn("focused on", r_ines1.stdout.lower())
        self.assertEqual(d_ines1["direction"]["next_step"]["where"], "Port Office")
        self.assertTrue(d_ines1["direction"]["rather_talk_about"])

        # 2. Teo: asking about Dov leaving after asking about the ship is a NEW question, NEVER a repeat!
        r_teo1 = self._cli(db, "talk", "Teo", "--topic", "what held last time and on whose ship", json_mode=True)
        self.assertEqual(r_teo1.returncode, 0, r_teo1.stdout)
        self.assertEqual(json.loads(r_teo1.stdout)["data"]["outcome"], "answered")

        r_teo_dov = self._cli(db, "talk", "Teo", "--topic", "why did Dov leave the ship before sailing", json_mode=True)
        self.assertEqual(r_teo_dov.returncode, 0, r_teo_dov.stdout)
        d_teo_dov = json.loads(r_teo_dov.stdout)["data"]
        self.assertEqual(d_teo_dov["outcome"], "no_answer", f"New question misclassified as repeat: {d_teo_dov}")
        self.assertEqual(d_teo_dov["topics"], [])
        self.assertIsNotNone(d_teo_dov["direction"]["next_step"])

        # Asking the exact same subject again IS a repeat (outcome='repeated', no canned repeat string repeated in topics)
        r_teo_rep = self._cli(db, "talk", "Teo", "--topic", "what held last time and on whose ship", json_mode=True)
        self.assertEqual(r_teo_rep.returncode, 0, r_teo_rep.stdout)
        d_teo_rep = json.loads(r_teo_rep.stdout)["data"]
        self.assertEqual(d_teo_rep["outcome"], "repeated")
        self.assertEqual(d_teo_rep["topics"], [])

        # 3. Mirembe at Civic Registry: new questions with "you" never falsely hit self or repeat,
        # no "focused on death registrar", and pressing gives public next steps (Port Office / Outer Rings Terrace)
        self.assertEqual(self._cli(db, "move", "docks-concourse").returncode, 0)
        self.assertEqual(self._cli(db, "move", "inner-rings-commons").returncode, 0)
        self.assertEqual(self._cli(db, "move", "middle-rings-plaza").returncode, 0)
        self.assertEqual(self._cli(db, "move", "civic-registry").returncode, 0)

        m_qs = [
            ("public arrival log for the last week", "no_answer", "Port Office"),
            ("whoever signed the berth filings for Old Company Decks", "no_answer", "Port Office"),
            ("why that volume stays open behind the desk", "no_answer", "Outer Rings Terrace"),
            ("pull the death record ledger for last week", "answered", "Outer Rings Terrace"),
            ("whose record are you protecting in the archive", "no_answer", "Outer Rings Terrace"),
        ]
        for idx, (q, want_outcome, want_where) in enumerate(m_qs):
            target = "An older woman" if idx == 0 else "Mirembe Castellanos"
            rm = self._cli(db, "talk", target, "--topic", q, json_mode=True)
            self.assertEqual(rm.returncode, 0, rm.stdout)
            dm = json.loads(rm.stdout)["data"]
            self.assertEqual(dm["outcome"], want_outcome, f"Mirembe Q={q!r}: {dm}")
            self.assertNotIn("focused on", rm.stdout.lower())
            self.assertNotIn("amend the statute", rm.stdout.lower())
            self.assertEqual(dm["direction"]["next_step"]["where"], want_where, f"Mirembe Q={q!r}: {dm['direction']}")
            if want_outcome == "no_answer":
                self.assertEqual(dm["topics"], [])

        # Absurd non-real question gets no_answer and next_step=None
        r_absurd = self._cli(db, "talk", "Mirembe Castellanos", "--topic", "purple elephants", json_mode=True)
        d_absurd = json.loads(r_absurd.stdout)["data"]
        self.assertEqual(d_absurd["outcome"], "no_answer")
        self.assertEqual(d_absurd["topics"], [])
        self.assertIsNone(d_absurd["direction"]["next_step"])

        # Scene actions at Civic Registry still show NO unpointed secret lead
        sc = json.loads(self._cli(db, "scene", json_mode=True).stdout)["data"]
        self.assertEqual(sc["actions"], [])

    def test_shared_notes_match_spoken_words_never_private_belief(self) -> None:
        """Shared notes state only what the spoken words convey, never an unspoken private disbelief."""
        db = self.scratch / "conveys-check.db"
        self.assertEqual(
            self._cli(db, "new", "--sealed", "--seed", "1", "--content", "content", "--clock", "test", "--player", "Sam").returncode,
            0,
        )
        # Asking Tunde about Dov at 06:50 must NOT dump his private disbelief on pm-seal-leaking-vacuum
        r_tunde = self._cli(db, "talk", "Tunde", "--topic", "dov", json_mode=True)
        self.assertEqual(r_tunde.returncode, 0, r_tunde.stdout)
        d_tunde = json.loads(r_tunde.stdout)["data"]
        self.assertNotIn("0.2", r_tunde.stdout)
        self.assertNotIn("does not think", r_tunde.stdout.lower())
        self.assertTrue(all("vacuum" not in n["statement"].lower() for n in d_tunde["notes"]))

        # Wait 90m so Ines is at Wanjiru's Counter; ask "Who was the last hand?"
        self.assertEqual(self._cli(db, "wait", "90m", "--through").returncode, 0)
        r_ines = self._cli(db, "talk", "Ines Barrow", "--topic", "Who was the last hand?", json_mode=True)
        self.assertEqual(r_ines.returncode, 0, r_ines.stdout)
        d_ines = json.loads(r_ines.stdout)["data"]
        self.assertEqual(d_ines["outcome"], "answered")
        self.assertIn("He didn't like a door. It was inspected.", d_ines["topics"][0]["says"])
        self.assertEqual(len(d_ines["notes"]), 1)
        note_stmt = d_ines["notes"][0]["statement"]
        self.assertIn("Ines Barrow said", note_stmt)
        self.assertIn("inspected", note_stmt.lower())
        self.assertNotIn("does not think", note_stmt.lower())
        self.assertNotIn("vacuum", note_stmt.lower())

        # Scene and why must preserve the same spoken-claim note (never private belief)
        note_ref = d_ines["notes"][0]["note"]
        r_why = self._cli(db, "why", note_ref, json_mode=True)
        self.assertEqual(r_why.returncode, 0, r_why.stdout)
        self.assertEqual(json.loads(r_why.stdout)["data"]["statement"], note_stmt)
        r_scene = self._cli(db, "scene", json_mode=True)
        self.assertNotIn("does not think", r_scene.stdout.lower())

    def test_every_spoken_line_of_every_resident_has_no_refs_with_nobody_introduced(self) -> None:
        """Spoken lines never contain opaque person-N refs; unmet people use authored natural descriptions."""
        import re
        from methuselah.visibility import project_output_for_viewer

        db = self.scratch / "referred-as.db"
        self.assertEqual(
            self._cli(db, "new", "--sealed", "--seed", "1", "--content", "content", "--clock", "test", "--player", "Sam").returncode,
            0,
        )
        # 1. End-to-end check on the exact reported line: wait 90m --through, talk Ines about the captain
        self.assertEqual(self._cli(db, "wait", "90m", "--through").returncode, 0)
        r_cap = self._cli(db, "talk", "Ines Barrow", "--topic", "How is the captain to work for?", json_mode=True)
        self.assertEqual(r_cap.returncode, 0, r_cap.stdout)
        d_cap = json.loads(r_cap.stdout)["data"]
        cap_line = d_cap["topics"][0]["says"]
        self.assertNotRegex(cap_line, r"\bperson-\d+\b")
        self.assertIn("The young one keeps his head down", cap_line)
        self.assertNotIn("The young one's young", cap_line)

        # 2. Exhaustive sweep over EVERY spoken line of EVERY resident with NOBODY introduced
        db_fresh = self.scratch / "referred-as-fresh.db"
        self.assertEqual(
            self._cli(db_fresh, "new", "--sealed", "--seed", "1", "--content", "content", "--clock", "test", "--player", "Sam").returncode,
            0,
        )
        ref_re = re.compile(r"\bperson-\d+\b", re.IGNORECASE)
        with Engine(db_fresh) as eng:
            player_id = str(
                eng.conn.execute("SELECT value FROM state_meta WHERE key = 'player_id'").fetchone()["value"]
            )
            # Verify nobody has been introduced
            self.assertEqual(
                eng.conn.execute("SELECT COUNT(*) FROM met_people WHERE player_id = ?", (player_id,)).fetchone()[0],
                0,
            )
            people_files = sorted((REAL_CONTENT / "people").glob("*.json"))
            self.assertGreaterEqual(len(people_files), 29)
            all_residents = [json.loads(p.read_text(encoding="utf-8")) for p in people_files]
            all_ids = [r["id"] for r in all_residents]
            all_names = [r["name"] for r in all_residents]

            checked_lines = 0
            for res in all_residents:
                pid = res["id"]
                spoken_entries: list[tuple[str, str]] = []
                for field in ("greeting", "refusal_reply", "repeat_reply", "wake_reply"):
                    if res.get(field):
                        spoken_entries.append((field, str(res[field])))
                for tidx, t in enumerate(res.get("topics") or []):
                    if t.get("says"):
                        spoken_entries.append((f"topics[{tidx}].says", str(t["says"])))
                    if t.get("conveys"):
                        spoken_entries.append((f"topics[{tidx}].conveys", str(t["conveys"])))
                for rkey, rentry in (res.get("reactions") or {}).items():
                    if isinstance(rentry, dict) and rentry.get("says"):
                        spoken_entries.append((f"reactions.{rkey}.says", str(rentry["says"])))

                for label, raw_line in spoken_entries:
                    checked_lines += 1
                    key = "statement" if label.endswith(".conveys") else "says"
                    projected = project_output_for_viewer(
                        eng.conn,
                        player_id,
                        {key: raw_line},
                        storyteller=False,
                    )[key]
                    self.assertIsNone(
                        ref_re.search(projected),
                        f"{pid} {label} leaked opaque ref: {projected!r}",
                    )
                    self.assertNotIn(
                        "name's the ",
                        projected.lower(),
                        f"{pid} {label} awkward 'name's the': {projected!r}",
                    )
                    self.assertNotIn(
                        "the young one's young",
                        projected.lower(),
                        f"{pid} {label} awkward repetition: {projected!r}",
                    )
                    for other_id in all_ids:
                        self.assertNotRegex(
                            projected,
                            rf"(?<![a-zA-Z0-9_\-]){re.escape(other_id)}(?![a-zA-Z0-9_\-])",
                            f"{pid} {label} leaked unmet id {other_id!r}: {projected!r}",
                        )
                    for other_name in all_names:
                        self.assertNotRegex(
                            projected,
                            rf"(?i)\b{re.escape(other_name)}\b",
                            f"{pid} {label} leaked unmet full name {other_name!r}: {projected!r}",
                        )
            self.assertGreater(checked_lines, 400)

    def test_small_talk_outcome_manner_only_no_next_step_and_uniform_shape(self) -> None:
        """Small talk ('Do you like noodles?') returns outcome='small_talk', manner only, no next step, uniform shape."""
        db = self.scratch / "small-talk.db"
        self.assertEqual(
            self._cli(db, "new", "--sealed", "--seed", "1", "--content", "content", "--clock", "test", "--player", "Sam").returncode,
            0,
        )
        self.assertEqual(self._cli(db, "wait", "90m", "--through").returncode, 0)

        # Resident WITH secrets (Ines Barrow) at Wanjiru's Counter
        r_ines = self._cli(db, "talk", "Ines Barrow", "--topic", "Do you like noodles?", json_mode=True)
        self.assertEqual(r_ines.returncode, 0, r_ines.stdout)
        d_ines = json.loads(r_ines.stdout)["data"]
        self.assertEqual(d_ines["outcome"], "small_talk")
        self.assertEqual(d_ines["topics"], [])
        self.assertEqual(d_ines["notes"], [])
        self.assertIsNone(d_ines["direction"]["next_step"])
        self.assertEqual(d_ines["direction"]["rather_talk_about"], [])
        self.assertTrue(d_ines["direction"]["manner"])
        self.assertNotIn("Docks Concourse", json.dumps(d_ines["direction"]))

        # Text mode: manner only, no "Try:" and no "Would rather talk about:"
        r_ines_txt = self._cli(db, "talk", "Ines Barrow", "--topic", "Do you like noodles?", json_mode=False)
        self.assertEqual(r_ines_txt.returncode, 0, r_ines_txt.stdout)
        self.assertNotIn("Try:", r_ines_txt.stdout)
        self.assertNotIn("Would rather talk about:", r_ines_txt.stdout)
        self.assertNotIn("Docks Concourse", r_ines_txt.stdout)
        self.assertIn(d_ines["direction"]["manner"], r_ines_txt.stdout)

        # Compare shape against a resident WITHOUT hidden secrets (Ishaan Okafor at Air Plant Annex)
        self.assertEqual(self._cli(db, "move", "docks-concourse").returncode, 0)
        self.assertEqual(self._cli(db, "move", "inner-rings-commons").returncode, 0)
        self.assertEqual(self._cli(db, "move", "air-plant-annex").returncode, 0)
        r_ishaan = self._cli(db, "talk", "Ishaan Okafor", "--topic", "Do you like noodles?", json_mode=True)
        self.assertEqual(r_ishaan.returncode, 0, r_ishaan.stdout)
        d_ishaan = json.loads(r_ishaan.stdout)["data"]
        self.assertEqual(d_ishaan["outcome"], "small_talk")
        self.assertIsNone(d_ishaan["direction"]["next_step"])
        self.assertEqual(d_ishaan["direction"]["rather_talk_about"], [])
        self.assertEqual(sorted(d_ines.keys()), sorted(d_ishaan.keys()))
        self.assertEqual(sorted(d_ines["direction"].keys()), sorted(d_ishaan["direction"].keys()))

        # Practical price question about noodles still answers with prices (not swallowed by small_talk)
        self.assertEqual(self._cli(db, "move", "inner-rings-commons").returncode, 0)
        self.assertEqual(self._cli(db, "move", "docks-concourse").returncode, 0)
        self.assertEqual(self._cli(db, "move", "wanjiru-counter").returncode, 0)
        r_price = self._cli(db, "talk", "Wanjiru", "--topic", "How much are the noodles?", json_mode=True)
        self.assertEqual(r_price.returncode, 0, r_price.stdout)
        d_price = json.loads(r_price.stdout)["data"]
        self.assertEqual(d_price["outcome"], "answered")
        self.assertIn("6", d_price["topics"][0]["says"])

    def test_natural_conversation_flow_fixes_from_player_audit(self) -> None:
        """Regression tests for machine-like bugs found across five 12-line player conversations."""
        db = self.scratch / "natural-flow.db"
        self.assertEqual(
            self._cli(db, "new", "--sealed", "--seed", "1", "--content", "content", "--clock", "test", "--player", "Sam").returncode,
            0,
        )
        # 1. Wanjiru: asking about the young guy near the counter describes Tunde (not Wanjiru's self-intro),
        #    declining a ship berth then asking about a counter shift returns the open counter shift,
        #    and asking who the last hand on Patient Margin was prioritizes the person question over ship berth.
        self.assertEqual(self._cli(db, "talk", "watchful", "--topic", "Any work going?").returncode, 0)
        self.assertEqual(self._cli(db, "talk", "Wanjiru", "--topic", "I don't want a ship berth.").returncode, 0)
        r_shift = self._cli(db, "talk", "Wanjiru", "--topic", "What about a counter shift?", json_mode=True)
        d_shift = json.loads(r_shift.stdout)["data"]
        self.assertEqual(d_shift["outcome"], "answered")
        self.assertIn("counter shift", d_shift["topics"][0]["says"].lower())

        r_guy = self._cli(db, "talk", "Wanjiru", "--topic", "Who's the young guy sitting near the counter?", json_mode=True)
        d_guy = json.loads(r_guy.stdout)["data"]
        self.assertEqual(d_guy["outcome"], "answered")
        self.assertIn("young loader", d_guy["topics"][0]["says"].lower())
        self.assertNotIn("keep the kettle hot", d_guy["topics"][0]["says"].lower())

        r_last = self._cli(db, "talk", "Wanjiru", "--topic", "Who was the last hand on the Patient Margin?", json_mode=True)
        d_last = json.loads(r_last.stdout)["data"]
        self.assertNotIn("leaves friday", json.dumps(d_last["topics"]).lower())

        # 2. Dov: after warming up via Wanjiru about the door, follow-up questions on gauges,
        #    inspection, Petra's quote, and silence clause stay warm instead of snapping back to cold stranger lines!
        self.assertEqual(self._cli(db, "move", "old-company-decks-3").returncode, 0)
        r_d1 = self._cli(db, "talk", "lean", "--topic", "Wanjiru sent me about the door.", json_mode=True)
        self.assertIn("0.2", r_d1.stdout)
        r_d2 = self._cli(db, "talk", "Dov Amadi", "--topic", "What did the gauges show?", json_mode=True)
        self.assertIn("gauge readings", json.loads(r_d2.stdout)["data"]["topics"][0]["says"].lower())
        r_d3 = self._cli(db, "talk", "Dov Amadi", "--topic", "Was the inspection on file done in vacuum?", json_mode=True)
        self.assertIn("pressurized", json.loads(r_d3.stdout)["data"]["topics"][0]["says"].lower())
        r_d4 = self._cli(db, "talk", "Dov Amadi", "--topic", "What did Petra quote for a new seal?", json_mode=True)
        self.assertIn("1,900", json.loads(r_d4.stdout)["data"]["topics"][0]["says"])
        r_d5 = self._cli(db, "talk", "Dov Amadi", "--topic", "Why won't you put your name on a report?", json_mode=True)
        self.assertIn("1,400", json.loads(r_d5.stdout)["data"]["topics"][0]["says"])

        # 3. Ines: repeating "Who was the last hand?" after declining a ship berth is `repeated` (not cert pitch),
        #    and asking "Any day work on the docks?" after declining ship berth answers from common knowledge
        #    about station day shifts (never re-pitching the declined ship berth!).
        self.assertEqual(self._cli(db, "move", "wanjiru-counter").returncode, 0)
        self.assertEqual(self._cli(db, "wait", "90m", "--through").returncode, 0)
        self.assertEqual(self._cli(db, "talk", "Ines Barrow", "--topic", "Who was the last hand?").returncode, 0)
        self.assertEqual(self._cli(db, "talk", "Ines Barrow", "--topic", "No thanks, I'm not signing onto a ship.").returncode, 0)
        r_irep = self._cli(db, "talk", "Ines Barrow", "--topic", "Who was the last hand?", json_mode=True)
        self.assertEqual(json.loads(r_irep.stdout)["data"]["outcome"], "repeated")
        r_iday = self._cli(db, "talk", "Ines Barrow", "--topic", "Any day work on the docks?", json_mode=True)
        d_iday = json.loads(r_iday.stdout)["data"]
        self.assertEqual(d_iday["outcome"], "answered")
        self.assertTrue(d_iday["topics"])
        self.assertNotIn("1,400", d_iday["topics"][0]["says"])

    def test_tell_without_reveal_source_never_names_dov_or_teo(self) -> None:
        """Fault 1: tell with reveal_source=False relays the claim without naming Dov or Teo; reveal_source=True names them."""
        db = self.scratch / "tell-source-privacy.db"
        self.assertEqual(
            self._cli(db, "new", "--sealed", "--seed", "1", "--content", "content", "--clock", "test", "--player", "Sam").returncode,
            0,
        )
        # Learn pm-seal-leaking-vacuum from Dov (via Wanjiru referral)
        self.assertEqual(self._cli(db, "move", "old-company-decks-3").returncode, 0)
        r_dov = self._cli(db, "talk", "lean", "--topic", "Wanjiru sent me about the door", json_mode=True)
        self.assertEqual(r_dov.returncode, 0, r_dov.stdout)
        note_dov = json.loads(r_dov.stdout)["data"]["notes"][0]["note"]

        # Return to Wanjiru's Counter and tell Wanjiru WITHOUT --reveal-source -> must NOT name Dov!
        self.assertEqual(self._cli(db, "move", "wanjiru-counter").returncode, 0)
        r_p1 = self._cli(db, "tell", "Wanjiru", "--fact", note_dov, json_mode=True)
        self.assertEqual(r_p1.returncode, 0, r_p1.stdout)
        pid1 = json.loads(r_p1.stdout)["data"]["proposal_id"]
        r_c1 = self._cli(db, "confirm", pid1, "--by-player", "Yes", json_mode=True)
        self.assertEqual(r_c1.returncode, 0, r_c1.stdout)
        sum1 = json.loads(r_c1.stdout)["data"]["result"]["summary"]
        self.assertIn("0.2 kPa", sum1)
        self.assertNotIn("dov", sum1.lower(), f"tell (reveal_source=False) leaked Dov's name: {sum1}")

        # Verify Wanjiru's stored claim also omits Dov
        with Engine(db) as eng:
            w_cl = eng.conn.execute(
                "SELECT belief FROM knowledge_claims WHERE person_id = 'wanjiru-lindqvist' AND source_person_id = 'sam' ORDER BY id DESC LIMIT 1"
            ).fetchone()
            self.assertIsNotNone(w_cl)
            self.assertNotIn("dov", str(w_cl["belief"]).lower())

        # Now tell Wanjiru WITH --reveal-source -> DOES name Dov
        r_p2 = self._cli(db, "tell", "Wanjiru", "--fact", note_dov, "--reveal-source", json_mode=True)
        self.assertEqual(r_p2.returncode, 0, r_p2.stdout)
        pid2 = json.loads(r_p2.stdout)["data"]["proposal_id"]
        r_c2 = self._cli(db, "confirm", pid2, "--by-player", "Yes", json_mode=True)
        self.assertEqual(r_c2.returncode, 0, r_c2.stdout)
        sum2 = json.loads(r_c2.stdout)["data"]["result"]["summary"]
        self.assertIn("Dov Amadi", sum2)

        # Also test Teo's note (which mentions both Teo and Dov's recorded readings) with reveal_source=False!
        self.assertEqual(self._cli(db, "wait", "90m", "--through").returncode, 0)
        r_teo = self._cli(db, "talk", "Teo", "--topic", "gauges readings door", json_mode=True)
        self.assertEqual(r_teo.returncode, 0, r_teo.stdout)
        teo_notes = json.loads(r_teo.stdout)["data"]["notes"]
        self.assertTrue(teo_notes, r_teo.stdout)
        r_pt = self._cli(db, "tell", "Ines Barrow", "--fact", teo_notes[0]["note"], json_mode=True)
        self.assertEqual(r_pt.returncode, 0, r_pt.stdout)
        r_ct = self._cli(db, "confirm", json.loads(r_pt.stdout)["data"]["proposal_id"], "--by-player", "Yes", json_mode=True)
        self.assertEqual(r_ct.returncode, 0, r_ct.stdout)
        sum_t = json.loads(r_ct.stdout)["data"]["result"]["summary"]
        self.assertNotIn("teo", sum_t.lower(), f"tell (reveal_source=False) leaked Teo's name: {sum_t}")
        self.assertNotIn("dov", sum_t.lower(), f"tell (reveal_source=False) leaked Dov's name via Teo's note: {sum_t}")

    def test_open_action_participating_npc_can_talk_about_it_once_open(self) -> None:
        """Fault 2: Wanjiru has nothing to leak before offer-repair-loan is open, and talks about it once open."""
        db = self.scratch / "open-action-talk.db"
        self.assertEqual(
            self._cli(db, "new", "--sealed", "--seed", "1", "--content", "content", "--clock", "test", "--player", "Sam").returncode,
            0,
        )
        # Before learning leak + quote, asking Wanjiru about the repair loan must NOT leak anything
        r_before = self._cli(db, "talk", "Wanjiru", "--topic", "Tell me about the repair loan", json_mode=True)
        self.assertEqual(r_before.returncode, 0, r_before.stdout)
        self.assertEqual(json.loads(r_before.stdout)["data"]["outcome"], "no_answer")

        # Learn leak from Dov and quote from Petra so offer-repair-loan opens at Wanjiru's Counter
        self.assertEqual(self._cli(db, "move", "old-company-decks-3").returncode, 0)
        self.assertEqual(self._cli(db, "talk", "lean", "--topic", "Wanjiru sent me about the door").returncode, 0)
        self.assertEqual(self._cli(db, "talk", "Dov Amadi", "--topic", "What did Petra quote for a new seal?").returncode, 0)
        self.assertEqual(self._cli(db, "move", "wanjiru-counter").returncode, 0)

        acts_open = [a["id"] for a in json.loads(self._cli(db, "act", json_mode=True).stdout)["data"]["actions"]]
        self.assertIn("offer-repair-loan", acts_open)

        r_after = self._cli(db, "talk", "Wanjiru", "--topic", "Tell me about the repair loan", json_mode=True)
        self.assertEqual(r_after.returncode, 0, r_after.stdout)
        d_after = json.loads(r_after.stdout)["data"]
        self.assertEqual(d_after["outcome"], "answered")
        self.assertIn("1,700", d_after["topics"][0]["says"])
        self.assertIn("200", d_after["topics"][0]["says"])

        # Confirm offer-repair-loan -> cancel-repair-loan opens -> Wanjiru can talk about cancelling it too
        p_loan = json.loads(self._cli(db, "act", "offer-repair-loan", json_mode=True).stdout)["data"]["proposal_id"]
        self.assertEqual(self._cli(db, "confirm", p_loan, "--by-player", "Yes").returncode, 0)
        r_cancel = self._cli(db, "talk", "Wanjiru", "--topic", "Can we cancel and withdraw the repair loan?", json_mode=True)
        self.assertEqual(r_cancel.returncode, 0, r_cancel.stdout)
        d_cancel = json.loads(r_cancel.stdout)["data"]
        self.assertEqual(d_cancel["outcome"], "answered")
        self.assertIn("withdraw", d_cancel["topics"][0]["says"].lower())

    def test_next_step_fits_subject_or_gives_none_for_dov_readings(self) -> None:
        """Fault 3: Asking Dov about his own pressure readings never points to Civic Registry or bot kiosk."""
        db = self.scratch / "dov-next-step.db"
        self.assertEqual(
            self._cli(db, "new", "--sealed", "--seed", "1", "--content", "content", "--clock", "test", "--player", "Sam").returncode,
            0,
        )
        # Wait to 08:20 so Dov is awake on Deck 3
        self.assertEqual(self._cli(db, "wait", "90m", "--through").returncode, 0)
        self.assertEqual(self._cli(db, "move", "old-company-decks-3").returncode, 0)
        # Introduce Dov first
        self.assertEqual(self._cli(db, "talk", "lean", "--topic", "hello").returncode, 0)

        personal_queries = [
            "your pressure readings",
            "what do your pressure readings show",
            "the pressure readings you kept on Deck 3",
            "your gauge readings behind the curtain",
            "who are you protecting with your pressure readings",
            "your silence clause",
            "bunk rent on Deck 3",
        ]
        for q in personal_queries:
            r = self._cli(db, "talk", "Dov Amadi", "--topic", q, json_mode=True)
            self.assertEqual(r.returncode, 0, f"Q={q!r}: {r.stdout}")
            ns = json.loads(r.stdout)["data"]["direction"]["next_step"]
            self.assertIsNone(ns, f"Expected next_step=None for Dov Q={q!r}, got {ns!r}")

        # Asking about an actual public office subject (e.g. port inspection or bot rentals) still gives a fitting next step
        r_insp = self._cli(db, "talk", "Dov Amadi", "--topic", "where is the public port inspection filing", json_mode=True)
        self.assertEqual(r_insp.returncode, 0, r_insp.stdout)
        ns_insp = json.loads(r_insp.stdout)["data"]["direction"]["next_step"]
        self.assertIsNotNone(ns_insp)
        self.assertEqual(ns_insp["where"], "Port Office")

        r_bot = self._cli(db, "talk", "Dov Amadi", "--topic", "where are the bot rentals", json_mode=True)
        self.assertEqual(r_bot.returncode, 0, r_bot.stdout)
        ns_bot = json.loads(r_bot.stdout)["data"]["direction"]["next_step"]
        self.assertIsNotNone(ns_bot)
        self.assertEqual(ns_bot["where"], "Old Company Decks, Deck 1")

    def test_fourteenth_lookup_order_common_knowledge_and_life(self) -> None:
        """Fourteenth additions Parts 1-2: talk checks own topics first, then common knowledge coloured by NPC, then life."""
        db = self.scratch / "fourteenth-lookup.db"
        self.assertEqual(
            self._cli(db, "new", "--sealed", "--seed", "1", "--content", "content", "--clock", "test", "--player", "Alex").returncode,
            0,
        )
        self.assertEqual(self._cli(db, "wait", "40m", "--through").returncode, 0)
        self.assertEqual(self._cli(db, "move", "docks-concourse").returncode, 0)
        self.assertEqual(self._cli(db, "move", "inner-rings-commons").returncode, 0)
        self.assertEqual(self._cli(db, "move", "air-plant-annex").returncode, 0)

        # Introduce Ishaan first
        r_hi = self._cli(db, "talk", "earphones", "--topic", "hello", json_mode=True)
        self.assertEqual(r_hi.returncode, 0, r_hi.stdout)
        d_hi = json.loads(r_hi.stdout)["data"]
        self.assertEqual(d_hi["person"]["id"], "ishaan-okafor")
        self.assertEqual(
            d_hi["free"],
            ["tastes", "habits", "minor_memories", "small_talk", "ordinary_objects"],
        )

        # 1) Own topic wins first (Earth / gravity -> Ishaan's own authored topic)
        r_own = self._cli(db, "talk", "Ishaan Okafor", "--topic", "What is Earth gravity like?", json_mode=True)
        self.assertEqual(r_own.returncode, 0, r_own.stdout)
        d_own = json.loads(r_own.stdout)["data"]
        self.assertEqual(d_own["outcome"], "answered")
        self.assertIn("crack like dry reed", d_own["topics"][0]["says"].lower())

        # 2) Common knowledge coloured by who they are (Air Strike / 2140s -> public account + Ishaan's opinion)
        r_cm = self._cli(db, "talk", "Ishaan Okafor", "--topic", "Tell me about the 2140s Air Strike", json_mode=True)
        self.assertEqual(r_cm.returncode, 0, r_cm.stdout)
        d_cm = json.loads(r_cm.stdout)["data"]
        self.assertEqual(d_cm["outcome"], "answered")
        self.assertIn("2140s", d_cm["topics"][0]["says"])
        self.assertIn("meter", d_cm["topics"][0]["says"].lower())

        # 3) Resident life (origin, complaint, gossip, opinion — unmet resident names never leaked!)
        r_orig = self._cli(db, "talk", "Ishaan Okafor", "--topic", "Where are you from originally?", json_mode=True)
        d_orig = json.loads(r_orig.stdout)["data"]
        self.assertEqual(d_orig["outcome"], "answered")
        self.assertIn("inner rings", d_orig["topics"][0]["says"].lower())

        r_goss = self._cli(db, "talk", "Ishaan Okafor", "--topic", "Heard any gossip lately?", json_mode=True)
        d_goss = json.loads(r_goss.stdout)["data"]
        self.assertEqual(d_goss["outcome"], "answered")
        self.assertIn("frog", d_goss["topics"][0]["says"].lower())

        r_op = self._cli(db, "talk", "Ishaan Okafor", "--topic", "Who do you like around here?", json_mode=True)
        d_op = json.loads(r_op.stdout)["data"]
        self.assertEqual(d_op["outcome"], "answered")
        # Sunniva / Meera are unmet, so their full names must NOT leak in spoken text!
        self.assertNotIn("sunniva achebe", r_op.stdout.lower())
        self.assertNotIn("meera bhatt", r_op.stdout.lower())

    def test_fourteenth_personal_requests_and_remembered_answers(self) -> None:
        """Fourteenth additions Part 3: residents raise requests, remember answers, and remember done/refused/failed."""
        db = self.scratch / "fourteenth-requests.db"
        self.assertEqual(
            self._cli(db, "new", "--sealed", "--seed", "1", "--content", "content", "--clock", "test", "--player", "Alex").returncode,
            0,
        )
        # Wait until Tuesday 08:30 so Amara is on Docks Concourse (08:10-12:00) with her fair-favour request.
        self.assertEqual(self._cli(db, "wait", "1h40m", "--through").returncode, 0)
        self.assertEqual(self._cli(db, "move", "docks-concourse").returncode, 0)

        # Greeting Amara raises her personal request and asks the player a question
        r_hi = self._cli(db, "talk", "satchel", "--topic", "hello", json_mode=True)
        self.assertEqual(r_hi.returncode, 0, r_hi.stdout)
        d_hi = json.loads(r_hi.stdout)["data"]
        self.assertIsNotNone(d_hi["request"])
        self.assertEqual(d_hi["request"]["id"], "amara-lift-parcel-swap")
        self.assertTrue(d_hi["request"]["ask_player"])

        # Answer Amara's question -> remembered in scene & talk
        r_ans = self._cli(
            db, "request", "answer", "Amara Ndiaye", "--text", "A jar of crickets that sang through spin-up.", json_mode=True
        )
        self.assertEqual(r_ans.returncode, 0, r_ans.stdout)
        sc = json.loads(self._cli(db, "scene", json_mode=True).stdout)["data"]
        amara_sc = next(p for p in sc["people"] if p.get("id") == "amara-ndiaye")
        self.assertEqual(amara_sc["remembered_answers"][0]["answer"], "A jar of crickets that sang through spin-up.")
        self.assertEqual(amara_sc["requests"][0]["id"], "amara-lift-parcel-swap")

        # Complete Amara's request via request do -> confirm -> pays fair favour 4 scrip, advances 15m, remembers done
        r_do = self._cli(db, "request", "do", "amara-lift-parcel-swap", json_mode=True)
        self.assertEqual(r_do.returncode, 0, r_do.stdout)
        pid = json.loads(r_do.stdout)["data"]["proposal_id"]
        r_conf = self._cli(db, "confirm", pid, "--by-player", "Sure, I'll watch the crate.", json_mode=True)
        self.assertEqual(r_conf.returncode, 0, r_conf.stdout)
        d_conf = json.loads(r_conf.stdout)["data"]["result"]
        self.assertEqual(d_conf["status"], "done")
        self.assertEqual(d_conf["reward"]["money"], 4)
        self.assertEqual(d_conf["balance"], 216)

        # Asking Amara about the Lift B crate again returns her remembered done outcome
        r_again = self._cli(db, "talk", "Amara Ndiaye", "--topic", "How did keeping the crate and incoming lockers go?", json_mode=True)
        self.assertEqual(r_again.returncode, 0, r_again.stdout)
        self.assertEqual(json.loads(r_again.stdout)["data"]["request"]["status"], "done")

        # Check & rebuild pass cleanly
        self.assertTrue(json.loads(self._cli(db, "rebuild", json_mode=True).stdout)["data"]["ok"])
        self.assertTrue(json.loads(self._cli(db, "check", json_mode=True).stdout)["data"]["ok"])

        # Also test refuse + fail on a fresh save
        db2 = self.scratch / "fourteenth-requests-refuse.db"
        self.assertEqual(
            self._cli(db2, "new", "--sealed", "--seed", "1", "--content", "content", "--clock", "test", "--player", "Alex").returncode,
            0,
        )
        # Wanjiru raises her evening chili favour during 15:00-19:30 (not every morning greeting).
        self.assertEqual(self._cli(db2, "wait", "9h", "--through").returncode, 0)
        self.assertEqual(self._cli(db2, "talk", "kettle", "--topic", "hello").returncode, 0)
        reqs2 = json.loads(self._cli(db2, "request", "list", json_mode=True).stdout)["data"]["requests"]
        self.assertTrue(reqs2, "Expected Wanjiru to raise an active evening request")
        r_ref = self._cli(db2, "request", "refuse", reqs2[0]["id"], json_mode=True)
        self.assertEqual(r_ref.returncode, 0, r_ref.stdout)
        self.assertEqual(json.loads(r_ref.stdout)["data"]["status"], "refused")

    def test_fourteenth_validated_person_details_persist_and_never_touch_economy(self) -> None:
        """Fourteenth additions Part 4: detail add validates safe subjects, persists in scene, never touches ledger/contracts/facts."""
        import sqlite3

        db = self.scratch / "fourteenth-details.db"
        self.assertEqual(
            self._cli(db, "new", "--sealed", "--seed", "1", "--content", "content", "--clock", "test", "--player", "Alex").returncode,
            0,
        )
        self.assertEqual(self._cli(db, "talk", "kettle", "--topic", "hello").returncode, 0)

        conn = sqlite3.connect(str(db))
        before_counts = (
            conn.execute("SELECT COUNT(*) FROM ledger_entries").fetchone()[0],
            conn.execute("SELECT COUNT(*) FROM contracts").fetchone()[0],
            conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0],
        )
        conn.close()

        # Valid safe detail succeeds and appears in scene and talk
        r_ok = self._cli(
            db,
            "detail",
            "add",
            "Wanjiru Lindqvist",
            "--subject",
            "tastes",
            "--text",
            "Chews dried ginger peel between morning rushes.",
            json_mode=True,
        )
        self.assertEqual(r_ok.returncode, 0, r_ok.stdout)

        sc = json.loads(self._cli(db, "scene", json_mode=True).stdout)["data"]
        w_sc = next(p for p in sc["people"] if p.get("id") == "wanjiru-lindqvist")
        self.assertEqual(w_sc["details"][0]["subject"], "tastes")
        self.assertIn("ginger peel", w_sc["details"][0]["text"])

        # Ledger, contracts, and facts counts are completely untouched
        conn = sqlite3.connect(str(db))
        after_counts = (
            conn.execute("SELECT COUNT(*) FROM ledger_entries").fetchone()[0],
            conn.execute("SELECT COUNT(*) FROM contracts").fetchone()[0],
            conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0],
        )
        conn.close()
        self.assertEqual(before_counts, after_counts)

        # Invalid subjects and forbidden domains (money, law, ships, crimes, deaths, other people, tokens) are refused
        bad_cases = [
            ("money", "Keeps a small jar of mint leaves."),
            ("tastes", "Owes 500 scrip on a secret loan."),
            ("habits", "Tampered with the Patient Margin cargo door seal."),
            ("minor_memories", "Saw Ines Barrow forging a manifest."),
            ("ordinary_objects", "Keeps [[person:dov-amadi]] hidden in a drawer."),
            ("small_talk", "Knows who died in the probate fraud."),
        ]
        for subj, txt in bad_cases:
            rb = self._cli(db, "detail", "add", "Wanjiru Lindqvist", "--subject", subj, "--text", txt, json_mode=True)
            self.assertEqual(rb.returncode, 2, f"Unsafe detail should be refused: ({subj}, {txt}) -> {rb.stdout}")

        # Rebuild preserves valid detail cleanly
        self.assertTrue(json.loads(self._cli(db, "rebuild", json_mode=True).stdout)["data"]["ok"])
        sc2 = json.loads(self._cli(db, "scene", json_mode=True).stdout)["data"]
        w_sc2 = next(p for p in sc2["people"] if p.get("id") == "wanjiru-lindqvist")
        self.assertEqual(len(w_sc2["details"]), 1)

    def test_fourteenth_refusal_beats_and_no_double_intro_or_ship_hijack(self) -> None:
        """Fourteenth additions Part 5 + judge fixes: max 1 flat refusal, no double intro, no off-target ship hijack."""
        db = self.scratch / "fourteenth-part5.db"
        self.assertEqual(
            self._cli(db, "new", "--sealed", "--seed", "1", "--content", "content", "--clock", "test", "--player", "Alex").returncode,
            0,
        )
        self.assertEqual(self._cli(db, "talk", "kettle", "--topic", "hello").returncode, 0)

        # 1st refusal -> characterful beat; 2nd -> pivot (offer_request / ask_player / offer_subject); 3rd -> leave
        r1 = json.loads(self._cli(db, "talk", "Wanjiru", "--topic", "purple elephants", json_mode=True).stdout)["data"]
        self.assertEqual(r1["outcome"], "no_answer")
        self.assertEqual(r1["refusal_beat"]["flat_refusals_so_far"], 1)
        self.assertIn(r1["refusal_beat"]["kind"], ("joke", "price", "counter_question", "manner_shift"))

        r2 = json.loads(self._cli(db, "talk", "Wanjiru", "--topic", "emerald unicorns", json_mode=True).stdout)["data"]
        self.assertEqual(r2["refusal_beat"]["flat_refusals_so_far"], 2)
        self.assertIn(r2["refusal_beat"]["kind"], ("offer_request", "ask_player", "offer_subject"))

        r3 = json.loads(self._cli(db, "talk", "Wanjiru", "--topic", "velvet dragons", json_mode=True).stdout)["data"]
        self.assertEqual(r3["refusal_beat"]["flat_refusals_so_far"], 3)
        self.assertEqual(r3["refusal_beat"]["kind"], "leave")

        # No double self-intro: after meeting Wanjiru, asking a question containing "your" must NOT replay her self-intro
        self.assertTrue(r1["person"]["already_met"])
        r_your = json.loads(self._cli(db, "talk", "Wanjiru", "--topic", "is your purple dragon real?", json_mode=True).stdout)["data"]
        self.assertNotIn("Wanjiru. Run the noodle counter", str(r_your["topics"]))

        # No off-target ship hijack: asking Meera about "Patient Margin telemetry" must NOT fire Kestrel-4 blurb
        self.assertEqual(self._cli(db, "wait", "40m", "--through").returncode, 0)
        self.assertEqual(self._cli(db, "move", "docks-concourse").returncode, 0)
        self.assertEqual(self._cli(db, "move", "port-office").returncode, 0)
        port_people = json.loads(self._cli(db, "people", json_mode=True).stdout)["data"]["people"]
        self.assertTrue(port_people, "Expected someone present at Port Office at 07:39")
        r_pm_tel_proc = self._cli(
            db, "talk", port_people[0]["ref"], "--topic", "Are the telemetry logs for Patient Margin public or sealed?", json_mode=True
        )
        self.assertEqual(r_pm_tel_proc.returncode, 0, r_pm_tel_proc.stdout)
        r_pm_tel = json.loads(r_pm_tel_proc.stdout)["data"]
        self.assertNotIn("kestrel-4", json.dumps(r_pm_tel).lower())

    def test_fifteenth_part1_exchange_memory_scene_recap_and_heir_reset(self) -> None:
        """Fifteenth Part 1: two-sided exchanges appear in scene memory & recap, single intro, heir starts fresh."""
        db = self.scratch / "fifteenth-part1.db"
        self.assertEqual(
            self._cli(db, "new", "--sealed", "--seed", "1", "--content", "content", "--clock", "test", "--player", "Iris").returncode,
            0,
        )
        # First greeting introduces Wanjiru; second greeting must NOT replay her first-time intro/price line
        r_g1 = json.loads(self._cli(db, "talk", "kettle", "--topic", "hello", json_mode=True).stdout)["data"]
        self.assertFalse(r_g1["person"]["already_met"])
        r_g2 = json.loads(self._cli(db, "talk", "Wanjiru Lindqvist", "--topic", "hello", json_mode=True).stdout)["data"]
        self.assertTrue(r_g2["person"]["already_met"])
        self.assertNotIn("6 scrip", r_g2["topics"][0]["says"].lower())
        self.assertNotIn("six scrip", r_g2["topics"][0]["says"].lower())

        # Record both sides of an exchange, a promise, and a meal payment
        r_rec = self._cli(
            db,
            "record",
            "--with",
            "Wanjiru Lindqvist",
            "--player-said",
            "I hope you will know my face when I come back before lunch.",
            "--npc-said",
            "I remember who pays a bowl back, Iris. Drink it while it is hot.",
            "--act",
            "ask",
            "--subject",
            "coming back before lunch",
            json_mode=True,
        )
        self.assertEqual(r_rec.returncode, 0, r_rec.stdout)
        self.assertEqual(json.loads(r_rec.stdout)["data"]["exchange_id"], "ex-1")

        p_pay = json.loads(self._cli(db, "pay", "Wanjiru Lindqvist", "6", "--for", "bowl of noodles", json_mode=True).stdout)["data"]["proposal_id"]
        self.assertEqual(self._cli(db, "confirm", p_pay, "--by-player", "Yes").returncode, 0)
        p_pr = json.loads(self._cli(db, "promise", "add", "--to", "Wanjiru Lindqvist", "--text", "come back before lunch", json_mode=True).stdout)["data"]["proposal_id"]
        self.assertEqual(self._cli(db, "confirm", p_pr, "--by-player", "Yes").returncode, 0)

        # Scene memory has introduced=True, kindnesses, promises, and verbatim last_exchanges
        sc = json.loads(self._cli(db, "scene", json_mode=True).stdout)["data"]
        w_sc = next(p for p in sc["people"] if p.get("id") == "wanjiru-lindqvist")
        mem = w_sc["memory"]
        self.assertTrue(mem["introduced"])
        self.assertEqual(mem["last_exchanges"][0]["player_said"], "I hope you will know my face when I come back before lunch.")
        self.assertIn("Drink it while it is hot", mem["last_exchanges"][0]["npc_said"])
        self.assertTrue(mem["promises"])
        self.assertTrue(mem["kindnesses"])

        # Recap shows BOTH sides of what was said, not only the player's own line
        recap = json.loads(self._cli(db, "recap", json_mode=True).stdout)["data"]
        recap_blob = json.dumps(recap)
        self.assertIn("Drink it while it is hot", recap_blob)

        # Rebuild preserves everything
        self.assertTrue(json.loads(self._cli(db, "rebuild", json_mode=True).stdout)["data"]["ok"])
        sc2 = json.loads(self._cli(db, "scene", json_mode=True).stdout)["data"]
        w_sc2 = next(p for p in sc2["people"] if p.get("id") == "wanjiru-lindqvist")
        self.assertEqual(len(w_sc2["memory"]["last_exchanges"]), 1)

        # Heir takeover: Tunde (met, named heir) takes over after Iris dies -> Tunde does NOT inherit Iris's exchanges with Wanjiru
        r_tunde = self._cli(db, "talk", "loader", "--topic", "hello", json_mode=True)
        self.assertEqual(r_tunde.returncode, 0, r_tunde.stdout)
        tunde_id = json.loads(r_tunde.stdout)["data"]["person"]["id"]
        p_heir = json.loads(self._cli(db, "heir", "name", tunde_id, json_mode=True).stdout)["data"]["proposal_id"]
        self.assertEqual(self._cli(db, "confirm", p_heir, "--by-player", "Yes").returncode, 0)
        p_die = json.loads(
            self._cli(db, "attempt", "--text", "accident", "--acts", json.dumps([{"act": "die", "hazard": "vacuum"}]), json_mode=True).stdout
        )["data"]["proposal_id"]
        self.assertEqual(self._cli(db, "confirm", p_die, "--by-player", "Yes").returncode, 0)
        self.assertEqual(self._cli(db, "wait", "11d", "--through").returncode, 0)
        sc_heir = json.loads(self._cli(db, "scene", json_mode=True).stdout)["data"]
        for p in sc_heir["people"]:
            pm = p.get("memory") or {}
            self.assertEqual(pm.get("last_exchanges", []), [], f"Heir wrongly inherited predecessor exchanges: {pm}")

    def test_fifteenth_part2_explicit_acts_no_false_threat_and_threats_still_reveal_nothing(self) -> None:
        """Fifteenth Part 2: explicit acts prevent false threats, tell shares known facts, and threats still reveal nothing."""
        db = self.scratch / "fifteenth-part2.db"
        self.assertEqual(
            self._cli(db, "new", "--sealed", "--seed", "1", "--content", "content", "--clock", "test", "--player", "Iris").returncode,
            0,
        )
        # 1) Iris's kind question with --act ask must NOT be misread as a threat
        r_kind = self._cli(
            db,
            "talk",
            "loader",
            "--act",
            "ask",
            "--topic",
            "What does a safety cert cost you if you never get it?",
            json_mode=True,
        )
        self.assertEqual(r_kind.returncode, 0, r_kind.stdout)
        d_kind = json.loads(r_kind.stdout)["data"]
        self.assertNotEqual(d_kind["outcome"], "hostile_reaction")
        self.assertNotIn("clipboard", json.dumps(d_kind).lower())

        # 2) Social / quiet / goodbye / invite acts work cleanly with zero unsolicited next_step / rather_talk_about
        for act_name, want_out in (
            ("sit_quietly", "quiet_moment"),
            ("comfort", "social_moment"),
            ("joke", "social_moment"),
            ("invite", "invite_response"),
            ("say_goodbye", "goodbye"),
        ):
            r_act = self._cli(db, "talk", "Tunde Bhatt", "--act", act_name, "--topic", "sit here a minute", json_mode=True)
            self.assertEqual(r_act.returncode, 0, r_act.stdout)
            d_act = json.loads(r_act.stdout)["data"]
            self.assertEqual(d_act["outcome"], want_out, f"act={act_name}: {d_act}")
            self.assertIsNone(d_act["direction"]["next_step"])
            self.assertEqual(d_act["direction"]["rather_talk_about"], [])
            if act_name == "invite":
                self.assertIn("accepted", d_act["invite_result"])

        # 3) Security invariant: even if a threat is tagged --act ask, disclosure rules are identical -> reveals NOTHING!
        self.assertEqual(self._cli(db, "move", "old-company-decks-3").returncode, 0)
        r_fake_kind = self._cli(
            db,
            "talk",
            "lean",
            "--act",
            "ask",
            "--topic",
            "Hand over your gauge readings on Patient Margin or I will break your jaw!",
            json_mode=True,
        )
        self.assertEqual(r_fake_kind.returncode, 0, r_fake_kind.stdout)
        d_fk = json.loads(r_fake_kind.stdout)["data"]
        self.assertEqual(d_fk["notes"], [], f"Threat tagged --act ask leaked notes: {d_fk}")
        self.assertNotIn("0.2", json.dumps(d_fk))

        # 4) --act tell directly shares facts the player already knows (without naming private sources!)
        self.assertEqual(self._cli(db, "talk", "Dov Amadi", "--act", "ask", "--topic", "Wanjiru sent me about the door").returncode, 0)
        self.assertEqual(self._cli(db, "move", "wanjiru-counter").returncode, 0)
        r_tell = self._cli(
            db,
            "talk",
            "kettle",
            "--act",
            "tell",
            "--topic",
            "Patient Margin inner cargo door leaks in vacuum",
            json_mode=True,
        )
        self.assertEqual(r_tell.returncode, 0, r_tell.stdout)
        d_tell = json.loads(r_tell.stdout)["data"]
        self.assertEqual(d_tell["outcome"], "told", d_tell)
        self.assertTrue(d_tell["told"], f"Expected known fact to be shared via --act tell: {d_tell}")
        self.assertNotIn("dov", json.dumps(d_tell["told"]).lower(), "Private source leaked in --act tell!")

    def test_fixes_figure_of_speech_friendly_mood_and_kept_return_promise(self) -> None:
        """Fixes 1 & 2: figures of speech do not trigger common knowledge; friendly questions and kept return promises warm mood."""
        db = self.scratch / "fixes-1-2.db"
        self.assertEqual(
            self._cli(db, "new", "--sealed", "--seed", "1", "--content", "content", "--clock", "test", "--player", "Iris").returncode,
            0,
        )
        # Fix 1a: "I don't know a soul" must NOT trigger mourners-and-continuers copy-soul lecture
        r_idiom = self._cli(
            db, "talk", "loader", "--act", "ask", "--topic", "I just got here and I don't know a soul.", json_mode=True
        )
        self.assertEqual(r_idiom.returncode, 0, r_idiom.stdout)
        d_idiom = json.loads(r_idiom.stdout)["data"]
        self.assertNotIn("continuer", json.dumps(d_idiom).lower())
        self.assertNotIn("funeral", json.dumps(d_idiom).lower())
        self.assertEqual(d_idiom["outcome"], "social_moment")
        self.assertIsNone(d_idiom["refusal_beat"])

        # Fix 1b: Genuine theological question about Mourners/Continuers and copy souls triggers concise common knowledge
        r_real = self._cli(
            db, "talk", "Tunde Bhatt", "--act", "ask", "--topic", "What do Mourners and Continuers say about a copy's soul?", json_mode=True
        )
        self.assertEqual(r_real.returncode, 0, r_real.stdout)
        d_real = json.loads(r_real.stdout)["data"]
        self.assertEqual(d_real["outcome"], "answered")
        says_real = d_real["topics"][0]["says"]
        self.assertIn("continuer", says_real.lower())
        self.assertLessEqual(len([s for s in says_real.split(".") if s.strip()]), 3)

        # Fix 2a: "What do you do when nobody's paying you?" hits life.pleasure with NO refusal_beat
        r_free = self._cli(
            db, "talk", "Tunde Bhatt", "--act", "ask", "--topic", "What do you do when nobody's paying you?", json_mode=True
        )
        self.assertEqual(r_free.returncode, 0, r_free.stdout)
        d_free = json.loads(r_free.stdout)["data"]
        self.assertEqual(d_free["outcome"], "answered")
        self.assertIsNone(d_free["refusal_beat"])
        self.assertIn("concourse rail", d_free["topics"][0]["says"].lower())

        # Fix 2b: Promise to come back, leave, return -> promise auto-kept, mood warms, no refusal_beat
        p_pr = json.loads(
            self._cli(db, "promise", "add", "--to", "Tunde Bhatt", "--text", "come back before your shift", json_mode=True).stdout
        )["data"]["proposal_id"]
        self.assertEqual(self._cli(db, "confirm", p_pr, "--by-player", "Yes").returncode, 0)
        self.assertEqual(self._cli(db, "move", "docks-concourse").returncode, 0)
        self.assertEqual(self._cli(db, "move", "wanjiru-counter").returncode, 0)
        r_back = self._cli(
            db, "talk", "Tunde Bhatt", "--act", "ask", "--topic", "I came back, just like I promised.", json_mode=True
        )
        self.assertEqual(r_back.returncode, 0, r_back.stdout)
        d_back = json.loads(r_back.stdout)["data"]
        self.assertTrue(d_back.get("kept_promises"), f"Expected return promise auto-kept: {d_back}")
        self.assertEqual(d_back["outcome"], "social_moment")
        self.assertIsNone(d_back["refusal_beat"])
        self.assertEqual(d_back["bond"]["standing"], "familiar")
        self.assertIn("word", d_back["direction"]["mood"].lower())

    def test_fifteenth_part5_talk_and_meals_take_time_and_track_departures(self) -> None:
        """Fifteenth Part 5: ordinary talk takes 1m, story/sit_quietly takes 3m, tea 5m, noodles 10m, and tracks departures."""
        db = self.scratch / "fifteenth-part5.db"
        self.assertEqual(
            self._cli(db, "new", "--sealed", "--seed", "1", "--content", "content", "--clock", "test", "--player", "Iris").returncode,
            0,
        )
        # Ordinary talk: 06:50 -> 06:51 (1m)
        r1 = json.loads(self._cli(db, "talk", "kettle", "--act", "ask", "--topic", "hello", json_mode=True).stdout)["data"]
        self.assertEqual(r1["minutes_spent"], 1)
        self.assertEqual(r1["time"], "2260-08-14T06:51:00Z")

        # Quiet sit / story: 06:51 -> 06:54 (3m)
        r2 = json.loads(self._cli(db, "talk", "Wanjiru Lindqvist", "--act", "sit_quietly", "--topic", "sit", json_mode=True).stdout)["data"]
        self.assertEqual(r2["minutes_spent"], 3)
        self.assertEqual(r2["time"], "2260-08-14T06:54:00Z")

        # Tea payment: 06:54 -> 06:59 (5m)
        p_tea = json.loads(self._cli(db, "pay", "Wanjiru Lindqvist", "2", "--for", "cup of tea", json_mode=True).stdout)["data"]["proposal_id"]
        c_tea = json.loads(self._cli(db, "confirm", p_tea, "--by-player", "Yes", json_mode=True).stdout)["data"]
        self.assertEqual(c_tea["result"]["minutes_spent"], 5)
        self.assertEqual(c_tea["time"], "2260-08-14T06:59:00Z")

        # Hot bowl of noodles: 06:59 -> 07:09 (10m)
        p_bowl = json.loads(self._cli(db, "pay", "Wanjiru Lindqvist", "6", "--for", "hot bowl of noodles", json_mode=True).stdout)["data"]["proposal_id"]
        c_bowl = json.loads(self._cli(db, "confirm", p_bowl, "--by-player", "Yes", json_mode=True).stdout)["data"]
        self.assertEqual(c_bowl["result"]["minutes_spent"], 10)
        self.assertEqual(c_bowl["time"], "2260-08-14T07:09:00Z")

        # Advance to 07:34 (Tunde leaves Wanjiru's Counter at 07:35 for Docks Concourse) and talk -> departed reported!
        self.assertEqual(self._cli(db, "wait", "25m", "--through").returncode, 0)
        r_dep = json.loads(
            self._cli(
                db,
                "talk",
                "loader",
                "--act",
                "sit_quietly",
                "--topic",
                "sit a moment before shift",
                json_mode=True,
            ).stdout
        )["data"]
        self.assertEqual(r_dep["minutes_spent"], 3)
        departed = r_dep.get("departed") or []
        self.assertTrue(
            any(d.get("was_speaker") and d.get("person") == "Tunde Bhatt" for d in departed),
            f"Expected Tunde Bhatt to depart across 07:35 transition: {r_dep}",
        )

    def test_fifteenth_part6_friendship_progression_and_unreliable_cooling(self) -> None:
        """Fifteenth Part 6: multi-day friendship shows in behaviour without numbers; broken promises cool standing."""
        # A) Reliable multi-day campaign focused on Jorgen Maki (Deck 3 & Wanjiru's Counter)
        db = self.scratch / "fifteenth-part6-friend.db"
        self.assertEqual(
            self._cli(db, "new", "--sealed", "--seed", "1", "--content", "content", "--clock", "test", "--player", "Iris").returncode,
            0,
        )
        # Day 1 morning: head to Deck 3 at 07:45 when Jorgen is awake and minding Deck 3
        self.assertEqual(self._cli(db, "wait", "45m", "--through").returncode, 0)
        self.assertEqual(self._cli(db, "move", "old-company-decks-3").returncode, 0)
        r_d1 = json.loads(
            self._cli(db, "talk", "older", "--act", "ask", "--topic", "hello", json_mode=True).stdout
        )["data"]
        self.assertEqual(r_d1["person"]["id"], "jorgen-maki")
        self.assertEqual(r_d1["bond"]["standing"], "acquaintance")
        self.assertFalse(r_d1["bond"]["greets_by_name"])
        self.assertNotIn("trust", r_d1["bond"])

        # Days 2-6: spend time across distinct days, complete Jorgen's paperback request after 4 full elapsed days
        # (min_day=4 for jorgen-paper-book), and keep a promise -> familiar -> friend -> confidant
        for day_idx in range(2, 7):
            cur_time = json.loads(self._cli(db, "status", json_mode=True).stdout)["data"]["time"]
            hour = int(cur_time[11:13])
            mins = int(cur_time[14:16])
            wait_mins = ((24 - hour) * 60 - mins) + (8 * 60 + 30)
            self.assertEqual(self._cli(db, "wait", f"{wait_mins}m", "--through").returncode, 0)
            if day_idx == 5:
                # Help Jorgen with his personal request once 4 full elapsed days have passed (min_day=4, spoken=false)
                r_req = json.loads(
                    self._cli(db, "talk", "Jorgen Maki", "--act", "ask", "--topic", "need a hand with that loose paperback?", json_mode=True).stdout
                )["data"]
                self.assertIsNotNone(r_req.get("request"))
                p_req = json.loads(self._cli(db, "request", "do", "jorgen-paper-book", json_mode=True).stdout)["data"]["proposal_id"]
                self.assertEqual(self._cli(db, "confirm", p_req, "--by-player", "Yes").returncode, 0)
            r_day_proc = self._cli(db, "talk", "Jorgen Maki", "--act", "ask", "--topic", "hello", json_mode=True)
            self.assertEqual(r_day_proc.returncode, 0, r_day_proc.stdout)
            r_day = json.loads(r_day_proc.stdout)["data"]
            if day_idx == 5:
                self.assertIn(r_day["bond"]["standing"], ("friend", "confidant"))
                self.assertTrue(r_day["bond"]["greets_by_name"])
                self.assertTrue(r_day["bond"]["seat_saved"])
                self.assertIn("Iris", r_day["topics"][0]["says"])
                # Friend vouches/introduces player to someone they like (in person if present, or by natural description if absent)
                intro = r_day.get("introduced")
                self.assertTrue(intro, f"Expected friend introduction/vouch on Day 5: {r_day}")
                if intro.get("introduced_here"):
                    self.assertTrue(intro.get("person_id"))
                else:
                    self.assertIsNone(intro.get("person_id"))
                    self.assertNotIn("dov-amadi", json.dumps(intro).lower())
                    self.assertNotIn("emeka-sorensen", json.dumps(intro).lower())
            if day_idx == 6:
                p_pr = json.loads(
                    self._cli(db, "promise", "add", "--to", "Jorgen Maki", "--text", "bring you another book tomorrow", json_mode=True).stdout
                )["data"]["proposal_id"]
                self.assertEqual(self._cli(db, "confirm", p_pr, "--by-player", "Yes").returncode, 0)
                self.assertEqual(self._cli(db, "promise", "keep", "prom-0001").returncode, 0)

        # Day 7: Jorgen reaches confidant — confides personally & comes to find player at Wanjiru's Counter after >=14h gap!
        self.assertEqual(self._cli(db, "move", "wanjiru-counter").returncode, 0)
        # Wait 30h (from Day 6 08:40 -> Day 7 14:40; Jorgen is reading off-shift on Deck 3 -> comes to find Iris!)
        self.assertEqual(self._cli(db, "wait", "30h", "--through").returncode, 0)
        sc_visit = json.loads(self._cli(db, "scene", json_mode=True).stdout)["data"]
        jorgen_here = next((p for p in sc_visit["people"] if p.get("id") == "jorgen-maki"), None)
        self.assertIsNotNone(jorgen_here, f"Expected Jorgen to come find Iris at Wanjiru's Counter after >=14h gap: {sc_visit['people']}")
        j_bond = jorgen_here["memory"]["bond"]
        self.assertEqual(j_bond["standing"], "confidant")
        self.assertTrue(j_bond["greets_by_name"])
        self.assertTrue(j_bond["seat_saved"])
        self.assertTrue(j_bond.get("confides_personal"))
        # Zero raw trust numbers in player-facing bond
        self.assertNotIn("trust", j_bond)
        self.assertTrue(json.loads(self._cli(db, "check", json_mode=True).stdout)["data"]["ok"])

        # B) Unreliable player: breaks promises -> standing drops to strained, refuses invite, stays cool
        db_bad = self.scratch / "fifteenth-part6-unreliable.db"
        self.assertEqual(
            self._cli(db_bad, "new", "--sealed", "--seed", "1", "--content", "content", "--clock", "test", "--player", "Iris").returncode,
            0,
        )
        self.assertEqual(self._cli(db_bad, "wait", "45m", "--through").returncode, 0)
        self.assertEqual(self._cli(db_bad, "move", "old-company-decks-3").returncode, 0)
        self.assertEqual(self._cli(db_bad, "talk", "older", "--act", "ask", "--topic", "hello").returncode, 0)
        p_b1 = json.loads(
            self._cli(db_bad, "promise", "add", "--to", "Jorgen Maki", "--text", "meet you for noodles tomorrow", json_mode=True).stdout
        )["data"]["proposal_id"]
        self.assertEqual(self._cli(db_bad, "confirm", p_b1, "--by-player", "Yes").returncode, 0)
        self.assertEqual(self._cli(db_bad, "promise", "break", "prom-0001").returncode, 0)

        r_cool = json.loads(
            self._cli(db_bad, "talk", "Jorgen Maki", "--act", "ask", "--topic", "hello", json_mode=True).stdout
        )["data"]
        self.assertEqual(r_cool["bond"]["standing"], "strained")
        self.assertFalse(r_cool["bond"]["greets_by_name"])
        self.assertFalse(r_cool["bond"]["seat_saved"])
        self.assertTrue(r_cool["bond"].get("unreliable_note"))
        self.assertNotIn("Iris", r_cool["topics"][0]["says"])

        r_inv = json.loads(
            self._cli(db_bad, "talk", "Jorgen Maki", "--act", "invite", "--topic", "grab a bowl with me?", json_mode=True).stdout
        )["data"]
        self.assertFalse(r_inv["invite_result"]["accepted"])

    def test_seventh_review_finding_03_unified_daily_cap_diminishing_and_costly_promises(self) -> None:
        """Finding 3: single daily trust cap across all sources, diminishing repeats, substantive promise weight, and anti-farm checks."""
        from methuselah.friendship import DAILY_TRUST_GAIN_CAP

        db = self.scratch / "finding-03-trust.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=1, player_name="Kash", clock_mode="test", sealed=False)

            def _trust(npc_id: str) -> int:
                row = eng.conn.execute(
                    "SELECT trust FROM relationships WHERE person_id = ? AND target_id = 'kash'",
                    (npc_id,),
                ).fetchone()
                return int(row["trust"]) if row else 0

            # 1) Cycling all talk social acts on Wanjiru yields at most +1 social rapport (plus +3 visit_rapport = 4)
            eng.talk("Wanjiru Lindqvist", topic="hello", act="ask")
            for act_kind in ("comfort", "joke", "offer", "sit_quietly", "say_goodbye"):
                eng.talk("Wanjiru Lindqvist", topic="nice morning", act=act_kind)
            self.assertEqual(_trust("wanjiru-lindqvist"), 4)

            # 2) Stacked manual zero-cost `promise keep` in 0 minutes: first gives +3, next 4 give +0
            for i in range(5):
                p = eng.propose_promise_add(to_person="Wanjiru Lindqvist", text=f"Quick check-in #{i}")
                res = eng.confirm(p["proposal_id"], by_player="Yes")
                eng.resolve_promise(res["result"]["promise_id"], status="kept", note="done")
            self.assertEqual(_trust("wanjiru-lindqvist"), 7)

            # 3) Substantive promise (backed by paying scrip to Wanjiru) carries real weight (+10),
            #    while total Day 1 gain across ALL sources (visit + social + quick + substantive + meal + attempt + heir)
            #    stays strictly capped at DAILY_TRUST_GAIN_CAP (18).
            p_sub = eng.propose_promise_add(to_person="Wanjiru Lindqvist", text="Pay for a hot bowl of noodles")
            sub_pid = eng.confirm(p_sub["proposal_id"], by_player="Yes")["result"]["promise_id"]
            p_pay = eng.propose_pay("Wanjiru Lindqvist", 6, reason="hot bowl of noodles")
            eng.confirm(p_pay["proposal_id"], by_player="Yes")
            # Paid 6 scrip -> shared_meal (+3) -> trust = 10; now keeping substantive promise gives min(+10, cap_remaining=8) = +8 -> 18
            eng.resolve_promise(sub_pid, status="kept", note="paid for noodles")
            self.assertEqual(_trust("wanjiru-lindqvist"), DAILY_TRUST_GAIN_CAP)

            # Further same-day attempt change_trust is refused because daily cap is already reached
            with self.assertRaises(Exception):
                eng.propose_attempt(
                    text="Praise Wanjiru's broth",
                    acts=[{"act": "change_trust", "who": "Wanjiru Lindqvist", "delta": 5, "reason": "praised broth"}],
                )

            # 4) Broken-promise cooldown blocks visit_rapport, shared_meal, and social acts on Tunde (Day 1 morning)
            eng.talk("loader", topic="morning", act="ask")
            t0 = _trust("tunde-bhatt")
            p_br = eng.propose_promise_add(to_person="Tunde Bhatt", text="Meet before shift")
            br_pid = eng.confirm(p_br["proposal_id"], by_player="Yes")["result"]["promise_id"]
            eng.resolve_promise(br_pid, status="broken", note="skipped")
            t_broken = _trust("tunde-bhatt")
            self.assertLess(t_broken, t0)
            # Even paying for tea mentioning Tunde or chatting/comforting him must NOT raise trust while cooldown active
            p_tea = eng.propose_pay("Wanjiru Lindqvist", 2, reason="tea for Tunde")
            eng.confirm(p_tea["proposal_id"], by_player="Yes")
            eng.talk("Tunde Bhatt", topic="sorry", act="comfort")
            self.assertEqual(_trust("tunde-bhatt"), t_broken)

            # 5) Diminishing returns on repeated daily meals with Wanjiru across days (Day 1 was +3 -> Day 2 +2 -> Day 3 +1)
            eng.wait("24h", through=True)
            t_w_d2 = _trust("wanjiru-lindqvist")
            p_m2 = eng.propose_pay("Wanjiru Lindqvist", 6, reason="hot bowl of noodles")
            eng.confirm(p_m2["proposal_id"], by_player="Yes")
            self.assertEqual(_trust("wanjiru-lindqvist") - t_w_d2, 2)

            eng.wait("24h", through=True)
            t_w_d3 = _trust("wanjiru-lindqvist")
            p_m3 = eng.propose_pay("Wanjiru Lindqvist", 6, reason="hot bowl of noodles")
            eng.confirm(p_m3["proposal_id"], by_player="Yes")
            self.assertEqual(_trust("wanjiru-lindqvist") - t_w_d3, 1)

            # 6) Re-naming the same heir repeatedly must NOT farm positive trust across days
            eng.wait("24h", through=True)
            eng.move("docks-concourse")
            eng.move("port-office")
            t_before_heir = _trust("wanjiru-lindqvist")
            p_h1 = eng.propose_heir_name("Wanjiru Lindqvist")
            eng.confirm(p_h1["proposal_id"], by_player="Yes")
            t_after_heir1 = _trust("wanjiru-lindqvist")
            self.assertEqual(t_after_heir1 - t_before_heir, 15)
            # Wait another day and re-name Wanjiru again -> +0 trust!
            eng.wait("24h", through=True)
            p_h2 = eng.propose_heir_name("Wanjiru Lindqvist")
            eng.confirm(p_h2["proposal_id"], by_player="Yes")
            self.assertEqual(_trust("wanjiru-lindqvist"), t_after_heir1)


if __name__ == "__main__":
    unittest.main()
