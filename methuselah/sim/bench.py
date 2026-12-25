"""Try one rule alone: python3 -m methuselah.sim.bench NAME [--years 10] [--seed 1] [--show]

Checks form, whole counts, that nothing goes below zero, that the same seed gives the same
result, and that short and long steps end near each other. It does not check that a rule is true.
"""
import argparse, copy, hashlib, importlib, json, math, sys, time

NEED = {"move": ("good", "amount", "from", "to"), "turn": ("owner",), "people": ("group", "how", "count"),
        "set": ("at", "to"), "promise": ("id", "from", "to", "good", "amount", "due"), "keep": ("id",),
        "break": ("id",), "new": ("part", "id", "value"), "end": ("part", "id"), "tell": ("place", "what")}
SOURCES = {"", "deposit", "sun", "air", "ground", "mint"}
BANDS = ("young", "working", "old")


def small_world():
    """Three made-up places: a port with everything, a farm town, and a mine that depends on both."""
    s = {"day": 0, "places": {}, "groups": {}, "owners": {}, "stores": {}, "works": {}, "skills": {},
         "deposits": {}, "powers": {}, "promises": {}, "prices": {}, "known": {}, "events": []}
    plan = {"Port": (120_000, 150_000), "Farm": (30_000, 45_000), "Mine": (4_000, 5_000)}
    days = {("Port", "Farm"): 40, ("Port", "Mine"): 90, ("Farm", "Mine"): 130}
    for p, (n, room) in plan.items():
        s["places"][p] = {"kind": p.lower(), "room": room, "near": {}, "hazard": {"fire": 0.02, "quake": 0.001}}
        s["prices"][p] = {"food": 4, "water": 1, "parts": 40, "fuel": 3, "power": 0.1, "ore": 1}
        s["deposits"][p] = {"ore": {"left": 10**9 if p == "Mine" else 10**6, "ease": 0.8 if p == "Mine" else 0.1},
                            "water": {"left": 10**11, "ease": 0.6}}
        s["skills"][p] = {t: {"use": max(1, n // 60), "mend": max(1, n // 250), "make": n // 1500}
                          for t in ("farm", "power", "air", "machine", "medicine", "ship", "law")}
        hall, bank = f"{p} hall", f"{p} bank"
        s["owners"][hall] = {"place": p, "kind": "state", "shares": {}}
        s["owners"][bank] = {"place": p, "kind": "lender", "shares": {hall: 100}}
        s["stores"][hall] = {"scrip": n * 400, "food": n * 60, "water": n * 500, "parts": n * 5, "fuel": n * 30}
        s["stores"][bank] = {"scrip": n * 900}
        for i, (name, share, cash) in enumerate((("rich", 0.05, 60_000), ("middling", 0.35, 4_000), ("poor", 0.60, 250))):
            g, m = f"{p} {name}", int(n * share)
            old = m // 7; young = m // 5
            s["groups"][g] = {"place": p, "people": {"young": young, "working": m - old - young, "old": old},
                              "work": {}, "health": 0.92 - 0.05 * i, "fed": 1.0, "grievance": 0.1 + 0.1 * i,
                              "speech": {"Port talk": 0.7, "Farm talk": 0.3} if p != "Farm" else {"Farm talk": 1.0},
                              "ways": {"shared table": 0.5}, "line": p}
            w = m - old - young
            jobs = {"rich": ("trade", "law"), "middling": ("machine", "power", "medicine"), "poor": ("farm", "ship", "air")}[name]
            for j in jobs: s["groups"][g]["work"][j] = int(w * 0.92 / len(jobs))
            s["owners"][g] = {"place": p, "kind": "household", "group": g, "shares": {}}
            s["stores"][g] = {"scrip": m * cash, "food": m * 10}
        for kind, per in (("farm", 200), ("reactor", 20_000), ("airplant", 5_000), ("shop", 2_000), ("mine", 3_000), ("ship", 8_000)):
            firm = f"{p} {kind} firm"
            s["owners"][firm] = {"place": p, "kind": "firm", "shares": {f"{p} rich": 70, f"{p} middling": 30}}
            s["stores"][firm] = {"scrip": n * 50, "parts": n // 10 + 5, "food": n * 20 if kind == "farm" else 0,
                                 "fuel": n * 400 if kind == "reactor" else 0, "ore": 0, "power": 0, "water": n * 50}
            s["works"][f"{p} {kind}"] = {"place": p, "owner": firm, "kind": kind, "count": max(1, n // per), "condition": 0.85}
        s["powers"][p] = {"holder": hall, "rests_on": {"air": 0.6, "law": 0.4}, "backing": {f"{p} rich": 0.8, f"{p} middling": 0.5, f"{p} poor": 0.3},
                          "rules": {"tax": 0.07, "ration": "equal"}}
        s["promises"][f"{p} loan"] = {"from": f"{p} farm firm", "to": bank, "good": "scrip", "amount": n * 30, "due": 365, "every": 0, "kind": "loan", "late": 0}
    for (a, b), d in days.items():
        for x, y in ((a, b), (b, a)): s["places"][x]["near"][y] = {"days": d, "kwh_per_kg": 2.0}
    return s


def drawer(seed, name, day):
    def draw(label):
        h = hashlib.blake2b(f"{seed}|{name}|{day}|{label}".encode(), digest_size=8).digest()
        return int.from_bytes(h, "big") / 2**64
    return draw


def whole(x): return isinstance(x, int) and not isinstance(x, bool)


def at(state, path):
    """Find the longest-key match so ids may contain spaces but not dots."""
    here = state; keys = path.split(".")
    for k in keys[:-1]: here = here.setdefault(k, {})
    return here, keys[-1]


def apply(s, rule, changes, faults):
    """Grant what can be granted, in order. The real core shares scarce things out fairly."""
    short = 0
    def bad(c, text): faults.append(f"day {s['day']}: {text}: {json.dumps(c, default=str)[:200]}")
    for c in changes:
        do = c.get("do")
        if do not in NEED: bad(c, "unknown do"); continue
        gone = [k for k in NEED[do] if k not in c]
        if gone: bad(c, f"missing {gone}"); continue
        if not str(c.get("why", "")).strip(): bad(c, "no why"); continue
        if do == "move":
            if not whole(c["amount"]) or c["amount"] < 0: bad(c, "amount must be a whole number, zero or more"); continue
            if c["from"] not in s["owners"] or c["to"] not in s["owners"]: bad(c, "unknown owner"); continue
            have = s["stores"].setdefault(c["from"], {}).get(c["good"], 0); q = min(have, c["amount"]); short += q < c["amount"]
            s["stores"][c["from"]][c["good"]] = have - q
            to = s["stores"].setdefault(c["to"], {}); to[c["good"]] = to.get(c["good"], 0) + q
        elif do == "turn":
            if c["owner"] not in s["owners"]: bad(c, "unknown owner"); continue
            uses, makes, src = c.get("uses", {}), c.get("makes", {}), c.get("from", "")
            if src not in SOURCES: bad(c, "unknown from"); continue
            if any(not whole(v) or v < 0 for v in [*uses.values(), *makes.values()]): bad(c, "whole numbers, zero or more"); continue
            if makes and not uses and not src: bad(c, "something from nothing: name what it uses or where it is from"); continue
            if "scrip" in makes and src != "mint": bad(c, "money made without a mint"); continue
            st = s["stores"].setdefault(c["owner"], {})
            part = min([1.0] + [st.get(g, 0) / v for g, v in uses.items() if v]); short += part < 1
            if src == "deposit":
                dep = s["deposits"].get(s["owners"][c["owner"]]["place"], {})
                for g, v in makes.items():
                    if g in dep: part = min(part, dep[g]["left"] / v if v else 1)
                for g, v in makes.items():
                    if g in dep: dep[g]["left"] -= int(v * part)
            for g, v in uses.items(): st[g] = st.get(g, 0) - int(v * part)
            for g, v in makes.items(): st[g] = st.get(g, 0) + int(v * part)
        elif do == "people":
            g = s["groups"].get(c["group"])
            if g is None: bad(c, "unknown group"); continue
            if c["how"] not in ("born", "died", "aged", "moved"): bad(c, "unknown how"); continue
            tog, _, tob = str(c.get("to", "")).partition(":")
            if c["how"] in ("aged", "moved") and (tog not in s["groups"] or (tob and tob not in BANDS)): bad(c, "needs to: a group, or group:band"); continue
            for band, k in c["count"].items():
                if band not in BANDS or not whole(k) or k < 0: bad(c, "count needs young, working or old and whole numbers"); break
                if c["how"] == "born":
                    if band != "young": bad(c, "people are born young"); break
                    g["people"]["young"] += k; continue
                q = min(k, g["people"][band]); short += q < k; g["people"][band] -= q
                if c["how"] != "died": s["groups"][tog]["people"][tob or band] += q
        elif do == "set":
            p = c["at"]; root = p.split(".")
            own = p.startswith(f"known.{rule.NAME}.") or any(
                root[0] == f.split(".")[0] and (len(f.split(".")) == 1 or f.split(".")[1] in root[1:]) for f in rule.SETS)
            if not own: bad(c, "not this rule's field"); continue
            if isinstance(c["to"], float) and not math.isfinite(c["to"]): bad(c, "not a finite number"); continue
            here, k = at(s, p); here[k] = c["to"]
        elif do == "promise": s["promises"][c["id"]] = {"every": 0, "kind": "debt", "late": 0, **{k: v for k, v in c.items() if k not in ("do", "why", "causes", "id")}}
        elif do in ("keep", "break"):
            if s["promises"].pop(c["id"], None) is None: bad(c, "unknown promise")
        elif do == "new":
            if c["part"] not in s or c["id"] in s[c["part"]]: bad(c, "unknown part, or already there"); continue
            s[c["part"]][c["id"]] = copy.deepcopy(c["value"])
        elif do == "end":
            if s.get(c["part"], {}).pop(c["id"], None) is None: bad(c, "nothing there to end")
        elif do == "tell":
            s["events"].append({"id": f"E{s.get('told', 0)}", "day": s["day"], "place": c["place"], "what": c["what"], "causes": c.get("causes", [])})
            s["told"] = s.get("told", 0) + 1; s["events"] = s["events"][-400:]
    return short


def run(rule, days, step, seed, start=None):
    s = start or small_world(); faults, said = [], []
    n = {k: v["is"] for k, v in rule.NUMBERS.items()}
    while s["day"] < days:
        d = min(step, days - s["day"]); view = copy.deepcopy(s); before = json.dumps(view, sort_keys=True, default=str) if s["day"] < 3 * step else None
        changes = rule.step(view, d, n, drawer(seed, rule.NAME, s["day"]))
        if before is not None and json.dumps(view, sort_keys=True, default=str) != before: faults.append("the rule changed the state it was only meant to read")
        apply(s, rule, changes, faults)
        said += [f"day {s['day']}: {c['place']}: {c['what']}" for c in changes if c.get("do") == "tell" and "what" in c and "place" in c]
        s["day"] += d
        if len(faults) > 20: break
    return s, faults, said


def totals(s):
    t = {}
    for g in s["groups"].values():
        for b in BANDS: t[f"people {b}"] = t.get(f"people {b}", 0) + g["people"][b]
        for f in ("health", "fed", "grievance"): t[f] = t.get(f, 0) + g[f] / len(s["groups"])
    for st in s["stores"].values():
        for g, v in st.items(): t[g] = t.get(g, 0) + v
    for w in s["works"].values(): t["condition"] = t.get("condition", 0) + w["condition"] / len(s["works"]); t["works"] = t.get("works", 0) + w["count"]
    t["promises"] = len(s["promises"])
    return t


def main():
    a = argparse.ArgumentParser(); a.add_argument("name"); a.add_argument("--years", type=float, default=10)
    a.add_argument("--seed", type=int, default=1); a.add_argument("--show", action="store_true"); a = a.parse_args()
    rule = importlib.import_module(f"methuselah.sim.rules.{a.name}"); wrong = []
    for f in ("NAME", "ABOUT", "STEPS", "SETS", "NUMBERS", "step"):
        if not hasattr(rule, f): sys.exit(f"the rule has no {f}")
    if rule.NAME != a.name: wrong.append("NAME and the file name differ")
    for k, v in rule.NUMBERS.items():
        miss = [f for f in ("is", "low", "high", "unit", "sure", "why", "source") if f not in v]
        if miss: wrong.append(f"number {k} lacks {miss}"); continue
        if v["sure"] not in ("measured", "estimated", "guess"): wrong.append(f"number {k}: sure must be measured, estimated or guess")
        if v["sure"] == "measured" and not str(v["source"]).startswith("http"): wrong.append(f"number {k} is called measured without a link")
        if isinstance(v["is"], (int, float)) and not v["low"] <= v["is"] <= v["high"]: wrong.append(f"number {k} lies outside its own range")
    days = int(a.years * 365); ends = {}
    for step in rule.STEPS:
        if step > days: continue
        t0 = time.time(); s, faults, said = run(rule, days, step, a.seed); ends[step] = totals(s)
        print(f"steps of {step} days: {time.time() - t0:.2f} s, {len(said)} events, {len(faults)} faults")
        wrong += [f"[{step}] {f}" for f in faults[:5]]
        if a.show: print("  " + "\n  ".join(said[:12]))
        if step == max(x for x in rule.STEPS if x <= days):
            again = run(rule, days, step, a.seed)[0]
            if json.dumps(again, sort_keys=True, default=str) != json.dumps(s, sort_keys=True, default=str): wrong.append("the same seed gave two results")
    start = totals(small_world()); keys = sorted(set().union(*ends.values()) if ends else [])
    print(f"{'':16}{'start':>16}" + "".join(f"{f'{k} days':>16}" for k in ends))
    for k in keys:
        row = [e.get(k, 0) for e in ends.values()]; moved = any(abs(x - start.get(k, 0)) > 1e-9 for x in row)
        if not moved: continue
        spread = (max(row) - min(row)) / max(1e-9, max(abs(x) for x in row)); mark = "  <- steps disagree" if spread > 0.10 else ""
        print(f"{k:16}{start.get(k, 0):>16,.3f}" + "".join(f"{x:>16,.3f}" for x in row) + mark)
    for w in dict.fromkeys(wrong): print("WRONG", w)
    print("form is good" if not wrong else f"{len(wrong)} things to fix"); sys.exit(bool(wrong))


if __name__ == "__main__":
    main()
