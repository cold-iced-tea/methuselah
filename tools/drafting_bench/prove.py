"""Does the bench hold up? python3 tools/drafting_bench/prove.py  (about a minute; --seeds 20 for a quick look)

1. Every design against every buyer in every kind of year. No design may sell to more than half.
2. Every answer to the three questions. None may be right every time.
3. Whole games, played by people who ask and people who only do sums. Asking has to pay.
"""
import argparse
import random
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from itertools import combinations
from statistics import mean, stdev

from game import DRAW, TOPICS, Game
from model import DESIGNS, KINDS, MARGINS, MODULES, WORLDS, draw, heat_matters, judge, ours, pick, rivals
from parts import PARTS, STUDY

FIELDS = dict(run=("hours", "water", "weight", "day"), stop=("strand", "limp"),
              hands=("able", "hour", "away_sealed", "away_unable"), box=("cash",))
SAMPLES = 40


def beat(use, world):
    """What a year of the best rival costs this customer."""
    best = pick([judge(use, o) for o in rivals(use, world)])
    return best[2] if best else float("inf")


def sells(use, offer, limit):
    broke, dear, year, *_ = judge(use, offer)
    return not broke and not dear and year <= limit


def every_design(job):
    """One seed: each buyer in each kind of year, every design at every price, for a yard of some experience."""
    seed, table = job
    usual, out = dict(PARTS), []
    PARTS.update(table)
    for w, world in enumerate(WORLDS):
        for kind in KINDS:
            use = draw(kind, random.Random(f"{seed} {kind} {w}"), world)
            life = MODULES[use.module].life
            wins, best = set(), (0, None)
            limit = beat(use, world)
            for d in DESIGNS:
                for mg in MARGINS:
                    o = ours(use, d, mg, world, life[d[0]] * .85, 2)
                    if sells(use, o, limit):
                        if mg == MARGINS[0]:
                            wins.add(d)
                        gain = mg * o.price / (1 + mg)
                        if gain > best[0]:
                            best = gain, d
            out.append((kind, wins, best[1], heat_matters(use, world)))
    PARTS.update(usual)
    return out


class Bot:
    """Asks a fixed set of questions, then draws whatever its sums or its rule of thumb say."""

    def __init__(self, pair, brain, seed):
        self.pair, self.now, self.brain, self.rng, self.plan = pair, pair, brain, random.Random(seed), None
        self.deaf = False

    def choose(self, prompt, options, step):
        what = step[0]
        if what == "ask":
            _, use, known = step
            self.known, self.plan = known, None
            if isinstance(self.pair, dict):
                self.now = self.pair[use.kind]
            asked = [t for t in self.now if t not in known]
            return (asked or [options[-1][0]])[0]
        if what in ("heat", "cores", "mend"):
            if self.plan is None:
                self.plan = self.brain(self, step[1])
            return self.plan[0]["heat cores mend".split().index(what)]
        if what == "price":
            return self.plan[1]
        return options[0][0] if what != "licence" else "no"

    def facts(self, use):
        return {"budget": use.budget} | {k: getattr(use, k) for t in self.known if t in self.now for k in FIELDS[t]}


def sums(bot, use):
    """Knows every formula, every rival price and how such customers usually live. Best average profit wins."""
    g, facts = bot.game, bot.facts(use)
    m = MODULES[use.module]
    guesses = [replace(draw(use.kind, bot.rng, g.world, use.module), **facts) for _ in range(SAMPLES)]
    guesses = [(u, beat(u, g.world)) for u in guesses]
    best = (0, (("middle", 1, "opens"), "send"))
    for d in DESIGNS:
        owe = sum(DRAW[n[0]] for n in g.drawing(d)) * .5        # the drawing will be used again
        for mg in MARGINS:
            o = g.offer(m, d, mg)
            got = sum(sells(u, o, limit) for u, limit in guesses) / SAMPLES
            gain = use.sets * got * mg / (1 + mg) * o.price - owe
            if gain > best[0]:
                best = gain, (d, mg)
    return best[1]


def slip(bot, use):
    """Knows nothing but the slip: tries each drawing on it and asks the most that still looks better than the others."""
    g, known, m, best = bot.game, set() if bot.deaf else bot.known, MODULES[use.module], (0, (("middle", 1, "opens"), "send"))

    def total(o):
        lines, worst = g.reckon(use, known, o)
        bad = "box" in known and worst > use.cash or o.price > use.budget and not o.fee
        return 1e12 if bad else sum(lines.values())
    theirs = min(total(o) for o in rivals(use, g.world))
    for d in DESIGNS:
        if d[0] != "cool" and not heat_matters(use, g.world):
            continue
        for mg in MARGINS:
            o = g.offer(m, d, mg)
            gain = use.sets * mg * o.price - sum(DRAW[n[0]] for n in g.drawing(d)) * .5
            if total(o) < theirs and gain > best[0]:
                best = gain, (d, mg)
    return best[1]


