#!/usr/bin/env python3
"""Random-play soak tester, independent DB invariant checker, and command-list shrinker.

Twelfth additions (Part 4):
- Plays random legal CLI commands weighted toward deaths, departures, ship loss,
  interruptions, and recasts.
- Runs both the engine's `check` and an independent SQLite-direct implementation of
  the Part 3 living-world invariants (computed straight from the database without
  calling engine invariant helpers).
- On failure, shrinks the failing command list via delta debugging (with dynamic
  proposal/contract ID remapping) and prints the seed and shortest CLI reproduction.

Usage:
    python3 tools/soak.py --seeds 20 --steps 90 --workers 4
    python3 tools/soak.py --seed-list 1,3,7,19 --steps 80
    python3 tools/soak.py --check-only /path/to/save.db
"""

from __future__ import annotations

import argparse
import concurrent.futures
import contextlib
import hashlib
import io
import json
import os
import random
import shutil
import sqlite3
import sys
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
CONTENT_DIR = REPO_ROOT / "content"

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import methuselah.cli as methuselah_cli  # noqa: E402


# ---------- Scratch Directory (strictly outside /tmp) ----------


def get_soak_scratch(tag: str = "run") -> Path:
    base = Path.home() / ".cache" / "agent-targets" / "methuselah-work" / "soak"
    if str(base) == "/tmp" or str(base).startswith("/tmp/"):
        raise RuntimeError(f"Refusing to put soak scratch in /tmp: {base}")
    path = base / f"{tag}-p{os.getpid()}-{uuid.uuid4().hex[:8]}"
    path.mkdir(parents=True, exist_ok=True)
    return path


# ---------- Pure Time Helper (independent of methuselah.clock) ----------


def _parse_iso(ts: str) -> datetime:
    s = ts.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    return datetime.fromisoformat(s).astimezone(timezone.utc)


