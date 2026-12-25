#!/usr/bin/env python3
"""The sums behind docs/research/gearcity.md. Standard library only, about a second.

A small Ceres yard designs a 2 MW, 5 t steam thruster set and answers three questions:
how hot, what happens when it quits, who mends it. Two buyers judge it by their own use.
G marks a guess. Money is scrip; a yard shift is 275 for eight hours.

Run:  python3 tools/steam_thruster_trade.py
      python3 tools/steam_thruster_trade.py --yard DIR    also checks yard's price list,
      where DIR holds methuselah/yard (it is on branch cold-iced-tea/part-yard)
"""
import random
import sys
from itertools import product
from math import log2

SHIFT, HOUR = 275, 275 / 8
WATER = 16                                  # a tonne, bulk: pay-and-prices.md
JET = 2 * 0.7 * 2e6                         # 2 x 70% x 2 MW: family-ship.md

# ---- the parts, at yard's shelf prices (methuselah/yard/catalog.py)
BODY = {"pump": (22_000, 1), "valve": (5_200, 4), "seal set": (650, 4), "bus harness": (14_000, 2),
        "control board": (19_000, 1), "plate, 1 t": (18_000, 4)}
CORE = 2 * 24_000                           # G two stock heat exchangers stand in for a steam heater
BODY_COST = sum(p * n for p, n in BODY.values())

# ---- the three questions
HEAT = {"cool": (3_100, 6_000, 20_000),     # exhaust m/s (ships.md: 3,100 to 4,100), G core life h, G hours per failure
        "middle": (3_500, 4_000, 12_000),   # 3,500 is the family ship's
        "hot": (3_900, 2_000, 6_000)}
CORES = {"one core": 1, "two cores": 2}
MEND = {"opens": (120, 0.02, 0),            # G owner's hours a year, G water and thrust lost at the joints, G yard days a repair
        "sealed": (30, 0.00, 3)}

# ---- the buyers. hours: thrust a year. day: what a lost day costs. strand / limp: scrip when it quits with one core / two
BOAT = dict(name="boat family", water_t=1_433 / 55 * 61.2, day=7.7 * SHIFT, sold=.8, berth=5 * SHIFT,   # port-ledger.md
            strand=(77 + 5 * 7.7) * SHIFT, limp=2 * 7.7 * SHIFT,    # G a far tow and five lost days; or two lost days
            cash=90 * SHIFT, misfit=0)                              # family-ship.md: the cash box
MARS = dict(name="Mars fleet", water_t=100 * JET / 3_500**2 * 3.6, day=0, sold=0, berth=5 * SHIFT,       # G 100 h a year
            strand=20 * SHIFT, limp=20 * SHIFT, cash=1e12, misfit=5_200)   # G three other sets still work, so it hires a tug; CN-9 collar
NOTE = .08 / (1 - 1.08**-10)                # 8% over ten years: the family's own note


def price(cores, units, parts, margin, design=0, hours=500):
    """makers' rules: Wright's law at 0.85 with a floor of 0.40, and 14% for testing and freight. G 500 hours."""
    labour = hours * max(.40, units ** log2(.85)) * HOUR
    return ((BODY_COST + cores * CORE) * parts + labour + design) * 1.14 * (1 + margin)


def year(b, heat, cores, mend, cost, licence=0, water=WATER, heats=HEAT, mends=MEND):
    """What the set costs this buyer in a year, and the worst single day."""
    ve, life, mtbf = heats[heat]
    hands, loss, days = mends[mend]
    tonnes = b["water_t"] * 3_500 / ve / (1 - loss)
    hours = tonnes * 1_000 / (JET / ve**2) / 3_600      # hotter means less water AND less push, so longer
    away = days * (b["day"] + b["berth"])
    quits = (b["strand"] if cores == 1 else b["limp"]) + away
    bill = {"note": (cost + b["misfit"]) * NOTE, "water": tonnes * water, "days under thrust": hours / 24 * b["day"] * b["sold"],
            "new cores": hours / life * (CORE + 2 * SHIFT + away), "hands": hands * HOUR, "breakdowns": hours / mtbf * quits, "licence": licence}
    return sum(bill.values()), quits, bill


def ours(cores):                            # tenth set, 10% parts handling (yard), G 400 shifts of design over 20 sets
    return price(cores, 10, 1.10, .10, 400 * SHIFT / 20)


def rank(b, **k):
    rows = [(year(b, h, CORES[c], m, ours(CORES[c]), **k)[:2], (h, c, m)) for h, c, m in product(HEAT, CORES, MEND)]
    return sorted(rows)


# ---- G the makers. Kipevu: open, one model, own parts at 80% of shelf, 15.86% margin (kipevu.md). HR: locked, 36-month credit
KIPEVU = dict(heat="middle", cores=1, mend="opens", cost=price(1, 500, .80, .1586))
HR = dict(heat="hot", cores=1, mend="sealed", cost=price(1, 2_000, .90, .1586), licence=12_000)

