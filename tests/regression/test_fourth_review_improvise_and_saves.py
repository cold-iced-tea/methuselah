"""CLI regression tests for Fourth Review Findings 1, 3, 6, and 13 (improvise and saves)."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import unittest
from unittest import mock

from methuselah.engine import Engine
import methuselah.saves as saves_mod
from tests.acceptance.harness import CLIResult, extract_balances, find_proposal_id, run_cli
from tests.regression.helpers import CONTENT_DIR, RegressionTestCase


def _cli(save: Path, *args: str, json_mode: bool = True, storyteller: bool = False) -> CLIResult:
    return run_cli(save, args, json_mode=json_mode, storyteller=storyteller)


class TestFourthReviewImproviseAndSaves(RegressionTestCase):
    """Fourth review findings 1, 3, 6, and 13 plus variants."""

    def _new_save(self, name: str = "game.db", *, seed: int = 1) -> Path:
        save = self._scratch / name
        res = _cli(save, "new", "--force", "--seed", str(seed), "--player", "Kash", "--clock", "test", "--content", str(CONTENT_DIR))
        self.assertEqual(res.returncode, 0, res)
        return save

    def _yes(self, save: Path, proposal_id: str) -> CLIResult:
        return _cli(save, "confirm", proposal_id, "--by-player", "Yes")

    def _try_acts(self, save: Path, acts: list[dict], *, text: str = "test") -> CLIResult:
        return _cli(save, "attempt", "--text", text, "--acts", json.dumps(acts))

    # ---------- Finding 1: rebuild must never overwrite newer committed history ----------

    def test_01_rebuild_never_overwrites_concurrent_committed_payment(self) -> None:
        """Finding 1 (CRITICAL): A concurrent committed payment during rebuild must never be erased."""
        save = self._new_save("f01-concurrent-rebuild.db")
        before_chk = _cli(save, "check", storyteller=True)
        initial_events = before_chk.data["event_count"]

        orig_verify_ledger = saves_mod.verify_ledger
        injected = {"done": False}

        def _inject_payment_during_validation(conn: sqlite3.Connection) -> list[str]:
            result = orig_verify_ledger(conn)
            if not injected["done"]:
                injected["done"] = True
                # Run two real CLI commands in another process while rebuild is validating its copy!
                r_pay = _cli(save, "pay", "tunde", "100", "--for", "test")
                self.assertEqual(r_pay.returncode, 0, r_pay)
                pid = find_proposal_id(r_pay.data)
                self.assertIsNotNone(pid)
                r_conf = self._yes(save, pid)  # type: ignore[arg-type]
                self.assertEqual(r_conf.returncode, 0, r_conf)
            return result

        # Execute rebuild with the deterministic concurrent-commit hook
        rebuild_refused = False
        with mock.patch.object(saves_mod, "verify_ledger", side_effect=_inject_payment_during_validation):
            with Engine(save) as eng:
                try:
                    eng.rebuild()
                except Exception:
                    rebuild_refused = True

        self.assertTrue(injected["done"], "Test hook did not run during rebuild validation")

        # Whether rebuild refused or serialized/replayed newer events, EVERY acknowledged event MUST remain intact!
        brief = _cli(save, "brief")
        self.assertEqual(brief.returncode, 0, brief)
        self.assertEqual(
            brief.data["public"]["player"]["money"],
            112,
            f"Rebuild erased the committed 100 scrip payment! rebuild_refused={rebuild_refused}, brief={brief.data}",
        )
        chk = _cli(save, "check", storyteller=True)
        self.assertEqual(chk.returncode, 0, chk)
        self.assertTrue(chk.data["ok"], chk.data)
        self.assertGreater(chk.data["event_count"], initial_events)

    # ---------- Finding 3: pending injury must not become lethal without a warning ----------

    def test_03_pending_injury_becoming_lethal_refuses_without_deadly_warning(self) -> None:
        """Finding 3 (HIGH): Two non-deadly 55-damage proposals cannot silently kill Kash on the second confirm."""
        save = self._new_save("f03-pending-injury.db")

        p1 = self._try_acts(save, [{"act": "hurt", "hazard": "fight", "amount": 55}])
        p2 = self._try_acts(save, [{"act": "hurt", "hazard": "fight", "amount": 55}])
        self.assertEqual(p1.returncode, 0, p1)
        self.assertEqual(p2.returncode, 0, p2)
        self.assertIsNone(p1.data.get("notice"), p1.data)
        self.assertIsNone(p2.data.get("notice"), p2.data)

        # First confirm hurts Kash to 45 health (non-lethal).
        c2 = self._yes(save, p2.data["proposal_id"])
        self.assertEqual(c2.returncode, 0, c2)

        # Second confirm would now kill Kash without ever having warned them -> MUST BE REFUSED!
        c1 = self._yes(save, p1.data["proposal_id"])
        self.assertEqual(c1.returncode, 2, f"Unwarned injury killed Kash on second confirm! {c1}")
        self.assertIn("deadly", c1.reason.lower())

        brief = _cli(save, "brief")
        self.assertEqual(brief.returncode, 0, brief)
        self.assertEqual(brief.data["public"]["player"]["id"], "kash")

        # Re-proposing now DOES warn deadly, and confirming with that warning succeeds!
        p3 = self._try_acts(save, [{"act": "hurt", "hazard": "fight", "amount": 55}])
        self.assertEqual(p3.returncode, 0, p3)
        self.assertIn("deadly", str(p3.data.get("notice", "")).lower())
        c3 = self._yes(save, p3.data["proposal_id"])
        self.assertEqual(c3.returncode, 0, c3)
        self.assertNotEqual(_cli(save, "brief").data["public"]["player"]["id"], "kash")

    # ---------- Finding 6: local interruption must not skip elapsed time; walk shares move ----------

    def test_06a_interrupted_spend_time_does_not_execute_later_pay_or_overreport_minutes(self) -> None:
        """Finding 6 (HIGH): A local notice stop during spend_time halts later acts and reports actual minutes."""
        save = self._new_save("f06a-spend-time-stop.db")

        prop = self._try_acts(
            save,
            [
                {"act": "spend_time", "duration": "3h"},
                {"act": "pay", "to": "wanjiru-lindqvist", "amount": 20, "for": "test"},
            ],
        )
        self.assertEqual(prop.returncode, 0, prop)
        conf = self._yes(save, prop.data["proposal_id"])
        self.assertEqual(conf.returncode, 0, conf)

        brief = _cli(save, "brief")
        self.assertEqual(brief.returncode, 0, brief)
        # Local mutter fires at 08:20 (game minute 90): spend_time stops at 90m, and pay MUST NOT have fired!
        self.assertEqual(brief.data["public"]["game_minute"], 90)
        self.assertEqual(
            brief.data["public"]["player"]["money"],
            212,
            f"Interrupted spend_time still executed later pay at minute 90! {conf.data}",
        )
        res = conf.data["result"]
        self.assertTrue(res.get("stopped_for_notice"), res)
        st_act = res["acts"][0]
        self.assertEqual(st_act["minutes"], 90, f"Reported full 180m instead of actual 90m elapsed: {st_act}")
        self.assertEqual(len(res["acts"]), 1, f"Later pay act ran after interruption: {res['acts']}")

    def test_06b_attempt_walk_takes_full_travel_time_like_move(self) -> None:
        """Finding 6 (HIGH): attempt walk shares movement completion with move and takes full 8m across minute 90."""
        save = self._new_save("f06b-walk-stop.db")
        self.assertEqual(_cli(save, "wait", "89m", "--through").returncode, 0)

        prop = self._try_acts(save, [{"act": "walk", "to": "berth-14"}])
        self.assertEqual(prop.returncode, 0, prop)
        conf = self._yes(save, prop.data["proposal_id"])
        self.assertEqual(conf.returncode, 0, conf)

        brief = _cli(save, "brief")
        self.assertEqual(brief.returncode, 0, brief)
        self.assertEqual(brief.data["public"]["place"]["id"], "berth-14")
        self.assertEqual(
            brief.data["public"]["game_minute"],
            97,
            f"attempt walk completed 8-minute walk in {brief.data['public']['game_minute'] - 89}m instead of 8m!",
        )

    # ---------- Finding 13: accepted appointments must put the resident there ----------

    def test_13_accepted_meeting_places_resident_at_place_at_meeting_time(self) -> None:
        """Finding 13 (MEDIUM): Accepting a meeting at berth-14 in 1h actually brings Tunde to berth-14 at 07:50."""
        save = self._new_save("f13-meeting.db")

        prop = self._try_acts(
            save,
            [{"act": "ask", "who": "tunde", "request": "review plans", "meet_place": "berth-14", "meet_in": "1h"}],
        )
        self.assertEqual(prop.returncode, 0, prop)
        conf = self._yes(save, prop.data["proposal_id"])
        self.assertEqual(conf.returncode, 0, conf)
        ask_res = conf.data["result"]["acts"][0]
        self.assertTrue(ask_res.get("accepted"), ask_res)

        self.assertEqual(_cli(save, "move", "berth-14").returncode, 0)
        self.assertEqual(_cli(save, "wait", "52m", "--through").returncode, 0)

        ppl = _cli(save, "people", storyteller=True)
        self.assertEqual(ppl.returncode, 0, ppl)
        here_ids = {p.get("id") for p in ppl.data.get("people", []) if p.get("here", True)}
        self.assertIn(
            "tunde-bhatt",
            here_ids,
            f"Tunde accepted a 07:50 meeting at berth-14 but is missing! present={here_ids}",
        )
        chk = _cli(save, "check", storyteller=True)
        self.assertTrue(chk.data["ok"], chk.data)

        # Recap must reflect the mutual appointment (not a unilateral player promise) and arrival.
        rec = _cli(save, "recap")
        self.assertEqual(rec.returncode, 0, rec)
        rec_text = " ".join(rec.data.get("sentences", []))
        self.assertIn("Appointment with ", rec_text)
        self.assertIn("at Berth 14", rec_text)
        self.assertIn("(arrived)", rec_text)
        self.assertNotIn("You promised", rec_text)

    # ---------- Variants not mentioned in the review ----------

    def test_01_variant_concurrent_non_ledger_event_preserved_and_retry_succeeds(self) -> None:
        """Finding 1 variant: Any concurrent committed event (e.g. move/record) blocks stale rebuild; retry succeeds."""
        save = self._new_save("f01-variant-nonledger.db")
        orig_verify_knowledge = saves_mod.verify_knowledge
        injected = {"done": False}

        def _inject_record(conn: sqlite3.Connection) -> list[str]:
            res = orig_verify_knowledge(conn)
            if not injected["done"]:
                injected["done"] = True
                r_rec = _cli(save, "record", "--with", "tunde", "--text", "KEEP-THIS-NOTE-404")
                self.assertEqual(r_rec.returncode, 0, r_rec)
            return res

        with mock.patch.object(saves_mod, "verify_knowledge", side_effect=_inject_record):
            with Engine(save) as eng:
                with self.assertRaises(Exception):
                    eng.rebuild()

        self.assertTrue(injected["done"])
        # The concurrently committed transcript MUST still be present!
        hist = _cli(save, "history", "--search", "KEEP-THIS-NOTE-404")
        self.assertEqual(hist.returncode, 0, hist)
        self.assertIn("KEEP-THIS-NOTE-404", hist.stdout)

        # Retrying rebuild with no concurrent writer succeeds cleanly and preserves the note!
        r_reb = _cli(save, "rebuild")
        self.assertEqual(r_reb.returncode, 0, r_reb)
        self.assertIn("KEEP-THIS-NOTE-404", _cli(save, "history", "--search", "KEEP-THIS-NOTE-404").stdout)
        self.assertTrue(_cli(save, "check", storyteller=True).data["ok"])

    def test_03_variant_npc_pending_injury_and_multi_target_escalation_refused(self) -> None:
        """Finding 3 variant: Pending NPC injury becoming lethal, or extra target becoming lethal, requires fresh warning."""
        save = self._new_save("f03-variant-npc.db")

        # Two non-deadly 55-damage proposals against Tunde -> second confirm must refuse!
        p1 = self._try_acts(save, [{"act": "hurt", "who": "tunde", "hazard": "fight", "amount": 55}])
        p2 = self._try_acts(save, [{"act": "hurt", "who": "tunde", "hazard": "fight", "amount": 55}])
        self.assertEqual(p1.returncode, 0, p1)
        self.assertEqual(p2.returncode, 0, p2)
        self.assertIsNone(p1.data.get("notice"))
        self.assertIsNone(p2.data.get("notice"))

        self.assertEqual(self._yes(save, p2.data["proposal_id"]).returncode, 0)
        c1 = self._yes(save, p1.data["proposal_id"])
        self.assertEqual(c1.returncode, 2, f"Unwarned NPC injury killed Tunde on second confirm! {c1}")
        self.assertIn("deadly", c1.reason.lower())

        # Now Tunde is at 45 health (deadly for Tunde), Kash is at 100 health (non-deadly for Kash).
        # Propose hitting BOTH for 55: deadly warning covers Tunde ONLY!
        p_both = self._try_acts(
            save,
            [
                {"act": "hurt", "who": "tunde", "hazard": "fight", "amount": 55},
                {"act": "hurt", "who": "me", "hazard": "fight", "amount": 55},
            ],
        )
        self.assertEqual(p_both.returncode, 0, p_both)
        self.assertIn("deadly", str(p_both.data.get("notice", "")).lower())

        # Before confirming p_both, Kash takes 55 damage separately (now Kash is at 45 health too).
        p_kash = self._try_acts(save, [{"act": "hurt", "who": "me", "hazard": "machine", "amount": 55}])
        self.assertEqual(self._yes(save, p_kash.data["proposal_id"]).returncode, 0)

        # Confirming p_both would now ALSO kill Kash, who was NOT a bound fatal target -> MUST REFUSE!
        c_both = self._yes(save, p_both.data["proposal_id"])
        self.assertEqual(c_both.returncode, 2, f"Proposal warned only for Tunde silently killed Kash too! {c_both}")
        self.assertEqual(_cli(save, "brief").data["public"]["player"]["id"], "kash")

    def test_06_variant_walk_forfeits_shift_and_respects_decision_pause_like_move(self) -> None:
        """Finding 6 variant: attempt walk forfeits active shifts and refuses crossing decision pauses, matching move."""
        # Part A: attempt walk away from counter-shift forfeits the shift (0 scrip earned after 4h)
        save_a = self._new_save("f06-variant-shift.db")
        r_jt = _cli(save_a, "job", "take", "counter-shift")
        self.assertEqual(self._yes(save_a, r_jt.data["proposal_id"]).returncode, 0)
        p_walk = self._try_acts(save_a, [{"act": "walk", "to": "docks-concourse"}])
        self.assertEqual(p_walk.returncode, 0, p_walk)
        self.assertEqual(self._yes(save_a, p_walk.data["proposal_id"]).returncode, 0)
        self.assertEqual(_cli(save_a, "move", "wanjiru-counter").returncode, 0)
        self.assertEqual(_cli(save_a, "wait", "4h", "--through").returncode, 0)
        self.assertEqual(_cli(save_a, "brief").data["public"]["player"]["money"], 212)

        # Part B: attempt spend_time + pay hitting a contract decision pause halts before pay and reports actual minutes
        save_b = self._new_save("f06-variant-decision.db")
        r_off = _cli(save_b, "contract", "offer", "--with", "tunde", "--title", "quick", "--amount", "50", "--due", "1h")
        self.assertEqual(self._yes(save_b, r_off.data["proposal_id"]).returncode, 0)
        # Decision pause is at 07:20 (30m from 06:50). Attempt spend_time 1h + pay 10 must stop at 07:20 without paying!
        p_st = self._try_acts(
            save_b,
            [
                {"act": "spend_time", "duration": "1h"},
                {"act": "pay", "to": "wanjiru-lindqvist", "amount": 10, "for": "tea"},
            ],
        )
        self.assertEqual(p_st.returncode, 0, p_st)
        c_st = self._yes(save_b, p_st.data["proposal_id"])
        self.assertEqual(c_st.returncode, 0, c_st)
        self.assertTrue(c_st.data["result"].get("stopped_for_decision"), c_st.data)
        self.assertEqual(c_st.data["result"]["acts"][0]["minutes"], 30)
        self.assertEqual(len(c_st.data["result"]["acts"]), 1)
        # Kash paid 50 into contract hold (212 -> 162), and MUST NOT have paid the extra 10!
        self.assertEqual(_cli(save_b, "brief").data["public"]["player"]["money"], 162)

    def test_13_variant_meeting_ends_cleanly_declines_conflicts_and_records_missed_on_death(self) -> None:
        """Finding 13 variants: bounded end clears override, sleeping/overlapping asks decline, death records missed reason."""
        save = self._new_save("f13-variants.db")

        # 1) Asking Tunde to meet at 01:50 (while sleeping) -> declines!
        p_sleep = self._try_acts(
            save,
            [{"act": "ask", "who": "tunde", "request": "late chat", "meet_place": "berth-14", "meet_in": "19h"}],
        )
        self.assertEqual(p_sleep.returncode, 0, p_sleep)
        c_sleep = self._yes(save, p_sleep.data["proposal_id"])
        self.assertEqual(c_sleep.returncode, 0, c_sleep)
        self.assertFalse(c_sleep.data["result"]["acts"][0]["accepted"], c_sleep.data)

        # 2) Tunde accepts 07:50 meeting at berth-14; overlapping 08:00 ask at docks-concourse -> declines!
        p_ok = self._try_acts(
            save,
            [{"act": "ask", "who": "tunde", "request": "review plans", "meet_place": "berth-14", "meet_in": "1h"}],
        )
        c_ok = self._yes(save, p_ok.data["proposal_id"])
        self.assertTrue(c_ok.data["result"]["acts"][0]["accepted"], c_ok.data)

        p_ov = self._try_acts(
            save,
            [{"act": "ask", "who": "tunde", "request": "second meeting", "meet_place": "docks-concourse", "meet_in": "70m"}],
        )
        c_ov = self._yes(save, p_ov.data["proposal_id"])
        self.assertFalse(c_ov.data["result"]["acts"][0]["accepted"], c_ov.data)

        # Wait to 07:50 -> Tunde is at berth-14; wait 35m more (08:25) -> bounded visit ended cleanly!
        self.assertEqual(_cli(save, "move", "berth-14").returncode, 0)
        self.assertEqual(_cli(save, "wait", "52m", "--through").returncode, 0)
        here_at_meet = {p.get("id") for p in _cli(save, "people", storyteller=True).data["people"]}
        self.assertIn("tunde-bhatt", here_at_meet)

        self.assertEqual(_cli(save, "wait", "35m", "--through").returncode, 0)
        here_after = {p.get("id") for p in _cli(save, "people", storyteller=True).data["people"]}
        self.assertNotIn("tunde-bhatt", here_after)
        self.assertEqual(_cli(save, "rebuild").returncode, 0)
        self.assertTrue(_cli(save, "check", storyteller=True).data["ok"])

        # 3) Missed meeting due to death: Tunde accepts meeting, dies before it -> not resurrected, reason recorded!
        save_dead = self._new_save("f13-variant-dead.db")
        p_m = self._try_acts(
            save_dead,
            [{"act": "ask", "who": "tunde", "request": "check ledger", "meet_place": "berth-14", "meet_in": "1h"}],
        )
        self.assertTrue(self._yes(save_dead, p_m.data["proposal_id"]).data["result"]["acts"][0]["accepted"])
        p_die = self._try_acts(save_dead, [{"act": "die", "who": "tunde", "hazard": "accident"}])
        self.assertEqual(self._yes(save_dead, p_die.data["proposal_id"]).returncode, 0)
        self.assertEqual(_cli(save_dead, "move", "berth-14").returncode, 0)
        self.assertEqual(_cli(save_dead, "wait", "52m", "--through").returncode, 0)

        here_dead = {p.get("id") for p in _cli(save_dead, "people", storyteller=True).data["people"]}
        self.assertNotIn("tunde-bhatt", here_dead)
        rec = _cli(save_dead, "recap")
        self.assertIn("died before the scheduled meeting", " ".join(rec.data.get("sentences", [])).lower())
        self.assertTrue(_cli(save_dead, "check", storyteller=True).data["ok"])


if __name__ == "__main__":
    unittest.main()
