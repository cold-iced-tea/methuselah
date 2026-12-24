"""Seventeenth additions Point 1: Public facts move.

When something true becomes known to someone whose business it is, the public
record follows with realistic elapsed time, contestation, and persistence:
  - Patient Margin (and recast equivalent): showing the pre-voyage dock-air
    inspection, deferred yard quote, or vacuum leak to the Port Office inspector,
    applicant, captain, yard fitter, or exchange clerk moves the Port Office page,
    the berth board (dropping "clean"), the posted wage, whether the applicant
    signs, the captain's public answer/rebuttal, the yard standby slate, and the
    bank/exchange credit line.
  - Drifting Claim Sale (Kestrel-4 or recast): showing the 12-year orbital drift
    or silent rig telemetry moves the Claims Exchange prospectus board (posting
    the drift cutoff, bank ore discount, seller, and asking price), repricing,
    and escrow review status.
  - Altered Death Record (Civic Registry or recast): showing the timestamp
    inquiry, altered date, or clinic witness moves the Civic Registry public
    docket and places an administrative hold notice on the estate file.

Sealed-secret invariant:
  A public record moves ONLY on facts the player already knows and has shown or
  filed publicly (or on public world transitions). Nothing here ever reads or
  discloses an unlearned hidden fact, and the storyteller learns of a change
  only when it can be seen on a board, in a filing, in recap, or in talk.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from methuselah.clock import add_duration
from methuselah.events import EventLog
from methuselah.gateways import resolve_acting_official
from methuselah.knowledge import get_attribute, person_knows
from methuselah.operations import RefusalError, grant_claim
from methuselah.queue import PRIORITY_SCHEDULE, cancel_due_event, schedule_due_event
from methuselah.refs import person_ref_token
from methuselah.visibility import (
    latest_belief_for_relay,
    met_person_ids,
    player_visible_fact_lookup,
    validate_live_interaction,
)
from methuselah.world import get_meta


PUBLIC_RECORD_KEY = "public_record_state"
CONTRADICTION_KEY_PREFIX = "contradiction_seen:"


def register_record_handlers(event_log: EventLog) -> None:
    """Register event projector for public record state & posted berth wage updates."""
    event_log.register("public_record_updated", _apply_public_record_updated)


def _apply_public_record_updated(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    """Project public_record_updated events onto derived tables (jobs wage & attributes)."""
    p = event["payload"]
    sit_id = str(p.get("situation_id") or "")
    state = p.get("state")
    if sit_id and isinstance(state, dict):
        conn.execute(
            """
            INSERT OR REPLACE INTO attributes (subject_id, key, value_json, updated_event_seq)
            VALUES (?, ?, ?, ?)
            """,
            (f"public_record:{sit_id}", PUBLIC_RECORD_KEY, json.dumps(state, sort_keys=True), event["seq"]),
        )
    # If the public record moved an open ship berth wage, mirror it cleanly in `jobs.pay` and `jobs.notes`.
    job_id = str(p.get("update_job_id") or "")
    new_pay = p.get("update_job_pay")
    new_notes = p.get("update_job_notes")
    if job_id and isinstance(new_pay, int) and new_pay > 0:
        row = conn.execute("SELECT id, status, notes FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if row is not None and row["status"] == "open":
            notes_val = str(new_notes) if new_notes is not None else str(row["notes"] or "")
            conn.execute(
                "UPDATE jobs SET pay = ?, notes = ? WHERE id = ?",
                (new_pay, notes_val, job_id),
            )
    elif job_id and new_notes is not None:
        row = conn.execute("SELECT id, status FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if row is not None and row["status"] == "open":
            conn.execute(
                "UPDATE jobs SET notes = ? WHERE id = ?",
                (str(new_notes), job_id),
            )


def _load_record_state(conn: sqlite3.Connection, situation_id: str) -> dict[str, Any]:
    raw = get_attribute(conn, f"public_record:{situation_id}", PUBLIC_RECORD_KEY, None)
    if isinstance(raw, dict):
        return dict(raw)
    return {}


def _save_record_state(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    situation_id: str,
    state: dict[str, Any],
    sim_time: str,
    actor_id: str = "system",
    location_id: str | None = None,
    update_job_id: str | None = None,
    update_job_pay: int | None = None,
    update_job_notes: str | None = None,
) -> None:
    payload: dict[str, Any] = {
        "situation_id": situation_id,
        "state": state,
    }
    if update_job_id:
        payload["update_job_id"] = update_job_id
    if update_job_pay is not None:
        payload["update_job_pay"] = int(update_job_pay)
    if update_job_notes is not None:
        payload["update_job_notes"] = str(update_job_notes)
    event_log.append(
        sim_time=sim_time,
        event_type="public_record_updated",
        actor_id=actor_id,
        location_id=location_id,
        visibility="public",
        payload=payload,
    )


def _record_contradiction_seen(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    situation_id: str,
    sit_kind: str,
    facts_seen: list[str],
    summary: str,
    sim_time: str,
    location_id: str | None = None,
) -> None:
    key = f"{CONTRADICTION_KEY_PREFIX}{situation_id}"
    cur = get_attribute(conn, person_id, key, None)
    data = dict(cur) if isinstance(cur, dict) else {"situation_id": situation_id, "kind": sit_kind, "facts": [], "summaries": []}
    existing_facts = list(data.get("facts") or [])
    for f in facts_seen:
        if f and f not in existing_facts:
            existing_facts.append(f)
    existing_sums = list(data.get("summaries") or [])
    if summary and summary not in existing_sums:
        existing_sums.append(summary)
    data["facts"] = existing_facts
    data["summaries"] = existing_sums
    data["updated_at"] = sim_time
    event_log.append(
        sim_time=sim_time,
        event_type="attribute_set",
        actor_id="system",
        location_id=location_id,
        visibility="system",
        payload={"subject_id": person_id, "key": key, "value": data},
    )


def get_person_contradictions(conn: sqlite3.Connection, person_id: str) -> list[dict[str, Any]]:
    """Return every contradiction a person has acknowledged so they never revert to stale cards."""
    rows = conn.execute(
        "SELECT key, value_json FROM attributes WHERE subject_id = ? AND key LIKE ?",
        (person_id, f"{CONTRADICTION_KEY_PREFIX}%"),
    ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        try:
            val = json.loads(r["value_json"])
            if isinstance(val, dict):
                out.append(val)
        except (ValueError, TypeError):
            continue
    return out


def _situation_contexts(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT id, template_id, bindings_json, resolved FROM situations ORDER BY id ASC"
    ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        try:
            bindings = json.loads(r["bindings_json"])
        except (ValueError, TypeError):
            continue
        out.append({
            "id": str(r["id"]),
            "template_id": str(r["template_id"]),
            "bindings": bindings,
            "resolved": bool(r["resolved"]),
        })
    return out


def _role_id(bindings: dict[str, Any], role: str) -> str:
    b = bindings.get(role)
    if isinstance(b, dict):
        return str(b.get("id") or "")
    return ""


def _entity_name(conn: sqlite3.Connection, table: str, eid: str) -> str:
    if not eid:
        return ""
    row = conn.execute(f"SELECT name FROM {table} WHERE id = ?", (eid,)).fetchone()
    return str(row["name"]) if row is not None else eid


def _open_berth_job_for_ship(conn: sqlite3.Connection, ship_id: str) -> sqlite3.Row | None:
    if not ship_id:
        return None
    return conn.execute(
        "SELECT * FROM jobs WHERE job_kind = 'berth' AND status = 'open' AND (id LIKE ? OR employer_id = ?) ORDER BY id ASC LIMIT 1",
        (f"{ship_id}-%", ship_id),
    ).fetchone()


def _contra_state_key(sit_id: str, npc_id: str, says: str) -> str:
    import hashlib as _hashlib

    digest = _hashlib.sha256(f"{sit_id}:{npc_id}:{says.strip()}".encode("utf-8")).hexdigest()[:12]
    return f"contra:{sit_id}:{digest}"


def _queue_public_fallout_remark(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    remark_id: str,
    person_id: str,
    sim_time: str,
    place_id: str,
    text: str,
    topics: list[str],
) -> None:
    """Queue a one-time public fallout remark in `thread_remarks` (never duplicates or leaks secrets)."""
    prow = conn.execute("SELECT status FROM people WHERE id = ?", (person_id,)).fetchone()
    if prow is None or str(prow["status"]) != "alive":
        return
    if conn.execute("SELECT 1 FROM thread_remarks WHERE id = ?", (remark_id,)).fetchone() is not None:
        return
    event_log.append(
        sim_time=sim_time,
        event_type="thread_remark_queued",
        actor_id="system",
        location_id=place_id,
        visibility="system",
        payload={
            "remark_id": remark_id,
            "request_id": remark_id,
            "person_id": person_id,
            "target_player_id": None,
            "text": text,
            "topics": topics,
        },
    )


def _emit_public_trace(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    place_id: str,
    channel: str,
    title: str,
    summary: str,
) -> None:
    next_tr = int(get_meta(conn, "next_trace_num", "1") or "1")
    event_log.append(
        sim_time=sim_time,
        event_type="trace_added",
        actor_id="system",
        location_id=place_id,
        visibility="public",
        payload={
            "trace_id": f"trace-{next_tr:04d}",
            "place_id": place_id,
            "channel": channel,
            "visibility": "public",
            "title": title,
            "summary": summary,
            "increment_counter": True,
        },
    )


def _schedule_record_stage(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    situation_id: str,
    stage: str,
    delay_minutes: int,
    extra: dict[str, Any] | None = None,
) -> str:
    due_id = f"pubrec:{situation_id}:{stage}"
    # Avoid duplicating an already-pending or fired stage
    existing = conn.execute("SELECT status FROM due_events WHERE id = ?", (due_id,)).fetchone()
    if existing is not None:
        return due_id
    due_time = add_duration(sim_time, minutes=max(1, int(delay_minutes)))
    payload: dict[str, Any] = {
        "situation_id": situation_id,
        "stage": stage,
    }
    if extra:
        payload.update(extra)
    schedule_due_event(
        event_log,
        sim_time=sim_time,
        due_id=due_id,
        due_time=due_time,
        priority=PRIORITY_SCHEDULE,
        kind="public_record_update",
        payload=payload,
    )
    return due_id


# ---------------------------------------------------------------------------
# Public-fact triggers (called by `show`, `tell`, `talk --act tell`, `act`)
# ---------------------------------------------------------------------------


def on_fact_shown(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    player_id: str,
    recipient_id: str,
    fact_ids: list[str],
    sim_time: str,
    place_id: str,
) -> list[dict[str, Any]]:
    """React when the player shows or tells known fact(s) to someone whose business it is.

    Returns a list of concrete public-record / reaction summaries visible to the player now.
    NEVER reads or exposes any fact not present in `fact_ids` or already public in state.
    """
    if not fact_ids:
        return []
    shown_set = {str(fid) for fid in fact_ids if fid}
    reactions: list[dict[str, Any]] = []

    for sit in _situation_contexts(conn):
        sid = sit["id"]
        tid = sit["template_id"]
        b = sit["bindings"]

        if tid == "leaking-cargo-seal":
            reactions.extend(
                _handle_cargo_seal_shown(
                    conn, event_log,
                    sit_id=sid, bindings=b, player_id=player_id,
                    recipient_id=recipient_id, shown_set=shown_set,
                    sim_time=sim_time, place_id=place_id,
                )
            )
        elif tid == "drifting-claim-sale":
            reactions.extend(
                _handle_claim_sale_shown(
                    conn, event_log,
                    sit_id=sid, bindings=b, player_id=player_id,
                    recipient_id=recipient_id, shown_set=shown_set,
                    sim_time=sim_time, place_id=place_id,
                )
            )
        elif tid == "altered-death-record":
            reactions.extend(
                _handle_death_record_shown(
                    conn, event_log,
                    sit_id=sid, bindings=b, player_id=player_id,
                    recipient_id=recipient_id, shown_set=shown_set,
                    sim_time=sim_time, place_id=place_id,
                )
            )
    return reactions


def on_talk_about_known_facts(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    player_id: str,
    recipient_id: str,
    topic: str,
    sim_time: str,
    place_id: str,
    known_before: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Trigger `on_fact_shown` when the player directly raises a fact they ALREADY knew before speaking.

    Covers natural conversation (`talk --act ask` as well as `--act tell` and `show`), e.g. demanding
    that the Port Office inspector flag a pressurized dock-air inspection the player already pulled,
    or putting the dock-air filing / deferred quote directly to the berth applicant or captain.
    Strictly checks `known_before` (or `person_knows`) so neither unlearned secrets nor facts
    the NPC literally just handed over in this same turn can trigger prematurely.
    """
    tl = (topic or "").lower()
    if not tl.strip():
        return []

    def _already_knew(fid: str) -> bool:
        if not fid:
            return False
        if known_before is not None:
            return fid in known_before
        return person_knows(conn, player_id, fid)

    matched_fids: list[str] = []
    for sit in _situation_contexts(conn):
        tid = sit["template_id"]
        b = sit["bindings"]
        if tid == "leaking-cargo-seal":
            if recipient_id not in (
                _role_id(b, "inspector"),
                _role_id(b, "applicant"),
                _role_id(b, "captain"),
                _role_id(b, "fitter"),
            ) and place_id != "claims-exchange":
                continue
            insp_fid = _role_id(b, "inspection_fact")
            quote_fid = _role_id(b, "quote_fact")
            leak_fid = _role_id(b, "leak_fact")
            if insp_fid and _already_knew(insp_fid) and any(
                w in tl for w in ("flag", "caveat", "dock air", "dock-air", "pressurized", "clean", "vacuum", "filing", "stamp", "verb")
            ):
                matched_fids.append(insp_fid)
            if quote_fid and _already_knew(quote_fid) and any(
                w in tl for w in ("1900", "1,900", "nineteen hundred", "deferred", "chalk", "quote", "gasket", "seal")
            ):
                matched_fids.append(quote_fid)
            if leak_fid and _already_knew(leak_fid) and any(
                w in tl for w in ("leak", "vacuum", "door seal", "failing seal")
            ):
                matched_fids.append(leak_fid)
        elif tid == "drifting-claim-sale":
            if recipient_id not in (_role_id(b, "broker"), _role_id(b, "escrow_clerk"), _role_id(b, "port_clerk")):
                continue
            drift_fid = _role_id(b, "drift_fact")
            lapse_fid = _role_id(b, "lapse_fact")
            if drift_fid and _already_knew(drift_fid) and any(
                w in tl for w in ("drift", "twelve", "12", "prospectus", "defence", "defense", "cutoff", "discount")
            ):
                matched_fids.append(drift_fid)
            if lapse_fid and _already_knew(lapse_fid) and any(
                w in tl for w in ("rig", "silent", "telemetry", "nineteen", "19", "occupation", "escrow")
            ):
                matched_fids.append(lapse_fid)
        elif tid == "altered-death-record":
            if recipient_id not in (_role_id(b, "registrar"), _role_id(b, "oversight"), _role_id(b, "heir")):
                continue
            for role_key, kws in (
                ("note_fact", ("timestamp", "unsigned", "inquiry", "note", "discrepancy", "ledger")),
                ("altered_fact", ("altered", "death date", "ledger", "tamper", "changed date")),
                ("witness_fact", ("intake", "scan", "clinic", "witness", "sunniva")),
            ):
                fid = _role_id(b, role_key)
                if fid and _already_knew(fid) and any(w in tl for w in kws):
                    matched_fids.append(fid)

    if not matched_fids:
        return []
    return on_fact_shown(
        conn,
        event_log,
        player_id=player_id,
        recipient_id=recipient_id,
        fact_ids=matched_fids,
        sim_time=sim_time,
        place_id=place_id,
    )


