"""Fourth review Findings 7, 9, and 12: interrupted shift completion, explicit lodging purchase, and new-arrival bunk nights."""

from __future__ import annotations

import json

from tests.regression.third_review import ReviewCase, credits, living_cost_paid


class TestFourthReviewWorkAndLodging(ReviewCase):
    def try_acts(self, acts: list[dict]) -> dict:
        return self.do("attempt", "--text", "test", "--acts", json.dumps(acts))

    # ---------- Finding 7: Interrupted work loses completion event and wage ----------

    def test_07_paused_shift_completes_and_pays_when_resumed_with_wait(self) -> None:
        """Exact Finding 7 repro: job work pauses at 08:20, then wait 150m --through must finish, pay 38, and record meal."""
        self.start()
        self.do("job", "take", "counter-shift")
        work1 = self.ok("job", "work")
        self.assertTrue(work1["paused"], work1)
        self.assertEqual(work1["minutes_worked"], 90)
        self.assertEqual(work1["minutes_remaining"], 150)

        self.wait("150m")

        ledger = self.ledger()
        self.assertEqual(ledger["balances"]["kash"], 250)
        self.assertEqual(credits(ledger, "kash").count(38), 1)

        recap = self.ok("recap")
        self.assertFalse(any("Active shift" in d for d in recap.get("doing", [])), recap)
        status = self.ok("status")
        self.assertEqual(status["jobs"], [])

        hist = self.ok("history", storyteller=True)["events"]
        meals = [e for e in hist if e["type"] == "meal_received" and e["actor"] == "kash"]
        self.assertEqual(len(meals), 1)
        self.inspect_save()

    def test_07_variant_mixed_wait_and_work_derives_attended_time_and_survives_rebuild(self) -> None:
        """Variant 7a/7c: pause at 08:20, rebuild, wait 60m (09:20 = 150m attended), then job work finishes at 10:50."""
        self.start()
        self.do("job", "take", "counter-shift")
        work1 = self.ok("job", "work")
        self.assertTrue(work1["paused"])

        # Rebuild mid-shift must preserve the scheduled completion event
        self.ok("rebuild")

        # Wait 60m at the counter -> 09:20 (150m attended, 90m remaining)
        self.wait("60m")
        st = self.ok("status")
        self.assertEqual(st["jobs"][0]["minutes_worked"], 150)
        self.assertEqual(st["jobs"][0]["minutes_remaining"], 90)

        # Resume with job work -> finishes right at 10:50 (not 11:50!) and pays 38 ONCE
        work2 = self.ok("job", "work")
        self.assertTrue(work2["completed"], work2)
        self.assertEqual(work2["time"], "2260-08-14T10:50:00Z")
        self.assertEqual(work2["pay"], 38)
        self.assertTrue(work2["meal_included"])

        ledger = self.ledger()
        self.assertEqual(ledger["balances"]["kash"], 250)
        self.assertEqual(credits(ledger, "kash").count(38), 1)
        self.inspect_save()

    def test_07_variant_leaving_after_pause_forfeits_shift_and_next_day_repeats_cleanly(self) -> None:
        """Variant 7b/7d: leaving after pause cancels scheduled completion; next day's shift still completes cleanly."""
        self.start()
        self.do("job", "take", "counter-shift")
        self.assertTrue(self.ok("job", "work")["paused"])

        # Walk away from counter -> shift forfeited; returning and waiting pays nothing
        self.ok("move", "docks-concourse")
        self.ok("move", "wanjiru-counter")
        self.wait("150m")
        self.assertEqual(self.ledger()["balances"]["kash"], 212)

        # Next morning (Day 2), take and complete a fresh shift -> pays 38 once
        self.wait("20h")
        self.do("job", "take", "counter-shift")
        res = self.ok("job", "work")
        if res.get("paused"):
            self.wait(f"{res['minutes_remaining']}m")
        led2 = self.ledger()
        self.assertEqual(led2["balances"]["kash"], 250 - living_cost_paid(led2, "kash"))
        self.assertEqual(credits(led2, "kash").count(38), 1)
        self.inspect_save()

    # ---------- Finding 9: Bunk payments vs ordinary transfers ----------

    def test_09_non_provider_night_memo_does_not_add_bunk_nights(self) -> None:
        """Exact Finding 9a repro: paying Tunde 18 for 'night shift' must leave bunk nights at 6."""
        self.start()
        self.do("pay", "tunde", "18", "--for", "night shift")
        recap = self.ok("recap")
        self.assertEqual(recap["bunk_nights_left"], 6)
        status = self.ok("status")
        self.assertEqual(status["bunk"]["nights_left"], 6)
        self.inspect_save()

    def test_09_attempt_pay_to_bunk_keeper_uses_same_lodging_operation(self) -> None:
        """Exact Finding 9b repro: paying Jorgen 36 for two bunk nights via attempt pay must yield 8 nights."""
        self.start()
        self.ok("move", "old-company-decks-3")
        self.ok("talk", "jorgen", "--topic", "hello")
        self.try_acts(
            [{"act": "pay", "to": "jorgen-maki", "amount": 36, "for": "two bunk nights"}]
        )
        recap = self.ok("recap")
        self.assertEqual(recap["bunk_nights_left"], 8)
        status = self.ok("status")
        self.assertEqual(status["bunk"]["nights_left"], 8)
        self.inspect_save()

    def test_09_variant_explicit_lodging_product_and_non_lodging_guardrails(self) -> None:
        """Variants 9a–9e: non-provider 'bunk' never adds nights; explicit product validates provider/multiples; non-lodging pay to Jorgen adds 0."""
        self.start()
        # Non-provider even with 'bunk' memo adds 0 nights
        self.do("pay", "tunde", "18", "--for", "bunk")
        self.assertEqual(self.ok("status")["bunk"]["nights_left"], 6)

        # Explicit --product lodging to a non-provider is refused
        self.refuse_commitment("pay", "tunde", "18", "--for", "bunk", "--product", "lodging")
        self.assertEqual(self.ok("status")["bunk"]["nights_left"], 6)

        self.ok("move", "old-company-decks-3")
        self.ok("talk", "jorgen", "--topic", "hello")

        # Ordinary non-lodging transfer to Jorgen (even 18 scrip or 'night shift') adds 0 nights
        self.do("pay", "jorgen-maki", "18", "--for", "borrowing a wrench")
        self.assertEqual(self.ok("status")["bunk"]["nights_left"], 6)
        self.do("pay", "jorgen-maki", "18", "--for", "night shift")
        self.assertEqual(self.ok("status")["bunk"]["nights_left"], 6)

        # Explicit --product lodging with bad multiple or mismatched --nights is refused
        self.refuse_commitment("pay", "jorgen-maki", "20", "--for", "bunk", "--product", "lodging")
        self.refuse_commitment("pay", "jorgen-maki", "36", "--for", "bunk", "--product", "lodging", "--nights", "3")
        self.assertEqual(self.ok("status")["bunk"]["nights_left"], 6)

        # Explicit lodging purchase via CLI pay adds 1 night (6 -> 7)
        self.do("pay", "jorgen-maki", "18", "--for", "one night", "--product", "lodging", "--nights", "1")
        self.assertEqual(self.ok("status")["bunk"]["nights_left"], 7)

        # Explicit lodging purchase via attempt pay adds 2 nights (7 -> 9) and survives rebuild
        self.try_acts(
            [{"act": "pay", "to": "jorgen-maki", "amount": 36, "for": "extension", "product": "lodging", "nights": 2}]
        )
        self.assertEqual(self.ok("status")["bunk"]["nights_left"], 9)
        self.ok("rebuild")
        self.assertEqual(self.ok("status")["bunk"]["nights_left"], 9)
        self.inspect_save()

    # ---------- Finding 12: New arrivals get six nights promised and zero recorded ----------

    def test_12_new_arrival_starts_with_six_bunk_nights_and_counts_down(self) -> None:
        """Exact Finding 12 repro: new arrival after death has 6 paid nights immediately and 5 after 1 day."""
        self.start()
        self.try_acts([{"act": "die", "hazard": "vacuum"}])

        pub = self.public()
        self.assertEqual(pub["player"]["id"], "new-arrival-1")
        self.assertIsNotNone(pub["player"]["bunk_paid_until"])

        recap0 = self.ok("recap")
        self.assertEqual(recap0["bunk_nights_left"], 6)
        self.assertFalse(
            any("locked" in s.lower() or "run out" in s.lower() for s in recap0["sentences"]),
            recap0["sentences"],
        )

        led0 = self.ok("ledger")
        self.assertEqual(led0["bunk"]["nights_left"], 6)
        self.assertFalse(led0["bunk"]["locked"])

        self.wait("1d")
        led1 = self.ok("ledger")
        self.assertEqual(led1["bunk"]["nights_left"], 5)
        self.assertFalse(led1["bunk"]["locked"])

        self.ok("rebuild")
        led_rebuilt = self.ok("ledger")
        self.assertEqual(led_rebuilt["bunk"]["nights_left"], 5)
        self.inspect_save()

    def test_12_variant_new_arrival_countdown_to_zero_replenish_and_second_arrival(self) -> None:
        """Variants 12a–12c: new arrival counts down 6 -> 1 (warning) -> 0 (locked), can top up, and second arrival also gets 6."""
        self.start()
        self.try_acts([{"act": "die", "hazard": "vacuum"}])
        self.assertEqual(self.public()["player"]["id"], "new-arrival-1")

        # Count down 5 days -> 1 night left with warning; 1 more day -> 0 nights locked
        self.wait("5d")
        st1 = self.ok("status")
        self.assertEqual(st1["bunk"]["nights_left"], 1)
        self.assertIn("1 paid night", (st1["bunk"]["warning"] or "").lower())

        self.wait("1d")
        st0 = self.ok("status")
        self.assertEqual(st0["bunk"]["nights_left"], 0)
        self.assertTrue(st0["bunk"]["locked"])

        # Top up 2 nights with Jorgen Maki -> unlocked, then 1d -> 1 night left
        self.ok("move", "old-company-decks-3")
        self.ok("talk", "jorgen", "--topic", "hello")
        self.do("pay", "jorgen-maki", "36", "--for", "bunk nights", "--product", "lodging")
        self.assertEqual(self.ok("status")["bunk"]["nights_left"], 2)
        self.assertFalse(self.ok("status")["bunk"]["locked"])

        self.wait("1d")
        self.assertEqual(self.ok("status")["bunk"]["nights_left"], 1)

        # Second death with no heir -> new-arrival-2 also starts with 6 nights and counts down to 5 after 1d
        self.try_acts([{"act": "die", "hazard": "vacuum"}])
        self.assertEqual(self.public()["player"]["id"], "new-arrival-2")
        self.assertEqual(self.ok("recap")["bunk_nights_left"], 6)
        self.assertFalse(self.ok("ledger")["bunk"]["locked"])

        self.wait("1d")
        self.assertEqual(self.ok("ledger")["bunk"]["nights_left"], 5)
        self.inspect_save()
