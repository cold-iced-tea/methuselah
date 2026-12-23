"""Shared lodging initialization, provider lookup, and unified payment execution (Findings 9 & 12).

Both `pay` and `attempt pay` execute through `execute_payment`, and both initial campaign
creation and post-death new arrivals initialize paid bunk nights and the first nightly tick
through `default_opening_lodging` + `schedule_initial_bunk_tick`.
"""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from methuselah.clock import add_duration, format_sim_time, parse_sim_time
from methuselah.events import EventLog
from methuselah.ledger import account_balance
from methuselah.operations import RefusalError, transfer_money
from methuselah.queue import PRIORITY_OBLIGATION, cancel_pending_by_prefix, schedule_due_event
from methuselah.world import effective_person_location, get_meta

_LODGING_PRODUCTS = frozenset({"lodging", "bunk", "bunks", "nights"})
_LODGING_REASON_RE = re.compile(r"\b(?:bunk|bunks|lodging|pod|pods|rent)\b", re.IGNORECASE)
_FOOD_REASON_RE = re.compile(
    r"\b(?:food|meal|soup|stew|broth|noodle|noodles|bowl|bread|coffee|tea|eat|breakfast|lunch|dinner)\b",
    re.IGNORECASE,
)


def next_morning_0600(sim_time: str) -> str:
    """Return the next 06:00:00Z strictly after sim_time."""
    dt = parse_sim_time(sim_time)
    cand = dt.replace(hour=6, minute=0, second=0, microsecond=0)
    if cand <= dt:
        cand = parse_sim_time(add_duration(format_sim_time(cand), days=1))
    return format_sim_time(cand)


def resolve_default_bunk_place(conn: sqlite3.Connection, fallback_place_id: str) -> str:
    """Resolve the station's default newcomer bunk place from opening content or known bunk decks."""
    try:
        bundle = json.loads(get_meta(conn, "content_bundle_json", "{}") or "{}")
    except json.JSONDecodeError:
        bundle = {}
    op_player = (bundle.get("opening") or {}).get("player") or {}
    preferred = op_player.get("bunk_place")
    for cand in (preferred, "old-company-decks-3", "old-company-decks"):
        if cand and conn.execute("SELECT 1 FROM places WHERE id = ?", (cand,)).fetchone():
            return str(cand)
    return fallback_place_id


def default_opening_lodging(
    conn: sqlite3.Connection,
    *,
    sim_time: str,
    fallback_place_id: str,
) -> dict[str, Any]:
    """Return consistent initial bunk fields for both campaign start and new arrivals."""
    try:
        bundle = json.loads(get_meta(conn, "content_bundle_json", "{}") or "{}")
    except json.JSONDecodeError:
        bundle = {}
    op_player = (bundle.get("opening") or {}).get("player") or {}
    nights = int(op_player.get("bunk_nights_paid", 6))
    rate = int(op_player.get("bunk_nightly_rate", 18) or 18)
    bunk_place = resolve_default_bunk_place(conn, fallback_place_id)
    paid_until = add_duration(sim_time, days=nights) if nights > 0 else None
    return {
        "bunk_place_id": bunk_place,
        "bunk_nights_left": nights,
        "bunk_nightly_rate": rate,
        "bunk_paid_until": paid_until,
        "bunk_overdue_nights": 0,
    }


def schedule_initial_bunk_tick(
    event_log: EventLog,
    *,
    person_id: str,
    nights_left: int,
    sim_time: str,
) -> None:
    """Schedule the first 06:00 nightly bunk charge when a player has paid nights."""
    if nights_left <= 0:
        return
    first_tick = next_morning_0600(sim_time)
    schedule_due_event(
        event_log,
        sim_time=sim_time,
        due_id=f"bunk:{person_id}:{first_tick}",
        due_time=first_tick,
        priority=PRIORITY_OBLIGATION,
        kind="bunk_night_tick",
        payload={"person_id": person_id},
    )