def _fact_is_public_or_shown(
    conn: sqlite3.Connection,
    fact_id: str | None,
    shown_facts: set[str],
) -> bool:
    """True ONLY if `fact_id` is explicitly public in the facts table OR was shown by the player."""
    if not fact_id:
        return False
    if fact_id in shown_facts:
        return True
    row = conn.execute("SELECT visibility FROM facts WHERE id = ?", (fact_id,)).fetchone()
    return bool(row is not None and str(row["visibility"] or "") == "public")


# Canonical per-situation evidence phrase catalog.
# Every reaction, board posting, public trace, and post-contradiction talk line MUST pull
# fact-specific wording strictly through `EvidenceView` below, so no code path can ever
# name an unshown hidden fact in free text.
_EVIDENCE_CATALOG: dict[str, dict[str, dict[str, str]]] = {
    "leaking-cargo-seal": {
        "inspection_fact": {
            "short": "the pre-voyage dock-air inspection filing",
            "clause": "the Port Office inspection predates the last voyage and was pressurized dock air only, not a vacuum test",
            "board": "last filing predates prior voyage and was conducted pressurized in dock (dock-air check only, no vacuum test on file)",
            "defense": "maintaining the dock-air sign-off satisfied port rules",
        },
        "quote_fact": {
            "short": "the deferred 1,900-scrip yard seal quote",
            "clause": "a 1,900-scrip two-day seal replacement at the Repair Yard was deferred past the run",
            "board": "deferred 1,900-scrip replacement seal quote noted on file",
            "defense": "maintaining he lacks 1,900 scrip free before this run clears",
        },
        "leak_fact": {
            "short": "the reported vacuum pressure readings",
            "clause": "the inner cargo-bay seal leaks in vacuum",
            "board": "reported inner cargo-bay vacuum seal leak logged for review",
            "defense": "disputing the outside pressure readings",
        },
        "tab_fact": {
            "short": "the unpaid crew galley tab",
            "clause": "the crew owes an unpaid galley tab tied to sailing",
            "board": "crew galley credit balance noted",
            "defense": "saying the crew tab clears after the voyage",
        },
    },
    "drifting-claim-sale": {
        "drift_fact": {
            "short": "the twelve-year orbital drift cutoff",
            "clause": "the claim drifts outside Ceres's defence envelope in twelve years, cutting its bankable value",
            "board": "12-year defence-envelope cutoff disclosed; lending banks apply a 35% ore-price discount past year 12",
            "defense": "posting the twelve-year drift addendum on the board",
        },
        "lapse_fact": {
            "short": "the nineteen-day rig telemetry silence",
            "clause": "the automated extraction rig stopped transmitting nineteen days ago",
            "board": "escrow under review pending verification of the 19-day rig telemetry silence",
            "defense": "placing escrow under telemetry review",
        },
        "debt_fact": {
            "short": "the seller's 1,200-scrip note pressure",
            "clause": "the holder owes 1,200 scrip on the claim note and is selling to avoid seizure",
            "board": "seller note-default pressure and 2,400 scrip asking terms disclosed",
            "defense": "noting the seller's asking terms",
        },
        "concession_fact": {
            "short": "the berth concession talks",
            "clause": "a berth concession under discussion could trim patrol reach",
            "board": "patrol-reach concession review noted on file",
            "defense": "noting the concession discussion",
        },
    },
    "altered-death-record": {
        "note_fact": {
            "short": "the unsigned timestamp inquiry",
            "clause": "an unsigned inquiry flagged a mismatched timestamp on an archived death certificate",
            "board": "archived death-record timestamp inquiry logged",
            "defense": "logging a formal timestamp review",
        },
        "altered_fact": {
            "short": "the altered death-certificate date",
            "clause": "a death date in the archived ledger was moved by forty-eight hours",
            "board": "archived death-date discrepancy logged for formal review",
            "defense": "opening a formal review of the archived death date",
        },
        "witness_fact": {
            "short": "the clinic intake scan evidence",
            "clause": "the clinic intake record shows the petitioner asking for the heir by a childhood nickname",
            "board": "clinic intake identity evidence entered on the estate review docket",
            "defense": "logging the clinic intake evidence on the estate docket",
        },
    },
}


