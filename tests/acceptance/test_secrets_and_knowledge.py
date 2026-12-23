"""Acceptance tests: secret isolation, identical refusals, Teo/Dov chain, and epistemic sourcing."""

from __future__ import annotations

import json
import unittest

from tests.acceptance.harness import HIDDEN_CANARIES, HIDDEN_FACT_IDS, MethuselahTestCase


class TestSecretsAndKnowledge(MethuselahTestCase):
    """Covers Test #5 (zero secret leaks) and post-review Knowledge contract."""

    def test_no_secret_leaks_across_all_player_commands_json_and_text(self) -> None:
        save = self.new_game(seed=42)

        # Sweep every player-facing command in BOTH --json and plain-text modes.
        probes: list[tuple[str, ...]] = [
            ("look",),
            ("people",),
            ("brief",),
            ("ledger",),
            ("check",),
            ("history",),
            ("history", "--search", "CANARY-SEAL-LEAK-771"),
            ("history", "--search", "kPa"),
            ("history", "--about", "seal-leak-hidden"),
            ("history", "--about", "patient-margin"),
            ("contract", "show"),
            ("job", "list"),
            ("promise", "list"),
            ("talk", "wanjiru-lindqvist", "--topic", "door seal leak silence"),
            ("talk", "tunde-bhatt", "--topic", "door seal leak berth"),
            # Refusals and error probes must also never echo hidden statements!
            ("why", "seal-leak-hidden"),
            ("why", "inspection-predates-voyage"),
            ("why", "dov-silence-clause"),
            ("tell", "wanjiru-lindqvist", "--fact", "seal-leak-hidden"),
            ("tell", "wanjiru-lindqvist", "--fact", "dov-silence-clause"),
            ("move", "nonexistent-place"),
            ("pay", "wanjiru-lindqvist", "999999", "--for", "seal-leak-hidden"),
        ]

        for json_mode in (True, False):
            for args in probes:
                res = self.cli(save, *args, json_mode=json_mode)
                self.assertIn(res.returncode, (0, 2), f"Unexpected fault on {args}: {res}")
                self.assert_no_hidden_leaks(res, context=f"json={json_mode} args={args}")

        # Move to Berth 14 and interrogate Ines and Oyelaran (both have willing_when: never).
        self.assert_ok(self.cli(save, "move", "berth-14"))
        for npc in ("ines-barrow", "oyelaran"):
            for json_mode in (True, False):
                res = self.cli(save, "talk", npc, "--topic", "door seal inspection silence leak", json_mode=json_mode)
                self.assertEqual(res.returncode, 0, res)
                self.assert_no_hidden_leaks(res, context=f"talk {npc} json={json_mode}")

    def test_brief_default_is_public_only_and_storyteller_flag_unlocks_hidden(self) -> None:
        save = self.new_game(seed=42)

        pub_res = self.cli(save, "brief", storyteller=False)
        pub_data = self.assert_ok(pub_res, context="default brief")
        self.assert_no_hidden_leaks(pub_res, context="default brief")
        self.assertNotIn("storyteller_only", pub_data, "Default brief must omit storyteller_only")

        st_res = self.cli(save, "brief", storyteller=True)
        st_data = self.assert_ok(st_res, context="storyteller brief")
        self.assertIn("public", st_data)
        self.assertIn("storyteller_only", st_data)
        st_blob = json.dumps(st_data["storyteller_only"])
        self.assertIn("seal-leak-hidden", st_blob)

    def test_identical_refusals_for_hidden_and_unknown_ids(self) -> None:
        save = self.new_game(seed=42)

        bogus_id = "nonexistent-fact-xyz-000"
        for hidden_id in HIDDEN_FACT_IDS:
            # why: JSON mode
            r_hidden = self.cli(save, "why", hidden_id, json_mode=True)
            r_bogus = self.cli(save, "why", bogus_id, json_mode=True)
            reason_hidden = self.assert_refused(r_hidden, context=f"why {hidden_id}")
            reason_bogus = self.assert_refused(r_bogus, context=f"why {bogus_id}")
            self.assertEqual(
                reason_hidden,
                reason_bogus,
                f"why refusal differs between hidden ({hidden_id}) and unknown ({bogus_id})",
            )
            self.assert_no_hidden_leaks(r_hidden, context=f"why refusal {hidden_id}")

            # why: plain-text mode
            rt_hidden = self.cli(save, "why", hidden_id, json_mode=False)
            rt_bogus = self.cli(save, "why", bogus_id, json_mode=False)
            self.assertEqual(rt_hidden.returncode, 2)
            self.assertEqual(rt_bogus.returncode, 2)
            self.assertEqual(rt_hidden.stdout, rt_bogus.stdout)

            # tell: JSON mode
            t_hidden = self.cli(save, "tell", "wanjiru-lindqvist", "--fact", hidden_id, json_mode=True)
            t_bogus = self.cli(save, "tell", "wanjiru-lindqvist", "--fact", bogus_id, json_mode=True)
            self.assertEqual(
                self.assert_refused(t_hidden, context=f"tell {hidden_id}"),
                self.assert_refused(t_bogus, context=f"tell {bogus_id}"),
                f"tell refusal differs between hidden ({hidden_id}) and unknown ({bogus_id})",
            )

            # history --about: must not distinguish hidden unlearned id from unknown id
            h_hidden = self.assert_ok(self.cli(save, "history", "--about", hidden_id))
            h_bogus = self.assert_ok(self.cli(save, "history", "--about", bogus_id))
            self.assertEqual(h_hidden, h_bogus)

    def test_teo_confirms_leak_without_exposing_dov(self) -> None:
        save = self.new_game(seed=42)

        # 1) Player visits Dov at Old Company Decks and learns the leak privately (player JSON returns an opaque note ref).
        self.assert_ok(self.cli(save, "move", "old-company-decks"))
        dov_talk = self.assert_ok(self.cli(save, "talk", "dov-amadi", "--topic", "door seal readings"))
        self.assertNotIn("seal-leak-hidden", json.dumps(dov_talk))
        dov_notes = dov_talk.get("notes") or dov_talk.get("shared") or []
        leak_note = next((n["note"] for n in dov_notes if "kpa" in n.get("statement", "").lower() or "leak" in n.get("statement", "").lower()), None)
        self.assertIsNotNone(leak_note, f"Expected an opaque note ref for the seal leak: {dov_talk}")
        self.assertTrue(str(leak_note).startswith("note-"), f"Expected opaque note-N ref: {leak_note}")

        # Wait until after 10:00 so Teo is at Berth 14, then go to Berth 14.
        self.assert_ok(self.cli(save, "move", "docks-counter"))
        self.assert_ok(self.cli(save, "wait", "4h"))
        self.assert_ok(self.cli(save, "move", "berth-14"))

        # 2) Teo independently confirms the leak from his own pressure-gauge watch (same stable note ref).
        teo_talk = self.assert_ok(self.cli(save, "talk", "teo", "--topic", "readings gauge confirm"))
        self.assertNotIn("seal-leak-hidden", json.dumps(teo_talk))
        teo_notes = teo_talk.get("notes") or teo_talk.get("shared") or []
        self.assertIn(leak_note, [n.get("note") for n in teo_notes])

        # 3) Player tells Captain Oyelaran about the leak using the opaque note ref (confirmed via proposal).
        self.execute_authoritative(save, "tell", "oyelaran", "--fact", str(leak_note))

        # Player-safe `why` (accepting the opaque note ref) and public `brief` must point to Teo and NEVER expose Dov!
        why_res = self.cli(save, "why", str(leak_note))
        why_data = self.assert_ok(why_res, context="why after Teo confirms")
        why_text = json.dumps(why_data).lower()
        self.assertIn("teo", why_text)
        self.assertNotIn("dov", why_text, f"Dov leaked in player why chain: {why_data}")

        brief_res = self.cli(save, "brief")
        brief_data = self.assert_ok(brief_res, context="brief after Teo confirms")
        # Check known_facts entry for seal-leak-hidden specifically does not cite dov
        for kf in brief_data.get("public", {}).get("known_facts", []):
            if kf.get("fact") == "seal-leak-hidden":
                self.assertNotIn("dov", json.dumps(kf).lower(), f"Dov exposed in public brief: {kf}")

        # Oyelaran's own claim (inspected as storyteller) must NOT cite Dov!
        st_why = self.assert_ok(self.cli(save, "why", "seal-leak-hidden", storyteller=True))
        oyelaran_claims = st_why.get("claims_by_person", {}).get("oyelaran", [])
        self.assertTrue(oyelaran_claims, "Expected Oyelaran to hold seal-leak-hidden claims")
        for claim in oyelaran_claims:
            self.assertNotIn("dov", str(claim.get("source", "")).lower())

    def test_no_person_knows_without_source_and_epistemic_isolation(self) -> None:
        save = self.new_game(seed=42)

        # Learn a public fact from Wanjiru and tell Tunde.
        self.assert_ok(self.cli(save, "talk", "wanjiru-lindqvist", "--topic", "tab"))
        self.execute_authoritative(save, "tell", "tunde-bhatt", "--fact", "margin-crew-tab")

        # Audit all knowledge via storyteller people + check.
        chk = self.assert_ok(self.cli(save, "check"))
        self.assertIs(chk.get("ok"), True, f"Integrity check failed: {chk}")

        st_brief = self.assert_ok(self.cli(save, "brief", storyteller=True))
        all_knowledge = st_brief.get("storyteller_only", {}).get("all_knowledge", {})
        self.assertTrue(all_knowledge, "Expected storyteller brief to include knowledge table")
        for person_id, claims in all_knowledge.items():
            for claim in claims:
                self.assertTrue(
                    isinstance(claim.get("source"), str) and claim["source"].strip(),
                    f"Knowledge claim missing source for {person_id}: {claim}",
                )
                self.assertIsNotNone(claim.get("time"), f"Knowledge claim missing time for {person_id}: {claim}")

        # Sunniva at rings-clinic must NOT know margin-crew-tab or any hidden seal facts!
        sunniva_facts = {c["fact"] for c in all_knowledge.get("sunniva-achebe", [])}
        self.assertNotIn("margin-crew-tab", sunniva_facts)
        for hidden_id in HIDDEN_FACT_IDS:
            self.assertNotIn(hidden_id, sunniva_facts)

        # Refusing to tell an unlearned fact must NOT transfer knowledge to target.
        self.assert_refused(self.cli(save, "tell", "tunde-bhatt", "--fact", "seal-leak-hidden"))
        st_brief_after = self.assert_ok(self.cli(save, "brief", storyteller=True))
        tunde_facts = {c["fact"] for c in st_brief_after["storyteller_only"]["all_knowledge"].get("tunde-bhatt", [])}
        self.assertNotIn("seal-leak-hidden", tunde_facts)


if __name__ == "__main__":
    unittest.main()
