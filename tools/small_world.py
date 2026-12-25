"""A small world of groups, workplaces, goods, stocks and prices. 2026 to 2180.

    python3 tools/small_world.py            every variant, about a minute
    python3 tools/small_world.py why [seed] one run's named events, with causes
    python3 tools/small_world.py fresh      forty new seeds, half a minute
    python3 tools/small_world.py nudge      nine pairs of speeds, half a minute

It tests the claims in docs/research/paradox-economies.md. Three made-up
regions, six goods, people by single year of age in two wealth classes, about
three rival workplaces for each good in each region, one bank and one government
a region, quarter-year steps. Every coefficient is ASSUMED. The model says which
rules hold together. It says nothing about what will happen to any real place.

Money is a whole number and is always somebody's debt: a bank's account goes
below zero by what it has lent out, so all accounts add up to nothing. Goods and
people are whole numbers too. All three are counted again every quarter.

The pass marks in `verdict` were written before the first run, all but one. An
early version passed them because its exchange rates had run away and trade had
quietly stopped, so "trade died" was added. The settings in BASE were chosen by
hand on seeds 1 to 8; `fresh` runs the first variant on forty seeds never used
for that. `nudge` changes how fast prices and wages move.
"""
import math
import random
import sys
from concurrent.futures import ProcessPoolExecutor

FOOD, POWER, ORE, GOODS, MACH, CARE = range(6)
NAMES = ["food", "power", "ore", "goods", "machines", "care"]
KEEPS = [True, False, True, True, True, False]      # can it be stored?
TRADED = [FOOD, ORE, GOODS, MACH]
#            food  power ore   goods mach  care
LABOUR = [0.08, 0.10, 0.25, 0.22, 1.20, 0.45]       # worker-quarters a unit
PLANT = [0.30, 1.20, 1.00, 0.80, 3.50, 0.60]        # machines per unit a quarter
POWER_IN = [0.04, 0.00, 0.15, 0.15, 0.60, 0.05]
ORE_IN = [0.00, 0.02, 0.00, 0.15, 1.00, 0.00]
COVER = [0.5, 0.05, 0.5, 0.5, 0.5, 0.05]            # spare stock sellers want
FREIGHT = [0.15, 0, 0.12, 0.10, 0.08, 0]
PLOT = 1.2                                          # food one idle adult grows by hand
WEAR = 0.015                                        # of machines, a quarter
ROBOT_POWER, ROBOT_PLANT = 0.5, 0.6                 # per worker replaced
MINDERS = [0.3, 0.3, 0.3, 0.3, 0.3, 0.6]            # share of work robots leave to people
REGIONS = ["North", "East", "South"]
HEADS = [300_000, 700_000, 900_000]
SKILL = [1.0, 0.60, 0.38]                           # output a worker
LAND = [700_000, 1_500_000, 2_600_000]                # food before land gets tight
LODE = [6e6, 2e7, 4e7]                              # ore before digging gets hard
YOUNG, OLDER, ELDER = range(3)
YEARS, WARM = 154, 10           # years run, after ten more to settle down

BASE = dict(
    price="stock",            # stock | bounded | cost | open
    lend_test=True,           # lend only against earnings and security
    default=True,             # firms and governments can fail
    bank_pays_out=True,       # interest comes back as bank dividends
    treasury="spends",        # spends | hoards
    rich="invest",            # invest | hoard
    robots="cost",            # cost | free
    minders=1.0,              # 0.2: robots need a fifth of the people they do now
    trade="paid",             # paid | forced
    money="own",              # own | one: a money for each region, or one for all
    sharing="worth",          # worth | queue: who goes short in a shortage
    price_speed=0.12, wage_speed=0.05,
    fx_stock=.06, fx_flow=.2, fx_cut=.01,
    build=.06,                # fastest a workplace can grow in a quarter
    growth=0.012,             # best practice, a year: ASSUMED, from outside
    shocks=True,
)


class Acct:
    __slots__ = ("m",)

    def __init__(self, m=0):
        self.m = m


def pay(a, b, x):
    a.m -= x
    b.m += x


class Pot(Acct):
    """The purse of one age band and class in one region."""
    __slots__ = ("inc", "inc_s", "want", "got", "n", "kids", "met", "spend")

    def __init__(self):
        self.m, self.inc, self.inc_s, self.met, self.spend = 0, 0, 0.0, 1.0, 0
        self.want, self.got, self.n, self.kids = [0] * 6, [0] * 6, 0, 0


class Firm(Acct):
    __slots__ = ("r", "g", "no", "K", "K_new", "stock", "ore", "pw", "debt", "skill",
                 "auto", "L", "y", "plan", "seen", "util", "sales", "cost", "prof",
                 "missed", "bought", "transit", "flow", "alive", "paid_wages")

    def __init__(self, r, g, no):
        self.m = self.K = self.K_new = self.stock = self.ore = self.pw = self.debt = 0
        self.r, self.g, self.no, self.skill, self.auto = r, g, no, 1.0, 0.0
        self.L = self.y = self.plan = self.sales = self.cost = self.missed = 0
        self.seen = self.prof = 0.0
        self.util, self.alive, self.paid_wages = 0.9, True, 0
        self.bought = [0] * 6       # merchants only: goods for sale here
        self.transit = [0] * 6
        self.flow = {}


