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
from collections import deque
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
from methuselah.gateways import SHIP_ARRIVAL_EVENT_KINDS, SHIP_DEPARTURE_EVENT_KINDS  # noqa: E402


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

        # Check active salvage runs and resident life turns (Eighth review open-thing invariants)
        for sr in conn.execute(
            "SELECT id, player_id, captain_id FROM salvage_runs WHERE status = 'active'"
        ).fetchall():
            if sr["player_id"] in non_living_ids or sr["captain_id"] in non_living_ids:
                violations.append(
                    Violation(
                        "INV_DEAD_SALVAGE_RUN",
                        f"active salvage_run {sr['id']} has non-living player={sr['player_id']} or captain={sr['captain_id']}",
                    )
                )
            for d in pending_due:
                if d["kind"] in ("bunk_night_tick", "living_costs_tick") and (
                    str(d["id"]).startswith(f"bunk:{sr['player_id']}:")
                    or str(d["id"]).startswith(f"living:{sr['player_id']}:")
                ):
                    violations.append(
                        Violation(
                            "INV_SALVAGE_LIVING_TICK",
                            f"player {sr['player_id']} on active salvage_run {sr['id']} still has pending station tick {d['id']}",
                        )
                    )
        cur_player_ids = {pid for pid, prow in people.items() if prow.get("is_player")}
        for lt in conn.execute(
            "SELECT turn_id, person_id, other_person_id FROM resident_life_turns WHERE status = 'active'"
        ).fetchall():
            if lt["person_id"] in cur_player_ids or lt["person_id"] in non_living_ids or (
                lt["other_person_id"] and lt["other_person_id"] in non_living_ids
            ):
                violations.append(
                    Violation(
                        "INV_INVALID_LIFE_TURN",
                        f"active life turn {lt['turn_id']} invalid for person={lt['person_id']} other={lt['other_person_id']} players={sorted(cur_player_ids)}",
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
                    if d["kind"] in (*SHIP_ARRIVAL_EVENT_KINDS, "voyage_outcome", "situation_default", "scheduled_effects"):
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
                # Frozen bunk tick after returning from voyage: on station (not aboard ship or active salvage) with nights_left > 0
                on_active_salvage = (
                    conn.execute(
                        "SELECT 1 FROM salvage_runs WHERE player_id = ? AND status = 'active' LIMIT 1",
                        (apid,),
                    ).fetchone()
                    is not None
                )
                if ap["ship_id"] is None and not on_active_salvage and int(ap["bunk_nights_left"] or 0) > 0:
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

        # 11. Resident life-thread invariants (requests, drift timers, notices, remarks, per-player scoping)
        valid_req_statuses = {"raised", "done", "refused", "failed", "closed", "drifted"}
        valid_player_req_statuses = valid_req_statuses | {"noticed"}
        terminal_req_statuses = {"done", "refused", "failed", "closed", "drifted"}
        req_status_by_id: dict[str, str] = {}
        for pr_row in conn.execute("SELECT person_id, request_id, status FROM person_requests").fetchall():
            rpid = str(pr_row["person_id"])
            rid = str(pr_row["request_id"])
            rst = str(pr_row["status"])
            req_status_by_id[rid] = rst
            if rpid not in people:
                violations.append(
                    Violation("INV_REQUEST_UNKNOWN_PERSON", f"person_requests {rid} references missing person {rpid}")
                )
            elif rst not in valid_req_statuses:
                violations.append(
                    Violation("INV_REQUEST_INVALID_STATUS", f"person_requests {rid} has invalid status {rst!r}")
                )
            elif rst == "raised":
                p_obj = people[rpid]
                if p_obj["status"] != "alive" or p_obj["ship_id"] is not None:
                    violations.append(
                        Violation(
                            "INV_UNAVAILABLE_OPEN_REQUEST",
                            f"person {rpid} (status={p_obj['status']}, ship_id={p_obj['ship_id']}) still has raised request {rid}",
                        )
                    )
        for pl_row in conn.execute("SELECT player_id, person_id, request_id, status FROM player_request_log").fetchall():
            if str(pl_row["player_id"]) not in people or str(pl_row["person_id"]) not in people:
                violations.append(
                    Violation("INV_PLAYER_REQUEST_UNKNOWN_ENTITY", f"player_request_log {pl_row['request_id']} unknown player/person")
                )
            elif str(pl_row["status"]) not in valid_player_req_statuses:
                violations.append(
                    Violation("INV_PLAYER_REQUEST_INVALID_STATUS", f"player_request_log {pl_row['request_id']} invalid status {pl_row['status']!r}")
                )
        for d in pending_due:
            if d["kind"] == "thread_drift":
                try:
                    pl = json.loads(d["payload_json"] or "{}")
                except ValueError:
                    pl = {}
                dpid = str(pl.get("person_id") or "")
                drid = str(pl.get("request_id") or "")
                if dpid in non_living_ids:
                    violations.append(
                        Violation(
                            "INV_DEAD_PENDING_THREAD_DRIFT",
                            f"non-living {dpid} still has pending thread_drift {d['id']}",
                        )
                    )
                elif drid and req_status_by_id.get(drid) in terminal_req_statuses:
                    violations.append(
                        Violation(
                            "INV_STALE_THREAD_DRIFT",
                            f"pending thread_drift {d['id']} targets already-{req_status_by_id[drid]} request {drid}",
                        )
                    )
        for lt_row in conn.execute("SELECT turn_id, person_id FROM resident_life_turns WHERE status = 'active'").fetchall():
            if str(lt_row["person_id"]) in non_living_ids:
                violations.append(
                    Violation(
                        "INV_DEAD_ACTIVE_LIFE_TURN",
                        f"non-living {lt_row['person_id']} still has active life turn {lt_row['turn_id']}",
                    )
                )
        for pn_row in conn.execute("SELECT place_id, notice_key FROM place_notices").fetchall():
            if str(pn_row["place_id"]) not in places:
                violations.append(
                    Violation("INV_NOTICE_UNKNOWN_PLACE", f"place_notices {pn_row['notice_key']} at missing place {pn_row['place_id']}")
                )
        for tr_row in conn.execute("SELECT id, person_id, text FROM thread_remarks").fetchall():
            if str(tr_row["person_id"]) not in people or not str(tr_row["text"] or "").strip():
                violations.append(
                    Violation("INV_INVALID_THREAD_REMARK", f"thread_remarks {tr_row['id']} invalid person={tr_row['person_id']}")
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


def run_cli_inproc_raw(save: Path, args: list[str], *, json_mode: bool = True) -> tuple[int, dict[str, Any], str]:
    """Run methuselah.cli.main in-process and return (rc, parsed_json_or_empty, raw_stdout_plus_stderr)."""
    argv = ["--save", str(save)]
    if json_mode:
        argv.append("--json")
    argv.extend(args)
    buf_out = io.StringIO()
    buf_err = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
            rc = methuselah_cli.main(argv)
    except BaseException as exc:
        err_txt = f"Uncaught exception: {type(exc).__name__}: {exc}\n{buf_err.getvalue()}"
        return 1, {"ok": False, "reason": f"Uncaught exception: {type(exc).__name__}: {exc}", "stderr": buf_err.getvalue()}, err_txt
    raw_out = buf_out.getvalue()
    raw_err = buf_err.getvalue()
    combined = (raw_out + ("\n" + raw_err if raw_err else "")).strip()
    if json_mode:
        stripped = raw_out.strip()
        try:
            payload = json.loads(stripped) if stripped else {"ok": False, "reason": f"Empty output (stderr={raw_err})"}
        except json.JSONDecodeError:
            payload = {"ok": False, "reason": f"Invalid JSON output: {stripped[:200]}", "stderr": raw_err}
    else:
        payload = {"ok": rc == 0, "text": raw_out}
    return int(rc), payload, combined


def run_cli_inproc(save: Path, args: list[str]) -> tuple[int, dict[str, Any]]:
    """Run methuselah.cli.main in-process (exact CLI semantics, ~30x faster than subprocess)."""
    rc, payload, _raw = run_cli_inproc_raw(save, args, json_mode=True)
    return rc, payload


_FORBIDDEN_SEALED_TOKENS = (
    "storyteller_only",
    "believes false",
    "holding_back",
    "gated_topics",
    "events_processed",
    "event_count",
    "replayed_events",
)


def check_sealed_output_leaks(db_path: Path, cmd: list[str], raw_output: str) -> list[Violation]:
    """Audit raw narrator CLI output on a sealed save directly against SQLite ground truth."""
    if not raw_output:
        return []
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        meta = {str(r["key"]): str(r["value"]) for r in conn.execute("SELECT key, value FROM state_meta").fetchall()}
        if meta.get("sealed", "0") != "1":
            return []
        player_id = meta.get("player_id", "")
        known_fids = {
            str(r["fact_id"])
            for r in conn.execute("SELECT fact_id FROM knowledge_claims WHERE person_id = ?", (player_id,)).fetchall()
        }
        met_ids = {
            str(r["person_id"])
            for r in conn.execute("SELECT person_id FROM met_people WHERE player_id = ?", (player_id,)).fetchall()
        }
        unmet_living = [
            (str(r["id"]), str(r["name"]))
            for r in conn.execute(
                "SELECT id, name FROM people WHERE id != ? AND status = 'alive'",
                (player_id,),
            ).fetchall()
            if str(r["id"]) not in met_ids
        ]
        unlearned_hidden_facts = [
            (str(r["id"]), str(r["summary"]))
            for r in conn.execute("SELECT id, summary FROM facts WHERE visibility = 'hidden'").fetchall()
            if str(r["id"]) not in known_fids
        ]
        situation_ids = [str(r["id"]) for r in conn.execute("SELECT id FROM situations").fetchall()]
    finally:
        conn.close()

    low = raw_output.lower()
    verb = cmd[0] if cmd else "?"
    vs: list[Violation] = []

    for tok in _FORBIDDEN_SEALED_TOKENS:
        if tok in low:
            vs.append(
                Violation(
                    "INV_SEALED_SECRET_LEAK",
                    f"cmd={cmd} leaked forbidden field {tok!r}",
                    bucket=f"INV_SEALED_SECRET_LEAK:{verb}:forbidden:{tok}",
                )
            )

    import re as _re

    def _has_token(tok: str) -> bool:
        return bool(_re.search(rf"(?<![a-z0-9_-]){_re.escape(tok.lower())}(?![a-z0-9_-])", low))

    for fid, stmt in unlearned_hidden_facts:
        if _has_token(fid):
            vs.append(
                Violation(
                    "INV_SEALED_SECRET_LEAK",
                    f"cmd={cmd} leaked hidden fact id {fid!r}",
                    bucket=f"INV_SEALED_SECRET_LEAK:{verb}:hidden_fact_id",
                )
            )
            break
        if len(stmt) >= 18 and stmt.lower() in low:
            vs.append(
                Violation(
                    "INV_SEALED_SECRET_LEAK",
                    f"cmd={cmd} leaked hidden fact statement {stmt[:60]!r}",
                    bucket=f"INV_SEALED_SECRET_LEAK:{verb}:hidden_fact_stmt",
                )
            )
            break

    for pid, pname in unmet_living:
        if _has_token(pid):
            vs.append(
                Violation(
                    "INV_SEALED_SECRET_LEAK",
                    f"cmd={cmd} leaked unmet living resident id {pid!r}",
                    bucket=f"INV_SEALED_SECRET_LEAK:{verb}:unmet_person_id",
                )
            )
            break
        if " " in pname and pname.lower() in low:
            vs.append(
                Violation(
                    "INV_SEALED_SECRET_LEAK",
                    f"cmd={cmd} leaked unmet living resident name {pname!r}",
                    bucket=f"INV_SEALED_SECRET_LEAK:{verb}:unmet_person_name",
                )
            )
            break

    for sid in situation_ids:
        if _has_token(sid):
            vs.append(
                Violation(
                    "INV_SEALED_SECRET_LEAK",
                    f"cmd={cmd} leaked situation id {sid!r}",
                    bucket=f"INV_SEALED_SECRET_LEAK:{verb}:situation_id",
                )
            )
            break

    return vs


def audit_sealed_narrator_views(db_path: Path, rng: random.Random) -> list[Violation]:
    """Sweep narrator views (JSON + text) and probe --storyteller blocking on a sealed save."""
    conn = sqlite3.connect(str(db_path))
    try:
        row = conn.execute("SELECT value FROM state_meta WHERE key = 'sealed'").fetchone()
        if row is None or str(row[0]) != "1":
            return []
    finally:
        conn.close()

    vs: list[Violation] = []
    # 1. Check narrator-facing commands in JSON and text mode
    view_cmds = [["scene"], ["recap"], ["status"], ["look"], ["people"], ["ledger"], ["history"], ["brief"], ["contract", "show"], ["job", "list"], ["request", "list"]]
    for vc in rng.sample(view_cmds, k=3):
        for jm in (True, False):
            _rc, _out, raw = run_cli_inproc_raw(db_path, vc, json_mode=jm)
            vs.extend(check_sealed_output_leaks(db_path, vc + ([] if jm else ["--text"]), raw))

    # 2. Probe --storyteller blocking
    st_cmd = rng.choice([
        ["brief", "--storyteller"],
        ["people", "--storyteller"],
        ["ledger", "--storyteller"],
        ["contract", "show", "--storyteller"],
        ["history", "--storyteller"],
    ])
    rc_st, out_st, raw_st = run_cli_inproc_raw(db_path, st_cmd, json_mode=True)
    if rc_st != 2 or out_st.get("ok") is not False:
        vs.append(
            Violation(
                "INV_SEALED_STORYTELLER_ALLOWED",
                f"sealed save allowed {st_cmd}: rc={rc_st} ok={out_st.get('ok')}",
                bucket=f"INV_SEALED_STORYTELLER_ALLOWED:{st_cmd[0]}",
            )
        )
    vs.extend(check_sealed_output_leaks(db_path, st_cmd, raw_st))
    return vs


def execute_step(
    save: Path,
    step: Step,
) -> tuple[list[list[str]], list[tuple[int, dict[str, Any]]], list[str]]:
    """Execute one Step, resolving dynamic proposal/contract IDs, returning exact CLI argvs, results, and raw outputs."""
    executed_cmds: list[list[str]] = []
    results: list[tuple[int, dict[str, Any]]] = []
    raw_outputs: list[str] = []

    rc, out, raw = run_cli_inproc_raw(save, step.cmd, json_mode=True)
    executed_cmds.append(list(step.cmd))
    results.append((rc, out))
    raw_outputs.append(raw)
    if rc != 0:
        return executed_cmds, results, raw_outputs

    data = out.get("data") or {}
    pid = data.get("proposal_id")
    if pid and step.followup in ("confirm", "decline"):
        fcmd = [step.followup, str(pid), "--by-player", "Yes"]
        rc2, out2, raw2 = run_cli_inproc_raw(save, fcmd, json_mode=True)
        executed_cmds.append(fcmd)
        results.append((rc2, out2))
        raw_outputs.append(raw2)
        if rc2 == 0 and step.followup == "confirm" and step.contract_sign_by:
            # Find newly created contract ID from confirm result
            res_obj = (out2.get("data") or {}).get("result") or {}
            cid = res_obj.get("contract_id") or (res_obj.get("contract") or {}).get("id")
            if cid:
                scmd = ["contract", "sign", str(cid), "--by", step.contract_sign_by]
                rc3, out3, raw3 = run_cli_inproc_raw(save, scmd, json_mode=True)
                executed_cmds.append(scmd)
                results.append((rc3, out3))
                raw_outputs.append(raw3)
    return executed_cmds, results, raw_outputs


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
    "fan",
    "baffle",
    "noise",
    "tea",
    "ledger",
    "books",
    "sparks",
    "chalk",
    "gloves",
    "cardamom",
    "kettle",
    "mouth-organ",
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
            dep_kinds = (*SHIP_DEPARTURE_EVENT_KINDS, "situation_pressure")
            dep_ph = ",".join("?" for _ in dep_kinds)
            for dr in conn.execute(
                f"SELECT id, due_time, kind, payload_json FROM due_events WHERE status = 'pending' "
                f"AND kind IN ({dep_ph}) ORDER BY due_time ASC",
                dep_kinds,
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
        open_appointments = [
            str(r["id"])
            for r in conn.execute(
                """
                SELECT p.id FROM promises p
                JOIN attributes a ON a.subject_id = p.promiser_id AND a.key = ('appointment:' || p.id)
                WHERE p.status = 'open' AND p.promiser_id = ?
                ORDER BY p.id
                """,
                (pid,),
            ).fetchall()
        ]
        active_salvage_row = conn.execute(
            "SELECT id, wreck_id, captain_id, worked_json, findings_json FROM salvage_runs WHERE player_id = ? AND status = 'active' ORDER BY updated_event_seq DESC LIMIT 1",
            (pid,),
        ).fetchone()
        active_salvage = dict(active_salvage_row) if active_salvage_row is not None else None
        salvage_yard_done = int(
            conn.execute(
                "SELECT COUNT(*) FROM salvage_yard_log WHERE player_id = ?",
                (pid,),
            ).fetchone()[0]
        )
        known_facts = [
            str(r["fact_id"])
            for r in conn.execute(
                "SELECT DISTINCT fact_id FROM knowledge_claims WHERE person_id = ? ORDER BY fact_id",
                (pid,),
            ).fetchall()
        ]
        # On sealed saves, expose player-facing opaque note refs (`note-N`) so the random player
        # never injects raw internal fact IDs into `tell --fact`.
        known_fact_refs = [
            str(r["opaque_ref"])
            for r in conn.execute(
                """
                SELECT DISTINCT f.opaque_ref
                FROM knowledge_claims kc
                JOIN facts f ON f.id = kc.fact_id
                WHERE kc.person_id = ? AND f.opaque_ref IS NOT NULL
                ORDER BY f.opaque_ref
                """,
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
        # Unanswered life-thread questions scoped strictly to THIS player (`player_request_log`)
        answered_rids = {
            str(r["request_id"])
            for r in conn.execute(
                "SELECT request_id FROM person_player_answers WHERE player_id = ? AND request_id IS NOT NULL",
                (pid,),
            ).fetchall()
        }
        unanswered_thread_qs: list[dict[str, str]] = []
        for pr_row in conn.execute(
            """
            SELECT pr.person_id, pr.request_id, p.opaque_ref, p.requests_json
            FROM player_request_log pr
            JOIN people p ON p.id = pr.person_id
            WHERE pr.player_id = ? AND pr.status IN ('raised', 'noticed', 'done') AND p.status = 'alive'
            ORDER BY pr.request_id
            """,
            (pid,),
        ).fetchall():
            rid = str(pr_row["request_id"])
            if rid in answered_rids:
                continue
            try:
                rlist = json.loads(pr_row["requests_json"] or "[]")
            except ValueError:
                rlist = []
            for rspec in rlist:
                if isinstance(rspec, dict) and str(rspec.get("id") or "") == rid and str(rspec.get("ask_player") or "").strip():
                    unanswered_thread_qs.append(
                        {
                            "person_id": str(pr_row["person_id"]),
                            "opaque_ref": str(pr_row["opaque_ref"] or ""),
                            "request_id": rid,
                        }
                    )
                    break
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
            "open_appointments": open_appointments,
            "active_salvage": active_salvage,
            "salvage_yard_done": salvage_yard_done,
            "known_facts": known_facts,
            "known_fact_refs": known_fact_refs,
            "any_ship_departed": any_ship_departed,
            "unanswered_thread_qs": unanswered_thread_qs,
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


def _available_requests_via_cli(save: Path) -> list[dict[str, Any]]:
    rc, out = run_cli_inproc(save, ["request", "list"])
    if rc != 0:
        return []
    reqs = (out.get("data") or {}).get("requests") or []
    return [
        r for r in reqs
        if isinstance(r, dict) and r.get("id") and r.get("active_now") and r.get("status") in ("raised", "noticed")
    ]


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
    avail_reqs = [] if aboard else _available_requests_via_cli(save)

    candidates: list[tuple[float, Step]] = []

    # --- 1. Situation Actions (high weight: drives grounding, repair loans, resolutions!) ---
    if avail_acts:
        aid = rng.choice(avail_acts)
        candidates.append((28.0, Step(["act", aid], followup="confirm")))

    # --- 1b. Resident Life-Thread Requests (do / refuse / fail / answer) ---
    if avail_reqs and not aboard:
        req = rng.choice(avail_reqs)
        rid = str(req["id"])
        cost_m = int((req.get("cost") or {}).get("money", 0) or 0)
        if cost_m <= bal:
            candidates.append((18.0, Step(["request", "do", rid], followup="confirm")))
        candidates.append((4.0, Step(["request", "refuse", rid])))
        candidates.append((3.0, Step(["request", "fail", rid])))

    unanswered_qs = state.get("unanswered_thread_qs") or []
    if unanswered_qs and here_people and not aboard:
        here_lookup: dict[str, str] = {}
        for p in here_people:
            tok = str(p.get("id") or p.get("ref") or "")
            if p.get("id"):
                here_lookup[str(p["id"])] = tok
            if p.get("ref"):
                here_lookup[str(p["ref"])] = tok
        matching_qs = [
            q for q in unanswered_qs
            if q["person_id"] in here_lookup or (q["opaque_ref"] and q["opaque_ref"] in here_lookup)
        ]
        if matching_qs:
            q = rng.choice(matching_qs)
            who_tok = here_lookup.get(q["person_id"]) or here_lookup.get(q["opaque_ref"])
            if who_tok:
                ans_text = rng.choice([
                    "Yes, go with the steady cert and ginger tea.",
                    "No, keep it polite, take the fast leap and plain black tea.",
                ])
                candidates.append(
                    (20.0, Step(["request", "answer", who_tok, "--request", q["request_id"], "--text", ans_text]))
                )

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
    active_salvage_mv = state.get("active_salvage")
    if not aboard and active_salvage_mv is None and exits:
        # Prefer unvisited places / places with traces, or exits longer than remaining shift time
        max_ex_m = max((ex["minutes"] for ex in exits), default=0)
        salvage_targets = [
            ex for ex in exits
            if (state.get("salvage_yard_done", 0) == 0 and ex["to"] in ("repair-yard", "docks-concourse"))
            or (state.get("salvage_yard_done", 0) >= 1 and ex["to"] in ("berths-north", "repair-yard", "docks-concourse"))
        ]
        if shift_due is not None and 0 < shift_due < max_ex_m:
            long_exits = [ex for ex in exits if ex["minutes"] > shift_due]
            ex = rng.choice(long_exits) if long_exits else rng.choice(exits)
            move_w = 34.0
        elif salvage_targets and rng.random() < 0.30:
            ex = rng.choice(salvage_targets)
            move_w = 18.0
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

    # --- 4b. Salvage trips & mid-salvage actions/deaths (Eighth review coverage) ---
    active_salvage = state.get("active_salvage")
    if active_salvage is not None:
        # Out on a salvage wreck: inspect, work, decide finds, wait, return, try station-blocked passerby, or die/kill captain!
        worked = json.loads(active_salvage.get("worked_json") or "{}")
        findings = json.loads(active_salvage.get("findings_json") or "{}")
        pending_finds = [fid for fid, st in findings.items() if isinstance(st, dict) and st.get("status") != "resolved"]
        if pending_finds:
            fid = pending_finds[0]
            choice = "report-and-return" if fid == "kemi-osei-tin" else "pocket-quietly"
            candidates.append((28.0, Step(["salvage", "decide", fid, choice], followup="confirm")))
        else:
            comps_for_wreck = {
                "glass-kettle": ["manifold-bay", "aft-tank-collar", "pilot-cubby"],
                "quiet-meridian": ["bus-locker", "core-drawer"],
                "marigold-seven": ["tail-thruster-cage", "cargo-spine"],
            }.get(str(active_salvage["wreck_id"]), ["manifold-bay"])
            unworked = [c for c in comps_for_wreck if c not in worked]
            if unworked:
                comp = rng.choice(unworked)
                candidates.append((18.0, Step(["salvage", "inspect", comp])))
                candidates.append((18.0, Step(["salvage", "work", comp, "--mode", rng.choice(["careful", "fast"])], followup="confirm")))
            candidates.append((20.0, Step(["salvage", "return"], followup="confirm")))
        # Also test waiting on wreck (verifies living/bunk ticks stay paused!), blocked passerby, and mid-salvage deaths!
        candidates.append((8.0, Step(["wait", rng.choice(["4h", "2d"]), "--through"])))
        candidates.append((4.0, Step(["passerby", "meet"])))
        if rng.random() < 0.55:
            candidates.append((12.0, Step(["attempt", "--text", "eva tether snap", "--acts", json.dumps([{"act": "die", "hazard": "vacuum"}])], followup="confirm")))
        else:
            cap_id = str(active_salvage.get("captain_id") or "sanaa-haddad")
            candidates.append((12.0, Step(["attempt", "--text", "captain stroke", "--acts", json.dumps([{"act": "die", "who": cap_id, "hazard": "accident"}])], followup="confirm")))
    elif not aboard:
        if loc == "repair-yard":
            candidates.append((16.0, Step(["salvage", "strip", "lot-valve-crates", "--mode", rng.choice(["careful", "fast"])], followup="confirm")))
        if loc in ("berths-north", "repair-yard") and state.get("salvage_yard_done", 0) >= 1:
            candidates.append((20.0, Step(["salvage", "launch", "glass-kettle"], followup="confirm")))

    # --- 4c. Direct `appointment go` & `appointment list` (Eighth review coverage) ---
    if not aboard and active_salvage is None and state.get("open_appointments"):
        appt_id = rng.choice(state["open_appointments"])
        candidates.append((18.0, Step(["appointment", "go", appt_id])))
        candidates.append((3.0, Step(["appointment", "list"])))

    # --- 5. Talk & Tell ---
    if here_refs:
        who = rng.choice(here_refs)
        topic = rng.choice(_TOPICS)
        candidates.append((11.0, Step(["talk", who, "--topic", topic])))
        tell_pool = state["known_fact_refs"] if state["sealed"] else state["known_facts"]
        if tell_pool:
            fact = rng.choice(tell_pool)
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
    candidates.append((2.0, Step([rng.choice(["recap", "status", "next", "scene", "ledger", "look", "history"])] if rng.random() < 0.85 else ["request", "list"])))

    total_w = sum(w for w, _ in candidates)
    pick = rng.uniform(0, total_w)
    acc = 0.0
    for w, step in candidates:
        acc += w
        if pick <= acc:
            return step
    return candidates[-1][1]


# ---------- Situation-Following & Authored-Ending Coverage ----------


def list_authored_endings(content_dir: Path = CONTENT_DIR) -> list[dict[str, str]]:
    """Read all authored (situation_id, outcome_id, kind) endings from content/situations/*.json."""
    out: list[dict[str, str]] = []
    sit_dir = content_dir / "situations"
    if not sit_dir.is_dir():
        return out
    for p in sorted(sit_dir.glob("*.json")):
        try:
            tpl = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        sid = str(tpl.get("id") or p.stem)
        for r in tpl.get("resolutions") or []:
            if r.get("id"):
                out.append({"situation": sid, "outcome": str(r["id"]), "kind": "resolution"})
        for d in tpl.get("default_outcomes") or []:
            if d.get("id"):
                out.append({"situation": sid, "outcome": str(d["id"]), "kind": "default_outcome"})
    return out


def read_resolved_endings(db_path: Path) -> list[tuple[str, str]]:
    """Return all (situation_id, resolved_outcome) currently resolved in SQLite."""
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT id, resolved_outcome FROM situations WHERE resolved = 1 AND resolved_outcome IS NOT NULL ORDER BY id"
        ).fetchall()
        return [(str(r["id"]), str(r["resolved_outcome"])) for r in rows]
    finally:
        conn.close()


def _resolve_role_ref(val: Any, bindings: dict[str, Any]) -> str | None:
    if not isinstance(val, str) or not val:
        return None
    if val.startswith("$"):
        role = val[1:]
        b = bindings.get(role)
        if isinstance(b, dict):
            return str(b.get("id") or "") or None
        if isinstance(b, str):
            return b or None
        return None
    return val


def _bfs_next_hop(conn: sqlite3.Connection, start: str, goal: str) -> str | None:
    """Return the first exit place ID on a shortest path from `start` to `goal`."""
    if start == goal:
        return None
    adj: dict[str, list[str]] = {}
    for r in conn.execute("SELECT from_place_id, to_place_id FROM routes ORDER BY from_place_id, to_place_id").fetchall():
        adj.setdefault(str(r["from_place_id"]), []).append(str(r["to_place_id"]))
    q: deque[tuple[str, str | None]] = deque([(start, None)])
    seen = {start}
    while q:
        cur, first = q.popleft()
        for nxt in adj.get(cur, ()):
            step_first = nxt if first is None else first
            if nxt == goal:
                return step_first
            if nxt not in seen:
                seen.add(nxt)
                q.append((nxt, step_first))
    return None


def _minutes_until_place_open(conn: sqlite3.Connection, place_id: str, now_iso: str) -> int:
    """Compute minutes until `place_id` opens (0 if already open)."""
    row = conn.execute("SELECT open_hours_json FROM places WHERE id = ?", (place_id,)).fetchone()
    if row is None or not row["open_hours_json"]:
        return 0
    try:
        oh = json.loads(row["open_hours_json"])
    except ValueError:
        return 0
    if not isinstance(oh, dict):
        return 0
    o_str = str(oh.get("from") or oh.get("open") or "00:00")
    c_str = str(oh.get("to") or oh.get("close") or "24:00")
    days_allowed = [str(d).lower()[:3] for d in (oh.get("days") or ["mon", "tue", "wed", "thu", "fri", "sat", "sun"])]
    day_names = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    oh_m = int(o_str.split(":")[0]) * 60 + int(o_str.split(":")[1])
    ch_m = int(c_str.split(":")[0]) * 60 + int(c_str.split(":")[1])
    dt = _parse_iso(now_iso)
    cur_m = dt.hour * 60 + dt.minute
    cur_day = day_names[dt.weekday()]
    if cur_day in days_allowed and (o_str == "00:00" and c_str in ("24:00", "23:59")):
        return 0
    if cur_day in days_allowed and oh_m <= cur_m < max(oh_m, ch_m - 25):
        return 0
    # Find next allowed day/opening time
    for offset in range(0, 8):
        cand_dt = dt + timedelta(days=offset)
        cand_day = day_names[cand_dt.weekday()]
        if cand_day not in days_allowed:
            continue
        if offset == 0 and cur_m < oh_m:
            return oh_m - cur_m + 2
        if offset > 0:
            return (1440 - cur_m) + (offset - 1) * 1440 + oh_m + 2
    return 60


def _minutes_until_person_at(conn: sqlite3.Connection, person_id: str, place_id: str, now_iso: str) -> int | None:
    """Estimate minutes until `person_id` is scheduled at `place_id` (0 if currently there)."""
    dt = _parse_iso(now_iso)
    cur_m = dt.hour * 60 + dt.minute
    rows = conn.execute(
        "SELECT from_minute, to_minute FROM schedules WHERE person_id = ? AND location_id = ? ORDER BY from_minute ASC",
        (person_id, place_id),
    ).fetchall()
    if not rows:
        return None
    best: int | None = None
    for r in rows:
        fm, tm = int(r["from_minute"]), int(r["to_minute"])
        if fm <= cur_m < max(fm, tm - 20):
            return 0
        diff = (fm - cur_m) % 1440
        if diff == 0:
            diff = 1440
        if best is None or diff < best:
            best = diff + 2
    return best


def _eval_simple_cond(
    cond: dict[str, Any],
    *,
    bindings: dict[str, Any],
    known_facts: set[str],
    contracts_status: dict[str, str],
    attrs: dict[tuple[str, str], Any],
    ships_status: dict[str, str],
) -> bool:
    ctype = str(cond.get("type") or "")
    if ctype == "not":
        return not _eval_simple_cond(
            cond.get("cond") or {},
            bindings=bindings,
            known_facts=known_facts,
            contracts_status=contracts_status,
            attrs=attrs,
            ships_status=ships_status,
        )
    if ctype == "person_knows":
        fid = _resolve_role_ref(cond.get("fact"), bindings)
        return bool(fid and fid in known_facts)
    if ctype == "contract_status":
        cid = _resolve_role_ref(cond.get("contract"), bindings)
        return bool(cid and contracts_status.get(cid) == cond.get("status"))
    if ctype == "ship_status":
        sid = _resolve_role_ref(cond.get("ship"), bindings)
        return bool(sid and ships_status.get(sid) == cond.get("status"))
    if ctype == "value_compare":
        subj = _resolve_role_ref(cond.get("subject"), bindings)
        key = str(cond.get("key") or "")
        op = str(cond.get("op") or "==")
        want = cond.get("value")
        cur = attrs.get((subj or "", key), False if isinstance(want, bool) else 0)
        if op == "==":
            return cur == want
        if op == "!=":
            return cur != want
        return True
    return True


def _parse_duration_minutes(dur: Any) -> int:
    s = str(dur or "").strip().lower()
    if not s:
        return 0
    if s.endswith("m"):
        return int(s[:-1])
    if s.endswith("h"):
        return int(s[:-1]) * 60
    if s.endswith("d"):
        return int(s[:-1]) * 1440
    return 0


def _plan_actions_for_resolution(
    tpl: dict[str, Any],
    res: dict[str, Any],
    *,
    bindings: dict[str, Any],
    known_facts: set[str],
    contracts_status: dict[str, str],
    attrs: dict[tuple[str, str], Any],
    ships_status: dict[str, str],
) -> list[dict[str, Any]]:
    """Backchain from a target resolution's conditions through `tpl['actions']` (100% generic, data-driven)."""
    player_actions = [a for a in (tpl.get("actions") or []) if not a.get("npc") and not str(a.get("id", "")).startswith("cancel-")]

    def _action_satisfies(act: dict[str, Any], cond: dict[str, Any]) -> bool:
        ctype = str(cond.get("type") or "")
        effects = act.get("effects") or []
        if ctype == "value_compare":
            subj = _resolve_role_ref(cond.get("subject"), bindings)
            key = str(cond.get("key") or "")
            want = cond.get("value")
            for eff in effects:
                if eff.get("type") == "set_value" and _resolve_role_ref(eff.get("subject"), bindings) == subj and str(eff.get("key") or "") == key and eff.get("value") == want:
                    return True
        elif ctype == "contract_status":
            cid = _resolve_role_ref(cond.get("contract"), bindings)
            want = str(cond.get("status") or "")
            for eff in effects:
                if eff.get("type") == "contract_set" and _resolve_role_ref(eff.get("contract"), bindings) == cid and str(eff.get("status") or "") == want:
                    return True
        elif ctype == "fact_visible":
            fid = _resolve_role_ref(cond.get("fact"), bindings)
            want_hidden = bool(cond.get("hidden", False))
            for eff in effects:
                if eff.get("type") == "set_fact" and _resolve_role_ref(eff.get("fact"), bindings) == fid and bool(eff.get("hidden", False)) == want_hidden:
                    return True
        elif ctype == "person_knows":
            fid = _resolve_role_ref(cond.get("fact"), bindings)
            for eff in effects:
                if eff.get("type") == "learn_fact" and _resolve_role_ref(eff.get("fact"), bindings) == fid:
                    return True
        return False

    def _expand_conds(conds: list[dict[str, Any]]) -> list[dict[str, Any]]:
        flat: list[dict[str, Any]] = []
        for c in conds:
            if c.get("type") == "any":
                sub = c.get("conds") or []
                if sub:
                    flat.append(sub[0])
            else:
                flat.append(c)
        return flat

    # Find terminal player actions whose effects satisfy all unsatisfied conditions of `res`
    res_conds = _expand_conds(res.get("if") or [])
    unsat_res = [
        c for c in res_conds
        if not _eval_simple_cond(c, bindings=bindings, known_facts=known_facts, contracts_status=contracts_status, attrs=attrs, ships_status=ships_status)
    ]
    # Pick player actions that satisfy the most unsatisfied resolution conditions
    needed_ids: list[str] = []
    seen_ids: set[str] = set()

    def _add_prereqs(act: dict[str, Any], depth: int = 0) -> None:
        if depth > 6:
            return
        aid = str(act["id"])
        if aid in seen_ids:
            return
        seen_ids.add(aid)
        for c in _expand_conds(act.get("if") or []):
            if c.get("type") == "not":
                continue
            if _eval_simple_cond(c, bindings=bindings, known_facts=known_facts, contracts_status=contracts_status, attrs=attrs, ships_status=ships_status):
                continue
            for prod in player_actions:
                if _action_satisfies(prod, c):
                    _add_prereqs(prod, depth + 1)
                    break
        needed_ids.append(aid)

    scored = [
        (sum(1 for c in unsat_res if _action_satisfies(a, c)), a)
        for a in player_actions
    ]
    scored = [(sc, a) for sc, a in scored if sc > 0]
    scored.sort(key=lambda x: -x[0])
    if scored:
        _add_prereqs(scored[0][1])

    by_id = {str(a["id"]): a for a in player_actions}
    return [by_id[aid] for aid in needed_ids if aid in by_id]


def _pick_story_step(
    save: Path,
    rng: random.Random,
    state: dict[str, Any],
    step_idx: int,
    story_ctx: dict[str, Any],
) -> Step | None:
    """General situation-follower: navigates via BFS/schedules, unlocks leads, chooses among available actions.

    Reads live situation templates & bindings from SQLite (works on default and recast worlds alike).
    """
    if state["player"]["ship_id"] is not None:
        return Step(["wait", rng.choice(["15d", "40d", "70d"]), "--through"])

    # In default-outcome mode, do a bit of ordinary play then advance time so default outcomes fire!
    if story_ctx.get("let_default"):
        if step_idx >= story_ctx.get("default_wait_after", 4):
            return Step(["wait", rng.choice(["25d", "45d", "70d"]), "--through"])
        return None

    conn = sqlite3.connect(str(save))
    conn.row_factory = sqlite3.Row
    try:
        sits = [
            dict(r)
            for r in conn.execute("SELECT id, resolved, bindings_json, template_json FROM situations ORDER BY id").fetchall()
        ]
        unresolved = [s for s in sits if not int(s["resolved"] or 0)]
        if not unresolved:
            # All situations resolved! Occasionally wait for scheduled voyage returns or fall back to random play.
            if state["any_ship_departed"] and rng.random() < 0.6:
                return Step(["wait", "70d", "--through"])
            return None

        focus_id = story_ctx.get("focus_situation")
        focus = next((s for s in unresolved if s["id"] == focus_id), None)
        if focus is None:
            focus = rng.choice(unresolved)
            story_ctx["focus_situation"] = focus["id"]
            story_ctx["talked_roles"] = set()
            story_ctx["tried_actions"] = {}
            story_ctx["target_res_id"] = None
            story_ctx["target_action_id"] = None

        bindings = json.loads(focus["bindings_json"] or "{}")
        tpl = json.loads(focus["template_json"] or "{}")
        actions = [a for a in (tpl.get("actions") or []) if not a.get("npc")]
        if not actions:
            return None

        # Choose one target resolution uniformly across all authored resolutions of this situation
        # so every resolution branch gets equal coverage across seeds (default and recast alike!).
        resolutions = list(tpl.get("resolutions") or [])
        target_res_id = story_ctx.get("target_res_id")
        target_res = next((r for r in resolutions if r.get("id") == target_res_id), None)
        if target_res is None and resolutions:
            target_res = rng.choice(resolutions)
            story_ctx["target_res_id"] = target_res.get("id")

        pid = state["pid"]
        loc = state["loc"]
        now = state["now"]
        bal = state["balance"]
        known_facts = set(state["known_facts"])
        contracts_status = {
            str(r["id"]): str(r["status"])
            for r in conn.execute("SELECT id, status FROM contracts").fetchall()
        }
        ships_status = {
            str(r["id"]): str(r["status"])
            for r in conn.execute("SELECT id, status FROM ships").fetchall()
        }
        attrs: dict[tuple[str, str], Any] = {}
        for r in conn.execute("SELECT subject_id, key, value_json FROM attributes").fetchall():
            try:
                attrs[(str(r["subject_id"]), str(r["key"]))] = json.loads(r["value_json"])
            except ValueError:
                pass

        # Compute ordered prerequisite chain for `target_res` directly from the situation template
        planned_actions = (
            _plan_actions_for_resolution(
                tpl,
                target_res,
                bindings=bindings,
                known_facts=known_facts,
                contracts_status=contracts_status,
                attrs=attrs,
                ships_status=ships_status,
            )
            if target_res is not None
            else []
        )
        planned_ids = {str(a["id"]) for a in planned_actions}

        # 1. If any planned action (or ready focus action) is available via `act` RIGHT HERE, execute it!
        avail_acts = _available_acts_via_cli(save)
        sit_action_ids = {str(a["id"]) for a in actions}
        avail_focus = [aid for aid in avail_acts if aid in sit_action_ids and not aid.startswith("cancel-")]
        tried_counts: dict[str, int] = story_ctx.setdefault("tried_actions", {})
        if avail_focus:
            # Strongly prefer actions on our planned chain for `target_res` so we don't accidentally
            # trigger a competing resolution before reaching the rarer branch!
            avail_planned = [aid for aid in avail_focus if aid in planned_ids and tried_counts.get(aid, 0) < 2]
            pick_pool = avail_planned if avail_planned else [aid for aid in avail_focus if tried_counts.get(aid, 0) < 2]
            affordable = []
            for aid in pick_pool:
                act_def = next((a for a in actions if a["id"] == aid), {})
                if int((act_def.get("cost") or {}).get("money", 0)) <= bal:
                    affordable.append(aid)
            if affordable:
                chosen_aid = affordable[0] if avail_planned else rng.choice(affordable)
                tried_counts[chosen_aid] = tried_counts.get(chosen_aid, 0) + 1
                return Step(["act", chosen_aid], followup="confirm")

        # 2. Check all player actions whose conditions are currently satisfied (preferring planned chain!)
        ready_actions: list[dict[str, Any]] = []
        for a in (planned_actions + [x for x in actions if str(x["id"]) not in planned_ids]):
            aid = str(a["id"])
            if aid.startswith("cancel-") or tried_counts.get(aid, 0) >= 2:
                continue
            cost_money = int((a.get("cost") or {}).get("money", 0))
            if cost_money > bal:
                continue
            conds = a.get("if") or []
            if all(
                _eval_simple_cond(
                    c,
                    bindings=bindings,
                    known_facts=known_facts,
                    contracts_status=contracts_status,
                    attrs=attrs,
                    ships_status=ships_status,
                )
                for c in conds
            ):
                ready_actions.append(a)

        if not ready_actions:
            # Nothing ready (e.g. waiting for a scheduled voyage or deadline) -> advance time
            return Step(["wait", rng.choice(["2d", "10d", "35d", "70d"]), "--through"])

        # Pick the first unsatisfied planned action if ready; if a planned lead's partial fact is already known
        # (e.g. one of two facts learned via talk), still visit/talk to the planned lead's `with` NPC to finish unlocking!
        planned_ready = [a for a in ready_actions if str(a["id"]) in planned_ids]
        if planned_ready:
            target_act = planned_ready[0]
            story_ctx["target_action_id"] = target_act["id"]
        else:
            planned_talk = [
                a for a in planned_actions
                if a.get("with") and tried_counts.get(f"talk_unlock:{a['id']}", 0) < 3
            ]
            if planned_talk:
                target_act = planned_talk[0]
                story_ctx["target_action_id"] = target_act["id"]
            else:
                advancing = [
                    a for a in ready_actions
                    if any(c.get("type") in ("person_knows", "contract_status") for c in (a.get("if") or []))
                ]
                cur_target_aid = story_ctx.get("target_action_id")
                pool = advancing if (advancing and rng.random() < 0.85) else ready_actions
                target_act = next((a for a in ready_actions if a["id"] == cur_target_aid), None)
                if target_act is None or (advancing and target_act not in advancing and rng.random() < 0.6):
                    target_act = rng.choice(pool)
                    story_ctx["target_action_id"] = target_act["id"]

        target_place = _resolve_role_ref(target_act.get("at"), bindings)
        target_with = _resolve_role_ref(target_act.get("with"), bindings)
        if not target_place:
            return None

        # 3. Map opaque refs from `people` CLI back to person IDs (works even on sealed saves!)
        ref_to_id = {
            str(r["opaque_ref"]): str(r["id"])
            for r in conn.execute("SELECT id, opaque_ref FROM people").fetchall()
            if r["opaque_ref"]
        }
        here_people = _people_here_via_cli(save)
        here_ids: set[str] = set()
        here_by_id: dict[str, str] = {}
        for p in here_people:
            raw_id = str(p.get("id") or "")
            raw_ref = str(p.get("ref") or "")
            resolved_id = raw_id if raw_id else ref_to_id.get(raw_ref, "")
            cli_token = raw_id or raw_ref or str(p.get("name") or "")
            if resolved_id and cli_token:
                here_ids.add(resolved_id)
                here_by_id[resolved_id] = cli_token

        # Run `look` whenever entering a room or when new traces have appeared there (unlocks timed leads!)
        trace_cnt = int(conn.execute("SELECT COUNT(*) FROM traces WHERE place_id = ?", (loc,)).fetchone()[0])
        looked_counts: dict[str, int] = story_ctx.setdefault("looked_trace_counts", {})
        if looked_counts.get(loc) != trace_cnt:
            looked_counts[loc] = trace_cnt
            return Step(["look"])

        bound_person_ids = {
            str(v["id"]): role
            for role, v in bindings.items()
            if isinstance(v, dict) and v.get("type") == "person" and v.get("id")
        }
        talked_roles: set[str] = story_ctx.setdefault("talked_roles", set())

        # Collect topic words dynamically from bound people's first names & situation traces/action labels.
        # On sealed saves, never leak unmet living residents' names or IDs into the player's `--topic` arg!
        met_ids = set(state["met"])
        unmet_forbidden_words: set[str] = set()
        if state["sealed"]:
            for ur in conn.execute("SELECT id, name FROM people WHERE status = 'alive'").fetchall():
                uid = str(ur["id"])
                if uid != pid and uid not in met_ids:
                    unmet_forbidden_words.add(uid.lower())
                    for part in str(ur["name"] or "").split():
                        if len(part) >= 3:
                            unmet_forbidden_words.add(part.lower())

        sit_words_list: list[str] = []
        for role, v in bindings.items():
            if isinstance(v, dict) and v.get("type") == "person" and v.get("id"):
                if state["sealed"] and str(v["id"]) not in met_ids:
                    continue
                prow = conn.execute("SELECT name FROM people WHERE id = ?", (v["id"],)).fetchone()
                if prow:
                    sit_words_list.append(str(prow["name"]).split()[0].lower())
        import re as _re
        # Prioritize words from the action's own `lead_topics`, label, and situation summary
        priority_blobs = [str(target_act.get("label") or ""), str(tpl.get("summary") or "")]
        priority_blobs.extend(str(t) for t in (target_act.get("lead_topics") or []))
        text_blobs = [str(t.get("text") or "") for t in (tpl.get("traces") or [])]
        text_blobs.extend(str(a.get("label") or "") for a in actions)
        for a in actions:
            text_blobs.extend(str(t) for t in (a.get("lead_topics") or []))
        if not state["sealed"]:
            text_blobs.extend(str(f) for f in (tpl.get("hidden_facts") or []))
        stop_w = {"about", "with", "from", "that", "this", "have", "been", "were", "before", "after", "near", "into", "the", "and", "for", "why", "are", "not"}
        priority_words: list[str] = []
        for t in (target_act.get("lead_topics") or []):
            low = str(t).strip().lower()
            if low and low not in unmet_forbidden_words:
                priority_words.append(low)
        for blob in priority_blobs:
            for tok in _re.findall(r"[a-zA-Z]{3,}", blob):
                low = tok.lower()
                if low not in stop_w and low not in unmet_forbidden_words:
                    priority_words.append(low)
        for blob in text_blobs:
            for tok in _re.findall(r"[a-zA-Z]{4,}", blob):
                low = tok.lower()
                if low in unmet_forbidden_words:
                    continue
                if low not in stop_w:
                    sit_words_list.append(low)
        sit_words = list(dict.fromkeys(priority_words + sit_words_list)) or ["news", "rumors", "ledger", "cargo", "claim", "berth"]

        # Talk to a bound person right here (if they are NOT the target of a lead action we haven't tried via `act` yet,
        # so `act` can deliver all its bundled facts cleanly; otherwise talk to unlock referrals/guarded disclosures!)
        for bpid, brole in bound_person_ids.items():
            if bpid in here_ids and brole not in talked_roles:
                if loc == target_place and bpid == target_with and tried_counts.get(target_act["id"], 0) == 0:
                    continue
                talked_roles.add(brole)
                # Mix bound first names + sampled situation words so referrals & guarded topics unlock naturally
                sample_extra = rng.sample(sit_words, k=min(10, len(sit_words)))
                topic = " ".join(dict.fromkeys(sit_words[:6] + sample_extra))
                return Step(["talk", here_by_id[bpid], "--topic", topic])

        # 4. If we're already at `target_place`:
        if loc == target_place:
            if target_with and target_with not in here_ids:
                # Wait until `target_with` arrives at `target_place`
                wait_m = _minutes_until_person_at(conn, target_with, target_place, now)
                if wait_m is not None and wait_m > 0:
                    return Step(["wait", f"{min(wait_m, 720)}m", "--through"])
                # Target NPC may be dead or never visits -> drop this action and pick another
                tried_counts[target_act["id"]] = 99
                story_ctx["target_action_id"] = None
                return Step(["wait", "30m", "--through"])
            # We are at `target_place` and `target_with` is here (or None), yet `act` didn't list it:
            # First talk to `target_with` with bound names/words (unlocks guarded disclosures!),
            # then if a timed NPC action or pressure hasn't fired yet, wait a couple days before giving up!
            if target_with and target_with in here_by_id:
                key = f"talk_unlock:{target_act['id']}"
                t_cnt = tried_counts.get(key, 0)
                if t_cnt < 1:
                    tried_counts[key] = t_cnt + 1
                    sample_extra = rng.sample(sit_words, k=min(8, len(sit_words)))
                    topic = " ".join(dict.fromkeys(priority_words[:8] + sit_words[:6] + sample_extra))
                    return Step(["talk", here_by_id[target_with], "--topic", topic])
                # If the NPC held back after initial questioning, build rapport (trust) before asking again!
                trust_key = f"trust_unlock:{target_act['id']}"
                tr_cnt = tried_counts.get(trust_key, 0)
                if tr_cnt < 3:
                    tried_counts[trust_key] = tr_cnt + 1
                    acts = [{"act": "change_trust", "who": here_by_id[target_with], "delta": 10}]
                    return Step(["attempt", "--text", "build rapport", "--acts", json.dumps(acts)], followup="confirm")
                if t_cnt < 3:
                    tried_counts[key] = t_cnt + 1
                    sample_extra = rng.sample(sit_words, k=min(8, len(sit_words)))
                    topic = " ".join(dict.fromkeys(priority_words[:8] + sit_words[:6] + sample_extra))
                    return Step(["talk", here_by_id[target_with], "--topic", topic])
            wait_key = f"wait_unlock:{target_act['id']}"
            if tried_counts.get(wait_key, 0) < 1:
                # Check if any timed NPC action or pressure emits a trace at `target_place` after a delay
                st_row = conn.execute("SELECT value FROM state_meta WHERE key = 'start_time'").fetchone()
                elapsed_m = _minutes_between(str(st_row["value"]), now) if st_row else 0
                needed_wait: int | None = None
                for na in (tpl.get("actions") or []):
                    if na.get("npc") and _resolve_role_ref(na.get("at"), bindings) == target_place:
                        after_m = _parse_duration_minutes((na.get("npc") or {}).get("after"))
                        if after_m > elapsed_m:
                            needed_wait = after_m - elapsed_m + 30
                            break
                if needed_wait is not None:
                    tried_counts[wait_key] = 1
                    return Step(["wait", f"{needed_wait}m", "--through"])
                if rng.random() < 0.6:
                    tried_counts[wait_key] = 1
                    return Step(["wait", rng.choice(["2d", "4d"]), "--through"])
            # Try executing the action directly (or mark tried so we explore another branch)
            tried_counts[target_act["id"]] = tried_counts.get(target_act["id"], 0) + 1
            story_ctx["target_action_id"] = None
            return Step(["act", target_act["id"]], followup="confirm")

        # 5. Walk one hop along BFS shortest path toward `target_place` (waiting if next hop is closed!)
        nxt = _bfs_next_hop(conn, loc, target_place)
        if nxt is None:
            return None
        wait_open = _minutes_until_place_open(conn, nxt, now)
        if wait_open > 0:
            return Step(["wait", f"{wait_open}m", "--through"])
        return Step(["move", nxt])
    finally:
        conn.close()


# ---------- Independent Derived-Table Snapshot & Rebuild-Continue Verification (Feature 3) ----------

_DERIVED_TABLES = (
    "state_meta",
    "places",
    "routes",
    "accounts",
    "ledger_entries",
    "ledger_lines",
    "people",
    "met_people",
    "pointed_leads",
    "conversation_topics",
    "conversation_refusals",
    "schedules",
    "relationships",
    "ships",
    "ship_timetable",
    "facts",
    "knowledge_claims",
    "attributes",
    "obligations",
    "debts",
    "contracts",
    "hold_deposits",
    "jobs",
    "promises",
    "proposals",
    "situations",
    "traces",
    "due_events",
    "person_requests",
    "player_request_log",
    "resident_life_state",
    "resident_life_turns",
    "life_turn_shared",
    "person_player_answers",
    "place_notices",
    "player_items",
    "thread_flags",
    "thread_remarks",
    "thread_remark_seen",
)


def _snapshot_tables_direct(db_path: Path) -> dict[str, list[tuple[Any, ...]]]:
    """Read every derived table directly from SQLite (sorted) without engine helpers."""
    conn = sqlite3.connect(str(db_path))
    try:
        snap: dict[str, list[tuple[Any, ...]]] = {}
        for tbl in _DERIVED_TABLES:
            cols = [r[1] for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall()]
            if not cols:
                snap[tbl] = []
                continue
            order_by = ", ".join(cols)
            snap[tbl] = [tuple(r) for r in conn.execute(f"SELECT {order_by} FROM {tbl} ORDER BY {order_by}").fetchall()]
        return snap
    finally:
        conn.close()


def _compare_live_vs_rebuilt(live_db: Path, rebuilt_db: Path, *, sealed: bool) -> str | None:
    """Return a concise diff description if live_db and rebuilt_db diverged, else None."""
    s_live = _snapshot_tables_direct(live_db)
    s_reb = _snapshot_tables_direct(rebuilt_db)
    for tbl in _DERIVED_TABLES:
        if s_live.get(tbl) != s_reb.get(tbl):
            return f"derived table '{tbl}' diverged (live={len(s_live.get(tbl, []))} rows, rebuilt={len(s_reb.get(tbl, []))} rows)"
    # Also compare user-facing views (brief, ledger, recap)
    for view_cmd in (["brief"], ["ledger"], ["recap"]):
        rc1, out1 = run_cli_inproc(live_db, view_cmd)
        rc2, out2 = run_cli_inproc(rebuilt_db, view_cmd)
        if rc1 != rc2 or out1 != out2:
            return f"view `{view_cmd[0]}` diverged after backup+rebuild+continue (rc {rc1} vs {rc2})"
    return None


def _db_total_bytes(db_path: Path) -> int:
    total = 0
    for suf in ("", "-wal", "-shm"):
        p = Path(f"{db_path}{suf}")
        if p.exists():
            try:
                total += p.stat().st_size
            except OSError:
                pass
    return total


def _measure_growth_point(db_path: Path, *, sealed: bool) -> dict[str, Any]:
    """Measure current game days, event count, save size (bytes), and command latency (ms)."""
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        meta = {str(r["key"]): str(r["value"]) for r in conn.execute("SELECT key, value FROM state_meta").fetchall()}
        start_t = meta.get("start_time", "2260-08-14T06:50:00Z")
        cur_t = meta.get("current_time", start_t)
        game_days = round(_minutes_between(start_t, cur_t) / 1440.0, 2)
        event_count = int(conn.execute("SELECT COUNT(*) FROM events").fetchone()[0])
        deaths = int(conn.execute("SELECT COUNT(*) FROM events WHERE event_type = 'person_died'").fetchone()[0])
        switches = int(conn.execute("SELECT COUNT(*) FROM events WHERE event_type = 'player_switched'").fetchone()[0])
    finally:
        conn.close()

    probe_cmds = [["look"], ["status"], ["recap"], ["ledger"], ["scene"], ["history", "--limit", "50"]]
    t0 = time.perf_counter()
    for pc in probe_cmds:
        run_cli_inproc(db_path, pc)
    probe_ms = round(((time.perf_counter() - t0) * 1000.0) / len(probe_cmds), 2)

    chk_cmd = ["check"] if sealed else ["check", "--storyteller"]
    t_chk = time.perf_counter()
    run_cli_inproc(db_path, chk_cmd)
    check_ms = round((time.perf_counter() - t_chk) * 1000.0, 2)

    return {
        "game_days": game_days,
        "events": event_count,
        "db_bytes": _db_total_bytes(db_path),
        "probe_cmd_ms": probe_ms,
        "check_ms": check_ms,
        "deaths": deaths,
        "heir_switches": switches,
    }


def run_long_campaign(
    seed: int,
    *,
    target_days: int = 375,
    min_deaths: int = 3,
    recast: bool = False,
    sealed: bool = False,
    rebuild_checks: int = 2,
    ignore_codes: set[str] | None = None,
) -> dict[str, Any]:
    """Play a 1-year+ campaign with multiple deaths/heirs, growth sampling, and backup+rebuild+continue checks."""
    rng = random.Random(seed * 2000003 + (19 if recast else 0) + (37 if sealed else 0))
    scratch = get_soak_scratch(f"long{seed}")
    save = scratch / "game.db"
    ignored = set(ignore_codes or set())

    new_cmd = ["new", "--force", "--seed", str(seed), "--player", "Kash", "--clock", "test", "--content", str(CONTENT_DIR)]
    if recast:
        new_cmd.append("--recast")
    if sealed:
        new_cmd.append("--sealed")

    faults_by_bucket: dict[str, FaultRecord] = {}
    recorded_steps: list[Step] = []
    growth_points: list[dict[str, Any]] = []
    next_sample_day = 60.0
    deaths_triggered = 0
    rebuild_checks_done = 0
    rebuild_clone: Path | None = None
    rebuild_mirror_left = 0
    story_ctx: dict[str, Any] = {"let_default": False, "default_wait_after": 5}

    try:
        rc0, out0 = run_cli_inproc(save, new_cmd)
        if rc0 != 0:
            return {"seed": seed, "error": f"new failed: {out0}", "growth": [], "faults": [], "endings": []}

        growth_points.append(_measure_growth_point(save, sealed=sealed))

        for step_idx in range(1, 260):
            state = _inspect_state_for_picker(save)
            conn = sqlite3.connect(str(save))
            try:
                st_t = conn.execute("SELECT value FROM state_meta WHERE key='start_time'").fetchone()[0]
                cur_t = conn.execute("SELECT value FROM state_meta WHERE key='current_time'").fetchone()[0]
                cur_days = _minutes_between(str(st_t), str(cur_t)) / 1440.0
            finally:
                conn.close()

            if cur_days >= target_days and deaths_triggered >= min_deaths and rebuild_mirror_left == 0:
                break

            # Periodically sample command latency & save size growth
            if cur_days >= next_sample_day and rebuild_mirror_left == 0:
                growth_points.append(_measure_growth_point(save, sealed=sealed))
                next_sample_day += 60.0

            # Trigger mid-run backup + rebuild + continue check at random points (when live check is clean)
            if (
                rebuild_clone is None
                and rebuild_checks_done < rebuild_checks
                and step_idx in (25, 85, 145)
                and not _check_all(save, sealed=sealed)
            ):
                cand_clone = scratch / f"reb-{rebuild_checks_done}.db"
                rc_b, out_b = run_cli_inproc(save, ["backup", str(cand_clone)])
                rc_r, out_r = run_cli_inproc(cand_clone, ["rebuild"]) if rc_b == 0 else (1, out_b)
                if rc_b == 0 and rc_r == 0:
                    rebuild_clone = cand_clone
                    rebuild_mirror_left = 5
                    rebuild_checks_done += 1
                else:
                    bk = "INV_BACKUP_OR_REBUILD_FAILED"
                    if bk not in faults_by_bucket:
                        faults_by_bucket[bk] = FaultRecord(
                            code=bk,
                            bucket=bk,
                            detail=f"backup rc={rc_b} rebuild rc={rc_r}: {out_r.get('reason')}",
                            seed=seed,
                            recast=recast,
                            sealed=sealed,
                            step_index=step_idx,
                            new_cmd=list(new_cmd),
                            steps=list(recorded_steps),
                        )

            # Choose step: mix story-following early, multiple deaths/heirs across the year, and long voyage/time waits!
            step: Step | None = None
            aboard = state["player"]["ship_id"] is not None
            # Schedule deaths spaced across the year (with an heir named beforehand on at least 2 of them)
            death_milestones = [45.0, 150.0, 260.0]
            want_death_now = (
                not aboard
                and deaths_triggered < min_deaths
                and deaths_triggered < len(death_milestones)
                and cur_days >= death_milestones[deaths_triggered]
            )
            if want_death_now:
                if not state["player"].get("heir_id") and deaths_triggered < 2 and (state["met"] or _people_here_via_cli(save)):
                    here_p = _people_here_via_cli(save)
                    pool = [str(p.get("id") or p.get("ref")) for p in here_p if p.get("id") != state["pid"]] + state["met"]
                    if pool:
                        step = Step(["heir", "name", rng.choice(pool)], followup="confirm")
                if step is None:
                    step = Step(["attempt", "--text", "year hazard", "--acts", json.dumps([{"act": "die", "hazard": "vacuum"}])], followup="confirm")
                    deaths_triggered += 1
            elif step_idx <= 35 and rng.random() < 0.7:
                step = _pick_story_step(save, rng, state, step_idx, story_ctx)
            elif not aboard and rng.random() < (0.65 if step_idx > 100 and cur_days < target_days else 0.38):
                # Advance meaningful campaign time (including 10-day probate & 30d-65d stretches)
                step = Step(["wait", rng.choice(["5d", "14d", "30d", "45d"]), "--through"])

            if step is None:
                step = choose_random_step(save, rng, state, step_idx)

            exec_cmds, results, raw_outputs = execute_step(save, step)
            recorded_steps.append(step)

            # Mirror exact same commands on rebuilt clone if active!
            if rebuild_clone is not None:
                for mcmd in exec_cmds:
                    run_cli_inproc(rebuild_clone, mcmd)
                rebuild_mirror_left -= 1
                if rebuild_mirror_left <= 0:
                    diff_msg = _compare_live_vs_rebuilt(save, rebuild_clone, sealed=sealed)
                    if diff_msg is not None:
                        bk = "INV_REBUILD_DIVERGENCE"
                        if bk not in faults_by_bucket:
                            faults_by_bucket[bk] = FaultRecord(
                                code=bk,
                                bucket=bk,
                                detail=diff_msg,
                                seed=seed,
                                recast=recast,
                                sealed=sealed,
                                step_index=step_idx,
                                new_cmd=list(new_cmd),
                                steps=list(recorded_steps),
                            )
                    rebuild_clone = None

            # Check invariants & crashes
            vs = list(check_db_invariants(save))
            for r_rc, r_out in results:
                if r_rc == 1:
                    verb = step.cmd[0] if step.cmd else "?"
                    r_msg = str(r_out.get("reason") or "")[:60]
                    vs.append(
                        Violation("CRASH_EXIT_1", f"cmd={step.cmd} rc=1 reason={r_out.get('reason')}", bucket=f"CRASH_EXIT_1:{verb}:{r_msg}")
                    )
            if step_idx % 5 == 0:
                vs.extend(_check_all(save, sealed=sealed))

            for v in vs:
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
                    step_index=step_idx,
                    new_cmd=list(new_cmd),
                    steps=list(recorded_steps),
                )

        # Final growth sample & full check
        growth_points.append(_measure_growth_point(save, sealed=sealed))
        for v in _check_all(save, sealed=sealed):
            bk = v.bucket_key()
            if v.code not in ignored and bk not in faults_by_bucket:
                faults_by_bucket[bk] = FaultRecord(
                    code=v.code,
                    bucket=bk,
                    detail=v.detail,
                    seed=seed,
                    recast=recast,
                    sealed=sealed,
                    step_index=len(recorded_steps),
                    new_cmd=list(new_cmd),
                    steps=list(recorded_steps),
                )

        return {
            "seed": seed,
            "recast": recast,
            "sealed": sealed,
            "steps": len(recorded_steps),
            "rebuild_checks_done": rebuild_checks_done,
            "growth": growth_points,
            "endings": read_resolved_endings(save),
            "faults": list(faults_by_bucket.values()),
        }
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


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
    story_mode: bool = False,
    rebuild_checks: int = 1,
    keep_going: bool = True,
    ignore_codes: set[str] | None = None,
    do_shrink: bool = True,
) -> dict[str, Any]:
    """Play one deterministic random seed, checking invariants after EVERY step + mid-run backup/rebuild/continue."""
    rng = random.Random(seed * 1000003 + (17 if recast else 0) + (31 if sealed else 0) + (47 if story_mode else 0))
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
    story_ctx: dict[str, Any] = {
        "let_default": story_mode and (rng.random() < 0.25),
        "default_wait_after": rng.randint(2, 6),
    }
    split_step = rng.randint(max(5, steps // 4), max(8, (steps * 2) // 3)) if rebuild_checks > 0 and steps >= 12 else -1
    rebuild_clone: Path | None = None
    rebuild_mirror_left = 0
    rebuild_checks_done = 0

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
            return {"seed": seed, "recast": recast, "sealed": sealed, "story_mode": story_mode, "steps": 0, "faults": [rec], "endings": []}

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
            return {"seed": seed, "recast": recast, "sealed": sealed, "story_mode": story_mode, "steps": 0, "faults": list(faults_by_bucket.values()), "endings": read_resolved_endings(save)}

        for i in range(1, steps + 1):
            steps_run = i
            state = _inspect_state_for_picker(save)

            # Feature (3): Mid-run backup, rebuild, and parallel continuation against uninterrupted run!
            if (
                rebuild_clone is None
                and rebuild_checks_done < rebuild_checks
                and i == split_step
                and not _check_all(save, sealed=sealed)
            ):
                cand_clone = scratch / f"reb-{rebuild_checks_done}.db"
                rc_b, out_b = run_cli_inproc(save, ["backup", str(cand_clone)])
                rc_r, out_r = run_cli_inproc(cand_clone, ["rebuild"]) if rc_b == 0 else (1, out_b)
                if rc_b == 0 and rc_r == 0:
                    rebuild_clone = cand_clone
                    rebuild_mirror_left = min(4, max(2, steps - i))
                    rebuild_checks_done += 1
                else:
                    bk = "INV_BACKUP_OR_REBUILD_FAILED"
                    if bk not in faults_by_bucket:
                        faults_by_bucket[bk] = FaultRecord(
                            code=bk,
                            bucket=bk,
                            detail=f"backup rc={rc_b} rebuild rc={rc_r}: {out_r.get('reason')}",
                            seed=seed,
                            recast=recast,
                            sealed=sealed,
                            step_index=i,
                            new_cmd=list(new_cmd),
                            steps=list(recorded_steps),
                        )

            step: Step | None = None
            if story_mode and rng.random() < 0.94:
                step = _pick_story_step(save, rng, state, i, story_ctx)
            if step is None:
                step = choose_random_step(save, rng, state, i)
            exec_cmds, results, raw_outputs = execute_step(save, step)
            recorded_steps.append(step)

            # Check for crash (exit 1) on ANY command
            step_violations: list[Violation] = []
            for c_argv, (r_rc, r_out), r_raw in zip(exec_cmds, results, raw_outputs):
                if r_rc == 1:
                    verb = c_argv[0] if c_argv else "?"
                    r_msg = str(r_out.get("reason") or "")[:60]
                    step_violations.append(
                        Violation(
                            "CRASH_EXIT_1",
                            f"cmd={c_argv} rc=1 reason={r_out.get('reason')}",
                            bucket=f"CRASH_EXIT_1:{verb}:{r_msg}",
                        )
                    )
                if sealed:
                    step_violations.extend(check_sealed_output_leaks(save, c_argv, r_raw))
            # Only run view sweep (which includes mutating `look`) outside an active rebuild-mirror window
            if sealed and rebuild_clone is None and i % 4 == 0:
                step_violations.extend(audit_sealed_narrator_views(save, rng))

            # Mirror exact same commands on rebuilt clone and compare derived tables + views!
            if rebuild_clone is not None:
                for mcmd in exec_cmds:
                    run_cli_inproc(rebuild_clone, mcmd)
                rebuild_mirror_left -= 1
                if rebuild_mirror_left <= 0:
                    diff_msg = _compare_live_vs_rebuilt(save, rebuild_clone, sealed=sealed)
                    if diff_msg is not None:
                        step_violations.append(Violation("INV_REBUILD_DIVERGENCE", diff_msg))
                    rebuild_clone = None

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
            "story_mode": story_mode,
            "steps": steps_run,
            "faults": list(faults_by_bucket.values()),
            "endings": read_resolved_endings(save),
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
            exec_cmds, results, raw_outputs = execute_step(save, st)
            all_cmds.extend(exec_cmds)
            if target_code == "CRASH_EXIT_1":
                for r_rc, r_out in results:
                    if r_rc == 1:
                        verb = st.cmd[0] if st.cmd else "?"
                        r_msg = str(r_out.get("reason") or "")[:60]
                        if f"CRASH_EXIT_1:{verb}:{r_msg}" == target_bucket:
                            return True, all_cmds
            if target_code == "INV_SEALED_SECRET_LEAK":
                for c_argv, r_raw in zip(exec_cmds, raw_outputs):
                    if target_bucket in {v.bucket_key() for v in check_sealed_output_leaks(save, c_argv, r_raw)}:
                        return True, all_cmds
            # Fast SQLite-only check after each step so we stop as soon as the violation appears
            if not need_engine_check and target_code not in ("CRASH_EXIT_1", "INV_SEALED_SECRET_LEAK"):
                if target_bucket in {v.bucket_key() for v in check_db_invariants(save)}:
                    return True, all_cmds
        if target_code == "INV_SEALED_SECRET_LEAK":
            for vc in (["scene"], ["recap"], ["status"], ["look"], ["people"], ["ledger"], ["history"], ["brief"], ["contract", "show"], ["job", "list"]):
                for jm in (True, False):
                    _rc, _out, raw = run_cli_inproc_raw(save, vc, json_mode=jm)
                    if target_bucket in {v.bucket_key() for v in check_sealed_output_leaks(save, vc + ([] if jm else ["--text"]), raw)}:
                        all_cmds.append(vc + ([] if jm else ["--text"]))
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


def _worker_run(args_tuple: tuple[int, int, bool, bool, bool, int, bool, list[str], bool]) -> dict[str, Any]:
    seed, steps, recast, sealed, story_mode, rebuild_checks, keep_going, ignore_list, do_shrink = args_tuple
    return run_single_seed(
        seed,
        steps=steps,
        recast=recast,
        sealed=sealed,
        story_mode=story_mode,
        rebuild_checks=rebuild_checks,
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
    story_rate: float = 0.45,
    rebuild_checks: int = 1,
    keep_going: bool = True,
    ignore_codes: set[str] | None = None,
    do_shrink: bool = True,
) -> dict[str, Any]:
    """Run multiple seeds in parallel, deduplicate by fault bucket, track ending coverage, and shrink once per bucket."""
    t0 = time.monotonic()
    ignore_list = sorted(ignore_codes or set())
    jobs: list[tuple[int, int, bool, bool, bool, int, bool, list[str], bool]] = []
    for s in seeds:
        r = random.Random(s * 7919 + 13)
        recast = r.random() < recast_rate
        sealed = r.random() < sealed_rate
        story_mode = r.random() < story_rate
        # Always skip per-seed shrink here; we shrink only the shortest candidate per bucket below!
        jobs.append((s, steps, recast, sealed, story_mode, rebuild_checks, keep_going, ignore_list, False))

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

    authored = list_authored_endings(CONTENT_DIR)
    ending_stats: dict[tuple[str, str], dict[str, Any]] = {
        (e["situation"], e["outcome"]): {
            "situation": e["situation"],
            "outcome": e["outcome"],
            "kind": e["kind"],
            "hits": 0,
            "default_hits": 0,
            "recast_hits": 0,
            "sample_seed": None,
        }
        for e in authored
    }

    for r in results:
        total_steps += int(r["steps"])
        for sid, outcome in r.get("endings") or []:
            key = (sid, outcome)
            st = ending_stats.setdefault(
                key,
                {"situation": sid, "outcome": outcome, "kind": "unknown", "hits": 0, "default_hits": 0, "recast_hits": 0, "sample_seed": None},
            )
            st["hits"] += 1
            if r.get("recast"):
                st["recast_hits"] += 1
            else:
                st["default_hits"] += 1
            if st["sample_seed"] is None:
                st["sample_seed"] = r["seed"]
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

    reached = [st for st in ending_stats.values() if st["hits"] > 0]
    unreached = [st for st in ending_stats.values() if st["hits"] == 0]
    elapsed = round(time.monotonic() - t0, 2)
    return {
        "seeds_run": len(seeds),
        "total_steps": total_steps,
        "elapsed_seconds": elapsed,
        "counts_by_bucket": counts_by_bucket,
        "ending_coverage": {
            "total_authored": len(authored),
            "reached_count": len([st for st in reached if st["kind"] != "unknown"]),
            "reached": sorted(reached, key=lambda x: (x["situation"], x["outcome"])),
            "unreached": sorted(unreached, key=lambda x: (x["situation"], x["outcome"])),
        },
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
    parser.add_argument("--story-rate", type=float, default=0.45, help="Fraction of seeds following situations to endings.")
    parser.add_argument("--rebuild-checks", type=int, default=1, help="Mid-run backup+rebuild+continue comparisons per seed.")
    parser.add_argument("--long-seeds", type=str, default=None, help="Comma-separated seeds for 1-year+ growth campaigns.")
    parser.add_argument("--long-days", type=int, default=375, help="Target game days for --long-seeds campaigns.")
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

    if args.long_seeds:
        lseeds = [int(x.strip()) for x in args.long_seeds.split(",") if x.strip()]
        ignore_codes = {x.strip() for x in args.ignore.split(",") if x.strip()}
        long_results = []
        for idx, ls in enumerate(lseeds):
            long_results.append(
                run_long_campaign(
                    ls,
                    target_days=args.long_days,
                    recast=(idx % 2 == 1),
                    sealed=False,
                    rebuild_checks=max(1, args.rebuild_checks),
                    ignore_codes=ignore_codes,
                )
            )
        any_faults = False
        for lr in long_results:
            pts = lr.get("growth") or []
            print(
                f"\nLong campaign seed={lr['seed']} recast={lr['recast']} steps={lr['steps']} "
                f"rebuild_checks={lr['rebuild_checks_done']} faults={len(lr['faults'])}"
            )
            print("  Day     Events   DB_KB   Cmd_ms  Check_ms  Deaths  Switches")
            for pt in pts:
                print(
                    f"  {pt['game_days']:6.1f}  {pt['events']:6d}  {pt['db_bytes']/1024:6.1f}  "
                    f"{pt['probe_cmd_ms']:6.2f}  {pt['check_ms']:8.2f}  {pt['deaths']:6d}  {pt['heir_switches']:8d}"
                )
            for f in lr["faults"]:
                any_faults = True
                print(f"  FAULT [{f.bucket}] step={f.step_index}: {f.detail}")
        if args.json_out:
            out_p = Path(args.json_out)
            out_p.parent.mkdir(parents=True, exist_ok=True)
            serial = []
            for lr in long_results:
                d = dict(lr)
                d["faults"] = [{"code": f.code, "bucket": f.bucket, "detail": f.detail, "step": f.step_index} for f in lr["faults"]]
                serial.append(d)
            out_p.write_text(json.dumps(serial, indent=2), encoding="utf-8")
        return 1 if any_faults else 0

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
        story_rate=args.story_rate,
        rebuild_checks=args.rebuild_checks,
        keep_going=not args.stop_on_first,
        ignore_codes=ignore_codes,
        do_shrink=not args.no_shrink,
    )

    if args.json_out:
        out_p = Path(args.json_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    ec = summary.get("ending_coverage") or {}
    print(
        f"Soak finished: seeds={summary['seeds_run']} steps={summary['total_steps']} "
        f"elapsed={summary['elapsed_seconds']}s distinct_faults={len(summary['distinct_faults'])} "
        f"endings={ec.get('reached_count', 0)}/{ec.get('total_authored', 0)}"
    )
    if ec:
        print("\nEnding coverage:")
        for st in ec.get("reached") or []:
            print(
                f"  REACHED  {st['situation']}::{st['outcome']} ({st['kind']}) "
                f"hits={st['hits']} (default={st['default_hits']}, recast={st['recast_hits']}, sample_seed={st['sample_seed']})"
            )
        unreached = ec.get("unreached") or []
        if unreached:
            print("Unreached endings:")
            for st in unreached:
                print(f"  UNREACHED {st['situation']}::{st['outcome']} ({st['kind']})")
        else:
            print("Unreached endings: none (100% of authored endings reached!)")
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
