"""Tiny SQLite-backed reference stub for verifying the acceptance test harness.

Kept strictly inside tests/acceptance/ so acceptance tests can be verified
before the real engine is merged. Implements the documented CLI contract in
docs/work-split.md (including post-design-review additions) using Python
standard library and SQLite only.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
import sqlite3
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

ENGINE_VERSION = "stub-0.2.0"
EPOCH = datetime(2260, 8, 14, 6, 50)
INITIAL_PLAYER_ID = "kash"
INITIAL_PLAYER_NAME = "Kash"
INITIAL_PLAYER_PLACE = "docks-counter"
INITIAL_PLAYER_MONEY = 212
GENERIC_UNKNOWN_REFUSAL = "No knowledge record found."
GENERIC_ACTION_REFUSAL = "No such action is available here."
ALLOWED_VOCAB_EFFECTS = {
    "money_transfer",
    "contract_set",
    "person_job",
    "set_fact",
    "learn_fact",
    "set_value",
    "add_value",
    "ship_status",
    "emit_trace",
    "adjust_trust",
    "schedule",
    "person_dies",
}
SYSTEM_MONEY_SOURCES = {"world-treasury", "cargo-revenue", "civic:treasury", "public-auction"}

DURATION_RE = re.compile(r"^(\d+)([mhdw])$")
UNIT_MINUTES = {"m": 1, "h": 60, "d": 1440, "w": 10080}


class Refusal(Exception):
    """World refusal -> exit code 2."""


class Fault(Exception):
    """Runtime / CLI fault -> exit code 1."""


def parse_duration(raw: str) -> int:
    m = DURATION_RE.match(raw.strip())
    if not m:
        raise Refusal(f"Invalid duration: {raw!r}")
    qty = int(m.group(1))
    if qty <= 0:
        raise Refusal("Duration must be positive.")
    return qty * UNIT_MINUTES[m.group(2)]


def format_game_time(minutes: int) -> str:
    return (EPOCH + timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M")


def parse_hhmm(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def is_place_open(place: dict[str, Any], game_minute: int) -> bool:
    hours = place.get("open_hours")
    if not isinstance(hours, dict):
        return True
    dt = EPOCH + timedelta(minutes=game_minute)
    tod = dt.hour * 60 + dt.minute
    start = parse_hhmm(hours["from"])
    end = parse_hhmm(hours["to"])
    if start == 0 and end == 1440:
        return True
    if start <= end:
        return start <= tod < end
    return tod >= start or tod < end


def person_scheduled_place(person: dict[str, Any], game_minute: int) -> str:
    dt = EPOCH + timedelta(minutes=game_minute)
    day = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"][dt.weekday()]
    tod = dt.hour * 60 + dt.minute
    for slot in person.get("schedule", []):
        if day not in slot.get("days", []):
            continue
        start = parse_hhmm(slot["from"])
        end = parse_hhmm(slot["to"])
        if start == 0 and end == 1440:
            return slot["place"]
        if start <= end:
            if start <= tod < end:
                return slot["place"]
        else:
            if tod >= start or tod < end:
                return slot["place"]
    return person.get("home", INITIAL_PLAYER_PLACE)


def deterministic_roll(seed: int, label: str) -> float:
    digest = hashlib.sha256(f"{seed}:{label}".encode("utf-8")).digest()
    rng = random.Random(int.from_bytes(digest[:8], "big"))
    return rng.random()


def load_content_dir(content_dir: Path) -> dict[str, Any]:
    if not content_dir.is_dir():
        raise Fault(f"Content directory not found: {content_dir}")
    bundle: dict[str, Any] = {
        "places": {},
        "people": {},
        "facts": {},
        "ships": {},
        "situations": {},
        "opening": None,
    }
    for kind in ("places", "people", "facts", "ships", "situations"):
        subdir = content_dir / kind
        if not subdir.is_dir():
            continue
        for fp in sorted(subdir.glob("*.json")):
            obj = json.loads(fp.read_text(encoding="utf-8"))
            obj_id = obj.get("id")
            if not obj_id:
                raise Fault(f"Missing id in {fp}")
            bundle[kind][obj_id] = obj
    opening_fp = content_dir / "opening.json"
    if opening_fp.is_file():
        bundle["opening"] = json.loads(opening_fp.read_text(encoding="utf-8"))
    if not bundle["places"]:
        raise Fault("Content bundle has no places.")
    return bundle


def init_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS events (
            seq INTEGER PRIMARY KEY AUTOINCREMENT,
            game_minute INTEGER NOT NULL,
            kind TEXT NOT NULL,
            payload_json TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS state_cache (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            state_json TEXT NOT NULL
        )
        """
    )


def open_db(save_path: Path, *, must_exist: bool) -> sqlite3.Connection:
    if must_exist and not save_path.exists():
        raise Fault(f"Save file does not exist: {save_path}")
    save_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(save_path), timeout=30.0, isolation_level=None)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=FULL;")
    conn.execute("PRAGMA busy_timeout=30000;")
    return conn


def build_initial_state(content: dict[str, Any], seed: int, clock_mode: str) -> dict[str, Any]:
    places = content["places"]
    start_place = INITIAL_PLAYER_PLACE if INITIAL_PLAYER_PLACE in places else sorted(places)[0]

    balances: dict[str, int] = {
        "world-treasury": 0,
        "cargo-revenue": 0,
        "public-auction": 0,
        INITIAL_PLAYER_ID: 0,
    }
    ledger_entries: list[dict[str, Any]] = []
    tx_counter = 0

    def post(debit: str, credit: str, amount: int, memo: str, minute: int) -> None:
        nonlocal tx_counter
        if amount <= 0:
            return
        tx_counter += 1
        balances.setdefault(debit, 0)
        balances.setdefault(credit, 0)
        balances[debit] -= amount
        balances[credit] += amount
        ledger_entries.append(
            {
                "tx_id": f"tx-{tx_counter}",
                "debit": debit,
                "credit": credit,
                "amount": amount,
                "memo": memo,
                "game_minute": minute,
            }
        )

    post("world-treasury", INITIAL_PLAYER_ID, INITIAL_PLAYER_MONEY, "initial-player-funds", 0)

    people_state: dict[str, Any] = {}
    knowledge: dict[str, list[dict[str, Any]]] = {INITIAL_PLAYER_ID: []}

    for pid, pdata in sorted(content["people"].items()):
        money = int(pdata.get("money", 0))
        balances.setdefault(pid, 0)
        if money > 0:
            post("world-treasury", pid, money, f"initial-funds:{pid}", 0)
        people_state[pid] = {
            "id": pid,
            "name": pdata["name"],
            "description": pdata.get("description") or pdata.get("job", {}).get("title") or pdata["name"],
            "place": person_scheduled_place(pdata, 0),
            "job": dict(pdata.get("job", {})),
            "alive": True,
            "on_ship": None,
            "trust": {},
        }
        claims: list[dict[str, Any]] = []
        for item in pdata.get("knows", []):
            fid = item["fact"]
            fobj = content["facts"].get(fid, {})
            claims.append(
                {
                    "fact": fid,
                    "believes": bool(fobj.get("truth", True)),
                    "source": item.get("source", "initial"),
                    "willing_when": item.get("willing_when", "always"),
                    "keep_source_private": bool(item.get("keep_source_private", False)),
                    "time": 0,
                    "event_seq": 0,
                }
            )
        knowledge[pid] = claims

    # Contracts from ships
    contracts: dict[str, Any] = {}
    ships_state: dict[str, Any] = {}
    for sid, sdata in sorted(content["ships"].items()):
        ships_state[sid] = {
            "id": sid,
            "name": sdata["name"],
            "kind": sdata.get("kind", "independent"),
            "status": "docked",
            "seal_repaired": False,
            "crew": list(sdata.get("crew", [])),
            "departed_at": None,
            "resolved_at": None,
            "outcome": None,
        }
        for c in sdata.get("contracts", []):
            cid = c["id"]
            contracts[cid] = {
                "id": cid,
                "ship": sid,
                "kind": c.get("kind", "generic"),
                "state": "available",
                "amount": int(c.get("amount", 0)),
                "player_share": int(c.get("player_share", 0)),
                "lender_share": int(c.get("lender_share", 0)),
                "lender": c.get("lender"),
                "payee": c.get("payee"),
                "signer": c.get("signer"),
                "repayment_rate": float(c.get("repayment_rate", 1.0)),
                "deadline_minute": parse_duration(c["deadline"]) if c.get("deadline") else None,
                "signed_by": None,
                "hold_account": f"hold:{cid}",
                "offered_by": None,
                "loss_recorded": 0,
            }
            balances.setdefault(f"hold:{cid}", 0)

    # Available jobs
    jobs_catalog: dict[str, Any] = {
        "counter-shift": {
            "id": "counter-shift",
            "title": "Morning noodle counter shift",
            "place": "docks-counter",
            "employer": "wanjiru-lindqvist",
            "pay": 38,
        },
        "dock-loader": {
            "id": "dock-loader",
            "title": "Casual dock loader",
            "place": "berth-14",
            "employer": "oyelaran",
            "pay": 32,
        },
    }

    # Initial due event queue: [due_minute, priority, stable_id, kind, payload]
    due_queue: list[dict[str, Any]] = []
    if "patient-margin" in ships_state:
        due_queue.append(
            {
                "due_minute": 360,  # 6h
                "priority": 10,
                "stable_id": "pressure:tunde-signs-margin",
                "kind": "tunde_signs_margin",
                "payload": {"ship": "patient-margin", "person": "tunde-bhatt", "contract": "margin-berth-contract"},
            }
        )
        due_queue.append(
            {
                "due_minute": 4320,  # 3d
                "priority": 20,
                "stable_id": "pressure:margin-departs",
                "kind": "margin_departs",
                "payload": {"ship": "patient-margin"},
            }
        )

    traces: list[dict[str, Any]] = []
    if "margin-crew-tab" in content["facts"]:
        traces.append(
            {
                "fact": "margin-crew-tab",
                "where_or_who": "docks-counter",
                "time": 0,
                "event_seq": 0,
            }
        )

    return {
        "seed": seed,
        "clock_mode": clock_mode,
        "engine_version": ENGINE_VERSION,
        "game_minute": 0,
        "player": {
            "id": INITIAL_PLAYER_ID,
            "name": INITIAL_PLAYER_NAME,
            "place": start_place,
            "job": None,
            "heir": None,
            "alive": True,
            "dead_predecessors": [],
            "known_names": ["wanjiru-lindqvist"],
            "seen_job_notice": False,
            "seen_heir_notice": False,
        },
        "values": {
            "patient-margin": {
                "source_named": False,
                "audit_filed": False,
                "seal_repaired": False,
            }
        },
        "people": people_state,
        "knowledge": knowledge,
        "balances": balances,
        "ledger": ledger_entries,
        "tx_counter": tx_counter,
        "contracts": contracts,
        "ships": ships_state,
        "jobs_catalog": jobs_catalog,
        "promises": {},
        "promise_counter": 0,
        "proposals": {},
        "proposal_counter": 0,
        "traces": traces,
        "transcripts": [],
        "due_queue": due_queue,
        "situations": {
            sid: {"id": sid, "state": "active", "outcome": None}
            for sid in sorted(content["situations"])
        },
    }


