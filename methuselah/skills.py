"""Skill growth from doing, shift events, proof gates, masters, apprenticeships, and heir inheritance.

Sixteenth additions (Parts 2, 3, 4, and 5):
- Skills belong to people and grow only from actual work, drills, exams, or training — never from waiting.
- Harder and unfamiliar work teaches faster than repeating easy work.
- Staleness sets in after a long break (>21 days unused) down to a muscle-memory floor; a few days of
  work sharpen it back quickly.
- Words in play (`novice`, `hand`, `competent`, `seasoned`, `expert`, `master`); numbers stay internal.
- Shifts are made of varied, non-repeating events (30-day no-repeat window) with visible improvement
  and coworker remarks.
- Higher jobs ask for proof: a certificate card, a skill rank, a written reference, or prior completed work.
- Masters accept apprentices for grounded reasons (trust, debt, fee, or need) and refuse in words otherwise.
- An heir who trained as the deceased's apprentice keeps `APPRENTICE_INHERITANCE_FRACTION` of the master's
  lead over them; an untrained heir starts fresh.
"""

from __future__ import annotations

from functools import lru_cache
import json
import re
import sqlite3
from typing import Any, Callable

from methuselah.clock import add_duration, deterministic_float, format_human_time, parse_sim_time, seconds_between
from methuselah.events import EventLog
from methuselah.gateways import (
    SHIP_DEPARTURE_EVENT_KINDS,
    assert_on_station_for_action,
    change_trust,
    pay_or_charge,
    require_acting_person,
)
from methuselah.ledger import account_balance
from methuselah.operations import RefusalError
from methuselah.refs import person_ref_token
from methuselah.world import effective_person_location, get_meta, is_place_open, people_at_place

# Single constant governing how much of a dead master's skill lead a trained apprentice heir keeps.
APPRENTICE_INHERITANCE_FRACTION: float = 0.5

# Rank thresholds (internal points; players only ever see rank words).
SKILL_RANKS: tuple[tuple[str, float, float], ...] = (
    # (rank_name, min_points, muscle_memory_floor)
    ("novice", 0.0, 0.0),
    ("hand", 20.0, 14.0),
    ("competent", 60.0, 42.0),
    ("seasoned", 175.0, 130.0),
    ("expert", 340.0, 265.0),
    ("master", 820.0, 640.0),
)

RANK_ORDER: dict[str, int] = {name: idx for idx, (name, _, _) in enumerate(SKILL_RANKS)}
RANK_MIN_POINTS: dict[str, float] = {name: pts for name, pts, _ in SKILL_RANKS}

# Pay merit multipliers by rank. `novice` stays 1.00 so Day 1 shift pay never drifts.
SKILL_PAY_MULTIPLIERS: dict[str, float] = {
    "novice": 1.00,
    "hand": 1.08,
    "competent": 1.15,
    "seasoned": 1.22,
    "expert": 1.30,
    "master": 1.40,
}

# Difficulty anchors: repeating easy work above its anchor yields sharply diminishing returns.
DIFFICULTY_ANCHORS: dict[int, float] = {
    1: 110.0,
    2: 260.0,
    3: 440.0,
    4: 720.0,
}

STALENESS_GRACE_DAYS: float = 21.0
STALENESS_DECAY_PER_DAY: float = 0.45
MAX_SKILL_LEVEL: float = 1000.0
SHIFT_EVENT_NO_REPEAT_DAYS: int = 31
APPRENTICE_SESSION_HOURS: int = 3
APPRENTICE_REFERENCE_SESSIONS: int = 3
APPRENTICE_REFERENCE_HOURS: int = APPRENTICE_SESSION_HOURS * APPRENTICE_REFERENCE_SESSIONS


def teacher_bench_hours(
    conn: sqlite3.Connection,
    person_row: sqlite3.Row | None,
) -> tuple[str | None, str | None, str]:
    """Return (workplace_id, workplace_name, bench_hours) from a master's real schedule."""
    if person_row is None:
        return None, None, ""
    pid = str(person_row["id"] if "id" in person_row.keys() else person_row["person_id"])
    workplace_id = str(person_row["job_place_id"] or "").strip() or None
    workplace_name: str | None = None
    if workplace_id:
        prow = conn.execute("SELECT name FROM places WHERE id = ?", (workplace_id,)).fetchone()
        workplace_name = str(prow["name"]) if prow is not None else workplace_id
    if not workplace_id:
        return None, None, ""
    slots = conn.execute(
        "SELECT from_minute, to_minute, location_id, activity FROM schedules WHERE person_id = ? ORDER BY from_minute ASC, id ASC",
        (pid,),
    ).fetchall()
    spans: list[tuple[int, int]] = []
    for entry in slots:
        if str(entry["location_id"] or "") != workplace_id:
            continue
        act_low = str(entry["activity"] or "").lower()
        if "sleeping" in act_low or "transit" in act_low or "off shift" in act_low:
            continue
        fm = int(entry["from_minute"])
        tm = int(entry["to_minute"])
        if tm > fm:
            spans.append((fm, tm))
    if not spans:
        return workplace_id, workplace_name, ""
    unique_spans = sorted(set(spans))
    merged: list[list[int]] = []
    for fm, tm in unique_spans:
        if merged and merged[-1][1] >= fm:
            merged[-1][1] = max(merged[-1][1], tm)
        else:
            merged.append([fm, tm])

    def _fmt(mins: int) -> str:
        return f"{mins // 60:02d}:{mins % 60:02d}"

    hours_str = ", ".join(f"{_fmt(a)}-{_fmt(b)}" for a, b in merged)
    return workplace_id, workplace_name, hours_str


def next_rank_progress(
    conn: sqlite3.Connection,
    person_id: str,
    skill_id: str,
    sim_time: str,
    *,
    master_id: str | None = None,
) -> dict[str, Any]:
    """Return concrete current/next rank, physical craft standard, and estimated 3h sessions."""
    catalog = skill_catalog(conn)
    sdef = catalog.get(skill_id) or {}
    st = effective_skill_state(conn, person_id, skill_id, sim_time)
    cur_rank = str(st["rank"])
    cur_lvl = float(st["level"])
    cur_idx = RANK_ORDER.get(cur_rank, 0)
    if cur_idx + 1 >= len(SKILL_RANKS):
        return {
            "current_rank": cur_rank,
            "next_rank": None,
            "next_rank_standard": None,
            "estimated_sessions_to_next_rank": 0,
            "estimated_hours_to_next_rank": 0,
        }
    nxt_rank, nxt_min, _ = SKILL_RANKS[cur_idx + 1]
    standard: str | None = None
    imp_cues = sdef.get("improvement_cues") or {}
    not_cues = sdef.get("noticed_cues") or {}
    for bucket in (imp_cues, not_cues):
        if isinstance(bucket, dict) and bucket.get(nxt_rank):
            val = bucket[nxt_rank]
            standard = str(val[0] if isinstance(val, list) and val else val).strip()
            if standard:
                break
    if not standard:
        standard = f"Consistent, independent {nxt_rank}-grade work in {sdef.get('name', skill_id).lower()}."

    # Simulate realistic 3h guided sessions from current level to next rank threshold
    diff = 3
    mentor_mult = 1.45 if master_id else 1.0
    if master_id:
        m_lvl = effective_skill_level(conn, master_id, skill_id, sim_time)
        diff = 4 if m_lvl >= 550 else (3 if m_lvl >= 320 else 2)
    fam_mult = _family_synergy_multiplier(conn, person_id, skill_id, sim_time)
    sim_lvl = cur_lvl
    sim_peak = max(float(st["peak_level"]), cur_lvl)
    sim_count = int(st["practice_count"])
    sessions = 0
    while sim_lvl < nxt_min and sessions < 60:
        gain = compute_practice_gain(
            current_level=sim_lvl,
            peak_level=sim_peak,
            difficulty=diff,
            hours=float(APPRENTICE_SESSION_HOURS),
            family_mult=fam_mult,
            mentor_mult=mentor_mult,
            unfamiliar_bonus=(sim_count < 3),
        )
        if gain <= 0:
            break
        sim_lvl += gain
        sim_peak = max(sim_peak, sim_lvl)
        sim_count += 1
        sessions += 1
    sessions = max(1, sessions)
    return {
        "current_rank": cur_rank,
        "next_rank": nxt_rank,
        "next_rank_standard": standard,
        "estimated_sessions_to_next_rank": sessions,
        "estimated_hours_to_next_rank": sessions * APPRENTICE_SESSION_HOURS,
    }


def time_of_day_bucket(sim_time: str) -> str:
    """Return 'morning', 'afternoon', 'evening', or 'night' for an ISO simulation timestamp."""
    try:
        hour = parse_sim_time(sim_time).hour
    except Exception:
        return "morning"
    if 5 <= hour < 12:
        return "morning"
    if 12 <= hour < 17:
        return "afternoon"
    if 17 <= hour < 22:
        return "evening"
    return "night"


def describe_person_naturally(
    conn: sqlite3.Connection,
    viewer_id: str,
    target_id: str,
    *,
    capitalize: bool = False,
    include_workplace: bool = False,
    storyteller: bool = False,
) -> str:
    """Return target's name if met/deceased/self/storyteller, else the natural description `look` uses.

    Never returns raw opaque refs like `person-9` in prose.
    """
    row = conn.execute(
        "SELECT id, name, appearance, age, job_place_id, status FROM people WHERE id = ?",
        (target_id,),
    ).fetchone()
    if row is None:
        return "Someone" if capitalize else "someone"
    is_met = storyteller or target_id == viewer_id or row["status"] != "alive"
    if not is_met and viewer_id:
        met_row = conn.execute(
            "SELECT 1 FROM met_people WHERE player_id = ? AND person_id = ? LIMIT 1",
            (viewer_id, target_id),
        ).fetchone()
        is_met = met_row is not None
    if is_met:
        return str(row["name"] or target_id)

    desc = str(row["appearance"] or "").strip().rstrip(". ")
    if not desc:
        desc = f"a resident in their {(int(row['age'] or 25) // 10) * 10}s"
    if include_workplace and row["job_place_id"]:
        prow = conn.execute("SELECT name FROM places WHERE id = ?", (row["job_place_id"],)).fetchone()
        if prow is not None:
            pname = str(prow["name"])
            if pname.lower() not in desc.lower():
                desc = f"{desc} at {pname}"
    if capitalize and desc:
        return desc[0].upper() + desc[1:]
    if not capitalize and desc and len(desc) >= 2:
        for art in ("A ", "An ", "The "):
            if desc.startswith(art):
                return desc[0].lower() + desc[1:]
    return desc


def register_skill_handlers(event_log: EventLog) -> None:
    """Register all skill, apprenticeship, reference, and shift-event projectors."""
    event_log.register("skill_seeded", _apply_skill_seeded)
    event_log.register("skill_practiced", _apply_skill_practiced)
    event_log.register("skill_inherited", _apply_skill_inherited)
    event_log.register("apprenticeship_started", _apply_apprenticeship_started)
    event_log.register("apprenticeship_session", _apply_apprenticeship_session)
    event_log.register("apprenticeship_ended", _apply_apprenticeship_ended)
    event_log.register("reference_granted", _apply_reference_granted)
    event_log.register("shift_event_recorded", _apply_shift_event_recorded)


