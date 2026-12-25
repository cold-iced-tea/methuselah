"""Write the lines the engine leaves to a narrator, with fixed wording and no model.

`talk` returns authored speech when a resident has something to say. For small talk, silence and
refusals it returns an outcome and a cue. This file turns those into a sentence or two. It only
reads the player-safe response, and a refusal reads the same whether or not there is anything to hide.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any

from methuselah.play.view import People
from methuselah.play.words import beat, lower_first, pronouns, stop, upper_first

Line = dict[str, Any]


def pick(options: tuple[str, ...] | list[str], *seed: Any) -> str:
    h = hashlib.sha256("|".join(str(s) for s in seed).encode()).digest()
    return options[h[0] % len(options)]


REFUSE = (
    "{Who} thinks about it and shakes {their} head. \u201cNot something I can help you with.\u201d",
    "\u201cCouldn\u2019t tell you,\u201d {who} says, and leaves it there.",
    "{Who} lets the question go past. \u201cYou\u2019d have to ask somebody else.\u201d",
    "\u201cNo idea what to give you for that one,\u201d {who} says.",
)
REFUSE_LIGHT = (
    "{Who} almost smiles. \u201cIf I knew that, I\u2019d charge for it.\u201d",
    "\u201cAsk me an easier one,\u201d {who} says.",
    "{Who} raises an eyebrow. \u201cYou\u2019ve got the wrong person for that.\u201d",
)
REPEAT = (
    "\u201cSame answer as before,\u201d {who} says.",
    "{Who} has nothing to add to what {they} told you.",
    "\u201cI\u2019ve given you all I have on that,\u201d {who} says.",
)
SMALL = (
    "You trade a few words about nothing much. {Who} seems easy enough with the company.",
    "{Who} nods along. It passes the time.",
    "\u201cCould be worse,\u201d {who} says, which on the docks counts as cheerful.",
)
QUIET = (
    "You stay a few minutes without talking. {Who} does not seem to mind.",
    "Neither of you says anything for a while. It is not uncomfortable.",
)
SOCIAL = (
    "{Who} takes it well.",
    "That gets half a smile out of {who}.",
    "{Who} looks at you a moment longer than before, and nods.",
)
BYE = (
    "{Who} lifts a hand. \u201cMind how you go.\u201d",
    "\u201cSee you around,\u201d {who} says.",
    "{Who} nods, already turning back to what {they} {were} doing.",
)
LEAVE = (
    "{Who} turns back to {their} own business. That is the end of it for now.",
    "{Who} has had enough questions. {They} {go} back to what {they} {were} doing.",
)
DROP = (
    "\u201cFair enough,\u201d {who} says, and drops it.",
    "{Who} shrugs. \u201cYour call.\u201d",
)
SUBJECT = {
    "complaint": "{Who} would rather grumble about something else: {x}",
    "pleasure": "{Who} would rather talk about what {they} {do} off shift: {x}",
    "ambition": "{Who} would rather tell you what {they} {are} working toward: {x}",
    "origin": "{Who} tells you a little about where {they} {come} from instead. {X}",
}


# Ways people ask for things residents already have an answer to. The player's own words stay on screen.
HEARD: tuple[tuple[str, str], ...] = (
    (r"\b(?:how(?:'s| is| are| have)\b.{0,12}\b(?:it|things|you|business|life|going|been|doing)|what'?s up|you (?:ok|okay|alright|all right))\b", "how are you?"),
    (r"\b(?:what do you do(?: here| for (?:a living|work))?\??$|tell me about yourself|about you\b|who are you|your name|what'?s your job|"
     r"how long have you (?:worked|been) here)", "who are you?"),
    (r"\b(?:annoys?|bothers?|hate|worst|peeves?|gripe|complain)\b", "what is your pet peeve?"),
    (r"\b(?:off shift|for fun|spare time|free time|relax|enjoy|hobb(?:y|ies)|after work|when you'?re not working)\b", "any hobbies?"),
    (r"\b(?:dream|ambition|want (?:from|out of) life|hope for|what do you want)\b", "what do you dream of doing someday?"),
    (r"\b(?:famil(?:y|ies)|parents|grow up|born)\b", "where are you from?"),
    (r"\b(?:menu|what (?:do you (?:sell|serve|have)|can i (?:buy|eat|get))|cheapest)\b", "what do things cost here?"),
    (r"\b(?:any(?:one|body) hiring|hiring|earn|make (?:some )?(?:money|scrip)|need work|find work|day work)\b", "is there any work going?"),
    (r"\b(?:can i help|need (?:a hand|any help|help)|do you need|anything i can do)\b", "do you need any help?"),
    (r"\b(?:rumou?rs?|what'?s new|any news|what have you heard)\b", "heard any gossip?"),
    (r"\b(?:who do you (?:like|trust|know)|your friends)\b", "who do you get along with around here?"),
)


def heard(text: str) -> str:
    """What to ask the engine for, given what the player typed."""
    low = " ".join(text.lower().replace("\u2019", "'").split())
    if len(low.split()) <= 12:
        for pat, ask in HEARD:
            if re.search(pat, low):
                return ask
    return text


def is_question(text: str) -> bool:
    return bool(text.strip().endswith("?") or re.match(
        r"(?i)^(?:who|what|where|when|why|how|is|are|do|does|did|can|could|would|will|any|have|has|tell me|show me|give me|explain)\b", text.strip()))


ABOUT_SELF = {
    "origin": "{Who} tells you: {x}", "complaint": "What gets to {who}: {x}", "pleasure": "What {who} likes: {x}",
    "ambition": "What {who} wants: {x}", "proud_of": "What {who} {are} proud of: {x}",
}
NO_HELP = (
    "\u201cNothing just now,\u201d {who} says. \u201cGood of you to ask.\u201d",
    "{Who} looks round for something that needs doing, and shakes {their} head. \u201cAnother day, maybe.\u201d",
)
HEAR_OUT = (
    "{Who} nods.",
    "{Who} takes that in without making much of it.",
    "\u201cFair enough,\u201d {who} says.",
)
THANKS = (
    "\u201cAny time,\u201d {who} says.",
    "{Who} waves it off.",
)


def fill(template: str, who: str, looks: str, **extra: str) -> str:
    they, them, their = pronouns(looks)
    plural = they == "they"
    vals = {
        "who": who, "Who": upper_first(who), "they": they, "They": upper_first(they), "them": them, "their": their,
        "were": "were" if plural else "was", "are": "are" if plural else "is", "do": "do" if plural else "does",
        "go": "go" if plural else "goes", "come": "come" if plural else "comes", **extra,
    }
    return template.format(**vals)


def speech(text: str) -> tuple[str, bool]:
    """(text, is_speech). Authored lines are usually bare speech, sometimes narration with quotes inside."""
    t = str(text or "").strip()
    if re.search(r"['\u2018\"\u201c].{4,}['\u2019\"\u201d]", t) and re.match(r"^(?:He|She|They|His|Her|Their|A|The|[A-Z][a-z]+ (?:[A-Z][a-z]+ )?(?:backs?|looks?|sets?|leans?|puts?|turns?|steps?|taps?|folds?|shakes?|wipes?|stops?|does))\b", t):
        return re.sub(r"(?<!\w)'([^']+(?:'\w[^']*)*)'(?!\w)", "\u201c\\1\u201d", t), False
    return t.strip('"\u201c\u201d'), True


def talk_lines(resp: dict[str, Any], people: People, *, was_met: bool, said: str = "") -> list[Line]:
    """Turn one projected `talk` response into log lines."""
    ref = str((resp.get("person") or {}).get("ref") or "")
    looks = people.looks(ref)
    name = people.first(ref)
    out: list[Line] = []

    def say(text: str) -> None:
        body, spoken = speech(people.text(text, spoken=True))
        m = re.match(r"^About ([^:]{2,60}): (.+)$", body)
        if spoken and m:
            body = f"{upper_first(m.group(1))}? {m.group(2)}"
        elif spoken and (facet := people.life_facet(ref, text)) and re.search(r"\b(?:he|him|his|she|her|hers|they|them|their)\b", body, re.IGNORECASE) \
                and not re.search(r"\b(?:I|me|my|I'm|I've)\b", body):
            # written about them, not by them
            spoken, body = False, fill(ABOUT_SELF[facet], name, looks, x=lower_first(body))
        if body:
            out.append({"t": "say", "ref": ref, "who": upper_first(name), "text": body} if spoken else {"t": "act", "text": stop(body)})

    def act(text: str) -> None:
        text = stop(upper_first(people.text(text, spoken=True)))
        if text:
            out.append({"t": "act", "text": text})

    if resp.get("woken"):
        say(str(resp["woken"].get("reaction") or ""))

    cold = resp.get("cold") or {}
    if cold:
        if cold.get("says"):
            say(str(cold["says"]))
        else:
            act(str(cold.get("does") or ""))
        out.append({"t": "hint", "text": str(cold.get("settle") or "")})
        return out
    if resp.get("remark"):
        out.append({"t": "say", "ref": ref, "who": upper_first(name), "text": people.text(str(resp["remark"]), spoken=True)})

    if resp.get("recall"):
        out.append({"t": "say", "ref": ref, "who": upper_first(name), "text": people.text(str(resp["recall"]), spoken=True)})
    co = resp.get("company") or {}
    asks = str((resp.get("asks") or {}).get("question") or "")

    def company_line() -> None:
        if co.get("says"):
            out.append({"t": "say", "ref": ref, "who": upper_first(name), "text": people.text(str(co["says"]), spoken=True)})
        elif co.get("does"):
            line, full = people.text(str(co["does"]), spoken=True), people.label(ref)
            out.append({"t": "act", "text": stop(upper_first(line.replace(full, name) if people.is_met(ref) else line))})
        if co.get("way"):
            out.append({"t": "hint", "text": str(co["way"])})

    direction = resp.get("direction") or {}
    outcome = str(resp.get("outcome") or "")
    seed = (ref, resp.get("time"), resp.get("topic"), outcome)
    if not was_met and direction.get("manner"):
        act(beat(str(direction["manner"]), name))

    told_before = len(out)
    for t in resp.get("topics") or []:
        if t.get("says"):
            say(str(t["says"]))
    spoke = len(out) > told_before
    if not spoke:
        for item in resp.get("shared") or []:
            if item.get("statement"):
                say(str(item["statement"]))
                spoke = True
    if resp.get("reply") and not spoke:
        say(str(resp["reply"]))
        spoke = True
    if resp.get("delivery_completed"):
        dc = resp["delivery_completed"]
        out.append({"t": "note", "text": f"Delivered. You are paid {dc.get('pay')} scrip."})
        spoke = True

    beat_info = resp.get("refusal_beat") or {}
    request = resp.get("request") or {}
    life = resp.get("life_turn") or {}
    if life:
        line = life.get("plain_line") or ""
        if line.startswith("Things have been quiet for them"):
            line = f"\u201cQuiet,\u201d {name} says. \u201cQuiet is fine.\u201d"
        if not line and life.get("what_changed"):
            line = f"{upper_first(name)} tells you about it: {lower_first(str(life['what_changed']))}"
        elif not line and life.get("visible_sign"):
            line = str(life["visible_sign"])
        if line:
            body, spoken = speech(line)
            if spoken and re.match(r"^(?:I|My|We|It's|Been)\b", body):
                say(line)
            else:
                act(line)
            spoke = True

    if not spoke:
        kind = str(beat_info.get("kind") or "")
        if outcome == "no_answer" and heard(said) == "do you need any help?" and co.get("kind") != "done" and not request.get("pitch"):
            act(fill(pick(NO_HELP, *seed), name, looks))
        elif co:
            company_line()
        elif said and outcome == "no_answer" and not is_question(said) and kind not in ("counter_question", "ask_player", "leave"):
            act(fill(pick(THANKS if re.search(r"(?i)\bthank|cheers\b", said) else HEAR_OUT, *seed), name, looks))
        elif outcome == "no_answer" and heard(said) == "do you need any help?" and kind != "leave":
            act(fill(pick(NO_HELP, *seed), name, looks))
        elif outcome in ("no_answer", "offer_declined", "repeated"):
            if kind in ("counter_question", "ask_player") and beat_info.get("question"):
                say(str(beat_info["question"]))
            elif kind == "offer_request" and request.get("pitch"):
                act(f"{upper_first(name)} lets that go and brings up something else.")
            elif kind == "offer_subject":
                cue = str(beat_info.get("cue") or "").split(": ", 1)
                x = cue[1] if len(cue) == 2 else ""
                tpl = SUBJECT.get(str(beat_info.get("subject")), "")
                act(fill(tpl, name, looks, x=lower_first(x), X=upper_first(x)) if x and tpl else fill(pick(REFUSE, *seed), name, looks))
            elif kind == "leave":
                act(fill(pick(LEAVE, *seed), name, looks))
            elif outcome == "offer_declined":
                act(fill(pick(DROP, *seed), name, looks))
            elif outcome == "repeated":
                act(fill(pick(REPEAT, *seed), name, looks))
            else:
                act(fill(pick(REFUSE_LIGHT if kind == "joke" else REFUSE, *seed), name, looks))
        elif outcome == "goodbye":
            act(fill(pick(BYE, *seed), name, looks))
        elif outcome == "quiet_moment":
            act(fill(pick(QUIET, *seed), name, looks))
        elif outcome == "social_moment":
            act(fill(pick(SOCIAL, *seed), name, looks))
        elif outcome == "invite_response":
            inv = resp.get("invite_result") or {}
            act(str(inv.get("summary") or inv.get("says") or fill(pick(SOCIAL, *seed), name, looks)))
        elif outcome == "told":
            act(f"{upper_first(name)} listens to all of it.")
        else:
            act(fill(pick(SMALL, *seed), name, looks))

    elif co.get("kind") == "done":
        company_line()

    step = direction.get("next_step") or {}
    if step.get("where") and not co.get("pointed") and co.get("kind") not in ("done", "life", "turns") and outcome in ("no_answer", "repeated") and (not said or is_question(said)):
        walk = f", {int(step['walk_minutes'])} minutes from here" if step.get("walk_minutes") else ""
        out.append({"t": "hint", "text": f"The {step.get('who') or 'desk'} at the {step['where']} might know{walk}.",
                    "place": step.get("place_id")})

    if request.get("status") in ("raised", "open") and request.get("pitch"):
        if not any(str(request["pitch"])[:30] in str(x.get("text")) for x in out):
            say(str(request["pitch"]))
        if request.get("ask_player") and str(request["ask_player"])[:24] not in " ".join(str(x.get("text")) for x in out):
            say(str(request["ask_player"]))

    if asks:
        out.append({"t": "say", "ref": ref, "who": upper_first(name), "text": asks})
    for item in resp.get("shared") or []:
        out.append({"t": "learned", "text": stop(upper_first(people.text(item.get("statement"), spoken=True)))})
    if resp.get("introduced") and isinstance(resp["introduced"], dict):
        intro = resp["introduced"].get("line") or resp["introduced"].get("text") or resp["introduced"].get("summary")
        if intro:
            act(str(intro))
    if not was_met and people.is_met(ref):
        out.append({"t": "met", "ref": ref, "text": f"You have met {people.label(ref)}."})
    for d in resp.get("departed") or []:
        who = people.first(d.get("ref"))
        out.append({"t": "act", "text": upper_first(f"{who} has somewhere to be, and goes." if d.get("was_speaker") else f"{who} leaves.")})
    return out


def spoken_reply(lines: list[Line]) -> str:
    """What the other person did, for the engine's own memory of the exchange."""
    return " ".join(f"\u201c{x['text']}\u201d" if x["t"] == "say" else str(x["text"]) for x in lines if x["t"] in ("say", "act"))[:600]