def ledger_transfer(state: dict[str, Any], debit: str, credit: str, amount: int, memo: str, minute: int) -> dict[str, Any]:
    if amount <= 0:
        raise Refusal("Transfer amount must be positive.")
    state["tx_counter"] += 1
    state["balances"].setdefault(debit, 0)
    state["balances"].setdefault(credit, 0)
    state["balances"][debit] -= amount
    state["balances"][credit] += amount
    entry = {
        "tx_id": f"tx-{state['tx_counter']}",
        "debit": debit,
        "credit": credit,
        "amount": amount,
        "memo": memo,
        "game_minute": minute,
    }
    state["ledger"].append(entry)
    return entry


def add_claim(
    state: dict[str, Any],
    content: dict[str, Any],
    person_id: str,
    fact_id: str,
    source: str,
    minute: int,
    seq: int,
    *,
    keep_source_private: bool = False,
) -> None:
    claims = state["knowledge"].setdefault(person_id, [])
    for existing in claims:
        if existing["fact"] == fact_id and existing["source"] == source:
            return
    fobj = content["facts"].get(fact_id, {})
    claims.append(
        {
            "fact": fact_id,
            "believes": bool(fobj.get("truth", True)),
            "source": source,
            "willing_when": "always",
            "keep_source_private": keep_source_private,
            "time": minute,
            "event_seq": seq,
        }
    )


def refresh_npc_schedules(state: dict[str, Any], content: dict[str, Any]) -> None:
    minute = state["game_minute"]
    for pid, pstate in state["people"].items():
        if not pstate["alive"]:
            continue
        if pstate.get("on_ship"):
            ship = state["ships"].get(pstate["on_ship"])
            if ship and ship["status"] == "at_sea":
                pstate["place"] = f"aboard:{ship['id']}"
                continue
        pdef = content["people"].get(pid)
        if pdef:
            pstate["place"] = person_scheduled_place(pdef, minute)


def resolve_place_ref(content: dict[str, Any], raw: str) -> str | None:
    if raw in content["places"]:
        return raw
    needle = raw.strip().lower()
    for pid, p in content["places"].items():
        if p["name"].lower() == needle:
            return pid
    matches = [pid for pid, p in content["places"].items() if needle and needle in p["name"].lower()]
    return matches[0] if len(matches) == 1 else None


def resolve_person_ref(state: dict[str, Any], raw: str) -> str | None:
    if raw == state["player"]["id"]:
        return raw
    if raw in state["people"]:
        return raw
    needle = raw.strip().lower()
    # Exact match on full name or description
    for pid, p in state["people"].items():
        if p["name"].lower() == needle or p.get("description", "").lower() == needle:
            return pid
    # Match on first name or substring among people present first, then globally
    cur_place = state["player"]["place"]
    here = [pid for pid, p in state["people"].items() if p["alive"] and p["place"] == cur_place]
    for pool in (here, list(state["people"].keys())):
        hits = [
            pid
            for pid in pool
            if needle
            and (
                state["people"][pid]["name"].lower().startswith(needle)
                or needle in state["people"][pid].get("description", "").lower()
            )
        ]
        if len(hits) == 1:
            return hits[0]
    return None


def role_bindings_for_situation(sit: dict[str, Any], state: dict[str, Any]) -> dict[str, str]:
    bindings: dict[str, str] = {"$player": state["player"]["id"]}
    for r in sit.get("roles", []):
        if r.get("cast"):
            bindings[f"${r['role']}"] = r["cast"]
    return bindings


def resolve_var(val: Any, bindings: dict[str, str]) -> Any:
    if isinstance(val, str) and val in bindings:
        return bindings[val]
    return val


def _is_not_knows_cond(cond: dict[str, Any]) -> bool:
    if cond.get("type") != "not":
        return False
    inner = cond.get("cond")
    return isinstance(inner, dict) and inner.get("type") == "person_knows"


def _is_lead_action(act: dict[str, Any]) -> bool:
    conds = act.get("if", [])
    return bool(conds) and all(_is_not_knows_cond(c) for c in conds)


def _eval_action_cond(cond: dict[str, Any], state: dict[str, Any], bindings: dict[str, str], known: set[str]) -> bool:
    ctype = cond.get("type") or cond.get("op")
    if ctype == "not":
        return not _eval_action_cond(cond["cond"], state, bindings, known)
    if ctype in {"person_knows", "player_knows"}:
        fact = resolve_var(cond.get("fact"), bindings)
        who = resolve_var(cond.get("person", "$player"), bindings)
        if who == state["player"]["id"]:
            return fact in known
        return any(c["fact"] == fact for c in state["knowledge"].get(who, []))
    if ctype == "contract_status":
        cid = cond.get("contract")
        c = state["contracts"].get(cid, {})
        return c.get("state") == cond.get("status")
    return True


def list_available_actions(state: dict[str, Any], content: dict[str, Any], *, include_unpointed_leads: bool = False) -> list[dict[str, Any]]:
    """Return actions available at player's current place.

    - Actions depending on unlearned facts are NEVER included.
    - Lead actions (whose only condition is `not person_knows`) are omitted from
      `act` listings until something (a conversation, trace, or pointer fact)
      has pointed the player there, unless `include_unpointed_leads=True` (when
      the player explicitly asks in their own words).
    """
    known = player_known_fact_ids(state)
    cur_place = state["player"]["place"]
    out: list[dict[str, Any]] = []
    for sit in sorted(content["situations"].values(), key=lambda x: x["id"]):
        if state["situations"].get(sit["id"], {}).get("state") == "resolved":
            continue
        bindings = role_bindings_for_situation(sit, state)
        for act in sit.get("actions", []):
            at_place = resolve_var(act.get("at"), bindings)
            if at_place and at_place != cur_place:
                continue
            with_person = resolve_var(act.get("with"), bindings)
            if with_person and with_person in state["people"]:
                pstate = state["people"][with_person]
                if not pstate["alive"] or pstate["place"] != cur_place:
                    continue
            req_facts = list(act.get("requires_facts", []))
            if any(f not in known for f in req_facts):
                continue
            if not all(_eval_action_cond(c, state, bindings, known) for c in act.get("if", [])):
                continue
            is_lead = _is_lead_action(act)
            if is_lead and not include_unpointed_leads:
                pointers = set(act.get("lead_pointed_by", []))
                if not (pointers & known):
                    continue
            out.append(
                {
                    "id": act["id"],
                    "label": act["label"],
                    "situation": sit["id"],
                    "at": at_place,
                    "with": with_person,
                    "cost": act.get("cost", {"money": 0, "minutes": 0}),
                    "effects": act.get("effects", []),
                    "bindings": bindings,
                    "is_lead": is_lead,
                }
            )
    return out


def evaluate_situation_resolutions(state: dict[str, Any], content: dict[str, Any], minute: int, seq: int) -> None:
    """Evaluate exclusive situation resolutions after state-changing effects."""
    sit_state = state["situations"].get("leaking-door-patient-margin")
    if not sit_state or sit_state["state"] == "resolved":
        return
    vals = state["values"].setdefault("patient-margin", {})
    loan = state["contracts"].get("margin-seal-loan", {})
    ship = state["ships"].get("patient-margin")
    if not ship:
        return
    if loan.get("state") in {"signed", "active"} and vals.get("source_named"):
        sit_state["state"] = "resolved"
        sit_state["outcome"] = "repair-loan-source-exposed"
        ship["seal_repaired"] = True
        state["traces"].append({"fact": "trace-margin-repaired", "where_or_who": "berth-14", "time": minute, "event_seq": seq})
    elif loan.get("state") in {"signed", "active"} and not vals.get("source_named"):
        sit_state["state"] = "resolved"
        sit_state["outcome"] = "repair-loan-source-protected"
        ship["seal_repaired"] = True
    elif vals.get("audit_filed") and not ship.get("seal_repaired"):
        sit_state["state"] = "resolved"
        sit_state["outcome"] = "reported-and-grounded"
        ship["status"] = "grounded"
        ship["outcome"] = "grounded"
        state["due_queue"] = [q for q in state["due_queue"] if q.get("kind") not in {"margin_departs", "margin_resolve"}]
        state["traces"].append({"fact": "inspection-predates-voyage", "where_or_who": "port-office", "time": minute, "event_seq": seq})


