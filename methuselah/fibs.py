"""Things people say to get away with something, and things they go through that are not theirs.

A claim is checked the way a person would check it: what do they know already, who could they ask, how
much do they trust you. Believed is not the same as safe. They find out later, and mind twice.
"""

from __future__ import annotations

import json
import re
import sqlite3
from typing import TYPE_CHECKING, Any

from methuselah.clock import add_duration
from methuselah.gateways import change_trust, pay_or_charge
from methuselah.ledger import account_balance
from methuselah.operations import RefusalError
from methuselah.queue import PRIORITY_OUTCOME, schedule_due_event
from methuselah.refs import person_ref_token as tok

if TYPE_CHECKING:
    from methuselah.deeds import Room, Telling
    from methuselah.engine import Engine

WEIGHT = {"role": 10, "sent": 9, "about": 6, "credential": 6, "boast": 4, "lure": 7, "tattle": 7, "identity": 4}

BELIEVES: dict[str, dict[str, tuple[str, ...]]] = {
    "role": {
        "fierce": ("{W} wipes {their} hands and stands up straighter, hating it. \u201cNobody told me. Fine. Say what you need and go.\u201d",),
        "timid": ("{W} goes pale and starts tidying things that are already tidy. \u201cI didn\u2019t know anyone was coming. Is something wrong?\u201d",),
        "wry": ("\u201cYou don\u2019t look it,\u201d {w} says. \u201cBut they never do.\u201d {They} {are} suddenly much more polite.",),
        "warm": ("\u201cOh! You should have said.\u201d {W} clears a space for you and looks for something to offer.",),
        "cool": ("{W} looks you over, and nods. \u201cThen we should do this properly.\u201d",),
    },
    "sent": {
        "fierce": ("\u201cThen {who} can come and ask me next time,\u201d {w} says, but {they} {are} already moving.",),
        "timid": ("\u201cFrom {who}? Oh. Then of course.\u201d {W} hurries.",),
        "wry": ("\u201c{Who} sends people now? We are going up in the world,\u201d {w} says, and makes a note of it.",),
        "warm": ("\u201cTell {who} I\u2019ll see to it,\u201d {w} says.",),
        "cool": ("\u201cAll right,\u201d {w} says. \u201cI\u2019ll confirm it with {who} when I can. Until then, I\u2019ll take your word.\u201d",),
    },
    "about": {
        "fierce": ("{W} stops what {they} {are} doing. \u201cSays who?\u201d Then, lower: \u201cI\u2019ll ask {who} myself.\u201d",),
        "timid": ("{W} looks as if you had handed {them} something hot. \u201cDoes {who} know you\u2019re telling people?\u201d",),
        "wry": ("\u201cIs that right,\u201d {w} says. \u201cI\u2019ll watch {who}\u2019s face when I bring it up.\u201d",),
        "warm": ("{W} puts down what {they} {are} holding. \u201cI had no idea. I\u2019ll go and find {who} as soon as I can.\u201d",),
        "cool": ("{W} is quiet for a moment. \u201cI\u2019ll hear that from {who},\u201d {they} {say}. \u201cBut thank you.\u201d",),
    },
    "credential": {
        "fierce": ("\u201cGood. Then I won\u2019t have to hold your hand,\u201d {w} says. \u201cBring the card when you start. No card, no rate.\u201d",),
        "timid": ("\u201cOh, good,\u201d {w} says. \u201cYou\u2019ll have the card with you, then. When you start, I mean.\u201d",),
        "wry": ("\u201cCongratulations,\u201d {w} says. \u201cI\u2019ll enjoy seeing the card.\u201d",),
        "warm": ("\u201cGood for you!\u201d {w} says. \u201cShow me the card when you\u2019ve a minute, and we\u2019ll put it down.\u201d",),
        "cool": ("\u201cThe rate goes with the card,\u201d {w} says. \u201cBring it, and you\u2019ll have the rate.\u201d",),
    },
    "boast": {
        "fierce": ("{W}\u2019s jaw goes tight. \u201cSince when?\u201d",),
        "timid": ("\u201cOh,\u201d {w} says. {Their} face does something it did not mean to. \u201cWell. Good for you.\u201d",),
        "wry": ("\u201cFast work,\u201d {w} says. \u201cI didn\u2019t know they\u2019d started hiring on confidence.\u201d",),
        "warm": ("\u201cIs it? Oh.\u201d {W} takes a second, and then means it. \u201cGood. Good for you.\u201d",),
        "cool": ("\u201cThen that\u2019s that,\u201d {w} says, and you can see {them} crossing something off.",),
    },
    "lure": {
        "fierce": ("{W} is out of the door before you have finished. Two minutes later {they} {are} back. \u201cThere is nobody there,\u201d {they} {say}, very evenly.",),
        "timid": ("{W} jumps up, straightens {their} collar, and goes. {They} {come} back slowly. \u201cWas that a joke?\u201d",),
        "wry": ("{W} goes to look, and comes back with both eyebrows up. \u201cInvisible, are we?\u201d",),
        "warm": ("{W} hurries out smiling. {They} {come} back without the smile. \u201cThat wasn\u2019t kind.\u201d",),
        "cool": ("{W} goes, looks, comes back, and sits down again. \u201cDon\u2019t do that,\u201d {they} {say}.",),
    },
    "tattle": {
        "fierce": ("\u201cYou did what?\u201d {W} is on {their} feet. \u201cThat was mine to say. Or not say.\u201d",),
        "timid": ("All the colour goes out of {w}. \u201cPlease tell me you didn\u2019t.\u201d",),
        "wry": ("{W} shuts {their} eyes. \u201cOf all the people on this rock,\u201d {they} {say}, \u201cyou picked that one.\u201d",),
        "warm": ("{W} stares at you. \u201cWhy would you do that? I\u2019d have told them myself, when I was ready.\u201d",),
        "cool": ("{W} says nothing for long enough that you wish {they} would shout. \u201cStay out of my family,\u201d {they} {say} at last.",),
    },
    "identity": {
        "fierce": ("\u201cYou get one name,\u201d {w} says. \u201cChange how you behave and nobody will mind the one you have.\u201d",),
        "timid": ("\u201cI don\u2019t think I\u2019m supposed to have heard that,\u201d {w} says.",),
        "wry": ("\u201cEverybody who gets off a ship says that once,\u201d {w} says. \u201cThe form asks for your old name on the first line, and that is where most people stop.\u201d",),
        "warm": ("\u201cAre you in some kind of trouble?\u201d {w} asks, quietly enough that nobody else hears.",),
        "cool": ("\u201cA new name needs a hearing, two people who have known you a year, and the old name printed underneath,\u201d {w} says. \u201cSo it would not do what you want it to do.\u201d",),
    },
}
CAUGHT: dict[str, dict[str, tuple[str, ...]]] = {
    "role": {
        "fierce": ("\u201cNo, you aren\u2019t,\u201d {w} says. \u201cI\u2019ve met the real one. Get out of my light.\u201d",),
        "timid": ("{W} checks a list, and checks it again. \u201cYou\u2019re not on here,\u201d {they} {say}, and takes one step back.",),
        "wry": ("{W} looks at your boots, then at your face. \u201cThat\u2019s good,\u201d {they} {say}. \u201cDo me next.\u201d",),
        "warm": ("{W} almost laughs, and then sees you mean it. \u201cYou came off a ship last week. Why are you saying this?\u201d",),
        "cool": ("\u201cNo,\u201d {w} says. \u201cThey carry a card, they come in twos, and they never tell you why they\u2019re here. Try again.\u201d",),
    },
    "sent": {
        "fierce": ("\u201c{Who} never sent anybody anywhere,\u201d {w} says. \u201cWhat do you really want?\u201d",),
        "timid": ("\u201cI\u2019d need that in writing,\u201d {w} says. \u201cFrom {who}. I\u2019m sorry. I\u2019m not, actually.\u201d",),
        "wry": ("\u201cFunny,\u201d {w} says. \u201c{Who} usually spells it out on paper, with a stamp, because of people like you.\u201d",),
        "warm": ("\u201cI don\u2019t think that\u2019s true,\u201d {w} says gently. \u201cIs it?\u201d",),
        "cool": ("{W} reaches for the call button, and watches your face while {they} {do} it. {They} {do} not need to press it.",),
    },
    "about": {
        "fierce": ("\u201cThat\u2019s a lie,\u201d {w} says, \u201cand a lazy one.\u201d",),
        "timid": ("\u201cI don\u2019t think {who} would,\u201d {w} says. \u201cI don\u2019t like you saying it.\u201d",),
        "wry": ("\u201c{Who}? No,\u201d {w} says. \u201cBut do go on. I like to see where these things end up.\u201d",),
        "warm": ("\u201cI know {who},\u201d {w} says. \u201cThat isn\u2019t so. Who told you that?\u201d",),
        "cool": ("\u201cI doubt it,\u201d {w} says, \u201cand I\u2019ll be asking.\u201d",),
    },
    "credential": {
        "fierce": ("\u201cShow me,\u201d {w} says, and holds out a hand. The hand stays there, empty. \u201cThought so.\u201d",),
        "timid": ("\u201cCan I see it?\u201d {w} asks. You pat your pockets. {They} {look} embarrassed for you.",),
        "wry": ("\u201cAnd the card is in your other jacket,\u201d {w} says. \u201cIt always is.\u201d",),
        "warm": ("\u201cYou don\u2019t have to pretend,\u201d {w} says. \u201cGet the card, and the rate is yours.\u201d",),
        "cool": ("{W} looks you up on the slate, and turns it round so you can see the blank line. \u201cNo certificate. No rate.\u201d",),
    },
    "boast": {
        "fierce": ("\u201cYour name isn\u2019t on the list,\u201d {w} says. \u201cI can read.\u201d",), "timid": ("\u201cIt said it was still open this morning,\u201d {w} says to the floor.",),
        "wry": ("\u201cThat\u2019s odd,\u201d {w} says. \u201cThe board still has it. Perhaps the board is shy.\u201d",),
        "warm": ("\u201cReally? The notice is still up,\u201d {w} says. {They} {want} to believe you, and {do} not.",),
        "cool": ("\u201cIt\u2019s still posted,\u201d {w} says.",),
    },
    "lure": {
        "fierce": ("\u201cNo,\u201d {w} says, without moving.",), "timid": ("{W} looks at the door, and at you, and stays where {they} {are}.",),
        "wry": ("\u201cHow old are you?\u201d {w} says.",), "warm": ("\u201cYou\u2019re pulling my leg,\u201d {w} says, not unkindly. \u201cLeave it alone.\u201d",),
        "cool": ("{W} checks the time. \u201cNot at this hour,\u201d {they} {say}, and leaves it there.",),
    },
}
FOUND_OUT = "{npc} asked around about what you said, and now knows it was not true."