class EvidenceView:
    """Fact-gated text builder: emits phrases ONLY for fact roles shown or public."""

    def __init__(self, sit_kind: str, allowed_roles: frozenset[str]) -> None:
        self.sit_kind = sit_kind
        self.allowed_roles = allowed_roles
        self._catalog = _EVIDENCE_CATALOG.get(sit_kind) or {}

    def has(self, role: str) -> bool:
        return role in self.allowed_roles

    def has_any(self, *roles: str) -> bool:
        return any(r in self.allowed_roles for r in roles)

    def join(
        self,
        field: str,
        roles: tuple[str, ...] | None = None,
        *,
        sep: str = " and ",
        default: str = "the submitted paperwork",
    ) -> str:
        order = roles if roles is not None else tuple(self._catalog.keys())
        bits = [
            self._catalog[r][field]
            for r in order
            if r in self.allowed_roles and r in self._catalog and field in self._catalog[r]
        ]
        return sep.join(bits) if bits else default

    def first(
        self,
        field: str,
        roles: tuple[str, ...] | None = None,
        *,
        default: str = "",
    ) -> str:
        order = roles if roles is not None else tuple(self._catalog.keys())
        for r in order:
            if r in self.allowed_roles and r in self._catalog and field in self._catalog[r]:
                return self._catalog[r][field]
        return default


def _evidence_for_facts(
    conn: sqlite3.Connection,
    sit_kind: str,
    bindings: dict[str, Any],
    shown_facts: set[str],
    *,
    include_db_public: bool = True,
) -> EvidenceView:
    """Build an `EvidenceView` containing ONLY roles whose bound fact is in `shown_facts` (or DB-public)."""
    catalog = _EVIDENCE_CATALOG.get(sit_kind) or {}
    allowed: set[str] = set()
    for role in catalog:
        fid = _role_id(bindings, role)
        if not fid:
            continue
        if fid in shown_facts:
            allowed.add(role)
        elif include_db_public and _fact_is_public_or_shown(conn, fid, shown_facts):
            allowed.add(role)
    return EvidenceView(sit_kind, frozenset(allowed))


def _evidence_for_public(
    conn: sqlite3.Connection,
    sit_kind: str,
    bindings: dict[str, Any],
    state: dict[str, Any],
) -> EvidenceView:
    """Build an `EvidenceView` strictly from publicly filed `state['shown_facts']` (and DB-public facts)."""
    return _evidence_for_facts(conn, sit_kind, bindings, set(state.get("shown_facts") or []))


def _handle_cargo_seal_shown(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sit_id: str,
    bindings: dict[str, Any],
    player_id: str,
    recipient_id: str,
    shown_set: set[str],
    sim_time: str,
    place_id: str,
) -> list[dict[str, Any]]:
    ship_id = _role_id(bindings, "ship")
    ship_name = _entity_name(conn, "ships", ship_id) or ship_id
    inspector_id = _role_id(bindings, "inspector")
    applicant_id = _role_id(bindings, "applicant")
    captain_id = _role_id(bindings, "captain")
    fitter_id = _role_id(bindings, "fitter")
    creditor_id = _role_id(bindings, "creditor")

    insp_fid = _role_id(bindings, "inspection_fact")
    quote_fid = _role_id(bindings, "quote_fact")
    leak_fid = _role_id(bindings, "leak_fact")
    tab_fid = _role_id(bindings, "tab_fact")

    relevant = shown_set & {f for f in (insp_fid, quote_fid, leak_fid, tab_fid) if f}
    if not relevant:
        return []

    ship_row = conn.execute("SELECT status FROM ships WHERE id = ?", (ship_id,)).fetchone()
    if ship_row is not None and ship_row["status"] in ("lost", "departed"):
        return []
    repaired = bool(get_attribute(conn, ship_id, "seal_repaired", False))
    if repaired:
        return []

    state = _load_record_state(conn, sit_id)
    shown_public = set(state.get("shown_facts") or [])
    state_changed = False
    reactions: list[dict[str, Any]] = []

    # 1) Showing to the Port Office inspector (Tomas Vermeer) — gives Tomas a real verb!
    if recipient_id == inspector_id and (insp_fid in relevant or quote_fid in relevant or leak_fid in relevant):
        for fid in (insp_fid, quote_fid, leak_fid):
            if fid and fid in relevant:
                shown_public.add(fid)
        state["shown_facts"] = sorted(shown_public)
        state["kind"] = "leaking-cargo-seal"
        state["ship_id"] = ship_id
        state["ship_name"] = ship_name

        ev_pub = _evidence_for_facts(conn, "leaking-cargo-seal", bindings, shown_public)
        _record_contradiction_seen(
            conn, event_log,
            person_id=inspector_id,
            situation_id=sit_id,
            sit_kind="leaking-cargo-seal",
            facts_seen=sorted(relevant),
            summary=f"Acknowledged {ev_pub.join('short')} on {ship_name} and logged a Port Office filing caveat.",
            sim_time=sim_time,
            location_id=place_id,
        )

        if not state.get("port_office_caveat_logged"):
            state["port_office_caveat_logged"] = True
            state["port_office_logged_at"] = sim_time
            state["port_office_status"] = "caveat_pending"
            state_changed = True
            _schedule_record_stage(conn, event_log, sim_time=sim_time, situation_id=sit_id, stage="port_office_caveat", delay_minutes=20)
            _schedule_record_stage(conn, event_log, sim_time=sim_time, situation_id=sit_id, stage="berth_board_sync", delay_minutes=50)
            _schedule_record_stage(conn, event_log, sim_time=sim_time, situation_id=sit_id, stage="yard_update", delay_minutes=120)
            _schedule_record_stage(conn, event_log, sim_time=sim_time, situation_id=sit_id, stage="bank_credit_review", delay_minutes=240)
            _schedule_record_stage(conn, event_log, sim_time=sim_time, situation_id=sit_id, stage="captain_response_and_wage", delay_minutes=480)
            reactions.append({
                "kind": "port_office_caveat_filed",
                "target": ship_name,
                "who": person_ref_token(inspector_id),
                "summary": (
                    f"{person_ref_token(inspector_id)} opens the Port Office docket and logs an inspection caveat on {ship_name} "
                    f"noting {ev_pub.join('short')}. The Port Office page will update in about twenty minutes, "
                    f"and the concourse berth monitors will drop the 'clean' wording shortly after."
                ),
            })
        elif quote_fid in relevant and not state.get("quote_noted_on_board"):
            state["quote_noted_on_board"] = True
            state_changed = True
            _schedule_record_stage(conn, event_log, sim_time=sim_time, situation_id=sit_id, stage="berth_board_quote_addendum", delay_minutes=30)
            reactions.append({
                "kind": "port_office_addendum",
                "target": ship_name,
                "who": person_ref_token(inspector_id),
                "summary": f"{person_ref_token(inspector_id)} appends {ev_pub.join('short', ('quote_fact',))} to {ship_name}'s public caveat.",
            })

    # 2) Showing to the berth applicant (Tunde Bhatt) — Tunde stops reading the old card and holds off signing!
    elif recipient_id == applicant_id and (insp_fid in relevant or quote_fid in relevant or leak_fid in relevant):
        app_seen = set(state.get("applicant_facts_seen") or [])
        app_seen.update(relevant)
        state["applicant_facts_seen"] = sorted(app_seen)
        state["kind"] = "leaking-cargo-seal"
        state["ship_id"] = ship_id
        state["ship_name"] = ship_name

        # Strictly use ONLY facts shown to Tunde (`app_seen`) — NEVER unshown facts!
        ev_app = _evidence_for_facts(conn, "leaking-cargo-seal", bindings, app_seen, include_db_public=False)
        clause_txt = ev_app.join("clause", sep="; ")

        _record_contradiction_seen(
            conn, event_log,
            person_id=applicant_id,
            situation_id=sit_id,
            sit_kind="leaking-cargo-seal",
            facts_seen=sorted(app_seen),
            summary=f"Knows {ship_name}'s 'clean' page is contradicted ({clause_txt}); will not repeat the clean-file card or sign blindly.",
            sim_time=sim_time,
            location_id=place_id,
        )

        if ev_app.has_any("inspection_fact", "quote_fact", "leak_fact"):
            if not state.get("applicant_holding_off"):
                state["applicant_holding_off"] = True
                state["applicant_held_off_at"] = sim_time
                state_changed = True
                _schedule_record_stage(conn, event_log, sim_time=sim_time, situation_id=sit_id, stage="captain_response_and_wage", delay_minutes=360)
                reactions.append({
                    "kind": "applicant_holds_off",
                    "target": ship_name,
                    "who": person_ref_token(applicant_id),
                    "summary": (
                        f"{person_ref_token(applicant_id)} sets the berth slip aside—holding off on signing onto {ship_name} "
                        f"now that he knows {clause_txt}."
                    ),
                })

    # 3) Showing to the captain (Oyelaran) — captain answers strictly to evidence shown or already public!
    elif recipient_id == captain_id and (insp_fid in relevant or quote_fid in relevant or leak_fid in relevant):
        cap_seen = set(state.get("captain_confronted_with") or [])
        cap_seen.update(relevant)
        state["captain_confronted_with"] = sorted(cap_seen)
        state["captain_confronted"] = True
        state["kind"] = "leaking-cargo-seal"
        state["ship_id"] = ship_id
        state["ship_name"] = ship_name
        state_changed = True

        ev_cap = _evidence_for_facts(conn, "leaking-cargo-seal", bindings, cap_seen | shown_public)
        basis_txt = ev_cap.join("short")
        defense_txt = ev_cap.first(
            "defense",
            ("inspection_fact", "quote_fact", "leak_fact"),
            default="maintaining the vessel is cleared to sail",
        )

        _record_contradiction_seen(
            conn, event_log,
            person_id=captain_id,
            situation_id=sit_id,
            sit_kind="leaking-cargo-seal",
            facts_seen=sorted(cap_seen),
            summary=f"Was confronted directly about {basis_txt}; must answer on the record instead of repeating stale lines.",
            sim_time=sim_time,
            location_id=place_id,
        )

        _save_record_state(
            conn, event_log,
            situation_id=sit_id,
            state=state,
            sim_time=sim_time,
            actor_id=player_id,
            location_id=place_id,
        )
        state_changed = False

        if (state.get("berth_board_clean_dropped") or state.get("applicant_holding_off")) and not state.get("wage_raised"):
            _fire_cargo_seal_stage(
                conn, event_log,
                sit_id=sit_id,
                bindings=bindings,
                state=state,
                stage="captain_response_and_wage",
                due_time=sim_time,
            )
            state = _load_record_state(conn, sit_id)
            if state.get("wage_raised"):
                new_pay = int(state.get("posted_wage") or 1650)
                state["captain_last_reported_stage"] = "wage_raised"
                _save_record_state(
                    conn, event_log,
                    situation_id=sit_id,
                    state=state,
                    sim_time=sim_time,
                    actor_id=player_id,
                    location_id=place_id,
                )
                reactions.append({
                    "kind": "captain_wage_moved",
                    "target": ship_name,
                    "who": person_ref_token(captain_id),
                    "wage": new_pay,
                    "summary": (
                        f"{person_ref_token(captain_id)} sets his clipboard down flat after hearing {basis_txt}. "
                        f"He posts his rebuttal on the concourse board—{defense_txt}—and "
                        f"moves {ship_name}'s open berth wage up to {new_pay} scrip on return."
                    ),
                })
        elif not state.get("wage_raised") and state.get("captain_last_reported_stage") != "confronted_standing":
            cur_wage = int(state.get("posted_wage") or 1400)
            state["captain_last_reported_stage"] = "confronted_standing"
            _save_record_state(
                conn, event_log,
                situation_id=sit_id,
                state=state,
                sim_time=sim_time,
                actor_id=player_id,
                location_id=place_id,
            )
            reactions.append({
                "kind": "captain_confronted",
                "target": ship_name,
                "who": person_ref_token(captain_id),
                "summary": (
                    f"{person_ref_token(captain_id)} stiffens at having {basis_txt} put straight to him; "
                    f"he holds his ground, {defense_txt}, and leaves the posted berth at {cur_wage} scrip."
                ),
            })

    # 4) Showing to the yard fitter (Petra Solis) or creditor (Wanjiru) or exchange clerks (Farid / Naomi)
    elif recipient_id in (fitter_id, creditor_id) or place_id == "claims-exchange":
        for fid in (insp_fid, quote_fid, leak_fid):
            if fid and fid in relevant:
                shown_public.add(fid)
        state["shown_facts"] = sorted(shown_public)
        ev_pub = _evidence_for_facts(conn, "leaking-cargo-seal", bindings, shown_public)
        _record_contradiction_seen(
            conn, event_log,
            person_id=recipient_id,
            situation_id=sit_id,
            sit_kind="leaking-cargo-seal",
            facts_seen=sorted(relevant),
            summary=f"Was shown {ev_pub.join('short')} regarding {ship_name}.",
            sim_time=sim_time,
            location_id=place_id,
        )
        if recipient_id == fitter_id and (insp_fid in relevant or quote_fid in relevant):
            state["kind"] = "leaking-cargo-seal"
            state["ship_id"] = ship_id
            state["ship_name"] = ship_name
            state["yard_notified"] = True
            state_changed = True
            _schedule_record_stage(conn, event_log, sim_time=sim_time, situation_id=sit_id, stage="yard_update", delay_minutes=60)
            reactions.append({
                "kind": "yard_notified",
                "target": ship_name,
                "who": person_ref_token(fitter_id),
                "summary": (
                    f"{person_ref_token(fitter_id)} notes {ev_pub.join('short')} for {ship_name} "
                    f"and keeps a bay slot marked standby if the ship clears funds before departure."
                ),
            })
        elif place_id == "claims-exchange" and (insp_fid in relevant or quote_fid in relevant):
            state["kind"] = "leaking-cargo-seal"
            state["ship_id"] = ship_id
            state["ship_name"] = ship_name
            state["bank_notified"] = True
            state_changed = True
            _schedule_record_stage(conn, event_log, sim_time=sim_time, situation_id=sit_id, stage="bank_credit_review", delay_minutes=90)
            reactions.append({
                "kind": "bank_notified",
                "target": ship_name,
                "who": person_ref_token(recipient_id),
                "summary": (
                    f"{person_ref_token(recipient_id)} flags {ship_name}'s voyage credit line for review "
                    f"following {ev_pub.join('short')}."
                ),
            })

    if state_changed:
        _save_record_state(
            conn, event_log,
            situation_id=sit_id,
            state=state,
            sim_time=sim_time,
            actor_id=player_id,
            location_id=place_id,
        )
    return reactions


