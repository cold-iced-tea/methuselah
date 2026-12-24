"""Unit tests for Sixth Review Findings 1 & 6: cast-bound dialogue, claims, opening, place tags, and validator isolation."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import unittest

from methuselah.engine import Engine
from tests.scratch import cleanup_scratch, make_test_scratch
from tools.validate_content import validate_content

REPO_ROOT = Path(__file__).resolve().parents[2]
REAL_CONTENT = REPO_ROOT / "content"


class RecastCoherenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = make_test_scratch(self.id(), "unit-recast-coherence")

    def tearDown(self) -> None:
        cleanup_scratch(self.scratch)

    def test_place_role_requirements_enforced_across_recast_seeds(self) -> None:
        """Every place role across 40 recast seeds obeys its functional tags and grouped bindings."""
        places_meta = {
            p.stem: json.loads(p.read_text(encoding="utf-8"))
            for p in (REAL_CONTENT / "places").glob("*.json")
        }
        people_meta = {
            p.stem: json.loads(p.read_text(encoding="utf-8"))
            for p in (REAL_CONTENT / "people").glob("*.json")
        }
        ships_meta = {
            p.stem: json.loads(p.read_text(encoding="utf-8"))
            for p in (REAL_CONTENT / "ships").glob("*.json")
        }

        for seed in range(101, 141):
            db = self.scratch / f"place-seed-{seed}.db"
            with Engine(db) as eng:
                eng.new_campaign(seed=seed, content_dir=REAL_CONTENT, clock_mode="test", recast=True)
                sits = {
                    r["id"]: json.loads(r["bindings_json"])
                    for r in eng.conn.execute("SELECT id, bindings_json FROM situations").fetchall()
                }
                self.assertTrue(sits, f"seed {seed} cast zero situations")

                if "altered-death-record" in sits:
                    b = sits["altered-death-record"]
                    self.assertIn("clinic", places_meta[b["clinic"]["id"]].get("tags", []), f"seed {seed}: bad clinic {b['clinic']}")
                    self.assertIn("civic-office", places_meta[b["registry"]["id"]].get("tags", []), f"seed {seed}: bad registry {b['registry']}")
                    self.assertEqual(b["registry"]["id"], people_meta[b["registrar"]["id"]]["job"]["place"])
                    self.assertIn("public-square", places_meta[b["plaza"]["id"]].get("tags", []), f"seed {seed}: bad plaza {b['plaza']}")
                    self.assertIn("desk", places_meta[b["heir_desk"]["id"]].get("tags", []), f"seed {seed}: bad heir_desk {b['heir_desk']}")

                if "drifting-claim-sale" in sits:
                    b = sits["drifting-claim-sale"]
                    self.assertIn("desk", places_meta[b["exchange"]["id"]].get("tags", []))
                    self.assertEqual(b["exchange"]["id"], people_meta[b["broker"]["id"]]["job"]["place"])
                    self.assertIn("port-office", places_meta[b["port_office"]["id"]].get("tags", []))
                    self.assertIn("desk", places_meta[b["hiring_hall"]["id"]].get("tags", []))
                    self.assertIn("bunks", places_meta[b["bunks"]["id"]].get("tags", []))

                if "leaking-cargo-seal" in sits:
                    b = sits["leaking-cargo-seal"]
                    ship_id = b["ship"]["id"]
                    self.assertEqual(b["berth"]["id"], ships_meta[ship_id]["berth"])
                    self.assertEqual(b["yard"]["id"], ships_meta[ship_id]["yard"])
                    self.assertIn("berth", places_meta[b["berth"]["id"]].get("tags", []))
                    self.assertIn("yard", places_meta[b["yard"]["id"]].get("tags", []))
                    self.assertIn("bunks", places_meta[b["bunks"]["id"]].get("tags", []))
                    self.assertIn("port-office", places_meta[b["port_office"]["id"]].get("tags", []))

    def test_recast_skips_uncastable_situation_instead_of_absurd_place(self) -> None:
        """If no place satisfies a situation's role tags (e.g. no clinic), recast skips that situation cleanly."""
        mutated = self.scratch / "content_no_clinic"
        shutil.copytree(REAL_CONTENT, mutated)
        clinic_path = mutated / "places" / "clinic-spinning-ward.json"
        clinic = json.loads(clinic_path.read_text(encoding="utf-8"))
        clinic["tags"] = ["medical-closed"]
        clinic_path.write_text(json.dumps(clinic, indent=2), encoding="utf-8")

        db = self.scratch / "no-clinic.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=11, content_dir=mutated, clock_mode="test", recast=True)
            sits = {r["id"] for r in eng.conn.execute("SELECT id FROM situations").fetchall()}
            self.assertNotIn("altered-death-record", sits)
            self.assertIn("leaking-cargo-seal", sits)
            self.assertIn("drifting-claim-sale", sits)
            chk = eng.check(storyteller=True)
            self.assertTrue(chk["ok"], chk["errors"])
            eng.rebuild()
            chk2 = eng.check(storyteller=True)
            self.assertTrue(chk2["ok"], chk2["errors"])

    def test_recast_opening_adapts_ship_berth_and_applicant_presence(self) -> None:
        """Recast opening text matches the bound ship's pay/weeks and omits loader cue when recast applicant is absent."""
        # Seed 11: ship=iron-lantern (pay 950), applicant=ravi-deshmukh (not at wanjiru-counter at 06:50)
        db11 = self.scratch / "open11.db"
        with Engine(db11) as eng:
            res11 = eng.new_campaign(seed=11, content_dir=REAL_CONTENT, clock_mode="test", recast=True)
            opening11 = res11["opening"]
            self.assertIn("nine weeks for 950 on return", opening11)
            self.assertNotIn("1,400", opening11)
            self.assertNotIn("loader goes still", opening11)

        # Seed 33: ship=iron-lantern (pay 950), applicant=tunde-bhatt (present at wanjiru-counter at 06:50)
        db33 = self.scratch / "open33.db"
        with Engine(db33) as eng:
            res33 = eng.new_campaign(seed=33, content_dir=REAL_CONTENT, clock_mode="test", recast=True)
            opening33 = res33["opening"]
            self.assertIn("nine weeks for 950 on return", opening33)
            self.assertIn("At the last one, the loader goes still.", opening33)

    def test_recast_dialogue_and_claims_follow_cast_and_survive_rebuild(self) -> None:
        """Recast dialogue/claims belong only to cast roles, leak no default names, and rebuild deterministically."""
        db = self.scratch / "recast11.db"
        with Engine(db) as eng:
            eng.new_campaign(seed=11, content_dir=REAL_CONTENT, clock_mode="test", recast=True)
            sits = {
                r["id"]: json.loads(r["bindings_json"])
                for r in eng.conn.execute("SELECT id, bindings_json FROM situations").fetchall()
            }
            lcs = sits["leaking-cargo-seal"]
            adr = sits["altered-death-record"]
            self.assertEqual(lcs["ship"]["id"], "iron-lantern")
            self.assertEqual(lcs["creditor"]["id"], "chidi-okonkwo")
            self.assertEqual(adr["registrar"]["id"], "tomas-vermeer")
            self.assertEqual(adr["registry"]["id"], "port-office")

            # Uncast Wanjiru has no situation tab claims or Patient Margin / Iron Lantern plot topics
            w_topics = json.loads(
                eng.conn.execute("SELECT topics_json FROM people WHERE id = 'wanjiru-lindqvist'").fetchone()["topics_json"]
            )
            w_blob = json.dumps(w_topics)
            self.assertNotIn("640", w_blob)
            self.assertNotIn("Patient Margin", w_blob)
            self.assertNotIn("Iron Lantern", w_blob)

            # Cast Chidi holds the creditor role topics referencing Iron Lantern & North Berths
            c_topics = json.loads(
                eng.conn.execute("SELECT topics_json FROM people WHERE id = 'chidi-okonkwo'").fetchone()["topics_json"]
            )
            c_blob = json.dumps(c_topics)
            self.assertIn("iron lantern", c_blob.lower())
            self.assertIn("North Berths", c_blob)
            self.assertIn("950", c_blob)
            self.assertNotIn("Patient Margin", c_blob)
            self.assertNotIn("Berth 14", c_blob)

            # Uncast Mirembe holds no altered-death-record claims or plot topics
            m_topics = json.loads(
                eng.conn.execute("SELECT topics_json FROM people WHERE id = 'mirembe-castellanos'").fetchone()["topics_json"]
            )
            self.assertNotIn("3,800", json.dumps(m_topics))
            self.assertNotIn("Nwosu", json.dumps(m_topics))

            # Cast Tomas as registrar holds the altered-record topics rendered for Port Office
            t_topics = json.loads(
                eng.conn.execute("SELECT topics_json FROM people WHERE id = 'tomas-vermeer'").fetchone()["topics_json"]
            )
            # Only the appended situation role topics (after Tomas's baseline resident topics)
            tomas_base = len(json.loads((REAL_CONTENT / "people" / "tomas-vermeer.json").read_text(encoding="utf-8")).get("topics", []))
            t_role_blob = json.dumps(t_topics[tomas_base:])
            self.assertIn("port-office", t_role_blob)
            self.assertIn("Adaeze Rao", t_role_blob)
            self.assertNotIn("Civic Registry", t_role_blob)
            self.assertNotIn("civic-registry", t_role_blob)

            # Seed 55 recasts altered-death-record petitioner to emeka-sorensen: zero 'Nwosu' / 'Leocadia' anywhere in registrar topics!
            db55 = self.scratch / "recast55.db"
            with Engine(db55) as eng55:
                eng55.new_campaign(seed=55, content_dir=REAL_CONTENT, clock_mode="test", recast=True)
                adr55 = json.loads(
                    eng55.conn.execute("SELECT bindings_json FROM situations WHERE id = 'altered-death-record'").fetchone()["bindings_json"]
                )
                self.assertEqual(adr55["petitioner"]["id"], "emeka-sorensen")
                reg55 = adr55["registrar"]["id"]
                reg55_blob = eng55.conn.execute("SELECT topics_json FROM people WHERE id = ?", (reg55,)).fetchone()["topics_json"]
                self.assertIn("Emeka Sorensen", reg55_blob)
                self.assertNotIn("Nwosu", reg55_blob)
                self.assertNotIn("Leocadia", reg55_blob)

            # Rebuild preserves identical topics_json and passes all integrity checks
            before_topics = {
                r["id"]: r["topics_json"]
                for r in eng.conn.execute("SELECT id, topics_json FROM people ORDER BY id").fetchall()
            }
            eng.rebuild()
            after_topics = {
                r["id"]: r["topics_json"]
                for r in eng.conn.execute("SELECT id, topics_json FROM people ORDER BY id").fetchall()
            }
            self.assertEqual(before_topics, after_topics)
            chk = eng.check(storyteller=True)
            self.assertTrue(chk["ok"], chk["errors"])

    def test_validator_rejects_situation_only_fact_person_and_place_in_resident_lines(self) -> None:
        """tools/validate_content.py rejects resident lines mentioning a situation-only fact, person, object, or place."""
        # Baseline clean content passes
        errs_clean, _ = validate_content(REAL_CONTENT)
        self.assertEqual(errs_clean, [], errs_clean)

        cases = [
            (
                "fact_leak",
                "wanjiru-lindqvist",
                {"ask": ["rumor"], "says": "Heard about pm-seal-leaking-vacuum down the dock.", "when": [{"type": "always"}], "reveals": None},
                "situation-only fact",
            ),
            (
                "object_leak",
                "jorgen-maki",
                {"ask": ["rumor"], "says": "People keep whispering about Kestrel-4 up at the exchange.", "when": [{"type": "always"}], "reveals": None},
                "situation-only object",
            ),
            (
                "person_leak",
                "wanjiru-lindqvist",
                {"ask": ["rumor"], "says": "Dov Amadi stopped coming by after his last run.", "when": [{"type": "always"}], "reveals": None},
                "situation-only person",
            ),
            (
                "place_leak",
                "jorgen-maki",
                {"ask": ["rumor"], "says": "Somebody left a crate out at Berth 14.", "when": [{"type": "always"}], "reveals": None},
                "situation-only place",
            ),
        ]

        for name, pid, bad_topic, expected_substr in cases:
            mutated = self.scratch / f"val_{name}"
            shutil.copytree(REAL_CONTENT, mutated)
            ppath = mutated / "people" / f"{pid}.json"
            pdata = json.loads(ppath.read_text(encoding="utf-8"))
            pdata["topics"].append(bad_topic)
            ppath.write_text(json.dumps(pdata, indent=2), encoding="utf-8")
            errs, _ = validate_content(mutated)
            self.assertTrue(
                any(expected_substr in e for e in errs),
                f"Case {name}: expected validator error containing {expected_substr!r}, got: {errs}",
            )


if __name__ == "__main__":
    unittest.main()
