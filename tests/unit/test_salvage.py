"""Unit, secrecy, fair-danger, and rebuild tests for the Salvage trade (Nineteenth additions)."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from methuselah import salvage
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

    def test_round5_1_settlement_estimate_on_hull_matches_paid_settlement(self) -> None:
        """Round 5 #1: Before returning, scene, Sanaa, and return proposal state itemized net/estimates matching actual settlement."""
        db = self._new_sealed("r5_net.db", seed=81)
        with Engine(db) as eng:
            _walk_to(eng, "repair-yard")
            eng.confirm(eng.propose_salvage_strip("lot-valve-crates", mode="careful")["proposal_id"], by_player="Strip")
            # Launch early next morning (07:10) so the 6h burn out, hull work, and 6h burn back land on the SAME day (same water price)
            eng.wait("until 07:10", through=True)
            _walk_to(eng, "berths-north")
            eng.confirm(eng.propose_salvage_launch("glass-kettle")["proposal_id"], by_player="Launch")
            eng.salvage_inspect_compartment("pilot-cubby")
            eng.confirm(eng.propose_salvage_work("pilot-cubby", mode="careful")["proposal_id"], by_player="Secure tin")
            eng.salvage_inspect_compartment("aft-tank-collar")
            eng.confirm(eng.propose_salvage_work("aft-tank-collar", mode="careful")["proposal_id"], by_player="Strap ice")
            eng.confirm(eng.propose_salvage_decide("kemi-osei-tin", "report-and-return")["proposal_id"], by_player="Turn in tin")

            sc = eng.scene()
            est = (sc.get("active_salvage") or {}).get("settlement_estimate")
            self.assertIsInstance(est, dict, f"Missing settlement_estimate on active_salvage: {sc.get('active_salvage')}")
            for k in (
                "hardware_scrip",
                "water_tonnes",
                "water_price_scrip_per_t",
                "water_value_scrip",
                "gross_haul_scrip",
                "bunkering_deduction_scrip",
                "player_share_scrip",
                "stipend_scrip",
                "player_haul_pay",
                "damage_bill_scrip",
                "expected_net_scrip",
                "estimate_fields",
            ):
                self.assertIn(k, est, f"Missing key {k!r} in settlement_estimate: {est}")
            self.assertTrue(est["estimate_fields"], "Water-dependent figures must be marked as estimates")

            # Asking Sanaa on the hull about deductions/net returns the engine breakdown, never 'no_answer'
            talk_net = eng.talk("sanaa-haddad", topic="What comes off the gross before my twenty percent share?", act="ask")
            self.assertEqual(talk_net["outcome"], "answered", talk_net)
            sanaa_blob = " ".join(str(t.get("says") or "") for t in (talk_net.get("topics") or []))
            self.assertIn(str(est["expected_net_scrip"]), sanaa_blob)
            self.assertIn("estimate", sanaa_blob.lower())

            # Return proposal states itemized expected net before player confirms
            prop_ret = eng.propose_salvage_return()
            self.assertIn("settlement_estimate", prop_ret)
            self.assertIn(str(est["expected_net_scrip"]), prop_ret["summary"])

            # Confirming return on the same day (unchanged price) pays EXACTLY what was estimated
            bal_before = eng.status()["player"]["money"]
            ret = eng.confirm(prop_ret["proposal_id"], by_player="Burn home")["result"]
            self.assertEqual(ret["player_haul_pay"], est["player_haul_pay"])
            self.assertEqual(ret["gross_haul_scrip"], est["gross_haul_scrip"])
            self.assertEqual(ret["player_haul_pay"] - ret["damage_paid_scrip"], est["expected_net_scrip"])
            # Actual ledger change equals expected_net_scrip (modulo any daily living tick during the 6h burn)
            living_delta = sum(int(x["amount"]) for x in (ret.get("ledger_changes_during_step") or []))
            self.assertEqual(ret["balance"] - bal_before, est["expected_net_scrip"] + living_delta)

    def test_round5_2_honest_family_returns_have_zero_bounty_attached(self) -> None:
        """Round 5 #2: Returning Kemi Osei's tin or Bram Verhoeven's sextant has 0 scrip attached to the choice; any insurer act comes later."""
        db = self._new_sealed("r5_nobounty.db", seed=82)
        with Engine(db) as eng:
            _walk_to(eng, "repair-yard")
            eng.confirm(eng.propose_salvage_strip("lot-valve-crates", mode="careful")["proposal_id"], by_player="Strip")
            # Launch early next morning (07:10) so the 6h burn out, hull work, and 6h burn back land on the SAME day (same water price)
            eng.wait("until 07:10", through=True)
            _walk_to(eng, "berths-north")
            eng.confirm(eng.propose_salvage_launch("glass-kettle")["proposal_id"], by_player="Launch")
            eng.salvage_inspect_compartment("pilot-cubby")
            eng.confirm(eng.propose_salvage_work("pilot-cubby", mode="careful")["proposal_id"], by_player="Secure tin")

            prop_dec = eng.propose_salvage_decide("kemi-osei-tin", "report-and-return")
            self.assertEqual(int(prop_dec.get("pay") or 0), 0, f"Decent act must not advertise a bounty: {prop_dec}")
            eng.confirm(prop_dec["proposal_id"], by_player="Turn in the tin for her family")

            ret = eng.confirm(eng.propose_salvage_return()["proposal_id"], by_player="Return")["result"]
            find_s = next(f for f in ret["find_settlements"] if f["find_id"] == "kemi-osei-tin")
            self.assertEqual(find_s["payout_scrip"], 0, f"Immediate return must not pay a bounty: {find_s}")

            # Marigold Seven's return-to-probate must also carry 0 immediate bounty in content
            marigold = json.loads((REAL_CONTENT / "salvage" / "wrecks" / "marigold-seven.json").read_text(encoding="utf-8"))
            cab = next(c for c in marigold["compartments"] if c["id"] == "cabin-bulkhead")
            ret_prob = next(ch for ch in cab["hidden_find"]["choices"] if ch["id"] == "return-to-probate")
            self.assertEqual(int(ret_prob.get("payout_scrip") or 0), 0, f"Marigold probate return still has bounty: {ret_prob}")

            # Days later, insurer/family may send their own independent reimbursement through the ledger (not attached to the choice)
            bal_after_return = eng.status()["player"]["money"]
            eng.wait("4d", through=True)
            rows = eng.conn.execute(
                """
                SELECT le.description, ll.delta
                FROM ledger_lines ll
                JOIN ledger_entries le ON le.id = ll.entry_id
                WHERE ll.account_id = 'alex' AND le.entry_type = 'salvage_insurer_grant'
                """
            ).fetchall()
            self.assertTrue(rows, "Expected delayed independent insurer/family settlement days later")
            self.assertGreater(int(rows[0]["delta"]), 0)
            self.assertTrue(eng.check()["ok"])
            eng.rebuild()
            self.assertTrue(eng.check()["ok"])

    def test_round5_3_salvage_step_surfaces_real_ledger_charges_and_marks_tally_not_charge(self) -> None:
        """Round 5 #3: station charges are reported, none run while out on a wreck, and hardware tally clearly states 0 charged now."""
        db = self._new_sealed("r5_ledger.db", seed=81)
        with Engine(db) as eng:
            _walk_to(eng, "repair-yard")
            eng.confirm(eng.propose_salvage_strip("lot-valve-crates", mode="careful")["proposal_id"], by_player="Strip")
            # A living charge taken on the station is reported with its real amount.
            pid = eng.status()["player"]["id"]
            before = eng.status()["player"]["money"]
            last_id = salvage._max_player_ledger_id(eng.conn, pid)
            eng.wait("until 23:58", through=True)
            charged = salvage._ledger_changes_since(eng.conn, pid, last_id)
            self.assertLess(eng.status()["player"]["money"], before)
            self.assertEqual(sum(int(x["amount"]) for x in charged), eng.status()["player"]["money"] - before)

            # Launch the next day so inspection crosses 23:55 out on the wreck.
            eng.wait("until 17:40", through=True)
            _walk_to(eng, "berths-north")
            eng.confirm(eng.propose_salvage_launch("glass-kettle")["proposal_id"], by_player="Launch")
            bal_before_insp = eng.status()["player"]["money"]
            insp = eng.salvage_inspect_compartment("pilot-cubby")
            bal_after_insp = eng.status()["player"]["money"]
            delta_insp = bal_after_insp - bal_before_insp
            self.assertEqual(delta_insp, 0, "Ceres living costs pause while the player is out on a wreck")
            self.assertEqual(sum(int(x["amount"]) for x in insp.get("ledger_changes_during_step") or []), 0)
            self.assertEqual(insp["balance"], bal_after_insp)

            # Working compartments adds gross tally (35 and 40) with 0 charged now!
            bal_pre_work = eng.status()["player"]["money"]
            w1 = eng.confirm(eng.propose_salvage_work("pilot-cubby", mode="careful")["proposal_id"], by_player="Secure tin")["result"]
            self.assertEqual(w1["charged_now_scrip"], 0)
            self.assertEqual(w1["settlement_status"], "tally_only_settled_on_return")
            self.assertEqual(w1["balance"], bal_pre_work)
            self.assertEqual(eng.status()["player"]["money"], bal_pre_work)


if __name__ == "__main__":
    unittest.main()
