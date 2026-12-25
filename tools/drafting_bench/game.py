"""One session of the drafting bench: ten callers, about ten years, one yard.

The game asks through choose(prompt, options, step) and speaks through say(text), so a person at a
terminal and the bots in prove.py play the same thing.
"""
import random
from collections import Counter
from dataclasses import replace

from model import (DESIGNS, away, HOUR, JET, MARGINS, MODULES, SHIFT, STOCK, TEST, THRUSTER, UPKEEP, EXHAUST, World,
                   build_cost, core, decide, draw, guess, heat_matters, rivals, width, yearly, Offer)
from parts import PARTS, SOURCE

START, KEEP, FLOOR = 40_000, 6_000, -25_000     # G cash, what the bench costs between callers, how far Ines goes
DRAW = dict(core=11_000, block=5_500, frame=5_500)     # G 40, 20 and 20 shifts at the drawing table
HEAT_WORDS = dict(cool="cool", middle="middling", hot="hot")
NUMBER = {1: "one core", 2: "two cores"}
MEND_WORDS = dict(opens="opens", sealed="sealed")


def f(x):
    """A figure somebody would say out loud."""
    x = abs(x)
    return f"{round(x, -2):,.0f}" if x >= 1_000 else f"{round(x, -1):,.0f}" if x >= 100 else f"{x:,.0f}"


def words(design):
    return f"{HEAT_WORDS[design[0]]}, {NUMBER[design[1]]}, {MEND_WORDS[design[2]]}"


# who calls, where they live, what they say first; one opening for each visit
CALLERS = dict(
    boat=("Halima Sow", "family boat Slow Tuesday", {
        "thruster": "We push ice down from the Roads, my husband and I and four children. The old thruster has "
                    "died on us twice this year.",
        "cooler": "The galley cooler went in the night and we threw out a year of my mother's peppers. I want one I can forget."}),
    fleet=("Tomasz Wilk", "buys for the Mars freighters", {
        "thruster": "Two for one ship. They dock with them and hold station, nothing grand. I answer to a board, and the "
                    "board answers to nobody."}),
    rock=("Lupe Ferrand", "a household in the Hungarias", {
        "thruster": "Eleven of us on a dry rock. The thruster is for the boat that fetches everything. A leak here is "
                    "treated like arson, so think before you say steam.",
        "cooler": "The bean hall is full of lamps and the lamps are full of heat. I need it carried outside."}),
    clinic=("Emre Aydin", "runs the clinic at North Berths", {
        "cooler": "It keeps the blood and the vaccines cold. It runs every hour there is."}),
    claim=("Suong Pham", "prospector, works alone", {
        "cooler": "My drill cooks itself after an hour. Whatever you build, I am the one who drags it from rock to rock."}))
SECOND = dict(boat="Different boat this time, a cousin's. Same people paying, same hands.",
              fleet="Another ship, another run. Same crews, same board.",
              rock="Same rock, new trouble.", clinic="We are opening a second cold room, across the docks.",
              claim="New claim, further out. Same me.")
TOPICS = dict(run="How do you run it?", stop="What does it cost you the day it stops?",
              hands="Who mends it?", box="How big a bill could you stand, all at once?")


def answer(use, topic):
    k, m = use.kind, use.module
    if topic == "run":
        text = f"About {f(use.hours)} hours a year." if k != "clinic" else "All of them. 8,760 hours a year."
        if m == "thruster":
            text += f" Water is {f(use.water)} a tonne where we fill up."
            if k == "boat":
                text += f" Push matters: a day longer on the way is {f(use.day)} gone."
        if use.weight:
            text += f" I haul it about {use.weight / 1_126:.0f} times a year, and a tonne costs {f(use.weight)} a year to haul."
        elif m == "cooler":
            text += " It stands on a floor. Weigh what you like."
        return text
    if topic == "stop":
        text = {"boat": f"Dead in the Roads, waiting for a tug: {f(use.strand)}.",
                "fleet": f"We hire a tug: {f(use.strand)}.",
                "rock": f"{'A neighbour can come over' if use.strand < 60 * SHIFT else 'Nobody comes. We hire a ship'}: {f(use.strand)}.",
                "clinic": f"{'We carry it all to the other cold room' if use.strand < 60 * SHIFT else 'The stock spoils, all of it'}: {f(use.strand)}.",
                "claim": f"{'My neighbour lends me his' if use.strand < 60 * SHIFT else 'I lose the season'}: {f(use.strand)}."}[k]
        return text + f" If it only went to half, {f(use.limp)}."
    if topic == "hands":
        text = ("We do. Somebody here is good with a wrench." if use.able else
                f"Nobody here. Getting somebody in is {f(use.away_unable)} a time.")
        text += f" If it is sealed and has to go back to the maker, {f(use.away_sealed)} a time."
        return text + (f" Our own hours are worth {f(use.hour)} each." if k == "fleet" else "")
    if use.cash > 300 * SHIFT:
        return "Any bill you like. Money is not the trouble here."
    return f"{'The board looks at any single bill over' if k == 'fleet' else 'There is a box, and in the box there is'} {f(use.cash)}."


