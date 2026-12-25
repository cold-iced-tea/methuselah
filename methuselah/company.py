"""What it is like to stand and talk to somebody: how long they have for you, how they say they are done, what they ask you.

Works only from things that are not secret: a person's temper, their hours, how busy the room is, how
they feel about the player, and how much has been said lately. A question they cannot answer and one
they will not answer look the same here, because this module is not told which it was.
"""

from __future__ import annotations

import json
import re
import sqlite3
from typing import TYPE_CHECKING, Any

from methuselah.clock import add_duration, parse_sim_time, seconds_between
from methuselah.deeds import asleep, attr, put, temper, trust_of, voice
from methuselah.gateways import change_trust
from methuselah.lives import _det_int
from methuselah.refs import person_ref_token as tok
from methuselah.world import effective_person_location, get_meta, next_schedule_transition, people_at_place

if TYPE_CHECKING:
    from methuselah.events import EventLog

MINUTES_BACK = 12  # one more exchange of patience comes back every this many minutes

# What people ask a newcomer. (id, the question, what it was about, what they say days later)
QUESTIONS: tuple[tuple[str, str, str, str], ...] = (
    ("arrival", "What made you come to Ceres, of all places?", "what brought you here", "Is it working out the way you meant?"),
    ("home", "Where did you grow up?", "where you grew up", "I keep thinking it must sound different there. Everything here hums."),
    ("waiting", "Is there anybody waiting to hear from you?", "who is waiting to hear from you", "It stayed with me, that."),
    ("miss", "What do you miss?", "what you miss", "You had me missing it too, and I never had it."),
    ("good", "What are you good at? I mean really good at.", "what you are good at", "Have you found anybody here who needs that?"),
    ("sleep", "How are you sleeping, with so little weight on you?", "how you sleep", "Is it any better?"),
    ("stay", "Do you mean to stay, or are you passing through?", "whether you would stay", "Is that still the plan?"),
    ("food", "If you could eat anything at all tonight, what would it be?", "what you would eat", "I had noodles and thought of it. It did not help."),
    ("thin", "Does it frighten you, how thin the walls are?", "the walls", "I think about that more than I let on."),
    ("luck", "If somebody handed you ten thousand scrip, what would you do first?", "the ten thousand scrip", "I have been trying to think what I would do. Yours was better."),
    ("friend", "Have you found anybody here you like yet?", "who you like here", "And now?"),
    ("tune", "Do you sing, or play anything?", "music", "I find I listen out for it now."),
    ("longest", "What is the longest you ever stayed in one place?", "staying put", "This place does not let go easily. You will see."),
    ("wrong", "What did you get wrong, the last place you were?", "getting things wrong", "I got something wrong myself this week, and thought of you."),
)
BY_ID = {q[0]: q for q in QUESTIONS}

DONT_KNOW: dict[str, tuple[str, ...]] = {
    "fierce": ("Not my business, so I never asked.", "You want somebody who cares about that. I don\u2019t.", "I weld what is in front of me. That isn\u2019t."),
    "timid": ("I wouldn\u2019t like to say. I might be wrong.", "I\u2019m not the one to ask about that. Sorry.", "I keep out of that sort of thing."),
    "wry": ("If I knew that, I\u2019d be charging you for it.", "I could make something up. Would that help?", "You have me confused with somebody informed."),
    "warm": ("I wish I could tell you. I really don\u2019t know.", "That one\u2019s beyond me, I\u2019m afraid.", "You\u2019ve found the edge of what I know."),
    "cool": ("I couldn\u2019t tell you.", "I don\u2019t have anything useful on that.", "I\u2019d be guessing, and I don\u2019t guess."),
}
DONT_KNOW["fierce"] = DONT_KNOW["fierce"][:2] + ("No idea. Next question.",)
SAID_IT: dict[str, tuple[str, ...]] = {
    "fierce": ("I told you that already. It hasn\u2019t changed.",), "timid": ("I think I said. Didn\u2019t I say?",),
    "wry": ("That\u2019s the same question in a different hat.",), "warm": ("We did that one, didn\u2019t we? Same answer, I\u2019m afraid.",),
    "cool": ("You have had my answer on that.",),
}
HEARS: dict[str, tuple[str, ...]] = {
    "fierce": ("\u201cRight,\u201d {w} says.", "{W} grunts. It seems to be agreement."),
    "timid": ("{W} nods quickly, twice.", "\u201cOh,\u201d {w} says. \u201cYes. I suppose so.\u201d"),
    "wry": ("\u201cIs that so,\u201d {w} says.", "{W} considers that. \u201cI\u2019ve heard worse before breakfast.\u201d"),
    "warm": ("\u201cI know what you mean,\u201d {w} says.", "{W} gives that some real thought, which not everybody would."),
    "cool": ("\u201cI see,\u201d {w} says, and seems to.", "{W} turns that over once and leaves it lying there between you."),
}

