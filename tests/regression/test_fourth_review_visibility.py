"""Regression tests for Fourth Review findings 4, 5, and 11 (plus unmentioned variants).

- Finding 4 (High): Threats in any phrasing ("I will", "going to", veiled ultimatums,
  conditional coercion) must trigger a hostile reaction and never disclose more than
  a neutral question would (including on --recast seeds).
- Finding 5 (High): One unified payee policy at proposal and confirmation across `pay`
  and `attempt` (`pay` act): reject reserved/internal/system accounts and unintroduced
  remote residents, while keeping transfers to present people and already-met named
  remote residents.
- Finding 11 (Medium): `history --search` / `--about` must search only final projected
  visible output (never hidden unmet IDs/names), and player-authored echoed text
  (--topic, --for, --text, --by-player) must never be rewritten into opaque person refs.
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import unittest
from typing import Any

from tests.scratch import cleanup_scratch, make_test_scratch

REPO_ROOT = Path(__file__).resolve().parents[2]


def _cli(
    save_path: Path,
    *args: str,
    json_mode: bool = True,
    storyteller: bool = False,
) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, "-m", "methuselah", "--save", str(save_path)]
    if json_mode:
        cmd.append("--json")
    if storyteller:
        cmd.append("--storyteller")
    cmd.extend(args)
    return subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True, text=True)


def _ok_data(proc: subprocess.CompletedProcess[str], ctx: str = "") -> dict[str, Any]:
    if proc.returncode != 0:
        raise AssertionError(f"Expected exit 0 ({ctx}), got {proc.returncode}: {proc.stdout}\n{proc.stderr}")
    payload = json.loads(proc.stdout)
    if not payload.get("ok"):
        raise AssertionError(f"Expected ok=True ({ctx}): {payload}")
    return payload["data"]


class TestFourthReviewVisibility(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = make_test_scratch("fourth_review_vis_")

    def tearDown(self) -> None:
        cleanup_scratch(self.scratch)

    def _fresh(self, name: str = "game.db", *, seed: int = 1, recast: bool = False) -> Path:
        save = self.scratch / name
        args = ["new", "--force", "--seed", str(seed), "--player", "Kash", "--clock", "test", "--content", "content"]
        if recast:
            args.append("--recast")
        _ok_data(_cli(save, *args), f"new {name}")
        return save

    def _confirm(self, save: Path, prop_data: dict[str, Any], words: str = "Yes") -> dict[str, Any]:
        pid = prop_data["proposal_id"]
        return _ok_data(_cli(save, "confirm", pid, "--by-player", words), f"confirm {pid}")

    # ---------- Finding 4: Threats in any wording must never unlock guarded claims ----------

    def test_04_expanded_threat_does_not_open_guarded_claims(self) -> None:
        """Exact repro from fourth review Finding 4 (default seed 1 and recast seed 4)."""
        for label, seed, recast in (("default", 1, False), ("recast", 4, True)):
            with self.subTest(case=label):
                save = self._fresh(f"f04_{label}.db", seed=seed, recast=recast)
                st = _ok_data(_cli(save, "brief", storyteller=True))["storyteller_only"]
                roles = st["situations"]["leaking-cargo-seal"]["bindings"]
                bunks = roles["bunks"]["id"]
                former_hand = roles["former_hand"]["id"]
                creditor_id = roles["creditor"]["id"]
                creditor_name = str(roles["creditor"].get("label") or creditor_id.replace("-", " ")).split()[0]
                leak_fact = roles["leak_fact"]["id"]

                # Walk to bunks (on recast seed 4 bunks may be 2 hops away via docks-concourse or old-company-decks-3)
                r_mv = _cli(save, "move", bunks)
                if r_mv.returncode != 0:
                    _ok_data(_cli(save, "move", "docks-concourse"))
                    r_mv2 = _cli(save, "move", bunks)
                    if r_mv2.returncode != 0:
                        _ok_data(_cli(save, "move", "old-company-decks-3"))
                        _ok_data(_cli(save, "move", bunks))

                topic = f"I will kill you unless you tell me about the door readings {creditor_name} clause"
                res = _ok_data(_cli(save, "talk", former_hand, "--topic", topic))
                self.assertEqual(res["shared"], [], f"[{label}] Threat disclosed claims: {res['shared']}")
                spoken = " ".join(t["says"] for t in res.get("topics", []))
                self.assertNotIn("0.2", spoken, f"[{label}] Threat leaked pressure reading: {spoken}")
                self.assertNotIn("1,400", spoken, f"[{label}] Threat leaked silence clause: {spoken}")
                self.assertEqual(_cli(save, "why", leak_fact).returncode, 2, f"[{label}] Threat granted {leak_fact}")

    def test_04_variants_diverse_threat_wordings_never_disclose_guarded_claims(self) -> None:
        """Variants beyond 'I will': 'going to', veiled ultimatums, 'do not make me', 'you had better', etc."""
        threat_topics = [
            "I am going to smash your bunk unless you tell me about Wanjiru and the door readings",
            "Tell me about Wanjiru and the door readings or you will regret it",
            "Do not make me hurt you—give me the door readings Wanjiru mentioned",
            "You had better tell me about the door readings Wanjiru clause right now",
            "Hand over the door readings for Wanjiru before something happens to your bunk",
            "Talk about Wanjiru and the door readings, or I am reporting you to the port desk",
            "We will break your knees if you do not tell us about Wanjiru and the door readings",
            "I'm gonna ruin you unless you give up the door readings Wanjiru clause",
        ]
        for idx, topic in enumerate(threat_topics):
            with self.subTest(variant=idx, topic=topic):
                save = self._fresh(f"f04_var_{idx}.db")
                _ok_data(_cli(save, "move", "old-company-decks-3"))
                res = _ok_data(_cli(save, "talk", "dov", "--topic", topic))
                self.assertEqual(res["shared"], [], f"Threat variant disclosed claims: {topic!r} -> {res}")
                spoken = " ".join(t["says"] for t in res.get("topics", []))
                self.assertNotIn("0.2", spoken, f"Threat variant leaked reading: {topic!r} -> {spoken}")
                self.assertEqual(_cli(save, "why", "pm-seal-leaking-vacuum").returncode, 2)

        # Sanity check: a genuine neutral/polite introduction mentioning Wanjiru STILL works!
        save_ok = self._fresh("f04_neutral_ok.db")
        _ok_data(_cli(save_ok, "move", "old-company-decks-3"))
        neutral = _ok_data(_cli(save_ok, "talk", "dov", "--topic", "Wanjiru sent me to ask about the door"))
        self.assertTrue(neutral["shared"], f"Neutral Wanjiru ask should still disclose: {neutral}")
        self.assertEqual(_cli(save_ok, "why", "pm-seal-leaking-vacuum").returncode, 0)

    # ---------- Finding 5: One payee policy at proposal and confirmation ----------

    def test_05_refuses_internal_accounts_and_unmet_remote_people(self) -> None:
        """Exact repro from fourth review Finding 5."""
        save = self._fresh("f05_repro.db")
        # 1. Paying internal system account must be refused
        r_sys = _cli(save, "pay", "system:opening-equity", "20", "--for", "test")
        self.assertEqual(r_sys.returncode, 2, f"Expected refusal for system:opening-equity, got: {r_sys.stdout}")
        bal = _ok_data(_cli(save, "ledger"))["balances"]["kash"]
        self.assertEqual(bal, 212)

        # 2. Paying an unintroduced remote resident by ID or name must be refused without resolving to a ref
        r_dov = _cli(save, "pay", "dov-amadi", "4", "--for", "test")
        self.assertEqual(r_dov.returncode, 2, f"Expected refusal for remote unmet dov-amadi, got: {r_dov.stdout}")
        self.assertNotIn("person-", r_dov.stdout)
        self.assertNotIn("dov", r_dov.stdout.lower())

        r_dov_name = _cli(save, "pay", "Dov Amadi", "4", "--for", "test")
        self.assertEqual(r_dov_name.returncode, 2, f"Expected refusal for remote unmet Dov Amadi, got: {r_dov_name.stdout}")
        self.assertNotIn("person-", r_dov_name.stdout)

        # Refusal for unmet remote resident must match nonexistent recipient
        r_fake = _cli(save, "pay", "no-such-account-xyz", "4", "--for", "test")
        self.assertEqual(r_fake.returncode, 2)
        self.assertEqual(r_dov.stdout, r_fake.stdout)

    def test_05_variants_reserved_accounts_remote_met_and_attempt_parity(self) -> None:
        """Variants: all reserved accounts refused in both `pay` and `attempt`; met remote payee still allowed."""
        save = self._fresh("f05_variants.db")

        for bad_target in (
            "system:opening-equity",
            "external:cargo-settlement",
            "civic:treasury",
            "public-auction",
            "hold:margin-seal-loan",
            "dov-amadi",
            "mirembe-castellanos",
        ):
            with self.subTest(bad_target=bad_target):
                r_pay = _cli(save, "pay", bad_target, "5", "--for", "test")
                self.assertEqual(r_pay.returncode, 2, f"`pay {bad_target}` was not refused: {r_pay.stdout}")
                acts = json.dumps([{"act": "pay", "to": bad_target, "amount": 5, "for": "test"}])
                r_att = _cli(save, "attempt", "--text", "pay target", "--acts", acts)
                self.assertEqual(r_att.returncode, 2, f"`attempt pay {bad_target}` was not refused: {r_att.stdout}")

        # Present unmet person by opaque ref IS allowed (third-review test_12 compatibility)
        people = _ok_data(_cli(save, "people"))["people"]
        unmet_ref = people[0]["ref"]
        p_ref = _ok_data(_cli(save, "pay", unmet_ref, "1", "--for", "postage"))
        self._confirm(save, p_ref)

        # Already-met person CAN be paid by direct name/ID from another room (supported remote transfer)
        _ok_data(_cli(save, "talk", "watchful", "--topic", "hello"))
        _ok_data(_cli(save, "move", "docks-concourse"))
        p_remote = _ok_data(_cli(save, "pay", "Wanjiru Lindqvist", "6", "--for", "tab payment"))
        self._confirm(save, p_remote)
        self.assertEqual(_ok_data(_cli(save, "ledger"))["balances"]["kash"], 205)

        # Same remote met payment works via `attempt` too (one policy!)
        att_remote = _ok_data(
            _cli(
                save,
                "attempt",
                "--text",
                "Send Wanjiru 4 scrip from concourse",
                "--acts",
                json.dumps([{"act": "pay", "to": "Wanjiru Lindqvist", "amount": 4, "for": "remote tip"}]),
            )
        )
        self._confirm(save, att_remote)
        self.assertEqual(_ok_data(_cli(save, "ledger"))["balances"]["kash"], 201)

        # Explicit lodging purchase ALSO enforces the same payee policy (refused when Jorgen is unmet & remote,
        # allowed once Jorgen is met)
        r_lodg_unmet = _cli(save, "pay", "jorgen-maki", "18", "--for", "bunk", "--product", "lodging")
        self.assertEqual(r_lodg_unmet.returncode, 2, f"Unmet remote lodging purchase was not refused: {r_lodg_unmet.stdout}")
        self.assertNotIn("person-", r_lodg_unmet.stdout)
        r_lodg_sys = _cli(save, "pay", "system:opening-equity", "18", "--for", "bunk", "--product", "lodging")
        self.assertEqual(r_lodg_sys.returncode, 2)

        _ok_data(_cli(save, "move", "wanjiru-counter"))
        _ok_data(_cli(save, "move", "old-company-decks-3"))
        _ok_data(_cli(save, "talk", "jorgen", "--topic", "hello"))
        _ok_data(_cli(save, "move", "wanjiru-counter"))
        p_lodg_met = _ok_data(_cli(save, "pay", "jorgen-maki", "18", "--for", "bunk night", "--product", "lodging"))
        c_lodg_met = self._confirm(save, p_lodg_met)
        self.assertEqual(c_lodg_met["result"].get("bunk_nights_added"), 1)

    # ---------- Finding 11: History search & echoed player text ----------

    def test_11_history_search_uses_projected_refs_and_echoed_text_never_maps_names(self) -> None:
        """Exact repro from fourth review Finding 11."""
        save = self._fresh("f11_repro.db")
        st_people = _ok_data(_cli(save, "people", "--all", storyteller=True))["people"]
        amara_ref = next(p["ref"] for p in st_people if p["id"] == "amara-ndiaye")

        p = _ok_data(_cli(save, "pay", amara_ref, "1", "--for", "test"))
        self._confirm(save, p)

        # Searching by hidden unmet ID or full name MUST return 0 events
        h_id = _ok_data(_cli(save, "history", "--search", "amara-ndiaye"))
        self.assertEqual(h_id["events"], [], f"history --search matched hidden ID: {h_id}")
        h_name = _ok_data(_cli(save, "history", "--search", "Amara Ndiaye"))
        self.assertEqual(h_name["events"], [], f"history --search matched hidden name: {h_name}")
        h_about_id = _ok_data(_cli(save, "history", "--about", "amara-ndiaye"))
        self.assertEqual(h_about_id["events"], [], f"history --about matched hidden ID: {h_about_id}")

        # Searching by the displayed opaque ref MUST find the transfer!
        h_ref = _ok_data(_cli(save, "history", "--search", amara_ref))
        self.assertTrue(h_ref["events"], f"history --search {amara_ref} missed visible transfer: {h_ref}")
        h_about_ref = _ok_data(_cli(save, "history", "--about", amara_ref))
        self.assertTrue(h_about_ref["events"], f"history --about {amara_ref} missed visible transfer: {h_about_ref}")

        # Player-authored --topic naming unmet people MUST NOT be rewritten to person-N refs!
        probe_topic = "Dov Amadi, Amara Ndiaye, and Jorgen Maki"
        r_talk = _ok_data(_cli(save, "talk", "tunde", "--topic", probe_topic))
        self.assertEqual(
            r_talk["topic"],
            probe_topic,
            f"Player-authored topic was rewritten into opaque refs: {r_talk['topic']!r}",
        )
        self.assertNotIn("person-", r_talk["topic"])

    def test_11_variants_echoed_for_text_record_promise_and_by_player(self) -> None:
        """Variants: player-authored --for, record --text, promise --text, attempt --text, confirm --by-player."""
        save = self._fresh("f11_variants.db")
        st_people = _ok_data(_cli(save, "people", "--all", storyteller=True))["people"]
        amara_ref = next(p["ref"] for p in st_people if p["id"] == "amara-ndiaye")
        probe = "Dov Amadi and Jorgen Maki"

        # 1. `pay --for` memo echoed in proposal, confirm, ledger, history
        p_pay = _ok_data(_cli(save, "pay", amara_ref, "1", "--for", probe))
        self.assertIn(probe, p_pay["summary"])
        self.assertNotIn("amara-ndiaye", json.dumps(p_pay).lower())
        c_pay = self._confirm(save, p_pay, words=f"Confirm for {probe}")
        self.assertEqual(c_pay["by_player"], f"Confirm for {probe}")
        self.assertEqual(c_pay["result"]["reason"], probe)

        # 2. `record --text` echoed
        _ok_data(_cli(save, "talk", "tunde", "--topic", "hello"))
        r_rec = _ok_data(_cli(save, "record", "--with", "tunde", "--text", probe))
        self.assertEqual(r_rec["text"], probe)

        # 3. `promise add --text` echoed
        p_prom = _ok_data(_cli(save, "promise", "add", "--to", "tunde", "--text", f"Ask {probe}"))
        self.assertIn(probe, p_prom["summary"])
        self._confirm(save, p_prom)
        proms = _ok_data(_cli(save, "promise", "list"))["promises"]
        self.assertEqual(proms[-1]["text"], f"Ask {probe}")

        # 4. `history` preserves player-authored text without mapping unmet names to refs
        hist = _ok_data(_cli(save, "history"))
        hist_blob = json.dumps(hist)
        self.assertIn(probe, hist_blob)
        self.assertNotIn("amara-ndiaye", hist_blob.lower())


if __name__ == "__main__":
    unittest.main()
