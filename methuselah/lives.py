"""Eighteenth additions: standing resident lives, structured life turns, and causal progression.

Replaces fill-in-the-blank errand templates with real standing facts per resident
(household, work, money, health, home, ties, hopes, fears), 30+ structured turn kinds
with conditions and consequences, causal turn chains, two-resident meeting turns,
and closeness-scoped projection for the storyteller and plain CLI.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from typing import Any

from methuselah.clock import add_duration, parse_sim_time
from methuselah.events import EventLog
from methuselah.gateways import change_trust, pay_or_charge, require_acting_person
from methuselah.knowledge import person_knows
from methuselah.operations import RefusalError
from methuselah.queue import schedule_due_event
from methuselah.refs import person_ref_token
from methuselah.world import effective_person_location, get_meta

PRIORITY_LIFE_TICK = 69
FIRST_LIFE_TICK_DAYS = 2
LIFE_TICK_INTERVAL_DAYS = 21
MAX_LIFE_TICKS = 160

_HOW_ARE_YOU_RE = re.compile(
    r"\b(?:"
    r"how\s+(?:have\s+you\s+been|are\s+you(?:\s+doing|\s+holding\s+up)?|is\s+(?:life|everything|things|work|home|family|your)|are\s+things)|"
    r"what(?:'s|\s+is|\s+has\s+been)\s+(?:new|going\s+on|happening|on\s+your\s+mind|troubling\s+you|keeping\s+you)|"
    r"anything\s+(?:new|happening|going\s+on|changed)|"
    r"been\s+a\s+while|long\s+time|catch\s+up|catching\s+up|"
    r"you\s+(?:look|seem)\s+(?:tired|worn|quiet|happy|relieved|troubled|worried|distracted|preoccupied|different|stiff|better)|"
    r"everything\s+(?:alright|all\s+right|okay|ok)|"
    r"how(?:'s|\s+is)\s+(?:your\s+)?(?:knee|knees|wrist|back|health|mother|mum|mom|son|brother|sister|grandmother|family|lease|bunk|room|shop|bay|ship|counter|work|crew)"
    r")\b",
    re.IGNORECASE,
)


def _det_int(seed: Any, *parts: Any, mod: int = 10_000) -> int:
    raw = f"{seed}:" + ":".join(str(x) for x in parts)
    digest = hashlib.sha256(raw.encode("utf-8")).digest()
    val = int.from_bytes(digest[:8], "big")
    return val % mod if mod > 0 else val


def _elapsed_days(start_iso: str, end_iso: str) -> float:
    return (parse_sim_time(end_iso) - parse_sim_time(start_iso)).total_seconds() / 86400.0


def load_life_turns_catalog(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Load structured life-turn definitions from the campaign's frozen content bundle."""
    raw = get_meta(conn, "content_bundle_json")
    if not raw:
        return []
    try:
        bundle = json.loads(raw)
    except (ValueError, TypeError):
        return []
    entries = bundle.get("life_turns") or []
    turns: list[dict[str, Any]] = []
    if isinstance(entries, list):
        for item in entries:
            if isinstance(item, dict) and isinstance(item.get("turns"), list):
                for td in item["turns"]:
                    if isinstance(td, dict) and td.get("id"):
                        turns.append(td)
            elif isinstance(item, dict) and item.get("id") and item.get("fact_model"):
                turns.append(item)
    return turns


def _catalog_by_id(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    return {str(t["id"]): t for t in load_life_turns_catalog(conn)}


def _default_standing_for_person(prow: sqlite3.Row) -> dict[str, Any]:
    """Derive clean standing facts from a person's `life_json`, with safe fallbacks for small fixtures."""
    try:
        life = json.loads(prow["life_json"] or "{}")
        if not isinstance(life, dict):
            life = {}
    except (ValueError, TypeError):
        life = {}

    standing = life.get("standing")
    if isinstance(standing, dict) and standing.get("work") and standing.get("money"):
        return {
            "household": dict(standing.get("household") or {}),
            "work": dict(standing.get("work") or {}),
            "money": dict(standing.get("money") or {}),
            "health": dict(standing.get("health") or {}),
            "home": dict(standing.get("home") or {}),
            "ties": [dict(t) for t in (standing.get("ties") or []) if isinstance(t, dict)],
            "hopes": [str(h) for h in (standing.get("hopes") or []) if h],
            "fears": [str(f) for f in (standing.get("fears") or []) if f],
            "themes": [str(th) for th in (life.get("themes") or []) if th],
            "anchor_text": str(life.get("anchor") or life.get("pleasure") or ""),
        }

    # Minimal fallback for tiny synthetic unit-test fixtures that omit `life.standing`
    age = int(prow["age"] or 35) if "age" in prow.keys() and prow["age"] is not None else 35
    if age < 26:
        bracket = "young"
    elif age < 45:
        bracket = "prime"
    elif age < 58:
        bracket = "middle"
    else:
        bracket = "elder"
    likes = [str(x) for x in (life.get("likes") or []) if x]
    dislikes = [str(x) for x in (life.get("dislikes") or []) if x]
    ties: list[dict[str, Any]] = []
    for lp in likes:
        ties.append({"person": lp, "kind": "friend", "warmth": 1, "tension": 0, "note": "station friend"})
    for dp in dislikes:
        ties.append({"person": dp, "kind": "rival", "warmth": -1, "tension": 1, "note": "old friction"})
    ambition = str(life.get("ambition") or "keep steady ground on Ceres")
    complaint = str(life.get("complaint") or "being pushed around by people who hold the slate")
    return {
        "household": {"status": "solo", "living_with": "alone on station", "dependents": []},
        "work": {"trade": str(prow["role"] or "station resident"), "workplace": "", "security": "steady", "strain": "moderate", "detail": ""},
        "money": {"posture": "saving", "obligation": "station rent and upkeep", "debt_pressure": 0},
        "health": {"state": "well", "longevity_stance": "uninterested", "age_bracket": bracket, "detail": ""},
        "home": {"place": str(prow["location_id"] or ""), "tenure": "leased_room", "comfort": "modest", "detail": "modest station quarters"},
        "ties": ties,
        "hopes": [ambition],
        "fears": [complaint],
        "themes": ["work", "money", "pride", "home", "quarrel"],
        "anchor_text": str(life.get("pleasure") or ""),
    }


def get_resident_life_state(conn: sqlite3.Connection, person_id: str) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT * FROM resident_life_state WHERE person_id = ?",
        (person_id,),
    ).fetchone()
    if row is None:
        return None
    return {
        "person_id": str(row["person_id"]),
        "household": json.loads(row["household_json"] or "{}"),
        "work": json.loads(row["work_json"] or "{}"),
        "money": json.loads(row["money_json"] or "{}"),
        "health": json.loads(row["health_json"] or "{}"),
        "home": json.loads(row["home_json"] or "{}"),
        "ties": json.loads(row["ties_json"] or "[]"),
        "hopes": json.loads(row["hopes_json"] or "[]"),
        "fears": json.loads(row["fears_json"] or "[]"),
        "themes": json.loads(row["themes_json"] or "[]"),
        "anchor_text": str(row["anchor_text"] or ""),
        "quiet_until": row["quiet_until"],
        "updated_at": str(row["updated_at"]),
    }