def _handle_claim_sale_shown(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sit_id: str,
    bindings: dict[str, Any],
    player_id: str,
    recipient_id: str,
    shown_set: set[str],
    sim_time: str,
    place_id: str,
) -> list[dict[str, Any]]:
    broker_id = _role_id(bindings, "broker")
    escrow_id = _role_id(bindings, "escrow_clerk")
    port_clerk_id = _role_id(bindings, "port_clerk")
    holder_id = _role_id(bindings, "holder")
    claim_label = str((bindings.get("claim") or {}).get("id") or "kestrel-4")

    drift_fid = _role_id(bindings, "drift_fact")
    lapse_fid = _role_id(bindings, "lapse_fact")
    debt_fid = _role_id(bindings, "debt_fact")
    prospectus_fid = _role_id(bindings, "prospectus_fact")
    concession_fid = _role_id(bindings, "concession_fact")

    # Public-only rule: showing bare public `prospectus_fid` alone reveals no hidden drift/telemetry gap.
    contradicting = shown_set & {f for f in (drift_fid, lapse_fid, debt_fid, concession_fid) if f}
    if not contradicting:
        return []
    relevant = shown_set & {f for f in (drift_fid, lapse_fid, debt_fid, prospectus_fid, concession_fid) if f}

    state = _load_record_state(conn, sit_id)
    shown_public = set(state.get("shown_facts") or [])
    state_changed = False
    reactions: list[dict[str, Any]] = []

    if recipient_id in (broker_id, escrow_id, port_clerk_id, holder_id):
        gap_bits: list[str] = []
        if drift_fid in relevant:
            gap_bits.append("drift cutoff")
        if lapse_fid in relevant:
            gap_bits.append("telemetry lapse")
        if debt_fid in relevant:
            gap_bits.append("seller terms")
        if concession_fid in relevant:
            gap_bits.append("berth concession")
        _record_contradiction_seen(
            conn, event_log,
            person_id=recipient_id,
            situation_id=sit_id,
            sit_kind="drifting-claim-sale",
            facts_seen=sorted(relevant),
            summary=f"Was shown the public record gaps on {claim_label} ({' / '.join(gap_bits)}).",
            sim_time=sim_time,
            location_id=place_id,
        )

    # ONLY amend prospectus & disclose 12-year drift cutoff when `drift_fid` was actually shown!
    if recipient_id in (broker_id, escrow_id) and drift_fid in relevant:
        shown_public.update(relevant)
        state["shown_facts"] = sorted(shown_public)
        state["kind"] = "drifting-claim-sale"
        state["claim_id"] = claim_label
        if not state.get("prospectus_amendment_filed"):
            state["prospectus_amendment_filed"] = True
            state["prospectus_status"] = "amendment_pending"
            state_changed = True
            _schedule_record_stage(conn, event_log, sim_time=sim_time, situation_id=sit_id, stage="exchange_prospectus_amended", delay_minutes=30)
            _schedule_record_stage(conn, event_log, sim_time=sim_time, situation_id=sit_id, stage="claim_repricing", delay_minutes=360)
            seller_clause = (
                "seller identity, asking price, and bank ore haircut"
                if _fact_is_public_or_shown(conn, debt_fid, shown_public)
                else "and bank ore haircut"
            )
            reactions.append({
                "kind": "exchange_prospectus_amendment_filed",
                "target": claim_label,
                "who": person_ref_token(recipient_id),
                "summary": (
                    f"{person_ref_token(recipient_id)} logs a prospectus addendum on {claim_label}: the twelve-year defence-envelope drift, "
                    f"{seller_clause} will post to the Claims Exchange board within thirty minutes."
                ),
            })

    if recipient_id in (escrow_id, port_clerk_id, broker_id) and lapse_fid in relevant:
        shown_public.add(lapse_fid)
        state["shown_facts"] = sorted(shown_public)
        state["kind"] = "drifting-claim-sale"
        state["claim_id"] = claim_label
        if not state.get("escrow_telemetry_hold"):
            state["escrow_telemetry_hold"] = True
            state_changed = True
            _schedule_record_stage(conn, event_log, sim_time=sim_time, situation_id=sit_id, stage="exchange_escrow_hold", delay_minutes=60)
            reactions.append({
                "kind": "exchange_escrow_hold_filed",
                "target": claim_label,
                "who": person_ref_token(recipient_id),
                "summary": f"{person_ref_token(recipient_id)} flags the nineteen-day telemetry gap on {claim_label}; escrow closing goes under review within the hour.",
            })

    if state_changed:
        _save_record_state(
            conn, event_log,
            situation_id=sit_id,
            state=state,
            sim_time=sim_time,
            actor_id=player_id,
            location_id=place_id,
        )
    return reactions