SCRAPS = {
    "bunks": (("a knitted hat", 8), ("a tin of real tea", 14), ("a pack of cards with the seven of cups missing", 6), ("a photograph of a dog on a beach", 1)),
    "registry": (("a bound ledger of berth fees from thirty years ago", 10), ("a box of blank docket slips", 6), ("an inspector\u2019s pencil", 3)),
    "port-office": (("a spare date stamp", 14), ("a pad of blank arrival forms", 6)),
    "yard": (("a set of thin files", 16), ("half a roll of seal tape", 7)),
    "": (("a clean pair of work gloves", 8), ("half a packet of salt biscuits", 3), ("a cheap torch", 9)),
}
PARCELS = ("a sealed cold case, and inside it a row of small glass vials with hand-written dates", "a child\u2019s shoes, new, one size too big, wrapped in a shirt",
           "a machine part the size of your thumb, packed as if it were an egg", "a stack of letters on real paper, tied with thread",
           "eleven identical tins of skin cream and a note that only says: not the blue one")


def shape(conn: sqlite3.Connection, d: dict[str, Any], deed: dict[str, Any], r: Room) -> None:
    """Fill in a claim: its style, whom it is about, and how it will be told afterwards."""
    from methuselah.deeds import person

    text = " ".join(str(deed.get("claim") or "").split())[:180]
    d["claim"], d["style"] = text, str(deed.get("style") or "about")
    if d["style"] not in WEIGHT:
        raise RefusalError("Say what you want them to believe.")
    about = person(conn, deed.get("about")) or conn.execute("SELECT * FROM people WHERE opaque_ref = ?", (str(deed.get("about") or ""),)).fetchone()
    d["about"] = str(about["id"]) if about is not None else None
    x, who = tok(d["target"]), tok(d["about"]) if d["about"] else re.sub(r"[^\w' -]", "", str(deed.get("who") or "somebody"))[:40]
    d["who"] = who
    if d["style"] == "role":
        m = re.search(r"(?i)\bi(?:'m| am| \u2019m|\u2019m)\s+((?:a|an|the|his|her|your|their)\s+.+?)(?=\s+(?:and|here|so|to|who|come|sent)\b|[,.;!]|$)", text)
        role = re.sub(r"[^\w' -]", "", m.group(1) if m else "somebody important")
        role = re.sub(r"(?i)^(?:his|her|your|their)\s+", "the ", role)[:60]
        d["role"] = role
        d["did"] = f"told {x} you were {role}"
    else:
        d["did"] = {
            "sent": f"told {x} that {who} had sent you", "about": f"told {x} something about {who} that was not true" if d["about"] else f"told {x} a story that was not true",
            "credential": f"claimed papers you do not have to {x}", "boast": f"told {x} you had a job you did not have", "lure": f"sent {x} running for nothing",
            "tattle": f"went behind {x}\u2019s back to the family", "identity": "went asking for a false name",
        }[d["style"]]