class World:
    def __init__(self, seed=1, **kw):
        self.o = {**BASE, **kw}
        self.rng = random.Random(f"small-world:{seed}")
        self.t, self.log, self.hist = 0, [], []
        R = range(3)
        self.w = [2500.0 * s ** 0.9 for s in SKILL]
        self.tech = SKILL[:]
        self.p = [[0.0] * 6 for _ in R]
        self.nowhere = Acct()           # only the open price rule ever uses it
        self.nowhere_goods = [0] * 6
        self.conjured = [0] * 6
        self.made, self.used, self.lost = [0] * 6, [0] * 6, [0] * 6
        self.dug = [0.0] * 3
        self.embargo = [0] * 3
        self.bad_harvest = [0] * 3
        self.fear = [0] * 3
        self.plague = [0] * 3
        self.last_shock = [-999] * 3
        self.tfr = [1.7, 2.1, 3.6]
        self.mood = [0.0] * 3
        self.born = self.died = self.hungry_deaths = 0
        # people[r][class][age]
        shape = [lambda a: 1.0 if a < 65 else max(0, 1 - (a - 65) / 30),
                 lambda a: 1.15 - a / 140 if a < 70 else max(0, .65 - (a - 70) / 32),
                 lambda a: max(0, 1.6 * math.exp(-a / 32))]
        self.ppl = []
        for r in R:
            raw = [shape[r](a) for a in range(111)]
            k = HEADS[r] / sum(raw)
            self.ppl.append([[int(x * k * .95) for x in raw], [int(x * k * .05) for x in raw]])
        self.pots = [[[Pot() for _ in range(3)] for _ in range(2)] for _ in R]
        self.gov = [Acct() for _ in R]
        self.gdebt = [0] * 3
        self.gmiss = [0] * 3
        self.grev = [0.0] * 3
        self.gshort = [0] * 3
        self.bank = [Acct() for _ in R]
        self.fx = [Acct() for _ in R]   # each region's money in the hands of money changers
        self.fx_was = [0] * 3
        self.rate = [1.0] * 3
        self.count_heads()
        self.firms, self.merch = [], []
        for r in R:
            w, T = self.w[r], SKILL[r]
            p = self.p[r]
            for _ in range(8):
                for g in range(6):
                    tight = 1 + (HEADS[r] / LAND[r]) ** 2 / T ** .5 if g == FOOD else 1
                    p[g] = 1.05 * (tight * LABOUR[g] * w / T + POWER_IN[g] * p[POWER]
                                   + ORE_IN[g] * p[ORE] + PLANT[g] * (WEAR + .02) * p[MACH])
        self.base = [sum(self.p[r][g] for r in R) / 3 for g in range(6)]
        self.start_p = [[self.p[r][g] / self.w[r] for g in range(6)] for r in R]
        for r in R:
            n = HEADS[r]
            workers = .75 * sum(self.pots[r][0][b].n for b in (0, 1))
            want = self.balanced_start(r, workers * .93)
            for g in range(6):
                for no, share in enumerate((.45, .30, .25)):
                    f = Firm(r, g, no + 1)
                    f.seen = want[g] * share
                    f.K = int(f.seen * PLANT[g] * 1.1)
                    f.stock = int(f.seen * COVER[g]) if KEEPS[g] else 0
                    f.ore = int(f.seen * ORE_IN[g] * 1.5)
                    f.skill = (1.04, 1.0, .96)[no]
                    f.L = int(f.seen * LABOUR[g] / SKILL[r])
                    self.firms.append(f)
                    f.paid_wages = int(f.L * w)
                    f.prof = f.K * self.p[r][MACH] * .015
                    self.lend(f, r, int(f.K * self.p[r][MACH] * .25))
            f = Firm(r, -1, 0)
            f.flow = {(a, g): 0.0 for a in R if a != r for g in TRADED}
            self.merch.append(f)
            self.lend(f, r, int(workers * self.w[r] * .15))
            pots = self.pots[r]
            self.grev[r] = .38 * workers * w
            # everything made for people is bought by people or their government
            sold = sum(want[g] * self.p[r][g] for g in (FOOD, GOODS, CARE)) \
                + (want[POWER] - sum(a * b for a, b in zip(want, POWER_IN))) * self.p[r][POWER]
            rent = max(.1 * workers * w, (sold - .3 * self.grev[r] - .93 * .9 * workers * w) / .85)
            for c in (0, 1):
                tot = sum(q.n for q in pots[c])
                for q in pots[c]:           # what each purse earns, and a cushion of it
                    q.inc_s = q.n / tot * (.9 * workers * w if c == 0 else rent)
            need = [(q, int(q.inc_s * (1.8 if c == 0 else 4.5))) for c in (0, 1) for q in pots[c]]
            need += [(f, int(1.2 * f.paid_wages)) for f in self.firms if f.r == r]
            need.append((self.fx[r], int(.12 * workers * w)))
            self.gdebt[r] = sum(x for _, x in need) + int(self.grev[r])
            pay(self.bank[r], self.gov[r], self.gdebt[r])
            for who, x in need:
                pay(self.gov[r], who, x)
            # the bank's own capital: a tenth of what it has lent, given up by the rich
            for q in pots[1]:
                pay(q, self.bank[r], min(q.m // 2, self.loans(r) // 30))
        self.fx_was = [a.m for a in self.fx]
        self.byrg = [[[f for f in self.firms if f.r == r and f.g == g]
                      for g in range(6)] for r in R]
        self.goods0 = self.count_goods()
        self.heads0 = self.total_heads()

    # ---- helpers ---------------------------------------------------------
    def balanced_start(self, r, hands):
        """How much of each good a region makes if all hands are busy and all is used."""
        p, T = self.p[r], SKILL[r]
        eat = sum(q.n + .7 * q.kids for q in self.pots[r][0] + self.pots[r][1])
        heads = sum(q.n + q.kids for q in self.pots[r][0] + self.pots[r][1])
        lo, hi = 0.0, 1e4
        for _ in range(60):
            d = (lo + hi) / 2           # spending a head beyond bare needs
            want = [eat + d * heads * .12 / p[FOOD], 0, 0,
                    .02 * heads + d * heads * .50 / p[GOODS], 0,
                    .07 * heads + d * heads * .28 / p[CARE]]
            for _ in range(30):
                want[MACH] = (WEAR + .003) * sum(x * k * 1.1 for x, k in zip(want, PLANT))
                want[ORE] = sum(x * k for x, k in zip(want, ORE_IN))
                want[POWER] = .2 * heads + d * heads * .10 / p[POWER] + \
                    sum(x * k for x, k in zip(want, POWER_IN))
            lab = sum(x * k for x, k in zip(want, LABOUR)) / T
            lab += want[FOOD] * LABOUR[FOOD] / T * (want[FOOD] / LAND[r]) ** 2 / T ** .5
            lo, hi = (d, hi) if lab < hands else (lo, d)
        return want

    def year(self):
        return 2026 - WARM + self.t / 4

    def note(self, kind, r, text):
        self.log.append((round(self.year(), 2), kind, REGIONS[r], text))

    def lend(self, f, r, x):
        f.debt += x
        pay(self.bank[r], f, x)

    def loans(self, r):
        return self.gdebt[r] + sum(f.debt for f in self.firms + self.merch if f.r == r)

    def equity(self, r):
        return self.loans(r) + self.bank[r].m

    def total_heads(self):
        return sum(sum(c) for r in self.ppl for c in r)

    def count_heads(self):
        for r in range(3):
            for c in (0, 1):
                a, q = self.ppl[r][c], self.pots[r][c]
                kids = sum(a[:18])
                q[0].n, q[1].n, q[2].n = sum(a[18:40]), sum(a[40:65]), sum(a[65:])
                q[0].kids = kids * 7 // 10
                q[1].kids = kids - q[0].kids

    def count_goods(self):
        t = [0] * 6
        for f in self.firms:
            t[f.g] += f.stock
            t[ORE] += f.ore
            t[MACH] += f.K + f.K_new
        for f in self.merch:
            for g in range(6):
                t[g] += f.bought[g] + f.transit[g]
        return t

    # ---- one market ------------------------------------------------------
    def clear(self, r, g, orders):
        """orders: [buyer, quantity, take(quantity), worth].

        When a shelf is short, households and merchants (worth None) share alike.
        Workplaces share what is left by how much each would lose without it.
        The "queue" variant serves one buyer fully before the next, by rank.
        """
        p = self.p[r][g]
        sellers = [f for f in self.byrg[r][g] if f.alive and f.stock > 0]
        M = self.merch[r]
        offers = [f.stock for f in sellers]
        if M.bought[g]:
            sellers.append(M)
            offers.append(M.bought[g])
        S = sum(offers)
        O = sum(o[1] for o in orders)
        open_ = self.o["price"] == "open"
        D = receipts = 0
        first = sum(o[1] for o in orders if o[3] is None)
        queue = self.o["sharing"] == "queue"
        k = 0.0
        if O > S and not queue and first < S:
            k = self.split([(o[1], o[3]) for o in orders if o[3] is not None], S - first)
        for buyer, q, take, worth in orders:
            if open_ or O <= S:
                d = q
            elif queue:
                d = min(q, S - D)
            elif worth is None:
                d = q if first <= S else q * S // first
            else:
                d = min(q, int(q * worth * k), S - D)
            if d <= 0:
                take(0)
                continue
            cost = int(d * p)
            if cost > buyer.m:
                d = int(max(0, buyer.m) / p)
                cost = int(d * p)
            pay(buyer, self.nowhere, cost)
            receipts += cost
            D += d
            take(d)
        self.used[g] += D
        sold = S if open_ else D
        if open_:                   # sellers are paid for everything they made
            receipts = int(S * p)
            self.nowhere_goods[g] += D - S
            self.conjured[g] += max(0, D - S)
        left_q, left_m = sold, receipts
        got = {}
        for i, (f, off) in enumerate(zip(sellers, offers)):
            last = i == len(sellers) - 1
            q = left_q if last else sold * off // S
            x = left_m if last else receipts * off // max(1, S)
            left_q -= q
            left_m -= x
            if f is M:
                f.bought[g] -= q
            else:
                f.stock -= q
            got[f] = q
            f.sales += x
            pay(self.nowhere, f, x)
        # everybody with room sees the orders that nobody filled
        unmet, room = max(0, O - S), sum(h.K for h in self.byrg[r][g]) or 1
        for f in self.byrg[r][g]:
            if f.alive:
                part = got.get(f, 0) + unmet * f.K / room
                f.seen += .3 * (part - f.seen)
            if not KEEPS[g]:
                self.lost[g] += f.stock
                f.stock = 0
        self.O[r][g], self.S[r][g] = O, S
        self.fill[r][g] = 1.0 if O <= S else S / O

    @staticmethod
    def split(asks, left):
        """The k at which giving everybody min(1, worth x k) of their order uses it all."""
        lo, hi = 0.0, 1 / max(1e-9, min(w for _, w in asks))
        for _ in range(30):
            k = (lo + hi) / 2
            lo, hi = (k, hi) if sum(q * min(1, w * k) for q, w in asks) < left else (lo, k)
        return lo

    def reprice(self, r, g):
        O, S, p = self.O[r][g] + 1, self.S[r][g] + 1, self.p[r][g]
        if self.o["price"] == "stock":          # no floor, no ceiling
            # scarcity pushes, and rivals' costs pull
            p *= math.exp(self.o["price_speed"] * (math.log(O * (1 + COVER[g]) / S)
                                                   + .7 * math.log(self.full[r][g] / p)))
        else:                                   # orders, held to 25%-175% of an anchor
            if self.o["price"] != "open":
                S = S / (1 + COVER[g]) + 1
            gap = max(-1, min(1, (O - S) / min(O, S)))
            p = (self.full[r][g] if self.o["price"] == "cost" else self.base[g]) * (1 + .75 * gap)
        self.p[r][g] = p

    # ---- a workplace's technique ----------------------------------------
    def needs(self, f):
        r, g = f.r, f.g
        free = self.o["robots"] == "free"
        lab = LABOUR[g] / (self.tech[r] * f.skill)
        if g == FOOD:
            lab *= 1 + (self.made_q[r][FOOD] / LAND[r]) ** 2 / self.tech[r] ** .5
        if g == ORE:
            lab *= 1 + self.dug[r] / LODE[r]
        plant = PLANT[g] * (1 + (0 if free else ROBOT_PLANT * f.auto))
        power = POWER_IN[g] + (0 if free else ROBOT_POWER * f.auto * lab)
        ore = ORE_IN[g] * self.thrift
        if free and g == MACH:
            ore, power = 0.0, 0.0
        return lab, plant, power, ore

    # ---- one quarter -----------------------------------------------------
    def step(self):
        o, p, w, rng = self.o, self.p, self.w, self.rng
        self.O = [[0] * 6 for _ in range(3)]
        self.S = [[0] * 6 for _ in range(3)]
        self.fill = [[1.0] * 6 for _ in range(3)]
        if self.t == 0:
            self.made_q = [[int(sum(f.seen for f in self.byrg[r][g])) for g in range(6)]
                           for r in range(3)]
        self.thrift = math.exp(-.004 * self.t / 4)
        if self.t % 4 == 0 and o["shocks"] and self.t >= 4 * WARM:
            self.shocks()
        newmade = [[0] * 6 for _ in range(3)]
        self.fullsum = [[[0.0, 0] for _ in range(6)] for _ in range(3)]
        self.jobless = [0.0] * 3
        self.wagebill = [0] * 3
        tech = {}
        for r in range(3):
            pots, G, B = self.pots[r], self.gov[r], self.bank[r]
            fs = [f for f in self.firms if f.r == r and f.alive]
            M = self.merch[r]
            for c in (0, 1):
                for q in pots[c]:           # last quarter's pay and dividends
                    if self.t:
                        q.inc_s += .2 * (q.inc - q.inc_s)
                    q.inc = 0
            # 1. workplaces plan, borrow if they may, hire and pay
            ask = []
            for f in fs:
                g = f.g
                f.sales = f.cost = f.paid_wages = 0
                f.K += f.K_new
                f.K_new = 0
                f.skill *= math.exp(rng.gauss(0, .006) - .02 * math.log(f.skill))
                n = tech[f] = self.needs(f)
                vc = n[0] * (1 - f.auto) * w[r] + n[2] * p[r][POWER] + n[3] * p[r][ORE]
                if KEEPS[g]:
                    aim = f.seen + .5 * (COVER[g] * f.seen - f.stock)
                else:
                    aim = f.seen * (1 + COVER[g])
                # a fat margin tempts everybody to sell more; that is competition
                full = vc + n[1] * p[r][MACH] * (WEAR + .015)
                self.fullsum[r][g][0] += full * f.K
                self.fullsum[r][g][1] += f.K
                aim *= 1 + max(-.1, min(.1, .15 * math.log(p[r][g] / full)))
                if p[r][g] < vc:
                    aim *= max(0.0, 1 - 1.5 * (1 - p[r][g] / vc))
                f.plan = max(0, min(int(aim), int(f.K / n[1])))
                if n[3] and o["price"] != "open":       # no use hiring for ore it has not got
                    f.plan = min(f.plan, int(f.ore / n[3]))
                need_L = f.plan * n[0] * (1 - f.auto)
                L = f.L + max(-.25 * f.L - 5, min(.25 * f.L + 5, need_L - f.L))
                # hands are no use without the power to run the place, so it finds money for both
                each = w[r] + n[2] * p[r][POWER] / max(1e-9, n[0] * (1 - f.auto))
                bill = int(L * each)
                if bill > f.m:
                    self.borrow(f, r, int((bill - f.m) * 1.2), 1.2)
                if bill > f.m and p[r][g] > vc and o["rich"] == "invest":
                    self.owners(r, f, bill - max(0, f.m))
                if bill > f.m:
                    L = max(0, f.m) / each
                f.L = max(0, L)
                ask.append(f)
            M.sales = M.cost = 0
            haul = sum(q * p[a][g] * FREIGHT[g] for (a, g), q in M.flow.items()) / w[r]
            supply = .75 * (pots[0][0].n + pots[0][1].n)
            demand = sum(f.L for f in ask) + haul
            cut = min(1.0, supply / demand) if demand else 1.0
            total = 0
            for f in ask:
                f.L *= cut
                x = min(int(f.L * w[r]), max(0, f.m))
                pay(f, self.nowhere, x)
                f.cost += x
                f.paid_wages = x
                total += x
            tax = total * 3 // 10
            self.wagebill[r] = total
            pay(self.nowhere, G, tax)
            self.give(r, 0, total - tax)
            self.jobless[r] = max(0.0, 1 - min(1, demand / max(1, supply)))
            idle = supply * self.jobless[r]
            # the wage moves with slack; nobody works for less than a plot gives
            tight = demand / max(1, supply) - .95
            w[r] *= math.exp(o["wage_speed"] * (tight if tight > 0 else .4 * max(-.6, tight)))
            w[r] = max(w[r], .5 * p[r][FOOD])
            self.state(r, idle, tax)
            self.plan_homes(r)
        # 2. power cannot wait: made, bought and used in the same quarter
        for r in range(3):
            fs = [f for f in self.firms if f.r == r and f.alive]
            for f in self.byrg[r][POWER]:
                if f.alive:
                    self.produce(f, tech[f], newmade)
            orders = self.homes(r, POWER)
            for f in fs:
                if f.g != POWER:
                    q = min(int(f.plan * tech[f][2]) + 1, int(max(0, f.m) / p[r][POWER]))
                    orders.append((f, q, self.taker(f, "pw", p[r][POWER]), None))
            self.clear(r, POWER, orders)
        for f in self.firms:
            if f.alive and f.g != POWER:
                self.produce(f, tech[f], newmade)
        # 3. everything else
        for r in range(3):
            M = self.merch[r]
            for g in TRADED:
                M.bought[g] += M.transit[g]
                M.transit[g] = 0
        books = [[self.homes(r, g) for g in range(6)] for r in range(3)]
        for r in range(3):
            if self.state_care[r]:
                q = int(self.state_care[r] / p[r][CARE])
                books[r][CARE].append((self.gov[r], q, lambda d: None, None))
            for f in self.firms:
                if f.r != r or not f.alive:
                    continue
                ore = tech[f][3]
                if ore:
                    q = int(max(0, 1.5 * f.seen * ore - f.ore))
                    if q * p[r][ORE] > .5 * f.m and p[r][f.g] > self.running(f, tech[f]):
                        self.borrow(f, r, int(2 * q * p[r][ORE] - f.m), 1.2)
                    q = min(q, int(max(0, f.m) * .5 / p[r][ORE]))
                    books[r][ORE].append((f, q, self.taker(f, "ore", p[r][ORE]), p[r][f.g] / ore))
                self.invest(f, tech[f], books[r][MACH])
            self.trade(r, books)
        for r in range(3):
            for g in (FOOD, ORE, GOODS, MACH, CARE):
                if o["trade"] == "forced" and g in TRADED:
                    # the old rule's fault: exports first, whatever is left at home
                    ex = [x for x in books[r][g] if isinstance(x[0], Firm) and x[0].g == -1]
                    self.clear_forced(r, g, ex)
                    books[r][g] = [x for x in books[r][g] if x not in ex]
                self.clear(r, g, books[r][g])
        # 4. what people went without
        for r in range(3):
            for c in (0, 1):
                for b, q in enumerate(self.pots[r][c]):
                    need = q.n + .7 * q.kids
                    plot = self.plot[r] * need / max(1, self.poor_need[r]) if c == 0 else 0
                    got = min(1.0, (q.got[FOOD] + plot) / max(1, need))
                    q.met += .3 * (got - q.met)
        self.made_q = newmade
        self.full = [[x[0] / x[1] if x[1] else self.p[r][g] for g, x in enumerate(row)]
                     for r, row in enumerate(self.fullsum)]
        for r in range(3):
            self.dug[r] += newmade[r][ORE]
            for f in self.firms:
                if f.r == r and f.alive:
                    self.settle(f, tech[f])
            self.settle_merchant(r)
            self.bank_round(r)
            for g in range(6):
                self.reprice(r, g)
        for r in range(3):
            self.change_money(r)
        mean = math.prod(self.rate) ** (1 / 3)
        self.rate = [x / mean for x in self.rate]       # only the ratios mean anything
        if self.t % 4 == 3:
            self.birthdays()
            self.progress()
        self.t += 1
        self.check()
        if self.t % 4 == 0:
            self.record()

    def running(self, f, n):
        """What one more unit costs in wages, power and ore."""
        p = self.p[f.r]
        return n[0] * (1 - f.auto) * self.w[f.r] + n[2] * p[POWER] + n[3] * p[ORE]

    def taker(self, f, what, price):
        def take(d):
            setattr(f, what, getattr(f, what) + d)
            if what == "ore":
                self.used[ORE] -= d         # bought, not yet used
            if what == "K_new":
                self.used[MACH] -= d
            if what != "K_new":
                f.cost += int(d * price)
        return take

    def give(self, r, c, x, bands=(YOUNG, OLDER)):
        """Share money among purses by heads, exactly."""
        pots = [self.pots[r][c][b] for b in bands]
        n = sum(q.n for q in pots) or 1
        left = x
        for i, q in enumerate(pots):
            y = left if i == len(pots) - 1 else x * q.n // n
            left -= y
            q.inc += y
            pay(self.nowhere, q, y)

    def state(self, r, idle, tax):
        """Taxes in; pensions, dole and care out; borrow only within its means."""
        o, G, w = self.o, self.gov[r], self.w[r]
        if self.t == 0:
            self.state_care = [0] * 3
            self.plot = [0] * 3
            self.poor_need = [1] * 3
        self.plot[r] = int(idle * PLOT)
        self.grev[r] += .2 * (tax + getattr(self, "profit_tax", [0] * 3)[r] - self.grev[r])
        due = int(self.gdebt[r] * .0075)
        x = min(due, max(0, G.m))
        pay(G, self.bank[r], x)
        if x < due or due > .25 * self.grev[r]:
            self.gmiss[r] += 1
            if self.gmiss[r] >= 4 and o["default"]:
                loss = self.gdebt[r] // 2
                self.gdebt[r] -= loss
                self.gmiss[r] = 0
                self.note("government default", r, f"interest took {due / max(1, self.grev[r]):.0%} "
                          f"of revenue for a year; lenders lost half")
        else:
            self.gmiss[r] = 0
        old = self.pots[r][0][ELDER].n
        plan = [int(.35 * w * old), int(.25 * w * idle), int(.30 * self.grev[r])]
        if o["treasury"] == "hoards":
            # an anxious treasury: never spends more than 80% of what comes in
            k = min(1, .8 * self.grev[r] / max(1, sum(plan)))
            plan = [int(x * k) for x in plan]
        gap = sum(plan) + int(self.grev[r] * .25) - G.m
        if gap > 0 and (not o["lend_test"] or
                        ((self.gdebt[r] + gap) * .0075 < .12 * self.grev[r] and self.sound(r))):
            self.gdebt[r] += gap
            pay(self.bank[r], G, gap)
        k = min(1.0, max(0, G.m) / max(1, sum(plan)))
        if k < .8 and self.gshort[r] == 0:
            self.note("public cuts", r, f"pensions and care cut to {k:.0%}: lenders refused more")
        self.gshort[r] = max(0, self.gshort[r] - 1) if k >= .8 else 40
        plan = [int(x * k) for x in plan]
        pay(G, self.nowhere, plan[0] + plan[1])
        self.give(r, 0, plan[0], (ELDER,))
        self.give(r, 0, plan[1])
        self.state_care[r] = plan[2]
        spare = G.m - plan[2] - int(self.grev[r])
        if spare > 0 and o["treasury"] == "spends":
            back = min(spare // 2, self.gdebt[r]) if self.gdebt[r] > 4 * self.grev[r] else 0
            self.gdebt[r] -= back
            pay(G, self.bank[r], back)
            pay(G, self.nowhere, spare - back)
            self.give(r, 0, spare - back, (YOUNG, OLDER, ELDER))

    def plan_homes(self, r):
        """Needs first, then wants. Savings above a cushion are slowly spent."""
        p = self.p[r]
        needy = [q.n + .7 * q.kids for q in self.pots[r][0]]
        self.poor_need[r] = sum(needy)
        for c in (0, 1):
            for b, q in enumerate(self.pots[r][c]):
                heads = q.n + q.kids
                eat = q.n + .7 * q.kids
                plot = self.plot[r] * eat / max(1, self.poor_need[r]) if c == 0 else 0
                need = [max(0, eat - plot), .2 * heads, 0, .02 * heads, 0,
                        .02 * q.n + .03 * q.kids + (.2 * q.n if b == ELDER else 0)]
                cost = sum(n * x for n, x in zip(need, p))
                cushion = 1.5 * q.inc_s
                share = .97 if c == 0 else .70
                spend = share * q.inc_s + .10 * max(0, q.m - cushion)
                if c == 1 and self.o["rich"] == "hoard":
                    spend = min(spend, 3 * cost)
                if self.fear[r] > 0:
                    spend *= .8
                spend = min(max(0, q.m), max(spend, cost))
                q.spend = int(spend)
                if cost > spend:            # food first, then the rest
                    f = min(1, spend / max(1, need[FOOD] * p[FOOD]))
                    rest = (spend - f * need[FOOD] * p[FOOD]) / max(1, cost - need[FOOD] * p[FOOD])
                    q.want = [int(n * (f if g == FOOD else rest)) for g, n in enumerate(need)]
                else:
                    d = spend - cost
                    for g, s in ((FOOD, .12), (POWER, .10), (GOODS, .50), (CARE, .28)):
                        need[g] += d * s / p[g]
                    q.want = [int(n) for n in need]

    def homes(self, r, g):
        out = []
        for c in (0, 1):
            for q in self.pots[r][c]:
                def take(d, q=q):
                    q.got[g] = d
                out.append((q, q.want[g], take, None))
        return out

    def produce(self, f, n, newmade):
        lab, plant, power, ore = n
        y = f.plan
        y = min(y, int(f.K / plant), int(f.L / max(1e-9, lab * (1 - f.auto))))
        if power and f.g != POWER:
            if self.o["price"] == "open":       # a shortage only bites past half
                k = min(1.0, 2 * self.S[f.r][POWER] / max(1, self.O[f.r][POWER]))
                y = int(y * k)
            else:
                y = min(y, int(f.pw / power))
        if ore:
            y = min(y, int(f.ore / ore))
        if f.g == FOOD and self.bad_harvest[f.r] > 0:
            y = int(y * .7)
        y = max(0, y)
        u = min(f.ore, int(y * ore))
        f.ore -= u
        self.used[ORE] += u
        f.pw = 0
        f.y = y
        f.stock += y
        newmade[f.r][f.g] += y
        self.made[f.g] += y
        f.util += .3 * (y * plant / max(1, f.K) - f.util)

    def sound(self, r):
        return self.equity(r) > .08 * self.loans(r)

    def borrow(self, f, r, x, cover, value=None):
        """Lend against earnings and security, if the bank itself is sound."""
        if x <= 0:
            return
        if self.o["lend_test"]:
            if not self.sound(r):
                return
            p = self.p[r]
            worth = f.K * p[MACH] + f.stock * p[f.g] + f.ore * p[ORE] if f.g >= 0 else \
                sum(q * z for q, z in zip(f.bought, p))
            if f.prof <= 0 and f.g >= 0:
                x = min(x, int(.15 * worth) - f.debt)
            else:
                x = min(x, int(max(0, f.prof) / (cover * .012)) - f.debt, int(.6 * worth) - f.debt)
        if x > 0:
            self.lend(f, r, x)

    def owners(self, r, f, need):
        """The investment pool: savings of the rich buy in where there is profit."""
        for q in self.pots[r][1]:
            x = min(need, int(.03 * max(0, q.m - q.inc_s)))
            pay(q, f, x)
            need -= x

    def invest(self, f, n, book):
        r, g, p = f.r, f.g, self.p[f.r]
        unit = self.running(f, n)
        rent = n[1] * p[MACH]
        gain = (p[g] - unit) / rent - WEAR          # a quarter's return on a machine
        wear = f.K * WEAR
        size = max(f.K, .02 * self.made_q[r][g] * PLANT[g], 20)
        want = 0
        if gain > 0:
            want = wear + size * max(-.5 * WEAR, min(self.o["build"], .3 * (f.util - .85) + .3 * (gain - .012)))
        elif gain > -WEAR:
            want = wear * (1 + gain / WEAR)
        q = int(want)
        if q <= 0:
            return
        cost = int(q * p[MACH])
        spare = f.m - int(.6 * f.paid_wages)
        if cost > spare and gain > .012:
            self.borrow(f, r, cost - max(0, spare), 2.0)
            spare = f.m - int(.6 * f.paid_wages)
            if cost > spare and self.o["rich"] == "invest":
                self.owners(r, f, cost - max(0, spare))
                spare = f.m - int(.6 * f.paid_wages)
        q = min(q, int(max(0, spare) / p[MACH]))
        if q > 0:
            book.append((f, q, self.taker(f, "K_new", p[MACH]), gain))
        # robots, when they are cheaper than the hands they replace
        lab = n[0]
        free = self.o["robots"] == "free"
        robot = 0 if free else ROBOT_POWER * lab * p[POWER] + ROBOT_PLANT * PLANT[g] * (WEAR + .012) * p[MACH]
        limit = .999 if free else 1 - MINDERS[g] * self.o["minders"]
        f.auto = min(limit, max(0, f.auto + (.002 if robot < .9 * lab * self.w[r] else -.002)))

    def trade(self, r, books):
        """Merchants buy where it is cheap, pay, and own the goods on the way."""
        M, p = self.merch[r], self.p
        purse, short = max(0, M.m) * .8, 0
        for (a, g), q in M.flow.items():
            if self.embargo[r] > 0 or self.embargo[a] > 0:
                M.flow[a, g] = 0.0
                continue
            swap = self.rate[a] / self.rate[r] * (1 + self.o["fx_cut"])     # the changers' living
            land = p[a][g] * swap * (1 + FREIGHT[g])
            if self.o["trade"] == "forced":
                q = .35 * self.made_q[a][g]
            else:
                full = M.bought[g] > 1.5 * q + 50
                if p[r][g] > 1.05 * land and not full:
                    q = q * 1.2 + .005 * self.made_q[a][g]
                elif p[r][g] < land or full:
                    q *= .85
            short += max(0, int(3 * q * land - purse))
            q = min(q, purse / (3 * land))
            M.flow[a, g] = q
            n = min(int(q), int(self.fx[a].m * .3 / p[a][g]))
            if n <= 0:
                continue

            def take(d, g=g, a=a, swap=swap):
                # the changers pay the seller in his money and take ours for it
                M.transit[g] += d
                self.used[g] -= d
                cost = int(d * p[a][g] * swap)
                M.cost += cost
                pay(M, self.fx[r], cost)
                x = min(int(cost * FREIGHT[g]), max(0, M.m))    # crews and dockers
                M.cost += x
                pay(M, self.nowhere, x)
                self.give(r, 0, x)
                self.shipped[a][g] += d
            books[a][g].append((self.fx[a], n, take, None))
        if short and M.prof >= 0:           # good trade and no money for it: borrow, or sell shares
            self.borrow(M, r, short, 1.2)
            if self.o["rich"] == "invest":
                self.owners(r, M, short)

    def clear_forced(self, a, g, orders):
        """Exports take first claim on every shelf, paid for or not."""
        S = sum(f.stock for f in self.byrg[a][g])
        for M, n, take, _ in orders:
            n = min(n, S // 2)
            for f in self.byrg[a][g]:
                q = n * f.stock // max(1, S)
                f.stock -= q
                x = min(int(q * self.p[a][g]), max(0, M.m))
                pay(M, f, x)
                f.sales += x
                self.used[g] += q
                take(q)
            S = sum(f.stock for f in self.byrg[a][g])

    def settle(self, f, n):
        """Interest, tax, dividends, and failure."""
        r, o = f.r, self.o
        B = self.bank[r]
        wear = int(f.K * WEAR + self.rng.random())
        f.K -= wear
        self.lost[MACH] += wear
        profit = f.sales - f.cost - wear * self.p[r][MACH]
        f.prof += .15 * (profit - f.prof)
        due = int(f.debt * .012)
        if not o["lend_test"] and f.m < due:
            self.lend(f, r, due - f.m)          # the old fault: borrow the interest
        x = min(due, max(0, f.m))
        pay(f, B, x)
        f.missed = f.missed + 1 if x < due else 0
        if profit > due:
            t = min(int((profit - due) * .2), max(0, f.m))
            pay(f, self.gov[r], t)
            self.ptax[r] += t
        keep = int(1.1 * f.paid_wages + .5 * f.cost + 1)
        over = f.m - keep
        if over > 0:
            back = min(int(over * .15), f.debt)
            f.debt -= back
            pay(f, B, back)
            d = int((over - back) * .5)
            pay(f, self.nowhere, d)
            tax = d * 3 // 10
            pay(self.nowhere, self.gov[r], tax)
            self.ptax[r] += tax
            self.give(r, 1, d - tax, (YOUNG, OLDER, ELDER))
        if f.missed >= 4 and o["default"]:
            self.fail(f)

    def fail(self, f):
        """Its machines go to a rival or a new owner; the lender takes the loss."""
        r, g, p = f.r, f.g, self.p[f.r]
        worth = int(.4 * (f.K * p[MACH] + f.stock * p[g] + f.ore * p[ORE]))
        rivals = [h for h in self.byrg[r][g] if h is not f and h.prof > 0
                  and h.m > worth + 1.5 * h.paid_wages]
        why = "nobody bought enough" if self.S[r][g] > 2 * self.O[r][g] else \
            "costs ran above the price" if f.prof < 0 else "its debts outgrew its earnings"
        if rivals:
            h = max(rivals, key=lambda h: h.m)
            pay(h, self.bank[r], min(worth, f.debt))
            loss = f.debt - min(worth, f.debt)
            h.K, h.stock, h.ore = h.K + f.K, h.stock + f.stock, h.ore + f.ore
            f.K = f.stock = f.ore = 0
            who = f"No. {h.no}"
        else:
            paid = 0
            for q in self.pots[r][1]:
                x = max(0, min(int(q.m * .05), (min(worth, f.debt) - paid)))
                pay(q, self.bank[r], x)
                paid += x
            loss = f.debt - paid
            who = "new owners"
        self.note("bankruptcy", r, f"{NAMES[g]} works No. {f.no}: {why}; owed {f.debt:,}, "
                  f"lender lost {loss:,}, taken by {who}")
        self.fails[r] += 1
        f.debt, f.missed, f.prof = 0, 0, 0.0

    def settle_merchant(self, r):
        M, B = self.merch[r], self.bank[r]
        due = int(M.debt * .012)
        x = min(due, max(0, M.m))
        pay(M, B, x)
        profit = M.sales - M.cost
        M.prof += .15 * (profit - M.prof)
        stock = sum(q * z for q, z in zip(M.bought, self.p[r]))
        keep = int(3 * sum(q * self.p[a][g] for (a, g), q in M.flow.items()) + .02 * self.wagebill[r])
        if M.m > 2 * keep:
            d = (M.m - 2 * keep) // 4
            back = min(d, M.debt)
            M.debt -= back
            pay(M, B, back)
            pay(M, self.nowhere, d - back)
            self.give(r, 1, d - back, (YOUNG, OLDER, ELDER))
        for g in range(6):                      # a twentieth of old cargo spoils
            z = M.bought[g] // 20 if g == FOOD else 0
            M.bought[g] -= z
            self.lost[g] += z

    def change_money(self, r):
        """A region that buys more than it sells piles up its own money abroad."""
        if self.o["money"] == "one":
            return
        m, want = self.fx[r].m, .12 * self.wagebill[r] + 1
        buys = self.level(r) * self.rate[r] / (sum(self.level(s) * self.rate[s] for s in range(3)) / 3)
        # too much of it in the till makes it cheaper; what it buys at home pulls it back
        o = self.o
        self.rate[r] *= math.exp(-o["fx_stock"] * (m - want) / (m + want) - .03 * math.log(buys)
                                 - o["fx_flow"] * max(-1, min(1, (m - self.fx_was[r]) / want)))
        self.fx_was[r] = m

    def level(self, r):
        """What a fixed basket of things that can be shipped costs here."""
        return sum(self.p[r][g] / self.base[g] for g in TRADED)

    def bank_round(self, r):
        o, B = self.o, self.bank[r]
        L, E = self.loans(r), self.equity(r)
        if o["bank_pays_out"] and E > .12 * L:
            d = int((E - .12 * L) * .25)
            pay(B, self.nowhere, d)
            self.give(r, 1, d, (YOUNG, OLDER, ELDER))
        if E < 0 and o["default"]:              # the bank has failed: savers pay
            hole = int(.05 * L) - E
            held = [q for c in (0, 1) for q in self.pots[r][c]] + \
                [f for f in self.firms if f.r == r] + [self.merch[r]]
            have = sum(max(0, a.m) for a in held)
            k = min(.5, hole / max(1, have))
            for a in held:
                pay(a, B, int(max(0, a.m) * k))
            self.note("bank failure", r, f"losses passed its capital; savers lost {k:.1%}")
            self.bankfails[r] += 1

    # ---- people ----------------------------------------------------------
    def birthdays(self):
        rng = self.rng

        def some(x):
            return int(x) + (rng.random() < x - int(x))
        moved = []
        for r in range(3):
            real = self.living(r)
            self.mood[r] = .9 * self.mood[r] + rng.gauss(0, .05)
            room = .3 * (1 - sum(map(sum, self.ppl[r])) / HEADS[r])
            aim = 1.7 + 2.6 * math.exp(-2.2 * real) + self.mood[r] + max(-.3, min(.5, room))
            self.tfr[r] += .05 * (aim - self.tfr[r])
            for c in (0, 1):
                a, pots = self.ppl[r][c], self.pots[r][c]
                met = [q.met for q in pots]
                hard = 1 + 1.2 * math.exp(-2.5 * real)
                if self.plague[r] > 0:
                    hard *= 1.6
                dead_old = 0
                for age in range(111):
                    n = a[age]
                    if not n:
                        continue
                    b = 0 if age < 40 else 1 if age < 65 else 2
                    q = 3.2e-5 * math.exp(.094 * age) * hard + (.004 * hard if age < 2 else 0)
                    q = min(1.0, q)
                    lack = max(0.0, .85 - met[b])
                    qh = min(1 - q, .6 * lack ** 1.5)
                    d = min(n, some(n * q))
                    h = min(n - d, some(n * qh))
                    a[age] -= d + h
                    self.died += d + h
                    self.hungry_deaths += h
                    self.hq[r] += h
                    if age >= 65:
                        dead_old += d + h
                e = pots[ELDER]                 # estates go to the next in line
                pay(e, pots[OLDER], e.m * min(dead_old, e.n) // max(1, e.n))
                to_old, to_mid = a[64], a[39]
                pay(pots[OLDER], e, pots[OLDER].m * min(to_old, pots[OLDER].n) // max(1, pots[OLDER].n))
                pay(pots[YOUNG], pots[OLDER], pots[YOUNG].m * min(to_mid, pots[YOUNG].n) // max(1, pots[YOUNG].n))
                births = some(sum(a[18:40]) * self.tfr[r] / 44)
                self.born += births
                top = a[110] + a[109]
                a[1:] = a[:-1]
                a[110] = top
                a[0] = births
            self.plague[r] = max(0, self.plague[r] - 1)
        for r in range(3):                      # the young move towards better lives
            for s in range(3):
                if s == r or self.embargo[r] > 0 or self.embargo[s] > 0:
                    continue
                gap = math.log(max(.01, self.living(s)) / max(.01, self.living(r)))
                if gap <= .1:
                    continue
                q, n = self.pots[r][0][YOUNG], 0
                for age in range(18, 40):
                    k = int(self.ppl[r][0][age] * min(.02, .002 * gap))
                    self.ppl[r][0][age] -= k
                    self.ppl[s][0][age] += k
                    n += k
                x = max(0, q.m) * n // max(1, q.n)
                y = min(int(x * self.rate[r] / self.rate[s]), self.fx[s].m // 4)
                pay(q, self.fx[r], x)
                pay(self.fx[s], self.pots[s][0][YOUNG], y)
        self.count_heads()

    def living(self, r):
        """What a head uses up, in goods at fixed prices. North at the start is about 1."""
        tot = sum(q.got[g] * self.base[g] for c in (0, 1) for q in self.pots[r][c]
                  for g in range(6))
        tot += self.plot[r] * self.base[FOOD]
        return tot / max(1, sum(map(sum, self.ppl[r]))) / 700

    def progress(self):
        best = max(self.tech)
        for r in range(3):
            open_ = .3 if self.embargo[r] > 0 else 1.0
            gap = best / self.tech[r] - 1
            self.tech[r] *= 1 + self.o["growth"] * (.6 if gap > .02 else 1) + .012 * min(gap, 1) * open_
            for d in (self.embargo, self.bad_harvest, self.fear):
                d[r] = max(0, d[r] - 1)

    def shocks(self):
        for r in range(3):
            x = self.rng.random()
            if x > .06:
                continue
            self.last_shock[r] = self.t
            if x < .018:
                self.bad_harvest[r] = 1
                self.note("harvest failure", r, "a third of the crop lost for a year")
            elif x < .028:
                hit = 0
                for f in self.byrg[r][POWER]:
                    d = f.K * 3 // 10
                    f.K -= d
                    self.lost[MACH] += d
                self.note("grid failure", r, "three in ten power stations ruined")
            elif x < .038:
                self.embargo[r] = self.rng.randint(3, 8)
                self.note("embargo", r, f"no trade in or out for {self.embargo[r]} years")
            elif x < .048:
                self.plague[r] = 2
                self.note("epidemic", r, "death rates up by six tenths for two years")
            else:
                self.fear[r] = 2
                self.note("loss of nerve", r, "households spend a fifth less for two years")

    # ---- the count -------------------------------------------------------
    def check(self):
        accts = [q for r in self.pots for c in r for q in c] + self.gov + self.bank + \
            self.fx + self.firms + self.merch + [self.nowhere]
        assert sum(a.m for a in accts) == 0, "money"
        for r in range(3):          # each region's money on its own, but for one step
            mine = [q for c in self.pots[r] for q in c] + [f for f in self.firms if f.r == r]
            mine += [self.gov[r], self.bank[r], self.merch[r], self.fx[r]]
            assert self.o["price"] == "open" or sum(a.m for a in mine) == 0, "a region's money"
        if self.o["price"] != "open":
            assert self.nowhere.m == 0, ("money stuck nowhere", self.nowhere.m)
            now = self.count_goods()
            for g in range(6):
                assert now[g] == self.goods0[g] + self.made[g] - self.used[g] - self.lost[g], NAMES[g]
        assert self.total_heads() == self.heads0 + self.born - self.died, "people"

    def record(self):
        row = dict(year=self.year())
        out, val = [], []
        for r in range(3):
            made = self.made_q[r]
            final = [made[g] for g in range(6)]
            final[ORE] = 0
            final[POWER] = made[POWER] * .5
            out.append(sum(final[g] * self.base[g] for g in range(6)))
            val.append(4 * sum(final[g] * self.p[r][g] for g in range(6)) * self.rate[r])
        W = sum(out) or 1
        cash = [[sum(max(0, q.m) for q in self.pots[r][0]), sum(max(0, q.m) for q in self.pots[r][1]),
                 sum(max(0, f.m) for f in self.firms + self.merch if f.r == r),
                 max(0, self.gov[r].m), max(0, self.fx[r].m)] for r in range(3)]
        money = sum(sum(c) * x for c, x in zip(cash, self.rate))
        row.update(
            out=out, share=[x / W for x in out], heads=[sum(map(sum, x)) for x in self.ppl],
            living=[self.living(r) for r in range(3)], jobless=self.jobless[:],
            debt=[self.loans(r) * self.rate[r] / max(1, val[r]) for r in range(3)],
            real=[[self.p[r][g] / self.w[r] / self.start_p[r][g] * self.tech[r] / SKILL[r]
                   for g in range(6)] for r in range(3)],
            wage=self.w[:], price=[x[:] for x in self.p], fill=[x[:] for x in self.fill],
            speed=sum(val) / max(1, money), money=money,
            treasury=sum(c[3] * x for c, x in zip(cash, self.rate)) / max(1, money),
            rich=sum(c[1] * x for c, x in zip(cash, self.rate)) / max(1, money),
            rate=self.rate[:],
            hungry=self.hq[:], fails=sum(self.fails), bankfails=sum(self.bankfails),
            made=[x[:] for x in self.made_q], tfr=self.tfr[:],
            auto=[sum(f.auto * f.K for f in self.firms if f.r == r) /
                  max(1, sum(f.K for f in self.firms if f.r == r)) for r in range(3)],
            shock=[self.t - s < 40 for s in self.last_shock],
            trade=sum(self.shipped[r][g] * self.base[g] for r in range(3) for g in TRADED)
            / max(1, sum(4 * self.made_q[r][g] * self.base[g] for r in range(3) for g in TRADED)),
            foodout=[self.shipped[r][FOOD] for r in range(3)],
            nowhere=-self.nowhere.m, conjured=sum(a * b for a, b in zip(self.conjured, self.base))
            / max(1, sum(a * b for a, b in zip(self.made, self.base))))
        self.hist.append(row)
        self.hq = [0] * 3
        self.shipped = [[0] * 6 for _ in range(3)]

    def run(self, years=YEARS + WARM):
        self.hq, self.fails, self.bankfails = [0] * 3, [0] * 3, [0] * 3
        self.shipped = [[0] * 6 for _ in range(3)]
        for _ in range(years * 4):
            self.ptax = [0] * 3
            self.step()
            self.profit_tax = self.ptax
        return self


# ---- pass marks, written before the first run ------------------------------
def verdict(w):
    """Reasons this run is not sane. An empty list is a pass."""
    H, bad = w.hist, []

    def first(name, test):
        for h in H[WARM:]:
            x = test(h)
            if x:
                bad.append(f"{name} {h['year']:.0f} ({x})")
                return
    first("debt above 5 years' output", lambda h: max(h["debt"]) > 5 and
          f"{REGIONS[h['debt'].index(max(h['debt']))]} {max(h['debt']):.0f}")
    first("one region makes over 90%", lambda h: max(h["share"]) > .9 and
          REGIONS[h["share"].index(max(h["share"]))])
    first("half the world out of work", lambda h: sum(j * n for j, n in zip(h["jobless"], h["heads"]))
          / sum(h["heads"]) > .5 and "jobless")
    for r in range(3):
        first("famine without a shock", lambda h: h["hungry"][r] > .005 * h["heads"][r] and
              not h["shock"][r] and REGIONS[r])
        first("starved while exporting food", lambda h: h["hungry"][r] > .005 * h["heads"][r] and
              h["foodout"][r] > .1 * h["heads"][r] and REGIONS[r])
    for g in range(6):
        first("price ran away", lambda h: any(not .05 < h["real"][r][g] < 20 for r in range(3)) and NAMES[g])
        run = 0
        for h in H[WARM:]:
            run = run + 1 if any(h["fill"][r][g] < .5 for r in range(3)) else 0
            if run >= 3:
                bad.append(f"shelf half empty 3 years {h['year']:.0f} ({NAMES[g]})")
                break
        first("nobody makes it", lambda h: sum(h["made"][r][g] for r in range(3)) <
              .02 * sum(H[WARM]["made"][r][g] for r in range(3)) and NAMES[g])
    peak = 0
    for h in H[WARM:]:
        now = sum(a * b for a, b in zip(h["living"], h["heads"])) / max(1, sum(h["heads"]))
        peak = max(peak, now)
        if now < .5 * peak:
            bad.append(f"living halved {h['year']:.0f}")
            break
    v0 = H[WARM]["speed"]
    first("money stopped or raced", lambda h: not v0 / 4 < h["speed"] < v0 * 4 and
          f"{h['speed'] / v0:.2f} of its old speed")
    run = 0                 # this mark was added late: see the note at the top
    for h in H[WARM:]:
        run = run + 1 if h["trade"] < .001 else 0
        if run >= 10:
            bad.append(f"trade died {h['year']:.0f}")
            break
    if w.nowhere_goods[FOOD] or w.nowhere.m:
        bad.append("money or goods from nowhere")
    return bad


VARIANTS = [
    ("A  stock prices, all honest brakes", {}),
    ("A0 A with no shocks", dict(shocks=False)),
    ("B  bounded prices, real goods and money", dict(price="bounded")),
    ("B2 bounded prices, but round today's cost", dict(price="cost")),
    ("C  bounded prices, open books", dict(price="open")),
    ("D  A, but interest is never paid back out", dict(bank_pays_out=False)),
    ("E  A, but treasuries hoard", dict(treasury="hoards")),
    ("F  A, but the rich hoard", dict(rich="hoard")),
    ("G  A, but anybody may borrow, nobody fails", dict(lend_test=False, default=False)),
    ("H  A, but robots need nothing", dict(robots="free")),
    ("H2 A, but robots can do nearly everything", dict(minders=.2)),
    ("I  A, but exports are served first", dict(trade="forced")),
    ("J  A, but prices and wages hardly move", dict(price_speed=.01, wage_speed=.005)),
    ("K  A, but shortages are served in a fixed queue", dict(sharing="queue")),
    ("L  A, but exchange rates never move", dict(money="one")),
    ("M  A, but no growth in know-how", dict(growth=0.0)),
]


def one(job):
    name, kw, seed = job
    try:
        w = World(seed, **kw).run()
        return name, seed, verdict(w), w.hist[-1], w.log, w.hist
    except Exception as e:                      # a crash is a result, not a pass
        return name, seed, [f"stopped: {type(e).__name__} {e}"], None, [], []


def table(variants=VARIANTS, seeds=range(1, 7)):
    jobs = [(n, k, s) for n, k in variants for s in seeds]
    with ProcessPoolExecutor(8) as ex:
        res = list(ex.map(one, jobs))
    for name, _ in variants:
        rows = [x for x in res if x[0] == name]
        ok = sum(not x[2] for x in rows)
        print(f"\n{name}: {ok} of {len(rows)} sane")
        seen = {}
        for x in rows:
            for b in x[2]:
                seen.setdefault(b.split(" 2")[0], {}).setdefault(x[1], b)
        for k, v in seen.items():
            print(f"    in {len(v)} runs, first {min(v.values(), key=lambda s: s[len(k):])}")
        ends = [x[3] for x in rows if x[3]]
        if ends:
            def mid(f):
                return sorted(f(e) for e in ends)[len(ends) // 2]
            print("    2180: people %.2fm, living N/E/S %s, share %s, debt %.1f yrs, jobless %.0f%%,"
                  " treasuries hold %.0f%%, rich %.0f%%, failures %d firms %d banks, trade %.1f%%, conjured %.0f%%; %d runs lost a region for good" % (
                      mid(lambda e: sum(e["heads"])) / 1e6,
                      "/".join(f"{mid(lambda e: e['living'][r]):.2f}" for r in range(3)),
                      "/".join(f"{mid(lambda e: e['share'][r]):.0%}" for r in range(3)),
                      mid(lambda e: max(e["debt"])), 100 * mid(lambda e: max(e["jobless"])),
                      100 * mid(lambda e: e["treasury"]), 100 * mid(lambda e: e["rich"]),
                      mid(lambda e: e["fails"]), mid(lambda e: e["bankfails"]),
                      100 * mid(lambda e: e["trade"]), 100 * mid(lambda e: e["conjured"]),
                      sum(min(e["living"]) < 1 or sum(e["heads"]) < 6e5 for e in ends)))
    return res


if __name__ == "__main__":
    if sys.argv[1:2] == ["why"]:
        w = World(int(sys.argv[2]) if len(sys.argv) > 2 else 1).run()
        for y, kind, r, text in w.log:
            print(f"{y:8.2f}  {r:6}{kind}: {text}")
        print(verdict(w) or "sane")
    elif sys.argv[1:2] == ["fresh"]:
        table(VARIANTS[:1], range(101, 141))
    elif sys.argv[1:2] == ["nudge"]:
        table([(f"prices {p}, wages {w}", dict(price_speed=p, wage_speed=w))
               for w in (.025, .05, .1) for p in (.06, .12, .24)])
    else:
        table()
