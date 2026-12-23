"""Unit and CLI visibility tests covering Findings 3, 4 (talk/tell/record/act), 7, 8, and a multi-state leak sweep."""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import shutil
import unittest
from typing import Any

from methuselah.cli import main as cli_main
from methuselah.clock import DEFAULT_START_TIME
from methuselah.engine import Engine
from methuselah.knowledge import person_claims, player_visible_fact_lookup
from methuselah.operations import RefusalError, grant_claim
from tests.acceptance.harness import CLIResult, extract_balances, find_proposal_id

REPO_ROOT = Path(__file__).resolve().parents[2]
REAL_CONTENT_DIR = REPO_ROOT / "content"
SCRATCH_ROOT = Path.home() / ".cache" / "agent-targets" / "methuselah-unit-visibility"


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
        if SCRATCH_ROOT.exists():
            shutil.rmtree(SCRATCH_ROOT)
        SCRATCH_ROOT.mkdir(parents=True, exist_ok=True)
        self.hidden_facts = _load_hidden_fact_catalog()
        self.private_contracts = _load_private_ship_contracts()
        self.situation_ids, self.action_ids = _load_all_situation_action_ids()

    def tearDown(self) -> None:
        if SCRATCH_ROOT.exists():
            shutil.rmtree(SCRATCH_ROOT)

    def _new_save(self, name: str, *, seed: int = 1) -> Path:
        save = SCRATCH_ROOT / name
        res = _cli(save, "new", "--seed", str(seed), "--clock", "test", "--content", str(REAL_CONTENT_DIR))
        self.assertEqual(res.returncode, 0, f"new failed: {res}")
        return save

    def _confirm(self, save: Path, prop_res: CLIResult, by_player: str = "yes") -> CLIResult:
        self.assertEqual(prop_res.returncode, 0, f"Expected proposal: {prop_res}")
        pid = find_proposal_id(prop_res.data)
        self.assertIsNotNone(pid, f"Expected proposal_id: {prop_res}")
        return _cli(save, "confirm", pid, "--by-player", by_player)  # type: ignore[arg-type]

    def _build_forbidden_tokens(self, *, known_fact_ids: set[str]) -> list[tuple[str, str]]:
        """Build (label, lowercase_needle) pairs for every hidden fact, text, and private contract term."""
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
        return tokens

    def _assert_sweep_clean(
        self,
        save: Path,
        *,
        state_label: str,
        known_fact_ids: set[str],
        present_npcs: list[str],
    ) -> None:
        forbidden = self._build_forbidden_tokens(known_fact_ids=known_fact_ids)
        unlearned_facts = [fid for fid in sorted(self.hidden_facts) if fid not in known_fact_ids]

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
        present_berth = [p["id"] for p in _cli(save, "people").data["people"]]
        self._assert_sweep_clean(
            save,
            state_label="state2-berth-14",
            known_fact_ids=set(),
            present_npcs=present_berth,
        )
        self.assertEqual(_cli(save, "move", "docks-concourse").returncode, 0)
        self.assertEqual(_cli(save, "move", "port-office").returncode, 0)
        present_port = [p["id"] for p in _cli(save, "people").data["people"]]
        self._assert_sweep_clean(
            save,
            state_label="state2-port-office",
            known_fact_ids=set(),
            present_npcs=present_port,
        )

        # State 3: After 4 days (pressures fired: ship departed leaking, archive box pulled, discounted share)
        self.assertEqual(_cli(save, "wait", "4d", "--through").returncode, 0)
        present_4d = [p["id"] for p in _cli(save, "people").data["people"]]
        self._assert_sweep_clean(
            save,
            state_label="state3-after-4d-pressures",
            known_fact_ids=set(),
            present_npcs=present_4d,
        )

        # State 4: Fresh save where player learns ONLY pm-crew-tab-unpaid (no other hidden facts!)
        save4 = self._new_save("sweep-state4.db", seed=1)
        r_slate = self._confirm(save4, _cli(save4, "act", "check-counter-slate"))
        self.assertEqual(r_slate.returncode, 0, r_slate)
        self._assert_sweep_clean(
            save4,
            state_label="state4-learned-tab-only",
            known_fact_ids={"pm-crew-tab-unpaid"},
            present_npcs=["wanjiru-lindqvist", "tunde-bhatt"],
        )

        # State 5: Kash learns Dov's secrets, dies, control switches to heir Sunniva Achebe
        save5 = self._new_save("sweep-state5.db", seed=1)
        self.assertEqual(_cli(save5, "move", "old-company-decks-3").returncode, 0)
        self.assertEqual(self._confirm(save5, _cli(save5, "act", "talk-former-hand")).returncode, 0)
        self.assertEqual(self._confirm(save5, _cli(save5, "heir", "name", "sunniva-achebe")).returncode, 0)
        self.assertEqual(
            self._confirm(
                save5,
                _cli(
                    save5,
                    "attempt",
                    "--text",
                    "Kash dies",
                    "--effects",
                    json.dumps([{"type": "person_dies", "who": "$player", "cause": "decompression"}]),
                ),
            ).returncode,
            0,
        )
        self.assertEqual(_cli(save5, "brief").data["public"]["player"]["id"], "sunniva-achebe")
        present_sunniva = [p["id"] for p in _cli(save5, "people").data["people"]]
        self._assert_sweep_clean(
            save5,
            state_label="state5-heir-after-death",
            known_fact_ids={"sunniva-scan-witness"},
            present_npcs=present_sunniva,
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
                    "--effects",
                    json.dumps([{"type": "person_dies", "who": "tunde-bhatt", "cause": "accident"}]),
                ),
            ).returncode,
            0,
        )
        self.assertEqual(_cli(save, "confirm", pid_dead, "--by-player", "tell dead").returncode, 2)  # type: ignore[arg-type]
        self.assertEqual(_cli(save, "record", "--with", "tunde-bhatt", "--text", "dead note").returncode, 2)
        self.assertEqual(_cli(save, "talk", "tunde-bhatt", "--topic", "hello").returncode, 2)

        # 5) Propose act check-counter-slate, walk away, confirm -> refused!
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
        self.assertEqual(w_claims[0]["belief"], kash_belief)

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
            self._confirm(save, _cli(save, "promise", "add", "--to", "sunniva-achebe", "--text", "KASH-PROM-SUNNIVA")).returncode,
            0,
        )
        self.assertEqual(
            self._confirm(save, _cli(save, "pay", "wanjiru-lindqvist", "6", "--for", "KASH-NOODLES-777")).returncode,
            0,
        )
        kash_promises = _cli(save, "promise", "list").data["promises"]
        p_wanjiru = next(p["id"] for p in kash_promises if p["to"] == "wanjiru-lindqvist")
        p_sunniva = next(p["id"] for p in kash_promises if p["to"] == "sunniva-achebe")

        # Walk to clinic and record one conversation WITH Sunniva so Sunniva IS a participant in that one.
        self.assertEqual(_cli(save, "wait", "15m", "--through").returncode, 0)
        self.assertEqual(_cli(save, "move", "docks-concourse").returncode, 0)
        self.assertEqual(_cli(save, "move", "inner-rings-commons").returncode, 0)
        self.assertEqual(_cli(save, "move", "middle-rings-plaza").returncode, 0)
        self.assertEqual(_cli(save, "move", "clinic-spinning-ward").returncode, 0)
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
                    "--effects",
                    json.dumps([{"type": "person_dies", "who": "$player", "cause": "airlock"}]),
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

        # people --all before meeting anyone shows ONLY people currently here
        all_ppl = _cli(save, "people", "--all").data["people"]
        all_ids = {p["id"] for p in all_ppl}
        here_ids = {p["id"] for p in _cli(save, "people").data["people"]}
        self.assertEqual(all_ids, here_ids)
        self.assertNotIn("dov-amadi", all_ids)
        self.assertNotIn("mirembe-castellanos", all_ids)

        # After talking to Wanjiru and walking away, Wanjiru remains in people --all with activity='elsewhere'
        self.assertEqual(_cli(save, "talk", "wanjiru-lindqvist", "--topic", "hello").returncode, 0)
        self.assertEqual(_cli(save, "move", "docks-concourse").returncode, 0)
        all_after = {p["id"]: p for p in _cli(save, "people", "--all").data["people"]}
        self.assertIn("wanjiru-lindqvist", all_after)
        self.assertEqual(all_after["wanjiru-lindqvist"]["activity"], "elsewhere")


if __name__ == "__main__":
    unittest.main()