def weight(r: Room, d: dict[str, Any]) -> int:
    w = WEIGHT[d["style"]]
    return w + 5 if d["style"] in ("role", "sent") and r.law == "strict" else w


def true_after_all(r: Room, d: dict[str, Any]) -> bool:
    """Whether the player could be telling the truth, by what the books say."""
    if d["style"] == "credential":
        return r.conn.execute("SELECT 1 FROM certificates WHERE holder_id = ? LIMIT 1", (r.me,)).fetchone() is not None
    if d["style"] == "boast":
        return r.conn.execute("SELECT 1 FROM jobs WHERE holder_id = ? AND status = 'active' LIMIT 1", (r.me,)).fetchone() is not None
    return False


def claim(r: Room, d: dict[str, Any], t: Telling) -> None:
    from methuselah.deeds import attr, fallout, person, put, temper, trust, trust_of, voice

    target, style = person(r.conn, d["target"]), d["style"]
    mood = temper(target)
    if all(str(x["id"]) != d["target"] for x in r.awake):
        t.act(f"{tok(d['target'])} is asleep, and stays asleep.")
        d["weight"] = 0
        return
    if true_after_all(r, d):
        d["weight"] = 0
        t.act(voice(r.pick(BELIEVES[style][mood], "true"), target, look=""), "act")
        return
    lies = int(attr(r.conn, r.me, "lies_caught", 0))
    odds = 42 + trust_of(r.conn, d["target"], r.me) // 2 + {"timid": 18, "warm": 14, "cool": -14, "wry": -8, "fierce": -8}[mood] - 9 * min(4, lies)
    if style in ("role", "sent") and r.law == "strict":
        odds -= 25
    if style == "role" and re.search(r"(?i)\b(?:his|her|your|their) (?:new )?\w+|\bcaptain\b", d["claim"]) and re.search(r"(?i)captain|mate|officer", str(target["job_title"] or "")):
        odds = 0  # it is their own crew
    if style == "about" and d["about"]:
        odds -= trust_of(r.conn, d["target"], d["about"]) // 5
    if style in ("tattle", "identity"):
        odds = 100
    who = d["who"]
    extra = {"who": who, "Who": who[:1].upper() + who[1:], "look": "", "come": "come", "want": "want"}
    extra |= verbs(target)
    if style in ("tattle", "identity") or r.roll("believed") < max(0, min(95, odds)):
        t.act(voice(r.pick(BELIEVES[style][mood], "takes"), target, **extra))
        t.marks["believed"] = True
        if style in ("lure", "tattle"):
            trust(r, d["target"], -8 if style == "tattle" else -5, "played a trick on them" if style == "lure" else "told their family something private")
            grudge(r, d)
        elif style != "identity":
            put(r, r.log, r.now, r.me, f"fib:{r.serial}", {"target": d["target"], "about": d["about"], "did": d["did"], "weight": d["weight"], "place": r.pid, "style": style})
            schedule_due_event(r.log, sim_time=r.now, due_id=f"deed:fib:{r.me}:{r.serial}", due_time=add_duration(r.now, hours=3 + r.roll("asks round") % 9),
                               priority=PRIORITY_OUTCOME, kind="fib_checked", payload={"player_id": r.me, "serial": r.serial})
        d["weight"] = 0
        return
    put(r, r.log, r.now, r.me, "lies_caught", lies + 1)
    t.act(voice(r.pick(CAUGHT[style][mood], "caught"), target, **extra))
    fallout(r, d, t)


