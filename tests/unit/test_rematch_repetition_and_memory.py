"""Failing-first tests for turns 35-60 repetition, stale NPC speech, Chidi/Tunde line,
multi-source `why`, Daria/Veridian Loop links, `history --search`, cue variety,
and Days 1-2 choices returning on Days 3-5.
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from methuselah.clock import add_duration, weekday_and_minutes
from methuselah.db import snapshot_derived_state
from methuselah.engine import Engine
from methuselah.friendship import relationship_profile
from methuselah.operations import grant_claim
from methuselah.records import on_fact_shown
from tests.scratch import cleanup_scratch, make_test_scratch
from tools.play import _compact_command_result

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
        for ex in eng.conn.execute(
            "SELECT to_place_id FROM routes WHERE from_place_id = ?", (node,)
        ).fetchall():
            nxt = str(ex["to_place_id"])
            if nxt == target:
                for step in path + [nxt]:
                    eng.move(step)
                return
            if nxt not in seen:
                seen.add(nxt)
                q.append((nxt, path + [nxt]))
    raise AssertionError(f"No route from {cur} to {target}")


def _wait_until_person_at(eng: Engine, person_id: str, place_id: str, max_steps: int = 48) -> None:
    from methuselah.world import effective_person_location

    for _ in range(max_steps):
        prow = eng.conn.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone()
        assert prow is not None
        loc, act = effective_person_location(eng.conn, prow, eng._current_time())
        if loc == place_id and "sleep" not in act.lower():
            return
        eng.wait("30m", through=True)
    raise AssertionError(f"{person_id} never awake at {place_id}")


class RematchRepetitionAndMemoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = make_test_scratch(self.id(), "rematch-fixes")

    def tearDown(self) -> None:
        cleanup_scratch(self.scratch)

    def test_01_tunde_does_not_repeat_turn7_pitch_after_told_or_named_heir(self) -> None:
        """Tunde must not re-deliver his Turn 7 'thinking of putting my name down' pitch on a later visit or after being named heir."""
        db = self.scratch / "tunde-stale.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=206, content_dir=REAL_CONTENT, clock_mode="test", sealed=True)
            _wait_until_person_at(eng, "tunde-bhatt", "old-company-decks-3")
            _walk_to(eng, "old-company-decks-3")

            first = eng.talk("tunde-bhatt", topic="Tell me about the Patient Margin berth", act="ask")
            first_says = " ".join(str(t.get("says") or "") for t in first.get("topics") or [])
            self.assertIn("1,400", first_says)
            self.assertIn("thinking of putting my name down", first_says.lower())

            # Name Tunde heir, leave the deck, advance to next evening, return and ask if he's still holding Patient Margin
            p_heir = eng.propose_heir_name("tunde-bhatt")
            eng.confirm(p_heir["proposal_id"], by_player="I name Tunde Bhatt as my heir.")
            _walk_to(eng, "wanjiru-counter")
            eng.wait("24h", through=True)
            _wait_until_person_at(eng, "tunde-bhatt", "old-company-decks-3")
            _walk_to(eng, "old-company-decks-3")

            later = eng.talk("tunde-bhatt", topic="whether he is still holding the Patient Margin", act="ask")
            later_says = " ".join(str(t.get("says") or "") for t in later.get("topics") or [])
            self.assertNotIn(
                "thinking of putting my name down",
                later_says.lower(),
                f"Tunde repeated his Turn 7 pitch verbatim on a later visit: {later_says!r}",
            )

    def test_02_oyelaran_does_not_say_once_crew_list_closes_after_berth_filled(self) -> None:
        """Once Tunde signs the open berth on Patient Margin, Oyelaran must not say 'once the crew list closes'."""
        db = self.scratch / "oyelaran-berth.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=204, content_dir=REAL_CONTENT, clock_mode="test", sealed=True)
            # Mark applicant berth contract active (simulating Tunde signing on) and berth job filled
            with eng._write_tx():
                eng.log.append(
                    sim_time=eng._current_time(),
                    event_type="contract_upserted",
                    actor_id="tunde-bhatt",
                    location_id="berth-14",
                    visibility="public",
                    payload={
                        "contract_id": "contract-patient-margin-applicant-berth",
                        "status": "active",
                        "parties": ["captain-oyelaran", "tunde-bhatt"],
                        "signed_parties": ["captain-oyelaran", "tunde-bhatt"],
                        "title": "Patient Margin general hand berth",
                        "kind": "berth",
                        "amount": 1400,
                    },
                )
                eng.conn.execute(
                    "UPDATE jobs SET status = 'filled', holder_id = 'tunde-bhatt' WHERE id = 'patient-margin-general-hand'"
                )
            _wait_until_person_at(eng, "captain-oyelaran", "berth-14")
            _walk_to(eng, "berth-14")
            res = eng.talk("captain-oyelaran", topic="How is Patient Margin cargo looking?", act="ask")
            says = " ".join(str(t.get("says") or "") for t in res.get("topics") or [])
            self.assertNotIn(
                "once the crew list closes",
                says.lower(),
                f"Oyelaran still spoke as if the crew list were open after Tunde signed: {says!r}",
            )

    def test_03_ravi_contradiction_blurb_does_not_repeat_when_unchanged_but_updates_on_reprice(self) -> None:
        """Ravi must not repeat the identical Kestrel-4 addendum three turns running, yet must report the 1,750 repricing once it happens."""
        db = self.scratch / "ravi-kestrel.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=204, content_dir=REAL_CONTENT, clock_mode="test", sealed=True)
            with eng._write_tx():
                grant_claim(
                    eng.conn,
                    eng.log,
                    sim_time=eng._current_time(),
                    person_id="kash",
                    fact_id="kestrel4-drift-date",
                    source_type="inspected",
                    belief=True,
                )
                on_fact_shown(
                    eng.conn,
                    eng.log,
                    player_id="kash",
                    recipient_id="farid-mensah",
                    fact_ids=["kestrel4-drift-date"],
                    sim_time=eng._current_time(),
                    place_id="claims-exchange",
                )
                on_fact_shown(
                    eng.conn,
                    eng.log,
                    player_id="kash",
                    recipient_id="ravi-deshmukh",
                    fact_ids=["kestrel4-drift-date"],
                    sim_time=eng._current_time(),
                    place_id="claims-exchange",
                )
            _wait_until_person_at(eng, "ravi-deshmukh", "claims-exchange")
            _walk_to(eng, "claims-exchange")

            t1 = eng.talk("ravi-deshmukh", topic="Where does the kestrel-4 prospectus stand?", act="ask")
            s1 = " ".join(str(t.get("says") or "") for t in t1.get("topics") or [])
            self.assertIn("kestrel-4", s1.lower())

            # Next turn, nothing changed: must NOT repeat the identical addendum verbatim
            t2 = eng.talk("ravi-deshmukh", topic="Any news on kestrel-4?", act="ask")
            s2 = " ".join(str(t.get("says") or "") for t in t2.get("topics") or [])
            self.assertNotEqual(s2.strip(), s1.strip(), f"Ravi repeated identical Kestrel-4 blurb back-to-back: {s2!r}")

            # Advance past claim_repricing (drops price to 1,750 scrip)
            eng.wait("26h", through=True)
            _wait_until_person_at(eng, "ravi-deshmukh", "claims-exchange")
            _walk_to(eng, "claims-exchange")
            t3 = eng.talk("ravi-deshmukh", topic="What happened with the kestrel-4 asking price?", act="ask")
            s3 = " ".join(str(t.get("says") or "") for t in t3.get("topics") or [])
            self.assertIn("1,750", s3, f"Ravi failed to report updated 1,750 repricing after state changed: {s3!r}")

    def test_04_chidi_never_speaks_tunde_nineteen_year_old_line(self) -> None:
        """Chidi Okonkwo (50s hiring examiner) must never speak Tunde's 'broke nineteen-year-olds' line."""
        db = self.scratch / "chidi-cert.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=206, content_dir=REAL_CONTENT, clock_mode="test", sealed=True)
            _wait_until_person_at(eng, "chidi-okonkwo", "hiring-hall")
            _walk_to(eng, "hiring-hall")
            res = eng.talk(
                "chidi-okonkwo",
                topic="What do you think of the 280 scrip vacuum safety certificate?",
                act="ask",
            )
            says = " ".join(str(t.get("says") or "") for t in res.get("topics") or [])
            self.assertNotIn("nineteen-year-old", says.lower(), f"Chidi spoke Tunde's line: {says!r}")
            self.assertNotIn("stay broke", says.lower(), f"Chidi spoke Tunde's line: {says!r}")

    def test_05_why_preserves_all_distinct_sources_with_timestamps_and_keeps_private_safe(self) -> None:
        """Learning a note privately from Dov at T1 and publicly from Petra at T2 must keep BOTH sources with timestamps in `why` without leaking Dov's name."""
        db = self.scratch / "why-multisource.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=205, content_dir=REAL_CONTENT, clock_mode="test", sealed=True)
            t1 = "2260-08-14T19:37:00Z"
            t2 = "2260-08-14T19:50:00Z"
            with eng._write_tx():
                grant_claim(
                    eng.conn,
                    eng.log,
                    sim_time=t1,
                    person_id="kash",
                    fact_id="pm-seal-quote-deferred",
                    source_type="told_by",
                    source_person_id="dov-amadi",
                    belief="Petra Solis quoted Patient Margin 1,900 scrip fitted and Captain Oyelaran pushed it off.",
                    keep_source_private=True,
                )
                grant_claim(
                    eng.conn,
                    eng.log,
                    sim_time=t2,
                    person_id="kash",
                    fact_id="pm-seal-quote-deferred",
                    source_type="told_by",
                    source_person_id="petra-solis",
                    belief="Petra Solis quoted Patient Margin 1,900 scrip fitted and two days' work, pushed off until after this run.",
                    keep_source_private=False,
                )

            why_res = eng.why("pm-seal-quote-deferred", storyteller=False)
            chain = why_res["chain"]
            self.assertEqual(len(chain), 2, f"Expected both Dov (private) and Petra (public) in why chain, got: {chain}")
            self.assertEqual(chain[0]["source"], "private source")
            self.assertEqual(chain[0]["time"], t1)
            self.assertEqual(chain[1]["source"], "told_by:petra-solis")
            self.assertEqual(chain[1]["time"], t2)
            # Must NEVER leak Dov's private name
            self.assertNotIn("dov", json.dumps(why_res).lower())

            brief = eng.brief()["public"]
            kf = next(x for x in brief["known_facts"] if x.get("note") == why_res["note"])
            self.assertIn("sources", kf)
            self.assertEqual(len(kf["sources"]), 2)
            self.assertNotIn("dov", json.dumps(kf).lower())

    def test_06_veridian_loop_berth_links_ship_departure_and_met_contact_daria(self) -> None:
        """Berth offers and met ship crew must explicitly link Daria Osei <-> Veridian Loop <-> 28 August berth (without leaking unmet crew names)."""
        db = self.scratch / "daria-veridian.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=206, content_dir=REAL_CONTENT, clock_mode="test", sealed=True)

            # Before meeting Daria: berth has ship_id, ship_name, departs_at, but NEVER leaks unmet Daria Osei
            jobs_unmet = eng.job_list()["available"]
            vl_unmet = next(j for j in jobs_unmet if j["id"] == "veridian-loop-cargo-hand")
            self.assertEqual(vl_unmet.get("ship_id"), "veridian-loop")
            self.assertEqual(vl_unmet.get("ship_name"), "Veridian Loop")
            self.assertIn("2260-08-28", str(vl_unmet.get("departs_at") or ""))
            self.assertNotIn("daria", json.dumps(vl_unmet).lower())

            # After meeting Daria Osei: berth links Daria Osei in contacts, and `people --all` links Daria to Veridian Loop & open berth
            with eng._write_tx():
                eng.log.append(
                    sim_time=eng._current_time(),
                    event_type="person_met",
                    actor_id="kash",
                    visibility="private",
                    payload={"player_id": "kash", "person_id": "daria-osei"},
                )
            jobs_met = eng.job_list()["available"]
            vl_met = next(j for j in jobs_met if j["id"] == "veridian-loop-cargo-hand")
            contacts = vl_met.get("contacts") or []
            self.assertTrue(
                any(c.get("id") == "daria-osei" and c.get("name") == "Daria Osei" for c in contacts),
                f"Expected met purser Daria Osei in Veridian Loop berth contacts, got: {vl_met}",
            )

            all_people = eng.people(show_all=True)["people"]
            daria_entry = next(p for p in all_people if p.get("id") == "daria-osei")
            self.assertEqual(daria_entry.get("ship_id"), "veridian-loop")
            self.assertEqual(daria_entry.get("ship_name"), "Veridian Loop")
            self.assertIn("2260-08-28", str(daria_entry.get("departs_at") or ""))
            self.assertIn("veridian-loop-cargo-hand", daria_entry.get("open_berths") or [])

    def test_07_history_search_excludes_json_keys_and_play_compaction_keeps_exchange_quotes(self) -> None:
        """`history --search Ines` must not match ledger JSON key 'lines', must find Ines's exchange, and play.py compaction must keep npc_said."""
        db = self.scratch / "history-search.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=205, content_dir=REAL_CONTENT, clock_mode="test", sealed=True)
            # Trigger a ledger_posted event (contains JSON key `"lines"`)
            p_meal = eng.propose_pay("wanjiru-lindqvist", 4, reason="bowl of noodles")
            eng.confirm(p_meal["proposal_id"], by_player="Pay 4 scrip for noodles.")
            # Meet Ines and record an evening exchange
            with eng._write_tx():
                eng.log.append(
                    sim_time=eng._current_time(),
                    event_type="person_met",
                    actor_id="kash",
                    visibility="private",
                    payload={"player_id": "kash", "person_id": "ines-barrow"},
                )
                eng.log.append(
                    sim_time="2260-08-14T18:27:00Z",
                    event_type="person_exchange_recorded",
                    actor_id="kash",
                    location_id="repair-yard",
                    visibility="public",
                    payload={
                        "exchange_id": "ex-15",
                        "player_id": "kash",
                        "person_id": "ines-barrow",
                        "place_id": "repair-yard",
                        "act": "ask",
                        "subject": "inner cargo door on Patient Margin",
                        "player_said": "Did the inner cargo door hold last run?",
                        "npc_said": "He didn't like a door. It was inspected. Berth 14 at two if you want to look at the hull yourself.",
                    },
                )

            h_ines = eng.history(search="Ines")["events"]
            self.assertFalse(
                any(e["type"] == "ledger_posted" for e in h_ines),
                f"history --search Ines falsely matched ledger_posted via JSON key 'lines': {h_ines}",
            )
            self.assertTrue(
                any(
                    e["type"] == "person_exchange_recorded"
                    and "Berth 14 at two" in str((e.get("payload") or {}).get("npc_said") or "")
                    for e in h_ines
                ),
                f"history --search Ines missed Ines's recorded exchange: {h_ines}",
            )

            # Full display name with space must also match
            h_full = eng.history(search="Ines Barrow")["events"]
            self.assertTrue(
                any(e["type"] == "person_exchange_recorded" for e in h_full),
                f"history --search 'Ines Barrow' missed Ines's exchange: {h_full}",
            )

            # Verify play.py compaction preserves npc_said on person_exchange_recorded instead of blanking summary
            raw_cr = {
                "command": ["history", "--search", "Ines"],
                "rc": 0,
                "output": {"ok": True, "data": {"events": h_ines, "total": len(h_ines)}},
            }
            compacted = _compact_command_result(raw_cr, level=1)
            comp_blob = json.dumps(compacted)
            self.assertIn(
                "Berth 14 at two",
                comp_blob,
                f"play.py history compaction stripped npc_said from person_exchange_recorded: {comp_blob}",
            )

    def test_08_friendship_cues_mannerisms_and_skill_cues_vary(self) -> None:
        """Familiar NPCs must not all share identical canned cues; off-shift manners must drop workplace tools; starter skills have >=3 cues."""
        db = self.scratch / "cue-variety.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=201, content_dir=REAL_CONTENT, clock_mode="test", sealed=True)
            with eng._write_tx():
                for pid in ("wanjiru-lindqvist", "chidi-okonkwo", "jorgen-maki"):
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
                        payload={"person_id": pid, "target_id": "kash", "trust_delta": 12, "note": "familiar"},
                    )
            profiles = []
            for pid in ("wanjiru-lindqvist", "chidi-okonkwo", "jorgen-maki"):
                prow = eng.conn.execute("SELECT * FROM people WHERE id = ?", (pid,)).fetchone()
                profiles.append(tuple(relationship_profile(eng.conn, "kash", prow, eng._current_time()).get("visible_cues") or []))
            # Must not all emit the exact same 3-tuple of visible_cues
            self.assertGreater(len(set(profiles)), 1, f"All 3 familiar NPCs emitted identical visible_cues: {profiles}")

            # Petra off-shift on Deck 3 must NOT carry her Repair Yard calipers mannerism
            _wait_until_person_at(eng, "petra-solis", "old-company-decks-3")
            _walk_to(eng, "old-company-decks-3")
            tk_off = eng.talk("petra-solis", topic="Good evening", act="ask")
            self.assertNotIn(
                "caliper",
                str((tk_off.get("direction") or {}).get("manner") or "").lower(),
                f"Off-shift Petra on Deck 3 still had Repair Yard calipers mannerism: {tk_off.get('direction')}",
            )

            # Back-to-back substantive talk with the same NPC must suppress repeating identical manner verbatim
            tk_next = eng.talk("petra-solis", topic="How are the yard repair bays looking?", act="ask")
            self.assertNotEqual(
                str((tk_next.get("direction") or {}).get("manner") or "").strip(),
                str((tk_off.get("direction") or {}).get("manner") or "").strip(),
                "Consecutive talks with the same NPC repeated identical direction.manner verbatim",
            )

        # Starter skills must have >= 3 distinct novice & hand noticed_cues
        for sid in ("vacuum-operations", "hull-and-seals", "galley-craft", "cargo-handling", "manifest-and-ledger", "station-stewardship"):
            data = json.loads((REAL_CONTENT / "skills" / f"{sid}.json").read_text(encoding="utf-8"))
            nc = data.get("noticed_cues") or {}
            self.assertGreaterEqual(len(nc.get("novice") or []), 3, f"{sid} novice noticed_cues needs >= 3 entries")
            self.assertGreaterEqual(len(nc.get("hand") or []), 3, f"{sid} hand noticed_cues needs >= 3 entries")

    def test_09_days_1_to_2_choices_visibly_return_on_days_3_to_5(self) -> None:
        """Life turns begin by Day 3 and early deeds (heir named, cert earned, public record change) surface in Days 3-5 conversations."""
        db = self.scratch / "days3-5-echo.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=206, content_dir=REAL_CONTENT, clock_mode="test", sealed=True)
            # Day 1 deeds: name Jorgen Maki (Deck 3 resident staying on Ceres) heir
            _wait_until_person_at(eng, "jorgen-maki", "old-company-decks-3")
            _walk_to(eng, "old-company-decks-3")
            eng.talk("jorgen-maki", topic="hello")
            p_h = eng.propose_heir_name("jorgen-maki")
            eng.confirm(p_h["proposal_id"], by_player="I name Jorgen Maki as my heir.")

            with eng._write_tx():
                # Grant certificate via event log as if exam passed on Day 2
                eng.log.append(
                    sim_time=add_duration(eng._current_time(), hours=26),
                    event_type="certificate_granted",
                    actor_id="chidi-okonkwo",
                    location_id="hiring-hall",
                    visibility="public",
                    payload={
                        "holder_id": "kash",
                        "certificate_id": "vacuum-safety-cert",
                        "issuer_id": "chidi-okonkwo",
                        "serial": "CER-VAC-2260-0001",
                    },
                )
            # Advance to Day 3 (+54h)
            eng.wait("54h", through=True)

            # 1. Resident life turns must ALREADY be active by Day 3 (not waiting 21 days!)
            active_turns = int(
                eng.conn.execute(
                    "SELECT COUNT(*) FROM resident_life_turns WHERE status = 'active'"
                ).fetchone()[0]
            )
            self.assertGreaterEqual(
                active_turns,
                2,
                f"Expected >= 2 active resident life turns by Day 3, found {active_turns}",
            )

            # 2. Talking to Jorgen on Day 3 (without saying the word 'heir') must acknowledge being named heir!
            _wait_until_person_at(eng, "jorgen-maki", "old-company-decks-3")
            _walk_to(eng, "old-company-decks-3")
            tk = eng.talk("jorgen-maki", topic="Morning Jorgen, how are things?", act="ask")
            says_blob = " ".join(str(t.get("says") or "") for t in tk.get("topics") or []).lower()
            self.assertTrue(
                "heir" in says_blob or "name on" in says_blob or "paper" in says_blob,
                f"Day 1 heir naming did not surface when greeting Jorgen on Day 3: {tk.get('topics')}",
            )

            # Bit-exact replay check
            snap_before = snapshot_derived_state(eng.conn)
            eng.rebuild()
            self.assertEqual(snap_before, snapshot_derived_state(eng.conn))


if __name__ == "__main__":
    unittest.main()
