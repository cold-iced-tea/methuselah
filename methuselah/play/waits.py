"""What may end a wait, and what the player sees of the place while they wait."""

from __future__ import annotations

import re
from typing import Any

from methuselah import deeds
from methuselah.clock import add_duration
from methuselah.engine import Engine
from methuselah.gateways import SHIP_DEPARTURE_EVENT_KINDS
from methuselah.lodging import refusals
from methuselah.play.view import People, next_opening, walk
from methuselah.play.words import clock, count, day_clock, minutes, upper_first
from methuselah.time_flow import active_commitments_summary
from methuselah.world import is_place_open, people_at_place

LOOK_EVERY_MINUTES = 60
SHIP_NOTICE_HOURS = 3
BUNK_NOTICE_HOURS = 4

Call = tuple[str, dict[str, Any]]


def ships_heard(eng: Engine, text: str) -> list[str]:
    """Ships named in something the player has just read."""
    return [str(r["id"]) for r in eng.conn.execute("SELECT id, name FROM ships ORDER BY id") if str(r["name"]).lower() in text.lower()]


def calls(eng: Engine, due: list[dict[str, Any]], now: str, *, reminded: set[str], ships: list[str], money: int, asleep: bool = False) -> list[Call]:
    """Everything already paid for, promised or heard about that the player would want to be up for, soonest first.

    Each is (the moment to set off, what to say). A thing is said once.
    """
    out: list[Call] = []
    me = eng._player_id()
    here = str(eng._player_row()["location_id"] or "") or None

    def add(at: str, key: str, text: str) -> None:
        if key not in reminded and at >= now:
            out.append((max(at, add_duration(now, seconds=1)), {"id": key, "text": text}))

    for item in due:
        if item["at"] <= now:
            continue
        if item["kind"] in ("meet", "job", "promise"):
            away = int(item.get("walk") or 0)
            early = 30 if item["kind"] == "promise" else away + 2
            tail = f" It is {minutes(away)} away, so go now." if away else ""
            add(max(now, add_duration(item["at"], minutes=-early)), item["id"],
                f"{upper_first(item['text'])}{' at' if item['when'][:1].isdigit() else ','} {item['when']}.{tail}")
        elif item["kind"] == "bunk" and item["id"] == "bunk":
            add(max(now, add_duration(item["at"], hours=-BUNK_NOTICE_HOURS)), f"bunk:{item['at']}",
                f"Your paid bunk nights run out {'at ' if item['when'][:1].isdigit() else ''}{item['when']}.")
        elif item["kind"] == "bunk" and money < _price(item["text"]):
            add(max(now, add_duration(item["at"], hours=-BUNK_NOTICE_HOURS)), f"rent:{item['at']}",
                f"{item['text']}, is due at 23:55, and you have {money}.")
        elif item["kind"] == "debt":
            add(max(now, add_duration(item["at"], hours=-12)), f"debt:{item['id']}", f"{item['text']} by {item['when']}.")
    if not asleep:
        out += [(max(at, add_duration(now, seconds=1)), item) for at, item in _lessons(eng, me, here, now) if item["id"] not in reminded]
    marks = ",".join("?" for _ in SHIP_DEPARTURE_EVENT_KINDS)
    for sid in ships:
        row = eng.conn.execute(
            f"SELECT due_time FROM due_events WHERE status = 'pending' AND kind IN ({marks}) AND json_extract(payload_json, '$.ship_id') = ? ORDER BY due_time LIMIT 1",
            (*SHIP_DEPARTURE_EVENT_KINDS, sid)).fetchone()
        ship = eng.conn.execute("SELECT name, status, berth_place_id FROM ships WHERE id = ?", (sid,)).fetchone()
        if row is None or ship is None or str(row["due_time"]) <= now or ship["status"] not in ("berthed", "docked"):
            continue
        away = walk(eng, here, ship["berth_place_id"], now) if ship["berth_place_id"] else None
        when = day_clock(row["due_time"], now)
        add(max(now, add_duration(row["due_time"], hours=-SHIP_NOTICE_HOURS)), f"ship:{sid}:{row['due_time']}",
            f"{ship['name']} leaves {'at ' if when[:1].isdigit() else ''}{when}." + (f" Her berth is {minutes(away)} away." if away else ""))
    out.sort(key=lambda c: (c[0], c[1]["id"]))
    return out


def _price(text: str) -> int:
    m = re.search(r"(\d+) scrip", text)
    return int(m.group(1)) if m else 0


