"""Seventeenth additions Point 3 & Round-5 Fixes 1-2: Living, grounded station noticeboards.

Every posting is tied to a real, walkable `target_place` and an explicit
world lifecycle (time window, schedule, or claimable item state):
  - While active, physical items and live gatherings appear at `target_place`
    in `look`/`scene` (`board_items_here`) and claimable items can be taken
    with `board claim <id>`.
  - When an item is taken, finished, or past, the card either updates for 24h
    to state who took it and when (when publicly known) or comes down cleanly.
  - Also surfaces live public-record corrections (`records.py`) that drop off
    once superseded, plus strictly-public station news from the last 48h.

Sealed-secret invariant:
  Boards read ZERO hidden facts, ZERO hidden situation states, and ZERO
  private events. Paired sealed saves differing only in a secret produce
  identical board output until a public event or public filing occurs.
"""

from __future__ import annotations

from datetime import timedelta
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any

from methuselah.clock import (
    DEFAULT_START_TIME,
    add_duration,
    format_human_time,
    format_sim_time,
    parse_sim_time,
    weekday_and_minutes,
)
from methuselah.events import EventLog
from methuselah.gateways import pay_or_charge
from methuselah.knowledge import get_attribute
from methuselah.ledger import account_balance
from methuselah.operations import RefusalError
from methuselah.records import all_active_public_record_board_entries
from methuselah.world import get_meta

REPO_ROOT = Path(__file__).resolve().parents[1]
BOARDS_CONTENT_DIR = REPO_ROOT / "content" / "boards"

PLACES_WITH_BOARDS: frozenset[str] = frozenset({
    "docks-concourse",
    "hiring-hall",
    "berth-14",
    "berths-north",
    "port-office",
    "claims-exchange",
    "repair-yard",
    "old-company-decks-1",
    "old-company-decks-3",
    "inner-rings-commons",
    "middle-rings-plaza",
    "civic-registry",
    "outer-rings-terrace",
    "tram-gate-occator",
})

_CACHED_POSTINGS: list[dict[str, Any]] | None = None
_RESOLVED_NOTICE_HOURS = 24


def _load_community_postings(*, reload: bool = False) -> list[dict[str, Any]]:
    global _CACHED_POSTINGS
    if _CACHED_POSTINGS is not None and not reload:
        return _CACHED_POSTINGS
    items: list[dict[str, Any]] = []
    if BOARDS_CONTENT_DIR.is_dir():
        for path in sorted(BOARDS_CONTENT_DIR.glob("*.json")):
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(raw, list):
                    for entry in raw:
                        if isinstance(entry, dict) and entry.get("id") and entry.get("text"):
                            items.append(entry)
            except (ValueError, OSError):
                continue
    _CACHED_POSTINGS = items
    return items


def _stable_rank(seed: int, day_str: str, place_id: str, item_id: str) -> str:
    raw = f"{seed}:{day_str}:{place_id}:{item_id}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _parse_hhmm(hhmm: str) -> tuple[int, int]:
    parts = str(hhmm or "00:00").strip().split(":")
    return int(parts[0]), int(parts[1]) if len(parts) > 1 else 0


def _jitter_hours(seed: int, item_id: str) -> int:
    digest = hashlib.sha256(f"{seed}:life:{item_id}".encode("utf-8")).hexdigest()
    return int(digest[:2], 16) % 6


def _place_name(conn: sqlite3.Connection, place_id: str) -> str:
    row = conn.execute("SELECT name FROM places WHERE id = ?", (place_id,)).fetchone()
    return str(row["name"]) if row is not None else place_id


