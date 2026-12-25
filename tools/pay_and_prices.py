"""Sums behind docs/places/pay-and-prices.md. Money is scrip; G marks a guess.

Run: python3 tools/pay_and_prices.py
"""
from math import log

SHIFTS = 240                    # paid shifts a year, eight hours each
WEEKS = 52
TAX = .07                       # station prototype
UNSKILLED, FIRST_TRADE, SKILLED = 130, 225, 275     # settled by the coordinator
DEBT = 60_000                   # (Kash) might owe
BOND, CONTRACT, FALSE_NAME = .085, .07, .18         # origins package
TRAINING = 280 + 650 + 380      # vacuum card, seam stamp, apprentice fee

# --- a week's costs, before tax -------------------------------------------
WATER = 7                       # 10 metered litres a day at 100 scrip a tonne
WEEK = {                        #  bunk, cabin, family of four
    "rent":                      (18 * 7, 30 * 7, 320),
    "food":                      (12 * 7, 12 * 7, 4 * 9 * 7 + 24),
    "metered water":             (WATER, WATER, 4 * WATER),
    "heat and power":            (0, 21, 40),
    "air":                       (0, 0, 0),
    "clinic":                    (15, 15, 60),
    "tools, cards, work clothes": (15, 20, 30),
    "everything else":           (35, 50, 120),
    "sent home":                 (50, 50, 50),
}
BUNK, CABIN, FAMILY = (sum(v[i] for v in WEEK.values()) for i in range(3))


def net(pay, shifts=SHIFTS):
    """A week's pay after tax, averaged over the year."""
    return pay * shifts * (1 - TAX) / WEEKS


def payment(debt, rate, years):
    """The level weekly payment that clears a debt in so many years."""
    r = rate / WEEKS
    return debt * r / (1 - (1 + r) ** -(years * WEEKS))


def clear(plan, debt=DEBT, rate=BOND):
    """Years to clear a debt. plan(week) gives what can be paid that week."""
    owed, week = debt, 0
    while owed > 0 and week < 60 * WEEKS:
        owed += owed * rate / WEEKS - plan(week)
        week += 1
    return week / WEEKS if owed <= 0 else None


def trade(week):
    if week < WEEKS:
        return net(UNSKILLED) - BUNK - TRAINING / WEEKS
    return net(FIRST_TRADE if week < 2 * WEEKS else SKILLED) - BUNK


def annuity(cost, rate, years):
    return cost * rate / (1 - (1 + rate) ** -years)


def show(name, years):
    print(f"  {name:<58}", "never" if years is None else f"{years:.1f} years")


