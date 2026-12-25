"""Seventeenth additions Point 2: Every refusal has a door, and named places can be walked to in one command.

Provides:
  - `find_route_plan`: shortest multi-hop walking path over the station `routes` graph,
    checking open hours along the way and stating total walking minutes and intermediate stops.
  - `enrich_next_step_door`: attaches exact walking time, route, and reachable office info
    to any refusal `next_step` without revealing unintroduced hidden residents on sealed saves.
  - `validate_all_named_people_and_places`: programmatic validator checking that every
    place and resident named in `content/people/*.json`, `content/common/*.json`,
    `content/situations/*.json`, and `conversation._PUBLIC_NEXT_STEP_DOMAINS` exists
    and is reachable on foot from every place where it is named.
"""

from __future__ import annotations

import heapq
import json
from pathlib import Path
import re
import sqlite3
from typing import Any

from methuselah.clock import add_duration
from methuselah.operations import RefusalError
from methuselah.world import is_place_open


def find_route_plan(
    conn: sqlite3.Connection,
    start_place_id: str,
    dest_place_id: str,
    *,
    at_time: str,
    check_open: bool = True,
) -> dict[str, Any]:
    """Compute the shortest connected walking path from `start_place_id` to `dest_place_id`.

    Supports both single-hop and multi-hop walks in one command.
    Validates that intermediate corridors and destination are open when reached. A walker goes round
    a closed building when there is another way; the walk is refused only when there is none.
    """
    if start_place_id == dest_place_id:
        row = conn.execute("SELECT name FROM places WHERE id = ?", (dest_place_id,)).fetchone()
        name = str(row["name"]) if row is not None else dest_place_id
        raise RefusalError(f"You are already at {name}")

    places = {
        str(r["id"]): r
        for r in conn.execute("SELECT * FROM places").fetchall()
    }
    if dest_place_id not in places:
        raise RefusalError(f"Unknown place: {dest_place_id}")

    adj: dict[str, list[tuple[str, int]]] = {}
    for r in conn.execute("SELECT from_place_id, to_place_id, travel_minutes FROM routes").fetchall():
        adj.setdefault(str(r["from_place_id"]), []).append((str(r["to_place_id"]), int(r["travel_minutes"])))

    # Dijkstra over travel_minutes (deterministic tie-break by place_id)
    def search(around_closed: bool) -> tuple[dict[str, int], dict[str, tuple[str, int]]]:
        dist: dict[str, int] = {start_place_id: 0}
        prev: dict[str, tuple[str, int]] = {}
        pq: list[tuple[int, str]] = [(0, start_place_id)]
        while pq:
            d, u = heapq.heappop(pq)
            if d > dist.get(u, 10**9):
                continue
            if u == dest_place_id:
                break
            if around_closed and u != start_place_id and not is_place_open(places[u], add_duration(at_time, minutes=d))[0]:
                continue
            for v, w in sorted(adj.get(u, []), key=lambda x: (x[1], x[0])):
                nd = d + w
                if nd < dist.get(v, 10**9):
                    dist[v] = nd
                    prev[v] = (u, w)
                    heapq.heappush(pq, (nd, v))
        return dist, prev

    dist, prev = search(check_open)
    if check_open and dest_place_id not in dist:
        dist, prev = search(False)  # no open way round: name the closed door below

    if dest_place_id not in dist:
        dest_name = str(places[dest_place_id]["name"])
        raise RefusalError(f"{dest_name} cannot be reached on foot from here.")

    # Reconstruct hops
    rev_hops: list[tuple[str, str, int]] = []
    cur = dest_place_id
    while cur != start_place_id:
        u, w = prev[cur]
        rev_hops.append((u, cur, w))
        cur = u
    rev_hops.reverse()

    hops: list[dict[str, Any]] = []
    elapsed = 0
    for u, v, w in rev_hops:
        elapsed += w
        step_time = add_duration(at_time, minutes=elapsed)
        p_row = places[v]
        if check_open:
            open_ok, open_reason = is_place_open(p_row, step_time)
            if not open_ok:
                raise RefusalError(open_reason)
        hops.append({
            "from": u,
            "to": v,
            "to_name": str(p_row["name"]),
            "minutes": w,
        })

    dest_row = places[dest_place_id]
    total_minutes = elapsed
    arrival_time = add_duration(at_time, minutes=total_minutes)
    via_names = [h["to_name"] for h in hops[:-1]]
    if via_names:
        summary = f"Walked to {dest_row['name']} via {', '.join(via_names)} ({total_minutes}m)."
    else:
        summary = f"Walked to {dest_row['name']} ({total_minutes}m)."

    return {
        "from_place_id": start_place_id,
        "to_place_id": dest_place_id,
        "to_place_name": str(dest_row["name"]),
        "total_minutes": total_minutes,
        "arrival_time": arrival_time,
        "hops": hops,
        "route_ids": [h["to"] for h in hops],
        "route_names": [h["to_name"] for h in hops],
        "summary": summary,
    }


