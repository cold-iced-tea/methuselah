"""Fifteenth additions Part 6: Friendship is play.

Builds observable, number-free relationship behaviour from public player-resident
history: greeting by name, saving a seat, asking how it went, coming to find the
player, introducing someone they like, confiding personally, and cooling when the
player is unreliable.
"""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from methuselah.clock import add_duration, parse_sim_time, weekday_and_minutes
from methuselah.details_and_requests import (
    TERMINAL_REQUEST_STATUSES,
    check_request_conditions,
    person_details_list,
    person_life_dict,
    person_remembered_answers,
    person_request_states,
    person_requests_defs,
)
from methuselah.events import EventLog
from methuselah.knowledge import get_attribute
from methuselah.world import effective_person_location, is_place_open

_RETURN_PROMISE_RE = re.compile(
    r"\b(?:come\s+back|return|back\s+(?:before|by|later|tomorrow|tonight|soon)|"
    r"check\s+in|drop\s+by|stop\s+by|see\s+you\s+(?:later|tomorrow|again|back)|visit\s+again)\b",
    re.IGNORECASE,
)

_MEAL_REASON_RE = re.compile(
    r"\b(?:bowl|noodles?|broth|meal|tea|coffee|drink|cup|breakfast|lunch|dinner|supper|food|eat)\b",
    re.IGNORECASE,
)


# Unified trust-gain policy (Seventh review Finding 3):
# Single daily cap across ALL positive trust sources combined for one `(npc_id, target_id)` pair.
DAILY_TRUST_GAIN_CAP = 18

# Diminishing curves for repeated kindnesses across distinct days (0-indexed by prior days of that kind)
_VISIT_AM_DIMINISHING = (3, 2, 2, 1)
_VISIT_PM_DELTA = 1
_MEAL_DIMINISHING = (3, 2, 1)
_QUICK_PROMISE_DIMINISHING = (3, 2, 1)
_SUBSTANTIVE_PROMISE_SAME_DAY = (10, 4, 2, 0)
_SUBSTANTIVE_PROMISE_MIN_HOURS = 6.0


def _current_trust(conn: sqlite3.Connection, npc_id: str, player_id: str) -> int:
    row = conn.execute(
        "SELECT trust FROM relationships WHERE person_id = ? AND target_id = ?",
        (npc_id, player_id),
    ).fetchone()
    return int(row["trust"]) if row is not None else 0


def daily_trust_gained(
    conn: sqlite3.Connection,
    npc_id: str,
    target_id: str,
    day_str: str,
) -> int:
    """Return total positive trust gained by `target_id` from `npc_id` on UTC day `day_str` (YYYY-MM-DD)."""
    total = 0
    for row in conn.execute(
        """
        SELECT payload_json FROM events
        WHERE event_type = ? AND sim_time LIKE ?
        """,
        ("relationship_updated", f"{day_str}%"),
    ).fetchall():
        try:
            p = json.loads(row["payload_json"])
        except (ValueError, TypeError):
            continue
        if str(p.get("person_id") or "") != npc_id or str(p.get("target_id") or "") != target_id:
            continue
        d = int(p.get("trust_delta") if "trust_delta" in p else p.get("delta", 0) or 0)
        if d > 0:
            total += d
    return total


def is_broken_promise_cooldown_active(
    conn: sqlite3.Connection,
    player_id: str,
    npc_id: str,
) -> bool:
    """Return True if the player's latest resolved promise to `npc_id` was broken."""
    last_pr = conn.execute(
        """
        SELECT status FROM promises
        WHERE promiser_id = ? AND promisee_id = ? AND status IN ('kept', 'broken')
        ORDER BY created_event_seq DESC LIMIT 1
        """,
        (player_id, npc_id),
    ).fetchone()
    return bool(last_pr is not None and last_pr["status"] == "broken")


def _count_prior_kindness_days(
    conn: sqlite3.Connection,
    npc_id: str,
    target_id: str,
    note_prefix: str,
    *,
    exclude_day: str | None = None,
) -> int:
    """Count distinct prior calendar days on which `npc_id` granted positive trust to `target_id` with `note_prefix`."""
    days: set[str] = set()
    for row in conn.execute(
        """
        SELECT sim_time, payload_json FROM events
        WHERE event_type = ? AND payload_json LIKE ?
        """,
        ("relationship_updated", f"%{note_prefix}%"),
    ).fetchall():
        try:
            p = json.loads(row["payload_json"])
        except (ValueError, TypeError):
            continue
        if str(p.get("person_id") or "") != npc_id or str(p.get("target_id") or "") != target_id:
            continue
        d = int(p.get("trust_delta") if "trust_delta" in p else p.get("delta", 0) or 0)
        if d <= 0:
            continue
        note = str(p.get("note") or "")
        if not note.startswith(note_prefix):
            continue
        day_s = str(row["sim_time"])[:10]
        if exclude_day and day_s == exclude_day:
            continue
        days.add(day_s)
    return len(days)