def apply_vocab_effect(
    state: dict[str, Any],
    content: dict[str, Any],
    eff: dict[str, Any],
    bindings: dict[str, str],
    minute: int,
    seq: int,
) -> None:
    etype = eff.get("type")
    if etype == "money_transfer":
        src = resolve_var(eff["from"], bindings)
        dst = resolve_var(eff["to"], bindings)
        ledger_transfer(state, src, dst, int(eff["amount"]), str(eff.get("memo", "effect")), minute)
    elif etype == "set_value":
        subj = resolve_var(eff["subject"], bindings)
        state["values"].setdefault(subj, {})[eff["key"]] = eff["value"]
    elif etype == "add_value":
        subj = resolve_var(eff["subject"], bindings)
        cur = state["values"].setdefault(subj, {}).get(eff["key"], 0)
        state["values"][subj][eff["key"]] = cur + eff["delta"]
    elif etype == "learn_fact":
        who = resolve_var(eff["who"], bindings)
        fact = resolve_var(eff["fact"], bindings)
        add_claim(state, content, who, fact, str(eff.get("source", "observed")), minute, seq)
    elif etype == "adjust_trust":
        who = resolve_var(eff["person"], bindings)
        other = resolve_var(eff["other"], bindings)
        if who in state["people"]:
            cur = state["people"][who].setdefault("trust", {}).get(other, 0)
            state["people"][who]["trust"][other] = max(-100, min(100, cur + int(eff["delta"])))
    elif etype == "emit_trace":
        where = resolve_var(eff["where"], bindings)
        fact = resolve_var(eff["fact"], bindings)
        state["traces"].append({"fact": fact, "where_or_who": where, "time": minute, "event_seq": seq})
    elif etype == "set_fact":
        fid = resolve_var(eff["fact"], bindings)
        if fid in content["facts"] and "hidden" in eff:
            content["facts"][fid]["hidden"] = bool(eff["hidden"])
    elif etype == "contract_set":
        cid = eff["contract"]
        if cid in state["contracts"]:
            state["contracts"][cid]["state"] = eff["status"]
            if eff["status"] == "offered":
                state["contracts"][cid]["offered_by"] = bindings.get("$player", state["player"]["id"])
    elif etype == "person_dies":
        who = resolve_var(eff["who"], bindings)
        if who == state["player"]["id"]:
            apply_event(
                state,
                content,
                seq,
                minute,
                "player_died",
                {"deceased": who, "heir": state["player"]["heir"], "cause": eff.get("cause", "died")},
            )
        elif who in state["people"]:
            state["people"][who]["alive"] = False


def validate_attempt_effects(state: dict[str, Any], content: dict[str, Any], effects: Any) -> list[dict[str, Any]]:
    if not isinstance(effects, list) or not effects:
        raise Refusal("attempt requires a non-empty JSON list of vocabulary effects.")
    pid = state["player"]["id"]
    cur_place = state["player"]["place"]
    known = player_known_fact_ids(state)
    present_ids = {p["id"] for p in state["people"].values() if p["alive"] and p["place"] == cur_place}
    present_ids.add(pid)
    # Track cumulative player spend across effects in one attempt so money cannot be created/overdrawn
    planned_spend = 0
    validated: list[dict[str, Any]] = []

    for eff in effects:
        if not isinstance(eff, dict) or not isinstance(eff.get("type"), str):
            raise Refusal("Each effect must be a JSON object with a 'type' field.")
        etype = eff["type"]
        if etype == "resolve_situation":
            raise Refusal("Improvised attempts cannot resolve a situation directly.")
        if etype not in ALLOWED_VOCAB_EFFECTS:
            raise Refusal(f"Effect type {etype!r} is outside the allowed vocabulary.")

        if etype == "money_transfer":
            src = pid if eff.get("from") == "$player" else eff.get("from")
            dst = pid if eff.get("to") == "$player" else eff.get("to")
            amt = eff.get("amount")
            if eff.get("allow_debt"):
                raise Refusal("Improvised attempts cannot create money via allow_debt.")
            if not isinstance(amt, int) or isinstance(amt, bool) or amt <= 0:
                raise Refusal("Money transfer amount must be a positive integer.")
            if src in SYSTEM_MONEY_SOURCES or src not in state["balances"]:
                raise Refusal("Improvised attempts cannot create money from system or unknown accounts.")
            if dst not in state["balances"] or dst == src:
                raise Refusal("Invalid transfer recipient.")
            if src not in present_ids or dst not in present_ids:
                raise Refusal("Both parties to an improvised payment must be present.")
            if src == pid:
                planned_spend += amt
                if state["balances"].get(pid, 0) < planned_spend:
                    raise Refusal("Insufficient funds for improvised transfer.")
            elif state["balances"].get(src, 0) < amt:
                raise Refusal("Source lacks funds for improvised transfer.")

        elif etype in {"set_fact", "learn_fact"}:
            fid = eff.get("fact")
            fobj = content["facts"].get(fid)
            if fobj is None:
                raise Refusal("Unknown fact in attempt effect.")
            if fobj.get("hidden") and fid not in known:
                raise Refusal("Improvised attempts cannot reveal an unlearned hidden fact.")
            if etype == "learn_fact":
                who = pid if eff.get("who") == "$player" else eff.get("who")
                if who not in present_ids:
                    raise Refusal("Target person is not present.")

        elif etype == "adjust_trust":
            who = eff.get("person")
            if who not in present_ids:
                raise Refusal("Target person is not present.")

        elif etype == "emit_trace":
            fid = eff.get("fact")
            fobj = content["facts"].get(fid)
            if fobj and fobj.get("hidden") and fid not in known:
                raise Refusal("Improvised attempts cannot emit a trace for an unlearned hidden fact.")

        elif etype == "person_job":
            who = pid if eff.get("person") == "$player" else eff.get("person")
            if who not in present_ids:
                raise Refusal("Target person is not present.")

        elif etype == "person_dies":
            who = pid if eff.get("who") == "$player" else eff.get("who")
            if who not in present_ids:
                raise Refusal("Target person is not present.")
            if not str(eff.get("cause", "")).strip():
                raise Refusal("person_dies requires a cause.")

        validated.append(eff)
    return validated