def _build_life_state_patch_payload(
    conn: sqlite3.Connection,
    *,
    person_id: str,
    patch: dict[str, Any],
    other_person_id: str | None = None,
) -> dict[str, Any] | None:
    """Compute a `life_state_updated` payload dict without emitting an event yet."""
    st = get_resident_life_state(conn, person_id)
    if st is None:
        return None
    payload: dict[str, Any] = {"person_id": person_id}
    changed = False

    household = dict(st["household"])
    work = dict(st["work"])
    money = dict(st["money"])
    health = dict(st["health"])
    home = dict(st["home"])
    ties = [dict(t) for t in st["ties"]]

    if "household_status" in patch and patch["household_status"]:
        household["status"] = str(patch["household_status"])
        payload["household"] = household
        changed = True
    if "work_security" in patch and patch["work_security"]:
        work["security"] = str(patch["work_security"])
        payload["work"] = work
        changed = True
    if "work_strain" in patch and patch["work_strain"]:
        work["strain"] = str(patch["work_strain"])
        payload["work"] = work
        changed = True
    if "money_posture" in patch and patch["money_posture"]:
        money["posture"] = str(patch["money_posture"])
        payload["money"] = money
        changed = True
    if "debt_pressure_delta" in patch and int(patch["debt_pressure_delta"] or 0) != 0:
        cur_dp = int(money.get("debt_pressure", 0) or 0)
        new_dp = max(0, min(3, cur_dp + int(patch["debt_pressure_delta"])))
        if new_dp != cur_dp:
            money["debt_pressure"] = new_dp
            if new_dp == 0 and money.get("posture") == "indebted":
                money["posture"] = "saving"
            elif new_dp >= 2 and money.get("posture") in ("saving", "comfortable"):
                money["posture"] = "tight"
            payload["money"] = money
            changed = True
    if "health_state" in patch and patch["health_state"]:
        health["state"] = str(patch["health_state"])
        payload["health"] = health
        changed = True
    if "longevity_stance" in patch and patch["longevity_stance"]:
        health["longevity_stance"] = str(patch["longevity_stance"])
        payload["health"] = health
        changed = True
    if "home_comfort" in patch and patch["home_comfort"]:
        home["comfort"] = str(patch["home_comfort"])
        payload["home"] = home
        changed = True
    if "home_tenure" in patch and patch["home_tenure"]:
        home["tenure"] = str(patch["home_tenure"])
        payload["home"] = home
        changed = True
    if "quiet_until" in patch:
        payload["quiet_until"] = patch["quiet_until"]
        changed = True

    w_delta = int(patch.get("tie_warmth_delta", 0) or 0)
    t_delta = int(patch.get("tie_tension_delta", 0) or 0)
    if other_person_id and (w_delta != 0 or t_delta != 0):
        found_tie = False
        for t in ties:
            if str(t.get("person") or "") == other_person_id:
                t["warmth"] = max(-2, min(3, int(t.get("warmth", 0) or 0) + w_delta))
                t["tension"] = max(0, min(3, int(t.get("tension", 0) or 0) + t_delta))
                found_tie = True
                break
        if not found_tie:
            ties.append(
                {
                    "person": other_person_id,
                    "kind": "friend" if w_delta >= 0 else "rival",
                    "warmth": max(-2, min(3, w_delta)),
                    "tension": max(0, min(3, t_delta)),
                    "note": "shaped by recent events on Ceres",
                }
            )
        payload["ties"] = ties
        changed = True

    return payload if changed else None


def _emit_life_state_patch(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    sim_time: str,
    patch: dict[str, Any],
    other_person_id: str | None = None,
) -> None:
    """Apply structured mutations to a resident's standing life state via a single event."""
    payload = _build_life_state_patch_payload(
        conn, person_id=person_id, patch=patch, other_person_id=other_person_id
    )
    if payload is not None:
        event_log.append(
            sim_time=sim_time,
            event_type="life_state_updated",
            actor_id="system",
            location_id=None,
            visibility="system",
            payload=payload,
        )


def initialize_resident_lives(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    start_time: str,
) -> int:
    """Seed standing life state for every non-player resident in one batched event and schedule the slow life tick."""
    batch_states: list[dict[str, Any]] = []
    for prow in conn.execute("SELECT * FROM people WHERE is_player = 0 ORDER BY id ASC").fetchall():
        pid = str(prow["id"])
        existing = conn.execute("SELECT 1 FROM resident_life_state WHERE person_id = ?", (pid,)).fetchone()
        if existing is not None:
            continue
        st = _default_standing_for_person(prow)
        batch_states.append(
            {
                "person_id": pid,
                "household": st["household"],
                "work": st["work"],
                "money": st["money"],
                "health": st["health"],
                "home": st["home"],
                "ties": st["ties"],
                "hopes": st["hopes"],
                "fears": st["fears"],
                "themes": st["themes"],
                "anchor_text": st["anchor_text"],
                "quiet_until": None,
            }
        )
    if batch_states:
        event_log.append(
            sim_time=start_time,
            event_type="life_state_seeded",
            actor_id="system",
            location_id=None,
            visibility="system",
            payload={"states": batch_states},
        )
    seeded = len(batch_states)

    if load_life_turns_catalog(conn):
        schedule_due_event(
            event_log,
            sim_time=start_time,
            due_id="life_tick:1",
            due_time=add_duration(start_time, hours=FIRST_LIFE_TICK_DAYS * 24),
            priority=PRIORITY_LIFE_TICK,
            kind="life_tick",
            payload={"tick_index": 1},
        )
    return seeded


def _living_people_map(conn: sqlite3.Connection) -> dict[str, sqlite3.Row]:
    rows = conn.execute("SELECT * FROM people WHERE status = 'alive' AND is_player = 0 ORDER BY id ASC").fetchall()
    return {str(r["id"]): r for r in rows}


def _person_on_ceres(conn: sqlite3.Connection, prow: sqlite3.Row) -> bool:
    if str(prow["status"] or "") != "alive" or int(prow["is_player"] or 0) != 0:
        return False
    ship_id = prow["ship_id"] if "ship_id" in prow.keys() else None
    if ship_id:
        srow = conn.execute("SELECT status FROM ships WHERE id = ?", (str(ship_id),)).fetchone()
        if srow is not None and str(srow["status"]) in ("departed", "in_transit", "underway", "lost"):
            return False
    return True


def _next_turn_id(conn: sqlite3.Connection) -> str:
    cnt = int(conn.execute("SELECT COUNT(*) FROM resident_life_turns").fetchone()[0])
    idx = cnt + 1
    while conn.execute("SELECT 1 FROM resident_life_turns WHERE turn_id = ?", (f"turn-{idx:04d}",)).fetchone() is not None:
        idx += 1
    return f"turn-{idx:04d}"


def _indef(phrase: str) -> str:
    s = str(phrase or "").strip()
    if not s:
        return "a resident"
    art = "an" if s[0].lower() in "aeiou" else "a"
    return f"{art} {s}"


def _has_elder_dependent(deps: list[str]) -> bool:
    pat = re.compile(r"\b(?:mother|father|parent|parents|grandmother|grandfather|uncle|aunt|elder|elderly|retired)\b", re.IGNORECASE)
    return any(pat.search(str(d)) for d in deps)


def _pick_partner_for_turn(
    conn: sqlite3.Connection,
    *,
    person_id: str,
    state: dict[str, Any],
    tdef: dict[str, Any],
    living_map: dict[str, sqlite3.Row],
    seed: Any,
    tick_index: int,
    preferred_other_id: str | None = None,
) -> tuple[str | None, dict[str, Any] | None]:
    rule = tdef.get("partner_rule")
    if not isinstance(rule, dict):
        return None, None
    want_kinds = {str(k) for k in (rule.get("tie_kinds") or []) if k}
    min_w = rule.get("min_warmth")
    max_w = rule.get("max_warmth")
    min_t = rule.get("min_tension")
    max_t = rule.get("max_tension")
    younger_by = rule.get("partner_younger_by")
    max_age_gap = rule.get("max_age_gap")
    not_partnered = bool(rule.get("partner_not_partnered"))

    self_row = living_map.get(person_id)
    self_age = int(self_row["age"]) if (self_row is not None and self_row["age"] is not None) else 35

    candidates: list[tuple[int, str, dict[str, Any]]] = []
    for tie in state.get("ties") or []:
        other_id = str(tie.get("person") or "")
        if not other_id or other_id == person_id or other_id not in living_map:
            continue
        tk = str(tie.get("kind") or "")
        if want_kinds and tk not in want_kinds:
            continue
        w = int(tie.get("warmth", 0) or 0)
        ten = int(tie.get("tension", 0) or 0)
        if min_w is not None and w < int(min_w):
            continue
        if max_w is not None and w > int(max_w):
            continue
        if min_t is not None and ten < int(min_t):
            continue
        if max_t is not None and ten > int(max_t):
            continue
        other_row = living_map[other_id]
        other_age = int(other_row["age"]) if other_row["age"] is not None else 35
        if younger_by is not None and other_age > self_age - int(younger_by):
            continue
        if max_age_gap is not None and abs(other_age - self_age) > int(max_age_gap):
            continue
        if not_partnered:
            ost = get_resident_life_state(conn, other_id)
            if ost is not None and str((ost.get("household") or {}).get("status") or "") == "partnered":
                continue
        prio = 0 if (preferred_other_id and other_id == preferred_other_id) else 1
        candidates.append((prio, other_id, tie))

    if not candidates:
        return None, None
    candidates.sort(key=lambda x: (x[0], _det_int(seed, "partner", tick_index, person_id, tdef["id"], x[1])))
    _, chosen_id, chosen_tie = candidates[0]
    return chosen_id, chosen_tie


