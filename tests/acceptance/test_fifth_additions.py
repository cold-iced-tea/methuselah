"""Acceptance tests for Fifth additions (docs/work-split.md):
1. Each of the three opening offers can be asked about, taken, and completed.
2. Every main person answers at least five plain newcomer questions with something other than 'nothing to add'.
3. Text output is never raw JSON.
4. A 12-week wait adds fewer than 1,000 events and finishes in under 10 seconds.
"""

from __future__ import annotations

import collections
import json
import time
import unittest
from pathlib import Path
from typing import Any

from tests.acceptance.harness import (
    REPO_ROOT,
    MethuselahTestCase,
    extract_balances,
    find_proposal_id,
    using_stub,
)

REPO_CONTENT_DIR = REPO_ROOT / "content"

MAIN_PEOPLE = (
    "adaeze-rao",
    "tunde-bhatt",
    "mirembe-castellanos",
    "ishaan-okafor",
    "wanjiru-lindqvist",
    "farid-mensah",
    "sunniva-achebe",
    "kofi-venkataraman",
    "leocadia-nwosu",
    "emeka-sorensen",
    "ines-barrow",
    "captain-oyelaran",
    "teo",
    "dov-amadi",
)

NEWCOMER_QUESTIONS = (
    "who are you",
    "what do you do here",
    "where can I find work",
    "what is this place like",
    "any news around Ceres",
)


def _load_place_graph(content_dir: Path) -> dict[str, list[str]]:
    graph: dict[str, list[str]] = {}
    for fp in sorted((content_dir / "places").glob("*.json")):
        data = json.loads(fp.read_text(encoding="utf-8"))
        graph[data["id"]] = [ex["to"] for ex in data.get("exits", [])]
    return graph


def _shortest_path(graph: dict[str, list[str]], start: str, goal: str) -> list[str]:
    if start == goal:
        return []
    q: collections.deque[tuple[str, list[str]]] = collections.deque([(start, [])])
    seen = {start}
    while q:
        node, path = q.popleft()
        for nxt in graph.get(node, []):
            if nxt in seen:
                continue
            new_path = path + [nxt]
            if nxt == goal:
                return new_path
            seen.add(nxt)
            q.append((nxt, new_path))
    raise AssertionError(f"No path from {start!r} to {goal!r} in content/places")


def _scheduled_place_from_content(person_id: str, hhmm_minutes: int, weekday: str = "tue") -> str:
    data = json.loads((REPO_CONTENT_DIR / "people" / f"{person_id}.json").read_text(encoding="utf-8"))
    for slot in data.get("schedule", []):
        if weekday not in slot.get("days", []):
            continue
        fh, fm = (int(x) for x in slot["from"].split(":"))
        th, tm = (int(x) for x in slot["to"].split(":"))
        start_m = fh * 60 + fm
        end_m = th * 60 + tm
        if start_m <= hhmm_minutes < end_m:
            return slot["place"]
    return data.get("home") or "docks-concourse"


def _parse_time_to_weekday_minutes(iso_time: str) -> tuple[str, int]:
    # Format e.g. "2260-08-14T09:00:00Z" (2260-08-14 is Tuesday)
    date_part, time_part = iso_time.split("T", 1)
    y, mo, d = (int(x) for x in date_part.split("-"))
    h, mi = (int(x) for x in time_part[:5].split(":"))
    from datetime import date

    wd = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"][date(y, mo, d).weekday()]
    return wd, h * 60 + mi
def _extract_event_count(check_data: dict[str, Any]) -> int:
    for key in ("event_count", "events_count", "total_events", "events"):
        val = check_data.get(key)
        if isinstance(val, int):
            return val
        if isinstance(val, list):
            return len(val)
    raise AssertionError(f"Could not find event count in check output: {check_data}")


