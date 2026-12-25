#!/usr/bin/env python3
"""The sums behind docs/places/port-ledger.md. Standard library only.

Every number marked GUESS is a guess. Tonnes are metric, years 365 days,
money is scrip a year. (low, middle, high) throughout.
"""
from math import exp

V = 30.0          # km/s, exhaust of the electric ships
SHIFT = 275       # scrip, certified port-yard shift in the station prototype
WATER, FUEL = 16, 145   # scrip a tonne, station prototype base prices
CITY_WATER = 3_650_000  # t, the station prototype's household makeup (2% of 333 L)
SHARES = 60_000
WAGES = 816_800 * 250 * 235  # jobs x shifts x average pay, prototype

def burn(final_mass, dv, v=V):
    return final_mass * (exp(dv / v) - 1)

def col(name, xs, f="{:>13,.0f}"):
    print(f"{name:<44}" + "".join(f.format(x) for x in xs))

# ---- lighters: chemical, 500 t up in a 60 t hull, 0.5 km/s each way
down = 60 * (exp(0.5 / 4.46) - 1)
LIGHT = ((560 + down) * (exp(0.5 / 4.46) - 1) + down) / 500

# ---- tonnes bought, by class
mars_burn = burn(425_484 + 18 * 6_000, 8.1) / 3.18
vesta_ice = 1_200_000 / 17.2
vesta_burn = burn(1_200_000 + 48 * 6_000, 3) / 17.2
earth_calls = [x / 25_000 for x in (20_000, 40_000, 80_000)]      # GUESS t landed
earth = [n * burn(6_000 + 5_000, 13.6) for n in earth_calls]
people = (8_000, 15_000, 25_000)                                  # GUESS arrivals a year
liner_calls = [p / 400 for p in people]
liners = [n * burn(m, 13.6) for n, m in zip(liner_calls, (6_000, 6_000, 8_000))]
fast_calls = (4, 12, 24)                                          # GUESS
fast = [n * burn(2_000, 20, 100) * 8.94 for n in fast_calls]      # hydrogen, as water
family = [6_000 * 45.552 * d * s for d, s in ((.10, .5), (.25, .5), (.40, .75))]
outer = [n * 3_000 for n in (1, 2, 4)]                            # GUESS
trip = 42 * .7 + 75 * .2 + 168 * .1
jobs = (2_000, 6_000, 23_000)
boats_t = [2_000 * 42, 6_000 * trip, 23_000 * trip]
rows = [
    ("Mars freighters, own burn", (mars_burn / 2, mars_burn, mars_burn * 1.2)),
    ("Mars orbit depot, delivered", (0, 10_500, 10_500)),
    ("Vesta store, ice delivered (average)", (vesta_ice / 2, vesta_ice, vesta_ice)),
    ("Vesta tankers, own burn (average)", (vesta_burn / 2, vesta_burn, vesta_burn)),
    ("Earth freighters", earth), ("Passenger ships", liners),
    ("Fast ships (hydrogen, as water)", fast), ("Family ships", family),
    ("Outer-system ships", outer), ("Roads boats", boats_t)]
print("TONNES A YEAR"); col("", (0, 1, 2), "{:>13}")
for r in rows: col(*r)
sub = [sum(r[1][i] for r in rows) for i in range(3)]
cargo = [204_490 + x for x in (20_000, 40_000, 80_000)]           # Mars both ways + Earth
light = [LIGHT * (s + c - r) for s, c, r in zip(sub, cargo, (0, 10_500, 10_500))]
col(f"Lighters ({LIGHT:.1%} of what they lift or land)", light)
total = [a + b for a, b in zip(sub, light)]
col("TOTAL sold to ships", total)
chem = [a + b for a, b in zip(light, fast)]
col("  of which split into fuel", chem)
col("  power to split it, MW", [t * 6.5 / 8760 for t in chem])
print("all 23,000 trips to 400,000 km:", 23_000 * 168)
big = [5.66 + e + l + f + fam + o for e, l, f, fam, o in
       zip(earth_calls, liner_calls, fast_calls, (150, 225, 300), (1, 2, 4))]
col("large ships calling a year", big)

