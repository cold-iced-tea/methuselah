#!/usr/bin/env python3
"""The sums behind docs/places/port-ledger.md and old-money.md. Standard library only.

Every number marked G is a guess. Tonnes are metric, years 365 days, money is
scrip a year. Triples are (low, middle, high).
"""
from math import exp

V, CHEM = 30.0, 4.46    # km/s, exhaust of electric ships and of hydrogen-oxygen engines
YARD, TOWN = 275, 130   # scrip a shift: the station prototype's port yard, and these documents' town shift
WATER, FUEL = 16, 145   # scrip a tonne, station prototype base prices
SHARES, PEOPLE = 60_000, 1_500_000
PAY = 816_800 * 250 * 235   # the prototype's jobs x shifts x average pay
R3 = range(3)


def burn(final_mass, dv, v=V):
    return final_mass * (exp(dv / v) - 1)


def line(name, xs, f="{:>13,.0f}"):
    print(f"{name:<46}" + "".join(f.format(x) for x in xs))


# ---- 1. ships that call
earth_calls = [t / 25_000 for t in (20_000, 40_000, 80_000)]                    # G tonnes landed
arrivals = (8_000, 15_000, 25_000)                                              # G, and as many leaving
liner_calls = [p / 400 for p in arrivals]
fast_calls, family_calls, outer_calls = (4, 12, 24), (100, 150, 225), (1, 2, 4)  # G; family ships once a year in the middle case (settling.md)
mars_calls, vesta_calls = 18 / 3.18, 48 / 17.2
calls = [mars_calls + vesta_calls + e + l + f + m + o for e, l, f, m, o in
         zip(earth_calls, liner_calls, fast_calls, family_calls, outer_calls)]

# ---- 2. what they buy
mars = burn(425_484 + 18 * 6_000, 8.1) / 3.18
vesta = burn(1_200_000 + 48 * 6_000, 3) / 17.2
liners = [n * burn(m, 13.6) for n, m in zip(liner_calls, (6_000, 6_000, 8_000))]
earth = [n * burn(11_000, 13.6) for n in earth_calls]
family = [6_000 * 45.552 * d * s for d, s in ((.10, .5), (.25, .5), (.40, .75))]
hydrogen = [n * burn(2_000, 20, 100) for n in fast_calls]
trips = [n * k for n, k in zip(calls, (2, 5, 10))]                              # G boat trips a call
trip_t = [42, 42 * .7 + 75 * .2 + 168 * .1, 42 * .7 + 75 * .2 + 168 * .1]
boats = [n * t for n, t in zip(trips, trip_t)]
plain = [("Mars freighters", (mars / 2, mars, mars * 1.2)), ("Mars orbit depot", (0, 10_500, 10_500)),
         ("Vesta store, average", (1.2e6 / 17.2 / 2, 1.2e6 / 17.2, 1.2e6 / 17.2)),
         ("Vesta tankers, average", (vesta / 2, vesta, vesta)), ("Earth freighters", earth),
         ("Passenger ships", liners), ("Large family ships", family),
         ("Outer-system ships", [n * 3_000 for n in outer_calls]), ("Roads boats", boats)]
water = [sum(r[1][i] for r in plain) for i in R3]
# lighters: 500 t up in a 60 t hull, or 500 t down in a hull going down anyway; 0.5 km/s each way
k = exp(0.5 / CHEM) - 1
UP = ((560 + 60 * k) * k + 60 * k) / 500
DOWN = k * (1 + k)
cargo_up = [133_800 - d + e * 5_000 for d, e in zip((0, 10_500, 10_500), earth_calls)]
cargo_down = [110_690 - 40_000 + e * 25_000 for e in earth_calls]
lighter = [UP * (w + h + u) + DOWN * d for w, h, u, d in zip(water, hydrogen, cargo_up, cargo_down)]
tugs = (0, 0, burn(1e6, 1, 3.5))                                                # G mine and building tugs
sold = [w + l + 8.94 * h + t for w, l, h, t in zip(water, lighter, hydrogen, tugs)]
feed = [w + l * 9 / 7 + 8.94 * h + t for w, l, h, t in zip(water, lighter, hydrogen, tugs)]
oxygen = [l * 2 / 7 + 7.94 * h for l, h in zip(lighter, hydrogen)]
print("TONNES OF WATER A YEAR, OR ITS EQUIVALENT")
for r in plain: line(*r)
line("Fast ships' hydrogen, as water", [8.94 * h for h in hydrogen]); line(f"Lighters, {UP:.1%} up, {DOWN:.1%} down", lighter)
line("Tugs for mines and building", tugs); line("TOTAL sold", sold); line("ice feed at a 6:1 burn", feed); line("oxygen left over", oxygen)
line("big calls a year", calls, "{:>13.1f}"); line("boat trips", trips)
print("one Vesta sailing wave, t:", round(1.2e6 + vesta * 17.2))

