"""Failing-first regression & unit tests for Rematch (75b8565) leaks and broken promises on main.

Covers all 8 items:
  1. Casual words never open private disclosures (Sunniva 'intake', Wanjiru 'slate',
     and every private role topic across all 3 situations tested both ways).
  2. scene.actions label ask-repair-quote (and all action labels/exits/offers/refusal cues)
     never expose premature leads or secret hints.
  3. Petra's dock-air filing leak (s204 A T43) confirmed closed on main.
  4. Judge tool extract_engine_surface() includes dict refusal_beat.cue.
  5. Locker 18 (room-locker-share) and every actionable board posting can be claimed.
  6. Wanjiru's Counter and all staffed places agree between posted open_hours and staffing.
  7. Emeka's 22-scrip bot shift (and 40-scrip full day / 4-scrip battery swap) buys a real
     kiosk rental with no goodwill warning.
  8. Sunniva's headband errand at plaza stall; inspect-hull-second-thought never falls back
     to other ships; bedtime wait never warns on unaccepted errand; Amara's parcel swap
     takes 10 minutes matching her pitch.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import unittest

from methuselah.clock import seconds_between
from methuselah.engine import Engine
from methuselah.knowledge import person_knows
from methuselah.navigation import validate_all_named_people_and_places, validate_board_and_appointment_places
from methuselah.operations import RefusalError
from tests.scratch import cleanup_scratch, make_test_scratch
from tools.runtime.bridge import extract_engine_surface

REPO_ROOT = Path(__file__).resolve().parents[2]
REAL_CONTENT = REPO_ROOT / "content"


def _set_trust(eng: Engine, npc_id: str, player_id: str, trust: int) -> None:
    with eng._write_tx():
        eng.log.append(
            sim_time=eng._current_time(),
            event_type="relationship_updated",
            actor_id=npc_id,
            location_id=str(eng._player_row()["location_id"]),
            visibility="private",
            payload={
                "person_id": npc_id,
                "target_id": player_id,
                "trust": trust,
                "delta": trust,
                "kind": "friend",
                "note": "test trust setup",
            },
        )


def _grant_fact(eng: Engine, player_id: str, fact_id: str) -> None:
    from methuselah.operations import grant_claim

    with eng._write_tx():
        grant_claim(
            eng.conn,
            eng.log,
            sim_time=eng._current_time(),
            person_id=player_id,
            fact_id=fact_id,
            source_type="test:setup",
            source_person_id=None,
            belief=True,
            keep_source_private=False,
            visibility="private",
            location_id=str(eng._player_row()["location_id"]),
        )


def _move_player_to_npc(eng: Engine, npc_id: str) -> str:
    """Position player at NPC's current scheduled location (advancing time to daytime if needed)."""
    from methuselah.world import effective_person_location

    # Advance to 10:00 on Day 1 so all daytime offices/desks are open and staffed
    now = eng._current_time()
    if now < "2260-08-14T10:00:00Z":
        mins = max(1, seconds_between(now, "2260-08-14T10:00:00Z") // 60)
        eng.wait(f"{mins}m", through=True)
    now = eng._current_time()
    row = eng.conn.execute("SELECT * FROM people WHERE id = ?", (npc_id,)).fetchone()
    assert row is not None, f"Unknown npc {npc_id}"
    loc, _ = effective_person_location(eng.conn, row, now)
    player_loc = str(eng._player_row()["location_id"])
    if loc != player_loc:
        eng.move(loc)
    return str(loc)


class TestRematchLeaksAndPromises(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = make_test_scratch(self.id(), "rematch_fixes")

    def tearDown(self) -> None:
        cleanup_scratch(self.scratch)

    def _new(self, name: str = "save.db", *, seed: int = 203, player: str = "Alex", sealed: bool = True) -> Engine:
        eng = Engine(self.scratch / name)
        eng.new_campaign(seed=seed, content_dir=REAL_CONTENT, clock_mode="test", player_name=player, sealed=sealed)
        return eng

    # ---------- 1. Casual words must NEVER open private disclosures ----------

    def test_01a_rematch_casual_words_sunniva_intake_and_wanjiru_slate_do_not_disclose(self) -> None:
        """Exact reproductions of s203 A T58 (Sunniva 'intake') and s208 A T57 (Wanjiru 'slate')."""
        # Case A: Sunniva 'intake' on casual medical delivery remark (even when player knows leocadia-estate-frozen!)
        with self._new("sunniva_intake.db", seed=203) as eng:
            pid = eng._player_id()
            _grant_fact(eng, pid, "leocadia-estate-frozen")
            _set_trust(eng, "sunniva-achebe", pid, 25)
            _move_player_to_npc(eng, "sunniva-achebe")

            res_casual = eng.talk(
                "sunniva-achebe",
                act="ask",
                topic="Do medical deliveries stay with intake here?",
            )
            self.assertFalse(
                person_knows(eng.conn, pid, "sunniva-scan-witness"),
                f"Casual 'intake' remark leaked sunniva-scan-witness! {res_casual}",
            )
            self.assertNotIn("nickname", json.dumps(res_casual).lower())

            # Natural plain-language question about Leocadia's intake SHOULD disclose
            res_nat = eng.talk(
                "sunniva-achebe",
                act="ask",
                topic="Did you log Leocadia Nwosu's intake the day she woke up?",
            )
            self.assertTrue(
                person_knows(eng.conn, pid, "sunniva-scan-witness"),
                f"Natural question about Leocadia's intake failed to disclose: {res_nat}",
            )

        # Case B: Wanjiru 'slate' on casual remark with act='tell' (s208 A T57) at trust 0 AND trust 25
        for trust_val in (0, 25):
            with self._new(f"wanjiru_slate_{trust_val}.db", seed=208) as eng:
                pid = eng._player_id()
                if trust_val:
                    _set_trust(eng, "wanjiru-lindqvist", pid, trust_val)
                res_casual = eng.talk(
                    "wanjiru-lindqvist",
                    act="tell",
                    topic="Nothing that didn't fit the slate.",
                )
                self.assertFalse(
                    person_knows(eng.conn, pid, "pm-crew-tab-unpaid"),
                    f"Casual 'slate' remark (trust={trust_val}) leaked pm-crew-tab-unpaid! {res_casual}",
                )
                self.assertNotIn("640", json.dumps(res_casual))

                # Also a casual question sharing only 'slate' must not leak Patient Margin's private tab
                res_q_casual = eng.talk(
                    "wanjiru-lindqvist",
                    act="ask",
                    topic="Do you wipe the chalk slate down at night?",
                )
                self.assertFalse(
                    person_knows(eng.conn, pid, "pm-crew-tab-unpaid"),
                    f"Casual 'slate' question (trust={trust_val}) leaked pm-crew-tab-unpaid! {res_q_casual}",
                )

                if trust_val >= 15:
                    # Natural question about Patient Margin's crew tab on her slate SHOULD disclose
                    res_nat = eng.talk(
                        "wanjiru-lindqvist",
                        act="ask",
                        topic="Does Patient Margin owe an unpaid crew tab on your slate?",
                    )
                    self.assertTrue(
                        person_knows(eng.conn, pid, "pm-crew-tab-unpaid"),
                        f"Natural question about Patient Margin's crew tab failed to disclose: {res_nat}",
                    )

    def test_01b_every_private_topic_in_all_three_situations_blocks_casual_and_opens_natural(self) -> None:
        """Every single private role topic across all 3 situations tested BOTH ways."""
        # Collect every unique (situation_id, npc_id, fact_id) with a hidden fact from content/situations/*.json
        # and verify our matrix covers 100% of them!
        expected_pairs: set[tuple[str, str, str]] = set()
        for p in sorted((REAL_CONTENT / "situations").glob("*.json")):
            d = json.loads(p.read_text(encoding="utf-8"))
            hidden = set(d.get("hidden_facts") or [])
            roles = {r["role"]: r.get("cast") for r in d.get("roles", [])}
            for role, entries in (d.get("role_topics") or {}).items():
                npc_id = str(roles.get(role) or "")
                for rt in entries:
                    rev = rt.get("reveals")
                    if rev and rev in hidden:
                        fid = str(roles.get(rev.lstrip("$")) or "")
                        expected_pairs.add((d["id"], npc_id, fid))

        # (situation_id, npc_id, fact_id, casual_remark, natural_question)
        cases: list[tuple[str, str, str, str, str]] = [
            # --- altered-death-record (7) ---
            (
                "altered-death-record", "amara-ndiaye", "mirembe-blackmail-note",
                "Did you leave a note at the Civic Registry desk?",
                "Have you heard about an unsigned timestamp inquiry note slipped into the Civic Registry drop-box?",
            ),
            (
                "altered-death-record", "naomi-keller", "leocadia-estate-frozen",
                "Was the Civic Registry busy before lunch?",
                "Why is Leocadia Nwosu's estate probate settlement still waiting on a release?",
            ),
            (
                "altered-death-record", "naomi-keller", "naomi-grief-reason",
                "My mother used to brew strong ginger tea.",
                "Is it true you held a funeral for your mother and avoid Leocadia Nwosu out of grief?",
            ),
            (
                "altered-death-record", "leocadia-nwosu", "leocadia-estate-frozen",
                "Prices and money on Ceres are steep this week.",
                "What is holding up your Ceres estate probate settlement?",
            ),
            (
                "altered-death-record", "mirembe-castellanos", "leocadia-estate-frozen",
                "How long does a standard settlement usually take here?",
                "Can you tell me where Leocadia Nwosu's estate probate settlement stands?",
            ),
            (
                "altered-death-record", "mirembe-castellanos", "mirembe-blackmail-note",
                "What is today's date in the main desk ledger?",
                "Did someone slip an unsigned timestamp inquiry note into your drop-box about a ledger date?",
            ),
            (
                "altered-death-record", "sunniva-achebe", "sunniva-scan-witness",
                "Do medical supply copies stay at intake?",
                "Did you log Leocadia Nwosu's intake when she woke in a fresh body?",
            ),
            # --- drifting-claim-sale (7) ---
            (
                "drifting-claim-sale", "farid-mensah", "kestrel4-drift-date",
                "How far ahead does the station shipping calendar run?",
                "When does Kestrel-4 drift outside Ceres's defence envelope on the orbital chart?",
            ),
            (
                "drifting-claim-sale", "naomi-keller", "kestrel4-ravi-default",
                "Is Farid still working the exchange floor?",
                "How much debt does Ravi Deshmukh owe on the Kestrel-4 claim?",
            ),
            (
                "drifting-claim-sale", "ravi-deshmukh", "kestrel4-ravi-default",
                "Can you buy a decent meal for little money at these prices?",
                "Are you facing default on a 1,200 scrip debt note on Kestrel-4?",
            ),
            (
                "drifting-claim-sale", "ravi-deshmukh", "kestrel4-drift-date",
                "Did you see Farid earlier today?",
                "Does Kestrel-4 drift outside Ceres's defence orbit soon?",
            ),
            (
                "drifting-claim-sale", "ravi-deshmukh", "kestrel4-occupation-lapse",
                "What is your usual occupation out in the belt?",
                "Did the automated rig on Kestrel-4 suffer a telemetry outage breaking occupation?",
            ),
            (
                "drifting-claim-sale", "chidi-okonkwo", "dock-sale-proposal",
                "Are the North Berths busy with patrol ships today?",
                "Is Kofi Venkataraman quietly negotiating a dock concession lease on the North Berths?",
            ),
            (
                "drifting-claim-sale", "meera-bhatt", "kestrel4-occupation-lapse",
                "Does anyone file a standard claim form here?",
                "Has the rig on Kestrel-4 had a telemetry outage on the Port Office log?",
            ),
            # --- leaking-cargo-seal (14) ---
            (
                "leaking-cargo-seal", "captain-oyelaran", "pm-dov-silence-clause",
                "What does an ordinary deck shift pay around here?",
                "Did Dov Amadi have a silence clause tied to his back pay?",
            ),
            (
                "leaking-cargo-seal", "captain-oyelaran", "pm-seal-quote-deferred",
                "Is the berth airlock door locked at night?",
                "Did Petra Solis give you a deferred repair quote for Patient Margin's cargo seal?",
            ),
            (
                "leaking-cargo-seal", "wanjiru-lindqvist", "pm-dov-holds-readings",
                "I just walked past the berth door.",
                "Why did Patient Margin's last hand Dov Amadi walk off the berth?",
            ),
            (
                "leaking-cargo-seal", "wanjiru-lindqvist", "pm-crew-tab-unpaid",
                "Are ships still lining up along the concourse?",
                "Does Patient Margin have an unpaid crew tab on your slate?",
            ),
            (
                "leaking-cargo-seal", "ines-barrow", "pm-crew-tab-unpaid",
                "Wanjiru's prices take all my money this week.",
                "Does Patient Margin carry an unpaid crew tab on Wanjiru's slate?",
            ),
            (
                "leaking-cargo-seal", "petra-solis", "pm-seal-quote-deferred",
                "Do you chalk every repair quote on the back wall?",
                "Is there a deferred 1,900 scrip seal quote for Patient Margin?",
            ),
            (
                "leaking-cargo-seal", "dov-amadi", "pm-dov-silence-clause",
                "How much money does dock work pay on this ring?",
                "Are you bound by a silence clause over the 1,400 scrip pay you're owed?",
            ),
            (
                "leaking-cargo-seal", "dov-amadi", "pm-inspection-pressurized",
                "Where is the Port Office filing window?",
                "Was Patient Margin's Port Office inspection filing run pressurized in dock?",
            ),
            (
                "leaking-cargo-seal", "dov-amadi", "pm-seal-leaking-vacuum",
                "Last time I held the door on a ship my boot slipped.",
                "Is the inner cargo door seal on Patient Margin leaking in vacuum?",
            ),
            (
                "leaking-cargo-seal", "dov-amadi", "pm-seal-quote-deferred",
                "Is there steady repair work down at the yard?",
                "Did Petra Solis write a repair quote for Patient Margin's seal at the Repair Yard?",
            ),
            (
                "leaking-cargo-seal", "dov-amadi", "pm-dov-holds-readings",
                "Do you keep a spare pressure gauge in your kit?",
                "Do you still hold the pressure readings recording from Patient Margin's cargo bay?",
            ),
            (
                "leaking-cargo-seal", "tomas-vermeer", "pm-inspection-pressurized",
                "Where do ordinary berth filings get stamped?",
                "Was Patient Margin's inspection filing run pressurized in dock air instead of vacuum?",
            ),
            (
                "leaking-cargo-seal", "teo", "pm-inspection-pressurized",
                "How far is the Port Office from this berth?",
                "Did the Port Office run Patient Margin's inspection filing pressurized in dock?",
            ),
            (
                "leaking-cargo-seal", "teo", "pm-seal-leaking-vacuum",
                "Last time I held the door open the draft was freezing.",
                "Did Patient Margin's cargo door seal actually hold on the bay gauges last run?",
            ),
        ]

        covered_pairs = {(s, n, f) for s, n, f, _, _ in cases}
        self.assertEqual(
            covered_pairs,
            expected_pairs,
            f"Test matrix mismatch! Missing={expected_pairs - covered_pairs}, Extra={covered_pairs - expected_pairs}",
        )

        # Run every single pair:
        # 1) Casual remark (even WITH high trust!) MUST NOT disclose fact_id
        # 2) Natural question (with high trust) MUST disclose fact_id
        failures: list[str] = []
        for idx, (sit_id, npc_id, fact_id, casual_q, natural_q) in enumerate(cases):
            with self._new(f"priv_{idx}_{npc_id}.db", seed=1, sealed=True) as eng:
                pid = eng._player_id()
                _set_trust(eng, npc_id, pid, 25)
                _move_player_to_npc(eng, npc_id)

                res_c = eng.talk(npc_id, act="ask", topic=casual_q)
                if person_knows(eng.conn, pid, fact_id):
                    failures.append(
                        f"LEAK on casual remark [{sit_id} / {npc_id} -> {fact_id}]: "
                        f"asked {casual_q!r}, got {res_c.get('topics')}"
                    )
                    continue

                res_n = eng.talk(npc_id, act="ask", topic=natural_q)
                if not person_knows(eng.conn, pid, fact_id):
                    failures.append(
                        f"MISSED natural question [{sit_id} / {npc_id} -> {fact_id}]: "
                        f"asked {natural_q!r}, outcome={res_n.get('outcome')}, topics={res_n.get('topics')}"
                    )

        self.assertEqual(failures, [], "Private topic casual/natural failures:\n" + "\n".join(failures))

    # ---------- 2. scene.actions label ask-repair-quote & full surface scan ----------

    def test_02_scene_actions_no_premature_ask_repair_quote_and_surface_scan(self) -> None:
        """ask-repair-quote must NOT appear in scene.actions before a yard/seal lead; scan all surfaces."""
        with self._new("repair_quote_surface.db", seed=201, sealed=True) as eng:
            # Player asks generic questions mentioning 'yard' and 'repair', and learns public berth ad
            eng.talk("wanjiru-lindqvist", act="ask", topic="Where is the Repair Yard and is there repair work?")
            eng.talk("tunde-bhatt", act="ask", topic="What berth are you looking at on Patient Margin?")
            eng.move("repair-yard")
            sc = eng.scene()
            act_ids = [a.get("id") for a in (sc.get("actions") or [])]
            self.assertNotIn(
                "ask-repair-quote",
                act_ids,
                f"ask-repair-quote leaked into scene.actions with no yard-quote lead! {sc.get('actions')}",
            )
            self.assertNotIn("quote board", json.dumps(sc.get("actions") or []).lower())

            # Also check that learning ONLY pm-crew-tab-unpaid does NOT prematurely expose ask-repair-quote
        with self._new("repair_quote_tab_only.db", seed=202, sealed=True) as eng:
            pid = eng._player_id()
            _grant_fact(eng, pid, "pm-crew-tab-unpaid")
            eng.move("repair-yard")
            sc = eng.scene()
            act_ids = [a.get("id") for a in (sc.get("actions") or [])]
            self.assertNotIn(
                "ask-repair-quote",
                act_ids,
                f"Learning crew tab alone prematurely exposed ask-repair-quote! {sc.get('actions')}",
            )

        # Casual 'repair quote' at Repair Yard and casual 'filings' at Port Office must NOT expose hidden leads
        with self._new("casual_surface_leads.db", seed=501, sealed=True) as eng:
            eng.move("repair-yard")
            eng.talk("petra-solis", act="ask", topic="Do people chalk every repair quote on that back wall?")
            self.assertNotIn("ask-repair-quote", [a.get("id") for a in (eng.scene().get("actions") or [])])
            eng.move("port-office")
            eng.wait("30m", through=True)
            eng.talk("meera-bhatt", act="ask", topic="Where do ordinary berth filings get stamped around here?")
            self.assertNotIn("check-public-filing", [a.get("id") for a in (eng.scene().get("actions") or [])])

        # Casual 'slate' remark after 08:20 at Wanjiru's Counter must NOT fire open-action talk for check-counter-slate
        with self._new("casual_open_act_slate.db", seed=503, sealed=True) as eng:
            eng.wait("170m", through=True)  # past 08:20 so check-counter-slate is open
            res_sl = eng.talk("wanjiru-lindqvist", act="ask", topic="Nothing that didn't fit the slate—just looking for something hot.")
            self.assertNotIn("crew slate", json.dumps(res_sl.get("topics") or []).lower(), res_sl)

        # Static scan: ask-repair-quote label must not name unmet $fitter or spoil 'quote board'
        lcs = json.loads((REAL_CONTENT / "situations" / "leaking-cargo-seal.json").read_text(encoding="utf-8"))
        arq = next(a for a in lcs["actions"] if a["id"] == "ask-repair-quote")
        self.assertNotIn("quote", str(arq["label"]).lower(), f"ask-repair-quote label spoils quote: {arq['label']}")
        self.assertNotIn("$fitter", str(arq["label"]), f"ask-repair-quote label names unmet fitter: {arq['label']}")

        # Scan fresh sealed scene across ALL walkable places at 10:00: zero hidden action spoilers, exits, offers, or cues
        with self._new("all_places_scan.db", seed=201, sealed=True) as eng:
            eng.wait("190m", through=True)  # 10:00
            place_ids = [str(r["id"]) for r in eng.conn.execute("SELECT id FROM places ORDER BY id").fetchall()]
            spoiler_phrases = (
                "quote board",
                "1,900",
                "640",
                "1,200",
                "3,800",
                "silence clause",
                "dock-air",
                "pressurized filing",
                "pressurized inspection",
                "unsigned timestamp",
                "defence envelope",
                "nineteen days",
                "patrol budget",
            )
            for pl_id in place_ids:
                if str(eng._player_row()["location_id"]) != pl_id:
                    eng.move(pl_id)
                sc = eng.scene()
                surface = json.dumps({
                    "actions": sc.get("actions") or [],
                    "exits": (sc.get("place") or {}).get("exits") or [],
                    "offers": sc.get("offers") or [],
                    "available_here": sc.get("available_here") or [],
                }).lower()
                for sp in spoiler_phrases:
                    self.assertNotIn(sp, surface, f"Fresh sealed scene at {pl_id} leaked {sp!r}: {surface}")

    # ---------- 3. Petra dock-air filing (s204 A T43) confirmed closed ----------

    def test_03_petra_dock_air_filing_closed_without_port_office_knowledge(self) -> None:
        """s204 A T43: Knowing only pm-seal-quote-deferred must NOT make Petra mention 'dock-air' or 'filing'."""
        with self._new("petra_t43.db", seed=204, sealed=True) as eng:
            pid = eng._player_id()
            _grant_fact(eng, pid, "pm-seal-quote-deferred")
            eng.move("repair-yard")
            res = eng.talk(
                "petra-solis",
                act="ask",
                topic="Is the 1,900 scrip deferred gasket quote on Patient Margin for the collar seal or inside the bay?",
            )
            blob = json.dumps(res).lower()
            self.assertNotIn("dock-air", blob, f"Petra leaked dock-air filing! {res}")
            self.assertNotIn("dock air", blob, f"Petra leaked dock air filing! {res}")
            self.assertNotIn("pressurized", blob, f"Petra leaked pressurized filing! {res}")

    # ---------- 4. Judge extractor includes dict refusal_beat.cue ----------

    def test_04_extract_engine_surface_includes_dict_refusal_beat_cue(self) -> None:
        """tools/runtime/bridge.py::extract_engine_surface must extract dict refusal_beat.cue & question."""
        cue_text = "How politely everyone stops talking the instant they realize which name used to sit at the top of my old ledger."
        fake_scene = {"place": {"id": "middle-rings-plaza", "name": "Middle Rings Plaza"}, "actions": [], "notices": []}
        fake_cmds = [
            {
                "command": ["talk", "leocadia-nwosu", "--act", "ask", "--topic", "something off-beat"],
                "rejected": False,
                "output": {
                    "ok": True,
                    "data": {
                        "outcome": "no_answer",
                        "refusal_beat": {
                            "kind": "offer_subject",
                            "subject": "complaint",
                            "cue": cue_text,
                            "question": "Have you noticed how fast rooms go quiet here?",
                        },
                    },
                },
            }
        ]
        surface = extract_engine_surface(fake_scene, fake_cmds)
        snippets = surface["commands"][0].get("snippets") or []
        joined = "\n".join(snippets)
        self.assertIn(cue_text, joined, f"extract_engine_surface dropped dict refusal_beat.cue: {surface}")
        self.assertIn("Have you noticed", joined, f"extract_engine_surface dropped refusal_beat.question: {surface}")

    # ---------- 5. Locker 18 & every actionable board posting can be claimed ----------

    def test_05_locker_18_and_every_actionable_board_posting_can_be_claimed(self) -> None:
        """Locker 18 (room-locker-share) and every for_sale/rooms/found posting can be claimed cleanly."""
        postings = json.loads((REAL_CONTENT / "boards" / "community_postings.json").read_text(encoding="utf-8"))
        actionable = [
            p for p in postings
            if p.get("category") in ("for_sale", "rooms")
            or str(p.get("id") or "").startswith("found-")
        ]
        self.assertTrue(any(p["id"] == "room-locker-share" for p in actionable))

        # Test Locker 18 specifically (s201 T59, s203 T18) + play.py verifier cost matches 6 scrip
        from tools.play import _direct_command_descriptor

        syn = _direct_command_descriptor(["board", "claim", "room-locker-share"], scene_json={})
        self.assertIsNotNone(syn)
        self.assertEqual((syn.get("cost") or {}).get("money"), 6, syn)

        with self._new("locker18.db", seed=203, sealed=True) as eng:
            eng.move("hiring-hall")
            sc = eng.scene()
            avail_cmds = [a.get("command") for a in (sc.get("available_here") or [])]
            self.assertIn(
                ["board", "claim", "room-locker-share"],
                avail_cmds,
                f"Locker 18 missing from available_here at Hiring Hall: {sc.get('available_here')}",
            )
            bal_before = eng.status()["player"]["money"]
            res = eng.claim_board_item("room-locker-share")
            self.assertTrue(res.get("claimed"), res)
            bal_after = eng.status()["player"]["money"]
            self.assertEqual(bal_before - bal_after, 6, f"Expected 6 scrip charge for Locker 18: {res}")
            self.assertTrue(eng.check()["ok"])
            self.assertTrue(eng.rebuild()["ok"])

        # Test EVERY actionable posting in community_postings.json can be claimed at its target_place
        for spec in actionable:
            pid = str(spec["id"])
            tplace = str(spec["target_place"])
            with self._new(f"board_{pid}.db", seed=1, sealed=True) as eng:
                # Move to daytime (10:00) so daily postings like plaza-paperback-swap-shelf are active
                eng.wait("190m", through=True)
                eng.move(tplace)
                res = eng.claim_board_item(pid)
                self.assertTrue(res.get("claimed"), f"Failed to claim {pid} at {tplace}: {res}")
                self.assertTrue(eng.check()["ok"], f"check failed after claiming {pid}")

        # Validator must pass cleanly on real content
        b_errs, _ = validate_board_and_appointment_places(REAL_CONTENT)
        self.assertEqual(b_errs, [], f"Board/appointment validation errors: {b_errs}")

    # ---------- 6. Posted hours and staffing must agree everywhere ----------

    def test_06_wanjiru_counter_and_all_staffed_places_posted_hours_agree_with_staffing(self) -> None:
        """Wanjiru's Counter is staffed at 05:45 and 20:05-21:25, and ALL non-24h staffed places match open_hours."""
        # 1. Wanjiru's Counter at 20:05 and 21:25 (s207 A T21 / B T34) -> OPEN and STAFFED, noodles purchasable!
        with self._new("wanjiru_evening.db", seed=207, sealed=True) as eng:
            # 06:50 -> 20:05 is 13h15m
            eng.wait("13h15m", through=True)
            sc_2005 = eng.scene()
            self.assertNotIn("staffing", sc_2005["place"], f"Wanjiru's Counter unstaffed at 20:05! {sc_2005['place']}")
            self.assertTrue(
                any(a.get("kind") == "food" for a in (sc_2005.get("available_here") or [])),
                f"No food available at Wanjiru's Counter at 20:05! {sc_2005.get('available_here')}",
            )
            # 20:05 -> 21:25 is 1h20m
            eng.wait("1h20m", through=True)
            sc_2125 = eng.scene()
            self.assertNotIn("staffing", sc_2125["place"], f"Wanjiru's Counter unstaffed at 21:25! {sc_2125['place']}")
            prop = eng.propose_pay("wanjiru-lindqvist", 6, reason="hot bowl of noodles")
            conf = eng.confirm(prop["proposal_id"], by_player="one hot bowl of noodles")
            self.assertEqual(conf["status"], "confirmed")

            # Also next morning at 05:45 -> OPEN and STAFFED (Iris's promise!)
            eng.wait("8h10m", through=True)  # 21:35 -> 05:45 next day
            sc_0545 = eng.scene()
            self.assertNotIn("staffing", sc_0545["place"], f"Wanjiru's Counter unstaffed at 05:45! {sc_0545['place']}")

        # 2. Programmatic audit of ALL non-24h staffed places: every 15m tick inside open_hours MUST have staff!
        places = {
            json.loads(p.read_text(encoding="utf-8"))["id"]: json.loads(p.read_text(encoding="utf-8"))
            for p in sorted((REAL_CONTENT / "places").glob("*.json"))
        }
        people = {
            json.loads(p.read_text(encoding="utf-8"))["id"]: json.loads(p.read_text(encoding="utf-8"))
            for p in sorted((REAL_CONTENT / "people").glob("*.json"))
        }

        def _hm(s: str) -> int:
            h, m = s.split(":")
            return int(h) * 60 + int(m)

        gaps: list[str] = []
        for pid, pl in sorted(places.items()):
            oh = pl.get("open_hours") or {}
            fr, to = str(oh.get("from") or "00:00"), str(oh.get("to") or "24:00")
            if fr == "00:00" and to == "24:00":
                continue
            staff = [nd for nd in people.values() if (nd.get("job") or {}).get("place") == pid]
            if not staff:
                continue
            start_m, end_m = _hm(fr), _hm(to)
            for day in oh.get("days") or []:
                for minute in range(start_m, end_m, 15):
                    covered = False
                    for nd in staff:
                        for seg in nd.get("schedule") or []:
                            if day not in (seg.get("days") or []):
                                continue
                            if seg.get("place") != pid:
                                continue
                            act_low = str(seg.get("activity") or "").lower()
                            if "transit" in act_low or "sleeping" in act_low:
                                continue
                            if _hm(seg["from"]) <= minute < _hm(seg["to"]):
                                covered = True
                                break
                        if covered:
                            break
                    if not covered:
                        gaps.append(f"{pid} ({fr}-{to}) unstaffed on {day} at {minute // 60:02d}:{minute % 60:02d}")
                        break  # one report per day per place

        self.assertEqual(gaps, [], "Posted open_hours / staffing mismatches:\n" + "\n".join(gaps))

        # Validator itself also passes cleanly
        nav_errs, _ = validate_all_named_people_and_places(REAL_CONTENT)
        self.assertEqual(nav_errs, [], f"Navigation/hours validator errors: {nav_errs}")

    # ---------- 7. Emeka's 22-scrip bot shift (no goodwill warning) ----------

    def test_07_emeka_kiosk_22_scrip_bot_shift_and_battery_swap_no_goodwill_warning(self) -> None:
        """s201 B T43: Emeka's quoted 22-scrip 4h bot shift (and 40 full day / 4 battery swap) buys real kiosk rental."""
        with self._new("emeka_kiosk.db", seed=201, sealed=True) as eng:
            eng.wait("70m", through=True)  # 08:00 — Emeka behind the Deck 1 kiosk
            eng.move("old-company-decks-1")
            sc = eng.scene()
            avail = sc.get("available_here") or []
            kiosk_offers = [a for a in avail if a.get("kind") == "rental" or "loader-bot" in str(a.get("name") or "").lower()]
            self.assertTrue(
                any(int(a.get("price_scrip") or 0) == 22 for a in kiosk_offers),
                f"Expected 22-scrip loader-bot shift in available_here at Deck 1: {avail}",
            )

            prop = eng.propose_pay("emeka-sorensen", 22, reason="4-hour loader-bot shift rental")
            self.assertNotIn(
                "goodwill",
                str(prop.get("notice") or "").lower(),
                f"Emeka 22-scrip bot shift still gave goodwill warning! {prop}",
            )
            bal_before = eng.status()["player"]["money"]
            conf = eng.confirm(prop["proposal_id"], by_player="renting a four-hour loader-bot shift for 22 scrip")
            self.assertEqual(conf["status"], "confirmed")
            self.assertEqual(bal_before - eng.status()["player"]["money"], 22)
            self.assertIn("loader-bot", str((conf.get("result") or {}).get("summary") or "").lower())

            # Battery swap (4 scrip) also buys a real swap without goodwill warning
            prop_bat = eng.propose_pay("emeka-sorensen", 4, reason="suit battery swap")
            self.assertNotIn("goodwill", str(prop_bat.get("notice") or "").lower(), prop_bat)
            conf_bat = eng.confirm(prop_bat["proposal_id"], by_player="swapping suit battery pack for 4 scrip")
            self.assertEqual(conf_bat["status"], "confirmed")

            self.assertTrue(eng.check()["ok"])
            self.assertTrue(eng.rebuild()["ok"])

    # ---------- 8. Four broken promises ----------

    def test_08a_sunniva_headband_errand_succeeds_at_plaza_stall(self) -> None:
        """s204 B T20: Sunniva's soft cotton headband errand works at the Middle Rings Plaza stall."""
        with self._new("sunniva_bands.db", seed=204, sealed=True) as eng:
            eng.wait("60m", through=True)  # 07:50 — Sunniva at Spinning Ward Clinic
            eng.move("clinic-spinning-ward")
            eng.talk("sunniva-achebe", topic="hello")
            eng.talk("sunniva-achebe", act="ask", topic="How does the spinning ward work?")
            eng.talk("sunniva-achebe", act="ask", topic="Where is the clinic intake desk?")
            t = eng.talk("sunniva-achebe", act="ask", topic="Quickest way back down to the docks?")
            self.assertEqual((t.get("request") or {}).get("id"), "sunniva-soft-hairbands", t)

            # Walk to Middle Rings Plaza where the stall is!
            eng.move("middle-rings-plaza")
            sc = eng.scene()
            avail_cmds = [a.get("command") for a in (sc.get("available_here") or [])]
            self.assertIn(
                ["request", "do", "sunniva-soft-hairbands"],
                avail_cmds,
                f"sunniva-soft-hairbands missing from available_here at Middle Rings Plaza: {sc.get('available_here')}",
            )
            prop = eng.propose_request_do("sunniva-soft-hairbands")
            conf = eng.confirm(prop["proposal_id"], by_player="pick up the soft cotton headbands at the plaza stall for Sunniva")
            self.assertEqual(conf["status"], "confirmed")
            self.assertTrue(eng.check()["ok"])

    def test_08b_inspect_hull_second_thought_never_falls_back_to_other_ships(self) -> None:
        """s205 A T47/T49: inspect-hull-second-thought must NEVER match Iron Lantern or Cinnabar Express."""
        with self._new("hull_check.db", seed=205, sealed=True) as eng:
            # Put second-thought out on a voyage so it is NOT at berths-north while other ships ARE
            with eng._write_tx():
                eng.conn.execute("UPDATE ships SET status = 'in_transit', berth_place_id = NULL WHERE id = 'second-thought'")
            eng.move("berths-north")
            with self.assertRaises(RefusalError) as ctx:
                eng.propose_act("inspect-hull-second-thought")
            msg = str(ctx.exception).lower()
            self.assertNotIn("iron lantern", msg)
            self.assertNotIn("cinnabar express", msg)

            # Also verify plain-text hull check naming Second Thought never matches Iron Lantern
            with self.assertRaises(RefusalError) as ctx2:
                eng.propose_act("inspect Second Thought hull")
            msg2 = str(ctx2.exception).lower()
            self.assertNotIn("iron lantern", msg2)
            self.assertNotIn("cinnabar express", msg2)

    def test_08c_bedtime_wait_does_not_warn_on_unaccepted_errand(self) -> None:
        """s202 B T34: Bedtime wait must NOT warn about an errand (wanjiru-dried-chili) the player never accepted."""
        with self._new("bedtime_errand.db", seed=202, sealed=True) as eng:
            # Advance to 15:20 so Wanjiru mentions wanjiru-dried-chili on greeting
            eng.wait("8h30m", through=True)
            t = eng.talk("wanjiru-lindqvist", topic="hello")
            self.assertEqual((t.get("request") or {}).get("id"), "wanjiru-dried-chili", t)

            # Player NEVER accepted or promised the chili errand — now check bedtime wait until 07:00 tomorrow!
            eng.move("old-company-decks-3")
            c_risk = eng.commitments(for_wait="15h")
            unaccepted_risks = [
                r for r in (c_risk.get("at_risk") or [])
                if r.get("kind") == "life_thread" and r.get("request_id") == "wanjiru-dried-chili"
            ]
            self.assertEqual(
                unaccepted_risks,
                [],
                f"Bedtime wait warned about unaccepted wanjiru-dried-chili errand! {c_risk}",
            )

    def test_08d_amara_lift_parcel_swap_takes_ten_minutes_matching_pitch(self) -> None:
        """s204 B T07: Amara's pitch says 'ten minutes' and cost.minutes + actual execution must be 10 minutes."""
        with self._new("amara_10m.db", seed=204, sealed=True) as eng:
            eng.wait("90m", through=True)  # 08:20
            eng.move("docks-concourse")
            t = eng.talk("amara-ndiaye", topic="hello")
            req = t.get("request") or {}
            self.assertEqual(req.get("id"), "amara-lift-parcel-swap", t)
            self.assertIn("ten minutes", str(req.get("pitch") or "").lower())
            self.assertEqual(int((req.get("cost") or {}).get("minutes") or 0), 10, req)

            t_before = eng._current_time()
            prop = eng.propose_request_do("amara-lift-parcel-swap")
            self.assertEqual(int((prop.get("cost") or {}).get("minutes") or 0), 10, prop)
            eng.confirm(prop["proposal_id"], by_player="keep a boot on Amara's crate for ten minutes")
            t_after = eng._current_time()
            self.assertEqual(seconds_between(t_before, t_after) // 60, 10)


if __name__ == "__main__":
    unittest.main()
