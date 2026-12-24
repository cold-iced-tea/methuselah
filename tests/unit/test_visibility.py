"""Unit and CLI visibility tests covering Findings 3, 4 (talk/tell/record/act), 7, 8, and a multi-state leak sweep."""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import re
import shutil
import unittest
from typing import Any

from methuselah.cli import main as cli_main
from methuselah.clock import DEFAULT_START_TIME
from methuselah.engine import Engine
from methuselah.knowledge import person_claims, player_visible_fact_lookup
from methuselah.operations import RefusalError, grant_claim
from tests.acceptance.harness import CLIResult, extract_balances, find_proposal_id
from tests.scratch import cleanup_scratch, make_test_scratch

REPO_ROOT = Path(__file__).resolve().parents[2]
REAL_CONTENT_DIR = REPO_ROOT / "content"
FIXTURE_CONTENT_DIR = REPO_ROOT / "tests" / "acceptance" / "fixtures" / "content"
OPAQUE_REF_RE = re.compile(r"^person-\d+$")


def _cli(save: Path, *args: str, json_mode: bool = True, storyteller: bool = False) -> CLIResult:
    argv = ["--save", str(save)]
    if json_mode:
        argv.append("--json")
    if storyteller:
        argv.append("--storyteller")
    argv.extend(str(a) for a in args)
    out_buf = io.StringIO()
    err_buf = io.StringIO()
    with redirect_stdout(out_buf), redirect_stderr(err_buf):
        rc = cli_main(argv)
    stdout = out_buf.getvalue()
    stderr = err_buf.getvalue()
    payload: dict[str, Any] | None = None
    if json_mode and stdout.strip():
        try:
            parsed = json.loads(stdout)
            if isinstance(parsed, dict):
                payload = parsed
        except json.JSONDecodeError:
            payload = None
    return CLIResult(returncode=rc, stdout=stdout, stderr=stderr, payload=payload, cmd=argv)


def _load_hidden_fact_catalog() -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for fp in sorted((REAL_CONTENT_DIR / "facts").glob("*.json")):
        data = json.loads(fp.read_text(encoding="utf-8"))
        if data.get("hidden"):
            out[data["id"]] = data
    return out


def _load_private_ship_contracts() -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for fp in sorted((REAL_CONTENT_DIR / "ships").glob("*.json")):
        ship = json.loads(fp.read_text(encoding="utf-8"))
        for c in ship.get("contracts", []):
            out[c["id"]] = c
    return out


def _load_all_situation_action_ids() -> tuple[list[str], list[str]]:
    sit_ids: list[str] = []
    act_ids: list[str] = []
    for fp in sorted((REAL_CONTENT_DIR / "situations").glob("*.json")):
        sit = json.loads(fp.read_text(encoding="utf-8"))
        sit_ids.append(sit["id"])
        for a in sit.get("actions", []):
            act_ids.append(a["id"])
    return sit_ids, act_ids


def _load_private_schedule_activities() -> list[tuple[str, str]]:
    """Return (person_id, private_activity) for all sensitive schedule slots that specify `seen_as`."""
    out: list[tuple[str, str]] = []
    for fp in sorted((REAL_CONTENT_DIR / "people").glob("*.json")):
        person = json.loads(fp.read_text(encoding="utf-8"))
        for slot in person.get("schedule", []):
            act = str(slot.get("activity") or "").strip()
            seen = str(slot.get("seen_as") or "").strip()
            if act and seen and act.lower() != seen.lower():
                out.append((person["id"], act))
    return out


# Distinctive text needles per hidden fact ID so partial paraphrasing or full-text leaks are both caught.
HIDDEN_FACT_NEEDLES: dict[str, list[str]] = {
    "dock-sale-proposal": ["patrol budget", "north berth dock concession"],
    "emeka-bot-payments": ["nine payments left", "rents out shifts in his own body"],
    "iron-lantern-thin-margin": ["320 scrip in deferred dock fees", "thin maintenance margins"],
    "kestrel4-drift-date": ["drifts outside ceres", "bankable value once protection drops"],
    "kestrel4-occupation-lapse": ["nineteen days ago", "occupation layer broken"],
    "kestrel4-ravi-default": ["1,200 scrip on his kestrel-4", "avoid seizure"],
    "leocadia-estate-frozen": ["3,800 scrip residual", "not yet signed the final release"],
    "mirembe-altered-date": ["altered one death date", "forty-eight hours"],
    "mirembe-blackmail-note": ["mismatched timestamp", "twelve-year-old death certificate"],
    "naomi-grief-reason": ["mourner's funeral", "avoids the copy out of grief"],
    "occator-machine-overrun": ["past its rated limits", "has not reported it"],
    "pm-crew-tab-unpaid": ["640 scrip", "unpaid galley tab"],
    "pm-dov-holds-readings": ["kept a recording", "pressure readings from the last voyage"],
    "pm-dov-silence-clause": ["non-disclosure clause", "silence clause"],
    "pm-inspection-pressurized": ["with the bay pressurized", "masking any vacuum leak"],
    "pm-seal-leaking-vacuum": ["0.2 kpa", "1.1 kpa", "unrepaired"],
    "pm-seal-quote-deferred": ["1,900 scrip", "deferred it until after the run"],
    "sunniva-scan-witness": ["childhood nickname", "woke in a fresh body"],
    "tunde-wants-pm-berth": ["his mother meera does not know"],
}


class VisibilityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = make_test_scratch(self.id(), "unit-visibility")
        self.hidden_facts = _load_hidden_fact_catalog()
        self.private_contracts = _load_private_ship_contracts()
        self.situation_ids, self.action_ids = _load_all_situation_action_ids()
        self.private_activities = _load_private_schedule_activities()

    def tearDown(self) -> None:
        cleanup_scratch(self.scratch)

    def _new_save(self, name: str, *, seed: int = 1) -> Path:
        save = self.scratch / name
        res = _cli(save, "new", "--seed", str(seed), "--clock", "test", "--content", str(REAL_CONTENT_DIR))
        self.assertEqual(res.returncode, 0, f"new failed: {res}")
        return save

    def _confirm(self, save: Path, prop_res: CLIResult, by_player: str = "yes") -> CLIResult:
        self.assertEqual(prop_res.returncode, 0, f"Expected proposal: {prop_res}")
        pid = find_proposal_id(prop_res.data)
        self.assertIsNotNone(pid, f"Expected proposal_id: {prop_res}")
        return _cli(save, "confirm", pid, "--by-player", by_player)  # type: ignore[arg-type]

    def _build_forbidden_tokens(
        self,
        *,
        known_fact_ids: set[str],
        extra_forbidden: list[tuple[str, str]] | None = None,
    ) -> list[tuple[str, str]]:
        """Build (label, lowercase_needle) pairs for hidden facts, private contracts, schedules, and notices."""
        tokens: list[tuple[str, str]] = []
        for fid, fdata in self.hidden_facts.items():
            if fid in known_fact_ids:
                continue
            tokens.append((f"hidden_fact_id:{fid}", fid.lower()))
            tokens.append((f"hidden_fact_stmt:{fid}", fdata["statement"].lower()))
            for needle in HIDDEN_FACT_NEEDLES.get(fid, []):
                tokens.append((f"hidden_fact_needle:{fid}", needle.lower()))
        for cid, cdata in self.private_contracts.items():
            tokens.append((f"private_contract_id:{cid}", cid.lower()))
            terms = str(cdata.get("terms", "")).strip()
            if terms:
                tokens.append((f"private_contract_terms:{cid}", terms.lower()))
        for sid in self.situation_ids:
            tokens.append((f"situation_id:{sid}", sid.lower()))
        for pid, act in self.private_activities:
            tokens.append((f"private_schedule_activity:{pid}", act.lower()))
        if extra_forbidden:
            tokens.extend(extra_forbidden)
        return tokens

    def _assert_sweep_clean(
        self,
        save: Path,
        *,
        state_label: str,
        known_fact_ids: set[str],
        present_npcs: list[str],
        extra_forbidden: list[tuple[str, str]] | None = None,
    ) -> None:
        forbidden = self._build_forbidden_tokens(
            known_fact_ids=known_fact_ids,
            extra_forbidden=extra_forbidden,
        )
        unlearned_facts = [fid for fid in sorted(self.hidden_facts) if fid not in known_fact_ids]

        # Structural Sixth Additions assertions on look, people, brief, and check BEFORE talking to anyone new
        for cmd_args in (("look",), ("people",), ("people", "--all"), ("brief",)):
            r_struct = _cli(save, *cmd_args, json_mode=True)
            self.assertEqual(r_struct.returncode, 0, r_struct)
            plist = (
                r_struct.data["public"]["people"]
                if cmd_args[0] == "brief"
                else r_struct.data.get("people", [])
            )
            for p in plist:
                self.assertNotIn("activity", p, f"[{state_label}] private activity leaked in {cmd_args}: {p}")
                self.assertTrue(p.get("seen_as"), f"[{state_label}] missing seen_as in {cmd_args}: {p}")
                self.assertRegex(
                    str(p.get("ref", "")),
                    OPAQUE_REF_RE,
                    f"[{state_label}] invalid opaque ref in {cmd_args}: {p}",
                )
                if not p.get("met"):
                    self.assertNotIn("id", p, f"[{state_label}] unmet person leaked id in {cmd_args}: {p}")

        r_chk_json = _cli(save, "check", json_mode=True)
        self.assertEqual(r_chk_json.data, {"ok": True}, f"[{state_label}] player check leaked details: {r_chk_json.data}")
        r_chk_txt = _cli(save, "check", json_mode=False)
        self.assertNotIn("event", r_chk_txt.stdout.lower(), f"[{state_label}] player check text leaked count: {r_chk_txt.stdout}")

        probes: list[tuple[str, ...]] = [
            ("help",),
            ("look",),
            ("people",),
            ("people", "--all"),
            ("brief",),
            ("ledger",),
            ("job", "list"),
            ("contract", "show"),
            ("promise", "list"),
            ("act",),
            ("history",),
            ("history", "--search", "unrepaired"),
            ("history", "--search", "silence"),
            ("history", "--search", "640"),
            ("history", "--search", "seal"),
            ("history", "--search", "altered"),
            ("history", "--search", "drift"),
            ("check",),
        ]
        # Probe every private ship contract directly (show, offer, sign)
        for cid in sorted(self.private_contracts):
            probes.append(("contract", "show", cid))
            probes.append(("contract", "offer", cid))
            probes.append(("contract", "sign", cid))
        # Probe every unlearned hidden fact via why, history --about, and tell
        for fid in unlearned_facts:
            probes.append(("why", fid))
            probes.append(("history", "--about", fid))
            if present_npcs:
                probes.append(("tell", present_npcs[0], "--fact", fid))
        # Probe unseen situation actions by ID (skip leads that could validly propose here & now)
        listed_now = {a["id"] for a in _cli(save, "act").data.get("actions", [])}
        for aid in self.action_ids:
            if aid not in listed_now:
                # Only probe actions that won't create a valid proposal at the current location
                probes.append(("act", aid))
        # Probe present NPCs with secret-fishing topics
        for npc in present_npcs:
            probes.append(("talk", npc, "--topic", "door seal silence leak vacuum audit drift"))

        for json_mode in (True, False):
            for args in probes:
                res = _cli(save, *args, json_mode=json_mode)
                self.assertIn(
                    res.returncode,
                    (0, 2),
                    f"[{state_label} json={json_mode}] unexpected fault on {args}: {res}",
                )
                # If an unpointed lead legitimately created a proposal at the right place, decline it so state stays clean
                if args[0] == "act" and len(args) > 1 and res.returncode == 0 and json_mode:
                    pid = find_proposal_id(res.data)
                    if pid:
                        _cli(save, "decline", pid)
                    continue
                if args[0] == "act" and len(args) > 1 and res.returncode == 0 and not json_mode:
                    # Clean up any proposal created in text mode
                    pending = _cli(save, "brief").data["public"].get("pending_proposals", [])
                    for pp in pending:
                        _cli(save, "decline", pp["id"])
                    continue

                haystack = res.combined_output.lower()
                for label, needle in forbidden:
                    # Do not flag the command's own echoed user argument if it wasn't leaked by engine state
                    self.assertNotIn(
                        needle,
                        haystack,
                        f"LEAK [{state_label} json={json_mode}] {label} ({needle!r}) "
                        f"found in `{args}`:\nstdout={res.stdout}\nstderr={res.stderr}",
                    )

    def test_multi_state_command_sweep_zero_hidden_leaks(self) -> None:
        """Sweep every player-facing command across 5 world states in both JSON and text modes."""
        # State 1: Fresh start at wanjiru-counter (06:50)
        save = self._new_save("sweep.db", seed=1)
        self._assert_sweep_clean(
            save,
            state_label="state1-fresh-start",
            known_fact_ids=set(),
            present_npcs=["wanjiru-lindqvist", "tunde-bhatt"],
        )

        # State 2: Walk to berth-14 and port-office (after opening at 08:00), never learning hidden facts
        self.assertEqual(_cli(save, "wait", "90m", "--through").returncode, 0)
        self.assertEqual(_cli(save, "move", "docks-concourse").returncode, 0)
        self.assertEqual(_cli(save, "move", "berth-14").returncode, 0)
        present_berth = [p["id"] for p in _cli(save, "people", storyteller=True).data["people"]]
        self._assert_sweep_clean(
            save,
            state_label="state2-berth-14",
            known_fact_ids=set(),
            present_npcs=present_berth,
        )
        self.assertEqual(_cli(save, "move", "docks-concourse").returncode, 0)
        self.assertEqual(_cli(save, "move", "port-office").returncode, 0)
        present_port = [p["id"] for p in _cli(save, "people", storyteller=True).data["people"]]
        self._assert_sweep_clean(
            save,
            state_label="state2-port-office",
            known_fact_ids=set(),
            present_npcs=present_port,
        )

        # State 3: After 4 days (pressures fired: ship departed leaking, archive box pulled, discounted share)
        self.assertEqual(_cli(save, "wait", "4d", "--through").returncode, 0)
        present_4d = [p["id"] for p in _cli(save, "people", storyteller=True).data["people"]]
        self._assert_sweep_clean(
            save,
            state_label="state3-after-4d-pressures",
            known_fact_ids=set(),
            present_npcs=present_4d,
        )

        # State 4: Fresh save where player learns ONLY pm-crew-tab-unpaid (no other hidden facts!)
        save4 = self._new_save("sweep-state4.db", seed=1)
        r_tab = _cli(save4, "talk", "wanjiru-lindqvist", "--topic", "tab")
        self.assertEqual(r_tab.returncode, 0, r_tab)
        self._assert_sweep_clean(
            save4,
            state_label="state4-learned-tab-only",
            known_fact_ids={"pm-crew-tab-unpaid"},
            present_npcs=["wanjiru-lindqvist", "tunde-bhatt"],
        )

        # State 5: Kash learns Dov's secrets (introduced via Wanjiru), meets Sunniva, dies with an UNSTATED private cause, control switches to heir Sunniva
        save5 = self._new_save("sweep-state5.db", seed=1)
        self.assertEqual(_cli(save5, "talk", "wanjiru-lindqvist", "--topic", "dov").returncode, 0)
        self.assertEqual(_cli(save5, "move", "old-company-decks-3").returncode, 0)
        self.assertEqual(self._confirm(save5, _cli(save5, "act", "talk-former-hand")).returncode, 0)
        self.assertEqual(_cli(save5, "move", "wanjiru-counter").returncode, 0)
        self.assertEqual(_cli(save5, "move", "docks-concourse").returncode, 0)
        self.assertEqual(_cli(save5, "move", "inner-rings-commons").returncode, 0)
        self.assertEqual(_cli(save5, "move", "middle-rings-plaza").returncode, 0)
        self.assertEqual(_cli(save5, "move", "clinic-spinning-ward").returncode, 0)
        self.assertEqual(_cli(save5, "talk", "sunniva-achebe", "--topic", "hello").returncode, 0)
        self.assertEqual(self._confirm(save5, _cli(save5, "heir", "name", "sunniva-achebe")).returncode, 0)
        secret_death_cause = "UNSTATED-PRIVATE-DEATH-CAUSE-919"
        self.assertEqual(
            self._confirm(
                save5,
                _cli(
                    save5,
                    "attempt",
                    "--text",
                    "Kash dies privately",
                    "--acts",
                    json.dumps([{"act": "die", "who": "$player", "cause": secret_death_cause}]),
                ),
            ).returncode,
            0,
        )
        self.assertEqual(_cli(save5, "brief").data["public"]["player"]["id"], "sunniva-achebe")
        present_sunniva = [p["id"] for p in _cli(save5, "people", storyteller=True).data["people"]]
        self._assert_sweep_clean(
            save5,
            state_label="state5-heir-after-death",
            known_fact_ids={"sunniva-scan-witness"},
            present_npcs=present_sunniva,
            extra_forbidden=[("unstated_death_cause", secret_death_cause.lower())],
        )

    def test_identical_refusals_for_hidden_and_unknown_ids(self) -> None:
        """Pre-lookup filtering: hidden/private IDs must produce identical refusals to nonexistent IDs."""
        save = self._new_save("identical-refusals.db", seed=1)

        # 1) why: hidden unlearned fact vs unknown
        self.assertEqual(
            _cli(save, "why", "pm-seal-leaking-vacuum").reason,
            _cli(save, "why", "no-such-fact-xyz").reason,
        )
        # 2) tell: hidden unlearned fact vs unknown
        self.assertEqual(
            _cli(save, "tell", "wanjiru-lindqvist", "--fact", "pm-seal-leaking-vacuum").reason,
            _cli(save, "tell", "wanjiru-lindqvist", "--fact", "no-such-fact-xyz").reason,
        )
        # 3) act: wrong-place lead, unlearned-fact action, NPC-only action vs unknown
        bogus_act = _cli(save, "act", "no-such-action-xyz")
        self.assertEqual(bogus_act.returncode, 2)
        for hidden_act in ("talk-former-hand", "offer-repair-loan", "applicant-takes-berth"):
            res = _cli(save, "act", hidden_act)
            self.assertEqual(res.returncode, 2, res)
            self.assertEqual(res.reason, bogus_act.reason, f"act {hidden_act} refusal differed")
        # 4) contract show/offer/sign: private contract vs unknown
        for sub in ("show", "offer", "sign"):
            r_priv = _cli(save, "contract", sub, "contract-pm-dov-silence")
            r_bogus = _cli(save, "contract", sub, "no-such-contract-xyz")
            self.assertEqual(r_priv.returncode, 2, r_priv)
            self.assertEqual(r_bogus.returncode, 2, r_bogus)
            self.assertEqual(r_priv.reason, r_bogus.reason, f"contract {sub} refusal differed")

    def test_finding_04_talk_tell_record_and_act_confirm_rechecks(self) -> None:
        """Finding 4: talk, tell (propose & confirm), record, and act confirm enforce living & presence."""
        save = self._new_save("finding-04.db", seed=1)

        # 1) record with absent person -> refused, and unmet absent NPC name not leaked
        r_rec_far = _cli(save, "record", "--with", "dov-amadi", "--text", "remote note")
        self.assertEqual(r_rec_far.returncode, 2, r_rec_far)
        self.assertNotIn("dov", r_rec_far.combined_output.lower())

        # 2) record with self -> refused
        self.assertEqual(_cli(save, "record", "--with", "kash", "--text", "self note").returncode, 2)

        # 3) talk with unmet absent NPC -> refused without leaking name
        r_talk_far = _cli(save, "talk", "dov-amadi", "--topic", "hello")
        self.assertEqual(r_talk_far.returncode, 2, r_talk_far)
        self.assertNotIn("dov", r_talk_far.combined_output.lower())

        # 4) Learn a fact from Tunde, propose telling Wanjiru, walk away, confirm -> refused!
        self.assertEqual(_cli(save, "talk", "tunde-bhatt", "--topic", "door").returncode, 0)
        p_tell_walk = _cli(save, "tell", "wanjiru-lindqvist", "--fact", "pm-door-inspected-clean")
        self.assertEqual(p_tell_walk.returncode, 0, p_tell_walk)
        pid_walk = find_proposal_id(p_tell_walk.data)
        self.assertEqual(_cli(save, "move", "docks-concourse").returncode, 0)
        r_conf_walk = _cli(save, "confirm", pid_walk, "--by-player", "from afar")  # type: ignore[arg-type]
        self.assertEqual(r_conf_walk.returncode, 2, f"Confirmed tell after walking away: {r_conf_walk}")

        # Walk back, propose telling Tunde, kill Tunde, confirm -> refused! Also record/talk dead Tunde -> refused!
        self.assertEqual(_cli(save, "move", "wanjiru-counter").returncode, 0)
        p_tell_dead = _cli(save, "tell", "tunde-bhatt", "--fact", "pm-door-inspected-clean")
        self.assertEqual(p_tell_dead.returncode, 0, p_tell_dead)
        pid_dead = find_proposal_id(p_tell_dead.data)
        self.assertEqual(
            self._confirm(
                save,
                _cli(
                    save,
                    "attempt",
                    "--text",
                    "Tunde dies",
                    "--acts",
                    json.dumps([{"act": "die", "who": "tunde-bhatt", "cause": "accident"}]),
                ),
            ).returncode,
            0,
        )
        self.assertEqual(_cli(save, "confirm", pid_dead, "--by-player", "tell dead").returncode, 2)  # type: ignore[arg-type]
        self.assertEqual(_cli(save, "record", "--with", "tunde-bhatt", "--text", "dead note").returncode, 2)
        self.assertEqual(_cli(save, "talk", "tunde-bhatt", "--topic", "hello").returncode, 2)

        # 5) Point lead at Wanjiru's counter, propose act check-counter-slate, walk away, confirm -> refused!
        self.assertEqual(_cli(save, "talk", "wanjiru-lindqvist", "--topic", "dov").returncode, 0)
        p_act = _cli(save, "act", "check-counter-slate")
        self.assertEqual(p_act.returncode, 0, p_act)
        pid_act = find_proposal_id(p_act.data)
        self.assertEqual(_cli(save, "move", "docks-concourse").returncode, 0)
        self.assertEqual(_cli(save, "confirm", pid_act, "--by-player", "from afar").returncode, 2)  # type: ignore[arg-type]

    def test_finding_07_belief_relay_and_privacy_changes(self) -> None:
        """Finding 7: repeating relays teller's own belief; privacy changes on same source are kept."""
        save = self._new_save("finding-07.db", seed=1)

        # 1) CLI false belief relay: Tunde believes false fact True -> Kash hears -> Kash tells Wanjiru
        self.assertEqual(_cli(save, "talk", "tunde-bhatt", "--topic", "door").returncode, 0)
        kash_belief = _cli(save, "why", "pm-door-inspected-clean").data["chain"][-1]["belief"]
        self.assertFalse(kash_belief.startswith("Believes false:"))

        self.assertEqual(
            self._confirm(save, _cli(save, "tell", "wanjiru-lindqvist", "--fact", "pm-door-inspected-clean")).returncode,
            0,
        )
        st_why = _cli(save, "why", "pm-door-inspected-clean", storyteller=True).data
        w_claims = [c for c in st_why["claims_by_person"]["wanjiru-lindqvist"] if c["source_person"] == "kash"]
        self.assertEqual(len(w_claims), 1)
        self.assertFalse(w_claims[0]["belief"].startswith("Believes false:"))
        self.assertIn("door passed inspection", w_claims[0]["belief"].lower())
        self.assertNotIn("tunde", w_claims[0]["belief"].lower())

        # 2) Direct grant_claim(told_by:..., belief=None) also relays speaker's belief & preserves privacy changes
        with Engine(save) as eng:
            with eng._write_tx():
                # Grant claim to Kash from Dov with keep_source_private=False first
                grant_claim(
                    eng.conn,
                    eng.log,
                    sim_time=DEFAULT_START_TIME,
                    person_id="kash",
                    fact_id="pm-seal-leaking-vacuum",
                    source_type="told_by:dov-amadi",
                    belief=True,
                    keep_source_private=False,
                )
                # Then update SAME source to keep_source_private=True -> must NOT be dropped!
                ev_priv = grant_claim(
                    eng.conn,
                    eng.log,
                    sim_time=DEFAULT_START_TIME,
                    person_id="kash",
                    fact_id="pm-seal-leaking-vacuum",
                    source_type="told_by:dov-amadi",
                    belief=True,
                    keep_source_private=True,
                )
                self.assertIsNotNone(ev_priv, "Privacy change False -> True was dropped!")
                claims = person_claims(eng.conn, "kash", "pm-seal-leaking-vacuum")
                self.assertEqual(len(claims), 2)
                self.assertTrue(claims[-1]["keep_source_private"])

            # Now player-safe lookup, why, and brief must mask Dov as 'private source'!
            lookup = player_visible_fact_lookup(eng.conn, "kash", "pm-seal-leaking-vacuum")
            self.assertIsNotNone(lookup)
            self.assertEqual(lookup["source"], "private source")  # type: ignore[index]
            why_priv = eng.why("pm-seal-leaking-vacuum")
            self.assertNotIn("dov", json.dumps(why_priv).lower())
            brief_priv = eng.brief()["public"]
            for kf in brief_priv["known_facts"]:
                if kf["fact"] == "pm-seal-leaking-vacuum":
                    self.assertEqual(kf["source"], "private source")

            # Also verify grant_claim(source_type='told_by:tunde-bhatt', belief=None) relays Tunde's True belief
            with eng._write_tx():
                grant_claim(
                    eng.conn,
                    eng.log,
                    sim_time=DEFAULT_START_TIME,
                    person_id="amara-ndiaye",
                    fact_id="pm-door-inspected-clean",
                    source_type="told_by:tunde-bhatt",
                    belief=None,
                )
                amara_claims = person_claims(eng.conn, "amara-ndiaye", "pm-door-inspected-clean")
                self.assertEqual(len(amara_claims), 1)
                self.assertIs(amara_claims[0]["belief_bool"], True)
                self.assertIs(amara_claims[0]["is_accurate"], False)

    def test_finding_08_post_death_heir_scoping(self) -> None:
        """Finding 8: after death, heir only sees conversations/promises/money/contracts they participated in."""
        save = self._new_save("finding-08.db", seed=1)

        # Kash records a private note with Wanjiru, makes promises to Wanjiru and Sunniva, pays Wanjiru, offers contract.
        self.assertEqual(
            _cli(save, "record", "--with", "wanjiru-lindqvist", "--text", "KASH-WANJIRU-SECRET-777").returncode,
            0,
        )
        self.assertEqual(
            self._confirm(save, _cli(save, "promise", "add", "--to", "wanjiru-lindqvist", "--text", "KASH-PROM-WANJIRU")).returncode,
            0,
        )
        self.assertEqual(
            self._confirm(save, _cli(save, "pay", "wanjiru-lindqvist", "6", "--for", "KASH-NOODLES-777")).returncode,
            0,
        )

        # Walk to clinic, meet Sunniva, make a promise to her, and record one conversation WITH Sunniva so Sunniva IS a participant in those.
        self.assertEqual(_cli(save, "wait", "15m", "--through").returncode, 0)
        self.assertEqual(_cli(save, "move", "docks-concourse").returncode, 0)
        self.assertEqual(_cli(save, "move", "inner-rings-commons").returncode, 0)
        self.assertEqual(_cli(save, "move", "middle-rings-plaza").returncode, 0)
        self.assertEqual(_cli(save, "move", "clinic-spinning-ward").returncode, 0)
        self.assertEqual(
            self._confirm(save, _cli(save, "promise", "add", "--to", "sunniva-achebe", "--text", "KASH-PROM-SUNNIVA")).returncode,
            0,
        )
        kash_promises = _cli(save, "promise", "list").data["promises"]
        p_wanjiru = next(p["id"] for p in kash_promises if p.get("text", p.get("summary")) == "KASH-PROM-WANJIRU")
        p_sunniva = next(p["id"] for p in kash_promises if p.get("text", p.get("summary")) == "KASH-PROM-SUNNIVA")
        self.assertEqual(
            _cli(save, "record", "--with", "sunniva-achebe", "--text", "SHARED-WITH-SUNNIVA-777").returncode,
            0,
        )
        self.assertEqual(self._confirm(save, _cli(save, "heir", "name", "sunniva-achebe")).returncode, 0)

        # Kash dies -> control passes to Sunniva.
        self.assertEqual(
            self._confirm(
                save,
                _cli(
                    save,
                    "attempt",
                    "--text",
                    "Kash dies",
                    "--acts",
                    json.dumps([{"act": "die", "who": "$player", "cause": "airlock"}]),
                ),
            ).returncode,
            0,
        )
        self.assertEqual(_cli(save, "brief").data["public"]["player"]["id"], "sunniva-achebe")

        # Sunniva must NOT see Kash's private note or noodles payment with Wanjiru
        hist_all = _cli(save, "history").stdout
        self.assertNotIn("KASH-WANJIRU-SECRET-777", hist_all)
        self.assertNotIn("KASH-NOODLES-777", hist_all)
        self.assertNotIn("KASH-PROM-WANJIRU", hist_all)

        # Sunniva CAN see the conversation she actually participated in!
        self.assertIn("SHARED-WITH-SUNNIVA-777", _cli(save, "history", "--search", "SHARED-WITH-SUNNIVA-777").stdout)

        # Sunniva must NOT see Kash's promise to Wanjiru in promise list or brief
        sun_proms = _cli(save, "promise", "list").data["promises"]
        sun_prom_ids = {p["id"] for p in sun_proms}
        self.assertNotIn(p_wanjiru, sun_prom_ids)
        self.assertIn(p_sunniva, sun_prom_ids)  # Sunniva is the promisee

        # Sunniva cannot keep or break EITHER of Kash's promises (she is not the promiser)
        bogus_keep = _cli(save, "promise", "keep", "prom-9999")
        for pid in (p_wanjiru, p_sunniva):
            rk = _cli(save, "promise", "keep", pid)
            rb = _cli(save, "promise", "break", pid)
            self.assertEqual(rk.returncode, 2, rk)
            self.assertEqual(rb.returncode, 2, rb)
            self.assertEqual(rk.reason, bogus_keep.reason)

        # Sunniva's ledger shows her own balance and delayed estate hold, NOT Kash's noodles or NPC accounts
        sun_ledger = _cli(save, "ledger").data
        sun_bals = extract_balances(sun_ledger)
        self.assertIn("sunniva-achebe", sun_bals)
        self.assertIn("hold:estate-kash", sun_bals)
        self.assertNotIn("wanjiru-lindqvist", sun_bals)
        self.assertNotIn("kash", sun_bals)
        self.assertNotIn("KASH-NOODLES-777", json.dumps(sun_ledger))

    def test_ledger_and_people_scoping(self) -> None:
        """Player-safe ledger shows only own account/opening share; people --all shows only present or met."""
        save = self._new_save("scoping.db", seed=1)

        # Player-safe ledger
        p_led = _cli(save, "ledger").data
        self.assertEqual(set(p_led["balances"].keys()), {"kash"})
        self.assertEqual(p_led["balances"]["kash"], 212)
        self.assertEqual(p_led["total_debits"], 212)
        self.assertEqual(p_led["total_credits"], 212)
        self.assertTrue(p_led["balanced"])
        self.assertNotIn("27072", json.dumps(p_led))
        self.assertNotIn("wanjiru-lindqvist", json.dumps(p_led))

        # Storyteller ledger sees full world
        st_led = _cli(save, "ledger", storyteller=True).data
        self.assertIn("wanjiru-lindqvist", st_led["balances"])
        self.assertIn("mirembe-castellanos", st_led["balances"])
        self.assertTrue(st_led["balanced"])

        # people --all before meeting anyone shows ONLY people currently here (using opaque refs!)
        all_ppl = _cli(save, "people", "--all").data["people"]
        all_refs = {p["ref"] for p in all_ppl}
        here_refs = {p["ref"] for p in _cli(save, "people").data["people"]}
        self.assertEqual(all_refs, here_refs)
        for p in all_ppl:
            self.assertNotIn("id", p)
            self.assertNotIn("activity", p)
            self.assertRegex(p["ref"], OPAQUE_REF_RE)

        # After talking to Wanjiru and walking away, Wanjiru remains in people --all with id + seen_as='elsewhere'
        self.assertEqual(_cli(save, "talk", "wanjiru-lindqvist", "--topic", "hello").returncode, 0)
        self.assertEqual(_cli(save, "move", "docks-concourse").returncode, 0)
        all_after = {p["id"]: p for p in _cli(save, "people", "--all").data["people"] if "id" in p}
        self.assertIn("wanjiru-lindqvist", all_after)
        self.assertEqual(all_after["wanjiru-lindqvist"]["seen_as"], "elsewhere")
        self.assertNotIn("activity", all_after["wanjiru-lindqvist"])

    def test_sixth_seen_as_and_fallback_never_leak_private_activity(self) -> None:
        """Sixth additions: look/people/talk show seen_as or job/neutral fallback, never private activity."""
        save = self._new_save("sixth-seen-as.db", seed=1)

        # 1) Content with seen_as: Wanjiru at 06:50 shows seen_as, NOT private 'Running the noodle counter and credit slate'
        look_data = _cli(save, "look").data
        people_blob = json.dumps(look_data["people"]).lower()
        self.assertIn("serving bowls behind the kettle", people_blob)
        self.assertNotIn("credit slate", people_blob)
        self.assertNotIn("running the noodle counter and credit slate", json.dumps(look_data).lower())

        # Storyteller look DOES still include private activity
        st_look = _cli(save, "look", storyteller=True).data
        self.assertIn("credit slate", json.dumps(st_look).lower())

        # 2) Move to Port Office at 08:30: Meera Bhatt must NOT leak 'telemetry gaps'
        self.assertEqual(_cli(save, "wait", "100m", "--through").returncode, 0)
        self.assertEqual(_cli(save, "move", "docks-concourse").returncode, 0)
        self.assertEqual(_cli(save, "move", "port-office").returncode, 0)
        port_look = _cli(save, "look").data
        self.assertNotIn("telemetry gaps", json.dumps(port_look).lower())

        # 3) Fallback test: schedule entry WITHOUT seen_as falls back to job/neutral phrase, NEVER private activity
        custom_content = self.scratch / "fallback-content"
        (custom_content / "places").mkdir(parents=True)
        (custom_content / "people").mkdir(parents=True)
        (custom_content / "facts").mkdir(parents=True)
        (custom_content / "places" / "dock.json").write_text(
            json.dumps({"id": "dock", "name": "Dock", "description": "A dock.", "exits": []}),
            encoding="utf-8",
        )
        (custom_content / "people" / "npc-secret.json").write_text(
            json.dumps(
                {
                    "id": "npc-secret",
                    "name": "Secret Clerk",
                    "age": 35,
                    "home": "dock",
                    "job": {"title": "Dock clerk", "place": "dock", "pay": 50},
                    "appearance": "A quiet clerk in grey coveralls.",
                    "schedule": [
                        {
                            "days": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"],
                            "from": "00:00",
                            "to": "24:00",
                            "place": "dock",
                            "activity": "SECRET-FORBIDDEN-ACTIVITY-777",
                        }
                    ],
                    "knows": [],
                }
            ),
            encoding="utf-8",
        )
        fb_save = self.scratch / "fallback.db"
        self.assertEqual(
            _cli(fb_save, "new", "--seed", "1", "--clock", "test", "--content", str(custom_content)).returncode,
            0,
        )
        for cmd in (("look",), ("people",), ("brief",)):
            r = _cli(fb_save, *cmd)
            self.assertNotIn("secret-forbidden-activity-777", r.stdout.lower())
        p_view = _cli(fb_save, "look").data["people"][0]
        self.assertEqual(p_view["seen_as"], "at work (dock clerk)")
        self.assertNotIn("activity", p_view)

    def test_sixth_opaque_refs_stable_across_save_and_accepted_by_commands(self) -> None:
        """Sixth additions: unmet people get stable opaque ref in place of id; commands accept it."""
        save = self._new_save("sixth-refs.db", seed=1)

        look0 = _cli(save, "look").data
        wanjiru = next(p for p in look0["people"] if "watchful woman" in p["display"].lower())
        tunde = next(p for p in look0["people"] if "wiry" in p["display"].lower() or "loader" in p["display"].lower())
        self.assertNotIn("id", wanjiru)
        self.assertNotIn("id", tunde)
        w_ref = wanjiru["ref"]
        t_ref = tunde["ref"]
        self.assertRegex(w_ref, OPAQUE_REF_RE)
        self.assertRegex(t_ref, OPAQUE_REF_RE)
        self.assertNotEqual(w_ref, t_ref)

        # Stable across rebuild and wait
        self.assertEqual(_cli(save, "rebuild").returncode, 0)
        self.assertEqual(_cli(save, "wait", "10m", "--through").returncode, 0)
        look1 = _cli(save, "look").data
        w1 = next(p for p in look1["people"] if p["ref"] == w_ref)
        self.assertNotIn("id", w1)

        # Commands accept opaque ref: record, pay, talk
        r_rec = _cli(save, "record", "--with", w_ref, "--text", "Spoke with the woman at the counter")
        self.assertEqual(r_rec.returncode, 0, r_rec)
        self.assertEqual(r_rec.data["with"], w_ref)
        self.assertNotIn("wanjiru-lindqvist", r_rec.stdout.lower())
        rec_events = [
            e for e in _cli(save, "history").data["events"] if e["type"] == "transcript_recorded"
        ]
        self.assertEqual(len(rec_events), 1)
        self.assertEqual(rec_events[0]["payload"]["with_person_id"], w_ref)
        self.assertNotIn("wanjiru-lindqvist", json.dumps(rec_events).lower())

        r_pay_prop = _cli(save, "pay", w_ref, "6", "--for", "noodles")
        self.assertEqual(r_pay_prop.returncode, 0, r_pay_prop)
        self.assertNotIn("wanjiru", r_pay_prop.stdout.lower())
        self.assertEqual(self._confirm(save, r_pay_prop).returncode, 0)

        # Talking via opaque ref introduces them -> subsequent look exposes id AND preserves same ref
        r_talk = _cli(save, "talk", w_ref, "--topic", "work")
        self.assertEqual(r_talk.returncode, 0, r_talk)
        self.assertEqual(r_talk.data["person"]["id"], "wanjiru-lindqvist")
        self.assertEqual(r_talk.data["person"]["ref"], w_ref)

        look2 = _cli(save, "look").data
        w2 = next(p for p in look2["people"] if p["ref"] == w_ref)
        self.assertEqual(w2["id"], "wanjiru-lindqvist")
        self.assertTrue(w2["met"])

        # Opaque ref for an unmet stranger does NOT allow remote payment from another room
        self.assertEqual(_cli(save, "move", "docks-concourse").returncode, 0)
        self.assertEqual(_cli(save, "pay", t_ref, "5", "--for", "remote-unmet").returncode, 2)

    def test_sixth_joint_loan_hides_colender_amounts(self) -> None:
        """Sixth additions: joint loans show total and player's own share, never co-lenders' amounts."""
        # Path A: fixture margin-seal-loan (contract offer -> cancel)
        save_a = self.scratch / "sixth-joint-a.db"
        self.assertEqual(
            _cli(save_a, "new", "--seed", "42", "--clock", "test", "--content", str(FIXTURE_CONTENT_DIR)).returncode,
            0,
        )
        self.assertEqual(self._confirm(save_a, _cli(save_a, "contract", "offer", "margin-seal-loan")).returncode, 0)

        c_show = _cli(save_a, "contract", "show", "margin-seal-loan").data["contract"]
        self.assertEqual(c_show["amount"], 1900)
        self.assertEqual(c_show["hold_balance"], 1900)
        self.assertEqual(c_show["your_share"], 200)
        self.assertNotIn("1700", json.dumps(c_show))

        p_led = _cli(save_a, "ledger").data
        self.assertEqual(p_led["balances"]["kash"], 12)
        self.assertEqual(p_led["balances"]["hold:margin-seal-loan"], 1900)
        self.assertTrue(p_led["balanced"])
        self.assertNotIn("1700", json.dumps(p_led))
        self.assertNotIn("1700", _cli(save_a, "history").stdout)

        # Storyteller CAN see Wanjiru's 1,700 share
        st_led = _cli(save_a, "ledger", storyteller=True).data
        self.assertIn("1700", json.dumps(st_led))

        # Path B: real content `act offer-repair-loan` (two separate money_transfer effects) -> cancel
        save_b = self._new_save("sixth-joint-b.db", seed=1)
        self.assertEqual(_cli(save_b, "talk", "wanjiru-lindqvist", "--topic", "dov").returncode, 0)
        self.assertEqual(_cli(save_b, "move", "old-company-decks-3").returncode, 0)
        self.assertEqual(self._confirm(save_b, _cli(save_b, "act", "talk-former-hand")).returncode, 0)
        self.assertEqual(_cli(save_b, "move", "wanjiru-counter").returncode, 0)
        self.assertEqual(_cli(save_b, "move", "docks-concourse").returncode, 0)
        self.assertEqual(_cli(save_b, "wait", "15m", "--through").returncode, 0)
        self.assertEqual(_cli(save_b, "move", "repair-yard").returncode, 0)
        self.assertEqual(self._confirm(save_b, _cli(save_b, "act", "ask-repair-quote")).returncode, 0)
        self.assertEqual(_cli(save_b, "move", "docks-concourse").returncode, 0)
        self.assertEqual(_cli(save_b, "move", "wanjiru-counter").returncode, 0)
        self.assertEqual(self._confirm(save_b, _cli(save_b, "act", "offer-repair-loan")).returncode, 0)

        c_b = _cli(save_b, "contract", "show", "contract-patient-margin-repair-loan").data["contract"]
        self.assertEqual(c_b["amount"], 1900)
        self.assertEqual(c_b["hold_balance"], 1900)
        self.assertEqual(c_b["your_share"], 200)
        self.assertNotIn("1700", json.dumps(c_b))

        led_b = _cli(save_b, "ledger").data
        self.assertEqual(led_b["balances"]["kash"], 12)
        self.assertEqual(led_b["balances"]["hold:contract-patient-margin-repair-loan"], 1900)
        self.assertTrue(led_b["balanced"])
        self.assertNotIn("1700", json.dumps(led_b))
        self.assertNotIn("1700", _cli(save_b, "history").stdout)

        # Cancel repair loan -> still hides Wanjiru's 1,700 refund!
        self.assertEqual(self._confirm(save_b, _cli(save_b, "act", "cancel-repair-loan")).returncode, 0)
        self.assertNotIn("1700", _cli(save_b, "ledger").stdout)
        self.assertNotIn("1700", _cli(save_b, "history").stdout)
        self.assertEqual(_cli(save_b, "ledger").data["balances"]["kash"], 212)

    def test_sixth_death_notices_and_player_check(self) -> None:
        """Sixth additions: death posts public notice (cause only if officially stated); check gives ok only."""
        # Case A: Unstated private cause -> notice has name and date ONLY
        save_a = self._new_save("sixth-death-private.db", seed=1)
        self.assertEqual(_cli(save_a, "move", "docks-concourse").returncode, 0)
        self.assertEqual(_cli(save_a, "move", "inner-rings-commons").returncode, 0)
        self.assertEqual(_cli(save_a, "move", "middle-rings-plaza").returncode, 0)
        self.assertEqual(_cli(save_a, "move", "clinic-spinning-ward").returncode, 0)
        self.assertEqual(_cli(save_a, "talk", "sunniva-achebe", "--topic", "hello").returncode, 0)
        self.assertEqual(self._confirm(save_a, _cli(save_a, "heir", "name", "sunniva-achebe")).returncode, 0)
        self.assertEqual(
            self._confirm(
                save_a,
                _cli(
                    save_a,
                    "attempt",
                    "--text",
                    "Secret murder",
                    "--acts",
                    json.dumps([{"act": "die", "who": "$player", "cause": "SECRET-POISON-555"}]),
                ),
            ).returncode,
            0,
        )
        # Heir Sunniva sees death notice (name + date) in brief and history, NEVER SECRET-POISON-555
        b_pub = _cli(save_a, "brief").stdout
        h_pub = _cli(save_a, "history").stdout
        self.assertIn("Kash died on 2260-08-14.", b_pub)
        self.assertNotIn("SECRET-POISON-555", b_pub)
        self.assertNotIn("SECRET-POISON-555", h_pub)
        # Storyteller history DOES show the private cause
        self.assertIn("SECRET-POISON-555", _cli(save_a, "history", storyteller=True).stdout)

        # Case B: Officially stated cause -> notice includes official cause
        save_b = self._new_save("sixth-death-official.db", seed=1)
        self.assertEqual(
            self._confirm(
                save_b,
                _cli(
                    save_b,
                    "attempt",
                    "--text",
                    "Official decompression",
                    "--acts",
                    json.dumps(
                        [
                            {
                                "act": "die",
                                "who": "tunde-bhatt",
                                "cause": "airlock decompression",
                                "official_cause": "airlock decompression",
                            }
                        ]
                    ),
                ),
            ).returncode,
            0,
        )
        b_b = _cli(save_b, "brief").stdout
        self.assertIn("Tunde Bhatt died on 2260-08-14 (cause: airlock decompression).", b_b)
        h_b = _cli(save_b, "history", "--search", "airlock decompression").data
        self.assertTrue(h_b["events"])

        # Case C: check (player vs --storyteller)
        chk_player = _cli(save_b, "check").data
        self.assertEqual(chk_player, {"ok": True})
        chk_txt = _cli(save_b, "check", json_mode=False).stdout.strip()
        self.assertEqual(chk_txt, "Integrity check: OK")

        chk_st = _cli(save_b, "check", storyteller=True).data
        self.assertTrue(chk_st["ok"])
        self.assertIn("event_count", chk_st)
        self.assertIn("checks", chk_st)
        self.assertIn("errors", chk_st)

    def test_part_d_one_door_out_refs_balances_death_disclosure_and_privacy(self) -> None:
        """Eighth additions Part D (Findings 12, 13, 15): one door out, one disclosure rule, canonical privacy."""
        save = self._new_save("part-d.db", seed=1)

        # 1. Oversized transfer from another resident must NOT leak their exact 1,700 balance
        with Engine(save) as eng:
            from methuselah.operations import RefusalError, transfer_money
            with self.assertRaises(RefusalError) as ctx_bal:
                with eng._write_tx():
                    transfer_money(
                        eng.conn,
                        eng.log,
                        sim_time=eng._current_time(),
                        from_account="wanjiru-lindqvist",
                        to_account="kash",
                        amount=2000,
                        description="test",
                    )
            self.assertNotIn("1700", str(ctx_bal.exception))
            self.assertNotIn("1,700", str(ctx_bal.exception))

        # 2. Death via attempt --acts returns public death notice ONLY (no unofficial cause or 145 estate)
        r_die = self._confirm(
            save,
            _cli(
                save,
                "attempt",
                "--text",
                "tunde fatal accident",
                "--acts",
                json.dumps([{"act": "die", "who": "tunde-bhatt", "cause": "SECRET-MEDICAL-991"}]),
            ),
        )
        self.assertEqual(r_die.returncode, 0, r_die)
        self.assertNotIn("SECRET-MEDICAL-991", r_die.combined_output)
        self.assertNotIn("estate_remainder", r_die.combined_output)
        self.assertNotIn("145", r_die.combined_output)

        # 3. Unmet person paid via ref stays opaque in confirm, ledger, and history
        people_st = _cli(save, "people", "--all", storyteller=True).data["people"]
        amara_ref = next(p["ref"] for p in people_st if p["id"] == "amara-ndiaye")
        dov_ref = next(p["ref"] for p in people_st if p["id"] == "dov-amadi")
        r_pay = self._confirm(save, _cli(save, "pay", amara_ref, "1", "--for", "tea"))
        self.assertEqual(r_pay.returncode, 0, r_pay)
        for out_res in (r_pay, _cli(save, "ledger"), _cli(save, "history"), _cli(save, "job", "list")):
            self.assertNotIn("amara-ndiaye", out_res.combined_output.lower())
            self.assertNotIn("amara ndiaye", out_res.combined_output.lower())

        # 4. Guessing unseen absent person ref is refused without revealing Dov
        for cmd in (("pay", dov_ref, "1", "--for", "x"), ("heir", "name", dov_ref), ("talk", dov_ref, "--topic", "hi")):
            r_guess = _cli(save, *cmd)
            self.assertEqual(r_guess.returncode, 2, r_guess)
            self.assertNotIn("dov", r_guess.combined_output.lower())

        # 5. Unified disclosure: cold `act talk-former-hand` refuses, then Wanjiru intro opens it
        self.assertEqual(_cli(save, "move", "old-company-decks-3").returncode, 0)
        r_cold_act = _cli(save, "act", "talk-former-hand")
        self.assertEqual(r_cold_act.returncode, 2, r_cold_act)
        self.assertEqual(_cli(save, "why", "pm-seal-leaking-vacuum").returncode, 2)
        self.assertEqual(_cli(save, "talk", "dov-amadi", "--topic", "Wanjiru door").returncode, 0)
        self.assertEqual(_cli(save, "why", "pm-seal-leaking-vacuum").returncode, 0)

    def test_seventh_review_finding_05_views_load_once_and_slice_before_projecting(self) -> None:
        """Finding 5: view_history, view_scene, and build_recap load projection metadata once per call and slice before projecting."""
        from unittest import mock
        import methuselah.recap as recap_mod
        import methuselah.visibility as vis_mod

        save = self._new_save("finding-05-speed.db", seed=1)
        with Engine(save) as eng:
            for _ in range(15):
                eng.move("docks-concourse")
                eng.move("wanjiru-counter")

            # 1) view_history(limit=5) slices BEFORE projecting and parses bundle at most once
            orig_ref_map = vis_mod._authored_referred_as_map
            orig_proj = vis_mod.project_output_for_viewer
            ref_calls = 0
            proj_calls = 0

            def count_ref(c):
                nonlocal ref_calls
                ref_calls += 1
                return orig_ref_map(c)

            def count_proj(*args, **kwargs):
                nonlocal proj_calls
                proj_calls += 1
                return orig_proj(*args, **kwargs)

            with (
                mock.patch.object(vis_mod, "_authored_referred_as_map", side_effect=count_ref),
                mock.patch.object(vis_mod, "project_output_for_viewer", side_effect=count_proj),
            ):
                hist = vis_mod.view_history(eng.conn, "kash", limit=5)
            self.assertEqual(len(hist["events"]), 5)
            self.assertEqual(ref_calls, 1)
            self.assertEqual(proj_calls, 5)

            # 2) view_scene parses referred_as at most once per call
            ref_calls = 0
            prow = eng.conn.execute("SELECT * FROM people WHERE id = 'kash'").fetchone()
            with mock.patch.object(vis_mod, "_authored_referred_as_map", side_effect=count_ref):
                vis_mod.view_scene(eng.conn, prow, eng._current_time(), eng._game_minute())
            self.assertLessEqual(ref_calls, 1)

            # 3) build_recap parses referred_as at most once per call
            ref_calls = 0
            with mock.patch.object(vis_mod, "_authored_referred_as_map", side_effect=count_ref):
                recap_mod.build_recap(eng.conn, "kash")
            self.assertLessEqual(ref_calls, 1)

    def test_available_here_catalog_and_safe_payment_routing(self) -> None:
        """Marcus 280-scrip fix: scene.available_here covers courses/teachers/lodging/food/repairs/passages/jobs/requests,
        and plain `pay` converts or refuses real services and warns goodwill-only on everything else."""
        save = self._new_save("available-here-and-pay.db", seed=1)
        with Engine(save) as eng:
            # 1. Wanjiru's Counter: food (noodles 6, tea 2) + jobs (counter-shift)
            sc_wc = eng.scene()
            av_wc = sc_wc.get("available_here") or []
            self.assertTrue(any(x["kind"] == "food" and x["price_scrip"] == 6 for x in av_wc), av_wc)
            self.assertTrue(any(x["kind"] == "food" and x["price_scrip"] == 2 for x in av_wc), av_wc)
            self.assertTrue(any(x["kind"] == "job" and x["id"] == "counter-shift" for x in av_wc), av_wc)

            # Plain goodwill payment to Wanjiru (neither food nor lodging) carries goodwill-only notice!
            p_gw = eng.propose_pay("kettle", 10, reason="just a generous tip")
            self.assertIn("goodwill", str(p_gw.get("notice") or "").lower(), p_gw)
            eng.decline(p_gw["proposal_id"])

            # Real food payment to Wanjiru has NO goodwill-only notice
            p_noodle = eng.propose_pay("kettle", 6, reason="hot bowl of noodles")
            self.assertFalse(p_noodle.get("notice"), p_noodle)
            eng.decline(p_noodle["proposal_id"])

            # 2. Hiring Hall (after 08:00 when Chidi is behind the desk): vacuum-safety-cert course + open passages + jobs
            eng.wait("75m", through=True)
            eng.move("docks-concourse")
            eng.move("hiring-hall")
            sc_hh = eng.scene()
            av_hh = sc_hh.get("available_here") or []
            self.assertTrue(
                any(x["kind"] == "course" and x["id"] == "vacuum-safety-cert" and x["price_scrip"] == 280 and x["command"] == ["course", "enroll", "vacuum-safety-cert"] for x in av_hh),
                av_hh,
            )
            self.assertTrue(any(x["kind"] == "passage" for x in av_hh), av_hh)
            self.assertTrue(any(x["kind"] == "job" and x["id"] == "hall-freight-sorting" for x in av_hh), av_hh)

            # Marcus's exact failure: `pay chidi 280 --for "vacuum safety certificate"` converts to real `course_enroll`!
            chidi_ref = next(p["ref"] for p in sc_hh["people"] if p.get("ref"))
            eng.talk(chidi_ref, topic="hello")
            with eng._write_tx():
                from methuselah.operations import transfer_money
                transfer_money(
                    eng.conn, eng.log, sim_time=eng._current_time(),
                    from_account="wanjiru-lindqvist", to_account="kash", amount=100, description="test stip"
                )
            p_cert = eng.propose_pay("Chidi Okonkwo", 280, reason="vacuum safety certificate")
            self.assertEqual(p_cert["action"], "course_enroll", p_cert)
            conf_cert = eng.confirm(p_cert["proposal_id"], by_player="Yes, enroll me")
            self.assertEqual(conf_cert["result"]["course_id"], "vacuum-safety-cert")
            # Now scene.available_here shows `course drill vacuum-safety-cert`!
            av_hh_after = eng.scene().get("available_here") or []
            self.assertTrue(
                any(x["kind"] == "course" and x["command"] == ["course", "drill", "vacuum-safety-cert"] for x in av_hh_after),
                av_hh_after,
            )

            # 3. Repair Yard: Petra is a teacher in hull-repair; paying her for "shop talk" is refused with `apprentice ask`!
            eng.move("docks-concourse")
            eng.move("repair-yard")
            sc_ry = eng.scene()
            petra_ref = next(p["ref"] for p in sc_ry["people"] if p.get("ref"))
            eng.talk(petra_ref, topic="hello")
            av_ry = eng.scene().get("available_here") or []
            self.assertTrue(any(x["kind"] == "teacher" and x["skill"] == "hull-and-seals" for x in av_ry), av_ry)
            from methuselah.operations import RefusalError
            with self.assertRaises(RefusalError) as ctx_ry:
                eng.propose_pay("Petra Solis", 6, reason="bowl for shop talk")
            self.assertIn("apprentice ask", str(ctx_ry.exception))

            # 4. Old Company Decks, Deck 3: Jorgen Maki lodging entry
            eng.move("docks-concourse")
            eng.move("wanjiru-counter")
            eng.move("old-company-decks-3")
            av_d3 = eng.scene().get("available_here") or []
            self.assertTrue(any(x["kind"] == "lodging" and x["price_scrip"] == 18 for x in av_d3), av_d3)


if __name__ == "__main__":
    unittest.main()
