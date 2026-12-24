"""CLI regression tests for Full Engine Review Findings #9, #10, #11, and #12 (523e01f)."""

from __future__ import annotations

import json
import shutil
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


class TestFullEngineSituationsAndRecast(RegressionTestCase):
    """Full engine review (docs/reviews/2026-12-23-full-engine.md): Findings #9, #10, #11, #12."""

    def _new_save(self, name: str, *, seed: int = 1, extra: tuple[str, ...] = ()) -> Path:
        save = self._scratch / name
        res = _cli(save, "new", "--seed", str(seed), "--clock", "test", "--content", str(CONTENT_DIR), *extra)
        self.assertEqual(res.returncode, 0, f"new failed: {res}")
        return save

    def _confirm(self, save: Path, prop_res: CLIResult) -> CLIResult:
        self.assertEqual(prop_res.returncode, 0, f"Expected proposal success: {prop_res}")
        pid = find_proposal_id(prop_res.data)
        self.assertIsNotNone(pid, f"Expected proposal_id: {prop_res}")
        return _cli(save, "confirm", pid, "--by-player", "yes")  # type: ignore[arg-type]

    def _unlock_and_offer_repair_loan(self, save: Path) -> None:
        """Walk Kash through learning leak + quote, then execute `act offer-repair-loan`."""
        # Get Wanjiru's referral to Dov before visiting Deck 3 so unified disclosure allows talk-former-hand
        self.assertEqual(_cli(save, "talk", "wanjiru-lindqvist", "--topic", "dov").returncode, 0)
        # Learn leak + readings from Dov at old-company-decks-3
        self.assertEqual(_cli(save, "move", "docks-concourse").returncode, 0)
        self.assertEqual(_cli(save, "move", "old-company-decks-1").returncode, 0)
        self.assertEqual(_cli(save, "move", "old-company-decks-3").returncode, 0)
        self.assertEqual(self._confirm(save, _cli(save, "act", "talk-former-hand")).returncode, 0)

        # Learn deferred quote from Petra at repair-yard
        self.assertEqual(_cli(save, "move", "old-company-decks-1").returncode, 0)
        self.assertEqual(_cli(save, "move", "docks-concourse").returncode, 0)
        self.assertEqual(_cli(save, "move", "repair-yard").returncode, 0)
        self.assertEqual(self._confirm(save, _cli(save, "act", "ask-repair-quote")).returncode, 0)

        # Return to wanjiru-counter and offer the 1,900 repair loan (200 Kash + 1,700 Wanjiru into hold)
        self.assertEqual(_cli(save, "move", "docks-concourse").returncode, 0)
        self.assertEqual(_cli(save, "move", "wanjiru-counter").returncode, 0)
        self.assertEqual(self._confirm(save, _cli(save, "act", "offer-repair-loan")).returncode, 0)

    def test_full_09a_dead_tunde_must_not_sign_patient_margin_berth(self) -> None:
        """Full Finding #9 (HIGH): If Tunde dies before 13:00, he must not sign onto the Patient Margin berth."""
        save = self._new_save("full-09a.db")
        r_die = self._confirm(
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

        self.assertEqual(_cli(save, "wait", "8h", "--through").returncode, 0)
        st_contracts = _cli(save, "contract", "show", storyteller=True).data.get("contracts", [])
        berth_signed = [
            c
            for c in st_contracts
            if "applicant-berth" in c.get("id", "") and c.get("status") in ("signed", "active")
        ]
        self.assertEqual(
            berth_signed,
            [],
            f"Dead Tunde still signed the Patient Margin berth! {berth_signed}",
        )

    def test_full_09b_player_controlled_tunde_must_not_auto_sign_berth(self) -> None:
        """Full Finding #9 (HIGH): When the player controls Tunde (as heir), NPC autopilot must not sign the berth for him."""
        save = self._new_save("full-09b.db")
        # Meet Tunde at wanjiru-counter first, then wait until port-office opens (08:00), register Tunde as heir, and kill Kash.
        self.assertEqual(_cli(save, "talk", "tunde-bhatt", "--topic", "hello").returncode, 0)
        self.assertEqual(_cli(save, "wait", "80m", "--through").returncode, 0)
        self.assertEqual(_cli(save, "move", "docks-concourse").returncode, 0)
        self.assertEqual(_cli(save, "move", "port-office").returncode, 0)
        self.assertEqual(self._confirm(save, _cli(save, "heir", "name", "tunde-bhatt")).returncode, 0)
        self.assertEqual(
            self._confirm(
                save,
                _cli(
                    save,
                    "attempt",
                    "--text",
                    "kash fatal accident",
                    "--acts",
                    json.dumps([{"act": "die", "who": "$player", "cause": "accident"}]),
                ),
            ).returncode,
            0,
        )
        self.assertEqual(_cli(save, "brief").data["public"]["player"]["id"], "tunde-bhatt")

        # Advance past 13:00 (370m): Tunde is player-controlled, so he must NOT sign the berth behind player's back!
        self.assertEqual(_cli(save, "wait", "6h", "--through").returncode, 0)
        st_contracts = _cli(save, "contract", "show", storyteller=True).data.get("contracts", [])
        berth_signed = [
            c
            for c in st_contracts
            if "applicant-berth" in c.get("id", "") and c.get("status") in ("signed", "active")
        ]
        self.assertEqual(
            berth_signed,
            [],
            f"NPC autopilot signed the berth for Tunde while the player controlled him! {berth_signed}",
        )

    def test_full_10a_unsigned_1900_loan_must_expire_and_refund_not_stay_trapped_for_64_days(self) -> None:
        """Full Finding #10 (CRITICAL): Leaving the 1,900 repair loan unsigned past departure must refund both shares."""
        save = self._new_save("full-10a.db")
        self._unlock_and_offer_repair_loan(save)

        bal_held = extract_balances(_cli(save, "ledger", storyteller=True).data)
        self.assertEqual(bal_held["hold:contract-patient-margin-repair-loan"], 1900)
        self.assertEqual(bal_held["kash"], 12)
        self.assertEqual(bal_held["wanjiru-lindqvist"], 0)

        # Leave unsigned past the 3-day departure deadline, then across the full 64-day voyage.
        self.assertEqual(_cli(save, "wait", "4d", "--through").returncode, 0)
        bal_expired = extract_balances(_cli(save, "ledger", storyteller=True).data)
        led_expired = _cli(save, "ledger", storyteller=True).data
        bal_expired = extract_balances(led_expired)
        liv_exp = sum(-ln["delta"] for e in led_expired["entries"] if e["type"] == "living_costs" for ln in e["lines"] if ln["account"] == "kash" and ln["delta"] < 0)
        rev_exp = sum(ln["delta"] for e in led_expired["entries"] if e["type"] == "employer_revenue" for ln in e["lines"] if ln["account"] == "wanjiru-lindqvist" and ln["delta"] > 0)
        self.assertEqual(bal_expired["hold:contract-patient-margin-repair-loan"], 0)
        self.assertEqual(bal_expired["kash"], 212 - liv_exp)
        self.assertEqual(bal_expired["wanjiru-lindqvist"], 1700 + rev_exp)

        self.assertEqual(_cli(save, "wait", "60d", "--through").returncode, 0)

        led_after = _cli(save, "ledger", storyteller=True).data
        bal_after = extract_balances(led_after)
        liv_after = sum(-ln["delta"] for e in led_after["entries"] if e["type"] == "living_costs" for ln in e["lines"] if ln["account"] == "kash" and ln["delta"] < 0)
        rev_after = sum(ln["delta"] for e in led_after["entries"] if e["type"] == "employer_revenue" for ln in e["lines"] if ln["account"] == "wanjiru-lindqvist" and ln["delta"] > 0)
        self.assertEqual(
            bal_after["hold:contract-patient-margin-repair-loan"],
            0,
            f"Unsigned 1,900 repair loan remained trapped in hold after 64 days! balances={bal_after}",
        )
        self.assertEqual(bal_after["kash"], 212 - liv_after)
        # On seed 1 Patient Margin returns on day 63 and now settles Wanjiru's 640 crew tab (1700 + 640 = 2340).
        self.assertEqual(bal_after["wanjiru-lindqvist"], 1700 + 640 + rev_after)

    def test_full_10b_lost_ship_after_signing_loan_must_not_still_arrive_and_repay(self) -> None:
        """Full Finding #10 (CRITICAL): If Patient Margin is lost after signing the repair loan, it must not still arrive and repay."""
        custom_content = self._scratch / "full-10b-content"
        shutil.copytree(CONTENT_DIR, custom_content)
        sit_path = custom_content / "situations" / "drifting-claim-sale.json"
        tpl = json.loads(sit_path.read_text(encoding="utf-8"))
        tpl["pressures"].append(
            {
                "id": "full-10b-transit-loss",
                "after": "6d",
                "if": [],
                "effects": [
                    {"type": "ship_status", "ship": "patient-margin", "status": "lost", "note": "Destroyed"}
                ],
            }
        )
        sit_path.write_text(json.dumps(tpl), encoding="utf-8")

        save = self._scratch / "full-10b.db"
        self.assertEqual(
            _cli(save, "new", "--seed", "1", "--clock", "test", "--content", str(custom_content)).returncode,
            0,
        )
        self._unlock_and_offer_repair_loan(save)

        # Walk to berth-14 and sign the repair loan (protecting Dov's source).
        self.assertEqual(_cli(save, "move", "docks-concourse").returncode, 0)
        self.assertEqual(_cli(save, "move", "berth-14").returncode, 0)
        self.assertEqual(self._confirm(save, _cli(save, "act", "sign-loan-protect-source")).returncode, 0)

        bal_before_wait = extract_balances(_cli(save, "ledger", storyteller=True).data)
        self.assertEqual(_cli(save, "wait", "70d", "--through").returncode, 0)

        led_after_wait = _cli(save, "ledger", storyteller=True).data
        bal_after_wait = extract_balances(led_after_wait)
        liv_wait = sum(-ln["delta"] for e in led_after_wait["entries"] if e["type"] == "living_costs" for ln in e["lines"] if ln["account"] == "kash" and ln["delta"] < 0)
        repay_credits = [ln["delta"] for e in led_after_wait["entries"] if e["type"] != "opening" for ln in e["lines"] if ln["account"] == "kash" and ln["delta"] > 0]
        st = _cli(save, "brief", storyteller=True).data["storyteller_only"]
        ship_status = st["ships"]["patient-margin"]["status"]
        self.assertEqual(
            ship_status,
            "lost",
            f"Lost Patient Margin resurrected and became {ship_status!r} after 70 days!",
        )
        self.assertNotIn(216, repay_credits, f"Lost ship paid 108% loan repayment to Kash: {repay_credits}")
        self.assertEqual(
            bal_after_wait["kash"],
            bal_before_wait["kash"] - liv_wait,
            f"Unexpected cash delta after lost ship ({bal_before_wait['kash']} -> {bal_after_wait['kash']}, living={liv_wait})!",
        )

    def test_full_11_tunde_joins_crew_on_signing_and_returning_crew_resume_schedule(self) -> None:
        """Full Finding #11 (HIGH): Tunde must join Patient Margin crew on signing and leave docks when ship departs."""
        save = self._new_save("full-11.db")
        # Wait 4 days: Tunde signs at 370m and Patient Margin departs at 4270m (~3d).
        self.assertEqual(_cli(save, "wait", "4d", "--through").returncode, 0)

        # Tunde must be aboard Patient Margin, NOT still at wanjiru-counter!
        look_counter = _cli(save, "look", storyteller=True).data
        present_ids = {p.get("id") for p in look_counter.get("people", [])}
        self.assertNotIn(
            "tunde-bhatt",
            present_ids,
            f"Tunde signed onto Patient Margin and the ship departed, yet Tunde is still at wanjiru-counter! {look_counter}",
        )
        st = _cli(save, "brief", storyteller=True).data["storyteller_only"]
        self.assertIn(
            "tunde-bhatt",
            st["ships"]["patient-margin"].get("crew", []),
            f"Tunde signed the berth but never joined Patient Margin's crew: {st['ships']['patient-margin']}",
        )

    def _assert_recast_seeds_succeed(self, start_seed: int, end_seed: int) -> None:
        failures: list[str] = []
        for seed in range(start_seed, end_seed + 1):
            save = self._scratch / f"recast-{seed}.db"
            res = _cli(
                save,
                "new",
                "--seed",
                str(seed),
                "--clock",
                "test",
                "--content",
                str(CONTENT_DIR),
                "--recast",
            )
            if res.returncode != 0:
                failures.append(f"seed {seed}: new --recast failed rc={res.returncode} reason={res.reason}")
                continue
            chk = _cli(save, "check")
            if chk.returncode != 0 or not chk.data.get("ok"):
                failures.append(f"seed {seed}: check failed: {chk.data}")
                continue
            # Also verify no unrendered `$ship` literal in contract IDs or duplicate person roles in situations!
            st_contracts = _cli(save, "contract", "show", storyteller=True).data.get("contracts", [])
            for c in st_contracts:
                if "$" in c.get("id", ""):
                    failures.append(f"seed {seed}: literal unrendered variable in contract id {c['id']!r}")
            st = _cli(save, "brief", storyteller=True).data["storyteller_only"]
            for sid, sit in st.get("situations", {}).items():
                bindings = sit.get("bindings", {})
                people_bound = [b["id"] for b in bindings.values() if isinstance(b, dict) and b.get("type") == "person"]
                if len(people_bound) != len(set(people_bound)):
                    failures.append(f"seed {seed}: duplicate person bound across roles in {sid}: {people_bound}")

        self.assertEqual(
            failures,
            [],
            f"Recast failed for {len(failures)}/{end_seed - start_seed + 1} seeds ({start_seed}..{end_seed}):\n- "
            + "\n- ".join(failures[:15]),
        )

    def test_full_12a_recast_seeds_01_to_10(self) -> None:
        """Full Finding #12 (HIGH): `new --recast` must succeed cleanly for seeds 1..10."""
        self._assert_recast_seeds_succeed(1, 10)

    def test_full_12b_recast_seeds_11_to_20(self) -> None:
        """Full Finding #12 (HIGH): `new --recast` must succeed cleanly for seeds 11..20."""
        self._assert_recast_seeds_succeed(11, 20)

    def test_full_12c_recast_seeds_21_to_30(self) -> None:
        """Full Finding #12 (HIGH): `new --recast` must succeed cleanly for seeds 21..30."""
        self._assert_recast_seeds_succeed(21, 30)


if __name__ == "__main__":
    unittest.main()