def _count_same_day_note_prefix(
    conn: sqlite3.Connection,
    npc_id: str,
    target_id: str,
    day_str: str,
    note_prefix: str,
) -> int:
    """Count same-day positive trust events matching `note_prefix`."""
    count = 0
    for row in conn.execute(
        """
        SELECT payload_json FROM events
        WHERE event_type = ? AND sim_time LIKE ? AND payload_json LIKE ?
        """,
        ("relationship_updated", f"{day_str}%", f"%{note_prefix}%"),
    ).fetchall():
        try:
            p = json.loads(row["payload_json"])
        except (ValueError, TypeError):
            continue
        if str(p.get("person_id") or "") != npc_id or str(p.get("target_id") or "") != target_id:
            continue
        d = int(p.get("trust_delta") if "trust_delta" in p else p.get("delta", 0) or 0)
        if d <= 0:
            continue
        if str(p.get("note") or "").startswith(note_prefix):
            count += 1
    return count


def apply_capped_trust_gain(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    npc_id: str,
    target_id: str,
    delta: int,
    note: str,
    location_id: str | None = None,
    visibility: str = "private",
    actor_id: str | None = None,
) -> tuple[int, int]:
    """Single central gateway for applying trust changes from `npc_id` toward `target_id`.

    Positive gains toward the active player are clamped to `DAILY_TRUST_GAIN_CAP` across ALL
    trust sources combined on the same calendar day. Negative deltas are never clamped by the
    positive daily cap.

    Returns `(applied_delta, new_trust)`.
    """
    cur = _current_trust(conn, npc_id, target_id)
    req_delta = int(delta)
    if req_delta == 0:
        return 0, cur
    if req_delta > 0:
        # Enforce unified daily cap on positive trust toward player characters
        target_row = conn.execute(
            "SELECT is_player FROM people WHERE id = ?", (target_id,)
        ).fetchone()
        if target_row is not None and int(target_row["is_player"] or 0) == 1:
            gained_today = daily_trust_gained(conn, npc_id, target_id, sim_time[:10])
            remaining = max(0, DAILY_TRUST_GAIN_CAP - gained_today)
            applied_delta = min(req_delta, remaining)
        else:
            applied_delta = req_delta
    else:
        applied_delta = req_delta

    if applied_delta == 0:
        return 0, cur

    new_t = max(-100, min(100, cur + applied_delta))
    rel = conn.execute(
        "SELECT kind FROM relationships WHERE person_id = ? AND target_id = ?",
        (npc_id, target_id),
    ).fetchone()
    kind = str(rel["kind"]) if (rel is not None and rel["kind"]) else "acquaintance"
    event_log.append(
        sim_time=sim_time,
        event_type="relationship_updated",
        actor_id=actor_id if actor_id is not None else npc_id,
        location_id=location_id,
        visibility=visibility,
        payload={
            "person_id": npc_id,
            "target_id": target_id,
            "trust": new_t,
            "trust_delta": applied_delta,
            "kind": kind,
            "note": note,
        },
    )
    return applied_delta, new_t


def promise_is_substantive(
    conn: sqlite3.Connection,
    *,
    promise_id: str,
    promiser_id: str,
    promisee_id: str,
    created_seq: int,
    sim_time: str,
) -> bool:
    """Return True iff keeping this promise cost real effort, scrip, work, or a real span of time.

    A promise counts as substantive when ANY of the following holds:
      1. It is attached to a scheduled appointment (`appointment:<promise_id>`).
      2. Since creating it, the promiser paid scrip to `promisee_id`.
      3. Since creating it, the promiser completed a request for `promisee_id`.
      4. Since creating it, the promiser finished a job/shift/delivery for `promisee_id`.
      5. At least 6 sim-hours have elapsed between creating and keeping it.
    """
    if get_attribute(conn, promiser_id, f"appointment:{promise_id}", None) is not None:
        return True

    # Check elapsed time since promise creation
    ev_row = conn.execute(
        "SELECT sim_time FROM events WHERE seq = ?",
        (int(created_seq),),
    ).fetchone()
    if ev_row is not None and ev_row["sim_time"]:
        try:
            elapsed_h = (
                parse_sim_time(sim_time) - parse_sim_time(str(ev_row["sim_time"]))
            ).total_seconds() / 3600.0
            if elapsed_h >= _SUBSTANTIVE_PROMISE_MIN_HOURS:
                return True
        except (ValueError, TypeError):
            pass

    # Paid scrip to promisee since creating the promise
    for lrow in conn.execute(
        """
        SELECT payload_json FROM events
        WHERE event_type = ? AND seq > ?
        """,
        ("ledger_posted", int(created_seq)),
    ).fetchall():
        try:
            lp = json.loads(lrow["payload_json"])
        except (ValueError, TypeError):
            continue
        lines = lp.get("lines") or []
        paid_from = any(
            str(ln.get("account_id") or "") == promiser_id and int(ln.get("delta", 0)) < 0
            for ln in lines
        )
        paid_to = any(
            str(ln.get("account_id") or "") == promisee_id and int(ln.get("delta", 0)) > 0
            for ln in lines
        )
        if paid_from and paid_to:
            return True

    # Completed a request for promisee since creating the promise
    for rrow in conn.execute(
        """
        SELECT payload_json FROM events
        WHERE event_type = ? AND actor_id = ? AND seq > ?
        """,
        ("person_request_updated", promiser_id, int(created_seq)),
    ).fetchall():
        try:
            rp = json.loads(rrow["payload_json"])
        except (ValueError, TypeError):
            continue
        if str(rp.get("person_id") or "") == promisee_id and rp.get("status") == "done":
            return True

    # Completed a job/shift/delivery for promisee since creating the promise
    for jrow in conn.execute(
        """
        SELECT payload_json FROM events
        WHERE event_type = ? AND actor_id = ? AND seq > ?
        """,
        ("job_worked", promiser_id, int(created_seq)),
    ).fetchall():
        try:
            jp = json.loads(jrow["payload_json"])
        except (ValueError, TypeError):
            continue
        jid = jp.get("job_id")
        if not jid:
            continue
        jrec = conn.execute(
            "SELECT employer_id, recipient_id FROM jobs WHERE id = ?",
            (jid,),
        ).fetchone()
        if jrec is not None and (
            str(jrec["employer_id"] or "") == promisee_id
            or str(jrec["recipient_id"] or "") == promisee_id
        ):
            return True

    return False