# ---------- things you can ask ----------

ASK_ALWAYS = (
    ("Work going", "is there any work going?", "ask"),
    ("Who they are", "who are you?", "ask"),
    ("How they have been", "how have you been?", "ask"),
    ("Where they come from", "where are you from?", "ask"),
    ("What they do off shift", "what do you do off shift?", "ask"),
    ("What bothers them", "what annoys you most about this place?", "ask"),
    ("What they want", "what do you dream of doing someday?", "ask"),
    ("What they are proud of", "what are you proudest of?", "ask"),
    ("The people here", "who do you get along with around here?", "ask"),
    ("Gossip", "heard any gossip?", "ask"),
    ("Whether they need a hand", "do you need any help?", "ask"),
    ("Prices", "what do things cost here?", "ask"),
    ("Ships in port", "what ships are in port?", "ask"),
    ("Earth", "what do you know about Earth?", "ask"),
    ("Copies", "what do you think about copies?", "ask"),
)

LABEL_ASKS = {
    "declaring an heir, wills, or death filings": ("Heirs and wills", "how do I register an heir?"),
    "Ceres copy law and registry rules": ("Copy law", "what does Ceres law say about copies?"),
    "station shifts and open work": ("Work going", "is there any work going?"),
    "how ship berths and crew shares work": ("Ship berths", "how do ship berths work?"),
    "vacuum safety certificates": ("Safety certificate", "how do I get a vacuum safety certificate?"),
    "local prices, fees, and rates": ("Prices", "what do things cost here?"),
    "bunk rates and Deck 3 lodging": ("Bunks", "how much is a bunk?"),
    "bot shifts and rentals": ("Bots", "how do bot rentals work?"),
    "station places, routes, and opening hours": ("Finding my way", "what places should I know?"),
    "ships in port and schedules": ("Ships in port", "what ships are in port?"),
    "the people they work alongside": ("The people here", "who do you work alongside?"),
    "Earth, Mars, and off-world news": ("News from off station", "any news from Earth or Mars?"),
}