# ---- hulls and crews (middle)
hulls = {"Mars freighters": (23, 20), "Earth freighters": (round(earth_calls[1] * 3.84), 20),
         "Passenger ships": (round(liner_calls[1] * 3.84), 25), "Fast ships": (24, 30),
         "Outer ships": (10, 25), "Roads boats": (100, 8)}
print("\nHULLS, CREW EACH, PEOPLE")
for k, (n, c) in hulls.items(): print(f"  {k:<20}{n:>5}{c:>5}{n*c:>8,}")
print("  new crew people", sum(n * c for n, c in hulls.values()),
      "| large hulls with 150 family ships", 150 + sum(n for k, (n, c) in hulls.items() if k != "Roads boats"))
print("  boats a year of jobs feeds at 58 jobs each (part-yard break-even)", [round(j / 58) for j in jobs], "| jobs per large ship", [round(j / b) for j, b in zip(jobs, big)], "| calls a day", [round(b / 365, 2) for b in big], "| berths needed at 20 days a stay", [round(b * 20 / 365) for b in big])
print("  people in passage", round(people[1] * 660 / 365))

# ---- what ships pay for besides water, in shifts a call (port paper check v2 at 70 a shift, no fuel, no crew money)
bill = {"freighter": 3_381, "liner": 2_401, "family": 1_241, "outer": 4_615}
crewday = [6 * 20, 6 * 20, 6 * 25, 6 * 60, 12 * 25]               # one shift a head a day, GUESS
def services(i):
    fam = (150, 225, 300)[i]
    return ((5.66 + earth_calls[i]) * (bill["freighter"] + 120) + (liner_calls[i] + fast_calls[i]) * (bill["liner"] + 150)
            + fam * (bill["family"] + 360) + (1, 2, 4)[i] * (bill["outer"] + 300)
            + (500, 1_500, 5_750)[i] * 49)
serv = [services(i) for i in range(3)]
print("\nMONEY FROM OUTSIDE, MILLION SCRIP A YEAR")
water_money = [((t - c) * WATER + c * FUEL) / 1e6 for t, c in zip(total, chem)]
port = [s * SHIFT / 1e6 for s in serv]
inc = [("Water and fuel", water_money), ("Berths, repairs, cargo, stores, lodging", port),
       ("Machines to Mars, 31,080 t", [31_080 * k / 1e3 for k in (20, 40, 80)]),
       ("Plastics, fertilizer, alloys to Mars", [(72_720 * a + 19_200 * b) / 1e6 for a, b in ((1_000, 2_000), (2_000, 4_000), (3_000, 6_000))]),
       ("Machines to Vesta and the small places", (100, 400, 800)),
       ("New hulls", [n * 3_500 * 20 / 1e3 for n in (4, 12, 24)]),
       ("Overhauls of about 370 large hulls", [370 * 70 * r for r in (.01, .02, .04)]),
       ("Shares in ships: fares and freight", (50, 200, 500)),
       ("Credit, insurance, courts, designs", (300, 1_000, 2_500))]
for r in inc: col(*r)
tot = [sum(r[1][i] for r in inc) for i in range(3)]
col("TOTAL", tot)
need = [WAGES * s / 1e6 for s in (.08, .15, .25)]
col("Needed to pay for imports (8, 15, 25% of pay)", need)
col("water share of income, %", [100 * w / t for w, t in zip(water_money, tot)], "{:>13.2f}")
col("water + port services, %", [100 * (w + p) / t for w, p, t in zip(water_money, port, tot)], "{:>13.2f}")
pp = need[1] * 1e6 / 1.5e6
print(f"outside money needed a head {pp:,.0f}; water and port services carry {(water_money[1]+port[1])*1e6/pp:,.0f} people; with ship work and shares "
      f"{sum(inc[i][1][1] for i in (0,1,5,6,7))*1e6/pp:,.0f}")
print(f"pay a year {WAGES/1e9:.1f} billion = {WAGES/SHIFT/1e6:.0f} million shifts")

print("\nWHAT A YEAR SUPPORTS")
print("people carried, thousands", [round(1500 * t / need[1]) for t in tot], "| imports the income pays for, % of pay", [round(100 * t * 1e6 / WAGES, 1) for t in tot])
print("\nA FOUNDING SHARE A YEAR (12 scrip a tonne cost, GUESS; all margin paid out; ships always pay 16)")
for city in (0, 16, 50, 100, 200):
    margin = total[1] * (WATER - 12) + (CITY_WATER * (city - 12) if city else 0)
    share = margin / SHARES
    print(f"  city pays {city:>3} a tonne: {share:>7,.0f} scrip = {share/130:>5.1f} town shifts; resident's bill {CITY_WATER*city/1.5e6/130:.1f} town shifts"
          f"; shares for a year's town pay {240*130/share:,.0f}")