# What kind of thing was just said. Nobody answers bad news with a nod.
MOODS: tuple[tuple[str, str], ...] = (
    ("death", r"\b(?:is|are|was|has|have|just) (?:dead|dying|died|killed)\b|\bdied\b|\bpassed away\b|\bfuneral\b"),
    ("trouble", r"\b(?:accident|explosion|leak|fire|bleeding|collapsed|emergency|arrested|hurt|injured|missing|stolen from me|robbed me|attacked me)\b"),
    ("confess", r"\bi(?:'ve| have| just)? (?:stole|took|nicked|lied|broke|cheated|kept|hit|hurt|killed|robbed|opened|lost|ruined|hid)\b|\bit was me\b|\bi did it\b"),
    ("demand", r"^(?:give|pay|hand|get|bring|fetch|show|let|owe)\b|\byou owe me\b|\bi (?:want|demand|need|expect) (?:my|the|another|more|\d+|six|ten|twenty|money|scrip|it now)\b|\bright now\b|\bor i\b"),
    ("low", r"\bi(?:'m| am| feel| have been|'ve been)? (?:so |very |really |a bit |all )*(?:sad|lonely|alone|tired|scared|afraid|frightened|lost|homesick|hungry|broke|worried|miserable|ashamed|depressed|exhausted|cold|sick|ill)\b|"
            r"\bi miss\b|\bi can't sleep\b|\bi hate (?:it|this|myself|my)\b|\bnobody (?:likes|knows|cares)\b"),
    ("glad", r"\bi(?:'ve| have| just)? (?:got|passed|won|found|made|earned|finished)\b|\bgood news\b|\bi(?:'m| am) (?:so |very |really )*(?:happy|glad|excited|proud|pleased)\b"),
    ("praise", r"\byou(?:'re| are) (?:so |very |really |a |an |the )*(?:kind|good|great|lovely|nice|funny|beautiful|clever|smart|best|brave|patient|handsome|wonderful|sweet|generous)\b|\bi like you\b|\bi love\b.*\byou"),
    ("sorry", r"\bsorry\b|\bforgive me\b|\bmy fault\b"),
    ("plan", r"\bi(?:'ll| will|'m going to| am going to| want to| plan to| hope to| mean to| might)\b"),
)
TAKES: dict[tuple[str, str], tuple[str, ...]] = {
    ("death", "fierce"): ("{W} stops. The hardness goes out of {their} face for a second, and you see what it is there for. \u201cWhen?\u201d",),
    ("death", "timid"): ("{W} puts a hand over {their} mouth.",),
    ("death", "wry"): ("For once {w} has no line ready. \u201cI\u2019m sorry,\u201d {they} {say}. \u201cThat\u2019s all there is to say, isn\u2019t it.\u201d",),
    ("death", "warm"): ("\u201cOh, no.\u201d {W} comes round to your side. \u201cSit down. You don\u2019t have to talk.\u201d",),
    ("death", "cool"): ("{W} puts down what {they} {are} holding. \u201cWho else knows?\u201d",),
    ("trouble", "fierce"): ("\u201cWhere?\u201d {w} says. \u201cNo, don\u2019t explain. Where?\u201d",),
    ("trouble", "timid"): ("\u201cIs it safe here?\u201d {w} asks. \u201cAre we safe here?\u201d",),
    ("trouble", "wry"): ("{W} stops smiling. \u201cTell me that again, slower, and leave nothing out.\u201d",),
    ("trouble", "warm"): ("\u201cAre you hurt?\u201d {w} says first, and only then asks about the rest.",),
    ("trouble", "cool"): ("\u201cHave you told the Port Office?\u201d {w} says. \u201cThen that comes first.\u201d",),
    ("confess", "fierce"): ("\u201cAnd you\u2019re telling me,\u201d {w} says. \u201cWhy? What do you think I do with that?\u201d",),
    ("confess", "timid"): ("{W} looks over {their} shoulder. \u201cI wish you hadn\u2019t told me that.\u201d",),
    ("confess", "wry"): ("\u201cAs your lawyer, I\u2019d ask you to stop talking,\u201d {w} says. \u201cI\u2019m not your lawyer. So go on.\u201d",),
    ("confess", "warm"): ("{W} is quiet for a while. \u201cYou could still put it right,\u201d {they} {say}. \u201cIt gets harder every day you don\u2019t.\u201d",),
    ("confess", "cool"): ("\u201cI heard that,\u201d {w} says. \u201cThink about whether you wanted me to.\u201d",),
    ("demand", "fierce"): ("\u201cNo,\u201d {w} says. {They} {do} not add anything to it.",),
    ("demand", "timid"): ("\u201cI can\u2019t,\u201d {w} says. \u201cIt isn\u2019t mine to give. Please don\u2019t ask like that.\u201d",),
    ("demand", "wry"): ("\u201cAnd I\u2019d like a window with a sea in it,\u201d {w} says.",),
    ("demand", "warm"): ("\u201cAsk me properly,\u201d {w} says, \u201cand tell me what it\u2019s for.\u201d",),
    ("demand", "cool"): ("\u201cWe never agreed that,\u201d {w} says. \u201cShow me where it\u2019s written, and I\u2019ll pay it.\u201d",),
    ("low", "fierce"): ("{W} pushes a crate toward you with one foot. \u201cSit. You don\u2019t have to say anything clever.\u201d",),
    ("low", "timid"): ("\u201cMe too,\u201d {w} says, so quietly you nearly miss it. \u201cSome nights.\u201d",),
    ("low", "wry"): ("\u201cGive it a month,\u201d {w} says. \u201cIt doesn\u2019t get better, but you get funnier about it.\u201d {They} {stay} where {they} {are}, though, and {do} not hurry you.",),
    ("low", "warm"): ("\u201cI know,\u201d {w} says. \u201cThe first week I cried in the lift. Every day, the same lift. Have you eaten?\u201d",),
    ("low", "cool"): ("{W} thinks about it as if it were a thing that could be mended. \u201cPick one hour a day and spend it with somebody,\u201d {they} {say}. \u201cThe same hour. It helps.\u201d",),
    ("glad", "fierce"): ("\u201cGood,\u201d {w} says, and nearly smiles. \u201cDon\u2019t waste it.\u201d",),
    ("glad", "timid"): ("{W} beams at you, and then looks embarrassed about it.",),
    ("glad", "wry"): ("\u201cSomebody had to have a good day,\u201d {w} says. \u201cI\u2019m glad it was you.\u201d",),
    ("glad", "warm"): ("\u201cThat\u2019s wonderful!\u201d {W} means it, and wants to know everything.",),
    ("glad", "cool"): ("\u201cWell done,\u201d {w} says. {They} {do} not say it often, and you can tell.",),
    ("praise", "fierce"): ("\u201cWhat do you want?\u201d {w} says. The tips of {their} ears have gone pink.",),
    ("praise", "timid"): ("{W} shakes {their} head hard, and smiles at the floor.",),
    ("praise", "wry"): ("\u201cI have been saying so for years,\u201d {w} says. \u201cNobody writes it down.\u201d",),
    ("praise", "warm"): ("\u201cOh, stop,\u201d {w} says, and hopes you will not.",),
    ("praise", "cool"): ("\u201cHm,\u201d {w} says. A moment later: \u201cThank you.\u201d",),
    ("sorry", "fierce"): ("\u201cFor what?\u201d {w} says. \u201cYou haven\u2019t done anything to me. Yet.\u201d",),
    ("sorry", "timid"): ("\u201cNo, no, it\u2019s all right,\u201d {w} says, before {they} {know} what it is.",),
    ("sorry", "wry"): ("\u201cI\u2019ll put it with the others,\u201d {w} says.",), ("sorry", "warm"): ("\u201cThere\u2019s nothing to be sorry for,\u201d {w} says.",),
    ("sorry", "cool"): ("\u201cNo harm done,\u201d {w} says.",),
    ("plan", "fierce"): ("\u201cThen do it,\u201d {w} says. \u201cPeople who are going to do things usually have less to say.\u201d",),
    ("plan", "timid"): ("\u201cBe careful, won\u2019t you?\u201d {w} says.",),
    ("plan", "wry"): ("\u201cTell me how that goes,\u201d {w} says. \u201cI collect those.\u201d",),
    ("plan", "warm"): ("\u201cI hope it works out,\u201d {w} says. \u201cCome and tell me when it does.\u201d",),
    ("plan", "cool"): ("{W} considers it. \u201cThat could work,\u201d {they} {say}. \u201cDo it early in the week. Everybody is kinder early in the week.\u201d",),
}