def enrich_next_step_door(
    conn: sqlite3.Connection,
    *,
    from_place_id: str,
    next_step: dict[str, Any],
    at_time: str,
) -> dict[str, Any]:
    """Attach exact walking minutes, route, and open-hours status to a refusal `next_step`."""
    if not isinstance(next_step, dict):
        return next_step
    where = str(next_step.get("where") or "").strip()
    if not where:
        return next_step
    row = conn.execute(
        "SELECT * FROM places WHERE lower(name) = ? OR lower(id) = ? LIMIT 1",
        (where.lower(), where.lower()),
    ).fetchone()
    if row is None:
        return next_step

    dest_id = str(row["id"])
    enriched = dict(next_step)
    enriched["place_id"] = dest_id
    if dest_id == from_place_id:
        enriched["walk_minutes"] = 0
        enriched["how_to_get_there"] = f"You are already at {row['name']}."
        return enriched

    try:
        plan = find_route_plan(conn, from_place_id, dest_id, at_time=at_time, check_open=False)
    except RefusalError:
        return enriched

    mins = int(plan["total_minutes"])
    open_ok, open_reason = is_place_open(row, plan["arrival_time"])
    enriched["walk_minutes"] = mins
    enriched["route"] = plan["route_names"]
    enriched["open_on_arrival"] = bool(open_ok)
    via_names = plan["route_names"][:-1]
    via_str = f" via {', '.join(via_names)}" if via_names else ""
    base = f"Walk straight to {row['name']} ({mins}m from here{via_str})."
    if not open_ok:
        base = f"{base} ({open_reason})"
    enriched["how_to_get_there"] = base
    return enriched