def apply_event(state: dict[str, Any], content: dict[str, Any], seq: int, minute: int, kind: str, payload: dict[str, Any]) -> None:
    """Pure deterministic reducer: applies a resolved event from the log."""
    state["game_minute"] = max(state["game_minute"], minute)
    refresh_npc_schedules(state, content)

    if kind == "game_init":
        return

    if kind == "time_advance":
        state["game_minute"] = payload["to_minute"]
        refresh_npc_schedules(state, content)
        return

    if kind == "move":
        state["game_minute"] = payload["to_minute"]
        state["player"]["place"] = payload["to_place"]
        refresh_npc_schedules(state, content)
        return

    if kind == "talk_learned":
        speaker = payload.get("with")
        if speaker and speaker not in state["player"].setdefault("known_names", []):
            state["player"]["known_names"].append(speaker)
        for item in payload.get("learned", []):
            add_claim(
                state,
                content,
                state["player"]["id"],
                item["fact"],
                item["source"],
                minute,
                seq,
                keep_source_private=bool(item.get("keep_source_private", False)),
            )
        return

    if kind == "transcript":
        state["transcripts"].append(
            {
                "seq": seq,
                "time": minute,
                "with": payload["with"],
                "text": payload["text"],
            }
        )
        return

    if kind == "proposal_created":
        pid = payload["proposal_id"]
        state["proposal_counter"] = max(state["proposal_counter"], int(pid.split("-")[1]))
        state["proposals"][pid] = {
            "id": pid,
            "action": payload["action"],
            "params": payload["params"],
            "status": "pending",
            "created_at": minute,
            "created_by": state["player"]["id"],
        }
        return

    if kind == "proposal_declined":
        pid = payload["proposal_id"]
        if pid in state["proposals"]:
            state["proposals"][pid]["status"] = "declined"
        return

    if kind == "proposal_confirmed":
        pid = payload["proposal_id"]
        prop = state["proposals"][pid]
        prop["status"] = "confirmed"
        prop["by_player"] = payload.get("by_player", "")
        action = prop["action"]
        params = prop["params"]
        actor = state["player"]["id"]

        if action == "pay":
            ledger_transfer(state, actor, params["to"], int(params["amount"]), params["for"], minute)
        elif action == "tell":
            add_claim(
                state,
                content,
                params["to"],
                params["fact"],
                payload["effective_source"],
                minute,
                seq,
                keep_source_private=False,
            )
        elif action == "promise_add":
            pr_id = payload["promise_id"]
            state["promise_counter"] = max(state["promise_counter"], int(pr_id.split("-")[1]))
            state["promises"][pr_id] = {
                "id": pr_id,
                "by": actor,
                "to": params["to"],
                "text": params["text"],
                "status": "open",
                "created_at": minute,
                "event_seq": seq,
            }
        elif action == "job_take":
            job = state["jobs_catalog"][params["job_id"]]
            state["player"]["job"] = dict(job)
            state["player"]["seen_job_notice"] = True
        elif action == "heir_name":
            state["player"]["heir"] = params["person"]
            state["player"]["seen_heir_notice"] = True
        elif action == "act":
            cost_min = int(params.get("cost_minutes", 0))
            if cost_min > 0:
                state["game_minute"] = max(state["game_minute"], minute + cost_min)
                refresh_npc_schedules(state, content)
            bindings = params.get("bindings", {"$player": actor})
            for eff in params.get("effects", []):
                apply_vocab_effect(state, content, eff, bindings, state["game_minute"], seq)
            evaluate_situation_resolutions(state, content, state["game_minute"], seq)
        elif action == "attempt":
            bindings = {"$player": actor}
            for eff in params.get("effects", []):
                apply_vocab_effect(state, content, eff, bindings, minute, seq)
            evaluate_situation_resolutions(state, content, minute, seq)
        elif action == "contract_offer":
            cid = params["contract_id"]
            c = state["contracts"][cid]
            c["state"] = "offered"
            c["offered_by"] = actor
            if c["player_share"] > 0:
                ledger_transfer(state, actor, c["hold_account"], c["player_share"], f"hold:{cid}:player", minute)
            if c.get("lender") and c["lender_share"] > 0:
                ledger_transfer(state, c["lender"], c["hold_account"], c["lender_share"], f"hold:{cid}:lender", minute)
            # Schedule a decision gate 1h before departure if not yet signed
            if c.get("deadline_minute"):
                gate_min = max(minute + 60, c["deadline_minute"] - 60)
                if gate_min < c["deadline_minute"]:
                    state["due_queue"].append(
                        {
                            "due_minute": gate_min,
                            "priority": 5,
                            "stable_id": f"decision:contract-expiring:{cid}",
                            "kind": "decision_gate",
                            "payload": {"reason": f"Contract {cid} is still unsigned and will expire before departure.", "contract": cid},
                        }
                    )
        elif action == "contract_sign":
            cid = params["contract_id"]
            c = state["contracts"][cid]
            c["state"] = "signed"
            c["signed_by"] = actor
            if c["kind"] == "crew-berth":
                ship = state["ships"][c["ship"]]
                if actor not in ship["crew"]:
                    ship["crew"].append(actor)
        return

    if kind == "promise_updated":
        state["promises"][payload["promise_id"]]["status"] = payload["status"]
        return

    if kind == "job_quit":
        state["player"]["job"] = None
        return

    if kind == "contract_npc_signed":
        cid = payload["contract_id"]
        c = state["contracts"][cid]
        c["state"] = "active"
        c["signed_by"] = payload["signer"]
        hold_acct = c["hold_account"]
        held = state["balances"].get(hold_acct, 0)
        if held > 0 and c.get("payee"):
            ledger_transfer(state, hold_acct, c["payee"], held, f"release:{cid}:to:{c['payee']}", minute)
        if cid == "margin-seal-loan":
            ship = state["ships"][c["ship"]]
            ship["seal_repaired"] = True
            state["values"].setdefault("patient-margin", {})["seal_repaired"] = True
            state["traces"].append(
                {"fact": "trace-margin-repaired", "where_or_who": "berth-14", "time": minute, "event_seq": seq}
            )
            # Remove any pending decision gate for this contract
            state["due_queue"] = [
                q for q in state["due_queue"] if q.get("stable_id") != f"decision:contract-expiring:{cid}"
            ]
            evaluate_situation_resolutions(state, content, minute, seq)
        return

    if kind == "contract_cancelled":
        cid = payload["contract_id"]
        c = state["contracts"][cid]
        c["state"] = "cancelled"
        hold_acct = c["hold_account"]
        actor = c.get("offered_by") or INITIAL_PLAYER_ID
        if state["balances"].get(hold_acct, 0) > 0:
            if c["player_share"] > 0:
                ledger_transfer(state, hold_acct, actor, c["player_share"], f"refund:{cid}:player", minute)
            if c.get("lender") and c["lender_share"] > 0:
                ledger_transfer(state, hold_acct, c["lender"], c["lender_share"], f"refund:{cid}:lender", minute)
        state["due_queue"] = [
            q for q in state["due_queue"] if q.get("stable_id") != f"decision:contract-expiring:{cid}"
        ]
        return

    if kind == "queue_popped":
        sid = payload["stable_id"]
        state["due_queue"] = [q for q in state["due_queue"] if q["stable_id"] != sid]
        return

    if kind == "tunde_signed":
        cid = payload["contract"]
        person = payload["person"]
        ship_id = payload["ship"]
        c = state["contracts"].get(cid)
        if c and c["state"] == "available":
            c["state"] = "signed"
            c["signed_by"] = person
            ship = state["ships"][ship_id]
            if person not in ship["crew"]:
                ship["crew"].append(person)
            if person in state["people"]:
                state["people"][person]["job"] = {"title": "General hand", "place": "berth-14", "pay": 1400}
                state["people"][person]["on_ship"] = ship_id
        return

    if kind == "ship_departed":
        ship_id = payload["ship"]
        ship = state["ships"][ship_id]
        ship["status"] = "at_sea"
        ship["departed_at"] = minute
        for crew_id in ship["crew"]:
            if crew_id in state["people"]:
                state["people"][crew_id]["on_ship"] = ship_id
        state["traces"].append(
            {"fact": "trace-margin-departed", "where_or_who": "berth-14", "time": minute, "event_seq": seq}
        )
        # Schedule resolution event cleanly into due queue
        resolve_at = payload["resolve_at"]
        state["due_queue"].append(
            {
                "due_minute": resolve_at,
                "priority": 30,
                "stable_id": f"resolve:{ship_id}",
                "kind": "margin_resolve",
                "payload": {"ship": ship_id, "repaired": ship["seal_repaired"]},
            }
        )
        refresh_npc_schedules(state, content)
        return

    if kind == "situation_resolved":
        ship_id = payload["ship"]
        outcome = payload["outcome"]  # "returned" | "overdue"
        ship = state["ships"][ship_id]
        ship["resolved_at"] = minute
        ship["outcome"] = outcome
        sit = state["situations"].get("leaking-door-patient-margin")
        if sit:
            sit["state"] = "resolved"
            sit["outcome"] = outcome

        loan = state["contracts"].get("margin-seal-loan")
        if outcome == "returned":
            ship["status"] = "docked"
            for crew_id in ship["crew"]:
                if crew_id in state["people"]:
                    state["people"][crew_id]["on_ship"] = None
            state["traces"].append(
                {"fact": "trace-margin-returned", "where_or_who": "port-office", "time": minute, "event_seq": seq}
            )
            if loan and loan["state"] == "active":
                loan["state"] = "fulfilled"
                actor = loan.get("offered_by") or INITIAL_PLAYER_ID
                p_repay = int(round(loan["player_share"] * loan["repayment_rate"]))
                l_repay = int(round(loan["lender_share"] * loan["repayment_rate"]))
                ledger_transfer(state, "cargo-revenue", actor, p_repay, "repayment:margin-seal-loan:player", minute)
                ledger_transfer(state, "cargo-revenue", loan["lender"], l_repay, "repayment:margin-seal-loan:lender", minute)
        else:
            ship["status"] = "lost"
            state["traces"].append(
                {"fact": "trace-margin-overdue", "where_or_who": "port-office", "time": minute, "event_seq": seq}
            )
            if loan and loan["state"] == "active":
                loan["state"] = "breached"
                loan["loss_recorded"] = loan["amount"]
        refresh_npc_schedules(state, content)
        return

    if kind == "player_died":
        old_id = state["player"]["id"]
        heir_id = payload.get("heir")
        state["player"]["job"] = None
        state["player"]["dead_predecessors"].append({"id": old_id, "time_of_death": minute, "cause": payload.get("cause", "accident")})
        # Cancel pending proposals
        for prop in state["proposals"].values():
            if prop["status"] == "pending":
                prop["status"] = "cancelled"
        # Refund any unsigned offers made by old player
        for cid, c in state["contracts"].items():
            if c["state"] == "offered" and c.get("offered_by") == old_id:
                c["state"] = "cancelled"
                hold_acct = c["hold_account"]
                if state["balances"].get(hold_acct, 0) > 0:
                    if c["player_share"] > 0:
                        ledger_transfer(state, hold_acct, old_id, c["player_share"], f"death-refund:{cid}:player", minute)
                    if c.get("lender") and c["lender_share"] > 0:
                        ledger_transfer(state, hold_acct, c["lender"], c["lender_share"], f"death-refund:{cid}:lender", minute)
        # Settle estate to heir or public auction
        estate = state["balances"].get(old_id, 0)
        if heir_id and heir_id in state["people"]:
            if estate > 0:
                ledger_transfer(state, old_id, heir_id, estate, f"estate-inheritance:{old_id}->{heir_id}", minute)
            heir_obj = state["people"][heir_id]
            state["player"]["id"] = heir_id
            state["player"]["name"] = heir_obj["name"]
            state["player"]["place"] = heir_obj["place"]
            state["player"]["job"] = heir_obj.get("job")
            state["player"]["heir"] = None
            # Heir keeps ONLY their own knowledge (state["knowledge"][heir_id] is untouched!)
        else:
            if estate > 0:
                ledger_transfer(state, old_id, "public-auction", estate, f"estate-auction:{old_id}", minute)
            new_id = f"arrival-{seq}"
            state["balances"].setdefault(new_id, 0)
            state["knowledge"][new_id] = []
            state["player"]["id"] = new_id
            state["player"]["name"] = "New Arrival"
            state["player"]["place"] = INITIAL_PLAYER_PLACE
            state["player"]["job"] = None
            state["player"]["heir"] = None
        return


def replay_from_log(conn: sqlite3.Connection) -> tuple[dict[str, Any], dict[str, Any]]:
    meta = dict(conn.execute("SELECT key, value FROM meta").fetchall())
    content = json.loads(meta["content_json"])
    seed = int(meta["seed"])
    clock_mode = meta["clock_mode"]
    state = build_initial_state(content, seed, clock_mode)
    for seq, minute, kind, payload_json in conn.execute(
        "SELECT seq, game_minute, kind, payload_json FROM events ORDER BY seq ASC"
    ):
        apply_event(state, content, seq, minute, kind, json.loads(payload_json))
    return state, content