def apply_kept_promise_trust(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    promise_id: str,
    promiser_id: str,
    promisee_id: str,
    created_seq: int,
    summary: str,
    sim_time: str,
    location_id: str | None = None,
) -> int:
    """Grant trust for a kept promise: real weight for substantive promises, small diminishing
    weight (max once/day) for quick zero-cost promises, always under `DAILY_TRUST_GAIN_CAP`.
    """
    day_str = sim_time[:10]
    substantive = promise_is_substantive(
        conn,
        promise_id=promise_id,
        promiser_id=promiser_id,
        promisee_id=promisee_id,
        created_seq=created_seq,
        sim_time=sim_time,
    )
    if substantive:
        prior_today = _count_same_day_note_prefix(
            conn, promisee_id, promiser_id, day_str, "promise_kept_substantive:"
        )
        idx = min(prior_today, len(_SUBSTANTIVE_PROMISE_SAME_DAY) - 1)
        raw_delta = _SUBSTANTIVE_PROMISE_SAME_DAY[idx]
        note = f"promise_kept_substantive: {summary}"
    else:
        # Quick / zero-cost promise: at most ONE small gain per day, diminishing across days.
        already_today = _count_same_day_note_prefix(
            conn, promisee_id, promiser_id, day_str, "promise_kept_quick:"
        )
        if already_today >= 1:
            return 0
        prior_days = _count_prior_kindness_days(
            conn, promisee_id, promiser_id, "promise_kept_quick:", exclude_day=day_str
        )
        idx = min(prior_days, len(_QUICK_PROMISE_DIMINISHING) - 1)
        raw_delta = _QUICK_PROMISE_DIMINISHING[idx]
        note = f"promise_kept_quick: {summary}"

    if raw_delta <= 0:
        return 0
    applied, _ = apply_capped_trust_gain(
        conn,
        event_log,
        sim_time=sim_time,
        npc_id=promisee_id,
        target_id=promiser_id,
        delta=raw_delta,
        note=note,
        location_id=location_id,
    )
    return applied


def _adjust_trust(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    npc_id: str,
    player_id: str,
    delta: int,
    note: str,
    location_id: str | None = None,
) -> int:
    _, new_t = apply_capped_trust_gain(
        conn,
        event_log,
        sim_time=sim_time,
        npc_id=npc_id,
        target_id=player_id,
        delta=delta,
        note=note,
        location_id=location_id,
    )
    return new_t