def _handle_death_record_shown(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sit_id: str,
    bindings: dict[str, Any],
    player_id: str,
    recipient_id: str,
    shown_set: set[str],
    sim_time: str,
    place_id: str,
) -> list[dict[str, Any]]:
    registrar_id = _role_id(bindings, "registrar")
    oversight_id = _role_id(bindings, "oversight")
    heir_id = _role_id(bindings, "heir")
    petitioner_id = _role_id(bindings, "petitioner")

    note_fid = _role_id(bindings, "note_fact")
    altered_fid = _role_id(bindings, "altered_fact")
    witness_fid = _role_id(bindings, "witness_fact")
    estate_fid = _role_id(bindings, "estate_fact")

    contradicting = shown_set & {f for f in (note_fid, altered_fid, witness_fid) if f}
    if not contradicting:
        return []
    relevant = shown_set & {f for f in (note_fid, altered_fid, witness_fid, estate_fid) if f}

    state = _load_record_state(conn, sit_id)
    shown_public = set(state.get("shown_facts") or [])
    state_changed = False
    reactions: list[dict[str, Any]] = []

    if recipient_id in (registrar_id, oversight_id, heir_id, petitioner_id):
        ev_dr = _evidence_for_facts(conn, "altered-death-record", bindings, relevant, include_db_public=False)
        _record_contradiction_seen(
            conn, event_log,
            person_id=recipient_id,
            situation_id=sit_id,
            sit_kind="altered-death-record",
            facts_seen=sorted(relevant),
            summary=f"Was shown {ev_dr.join('short')} on the archived estate file.",
            sim_time=sim_time,
            location_id=place_id,
        )

    if recipient_id in (registrar_id, oversight_id) and (note_fid in relevant or altered_fid in relevant or witness_fid in relevant):
        shown_public.update(relevant)
        state["shown_facts"] = sorted(shown_public)
        state["kind"] = "altered-death-record"
        ev_pub = _evidence_for_facts(conn, "altered-death-record", bindings, shown_public)
        if not state.get("registry_docket_flagged"):
            state["registry_docket_flagged"] = True
            state["registry_status"] = "review_pending"
            state_changed = True
            _schedule_record_stage(conn, event_log, sim_time=sim_time, situation_id=sit_id, stage="registry_docket_flagged", delay_minutes=30)
            _schedule_record_stage(conn, event_log, sim_time=sim_time, situation_id=sit_id, stage="estate_hold_notice", delay_minutes=240)
            reactions.append({
                "kind": "registry_review_logged",
                "target": "civic-registry-docket",
                "who": person_ref_token(recipient_id),
                "summary": (
                    f"{person_ref_token(recipient_id)} opens an administrative review on the archived estate file "
                    f"based on {ev_pub.join('short')}; the Civic Registry public docket will reflect the hold within thirty minutes."
                ),
            })

    if state_changed:
        _save_record_state(
            conn, event_log,
            situation_id=sit_id,
            state=state,
            sim_time=sim_time,
            actor_id=player_id,
            location_id=place_id,
        )
    return reactions


def on_action_executed(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    situation_id: str,
    action_id: str,
    player_id: str,
    place_id: str,
    sim_time: str,
) -> None:
    """Keep public record state synchronized when authored situation actions run."""
    row = conn.execute(
        "SELECT id, template_id, bindings_json FROM situations WHERE id = ?",
        (situation_id,),
    ).fetchone()
    if row is None:
        return
    try:
        b = json.loads(row["bindings_json"])
    except (ValueError, TypeError):
        return
    tid = str(row["template_id"])

    held_by_player = {
        str(r["fact_id"])
        for r in conn.execute(
            "SELECT fact_id FROM knowledge_claims WHERE person_id = ?",
            (player_id,),
        ).fetchall()
    }

    if tid == "leaking-cargo-seal":
        if action_id == "warn-applicant":
            app_id = _role_id(b, "applicant")
            leak_fid = _role_id(b, "leak_fact")
            if app_id and leak_fid and leak_fid in held_by_player:
                on_fact_shown(
                    conn, event_log,
                    player_id=player_id, recipient_id=app_id,
                    fact_ids=[leak_fid], sim_time=sim_time, place_id=place_id,
                )
        elif action_id == "report-pressurized-inspection":
            insp_id = _role_id(b, "inspector")
            fids = [f for f in (_role_id(b, "inspection_fact"), _role_id(b, "leak_fact")) if f and f in held_by_player]
            if insp_id and fids:
                on_fact_shown(
                    conn, event_log,
                    player_id=player_id, recipient_id=insp_id,
                    fact_ids=fids, sim_time=sim_time, place_id=place_id,
                )
    elif tid == "drifting-claim-sale":
        if action_id == "file-claim-disclosure":
            escrow_id = _role_id(b, "escrow_clerk")
            fids = [f for f in (_role_id(b, "drift_fact"), _role_id(b, "prospectus_fact")) if f and f in held_by_player]
            if escrow_id and fids:
                on_fact_shown(
                    conn, event_log,
                    player_id=player_id, recipient_id=escrow_id,
                    fact_ids=fids, sim_time=sim_time, place_id=place_id,
                )
    elif tid == "altered-death-record":
        if action_id in ("counsel-voluntary-correction", "file-ethics-audit"):
            reg_id = _role_id(b, "registrar")
            fids = [f for f in (_role_id(b, "note_fact"), _role_id(b, "altered_fact"), _role_id(b, "witness_fact")) if f and f in held_by_player]
            if reg_id and fids:
                on_fact_shown(
                    conn, event_log,
                    player_id=player_id, recipient_id=reg_id,
                    fact_ids=fids, sim_time=sim_time, place_id=place_id,
                )


# ---------------------------------------------------------------------------
# Due-event executor for delayed public record propagation & contestation
# ---------------------------------------------------------------------------


def on_official_unavailable_records(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    sim_time: str,
    reason: str = "person_died",
) -> int:
    """Lifecycle handler for pending `public_record_update` stages when a named official dies or departs.

    Cancels personal-only rebuttal stages (such as a dead captain's personal wage rebuttal) while
    letting institutional desk updates fire under the office desk via `resolve_acting_official`.
    """
    cancelled = 0
    rows = conn.execute(
        "SELECT id, payload_json FROM due_events WHERE status = 'pending' AND kind = 'public_record_update' ORDER BY id ASC"
    ).fetchall()
    for r in rows:
        try:
            payload = json.loads(r["payload_json"] or "{}")
        except (ValueError, TypeError):
            continue
        sit_id = str(payload.get("situation_id") or "")
        stage = str(payload.get("stage") or "")
        if not sit_id or stage != "captain_response_and_wage":
            continue
        sit_row = conn.execute("SELECT bindings_json FROM situations WHERE id = ?", (sit_id,)).fetchone()
        if sit_row is None:
            continue
        try:
            bindings = json.loads(sit_row["bindings_json"] or "{}")
        except (ValueError, TypeError):
            continue
        if _role_id(bindings, "captain") == person_id:
            cancel_due_event(event_log, sim_time=sim_time, due_id=str(r["id"]), reason=reason)
            cancelled += 1
    return cancelled


def fire_public_record_update(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    due_time: str,
    payload: dict[str, Any],
    notices_out: list[dict[str, Any]] | None = None,
) -> None:
    """Execute one scheduled public-record stage (board update, wage move, contestation, etc.)."""
    sit_id = str(payload.get("situation_id") or "")
    stage = str(payload.get("stage") or "")
    if not sit_id or not stage:
        return
    row = conn.execute(
        "SELECT id, template_id, bindings_json, resolved FROM situations WHERE id = ?",
        (sit_id,),
    ).fetchone()
    if row is None:
        return
    try:
        b = json.loads(row["bindings_json"])
    except (ValueError, TypeError):
        return

    tid = str(row["template_id"])
    state = _load_record_state(conn, sit_id)

    if tid == "leaking-cargo-seal":
        _fire_cargo_seal_stage(conn, event_log, sit_id=sit_id, bindings=b, state=state, stage=stage, due_time=due_time)
    elif tid == "drifting-claim-sale":
        _fire_claim_sale_stage(conn, event_log, sit_id=sit_id, bindings=b, state=state, stage=stage, due_time=due_time)
    elif tid == "altered-death-record":
        _fire_death_record_stage(conn, event_log, sit_id=sit_id, bindings=b, state=state, stage=stage, due_time=due_time)


