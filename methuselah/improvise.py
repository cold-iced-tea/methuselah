"""Ordinary-act improvised attempts (`attempt --text ... --acts '[...]'`).

Replaces raw-effects `attempt` with a short list of ordinary acts that invoke
the same checks, costs, and time rules as the standard commands:
  - pay / give
  - tell
  - walk
  - ask (NPC may refuse)
  - take / leave (objects)
  - spend_time (alias: wait)
  - change_trust (alias: trust; small bounds)
  - damage / repair (declared physical values within range, at current location)
  - hurt / die

Strictly forbidden in `attempt`: setting contracts, ships, situations, or facts;
scheduling deferred effects; and supplying internal IDs.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import math
import re
import sqlite3
from typing import TYPE_CHECKING, Any

from methuselah.clock import add_duration, add_duration_spec, parse_duration_seconds, seconds_between
from methuselah.events import EventLog
from methuselah.gateways import change_trust, pay_or_charge, spend_player_hours
from methuselah.knowledge import get_attribute, person_knows
from methuselah.ledger import account_balance
from methuselah.lodging import execute_payment, resolve_lodging_purchase
from methuselah.operations import RefusalError, grant_claim
from methuselah.refs import person_ref_token
from methuselah.transitions import person_dies
from methuselah.queue import PRIORITY_SCHEDULE, cancel_due_event, cancel_pending_by_prefix, schedule_due_event
from methuselah.situations import evaluate_all_situations_resolutions
from methuselah.visibility import (
    latest_belief_for_relay,
    met_person_ids,
    player_visible_fact_lookup,
    resolve_and_validate_payee,
    validate_live_interaction,
)
from methuselah.world import (
    effective_person_location,
    get_meta,
    is_place_open,
    people_at_place,
    scheduled_location_at,
)

if TYPE_CHECKING:
    from methuselah.engine import Engine

MAX_ACTS_PER_ATTEMPT = 8
MAX_TRUST_DELTA = 10
MAX_DAILY_TRUST_GAIN_PER_PERSON = 10
TRUST_GAIN_DIMINISHING_CAPS = (6, 3, 1)
TRUST_GAIN_MINUTES = 30
TRUST_LOSS_MINUTES = 5
TRUST_HOSTILE_THRESHOLD = -15
PHYSICAL_WORK_MINUTES = 15
STEAL_MINUTES = 5
ASK_RELOCATE_MINUTES = 5
ASK_RELOCATE_MIN_TRUST = 15
DEFAULT_PAID_REPAIR_PRICE = 1900
DEFAULT_PAID_REPAIR_MINUTES = 2880
FAULT_ONLY_KEYS = {"seal_leak_kpa_hr"}
NO_KNOWN_FAULT_REFUSAL = "You have not found any such fault here to work on."
REPAIR_TOOL_OR_PART_SLUGS = {"torque-wrench", "spare-gasket"}
MAX_OBJECT_NAME_LEN = 80
HURT_SEVERITY_DELTAS = {
    "minor": 10,
    "moderate": 25,
    "severe": 50,
    "fatal": 100,
    "deadly": 100,
    "lethal": 100,
}
HAZARD_DEFAULT_CAUSES = {
    "vacuum": "vacuum exposure",
    "machine": "machinery accident",
    "fight": "injuries in a fight",
    "neglect": "neglect and exhaustion",
    "accident": "accident",
}
SELF_ALIASES = {"$player", "me", "myself", "self", "i", "player"}

PLAIN_ATTEMPT_GUIDE = (
    "You can attempt ordinary acts with --acts '[...]': "
    "pay (to, amount, for), give (to, object), tell (to, fact), walk (to), "
    "ask (who, request, optional to or meet_place + meet_in), "
    "take (object), steal (object), leave (object), spend_time (duration), "
    "change_trust (who, delta, reason), damage or repair (target, key, amount), "
    "hurt (hazard: vacuum|machine|fight|neglect, severity: minor|moderate|severe|fatal, cause), "
    "or die (cause or hazard). "
    "You never need internal IDs—for example, to risk a fatal vacuum accident, use "
    "--acts '[{\"act\":\"die\",\"cause\":\"stepped into an open airlock\"}]'."
)

# Existing physical objects by place: (slug, label, owner_id_or_None, portable)
PLACE_OBJECT_CATALOG: dict[str, list[tuple[str, str, str | None, bool]]] = {
    "wanjiru-counter": [
        ("broth-crates", "broth crates", None, True),
        ("dock-chalk", "dock chalk", None, True),
        ("credit-slate", "credit slate", "wanjiru-lindqvist", True),
        ("soup-kettle", "soup kettle", "wanjiru-lindqvist", False),
    ],
    "docks-counter": [
        ("broth-crates", "broth crates", None, True),
        ("dock-chalk", "dock chalk", None, True),
        ("credit-slate", "credit slate", "wanjiru-lindqvist", True),
        ("soup-kettle", "soup kettle", "wanjiru-lindqvist", False),
    ],
    "docks-concourse": [
        ("packing-strap", "packing strap", None, True),
        ("dock-clipboard", "dock clipboard", "amara-ndiaye", True),
    ],
    "old-company-decks-3": [
        ("bunk-ledger", "bunk ledger", "jorgen-maki", True),
        ("spare-blanket", "spare blanket", None, True),
    ],
    "old-company-decks": [
        ("bunk-ledger", "bunk ledger", "jorgen-maki", True),
        ("spare-blanket", "spare blanket", None, True),
    ],
    "repair-yard": [
        ("torque-wrench", "torque wrench", "petra-solis", True),
        ("spare-gasket", "spare gasket", None, True),
    ],
    "port-office": [
        ("port-stamp", "port stamp", "meera-bhatt", True),
    ],
    "civic-registry": [
        ("registry-seal", "registry seal", "mirembe-castellanos", True),
    ],
    "clinic-spinning-ward": [
        ("intake-clipboard", "intake clipboard", "sunniva-achebe", True),
        ("bandage-kit", "bandage kit", None, True),
    ],
    "berth-14": [
        ("mooring-pin", "mooring pin", None, True),
    ],
}

# Declared physical value specifications: (min, max, default, worse_direction, ships_only)
# worse_direction = +1 means higher is worse (damage adds, repair subtracts)
# worse_direction = -1 means lower is worse (damage subtracts, repair adds)
DECLARED_PHYSICAL_RANGES: dict[str, tuple[float, float, float, int, bool]] = {
    "seal_leak_kpa_hr": (0.0, 10.0, 0.0, +1, True),
    "integrity": (0.0, 100.0, 100.0, -1, False),
    "hull_integrity": (0.0, 100.0, 100.0, -1, True),
    "condition": (0.0, 100.0, 100.0, -1, False),
    "pressure_kpa": (0.0, 120.0, 101.3, -1, False),
}

RESERVED_ACCOUNT_PREFIXES = ("hold:", "escrow:", "system:", "civic:", "external:", "credit:", "world-")
RESERVED_ACCOUNT_NAMES = {"world-treasury", "treasury", "public-auction"}

FORBIDDEN_ACT_KEYS = {
    "id",
    "due_id",
    "schedule_id",
    "contract_id",
    "situation_id",
    "event_id",
    "proposal_id",
    "effects",
    "after",
    "if",
    "allow_debt",
    "allow_default",
}

ALLOWED_ACTS = {
    "pay",
    "give",
    "tell",
    "walk",
    "ask",
    "take",
    "steal",
    "leave",
    "spend_time",
    "wait",
    "change_trust",
    "trust",
    "damage",
    "repair",
    "hurt",
    "die",
}

_ACT_ALLOWED_KEYS: dict[str, set[str]] = {
    "pay": {"act", "to", "amount", "for", "reason", "product", "nights"},
    "give": {"act", "to", "object", "amount", "for", "reason", "product", "nights"},
    "tell": {"act", "to", "fact", "reveal_source"},
    "walk": {"act", "to"},
    "ask": {"act", "who", "request", "to", "meet_place", "meet_in"},
    "take": {"act", "object"},
    "steal": {"act", "object"},
    "leave": {"act", "object"},
    "spend_time": {"act", "duration", "minutes"},
    "change_trust": {"act", "who", "delta", "note", "reason"},
    "damage": {"act", "target", "key", "amount"},
    "repair": {"act", "target", "key", "amount"},
    "hurt": {"act", "who", "hazard", "severity", "amount", "cause", "official_cause"},
    "die": {"act", "who", "hazard", "cause", "official_cause"},
}


def _canonical_act_name(raw: Any) -> str:
    if not isinstance(raw, str) or not raw.strip():
        raise RefusalError(f"Each act must specify an ordinary 'act' verb. {PLAIN_ATTEMPT_GUIDE}")
    verb = raw.strip().lower().replace("-", "_")
    if verb == "wait":
        return "spend_time"
    if verb == "trust":
        return "change_trust"
    if verb not in ALLOWED_ACTS:
        raise RefusalError(f"Unsupported act {raw!r}. {PLAIN_ATTEMPT_GUIDE}")
    return verb


def _slugify_object(name: str) -> str:
    cleaned = name.strip()
    if not cleaned:
        raise RefusalError("Object name cannot be empty")
    if len(cleaned) > MAX_OBJECT_NAME_LEN:
        raise RefusalError(f"Object name is too long (max {MAX_OBJECT_NAME_LEN} characters)")
    slug = re.sub(r"[^a-z0-9]+", "-", cleaned.lower()).strip("-")
    if not slug:
        raise RefusalError("Object name must contain letters or digits")
    return slug


def _is_existing_entity_id(conn: sqlite3.Connection, candidate: str) -> bool:
    for table in ("people", "places", "ships", "contracts", "facts", "situations"):
        if conn.execute(f"SELECT 1 FROM {table} WHERE id = ?", (candidate,)).fetchone() is not None:
            return True
    return False


def _is_positive_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool) and val > 0


def _is_positive_number(val: Any) -> bool:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return False
    f = float(val)
    return math.isfinite(f) and f > 0.0


def _person_safe_label(person: sqlite3.Row, met_ids: set[str], query: str = "") -> str:
    q_low = query.strip().lower()
    named_by_user = q_low in (person["id"].lower(), person["name"].lower()) if q_low else False
    if person["id"] in met_ids or named_by_user:
        return str(person["name"])
    return str(person["opaque_ref"] or person["appearance"] or "someone")


def _person_safe_ref(person: sqlite3.Row, met_ids: set[str]) -> str:
    if person["id"] in met_ids:
        return str(person["id"])
    return str(person["opaque_ref"] or person["id"])


def _resolve_person_at(
    engine: Engine,
    query: str,
    *,
    player_id: str,
    sim_place: str,
    sim_time: str,
    dead_people: set[str],
    met_ids: set[str],
    allow_self: bool = False,
) -> sqlite3.Row:
    """Resolve a person who must be alive and present at (sim_place, sim_time)."""
    if not isinstance(query, str) or not query.strip():
        raise RefusalError("Person cannot be empty")
    q = query.strip()
    if q.lower() in SELF_ALIASES:
        if not allow_self:
            raise RefusalError("Cannot target yourself with that act")
        p_row = engine.conn.execute("SELECT * FROM people WHERE id = ?", (player_id,)).fetchone()
        if p_row is None or p_row["status"] != "alive" or player_id in dead_people:
            raise RefusalError("Cannot act while deceased")
        return p_row

    # First check people actually present at sim_place at sim_time (supports plain names, refs, descriptions)
    present_rows = [r for r, _, _ in people_at_place(engine.conn, sim_place, sim_time) if r["id"] != player_id]
    ql = q.lower()
    matches: list[sqlite3.Row] = []
    for r in present_rows:
        if (
            r["id"].lower() == ql
            or (r["opaque_ref"] or "").lower() == ql
            or r["name"].lower() == ql
        ):
            matches = [r]
            break
    if not matches:
        for r in present_rows:
            hay = " ".join([r["name"], r["appearance"] or "", r["role"] or "", r["job_title"] or ""]).lower()
            if ql in hay:
                matches.append(r)
    if len(matches) == 1:
        target = matches[0]
        if target["status"] != "alive" or target["id"] in dead_people:
            raise RefusalError(f"{_person_safe_label(target, met_ids, q)} is not alive")
        return target
    if len(matches) > 1:
        raise RefusalError(f"Multiple people match {q!r}; be more specific")

    # Check if the player explicitly targeted themselves
    p_self = engine.conn.execute("SELECT * FROM people WHERE id = ?", (player_id,)).fetchone()
    if p_self is not None and ql in (p_self["id"].lower(), p_self["name"].lower()):
        if not allow_self:
            raise RefusalError("Cannot target yourself with that act")
        if p_self["status"] != "alive" or player_id in dead_people:
            raise RefusalError("Cannot act while deceased")
        return p_self

    # Fall back to engine's resolver ONLY to give a clean present/dead refusal for known people
    # without leaking unmet absent people's names or IDs.
    try:
        cand = engine._resolve_person(q, prefer_here=True)
    except RefusalError:
        raise RefusalError("No such person is here") from None

    if cand["id"] == player_id:
        if not allow_self:
            raise RefusalError("Cannot target yourself with that act")
        if cand["status"] != "alive" or player_id in dead_people:
            raise RefusalError("Cannot act while deceased")
        return cand

    if cand["status"] != "alive" or cand["id"] in dead_people:
        if cand["id"] in met_ids:
            raise RefusalError(f"{cand['name']} is not alive")
        raise RefusalError("No such person is here")

    loc, _ = effective_person_location(engine.conn, cand, sim_time)
    if loc != sim_place:
        if cand["id"] in met_ids:
            raise RefusalError(f"{cand['name']} is not here")
        raise RefusalError("No such person is here")
    return cand


def _resolve_physical_range(
    conn: sqlite3.Connection,
    key: str,
    *,
    is_ship: bool,
) -> tuple[float, float, float, int]:
    """Return (min_val, max_val, default_val, worse_direction) for a declared physical value."""
    if key in DECLARED_PHYSICAL_RANGES:
        mn, mx, default_v, direction, ships_only = DECLARED_PHYSICAL_RANGES[key]
        if ships_only and not is_ship:
            raise RefusalError(f"Physical value '{key}' applies only to a ship")
        return mn, mx, default_v, direction

    # Also honor explicit numeric min/max ranges declared in active situation initial_values
    rows = conn.execute("SELECT template_json FROM situations WHERE resolved = 0").fetchall()
    for row in rows:
        tpl = json.loads(row["template_json"])
        for iv in tpl.get("initial_values", []):
            if iv.get("key") == key and isinstance(iv.get("min"), (int, float)) and isinstance(iv.get("max"), (int, float)):
                mn = float(iv["min"])
                mx = float(iv["max"])
                default_v = float(iv.get("value", mn)) if isinstance(iv.get("value"), (int, float)) else mn
                direction = int(iv.get("worse_direction", -1))
                if direction not in (-1, 1):
                    direction = -1
                return mn, mx, default_v, direction

    raise RefusalError(f"Unknown or non-physical value: {key!r}")


def _player_knows_fact_or_public(conn: sqlite3.Connection, player_id: str, fact_id: str | None) -> bool:
    if not fact_id:
        return False
    if person_knows(conn, player_id, fact_id):
        return True
    row = conn.execute("SELECT visibility FROM facts WHERE id = ?", (fact_id,)).fetchone()
    return row is not None and row["visibility"] == "public"


def _resolve_binding_ref(bindings: dict[str, Any], ref: Any) -> str:
    s = str(ref or "").strip()
    if s.startswith("$"):
        role = s[1:]
        b = bindings.get(role)
        if isinstance(b, dict) and b.get("id"):
            return str(b["id"])
    return s


def _seal_object_ship_binding(conn: sqlite3.Connection, slug: str) -> tuple[str, str] | None:
    """If slug matches a situation's `$seal` object, return (ship_id, ship_name)."""
    for row in conn.execute("SELECT bindings_json FROM situations ORDER BY id ASC").fetchall():
        try:
            bindings = json.loads(row["bindings_json"])
        except (ValueError, TypeError):
            continue
        seal_b = bindings.get("seal")
        ship_b = bindings.get("ship")
        if not isinstance(seal_b, dict) or not isinstance(ship_b, dict):
            continue
        seal_id = str(seal_b.get("id") or "").strip()
        if not seal_id or _slugify_object(seal_id) != slug:
            continue
        ship_id = str(ship_b.get("id") or "").strip()
        ship_row = conn.execute("SELECT id, name FROM ships WHERE id = ?", (ship_id,)).fetchone()
        if ship_row is not None:
            return str(ship_row["id"]), str(ship_row["name"])
    return None