print(f"  ships take {total[1]/(total[1]+CITY_WATER):.0%} of all water sold")
fare = 400 * 320 * 130
print("liner fares", fare, "water bill at 16:", round(burn(6_000, 13.6) * 16), f"{burn(6_000,13.6)*16/fare:.2%}")
american = earth[1] + liners[1] + fast[1]
print("Earth-bound draw", round(american), "a year;", round(american * 1.28 / 90), "t/day if loaded in a 90-day season; average of all sales", round(total[1] / 365))
print("Themis 300 MW as plain water, t/year", round(300 * 8760 / .3), "as fuel", round(300 * 8760 / 6.5))
print("prototype: water+fuel", (20_005_650 * 145 + 25_294_500 * 16) / 1e9, "bn; workshop", 6300 * 365 * 18500 / 1e9, "bn; berths", 22995 * 85000 / 1e9)

# ---- docs/places/old-money.md. City price is Kash's; everything else here is a GUESS.
TOWN, CITY = 130, 100
YEAR = 240 * TOWN
pool = CITY_WATER * (CITY - 12) + total[1] * (WATER - 12)
per = pool / SHARES
tiers = {"great": (40, 150), "comfortable": (400, 40), "middling": (2_000, 10), "small": (7_560, 18_000 / 7_560)}
print("\nOLD MONEY: pool", round(pool), "a share", round(per), "families", sum(n for n, _ in tiers.values()),
      "shares", round(sum(n * s for n, s in tiers.values())))
def person_year(rate, people): return rate * 365 * people
# income besides water, then house, table, staff, duty shifts hired out (12 a share a year), customs, medicine
books = {"great, no American drug": (150, 0, person_year(26, 12), 60_000, 8 * YEAR, 150 * 12 * TOWN, 150_000, 0),
         "great, one on the drug": (150, 0, person_year(26, 12), 60_000, 8 * YEAR, 150 * 12 * TOWN, 150_000, 2_600 * TOWN),
         "comfortable, half its duty": (40, YEAR, person_year(26, 6), 25_000, 2 * YEAR, 20 * 12 * TOWN, 35_000, 200 * TOWN),
         "middling, as custom wants": (10, YEAR, person_year(14, 6), 18_000, YEAR, 10 * 12 * TOWN, 12_000, 100 * TOWN),
         "middling, one port job": (10, 240 * 275, person_year(14, 6), 18_000, YEAR, 10 * 12 * TOWN, 12_000, 100 * TOWN),
         "middling, no staff, own duty": (10, YEAR, person_year(14, 6), 18_000, 0, 0, 12_000, 100 * TOWN)}
for k, (sh, other, *costs) in books.items():
    print(f"  {k:<30} water {sh*per:>9,.0f} other {other:>7,.0f} costs {[round(c) for c in costs]} = {sum(costs):>9,.0f}  left {sh*per+other-sum(costs):>9,.0f}")
gap = -(10 * per + YEAR - sum(books["middling, as custom wants"][2:]))
price = per / .08
owed, years = 0, 0
while owed < 10 * price / 2: owed, years = owed * 1.08 + gap, years + 1
print(f"  share worth {price:,.0f} at 8%, {price/YEAR:.1f} town years; borrowing {gap:,.0f} a year at 8% reaches half the shares' value in year {years}")
half = (CITY_WATER / 2 * 188 + total[1] * 4) / SHARES
print(f"  price doubled, sales halved: {half:,.0f} a share ({half/per-1:+.0%}); sales unchanged {(CITY_WATER*188+total[1]*4)/SHARES:,.0f}")
print(f"  America pays 100: {american*84/SHARES:+,.0f} a share; America leaves: {-american*4/SHARES:+,.0f}; bill a head {CITY_WATER*CITY/1.5e6:,.0f} a year")
print(f"  half the votes cost {30_001*price/1e9:.1f} billion; 1,200 families short {1200*gap/1e6:,.0f} million a year")
