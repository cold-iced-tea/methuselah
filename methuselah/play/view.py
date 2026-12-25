"""Build what a client is allowed to see.

Two gates, in order:
1. the engine's own player-safe views, passed through `project_output_for_viewer`;
2. this file, which copies named fields only. A new engine field is not sent until someone adds it here.

Narrator directions (voice, mood, private wants) are for an AI storyteller and never pass gate 2.
"""

from __future__ import annotations

import json
import re
from typing import Any

from methuselah.clock import add_duration, parse_sim_time, seconds_between, weekday_and_minutes
from methuselah.courses import list_courses
from methuselah.engine import Engine
from methuselah.ledger import account_balance
from methuselah.lodging import next_evening_2355, nights_end, refusals
from methuselah.play import words
from methuselah.play.words import clock, day_clock, hours, lower_first, minutes, plain, short_look, stop, upper_first
from methuselah.operations import RefusalError
from methuselah.visibility import known_facts_for_viewer, met_person_ids, project_output_for_viewer
from methuselah.navigation import find_route_plan
from methuselah.skills import SKILL_RANKS, _check_single_proof_clause, effective_skill_rank, next_rank_progress, skill_pay_multiplier
from methuselah.time_flow import check_place_open_for_span
from methuselah.world import is_place_open

DISTRICTS = {
    "docks": "Docks",
    "company-decks": "Old Company Decks",
    "inner-rings": "Inner Rings",
    "middle-rings": "Middle Rings",
    "outer-rings": "Outer Rings",
}

# Fixed positions for the station line map (percent of a 100 x 62 field). Places the player has not
# heard of are never sent, so an unknown place cannot be read off this table by the browser.
MAP_AT = {
    "berth-14": (12, 34), "repair-yard": (12, 50), "berths-north": (24, 58), "port-office": (38, 56),
    "claims-exchange": (47, 45), "hiring-hall": (45, 34), "docks-concourse": (30, 40),
    "wanjiru-counter": (22, 24), "tram-gate-occator": (32, 29), "old-company-decks-1": (41, 20),
    "old-company-decks-3": (32, 9), "inner-rings-commons": (61, 34), "air-plant-annex": (61, 49),
    "middle-rings-plaza": (77, 28), "civic-registry": (72, 13), "clinic-spinning-ward": (86, 42),
    "outer-rings-terrace": (91, 14),
}

# The same places on a tall screen, in a 100 x 128 field, with room for a name beside each stop.
MAP_TALL = {
    "old-company-decks-3": (70, 6), "wanjiru-counter": (30, 14), "tram-gate-occator": (8, 22), "old-company-decks-1": (86, 22),
    "berth-14": (14, 32), "docks-concourse": (48, 31), "repair-yard": (12, 44), "hiring-hall": (54, 43), "port-office": (30, 55),
    "berths-north": (8, 66), "claims-exchange": (52, 62), "inner-rings-commons": (50, 76), "air-plant-annex": (22, 85),
    "middle-rings-plaza": (46, 95), "civic-registry": (18, 105), "clinic-spinning-ward": (52, 114), "outer-rings-terrace": (26, 123),
}

RANK_WORDS = tuple(name for name, _least, _floor in SKILL_RANKS)


class People:
    """Who the player may name, and how to refer to everyone else."""

    def __init__(self, eng: Engine) -> None:
        self.eng = eng
        self.viewer = eng._player_id()
        self.met = met_person_ids(eng.conn, self.viewer)
        self.rows = {
            str(r["id"]): r
            for r in eng.conn.execute("SELECT id, opaque_ref, name, appearance, status, is_player FROM people").fetchall()
        }
        self.by_ref = {str(r["opaque_ref"]): r for r in self.rows.values() if r["opaque_ref"]}
        self.places = [str(r["name"]) for r in eng.conn.execute("SELECT name FROM places").fetchall()]

    def row(self, key: Any) -> Any:
        k = str(key or "")
        return self.rows.get(k) or self.by_ref.get(k)

    def is_met(self, key: Any) -> bool:
        r = self.row(key)
        return bool(r is not None and str(r["id"]) in self.met)

    def ref(self, key: Any) -> str | None:
        r = self.row(key)
        return str(r["opaque_ref"]) if r is not None and r["opaque_ref"] else None

    def label(self, key: Any) -> str:
        """A learned name, or 'the watchful woman'."""
        r = self.row(key)
        if r is None:
            return str(key or "someone")
        if str(r["id"]) == self.viewer:
            return "you"
        if str(r["id"]) in self.met:
            return str(r["name"])
        return "the " + short_look(r["appearance"])

    def first(self, key: Any) -> str:
        r = self.row(key)
        if r is not None and str(r["id"]) in self.met:
            parts = str(r["name"]).split()
            return " ".join(parts[:2]) if parts[0] in ("Captain", "Dr", "Doctor") else parts[0]
        return self.label(key)

    def looks(self, key: Any) -> str:
        r = self.row(key)
        return str(r["appearance"] or "") if r is not None else ""

    def life_facet(self, key: Any, text: str) -> str | None:
        """Which part of the resident's written background this line is, if any. Those lines are often in the third person."""
        r = self.row(key)
        if r is None:
            return None
        raw = self.eng.conn.execute("SELECT life_json FROM people WHERE id = ?", (r["id"],)).fetchone()
        life = json.loads(raw["life_json"] or "{}") if raw else {}
        return next((k for k in ("origin", "complaint", "pleasure", "ambition", "proud_of") if str(text).strip() == str(life.get(k) or "").strip()), None)

    def text(self, value: Any, *, spoken: bool = False) -> str:
        """Replace refs, and (outside speech) first names the player has not learned."""
        s = str(value or "")
        s = re.sub(r"\bperson-\d+\b", lambda m: self.label(m.group(0)), s)
        for pid, r in self.rows.items():
            full = str(r["appearance"] or "").rstrip(".")
            if len(full) > 20 and full[1:] in s:  # a whole description stands in for a name: use the short one
                s = re.sub("[" + full[0].upper() + full[0].lower() + "]" + re.escape(full[1:]), self.label(pid), s)
        if not spoken:
            held: list[str] = []
            for pid, r in self.rows.items():
                if pid not in self.met and pid != self.viewer and r["name"]:
                    s = re.sub(rf"\b{re.escape(str(r['name']).split()[0])}'s (?=(?:Repair )?[Yy]ard\b)", "the ", s)

            def _hold(m: re.Match[str]) -> str:
                held.append(m.group(0))
                return f"\x00{len(held) - 1}\x00"

            for name in self.places:
                s = re.sub(re.escape(name), _hold, s)
            for pid, r in self.rows.items():
                if pid in self.met or pid == self.viewer or not r["name"]:
                    continue
                first = str(r["name"]).split()[0]
                if len(first) < 3 or first in ("Captain",) or first not in s:
                    continue
                who = "the " + short_look(r["appearance"])
                s = re.sub(rf"\b{re.escape(first)}\b", who, s)
            s = re.sub("\x00(\\d+)\x00", lambda m: held[int(m.group(1))], s)
        return upper_first(s) if s[:4] == "the " and str(value or "")[:4] != "the " else s


def safe(eng: Engine, data: Any) -> Any:
    """Gate 1: the engine's own viewer projection."""
    return project_output_for_viewer(eng.conn, eng._player_id(), data, storyteller=False)


# ---------- places ----------


def way(eng: Engine, a: str, b: str, now: str) -> list[str] | None:
    """The places a walk would pass, ending at `b`. Goes round closed buildings when it can."""
    if a == b:
        return []
    for check in (True, False):
        try:
            return [str(x) for x in find_route_plan(eng.conn, a, b, at_time=now, check_open=check)["route_ids"]]
        except RefusalError:
            continue
    return None