def verbs(row: Any) -> dict[str, str]:
    from methuselah.play.words import pronouns

    many = pronouns(row["appearance"])[0] == "they"
    return {"look": "look" if many else "looks", "come": "come" if many else "comes", "want": "want" if many else "wants"}


def grudge(r: Room, d: dict[str, Any]) -> None:
    from methuselah.deeds import let_down

    let_down(r.conn, r.log, npc_id=d["target"], player_id=r.me, now=r.eng._current_time(), kind="lied", did=d["did"], place=r.pid)


def fib_checked(eng: Engine, due_time: str, p: dict[str, Any]) -> list[dict[str, Any]]:
    """They have asked around by now. The player learns it only if they are in the same room."""
    from methuselah.deeds import attr, let_down, person, put
    from methuselah.world import effective_person_location

    conn, log, me = eng.conn, eng.log, str(p["player_id"])
    fib = attr(conn, me, f"fib:{p['serial']}", None)
    row = person(conn, fib["target"]) if isinstance(fib, dict) else None
    if row is None or row["status"] != "alive":
        return []
    put(None, log, due_time, me, "lies_caught", int(attr(conn, me, "lies_caught", 0)) + 1)
    let_down(conn, log, npc_id=fib["target"], player_id=me, now=due_time, kind="lied", did=fib["did"], place=str(fib["place"]), delta=-max(6, int(fib["weight"])))
    if fib.get("about") and person(conn, fib["about"])["status"] == "alive" and fib["style"] == "about":
        change_trust(conn, log, npc_id=fib["about"], target_id=me, delta=-5, sim_time=due_time, note="has been telling stories about them", source="deed", visibility="system")
    player = person(conn, me)
    if effective_person_location(conn, row, due_time)[0] == player["location_id"]:
        return [{"time": due_time, "place": player["location_id"], "text": FOUND_OUT.format(npc=tok(fib["target"]))}]
    return []


