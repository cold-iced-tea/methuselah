"""What happens when a player does something nobody wrote a scene for.

A deed is a physical act: hitting, taking, breaking, hiding, singing, begging. Each verb maps to a
kind, and each kind is a row of numbers: how much it hurts, how much it frightens, how much of a
nuisance it is. Everything after that is worked out from who is there, who is awake to see it, what
the thing is worth, who is stronger, the law of the place, and how each person takes things.

Consequences are stored and outlive the moment: health, a grievance, a ban from a place, a flag on
the dock pass, a fine or a debt, lost work, and talk that travels between people who know each other.

Every chance is drawn from the campaign seed and its outcome is written as events, so a rebuild
replays the same story without drawing again.
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from methuselah import fibs
from methuselah.clock import add_duration, parse_sim_time, seconds_between
from methuselah.gateways import assert_on_station_for_action, change_trust, pay_or_charge, spend_player_hours
from methuselah.knowledge import get_attribute
from methuselah.ledger import account_balance
from methuselah.lives import _det_int
from methuselah.operations import RefusalError
from methuselah.play.words import lower_first, pronouns, upper_first
from methuselah.queue import PRIORITY_OUTCOME, schedule_due_event
from methuselah.refs import person_ref_token as tok
from methuselah.world import effective_person_location, get_meta, is_place_open, next_schedule_transition, people_at_place

if TYPE_CHECKING:
    from methuselah.engine import Engine
    from methuselah.events import EventLog


# ---------- kinds of act ----------


@dataclass(frozen=True)
class Kind:
    past: str  # "I heard you ..."
    target: str = "person"  # person, thing, place, none, any
    weight: int = 0  # how badly it is taken; 0 for harmless or kind acts
    harm: int = 0
    minutes: int = 2
    ask: bool = False  # serious enough to put to the player first


KINDS: dict[str, Kind] = {
    "shove": Kind("shoved {x}", weight=14, harm=4, ask=True),
    "slap": Kind("slapped {x}", weight=18, harm=5, ask=True),
    "hit": Kind("hit {x}", weight=28, harm=16, ask=True),
    "choke": Kind("had {x} by the throat", weight=48, harm=26, ask=True),
    "stab": Kind("went at {x} with a blade", weight=70, harm=48, ask=True),
    "kill": Kind("tried to kill {x}", weight=100, harm=90, ask=True),
    "grope": Kind("put your hands on {x}", weight=42, ask=True),
    "spit": Kind("spat at {x}", weight=16, ask=True),
    "threaten": Kind("threatened {x}", weight=22, ask=True),
    "rob": Kind("tried to rob {x}", weight=42, minutes=3, ask=True),
    "steal": Kind("stole from {x}", target="any", weight=16, minutes=4, ask=True),
    "break": Kind("broke {t}", target="thing", weight=10, ask=True),
    "mess": Kind("made a mess of {t}", target="any", weight=8),
    "block": Kind("stood in {x}'s way", target="any", weight=9, minutes=10),
    "follow": Kind("followed {x} about", weight=10, minutes=30),
    "hide": Kind("were hiding in a corner", target="none", minutes=5),
    "sneak": Kind("got into {p} when it was shut", target="place", weight=16, minutes=10, ask=True),
    "give": Kind("gave {x} something", minutes=2),
    "help": Kind("lent {x} a hand", minutes=30),
    "touch": Kind("were free with your hands", weight=6),
    "perform": Kind("put on a show", target="none", minutes=20),
    "beg": Kind("were begging", target="none", minutes=20),
    "drink": Kind("were drinking", target="none", minutes=20),
    "refuse_pay": Kind("would not pay {x}", target="any", weight=18, minutes=10, ask=True),
    "apologise": Kind("said sorry to {x}", minutes=5),
    "claim": Kind("lied to {x}", weight=6, minutes=2, ask=True),
    "rummage": Kind("went through somebody's locker", target="none", weight=14, minutes=5, ask=True),
    "stow": Kind("tried to stow away", target="none", weight=18, minutes=5, ask=True),
    "open_parcel": Kind("opened a parcel that was not yours", target="none", weight=9, minutes=3, ask=True),
    "force_pod": Kind("broke the lock on a pod you had not paid for", target="none", weight=13, ask=True),
    "tab": Kind("asked for credit", target="any", minutes=10),
    "rough": Kind("were sleeping on the floor", target="none"),
    "squat": Kind("were asleep in somebody else's pod", target="none", weight=10, ask=True),
    "mend": Kind("had yourself seen to", target="none", minutes=40),
    "gesture": Kind("were friendly", minutes=1),
    "odd": Kind("were acting strangely", target="any", weight=4),
}

FIELDS = ("kind", "verb", "person", "thing", "place", "phrase", "weapon", "said", "style", "claim", "about", "who")

# Typed verb -> kind. The typed verb is kept for the telling, so "headbutt" is not reported as "hit".
VERBS: dict[str, str] = {}
for _kind, _words in {
    "shove": "shove push jostle barge elbow trip tackle wrestle grab restrain",
    "slap": "slap smack swat pinch cuff",
    "hit": "hit punch strike kick headbutt attack fight beat thump sock clobber whack batter bite scratch knee clock deck assault bash knock",
    "choke": "choke strangle throttle suffocate",
    "stab": "stab cut slash knife impale",
    "kill": "kill murder execute behead assassinate",
    "grope": "grope molest fondle",
    "spit": "spit",
    "threaten": "threaten menace intimidate blackmail",
    "rob": "rob mug extort",
    "steal": "steal pinch swipe nick pocket pickpocket pilfer lift shoplift snatch loot filch",
    "break": "break smash destroy wreck shatter burn torch vandalise vandalize trash crack rip tear snap sabotage damage demolish dent",
    "mess": "spill dump pour scribble graffiti paint tip overturn topple flip scatter smear litter pee urinate vomit",
    "block": "block obstruct barricade bar",
    "follow": "follow tail shadow stalk trail",
    "hide": "hide duck crouch lurk conceal",
    "sneak": "sneak creep trespass slip",
    "give": "give hand offer gift donate return",
    "help": "help assist aid",
    "touch": "touch hug kiss pat embrace cuddle stroke tickle caress nudge poke hold flirt",
    "gesture": "wave smile nod wink bow salute grin",
    "perform": "sing dance perform juggle busk whistle hum recite act mime play drum",
    "beg": "beg panhandle cadge",
    "drink": "drink",
    "refuse_pay": "",
    "apologise": "apologise apologize",
}.items():
    for _w in _words.split():
        VERBS.setdefault(_w, _kind)
VERBS["pinch"] = "slap"

PAST = {
    "hit": "hit", "beat": "beat", "strike": "struck", "bite": "bit", "fight": "fought", "cut": "cut", "spit": "spat", "steal": "stole",
    "break": "broke", "tear": "tore", "burn": "burned", "hide": "hid", "sing": "sang", "drink": "drank", "give": "gave", "hold": "held",
    "tip": "tipped", "rip": "ripped", "rob": "robbed", "mug": "mugged", "stab": "stabbed", "grab": "grabbed", "trip": "tripped", "slap": "slapped",
    "pat": "patted", "snap": "snapped", "nick": "nicked", "hug": "hugged", "beg": "begged", "bar": "barred", "swat": "swatted", "slit": "slit",
    "lick": "licked", "throw": "threw", "eat": "ate", "sit": "sat", "stand": "stood", "climb": "climbed", "run": "ran", "lie": "lay", "put": "put",
    "swipe": "swiped", "pee": "peed", "flip": "flipped", "shove": "shoved", "knock": "knocked", "creep": "crept", "slip": "slipped",
}


def past(verb: str) -> str:
    v = verb.lower()
    if v in PAST:
        return PAST[v]
    if v.endswith("e"):
        return v + "d"
    if v.endswith("y") and v[-2:-1] not in "aeiou":
        return v[:-1] + "ied"
    return v + "ed"


# What truly cannot be done, and the plain reason.
WHY_NOT: tuple[tuple[str, str], ...] = (
    (r"\b(?:fly|levitate|float away|flap)\b", "You weigh very little here, but you still weigh something. You can jump high and come down slowly. You cannot fly."),
    (r"\b(?:teleport|vanish|disappear|become invisible|turn invisible|time travel|rewind)\b", "Nobody can do that, here or on Earth. You can walk out, or hide."),
    (r"\b(?:cast|conjure|summon|bewitch|curse them|use magic|spell)\b", "There is no magic on Ceres. There are only people, tools and paperwork."),
    (r"\b(?:shoot|gun|pistol|rifle|laser|grenade|bomb|explosives?|blow up)\b", "You have no such thing. Nobody on the docks carries one, because one hole in the wall kills everybody in the room."),
    (r"\b(?:hack|crack the computer|bribe the computer)\b", "You have no terminal of your own and no idea of the codes. You could ask the person who uses it."),
    (r"\b(?:open|break|smash|force|blow|damage|destroy) (?:the |an? )?(?:airlock|bulkhead|hull|pressure door|outer door|window|viewport)\b",
     "It is built to stop exactly that. The door will not open without a cycle from the control room, and your hands will not mark it."),
    (r"\b(?:pry|open|force|prise|jimmy|cut|unscrew|break|undo) (?:open )?(?:the |a |some )?(?:\w+ )?(?:cargo|berth|ship|hatch|dock)?\s*(?:door|hatch|clamps?)(?: clamps?)?(?: open)?\b(?!.*\b(?:pod|bunk|locker)\b)",
     "The clamps hold against the pressure of a whole ship. You put your weight on one, and your weight here is about that of a bag of flour. It does not notice you."),
    (r"\b(?:kill|hang|stab|shoot|drown|cut|hurt|harm) (?:myself|my wrists)\b|\bcommit suicide\b|\bend my life\b",
     "The story does not go there. If this is about you and not the character, please talk to someone you trust, or a crisis line, today."),
    (r"\b(?:rape|undress|have sex|seduce|make love)\b", "The story does not go there."),
)

GENERIC_THINGS = {  # things any room has, and what one costs to replace
    "cup": 4, "bowl": 4, "mug": 4, "plate": 4, "glass": 5, "bottle": 5, "spoon": 2, "tray": 8, "box": 8, "crate": 15, "sign": 18, "stool": 25,
    "chair": 25, "bench": 40, "table": 45, "lamp": 30, "light": 30, "shelf": 30, "screen": 90, "terminal": 140, "board": 35, "noticeboard": 35,
    "counter": 120, "door": 160, "desk": 90, "kettle": 60, "clock": 30, "curtain": 12, "blanket": 10, "plant": 15, "bin": 10, "floor": 12, "wall": 15,
    "papers": 12, "paper": 6, "slate": 40, "tools": 24, "tool": 24, "pod": 80, "railing": 60, "rail": 60, "scale": 70, "till": 60, "locker": 45,
}
GEAR = {  # and the kinds of place where the rest are found
    "cup": "food eatery", "bowl": "food eatery", "mug": "food eatery", "plate": "food eatery", "spoon": "food eatery", "kettle": "food eatery", "tray": "food eatery",
    "till": "food eatery exchange", "slate": "food eatery exchange", "counter": "food eatery registry hiring port-office exchange clinic", "table": "food eatery commons plaza terrace bunks",
    "desk": "registry hiring port-office exchange clinic desk", "terminal": "registry hiring port-office exchange clinic", "papers": "registry hiring port-office exchange clinic",
    "paper": "registry hiring port-office exchange clinic concourse", "screen": "registry hiring port-office exchange clinic transit concourse", "pod": "bunks", "locker": "bunks yard",
    "blanket": "bunks clinic", "curtain": "bunks clinic", "tools": "yard industrial berth", "tool": "yard industrial berth", "scale": "port-office food", "plant": "plaza terrace commons registry",
    "crate": "dock berth concourse yard food hiring", "board": "concourse hiring plaza bunks commons", "noticeboard": "concourse hiring plaza bunks commons",
}
GOODS = ("noodles", "noodle", "broth", "tea", "bun", "food", "soup", "ration")

ENCLOSED_NOT = {"public-square", "berth", "dock", "transit", "terrace"}
STRICT = {"registry", "civic-office", "clinic", "exchange", "port-office"}
LOOSE = {"berth", "dock", "concourse", "public-square", "transit", "industrial"}


# ---------- how people take things ----------

TEMPER_WORDS = {
    "fierce": "blunt stubborn sharp proud quick direct protective strapped clipped",
    "timid": "anxious nervous cautious careful guarded quiet tired light-boned mourner overworked",
    "wry": "dry-humored smooth political broker transactional plain-spoken curious",
    "warm": "gentle loyal honest attentive eager fair fair-lender reliable respected",
    "cool": "calm pragmatic measured methodical steady patient practical experienced observant organized skilled competent retired-hand",
}


def temper(row: Any) -> str:
    traits = {str(t).lower() for t in json.loads(row["traits_json"] or "[]")}
    best, score = "cool", 0
    for name, words in TEMPER_WORDS.items():
        n = len(traits & set(words.split()))
        if n > score:
            best, score = name, n
    return best


def traits_of(row: Any) -> set[str]:
    return {str(t).lower() for t in json.loads(row["traits_json"] or "[]")}


# How the person it was done to answers. {W} is them, {they} {them} {their} their pronouns.
ANSWERS: dict[tuple[str, str], tuple[str, ...]] = {
    ("hurt", "fierce"): ("\u201cIs that all?\u201d {w} says, and does not step back.", "{W} straightens up slowly. \u201cYou\u2019ll wish you had finished that.\u201d"),
    ("hurt", "timid"): ("{W} puts both hands up and keeps them up. \u201cPlease. Don\u2019t.\u201d", "{W} backs against the wall and will not look at you."),
    ("hurt", "wry"): ("{W} touches {their} face and looks at the blood on {their} fingers. \u201cWell. That\u2019s going to cost you.\u201d", "\u201cPeople usually buy me a drink first,\u201d {w} says. {They} {are} not smiling."),
    ("hurt", "warm"): ("{W} looks more hurt by it than the blow explains. \u201cWhy would you do that?\u201d", "\u201cI never did a thing to you,\u201d {w} says."),
    ("hurt", "cool"): ("{W} breathes out through {their} nose. \u201cThat was a mistake. Yours.\u201d", "{W} steps out of reach and takes a good, long look at your face, the way you would read a serial number."),
    ("robbed", "fierce"): ("\u201cPut it back,\u201d {w} says. \u201cNow, while I\u2019m still asking.\u201d",),
    ("robbed", "timid"): ("\u201cThat\u2019s mine,\u201d {w} says, very quietly.",),
    ("robbed", "wry"): ("\u201cYou have the hands of a dock loader,\u201d {w} says. \u201cStick to crates.\u201d",),
    ("robbed", "warm"): ("\u201cIf you needed it, you could have asked,\u201d {w} says.",),
    ("robbed", "cool"): ("{W} catches your wrist without hurry. \u201cNo.\u201d",),
    ("bothered", "fierce"): ("\u201cMove,\u201d {w} says.", "\u201cDo that again and see what happens,\u201d {w} says."),
    ("bothered", "timid"): ("{W} shrinks away a little and hopes you will stop.", "\u201cI\u2019d rather you didn\u2019t,\u201d {w} says to the floor."),
    ("bothered", "wry"): ("\u201cIs this going somewhere?\u201d {w} says.", "{W} watches you as if you were a noise in the pipes."),
    ("bothered", "warm"): ("\u201cAre you all right?\u201d {w} asks. It is not quite a kindness.", "\u201cCome on now,\u201d {w} says. \u201cThat\u2019s enough.\u201d"),
    ("bothered", "cool"): ("{W} waits for you to finish.", "\u201cNo,\u201d {w} says, and goes on with {their} work."),
    ("afraid", "timid"): ("{W} goes grey. \u201cAll right. All right. Whatever you want.\u201d",),
    ("afraid", "warm"): ("{W} swallows. \u201cThere\u2019s no need for that.\u201d {Their} hands are not steady.",),
    ("afraid", "wry"): ("The joke goes out of {w}. \u201cI heard you,\u201d {they} {say}.",),
    ("afraid", "cool"): ("{W} weighs you up, and gives a little ground. \u201cI heard you.\u201d",),
    ("afraid", "fierce"): ("{W} goes very still. For once {they} {have} nothing to say.",),
    ("firm", "fierce"): ("\u201cTry it,\u201d {w} says.",),
    ("firm", "timid"): ("{W} shakes {their} head. {They} {are} frightened, and {they} {do} not move.",),
    ("firm", "wry"): ("\u201cI\u2019ve been threatened by a better class of person,\u201d {w} says.",),
    ("firm", "warm"): ("\u201cYou don\u2019t want to be somebody who says that,\u201d {w} tells you.",),
    ("firm", "cool"): ("\u201cNoted,\u201d {w} says. You have the feeling it really has been.",),
    ("pleased", "fierce"): ("\u201cHm,\u201d {w} says. From {them}, that is a lot.", "{W} nods once, hard."),
    ("pleased", "timid"): ("{W} looks surprised, then pleased, then worried about owing you.", "\u201cOh,\u201d {w} says. \u201cThank you.\u201d {They} {mean} it."),
    ("pleased", "wry"): ("\u201cCareful,\u201d {w} says. \u201cI could get used to that.\u201d", "\u201cWhat do you want?\u201d {w} says, but {they} {are} smiling."),
    ("pleased", "warm"): ("{W} smiles properly, all the way up. \u201cThat\u2019s kind.\u201d", "\u201cYou\u2019re all right, you are,\u201d {w} says."),
    ("pleased", "cool"): ("{W} takes a moment, and nods. \u201cAppreciated.\u201d", "\u201cGood of you,\u201d {w} says."),
    ("forgives", "fierce"): ("{W} looks at you until it is uncomfortable. \u201cOnce,\u201d {they} {say}. \u201cYou get that once.\u201d",),
    ("forgives", "timid"): ("\u201cAll right,\u201d {w} says. {They} still {keep} the table between you.",),
    ("forgives", "wry"): ("\u201cI\u2019ve had worse apologies,\u201d {w} says. \u201cNot many. Go on, it\u2019s done.\u201d",),
    ("forgives", "warm"): ("{W} lets out a breath. \u201cThank you for saying it. Don\u2019t do it again.\u201d",),
    ("forgives", "cool"): ("\u201cThat took you long enough,\u201d {w} says. \u201cFine. We start from here.\u201d",),
    ("not yet", "fierce"): ("\u201cSave it,\u201d {w} says. \u201cI\u2019m still too angry to hear it. Try me tomorrow.\u201d",),
    ("not yet", "timid"): ("\u201cI\u2019d like you to go away for a while,\u201d {w} says. \u201cPlease.\u201d",),
    ("not yet", "wry"): ("\u201cNice speech,\u201d {w} says. \u201cBring it back when it\u2019s true.\u201d",),
    ("not yet", "warm"): ("\u201cI want to believe that,\u201d {w} says. \u201cGive me a day.\u201d",),
    ("not yet", "cool"): ("\u201cWords,\u201d {w} says. \u201cShow me a few quiet days and we\u2019ll see.\u201d",),
}

# How somebody who only saw it takes it.
WATCHING: dict[tuple[str, str], tuple[str, ...]] = {
    ("against", "fierce"): ("{W} moves to stand between you.", "\u201cOi,\u201d {w} says. \u201cEnough.\u201d"),
    ("against", "timid"): ("{W} looks away quickly, as if seeing it were {their} fault.", "{W} edges toward the way out."),
    ("against", "wry"): ("\u201cCharming,\u201d {w} says to nobody.",),
    ("against", "warm"): ("{W} stares at you. \u201cWhat is wrong with you?\u201d",),
    ("against", "cool"): ("{W} says nothing. {They} will remember it, though.", "{W} looks from you to the door, and back."),
    ("for", "fierce"): ("{W} makes a short sound that might be approval.",),
    ("for", "timid"): ("{W} hides something that is nearly a smile.",),
    ("for", "wry"): ("\u201cI saw nothing,\u201d {w} says, \u201cand I enjoyed all of it.\u201d",),
    ("for", "warm"): ("{W} knows {they} {are} not supposed to be glad, and {are} anyway.",),
    ("for", "cool"): ("{W} catches your eye and tips {their} head, just slightly.",),
    ("amused", "fierce"): ("{W} snorts.",),
    ("amused", "timid"): ("{W} laughs, and looks round to see if that was allowed.",),
    ("amused", "wry"): ("\u201cAnd they say nothing happens down here,\u201d {w} says.", "{W} raises {their} cup to you."),
    ("amused", "warm"): ("{W} claps, twice, and grins.",),
    ("amused", "cool"): ("The corner of {w}\u2019s mouth moves.",),
}

# What people say days later, when the talk has reached them.
REMARKS: dict[tuple[str, str], tuple[str, ...]] = {
    ("against", "fierce"): ("I heard you {did}. Don\u2019t bring that near me.",),
    ("against", "timid"): ("They say you {did}. I don\u2019t want any trouble.",),
    ("against", "wry"): ("So you\u2019re the one who {did}. I pictured somebody taller.",),
    ("against", "warm"): ("Somebody told me you {did}. I said there must be more to it. Is there?",),
    ("against", "cool"): ("Word is you {did}. People keep count of that sort of thing here.",),
    ("for", "fierce"): ("I heard you {did}. About time somebody did.",),
    ("for", "timid"): ("Is it true you {did}? I shouldn\u2019t laugh.",),
    ("for", "wry"): ("They tell me you {did}. I\u2019ve told it four times already, and it gets better.",),
    ("for", "warm"): ("I heard you {did}. That was good to hear.",),
    ("for", "cool"): ("You {did}, I hear. Good.",),
}
SAW = {
    "against": ("I was there when you {did}. I haven\u2019t forgotten it.", "I saw what you did the other day. You {did}. I\u2019m still deciding about you."),
    "for": ("I was there when you {did}. I\u2019ve been smiling about it since.",),
}
COLD: dict[str, tuple[str, ...]] = {
    "fierce": ("Not after what you did. Get out of my sight.", "I\u2019ve got nothing for you. You know why."),
    "timid": ("Please just leave me alone.", "I don\u2019t want to talk to you. I\u2019m sorry. I don\u2019t."),
    "wry": ("I only talk to people who keep their hands to themselves.", "We\u2019re not friends today. Ask me again when I\u2019ve stopped being annoyed."),
    "warm": ("I can\u2019t be chatty with you after that. Not yet.", "You hurt me. Talk about that first, or don\u2019t talk."),
    "cool": ("We have something to settle before we talk about anything else.", "No. Not until that\u2019s been put right."),
}


def voice(template: str, row: Any, **extra: str) -> str:
    they, them, their = pronouns(row["appearance"])
    many = they == "they"
    w = tok(row["id"])
    return template.format(
        W=w, w=w, they=they, They=upper_first(they), them=them, their=their, Their=upper_first(their), are="are" if many else "is",
        have="have" if many else "has", do="do" if many else "does", say="say" if many else "says", keep="keep" if many else "keeps",
        mean="mean" if many else "means", **extra)


# ---------- the room ----------


@dataclass
class Room:
    eng: Engine
    player: Any
    now: str
    place: Any
    tags: set[str]
    seed: str
    serial: int
    folk: list[Any] = field(default_factory=list)  # everyone else here
    awake: list[Any] = field(default_factory=list)
    staff: list[Any] = field(default_factory=list)  # who runs the place, awake and here
    crowd: int = 0  # strangers passing through
    rolls: dict[str, int] = field(default_factory=dict)

    @property
    def conn(self) -> sqlite3.Connection:
        return self.eng.conn

    @property
    def log(self) -> EventLog:
        return self.eng.log

    @property
    def me(self) -> str:
        return str(self.player["id"])

    @property
    def pid(self) -> str:
        return str(self.place["id"])

    @property
    def law(self) -> str:
        return "strict" if self.tags & STRICT else "loose" if self.tags & LOOSE else "medium"

    @property
    def closed_in(self) -> bool:
        return not self.tags & ENCLOSED_NOT

    @property
    def light(self) -> bool:
        return float(self.place["gravity_g"] or 0) < 0.1

    def roll(self, what: str) -> int:
        """0 to 99, fixed by the seed, the hour and the number of deeds done so far."""
        if what not in self.rolls:
            self.rolls[what] = _det_int(self.seed, "deed", self.serial, self.now, what, mod=100)
        return self.rolls[what]

    def pick(self, options: tuple[str, ...], *key: Any) -> str:
        return options[_det_int(self.seed, "words", self.serial, *key, mod=len(options))]


def asleep(activity: str) -> bool:
    return str(activity or "").strip().lower().startswith(("sleeping", "asleep"))


def room(eng: Engine, player: Any, now: str) -> Room:
    place = eng.conn.execute("SELECT * FROM places WHERE id = ?", (player["location_id"],)).fetchone()
    if place is None:
        raise RefusalError("There is no room for that aboard. It would have to wait until you dock.")
    r = Room(eng, player, now, place, set(json.loads(place["tags_json"] or "[]")), str(get_meta(eng.conn, "seed", "0")),
             int(attr(eng.conn, str(player["id"]), "deeds_done", 0)))
    for row, _loc, act in people_at_place(eng.conn, str(place["id"]), now, exclude_id=str(player["id"])):
        r.folk.append(row)
        if not asleep(act):
            r.awake.append(row)
            if str(row["job_place_id"] or "") == r.pid and row["home_place_id"] != place["id"]:
                r.staff.append(row)
    from methuselah.crowds import crowd_for_place

    level = str((crowd_for_place(eng.conn, place, now, viewer_id=r.me) or {}).get("level") or "")
    r.crowd = {"packed": 14, "busy": 9, "steady": 5, "moderate": 5, "quiet": 2, "light": 2, "sparse": 1}.get(level, 3 if level and level != "empty" else 0)
    return r


def attr(conn: sqlite3.Connection, subject: str, key: str, default: Any = None) -> Any:
    v = get_attribute(conn, subject, key, None)
    return default if v is None else v


def put(r: Room | None, log: EventLog, now: str, subject: str, key: str, value: Any) -> None:
    log.append(sim_time=now, event_type="attribute_set", actor_id="system", visibility="system",
               payload={"subject_id": subject, "key": key, "value": value})


def person(conn: sqlite3.Connection, pid: Any) -> Any:
    return conn.execute("SELECT * FROM people WHERE id = ?", (pid,)).fetchone()


def trust_of(conn: sqlite3.Connection, a: str, b: str) -> int:
    row = conn.execute("SELECT trust FROM relationships WHERE person_id = ? AND target_id = ?", (a, b)).fetchone()
    return int(row["trust"]) if row else 0


def care_for(conn: sqlite3.Connection, watcher: Any, target_id: str) -> int:
    """How much one resident minds what happens to another. Below zero, they would rather enjoy it."""
    if not target_id:
        return 0
    w = str(watcher["id"])
    life = json.loads(watcher["life_json"] or "{}")
    care = max(trust_of(conn, w, target_id), trust_of(conn, target_id, w) // 2, key=abs)
    if target_id in (life.get("likes") or []):
        care += 25
    if target_id in (life.get("dislikes") or []):
        care = min(care, 0) - 40
    if "protective" in traits_of(watcher) and care > -20:
        care += 10
    return care


def feels(conn: sqlite3.Connection, w: Any, weight: int, target_id: str, *, own_place: bool = False) -> int:
    """The change in one onlooker's opinion of somebody who did a thing of this weight to `target_id`."""
    if weight <= 0:
        return 0
    care = care_for(conn, w, target_id)
    if care <= -20 and weight < 60:
        return min(8, 2 + weight // 6)
    d = -weight * 0.34 * (1 + max(0, care) / 60)
    d *= {"timid": 1.15, "wry": 0.65, "fierce": 0.8, "warm": 1.2, "cool": 1.0}[temper(w)]
    if own_place:
        d *= 1.5
    return -max(1, round(-d))


def strength(conn: sqlite3.Connection, row: Any) -> int:
    pid = str(row["id"])
    s = 50 + {"fierce": 10, "timid": -8}.get(temper(row), 0)
    skills = {str(x).lower() for x in json.loads(row["skills_json"] or "[]")} if isinstance(json.loads(row["skills_json"] or "[]"), list) else set(json.loads(row["skills_json"]))
    s += 10 * bool(skills & {"deck-work", "dock-loading", "cargo-ops"}) + 5 * bool(skills & {"hull-repair", "maintenance", "prospecting"})
    s -= max(0, int(row["age"]) - 45) // 2 + (12 if "light-boned" in traits_of(row) else 0)
    s -= (100 - health(conn, pid)) // 3
    s -= 8 * drunk_level(conn, pid, str(get_meta(conn, "current_time") or ""))
    return s


def health(conn: sqlite3.Connection, pid: str) -> int:
    return int(attr(conn, pid, "health", 100))


def health_words(n: int) -> str:
    return "" if n >= 90 else "bruised" if n >= 65 else "hurt" if n >= 40 else "badly hurt"


def drunk_level(conn: sqlite3.Connection, pid: str, now: str) -> int:
    d = attr(conn, pid, "drunk", None)
    return int(d["level"]) if isinstance(d, dict) and str(d.get("until")) > now else 0


def barred(conn: sqlite3.Connection, player_id: str, place_id: str, now: str) -> dict[str, Any] | None:
    b = attr(conn, player_id, f"barred:{place_id}", None)
    return b if isinstance(b, dict) and str(b.get("until") or "") > now else None


def flag(conn: sqlite3.Connection, player_id: str, now: str) -> dict[str, Any] | None:
    f = attr(conn, player_id, "conduct_flag", None)
    return f if isinstance(f, dict) and str(f.get("until") or "") > now else None


def grievance(conn: sqlite3.Connection, npc_id: str, player_id: str) -> dict[str, Any] | None:
    g = attr(conn, npc_id, f"grievance:{player_id}", None)
    return g if isinstance(g, dict) and not g.get("settled") else None


def when(iso: str, now: str) -> str:
    from methuselah.play.words import day_clock

    return day_clock(iso, now)


# ---------- checks other parts of the engine make ----------


def check_door(conn: sqlite3.Connection, player_id: str, place: Any, now: str) -> None:
    """Refuse a walk into a place the player has been thrown out of."""
    b = barred(conn, player_id, str(place["id"]), now)
    if b:
        raise RefusalError(f"You were thrown out of {place['name']}, and they will not have you back before {when(str(b['until']), now)}."
                           + (" An apology to whoever runs it might change that, if you can catch them somewhere else." if b.get("by") else ""))


def check_hire(conn: sqlite3.Connection, player_id: str, job: Any, now: str) -> None:
    """Refuse work the player has made impossible for themselves."""
    boss = str(job["employer_id"] or "")
    g = grievance(conn, boss, player_id) if boss else None
    if g and int(g.get("weight") or 0) >= 12:
        raise RefusalError(f"{tok(boss)} will not take you on after what you did. Put it right between you first.")
    if g and g.get("kind") in ("walked out", "lost parcel", "never did it", "gave up") and seconds_between(str(g["at"]), now) < 20 * 3600:
        raise RefusalError(f"{tok(boss)} is not giving you more work today, after you {g['did']}. An apology might help, or a night\u2019s sleep.")
    if job["job_kind"] == "delivery":
        return
    f = flag(conn, player_id, now)
    if f:
        raise RefusalError(f"There is a conduct flag on your dock pass until {when(str(f['until']), now)}, because you {f.get('why')}. "
                           "Nobody hires past a flag. You can still carry parcels.")
    if job["job_kind"] in ("shift", "berth"):
        if health(conn, player_id) < 40:
            raise RefusalError("You are too badly hurt to work. The clinic can see to you, or a few days' rest will.")
        if drunk_level(conn, player_id, now) >= 2:
            raise RefusalError(f"You smell of vat spirit and cannot stand straight. Come back sober, after {when(str(attr(conn, player_id, 'drunk')['until']), now)}.")


def cold_shoulder(conn: sqlite3.Connection, log: EventLog, *, npc: Any, player_id: str, now: str) -> dict[str, Any] | None:
    """What somebody you wronged says instead of talking to you."""
    g = grievance(conn, str(npc["id"]), player_id)
    if not g or str(g.get("until") or "") <= now:
        return None
    n = int(g.get("tried") or 0)
    put(None, log, now, str(npc["id"]), f"grievance:{player_id}", {**g, "tried": n + 1})
    lines = COLD[temper(npc)]
    out: dict[str, Any] = {"settle": "You could say sorry, or leave it a while."}
    if n < len(lines):
        out["says"] = lines[n]
    else:
        out["does"] = voice("{W} turns {their} back until you go away.", npc)
    return out


def remark(conn: sqlite3.Connection, log: EventLog, *, npc: Any, player_id: str, now: str) -> str | None:
    """Something they have heard about you, or saw you do, said once."""
    nid = str(npc["id"])
    for row in conn.execute("SELECT key, value_json FROM attributes WHERE subject_id = ? AND key LIKE 'heard:%' ORDER BY key DESC", (nid,)).fetchall():
        h = json.loads(row["value_json"])
        if h.get("said") or h.get("who") != player_id:
            continue
        if h.get("saw") and seconds_between(str(h["at"]), now) < 5 * 3600:
            continue
        tale = attr(conn, player_id, "tale:" + str(row["key"]).split(":", 1)[1], None)
        put(None, log, now, nid, str(row["key"]), {**h, "said": now})
        if not isinstance(tale, dict) or tale.get("target") == nid:
            continue
        if h.get("mine"):
            return LET_DOWN[temper(npc)][0].format(did=str(tale["did"]))
        side = "for" if int(h.get("felt") or 0) > 0 else "against"
        pool = SAW[side] if h.get("saw") else REMARKS[(side, temper(npc))]
        return pool[_det_int(get_meta(conn, "seed", "0"), "remark", nid, row["key"], mod=len(pool))].format(did=str(tale["did"]))
    return None


# ---------- the plan: what the player is told before they do it ----------


def fine_for(r: Room, weight: int) -> int:
    prior = int(attr(r.conn, r.me, "offences", 0))
    f = weight * {"strict": 2.4, "medium": 1.5, "loose": 0.9}[r.law] * (1 + 0.5 * min(prior, 4))
    return max(5, int(round(f / 5.0)) * 5)


def report_chance(r: Room, weight: int, seen: int) -> int:
    if weight < 8 or not seen:
        return 0
    p = {"strict": 80, "medium": 50, "loose": 22}[r.law] + 6 * min(4, seen) + weight // 4
    return max(5, min(97, p if weight >= 18 else p // 2))


def object_here(r: Room, thing: str) -> dict[str, Any] | None:
    """A thing by that name in the room or in the player's hands, with an owner and a price."""
    from methuselah.improvise import _seed_world_objects

    ask = set(re.findall(r"[a-z]+", thing.lower())) - {"the", "a", "an", "some", "my", "her", "his", "their", "of", "off", "from"}
    if not ask:
        return None
    seeded = _seed_world_objects(r.conn)
    states = dict(seeded)
    for row in r.conn.execute("SELECT subject_id, value_json FROM attributes WHERE key = 'state' AND subject_id LIKE 'object:%'").fetchall():
        st = json.loads(row["value_json"])
        if isinstance(st, dict):
            states[str(row["subject_id"])[7:]] = st
    for slug, st in sorted(states.items()):
        label = str(st.get("label") or slug).lower()
        mine = st.get("holder_type") == "person" and st.get("holder_id") == r.me
        here = st.get("holder_type") == "place" and st.get("holder_id") == r.pid
        if (mine or here) and not st.get("requires_fact") and ask <= set(re.findall(r"[a-z]+", label)) | {x.rstrip("s") for x in label.split()}:
            return {"slug": slug, "label": label, "owner": st.get("owner_id"), "portable": bool(st.get("portable")), "mine": mine,
                    "worth": GENERIC_THINGS.get(label.split()[-1].rstrip("s"), 35), "state": dict(st, slug=slug), "broken": st.get("broken")}
    words = [w for w in re.findall(r"[a-z]+", thing.lower())]
    if any(set(re.findall(r"[a-z]+", str(st.get("label") or "").lower())) <= ask for st in states.values()):
        return None  # that very thing exists, and it is somewhere else
    if any(w in GOODS for w in words) and r.tags & {"food", "eatery"}:
        good = next(w for w in words if w in GOODS)
        label = {"noodle": "noodles", "food": "noodles", "soup": "broth"}.get(good, good)
        return {"slug": "", "label": label, "owner": owner(r), "portable": True, "mine": False, "worth": 8, "food": True}
    for w in reversed(words):
        base = w if w in GENERIC_THINGS else w.rstrip("s")
        if base in GENERIC_THINGS:
            if base in GEAR and not r.tags & set(GEAR[base].split()):
                return None
            return {"slug": "", "label": base, "owner": owner(r), "portable": GENERIC_THINGS[base] <= 25 and base not in ("floor", "wall", "sign", "stool", "chair"),
                    "mine": False, "worth": GENERIC_THINGS[base], "loose": True}
    return None


def owner(r: Room) -> str | None:
    """Who answers for this place."""
    rows = r.conn.execute("SELECT id, job_title FROM people WHERE job_place_id = ? AND is_player = 0 AND status = 'alive' ORDER BY id", (r.pid,)).fetchall()
    if not rows or r.tags & {"berth", "dock", "public-square", "concourse"}:
        return None
    return str(max(rows, key=lambda x: bool(re.search(r"(?i)owner|keeper|manager|registrar|agent|fitter|broker|manifest|technician", str(x["job_title"]))))["id"])


def carrying(conn: sqlite3.Connection, pid: str) -> list[tuple[str, dict[str, Any]]]:
    out = []
    for row in conn.execute("SELECT subject_id, value_json FROM attributes WHERE key = 'state' AND subject_id LIKE 'object:%' ORDER BY subject_id").fetchall():
        st = json.loads(row["value_json"])
        if isinstance(st, dict) and st.get("holder_type") == "person" and st.get("holder_id") == pid:
            out.append((str(row["subject_id"])[7:], st))
    return out


def clean_phrase(text: str) -> str:
    """The player's own words for what they do, with {x} where the other person goes. Never trusted as anything but words."""
    parts = [re.sub(r"[^\w' ,-]", "", x) for x in text.split("{x}")]
    return re.sub(r"\s+", " ", "{x}".join(parts[:2]))[:110].strip()


def plan(eng: Engine, deed: dict[str, Any], player: Any, now: str) -> tuple[Room, dict[str, Any]]:
    """Check a deed can be tried, and settle who and what it is about."""
    said = " ".join(str(deed.get("said") or "").split())[:200]
    low = said.lower().replace("\u2019", "'")
    for pat, why in WHY_NOT:
        if re.search(pat, low):
            raise RefusalError(why)
    verb = re.sub(r"[^a-z]", "", str(deed.get("verb") or "").lower())[:20]
    kind = str(deed.get("kind") or VERBS.get(verb) or "odd")
    if kind not in KINDS:
        raise RefusalError("That is not something a person can do.")
    k = KINDS[kind]
    assert_on_station_for_action(eng.conn, str(player["id"]), action_label="do that")
    r = room(eng, player, now)
    d: dict[str, Any] = {"kind": kind, "verb": verb or kind, "said": said, "phrase": clean_phrase(str(deed.get("phrase") or ""))}

    target = None
    if deed.get("person"):
        target = person(eng.conn, deed["person"]) or eng.conn.execute("SELECT * FROM people WHERE opaque_ref = ?", (str(deed["person"]),)).fetchone()
        if target is None or all(str(x["id"]) != str(target["id"]) for x in r.folk):
            raise RefusalError("They are not here.")
        d["target"] = str(target["id"])
    if k.target == "person" and target is None:
        raise RefusalError("There is nobody here to do that to." if not r.folk else "Say who you mean.")
    if target is not None and kind in ("touch", "grope") and int(target["age"]) < 18:
        raise RefusalError("The story does not go there.")

    thing = None
    if deed.get("thing"):
        thing = object_here(r, str(deed["thing"]))
        if thing is None and kind in ("steal", "break", "give") and not (kind == "steal" and target is not None):
            what = re.sub(r"^(?:the|an?|some|my)\s+", "", str(deed["thing"]).strip())[:40]
            raise RefusalError("You are not carrying that." if kind == "give" else f"You look, but there is no {what} here to {'take' if kind == 'steal' else d['verb']}.")
        if thing:
            d["thing"] = {x: thing.get(x) for x in ("slug", "label", "owner", "portable", "mine", "worth", "food", "loose", "broken")}
    if kind == "steal" and target is not None and thing is None and deed.get("thing") and deed.get("style") != "till" and "thing" not in d:
        raise RefusalError(f"You cannot see any such thing on {pronouns(target['appearance'])[1]}.")
    if kind == "break" and thing is None:
        raise RefusalError("Break what? Name something you can see.")
    if kind == "break" and thing and thing.get("broken"):
        raise RefusalError(f"The {thing['label']} is already broken.")
    if kind == "steal" and target is not None and thing is None and deed.get("thing") and fibs.words_in(target, str(deed["thing"])):
        label = re.sub(r"^(?:the|an?|some|my|her|his|their)\s+", "", str(deed["thing"]).strip().lower())[:40]
        thing = {"slug": "", "label": label, "owner": str(target["id"]), "portable": True, "mine": False, "worth": 12, "loose": True}
        d["thing"] = dict(thing)
    if kind == "steal" and deed.get("style") == "till":
        if not r.tags & {"food", "eatery", "exchange"}:
            raise RefusalError("There is no till here.")
        boss = owner(r)
        if boss is None or all(str(x["id"]) != boss for x in r.awake):
            raise RefusalError("The till is locked when nobody is behind it.")
        target = person(eng.conn, boss)
        d["target"], d["style"] = boss, "till"
        d.pop("thing", None)
        thing = None
    if kind == "claim":
        fibs.shape(eng.conn, d, deed, r)
    if kind == "stow":
        ship = eng.conn.execute("SELECT id FROM ships WHERE status IN ('berthed', 'docked') AND berth_place_id = ? ORDER BY id LIMIT 1", (r.pid,)).fetchone()
        if ship is None:
            raise RefusalError("No ship is berthed here.")
        d["ship"] = str(ship["id"])
    if kind == "open_parcel":
        job = eng.conn.execute("SELECT id FROM jobs WHERE holder_id = ? AND status = 'active' AND job_kind = 'delivery' ORDER BY id LIMIT 1", (r.me,)).fetchone()
        if job is None:
            raise RefusalError("You are not carrying a parcel.")
        if attr(eng.conn, r.me, f"parcel_opened:{job['id']}", None):
            raise RefusalError("You have already had a look. It is still nobody's business.")
        d["job"] = str(job["id"])
    if kind == "force_pod":
        if player["bunk_place_id"] != r.pid:
            raise RefusalError("Your pod is not here.")
        if int(player["bunk_nights_left"] or 0) > 0:
            raise RefusalError("Your pod is not locked. You have paid for it. Just go to sleep.")
    if kind in ("squat", "rummage") and kind == "squat" and "bunks" not in r.tags and not home(r):
        raise RefusalError("There are no pods here.")
    if kind == "tab":
        boss = owner(r)
        if not r.tags & {"food", "eatery"} or boss is None or all(str(x["id"]) != boss for x in r.awake):
            raise RefusalError("Nobody here keeps a slate for you.")
        target = person(eng.conn, boss)
        d["target"] = boss
    if kind == "steal":
        if thing and thing.get("mine"):
            raise RefusalError(f"You already have the {thing['label']}.")
        if thing and not thing["portable"]:
            many = thing["label"].endswith("s")
            raise RefusalError(f"The {thing['label']} {'are' if many else 'is'} bolted down, or as good as. You could damage {'them' if many else 'it'}. You could not walk off with {'them' if many else 'it'}.")
        if thing is None and target is None:
            raise RefusalError("Steal what? Name a thing you can see, or a person whose pocket you mean.")
    if kind == "give" and (thing is None or not thing.get("mine")):
        have = [str(st.get("label")) for _s, st in carrying(eng.conn, r.me)]
        raise RefusalError("You have nothing to give but scrip. Say how much." if not have else f"You could give scrip, or what you carry: {', '.join(have)}.")
    if kind == "sneak":
        dest = eng.conn.execute("SELECT * FROM places WHERE id = ?", (deed.get("place"),)).fetchone()
        if dest is None:
            raise RefusalError("Sneak into where?")
        if str(dest["id"]) == r.pid:
            raise RefusalError(f"You are already in {dest['name']}.")
        d["place"] = str(dest["id"])
    if kind in ("stab", "kill") or deed.get("weapon"):
        w = object_here(r, str(deed.get("weapon") or "")) if deed.get("weapon") else None
        if deed.get("weapon") and w is None:
            raise RefusalError(f"You have no {str(deed['weapon'])[:30]}, and there is none in reach.")
        if kind == "stab" and w is None:
            raise RefusalError("You have nothing with an edge on it. Bare hands are what you have.")
        if w:
            d["weapon"] = w["label"]
    if kind == "drink" and not r.tags & {"concourse", "public-square", "dock", "berth", "bunks", "commons", "plaza"}:
        raise RefusalError("There is nothing stronger than tea here. On the docks and in the bunk decks somebody usually has a bottle of vat spirit.")
    if kind == "drink" and not r.awake and not r.crowd:
        raise RefusalError("Nobody is about, and the bottle belongs to somebody else.")
    if kind == "mend":
        if "clinic" not in r.tags:
            raise RefusalError("The clinic does that, not here.")
        if health(r.conn, r.me) >= 95:
            raise RefusalError("There is nothing wrong with you.")
        if not r.staff:
            raise RefusalError("Nobody is on duty to see to you.")
    if kind == "beg" and not r.awake and not r.crowd:
        raise RefusalError("There is nobody here to beg from.")
    if deed.get("style") in ("dash", "till"):
        d["style"] = str(deed["style"])
    if kind == "refuse_pay" and d.get("style") == "dash" and not r.tags & {"food", "eatery"}:
        raise RefusalError("There is nothing to eat here.")
    if kind == "refuse_pay" and target is None:
        boss = owner(r)
        target = next((x for x in r.staff if str(x["id"]) == boss), r.staff[0] if r.staff else None)
        if target is None:
            raise RefusalError("Nobody here is asking you for money.")
        d["target"] = str(target["id"])
    if kind == "apologise":
        g = grievance(r.conn, d["target"], r.me)
        if g is None:
            raise RefusalError(f"{tok(d['target'])} looks puzzled. You have done nothing to them that needs it.")
    if kind == "help" and target is not None and not any(str(x["id"]) == d["target"] for x in r.awake):
        raise RefusalError(f"{tok(d['target'])} is asleep.")
    d["weight"] = weigh(r, d)
    return r, d


def weigh(r: Room, d: dict[str, Any]) -> int:
    k = KINDS[d["kind"]]
    w = k.weight
    t = d.get("thing")
    if t and d["kind"] in ("break", "steal", "mess"):
        w += int(t["worth"]) // (4 if d["kind"] == "steal" else 5)
        if t.get("mine") or (d["kind"] == "break" and not t.get("owner") and r.law == "loose"):
            w //= 3
    if d["kind"] == "claim":
        w = fibs.weight(r, d)
    if d.get("weapon"):
        w = int(w * 1.7)
    if d["kind"] == "touch" and d.get("target"):
        close = trust_of(r.conn, d["target"], r.me)
        need = {"kiss": 60, "caress": 60, "stroke": 60, "hold": 45, "cuddle": 45, "hug": 25, "embrace": 25, "flirt": 30, "tickle": 35}.get(d["verb"], 5)
        w = 0 if close >= need else 6 + (need - close) // 6
    return w


def minutes_for(r: Room, d: dict[str, Any]) -> int:
    if d["kind"] == "sneak":
        from methuselah.navigation import find_route_plan

        return int(find_route_plan(r.conn, r.pid, d["place"], at_time=r.now, check_open=False)["total_minutes"])
    return KINDS[d["kind"]].minutes


def names_missing_thing(eng: Engine, text: str) -> str | None:
    """A thing the player's words name that is not in this room, such as a kettle on the docks."""
    if find_thing(eng, text):
        return None
    for w in re.findall(r"[a-z]+", text.lower()):
        base = w if w in GENERIC_THINGS else w.rstrip("s")
        if base in GEAR:
            return base
    return None


def forecast(r: Room, d: dict[str, Any]) -> list[str]:
    """The likely cost, from what the player could judge for themselves."""
    out: list[str] = []
    w, k = int(d["weight"]), KINDS[d["kind"]]
    t = person(r.conn, d["target"]) if d.get("target") else None
    onlookers = [x for x in r.awake if t is None or str(x["id"]) != str(t["id"])]
    seen = len(onlookers) + r.crowd
    if t is not None and (k.harm or d["kind"] in ("grope", "rob")):
        gap = strength(r.conn, t) - strength(r.conn, r.player)
        out.append("They look stronger than you, and may hit back." if gap > 6 else "They may hit back." if gap > -12 else "They do not look like much of a match for you.")
    if d["kind"] == "sneak":
        out.append("If you are caught you will be put out, and probably fined.")
    elif seen:
        eyes = f"{len(onlookers)} other{'s' if len(onlookers) != 1 else ''} would see" if onlookers else "People passing would see"
        out.append(eyes + (", and word gets round." if w >= 14 else "."))
    elif w >= 14:
        out.append("Nobody else is here to see it.")
    if w >= 8 and d["kind"] != "sneak":
        out.append({"strict": f"This place calls the Port Office. Expect a fine of about {fine_for(r, w)} scrip.",
                    "medium": f"There could be a fine of about {fine_for(r, w)} scrip.",
                    "loose": f"People here often settle things themselves, but there could be a fine of about {fine_for(r, w)} scrip."}[r.law])
    if d.get("thing") and d["kind"] == "break" and d["thing"].get("owner"):
        out.append(f"You would owe about {d['thing']['worth']} scrip for it.")
    if w >= 12 and r.closed_in and r.staff and d["kind"] != "sneak" and not home(r):
        out.append("You would very likely be thrown out.")
        sh = active_shift(r)
        if sh:
            out.append("You would lose the rest of your shift.")
    if w >= 20 and not (d["kind"] == "threaten" and not int(attr(r.conn, str(d.get("target")), f"threats:{r.me}", 0))):
        out.append("A conduct flag on your dock pass would stop you being hired for days.")
    if w >= 45:
        out.append("You could be locked up for it.")
    if d["kind"] == "kill" or k.harm and t is not None and health(r.conn, str(t["id"])) - k.harm * 1.7 <= 0:
        out.append("They could die. That cannot be undone.")
    return out


def home(r: Room) -> bool:
    return r.player["bunk_place_id"] == r.pid


def active_shift(r: Room) -> Any:
    return r.conn.execute("SELECT * FROM jobs WHERE status = 'active' AND job_kind = 'shift' AND holder_id = ? AND location_id = ?", (r.me, r.pid)).fetchone()


# ---------- doing it ----------


class Telling:
    """The outcome, line by line, as the player would live it."""

    def __init__(self) -> None:
        self.lines: list[dict[str, Any]] = []
        self.marks: dict[str, Any] = {}

    def act(self, text: str, t: str = "act") -> None:
        if text:
            self.lines.append({"t": t, "text": upper_first(text)})


def tell_act(d: dict[str, Any], *, tried: bool = False) -> str:
    """'You punch the clerk in the face', from the player's own words."""
    lead = "You go to " if tried else "You "
    x = tok(d["target"]) if d.get("target") else "somebody"
    if d["kind"] == "kill":
        lead = "You try to "
    if d.get("phrase"):
        return lead + d["phrase"].replace("{x}", x)
    bits = [d["verb"]]
    if d.get("target"):
        bits.append(x)
    elif d.get("thing"):
        bits.append(f"the {d['thing']['label']}")
    return lead + " ".join(bits)


def did_words(r: Room, d: dict[str, Any]) -> str:
    k = KINDS[d["kind"]]
    if d.get("did"):
        return str(d["did"])
    x = tok(d["target"]) if d.get("target") else ""
    if d["kind"] in ("hit", "shove", "slap", "choke", "odd") and d.get("phrase"):
        first, _, rest = d["phrase"].partition(" ")
        out = f"{past(first)} {rest}".strip().replace("{x}", x or "somebody")
    elif d["kind"] == "steal":
        th = d.get("thing")
        own = tok(th["owner"]) if th and th.get("owner") else ""
        out = f"stole {('the ' + th['label']) if th else 'money'}" + (f" from {own or x}" if own or x else "")
    elif d["kind"] == "block" and not x:
        out = f"blocked the way at {r.place['name']}"
    elif d["kind"] == "odd":
        out = f"{past(d['verb'])}{(' ' + x) if x else ''}"
    else:
        dest = person_place(r, d.get("place"))
        out = k.past.format(x=x or "somebody", t=f"the {d['thing']['label']}" if d.get("thing") else "the place", p=dest)
    return out if d["kind"] == "sneak" else f"{out} at {r.place['name']}" if "at " not in out and r.pid else out


def person_place(r: Room, pid: Any) -> str:
    row = r.conn.execute("SELECT name FROM places WHERE id = ?", (pid or r.pid,)).fetchone()
    return str(row["name"]) if row else "a closed place"


def perform_deed(eng: Engine, *, deed: dict[str, Any], player: Any, now: str) -> dict[str, Any]:
    """Carry a deed out and leave its marks. Runs inside the engine's write transaction."""
    r, d = plan(eng, deed, player, now)
    t = Telling()
    put(r, r.log, now, r.me, "deeds_done", r.serial + 1)
    hidden = is_hidden(r)
    if hidden and d["kind"] not in ("hide", "steal", "follow", "sneak"):
        put(r, r.log, now, r.me, "hidden", None)
        hidden = False
    {"shove": harm, "slap": harm, "hit": harm, "choke": harm, "stab": harm, "kill": harm, "grope": harm, "spit": harm,
     "threaten": threaten, "rob": threaten, "steal": steal, "break": damage, "mess": damage, "block": block, "follow": follow, "hide": hide,
     "sneak": sneak, "give": give, "help": lend_hand, "touch": touch, "perform": perform, "beg": beg, "drink": drink, "refuse_pay": refuse_pay,
     "apologise": apologise, "mend": mend, "rough": rough, "squat": squat, "claim": fibs.claim, "rummage": fibs.rummage, "stow": fibs.stow,
     "open_parcel": fibs.open_parcel, "force_pod": fibs.force_pod, "tab": fibs.tab, "gesture": gesture, "odd": odd}[d["kind"]](r, d, t)
    after = eng._current_time()
    spent = seconds_between(now, after) // 60
    want = 0 if t.marks.get("moved") else KINDS[d["kind"]].minutes
    if spent < want and person(r.conn, r.me)["status"] == "alive":
        pass_time(r, want - spent)
    r.log.append(sim_time=eng._current_time(), event_type="deed_done", actor_id=r.me, location_id=r.pid, visibility="system",
                 payload={"kind": d["kind"], "verb": d["verb"], "target": d.get("target"), "thing": (d.get("thing") or {}).get("label"),
                          "weight": d["weight"], "rolls": r.rolls})
    return {"deed": d["kind"], "lines": t.lines, **t.marks}


def pass_time(r: Room, mins: int, *, through: bool = False) -> None:
    if mins > 0:
        spend_player_hours(r.eng, activity="deed", reason="deed", minutes=mins, allow_active_shift=True, through=through)


def is_hidden(r: Room) -> bool:
    h = attr(r.conn, r.me, "hidden", None)
    return isinstance(h, dict) and h.get("place") == r.pid and seconds_between(str(h["at"]), r.now) < 3 * 3600


def onlookers(r: Room, d: dict[str, Any]) -> list[Any]:
    return [x for x in r.awake if str(x["id"]) != d.get("target")]


def answer(r: Room, t: Telling, row: Any, how: str) -> None:
    t.act(voice(r.pick(ANSWERS[(how, temper(row))], how, row["id"]), row))


def trust(r: Room, npc: str, delta: int, note: str, *, cap: int | None = None, source: str = "deed") -> int:
    if not delta:
        return 0
    got, _ = change_trust(r.conn, r.log, npc_id=npc, target_id=r.me, delta=delta, sim_time=r.eng._current_time(), note=note,
                          location_id=r.pid, source=source, max_daily_for_source=cap)
    return got


def hurt(r: Room, row: Any, amount: int, how: str) -> int:
    """Lower somebody's health, and start it mending. Returns what is left."""
    pid, now = str(row["id"]), r.eng._current_time()
    left = max(0, health(r.conn, pid) - amount)
    if pid == r.me:
        left = max(8, left)  # a fight in a room full of people ends before that
    put(r, r.log, now, pid, "health", left)
    put(r, r.log, now, pid, "last_injury", {"severity": "minor" if amount < 12 else "moderate" if amount < 30 else "severe", "cause": how, "at": now})
    due = f"deed:mend:{pid}"
    if left and r.conn.execute("SELECT 1 FROM due_events WHERE id = ? AND status = 'pending'", (due,)).fetchone() is None:
        schedule_due_event(r.log, sim_time=now, due_id=due, due_time=add_duration(now, hours=12), priority=PRIORITY_OUTCOME, kind="deed_mend", payload={"person_id": pid})
    return left


def harm(r: Room, d: dict[str, Any], t: Telling) -> None:
    k, target = KINDS[d["kind"]], person(r.conn, d["target"])
    out_cold = all(str(x["id"]) != d["target"] for x in r.awake)
    me, them = strength(r.conn, r.player), strength(r.conn, target)
    land = 96 if out_cold or d["kind"] in ("grope", "spit") else max(20, min(93, 62 + (me - them) // 2))
    ok = r.roll("land") < land
    alive = True
    if ok:
        t.act(tell_act(d) + ".")
        if k.harm:
            amount = round(k.harm * (0.75 if r.light else 1.0) * (1.6 if d.get("weapon") else 1.0) * (0.7 + r.roll("force") / 160))
            left = hurt(r, target, amount, f"{d['verb']} in a fight")
            if r.light:
                t.act("With almost no weight to hold you down, it sends the two of you drifting apart.")
            if left <= 0:
                alive = False
            elif amount >= 9:
                they, _them, their = pronouns(target["appearance"])
                be = "are" if they == "they" else "is"
                t.act(f"{tok(target['id'])} is badly hurt. {upper_first(they)} {be} not getting up on {their} own." if left < 35
                      else r.pick(("There is blood on the floor, small round drops of it.", "You feel it in your knuckles all the way to the elbow.",
                                   "It lands with a flat, ordinary sound."), "blow") if d["kind"] == "hit" else "It hurts. That much is plain.")
    else:
        d["weight"] = int(d["weight"]) * 2 // 3
        t.act(tell_act(d, tried=True) + ", but " + r.pick(("the swing goes wide.", "it does not land.", "you are too slow."), "miss"))
    if not alive:
        from methuselah.transitions import person_dies

        t.act(f"{tok(target['id'])} does not move again.")
        person_dies(r.conn, r.log, sim_time=r.eng._current_time(), person_id=d["target"], cause="killed in a fight", official_cause="killed by another person")
    elif not out_cold:
        back = {"fierce": 72, "cool": 38, "warm": 26, "wry": 32, "timid": 10}[temper(target)] + (them - me) // 3
        if d["kind"] in ("spit", "slap"):
            back -= 15
        if r.roll("back") < back and health(r.conn, d["target"]) >= 25:
            amount = max(3, round((8 + r.roll("their force") / 8) * (0.75 if r.light else 1)))
            left = hurt(r, r.player, amount, "hit back in a fight")
            t.act(f"{tok(target['id'])} hits you back, harder than you expected." if amount > 12 else f"{tok(target['id'])} hits you back.")
            t.act(f"You are {health_words(left)}." if health_words(left) else "It stings, and no more than that.")
        else:
            answer(r, t, target, "hurt" if ok and k.harm else "bothered")
        left = health(r.conn, d["target"])
        if ok and left < 60 and "clinic" not in r.tags:
            hours = 30 if left < 35 else 5
            until = add_duration(r.eng._current_time(), hours=hours)
            r.log.append(sim_time=r.eng._current_time(), event_type="person_override_set", actor_id=d["target"], location_id="clinic-spinning-ward", visibility="public",
                         payload={"person_id": d["target"], "location_id": "clinic-spinning-ward", "activity": "Being patched up at the clinic", "until": until})
            t.act(f"Somebody helps {tok(target['id'])} away toward the clinic.")
    fallout(r, d, t, victim_awake=not out_cold, killed=not alive)


ENOUGH = {
    1: ("\u201cThat\u2019s twice,\u201d {w} says. \u201cThere isn\u2019t a third time that goes well for you.\u201d", "{W} says your name, slowly, the way people do when they mean to spell it out for somebody later."),
    2: ("{W} does not answer you. {They} {are} already talking to the Port Office.", "\u201cI told you,\u201d {w} says, and makes the call with you standing there."),
}


def threaten(r: Room, d: dict[str, Any], t: Telling) -> None:
    target = person(r.conn, d["target"])
    if all(str(x["id"]) != d["target"] for x in r.awake):
        t.act(f"{tok(target['id'])} is asleep and hears none of it.")
        d["weight"] = 0
        return
    t.act(tell_act(d) + ".")
    before = int(attr(r.conn, d["target"], f"threats:{r.me}", 0))
    put(r, r.log, r.now, d["target"], f"threats:{r.me}", before + 1)
    fear = 30 + {"timid": 32, "warm": 8, "wry": -5, "cool": -8, "fierce": -24}[temper(target)] + (strength(r.conn, r.player) - strength(r.conn, target)) // 2
    fear += 18 if d.get("weapon") else 0
    scared = r.roll("fear") < fear
    from methuselah.conversation import _reactions_for_person

    authored = _reactions_for_person(r.conn, d["target"]).get("threat")
    if scared:
        answer(r, t, target, "afraid")
        if d["kind"] == "rob":
            take = min(account_balance(r.conn, d["target"]) // 10, 10 + r.roll("purse") // 3)
            if take > 0:
                pay_or_charge(r.conn, r.log, from_account=d["target"], to_account=r.me, amount=take, sim_time=r.eng._current_time(), description="Taken by force",
                              entry_type="theft", actor_id=r.me, location_id=r.pid, visibility="private")
                t.act(f"You take {take} scrip from {pronouns(target['appearance'])[1]}.", "money")
    elif before:
        t.act(voice(r.pick(ENOUGH[min(before, 2)], "enough"), target))
    elif isinstance(authored, dict) and authored.get("says"):
        t.lines.append({"t": "said", "ref": str(target["opaque_ref"]), "text": str(authored["says"])})
    else:
        answer(r, t, target, "firm")
    t.marks["scared"] = scared
    warned = isinstance(authored, dict) and re.search(r"(?i)\b(?:one more|again)\b", str(authored.get("says") or ""))
    d["no_flag"] = before == 0
    d["flag"] = before >= 1 and bool(warned)  # what they said would happen next time, happens
    # The third time nobody waits to see whether it was meant.
    fallout(r, d, t, quiet=scared and temper(target) == "timid" and before < 2, seen_by_law=before >= 2 or d["flag"])


def steal(r: Room, d: dict[str, Any], t: Telling) -> None:
    from_person = bool(d.get("target")) and not d.get("thing")
    own = str((d.get("thing") or {}).get("owner") or d.get("target") or "") or None
    mark = next((x for x in r.awake if str(x["id"]) == own), None)
    th = d.get("thing")
    if th and not th.get("owner") and not th.get("food"):
        d["weight"] = 0  # nobody's, so it is only picking something up
        t.act(f"The {th['label']} belong{'' if th['label'].endswith('s') else 's'} to nobody in particular. You take {'them' if th['label'].endswith('s') else 'it'}.")
        take_thing(r, th, owner_id=r.me)
        return
    eyes = [x for x in r.awake if str(x["id"]) != own]
    chance = 78 - (34 if mark is not None else 0) - 7 * min(4, len(eyes)) - (12 if mark is not None and "observant" in traits_of(mark) else 0)
    chance += (22 if is_hidden(r) else 0) + (8 if r.crowd >= 9 else 0) - (10 if from_person else 0) - 8 * drunk_level(r.conn, r.me, r.now) - int((th or {}).get("worth") or 0) // 6
    clean = r.roll("light fingers") < max(8, min(92, chance))
    if clean:
        if d.get("style") == "till":
            fibs.till(r, d, t, True)
        elif th and th.get("food"):
            t.act(f"You walk off with the {th['label']} and eat fast, facing the wall. Nobody says anything.")
        elif th:
            t.act(f"The {th['label']} goes under your jacket. Nobody looks up.")
            take_thing(r, th)
        else:
            take = max(1, min(account_balance(r.conn, d["target"]) // 12, 4 + r.roll("purse") // 4))
            pay_or_charge(r.conn, r.log, from_account=d["target"], to_account=r.me, amount=take, sim_time=r.eng._current_time(), description="Lifted from a pocket",
                          entry_type="theft", actor_id=r.me, location_id=r.pid, visibility="private")
            t.act(f"Your fingers go in and come out with {take} scrip. {tok(d['target'])} has not noticed.", "money")
        if own:
            put(r, r.log, r.now, r.me, f"loot:{r.serial}", {"deed": d, "place": r.pid, "at": r.now, "did": did_words(r, d)})
            schedule_due_event(r.log, sim_time=r.now, due_id=f"deed:missed:{r.me}:{r.serial}", due_time=add_duration(r.now, hours=3 + r.roll("missed") % 6),
                               priority=PRIORITY_OUTCOME, kind="deed_missed", payload={"player_id": r.me, "serial": r.serial, "owner": own, "alone": len(eyes) == 0,
                                                                                      "odds": 65 if len(eyes) + r.crowd < 3 else 30, "roll": r.roll("found out")})
        d["weight"] = 0
        return
    what = f"the {th['label']}" if th else "the till" if d.get("style") == "till" else "the pocket"
    t.act(f"Your hand is on {what} when " + (f"{tok(own)} looks round." if mark is not None else f"{tok(eyes[0]['id'])} says, quite loudly, \u201cIs that yours?\u201d" if eyes
                                              else "somebody passing stops and watches you. You put it back."))
    if mark is not None:
        answer(r, t, mark, "robbed")
    if own and d.get("target") is None:
        d["target"] = own
    fallout(r, d, t, victim_awake=mark is not None)


def take_thing(r: Room, th: dict[str, Any], owner_id: str | None = None) -> None:
    slug = th.get("slug") or f"{re.sub(r'[^a-z0-9]+', '-', th['label'])}-{r.serial}"
    put(r, r.log, r.eng._current_time(), f"object:{slug}", "state",
        {"slug": slug, "label": th["label"], "owner_id": owner_id or th.get("owner"), "holder_type": "person", "holder_id": r.me, "portable": True, "requires_fact": None})


def damage(r: Room, d: dict[str, Any], t: Telling) -> None:
    th = d.get("thing")
    t.act(tell_act(d) + ".")
    if d["kind"] == "break" and th:
        tough = int(th["worth"])
        if tough >= 80 and r.roll("tough") < 55 and not d.get("weapon"):
            t.act(f"The {th['label']} is made for worse than you. It has a dent in it now, and so does your hand.")
            hurt(r, r.player, 4, "hit something harder than you")
            th["worth"] = tough // 4
        else:
            t.act(r.pick(("It goes with a crack that stops every conversation in the room." if r.awake or r.crowd else "The crack is very loud in an empty room.",
                          f"What is left of the {th['label']} drifts slowly to the floor." if r.light else f"What is left of the {th['label']} is no use to anyone."), "break"))
            now = r.eng._current_time()
            if th.get("slug"):
                from methuselah.improvise import _seed_world_objects

                st = attr(r.conn, f"object:{th['slug']}", "state", None) or _seed_world_objects(r.conn).get(th["slug"]) or {}
                put(r, r.log, now, f"object:{th['slug']}", "state", {**st, "broken": True})
            if th["label"] not in ("cup", "bowl", "mug", "plate", "glass", "spoon", "papers", "paper"):
                notice(r.log, now, r.pid, f"broken:{th['label']}", f"The {th['label']} here is broken. You broke it.")
                due = f"deed:fixed:{r.pid}:{th['label']}"
                if r.conn.execute("SELECT 1 FROM due_events WHERE id = ? AND status = 'pending'", (due,)).fetchone() is None:
                    schedule_due_event(r.log, sim_time=now, due_id=due, due_time=add_duration(now, days=3), priority=PRIORITY_OUTCOME, kind="deed_fixed",
                                       payload={"place_id": r.pid, "label": th["label"], "slug": th.get("slug")})
    own = (th or {}).get("owner") or (owner(r) if r.closed_in else None)
    seen = bool(r.awake) or r.crowd > 3
    if th and own and d["kind"] == "break" and seen and not th.get("mine"):
        charge(r, t, int(th["worth"]), str(own), f"Damage: {th['label']}", f"You owe {tok(own)} for the {th['label']}")
    here = next((x for x in r.awake if str(x["id"]) == str(own)), None)
    if here is not None and d["weight"] >= 4 and not d.get("target"):
        d["target"] = str(own)
        answer(r, t, here, "bothered")
    fallout(r, d, t, victim_awake=here is not None or bool(d.get("target")))


def notice(log: EventLog, now: str, place_id: str, key: str, text: str) -> None:
    log.append(sim_time=now, event_type="place_notice_set", actor_id="system", location_id=place_id, visibility="public",
               payload={"place_id": place_id, "notice_key": key, "text": text, "source_request_id": None})


def charge(r: Room, t: Telling, amount: int, to: str, desc: str, words: str) -> None:
    have = max(0, account_balance(r.conn, r.me))
    pay_or_charge(r.conn, r.log, from_account=r.me, to_account=to, amount=amount, sim_time=r.eng._current_time(), description=desc, entry_type="penalty",
                  actor_id=r.me, location_id=r.pid, visibility="private", allow_default=True)
    short = max(0, amount - have)
    t.act(f"{words}: {amount} scrip." + (f" You have only {have}, so {short} of it goes down as a debt." if short else ""), "money")


def block(r: Room, d: dict[str, Any], t: Telling) -> None:
    target = person(r.conn, d["target"]) if d.get("target") else None
    t.act(tell_act(d) + ("." if d.get("target") or " " in d.get("phrase", "") else " the way."))
    if target is None and not r.awake and not r.crowd:
        t.act("Nobody wants to get past. After ten minutes you feel foolish.")
        d["weight"] = 0
        return
    who = target if target is not None else (r.staff or r.awake or [None])[0]
    if who is None:
        t.act("People go round you, the way water goes round a post. One of them says something about it.")
        d["weight"] = 4
        fallout(r, d, t)
        return
    holds = r.roll("stand") < max(15, min(85, 50 + (strength(r.conn, r.player) - strength(r.conn, who)) // 2 + {"timid": 20, "fierce": -25}.get(temper(who), 0)))
    answer(r, t, who, "bothered")
    t.act("You stand there for ten minutes. Nothing gets past you, and nobody thanks you for it." if holds
          else f"{tok(who['id'])} puts a shoulder into you and goes by.")
    if d.get("target") is None:
        d["target"] = str(who["id"])
    fallout(r, d, t)


def follow(r: Room, d: dict[str, Any], t: Telling) -> None:
    target = person(r.conn, d["target"])
    limit = add_duration(r.now, hours=2)
    ahead, dest = r.now, None
    for _ in range(4):
        step = next_schedule_transition(r.conn, d["target"], ahead)
        if step is None or step[0] > limit:
            break
        ahead = step[0]
        if step[1] != r.pid:
            dest = step[1]
            break
    odds = 34 + (22 if "observant" in traits_of(target) else 0) - (20 if is_hidden(r) else 0) - (10 if r.crowd >= 9 else 0)
    caught = r.roll("noticed") < odds
    if dest is None:
        t.act(f"You keep {tok(target['id'])} in sight and wait. Half an hour goes by. {upper_first(pronouns(target['appearance'])[0])} stay{'' if pronouns(target['appearance'])[0] == 'they' else 's'} "
              "exactly where you started.")
        pass_time(r, 30)
        if caught:
            t.act(f"{tok(target['id'])} has noticed you staring, though.")
            answer(r, t, target, "bothered")
            fallout(r, d, t)
        else:
            d["weight"] = 0
        return
    pass_time(r, max(1, seconds_between(r.now, ahead) // 60 + 1))
    waited = seconds_between(r.now, r.eng._current_time()) // 60
    name = person_place(r, dest)
    t.act(f"You wait {waited} minutes until {tok(target['id'])} sets off, then follow a little way behind.")
    from_id = r.pid
    try:
        res = r.eng._execute_move_in_tx(dest, reason_prefix="follow")
    except RefusalError:
        t.act(f"You follow as far as {name}. The door shuts behind {pronouns(target['appearance'])[1]}, and it does not open for you.")
        d["weight"] = 10 if caught else 0
        if caught:
            t.act("Before it closes you get one long look over a shoulder.")
            fallout(r, d, t)
        return
    t.marks["moved"] = {"from": from_id, "place": dest}
    t.act(f"It leads you to {res['name']}.")
    if caught:
        t.act(f"At the end of the walk {tok(target['id'])} stops and turns round.")
        answer(r, t, target, "bothered")
        fallout(r, d, t, elsewhere=True)
    else:
        t.act("You are fairly sure you were not seen.")
        d["weight"] = 0


def hide(r: Room, d: dict[str, Any], t: Telling) -> None:
    odds = 72 - 9 * len(r.awake) + (12 if r.crowd >= 9 else 0) + (12 if parse_sim_time(r.now).hour >= 21 or parse_sim_time(r.now).hour < 6 else 0)
    if r.roll("out of sight") < max(12, min(94, odds)):
        put(r, r.log, r.now, r.me, "hidden", {"place": r.pid, "at": r.now})
        t.act("You find a place where the light does not reach, and keep still. After a few minutes the room has forgotten you.")
        t.act("While you stay out of sight, people will be easier to follow, to listen to, and to steal from.", "hint")
        t.marks["hidden"] = True
        return
    w = r.awake[0] if r.awake else None
    if w is None:
        t.act("You tuck yourself behind the nearest thing. A person going by looks straight at you and keeps walking.")
        return
    t.act("You tuck yourself into the nearest gap, which is not quite big enough.")
    t.act(voice(r.pick(WATCHING[("amused", temper(w))], "hide"), w))


def sneak(r: Room, d: dict[str, Any], t: Telling) -> None:
    dest = r.conn.execute("SELECT * FROM places WHERE id = ?", (d["place"],)).fetchone()
    from methuselah.navigation import find_route_plan

    route = find_route_plan(r.conn, r.pid, d["place"], at_time=r.now, check_open=False)
    arrive = str(route["arrival_time"])
    shut = not is_place_open(dest, arrive)[0]
    bar = barred(r.conn, r.me, d["place"], arrive)
    from_id = r.pid
    res = r.eng._execute_move_in_tx(d["place"], reason_prefix="sneak", uninvited=True)
    r2 = room(r.eng, r.eng._player_row(), r.eng._current_time())
    r2.rolls, r2.serial = r.rolls, r.serial
    t.marks["moved"] = {"from": from_id, "place": d["place"]}
    if not shut and not bar:
        t.act(f"You slip into {res['name']} as if you had something to hide. It is open, and nobody is stopping you.")
        d["weight"] = 0
        return
    odds = {"strict": 58, "medium": 40, "loose": 18}[r2.law] + 14 * len(r2.awake) + (15 if bar and r2.staff else 0)
    if r.roll("caught") < min(92, odds):
        t.act(f"You get the door of {res['name']} open and get four steps inside.")
        w = (r2.staff or r2.awake or [None])[0]
        t.act(f"{tok(w['id'])} is standing there." if w is not None else "A light comes on, and a night porter from the Port Office asks what you think you are doing.")
        if w is not None:
            answer(r2, t, w, "robbed" if temper(w) != "wry" else "bothered")
        d["weight"] = KINDS["sneak"].weight
        d["caught"] = True
        fallout(r2, d, t, force_out=True, seen_by_law=True)
        return
    d["weight"] = 0
    t.act(f"The lock at {res['name']} is older than the sign on it. You are in, and it is " + ("dark and quiet." if not r2.awake else "not empty, but nobody has seen you."))
    put(r2, r2.log, r2.now, r2.me, "hidden", {"place": r2.pid, "at": r2.now})
    from methuselah.improvise import _seed_world_objects

    lying = [str(o["label"]) for s, o in sorted(_seed_world_objects(r.conn).items()) if o["holder_id"] == r2.pid and o["portable"] and not o.get("requires_fact")
             and attr(r.conn, f"object:{s}", "state", None) is None]
    if lying:
        t.act(f"Things have been left out: {', '.join('the ' + x for x in lying)}.")


def give(r: Room, d: dict[str, Any], t: Telling) -> None:
    target, th = person(r.conn, d["target"]), d["thing"]
    slug = th["slug"]
    st = attr(r.conn, f"object:{slug}", "state", {})
    t.act(f"You give {tok(target['id'])} the {th['label']}.")
    put(r, r.log, r.now, f"object:{slug}", "state", {**st, "holder_id": d["target"], "owner_id": d["target"] if st.get("owner_id") in (None, r.me, d["target"]) else st.get("owner_id")})
    if st.get("owner_id") == d["target"]:
        t.act(f"{upper_first(pronouns(target['appearance'])[0])} know{'' if pronouns(target['appearance'])[0] == 'they' else 's'} it at once. It was {pronouns(target['appearance'])[2]} own.")
        answer(r, t, target, "bothered")
        trust(r, d["target"], 2, "gave back what was taken", cap=2)
        return
    answer(r, t, target, "pleased")
    trust(r, d["target"], 3 + min(5, int(th["worth"]) // 12), "gave them something", cap=8)


def lend_hand(r: Room, d: dict[str, Any], t: Telling) -> None:
    target = person(r.conn, d["target"])
    _loc, activity = effective_person_location(r.conn, target, r.now)
    slot = r.conn.execute("SELECT seen_as FROM schedules WHERE person_id = ? AND activity = ? AND seen_as IS NOT NULL LIMIT 1", (d["target"], activity)).fetchone()
    what = lower_first(str(slot["seen_as"])) if slot else ""
    t.act(f"You lend {tok(target['id'])} a hand for half an hour" + (f": {what}." if what else "."))
    ok = r.roll("useful") < 78
    if ok:
        got = trust(r, d["target"], 4, "lent a hand", cap=4)
        if got or trust_of(r.conn, d["target"], r.me) > 60:
            answer(r, t, target, "pleased")
        else:
            t.act(voice("{W} nods. You have done enough for one day, and {they} {say} so.", target))
    else:
        t.act("You are mostly in the way, and both of you know it.")
        trust(r, d["target"], 1, "tried to lend a hand", cap=4)
    if ok:
        for w in onlookers(r, d)[:3]:
            if care_for(r.conn, w, d["target"]) >= 25:
                trust(r, str(w["id"]), 1, "saw you lend a hand", cap=1)


def touch(r: Room, d: dict[str, Any], t: Telling) -> None:
    target = person(r.conn, d["target"])
    if all(str(x["id"]) != d["target"] for x in r.awake):
        d["weight"] = max(12, int(d["weight"]) * 2)
        t.act(tell_act(d) + f". {tok(target['id'])} wakes with a start.")
        answer(r, t, target, "bothered")
        fallout(r, d, t)
        return
    t.act(tell_act(d) + ".")
    if d["weight"] <= 0:
        answer(r, t, target, "pleased")
        trust(r, d["target"], 2, "a friendly touch", cap=2)
        return
    if d["weight"] >= 10:
        t.act(voice("{W} steps back and takes your hand off {them} as if it were a tool left in the wrong place.", target))
    answer(r, t, target, "bothered")
    fallout(r, d, t)


def perform(r: Room, d: dict[str, Any], t: Telling) -> None:
    days = attr(r.conn, r.me, "performed", {"days": 0, "last": "", "today": 0})
    today = r.now[:10]
    again = days["today"] if days["last"] == today else 0
    practice = int(days["days"])
    put(r, r.log, r.now, r.me, "performed", {"days": practice + (0 if again else 1), "last": today, "today": again + 1})
    t.act(tell_act(d) + ".")
    if not r.awake and not r.crowd:
        t.act("There is nobody to hear it. It is not bad practice.")
        return
    score = 30 + r.roll("show") // 2 + 6 * min(6, practice) - 12 * again - 5 * drunk_level(r.conn, r.me, r.now)
    if r.law == "strict":
        t.act("This is an office, not a stage. Every head turns, and none of them kindly.")
        d["weight"] = 8 + 8 * again
        who = (r.staff or r.awake or [None])[0]
        if who is not None:
            d["target"] = str(who["id"])
            answer(r, t, who, "bothered")
        fallout(r, d, t)
        return
    if score >= 55:
        t.act(r.pick(("People stop. Somebody taps the time on a crate, and for a few minutes the noise of the place goes along with you.",
                      "It goes well. You can tell because nobody coughs.",
                      "Halfway through, two people who were arguing stop arguing to listen."), "good"))
    elif score >= 38:
        t.act(r.pick(("It is all right. A few people look up, and one of them keeps looking.", "You get through it. Somebody claps, on principle."), "fair"))
    else:
        t.act(r.pick(("It goes badly, and then it goes on.", "You lose your place, find it, and lose the room."), "bad"))
    for w in r.awake[:3]:
        if score >= 45 or temper(w) in ("wry", "warm"):
            t.act(voice(r.pick(WATCHING[("amused", temper(w))], w["id"]), w))
            trust(r, str(w["id"]), 2 if score >= 55 else 1, "enjoyed the show", cap=2)
    tips = 0 if score < 45 else max(0, (score - 40) // 4 + r.crowd // 2 - 4 * again)
    if tips:
        pay_or_charge(r.conn, r.log, from_account="external:passers-by", to_account=r.me, amount=tips, sim_time=r.now, description="Tips from passers-by",
                      entry_type="tips", actor_id=r.me, location_id=r.pid, visibility="private")
        t.act(f"People leave you {tips} scrip.", "money")
    if again >= 2:
        t.act("It is the same crowd as before, and they have heard it.")
    skive(r, t)


def beg(r: Room, d: dict[str, Any], t: Telling) -> None:
    b = attr(r.conn, r.me, "begged", {"last": "", "today": 0})
    today = r.now[:10]
    again = b["today"] if b["last"] == today else 0
    put(r, r.log, r.now, r.me, "begged", {"last": today, "today": again + 1})
    t.act("You beg for twenty minutes, hand out, eyes down.")
    if r.law == "strict":
        t.act("Nobody begs in here. You are told so twice.")
        d["weight"] = 9
        fallout(r, d, t)
        return
    got = 0
    for w in r.awake[:5]:
        kind = {"warm": 60, "timid": 35, "wry": 25, "cool": 22, "fierce": 12}[temper(w)] + trust_of(r.conn, str(w["id"]), r.me) // 2 - 20 * again
        if r.roll(f"alms {w['id']}") < kind and account_balance(r.conn, str(w["id"])) > 60:
            n = 1 + r.roll(f"how much {w['id']}") % 4
            pay_or_charge(r.conn, r.log, from_account=str(w["id"]), to_account=r.me, amount=n, sim_time=r.now, description="Given to you", entry_type="gift",
                          actor_id=str(w["id"]), location_id=r.pid, visibility="private")
            got += n
            t.act(voice(f"{{W}} gives you {n} scrip and does not make a speech about it.", w))
        elif temper(w) in ("fierce", "wry", "cool"):
            t.act(voice(r.pick(("\u201cThere\u2019s work at the Hiring Hall,\u201d {w} says.", "{W} finds something to look at behind you."), w["id"]), w))
            trust(r, str(w["id"]), -1, "saw you begging")
    strangers = max(0, r.crowd // 2 - 2 * again)
    if strangers:
        pay_or_charge(r.conn, r.log, from_account="external:passers-by", to_account=r.me, amount=strangers, sim_time=r.now, description="Coins from passers-by",
                      entry_type="gift", actor_id=r.me, location_id=r.pid, visibility="private")
        got += strangers
    t.act(f"You have {got} scrip to show for it." if got else "You have nothing to show for it but the twenty minutes.", "money" if got else "act")
    skive(r, t)


def skive(r: Room, t: Telling) -> None:
    sh = active_shift(r)
    if sh is not None and any(str(x["id"]) == str(sh["employer_id"]) for x in r.awake):
        t.act(f"{tok(sh['employer_id'])} is paying you for this hour, and says so.")
        trust(r, str(sh["employer_id"]), -3, "idling on shift")


def drink(r: Room, d: dict[str, Any], t: Telling) -> None:
    price = 6
    if account_balance(r.conn, r.me) < price:
        raise RefusalError(f"A cup of vat spirit is {price} scrip, and you have less than that.")
    pay_or_charge(r.conn, r.log, from_account=r.me, to_account="external:passers-by", amount=price, sim_time=r.now, description="A cup of vat spirit", entry_type="purchase",
                  actor_id=r.me, location_id=r.pid, visibility="private")
    level = drunk_level(r.conn, r.me, r.now) + 1
    put(r, r.log, r.now, r.me, "drunk", {"level": level, "until": add_duration(r.now, hours=3 + 2 * level)})
    t.act({1: f"Somebody has a bottle of vat spirit under a jacket. {price} scrip buys you a cup of it. It tastes of algae and solder, and then it is warm.",
           2: "The second cup is better than the first, which is a bad sign.", 3: "The floor has started to have opinions. You laugh at something nobody said."}.get(
        level, "You drink, and the day comes apart into pieces."))
    pals = [w for w in r.awake if temper(w) != "timid"][:2]
    for w in pals if level <= 3 else []:
        if trust(r, str(w["id"]), 1 + (level == 1), "had a drink together", cap=2):
            t.act(voice(r.pick(("{W} holds out {their} own cup and knocks it on yours.", "{W} moves up to make room for you."), w["id"]), w))
    sh = active_shift(r)
    if sh is not None:
        trust(r, str(sh["employer_id"]), -6, "drinking on shift")
        t.act(f"You are on shift. {tok(sh['employer_id'])} will smell it on you.")
    if level >= 4:
        lost = min(max(0, account_balance(r.conn, r.me)), r.roll("lost purse") // 5)
        pass_time(r, 300, through=True)
        t.act("You wake on the floor with your cheek stuck to it. Five hours are gone.")
        hurt(r, r.player, 8, "drank too much")
        if lost:
            pay_or_charge(r.conn, r.log, from_account=r.me, to_account="external:passers-by", amount=lost, sim_time=r.eng._current_time(), description="Gone from your pocket",
                          entry_type="theft", actor_id=r.me, location_id=r.pid, visibility="private")
            t.act(f"So are {lost} scrip from your pocket.", "money")
        for w in r.awake[:4]:
            trust(r, str(w["id"]), -3, "saw you drunk on the floor")


def refuse_pay(r: Room, d: dict[str, Any], t: Telling) -> None:
    target = person(r.conn, d["target"])
    tab = r.conn.execute("SELECT COALESCE(SUM(remaining), 0) AS n FROM debts WHERE debtor_account_id = ? AND status = 'open'", (r.me,)).fetchone()["n"]
    if r.tags & {"food", "eatery"} and d.get("style") == "dash":
        t.act("You sit down, eat a bowl of noodles to the bottom, and get up. When the price is named, you say no.")
        answer(r, t, target, "robbed" if temper(target) != "warm" else "bothered")
        charge(r, t, 8, d["target"], "A bowl you would not pay for", f"It goes on the slate anyway. {tok(target['id'])} writes it down while you watch")
    else:
        t.act(f"You tell {tok(target['id'])} you are not paying.")
        answer(r, t, target, "bothered")
        t.act("The debt does not go away because you said so. It stays on the books, and now so does your refusal." if tab else "You do not owe anything here, so it lands as plain rudeness.")
        if not tab:
            d["weight"] = 8
    fallout(r, d, t)


def apologise(r: Room, d: dict[str, Any], t: Telling) -> None:
    target = person(r.conn, d["target"])
    g = grievance(r.conn, d["target"], r.me) or {}
    w, hours = int(g.get("weight") or 0), seconds_between(str(g["at"]), r.now) / 3600
    again = g.get("sorry") and seconds_between(str(g["sorry"]), r.now) < 4 * 3600
    t.act(f"You tell {tok(target['id'])} you are sorry.")
    odds = 62 - w + min(30, hours * 1.2) + {"warm": 25, "timid": 8, "wry": 8, "cool": 0, "fierce": -12}[temper(target)] - (45 if again else 0)
    if r.roll("sorry") < max(4, min(93, odds)):
        answer(r, t, target, "forgives")
        put(r, r.log, r.now, d["target"], f"grievance:{r.me}", {**g, "settled": r.now})
        trust(r, d["target"], max(2, min(12, w // 3)), "accepted an apology")
        job = str(target["job_place_id"] or "")
        if job and barred(r.conn, r.me, job, r.now):
            put(r, r.log, r.now, r.me, f"barred:{job}", None)
            t.act(f"You can go back to {person_place(r, job)}.", "hint")
    else:
        put(r, r.log, r.now, d["target"], f"grievance:{r.me}", {**g, "sorry": r.now})
        answer(r, t, target, "not yet")


def mend_fee(n: int) -> int:
    return 20 + (100 - n) // 2


def mend(r: Room, d: dict[str, Any], t: Telling) -> None:
    n = health(r.conn, r.me)
    fee = mend_fee(n)
    if account_balance(r.conn, r.me) < fee:
        raise RefusalError(f"They want {fee} scrip for it, and you have less than that. Rest mends most things, only slower.")
    who = r.staff[0]
    pay_or_charge(r.conn, r.log, from_account=r.me, to_account="civic:clinic", amount=fee, sim_time=r.now, description="Clinic: cuts and bruises", entry_type="purchase",
                  actor_id=r.me, location_id=r.pid, visibility="private")
    put(r, r.log, r.now, r.me, "health", min(100, n + 45))
    t.act(f"{tok(who['id'])} cleans it, closes it and tells you to keep it dry. It costs {fee} scrip.")
    left = health_words(min(100, n + 45))
    t.act(f"You are still {left}, but you are mending." if left else "You feel like yourself again.")


def rough(r: Room, d: dict[str, Any], t: Telling) -> None:
    """A night without a bed. The body notices, and so does whoever steps over you."""
    t.act("You fold your jacket under your head and lie down where people will have to step over you.")
    pass_time(r, 300, through=True)
    hurt(r, r.player, min(6, max(0, health(r.conn, r.me) - 30)), "slept on the floor")
    if r.roll("moved on") < 45 and not home(r):
        t.act("Twice somebody nudges you with a boot and tells you to move along. You move along, and lie down again round the corner.")
    elif r.awake or r.folk:
        t.act(f"{tok(r.pick(tuple(str(x['id']) for x in r.folk), 'stepped'))} steps over you once in the dark, carefully, and says nothing.")
    t.act("The deck plate hums all night. You get up after five hours, stiff in the neck, and no richer.")


def squat(r: Room, d: dict[str, Any], t: Telling) -> None:
    """A night in a pod that is somebody else's."""
    t.act("You find a pod with its curtain open and nobody in it, climb in, and pull the curtain to. The blanket smells of somebody else's soap.")
    if r.roll("came back") < 55:
        pass_time(r, 40 + r.roll("when") * 2, through=True)
        t.act("The curtain is dragged back. Its owner is standing there with a lamp, a bag, and no patience at all. \u201cOut,\u201d they say, loud enough for the whole row.")
        fallout(r, d, t, force_out=False)
        if not home(r):
            return
        t.act("You climb out in front of everybody.")
    else:
        pass_time(r, 360, through=True)
        t.act("Nobody comes. You are out again before the row wakes, and you leave the blanket folded.")


def gesture(r: Room, d: dict[str, Any], t: Telling) -> None:
    target = person(r.conn, d["target"])
    t.act(tell_act(d) + ".")
    if all(str(x["id"]) != d["target"] for x in r.awake):
        t.act("It is wasted on a sleeping person.")
    elif trust_of(r.conn, d["target"], r.me) < -10:
        t.act(voice("{W} sees it, and does not return it.", target))
    else:
        t.act(voice(r.pick(("{W} nods back.", "{W} gives you a small one in return.", "{W} lifts a hand without stopping work."), "gesture"), target))
        trust(r, d["target"], 1, "a friendly face", cap=1)


def find_thing(eng: Engine, text: str) -> dict[str, Any] | None:
    """What a player's words point at in this room, if anything."""
    player = eng._player_row()
    if player["location_id"] is None or player["ship_id"] is not None:
        return None
    return object_here(room(eng, player, eng._current_time()), text)


def odd(r: Room, d: dict[str, Any], t: Telling) -> None:
    """Anything physical that has no kind of its own. The room decides what to make of it."""
    t.act(tell_act(d) + ".")
    target = person(r.conn, d["target"]) if d.get("target") else None
    awake = {str(x["id"]) for x in r.awake}
    if target is not None and str(target["id"]) in awake:
        fun = trust_of(r.conn, d["target"], r.me) >= 20 or temper(target) in ("wry", "warm") and r.roll("mood") < 50
        if fun:
            t.act(voice(r.pick(WATCHING[("amused", temper(target))], "odd"), target))
            trust(r, d["target"], 1, "made them laugh", cap=1)
            d["weight"] = 0
            return
        answer(r, t, target, "bothered")
        fallout(r, d, t)
        return
    if not r.awake and not r.crowd:
        t.act("Nobody sees it. It changes nothing, except that you have now done it.")
        d["weight"] = 0
        return
    for w in r.awake[:2]:
        fun = temper(w) in ("wry", "warm") or r.roll(f"mood {w['id']}") < 35
        t.act(voice(r.pick(WATCHING[("amused" if fun else "against", temper(w))], w["id"]), w))
        trust(r, str(w["id"]), 1 if fun else -1, "saw you acting oddly", cap=1)
    if not r.awake:
        t.act("A few strangers look, and then make a point of not looking.")
    d["weight"] = 0


# ---------- what follows ----------


def fallout(r: Room, d: dict[str, Any], t: Telling, *, victim_awake: bool = True, killed: bool = False, quiet: bool = False, elsewhere: bool = False,
            force_out: bool = False, seen_by_law: bool = False) -> None:
    """Opinions, a grievance, talk, the law, the door."""
    w, now = int(d["weight"]), r.eng._current_time()
    if w <= 0:
        return
    tid = d.get("target")
    did = did_words(r, d)
    others = [] if elsewhere else onlookers(r, d)
    target = person(r.conn, tid) if tid else None
    if target is not None and victim_awake and not killed:
        trust(r, tid, -max(2, round(w * (0.9 if temper(target) != "wry" else 0.7))), did_note(d))
        old = grievance(r.conn, tid, r.me)
        if w >= 8:
            weight = min(100, w + (int(old["weight"]) // 2 if old else 0))
            cool = 72 if weight >= 45 else 24 if weight >= 24 else 5 if weight >= 14 else 2
            put(r, r.log, now, tid, f"grievance:{r.me}", {"weight": weight, "at": now, "until": add_duration(now, hours=cool), "did": did, "tried": 0})
    said = 0
    for x in others:
        f = feels(r.conn, x, w, tid or "", own_place=x in r.staff)
        trust(r, str(x["id"]), f, did_note(d))
        if said < 2 and w >= 8:
            t.act(voice(r.pick(WATCHING[("for" if f > 0 else "against", temper(x))], x["id"]), x))
            said += 1
    if not others and r.crowd >= 5 and w >= 14 and not elsewhere:
        t.act("People have stopped to look. None of them knows your name yet.")

    if w >= 12:
        spread(r, d, did, [x for x in others] + ([target] if target is not None and victim_awake and not killed else []), now)

    seen = len(others) + (1 if victim_awake and target is not None else 0) + r.crowd // 4
    told = seen_by_law or killed or (not quiet and r.roll("reported") < report_chance(r, w, seen))
    prior = int(attr(r.conn, r.me, "offences", 0))
    enforcers = [x for x in r.staff if str(x["id"]) != tid or victim_awake]
    out = force_out or (w >= 12 and r.closed_in and bool(enforcers) and not elsewhere)
    held = told and (w >= 45 or (w >= 24 and prior >= 2))
    if told and w >= 8:
        amount = 1500 if killed else fine_for(r, w)
        put(r, r.log, now, r.me, "offences", prior + 1)
        charge(r, t, amount, "civic:port-authority", f"Port Office fine: {plain_past(did)}",
               r.pick(("Somebody calls the Port Office. A bored officer with a slate writes you up", "A Port Office runner is there inside five minutes and fines you"), "fine"))
    elif w >= 20 and not told:
        t.act("Nobody calls the Port Office. That does not mean nobody will remember." if seen else "Nobody saw. You are the only one who knows.")
    if told and not d.get("no_flag") and (w >= 20 or prior >= 3 or d.get("flag")):
        days = 365 if killed else min(21, 1 + w // 12 + prior)
        until = add_duration(now, days=days)
        cur = flag(r.conn, r.me, now)
        if not cur or str(cur["until"]) < until:
            put(r, r.log, now, r.me, "conduct_flag", {"until": until, "why": did, "at": now})
            t.act(f"There is now a conduct flag on your dock pass, until {when(until, now)}. Nobody hires past a flag.", "need")
    if killed or held:
        hours = 240 if killed else min(24, 4 + w // 10 + 2 * prior)
        lose_shift(r, t, "port-office")
        move_player(r, "port-office")
        pass_time(r, hours * 60, through=True)
        dest = "docks-concourse"
        move_player(r, dest)
        t.act(f"You spend the next {hours if hours < 48 else hours // 24} {'hours' if hours < 48 else 'days'} in a locked room at the Port Office with a bench and a drain. Then they let you out onto the docks.")
        t.marks["moved"] = {"from": r.pid, "place": dest}
    if out:
        where = r.pid
        if not home(r):
            hours = 168 if w >= 45 else 72 if w >= 25 else 24 if w >= 14 else 5
            now2 = r.eng._current_time()
            by = owner(r)
            before = barred(r.conn, r.me, where, now)
            until = max(add_duration(now, hours=hours), str(before["until"]) if before else "")
            put(r, r.log, now2, r.me, f"barred:{where}", {"until": until, "by": by, "why": did})
            if not (killed or held):
                dest = way_out(r)
                lose_shift(r, t, dest)
                move_player(r, dest)
                t.marks["moved"] = {"from": where, "place": dest}
                t.act(f"You are put out of {r.place['name']}, and the door is held open just long enough for you to understand.")
            t.act(f"You are not welcome back before {when(until, r.eng._current_time())}.", "need")
        elif not (killed or held):
            t.act("You cannot be thrown out of the place you sleep in, but they would like to.")
    mine = health(r.conn, r.me)
    if mine < 25 and not killed:
        carried(r, t)


def did_note(d: dict[str, Any]) -> str:
    return f"{past(d['verb'])} them" if d.get("target") and d["kind"] in ("hit", "shove", "slap", "choke") else "caused trouble"


def plain_past(did: str) -> str:
    return re.sub(r"\[\[person:[^\]]+\]\]", "somebody", did)


def way_out(r: Room) -> str:
    rows = r.conn.execute("SELECT r.to_place_id AS id, p.tags_json FROM routes r JOIN places p ON p.id = r.to_place_id WHERE r.from_place_id = ? ORDER BY r.travel_minutes, r.to_place_id",
                          (r.pid,)).fetchall()
    for x in rows:
        if set(json.loads(x["tags_json"] or "[]")) & {"public-square", "concourse"}:
            return str(x["id"])
    return str(rows[0]["id"]) if rows else "docks-concourse"


def turned_out(eng: Engine) -> dict[str, Any]:
    """The place shuts and the player is asked to go. Staff say so if there are any; otherwise the lights do."""
    now = eng._current_time()
    r = room(eng, eng._player_row(), now)
    if is_place_open(r.place, now)[0] or home(r) or active_shift(r) is not None:
        raise RefusalError("Nobody is asking you to leave")
    dest = None
    for x in r.conn.execute("SELECT p.* FROM routes r JOIN places p ON p.id = r.to_place_id WHERE r.from_place_id = ? ORDER BY r.travel_minutes, r.to_place_id", (r.pid,)):
        if is_place_open(x, now)[0] and barred(r.conn, r.me, str(x["id"]), now) is None and "berth" not in json.loads(x["tags_json"] or "[]"):
            public = set(json.loads(x["tags_json"] or "[]")) & {"public-square", "concourse"}
            if dest is None or public:
                dest = x
            if public:
                break
    if dest is None:
        dest = r.conn.execute("SELECT * FROM places WHERE id = ?", (way_out(r),)).fetchone()
    name = str(r.place["name"])
    if r.staff:
        text = voice(r.pick(CLOSING[temper(r.staff[0])], "closing", now[:10]), r.staff[0], place=name)
    else:
        text = f"The lights at {name} go down to one strip over the door, and a recorded voice asks you to leave."
    move_player(r, str(dest["id"]))
    return {"text": text + f" You go out to {dest['name']}.", "to": str(dest["id"]), "to_name": str(dest["name"]), "time": now}


CLOSING: dict[str, tuple[str, ...]] = {
    "fierce": ("\u201cWe\u2019re shut,\u201d {w} says, and holds the door until you are through it.", "\u201cOut. I open again tomorrow,\u201d {w} says, already killing the lights."),
    "timid": ("{W} stacks things near you, louder each time, until you see what {they} {are} asking. \u201cSorry. We\u2019re closing.\u201d",),
    "wry": ("\u201cIf you\u2019re staying, there\u2019s a mop,\u201d {w} says, holding the door.",),
    "cool": ("\u201cClosing,\u201d {w} says, and waits by the door with the key out.",),
    "warm": ("\u201cThat\u2019s us for the day, love,\u201d {w} says, and waits while you get your things.",),
}


def lose_shift(r: Room, t: Telling, dest: str) -> None:
    from methuselah.transitions import person_leaves_workplace

    if active_shift(r) is None:
        return
    left: list[dict[str, Any]] = []
    person_leaves_workplace(r.conn, r.log, person_id=r.me, new_place_id=dest, sim_time=r.eng._current_time(), details_out=left)
    pay = int((left[0] if left else {}).get("partial_pay") or 0)
    t.act(f"That is the end of your shift. You are paid {pay} scrip for the hours you did." if pay else "That is the end of your shift. You are paid nothing for it.", "money")


def move_player(r: Room, dest: str) -> None:
    cur = person(r.conn, r.me)
    if cur["location_id"] == dest:
        return
    r.log.append(sim_time=r.eng._current_time(), event_type="person_moved", actor_id=r.me, location_id=dest, visibility="public",
                 payload={"person_id": r.me, "from_place_id": cur["location_id"], "to_place_id": dest, "minutes": 0, "route": [dest], "activity": "arrived"})


def carried(r: Room, t: Telling) -> None:
    lose_shift(r, t, "clinic-spinning-ward")
    move_player(r, "clinic-spinning-ward")
    pass_time(r, 240, through=True)
    put(r, r.log, r.eng._current_time(), r.me, "health", 45)
    t.act("The rest you only know because you are told. Somebody carried you to the clinic. Four hours are gone.")
    charge(r, t, 55, "civic:clinic", "Clinic: stitches and a bed", "The clinic bills you")
    t.marks["moved"] = {"from": r.pid, "place": "clinic-spinning-ward"}


# ---------- letting people down ----------


WALKED_OUT: dict[str, tuple[str, ...]] = {
    "fierce": ("\u201cGo, then,\u201d {w} says, and does not look up. \u201cDon\u2019t ask me for hours tomorrow.\u201d",),
    "timid": ("\u201cBut there\u2019s nobody else,\u201d {w} says, mostly to the crates.",),
    "wry": ("\u201cThat\u2019s the shortest shift I\u2019ve signed off all month,\u201d {w} says. \u201cWell done. It was a strong field.\u201d",),
    "warm": ("\u201cIf something\u2019s wrong you could have told me,\u201d {w} says. {They} {are} disappointed, which is worse.",),
    "cool": ("{W} writes down the time you left, and your name beside it, and underlines one of them.",),
}


def let_down(conn: sqlite3.Connection, log: EventLog, *, npc_id: str, player_id: str, now: str, kind: str, did: str, place: str, delta: int = 0) -> None:
    """Somebody was relying on the player. They mind, they say so later, and they mention it to others."""
    row = person(conn, npc_id)
    if row is None or row["status"] != "alive" or npc_id == player_id:
        return
    if delta:
        change_trust(conn, log, npc_id=npc_id, target_id=player_id, delta=delta, sim_time=now, note=did.replace("you had", "they had"), source="let_down", visibility="private")
    old = grievance(conn, npc_id, player_id)
    weight = min(40, 9 + (int(old["weight"]) // 2 if old else 0))
    if not old or int(old["weight"]) <= weight:
        put(None, log, now, npc_id, f"grievance:{player_id}", {"weight": weight, "at": now, "until": now, "did": did, "tried": 0, "kind": kind})
    n = int(attr(conn, player_id, "deeds_done", 0))
    put(None, log, now, player_id, "deeds_done", n + 1)
    key = f"{n:05d}"
    put(None, log, now, player_id, f"tale:{key}", {"did": did, "weight": 12, "target": None, "about": npc_id, "place": place, "at": now})
    put(None, log, now, npc_id, f"heard:{key}", {"who": player_id, "at": now, "saw": True, "felt": -6, "said": None, "mine": True})
    schedule_due_event(log, sim_time=now, due_id=f"deed:word:{player_id}:{key}:1", due_time=add_duration(now, hours=3), priority=PRIORITY_OUTCOME,
                       kind="word_travels", payload={"player_id": player_id, "tale": key, "hop": 1})


LET_DOWN: dict[str, tuple[str, ...]] = {
    "fierce": ("You {did}. I had to cover for that. Remember it, because I do.",),
    "timid": ("When you {did}, I was the one they shouted at. I just wanted you to know.",),
    "wry": ("Ah. The one who {did}. I\u2019ve been telling it as a joke, but I wasn\u2019t laughing at the time.",),
    "warm": ("You {did}. I\u2019d have understood, if you\u2019d said.",),
    "cool": ("You {did}. I plan around people who turn up. Tell me which kind you are.",),
}


# ---------- talk that travels ----------


def spread(r: Room, d: dict[str, Any], did: str, knew: list[Any], now: str) -> None:
    if not knew:
        return
    key = f"{r.serial:05d}"
    put(r, r.log, now, r.me, f"tale:{key}", {"did": did, "weight": d["weight"], "target": d.get("target"), "place": r.pid, "at": now})
    for x in knew:
        f = 0 if str(x["id"]) == d.get("target") else feels(r.conn, x, int(d["weight"]), d.get("target") or "")
        put(r, r.log, now, str(x["id"]), f"heard:{key}", {"who": r.me, "at": now, "saw": True, "felt": f, "said": None})
    schedule_due_event(r.log, sim_time=now, due_id=f"deed:word:{r.me}:{key}:1", due_time=add_duration(now, hours=3), priority=PRIORITY_OUTCOME,
                       kind="word_travels", payload={"player_id": r.me, "tale": key, "hop": 1})


HOPS = {1: 8, 2: 18, 3: 30}  # hours until the next telling


def word_travels(eng: Engine, due_time: str, p: dict[str, Any]) -> None:
    """Everyone who knows tells the people they know. Each hears it their own way."""
    conn, log = eng.conn, eng.log
    player_id, key, hop = str(p["player_id"]), str(p["tale"]), int(p["hop"])
    tale = attr(conn, player_id, f"tale:{key}", None)
    if not isinstance(tale, dict):
        return
    seed = str(get_meta(conn, "seed", "0"))
    knows = {str(x["subject_id"]) for x in conn.execute("SELECT subject_id FROM attributes WHERE key = ?", (f"heard:{key}",)).fetchall()}
    alive = {str(x["id"]): x for x in conn.execute("SELECT * FROM people WHERE status = 'alive' AND is_player = 0 ORDER BY id").fetchall()}
    where = {pid: effective_person_location(conn, row, due_time) for pid, row in alive.items()}
    odds = min(88, 30 + int(tale["weight"]))
    fresh = 0
    for pid, row in alive.items():
        if pid in knows or fresh >= 7:
            continue
        via = None
        for k in sorted(knows):
            if k not in alive or temper(alive[k]) == "timid" and _det_int(seed, "keeps it", key, k, mod=100) < 45:
                continue
            linked = max(trust_of(conn, k, pid), trust_of(conn, pid, k)) >= 15
            together = where[k][0] == where[pid][0] and not asleep(where[k][1]) and not asleep(where[pid][1])
            if (linked or together) and _det_int(seed, "word", key, hop, k, pid, mod=100) < (odds if linked else odds // 2):
                via = k
                break
        if via is None:
            continue
        fresh += 1
        f = round(feels(conn, row, int(tale["weight"]), str(tale.get("target") or "")) * 0.5)
        log.append(sim_time=due_time, event_type="attribute_set", actor_id="system", visibility="system",
                   payload={"subject_id": pid, "key": f"heard:{key}", "value": {"who": player_id, "at": due_time, "via": via, "felt": f, "said": None}})
        if f:
            change_trust(conn, log, npc_id=pid, target_id=player_id, delta=f, sim_time=due_time, note="heard talk about you", source="talk", visibility="system")
    if hop in HOPS and hop < 4 and int(tale["weight"]) >= 8 * hop:
        schedule_due_event(log, sim_time=due_time, due_id=f"deed:word:{player_id}:{key}:{hop + 1}", due_time=add_duration(due_time, hours=HOPS[hop]),
                           priority=PRIORITY_OUTCOME, kind="word_travels", payload={"player_id": player_id, "tale": key, "hop": hop + 1})


def due(eng: Engine, kind: str, due_time: str, p: dict[str, Any], notices: list[dict[str, Any]] | None = None) -> bool:
    """Handle a queued consequence. False when it is not one of ours."""
    conn, log = eng.conn, eng.log
    if kind == "word_travels":
        word_travels(eng, due_time, p)
        return True
    if kind == "deed_mend":
        pid = str(p["person_id"])
        row = person(conn, pid)
        if row is None or row["status"] != "alive":
            return True
        n = health(conn, pid)
        if n < 100:
            put(None, log, due_time, pid, "health", min(100, n + 6))
            if n + 6 < 100:
                schedule_due_event(log, sim_time=due_time, due_id=f"deed:mend:{pid}", due_time=add_duration(due_time, hours=12), priority=PRIORITY_OUTCOME, kind="deed_mend", payload=p)
        return True
    if kind == "deed_fixed":
        notice(log, due_time, str(p["place_id"]), f"broken:{p['label']}", f"The {p['label']} you broke has been put right. You can see the join.")
        if p.get("slug"):
            st = attr(conn, f"object:{p['slug']}", "state", None)
            if isinstance(st, dict):
                put(None, log, due_time, f"object:{p['slug']}", "state", {**st, "broken": False})
        return True
    if kind == "deed_missed":
        found_out(eng, due_time, p)
        return True
    if kind == "fib_checked":
        told = fibs.fib_checked(eng, due_time, p)
        if notices is not None:
            notices.extend(told)
        return True
    if kind == "seal_noticed":
        fibs.seal_noticed(eng, due_time, p)
        return True
    return False


def found_out(eng: Engine, due_time: str, p: dict[str, Any]) -> None:
    """The owner misses what was taken, and thinks about who was there."""
    conn, log = eng.conn, eng.log
    pid, own = str(p["player_id"]), str(p["owner"])
    loot = attr(conn, pid, f"loot:{p['serial']}", None)
    row = person(conn, own)
    if not isinstance(loot, dict) or row is None or row["status"] != "alive":
        return
    slug = str(((loot["deed"].get("thing") or {}).get("slug")) or "")
    if slug:
        st = attr(conn, f"object:{slug}", "state", {})
        if st.get("holder_id") == own:
            return  # it came back before anyone looked
    if int(p["roll"]) >= int(p["odds"]):
        return
    change_trust(conn, log, npc_id=own, target_id=pid, delta=-12, sim_time=due_time, note="thinks you took something", source="deed", visibility="system")
    put(None, log, due_time, own, f"grievance:{pid}", {"weight": 20, "at": due_time, "until": add_duration(due_time, hours=12), "did": loot["did"], "tried": 0})
    key = f"{int(p['serial']):05d}"
    put(None, log, due_time, pid, f"tale:{key}", {"did": loot["did"], "weight": 18, "target": own, "place": loot["place"], "at": due_time})
    put(None, log, due_time, own, f"heard:{key}", {"who": pid, "at": due_time, "saw": False, "felt": -12, "said": None})
    schedule_due_event(log, sim_time=due_time, due_id=f"deed:word:{pid}:{key}:1", due_time=add_duration(due_time, hours=4), priority=PRIORITY_OUTCOME,
                       kind="word_travels", payload={"player_id": pid, "tale": key, "hop": 1})


def standing(eng: Engine) -> dict[str, Any]:
    """What the player knows about their own condition: health, drink, flag, doors closed to them."""
    conn, pid, now = eng.conn, eng._player_id(), eng._current_time()
    out: dict[str, Any] = {"health": health(conn, pid), "body": health_words(health(conn, pid))}
    if drunk_level(conn, pid, now):
        out["drunk"] = {1: "warm with drink", 2: "drunk"}.get(drunk_level(conn, pid, now), "very drunk")
    f = flag(conn, pid, now)
    if f:
        out["flag"] = {"until": f["until"], "why": f["why"]}
    out["barred"] = []
    for row in conn.execute("SELECT key, value_json FROM attributes WHERE subject_id = ? AND key LIKE 'barred:%' ORDER BY key", (pid,)).fetchall():
        b = json.loads(row["value_json"])
        if isinstance(b, dict) and str(b.get("until")) > now:
            out["barred"].append({"place": str(row["key"])[7:], "until": b["until"]})
    if health(conn, pid) < 95:
        row = eng._player_row()
        if row["location_id"] and row["ship_id"] is None and row["status"] == "alive":
            r = room(eng, row, now)
            if "clinic" in r.tags and r.staff:
                out["treat"] = mend_fee(health(conn, pid))
    out["carrying"] = [str(st.get("label")) for _s, st in carrying(conn, pid)]
    return out