def _physical_fault_context(
    conn: sqlite3.Connection,
    *,
    subj_id: str,
    key: str,
) -> dict[str, Any] | None:
    """Inspect situations for a declared physical fault matching (subj_id, key).

    Works identically for default cast and `--recast` saves.
    """
    rows = conn.execute(
        "SELECT id, template_json, bindings_json, resolved FROM situations ORDER BY id ASC"
    ).fetchall()
    for row in rows:
        try:
            tpl = json.loads(row["template_json"])
            bindings = json.loads(row["bindings_json"])
        except (ValueError, TypeError):
            continue
        initial_vals = tpl.get("initial_values") or []
        matched = False
        repaired_flag_key: str | None = None
        for iv in initial_vals:
            if not isinstance(iv, dict):
                continue
            iv_subj = _resolve_binding_ref(bindings, iv.get("subject"))
            if iv_subj != subj_id:
                continue
            if iv.get("key") == key:
                matched = True
            if iv.get("key") == "seal_repaired":
                repaired_flag_key = "seal_repaired"
        if not matched:
            continue

        # Discovery fact: prefer explicit `$leak_fact`, else first hidden fact on this situation & subject.
        discovery_fact_id = str((bindings.get("leak_fact") or {}).get("id") or "").strip() or None
        if not discovery_fact_id:
            f_row = conn.execute(
                "SELECT id FROM facts WHERE situation_id = ? AND visibility = 'hidden' ORDER BY id ASC LIMIT 1",
                (row["id"],),
            ).fetchone()
            if f_row is not None:
                discovery_fact_id = str(f_row["id"])

        quote_fact_id = str((bindings.get("quote_fact") or {}).get("id") or "").strip() or None
        fitter_id = str((bindings.get("fitter") or {}).get("id") or "").strip() or None
        yard_id = str((bindings.get("yard") or {}).get("id") or "").strip() or None
        berth_id = str((bindings.get("berth") or {}).get("id") or "").strip() or None
        seal_label = str((bindings.get("seal") or {}).get("label") or "seal").strip()

        # Extract declared price and duration from the situation's paid repair resolution.
        declared_price = DEFAULT_PAID_REPAIR_PRICE
        repair_minutes = DEFAULT_PAID_REPAIR_MINUTES
        for res in tpl.get("resolutions") or []:
            effs = [e for e in (res.get("effects") or []) if isinstance(e, dict)]
            fitter_pay = next(
                (
                    int(e["amount"])
                    for e in effs
                    if e.get("type") == "money_transfer" and e.get("to") == "$fitter" and _is_positive_int(e.get("amount"))
                ),
                None,
            )
            if fitter_pay is None:
                continue
            declared_price = fitter_pay
            for e in effs:
                if e.get("type") == "schedule" and isinstance(e.get("after"), str):
                    try:
                        secs = parse_duration_seconds(e["after"])
                        if secs > 0:
                            repair_minutes = max(1, secs // 60)
                            break
                    except ValueError:
                        pass
            break

        required_skills: list[str] = ["hull-repair"]
        for rdef in tpl.get("roles") or []:
            if isinstance(rdef, dict) and rdef.get("role") == "fitter":
                req = rdef.get("requires")
                if isinstance(req, dict) and isinstance(req.get("skills"), list) and req["skills"]:
                    required_skills = [str(s) for s in req["skills"] if isinstance(s, str)]
                break

        return {
            "situation_id": str(row["id"]),
            "discovery_fact_id": discovery_fact_id,
            "quote_fact_id": quote_fact_id,
            "fitter_id": fitter_id,
            "yard_id": yard_id,
            "berth_id": berth_id,
            "seal_label": seal_label,
            "declared_price": declared_price,
            "repair_minutes": repair_minutes,
            "required_skills": required_skills,
            "repaired_flag_key": repaired_flag_key,
        }
    return None


def _person_skills(person_row: sqlite3.Row | None) -> set[str]:
    if person_row is None:
        return set()
    try:
        raw = json.loads(person_row["skills_json"] or "[]")
        return {str(s) for s in raw if isinstance(s, str)}
    except (ValueError, TypeError):
        return set()


def _player_has_repair_tools_or_yard(conn: sqlite3.Connection, ctx: _SimContext) -> bool:
    if "repair" in ctx.place_id.lower():
        return True
    for slug in REPAIR_TOOL_OR_PART_SLUGS:
        st = _get_sim_object_state(conn, ctx, slug)
        if isinstance(st, dict) and st.get("holder_type") == "person" and st.get("holder_id") == ctx.player_id:
            return True
    return False


def _normalize_trust_reason(reason: str) -> str:
    return re.sub(r"\s+", " ", reason.strip().lower())


def _trust_day_record(conn: sqlite3.Connection, ctx: _SimContext, npc_id: str, day: str) -> dict[str, Any]:
    ck = (npc_id, day)
    if ck not in ctx.trust_day_state:
        raw = get_attribute(conn, npc_id, f"improvise_trust_day:{ctx.player_id}:{day}", None)
        if isinstance(raw, dict):
            ctx.trust_day_state[ck] = {
                "count": int(raw.get("count", 0)),
                "gained": int(raw.get("gained", 0)),
                "reasons": [str(r) for r in (raw.get("reasons") or [])],
            }
        else:
            ctx.trust_day_state[ck] = {"count": 0, "gained": 0, "reasons": []}
    return ctx.trust_day_state[ck]


def _resolve_physical_target(
    engine: Engine,
    target_query: str,
    *,
    ctx: _SimContext,
) -> tuple[str, str, bool, str | None]:
    """Resolve a damage/repair target at the player's current location.

    Returns (subject_id, display_name, is_ship, redirect_key_or_None).
    Refuses nonexistent objects and unlearned hidden situation objects identically.
    """
    if not isinstance(target_query, str) or not target_query.strip():
        raise RefusalError("Target cannot be empty")
    q = target_query.strip()
    ql = q.lower()

    # Reject targeting people, contracts, facts, or situations
    for table, label in (("people", "person"), ("contracts", "contract"), ("facts", "fact"), ("situations", "situation")):
        row = engine.conn.execute(f"SELECT id FROM {table} WHERE lower(id) = ?", (ql,)).fetchone()
        if row is not None:
            raise RefusalError(f"Cannot damage or repair a {label}")

    # 1. Ship by id or name (must be berthed here or player aboard it, and not lost)
    ship = engine.conn.execute(
        "SELECT * FROM ships WHERE lower(id) = ? OR lower(name) = ?",
        (ql, ql),
    ).fetchone()
    if ship is not None:
        if ship["status"] == "lost":
            raise RefusalError(f"{ship['name']} is lost")
        here = (ship["status"] == "berthed" and ship["berth_place_id"] == ctx.place_id) or (ctx.player_ship_id == ship["id"])
        if not here:
            raise RefusalError(f"{ship['name']} is not here")
        return str(ship["id"]), str(ship["name"]), True, None

    # 2. Current place by id or name
    place = engine.conn.execute(
        "SELECT id, name FROM places WHERE lower(id) = ? OR lower(name) = ?",
        (ql, ql),
    ).fetchone()
    if place is not None:
        if place["id"] != ctx.place_id:
            raise RefusalError(f"{place['name']} is not where you are")
        return str(place["id"]), str(place["name"]), False, None

    # 3. Existing visible object only (identical refusal for nonexistent and unlearned hidden objects)
    slug, st = _resolve_existing_object(engine.conn, ctx, q)
    if st.get("holder_type") == "person" and st.get("holder_id") != ctx.player_id:
        raise RefusalError("Someone else is holding that object")
    if st.get("holder_type") != "person" and st.get("holder_id") != ctx.place_id:
        raise RefusalError(f"No such object is here: {q}")

    # Redirect situation seal object to the ship's declared seal fault so it cannot bypass paid repair
    seal_ship = _seal_object_ship_binding(engine.conn, slug)
    if seal_ship is not None:
        ship_id, ship_name = seal_ship
        s_row = engine.conn.execute("SELECT * FROM ships WHERE id = ?", (ship_id,)).fetchone()
        if s_row is None or s_row["status"] == "lost":
            raise RefusalError(f"No such object is here: {q}")
        here = (s_row["status"] == "berthed" and s_row["berth_place_id"] == ctx.place_id) or (ctx.player_ship_id == ship_id)
        if not here:
            raise RefusalError(f"No such object is here: {q}")
        return ship_id, ship_name, True, "seal_leak_kpa_hr"

    return f"object:{slug}", str(st.get("label") or q), False, None


@dataclass
class _SimContext:
    player_id: str
    place_id: str
    sim_time: str
    player_balance: int
    player_ship_id: str | None
    met_ids: set[str]
    total_money: int = 0
    total_minutes: int = 0
    trust_deltas: dict[str, int] = field(default_factory=dict)
    trust_day_state: dict[tuple[str, str], dict[str, Any]] = field(default_factory=dict)
    tangible_gestures: set[str] = field(default_factory=set)
    physical_values: dict[tuple[str, str], float] = field(default_factory=dict)
    health_values: dict[str, int] = field(default_factory=dict)
    dead_people: set[str] = field(default_factory=set)
    object_states: dict[str, dict[str, str] | None] = field(default_factory=dict)


def _seed_world_objects(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    """Build the default catalog of existing objects from live places, people, and situation bindings."""
    objs: dict[str, dict[str, Any]] = {}
    existing_places = {r["id"] for r in conn.execute("SELECT id FROM places").fetchall()}
    existing_people = {r["id"] for r in conn.execute("SELECT id FROM people").fetchall()}

    for place_id, entries in PLACE_OBJECT_CATALOG.items():
        if place_id not in existing_places:
            continue
        for slug, label, owner_id, portable in entries:
            if slug in objs:
                continue
            resolved_owner = owner_id if (owner_id and owner_id in existing_people) else None
            objs[slug] = {
                "slug": slug,
                "label": label,
                "owner_id": resolved_owner,
                "holder_type": "place",
                "holder_id": place_id,
                "portable": portable,
                "requires_fact": None,
            }

    # Include situation-bound physical objects (with owners and visibility guards)
    for row in conn.execute("SELECT bindings_json FROM situations").fetchall():
        bindings = json.loads(row["bindings_json"])
        for role, b in bindings.items():
            if not isinstance(b, dict) or b.get("type") != "object":
                continue
            oid = str(b.get("id") or "").strip()
            if not oid:
                continue
            slug = _slugify_object(oid)
            label = str(b.get("label") or oid.replace("-", " "))
            if role == "readings":
                bunks = (bindings.get("bunks") or {}).get("id")
                former = (bindings.get("former_hand") or {}).get("id")
                rfact = (bindings.get("readings_fact") or {}).get("id")
                if bunks in existing_places:
                    objs[slug] = {
                        "slug": slug,
                        "label": label,
                        "owner_id": former if former in existing_people else None,
                        "holder_type": "place",
                        "holder_id": bunks,
                        "portable": True,
                        "requires_fact": rfact,
                    }
            elif role in ("ledger", "note"):
                reg = (bindings.get("registry") or {}).get("id")
                clerk = (bindings.get("clerk") or {}).get("id")
                nfact = (bindings.get("note_fact") or {}).get("id") if role == "note" else None
                if reg in existing_places:
                    objs[slug] = {
                        "slug": slug,
                        "label": label,
                        "owner_id": clerk if clerk in existing_people else None,
                        "holder_type": "place",
                        "holder_id": reg,
                        "portable": True,
                        "requires_fact": nfact,
                    }
            elif role == "seal":
                loc = (bindings.get("berth") or {}).get("id") or ""
                sfact = (bindings.get("leak_fact") or {}).get("id")
                objs[slug] = {
                    "slug": slug,
                    "label": label,
                    "owner_id": None,
                    "holder_type": "place",
                    "holder_id": loc,
                    "portable": False,
                    "requires_fact": sfact,
                }
            elif role in ("claim", "rig"):
                # Asteroid claims and extraction rigs sit out in the belt, not on a station floor
                objs[slug] = {
                    "slug": slug,
                    "label": label,
                    "owner_id": None,
                    "holder_type": "remote",
                    "holder_id": "belt",
                    "portable": False,
                    "requires_fact": None,
                }
            else:
                # Non-portable structural/world objects
                loc = (
                    (bindings.get("berth") or {}).get("id")
                    or (bindings.get("exchange") or {}).get("id")
                    or next(iter(sorted(existing_places)), "")
                )
                objs[slug] = {
                    "slug": slug,
                    "label": label,
                    "owner_id": None,
                    "holder_type": "place",
                    "holder_id": loc,
                    "portable": False,
                    "requires_fact": None,
                }
    return objs


def _get_sim_object_state(conn: sqlite3.Connection, ctx: _SimContext, slug: str) -> dict[str, Any] | None:
    if slug not in ctx.object_states:
        raw = get_attribute(conn, f"object:{slug}", "state", None)
        if isinstance(raw, dict):
            ctx.object_states[slug] = dict(raw)
        else:
            seeded = _seed_world_objects(conn)
            ctx.object_states[slug] = dict(seeded[slug]) if slug in seeded else None
    return ctx.object_states[slug]


def _resolve_existing_object(
    conn: sqlite3.Connection,
    ctx: _SimContext,
    query: str,
) -> tuple[str, dict[str, Any]]:
    """Resolve an existing object by slug or plain label; refuses nonexistent or hidden unlearned objects."""
    if not isinstance(query, str) or not query.strip():
        raise RefusalError("Object cannot be empty")
    q = query.strip()
    slug = _slugify_object(q)
    if _is_existing_entity_id(conn, slug):
        raise RefusalError("That is not a portable object")

    st = _get_sim_object_state(conn, ctx, slug)
    if st is None:
        # Try loose label match against seeded & tracked objects at current place or carried by player
        ql = q.lower()
        seeded = _seed_world_objects(conn)
        for s_slug, s_info in seeded.items():
            cur = _get_sim_object_state(conn, ctx, s_slug) or s_info
            if ql == str(cur.get("label", "")).lower() or ql in str(cur.get("label", "")).lower():
                slug, st = s_slug, cur
                break

    if st is None:
        raise RefusalError(f"No such object is here: {q}")

    req_fact = st.get("requires_fact")
    if req_fact and not person_knows(conn, ctx.player_id, str(req_fact)):
        raise RefusalError(f"No such object is here: {q}")

    return slug, st


def _is_person_awake(activity: str) -> bool:
    act = (activity or "").strip().lower()
    return not (act.startswith("sleeping") or act.startswith("asleep"))


def validate_and_plan_acts(
    engine: Engine,
    acts: Any,
    *,
    player: sqlite3.Row,
    at_time: str,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Validate a list of ordinary acts sequentially against live state.

    Returns (normalized_plan, cost_dict) where cost_dict = {"money": int, "minutes": int}.
    """
    if player["status"] != "alive":
        raise RefusalError("Cannot act while deceased")
    if not isinstance(acts, list) or not acts:
        raise RefusalError(f"Attempt acts must be a non-empty JSON list. {PLAIN_ATTEMPT_GUIDE}")
    if len(acts) > MAX_ACTS_PER_ATTEMPT:
        raise RefusalError(f"Attempt may contain at most {MAX_ACTS_PER_ATTEMPT} ordinary acts")

    ctx = _SimContext(
        player_id=str(player["id"]),
        place_id=str(player["location_id"]),
        sim_time=at_time,
        player_balance=account_balance(engine.conn, player["id"]),
        player_ship_id=player["ship_id"],
        met_ids=met_person_ids(engine.conn, player["id"]),
    )

    plan: list[dict[str, Any]] = []

    for idx, raw_act in enumerate(acts):
        if ctx.player_id in ctx.dead_people:
            raise RefusalError("Cannot perform further acts after death")
        if not isinstance(raw_act, dict):
            raise RefusalError(f"Act #{idx + 1} must be a JSON object")

        # Reject forbidden keys (explicit IDs, scheduling, raw effects, debt flags)
        bad_forbidden = sorted(k for k in raw_act if k in FORBIDDEN_ACT_KEYS)
        if bad_forbidden:
            raise RefusalError(
                f"Act #{idx + 1} contains forbidden field(s): {', '.join(bad_forbidden)}; "
                "attempt cannot supply IDs, schedule effects, or use raw effect fields"
            )
        if "type" in raw_act or "op" in raw_act:
            raise RefusalError(f"attempt no longer accepts raw effects ('type'/'op'). {PLAIN_ATTEMPT_GUIDE}")

        verb = _canonical_act_name(raw_act.get("act"))
        allowed_keys = _ACT_ALLOWED_KEYS[verb]
        extra_keys = sorted(k for k in raw_act if k not in allowed_keys)
        if extra_keys:
            raise RefusalError(f"Unexpected field(s) for '{verb}' act: {', '.join(extra_keys)}")

        # Normalize `give` with `amount` (and no `object`) to `pay`
        if verb == "give" and "amount" in raw_act and "object" not in raw_act:
            verb = "pay"

        if verb == "pay":
            if "object" in raw_act:
                raise RefusalError("Use 'give' with 'object' for objects, or 'pay' with 'amount' for scrip")
            to_q = raw_act.get("to")
            if not isinstance(to_q, str) or not to_q.strip():
                raise RefusalError("pay requires a non-empty 'to' recipient")
            amt = raw_act.get("amount")
            if not _is_positive_int(amt):
                raise RefusalError("pay requires a positive integer 'amount'")
            reason = str(raw_act.get("for") or raw_act.get("reason") or "payment").strip()
            if not reason:
                raise RefusalError("pay reason cannot be empty")

            # Single payee policy (Fourth review Finding 5) shared with `pay` and `confirm(pay)`
            sim_player = {
                "id": ctx.player_id,
                "location_id": ctx.place_id,
                "status": "alive",
            }
            acc_id, _person, _target_label, require_present = resolve_and_validate_payee(
                engine.conn,
                to_q,
                player_row=sim_player,  # type: ignore[arg-type]
                sim_time=ctx.sim_time,
                dead_people=ctx.dead_people,
                at_confirm=False,
            )

            product_raw = raw_act.get("product")
            nights_raw = raw_act.get("nights")
            if product_raw is not None and not isinstance(product_raw, str):
                raise RefusalError("pay 'product' must be a string")
            if nights_raw is not None and not _is_positive_int(nights_raw):
                raise RefusalError("pay 'nights' must be a positive integer")
            player_row_cur = engine._player_row()
            lodging_plan = resolve_lodging_purchase(
                engine.conn,
                player_row=player_row_cur,
                to_account=acc_id,
                amount=amt,
                reason=reason,
                product=product_raw,
                nights=nights_raw,
            )

            if ctx.player_balance < amt:
                raise RefusalError(f"Insufficient funds: have {ctx.player_balance} scrip, need {amt}")
            ctx.player_balance -= amt
            ctx.total_money += amt
            if _person is not None:
                ctx.tangible_gestures.add(str(_person["id"]))
            plan_item: dict[str, Any] = {
                "act": "pay",
                "to_account": acc_id,
                "to_query": to_q.strip(),
                "amount": amt,
                "reason": reason,
                "require_present": require_present,
            }
            if product_raw is not None:
                plan_item["product"] = product_raw
            elif lodging_plan is not None:
                plan_item["product"] = "lodging"
            if nights_raw is not None:
                plan_item["nights"] = nights_raw
            plan.append(plan_item)

        elif verb == "give":
            to_q = raw_act.get("to")
            obj_name = raw_act.get("object")
            if not isinstance(to_q, str) or not to_q.strip():
                raise RefusalError("give requires a non-empty 'to' recipient")
            if not isinstance(obj_name, str) or not obj_name.strip():
                raise RefusalError("give requires a non-empty 'object' (or 'amount' for scrip)")
            slug, st = _resolve_existing_object(engine.conn, ctx, obj_name)
            recipient = _resolve_person_at(
                engine,
                to_q,
                player_id=ctx.player_id,
                sim_place=ctx.place_id,
                sim_time=ctx.sim_time,
                dead_people=ctx.dead_people,
                met_ids=ctx.met_ids,
                allow_self=False,
            )
            if st.get("holder_type") != "person" or st.get("holder_id") != ctx.player_id:
                raise RefusalError(f"You are not carrying '{obj_name.strip()}'")
            updated = dict(st)
            updated["holder_type"] = "person"
            updated["holder_id"] = str(recipient["id"])
            updated["owner_id"] = str(recipient["id"])
            ctx.object_states[slug] = updated
            ctx.tangible_gestures.add(str(recipient["id"]))
            plan.append(
                {
                    "act": "give",
                    "to_person_id": str(recipient["id"]),
                    "object_slug": slug,
                    "object_label": str(st.get("label") or obj_name.strip()),
                }
            )

        elif verb == "tell":
            to_q = raw_act.get("to")
            fact_id = raw_act.get("fact")
            reveal_source = raw_act.get("reveal_source", False)
            if not isinstance(fact_id, str) or not fact_id.strip():
                raise RefusalError("Unknown fact")
            if not isinstance(reveal_source, bool):
                raise RefusalError("reveal_source must be a boolean")
            # Pre-lookup visibility filter: hidden unlearned fact produces exact same refusal as unknown!
            fact = player_visible_fact_lookup(engine.conn, ctx.player_id, fact_id.strip())
            if fact is None or not person_knows(engine.conn, ctx.player_id, fact["id"]):
                raise RefusalError("Unknown fact")
            recipient = _resolve_person_at(
                engine,
                str(to_q or ""),
                player_id=ctx.player_id,
                sim_place=ctx.place_id,
                sim_time=ctx.sim_time,
                dead_people=ctx.dead_people,
                met_ids=ctx.met_ids,
                allow_self=False,
            )
            plan.append(
                {
                    "act": "tell",
                    "to_person_id": str(recipient["id"]),
                    "fact_id": str(fact["id"]),
                    "reveal_source": reveal_source,
                }
            )

        elif verb == "walk":
            to_q = raw_act.get("to")
            if not isinstance(to_q, str) or not to_q.strip():
                raise RefusalError("walk requires a destination place in 'to'")
            if ctx.player_ship_id is not None:
                raise RefusalError("Cannot walk away while aboard an underway ship")
            dest = engine._resolve_place(to_q.strip())
            if dest["id"] == ctx.place_id:
                raise RefusalError(f"You are already at {dest['name']}")
            from methuselah.navigation import find_route_plan
            route_plan = find_route_plan(
                engine.conn,
                ctx.place_id,
                str(dest["id"]),
                at_time=ctx.sim_time,
                check_open=True,
            )
            minutes = int(route_plan["total_minutes"])
            arrival_time = str(route_plan["arrival_time"])
            ctx.total_minutes += minutes
            ctx.sim_time = arrival_time
            ctx.place_id = str(dest["id"])
            plan.append(
                {
                    "act": "walk",
                    "to_place_id": str(dest["id"]),
                    "to_place_name": str(dest["name"]),
                    "minutes": minutes,
                }
            )

        elif verb == "ask":
            who_q = raw_act.get("who")
            req_text = raw_act.get("request")
            if not isinstance(req_text, str) or not req_text.strip():
                raise RefusalError("ask requires a non-empty 'request'")
            npc = _resolve_person_at(
                engine,
                str(who_q or ""),
                player_id=ctx.player_id,
                sim_place=ctx.place_id,
                sim_time=ctx.sim_time,
                dead_people=ctx.dead_people,
                met_ids=ctx.met_ids,
                allow_self=False,
            )
            ask_item: dict[str, Any] = {
                "act": "ask",
                "who_person_id": str(npc["id"]),
                "request": req_text.strip(),
            }
            if "to" in raw_act and raw_act["to"] is not None:
                if not isinstance(raw_act["to"], str) or not raw_act["to"].strip():
                    raise RefusalError("ask 'to' must be a non-empty place name")
                if npc["ship_id"] is not None:
                    raise RefusalError("That person cannot walk away while aboard an underway ship")
                dest = engine._resolve_place(raw_act["to"].strip())
                if dest["id"] == ctx.place_id:
                    raise RefusalError(f"Already at {dest['name']}")
                route = engine.conn.execute(
                    "SELECT travel_minutes FROM routes WHERE from_place_id = ? AND to_place_id = ?",
                    (ctx.place_id, dest["id"]),
                ).fetchone()
                if route is None:
                    raise RefusalError(f"{dest['name']} is not directly reachable from here")
                open_ok, open_reason = is_place_open(
                    dest,
                    add_duration(ctx.sim_time, minutes=ASK_RELOCATE_MINUTES + int(route["travel_minutes"])),
                )
                if not open_ok:
                    raise RefusalError(open_reason)
                ctx.total_minutes += ASK_RELOCATE_MINUTES
                ctx.sim_time = add_duration(ctx.sim_time, minutes=ASK_RELOCATE_MINUTES)
                ask_item["to_place_id"] = str(dest["id"])
                ask_item["to_place_name"] = str(dest["name"])
                ask_item["to_minutes"] = int(route["travel_minutes"])
                ask_item["convince_minutes"] = ASK_RELOCATE_MINUTES

            has_mp = "meet_place" in raw_act and raw_act["meet_place"] is not None
            has_mi = "meet_in" in raw_act and raw_act["meet_in"] is not None
            if has_mp != has_mi:
                raise RefusalError("ask requires both 'meet_place' and 'meet_in' to arrange a meeting")
            if has_mp and has_mi:
                if not isinstance(raw_act["meet_place"], str) or not raw_act["meet_place"].strip():
                    raise RefusalError("meet_place must be a non-empty place name")
                if not isinstance(raw_act["meet_in"], str) or not raw_act["meet_in"].strip():
                    raise RefusalError("meet_in must be a positive duration such as '2h'")
                try:
                    secs = parse_duration_seconds(raw_act["meet_in"])
                except ValueError as exc:
                    raise RefusalError(f"Invalid meet_in duration: {exc}") from exc
                if secs <= 0:
                    raise RefusalError("meet_in duration must be positive")
                m_place = engine._resolve_place(raw_act["meet_place"].strip())
                meet_at = add_duration(ctx.sim_time, seconds=secs)
                open_ok, open_reason = is_place_open(m_place, meet_at)
                if not open_ok:
                    raise RefusalError(open_reason)
                ask_item["meet_place_id"] = str(m_place["id"])
                ask_item["meet_place_name"] = str(m_place["name"])
                ask_item["meet_in"] = raw_act["meet_in"].strip()
            plan.append(ask_item)

        elif verb == "take":
            obj_name = raw_act.get("object")
            if not isinstance(obj_name, str) or not obj_name.strip():
                raise RefusalError("take requires a non-empty 'object'")
            slug, st = _resolve_existing_object(engine.conn, ctx, obj_name)
            if not st.get("portable", True):
                raise RefusalError(f"'{st.get('label', obj_name)}' cannot be carried away")
            if st.get("holder_type") == "person":
                if st.get("holder_id") == ctx.player_id:
                    raise RefusalError(f"You are already carrying '{st.get('label', obj_name)}'")
                raise RefusalError("Someone else is holding that object")
            if st.get("holder_type") == "place" and st.get("holder_id") != ctx.place_id:
                raise RefusalError(f"No such object is here: {obj_name.strip()}")
            owner_id = st.get("owner_id")
            if owner_id and owner_id != ctx.player_id:
                raise RefusalError(
                    "That belongs to someone else; ask for it or use 'steal' if you mean to take it without permission"
                )
            label = str(st.get("label") or obj_name.strip())
            updated = dict(st)
            updated["holder_type"] = "person"
            updated["holder_id"] = ctx.player_id
            ctx.object_states[slug] = updated
            plan.append({"act": "take", "object_slug": slug, "object_label": label})

        elif verb == "steal":
            obj_name = raw_act.get("object")
            if not isinstance(obj_name, str) or not obj_name.strip():
                raise RefusalError("steal requires a non-empty 'object'")
            slug, st = _resolve_existing_object(engine.conn, ctx, obj_name)
            if not st.get("portable", True):
                raise RefusalError(f"'{st.get('label', obj_name)}' cannot be carried away")
            if st.get("holder_type") == "person" and st.get("holder_id") == ctx.player_id:
                raise RefusalError(f"You are already carrying '{st.get('label', obj_name)}'")
            # Object must be here (either at sim_place or held by someone present at sim_place)
            if st.get("holder_type") == "place" and st.get("holder_id") != ctx.place_id:
                raise RefusalError(f"No such object is here: {obj_name.strip()}")
            if st.get("holder_type") == "person":
                present_ids = {r["id"] for r, _, _ in people_at_place(engine.conn, ctx.place_id, ctx.sim_time)}
                if st.get("holder_id") not in present_ids:
                    raise RefusalError(f"No such object is here: {obj_name.strip()}")
            owner_id = st.get("owner_id")
            if not owner_id or owner_id == ctx.player_id:
                raise RefusalError("That does not belong to someone else; use 'take' instead")
            label = str(st.get("label") or obj_name.strip())
            updated = dict(st)
            updated["holder_type"] = "person"
            updated["holder_id"] = ctx.player_id
            ctx.object_states[slug] = updated
            ctx.total_minutes += STEAL_MINUTES
            ctx.sim_time = add_duration(ctx.sim_time, minutes=STEAL_MINUTES)
            plan.append(
                {
                    "act": "steal",
                    "object_slug": slug,
                    "object_label": label,
                    "owner_id": str(owner_id),
                    "minutes": STEAL_MINUTES,
                }
            )

        elif verb == "leave":
            obj_name = raw_act.get("object")
            if not isinstance(obj_name, str) or not obj_name.strip():
                raise RefusalError("leave requires a non-empty 'object'")
            slug, st = _resolve_existing_object(engine.conn, ctx, obj_name)
            if st.get("holder_type") != "person" or st.get("holder_id") != ctx.player_id:
                raise RefusalError(f"You are not carrying '{obj_name.strip()}'")
            label = str(st.get("label") or obj_name.strip())
            updated = dict(st)
            updated["holder_type"] = "place"
            updated["holder_id"] = ctx.place_id
            ctx.object_states[slug] = updated
            plan.append({"act": "leave", "object_slug": slug, "object_label": label})

        elif verb == "spend_time":
            has_dur = "duration" in raw_act and raw_act["duration"] is not None
            has_min = "minutes" in raw_act and raw_act["minutes"] is not None
            if has_dur == has_min:
                raise RefusalError("spend_time requires either 'duration' (e.g. '15m') or positive integer 'minutes'")
            if has_dur:
                if not isinstance(raw_act["duration"], str) or not raw_act["duration"].strip():
                    raise RefusalError("spend_time 'duration' must be a non-empty string")
                try:
                    seconds = parse_duration_seconds(raw_act["duration"])
                except ValueError as exc:
                    raise RefusalError(str(exc)) from exc
            else:
                if not _is_positive_int(raw_act["minutes"]):
                    raise RefusalError("spend_time 'minutes' must be a positive integer")
                seconds = int(raw_act["minutes"]) * 60
            if seconds <= 0:
                raise RefusalError("spend_time duration must be positive")
            minutes = max(1, math.ceil(seconds / 60))
            ctx.total_minutes += minutes
            ctx.sim_time = add_duration(ctx.sim_time, seconds=seconds)
            plan.append({"act": "spend_time", "seconds": seconds, "minutes": minutes})

        elif verb == "change_trust":
            who_q = raw_act.get("who")
            delta = raw_act.get("delta")
            reason_raw = raw_act.get("reason") if raw_act.get("reason") is not None else raw_act.get("note")
            reason = str(reason_raw or "").strip()
            if len(reason) < 3:
                raise RefusalError("change_trust requires a non-empty 'reason' (or 'note') explaining what changed trust")
            if isinstance(delta, bool) or not isinstance(delta, int) or delta == 0:
                raise RefusalError("change_trust requires a non-zero integer 'delta'")
            if abs(delta) > MAX_TRUST_DELTA:
                raise RefusalError(f"change_trust delta must be between -{MAX_TRUST_DELTA} and +{MAX_TRUST_DELTA}")
            npc = _resolve_person_at(
                engine,
                str(who_q or ""),
                player_id=ctx.player_id,
                sim_place=ctx.place_id,
                sim_time=ctx.sim_time,
                dead_people=ctx.dead_people,
                met_ids=ctx.met_ids,
                allow_self=False,
            )
            npc_id = str(npc["id"])
            step_minutes = TRUST_GAIN_MINUTES if delta > 0 else TRUST_LOSS_MINUTES
            norm_reason = _normalize_trust_reason(reason)

            if delta > 0:
                rel_row = engine.conn.execute(
                    "SELECT trust FROM relationships WHERE person_id = ? AND target_id = ?",
                    (npc_id, ctx.player_id),
                ).fetchone()
                cur_trust = (int(rel_row["trust"]) if rel_row is not None else 0) + ctx.trust_deltas.get(npc_id, 0)
                if cur_trust <= TRUST_HOSTILE_THRESHOLD and npc_id not in ctx.tangible_gestures:
                    raise RefusalError(
                        "They are too hostile to warm up from words alone; make amends through concrete actions"
                    )
                day = ctx.sim_time[:10]
                day_rec = _trust_day_record(engine.conn, ctx, npc_id, day)
                if norm_reason in day_rec["reasons"]:
                    raise RefusalError(
                        "You already used that reason with this person today; earn trust through a different action or come back another day"
                    )
                count = int(day_rec["count"])
                gained = int(day_rec["gained"])
                if count >= len(TRUST_GAIN_DIMINISHING_CAPS) or gained >= MAX_DAILY_TRUST_GAIN_PER_PERSON:
                    raise RefusalError(
                        "You have already built as much rapport with this person today as they will accept; "
                        "come back another day or earn trust through actions"
                    )
                dim_cap = TRUST_GAIN_DIMINISHING_CAPS[count]
                remaining = MAX_DAILY_TRUST_GAIN_PER_PERSON - gained
                from methuselah.friendship import DAILY_TRUST_GAIN_CAP, daily_trust_gained

                total_day_gained = daily_trust_gained(engine.conn, npc_id, ctx.player_id, day) + max(
                    0, ctx.trust_deltas.get(npc_id, 0)
                )
                global_remaining = max(0, DAILY_TRUST_GAIN_CAP - total_day_gained)
                effective_delta = min(delta, dim_cap, remaining, global_remaining)
                if effective_delta <= 0:
                    raise RefusalError(
                        "You have already built as much rapport with this person today as they will accept; "
                        "come back another day or earn trust through actions"
                    )
                day_rec["count"] = count + 1
                day_rec["gained"] = gained + effective_delta
                day_rec["reasons"].append(norm_reason)
            else:
                effective_delta = delta

            cum = ctx.trust_deltas.get(npc_id, 0) + effective_delta
            if abs(cum) > MAX_TRUST_DELTA:
                raise RefusalError(
                    f"Total trust change for one person in a single attempt cannot exceed +/-{MAX_TRUST_DELTA}"
                )
            ctx.trust_deltas[npc_id] = cum
            ctx.total_minutes += step_minutes
            ctx.sim_time = add_duration(ctx.sim_time, minutes=step_minutes)
            plan.append(
                {
                    "act": "change_trust",
                    "who_person_id": npc_id,
                    "delta": effective_delta,
                    "requested_delta": delta,
                    "note": reason,
                    "norm_reason": norm_reason,
                    "minutes": step_minutes,
                    "tangible_gesture": npc_id in ctx.tangible_gestures,
                }
            )

        elif verb in ("damage", "repair"):
            target_q = raw_act.get("target")
            amount = raw_act.get("amount")
            key = str(raw_act.get("key") or "integrity").strip()
            if not _is_positive_number(amount):
                raise RefusalError(f"{verb} requires a positive numeric 'amount'")
            subj_id, display_name, is_ship, redirect_key = _resolve_physical_target(
                engine,
                str(target_q or ""),
                ctx=ctx,
            )
            if redirect_key is not None:
                key = redirect_key
            mn, mx, default_v, worse_dir = _resolve_physical_range(engine.conn, key, is_ship=is_ship)

            # Discovery gate BEFORE reading or comparing numeric values:
            # Before discovery, reply is byte-for-byte identical whether or not a fault exists.
            fault_ctx = _physical_fault_context(engine.conn, subj_id=subj_id, key=key)
            if key in FAULT_ONLY_KEYS or fault_ctx is not None:
                if fault_ctx is None or not _player_knows_fact_or_public(
                    engine.conn, ctx.player_id, fault_ctx.get("discovery_fact_id")
                ):
                    raise RefusalError(NO_KNOWN_FAULT_REFUSAL)

            cache_key = (subj_id, key)
            if cache_key not in ctx.physical_values:
                raw_cur = get_attribute(engine.conn, subj_id, key, default_v)
                if isinstance(raw_cur, bool) or not isinstance(raw_cur, (int, float)):
                    raise RefusalError(f"Attribute '{key}' on {display_name} is not a numeric physical value")
                ctx.physical_values[cache_key] = float(raw_cur)
            cur_val = ctx.physical_values[cache_key]

            if verb == "repair" and fault_ctx is not None:
                repaired_flag = fault_ctx.get("repaired_flag_key")
                if (repaired_flag and bool(get_attribute(engine.conn, subj_id, repaired_flag, False))) or cur_val <= mn:
                    raise RefusalError("That fault has already been repaired.")
                quote_fid = fault_ctx.get("quote_fact_id")
                if quote_fid and not _player_knows_fact_or_public(engine.conn, ctx.player_id, quote_fid):
                    raise RefusalError(
                        "You need a yard quote, fitted replacement parts, and a qualified fitter before repairing "
                        "this fault; check with the repair yard first."
                    )

                fitter_id = fault_ctx.get("fitter_id")
                yard_id = fault_ctx.get("yard_id")
                req_skills = set(fault_ctx.get("required_skills") or ["hull-repair"])
                player_skills = _person_skills(player)

                fitter_row = (
                    engine.conn.execute("SELECT * FROM people WHERE id = ?", (fitter_id,)).fetchone()
                    if fitter_id
                    else None
                )
                fitter_alive = (
                    fitter_row is not None
                    and fitter_row["status"] == "alive"
                    and str(fitter_row["id"]) not in ctx.dead_people
                )
                if not fitter_alive or fitter_row is None:
                    raise RefusalError("No qualified yard fitter is available to supply parts and complete this repair.")

                fitter_loc, fitter_act = effective_person_location(engine.conn, fitter_row, ctx.sim_time)
                fitter_awake = _is_person_awake(fitter_act)
                yard_row = (
                    engine.conn.execute("SELECT * FROM places WHERE id = ?", (yard_id,)).fetchone()
                    if yard_id
                    else None
                )
                yard_open = is_place_open(yard_row, ctx.sim_time)[0] if yard_row is not None else False
                fitter_on_duty = fitter_awake and (
                    fitter_loc == ctx.place_id or (yard_id is not None and fitter_loc == yard_id and yard_open)
                )
                skilled_present = any(
                    bool(_person_skills(p_row) & req_skills) and _is_person_awake(act_str)
                    for p_row, _loc, act_str in people_at_place(engine.conn, ctx.place_id, ctx.sim_time)
                    if p_row["id"] != ctx.player_id and str(p_row["id"]) not in ctx.dead_people
                )
                has_skill = bool(player_skills & req_skills) or fitter_on_duty or skilled_present
                if not has_skill:
                    raise RefusalError(
                        "This repair requires a qualified hull-repair fitter on duty at the yard or hull-repair skill yourself."
                    )

                carrying_part = False
                st_gasket = _get_sim_object_state(engine.conn, ctx, "spare-gasket")
                if isinstance(st_gasket, dict) and st_gasket.get("holder_type") == "person" and st_gasket.get("holder_id") == ctx.player_id:
                    carrying_part = True
                if not carrying_part and not fitter_on_duty:
                    raise RefusalError(
                        "You need fitted replacement parts from an open repair yard to complete this repair."
                    )

                declared_price = int(fault_ctx["declared_price"])
                repair_minutes = int(fault_ctx["repair_minutes"])
                if ctx.player_balance < declared_price:
                    raise RefusalError(
                        f"Insufficient funds for the declared repair: have {ctx.player_balance} scrip, need {declared_price}."
                    )
                ctx.player_balance -= declared_price
                ctx.total_money += declared_price
                ctx.total_minutes += repair_minutes
                ctx.sim_time = add_duration(ctx.sim_time, minutes=repair_minutes)
                ctx.physical_values[cache_key] = mn
                plan.append(
                    {
                        "act": "repair",
                        "subject_id": subj_id,
                        "display_name": display_name,
                        "key": key,
                        "amount": float(amount),
                        "sign": -worse_dir,
                        "min": mn,
                        "max": mx,
                        "paid_repair": True,
                        "repair_price": declared_price,
                        "repair_minutes": repair_minutes,
                        "fitter_id": str(fitter_row["id"]),
                        "yard_id": yard_id,
                        "seal_label": fault_ctx.get("seal_label") or "seal",
                        "repaired_flag_key": repaired_flag,
                        "situation_id": fault_ctx.get("situation_id"),
                    }
                )
            else:
                if verb == "repair":
                    if not _player_has_repair_tools_or_yard(engine.conn, ctx):
                        raise RefusalError(
                            "Repairing that requires carrying repair tools or parts, or working at the repair yard."
                        )
                    if is_ship and key == "hull_integrity":
                        player_skills = _person_skills(player)
                        skilled_here = any(
                            "hull-repair" in _person_skills(p_row) and _is_person_awake(act_str)
                            for p_row, _loc, act_str in people_at_place(engine.conn, ctx.place_id, ctx.sim_time)
                            if p_row["id"] != ctx.player_id and str(p_row["id"]) not in ctx.dead_people
                        )
                        if "hull-repair" not in player_skills and not skilled_here:
                            raise RefusalError("Ship hull repair requires hull-repair skill or a qualified fitter here.")

                sign = worse_dir if verb == "damage" else -worse_dir
                new_val = round(cur_val + sign * float(amount), 6)
                if new_val < mn or new_val > mx:
                    # Never leak cur_val or new_val in refusal messages!
                    raise RefusalError("That change is outside the physical limits for this item.")
                ctx.physical_values[cache_key] = new_val
                ctx.total_minutes += PHYSICAL_WORK_MINUTES
                ctx.sim_time = add_duration(ctx.sim_time, minutes=PHYSICAL_WORK_MINUTES)
                plan.append(
                    {
                        "act": verb,
                        "subject_id": subj_id,
                        "display_name": display_name,
                        "key": key,
                        "amount": float(amount),
                        "sign": sign,
                        "min": mn,
                        "max": mx,
                        "paid_repair": False,
                        "minutes": PHYSICAL_WORK_MINUTES,
                        "repaired_flag_key": fault_ctx.get("repaired_flag_key") if fault_ctx else None,
                    }
                )

        elif verb == "hurt":
            who_q = raw_act.get("who")
            if who_q is None or (isinstance(who_q, str) and not who_q.strip()):
                who_q = "me"
            hazard = raw_act.get("hazard")
            hazard_norm: str | None = None
            if hazard is not None:
                if not isinstance(hazard, str) or hazard.strip().lower() not in HAZARD_DEFAULT_CAUSES:
                    raise RefusalError(
                        "hurt 'hazard' must be one of: vacuum, machine, fight, neglect, accident"
                    )
                hazard_norm = hazard.strip().lower()
            cause = raw_act.get("cause")
            if cause is None or (isinstance(cause, str) and not cause.strip()):
                if hazard_norm is not None:
                    cause = HAZARD_DEFAULT_CAUSES[hazard_norm]
                else:
                    raise RefusalError("hurt requires a non-empty 'cause' or 'hazard' (vacuum, machine, fight, neglect)")
            elif not isinstance(cause, str):
                raise RefusalError("hurt 'cause' must be a string")
            official = raw_act.get("official_cause")
            if official is not None and (not isinstance(official, str) or not official.strip()):
                raise RefusalError("official_cause must be a non-empty string when provided")
            if "severity" in raw_act and "amount" in raw_act:
                raise RefusalError("hurt accepts either 'severity' or 'amount', not both")
            if "severity" in raw_act:
                sev = str(raw_act["severity"]).strip().lower()
                if sev not in HURT_SEVERITY_DELTAS:
                    raise RefusalError("hurt 'severity' must be one of: minor, moderate, severe, fatal")
                delta = HURT_SEVERITY_DELTAS[sev]
            elif "amount" in raw_act:
                amt = raw_act["amount"]
                if not _is_positive_int(amt) or amt > 100:
                    raise RefusalError("hurt 'amount' must be an integer between 1 and 100")
                delta = int(amt)
            else:
                delta = 100 if hazard_norm == "vacuum" else 20
            target = _resolve_person_at(
                engine,
                str(who_q),
                player_id=ctx.player_id,
                sim_place=ctx.place_id,
                sim_time=ctx.sim_time,
                dead_people=ctx.dead_people,
                met_ids=ctx.met_ids,
                allow_self=True,
            )
            tid = str(target["id"])
            if tid not in ctx.health_values:
                raw_hp = get_attribute(engine.conn, tid, "health", 100)
                ctx.health_values[tid] = int(raw_hp) if isinstance(raw_hp, (int, float)) else 100
            new_hp = ctx.health_values[tid] - delta
            fatal = new_hp <= 0
            if fatal:
                ctx.health_values[tid] = 0
                ctx.dead_people.add(tid)
            else:
                ctx.health_values[tid] = new_hp
            plan.append(
                {
                    "act": "hurt",
                    "who_person_id": tid,
                    "who_label": _person_safe_label(target, ctx.met_ids),
                    "delta": delta,
                    "hazard": hazard_norm,
                    "cause": cause.strip(),
                    "official_cause": official.strip() if official else None,
                    "fatal": fatal,
                }
            )

        elif verb == "die":
            who_q = raw_act.get("who")
            if who_q is None or (isinstance(who_q, str) and not who_q.strip()):
                who_q = "me"
            hazard = raw_act.get("hazard")
            hazard_norm = None
            if hazard is not None:
                if not isinstance(hazard, str) or hazard.strip().lower() not in HAZARD_DEFAULT_CAUSES:
                    raise RefusalError(
                        "die 'hazard' must be one of: vacuum, machine, fight, neglect, accident"
                    )
                hazard_norm = hazard.strip().lower()
            cause = raw_act.get("cause")
            if cause is None or (isinstance(cause, str) and not cause.strip()):
                if hazard_norm is not None:
                    cause = HAZARD_DEFAULT_CAUSES[hazard_norm]
                else:
                    raise RefusalError("die requires a non-empty 'cause' or 'hazard' (vacuum, machine, fight, neglect)")
            elif not isinstance(cause, str):
                raise RefusalError("die 'cause' must be a string")
            official = raw_act.get("official_cause")
            if official is not None and (not isinstance(official, str) or not official.strip()):
                raise RefusalError("official_cause must be a non-empty string when provided")
            target = _resolve_person_at(
                engine,
                str(who_q),
                player_id=ctx.player_id,
                sim_place=ctx.place_id,
                sim_time=ctx.sim_time,
                dead_people=ctx.dead_people,
                met_ids=ctx.met_ids,
                allow_self=True,
            )
            tid = str(target["id"])
            ctx.dead_people.add(tid)
            plan.append(
                {
                    "act": "die",
                    "who_person_id": tid,
                    "who_label": _person_safe_label(target, ctx.met_ids),
                    "hazard": hazard_norm,
                    "cause": cause.strip(),
                    "official_cause": official.strip() if official else None,
                    "fatal": True,
                }
            )

    timed_non_walk = any(
        step.get("act") not in ("walk", "die", "pay", "give", "tell", "take", "leave")
        for step in plan
    )
    if ctx.total_minutes > 0 and timed_non_walk:
        from methuselah.skills import assert_body_available_for_activity

        assert_body_available_for_activity(
            engine.conn,
            str(player["id"]),
            activity="that timed attempt",
            sim_time=at_time,
            duration_minutes=int(ctx.total_minutes),
            allow_active_shift=False,
            allow_aboard_ship=True,
            is_self=True,
        )

    return plan, {"money": ctx.total_money, "minutes": ctx.total_minutes}


def _deadly_notice(plan: list[dict[str, Any]], player_id: str) -> str | None:
    """Return a clear pre-confirmation warning whenever an attempt will kill someone."""
    for item in plan:
        if item.get("fatal") or item.get("act") == "die":
            who_id = item.get("who_person_id")
            if who_id == player_id:
                return (
                    "WARNING — DEADLY: Confirming this will kill you. "
                    "Your estate will pass to an accepted heir, or go to public auction. "
                    "Confirm only if you accept death."
                )
            label = item.get("who_label") or "someone present"
            return f"WARNING — DEADLY: Confirming this will kill {label}. Confirm only if you mean to do this."
    return None


def _bound_step_targets(plan: list[dict[str, Any]]) -> list[str]:
    """Extract canonical resolved target IDs per step so targets cannot silently shift before confirmation."""
    targets: list[str] = []
    for item in plan:
        verb = item["act"]
        if verb == "pay":
            targets.append(f"pay:{item['to_account']}")
        elif verb in ("give", "tell"):
            targets.append(f"{verb}:{item['to_person_id']}")
        elif verb == "walk":
            targets.append(f"walk:{item['to_place_id']}")
        elif verb in ("ask", "change_trust", "hurt", "die"):
            targets.append(f"{verb}:{item['who_person_id']}")
        elif verb in ("take", "steal", "leave"):
            targets.append(f"{verb}:{item['object_slug']}")
        elif verb in ("damage", "repair"):
            targets.append(f"{verb}:{item['subject_id']}:{item['key']}")
        elif verb == "spend_time":
            targets.append(f"spend_time:{item['seconds']}")
        else:
            targets.append(verb)
    return targets


def _fatal_targets(plan: list[dict[str, Any]]) -> list[str]:
    """Return sorted list of person IDs whose death is predicted by plan."""
    return sorted(
        {
            str(item["who_person_id"])
            for item in plan
            if item.get("fatal") or item.get("act") == "die"
        }
    )


def _can_reserve_appointment(
    conn: sqlite3.Connection,
    npc: sqlite3.Row,
    *,
    place: sqlite3.Row | None,
    meet_at: str,
    meet_end: str,
    npc_label: str,
) -> tuple[bool, str]:
    """Check whether npc can reserve a bounded visit at (place, meet_at..meet_end)."""
    if place is None:
        return False, f"{npc_label} cannot meet at an unknown place."
    if npc["status"] != "alive" or npc["ship_id"] is not None:
        return False, f"{npc_label} cannot commit to that meeting."
    open_ok, open_reason = is_place_open(place, meet_at)
    if not open_ok:
        return False, f"{npc_label} declines: {open_reason}."
    _sched_loc, sched_act = scheduled_location_at(conn, npc["id"], meet_at)
    if not _is_person_awake(sched_act):
        return False, f"{npc_label} declines—they will be asleep at that hour."
    pending = conn.execute(
        "SELECT due_time, payload_json FROM due_events WHERE status = 'pending' AND kind = 'appointment_visit_start'"
    ).fetchall()
    for row in pending:
        try:
            payload = json.loads(row["payload_json"])
        except (ValueError, TypeError):
            continue
        if payload.get("person_id") != npc["id"]:
            continue
        other_start = str(row["due_time"])
        other_end = str(payload.get("until") or add_duration(other_start, minutes=30))
        if meet_at < other_end and other_start < meet_end:
            return False, f"{npc_label} already has another commitment at that time."
    return True, ""


def propose_attempt(engine: Engine, *, text: str, acts: Any) -> dict[str, Any]:
    """Validate ordinary acts and create an improvised proposal with exact quoted cost and bound risk."""
    if not isinstance(text, str) or not text.strip():
        raise RefusalError("Attempt text cannot be empty")
    with engine._write_tx():
        engine._ensure_loaded()
        engine._sync_real_clock_if_needed()
        player = engine._player_row()
        at_time = engine._current_time()
        plan, cost = validate_and_plan_acts(engine, acts, player=player, at_time=at_time)
        notice = _deadly_notice(plan, str(player["id"]))
        fatal_targets = _fatal_targets(plan)
        return engine._create_proposal(
            action_type="attempt",
            summary=f"Improvised attempt: {text.strip()}",
            params={
                "text": text.strip(),
                "acts": acts,
                "bound_deadly": bool(notice is not None),
                "bound_fatal_targets": fatal_targets,
                "bound_targets": _bound_step_targets(plan),
            },
            cost=cost,
            improvised=True,
            notice=notice,
        )


def confirm_attempt(
    engine: Engine,
    *,
    proposal_id: str,
    params: dict[str, Any],
    player: sqlite3.Row,
    now: str,
) -> dict[str, Any]:
    """Re-validate and execute an improvised attempt's ordinary acts inside the active write transaction."""
    if "acts" not in params:
        raise RefusalError("Legacy raw-effects attempt proposals are no longer supported")
    acts = params["acts"]
    plan, _cost = validate_and_plan_acts(engine, acts, player=player, at_time=now)

    # Finding 3: enforce bound targets and require fresh deadly consent if risk escalated since proposal.
    bound_targets = params.get("bound_targets")
    if isinstance(bound_targets, list) and _bound_step_targets(plan) != bound_targets:
        raise RefusalError(
            "Target changed since this attempt was proposed; propose it again so you can confirm the new target"
        )
    bound_deadly = bool(params.get("bound_deadly", False))
    bound_fatal_targets = set(params.get("bound_fatal_targets") or [])
    live_fatal_targets = _fatal_targets(plan)
    if live_fatal_targets and (not bound_deadly or not set(live_fatal_targets).issubset(bound_fatal_targets)):
        raise RefusalError(
            "This attempt has become deadly since it was proposed without a deadly warning; "
            "propose it again to review the deadly warning and confirm"
        )

    met_ids = met_person_ids(engine.conn, player["id"])

    engine.log.append(
        sim_time=now,
        event_type="improvised_attempt_applied",
        actor_id=player["id"],
        location_id=player["location_id"],
        visibility="public",
        payload={"text": params["text"], "improvised": True, "acts_count": len(plan)},
    )

    outcomes: list[dict[str, Any]] = []
    death_notice: dict[str, Any] | None = None
    stopped_for_decision = False
    stopped_for_notice = False
    stop_reason: str | None = None
    step_notices: list[dict[str, Any]] = []

    for step_idx, item in enumerate(plan):
        cur_player = engine.conn.execute("SELECT * FROM people WHERE id = ?", (player["id"],)).fetchone()
        cur_time = engine._current_time()
        if cur_player is None or cur_player["status"] != "alive":
            raise RefusalError("Cannot continue attempt while deceased")

        verb = item["act"]

        if verb == "pay":
            to_acc = item["to_account"]
            amt = int(item["amount"])
            p_row = engine.conn.execute("SELECT * FROM people WHERE id = ?", (to_acc,)).fetchone()
            pay_res = execute_payment(
                engine.conn,
                engine.log,
                sim_time=cur_time,
                player_row=cur_player,
                to_account=to_acc,
                amount=amt,
                reason=item["reason"],
                product=item.get("product"),
                nights=item.get("nights"),
                require_present=bool(item.get("require_present")),
                met_ids=met_ids,
            )
            to_ref = _person_safe_ref(p_row, met_ids) if p_row is not None else to_acc
            out_entry: dict[str, Any] = {
                "act": "pay",
                "to": to_ref,
                "amount": amt,
                "reason": item["reason"],
            }
            if pay_res.get("bunk_nights_added"):
                out_entry["product"] = "lodging"
                out_entry["bunk_nights_added"] = pay_res["bunk_nights_added"]
            outcomes.append(out_entry)

        elif verb == "give":
            npc = engine.conn.execute("SELECT * FROM people WHERE id = ?", (item["to_person_id"],)).fetchone()
            validate_live_interaction(engine.conn, cur_player, npc, sim_time=cur_time, verb="give")
            slug = item["object_slug"]
            st = get_attribute(engine.conn, f"object:{slug}", "state", None)
            if not isinstance(st, dict) or st.get("holder_type") != "person" or st.get("holder_id") != cur_player["id"]:
                raise RefusalError(f"You are no longer carrying '{item['object_label']}'")
            updated_give = dict(st)
            updated_give["holder_type"] = "person"
            updated_give["holder_id"] = npc["id"]
            updated_give["owner_id"] = npc["id"]
            engine.log.append(
                sim_time=cur_time,
                event_type="attribute_set",
                actor_id=cur_player["id"],
                location_id=cur_player["location_id"],
                visibility="public",
                payload={
                    "subject_id": f"object:{slug}",
                    "key": "state",
                    "value": updated_give,
                },
            )
            outcomes.append({"act": "give", "to": _person_safe_ref(npc, met_ids), "object": item["object_label"]})

        elif verb == "tell":
            npc = engine.conn.execute("SELECT * FROM people WHERE id = ?", (item["to_person_id"],)).fetchone()
            fid = item["fact_id"]
            fact = player_visible_fact_lookup(engine.conn, cur_player["id"], fid)
            if fact is None or not person_knows(engine.conn, cur_player["id"], fid):
                raise RefusalError("Unknown fact")
            validate_live_interaction(engine.conn, cur_player, npc, sim_time=cur_time, verb="tell")
            engine.log.append(
                sim_time=cur_time,
                event_type="dialogue_told",
                actor_id=cur_player["id"],
                location_id=cur_player["location_id"],
                visibility="public",
                payload={
                    "to_person_id": npc["id"],
                    "fact_id": fid,
                    "reveal_source": bool(item.get("reveal_source")),
                },
            )
            reveal_src = bool(item.get("reveal_source"))
            relayed = latest_belief_for_relay(engine.conn, cur_player["id"], fid, reveal_source=reveal_src)
            if relayed is None:
                raise RefusalError("Unknown fact")
            grant_claim(
                engine.conn,
                engine.log,
                sim_time=cur_time,
                person_id=npc["id"],
                fact_id=fid,
                source_type="told_by",
                source_person_id=cur_player["id"],
                belief=relayed[0],
                keep_source_private=False,
                visibility="private",
                location_id=cur_player["location_id"],
            )
            from methuselah.records import on_fact_shown
            on_fact_shown(
                engine.conn,
                engine.log,
                player_id=str(cur_player["id"]),
                recipient_id=str(npc["id"]),
                fact_ids=[fid],
                sim_time=cur_time,
                place_id=str(cur_player["location_id"]),
            )
            outcomes.append({"act": "tell", "to": _person_safe_ref(npc, met_ids), "fact": fid})

        elif verb == "walk":
            moved = engine._execute_move_in_tx(
                item["to_place_id"],
                reason_prefix=f"attempt:{proposal_id}:walk",
            )
            outcomes.append({"act": "walk", "to": moved["name"], "minutes": int(moved["minutes"])})

        elif verb == "ask":
            npc = engine.conn.execute("SELECT * FROM people WHERE id = ?", (item["who_person_id"],)).fetchone()
            validate_live_interaction(engine.conn, cur_player, npc, sim_time=cur_time, verb="ask")
            rel = engine.conn.execute(
                "SELECT trust FROM relationships WHERE person_id = ? AND target_id = ?",
                (npc["id"], cur_player["id"]),
            ).fetchone()
            trust = int(rel["trust"]) if rel is not None else 0
            npc_label = _person_safe_label(npc, met_ids)
            npc_ref = _person_safe_ref(npc, met_ids)

            if item.get("to_place_id"):
                # Asking someone to walk somewhere with you takes time, rapport (>= 15), and cannot pull them off their post
                convince_mins = int(item.get("convince_minutes") or ASK_RELOCATE_MINUTES)
                adv_ask = spend_player_hours(
                    engine,
                    activity="attempt_ask",
                    target_time=add_duration(cur_time, minutes=convince_mins),
                    through=False,
                    stop_on_notices=False,
                    reason=f"attempt:{proposal_id}:ask",
                    actor_id=cur_player["id"],
                    expected_place=cur_player["location_id"],
                    allow_aboard_ship=True,
                )
                now_after = engine._current_time()
                actual_minutes = max(0, seconds_between(cur_time, now_after) // 60)
                if adv_ask.get("notices"):
                    step_notices.extend(adv_ask["notices"])
                if adv_ask.get("stopped_for_decision") or not adv_ask.get("recheck_ok", True):
                    if adv_ask.get("stopped_for_decision"):
                        stopped_for_decision = True
                    stop_reason = adv_ask.get("stop_reason") or adv_ask.get("recheck_reason")
                    outcomes.append(
                        {
                            "act": "ask",
                            "who": npc_ref,
                            "request": item["request"],
                            "accepted": False,
                            "minutes": actual_minutes,
                            "response": "Interrupted before finishing the conversation.",
                        }
                    )
                    break
                cur_time = now_after
                cur_player = engine.conn.execute("SELECT * FROM people WHERE id = ?", (player["id"],)).fetchone()
                npc = engine.conn.execute("SELECT * FROM people WHERE id = ?", (item["who_person_id"],)).fetchone()
                validate_live_interaction(engine.conn, cur_player, npc, sim_time=cur_time, verb="ask")
                _npc_loc, npc_act = effective_person_location(engine.conn, npc, cur_time)
                on_duty_at_post = (
                    npc["job_place_id"] is not None
                    and str(npc["job_place_id"]) == str(cur_player["location_id"])
                    and _is_person_awake(npc_act)
                )
                dest = engine.conn.execute("SELECT * FROM places WHERE id = ?", (item["to_place_id"],)).fetchone()
                route = engine.conn.execute(
                    "SELECT travel_minutes FROM routes WHERE from_place_id = ? AND to_place_id = ?",
                    (cur_player["location_id"], item["to_place_id"]),
                ).fetchone()
                open_ok = False
                if dest is not None and route is not None:
                    open_ok, _ = is_place_open(dest, add_duration(cur_time, minutes=int(route["travel_minutes"])))
                if on_duty_at_post:
                    outcomes.append(
                        {
                            "act": "ask",
                            "who": npc_ref,
                            "request": item["request"],
                            "accepted": False,
                            "minutes": actual_minutes,
                            "response": f"{npc_label} declines—they cannot leave their post right now.",
                        }
                    )
                elif trust >= ASK_RELOCATE_MIN_TRUST and npc["ship_id"] is None and dest is not None and route is not None and open_ok:
                    arr_time = add_duration(cur_time, minutes=int(route["travel_minutes"]))
                    override_until = add_duration(arr_time, minutes=30)
                    engine.log.append(
                        sim_time=cur_time,
                        event_type="person_moved",
                        actor_id=npc["id"],
                        location_id=dest["id"],
                        visibility="public",
                        payload={
                            "person_id": npc["id"],
                            "from_place_id": cur_player["location_id"],
                            "to_place_id": dest["id"],
                            "minutes": int(route["travel_minutes"]),
                            "activity": "accompanied",
                        },
                    )
                    engine.log.append(
                        sim_time=cur_time,
                        event_type="person_override_set",
                        actor_id=npc["id"],
                        location_id=dest["id"],
                        visibility="system",
                        payload={
                            "person_id": npc["id"],
                            "location_id": dest["id"],
                            "activity": f"at {dest['name']}",
                            "until": override_until,
                        },
                    )
                    outcomes.append(
                        {
                            "act": "ask",
                            "who": npc_ref,
                            "request": item["request"],
                            "accepted": True,
                            "minutes": actual_minutes,
                            "response": f"{npc_label} agrees and heads to {dest['name']}.",
                        }
                    )
                else:
                    outcomes.append(
                        {
                            "act": "ask",
                            "who": npc_ref,
                            "request": item["request"],
                            "accepted": False,
                            "minutes": actual_minutes,
                            "response": f"{npc_label} turns down the request.",
                        }
                    )
            elif item.get("meet_place_id"):
                # Arranging to meet later reserves a bounded visit subject to live checks, or declines!
                m_place = engine.conn.execute("SELECT * FROM places WHERE id = ?", (item["meet_place_id"],)).fetchone()
                meet_at = add_duration_spec(cur_time, item["meet_in"])
                meet_end = add_duration(meet_at, minutes=30)
                can_reserve, reserve_reason = _can_reserve_appointment(
                    engine.conn,
                    npc,
                    place=m_place,
                    meet_at=meet_at,
                    meet_end=meet_end,
                    npc_label=npc_label,
                )
                if trust >= 0 and can_reserve and m_place is not None:
                    next_num = int(get_meta(engine.conn, "next_promise_num", "1") or "1")
                    prom_id = f"prom-{next_num:04d}"
                    npc_tok = person_ref_token(npc["id"])
                    summary = f"Appointment with {npc_tok} at {m_place['name']}: {item['request']}"
                    engine.log.append(
                        sim_time=cur_time,
                        event_type="promise_created",
                        actor_id=cur_player["id"],
                        location_id=cur_player["location_id"],
                        visibility="public",
                        payload={
                            "promise_id": prom_id,
                            "promiser_id": cur_player["id"],
                            "promisee_id": npc["id"],
                            "summary": summary,
                            "due_at": meet_at,
                        },
                    )
                    engine.log.append(
                        sim_time=cur_time,
                        event_type="attribute_set",
                        actor_id="system",
                        visibility="system",
                        payload={
                            "subject_id": cur_player["id"],
                            "key": f"appointment:{prom_id}",
                            "value": {
                                "appointment_id": prom_id,
                                "with_person_id": npc["id"],
                                "with_name": npc_tok,
                                "place_id": m_place["id"],
                                "place_name": m_place["name"],
                                "meet_at": meet_at,
                                "until": meet_end,
                                "request": item["request"],
                                "status": "scheduled",
                            },
                        },
                    )
                    visit_payload = {
                        "appointment_id": prom_id,
                        "person_id": npc["id"],
                        "person_name": npc_tok,
                        "player_id": cur_player["id"],
                        "player_name": person_ref_token(cur_player["id"]),
                        "place_id": m_place["id"],
                        "place_name": m_place["name"],
                        "until": meet_end,
                        "request": item["request"],
                    }
                    schedule_due_event(
                        engine.log,
                        sim_time=cur_time,
                        due_id=f"appt:{prom_id}:start",
                        due_time=meet_at,
                        priority=PRIORITY_SCHEDULE,
                        kind="appointment_visit_start",
                        payload=visit_payload,
                    )
                    schedule_due_event(
                        engine.log,
                        sim_time=cur_time,
                        due_id=f"appt:{prom_id}:end",
                        due_time=meet_end,
                        priority=PRIORITY_SCHEDULE + 1,
                        kind="appointment_visit_end",
                        payload=visit_payload,
                    )
                    outcomes.append(
                        {
                            "act": "ask",
                            "who": npc_ref,
                            "request": item["request"],
                            "accepted": True,
                            "appointment_id": prom_id,
                            "meet_place": m_place["name"],
                            "meet_at": meet_at,
                            "until": meet_end,
                            "response": f"{npc_label} agrees to meet at {m_place['name']}.",
                        }
                    )
                else:
                    decline_msg = (
                        reserve_reason
                        if trust >= 0 and reserve_reason
                        else f"{npc_label} declines to make an appointment."
                    )
                    outcomes.append(
                        {
                            "act": "ask",
                            "who": npc_ref,
                            "request": item["request"],
                            "accepted": False,
                            "response": decline_msg,
                        }
                    )
            else:
                if trust >= 0:
                    outcomes.append(
                        {
                            "act": "ask",
                            "who": npc_ref,
                            "request": item["request"],
                            "accepted": True,
                            "response": f"{npc_label} agrees.",
                        }
                    )
                else:
                    outcomes.append(
                        {
                            "act": "ask",
                            "who": npc_ref,
                            "request": item["request"],
                            "accepted": False,
                            "response": f"{npc_label} refuses.",
                        }
                    )

        elif verb == "take":
            slug = item["object_slug"]
            st = get_attribute(engine.conn, f"object:{slug}", "state", None)
            if not isinstance(st, dict):
                st = _seed_world_objects(engine.conn).get(slug)
            if not isinstance(st, dict):
                raise RefusalError(f"No such object is here: {item['object_label']}")
            if not st.get("portable", True):
                raise RefusalError(f"'{item['object_label']}' cannot be carried away")
            if st.get("holder_type") == "person":
                if st.get("holder_id") == cur_player["id"]:
                    raise RefusalError(f"You are already carrying '{item['object_label']}'")
                raise RefusalError("Someone else is holding that object")
            if st.get("holder_type") == "place" and st.get("holder_id") != cur_player["location_id"]:
                raise RefusalError("That object is not here")
            if st.get("owner_id") and st.get("owner_id") != cur_player["id"]:
                raise RefusalError(
                    "That belongs to someone else; ask for it or use 'steal' if you mean to take it without permission"
                )
            updated_take = dict(st)
            updated_take["label"] = item["object_label"]
            updated_take["holder_type"] = "person"
            updated_take["holder_id"] = cur_player["id"]
            engine.log.append(
                sim_time=cur_time,
                event_type="attribute_set",
                actor_id=cur_player["id"],
                location_id=cur_player["location_id"],
                visibility="public",
                payload={
                    "subject_id": f"object:{slug}",
                    "key": "state",
                    "value": updated_take,
                },
            )
            outcomes.append({"act": "take", "object": item["object_label"]})

        elif verb == "steal":
            steal_mins = int(item.get("minutes") or STEAL_MINUTES)
            adv_steal = spend_player_hours(
                engine,
                activity="attempt_steal",
                target_time=add_duration(cur_time, minutes=steal_mins),
                through=False,
                stop_on_notices=False,
                reason=f"attempt:{proposal_id}:steal",
                actor_id=cur_player["id"],
                expected_place=cur_player["location_id"],
                allow_aboard_ship=True,
            )
            now_after = engine._current_time()
            actual_minutes = max(0, seconds_between(cur_time, now_after) // 60)
            if adv_steal.get("notices"):
                step_notices.extend(adv_steal["notices"])
            if adv_steal.get("stopped_for_decision") or not adv_steal.get("recheck_ok", True):
                if adv_steal.get("stopped_for_decision"):
                    stopped_for_decision = True
                stop_reason = adv_steal.get("stop_reason") or adv_steal.get("recheck_reason")
                outcomes.append(
                    {
                        "act": "steal",
                        "object": item["object_label"],
                        "stolen": False,
                        "caught": False,
                        "minutes": actual_minutes,
                        "stopped": True,
                    }
                )
                break
            cur_time = now_after
            cur_player = engine.conn.execute("SELECT * FROM people WHERE id = ?", (player["id"],)).fetchone()
            slug = item["object_slug"]
            st = get_attribute(engine.conn, f"object:{slug}", "state", None)
            if not isinstance(st, dict):
                st = _seed_world_objects(engine.conn).get(slug)
            if not isinstance(st, dict):
                raise RefusalError(f"No such object is here: {item['object_label']}")
            if not st.get("portable", True):
                raise RefusalError(f"'{item['object_label']}' cannot be carried away")
            owner_id = st.get("owner_id")
            if not owner_id or owner_id == cur_player["id"]:
                raise RefusalError("That does not belong to someone else; use 'take' instead")
            if st.get("holder_type") == "place" and st.get("holder_id") != cur_player["location_id"]:
                raise RefusalError("That object is not here")

            awake_present = [
                p_row
                for p_row, _loc, act_str in people_at_place(engine.conn, cur_player["location_id"], cur_time)
                if p_row["id"] != cur_player["id"] and _is_person_awake(act_str)
            ]
            awake_ids = {p["id"] for p in awake_present}
            owner_awake_here = owner_id in awake_ids
            noticed_refs = [_person_safe_ref(p, met_ids) for p in awake_present]

            if owner_awake_here:
                # Caught red-handed by the awake owner: theft fails, trust drops, witness trace posted.
                change_trust(
                    engine.conn,
                    engine.log,
                    sim_time=cur_time,
                    npc_id=owner_id,
                    target_id=cur_player["id"],
                    delta=-15,
                    note=f"Caught {person_ref_token(cur_player['id'])} trying to steal {item['object_label']}",
                    location_id=cur_player["location_id"],
                    actor_id=owner_id,
                    visibility="private",
                    source="caught_stealing",
                )
                for bystander in awake_present:
                    if bystander["id"] == owner_id:
                        continue
                    change_trust(
                        engine.conn,
                        engine.log,
                        sim_time=cur_time,
                        npc_id=bystander["id"],
                        target_id=cur_player["id"],
                        delta=-5,
                        note=f"Saw {person_ref_token(cur_player['id'])} try to steal {item['object_label']}",
                        location_id=cur_player["location_id"],
                        actor_id=bystander["id"],
                        visibility="private",
                        source="witnessed_stealing",
                    )
                next_tr = int(get_meta(engine.conn, "next_trace_num", "1") or "1")
                engine.log.append(
                    sim_time=cur_time,
                    event_type="trace_added",
                    actor_id="system",
                    location_id=cur_player["location_id"],
                    visibility="public",
                    payload={
                        "trace_id": f"trace-{next_tr:04d}",
                        "place_id": cur_player["location_id"],
                        "channel": "witness",
                        "visibility": "public",
                        "title": "Caught reaching for someone's property",
                        "summary": f"{person_ref_token(cur_player['id'])} was caught reaching for {item['object_label']} here.",
                        "increment_counter": True,
                    },
                )
                outcomes.append(
                    {
                        "act": "steal",
                        "object": item["object_label"],
                        "stolen": False,
                        "caught": True,
                        "minutes": actual_minutes,
                        "noticed_by": noticed_refs,
                    }
                )
            else:
                # Owner is absent or asleep: object is taken, keeping its original owner_id!
                updated_steal = dict(st)
                updated_steal["label"] = item["object_label"]
                updated_steal["holder_type"] = "person"
                updated_steal["holder_id"] = cur_player["id"]
                engine.log.append(
                    sim_time=cur_time,
                    event_type="attribute_set",
                    actor_id=cur_player["id"],
                    location_id=cur_player["location_id"],
                    visibility="public",
                    payload={
                        "subject_id": f"object:{slug}",
                        "key": "state",
                        "value": updated_steal,
                    },
                )
                if awake_present:
                    for witness in awake_present:
                        change_trust(
                            engine.conn,
                            engine.log,
                            sim_time=cur_time,
                            npc_id=witness["id"],
                            target_id=cur_player["id"],
                            delta=-5,
                            note=f"Witnessed {person_ref_token(cur_player['id'])} taking {item['object_label']}",
                            location_id=cur_player["location_id"],
                            actor_id=witness["id"],
                            visibility="private",
                            source="witnessed_theft",
                        )
                    change_trust(
                        engine.conn,
                        engine.log,
                        sim_time=cur_time,
                        npc_id=owner_id,
                        target_id=cur_player["id"],
                        delta=-10,
                        note=f"Word got back that {person_ref_token(cur_player['id'])} took {item['object_label']}",
                        location_id=cur_player["location_id"],
                        actor_id=owner_id,
                        visibility="private",
                        source="theft_reported",
                    )
                    next_tr = int(get_meta(engine.conn, "next_trace_num", "1") or "1")
                    engine.log.append(
                        sim_time=cur_time,
                        event_type="trace_added",
                        actor_id="system",
                        location_id=cur_player["location_id"],
                        visibility="public",
                        payload={
                            "trace_id": f"trace-{next_tr:04d}",
                            "place_id": cur_player["location_id"],
                            "channel": "witness",
                            "visibility": "public",
                            "title": "Witnessed theft",
                            "summary": f"Witnesses saw {person_ref_token(cur_player['id'])} walk off with {item['object_label']}.",
                            "increment_counter": True,
                        },
                    )
                outcomes.append(
                    {
                        "act": "steal",
                        "object": item["object_label"],
                        "stolen": True,
                        "caught": False,
                        "minutes": actual_minutes,
                        "noticed_by": noticed_refs,
                    }
                )

        elif verb == "leave":
            slug = item["object_slug"]
            st = get_attribute(engine.conn, f"object:{slug}", "state", None)
            if not isinstance(st, dict) or st.get("holder_type") != "person" or st.get("holder_id") != cur_player["id"]:
                raise RefusalError(f"You are not carrying '{item['object_label']}'")
            updated_leave = dict(st)
            updated_leave["label"] = item["object_label"]
            updated_leave["holder_type"] = "place"
            updated_leave["holder_id"] = cur_player["location_id"]
            engine.log.append(
                sim_time=cur_time,
                event_type="attribute_set",
                actor_id=cur_player["id"],
                location_id=cur_player["location_id"],
                visibility="public",
                payload={
                    "subject_id": f"object:{slug}",
                    "key": "state",
                    "value": updated_leave,
                },
            )
            outcomes.append({"act": "leave", "object": item["object_label"], "place": cur_player["location_id"]})

        elif verb == "spend_time":
            target_time = add_duration(cur_time, seconds=int(item["seconds"]))
            adv = spend_player_hours(
                engine,
                activity="attempt_spend_time",
                target_time=target_time,
                through=False,
                stop_on_notices=True,
                reason=f"attempt:{proposal_id}:spend_time",
                actor_id=cur_player["id"],
                expected_place=cur_player["location_id"],
                allow_aboard_ship=True,
                allow_on_salvage=True,
            )
            now_after = engine._current_time()
            actual_minutes = max(0, seconds_between(cur_time, now_after) // 60)
            entry: dict[str, Any] = {
                "act": "spend_time",
                "minutes": actual_minutes,
                "time": now_after,
            }
            if adv.get("notices"):
                step_notices.extend(adv["notices"])
                entry["notices"] = adv["notices"]
            if adv.get("stopped_for_decision") or adv.get("stopped_for_notice") or not adv.get("recheck_ok", True):
                if adv.get("stopped_for_decision"):
                    stopped_for_decision = True
                    entry["stopped_for_decision"] = True
                if adv.get("stopped_for_notice"):
                    stopped_for_notice = True
                    entry["stopped_for_notice"] = True
                stop_reason = adv.get("stop_reason") or adv.get("recheck_reason")
                entry["requested_minutes"] = int(item["minutes"])
                if stop_reason:
                    entry["stop_reason"] = stop_reason
                outcomes.append(entry)
                break
            outcomes.append(entry)

        elif verb == "change_trust":
            step_mins = int(item.get("minutes") or (TRUST_GAIN_MINUTES if int(item["delta"]) > 0 else TRUST_LOSS_MINUTES))
            target_npc_id = str(item["who_person_id"])

            def _recheck_trust_target(t: str) -> None:
                p_cur = engine.conn.execute("SELECT * FROM people WHERE id = ?", (cur_player["id"],)).fetchone()
                n_cur = engine.conn.execute("SELECT * FROM people WHERE id = ?", (target_npc_id,)).fetchone()
                validate_live_interaction(engine.conn, p_cur, n_cur, sim_time=t, verb="interact")

            adv_tr = spend_player_hours(
                engine,
                activity="attempt_change_trust",
                target_time=add_duration(cur_time, minutes=step_mins),
                through=False,
                stop_on_notices=False,
                reason=f"attempt:{proposal_id}:change_trust",
                actor_id=cur_player["id"],
                expected_place=cur_player["location_id"],
                allow_aboard_ship=True,
                on_complete=_recheck_trust_target,
            )
            now_after = engine._current_time()
            actual_minutes = max(0, seconds_between(cur_time, now_after) // 60)
            if adv_tr.get("notices"):
                step_notices.extend(adv_tr["notices"])
            if adv_tr.get("stopped_for_decision") or not adv_tr.get("recheck_ok", True):
                if adv_tr.get("stopped_for_decision"):
                    stopped_for_decision = True
                stop_reason = adv_tr.get("stop_reason") or adv_tr.get("recheck_reason")
                npc_ref_row = engine.conn.execute("SELECT * FROM people WHERE id = ?", (target_npc_id,)).fetchone()
                outcomes.append(
                    {
                        "act": "change_trust",
                        "who": _person_safe_ref(npc_ref_row, met_ids) if npc_ref_row is not None else target_npc_id,
                        "delta": 0,
                        "minutes": actual_minutes,
                        "stopped": True,
                    }
                )
                break
            cur_time = now_after
            cur_player = engine.conn.execute("SELECT * FROM people WHERE id = ?", (player["id"],)).fetchone()
            npc = engine.conn.execute("SELECT * FROM people WHERE id = ?", (item["who_person_id"],)).fetchone()
            validate_live_interaction(engine.conn, cur_player, npc, sim_time=cur_time, verb="interact")

            requested_delta = int(item.get("requested_delta", item["delta"]))
            reason_text = str(item.get("note") or "").strip()
            norm_reason = str(item.get("norm_reason") or _normalize_trust_reason(reason_text))
            if requested_delta > 0:
                rel_row = engine.conn.execute(
                    "SELECT trust FROM relationships WHERE person_id = ? AND target_id = ?",
                    (npc["id"], cur_player["id"]),
                ).fetchone()
                cur_trust = int(rel_row["trust"]) if rel_row is not None else 0
                if cur_trust <= TRUST_HOSTILE_THRESHOLD and not item.get("tangible_gesture"):
                    raise RefusalError(
                        "They are too hostile to warm up from words alone; make amends through concrete actions"
                    )
                day = cur_time[:10]
                day_key = f"improvise_trust_day:{cur_player['id']}:{day}"
                raw_day = get_attribute(engine.conn, npc["id"], day_key, None)
                day_rec = (
                    {
                        "count": int(raw_day.get("count", 0)),
                        "gained": int(raw_day.get("gained", 0)),
                        "reasons": [str(r) for r in (raw_day.get("reasons") or [])],
                    }
                    if isinstance(raw_day, dict)
                    else {"count": 0, "gained": 0, "reasons": []}
                )
                if norm_reason in day_rec["reasons"]:
                    raise RefusalError(
                        "You already used that reason with this person today; earn trust through a different action or come back another day"
                    )
                if day_rec["count"] >= len(TRUST_GAIN_DIMINISHING_CAPS) or day_rec["gained"] >= MAX_DAILY_TRUST_GAIN_PER_PERSON:
                    raise RefusalError(
                        "You have already built as much rapport with this person today as they will accept; "
                        "come back another day or earn trust through actions"
                    )
                dim_cap = TRUST_GAIN_DIMINISHING_CAPS[day_rec["count"]]
                remaining = MAX_DAILY_TRUST_GAIN_PER_PERSON - day_rec["gained"]
                from methuselah.friendship import DAILY_TRUST_GAIN_CAP, daily_trust_gained

                global_remaining = max(
                    0,
                    DAILY_TRUST_GAIN_CAP
                    - daily_trust_gained(engine.conn, str(npc["id"]), str(cur_player["id"]), cur_time[:10]),
                )
                applied_delta = min(requested_delta, dim_cap, remaining, global_remaining)
                if applied_delta <= 0:
                    raise RefusalError(
                        "You have already built as much rapport with this person today as they will accept; "
                        "come back another day or earn trust through actions"
                    )
                day_rec["count"] += 1
                day_rec["gained"] += applied_delta
                day_rec["reasons"].append(norm_reason)
                engine.log.append(
                    sim_time=cur_time,
                    event_type="attribute_set",
                    actor_id="system",
                    location_id=cur_player["location_id"],
                    visibility="system",
                    payload={
                        "subject_id": npc["id"],
                        "key": day_key,
                        "value": day_rec,
                    },
                )
            else:
                applied_delta = requested_delta

            change_trust(
                engine.conn,
                engine.log,
                sim_time=cur_time,
                npc_id=str(npc["id"]),
                target_id=str(cur_player["id"]),
                delta=applied_delta,
                note=reason_text,
                location_id=cur_player["location_id"],
                actor_id=str(npc["id"]),
                visibility="private",
                source="attempt_trust",
            )
            outcomes.append(
                {
                    "act": "change_trust",
                    "who": _person_safe_ref(npc, met_ids),
                    "delta": applied_delta,
                    "minutes": actual_minutes,
                    "reason": reason_text,
                }
            )

        elif verb in ("damage", "repair"):
            subj_id = item["subject_id"]
            key = item["key"]
            mn = float(item["min"])
            mx = float(item["max"])
            sign = int(item["sign"])
            if item.get("paid_repair"):
                repair_mins = int(item["repair_minutes"])
                declared_price = int(item["repair_price"])
                fitter_id = str(item["fitter_id"])
                repaired_flag = item.get("repaired_flag_key")
                seal_label = str(item.get("seal_label") or "seal")
                yard_id = item.get("yard_id")

                def _recheck_paid_repair(_t: str) -> None:
                    s_row = engine.conn.execute("SELECT * FROM ships WHERE id = ?", (subj_id,)).fetchone()
                    if s_row is None or s_row["status"] != "berthed" or s_row["berth_place_id"] != cur_player["location_id"]:
                        raise RefusalError("The ship is no longer berthed here to finish the repair.")
                    if repaired_flag and bool(get_attribute(engine.conn, subj_id, repaired_flag, False)):
                        raise RefusalError("That fault has already been repaired.")
                    f_row = engine.conn.execute("SELECT status FROM people WHERE id = ?", (fitter_id,)).fetchone()
                    if f_row is None or f_row["status"] != "alive":
                        raise RefusalError("The yard fitter is no longer available to finish the repair.")
                    if account_balance(engine.conn, cur_player["id"]) < declared_price:
                        raise RefusalError("Insufficient funds to complete the declared repair.")

                adv_rep = spend_player_hours(
                    engine,
                    activity="attempt_repair",
                    target_time=add_duration(cur_time, minutes=repair_mins),
                    through=False,
                    stop_on_notices=False,
                    reason=f"attempt:{proposal_id}:repair",
                    actor_id=cur_player["id"],
                    expected_place=cur_player["location_id"],
                    on_complete=_recheck_paid_repair,
                )
                now_after = engine._current_time()
                actual_minutes = max(0, seconds_between(cur_time, now_after) // 60)
                if adv_rep.get("notices"):
                    step_notices.extend(adv_rep["notices"])
                if adv_rep.get("stopped_for_decision") or not adv_rep.get("recheck_ok", True):
                    if adv_rep.get("stopped_for_decision"):
                        stopped_for_decision = True
                    stop_reason = adv_rep.get("stop_reason") or adv_rep.get("recheck_reason")
                    outcomes.append(
                        {
                            "act": "repair",
                            "target": item["display_name"],
                            "key": key,
                            "status": "interrupted",
                            "minutes": actual_minutes,
                        }
                    )
                    break

                cur_time = now_after
                cur_player = engine.conn.execute("SELECT * FROM people WHERE id = ?", (player["id"],)).fetchone()
                pay_or_charge(
                    engine.conn,
                    engine.log,
                    sim_time=cur_time,
                    from_account=cur_player["id"],
                    to_account=fitter_id,
                    amount=declared_price,
                    description=f"Payment for replacement of {seal_label} on {item['display_name']}.",
                    entry_type="payment",
                    actor_id=cur_player["id"],
                    location_id=cur_player["location_id"],
                )
                if repaired_flag:
                    engine.log.append(
                        sim_time=cur_time,
                        event_type="attribute_set",
                        actor_id=cur_player["id"],
                        location_id=cur_player["location_id"],
                        visibility="public",
                        payload={"subject_id": subj_id, "key": repaired_flag, "value": True},
                    )
                engine.log.append(
                    sim_time=cur_time,
                    event_type="attribute_set",
                    actor_id=cur_player["id"],
                    location_id=cur_player["location_id"],
                    visibility="public",
                    payload={"subject_id": subj_id, "key": key, "value": mn},
                )
                next_tr = int(get_meta(engine.conn, "next_trace_num", "1") or "1")
                engine.log.append(
                    sim_time=cur_time,
                    event_type="trace_added",
                    actor_id="system",
                    location_id=yard_id or cur_player["location_id"],
                    visibility="public",
                    payload={
                        "trace_id": f"trace-{next_tr:04d}",
                        "place_id": yard_id or cur_player["location_id"],
                        "channel": "yard",
                        "visibility": "public",
                        "title": "Fitted replacement seal completed",
                        "summary": f"{person_ref_token(fitter_id)} completed fitting a replacement {seal_label} on {item['display_name']}.",
                        "increment_counter": True,
                    },
                )
                outcomes.append(
                    {
                        "act": "repair",
                        "target": item["display_name"],
                        "key": key,
                        "status": "repaired",
                        "paid": declared_price,
                        "minutes": actual_minutes,
                    }
                )
            else:
                work_mins = int(item.get("minutes") or PHYSICAL_WORK_MINUTES)
                adv_phys = spend_player_hours(
                    engine,
                    activity=f"attempt_{verb}",
                    target_time=add_duration(cur_time, minutes=work_mins),
                    through=False,
                    stop_on_notices=False,
                    reason=f"attempt:{proposal_id}:{verb}",
                    actor_id=cur_player["id"],
                    expected_place=cur_player["location_id"],
                    allow_aboard_ship=True,
                )
                now_after = engine._current_time()
                actual_minutes = max(0, seconds_between(cur_time, now_after) // 60)
                if adv_phys.get("notices"):
                    step_notices.extend(adv_phys["notices"])
                if adv_phys.get("stopped_for_decision") or not adv_phys.get("recheck_ok", True):
                    if adv_phys.get("stopped_for_decision"):
                        stopped_for_decision = True
                    stop_reason = adv_phys.get("stop_reason") or adv_phys.get("recheck_reason")
                    outcomes.append(
                        {
                            "act": verb,
                            "target": item["display_name"],
                            "key": key,
                            "status": "interrupted",
                            "minutes": actual_minutes,
                        }
                    )
                    break
                cur_time = now_after
                cur_player = engine.conn.execute("SELECT * FROM people WHERE id = ?", (player["id"],)).fetchone()
                default_v = DECLARED_PHYSICAL_RANGES[key][2] if key in DECLARED_PHYSICAL_RANGES else mn
                cur_val = get_attribute(engine.conn, subj_id, key, default_v)
                if isinstance(cur_val, bool) or not isinstance(cur_val, (int, float)):
                    raise RefusalError(f"Attribute '{key}' is not a numeric physical value")
                new_val = round(float(cur_val) + sign * float(item["amount"]), 6)
                if new_val < mn or new_val > mx:
                    raise RefusalError("That change is outside the physical limits for this item.")
                engine.log.append(
                    sim_time=cur_time,
                    event_type="attribute_set",
                    actor_id=cur_player["id"],
                    location_id=cur_player["location_id"],
                    visibility="public",
                    payload={"subject_id": subj_id, "key": key, "value": new_val},
                )
                if verb == "damage" and item.get("repaired_flag_key") and new_val > mn:
                    engine.log.append(
                        sim_time=cur_time,
                        event_type="attribute_set",
                        actor_id=cur_player["id"],
                        location_id=cur_player["location_id"],
                        visibility="public",
                        payload={"subject_id": subj_id, "key": item["repaired_flag_key"], "value": False},
                    )
                outcomes.append(
                    {
                        "act": verb,
                        "target": item["display_name"],
                        "key": key,
                        "status": "damaged" if verb == "damage" else "repaired",
                        "minutes": actual_minutes,
                    }
                )

        elif verb == "hurt":
            target = engine.conn.execute("SELECT * FROM people WHERE id = ?", (item["who_person_id"],)).fetchone()
            if target is None or target["status"] != "alive":
                raise RefusalError("Target is not alive")
            if target["id"] != cur_player["id"]:
                validate_live_interaction(engine.conn, cur_player, target, sim_time=cur_time, verb="hurt")
            raw_hp = get_attribute(engine.conn, target["id"], "health", 100)
            cur_hp = int(raw_hp) if isinstance(raw_hp, (int, float)) else 100
            new_hp = cur_hp - int(item["delta"])
            if new_hp <= 0:
                if not bound_deadly or target["id"] not in bound_fatal_targets:
                    raise RefusalError(
                        "This injury has become deadly since it was proposed without a deadly warning; "
                        "propose it again to review the deadly warning and confirm"
                    )
                person_dies(
                    engine.conn,
                    engine.log,
                    sim_time=cur_time,
                    person_id=target["id"],
                    cause=item["cause"],
                    official_cause=item.get("official_cause"),
                )
                notice: dict[str, Any] = {
                    "person": target["name"],
                    "died_at": cur_time,
                }
                if item.get("official_cause"):
                    notice["official_cause"] = item["official_cause"]
                death_notice = notice
                outcomes.append({"act": "hurt", "fatal": True, **notice})
            else:
                engine.log.append(
                    sim_time=cur_time,
                    event_type="attribute_set",
                    actor_id=cur_player["id"],
                    location_id=cur_player["location_id"],
                    visibility="public",
                    payload={"subject_id": target["id"], "key": "health", "value": new_hp},
                )
                engine.log.append(
                    sim_time=cur_time,
                    event_type="attribute_set",
                    actor_id=cur_player["id"],
                    location_id=cur_player["location_id"],
                    visibility="public",
                    payload={"subject_id": target["id"], "key": "last_injury", "value": item["cause"]},
                )
                who_ref = target["id"] if target["id"] == cur_player["id"] else _person_safe_ref(target, met_ids)
                outcomes.append({"act": "hurt", "who": who_ref, "health": new_hp, "cause": item["cause"]})

        elif verb == "die":
            target = engine.conn.execute("SELECT * FROM people WHERE id = ?", (item["who_person_id"],)).fetchone()
            if target is None or target["status"] == "dead":
                raise RefusalError("Person is already dead")
            if target["id"] != cur_player["id"]:
                validate_live_interaction(engine.conn, cur_player, target, sim_time=cur_time, verb="kill")
            person_dies(
                engine.conn,
                engine.log,
                sim_time=cur_time,
                person_id=target["id"],
                cause=item["cause"],
                official_cause=item.get("official_cause"),
            )
            # Return ONLY the public death notice (never unofficial cause or private estate balance!)
            notice: dict[str, Any] = {
                "person": target["name"],
                "died_at": cur_time,
            }
            if item.get("official_cause"):
                notice["official_cause"] = item["official_cause"]
            death_notice = notice
            outcomes.append({"act": "die", **notice})

        # Let world situations react naturally after each step
        evaluate_all_situations_resolutions(engine.conn, engine.log, sim_time=engine._current_time())

    res: dict[str, Any] = {
        "improvised": True,
        "text": params["text"],
        "acts": outcomes,
    }
    if death_notice is not None:
        res["death"] = death_notice
    if stopped_for_decision:
        res["stopped_for_decision"] = True
    if stopped_for_notice:
        res["stopped_for_notice"] = True
    if stop_reason:
        res["stop_reason"] = stop_reason
    if step_notices:
        res["notices"] = step_notices
    return res


def close_appointment_promise(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    prom_id: str,
    player_id: str | None = None,
    status: str,
    note: str = "",
    actor_id: str = "system",
    cancel_reason: str | None = None,
    meta_updates: dict[str, Any] | None = None,
) -> bool:
    """Close a promise and release any attached appointment timers, overrides, and metadata.

    Single unified closure handler called by manual `promise keep`/`promise break`,
    `fire_appointment_visit`, and `release_appointments_and_promises_for_person`.
    """
    changed = False
    if not prom_id:
        return False

    # 1. Always cancel any pending appointment start/end due events for this promise.
    cancelled_ids = cancel_pending_by_prefix(
        conn,
        event_log,
        sim_time=sim_time,
        prefix=f"appt:{prom_id}:",
        reason=cancel_reason or f"appointment_{status}",
    )
    if cancelled_ids:
        changed = True

    # 2. Locate and update any `appointment:<prom_id>` attribute, releasing any active guest override.
    attr_subject = player_id
    existing_meta = get_attribute(conn, attr_subject, f"appointment:{prom_id}", None) if attr_subject else None
    if not isinstance(existing_meta, dict):
        attr_row = conn.execute(
            "SELECT subject_id, value_json FROM attributes WHERE key = ? LIMIT 1",
            (f"appointment:{prom_id}",),
        ).fetchone()
        if attr_row is not None:
            attr_subject = str(attr_row["subject_id"])
            try:
                existing_meta = json.loads(attr_row["value_json"])
            except (ValueError, TypeError):
                existing_meta = None

    if isinstance(existing_meta, dict) and attr_subject:
        guest_id = str(existing_meta.get("with_person_id") or "")
        until = str(existing_meta.get("until") or "")
        place_id = str(existing_meta.get("place_id") or "")
        if guest_id and until:
            guest_row = conn.execute(
                "SELECT status, override_until FROM people WHERE id = ?",
                (guest_id,),
            ).fetchone()
            if guest_row is not None and guest_row["status"] == "alive" and guest_row["override_until"] == until:
                event_log.append(
                    sim_time=sim_time,
                    event_type="person_override_cleared",
                    actor_id=guest_id,
                    location_id=place_id,
                    visibility="system",
                    payload={"person_id": guest_id},
                )
        meta = dict(existing_meta)
        meta["status"] = status
        if note:
            meta["reason"] = note
        if meta_updates:
            meta.update(meta_updates)
        event_log.append(
            sim_time=sim_time,
            event_type="attribute_set",
            actor_id="system",
            visibility="system",
            payload={"subject_id": attr_subject, "key": f"appointment:{prom_id}", "value": meta},
        )
        changed = True

    # 3. Resolve the promise row itself if still open.
    prom_row = conn.execute("SELECT status FROM promises WHERE id = ?", (prom_id,)).fetchone()
    if prom_row is not None and prom_row["status"] == "open":
        event_log.append(
            sim_time=sim_time,
            event_type="promise_resolved",
            actor_id=actor_id,
            visibility="public",
            payload={"promise_id": prom_id, "status": status, "note": note},
        )
        changed = True
    return changed


_close_appointment_promise = close_appointment_promise


def release_appointments_and_promises_for_person(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    transition: str,
    sim_time: str,
    reason: str = "",
) -> dict[str, Any]:
    """Shared transition handler for appointments, promises, and personal appointment due events.

    Called by `methuselah/transitions.py` whenever a person transitions through:
      - `died` / `missing`: cancel all pending appointments involving person_id (as resident or
        inviter), clear any active meeting override on the other party, and resolve all open
        promises involving person_id so no dead/missing person holds an open claim.
      - `boarded`: cancel pending station appointments involving person_id (as resident or inviter)
        and mark them missed while leaving non-appointment promises intact.
      - `became_player`: cancel pending NPC-autopilot appointments where person_id is the invited
        resident so the newly player-controlled character is never moved behind the player's back.
    """
    t_norm = transition.strip().lower()
    person_tok = person_ref_token(person_id)
    default_notes = {
        "died": f"{person_tok} died.",
        "missing": f"{person_tok} went missing.",
        "boarded": f"{person_tok} departed aboard ship.",
        "became_player": f"{person_tok} is now player-controlled.",
    }
    note = (reason or "").strip() or default_notes.get(t_norm, f"{person_tok} is no longer available.")

    cancelled_due_ids: list[str] = []
    closed_promises: list[str] = []

    if t_norm not in ("died", "missing", "boarded", "became_player"):
        return {"cancelled_due_events": cancelled_due_ids, "closed_promises": closed_promises}

    # 1. Inspect every pending appointment due event involving person_id.
    appt_rows = conn.execute(
        """
        SELECT id, kind, payload_json FROM due_events
        WHERE status = 'pending' AND kind IN ('appointment_visit_start', 'appointment_visit_end')
        ORDER BY due_time ASC, priority ASC, id ASC
        """
    ).fetchall()

    affected_appts: dict[str, dict[str, Any]] = {}
    for row in appt_rows:
        try:
            p = json.loads(row["payload_json"])
        except (ValueError, TypeError):
            continue
        if not isinstance(p, dict):
            continue
        invited_id = str(p.get("person_id") or "")
        inviter_id = str(p.get("player_id") or "")
        if t_norm == "became_player":
            matches = invited_id == person_id
        else:
            matches = invited_id == person_id or inviter_id == person_id
        if not matches:
            continue

        cancel_due_event(event_log, sim_time=sim_time, due_id=row["id"], reason=f"person_{t_norm}")
        cancelled_due_ids.append(str(row["id"]))

        prom_id = str(p.get("appointment_id") or "")
        if prom_id and prom_id not in affected_appts:
            affected_appts[prom_id] = p

    appt_status = "missed" if t_norm == "boarded" else "cancelled"
    for prom_id, p in affected_appts.items():
        inviter_id = str(p.get("player_id") or "")
        invited_id = str(p.get("person_id") or "")
        until = str(p.get("until") or "")
        place_id = str(p.get("place_id") or "")

        # If the invited resident was already waiting at the meeting place under this appointment's
        # override, release them cleanly so they don't stay waiting for a dead/departed player.
        if invited_id and until:
            inv_row = conn.execute("SELECT status, override_until FROM people WHERE id = ?", (invited_id,)).fetchone()
            if inv_row is not None and inv_row["status"] == "alive" and inv_row["override_until"] == until:
                event_log.append(
                    sim_time=sim_time,
                    event_type="person_override_cleared",
                    actor_id=invited_id,
                    location_id=place_id,
                    visibility="system",
                    payload={"person_id": invited_id},
                )

        if _close_appointment_promise(
            conn,
            event_log,
            sim_time=sim_time,
            prom_id=prom_id,
            player_id=inviter_id,
            status=appt_status,
            note=note,
        ):
            closed_promises.append(prom_id)

    # 2. For died/missing, close EVERY remaining open promise or appointment involving person_id
    #    (as promiser or promisee) and cancel any leftover personal schedule/shift events.
    if t_norm in ("died", "missing"):
        open_proms = conn.execute(
            """
            SELECT id, promiser_id FROM promises
            WHERE status = 'open' AND (promiser_id = ? OR promisee_id = ?)
            ORDER BY created_event_seq ASC
            """,
            (person_id, person_id),
        ).fetchall()
        for pr in open_proms:
            pid_str = str(pr["id"])
            if _close_appointment_promise(
                conn,
                event_log,
                sim_time=sim_time,
                prom_id=pid_str,
                player_id=str(pr["promiser_id"]),
                status="cancelled",
                note=note,
            ):
                if pid_str not in closed_promises:
                    closed_promises.append(pid_str)

    return {"cancelled_due_events": cancelled_due_ids, "closed_promises": closed_promises}


def fire_appointment_visit(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    payload: dict[str, Any],
    is_end: bool = False,
    notices_out: list[dict[str, Any]] | None = None,
) -> bool:
    """Start or end a bounded resident visit for an accepted appointment, subject to live checks."""
    pid = str(payload.get("person_id") or "")
    place_id = str(payload.get("place_id") or "")
    place_name = str(payload.get("place_name") or place_id)
    until = str(payload.get("until") or "")
    prom_id = str(payload.get("appointment_id") or "")
    player_id = str(payload.get("player_id") or get_meta(conn, "player_id", "kash") or "kash")
    player_name = str(payload.get("player_name") or player_id)
    req_text = str(payload.get("request") or "meeting")

    person = conn.execute("SELECT * FROM people WHERE id = ?", (pid,)).fetchone()
    if is_end:
        cleared = False
        if person is not None and person["override_until"] == until:
            event_log.append(
                sim_time=sim_time,
                event_type="person_override_cleared",
                actor_id=pid,
                location_id=place_id,
                visibility="system",
                payload={"person_id": pid},
            )
            cleared = True
        # Always close the appointment promise and attribute when the bounded window ends (Finding 9).
        if prom_id:
            existing_meta = get_attribute(conn, player_id, f"appointment:{prom_id}", None)
            prev_status = existing_meta.get("status") if isinstance(existing_meta, dict) else None
            prom_row = conn.execute("SELECT status FROM promises WHERE id = ?", (prom_id,)).fetchone()
            inviter_end = conn.execute("SELECT status, location_id FROM people WHERE id = ?", (player_id,)).fetchone()
            player_showed = bool(
                (isinstance(existing_meta, dict) and existing_meta.get("player_present_at_start"))
                or (inviter_end is not None and inviter_end["location_id"] == place_id)
            )
            was_missed = bool(
                prom_row is not None
                and prom_row["status"] == "open"
                and prev_status == "arrived"
                and not player_showed
                and inviter_end is not None
                and inviter_end["status"] == "alive"
                and person is not None
                and person["status"] == "alive"
            )
            if was_missed:
                from methuselah.appointments import on_appointment_missed
                words = str((existing_meta or {}).get("promised_words") or req_text)
                meet_at = str((existing_meta or {}).get("meet_at") or sim_time)
                on_appointment_missed(
                    conn,
                    event_log,
                    prom_id=prom_id,
                    player_id=player_id,
                    npc_id=pid,
                    place_id=place_id,
                    place_name=place_name,
                    meet_at=meet_at,
                    promised_words=words,
                    sim_time=sim_time,
                    notices_out=notices_out,
                )
                end_status = "missed"
            else:
                end_status = "completed" if prev_status == "arrived" else "ended"
            _close_appointment_promise(
                conn,
                event_log,
                sim_time=sim_time,
                prom_id=prom_id,
                player_id=player_id,
                status=end_status,
                note=f"Missed promised hour at {place_name}." if was_missed else f"Meeting window at {place_name} ended.",
            )
        return cleared

    person_tok = person_ref_token(pid)
    player_tok = person_ref_token(player_id)
    inviter = conn.execute("SELECT * FROM people WHERE id = ?", (player_id,)).fetchone()

    missed_reason: str | None = None
    cancel_status = "missed"
    if inviter is None or inviter["status"] != "alive":
        missed_reason = f"{player_tok} died before the scheduled meeting at {place_name}."
        cancel_status = "cancelled"
    elif inviter["ship_id"] is not None:
        missed_reason = f"{player_tok} is underway aboard ship and missed the meeting at {place_name}."
    elif person is None or person["status"] != "alive":
        missed_reason = f"{person_tok} died before the scheduled meeting at {place_name}."
    elif person["is_player"]:
        missed_reason = f"{person_tok} is no longer available as a guest for the scheduled meeting."
        cancel_status = "cancelled"
    elif person["ship_id"] is not None:
        missed_reason = f"{person_tok} is underway aboard ship and missed the meeting at {place_name}."
    else:
        place_row = conn.execute("SELECT * FROM places WHERE id = ?", (place_id,)).fetchone()
        if place_row is None:
            missed_reason = f"{place_name} was unavailable for the meeting with {person_tok}."
        else:
            open_ok, _ = is_place_open(place_row, sim_time)
            if not open_ok:
                missed_reason = f"{place_name} was closed for the meeting with {person_tok}."

    existing_meta = get_attribute(conn, player_id, f"appointment:{prom_id}", None)
    meta = dict(existing_meta) if isinstance(existing_meta, dict) else {
        "appointment_id": prom_id,
        "with_person_id": pid,
        "with_name": person_tok,
        "place_id": place_id,
        "place_name": place_name,
        "meet_at": sim_time,
        "until": until,
        "request": req_text,
    }

    if missed_reason is not None:
        # Close appointment promise & cancel paired end-of-window event through the shared handler.
        if prom_id:
            if not isinstance(existing_meta, dict):
                event_log.append(
                    sim_time=sim_time,
                    event_type="attribute_set",
                    actor_id="system",
                    visibility="system",
                    payload={"subject_id": player_id, "key": f"appointment:{prom_id}", "value": meta},
                )
            close_appointment_promise(
                conn,
                event_log,
                sim_time=sim_time,
                prom_id=prom_id,
                player_id=player_id,
                status=cancel_status,
                note=missed_reason,
                cancel_reason=f"appointment_{cancel_status}",
            )
        if inviter is not None and inviter["status"] == "alive":
            event_log.append(
                sim_time=sim_time,
                event_type="notice_observed",
                actor_id=player_id,
                location_id=place_id,
                visibility="public",
                payload={"text": missed_reason, "appointment_id": prom_id},
            )
            if notices_out is not None and inviter["location_id"] == place_id:
                notices_out.append({"time": sim_time, "place": place_id, "text": missed_reason})
        return False

    # Live checks passed: place the resident at the meeting place for the bounded window [sim_time, until].
    event_log.append(
        sim_time=sim_time,
        event_type="person_override_set",
        actor_id=pid,
        location_id=place_id,
        visibility="public",
        payload={
            "person_id": pid,
            "location_id": place_id,
            "activity": f"Meeting {player_tok} ({req_text})",
            "until": until,
        },
    )
    meta["status"] = "arrived"
    if inviter is not None and inviter["status"] == "alive" and inviter["location_id"] == place_id:
        meta["player_present_at_start"] = True
    if prom_id:
        event_log.append(
            sim_time=sim_time,
            event_type="attribute_set",
            actor_id="system",
            visibility="system",
            payload={"subject_id": player_id, "key": f"appointment:{prom_id}", "value": meta},
        )
    if inviter is not None and inviter["status"] == "alive" and inviter["location_id"] == place_id:
        arr_text = f"{person_tok} arrived at {place_name} for your scheduled meeting."
        event_log.append(
            sim_time=sim_time,
            event_type="notice_observed",
            actor_id=player_id,
            location_id=place_id,
            visibility="public",
            payload={"text": arr_text, "appointment_id": prom_id},
        )
        if notices_out is not None:
            notices_out.append({"time": sim_time, "place": place_id, "text": arr_text})
    return True


def verify_appointments_promises_and_queue(conn: sqlite3.Connection) -> list[str]:
    """Verify Twelfth additions Part 3 invariants for appointments, promises, and pending events.

    Checks:
      1. Nobody dead or missing holds an open appointment or open promise.
      2. No open appointment stays open past its bounded window, and every open appointment
         matches its pending queue events (and no closed appointment leaves pending queue events).
      3. Nobody dead or missing has a pending personal due event (`schedule`, `bunk_night_tick`,
         `job_shift_complete`, `appointment_visit_start`, `appointment_visit_end`), and no
         pending `appointment_visit_start` summons the current player.
      4. No pending due event is strictly overdue (`due_time < current_time`).
    """
    errors: list[str] = []
    now = get_meta(conn, "current_time") or ""

    people_rows = {
        str(r["id"]): (str(r["status"]), bool(r["is_player"]))
        for r in conn.execute("SELECT id, status, is_player FROM people").fetchall()
    }

    # 1. Open promises: neither promiser nor promisee may be dead or missing.
    open_promises: dict[str, sqlite3.Row] = {}
    for pr in conn.execute("SELECT id, promiser_id, promisee_id, status FROM promises").fetchall():
        pid = str(pr["id"])
        if pr["status"] != "open":
            continue
        open_promises[pid] = pr
        for role_label, who in (("promiser", str(pr["promiser_id"])), ("promisee", str(pr["promisee_id"]))):
            st_info = people_rows.get(who)
            if st_info is not None and st_info[0] in ("dead", "missing"):
                errors.append(
                    f"Open promise '{pid}' references {st_info[0]} {role_label} '{who}'"
                )

    # Collect pending due events once for cross-checking.
    pending_due_rows = conn.execute(
        "SELECT id, due_time, kind, payload_json, needs_player_decision FROM due_events WHERE status = 'pending'"
    ).fetchall()
    pending_due_ids = {str(r["id"]) for r in pending_due_rows}

    # 2. Appointment metadata consistency vs promises and pending due events.
    for attr in conn.execute(
        "SELECT subject_id, key, value_json FROM attributes WHERE key LIKE 'appointment:%'"
    ).fetchall():
        try:
            meta = json.loads(attr["value_json"])
        except (ValueError, TypeError):
            errors.append(f"Corrupt appointment metadata for {attr['key']}")
            continue
        if not isinstance(meta, dict):
            continue
        prom_id = str(meta.get("appointment_id") or str(attr["key"]).split(":", 1)[1])
        until = str(meta.get("until") or "")
        st = str(meta.get("status") or "")
        is_open = prom_id in open_promises
        start_due_id = f"appt:{prom_id}:start"
        end_due_id = f"appt:{prom_id}:end"

        if is_open:
            if until and now and now >= until:
                errors.append(
                    f"Appointment '{prom_id}' is still open past its end time {until} (now={now})"
                )
            if st == "scheduled" and start_due_id not in pending_due_ids:
                errors.append(
                    f"Scheduled open appointment '{prom_id}' is missing pending due event '{start_due_id}'"
                )
            if st == "arrived" and end_due_id not in pending_due_ids:
                errors.append(
                    f"Active appointment '{prom_id}' is missing pending end due event '{end_due_id}'"
                )
        else:
            if start_due_id in pending_due_ids:
                errors.append(
                    f"Closed appointment '{prom_id}' still has pending start due event '{start_due_id}'"
                )
            if end_due_id in pending_due_ids:
                errors.append(
                    f"Closed appointment '{prom_id}' still has pending end due event '{end_due_id}'"
                )

    # 3 & 4. Pending due events: overdue check + dead/missing personal event checks.
    personal_kinds = {
        "schedule",
        "bunk_night_tick",
        "job_shift_complete",
        "appointment_visit_start",
        "appointment_visit_end",
    }
    for row in pending_due_rows:
        due_id = str(row["id"])
        due_time = str(row["due_time"])
        kind = str(row["kind"])

        if now and due_time < now:
            errors.append(
                f"Overdue pending due event '{due_id}' ({kind}) due at {due_time} < current_time {now}"
            )

        if kind not in personal_kinds:
            continue
        try:
            payload = json.loads(row["payload_json"])
        except (ValueError, TypeError):
            errors.append(f"Pending due event '{due_id}' ({kind}) has invalid JSON payload")
            continue
        if not isinstance(payload, dict):
            continue

        pid = str(payload.get("person_id") or "")
        if pid:
            p_info = people_rows.get(pid)
            if p_info is not None and p_info[0] in ("dead", "missing"):
                errors.append(
                    f"Pending personal due event '{due_id}' ({kind}) references {p_info[0]} person '{pid}'"
                )
            if kind == "appointment_visit_start" and p_info is not None and p_info[1]:
                errors.append(
                    f"Pending appointment '{due_id}' attempts to summon current player '{pid}'"
                )

        if kind in ("appointment_visit_start", "appointment_visit_end"):
            inviter_id = str(payload.get("player_id") or "")
            if inviter_id:
                inv_info = people_rows.get(inviter_id)
                if inv_info is not None and inv_info[0] in ("dead", "missing"):
                    errors.append(
                        f"Pending appointment '{due_id}' ({kind}) references {inv_info[0]} inviter '{inviter_id}'"
                    )
            prom_id = str(payload.get("appointment_id") or "")
            if prom_id and prom_id not in open_promises:
                errors.append(
                    f"Orphaned pending appointment due event '{due_id}' for non-open promise '{prom_id}'"
                )

    return errors


# ---------- Heir Reactions & Acceptance (Tenth additions) ----------


def lookup_named_heir_reaction(
    conn: sqlite3.Connection,
    *,
    player_id: str,
    heir_id: str,
) -> dict[str, Any]:
    """Read a resident's `reactions.named_heir` entry from the save's frozen content bundle."""
    from methuselah.passersby import is_promoted_passerby
    if is_promoted_passerby(conn, heir_id):
        return {
            "accepts": False,
            "trust_delta": 0,
            "says": "We only trade quiet hours on the stoop—keep my name off the registry paper.",
        }
    rel = conn.execute(
        "SELECT trust FROM relationships WHERE person_id = ? AND target_id = ?",
        (heir_id, player_id),
    ).fetchone()
    current_trust = int(rel["trust"]) if rel is not None else 0

    raw_bundle = get_meta(conn, "content_bundle_json")
    reaction: dict[str, Any] | None = None
    if raw_bundle:
        try:
            bundle = json.loads(raw_bundle)
            for p in bundle.get("people", []):
                if p.get("id") == heir_id:
                    cand = (p.get("reactions") or {}).get("named_heir")
                    if isinstance(cand, dict):
                        reaction = cand
                    break
        except (ValueError, TypeError):
            reaction = None

    if reaction is not None:
        accepts = bool(reaction.get("accepts", True))
        trust_delta = int(reaction.get("trust_delta", 0))
        says = str(reaction.get("says", "")).strip()
        if current_trust <= -15 and accepts:
            accepts = False
            trust_delta = min(trust_delta, -5)
            says = "After how you've treated me, keep my name off your estate."
        if not says:
            says = (
                "I'll accept the responsibility, though I'd rather see you keep living."
                if accepts
                else "No—find someone else to put on your registry paper."
            )
        return {"accepts": accepts, "trust_delta": trust_delta, "says": says}

    # Fallback for minimal/fixture content without VOCABULARY v8 reactions
    accepts = current_trust >= 0
    return {
        "accepts": accepts,
        "trust_delta": 5 if accepts else -5,
        "says": (
            "I'll take the responsibility if it comes to that."
            if accepts
            else "I won't take on your estate. Name someone else."
        ),
    }


def confirm_heir_name(
    engine: Engine,
    *,
    player: sqlite3.Row,
    heir: sqlite3.Row,
    registered: bool,
    now: str,
) -> dict[str, Any]:
    """Record naming an heir, notify the heir, apply their reaction/trust change, and handle refusal."""
    reaction = lookup_named_heir_reaction(engine.conn, player_id=str(player["id"]), heir_id=str(heir["id"]))
    accepts = bool(reaction["accepts"])
    trust_delta = int(reaction["trust_delta"])
    says = str(reaction["says"])
    heir_loc, _ = effective_person_location(engine.conn, heir, now)
    heir_present = heir_loc == player["location_id"]

    # Only an accepted heir becomes the player's active heir; declined heirs leave no accepted heir
    # (so on death the estate is auctioned).
    engine.log.append(
        sim_time=now,
        event_type="heir_named",
        actor_id=player["id"],
        location_id=player["location_id"],
        visibility="public",
        payload={
            "person_id": player["id"],
            "heir_id": heir["id"] if accepts else None,
            "named_person_id": heir["id"],
            "registered": registered if accepts else False,
            "accepted": accepts,
        },
    )
    already_named = get_attribute(engine.conn, str(heir["id"]), f"named_heir_by:{player['id']}", None) is not None
    if trust_delta != 0 and not (already_named and trust_delta > 0):
        change_trust(
            engine.conn,
            engine.log,
            sim_time=now,
            npc_id=str(heir["id"]),
            target_id=str(player["id"]),
            delta=trust_delta,
            note=f"Named as heir by {person_ref_token(player['id'])} ({'accepted' if accepts else 'declined'})",
            location_id=player["location_id"],
            source="named_heir",
        )
    engine.log.append(
        sim_time=now,
        event_type="attribute_set",
        actor_id="system",
        visibility="system",
        payload={
            "subject_id": heir["id"],
            "key": f"named_heir_by:{player['id']}",
            "value": {
                "accepted": accepts,
                "registered": registered,
                "says": says,
                "reacted_in_talk": heir_present,
                "named_at": now,
                "later_day_acknowledged": False,
            },
        },
    )
    return {
        "heir": heir["id"] if accepts else None,
        "named": heir["id"],
        "name": heir["name"],
        "registered": registered if accepts else False,
        "accepted": accepts,
        "status": "accepted" if accepts else "declined",
        "says": says,
    }


def heir_talk_reaction(
    engine: Engine,
    *,
    player_id: str,
    npc_id: str,
    topic: str,
    now: str,
) -> dict[str, Any] | None:
    """Return the NPC's named_heir reaction line on first talk or when asked about being heir."""
    info = get_attribute(engine.conn, npc_id, f"named_heir_by:{player_id}", None)
    if not isinstance(info, dict) or not info.get("says"):
        return None
    topic_low = (topic or "").lower()
    heir_words = ("heir", "will", "estate", "inherit", "registry", "accept", "decline", "die", "death")
    asked_about_heir = any(w in topic_low for w in heir_words)
    if not info.get("reacted_in_talk") or asked_about_heir:
        if not info.get("reacted_in_talk"):
            updated = dict(info)
            updated["reacted_in_talk"] = True
            engine.log.append(
                sim_time=now,
                event_type="attribute_set",
                actor_id="system",
                visibility="system",
                payload={
                    "subject_id": npc_id,
                    "key": f"named_heir_by:{player_id}",
                    "value": updated,
                },
            )
        return {"says": str(info["says"]), "reveals": None}
    # Days 2-5 echo: on a later calendar day, a resident who accepted being named heir
    # naturally acknowledges it once when crossing paths again, without needing the word 'heir'.
    named_at = str(info.get("named_at") or "")
    if (
        info.get("accepted")
        and not info.get("later_day_acknowledged")
        and named_at
        and now[:10] > named_at[:10]
    ):
        updated = dict(info)
        updated["later_day_acknowledged"] = True
        engine.log.append(
            sim_time=now,
            event_type="attribute_set",
            actor_id="system",
            visibility="system",
            payload={
                "subject_id": npc_id,
                "key": f"named_heir_by:{player_id}",
                "value": updated,
            },
        )
        return {
            "says": "Still feels strange having my name on your heir paper — glad you're walking around in one piece.",
            "reveals": None,
        }
    return None