def _evaluate_posting_state(
    conn: sqlite3.Connection,
    spec: dict[str, Any],
    *,
    seed: int,
    sim_time: str,
) -> dict[str, Any] | None:
    """Evaluate a community posting's live state at `sim_time`.

    Returns None when the posting has not started yet or has come down after finishing/expiring.
    Otherwise returns a dict describing whether it is active, happening_now, claimed, or resolved.
    """
    pid = str(spec["id"])
    target_place = str(spec.get("target_place") or "")
    target_name = _place_name(conn, target_place) if target_place else ""
    now_dt = parse_sim_time(sim_time or DEFAULT_START_TIME)
    start_iso = get_meta(conn, "start_time", DEFAULT_START_TIME) or DEFAULT_START_TIME
    base_dt = parse_sim_time(start_iso)

    # 1. Explicit player claim takes precedence over time expiry
    claim = get_attribute(conn, "world", f"board_claim:{pid}", None)
    if isinstance(claim, dict) and claim.get("claimed_at"):
        claimed_dt = parse_sim_time(str(claim["claimed_at"]))
        if now_dt > claimed_dt + timedelta(hours=_RESOLVED_NOTICE_HOURS):
            return None
        who = str(claim.get("claimed_by") or "someone")
        when_s = format_human_time(str(claim["claimed_at"]))
        where_s = str(claim.get("place_name") or target_name or "the station")
        return {
            "id": pid,
            "category": str(spec.get("category") or "notice"),
            "title": str(spec.get("title") or ""),
            "status": "claimed",
            "active": False,
            "happening_now": False,
            "claimable": False,
            "target_place": target_place,
            "text": f"{spec.get('title')}: Taken at {where_s} on {when_s} by {who}.",
            "signed": str(spec.get("signed") or ""),
        }

    sched_kind = str(spec.get("schedule_kind") or "").strip().lower()
    if sched_kind in ("daily", "weekly", "once"):
        sh, sm = _parse_hhmm(str(spec.get("start_hhmm") or "00:00"))
        eh, em = _parse_hhmm(str(spec.get("end_hhmm") or "23:59"))
        start_mins = sh * 60 + sm
        end_mins = eh * 60 + em
        wd_now, mins_now = weekday_and_minutes(sim_time or DEFAULT_START_TIME)

        if sched_kind == "once":
            starts_day = int(spec.get("starts_day", 0) or 0)
            ev_date = (base_dt + timedelta(days=starts_day)).date()
            ev_start = base_dt.replace(year=ev_date.year, month=ev_date.month, day=ev_date.day, hour=sh, minute=sm, second=0)
            ev_end = base_dt.replace(year=ev_date.year, month=ev_date.month, day=ev_date.day, hour=eh, minute=em, second=0)
            if now_dt > ev_end:
                return None
            happening = ev_start <= now_dt <= ev_end
            return {
                "id": pid,
                "category": str(spec.get("category") or "notice"),
                "title": str(spec.get("title") or ""),
                "status": "happening_now" if happening else "active",
                "active": True,
                "happening_now": happening,
                "claimable": False,
                "target_place": target_place,
                "at_place_cue": str(spec.get("at_place_cue") or ""),
                "text": str(spec.get("text") or ""),
                "signed": str(spec.get("signed") or ""),
            }

        if sched_kind == "daily":
            happening = start_mins <= mins_now <= end_mins
            return {
                "id": pid,
                "category": str(spec.get("category") or "notice"),
                "title": str(spec.get("title") or ""),
                "status": "happening_now" if happening else "active",
                "active": True,
                "happening_now": happening,
                "claimable": bool(spec.get("claimable")),
                "price_scrip": int(spec.get("price_scrip", 0) or 0),
                "repeatable": bool(spec.get("repeatable")),
                "target_place": target_place,
                "at_place_cue": str(spec.get("at_place_cue") or ""),
                "text": str(spec.get("text") or ""),
                "signed": str(spec.get("signed") or ""),
            }

        # weekly
        want_wd = str(spec.get("weekday") or "").strip().lower()[:3]
        happening = (wd_now == want_wd) and (start_mins <= mins_now <= end_mins)
        return {
            "id": pid,
            "category": str(spec.get("category") or "notice"),
            "title": str(spec.get("title") or ""),
            "status": "happening_now" if happening else "active",
            "active": True,
            "happening_now": happening,
            "claimable": False,
            "target_place": target_place,
            "at_place_cue": str(spec.get("at_place_cue") or ""),
            "text": str(spec.get("text") or ""),
            "signed": str(spec.get("signed") or ""),
        }

    # One-time posting with starts_day + active_hours
    starts_day = int(spec.get("starts_day", 0) or 0)
    active_hours = int(spec.get("active_hours", 48) or 48)
    start_dt = base_dt + timedelta(days=starts_day)
    end_dt = start_dt + timedelta(hours=active_hours + _jitter_hours(seed, pid))

    if now_dt < start_dt:
        return None
    if now_dt <= end_dt:
        return {
            "id": pid,
            "category": str(spec.get("category") or "notice"),
            "title": str(spec.get("title") or ""),
            "status": "active",
            "active": True,
            "happening_now": bool(spec.get("at_place_cue")),
            "claimable": bool(spec.get("claimable")),
            "price_scrip": int(spec.get("price_scrip", 0) or 0),
            "repeatable": bool(spec.get("repeatable")),
            "target_place": target_place,
            "at_place_cue": str(spec.get("at_place_cue") or ""),
            "text": str(spec.get("text") or ""),
            "signed": str(spec.get("signed") or ""),
        }

    # Past its active window: either show a brief public resolution note (<=24h) or take the card down
    resolved_by = str(spec.get("resolved_by") or "").strip()
    if resolved_by and now_dt <= end_dt + timedelta(hours=_RESOLVED_NOTICE_HOURS):
        when_s = format_human_time(format_sim_time(end_dt))
        note = str(spec.get("resolved_note") or "Closed.").strip()
        return {
            "id": pid,
            "category": str(spec.get("category") or "notice"),
            "title": str(spec.get("title") or ""),
            "status": "resolved",
            "active": False,
            "happening_now": False,
            "claimable": False,
            "target_place": target_place,
            "text": f"{spec.get('title')}: {note} ({when_s}, {resolved_by}).",
            "signed": str(spec.get("signed") or ""),
        }
    return None


