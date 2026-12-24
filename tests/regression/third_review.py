"""Command-line fixtures for the third review. No engine imports or live content edits."""

from __future__ import annotations

import json
import shutil

from tests.acceptance.harness import MethuselahTestCase, REPO_ROOT

CONTENT = REPO_ROOT / "content"
SEAL = "leaking-cargo-seal"
MARGIN = "patient-margin"
HAND = "patient-margin-general-hand"
TUNDE = "tunde-bhatt"
WANJIRU = "wanjiru-lindqvist"
AMARA = "amara-ndiaye"


def pressure(after, *effects):
    return {"after": after, "if": [], "effects": list(effects)}


def death(after, who="$player"):
    return pressure(after, {"type": "person_dies", "who": who, "cause": "private medical detail"})


def credits(ledger, recipient):
    """Keep separate postings so an extra payment cannot hide behind a later debit."""
    return [
        line["delta"]
        for entry in ledger["entries"] if entry["type"] != "opening"
        for line in entry["lines"] if line["account"] == recipient and line["delta"] > 0
    ]


def living_cost_paid(ledger, account):
    """Total scrip deducted from account by engine daily living-cost postings."""
    return sum(
        -line["delta"]
        for entry in ledger["entries"] if entry["type"] == "living_costs"
        for line in entry["lines"] if line["account"] == account and line["delta"] < 0
    )


def employer_rev_received(ledger, account):
    """Total operating revenue credited to employer account from named buyer/contract sources."""
    return sum(
        line["delta"]
        for entry in ledger["entries"] if entry["type"] == "employer_revenue"
        for line in entry["lines"] if line["account"] == account and line["delta"] > 0
    )


class ReviewCase(MethuselahTestCase):
    def start(self, *pressures, seed=1, recast=False, situation=SEAL):
        self.save = self.make_save_path()
        content = CONTENT
        if pressures:
            # Exercise world events (including accidents) via the normal content loader.
            content = self.save.with_suffix(".content")
            shutil.copytree(CONTENT, content)
            path = content / "situations" / f"{situation}.json"
            template = json.loads(path.read_text())
            for i, item in enumerate(pressures):
                template["pressures"].append(dict(item, id=f"review-{i}"))
            path.write_text(json.dumps(template))
        args = ["new", "--seed", str(seed), "--content", str(content), "--clock", "test", "--player", "Kash"]
        if recast:
            args.append("--recast")
        self.ok(*args)

    def call(self, *args, **kwargs):
        return self.cli(self.save, *args, timeout=6, **kwargs)

    def ok(self, *args, **kwargs):
        return self.assert_ok(self.call(*args, **kwargs))

    def propose(self, *args):
        data = self.ok(*args)
        self.assertTrue(data.get("proposal_id"), args)
        return data

    def confirm(self, proposal):
        return self.call("confirm", proposal["proposal_id"], "--by-player", "Yes")

    def do(self, *args):
        return self.assert_ok(self.confirm(self.propose(*args)))

    def refuse_commitment(self, *args):
        """A rejected request must either fail immediately or fail on confirmation."""
        result = self.call(*args)
        if result.returncode == 0:
            proposal = self.assert_ok(result)
            self.assertIn("proposal_id", proposal)
            result = self.confirm(proposal)
        self.assert_refused(result)

    def wait(self, duration):
        return self.ok("wait", duration, "--through")

    def public(self):
        return self.ok("brief")["public"]

    def world(self):
        return self.ok("brief", storyteller=True)["storyteller_only"]

    def ledger(self):
        ledger = self.ok("ledger", storyteller=True)
        self.assertIs(ledger["balanced"], True)
        self.assertEqual(sum(ledger["balances"].values()), 0)
        for entry in ledger["entries"]:
            self.assertEqual(sum(line["delta"] for line in entry["lines"]), 0, entry)
        return ledger

    def inspect_save(self):
        check = self.ok("check", storyteller=True)
        self.assertTrue(check["ok"], check.get("errors"))

    def sign_repair_loan(self):
        # Establish the introduction in conversation before asking for evidence.
        self.ok("move", "old-company-decks-3")
        for topic in ("Wanjiru readings", "Wanjiru door"):
            self.ok("talk", "dov", "--topic", topic)
        for place in ("wanjiru-counter", "docks-concourse", "repair-yard"):
            self.ok("move", place)
        self.do("act", "ask-repair-quote")
        self.ok("move", "docks-concourse")
        self.ok("move", "wanjiru-counter")
        proposal = self.propose("act", "offer-repair-loan")
        self.assertEqual(proposal["cost"]["money"], 200)
        self.assert_ok(self.confirm(proposal))
        self.ok("move", "berth-14")
        self.do("act", "sign-loan-protect-source")
        self.assertEqual(credits(self.ledger(), "petra-solis").count(1900), 1)
