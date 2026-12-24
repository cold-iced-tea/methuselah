"""CLI regression tests for Full Engine Review Findings #3, #4, #5, #7, and #8 (523e01f)."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from tests.acceptance.harness import (
    CLIResult,
    extract_balances,
    find_proposal_id,
    run_cli,
)
from tests.regression.helpers import CONTENT_DIR, RegressionTestCase


def _cli(save: Path, *args: str, json_mode: bool = True, storyteller: bool = False) -> CLIResult:
    return run_cli(save, args, json_mode=json_mode, storyteller=storyteller)


class TestFullEngineSecretsAndAuthority(RegressionTestCase):
    """Full engine review (docs/reviews/2026-12-23-full-engine.md): Findings #3, #4, #5, #7, #8."""

    def _new_save(self, name: str, *, seed: int = 1) -> Path:
        save = self._scratch / name
        res = _cli(save, "new", "--seed", str(seed), "--clock", "test", "--content", str(CONTENT_DIR))
        self.assertEqual(res.returncode, 0, f"new failed: {res}")
        return save

    def _confirm_proposal(self, save: Path, prop_res: CLIResult, by_player: str = "yes") -> CLIResult:
        self.assertEqual(prop_res.returncode, 0, f"Expected proposal success: {prop_res}")
        pid = find_proposal_id(prop_res.data)
        self.assertIsNotNone(pid, f"Expected proposal_id: {prop_res}")
        return _cli(save, "confirm", pid, "--by-player", by_player)  # type: ignore[arg-type]

    def test_full_03a_contract_show_must_not_leak_dov_silence_clause_or_unpaid_tab(self) -> None:
        """Full Finding #3 (CRITICAL): Player-safe `contract show` must not leak Dov's silence clause or the 640 tab."""
        save = self._new_save("full-03a.db")
        res = _cli(save, "contract", "show")
        self.assertEqual(res.returncode, 0, res)
        blob = res.stdout.lower()
        self.assertNotIn("silence", blob, f"contract show leaked Dov's silence clause: {res.stdout}")
        self.assertNotIn("dov-amadi", blob, f"contract show leaked dov-amadi: {res.stdout}")
        self.assertNotIn("640", blob, f"contract show leaked the hidden 640 crew tab: {res.stdout}")

    def test_full_03b_ledger_must_not_expose_every_npc_private_balance(self) -> None:
        """Full Finding #3 (CRITICAL): Player-safe `ledger` must not print private balances of uninvolved NPCs."""
        save = self._new_save("full-03b.db")
        res = _cli(save, "ledger")
        self.assertEqual(res.returncode, 0, res)
        balances = extract_balances(res.data)
        for private_npc in ("mirembe-castellanos", "farid-mensah", "captain-oyelaran", "kofi-venkataraman"):
            self.assertNotIn(
                private_npc,
                balances,
                f"Player-safe ledger exposed private NPC account {private_npc!r}!",
            )

    def test_full_03c_act_unseen_action_from_wrong_place_must_not_leak_dov_or_seal(self) -> None:
        """Full Finding #3 (CRITICAL): `act talk-former-hand` from wrong place must give generic refusal without naming Dov/seal."""
        save = self._new_save("full-03c.db")
        r_act = _cli(save, "act", "talk-former-hand")
        r_bogus = _cli(save, "act", "completely-unknown-action-999")
        self.assertEqual(r_act.returncode, 2, r_act)
        self.assertEqual(r_bogus.returncode, 2, r_bogus)
        blob = r_act.combined_output.lower()
        self.assertNotIn("dov", blob, f"act refusal leaked Dov: {r_act.stdout}")
        self.assertNotIn("seal", blob, f"act refusal leaked seal: {r_act.stdout}")
        self.assertEqual(r_act.reason, r_bogus.reason, f"Unseen action refusal differs from unknown action refusal")

    def test_full_03d_history_search_after_4_days_must_not_leak_unrepaired_seal(self) -> None:
        """Full Finding #3 (CRITICAL): Player-safe `history --search unrepaired` after 4 days must not leak the seal."""
        save = self._new_save("full-03d.db")
        self.assertEqual(_cli(save, "wait", "4d", "--through").returncode, 0)
        res = _cli(save, "history", "--search", "unrepaired")
        self.assertEqual(res.returncode, 0, res)
        blob = res.stdout.lower()
        self.assertNotIn("unrepaired", blob, f"history --search unrepaired leaked hidden ship/seal note: {res.stdout}")
        self.assertNotIn("seal", blob, f"history --search unrepaired leaked seal: {res.stdout}")

    def test_full_04a_confirm_must_recheck_presence_after_walking_away(self) -> None:
        """Full Finding #4 (HIGH): Proposing a present-only action near someone, walking away, then confirming must be refused."""
        save = self._new_save("full-04a.db")
        # Point the counter lead via Wanjiru, propose checking the counter slate WITH Wanjiru at wanjiru-counter,
        # then walk away before confirming!
        self.assertEqual(_cli(save, "talk", "wanjiru-lindqvist", "--topic", "dov").returncode, 0)
        r_prop = _cli(save, "act", "check-counter-slate")
        self.assertEqual(r_prop.returncode, 0, r_prop)
        pid = find_proposal_id(r_prop.data)
        self.assertIsNotNone(pid)

        self.assertEqual(_cli(save, "move", "docks-concourse").returncode, 0)
        self.assertEqual(_cli(save, "move", "berth-14").returncode, 0)

        r_conf = _cli(save, "confirm", pid, "--by-player", "do it from berth 14")  # type: ignore[arg-type]
        self.assertEqual(
            r_conf.returncode,
            2,
            f"confirm succeeded after walking away from wanjiru-counter! {r_conf}",
        )

    def test_full_04b_paying_a_dead_person_must_be_refused(self) -> None:
        """Full Finding #4 (HIGH): Paying a dead person (proposed before or after death) must be refused."""
        save = self._new_save("full-04b.db")
        # Propose paying Tunde while alive, then kill Tunde, then try confirming (and also propose fresh pay to dead Tunde).
        r_pay_prop = _cli(save, "pay", "tunde-bhatt", "10", "--for", "errand")
        self.assertEqual(r_pay_prop.returncode, 0, r_pay_prop)
        pay_pid = find_proposal_id(r_pay_prop.data)

        r_die = self._confirm_proposal(
            save,
            _cli(
                save,
                "attempt",
                "--text",
                "tunde fatal accident",
                "--acts",
                json.dumps([{"act": "die", "who": "tunde-bhatt", "cause": "accident"}]),
            ),
        )
        self.assertEqual(r_die.returncode, 0, r_die)

        r_conf = _cli(save, "confirm", pay_pid, "--by-player", "pay dead tunde")  # type: ignore[arg-type]
        self.assertEqual(r_conf.returncode, 2, f"Confirmed payment to a dead person! {r_conf}")

        r_new_pay = _cli(save, "pay", "tunde-bhatt", "5", "--for", "dead-pay")
        self.assertEqual(r_new_pay.returncode, 2, f"Allowed proposing payment to a dead person! {r_new_pay}")

    def test_full_05a_hold_money_cannot_be_drained_via_attempt_before_signing(self) -> None:
        """Full Finding #5 (HIGH): Only contract operations may touch hold accounts; attempt must not drain a hold."""
        save = self._new_save("full-05a.db")
        self.assertEqual(_cli(save, "move", "berth-14").returncode, 0)
        self.assertEqual(_cli(save, "talk", "captain-oyelaran", "--topic", "hello").returncode, 0)
        self.assertEqual(_cli(save, "move", "wanjiru-counter").returncode, 0)
        r_off = self._confirm_proposal(
            save,
            _cli(
                save,
                "contract",
                "offer",
                "--with",
                "captain-oyelaran",
                "--title",
                "Hold drain test",
                "--amount",
                "50",
            ),
        )
        self.assertEqual(r_off.returncode, 0, r_off)
        cid = r_off.data["result"]["contract"]["id"]
        hold_acc = f"hold:{cid}"
        bal_after_offer = extract_balances(_cli(save, "ledger", storyteller=True).data)
        self.assertEqual(bal_after_offer[hold_acc], 50)

        # Attempt to steal the 50 directly out of the hold account!
        r_att = _cli(
            save,
            "attempt",
            "--text",
            "drain hold",
            "--effects",
            json.dumps(
                [
                    {
                        "type": "money_transfer",
                        "from": hold_acc,
                        "to": "$player",
                        "amount": 50,
                        "memo": "drain",
                    }
                ]
            ),
        )
        if r_att.returncode == 0:
            pid = find_proposal_id(r_att.data)
            r_conf = _cli(save, "confirm", pid, "--by-player", "drain")  # type: ignore[arg-type]
            self.assertEqual(r_conf.returncode, 2, f"attempt drained hold account {hold_acc}! {r_conf}")
        else:
            self.assertEqual(r_att.returncode, 2, r_att)

        bal_final = extract_balances(_cli(save, "ledger", storyteller=True).data)
        self.assertEqual(bal_final[hold_acc], 50)

    def test_full_05b_distant_captain_cannot_sign_contract_from_another_place(self) -> None:
        """Full Finding #5 (HIGH): Signing requires both parties present; a distant captain must not sign from afar."""
        save = self._new_save("full-05b.db")
        self.assertEqual(_cli(save, "move", "berth-14").returncode, 0)
        self.assertEqual(_cli(save, "talk", "captain-oyelaran", "--topic", "hello").returncode, 0)
        self.assertEqual(_cli(save, "move", "wanjiru-counter").returncode, 0)
        # Player is at wanjiru-counter; captain-oyelaran is at berth-14!
        r_off = self._confirm_proposal(
            save,
            _cli(
                save,
                "contract",
                "offer",
                "--with",
                "captain-oyelaran",
                "--title",
                "Distant sign test",
                "--amount",
                "50",
            ),
        )
        self.assertEqual(r_off.returncode, 0, r_off)
        cid = r_off.data["result"]["contract"]["id"]

        r_sign = _cli(save, "contract", "sign", cid, "--by", "captain-oyelaran")
        self.assertEqual(
            r_sign.returncode,
            2,
            f"Distant captain-oyelaran signed contract {cid} while player was at wanjiru-counter! {r_sign}",
        )

    def test_full_07_repeating_false_claim_must_pass_on_tellers_belief_not_truth(self) -> None:
        """Full Finding #7 (HIGH): Telling someone a fact you believe falsely must relay your belief, not ground truth."""
        save = self._new_save("full-07.db")
        # Right at wanjiru-counter, tunde-bhatt holds pm-door-inspected-clean with truth=False, belief=True (willing=always)!
        r_talk = _cli(save, "talk", "tunde-bhatt", "--topic", "inspection door")
        self.assertEqual(r_talk.returncode, 0, r_talk)

        # Verify Kash learned pm-door-inspected-clean believing True (NOT 'Believes false: ...')!
        why_kash = _cli(save, "why", "pm-door-inspected-clean")
        self.assertEqual(why_kash.returncode, 0, f"Expected Kash to learn pm-door-inspected-clean from Tunde: {why_kash}")
        kash_belief = why_kash.data["chain"][-1]["belief"]
        self.assertFalse(kash_belief.startswith("Believes false:"), f"Expected Kash to believe True: {kash_belief}")

        # Tell Wanjiru Lindqvist what Tunde told Kash.
        r_tell = self._confirm_proposal(save, _cli(save, "tell", "wanjiru-lindqvist", "--fact", "pm-door-inspected-clean"))
        self.assertEqual(r_tell.returncode, 0, r_tell)

        # Inspect Wanjiru's new claim (via storyteller why) -> must inherit Kash's belief (True), NOT ground truth ('Believes false: ...')!
        st_why = _cli(save, "why", "pm-door-inspected-clean", storyteller=True)
        self.assertEqual(st_why.returncode, 0, st_why)
        w_claims = [
            c
            for c in st_why.data.get("claims_by_person", {}).get("wanjiru-lindqvist", [])
            if c.get("source_person") == "kash" or "kash" in str(c.get("source", ""))
        ]
        self.assertTrue(w_claims, f"Expected Wanjiru to have a claim from Kash: {st_why.data}")
        w_belief = str(w_claims[-1].get("belief") or "")
        self.assertFalse(
            w_belief.startswith("Believes false:"),
            f"Repeating Kash's false belief passed ground truth instead of Kash's belief! wanjiru={w_claims[-1]!r}",
        )
        self.assertIn("door passed inspection", w_belief.lower())
        self.assertNotIn("tunde", w_belief.lower())

    def test_full_08_heir_after_death_cannot_read_dead_conversations_or_keep_dead_promises(self) -> None:
        """Full Finding #8 (HIGH): After death, heir must not read deceased's private transcripts or keep deceased's promises."""
        save = self._new_save("full-08.db")

        # Kash records a private conversation and makes a promise, then registers Sunniva as heir at port-office.
        self.assertEqual(
            _cli(save, "record", "--with", "wanjiru-lindqvist", "--text", "KASH-PRIVATE-CONVO-888").returncode,
            0,
        )
        r_prom = self._confirm_proposal(
            save,
            _cli(save, "promise", "add", "--to", "wanjiru-lindqvist", "--text", "KASH-PROMISE-888"),
        )
        self.assertEqual(r_prom.returncode, 0, r_prom)
        prom_id = _cli(save, "promise", "list").data["promises"][0]["id"]

        self.assertEqual(_cli(save, "move", "docks-concourse").returncode, 0)
        self.assertEqual(_cli(save, "move", "inner-rings-commons").returncode, 0)
        self.assertEqual(_cli(save, "move", "middle-rings-plaza").returncode, 0)
        self.assertEqual(_cli(save, "move", "clinic-spinning-ward").returncode, 0)
        self.assertEqual(_cli(save, "talk", "sunniva-achebe", "--topic", "hello").returncode, 0)
        self.assertEqual(_cli(save, "move", "middle-rings-plaza").returncode, 0)
        self.assertEqual(_cli(save, "move", "inner-rings-commons").returncode, 0)
        self.assertEqual(_cli(save, "move", "docks-concourse").returncode, 0)
        self.assertEqual(_cli(save, "move", "port-office").returncode, 0)
        self.assertEqual(
            self._confirm_proposal(save, _cli(save, "heir", "name", "sunniva-achebe")).returncode,
            0,
        )

        # Kash dies -> control passes to Sunniva Achebe.
        r_die = self._confirm_proposal(
            save,
            _cli(
                save,
                "attempt",
                "--text",
                "fatal accident",
                "--acts",
                json.dumps([{"act": "die", "who": "$player", "cause": "accident"}]),
            ),
        )
        self.assertEqual(r_die.returncode, 0, r_die)
        self.assertEqual(_cli(save, "brief").data["public"]["player"]["id"], "sunniva-achebe")

        # 1) Sunniva must NOT see Kash's private recorded conversation in history!
        r_hist = _cli(save, "history", "--search", "KASH-PRIVATE-CONVO-888")
        self.assertEqual(r_hist.returncode, 0, r_hist)
        self.assertNotIn(
            "KASH-PRIVATE-CONVO-888",
            r_hist.stdout,
            f"Heir Sunniva could read deceased Kash's private conversation: {r_hist.stdout}",
        )

        # 2) Sunniva must NOT see Kash's promise as hers or be able to keep it!
        r_keep = _cli(save, "promise", "keep", prom_id)
        self.assertEqual(
            r_keep.returncode,
            2,
            f"Heir Sunniva was allowed to keep deceased Kash's promise {prom_id}! {r_keep}",
        )


if __name__ == "__main__":
    unittest.main()
