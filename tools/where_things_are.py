"""Recompute docs/places/where-things-are.md from NASA JPL Horizons.

Standard library only. Positions are geometric and heliocentric, every five days.
  python3 tools/where_things_are.py fetch DIR     download and keep the positions
  python3 tools/where_things_are.py gaps DIR      distances, delays and closest passes
  python3 tools/where_things_are.py routes DIR    ballistic departures and arrivals
  python3 tools/where_things_are.py orbits DIR    nearest and farthest points from the Sun
  python3 tools/where_things_are.py ships         what a ship of a given size can do
"""

import datetime
import itertools
import math
import os
import sys
import time
import urllib.parse
import urllib.request
from multiprocessing import Pool

START = datetime.date(2180, 8, 14)
MU = 2.9591220828559e-4          # AU^3/day^2, the Sun
KM_S = 1.495978707e8 / 86400     # AU/day to km/s
LIGHT_MIN = 499.004784 / 60      # minutes per AU
STEP = 5                         # days between downloaded positions

BODIES = {
    "earth": "399", "mars": "499", "jupiter": "5", "ceres": "1;", "pallas": "2;", "juno": "3;",
    "vesta": "4;", "hygiea": "10;", "psyche": "16;", "themis": "24;", "antiope": "90;",
    "kleopatra": "216;", "hungaria": "434;", "patroclus": "617;", "alinda": "887;",
}
# (from, to, longest flight tried in days, years of departures searched). The ceiling is a policy: inside the
# Belt 1,900 days, with Earth or Mars 1,500, beyond the Belt 2,800. Cheaper and slower paths exist past it.
ROUTES = [
    ("earth", "ceres", 1500, 6), ("ceres", "earth", 1500, 6), ("mars", "ceres", 1500, 8), ("ceres", "mars", 1500, 8),
    ("earth", "mars", 500, 5), ("mars", "earth", 500, 5),
    ("ceres", "vesta", 1900, 12), ("vesta", "ceres", 1900, 12), ("ceres", "pallas", 1900, 12),
    ("pallas", "ceres", 1900, 12), ("ceres", "juno", 1900, 12), ("juno", "ceres", 1900, 12),
    ("ceres", "hygiea", 1900, 12), ("hygiea", "ceres", 1900, 12), ("ceres", "psyche", 1900, 12),
    ("psyche", "ceres", 1900, 12), ("ceres", "themis", 1900, 12), ("themis", "ceres", 1900, 12),
    ("ceres", "antiope", 1900, 12), ("antiope", "ceres", 1900, 12), ("ceres", "kleopatra", 1900, 12),
    ("kleopatra", "ceres", 1900, 12), ("ceres", "hungaria", 1900, 8), ("hungaria", "ceres", 1900, 8),
    ("ceres", "alinda", 1900, 8), ("alinda", "ceres", 1900, 8),
    ("ceres", "jupiter", 2800, 10), ("jupiter", "ceres", 2800, 10), ("ceres", "patroclus", 2800, 11),
    ("patroclus", "ceres", 2800, 11), ("vesta", "themis", 1900, 8), ("themis", "vesta", 1900, 8),
    ("earth", "vesta", 1500, 5), ("vesta", "earth", 1500, 4), ("earth", "psyche", 1500, 5),
    ("psyche", "earth", 1500, 4), ("mars", "psyche", 1500, 6), ("psyche", "mars", 1500, 6),
    ("earth", "themis", 1500, 5), ("themis", "earth", 1500, 5), ("themis", "mars", 1500, 6),
    ("mars", "themis", 1500, 6), ("mars", "vesta", 1500, 8), ("vesta", "mars", 1500, 8),
    ("mars", "hungaria", 1500, 6), ("hungaria", "mars", 1500, 6), ("earth", "hungaria", 1500, 6),
    ("earth", "alinda", 1500, 6), ("mars", "alinda", 1500, 6), ("earth", "jupiter", 2800, 4),
    ("jupiter", "earth", 2800, 4), ("mars", "hygiea", 1500, 6), ("hygiea", "mars", 1500, 6),
    ("hygiea", "psyche", 1900, 8), ("earth", "juno", 1500, 4), ("earth", "antiope", 1500, 4),
    ("earth", "patroclus", 2800, 3), ("earth", "pallas", 1500, 5), ("pallas", "themis", 1900, 8),
]


