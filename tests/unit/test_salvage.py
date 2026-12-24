"""Unit, secrecy, fair-danger, and rebuild tests for the Salvage trade (Nineteenth additions)."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from methuselah.engine import Engine
from methuselah.operations import RefusalError
from methuselah.world import shortest_path

REPO_ROOT = Path(__file__).resolve().parents[2]
REAL_CONTENT = REPO_ROOT / "content"


def _walk_to(eng: Engine, dest: str) -> None:
    cur = eng.scene()["place"]["id"]
    if cur == dest:
        return
    sp = shortest_path(eng.conn, cur, dest)
    assert sp is not None, f"No path from {cur} to {dest}"
    for hop in sp[1][1:]:
        eng.move(hop)


class TestSalvageTrade(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="methuselah_salvage_")
        self.tmp_dir = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _new_sealed(self, name: str = "salv.db", seed: int = 1) -> Path:
        db = self.tmp_dir / name
        with Engine(db) as eng:
            eng.new_campaign(
                seed=seed,
                content_dir=REAL_CONTENT,
                clock_mode="test",
                sealed=True,
                player_name="Alex",
            )
        return db

    def test_day1_yard_stripping_careful_vs_fast_and_ladder_no_cert(self) -> None:
        """Day-1 player with 212 scrip and no cert can strip yard lots, earn skill/trust, and unlock Sanaa's crew."""
        db_care = self._new_sealed("careful.db", seed=1)
        db_fast = self._new_sealed("fast.db", seed=1)

        with Engine(db_care) as eng:
            _walk_to(eng, "repair-yard")
            sc = eng.scene()
            self.assertIn("water_market", sc)
            self.assertGreater(sc["water_market"]["propellant_price_scrip_per_t"], 0)
            avail_cmds = [item.get("command") for item in (sc.get("available_here") or [])]
            self.assertIn(["salvage", "strip", "lot-valve-crates", "--mode", "careful"], avail_cmds)
            self.assertIn(["salvage", "strip", "lot-valve-crates", "--mode", "fast"], avail_cmds)

            # Talk to Petra about salvage -> mentions bench lots & Sanaa
            t_petra = eng.talk("petra-solis" if any(p.get("id") == "petra-solis" for p in sc["people"]) else sc["people"][0]["ref"], topic="how do I get into salvage?", act="ask")
            blob_p = json.dumps(t_petra).lower()
            self.assertIn("sanaa", blob_p)

            prop = eng.propose_salvage_strip("lot-valve-crates", mode="careful")
            self.assertEqual(prop["pay"], 42)
            res = eng.confirm(prop["proposal_id"], by_player="Strip the valve crates carefully")
            sr = res["result"]
            self.assertGreaterEqual(sr["pay"], 49)
            self.assertTrue(sr["crew_ready"])
            self.assertEqual(sr["skill"]["id"], "hull-and-seals")
            chk = eng.check()
            self.assertTrue(chk["ok"], chk)
            eng.rebuild()
            self.assertTrue(eng.check()["ok"])

        with Engine(db_fast) as eng:
            _walk_to(eng, "repair-yard")
            prop_f = eng.propose_salvage_strip("lot-valve-crates", mode="fast")
            res_f = eng.confirm(prop_f["proposal_id"], by_player="Strip them fast")
            self.assertLess(res_f["result"]["pay"], sr["pay"])

    def test_sealed_save_never_leaks_wreck_secrets_before_inspection(self) -> None:
        """What killed each ship and what is hidden aboard NEVER appear in scene, status, filing, or talk until found."""
        db = self._new_sealed("sealed_secrets.db", seed=1)
        forbidden_before_discovery = [
            "4.2 bar",
            "relief heater",
            "Kemi Osei",
            "240V DC",
            "tamper-short",
            "wet chondrite",
            "400-metre",
            "hydrazine",
            "brass sextant",
            "260 scrip",
            "bearer chits",
            "eleven months",
        ]
        with Engine(db) as eng:
            eng.wait("90m", through=True)
            outputs: list[str] = []
            outputs.append(json.dumps(eng.salvage_status()))
            for place_id in ("repair-yard", "claims-exchange", "berths-north"):
                _walk_to(eng, place_id)
                sc = eng.scene()
                outputs.append(json.dumps(sc))
                for p in sc.get("people") or []:
                    ref = p.get("id") or p.get("ref")
                    if not ref:
                        continue
                    for q in ("salvage", "water price", "Glass Kettle", "Quiet Meridian", "Marigold Seven"):
                        outputs.append(json.dumps(eng.talk(ref, topic=q, act="ask")))
            _walk_to(eng, "claims-exchange")
            for wid in ("glass-kettle", "quiet-meridian", "marigold-seven"):
                outputs.append(json.dumps(eng.salvage_inspect_filing(wid)))

            # Also qualify and launch onto Glass Kettle (wherever Sanaa is on her schedule) and check on-wreck scene BEFORE inspecting any compartment!
            _walk_to(eng, "repair-yard")
            p1 = eng.propose_salvage_strip("lot-valve-crates", mode="careful")
            eng.confirm(p1["proposal_id"], by_player="Strip carefully")
            sc_yard = eng.scene()
            sanaa_here = any(p.get("id") == "sanaa-haddad" or "wrench" in str(p.get("appearance") or "").lower() for p in (sc_yard.get("people") or []))
            if not sanaa_here:
                _walk_to(eng, "berths-north")
            p_launch = eng.propose_salvage_launch("glass-kettle")
            outputs.append(json.dumps(p_launch))
            res_l = eng.confirm(p_launch["proposal_id"], by_player="Launch on Glass Kettle")
            outputs.append(json.dumps(res_l))
            outputs.append(json.dumps(eng.scene()))

            joined = "\n".join(outputs).lower()
            for term in forbidden_before_discovery:
                self.assertNotIn(
                    term.lower(),
                    joined,
                    f"Sealed wreck truth '{term}' leaked before inspection/discovery!",
                )

    def test_careful_vs_greedy_full_three_wreck_divergence_and_rebuild(self) -> None:
        """Careful and greedy players get distinct stories, payouts, records, and trust across all 3 wrecks."""
        db_care = self._new_sealed("three_care.db", seed=3)
        db_greed = self._new_sealed("three_greed.db", seed=3)

        # --- Careful player: inspects every compartment, works carefully, reports/returns finds, honours Marigold probate ---
        with Engine(db_care) as eng:
            _walk_to(eng, "repair-yard")
            p0 = eng.propose_salvage_strip("lot-valve-crates", mode="careful")
            eng.confirm(p0["proposal_id"], by_player="Careful yard strip")

            # Wreck 1: Glass Kettle (spare hand)
            _walk_to(eng, "berths-north")
            pl1 = eng.propose_salvage_launch("glass-kettle")
            eng.confirm(pl1["proposal_id"], by_player="Run out to Glass Kettle")

            # Moving away on foot while on a wreck must be refused
            with self.assertRaises(RefusalError):
                eng.move("docks-concourse")

            insp1 = eng.salvage_inspect_compartment("manifold-bay")
            self.assertIn("4.2 bar", insp1.get("hazard_spotted", ""))
            pw1 = eng.propose_salvage_work("manifold-bay", mode="careful")
            rw1 = eng.confirm(pw1["proposal_id"], by_player="Bleed and pull")
            self.assertFalse(rw1["result"]["hazard_triggered"])

            eng.salvage_inspect_compartment("aft-tank-collar")
            pw2 = eng.propose_salvage_work("aft-tank-collar", mode="careful")
            rw2 = eng.confirm(pw2["proposal_id"], by_player="Rig bladder")
            self.assertEqual(rw2["result"]["water_tonnes"], 12)

            eng.salvage_inspect_compartment("pilot-cubby")
            pw3 = eng.propose_salvage_work("pilot-cubby", mode="careful")
            rw3 = eng.confirm(pw3["proposal_id"], by_player="Recover locker")
            self.assertIn("discovered_find", rw3["result"])
            # Cannot return before deciding on pending find
            with self.assertRaises(RefusalError):
                eng.propose_salvage_return()
            pd1 = eng.propose_salvage_decide("kemi-osei-tin", "report-and-return")
            eng.confirm(pd1["proposal_id"], by_player="Turn in the tin and log")
            pr1 = eng.propose_salvage_return()
            rr1 = eng.confirm(pr1["proposal_id"], by_player="Return to Ceres")
            self.assertEqual(rr1["result"]["damage_paid_scrip"], 0)
            self.assertGreater(rr1["result"]["player_haul_pay"], 100)

            # Wreck 2: Quiet Meridian (buy ticket at Claims Exchange after reading filing -> 55% share!)
            # Ensure exchange is open (08:00-18:00)
            if eng.scene()["time"][11:16] < "08:15" or eng.scene()["time"][11:16] >= "17:30":
                eng.wait("until 09:00", through=True)
            _walk_to(eng, "claims-exchange")
            eng.salvage_inspect_filing("quiet-meridian")
            pt2 = eng.propose_salvage_ticket("quiet-meridian")
            self.assertFalse(pt2["blind_bid"])
            eng.confirm(pt2["proposal_id"], by_player="Buy Quiet Meridian ticket")
            _walk_to(eng, "berths-north")
            pl2 = eng.propose_salvage_launch("quiet-meridian")
            self.assertEqual(pl2["role"], "ticket_holder")
            self.assertEqual(pl2["share_pct"], 55)
            eng.confirm(pl2["proposal_id"], by_player="Launch to Quiet Meridian")
            eng.salvage_inspect_compartment("bus-locker")
            pw_qm1 = eng.propose_salvage_work("bus-locker", mode="careful")
            eng.confirm(pw_qm1["proposal_id"], by_player="Isolate and pull")
            pw_qm2 = eng.propose_salvage_work("core-drawer", mode="careful")
            eng.confirm(pw_qm2["proposal_id"], by_player="Extract wafer")
            pd2 = eng.propose_salvage_decide("unfiled-ice-wafer", "file-at-exchange")
            eng.confirm(pd2["proposal_id"], by_player="File openly")
            pr2 = eng.propose_salvage_return()
            eng.confirm(pr2["proposal_id"], by_player="Return home")

            # Wreck 3: Marigold Seven (honour probate by leaving cabin sealed!)
            if eng.scene()["time"][11:16] < "08:15" or eng.scene()["time"][11:16] >= "17:30":
                eng.wait("until 09:00", through=True)
            _walk_to(eng, "claims-exchange")
            pt3 = eng.propose_salvage_ticket("marigold-seven")
            self.assertTrue(pt3["blind_bid"])  # bought without reading filing -> blind bid!
            self.assertIn("Blind bid", pt3.get("notice") or "")
            eng.confirm(pt3["proposal_id"], by_player="Bid blind on Marigold Seven")
            _walk_to(eng, "berths-north")
            pl3 = eng.propose_salvage_launch("marigold-seven")
            eng.confirm(pl3["proposal_id"], by_player="Launch to Marigold Seven")
            insp_m = eng.salvage_inspect_compartment("tail-thruster-cage")
            self.assertIn("hydrazine", insp_m.get("hazard_spotted", "").lower())
            pw_m1 = eng.propose_salvage_work("tail-thruster-cage", mode="careful")
            eng.confirm(pw_m1["proposal_id"], by_player="Cold unbolt clutch")
            pw_m2 = eng.propose_salvage_work("cargo-spine", mode="careful")
            eng.confirm(pw_m2["proposal_id"], by_player="Strip spine cleanly")
            # Stop early without breaking probate cabin seal!
            pr3 = eng.propose_salvage_return()
            rr3 = eng.confirm(pr3["proposal_id"], by_player="Leave cabin sealed and return")
            self.assertIn("probate", rr3["result"]["probate_note"].lower())

            care_status = eng.salvage_status()
            care_sanaa_trust = int(
                eng.conn.execute(
                    "SELECT trust FROM relationships WHERE person_id='sanaa-haddad' AND target_id='alex'"
                ).fetchone()[0]
            )
            self.assertTrue(eng.check()["ok"])
            eng.rebuild()
            self.assertTrue(eng.check()["ok"])

        # --- Greedy player: cuts blind on Glass Kettle (triggers fair non-lethal blowback) & pockets Kemi's tin ---
        with Engine(db_greed) as eng:
            _walk_to(eng, "repair-yard")
            p0 = eng.propose_salvage_strip("lot-valve-crates", mode="fast")
            eng.confirm(p0["proposal_id"], by_player="Fast strip")
            _walk_to(eng, "berths-north")
            pl1 = eng.propose_salvage_launch("glass-kettle")
            eng.confirm(pl1["proposal_id"], by_player="Launch")
            # Cut manifold-bay fast WITHOUT inspecting -> non-lethal blowback, suit damaged, reduced haul!
            pw_bad = eng.propose_salvage_work("manifold-bay", mode="fast")
            rw_bad = eng.confirm(pw_bad["proposal_id"], by_player="Torch through it")
            self.assertTrue(rw_bad["result"]["hazard_triggered"])
            self.assertEqual(rw_bad["result"]["damage_bill_scrip"], 75)
            self.assertFalse(rw_bad["result"].get("fatal", False))
            # Strip pilot cubby fast & pocket Kemi's watch quietly
            pw_c = eng.propose_salvage_work("pilot-cubby", mode="fast")
            eng.confirm(pw_c["proposal_id"], by_player="Strip console")
            pd_g = eng.propose_salvage_decide("kemi-osei-tin", "pocket-quietly")
            eng.confirm(pd_g["proposal_id"], by_player="Pocket quietly")
            pr_g = eng.propose_salvage_return()
            rr_g = eng.confirm(pr_g["proposal_id"], by_player="Return")
            self.assertEqual(rr_g["result"]["damage_paid_scrip"], 75)
            greed_sanaa_trust = int(
                eng.conn.execute(
                    "SELECT trust FROM relationships WHERE person_id='sanaa-haddad' AND target_id='alex'"
                ).fetchone()[0]
            )
            self.assertLess(greed_sanaa_trust, care_sanaa_trust)
            self.assertTrue(eng.check()["ok"])
            eng.rebuild()
            self.assertTrue(eng.check()["ok"])

    def test_fair_danger_ignoring_spotted_hazard_warns_and_kills_cleanly(self) -> None:
        """Ignoring a spotted hazard gives an explicit LETHAL DANGER notice, and confirming kills via person_dies."""
        db = self._new_sealed("fatal_choice.db", seed=2)
        with Engine(db) as eng:
            _walk_to(eng, "repair-yard")
            p0 = eng.propose_salvage_strip("lot-valve-crates", mode="careful")
            eng.confirm(p0["proposal_id"], by_player="Careful strip")
            _walk_to(eng, "berths-north")
            pl = eng.propose_salvage_launch("glass-kettle")
            eng.confirm(pl["proposal_id"], by_player="Launch")
            # Inspect first -> hazard is explicitly spotted
            eng.salvage_inspect_compartment("manifold-bay")
            # Choosing fast AFTER spotting the hazard MUST attach LETHAL DANGER notice!
            pw_fatal = eng.propose_salvage_work("manifold-bay", mode="fast")
            self.assertIn("LETHAL DANGER", pw_fatal.get("notice") or "")
            res = eng.confirm(pw_fatal["proposal_id"], by_player="Cut hot anyway")
            self.assertTrue(res["result"]["fatal"])
            prow = eng.conn.execute("SELECT status FROM people WHERE id='alex'").fetchone()
            self.assertEqual(prow["status"], "dead")
            self.assertTrue(eng.check()["ok"])
            eng.rebuild()
            self.assertTrue(eng.check()["ok"])

    def test_salvage_command_in_bridge_and_play_consent_gates(self) -> None:
        """`salvage` is derived automatically into ALLOWED_SUBCOMMANDS and COMMAND_PROTOCOL, and proposals are guarded."""
        from tools.play import COMMAND_PROTOCOL, classify_proposal_stakes
        from tools.runtime.bridge import ALLOWED_SUBCOMMANDS

        self.assertIn("salvage", ALLOWED_SUBCOMMANDS)
        self.assertIn('["salvage"', COMMAND_PROTOCOL)
        s_strip = classify_proposal_stakes({
            "action": "salvage_strip",
            "pay": 42,
            "cost": {"money": 0, "minutes": 180},
            "summary": "Strip yard salvage lot 'Valve crates' (careful, 180m, 42 scrip)",
        })
        self.assertEqual(s_strip["pay_scrip"], 42)
        self.assertTrue(s_strip["needs_verifier"])
        s_launch = classify_proposal_stakes({
            "action": "salvage_launch",
            "cost": {"money": 0, "minutes": 360},
            "summary": "Launch salvage run to The Glass Kettle",
        })
        self.assertTrue(s_launch["irreversible"])
        self.assertTrue(s_launch["needs_verifier"])
        s_lethal = classify_proposal_stakes({
            "action": "salvage_work",
            "cost": {"money": 0, "minutes": 35},
            "notice": "LETHAL DANGER: Outward-split weld at 4.2 bar. Cutting hot here risks fatal suit breach / death.",
            "summary": "Salvage Forward Manifold on The Glass Kettle (fast, 35m)",
        })
        self.assertTrue(s_lethal["dangerous"])
        self.assertTrue(s_lethal["always_wait_turn"])

    def test_blind_careful_bites_while_inspected_careful_succeeds_and_empty_run_pays_zero(self) -> None:
        """Uninspected hazard bites even in careful mode; inspecting makes care effective; empty run pays 0."""
        db_blind = self._new_sealed("blind_careful.db", seed=11)
        with Engine(db_blind) as eng:
            _walk_to(eng, "repair-yard")
            eng.confirm(eng.propose_salvage_strip("lot-valve-crates", mode="careful")["proposal_id"], by_player="Strip")
            _walk_to(eng, "berths-north")
            # First test empty launch->return: pays 0 and does NOT strip the wreck
            bal0 = eng.status()["player"]["money"]
            eng.confirm(eng.propose_salvage_launch("glass-kettle")["proposal_id"], by_player="Launch")
            ret0 = eng.confirm(eng.propose_salvage_return()["proposal_id"], by_player="Return empty")["result"]
            self.assertEqual(ret0["player_haul_pay"], 0)
            self.assertEqual(ret0["balance"], bal0)
            gk0 = next(w for w in eng.salvage_status()["wrecks"] if w["id"] == "glass-kettle")
            self.assertFalse(gk0["completed"], "Empty turnaround must not mark untouched wreck stripped")

            # Now launch again and work manifold-bay BLIND in careful mode -> hazard MUST bite!
            if eng.scene()["time"][11:16] >= "13:00" and eng.scene()["time"][11:16] < "15:15":
                eng.wait("until 15:20", through=True)
            eng.confirm(eng.propose_salvage_launch("glass-kettle")["proposal_id"], by_player="Launch")
            rw = eng.confirm(eng.propose_salvage_work("manifold-bay", mode="careful")["proposal_id"], by_player="Work carefully")["result"]
            self.assertTrue(rw["hazard_triggered"], rw)
            self.assertLess(rw["value_gained_scrip"], 240, rw)
            self.assertGreater(rw["damage_bill_scrip"], 0, rw)
            self.assertEqual(rw["water_tonnes"], 0, rw)
            self.assertFalse(rw.get("fatal", False))
            self.assertTrue(eng.check()["ok"])
            eng.rebuild()
            self.assertTrue(eng.check()["ok"])


if __name__ == "__main__":
    unittest.main()