def walk(eng: Engine, a: str | None, b: str | None, now: str) -> int | None:
    """Minutes on foot."""
    if not a or not b:
        return None
    if a == b:
        return 0
    for check in (True, False):
        try:
            return int(find_route_plan(eng.conn, a, b, at_time=now, check_open=check)["total_minutes"])
        except RefusalError:
            continue
    return None


def known_place_ids(eng: Engine) -> set[str]:
    """Places told of at the start, places visited, and doors seen from a visited place."""
    conn = eng.conn
    row = conn.execute("SELECT value FROM state_meta WHERE key = 'content_bundle_json'").fetchone()
    opening: dict[str, Any] = {}
    if row is not None:
        try:
            opening = json.loads(row["value"]).get("opening") or {}
        except (ValueError, AttributeError):
            opening = {}
    known = {str(p) for p in opening.get("known_places") or []}
    known |= {str(c["location_id"]) for c in list_courses(conn, eng._player_id(), eng._current_time()) if c.get("location_id")}  # public lists
    visited = visited_place_ids(eng)
    known |= visited
    if "hiring-hall" in visited:  # its walls list every open station shift and where to report for it
        known |= {str(r["location_id"]) for r in conn.execute("SELECT DISTINCT location_id FROM jobs WHERE status = 'open' AND job_kind = 'shift'")}
    for r in conn.execute("SELECT from_place_id, to_place_id FROM routes").fetchall():
        if str(r["from_place_id"]) in visited:
            known.add(str(r["to_place_id"]))
    return known


def visited_place_ids(eng: Engine) -> set[str]:
    pid = eng._player_id()
    out: set[str] = set()
    for r in eng.conn.execute(
        "SELECT location_id, payload_json FROM events WHERE event_type = 'person_moved' AND actor_id = ?", (pid,)
    ).fetchall():
        p = json.loads(r["payload_json"])
        for k in ("from_place_id", "to_place_id"):
            if p.get(k):
                out.add(str(p[k]))
    here = eng._player_row()["location_id"]
    if here:
        out.add(str(here))
    return out


def next_opening(place: Any, now: str) -> str | None:
    """When a closed place next opens, within a week."""
    t = now
    for _ in range(7 * 48):
        nxt = parse_sim_time(t)
        t = add_duration(t, minutes=30 - nxt.minute % 30)
        if is_place_open(place, t)[0]:
            return t
    return None


def closes_at(place: Any, now: str) -> str | None:
    if not is_place_open(place, now)[0] or not place["open_hours_json"]:
        return None
    t = now
    for _ in range(48):
        nxt = parse_sim_time(t)
        t = add_duration(t, minutes=30 - nxt.minute % 30)
        if not is_place_open(place, t)[0]:
            return t
    return None


def place_line(eng: Engine, place_id: str, here: str | None, now: str) -> dict[str, Any]:
    r = eng.conn.execute("SELECT * FROM places WHERE id = ?", (place_id,)).fetchone()
    mins = walk(eng, here, place_id, now)
    arrive = add_duration(now, minutes=mins or 0)
    ok = is_place_open(r, arrive)[0]
    out = {
        "id": place_id,
        "name": str(r["name"]),
        "area": DISTRICTS.get(str(r["district"]), upper_first(str(r["district"] or "").replace("-", " "))),
        "walk": mins,
        "hours": hours(eng_hours(r)),
        "open": ok,
    }
    if not ok:
        nxt = next_opening(r, arrive)
        out["opens"] = day_clock(nxt, now) if nxt else None
        out["opens_at"] = nxt
    return out


def eng_hours(place_row: Any) -> str:
    from methuselah.world import format_open_hours

    return format_open_hours(place_row["open_hours_json"])


def map_view(eng: Engine) -> dict[str, Any]:
    now = eng._current_time()
    here = eng._player_row()["location_id"]
    known = known_place_ids(eng)
    visited = visited_place_ids(eng)
    places = []
    for pid in sorted(known):
        if eng.conn.execute("SELECT 1 FROM places WHERE id = ?", (pid,)).fetchone() is None:
            continue
        item = place_line(eng, pid, here, now)
        x, y = MAP_AT.get(pid, (50, 60))
        tx, ty = MAP_TALL.get(pid, (90, 126))
        item.update({"x": x, "y": y, "tx": tx, "ty": ty, "here": pid == here, "visited": pid in visited})
        if pid in visited:
            r = eng.conn.execute("SELECT description, gravity_g FROM places WHERE id = ?", (pid,)).fetchone()
            item["about"] = str(r["description"] or "")
            item["gravity"] = r["gravity_g"]
        places.append(item)
    links = []
    seen = set()
    for r in eng.conn.execute("SELECT from_place_id, to_place_id, travel_minutes FROM routes").fetchall():
        a, b = sorted((str(r["from_place_id"]), str(r["to_place_id"])))
        if (a, b) in seen or a not in known or b not in known:
            continue
        seen.add((a, b))
        links.append({"a": a, "b": b, "walk": int(r["travel_minutes"])})
    ids = sorted({p["id"] for p in places})
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            path = way(eng, a, b, now)
            if path and len(path) > 1 and not set(path[:-1]) & known:
                links.append({"a": a, "b": b, "walk": walk(eng, a, b, now), "via": True})  # the way runs through places not seen yet
    return {"places": places, "links": links}


# ---------- actions ----------


def _dur_minutes(text: Any) -> int | None:
    m = re.match(r"^(\d+)\s*([mh])", str(text or ""))
    if not m:
        return None
    return int(m.group(1)) * (60 if m.group(2) == "h" else 1)


def public_id(text: str, who: People) -> str:
    """An engine id with any person's own id in it swapped for the ref the client knows them by."""
    return ":".join((who.ref(x) or x) if x in who.rows else x for x in text.split(":"))


def engine_id(text: str, who: People) -> str:
    """The other way round, for an id that came back from the client."""
    back = {who.ref(pid): pid for pid in who.rows}
    return ":".join(back.get(x, x) for x in text.split(":"))