def _fire_cargo_seal_stage(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sit_id: str,
    bindings: dict[str, Any],
    state: dict[str, Any],
    stage: str,
    due_time: str,
) -> None:
    ship_id = _role_id(bindings, "ship")
    ship_name = _entity_name(conn, "ships", ship_id) or ship_id
    ship_row = conn.execute("SELECT status FROM ships WHERE id = ?", (ship_id,)).fetchone()
    if ship_row is not None and ship_row["status"] in ("lost", "departed"):
        return
    if bool(get_attribute(conn, ship_id, "seal_repaired", False)):
        return

    port_office_id = _role_id(bindings, "port_office") or "port-office"
    berth_id = _role_id(bindings, "berth") or "berth-14"
    yard_id = _role_id(bindings, "yard") or "repair-yard"
    captain_id = _role_id(bindings, "captain")
    inspector_id = _role_id(bindings, "inspector")
    fitter_id = _role_id(bindings, "fitter")
    ev_pub = _evidence_for_public(conn, "leaking-cargo-seal", bindings, state)
    ev_cap = _evidence_for_facts(
        conn,
        "leaking-cargo-seal",
        bindings,
        set(state.get("captain_confronted_with") or []) | set(state.get("shown_facts") or []),
    )

    job = _open_berth_job_for_ship(conn, ship_id)
    job_id = str(job["id"]) if job is not None else None
    cur_pay = int(job["pay"]) if job is not None else 1400

    if stage == "port_office_caveat":
        _, insp_actor = resolve_acting_official(conn, inspector_id, office_title="Port Office")
        state["port_office_status"] = "flagged_dock_air"
        ev_board = ev_pub.join("board", sep="; ", default="filing placed under port review")
        state["port_office_text"] = f"{ship_name} — INSPECTION CAVEAT: {ev_board}."
        _save_record_state(conn, event_log, situation_id=sit_id, state=state, sim_time=due_time, location_id=port_office_id)
        _emit_public_trace(
            conn, event_log, sim_time=due_time, place_id=port_office_id, channel="port-office",
            title=f"{ship_name} inspection page amended",
            summary=(
                f"{insp_actor} posted an inspection caveat on {ship_name}'s Port Office page: "
                f"'inspected clean' dropped; {ev_board}."
            ),
        )

    elif stage in ("berth_board_sync", "berth_board_quote_addendum"):
        state["berth_board_clean_dropped"] = True
        ev_board = ev_pub.join("board", sep="; ", default="Port Office filing flagged for review")
        board_note = f"Open berth ({cur_pay} scrip on return) — Port Office page flagged: {ev_board}."
        state["berth_board_text"] = f"{ship_name} ({berth_id}): {board_note}"
        _save_record_state(
            conn, event_log, situation_id=sit_id, state=state, sim_time=due_time,
            location_id="docks-concourse",
            update_job_id=job_id,
            update_job_notes=board_note,
        )
        _emit_public_trace(
            conn, event_log, sim_time=due_time, place_id="docks-concourse", channel="berth-board",
            title=f"Berth monitor updated for {ship_name}",
            summary=(
                f"The concourse berth monitor dropped 'inspected clean' from {ship_name}'s posting; "
                f"it now reads: {ev_board}."
            ),
        )
        _queue_public_fallout_remark(
            conn, event_log,
            remark_id=f"pubrec-remark:{sit_id}:berth-board",
            person_id="wanjiru-lindqvist",
            sim_time=due_time,
            place_id="wanjiru-counter",
            text=f"Half the dock loaders are talking about the concourse board dropping 'inspected clean' off {ship_name}'s sheet.",
            topics=["berth", "board", "ship", ship_name.lower(), "news"],
        )

    elif stage == "yard_update":
        _, fitter_actor = resolve_acting_official(conn, fitter_id, office_title="Repair Yard")
        state["yard_status"] = "standby_bay_held"
        ev_board = ev_pub.join("board", sep="; ", default="standby repair inquiry logged")
        state["yard_text"] = (
            f"{ship_name}: {ev_board}; "
            f"{fitter_actor} marked a bay slot standby if clearance arrives before departure."
        )
        _save_record_state(conn, event_log, situation_id=sit_id, state=state, sim_time=due_time, location_id=yard_id)
        _emit_public_trace(
            conn, event_log, sim_time=due_time, place_id=yard_id, channel="yard",
            title=f"Yard slate updated for {ship_name}",
            summary=state["yard_text"],
        )

    elif stage == "bank_credit_review":
        state["bank_status"] = "credit_under_review"
        state["bank_text"] = (
            f"Voyage cargo-advance line for {ship_name} placed under review at Claims Exchange "
            f"({ev_pub.join('short', default='pending clearance review')})."
        )
        _save_record_state(conn, event_log, situation_id=sit_id, state=state, sim_time=due_time, location_id="claims-exchange")
        _emit_public_trace(
            conn, event_log, sim_time=due_time, place_id="claims-exchange", channel="exchange",
            title=f"Credit review posted for {ship_name}",
            summary=state["bank_text"],
        )

    elif stage == "captain_response_and_wage":
        # Only move the wage if the berth is still open, the ship is still berthed, and the captain is alive.
        if job is None:
            return
        if state.get("wage_raised"):
            return
        cap_alive, cap_actor = resolve_acting_official(conn, captain_id, office_title=ship_name)
        if not cap_alive:
            return
        new_pay = 1650 if (ev_pub.has("quote_fact") or state.get("port_office_caveat_logged")) else 1550
        if new_pay <= cur_pay:
            new_pay = cur_pay + 150
        state["wage_raised"] = True
        state["posted_wage"] = new_pay
        state["original_wage"] = cur_pay
        cap_defense = ev_cap.first(
            "defense",
            ("inspection_fact", "quote_fact", "leak_fact"),
            default="maintaining the vessel is cleared to sail",
        )
        state["captain_rebuttal"] = (
            f"{cap_actor} posted a formal rebuttal {cap_defense}, "
            f"and raised {ship_name}'s open general-hand wage from {cur_pay} to {new_pay} scrip on return."
        )
        flag_clause = (
            f"Port Office caveat: {ev_pub.join('board', sep='; ')}."
            if (state.get("berth_board_clean_dropped") and ev_pub.allowed_roles)
            else "Berth spot still unfilled; wage raised by captain."
        )
        board_note = f"Open berth ({new_pay} scrip on return, raised from {cur_pay}) — {flag_clause}"
        state["berth_board_text"] = f"{ship_name} ({berth_id}): {board_note}"
        _save_record_state(
            conn, event_log, situation_id=sit_id, state=state, sim_time=due_time,
            location_id=berth_id,
            update_job_id=job_id,
            update_job_pay=new_pay,
            update_job_notes=board_note,
        )
        _emit_public_trace(
            conn, event_log, sim_time=due_time, place_id="docks-concourse", channel="berth-board",
            title=f"{ship_name} wage raised to {new_pay} scrip",
            summary=state["captain_rebuttal"],
        )


def _fire_claim_sale_stage(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sit_id: str,
    bindings: dict[str, Any],
    state: dict[str, Any],
    stage: str,
    due_time: str,
) -> None:
    exchange_id = _role_id(bindings, "exchange") or "claims-exchange"
    holder_id = _role_id(bindings, "holder")
    broker_id = _role_id(bindings, "broker")
    claim_id = str((bindings.get("claim") or {}).get("id") or "kestrel-4")
    drift_fid = _role_id(bindings, "drift_fact")
    debt_fid = _role_id(bindings, "debt_fact")
    lapse_fid = _role_id(bindings, "lapse_fact")
    shown_facts = set(state.get("shown_facts") or [])
    has_drift = _fact_is_public_or_shown(conn, drift_fid, shown_facts)
    has_debt = _fact_is_public_or_shown(conn, debt_fid, shown_facts)
    has_lapse = _fact_is_public_or_shown(conn, lapse_fid, shown_facts)

    if stage == "exchange_prospectus_amended":
        if not has_drift:
            return
        state["prospectus_status"] = "amended_drift_disclosed"
        seller_bit = f" Seller: {person_ref_token(holder_id)}; asking 2,400 scrip." if has_debt else ""
        state["exchange_board_text"] = (
            f"{claim_id} prospectus amended on wall: 12-year defence-envelope cutoff disclosed; "
            f"lending banks apply a 35% ore-price discount past year 12.{seller_bit}"
        )
        _save_record_state(conn, event_log, situation_id=sit_id, state=state, sim_time=due_time, location_id=exchange_id)
        _emit_public_trace(
            conn, event_log, sim_time=due_time, place_id=exchange_id, channel="exchange",
            title=f"{claim_id} prospectus amended",
            summary=state["exchange_board_text"],
        )
    elif stage == "claim_repricing":
        if not has_drift:
            return
        _, broker_actor = resolve_acting_official(conn, broker_id, office_title="Claims Exchange")
        holder_alive, holder_actor = resolve_acting_official(conn, holder_id, office_title="claim estate", require_on_station=False)
        holder_clause = f"seller {holder_actor}" if holder_alive else "estate of the claim holder"
        state["claim_repriced"] = True
        state["asking_price"] = 1750
        cut_bit = " (cut from 2,400)" if has_debt else ""
        seller_bit = f" {holder_clause}," if has_debt else ""
        state["exchange_board_text"] = (
            f"{claim_id} repriced to 1,750 scrip{cut_bit} by {broker_actor} following posted 12-year drift addendum;"
            f"{seller_bit} 35% post-cutoff ore discount noted."
        )
        _save_record_state(conn, event_log, situation_id=sit_id, state=state, sim_time=due_time, location_id=exchange_id)
        _emit_public_trace(
            conn, event_log, sim_time=due_time, place_id=exchange_id, channel="exchange",
            title=f"{claim_id} asking price cut to 1,750 scrip",
            summary=state["exchange_board_text"],
        )
        _queue_public_fallout_remark(
            conn, event_log,
            remark_id=f"pubrec-remark:{sit_id}:repricing",
            person_id="chidi-okonkwo",
            sim_time=due_time,
            place_id="hiring-hall",
            text=f"Word's already over from the Exchange — {claim_id} just got marked down to 1,750 after that drift addendum went up.",
            topics=["claim", "kestrel", "exchange", "work", "news"],
        )
    elif stage == "exchange_escrow_hold":
        if not has_lapse:
            return
        state["escrow_status"] = "held_telemetry_review"
        state["escrow_text"] = (
            f"Escrow closing for {claim_id} placed under review at Claims Exchange pending verification of the 19-day rig telemetry silence."
        )
        _save_record_state(conn, event_log, situation_id=sit_id, state=state, sim_time=due_time, location_id=exchange_id)
        _emit_public_trace(
            conn, event_log, sim_time=due_time, place_id=exchange_id, channel="exchange",
            title=f"{claim_id} escrow under telemetry review",
            summary=state["escrow_text"],
        )


def _fire_death_record_stage(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sit_id: str,
    bindings: dict[str, Any],
    state: dict[str, Any],
    stage: str,
    due_time: str,
) -> None:
    registry_id = _role_id(bindings, "registry") or "civic-registry"
    heir_desk_id = _role_id(bindings, "heir_desk") or "claims-exchange"
    ev_pub = _evidence_for_public(conn, "altered-death-record", bindings, state)

    if stage == "registry_docket_flagged":
        state["registry_status"] = "timestamp_review_open"
        ev_board = ev_pub.join("board", sep="; ", default="archived estate file review logged")
        state["registry_docket_text"] = (
            f"Civic Registry public docket: {ev_board}; routine estate closing paused pending verification."
        )
        _save_record_state(conn, event_log, situation_id=sit_id, state=state, sim_time=due_time, location_id=registry_id)
        _emit_public_trace(
            conn, event_log, sim_time=due_time, place_id=registry_id, channel="registry",
            title="Civic Registry estate review posted",
            summary=state["registry_docket_text"],
        )
        _queue_public_fallout_remark(
            conn, event_log,
            remark_id=f"pubrec-remark:{sit_id}:docket",
            person_id="jorgen-maki",
            sim_time=due_time,
            place_id="old-company-decks-3",
            text="Heard the Civic Registry actually put a formal hold on that archived estate docket — first time in years they've paused a closing.",
            topics=["registry", "estate", "record", "news", "deck"],
        )
    elif stage == "estate_hold_notice":
        state["estate_hold_posted"] = True
        ev_short = ev_pub.join("short", default="the archived estate review")
        state["estate_hold_text"] = (
            f"Administrative probate hold posted from Civic Registry pending verification of {ev_short}."
        )
        _save_record_state(conn, event_log, situation_id=sit_id, state=state, sim_time=due_time, location_id=heir_desk_id)
        _emit_public_trace(
            conn, event_log, sim_time=due_time, place_id=heir_desk_id, channel="registry",
            title="Estate settlement hold posted",
            summary=state["estate_hold_text"],
        )


# ---------------------------------------------------------------------------
# NPC action guard (stops Tunde signing blindly once shown contradiction / flagged)
# ---------------------------------------------------------------------------