def _turn_matches_state(
    conn: sqlite3.Connection,
    *,
    person_id: str,
    state: dict[str, Any],
    tdef: dict[str, Any],
    living_map: dict[str, sqlite3.Row],
    seed: Any,
    tick_index: int,
    preferred_other_id: str | None = None,
) -> tuple[bool, str | None, dict[str, Any] | None]:
    themes = set(state.get("themes") or [])
    req_themes = set(tdef.get("themes_any") or [])
    if req_themes and not (themes & req_themes):
        return False, None, None

    cond = tdef.get("conditions") or {}
    if isinstance(cond, dict):
        if cond.get("event_only") is True:
            return False, None, None
        money = state.get("money") or {}
        work = state.get("work") or {}
        health = state.get("health") or {}
        household = state.get("household") or {}

        if cond.get("money_postures") and str(money.get("posture") or "") not in set(cond["money_postures"]):
            return False, None, None
        if cond.get("debt_pressure_min") is not None and int(money.get("debt_pressure", 0) or 0) < int(cond["debt_pressure_min"]):
            return False, None, None
        if cond.get("work_securities") and str(work.get("security") or "") not in set(cond["work_securities"]):
            return False, None, None
        if cond.get("health_states") and str(health.get("state") or "") not in set(cond["health_states"]):
            return False, None, None
        if cond.get("longevity_stances") and str(health.get("longevity_stance") or "") not in set(cond["longevity_stances"]):
            return False, None, None
        if cond.get("age_brackets") and str(health.get("age_bracket") or "") not in set(cond["age_brackets"]):
            return False, None, None
        if cond.get("household_statuses") and str(household.get("status") or "") not in set(cond["household_statuses"]):
            return False, None, None
        if cond.get("has_dependent") is True and not (household.get("dependents") or []):
            return False, None, None
        if cond.get("has_elder_dependent") is True and not _has_elder_dependent(household.get("dependents") or []):
            return False, None, None
        if cond.get("min_age") is not None:
            srow = living_map.get(person_id)
            sage = int(srow["age"]) if (srow is not None and srow["age"] is not None) else 35
            if sage < int(cond["min_age"]):
                return False, None, None
        if cond.get("home_comforts_or_retiring"):
            home_comfort = str((state.get("home") or {}).get("comfort") or "")
            if (
                home_comfort not in set(cond["home_comforts_or_retiring"])
                and str(work.get("security") or "") != "retiring"
                and str(household.get("status") or "") != "partnered"
            ):
                return False, None, None

    if isinstance(tdef.get("partner_rule"), dict):
        other_id, other_tie = _pick_partner_for_turn(
            conn,
            person_id=person_id,
            state=state,
            tdef=tdef,
            living_map=living_map,
            seed=seed,
            tick_index=tick_index,
            preferred_other_id=preferred_other_id,
        )
        if not other_id and not tdef["partner_rule"].get("optional"):
            return False, None, None
        return True, other_id, other_tie

    return True, None, None