def offers_here(scene: dict[str, Any], jobs: dict[str, Any], who: People, now: str) -> list[dict[str, Any]]:
    """Everything the engine can sell, start or teach in this room, as plain cards."""
    info = {str(j["id"]): j for j in (jobs.get("available") or []) + (jobs.get("active") or [])}
    out: list[dict[str, Any]] = []
    for i, a in enumerate(scene.get("available_here") or []):
        kind = str(a.get("kind") or "action")
        argv = [str(x) for x in a.get("command") or []]
        if argv[:2] == ["job", "work"]:
            continue  # the shift strip handles work in progress
        mins = _dur_minutes(a.get("duration"))
        item: dict[str, Any] = {
            "key": "|".join(public_id(x, who) for x in argv),
            "kind": kind,
            "title": upper_first(plain(who.text(a.get("name"))).rstrip(".").replace(" \u2014 ", ": ")),
            "cost": int(a.get("price_scrip") or 0),
            "pay": int(a.get("pay_scrip") or 0),
            "mins": mins,
            "with": who.ref(a.get("with")) if a.get("with") else None,
            "ok": True,
            "why": "",
            "note": plain(who.text(a.get("note"))) if a.get("note") else "",
        }
        spot = (scene.get("place") or {}).get("name")
        if spot and kind not in ("job", "passage"):
            item["title"] = item["title"].replace(f" at {spot}", "")
        if a.get("terms"):
            t = a["terms"]
            item["pay"], item["base"], item["place_id"] = int(t["pay"]), int(t["base"]), (scene.get("place") or {}).get("id")
            item["note"] = (f"{t['base']}, and {t['bonus']} for clean parts" if t["bonus"] else f"{t['base']}, less {t['docked']} for the parts a fast strip spoils")
        if kind in ("job", "passage"):
            j = info.get(str(a.get("id"))) or {}
            item["kind"] = "work" if kind == "job" else "ship"
            item["job"] = str(a.get("id"))
            item["note"] = plain(who.text(j.get("notes") or a.get("note") or ""))
            item["meal"] = bool(j.get("includes_meal"))
            if kind == "job":
                item["pay"] = pay_now(who.eng, str(a.get("id")), item["pay"], now)
            item["partial"] = bool(j.get("partial_pay_allowed", True))
            if not j.get("qualified", True):
                item["ok"] = False
                item["why"] = needs(j.get("missing_proof"), who)
            if kind == "passage":
                item["title"] = job_title(j.get("title") or a.get("name") or "")
            if j.get("due_at"):
                item["due"] = day_clock(j["due_at"], now)
        elif kind == "teacher":
            if a.get("bench_hours"):
                item["note"] = f"Lessons of 3 hours at {a.get('workplace')}, {hours(a.get('bench_hours'))}."
                if not item["cost"]:
                    item["title"] = item["title"].replace("Apprenticeship training in", "Lesson:")
                else:
                    item["note"] += " The fee can be waived if they trust you."
        elif kind == "course":
            shut = lesson_shut(who.eng, str(a.get("id")), now)
            if shut:
                item["ok"], item["why"] = False, shut
            bits = []
            if a.get("drills_required") and not a.get("drills_done"):
                bits.append(f"{a['drills_required']} drill days of {a.get('drill_hours', 4)} hours")
            if a.get("exam_minutes"):
                bits.append(f"a {minutes(a['exam_minutes'])} exam")
            item["note"] = (upper_first(" and ".join(bits)) + "." if bits else "") + (
                " " + plain(who.text(a["note"])) if a.get("note") else ""
            )
            if a.get("retake_fee"):
                item["note"] += f" A retake costs {a['retake_fee']}."
        elif kind == "lodging":
            item["title"] = "Pay for a night in " + str(a.get("name") or "").split("(")[-1].rstrip(")")
        purse = int((scene.get("player") or {}).get("money") or 0)
        if item["ok"] and item["cost"] > purse and kind != "teacher":  # a teacher may waive the fee
            item["ok"], item["why"] = False, f"It costs {item['cost']} scrip, and you have {purse}."
        out.append(item)
    order = {"request": 0, "action": 1, "repair": 1, "work": 2, "food": 3, "lodging": 4, "salvage": 5, "board_item": 6,
             "rental": 7, "course": 8, "teacher": 9, "ship": 10}
    out.sort(key=lambda o: (order.get(o["kind"], 11), not o["ok"]))
    return out


