"""Regression tests for extended-soak sealed leaks and stored-text person-reference projection.

Covers the three leaks in docs/reviews/2026-12-23-soak.md section 4.3:
  1. `confirm` on `tell <person-N> --fact <note-N>` leaking recipient ID, full name, and 'Believes false:'
  2. Naming an unmet `person-N` as heir leaking raw ID across `brief`, `status`, `scene`, `next`
  3. `attempt ask who=person-N` writing unmet resident's full name into stored promise text
Plus a comprehensive sweep across every stored text field (promises, contracts, proposals/offers,
recap, notices, history, estates, jobs) verifying unmet living residents never leak and resolve
to their name once met.
"""

from __future__ import annotations

import json
import sqlite3
import unittest
from pathlib import Path

from tests.regression.third_review import CONTENT, ReviewCase
from tools.soak import check_sealed_output_leaks


class TestSealedStoredTextLeaks(ReviewCase):
    """Verify reference-based storage and live viewer projection across all stored text fields."""

    def start_sealed(self, *, seed: int, recast: bool = False) -> None:
        self.save = self.make_save_path()
        args = [
            "new",
            "--seed",
            str(seed),
            "--content",
            str(CONTENT),
            "--clock",
            "test",
            "--player",
            "Kash",
            "--sealed",
        ]
        if recast:
            args.append("--recast")
        self.ok(*args)

    def _assert_clean_cmd(self, *args: str, json_mode: bool = True) -> tuple[dict | None, str]:
        res = self.cli(self.save, *args, json_mode=json_mode, timeout=10)
        self.assertEqual(res.returncode, 0, f"cmd={args} json={json_mode} failed: {res.stdout} {res.stderr}")
        raw = res.stdout
        self.assertNotIn("[[person:", raw, f"Unexpanded person ref token in {args} (json={json_mode}): {raw}")
        leaks = check_sealed_output_leaks(Path(self.save), list(args), raw)
        self.assertEqual(leaks, [], f"Sealed leak on {args} (json={json_mode}): {leaks}\n{raw}")
        if json_mode:
            payload = json.loads(raw)
            self.assertTrue(payload.get("ok"), payload)
            return payload.get("data"), raw
        return None, raw

    def _sweep_all_narrator_views(self) -> dict[str, tuple[dict, str]]:
        """Run every player-facing narrator view in both JSON and plain text and assert zero leaks."""
        cmds: list[tuple[str, ...]] = [
            ("brief",),
            ("status",),
            ("scene",),
            ("next",),
            ("look",),
            ("people",),
            ("people", "--all"),
            ("promise", "list"),
            ("contract", "show"),
            ("ledger",),
            ("recap",),
            ("history",),
            ("job", "list"),
        ]
        out: dict[str, tuple[dict, str]] = {}
        for cmd in cmds:
            data_j, raw_j = self._assert_clean_cmd(*cmd, json_mode=True)
            _, raw_t = self._assert_clean_cmd(*cmd, json_mode=False)
            assert data_j is not None
            out[" ".join(cmd)] = (data_j, raw_t)
        return out

    # ---------- Leak 1 (Soak 4.3 #4): confirm on tell ----------

    def test_01_confirm_tell_masks_unmet_recipient_and_never_emits_believes_false(self) -> None:
        """confirm on `tell <person-N> --fact <note-N>` keeps recipient opaque and replaces 'Believes false:'."""
        self.start_sealed(seed=6079)
        self._assert_clean_cmd("move", "berth-14")
        self._assert_clean_cmd(
            "talk",
            "person-15",
            "--topic",
            "join creditor holding scrip seal repair mate applicant holds inspection both under check dock tied door",
        )
        self._assert_clean_cmd("move", "wanjiru-counter")

        prop_data, _ = self._assert_clean_cmd("tell", "person-13", "--fact", "note-1")
        assert prop_data is not None
        pid = prop_data["proposal_id"]

        conf_data, conf_raw = self._assert_clean_cmd("confirm", pid, "--by-player", "Yes")
        assert conf_data is not None
        self.assertEqual(conf_data["result"]["told"], "person-13")
        self.assertNotIn("believes false", conf_raw.lower())
        # Thirteenth additions + tell source privacy: without reveal_source, relayed text states what was conveyed
        # without naming the source (Ines Barrow) or leaking her private disbelief.
        self.assertIn("inspected", conf_data["result"]["summary"].lower())
        self.assertNotIn("ines", conf_data["result"]["summary"].lower())
        self.assertNotIn("does not think", conf_raw.lower())
        self.assertIn("person-13", conf_data["result"]["summary"])

        # Same check for improvised `attempt` tell against an unmet resident
        prop2, _ = self._assert_clean_cmd(
            "attempt",
            "--text",
            "share note",
            "--acts",
            json.dumps([{"act": "tell", "to": "person-13", "fact": "note-1"}]),
        )
        assert prop2 is not None
        self._assert_clean_cmd("confirm", prop2["proposal_id"], "--by-player", "Yes")

        # Still clean across every narrator view while person-13 remains unmet
        self._sweep_all_narrator_views()

        # Once met via talk, subsequent tell resolves to Wanjiru's real name
        self._assert_clean_cmd("talk", "person-13", "--topic", "hello")
        prop3, _ = self._assert_clean_cmd("tell", "Wanjiru", "--fact", "note-1")
        assert prop3 is not None
        conf3, conf3_raw = self._assert_clean_cmd("confirm", prop3["proposal_id"], "--by-player", "Yes")
        assert conf3 is not None
        self.assertIn("Wanjiru", conf3["result"]["summary"])
        self.assertNotIn("believes false", conf3_raw.lower())

    # ---------- Leak 2 (Soak 4.3 #5): unmet heir raw ID in brief, status, scene, next ----------

    def test_02_naming_unmet_heir_projects_opaque_ref_until_met_in_all_views(self) -> None:
        """Naming unmet person-10 as heir shows person-10 in brief/status/scene/next until met, then real ID."""
        self.start_sealed(seed=6049)
        prop_data, _ = self._assert_clean_cmd("heir", "name", "person-10")
        assert prop_data is not None
        self.assertIn("person-10", prop_data["summary"])
        self._assert_clean_cmd("confirm", prop_data["proposal_id"], "--by-player", "Yes")

        views = self._sweep_all_narrator_views()
        self.assertEqual(views["brief"][0]["public"]["player"]["heir"], "person-10")
        self.assertEqual(views["status"][0]["player"]["heir"], "person-10")
        self.assertEqual(views["scene"][0]["player"]["heir"], "person-10")
        self.assertEqual(views["next"][0]["player"]["heir"], "person-10")
        self.assertIn("Heir: person-10", views["brief"][1])

        # Look up where person-10 is from SQLite only so the test can walk there and meet them
        conn = sqlite3.connect(self.save)
        try:
            real_id, real_name = conn.execute(
                "SELECT id, name FROM people WHERE opaque_ref = 'person-10'"
            ).fetchone()
        finally:
            conn.close()

        # Meet person-10 (present at wanjiru-counter on seed 6049)
        self._assert_clean_cmd("talk", "person-10", "--topic", "hello")

        views_after = self._sweep_all_narrator_views()
        self.assertEqual(views_after["brief"][0]["public"]["player"]["heir"], real_id)
        self.assertEqual(views_after["status"][0]["player"]["heir"], real_id)
        self.assertEqual(views_after["scene"][0]["player"]["heir"], real_id)
        self.assertEqual(views_after["next"][0]["player"]["heir"], real_id)
        # Stored proposal/history now also reflects the met person's real name
        self.assertIn(real_name, json.dumps(views_after["recap"][0]))

    # ---------- Leak 3 (Soak 4.3 #6): appointment promise text ----------

    def test_03_appointment_promise_stores_reference_and_projects_live_before_and_after_meeting(self) -> None:
        """attempt ask stores a person reference in promises.summary; unmet shows person-N, met shows name."""
        self.start_sealed(seed=3042)
        prop_data, _ = self._assert_clean_cmd(
            "attempt",
            "--text",
            "arrange meeting",
            "--acts",
            json.dumps(
                [
                    {
                        "act": "ask",
                        "who": "person-23",
                        "request": "review plans",
                        "meet_place": "wanjiru-counter",
                        "meet_in": "30m",
                    }
                ]
            ),
        )
        assert prop_data is not None
        self._assert_clean_cmd("confirm", prop_data["proposal_id"], "--by-player", "Yes")

        conn = sqlite3.connect(self.save)
        try:
            real_id, real_name = conn.execute(
                "SELECT id, name FROM people WHERE opaque_ref = 'person-23'"
            ).fetchone()
            stored_summary = conn.execute("SELECT summary FROM promises WHERE id = 'prom-0001'").fetchone()[0]
        finally:
            conn.close()

        # Stored DB row uses a reference token, NOT the resident's real name!
        self.assertIn(f"[[person:{real_id}]]", stored_summary)
        self.assertNotIn(real_name, stored_summary)

        # Before meeting: every view (JSON and text) shows person-23 and never leaks real name/ID
        views_before = self._sweep_all_narrator_views()
        prom_before = views_before["promise list"][0]["promises"][0]
        self.assertEqual(prom_before["to"], "person-23")
        self.assertIn("person-23", prom_before["text"])
        self.assertNotIn(real_name, prom_before["text"])

        # Advance 30m so the appointment arrival notice fires while person-23 is still unmet
        self._assert_clean_cmd("wait", "30m", "--through")
        views_arrived = self._sweep_all_narrator_views()
        self.assertIn("person-23", views_arrived["recap"][1])
        self.assertIn("person-23", views_arrived["history"][1])

        # Now meet person-23 -> the exact same stored promise & arrival notice now render real_name!
        self._assert_clean_cmd("talk", "person-23", "--topic", "hello")
        views_after = self._sweep_all_narrator_views()
        prom_after = views_after["promise list"][0]["promises"][0]
        self.assertEqual(prom_after["to"], real_id)
        self.assertIn(real_name, prom_after["text"])
        self.assertIn(real_name, views_after["recap"][1])
        self.assertIn(real_name, views_after["history"][1])

    # ---------- Comprehensive sweep across every stored text field ----------

    def test_04_sweep_every_stored_text_field_never_leaks_unmet_people_and_resolves_when_met(self) -> None:
        """Sweep promises, contracts, offers/proposals, notices, history, recap, jobs, and estates."""
        self.start_sealed(seed=3042)

        # Find two distinct unmet living residents present at wanjiru-counter using only `look`
        look_data, _ = self._assert_clean_cmd("look")
        assert look_data is not None
        unmet_refs = [p["ref"] for p in look_data["people"] if p.get("name") is None and p.get("ref")]
        self.assertGreaterEqual(len(unmet_refs), 2, f"Expected >=2 unmet people at counter: {look_data['people']}")
        ref_a, ref_b = unmet_refs[0], unmet_refs[1]

        # 1. Stored promise (manual promise add) + pending proposal
        p_prom, _ = self._assert_clean_cmd(
            "promise", "add", "--to", ref_a, "--text", "Bring the spare seal gauge", "--due", "2d"
        )
        assert p_prom is not None
        self._assert_clean_cmd("confirm", p_prom["proposal_id"], "--by-player", "Yes")

        # 2. Stored appointment promise + arrival notice (`attempt ask`)
        p_appt, _ = self._assert_clean_cmd(
            "attempt",
            "--text",
            "book quick check-in",
            "--acts",
            json.dumps(
                [
                    {
                        "act": "ask",
                        "who": ref_b,
                        "request": "check tally",
                        "meet_place": "wanjiru-counter",
                        "meet_in": "20m",
                    }
                ]
            ),
        )
        assert p_appt is not None
        self._assert_clean_cmd("confirm", p_appt["proposal_id"], "--by-player", "Yes")

        # 3. Stored contract offer + pending proposal (offer to unmet ref_a)
        p_con, _ = self._assert_clean_cmd(
            "contract",
            "offer",
            "--with",
            ref_a,
            "--title",
            "Short supply loan",
            "--amount",
            "25",
            "--due",
            "3d",
        )
        assert p_con is not None
        self._assert_clean_cmd("confirm", p_con["proposal_id"], "--by-player", "Yes")

        # 4. Stored payment + pending proposal (pay unmet ref_a)
        p_pay, _ = self._assert_clean_cmd("pay", ref_a, "5", "--for", "tea")
        assert p_pay is not None
        self._assert_clean_cmd("confirm", p_pay["proposal_id"], "--by-player", "Yes")

        # 5. Stored heir declaration (unmet ref_b)
        p_heir, _ = self._assert_clean_cmd("heir", "name", ref_b)
        assert p_heir is not None
        self._assert_clean_cmd("confirm", p_heir["proposal_id"], "--by-player", "Yes")

        # 6. Pending unconfirmed proposals (stay in `proposals` table for `brief`/`scene`)
        self._assert_clean_cmd("pay", ref_b, "4", "--for", "noodles")
        self._assert_clean_cmd("contract", "offer", "--with", ref_b, "--title", "Pending gear advance", "--amount", "10", "--due", "2d")

        # 7. Active delivery job whose recipient is unmet (`clinic-parcel`)
        p_job, _ = self._assert_clean_cmd("job", "take", "clinic-parcel")
        assert p_job is not None
        self._assert_clean_cmd("confirm", p_job["proposal_id"], "--by-player", "Yes")

        # 8. Advance 20m so appointment arrival notice fires (stored in `events` as `notice_observed`)
        self._assert_clean_cmd("wait", "20m", "--through")

        # 9. Trigger a delayed-probate estate hold involving an unmet living declared heir:
        #    name ref_a as a resident's declared heir indirectly via Kash dying? No, keep Kash alive
        #    and kill ref_a via attempt hurt/die while ref_b is alive, or let ref_a die and check notices/history!
        #    Wait: killing ref_a is public death (deceased name is public); test delayed estate hold where
        #    Kash is still alive and inspects ledger/history/recap!
        #    Even better: check EVERY stored DB table directly for unmet living names right now!
        conn = sqlite3.connect(self.save)
        try:
            unmet_rows = conn.execute(
                """
                SELECT id, name, opaque_ref FROM people
                WHERE id != 'kash' AND status = 'alive'
                  AND id NOT IN (SELECT person_id FROM met_people WHERE player_id = 'kash')
                """
            ).fetchall()
            unmet_names = [str(r[1]) for r in unmet_rows if r[1] and " " in str(r[1])]

            stored_blobs: list[tuple[str, str]] = []
            for r in conn.execute("SELECT id, summary, note FROM promises").fetchall():
                stored_blobs.append((f"promises:{r[0]}", f"{r[1]} {r[2]}"))
            for r in conn.execute("SELECT id, summary FROM proposals").fetchall():
                stored_blobs.append((f"proposals:{r[0]}", str(r[1])))
            for r in conn.execute("SELECT id, description FROM ledger_entries").fetchall():
                stored_blobs.append((f"ledger_entries:{r[0]}", str(r[1])))
            for r in conn.execute(
                "SELECT seq, payload_json FROM events WHERE event_type = 'notice_observed'"
            ).fetchall():
                stored_blobs.append((f"notice_observed:{r[0]}", str(r[1])))

            for label, blob in stored_blobs:
                for uname in unmet_names:
                    self.assertNotIn(
                        uname,
                        blob,
                        f"Stored field {label} baked unmet living resident name {uname!r}: {blob}",
                    )

            real_b_id, real_b_name = conn.execute(
                "SELECT id, name FROM people WHERE opaque_ref = ?",
                (ref_b,),
            ).fetchone()
        finally:
            conn.close()

        # Sweep ALL narrator views (JSON + text) — zero leaks, zero unexpanded tokens!
        self._sweep_all_narrator_views()

        # Searching history by unmet real name or ID must return 0 matches!
        h_name, _ = self._assert_clean_cmd("history", "--search", real_b_name)
        assert h_name is not None
        self.assertEqual(h_name["events"], [])
        h_id, _ = self._assert_clean_cmd("history", "--search", real_b_id)
        assert h_id is not None
        self.assertEqual(h_id["events"], [])

        # Now meet ref_b via talk -> stored appointment promise, pending proposals, heir, notice, recap & history
        # must all resolve ref_b to real_b_name / real_b_id!
        self._assert_clean_cmd("talk", ref_b, "--topic", "hello")
        views_after = self._sweep_all_narrator_views()
        self.assertEqual(views_after["brief"][0]["public"]["player"]["heir"], real_b_id)
        self.assertIn(real_b_name, views_after["brief"][1])
        self.assertIn(real_b_name, views_after["recap"][1])
        self.assertIn(real_b_name, views_after["history"][1])
        self.assertIn(real_b_name, views_after["promise list"][1])

        # Now also verify estate hold ledger entry does not leak an unmet living heir's name:
        # On a fresh sealed save, Kash names unmet ref_x as declared (unregistered) heir and dies ->
        # estate is held 10 days pending probate; ledger_entries.description must store [[person:...]], not raw name.
        self.start_sealed(seed=6049)
        p_h = self.ok("heir", "name", "person-10")
        self.ok("confirm", p_h["proposal_id"], "--by-player", "Yes")
        p_die = self.ok(
            "attempt",
            "--text",
            "step into unpressurized lock",
            "--acts",
            json.dumps([{"act": "die", "who": "$player", "cause": "vacuum"}]),
        )
        self._assert_clean_cmd("confirm", p_die["proposal_id"], "--by-player", "Yes")
        conn2 = sqlite3.connect(self.save)
        try:
            hold_descs = [
                str(r[0])
                for r in conn2.execute(
                    "SELECT description FROM ledger_entries WHERE entry_type = 'estate_hold'"
                ).fetchall()
            ]
        finally:
            conn2.close()
        self.assertTrue(hold_descs, "Expected delayed probate estate_hold ledger entry")
        self.assertTrue(
            all("[[person:" in d for d in hold_descs),
            f"Expected reference tokens in estate_hold ledger descriptions: {hold_descs}",
        )
        self._sweep_all_narrator_views()

    def test_05_recast_retires_replaced_default_cast_facts_for_uncast_heirs(self) -> None:
        """Extra soak fault (seeds 7002, 7127): --recast retires replaced default-cast facts so uncast heirs do not leak."""
        self.start_sealed(seed=7002, recast=True)
        p_h, _ = self._assert_clean_cmd("heir", "name", "person-7")
        assert p_h is not None
        self._assert_clean_cmd("confirm", p_h["proposal_id"], "--by-player", "Yes")
        p_die, _ = self._assert_clean_cmd(
            "attempt",
            "--text",
            "hazard",
            "--acts",
            json.dumps([{"act": "die", "hazard": "machine"}]),
        )
        assert p_die is not None
        self._assert_clean_cmd("confirm", p_die["proposal_id"], "--by-player", "Yes")
        self._sweep_all_narrator_views()
        self._assert_clean_cmd("rebuild")


if __name__ == "__main__":
    unittest.main()
