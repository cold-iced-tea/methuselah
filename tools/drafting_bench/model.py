"""The sums of the drafting bench: parts, designs, buyers, rivals. Money is scrip; G marks a guess.

Prices of water, shifts, berths and boats: docs/places/pay-and-prices.md and port-ledger.md.
Part prices: parts.py, provisional. The physics of heat: tools/steam_thruster_trade.py.
"""
from dataclasses import dataclass, replace
from itertools import product

from parts import PARTS

SHIFT, HOUR = 275, 275 / 8
TEST = 1.05                                     # G testing and freight on each set
JET = 2 * .7 * 2e6                              # 2 MW of steam at 70%
HEATS, CORES, MENDS = ("cool", "middle", "hot"), (1, 2), ("opens", "sealed")
DESIGNS = tuple(product(HEATS, CORES, MENDS))
STOCK = ("middle", 1, "opens")
MARGINS = (.05, .15, .30)
UPKEEP = {"opens": 120, "sealed": 30}           # G hours a year


@dataclass(frozen=True)
class Module:
    name: str
    parts: dict                                 # how many of each, apart from plate and cores
    hours: int                                  # G to build the first one
    plate: dict                                 # tonnes of plate, by heat
    tonnes: dict                                # weight, by heat
    life: dict                                  # G hours a core lasts, by heat
    mtbf: dict                                  # G hours between breakdowns, by heat


THRUSTER = Module("thruster", dict(pump=1, valve=4, seals=4, wiring=2, board=1), 500,
                  dict.fromkeys(HEATS, 4), dict.fromkeys(HEATS, 5),
                  dict(cool=6_000, middle=4_000, hot=2_000), dict(cool=20_000, middle=12_000, hot=6_000))
# a cooler run hotter needs less panel for the same heat (area falls as the fourth power: 500, 550, 600 K)
COOLER = Module("cooler", dict(pump=1, valve=4, seals=4, wiring=1, board=1), 300,
                dict(cool=3, middle=2, hot=1.4), dict(cool=5, middle=3.5, hot=2.4),
                dict(cool=105_000, middle=70_000, hot=35_000), dict(cool=200_000, middle=120_000, hot=60_000))
MODULES = {m.name: m for m in (THRUSTER, COOLER)}
EXHAUST = dict(cool=3_100, middle=3_500, hot=3_900)


@dataclass(frozen=True)
class World:
    water: int = 16                             # a tonne at Ceres, bulk
    plate: int = 1                              # times the usual price
    recall: bool = False                        # Kipevu's cores are cracking
    copied: tuple = ()                          # (module, design) Kipevu has copied from you
    licensed: tuple = ()                        # (module, design) Halloran-Reyes makes, sealed, on your licence


def core():
    return 2 * PARTS["exchanger"]


def build_cost(module, design, world, made=0, slow=1):
    """Parts at shelf price, labour that falls 15% each time the count doubles, and testing."""
    heat, cores, _ = design
    labour = module.hours * slow * max(.4, (made + 1) ** -.2345) * HOUR
    parts = sum(n * PARTS[p] for p, n in module.parts.items())
    return (parts + module.plate[heat] * PARTS["plate"] * world.plate + cores * core() + labour) * TEST


@dataclass(frozen=True)
class Use:
    """How one customer will really use the thing."""
    kind: str
    module: str
    sets: int
    hours: float                                # a year, at middle heat
    water: float                                # a tonne, where they are
    weight: float                               # what a tonne costs them a year
    day: float                                  # a lost day
    strand: float                               # it stops and there is one core
    limp: float                                 # it stops and there are two
    away_sealed: float                          # getting a sealed set mended
    away_unable: float                          # getting an open one mended when nobody aboard can
    able: bool
    hour: float                                 # an hour of their own people
    cash: float                                 # the worst day they can stand
    note: float                                 # share of the price paid each year
    budget: float


@dataclass(frozen=True)
class Offer:
    maker: str
    design: tuple
    price: float
    life: float                                 # hours a core is said to last
    fee: float = 0                              # a lease: nothing down, and this much a year on top
    risk: float = 1


def yearly(use, offer):
    """What an offer costs this customer in a year, line by line, and the worst single day."""
    heat, cores, mend = offer.design
    m, opens = MODULES[use.module], offer.design[2] == "opens"
    hours, water, days = use.hours, 0, 0
    if m is THRUSTER:                           # hotter: less water, less push, longer burns
        tonnes = use.hours * JET / 3_500**2 * 3.6 * 3_500 / EXHAUST[heat] / (.98 if opens else 1)
        hours = tonnes / (JET / EXHAUST[heat]**2 * 3.6)
        water, days = tonnes * use.water, hours / 24 * use.day * .8
    away = use.away_sealed if not opens else 0 if use.able else use.away_unable
    worst = (use.strand if cores == 1 else use.limp) + away
    lines = dict(price=offer.price * use.note + offer.fee, water=water, days=days, weight=m.tonnes[heat] * use.weight,
                 cores=hours / offer.life * (core() + 2 * SHIFT + away),
                 hands=UPKEEP[mend] * use.hour * (3 if opens and not use.able else 1),
                 stops=hours / m.mtbf[heat] * offer.risk * worst)
    return lines, worst