def _build_turn_facts(
    conn: sqlite3.Connection,
    *,
    turn_id: str,
    person_id: str,
    state: dict[str, Any],
    tdef: dict[str, Any],
    other_id: str | None,
    other_tie: dict[str, Any] | None,
    caused_by: dict[str, Any],
    sim_time: str,
) -> dict[str, Any]:
    """Assemble resident-specific structured facts and feelings from real standing facts (no fill-in-the-blank prose)."""
    fm = tdef.get("fact_model") or {}
    work = state.get("work") or {}
    money = state.get("money") or {}
    health = state.get("health") or {}
    home = state.get("home") or {}
    household = state.get("household") or {}
    hopes = state.get("hopes") or []
    fears = state.get("fears") or []
    deps = household.get("dependents") or []

    trade = str(work.get("trade") or "station work")
    obligation = str(money.get("obligation") or "station upkeep")
    home_detail = str(home.get("detail") or home.get("place") or "station quarters")
    health_detail = str(health.get("detail") or health.get("state") or "ordinary wear")
    primary_hope = str(hopes[0]) if hopes else "keep steady ground on Ceres"
    primary_fear = str(fears[0]) if fears else "losing hard-won footing"
    primary_dep = str(deps[0]) if deps else ""
    anchor = str(state.get("anchor_text") or "")

    other_tok = person_ref_token(other_id) if other_id else None
    other_note = str(other_tie.get("note") or "") if isinstance(other_tie, dict) else ""
    other_kind = str(other_tie.get("kind") or "") if isinstance(other_tie, dict) else ""

    change_type = str(fm.get("change_type") or tdef["id"])
    kind = str(tdef["id"])

    # Build grounded, resident-specific factual descriptors from standing facts
    if kind == "unexpected_bill_squeeze":
        what_changed = f"an unexpected expense collided with {obligation}"
        why_now = caused_by.get("summary") or f"money posture is {money.get('posture', 'tight')} while carrying {obligation}"
    elif kind == "debt_creditor_presses":
        what_changed = f"{other_tok} pressed over overdue terms tied to {obligation}" if other_tok else f"payment pressure tightened around {obligation}"
        why_now = caused_by.get("summary") or f"debt pressure reached {money.get('debt_pressure', 1)}/3 on {obligation}"
    elif kind == "windfall_or_debt_cleared":
        what_changed = f"pressure eased on {obligation} after a good stretch in {trade}"
        why_now = caused_by.get("summary") or f"months of scraping toward {obligation} finally paid down"
    elif kind == "kin_asks_for_money":
        what_changed = f"needed to send scrip for {primary_dep or obligation}"
        why_now = caused_by.get("summary") or f"costs came due for {primary_dep or 'family'} ahead of schedule"
    elif kind == "bad_bargain_regret":
        what_changed = f"regrets taking a lopsided short-term arrangement over {obligation}"
        why_now = caused_by.get("summary") or f"haste to cover {obligation} left harsher terms than expected"
    elif kind == "work_contract_lost":
        what_changed = "lost a steady regular contract or shift slot this month"
        why_now = caused_by.get("summary") or f"margin thinned in {trade} ({work.get('detail') or 'station turnover'})"
    elif kind == "work_break_offered":
        what_changed = (
            f"{other_tok} opened a real door toward {primary_hope}"
            if other_tok
            else f"a real work opening appeared toward {primary_hope}"
        )
        why_now = caused_by.get("summary") or f"their standing in {trade} put them in line when an opening cleared"
    elif kind == "public_slight_at_work":
        what_changed = (
            f"stung by a public slight from {other_tok} at work"
            if other_tok
            else "stung by being talked down to in front of others at work"
        )
        why_now = caused_by.get("summary") or (f"friction with {other_tok} ({other_note})" if other_tok and other_note else "accumulated workplace friction")
    elif kind == "quiet_craft_triumph":
        what_changed = "pulled off a difficult piece of work cleanly on their own terms"
        why_now = caused_by.get("summary") or f"steady judgement in {trade} paid off on their own terms"
    elif kind == "apprentice_or_successor_question":
        what_changed = (
            f"weighing whether {other_tok} could carry on part of their {trade}"
            if other_tok
            else f"thinking seriously about who could take over their {trade}"
        )
        why_now = caused_by.get("summary") or f"{health_detail} made the question of who comes next harder to postpone"
    elif kind == "quiet_attachment_forms":
        what_changed = f"quietly growing closer to {other_tok} off-shift ({other_note})" if other_tok else "finding unexpected closeness off-shift"
        why_now = caused_by.get("summary") or f"shared off-shift hours with {other_tok} stopped feeling casual"
    elif kind == "unspoken_rift_between_friends":
        what_changed = f"a stiff silence settled between them and {other_tok}" if other_tok else "a cooling silence settled with a close friend"
        why_now = caused_by.get("summary") or f"unspoken strain with {other_tok} ({other_note})"
    elif kind == "reconciliation_over_tea":
        what_changed = f"sat down plainly with {other_tok} to clear old tension" if other_tok else "sat down to mend an old breach"
        why_now = caused_by.get("summary") or f"got tired of passing {other_tok} coldly in the corridor"
    elif kind == "moving_quarters":
        what_changed = f"weighing a move out of {home_detail}"
        why_now = caused_by.get("summary") or f"current quarters ({home_detail}) no longer fit where life is heading"
    elif kind == "parent_child_clash":
        what_changed = f"clashed sharply with {other_tok} ({other_note})" if other_tok else "had a sharp family argument over risk and independence"
        why_now = caused_by.get("summary") or f"old tension with {other_tok} spilled over into plain words"
    elif kind == "elder_kin_health_scare":
        what_changed = f"dealing with a health scare involving {primary_dep or 'older family'}"
        why_now = caused_by.get("summary") or f"low-g wear caught up with {primary_dep or 'an older relative'}"
    elif kind == "family_pride_or_reunion":
        what_changed = f"received proud news from {primary_dep or 'family'}"
        why_now = caused_by.get("summary") or f"months of backing {primary_dep or 'family'} bore real fruit"
    elif kind == "body_shows_wear":
        what_changed = "physical wear flared up lately and is making regular shifts harder"
        why_now = caused_by.get("summary") or f"heavy shifts caught up with {health_detail}"
    elif kind == "longevity_drum_decision":
        stance = str(health.get("longevity_stance") or "considering_drum")
        what_changed = f"weighing the Spinning Ward longevity drum directly (presently {stance.replace('_', ' ')})"
        why_now = caused_by.get("summary") or f"aging on Ceres ({health_detail}) turned the clinic drum from theory into a personal choice"
    elif kind == "refuses_to_slow_down":
        what_changed = (
            f"pushing past physical wear despite quiet concern from {other_tok}"
            if other_tok
            else "pushing past physical wear rather than stepping back"
        )
        why_now = caused_by.get("summary") or f"fear of {primary_fear} makes slowing down feel like surrender"
    elif kind == "slow_recovery_routine":
        what_changed = "accepting a steadier daily routine to recover their strength"
        why_now = caused_by.get("summary") or f"realized pushing through {health_detail} was costing more than it saved"
    elif kind == "copy_date_snub":
        what_changed = (
            f"faced a polite brush-off from {other_tok} the moment her fresh copy identity date came up"
            if other_tok
            else "faced a cold brush-off after someone read the waking date on her identity card"
        )
        why_now = caused_by.get("summary") or f"trying to build ordinary work as {_indef(trade)} under a fresh clinic date"
    elif kind == "copy_meets_old_ghost":
        what_changed = f"word or an object tied to {primary_dep or 'her pre-copy past'} resurfaced"
        why_now = caused_by.get("summary") or "months after waking, the original's unfinished life knocked again"
    elif kind == "someone_close_is_copied":
        what_changed = "heard an old acquaintance died and woke in a fresh clinic body"
        why_now = caused_by.get("summary") or "news of a friend's copy unsettled their own stance on aging and continuity"
    elif kind == "called_out_to_belt":
        what_changed = (
            f"weighing an outer-belt haul that would mean months away from {other_tok}"
            if other_tok
            else f"weighing an outer-belt haul toward {primary_hope}"
        )
        why_now = caused_by.get("summary") or f"restlessness in {home_detail} and {obligation} keep pulling them toward the berths"
    elif kind == "left_behind_after_departure":
        what_changed = f"adjusting to a quieter deck while {other_tok} is away on a long run" if other_tok else "watching the arrival board after someone close left station"
        why_now = caused_by.get("summary") or f"weeks of silence since {other_tok or 'someone close'} shipped out"
    elif kind == "returned_changed_from_run":
        what_changed = f"returned from a long haul feeling out of step with {home_detail}"
        why_now = caused_by.get("summary") or "coming back off-hull made Ceres routines and old plans look different"
    elif kind == "letter_from_earth":
        what_changed = f"received a delayed Earth packet touching {primary_dep or 'people left down-well'}"
        why_now = caused_by.get("summary") or "carrier mail closed a months-long silence from Earth"
    elif kind == "earth_memory_resurfaces":
        what_changed = f"confronting the distance between Earth and life on Ceres ({home_detail})"
        why_now = caused_by.get("summary") or f"realizing their low-g body and {home_detail} have quietly replaced Earth"
    elif kind == "private_worry_concealed":
        what_changed = (
            f"keeping a personal worry about {obligation} quiet from {other_tok}"
            if other_tok
            else f"keeping a personal worry about {obligation} strictly to themselves"
        )
        why_now = caused_by.get("summary") or f"pride and fear of {primary_fear} make asking for help harder than hiding it"
    elif kind == "confides_old_regret":
        what_changed = f"carrying an old personal regret touching {primary_fear} and ready to speak plainly"
        why_now = caused_by.get("summary") or "tired of holding an old weight silently alone"
    elif kind == "overheard_misunderstanding":
        what_changed = f"heard twisted corridor gossip involving {other_tok}" if other_tok else "stung by a twisted corridor rumour"
        why_now = caused_by.get("summary") or f"second-hand talk touched a sensitive spot with {other_tok or 'a friend'}"
    elif kind == "quiet_faith_or_vigil":
        what_changed = "keeping a quiet personal remembrance week—Air Strike kin, old crews, and people who didn't come back"
        why_now = caused_by.get("summary") or "an anniversary rolled round and slowed their week down"
    elif kind == "crisis_of_principle":
        what_changed = (
            f"pushed by {other_tok} to bend an ordinary rule in their {trade}"
            if other_tok
            else f"pushed to cut a corner in their {trade}"
        )
        why_now = caused_by.get("summary") or f"standing firm risks {primary_fear}"
    elif kind == "mentoring_young_hand":
        what_changed = (
            f"taking time off-shift to pass real {trade} judgement to {other_tok}"
            if other_tok
            else f"spending off-shift hours mentoring a younger hand in {trade}"
        )
        why_now = caused_by.get("summary") or f"wanted to pass on hard-won {trade} sense before a mistake teaches harder"
    elif kind == "public_stand_or_petition":
        what_changed = f"put their name on a local corridor petition touching {primary_hope}"
        why_now = caused_by.get("summary") or f"got tired of waiting quietly for station offices to notice {work.get('detail') or primary_hope}"
    else:
        what_changed = f"a turn in their {trade} life touching {primary_hope}"
        why_now = caused_by.get("summary") or f"standing pressure around {obligation}"

    who_else: list[str] = []
    if other_tok:
        who_else.append(other_tok)
    if primary_dep and tdef["domain"] in ("parent", "child", "earth", "money", "copy", "health"):
        who_else.append(primary_dep)

    stranger_visible = bool(tdef.get("stranger_visible", False))
    stranger_block = (
        {
            "visible_sign": str(fm.get("stranger_cue") or ""),
            "says_stance": "keeps personal matters to themselves; answers briefly and keeps moving",
        }
        if stranger_visible and fm.get("stranger_cue")
        else None
    )

    acquaintance_block = {
        "visible_sign": str(fm.get("stranger_cue") or f"seems {fm.get('feeling', 'preoccupied')}"),
        "says_stance": str(fm.get("acquaintance_stance") or ""),
        "what_they_share": what_changed,
    }
    friend_block = {
        "says_stance": str(fm.get("friend_stance") or ""),
        "what_changed": what_changed,
        "why_now": why_now,
        "what_they_want": primary_hope,
        "what_stands_in_the_way": primary_fear,
        "if_nobody_helps": str(fm.get("if_unhelped_aspect") or "they carry it alone and adjust on their own"),
    }

    plain_cli = {
        "stranger": (
            f"They look {fm.get('feeling', 'preoccupied')}—{fm.get('stranger_cue')}."
            if stranger_block
            else ""
        ),
        "acquaintance": f"They seem {fm.get('feeling', 'thoughtful')} and mention {what_changed}.",
        "friend": f"They speak plainly about {what_changed}, hoping to {primary_hope}.",
    }

    ask_mode = str(tdef.get("ask_player_mode") or "none")
    choices = list(tdef.get("player_choices") or []) if ask_mode == "choice" else []

    return {
        "turn_id": turn_id,
        "kind": kind,
        "domain": str(tdef["domain"]),
        "change_type": change_type,
        "who": person_ref_token(person_id),
        "who_trade": trade,
        "other": other_tok,
        "other_relation": other_kind or None,
        "started_at": sim_time,
        "caused_by": caused_by,
        "what_changed": what_changed,
        "why_now": why_now,
        "what_they_want": primary_hope,
        "what_stands_in_the_way": primary_fear,
        "who_else_touched": who_else,
        "feeling": str(fm.get("feeling") or "thoughtful"),
        "stranger_visible": stranger_visible,
        "disclosure": {
            "stranger": stranger_block,
            "acquaintance": acquaintance_block,
            "friend": friend_block,
        },
        "if_nobody_helps": str(fm.get("if_unhelped_aspect") or ""),
        "ask_player_mode": ask_mode,
        "choices": choices,
        "plain_cli": plain_cli,
    }