def mood_of(text: str) -> str:
    low = text.lower().replace("\u2019", "'").strip()
    return next((name for name, pat in MOODS if re.search(pat, low)), "")
EASY: dict[str, tuple[str, ...]] = {
    "fierce": ("{W} complains about the lift doors for a minute and a half, and is almost cheerful by the end.", "{W} lets you stand there. From {them}, that is an invitation."),
    "timid": ("{W} says more than {they} meant to, about nothing, and looks pleased about it.", "It is slow going, and then for a minute it is not."),
    "wry": ("{W} tells you a story about an inspector and a crate of live eels. You are fairly sure half of it is true.", "\u201cCould be worse,\u201d {w} says. \u201cIt has been. I was there.\u201d"),
    "warm": ("{W} asks if you have eaten, and listens to the answer.", "You talk about nothing much, and it is a good few minutes."),
    "cool": ("{W} goes on working while you talk, and does not seem to mind the company.", "\u201cQuiet day,\u201d {w} says. It is not a complaint."),
}
REPLY: dict[str, tuple[str, ...]] = {
    "fierce": ("\u201cHm,\u201d {w} says. \u201cStraight answer. Good.\u201d", "{W} nods. \u201cI won\u2019t spread it about.\u201d"),
    "timid": ("\u201cOh,\u201d {w} says. \u201cThank you for telling me.\u201d", "{W} looks at you for a second, properly, and then away."),
    "wry": ("\u201cNow that,\u201d {w} says, \u201cis better than what I had guessed.\u201d", "\u201cI\u2019ll be thinking about that all shift,\u201d {w} says. \u201cThanks for nothing.\u201d"),
    "warm": ("\u201cI\u2019m glad I asked,\u201d {w} says.", "{W} smiles. \u201cThat sounds like you. What I know of you.\u201d"),
    "cool": ("{W} nods slowly. \u201cThat makes sense.\u201d", "\u201cI\u2019ll remember that,\u201d {w} says, and you believe it."),
}
REPLY_SHORT = ("{W} waits in case there is more. There is not. \u201cAll right,\u201d {they} {say}.", "\u201cThat\u2019s most of an answer,\u201d {w} says.",
               "\u201cNot a talker,\u201d {w} says. \u201cNeither am I, some days.\u201d")