def leads_from(text: str, people: People, places: list[str], ships: list[str], speaker_ref: str) -> list[tuple[str, str, str]]:
    """Names just said aloud that the player could follow up on."""
    out: list[tuple[str, str, str]] = []
    for ship in ships:
        if re.search(rf"\b{re.escape(ship)}\b", text):
            out.append((ship, f"tell me about the {ship}", "ask"))
    for place in places:
        short = place.split(",")[0]
        if re.search(rf"\b{re.escape(short)}\b", text, re.IGNORECASE):
            out.append((short, f"tell me about {short}", "ask"))
    for pid, r in people.rows.items():
        if str(r["opaque_ref"]) == speaker_ref or pid == people.viewer:
            continue
        name = str(r["name"] or "")
        if name and re.search(rf"\b{re.escape(name)}\b", text):
            out.append((name, f"who is {name}?", "ask"))
    for word, label, ask in (
        ("hauler", "That hauler", "tell me about the hauler"),
        ("certificate", "Safety certificate", "how do I get a vacuum safety certificate?"),
        ("certs?\\b", "Safety certificate", "how do I get a vacuum safety certificate?"),
        ("berth", "Ship berths", "how do ship berths work?"),
        ("inspect", "The inspection", "what about the inspection?"),
    ):
        if re.search(rf"\b{word}\w*\b", text, re.IGNORECASE):
            out.append((label, ask, "ask"))
    seen: set[str] = set()
    return [x for x in out if not (x[0] in seen or seen.add(x[0]))]  # type: ignore[func-returns-value]
