"""Salvage trade engine (Nineteenth additions): Ceres water market, yard stripping, crew runs, and three distinct wrecks.

All state is event-sourced and rebuilt purely from the append-only `events` table.
Sealed rule: what killed a wreck, hidden hazards, and hidden compartment contents
stay strictly inside the engine until the player inspects, reads the filing, or works
the compartment.
"""

from __future__ import annotations

from functools import lru_cache
import hashlib
import json
import sqlite3
from typing import Any

from methuselah.clock import add_duration, parse_sim_time
from methuselah.courses import has_valid_certificate
from methuselah.events import EventLog, canonical_json
from methuselah.gateways import (
    assert_on_station_for_action,
    change_trust,
    dispatch_open_things,
    pay_or_charge,
    require_acting_person,
    resolve_acting_official,
    sanitize_official_prose,
)
from methuselah.ledger import account_balance
from methuselah.operations import RefusalError
from methuselah.queue import PRIORITY_OBLIGATION, schedule_due_event
from methuselah.skills import (
    RANK_ORDER,
    assert_body_available_for_activity,
    effective_skill_rank,
    record_skill_practice,
)
from methuselah.world import get_meta, is_place_open, people_at_place

SALVAGE_CAPTAIN_ID = "sanaa-haddad"
SALVAGE_SHIP_ID = "second-thought"
SALVAGE_YARD_PLACE_ID = "repair-yard"
SALVAGE_BERTH_PLACE_ID = "berths-north"
SALVAGE_EXCHANGE_PLACE_ID = "claims-exchange"
SALVAGE_SUPERVISOR_ID = "petra-solis"

SPARE_HAND_SHARE_PCT = 20
SPARE_HAND_STIPEND = 60
NAMED_SHARE_PCT = 40
TICKET_HOLDER_SHARE_PCT = 55

SALVAGE_PUBLIC_EVENT_TYPES = frozenset({
    "salvage_lot_stripped",
    "salvage_filing_inspected",
    "salvage_ticket_bought",
    "salvage_run_launched",
    "salvage_compartment_inspected",
    "salvage_compartment_worked",
    "salvage_find_resolved",
    "salvage_run_completed",
})


# ---------- Bundle loading & caching ----------


@lru_cache(maxsize=8)
def _parse_salvage_bundle(raw: str) -> dict[str, Any]:
    if not raw:
        return {"water_market": {}, "yard_lots": {}, "wrecks": {}}
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return {"water_market": {}, "yard_lots": {}, "wrecks": {}}
    if not isinstance(data, dict):
        return {"water_market": {}, "yard_lots": {}, "wrecks": {}}
    wrecks_raw = data.get("wrecks") or []
    if isinstance(wrecks_raw, list):
        wrecks_map = {str(w["id"]): w for w in wrecks_raw if isinstance(w, dict) and w.get("id")}
    elif isinstance(wrecks_raw, dict):
        wrecks_map = {str(k): v for k, v in wrecks_raw.items() if isinstance(v, dict)}
    else:
        wrecks_map = {}
    return {
        "water_market": data.get("water_market") if isinstance(data.get("water_market"), dict) else {},
        "yard_lots": data.get("yard_lots") if isinstance(data.get("yard_lots"), dict) else {},
        "wrecks": wrecks_map,
    }


def salvage_bundle(conn: sqlite3.Connection) -> dict[str, Any]:
    raw = get_meta(conn, "salvage_bundle_json")
    if raw is None:
        cb_raw = get_meta(conn, "content_bundle_json", "{}") or "{}"
        try:
            cb = json.loads(cb_raw)
        except (ValueError, TypeError):
            cb = {}
        raw = canonical_json(cb.get("salvage") or {})
    return _parse_salvage_bundle(raw)


