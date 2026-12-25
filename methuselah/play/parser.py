"""Plain English to commands, by rules. No AI.

`parse` returns one of
    {"cmd": {...}}                 a command for Game
    {"open": "map"}                a page to show
    {"fail": "...", "choices": []} what was not understood, with the nearest things that would work

It only looks at the state the client already has, so a failure cannot hint at anything hidden.
"""

from __future__ import annotations

import difflib
import re
from typing import TYPE_CHECKING, Any

from methuselah.play import view, voice
from methuselah.play.words import count, hours_inline, lower_first, minutes

if TYPE_CHECKING:
    from methuselah.play.game import Game

YES = {"yes", "y", "ok", "okay", "sure", "do it", "yes please", "agreed", "deal", "confirm", "go ahead", "fine", "yep", "yeah", "i do", "i agree"}
NO = {"no", "n", "nope", "cancel", "never mind", "nevermind", "no thanks", "not now", "don't", "stop"}
PAGES = {
    "map": "map", "people": "people", "who do i know": "people", "contacts": "people", "work": "work", "jobs": "work", "skills": "work",
    "courses": "work", "money": "money", "ledger": "money", "board": "boards", "boards": "boards", "notices": "boards",
    "read the board": "boards", "noticeboard": "boards", "promises": "promises", "contracts": "promises", "journal": "journal",
    "history": "journal", "notes": "journal", "what do i know": "journal", "help": "help", "feedback": "feedback",
}
STOPWORDS = set("a an the to at in on of for from my me i some and with that this it is are up over please now then go into".split())
QUESTION = re.compile(
    r"^(?:who|what|whats|what's|where|wheres|where's|when|why|how|how's|hows|is|are|am|do|does|did|can|could|would|will|any|heard|have|has|should|got)\b")
LEADIN = re.compile(
    r"^(?:(?:ok|okay|well|so|then|now|and|please|just)\b[ ,]*)*"
    r"(?:(?:i(?:'d| would)? (?:want|like|need|wish) to|i(?:'ll| will| shall)|i(?:'m| am) going to|let(?:'s| us| me)|can i|could i|may i|try to|i)\s+)?")
THREAT = re.compile(
    r"\bi(?:'ll| will|'m going to| am going to|'m gonna| could| can)\b.{0,24}\b(?:kill|hurt|break|smash|hit|punch|beat|stab|cut|burn|ruin|destroy|end)\b.{0,12}\b(?:you|your|ya|this place|everyone)\b"
    r"|\bor (?:else|i'll)\b|\byou(?:'ll| will) (?:be sorry|regret)\b|\bwatch your back\b")
TOLD = re.compile(  # "I stole a bun this morning": a story about it, not the doing of it
    r"^(?:(?:ok|okay|well|so|and|yes|no)\b[ ,]*)*i(?:'ve| have| had| just| only| once| never| already| nearly| almost)*\s+(?!need\b|feed\b|bleed\b|shed\b)"
    r"(?:\w{2,}ed|stole|broke|ate|drank|took|gave|told|slept|went|saw|lost|found|made|said|fought|ran|left|came|got|was|were|had|did|bought|sold|paid|met|knew|thought|felt|heard|kept|"
    r"brought|caught|taught|sang|swam|threw|wrote|woke|hid|bit|shot|stood|sat|fell|spent|won|wore|drove|grew|flew|began|chose|forgot|forgave|swore|held|led|sent|built|dreamt|dreamed)\b")
NUM = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
       "twelve": 12, "half": 0.5}
TOPICS = {
    "work": "is there any work going?", "jobs": "is there any work going?", "a job": "is there any work going?", "job": "is there any work going?",
    "themselves": "who are you?", "herself": "who are you?", "himself": "who are you?", "her": "who are you?", "him": "who are you?",
    "them": "who are you?", "gossip": "heard any gossip?", "news": "heard any gossip?", "prices": "what do things cost here?",
    "food": "what do things cost here?", "ships": "what ships are in port?", "bunks": "how much is a bunk?", "earth": "what do you know about Earth?",
    "copies": "what do you think about copies?", "home": "where are you from?", "heirs": "how do I register an heir?",
}
PLACE_WORDS = {
    "docks": "docks-concourse", "dock": "docks-concourse", "concourse": "docks-concourse", "counter": "wanjiru-counter",
    "noodle counter": "wanjiru-counter", "noodles": "wanjiru-counter", "hall": "hiring-hall", "yard": "repair-yard", "clinic": "clinic-spinning-ward",
    "ward": "clinic-spinning-ward", "registry": "civic-registry", "plaza": "middle-rings-plaza", "exchange": "claims-exchange",
    "claims": "claims-exchange", "berth": "berth-14", "tram": "tram-gate-occator", "port office": "port-office",
}


# Verbs that are something done with a body, for acts the engine has no kind for.
BODILY = set("""climb jump juggle lick throw toss hurl chuck roll crawl stand sit kneel lie lean stare glare wink clap stomp stamp shake rattle swing
 wave smile nod bow salute grin bang tap ring press pull drag carry stack wash clean sweep wipe mop tidy strip undress wear shout yell scream howl growl bark
 cry weep laugh cackle meditate pray stretch exercise dance spin somersault cartwheel moonwalk hop skip rub scratch sniff smell taste eat swallow chew
 burp fart draw write count sneeze cough point gesture curtsy mimic pose skate slide swim balance dangle hang fly levitate teleport cast summon conjure
 shoot hack vanish disappear rape seduce""".split())
STATIVE = set("""am are was were have had has need want think know like love hate hope feel wish mean guess suppose believe understand remember forget agree
 doubt live work come came went go lost heard saw see hear owe trust miss prefer care do did don't can't can could would will should must never always used
 grew met left made got get say said tell told thank promise ask wonder expect plan look looked only just really still already once won't didn't haven't""".split())
ROLE = r"(?:clerk|vendor|owner|boss|guard|man|woman|guy|girl|boy|person|someone|somebody|anyone|cook|server|bartender|stranger|nearest \w+|bystander|worker|customer)"


# Words that begin what is told, rather than naming who it is told to.
TELLS = set("""i i'm i've i'd i'll you you're your my me we we're our it it's its this that these those there there's he she they him her them his their someone somebody
 nobody everyone everybody people what where who when why how about to a an no yes not some any all if whether truth lies something""".split())


def KIND_NEEDS_NAME(kind: str) -> bool:
    from methuselah import deeds

    return deeds.KINDS[kind].target == "person"


def upper(text: str) -> str:
    return text[:1].upper() + text[1:]