LINES = dict(price="paying the maker", water="water", days="days lost to a weak push", weight="hauling the weight",
             cores="new cores", hands="looking after it", stops="breakdowns, averaged out")

NEEDS = dict(water={"run"}, days={"run"}, weight={"run"}, cores={"run"}, stops={"run", "stop"}, hands={"hands"})


class Over(Exception):
    """The caller has stopped playing."""


class Game:
    def __init__(self, seed, choose, say):
        self.rng, self.choose, self._say, self.seed = random.Random(seed), choose, say, seed
        r = self.rng
        self.cash, self.world, self.year = START, World(), 2181 + r.random() * .5
        self.life = {m: r.uniform(.8, 1.25) for m in ("cool", "middle", "hot")}        # what is so, and nobody knows
        self.slow = {m: r.uniform(.75, 1.7) for m in MODULES}
        self.lean = {k: r.uniform(-1, 1) for k in ("cool", "middle", "hot", *MODULES)}
        self.drawn = {("core", "middle"), ("block", "opens"), ("frame", 1)}
        self.made, self.sets = Counter(), Counter()            # by core and by module; by whole design
        self.trust, self.notes, self.past, self.sold = Counter(), {}, {}, []
        self.wins = self.visits = self.sent = 0
        self.offered = False
        first = ["fleet", "rock", "clinic", "claim"]
        r.shuffle(first)
        second = ["boat"] + first
        while second[0] == first[-1]:
            r.shuffle(second)
        self.order = ["boat"] + first + second
        shocks = ["water", "plate", "recall"]
        r.shuffle(shocks)
        self.shocks = dict(zip((2, 5, 8), shocks))
        self.until = {}

    def say(self, text="", who=None):
        self._say(f"{who}: “{text}”" if who else text)

    # ---- what the yard believes
    def core_life(self, module, heat):
        return guess(module.life[heat] * self.life[heat], self.lean[heat], self.made[heat])

    def cost(self, module, design):
        """True cost, and the yard's range for it."""
        def at(slow):
            return build_cost(module, design, self.world, self.made[module.name], slow)
        lo, hi = guess(self.slow[module.name], self.lean[module.name], self.made[module.name])
        return at(self.slow[module.name]), at(lo), at(hi)

    def drawing(self, design):
        """What still has to be drawn. A core or a valve block drawn once does for either machine."""
        need = [("core", design[0]), ("block", design[2]), ("frame", design[1])]
        return [n for n in need if n not in self.drawn]

    def plate(self):
        return PARTS['plate'] * self.world.plate

    def offer(self, module, design, margin):
        _, lo, hi = self.cost(module, design)
        return Offer("you", design, round(round((lo + hi) / 2, -2) * (1 + margin), -2), self.core_life(module, design[0])[0])

    # ---- the session
    def play(self):
        self.say("You have a yard on Ceres, five people and yourself, and 40,000 scrip put by for the drafting bench. Repairs pay "
                 "the wages. The bench has to pay for itself: "
                 f"it costs {KEEP:,} between callers, and Ines shuts it at {-FLOOR:,} under.")
        self.say("On it stands one steam thruster: middling heat, one core, and it opens with a wrench. Vary it, or put the same core and valves into a cooler. Ten callers "
                 "are coming, over about ten years. Down the dock Kipevu sells one much like it, and Halloran-Reyes leases a sealed one.")
        self.say(f"(Part prices are still being settled and may change: {SOURCE}.)")
        try:
            for i, kind in enumerate(self.order):
                self.visits = i + 1
                self.year += self.rng.uniform(.6, 1.1) if i else 0
                self.news(i)
                self.visit(kind, again=i > 4)
                self.cash -= KEEP
                if self.cash < FLOOR:
                    self.say(f"We are {f(self.cash)} under and I said {f(FLOOR)}. The bench goes back to being a table.", "Ines, who keeps the books")
                    break
        finally:
            self.end()

    def news(self, i):
        self.say()
        w = self.world
        for what, end in list(self.until.items()):
            if end == i:
                del self.until[what]
                w = replace(w, **{what: getattr(World(), what)})
                self.say(dict(water="Water is back to 16 a tonne on Ceres.", plate=f"Plate is back to {PARTS['plate']:,} a tonne.",
                              recall="Kipevu has put its cores right.")[what])
        what = self.shocks.get(i)
        if what:
            self.until[what] = i + 3
            w = replace(w, **{what: dict(water=240, plate=5, recall=True)[what]})
            self.say(dict(water="The main shaft at the ice works has flooded and frozen. Water on Ceres goes from 16 to 240 a tonne.",
                          plate="The plate mill is shut. Plate costs five times what it did, for everybody.",
                          recall="Kipevu's cores are cracking. Theirs break down three times as often, and people know it.")[what])
        self.world = w
        ours_ = [(n, d) for d, n in self.sets.items() if n]
        if not w.copied and self.wins >= 2 and i >= 3:
            _, (name, d) = max(ours_, key=lambda x: (x[0], x[1][1] != STOCK))
            if d != STOCK:
                self.world = replace(self.world, copied=(name, d))
                price = build_cost(MODULES[name], d, self.world, 500) * 1.12
                self.say(f"We took your {name} apart. It is good, so we are making it: {words(d)}, at {f(price)}. We chain "
                         "ours open on the counter. Come and copy something back.", "Faraji Mbugua, of Kipevu")
        elif not self.offered and self.wins >= 3 and i >= 5:
            self.licence(max(ours_, key=lambda x: (x[0], x[1][1] != STOCK))[1])

    def licence(self, thing):
        self.offered = True
        name, d = thing
        self.say(f"Your {name}, {words(d)}. We would like to make it under our own name, and seal it. It would be on sale "
                 "against you by morning.", "Colm Devlin, of Halloran-Reyes")
        pick = self.choose("What do you tell them?", [("lump", "Yes, for 20,000 now."),
                                                    ("share", "Yes, for 6,000 before each caller from here on."),
                                                    ("no", "No.")], "licence")
        if pick != "no":
            self.world = replace(self.world, licensed=(name, d))
            self.cash += 20_000 if pick == "lump" else 0
            self.royalty = 6_000 if pick == "share" else 0
        self.say("Done, then." if pick != "no" else "Then we shall go on admiring it.", "Colm")

    royalty = 0

    def visit(self, kind, again):
        name, home, openings = CALLERS[kind]
        self.cash += self.royalty
        year = int(self.year)
        self.say(f"—— {year}. Caller {self.visits} of 10. Cash {'-' if self.cash < 0 else ''}{f(self.cash)}. "
                 f"Water {self.world.water}, plate {self.plate():,} a tonne ——")
        module = "cooler" if again and kind != "fleet" else next(iter(openings))
        use = draw(kind, self.rng, self.world, module)
        while self.visits == 1 and not any(self.sells(use, THRUSTER, d, .15, kind) for d in DESIGNS):
            use = draw(kind, self.rng, self.world, module)      # somebody can always be helped on the first day
        if again:
            before, known = self.notes[kind]
            use = replace(use, able=before.able, hour=before.hour, away_sealed=before.away_sealed, away_unable=before.away_unable,
                          cash=before.cash)
            known = known & {"hands", "box"}
            self.back(kind, name)
        else:
            known = set()
            self.say(f"{name}, {home}.")
        opening = SECOND[kind] if again else openings[module]
        if again and module != next(iter(openings)):
            opening += " " + openings[module]
        self.say(f"{opening} I can go to {f(use.budget)}{' each' if use.sets > 1 else ''}.", name)
        for t in TOPICS:
            if t in known:
                self.say(f"(You remember: {answer(use, t)})")
        for left in (2, 1) if again else (3, 2, 1):
            free = [(t, q) for t, q in TOPICS.items() if t not in known]
            if not free:
                break
            t = self.choose({3: "They have time for three questions.", 2: "They have time for two." if again else "Two more.", 1: "One more."}[left], free, ("ask", use, known))
            known.add(t)
            self.say(answer(use, t), name)
        self.notes[kind] = use, known
        self.draft(kind, name, use, known)

    def draft(self, kind, name, use, known):
        m = MODULES[use.module]
        while True:
            design = self.three(use, m, known)
            self.slip(use, m, design, known, name)
            opts = []
            for mg in MARGINS:
                o = self.offer(m, design, mg)
                year = sum(self.reckon(use, known, o)[0].values())
                opts.append((mg, f"Offer it at {f(o.price):8} (cost and {mg:3.0%}): {f(year)} a year to them"
                             + (", and more than they can pay" if o.price > use.budget else "")))
            pick = self.choose("What do you say? A number from the list, or a price of your own.", opts + [("again", "Draw it differently"),
                                                          ("send", "Say you have nothing for them, and send them down the dock")],
                               ("price", use, known, design))
            if isinstance(pick, tuple):                         # a price somebody typed
                pick = pick[0] / self.offer(m, design, 0).price - 1
            if pick != "again":
                break
        if pick == "send":
            self.sent += 1
            best, rows = decide(use, self.world, None)
            if best:
                self.trust[kind] += 1
                self.say(f"{self.whose(best)} will do me. Not many yards would say so, and I will remember it.", name)
            else:
                self.say(f"I have been. The day theirs stops it costs me {f(rows[0][5])}, and I have {f(use.cash)}." if rows[0][0] else
                         f"I have been. They want {f(rows[0][3].price)}. I will patch the old one.", name)
            self.past[kind] = (use, best and best[3], self.year, False, 0)
            return
        need = self.drawing(design)
        self.drawn |= set(need)
        self.cash -= sum(DRAW[n[0]] for n in need)
        offer = self.offer(m, design, pick)
        best, rows = decide(use, self.world, offer, self.trust[kind])
        won = bool(best and best[3] is offer)
        self.reason(name, use, rows, best, won)
        if won:
            cost = self.cost(m, design)[0]
            gain = use.sets * (offer.price - cost)
            self.cash += gain
            self.wins += 1
            self.made[design[0]] += use.sets
            self.made[m.name] += use.sets
            for what, who in ((design[0], "Nandi"), (m.name, "Ines")):
                n = self.made[what]
                if width(n) < width(n - use.sets):
                    self.say(f"That is {n} {what + ' cores' if who == 'Nandi' else what + 's'} now. I can guess closer next time." if n > 1 else
                             f"That is our first {what + ' core' if who == 'Nandi' else what}. I know a little more than I did.", who)
            self.sets[m.name, design] += use.sets
            self.sold.append((kind, design))
            self.say(f"It cost us {f(cost)} to build{' each' if use.sets > 1 else ''}. We are {f(gain)} "
                     f"{'up' if gain > 0 else 'down'} on it.", "Ines")
        else:
            self.advice(use, m, design, pick, kind)
        self.past[kind] = (use, best and best[3], self.year, won, offer.life)

    def three(self, use, m, known):
        pay = use.hour * (1 if use.able else 3) if "hands" in known else HOUR
        heat = "cool"
        if not heat_matters(use, self.world):
            self.say("Water is cheap where they go, so I will run it cool. It pushes hardest and lasts." if m is THRUSTER else
                     "Nobody has to carry it, so I will run it cool. It lasts.", "Nandi, at the furnace")
        if heat_matters(use, self.world):
            if m is THRUSTER:
                ask = ("How hot do I run it? Hot makes the water go further and eats cores. Cool pushes harder and lasts.")
                note = {h: f"{JET / EXHAUST[h]**2 * 3.6:.2f} t of water an hour" for h in EXHAUST}
            else:
                ask = "How hot do I run the panel? A hot one is small and light. A cool one lasts."
                note = {h: f"{m.tonnes[h]} t, {f(m.plate[h] * self.plate())} of plate" for h in EXHAUST}
            opts = []
            for h in EXHAUST:
                lo, hi = self.core_life(m, h)
                opts.append((h, f"{HEAT_WORDS[h].capitalize():9}{note[h]}; a core lasts {f(lo)} to {f(hi)} hours{self.owed('core', h)}"))
            heat = self.choose(f"Nandi, at the furnace: “{ask}”", opts, ("heat", use))
        cores = self.choose("Piet, on the frames: “One core or two? With two, one can die and they still get home.”",
                            [(1, "One" + self.owed("frame", 1)), (2, f"Two      {f(core() * TEST)} more{self.owed('frame', 2)}")], ("cores", use))
        mend = self.choose("Mirela, who gets the calls: “Can they get inside it? If it opens, somebody has to look after it. If it is "
                           "sealed, it comes back to us, and they pay for that too.”",
                           [("opens", f"It opens   {UPKEEP['opens']} hours of care a year, about {f(UPKEEP['opens'] * pay)} of somebody's time{self.owed('block', 'opens')}"),
                            ("sealed", f"Sealed     {UPKEEP['sealed']} hours, about {f(UPKEEP['sealed'] * (use.hour if 'hands' in known else HOUR))}{self.owed('block', 'sealed')}")], ("mend", use))
        return heat, cores, mend

    def owed(self, what, which):
        return "" if (what, which) in self.drawn else f"; {f(DRAW[what])} to draw, once"

    @staticmethod
    def reckon(use, known, offer):
        """What can be worked out about an offer from the questions somebody asked."""
        if "hands" not in known:
            use = replace(use, away_sealed=0, away_unable=0)
        lines, worst = yearly(use, offer)
        return {k: v for k, v in lines.items() if NEEDS.get(k, set()) <= known}, worst if "stop" in known else 0

    def slip(self, use, m, design, known, name):
        """The yard's sums for the customer, with gaps where nobody asked."""
        _, lo, hi = self.cost(m, design)
        a, b = self.core_life(m, design[0])
        self.say(f"\nYour {m.name}: {words(design)}.")
        self.say(f"  Costs us     {f(lo)} to {f(hi)}{' each' if use.sets > 1 else ''}" + (f", and {f(sum(DRAW[n[0]] for n in self.drawing(design)))} of drawing"
                                                        if self.drawing(design) else ""))
        self.say(f"  A core lasts {f(a)} to {f(b)} hours. We quote the low one.")
        rows = [("you", self.offer(m, design, .15))] + [(o.maker, o) for o in rivals(use, self.world)]
        self.say(f"  What it costs {name.split()[0]} a year, by Ines's sums:")
        sums = [self.reckon(use, known, o) for _, o in rows]
        table = [["", *("yours +15%" if w == "you" else "Kipevu" if w == "Kipevu" else "H-R lease" for w, _ in rows)]]
        for i, w in enumerate(table[0]):
            if w in table[0][:i]:
                table[0][i] = "K's copy" if w == "Kipevu" else "H-R copy"
        for key in LINES:
            if key in sums[0][0] and any(s[0][key] >= 1 for s in sums):
                table.append([LINES[key], *(f(s[0][key]) for s in sums)])
        table.append(["a year" if len(known) == 4 else "a year, as far as we know", *(f(sum(s[0].values())) for s in sums)])
        for row in table:
            self.say("  " + f"{row[0]:<28}" + "".join(f"{c:>12}" for c in row[1:]))
        box = "box" in known and use.cash
        if "stop" in known:
            days = [s[1] for s in sums]
            self.say(f"  One bad day with yours costs them {f(days[0])}; with Kipevu's, {f(days[1])}; with the lease, {f(days[2])}."
                     + ("" if "hands" in known else " Mending comes on top; nobody asked who does it."))
        if box and box < 300 * SHIFT:
            self.say(f"  They can stand {f(box)} in one day." + (" Nobody asked what a bad day costs." if "stop" not in known else
                     " YOURS IS TOO MUCH FOR THEM." if days[0] > box else " Yours they can stand; neither of the others." if min(days[1:3]) > box else
                     " Yours they can stand."))
        run = "new cores, " + ("water, lost days" if m is THRUSTER else "hauling")
        dark = [w for t, w in (("run", f"how they run it ({run})"), ("hands", "who mends it"), ("stop", "what a stop costs"),
                               ("box", "how big a bill they can stand")) if t not in known]
        if dark:
            self.say("  Not counted, because nobody asked: " + "; ".join(dark) + ".")

    def reason(self, name, use, rows, best, won):
        mine = rows[0]
        W = lambda r: f(r[5])
        if best is None:
            self.say(self.short(use, mine) + " Nobody else's will do either. I will patch the old one.", name)
            return
        other = min((r for r in rows[1:] if not r[0] and not r[1]), key=lambda r: r[2], default=None) if won else best
        if won and other is None:
            k = rows[1]
            self.say(f"Yes. The day Kipevu's stops it costs me {W(k)}, and I have {f(use.cash)}. Yours costs me {W(mine)}." if k[0]
                     else f"Yes. Kipevu wants {f(k[3].price)} and I have {f(use.budget)}.", name)
        elif not won and (mine[0] or mine[1]):
            self.say(self.short(use, mine) + f" {self.whose(best)} will do.", name)
        else:
            a, b = (mine, other) if won else (other, mine)
            x, y = sum(a[4].values()), sum(b[4].values())
            key = max(a[4], key=lambda k: b[4][k] - a[4][k])
            w, l = ("Yours", self.whose(other)) if won else (self.whose(other), "yours")
            if x > y:
                self.say(f"On the sums {'yours is dearer' if won else 'yours is cheaper'}, {f(x)} a year against {f(y)}. "
                         f"But {'you have been straight with me' if won else 'I have been let down once'}. {w}.", name)
            elif y - x < .02 * y:
                self.say(f"{w}, by a whisker: {f(y - x)} a year. It was {LINES[key]} that did it: {f(a[4][key])} "
                         f"against {f(b[4][key])}.", name)
            else:
                self.say(f"{w}. It comes to {f(x)} a year and {l} to {f(y)}. The biggest difference is {LINES[key]}: {f(a[4][key])} "
                         f"against {f(b[4][key])}.", name)

    @staticmethod
    def whose(row):
        return "Kipevu's" if row[3].maker == "Kipevu" else "Halloran-Reyes's"

    @staticmethod
    def short(use, mine):
        if mine[0]:
            mend = away(use, mine[3])
            split = f" ({f(mine[5] - mend)} and {f(mend)} to have it mended)" if mend else ""
            return f"No. The day yours stops it costs me {f(mine[5])}{split}, all at once, and I can stand {f(use.cash)}."
        return f"No. You want {f(mine[3].price)} and I can find {f(use.budget)}."

    def sells(self, use, m, design, margin, kind):
        o = self.offer(m, design, margin)
        best, _ = decide(use, self.world, o, self.trust[kind])
        return bool(best) and best[3] is o

    def advice(self, use, m, design, margin, kind):
        """The one change that would have sold it, if there was one."""
        near = [(h, design[1], design[2]) for h in EXHAUST if h != design[0] and heat_matters(use, self.world)]
        near = [(design[0], 3 - design[1], design[2]), (*design[:2], "sealed" if design[2] == "opens" else "opens")] + near
        for d in near:
            if self.sells(use, m, d, margin, kind):
                changed = next(w for w, a, b in zip((HEAT_WORDS[d[0]], NUMBER[d[1]], MEND_WORDS[d[2]]), d, design) if a != b)
                self.say(f"The same thing with {changed} would have sold." if d[1] != design[1] else
                         f"The same thing {'left to open' if changed == 'opens' else changed} would have sold.", "Piet")
                return
        if margin > MARGINS[0] and self.sells(use, m, design, MARGINS[0], kind):
            self.say(f"At {MARGINS[0]:.0%} it would have sold.", "Ines")
        elif not any(self.sells(use, m, d, MARGINS[0], kind) for d in DESIGNS):
            self.say("Nothing we can draw today would have sold there. That happens.", "Piet")
        else:
            d, mg = next((d, mg) for mg in (margin, MARGINS[0]) for d in sorted(DESIGNS, key=lambda d: sum(a != b for a, b in zip(d, design)))
                         if self.sells(use, m, d, mg, kind))
            self.say(f"What they wanted was {words(d)}" + (f", at {mg:.0%}." if mg != margin else "."), "Piet")

    # ---- years later
    def aged(self, use, offer, years, mine):
        """What became of it: (condition, hours, cores used, stops, worst day)."""
        m = MODULES[use.module]
        lines, worst = yearly(use, offer)
        hours = use.hours * years
        life = m.life[offer.design[0]] * (self.life[offer.design[0]] if mine else 1)
        mean, stops, t = hours / m.mtbf[offer.design[0]] * offer.risk, 0, self.rng.expovariate(1)
        while t < mean:
            stops, t = stops + 1, t + self.rng.expovariate(1)
        used = int(hours / life)
        state = ("broken" if stops and (offer.design[1] == 1 and worst > 25 * SHIFT or worst > use.cash) else
                 "worn" if used >= 2 or stops > 1 else "praised")
        return state, hours, used, stops, worst, life

    def fate(self, use, offer, years, mine):
        state, hours, used, stops, worst, life = self.aged(use, offer, years, mine)
        count = "no cores" if not used else "one core" if used == 1 else f"{used} cores"
        if state == "broken":
            line = f"It stopped at {f(hours * .7)} hours with nothing to fall back on. {f(worst)}, that day."
        elif stops and offer.design[1] == 2:
            line = f"One core died and the other kept going. {f(worst)}. With one core it would have been {f(worst - use.limp + use.strand)}."
        else:
            line = f"{f(hours)} hours, {count} used up, " + ("never stopped." if not stops else
                   f"stopped {'once' if stops == 1 else f'{stops} times'}, {f(worst)} a time.")
        return state, line, life

    def back(self, kind, name):
        use, offer, then, mine, said = self.past[kind]
        years = self.year - then
        if offer is None:
            self.say(f"{name} is back, {years:.0f} years on, still patching the old one.")
            return
        whose = "your" if mine else "a Kipevu" if offer.maker == "Kipevu" else "a Halloran-Reyes"
        state, line, life = self.fate(use, offer, years, mine)
        self.say(f"{name} is back, {years:.0f} years on, with {whose} {use.module}: {state}.")
        self.say(line, name)
        if not mine:
            return
        self.made[offer.design[0]] += 1         # opening an old one teaches as much as building a new one
        self.say(f"A core that ran {'cool' if offer.design[0] == 'cool' else HEAT_WORDS[offer.design[0]]} lasted about {f(life)} hours there. We had said "
                 f"{f(said)}.", "Nandi")
        if state == "praised":
            self.trust[kind] += 2
            for k in CALLERS:
                self.trust[k] += 1
            self.say("They have been telling people.", "Mirela")
        elif state == "broken":
            bill = core() + 2 * SHIFT
            if self.cash < bill:
                self.trust[kind] -= 1
                self.say(f"A new core is {f(bill)}, and we have not got it. I told them so.", "Ines")
            elif self.choose("They have not asked for anything.", [("fix", f"Put a new core in it, free. {f(bill)}"),
                                                                ("leave", "Say you are sorry")], ("broken", use)) == "fix":
                self.cash -= bill
                self.trust[kind] += 2
                self.say("I did not expect that.", name)
            else:
                self.trust[kind] -= 3
                self.say("So am I.", name)

    def end(self):
        self.say()
        self.say(f"—— {int(self.year)}. The bench closes for the night ——")
        self.say(f"{self.wins} of {self.visits} callers bought. {self.sent} you sent to Kipevu. Cash "
                 f"{'-' if self.cash < 0 else ''}{f(self.cash)}, from {START:,}.")
        for kind, (use, offer, then, mine, _) in self.past.items():
            if mine:
                state, line, _ = self.fate(use, offer, 5, mine)
                self.say(f"{CALLERS[kind][0]}, five years after buying your {use.module}: {state}. “{line}”")
        if self.sets:
            (name, d), n = self.sets.most_common(1)[0]
            self.say(f"Most built: the {name}, {words(d)}: {n}.")
        if self.world.copied:
            self.say(f"Kipevu still sells your {self.world.copied[0]}. Nobody there remembers it was yours, except Faraji.")