def should_hold_npc_action(
    conn: sqlite3.Connection,
    *,
    situation_id: str,
    template_id: str,
    action_id: str,
    bindings: dict[str, Any],
) -> tuple[bool, str]:
    """Return (hold, reason) if public records or contradiction memory stop an automatic NPC action."""
    state = _load_record_state(conn, situation_id)
    if not state:
        return False, ""

    if template_id == "leaking-cargo-seal" and action_id == "applicant-takes-berth":
        ship_id = _role_id(bindings, "ship")
        repaired = bool(get_attribute(conn, ship_id, "seal_repaired", False))
        if repaired:
            return False, ""
        if state.get("applicant_holding_off") or state.get("berth_board_clean_dropped"):
            return True, "applicant held off signing after inspection caveat / contradiction"

    if template_id == "altered-death-record" and action_id == "registrar-pulls-archive-box":
        if state.get("registry_status") == "timestamp_review_open":
            return True, "registry docket is already under formal timestamp review"

    return False, ""


# ---------------------------------------------------------------------------
# Stale-card suppression & post-contradiction talk guidance
# ---------------------------------------------------------------------------


def contradiction_talk_context(
    conn: sqlite3.Connection,
    *,
    npc_id: str,
    topic: str,
    player_id: str | None = None,
) -> dict[str, Any] | None:
    """If this resident has acknowledged a contradiction relevant to `topic`, return live context
    so `talk` never falls back to the old clean-file / bare-prospectus card!

    When `player_id` is provided, checks `conversation_topics` against a state-versioned
    `contra_key` so an unchanged blurb is NOT repeated verbatim turn after turn, while any
    real state change (e.g. Kestrel-4 repricing to 1,750 or berth board dropping 'clean')
    produces a fresh key and delivers the update immediately.
    """
    contras = get_person_contradictions(conn, npc_id)
    if not contras:
        return None

    def _with_dedup(sit_id: str, out: dict[str, Any]) -> dict[str, Any]:
        says = str(out.get("says") or "").strip()
        if not says:
            return out
        ckey = _contra_state_key(sit_id, npc_id, says)
        out["contra_key"] = ckey
        if player_id:
            seen = conn.execute(
                "SELECT 1 FROM conversation_topics WHERE player_id = ? AND npc_id = ? AND topic_key = ? LIMIT 1",
                (player_id, npc_id, ckey),
            ).fetchone()
            if seen is not None:
                out["already_stated"] = True
                out["says"] = None
        return out

    tl = (topic or "").lower()
    for c in contras:
        sit_id = str(c.get("situation_id") or "")
        kind = str(c.get("kind") or "")
        state = _load_record_state(conn, sit_id)
        sit_row = conn.execute("SELECT bindings_json FROM situations WHERE id = ?", (sit_id,)).fetchone()
        if sit_row is None:
            continue
        try:
            b = json.loads(sit_row["bindings_json"])
        except (ValueError, TypeError):
            continue

        if kind == "leaking-cargo-seal":
            ship_id = _role_id(b, "ship")
            ship_name = _entity_name(conn, "ships", ship_id) or ship_id
            triggers = ("clean", "berth", "1400", "1,400", "sign", "seal", "door", "inspect", "filing", "wage", "pay", "board", "card", "margin", ship_name.lower())
            if tl and not any(w in tl for w in triggers):
                continue
            app_id = _role_id(b, "applicant")
            insp_id = _role_id(b, "inspector")
            cap_id = _role_id(b, "captain")
            repaired = bool(get_attribute(conn, ship_id, "seal_repaired", False))
            if repaired:
                continue
            wage = state.get("posted_wage") or 1400
            board_dropped = bool(state.get("berth_board_clean_dropped"))
            caveat = bool(state.get("port_office_caveat_logged"))
            person_facts = set(c.get("facts") or [])
            public_facts = set(state.get("shown_facts") or []) if (board_dropped or caveat) else set()
            ev_npc = _evidence_for_facts(conn, "leaking-cargo-seal", b, person_facts | public_facts, include_db_public=False)
            if npc_id == app_id:
                ev_app = _evidence_for_facts(
                    conn,
                    "leaking-cargo-seal",
                    b,
                    set(state.get("applicant_facts_seen") or []) | person_facts | (set(state.get("shown_facts") or []) if board_dropped else set()),
                    include_db_public=False,
                )
                if board_dropped:
                    wage_clause = f"The captain bumped the wage to {wage}, " if state.get("wage_raised") else f"The wage is still {wage}, "
                    says = (
                        f"I'm not putting my name on {ship_name}'s sheet. The berth board dropped 'clean' once the Port Office "
                        f"caveat hit ({ev_app.join('short')}). {wage_clause}and I'm holding off signing until it's sorted."
                    )
                else:
                    says = (
                        f"I heard you—{ev_app.join('clause', sep='; ')}. "
                        f"I'm holding off signing onto {ship_name} until that's cleared up. "
                        f"I'm not reading the old clean-file slip back at you."
                    )
                return _with_dedup(sit_id, {
                    "suppress_stale_cards": True,
                    "says": says,
                    "contradiction_summary": "; ".join(c.get("summaries") or []),
                    "live_record": _public_summary_for_cargo_seal(conn, state, ship_name),
                })
            if npc_id == insp_id:
                if state.get("port_office_status") == "flagged_dock_air":
                    says = (
                        f"The caveat is already up on {ship_name}'s Port Office page—'inspected clean' is off, "
                        f"and the docket reads: {ev_npc.join('board', sep='; ')}."
                    )
                elif caveat:
                    says = (
                        f"I logged the caveat on {ship_name}'s docket ({ev_npc.join('short')}). "
                        f"It takes about twenty minutes to post to the public page and hit the concourse monitors."
                    )
                else:
                    says = (
                        f"You're right that {ev_npc.join('short')} needs to be on the record. Show me what you have on the desk "
                        f"and I'll log the caveat on {ship_name}'s public page."
                    )
                return _with_dedup(sit_id, {
                    "suppress_stale_cards": True,
                    "says": says,
                    "contradiction_summary": "; ".join(c.get("summaries") or []),
                    "live_record": _public_summary_for_cargo_seal(conn, state, ship_name),
                })
            if npc_id == cap_id:
                last_stage = str(state.get("captain_last_reported_stage") or "")
                if state.get("wage_raised"):
                    if last_stage == "wage_raised":
                        return {
                            "suppress_stale_cards": True,
                            "already_stated": True,
                            "says": None,
                            "contradiction_summary": "; ".join(c.get("summaries") or []),
                            "live_record": _public_summary_for_cargo_seal(conn, state, ship_name),
                        }
                    says = (
                        f"My rebuttal is up on the concourse board and the open berth on {ship_name} stands at {wage} scrip on return."
                    )
                elif last_stage == "confronted_standing":
                    return {
                        "suppress_stale_cards": True,
                        "already_stated": True,
                        "says": None,
                        "contradiction_summary": "; ".join(c.get("summaries") or []),
                        "live_record": _public_summary_for_cargo_seal(conn, state, ship_name),
                    }
                else:
                    ev_cap = _evidence_for_facts(
                        conn,
                        "leaking-cargo-seal",
                        b,
                        set(state.get("captain_confronted_with") or []) | person_facts | public_facts,
                        include_db_public=False,
                    )
                    defense_c = ev_cap.first(
                        "defense",
                        ("inspection_fact", "quote_fact", "leak_fact"),
                        default="standing by the ship's clearance",
                    )
                    says = (
                        f"You put {ev_cap.join('short')} straight in front of me, so skip the speeches. "
                        f"I'm {defense_c}. The berth stands at {wage} scrip on return."
                    )
                return _with_dedup(sit_id, {
                    "suppress_stale_cards": True,
                    "says": says,
                    "contradiction_summary": "; ".join(c.get("summaries") or []),
                    "live_record": _public_summary_for_cargo_seal(conn, state, ship_name),
                })

        elif kind == "drifting-claim-sale":
            claim_id = str((b.get("claim") or {}).get("id") or "kestrel-4")
            triggers = ("claim", "prospectus", "drift", "kestrel", "price", "escrow", "bank", "discount", "rig", "seller", claim_id.lower())
            if tl and not any(w in tl for w in triggers):
                continue
            person_facts = set(c.get("facts") or [])
            public_facts = set(state.get("shown_facts") or [])
            ev_cs = _evidence_for_facts(conn, "drifting-claim-sale", b, person_facts | public_facts, include_db_public=False)
            if state.get("claim_repriced") and ev_cs.has("drift_fact"):
                says = (
                    f"The wall sheet for {claim_id} already carries the twelve-year drift addendum and the 35% post-cutoff bank discount. "
                    f"Asking price dropped to 1,750 scrip after the amendment went up."
                )
            elif state.get("prospectus_amendment_filed") and ev_cs.has("drift_fact"):
                says = f"The addendum for {claim_id} is logged on the Exchange wall: {ev_cs.join('board', sep='; ')}."
            else:
                says = f"We already put {ev_cs.join('short')} on the table for {claim_id}."
            return _with_dedup(sit_id, {
                "suppress_stale_cards": True,
                "says": says,
                "contradiction_summary": "; ".join(c.get("summaries") or []),
            })

        elif kind == "altered-death-record":
            triggers = ("record", "ledger", "timestamp", "estate", "docket", "audit", "archive", "death", "probate", "settlement")
            if tl and not any(w in tl for w in triggers):
                continue
            person_facts = set(c.get("facts") or [])
            public_facts = set(state.get("shown_facts") or [])
            ev_dr = _evidence_for_facts(conn, "altered-death-record", b, person_facts | public_facts, include_db_public=False)
            if state.get("registry_status") == "timestamp_review_open":
                says = (
                    f"The review ({ev_dr.join('short')}) is logged on the Civic Registry public docket, "
                    f"and routine estate closing is held pending verification."
                )
            elif state.get("registry_docket_flagged"):
                says = f"The review ({ev_dr.join('short')}) has been entered and will post to the Civic Registry docket shortly."
            else:
                says = f"We already put {ev_dr.join('short')} on the table for the archived estate file; it cannot be waved past as routine."
            return _with_dedup(sit_id, {
                "suppress_stale_cards": True,
                "says": says,
                "contradiction_summary": "; ".join(c.get("summaries") or []),
            })
    return None