def _recent_public_news(
    conn: sqlite3.Connection,
    *,
    sim_time: str,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Gather recent strictly-public news of what ships and residents actually did (last 48h)."""
    cutoff = add_duration(sim_time, minutes=-48 * 60)
    rows = conn.execute(
        """
        SELECT seq, sim_time, event_type, actor_id, location_id, visibility, payload_json
        FROM events
        WHERE sim_time >= ? AND visibility = 'public'
          AND event_type IN (
            'ship_departed', 'ship_arrived', 'ship_lost', 'ship_status_changed',
            'heir_named', 'person_died', 'job_worked', 'course_completed'
          )
        ORDER BY seq DESC
        LIMIT 30
        """,
        (cutoff,),
    ).fetchall()

    news: list[dict[str, Any]] = []
    seen_texts: set[str] = set()
    for r in rows:
        if len(news) >= limit:
            break
        try:
            p = json.loads(r["payload_json"])
        except (ValueError, TypeError):
            continue
        et = str(r["event_type"])
        when = format_human_time(str(r["sim_time"]))
        txt = ""
        if et in ("ship_departed", "ship_arrived", "ship_lost", "ship_status_changed"):
            sid = str(p.get("ship_id") or "")
            srow = conn.execute("SELECT name FROM ships WHERE id = ?", (sid,)).fetchone()
            sname = str(srow["name"]) if srow is not None else sid
            if et == "ship_departed":
                txt = f"{sname} cleared dock outward bound ({when})."
            elif et == "ship_arrived":
                txt = f"{sname} arrived back on berth ({when})."
            elif et == "ship_lost":
                txt = f"{sname} posted overdue and presumed lost ({when})."
            elif et == "ship_status_changed" and str(p.get("status") or "") == "grounded":
                txt = f"{sname} grounded by Port Office pending clearance ({when})."
        elif et == "heir_named" and p.get("registered") and p.get("accepted"):
            pid = str(p.get("person_id") or "")
            hid = str(p.get("heir_id") or "")
            p_row = conn.execute("SELECT name FROM people WHERE id = ?", (pid,)).fetchone()
            h_row = conn.execute("SELECT name FROM people WHERE id = ?", (hid,)).fetchone()
            if p_row is not None and h_row is not None:
                txt = f"Registry docket: {p_row['name']} registered {h_row['name']} as heir ({when})."
        elif et == "person_died":
            pid = str(p.get("person_id") or "")
            p_row = conn.execute("SELECT name FROM people WHERE id = ?", (pid,)).fetchone()
            pname = str(p.get("name") or (p_row["name"] if p_row is not None else pid))
            cause = str(p.get("official_cause") or "").strip()
            txt = f"Public death notice: {pname} ({cause}, {when})." if cause else f"Public death notice: {pname} ({when})."
        elif et == "job_worked":
            jid = str(p.get("job_id") or "")
            jrow = conn.execute("SELECT title FROM jobs WHERE id = ?", (jid,)).fetchone()
            jtitle = str(jrow["title"]) if jrow is not None else jid
            txt = f"Shift tally posted: {jtitle} completed ({when})."
        elif et == "course_completed":
            cname = str(p.get("course_title") or p.get("course_id") or "station course")
            txt = f"Hiring Hall pass posted: {cname} certified ({when})."

        if txt and txt not in seen_texts:
            seen_texts.add(txt)
            news.append({"category": "news", "title": "Station news", "text": txt, "posted_at": str(r["sim_time"])})
    return news


def build_board_for_place(
    conn: sqlite3.Connection,
    *,
    place_id: str,
    sim_time: str,
    category: str | None = None,
    compact: bool = False,
) -> dict[str, Any]:
    """Build today's living noticeboard for `place_id` (grounded community life + live corrections + public news)."""
    seed = int(get_meta(conn, "seed", "1") or "1")
    day_str = (sim_time or "2260-08-14")[:10]
    place_name = _place_name(conn, place_id)

    all_specs = _load_community_postings()
    eligible_specs = [
        it for it in all_specs
        if place_id in (it.get("places") or [])
    ]
    if not eligible_specs:
        eligible_specs = list(all_specs)

    live_items: list[dict[str, Any]] = []
    for spec in eligible_specs:
        ev = _evaluate_posting_state(conn, spec, seed=seed, sim_time=sim_time)
        if ev is not None:
            live_items.append(ev)

    # Always keep recently claimed items visible on their board during the 24h notice window,
    # alongside a diverse daily selection across distinct categories.
    claimed_or_resolved = [it for it in live_items if it["status"] == "claimed"]
    active_pool = [it for it in live_items if it["status"] != "claimed"]
    ranked = sorted(active_pool, key=lambda it: _stable_rank(seed, day_str, place_id, str(it["id"])))

    picked: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    seen_cats: set[str] = set()
    target_count = 4 if compact else 7

    def _format_card(it: dict[str, Any]) -> dict[str, Any]:
        card: dict[str, Any] = {
            "id": str(it["id"]),
            "category": str(it["category"]),
            "title": str(it["title"]),
            "text": str(it["text"]),
            "signed": str(it.get("signed") or ""),
            "status": str(it["status"]),
        }
        if it.get("target_place"):
            card["target_place"] = str(it["target_place"])
        if it.get("claimable"):
            card["claimable"] = True
            if int(it.get("price_scrip") or 0) > 0:
                card["price_scrip"] = int(it["price_scrip"])
        return card

    for it in claimed_or_resolved:
        picked.append(_format_card(it))
        seen_ids.add(str(it["id"]))

    for it in ranked:
        if len(picked) >= target_count:
            break
        cat = str(it.get("category") or "notice")
        if cat not in seen_cats:
            seen_cats.add(cat)
            seen_ids.add(str(it["id"]))
            picked.append(_format_card(it))
    if len(picked) < target_count:
        for it in ranked:
            if len(picked) >= target_count:
                break
            if str(it["id"]) in seen_ids:
                continue
            seen_ids.add(str(it["id"]))
            picked.append(_format_card(it))

    # Add live public corrections / record updates relevant to this board (or concourse hub)
    corrections: list[dict[str, Any]] = []
    for entry in all_active_public_record_board_entries(conn):
        if place_id in ("docks-concourse", entry["place"]):
            corrections.append({
                "category": entry["category"],
                "title": "Public filing update" if entry["category"] == "correction" else "Station notice",
                "text": entry["text"],
            })

    # Add recent public world news (ships, certified passes, public deaths, registered heirs)
    news = _recent_public_news(conn, sim_time=sim_time, limit=(2 if compact else 5))

    postings = corrections + picked + news
    if category:
        cat_low = category.strip().lower().replace("-", "_").replace(" ", "_")
        postings = [p for p in postings if cat_low in str(p.get("category") or "").lower()]

    return {
        "place": place_id,
        "place_name": place_name,
        "day": day_str,
        "postings": postings,
    }


def visible_board_for_scene(
    conn: sqlite3.Connection,
    *,
    place_id: str,
    sim_time: str,
) -> list[dict[str, Any]] | None:
    """Return concise board postings for `scene`/`look` when `place_id` has a public noticeboard."""
    if place_id not in PLACES_WITH_BOARDS:
        return None
    board = build_board_for_place(conn, place_id=place_id, sim_time=sim_time, compact=True)
    return board["postings"] if board["postings"] else None


def visible_board_items_at_place(
    conn: sqlite3.Connection,
    *,
    place_id: str,
    sim_time: str,
) -> list[dict[str, Any]]:
    """Return active physical items or live gatherings actually present at `place_id` right now."""
    seed = int(get_meta(conn, "seed", "1") or "1")
    out: list[dict[str, Any]] = []
    for spec in _load_community_postings():
        if str(spec.get("target_place") or "") != place_id:
            continue
        ev = _evaluate_posting_state(conn, spec, seed=seed, sim_time=sim_time)
        if ev is None or not ev.get("active"):
            continue
        cue = str(ev.get("at_place_cue") or "").strip()
        if not cue:
            continue
        # Time-scheduled gatherings only appear physically while happening_now
        if spec.get("schedule_kind") in ("daily", "weekly", "once") and not ev.get("happening_now"):
            continue
        item: dict[str, Any] = {
            "id": ev["id"],
            "category": ev["category"],
            "title": ev["title"],
            "cue": cue,
        }
        if ev.get("claimable"):
            item["claimable"] = True
            if int(ev.get("price_scrip") or 0) > 0:
                item["price_scrip"] = int(ev["price_scrip"])
        out.append(item)
    return out


def claim_board_item(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    player_row: sqlite3.Row,
    posting_id: str,
    sim_time: str,
) -> dict[str, Any]:
    """Claim/pick up a live claimable board item when standing at its `target_place`."""
    pid_norm = (posting_id or "").strip().lower()
    spec = next((s for s in _load_community_postings() if str(s.get("id") or "").lower() == pid_norm), None)
    if spec is None:
        raise RefusalError("There is no posted item by that name here.")
    target_place = str(spec.get("target_place") or "")
    target_name = _place_name(conn, target_place) if target_place else ""
    if str(player_row["location_id"]) != target_place:
        raise RefusalError(f"That item is not here; check {target_name} instead.")

    seed = int(get_meta(conn, "seed", "1") or "1")
    ev = _evaluate_posting_state(conn, spec, seed=seed, sim_time=sim_time)
    if ev is None:
        raise RefusalError("That item is no longer here—it has already been picked up or cleared.")
    if ev.get("status") in ("claimed", "resolved"):
        raise RefusalError(ev["text"])
    if not ev.get("claimable"):
        raise RefusalError(f"'{spec.get('title')}' cannot be taken directly off the shelf here.")
    if spec.get("schedule_kind") in ("daily", "weekly", "once") and not ev.get("happening_now"):
        raise RefusalError(f"'{spec.get('title')}' is not set out right now; check its posted hours.")

    price = int(spec.get("price_scrip", 0) or 0)
    if price > 0:
        bal = account_balance(conn, str(player_row["id"]))
        if bal < price:
            raise RefusalError(f"Insufficient funds: have {bal} scrip, need {price} scrip")
        pay_or_charge(
            conn,
            event_log,
            sim_time=sim_time,
            from_account=str(player_row["id"]),
            to_account="civic:treasury",
            amount=price,
            description=f"Board listing: {spec.get('title') or spec['id']}",
            entry_type="payment",
            actor_id=str(player_row["id"]),
            location_id=target_place,
        )

    player_name = str(player_row["name"])
    item_label = str(spec.get("item_label") or spec.get("title") or spec["id"])
    claim_val = {
        "claimed_by": player_name,
        "claimed_by_id": str(player_row["id"]),
        "claimed_at": sim_time,
        "place_id": target_place,
        "place_name": target_name,
        "paid": price,
        "item_label": item_label,
    }
    if not bool(spec.get("repeatable")):
        event_log.append(
            sim_time=sim_time,
            event_type="attribute_set",
            actor_id=str(player_row["id"]),
            location_id=target_place,
            visibility="public",
            payload={
                "subject_id": "world",
                "key": f"board_claim:{spec['id']}",
                "value": claim_val,
            },
        )
    event_log.append(
        sim_time=sim_time,
        event_type="attribute_set",
        actor_id=str(player_row["id"]),
        location_id=target_place,
        visibility="public",
        payload={
            "subject_id": str(player_row["id"]),
            "key": f"board_owned:{spec['id']}",
            "value": {
                "id": str(spec["id"]),
                "title": str(spec.get("title") or spec["id"]),
                "item_label": item_label,
                "paid": price,
                "claimed_at": sim_time,
                "place_id": target_place,
            },
        },
    )
    paid_bit = f" for {price} scrip" if price > 0 else ""
    event_log.append(
        sim_time=sim_time,
        event_type="notice_observed",
        actor_id=str(player_row["id"]),
        location_id=target_place,
        visibility="public",
        payload={
            "text": f"Claimed '{item_label}' at {target_name}{paid_bit}.",
            "board_item_id": str(spec["id"]),
        },
    )
    card_bit = (
        " The shelf remains stocked for other readers."
        if bool(spec.get("repeatable"))
        else " The board card now notes you took it."
    )
    return {
        "claimed": True,
        "id": str(spec["id"]),
        "title": str(spec["title"]),
        "item_label": item_label,
        "paid": price,
        "balance": account_balance(conn, str(player_row["id"])),
        "place": target_place,
        "place_name": target_name,
        "time": sim_time,
        "summary": f"You claimed '{item_label}' at {target_name}{paid_bit}.{card_bit}",
    }