def day(n):
    return START + datetime.timedelta(days=n)


def fetch(folder):
    os.makedirs(folder, exist_ok=True)
    for name, code in BODIES.items():
        path = os.path.join(folder, name + ".csv")
        if os.path.exists(path):
            continue
        query = urllib.parse.urlencode({
            "format": "text", "COMMAND": f"'{code}'", "EPHEM_TYPE": "'VECTORS'", "CENTER": "'500@10'",
            "START_TIME": "'2180-08-14'", "STOP_TIME": "'2200-08-14'", "STEP_SIZE": f"'{STEP}d'",
            "OUT_UNITS": "'AU-D'", "CSV_FORMAT": "'YES'", "VEC_TABLE": "'2'"})
        with urllib.request.urlopen("https://ssd.jpl.nasa.gov/api/horizons.api?" + query, timeout=120) as reply:
            text = reply.read().decode()
        if "$$SOE" not in text:
            sys.exit(f"Horizons gave no table for {name}:\n{text[-500:]}")
        with open(path, "w") as out:
            for line in text.split("$$SOE")[1].split("$$EOE")[0].strip().splitlines():
                cells = [c.strip() for c in line.split(",")]
                out.write(",".join([cells[0]] + cells[2:8]) + "\n")
        time.sleep(1)


def load(folder):
    table = {}
    for name in BODIES:
        with open(os.path.join(folder, name + ".csv")) as rows:
            table[name] = [tuple(map(float, row.split(",")))[1:] for row in rows]
    return table


def lambert(r1, r2, days, long_way):
    """Speeds at both ends of the coasting path from r1 to r2, by bisection on universal variables."""
    a, b = math.hypot(*r1), math.hypot(*r2)
    turn = math.acos(max(-1.0, min(1.0, sum(p * q for p, q in zip(r1, r2)) / (a * b))))
    if long_way:
        turn = 2 * math.pi - turn
    if abs(math.sin(turn)) < 1e-6:
        return None
    shape = math.sin(turn) * math.sqrt(a * b / (1 - math.cos(turn)))
    low, high = -60.0, 4 * math.pi ** 2 - 1e-6
    y = z = 0.0
    for _ in range(60):
        z = (low + high) / 2
        if z > 1e-6:
            c, s = (1 - math.cos(math.sqrt(z))) / z, (math.sqrt(z) - math.sin(math.sqrt(z))) / z ** 1.5
        elif z < -1e-6:
            q = math.sqrt(-z)
            c, s = (math.cosh(q) - 1) / -z, (math.sinh(q) - q) / q ** 3
        else:
            c, s = 0.5, 1 / 6
        y = a + b + shape * (z * s - 1) / math.sqrt(c)
        if y < 0:
            low = z
            continue
        took = ((y / c) ** 1.5 * s + shape * math.sqrt(y)) / math.sqrt(MU)
        low, high = (z, high) if took < days else (low, z)
    if y <= 0 or abs(took - days) > 0.01:
        return None
    f, g, gdot = 1 - y / a, shape * math.sqrt(y / MU), 1 - y / b
    return [(q - f * p) / g for p, q in zip(r1, r2)], [(gdot * q - p) / g for p, q in zip(r1, r2)]