def _apply_skill_seeded(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    lvl = max(0.0, min(MAX_SKILL_LEVEL, float(p["level"])))
    flr = max(0.0, min(lvl, float(p.get("floor_level", floor_for_level(lvl)))))
    conn.execute(
        """
        INSERT OR REPLACE INTO person_skills (
            person_id, skill_id, level, peak_level, floor_level, practice_count, last_practiced_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            p["person_id"],
            p["skill_id"],
            round(lvl, 4),
            round(max(lvl, float(p.get("peak_level", lvl))), 4),
            round(flr, 4),
            int(p.get("practice_count", 0)),
            p.get("last_practiced_at") or event["sim_time"],
        ),
    )


def _apply_skill_practiced(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    pid = p["person_id"]
    sid = p["skill_id"]
    new_lvl = max(0.0, min(MAX_SKILL_LEVEL, float(p["level_after"])))
    row = conn.execute(
        "SELECT peak_level, floor_level, practice_count FROM person_skills WHERE person_id = ? AND skill_id = ?",
        (pid, sid),
    ).fetchone()
    prev_peak = float(row["peak_level"]) if row is not None else 0.0
    prev_floor = float(row["floor_level"]) if row is not None else 0.0
    prev_cnt = int(row["practice_count"]) if row is not None else 0
    peak = max(prev_peak, new_lvl)
    flr = max(prev_floor, floor_for_level(peak))
    conn.execute(
        """
        INSERT OR REPLACE INTO person_skills (
            person_id, skill_id, level, peak_level, floor_level, practice_count, last_practiced_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            pid,
            sid,
            round(new_lvl, 4),
            round(peak, 4),
            round(min(peak, flr), 4),
            prev_cnt + int(p.get("count_delta", 1)),
            event["sim_time"],
        ),
    )


def _apply_skill_inherited(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    pid = p["person_id"]
    sid = p["skill_id"]
    new_lvl = max(0.0, min(MAX_SKILL_LEVEL, float(p["level_after"])))
    row = conn.execute(
        "SELECT peak_level, floor_level, practice_count FROM person_skills WHERE person_id = ? AND skill_id = ?",
        (pid, sid),
    ).fetchone()
    prev_peak = float(row["peak_level"]) if row is not None else 0.0
    prev_floor = float(row["floor_level"]) if row is not None else 0.0
    prev_cnt = int(row["practice_count"]) if row is not None else 0
    peak = max(prev_peak, new_lvl)
    flr = max(prev_floor, floor_for_level(peak))
    conn.execute(
        """
        INSERT OR REPLACE INTO person_skills (
            person_id, skill_id, level, peak_level, floor_level, practice_count, last_practiced_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            pid,
            sid,
            round(new_lvl, 4),
            round(peak, 4),
            round(min(peak, flr), 4),
            prev_cnt,
            event["sim_time"],
        ),
    )


def _apply_apprenticeship_started(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        """
        INSERT OR REPLACE INTO apprenticeships (
            id, master_id, apprentice_id, skill_id, status, reason_kind,
            fee_paid, sessions_done, last_session_day, started_at, ended_at, owed_note
        ) VALUES (?, ?, ?, ?, 'active', ?, ?, 0, NULL, ?, NULL, ?)
        """,
        (
            p["apprenticeship_id"],
            p["master_id"],
            p["apprentice_id"],
            p["skill_id"],
            p.get("reason_kind", "trust"),
            int(p.get("fee_paid", 0)),
            event["sim_time"],
            str(p.get("owed_note", "")),
        ),
    )


def _apply_apprenticeship_session(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        """
        UPDATE apprenticeships
        SET sessions_done = sessions_done + 1,
            last_session_day = ?
        WHERE id = ?
        """,
        (str(event["sim_time"])[:10], p["apprenticeship_id"]),
    )


def _apply_apprenticeship_ended(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        """
        UPDATE apprenticeships
        SET status = ?, ended_at = ?
        WHERE id = ?
        """,
        (p.get("status", "ended"), event["sim_time"], p["apprenticeship_id"]),
    )


def _apply_reference_granted(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        """
        INSERT OR REPLACE INTO person_references (
            id, person_id, issuer_id, skill_id, job_id, note, issued_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            p["reference_id"],
            p["person_id"],
            p["issuer_id"],
            p.get("skill_id"),
            p.get("job_id"),
            str(p.get("note", "")),
            event["sim_time"],
        ),
    )


def _apply_shift_event_recorded(conn: sqlite3.Connection, event: dict[str, Any]) -> None:
    p = event["payload"]
    conn.execute(
        """
        INSERT INTO shift_event_history (person_id, job_id, event_id, seen_at)
        VALUES (?, ?, ?, ?)
        """,
        (p["person_id"], p["job_id"], p["event_id"], event["sim_time"]),
    )


# ---------- Content catalog helpers (cached on immutable bundle JSON) ----------


@lru_cache(maxsize=16)
def _parse_skills_json(raw: str) -> dict[str, dict[str, Any]]:
    try:
        items = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    if isinstance(items, dict):
        items = items.get("skills") or []
    return {
        str(s["id"]): s
        for s in items
        if isinstance(s, dict) and s.get("id")
    }


@lru_cache(maxsize=16)
def _parse_shift_events_json(raw: str) -> tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    try:
        items = json.loads(raw)
    except json.JSONDecodeError:
        return [], {}
    if isinstance(items, dict):
        items = items.get("shift_events") or []
    pools = [pool for pool in items if isinstance(pool, dict)]
    by_job: dict[str, list[dict[str, Any]]] = {}
    for pool in pools:
        evs = [ev for ev in (pool.get("events") or []) if isinstance(ev, dict) and ev.get("id")]
        for jid in pool.get("job_ids") or []:
            by_job.setdefault(str(jid), []).extend(evs)
    return pools, by_job


def skill_catalog(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    """Return {skill_id: skill_def} from the frozen save bundle (cached)."""
    raw = get_meta(conn, "skills_bundle_json")
    if raw is None:
        raw = get_meta(conn, "content_bundle_json", "{}") or "{}"
    return _parse_skills_json(raw)


def shift_event_pools(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Return shift event pools from the frozen save bundle (cached)."""
    raw = get_meta(conn, "shift_events_bundle_json")
    if raw is None:
        raw = get_meta(conn, "content_bundle_json", "{}") or "{}"
    return _parse_shift_events_json(raw)[0]


def _shift_events_for_job(conn: sqlite3.Connection, job_id: str, skill_id: str | None) -> list[dict[str, Any]]:
    raw = get_meta(conn, "shift_events_bundle_json")
    if raw is None:
        raw = get_meta(conn, "content_bundle_json", "{}") or "{}"
    pools, by_job = _parse_shift_events_json(raw)
    if job_id in by_job:
        return by_job[job_id]
    if skill_id:
        out: list[dict[str, Any]] = []
        for pool in pools:
            if not (pool.get("job_ids") or []) and pool.get("skill_id") == skill_id:
                out.extend(ev for ev in (pool.get("events") or []) if isinstance(ev, dict) and ev.get("id"))
        return out
    return []


# ---------- Rank, floor, staleness, and growth math ----------


def rank_for_level(level: float) -> str:
    """Map internal skill points to a plain word rank."""
    rank = SKILL_RANKS[0][0]
    for name, min_pts, _ in SKILL_RANKS:
        if level >= min_pts:
            rank = name
    return rank


def floor_for_level(peak_level: float) -> float:
    """Return the muscle-memory floor for a skill that reached peak_level."""
    flr = 0.0
    for _, min_pts, tier_floor in SKILL_RANKS:
        if peak_level >= min_pts:
            flr = tier_floor
    if peak_level >= 10.0:
        flr = max(flr, min(peak_level, peak_level * 0.55))
    return round(flr, 4)


def skill_pay_multiplier(rank: str) -> float:
    """Return the merit pay multiplier for a skill rank (`novice` is 1.00)."""
    return float(SKILL_PAY_MULTIPLIERS.get(rank, 1.00))


def effective_skill_state(
    conn: sqlite3.Connection,
    person_id: str,
    skill_id: str,
    sim_time: str,
) -> dict[str, Any]:
    """Compute live skill level including staleness decay (never increases from waiting)."""
    row = conn.execute(
        "SELECT * FROM person_skills WHERE person_id = ? AND skill_id = ?",
        (person_id, skill_id),
    ).fetchone()
    if row is None:
        return {
            "level": 0.0,
            "stored_level": 0.0,
            "peak_level": 0.0,
            "floor_level": 0.0,
            "rank": "novice",
            "staleness": "fresh",
            "days_unused": 0.0,
            "practice_count": 0,
            "last_practiced_at": None,
        }
    stored = float(row["level"])
    peak = float(row["peak_level"])
    flr = min(stored, float(row["floor_level"]))
    last_ts = row["last_practiced_at"]
    days_unused = 0.0
    if last_ts and sim_time > last_ts:
        days_unused = max(0.0, seconds_between(last_ts, sim_time) / 86400.0)
    effective = stored
    if days_unused > STALENESS_GRACE_DAYS and stored > flr:
        decay = (days_unused - STALENESS_GRACE_DAYS) * STALENESS_DECAY_PER_DAY
        effective = max(flr, stored - decay)
    drop = max(0.0, peak - effective)
    if drop >= 15.0:
        staleness = "rusty"
    elif drop >= 4.0:
        staleness = "a little rusty"
    else:
        staleness = "sharp"
    return {
        "level": round(effective, 4),
        "stored_level": round(stored, 4),
        "peak_level": round(peak, 4),
        "floor_level": round(flr, 4),
        "rank": rank_for_level(effective),
        "staleness": staleness,
        "days_unused": round(days_unused, 2),
        "practice_count": int(row["practice_count"] or 0),
        "last_practiced_at": last_ts,
    }


def effective_skill_level(
    conn: sqlite3.Connection,
    person_id: str,
    skill_id: str,
    sim_time: str,
) -> float:
    return float(effective_skill_state(conn, person_id, skill_id, sim_time)["level"])


def effective_skill_rank(
    conn: sqlite3.Connection,
    person_id: str,
    skill_id: str,
    sim_time: str,
) -> str:
    return str(effective_skill_state(conn, person_id, skill_id, sim_time)["rank"])


def _family_synergy_multiplier(
    conn: sqlite3.Connection,
    person_id: str,
    skill_id: str,
    sim_time: str,
) -> float:
    """Small transfer bonus (+0% to +15%) when related skills in the same family are developed."""
    catalog = skill_catalog(conn)
    sdef = catalog.get(skill_id)
    if not sdef:
        return 1.0
    family = sdef.get("family")
    if not family:
        return 1.0
    supports = set(sdef.get("supports") or [])
    best_related = 0.0
    for other_id, odef in catalog.items():
        if other_id == skill_id:
            continue
        if odef.get("family") == family or other_id in supports or skill_id in (odef.get("supports") or []):
            lvl = effective_skill_level(conn, person_id, other_id, sim_time)
            if lvl > best_related:
                best_related = lvl
    if best_related < 20.0:
        return 1.0
    return 1.0 + min(0.15, (best_related / 400.0) * 0.15)


def _master_and_apprentice_multiplier(
    conn: sqlite3.Connection,
    person_id: str,
    skill_id: str,
    location_id: str | None,
    sim_time: str,
    *,
    is_apprentice_session: bool = False,
) -> tuple[float, str | None, float | None]:
    """Return (multiplier, mentor_id, master_cap_level) from active apprenticeship or master present."""
    appr = conn.execute(
        """
        SELECT master_id FROM apprenticeships
        WHERE apprentice_id = ? AND skill_id = ? AND status = 'active'
        ORDER BY started_at ASC LIMIT 1
        """,
        (person_id, skill_id),
    ).fetchone()
    if appr is not None:
        mid = str(appr["master_id"])
        m_row = conn.execute("SELECT status FROM people WHERE id = ?", (mid,)).fetchone()
        if m_row is not None and m_row["status"] == "alive":
            m_lvl = effective_skill_level(conn, mid, skill_id, sim_time)
            if is_apprentice_session:
                return 1.45, mid, m_lvl
            return 1.25, mid, m_lvl

    if location_id:
        for prow, _, _ in people_at_place(conn, location_id, sim_time, exclude_id=person_id):
            other_lvl = effective_skill_level(conn, str(prow["id"]), skill_id, sim_time)
            if other_lvl >= RANK_MIN_POINTS["expert"]:
                return 1.12, str(prow["id"]), other_lvl
    return 1.0, None, None


def compute_practice_gain(
    *,
    current_level: float,
    peak_level: float,
    difficulty: int,
    hours: float,
    family_mult: float = 1.0,
    mentor_mult: float = 1.0,
    unfamiliar_bonus: bool = False,
) -> float:
    """Compute internal skill gain from one completed unit of real work or training.

    - Harder / unfamiliar work teaches noticeably faster.
    - Repeating easy work above its difficulty anchor gives steep diminishing returns.
    - Sharpening a stale skill back toward peak_level is faster than breaking new ground.
    """
    if hours <= 0:
        return 0.0
    dur_scale = max(0.45, min(2.0, float(hours) / 4.0))
    anchor = float(DIFFICULTY_ANCHORS.get(int(difficulty), 110.0))
    base = 2.4 * dur_scale

    if current_level < anchor * 0.35:
        challenge = 1.28 + 0.42 * min(1.0, (anchor - current_level) / max(1.0, anchor))
    elif current_level <= anchor:
        frac = (current_level - anchor * 0.35) / max(1.0, anchor * 0.65)
        challenge = 1.28 - 0.58 * frac
    else:
        excess = current_level - anchor
        challenge = max(0.10, 0.70 / (1.0 + (excess / 55.0) ** 1.4))

    unfam = 1.15 if unfamiliar_bonus else 1.0
    gain = base * challenge * family_mult * mentor_mult * unfam

    # If the skill is stale (below peak_level), sharpening back up is faster.
    if peak_level > current_level + 0.5:
        sharpen_gap = peak_level - current_level
        boosted = gain * 1.85
        gain = min(sharpen_gap + gain * 0.4, boosted)

    return round(max(0.05, min(18.0, gain)), 4)


def record_skill_practice(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    skill_id: str,
    difficulty: int,
    hours: float,
    sim_time: str,
    location_id: str | None = None,
    source: str = "shift",
    employer_id: str | None = None,
    is_apprentice_session: bool = False,
) -> dict[str, Any]:
    """Record skill growth from real work/drill/training and return plain storyteller fields."""
    catalog = skill_catalog(conn)
    sdef = catalog.get(skill_id) or {"id": skill_id, "name": skill_id.replace("-", " ").title()}
    before = effective_skill_state(conn, person_id, skill_id, sim_time)
    cur_lvl = float(before["level"])
    peak_lvl = float(before["peak_level"])
    prev_rank = str(before["rank"])
    prev_count = int(before["practice_count"])

    fam_mult = _family_synergy_multiplier(conn, person_id, skill_id, sim_time)
    mentor_mult, mentor_id, mentor_cap = _master_and_apprentice_multiplier(
        conn,
        person_id,
        skill_id,
        location_id,
        sim_time,
        is_apprentice_session=is_apprentice_session,
    )
    gain = compute_practice_gain(
        current_level=cur_lvl,
        peak_level=peak_lvl,
        difficulty=difficulty,
        hours=hours,
        family_mult=fam_mult,
        mentor_mult=mentor_mult,
        unfamiliar_bonus=(prev_count < 3),
    )

    # Hunger lowers shift practice gain and is noticed by people around you.
    from methuselah.lodging import living_work_multiplier

    hunger_mult, hunger_note = living_work_multiplier(conn, person_id)
    if source.startswith("shift:") and hunger_mult < 1.0:
        gain = round(gain * hunger_mult, 4)

    # Instruction alone never lifts an apprentice above their master's own level.
    if is_apprentice_session and mentor_cap is not None and cur_lvl < mentor_cap:
        gain = min(gain, max(0.1, mentor_cap - cur_lvl))

    new_lvl = min(MAX_SKILL_LEVEL, round(cur_lvl + gain, 4))
    new_rank = rank_for_level(new_lvl)
    ranked_up = RANK_ORDER[new_rank] > RANK_ORDER[prev_rank]
    was_actually_stale = (
        prev_count > 0
        and before["staleness"] in ("a little rusty", "rusty")
        and peak_lvl > cur_lvl + 0.5
    )
    sharpened = was_actually_stale and new_lvl >= peak_lvl - 2.0

    event_log.append(
        sim_time=sim_time,
        event_type="skill_practiced",
        actor_id=person_id,
        location_id=location_id,
        visibility="private",
        payload={
            "person_id": person_id,
            "skill_id": skill_id,
            "source": source,
            "difficulty": int(difficulty),
            "hours": float(hours),
            "level_before": round(cur_lvl, 4),
            "level_after": new_lvl,
            "rank_before": prev_rank,
            "rank_after": new_rank,
            "count_delta": 1,
        },
    )

    new_count = prev_count + 1
    noticed = _pick_noticed_cue(sdef, new_rank, new_count)
    better = _pick_improvement_cue(sdef, new_rank, new_count, ranked_up=ranked_up, sharpened=sharpened)
    if hunger_note and source.startswith("shift:"):
        noticed = hunger_note
    coworker_remark = _maybe_coworker_remark(
        conn,
        skill_def=sdef,
        person_id=person_id,
        employer_id=employer_id or mentor_id,
        location_id=location_id,
        sim_time=sim_time,
        new_rank=new_rank,
        ranked_up=ranked_up,
        sharpened=sharpened,
        practice_count=new_count,
    )

    return {
        "skill_id": skill_id,
        "skill_name": str(sdef.get("name") or skill_id),
        "rank": new_rank,
        "previous_rank": prev_rank,
        "ranked_up": ranked_up,
        "sharpened": sharpened,
        "noticed": noticed,
        "better_than_last": better,
        "coworker_remark": coworker_remark,
    }


def _pick_noticed_cue(skill_def: dict[str, Any], rank: str, count: int) -> str | None:
    cues = skill_def.get("noticed_cues") or {}
    if isinstance(cues, dict):
        rank_cues = cues.get(rank)
        if isinstance(rank_cues, list) and rank_cues:
            return str(rank_cues[(count - 1) % len(rank_cues)])
        if isinstance(rank_cues, str) and rank_cues:
            return rank_cues
    return None


def _pick_improvement_cue(
    skill_def: dict[str, Any],
    rank: str,
    count: int,
    *,
    ranked_up: bool,
    sharpened: bool,
) -> str | None:
    if sharpened:
        return f"Your hands found the rhythm for {skill_def.get('name', 'the work').lower()} again; the rust is wearing off."
    cues = skill_def.get("improvement_cues") or {}
    if isinstance(cues, dict):
        if ranked_up and cues.get(rank):
            val = cues[rank]
            return str(val[0] if isinstance(val, list) else val)
        if count >= 3 and cues.get(rank):
            val = cues[rank]
            if isinstance(val, list) and val:
                return str(val[(count - 1) % len(val)])
            return str(val)
    if ranked_up:
        return f"You move through the work like a {rank} now, with less wasted motion."
    return None


def _maybe_coworker_remark(
    conn: sqlite3.Connection,
    *,
    skill_def: dict[str, Any],
    person_id: str,
    employer_id: str | None,
    location_id: str | None,
    sim_time: str,
    new_rank: str,
    ranked_up: bool,
    sharpened: bool,
    practice_count: int,
) -> str | None:
    """Return a grounded progress remark ONLY from someone who has shared earlier work with person_id,
    or a plain physical observation when hunger is visibly affecting the worker."""
    from methuselah.lodging import get_living_state

    hunger_state = str(get_living_state(conn, person_id).get("hunger") or "fed")
    if hunger_state in ("hungry", "gaunt") and location_id:
        present = people_at_place(conn, location_id, sim_time, exclude_id=person_id)
        observer_id = None
        if employer_id and any(r["id"] == employer_id for r, _, _ in present):
            observer_id = employer_id
        elif present:
            observer_id = str(present[0][0]["id"])
        if observer_id:
            who_label = describe_person_naturally(conn, person_id, observer_id, capitalize=True)
            if hunger_state == "gaunt":
                return f"{who_label} eyes your unsteady hands: 'You look hollowed out—get a hot bowl at Wanjiru's before you drop on deck.'"
            return f"{who_label} glances over: 'You're running on empty today—grab real broth before your next shift.'"

    if practice_count < 2:
        return None
    if not (ranked_up or sharpened or practice_count in (4, 12, 25, 50)):
        return None

    # Count earlier shifts/training already completed before this one (job_worked/apprenticeship_session
    # for the current unit are logged after record_skill_practice).
    prior_at_place = 0
    if location_id:
        r_loc = conn.execute(
            """
            SELECT COUNT(*) AS c FROM events
            WHERE event_type IN ('job_worked', 'apprenticeship_session')
              AND actor_id = ? AND location_id = ?
            """,
            (person_id, location_id),
        ).fetchone()
        prior_at_place = int(r_loc["c"]) if r_loc is not None else 0

    def _has_shared_history(candidate_id: str) -> bool:
        # Shared earlier shifts under this employer?
        r_emp = conn.execute(
            """
            SELECT COUNT(*) AS c FROM events e
            JOIN jobs j ON j.id = json_extract(e.payload_json, '$.job_id')
            WHERE e.event_type = 'job_worked' AND e.actor_id = ? AND j.employer_id = ?
            """,
            (person_id, candidate_id),
        ).fetchone()
        if r_emp is not None and int(r_emp["c"]) >= 1:
            return True
        # Shared earlier apprenticeship sessions?
        r_ap = conn.execute(
            """
            SELECT 1 FROM apprenticeships
            WHERE ((master_id = ? AND apprentice_id = ?) OR (master_id = ? AND apprentice_id = ?))
              AND sessions_done >= 1
            LIMIT 1
            """,
            (candidate_id, person_id, person_id, candidate_id),
        ).fetchone()
        if r_ap is not None:
            return True
        # Met regular coworker who works at this same place and shared an earlier shift here?
        if prior_at_place >= 1 and location_id:
            met = conn.execute(
                "SELECT 1 FROM met_people WHERE player_id = ? AND person_id = ? LIMIT 1",
                (person_id, candidate_id),
            ).fetchone()
            if met is not None:
                c_row = conn.execute(
                    "SELECT job_place_id FROM people WHERE id = ?",
                    (candidate_id,),
                ).fetchone()
                if c_row is not None and c_row["job_place_id"] == location_id:
                    return True
        return False

    speaker_id: str | None = None
    if employer_id and employer_id != person_id:
        erow = conn.execute("SELECT * FROM people WHERE id = ? AND status = 'alive'", (employer_id,)).fetchone()
        if erow is not None:
            eloc, _ = effective_person_location(conn, erow, sim_time)
            if (not location_id or eloc == location_id) and _has_shared_history(employer_id):
                speaker_id = employer_id
    if speaker_id is None and location_id:
        for prow, _, _ in people_at_place(conn, location_id, sim_time, exclude_id=person_id):
            cid = str(prow["id"])
            if _has_shared_history(cid):
                speaker_id = cid
                break
    if speaker_id is None:
        return None

    speaker_label = describe_person_naturally(conn, person_id, speaker_id, capitalize=True)
    remarks = skill_def.get("coworker_remarks") or {}
    if isinstance(remarks, dict) and remarks.get(new_rank):
        line = str(remarks[new_rank])
        return f'{speaker_label} says, "{line}"'
    if sharpened:
        return f'{speaker_label} nods as you finish. "Good to see your hands back in shape on that."'
    if ranked_up:
        return f'{speaker_label} watches you wrap up and gives a short nod. "Steadier than when you started—you look like a proper {new_rank} now."'
    return f'{speaker_label} glances over your work. "Cleaner pace today; less rework than last week."'


# ---------- Initial NPC skill seeding ----------


def seed_initial_skills(
    conn: sqlite3.Connection,
    event_log: EventLog,
    bundle: dict[str, Any],
    sim_time: str,
) -> None:
    """Seed starting skill levels for named masters and residents from content/skills/*.json."""
    skills_list = bundle.get("skills") or []
    seeded: set[tuple[str, str]] = set()

    for sdef in skills_list:
        sid = str(sdef["id"])
        for entry in sdef.get("masters") or []:
            pid = str(entry.get("person_id") or "")
            if not pid:
                continue
            if conn.execute("SELECT 1 FROM people WHERE id = ?", (pid,)).fetchone() is None:
                continue
            lvl = float(entry.get("level", 700.0))
            event_log.append(
                sim_time=sim_time,
                event_type="skill_seeded",
                actor_id="system",
                visibility="system",
                payload={
                    "person_id": pid,
                    "skill_id": sid,
                    "level": lvl,
                    "peak_level": lvl,
                    "floor_level": floor_for_level(lvl),
                    "practice_count": int(entry.get("practice_count", 120)),
                },
            )
            seeded.add((pid, sid))

        for entry in sdef.get("practitioners") or []:
            pid = str(entry.get("person_id") or "")
            if not pid or (pid, sid) in seeded:
                continue
            if conn.execute("SELECT 1 FROM people WHERE id = ?", (pid,)).fetchone() is None:
                continue
            lvl = float(entry.get("level", 220.0))
            event_log.append(
                sim_time=sim_time,
                event_type="skill_seeded",
                actor_id="system",
                visibility="system",
                payload={
                    "person_id": pid,
                    "skill_id": sid,
                    "level": lvl,
                    "peak_level": lvl,
                    "floor_level": floor_for_level(lvl),
                    "practice_count": int(entry.get("practice_count", 45)),
                },
            )
            seeded.add((pid, sid))


# ---------- Shift events (two weeks never repeats, 30-day no-repeat window) ----------


def _player_has_learned_rule(
    conn: sqlite3.Connection,
    person_id: str,
    req: dict[str, Any],
) -> bool:
    """Return True iff `person_id` has learned the referenced resident complaint/rule or saved a matching detail."""
    npc_id = str(req.get("person_id") or "").strip()
    tkey = str(req.get("topic_key") or "").strip()
    if npc_id and tkey:
        hit = conn.execute(
            """
            SELECT 1 FROM conversation_topics
            WHERE player_id = ? AND npc_id = ? AND topic_key = ?
            LIMIT 1
            """,
            (person_id, npc_id, tkey),
        ).fetchone()
        if hit is not None:
            return True
    keywords = [str(k).lower() for k in (req.get("detail_keywords") or []) if str(k).strip()]
    if npc_id and keywords:
        rows = conn.execute(
            "SELECT text FROM person_details WHERE person_id = ?",
            (npc_id,),
        ).fetchall()
        for r in rows:
            txt = str(r["text"] or "").lower()
            if any(kw in txt for kw in keywords):
                return True
    return False


def maybe_ambient_learned_moment(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    player_id: str,
    place_id: str,
    sim_time: str,
    waited_seconds: int,
) -> dict[str, Any] | None:
    """When lingering/waiting briefly (10m..2h) in an open workplace where the player has already
    learned a resident's rule/complaint, surface one unseen matching moment from existing shift_events."""
    if waited_seconds < 600 or waited_seconds > 7200:
        return None
    present = {
        str(r["id"]): (r, act)
        for r, _, act in people_at_place(conn, place_id, sim_time, exclude_id=player_id)
    }
    if not present:
        return None
    jobs = conn.execute(
        "SELECT id, employer_id, skill_id FROM jobs WHERE location_id = ? AND job_kind = 'shift' ORDER BY id ASC",
        (place_id,),
    ).fetchall()
    if not jobs:
        return None
    cutoff = add_duration(sim_time, days=-SHIFT_EVENT_NO_REPEAT_DAYS)
    recent_ids = {
        str(r["event_id"])
        for r in conn.execute(
            "SELECT event_id FROM shift_event_history WHERE person_id = ? AND seen_at >= ?",
            (player_id, cutoff),
        ).fetchall()
    }
    tod = time_of_day_bucket(sim_time)
    for j in jobs:
        emp_id = str(j["employer_id"] or "")
        if emp_id not in present:
            continue
        if "sleeping" in str(present[emp_id][1] or "").lower():
            continue
        for ev in _shift_events_for_job(conn, str(j["id"]), j["skill_id"]):
            req_learned = ev.get("requires_learned")
            if not isinstance(req_learned, dict):
                continue
            eid = str(ev.get("id") or "")
            if not eid or eid in recent_ids:
                continue
            req_tod = ev.get("time_of_day")
            if req_tod:
                allowed = [req_tod] if isinstance(req_tod, str) else list(req_tod)
                if tod not in allowed:
                    continue
            if not _player_has_learned_rule(conn, player_id, req_learned):
                continue
            event_log.append(
                sim_time=sim_time,
                event_type="shift_event_recorded",
                actor_id=player_id,
                location_id=place_id,
                visibility="private",
                payload={
                    "person_id": player_id,
                    "job_id": str(j["id"]),
                    "event_id": eid,
                },
            )
            return {
                "time": sim_time,
                "place": place_id,
                "text": str(ev.get("text") or ""),
            }
    return None


def select_shift_events(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    job_id: str,
    skill_id: str | None,
    rank: str,
    sim_time: str,
    location_id: str | None = None,
    count: int = 2,
    shift_time: str | None = None,
) -> list[dict[str, Any]]:
    """Select `count` non-repeating shift events matching rank, time-of-day, and learned rules, and log them."""
    if count <= 0:
        return []
    tod = time_of_day_bucket(shift_time or sim_time)
    candidates: list[dict[str, Any]] = []
    for ev in _shift_events_for_job(conn, job_id, skill_id):
        min_r = ev.get("min_rank")
        if min_r and RANK_ORDER.get(rank, 0) < RANK_ORDER.get(str(min_r), 0):
            continue
        req_tod = ev.get("time_of_day")
        if req_tod:
            allowed = [req_tod] if isinstance(req_tod, str) else list(req_tod)
            if tod not in allowed:
                continue
        req_learned = ev.get("requires_learned")
        if isinstance(req_learned, dict) and not _player_has_learned_rule(conn, person_id, req_learned):
            continue
        candidates.append(ev)

    if not candidates:
        return []

    cutoff = add_duration(sim_time, days=-SHIFT_EVENT_NO_REPEAT_DAYS)
    recent_rows = conn.execute(
        """
        SELECT event_id FROM shift_event_history
        WHERE person_id = ? AND seen_at >= ?
        """,
        (person_id, cutoff),
    ).fetchall()
    recent_ids = {str(r["event_id"]) for r in recent_rows}

    fresh = [ev for ev in candidates if str(ev["id"]) not in recent_ids]
    pool_to_draw = fresh if len(fresh) >= count else candidates

    seed = int(get_meta(conn, "seed", "1") or "1")
    scored = sorted(
        pool_to_draw,
        key=lambda ev: (
            0 if str(ev["id"]) not in recent_ids else 1,
            0 if isinstance(ev.get("requires_learned"), dict) and str(ev["id"]) not in recent_ids else 1,
            deterministic_float(seed, person_id, job_id, sim_time, "shift_event", str(ev["id"])),
            str(ev["id"]),
        ),
    )
    chosen = scored[:count]
    out: list[dict[str, Any]] = []
    for ev in chosen:
        eid = str(ev["id"])
        event_log.append(
            sim_time=sim_time,
            event_type="shift_event_recorded",
            actor_id=person_id,
            location_id=location_id,
            visibility="private",
            payload={
                "person_id": person_id,
                "job_id": job_id,
                "event_id": eid,
            },
        )
        # Render skilled-eye detail if worker is competent+ and event has one
        noticed = None
        if RANK_ORDER.get(rank, 0) >= RANK_ORDER["competent"] and ev.get("skilled_notice"):
            noticed = str(ev["skilled_notice"])
        out.append(
            {
                "id": eid,
                "kind": str(ev.get("kind", "routine")),
                "text": str(ev.get("text", "")),
                "noticed": noticed,
            }
        )
    return out


# ---------- Proof gates for higher jobs & references ----------


def completed_shift_count(conn: sqlite3.Connection, person_id: str, job_id: str) -> int:
    row = conn.execute(
        """
        SELECT COUNT(*) AS c FROM events
        WHERE event_type = 'job_worked' AND actor_id = ?
          AND json_extract(payload_json, '$.job_id') = ?
        """,
        (person_id, job_id),
    ).fetchone()
    return int(row["c"]) if row is not None else 0


def has_reference_from(
    conn: sqlite3.Connection,
    person_id: str,
    issuer_id: str,
    skill_id: str | None = None,
) -> bool:
    if skill_id:
        row = conn.execute(
            """
            SELECT 1 FROM person_references
            WHERE person_id = ? AND issuer_id = ? AND (skill_id = ? OR skill_id IS NULL)
            LIMIT 1
            """,
            (person_id, issuer_id, skill_id),
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT 1 FROM person_references WHERE person_id = ? AND issuer_id = ? LIMIT 1",
            (person_id, issuer_id),
        ).fetchone()
    return row is not None


def maybe_grant_reference(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    issuer_id: str,
    skill_id: str | None,
    job_id: str | None,
    sim_time: str,
    location_id: str | None = None,
    force: bool = False,
) -> dict[str, Any] | None:
    """Grant a written reference when a worker proves themselves steadily for an employer or master."""
    if not issuer_id or issuer_id == person_id:
        return None
    if has_reference_from(conn, person_id, issuer_id, skill_id):
        return None
    issuer = conn.execute("SELECT name, status FROM people WHERE id = ?", (issuer_id,)).fetchone()
    if issuer is None or issuer["status"] != "alive":
        return None

    qualified = force
    if not qualified and job_id:
        done = completed_shift_count(conn, person_id, job_id)
        rel = conn.execute(
            "SELECT trust FROM relationships WHERE person_id = ? AND target_id = ?",
            (issuer_id, person_id),
        ).fetchone()
        trust = int(rel["trust"]) if rel is not None else 0
        if done >= 4 or (done >= 2 and trust >= 15):
            qualified = True
    if not qualified:
        return None

    ref_id = f"ref:{issuer_id}:{person_id}:{skill_id or 'general'}"
    who_desc = describe_person_naturally(conn, person_id, issuer_id, include_workplace=True)
    issuer_row = conn.execute("SELECT * FROM people WHERE id = ?", (issuer_id,)).fetchone()
    learner_row = conn.execute("SELECT name FROM people WHERE id = ?", (person_id,)).fetchone()
    learner_name = str(learner_row["name"]) if learner_row is not None and learner_row["name"] else "the holder"

    # Build a grounded reference directly from recorded lesson and work events
    dt_obj = parse_sim_time(sim_time)
    date_label = f"{dt_obj.day} {dt_obj.strftime('%B %Y')}"
    catalog = skill_catalog(conn)
    sdef = catalog.get(skill_id) if skill_id else None
    sname = str(sdef.get("name")) if sdef else (skill_id.replace("-", " ").title() if skill_id else "station work")

    appr_sessions_row = conn.execute(
        """
        SELECT COUNT(*) AS cnt, COALESCE(SUM(CAST(json_extract(payload_json, '$.hours') AS INTEGER)), 0) AS hrs
        FROM events
        WHERE event_type = 'apprenticeship_session'
          AND json_extract(payload_json, '$.master_id') = ?
          AND json_extract(payload_json, '$.apprentice_id') = ?
          AND (? IS NULL OR json_extract(payload_json, '$.skill_id') = ?)
        """,
        (issuer_id, person_id, skill_id, skill_id),
    ).fetchone()
    appr_cnt = int(appr_sessions_row["cnt"]) if appr_sessions_row is not None else 0
    appr_hrs = int(appr_sessions_row["hrs"]) if appr_sessions_row is not None else 0

    shift_rows = conn.execute(
        """
        SELECT j.title, j.duration_hours
        FROM events e
        JOIN jobs j ON j.id = json_extract(e.payload_json, '$.job_id')
        WHERE e.event_type = 'job_worked' AND e.actor_id = ? AND j.employer_id = ?
          AND (? IS NULL OR j.skill_id = ?)
        ORDER BY e.seq ASC
        """,
        (person_id, issuer_id, skill_id, skill_id),
    ).fetchall()
    shift_cnt = len(shift_rows)
    shift_hrs = sum(int(r["duration_hours"] or 0) for r in shift_rows)

    work_parts: list[str] = []
    if appr_cnt > 0:
        h_val = appr_hrs or (appr_cnt * APPRENTICE_SESSION_HOURS)
        work_parts.append(
            f"{appr_cnt} guided bench session{'s' if appr_cnt != 1 else ''} ({h_val} hours)"
        )
    if shift_cnt > 0:
        titles = sorted({str(r["title"]) for r in shift_rows if r["title"]})
        t_hint = f" on {titles[0]}" if len(titles) == 1 else ""
        work_parts.append(
            f"{shift_cnt} paid shift{'s' if shift_cnt != 1 else ''}{t_hint} ({shift_hrs} hours)"
        )
    if not work_parts:
        work_parts.append("supervised work on the floor")

    rank_now = effective_skill_rank(conn, person_id, skill_id, sim_time) if skill_id else "hand"
    observed_bits: list[str] = []
    if sdef and RANK_ORDER.get(rank_now, 0) >= RANK_ORDER["hand"]:
        imp_cues = sdef.get("improvement_cues") or {}
        not_cues = sdef.get("noticed_cues") or {}
        for bucket in (imp_cues, not_cues):
            if isinstance(bucket, dict) and bucket.get(rank_now):
                val = bucket[rank_now]
                txt = str(val[0] if isinstance(val, list) and val else val).strip()
                if txt:
                    # Convert second-person cue ("You spot...") into third-person reference prose cleanly
                    txt_clean = re.sub(r"^You\s+", "", txt)
                    txt_clean = re.sub(r"\byour\b", "their", txt_clean, flags=re.IGNORECASE)
                    observed_bits.append(txt_clean.rstrip("."))
                    if len(observed_bits) >= 2:
                        break
    if observed_bits:
        observed_clause = f" Standard observed: {'; '.join(observed_bits)}."
    elif RANK_ORDER.get(rank_now, 0) >= RANK_ORDER["hand"]:
        observed_clause = f" Standard observed: clean, reliable {rank_now}-grade execution."
    else:
        observed_clause = (
            f" Standard observed: steady bench discipline and clean guided {sname.lower()} work "
            f"under supervision, ready for supervised floor shifts."
        )
    _, wp_name, _ = teacher_bench_hours(conn, issuer_row)
    wp_tag = f" ({wp_name})" if wp_name and wp_name.lower() not in who_desc.lower() else ""
    note = (
        f"{date_label} — {who_desc}{wp_tag}: {learner_name} completed {' and '.join(work_parts)} "
        f"in {sname}, reaching {rank_now} standing.{observed_clause}"
    )
    event_log.append(
        sim_time=sim_time,
        event_type="reference_granted",
        actor_id=issuer_id,
        location_id=location_id,
        visibility="public",
        payload={
            "reference_id": ref_id,
            "person_id": person_id,
            "issuer_id": issuer_id,
            "skill_id": skill_id,
            "job_id": job_id,
            "sessions_recorded": appr_cnt,
            "shifts_recorded": shift_cnt,
            "rank": rank_now,
            "date": date_label,
            "note": note,
        },
    )
    return {
        "reference_id": ref_id,
        "issuer_id": issuer_id,
        "skill_id": skill_id,
        "sessions_recorded": appr_cnt,
        "shifts_recorded": shift_cnt,
        "rank": rank_now,
        "date": date_label,
        "note": note,
    }


def _check_single_proof_clause(
    conn: sqlite3.Connection,
    clause: dict[str, Any],
    person_id: str,
    sim_time: str,
) -> tuple[bool, str]:
    from methuselah.courses import has_valid_certificate

    if "certificate" in clause:
        cert_id = str(clause["certificate"])
        if has_valid_certificate(conn, person_id, cert_id, sim_time):
            return True, ""
        label = cert_id.replace("-", " ")
        return False, f"a valid {label}"

    if "skill" in clause:
        sk = clause["skill"]
        sid = str(sk["id"])
        min_rank = str(sk.get("min_rank", "competent"))
        cur_rank = effective_skill_rank(conn, person_id, sid, sim_time)
        if RANK_ORDER.get(cur_rank, 0) >= RANK_ORDER.get(min_rank, 0):
            return True, ""
        sdef = skill_catalog(conn).get(sid)
        sname = sdef["name"] if sdef else sid.replace("-", " ")
        return False, f"{min_rank} standing in {sname} (currently {cur_rank})"

    if "reference_from" in clause:
        issuer_id = str(clause["reference_from"])
        sid = clause.get("skill_id")
        if has_reference_from(conn, person_id, issuer_id, sid):
            return True, ""
        who_desc = describe_person_naturally(conn, person_id, issuer_id, include_workplace=True)
        return False, f"a reference from {who_desc}"

    if "min_completed_jobs" in clause:
        mc = clause["min_completed_jobs"]
        jid = str(mc["job_id"])
        needed = int(mc.get("count", 1))
        done = completed_shift_count(conn, person_id, jid)
        if done >= needed:
            return True, ""
        jrow = conn.execute("SELECT title FROM jobs WHERE id = ?", (jid,)).fetchone()
        jtitle = jrow["title"] if jrow else jid.replace("-", " ")
        return False, f"at least {needed} completed shifts of {jtitle} ({done}/{needed})"

    if "apprentice_of" in clause:
        mid = str(clause["apprentice_of"])
        sid = clause.get("skill_id")
        row = conn.execute(
            """
            SELECT 1 FROM apprenticeships
            WHERE master_id = ? AND apprentice_id = ? AND sessions_done >= 1
              AND (? IS NULL OR skill_id = ?)
            LIMIT 1
            """,
            (mid, person_id, sid, sid),
        ).fetchone()
        if row is not None:
            return True, ""
        who_desc = describe_person_naturally(conn, person_id, mid, include_workplace=True)
        return False, f"apprenticeship training with {who_desc}"

    return True, ""


def check_job_proof(
    conn: sqlite3.Connection,
    job: sqlite3.Row,
    person_id: str,
    sim_time: str,
) -> tuple[bool, list[str]]:
    """Evaluate proof requirements on a job row. Returns (qualified, missing_descriptions)."""
    raw = job["requires_json"] if "requires_json" in job.keys() else "{}"
    if not raw or raw == "{}":
        return True, []
    try:
        req = json.loads(raw)
    except json.JSONDecodeError:
        return True, []
    if not isinstance(req, dict) or not req:
        return True, []

    missing: list[str] = []
    # Required clauses (AND)
    for key in ("certificate", "skill", "reference_from", "min_completed_jobs", "apprentice_of"):
        if key in req:
            ok, msg = _check_single_proof_clause(conn, {key: req[key]}, person_id, sim_time)
            if not ok and msg:
                missing.append(msg)

    # Alternative proof clauses (OR): satisfy any one of them (e.g., card OR reference OR prior work)
    or_clauses = req.get("or_proof")
    if isinstance(or_clauses, list) and or_clauses:
        or_msgs: list[str] = []
        any_ok = False
        for cl in or_clauses:
            if not isinstance(cl, dict):
                continue
            ok, msg = _check_single_proof_clause(conn, cl, person_id, sim_time)
            if ok:
                any_ok = True
                break
            if msg:
                or_msgs.append(msg)
        if not any_ok and or_msgs:
            missing.append(" or ".join(or_msgs))

    return len(missing) == 0, missing


# ---------- Masters, Apprenticeships & Heir Inheritance ----------


def list_masters(
    conn: sqlite3.Connection,
    sim_time: str,
    *,
    viewer_id: str = "",
    skill_id: str | None = None,
    storyteller: bool = False,
) -> list[dict[str, Any]]:
    """List masters with a public reputation on Ceres (or met experts), using natural descriptions when unmet."""
    catalog = skill_catalog(conn)
    met_ids: set[str] = set()
    if viewer_id:
        met_ids = {
            str(r["person_id"])
            for r in conn.execute(
                "SELECT person_id FROM met_people WHERE player_id = ?",
                (viewer_id,),
            ).fetchall()
        }

    out: list[dict[str, Any]] = []
    for sid, sdef in sorted(catalog.items()):
        if skill_id and sid != skill_id:
            continue
        public_masters = {
            str(m["person_id"]): m
            for m in (sdef.get("masters") or [])
            if isinstance(m, dict) and m.get("person_id") and str(m.get("reputation") or "").strip()
        }
        rows = conn.execute(
            """
            SELECT ps.person_id, ps.level, p.name, p.opaque_ref, p.job_title, p.job_place_id, p.status
            FROM person_skills ps
            JOIN people p ON p.id = ps.person_id
            WHERE ps.skill_id = ? AND p.status = 'alive'
            ORDER BY ps.level DESC, p.id ASC
            """,
            (sid,),
        ).fetchall()
        fee = int(sdef.get("apprentice_fee", 240))
        for r in rows:
            pid = str(r["person_id"])
            rank = effective_skill_rank(conn, pid, sid, sim_time)
            if RANK_ORDER.get(rank, 0) < RANK_ORDER["expert"]:
                continue
            is_met = storyteller or pid in met_ids
            pub_entry = public_masters.get(pid)
            # Only list people with a public reputation on Ceres, or experts the player has personally met.
            if pub_entry is None and not is_met:
                continue
            wp_id, place_name, bench_hours = teacher_bench_hours(conn, r)
            if is_met:
                heard_from = "Met in person"
            elif pub_entry and pub_entry.get("heard_from"):
                heard_from = str(pub_entry["heard_from"])
            elif place_name:
                heard_from = f"Public reputation around {place_name} and the Hiring Hall board"
            else:
                heard_from = "Dockside reputation and Hiring Hall talk"
            display = describe_person_naturally(
                conn, viewer_id, pid, storyteller=storyteller
            )
            entry: dict[str, Any] = {
                "display": display,
                "ref": str(r["opaque_ref"] or ""),
                "met": is_met,
                "skill_id": sid,
                "skill_name": str(sdef.get("name", sid)),
                "family": str(sdef.get("family", "")),
                "rank": rank,
                "workplace": place_name or r["job_place_id"],
                "workplace_id": wp_id,
                "bench_hours": bench_hours or None,
                "reputation": (
                    str(pub_entry["reputation"])
                    if pub_entry
                    else f"Known {rank} in {sdef.get('name', sid)}."
                ),
                "heard_from": heard_from,
                "typical_fee": fee,
            }
            if is_met:
                entry["person_id"] = pid
            out.append(entry)
    return out


def apprenticeship_fee_for_skill(conn: sqlite3.Connection, skill_id: str) -> int:
    sdef = skill_catalog(conn).get(skill_id) or {}
    return int(sdef.get("apprentice_fee", 240))


def evaluate_apprenticeship_request(
    conn: sqlite3.Connection,
    *,
    master_row: sqlite3.Row,
    apprentice_row: sqlite3.Row,
    skill_id: str,
    fee: int | None = None,
    sim_time: str,
    player_is_master: bool = False,
) -> dict[str, Any]:
    """Decide whether a master accepts an apprentice (trust, debt, fee, or need) or refuses in words."""
    mid = str(master_row["id"])
    aid = str(apprentice_row["id"])
    if mid == aid:
        raise RefusalError("A person cannot apprentice to themselves")
    if master_row["status"] != "alive":
        raise RefusalError(f"{person_ref_token(mid)} is not alive")
    if apprentice_row["status"] != "alive":
        raise RefusalError(f"{person_ref_token(aid)} is not alive")
    if fee is not None and fee < 0:
        raise RefusalError("Apprenticeship fee cannot be negative")

    catalog = skill_catalog(conn)
    if skill_id not in catalog:
        raise RefusalError(f"Unknown skill '{skill_id}'")
    sdef = catalog[skill_id]
    sname = str(sdef.get("name", skill_id))

    existing = conn.execute(
        """
        SELECT id FROM apprenticeships
        WHERE master_id = ? AND apprentice_id = ? AND skill_id = ? AND status = 'active'
        LIMIT 1
        """,
        (mid, aid, skill_id),
    ).fetchone()
    if existing is not None:
        raise RefusalError(f"Already apprenticed in {sname} with {person_ref_token(mid)}")

    m_state = effective_skill_state(conn, mid, skill_id, sim_time)
    a_state = effective_skill_state(conn, aid, skill_id, sim_time)
    min_master_rank = "hand" if player_is_master else "expert"
    if RANK_ORDER.get(m_state["rank"], 0) < RANK_ORDER[min_master_rank]:
        if player_is_master:
            return {
                "accepted": False,
                "reason_kind": "unqualified",
                "reply": f"You need at least hand standing in {sname} before taking an apprentice.",
            }
        return {
            "accepted": False,
            "reason_kind": "unqualified",
            "reply": f'{person_ref_token(mid)} shakes their head. "I\'m no master of {sname}—ask someone whose hands are known for it."',
        }
    if m_state["level"] <= a_state["level"] + 15.0:
        return {
            "accepted": False,
            "reason_kind": "no_lead",
            "reply": f'{person_ref_token(mid)} shrugs. "You already know about as much {sname.lower()} as I can teach you."',
        }

    # Player taking an NPC apprentice (for example, their heir)
    if player_is_master:
        rel = conn.execute(
            "SELECT trust FROM relationships WHERE person_id = ? AND target_id = ?",
            (aid, mid),
        ).fetchone()
        trust = int(rel["trust"]) if rel is not None else 0
        is_heir = str(master_row["heir_id"] or "") == aid
        if is_heir or trust >= 10:
            return {
                "accepted": True,
                "reason_kind": "heir" if is_heir else "trust",
                "fee": 0,
                "owed_note": f"Apprentice to {person_ref_token(mid)} in {sname}; owes steady hours at the bench.",
                "reply": f'{person_ref_token(aid)} agrees to train under you in {sname}.',
            }
        return {
            "accepted": False,
            "reason_kind": "trust",
            "reply": f'{person_ref_token(aid)} hesitates. "I barely know you yet—build some trust or name me your heir before asking me to sign on as your apprentice."',
        }

    # NPC master deciding whether to accept the player as apprentice
    standard_fee = apprenticeship_fee_for_skill(conn, skill_id)
    rel = conn.execute(
        "SELECT trust FROM relationships WHERE person_id = ? AND target_id = ?",
        (mid, aid),
    ).fetchone()
    trust = int(rel["trust"]) if rel is not None else 0

    # Check if master owes apprentice an open debt/obligation
    owed_row = conn.execute(
        """
        SELECT id, remaining FROM debts
        WHERE debtor_account_id = ? AND creditor_account_id = ? AND status = 'open' AND remaining > 0
        LIMIT 1
        """,
        (mid, aid),
    ).fetchone()
    if owed_row is None:
        owed_row = conn.execute(
            """
            SELECT id, (amount - paid_amount) AS remaining FROM obligations
            WHERE payer_id = ? AND payee_id = ? AND status = 'open' AND (amount - paid_amount) > 0
            LIMIT 1
            """,
            (mid, aid),
        ).fetchone()

    # Check steady work / need with this master
    shifts_for_master = conn.execute(
        """
        SELECT COUNT(*) AS c FROM events e
        JOIN jobs j ON j.id = json_extract(e.payload_json, '$.job_id')
        WHERE e.event_type = 'job_worked' AND e.actor_id = ? AND j.employer_id = ?
        """,
        (aid, mid),
    ).fetchone()
    worked_count = int(shifts_for_master["c"]) if shifts_for_master is not None else 0
    has_ref = has_reference_from(conn, aid, mid)

    bal = account_balance(conn, aid)
    offered_fee = int(fee) if fee is not None else None
    ref_hours_txt = f"{APPRENTICE_REFERENCE_HOURS} practice hours ({APPRENTICE_REFERENCE_SESSIONS} three-hour sessions) toward a written reference"

    if owed_row is not None:
        return {
            "accepted": True,
            "reason_kind": "debt",
            "fee": 0,
            "owed_note": f"Instruction credited against what {person_ref_token(mid)} owes; owes {ref_hours_txt}.",
            "reply": f'{person_ref_token(mid)} nods grimly. "I owe you. I\'ll take you on for {sname} and call the bench time part of the square."',
        }
    if trust >= 20:
        actual_trust_fee = offered_fee if offered_fee is not None else 0
        return {
            "accepted": True,
            "reason_kind": "trust",
            "fee": actual_trust_fee,
            "owed_note": f"Accepted on trust by {person_ref_token(mid)}; owes {ref_hours_txt}.",
            "reply": f'{person_ref_token(mid)} sizes you up and nods. "You\'ve kept your word with me. Show up on time and I\'ll teach you {sname.lower()} properly."',
        }
    if (worked_count >= 3 or has_ref) and (
        (offered_fee is not None and offered_fee >= standard_fee // 2)
        or (offered_fee is None and bal >= standard_fee // 2)
    ):
        actual_fee = max(offered_fee, standard_fee // 2) if offered_fee is not None else (standard_fee // 2)
        return {
            "accepted": True,
            "reason_kind": "need",
            "fee": actual_fee,
            "owed_note": f"Paid {actual_fee} scrip and proven on shifts; owes {ref_hours_txt}.",
            "reply": f'{person_ref_token(mid)} checks the roster. "You\'ve already pulled weight here and I need steady hands. {actual_fee} scrip for tools and stock, and you\'re on."',
        }
    if (offered_fee is not None and offered_fee >= standard_fee) or (
        offered_fee is None and bal >= standard_fee
    ):
        actual_fee = offered_fee if offered_fee is not None else standard_fee
        return {
            "accepted": True,
            "reason_kind": "fee",
            "fee": actual_fee,
            "owed_note": f"Paid {actual_fee} scrip apprenticeship fee to {person_ref_token(mid)}; owes {ref_hours_txt}.",
            "reply": f'{person_ref_token(mid)} counts the terms. "{actual_fee} scrip covers wasted stock and my time. Show up ready to work and I\'ll teach you {sname.lower()}."',
        }

    short_hint = ""
    if offered_fee is None and bal < standard_fee:
        short_hint = f" You're {standard_fee - bal} scrip short of the {standard_fee} scrip fee."
    return {
        "accepted": False,
        "reason_kind": "refused",
        "required_fee": standard_fee,
        "reply": (
            f'{person_ref_token(mid)} shakes their head. "Training someone in {sname.lower()} eats my hours and ruins good stock. '
            f'Earn my trust first, pull a few shifts for me with {standard_fee // 2} scrip toward materials, '
            f'or bring the full {standard_fee} scrip fee."{short_hint}'
        ),
    }


def start_apprenticeship(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    master_row: sqlite3.Row,
    apprentice_row: sqlite3.Row,
    skill_id: str,
    fee: int,
    sim_time: str,
    location_id: str,
    player_is_master: bool = False,
) -> dict[str, Any]:
    """Start an apprenticeship after checking master acceptance and transferring any agreed fee."""
    decision = evaluate_apprenticeship_request(
        conn,
        master_row=master_row,
        apprentice_row=apprentice_row,
        skill_id=skill_id,
        fee=fee,
        sim_time=sim_time,
        player_is_master=player_is_master,
    )
    if not decision["accepted"]:
        raise RefusalError(decision["reply"])

    mid = str(master_row["id"])
    aid = str(apprentice_row["id"])
    assert_on_station_for_action(conn, aid, action_label="start an apprenticeship")
    require_acting_person(
        conn,
        mid,
        sim_time=sim_time,
        required_office="apprentice_master",
        action_label="take on an apprentice",
    )
    actual_fee = int(decision.get("fee", 0))
    if actual_fee > 0:
        bal = account_balance(conn, aid)
        if bal < actual_fee:
            raise RefusalError(f"Insufficient funds: have {bal} scrip, need {actual_fee} scrip")
        pay_or_charge(
            conn,
            event_log,
            sim_time=sim_time,
            from_account=aid,
            to_account=mid,
            amount=actual_fee,
            description=f"Apprenticeship fee for {skill_id} with {person_ref_token(mid)}",
            entry_type="apprenticeship_fee",
            actor_id=aid,
            location_id=location_id,
            route_dead_payee=False,
        )

    appr_id = f"appr:{mid}:{aid}:{skill_id}:{sim_time}"
    event_log.append(
        sim_time=sim_time,
        event_type="apprenticeship_started",
        actor_id=aid if not player_is_master else mid,
        location_id=location_id,
        visibility="public",
        payload={
            "apprenticeship_id": appr_id,
            "master_id": mid,
            "apprentice_id": aid,
            "skill_id": skill_id,
            "reason_kind": decision["reason_kind"],
            "fee_paid": actual_fee,
            "owed_note": decision["owed_note"],
        },
    )
    return {
        "apprenticeship_id": appr_id,
        "master_id": mid,
        "apprentice_id": aid,
        "skill_id": skill_id,
        "reason_kind": decision["reason_kind"],
        "fee_paid": actual_fee,
        "owed_note": decision["owed_note"],
        "summary": decision["reply"],
    }


def assert_body_available_for_activity(
    conn: sqlite3.Connection,
    person_id: str,
    *,
    activity: str,
    sim_time: str,
    duration_minutes: int = 0,
    allow_active_shift: bool = False,
    allow_aboard_ship: bool = False,
    is_self: bool = True,
) -> None:
    """Enforce 'one body does one thing at a time' across shifts, drills, exams, training, passages, and timed acts."""
    p_row = conn.execute(
        "SELECT id, name, status, ship_id, location_id FROM people WHERE id = ?",
        (person_id,),
    ).fetchone()
    if p_row is None or p_row["status"] != "alive":
        raise RefusalError(
            f"You must be alive to {activity}"
            if is_self
            else f"{person_ref_token(person_id)} is unavailable for {activity}"
        )
    if not allow_aboard_ship and p_row["ship_id"] is not None:
        raise RefusalError(
            f"Cannot {activity} while aboard ship"
            if is_self
            else f"{person_ref_token(person_id)} is currently aboard ship and unavailable for {activity}"
        )
    if not allow_active_shift:
        active_shift = conn.execute(
            """
            SELECT id, title, location_id FROM jobs
            WHERE status = 'active' AND job_kind = 'shift' AND holder_id = ?
            ORDER BY created_event_seq ASC LIMIT 1
            """,
            (person_id,),
        ).fetchone()
        if active_shift is not None:
            if is_self:
                raise RefusalError(
                    f"You are currently on shift ('{active_shift['title']}'); "
                    f"finish or quit it before {activity}"
                )
            raise RefusalError(
                f"{person_ref_token(person_id)} is currently on shift and unavailable for {activity}"
            )
    if duration_minutes > 0 and sim_time:
        end_time = add_duration(sim_time, minutes=int(duration_minutes))
        # Check if person_id is booked/crewed on any berthed ship departing within [sim_time, end_time).
        booked_ships: dict[str, str] = {}
        for sh in conn.execute(
            "SELECT id, name, captain_id, crew_ids_json FROM ships WHERE status IN ('berthed', 'docked')"
        ).fetchall():
            crew_ids = set(json.loads(sh["crew_ids_json"] or "[]"))
            if sh["captain_id"]:
                crew_ids.add(str(sh["captain_id"]))
            if person_id in crew_ids:
                booked_ships[str(sh["id"])] = str(sh["name"])
        for bj in conn.execute(
            "SELECT subject_id FROM jobs WHERE status = 'active' AND job_kind = 'berth' AND holder_id = ?",
            (person_id,),
        ).fetchall():
            if bj["subject_id"] and str(bj["subject_id"]) not in booked_ships:
                sh = conn.execute("SELECT name, status FROM ships WHERE id = ?", (bj["subject_id"],)).fetchone()
                if sh is not None and sh["status"] in ("berthed", "docked"):
                    booked_ships[str(bj["subject_id"])] = str(sh["name"])
        if booked_ships:
            dep_placeholders = ",".join("?" for _ in SHIP_DEPARTURE_EVENT_KINDS)
            for ev in conn.execute(
                f"""
                SELECT due_time, payload_json FROM due_events
                WHERE status = 'pending' AND kind IN ({dep_placeholders})
                ORDER BY due_time ASC
                """,
                SHIP_DEPARTURE_EVENT_KINDS,
            ).fetchall():
                try:
                    ep = json.loads(ev["payload_json"] or "{}")
                except (ValueError, TypeError):
                    continue
                sid = str(ep.get("ship_id") or "")
                if sid in booked_ships:
                    dep_t = str(ev["due_time"])
                    if sim_time <= dep_t < end_time:
                        sname = booked_ships[sid]
                        if is_self:
                            raise RefusalError(
                                f"Your passage aboard {sname} departs at {dep_t}, overlapping {activity}; "
                                f"wait for departure or leave the berth first"
                            )
                        raise RefusalError(
                            f"{person_ref_token(person_id)} departs aboard {sname} at {dep_t}, overlapping {activity}"
                        )


def run_apprenticeship_training(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    apprenticeship_id: str,
    actor_row: sqlite3.Row,
    sim_time: str,
    advance_fn: Callable[..., dict[str, Any]],
) -> dict[str, Any]:
    """Run one hands-on apprenticeship training session (real time, both present, max 1/day)."""
    appr = conn.execute("SELECT * FROM apprenticeships WHERE id = ?", (apprenticeship_id,)).fetchone()
    if appr is None or appr["status"] != "active":
        raise RefusalError(f"Apprenticeship '{apprenticeship_id}' is not active")

    mid = str(appr["master_id"])
    aid = str(appr["apprentice_id"])
    sid = str(appr["skill_id"])
    actor_id = str(actor_row["id"])
    if actor_id not in (mid, aid):
        raise RefusalError("You are not a party to that apprenticeship")
    assert_body_available_for_activity(
        conn,
        actor_id,
        activity="apprenticeship training",
        sim_time=sim_time,
        duration_minutes=APPRENTICE_SESSION_HOURS * 60,
        allow_active_shift=False,
        is_self=True,
    )

    other_id = mid if actor_id == aid else aid
    assert_body_available_for_activity(
        conn,
        other_id,
        activity="apprenticeship training",
        sim_time=sim_time,
        duration_minutes=APPRENTICE_SESSION_HOURS * 60,
        allow_active_shift=False,
        is_self=False,
    )
    other = require_acting_person(
        conn,
        other_id,
        sim_time=sim_time,
        action_label="run apprenticeship training",
    )
    other_loc, other_act = effective_person_location(conn, other, sim_time)
    master_row = conn.execute("SELECT * FROM people WHERE id = ?", (mid,)).fetchone()
    wp_id, wp_name, bench_hours = teacher_bench_hours(conn, master_row)
    sname_lbl = str((skill_catalog(conn).get(sid) or {}).get("name") or sid)
    if other_loc != actor_row["location_id"]:
        where_hint = f" at {wp_name}" + (f" ({bench_hours})" if bench_hours else "") if wp_name else ""
        raise RefusalError(
            f"{person_ref_token(other_id)} is not here right now; meet them in person{where_hint} to train"
        )
    if "sleeping" in str(other_act or "").lower():
        when_hint = f" at {wp_name} ({bench_hours})" if wp_name and bench_hours else (f" at {wp_name}" if wp_name else " during working hours")
        raise RefusalError(
            f"{person_ref_token(other_id)} is asleep right now; meet them{when_hint} to train"
        )
    if wp_id and str(actor_row["location_id"] or "") != wp_id:
        hours_part = f" during their bench hours ({bench_hours})" if bench_hours else ""
        raise RefusalError(
            f"{sname_lbl} lessons run at {wp_name}, not here; meet {person_ref_token(mid)} at {wp_name}{hours_part}"
        )

    today = sim_time[:10]
    if appr["last_session_day"] == today:
        raise RefusalError("You have already done a training session on this apprenticeship today")

    place_row = conn.execute("SELECT * FROM places WHERE id = ?", (actor_row["location_id"],)).fetchone()
    ok_open, open_reason = is_place_open(place_row, sim_time) if place_row is not None else (True, "")
    if not ok_open:
        raise RefusalError(open_reason)

    target_time = add_duration(sim_time, hours=APPRENTICE_SESSION_HOURS)
    adv = advance_fn(
        target_time,
        through=False,
        stop_on_notices=False,
        reason=f"apprentice_train:{apprenticeship_id}",
        actor_id=actor_id,
        expected_place=actor_row["location_id"],
    )
    if adv.get("stopped_for_decision"):
        raise RefusalError(adv.get("stop_reason") or "A pending decision must be resolved first")
    if not adv.get("recheck_ok", True):
        raise RefusalError(adv.get("recheck_reason") or "Training could not be completed")
    now = adv["time"]

    # Re-check liveness and station presence after time passes
    m_after = conn.execute("SELECT status, ship_id FROM people WHERE id = ?", (mid,)).fetchone()
    a_after = conn.execute("SELECT status, ship_id FROM people WHERE id = ?", (aid,)).fetchone()
    if (
        m_after is None
        or m_after["status"] != "alive"
        or m_after["ship_id"] is not None
        or a_after is None
        or a_after["status"] != "alive"
        or a_after["ship_id"] is not None
    ):
        raise RefusalError("Training could not finish because one party is no longer available on station")

    m_lvl = effective_skill_level(conn, mid, sid, now)
    diff = 4 if m_lvl >= 550 else (3 if m_lvl >= 320 else 2)
    progress = record_skill_practice(
        conn,
        event_log,
        person_id=aid,
        skill_id=sid,
        difficulty=diff,
        hours=float(APPRENTICE_SESSION_HOURS),
        sim_time=now,
        location_id=actor_row["location_id"],
        source="apprenticeship",
        employer_id=mid,
        is_apprentice_session=True,
    )
    event_log.append(
        sim_time=now,
        event_type="apprenticeship_session",
        actor_id=actor_id,
        location_id=actor_row["location_id"],
        visibility="public",
        payload={
            "apprenticeship_id": apprenticeship_id,
            "master_id": mid,
            "apprentice_id": aid,
            "skill_id": sid,
            "hours": APPRENTICE_SESSION_HOURS,
        },
    )
    change_trust(
        conn,
        event_log,
        sim_time=now,
        npc_id=str(mid),
        target_id=str(aid),
        delta=2,
        note=f"Apprenticeship session ({sid})",
        location_id=actor_row["location_id"],
        visibility="system",
        actor_id="system",
        source="apprenticeship_session",
    )

    sessions_after = int(appr["sessions_done"] or 0) + 1
    ref_granted = None
    if sessions_after >= 3:
        ref_granted = maybe_grant_reference(
            conn,
            event_log,
            person_id=aid,
            issuer_id=mid,
            skill_id=sid,
            job_id=None,
            sim_time=now,
            location_id=actor_row["location_id"],
            force=True,
        )

    sname = progress["skill_name"]
    if actor_id == aid:
        summary = (
            f"Trained {APPRENTICE_SESSION_HOURS}h in {sname} under {person_ref_token(mid)} "
            f"(standing: {progress['rank']})."
        )
    else:
        summary = (
            f"Coached {person_ref_token(aid)} for {APPRENTICE_SESSION_HOURS}h in {sname} "
            f"(their standing is now {progress['rank']})."
        )
    if ref_granted:
        summary += f" {person_ref_token(mid)} wrote a reference for {sname}."

    return {
        "apprenticeship_id": apprenticeship_id,
        "skill_id": sid,
        "sessions_done": sessions_after,
        "hours": APPRENTICE_SESSION_HOURS,
        "skill_progress": progress,
        "reference_granted": ref_granted,
        "summary": summary,
        "time": now,
    }


def apply_apprentice_heir_inheritance(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    deceased_id: str,
    heir_id: str,
    sim_time: str,
) -> list[dict[str, Any]]:
    """When a master dies and control passes to a trained apprentice heir, inherit a fraction of the lead.

    Uses the single constant `APPRENTICE_INHERITANCE_FRACTION`. An heir who never trained as an
    apprentice of `deceased_id` inherits nothing and starts fresh.
    """
    rows = conn.execute(
        """
        SELECT DISTINCT skill_id
        FROM apprenticeships
        WHERE master_id = ? AND apprentice_id = ? AND sessions_done >= 1
        ORDER BY skill_id ASC
        """,
        (deceased_id, heir_id),
    ).fetchall()
    inherited: list[dict[str, Any]] = []
    for r in rows:
        sid = str(r["skill_id"])
        master_lvl = effective_skill_level(conn, deceased_id, sid, sim_time)
        heir_lvl = effective_skill_level(conn, heir_id, sid, sim_time)
        if master_lvl <= heir_lvl:
            continue
        new_lvl = round(
            min(
                MAX_SKILL_LEVEL,
                heir_lvl + APPRENTICE_INHERITANCE_FRACTION * (master_lvl - heir_lvl),
            ),
            4,
        )
        if new_lvl <= heir_lvl:
            continue
        event_log.append(
            sim_time=sim_time,
            event_type="skill_inherited",
            actor_id="system",
            visibility="public",
            payload={
                "person_id": heir_id,
                "from_master_id": deceased_id,
                "skill_id": sid,
                "level_before": round(heir_lvl, 4),
                "level_after": new_lvl,
                "fraction": APPRENTICE_INHERITANCE_FRACTION,
            },
        )
        inherited.append(
            {
                "skill_id": sid,
                "rank_before": rank_for_level(heir_lvl),
                "rank_after": rank_for_level(new_lvl),
            }
        )
    return inherited


def on_person_dies_skills_and_apprenticeships(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    sim_time: str,
    reason: str = "person_died",
) -> None:
    """Close active apprenticeships when either master or apprentice dies or goes missing."""
    rows = conn.execute(
        """
        SELECT id FROM apprenticeships
        WHERE status = 'active' AND (master_id = ? OR apprentice_id = ?)
        ORDER BY id ASC
        """,
        (person_id, person_id),
    ).fetchall()
    for r in rows:
        event_log.append(
            sim_time=sim_time,
            event_type="apprenticeship_ended",
            actor_id="system",
            visibility="public",
            payload={
                "apprenticeship_id": r["id"],
                "status": "ended",
                "reason": reason,
            },
        )


# ---------- Player-safe view & integrity checks ----------


def view_skills_for_person(
    conn: sqlite3.Connection,
    person_id: str,
    sim_time: str,
    *,
    storyteller: bool = False,
) -> dict[str, Any]:
    """Return a person's skills (words only for players), certificates, references, and apprenticeships."""
    from methuselah.courses import certificates_for_person

    catalog = skill_catalog(conn)
    rows = conn.execute(
        "SELECT skill_id FROM person_skills WHERE person_id = ? ORDER BY level DESC, skill_id ASC",
        (person_id,),
    ).fetchall()
    skills_out: list[dict[str, Any]] = []
    for r in rows:
        sid = str(r["skill_id"])
        st = effective_skill_state(conn, person_id, sid, sim_time)
        sdef = catalog.get(sid) or {}
        entry: dict[str, Any] = {
            "id": sid,
            "name": str(sdef.get("name", sid)),
            "family": str(sdef.get("family", "")),
            "rank": st["rank"],
            "staleness": st["staleness"],
        }
        if storyteller:
            entry["internal_level"] = st["level"]
            entry["peak_level"] = st["peak_level"]
            entry["floor_level"] = st["floor_level"]
            entry["practice_count"] = st["practice_count"]
        skills_out.append(entry)

    certs = certificates_for_person(conn, person_id, sim_time)
    refs = [
        {
            "id": str(r["id"]),
            "from": describe_person_naturally(
                conn, person_id, str(r["issuer_id"]), include_workplace=True, storyteller=storyteller
            ),
            "skill_id": r["skill_id"],
            "note": str(r["note"]),
            "issued_at": str(r["issued_at"]),
        }
        for r in conn.execute(
            "SELECT * FROM person_references WHERE person_id = ? ORDER BY issued_at ASC, id ASC",
            (person_id,),
        ).fetchall()
    ]
    apprs: list[dict[str, Any]] = []
    for a in conn.execute(
        """
        SELECT * FROM apprenticeships
        WHERE apprentice_id = ? OR master_id = ?
        ORDER BY started_at ASC, id ASC
        """,
        (person_id, person_id),
    ).fetchall():
        sid = str(a["skill_id"])
        mid = str(a["master_id"])
        aid = str(a["apprentice_id"])
        sessions_done = int(a["sessions_done"] or 0)
        hours_done = sessions_done * APPRENTICE_SESSION_HOURS
        hours_owed = max(0, APPRENTICE_REFERENCE_HOURS - hours_done)
        sessions_owed = max(0, APPRENTICE_REFERENCE_SESSIONS - sessions_done)
        master_row = conn.execute("SELECT * FROM people WHERE id = ?", (mid,)).fetchone()
        wp_id, wp_name, bench_hours = teacher_bench_hours(conn, master_row)
        prog = next_rank_progress(conn, aid, sid, sim_time, master_id=mid)
        if hours_owed > 0:
            owed_note = (
                f"{hours_owed} practice hours owed ({sessions_owed} three-hour session"
                f"{'s' if sessions_owed != 1 else ''} remaining toward written reference; {hours_done}h done)."
            )
        else:
            owed_note = f"0 practice hours owed ({hours_done}h completed; written reference earned)."
        apprs.append(
            {
                "id": str(a["id"]),
                "role": "apprentice" if aid == person_id else "master",
                "other": describe_person_naturally(
                    conn,
                    person_id,
                    mid if aid == person_id else aid,
                    storyteller=storyteller,
                ),
                "skill_id": sid,
                "skill_name": str((catalog.get(sid) or {}).get("name", sid)),
                "status": str(a["status"]),
                "sessions_done": sessions_done,
                "hours_done": hours_done,
                "sessions_for_reference": APPRENTICE_REFERENCE_SESSIONS,
                "practice_hours_owed": hours_owed,
                "workplace": wp_name,
                "workplace_id": wp_id,
                "bench_hours": bench_hours or None,
                "current_rank": prog["current_rank"],
                "next_rank": prog["next_rank"],
                "next_rank_standard": prog["next_rank_standard"],
                "estimated_sessions_to_next_rank": prog["estimated_sessions_to_next_rank"],
                "owed_note": owed_note,
            }
        )
    return {
        "skills": skills_out,
        "certificates": certs,
        "references": refs,
        "apprenticeships": apprs,
    }


_APPRENTICE_QUERY_RE = re.compile(
    r"\b(?:"
    r"practice\s+hours?|hours?\s+owed|sessions?\s+(?:left|remaining|owed|done)|"
    r"next\s+(?:rank|mark|standard|level|step)|"
    r"what\s+(?:mark|standard|test)|"
    r"stop\s+being\s+a\s+novice|still\s+a\s+novice|"
    r"novice|competent|seasoned|standing|on\s+your\s+slate|"
    r"when\s+(?:do\s+you\s+want|should\s+i|to\s+come|are\s+you\s+at\s+the\s+(?:bench|yard|desk|bay)|do\s+lessons)|"
    r"where\s+is\s+the\s+bench|bench\s+hours?|apprentice(?:ship)?\s+(?:hours?|terms?|slate|standard|sessions?)"
    r")\b",
    re.IGNORECASE,
)


def apprenticeship_talk_context(
    conn: sqlite3.Connection,
    npc_row: sqlite3.Row,
    player_row: sqlite3.Row,
    positive_text: str,
    sim_time: str,
) -> dict[str, Any] | None:
    """Answer an apprentice's (or prospective apprentice's) concrete questions about owed hours,
    next-rank standard, or real bench hours directly from engine state."""
    if not positive_text or not _APPRENTICE_QUERY_RE.search(positive_text):
        return None
    mid = str(npc_row["id"])
    pid = str(player_row["id"])
    catalog = skill_catalog(conn)

    # 1. Check active apprenticeship between this master and the player
    appr = conn.execute(
        """
        SELECT * FROM apprenticeships
        WHERE master_id = ? AND apprentice_id = ? AND status = 'active'
        ORDER BY started_at DESC LIMIT 1
        """,
        (mid, pid),
    ).fetchone()
    if appr is not None:
        sid = str(appr["skill_id"])
        sname = str((catalog.get(sid) or {}).get("name") or sid)
        sessions_done = int(appr["sessions_done"] or 0)
        hours_done = sessions_done * APPRENTICE_SESSION_HOURS
        hours_owed = max(0, APPRENTICE_REFERENCE_HOURS - hours_done)
        sessions_owed = max(0, APPRENTICE_REFERENCE_SESSIONS - sessions_done)
        wp_id, wp_name, bench_hours = teacher_bench_hours(conn, npc_row)
        prog = next_rank_progress(conn, pid, sid, sim_time, master_id=mid)

        parts: list[str] = []
        if hours_owed > 0:
            parts.append(
                f"You've logged {hours_done} hours ({sessions_done} session{'s' if sessions_done != 1 else ''}) "
                f"in {sname}, with {hours_owed} practice hours owed ({sessions_owed} more three-hour session"
                f"{'s' if sessions_owed != 1 else ''}) before I write your reference."
            )
        else:
            parts.append(
                f"You've logged {hours_done} hours ({sessions_done} sessions) in {sname}—0 practice hours owed; "
                f"you've already earned my written reference."
            )
        if prog["next_rank"]:
            est_s = int(prog["estimated_sessions_to_next_rank"])
            parts.append(
                f"You stand at {prog['current_rank']} right now. For {prog['next_rank']} standing, "
                f"the mark I'm watching for is: {prog['next_rank_standard']} "
                f"(roughly {est_s} more three-hour bench session{'s' if est_s != 1 else ''} at steady pace)."
            )
        else:
            parts.append(f"You already hold {prog['current_rank']} standing in {sname}.")
        if wp_name and bench_hours:
            parts.append(f"Lessons run at {wp_name} during my bench hours ({bench_hours}).")
        elif wp_name:
            parts.append(f"Lessons run at {wp_name}.")

        says = " ".join(parts)
        return {
            "subject": f"apprenticeship-progress:{sid}:{sessions_done}:{prog['current_rank']}",
            "says": says,
            "conveys": says,
        }

    # 2. Not yet apprenticed: if this NPC is a recognized master and the player asks about bench hours / standards
    m_skills = conn.execute(
        "SELECT skill_id, level FROM person_skills WHERE person_id = ? ORDER BY level DESC",
        (mid,),
    ).fetchall()
    taught: list[tuple[str, dict[str, Any]]] = []
    for r in m_skills:
        sid = str(r["skill_id"])
        sdef = catalog.get(sid)
        if not sdef:
            continue
        if RANK_ORDER.get(effective_skill_rank(conn, mid, sid, sim_time), 0) >= RANK_ORDER["expert"]:
            taught.append((sid, sdef))
    if not taught:
        return None
    # Only fire for prospective apprentices if they explicitly asked about standards/bench hours/apprenticeship
    if not re.search(
        r"\b(?:bench\s+hours?|when\s+do\s+lessons|apprentice|hours?\s+owed|what\s+(?:mark|standard|test)|next\s+rank)\b",
        positive_text,
        re.IGNORECASE,
    ):
        return None
    sid, sdef = taught[0]
    for c_sid, c_def in taught:
        if c_sid.replace("-", " ") in positive_text.lower() or str(c_def.get("name", "")).lower() in positive_text.lower():
            sid, sdef = c_sid, c_def
            break
    sname = str(sdef.get("name") or sid)
    fee = int(sdef.get("apprentice_fee", 240))
    wp_id, wp_name, bench_hours = teacher_bench_hours(conn, npc_row)
    prog = next_rank_progress(conn, pid, sid, sim_time, master_id=mid)
    where_txt = f" at {wp_name} ({bench_hours})" if wp_name and bench_hours else (f" at {wp_name}" if wp_name else "")
    says = (
        f"I teach {sname}{where_txt} in three-hour bench sessions—{APPRENTICE_REFERENCE_HOURS} hours "
        f"({APPRENTICE_REFERENCE_SESSIONS} sessions) earns my written reference. Full fee is {fee} scrip "
        f"(or {fee // 2} after a few paid shifts with me, or waived if you've earned my trust)."
    )
    if prog["next_rank"] and prog["next_rank_standard"]:
        says += f" To reach {prog['next_rank']}, I expect: {prog['next_rank_standard']}"
    return {
        "subject": f"master-terms:{sid}",
        "says": says,
        "conveys": says,
    }


def verify_skills(conn: sqlite3.Connection) -> list[str]:
    """Integrity checks for skills, apprenticeships, and references (run by `check` and `rebuild`)."""
    errors: list[str] = []
    for r in conn.execute("SELECT * FROM person_skills ORDER BY person_id, skill_id").fetchall():
        lvl = float(r["level"])
        peak = float(r["peak_level"])
        flr = float(r["floor_level"])
        if lvl < 0 or lvl > MAX_SKILL_LEVEL:
            errors.append(f"Skill invariant: {r['person_id']}/{r['skill_id']} out-of-range level={lvl}")
        if peak < lvl - 1e-3:
            errors.append(f"Skill invariant: {r['person_id']}/{r['skill_id']} peak={peak} < level={lvl}")
        if flr < 0 or flr > peak + 1e-3:
            errors.append(f"Skill invariant: {r['person_id']}/{r['skill_id']} invalid floor={flr}")
        if int(r["practice_count"]) < 0:
            errors.append(f"Skill invariant: {r['person_id']}/{r['skill_id']} negative practice_count")

    for a in conn.execute("SELECT * FROM apprenticeships ORDER BY id").fetchall():
        if a["master_id"] == a["apprentice_id"]:
            errors.append(f"Apprenticeship invariant: '{a['id']}' has master == apprentice")
        if a["status"] == "active":
            for col in ("master_id", "apprentice_id"):
                prow = conn.execute("SELECT status FROM people WHERE id = ?", (a[col],)).fetchone()
                if prow is None or prow["status"] != "alive":
                    errors.append(
                        f"Apprenticeship invariant: active '{a['id']}' references non-living {col}='{a[col]}'"
                    )
    return errors