def _interaction_stats(
    conn: sqlite3.Connection, viewer_id: str, npc_id: str
) -> dict[str, Any]:
    """Gather public interaction counts strictly scoped to `(viewer_id, npc_id)`."""
    days: set[str] = set()
    last_talk_time: str | None = None
    last_subject = ""

    for row in conn.execute(
        """
        SELECT sim_time, payload_json FROM events
        WHERE event_type = ? AND actor_id = ? AND payload_json LIKE ?
        ORDER BY seq ASC
        """,
        ("dialogue_talked", viewer_id, f'%"{npc_id}"%'),
    ).fetchall():
        try:
            p = json.loads(row["payload_json"])
        except (ValueError, TypeError):
            continue
        if p.get("person_id") != npc_id:
            continue
        days.add(str(row["sim_time"])[:10])
        last_talk_time = str(row["sim_time"])
        t = str(p.get("topic") or "").strip()
        if t and len(t) >= 4:
            last_subject = t[:120]

    for row in conn.execute(
        """
        SELECT sim_time, subject, player_said FROM person_exchanges
        WHERE player_id = ? AND person_id = ?
        ORDER BY created_event_seq ASC
        """,
        (viewer_id, npc_id),
    ).fetchall():
        days.add(str(row["sim_time"])[:10])
        last_talk_time = str(row["sim_time"])
        subj = str(row["subject"] or row["player_said"] or "").strip()
        if subj:
            last_subject = subj[:120]

    promises_kept = 0
    promises_broken = 0
    last_kept_text = ""
    last_broken_text = ""
    for pr in conn.execute(
        """
        SELECT status, summary FROM promises
        WHERE promiser_id = ? AND promisee_id = ?
        ORDER BY created_event_seq ASC
        """,
        (viewer_id, npc_id),
    ).fetchall():
        if pr["status"] == "kept":
            promises_kept += 1
            last_kept_text = str(pr["summary"] or "")
        elif pr["status"] == "broken":
            promises_broken += 1
            last_broken_text = str(pr["summary"] or "")

    # Requests resolved by viewer_id specifically (so heirs do not inherit predecessor credit)
    requests_done = 0
    requests_failed = 0
    for ev in conn.execute(
        """
        SELECT payload_json FROM events
        WHERE event_type = ? AND actor_id = ?
        ORDER BY seq ASC
        """,
        ("person_request_updated", viewer_id),
    ).fetchall():
        try:
            p = json.loads(ev["payload_json"])
        except (ValueError, TypeError):
            continue
        if p.get("person_id") != npc_id:
            continue
        if p.get("status") == "done":
            requests_done += 1
        elif p.get("status") == "failed":
            requests_failed += 1

    # Hostile incidents & visit/meal rapport days by viewer_id
    hostile_count = 0
    for ev in conn.execute(
        """
        SELECT sim_time, payload_json FROM events
        WHERE event_type = ? AND actor_id = ?
        ORDER BY seq ASC
        """,
        ("relationship_updated", npc_id),
    ).fetchall():
        try:
            p = json.loads(ev["payload_json"])
        except (ValueError, TypeError):
            continue
        if p.get("target_id") != viewer_id:
            continue
        note = str(p.get("note") or "").lower()
        if note.startswith(("visit_rapport:", "shared_meal:")):
            days.add(str(ev["sim_time"])[:10])
        if any(w in note for w in ("threat", "insult", "lie", "hostile")):
            hostile_count += 1

    return {
        "days_seen": len(days),
        "last_talk_time": last_talk_time,
        "last_subject": last_subject,
        "promises_kept": promises_kept,
        "promises_broken": promises_broken,
        "last_kept_text": last_kept_text,
        "last_broken_text": last_broken_text,
        "requests_done": requests_done,
        "requests_failed": requests_failed,
        "hostile_count": hostile_count,
    }