def _lessons(eng: Engine, me: str, here: str | None, now: str) -> list[Call]:
    """Drill days and exams the player has paid for, at the moment to set off for them."""
    out: list[Call] = []
    for c in active_commitments_summary(eng.conn, me, sim_time=now):
        if not str(c.get("kind")).startswith("course"):
            continue
        place = eng.conn.execute("SELECT * FROM places WHERE id = ?", (c["location_id"],)).fetchone()
        span = int(c["span_minutes"])
        away = walk(eng, here, c["location_id"], now) or 0
        t = add_duration(now[:11] + "00:00:00" + now[19:], days=1) if c.get("done_today") else now
        for _ in range(16):  # the first opening with enough of the day left to finish in
            arrive = max(add_duration(now, minutes=away), t)
            if not is_place_open(place, arrive)[0]:
                nxt = next_opening(place, arrive)
                if nxt is None:
                    break
                arrive = nxt
            if is_place_open(place, add_duration(arrive, minutes=span - 1))[0]:
                what = f"Drill day {c['drills_done'] + 1} of {c['drills_required']}" if c["kind"] == "course_drill" else "Your exam"
                start = "is open" if arrive <= add_duration(now, minutes=away) else f"opens at {clock(arrive)}"
                out.append((max(now, add_duration(arrive, minutes=-away)), {"id": f"lesson:{c['course_id']}:{c['kind']}:{arrive[:10]}", "text": (
                    f"{what} for the {c['course_name']}: {place['name']} {start}" + (f", {minutes(away)} from here" if away else "") + ". You have already paid for it.")}))
                break
            t = add_duration(arrive[:11] + "00:00:00" + arrive[19:], days=1)
    return out


# ---------- what a wait looks like ----------


def around(eng: Engine) -> dict[str, Any]:
    """Who the player can see, and how full the place is."""
    from methuselah.crowds import crowd_for_place

    row, now = eng._player_row(), eng._current_time()
    if row["ship_id"] is not None or not row["location_id"]:
        return {"place": None, "people": {}, "crowd": ""}
    place = eng.conn.execute("SELECT * FROM places WHERE id = ?", (row["location_id"],)).fetchone()
    people = {str(r["id"]): act for r, _loc, act in people_at_place(eng.conn, str(place["id"]), now, exclude_id=str(row["id"]))}
    crowd = crowd_for_place(eng.conn, place, now, viewer_id=str(row["id"])) or {}
    return {"place": str(place["id"]), "people": people, "crowd": str(crowd.get("summary") or "")}


def changes(eng: Engine, was: dict[str, Any], now_: dict[str, Any], *, said: set[str]) -> str:
    """One sentence for who came and went. Empty when the room is as it was."""
    if was["place"] != now_["place"]:
        return ""
    who = People(eng)

    def row(ids: list[str], one: str, many: str) -> str:
        ids = sorted(ids, key=lambda i: (i not in who.met, i))
        names = [who.first(i) for i in ids[:3]]
        if not names:
            return ""
        more = len(ids) - len(names)
        if more:
            names.append(count(more, "other"))
        return (names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]) + " " + (one if len(ids) == 1 else many)

    came = [i for i in now_["people"] if i not in was["people"] and f"in:{i}" not in said]
    went = [i for i in was["people"] if i not in now_["people"] and f"out:{i}" not in said]
    said.update({f"in:{i}" for i in came} | {f"out:{i}" for i in went})
    parts = [x for x in (row(came, "comes in", "come in"), row(went, "leaves", "leave")) if x]
    text = ". ".join(upper_first(p) for p in parts)
    if now_["crowd"] and now_["crowd"] != was["crowd"] and now_["crowd"] not in said:
        said.add(now_["crowd"])
        text = f"{text}. {now_['crowd']}" if text else now_["crowd"]
    return text if not text or text[-1] in ".!?" else text + "."


# ---------- closing time ----------


def shuts(eng: Engine) -> str | None:
    """When the place the player is in will ask them to leave. None if it will not."""
    from methuselah.play.view import closes_at

    row, now = eng._player_row(), eng._current_time()
    if row["ship_id"] is not None or not row["location_id"] or row["location_id"] == row["bunk_place_id"]:
        return None
    r = deeds.room(eng, row, now)
    if deeds.active_shift(r) is not None or deeds.is_hidden(r):
        return None
    place = eng.conn.execute("SELECT * FROM places WHERE id = ?", (row["location_id"],)).fetchone()
    return closes_at(place, now)