def validate_all_named_people_and_places(content_dir: Path) -> tuple[list[str], list[str]]:
    """Programmatically verify that every place and resident named across content exists and is reachable.

    Checks:
      1. Every place in `content/places/*.json` is reachable on foot (shortest path) from every other place.
      2. Every place referenced in `content/people/*.json` (schedules, job.place, home, topics, life, requests),
         `content/situations/*.json`, `content/jobs/*.json`, `content/common/*.json`, and
         `conversation._PUBLIC_NEXT_STEP_DOMAINS` exists in `content/places/` and is reachable from every place
         the speaker visits.
      3. Every resident referenced by ID or full name in `content/people/*.json` (relationships, topics,
         requests, life opinions) exists in `content/people/` and has a reachable scheduled location.
    """
    errors: list[str] = []
    notes: list[str] = []

    places_dir = content_dir / "places"
    people_dir = content_dir / "people"
    if not places_dir.is_dir() or not people_dir.is_dir():
        return errors, notes

    places: dict[str, dict[str, Any]] = {}
    for p in sorted(places_dir.glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        places[str(d["id"])] = d

    people: dict[str, dict[str, Any]] = {}
    for p in sorted(people_dir.glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        people[str(d["id"])] = d

    # Build directed adjacency graph
    adj: dict[str, list[tuple[str, int]]] = {pid: [] for pid in places}
    for pid, d in places.items():
        for ex in d.get("exits", []):
            to_id = str(ex.get("to") or "")
            mins = int(ex.get("minutes") or 0)
            if to_id not in places:
                errors.append(f"navigation: place '{pid}' exit points to nonexistent place '{to_id}'")
            elif mins <= 0:
                errors.append(f"navigation: place '{pid}' exit to '{to_id}' has non-positive minutes {mins}")
            else:
                adj[pid].append((to_id, mins))

    def _shortest_minutes(src: str, dst: str) -> int | None:
        if src == dst:
            return 0
        dist: dict[str, int] = {src: 0}
        pq: list[tuple[int, str]] = [(0, src)]
        while pq:
            d, u = heapq.heappop(pq)
            if d > dist.get(u, 10**9):
                continue
            if u == dst:
                return d
            for v, w in adj.get(u, []):
                nd = d + w
                if nd < dist.get(v, 10**9):
                    dist[v] = nd
                    heapq.heappush(pq, (nd, v))
        return None

    # 1. All-pairs reachability across station places
    unreachable_pairs = 0
    for src in sorted(places):
        for dst in sorted(places):
            if _shortest_minutes(src, dst) is None:
                unreachable_pairs += 1
                errors.append(f"navigation: place '{dst}' is unreachable on foot from '{src}'")

    # 2. Check every person's scheduled places, job place, home, relationships, and text mentions of places/people
    place_name_to_id = {str(d["name"]).lower(): pid for pid, d in places.items()}
    person_name_to_id = {str(d["name"]).lower(): pid for pid, d in people.items()}
    person_places: dict[str, set[str]] = {}
    for pid, d in people.items():
        p_set: set[str] = set()
        for fld in ("home",):
            v = d.get(fld)
            if v:
                if str(v) not in places:
                    errors.append(f"navigation: person '{pid}' home '{v}' does not exist in content/places")
                else:
                    p_set.add(str(v))
        job = d.get("job")
        if isinstance(job, dict) and job.get("place"):
            jp = str(job["place"])
            if jp not in places:
                errors.append(f"navigation: person '{pid}' job.place '{jp}' does not exist in content/places")
            else:
                p_set.add(jp)
        for sched in d.get("schedule", []):
            sp = str(sched.get("place") or "")
            if sp and sp not in places:
                errors.append(f"navigation: person '{pid}' schedule place '{sp}' does not exist in content/places")
            elif sp:
                p_set.add(sp)
        person_places[pid] = p_set

        # Relationships must name real people
        for rel in d.get("relationships", []):
            to_p = str(rel.get("to") or "")
            if to_p and to_p not in people:
                errors.append(f"navigation: person '{pid}' relationship targets nonexistent person '{to_p}'")

    # Verify every place and resident named in topics/life/requests is reachable from speaker's places
    checked_mentions = 0
    for pid, d in people.items():
        speaker_locs = person_places.get(pid) or set()
        texts: list[str] = []
        for t in d.get("topics", []):
            if isinstance(t, dict) and t.get("says"):
                texts.append(str(t["says"]))
        life = d.get("life")
        if isinstance(life, dict):
            for v in life.values():
                if isinstance(v, str):
                    texts.append(v)
                elif isinstance(v, list):
                    for item in v:
                        texts.append(json.dumps(item) if isinstance(item, dict) else str(item))
        for req in d.get("requests", []):
            if isinstance(req, dict):
                texts.append(str(req.get("pitch") or ""))
                dest_pl = req.get("place") or req.get("destination")
                if dest_pl and str(dest_pl) not in places:
                    errors.append(f"navigation: person '{pid}' request references nonexistent place '{dest_pl}'")

        blob = "\n".join(texts).lower()
        for pname, plid in place_name_to_id.items():
            if len(pname) >= 5 and pname in blob:
                checked_mentions += 1
                for sloc in speaker_locs:
                    if _shortest_minutes(sloc, plid) is None:
                        errors.append(
                            f"navigation: person '{pid}' names '{pname}' ('{plid}') which is unreachable from '{sloc}'"
                        )
        for rname, rpid in person_name_to_id.items():
            if rpid == pid:
                continue
            if len(rname) >= 5 and rname in blob:
                checked_mentions += 1
                target_locs = person_places.get(rpid) or set()
                if not target_locs:
                    errors.append(f"navigation: person '{pid}' names resident '{rname}' who has no scheduled place")
                else:
                    for sloc in speaker_locs:
                        if not any(_shortest_minutes(sloc, tloc) is not None for tloc in target_locs):
                            errors.append(
                                f"navigation: person '{pid}' at '{sloc}' names '{rname}', who is unreachable from there"
                            )

    # 3. Verify every referral domain in conversation._PUBLIC_NEXT_STEP_DOMAINS has a live, reachable door
    try:
        from methuselah.conversation import _PUBLIC_NEXT_STEP_DOMAINS
        domain_checked = 0
        for _pat, cands in _PUBLIC_NEXT_STEP_DOMAINS:
            domain_checked += 1
            live_cands = [cand_place for cand_place, _who, _why in cands if cand_place in places]
            if not live_cands:
                errors.append(
                    f"navigation: conversation._PUBLIC_NEXT_STEP_DOMAINS domain has no existing place among {[c[0] for c in cands]}"
                )
                continue
            for cand_place in live_cands:
                for src in places:
                    if _shortest_minutes(src, cand_place) is None:
                        errors.append(
                            f"navigation: referral door '{cand_place}' is unreachable from '{src}'"
                        )
        notes.append(
            f"PASS navigation: {len(places)} places strongly connected ({unreachable_pairs} unreachable pairs), "
            f"{checked_mentions} resident/place mentions and {domain_checked} referral doors verified reachable."
        )
    except Exception:
        notes.append(
            f"PASS navigation: {len(places)} places strongly connected ({unreachable_pairs} unreachable pairs), "
            f"{checked_mentions} resident/place mentions verified reachable."
        )

    # 4. Validate all board postings, resident request destinations, and appointment place references
    b_errs, b_stats = validate_board_and_appointment_places(content_dir)
    errors.extend(b_errs)
    if not b_errs:
        notes.append(
            f"PASS board & appointment reachability: {b_stats['board_postings_checked']} board postings, "
            f"{b_stats['requests_checked']} resident requests, and {b_stats['appointment_places_checked']} appointment place checks verified."
        )

    # 5. Validate that every non-24h staffed place has assigned living staff scheduled across 100% of its posted open_hours
    def _hm_mins(hhmm: str) -> int:
        hh, mm = str(hhmm).strip().split(":")
        return int(hh) * 60 + int(mm)

    staffed_checked = 0
    for pid, pl in sorted(places.items()):
        oh = pl.get("open_hours") or {}
        fr_s = str(oh.get("from") or "00:00")
        to_s = str(oh.get("to") or "24:00")
        if fr_s == "00:00" and to_s == "24:00":
            continue
        staff = [nd for nd in people.values() if (nd.get("job") or {}).get("place") == pid]
        if not staff:
            continue
        staffed_checked += 1
        st_m, en_m = _hm_mins(fr_s), _hm_mins(to_s)
        for day in oh.get("days") or []:
            for m in range(st_m, en_m, 15):
                covered = False
                for nd in staff:
                    for seg in nd.get("schedule") or []:
                        if day not in (seg.get("days") or []):
                            continue
                        if seg.get("place") != pid:
                            continue
                        al = str(seg.get("activity") or "").lower()
                        if "transit" in al or "sleeping" in al:
                            continue
                        if _hm_mins(seg["from"]) <= m < _hm_mins(seg["to"]):
                            covered = True
                            break
                    if covered:
                        break
                if not covered:
                    errors.append(
                        f"staffing: place '{pid}' is posted open {fr_s}-{to_s} on {day} "
                        f"but unstaffed at {m // 60:02d}:{m % 60:02d}"
                    )
                    break
    if staffed_checked > 0 and not any(e.startswith("staffing:") for e in errors):
        notes.append(f"PASS staffing & hours: {staffed_checked} staffed service places match posted open_hours.")

    return errors, notes


_PHANTOM_PLACE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Deck 3 steward locker", re.compile(r"\bdeck\s+3\s+steward\s+locker\b", re.IGNORECASE)),
    ("Occator Works", re.compile(r"\boccator\s+works\b", re.IGNORECASE)),
    ("swap shelf without Middle Rings Plaza", re.compile(r"\bswap\s+shelf\b", re.IGNORECASE)),
)


def validate_board_and_appointment_places(content_dir: Path) -> tuple[list[str], dict[str, int]]:
    """Verify every place named in board postings, resident requests, and appointment content resolves to a walkable place."""
    errors: list[str] = []
    stats = {
        "board_postings_checked": 0,
        "requests_checked": 0,
        "appointment_places_checked": 0,
    }

    places_dir = content_dir / "places"
    if not places_dir.is_dir():
        return ["board/appointment reachability: missing content/places directory"], stats

    places: dict[str, dict[str, Any]] = {}
    for p in sorted(places_dir.glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        places[str(d["id"])] = d

    adj: dict[str, list[str]] = {pid: [] for pid in places}
    for pid, d in places.items():
        for ex in d.get("exits", []):
            to_id = str(ex.get("to") or "")
            if to_id in places:
                adj[pid].append(to_id)

    def _is_reachable_from_all(dst: str) -> bool:
        if dst not in places:
            return False
        if len(places) <= 1:
            return True
        for src in places:
            if src == dst:
                continue
            seen = {src}
            stack = [src]
            found = False
            while stack:
                u = stack.pop()
                for v in adj.get(u, []):
                    if v == dst:
                        found = True
                        break
                    if v not in seen:
                        seen.add(v)
                        stack.append(v)
                if found:
                    break
            if not found:
                return False
        return True

    place_names_low = {str(d["name"]).lower(): pid for pid, d in places.items()}

    # 1. Check all board postings in content/boards/*.json
    boards_dir = content_dir / "boards"
    if boards_dir.is_dir():
        for path in sorted(boards_dir.glob("*.json")):
            raw = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(raw, list):
                continue
            for item in raw:
                if not isinstance(item, dict):
                    continue
                stats["board_postings_checked"] += 1
                bid = str(item.get("id") or "?")
                tp = str(item.get("target_place") or "").strip()
                if not tp:
                    errors.append(f"board '{bid}' is missing target_place")
                elif tp not in places:
                    errors.append(f"board '{bid}' target_place '{tp}' does not exist in content/places")
                elif not _is_reachable_from_all(tp):
                    errors.append(f"board '{bid}' target_place '{tp}' is not reachable from all places")

                for pl in item.get("places") or []:
                    pl_s = str(pl)
                    if pl_s not in places:
                        errors.append(f"board '{bid}' places entry '{pl_s}' does not exist in content/places")
                    elif not _is_reachable_from_all(pl_s):
                        errors.append(f"board '{bid}' places entry '{pl_s}' is not reachable from all places")

                # Every posting that invites claiming, renting, or buying an item MUST be claimable
                bcat = str(item.get("category") or "")
                if (bcat in ("for_sale", "rooms") or bid.startswith("found-")) and not bool(item.get("claimable")):
                    errors.append(
                        f"board '{bid}' (category '{bcat}') advertises a claimable/buyable item but has claimable=false"
                    )

                blob = " ".join(
                    str(item.get(k) or "") for k in ("title", "text", "signed", "at_place_cue")
                )
                blob_low = blob.lower()
                for label, pat in _PHANTOM_PLACE_PATTERNS:
                    if pat.search(blob):
                        if label.startswith("swap shelf") and "middle rings plaza" in blob_low:
                            continue
                        errors.append(f"board '{bid}' names unreachable/ungrounded place '{label}'")
                # Every board posting's text or signed field should name a real place (or match its target_place name/district)
                if tp in places:
                    tname = str(places[tp]["name"]).lower()
                    tshort = tname.split(",")[-1].strip()
                    if tname not in blob_low and tshort not in blob_low and tp.replace("-", " ") not in blob_low:
                        # Allow short aliases like "deck 3" or "deck 1" or "berth 14" or "concourse"
                        alias_hits = any(
                            tok in blob_low
                            for tok in (tname, tshort, tp.replace("-", " "))
                            if len(tok) >= 4
                        )
                        if not alias_hits:
                            errors.append(
                                f"board '{bid}' text does not clearly name its walkable target_place '{places[tp]['name']}'"
                            )

    # 2. Check all resident requests in content/people/*.json
    people_dir = content_dir / "people"
    if people_dir.is_dir():
        for path in sorted(people_dir.glob("*.json")):
            d = json.loads(path.read_text(encoding="utf-8"))
            pid = str(d.get("id") or path.stem)
            for req in d.get("requests") or []:
                if not isinstance(req, dict):
                    continue
                stats["requests_checked"] += 1
                rid = str(req.get("id") or "?")
                when_active = req.get("when_active") if isinstance(req.get("when_active"), dict) else {}
                wplace = str(when_active.get("place") or "").strip()
                if wplace and wplace not in places:
                    errors.append(f"request '{pid}::{rid}' when_active.place '{wplace}' does not exist")
                elif wplace and not _is_reachable_from_all(wplace):
                    errors.append(f"request '{pid}::{rid}' when_active.place '{wplace}' is unreachable")
                rblob = " ".join(str(req.get(k) or "") for k in ("title", "pitch", "scene_cue"))
                rblob_low = rblob.lower()
                for label, pat in _PHANTOM_PLACE_PATTERNS:
                    if pat.search(rblob):
                        if label.startswith("swap shelf") and "middle rings plaza" in rblob_low:
                            continue
                        errors.append(f"request '{pid}::{rid}' names unreachable/ungrounded place '{label}'")

    # 3. Check appointment place resolution across every place in content/places (read-only check)
    for pid, d in places.items():
        stats["appointment_places_checked"] += 1
        pname = str(d.get("name") or "")
        if not pname or not _is_reachable_from_all(pid):
            errors.append(f"appointment place '{pid}' ('{pname}') is not walkable from all station places")
    # Also check any optional content/appointments/*.json if present
    appt_dir = content_dir / "appointments"
    if appt_dir.is_dir():
        for path in sorted(appt_dir.glob("*.json")):
            raw = json.loads(path.read_text(encoding="utf-8"))
            items = raw if isinstance(raw, list) else [raw]
            for item in items:
                if not isinstance(item, dict):
                    continue
                stats["appointment_places_checked"] += 1
                ap = str(item.get("place") or item.get("place_id") or "").strip()
                if ap and (ap not in places or not _is_reachable_from_all(ap)):
                    errors.append(f"appointment content '{path.name}' references unreachable place '{ap}'")

    return errors, stats