def relationship_profile(
    conn: sqlite3.Connection,
    viewer_id: str,
    npc_row: sqlite3.Row,
    sim_time: str,
    *,
    base_mood: str = "",
) -> dict[str, Any]:
    """Return observable, number-free relationship standing, mood, and behavioural cues."""
    from methuselah.visibility import _authored_referred_as_map, met_person_ids

    npc_id = str(npc_row["id"])
    met_ids = met_person_ids(conn, viewer_id)
    introduced = npc_id in met_ids
    trust = _current_trust(conn, npc_id, viewer_id)
    stats = _interaction_stats(conn, viewer_id, npc_id)
    details = person_details_list(conn, npc_id)
    answers = person_remembered_answers(conn, npc_id)

    days_seen = stats["days_seen"]
    kept = stats["promises_kept"]
    broken = stats["promises_broken"]
    req_done = stats["requests_done"]
    req_fail = stats["requests_failed"]
    hostile = stats["hostile_count"]

    if not introduced:
        standing = "stranger"
    elif (
        trust <= -10
        or broken >= 2
        or (broken >= 1 and kept == 0 and trust < 10)
        or (req_fail >= 2 and trust < 5)
        or (hostile >= 1 and trust < 0)
    ):
        standing = "strained"
    elif (
        (trust >= 40 and broken == 0)
        or (days_seen >= 5 and trust >= 28 and broken == 0)
        or (days_seen >= 4 and kept >= 2 and trust >= 24 and broken == 0)
    ):
        standing = "confidant"
    elif (
        (trust >= 22 and broken == 0)
        or (days_seen >= 3 and trust >= 15 and broken == 0)
        or (days_seen >= 2 and (kept >= 1 or req_done >= 1) and trust >= 14 and broken == 0)
    ):
        standing = "friend"
    elif (
        (trust >= 8 and broken == 0)
        or (days_seen >= 2 and trust >= 5 and broken == 0)
        or (kept >= 1 and broken == 0)
        or (req_done >= 1 and broken == 0)
    ):
        standing = "familiar"
    else:
        standing = "acquaintance"

    # Mood follows what happened between them
    if standing == "strained":
        if broken > 0:
            mood = "Cool and guarded; still remembers you did not keep your word."
        elif req_fail > 0:
            mood = "Wary and terse; not counting on you right now."
        else:
            mood = "Wary and tight-lipped after past friction."
    elif standing == "confidant":
        mood = "Unusually open and at ease; speaks to you like someone they truly trust."
    elif standing == "friend":
        mood = "Warm, relaxed, and genuinely glad to see you."
    elif standing == "familiar":
        if kept > 0:
            mood = "Warmed and easy; glad you kept your word."
        elif req_done > 0:
            mood = "Warm and appreciative after you came through for them."
        else:
            mood = "Comfortable and glad to see a familiar face."
    else:
        mood = base_mood or "Steady and occupied with the day."

    greets_by_name = standing in ("familiar", "friend", "confidant")
    seat_saved = standing in ("familiar", "friend", "confidant")

    gap_seconds = 0.0
    crossed_day = False
    if stats.get("last_talk_time") and sim_time:
        try:
            gap_seconds = (parse_sim_time(sim_time) - parse_sim_time(str(stats["last_talk_time"]))).total_seconds()
        except (ValueError, TypeError):
            gap_seconds = 0.0
        crossed_day = str(sim_time)[:10] > str(stats["last_talk_time"])[:10]
    meaningful_gap = (not stats.get("last_talk_time")) or (gap_seconds >= 7200) or (crossed_day and gap_seconds >= 1800)

    follow_up_cue: str | None = None
    if standing in ("familiar", "friend", "confidant") and meaningful_gap:
        if stats["last_kept_text"]:
            follow_up_cue = f"Warmly note that they kept their word ({stats['last_kept_text'][:80]})."
        elif answers:
            follow_up_cue = f"Remember what they told you earlier ('{answers[-1]['answer'][:70]}') if it fits naturally."
        elif stats["last_subject"]:
            follow_up_cue = "Pick up easily where you left off without starting over like strangers."

    # Friend introduction/vouch cue from public life.likes (never leaks unmet full names!)
    can_introduce: dict[str, Any] | None = None
    if standing in ("friend", "confidant"):
        life = person_life_dict(npc_row)
        referred_map = _authored_referred_as_map(conn)
        candidates_intro: list[tuple[int, int, str, sqlite3.Row, bool]] = []
        for idx, liked_id in enumerate(life.get("likes") or []):
            lid = str(liked_id)
            lrow = conn.execute("SELECT * FROM people WHERE id = ? AND status = 'alive'", (lid,)).fetchone()
            if lrow is None or lid == viewer_id:
                continue
            already_vouched = bool(get_attribute(conn, viewer_id, f"vouched:{lid}", False))
            # Prefer unvouched first, then unmet first so friends introduce someone new
            priority = (0 if not already_vouched else 2) + (0 if lid not in met_ids else 1)
            candidates_intro.append((priority, idx, lid, lrow, already_vouched))
        if candidates_intro:
            candidates_intro.sort(key=lambda item: (item[0], item[1]))
            _, _, lid, lrow, already_vouched = candidates_intro[0]
            label = str(lrow["name"]) if lid in met_ids else (referred_map.get(lid) or "a friend of mine")
            place_id = lrow["job_place_id"] or lrow["home_place_id"]
            prow = conn.execute("SELECT name FROM places WHERE id = ?", (place_id,)).fetchone() if place_id else None
            can_introduce = {
                "who": label,
                "target_id": lid if lid in met_ids else None,
                "where": str(prow["name"]) if prow is not None else None,
                "already_vouched": already_vouched,
            }

    # Confiding cue at confidant stage (same shape whether resident has a secret or not)
    confides_personal: str | None = None
    if standing == "confidant":
        life = person_life_dict(npc_row)
        amb = str(life.get("ambition") or "").strip()
        proud = str(life.get("proud_of") or "").strip()
        bits = [b for b in (amb, proud) if b]
        if bits:
            confides_personal = "Ready to confide personally without holding back: " + " / ".join(bits)
        else:
            confides_personal = "Ready to speak openly and confide things they do not share with strangers."

    unreliable_note: str | None = None
    if standing == "strained":
        if broken > 0 and stats["last_broken_text"]:
            unreliable_note = f"Remembers your broken promise ('{stats['last_broken_text'][:80]}') and keeps you at arm's length."
        elif broken > 0:
            unreliable_note = "Remembers you broke your word and keeps you at arm's length."
        elif req_fail > 0:
            unreliable_note = "Remembers you fell through on a favour and stays guarded."

    visible_cues: list[str] = []
    if standing == "strained":
        visible_cues.append("stays cool and brief; keeps distance")
    else:
        import hashlib as _hashlib

        cue_seed = int(_hashlib.sha256(npc_id.encode("utf-8")).hexdigest()[:8], 16)
        if greets_by_name:
            greet_pool = (
                "uses your name easily",
                "gives you an easy nod by name",
                "drops the formal tone and uses your name",
            )
            visible_cues.append(greet_pool[cue_seed % len(greet_pool)])
        if seat_saved:
            job_place = str(npc_row["job_place_id"] or "")
            if job_place in ("wanjiru-counter", "hiring-hall", "port-office", "claims-exchange", "civic-registry"):
                warm_pool = (
                    "pauses their desk work and leans in to listen",
                    "waves you up to the rail ahead of the line",
                    "clears a corner of the counter for you",
                )
            elif job_place in ("repair-yard", "air-plant-annex", "docks-concourse", "berth-14", "berths-north"):
                warm_pool = (
                    "sets their work aside a moment when you walk up",
                    "steps out of the traffic lane to talk properly",
                    "gives you an unhurried nod like a fellow dock hand",
                )
            else:
                warm_pool = (
                    "makes room beside them without fuss",
                    "lowers their voice into easy neighbourly talk",
                    "shifts aside to give you a spot to lean",
                )
            visible_cues.append(warm_pool[(cue_seed // 3) % len(warm_pool)])
        if follow_up_cue:
            if stats["last_kept_text"]:
                visible_cues.append("clearly remembers you kept your word")
            elif answers:
                visible_cues.append("remembers what you told them earlier")
            elif crossed_day:
                visible_cues.append("picks up easily from your earlier talk")
        elif introduced and meaningful_gap:
            visible_cues.append("acknowledges your recent talk when crossing paths again")
        if can_introduce and not can_introduce.get("already_vouched"):
            visible_cues.append(f"happy to introduce you to {can_introduce['who']}")
        if confides_personal:
            visible_cues.append("speaks openly about things they rarely tell anyone")

    out: dict[str, Any] = {
        "standing": standing,
        "mood": mood,
        "greets_by_name": greets_by_name,
        "seat_saved": seat_saved,
    }
    if visible_cues:
        out["visible_cues"] = visible_cues
    if follow_up_cue:
        out["follow_up_cue"] = follow_up_cue
    if can_introduce:
        out["can_introduce"] = can_introduce
    if confides_personal:
        out["confides_personal"] = confides_personal
    if unreliable_note:
        out["unreliable_note"] = unreliable_note
    if details and standing in ("familiar", "friend", "confidant"):
        out["shared_details_remembered"] = True
    return out


def record_daily_visit_rapport(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    npc: sqlite3.Row,
    player_id: str,
    place_id: str,
    sim_time: str,
) -> None:
    """Build steady rapport across distinct visits/days with diminishing returns and unified daily cap."""
    npc_id = str(npc["id"])
    cur = _current_trust(conn, npc_id, player_id)
    if cur < -5:
        return
    if is_broken_promise_cooldown_active(conn, player_id, npc_id):
        return

    day_str = sim_time[:10]
    hour = parse_sim_time(sim_time).hour
    slot = "am" if hour < 13 else "pm"
    tag = f"visit_rapport:{day_str}:{slot}"
    already = conn.execute(
        """
        SELECT 1 FROM events
        WHERE event_type = ? AND actor_id = ? AND payload_json LIKE ?
        LIMIT 1
        """,
        ("relationship_updated", npc_id, f"%{tag}%"),
    ).fetchone()
    if already is not None:
        return
    prior_same_day = _count_same_day_note_prefix(
        conn, npc_id, player_id, day_str, "visit_rapport:"
    )
    if prior_same_day >= 1:
        delta = _VISIT_PM_DELTA
    else:
        prior_days = _count_prior_kindness_days(
            conn, npc_id, player_id, "visit_rapport:", exclude_day=day_str
        )
        delta = _VISIT_AM_DIMINISHING[min(prior_days, len(_VISIT_AM_DIMINISHING) - 1)]
    _adjust_trust(
        conn,
        event_log,
        sim_time=sim_time,
        npc_id=npc_id,
        player_id=player_id,
        delta=delta,
        note=tag,
        location_id=place_id,
    )


def record_meal_sharing_rapport(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    player_id: str,
    payee_id: str,
    place_id: str,
    sim_time: str,
    reason: str,
) -> None:
    """Sharing a meal/tea warms the counter owner and any present friend mentioned in the payment."""
    if not _MEAL_REASON_RE.search(reason or ""):
        return
    day_str = sim_time[:10]
    tag = f"shared_meal:{day_str}"
    targets: list[str] = []
    payee_row = conn.execute("SELECT id, status FROM people WHERE id = ?", (payee_id,)).fetchone()
    if payee_row is not None and payee_row["status"] == "alive":
        targets.append(str(payee_id))

    low_r = (reason or "").lower()
    for prow in conn.execute("SELECT * FROM people WHERE is_player = 0 AND status = 'alive'").fetchall():
        pid = str(prow["id"])
        if pid in targets:
            continue
        loc, _ = effective_person_location(conn, prow, sim_time)
        if loc != place_id:
            continue
        first = str(prow["name"] or "").split()[0].lower()
        if len(first) >= 3 and re.search(rf"\b{re.escape(first)}\b", low_r):
            targets.append(pid)

    for tid in targets:
        cur = _current_trust(conn, tid, player_id)
        if cur < -10:
            continue
        if is_broken_promise_cooldown_active(conn, player_id, tid):
            continue
        already = conn.execute(
            """
            SELECT 1 FROM events
            WHERE event_type = ? AND actor_id = ? AND payload_json LIKE ?
            LIMIT 1
            """,
            ("relationship_updated", tid, f"%{tag}%"),
        ).fetchone()
        if already is not None:
            continue
        prior_days = _count_prior_kindness_days(
            conn, tid, player_id, "shared_meal:", exclude_day=day_str
        )
        delta = _MEAL_DIMINISHING[min(prior_days, len(_MEAL_DIMINISHING) - 1)]
        _adjust_trust(
            conn,
            event_log,
            sim_time=sim_time,
            npc_id=tid,
            player_id=player_id,
            delta=delta,
            note=tag,
            location_id=place_id,
        )


def auto_keep_return_promise_on_talk(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    player_id: str,
    npc_id: str,
    place_id: str,
    sim_time: str,
) -> list[str]:
    """If the player left and came back to someone they promised to return to, mark that promise kept and warm them."""
    from methuselah import improvise

    kept_ids: list[str] = []
    open_rows = conn.execute(
        """
        SELECT id, summary, created_event_seq FROM promises
        WHERE promiser_id = ? AND promisee_id = ? AND status = 'open'
        ORDER BY created_event_seq ASC
        """,
        (player_id, npc_id),
    ).fetchall()
    for pr in open_rows:
        summ = str(pr["summary"] or "")
        if not _RETURN_PROMISE_RE.search(summ):
            continue
        # Only count as returning if the player actually moved after making the promise
        moved = conn.execute(
            """
            SELECT 1 FROM events
            WHERE event_type = ? AND actor_id = ? AND seq > ?
            LIMIT 1
            """,
            ("person_moved", player_id, int(pr["created_event_seq"])),
        ).fetchone()
        if moved is None:
            continue
        improvise.close_appointment_promise(
            conn,
            event_log,
            sim_time=sim_time,
            prom_id=str(pr["id"]),
            player_id=player_id,
            status="kept",
            note="Returned as promised.",
            actor_id=player_id,
            cancel_reason="promise_kept",
        )
        apply_kept_promise_trust(
            conn,
            event_log,
            promise_id=str(pr["id"]),
            promiser_id=player_id,
            promisee_id=npc_id,
            created_seq=int(pr["created_event_seq"]),
            summary=summ,
            sim_time=sim_time,
            location_id=place_id,
        )
        kept_ids.append(str(pr["id"]))
    return kept_ids


def maybe_vouch_or_introduce_friend(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    npc: sqlite3.Row,
    player_id: str,
    place_id: str,
    sim_time: str,
    standing: str,
    mark_person_met: Any,
) -> dict[str, Any] | None:
    """When a friend/confidant likes another resident, vouch for the player (or introduce them if present)."""
    if standing not in ("friend", "confidant"):
        return None
    from methuselah.visibility import _authored_referred_as_map, met_person_ids

    met_ids = met_person_ids(conn, player_id)
    life = person_life_dict(npc)
    candidates: list[tuple[int, int, str, sqlite3.Row]] = []
    for idx, liked_id in enumerate(life.get("likes") or []):
        lid = str(liked_id)
        lrow = conn.execute("SELECT * FROM people WHERE id = ? AND status = 'alive'", (lid,)).fetchone()
        if lrow is None or lid == player_id:
            continue
        attr_key = f"vouched:{lid}"
        if get_attribute(conn, player_id, attr_key, False):
            continue
        # Prefer someone unmet first so the friend introduces a fresh face
        candidates.append((0 if lid not in met_ids else 1, idx, lid, lrow))
    if not candidates:
        return None
    candidates.sort(key=lambda item: (item[0], item[1]))
    _, _, lid, lrow = candidates[0]
    attr_key = f"vouched:{lid}"
    event_log.append(
        sim_time=sim_time,
        event_type="attribute_set",
        actor_id=str(npc["id"]),
        location_id=place_id,
        visibility="private",
        payload={"subject_id": player_id, "key": attr_key, "value": str(npc["id"])},
    )
    _adjust_trust(
        conn,
        event_log,
        sim_time=sim_time,
        npc_id=lid,
        player_id=player_id,
        delta=8,
        note=f"Vouched for by {npc['name']}",
        location_id=place_id,
    )
    l_loc, _ = effective_person_location(conn, lrow, sim_time)
    if l_loc == place_id:
        mark_person_met(lid)
        return {"introduced_here": True, "who": str(lrow["name"]), "person_id": lid}
    ref_as = _authored_referred_as_map(conn).get(lid) or "a friend of mine"
    where_pid = lrow["job_place_id"] or lrow["home_place_id"]
    wrow = conn.execute("SELECT name FROM places WHERE id = ?", (where_pid,)).fetchone() if where_pid else None
    return {
        "introduced_here": False,
        "who": ref_as,
        "person_id": None,
        "where": str(wrow["name"]) if wrow is not None else None,
    }


_BUSY_ACTIVITY_RE = re.compile(
    r"\b(?:sleep|sleeping|transit|on\s+shift|loading\s+shift|morning\s+shift|afternoon\s+shift|"
    r"working|unloading|running|serving|behind\s+the\s+(?:counter|desk)|desk\s+duty|"
    r"clerk|inspector|registrar|patrol|clinic\s+shift)\b",
    re.IGNORECASE,
)


def maybe_friend_comes_to_find_player(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    player_id: str,
    place_id: str,
    sim_time: str,
) -> dict[str, Any] | None:
    """When a friend/confidant is off-shift and hasn't seen the player for >=14h, they can stop by to find them."""
    player = conn.execute("SELECT * FROM people WHERE id = ?", (player_id,)).fetchone()
    if player is None or player["status"] != "alive" or player["ship_id"] is not None:
        return None
    hour = parse_sim_time(sim_time).hour
    if hour < 7 or hour >= 22:
        return None
    prow = conn.execute("SELECT * FROM places WHERE id = ?", (place_id,)).fetchone()
    if prow is None:
        return None
    ok_open, _ = is_place_open(prow, sim_time)
    if not ok_open:
        return None

    now_dt = parse_sim_time(sim_time)
    day_str = sim_time[:10]

    candidates: list[tuple[int, str, sqlite3.Row]] = []
    for npc in conn.execute("SELECT * FROM people WHERE is_player = 0 AND status = 'alive' ORDER BY id ASC").fetchall():
        if npc["ship_id"] is not None:
            continue
        nid = str(npc["id"])
        if get_attribute(conn, player_id, f"friend_visit:{nid}:{day_str}", False):
            continue
        prof = relationship_profile(conn, player_id, npc, sim_time)
        stats = _interaction_stats(conn, player_id, nid)
        last_t = stats.get("last_talk_time")
        if not last_t:
            continue
        eligible_familiar = (
            prof["standing"] == "familiar"
            and stats["promises_kept"] >= 1
            and _current_trust(conn, nid, player_id) >= 12
            and sim_time[:10] > str(last_t)[:10]
        )
        if prof["standing"] not in ("friend", "confidant") and not eligible_familiar:
            continue
        has_pending_remark = (
            conn.execute(
                """
                SELECT 1 FROM thread_remarks
                WHERE person_id = ? AND spoken_at IS NULL
                  AND (target_player_id IS NULL OR target_player_id = ?)
                LIMIT 1
                """,
                (nid, player_id),
            ).fetchone()
            is not None
        )
        if has_pending_remark:
            continue
        gap_hours = (now_dt - parse_sim_time(last_t)).total_seconds() / 3600.0
        if gap_hours < 14.0:
            continue
        cur_loc, cur_act = effective_person_location(conn, npc, sim_time)
        if cur_loc == place_id:
            continue
        act_clean = re.sub(r"\b(?:off[\s-]shift|after\s+shift)\b", "", cur_act or "", flags=re.IGNORECASE)
        if _BUSY_ACTIVITY_RE.search(act_clean):
            continue
        if npc["override_location_id"] and npc["override_until"] and sim_time < npc["override_until"]:
            continue
        # Never pull a resident away from a place where they have an active, ready personal request/event right now.
        req_states = person_request_states(conn, nid)
        has_active_request_here = False
        for rd in person_requests_defs(npc):
            rid = str(rd.get("id") or "")
            st = req_states.get(rid)
            if st is not None and st.get("status") in TERMINAL_REQUEST_STATUSES:
                continue
            ok_req, _ = check_request_conditions(
                conn,
                npc,
                rd,
                player_id=player_id,
                place_id=cur_loc,
                sim_time=sim_time,
                check_schedule=True,
            )
            if ok_req:
                has_active_request_here = True
                break
        if has_active_request_here:
            continue
        rank = 2 if prof["standing"] == "confidant" else 1
        candidates.append((rank, nid, npc))

    if not candidates:
        return None
    candidates.sort(key=lambda item: (-item[0], item[1]))
    _, nid, chosen = candidates[0]
    until = add_duration(sim_time, minutes=45)
    event_log.append(
        sim_time=sim_time,
        event_type="person_override_set",
        actor_id=nid,
        location_id=place_id,
        visibility="system",
        payload={
            "person_id": nid,
            "location_id": place_id,
            "activity": "Stopped by to check in on a friend",
            "until": until,
        },
    )
    event_log.append(
        sim_time=sim_time,
        event_type="attribute_set",
        actor_id=nid,
        location_id=place_id,
        visibility="private",
        payload={"subject_id": player_id, "key": f"friend_visit:{nid}:{day_str}", "value": True},
    )
    text = f"[[person:{nid}]] spots you at {prow['name']} and walks over to check in."
    event_log.append(
        sim_time=sim_time,
        event_type="notice_observed",
        actor_id=player_id,
        location_id=place_id,
        visibility="public",
        payload={"place_id": place_id, "title": "A friend stops by", "text": text},
    )
    return {"person_id": nid, "name": str(chosen["name"]), "place": str(prow["name"]), "text": text}