def rivals(use, world):
    """Everybody's price is at least its parts and labour."""
    m, out = MODULES[use.module], []

    def add(maker, d, margin, fee=0):
        out.append(Offer(maker, d, build_cost(m, d, world, 500) * margin, m.life[d[0]], fee,
                         3 if world.recall and maker == "Kipevu" else 1))
    add("Kipevu", STOCK, 1.12)
    add("Halloran-Reyes", ("middle", 1, "sealed"), 1.15, 6_000)     # G half their yard's yearly fee
    if world.copied and world.copied[0] == m.name:
        add("Kipevu", world.copied[1], 1.12)
    if world.licensed and world.licensed[0] == m.name:
        add("Halloran-Reyes", world.licensed[1][:2] + ("sealed",), 1.15, 6_000)
    return out


def judge(use, offer, trust=0):
    """(cannot stand its worst day, cannot pay for it, what it costs a year, offer, the lines, worst day)"""
    lines, worst = yearly(use, offer)
    return worst > use.cash, offer.price > use.budget and not offer.fee, sum(lines.values()) * (1 - .02 * trust), offer, lines, worst


def away(use, offer):
    """Getting it mended, once."""
    return use.away_sealed if offer.design[2] == "sealed" else 0 if use.able else use.away_unable


def pick(rows):
    """The customer's choice: what they can stand, then what they can pay, then the cheapest year."""
    return min((r for r in rows if not r[0] and not r[1]), key=lambda r: r[2], default=None)


def decide(use, world, offer, trust=0):
    rows = ([judge(use, offer, trust)] if offer else []) + [judge(use, o) for o in rivals(use, world)]
    return pick(rows), rows


# ---- the customers. Each kind has a usual way of living, and people who do not live that way
def draw(kind, rng, world, module=None):
    pick, u = rng.random, rng.uniform
    s = SHIFT
    module = "cooler" if kind in ("clinic", "claim") else module or "thruster"
    usual = build_cost(MODULES[module], STOCK, World(), 500)            # what they have seen such things go for
    if kind == "boat":                          # port-ledger.md: 1,600 t a year, 7.7 shifts a day; family-ship.md: 90 in the box
        able, poor = pick() < .55, pick() < .5
        return Use(kind, module, 1, u(1_500, 2_300) if module == "thruster" else u(4_000, 7_000),
                   world.water, 0, 7.7 * s, u(98, 130) * s, u(10, 20) * s, 38 * s, 38 * s, able, HOUR,
                   (u(62, 95) if poor else u(180, 260)) * s, .149, u(1.5, 2) * usual)
    if kind == "fleet":                         # G two sets a ship, a tug on call; half the crews mend under way
        able, far, board = pick() < .5, pick() < .5, pick() < .6
        return Use(kind, "thruster", 2, u(150, 500), world.water, 0, 0, u(18, 32) * s, u(8, 12) * s,
                   (u(45, 60) if far else 6) * s, 12 * s, able, HOUR * (1 if able else u(1.5, 3)),
                   (u(22, 40) if board else 400) * s, .12, u(1.5, 2) * usual)
    if kind == "rock":                          # Hungaria: every tonne of water comes from Mars (price G)
        able, near = pick() < .6, pick() < .5
        return Use(kind, module, 1, u(12, 60) if module == "thruster" else u(3_000, 6_000),
                   u(1_200, 4_500), 0, 2 * s, (u(20, 40) if near else u(140, 220)) * s, u(8, 15) * s,
                   u(90, 160) * s, 30 * s, able, HOUR, (u(60, 110) if pick() < .6 else u(230, 300)) * s, .149, u(1.5, 2) * usual)
    if kind == "clinic":                        # a cold room for medicines, all year round
        able, spare = pick() < .4, pick() < .45
        return Use(kind, "cooler", 1, 8_760, world.water, 0, 0, (u(6, 15) if spare else u(200, 450)) * s, u(5, 9) * s,
                   4 * s, 14 * s, able, HOUR, u(90, 150) * s, .12, u(1.5, 2) * usual)
    if kind == "claim":                         # a prospector: hauling costs 1,126 a tonne (claims), several times a year
        able, friend = pick() < .6, pick() < .45
        return Use(kind, "cooler", 1, u(4_500, 8_000), world.water, 1_126 * u(1, 9), 0, (u(20, 45) if friend else u(240, 380)) * s,
                   u(12, 25) * s, u(50, 70) * s, u(40, 60) * s, able, HOUR, u(90, 180) * s, .22, u(1.5, 2) * usual)
    raise ValueError(kind)


KINDS = ("boat", "fleet", "rock", "clinic", "claim")
WORLDS = (World(), World(water=240), World(plate=5), World(recall=True), World(copied=("thruster", ("cool", 2, "opens"))))


def heat_matters(use, world):
    """Nandi asks about heat only when it is worth asking: dear water, dear plate, or a panel somebody has to carry."""
    return use.water >= 100 if use.module == "thruster" else use.weight > 0 or world.plate > 1


CLARITY = ((0, .25), (1, .45), (2, .62), (4, .76), (7, .88), (11, .95))     # craft's ranks; the counts are G


def width(made):
    """Half the width of an honest guess, for somebody who has made this many."""
    return (1 - [c for n, c in CLARITY if made >= n][-1]) / 2


def guess(truth, lean, made):
    """A range that always holds the truth. lean, -1 to 1, is which way this yard guesses wrong."""
    w = width(made)
    mid = truth * (1 + lean * w / 2)
    return mid * (1 - w), mid * (1 + w)


def ours(use, design, margin, world, life=None, made=0):
    m = MODULES[use.module]
    return Offer("you", design, build_cost(m, design, world, made) * (1 + margin), life or m.life[design[0]])