if __name__ == "__main__":
    print(f"parts: body {BODY_COST:,}, a core {CORE:,} | our price: one core {ours(1):,.0f}, two {ours(2):,.0f}"
          f" | Kipevu {KIPEVU['cost']:,.0f} | Halloran-Reyes {HR['cost']:,.0f} and 12,000 a year")
    for h, (ve, *_) in HEAT.items():
        print(f"  {h:<7}{JET / ve:5.0f} N, {JET / ve**2 * 3.6:.2f} t of water an hour")
    for b in (BOAT, MARS):
        print(f"\n{b['name'].upper()}: water {b['water_t']:,.0f} t a year. Scrip a year, all twelve designs, then the makers")
        for (cost, worst), d in rank(b):
            print(f"  {cost:>9,.0f}  worst day {worst / SHIFT:4.0f} shifts {'MORE THAN THE CASH BOX' if worst > b['cash'] else '':<23}{', '.join(d)}")
        for n, m in (("Kipevu", KIPEVU), ("Halloran-Reyes", HR)):
            cost, worst, _ = year(b, **m)
            print(f"  {cost:>9,.0f}  worst day {worst / SHIFT:4.0f} shifts {'MORE THAN THE CASH BOX' if worst > b['cash'] else '':<23}{n}")
        d = rank(b)[0][1]
        print("  best on average, line by line:", {k: round(v) for k, v in year(b, d[0], CORES[d[1]], d[2], ours(CORES[d[1]]))[2].items()})

    print("\nONE BEST ANSWER: the best heat for a boat, by the price of water")
    last = None
    for w in range(0, 1_001):
        best = rank(BOAT, water=w)[0][1][0]
        if best != last:
            print(f"  from {w} scrip a tonne: {best}")
            last = best

    print("\nSAME TEST WITH EVERY GUESS HALVED TO DOUBLED, 4,000 draws")
    rng, base, wins, differ, single = random.Random(2180), (dict(HEAT), dict(MEND)), {}, 0, 0
    N = 4_000
    for _ in range(N):
        f = lambda: 2 ** rng.uniform(-1, 1)
        a, c = f(), f()                     # how steeply life and safety fall with heat
        hs = {"middle": HEAT["middle"], "cool": (3_100, 4_000 * 1.5**a, 12_000 * (5 / 3)**c), "hot": (3_900, 4_000 * .5**a, 12_000 * .5**c)}
        ms = {"opens": (120 * f(), .02 * f(), 0), "sealed": (30 * f(), 0, 3 * f())}
        picks = []
        for b in (BOAT, MARS):
            q = dict(b, sold=min(1, b["sold"] * f()), strand=b["strand"] * f(), limp=b["limp"] * f(), water_t=b["water_t"] * f())
            opts = [(year(q, h, CORES[k], m, ours(CORES[k]), heats=hs, mends=ms), (h, k, m)) for h, k, m in product(HEAT, CORES, MEND)]
            safe = [o for o in opts if o[0][1] <= q["cash"]] or opts
            picks.append(min(safe, key=lambda o: o[0][0])[1])
        wins[picks[0][0]] = wins.get(picks[0][0], 0) + 1
        differ += picks[0][1:] != picks[1][1:]
        single += picks[0][1] == "one core"
    print(f"  a boat picks: {({k: f'{v / N:.0%}' for k, v in wins.items()})} | a boat that must survive a bad day picks one core {single / N:.0%}"
          f" | boat and fleet disagree on cores or mending {differ / N:.0%}")

    print("\nWHEN KIPEVU COPIES (a boat, scrip a year)")
    mine, copy = ours(2), price(2, 500, .80, .1586)
    for n, c in (("our cool, two-core set that opens", mine), ("Kipevu's copy of it", copy)):
        print(f"  {n:<36}{year(BOAT, 'cool', 2, 'opens', c)[0]:>9,.0f} at a price of {c:,.0f}")
    print(f"  Kipevu's old set, only turned down   {year(BOAT, 'cool', 1, 'opens', KIPEVU['cost'])[0]:>8,.0f}, worst day still"
          f" {year(BOAT, 'cool', 1, 'opens', KIPEVU['cost'])[1] / SHIFT:.0f} shifts")
    print(f"  we keep {mine / 11:,.0f} a set we build; an 8% royalty on Kipevu's copy pays {copy * .08:,.0f} a set")

    weeks, hands = 28, 6                    # G six fitters, 14 August 2180 to early March 2181
    can = int(weeks * hands * 240 / 52 / (500 * 10 ** log2(.85) / 8))
    print(f"\nTHE FLEET'S ORDER: 18 ships x 4 sets = 72 G. Six fitters build {can} before the season closes,"
          f" and must first buy {can * (BODY_COST + CORE):,} of parts")

    if "--yard" in sys.argv:
        sys.path.insert(0, sys.argv[sys.argv.index("--yard") + 1])
        from methuselah.yard.catalog import build_default_catalog
        cat = build_default_catalog()
        rows = [(m, sum(cat.components[k].base_price_scrip * n for k, n in m.bom_components.items()),
                 sum(cat.components[k].mass_kg * n for k, n in m.bom_components.items())) for m in cat.modules.values()]
        plate = lambda m: m.bom_components.get("comp_plate_liaodong", 0) * 18_000
        print(f"\nYARD'S PRICE LIST: {len(rows)} modules; cheaper than their own parts {sum(m.base_price_scrip < p for m, p, _ in rows)};"
              f" than parts and labour {sum(m.base_price_scrip < p + m.build_hours * HOUR for m, p, _ in rows)};"
              f" still cheaper if plate were free {sum(m.base_price_scrip < p - plate(m) for m, p, _ in rows)};"
              f" parts weigh within 2% of the module {sum(abs(w / m.dry_mass_kg - 1) <= .02 for m, _, w in rows)}")
