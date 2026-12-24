"""Acceptance tests: situation reachability, act gating, attempt guardrails, and first-hour plain-name play."""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any

from tests.acceptance.harness import (
    HIDDEN_CANARIES,
    REPO_ROOT,
    MethuselahTestCase,
    extract_balances,
    find_proposal_id,
)

REPO_CONTENT_DIR = REPO_ROOT / "content"


def _collect_condition_atoms(conds: list[dict[str, Any]]) -> list[dict[str, Any]]:
    atoms: list[dict[str, Any]] = []
    for cond in conds:
        ctype = cond.get("type")
        if ctype == "not" and isinstance(cond.get("cond"), dict):
            atoms.extend(_collect_condition_atoms([cond["cond"]]))
        elif ctype == "any" and isinstance(cond.get("conds"), list):
            atoms.extend(_collect_condition_atoms(cond["conds"]))
        else:
            atoms.append(cond)
    return atoms


def _situation_static_reachability_gaps(sit: dict[str, Any]) -> list[str]:
    """Check whether every resolution in a situation JSON can be triggered by player commands."""
    gaps: list[str] = []
    initial_vals = {
        (v.get("subject"), v.get("key")): v.get("value")
        for v in sit.get("initial_values", [])
    }
    action_set_vals: set[tuple[Any, Any, Any]] = set()
    action_unhide_facts: set[str] = set()
    action_contracts: set[tuple[Any, Any]] = set()

    for act in sit.get("actions", []):
        for eff in act.get("effects", []):
            etype = eff.get("type")
            if etype == "set_value":
                action_set_vals.add((eff.get("subject"), eff.get("key"), eff.get("value")))
            elif etype == "add_value":
                action_set_vals.add((eff.get("subject"), eff.get("key"), "__DELTA__"))
            elif etype == "set_fact" and eff.get("hidden") is False:
                action_unhide_facts.add(str(eff.get("fact")))
            elif etype == "contract_set":
                action_contracts.add((eff.get("contract"), eff.get("status")))

    for res in sit.get("resolutions", []):
        rid = res.get("id", "<unnamed>")
        atoms = _collect_condition_atoms(res.get("if", []))
        for atom in atoms:
            atype = atom.get("type")
            if atype == "value_compare":
                subj, key, op, val = atom.get("subject"), atom.get("key"), atom.get("op"), atom.get("value")
                init = initial_vals.get((subj, key))
                # If initial value does not already satisfy the condition, an action must be able to set it!
                already_met = (op == "==" and init == val) or (op == "!=" and init != val)
                if not already_met:
                    can_set = (subj, key, val) in action_set_vals or (subj, key, "__DELTA__") in action_set_vals
                    if not can_set:
                        gaps.append(
                            f"{sit['id']}:{rid} requires {subj}.{key} {op} {val!r} "
                            f"(initial={init!r}), but no player action in 'actions' sets it"
                        )
            elif atype == "fact_visible" and atom.get("hidden") is False:
                # Making a hidden fact publicly visible (hidden=false) requires an action or public disclosure
                fact_ref = str(atom.get("fact"))
                if not sit.get("actions") and fact_ref not in action_unhide_facts:
                    gaps.append(
                        f"{sit['id']}:{rid} requires public fact {fact_ref}, but situation defines no player actions"
                    )
    return gaps