PAIRS = list(combinations(TOPICS, 3))
PLAYERS = {"sums, asks nothing": ((), sums), "slip only, asks nothing": ((), slip)}
PLAYERS |= {f"sums, asks {' '.join(a)}": (a, sums) for a in PAIRS}
PLAYERS |= {f"slip only, asks {' '.join(a)}": (a, slip) for a in PAIRS}
# the set that did best for each caller on seeds 0-199; played on other seeds, so it is not marking its own work
SUITED = dict.fromkeys(KINDS, ("stop", "hands", "box")) | dict(rock=("run", "stop", "box"))
PLAYERS["slip only, asks to suit"] = (SUITED, slip)


def whole_game(job):
    name, seed = job
    pair, brain = PLAYERS[name]
    seed += 1_000 if pair is SUITED else 0
    bot = Bot(pair, brain, seed)
    g = bot.game = Game(seed, bot.choose, lambda text: None)
    if not pair:                                # the questions are still put, but this one does not listen
        bot.deaf = True
        bot.facts = lambda use: {"budget": use.budget}
    g.play()
    return name, g.wins, g.cash, g.visits, Counter(k for k, _ in g.sold)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--seeds", type=int, default=200)
    seeds, ok = range(p.parse_args().seeds), True
    with ProcessPoolExecutor() as pool:         # the three parts run side by side
        now, before = (pool.map(every_design, [(s, t) for s in seeds], chunksize=8) for t in (dict(PARTS), STUDY))
        played = pool.map(whole_game, [(n, s) for n in PLAYERS for s in seeds], chunksize=8)
        rows, other, games = [r for x in now for r in x], [r for x in before for r in x], list(played)

    print(f"1. Share of buyers each design sells to at cost and 5%, {len(seeds)} seeds, {len(WORLDS)} kinds of year\n")
    by = defaultdict(list)
    for kind, wins, _, _ in rows:
        by[kind].append(wins)
        by["all"].append(wins)
    print(f"{'':24}" + "".join(f"{k:>8}" for k in (*KINDS, "all")))
    top = 0
    for d in DESIGNS:
        share = {k: mean(d in w for w in v) for k, v in by.items()}
        top = max(top, share["all"])
        print(f"{d[0]:8}{d[1]} core{'s' if d[1] > 1 else ' '} {d[2]:8}" + "".join(f"{share[k]:8.0%}" for k in (*KINDS, "all")))
    print(f"{'nothing we draw':24}" + "".join(f"{mean(not w for w in by[k]):8.0%}" for k in (*KINDS, "all")))
    spare = max(mean(d in wins for _, wins, _, _ in other) for d in DESIGNS)
    ok &= top <= .5 and spare <= .5
    print(f"\nBest single design: {top:.0%} ({spare:.0%} on the older part prices). {'No design wins more than half.' if max(top, spare) <= .5 else 'FAIL'}")

    print("\n2. The answer in the most profitable design, where anything sells\n")
    for i, q in enumerate(("heat, when asked", "cores", "opens or sealed")):
        for k in (*KINDS, "all"):
            got = Counter(b[i] for kind, _, b, hot in rows if b and k in (kind, "all") and (i or hot))
            n = sum(got.values())
            if n:
                print(f"{q if k == KINDS[0] else '':18}{k:8}" + "  ".join(f"{a} {c / n:.0%}" for a, c in sorted(got.items(), key=str)))
                ok &= max(got.values()) < n * .95
        print()

    print("3. Whole games, ten callers each\n")
    print(f"{'':36}{'sold':>5}{'cash at end':>13}{'+-':>7}{'shut early':>12}   sold to:" + "".join(f"{k:>7}" for k in KINDS))
    end = {}
    for name in PLAYERS:
        g = [x for x in games if x[0] == name]
        end[name] = mean(x[2] for x in g)
        print(f"{name:36}{mean(x[1] for x in g):5.1f}{end[name]:13,.0f}{stdev(x[2] for x in g) / len(g)**.5:7,.0f}{mean(x[3] < 10 for x in g):12.0%}"
              + " " * 11 + "".join(f"{mean(x[4][k] for x in g) / 2:7.0%}" for k in KINDS))
    print()
    for brain in ("sums", "slip only"):
        quiet = end.pop(f"{brain}, asks nothing")
        mine = {n: v for n, v in end.items() if n.startswith(brain)}
        good = sum(v > quiet for v in mine.values())
        print(f"{brain}: {good} of {len(mine)} sets of questions end richer than no questions ({quiet:,.0f}); the best ends at {max(mine.values()):,.0f}.")
        ok &= good == len(mine)
        if brain == "sums":
            best_sums = quiet
    top = max(v for n, v in end.items() if n.startswith("slip"))
    print(f"Good questions and the slip ({top:,.0f}) against every sum and no questions ({best_sums:,.0f}).")
    ok &= top > best_sums
    print("All three hold." if ok else "SOMETHING FAILS")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
