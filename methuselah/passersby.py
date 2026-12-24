"""Seventeenth additions Point 5: A stranger can become someone.

When the player stays with a passer-by from `scene.crowd` and asks their name,
they receive a grounded Ceres name from shared world naming pools, a regular
place and daily hours, shared Ceres ways (common knowledge + everyday local
topics), and inherit any remembered details from the stoop. Next time the
player visits that place during their hours, they are genuinely there.

Strict guardrails:
  - Hold NO secret, NO situation role, and NO public office.
  - Cannot be used for gain: 0 scrip starting balance, no commercial loans or
    contracts, no offered wage jobs, and decline being named as heir.
  - Event-sourced via standard `person_added`, `person_topics_added`,
    `person_met`, `account_created`, and `attribute_set` — 100% rebuild-safe
    and `check`-clean.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from typing import TYPE_CHECKING, Any

from methuselah.crowds import crowd_for_place
from methuselah.details_and_requests import encode_stored_detail, person_details_list
from methuselah.knowledge import get_attribute
from methuselah.operations import RefusalError
from methuselah.world import get_meta

if TYPE_CHECKING:
    from methuselah.engine import Engine

MAX_PASSERSBY_PER_PLACE = 2
MAX_PASSERSBY_PER_SAVE = 12

# Shared multicultural Ceres naming pools (distinct from all 29 authored residents)
_GIVEN_NAMES = (
    "Nadia", "Bram", "Sora", "Lina", "Darius", "Yuki", "Tessa", "Kamil",
    "Mina", "Rory", "Hana", "Elias", "Anika", "Omar", "Freya", "Tariq",
    "Keiko", "Mateo", "Priya", "Soren", "Amina", "Callum", "Nora", "Idris",
)
_FAMILY_NAMES = (
    "Osei", "Lindholm", "Takahashi", "Kowalski", "Boateng", "Alvarez", "Petrova", "Njoroge",
    "Al-Mansoor", "Gallagher", "Solberg", "Diallo", "Varga", "Chandra", "Moreau", "Kato",
    "Svensson", "Adebayo", "Reyes", "Novak", "Haddad-Khoury", "Bauer", "Oluwaseun", "Silva",
)

_PLACE_DEFAULT_ROLES: dict[str, tuple[str, str, str, str]] = {
    # place_id -> (role_title, appearance, hours_from, hours_to)
    "inner-rings-commons": (
        "Hinge and latch mender",
        "A steady middle-aged local in a grease-spotted canvas apron with a ceramic tea cup beside the door jamb",
        "07:30",
        "17:30",
    ),
    "middle-rings-plaza": (
        "Plaza bench regular",
        "A quiet resident in a mended wool jacket nursing a warm tin cup under the skylight",
        "08:00",
        "18:00",
    ),
    "docks-concourse": (
        "Concourse cart runner",
        "A wiry dockside regular with chalk on their knuckles and bright tape around one boot cuff",
        "07:00",
        "17:00",
    ),
    "wanjiru-counter": (
        "Morning stool regular",
        "A calm off-shift decker with a chipped spoon and an unhurried habit of letting broth cool",
        "06:00",
        "14:00",
    ),
    "old-company-decks-3": (
        "Deck 3 neighbor",
        "A soft-spoken bunk resident in wool socks mending a webbing strap outside their curtain",
        "08:00",
        "20:00",
    ),
    "outer-rings-terrace": (
        "Terrace gardener",
        "A patient resident with soil under their nails tending a low tray of herbs under 0.35 g",
        "08:00",
        "17:00",
    ),
    "repair-yard": (
        "Bench apprentice",
        "A quiet yard hand sorting brass washers and coiled wire by size at the side rack",
        "07:30",
        "16:30",
    ),
    "hiring-hall": (
        "Board reader",
        "A weathered station hand comparing shift slips against a creased notebook",
        "07:00",
        "16:00",
    ),
}


def is_promoted_passerby(conn: sqlite3.Connection, person_id: str) -> bool:
    """Return True iff `person_id` was promoted from a crowd passerby."""
    info = get_attribute(conn, person_id, "promoted_passerby", None)
    return isinstance(info, dict) and bool(info.get("is_passerby"))


def refuse_if_passerby_gain(conn: sqlite3.Connection, person_id: str, *, verb: str = "contract") -> None:
    """Enforce that promoted passersby cannot be used for commercial/financial gain."""
    if is_promoted_passerby(conn, person_id):
        raise RefusalError(
            "They keep to their own small routine and will not enter into commercial loans or contracts."
        )


def _pick_unique_name(conn: sqlite3.Connection, *, seed: int, place_id: str, slot: int) -> tuple[str, str]:
    existing_names = {
        str(r["name"]).lower()
        for r in conn.execute("SELECT name FROM people").fetchall()
    }
    existing_ids = {
        str(r["id"]).lower()
        for r in conn.execute("SELECT id FROM people").fetchall()
    }
    for attempt in range(len(_GIVEN_NAMES) * len(_FAMILY_NAMES)):
        h = hashlib.sha256(f"{seed}:{place_id}:{slot}:{attempt}".encode("utf-8")).digest()
        g = _GIVEN_NAMES[int.from_bytes(h[:4], "big") % len(_GIVEN_NAMES)]
        f = _FAMILY_NAMES[int.from_bytes(h[4:8], "big") % len(_FAMILY_NAMES)]
        full = f"{g} {f}"
        slug = re.sub(r"[^a-z0-9]+", "-", full.lower()).strip("-")
        pid = f"local-{slug}"
        if full.lower() not in existing_names and pid not in existing_ids:
            return pid, full
    raise RefusalError("No unused resident name available")


def _build_passerby_schedule(
    *,
    place_id: str,
    place_name: str,
    role_title: str,
    hours_from: str,
    hours_to: str,
    sleep_place_id: str,
) -> list[dict[str, Any]]:
    days = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    return [
        {
            "days": days,
            "from": "00:00",
            "to": hours_from,
            "place": sleep_place_id,
            "activity": "Sleeping",
            "seen_as": "Asleep off-shift",
        },
        {
            "days": days,
            "from": hours_from,
            "to": hours_to,
            "place": place_id,
            "activity": f"Keeping regular hours at {place_name} ({role_title.lower()})",
            "seen_as": f"Tending the stoop at {place_name} ({role_title.lower()})",
        },
        {
            "days": days,
            "from": hours_to,
            "to": "24:00",
            "place": sleep_place_id,
            "activity": "Quiet evening at home",
            "seen_as": "Resting off-shift",
        },
    ]


def _build_passerby_topics(
    *,
    name: str,
    role_title: str,
    place_name: str,
    hours_from: str,
    hours_to: str,
) -> list[dict[str, Any]]:
    return [
        {
            "triggers": ["name", "who are you", "yourself", "hours", "when", "here", "stoop", "shop"],
            "says": (
                f"Name's {name}. I keep {role_title.lower()} hours here at {place_name} most days "
                f"from {hours_from} to {hours_to}. Stop by when you've got a quiet minute."
            ),
        },
        {
            "triggers": ["tea", "cup", "broth", "food", "drink", "weight", "gravity", "spin"],
            "says": (
                f"At {place_name} you learn to let a cup finish cooling instead of rushing it down from a pouch. "
                f"Little bit of real weight makes the day sit straighter."
            ),
        },
        {
            "triggers": ["work", "job", "loan", "money", "borrow", "contract", "hire", "scrip"],
            "says": (
                "I don't hire out, lend scrip, or sign port paper—just small hand-work and quiet neighbors. "
                "The Hiring Hall and Port Office handle the rest."
            ),
        },
        {
            "triggers": ["secret", "rumour", "rumor", "ship", "berth", "registry", "claim"],
            "says": (
                "No dock secrets on my shelf—I keep my head out of ship ledgers and office files. "
                "Just the usual station talk and whatever's pinned on the boards."
            ),
        },
    ]


def promote_passerby(
    engine: Engine,
    *,
    role: str = "",
    detail: str = "",
    preferred_name: str = "",
) -> dict[str, Any]:
    """Promote a passing local at the player's current place into a named resident with hours and memory."""
    with engine._write_tx():
        engine._ensure_loaded()
        engine._sync_real_clock_if_needed()
        player = engine._player_row()
        if player["status"] != "alive":
            raise RefusalError("Cannot meet someone while deceased")
        if player["ship_id"] is not None:
            raise RefusalError("There are no station passersby aboard an underway ship")

        now = engine._current_time()
        place_id = str(player["location_id"])
        place_row = engine.conn.execute("SELECT * FROM places WHERE id = ?", (place_id,)).fetchone()
        if place_row is None:
            raise RefusalError("Unknown location")
        place_name = str(place_row["name"])

        if crowd_for_place(engine.conn, place_row, now) is None:
            raise RefusalError("No passerby is lingering here right now")

        # Check if a matching promoted passerby already exists at this place!
        existing_here = engine.conn.execute(
            "SELECT subject_id, value_json FROM attributes WHERE key = 'promoted_passerby'"
        ).fetchall()
        total_promoted = len(existing_here)
        local_promoted: list[tuple[str, dict[str, Any]]] = []
        role_clean = " ".join((role or "").strip().split())[:80]
        for row in existing_here:
            try:
                val = json.loads(row["value_json"])
            except (ValueError, TypeError):
                continue
            if isinstance(val, dict) and val.get("place_id") == place_id:
                local_promoted.append((str(row["subject_id"]), val))

        # Reuse existing local if same role or place cap reached
        if local_promoted:
            for pid_ex, meta_ex in local_promoted:
                if (
                    len(local_promoted) >= MAX_PASSERSBY_PER_PLACE
                    or (role_clean and role_clean.lower() in str(meta_ex.get("role") or "").lower())
                    or not role_clean
                ):
                    p_ex = engine.conn.execute("SELECT * FROM people WHERE id = ?", (pid_ex,)).fetchone()
                    if p_ex is not None and p_ex["status"] == "alive":
                        engine._mark_person_met(pid_ex)
                        from methuselah.visibility import project_output_for_viewer
                        return project_output_for_viewer(
                            engine.conn,
                            player["id"],
                            {
                                "person_id": pid_ex,
                                "name": str(p_ex["name"]),
                                "role": str(meta_ex.get("role") or p_ex["role"]),
                                "place": place_id,
                                "place_name": place_name,
                                "hours": str(meta_ex.get("hours") or "07:30-17:30"),
                                "already_named": True,
                                "summary": (
                                    f"{p_ex['name']} ({meta_ex.get('role')}) keeps regular hours at {place_name} "
                                    f"({meta_ex.get('hours')})."
                                ),
                                "time": now,
                            },
                            storyteller=False,
                        )

        if total_promoted >= MAX_PASSERSBY_PER_SAVE:
            raise RefusalError("The local regulars along these corridors have already introduced themselves.")

        seed = int(get_meta(engine.conn, "seed", "1") or "1")
        default_role, default_app, h_from, h_to = _PLACE_DEFAULT_ROLES.get(
            place_id,
            (
                "Local regular",
                f"An unhurried station regular passing time at {place_name}",
                "08:00",
                "17:00",
            ),
        )
        final_role = role_clean or default_role

        # Ensure their active hours cover the current hour so they are genuinely here right now!
        cur_hhmm = now[11:16]
        if cur_hhmm < h_from:
            h_from = f"{now[11:13]}:00"
        if cur_hhmm >= h_to:
            h_to = "23:00" if cur_hhmm < "23:00" else "24:00"

        # Determine sleep place (must be an existing place in DB)
        sleep_place = "old-company-decks-3"
        if engine.conn.execute("SELECT 1 FROM places WHERE id = ?", (sleep_place,)).fetchone() is None:
            sleep_place = place_id

        person_id, full_name = _pick_unique_name(engine.conn, seed=seed, place_id=place_id, slot=len(local_promoted))
        next_ref = int(get_meta(engine.conn, "next_person_ref_num", "40") or "40")
        opaque_ref = f"person-{next_ref}"

        schedule = _build_passerby_schedule(
            place_id=place_id,
            place_name=place_name,
            role_title=final_role,
            hours_from=h_from,
            hours_to=h_to,
            sleep_place_id=sleep_place,
        )
        topics = _build_passerby_topics(
            name=full_name,
            role_title=final_role,
            place_name=place_name,
            hours_from=h_from,
            hours_to=h_to,
        )

        # Create the resident via standard event-sourced projectors (0 balance, no secrets, no office!)
        engine.log.append(
            sim_time=now,
            event_type="account_created",
            actor_id="system",
            location_id=place_id,
            visibility="system",
            payload={
                "account_id": person_id,
                "owner_type": "person",
                "owner_id": person_id,
                "name": full_name,
                "allow_negative": False,
            },
        )
        engine.log.append(
            sim_time=now,
            event_type="person_added",
            actor_id="system",
            location_id=place_id,
            visibility="public",
            payload={
                "id": person_id,
                "opaque_ref": opaque_ref,
                "name": full_name,
                "age": 38,
                "role": final_role,
                "appearance": default_app,
                "public_bio": f"Keeps regular {final_role.lower()} hours at {place_name} ({h_from}-{h_to}).",
                "district": str(place_row["district"] or ""),
                "home_place_id": sleep_place,
                "location_id": place_id,
                "activity": f"Tending the stoop at {place_name} ({final_role.lower()})",
                "job_title": final_role,
                "job_place_id": place_id,
                "job_pay": 0,
                "skills": [],
                "traits": ["local", "passerby"],
                "wants": [f"quiet company and steady neighborhood routine at {place_name}"],
                "schedule": schedule,
                "is_player": False,
            },
        )
        engine.log.append(
            sim_time=now,
            event_type="person_topics_added",
            actor_id="system",
            location_id=place_id,
            visibility="system",
            payload={"person_id": person_id, "topics": topics},
        )
        engine.log.append(
            sim_time=now,
            event_type="attribute_set",
            actor_id="system",
            location_id=place_id,
            visibility="system",
            payload={
                "subject_id": person_id,
                "key": "promoted_passerby",
                "value": {
                    "is_passerby": True,
                    "place_id": place_id,
                    "place_name": place_name,
                    "role": final_role,
                    "hours": f"{h_from}-{h_to}",
                    "promoted_at": now,
                },
            },
        )
        engine._mark_person_met(person_id)

        # Carry over any small bystander details recorded at this stoop + optional new detail
        bystander_dets = person_details_list(engine.conn, f"bystander:{place_id}")
        for d_item in bystander_dets[:4]:
            next_det = int(get_meta(engine.conn, "next_detail_num", "1") or "1")
            engine.log.append(
                sim_time=now,
                event_type="person_detail_recorded",
                actor_id=player["id"],
                location_id=place_id,
                visibility="public",
                payload={
                    "detail_id": f"det-{next_det}",
                    "person_id": person_id,
                    "subject": d_item["subject"],
                    "text": encode_stored_detail(str(d_item["text"])),
                },
            )
        if detail and detail.strip():
            next_det = int(get_meta(engine.conn, "next_detail_num", "1") or "1")
            engine.log.append(
                sim_time=now,
                event_type="person_detail_recorded",
                actor_id=player["id"],
                location_id=place_id,
                visibility="public",
                payload={
                    "detail_id": f"det-{next_det}",
                    "person_id": person_id,
                    "subject": "habits",
                    "text": encode_stored_detail(" ".join(detail.strip().split())[:220]),
                },
            )

        # Schedule normal daily movement so they keep their real hours across days
        engine._schedule_next_npc_move(person_id, now)
        engine._update_real_clock_anchor()

        from methuselah.visibility import project_output_for_viewer
        return project_output_for_viewer(
            engine.conn,
            player["id"],
            {
                "person_id": person_id,
                "name": full_name,
                "role": final_role,
                "place": place_id,
                "place_name": place_name,
                "hours": f"{h_from}-{h_to}",
                "already_named": False,
                "summary": (
                    f"You learned the passerby's name: {full_name}, {final_role.lower()}, "
                    f"who keeps hours at {place_name} ({h_from}-{h_to})."
                ),
                "time": now,
            },
            storyteller=False,
        )