def main():
    print("A week, in scrip            bunk  cabin  family")
    for k, v in WEEK.items():
        print(f"  {k:<26}{v[0]:>5}{v[1]:>7}{v[2]:>8}")
    print(f"  {'total before tax':<26}{BUNK:>5}{CABIN:>7}{FAMILY:>8}")

    print("\nWeekly pay: gross, tax, after tax; left over in a bunk and a cabin")
    for p in (110, UNSKILLED, 150, FIRST_TRADE, SKILLED, 305):
        g = p * SHIFTS / WEEKS
        print(f"  {p}: {g:.0f}, {g*TAX:.0f}, {net(p):.0f}; {net(p)-BUNK:.0f}, {net(p)-CABIN:.0f}")
    print("Family of four, left over:")
    for name, pays in (("one unskilled", [130]), ("one skilled", [275]),
                       ("two unskilled", [130, 130]), ("one of each", [130, 275])):
        print(f"  {name:<16}{sum(map(net, pays)) - FAMILY:.0f}")

    low = net(UNSKILLED) - BUNK
    print(f"\nThe bond, 60,000 at 8.5% over 5 years: {payment(DEBT, BOND, 5):.0f} a week; "
          f"over 10 years {payment(DEBT, BOND, 10):.0f}; first year's interest {DEBT*BOND:.0f}")
    print(f"Unskilled in a bunk has {low:.0f} a week")
    six = net(UNSKILLED, SHIFTS + WEEKS) - BUNK
    print(f"With one more shift every week {six:.0f}; and nothing sent home {six + 50:.0f}")
    print("Years to clear 60,000 at 8.5% unless said")
    show("unskilled all the way, bunk", clear(lambda w: low))
    show("  sending home 20% of pay after tax", clear(lambda w: low + 50 - .2 * net(UNSKILLED)))
    show("  in a cabin", clear(lambda w: net(UNSKILLED) - CABIN))
    show("  one more shift a week", clear(lambda w: six))
    show("  one more shift a week, nothing sent home", clear(lambda w: six + 50))
    show("  if living costs a third more", clear(lambda w: net(UNSKILLED) - BUNK * 4 / 3))
    show("  at 18%, the false-name rate", clear(lambda w: low, rate=FALSE_NAME))
    show("  a company contract, 34,000 at 7%", clear(lambda w: low, 34_000, CONTRACT))
    show("unskilled a year, 225 for a year, then 275", clear(trade))
    show("  the same, straight to 275 after a year",
         clear(lambda w: trade(w) if w < WEEKS else net(SKILLED) - BUNK))
    show("  the same, moving to a cabin after the first year",
         clear(lambda w: trade(w) - (CABIN - BUNK if w >= WEEKS else 0)))
    show("  the same, with one more shift a week in the first year",
         clear(lambda w: trade(w) + (six - low if w < WEEKS else 0)))
    show("skilled at 275 from the start, bunk", clear(lambda w: net(SKILLED) - BUNK))
    show("  in a cabin", clear(lambda w: net(SKILLED) - CABIN))
    show("skilled at 225 for a year, then 275, bunk",
         clear(lambda w: net(FIRST_TRADE if w < WEEKS else SKILLED) - BUNK))

    print("\nRobots, a year")
    cell = 65_839 * 3.5                                 # docs/research/checks/work.md
    parts = {"capital, 12 years at 6.5%": annuity(cell, .065, 12),
             "upkeep at 7% G": .07 * cell,
             "power, 3 kW for 20 h a day at 12 a MWh": 3 * 20 * 365 / 1000 * 12,
             "a quarter of a skilled hand": SKILLED * SHIFTS / 4}
    total = sum(parts.values())
    print(f"  working cell costs {cell:,.0f} to buy")
    for k, v in parts.items():
        print(f"    {k:<42}{v:>9,.0f}")
    jobs = 20 / 8 * 350 / SHIFTS
    print(f"    total {total:,.0f}; at 20 h a day, 350 days, it fills {jobs:.1f} jobs, {total/jobs:,.0f} each")
    bot = 40 * SHIFTS
    print(f"  hired loader bot, 40 a day for {SHIFTS} days: {bot:,}; leased all year at 240 a week {240*52:,}")
    for name, p in (("counter", 110), ("loader", 130), ("orderly", 150)):
        print(f"    {name}: wage {p*SHIFTS:,}; cell pays once it replaces {total/(p*SHIFTS):.1f} people; "
              f"bot pays once it adds {bot/(p*SHIFTS):.0%} to one person's work")

    print("\nOther figures")
    share, duty = 9_199, 12 * UNSKILLED                                       # tools/port_ledger.py
    print(f"  share pays {share}, {share-duty} after duty: worth {(share-duty)/.08:,.0f} at 8%; 12,000 would return {share/12_000:.0%}")
    print(f"  great house, 500 shares: {500*share:,}, {500*(share-duty):,} after duty")
    print(f"  slow fare, 460 town shifts: {460*UNSKILLED:,}; fast from the ground, 940: {940*UNSKILLED:,}")
    print(f"  bowl at 6 is {6/UNSKILLED:.3f} of a shift, a bunk at 18 is {18/UNSKILLED:.2f}")
    print(f"  four-hour shift: unskilled {UNSKILLED/2:.0f}, skilled {FIRST_TRADE/2:.0f} to {305/2:.0f}, middle {SKILLED/2:.0f}")
    print(f"  nine weeks as a ship's hand: {45*UNSKILLED - 9*(126+84):,} after bed and board")
    print(f"  family rent 320 a week is {320*52/12:,.0f} a month, {320*52/12/UNSKILLED:.1f} shifts")


if __name__ == "__main__":
    main()