def _build_resolution_item(
    conn: sqlite3.Connection,
    *,
    turn_row: sqlite3.Row,
    catalog: dict[str, dict[str, Any]],
    due_time: str,
    seed: Any,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Compute one autonomous turn resolution payload plus optional public notice payload."""
    tid = str(turn_row["turn_id"])
    pid = str(turn_row["person_id"])
    other_id = str(turn_row["other_person_id"]) if turn_row["other_person_id"] else None
    kind = str(turn_row["kind"])
    tdef = catalog.get(kind) or {}
    cons = tdef.get("consequences") if isinstance(tdef.get("consequences"), dict) else {}
    facts = json.loads(turn_row["facts_json"] or "{}")

    prow = conn.execute("SELECT status FROM people WHERE id = ?", (pid,)).fetchone()
    if prow is None or str(prow["status"]) != "alive":
        return (
            {
                "turn_id": tid,
                "status": "ended_by_death",
                "resolution_kind": "ended_by_death",
                "resolution_summary": "Ended when the resident was no longer on Ceres.",
            },
            None,
        )

    res_summary = str(facts.get("if_nobody_helps") or "settled on its own")
    is_breather = not (cons.get("next_candidates") or [])
    quiet_days = (36 if is_breather else 18) + _det_int(seed, "quiet", tid, pid, mod=25)
    patch = dict(cons)
    patch["quiet_until"] = add_duration(due_time, hours=quiet_days * 24)
    state_updates: list[dict[str, Any]] = []
    primary_su = _build_life_state_patch_payload(conn, person_id=pid, patch=patch, other_person_id=other_id)
    if primary_su is not None:
        state_updates.append(primary_su)

    other_patch = cons.get("other_state_patch")
    if other_id and isinstance(other_patch, dict):
        orow = conn.execute("SELECT status FROM people WHERE id = ?", (other_id,)).fetchone()
        if orow is not None and str(orow["status"]) == "alive":
            other_su = _build_life_state_patch_payload(conn, person_id=other_id, patch=other_patch, other_person_id=pid)
            if other_su is not None:
                state_updates.append(other_su)

    res_item: dict[str, Any] = {
        "turn_id": tid,
        "status": "resolved",
        "resolution_kind": "unfolded",
        "resolution_summary": res_summary,
    }
    if state_updates:
        res_item["state_updates"] = state_updates

    notice_item: dict[str, Any] | None = None
    if cons.get("post_notice"):
        st = get_resident_life_state(conn, pid)
        place_id = str(((st or {}).get("work") or {}).get("workplace") or ((st or {}).get("home") or {}).get("place") or "")
        if place_id and conn.execute("SELECT 1 FROM places WHERE id = ?", (place_id,)).fetchone() is not None:
            hope_txt = str(((st or {}).get("hopes") or ["local corridor upkeep"])[0])
            notice_item = {
                "place_id": place_id,
                "notice_key": f"life-civic:{pid}",
                "text": f"Community notice posted by {person_ref_token(pid)}: asking the deck committee to address {hope_txt}.",
            }
    return res_item, notice_item


def _find_causal_lead_for_resident(
    conn: sqlite3.Connection,
    *,
    person_id: str,
    state: dict[str, Any],
    catalog: dict[str, dict[str, Any]],
    due_time: str,
) -> tuple[set[str], dict[str, Any] | None, str | None]:
    """Return (preferred_next_kinds, caused_by_dict, preferred_other_id) from recent resolved turns on self or ties."""
    # 1. Most recent resolved turn of THIS resident within 110 days
    own_row = conn.execute(
        """
        SELECT * FROM resident_life_turns
        WHERE person_id = ? AND status = 'resolved'
        ORDER BY updated_event_seq DESC LIMIT 1
        """,
        (person_id,),
    ).fetchone()
    if own_row is not None and own_row["resolved_at"]:
        if _elapsed_days(str(own_row["resolved_at"]), due_time) <= 110.0:
            prev_kind = str(own_row["kind"])
            prev_def = catalog.get(prev_kind) or {}
            next_cands = set((prev_def.get("consequences") or {}).get("next_candidates") or [])
            prev_facts = json.loads(own_row["facts_json"] or "{}")
            prev_what = str(prev_facts.get("what_changed") or prev_kind.replace("_", " "))
            return (
                next_cands,
                {
                    "kind": "prior_turn",
                    "turn_id": str(own_row["turn_id"]),
                    "prev_kind": prev_kind,
                    "summary": f"followed from earlier turn: {prev_what} ({own_row['resolution_summary']})",
                },
                str(own_row["other_person_id"]) if own_row["other_person_id"] else None,
            )

    # 2. Check if another resident's recent turn directly touched THIS resident (`other_person_id == person_id`)!
    met_row = conn.execute(
        """
        SELECT * FROM resident_life_turns
        WHERE other_person_id = ? AND status IN ('active', 'resolved')
        ORDER BY updated_event_seq DESC LIMIT 1
        """,
        (person_id,),
    ).fetchone()
    if met_row is not None:
        ref_time = str(met_row["resolved_at"] or met_row["started_at"])
        if _elapsed_days(ref_time, due_time) <= 80.0:
            other_pid = str(met_row["person_id"])
            prev_kind = str(met_row["kind"])
            prev_def = catalog.get(prev_kind) or {}
            next_cands = set((prev_def.get("consequences") or {}).get("next_candidates") or [])
            prev_facts = json.loads(met_row["facts_json"] or "{}")
            prev_what = str(prev_facts.get("what_changed") or prev_kind.replace("_", " "))
            return (
                next_cands,
                {
                    "kind": "other_resident_turn",
                    "turn_id": str(met_row["turn_id"]),
                    "other_person_id": other_pid,
                    "prev_kind": prev_kind,
                    "summary": f"sparked by {person_ref_token(other_pid)}'s recent turn: {prev_what}",
                },
                other_pid,
            )

    return set(), None, None


def _build_start_turn_item(
    conn: sqlite3.Connection,
    *,
    turn_id: str,
    person_id: str,
    tdef: dict[str, Any],
    sim_time: str,
    other_id: str | None = None,
    other_tie: dict[str, Any] | None = None,
    caused_by: dict[str, Any] | None = None,
    sealed_secret_fact_id: str | None = None,
) -> dict[str, Any] | None:
    state = get_resident_life_state(conn, person_id)
    if state is None:
        return None
    seed = get_meta(conn, "seed", "1")
    dur_pair = tdef.get("duration_days") or [24, 42]
    d_min = max(14, int(dur_pair[0]))
    d_max = max(d_min, int(dur_pair[1]))
    dur_days = d_min + _det_int(seed, "dur", turn_id, person_id, tdef["id"], mod=(d_max - d_min + 1))
    resolve_due_at = add_duration(sim_time, hours=dur_days * 24)

    cb = caused_by or {
        "kind": "standing_pressure",
        "turn_id": None,
        "summary": f"grew out of standing life in {state['work'].get('trade') or 'Ceres'}",
    }
    facts = _build_turn_facts(
        conn,
        turn_id=turn_id,
        person_id=person_id,
        state=state,
        tdef=tdef,
        other_id=other_id,
        other_tie=other_tie,
        caused_by=cb,
        sim_time=sim_time,
    )
    return {
        "turn_id": turn_id,
        "person_id": person_id,
        "other_person_id": other_id,
        "kind": str(tdef["id"]),
        "domain": str(tdef["domain"]),
        "caused_by_turn_id": cb.get("turn_id"),
        "caused_by_reason": str(cb.get("summary") or ""),
        "resolve_due_at": resolve_due_at,
        "facts": facts,
        "sealed_secret_fact_id": sealed_secret_fact_id,
    }


def start_life_turn(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    tdef: dict[str, Any],
    sim_time: str,
    other_id: str | None = None,
    other_tie: dict[str, Any] | None = None,
    caused_by: dict[str, Any] | None = None,
    sealed_secret_fact_id: str | None = None,
) -> str | None:
    """Start one structured life turn for `person_id` via `life_turn_started`."""
    active = conn.execute(
        "SELECT 1 FROM resident_life_turns WHERE person_id = ? AND status = 'active' LIMIT 1",
        (person_id,),
    ).fetchone()
    if active is not None:
        return None
    tid = _next_turn_id(conn)
    item = _build_start_turn_item(
        conn,
        turn_id=tid,
        person_id=person_id,
        tdef=tdef,
        sim_time=sim_time,
        other_id=other_id,
        other_tie=other_tie,
        caused_by=caused_by,
        sealed_secret_fact_id=sealed_secret_fact_id,
    )
    if item is None:
        return None
    event_log.append(
        sim_time=sim_time,
        event_type="life_turn_started",
        actor_id="system",
        location_id=None,
        visibility="system",
        payload=item,
    )
    return tid


def fire_life_tick(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    tick_index: int,
    due_time: str,
) -> dict[str, int]:
    """Advance station life slowly every 21 days: resolve due turns and open new causal turns (~1/3 active)."""
    catalog_list = load_life_turns_catalog(conn)
    if not catalog_list:
        return {"resolved": 0, "started": 0}
    catalog = {str(t["id"]): t for t in catalog_list}
    seed = get_meta(conn, "seed", "1")

    if tick_index < MAX_LIFE_TICKS:
        schedule_due_event(
            event_log,
            sim_time=due_time,
            due_id=f"life_tick:{tick_index + 1}",
            due_time=add_duration(due_time, hours=LIFE_TICK_INTERVAL_DAYS * 24),
            priority=PRIORITY_LIFE_TICK,
            kind="life_tick",
            payload={"tick_index": tick_index + 1},
        )

    # 1. Resolve all active turns whose resolve_due_at has arrived in ONE batched event
    due_rows = conn.execute(
        """
        SELECT * FROM resident_life_turns
        WHERE status = 'active' AND resolve_due_at IS NOT NULL AND resolve_due_at <= ?
        ORDER BY created_event_seq ASC
        """,
        (due_time,),
    ).fetchall()
    resolutions_batch: list[dict[str, Any]] = []
    notices_batch: list[dict[str, Any]] = []
    for tr in due_rows:
        ritem, nitem = _build_resolution_item(
            conn, turn_row=tr, catalog=catalog, due_time=due_time, seed=seed
        )
        resolutions_batch.append(ritem)
        if nitem is not None:
            notices_batch.append(nitem)
    if resolutions_batch:
        event_log.append(
            sim_time=due_time,
            event_type="life_turn_resolved",
            actor_id="system",
            location_id=None,
            visibility="system",
            payload={"resolutions": resolutions_batch},
        )
    for nitem in notices_batch:
        event_log.append(
            sim_time=due_time,
            event_type="place_notice_set",
            actor_id="system",
            location_id=nitem["place_id"],
            visibility="public",
            payload=nitem,
        )
    resolved_cnt = len(resolutions_batch)

    # 2. Target roughly one-third of living non-player residents having an active turn (few and slow)
    living_map = _living_people_map(conn)
    on_ceres = [pid for pid, prow in living_map.items() if _person_on_ceres(conn, prow)]
    active_pids = {
        str(r["person_id"])
        for r in conn.execute("SELECT person_id FROM resident_life_turns WHERE status = 'active'").fetchall()
    }
    target_active = max(1, round(len(on_ceres) / 3.0))
    need_count = max(0, target_active - len(active_pids))
    max_new = min(4, need_count)
    if max_new <= 0:
        return {"resolved": resolved_cnt, "started": 0}

    idle_ranked: list[tuple[int, int, int, str, dict[str, Any], set[str], dict[str, Any] | None, str | None]] = []
    for pid in on_ceres:
        if pid in active_pids:
            continue
        st = get_resident_life_state(conn, pid)
        if st is None:
            continue
        if st.get("quiet_until") and str(st["quiet_until"]) > due_time:
            continue
        next_cands, causal_cb, pref_other = _find_causal_lead_for_resident(
            conn, person_id=pid, state=st, catalog=catalog, due_time=due_time
        )
        turn_count = int(
            conn.execute("SELECT COUNT(*) FROM resident_life_turns WHERE person_id = ?", (pid,)).fetchone()[0]
        )
        has_causal = 0 if (causal_cb is not None and next_cands) else 1
        bucket = turn_count // 2
        tie_hash = _det_int(seed, "pick_res", tick_index, pid)
        idle_ranked.append((bucket, has_causal, tie_hash, pid, st, next_cands, causal_cb, pref_other))

    idle_ranked.sort(key=lambda x: (x[0], x[1], x[2]))

    next_num = int(conn.execute("SELECT COUNT(*) FROM resident_life_turns").fetchone()[0]) + 1
    starts_batch: list[dict[str, Any]] = []
    for _hc, _tc, _th, pid, st, next_cands, causal_cb, pref_other in idle_ranked:
        if len(starts_batch) >= max_new:
            break
        past_rows = conn.execute(
            "SELECT kind, started_at FROM resident_life_turns WHERE person_id = ? ORDER BY created_event_seq DESC",
            (pid,),
        ).fetchall()
        last_kind = str(past_rows[0]["kind"]) if past_rows else ""
        recent_kinds = {
            str(r["kind"])
            for r in past_rows
            if _elapsed_days(str(r["started_at"]), due_time) <= 365.0
        }
        all_past_kinds = {str(r["kind"]) for r in past_rows}

        scored: list[tuple[int, int, int, dict[str, Any], str | None, dict[str, Any] | None, dict[str, Any] | None]] = []
        for tdef in catalog_list:
            tk = str(tdef["id"])
            if tk == last_kind:
                continue
            ok, oid, otie = _turn_matches_state(
                conn,
                person_id=pid,
                state=st,
                tdef=tdef,
                living_map=living_map,
                seed=seed,
                tick_index=tick_index,
                preferred_other_id=pref_other,
            )
            if not ok:
                continue
            is_causal = False
            use_cb: dict[str, Any] | None = None
            if causal_cb is not None:
                prev_k = str(causal_cb.get("prev_kind") or "")
                matches_graph = tk in next_cands or (prev_k and prev_k in set(tdef.get("causal_from") or []))
                if causal_cb.get("kind") == "other_resident_turn":
                    matches_graph = matches_graph and (oid == pref_other)
                if matches_graph:
                    is_causal = True
                    use_cb = causal_cb
            rep_pen = 2 if tk in recent_kinds else (1 if tk in all_past_kinds else 0)
            causal_rank = 0 if is_causal else 1
            partner_bonus = 0 if (causal_cb and causal_cb.get("kind") == "other_resident_turn" and oid == pref_other) else 1
            jitter = _det_int(seed, "pick_turn", tick_index, pid, tk)
            scored.append((rep_pen * 10 + causal_rank * 4 + partner_bonus, jitter, 0, tdef, oid, otie, use_cb if is_causal else None))

        if not scored:
            continue
        scored.sort(key=lambda x: (x[0], x[1]))
        _rank, _jit, _, chosen_def, chosen_oid, chosen_otie, chosen_cb = scored[0]
        while conn.execute("SELECT 1 FROM resident_life_turns WHERE turn_id = ?", (f"turn-{next_num:04d}",)).fetchone() is not None:
            next_num += 1
        tid = f"turn-{next_num:04d}"
        next_num += 1
        item = _build_start_turn_item(
            conn,
            turn_id=tid,
            person_id=pid,
            tdef=chosen_def,
            sim_time=due_time,
            other_id=chosen_oid,
            other_tie=chosen_otie,
            caused_by=chosen_cb,
        )
        if item is not None:
            starts_batch.append(item)

    if starts_batch:
        event_log.append(
            sim_time=due_time,
            event_type="life_turn_started",
            actor_id="system",
            location_id=None,
            visibility="system",
            payload={"turns": starts_batch},
        )

    return {"resolved": resolved_cnt, "started": len(starts_batch)}


def on_authored_thread_ended(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    request_def: dict[str, Any],
    outcome_kind: str,
    sim_time: str,
) -> None:
    """Reflect an authored life-thread ending in the resident's standing life state."""
    st = get_resident_life_state(conn, person_id)
    if st is None:
        return
    patch: dict[str, Any] = {}
    if outcome_kind == "done":
        patch["work_strain"] = "moderate"
        if int((st.get("money") or {}).get("debt_pressure", 0) or 0) > 0:
            patch["debt_pressure_delta"] = -1
    elif outcome_kind in ("failed", "closed"):
        patch["work_strain"] = "high"
    if patch:
        _emit_life_state_patch(conn, event_log, person_id=person_id, sim_time=sim_time, patch=patch)


def on_person_disembarks_ship_lives(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    ship_id: str,
    sim_time: str,
) -> None:
    """When a non-player resident returns from a voyage, reflect it in their life state and optional return turn."""
    prow = conn.execute("SELECT status, is_player FROM people WHERE id = ?", (person_id,)).fetchone()
    if prow is None or str(prow["status"]) != "alive" or int(prow["is_player"] or 0) != 0:
        return
    catalog = _catalog_by_id(conn)
    tdef = catalog.get("returned_changed_from_run")
    st = get_resident_life_state(conn, person_id)
    if tdef is None or st is None:
        return
    if "belt" not in set(st.get("themes") or []):
        return
    srow = conn.execute("SELECT name FROM ships WHERE id = ?", (ship_id,)).fetchone()
    sname = str(srow["name"]) if srow is not None else ship_id
    start_life_turn(
        conn,
        event_log,
        person_id=person_id,
        tdef=tdef,
        sim_time=sim_time,
        caused_by={
            "kind": "voyage_return",
            "turn_id": None,
            "summary": f"returned to Ceres aboard {sname}",
        },
    )


def on_ship_departs_lives(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    ship_id: str,
    crew_ids: list[str],
    sim_time: str,
) -> None:
    """When a ship leaves with a resident aboard, a close tie left behind on Ceres can enter `left_behind_after_departure`."""
    if not crew_ids:
        return
    catalog = _catalog_by_id(conn)
    tdef = catalog.get("left_behind_after_departure")
    if tdef is None:
        return
    crew_set = set(crew_ids)
    living = _living_people_map(conn)
    srow = conn.execute("SELECT name FROM ships WHERE id = ?", (ship_id,)).fetchone()
    sname = str(srow["name"]) if srow is not None else ship_id
    next_num = int(conn.execute("SELECT COUNT(*) FROM resident_life_turns").fetchone()[0]) + 1
    batch: list[dict[str, Any]] = []
    for pid, prow in living.items():
        if pid in crew_set or not _person_on_ceres(conn, prow):
            continue
        if conn.execute("SELECT 1 FROM resident_life_turns WHERE person_id = ? AND status = 'active' LIMIT 1", (pid,)).fetchone() is not None:
            continue
        st = get_resident_life_state(conn, pid)
        if st is None:
            continue
        for tie in st.get("ties") or []:
            oid = str(tie.get("person") or "")
            if oid in crew_set and int(tie.get("warmth", 0) or 0) >= 2:
                while conn.execute("SELECT 1 FROM resident_life_turns WHERE turn_id = ?", (f"turn-{next_num:04d}",)).fetchone() is not None:
                    next_num += 1
                tid = f"turn-{next_num:04d}"
                next_num += 1
                item = _build_start_turn_item(
                    conn,
                    turn_id=tid,
                    person_id=pid,
                    tdef=tdef,
                    sim_time=sim_time,
                    other_id=oid,
                    other_tie=tie,
                    caused_by={
                        "kind": "world_event",
                        "turn_id": None,
                        "summary": f"{person_ref_token(oid)} sailed out aboard {sname}",
                    },
                )
                if item is not None:
                    batch.append(item)
                break
    if batch:
        event_log.append(
            sim_time=sim_time,
            event_type="life_turn_started",
            actor_id="system",
            location_id=None,
            visibility="system",
            payload={"turns": batch},
        )


def on_person_unavailable(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    sim_time: str,
    reason: str = "person_died",
) -> int:
    """Close any active life turns cleanly when a resident dies, goes missing, or departs.

    On death/missing, also closes active turns on OTHER residents whose `other_person_id`
    was the person who died or went missing (so nobody keeps waiting on a dead person).
    """
    is_death_like = reason in ("person_died", "person_missing")
    if is_death_like:
        rows = conn.execute(
            """
            SELECT turn_id, person_id, other_person_id
            FROM resident_life_turns
            WHERE status = 'active' AND (person_id = ? OR other_person_id = ?)
            ORDER BY created_event_seq ASC
            """,
            (person_id, person_id),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT turn_id, person_id, other_person_id FROM resident_life_turns WHERE person_id = ? AND status = 'active' ORDER BY created_event_seq ASC",
            (person_id,),
        ).fetchall()
    closed = 0
    for r in rows:
        is_other = str(r["person_id"]) != person_id
        summary = (
            f"Ended after other person became unavailable ({reason})."
            if is_other
            else f"Ended ({reason})."
        )
        event_log.append(
            sim_time=sim_time,
            event_type="life_turn_resolved",
            actor_id="system",
            location_id=None,
            visibility="system",
            payload={
                "turn_id": str(r["turn_id"]),
                "status": "ended_by_death" if is_death_like else "ended",
                "resolution_kind": f"other_{reason}" if is_other else reason,
                "resolution_summary": summary,
            },
        )
        closed += 1
    return closed


def on_person_becomes_player_lives(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    sim_time: str,
) -> int:
    """Close any active NPC life turns on a resident who has just taken over as the player."""
    rows = conn.execute(
        "SELECT turn_id FROM resident_life_turns WHERE person_id = ? AND status = 'active' ORDER BY created_event_seq ASC",
        (person_id,),
    ).fetchall()
    closed = 0
    for r in rows:
        event_log.append(
            sim_time=sim_time,
            event_type="life_turn_resolved",
            actor_id="system",
            location_id=None,
            visibility="system",
            payload={
                "turn_id": str(r["turn_id"]),
                "status": "ended_by_takeover",
                "resolution_kind": "became_player",
                "resolution_summary": "Closed when resident became the active player.",
            },
        )
        closed += 1
    return closed


# ---------------------------------------------------------------------------
# Closeness-scoped projection for Storyteller & Plain CLI (Secrecy-enforced!)
# ---------------------------------------------------------------------------

def closeness_tier_for_viewer(
    conn: sqlite3.Connection,
    viewer_id: str,
    npc_row: sqlite3.Row,
    sim_time: str,
) -> str:
    """Map the viewer's present relationship standing to `stranger` | `acquaintance` | `friend`.

    A brand-new stranger who only just introduced themselves on this turn (trust < 10 and
    fewer than 2 prior talks) stays in the `stranger` tier so residents never spill personal
    life news on first greeting.
    """
    from methuselah.friendship import relationship_profile

    if not viewer_id:
        return "stranger"
    prof = relationship_profile(conn, viewer_id, npc_row, sim_time)
    st = str(prof.get("standing") or "stranger")
    if st in ("friend", "confidant"):
        return "friend"
    if st == "familiar":
        return "acquaintance"
    if st == "acquaintance":
        npc_id = str(npc_row["id"])
        rel = conn.execute(
            "SELECT trust FROM relationships WHERE person_id = ? AND target_id = ?",
            (npc_id, viewer_id),
        ).fetchone()
        trust = int(rel["trust"]) if rel is not None else 0
        talks = int(
            conn.execute(
                """
                SELECT COUNT(*) FROM events
                WHERE event_type = 'dialogue_talked' AND actor_id = ?
                  AND json_extract(payload_json, '$.person_id') = ?
                """,
                (viewer_id, npc_id),
            ).fetchone()[0]
        )
        if trust >= 10 or talks >= 2:
            return "acquaintance"
        return "stranger"
    return "stranger"


def _turn_is_secret_blocked(conn: sqlite3.Connection, viewer_id: str, turn_row: sqlite3.Row) -> bool:
    """Hard secrecy invariant: a turn touching a sealed secret does not exist until viewer knows that fact."""
    sfid = turn_row["sealed_secret_fact_id"]
    if not sfid:
        return False
    if not viewer_id:
        return True
    return not person_knows(conn, viewer_id, str(sfid))


def _turn_shared_tiers(conn: sqlite3.Connection, player_id: str, turn_id: str) -> set[str]:
    if not player_id:
        return set()
    return {
        str(r["closeness_tier"])
        for r in conn.execute(
            "SELECT closeness_tier FROM life_turn_shared WHERE player_id = ? AND turn_id = ?",
            (player_id, turn_id),
        ).fetchall()
    }


def record_life_turn_shared(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    player_id: str,
    npc_id: str,
    turn_id: str,
    closeness_tier: str,
    sim_time: str,
    place_id: str | None,
) -> bool:
    """Record that `npc_id` shared `turn_id` with `player_id` at `closeness_tier` so it is remembered."""
    if not player_id or not turn_id:
        return False
    if closeness_tier in _turn_shared_tiers(conn, player_id, turn_id):
        return False
    event_log.append(
        sim_time=sim_time,
        event_type="life_turn_shared",
        actor_id=npc_id,
        location_id=place_id,
        visibility="private",
        payload={
            "player_id": player_id,
            "person_id": npc_id,
            "turn_id": turn_id,
            "closeness_tier": closeness_tier,
        },
    )
    return True


def _project_one_turn(
    conn: sqlite3.Connection,
    *,
    viewer_id: str,
    turn_row: sqlite3.Row,
    tier: str,
) -> dict[str, Any] | None:
    if _turn_is_secret_blocked(conn, viewer_id, turn_row):
        return None
    facts = json.loads(turn_row["facts_json"] or "{}")
    disc = facts.get("disclosure") or {}
    tid = str(turn_row["turn_id"])
    status = str(turn_row["status"])
    shared_tiers = _turn_shared_tiers(conn, viewer_id, tid)
    already_shared = tier in shared_tiers or (tier == "acquaintance" and "friend" in shared_tiers)
    plain_cli_map = facts.get("plain_cli") or {}

    if tier == "stranger":
        s_block = disc.get("stranger")
        if not isinstance(s_block, dict) or not s_block.get("visible_sign"):
            return None
        if status != "active":
            return None
        return {
            "turn_id": tid,
            "status": status,
            "closeness": "stranger",
            "feeling": str(facts.get("feeling") or ""),
            "visible_sign": str(s_block["visible_sign"]),
            "says_stance": str(s_block.get("says_stance") or ""),
            "asks_nothing": True,
            "already_shared": already_shared,
            "plain_line": str(plain_cli_map.get("stranger") or ""),
        }

    if tier == "acquaintance":
        a_block = disc.get("acquaintance") or {}
        out: dict[str, Any] = {
            "turn_id": tid,
            "domain": str(turn_row["domain"]),
            "status": status,
            "closeness": "acquaintance",
            "what_changed": str(a_block.get("what_they_share") or facts.get("what_changed") or ""),
            "feeling": str(facts.get("feeling") or ""),
            "visible_sign": str(a_block.get("visible_sign") or ""),
            "says_stance": str(a_block.get("says_stance") or ""),
            "who_else_touched": list(facts.get("who_else_touched") or []),
            "asks_nothing": bool(facts.get("ask_player_mode") != "choice" or status != "active"),
            "already_shared": already_shared,
            "plain_line": str(plain_cli_map.get("acquaintance") or ""),
        }
        if status == "resolved":
            out["outcome"] = str(turn_row["resolution_summary"] or "")
        return out

    # Friend tier: full structured facts & feelings to voice in character
    f_block = disc.get("friend") or {}
    out = {
        "turn_id": tid,
        "domain": str(turn_row["domain"]),
        "status": status,
        "closeness": "friend",
        "what_changed": str(f_block.get("what_changed") or facts.get("what_changed") or ""),
        "why_now": str(f_block.get("why_now") or facts.get("why_now") or ""),
        "what_they_want": str(f_block.get("what_they_want") or facts.get("what_they_want") or ""),
        "what_stands_in_the_way": str(f_block.get("what_stands_in_the_way") or facts.get("what_stands_in_the_way") or ""),
        "who_else_touched": list(facts.get("who_else_touched") or []),
        "feeling": str(facts.get("feeling") or ""),
        "says_stance": str(f_block.get("says_stance") or ""),
        "if_nobody_helps": str(f_block.get("if_nobody_helps") or facts.get("if_nobody_helps") or ""),
        "asks_nothing": bool(facts.get("ask_player_mode") != "choice" or status != "active"),
        "already_shared": already_shared,
        "plain_line": str(plain_cli_map.get("friend") or ""),
    }
    cb = facts.get("caused_by")
    if isinstance(cb, dict) and cb.get("summary"):
        out["caused_by"] = str(cb["summary"])
    if status == "resolved":
        out["outcome"] = str(turn_row["resolution_summary"] or "")
    elif facts.get("ask_player_mode") == "choice" and facts.get("choices"):
        out["choices"] = [
            {
                "id": str(c["id"]),
                "label": str(c["label"]),
                "cost_money": int(c.get("cost_money", 0) or 0),
            }
            for c in facts["choices"]
        ]
    return out


def project_life_for_viewer(
    conn: sqlite3.Connection,
    viewer_id: str,
    npc_row: sqlite3.Row,
    sim_time: str,
    *,
    include_recent: bool = False,
    recent_days: int = 120,
) -> dict[str, Any] | None:
    """Return closeness-filtered structured life turn (or recent resolved turn when asked) for `viewer_id`."""
    npc_id = str(npc_row["id"])
    tier = closeness_tier_for_viewer(conn, viewer_id, npc_row, sim_time)

    # 1. Active turn first
    active_row = conn.execute(
        """
        SELECT * FROM resident_life_turns
        WHERE person_id = ? AND status = 'active'
        ORDER BY created_event_seq DESC LIMIT 1
        """,
        (npc_id,),
    ).fetchone()
    if active_row is not None:
        view = _project_one_turn(conn, viewer_id=viewer_id, turn_row=active_row, tier=tier)
        if view is not None:
            return view

    # 2. Recent resolved turn(s) when explicitly asked ("how have you been") or for friends/acquaintances
    if include_recent and tier in ("acquaintance", "friend"):
        res_rows = conn.execute(
            """
            SELECT * FROM resident_life_turns
            WHERE person_id = ? AND status = 'resolved'
            ORDER BY updated_event_seq DESC LIMIT 3
            """,
            (npc_id,),
        ).fetchall()
        for rr in res_rows:
            if rr["resolved_at"] and _elapsed_days(str(rr["resolved_at"]), sim_time) <= float(recent_days):
                view = _project_one_turn(conn, viewer_id=viewer_id, turn_row=rr, tier=tier)
                if view is not None:
                    return view

        # Even if life has been quiet lately, return a concise honest standing summary for acquaintances/friends
        st = get_resident_life_state(conn, npc_id)
        if st is not None:
            work = st.get("work") or {}
            home = st.get("home") or {}
            health = st.get("health") or {}
            hopes = st.get("hopes") or []
            out: dict[str, Any] = {
                "turn_id": None,
                "status": "quiet",
                "closeness": tier,
                "feeling": "settled",
                "what_changed": f"a quiet stretch lately—keeping up with {work.get('trade') or 'ordinary shifts'}",
                "asks_nothing": True,
                "already_shared": False,
                "plain_line": f"Things have been quiet for them lately around {work.get('trade') or 'work'}.",
            }
            if tier == "friend" and hopes:
                out["what_they_want"] = str(hopes[0])
                out["home_note"] = str(home.get("detail") or "")
                out["health_note"] = str(health.get("detail") or "")
            return out

    return None


def is_how_have_you_been_query(topic: str, norm_act: str | None = None) -> bool:
    """Return True when the player is genuinely asking how a resident has been or what is new in their life."""
    text = str(topic or "").strip()
    if not text:
        return False
    return bool(_HOW_ARE_YOU_RE.search(text))


def plain_life_sentence(life_view: dict[str, Any] | None) -> str:
    """One short neutral sentence for plain non-JSON CLI display."""
    if not isinstance(life_view, dict):
        return ""
    line = str(life_view.get("plain_line") or "").strip()
    if line:
        return line
    if life_view.get("visible_sign"):
        return f"Visible manner: {life_view['visible_sign']}."
    if life_view.get("what_changed"):
        return f"On their mind: {life_view['what_changed']}."
    return ""


def resolve_life_turn_choice(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    player_id: str,
    turn_id: str,
    choice_id: str,
    sim_time: str,
    place_id: str,
) -> dict[str, Any]:
    """Resolve an active choice-bearing life turn when a close player chooses to step in."""
    row = conn.execute(
        "SELECT * FROM resident_life_turns WHERE turn_id = ? AND status = 'active'",
        (turn_id,),
    ).fetchone()
    if row is None:
        raise RefusalError("No such active life turn")
    if _turn_is_secret_blocked(conn, player_id, row):
        raise RefusalError("No such active life turn")
    if "friend" not in _turn_shared_tiers(conn, player_id, turn_id):
        raise RefusalError("No such active life turn")

    npc_id = str(row["person_id"])
    npc_row = require_acting_person(
        conn,
        npc_id,
        sim_time=sim_time,
        action_label="resolve this life turn",
    )
    tier = closeness_tier_for_viewer(conn, player_id, npc_row, sim_time)
    if tier != "friend":
        raise RefusalError("They have not opened up to you enough for that")

    facts = json.loads(row["facts_json"] or "{}")
    choices = facts.get("choices") or []
    chosen = next((c for c in choices if str(c.get("id")) == choice_id), None)
    if chosen is None:
        raise RefusalError("Unknown choice for this situation")

    cost_money = int(chosen.get("cost_money", 0) or 0)
    if cost_money > 0:
        pay_or_charge(
            conn,
            event_log,
            sim_time=sim_time,
            from_account=player_id,
            to_account=npc_id,
            amount=cost_money,
            description=f"Personal help ({chosen.get('label') or choice_id})",
            actor_id=player_id,
            location_id=place_id,
            route_dead_payee=False,
        )

    outcome_kind = str(chosen.get("outcome_kind") or "resolved_with_player")
    summary = f"Player stepped in: {chosen.get('label') or choice_id}"
    event_log.append(
        sim_time=sim_time,
        event_type="life_turn_resolved",
        actor_id=player_id,
        location_id=place_id,
        visibility="private",
        payload={
            "turn_id": turn_id,
            "status": "resolved",
            "resolution_kind": outcome_kind,
            "resolution_summary": summary,
        },
    )

    patch = dict(chosen.get("state_patch") or {})
    patch["quiet_until"] = add_duration(sim_time, hours=21 * 24)
    _emit_life_state_patch(
        conn,
        event_log,
        person_id=npc_id,
        sim_time=sim_time,
        patch=patch,
        other_person_id=str(row["other_person_id"]) if row["other_person_id"] else None,
    )

    tdelta = int(chosen.get("trust_delta", 0) or 0)
    if tdelta != 0:
        applied_td, _ = change_trust(
            conn,
            event_log,
            sim_time=sim_time,
            npc_id=npc_id,
            target_id=player_id,
            delta=tdelta,
            note=f"life_turn:{turn_id}:{choice_id}",
            location_id=place_id,
            actor_id=player_id,
            visibility="private",
            source="life_turn",
        )
        tdelta = applied_td
    return {
        "turn_id": turn_id,
        "person_id": npc_id,
        "choice": choice_id,
        "outcome_kind": outcome_kind,
        "summary": summary,
        "cost_money": cost_money,
        "trust_delta": tdelta,
    }


def summarize_resident_story(conn: sqlite3.Connection, person_id: str) -> dict[str, Any]:
    """Storyteller/test inspection helper: full chronological life story and causal links for one resident."""
    prow = conn.execute("SELECT id, name, status, age FROM people WHERE id = ?", (person_id,)).fetchone()
    if prow is None:
        return {}
    st = get_resident_life_state(conn, person_id)
    turns = conn.execute(
        """
        SELECT * FROM resident_life_turns
        WHERE person_id = ?
        ORDER BY created_event_seq ASC
        """,
        (person_id,),
    ).fetchall()
    items: list[dict[str, Any]] = []
    for r in turns:
        facts = json.loads(r["facts_json"] or "{}")
        items.append(
            {
                "turn_id": str(r["turn_id"]),
                "kind": str(r["kind"]),
                "domain": str(r["domain"]),
                "status": str(r["status"]),
                "started_at": str(r["started_at"]),
                "resolved_at": r["resolved_at"],
                "other_person_id": r["other_person_id"],
                "caused_by_turn_id": r["caused_by_turn_id"],
                "caused_by_reason": str(r["caused_by_reason"] or ""),
                "what_changed": str(facts.get("what_changed") or ""),
                "why_now": str(facts.get("why_now") or ""),
                "feeling": str(facts.get("feeling") or ""),
                "resolution_summary": str(r["resolution_summary"] or ""),
            }
        )
    return {
        "person_id": str(prow["id"]),
        "name": str(prow["name"]),
        "status": str(prow["status"]),
        "age": prow["age"],
        "standing": st,
        "turns": items,
    }