def _public_summary_for_cargo_seal(conn: sqlite3.Connection, state: dict[str, Any], ship_name: str) -> dict[str, Any]:
    return {
        "ship": ship_name,
        "port_office_status": state.get("port_office_status") or "clean_on_file",
        "berth_board_clean_dropped": bool(state.get("berth_board_clean_dropped")),
        "posted_wage": state.get("posted_wage"),
        "applicant_holding_off": bool(state.get("applicant_holding_off")),
        "yard_status": state.get("yard_status"),
        "bank_status": state.get("bank_status"),
    }


# ---------------------------------------------------------------------------
# Player-visible public records projection (ZERO sealed leaks!)
# ---------------------------------------------------------------------------


def visible_public_records_for_place(
    conn: sqlite3.Connection,
    place_id: str,
) -> list[dict[str, Any]]:
    """Return ONLY public record postings visible at `place_id` right now.

    Strictly reflects state that has already posted publicly (never pending/hidden state).
    """
    postings: list[dict[str, Any]] = []
    for sit in _situation_contexts(conn):
        sid = sit["id"]
        tid = sit["template_id"]
        b = sit["bindings"]
        state = _load_record_state(conn, sid)
        if not state:
            continue

        if tid == "leaking-cargo-seal":
            port_office_id = _role_id(b, "port_office") or "port-office"
            berth_id = _role_id(b, "berth") or "berth-14"
            yard_id = _role_id(b, "yard") or "repair-yard"
            if place_id == port_office_id and state.get("port_office_status") == "flagged_dock_air":
                postings.append({
                    "record": "port_office_filing",
                    "item": state.get("ship_name") or _role_id(b, "ship"),
                    "status": "caveat_on_file",
                    "text": state.get("port_office_text") or "",
                })
            if place_id in ("docks-concourse", berth_id, "hiring-hall") and (
                state.get("berth_board_clean_dropped") or state.get("wage_raised")
            ):
                postings.append({
                    "record": "berth_board",
                    "item": state.get("ship_name") or _role_id(b, "ship"),
                    "status": "flagged" if state.get("berth_board_clean_dropped") else "wage_revised",
                    "wage": state.get("posted_wage"),
                    "text": state.get("berth_board_text") or "",
                    "rebuttal": state.get("captain_rebuttal") or "",
                })
            if place_id == yard_id and state.get("yard_status"):
                postings.append({
                    "record": "yard_slate",
                    "item": state.get("ship_name") or _role_id(b, "ship"),
                    "status": state.get("yard_status"),
                    "text": state.get("yard_text") or "",
                })
            if place_id == "claims-exchange" and state.get("bank_status"):
                postings.append({
                    "record": "credit_review",
                    "item": state.get("ship_name") or _role_id(b, "ship"),
                    "status": state.get("bank_status"),
                    "text": state.get("bank_text") or "",
                })

        elif tid == "drifting-claim-sale":
            exchange_id = _role_id(b, "exchange") or "claims-exchange"
            if place_id == exchange_id:
                if state.get("prospectus_status") == "amended_drift_disclosed" or state.get("claim_repriced"):
                    postings.append({
                        "record": "exchange_prospectus",
                        "item": state.get("claim_id") or "claim",
                        "status": "repriced" if state.get("claim_repriced") else "amended",
                        "text": state.get("exchange_board_text") or "",
                    })
                if state.get("escrow_status"):
                    postings.append({
                        "record": "escrow_review",
                        "item": state.get("claim_id") or "claim",
                        "status": state.get("escrow_status"),
                        "text": state.get("escrow_text") or "",
                    })

        elif tid == "altered-death-record":
            registry_id = _role_id(b, "registry") or "civic-registry"
            heir_desk_id = _role_id(b, "heir_desk") or "claims-exchange"
            if place_id == registry_id and state.get("registry_status") == "timestamp_review_open":
                postings.append({
                    "record": "registry_docket",
                    "item": "estate-archive-review",
                    "status": "review_open",
                    "text": state.get("registry_docket_text") or "",
                })
            if place_id == heir_desk_id and state.get("estate_hold_posted"):
                postings.append({
                    "record": "estate_hold",
                    "item": "probate-hold",
                    "status": "held",
                    "text": state.get("estate_hold_text") or "",
                })
    return postings


def all_active_public_record_board_entries(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Return every already-posted public record change for station boards (zero hidden data).

    Drops stale open-berth/yard postings once the ship has departed, arrived, been lost, or been repaired.
    """
    entries: list[dict[str, Any]] = []
    for sit in _situation_contexts(conn):
        sid = sit["id"]
        state = _load_record_state(conn, sid)
        if not state:
            continue
        ship_id = state.get("ship_id")
        ship_still_berthed = True
        ship_repaired = False
        if ship_id:
            srow = conn.execute("SELECT status FROM ships WHERE id = ?", (str(ship_id),)).fetchone()
            if srow is not None and str(srow["status"]) not in ("berthed", "docked"):
                ship_still_berthed = False
            ship_repaired = bool(get_attribute(conn, str(ship_id), "seal_repaired", False))

        if state.get("port_office_status") == "flagged_dock_air" and state.get("port_office_text") and not ship_repaired:
            entries.append({"category": "correction", "place": "port-office", "text": state["port_office_text"]})
        if ship_still_berthed and not ship_repaired and (state.get("berth_board_clean_dropped") or state.get("wage_raised")) and state.get("berth_board_text"):
            entries.append({"category": "correction", "place": "docks-concourse", "text": state["berth_board_text"]})
        if ship_still_berthed and state.get("captain_rebuttal"):
            entries.append({"category": "news", "place": "docks-concourse", "text": state["captain_rebuttal"]})
        if ship_still_berthed and not ship_repaired and state.get("yard_text"):
            entries.append({"category": "notice", "place": "repair-yard", "text": state["yard_text"]})
        if ship_still_berthed and state.get("bank_text"):
            entries.append({"category": "notice", "place": "claims-exchange", "text": state["bank_text"]})
        if state.get("exchange_board_text"):
            entries.append({"category": "correction", "place": "claims-exchange", "text": state["exchange_board_text"]})
        if state.get("escrow_text"):
            entries.append({"category": "notice", "place": "claims-exchange", "text": state["escrow_text"]})
        if state.get("registry_docket_text"):
            entries.append({"category": "correction", "place": "civic-registry", "text": state["registry_docket_text"]})
        if state.get("estate_hold_text"):
            entries.append({"category": "notice", "place": "claims-exchange", "text": state["estate_hold_text"]})
    return entries


# ---------------------------------------------------------------------------
# Player command: `show <fact-or-topic> --to <person>`
# ---------------------------------------------------------------------------


def _match_player_known_facts(
    conn: sqlite3.Connection,
    *,
    player_id: str,
    query: str,
) -> list[sqlite3.Row]:
    """Resolve one or more facts the player ALREADY knows by opaque ref, id, or plain words."""
    q = (query or "").strip()
    if not q:
        raise RefusalError("Specify what you want to show (a note ref or plain words about something you know)")

    exact = player_visible_fact_lookup(conn, player_id, q)
    if exact is not None and person_knows(conn, player_id, exact["id"]):
        return [exact]

    # Loose plain-word matching strictly against facts the player already holds claims for
    q_words = {w for w in q.lower().replace("-", " ").split() if len(w) >= 3}
    rows = conn.execute(
        """
        SELECT DISTINCT f.*
        FROM facts f
        JOIN knowledge_claims kc ON kc.fact_id = f.id
        WHERE kc.person_id = ?
        ORDER BY f.id ASC
        """,
        (player_id,),
    ).fetchall()
    scored: list[tuple[int, sqlite3.Row]] = []
    for r in rows:
        hay = f"{r['id']} {r['opaque_ref'] or ''} {r['summary']}".lower().replace("-", " ")
        hits = sum(1 for w in q_words if w in hay)
        if hits > 0:
            scored.append((hits, r))
    scored.sort(key=lambda x: (-x[0], str(x[1]["id"])))
    if not scored:
        raise RefusalError("You have not learned anything matching that to show")
    top = scored[0][0]
    return [r for s, r in scored if s >= max(1, top - 1)][:3]


def execute_show_fact(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    player_row: sqlite3.Row,
    recipient_row: sqlite3.Row,
    fact_query: str,
    sim_time: str,
) -> dict[str, Any]:
    """Show one or more known facts directly to a present resident, triggering any public-record consequences."""
    validate_live_interaction(conn, player_row, recipient_row, sim_time=sim_time, verb="show")
    facts = _match_player_known_facts(conn, player_id=str(player_row["id"]), query=fact_query)
    met_ids = met_person_ids(conn, str(player_row["id"]))

    shown_ids: list[str] = []
    shown_refs: list[str] = []
    for f in facts:
        fid = str(f["id"])
        relayed = latest_belief_for_relay(conn, str(player_row["id"]), fid)
        if relayed is None:
            continue
        event_log.append(
            sim_time=sim_time,
            event_type="dialogue_told",
            actor_id=player_row["id"],
            location_id=player_row["location_id"],
            visibility="public",
            payload={
                "to_person_id": recipient_row["id"],
                "fact_id": fid,
                "reveal_source": False,
            },
        )
        grant_claim(
            conn,
            event_log,
            sim_time=sim_time,
            person_id=str(recipient_row["id"]),
            fact_id=fid,
            source_type="told_by",
            source_person_id=str(player_row["id"]),
            belief=relayed[0],
            keep_source_private=False,
            visibility="private",
            location_id=str(player_row["location_id"]),
        )
        shown_ids.append(fid)
        shown_refs.append(str(f["opaque_ref"] or fid))

    if not shown_ids:
        raise RefusalError("You have not learned anything matching that to show")

    reactions = on_fact_shown(
        conn,
        event_log,
        player_id=str(player_row["id"]),
        recipient_id=str(recipient_row["id"]),
        fact_ids=shown_ids,
        sim_time=sim_time,
        place_id=str(player_row["location_id"]),
    )

    to_label = str(recipient_row["name"]) if str(recipient_row["id"]) in met_ids else str(recipient_row["opaque_ref"] or recipient_row["id"])
    return {
        "to": to_label,
        "shown_refs": shown_refs,
        "reactions": reactions,
        "summary": (
            " ".join(r["summary"] for r in reactions)
            if reactions
            else f"You laid out what you found for {to_label}."
        ),
    }