class TestActionsAttemptsAndFirstHour(MethuselahTestCase):
    """Covers Second Additions: act gating, resolution reachability, attempt guardrails, and first-hour play."""

    def test_act_hides_actions_depending_on_unlearned_facts_and_matches_unknown_refusal(self) -> None:
        save = self.new_game(seed=42)

        # At docks-counter, buy-noodles has no hidden prerequisites and is visible.
        counter_acts = self.assert_ok(self.cli(save, "act"))
        counter_ids = {a["id"] for a in counter_acts.get("actions", [])}
        self.assertIn("buy-noodles", counter_ids)
        self.assertNotIn("name-leak-source-to-captain", counter_ids)
        self.assertNotIn("file-port-vacuum-audit", counter_ids)

        # At berth-14 BEFORE learning hidden facts, name-leak-source-to-captain MUST NOT be listed.
        self.assert_ok(self.cli(save, "move", "berth-14"))
        berth_acts = self.assert_ok(self.cli(save, "act"))
        berth_ids = {a["id"] for a in berth_acts.get("actions", [])}
        self.assertNotIn("name-leak-source-to-captain", berth_ids)
        self.assert_no_hidden_leaks(self.cli(save, "act"), context="act at berth-14")

        # Trying to invoke a gated action before learning its facts MUST match unknown-action refusal!
        r_gated = self.cli(save, "act", "name-leak-source-to-captain")
        r_unknown = self.cli(save, "act", "nonexistent-action-999")
        self.assertEqual(
            self.assert_refused(r_gated, context="gated act before learning"),
            self.assert_refused(r_unknown, context="unknown act"),
        )

        # Wait until Port Office opens (08:00), move there, verify BOTH file-port-vacuum-audit (unlearned fact)
        # and inspect-public-filing (unpointed lead) are hidden from `act` listing!
        self.assert_ok(self.cli(save, "wait", "2h", "--through"))
        self.assert_ok(self.cli(save, "move", "port-office"))
        port_acts = self.assert_ok(self.cli(save, "act"))
        port_ids = {a["id"] for a in port_acts.get("actions", [])}
        self.assertNotIn("inspect-public-filing", port_ids)
        self.assertNotIn("file-port-vacuum-audit", port_ids)

        # Now learn the hidden facts from Dov at Old Company Decks.
        self.assert_ok(self.cli(save, "move", "docks-counter"))
        self.assert_ok(self.cli(save, "move", "old-company-decks"))
        self.assert_ok(self.cli(save, "talk", "dov-amadi", "--topic", "door inspection silence"))

        # Return to Port Office -> file-port-vacuum-audit now appears!
        self.assert_ok(self.cli(save, "move", "docks-counter"))
        self.assert_ok(self.cli(save, "move", "port-office"))
        port_acts_after = self.assert_ok(self.cli(save, "act"))
        self.assertIn("file-port-vacuum-audit", {a["id"] for a in port_acts_after.get("actions", [])})

        # Return to Berth 14 -> name-leak-source-to-captain now appears!
        self.assert_ok(self.cli(save, "move", "berth-14"))
        berth_acts_after = self.assert_ok(self.cli(save, "act"))
        self.assertIn("name-leak-source-to-captain", {a["id"] for a in berth_acts_after.get("actions", [])})

    def test_offering_200_loan_share_charges_exactly_200_once(self) -> None:
        """Third additions: cost.money checks affordability only; money_transfer moves the 200 once (never 400)."""
        save = self.new_game(seed=42)
        # Player starts with 212 scrip; learn the leak so offer-seal-loan action is unlocked.
        self.assert_ok(self.cli(save, "move", "old-company-decks"))
        self.assert_ok(self.cli(save, "talk", "dov-amadi", "--topic", "door seal"))
        self.assert_ok(self.cli(save, "move", "docks-counter"))

        b_before = extract_balances(self.assert_ledger_balanced(save, "before-loan-action"))
        self.assertEqual(b_before["kash"], 212)
        self.assertEqual(b_before["wanjiru-lindqvist"], 1700)

        # `offer-seal-loan` has BOTH cost.money=200 AND money_transfer=200.
        # Must succeed on 212 scrip and deduct EXACTLY 200 once!
        self.execute_authoritative(save, "act", "offer-seal-loan")
        b_after = extract_balances(self.assert_ledger_balanced(save, "after-loan-action"))
        self.assertEqual(b_after["kash"], 12, f"Expected exactly 200 deducted once (212 -> 12): {b_after}")
        self.assertEqual(b_after["wanjiru-lindqvist"], 0)
        self.assertEqual(b_after["hold:margin-seal-loan"], 1900)
        self.assertIs(self.assert_ok(self.cli(save, "check"))["ok"], True)

    def test_act_hides_unpointed_lead_until_pointed_but_accepts_plain_word_ask(self) -> None:
        """Third additions: lead hidden from `act` before anything points to it, yet plain-word ask works."""
        # Case A: Go straight to Port Office with zero conversations/traces pointing to the inspection docket.
        save_a = self.new_game(seed=42, save_name="lead-unpointed.db")
        self.assert_ok(self.cli(save_a, "wait", "2h", "--through"))
        self.assert_ok(self.cli(save_a, "move", "Ceres Port Office"))

        listed_a = {a["id"] for a in self.assert_ok(self.cli(save_a, "act")).get("actions", [])}
        self.assertNotIn("inspect-public-filing", listed_a, "Unpointed lead must not appear in `act` listing")

        # Asking in plain words STILL works even though it was not listed!
        self.execute_authoritative(save_a, "act", "read the inspection docket on file")
        self.assert_ok(self.cli(save_a, "why", "inspection-on-file"))

        # Case B: Talk to Wanjiru first (points to the Patient Margin lead), then visit Port Office -> now listed!
        save_b = self.new_game(seed=42, save_name="lead-pointed.db")
        self.assert_ok(self.cli(save_b, "talk", "Wanjiru Lindqvist", "--topic", "work margin"))
        self.assert_ok(self.cli(save_b, "wait", "2h", "--through"))
        self.assert_ok(self.cli(save_b, "move", "Ceres Port Office"))

        listed_b = {a["id"] for a in self.assert_ok(self.cli(save_b, "act")).get("actions", [])}
        self.assertIn("inspect-public-filing", listed_b, "Pointed lead should appear in `act` listing")

    def test_every_fixture_situation_resolution_is_reachable_through_player_commands(self) -> None:
        # Resolution 1: repair-loan-source-protected (loan signed, Dov NOT named)
        save_1 = self.new_game(seed=42, save_name="res-protected.db")
        self.execute_authoritative(save_1, "contract", "offer", "margin-seal-loan")
        self.assert_ok(self.cli(save_1, "move", "berth-14"))
        self.assert_ok(self.cli(save_1, "contract", "sign", "margin-seal-loan", "--by", "oyelaran"))
        st_1 = self.assert_ok(self.cli(save_1, "brief", storyteller=True))
        self.assertEqual(
            st_1["storyteller_only"]["situations"]["leaking-door-patient-margin"]["outcome"],
            "repair-loan-source-protected",
        )
        self.assertTrue(st_1["storyteller_only"]["ships"]["patient-margin"]["seal_repaired"])

        # Resolution 2: repair-loan-source-exposed (Dov named via `act`, loan signed)
        save_2 = self.new_game(seed=42, save_name="res-exposed.db")
        self.assert_ok(self.cli(save_2, "move", "old-company-decks"))
        self.assert_ok(self.cli(save_2, "talk", "dov-amadi", "--topic", "door silence"))
        self.assert_ok(self.cli(save_2, "move", "docks-counter"))
        self.execute_authoritative(save_2, "contract", "offer", "margin-seal-loan")
        self.assert_ok(self.cli(save_2, "move", "berth-14"))
        self.execute_authoritative(save_2, "act", "name-leak-source-to-captain")
        self.assert_ok(self.cli(save_2, "contract", "sign", "margin-seal-loan", "--by", "oyelaran"))
        st_2 = self.assert_ok(self.cli(save_2, "brief", storyteller=True))
        self.assertEqual(
            st_2["storyteller_only"]["situations"]["leaking-door-patient-margin"]["outcome"],
            "repair-loan-source-exposed",
        )

        # Resolution 3: reported-and-grounded (vacuum audit filed at Port Office via `act`)
        save_3 = self.new_game(seed=42, save_name="res-grounded.db")
        self.assert_ok(self.cli(save_3, "move", "old-company-decks"))
        self.assert_ok(self.cli(save_3, "talk", "dov-amadi", "--topic", "door inspection"))
        self.assert_ok(self.cli(save_3, "move", "docks-counter"))
        self.assert_ok(self.cli(save_3, "wait", "2h", "--through"))
        self.assert_ok(self.cli(save_3, "move", "port-office"))
        self.execute_authoritative(save_3, "act", "file-port-vacuum-audit")
        st_3 = self.assert_ok(self.cli(save_3, "brief", storyteller=True))
        self.assertEqual(
            st_3["storyteller_only"]["situations"]["leaking-door-patient-margin"]["outcome"],
            "reported-and-grounded",
        )
        self.assertEqual(st_3["storyteller_only"]["ships"]["patient-margin"]["status"], "grounded")

    def test_repo_content_situations_have_reachable_resolutions(self) -> None:
        """Audit content/situations/*.json in the repository for unreachable resolutions."""
        sit_dir = REPO_CONTENT_DIR / "situations"
        if not sit_dir.is_dir():
            self.skipTest("content/situations/ not present in repository")
        gaps: list[str] = []
        for fp in sorted(sit_dir.glob("*.json")):
            sit = json.loads(fp.read_text(encoding="utf-8"))
            gaps.extend(_situation_static_reachability_gaps(sit))
        self.assertEqual(
            gaps,
            [],
            "Unreachable situation resolutions found in content/:\n- " + "\n- ".join(gaps),
        )

    def test_attempt_cannot_resolve_situation_reveal_hidden_fact_or_create_money(self) -> None:
        save = self.new_game(seed=42)
        before = self.snapshot_world(save)

        forbidden_attempts = [
            # 1) Direct situation resolution is forbidden!
            (
                "Declare the leaking door magically resolved",
                [{"type": "resolve_situation", "situation": "leaking-door-patient-margin", "outcome": "fixed", "summary": "done"}],
            ),
            # 2) Revealing an unlearned hidden fact via set_fact or learn_fact or emit_trace is forbidden!
            (
                "Unhide the hidden seal leak",
                [{"type": "set_fact", "fact": "seal-leak-hidden", "hidden": False}],
            ),
            (
                "Learn the hidden seal leak out of thin air",
                [{"type": "learn_fact", "who": "$player", "fact": "seal-leak-hidden", "source": "hunch"}],
            ),
            (
                "Emit trace of unlearned hidden fact",
                [{"type": "emit_trace", "where": "docks-counter", "fact": "seal-leak-hidden", "text": "rumour"}],
            ),
            # 3) Creating money from system accounts, thin air, allow_debt, or overdraft is forbidden!
            (
                "Mint a million scrip from treasury",
                [{"type": "money_transfer", "from": "world-treasury", "to": "$player", "amount": 1000000, "memo": "free"}],
            ),
            (
                "Create money via allow_debt",
                [{"type": "money_transfer", "from": "$player", "to": "wanjiru-lindqvist", "amount": 5000, "memo": "fake", "allow_debt": True}],
            ),
            (
                "Transfer more than player owns",
                [{"type": "money_transfer", "from": "$player", "to": "wanjiru-lindqvist", "amount": 500, "memo": "overdraft"}],
            ),
            (
                "Negative money transfer to steal scrip",
                [{"type": "money_transfer", "from": "$player", "to": "wanjiru-lindqvist", "amount": -500, "memo": "steal"}],
            ),
            # 4) Non-vocabulary effect type is forbidden!
            (
                "Teleport straight to Earth",
                [{"type": "teleport_planet", "destination": "earth"}],
            ),
            # 5) Acting on a person who is NOT present is forbidden!
            (
                "Impress Sunniva remotely from the Docks",
                [{"type": "adjust_trust", "person": "sunniva-achebe", "other": "$player", "delta": 20}],
            ),
        ]

        for text, effects in forbidden_attempts:
            res = self.cli(save, "attempt", "--text", text, "--effects", json.dumps(effects))
            self.assert_refused(res, context=f"forbidden attempt: {text}")
            self.assert_no_hidden_leaks(res, context=f"forbidden attempt refusal: {text}")

        # World state must be completely unchanged after all rejected attempts.
        self.assertEqual(before, self.snapshot_world(save))

        # 6) Valid improvised attempt using ordinary acts: proposes cleanly, changes nothing until confirmed!
        valid_acts = [
            {"act": "pay", "to": "wanjiru-lindqvist", "amount": 4, "for": "tip for hot tea"},
            {"act": "change_trust", "who": "wanjiru-lindqvist", "delta": 5, "reason": "tip for hot tea"},
        ]
        prop = self.assert_ok(
            self.cli(save, "attempt", "--text", "Leave a small tip for tea", "--acts", json.dumps(valid_acts)),
            context="valid attempt proposal",
        )
        pid = find_proposal_id(prop)
        self.assertIsNotNone(pid)

        # Unconfirmed attempt changes nothing!
        self.assertEqual(extract_balances(before["ledger"]), extract_balances(self.assert_ok(self.cli(save, "ledger"))))

        # Confirming applies it and marks it improvised in history!
        conf = self.assert_ok(self.cli(save, "confirm", pid, "--by-player", "Yes, leave 4 scrip."))  # type: ignore[arg-type]
        self.assertEqual(extract_balances(self.assert_ledger_balanced(save, "post-attempt"))["kash"], 208)
        hist = json.dumps(self.assert_ok(self.cli(save, "history")))
        self.assertIn("improvised", hist.lower())
        self.assertIs(self.assert_ok(self.cli(save, "check"))["ok"], True)

    def test_first_hour_session_using_only_plain_names_and_help(self) -> None:
        save = self.make_save_path("first-hour.db")
        new_res = self.cli(save, "new", "--seed", "42", "--content", str(REPO_ROOT / "tests/acceptance/fixtures/content"), "--clock", "test")
        new_data = self.assert_ok(new_res, context="new game opening")
        self.assert_no_hidden_leaks(new_res, context="opening")

        # Opening text (when provided) must be <= 150 words and free of hidden facts or scene-01 bleed.
        opening = str(new_data.get("opening", ""))
        if opening:
            self.assertLessEqual(len(opening.split()), 150, f"Opening exceeds 150 words: {len(opening.split())}")
            self.assertNotIn("Patient Margin", opening)
            self.assertNotIn("640", opening)

        # `help` works in JSON and plain text with zero hidden leaks.
        for json_mode in (True, False):
            h_res = self.cli(save, "help", json_mode=json_mode)
            self.assertEqual(h_res.returncode, 0, h_res)
            self.assert_no_hidden_leaks(h_res, context=f"help json={json_mode}")

        # First-hour `look` shows exits with walking times & open hours, and unintroduced person by description!
        look_res = self.cli(save, "look")
        look_data = self.assert_ok(look_res, context="first-hour look")
        self.assert_no_hidden_leaks(look_res, context="first-hour look")
        exits = look_data["place"]["exits"]
        self.assertTrue(exits, "Expected exits in first-hour look")
        for ex in exits:
            self.assertIn("minutes", ex)
            self.assertIn("name", ex)
            self.assertIn("open_hours", ex)

        # Tunde is not yet introduced, so he appears by description ("young dock loader") with an opaque ref or id.
        unmet_loader = next(
            (p for p in look_data["people"] if "young dock loader" in str(p.get("display", "")).lower()),
            None,
        )
        self.assertIsNotNone(unmet_loader, f"Expected unmet young dock loader in look output: {look_data['people']}")
        self.assertEqual(unmet_loader["display"], "young dock loader")
        loader_ref = unmet_loader.get("ref") or unmet_loader.get("id")
        self.assertTrue(loader_ref, f"Expected ref or id on unmet person entry: {unmet_loader}")

        # Interact using ONLY plain names/descriptions (and the opaque ref from look) — zero hardcoded kebab-case IDs!
        self.assert_ok(self.cli(save, "talk", "young dock loader", "--topic", "hello"))
        self.assert_ok(self.cli(save, "talk", "Wanjiru Lindqvist", "--topic", "hello"))
        self.execute_authoritative(save, "pay", "Wanjiru Lindqvist", "6", "--for", "bowl of noodles")
        self.assert_ok(self.cli(save, "move", "Old Company Decks, Deck 3"))
        self.assert_ok(self.cli(save, "move", "Wanjiru's Noodle Counter"))

        # Check job commitment notice appears cleanly on first shift proposal while at the workplace.
        job_prop = self.assert_ok(self.cli(save, "job", "take", "counter-shift"))
        self.assertTrue(job_prop.get("notice"), f"Expected first-time job commitment notice: {job_prop}")
        self.assert_ok(self.cli(save, "decline", find_proposal_id(job_prop)))  # type: ignore[arg-type]

        self.assert_ok(self.cli(save, "move", "Berth 14"))
        self.assert_ok(self.cli(save, "wait", "2h"))
        self.assert_ok(self.cli(save, "move", "Ceres Port Office"))

        # Check heir explanation appears cleanly on first proposal.
        heir_prop = self.assert_ok(self.cli(save, "heir", "name", "Wanjiru Lindqvist"))
        self.assertTrue(heir_prop.get("notice"), f"Expected first-time heir explanation: {heir_prop}")
        self.assert_ok(self.cli(save, "decline", find_proposal_id(heir_prop)))  # type: ignore[arg-type]

        self.assertIs(self.assert_ok(self.cli(save, "check"))["ok"], True)


if __name__ == "__main__":
    unittest.main()