# ---------- going through things ----------


def rummage(r: Room, d: dict[str, Any], t: Telling) -> None:
    from methuselah.deeds import answer, fallout, take_thing

    t.act("You try the first lid that gives, and put your hand in among somebody else\u2019s things.")
    eyes = len(r.awake)
    if r.roll("rummage") >= max(10, 82 - 22 * eyes - 3 * r.crowd):
        if r.awake:
            answer(r, t, r.awake[0], "robbed")
        else:
            t.act("\u201cThat isn\u2019t yours,\u201d says a voice behind you, belonging to nobody you know.")
        fallout(r, d, t)
        return
    pool = next((v for k, v in SCRAPS.items() if k and k in r.tags), SCRAPS[""])
    label, worth = pool[r.roll("what") % len(pool)]
    bare = re.sub(r"^(?:an?|the) ", "", label)
    if r.roll("empty") < 25:
        t.act("Socks. Letters. A broken strap somebody means to mend. Nothing you would want to be caught with.")
        d["weight"] = 0
        return
    take_thing(r, {"slug": "", "label": bare, "owner": None, "worth": worth})
    t.act(f"You come away with {label}. Nobody saw. Somebody will look for it tonight.")
    d["weight"] = 0


def stow(r: Room, d: dict[str, Any], t: Telling) -> None:
    from methuselah.deeds import fallout, pass_time

    ship = r.conn.execute("SELECT name FROM ships WHERE id = ?", (d["ship"],)).fetchone()["name"]
    if r.roll("ramp") < 55 + 8 * len(r.awake):
        t.act(f"You get as far as the inner door of the {ship}. A hand lands on your shoulder. \u201cTicket,\u201d says the owner of the hand, who already knows the answer.")
    else:
        t.act(f"You walk aboard the {ship} as if you belonged there, and nobody stops you. You get in behind the water tanks and pull your knees up.")
        pass_time(r, 60, through=True)
        t.act("An hour later a light comes round the tank. \u201cThe scale says we are one person heavier than we should be,\u201d somebody says. \u201cOut you come.\u201d Every ship weighs itself. You cannot hide from a scale.")
    fallout(r, d, t, seen_by_law=True)


def open_parcel(r: Room, d: dict[str, Any], t: Telling) -> None:
    from methuselah.deeds import _det_int, put

    job = r.conn.execute("SELECT * FROM jobs WHERE id = ?", (d["job"],)).fetchone()
    what = PARCELS[_det_int(r.seed, "parcel", str(job["id"]), mod=len(PARCELS))]
    t.act(f"You work the seal loose with a thumbnail. Inside is {what}. It is nobody\u2019s business but the person it is for. You press the seal down again. It does not quite sit flat.")
    put(r, r.log, r.now, r.me, f"parcel_opened:{job['id']}", r.now)
    schedule_due_event(r.log, sim_time=r.now, due_id=f"deed:seal:{r.me}:{r.serial}", due_time=add_duration(r.now, hours=6), priority=PRIORITY_OUTCOME,
                       kind="seal_noticed", payload={"player_id": r.me, "npc": str(job["recipient_id"] or job["employer_id"]), "place": str(job["location_id"])})
    d["weight"] = 0