def lodging_provider_info(
    conn: sqlite3.Connection,
    recipient_id: str,
    *,
    player_row: sqlite3.Row,
) -> dict[str, Any] | None:
    """Return lodging provider metadata if recipient_id collects bunk/lodging payments, else None."""
    p_row = conn.execute("SELECT * FROM people WHERE id = ?", (recipient_id,)).fetchone()
    if p_row is None or p_row["status"] != "alive":
        return None

    rate = int(player_row["bunk_nightly_rate"] or 18)
    player_bunk_place = player_row["bunk_place_id"]

    # Check declared schedule duties for bunk/lodging payment management (e.g. Deck 3 bunk keeper)
    sched_rows = conn.execute(
        "SELECT location_id, activity FROM schedules WHERE person_id = ?",
        (recipient_id,),
    ).fetchall()
    for sr in sched_rows:
        act_low = str(sr["activity"] or "").lower()
        if any(tok in act_low for tok in ("bunk payment", "bunk keeper", "lodging", "room rent", "pod rent")):
            return {
                "provider_id": recipient_id,
                "place_id": player_bunk_place or sr["location_id"],
                "nightly_rate": rate,
            }

    # Also support explicit lodging roles/traits in custom content fixtures
    role_text = " ".join(
        filter(None, [p_row["job_title"], p_row["role"], p_row["traits_json"]])
    ).lower()
    if any(tok in role_text for tok in ("bunk-keeper", "bunk keeper", "lodging", "landlord", "hostel")):
        return {
            "provider_id": recipient_id,
            "place_id": player_bunk_place or p_row["job_place_id"] or p_row["home_place_id"],
            "nightly_rate": rate,
        }

    return None


def _is_food_vendor(conn: sqlite3.Connection, recipient_id: str) -> bool:
    p_row = conn.execute(
        "SELECT job_title, role, job_place_id, skills_json FROM people WHERE id = ?",
        (recipient_id,),
    ).fetchone()
    if p_row is None:
        return False
    blob = " ".join(
        filter(None, [p_row["job_title"], p_row["role"], p_row["job_place_id"], p_row["skills_json"]])
    ).lower()
    return any(tok in blob for tok in ("counter", "cooking", "cook", "galley", "canteen", "kitchen", "noodle"))


def resolve_lodging_purchase(
    conn: sqlite3.Connection,
    *,
    player_row: sqlite3.Row,
    to_account: str,
    amount: int,
    reason: str,
    product: str | None = None,
    nights: int | None = None,
) -> dict[str, Any] | None:
    """Validate and resolve a lodging purchase against an actual lodging provider.

    - Explicit `product="lodging"` or `nights=N` requires a verified lodging provider and an exact
      whole-night multiple of the nightly rate, refusing otherwise.
    - Without explicit `product`/`nights`, ONLY a verified lodging provider receiving an exact
      whole-night multiple for an explicit bunk/lodging/pod/rent reason qualifies (never a
      non-provider and never an incidental word like "night shift").
    """
    prod_norm = str(product).strip().lower() if product is not None else None
    if prod_norm == "":
        prod_norm = None
    explicit = prod_norm is not None or nights is not None

    if prod_norm is not None and prod_norm not in _LODGING_PRODUCTS:
        raise RefusalError(f"Unknown payment product '{product}' (expected 'lodging')")

    provider = lodging_provider_info(conn, to_account, player_row=player_row)

    if explicit:
        if provider is None:
            raise RefusalError("That recipient is not a lodging provider")
        rate = int(provider["nightly_rate"])
        if nights is not None:
            if not isinstance(nights, int) or isinstance(nights, bool) or nights <= 0:
                raise RefusalError("Lodging nights must be a positive integer")
            expected = nights * rate
            if amount != expected:
                raise RefusalError(
                    f"Lodging costs {rate} scrip per night ({expected} scrip for {nights} "
                    f"{'night' if nights == 1 else 'nights'}, got {amount})"
                )
            chosen_nights = nights
        else:
            if rate <= 0 or amount < rate or amount % rate != 0:
                raise RefusalError(
                    f"Lodging costs {rate} scrip per night; amount must be a whole multiple of {rate}"
                )
            chosen_nights = amount // rate
        return {
            "provider_id": provider["provider_id"],
            "place_id": provider["place_id"],
            "nights": chosen_nights,
            "rate": rate,
        }

    # Implicit lodging purchase: ONLY for a verified lodging provider with explicit lodging terms
    # and an exact whole-night multiple (never non-providers, never 'night shift').
    if provider is None:
        return None
    rate = int(provider["nightly_rate"])
    if rate > 0 and amount >= rate and amount % rate == 0 and _LODGING_REASON_RE.search(reason or ""):
        return {
            "provider_id": provider["provider_id"],
            "place_id": provider["place_id"],
            "nights": amount // rate,
            "rate": rate,
        }
    return None


