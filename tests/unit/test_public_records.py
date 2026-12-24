"""Unit tests for Seventeenth additions Point 1 (`methuselah/records.py`: public facts move)."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import unittest

from methuselah.engine import Engine
from tests.scratch import cleanup_scratch, make_test_scratch

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTENT_DIR = REPO_ROOT / "content"


def _cli(save: Path, *args: str, storyteller: bool = False) -> tuple[int, dict]:
    cmd = [sys.executable, "-m", "methuselah", "--save", str(save), "--json"]
    if storyteller:
        cmd.append("--storyteller")
    cmd.extend(args)
    proc = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True)
    return proc.returncode, json.loads(proc.stdout)


class TestPublicFactsMove(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = make_test_scratch(self.id(), "unit-records")
        self.save = self.scratch / "game.db"

    def tearDown(self) -> None:
        cleanup_scratch(self.scratch)

    def _new(self, seed: int = 61, *, sealed: bool = True) -> None:
        args = ["new", "--seed", str(seed), "--clock", "test", "--content", str(CONTENT_DIR), "--player", "Rafe"]
        if sealed:
            args.append("--sealed")
        rc, d = _cli(self.save, *args)
        self.assertEqual(rc, 0, d)

    def test_patient_margin_public_facts_move_board_wage_tunde_oyelaran_yard_and_bank(self) -> None:
        """Showing dock-air inspection & yard quote moves Port Office, berth board, wage, Tunde, Oyelaran, yard, and bank without leaking sealed secrets."""
        self._new(seed=61, sealed=True)

        # Before anything is shown, scene has no public_records and no secret leaks!
        rc_s0, s0 = _cli(self.save, "scene")
        self.assertEqual(rc_s0, 0, s0)
        self.assertNotIn("public_records", s0["data"])

        # Rafe asks Tunde about the berth, checks Repair Yard quote, and pulls the Port Office dock-air filing (NO Dov / NO hidden leak!)
        self.assertEqual(_cli(self.save, "talk", "tunde-bhatt", "--topic", "berth patient margin")[0], 0)
        self.assertEqual(_cli(self.save, "move", "docks-concourse")[0], 0)
        self.assertEqual(_cli(self.save, "move", "repair-yard")[0], 0)
        rc_q, d_q = _cli(self.save, "act", "quote")
        self.assertEqual(rc_q, 0, d_q)
        self.assertEqual(_cli(self.save, "confirm", d_q["data"]["proposal_id"], "--by-player", "Yes")[0], 0)

        self.assertEqual(_cli(self.save, "move", "docks-concourse")[0], 0)
        self.assertEqual(_cli(self.save, "move", "port-office")[0], 0)
        rc_f, d_f = _cli(self.save, "act", "inspection")
        self.assertEqual(rc_f, 0, d_f)
        self.assertEqual(_cli(self.save, "confirm", d_f["data"]["proposal_id"], "--by-player", "Yes")[0], 0)

        # Tomas Vermeer is at Port Office from 07:30 -> show him the dock-air filing!
        self.assertEqual(_cli(self.save, "wait", "15m", "--through")[0], 0)
        rc_sh, d_sh = _cli(self.save, "show", "pressurized dock inspection", "--to", "tomas-vermeer")
        self.assertEqual(rc_sh, 0, d_sh)
        self.assertTrue(d_sh["data"]["reactions"], d_sh)
        # Sealed-secret guarantee: no mention of Dov or 0.2 kPa/hr anywhere!
        blob_sh = json.dumps(d_sh).lower()
        self.assertNotIn("dov", blob_sh)
        self.assertNotIn("0.2", blob_sh)

        # After 25m, Port Office page updates and drops 'inspected clean'
        self.assertEqual(_cli(self.save, "wait", "25m", "--through")[0], 0)
        rc_po, d_po = _cli(self.save, "scene")
        self.assertEqual(rc_po, 0, d_po)
        po_recs = d_po["data"].get("public_records") or []
        self.assertTrue(any(r["record"] == "port_office_filing" and "pressurized in dock" in r["text"].lower() for r in po_recs), po_recs)

        # Walk to Docks Concourse and show Tunde the dock-air filing + deferred quote; Tunde stops reading the old card!
        self.assertEqual(_cli(self.save, "move", "docks-concourse")[0], 0)
        rc_st, d_st = _cli(self.save, "show", "pressurized dock", "--to", "tunde-bhatt")
        self.assertEqual(rc_st, 0, d_st)
        self.assertTrue(any(r["kind"] == "applicant_holds_off" for r in d_st["data"]["reactions"]), d_st)
        self.assertNotIn("leaks in vacuum", json.dumps(d_st).lower())

        # Talking to Tunde about the clean file / 1,400 berth MUST NOT revert to the old clean-file card!
        rc_tt, d_tt = _cli(self.save, "talk", "tunde-bhatt", "--topic", "berth 1400 clean file signing")
        self.assertEqual(rc_tt, 0, d_tt)
        tunde_says = " ".join(t["says"] for t in d_tt["data"].get("topics", [])).lower()
        self.assertNotIn("still reads clean on paper", tunde_says)
        self.assertIn("holding off signing", tunde_says)

        # Advance 9 hours (past Tunde's 370m auto-sign AND past berth board sync, yard, bank, and captain wage move!)
        self.assertEqual(_cli(self.save, "wait", "9h", "--through")[0], 0)

        # 1) Berth board on Docks Concourse dropped 'clean' AND wage rose above 1,400 AND Oyelaran posted rebuttal!
        rc_dc, d_dc = _cli(self.save, "scene")
        self.assertEqual(rc_dc, 0, d_dc)
        dc_recs = d_dc["data"].get("public_records") or []
        self.assertTrue(any(r["record"] == "berth_board" and "dock-air" in r["text"].lower() for r in dc_recs), dc_recs)
        self.assertTrue(any(r.get("wage") and r["wage"] > 1400 for r in dc_recs), dc_recs)
        self.assertTrue(any("rebuttal" in (r.get("rebuttal") or "").lower() for r in dc_recs), dc_recs)

        # 2) Open berth job itself reflects the new higher wage, and Tunde did NOT sign!
        rc_jl, d_jl = _cli(self.save, "job", "list")
        pm_jobs = [j for j in d_jl["data"]["available"] if "patient-margin" in j["id"]]
        self.assertTrue(pm_jobs, d_jl["data"]["available"])
        self.assertGreater(pm_jobs[0]["pay"], 1400)

        with Engine(self.save) as eng:
            tunde_row = eng.conn.execute("SELECT ship_id, job_title FROM people WHERE id = 'tunde-bhatt'").fetchone()
            self.assertIsNone(tunde_row["ship_id"])
            self.assertNotIn("Patient Margin", str(tunde_row["job_title"] or ""))

        # 3) Repair Yard shows standby slate & Claims Exchange shows bank credit review!
        self.assertEqual(_cli(self.save, "move", "repair-yard")[0], 0)
        rc_ry, d_ry = _cli(self.save, "scene")
        self.assertTrue(any(r["record"] == "yard_slate" for r in d_ry["data"].get("public_records", [])), d_ry["data"])

        self.assertEqual(_cli(self.save, "move", "docks-concourse")[0], 0)
        self.assertEqual(_cli(self.save, "wait", "15h", "--through")[0], 0)  # Next morning 09:00+ when Exchange is open
        self.assertEqual(_cli(self.save, "move", "claims-exchange")[0], 0)
        rc_ce, d_ce = _cli(self.save, "scene")
        self.assertTrue(any(r["record"] == "credit_review" for r in d_ce["data"].get("public_records", [])), d_ce["data"])

        # Sealed save stayed completely secret-safe and rebuild + check pass!
        self.assertEqual(_cli(self.save, "rebuild")[0], 0)
        self.assertTrue(_cli(self.save, "check")[1]["data"]["ok"])

    def test_drifting_claim_and_altered_death_record_move_public_records(self) -> None:
        """Showing public drift/telemetry facts moves Claims Exchange prospectus/price/escrow; showing timestamp inquiry moves Civic Registry docket."""
        self._new(seed=61, sealed=False)

        # Wait to 08:20 so Farid (08:15+) is at Claims Exchange
        self.assertEqual(_cli(self.save, "wait", "90m", "--through")[0], 0)
        self.assertEqual(_cli(self.save, "move", "docks-concourse")[0], 0)
        self.assertEqual(_cli(self.save, "move", "claims-exchange")[0], 0)

        # Ask Farid about the prospectus (which discloses only the public kestrel4-prospectus-vague)
        rc_ft, d_ft = _cli(self.save, "talk", "farid-mensah", "--topic", "prospectus kestrel")
        self.assertEqual(rc_ft, 0, d_ft)
        # Showing ONLY the vague public prospectus must NOT publish the unlearned drift cutoff or haircut!
        rc_sh0, d_sh0 = _cli(self.save, "show", "prospectus", "--to", "farid-mensah")
        self.assertEqual(rc_sh0, 0, d_sh0)
        self.assertEqual(d_sh0["data"]["reactions"], [], d_sh0)

        # Now actually ask Farid about the orbital drift chart to learn `kestrel4-drift-date`, then show it to Farid!
        rc_o, d_o = _cli(self.save, "talk", "farid-mensah", "--topic", "orbital drift chart")
        self.assertEqual(rc_o, 0, d_o)

        rc_sh, d_sh = _cli(self.save, "show", "twelve years defence envelope", "--to", "farid-mensah")
        self.assertEqual(rc_sh, 0, d_sh)
        self.assertTrue(any(r["kind"] == "exchange_prospectus_amendment_filed" for r in d_sh["data"]["reactions"]), d_sh)

        # Wait 6h30m -> Exchange prospectus amended & asking price cut to 1,750 scrip!
        self.assertEqual(_cli(self.save, "wait", "390m", "--through")[0], 0)
        rc_sc, d_sc = _cli(self.save, "scene")
        ce_recs = d_sc["data"].get("public_records") or []
        self.assertTrue(any(r["record"] == "exchange_prospectus" and "1,750" in r["text"] for r in ce_recs), ce_recs)

        self.assertEqual(_cli(self.save, "rebuild")[0], 0)
        self.assertTrue(_cli(self.save, "check", storyteller=True)[1]["data"]["ok"])

    def test_altered_death_record_moves_civic_registry_docket_and_estate_hold(self) -> None:
        """Showing clinic scan-witness evidence to Mirembe moves the Civic Registry public docket and posts estate hold."""
        self._new(seed=61, sealed=False)
        # Wait to 08:30 so Sunniva (clinic) and Mirembe (civic-registry) are both on duty
        self.assertEqual(_cli(self.save, "wait", "100m", "--through")[0], 0)
        self.assertEqual(_cli(self.save, "move", "docks-concourse")[0], 0)
        self.assertEqual(_cli(self.save, "move", "inner-rings-commons")[0], 0)
        self.assertEqual(_cli(self.save, "move", "middle-rings-plaza")[0], 0)
        self.assertEqual(_cli(self.save, "move", "clinic-spinning-ward")[0], 0)
        rc_s, d_s = _cli(self.save, "talk", "sunniva-achebe", "--topic", "intake scan emeka")
        self.assertEqual(rc_s, 0, d_s)
        rc_aw, d_aw = _cli(self.save, "act", "intake")
        if rc_aw == 0:
            self.assertEqual(_cli(self.save, "confirm", d_aw["data"]["proposal_id"], "--by-player", "Yes")[0], 0)
        self.assertEqual(_cli(self.save, "move", "middle-rings-plaza")[0], 0)
        self.assertEqual(_cli(self.save, "move", "civic-registry")[0], 0)
        rc_sm, d_sm = _cli(self.save, "show", "intake scan", "--to", "mirembe-castellanos")
        self.assertEqual(rc_sm, 0, d_sm)
        self.assertTrue(any(r["kind"] == "registry_review_logged" for r in d_sm["data"]["reactions"]), d_sm)

        # Wait 40m -> Civic Registry public docket posts clinic intake estate review hold (never leaking unshown timestamp note)!
        self.assertEqual(_cli(self.save, "wait", "40m", "--through")[0], 0)
        rc_cr, d_cr = _cli(self.save, "scene")
        cr_recs = d_cr["data"].get("public_records") or []
        self.assertTrue(any(r["record"] == "registry_docket" and "clinic intake" in r["text"].lower() for r in cr_recs), cr_recs)
        self.assertFalse(any("timestamp" in r["text"].lower() for r in cr_recs), cr_recs)

        self.assertEqual(_cli(self.save, "rebuild")[0], 0)
        self.assertTrue(_cli(self.save, "check", storyteller=True)[1]["data"]["ok"])

    def test_public_records_expand_person_tokens_without_leaking_unmet_ids(self) -> None:
        """Public record projections on look/scene must expand [[person:...]] tokens and never leak unmet IDs."""
        rc, d = _cli(
            self.save,
            "new",
            "--force",
            "--seed",
            "30013",
            "--player",
            "Kash",
            "--clock",
            "test",
            "--content",
            str(CONTENT_DIR),
            "--recast",
            "--sealed",
        )
        self.assertEqual(rc, 0, d)
        self.assertEqual(_cli(self.save, "wait", "14m", "--through")[0], 0)
        self.assertEqual(_cli(self.save, "move", "hiring-hall")[0], 0)
        self.assertEqual(
            _cli(
                self.save,
                "talk",
                "person-11",
                "--topic",
                "prospectus drift orbital orbit chart check days patrol filing shows reach dock selling",
            )[0],
            0,
        )
        self.assertEqual(
            _cli(
                self.save,
                "talk",
                "chidi-okonkwo",
                "--topic",
                "file drift cutoff silent rig notice bunks quick default stake uptime without its reporting days inquiries",
            )[0],
            0,
        )
        self.assertEqual(_cli(self.save, "wait", "404m", "--through")[0], 0)
        rc_l, d_l = _cli(self.save, "look")
        self.assertEqual(rc_l, 0, d_l)
        pub_recs = d_l["data"].get("public_records") or []
        self.assertTrue(pub_recs, d_l["data"])
        blob = json.dumps(d_l["data"])
        self.assertNotIn("[[person:", blob)
        self.assertNotIn("ravi-deshmukh", blob)


if __name__ == "__main__":
    unittest.main()