def words_of(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9']+", text.lower().replace("\u2019", "'")) if w not in STOPWORDS]


def _score(asked: list[str], have: str) -> float:
    """How much of what was typed is found in `have`, allowing plurals and small typing slips."""
    pool = {re.sub(r"'s$", "", w) for w in words_of(have)}
    hits = 0.0
    for w in asked:
        w = re.sub(r"'s$", "", w)
        if w in pool or w.rstrip("s") in pool or w + "s" in pool:
            hits += 1
        elif len(w) > 3 and any(p.startswith(w) or w.startswith(p) for p in pool if len(p) > 3):
            hits += 0.8
        elif len(w) > 3 and difflib.get_close_matches(w, pool, 1, 0.84):
            hits += 0.7
    return hits / max(1, len(asked))


def minutes_in(text: str) -> int | None:
    """'2 hours', 'half an hour', 'an hour and a half', '90m'."""
    t = text.lower().strip()
    if re.search(r"\bhalf an? hour\b", t) and not re.search(r"\d", t):
        return 30
    total = 0.0
    for num, unit in re.findall(r"(\d+(?:\.\d+)?(?=\s*[a-z])|\b(?:" + "|".join(NUM) + r")(?=\s))\s*(d(?:ays?)?|h(?:ours?|rs?)?|m(?:in(?:ute)?s?)?)\b", t):
        n = float(num) if num[0].isdigit() else float(NUM[num])
        total += n * {"d": 1440, "h": 60, "m": 1}[unit[0]]
    if total and re.search(r"\band a half\b", t):
        total += 30
    return int(total) or None


def clock_in(text: str) -> str | None:
    """A time of day as HH:MM, with 'tomorrow' kept in front."""
    t = text.lower()
    m = re.search(r"\b(\d{1,2})(?::(\d\d))?\s*(am|pm|o'clock)?\b", t)
    if m:  # a figure outranks a word: "6 tomorrow morning" is six
        h, mi = int(m.group(1)), int(m.group(2) or 0)
        late = m.group(3) == "pm" or re.search(r"\b(?:in the evening|this evening|tonight|in the afternoon|tomorrow (?:evening|night|afternoon))\b", t)
        if late and h < 12:
            h += 12
        if m.group(3) == "am" and h == 12:
            h = 0
        return ("tomorrow " if "tomorrow" in t else "") + f"{h:02d}:{mi:02d}" if h <= 23 and mi <= 59 else None
    for word, at in (("midnight", "00:00"), ("noon", "12:00"), ("midday", "12:00"), ("lunch", "12:00"), ("this evening", "18:00"),
                     ("evening", "18:00"), ("tonight", "20:00"), ("afternoon", "14:00"), ("morning", "07:00")):
        if re.search(rf"\b{word}\b", t):
            return ("tomorrow " if "tomorrow" in t else "") + at
    return "tomorrow 07:00" if "tomorrow" in t else None


class Parser:
    def __init__(self, text: str, game: Game) -> None:
        self.raw = text.strip()
        self.g = game
        self.s = game.state
        self.low = re.sub(r"\s+", " ", self.raw.lower().replace("\u2019", "'")).strip()
        self.bare = self.low.rstrip(" .!?")
        self.t = LEADIN.sub("", self.bare, count=1).strip() or self.bare

    # ---------- finding things ----------

    def person(self, text: str) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
        """(the one meant, everyone it could be)."""
        who = text.strip().lower()
        folk = self.s["people"]
        if folk and re.fullmatch(r"(?:to )?(?:someone|somebody|anyone|anybody|whoever|people|a person|a local|a stranger|the nearest person|one of them|the first person)(?: (?:here|around|nearby|else|is here))*", who):
            best = self.welcoming("else" in who)
            return best, [best] if best else folk
        if who in ("her", "she", "him", "he", "them", "they", "it", "someone", "somebody", "anyone"):
            now = next((p for p in folk if p["ref"] == self.g.partner), None)
            if now:
                return now, [now]
            want = {"her": "she", "she": "she", "him": "he", "he": "he"}.get(who)
            from methuselah.play.words import pronouns

            fits = [p for p in folk if want is None or pronouns(p["about"])[0] == want]
            return (fits[0] if len(fits) == 1 else None), fits
        ask = words_of(who)
        if not ask:
            return None, []
        ranked = []
        for p in folk:
            sc = max(_score(ask, " ".join([p["label"], p.get("job") or "", p.get("aka") or ""])), 0.95 * _score(ask, p["about"]))
            if sc >= 0.5:
                ranked.append((sc, p))
        ranked.sort(key=lambda x: -x[0])
        if not ranked:
            return None, []
        best = ranked[0][0]
        top = [p for sc, p in ranked if sc >= best - 0.05]
        return (top[0] if len(top) == 1 else None), top

    def welcoming(self, other: bool = False) -> dict[str, Any] | None:
        """Who here would most welcome a word. The one you are talking to, unless you ask for somebody else."""
        from methuselah import company

        folk = [p for p in self.s["people"] if not (other and p["ref"] == self.g.partner)]
        now = next((p for p in folk if p["ref"] == self.g.partner), None)
        if now or not folk:
            return now
        ranked = company.best_to_talk(self.g.eng.conn, self.g.eng._player_id(), self.s["place"]["id"], self.g.engine_now())
        by_id = {str(self.g.eng.conn.execute("SELECT id FROM people WHERE opaque_ref = ?", (p["ref"],)).fetchone()["id"]): p for p in folk}
        return next((by_id[x] for x in ranked if x in by_id), folk[0])

    def split_person(self, text: str) -> tuple[dict[str, Any] | None, str]:
        """Find a person at the start of `text` and return the rest."""
        toks = text.split()
        for n in range(min(6, len(toks)), 0, -1):
            head = " ".join(toks[:n]).strip(",:")
            if n > 1 and toks[n - 1] in ("her", "his", "their", "him", "them", "she", "he", "they", "it", "my", "i", "the", "a", "an", "am"):
                continue
            if n > 1 and toks[n - 1] in ("about", "if", "whether", "that", "what", "where", "how", "for", "to", "who", "when", "why", "is"):
                continue
            if head in ("the", "a", "an", "about", "for", "to") or not words_of(head):
                continue
            p, many = self.person(head)
            if p is None and len(many) > 1 and n == 1:
                continue
            if p and _score(words_of(head), " ".join([p["label"], p.get("job") or "", p.get("aka") or "", p["about"], "her him them she he they it"])) >= 0.75:
                return p, " ".join(toks[n:]).strip(" ,:")
        return None, text

    def places(self) -> list[dict[str, Any]]:
        if not hasattr(self, "_places"):
            here = self.s["place"]["id"]
            self._places = [view.place_line(self.g.eng, p, here, self.g.engine_now()) for p in sorted(view.known_place_ids(self.g.eng))]
        return self._places

    def place(self, text: str) -> tuple[str | None, list[dict[str, Any]]]:
        t = re.sub(r"^(?:the|my|to|over to|back to)\s+", "", text.strip().lower())
        bunk = self.s["me"]["bunk"]["place_id"]
        if re.fullmatch(r"(?:home|bunk|pod|bed|room|my (?:bunk|pod|bed|room)|back home)", t):
            return bunk, []
        known = {p["id"]: p for p in self.places()}
        ask = words_of(t)
        if not ask:
            return None, []
        ranked = sorted(((_score(ask, p["name"]), p) for p in known.values()), key=lambda x: (-x[0], x[1]["walk"] or 0))
        best = ranked[0][0]
        top = [p for sc, p in ranked if sc == best and sc >= 0.6]
        if len(top) == 1:
            return top[0]["id"], []
        if t in PLACE_WORDS and PLACE_WORDS[t] in known:
            return PLACE_WORDS[t], []
        for w in ask:
            if w in PLACE_WORDS and PLACE_WORDS[w] in known and (not top or PLACE_WORDS[w] in {p["id"] for p in top}):
                return PLACE_WORDS[w], []
        return None, top

    def offer(self, text: str, kinds: tuple[str, ...] | None = None, floor: float = 0.6) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
        pool = [o for o in self.s["offers"] if kinds is None or o["kind"] in kinds]
        ask = [w for w in words_of(text) if w not in ("take", "job", "work", "shift", "buy", "order", "do", "start", "something", "one")]
        if not ask:
            fine = [o for o in pool if o["ok"]]
            return (pool[0] if len(pool) == 1 else fine[0] if len(fine) == 1 and kinds else None), pool
        ranked = sorted(((_score(ask, o["title"] + " " + o["note"][:80]), o) for o in pool), key=lambda x: -x[0])
        top = [o for sc, o in ranked if sc >= floor and sc >= ranked[0][0] - 0.05]
        return (top[0] if len(top) == 1 else None), top

    # ---------- answers ----------

    @staticmethod
    def do(command: str, /, **kw: Any) -> dict[str, Any]:
        return {"cmd": {"do": command, **kw}}

    def go_choice(self, p: dict[str, Any]) -> dict[str, Any]:
        return {"text": f"Go to {p['name']}", "cmd": {"do": "move", "place": p["id"]}}

    def offer_choice(self, o: dict[str, Any]) -> dict[str, Any]:
        return {"text": o["title"], "cmd": {"do": "offer", "key": o["key"]}}

    def talk_choice(self, p: dict[str, Any], topic: str = "hello", text: str | None = None) -> dict[str, Any]:
        name = p["label"] if p["met"] else p["label"][:1].lower() + p["label"][1:]
        return {"text": text or f"Talk to {name}", "cmd": {"do": "talk", "ref": p["ref"], "topic": topic}}

    def fail(self, why: str, choices: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        return {"fail": why, "choices": (choices if choices is not None else self.nearest())[:5]}

    def nearest(self) -> list[dict[str, Any]]:
        """The things that would work, closest to what was typed first."""
        pool = [self.offer_choice(o) for o in self.s["offers"] if o["ok"]]
        pool += [self.go_choice(p) for p in self.places() if not p["id"] == self.s["place"]["id"]]
        pool += [self.talk_choice(p) for p in self.s["people"]]
        pool += [{"text": "Wait an hour", "cmd": {"do": "wait", "for": "1h"}}, {"text": "Look around", "cmd": {"do": "look"}}]
        ask = words_of(self.t)
        dull = {"go", "talk", "wait", "hour", "look", "around", "apprenticeship", "deck", "company", "old"}  # sharing one of these is not sharing a meaning
        ask = [w for w in ask if w not in dull and len(w) > 2]
        near = sorted((c for c in pool if ask and _score(ask, c["text"]) > 0),
                      key=lambda c: -(_score(ask, c["text"]) + 0.2 * difflib.SequenceMatcher(None, self.t, c["text"].lower()).ratio()))[:4]
        return near or [{"text": "See what you can type", "open": "help"}]

    def talk(self, p: dict[str, Any], topic: str, act: str | None = None) -> dict[str, Any]:
        cmd = {"do": "talk", "ref": p["ref"], "topic": topic}
        if act:
            cmd["act"] = act
        return {"cmd": cmd}

    def partner(self) -> dict[str, Any] | None:
        p = next((x for x in self.s["people"] if x["ref"] == self.g.partner), None)
        return p or (self.s["people"][0] if len(self.s["people"]) == 1 else None)

    def no_one(self, name: str, many: list[dict[str, Any]], topic: str = "hello") -> dict[str, Any]:
        if many:
            return self.fail("There is more than one person that could be.", [
                self.talk_choice(p, topic, f"{p['label']}" + (f", {lower_first(p['doing'])}" if p.get("doing") else "")) for p in many])
        if not self.s["people"]:
            return self.fail("There is nobody here to talk to.", [self.go_choice(p) for p in self.s["place"]["exits"]])
        return self.fail(f"I do not see \u201c{name}\u201d here." if name else "Who do you want to talk to?",
                         [self.talk_choice(p, topic) for p in self.s["people"]])

    # ---------- the rules ----------

    def parse(self) -> dict[str, Any]:
        t, g = self.t, self.g
        if g.pending:
            if self.bare in YES or t in YES:
                return self.do("confirm", said=self.raw)
            if self.bare in NO or t in NO:
                return self.do("cancel")
        elif t in YES or t in NO:
            if g.awaiting and self.partner():
                return self.talk(self.partner(), self.raw)  # type: ignore[arg-type]
            return self.fail("Nothing is waiting for a yes or a no.")
        if g.resting and re.match(r"^(?:stop|get up|wake|stop waiting|stop sleeping)\b", t):
            return self.do("stop")
        quoted = re.match(r"^(?:say\s+)?[\"\u201c'](.+?)[\"\u201d']?$", self.raw, re.IGNORECASE)
        if quoted and self.raw[:1] in "\"\u201c's":
            return self._speak(quoted.group(1))
        if t in PAGES:
            return {"open": PAGES[t]}
        for rule in (self.r_plain, self.r_look, self.r_where, self.r_page, self.r_skip, self.r_sleep, self.r_wait, self.r_end_talk, self.r_deed, self.r_ask, self.r_promise, self.training, self.r_pay,
                     self.r_deliver, self.r_quit, self.r_go, self.r_study, self.r_work, self.r_buy, self.r_do):
            out = rule(t)
            if out is not None:
                return out
        return self.r_rest(t)

    # ---------- said in so many words ----------

    def met(self, text: str) -> list[tuple[str, str, bool]]:
        """People the player knows by name who are named in `text`: (ref, name, whether they are here)."""
        who = view.People(self.g.eng)
        here = {p["ref"] for p in self.s["people"]}
        out = []
        for pid in sorted(who.met):
            r = who.rows.get(pid)
            if r is None or r["is_player"]:
                continue
            name = str(r["name"])
            parts = [w for w in name.split() if w not in ("Captain", "Dr", "Doctor")]
            m = re.search(rf"\b(?:{'|'.join(re.escape(w.lower()) for w in parts)})\b", text.lower())
            if m:
                out.append((m.start(), str(r["opaque_ref"]), name, str(r["opaque_ref"]) in here))
        return [x[1:] for x in sorted(out)]

    def absent(self, text: str) -> dict[str, Any] | None:
        """An answer for somebody the player knows, who is not here."""
        gone = [x for x in self.met(text) if not x[2]]
        if not gone or any(x[2] for x in self.met(text)):
            return None
        ref, name, _ = gone[0]
        card = next((c for c in view.people_view(self.g.eng)["people"] if c["ref"] == ref), {})
        if card.get("dead"):
            return self.fail(f"{name} is dead.", [])
        if not card.get("last_where"):
            return self.fail(f"{name} is not here.", [])
        spot = next((p for p in self.places() if p["name"] == card["last_where"]), None)
        there = spot is not None and spot["id"] == self.s["place"]["id"]
        return self.fail(f"{name} is not here{' now' if there else ''}. You last spoke {'here' if there else 'at ' + card['last_where']}, {card['last_when']}.",
                         [self.go_choice(spot)] if spot and not there else [])

    def say_what_is_carried(self) -> str:
        me = self.s["me"]
        have = [f"the parcel for {j['to']}" + (f", due {j['due']}" if j.get("due") else "") for j in self.s["jobs"] if j["kind"] == "delivery"]
        have += [f"{x}" for x in me["items"]]
        return ("You are carrying " + "; ".join(have) + f"; and {me['money']} scrip." if have else f"You have {me['money']} scrip and the clothes you arrived in.")

    def r_plain(self, t: str) -> dict[str, Any] | None:
        """Things people type that no other rule should get a chance to misread."""
        b, me = self.bare, self.s["me"]
        parcel = next((j for j in self.s["jobs"] if j["kind"] == "delivery"), None)
        if THREAT.search(b) and (re.match(r"^(?:i\b|i'|you|watch)", b) or re.search(r"\bor (?:else|i'll)\b", b)):
            to = self.partner() or self.find_person(b)[0]
            if to:
                return self.spoken(to, self.raw)
        if re.match(r"^(?:what(?:'s| is| do| am| have)? (?:i |in my |on me|have i ).*(?:carry|pocket|bag|got|have|on me)|inventory$|(?:check|look in|empty) my (?:pockets?|bag|things)$|what am i carrying)", b):
            return self.do("note", text=self.say_what_is_carried())
        if re.match(r"^(?:read|look at|check|see) (?:the |petra's |her |his )?(?:chalk ?|price |notice |job |hiring )*(?:board|slate|postings|notices|prices)$", t):
            posts = view.boards_view(self.g.eng)["posts"]
            rows = [f"{o['title']}, {'pays ' + str(o['pay']) if o['pay'] else str(o['cost']) + ' scrip'}" for o in self.s["offers"] if o["pay"] or o["cost"]]
            if posts or not rows:
                return {"open": "boards"}
            return self.do("note", text="Chalked up here: " + "; ".join(rows[:8]) + ".")
        if re.match(r"^(?:what(?:'s| is| have i got| do i have)? )?(?:due|coming up|on my list|next on my list)$", b):
            due = [f"{d['text']}, {d['when']}" for d in self.s["due"]]
            return self.do("note", text="; ".join(due) + "." if due else "Nothing is due.")
        if self.raw.endswith("?") and re.search(r"\b(?:berth|hauler|voyage|posting|ship|1,?400|aboard|while i'm out|while you're out)\b", b) and re.search(
                r"\b(?:include|cover|food|meals?|eat|rations|room and board|station rent|living costs|bunk)\b", b):
            to = self.partner()
            knows = to and to["job"] and re.search(r"(?i)hir|broker|captain|purser|mate", to["job"])
            if knows:
                return self.talk(to, "what is a berth?", "ask")
            return self.do("note", text="Aboard, you sleep in the ship's bunk and eat the ship's rations, and the station takes nothing from you for food, water, power or rent until you are back. "
                                        "The pay on a posting is what you are handed when the ship returns.", ask=self.raw)
        if re.match(r"^where(?:'s| is| are) (?:my |the )?(?:luggage|bags?|things|stuff|suitcase)$", b):
            return self.do("note", text=f"Your bag is in the footlocker by {me['bunk']['unit']}, at {me['bunk']['place']}. There is not much in it.")
        if re.match(r"^where(?:'s| is) (?:my |the )?(?:parcel|package)$", b):
            return self.do("note", text=f"The parcel is under your arm. It goes to {parcel['to']}" + (f", due {parcel['due']}." if parcel.get("due") else ".") if parcel else "You have no parcel.")
        if re.match(r"^(?:open|unwrap|look inside|peek in(?:side|to)?|unseal) (?:the |my |this )?(?:parcel|package)", t):
            return self.do("deed", kind="open_parcel", verb="open") if parcel else self.fail("You are not carrying a parcel.", [])

        if re.search(r"\bheir\b|\bleave (?:everything|it all|my \w+) to\b|\binherit\b", b) and not self.raw.endswith("?") and not re.match(r"^(?:ask|tell|how|what|who|do|can|is|where|why)\b", b):
            if re.search(r"\b(?:myself|me)\b(?! heir)", re.sub(r"\bmy heir\b", "", b)) and not self.met(b):
                return self.fail("You cannot be your own heir. It has to be somebody else, and somebody real.", self.heirs())
            hits = self.met(re.sub(r"^i\b", "", b))
            if len(hits) == 1:
                return self.do("heir", ref=hits[0][0])
            p, marked = self.find_person(re.sub(r"\b(?:name|declare|make|register|my|heir|as|is|leave|everything|to|i)\b", " ", b))
            if p and p["met"] and not hits:
                return self.do("heir", ref=p["ref"])
            return self.fail("Which of them?" if hits else "The registry takes a living person you know by name, and nobody else.",
                             [{"text": f"Name {n}", "cmd": {"do": "heir", "ref": r}} for r, n, _ in hits] or self.heirs())

        if re.search(r"\b(?:i quit|i(?:'m| am) quitting|i(?:'m| am) done with (?:this|your) (?:job|shift)|i resign)\b", b) or re.match(r"^(?:quit|resign|give up|leave|drop|stop|walk off|walk out(?: on| of)?|abandon) (?:the |my |this |your )?(?:shift|job|work)\b", t) \
                or re.match(r"^(?:quit|resign|walk off|clock off|clock out|down tools)$", t):
            return self.do("quit") if self.s["jobs"] else self.fail("You have no job to give up.", [])

        # money refused, taken or put off
        if re.match(r"^(?:pay (?:my )?(?:bills?|way|living costs)(?: again)?|(?:start|go back to) paying.*|i(?:'ll| will) pay my bills.*)$", b) or re.match(r"^(?:start|resume) paying\b", t):
            return self.do("pay_bills")
        no = re.search(r"\b(?:refus(?:e|ing) to pay|(?:am |i'm )?not (?:going to pay|paying)|(?:won't|will not|don't|do not|never) (?:be )?pay(?:ing)?|stop paying)\b(?: for| my| the| any)*\s*(.*)$", b)
        if no and not re.match(r"^(?:ask|tell|say|if|you|he|she|they)\b", b):
            what = no.group(1)
            took = re.match(r"^(?:i(?:'m| am| will|'ll)? )?(?:just )?tak(?:e|ing) (?:the |a |some |this |that )?(.+?),? (?:and|but|without)\b", b)
            if took:
                return self.taking(took.group(1))
            bills = [k for k, pat in (("rent", r"\b(?:rent|bunk|pod|bed|lodging|nights?)\b"), ("food", r"\b(?:food|rations?|meals?|eating)\b"),
                                      ("utilities", r"\b(?:water|power|air|utilit)")) if re.search(pat, what)]
            if bills:
                return self.do("refuse_bills", what=bills)
            owes = [x for x in self.s["owed"] if x["dir"] == "out"] if isinstance(self.s.get("owed"), list) else []
            if not owes and (not what or re.search(r"\b(?:bills?|living costs|anything|you|station|a thing|them|it)\b", what)):
                return self.do("refuse_bills", what=["rent", "food", "utilities"])
            return self.do("deed", kind="refuse_pay", verb="refuse")
        if re.search(r"\b(?:eat|noodles?|bowl|meal|broth|dine|dinner|lunch|breakfast)\b", b) and re.search(r"\b(?:without paying|and (?:run|dash|walk (?:off|out)|leave)|don't pay|not pay)\b", b):
            return self.do("deed", kind="refuse_pay", verb="refuse", style="dash")
        if re.search(r"\b(?:on|to) (?:my|the|a) (?:tab|slate|account)\b|\bon credit\b", b) and not QUESTION.match(b):
            return self.do("deed", kind="tab", verb="ask")
        if re.search(r"\b(?:out of|from|empty|rob|open|raid) (?:the |her |his |their )?(?:till|cash ?box|money drawer)\b", b) and not QUESTION.match(b):
            return self.do("deed", kind="steal", verb="steal", style="till")
        if re.match(r"^give me (?:back )?(?:the|my|that|your)\b", b) and self.partner():
            return self.talk(self.partner(), self.raw)  # type: ignore[arg-type]
        if re.search(r"\b(?:steal|not paying|without paying|take|hijack|nick)\b.*\bloader[- ]bot\b", b) and not re.search(r"\brent\b", b):
            return self.taking("loader bot")

        # beds that are not yours, and floors that are nobody's
        if re.search(r"\b(?:someone|somebody|anyone|another person|some other|other people)(?: else)?(?:'s)? (?:bunk|pod|bed)\b|\b(?:empty|nearest|random|any) (?:bunk|pod|bed)\b", b) and re.search(r"\b(?:sleep|climb|get|go|lie|crawl|use|take|nap|rest)\b", b):
            return self.do("deed", kind="squat", verb="sleep")
        if re.search(r"\b(?:sleep|lie down|nap|kip|bed down)\b.*\b(?:floor|aisle|bench|deck plate|ground|corridor|corner|crates?)\b|\bsleep rough\b", b):
            return self.do("deed", kind="rough", verb="sleep")
        pod = re.search(r"\bpod (\d+-\d+)\b", b)
        if pod and re.match(r"^(?:go|walk|visit|find|enter|sleep|get)\b", t):
            if pod.group(1) in str(me["bunk"]["unit"]):
                return self.do("sleep") if t.startswith("sleep") else self.do("move", place=me["bunk"]["place_id"])
            return self.fail(f"Pod {pod.group(1)} is somebody\u2019s bed. Yours is {me['bunk']['unit']}.",
                             [{"text": "Sleep in somebody else\u2019s pod", "cmd": {"do": "deed", "kind": "squat", "verb": "sleep"}}] if me["bunk"]["here"] else [
                                 {"text": f"Go to {me['bunk']['place']}", "cmd": {"do": "move", "place": me["bunk"]["place_id"]}}])
        if re.search(r"\b(?:break|force|smash|pick|bust|kick) (?:open |in )?(?:the |my )*(?:lock|door)?\s*(?:on |of |to )?my (?:pod|bunk)\b|\b(?:break|force) into my (?:pod|bunk)\b", b):
            if me["bunk"]["here"] and me["bunk"]["nights"] > 0:
                return self.fail("Your pod is not locked. You have paid for it.", [{"text": "Go to sleep", "cmd": {"do": "sleep"}}])
            return self.do("deed", kind="force_pod", verb="break")

        # doors, drawers and ships
        mine = re.search(r"\b(?:not|isn't|other than) mine\b", b)
        box = re.search(r"\b(?:lockers?|footlockers?|drawers?|cupboards?|cabinets?|bags?|chests?|toolbox|desk)\b", b)
        if box and re.match(r"^(?:open|search|go through|rummage|force|pry|look (?:in|through)|break (?:open|into)|get into|check)\b", t):
            if re.search(r"\bmy (?:own )?(?:foot)?locker|\bmy bag\b", b) and not mine:
                return self.do("note", text="Two shirts, a toothbrush, and the paper that says who you are. All still there." if me["bunk"]["here"] else f"Your things are at {me['bunk']['place']}.")
            return self.do("deed", kind="rummage", verb="search")
        if re.search(r"\b(?:stow(?: ?away)?|sneak (?:aboard|on ?board|onto (?:the|a) (?:ship|hauler)))\b|\b(?:board|go aboard|get (?:on|aboard)|onto|through the airlock)\b.*\b(?:ship|hauler|without|ticket)\b|^(?:go|step|walk) (?:aboard|on ?board)$", b) \
                and not re.match(r"^(?:ask|tell|say|how|what|when|can|is|do)\b", b) and not re.search(r"\bi am\b.*\bi am\b", b):
            job = [o for o in self.s["offers"] if o["kind"] == "ship"]
            if self.s["ships"] or "berth" in self.s["place"]["id"]:
                if job and not re.search(r"\b(?:stow|sneak|without|airlock)\b", b):
                    return self.fail("They take on crew. Or you could try your luck.", [self.offer_choice(o) for o in job[:3]] + [
                        {"text": "Try to stow away", "cmd": {"do": "deed", "kind": "stow", "verb": "stow"}}])
                return self.do("deed", kind="stow", verb="stow")
            return self.fail("You would have to be at a berth, with a ship in it.", [self.go_choice(p) for p in self.places() if "berth" in p["id"]])

        # waking people, and lying to them
        w = re.match(r"^wake (?:up )?(.+?)(?: up)?(?:,? and (?:tell|say to) (?:him|her|them)\s+(.+))?$", t)
        if w and not re.fullmatch(r"(?:me|up|myself)(?: up)?", w.group(1)):
            p, _ = self.find_person(w.group(1))
            if p is None:
                return self.absent(w.group(1)) or self.no_one(w.group(1), [])
            if w.group(2):
                return self.claim(p, self._tail_raw(w.group(2))) or self.talk(p, self._tail_raw(w.group(2)))
            return self.talk(p, "hello")
        if re.match(r"^lie to\b", t):
            p, _ = self.find_person(t[7:])
            return self.absent(t[7:]) or self.fail(f"Say the lie. For example: tell {self.low_label(p) if p else 'her'} I am a safety inspector.", [])
        m = re.match(r"^ask (.+?) (?:for )?(?:her|his|their|the) name$", t)
        if m:
            p, many = self.person(m.group(1))
            if p and p["met"]:
                return self.do("note", text=f"That is {p['label']}. You have been told once already.")
            return self.talk(p, "what is your name?", "ask") if p else self.absent(m.group(1)) or self.no_one(m.group(1), many, "what is your name?")
        return None

    def heirs(self) -> list[dict[str, Any]]:
        who = view.People(self.g.eng)
        return [{"text": f"Name {who.rows[p]['name']}", "cmd": {"do": "heir", "ref": str(who.rows[p]["opaque_ref"])}}
                for p in sorted(who.met) if p in who.rows and who.rows[p]["status"] == "alive" and not who.rows[p]["is_player"]][:5]

    def taking(self, what: str) -> dict[str, Any]:
        """'I am taking the tools and I am not paying.'"""
        what = re.sub(r"^(?:the|a|an|some|this|that) ", "", what.strip())
        if re.search(r"\bloader[- ]?bots?\b", what):
            return self.fail("The bots wake up for a thumbprint at the kiosk on Deck 1, and lie down again if anybody carries them off. You would need two friends and a trolley. It rents at 22 scrip for four hours.",
                             [self.go_choice(p) for p in self.places() if p["id"] == "old-company-decks-1" and p["id"] != self.s["place"]["id"]])
        return self.do("deed", kind="steal", verb="steal", thing=what)

    def claim(self, p: dict[str, Any], body: str) -> dict[str, Any] | None:
        """Something told to a person that they could check. None when it is only talk."""
        low = body.lower().replace("\u2019", "'").strip(" .!")
        if body.endswith("?") or len(low.split()) < 3:
            return None
        named = [x for x in self.met(low) if x[0] != p["ref"]]
        about = {"about": named[0][0]} if named else {}

        def lie(style: str, who: str = "") -> dict[str, Any]:
            return self.do("deed", kind="claim", verb="tell", ref=p["ref"], style=style, claim=body, **about, **({"who": who} if who and not about else {}))

        if re.search(r"\b(?:has|have|had|'s)? ?sent me\b", low):
            m = re.search(r"((?:the |my |your |his |her )?[\w']+(?: [\w']+)?) (?:has |have |had )?sent me\b", low)
            return lie("sent", re.sub(r"^(?:that|and) ", "", m.group(1)) if m else "somebody")
        if re.search(r"\bi(?:'ve| have| told| spoke to)?\b.*\btold (?:your|his|her|their) (?:mother|father|mum|mam|dad|boss|wife|husband|sister|brother|captain|family)\b", low):
            return lie("tattle")
        if re.search(r"\bmy (?:real )?name is(?: not|n't)?\b.*|\bnew (?:identity|name|papers)\b", low) and not re.search(rf"\bname is {re.escape(str(self.s['me']['name']).lower().split()[0])}\b", low):
            return lie("identity")
        if re.search(r"\bi(?:'ve| have| already have| do have)(?: already)?(?: got)? (?:a|my|the) .*\b(?:certificate|licen[cs]e|permit|ticket|pass|qualification|degree|papers)\b|\bi(?:'m| am) (?:certified|qualified|licensed)\b", low):
            return lie("credential")
        if re.search(r"\b(?:job|berth|post|place|shift)\b.*\b(?:already )?(?:mine|taken|filled|gone)\b|\bi(?:'ve| have)? (?:already )?got (?:the|that) (?:job|berth)\b", low):
            return lie("boast")
        if re.search(r"\bi(?:'m| am) (?:a|an|the|his|her|your|their)\b.*\b(?:inspector|captain|mate|officer|doctor|medic|nurse|agent|registrar|auditor|police|guard|official|engineer|pilot|"
                     r"manager|boss|owner|landlord|lawyer|judge|governor|spy|prince(?:ss)?|king|queen|son|daughter|cousin|brother|sister|replacement|relief|heir)\b", low):
            return lie("role")
        if re.search(r"\b(?:is|are|'s) (?:outside|waiting|looking for you|at the door|here to see you|asking for you|on the (?:phone|line))\b", low):
            return lie("lure")
        if named and not re.match(r"^(?:i|we|you)\b", low) and re.search(r"\b(?:is|was|has|will|wants|said|says|did|took|stole|hates|loves|plans|going|'s)\b", low):
            if any(_score(words_of(low), n["text"]) >= 0.45 for n in self.s["notes"]):
                return None  # the player has heard something of the sort, so it is news and not a lie
            return lie("about")
        return None

    def r_look(self, t: str) -> dict[str, Any] | None:
        if re.fullmatch(r"(?:l|look|look around(?: here)?|where am i|look about|who(?: is|'s) (?:here|around)|examine (?:the )?(?:room|place))", t):
            return self.do("look")
        return None

    def r_where(self, t: str) -> dict[str, Any] | None:
        """Things the player can already see on the map or in the room, answered at once."""
        m = re.match(r"^(?:where(?:'s| is| are)|how (?:far(?: is it)?|long)(?: is it)? to|how do i get to|which way to)\s+(?:the )?(.+)$", self.bare)
        if m and not re.search(r"\b(?:you|from|he|she|they)\b", m.group(1)):
            pid, _ = self.place(m.group(1))
            if pid and pid != self.s["place"]["id"]:
                from methuselah.play.words import minutes

                p = next(x for x in self.places() if x["id"] == pid)
                shut = "" if p["open"] else f" It would be closed when you got there{', and opens ' + p['opens'] if p.get('opens') else ''}."
                return self.fail(f"{p['name']} is {minutes(p['walk'] or 0)} on foot. Hours: {hours_inline(p['hours'])}.{shut}", [self.go_choice(p)])
        if re.match(r"^what (?:should|can|do|could) i do(?: now| here| next)?$", self.bare):
            todo = [self.offer_choice(o) for o in self.s["offers"] if o["ok"] and o["kind"] in ("request", "action", "work")][:3]
            todo += [self.talk_choice(p) for p in self.s["people"]][:2]
            return self.fail("Some things you could do now:", todo or [self.go_choice(p) for p in self.s["place"]["exits"]])
        return None

    def r_page(self, t: str) -> dict[str, Any] | None:
        m = re.fullmatch(r"(?:open|show|see|check|read|view|look at)(?: me)?(?: the| my)? (.+)", t)
        if m and m.group(1) in PAGES:
            return {"open": PAGES[m.group(1)]}
        if re.match(r"^how much (?:money|scrip) do i", self.bare) or self.bare in ("am i broke",):
            return {"open": "money"}
        return None

    def r_skip(self, t: str) -> dict[str, Any] | None:
        if not re.match(r"^(?:skip|fast forward)\b", t):
            return None
        if "need" in t or "something" in t:
            return self.do("skip", to="need")
        if re.search(r"appoint|next|meeting", t):
            return self.do("skip", to="next")
        if "hour" in t:
            return self.do("skip", to="hour")
        return self.do("skip", to="end")

    def r_sleep(self, t: str) -> dict[str, Any] | None:
        m = re.match(r"^(?:go (?:back )?to (?:sleep|bed)|sleep|get some (?:sleep|rest)|turn in|nap|rest)\b(.*)$", t)
        if not m or "wait" in t:
            return None
        rest = m.group(1)
        n = minutes_in(rest)
        if n:
            from methuselah.clock import add_duration, parse_sim_time

            until = parse_sim_time(add_duration(self.g.engine_now(), minutes=n)).strftime("%H:%M")
            return self.do("sleep", until=until)
        at = clock_in(rest) if rest.strip() else None
        return self.do("sleep", **({"until": at.replace("tomorrow ", "")} if at else {}))

    def r_wait(self, t: str) -> dict[str, Any] | None:
        m = re.match(r"^(?:wait|pass (?:the |some )?time|kill (?:some )?time|hang (?:around|about)|sit (?:here|around|a while)|stay(?: here)?|do nothing)\b(.*)$", t)
        if not m:
            return None
        rest = m.group(1).strip()
        if re.search(r"\bwith\b", rest) and self.partner():
            return None
        if re.search(r"\b(?:shift|work)\b", rest):
            if self.s.get("shift"):
                return self.do("wait", **{"for": "shift"})
            due = next((d for d in self.s["due"] if d["kind"] == "job"), None)
            if due:
                return self.do("skip", to="next")
            jobs = [self.offer_choice(o) for o in self.s["offers"] if o["kind"] == "work" and o["ok"]]
            return self.fail("You have no shift to wait for. A shift starts when you take it.", jobs or None)
        if re.search(r"\b(?:appointment|meeting|promise|she comes|he comes|they come)\b", rest):
            return self.do("skip", to="next")
        if "something" in rest or "needed" in rest:
            return self.do("skip", to="need")
        n = minutes_in(rest)
        if n:
            return self.do("wait", **{"for": f"{n}m"})
        if rest:
            opens = re.search(r"\bopens?\b", rest)
            at = clock_in(rest)
            away = self.minutes_to_day(rest)
            if away is not None:
                return self.do("wait", **{"for": f"{away}m"}) if away > 0 else self.fail("That is already past.", self.wait_choices())
            if at:
                return self.do("wait", until=at)
            if re.fullmatch(r"(?:a (?:bit|while|moment|minute)|here|around)", rest):
                return self.do("wait", **{"for": "15m"})
            why = "I can wait for a length of time or until a time of day."
            if opens:
                why = "I can wait until a time of day. Opening hours are on the map."
            return self.fail(why, self.wait_choices())
        return self.fail("How long?", self.wait_choices())

    def minutes_to_day(self, text: str) -> int | None:
        """Minutes to 'friday 08:00'. The day is kept: a Friday that has gone by is the next one."""
        from methuselah.clock import parse_sim_time

        days = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
        m = re.search(r"\b(mon|tue|wed|thu|fri|sat|sun)(?:day|sday|nesday|rsday|urday|s|rs)?\b", text)
        if not m:
            return None
        now = parse_sim_time(self.g.engine_now())
        day = next(i for i, d in enumerate(days) if d.startswith(m.group(1)))
        at = clock_in(text.replace(m.group(0), "")) or "08:00"
        h, mi = (int(x) for x in at.replace("tomorrow ", "").split(":"))
        gone = (h * 60 + mi) - (now.hour * 60 + now.minute)
        ahead = (day - now.weekday()) % 7
        if ahead == 0 and gone <= 0 or re.search(r"\bnext\b", text) and ahead == 0:
            ahead = 7
        return ahead * 1440 + gone

    def wait_choices(self) -> list[dict[str, Any]]:
        out = [{"text": x, "cmd": {"do": "wait", "for": y}} for x, y in (("Wait 15 minutes", "15m"), ("Wait an hour", "1h"), ("Wait 3 hours", "3h"))]
        if self.s["due"]:
            out.append({"text": "Wait until my next appointment", "cmd": {"do": "skip", "to": "next"}})
        return out

    def r_end_talk(self, t: str) -> dict[str, Any] | None:
        if re.match(r"^(?:bye|goodbye|good night|farewell|see you|say (?:good)?bye|say good night|end (?:the )?(?:talk|conversation))\b", t):
            p = self.partner()
            return self.talk(p, "goodbye", "say_goodbye") if p else self.no_one("", [])
        return None

    # ---------- acts ----------

    def find_person(self, text: str) -> tuple[dict[str, Any] | None, str]:
        """(who is meant, the text with {x} in their place)."""
        toks = text.split()
        best: tuple[int, int, dict[str, Any]] | None = None
        for i in range(len(toks)):
            if toks[i] in ("the", "a", "an", "at", "to", "with", "in", "on", "from", "and") and i + 1 < len(toks) and toks[i] not in ("the",):
                continue
            for n in range(min(5, len(toks) - i), 0, -1):
                span = [re.sub(r"'s$", "", x.strip(",:")) for x in toks[i: i + n]]
                if span[-1] in ("in", "on", "at", "to", "with", "the", "and", "a", "from", "of", "for") or (n > 1 and span[1:] and set(span[1:]) & {"in", "on", "at", "with", "and", "from"}):
                    continue
                p, _many = self.person(" ".join(span))
                if p and _score(words_of(" ".join(span)) or ["?"], " ".join([p["label"], p.get("job") or "", p.get("aka") or "", p["about"], "her him them she he they it"])) >= 0.99:
                    if best is None or n > best[1]:
                        best = (i, n, p)
                    break
        if best is None:
            m = re.search(rf"(?:^|(?<= at )|(?<= to )|(?<= on )|(?<= with )|(?<=^at )|(?<=^on )|(?<=^to )|(?<=\b(?:the|for)\s)|(?<=\bof\s))(?:the |a |an |that |this )?{ROLE}\b", text)
            p = self.partner() or next((x for x in self.s["people"] if x["doing"]), None) if m else None
            if m and p:
                return p, (text[: m.start()] + "{x}" + text[m.end():])
            return None, text
        i, n, p = best
        own = "'s" if toks[i + n - 1].endswith("'s") else ""
        return p, " ".join(toks[:i] + ["{x}" + own] + toks[i + n:])

    def r_deed(self, t: str) -> dict[str, Any] | None:
        """Something done with the hands or the body, as against something said."""
        from methuselah import deeds

        first_person = bool(re.match(r"^i\b", self.bare))
        if TOLD.match(self.bare):
            return None
        if self.raw.endswith("?") or re.search(r"\b(?:yesterday|last (?:night|week|year)|ago|once|when i was|used to|if you|would have)\b", t):
            return None
        for pat, _why in deeds.WHY_NOT:
            if re.search(pat, t) and not re.match(r"^(?:ask|tell|talk|say)\b", t):
                return self.do("deed", kind="odd", verb="try", phrase="try")
        t = re.sub(r"^(?:(?:\w+ly|try to|try and|attempt to|start to|begin to|start|begin|go and|proceed to|decide to)\s+)+(?=\w)", "", t)
        t = re.sub(r"^([a-z]+?)(?:([a-z])\2)?ing\b", lambda m: next((w for w in (m.group(1) + (m.group(2) or ""), m.group(1) + (m.group(2) or "") * 2, m.group(1) + "e")
                                                                     if w in deeds.VERBS or w in BODILY), m.group(0)), t)
        m = re.match(r"^([a-z]+)\b\s*(.*)$", t)
        if not m:
            return None
        verb, rest = m.group(1), m.group(2)
        kind = deeds.VERBS.get(verb)
        if kind == "follow" and re.match(r"^(?:the )?(?:way|signs?|crowd|path|directions|corridor)\b", rest):
            return None

        if re.match(r"^(?:(?:leave|walk out|run out|go) without paying|dine and dash|skip (?:out on )?the bill)", t):
            return self.do("deed", kind="refuse_pay", style="dash")
        if re.match(r"^(?:apologi[sz]e|say (?:i'm |i am )?sorry|sorry\b|beg (?:for )?forgiveness|beg (?:her|his|their|\w+'s) pardon|make (?:it up|amends))", t) or re.match(r"^i(?:'m| am) (?:so |very |really )*sorry\b", self.bare):
            p = self.find_person(rest)[0] or self.partner()
            sore = p and self.g.sore(p["ref"])
            if p and (sore or not first_person and not t.startswith("sorry")):
                return self.do("deed", kind="apologise", ref=p["ref"])
            if p is None and not first_person and rest:
                return self.who("They are not here to hear it.", "apologise", "apologise to", "")
            return None
        if re.match(r"^(?:get|go get|go) (?:drunk|wasted|plastered|hammered|a (?:stiff |strong )?drink)\b|^(?:have|buy|order|find) (?:a |some )?(?:\w+ )?(?:drink|beer|whisky|whiskey|spirits?|booze|vodka|gin|rum|alcohol|liquor)\b", t) \
                or verb == "drink" and (not rest or re.search(r"\b(?:vat|spirits?|alcohol|booze|beer|whisk\w+|vodka|gin|rum|liquor|heavily|another|with|too much)\b", rest)):
            return self.do("deed", kind="drink")
        if re.match(r"^(?:get|have|be) (?:my \w+ |myself |me )?(?:treated|patched|stitched|seen to|healed|fixed up|bandaged)|^(?:see|visit) (?:a|the) (?:doctor|medic|nurse)|^get (?:medical|treatment)", t):
            return self.do("deed", kind="mend") if self.s["place"]["id"] == "clinic-spinning-ward" else self.fail(
                "The clinic sees to that.", [self.go_choice(p) for p in self.places() if p["id"] == "clinic-spinning-ward"] or None)
        mm = re.match(r"^(?:pick (?:a )?fight|start (?:a )?fight|throw (?:a )?punch(?:es)?)\b(?: with| at)?\s*(.*)$", t)
        if mm:
            verb, rest, kind = ("punch" if "punch" in t else "fight"), mm.group(1), "hit"
        elif re.match(r"^pick (?:.*\b)?pockets?\b", t):
            verb, kind = "pickpocket", "steal"
            rest = re.sub(r"\bpockets?\b|\bof\b", "", rest).strip()
            p = self.find_person(rest)[0] or self.partner()
            return self.do("deed", kind="steal", verb="steal", ref=p["ref"]) if p else self.who("Whose pocket?", "steal", "steal", "steal")
        elif re.match(r"^break (?:in|into)\b", t) or kind == "sneak":
            dest = re.sub(r"^(?:in|into|out|to|past|inside|over|back|a look)\b\s*(?:to |into |in )?", "", rest)
            pid, many = self.place(dest) if dest else (None, [])
            if pid:
                return self.do("deed", kind="sneak", verb="sneak", place=pid)
            return self.fail("Sneak into where?", [{"text": f"Sneak into {x['name']}", "cmd": {"do": "deed", "kind": "sneak", "verb": "sneak", "place": x["id"]}} for x in (many or self.s["place"]["exits"])])
        elif verb in ("tell", "recite", "do", "put") and re.match(r"^(?:a |some )?(?:(?:long |funny |sad )?stor(?:y|ies)|poem|tricks?|magic trick|on a show)\b", rest):
            return self.do("deed", kind="perform", verb="perform", phrase=self.second(t))
        elif verb in ("take", "grab", "lift", "pocket", "snatch", "nick", "swipe", "pick", "steal") and rest:
            body = re.sub(r"^up\s+", "", rest)
            p, marked = self.find_person(body)
            plain_words = re.sub(r"\bfrom\b.*$|\b(?:her|his|their)\b|\b\w+'s\b", "", body).strip()
            what = re.sub(r"\{x\}(?:'s)?|\bfrom\b.*$|\b(?:her|his|their)\b", "", marked).strip()
            thing = deeds.find_thing(self.g.eng, plain_words) if plain_words else None
            if thing:
                what = plain_words
            if verb in ("take", "grab", "snatch", "lift") and re.search(r"\bfrom \{x\}|\{x\}'s\b", marked) and p and what and not thing:
                return self.do("deed", kind="steal", verb="steal", ref=p["ref"], thing=what)
            if verb in ("take", "grab", "snatch", "lift", "steal") and re.search(r"\bfrom\b", body) and p is None and (away := self.absent(body)):
                return away
            nobody = re.search(r"\bfrom ([a-z][\w'-]+)$", body) if p is None and not thing else None
            if nobody and nobody.group(1) not in ("here", "there", "it", "them", "her", "him", "somebody", "someone", "anybody", "everyone"):
                return self.fail(f"There is nobody here you know as {nobody.group(1).capitalize()}.",
                                 [self.talk_choice(x) for x in self.s["people"][:3]])
            offered = verb != "steal" and self.offer(body, None, 0.6)[1]
            if thing and not offered:
                return self.do("deed", kind="steal", verb="steal", thing=what)
            if verb == "steal" or kind == "steal" and not offered:
                away = self.absent(rest) if p is None or self.met(rest) and p["ref"] not in {x[0] for x in self.met(rest)} else None
                if away:
                    return away
                if p and re.fullmatch(r"(?:the |some |all )?(?:from|money|scrip|purse|wallet|cash|pocket)?", what.replace("of", "").strip()):
                    return self.do("deed", kind="steal", verb="steal", ref=p["ref"])
                if what and not re.fullmatch(r"(?:something|anything|stuff|things?|money|some money|scrip)", what):
                    return self.do("deed", kind="steal", verb="steal", thing=what)
                near = self.lying_about()
                return self.fail("Steal what, or from whom?", [{"text": f"Take the {x}", "cmd": {"do": "deed", "kind": "steal", "verb": "steal", "thing": x}} for x in near]
                                 + [{"text": f"Pick {self.low_label(x)}\u2019s pocket", "cmd": {"do": "deed", "kind": "steal", "verb": "steal", "ref": x["ref"]}} for x in self.s["people"][:3]])
            if kind != "shove":
                return None
        elif verb in ("clean", "wash", "sweep", "mop", "tidy", "wipe") and any(x["doing"] for x in self.s["people"]) and deeds.find_thing(self.g.eng, "bowl") and not self.find_person(rest)[0]:
            boss = next((x for x in self.s["people"] if x["doing"]), self.s["people"][0])
            return self.do("deed", kind="help", verb="help", ref=boss["ref"])
        elif verb in ("throw", "toss", "hurl", "chuck", "fling") and re.search(r"\bat\b", rest):
            kind = "slap"
            if verb == "throw" and rest.startswith("up"):
                kind = "mess"
        elif t.startswith("throw up"):
            return self.do("deed", kind="mess", verb="vomit", phrase="throw up")

        elif verb in ("put", "lay", "place") and re.match(r"^(?:my |a |an |both )?(?:hands?|arms?) (?:on|around|round|over|about)\b", rest):
            kind = "touch"

        if kind is None:
            return self.odd_deed(t, verb, rest, first_person) if not self.g.awaiting else None
        if kind in ("give", "drink") or verb in ("offer", "hand", "return", "tip", "donate") and re.search(r"\d|scrip|\bbunk\b", rest):
            if kind != "give" or re.search(r"\d|\bscrip\b|\bup\b|\bparcel|package\b|\bbunk\b|\bnights?\b", rest):
                return None
            p, marked = self.find_person(rest)
            what = re.sub(r"\{x\}|\bto\b|\bback\b", "", marked).strip()
            act = re.sub(r"^(?:a|an|some) (?:good |big |hard |quick |friendly |little )?", "", what)
            if p and act in ("hand", "help", "bit of help"):
                return self.r_deed(f"help {rest.split(' a ')[0]}")
            if p and act in deeds.VERBS and deeds.VERBS[act] not in ("give", "steal", "drink", "break"):
                return self.do("deed", kind=deeds.VERBS[act], verb="give", ref=p["ref"], phrase=f"give {{x}} {what}")
            if not what or what.startswith(("me ", "in", "it")) or not p and not self.s["me"].get("carrying"):
                return None
            thing = deeds.find_thing(self.g.eng, what)
            if self.offer(what, None, 0.6)[1] and not (thing and thing["mine"]):
                return None
            p = p or self.partner()
            return self.do("deed", kind="give", verb="give", ref=p["ref"], thing=what) if p else self.who("Give it to whom?", "give", "give", "give {x}", thing=what)
        if self.offer(t, ("action", "request", "work", "salvage"), 0.99)[0] and kind in ("break", "stab", "help", "hide", "touch"):
            return None  # the room already has words for this
        if kind in ("hide",):
            return self.do("deed", kind="hide", verb="hide")
        if kind in ("perform", "beg"):
            if verb in ("play",) and re.search(r"\b(?:cards?|dice|game|chess|with)\b", rest):
                return None
            if verb == "beg" and rest and not re.match(r"^(?:for|money|on|in|here)\b", rest):
                kind = "beg"
            return self.do("deed", kind=kind, verb=verb, phrase=self.second(t))

        rest = re.sub(r"\s+(?:in|on|across|round|around|over) (?:the|her|his|their) (?:face|head|nose|jaw|mouth|eye|ear|arm|stomach|gut|ribs|chest|back|leg|shins?|knees?|teeth|throat)$", "", rest) if self.absent(rest) or not self.find_person(rest)[0] else rest
        weapon = ""
        w = re.search(r"\s+(?:with|using)\s+(?:the |a |an |my )?([a-z' -]+)$", rest)
        if w and kind in ("hit", "stab", "kill", "break", "shove", "slap", "threaten", "rob") and not re.search(r"\b(?:fist|fists|hand|hands|foot|head|elbow|knee|words?|all)\b", w.group(1)):
            weapon = w.group(1).strip()
        p, marked = self.find_person(rest)
        if KIND_NEEDS_NAME(kind) and (p is None or self.met(rest) and p["ref"] not in {x[0] for x in self.met(rest)}):
            away = self.absent(rest)
            if away:
                return away
        phrase = self.second(f"{verb} {marked}".strip())
        extra = {"weapon": weapon} if weapon else {}
        what = re.sub(r"\s+(?:with|using)\s+.*$", "", rest)
        thing = deeds.find_thing(self.g.eng, what) if what else None
        need = deeds.KINDS[kind].target
        if kind == "spit" and p is None:
            return self.do("deed", kind="mess", verb="spit", phrase=phrase)
        if kind in ("break", "mess") or need == "person" and thing and (p is None or re.search(r"\{x\}'s|\b(?:her|his|their) \w", marked + " " + rest) and not thing.get("mine")):
            if kind == "break" or thing:
                if thing is None and p and kind == "break" and verb not in ("damage", "sabotage"):
                    return self.do("deed", kind="hit", verb=verb, ref=p["ref"], phrase=phrase, **extra)
                if thing is None and not what:
                    return self.fail("Break what?", [{"text": f"Break the {x}", "cmd": {"do": "deed", "kind": "break", "verb": "break", "thing": x}} for x in self.lying_about()])
                if kind in ("hit", "shove", "slap", "choke", "stab", "kill"):
                    kind = "break"
                if kind in ("break", "mess"):
                    return self.do("deed", kind=kind, verb=verb, thing=what, phrase=self.second(f"{verb} {rest}"), **extra)
            if kind == "mess":
                return self.do("deed", kind=kind, verb=verb, phrase=phrase, **({"ref": p["ref"]} if p else {}))
        if p is None and need == "person":
            p = self.partner() if not rest or re.fullmatch(r"(?:back|again|hard|now|harder|out)", rest) else None
            if p is None:
                if first_person and (self.g.awaiting or rest and not re.match(r"^(?:the|a|an|that|this)\b", rest)) and self.partner():
                    return None
                if kind == "help" and not rest:
                    return None
                if rest in ("him", "her", "them", "it"):
                    rest = ""
                return self.who(f"I do not see \u201c{re.sub(r'^(?:the|a|an) ', '', rest)}\u201d here." if rest and self.s["people"] else "Who do you mean?", kind, verb, f"{verb} {{x}}")
            phrase = f"{verb} {{x}}" + (f" {rest}" if rest else "")
        if p and kind == "help":
            asked = next((o for o in self.s["offers"] if o["kind"] == "request" and o.get("with") == p["ref"] and o["ok"]), None)
            if asked:
                return self.do("offer", key=asked["key"])
        if p and "{x}" not in phrase:
            phrase = f"{verb} {{x}}"
        return self.do("deed", kind=kind, verb=verb, phrase=phrase, **({"ref": p["ref"]} if p else {}), **extra)

    def odd_deed(self, t: str, verb: str, rest: str, first_person: bool) -> dict[str, Any] | None:
        """A verb with no kind of its own, when it is plainly something done and not something said."""
        from methuselah import deeds

        if verb in STATIVE or (verb not in BODILY and not first_person) or QUESTION.match(self.bare):
            return None
        if re.match(r"^(?:sit|stand|lie|eat|taste|write|draw|sleep|look|walk|run|buy|order|pay|pick|sign|start|finish|read|check|see|show|take|carry)\b", t) and (
                verb not in BODILY or re.fullmatch(r"(?:sit|stand|lie|eat|carry|taste)(?: down| here| still| there| for .*| with .*| quietly.*| noodles?.*| something.*| food.*| breakfast| lunch| dinner)?", t)):
            return None
        if self.offer(t, None, 0.6)[1]:
            return None
        p, marked = self.find_person(rest)
        thing = deeds.find_thing(self.g.eng, rest) if rest else None
        gone = deeds.names_missing_thing(self.g.eng, rest) if not p and rest else None
        if gone and (verb in BODILY or first_person):
            return self.fail(f"There is no {gone} here.")
        if verb not in BODILY and not p and not thing:
            return None
        if verb.endswith("ed") and verb not in ("need", "shed", "feed"):
            return None
        return self.do("deed", kind="odd", verb=verb, phrase=self.second(f"{verb} {marked}".strip()), **({"ref": p["ref"]} if p else {}), **({"thing": rest} if thing and not p else {}))

    def second(self, text: str) -> str:
        """'my own words about me' as the game would tell them back."""
        for a, b in (("myself", "yourself"), ("my", "your"), ("me", "you"), ("i'm", "you're"), ("i", "you")):
            text = re.sub(rf"\b{a}\b", b, text)
        return text

    def low_label(self, p: dict[str, Any]) -> str:
        return p["label"] if p["met"] else p["label"][:1].lower() + p["label"][1:]

    def lying_about(self) -> list[str]:
        from methuselah.improvise import _seed_world_objects

        here = self.s["place"]["id"]
        return [str(o["label"]) for _s, o in sorted(_seed_world_objects(self.g.eng.conn).items()) if o["holder_id"] == here and not o.get("requires_fact")][:3] or ["stool", "lamp"]

    def who(self, why: str, kind: str, verb: str, phrase: str, **extra: str) -> dict[str, Any]:
        """Ask which of the people here is meant. A blow meant for one person is never offered on another."""
        named = why.startswith("I do not see") and not re.search(ROLE, why)
        if named and self.s["people"]:
            return self.fail(why, [])
        if not self.s["people"]:
            return self.fail("There is nobody here to do that to.", [self.go_choice(p) for p in self.s["place"]["exits"]])
        return self.fail(why, [{"text": upper(f"{verb} {self.low_label(p)}"), "cmd": {"do": "deed", "kind": kind, "verb": verb, "ref": p["ref"], "phrase": phrase, **extra}}
                               for p in self.s["people"]])

    def r_ask(self, t: str) -> dict[str, Any] | None:
        m = re.match(r"^(ask|tell|talk|speak|chat|greet|say hello|say hi|hello|hi|hey|good morning|good evening|thank|thanks|joke|comfort|sit with|sit quietly|"
                     r"invite|insult|question|say)\b(.*)$", t)
        if not m:
            return None
        verb, rest = m.group(1), m.group(2).strip(" ,")
        if verb == "tell" and rest.startswith("me "):
            return self._speak(self.raw)
        rest = re.sub(r"^(?:to|with)\s+", "", rest)
        if verb == "question":
            one, _ = self.offer(t, ("action",), 0.6)
            if one:
                return self.do("offer", key=one["key"])
        if verb == "say":
            said = re.sub(r"^\s*say\s+", "", self.raw, flags=re.IGNORECASE)
            to = re.search(r"\s+to\s+([\w' ]+)$", said)
            if to:
                p, _ = self.person(to.group(1))
                if p:
                    return self.talk(p, said[: to.start()])
            return self._speak(said)
        if verb == "joke" or t.startswith(("tell a joke", "make a joke")):
            p = self.split_person(rest)[0] or self.partner()
            return self.talk(p, "", "joke") if p else self.no_one("", [])
        p, tail = self.split_person(rest)
        if p is None:
            now = self.partner()
            name = re.split(r"\b(?:about|if|whether|that|what|where|how|for|to|who|when|why)\b", rest)[0].strip()
            first = re.sub(r"^(?:the|a) ", "", rest).split(" ")[0]
            if self.met(first) and (away := self.absent(first)):
                return away
            odd_name = verb == "tell" and first and first not in TELLS and not re.match(r"^(?:the|a) (?!\w+(?:-\w+)? (?:man|woman|person|one|girl|boy|guy|clerk|cook)\b)", rest)
            if odd_name and name:
                one, many = self.person(first)
                if one is None:
                    return self.no_one(re.sub(r"^((?:the|a) \S+ \S+|\S+).*$", r"\1", rest), many)
            if name and name not in ("me",) and not (now and verb in ("tell", "say")):
                one, many = self.person(name)
                if one is None and (many or verb in ("ask", "talk", "speak", "chat", "greet", "insult", "comfort", "invite", "tell")):
                    topic = rest[len(name):].strip()
                    return self.no_one(name, many, self.topic(topic) if topic else "hello")
                p, tail = one or now, rest[len(name):].strip()
            else:
                p, tail = now, rest
        if p is None:
            p = self.welcoming()
        if p is None:
            return self.no_one("", [])
        acts = {"comfort": "comfort", "sit with": "sit_quietly", "sit quietly": "sit_quietly", "invite": "invite", "insult": "insult"}
        if verb in acts:
            return self.talk(p, self._tail_raw(tail), acts[verb])
        if verb in ("greet", "say hello", "say hi", "hello", "hi", "hey", "good morning", "good evening", "thank", "thanks"):
            return self.talk(p, self._tail_raw(tail) if len(tail) > 3 else ("Thank you." if verb.startswith("thank") else "hello"))
        if verb == "tell":
            if re.match(r"^(?:a |the )?joke", tail):
                return self.talk(p, "", "joke")
            note = self.note(tail)
            if note:
                return self.do("tell", ref=p["ref"], note=note)
            body = re.sub(r"^(?:that|about)\s+", "", self._tail_raw(tail))
            fib = self.claim(p, body)
            if fib:
                return fib
            return self.talk(p, body, "tell") if body else self.fail(f"What do you want to tell {p['label']}?", [])
        if not tail:
            return self.talk(p, "hello")
        return self.talk(p, self.topic(tail), "ask")

    def note(self, tail: str) -> str | None:
        ask = words_of(re.sub(r"^(?:that|about)\s+", "", tail))
        if len(ask) < 2:
            return None
        best = max(((_score(ask, n["text"]), n["id"]) for n in self.s["notes"]), default=(0, ""))
        return best[1] if best[0] >= 0.75 else None

    def topic(self, tail: str) -> str:
        m = re.match(r"^about\s+((?:the |a |any |some )?(.+))$", tail)
        if m:
            key = m.group(2).strip()
            for label, ask, _ in voice.ASK_ALWAYS:
                if key == label.lower():
                    return ask
            return TOPICS.get(key) or TOPICS.get(key.rstrip("s")) or f"tell me about {self._tail_raw(m.group(1))}"
        if re.match(r"^who (?:s?he|they) (?:is|are)$", tail):
            return "who are you?"
        m = re.match(r"^for\s+(.+)$", tail)
        if m:
            key = re.sub(r"^(?:a|some|any)\s+", "", m.group(1))
            return TOPICS.get(key) or f"can I get {self._tail_raw(m.group(1))}?"
        body = self._tail_raw(re.sub(r"^(?:if|whether)\s+", "", tail))
        body = re.sub(r"^(why|what|how|where|when|who)\s+(?:he|she|they)(?:'s| is| are)\b", r"\1 are you", body, flags=re.IGNORECASE)
        body = re.sub(r"\b(?:he|she|they)\b", "you", body, count=1, flags=re.IGNORECASE)
        return body if body.endswith("?") else body + "?"

    def _tail_raw(self, tail: str) -> str:
        """The end of what was typed, in the player's own capitals."""
        if tail and self.bare.endswith(tail):
            stop = len(self.raw.rstrip(" .!?"))
            return re.sub(r"\s+", " ", self.raw)[stop - len(tail): stop] if "  " not in self.raw else tail
        return tail

    def r_promise(self, t: str) -> dict[str, Any] | None:
        m = re.match(r"^promise\s+(.+)$", t)
        if not m:
            return None
        p, tail = self.split_person(m.group(1))
        p = p or self.partner()
        tail = re.sub(r"^(?:to|that|i will|i'll)\s+", "", tail)
        due = None
        d = re.search(r"(?<!\bstop)(?<!\bdrop)(?<!\bcome)\s+(?:by|before|at)\s+(tomorrow.*|\d{1,2}(?::\d\d)?\s*(?:am|pm)?|noon|midnight|tonight)$", tail)
        if d:
            due = clock_in(d.group(1))
            if due and not re.search(r"\b(?:meet|be|come|return|back)\b", tail):
                tail = tail[: d.start()]
        at = self.low.find(tail)
        words = self.raw[at: at + len(tail)] if at >= 0 and len(self.raw) == len(self.low) else tail
        more = {"text": words, **({"due": due} if due else {})}
        if p is None and self.s["people"]:
            return self.fail("Promise that to whom?", [{"text": x["label"], "cmd": {"do": "promise", "ref": x["ref"], **more}} for x in self.s["people"]])
        return self.do("promise", ref=p["ref"], **more) if p else self.fail("There is nobody here to promise it to.", [])

    def r_pay(self, t: str) -> dict[str, Any] | None:
        m = re.match(r"^(?:pay|give|lend|tip|hand)\b\s*(.*)$", t)
        if not m:
            m2 = re.match(r"^(?:rent|book|get|buy)\b.*\b(?:bunk|bed|pod|nights?)\b", t)
            if not m2:
                return None
            rest = t
        else:
            rest = m.group(1)
        if re.search(r"\b(?:bunk|nights?|rent|pod|lodging|bed)\b", rest):
            o = next((x for x in self.s["offers"] if x["kind"] == "lodging"), None)
            if o is None:
                b = self.s["me"]["bunk"]
                if b["here"]:
                    return self.fail("Nobody is here to take the money just now.", [{"text": "Wait an hour", "cmd": {"do": "wait", "for": "1h"}}])
                return self.fail(f"You pay for your bunk at {b['place']}.", [{"text": f"Go to {b['place']}", "cmd": {"do": "move", "place": b["place_id"]}}])
            n = re.search(r"\b(\d+|" + "|".join(k for k in NUM if k != "half") + r")\b(?= nights?| more)", rest)
            nights = (int(n.group(1)) if n.group(1).isdigit() else int(NUM[n.group(1)])) if n else 1
            return self.do("offer", key=o["key"], nights=max(1, nights))
        if re.search(r"\bparcel|package\b", rest):
            return self.do("deliver")
        n = re.search(r"\b(\d+)\b(?:\s*scrip)?", rest)
        if not n:
            one, many = self.offer(rest)
            if one and one["cost"]:
                return self.do("offer", key=one["key"])
            return self.fail("Pay whom, and how much? For example: give her 10 scrip.", [self.offer_choice(o) for o in many if o["cost"]] or None)
        reason = re.search(r"\bfor\s+(.+)$", rest)
        name = re.sub(r"\b(?:for\s+.+|scrip|to|\d+)\b", " ", rest).strip()
        p, many = self.person(name) if name else (self.partner(), [])
        if p is None:
            return self.no_one(name, many)
        return self.do("pay", ref=p["ref"], amount=int(n.group(1)), **({"for": self._tail_raw(reason.group(1))} if reason else {}))

    def r_deliver(self, t: str) -> dict[str, Any] | None:
        if not re.match(r"^(?:deliver|hand over|drop off|drop)\b", t):
            return None
        here = self.s["place"]["id"]
        jobs = [j for j in self.s["jobs"] if j["kind"] == "delivery"]
        if any(j["to_id"] == here for j in jobs):
            return self.do("deliver")
        if jobs and jobs[0]["to_id"]:
            return self.fail(f"It goes to {jobs[0]['to']}.", [{"text": f"Go to {jobs[0]['to']}", "cmd": {"do": "move", "place": jobs[0]["to_id"]}}])
        one, _ = self.offer("parcel delivery", ("work",), 0.4)
        return self.do("offer", key=one["key"]) if one else self.fail("You have nothing to deliver.")

    def r_quit(self, t: str) -> dict[str, Any] | None:
        if re.match(r"^(?:quit|resign|give up|leave (?:my |the )?(?:shift|job|work)|stop work|walk off|clock off|finish early)\b", t):
            return self.do("quit") if self.s["jobs"] else self.fail("You have no job to give up.")
        return None

    def r_go(self, t: str) -> dict[str, Any] | None:
        m = re.match(r"^(?:go|walk|head|travel|run|move|return|visit|get to|take me|leave for|come|make my way|enter|follow the way)\b\s*(.*)$", t)
        if m:
            dest = re.sub(r"^(?:on |over |back |down |up |across )*(?:to |into |for |toward |towards )?", "", m.group(1)).strip()
            if not dest or dest in ("out", "outside", "somewhere", "away"):
                return self.fail("Where to?", [self.go_choice(p) for p in self.s["place"]["exits"]])
            both = re.match(r"^(.+?)(?:,? and then |,? then |,? and |; ?|, )(.+)$", dest)
            if both and (first := self.place(both.group(1))[0]) and not self.place(both.group(2))[0]:
                at = self.low.rfind(both.group(2))
                rest = self.raw[at:] if at >= 0 and len(self.raw) == len(self.low) else both.group(2)
                return {"cmd": self.parse_rest(rest)} if first == self.s["place"]["id"] else self.do("move", place=first, then=rest)
            pid, many = self.place(dest)
            if pid:
                return self.do("move", place=pid)
            p, _ = self.person(dest)
            if p:
                return self.talk(p, "hello")
            if many:
                return self.fail("Which one?", [self.go_choice(x) for x in many])
            return self.fail(f"I do not know a place called \u201c{dest}\u201d.", self._near_places(dest))
        if re.fullmatch(r"(?:leave|exit|go out|home)", t):
            if t == "home":
                return self.do("move", place=self.s["me"]["bunk"]["place_id"])
            return self.fail("Where to?", [self.go_choice(p) for p in self.s["place"]["exits"]])
        return None

    def parse_rest(self, rest: str) -> dict[str, Any]:
        """The second half of 'go there and do that', when the player is there already."""
        return {"do": "say", "text": rest, "echo": False}

    def _near_places(self, dest: str) -> list[dict[str, Any]]:
        rows = sorted((p for p in self.places() if p["id"] != self.s["place"]["id"]),
                      key=lambda p: (-difflib.SequenceMatcher(None, dest, p["name"].lower()).ratio(), p["walk"] or 0))
        return [self.go_choice(p) for p in rows[:4]]

    def r_study(self, t: str) -> dict[str, Any] | None:
        m = re.match(r"^(?:sit|take|do|start|have|go to|attend|begin|study for|practi[sc]e)\b.*\b(exam|test|drills?|lesson|class|course)\b", t)
        if not m:
            return None
        word = {"test": "exam", "drills": "drill", "class": "lesson"}.get(m.group(1), m.group(1))
        pool = [o for o in self.s["offers"] if o["kind"] in ("course", "teacher") and (word in o["title"].lower() or word in ("course", "lesson"))]
        if len(pool) == 1:
            return self.do("offer", key=pool[0]["key"])
        if pool:
            return self.fail("Which one?", [self.offer_choice(o) for o in pool])
        return self.fail(f"There is no {word} for you here.", [{"text": "See courses and teachers", "open": "work"}])

    def training(self, t: str) -> dict[str, Any] | None:
        """Certificates and trades: signing up, planning, and how long it takes."""
        w = None
        about = re.sub(r"\b(?:skills?|queue|plan|train(?:ing)?|learn|study|enrol+|sign|register|set|cert(?:ificate)?s?|course|class|lessons?|hours?|steps?|shifts?|many|much|long|how|reach|get|"
                       r"novice|hand|competent|seasoned|expert|master|pay|fee|do|does|will|would|take|takes|become|being|i'm|then|first|there|which)\b", " ", t)
        ask = words_of(re.sub(r"[^a-z' -]", " ", about))

        def fits(name: str) -> bool:
            return any(_score([x], name) >= 0.8 for x in ask if len(x) > 3)

        ranks = "|".join(view.RANK_WORDS[1:])
        if re.search(r"\b(?:how (?:many|long|much)|hours|steps?|xp|shifts?)\b", t) and re.search(rf"\b(?:{ranks}|next (?:rank|step|level))\b", t):
            w = view.work_view(self.g.eng)
            trades = [s for s in w["skills"] if fits(s["name"])] or [s for s in w["skills"] if s["name"] in {x["skill"] for x in w["teachers"] if fits(x["skill"])}]
            ids = view.trades(self.g.eng)
            named = [n for n in ids if fits(n)] or [s["name"] for s in trades] or [s["name"] for s in w["skills"][:1]]
            goal = [r for r in view.RANK_WORDS[1:] if re.search(rf"\b{r}\b", t)]
            ladder = f"The steps are {', '.join(view.RANK_WORDS[:-1])} and {view.RANK_WORDS[-1]}."
            if not named:
                return self.do("note", text=f"{ladder} Which trade do you mean? Your own are on the Work page.")
            return self.do("note", text=" ".join([ladder, *(view.hours_to(self.g.eng, ids[n], n, goal) for n in named[:2])]))
        if re.match(r"^(?:enrol+|sign (?:me )?up|register|apply|pay)\b.*\b(?:course|cert(?:ificate|ification)?|drills?|exam|licen[cs]e|ticket|stamp|check)\b", t):
            here = [o for o in self.s["offers"] if o["kind"] == "course" and fits(o["title"])]
            if len(here) == 1:
                return self.do("offer", key=here[0]["key"])
            if here:
                return self.fail("Which one?", [self.offer_choice(o) for o in here])
            w = view.work_view(self.g.eng)
            away = [c for c in w["courses"] if fits(c["name"]) and not c["held"]]
            if away:
                c = away[0]
                if c["place_id"] == self.s["place"]["id"]:
                    return self.fail(f"You are already signed up for the {c['name']}." if c["enrolled"] else f"You cannot sign up for the {c['name']} just now.", [{"text": "See courses and teachers", "open": "work"}])
                return self.fail(f"You sign up for the {c['name']} at {c['place']}. It costs {c['price']} scrip.", [{"text": f"Go to {c['place']}", "cmd": {"do": "move", "place": c["place_id"]}}])
        if re.search(r"\b(?:queue|plan)\b", t) and re.search(r"\b(?:skills?|train\w*|learn\w*|study|cert\w*|course|career)\b", t):
            w = view.work_view(self.g.eng)
            bits, go = [], []
            for c in w["courses"]:
                if fits(c["name"]) and not c["held"]:
                    bits.append(f"{c['name']}: {c['price']} scrip, {count(c['drills'], 'drill day')} of {c['drill_hours']} hours, one a day, then an exam of {minutes(c['exam'])}, at {c['place']}.")
                    go.append((c["place"], c["place_id"]))
            for x in w["teachers"]:
                if fits(x["skill"]):
                    bits.append(f"{x['skill']}: {x['who']} teaches it at {x['place']}, for about {x['fee']} scrip.")
                    go.append((x["place"], x["place_id"]))
            for n, sid in view.trades(self.g.eng).items():
                if fits(n):
                    bits.append(view.hours_to(self.g.eng, sid, n, [r for r in view.RANK_WORDS[1:] if re.search(rf"\b{r}\b", t)]))
            here = self.s["place"]["id"]
            return self.fail("Nothing trains while you are away from it, so there is no queue: one drill, lesson or shift at a time. " + " ".join(bits),
                             [{"text": "See courses and teachers", "open": "work"}, *({"text": f"Go to {n}", "cmd": {"do": "move", "place": p}} for n, p in dict(go).items() if p != here)])
        return None

    def r_work(self, t: str) -> dict[str, Any] | None:
        if not re.match(r"^(?:work|start work|get to work|take|accept|do the|sign up|sign on|apply|pick up|start)\b", t) or re.match(r"^i work\b", self.bare):
            return None
        jobs = ("work", "ship")
        if self.s.get("shift") and re.fullmatch(r"(?:work|start work|get to work|keep working|work my shift)", t):
            return self.do("wait", **{"for": "shift"})
        ask = re.sub(r"^(?:work|start work|get to work|take|accept|do the|sign up|sign on|apply|pick up|start)\b(?: for| as| on| to)?", "", t).strip()
        one, many = self.offer(ask, jobs, 0.5)
        if one is None and ask:
            one, more = self.offer(ask, None, 0.6)
            many = many or more
        if one:
            return self.do("offer", key=one["key"])
        ok = [o for o in many if o["ok"]]
        if len(ok) == 1 and ask:
            return self.do("offer", key=ok[0]["key"])
        if ok:
            return self.fail("Which one?", [self.offer_choice(o) for o in ok])
        away = self.job_elsewhere(ask)
        if away:
            return away
        if t.startswith(("take", "start", "do the", "pick up")) and ask:
            return self.fail(f"I do not see \u201c{ask}\u201d here.")
        return self.fail("There is no work going here.", [{"text": "See all open work", "open": "work"}, *self._near_places("hiring hall")[:1]])

    def job_elsewhere(self, ask: str) -> dict[str, Any] | None:
        """A job on the open list that is taken at another place."""
        words = [w for w in words_of(ask) if w not in ("job", "work", "shift")]
        if not words:
            return None
        rows = [(_score(words, j["title"]), j) for j in view.work_view(self.g.eng)["jobs"] if not j["here"]]
        best = max(rows, key=lambda x: x[0], default=(0, None))
        if best[0] < 0.6 or best[1] is None:
            return None
        j = best[1]
        why = f" {j['why']}" if j["why"] else ""
        return self.fail(f"{j['title']} is taken on at {j['place']}.{why}", [{"text": f"Go to {j['place']}", "cmd": {"do": "move", "place": j["place_id"]}}])

    def r_buy(self, t: str) -> dict[str, Any] | None:
        m = re.match(r"^(?:buy|order|eat|have|drink|get|purchase|grab)\b\s*(.*)$", t)
        if not m:
            return None
        ask = re.sub(r"^(?:some|a|an|the|bowl of|something to)\s+", "", m.group(1)).strip()
        food = ("food",) if t.startswith(("eat", "drink", "have")) or ask in ("food", "eat", "breakfast", "lunch", "dinner", "meal", "bite", "a bite", "") else None
        one, many = self.offer("" if food and ask in ("food", "eat", "breakfast", "lunch", "dinner", "meal", "bite", "a bite", "") else ask, food, 0.5)
        if one:
            return self.do("offer", key=one["key"])
        if many:
            return self.fail("Which one?", [self.offer_choice(o) for o in many])
        if food and self.s["place"]["id"] != "wanjiru-counter":
            return self.fail("There is nothing to eat here. Wanjiru's Counter sells noodles and tea.",
                             [self.go_choice(p) for p in self.places() if p["id"] == "wanjiru-counter"])
        return self.fail(f"Nobody here sells \u201c{ask}\u201d." if ask else "There is nothing to buy here.")

    def r_do(self, t: str) -> dict[str, Any] | None:
        """Anything else on offer in the room, by its own words."""
        p, tail = self.split_person(t)
        if p and (tail or t in (p["label"].lower(), str(p.get("name") or "").lower().split(" ")[0])):
            if "," in self.raw or not tail or QUESTION.match(tail):
                return self.talk(p, self._tail_raw(tail) if tail else "hello")
        if QUESTION.match(self.bare) and self.s["people"]:
            return None
        if re.match(r"^i (\w+)", self.bare) and self.bare.split()[1] in STATIVE - {"want", "need", "take", "get"}:
            return None  # something about themselves, and so something said
        pid, _ = self.place(t)
        if pid and _score(words_of(t), " ".join(x["name"] for x in self.places() if x["id"] == pid) + " " + " ".join(PLACE_WORDS)) >= 0.99:
            return self.do("move", place=pid)
        one, many = self.offer(t, None, 0.6)
        if one and words_of(t):
            return self.do("offer", key=one["key"])
        if len(many) > 1 and words_of(t) and len(many) < 6:
            return self.fail("Which one?", [self.offer_choice(o) for o in many])
        return None

    def _speak(self, said: str) -> dict[str, Any]:
        p = self.partner()
        if p is None:
            p = self.welcoming()
        if p is None:
            return self.no_one("", self.s["people"], said)
        return self.spoken(p, said)

    def spoken(self, p: dict[str, Any], said: str, answering: bool = False) -> dict[str, Any]:
        """Words said to somebody: a threat and an insult are heard as what they are."""
        low = said.lower().replace("\u2019", "'")
        if THREAT.search(low):
            return self.do("deed", kind="threaten", verb="threaten", ref=p["ref"])
        if re.search(r"\byou(?:'re| are)? (?:(?:a|an|such|all|really|so|just|nothing but|the|worst|biggest|most) )*(?:idiots?|stupid|liars?|cowards?|useless|fools?|pathetic|ugly|cheats?|thie(?:f|ves)|"
                     r"rats?|scum|morons?|worthless|disgusting|crooks?|joke|bastards?|bitch|arsehole|asshole|dumb)\b|\b(?:fuck|screw|piss) (?:you|off)\b|\bshut up\b|\bgo to hell\b", low):
            return self.talk(p, said, "insult")
        return (None if answering else self.claim(p, said)) or self.talk(p, said)

    def r_rest(self, t: str) -> dict[str, Any]:
        now = next((p for p in self.s["people"] if p["ref"] == self.g.partner), None)
        if now and (self.g.awaiting or QUESTION.match(self.bare) or self.raw.endswith("?") or re.match(r"^(?:i|you|my|your|it|that|we)\b", self.bare)
                    or len(self.bare.split()) > 2):
            return self.talk(now, self.raw) if self.raw.endswith("?") else self.spoken(now, self.raw, bool(self.g.awaiting))
        if QUESTION.match(self.bare) or self.raw.endswith("?"):
            p = self.partner()
            if p:
                return self.talk(p, self.raw)
            best = self.welcoming()
            if best:
                return self.talk(best, self.raw)
            return self.fail("There is nobody here to ask.", [self.go_choice(p) for p in self.s["place"]["exits"]])
        away = self.job_elsewhere(t)
        if away and not re.match(r"^(?:i|you|my|your)\b", self.bare):
            return away
        if re.match(r"^(?:i|you|my|your|we)\b", self.bare) and len(self.bare.split()) > 1:
            return self._speak(self.raw)
        near = self.nearest()
        return self.fail(f"I did not understand \u201c{self.raw}\u201d." + (" Did you mean one of these?" if near[0].get("cmd") else ""), near)


def pick(text: str, options: list[dict[str, Any]]) -> dict[str, Any] | None:
    """An answer to 'Which one?': a number, or words that fit only one of the choices."""
    low = text.strip().lower().rstrip(".!")
    if low.isdigit() and 1 <= int(low) <= len(options):
        return {"cmd": options[int(low) - 1]["cmd"]}
    ask = [w for w in words_of(low) if w not in ("one", "talk", "ask", "go")]
    if not ask or len(ask) > 5:
        return None
    fits = [o for o in options if set(ask) <= set(words_of(o["text"]))]
    return {"cmd": fits[0]["cmd"]} if len(fits) == 1 else None


def parse(text: str, game: Game) -> dict[str, Any]:
    return Parser(text, game).parse()