def _sub_minutes(ts: str, minutes: int) -> str:
    dt = _parse_iso(ts) - timedelta(minutes=minutes)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _minutes_between(t1: str, t2: str) -> int:
    return int((_parse_iso(t2) - _parse_iso(t1)).total_seconds() // 60)


# ---------- Independent Part 3 & Core DB Invariants ----------


@dataclass(frozen=True)
class Violation:
    code: str
    detail: str
    bucket: str = ""

    def bucket_key(self) -> str:
        return self.bucket or self.code


def check_db_invariants(db_path: Path) -> list[Violation]:
    """Check core and Twelfth-additions Part 3 invariants directly from SQLite tables.

    Computes every check from raw SQL queries without calling methuselah engine helpers.
    """
    violations: list[Violation] = []
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        meta = {str(r["key"]): str(r["value"]) for r in conn.execute("SELECT key, value FROM state_meta").fetchall()}
        current_time = meta.get("current_time", "")
        active_player_id = meta.get("player_id", "")

        # 1. Event log chain & monotonic timestamps
        prev_hash = "0" * 64
        prev_time = ""
        events_rows = conn.execute(
            "SELECT seq, sim_time, event_type, actor_id, location_id, payload_json, prev_hash, event_hash "
            "FROM events ORDER BY seq ASC"
        ).fetchall()
        for ev in events_rows:
            if str(ev["prev_hash"]) != prev_hash:
                violations.append(Violation("INV_CHAIN_BROKEN", f"seq={ev['seq']} prev_hash mismatch"))
                break
            prev_hash = str(ev["event_hash"])
            st = str(ev["sim_time"])
            if prev_time and st < prev_time:
                violations.append(
                    Violation("INV_HISTORY_NONMONOTONIC", f"seq={ev['seq']} time {st} < previous {prev_time}")
                )
                break
            prev_time = st

        # 2. Ledger zero-sum, entry balance, accounts.balance match, dead credit accounts
        entry_sums: dict[int, int] = {}
        acc_sums: dict[str, int] = {}
        for lr in conn.execute("SELECT entry_id, account_id, delta FROM ledger_lines").fetchall():
            eid = int(lr["entry_id"])
            aid = str(lr["account_id"])
            delta = int(lr["delta"])
            entry_sums[eid] = entry_sums.get(eid, 0) + delta
            acc_sums[aid] = acc_sums.get(aid, 0) + delta

        for eid, s in entry_sums.items():
            if s != 0:
                violations.append(Violation("INV_LEDGER_ENTRY_UNBALANCED", f"ledger_entry {eid} sums to {s}"))
                break

        if sum(acc_sums.values()) != 0:
            violations.append(Violation("INV_LEDGER_TOTAL_NONZERO", f"total ledger_lines sum={sum(acc_sums.values())}"))

        accounts = {
            str(r["id"]): int(r["balance"])
            for r in conn.execute("SELECT id, balance FROM accounts").fetchall()
        }
        for aid, bal in accounts.items():
            if bal != acc_sums.get(aid, 0):
                violations.append(
                    Violation("INV_ACCOUNT_BALANCE_MISMATCH", f"account {aid} balance={bal} != lines sum={acc_sums.get(aid, 0)}")
                )
                break

        # Load core entity tables once
        people = {str(r["id"]): dict(r) for r in conn.execute("SELECT * FROM people").fetchall()}
        ships = {str(r["id"]): dict(r) for r in conn.execute("SELECT * FROM ships").fetchall()}
        jobs = [dict(r) for r in conn.execute("SELECT * FROM jobs").fetchall()]
        obligations = [dict(r) for r in conn.execute("SELECT * FROM obligations").fetchall()]
        debts = [dict(r) for r in conn.execute("SELECT * FROM debts").fetchall()]
        contracts = [dict(r) for r in conn.execute("SELECT * FROM contracts").fetchall()]
        promises = [dict(r) for r in conn.execute("SELECT * FROM promises").fetchall()]
        proposals = [dict(r) for r in conn.execute("SELECT * FROM proposals").fetchall()]
        due_events = [dict(r) for r in conn.execute("SELECT * FROM due_events").fetchall()]
        places = {str(r["id"]): dict(r) for r in conn.execute("SELECT * FROM places").fetchall()}
        attributes = {
            (str(r["subject_id"]), str(r["key"])): r["value_json"]
            for r in conn.execute("SELECT subject_id, key, value_json FROM attributes").fetchall()
        }

        non_living_ids = {pid for pid, p in people.items() if p["status"] != "alive"}
        pending_due = [d for d in due_events if d["status"] == "pending"]

        # 3. Dead/missing people hold no post-death credit, no open credit debt, no trapped cash (Part 3 #6)
        for pid in sorted(non_living_ids):
            died_at = people[pid].get("died_at") or ""
            if died_at:
                post_credit = conn.execute(
                    """
                    SELECT le.sim_time, ll.delta
                    FROM ledger_lines ll
                    JOIN ledger_entries le ON le.id = ll.entry_id
                    WHERE ll.account_id = ? AND ll.delta < 0 AND le.sim_time >= ?
                    LIMIT 1
                    """,
                    (f"credit:{pid}", died_at),
                ).fetchone()
                if post_credit is not None:
                    violations.append(
                        Violation(
                            "INV_DEAD_CREDIT_POST_DEATH",
                            f"non-living {pid} (died {died_at}) borrowed {post_credit['delta']} at {post_credit['sim_time']}",
                        )
                    )
            open_credit_debt = conn.execute(
                "SELECT id, remaining FROM debts WHERE debtor_account_id = ? AND creditor_account_id = ? AND status = 'open' LIMIT 1",
                (pid, f"credit:{pid}"),
            ).fetchone()
            if open_credit_debt is not None:
                violations.append(
                    Violation(
                        "INV_DEAD_OPEN_CREDIT_DEBT",
                        f"non-living {pid} still has open credit debt {open_credit_debt['id']} rem={open_credit_debt['remaining']}",
                    )
                )
            bal = accounts.get(pid, 0)
            if bal != 0:
                violations.append(
                    Violation(
                        "INV_DEAD_ACCOUNT_NONZERO",
                        f"non-living person {pid} ({people[pid]['status']}) still holds balance={bal}",
                    )
                )

        # Check estate hold accounts have a pending probate event
        for aid, bal in accounts.items():
            if aid.startswith("hold:estate-") and bal > 0:
                owner = aid[len("hold:estate-"):]
                has_probate = any(
                    d["kind"] in ("estate_release", "estate_probate", "probate_release", "heir_probate")
                    and (owner in d["id"] or owner in d["payload_json"])
                    for d in pending_due
                )
                if not has_probate:
                    violations.append(
                        Violation("INV_ORPHAN_ESTATE_HOLD", f"{aid} holds {bal} with no pending probate due_event")
                    )

        # 4. Part 3 #1: Nobody dead or missing holds a live job, berth, appointment, offer, or pending personal event
        for j in jobs:
            if j["status"] == "active" and j["holder_id"] in non_living_ids:
                violations.append(
                    Violation("INV_DEAD_HOLDS_JOB", f"non-living {j['holder_id']} holds active job {j['id']}")
                )
            if j["status"] in ("open", "active") and j["employer_id"] in non_living_ids:
                # Exception: active berth on an already-underway ship (paid from ship cargo proceeds)
                sh_ok = False
                if j["job_kind"] == "berth" and j["status"] == "active" and j["subject_id"] in ships:
                    if ships[j["subject_id"]]["status"] in ("departed", "in_transit", "underway"):
                        sh_ok = True
                if not sh_ok:
                    violations.append(
                        Violation(
                            "INV_DEAD_EMPLOYER_JOB",
                            f"non-living employer {j['employer_id']} has {j['status']} job {j['id']}",
                        )
                    )

        for prop in proposals:
            if prop["status"] == "pending" and prop["proposer_id"] in non_living_ids:
                violations.append(
                    Violation("INV_DEAD_PENDING_PROPOSAL", f"non-living {prop['proposer_id']} has pending proposal {prop['id']}")
                )

        for c in contracts:
            if c["status"] == "offered":
                parties = set(json.loads(c["parties_json"] or "[]"))
                parties.add(c["proposer_id"])
                if c["counterparty_id"]:
                    parties.add(c["counterparty_id"])
                dead_parties = sorted(parties & non_living_ids)
                if dead_parties:
                    violations.append(
                        Violation(
                            "INV_DEAD_OFFERED_CONTRACT",
                            f"offered contract {c['id']} involves non-living {dead_parties}",
                        )
                    )

        for d in pending_due:
            kind = d["kind"]
            try:
                pl = json.loads(d["payload_json"] or "{}")
            except ValueError:
                pl = {}
            if kind == "bunk_night_tick" and pl.get("person_id") in non_living_ids:
                violations.append(
                    Violation("INV_DEAD_PENDING_BUNK_TICK", f"non-living {pl.get('person_id')} has pending {d['id']}")
                )
            elif kind == "job_shift_complete" and pl.get("person_id") in non_living_ids:
                violations.append(
                    Violation("INV_DEAD_PENDING_SHIFT_EVENT", f"non-living {pl.get('person_id')} has pending {d['id']}")
                )
            elif kind in ("appointment_visit_start", "appointment_visit_end"):
                if pl.get("person_id") in non_living_ids or pl.get("player_id") in non_living_ids:
                    violations.append(
                        Violation(
                            "INV_DEAD_PENDING_APPOINTMENT",
                            f"pending {kind} {d['id']} involves non-living person={pl.get('person_id')} player={pl.get('player_id')}",
                        )
                    )

        for pr in promises:
            if pr["status"] == "open":
                promiser = pr["promiser_id"]
                promisee = pr["promisee_id"]
                is_appt = (promiser, f"appointment:{pr['id']}") in attributes
                if is_appt and (promiser in non_living_ids or promisee in non_living_ids):
                    violations.append(
                        Violation(
                            "INV_DEAD_OPEN_APPOINTMENT",
                            f"open appointment {pr['id']} involves non-living promiser={promiser}/promisee={promisee}",
                        )
                    )

        # Check orphaned appointment due events for closed/missing promises (independent DB check!)
        promises_by_id = {pr["id"]: pr for pr in promises}
        for d in pending_due:
            if d["kind"] in ("appointment_visit_start", "appointment_visit_end"):
                try:
                    pl = json.loads(d["payload_json"] or "{}")
                except ValueError:
                    pl = {}
                apid = pl.get("appointment_id") or ""
                if apid:
                    pr = promises_by_id.get(apid)
                    if pr is None or pr["status"] != "open":
                        violations.append(
                            Violation(
                                "INV_ORPHAN_APPOINTMENT_DUE_EVENT",
                                f"pending {d['kind']} {d['id']} belongs to non-open promise {apid} (status={pr['status'] if pr else 'missing'})",
                            )
                        )

        # 5. Part 3 #2: Crew lists match where people are + grounded crew + stranded ships
        living_crew_ship: dict[str, str] = {}
        active_berths_by_holder: dict[str, list[str]] = {}
        for j in jobs:
            if j["status"] == "active" and j["job_kind"] == "berth" and j["holder_id"]:
                active_berths_by_holder.setdefault(j["holder_id"], []).append(j["id"])
        for hid, jids in active_berths_by_holder.items():
            if len(jids) > 1:
                violations.append(
                    Violation("INV_DUPLICATE_ACTIVE_BERTH", f"{hid} holds simultaneous active berths {jids}")
                )

        # Track temporary berth holders ever taken on each ship (from jobs or job_taken events)
        berth_holders_by_ship: dict[str, set[str]] = {}
        for ev in events_rows:
            if ev["event_type"] == "job_taken":
                try:
                    jp = json.loads(ev["payload_json"] or "{}")
                except ValueError:
                    continue
                jid = jp.get("job_id")
                for j in jobs:
                    if j["id"] == jid and j["job_kind"] == "berth" and j["subject_id"]:
                        berth_holders_by_ship.setdefault(j["subject_id"], set()).add(str(ev["actor_id"]))

        for sid, sh in ships.items():
            st = sh["status"]
            crew = json.loads(sh["crew_ids_json"] or "[]")
            manifest = json.loads(sh["outbound_manifest_json"] or "[]")
            if st != "lost":
                for pid in crew:
                    p = people.get(pid)
                    if p is None:
                        continue
                    if p["status"] == "alive":
                        if pid in living_crew_ship and living_crew_ship[pid] != sid:
                            violations.append(
                                Violation(
                                    "INV_DUPLICATE_SHIP_CREW",
                                    f"living {pid} on crew of both {living_crew_ship[pid]} and {sid}",
                                )
                            )
                        living_crew_ship[pid] = sid
                    elif st in ("berthed", "docked", "grounded", "arrived"):
                        violations.append(
                            Violation(
                                "INV_DEAD_ON_DOCKED_CREW",
                                f"non-living {pid} still in crew_ids_json of {st} ship {sid}",
                            )
                        )

            if st == "grounded":
                # Any temporary berth holder whose berth job was closed by grounding must be removed from crew_ids_json
                for pid in berth_holders_by_ship.get(sid, set()):
                    if pid in crew:
                        has_active_berth = any(
                            j["status"] == "active" and j["job_kind"] == "berth" and j["subject_id"] == sid and j["holder_id"] == pid
                            for j in jobs
                        )
                        if not has_active_berth:
                            violations.append(
                                Violation(
                                    "INV_GROUNDED_CREW_STUCK",
                                    f"{pid} still in crew_ids_json of grounded ship {sid} after berth closed",
                                )
                            )

            if st in ("departed", "in_transit", "underway"):
                check_set = manifest if manifest else crew
                for pid in check_set:
                    p = people.get(pid)
                    if p and p["status"] == "alive":
                        if p["ship_id"] != sid or p["location_id"] != f"ship:{sid}":
                            violations.append(
                                Violation(
                                    "INV_UNDERWAY_CREW_LOCATION",
                                    f"underway crew {pid} on {sid} has ship_id={p['ship_id']} location={p['location_id']}",
                                )
                            )
                # Must have a pending return / outcome / situation_default due event so ship is not stranded forever!
                has_return = False
                for d in pending_due:
                    if d["kind"] in ("ship_carrier_arrive", "voyage_outcome", "situation_default", "scheduled_effects"):
                        if sid in d["id"] or sid in d["payload_json"]:
                            has_return = True
                            break
                        if d["kind"] == "situation_default" and d["situation_id"]:
                            # Check if this situation binds this ship
                            sit_row = conn.execute(
                                "SELECT bindings_json FROM situations WHERE id = ?", (d["situation_id"],)
                            ).fetchone()
                            if sit_row and sid in str(sit_row["bindings_json"]):
                                has_return = True
                                break
                if not has_return:
                    violations.append(
                        Violation(
                            "INV_STRANDED_SHIP",
                            f"ship {sid} is {st} with NO pending return/resolution due_event",
                        )
                    )
            else:
                # Ship not underway: nobody alive should have ship_id == sid
                for pid, p in people.items():
                    if p["status"] == "alive" and (p["ship_id"] == sid or p["location_id"] == f"ship:{sid}"):
                        violations.append(
                            Violation(
                                "INV_DOCKED_SHIP_PERSON_ABOARD",
                                f"living {pid} still aboard {st} ship {sid} (location={p['location_id']})",
                            )
                        )

        # 6. Part 3 #3: An active shift's worker can still finish it + simultaneous shifts + early-walk wage check
        active_shifts_by_holder: dict[str, list[str]] = {}
        for j in jobs:
            if j["status"] == "active" and j["job_kind"] == "shift":
                hid = j["holder_id"]
                if hid:
                    active_shifts_by_holder.setdefault(hid, []).append(j["id"])
                eid = j["employer_id"]
                worker = people.get(hid or "")
                employer = people.get(eid or "")
                if worker is None or worker["status"] != "alive":
                    violations.append(Violation("INV_UNFINISHABLE_SHIFT", f"shift {j['id']} holder {hid} not alive"))
                elif worker["ship_id"] is not None:
                    violations.append(
                        Violation(
                            "INV_UNFINISHABLE_SHIFT_ABOARD",
                            f"shift {j['id']} stays active while worker {hid} is aboard {worker['ship_id']}",
                        )
                    )
                elif worker["location_id"] != j["location_id"]:
                    violations.append(
                        Violation(
                            "INV_UNFINISHABLE_SHIFT_LOCATION",
                            f"shift {j['id']} active at {j['location_id']} while worker {hid} is at {worker['location_id']}",
                        )
                    )
                if employer is not None and employer["status"] != "alive":
                    violations.append(Violation("INV_UNFINISHABLE_SHIFT", f"shift {j['id']} employer {eid} not alive"))
                if hid and eid and hid == eid:
                    violations.append(
                        Violation("INV_SELF_EMPLOYED_SHIFT", f"worker {hid} holds own shift {j['id']} (self-transfer)")
                    )
                has_comp = any(
                    d["kind"] == "job_shift_complete" and d["id"].startswith(f"job:{j['id']}:shift:")
                    for d in pending_due
                )
                if not has_comp:
                    violations.append(
                        Violation("INV_SHIFT_MISSING_COMPLETION", f"active shift {j['id']} has no pending job_shift_complete")
                    )
        for hid, sids in active_shifts_by_holder.items():
            if len(sids) > 1:
                violations.append(
                    Violation("INV_SIMULTANEOUS_ACTIVE_SHIFTS", f"worker {hid} holds simultaneous active shifts {sids}")
                )

        # Check event history for shift paid while worker was already walking away (T_depart < T_work <= T_arrive)
        shift_job_places = {j["id"]: j["location_id"] for j in jobs if j["job_kind"] == "shift"}
        shift_works: list[tuple[str, str, str, int]] = []
        for ev in events_rows:
            if ev["event_type"] == "job_worked":
                try:
                    pl = json.loads(ev["payload_json"] or "{}")
                except ValueError:
                    continue
                jid = pl.get("job_id")
                if jid in shift_job_places and int(pl.get("pay", 0)) > 0:
                    shift_works.append((str(ev["actor_id"]), str(jid), str(ev["sim_time"]), int(ev["seq"])))
        if shift_works:
            for ev in events_rows:
                if ev["event_type"] == "person_moved":
                    try:
                        pl = json.loads(ev["payload_json"] or "{}")
                    except ValueError:
                        continue
                    mins = int(pl.get("minutes", 0) or 0)
                    from_p = str(pl.get("from_place_id", ""))
                    if mins <= 0 or not from_p:
                        continue
                    t_arr = str(ev["sim_time"])
                    t_dep = _sub_minutes(t_arr, mins)
                    actor = str(ev["actor_id"])
                    for w_actor, w_jid, t_work, _w_seq in shift_works:
                        if w_actor == actor and shift_job_places.get(w_jid) == from_p:
                            if t_dep < t_work <= t_arr:
                                violations.append(
                                    Violation(
                                        "INV_SHIFT_PAID_WHILE_WALKING_AWAY",
                                        f"shift {w_jid} paid {actor} at {t_work} while walking away from {from_p} ({t_dep}..{t_arr})",
                                    )
                                )
        # Also check `job_worked` on shifts where `job_taken` happened at a different location than the workplace!
        taken_locs: dict[tuple[str, str], list[tuple[int, str]]] = {}
        for ev in events_rows:
            if ev["event_type"] == "job_taken":
                try:
                    pl = json.loads(ev["payload_json"] or "{}")
                except ValueError:
                    continue
                jid = str(pl.get("job_id") or "")
                if jid in shift_job_places:
                    taken_locs.setdefault((str(ev["actor_id"]), jid), []).append(
                        (int(ev["seq"]), str(ev["location_id"] or ""))
                    )
        for w_actor, w_jid, t_work, w_seq in shift_works:
            prev_takes = [loc for sq, loc in taken_locs.get((w_actor, w_jid), []) if sq < w_seq]
            if prev_takes and prev_takes[-1] and prev_takes[-1] != shift_job_places[w_jid]:
                violations.append(
                    Violation(
                        "INV_SHIFT_PAID_AFTER_REMOTE_TAKE",
                        f"shift {w_jid} paid {w_actor} at {t_work} despite being taken remotely at {prev_takes[-1]} != {shift_job_places[w_jid]}",
                    )
                )

        # 7. Part 3 #4: Every open obligation has a live path to being paid, defaulted, or expired + debt/contract sync
        debts_by_id = {d["id"]: d for d in debts}
        for o in obligations:
            oid = o["id"]
            if o["status"] == "paid" and int(o["paid_amount"]) < int(o["amount"]):
                violations.append(Violation("INV_OBLIGATION_UNDERPAID", f"{oid} paid with {o['paid_amount']}/{o['amount']}"))
            if o["debt_id"]:
                d = debts_by_id.get(o["debt_id"])
                if d is None:
                    violations.append(Violation("INV_OBLIGATION_MISSING_DEBT", f"{oid} references missing debt {o['debt_id']}"))
                else:
                    exp_rem = max(0, int(o["amount"]) - int(o["paid_amount"]))
                    if int(d["remaining"]) != exp_rem:
                        violations.append(
                            Violation("INV_DEBT_OBLIGATION_MISMATCH", f"{oid} rem={exp_rem} != debt {d['id']} rem={d['remaining']}")
                        )
                    if o["status"] in ("open", "paid", "defaulted") and d["status"] != o["status"]:
                        violations.append(
                            Violation("INV_DEBT_OBLIGATION_STATUS", f"{oid} status={o['status']} != debt {d['id']} status={d['status']}")
                        )
            if o["status"] == "open":
                payer = o["payer_id"]
                if payer in non_living_ids:
                    has_cash = accounts.get(payer, 0) > 0
                    has_rec = any(
                        r["status"] == "open" and r["payee_id"] == payer and r["id"] != oid
                        for r in obligations
                    )
                    has_hold = accounts.get(f"hold:estate-{payer}", 0) > 0
                    if not (has_cash or has_rec or has_hold):
                        violations.append(
                            Violation(
                                "INV_DEAD_INSOLVENT_OBLIGATION",
                                f"open obligation {oid} payer={payer} ({people[payer]['status']}) has 0 cash and 0 open receivables",
                            )
                        )
                if o["due_kind"] == "ship_return" and o["due_ship_id"] in ships:
                    sh_st = ships[o["due_ship_id"]]["status"]
                    if sh_st in ("lost", "grounded"):
                        violations.append(
                            Violation(
                                "INV_OBLIGATION_ON_DEAD_SHIP",
                                f"open ship_return obligation {oid} tied to {sh_st} ship {o['due_ship_id']}",
                            )
                        )

        # Hold deposits agreement & contract status agreement
        hold_sums: dict[str, int] = {}
        for hr in conn.execute("SELECT hold_account_id, amount FROM hold_deposits").fetchall():
            hid = str(hr["hold_account_id"])
            hold_sums[hid] = hold_sums.get(hid, 0) + int(hr["amount"])
        for aid, bal in accounts.items():
            if aid.startswith("hold:") and not aid.startswith("hold:estate-"):
                if bal != hold_sums.get(aid, 0):
                    violations.append(
                        Violation("INV_HOLD_MISMATCH", f"{aid} balance={bal} != hold_deposits sum={hold_sums.get(aid, 0)}")
                    )

        for c in contracts:
            cid = c["id"]
            cst = c["status"]
            c_amt = int(c["amount"] or 0)
            h_acc = c["hold_account_id"] or f"hold:{cid}"
            if cst in ("cancelled", "fulfilled", "breached") and accounts.get(h_acc, 0) != 0:
                violations.append(Violation("INV_CLOSED_CONTRACT_HOLD", f"{cid} ({cst}) still holds {accounts[h_acc]}"))
            c_obls = [o for o in obligations if o["contract_id"] == cid and o["status"] != "cancelled"]
            c_debts = [d for d in debts if d["contract_id"] == cid]
            if c_obls:
                all_paid = all(o["status"] == "paid" for o in c_obls)
                any_def = any(o["status"] == "defaulted" for o in c_obls)
                any_open = any(o["status"] == "open" for o in c_obls)
                tot_paid = sum(int(o["paid_amount"]) for o in c_obls)
                open_d = [d for d in c_debts if d["status"] == "open"]
                if all_paid and not open_d and tot_paid >= c_amt and cst in ("signed", "active"):
                    violations.append(Violation("INV_CONTRACT_NOT_FULFILLED", f"{cid} still {cst} with all obligations paid"))
                if cst == "fulfilled" and c_amt > 0 and (any_open or any_def or open_d or tot_paid < c_amt):
                    violations.append(Violation("INV_CONTRACT_FALSE_FULFILLED", f"{cid} fulfilled with unpaid/defaulted obligations"))
                if any_def and cst in ("signed", "active", "fulfilled"):
                    violations.append(Violation("INV_CONTRACT_NOT_BREACHED", f"{cid} is {cst} despite defaulted obligation"))

        # 8. Part 3 #5: Everything overdue has been processed
        if current_time:
            for d in pending_due:
                if str(d["due_time"]) < current_time:
                    violations.append(
                        Violation("INV_OVERDUE_DUE_EVENT", f"pending due_event {d['id']} due {d['due_time']} < now {current_time}")
                    )
            for j in jobs:
                if j["status"] in ("open", "active") and j["due_at"] and str(j["due_at"]) < current_time:
                    violations.append(
                        Violation("INV_OVERDUE_JOB", f"job {j['id']} ({j['status']}) due {j['due_at']} < now {current_time}")
                    )
            for c in contracts:
                if c["status"] == "offered" and c["expires_at"] and str(c["expires_at"]) < current_time:
                    violations.append(
                        Violation("INV_OVERDUE_OFFER", f"offered contract {c['id']} expired {c['expires_at']} < now {current_time}")
                    )
            for pid, p in people.items():
                if p["status"] != "alive" and p["override_location_id"]:
                    violations.append(
                        Violation("INV_DEAD_ACTIVE_OVERRIDE", f"non-living {pid} still has override_location_id={p['override_location_id']}")
                    )
            for pr in promises:
                if pr["status"] == "open":
                    raw_appt = attributes.get((pr["promiser_id"], f"appointment:{pr['id']}"))
                    if raw_appt:
                        try:
                            adata = json.loads(raw_appt)
                        except ValueError:
                            adata = {}
                        until = str(adata.get("until") or "")
                        if until and until < current_time:
                            violations.append(
                                Violation(
                                    "INV_OVERDUE_APPOINTMENT",
                                    f"appointment promise {pr['id']} ended at {until} < now {current_time} but still open",
                                )
                            )

        # 9. Lodging / Bunk liveness & Resident Heir bunk integrity
        active_players = [p for p in people.values() if int(p["is_player"] or 0) == 1]
        if len(active_players) != 1:
            violations.append(Violation("INV_PLAYER_COUNT", f"expected 1 active player, found {len(active_players)}"))
        else:
            ap = active_players[0]
            apid = str(ap["id"])
            if apid != active_player_id or ap["status"] != "alive":
                violations.append(
                    Violation("INV_PLAYER_STUCK_DEAD", f"active player {active_player_id} status={ap['status']} is_player={ap['is_player']}")
                )
            else:
                # Resident heir bunk lockout bug: if bunk_place_id is NULL, player must NOT be marked locked/overdue!
                raw_locked = attributes.get((apid, "bunk_locked"))
                is_attr_locked = raw_locked is not None and json.loads(raw_locked) is True
                if ap["bunk_place_id"] is None and (int(ap["bunk_overdue_nights"] or 0) > 0 or is_attr_locked):
                    violations.append(
                        Violation(
                            "INV_HEIR_LOCKED_NONE_BUNK",
                            f"active player {apid} has bunk_place_id=None but is marked locked/overdue",
                        )
                    )
                # Also verify via `status` only when bunk_place_id is None to catch UI-computed locked-None-bunk
                if ap["bunk_place_id"] is None:
                    rc_st, st_out = run_cli_inproc(db_path, ["status"])
                    if rc_st == 0:
                        bunk_obj = (st_out.get("data") or {}).get("bunk") or {}
                        if bunk_obj.get("locked") and bunk_obj.get("place_id") is None:
                            violations.append(
                                Violation(
                                    "INV_HEIR_LOCKED_NONE_BUNK",
                                    f"active player {apid} status reports locked bunk with place_id=None: {bunk_obj}",
                                )
                            )
                # Frozen bunk tick after returning from voyage: on station with nights_left > 0 but no pending bunk_night_tick
                if ap["ship_id"] is None and int(ap["bunk_nights_left"] or 0) > 0:
                    has_tick = any(
                        d["kind"] == "bunk_night_tick" and d["id"].startswith(f"bunk:{apid}:")
                        for d in pending_due
                    )
                    if not has_tick:
                        violations.append(
                            Violation(
                                "INV_BUNK_TICK_FROZEN",
                                f"active player {apid} on station with {ap['bunk_nights_left']} bunk nights has NO pending bunk_night_tick",
                            )
                        )
                # Part 3 #7: Player has at least one legal move / is not trapped
                if ap["ship_id"] is None:
                    if ap["location_id"] not in places:
                        violations.append(
                            Violation("INV_PLAYER_INVALID_PLACE", f"active player {apid} at unknown place {ap['location_id']}")
                        )
                else:
                    sh = ships.get(ap["ship_id"])
                    if sh is None or sh["status"] not in ("departed", "in_transit", "underway"):
                        violations.append(
                            Violation("INV_PLAYER_TRAPPED_SHIP", f"active player {apid} aboard non-underway ship {ap['ship_id']}")
                        )

        # 10. Non-benign due_event_failed check (Twelfth additions Part 2)
        for ev in events_rows:
            if ev["event_type"] == "due_event_failed":
                try:
                    pl = json.loads(ev["payload_json"] or "{}")
                except ValueError:
                    pl = {}
                kind = str(pl.get("kind", ""))
                reason = str(pl.get("reason", ""))
                # Benign NPC berth/action competition when world state changed before NPC acted
                if kind == "situation_npc_action":
                    continue
                violations.append(
                    Violation(
                        "INV_DUE_EVENT_FAILED",
                        f"seq={ev['seq']} due_event_failed kind={kind} due_id={pl.get('due_id')} reason={reason}",
                        bucket=f"INV_DUE_EVENT_FAILED:{kind}:{reason[:60]}",
                    )
                )
    finally:
        conn.close()

    return violations


# ---------- In-Process CLI Executor & Trace Representation ----------


@dataclass
class Step:
    """One atomic CLI action unit (single command, or propose + confirm/decline pair)."""
    cmd: list[str]
    followup: str | None = None  # "confirm" | "decline" | None
    contract_sign_by: str | None = None  # if set, immediately sign the newly created contract


def run_cli_inproc(save: Path, args: list[str]) -> tuple[int, dict[str, Any]]:
    """Run methuselah.cli.main in-process (exact CLI semantics, ~30x faster than subprocess)."""
    argv = ["--save", str(save), "--json", *args]
    buf_out = io.StringIO()
    buf_err = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
            rc = methuselah_cli.main(argv)
    except BaseException as exc:
        return 1, {"ok": False, "reason": f"Uncaught exception: {type(exc).__name__}: {exc}", "stderr": buf_err.getvalue()}
    raw = buf_out.getvalue().strip()
    try:
        payload = json.loads(raw) if raw else {"ok": False, "reason": f"Empty output (stderr={buf_err.getvalue()})"}
    except json.JSONDecodeError:
        payload = {"ok": False, "reason": f"Invalid JSON output: {raw[:200]}", "stderr": buf_err.getvalue()}
    return int(rc), payload


def execute_step(
    save: Path,
    step: Step,
) -> tuple[list[list[str]], list[tuple[int, dict[str, Any]]]]:
    """Execute one Step, resolving dynamic proposal/contract IDs, returning exact CLI argvs + results."""
    executed_cmds: list[list[str]] = []
    results: list[tuple[int, dict[str, Any]]] = []

    rc, out = run_cli_inproc(save, step.cmd)
    executed_cmds.append(list(step.cmd))
    results.append((rc, out))
    if rc != 0:
        return executed_cmds, results

    data = out.get("data") or {}
    pid = data.get("proposal_id")
    if pid and step.followup in ("confirm", "decline"):
        fcmd = [step.followup, str(pid), "--by-player", "Yes"]
        rc2, out2 = run_cli_inproc(save, fcmd)
        executed_cmds.append(fcmd)
        results.append((rc2, out2))
        if rc2 == 0 and step.followup == "confirm" and step.contract_sign_by:
            # Find newly created contract ID from confirm result
            res_obj = (out2.get("data") or {}).get("result") or {}
            cid = res_obj.get("contract_id") or (res_obj.get("contract") or {}).get("id")
            if cid:
                scmd = ["contract", "sign", str(cid), "--by", step.contract_sign_by]
                rc3, out3 = run_cli_inproc(save, scmd)
                executed_cmds.append(scmd)
                results.append((rc3, out3))
    return executed_cmds, results


# ---------- Random Legal Command Generator ----------

_TOPICS = [
    "hello",
    "work",
    "dov",
    "door",
    "ship",
    "tab",
    "quote",
    "bunk",
    "readings",
    "filing",
    "audit",
    "parcel",
    "berth",
    "loan",
    "claim",
    "probate",
    "registry",
    "seal",
    "wanjiru",
    "tunde",
]

_HAZARDS = ["vacuum", "fight", "machine", "fall", "accident"]


def _inspect_state_for_picker(db_path: Path) -> dict[str, Any]:
    """Read live state from SQLite to enumerate legal choices for the random player."""
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        meta = {str(r["key"]): str(r["value"]) for r in conn.execute("SELECT key, value FROM state_meta").fetchall()}
        now = meta.get("current_time", "")
        pid = meta.get("player_id", "kash")
        sealed = meta.get("sealed", "0") == "1"
        player = dict(conn.execute("SELECT * FROM people WHERE id = ?", (pid,)).fetchone())
        loc = player["location_id"]
        bal_row = conn.execute("SELECT balance FROM accounts WHERE id = ?", (pid,)).fetchone()
        balance = int(bal_row["balance"]) if bal_row else 0

        # Connected exits from current location
        exits = [
            {"to": str(r["to_place_id"]), "minutes": int(r["travel_minutes"])}
            for r in conn.execute(
                "SELECT to_place_id, travel_minutes FROM routes WHERE from_place_id = ? ORDER BY to_place_id",
                (loc,),
            ).fetchall()
        ]
        all_places = [str(r["id"]) for r in conn.execute("SELECT id FROM places ORDER BY id").fetchall()]

        # Met people and living people (we compute presence via `people` CLI or quick schedule/override check)
        met = {
            str(r["person_id"])
            for r in conn.execute("SELECT person_id FROM met_people WHERE player_id = ?", (pid,)).fetchall()
        }
        living_npcs = [
            dict(r)
            for r in conn.execute("SELECT id, name, location_id, ship_id, home_place_id FROM people WHERE status = 'alive' AND id != ? ORDER BY id", (pid,)).fetchall()
        ]

        # Open & active jobs
        open_jobs = [
            dict(r)
            for r in conn.execute("SELECT id, job_kind, location_id, employer_id, subject_id, pay, duration_hours FROM jobs WHERE status = 'open' ORDER BY id").fetchall()
        ]
        active_jobs = [
            dict(r)
            for r in conn.execute(
                "SELECT id, job_kind, location_id, destination_place_id, employer_id, subject_id, duration_hours, minutes_worked FROM jobs WHERE status = 'active' AND holder_id = ? ORDER BY id",
                (pid,),
            ).fetchall()
        ]
        # Shift completion time if active shift exists
        shift_due_mins: int | None = None
        for aj in active_jobs:
            if aj["job_kind"] == "shift":
                drow = conn.execute(
                    "SELECT due_time FROM due_events WHERE status = 'pending' AND id LIKE ? ORDER BY due_time ASC LIMIT 1",
                    (f"job:{aj['id']}:shift:%",),
                ).fetchone()
                if drow and now:
                    shift_due_mins = max(0, _minutes_between(now, str(drow["due_time"])))
                break

        # Upcoming ship departures (so random player can sometimes act right before a departure!)
        next_ship_dep_mins: int | None = None
        if any(aj["job_kind"] == "berth" for aj in active_jobs) and now:
            berth_ships = {aj["subject_id"] for aj in active_jobs if aj["job_kind"] == "berth" and aj["subject_id"]}
            for dr in conn.execute(
                "SELECT id, due_time, kind, payload_json FROM due_events WHERE status = 'pending' "
                "AND kind IN ('ship_carrier_depart', 'ship_voyage_depart', 'situation_pressure') ORDER BY due_time ASC"
            ).fetchall():
                if any(bs in str(dr["id"]) or bs in str(dr["payload_json"]) for bs in berth_ships):
                    diff = _minutes_between(now, str(dr["due_time"]))
                    if diff > 0:
                        next_ship_dep_mins = diff
                        break

        # Open contracts & promises
        offered_contracts = [
            dict(r)
            for r in conn.execute(
                "SELECT id, proposer_id, counterparty_id FROM contracts WHERE status = 'offered' ORDER BY id"
            ).fetchall()
        ]
        open_promises = [
            str(r["id"])
            for r in conn.execute(
                "SELECT id FROM promises WHERE status = 'open' AND promiser_id = ? ORDER BY id",
                (pid,),
            ).fetchall()
        ]
        known_facts = [
            str(r["fact_id"])
            for r in conn.execute(
                "SELECT DISTINCT fact_id FROM knowledge_claims WHERE person_id = ? ORDER BY fact_id",
                (pid,),
            ).fetchall()
        ]
        # Unvisited places & places with traces/people/open jobs (general exploration signal)
        visited_places = {
            str(r["location_id"])
            for r in conn.execute(
                "SELECT DISTINCT location_id FROM events WHERE event_type = 'person_moved' AND actor_id = ?",
                (pid,),
            ).fetchall()
            if r["location_id"]
        }
        visited_places.add(loc)
        trace_places = {
            str(r["place_id"])
            for r in conn.execute("SELECT DISTINCT place_id FROM traces WHERE place_id IS NOT NULL").fetchall()
        }
        # Any ship currently departed?
        any_ship_departed = (
            conn.execute("SELECT 1 FROM ships WHERE status IN ('departed', 'in_transit', 'underway') LIMIT 1").fetchone()
            is not None
        )
        return {
            "now": now,
            "player": player,
            "pid": pid,
            "sealed": sealed,
            "loc": loc,
            "balance": balance,
            "exits": exits,
            "all_places": all_places,
            "visited_places": visited_places,
            "trace_places": trace_places,
            "met": sorted(met),
            "living_npcs": living_npcs,
            "open_jobs": open_jobs,
            "active_jobs": active_jobs,
            "shift_due_mins": shift_due_mins,
            "next_ship_dep_mins": next_ship_dep_mins,
            "offered_contracts": offered_contracts,
            "open_promises": open_promises,
            "known_facts": known_facts,
            "any_ship_departed": any_ship_departed,
        }
    finally:
        conn.close()


def _people_here_via_cli(save: Path) -> list[dict[str, Any]]:
    rc, out = run_cli_inproc(save, ["people"])
    if rc != 0:
        return []
    return list((out.get("data") or {}).get("people") or [])


def _available_acts_via_cli(save: Path) -> list[str]:
    rc, out = run_cli_inproc(save, ["act"])
    if rc != 0:
        return []
    return [str(a["id"]) for a in (out.get("data") or {}).get("actions") or [] if a.get("id")]


def choose_random_step(save: Path, rng: random.Random, state: dict[str, Any], step_idx: int) -> Step:
    """Pick one weighted legal Step from the current state (no hardcoded bug recipes)."""
    player = state["player"]
    aboard = player["ship_id"] is not None
    loc = state["loc"]
    bal = state["balance"]
    exits = state["exits"]
    open_jobs = state["open_jobs"]
    active_jobs = state["active_jobs"]
    shift_due = state["shift_due_mins"]

    # Query visible people here & available situation actions (cheap read-only CLI calls)
    here_people = _people_here_via_cli(save)
    here_refs = [
        str(p.get("id") or p.get("ref") or p.get("name"))
        for p in here_people
        if p.get("id") != state["pid"]
    ]
    avail_acts = _available_acts_via_cli(save)

    candidates: list[tuple[float, Step]] = []

    # --- 1. Situation Actions (high weight: drives grounding, repair loans, resolutions!) ---
    if avail_acts:
        aid = rng.choice(avail_acts)
        candidates.append((28.0, Step(["act", aid], followup="confirm")))

    # --- 2. Waiting / Time Advance (weighted toward departures, voyage completion, shift boundaries) ---
    if aboard:
        # Underway aboard ship: wait long enough for voyage/loss, or occasionally act aboard (talk/hurt/die)!
        dur = rng.choice(["3d", "10d", "30d", "65d", "70d"])
        candidates.append((26.0, Step(["wait", dur, "--through"])))
    else:
        if shift_due is not None and shift_due > 1:
            # Mix of waiting close to shift end, waiting partway, or finishing via wait
            if shift_due > 10 and rng.random() < 0.55:
                max_exit_m = max((ex["minutes"] for ex in exits), default=6)
                w = max(1, shift_due - rng.randint(1, max(2, min(max_exit_m - 1, shift_due - 1))))
                candidates.append((18.0, Step(["wait", f"{w}m", "--through"])))
            else:
                candidates.append((8.0, Step(["wait", f"{shift_due}m", "--through"])))
        if state["next_ship_dep_mins"] is not None and state["next_ship_dep_mins"] > 90:
            # Occasionally jump close to an upcoming booked ship departure!
            pre = max(10, state["next_ship_dep_mins"] - rng.choice([30, 60, 120]))
            candidates.append((12.0, Step(["wait", f"{pre}m", "--through"])))
        if state["any_ship_departed"]:
            dur = rng.choice(["1h", "4h", "1d", "5d", "30d", "66d", "70d"])
            candidates.append((16.0, Step(["wait", dur, "--through"])))
        else:
            dur = rng.choice(["10m", "30m", "90m", "2h", "4h", "1d", "4d", "15d"])
            through = rng.random() < 0.85
            candidates.append((10.0, Step(["wait", dur] + (["--through"] if through else []))))
        # Also exercise `attempt spend_time` (often with a second act to test interruption halting!)
        st_dur = rng.choice(["30m", "90m", "3h"])
        if here_refs and bal >= 10 and rng.random() < 0.5:
            acts_json = json.dumps([
                {"act": "spend_time", "duration": st_dur},
                {"act": "pay", "to": rng.choice(here_refs), "amount": rng.randint(1, min(10, bal)), "for": "supplies"},
            ])
        else:
            acts_json = json.dumps([{"act": "spend_time", "duration": st_dur}])
        candidates.append((4.0, Step(["attempt", "--text", "pass time", "--acts", acts_json], followup="confirm")))

    # --- 3. Movement (`move` and `attempt walk`) ---
    if not aboard and exits:
        # Prefer unvisited places / places with traces, or exits longer than remaining shift time
        max_ex_m = max((ex["minutes"] for ex in exits), default=0)
        if shift_due is not None and 0 < shift_due < max_ex_m:
            long_exits = [ex for ex in exits if ex["minutes"] > shift_due]
            ex = rng.choice(long_exits) if long_exits else rng.choice(exits)
            move_w = 34.0
        else:
            unvisited = [ex for ex in exits if ex["to"] not in state["visited_places"]]
            traced = [ex for ex in exits if ex["to"] in state["trace_places"]]
            if unvisited and rng.random() < 0.65:
                ex = rng.choice(unvisited)
            elif traced and rng.random() < 0.5:
                ex = rng.choice(traced)
            else:
                ex = rng.choice(exits)
            move_w = 15.0
        if rng.random() < 0.78:
            candidates.append((move_w, Step(["move", ex["to"]])))
        else:
            candidates.append((move_w, Step(["attempt", "--text", "walk over", "--acts", json.dumps([{"act": "walk", "to": ex["to"]}])], followup="confirm")))

    # --- 4. Jobs (`job take`, `job work`, `job quit`) ---
    if not aboard:
        local_open = [j for j in open_jobs if j["location_id"] == loc or j["job_kind"] == "berth"]
        # Prefer berths and shifts at current place
        here_open = [j for j in open_jobs if j["location_id"] == loc]
        berth_open = [j for j in open_jobs if j["job_kind"] == "berth"]
        if here_open:
            j = rng.choice(here_open)
            w = 15.0 if j["job_kind"] == "berth" else 13.0
            candidates.append((w, Step(["job", "take", j["id"]], followup="confirm")))
        if open_jobs and rng.random() < 0.35:
            # Also try any open job from the station job board (exercises remote shift/berth guards!)
            j = rng.choice(open_jobs)
            candidates.append((6.0, Step(["job", "take", j["id"]], followup="confirm")))
        elif berth_open and rng.random() < 0.4:
            # Berths can sometimes be taken from counter (e.g., patient-margin-general-hand!)
            j = rng.choice(berth_open)
            candidates.append((10.0, Step(["job", "take", j["id"]], followup="confirm")))

    for aj in active_jobs:
        if aj["job_kind"] in ("shift", "delivery") and not aboard:
            if aj["job_kind"] == "shift" and aj["location_id"] == loc:
                candidates.append((14.0, Step(["job", "work"])))
            elif aj["job_kind"] == "delivery" and aj["destination_place_id"] == loc:
                candidates.append((16.0, Step(["job", "work"])))
        if rng.random() < 0.25:
            candidates.append((3.0, Step(["job", "quit", aj["id"]])))

    # --- 5. Talk & Tell ---
    if here_refs:
        who = rng.choice(here_refs)
        topic = rng.choice(_TOPICS)
        candidates.append((11.0, Step(["talk", who, "--topic", topic])))
        if state["known_facts"]:
            fact = rng.choice(state["known_facts"])
            candidates.append((3.0, Step(["tell", who, "--fact", fact], followup="confirm")))

    # --- 6. Payments, Lodging, Contracts, Promises ---
    if here_refs and bal >= 18:
        who = rng.choice(here_refs)
        amt = rng.choice([5, 18, 36])
        if amt <= bal:
            if rng.random() < 0.35 and amt in (18, 36):
                # Explicit lodging payment attempt (valid for bunk keeper, cleanly refused for others)
                nights = amt // 18
                if rng.random() < 0.6:
                    candidates.append((5.0, Step(["pay", who, str(amt), "--for", "bunk nights", "--product", "lodging", "--nights", str(nights)], followup="confirm")))
                else:
                    candidates.append((4.0, Step(["attempt", "--text", "pay lodging", "--acts", json.dumps([{"act": "pay", "to": who, "amount": amt, "for": "bunk nights", "product": "lodging", "nights": nights}])], followup="confirm")))
            else:
                reason = rng.choice(["supplies", "broth", "night shift", "dock fee"])
                candidates.append((4.0, Step(["pay", who, str(amt), "--for", reason], followup="confirm")))

    # Custom loan / contract offer & sign (high weight when cash >= 50 & resident present!)
    if here_refs and bal >= 60 and not aboard:
        who = rng.choice(here_refs)
        amt = rng.choice([50, 80, 100, 150])
        if amt <= bal:
            interest = rng.choice([10, 20, 50, 100])
            cmd = ["contract", "offer", "--with", who, "--title", f"loan-{step_idx}", "--amount", str(amt), "--interest", str(interest)]
            if rng.random() < 0.25:
                cmd.extend(["--due", rng.choice(["1h", "4h"])])
                candidates.append((5.0, Step(cmd, followup="confirm", contract_sign_by=None)))
            else:
                candidates.append((12.0, Step(cmd, followup="confirm", contract_sign_by=who)))

    # Additional ordinary acts (change_trust, record, take/steal/leave, damage/repair, promise add) for broader coverage
    if here_refs and rng.random() < 0.45:
        who = rng.choice(here_refs)
        roll_extra = rng.random()
        if roll_extra < 0.25:
            acts = [{"act": "change_trust", "who": who, "delta": rng.choice([-5, 5])}]
            candidates.append((2.5, Step(["attempt", "--text", "social", "--acts", json.dumps(acts)], followup="confirm")))
        elif roll_extra < 0.45:
            candidates.append((2.0, Step(["record", "--with", who, "--text", f"note-{step_idx}"])))
        elif roll_extra < 0.65:
            candidates.append((2.5, Step(["promise", "add", "--to", who, "--text", f"help-{step_idx}", "--due", rng.choice(["2h", "1d"])], followup="confirm")))
        elif roll_extra < 0.85:
            acts = [{"act": rng.choice(["take", "steal"]), "object": rng.choice(["pressure-reading-recording", "cargo-door-seal", "credit-slate", "broth-ladle"])}]
            candidates.append((2.5, Step(["attempt", "--text", "grab item", "--acts", json.dumps(acts)], followup="confirm")))
        else:
            acts = [{"act": rng.choice(["damage", "repair"]), "subject": "patient-margin", "key": "seal_leak_kpa_hr", "delta": rng.choice([0.05, -0.05])}]
            candidates.append((2.0, Step(["attempt", "--text", "tinker seal", "--acts", json.dumps(acts)], followup="confirm")))

    if state["offered_contracts"] and not aboard:
        oc = rng.choice(state["offered_contracts"])
        if oc["proposer_id"] == state["pid"] and rng.random() < 0.5:
            candidates.append((3.0, Step(["contract", "cancel", oc["id"]])))

    # Promises & Appointments (`attempt ask meet_place`)
    if here_refs and not aboard and state["all_places"]:
        who = rng.choice(here_refs)
        mplace = rng.choice(state["all_places"])
        min_in = rng.choice(["30m", "1h", "2h"])
        acts = [{"act": "ask", "who": who, "request": "review plans", "meet_place": mplace, "meet_in": min_in}]
        candidates.append((9.0, Step(["attempt", "--text", "arrange meeting", "--acts", json.dumps(acts)], followup="confirm")))

    if state["open_promises"]:
        prid = rng.choice(state["open_promises"])
        verb = rng.choice(["keep", "break"])
        candidates.append((2.0, Step(["promise", verb, prid])))

    # --- 7. Heirs & Deaths (weighted heavily per Twelfth additions!) ---
    heir_pool = list(dict.fromkeys(here_refs + state["met"]))
    if heir_pool and not aboard:
        cand_heir = rng.choice(heir_pool)
        # Boost heir naming when player doesn't have an heir yet!
        heir_w = 14.0 if not player.get("heir_id") else 3.0
        candidates.append((heir_w, Step(["heir", "name", cand_heir], followup="confirm")))

    # Player death or injury (weighted toward deaths, especially after step 4 so world has claims attached!)
    if step_idx >= 3:
        die_self_w = 7.0 if player.get("heir_id") else 4.5
        if rng.random() < 0.7:
            acts = [{"act": "die", "hazard": rng.choice(_HAZARDS)}]
        else:
            acts = [{"act": "hurt", "hazard": rng.choice(["fight", "machine"]), "amount": rng.choice([40, 55, 100])}]
        candidates.append((die_self_w, Step(["attempt", "--text", "hazard", "--acts", json.dumps(acts)], followup="confirm")))

    # NPC death (weighted when present with NPCs — exercises employer death, captain death, debtor death!)
    # Also works aboard ship (e.g. captain dying underway)!
    if here_refs and (step_idx >= 2 or aboard):
        victim = rng.choice(here_refs)
        acts = [{"act": "die", "who": victim, "hazard": rng.choice(_HAZARDS)}]
        candidates.append((10.0 if aboard else 9.0, Step(["attempt", "--text", "npc accident", "--acts", json.dumps(acts)], followup="confirm")))

    # --- 8. Rebuild / Read-only views (exercise replay & views cleanly) ---
    if step_idx > 0 and step_idx % 15 == 0:
        candidates.append((6.0, Step(["rebuild"])))
    if state["sealed"] and step_idx > 25 and rng.random() < 0.15:
        candidates.append((2.0, Step(["unseal"], followup="confirm")))
    candidates.append((2.0, Step([rng.choice(["recap", "status", "next", "scene", "ledger", "look", "history"])])))

    total_w = sum(w for w, _ in candidates)
    pick = rng.uniform(0, total_w)
    acc = 0.0
    for w, step in candidates:
        acc += w
        if pick <= acc:
            return step
    return candidates[-1][1]


# ---------- Single-Seed Runner & Engine Check ----------


@dataclass
class FaultRecord:
    code: str
    bucket: str
    detail: str
    seed: int
    recast: bool
    sealed: bool
    step_index: int
    new_cmd: list[str]
    steps: list[Step]
    shrunk_cmds: list[list[str]] = field(default_factory=list)


def _normalize_check_bucket(err: str) -> str:
    """Normalize an engine check error string into a stable deduplication bucket."""
    import re
    s = re.sub(r"'[^']*'", "'X'", str(err))
    s = re.sub(r"\b\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z\b", "TIME", s)
    s = re.sub(r"\b\d+\b", "N", s)
    return f"INV_ENGINE_CHECK_FAILED:{s[:72]}"


def _check_all(save: Path, *, sealed: bool) -> list[Violation]:
    """Run BOTH the engine's own `check` AND our independent SQLite invariants."""
    vs = check_db_invariants(save)
    chk_args = ["check"] if sealed else ["check", "--storyteller"]
    rc, out = run_cli_inproc(save, chk_args)
    if rc != 0:
        vs.append(Violation("INV_ENGINE_CHECK_ERROR", f"check rc={rc}: {out.get('reason')}"))
    else:
        data = out.get("data") or {}
        if not data.get("ok", False):
            errs = data.get("errors") or [str(data)]
            first = str(errs[0])
            vs.append(
                Violation(
                    "INV_ENGINE_CHECK_FAILED",
                    "; ".join(str(e) for e in errs[:3]),
                    bucket=_normalize_check_bucket(first),
                )
            )
    return vs


def run_single_seed(
    seed: int,
    *,
    steps: int = 80,
    recast: bool = False,
    sealed: bool = False,
    keep_going: bool = True,
    ignore_codes: set[str] | None = None,
    do_shrink: bool = True,
) -> dict[str, Any]:
    """Play one deterministic random seed, checking invariants after EVERY step."""
    rng = random.Random(seed * 1000003 + (17 if recast else 0) + (31 if sealed else 0))
    scratch = get_soak_scratch(f"s{seed}")
    save = scratch / "game.db"
    ignored = set(ignore_codes or set())

    new_cmd = ["new", "--force", "--seed", str(seed), "--player", "Kash", "--clock", "test", "--content", str(CONTENT_DIR)]
    if recast:
        new_cmd.append("--recast")
    if sealed:
        new_cmd.append("--sealed")

    faults_by_bucket: dict[str, FaultRecord] = {}
    recorded_steps: list[Step] = []
    steps_run = 0

    try:
        rc0, out0 = run_cli_inproc(save, new_cmd)
        if rc0 != 0:
            rec = FaultRecord(
                code="CRASH_NEW",
                bucket="CRASH_NEW",
                detail=f"new failed rc={rc0}: {out0}",
                seed=seed,
                recast=recast,
                sealed=sealed,
                step_index=0,
                new_cmd=new_cmd,
                steps=[],
                shrunk_cmds=[new_cmd],
            )
            return {"seed": seed, "recast": recast, "sealed": sealed, "steps": 0, "faults": [rec]}

        # Baseline invariant check right after `new`
        init_vs = [v for v in _check_all(save, sealed=sealed) if v.code not in ignored]
        for v in init_vs:
            bk = v.bucket_key()
            if bk not in faults_by_bucket:
                faults_by_bucket[bk] = FaultRecord(
                    code=v.code,
                    bucket=bk,
                    detail=v.detail,
                    seed=seed,
                    recast=recast,
                    sealed=sealed,
                    step_index=0,
                    new_cmd=new_cmd,
                    steps=[],
                    shrunk_cmds=[new_cmd],
                )
        if faults_by_bucket and not keep_going:
            return {"seed": seed, "recast": recast, "sealed": sealed, "steps": 0, "faults": list(faults_by_bucket.values())}

        for i in range(1, steps + 1):
            steps_run = i
            state = _inspect_state_for_picker(save)
            step = choose_random_step(save, rng, state, i)
            _cmds, results = execute_step(save, step)
            recorded_steps.append(step)

            # Check for crash (exit 1) on ANY command
            step_violations: list[Violation] = []
            for r_rc, r_out in results:
                if r_rc == 1:
                    verb = step.cmd[0] if step.cmd else "?"
                    r_msg = str(r_out.get("reason") or "")[:60]
                    step_violations.append(
                        Violation(
                            "CRASH_EXIT_1",
                            f"cmd={step.cmd} rc=1 reason={r_out.get('reason')}",
                            bucket=f"CRASH_EXIT_1:{verb}:{r_msg}",
                        )
                    )

            # Check engine `check` + independent DB invariants after EVERY step!
            step_violations.extend(_check_all(save, sealed=sealed))

            new_found = False
            for v in step_violations:
                bk = v.bucket_key()
                if v.code in ignored or bk in faults_by_bucket:
                    continue
                faults_by_bucket[bk] = FaultRecord(
                    code=v.code,
                    bucket=bk,
                    detail=v.detail,
                    seed=seed,
                    recast=recast,
                    sealed=sealed,
                    step_index=i,
                    new_cmd=list(new_cmd),
                    steps=list(recorded_steps),
                )
                new_found = True

            if new_found and not keep_going:
                break

        # Shrink each distinct fault found in this seed when requested per-seed
        if do_shrink:
            for rec in faults_by_bucket.values():
                if not rec.shrunk_cmds:
                    rec.shrunk_cmds = shrink_steps(
                        new_cmd=rec.new_cmd,
                        steps=rec.steps,
                        target_bucket=rec.bucket,
                        target_code=rec.code,
                        sealed=rec.sealed,
                    )

        return {
            "seed": seed,
            "recast": recast,
            "sealed": sealed,
            "steps": steps_run,
            "faults": list(faults_by_bucket.values()),
        }
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


# ---------- Delta-Debugging Shrinker ----------


def _reproduces(
    new_cmd: list[str],
    steps: list[Step],
    target_bucket: str,
    target_code: str,
    *,
    sealed: bool,
    scratch: Path,
) -> tuple[bool, list[list[str]]]:
    """Replay `new_cmd` + `steps` on a fresh save and test if `target_bucket` reproduces."""
    save = scratch / f"r-{uuid.uuid4().hex[:8]}.db"
    all_cmds: list[list[str]] = [list(new_cmd)]
    need_engine_check = target_code in ("INV_ENGINE_CHECK_FAILED", "INV_ENGINE_CHECK_ERROR")
    try:
        rc0, _out0 = run_cli_inproc(save, new_cmd)
        if rc0 != 0:
            return (target_code == "CRASH_NEW"), all_cmds
        for st in steps:
            exec_cmds, results = execute_step(save, st)
            all_cmds.extend(exec_cmds)
            if target_code == "CRASH_EXIT_1":
                for r_rc, r_out in results:
                    if r_rc == 1:
                        verb = st.cmd[0] if st.cmd else "?"
                        r_msg = str(r_out.get("reason") or "")[:60]
                        if f"CRASH_EXIT_1:{verb}:{r_msg}" == target_bucket:
                            return True, all_cmds
            # Fast SQLite-only check after each step so we stop as soon as the violation appears
            if not need_engine_check and target_code != "CRASH_EXIT_1":
                if target_bucket in {v.bucket_key() for v in check_db_invariants(save)}:
                    return True, all_cmds
        if need_engine_check:
            if target_bucket in {v.bucket_key() for v in _check_all(save, sealed=sealed)}:
                return True, all_cmds
        return False, all_cmds
    finally:
        for suf in ("", "-wal", "-shm"):
            p = Path(f"{save}{suf}")
            if p.exists():
                try:
                    p.unlink()
                except OSError:
                    pass


def shrink_steps(
    *,
    new_cmd: list[str],
    steps: list[Step],
    target_bucket: str,
    target_code: str,
    sealed: bool,
    max_attempts: int = 140,
) -> list[list[str]]:
    """Shrink `steps` via ddmin chunk deletion + single-step pruning to shortest CLI repro."""
    scratch = get_soak_scratch("shrink")
    try:
        current = list(steps)
        ok, best_cmds = _reproduces(new_cmd, current, target_bucket, target_code, sealed=sealed, scratch=scratch)
        if not ok:
            return best_cmds

        attempts = 0
        # 1. ddmin chunk removal (binary granularity)
        n = 2
        while len(current) >= 2 and attempts < max_attempts:
            chunk = max(1, len(current) // n)
            reduced = False
            i = 0
            while i < len(current) and attempts < max_attempts:
                cand = current[:i] + current[i + chunk:]
                attempts += 1
                hit, cmds = _reproduces(new_cmd, cand, target_bucket, target_code, sealed=sealed, scratch=scratch)
                if hit:
                    current = cand
                    best_cmds = cmds
                    n = max(2, n - 1)
                    reduced = True
                    break
                i += chunk
            if not reduced:
                if chunk == 1:
                    break
                n = min(len(current), n * 2)

        # 2. Final reverse single-step pass (handles cascading dependencies)
        changed = True
        while changed and attempts < max_attempts:
            changed = False
            for idx in range(len(current) - 1, -1, -1):
                if attempts >= max_attempts:
                    break
                cand = current[:idx] + current[idx + 1:]
                attempts += 1
                hit, cmds = _reproduces(new_cmd, cand, target_bucket, target_code, sealed=sealed, scratch=scratch)
                if hit:
                    current = cand
                    best_cmds = cmds
                    changed = True
                    break

        return best_cmds
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def format_cli_repro(cmds: list[list[str]]) -> str:
    lines = []
    for c in cmds:
        parts = []
        for tok in c:
            if any(ch in tok for ch in (' ', '"', "'", '{', '}', '[', ']')):
                parts.append(json.dumps(tok))
            else:
                parts.append(tok)
        lines.append("python3 -B -m methuselah --save game.db --json " + " ".join(parts))
    return "\n".join(lines)


# ---------- Parallel Runner & CLI ----------


def _worker_run(args_tuple: tuple[int, int, bool, bool, bool, list[str], bool]) -> dict[str, Any]:
    seed, steps, recast, sealed, keep_going, ignore_list, do_shrink = args_tuple
    return run_single_seed(
        seed,
        steps=steps,
        recast=recast,
        sealed=sealed,
        keep_going=keep_going,
        ignore_codes=set(ignore_list),
        do_shrink=do_shrink,
    )


def _shrink_worker(rec: FaultRecord) -> FaultRecord:
    if not rec.shrunk_cmds:
        rec.shrunk_cmds = shrink_steps(
            new_cmd=rec.new_cmd,
            steps=rec.steps,
            target_bucket=rec.bucket,
            target_code=rec.code,
            sealed=rec.sealed,
        )
    return rec


def run_soak_suite(
    seeds: list[int],
    *,
    steps: int = 80,
    workers: int = 4,
    recast_rate: float = 0.25,
    sealed_rate: float = 0.0,
    keep_going: bool = True,
    ignore_codes: set[str] | None = None,
    do_shrink: bool = True,
) -> dict[str, Any]:
    """Run multiple seeds in parallel, deduplicate by fault bucket, and shrink once per bucket."""
    t0 = time.monotonic()
    ignore_list = sorted(ignore_codes or set())
    jobs: list[tuple[int, int, bool, bool, bool, list[str], bool]] = []
    for s in seeds:
        r = random.Random(s * 7919 + 13)
        recast = r.random() < recast_rate
        sealed = r.random() < sealed_rate
        # Always skip per-seed shrink here; we shrink only the shortest candidate per bucket below!
        jobs.append((s, steps, recast, sealed, keep_going, ignore_list, False))

    results: list[dict[str, Any]] = []
    if workers <= 1 or len(jobs) <= 1:
        for j in jobs:
            results.append(_worker_run(j))
    else:
        with concurrent.futures.ProcessPoolExecutor(max_workers=workers) as pool:
            for res in pool.map(_worker_run, jobs):
                results.append(res)

    # Deduplicate by fault bucket, keeping the SHORTEST raw trace across all seeds!
    best_by_bucket: dict[str, FaultRecord] = {}
    counts_by_bucket: dict[str, int] = {}
    total_steps = 0
    for r in results:
        total_steps += int(r["steps"])
        for rec in r["faults"]:
            bk = rec.bucket
            counts_by_bucket[bk] = counts_by_bucket.get(bk, 0) + 1
            prev = best_by_bucket.get(bk)
            if prev is None or len(rec.steps) < len(prev.steps):
                best_by_bucket[bk] = rec

    # Shrink ONLY once per distinct fault bucket (in parallel!)
    records = list(best_by_bucket.values())
    if do_shrink and records:
        if workers <= 1 or len(records) <= 1:
            records = [_shrink_worker(rec) for rec in records]
        else:
            with concurrent.futures.ProcessPoolExecutor(max_workers=min(workers, len(records))) as pool:
                records = list(pool.map(_shrink_worker, records))

    elapsed = round(time.monotonic() - t0, 2)
    return {
        "seeds_run": len(seeds),
        "total_steps": total_steps,
        "elapsed_seconds": elapsed,
        "counts_by_bucket": counts_by_bucket,
        "distinct_faults": [
            {
                "code": rec.code,
                "bucket": rec.bucket,
                "count": counts_by_bucket[rec.bucket],
                "seed": rec.seed,
                "recast": rec.recast,
                "sealed": rec.sealed,
                "detail": rec.detail,
                "repro_len": len(rec.shrunk_cmds),
                "repro_cmds": rec.shrunk_cmds,
            }
            for rec in sorted(records, key=lambda x: (-counts_by_bucket[x.bucket], x.bucket))
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Random-play soak tester with independent Part 3 DB invariants.")
    parser.add_argument("--seeds", type=int, default=12, help="Number of seeds to run (1..N).")
    parser.add_argument("--seed-start", type=int, default=1, help="First seed number.")
    parser.add_argument("--seed-list", type=str, default=None, help="Comma-separated explicit seed list.")
    parser.add_argument("--steps", type=int, default=80, help="Max random steps per seed.")
    parser.add_argument("--workers", type=int, default=min(6, max(1, (os.cpu_count() or 4) // 2)), help="Parallel worker processes.")
    parser.add_argument("--recast-rate", type=float, default=0.25, help="Fraction of seeds using --recast.")
    parser.add_argument("--sealed-rate", type=float, default=0.05, help="Fraction of seeds using --sealed.")
    parser.add_argument("--stop-on-first", action="store_true", help="Stop each seed at its first violation.")
    parser.add_argument("--ignore", type=str, default="", help="Comma-separated violation codes to ignore.")
    parser.add_argument("--no-shrink", action="store_true", help="Disable delta-debugging shrinking.")
    parser.add_argument("--json-out", type=str, default=None, help="Write JSON summary to file.")
    parser.add_argument("--check-only", type=str, default=None, help="Run independent DB invariants on an existing save file.")
    args = parser.parse_args(argv)

    if args.check_only:
        vs = check_db_invariants(Path(args.check_only))
        if not vs:
            print("OK: 0 independent invariant violations.")
            return 0
        for v in vs:
            print(f"FAIL [{v.code}] {v.detail}")
        return 1

    if args.seed_list:
        seeds = [int(x.strip()) for x in args.seed_list.split(",") if x.strip()]
    else:
        seeds = list(range(args.seed_start, args.seed_start + args.seeds))

    ignore_codes = {x.strip() for x in args.ignore.split(",") if x.strip()}
    summary = run_soak_suite(
        seeds,
        steps=args.steps,
        workers=args.workers,
        recast_rate=args.recast_rate,
        sealed_rate=args.sealed_rate,
        keep_going=not args.stop_on_first,
        ignore_codes=ignore_codes,
        do_shrink=not args.no_shrink,
    )

    if args.json_out:
        out_p = Path(args.json_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print(
        f"Soak finished: seeds={summary['seeds_run']} steps={summary['total_steps']} "
        f"elapsed={summary['elapsed_seconds']}s distinct_faults={len(summary['distinct_faults'])}"
    )
    for item in summary["distinct_faults"]:
        label = item["bucket"] if item.get("bucket") and item["bucket"] != item["code"] else item["code"]
        print(f"\n[{label}] hits={item['count']} seed={item['seed']} recast={item['recast']} sealed={item['sealed']} cmds={item['repro_len']}")
        print(f"  detail: {item['detail']}")
        if item["repro_cmds"]:
            for line in format_cli_repro(item["repro_cmds"]).splitlines():
                print(f"  $ {line}")

    return 0 if not summary["distinct_faults"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