def load_cached_state(conn: sqlite3.Connection) -> tuple[dict[str, Any], dict[str, Any]]:
    meta = dict(conn.execute("SELECT key, value FROM meta").fetchall())
    content = json.loads(meta["content_json"])
    row = conn.execute("SELECT state_json FROM state_cache WHERE id = 1").fetchone()
    if row is None:
        state, content = replay_from_log(conn)
        conn.execute(
            "INSERT OR REPLACE INTO state_cache(id, state_json) VALUES (1, ?)",
            (json.dumps(state, sort_keys=True),),
        )
        return state, content
    return json.loads(row[0]), content


def save_cached_state(conn: sqlite3.Connection, state: dict[str, Any]) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO state_cache(id, state_json) VALUES (1, ?)",
        (json.dumps(state, sort_keys=True),),
    )


def append_and_apply(
    conn: sqlite3.Connection,
    state: dict[str, Any],
    content: dict[str, Any],
    minute: int,
    kind: str,
    payload: dict[str, Any],
) -> int:
    cur = conn.execute(
        "INSERT INTO events(game_minute, kind, payload_json) VALUES (?, ?, ?)",
        (minute, kind, json.dumps(payload, sort_keys=True)),
    )
    seq = int(cur.lastrowid)
    apply_event(state, content, seq, minute, kind, payload)
    return seq


def advance_clock_to(
    conn: sqlite3.Connection,
    state: dict[str, Any],
    content: dict[str, Any],
    target_minute: int,
    *,
    through: bool = False,
) -> dict[str, Any]:
    """Process due events in strict (due_minute, priority, stable_id) order."""
    processed: list[dict[str, Any]] = []
    stopped_reason: str | None = None

    while True:
        due = [q for q in state["due_queue"] if q["due_minute"] <= target_minute]
        if not due:
            break
        due.sort(key=lambda q: (q["due_minute"], q["priority"], q["stable_id"]))
        ev = due[0]
        ev_minute = ev["due_minute"]

        if ev["kind"] == "decision_gate":
            if not through:
                if ev_minute > state["game_minute"]:
                    append_and_apply(conn, state, content, ev_minute, "time_advance", {"to_minute": ev_minute})
                stopped_reason = ev["payload"]["reason"]
                break
            append_and_apply(conn, state, content, ev_minute, "queue_popped", {"stable_id": ev["stable_id"]})
            processed.append({"stable_id": ev["stable_id"], "minute": ev_minute, "skipped": True})
            continue

        append_and_apply(conn, state, content, ev_minute, "queue_popped", {"stable_id": ev["stable_id"]})

        if ev["kind"] == "tunde_signs_margin":
            append_and_apply(conn, state, content, ev_minute, "tunde_signed", ev["payload"])
            processed.append({"stable_id": ev["stable_id"], "minute": ev_minute})

        elif ev["kind"] == "margin_departs":
            loan = state["contracts"].get("margin-seal-loan")
            if loan and loan["state"] == "offered":
                append_and_apply(
                    conn,
                    state,
                    content,
                    ev_minute,
                    "contract_cancelled",
                    {"contract_id": "margin-seal-loan", "reason": "unsigned-at-departure"},
                )
            ship = state["ships"]["patient-margin"]
            resolve_at = ev_minute + (9 * 7 * 1440) if ship["seal_repaired"] else (12 * 7 * 1440)
            append_and_apply(
                conn,
                state,
                content,
                ev_minute,
                "ship_departed",
                {"ship": "patient-margin", "resolve_at": resolve_at},
            )
            processed.append({"stable_id": ev["stable_id"], "minute": ev_minute})

        elif ev["kind"] == "margin_resolve":
            repaired = bool(ev["payload"].get("repaired"))
            seed = state["seed"]
            if repaired:
                roll = deterministic_roll(seed, "patient-margin:repaired")
                outcome = "returned" if roll < 0.75 else "overdue"
            else:
                roll = deterministic_roll(seed, "patient-margin:unrepaired")
                outcome = "returned" if roll < 0.5 else "overdue"
            append_and_apply(
                conn,
                state,
                content,
                ev_minute,
                "situation_resolved",
                {"ship": "patient-margin", "outcome": outcome, "roll": round(roll, 6)},
            )
            processed.append({"stable_id": ev["stable_id"], "minute": ev_minute, "outcome": outcome})

    if stopped_reason is None and target_minute > state["game_minute"]:
        append_and_apply(conn, state, content, target_minute, "time_advance", {"to_minute": target_minute})

    return {
        "game_minute": state["game_minute"],
        "time": format_game_time(state["game_minute"]),
        "processed_events": processed,
        "stopped_for_decision": stopped_reason is not None,
        "stop_reason": stopped_reason,
    }