REPLY_ECHO = ("\u201c{bit},\u201d {w} repeats, trying it out. \u201cHuh.\u201d", "\u201c{bit},\u201d {w} says after you. {They} seem{s} to be putting it somewhere safe.")


def later(iso: str) -> str:
    return parse_sim_time(iso).strftime("%H:%M")


def book(conn: sqlite3.Connection, npc_id: str, player_id: str) -> dict[str, Any]:
    """What has passed between these two lately."""
    b = attr(conn, npc_id, f"company:{player_id}", None)
    return dict(b) if isinstance(b, dict) else {"spent": 0.0, "at": "", "kinds": [], "lines": [], "asked": [], "open": "", "since": 0, "done": 0}


def spent_now(b: dict[str, Any], now: str) -> float:
    if not b["at"]:
        return 0.0
    return max(0.0, float(b["spent"]) - seconds_between(str(b["at"]), now) / 60 / MINUTES_BACK)


class Moment:
    def __init__(self, conn: sqlite3.Connection, npc: Any, player_id: str, place: Any, now: str) -> None:
        from methuselah.crowds import crowd_for_place

        self.conn, self.npc, self.me, self.place, self.now = conn, npc, player_id, place, now
        self.id = str(npc["id"])
        self.temper = temper(npc)
        self.trust = trust_of(conn, self.id, player_id)
        self.pid = str(place["id"]) if place is not None else ""
        self.at_work = bool(self.pid and str(npc["job_place_id"] or "") == self.pid)
        self.level = str((crowd_for_place(conn, place, now, viewer_id=player_id) or {}).get("level") or "") if place is not None else ""
        self.hour = parse_sim_time(now).hour
        self.seed = get_meta(conn, "seed", "0")
        self.b = book(conn, self.id, player_id)
        self.many = voice("{are}", npc) == "are"

    def pick(self, options: Any, *key: Any) -> str:
        """A line not used in the last few, when there is one."""
        pool = [x for x in options if x[:40] not in self.b["lines"]] or list(options)
        line = pool[_det_int(self.seed, "company", self.id, self.now, *key, mod=len(pool))]
        self.b["lines"] = (self.b["lines"] + [line[:40]])[-6:]
        return line

    def patience(self) -> float:
        """How many exchanges they are good for at a stretch."""
        n = 6 + {"warm": 3, "wry": 2, "cool": 1, "timid": 0, "fierce": 0}[self.temper] + max(-3, min(6, self.trust // 8))
        if self.at_work:
            n -= {"busy": 3, "steady": 1}.get(self.level, 0)
        else:
            n += 3
        if self.hour >= 22 or self.hour < 5:
            n -= 2
        if self.paid_lately():
            n += 3
        return max(3, n)

    def paid_lately(self) -> bool:
        rows = self.conn.execute(
            "SELECT payload_json FROM events WHERE event_type = 'ledger_posted' AND actor_id = ? AND sim_time > ? ORDER BY seq DESC LIMIT 12",
            (self.me, add_duration(self.now, hours=-1))).fetchall()
        return any(str(x.get("account_id")) == self.id and int(x.get("delta") or 0) > 0 for r in rows for x in json.loads(r["payload_json"]).get("lines") or [])

    def next_place(self) -> tuple[str, str] | None:
        """Where they will be next, awake, in the next half day. They know their own week."""
        t = self.now
        for _ in range(6):
            step = next_schedule_transition(self.conn, self.id, t)
            if step is None or seconds_between(self.now, step[0]) > 14 * 3600:
                return None
            t = step[0]
            if step[1] != self.pid and not asleep(step[2]) and "transit" not in step[2].lower() and "rest" not in step[2].lower():
                row = self.conn.execute("SELECT name FROM places WHERE id = ?", (step[1],)).fetchone()
                return (str(row["name"]), later(step[0])) if row else None
        return None

    def other_here(self) -> Any:
        """Somebody else in the room with time on their hands."""
        best = None
        for row, _loc, act in people_at_place(self.conn, self.pid, self.now, exclude_id=self.me):
            if str(row["id"]) == self.id or asleep(act):
                continue
            left = {"warm": 3, "wry": 2, "cool": 1}.get(temper(row), 0) + trust_of(self.conn, str(row["id"]), self.me) / 10
            left -= spent_now(book(self.conn, str(row["id"]), self.me), self.now)
            if best is None or left > best[0]:
                best = (left, row)
        return best[1] if best else None

    # ---- lines

    def done(self) -> dict[str, Any]:
        """Why they are stopping, and when, where or with whom it could go on."""
        nxt = self.next_place()
        ends = None
        if self.at_work:
            step = next_schedule_transition(self.conn, self.id, self.now)
            if step and step[1] != self.pid and seconds_between(self.now, step[0]) < 3 * 3600:
                ends = later(step[0])
        reasons: list[str] = []
        if self.at_work and self.level in ("busy", "steady"):
            reasons += ["There are people waiting, and only one of me.", "I can work or I can talk, and only one of them pays."]
        elif self.at_work:
            reasons += ["I should get on. It doesn\u2019t do itself.", "I\u2019ve let this pile up while we\u2019ve been standing here."]
        else:
            reasons += ["I came here to be quiet for an hour, if it\u2019s all the same to you.", "I\u2019ve about run out of words for today."]
        if self.hour >= 21 or self.hour < 5:
            reasons = ["It\u2019s late, and I\u2019m no use to anybody at this hour."] + reasons
        if self.trust < -5:
            reasons = ["You ask a lot, for somebody I\u2019m not sure of."] + reasons
        reasons.append({"fierce": "That\u2019s enough questions for one day.", "timid": "I\u2019m sorry. I get tired of talking quite quickly.", "wry": "That\u2019s all the wisdom you get for free.",
                        "warm": "I could stand here all day, and I mustn\u2019t.", "cool": "That\u2019s as much as I have time for."}[self.temper])
        ways: list[str] = []
        if ends:
            ways.append(f"I\u2019m finished here at {ends}. Find me then.")
        if nxt and self.trust > -10:
            ways.append(f"I\u2019m usually at {nxt[0]} from {nxt[1]}. Come and find me there.")
        other = self.other_here()
        if other is not None:
            ways.append(f"Try {tok(other['id'])}. That looks like somebody with time to spare.")
        if self.trust > -10 and not self.paid_lately():
            ways.append("Buy me a hot broth some time, and I\u2019ll talk your ear off.")
        ways.append("Give me half an hour, and ask me again.")
        self.b["done"] = int(self.b.get("done") or 0) + 1
        if self.b["done"] > 2:
            back = max(5, round((spent_now(self.b, self.now) - self.patience() + 2) * MINUTES_BACK / 5) * 5)
            return {"kind": "done", "does": voice(self.pick(("{W} holds up one finger without turning round. Later.", "{W} is busy looking busy.",
                                                             "{W} smiles with {their} mouth shut, and goes back to it."), "shut"), self.npc),
                    "way": f"There will be more time for you in about {back} minutes."}
        return {"kind": "done", "says": f"{self.pick(reasons, 'why')} {self.pick(ways, 'way')}"}

    def question(self) -> dict[str, Any] | None:
        """Something they would like to know about the player."""
        asked = set(self.b["asked"])
        others = {q for r in self.conn.execute("SELECT value_json FROM attributes WHERE key = ?", (f"company:{self.me}",)).fetchall() for q in json.loads(r["value_json"]).get("asked") or []}
        pool = [q for q in QUESTIONS if q[0] not in asked and q[0] not in others] or [q for q in QUESTIONS if q[0] not in asked]
        if not pool or self.trust < -15:
            return None
        q = pool[0] if not others and self.b["asked"] == [] and self.temper in ("warm", "cool") else pool[_det_int(self.seed, "asks", self.id, len(asked), mod=len(pool))]
        self.b["asked"] = self.b["asked"] + [q[0]]
        self.b["open"], self.b["since"] = q[0], 0
        return {"id": q[0], "question": q[1]}

    def pointer(self, resp: dict[str, Any]) -> str:
        step = (resp.get("direction") or {}).get("next_step") or {}
        if step.get("where"):
            return f"The {step.get('who') or 'desk'} at {'' if str(step['where'])[:4] in ('the ', 'The ') or not re.match(r'^(?:Port|Hiring|Civic|Claims|Repair)', str(step['where'])) else 'the '}{step['where']} might."
        likes = [x for x in json.loads(self.npc["life_json"] or "{}").get("likes") or []]
        for x in likes:
            row = self.conn.execute("SELECT * FROM people WHERE id = ? AND status = 'alive'", (x,)).fetchone()
            met = self.conn.execute("SELECT 1 FROM events WHERE event_type = 'person_met' AND json_extract(payload_json, '$.person_id') = ? LIMIT 1", (x,)).fetchone()
            if row is not None and met:
                return f"You could ask {tok(x)}. {tok(x)} hears things I don\u2019t."
        return ""


def asks_something(text: str) -> bool:
    t = text.strip()
    return bool(t.endswith("?") or re.match(r"(?i)^(?:who|what|where|when|why|how|is|are|do|does|did|can|could|would|will|any|have|has|tell me|show me|give me|explain)\b", t))


COST = {"greeting": 0.0, "goodbye": 0.0, "answered": 1.0, "repeated": 2.0, "no_answer": 1.3, "offer_declined": 1.0, "told": 0.8, "social_moment": 0.5, "small_talk": 0.7, "quiet_moment": 0.2}


def after_talk(conn: sqlite3.Connection, log: EventLog, *, npc: Any, player_id: str, place: Any, resp: dict[str, Any], topic: str, now: str) -> dict[str, Any]:
    """What to add to one exchange. Returns `company`, `asks` and `recall` for the reply, and records what was spent."""
    m = Moment(conn, npc, player_id, place, now)
    b = m.b
    gap = seconds_between(str(b["at"]), now) if b["at"] else 10**9
    if gap > 3600:
        b["done"] = 0
    b["spent"] = spent_now(b, now)
    out: dict[str, Any] = {"company": None, "asks": None, "recall": None}  # the same keys whatever was asked: a gap would be a tell
    outcome = str(resp.get("outcome") or "")
    if gap > 6 * 3600 and outcome != "goodbye":
        line = recall(conn, log, m)
        if line:
            out["recall"] = line
    had_open = b.get("open")
    if had_open:
        b["open"] = ""  # they asked, and the player talked about something else
    before = float(b["spent"])
    b["spent"] = before + COST.get(outcome, 0.8)
    b["since"] = int(b.get("since") or 0) + 1
    limit = m.patience()
    over = b["spent"] > limit
    asking = asks_something(topic)
    busy_with = bool((resp.get("request") or {}).get("ask_player") or (resp.get("request") or {}).get("pitch") and (resp.get("request") or {}).get("status") in ("raised", "open"))
    kind = ""
    if outcome in ("no_answer", "repeated", "offer_declined", "told") and not busy_with and not resp.get("cold"):
        if over and (asking or not mood_of(topic)):
            out["company"] = m.done()
        else:
            last = b["kinds"][-1] if b["kinds"] else ""
            mood = "" if asking else mood_of(topic)
            if outcome in ("no_answer", "told") and not asking:
                out["company"] = {"kind": "hears", "does": voice(m.pick(TAKES[(mood, m.temper)] if mood else HEARS[m.temper], "hears"), npc, stay="stay" if m.many else "stays", know="know" if m.many else "knows")}
                if mood in ("", "plan", "glad") and b["since"] >= 2 and (q := m.question()):
                    out["asks"] = q
            elif last in ("plain", "said it") and (q := m.question()):
                out["company"] = {"kind": "turns", "does": voice(m.pick(("{W} shakes {their} head, and then looks at you with some interest.", "That one gets a shrug. {W} has something to ask you, though.",
                                                                       "\u201cNever mind that,\u201d {w} says."), "turn"), npc)}
                out["asks"] = q
            elif last in ("plain", "said it") or outcome == "no_answer" and m.trust >= 25 and last != "life":
                line = life_line(m, resp)
                out["company"] = {"kind": "life", **line} if line else m.done()
            else:
                pool = SAID_IT if outcome == "repeated" else DONT_KNOW
                way = m.pointer(resp)
                out["company"] = {"kind": "said it" if outcome == "repeated" else "plain", "says": (m.pick(pool[m.temper], "plain") + " " + way).strip(), "pointed": bool(way)}
        kind = out["company"]["kind"]
    elif outcome in ("social_moment", "small_talk") and not busy_with:
        mood = mood_of(topic)
        out["company"] = {"kind": "easy", "does": voice(m.pick(TAKES[(mood, m.temper)] if mood else EASY[m.temper], "easy"), npc, stay="stay" if m.many else "stays", know="know" if m.many else "knows")}
        kind = "easy"
    elif over and before <= limit and outcome == "answered" and not busy_with:
        out["company"] = m.done()
        kind = "done"
    if not out.get("asks") and not busy_with and not over and outcome in ("answered", "social_moment", "small_talk", "greeting") and not had_open and not resp.get("woken"):
        if b["since"] >= 3 and m.trust > -5 and _det_int(m.seed, "curious", m.id, now, mod=100) < 45:
            q = m.question()
            if q:
                out["asks"] = q
    if kind:
        b["kinds"] = (b["kinds"] + [kind])[-4:]
    b["at"] = now
    put(None, log, now, m.id, f"company:{player_id}", b)
    return out


def life_line(m: Moment, resp: dict[str, Any]) -> dict[str, Any] | None:
    """A piece of their own life instead of an answer, each once."""
    life = json.loads(m.npc["life_json"] or "{}")
    told = set(m.b.get("told") or [])
    for facet, lead in (("complaint", "{W} would rather tell you what gets on {their} nerves: "), ("pleasure", "{W} talks about what {they} {do} like, instead: "),
                        ("ambition", "{W} ends up telling you what {they} {are} working toward: "), ("proud_of", "{W} tells you about the best thing {they} ever did: ")):
        x = str(life.get(facet) or "").strip()
        if x and facet not in told and len(told) < 4:
            m.b["told"] = [*told, facet]
            return {"does": voice(lead, m.npc) + (x if re.match(r"^(?:I|[A-Z][a-z]+ [A-Z])\b", x) else x[:1].lower() + x[1:])}
    return None


def answered(conn: sqlite3.Connection, log: EventLog, *, npc: Any, player_id: str, place: Any, text: str, now: str) -> dict[str, Any]:
    """How they take the player's answer to a question of theirs. Being answered makes people like you a little."""
    m = Moment(conn, npc, player_id, place, now)
    qid = str(m.b.get("open") or "")
    words = text.strip(" .!").split()
    mood = mood_of(text)
    if mood in ("death", "low", "trouble", "confess") and (mood, m.temper) in TAKES:
        line = voice(m.pick(TAKES[(mood, m.temper)], "answered"), npc, stay="stay" if m.many else "stays", know="know" if m.many else "knows")
    elif len(words) <= 1:
        line = voice(m.pick(REPLY_SHORT, "short"), npc)
    elif len(words) <= 6 and _det_int(m.seed, "echo", m.id, now, mod=100) < 50 and not re.search(r"(?i)\b(?:i|my|me|you|your)\b", text):
        plural = voice("{are}", npc) == "are"
        line = voice(m.pick(REPLY_ECHO, "echo"), npc, bit=re.sub(r"[{}]", "", text.strip(" .!"))[:1].upper() + re.sub(r"[{}]", "", text.strip(" .!"))[1:], s="" if plural else "s")
    else:
        line = voice(m.pick(REPLY[m.temper], "reply"), npc)
    m.b["open"] = ""
    m.b["at"], m.b["spent"] = now, max(0.0, spent_now(m.b, now) - 1.5)
    put(None, log, now, m.id, f"company:{player_id}", m.b)
    change_trust(conn, log, npc_id=m.id, target_id=player_id, delta=2 if len(words) > 2 else 1, sim_time=now, note="told them something about yourself", source="answers",
                 max_daily_for_source=4, location_id=m.pid or None)
    return {"does": line, "question": BY_ID[qid][1] if qid in BY_ID else ""}


def recall(conn: sqlite3.Connection, log: EventLog, m: Moment) -> str | None:
    """Something the player told them at least most of a day ago, brought up once."""
    from methuselah.details_and_requests import person_remembered_answers

    used = set(attr(conn, m.id, f"recalled:{m.me}", []))
    for a in person_remembered_answers(conn, m.id, player_id=m.me):
        if a["id"] in used or seconds_between(a["created_at"], m.now) < 14 * 3600:
            continue
        put(None, log, m.now, m.id, f"recalled:{m.me}", sorted(used | {a["id"]}))
        bit = a["answer"].strip().rstrip(".!")
        bit = bit if len(bit) <= 90 else bit[:90].rsplit(" ", 1)[0] + "\u2026"
        q = next((x for x in QUESTIONS if x[1] == a["question"]), None)
        if q:
            return f"I was thinking about what you told me, about {q[2]}. \u201c{bit}.\u201d {q[3]}"
        return f"I asked you something the other day, and you said \u201c{bit}\u201d. I\u2019ve thought about it since."
    return None


def best_to_talk(conn: sqlite3.Connection, player_id: str, place_id: str, now: str) -> list[str]:
    """Who in this room would most welcome a word: awake, not worn out by you, not nursing a grievance. Best first."""
    from methuselah.deeds import grievance

    ranked: list[tuple[float, str]] = []
    place = conn.execute("SELECT * FROM places WHERE id = ?", (place_id,)).fetchone()
    for row, _loc, act in people_at_place(conn, place_id, now, exclude_id=player_id):
        if asleep(act):
            continue
        m = Moment(conn, row, player_id, place, now)
        ranked.append((m.patience() - spent_now(m.b, now) + m.trust / 10 - (30 if grievance(conn, m.id, player_id) else 0), m.id))
    return [pid for _sc, pid in sorted(ranked, key=lambda x: (-x[0], x[1]))]