# ---- 3. Roads boats: 2,250 shifts a year to live (family-ship.md); G four days in five sold
DAYS = (7, 10, 44)
mean_days = .7 * 7 + .2 * 10 + .1 * 44
print("\nBOATS: days a job", round(mean_days, 1), "| boats needed", [round(n * d / (365 * .8), 1) for n, d in zip(trips, (7, mean_days, mean_days))],
      "| must charge a day", round(2_250 / (365 * .8), 1), "| a job", [round(2_250 / (365 * .8) * d) for d in DAYS], "mean", round(2_250 / (365 * .8) * mean_days),
      "| at 49 a job, mixed work earns", round(365 * .8 / mean_days * 49), "inner only", round(365 * .8 / 7 * 49))
crew = {"Mars freighters": (23, 20), "Earth freighters": (7, 20), "Passenger ships": (144, 25), "Fast ships": (24, 30), "Outer ships": (17, 25), "Roads boats": (41, 8)}
print("crews", {a: n * c for a, (n, c) in crew.items()}, sum(n * c for n, c in crew.values()), "| in passage", round(15_000 * (660 + 480) / 365),
      "| big hulls", 150 + sum(n for a, (n, _) in crew.items() if a != "Roads boats"))

# ---- 4. money from people who do not live on Ceres, million scrip
visit = [((mars_calls + vesta_calls + e) * 3_501 + (l + f) * 2_551 + m / 2 * 1_601 + o * 4_915) * YARD / 1e6
         for e, l, f, m, o in zip(earth_calls, liner_calls, fast_calls, family_calls, outer_calls)]  # half the family ships are Ceres's own, G
ship_water = [((w - b) * WATER - fam / 2 * WATER + (l + 8.94 * h) * FUEL + t * WATER) / 1e6
              for w, b, fam, l, h, t in zip(water, boats, family, lighter, hydrogen, tugs)]
income = [("Water, fuel and lightering", ship_water), ("Calls: berth, call repairs, stores, lodging", visit),
          ("Machines and joints to Mars, 31,080 t", [31.08 * p for p in (20, 40, 80)]),
          ("Plastics, fertilizer, metal to Mars", (111, 222, 333)), ("Machines to Vesta and the small places", (100, 400, 800)),
          ("New hulls for outsiders: 2, 5, 8", [70 * n for n in (2, 5, 8)]),
          ("Big overhauls of outsiders' hulls, 280", [280 * 70 * r for r in (.01, .02, .04)]),
          ("Ceres's shares in ships", (50, 200, 500))]
print("\nMILLION SCRIP FROM OUTSIDE")
for r in income: line(*r)
got = [sum(r[1][i] for r in income) for i in R3]
line("TOTAL without finance", got); line("water, fuel and lightering, %", [100 * w / g for w, g in zip(ship_water, got)], "{:>13.1f}")
goods = [("Mars: crops, castings, copper, chips, mixed", [(19_800 * 3 + 23_600 * 12 + 21_700 * 4 + 4_560 * 200 + 1_030 * 12) / 1e3] * 3),
         ("Reactor fuel, 31 to 44 t at 30 a gram", (924, 1_320, 1_320)),
         ("Earth: chips, 1,000 to 3,000 t at 500 a kg", (500, 1_000, 1_500)), ("Earth: medicines, 500 to 1,500 t at 800", (400, 800, 1_200)),
         ("Earth: tools, bearings, robots, 27,000 t at 25, 60, 90", [27 * p for p in (25, 60, 90)]), ("Earth: everything else, 10,000 t at 15, 30, 40", (150, 300, 400))]
print("\nIMPORTS, MILLION SCRIP")
for r in goods: line(*r)
need = [sum(r[1][i] for r in goods) for i in R3]
line("TOTAL", need); line("% of all pay", [100e6 * n / PAY for n in need], "{:>13.1f}")
print("people the middle receipts fund, before finance, thousands:", [round(1500 * got[1] / n) for n in need],
      "| finance must earn, million:", [round(n - got[1]) for n in need])
print("low receipts, middle imports:", round(1500 * got[0] / need[1]), "| high receipts, middle imports:", round(1500 * got[2] / need[1]))

# ---- 5. the water company
print("\nWATER COMPANY, million scrip")
RATION, HOME, TRADE = 40, 10, 10  # G litres a head a day: free, metered at home, metered by businesses
USE = RATION + HOME + TRADE
LOSS = .015                     # G lost on each pass
TAX, SAVED = .18, .20           # prototype's tax; G share of profit kept back