def best_routes(job):
    folder, (start, end, longest, years) = job
    table = load(folder)
    leave, arrive = table[start], table[end]
    found = []
    for i in range(0, int(years * 365.25 / STEP), 2):
        for flight in range(100, longest + 1, 20):
            j = i + flight // STEP
            if j >= len(arrive):
                break
            options = []
            for long_way in (False, True):
                path = lambert(leave[i][:3], arrive[j][:3], flight, long_way)
                if path:
                    options.append((math.dist(path[0], leave[i][3:]) * KM_S, math.dist(path[1], arrive[j][3:]) * KM_S))
            if options:
                out, into = min(options, key=sum)
                found.append((i * STEP, flight, out, into))
    cheapest = {}
    for row in found:
        if row[0] not in cheapest or row[2] + row[3] < sum(cheapest[row[0]][2:]):
            cheapest[row[0]] = row
    limit = 1.2 * min(sum(r[2:]) for r in found) + 0.5
    window = []
    for when in sorted(cheapest):
        if sum(cheapest[when][2:]) <= limit:
            window.append(cheapest[when])
        elif window:
            break
    quick = [r for r in found if r[2] + r[3] <= 20 and r[0] <= 730]
    return (start, end, min(window, key=lambda r: sum(r[2:])), day(window[0][0]), day(window[-1][0]),
            min(quick, key=lambda r: r[0] + r[1]) if quick else None)


def show(row):
    if row is None:
        return "none"
    return f"{day(row[0])} to {day(row[0] + row[1])}, {row[1]} d, {row[2]:.1f} + {row[3]:.1f} km/s"


def ship(cargo_t, dry_t, mwe, change_km_s, exhaust_km_s=30.0, efficiency=0.65):
    """Propellant (t) and days of thrust to change speed by change_km_s with everything aboard."""
    arrive_kg = (cargo_t + dry_t) * 1000
    fuel_kg = arrive_kg * (math.exp(change_km_s / exhaust_km_s) - 1)
    flow = 2 * efficiency * mwe * 1e6 / (exhaust_km_s * 1000) ** 2
    return fuel_kg / 1000, fuel_kg / flow / 86400


def main():
    if len(sys.argv) < 2 or (sys.argv[1] != "ships" and len(sys.argv) < 3):
        sys.exit(__doc__)
    what = sys.argv[1]
    if what == "fetch":
        fetch(sys.argv[2])
    elif what == "gaps":
        table = load(sys.argv[2])
        for a, b in itertools.combinations(table, 2):
            gaps = [math.dist(p[:3], q[:3]) for p, q in zip(table[a], table[b])]
            near = min(range(len(gaps)), key=gaps.__getitem__)
            print(f"{a:10}{b:10} opens {gaps[0]:.2f} AU, {gaps[0] * LIGHT_MIN:.1f} min; closest {gaps[near]:.2f} on {day(near * STEP)}")
    elif what == "routes":
        with Pool(max(1, (os.cpu_count() or 2) - 4)) as pool:
            for a, b, good, first, last, quick in pool.imap(best_routes, [(sys.argv[2], r) for r in ROUTES]):
                print(f"{a} > {b} | next cheap {show(good)} | window {first} to {last} | first in under 20 km/s {show(quick)}")
    elif what == "orbits":
        for name, rows in load(sys.argv[2]).items():
            r = [math.hypot(*row[:3]) for row in rows]
            turns = [("near" if r[i] < r[i - 1] else "far", str(day(i * STEP)), round(r[i], 2))
                     for i in range(1, len(r) - 1) if (r[i] - r[i - 1]) * (r[i + 1] - r[i]) < 0]
            crossings = [str(day(i * STEP)) for i in range(1, len(rows)) if rows[i][2] * rows[i - 1][2] < 0]
            print(name, "opens at", round(r[0], 2), "AU;", turns[:4], "crosses the plane", crossings[:4])
    elif what == "ships":
        for label, cargo, dry, mwe in [("family ship", 2000, 4500, 40), ("bulk freighter", 25000, 6000, 200),
                                       ("great freighter", 50000, 10000, 400), ("Haiyan, empty", 0, 140000, 36),
                                       ("Haiyan, loaded", 60000, 140000, 36)]:
            for change in (3, 6, 10, 14):
                fuel, days = ship(cargo, dry, mwe, change)
                print(f"{label}: {cargo} t cargo, {dry} t ship, {mwe} MWe, {change} km/s: {fuel:,.0f} t propellant, {days:,.0f} days")


if __name__ == "__main__":
    main()
