"""Seventeenth additions Point 3: The boards carry life, not only wages.

Combines:
  1. Daily-rotating community slips loaded from `content/boards/*.json`
     (lost & found, names/messages, rooms, music & gatherings, warnings,
     complaints, thanks, things for sale) — deterministic per (seed, day, place).
  2. Live public corrections from `methuselah/records.py` (berth monitor
     dropping 'clean', wage moves, Oyelaran's rebuttal, yard standby notes,
     Claims Exchange prospectus addenda, Civic Registry docket holds).
  3. Live public news of what residents and ships actually did over the last
     48 hours (public ship departures/arrivals/groundings, registered heirs,
     completed public shifts, public deaths, public non-secret traces).

Sealed-secret invariant:
  Boards read ZERO hidden facts, ZERO hidden situation states, and ZERO
  private events. Paired sealed saves differing only in a secret produce
  identical board output until a public event or public filing occurs.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any

from methuselah.clock import add_duration, format_human_time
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
    "old-company-decks-3",
    "inner-rings-commons",
    "middle-rings-plaza",
    "civic-registry",
    "outer-rings-terrace",
    "tram-gate-occator",
})

_CACHED_POSTINGS: list[dict[str, Any]] | None = None


def _load_community_postings() -> list[dict[str, Any]]:
    global _CACHED_POSTINGS
    if _CACHED_POSTINGS is not None:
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
    """Build today's living noticeboard for `place_id` (community life + corrections + public news)."""
    seed = int(get_meta(conn, "seed", "1") or "1")
    day_str = (sim_time or "2260-08-14")[:10]
    place_row = conn.execute("SELECT id, name FROM places WHERE id = ?", (place_id,)).fetchone()
    place_name = str(place_row["name"]) if place_row is not None else place_id

    all_items = _load_community_postings()
    eligible = [
        it for it in all_items
        if place_id in (it.get("places") or [])
    ]
    if not eligible:
        eligible = list(all_items)

    # Pick a diverse daily selection across distinct categories so the board is never one-note!
    ranked = sorted(eligible, key=lambda it: _stable_rank(seed, day_str, place_id, str(it["id"])))
    picked: list[dict[str, Any]] = []
    seen_cats: set[str] = set()
    target_count = 4 if compact else 7

    for it in ranked:
        cat = str(it.get("category") or "notice")
        if cat not in seen_cats:
            seen_cats.add(cat)
            picked.append({
                "id": str(it["id"]),
                "category": cat,
                "title": str(it.get("title") or ""),
                "text": str(it["text"]),
                "signed": str(it.get("signed") or ""),
            })
            if len(picked) >= target_count:
                break
    if len(picked) < target_count:
        picked_ids = {p["id"] for p in picked}
        for it in ranked:
            if str(it["id"]) in picked_ids:
                continue
            picked.append({
                "id": str(it["id"]),
                "category": str(it.get("category") or "notice"),
                "title": str(it.get("title") or ""),
                "text": str(it["text"]),
                "signed": str(it.get("signed") or ""),
            })
            if len(picked) >= target_count:
                break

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