def company(metered=USE - RATION, price=100, show=False, paid=1 - SAVED):
    bill = metered * .365 * price           # a head; a resident pays HOME / (HOME + TRADE) of it
    circulated = (RATION + metered) * .365 * PEOPLE
    ice = circulated * LOSS + feed[1]
    cost = {"2,000 staff": 2_000 * 250 * 290 / 1e6, "pipes, pumps, filters renewed": 100,
            "power": (ice * .30 + circulated * .005 + circulated / 2 * .046) * 12 / 1e6}
    ships = water[1] * WATER / 1e6
    gross = bill * PEOPLE / 1e6 + ships
    profit = gross - sum(cost.values())
    share = profit * (1 - TAX) * paid * 1e6 / SHARES
    if show:
        print("  city bills", round(bill * PEOPLE / 1e6, 1), "ships' plain water", round(ships, 1), "costs", {a: round(b, 1) for a, b in cost.items()},
              "profit", round(profit, 1), "tax", round(profit * TAX, 1), "kept", round(profit * (1 - TAX) * (1 - paid), 1), "paid", round(share * SHARES / 1e6, 1), "ice dug", round(ice))
    return bill, share


bill, per = company(show=True)
home = bill * HOME / (HOME + TRADE)
print(f"  resident {home:.0f} a year, {home/12:.0f} a month, {home/TOWN:.1f} town shifts, {home*PEOPLE/PAY:.1%} of all pay; a share {per:,.0f}, {per/TOWN:.0f} town shifts; half paid out {company(paid=.5)[1]:,.0f}")
for m in (5, 7.5, 10, 13.3, 15, 20, 25): print("  metered", m, "l/day: bill {:.0f}, share {:,.0f}".format(*company(m)))
for m in (20, 40 / 3, 10): print("  price 200, metered {:.1f}: bill {:.0f}, share {:,.0f}".format(m, *company(m, 200)))
print("  American ships at 100 for plain water, at most", round((earth[1] + liners[1]) * 84 * (1 - TAX) * (1 - SAVED) / SHARES), "a share; all gone", round(-(earth[1] + liners[1]) * 16 * (1 - TAX) * (1 - SAVED) / SHARES))
TOWN_YEAR = 240 * TOWN
print("\nWATER FAMILIES: a town year", TOWN_YEAR, "shares for one:", round(TOWN_YEAR / per, 1))


def rent(rate, people): return rate * 365 * people


DUTY = 12 * TOWN                # one shift a month for each share, hired out
CLASSES = {"great": (40, 500), "comfortable": (400, 40), "middling": (2_000, 6), "small": (7_560, 12_000 / 7_560)}
print("  shares held", sum(f * n for f, n in CLASSES.values()), "of", SHARES)
for a, (f, n) in CLASSES.items():
    print(f"  {a:<12} {f:>5} families, {n:>5.1f} shares: water {n*per:>10,.0f}, duty {n*DUTY:>8,.0f}, left {n*(per-DUTY):>10,.0f}")
DRUG = (2_600 * TOWN, 6_400 * TOWN)
print(f"  American treatment {DRUG[0]:,} to {DRUG[1]:,} a year; a great house after two at the middle price: {500*(per-DUTY)-sum(DRUG):,.0f}")
n, price = 6, (per - DUTY) / .08    # a buyer at 8%, who pays for the duty
fixed = (rent(14, 6), 18_000, 12_000, 100 * TOWN)
for a, other, staff in (("as custom wants", TOWN_YEAR, 1), ("one in the port", 240 * YARD, 1), ("no staff, own duty", TOWN_YEAR, 0), ("both", 240 * YARD, 0)):
    spare = n * per + other - sum(fixed) - staff * (TOWN_YEAR + n * DUTY)
    print(f"  middling 6, {a:<20} in {n*per+other:>8,.0f} house {sum(fixed):,.0f} staff and duty {staff*(TOWN_YEAR+n*DUTY):,.0f} left {spare:>8,.0f}")
gap = -(n * per + TOWN_YEAR - sum(fixed) - TOWN_YEAR - n * DUTY)
owed, years = 0, 0
while owed < n / 2 * price: owed, years = owed * 1.08 + gap, years + 1
print(f"  a share at 8% after duty: {price:,.0f} = {price/TOWN_YEAR:.1f} town years; borrowing {gap:,.0f} a year passes half of six shares' value in year {years}; half the votes {30_001*price/1e9:.2f} billion; two shares cover {2*price/gap:.1f} years")

# ---- 6. what the law costs, G
print("\nLAW, million scrip")
print("  berth dues", [round(b * 1_375 * 365 / 1e6, 1) for b in (12, 16)], "| a fifth of a percent of landed cargo", round(need[1] * .002, 1), "| 240 marshals at 90,000", round(240 * .09, 1),
      "| 1,500 constables at 83,500", round(1_500 * .0835), "| 7% tax on all pay", round(PAY * .07 / 1e6))
