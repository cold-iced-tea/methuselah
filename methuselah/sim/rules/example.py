"""An example only, to show the shape. Not used by the engine."""
import math
NAME = "example"
ABOUT = "Food spoils in store, and dry stores spoil more slowly."
STEPS = (1, 30, 365, 1825)
SETS = ()
ASKS = ()
NUMBERS = {
    "spoils_a_year": {"is": 0.04, "low": 0.01, "high": 0.10, "unit": "share a year", "sure": "guess",
                      "why": "dry grain in a sealed bin loses a few parts in a hundred a year", "source": ""},
}


def step(state, days, n, draw):
    lost = 1 - math.exp(-n["spoils_a_year"] * days / 365)
    out = []
    for owner, store in state["stores"].items():
        want = store.get("food", 0) * lost
        kg = int(want) + (draw(owner) < want - int(want))   # whole kilograms, fair on average
        if kg:
            out.append({"do": "turn", "owner": owner, "uses": {"food": kg}, "why": "spoiled in store"})
    return out
