"""Regression tests for Findings #6, #7, #8, and #9 (knowledge leaks, lead leaks, claim provenance, beliefs)."""

from __future__ import annotations

import json
import unittest

from methuselah.clock import DEFAULT_START_TIME
from methuselah.content_loader import ContentValidationError, load_content_bundle
from methuselah.knowledge import (
    KnowledgeError,
    person_claims,
    player_visible_fact_lookup,
    verify_knowledge,
)
from methuselah.operations import RefusalError, grant_claim, process_person_death
from methuselah.situations import is_lead_pointed
from tests.regression.helpers import (
    CONTENT_DIR,
    RegressionTestCase,
    bootstrap_from_content,
    open_engine_db,
)


class TestKnowledgeAndLeadsRegressions(RegressionTestCase):
    """Findings #6, #7, #8, and #9 from docs/reviews/2026-12-23-engine-foundation.md."""

    def test_finding_06_player_lookup_must_not_expose_dov_or_global_truth_changes(self) -> None:
        """Finding #6 (HIGH): Player-safe lookup must return only player's belief/source, not Dov or global truth."""
        conn, log = open_engine_db(":memory:")
        try:
            bootstrap_from_content(conn, log, content_dir=CONTENT_DIR, seed=42, instantiate_situations=True)
            t0 = DEFAULT_START_TIME

            # Kash learns the vacuum leak ONLY from Teo (never talked to Dov).
            grant_claim(
                conn,
                log,
                sim_time=t0,
                person_id="kash",
                fact_id="pm-seal-leaking-vacuum",
                source_type="told_by:teo",
                belief=True,
            )

            # Later, ground truth changes (e.g. seal repaired -> fact marked false with hidden details),
            # while Kash has NOT learned of the change yet!
            log.append(
                sim_time=t0,
                event_type="fact_updated",
                actor_id="system",
                visibility="system",
                payload={
                    "fact_id": "pm-seal-leaking-vacuum",
                    "is_true": False,
                    "details": {"secret_repaired_note": "CANARY-GLOBAL-DETAIL"},
                },
            )

            lookup = player_visible_fact_lookup(conn, "kash", "pm-seal-leaking-vacuum")
            self.assertIsNotNone(lookup)
            lookup_blob = json.dumps(lookup, sort_keys=True)

            # Must NOT leak Dov (from global facts.about_json)!
            self.assertNotIn(
                "dov-amadi",
                lookup_blob,
                f"player_visible_fact_lookup exposed dov-amadi even though Kash only learned from Teo: {lookup}",
            )
            # Must NOT leak unlearned global details or later global truth flip!
            self.assertNotIn(
                "CANARY-GLOBAL-DETAIL",
                lookup_blob,
                f"player_visible_fact_lookup exposed global fact details: {lookup}",
            )
            self.assertNotIn(
                "is_true",
                lookup,
                f"player_visible_fact_lookup exposed global is_true instead of player's own belief: {lookup}",
            )
        finally:
            conn.close()

    def test_finding_07_leads_must_not_leak_between_characters(self) -> None:
        """Finding #7 (HIGH): Leads pointed to Kash must NOT leak to his heir or another character."""
        conn, log = open_engine_db(":memory:")
        try:
            bootstrap_from_content(conn, log, content_dir=CONTENT_DIR, seed=42, instantiate_situations=True)
            t0 = DEFAULT_START_TIME

            # Kash names Sunniva Achebe as heir.
            log.append(
                sim_time=t0,
                event_type="heir_named",
                actor_id="kash",
                visibility="public",
                payload={"person_id": "kash", "heir_id": "sunniva-achebe"},
            )

            sit_row = conn.execute(
                "SELECT bindings_json, template_json FROM situations WHERE id = 'leaking-cargo-seal'"
            ).fetchone()
            bindings = json.loads(sit_row["bindings_json"])
            template = json.loads(sit_row["template_json"])
            filing_action = next(a for a in template["actions"] if a["id"] == "check-public-filing")

            # Point Kash specifically to the public-filing lead.
            log.append(
                sim_time=t0,
                event_type="lead_pointed",
                actor_id="kash",
                visibility="private",
                payload={"lead_key": "check-public-filing", "observer_id": "kash"},
            )

            self.assertTrue(
                is_lead_pointed(
                    conn,
                    action=filing_action,
                    bindings=bindings,
                    player_id="kash",
                    place_id="port-office",
                )
            )

            # Kash dies and control switches to heir Sunniva Achebe (who was NEVER pointed to this lead).
            process_person_death(conn, log, sim_time=t0, person_id="kash", cause="accident")

            self.assertFalse(
                is_lead_pointed(
                    conn,
                    action=filing_action,
                    bindings=bindings,
                    player_id="sunniva-achebe",
                    place_id="port-office",
                ),
                "Lead pointed to deceased Kash leaked to heir Sunniva Achebe!",
            )
        finally:
            conn.close()

    def test_finding_08_claims_cannot_come_from_nonexistent_or_ignorant_speakers(self) -> None:
        """Finding #8 (HIGH): told_by claims must require an existing speaker who knows the fact."""
        conn, log = open_engine_db(":memory:")
        try:
            bootstrap_from_content(conn, log, content_dir=CONTENT_DIR, seed=42, instantiate_situations=False)
            t0 = DEFAULT_START_TIME

            # 1) Claim citing a speaker who does not exist MUST be rejected!
            with self.assertRaises((RefusalError, KnowledgeError, ValueError)):
                grant_claim(
                    conn,
                    log,
                    sim_time=t0,
                    person_id="kash",
                    fact_id="pm-seal-leaking-vacuum",
                    source_type="told_by:ghost-speaker-999",
                    belief=True,
                )

            # 2) Claim citing a real speaker (Sunniva) who does NOT know pm-seal-leaking-vacuum MUST be rejected!
            with self.assertRaises((RefusalError, KnowledgeError, ValueError)):
                grant_claim(
                    conn,
                    log,
                    sim_time=t0,
                    person_id="kash",
                    fact_id="pm-seal-leaking-vacuum",
                    source_type="told_by:sunniva-achebe",
                    belief=True,
                )
        finally:
            conn.close()

        # 3) Content loader must also reject told_by:<nonexistent> in content/people/*.json!
        cdir = self._scratch / "bad-source-content"
        (cdir / "places").mkdir(parents=True)
        (cdir / "people").mkdir(parents=True)
        (cdir / "facts").mkdir(parents=True)
        (cdir / "places" / "dock.json").write_text(
            json.dumps({"id": "dock", "name": "Dock", "description": "Dock", "exits": []}),
            encoding="utf-8",
        )
        (cdir / "facts" / "rumor.json").write_text(
            json.dumps({"id": "rumor", "statement": "A rumor", "truth": True, "hidden": False, "about": []}),
            encoding="utf-8",
        )
        (cdir / "people" / "alice.json").write_text(
            json.dumps(
                {
                    "id": "alice",
                    "name": "Alice",
                    "age": 30,
                    "home": "dock",
                    "knows": [{"fact": "rumor", "source": "told_by:nobody-exists"}],
                }
            ),
            encoding="utf-8",
        )
        with self.assertRaises(ContentValidationError):
            load_content_bundle(cdir)

    def test_finding_08_verify_knowledge_flags_nonexistent_told_by_speaker(self) -> None:
        """Finding #8 (HIGH): verify_knowledge must flag a told_by claim whose speaker does not exist."""
        conn, log = open_engine_db(":memory:")
        try:
            bootstrap_from_content(conn, log, content_dir=CONTENT_DIR, seed=42, instantiate_situations=False)
            t0 = DEFAULT_START_TIME
            # Even if inserted at the event level, verify_knowledge must catch a missing told_by speaker.
            try:
                log.append(
                    sim_time=t0,
                    event_type="knowledge_claimed",
                    actor_id="kash",
                    visibility="private",
                    payload={
                        "person_id": "kash",
                        "fact_id": "pm-seal-leaking-vacuum",
                        "belief": True,
                        "source_type": "told_by:ghost-npc",
                    },
                )
            except (RefusalError, KnowledgeError, ValueError):
                # Rejecting at projection time is also a completely valid fix!
                return
            errors = verify_knowledge(conn)
            self.assertTrue(
                errors,
                "verify_knowledge returned [] despite a told_by claim referencing nonexistent 'ghost-npc'!",
            )
        finally:
            conn.close()

    def test_finding_09a_second_distinct_source_must_not_be_dropped(self) -> None:
        """Finding #9 (MEDIUM): Learning the same fact from a second distinct source must keep both claims."""
        conn, log = open_engine_db(":memory:")
        try:
            bootstrap_from_content(conn, log, content_dir=CONTENT_DIR, seed=42, instantiate_situations=False)
            t0 = DEFAULT_START_TIME

            grant_claim(
                conn,
                log,
                sim_time=t0,
                person_id="kash",
                fact_id="pm-inspection-pressurized",
                source_type="document:port-office:filing-alpha",
                belief=True,
            )
            grant_claim(
                conn,
                log,
                sim_time=t0,
                person_id="kash",
                fact_id="pm-inspection-pressurized",
                source_type="document:repair-yard:docket-beta",
                belief=True,
            )
            claims = person_claims(conn, "kash", "pm-inspection-pressurized")
            self.assertEqual(
                len(claims),
                2,
                f"Second distinct document source was silently dropped! Got {claims}",
            )
        finally:
            conn.close()

    def test_finding_09b_false_facts_must_not_be_believed_true_by_default(self) -> None:
        """Finding #9 (MEDIUM): Granting a claim on a false fact with default belief=None must not default to True."""
        conn, log = open_engine_db(":memory:")
        try:
            bootstrap_from_content(conn, log, content_dir=CONTENT_DIR, seed=42, instantiate_situations=False)
            t0 = DEFAULT_START_TIME

            log.append(
                sim_time=t0,
                event_type="fact_recorded",
                actor_id="system",
                visibility="system",
                payload={
                    "fact_id": "false-test-fact",
                    "summary": "The seal was replaced last month.",
                    "is_true": False,
                    "hidden": False,
                    "about": [],
                },
            )
            grant_claim(
                conn,
                log,
                sim_time=t0,
                person_id="kash",
                fact_id="false-test-fact",
                source_type="witnessed:berth-14",
                belief=None,
            )
            false_claims = person_claims(conn, "kash", "false-test-fact")
            self.assertEqual(len(false_claims), 1)
            self.assertIs(
                false_claims[0]["belief_bool"],
                False,
                f"False fact with default belief=None was marked believed True: {false_claims[0]}",
            )
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