def credit_bunk_nights(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    person_id: str,
    nights_added: int,
    sim_time: str,
    location_id: str,
    bunk_place_id: str | None = None,
) -> int:
    """Credit paid bunk nights, clear lockout, and schedule the next 06:00 nightly charge."""
    p_row = conn.execute(
        "SELECT bunk_nights_left FROM people WHERE id = ?",
        (person_id,),
    ).fetchone()
    cur_nights = int(p_row["bunk_nights_left"] or 0) if p_row is not None else 0
    nights_after = cur_nights + int(nights_added)
    new_until = add_duration(sim_time, days=nights_after)
    event_log.append(
        sim_time=sim_time,
        event_type="bunk_nights_added",
        actor_id=person_id,
        location_id=bunk_place_id or location_id,
        visibility="public",
        payload={
            "person_id": person_id,
            "nights_added": int(nights_added),
            "nights_after": nights_after,
            "bunk_paid_until": new_until,
        },
    )
    event_log.append(
        sim_time=sim_time,
        event_type="attribute_set",
        actor_id="system",
        visibility="system",
        payload={"subject_id": person_id, "key": "bunk_locked", "value": False},
    )
    cancel_pending_by_prefix(
        conn, event_log, sim_time=sim_time, prefix=f"bunk:{person_id}:", reason="rescheduled"
    )
    schedule_initial_bunk_tick(
        event_log,
        person_id=person_id,
        nights_left=nights_after,
        sim_time=sim_time,
    )
    return nights_after


def execute_payment(
    conn: sqlite3.Connection,
    event_log: EventLog,
    *,
    sim_time: str,
    player_row: sqlite3.Row,
    to_account: str,
    amount: int,
    reason: str,
    product: str | None = None,
    nights: int | None = None,
    require_present: bool = False,
    met_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Single payment execution operation shared by `pay` and `attempt pay`."""
    pid = player_row["id"]
    if to_account == pid:
        raise RefusalError("Cannot pay yourself")
    if to_account.startswith(("hold:", "escrow:")):
        raise RefusalError("Only contract operations may touch hold or escrow accounts")

    p_row = conn.execute("SELECT * FROM people WHERE id = ?", (to_account,)).fetchone()
    if p_row is not None:
        if p_row["status"] != "alive":
            raise RefusalError(f"{p_row['name']} cannot receive payment")
        if require_present and effective_person_location(conn, p_row, sim_time)[0] != player_row["location_id"]:
            raise RefusalError(f"{p_row['name']} is no longer here")

    bal_before = account_balance(conn, pid)
    if bal_before < amount:
        raise RefusalError(f"Insufficient funds: have {bal_before} scrip, need {amount}")

    lodging = resolve_lodging_purchase(
        conn,
        player_row=player_row,
        to_account=to_account,
        amount=amount,
        reason=reason,
        product=product,
        nights=nights,
    )

    transfer_money(
        conn,
        event_log,
        sim_time=sim_time,
        from_account=pid,
        to_account=to_account,
        amount=amount,
        description=reason,
        entry_type="payment",
        actor_id=pid,
        location_id=player_row["location_id"],
    )

    new_bal = account_balance(conn, pid)
    known_met = met_ids if met_ids is not None else set()
    if p_row is not None:
        to_label = p_row["name"] if p_row["id"] in known_met else (p_row["opaque_ref"] or p_row["name"])
    else:
        to_label = to_account

    extras: list[str] = []
    bunk_added = 0
    if lodging is not None:
        bunk_added = int(lodging["nights"])
        nights_after = credit_bunk_nights(
            conn,
            event_log,
            person_id=pid,
            nights_added=bunk_added,
            sim_time=sim_time,
            location_id=player_row["location_id"],
            bunk_place_id=lodging["place_id"],
        )
        night_word = "night" if bunk_added == 1 else "nights"
        extras.append(f"added {bunk_added} bunk {night_word} ({nights_after} paid)")
    elif _is_food_vendor(conn, to_account) and _FOOD_REASON_RE.search(reason or ""):
        event_log.append(
            sim_time=sim_time,
            event_type="meal_received",
            actor_id=pid,
            location_id=player_row["location_id"],
            visibility="public",
            payload={
                "description": reason,
                "paid": amount,
                "vendor_id": to_account,
            },
        )
        extras.append("meal recorded")

    extra_txt = f" — {'; '.join(extras)}" if extras else ""
    summary = f"Paid {amount} scrip to {to_label} for {reason}{extra_txt} (balance: {new_bal} scrip)."
    out: dict[str, Any] = {
        "paid": amount,
        "to": to_account,
        "reason": reason,
        "balance": new_bal,
        "summary": summary,
    }
    if bunk_added > 0:
        out["product"] = "lodging"
        out["bunk_nights_added"] = bunk_added
    return out
