"""Findings 4, 5 and 12. A small independent model of ordinary player commands."""

import random

from tests.regression.third_review import WANJIRU, ReviewCase


class TestSequences(ReviewCase):
    def test_mixed_commands_preserve_money_and_secrets_after_every_step(self):
        # Keep each run inside the opening hour, before any unrelated obligations
        # fall due. Compare every account, so balanced but unauthorized transfers fail.
        for seed in (31, 704):
            with self.subTest(seed=seed):
                self.play(seed)

    def play(self, seed):
        self.start(seed=seed)
        rng = random.Random(seed)
        self.ok("talk", "wanjiru", "--topic", "hello")
        expected = self.ledger()["balances"]
        hidden = ("pm-seal-leaking-vacuum", "pm-dov-silence-clause", "contract-pm-dov-silence",
                  "0.2 kPa", "1,700", "1700", "Dov Amadi")
        sequence = []

        def step(*args, refused=False, transfer=0):
            sequence.append(args)
            result = self.call(*args)
            context = f"seed={seed}, commands={sequence}"
            self.assert_no_hidden_leaks(result, forbidden=hidden, context=context)
            if refused:
                self.assert_refused(result, context)
            else:
                self.assert_ok(result, context)
            expected["kash"] -= transfer
            expected[WANJIRU] += transfer
            self.assertEqual(self.ledger()["balances"], expected, context)
            return result.data

        # Shuffle operations with a fixed count of refusals and repeat submissions.
        plan = ["confirm", "confirm", "decline", "overspend", "wait", "walk", "rebuild", "private"]
        rng.shuffle(plan)
        for action in plan:
            if action in ("confirm", "decline"):
                amount = rng.randint(1, 55)
                proposal = step("pay", WANJIRU, str(amount), "--for", "supplies")
                self.assertEqual(proposal["cost"]["money"], amount)
                pid = proposal["proposal_id"]
                step(action, pid, "--by-player", action, transfer=amount if action == "confirm" else 0)
                step("confirm", pid, "--by-player", "repeat", refused=True)
            elif action == "overspend":
                amount = expected["kash"] + rng.randint(1, 50)
                step("pay", WANJIRU, str(amount), "--for", "supplies", refused=True)
            elif action == "walk":
                step("move", rng.choice(("docks-concourse", "berth-14")))
                step("move", "wanjiru-counter")
            elif action == "wait":
                step("wait", f"{rng.randint(1, 20)}m")
            elif action == "rebuild":
                step("rebuild")
            else:
                step("contract", "show", "contract-pm-dov-silence", refused=True)
                step("why", "pm-seal-leaking-vacuum", refused=True)
            step(*rng.choice([("ledger",), ("brief",), ("history",), ("people",)]))
        self.inspect_save()