def apply_real_clock_elapsed(conn: sqlite3.Connection, state: dict[str, Any], content: dict[str, Any]) -> None:
    if state["clock_mode"] != "real":
        return
    row = conn.execute("SELECT value FROM meta WHERE key = 'last_wall_time'").fetchone()
    now_ts = time.time()
    if row is not None:
        elapsed_min = int((now_ts - float(row[0])) // 60)
        if elapsed_min > 0:
            advance_clock_to(conn, state, content, state["game_minute"] + elapsed_min, through=True)
    conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('last_wall_time', ?)", (str(now_ts),))


def player_known_fact_ids(state: dict[str, Any]) -> set[str]:
    pid = state["player"]["id"]
    return {c["fact"] for c in state["knowledge"].get(pid, [])}


def player_visible_claims(state: dict[str, Any], fact_id: str) -> list[dict[str, Any]]:
    """Return player's own claims for fact_id, shielding private sources once publicly confirmed."""
    pid = state["player"]["id"]
    claims = [c for c in state["knowledge"].get(pid, []) if c["fact"] == fact_id]
    non_private = [c for c in claims if not c.get("keep_source_private")]
    if non_private:
        return non_private
    return [
        {
            "fact": c["fact"],
            "believes": c["believes"],
            "source": "private-source" if c.get("keep_source_private") else c["source"],
            "time": c["time"],
            "event_seq": c["event_seq"],
        }
        for c in claims
    ]


def public_traces_at(state: dict[str, Any], content: dict[str, Any], place_id: str | None = None) -> list[dict[str, Any]]:
    out = []
    for tr in state["traces"]:
        if place_id is not None and tr["where_or_who"] != place_id:
            continue
        fobj = content["facts"].get(tr["fact"], {})
        if fobj.get("hidden"):
            continue
        out.append(
            {
                "fact": tr["fact"],
                "statement": fobj.get("statement", ""),
                "where_or_who": tr["where_or_who"],
                "time": format_game_time(tr["time"]),
            }
        )
    return out


def build_public_brief(state: dict[str, Any], content: dict[str, Any]) -> dict[str, Any]:
    pid = state["player"]["id"]
    place_id = state["player"]["place"]
    place = content["places"][place_id]
    present = [
        {"id": p["id"], "name": p["name"], "job": p["job"].get("title", "")}
        for p in sorted(state["people"].values(), key=lambda x: x["id"])
        if p["alive"] and p["place"] == place_id and p["id"] != pid
    ]
    known_facts = []
    seen: set[str] = set()
    for claim in state["knowledge"].get(pid, []):
        fid = claim["fact"]
        if fid in seen:
            continue
        seen.add(fid)
        vis = player_visible_claims(state, fid)
        fobj = content["facts"].get(fid, {})
        known_facts.append(
            {
                "fact": fid,
                "statement": fobj.get("statement", ""),
                "sources": [c["source"] for c in vis],
            }
        )
    return {
        "time": format_game_time(state["game_minute"]),
        "game_minute": state["game_minute"],
        "player": {
            "id": pid,
            "name": state["player"]["name"],
            "place": place_id,
            "money": state["balances"].get(pid, 0),
            "job": state["player"]["job"],
            "heir": state["player"]["heir"],
        },
        "place": {"id": place_id, "name": place["name"], "description": place["description"]},
        "people_here": present,
        "known_facts": known_facts,
        "open_promises": [p for p in state["promises"].values() if p["status"] == "open"],
        "traces": public_traces_at(state, content),
        "recent_transcripts": state["transcripts"][-10:],
    }


def build_storyteller_brief(state: dict[str, Any], content: dict[str, Any]) -> dict[str, Any]:
    hidden = [
        {"id": fid, "statement": f["statement"], "about": f.get("about", [])}
        for fid, f in sorted(content["facts"].items())
        if f.get("hidden")
    ]
    return {
        "hidden_facts": hidden,
        "situations": state["situations"],
        "ships": state["ships"],
        "all_knowledge": state["knowledge"],
        "contracts": state["contracts"],
    }


def run_check(conn: sqlite3.Connection, state: dict[str, Any], content: dict[str, Any]) -> dict[str, Any]:
    issues: list[str] = []
    integrity = conn.execute("PRAGMA integrity_check;").fetchone()[0]
    if integrity != "ok":
        issues.append(f"SQLite integrity_check failed: {integrity}")

    total_debits = sum(e["amount"] for e in state["ledger"])
    total_credits = sum(e["amount"] for e in state["ledger"])
    net_sum = sum(state["balances"].values())
    if net_sum != 0:
        issues.append(f"Balances do not sum to zero: {net_sum}")

    for acct, bal in state["balances"].items():
        if acct not in {"world-treasury", "cargo-revenue"} and bal < 0:
            issues.append(f"Negative balance on account {acct}: {bal}")

    for person_id, claims in state["knowledge"].items():
        for c in claims:
            if not c.get("source") or not isinstance(c["source"], str):
                issues.append(f"Knowledge without source for {person_id}: {c}")
            if c.get("time") is None or c["time"] < 0:
                issues.append(f"Invalid knowledge timestamp for {person_id}: {c}")

    rebuilt_state, _ = replay_from_log(conn)
    if json.dumps(rebuilt_state, sort_keys=True) != json.dumps(state, sort_keys=True):
        issues.append("Live state diverges from rebuilt event-log state.")

    return {
        "ok": len(issues) == 0,
        "issues": issues,
        "ledger_balanced": net_sum == 0 and total_debits == total_credits,
        "knowledge_sourced": not any("Knowledge without source" in i for i in issues),
        "rebuild_matches_live": not any("diverges" in i for i in issues),
        "event_count": conn.execute("SELECT COUNT(*) FROM events").fetchone()[0],
    }


def split_global_flags(argv: list[str]) -> tuple[Path | None, bool, bool, list[str]]:
    save_path: Path | None = None
    json_mode = False
    storyteller = False
    rest: list[str] = []
    i = 0
    while i < len(argv):
        tok = argv[i]
        if tok == "--save":
            if i + 1 >= len(argv):
                raise Fault("--save requires a file path")
            save_path = Path(argv[i + 1])
            i += 2
        elif tok == "--json":
            json_mode = True
            i += 1
        elif tok == "--storyteller":
            storyteller = True
            i += 1
        else:
            rest.append(tok)
            i += 1
    return save_path, json_mode, storyteller, rest


def parse_flag(args: list[str], flag: str, *, required: bool = False) -> tuple[str | None, list[str]]:
    out: list[str] = []
    val: str | None = None
    i = 0
    while i < len(args):
        if args[i] == flag:
            if i + 1 >= len(args):
                raise Fault(f"{flag} requires a value")
            val = args[i + 1]
            i += 2
        else:
            out.append(args[i])
            i += 1
    if required and val is None:
        raise Fault(f"Missing required flag {flag}")
    return val, out


def parse_bool_flag(args: list[str], flag: str) -> tuple[bool, list[str]]:
    present = flag in args
    return present, [a for a in args if a != flag]


def execute(argv: list[str]) -> tuple[int, dict[str, Any], bool]:
    save_path, json_mode, storyteller, rest = split_global_flags(argv)
    if save_path is None:
        raise Fault("Missing --save <file>")
    if not rest:
        raise Fault("Missing command")
    cmd = rest[0]
    args = rest[1:]

    if cmd == "new":
        seed_str, args = parse_flag(args, "--seed", required=True)
        content_str, args = parse_flag(args, "--content", required=True)
        clock_mode, args = parse_flag(args, "--clock")
        clock_mode = clock_mode or "test"
        if clock_mode not in {"test", "real"}:
            raise Fault(f"Invalid --clock: {clock_mode}")
        try:
            seed = int(seed_str)  # type: ignore[arg-type]
        except ValueError as exc:
            raise Fault(f"Invalid --seed: {seed_str}") from exc
        content = load_content_dir(Path(content_str))  # type: ignore[arg-type]
        if save_path.exists():
            save_path.unlink()
        conn = open_db(save_path, must_exist=False)
        try:
            conn.execute("BEGIN IMMEDIATE;")
            init_schema(conn)
            conn.execute("INSERT INTO meta(key, value) VALUES ('seed', ?)", (str(seed),))
            conn.execute("INSERT INTO meta(key, value) VALUES ('clock_mode', ?)", (clock_mode,))
            conn.execute("INSERT INTO meta(key, value) VALUES ('engine_version', ?)", (ENGINE_VERSION,))
            conn.execute("INSERT INTO meta(key, value) VALUES ('content_json', ?)", (json.dumps(content, sort_keys=True),))
            conn.execute("INSERT INTO meta(key, value) VALUES ('last_wall_time', ?)", (str(time.time()),))
            state = build_initial_state(content, seed, clock_mode)
            append_and_apply(conn, state, content, 0, "game_init", {"seed": seed})
            save_cached_state(conn, state)
            conn.execute("COMMIT;")
            opening_text = (content.get("opening") or {}).get("text", "")
            return 0, {
                "ok": True,
                "data": {
                    "seed": seed,
                    "clock": clock_mode,
                    "time": format_game_time(0),
                    "place": state["player"]["place"],
                    "money": state["balances"][state["player"]["id"]],
                    "opening": opening_text,
                },
            }, json_mode
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK;")
            raise
        finally:
            conn.close()

    conn = open_db(save_path, must_exist=True)
    try:
        conn.execute("BEGIN IMMEDIATE;")
        state, content = load_cached_state(conn)
        apply_real_clock_elapsed(conn, state, content)

        data = dispatch_command(conn, state, content, cmd, args, storyteller=storyteller)
        save_cached_state(conn, state)
        conn.execute("COMMIT;")
        return 0, {"ok": True, "data": data}, json_mode
    except Refusal as exc:
        if conn.in_transaction:
            conn.execute("ROLLBACK;")
        return 2, {"ok": False, "reason": str(exc)}, json_mode
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK;")
        raise
    finally:
        conn.close()


def dispatch_command(
    conn: sqlite3.Connection,
    state: dict[str, Any],
    content: dict[str, Any],
    cmd: str,
    args: list[str],
    *,
    storyteller: bool,
) -> dict[str, Any]:
    minute = state["game_minute"]
    pid = state["player"]["id"]

    if cmd == "help":
        return {
            "summary": "You can look around, talk to people here, walk to nearby places, wait for time to pass, check available actions, take work, pay scrip, make promises, or name an heir.",
            "suggestions": [
                "look — see where you are, who is here, and nearby places with walking times and hours",
                "talk PERSON --topic TEXT — speak with someone present using their name or description",
                "move PLACE — walk to a connected place using its name",
                "act — see specific actions you can take here right now",
                "wait DURATION — let minutes, hours, days, or weeks pass (e.g. 2h, 1d)",
                "pay PERSON AMOUNT --for TEXT — propose paying someone scrip",
                "job list — check open work",
                "heir name PERSON — register a living resident as your heir",
            ],
        }

    if cmd == "look":
        place_id = state["player"]["place"]
        place = content["places"][place_id]
        known_names = set(state["player"].get("known_names", []))
        present = []
        for p in sorted(state["people"].values(), key=lambda x: x["id"]):
            if p["alive"] and p["place"] == place_id and p["id"] != pid:
                is_known = p["id"] in known_names or storyteller
                present.append(
                    {
                        "id": p["id"],
                        "display": p["name"] if is_known else p.get("description", p["name"]),
                        "name": p["name"] if is_known else None,
                        "description": p.get("description", p["job"].get("title", "")),
                        "job": p["job"].get("title", ""),
                    }
                )
        exits_info = []
        for ex in place.get("exits", []):
            dest = content["places"].get(ex["to"], {})
            exits_info.append(
                {
                    "to": ex["to"],
                    "name": dest.get("name", ex["to"]),
                    "minutes": ex["minutes"],
                    "open_hours": dest.get("open_hours"),
                }
            )
        return {
            "time": format_game_time(minute),
            "game_minute": minute,
            "place": {
                "id": place_id,
                "name": place["name"],
                "description": place["description"],
                "exits": exits_info,
                "open_hours": place.get("open_hours"),
                "open": is_place_open(place, minute),
            },
            "people": present,
            "traces": public_traces_at(state, content, place_id),
        }

    if cmd == "act":
        if not args:
            avail = list_available_actions(state, content, include_unpointed_leads=False)
            return {
                "place": state["player"]["place"],
                "actions": [
                    {"id": a["id"], "label": a["label"], "cost": a["cost"]}
                    for a in avail
                ],
            }
        # Asking by ID or in plain words also accepts unpointed leads (but NEVER unlearned-fact-gated actions!).
        query = " ".join(args).strip()
        qlow = query.lower()
        qwords = set(re.findall(r"[a-z0-9]+", qlow))
        avail_all = list_available_actions(state, content, include_unpointed_leads=True)
        match = next((a for a in avail_all if a["id"] == query or a["label"].lower() == qlow), None)
        if match is None and qwords:
            # Match plain-word ask against action label tokens
            best: tuple[int, dict[str, Any]] | None = None
            for a in avail_all:
                lwords = set(re.findall(r"[a-z0-9]+", a["label"].lower()))
                overlap = len(qwords & lwords)
                if overlap >= 2 and (best is None or overlap > best[0]):
                    best = (overlap, a)
            if best is not None:
                match = best[1]
        if match is None:
            # Player-safe filter BEFORE lookup: unknown action and unlearned-fact-gated action give identical refusal!
            raise Refusal(GENERIC_ACTION_REFUSAL)
        cost_money = int(match.get("cost", {}).get("money", 0))
        if cost_money > 0 and state["balances"].get(pid, 0) < cost_money:
            raise Refusal("Insufficient funds for this action.")
        return create_proposal(
            conn,
            state,
            content,
            "act",
            {
                "action_id": match["id"],
                "situation": match["situation"],
                "cost_money": cost_money,
                "cost_minutes": int(match.get("cost", {}).get("minutes", 0)),
                "effects": match["effects"],
                "bindings": match["bindings"],
            },
        )

    if cmd == "attempt":
        text, args = parse_flag(args, "--text", required=True)
        effects_raw, args = parse_flag(args, "--effects", required=True)
        try:
            effects = json.loads(effects_raw)  # type: ignore[arg-type]
        except json.JSONDecodeError as exc:
            raise Refusal(f"Invalid JSON for --effects: {exc}") from exc
        validated = validate_attempt_effects(state, content, effects)
        return create_proposal(
            conn,
            state,
            content,
            "attempt",
            {"text": text, "effects": validated, "improvised": True},
        )

    if cmd == "people":
        place_id = state["player"]["place"]
        out = []
        for p in sorted(state["people"].values(), key=lambda x: x["id"]):
            if not storyteller and (not p["alive"] or p["place"] != place_id):
                continue
            item: dict[str, Any] = {
                "id": p["id"],
                "name": p["name"],
                "place": p["place"],
                "job": p["job"].get("title", ""),
                "alive": p["alive"],
            }
            if storyteller:
                item["money"] = state["balances"].get(p["id"], 0)
                item["knows"] = state["knowledge"].get(p["id"], [])
            out.append(item)
        return {"place": place_id, "people": out}

    if cmd == "move":
        if not args:
            raise Fault("move requires PLACE")
        raw_dest = " ".join(args)
        dest_id = resolve_place_ref(content, raw_dest)
        if dest_id is None:
            raise Refusal(f"Unknown place: {raw_dest}")
        cur_id = state["player"]["place"]
        if dest_id == cur_id:
            raise Refusal(f"Already at {dest_id}.")
        cur_place = content["places"][cur_id]
        exit_match = next((e for e in cur_place.get("exits", []) if e["to"] == dest_id), None)
        if exit_match is None:
            raise Refusal(f"No direct exit from {cur_id} to {dest_id}.")
        travel = int(exit_match["minutes"])
        dest_place = content["places"][dest_id]
        if not is_place_open(dest_place, minute + travel):
            raise Refusal(f"{dest_place['name']} is closed at {format_game_time(minute + travel)}.")
        advance_clock_to(conn, state, content, minute + travel, through=True)
        append_and_apply(conn, state, content, minute + travel, "move", {"from_place": cur_id, "to_place": dest_id, "to_minute": minute + travel})
        return {"place": dest_id, "name": dest_place["name"], "time": format_game_time(state["game_minute"]), "game_minute": state["game_minute"]}

    if cmd == "wait":
        through, args = parse_bool_flag(args, "--through")
        if not args:
            raise Fault("wait requires DURATION")
        delta = parse_duration(args[0])
        return advance_clock_to(conn, state, content, minute + delta, through=through)

    if cmd == "talk":
        topic, args = parse_flag(args, "--topic", required=True)
        if not args:
            raise Fault("talk requires PERSON")
        raw_target = " ".join(args)
        target_id = resolve_person_ref(state, raw_target)
        if target_id is None or target_id not in state["people"]:
            raise Refusal(f"Unknown person: {raw_target}")
        target = state["people"][target_id]
        if not target["alive"] or target["place"] != state["player"]["place"]:
            raise Refusal(f"{target['name']} is not here.")
        topic_words = set(re.findall(r"[a-z0-9]+", (topic or "").lower()))
        shared: list[dict[str, Any]] = []
        learned_events: list[dict[str, Any]] = []
        for claim in state["knowledge"].get(target_id, []):
            ww = claim.get("willing_when", "always")
            if ww == "never":
                continue
            allowed = ww == "always"
            if ww.startswith("topic:"):
                kws = {w.strip().lower() for w in ww[6:].split(",") if w.strip()}
                allowed = bool(topic_words & kws)
            if not allowed:
                continue
            fobj = content["facts"].get(claim["fact"], {})
            shared.append({"fact": claim["fact"], "statement": fobj.get("statement", ""), "believes": claim["believes"]})
            learned_events.append(
                {
                    "fact": claim["fact"],
                    "source": target_id,
                    "keep_source_private": bool(claim.get("keep_source_private", False)),
                }
            )
        # Always record meeting the person so their name becomes known
        append_and_apply(conn, state, content, minute, "talk_learned", {"with": target_id, "topic": topic, "learned": learned_events})
        return {"person": target_id, "name": target["name"], "topic": topic, "shared": shared}

    if cmd == "tell":
        fact_id, args = parse_flag(args, "--fact", required=True)
        if not args:
            raise Fault("tell requires PERSON")
        raw_target = " ".join(args)
        # Filter against player knowledge BEFORE looking up fact_id in content!
        known = player_known_fact_ids(state)
        if fact_id not in known:
            raise Refusal(GENERIC_UNKNOWN_REFUSAL)
        target_id = resolve_person_ref(state, raw_target)
        if target_id is None or target_id not in state["people"]:
            raise Refusal(f"Unknown person: {raw_target}")
        if state["people"][target_id]["place"] != state["player"]["place"]:
            raise Refusal(f"{state['people'][target_id]['name']} is not here.")
        return create_proposal(conn, state, content, "tell", {"to": target_id, "fact": fact_id})

    if cmd == "record":
        with_person, args = parse_flag(args, "--with", required=True)
        text, args = parse_flag(args, "--text", required=True)
        seq = append_and_apply(conn, state, content, minute, "transcript", {"with": with_person, "text": text})
        return {"recorded": True, "seq": seq, "with": with_person, "text": text}

    if cmd == "pay":
        memo, args = parse_flag(args, "--for", required=True)
        if len(args) < 2:
            raise Fault("pay requires PERSON AMOUNT")
        amt_str = args[-1]
        raw_target = " ".join(args[:-1])
        target_id = resolve_person_ref(state, raw_target)
        if target_id == pid:
            raise Refusal("Cannot pay yourself.")
        if target_id is None or target_id not in state["people"]:
            raise Refusal(f"Unknown recipient: {raw_target}")
        try:
            amount = int(amt_str)
        except ValueError as exc:
            raise Refusal(f"Invalid payment amount: {amt_str}") from exc
        if amount <= 0:
            raise Refusal("Payment amount must be positive.")
        if state["balances"].get(pid, 0) < amount:
            raise Refusal("Insufficient funds.")
        return create_proposal(conn, state, content, "pay", {"to": target_id, "amount": amount, "for": memo})

    if cmd == "contract":
        if not args:
            raise Fault("contract requires offer|sign|show|cancel")
        sub = args[0]
        sub_args = args[1:]
        if sub == "show":
            if sub_args:
                cid = sub_args[0]
                if cid not in state["contracts"]:
                    raise Refusal(f"Unknown contract: {cid}")
                c = state["contracts"][cid]
                return {"contract": {**c, "hold_balance": state["balances"].get(c["hold_account"], 0)}}
            return {
                "contracts": [
                    {**c, "hold_balance": state["balances"].get(c["hold_account"], 0)}
                    for c in sorted(state["contracts"].values(), key=lambda x: x["id"])
                ]
            }
        if sub == "offer":
            if not sub_args:
                raise Fault("contract offer requires CONTRACT_ID")
            cid = sub_args[0]
            if cid not in state["contracts"]:
                raise Refusal(f"Unknown contract: {cid}")
            c = state["contracts"][cid]
            if c["state"] != "available":
                raise Refusal(f"Contract {cid} cannot be offered in state {c['state']}.")
            if c.get("deadline_minute") is not None and minute >= c["deadline_minute"]:
                raise Refusal(f"Contract {cid} deadline has passed.")
            if state["balances"].get(pid, 0) < c["player_share"]:
                raise Refusal("Insufficient funds for contract offer.")
            if c.get("lender") and state["balances"].get(c["lender"], 0) < c["lender_share"]:
                raise Refusal("Co-lender has insufficient funds.")
            return create_proposal(conn, state, content, "contract_offer", {"contract_id": cid})
        if sub == "sign":
            signer, sub_args = parse_flag(sub_args, "--by")
            if not sub_args:
                raise Fault("contract sign requires CONTRACT_ID")
            cid = sub_args[0]
            if cid not in state["contracts"]:
                raise Refusal(f"Unknown contract: {cid}")
            c = state["contracts"][cid]
            if c["state"] in {"signed", "active", "fulfilled", "breached", "cancelled"}:
                raise Refusal(f"Contract {cid} is already {c['state']}.")
            if c.get("deadline_minute") is not None and minute >= c["deadline_minute"]:
                raise Refusal(f"Contract {cid} deadline has passed.")
            if signer is not None:
                if c["state"] != "offered":
                    raise Refusal(f"Contract {cid} must be offered before {signer} can sign.")
                if signer != c.get("signer"):
                    raise Refusal(f"{signer} is not authorized to sign {cid}.")
                append_and_apply(conn, state, content, minute, "contract_npc_signed", {"contract_id": cid, "signer": signer})
                return {"contract": {**state["contracts"][cid], "hold_balance": state["balances"].get(c["hold_account"], 0)}}
            if c["kind"] == "escrow-loan":
                raise Refusal(f"Contract {cid} requires {c['signer']} to sign (--by {c['signer']}).")
            return create_proposal(conn, state, content, "contract_sign", {"contract_id": cid})
        if sub == "cancel":
            if not sub_args:
                raise Fault("contract cancel requires CONTRACT_ID")
            cid = sub_args[0]
            if cid not in state["contracts"]:
                raise Refusal(f"Unknown contract: {cid}")
            c = state["contracts"][cid]
            if c["state"] != "offered":
                raise Refusal(f"Contract {cid} cannot be cancelled in state {c['state']}.")
            append_and_apply(conn, state, content, minute, "contract_cancelled", {"contract_id": cid, "reason": "cancelled"})
            return {"contract": {**state["contracts"][cid], "hold_balance": state["balances"].get(c["hold_account"], 0)}}
        raise Fault(f"Unknown contract subcommand: {sub}")

    if cmd == "job":
        if not args:
            raise Fault("job requires list|take|quit")
        sub = args[0]
        sub_args = args[1:]
        if sub == "list":
            return {"current": state["player"]["job"], "available": list(state["jobs_catalog"].values())}
        if sub == "take":
            if not sub_args:
                raise Fault("job take requires JOB_ID")
            jid = sub_args[0]
            if jid not in state["jobs_catalog"]:
                raise Refusal(f"Unknown job: {jid}")
            if state["player"]["job"] is not None:
                raise Refusal("Already hold a job; quit first.")
            prop = create_proposal(conn, state, content, "job_take", {"job_id": jid})
            if not state["player"].get("seen_job_notice"):
                prop["notice"] = "Taking this shift commits several hours of your day; others will keep acting on their own schedules meanwhile."
            return prop
        if sub == "quit":
            if state["player"]["job"] is None:
                raise Refusal("No active job to quit.")
            append_and_apply(conn, state, content, minute, "job_quit", {})
            return {"quit": True}
        raise Fault(f"Unknown job subcommand: {sub}")

    if cmd == "promise":
        if not args:
            raise Fault("promise requires list|add|keep|break")
        sub = args[0]
        sub_args = args[1:]
        if sub == "list":
            return {"promises": list(state["promises"].values())}
        if sub == "add":
            to_person, sub_args = parse_flag(sub_args, "--to", required=True)
            text, sub_args = parse_flag(sub_args, "--text", required=True)
            resolved = resolve_person_ref(state, to_person or "")
            if resolved is None or resolved not in state["people"]:
                raise Refusal(f"Unknown person: {to_person}")
            return create_proposal(conn, state, content, "promise_add", {"to": resolved, "text": text})
        if sub in {"keep", "break"}:
            if not sub_args:
                raise Fault(f"promise {sub} requires PROMISE_ID")
            pr_id = sub_args[0]
            if pr_id not in state["promises"]:
                raise Refusal(f"Unknown promise: {pr_id}")
            if state["promises"][pr_id]["status"] != "open":
                raise Refusal(f"Promise {pr_id} is already {state['promises'][pr_id]['status']}.")
            new_status = "kept" if sub == "keep" else "broken"
            append_and_apply(conn, state, content, minute, "promise_updated", {"promise_id": pr_id, "status": new_status})
            return {"promise": state["promises"][pr_id]}
        raise Fault(f"Unknown promise subcommand: {sub}")

    if cmd == "heir":
        if len(args) < 2 or args[0] != "name":
            raise Fault("heir requires: heir name PERSON")
        raw_person = " ".join(args[1:])
        person = resolve_person_ref(state, raw_person)
        if person == pid:
            raise Refusal("Cannot name yourself as your own heir.")
        if person is None or person not in state["people"] or not state["people"][person]["alive"]:
            raise Refusal(f"Unknown or ineligible heir: {raw_person}")
        prop = create_proposal(conn, state, content, "heir_name", {"person": person})
        if not state["player"].get("seen_heir_notice"):
            prop["notice"] = "Under Ceres law, a named heir inherits what remains of your estate after debts if you die, and keeps only their own knowledge."
        return prop

    if cmd == "confirm":
        by_player, args = parse_flag(args, "--by-player")
        if not args:
            raise Fault("confirm requires PROPOSAL_ID")
        prop_id = args[0]
        prop = state["proposals"].get(prop_id)
        if prop is None or prop["status"] != "pending":
            raise Refusal(f"No pending proposal: {prop_id}")
        action = prop["action"]
        params = prop["params"]
        extra: dict[str, Any] = {"proposal_id": prop_id, "by_player": by_player or ""}

        # Re-validate atomically at confirm time!
        if action == "pay":
            if state["balances"].get(pid, 0) < int(params["amount"]):
                raise Refusal("Insufficient funds.")
        elif action == "contract_offer":
            c = state["contracts"][params["contract_id"]]
            if c["state"] != "available":
                raise Refusal(f"Contract {c['id']} is no longer available.")
            if state["balances"].get(pid, 0) < c["player_share"]:
                raise Refusal("Insufficient funds for contract offer.")
        elif action == "contract_sign":
            c = state["contracts"][params["contract_id"]]
            if c["state"] != "available":
                raise Refusal(f"Contract {c['id']} is no longer signable.")
        elif action == "job_take":
            if state["player"]["job"] is not None:
                raise Refusal("Already hold a job.")
        elif action == "promise_add":
            extra["promise_id"] = f"prom-{state['promise_counter'] + 1}"
        elif action == "tell":
            vis = player_visible_claims(state, params["fact"])
            if not vis:
                raise Refusal(GENERIC_UNKNOWN_REFUSAL)
            non_priv = [c["source"] for c in vis if c["source"] != "private-source"]
            extra["effective_source"] = non_priv[0] if non_priv else f"told-by:{pid}"

        elif action == "attempt":
            validate_attempt_effects(state, content, params.get("effects", []))
            extra["improvised"] = True
            extra["text"] = params.get("text", "")
        elif action == "act":
            cost_money = int(params.get("cost_money", 0))
            if cost_money > 0 and state["balances"].get(pid, 0) < cost_money:
                raise Refusal("Insufficient funds for this action.")

        append_and_apply(conn, state, content, minute, "proposal_confirmed", extra)
        return {
            "confirmed": True,
            "proposal_id": prop_id,
            "action": action,
            "by_player": by_player or "",
            "improvised": bool(extra.get("improvised", False)),
        }

    if cmd == "decline":
        if not args:
            raise Fault("decline requires PROPOSAL_ID")
        prop_id = args[0]
        prop = state["proposals"].get(prop_id)
        if prop is None or prop["status"] != "pending":
            raise Refusal(f"No pending proposal: {prop_id}")
        append_and_apply(conn, state, content, minute, "proposal_declined", {"proposal_id": prop_id})
        return {"declined": True, "proposal_id": prop_id}

    if cmd == "death":
        cause, _ = parse_flag(args, "--cause")
        old_id = state["player"]["id"]
        heir_id = state["player"]["heir"]
        append_and_apply(conn, state, content, minute, "player_died", {"deceased": old_id, "heir": heir_id, "cause": cause or "accident"})
        return {
            "deceased": old_id,
            "new_player": state["player"]["id"],
            "inherited_by": heir_id,
            "money": state["balances"].get(state["player"]["id"], 0),
        }

    if cmd == "history":
        about_id, args = parse_flag(args, "--about")
        search, args = parse_flag(args, "--search")
        known = player_known_fact_ids(state)
        items: list[dict[str, Any]] = []
        for seq, ev_min, kind, pjson in conn.execute("SELECT seq, game_minute, kind, payload_json FROM events ORDER BY seq ASC"):
            payload = json.loads(pjson)
            if not storyteller:
                # Filter BEFORE search/about!
                if kind in {"queue_popped", "time_advance"}:
                    continue
                if kind == "talk_learned":
                    visible_learned = [l for l in payload.get("learned", []) if l["fact"] in known]
                    if not visible_learned:
                        continue
                    safe_learned = [
                        {
                            "fact": l["fact"],
                            "source": "private-source" if l.get("keep_source_private") else l["source"],
                        }
                        for l in visible_learned
                    ]
                    payload = {"with": payload["with"], "topic": payload["topic"], "learned": safe_learned}
            entry = {"seq": seq, "time": format_game_time(ev_min), "game_minute": ev_min, "kind": kind, "payload": payload}
            blob = json.dumps(entry, sort_keys=True).lower()
            if about_id and about_id.lower() not in blob:
                continue
            if search and search.lower() not in blob:
                continue
            items.append(entry)
        return {"events": items}

    if cmd == "why":
        if not args:
            raise Fault("why requires FACT_ID")
        fact_id = args[0]
        if storyteller:
            fobj = content["facts"].get(fact_id)
            if fobj is None:
                raise Refusal(GENERIC_UNKNOWN_REFUSAL)
            all_claims = {p: [c for c in cs if c["fact"] == fact_id] for p, cs in state["knowledge"].items()}
            all_claims = {p: cs for p, cs in all_claims.items() if cs}
            return {"fact": fact_id, "statement": fobj["statement"], "claims_by_person": all_claims}
        # Player-safe: filter BEFORE lookup so hidden and unknown ids give the exact same refusal!
        known = player_known_fact_ids(state)
        if fact_id not in known:
            raise Refusal(GENERIC_UNKNOWN_REFUSAL)
        fobj = content["facts"].get(fact_id, {})
        return {
            "fact": fact_id,
            "statement": fobj.get("statement", ""),
            "chain": player_visible_claims(state, fact_id),
        }

    if cmd == "ledger":
        total = sum(e["amount"] for e in state["ledger"])
        return {
            "balances": dict(sorted(state["balances"].items())),
            "entries": list(state["ledger"]),
            "total_debits": total,
            "total_credits": total,
            "balanced": sum(state["balances"].values()) == 0,
        }

    if cmd == "check":
        return run_check(conn, state, content)

    if cmd == "rebuild":
        rebuilt, _ = replay_from_log(conn)
        state.clear()
        state.update(rebuilt)
        return {"rebuilt": True, "game_minute": state["game_minute"], "time": format_game_time(state["game_minute"])}

    if cmd == "brief":
        pub = build_public_brief(state, content)
        if storyteller:
            return {"public": pub, "storyteller_only": build_storyteller_brief(state, content)}
        return {"public": pub}

    raise Fault(f"Unknown command: {cmd}")


def create_proposal(
    conn: sqlite3.Connection,
    state: dict[str, Any],
    content: dict[str, Any],
    action: str,
    params: dict[str, Any],
) -> dict[str, Any]:
    prop_id = f"prop-{state['proposal_counter'] + 1}"
    append_and_apply(
        conn,
        state,
        content,
        state["game_minute"],
        "proposal_created",
        {"proposal_id": prop_id, "action": action, "params": params},
    )
    return {"proposal_id": prop_id, "status": "proposed", "action": action, "params": params}


def format_text(payload: dict[str, Any]) -> str:
    if not payload.get("ok"):
        return f"REFUSED: {payload.get('reason', 'unknown')}"
    return json.dumps(payload["data"], indent=2, sort_keys=True)


def main(argv: list[str] | None = None) -> int:
    try:
        rc, payload, json_mode = execute(sys.argv[1:] if argv is None else argv)
        if json_mode:
            sys.stdout.write(json.dumps(payload, sort_keys=True) + "\n")
        else:
            sys.stdout.write(format_text(payload) + "\n")
        return rc
    except Fault as exc:
        sys.stderr.write(f"FAULT: {exc}\n")
        return 1
    except Exception as exc:  # pragma: no cover
        sys.stderr.write(f"FAULT: {exc}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