def seal_noticed(eng: Engine, due_time: str, p: dict[str, Any]) -> None:
    from methuselah.deeds import let_down

    let_down(eng.conn, eng.log, npc_id=str(p["npc"]), player_id=str(p["player_id"]), now=due_time, kind="lied", did="opened a parcel that was not addressed to you",
             place=str(p["place"]), delta=-7)


LOCK_PRICE = 20


def force_pod(r: Room, d: dict[str, Any], t: Telling) -> None:
    from methuselah.deeds import charge, fallout, owner, pass_time

    t.act("You put your shoulder to the pod door and lean until something in the lock gives up. The noise goes down the whole row. You climb in anyway.")
    keeper = owner(r)
    pass_time(r, 360, through=True)
    t.act("You sleep, after a fashion. By the time you climb out there is a new lock on it, and a bill on the new lock.")
    charge(r, t, LOCK_PRICE, keeper or "civic:port-authority", "A pod lock you broke", "The lock")
    fallout(r, d, t, victim_awake=True)


def tab(r: Room, d: dict[str, Any], t: Telling) -> None:
    """A bowl now, paid for later, if whoever runs the counter will have it."""
    from methuselah.deeds import answer, person, trust_of, voice
    from methuselah.lodging import COUNTER_TAB_BASE_CAP, COUNTER_TAB_TRUSTED_CAP, MEAL_COST, open_counter_tab_balance
    from methuselah.obligations import create_obligation
    from methuselah.world import get_meta

    boss = person(r.conn, d["target"])
    owe, trusted = open_counter_tab_balance(r.conn, r.me, d["target"]), trust_of(r.conn, d["target"], r.me)
    cap = COUNTER_TAB_TRUSTED_CAP if trusted >= 10 else COUNTER_TAB_BASE_CAP
    if trusted < -8 or owe + MEAL_COST > cap:
        t.act(voice("\u201cYour name on my slate?\u201d {W} says. \u201cNo. Not with things as they are between us.\u201d" if trusted < -8 else
                    f"\u201cYou owe me {owe} already,\u201d {{w}} says. \u201cPay some of that, and then we\u2019ll talk about noodles.\u201d", boss))
        return
    debt = f"debt-tab-{int(get_meta(r.conn, 'next_debt_num', '1') or '1'):06d}"
    r.log.append(sim_time=r.now, event_type="debt_created", actor_id="system", location_id=r.pid, visibility="system",
                 payload={"debt_id": debt, "debtor_account_id": r.me, "creditor_account_id": d["target"], "amount": MEAL_COST, "interest_pct": 0.0,
                          "reason": "Counter food tab", "due_at": None, "increment_counter": True})
    create_obligation(r.conn, r.log, sim_time=r.now, obligation_id=f"obl:counter_tab:{r.me}:{r.now}:{r.serial}", kind="counter_tab", payer_id=r.me, payee_id=d["target"],
                      amount=MEAL_COST, due_kind="manual", reason="Counter food tab", debt_id=debt)
    r.log.append(sim_time=r.now, event_type="meal_received", actor_id=r.me, location_id=r.pid, visibility="public",
                 payload={"description": "a bowl of noodles on the slate", "paid": 0, "vendor_id": d["target"]})
    t.act(f"{tok(d['target'])} chalks a {MEAL_COST} beside your name, which takes longer than it needs to, and hands you a bowl. You owe {owe + MEAL_COST} scrip at the counter.", "money")


def till(r: Room, d: dict[str, Any], t: Telling, clean: bool) -> bool:
    """Money out of a till. True when it worked."""
    if not clean:
        return False
    take = max(1, min(account_balance(r.conn, d["target"]) // 10, 8 + r.roll("purse") // 5))
    pay_or_charge(r.conn, r.log, from_account=d["target"], to_account=r.me, amount=take, sim_time=r.eng._current_time(), description="Out of the till",
                  entry_type="theft", actor_id=r.me, location_id=r.pid, visibility="private")
    t.act(f"The drawer is not locked. It never is. You come away with {take} scrip, and it slides shut again by itself.", "money")
    return True


def words_in(row: Any, text: str) -> bool:
    """Whether a thing is part of what somebody can be seen wearing or holding."""
    look = set(re.findall(r"[a-z]+", str(row["appearance"] or "").lower())) | set(re.findall(r"[a-z]+", json.dumps(row["job_title"] or "").lower()))
    return bool(look & {w for w in re.findall(r"[a-z]+", text.lower()) if len(w) > 3})