def _yard_lots_list(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    yl = salvage_bundle(conn).get("yard_lots") or {}
    return [lot for lot in (yl.get("lots") or []) if isinstance(lot, dict) and lot.get("id")]


def _wrecks_map(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    return dict(salvage_bundle(conn).get("wrecks") or {})


# ---------- Event registration & replay handlers ----------


def register_salvage_handlers(event_log: EventLog) -> None:
    """Register all salvage event projectors on EventLog."""
    event_log.register("salvage_lot_stripped", _apply_salvage_lot_stripped)
    event_log.register("salvage_filing_inspected", _apply_salvage_filing_inspected)
    event_log.register("salvage_ticket_bought", _apply_salvage_ticket_bought)
    event_log.register("salvage_run_launched", _apply_salvage_run_launched)
    event_log.register("salvage_compartment_inspected", _apply_salvage_compartment_inspected)
    event_log.register("salvage_compartment_worked", _apply_salvage_compartment_worked)
    event_log.register("salvage_find_resolved", _apply_salvage_find_resolved)
    event_log.register("salvage_run_completed", _apply_salvage_run_completed)
    event_log.register("salvage_ticket_closed", _apply_salvage_ticket_closed)


def _apply_salvage_lot_stripped(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        """
        INSERT OR REPLACE INTO salvage_yard_log (
            id, player_id, lot_id, mode, pay, completed_at, event_seq
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            str(p["strip_id"]),
            str(p["player_id"]),
            str(p["lot_id"]),
            str(p["mode"]),
            int(p.get("pay", 0)),
            event["sim_time"],
            event["seq"],
        ),
    )


def _apply_salvage_filing_inspected(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    pid = str(p["player_id"])
    wid = str(p["wreck_id"])
    existing = conn.execute(
        "SELECT status FROM salvage_tickets WHERE player_id = ? AND wreck_id = ?",
        (pid, wid),
    ).fetchone()
    if existing is not None:
        return
    conn.execute(
        """
        INSERT INTO salvage_tickets (
            id, player_id, wreck_id, docket, price_paid, blind_bid, status, bought_at, used_at, event_seq
        ) VALUES (?, ?, ?, ?, 0, 0, 'inspected', ?, NULL, ?)
        """,
        (
            f"tkt:{pid}:{wid}",
            pid,
            wid,
            str(p.get("docket") or ""),
            event["sim_time"],
            event["seq"],
        ),
    )


def _apply_salvage_ticket_bought(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    pid = str(p["player_id"])
    wid = str(p["wreck_id"])
    conn.execute(
        """
        INSERT OR REPLACE INTO salvage_tickets (
            id, player_id, wreck_id, docket, price_paid, blind_bid, status, bought_at, used_at, event_seq
        ) VALUES (?, ?, ?, ?, ?, ?, 'owned', ?, NULL, ?)
        """,
        (
            str(p.get("ticket_id") or f"tkt:{pid}:{wid}"),
            pid,
            wid,
            str(p.get("docket") or ""),
            int(p.get("price_paid", 0)),
            1 if p.get("blind_bid") else 0,
            event["sim_time"],
            event["seq"],
        ),
    )


def _apply_salvage_run_launched(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    pid = str(p["player_id"])
    wid = str(p["wreck_id"])
    conn.execute(
        """
        INSERT OR REPLACE INTO salvage_runs (
            id, player_id, wreck_id, captain_id, role, share_pct, status,
            started_at, ended_at, inspected_json, worked_json, warnings_json,
            findings_json, haul_value, water_tonnes, damage_scrip, suit_damaged,
            summary, updated_event_seq
        ) VALUES (?, ?, ?, ?, ?, ?, 'active', ?, NULL, '[]', '{}', '{}', '{}', 0, 0, 0, 0, '', ?)
        """,
        (
            str(p["run_id"]),
            pid,
            wid,
            str(p.get("captain_id") or SALVAGE_CAPTAIN_ID),
            str(p.get("role") or "spare_hand"),
            int(p.get("share_pct", SPARE_HAND_SHARE_PCT)),
            event["sim_time"],
            event["seq"],
        ),
    )
    conn.execute(
        "UPDATE salvage_tickets SET status = 'used', used_at = ? WHERE player_id = ? AND wreck_id = ? AND status = 'owned'",
        (event["sim_time"], pid, wid),
    )


def _apply_salvage_compartment_inspected(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    row = conn.execute(
        "SELECT inspected_json, warnings_json FROM salvage_runs WHERE id = ?",
        (str(p["run_id"]),),
    ).fetchone()
    if row is None:
        return
    insp = list(json.loads(row["inspected_json"] or "[]"))
    comp_id = str(p["compartment_id"])
    if comp_id not in insp:
        insp.append(comp_id)
    warns = dict(json.loads(row["warnings_json"] or "{}"))
    if p.get("hazard_tell"):
        warns[comp_id] = str(p["hazard_tell"])
    conn.execute(
        """
        UPDATE salvage_runs
        SET inspected_json = ?, warnings_json = ?, updated_event_seq = ?
        WHERE id = ?
        """,
        (canonical_json(insp), canonical_json(warns), event["seq"], str(p["run_id"])),
    )


def _apply_salvage_compartment_worked(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    row = conn.execute(
        """
        SELECT inspected_json, worked_json, warnings_json, findings_json,
               haul_value, water_tonnes, damage_scrip, suit_damaged
        FROM salvage_runs WHERE id = ?
        """,
        (str(p["run_id"]),),
    ).fetchone()
    if row is None:
        return
    insp = list(json.loads(row["inspected_json"] or "[]"))
    worked = dict(json.loads(row["worked_json"] or "{}"))
    warns = dict(json.loads(row["warnings_json"] or "{}"))
    findings = dict(json.loads(row["findings_json"] or "{}"))
    comp_id = str(p["compartment_id"])
    if comp_id not in insp:
        insp.append(comp_id)
    worked[comp_id] = {
        "mode": str(p.get("mode") or "careful"),
        "value": int(p.get("value_gained", 0)),
        "water_tonnes": int(p.get("water_tonnes", 0)),
        "hazard_triggered": bool(p.get("hazard_triggered", False)),
    }
    if p.get("hazard_tell"):
        warns[comp_id] = str(p["hazard_tell"])
    if p.get("discovered_find_id"):
        fid = str(p["discovered_find_id"])
        findings[fid] = {"status": "pending", "compartment_id": comp_id}
    new_haul = int(row["haul_value"]) + int(p.get("value_gained", 0))
    new_water = int(row["water_tonnes"]) + int(p.get("water_tonnes", 0))
    new_dmg = int(row["damage_scrip"]) + int(p.get("damage_scrip", 0))
    new_suit_dmg = 1 if (int(row["suit_damaged"]) or p.get("hazard_triggered")) else 0
    conn.execute(
        """
        UPDATE salvage_runs
        SET inspected_json = ?, worked_json = ?, warnings_json = ?, findings_json = ?,
            haul_value = ?, water_tonnes = ?, damage_scrip = ?, suit_damaged = ?,
            updated_event_seq = ?
        WHERE id = ?
        """,
        (
            canonical_json(insp),
            canonical_json(worked),
            canonical_json(warns),
            canonical_json(findings),
            new_haul,
            new_water,
            new_dmg,
            new_suit_dmg,
            event["seq"],
            str(p["run_id"]),
        ),
    )


def _apply_salvage_find_resolved(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    run_id = str(p["run_id"])
    fid = str(p["find_id"])
    cid = str(p["choice_id"])
    conn.execute(
        """
        INSERT OR REPLACE INTO salvage_findings (
            id, player_id, wreck_id, find_id, choice_id, choice_kind,
            payout_scrip, record_note, resolved_at, event_seq
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            f"sfind:{p['player_id']}:{p['wreck_id']}:{fid}",
            str(p["player_id"]),
            str(p["wreck_id"]),
            fid,
            cid,
            str(p.get("choice_kind") or ""),
            int(p.get("payout_scrip", 0)),
            str(p.get("record_note") or ""),
            event["sim_time"],
            event["seq"],
        ),
    )
    row = conn.execute("SELECT findings_json FROM salvage_runs WHERE id = ?", (run_id,)).fetchone()
    if row is not None:
        findings = dict(json.loads(row["findings_json"] or "{}"))
        entry = dict(findings.get(fid) or {})
        entry["status"] = "resolved"
        entry["choice_id"] = cid
        entry["choice_kind"] = str(p.get("choice_kind") or "")
        entry["payout_scrip"] = int(p.get("payout_scrip", 0))
        findings[fid] = entry
        conn.execute(
            "UPDATE salvage_runs SET findings_json = ?, updated_event_seq = ? WHERE id = ?",
            (canonical_json(findings), event["seq"], run_id),
        )


def _apply_salvage_run_completed(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        """
        UPDATE salvage_runs
        SET status = ?, ended_at = ?, summary = ?, updated_event_seq = ?
        WHERE id = ?
        """,
        (
            str(p.get("status") or "completed"),
            event["sim_time"],
            str(p.get("summary") or ""),
            event["seq"],
            str(p["run_id"]),
        ),
    )


def _apply_salvage_ticket_closed(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        "UPDATE salvage_tickets SET status = ?, used_at = ?, event_seq = ? WHERE id = ?",
        (str(p.get("status") or "expired"), event["sim_time"], event["seq"], str(p["ticket_id"])),
    )


# ---------- Open-Thing Lifecycle Handlers (registered in gateways.py) ----------


def on_person_dies_salvage(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    sim_time: str,
    reason: str = "person_died",
) -> int:
    """Close/abort any active salvage run when the player or captain dies or goes missing."""
    rows = conn.execute(
        """
        SELECT id, player_id, captain_id, wreck_id
        FROM salvage_runs
        WHERE status = 'active' AND (player_id = ? OR captain_id = ?)
        ORDER BY updated_event_seq ASC
        """,
        (person_id, person_id),
    ).fetchall()
    wrecks = _wrecks_map(conn)
    closed = 0
    for r in rows:
        run_id = str(r["id"])
        run_player = str(r["player_id"])
        run_captain = str(r["captain_id"] or "")
        wreck_id = str(r["wreck_id"])
        wreck_name = str((wrecks.get(wreck_id) or {}).get("name") or wreck_id)
        if run_player == person_id:
            summary = f"Salvage run on {wreck_name} aborted ({reason})."
        else:
            summary = f"Salvage run on {wreck_name} aborted after captain became unavailable ({reason}); Second Thought returned on emergency recall."
        event_log.append(
            sim_time=sim_time,
            event_type="salvage_run_completed",
            actor_id="system",
            location_id=SALVAGE_BERTH_PLACE_ID,
            visibility="public",
            payload={
                "run_id": run_id,
                "player_id": run_player,
                "wreck_id": wreck_id,
                "wreck_name": wreck_name,
                "status": "aborted",
                "gross_haul": 0,
                "player_haul_pay": 0,
                "sanaa_share": 0,
                "damage_paid": 0,
                "reason": reason,
                "summary": summary,
            },
        )
        # If the captain died while the player is still alive, bring the living player back to Ceres and resume station ticks.
        if run_captain == person_id and run_player != person_id:
            prow = conn.execute("SELECT status, location_id FROM people WHERE id = ?", (run_player,)).fetchone()
            if prow is not None and prow["status"] == "alive":
                if str(prow["location_id"]) != SALVAGE_BERTH_PLACE_ID:
                    event_log.append(
                        sim_time=sim_time,
                        event_type="person_moved",
                        actor_id=run_player,
                        location_id=SALVAGE_BERTH_PLACE_ID,
                        visibility="public",
                        payload={
                            "person_id": run_player,
                            "from_place_id": str(prow["location_id"]),
                            "to_place_id": SALVAGE_BERTH_PLACE_ID,
                            "minutes": 0,
                        },
                    )
                dispatch_open_things(
                    conn,
                    event_log,
                    transition="return",
                    person_id=run_player,
                    sim_time=sim_time,
                    reason="salvage_aborted_captain_died",
                    context={"ship_id": SALVAGE_SHIP_ID, "is_player": True},
                    names=("lodging_and_living",),
                )
        closed += 1
    return closed


def on_person_departs_salvage(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    sim_time: str,
    reason: str = "boarded_ship",
    ship_id: str | None = None,
) -> int:
    """Abort any active salvage run if a participant departs Ceres on another ship."""
    if ship_id == SALVAGE_SHIP_ID and reason == "salvage_launch":
        return 0
    return on_person_dies_salvage(conn, event_log, person_id=person_id, sim_time=sim_time, reason=reason)


def on_person_becomes_player_salvage(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    new_player_id: str,
    previous_player_id: str | None = None,
    sim_time: str,
) -> int:
    """Ensure no active salvage run carries over from a predecessor onto a new player."""
    closed = 0
    if previous_player_id:
        closed += on_person_dies_salvage(
            conn, event_log, person_id=previous_player_id, sim_time=sim_time, reason="player_switched"
        )
    return closed


def on_person_dies_salvage_tickets(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    sim_time: str,
    reason: str = "person_died",
) -> int:
    """Close any open salvage tickets held by a deceased/missing player."""
    rows = conn.execute(
        "SELECT id FROM salvage_tickets WHERE player_id = ? AND status IN ('owned', 'inspected') ORDER BY event_seq ASC",
        (person_id,),
    ).fetchall()
    for r in rows:
        event_log.append(
            sim_time=sim_time,
            event_type="salvage_ticket_closed",
            actor_id="system",
            visibility="system",
            payload={"ticket_id": str(r["id"]), "status": "expired", "reason": reason},
        )
    return len(rows)


def on_person_dies_salvage_grants(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    sim_time: str,
    reason: str = "person_died",
) -> int:
    """Record any pending delayed salvage insurer grant as an open estate receivable obligation.

    Ensures unpaid estate creditors wait for the maturing 72h grant (instead of defaulting early)
    and that the grant routes cleanly through the deceased's estate when the timer fires.
    """
    from methuselah.obligations import create_obligation

    rows = conn.execute(
        """
        SELECT id, due_time, payload_json FROM due_events
        WHERE status = 'pending' AND kind = 'salvage_post_return_grant'
        ORDER BY due_time ASC, id ASC
        """
    ).fetchall()
    created = 0
    for r in rows:
        try:
            gp = json.loads(r["payload_json"] or "{}")
        except (ValueError, TypeError):
            continue
        if str(gp.get("player_id") or "") != person_id:
            continue
        amt = int(gp.get("amount_scrip") or 0)
        if amt <= 0:
            continue
        obl_id = f"obl:{r['id']}"
        existing = conn.execute("SELECT id FROM obligations WHERE id = ?", (obl_id,)).fetchone()
        if existing is not None:
            continue
        create_obligation(
            conn,
            event_log,
            sim_time=sim_time,
            obligation_id=obl_id,
            kind="salvage_insurer_grant",
            payer_id="external:cargo-settlement",
            payee_id=person_id,
            amount=amt,
            due_kind="manual",
            due_at=str(r["due_time"]),
            reason=str(gp.get("description") or f"Delayed salvage insurer reimbursement ({reason})"),
        )
        created += 1
    return created


# ---------- Live Ceres Water Market ----------


def water_market_snapshot(conn: sqlite3.Connection, sim_time: str) -> dict[str, Any]:
    """Deterministic daily Ceres water-ice & refined propellant price from campaign seed + date."""
    wm = salvage_bundle(conn).get("water_market") or {}
    base_ice = int(wm.get("base_ice_price", 14))
    base_prop = int(wm.get("base_propellant_price", 22))
    shifts = [s for s in (wm.get("shifts") or []) if isinstance(s, dict)]
    seed = int(get_meta(conn, "seed", "1") or "1")
    day_str = (sim_time or "2260-08-14")[:10]
    if shifts:
        digest = hashlib.sha256(f"{seed}:water:{day_str}".encode("utf-8")).hexdigest()
        idx = int(digest[:8], 16) % len(shifts)
        chosen = shifts[idx]
    else:
        chosen = {
            "id": "steady",
            "delta_ice": 0,
            "delta_propellant": 0,
            "headline": f"Water ice steady at {base_ice} scrip/t, propellant {base_prop} scrip/t.",
            "talk_note": f"Bulk water ice sits at {base_ice} scrip a tonne and refined propellant at {base_prop}.",
        }
    ice_price = max(8, base_ice + int(chosen.get("delta_ice", 0)))
    prop_price = max(12, base_prop + int(chosen.get("delta_propellant", 0)))
    return {
        "day": day_str,
        "ice_price_scrip_per_t": ice_price,
        "propellant_price_scrip_per_t": prop_price,
        "shift_id": str(chosen.get("id") or "steady"),
        "headline": str(chosen.get("headline") or ""),
        "talk_note": str(chosen.get("talk_note") or chosen.get("headline") or ""),
        "board_note": str(wm.get("public_board_note") or ""),
    }


# ---------- Queries & Eligibility Helpers ----------


def active_salvage_run(conn: sqlite3.Connection, player_id: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM salvage_runs WHERE player_id = ? AND status = 'active' ORDER BY started_at DESC LIMIT 1",
        (player_id,),
    ).fetchone()


def completed_yard_lots_count(conn: sqlite3.Connection, player_id: str) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM salvage_yard_log WHERE player_id = ?",
        (player_id,),
    ).fetchone()
    return int(row["n"]) if row else 0


def yard_lots_done_today(conn: sqlite3.Connection, player_id: str, sim_time: str) -> set[str]:
    day = (sim_time or "")[:10]
    return {
        str(r["lot_id"])
        for r in conn.execute(
            "SELECT lot_id FROM salvage_yard_log WHERE player_id = ? AND substr(completed_at, 1, 10) = ?",
            (player_id, day),
        ).fetchall()
    }


def completed_salvage_runs_count(conn: sqlite3.Connection, player_id: str) -> int:
    row = conn.execute(
        """
        SELECT COUNT(*) AS n FROM salvage_runs
        WHERE player_id = ? AND status = 'completed'
          AND (worked_json != '{}' OR haul_value > 0 OR water_tonnes > 0)
        """,
        (player_id,),
    ).fetchone()
    return int(row["n"]) if row else 0


def completed_wreck_ids(conn: sqlite3.Connection, player_id: str | None = None) -> set[str]:
    """Wrecks stripped by any player are stripped for good across the whole world (including heirs)."""
    return {
        str(r["wreck_id"])
        for r in conn.execute(
            """
            SELECT DISTINCT wreck_id FROM salvage_runs
            WHERE status = 'completed'
              AND (worked_json != '{}' OR haul_value > 0 OR water_tonnes > 0)
            """
        ).fetchall()
    }


def _trust_between(conn: sqlite3.Connection, person_id: str, other_id: str) -> int:
    row = conn.execute(
        "SELECT trust FROM relationships WHERE person_id = ? AND target_id = ?",
        (person_id, other_id),
    ).fetchone()
    return int(row["trust"]) if row else 0


def _player_has_worked_yard_shift(conn: sqlite3.Connection, player_id: str) -> bool:
    row = conn.execute(
        """
        SELECT 1 FROM events
        WHERE event_type = 'job_worked' AND actor_id = ? AND payload_json LIKE '%yard-gasket-prep%'
        LIMIT 1
        """,
        (player_id,),
    ).fetchone()
    return row is not None


def _player_salvage_ladder(conn: sqlite3.Connection, player_id: str, sim_time: str) -> dict[str, Any]:
    lots_done = completed_yard_lots_count(conn, player_id)
    yard_shift_done = _player_has_worked_yard_shift(conn, player_id)
    runs_done = completed_salvage_runs_count(conn, player_id)
    has_cert = has_valid_certificate(conn, player_id, "vacuum-safety-cert", sim_time)
    petra_trust = _trust_between(conn, SALVAGE_SUPERVISOR_ID, player_id)
    sanaa_trust = _trust_between(conn, SALVAGE_CAPTAIN_ID, player_id)
    hull_rank = effective_skill_rank(conn, player_id, "hull-and-seals", sim_time)
    vac_rank = effective_skill_rank(conn, player_id, "vacuum-operations", sim_time)
    crew_ready = (
        lots_done >= 1
        or yard_shift_done
        or has_cert
        or sanaa_trust >= 12
        or petra_trust >= 12
        or RANK_ORDER.get(hull_rank, 0) >= RANK_ORDER["hand"]
        or RANK_ORDER.get(vac_rank, 0) >= RANK_ORDER["hand"]
    )
    named_share_ready = (runs_done >= 1 and sanaa_trust >= 10) or (has_cert and sanaa_trust >= 15)
    if runs_done >= 2 and named_share_ready:
        rung = "claim-picker"
    elif named_share_ready:
        rung = "named-share"
    elif crew_ready:
        rung = "spare-hand"
    else:
        rung = "yard-hand"
    return {
        "rung": rung,
        "yard_lots_done": lots_done,
        "runs_completed": runs_done,
        "has_vacuum_cert": has_cert,
        "crew_ready": crew_ready,
        "named_share_ready": named_share_ready,
        "sanaa_trust": sanaa_trust,
        "petra_trust": petra_trust,
    }


def _resolve_lot(conn: sqlite3.Connection, query: str) -> dict[str, Any]:
    q = (query or "").strip().lower()
    lots = _yard_lots_list(conn)
    for lot in lots:
        if lot["id"].lower() == q:
            return lot
    matches = [l for l in lots if q and (q in l["id"].lower() or q in str(l.get("name", "")).lower())]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise RefusalError(f"Ambiguous yard lot '{query}': {', '.join(m['id'] for m in matches)}")
    raise RefusalError(f"Unknown yard lot '{query}'")


def _resolve_wreck(conn: sqlite3.Connection, query: str) -> dict[str, Any]:
    q = (query or "").strip().lower()
    wrecks = _wrecks_map(conn)
    if q in wrecks:
        return wrecks[q]
    matches = [
        w for w in wrecks.values()
        if q and (
            q in str(w["id"]).lower()
            or q in str(w.get("name", "")).lower()
            or q == str((w.get("official_filing") or {}).get("docket", "")).lower()
        )
    ]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise RefusalError(f"Ambiguous wreck '{query}': {', '.join(m['id'] for m in matches)}")
    raise RefusalError(f"Unknown wreck '{query}'")


def _sanaa_present_here(conn: sqlite3.Connection, place_id: str, sim_time: str) -> bool:
    for prow, _, _ in people_at_place(conn, place_id, sim_time):
        if str(prow["id"]) == SALVAGE_CAPTAIN_ID:
            return True
    return False


def _person_present_here(conn: sqlite3.Connection, person_id: str, place_id: str, sim_time: str) -> bool:
    for prow, _, _ in people_at_place(conn, place_id, sim_time):
        if str(prow["id"]) == person_id:
            return True
    return False


# ---------- Strictly Sealed-Safe Player Views ----------


def public_wreck_summary(
    conn: sqlite3.Connection,
    wreck: dict[str, Any],
    player_id: str,
    sim_time: str,
) -> dict[str, Any]:
    """Return ONLY public filing & eligibility fields for a wreck. NEVER exposes sealed_truth, hazards, or hidden contents."""
    wid = str(wreck["id"])
    filing = wreck.get("official_filing") or {}
    trow = conn.execute(
        "SELECT status, price_paid, blind_bid FROM salvage_tickets WHERE player_id = ? AND wreck_id = ?",
        (player_id, wid),
    ).fetchone()
    done = wid in completed_wreck_ids(conn, player_id)
    ticket_status = str(trow["status"]) if trow else "none"
    ladder = _player_salvage_ladder(conn, player_id, sim_time)
    req_runs = int(wreck.get("requires_runs_done", 0))
    cert_waives = bool(wreck.get("cert_waives_runs", False))
    eligible_for_launch = (
        ladder["crew_ready"]
        and (
            ladder["runs_completed"] >= req_runs
            or (cert_waives and ladder["has_vacuum_cert"])
        )
    )
    out: dict[str, Any] = {
        "id": wid,
        "name": str(wreck["name"]),
        "vessel_type": str(wreck.get("vessel_type") or ""),
        "orbit": str(wreck.get("orbit") or ""),
        "transit_hours_one_way": int(wreck.get("transit_hours_one_way", 6)),
        "docket": str(filing.get("docket") or ""),
        "owner_of_record": str(filing.get("owner_of_record") or ""),
        "ticket_price": int(wreck.get("ticket_price", 40)),
        "spare_hand_eligible": bool(wreck.get("spare_hand_eligible", False)),
        "requires_runs_done": req_runs,
        "ticket_status": ticket_status,
        "completed": done,
        "eligible_for_launch": eligible_for_launch,
        "official_summary": str(filing.get("summary") or ""),
        "broker_note": str(filing.get("broker_note") or ""),
    }
    # Amended public record note ONLY if this player already reported/filed a finding
    frows = conn.execute(
        "SELECT record_note FROM salvage_findings WHERE wreck_id = ? AND record_note != '' ORDER BY event_seq ASC",
        (wid,),
    ).fetchall()
    if frows:
        out["public_amendments"] = [str(r["record_note"]) for r in frows]
    return out


def _max_player_ledger_id(conn: sqlite3.Connection, player_id: str) -> int:
    row = conn.execute(
        "SELECT COALESCE(MAX(id), 0) AS mx FROM ledger_lines WHERE account_id = ?",
        (player_id,),
    ).fetchone()
    return int(row["mx"]) if row else 0


def _ledger_changes_since(
    conn: sqlite3.Connection,
    player_id: str,
    prev_max_id: int,
) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT ll.id, le.sim_time, le.entry_type, le.description, ll.delta
        FROM ledger_lines ll
        JOIN ledger_entries le ON le.id = ll.entry_id
        WHERE ll.account_id = ? AND ll.id > ?
        ORDER BY ll.id ASC
        """,
        (player_id, prev_max_id),
    ).fetchall()
    return [
        {
            "time": str(r["sim_time"]),
            "entry_type": str(r["entry_type"]),
            "description": str(r["description"]),
            "amount": int(r["delta"]),
        }
        for r in rows
    ]


def compute_salvage_settlement(
    conn: sqlite3.Connection,
    run: sqlite3.Row,
    sim_time: str,
) -> dict[str, Any]:
    """Single source of truth for on-hull settlement estimates and final return payout math.

    When the Ceres water/propellant price does not change between the hull estimate and docking,
    every number here matches what `execute_return_from_wreck` settles to the exact scrip.
    """
    wm = water_market_snapshot(conn, sim_time)
    worked = dict(json.loads(run["worked_json"] or "{}"))
    hw_val = int(run["haul_value"] or 0)
    water_t = int(run["water_tonnes"] or 0)
    water_rate = int(wm["propellant_price_scrip_per_t"])
    water_val = water_t * water_rate
    gross_haul = hw_val + water_val
    did_work = bool(worked) or gross_haul > 0

    bunkering_deduction = 0  # Second Thought covers burn fuel/bunkering out of the boat's share
    share_pct = int(run["share_pct"])
    role = str(run["role"])
    player_share = int(round(gross_haul * (share_pct / 100.0))) if did_work else 0
    stipend = SPARE_HAND_STIPEND if (role == "spare_hand" and did_work) else 0
    player_haul_pay = player_share + stipend
    sanaa_share = max(0, gross_haul - player_share)
    damage_bill = int(run["damage_scrip"] or 0)
    expected_net = player_haul_pay - damage_bill

    estimate_fields: list[str] = []
    if water_t > 0:
        estimate_fields = [
            "water_price_scrip_per_t",
            "water_value_scrip",
            "gross_haul_scrip",
            "player_share_scrip",
            "player_haul_pay",
            "expected_net_scrip",
        ]
    estimate_note = (
        f"Water/propellant rate ({water_rate} scrip/t) is an estimate until docking at Ceres; "
        f"hardware tally ({hw_val} scrip), bunkering deduction (0 scrip — covered by Second Thought's boat share), "
        f"stipend ({stipend} scrip), and suit damage bill ({damage_bill} scrip owed on docking) are fixed."
        if water_t > 0
        else (
            f"All figures fixed (no water cargo yet): hardware tally {hw_val} scrip, "
            f"bunkering deduction 0 scrip (covered by Second Thought's boat share), "
            f"stipend {stipend} scrip, suit damage bill {damage_bill} scrip owed on docking."
        )
    )
    return {
        "did_work": did_work,
        "hardware_scrip": hw_val,
        "water_tonnes": water_t,
        "water_price_scrip_per_t": water_rate,
        "water_value_scrip": water_val,
        "gross_haul_scrip": gross_haul,
        "bunkering_deduction_scrip": bunkering_deduction,
        "bunkering_note": "0 scrip (burn fuel and bunkering come out of Second Thought's boat share, not your cut)",
        "share_pct": share_pct,
        "role": role,
        "player_share_scrip": player_share,
        "stipend_scrip": stipend,
        "player_haul_pay": player_haul_pay,
        "sanaa_share_scrip": sanaa_share,
        "damage_bill_scrip": damage_bill,
        "expected_net_scrip": expected_net,
        "estimate_fields": estimate_fields,
        "estimate_note": estimate_note,
    }


def active_run_view(conn: sqlite3.Connection, player_id: str, sim_time: str) -> dict[str, Any] | None:
    """Return sealed-safe view of the player's current on-wreck salvage run (ONLY discovered details!)."""
    run = active_salvage_run(conn, player_id)
    if run is None:
        return None
    wid = str(run["wreck_id"])
    wreck = _wrecks_map(conn).get(wid)
    if wreck is None:
        return None
    inspected = set(json.loads(run["inspected_json"] or "[]"))
    worked = dict(json.loads(run["worked_json"] or "{}"))
    warnings = dict(json.loads(run["warnings_json"] or "{}"))
    findings_state = dict(json.loads(run["findings_json"] or "{}"))

    wm = water_market_snapshot(conn, sim_time)
    comps_view: list[dict[str, Any]] = []
    pending_finds: list[dict[str, Any]] = []
    for comp in wreck.get("compartments") or []:
        cid = str(comp["id"])
        is_insp = cid in inspected
        w_info = worked.get(cid)
        c_out: dict[str, Any] = {
            "id": cid,
            "name": str(comp["name"]),
            "visible_exterior": str(comp.get("visible_exterior") or ""),
            "inspected": is_insp,
            "worked": w_info is not None,
        }
        if is_insp:
            sk = str(comp.get("inspect_skill") or "hull-and-seals")
            rk = effective_skill_rank(conn, player_id, sk, sim_time)
            if RANK_ORDER.get(rk, 0) >= RANK_ORDER["hand"] and comp.get("inspect_skilled"):
                c_out["inspection_notes"] = str(comp["inspect_skilled"])
            else:
                c_out["inspection_notes"] = str(comp.get("inspect_basic") or "")
            if cid in warnings:
                c_out["hazard_spotted"] = warnings[cid]
        if w_info is not None:
            c_out["work_result"] = {
                "mode": w_info.get("mode"),
                "value_scrip": int(w_info.get("value", 0)),
                "water_tonnes": int(w_info.get("water_tonnes", 0)),
                "hazard_triggered": bool(w_info.get("hazard_triggered", False)),
            }
        # Only expose a hidden_find AFTER the compartment has been worked (or inspected if it's visible inside)
        hf = comp.get("hidden_find")
        if isinstance(hf, dict) and hf.get("id"):
            fid = str(hf["id"])
            fstate = findings_state.get(fid)
            if isinstance(fstate, dict) and fstate.get("status") == "pending":
                pending_finds.append({
                    "id": fid,
                    "title": str(hf.get("title") or fid),
                    "discovered_text": str(hf.get("discovered_text") or ""),
                    "choices": [
                        {
                            "id": str(ch["id"]),
                            "label": str(ch["label"]),
                            "kind": str(ch.get("kind") or ""),
                        }
                        for ch in (hf.get("choices") or [])
                    ],
                })
        comps_view.append(c_out)

    est = compute_salvage_settlement(conn, run, sim_time)
    return {
        "run_id": str(run["id"]),
        "wreck_id": wid,
        "wreck_name": str(wreck["name"]),
        "vessel_type": str(wreck.get("vessel_type") or ""),
        "orbit": str(wreck.get("orbit") or ""),
        "captain": "Sanaa Haddad",
        "ship": "Second Thought",
        "role": str(run["role"]),
        "share_pct": int(run["share_pct"]),
        "started_at": str(run["started_at"]),
        "transit_back_hours": int(wreck.get("transit_hours_one_way", 6)),
        "haul_hardware_scrip": est["hardware_scrip"],
        "haul_water_tonnes": est["water_tonnes"],
        "haul_water_value_scrip": est["water_value_scrip"],
        "suit_damaged": bool(run["suit_damaged"]),
        "damage_bill_scrip": est["damage_bill_scrip"],
        "settlement_estimate": est,
        "compartments": comps_view,
        "pending_finds": pending_finds,
    }


def view_salvage_status(conn: sqlite3.Connection, player_id: str, sim_time: str) -> dict[str, Any]:
    """Sealed-safe summary of water market, player's salvage ladder, yard lots, wrecks, and any active run."""
    wm = water_market_snapshot(conn, sim_time)
    ladder = _player_salvage_ladder(conn, player_id, sim_time)
    done_today = yard_lots_done_today(conn, player_id, sim_time)
    lots_out: list[dict[str, Any]] = []
    for lot in _yard_lots_list(conn):
        req_lots = int(lot.get("requires_lots_done", 0))
        c_cfg = lot["careful"]
        f_cfg = lot["fast"]
        lots_out.append({
            "id": lot["id"],
            "name": lot["name"],
            "summary": lot["summary"],
            "place": SALVAGE_YARD_PLACE_ID,
            "done_today": lot["id"] in done_today,
            "eligible": ladder["yard_lots_done"] >= req_lots,
            "requires_lots_done": req_lots,
            "careful_hours": round(int(c_cfg["minutes"]) / 60.0, 1),
            "careful_pay": f"{c_cfg['base_pay']}–{int(c_cfg['base_pay']) + int(c_cfg.get('bonus_pay', 0))} scrip",
            "fast_hours": round(int(f_cfg["minutes"]) / 60.0, 1),
            "fast_pay": f"{f_cfg['base_pay']} scrip (minus waste if damaged)",
        })
    wrecks_out = [
        public_wreck_summary(conn, w, player_id, sim_time)
        for _, w in sorted(_wrecks_map(conn).items())
    ]
    return {
        "water_market": wm,
        "ladder": {
            "rung": ladder["rung"],
            "yard_lots_done": ladder["yard_lots_done"],
            "runs_completed": ladder["runs_completed"],
            "has_vacuum_cert": ladder["has_vacuum_cert"],
            "crew_ready": ladder["crew_ready"],
            "named_share_ready": ladder["named_share_ready"],
        },
        "active_run": active_run_view(conn, player_id, sim_time),
        "yard_lots": lots_out,
        "wrecks": wrecks_out,
    }


def salvage_available_here(
    conn: sqlite3.Connection,
    player_row: sqlite3.Row,
    place_id: str,
    sim_time: str,
    *,
    present_ids: set[str],
) -> list[dict[str, Any]]:
    """Build player-safe `scene.available_here` items for every reachable salvage step right here and now."""
    player_id = str(player_row["id"])
    items: list[dict[str, Any]] = []

    # 1. Active on-wreck salvage run: EVERY compartment inspect/work, pending find choice, and return-home stop!
    run_v = active_run_view(conn, player_id, sim_time)
    if run_v is not None:
        wreck = _wrecks_map(conn).get(run_v["wreck_id"]) or {}
        comp_defs = {str(c["id"]): c for c in (wreck.get("compartments") or [])}
        for c in run_v["compartments"]:
            cid = c["id"]
            cdef = comp_defs.get(cid) or {}
            if not c["inspected"]:
                imins = int(cdef.get("inspect_minutes", 20))
                items.append({
                    "kind": "salvage",
                    "id": f"inspect:{cid}",
                    "name": f"Inspect {c['name']} before cutting",
                    "price_scrip": 0,
                    "duration": f"{imins}m",
                    "free_short_undoable": True,
                    "command": ["salvage", "inspect", cid],
                })
            if not c["worked"]:
                c_act = cdef.get("careful") or {}
                g_act = cdef.get("greedy") or {}
                # Never leak sealed hazard details before inspection!
                c_label = str(c_act.get("label") or f"Work {c['name']} carefully")
                g_label = str(g_act.get("label") or f"Strip {c['name']} fast")
                if not c["inspected"]:
                    # Before inspection, keep labels purely exterior/method-based so no secret leaks!
                    c_label = f"Work {c['name']} carefully (blind — uninspected)"
                    g_label = f"Cut into {c['name']} fast (blind — uninspected)"
                items.append({
                    "kind": "salvage",
                    "id": f"work:{cid}:careful",
                    "name": c_label,
                    "price_scrip": 0,
                    "duration": f"{int(c_act.get('minutes', 60))}m",
                    "command": ["salvage", "work", cid, "--mode", "careful"],
                })
                fast_item: dict[str, Any] = {
                    "kind": "salvage",
                    "id": f"work:{cid}:fast",
                    "name": g_label,
                    "price_scrip": 0,
                    "duration": f"{int(g_act.get('minutes', 30))}m",
                    "command": ["salvage", "work", cid, "--mode", "fast"],
                }
                if c.get("hazard_spotted"):
                    fast_item["note"] = f"HAZARD SPOTTED: {c['hazard_spotted']}"
                items.append(fast_item)
        for pf in run_v["pending_finds"]:
            for ch in pf["choices"]:
                items.append({
                    "kind": "salvage",
                    "id": f"decide:{pf['id']}:{ch['id']}",
                    "name": f"{pf['title']}: {ch['label']}",
                    "price_scrip": 0,
                    "command": ["salvage", "decide", pf["id"], ch["id"]],
                })
        est = run_v["settlement_estimate"]
        est_tag = " (estimated; water price can move before docking)" if est["estimate_fields"] else ""
        items.append({
            "kind": "salvage",
            "id": "salvage:return",
            "name": f"Stop here and return to Ceres aboard Second Thought ({run_v['transit_back_hours']}h burn, settle haul)",
            "price_scrip": 0,
            "duration": f"{run_v['transit_back_hours']}h",
            "note": (
                f"Expected net {est['expected_net_scrip']} scrip{est_tag}: "
                f"gross {est['gross_haul_scrip']} ({est['hardware_scrip']} hardware + {est['water_tonnes']}t water at {est['water_price_scrip_per_t']}/t), "
                f"bunkering 0 scrip, your {est['share_pct']}% share {est['player_share_scrip']}"
                + (f" + {est['stipend_scrip']} stipend" if est["stipend_scrip"] else "")
                + (f" minus {est['damage_bill_scrip']} suit bill" if est["damage_bill_scrip"] else "")
            ),
            "command": ["salvage", "return"],
        })
        return items

    ladder = _player_salvage_ladder(conn, player_id, sim_time)
    done_today = yard_lots_done_today(conn, player_id, sim_time)

    # 2. Repair Yard: salvage stripping lots (Day 1, no cert required!)
    if place_id == SALVAGE_YARD_PLACE_ID:
        place_row = conn.execute("SELECT * FROM places WHERE id = ?", (place_id,)).fetchone()
        open_ok = is_place_open(place_row, sim_time)[0] if place_row is not None else True
        if open_ok:
            for lot in _yard_lots_list(conn):
                lid = lot["id"]
                if lid in done_today:
                    continue
                if ladder["yard_lots_done"] < int(lot.get("requires_lots_done", 0)):
                    continue
                c_cfg = lot["careful"]
                f_cfg = lot["fast"]
                careful, fast = (strip_pay(conn, player_id, lot, m, sim_time) for m in ("careful", "fast"))
                items.append({
                    "kind": "salvage",
                    "terms": careful,
                    "id": f"strip:{lid}:careful",
                    "name": f"Strip yard lot carefully: {lot['name']}",
                    "pay_scrip": int(c_cfg["base_pay"]),
                    "duration": f"{int(c_cfg['minutes'])}m",
                    "note": f"careful strip: {c_cfg['base_pay']} scrip + up to {c_cfg.get('bonus_pay', 0)} bonus for clean parts; no certificate needed",
                    "command": ["salvage", "strip", lid, "--mode", "careful"],
                })
                items.append({
                    "kind": "salvage",
                    "terms": fast,
                    "id": f"strip:{lid}:fast",
                    "name": f"Strip yard lot fast: {lot['name']}",
                    "pay_scrip": int(f_cfg["base_pay"]),
                    "duration": f"{int(f_cfg['minutes'])}m",
                    "note": f"fast strip: {f_cfg['base_pay']} scrip in 2h, risks docking {f_cfg.get('waste_penalty', 8)} scrip for damaged parts",
                    "command": ["salvage", "strip", lid, "--mode", "fast"],
                })

    # 3. Claims Exchange: inspect wreck filings & buy salvage tickets / blind bids
    if place_id == SALVAGE_EXCHANGE_PLACE_ID:
        place_row = conn.execute("SELECT * FROM places WHERE id = ?", (place_id,)).fetchone()
        open_ok = is_place_open(place_row, sim_time)[0] if place_row is not None else True
        if open_ok:
            for wid, wreck in sorted(_wrecks_map(conn).items()):
                ws = public_wreck_summary(conn, wreck, player_id, sim_time)
                if ws["completed"]:
                    continue
                if ws["ticket_status"] == "none":
                    items.append({
                        "kind": "salvage",
                        "id": f"filing:{wid}",
                        "name": f"Read official salvage filing for {ws['name']} ({ws['docket']})",
                        "price_scrip": 0,
                        "duration": "15m",
                        "free_short_undoable": True,
                        "command": ["salvage", "filing", wid],
                    })
                if ws["ticket_status"] in ("none", "inspected"):
                    bid_note = (
                        "blind bid (filing unread)"
                        if ws["ticket_status"] == "none"
                        else f"gives {TICKET_HOLDER_SHARE_PCT}% ticket-holder share on {ws['name']}"
                    )
                    items.append({
                        "kind": "salvage",
                        "id": f"ticket:{wid}",
                        "name": f"Buy salvage ticket for {ws['name']} ({ws['docket']})",
                        "price_scrip": ws["ticket_price"],
                        "note": bid_note,
                        "command": ["salvage", "ticket", wid],
                    })

    # 4. Launching a salvage run aboard Second Thought (when Sanaa Haddad is present at North Berths or Repair Yard)
    if SALVAGE_CAPTAIN_ID in present_ids and place_id in (SALVAGE_BERTH_PLACE_ID, SALVAGE_YARD_PLACE_ID):
        for wid, wreck in sorted(_wrecks_map(conn).items()):
            ws = public_wreck_summary(conn, wreck, player_id, sim_time)
            if ws["completed"]:
                continue
            owns_ticket = ws["ticket_status"] == "owned"
            if not (ws["spare_hand_eligible"] or owns_ticket or ladder["named_share_ready"]):
                continue
            if owns_ticket:
                role_txt = f"ticket-holder share ({TICKET_HOLDER_SHARE_PCT}% net)"
            elif ladder["named_share_ready"]:
                role_txt = f"named crew share ({NAMED_SHARE_PCT}% net)"
            else:
                role_txt = f"spare hand ({SPARE_HAND_SHARE_PCT}% net + {SPARE_HAND_STIPEND} scrip stipend)"
            entry: dict[str, Any] = {
                "kind": "salvage",
                "id": f"launch:{wid}",
                "name": f"Run out to {ws['name']} aboard Second Thought with Sanaa Haddad",
                "price_scrip": 0,
                "duration": f"{ws['transit_hours_one_way']}h burn each way",
                "note": role_txt,
                "command": ["salvage", "launch", wid],
            }
            if not ws["eligible_for_launch"]:
                if not ladder["crew_ready"]:
                    entry["note"] = "Strip one yard lot at Petra's Repair Yard first so Sanaa knows your hands"
                else:
                    entry["note"] = "Complete one salvage run with Sanaa (or hold a Vacuum Safety Certificate) first"
            items.append(entry)

    return items


# ---------- Talk Context Hook (Strictly Public / Discovered Only) ----------


def salvage_talk_context(
    conn: sqlite3.Connection,
    npc_id: str,
    player_id: str,
    topic: str,
    sim_time: str,
) -> dict[str, Any] | None:
    """Return sealed-safe salvage/water-market response for relevant NPCs when asked, or None."""
    low = (topic or "").strip().lower()
    if not low:
        return None
    wm = water_market_snapshot(conn, sim_time)
    ladder = _player_salvage_ladder(conn, player_id, sim_time)
    wrecks = _wrecks_map(conn)

    # Check if asking specifically about one of the three wrecks
    asked_wreck: dict[str, Any] | None = None
    for wid, w in wrecks.items():
        wname = str(w["name"]).lower()
        short_w = wname.replace("the ", "")
        docket = str((w.get("official_filing") or {}).get("docket") or "").lower()
        if wid in low or wname in low or short_w in low or (docket and docket in low):
            asked_wreck = w
            break

    # Active on-wreck run: Sanaa ALWAYS gives the exact engine settlement breakdown when asked about net/share/deductions/pay/bunkering!
    active_run = active_salvage_run(conn, player_id)
    if active_run is not None and npc_id == SALVAGE_CAPTAIN_ID:
        is_net_q = any(
            k in low
            for k in (
                "net", "gross", "share", "bunkering", "deduction", "deductions", "comes off",
                "tally", "twenty percent", "20%", "40%", "55%", "stipend", "earn", "left",
                "what do i make", "how much", "settle", "payout", "burn home", "scale", "split",
            )
        )
        if is_net_q:
            est = compute_salvage_settlement(conn, active_run, sim_time)
            if not est["did_work"]:
                says = (
                    "Right now nothing is strapped or logged on the tally—hardware 0, water 0, bunkering 0 "
                    "(Second Thought covers her own burn fuel out of the boat's cut). If we burn home empty, "
                    "no share and no stipend gets paid: 0 scrip net."
                )
            else:
                water_clause = (
                    f"plus {est['water_tonnes']} tonnes of water at today's {est['water_price_scrip_per_t']} scrip a tonne "
                    f"({est['water_value_scrip']} scrip, estimate—the dock rate can move before we berth)"
                    if est["water_tonnes"] > 0
                    else "no water strapped yet"
                )
                stipend_clause = f" plus your {est['stipend_scrip']} scrip spare-hand stipend" if est["stipend_scrip"] else ""
                dmg_clause = (
                    f", minus {est['damage_bill_scrip']} scrip owed on docking for suit and clinic work"
                    if est["damage_bill_scrip"] > 0
                    else ", zero suit damage owed"
                )
                est_word = "estimated " if est["estimate_fields"] else ""
                says = (
                    f"Here's the exact slate on the hull right now: {est['hardware_scrip']} scrip fixed hardware on the tally, "
                    f"{water_clause}—{est_word}{est['gross_haul_scrip']} scrip gross. "
                    f"Bunkering and burn fuel come out of Second Thought's boat share, so 0 scrip comes off your side. "
                    f"Your {est['share_pct']}% share is {est_word}{est['player_share_scrip']} scrip{stipend_clause}"
                    f"{dmg_clause}—leaving {est_word}{est['expected_net_scrip']} scrip net if the water price holds until we dock."
                )
            return {
                "says": says,
                "conveys": (
                    f"On-hull settlement breakdown: gross {est['gross_haul_scrip']} scrip "
                    f"({est['hardware_scrip']} fixed hardware, {est['water_tonnes']}t water est. {est['water_value_scrip']}), "
                    f"bunkering 0, player share {est['player_share_scrip']} + stipend {est['stipend_scrip']}, "
                    f"damage bill {est['damage_bill_scrip']}, expected net {est['expected_net_scrip']} scrip."
                ),
                "subject": "salvage-settlement-estimate",
            }

    is_water_q = any(k in low for k in ("water price", "propellant price", "ice price", "water market", "propellant rate", "occator water"))
    is_salvage_q = asked_wreck is not None or any(
        k in low for k in (
            "salvage", "wreck", "wrecks", "strip", "stripping", "yard lot", "yard work",
            "second thought", "scrap", "ticket", "filing", "cryo", "tug run", "spare hand",
        )
    )
    if not (is_water_q or is_salvage_q):
        return None

    if is_water_q and npc_id in (SALVAGE_SUPERVISOR_ID, SALVAGE_CAPTAIN_ID, "farid-mensah", "naomi-keller", "chidi-okonkwo", "wanjiru-lindqvist"):
        return {
            "says": wm["talk_note"],
            "conveys": wm["headline"],
            "subject": "water-market",
        }

    if asked_wreck is not None and npc_id in (SALVAGE_CAPTAIN_ID, SALVAGE_SUPERVISOR_ID, "farid-mensah", "naomi-keller"):
        ws = public_wreck_summary(conn, asked_wreck, player_id, sim_time)
        # Strictly public official filing + broker note only (NEVER sealed_truth!)
        if npc_id == "farid-mensah":
            says = f"{ws['name']} ({ws['docket']}): {ws['official_summary']} Ticket is {ws['ticket_price']} scrip here at Claims Exchange. {ws['broker_note']}"
        elif npc_id == "naomi-keller":
            says = f"File {ws['docket']} lists {ws['name']} under {ws['owner_of_record']}. {ws['official_summary']}"
        elif npc_id == SALVAGE_CAPTAIN_ID:
            says = f"{ws['name']} sits {ws['orbit'].lower()}. Official sheet says: {ws['official_summary']} What the papers skip, you only learn once your boots hit the hull."
        else:
            says = f"Heard {ws['name']} is on the exchange sheet for {ws['ticket_price']} scrip. Read the file and check every valve cold before you touch a torch."
        return {
            "says": says,
            "conveys": f"Public salvage filing for {ws['name']} ({ws['docket']}, ticket {ws['ticket_price']} scrip).",
            "subject": f"wreck:{ws['id']}",
        }

    if npc_id == SALVAGE_SUPERVISOR_ID:
        if ladder["yard_lots_done"] == 0:
            says = (
                "If you want into salvage without a certificate, start at my bench. I've got salvaged valve crates and "
                "old tug suit lockers to strip—three hours careful for 42 to 46 scrip plus a clean-parts bonus, or two hours fast "
                "if you think you won't gouge a brass seat. Show me steady hands on one lot and I'll nod your name to Sanaa Haddad on the Second Thought."
            )
        else:
            says = (
                "You've got bench hours under your belt now. Keep stripping yard lots if you want cash and seal sense—I've opened the "
                "claim-beacon racks too—or walk down to North Berths and ask Sanaa Haddad about running out on the Second Thought. "
                f"{wm['talk_note']}"
            )
        return {
            "says": says,
            "conveys": "Petra Solis offers paid yard stripping lots at Repair Yard and vouches steady hands to Sanaa Haddad.",
            "subject": "salvage-yard",
        }

    if npc_id == SALVAGE_CAPTAIN_ID:
        done_wids = completed_wreck_ids(conn, player_id)
        open_wrecks = [w for wid, w in sorted(wrecks.items()) if wid not in done_wids]
        open_names = ", ".join(str(w["name"]) for w in open_wrecks)
        if not ladder["crew_ready"]:
            says = (
                "I run short salvage burns on the Second Thought—six to ten hours out, back in a couple of days, no Vacuum Safety Cert required "
                "for a spare hand. Before you step on my tether, strip at least one salvage lot at Petra's Repair Yard so I know you don't cross-thread a bleed valve."
            )
        elif not open_wrecks:
            says = "We've stripped every active wreck on the board right now. Check the Claims Exchange or the three-week rigger charter if you want another run."
        elif not ladder["named_share_ready"]:
            if "glass-kettle" not in done_wids:
                says = (
                    "Petra says your hands are steady enough. I've got a ticket on The Glass Kettle—an abandoned ice-tender six hours out. "
                    f"Come out as spare hand ({SPARE_HAND_SHARE_PCT}% net share plus {SPARE_HAND_STIPEND} scrip stipend), or buy your own wreck ticket at Claims Exchange."
                )
            else:
                says = (
                    f"Bring your own wreck ticket from Claims Exchange ({open_names}) and we can talk terms on a {TICKET_HOLDER_SHARE_PCT}% ticket-holder share. "
                    "I don't hold the boat on promises."
                )
        else:
            says = (
                f"You've earned a named share ({NAMED_SHARE_PCT}% net) aboard Second Thought—or {TICKET_HOLDER_SHARE_PCT}% if you bring your own filing from Farid at Claims Exchange. "
                f"Open wrecks on the board: {open_names}. Say which one and we burn."
            )
        return {
            "says": says,
            "conveys": "Sanaa Haddad takes qualified hands on short salvage runs aboard Second Thought.",
            "subject": "salvage-crew",
        }

    if npc_id in ("farid-mensah", "naomi-keller"):
        says = (
            "Three active salvage filings sit on the exchange board right now: The Glass Kettle (40 scrip), "
            "The Quiet Meridian (90 scrip), and The Marigold Seven (140 scrip). You can read any official filing for free "
            "or buy the salvage ticket outright—even bid blind if you trust your luck. "
            f"{wm['talk_note']}"
        )
        return {
            "says": says,
            "conveys": "Claims Exchange holds salvage filings and tickets for Glass Kettle (40), Quiet Meridian (90), and Marigold Seven (140).",
            "subject": "salvage-exchange",
        }

    if npc_id in ("chidi-okonkwo", "wanjiru-lindqvist"):
        says = (
            "Newcomers trying to break into salvage start at Petra Solis's Repair Yard stripping valve crates and suit lockers—no certificate needed. "
            "Once Petra trusts your hands, Sanaa Haddad takes spare hands out on Second Thought from North Berths, and Farid Mensah at Claims Exchange sells wreck tickets."
        )
        return {
            "says": says,
            "conveys": "Salvage starts at Petra's Repair Yard, moves to Sanaa Haddad's Second Thought at North Berths, and wreck filings at Claims Exchange.",
            "subject": "salvage-ladder",
        }

    return None


# ---------- Proposals & Execution ----------


def validate_yard_strip(
    conn: sqlite3.Connection,
    player_row: sqlite3.Row,
    lot_query: str,
    mode: str,
    sim_time: str,
) -> tuple[dict[str, Any], str]:
    player_id = str(player_row["id"])
    assert_on_station_for_action(conn, player_id, action_label="strip a yard salvage lot")
    require_acting_person(
        conn,
        SALVAGE_SUPERVISOR_ID,
        sim_time=sim_time,
        required_office="salvage_supervisor",
        action_label="supervise yard salvage stripping",
    )
    if str(player_row["location_id"]) != SALVAGE_YARD_PLACE_ID:
        raise RefusalError("You must be at Repair Yard (repair-yard) to strip salvage lots.")
    place_row = conn.execute("SELECT * FROM places WHERE id = ?", (SALVAGE_YARD_PLACE_ID,)).fetchone()
    if place_row is not None:
        ok, reason = is_place_open(place_row, sim_time)
        if not ok:
            raise RefusalError(reason)
    lot = _resolve_lot(conn, lot_query)
    mode_norm = "fast" if str(mode or "careful").strip().lower() in ("fast", "quick", "greedy", "rush") else "careful"
    assert_body_available_for_activity(
        conn,
        person_id=player_id,
        activity="salvage_strip",
        duration_minutes=int(lot[mode_norm]["minutes"]),
        sim_time=sim_time,
    )
    if lot["id"] in yard_lots_done_today(conn, player_id, sim_time):
        raise RefusalError(f"You already stripped '{lot['name']}' today; pick another lot or come back tomorrow.")
    done_n = completed_yard_lots_count(conn, player_id)
    req_n = int(lot.get("requires_lots_done", 0))
    if done_n < req_n:
        raise RefusalError(f"Petra wants {req_n} simpler yard lot(s) finished before putting you on '{lot['name']}'.")
    return lot, mode_norm


def strip_pay(conn: sqlite3.Connection, player_id: str, lot: dict[str, Any], mode: str, sim_time: str) -> dict[str, int]:
    """What this strip pays this person today: the base, the bonus for clean parts, and what is docked for spoiled ones."""
    cfg = lot[mode]
    skilled = RANK_ORDER.get(effective_skill_rank(conn, player_id, str(lot["skill_id"]), sim_time), 0) >= RANK_ORDER["hand"]
    base = int(cfg["base_pay"])
    if mode == "careful":
        full = int(cfg.get("bonus_pay", 0))
        bonus = full if skilled or completed_yard_lots_count(conn, player_id) >= 1 else full // 2
        return {"base": base, "bonus": bonus, "docked": 0, "pay": base + bonus}
    docked = int(cfg.get("waste_penalty", 8)) // (2 if skilled else 1)
    pay = max(12, base - docked)
    return {"base": base, "bonus": 0, "docked": base - pay, "pay": pay}


def execute_yard_strip(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    player_row: sqlite3.Row,
    lot_id: str,
    mode: str,
    sim_time: str,
    advance_fn: Any,
) -> dict[str, Any]:
    lot, mode_norm = validate_yard_strip(conn, player_row, lot_id, mode, sim_time)
    player_id = str(player_row["id"])
    cfg = lot[mode_norm]
    mins = int(cfg["minutes"])
    advance_fn(add_duration(sim_time, minutes=mins), reason=f"salvage_strip:{lot['id']}")
    after_time = get_meta(conn, "current_time") or add_duration(sim_time, minutes=mins)

    # Re-check liveness, on-station presence, location, and supervisor availability after time passes
    p_after = conn.execute("SELECT status, ship_id, location_id FROM people WHERE id = ?", (player_id,)).fetchone()
    if (
        p_after is None
        or str(p_after["status"]) != "alive"
        or p_after["ship_id"] is not None
        or str(p_after["location_id"]) != SALVAGE_YARD_PLACE_ID
    ):
        raise RefusalError("Yard strip could not finish because you are no longer on station at Repair Yard.")
    require_acting_person(
        conn,
        SALVAGE_SUPERVISOR_ID,
        sim_time=after_time,
        required_office="salvage_supervisor",
        action_label="settle yard salvage stripping",
    )

    sk_id = str(lot["skill_id"])
    rk_before = effective_skill_rank(conn, player_id, sk_id, after_time)
    is_skilled = RANK_ORDER.get(rk_before, 0) >= RANK_ORDER["hand"]

    terms = strip_pay(conn, player_id, lot, mode_norm, after_time)
    total_pay = terms["pay"]
    notice = str(cfg["skilled_notice"]) if is_skilled else str(cfg["basic_notice"])

    # Pay from Petra if she has funds, otherwise yard customer settlement account (never overdraw Petra)
    payer = SALVAGE_SUPERVISOR_ID if account_balance(conn, SALVAGE_SUPERVISOR_ID) >= total_pay else "external:cargo-settlement"
    pay_or_charge(
        conn,
        event_log,
        sim_time=after_time,
        from_account=payer,
        to_account=player_id,
        amount=total_pay,
        description=f"Yard salvage strip ({mode_norm}): {lot['name']}",
        entry_type="wage",
        actor_id=SALVAGE_SUPERVISOR_ID,
        location_id=SALVAGE_YARD_PLACE_ID,
    )

    # Skill practice (both primary and a small touch of secondary on careful work)
    sk_res = record_skill_practice(
        conn,
        event_log,
        person_id=player_id,
        skill_id=sk_id,
        difficulty=int(lot.get("difficulty", 1)),
        hours=mins / 60.0,
        sim_time=after_time,
        location_id=SALVAGE_YARD_PLACE_ID,
        source="salvage_yard",
        employer_id=SALVAGE_SUPERVISOR_ID,
    )
    sec_sk = lot.get("secondary_skill_id")
    if sec_sk and mode_norm == "careful":
        record_skill_practice(
            conn,
            event_log,
            person_id=player_id,
            skill_id=str(sec_sk),
            difficulty=1,
            hours=(mins / 60.0) * 0.4,
            sim_time=after_time,
            location_id=SALVAGE_YARD_PLACE_ID,
            source="salvage_yard",
            employer_id=SALVAGE_SUPERVISOR_ID,
        )

    tdelta = int(cfg.get("trust_delta", 0))
    if tdelta != 0:
        change_trust(
            conn,
            event_log,
            sim_time=after_time,
            npc_id=SALVAGE_SUPERVISOR_ID,
            target_id=player_id,
            delta=tdelta,
            note=f"salvage_strip:{lot['id']}",
            location_id=SALVAGE_YARD_PLACE_ID,
            source="salvage_strip",
        )

    strip_id = f"strip:{player_id}:{lot['id']}:{after_time}"
    event_log.append(
        sim_time=after_time,
        event_type="salvage_lot_stripped",
        actor_id=player_id,
        location_id=SALVAGE_YARD_PLACE_ID,
        visibility="public",
        payload={
            "strip_id": strip_id,
            "player_id": player_id,
            "lot_id": lot["id"],
            "lot_name": lot["name"],
            "mode": mode_norm,
            "pay": total_pay,
            "minutes": mins,
            "notice": notice,
        },
    )
    ladder = _player_salvage_ladder(conn, player_id, after_time)
    out: dict[str, Any] = {
        "lot_id": lot["id"],
        "lot_name": lot["name"],
        "mode": mode_norm,
        "pay": total_pay,
        "terms": terms,
        "minutes": mins,
        "balance": account_balance(conn, player_id),
        "time": after_time,
        "notice": notice,
        "skill": {
            "id": sk_id,
            "rank": sk_res.get("rank"),
            "ranked_up": bool(sk_res.get("ranked_up")),
            "noticed": sk_res.get("noticed"),
        },
        "crew_ready": ladder["crew_ready"],
    }
    if ladder["yard_lots_done"] == 1 and mode_norm == "careful":
        out["petra_nod"] = (
            "Petra wipes her calipers and tells you Sanaa Haddad on the Second Thought at North Berths "
            "(or here at the yard after 13:10) takes steady hands out on short salvage burns."
        )
    return out


def execute_inspect_filing(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    player_row: sqlite3.Row,
    wreck_query: str,
    sim_time: str,
    advance_fn: Any,
) -> dict[str, Any]:
    assert_on_station_for_action(conn, str(player_row["id"]), action_label="read salvage filings")
    if str(player_row["location_id"]) != SALVAGE_EXCHANGE_PLACE_ID:
        raise RefusalError("Read salvage filings at Claims Exchange (claims-exchange).")
    place_row = conn.execute("SELECT * FROM places WHERE id = ?", (SALVAGE_EXCHANGE_PLACE_ID,)).fetchone()
    if place_row is not None:
        ok, reason = is_place_open(place_row, sim_time)
        if not ok:
            raise RefusalError(reason)
    wreck = _resolve_wreck(conn, wreck_query)
    advance_fn(add_duration(sim_time, minutes=15), reason=f"salvage_filing:{wreck['id']}")
    after_time = get_meta(conn, "current_time") or add_duration(sim_time, minutes=15)
    assert_on_station_for_action(conn, str(player_row["id"]), action_label="read salvage filings")
    filing = wreck.get("official_filing") or {}
    event_log.append(
        sim_time=after_time,
        event_type="salvage_filing_inspected",
        actor_id=str(player_row["id"]),
        location_id=SALVAGE_EXCHANGE_PLACE_ID,
        visibility="public",
        payload={
            "player_id": str(player_row["id"]),
            "wreck_id": wreck["id"],
            "wreck_name": wreck["name"],
            "docket": str(filing.get("docket") or ""),
        },
    )
    return {
        "wreck": public_wreck_summary(conn, wreck, str(player_row["id"]), after_time),
        "minutes": 15,
        "time": after_time,
    }


def validate_buy_ticket(
    conn: sqlite3.Connection,
    player_row: sqlite3.Row,
    wreck_query: str,
    sim_time: str,
) -> tuple[dict[str, Any], int, bool]:
    assert_on_station_for_action(conn, str(player_row["id"]), action_label="buy salvage tickets")
    if str(player_row["location_id"]) != SALVAGE_EXCHANGE_PLACE_ID:
        raise RefusalError("Buy salvage tickets at Claims Exchange (claims-exchange).")
    place_row = conn.execute("SELECT * FROM places WHERE id = ?", (SALVAGE_EXCHANGE_PLACE_ID,)).fetchone()
    if place_row is not None:
        ok, reason = is_place_open(place_row, sim_time)
        if not ok:
            raise RefusalError(reason)
    wreck = _resolve_wreck(conn, wreck_query)
    player_id = str(player_row["id"])
    if wreck["id"] in completed_wreck_ids(conn, player_id):
        raise RefusalError(f"{wreck['name']} has already been stripped.")
    existing = conn.execute(
        "SELECT status FROM salvage_tickets WHERE player_id = ? AND wreck_id = ?",
        (player_id, wreck["id"]),
    ).fetchone()
    if existing is not None and existing["status"] == "owned":
        raise RefusalError(f"You already hold the salvage ticket for {wreck['name']}.")
    price = int(wreck.get("ticket_price", 40))
    bal = account_balance(conn, player_id)
    if bal < price:
        raise RefusalError(f"Insufficient funds for {wreck['name']} salvage ticket: have {bal} scrip, need {price}.")
    blind_bid = existing is None
    return wreck, price, blind_bid


def execute_buy_ticket(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    player_row: sqlite3.Row,
    wreck_id: str,
    sim_time: str,
) -> dict[str, Any]:
    wreck, price, blind_bid = validate_buy_ticket(conn, player_row, wreck_id, sim_time)
    player_id = str(player_row["id"])
    filing = wreck.get("official_filing") or {}
    pay_or_charge(
        conn,
        event_log,
        sim_time=sim_time,
        from_account=player_id,
        to_account="civic:treasury",
        amount=price,
        description=f"Salvage ticket for {wreck['name']} ({filing.get('docket', '')})",
        entry_type="fee",
        actor_id=player_id,
        location_id=SALVAGE_EXCHANGE_PLACE_ID,
    )
    event_log.append(
        sim_time=sim_time,
        event_type="salvage_ticket_bought",
        actor_id=player_id,
        location_id=SALVAGE_EXCHANGE_PLACE_ID,
        visibility="public",
        payload={
            "ticket_id": f"tkt:{player_id}:{wreck['id']}",
            "player_id": player_id,
            "wreck_id": wreck["id"],
            "wreck_name": wreck["name"],
            "docket": str(filing.get("docket") or ""),
            "price_paid": price,
            "blind_bid": blind_bid,
        },
    )
    return {
        "wreck_id": wreck["id"],
        "wreck_name": wreck["name"],
        "docket": str(filing.get("docket") or ""),
        "price_paid": price,
        "blind_bid": blind_bid,
        "balance": account_balance(conn, player_id),
        "note": (
            f"Bought blind without reading the filing—take this ticket to Sanaa Haddad aboard Second Thought at North Berths for a {TICKET_HOLDER_SHARE_PCT}% share."
            if blind_bid
            else f"Salvage ticket logged—take it to Sanaa Haddad aboard Second Thought at North Berths for a {TICKET_HOLDER_SHARE_PCT}% share."
        ),
    }


def validate_launch_run(
    conn: sqlite3.Connection,
    player_row: sqlite3.Row,
    wreck_query: str,
    sim_time: str,
) -> tuple[dict[str, Any], str, int]:
    player_id = str(player_row["id"])
    assert_on_station_for_action(conn, player_id, action_label="launch a salvage run")
    place_id = str(player_row["location_id"])
    if place_id not in (SALVAGE_BERTH_PLACE_ID, SALVAGE_YARD_PLACE_ID) or not _sanaa_present_here(conn, place_id, sim_time):
        raise RefusalError(
            "Meet Sanaa Haddad at North Berths (07:00-13:00, 15:10-24:00) or Repair Yard (13:10-15:00) to launch a salvage run aboard Second Thought."
        )
    require_acting_person(
        conn,
        SALVAGE_CAPTAIN_ID,
        sim_time=sim_time,
        required_place_id=place_id,
        must_be_present=True,
        required_office="salvage_captain",
        action_label="fly Second Thought",
    )
    wreck = _resolve_wreck(conn, wreck_query)
    assert_body_available_for_activity(
        conn,
        person_id=player_id,
        activity="salvage_launch",
        duration_minutes=int(wreck.get("transit_hours_one_way", 6)) * 60,
        sim_time=sim_time,
    )
    wid = str(wreck["id"])
    if wid in completed_wreck_ids(conn, player_id):
        raise RefusalError(f"{wreck['name']} has already been stripped.")
    ladder = _player_salvage_ladder(conn, player_id, sim_time)
    if not ladder["crew_ready"]:
        raise RefusalError(
            "Sanaa wants to see your hands first: strip at least one salvage lot at Petra's Repair Yard (or earn a Vacuum Safety Certificate) before flying out."
        )
    req_runs = int(wreck.get("requires_runs_done", 0))
    cert_waives = bool(wreck.get("cert_waives_runs", False))
    if ladder["runs_completed"] < req_runs and not (cert_waives and ladder["has_vacuum_cert"]):
        raise RefusalError(
            f"Sanaa won't take a first-timer straight onto {wreck['name']}; complete one easier run (like The Glass Kettle) or earn your Vacuum Safety Certificate first."
        )
    trow = conn.execute(
        "SELECT status FROM salvage_tickets WHERE player_id = ? AND wreck_id = ? AND status = 'owned'",
        (player_id, wid),
    ).fetchone()
    if trow is not None:
        return wreck, "ticket_holder", TICKET_HOLDER_SHARE_PCT
    if ladder["named_share_ready"]:
        return wreck, "named_share", NAMED_SHARE_PCT
    if wreck.get("spare_hand_eligible", False):
        return wreck, "spare_hand", SPARE_HAND_SHARE_PCT
    raise RefusalError(
        f"You need to buy the salvage ticket for {wreck['name']} at Claims Exchange (or earn a named share with Sanaa) first."
    )


def execute_launch_run(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    player_row: sqlite3.Row,
    wreck_id: str,
    sim_time: str,
    advance_fn: Any,
) -> dict[str, Any]:
    wreck, role, share_pct = validate_launch_run(conn, player_row, wreck_id, sim_time)
    player_id = str(player_row["id"])
    transit_h = int(wreck.get("transit_hours_one_way", 6))
    prev_lid = _max_player_ledger_id(conn, player_id)
    # Leaving Ceres aboard Second Thought pauses station bunk/living ticks & conflicting appointments.
    dispatch_open_things(
        conn,
        event_log,
        transition="departure",
        person_id=player_id,
        sim_time=sim_time,
        reason="salvage_launch",
        context={"ship_id": SALVAGE_SHIP_ID},
        names=("lodging_and_living", "promises"),
    )
    advance_fn(add_duration(sim_time, minutes=transit_h * 60), reason=f"salvage_transit_out:{wreck['id']}")
    after_time = get_meta(conn, "current_time") or add_duration(sim_time, minutes=transit_h * 60)
    step_ledger = _ledger_changes_since(conn, player_id, prev_lid)
    run_id = f"srun:{player_id}:{wreck['id']}:{after_time}"
    event_log.append(
        sim_time=after_time,
        event_type="salvage_run_launched",
        actor_id=player_id,
        location_id=str(player_row["location_id"]),
        visibility="public",
        payload={
            "run_id": run_id,
            "player_id": player_id,
            "wreck_id": wreck["id"],
            "wreck_name": wreck["name"],
            "captain_id": SALVAGE_CAPTAIN_ID,
            "role": role,
            "share_pct": share_pct,
            "transit_hours": transit_h,
        },
    )
    return {
        "run": active_run_view(conn, player_id, after_time),
        "transit_hours": transit_h,
        "time": after_time,
        "balance": account_balance(conn, player_id),
        "ledger_changes_during_step": step_ledger,
        "arrival_note": (
            f"Second Thought matches drift beside {wreck['name']} ({wreck['vessel_type']}) after a {transit_h}-hour burn. "
            "Sanaa locks the magnetic grapple onto the spine and checks your tether. "
            "You can inspect compartments before cutting, work them fast or carefully, or call the run early at any time."
        ),
    }


def _resolve_compartment(wreck: dict[str, Any], comp_query: str) -> dict[str, Any]:
    q = (comp_query or "").strip().lower()
    comps = wreck.get("compartments") or []
    for c in comps:
        if str(c["id"]).lower() == q:
            return c
    matches = [c for c in comps if q and (q in str(c["id"]).lower() or q in str(c.get("name", "")).lower())]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise RefusalError(f"Ambiguous compartment '{comp_query}': {', '.join(m['id'] for m in matches)}")
    raise RefusalError(f"Unknown compartment '{comp_query}' on {wreck['name']}.")


def execute_inspect_compartment(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    player_row: sqlite3.Row,
    comp_query: str,
    sim_time: str,
    advance_fn: Any,
) -> dict[str, Any]:
    player_id = str(player_row["id"])
    run = active_salvage_run(conn, player_id)
    if run is None:
        raise RefusalError("You are not currently out on a salvage wreck.")
    wreck = _wrecks_map(conn)[str(run["wreck_id"])]
    comp = _resolve_compartment(wreck, comp_query)
    cid = str(comp["id"])
    mins = int(comp.get("inspect_minutes", 20))
    prev_lid = _max_player_ledger_id(conn, player_id)
    advance_fn(add_duration(sim_time, minutes=mins), reason=f"salvage_inspect:{cid}")
    after_time = get_meta(conn, "current_time") or add_duration(sim_time, minutes=mins)
    step_ledger = _ledger_changes_since(conn, player_id, prev_lid)

    sk_id = str(comp.get("inspect_skill") or "hull-and-seals")
    rk = effective_skill_rank(conn, player_id, sk_id, after_time)
    is_skilled = RANK_ORDER.get(rk, 0) >= RANK_ORDER["hand"]
    notes = str(comp["inspect_skilled"]) if (is_skilled and comp.get("inspect_skilled")) else str(comp.get("inspect_basic") or "")
    hazard = comp.get("hazard")
    hazard_tell = str(hazard["tell"]) if isinstance(hazard, dict) and hazard.get("tell") else ""

    record_skill_practice(
        conn,
        event_log,
        person_id=player_id,
        skill_id=sk_id,
        difficulty=2,
        hours=mins / 60.0,
        sim_time=after_time,
        location_id=str(player_row["location_id"]),
        source="salvage_inspect",
    )

    event_log.append(
        sim_time=after_time,
        event_type="salvage_compartment_inspected",
        actor_id=player_id,
        location_id=str(player_row["location_id"]),
        visibility="public",
        payload={
            "run_id": str(run["id"]),
            "player_id": player_id,
            "wreck_id": wreck["id"],
            "compartment_id": cid,
            "compartment_name": comp["name"],
            "minutes": mins,
            "hazard_tell": hazard_tell,
        },
    )
    out: dict[str, Any] = {
        "compartment_id": cid,
        "compartment_name": comp["name"],
        "minutes": mins,
        "time": after_time,
        "notes": notes,
        "balance": account_balance(conn, player_id),
        "ledger_changes_during_step": step_ledger,
        "run": active_run_view(conn, player_id, after_time),
    }
    if hazard_tell:
        out["hazard_spotted"] = hazard_tell
    return out


def validate_work_compartment(
    conn: sqlite3.Connection,
    player_row: sqlite3.Row,
    comp_query: str,
    mode: str,
) -> tuple[sqlite3.Row, dict[str, Any], dict[str, Any], str, str | None]:
    player_id = str(player_row["id"])
    run = active_salvage_run(conn, player_id)
    if run is None:
        raise RefusalError("You are not currently out on a salvage wreck.")
    wreck = _wrecks_map(conn)[str(run["wreck_id"])]
    comp = _resolve_compartment(wreck, comp_query)
    cid = str(comp["id"])
    worked = dict(json.loads(run["worked_json"] or "{}"))
    if cid in worked:
        raise RefusalError(f"You already worked {comp['name']}.")
    mode_norm = "fast" if str(mode or "careful").strip().lower() in ("fast", "quick", "greedy", "rush") else "careful"
    warnings = dict(json.loads(run["warnings_json"] or "{}"))
    notice: str | None = None
    hazard = comp.get("hazard")
    if mode_norm == "fast" and isinstance(hazard, dict) and comp.get("greedy", {}).get("triggers_hazard"):
        if cid in warnings or bool(run["suit_damaged"]):
            notice = (
                f"LETHAL DANGER: {warnings.get(cid) or 'Your suit is already damaged and this bay is uninspected.'} "
                "Cutting hot here risks fatal suit breach / death."
            )
    return run, wreck, comp, mode_norm, notice


def execute_work_compartment(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    player_row: sqlite3.Row,
    comp_id: str,
    mode: str,
    sim_time: str,
    advance_fn: Any,
    kill_player_fn: Any,
) -> dict[str, Any]:
    run, wreck, comp, mode_norm, _ = validate_work_compartment(conn, player_row, comp_id, mode)
    player_id = str(player_row["id"])
    cid = str(comp["id"])
    act_cfg = comp["careful"] if mode_norm == "careful" else comp["greedy"]
    mins = int(act_cfg.get("minutes", 45))
    prev_lid = _max_player_ledger_id(conn, player_id)
    advance_fn(add_duration(sim_time, minutes=mins), reason=f"salvage_work:{cid}:{mode_norm}")
    after_time = get_meta(conn, "current_time") or add_duration(sim_time, minutes=mins)
    step_ledger = _ledger_changes_since(conn, player_id, prev_lid)

    inspected = set(json.loads(run["inspected_json"] or "[]"))
    was_inspected = cid in inspected
    warnings = dict(json.loads(run["warnings_json"] or "{}"))
    already_warned = cid in warnings
    already_damaged = bool(run["suit_damaged"])
    hazard = comp.get("hazard")
    has_hazard = isinstance(hazard, dict)
    fast_triggers = bool(mode_norm == "fast" and act_cfg.get("triggers_hazard") and has_hazard)
    blind_careful_triggers = bool(mode_norm == "careful" and not was_inspected and has_hazard)
    triggers_hazard = fast_triggers or blind_careful_triggers

    # Fair danger: lethal ONLY if player ignored an explicit spotted hazard warning OR pushed a fast hazard while already suit-damaged!
    if fast_triggers and bool(hazard.get("lethal_if_ignored", False)) and (already_warned or already_damaged):
        lethal_text = str(hazard.get("lethal_result") or "A catastrophic hull blowback breaches your suit.")
        event_log.append(
            sim_time=after_time,
            event_type="salvage_compartment_worked",
            actor_id=player_id,
            location_id=str(player_row["location_id"]),
            visibility="public",
            payload={
                "run_id": str(run["id"]),
                "player_id": player_id,
                "wreck_id": wreck["id"],
                "compartment_id": cid,
                "mode": mode_norm,
                "value_gained": 0,
                "water_tonnes": 0,
                "damage_scrip": 0,
                "hazard_triggered": True,
                "hazard_tell": str(hazard.get("tell") or ""),
                "fatal": True,
            },
        )
        event_log.append(
            sim_time=after_time,
            event_type="salvage_run_completed",
            actor_id=player_id,
            location_id=str(player_row["location_id"]),
            visibility="public",
            payload={
                "run_id": str(run["id"]),
                "player_id": player_id,
                "wreck_id": wreck["id"],
                "status": "aborted_fatal",
                "summary": lethal_text,
            },
        )
        kill_player_fn(
            player_id=player_id,
            cause=f"Salvage suit breach on {wreck['name']} ({hazard['id']})",
            sim_time=after_time,
        )
        return {
            "fatal": True,
            "summary": lethal_text,
            "time": after_time,
        }

    sk_id = str(act_cfg.get("skill") or "hull-and-seals")
    rk = effective_skill_rank(conn, player_id, sk_id, after_time)
    is_skilled = RANK_ORDER.get(rk, 0) >= RANK_ORDER["hand"]

    damage_scrip = 0
    hazard_tell = ""
    if triggers_hazard:
        base_frac = float(hazard.get("blind_loot_fraction", 0.25))
        if blind_careful_triggers:
            # Going slowly without looking first still walks into an unspotted hazard:
            # non-lethal blowback, damaged suit, lost water, and less than half the haul.
            frac = min(0.45, max(base_frac, 0.4))
            val_gained = int(round(int(act_cfg.get("base_value", 0)) * frac))
            water_t = 0
            damage_scrip = max(15, int(round(int(hazard.get("blind_damage_scrip", 90)) * 0.7)))
            hazard_tell = str(hazard.get("tell") or "")
            raw_res = str(hazard.get("blind_result") or act_cfg.get("summary") or "")
            summary_text = (
                f"Working blind without inspecting first, moving slowly did not keep you clear of an unspotted hazard: {raw_res}"
            )
            tdelta = int(round(int(hazard.get("blind_trust_delta", -10)) * 0.6))
        else:
            val_gained = int(round(int(act_cfg.get("base_value", 0)) * base_frac))
            water_t = 0
            damage_scrip = int(hazard.get("blind_damage_scrip", 90))
            hazard_tell = str(hazard.get("tell") or "")
            summary_text = str(hazard.get("blind_result") or act_cfg.get("summary") or "")
            tdelta = int(hazard.get("blind_trust_delta", -10))
        if tdelta != 0:
            change_trust(
                conn,
                event_log,
                sim_time=after_time,
                npc_id=SALVAGE_CAPTAIN_ID,
                target_id=player_id,
                delta=tdelta,
                note=f"salvage_hazard:{wreck['id']}:{cid}",
                location_id=str(player_row["location_id"]),
                source="salvage_hazard",
            )
    else:
        val_gained = int(act_cfg.get("base_value", 0))
        if is_skilled and mode_norm == "careful" and val_gained > 0:
            val_gained = int(round(val_gained * 1.15))
        water_t = int(act_cfg.get("water_tonnes", 0))
        summary_text = str(act_cfg.get("summary") or "")
        if is_skilled and act_cfg.get("skilled_notice"):
            summary_text = f"{summary_text} {act_cfg['skilled_notice']}"
        if mode_norm == "careful":
            change_trust(
                conn,
                event_log,
                sim_time=after_time,
                npc_id=SALVAGE_CAPTAIN_ID,
                target_id=player_id,
                delta=3,
                note=f"salvage_careful:{wreck['id']}:{cid}",
                location_id=str(player_row["location_id"]),
                source="salvage_careful",
            )

    sk_res = record_skill_practice(
        conn,
        event_log,
        person_id=player_id,
        skill_id=sk_id,
        difficulty=int(act_cfg.get("difficulty", 2)),
        hours=mins / 60.0,
        sim_time=after_time,
        location_id=str(player_row["location_id"]),
        source="salvage_wreck",
    )

    hf = comp.get("hidden_find")
    discovered_find_id = str(hf["id"]) if isinstance(hf, dict) and hf.get("id") else None

    event_log.append(
        sim_time=after_time,
        event_type="salvage_compartment_worked",
        actor_id=player_id,
        location_id=str(player_row["location_id"]),
        visibility="public",
        payload={
            "run_id": str(run["id"]),
            "player_id": player_id,
            "wreck_id": wreck["id"],
            "compartment_id": cid,
            "compartment_name": comp["name"],
            "mode": mode_norm,
            "minutes": mins,
            "value_gained": val_gained,
            "water_tonnes": water_t,
            "damage_scrip": damage_scrip,
            "hazard_triggered": triggers_hazard,
            "hazard_tell": hazard_tell,
            "discovered_find_id": discovered_find_id,
        },
    )

    cur_bal = account_balance(conn, player_id)
    tally_note = (
        f"Added +{val_gained} scrip gross hardware"
        + (f" and +{water_t}t water" if water_t > 0 else "")
        + " to the ship's salvage tally (settled on return to Ceres; 0 scrip charged now)."
        + (
            f" Suit/clinic repair bill owed on docking: {damage_scrip} scrip (not charged yet)."
            if damage_scrip > 0
            else ""
        )
    )
    out: dict[str, Any] = {
        "compartment_id": cid,
        "compartment_name": comp["name"],
        "mode": mode_norm,
        "minutes": mins,
        "value_gained_scrip": val_gained,
        "water_tonnes": water_t,
        "hazard_triggered": triggers_hazard,
        "damage_bill_scrip": damage_scrip,
        "charged_now_scrip": 0,
        "damage_owed_on_return_scrip": damage_scrip,
        "settlement_status": "tally_only_settled_on_return",
        "haul_tally_note": tally_note,
        "balance": cur_bal,
        "ledger_changes_during_step": step_ledger,
        "summary": summary_text,
        "skill": {
            "id": sk_id,
            "rank": sk_res.get("rank"),
            "ranked_up": bool(sk_res.get("ranked_up")),
        },
        "time": after_time,
        "run": active_run_view(conn, player_id, after_time),
    }
    if discovered_find_id and isinstance(hf, dict):
        out["discovered_find"] = {
            "id": discovered_find_id,
            "title": str(hf.get("title") or discovered_find_id),
            "discovered_text": str(hf.get("discovered_text") or ""),
            "choices": [
                {"id": str(ch["id"]), "label": str(ch["label"]), "kind": str(ch.get("kind") or "")}
                for ch in (hf.get("choices") or [])
            ],
        }
    return out


def validate_decide_find(
    conn: sqlite3.Connection,
    player_row: sqlite3.Row,
    find_query: str,
    choice_query: str,
) -> tuple[sqlite3.Row, dict[str, Any], dict[str, Any], dict[str, Any]]:
    player_id = str(player_row["id"])
    run = active_salvage_run(conn, player_id)
    if run is None:
        raise RefusalError("No active salvage run with a pending find.")
    wreck = _wrecks_map(conn)[str(run["wreck_id"])]
    findings = dict(json.loads(run["findings_json"] or "{}"))
    fq = (find_query or "").strip().lower()
    matched_hf: dict[str, Any] | None = None
    for comp in wreck.get("compartments") or []:
        hf = comp.get("hidden_find")
        if not isinstance(hf, dict) or not hf.get("id"):
            continue
        fid = str(hf["id"])
        if fid not in findings:
            continue
        if fq == fid.lower() or fq in fid.lower() or fq in str(hf.get("title", "")).lower():
            matched_hf = hf
            break
    if matched_hf is None:
        raise RefusalError(f"No discovered salvage find matching '{find_query}'.")
    fid = str(matched_hf["id"])
    if findings[fid].get("status") == "resolved":
        raise RefusalError(f"You already decided what to do with '{matched_hf['title']}'.")
    cq = (choice_query or "").strip().lower()
    chosen: dict[str, Any] | None = None
    for ch in matched_hf.get("choices") or []:
        if cq == str(ch["id"]).lower() or cq == str(ch.get("kind", "")).lower() or cq in str(ch["id"]).lower() or cq in str(ch["label"]).lower():
            chosen = ch
            break
    if chosen is None:
        opts = ", ".join(str(ch["id"]) for ch in (matched_hf.get("choices") or []))
        raise RefusalError(f"Unknown choice '{choice_query}'; options: {opts}")
    return run, wreck, matched_hf, chosen


def execute_decide_find(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    player_row: sqlite3.Row,
    find_id: str,
    choice_id: str,
    sim_time: str,
) -> dict[str, Any]:
    run, wreck, hf, ch = validate_decide_find(conn, player_row, find_id, choice_id)
    player_id = str(player_row["id"])
    payout = int(ch.get("payout_scrip", 0))
    record_note = str(ch.get("record_note") or "")
    clean_choice_summary = sanitize_official_prose(conn, str(ch.get("summary") or ""), sim_time=sim_time)
    event_log.append(
        sim_time=sim_time,
        event_type="salvage_find_resolved",
        actor_id=player_id,
        location_id=str(player_row["location_id"]),
        visibility="public",
        payload={
            "run_id": str(run["id"]),
            "player_id": player_id,
            "wreck_id": wreck["id"],
            "find_id": str(hf["id"]),
            "choice_id": str(ch["id"]),
            "choice_kind": str(ch.get("kind") or ""),
            "payout_scrip": payout,
            "record_note": record_note,
            "trust_deltas": dict(ch.get("trust_deltas") or {}),
            "summary": clean_choice_summary,
        },
    )
    return {
        "find_id": str(hf["id"]),
        "choice_id": str(ch["id"]),
        "choice_kind": str(ch.get("kind") or ""),
        "settled_on_return_scrip": payout,
        "summary": clean_choice_summary,
        "run": active_run_view(conn, player_id, sim_time),
    }


def execute_return_from_wreck(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    player_row: sqlite3.Row,
    sim_time: str,
    advance_fn: Any,
) -> dict[str, Any]:
    player_id = str(player_row["id"])
    run = active_salvage_run(conn, player_id)
    if run is None:
        raise RefusalError("You are not currently out on a salvage run.")
    wreck = _wrecks_map(conn)[str(run["wreck_id"])]
    findings = dict(json.loads(run["findings_json"] or "{}"))
    unresolved = [fid for fid, st in findings.items() if isinstance(st, dict) and st.get("status") != "resolved"]
    if unresolved:
        raise RefusalError(
            f"Decide what to do with your discovered find ({', '.join(unresolved)}) before heading back to Ceres."
        )

    transit_h = int(wreck.get("transit_hours_one_way", 6))
    prev_lid = _max_player_ledger_id(conn, player_id)
    advance_fn(add_duration(sim_time, minutes=transit_h * 60), reason=f"salvage_transit_back:{wreck['id']}")
    after_time = get_meta(conn, "current_time") or add_duration(sim_time, minutes=transit_h * 60)
    step_ledger = _ledger_changes_since(conn, player_id, prev_lid)

    est = compute_salvage_settlement(conn, run, after_time)
    hw_val = est["hardware_scrip"]
    water_t = est["water_tonnes"]
    water_rate = est["water_price_scrip_per_t"]
    gross_haul = est["gross_haul_scrip"]
    did_work = est["did_work"]
    share_pct = est["share_pct"]
    player_haul_share = est["player_share_scrip"]
    stipend = est["stipend_scrip"]
    sanaa_share = est["sanaa_share_scrip"]

    # Settle haul shares via pay_or_charge gateway (routes deceased captain share cleanly to estate)
    captain_alive, _ = resolve_acting_official(
        conn, SALVAGE_CAPTAIN_ID, office_title="Second Thought", require_on_station=False
    )
    settlement_actor = SALVAGE_CAPTAIN_ID if captain_alive else "system"
    total_haul_pay = est["player_haul_pay"]
    if total_haul_pay > 0:
        pay_or_charge(
            conn,
            event_log,
            sim_time=after_time,
            from_account="external:cargo-settlement",
            to_account=player_id,
            amount=total_haul_pay,
            description=f"Salvage haul share ({share_pct}% + {stipend} stipend) from {wreck['name']}",
            entry_type="salvage_settlement",
            actor_id=settlement_actor,
            location_id=SALVAGE_BERTH_PLACE_ID,
        )
    if sanaa_share > 0:
        pay_or_charge(
            conn,
            event_log,
            sim_time=after_time,
            from_account="external:cargo-settlement",
            to_account=SALVAGE_CAPTAIN_ID,
            amount=sanaa_share,
            description=f"Second Thought salvage share from {wreck['name']}",
            entry_type="salvage_settlement",
            actor_id=settlement_actor,
            location_id=SALVAGE_BERTH_PLACE_ID,
            route_dead_payee=True,
        )

    # Settle resolved find payouts & trust/record effects now that we are back at Ceres
    find_settlements: list[dict[str, Any]] = []
    frows = conn.execute(
        "SELECT * FROM salvage_findings WHERE player_id = ? AND wreck_id = ? ORDER BY event_seq ASC",
        (player_id, wreck["id"]),
    ).fetchall()
    comp_finds = {
        str(c["hidden_find"]["id"]): c["hidden_find"]
        for c in (wreck.get("compartments") or [])
        if isinstance(c.get("hidden_find"), dict) and c["hidden_find"].get("id")
    }
    for fr in frows:
        fid = str(fr["find_id"])
        cid = str(fr["choice_id"])
        payout = int(fr["payout_scrip"] or 0)
        if payout > 0:
            pay_or_charge(
                conn,
                event_log,
                sim_time=after_time,
                from_account="external:cargo-settlement",
                to_account=player_id,
                amount=payout,
                description=f"Salvage find settlement ({wreck['name']}: {cid})",
                entry_type="salvage_settlement",
                actor_id=player_id,
                location_id=SALVAGE_EXCHANGE_PLACE_ID,
            )
        hf = comp_finds.get(fid) or {}
        ch_def = next((x for x in (hf.get("choices") or []) if str(x.get("id")) == cid), {})
        delayed_grant = ch_def.get("delayed_insurer_grant")
        if payout == 0 and isinstance(delayed_grant, dict) and int(delayed_grant.get("amount_scrip") or 0) > 0:
            delay_h = max(24, int(delayed_grant.get("delay_hours") or 72))
            due_iso = add_duration(after_time, minutes=delay_h * 60)
            grant_due_id = f"salvage_grant:{player_id}:{wreck['id']}:{fid}:{cid}"
            schedule_due_event(
                event_log,
                due_id=grant_due_id,
                due_time=due_iso,
                kind="salvage_post_return_grant",
                priority=PRIORITY_OBLIGATION,
                sim_time=after_time,
                payload={
                    "due_id": grant_due_id,
                    "player_id": player_id,
                    "wreck_id": wreck["id"],
                    "find_id": fid,
                    "choice_id": cid,
                    "amount_scrip": int(delayed_grant["amount_scrip"]),
                    "description": str(
                        delayed_grant.get("description")
                        or f"Independent insurer/family reimbursement ({wreck['name']})"
                    ),
                },
            )
        for target_npc, tdelta in (ch_def.get("trust_deltas") or {}).items():
            td = int(tdelta)
            if td != 0:
                change_trust(
                    conn,
                    event_log,
                    sim_time=after_time,
                    npc_id=str(target_npc),
                    target_id=player_id,
                    delta=td,
                    note=f"salvage_find:{wreck['id']}:{cid}",
                    location_id=SALVAGE_EXCHANGE_PLACE_ID,
                    source="salvage_find",
                )
        find_settlements.append({
            "find_id": fid,
            "choice_id": cid,
            "choice_kind": str(fr["choice_kind"]),
            "payout_scrip": payout,
            "summary": sanitize_official_prose(conn, str(ch_def.get("summary") or ""), sim_time=after_time),
            "record_note": str(fr["record_note"] or ""),
        })

    # If Marigold Seven's probate cabin was left sealed, reward clean chain of custody!
    worked = dict(json.loads(run["worked_json"] or "{}"))
    probate_note = ""
    if wreck["id"] == "marigold-seven" and "cabin-bulkhead" not in worked and len(worked) > 0:
        change_trust(
            conn,
            event_log,
            sim_time=after_time,
            npc_id="naomi-keller",
            target_id=player_id,
            delta=6,
            note="salvage_probate_honoured:marigold-seven",
            location_id=SALVAGE_EXCHANGE_PLACE_ID,
            source="salvage_probate",
        )
        _naomi_ok, naomi_actor_label = resolve_acting_official(
            conn,
            "naomi-keller",
            office_title="Claims Exchange",
            sim_time=after_time,
        )
        probate_note = f"You honoured the probate order and left the cabin seal untouched; {naomi_actor_label} logs a clean chain of custody."

    # Settle suit/clinic damage bill (capped at player's balance so balance never goes negative)
    damage_bill = int(run["damage_scrip"] or 0)
    damage_paid = 0
    if damage_bill > 0:
        cur_bal = account_balance(conn, player_id)
        damage_paid = min(damage_bill, max(0, cur_bal))
        if damage_paid > 0:
            pay_or_charge(
                conn,
                event_log,
                sim_time=after_time,
                from_account=player_id,
                to_account="civic:treasury",
                amount=damage_paid,
                description=f"Suit patch & clinic treatment after salvage hazard on {wreck['name']}",
                entry_type="medical",
                actor_id=player_id,
                location_id=SALVAGE_BERTH_PLACE_ID,
            )

    # Clean run warms Sanaa's trust if no hazard blowback occurred
    if not bool(run["suit_damaged"]) and gross_haul > 0:
        change_trust(
            conn,
            event_log,
            sim_time=after_time,
            npc_id=SALVAGE_CAPTAIN_ID,
            target_id=player_id,
            delta=6,
            note=f"salvage_clean_return:{wreck['id']}",
            location_id=SALVAGE_BERTH_PLACE_ID,
            source="salvage_clean_return",
        )

    # Dock back at North Berths if not already there
    if str(player_row["location_id"]) != SALVAGE_BERTH_PLACE_ID:
        event_log.append(
            sim_time=after_time,
            event_type="person_moved",
            actor_id=player_id,
            location_id=SALVAGE_BERTH_PLACE_ID,
            visibility="public",
            payload={
                "person_id": player_id,
                "from_place_id": str(player_row["location_id"]),
                "to_place_id": SALVAGE_BERTH_PLACE_ID,
                "minutes": 0,
            },
        )

    if not did_work:
        summary_parts = [
            f"Second Thought docks at North Berths from {wreck['name']}.",
            "No compartments were worked and nothing was hauled; no share or stipend was paid.",
        ]
    else:
        summary_parts = [
            f"Second Thought docks at North Berths from {wreck['name']}.",
            f"Gross haul: {gross_haul} scrip ({hw_val} hardware + {water_t}t water at {water_rate} scrip/t).",
            f"Bunkering: 0 scrip (covered by Second Thought). Your share ({share_pct}%{f' + {stipend} stipend' if stipend else ''}): {total_haul_pay} scrip.",
        ]
    if damage_paid > 0:
        summary_parts.append(f"Suit repair & clinic patch cost {damage_paid} scrip.")
    if probate_note:
        summary_parts.append(probate_note)
    summary_text = " ".join(summary_parts)

    run_status = "completed" if did_work else "returned_empty"
    event_log.append(
        sim_time=after_time,
        event_type="salvage_run_completed",
        actor_id=player_id,
        location_id=SALVAGE_BERTH_PLACE_ID,
        visibility="public",
        payload={
            "run_id": str(run["id"]),
            "player_id": player_id,
            "wreck_id": wreck["id"],
            "wreck_name": wreck["name"],
            "status": run_status,
            "gross_haul": gross_haul,
            "player_haul_pay": total_haul_pay,
            "sanaa_share": sanaa_share,
            "damage_paid": damage_paid,
            "summary": summary_text,
        },
    )
    # Back on Ceres: resume daily bunk and living-cost ticks cleanly.
    dispatch_open_things(
        conn,
        event_log,
        transition="return",
        person_id=player_id,
        sim_time=after_time,
        reason="salvage_return",
        context={"ship_id": SALVAGE_SHIP_ID, "is_player": True},
        names=("lodging_and_living",),
    )

    return {
        "wreck_id": wreck["id"],
        "wreck_name": wreck["name"],
        "transit_hours": transit_h,
        "time": after_time,
        "place": SALVAGE_BERTH_PLACE_ID,
        "gross_haul_scrip": gross_haul,
        "hardware_scrip": hw_val,
        "water_tonnes": water_t,
        "water_price_scrip_per_t": water_rate,
        "bunkering_deduction_scrip": 0,
        "player_haul_pay": total_haul_pay,
        "sanaa_share": sanaa_share,
        "find_settlements": find_settlements,
        "damage_paid_scrip": damage_paid,
        "probate_note": probate_note,
        "balance": account_balance(conn, player_id),
        "ledger_changes_during_step": step_ledger,
        "summary": summary_text,
    }


def handle_due_event_salvage_post_return_grant(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    payload: dict[str, Any],
    sim_time: str,
) -> None:
    """Process an independent delayed insurer/family settlement through the money/estate gateway.

    If the player died before maturity, pays the linked estate receivable obligation (settling unpaid
    estate creditors first, then probate hold / living heir / public auction) and finalises the estate.
    """
    from methuselah.obligations import finalize_estate_if_closed, pay_obligation

    pid = str(payload.get("player_id") or "")
    amt = int(payload.get("amount_scrip") or 0)
    if not pid or amt <= 0:
        return
    prow = conn.execute("SELECT status FROM people WHERE id = ?", (pid,)).fetchone()
    if prow is None:
        return
    desc = str(payload.get("description") or "Independent salvage filing reimbursement")
    due_id = str(
        payload.get("due_id")
        or f"salvage_grant:{pid}:{payload.get('wreck_id')}:{payload.get('find_id')}:{payload.get('choice_id')}"
    )
    obl_id = f"obl:{due_id}"
    open_obl = conn.execute(
        "SELECT id FROM obligations WHERE id = ? AND status = 'open'",
        (obl_id,),
    ).fetchone()
    if open_obl is not None:
        pay_obligation(
            conn,
            event_log,
            sim_time=sim_time,
            obligation_id=obl_id,
            description=desc,
            entry_type="salvage_insurer_grant",
            actor_id="system",
            location_id=SALVAGE_EXCHANGE_PLACE_ID,
        )
    else:
        pay_or_charge(
            conn,
            event_log,
            sim_time=sim_time,
            from_account="external:cargo-settlement",
            to_account=pid,
            amount=amt,
            description=desc,
            entry_type="salvage_insurer_grant",
            actor_id="system",
            location_id=SALVAGE_EXCHANGE_PLACE_ID,
            route_dead_payee=True,
        )
    if str(prow["status"]) != "alive":
        finalize_estate_if_closed(conn, event_log, sim_time=sim_time, person_id=pid)