def pay_now(eng: Engine, job_id: str, base: int, now: str) -> int:
    """What a shift pays this player today, skill and all: the figure the ledger will show."""
    r = eng.conn.execute("SELECT skill_id, job_kind FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if r is None or not r["skill_id"] or r["job_kind"] == "berth":
        return base
    return int(round(base * skill_pay_multiplier(effective_skill_rank(eng.conn, eng._player_id(), str(r["skill_id"]), now))))


def lesson_shut(eng: Engine, course_id: str, now: str) -> str:
    """Why a paid drill or exam cannot start this minute. Empty when it can, or when the player has not enrolled."""
    c = next((x for x in list_courses(eng.conn, eng._player_id(), now) if x["id"] == course_id), None)
    if c is None or not c["enrollment"]:
        return ""
    row = eng.conn.execute("SELECT last_drill_day FROM course_enrollments WHERE id = ?", (c["enrollment"]["id"],)).fetchone()
    drilling = c["enrollment"]["drills_done"] < c["enrollment"]["drills_required"]
    if drilling and str(row["last_drill_day"] or "") == now[:10]:
        return "You have done today's drill. The next is tomorrow."
    place = eng.conn.execute("SELECT * FROM places WHERE id = ?", (c["location_id"],)).fetchone()
    span = c["drill_hours"] * 60 if drilling else c["exam_minutes"]
    if not check_place_open_for_span(place, now, span)[0]:
        shut = closes_at(place, now)
        return f"It takes {minutes(span)}, and {place['name']} closes at {clock(shut)}." if shut else f"{place['name']} is shut."
    return ""


def proof_held(eng: Engine, job_id: str, now: str) -> str:
    """Which of the player's papers opens a job that asks for some."""
    r = eng.conn.execute("SELECT requires_json FROM jobs WHERE id = ?", (job_id,)).fetchone()
    req = json.loads(r["requires_json"] or "{}") if r else {}
    me, out, who = eng._player_id(), [], People(eng)
    if req.get("certificate"):
        out.append("your " + next((c["name"] for c in list_courses(eng.conn, me, now) if c["id"] == req["certificate"]), "certificate"))
    for clause in req.get("or_proof") or []:
        if not _check_single_proof_clause(eng.conn, clause, me, now)[0]:
            continue
        if clause.get("reference_from"):
            out.append(f"{who.label(clause['reference_from'])}'s written reference")
        elif clause.get("skill"):
            out.append("your skill")
        elif clause.get("min_completed_jobs"):
            out.append("the shifts you have done")
        elif clause.get("apprentice_of"):
            out.append(f"your apprenticeship with {who.label(clause['apprentice_of'])}")
        break
    return "Open to you by " + " and ".join(out) + "." if out else ""


def needs(missing: Any, who: People) -> str:
    items = [re.sub(r"\s*\((?:currently|you are)[^)]*\)", "", who.text(m)) for m in missing or []]
    for c in list_courses(who.eng.conn, who.viewer, who.eng._current_time()):
        items = [x.replace(f"a valid {c['id'].replace('-', ' ')}", f"the {c['name']}") for x in items]
    return "Needs " + "; ".join(items) + "." if items else "You do not qualify for this yet."


def actions(scene: dict[str, Any]) -> set[str]:
    return {str(a.get("id")) for a in scene.get("actions") or []}


# ---------- the main state ----------


OPENING_AKA = {"wanjiru-lindqvist": "woman behind the noodle counter, cook, server", "tunde-bhatt": "young dock loader, off shift"}


def person_card(p: dict[str, Any], who: People) -> dict[str, Any]:
    ref = str(p.get("ref") or who.ref(p.get("id")) or "")
    met = who.is_met(ref)
    doing = str(p.get("seen_as") or "").strip()
    m = re.match(r"^at work \((.+)\)$", doing, re.IGNORECASE)
    job = ""
    if m:
        doing, job = "At work", upper_first(m.group(1))
    if doing.lower() in ("around here", "here"):
        doing = ""
    card = {
        "ref": ref,
        "met": met,
        "name": who.label(ref) if met else None,
        "label": upper_first(who.label(ref)),
        "about": who.looks(ref),
        "doing": upper_first(doing),
        "job": job,
    }
    aka = OPENING_AKA.get(str((who.row(ref) or {"id": ""})["id"]))
    if aka:
        card["aka"] = aka  # how the opening text describes them, so those words work when typed
    bond = ((p.get("memory") or {}).get("bond") or {}).get("standing")
    if met and bond:
        card["bond"] = str(bond)
    life = p.get("life_now") or {}
    if life.get("visible_sign"):
        card["sign"] = stop(upper_first(who.text(life["visible_sign"])))
    return card


def state(eng: Engine) -> dict[str, Any]:
    """The whole main screen for one player."""
    scene = safe(eng, eng.scene())
    status = safe(eng, eng.status())
    jobs = safe(eng, eng.job_list())
    who = People(eng)
    now = str(scene["time"])
    row = eng._player_row()
    here = str(row["location_id"] or "") or None
    aboard = row["ship_id"] is not None or here is None
    pl = scene.get("place") or {}
    place_row = eng.conn.execute("SELECT * FROM places WHERE id = ?", (here,)).fetchone() if here else None

    place: dict[str, Any] = {
        "id": here,
        "name": str(pl.get("name") or ""),
        "area": DISTRICTS.get(str(pl.get("district") or ""), ""),
        "gravity": pl.get("gravity_g"),
        "about": str(pl.get("description") or ""),
        "hours": hours(pl.get("open_hours")),
        "crowd": str((scene.get("crowd") or {}).get("summary") or ""),
        "aboard": bool(aboard),
        "exits": [],
    }
    if aboard:
        ship = eng.conn.execute("SELECT name, status FROM ships WHERE id = ?", (row["ship_id"],)).fetchone()
        place["name"] = f"Aboard {ship['name']}" if ship else "In transit"
        place["about"] = "The ship is under way. Your berth, your bunk and the same few faces until it docks." if ship else ""
    elif place_row is not None:
        shut = closes_at(place_row, now)
        place["closes"] = day_clock(shut, now) if shut else None
        place["open"] = is_place_open(place_row, now)[0]
        staff = pl.get("staffing") or {}
        if staff and not staff.get("staffed", True):
            place["unstaffed"] = "Nobody is behind the counter." + (
                f" Someone is due at {staff['next_staffed_at']}." if staff.get("next_staffed_at") else ""
            )
        place["exits"] = [place_line(eng, str(e["to"]), here, now) for e in pl.get("exits") or []]

    bunk = status.get("bunk") or {}
    living = status.get("living") or {}
    me = {
        "name": str((status.get("player") or {}).get("name") or ""),
        "alive": row["status"] == "alive",
        "money": int((status.get("player") or {}).get("money") or 0),
        "bunk": {
            "place": bunk.get("place_name"),
            "place_id": bunk.get("place_id"),
            "unit": bunk.get("unit"),
            "nights": int(bunk.get("nights_left") or 0),
            "rate": int(bunk.get("nightly_rate") or 0),
            "locked": int(bunk.get("nights_left") or 0) < 1 and (str(living.get("housing") or "bunk") != "bunk" or "rent" in refusals(eng.conn, str(row["id"]))),
            "here": bool(here and bunk.get("place_id") == here),
        },
        "food": {
            "state": str(living.get("hunger") or "fed"),
            "meals_today": int(living.get("meals_today") or 0),
            "daily": int(living.get("daily_food_rate") or 0) + int(living.get("daily_utility_rate") or 0),
            "tab": int(living.get("counter_tab") or 0),
            "note": plain(living.get("work_note")) if living.get("work_note") else "",
        },
        "items": [str(x.get("name") or x.get("label") or x) if isinstance(x, dict) else str(x)
                  for x in (scene.get("player") or {}).get("items") or []],
    }

    state_of = safe(eng, eng.standing())
    me["refusing"] = [w for w in ("rent", "food", "utilities") if w in refusals(eng.conn, str(row["id"]))]
    me["body"] = str(state_of.get("body") or "")
    me["drunk"] = str(state_of.get("drunk") or "")
    me["carrying"] = [str(x) for x in state_of.get("carrying") or []]
    me["items"] = me["items"] + [x for x in me["carrying"] if x not in me["items"]]
    if state_of.get("flag"):
        why = plain(who.text(state_of["flag"].get("why"))).rstrip(".")
        me["flag"] = {"until": day_clock(state_of["flag"].get("until"), now), "why": why[:1].lower() + why[1:]}
    me["barred"] = [{"place": place_name(eng, b["place"]), "until": day_clock(b["until"], now)} for b in state_of.get("barred") or []]
    for e in place["exits"]:
        shut_out = next((b for b in state_of.get("barred") or [] if b["place"] == e["id"]), None)
        if shut_out:
            e["barred"] = day_clock(shut_out["until"], now)

    shift = None
    active: list[dict[str, Any]] = []
    for j in jobs.get("active") or []:
        item = {
            "id": str(j["id"]),
            "title": job_title(j.get("title") or ""),
            "kind": str(j.get("kind")),
            "pay": int(j.get("pay") or 0),
            "place": place_name(eng, j.get("place")),
            "place_id": j.get("place"),
            "due": day_clock(j["due_at"], now) if j.get("due_at") else None,
            "to": place_name(eng, j.get("destination")) if j.get("destination") else None,
            "to_id": j.get("destination"),
        }
        if item["to_id"] and here:
            item["walk"] = walk(eng, here, str(item["to_id"]), now)
        active.append(item)
        if item["kind"] == "shift":
            shift = dict(item)
            shift.update(
                {
                    "worked": int(j.get("minutes_worked") or 0),
                    "left": int(j.get("minutes_remaining") or 0),
                    "ends_at": j.get("ends_at"),
                    "ends": day_clock(j.get("ends_at"), now),
                    "here": j.get("place") == here,
                    "leave_pay": int(j.get("partial_pay_if_leave_now") or 0),
                }
            )

    notes = [
        {
            "id": str(n.get("note")),
            "text": stop(upper_first(who.text(belief(eng, n.get("belief"))))),
            "from": source_line(n.get("source"), who),
            "when": day_clock(n.get("time"), now),
        }
        for n in known_facts_for_viewer(eng.conn, who.viewer)
    ]

    offers = offers_here(scene, jobs, who, now) if not aboard or scene.get("active_salvage") else []
    if state_of.get("treat"):
        fee = int(state_of["treat"])
        ok = fee <= me["money"]
        offers.insert(0, {"key": "deed|mend", "kind": "action", "title": "Have your cuts seen to", "cost": fee, "pay": 0, "mins": 40, "with": None, "ok": ok,
                          "why": "" if ok else f"You have {me['money']} scrip.", "note": ""})
    return {
        "time": now,
        "me": me,
        "place": place,
        "people": [person_card(p, who) for p in scene.get("people") or []],
        "offers": offers,
        "ships": [
            {"name": str(s.get("name")), "run": str(s.get("destination") or "").replace(" - ", " to "),
             "kind": str(s.get("ship_kind") or "")}
            for s in scene.get("ships") or []
        ],
        "posted": posted(scene, who),
        "shift": shift,
        "jobs": active,
        "due": due_items(eng, status, active, who, now, here),
        "owed": owed(eng, status, scene, who, now),
        "notes": notes,
        "salvage": salvage_view(scene.get("active_salvage"), who),
        "water": str((scene.get("water_market") or {}).get("headline") or ""),
        "meeting": meeting(scene.get("active_appointment"), who),
        "day": day_view(eng, now, place_row, shift, status, who),
        "known": len(who.met),
    }


def job_title(raw: Any) -> str:
    t = str(raw or "")
    return upper_first(t if " " in t else t.replace("-", " "))


def belief(eng: Engine, raw: Any) -> str:
    text = str(safe(eng, {"belief": raw})["belief"] or "")
    return re.sub(r"^Believes false:\s*", "You are told it is not so that ", text)


def place_name(eng: Engine, pid: Any) -> str | None:
    r = eng.conn.execute("SELECT name FROM places WHERE id = ?", (str(pid or ""),)).fetchone()
    return str(r["name"]) if r else None


def meeting(a: Any, who: People) -> dict[str, Any] | None:
    if not isinstance(a, dict):
        return None
    return {"with": who.label(who.ref(a.get("with_person_id")) or a.get("with")), "words": str(a.get("promised_words") or "")}


def source_line(source: Any, who: People) -> str:
    s = str(source or "").strip()
    if not s:
        return ""
    s = re.sub(r"^(?:told[ _]by|from)[:\s]+", "", s)
    kind, _, rest = s.partition(":")
    if kind in ("document", "witnessed", "overheard", "public", "personal"):
        spot = place_name(who.eng, rest.split(":")[0]) if rest and kind != "personal" else ""
        said = {"document": "On paper", "witnessed": "Seen with your own eyes", "overheard": "Overheard", "public": "Public talk",
                "personal": "First hand"}[kind]
        return said + (f" at {spot}" if spot else "")
    if s.lower() == "private source":
        return "Told in confidence"
    if who.row(s) is not None:
        return upper_first(who.label(s))
    s = who.text(s.replace("_", " "))
    return upper_first(s)


def posted(scene: dict[str, Any], who: People) -> list[dict[str, Any]]:
    """Things anyone standing here could read or notice."""
    out = []
    for n in scene.get("notices") or []:
        out.append({"kind": "notice", "text": stop(who.text(n.get("text"))), "when": day_clock(n.get("time"), scene["time"])})
    for n in scene.get("place_notices") or []:
        out.append({"kind": "notice", "text": stop(who.text(n.get("text")))})
    for n in scene.get("noticed") or []:
        out.append({"kind": "sight", "text": stop(who.text(n.get("cue")))})
    for n in scene.get("public_records") or []:
        if isinstance(n, dict):
            text = n.get("summary") or n.get("text") or n.get("title")
            if text:
                out.append({"kind": "record", "text": stop(who.text(text))})
    return out


def salvage_view(run: Any, who: People) -> dict[str, Any] | None:
    if not isinstance(run, dict):
        return None
    return {
        "wreck": str(run.get("wreck_name") or run.get("name") or "the wreck"),
        "about": who.text(run.get("exterior") or run.get("summary") or run.get("official_summary") or ""),
    }


# ---------- money and time owed ----------


def due_items(
    eng: Engine, status: dict[str, Any], active: list[dict[str, Any]], who: People, now: str, here: str | None
) -> list[dict[str, Any]]:
    """Dated things that need the player, soonest first."""
    out: list[dict[str, Any]] = []
    from methuselah.appointments import list_open_appointments

    appt_ids = set()
    for a in list_open_appointments(eng.conn, who.viewer):
        appt_ids.add(a["id"])
        away = walk(eng, here, a["place_id"], now) or 0
        meeting_up = re.search(r"\b(?:meet|come|see (?:you|them|her|him)|be (?:back|here|there|at)|return|visit|join|stop by|show up)\b",
                               str(a["promised_words"]), re.IGNORECASE)
        if not meeting_up:  # a promise with a date, not a meeting
            out.append({"kind": "promise", "id": a["id"], "at": a["meet_at"], "when": day_clock(a["meet_at"], now),
                        "text": f"You promised {who.label(a['with_person_id'])}: {who.text(a['promised_words'])}"})
            continue
        out.append(
            {
                "kind": "meet",
                "id": a["id"],
                "at": a["meet_at"],
                "when": day_clock(a["meet_at"], now),
                "text": f"Meet {who.label(a['with_person_id'])} at {a['place_name']}",
                "walk": away,
                "leave_by": day_clock(add_duration(a["meet_at"], minutes=-away), now) if away else None,
                "place_id": a["place_id"],
            }
        )
    for j in status.get("jobs") or []:
        if j.get("due_at"):
            act = next((x for x in active if x["id"] == j["id"]), {})
            away = int(act.get("walk") or 0)
            to = act.get("to")
            out.append(
                {
                    "kind": "job",
                    "id": j["id"],
                    "at": j["due_at"],
                    "when": day_clock(j["due_at"], now),
                    "text": f"{j['title']}" + (f", to {to}" if to and to not in str(j["title"]) else ""),
                    "walk": away,
                    "leave_by": day_clock(add_duration(j["due_at"], minutes=-away), now) if away else None,
                    "place_id": act.get("to_id"),
                }
            )
    for p in status.get("promises") or []:
        if p.get("due_at") and p["id"] not in appt_ids:
            mine = who.row(p.get("by")) is None or str((who.row(p.get("by")) or {"id": ""})["id"]) == who.viewer
            other = who.label(p.get("to") if mine else p.get("by"))
            out.append(
                {
                    "kind": "promise",
                    "id": p["id"],
                    "at": p["due_at"],
                    "when": day_clock(p["due_at"], now),
                    "text": f"You promised {other}: {who.text(p['text'])}" if mine else f"{upper_first(other)} promised you: {who.text(p['text'])}",
                }
            )
    for d in status.get("debts") or []:
        if d.get("due_at"):
            out.append({"kind": "debt", "id": str(d.get("id") or ""), "at": d["due_at"], "when": day_clock(d["due_at"], now),
                        "text": f"Pay back {d['remaining']} scrip"})
    for item in status.get("due_next") or []:
        if str(item.get("label", "")).startswith("Bunk paid"):
            at = nights_end(now, int((status.get("bunk") or {}).get("nights_left") or 1))
            out.append({"kind": "bunk", "id": "bunk", "at": at, "when": day_clock(at, now),
                        "text": "Your paid bunk nights run out"})
        elif str(item.get("label", "")).startswith("Contract"):
            out.append({"kind": "contract", "id": item["label"], "at": item["at"], "when": day_clock(item["at"], now),
                        "text": who.text(re.sub(r"\s*\((offered|active)\)$", "", item["label"]))})
    bunk = status.get("bunk") or {}
    if bunk.get("place_id") and not int(bunk.get("nights_left") or 0) and "rent" not in refusals(eng.conn, who.viewer):
        at = next_evening_2355(now)
        out.append({"kind": "bunk", "id": "rent", "at": at, "when": day_clock(at, now), "text": f"Tonight's bunk, {int(bunk.get('nightly_rate') or 18)} scrip"})
    out.sort(key=lambda x: str(x["at"]))
    return out


def owed(eng: Engine, status: dict[str, Any], scene: dict[str, Any], who: People, now: str) -> list[dict[str, Any]]:
    """Money and promises outstanding in both directions."""
    out: list[dict[str, Any]] = []
    tab = int((status.get("living") or {}).get("counter_tab") or 0)
    if tab:
        out.append({"dir": "out", "amount": tab, "text": "Your tab at the counter"})
    held = refusals(eng.conn, who.viewer).get("utilities")
    if held and held.get("days"):
        out.append({"dir": "out", "amount": 3 * int(held["days"]), "text": "Water and power you will not pay for"})
    for d in status.get("debts") or []:
        mine = str(d.get("debtor") or d.get("debtor_id") or who.viewer) == who.viewer
        out.append({"dir": "out" if mine else "in", "amount": int(d.get("remaining") or 0),
                    "text": who.text(d.get("reason") or "Debt"), "when": day_clock(d.get("due_at"), now)})
    for c in scene.get("contracts") or []:
        if c.get("status") == "active" and c.get("your_share"):
            out.append({"dir": "in", "amount": int(c["your_share"]), "text": who.text(c.get("title")),
                        "when": day_clock(c.get("expires_at"), now)})
    for j in scene.get("active_jobs") or []:
        out.append({"dir": "in", "amount": int(j.get("pay") or 0),
                    "text": job_title(j.get("title") or ""),
                    "when": "on return" if j.get("kind") == "berth" else "when done"})
    return out


def day_view(eng: Engine, now: str, place_row: Any, shift: Any, status: dict[str, Any], who: People) -> dict[str, Any]:
    """Blocks for the day strip: today only, in minutes from midnight."""
    wd, cur = weekday_and_minutes(now)
    midnight = add_duration(now, minutes=-cur)
    blocks: list[dict[str, Any]] = []
    if shift and shift.get("ends_at"):
        end = seconds_between(midnight, shift["ends_at"]) // 60
        blocks.append({"kind": "shift", "from": max(0, cur - int(shift["worked"])), "to": min(1440, end), "text": shift["title"]})
    for r in eng.conn.execute(
        "SELECT sim_time, payload_json FROM events WHERE event_type = 'job_worked' AND actor_id = ? AND sim_time >= ?",
        (who.viewer, midnight),
    ).fetchall():
        p = json.loads(r["payload_json"])
        jr = eng.conn.execute("SELECT title, duration_hours, job_kind FROM jobs WHERE id = ?", (p.get("job_id"),)).fetchone()
        if jr is None or jr["job_kind"] != "shift":
            continue
        end = weekday_and_minutes(r["sim_time"])[1]
        blocks.append({"kind": "done", "from": max(0, end - int(jr["duration_hours"]) * 60), "to": end, "text": str(jr["title"])})
    marks = []
    for item in due_items(eng, status, [], who, now, None):
        at = seconds_between(midnight, item["at"]) // 60
        if 0 <= at < 1440:
            marks.append({"at": at, "kind": item["kind"], "text": item["text"]})
    opening = None
    if place_row is not None and place_row["open_hours_json"]:
        spans = [m for m in range(0, 1440, 30) if is_place_open(place_row, add_duration(midnight, minutes=m))[0]]
        if spans and len(spans) < 48:
            opening = {"from": spans[0], "to": spans[-1] + 30}
    return {"midnight": midnight, "weekday": wd, "blocks": blocks, "marks": marks, "open": opening}


# ---------- the other pages ----------


def people_view(eng: Engine, seen_at: dict[str, Any] | None = None) -> dict[str, Any]:
    """Everyone the player has met, and only what the player has seen or been told."""
    from methuselah.details_and_requests import person_details_list, person_memory_for_viewer

    who = People(eng)
    now = eng._current_time()
    listed = safe(eng, eng.people(show_all=True)).get("people") or []
    out = []
    for p in listed:
        ref = str(p.get("ref") or who.ref(p.get("id")) or "")
        r = who.row(ref)
        if r is None or str(r["id"]) not in who.met:
            continue
        full = eng.conn.execute("SELECT * FROM people WHERE id = ?", (r["id"],)).fetchone()
        mem = safe(eng, {"m": person_memory_for_viewer(eng.conn, who.viewer, full, who.met, sim_time=now)}).get("m") or {}
        seen = eng.conn.execute(
            "SELECT sim_time, location_id FROM events WHERE event_type = 'dialogue_talked' AND actor_id = ?"
            " AND json_extract(payload_json, '$.person_id') = ? ORDER BY seq DESC LIMIT 1",
            (who.viewer, r["id"]),
        ).fetchone()
        room = (seen_at or {}).get(ref)
        if room and (seen is None or str(room["at"]) > str(seen["sim_time"])):  # being in one room counts, whether or not you spoke
            seen = {"sim_time": room["at"], "location_id": room["place"]}
        card = person_card(p, who) if p.get("here") else {
            "ref": ref, "met": True, "name": str(r["name"]), "label": str(r["name"]), "about": who.looks(ref), "doing": "",
        }
        ship = p.get("ship_name") or p.get("ship")
        card.update(
            {
                "here": bool(p.get("here")),
                "dead": p.get("status") not in (None, "alive"),
                "ship": str(ship) if isinstance(ship, str) else None,
                "met_when": day_clock(mem.get("met_at"), now),
                "met_where": mem.get("met_place"),
                "last_when": day_clock(seen["sim_time"], now) if seen else None,
                "last_where": place_name(eng, seen["location_id"]) if seen else None,
                "told_you": [stop(upper_first(who.text(t, spoken=True))) for t in mem.get("what_they_told_you") or []],
                "you_told": [stop(upper_first(who.text(t, spoken=True))) for t in mem.get("what_you_told_them") or []],
                "promises": [
                    {"text": who.text(x.get("text")), "mine": x.get("by") == "you", "status": str(x.get("status")),
                     "due": day_clock(x.get("due_at"), now)}
                    for x in mem.get("promises") or []
                ],
                "details": [
                    stop(upper_first(who.text(d.get("text"), spoken=True)))
                    for d in safe(eng, {"d": person_details_list(eng.conn, str(r["id"]))}).get("d") or []
                ],
                "said": [
                    {"you": str(x.get("player_said") or x.get("you") or ""), "they": str(x.get("npc_said") or x.get("they") or ""),
                     "when": day_clock(x.get("time"), now)}
                    for x in mem.get("last_exchanges") or []
                ],
            }
        )
        out.append(card)
    out.sort(key=lambda c: (not c["here"], c["label"]))
    return {"people": out}


def work_view(eng: Engine) -> dict[str, Any]:
    """Open jobs the player could know of, courses, skills and teachers."""
    who = People(eng)
    now = eng._current_time()
    here = eng._player_row()["location_id"]
    known = known_place_ids(eng)
    jobs = safe(eng, eng.job_list())
    out_jobs = []
    for j in jobs.get("available") or []:
        pid = str(j.get("place") or "")
        if pid not in known:
            continue
        pl = place_line(eng, pid, here, now)
        kind = str(j.get("kind"))
        out_jobs.append(
            {
                "id": str(j["id"]),
                "title": job_title(j.get("title") or ""),
                "kind": kind,
                "pay": pay_now(eng, str(j["id"]), int(j.get("pay") or 0), now),
                "mins": int(j.get("duration_hours") or 0) * 60,
                "place": pl["name"],
                "place_id": pid,
                "walk": pl["walk"],
                "open": pl["open"],
                "hours": pl["hours"],
                "opens": pl.get("opens"),
                "meal": bool(j.get("includes_meal")),
                "partial": bool(j.get("partial_pay_allowed", True)),
                "ok": bool(j.get("qualified", True)),
                "why": proof_held(eng, str(j["id"]), now) if j.get("qualified", True) else needs(j.get("missing_proof"), who),
                "note": plain(who.text(j.get("notes"))) if j.get("notes") else "",
                "here": pid == here,
                "due": day_clock(j.get("due_at"), now) if j.get("due_at") else None,
                "leaves": day_clock(j.get("departs_at"), now) if j.get("departs_at") else None,
            }
        )
    out_jobs += yard_lots(eng, known, here, now)
    for x in out_jobs:
        x["hourly"] = round(x["pay"] * 60 / x["mins"], 1) if x["mins"] and x["kind"] != "delivery" else None
    out_jobs.sort(key=lambda x: (not x["ok"], x["kind"] == "berth", x["walk"] if x["walk"] is not None else 999))
    courses = []
    for c in (safe(eng, eng.course_list()).get("courses") or []):
        enr = c.get("enrollment") or {}
        courses.append(
            {
                "name": str(c["name"]),
                "about": plain(who.text(c.get("description"))),
                "price": int(c.get("price") or 0),
                "retake": int(c.get("retake_fee") or 0),
                "place": str(c.get("location_name") or ""),
                "place_id": str(c.get("location_id") or ""),
                "drills": int(c.get("drills_required") or 0),
                "drill_hours": int(c.get("drill_hours") or 0),
                "exam": int(c.get("exam_minutes") or 0),
                "held": bool(c.get("certified")),
                "enrolled": bool(enr),
                "done": int(enr.get("drills_done") or 0),
            }
        )
    sk = safe(eng, eng.skills_view())
    skills = [
        {
            "name": str(s.get("name")),
            "rank": str(s.get("rank")),
            "step": RANK_WORDS.index(str(s.get("rank"))) if str(s.get("rank")) in RANK_WORDS else 0,
            "note": next_rank_words(eng, str(s.get("id")), now),
            "rusty": bool(s.get("staleness") and s.get("staleness") != "sharp"),
        }
        for s in sk.get("skills") or []
    ]
    teachers = []
    for m in safe(eng, eng.masters_list()).get("masters") or []:
        pid = str(m.get("workplace_id") or "")
        if pid not in known:
            continue
        teachers.append(
            {
                "who": upper_first(who.label(m.get("ref"))),
                "met": who.is_met(m.get("ref")),
                "skill": str(m.get("skill_name")),
                "rank": str(m.get("rank")),
                "place": str(m.get("workplace") or ""),
                "place_id": pid,
                "hours": hours(m.get("bench_hours")),
                "fee": int(m.get("typical_fee") or 0),
                "about": stop(who.text(m.get("reputation"))) if m.get("reputation") else "",
            }
        )
    return {
        "jobs": out_jobs,
        "courses": courses,
        "skills": skills,
        "ranks": list(RANK_WORDS),
        "certificates": [
            {"name": str(c.get("name")), "card": str(c.get("card_number") or ""), "issued": day_clock(c.get("issued_at"), None),
             "expires": day_clock(c.get("expires_at"), None) if c.get("expires_at") else None, "status": str(c.get("status") or "")}
            for c in sk.get("certificates") or []
        ],
        "references": [{"from": who.label(r.get("from")) if who.row(r.get("from")) else who.text(r.get("from")),
                        "text": stop(who.text(r.get("note")))} for r in sk.get("references") or []],
        "apprenticeships": [
            {"id": public_id(str(a.get("id")), who), "skill": str(a.get("skill_name")), "role": str(a.get("role")), "status": str(a.get("status")),
             "with": who.label(a.get("other")) if who.row(a.get("other")) else who.text(a.get("other")),
             "sessions": int(a.get("sessions_done") or 0)}
            for a in sk.get("apprenticeships") or []
        ],
        "teachers": teachers,
    }


def yard_lots(eng: Engine, known: set[str], here: str | None, now: str) -> list[dict[str, Any]]:
    """Salvage lots waiting at the yard, as rows for the work table."""
    from methuselah.salvage import SALVAGE_YARD_PLACE_ID, _player_salvage_ladder, _yard_lots_list, strip_pay, yard_lots_done_today

    if SALVAGE_YARD_PLACE_ID not in visited_place_ids(eng) or SALVAGE_YARD_PLACE_ID not in known:
        return []
    me, pl = eng._player_id(), place_line(eng, SALVAGE_YARD_PLACE_ID, here, now)
    done, ladder = yard_lots_done_today(eng.conn, me, now), _player_salvage_ladder(eng.conn, me, now)
    out = []
    for lot in _yard_lots_list(eng.conn):
        if lot["id"] in done or ladder["yard_lots_done"] < int(lot.get("requires_lots_done", 0)):
            continue
        for mode in ("careful", "fast"):
            t = strip_pay(eng.conn, me, lot, mode, now)
            out.append({"id": f"lot:{lot['id']}:{mode}", "title": f"{'Careful' if mode == 'careful' else 'Fast'} strip: {lot['name']}", "kind": "salvage", "pay": t["pay"],
                        "mins": int(lot[mode]["minutes"]), "place": pl["name"], "place_id": SALVAGE_YARD_PLACE_ID, "walk": pl["walk"], "open": pl["open"], "hours": pl["hours"],
                        "opens": pl.get("opens"), "meal": False, "partial": False, "ok": True,
                        "why": f"{t['base']}, and {t['bonus']} for clean parts" if t["bonus"] else f"{t['base']}, less {t['docked']} for spoiled parts",
                        "note": "", "here": here == SALVAGE_YARD_PLACE_ID, "due": None, "leaves": None})
    return out


def trades(eng: Engine) -> dict[str, str]:
    """Every trade the station has, by name."""
    from methuselah.skills import skill_catalog

    return {str(v.get("name", k)): str(k) for k, v in sorted(skill_catalog(eng.conn).items())}


def hours_to(eng: Engine, skill_id: str, name: str, goals: list[str]) -> str:
    """How much real work lies between the player and a rank, by the same sums the work itself uses."""
    from methuselah.skills import effective_skill_state, compute_practice_gain

    st = effective_skill_state(eng.conn, eng._player_id(), skill_id, eng._current_time())
    level, peak, at = float(st["level"]), float(st["peak_level"]), RANK_WORDS.index(str(st["rank"]))
    least = {n: float(m) for n, m, _ in SKILL_RANKS}
    want = [g for g in goals if RANK_WORDS.index(g) > at] or list(RANK_WORDS[at + 1: at + 2])
    if not want:
        return f"You are a {st['rank']} at {name}, and there is nothing above that."
    hours_, out = 0, []
    for g in want:
        while level < least[g] and hours_ < 2000:
            level += compute_practice_gain(current_level=level, peak_level=max(peak, level), difficulty=3, hours=4.0)
            hours_ += 4
        out.append(f"{hours_} hours to {g}" if hours_ < 2000 else f"years to {g}")
    return f"{name}: you are {'an' if str(st['rank'])[0] in 'aeiou' else 'a'} {st['rank']}, step {at + 1} of {len(RANK_WORDS)}. In ordinary shifts, about {' and '.join(out)}. A teacher makes it quicker, and easy work makes it slower."


def next_rank_words(eng: Engine, skill_id: str, now: str) -> str:
    """'About 24 hours of work to competent.'"""
    p = next_rank_progress(eng.conn, eng._player_id(), skill_id, now)
    if not p["next_rank"]:
        return "There is nothing above this."
    n = int(p["estimated_hours_to_next_rank"])
    return f"Next is {p['next_rank']}: about {n} hours of real work at it, less with a teacher."


def money_view(eng: Engine) -> dict[str, Any]:
    who = People(eng)
    now = eng._current_time()
    led = safe(eng, eng.ledger())
    own = set(led.get("balances") or {})
    bal = 0
    entries = []
    for e in sorted(led.get("entries") or [], key=lambda x: (str(x.get("time")), int(x.get("id") or 0))):
        delta = sum(int(x.get("delta") or 0) for x in e.get("lines") or [] if x.get("account") == who.viewer)
        if not delta:
            continue
        bal += delta
        desc = who.text(e.get("description") or e.get("type") or "")
        if e.get("type") == "opening":
            desc = "What you arrived with"
        entries.append({"at": e.get("time"), "day": day_label(e.get("time")), "when": clock(e.get("time")),
                        "text": ledger_words(desc), "delta": delta, "balance": bal})
    status = safe(eng, eng.status())
    scene_contracts = safe(eng, eng.contract_show()).get("contracts") or []
    living = status.get("living") or {}
    return {
        "balance": account_balance(eng.conn, who.viewer),
        "entries": entries,
        "daily": {
            "food": int(living.get("daily_food_rate") or 0),
            "utilities": int(living.get("daily_utility_rate") or 0),
            "bunk": int((status.get("bunk") or {}).get("nightly_rate") or 0),
        },
        "nights": int((status.get("bunk") or {}).get("nights_left") or 0),
        "contracts": [contract_card(c, who, now) for c in scene_contracts],
        "owed": owed(eng, status, {"contracts": scene_contracts, "active_jobs": safe(eng, eng.job_list()).get("active")}, who, now),
    }


def ledger_words(desc: str) -> str:
    desc = re.sub(r"\bWages for\b", "Pay for", desc)
    desc = re.sub(r"^Request reward: ", "Favour: ", desc)
    desc = re.sub(r"^Course enrollment: ", "Course: ", desc)
    desc = re.sub(r"^Daily living costs \(rations (\d+), water/power (\d+)\)", r"Living costs: food \1, water and power \2", desc)
    return upper_first(desc)


def day_label(iso: Any) -> str:
    t = parse_sim_time(str(iso))
    return f"{t.strftime('%A')} {t.day} {t.strftime('%B')}"


def contract_card(c: dict[str, Any], who: People, now: str) -> dict[str, Any]:
    signed = {str(x) for x in c.get("signed_by_list") or []}
    return {
        "id": str(c.get("id")),
        "title": who.text(c.get("title")),
        "status": str(c.get("status")),
        "amount": int(c.get("amount") or 0),
        "held": int(c.get("hold_balance") or 0),
        "terms": who.text(c.get("terms")),
        "with": [upper_first(who.label(p)) for p in c.get("parties") or [] if str(p) != who.viewer],
        "due": day_clock(c.get("expires_at"), now),
        "can_sign": c.get("status") == "offered" and who.viewer in {str(p) for p in c.get("parties") or []} and who.viewer not in signed,
    }


def boards_view(eng: Engine) -> dict[str, Any]:
    """The noticeboard where the player stands, and what this place has posted."""
    who = People(eng)
    now = eng._current_time()
    row = eng._player_row()
    known = known_place_ids(eng)
    posts = []
    if row["location_id"] and row["ship_id"] is None:
        for p in safe(eng, eng.board()).get("postings") or []:
            if p.get("status") not in (None, "active"):
                continue
            target = str(p.get("target_place") or "")
            posts.append(
                {
                    "id": str(p.get("id")),
                    "kind": str(p.get("category") or "").replace("_", " "),
                    "title": who.text(p.get("title")),
                    "text": who.text(p.get("text"), spoken=True),
                    "signed": who.text(p.get("signed"), spoken=True),
                    "price": int(p.get("price_scrip") or 0),
                    "claim": bool(p.get("claimable")) and target == row["location_id"],
                    "claimable": bool(p.get("claimable")),
                    "place": place_name(eng, target) if target in known else None,
                    "place_id": target if target in known else None,
                }
            )
    return {"place": place_name(eng, row["location_id"]), "posts": posts, "time": now}


def promises_view(eng: Engine) -> dict[str, Any]:
    who = People(eng)
    now = eng._current_time()
    out = []
    for p in safe(eng, eng.promise_list()).get("promises") or []:
        by = who.row(p.get("by"))
        mine = by is None or str(by["id"]) == who.viewer
        out.append(
            {
                "id": str(p["id"]),
                "mine": mine,
                "who": upper_first(who.label(p.get("to") if mine else p.get("by"))),
                "text": who.text(p.get("text")),
                "status": str(p.get("status")),
                "due": day_clock(p.get("due_at"), now),
                "made": day_clock(p.get("created_at"), now),
            }
        )
    contracts = [contract_card(c, who, now) for c in safe(eng, eng.contract_show()).get("contracts") or []]
    requests = []
    for r in safe(eng, eng.list_requests()).get("requests") or []:
        if r.get("status") == "noticed":
            continue  # nobody has asked yet
        requests.append(
            {
                "id": str(r.get("id")),
                "who": upper_first(who.label(r.get("person_ref") or r.get("ref") or r.get("person"))),
                "title": who.text(r.get("title")),
                "status": str(r.get("status")),
                "text": who.text(r.get("pitch") or r.get("outcome") or "", spoken=True),
            }
        )
    return {"promises": out, "contracts": contracts, "requests": requests}


def history_view(eng: Engine) -> dict[str, Any]:
    """The player's life so far, a day at a time. Talks with one person on one day fold into one line."""
    from methuselah.cli import _format_history_sentence

    who = People(eng)
    days: list[dict[str, Any]] = []
    talked: dict[tuple[str, str], dict[str, Any]] = {}
    skip = {"proposal_confirmed", "transcript_recorded", "job_progress", "person_exchange_recorded", "bunk_night_charged"}
    titles = {str(r["id"]): str(r["title"]) for r in eng.conn.execute("SELECT id, title FROM jobs").fetchall()}
    papers = ("course_enrolled", "course_drill_completed", "course_exam_recorded", "certificate_issued", "skill_practiced", "reference_granted")
    told = [x for x in safe(eng, eng.history(limit=100000)).get("events") or [] if x.get("type") not in papers]
    own = [{"seq": int(r["seq"]), "type": r["event_type"], "time": r["sim_time"], "actor": r["actor_id"], "place": r["location_id"], "payload": json.loads(r["payload_json"])}
           for r in eng.conn.execute(f"SELECT * FROM events WHERE event_type IN ({','.join('?' for _ in papers)}) AND ? IN (actor_id, json_extract(payload_json, '$.person_id')) ORDER BY seq", (*papers, who.viewer))]
    for ev in sorted(told + own, key=lambda x: int(x.get("seq") or 0)):
        et = str(ev.get("type"))
        if et in skip:
            continue
        day = day_label(ev.get("time"))
        if not days or days[-1]["day"] != day:
            days.append({"day": day, "lines": []})
        lines = days[-1]["lines"]
        p = ev.get("payload") or {}
        mine = str(ev.get("actor")) == who.viewer
        if et == "dialogue_talked" and mine:
            person = str(p.get("person_id") or "")
            key = (day, person)
            if key in talked:
                talked[key]["n"] += 1
                continue
            line = {"at": clock(ev.get("time")), "kind": "talk", "text": "Talked with " + who.label(person), "n": 1}
            talked[key] = line
            lines.append(line)
            continue
        if et == "person_moved" and mine:
            name = place_name(eng, p.get("to_place_id") or ev.get("place"))
            lines.append({"at": clock(ev.get("time")), "kind": "walk", "text": f"Walked to {name}", "n": 1})
            continue
        if et in ("job_taken", "job_worked", "job_ended") and mine:
            title = titles.get(str(p.get("job_id")), "a job")
            if et == "job_taken":
                text = f"Took on: {title}"
            elif et == "job_worked":
                text = f"Finished: {title}. Paid {int(p.get('pay') or 0)} scrip"
            else:
                text = f"Left before the end: {title}" if int(p.get("remaining_minutes") or 0) else f"Gave up: {title}"
            lines.append({"at": clock(ev.get("time")), "kind": "work", "text": text, "n": 1})
            continue
        if et in papers:
            text = learned_line(eng, et, p, who)
            if text:
                lines.append({"at": clock(ev.get("time")), "kind": "learned", "text": text, "n": 1})
            continue
        if et == "ledger_posted":
            delta = sum(int(x.get("delta") or 0) for x in p.get("lines") or [] if str(x.get("account")) in (who.viewer, "you"))
            desc = ledger_words(plain(who.text(p.get("description") or p.get("type") or "")))
            if delta and not desc.startswith("Pay for "):
                verb = "Paid" if delta < 0 else "Received"
                lines.append({"at": clock(ev.get("time")), "kind": "money", "text": f"{verb} {abs(delta)} scrip: {lower_first(desc)}", "n": 1})
            continue
        s = _format_history_sentence(ev, viewer_id=who.viewer)
        if not s:
            continue
        s = plain(who.text(s))
        lines.append({"at": clock(ev.get("time")), "kind": "money" if et == "ledger_posted" else "event", "text": s, "n": 1})
    return {"days": list(reversed(with_empty_days(days, eng)))}


def learned_line(eng: Engine, et: str, p: dict[str, Any], who: People) -> str:
    """A drill, an exam, a certificate or a new rank, for the journal."""
    course = next((c["name"] for c in list_courses(eng.conn, who.viewer, eng._current_time()) if c["id"] == p.get("course_id")), "a course")
    if et == "course_enrolled":
        return f"Signed up: {course}"
    if et == "course_drill_completed":
        return f"Drill day {p.get('drill_number')} of the {course}"
    if et == "course_exam_recorded":
        return "" if p.get("passed") else f"Sat the exam for the {course}, and did not pass"
    if et == "certificate_issued":
        return f"Passed: {course}" + (f". Card {p['card_number']}" if p.get("card_number") else "")
    if et == "reference_granted":
        return f"Given a written reference by {who.label(p.get('issuer_id') or p.get('from'))}"
    if et == "skill_practiced" and p.get("rank_after") != p.get("rank_before"):
        name = next((str(s.get("name")) for s in eng.skills_view().get("skills") or [] if s.get("id") == p.get("skill_id")), "a trade")
        return f"Became {'an' if str(p['rank_after'])[:1] in 'aeiou' else 'a'} {p['rank_after']} at {name.lower()}"
    return ""


def with_empty_days(days: list[dict[str, Any]], eng: Engine) -> list[dict[str, Any]]:
    """Every day from the first to today, so a day that was let go by is still a day."""
    if not days:
        return days
    have = {d["day"]: d for d in days}
    first = eng.conn.execute("SELECT MIN(sim_time) AS t FROM events").fetchone()["t"]
    out, t, now = [], str(first), eng._current_time()
    while t[:10] <= now[:10]:
        label = day_label(t)
        d = have.pop(label, None) or {"day": label, "lines": []}
        if not any(x["kind"] != "money" for x in d["lines"]) and t[:10] < now[:10]:
            d["lines"].append({"at": "", "kind": "event", "text": "You let this day go by.", "n": 1})
        out.append(d)
        t = add_duration(t, days=1)
    return out


def eng_job_title(eng: Engine, job_id: Any) -> str | None:
    r = eng.conn.execute("SELECT title FROM jobs WHERE id = ?", (str(job_id or ""),)).fetchone()
    return job_title(r["title"]) if r else None