def _assert_not_raw_json(testcase: unittest.TestCase, text: str, context: str) -> None:
    stripped = text.strip()
    testcase.assertTrue(stripped, f"Expected non-empty text output for {context}")
    try:
        parsed = json.loads(stripped)
    except json.JSONDecodeError:
        return
    if isinstance(parsed, (dict, list)):
        testcase.fail(f"Text output for {context} is raw JSON instead of readable prose/table:\n{stripped[:300]}")


class TestFifthAdditions(MethuselahTestCase):
    """Covers Fifth additions in docs/work-split.md against real content/."""

    def setUp(self) -> None:
        super().setUp()
        if using_stub():
            self.skipTest("Fifth additions tests target the real engine and repo content/")
        if not REPO_CONTENT_DIR.is_dir():
            self.skipTest("content/ directory not present")
        self._graph = _load_place_graph(REPO_CONTENT_DIR)

    def _walk_to(self, save: Path, target_place: str) -> None:
        cur = self.assert_ok(self.cli(save, "look"))["place"]["id"]
        for step in _shortest_path(self._graph, cur, target_place):
            res = self.cli(save, "move", step)
            if res.returncode == 2 and "closed" in (res.reason or "").lower():
                # Advance 2 hours if destination is outside opening hours and retry.
                self.assert_ok(self.cli(save, "wait", "2h", "--through"))
                res = self.cli(save, "move", step)
            self.assert_ok(res, context=f"walking to {target_place} via {step}")

    def _talk_has_real_answer(self, save: Path, person: str, topic: str) -> tuple[str, dict[str, Any]]:
        txt_res = self.cli(save, "talk", person, "--topic", topic, json_mode=False)
        self.assertEqual(txt_res.returncode, 0, f"talk text failed for {person} ({topic}): {txt_res}")
        self.assertNotIn(
            "nothing to add",
            txt_res.stdout.lower(),
            f"{person} answered 'nothing to add' to plain question {topic!r}: {txt_res.stdout!r}",
        )
        _assert_not_raw_json(self, txt_res.stdout, f"talk {person} --topic {topic!r}")

        json_res = self.cli(save, "talk", person, "--topic", topic, json_mode=True)
        data = self.assert_ok(json_res, context=f"talk json {person} ({topic})")
        return txt_res.stdout, data

    def test_opening_offer_1_counter_shift_ask_take_and_complete(self) -> None:
        """Fifth additions: Wanjiru's 4-hour counter shift (38 scrip + meal) can be asked about, taken, and completed."""
        save = self.new_game(seed=42, content_dir=REPO_CONTENT_DIR, save_name="offer-shift.db")

        # 1) Ask Wanjiru about the counter shift -> must give a real answer, not 'nothing to add'.
        self._talk_has_real_answer(save, "Wanjiru Lindqvist", "counter shift work")

        # 2) Offer must be available from minute 0 in `job list` (or `act`).
        jobs_data = self.assert_ok(self.cli(save, "job", "list"))
        avail_jobs = jobs_data.get("available") or jobs_data.get("jobs") or []
        shift_job = next(
            (j for j in avail_jobs if "counter" in json.dumps(j).lower() or "shift" in json.dumps(j).lower()),
            None,
        )
        self.assertIsNotNone(
            shift_job,
            f"Opening's 4-hour counter shift offer is missing from `job list` at start: {jobs_data}",
        )
        shift_id = shift_job["id"]

        # 3) Take the shift (propose + confirm) and complete it (4 hours -> 38 scrip paid).
        bal_before = extract_balances(self.assert_ledger_balanced(save, "before-shift"))["kash"]
        self.execute_authoritative(save, "job", "take", shift_id)
        self.assert_ok(self.cli(save, "wait", "4h", "--through"))

        bal_after = extract_balances(self.assert_ledger_balanced(save, "after-shift"))["kash"]
        self.assertEqual(
            bal_after,
            bal_before + 38,
            f"Expected +38 scrip on completing Wanjiru's 4h counter shift (before={bal_before}, after={bal_after})",
        )
        self.assertIs(self.assert_ok(self.cli(save, "check"))["ok"], True)

    def test_opening_offer_2_clinic_parcel_ask_take_and_complete(self) -> None:
        """Fifth additions: The clinic parcel (15 scrip, due by 09:00 at spinning-ward clinic) can be asked about, taken, and completed."""
        save = self.new_game(seed=42, content_dir=REPO_CONTENT_DIR, save_name="offer-parcel.db")

        # 1) Ask Wanjiru about the parcel -> real answer.
        self._talk_has_real_answer(save, "Wanjiru Lindqvist", "parcel clinic delivery")

        # 2) Parcel job must be available from minute 0.
        jobs_data = self.assert_ok(self.cli(save, "job", "list"))
        avail_jobs = jobs_data.get("available") or jobs_data.get("jobs") or []
        parcel_job = next(
            (j for j in avail_jobs if "parcel" in json.dumps(j).lower() or "clinic" in json.dumps(j).lower()),
            None,
        )
        self.assertIsNotNone(
            parcel_job,
            f"Opening's clinic parcel offer is missing from `job list` at start: {jobs_data}",
        )
        parcel_id = parcel_job["id"]

        # 3) Take the parcel, walk to clinic-spinning-ward before 09:00, and complete delivery -> +15 scrip.
        bal_before = extract_balances(self.assert_ledger_balanced(save, "before-parcel"))["kash"]
        self.execute_authoritative(save, "job", "take", parcel_id)
        self._walk_to(save, "clinic-spinning-ward")

        # If delivery needs an explicit action or talking to Sunniva, perform it.
        bal_mid = extract_balances(self.assert_ledger_balanced(save, "arrived-clinic"))["kash"]
        if bal_mid == bal_before:
            acts = self.assert_ok(self.cli(save, "act")).get("actions", [])
            deliver_act = next(
                (a for a in acts if "parcel" in json.dumps(a).lower() or "deliver" in json.dumps(a).lower()),
                None,
            )
            if deliver_act:
                self.execute_authoritative(save, "act", deliver_act["id"])
            else:
                self.assert_ok(self.cli(save, "talk", "Sunniva Achebe", "--topic", "parcel delivery"))

        bal_after = extract_balances(self.assert_ledger_balanced(save, "after-parcel"))["kash"]
        self.assertEqual(
            bal_after,
            bal_before + 15,
            f"Expected +15 scrip on delivering clinic parcel before 09:00 (before={bal_before}, after={bal_after})",
        )
        self.assertIs(self.assert_ok(self.cli(save, "check"))["ok"], True)

    def test_opening_offer_3_patient_margin_berth_ask_take_and_complete(self) -> None:
        """Fifth additions: The Patient Margin open berth (1,400 on return) can be asked about, taken, and completed."""
        save = self.new_game(seed=42, content_dir=REPO_CONTENT_DIR, save_name="offer-berth.db")

        # 1) Ask Wanjiru about the hauler berth in plain words (opening does not even name the ship yet).
        self._talk_has_real_answer(save, "Wanjiru Lindqvist", "hauler berth work")

        # 2) Walk to Berth 14 from minute 0 and locate the open berth offer in `job list` or `act`.
        self._walk_to(save, "berth-14")
        jobs_data = self.assert_ok(self.cli(save, "job", "list"))
        avail_jobs = jobs_data.get("available") or jobs_data.get("jobs") or []
        berth_job = next(
            (
                j
                for j in avail_jobs
                if any(k in json.dumps(j).lower() for k in ("patient-margin", "general-hand"))
            ),
            None,
        )
        acts = self.assert_ok(self.cli(save, "act")).get("actions", [])
        berth_act = next(
            (a for a in acts if "berth" in json.dumps(a).lower() or "sign" in json.dumps(a).lower()),
            None,
        )

        self.assertTrue(
            berth_job is not None or berth_act is not None,
            f"Opening's Patient Margin berth offer cannot be taken at Berth 14 (jobs={avail_jobs}, acts={acts})",
        )

        # 3) Take the berth (propose + confirm) and complete the voyage cycle.
        bal_before = extract_balances(self.assert_ledger_balanced(save, "before-berth"))["kash"]
        if berth_job is not None:
            self.execute_authoritative(save, "job", "take", berth_job["id"])
        else:
            self.execute_authoritative(save, "act", berth_act["id"])  # type: ignore[index]

        self.assert_ok(self.cli(save, "wait", "12w", "--through"))
        self.assert_ledger_balanced(save, "after-berth-voyage")

        # Voyage must have actually completed: either Kash returned and earned 1,400 scrip, or ship was lost and player died/switched.
        brief_after = self.assert_ok(self.cli(save, "brief"))
        player_after = brief_after["public"]["player"]
        jobs_after = self.assert_ok(self.cli(save, "job", "list"))
        still_active = [j for j in jobs_after.get("active", []) if "patient-margin" in json.dumps(j).lower()]
        if player_after["id"] == "kash":
            self.assertEqual(still_active, [], f"Patient Margin berth stayed active forever after 12w: {jobs_after}")
            bal_after = extract_balances(self.assert_ok(self.cli(save, "ledger")))["kash"]
            self.assertEqual(
                bal_after,
                bal_before + 1400,
                f"Expected +1,400 scrip on completing Patient Margin voyage (before={bal_before}, after={bal_after})",
            )
        self.assertIs(self.assert_ok(self.cli(save, "check"))["ok"], True)

    def test_every_main_person_answers_five_plain_newcomer_questions(self) -> None:
        """Fifth additions: All 14 main residents answer >= 5 plain newcomer questions with real replies."""
        save = self.new_game(seed=42, content_dir=REPO_CONTENT_DIR, save_name="main-people-talk.db")
        # Wait until 09:00 so offices/clinics/exchanges are open and residents are on daytime schedules.
        self.assert_ok(self.cli(save, "wait", "130m", "--through"))

        failures: list[str] = []
        for person_id in MAIN_PEOPLE:
            look_now = self.assert_ok(self.cli(save, "look"))
            wd, mins = _parse_time_to_weekday_minutes(look_now["time"])
            loc = _scheduled_place_from_content(person_id, mins, wd)
            self._walk_to(save, loc)

            # Re-check after travel in case walking crossed a schedule slot boundary.
            look_after = self.assert_ok(self.cli(save, "look"))
            wd2, mins2 = _parse_time_to_weekday_minutes(look_after["time"])
            loc2 = _scheduled_place_from_content(person_id, mins2, wd2)
            if loc2 != loc:
                self._walk_to(save, loc2)

            for question in NEWCOMER_QUESTIONS:
                res = self.cli(save, "talk", person_id, "--topic", question, json_mode=False)
                if res.returncode != 0:
                    failures.append(f"{person_id} ({question!r}): rc={res.returncode} out={res.stdout.strip()!r}")
                elif "nothing to add" in res.stdout.lower() or not res.stdout.strip():
                    failures.append(f"{person_id} ({question!r}): {res.stdout.strip()!r}")

        self.assertEqual(
            failures,
            [],
            f"{len(failures)}/70 main-resident newcomer question(s) returned 'nothing to add' or failed:\n- "
            + "\n- ".join(failures[:25]),
        )

    def test_text_output_is_never_raw_json(self) -> None:
        """Fifth additions: Text output (without --json) must be readable prose or tables, never raw JSON."""
        save = self.make_save_path("text-mode.db")

        # 1) `new` in text mode
        r_new = self.cli(
            save,
            "new",
            "--seed",
            "42",
            "--content",
            str(REPO_CONTENT_DIR),
            "--clock",
            "test",
            json_mode=False,
        )
        self.assertEqual(r_new.returncode, 0, r_new)
        _assert_not_raw_json(self, r_new.stdout, "new")

        # Prepare one proposal to test confirm/decline and one promise to test keep.
        p1 = find_proposal_id(self.assert_ok(self.cli(save, "pay", "Wanjiru Lindqvist", "6", "--for", "noodles")))
        self.assertIsNotNone(p1)
        p2 = find_proposal_id(self.assert_ok(self.cli(save, "pay", "Wanjiru Lindqvist", "6", "--for", "tea")))
        self.assertIsNotNone(p2)
        self.execute_authoritative(save, "promise", "add", "--to", "Wanjiru Lindqvist", "--text", "Return the bowl")
        prom_id = self.assert_ok(self.cli(save, "promise", "list"))["promises"][0]["id"]

        commands_to_check: list[tuple[str, ...]] = [
            ("help",),
            ("look",),
            ("people",),
            ("talk", "Wanjiru Lindqvist", "--topic", "work"),
            ("record", "--with", "Wanjiru Lindqvist", "--text", "Ordered noodles"),
            ("confirm", p1, "--by-player", "Yes"),  # type: ignore[arg-type]
            ("decline", p2),  # type: ignore[arg-type]
            ("job", "list"),
            ("promise", "list"),
            ("promise", "keep", prom_id),
            ("contract", "show"),
            ("act",),
            ("move", "docks-concourse"),
            ("wait", "15m", "--through"),
            ("history",),
            ("ledger",),
            ("check",),
            ("rebuild",),
            ("brief",),
            ("move", "Earth"),  # refusal (exit 2) must also be plain readable text
        ]

        raw_json_cmds: list[str] = []
        for args in commands_to_check:
            res = self.cli(save, *args, json_mode=False)
            self.assertIn(res.returncode, (0, 2), f"Unexpected fault on text command {args}: {res}")
            stripped = res.stdout.strip()
            if not stripped:
                raw_json_cmds.append(f"{' '.join(args)}: <empty stdout>")
                continue
            try:
                parsed = json.loads(stripped)
                if isinstance(parsed, (dict, list)):
                    raw_json_cmds.append(f"{' '.join(args)}: returned raw JSON ({stripped[:80]}...)")
            except json.JSONDecodeError:
                pass

        self.assertEqual(
            raw_json_cmds,
            [],
            "Commands returned raw JSON instead of readable prose/tables in text mode:\n- "
            + "\n- ".join(raw_json_cmds),
        )

    def test_12_week_wait_under_1000_events_and_under_10_seconds(self) -> None:
        """Fifth additions: A 12-week wait adds fewer than 1,000 events and finishes in under 10 seconds."""
        save = self.new_game(seed=42, content_dir=REPO_CONTENT_DIR, save_name="wait-12w-perf.db")

        before_check = self.assert_ok(self.cli(save, "check", storyteller=True), context="check before 12w wait")
        events_before = _extract_event_count(before_check)

        t0 = time.monotonic()
        wait_res = self.cli(save, "wait", "12w", "--through", timeout=60.0)
        elapsed = time.monotonic() - t0
        self.assert_ok(wait_res, context="wait 12w --through")

        after_check = self.assert_ok(self.cli(save, "check", storyteller=True), context="check after 12w wait")
        self.assertIs(after_check.get("ok"), True, f"check failed after 12w wait: {after_check}")
        events_after = _extract_event_count(after_check)
        events_added = events_after - events_before

        self.assertLess(
            events_added,
            1000,
            f"12-week wait added {events_added} events (must be < 1,000; before={events_before}, after={events_after})",
        )
        self.assertLess(
            elapsed,
            10.0,
            f"12-week wait took {elapsed:.2f}s (must finish in < 10.0s; added {events_added} events)",
        )


if __name__ == "__main__":
    unittest.main()
