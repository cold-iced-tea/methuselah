"""Sums behind docs/research/government-and-expansion.md. Money is scrip; G marks a guess.

Run: python3 tools/town_of_200.py

A player-founded town of 200 makes three bad decisions. Every payment has a
payer and a payee, and scrip and town tokens are both counted again each month.
"""
UNSKILLED, SKILLED, AIR_TECH = 130, 275, 290        # a shift, docs/places/pay-and-prices.md
SHIFTS = 240                                        # paid shifts a year
WORKERS = {UNSKILLED: 90, SKILLED: 40}              # G: 130 of 200 people work
WATCH = 3 * 365 * AIR_TECH                          # one person awake at the air plant, always
SPARES = 40_000                                     # G: bought outside, so in scrip only
CASH = 120_000                                      # G: what the founders put in
LOAN, RATE, TERM = 150_000, .18, 24                 # G on the size; 18% is the false-name rate


def pay_base(unskilled=90, skilled=40):
    return SHIFTS * (unskilled * UNSKILLED + skilled * SKILLED)


def level_payment(debt, rate, months):
    r = rate / 12
    return round(debt * r / (1 - (1 + r) ** -months))


def month_of(year_total, month):
    """A twelfth in whole numbers, so that twelve of them make the year exactly."""
    return year_total * month // 12 - year_total * (month - 1) // 12


def run(token_share, loan_month=None, months=36, rate=.04):
    """token_share(month): the part of the watch's pay handed over in tokens."""
    town, tokens = CASH, 0                          # tokens: held by people, owed by the town
    book = {"town": CASH, "people": 0, "bank": 0, "outside": 0}
    rows, owed_payment = [], level_payment(LOAN, RATE, TERM)
    for m in range(1, months + 1):
        move = lambda a, b, n: (book.__setitem__(a, book[a] - n), book.__setitem__(b, book[b] + n))
        if m == loan_month:
            move("bank", "town", LOAN)
            move("town", "people", tokens)          # buys back every token at face value
            bought, tokens = tokens, 0
        else:
            bought = 0
        tax = month_of(round(pay_base() * rate), m)
        in_tokens = min(tokens, tax)                # people hand over the worse money first
        tokens -= in_tokens
        move("people", "town", tax - in_tokens)
        watch = month_of(WATCH, m)
        new = round(watch * token_share(m))
        bill = watch - new + month_of(SPARES, m)
        due = owed_payment if loan_month and loan_month < m <= loan_month + TERM else 0
        if book["town"] < bill + due:
            rows.append((m, tax - in_tokens, in_tokens, new, bill + due, book["town"], tokens, bought, "SHORT: this is what it has, not what is left"))
            break
        move("town", "people", watch - new)
        move("town", "outside", month_of(SPARES, m))
        move("town", "bank", due)
        tokens += new
        rows.append((m, tax - in_tokens, in_tokens, new, bill + due, book["town"], tokens, bought, ""))
        assert sum(book.values()) == CASH           # scrip is neither made nor lost
    return rows


def show(title, rows):
    print(f"\n{title}\n  month  scrip in  tokens in  tokens out  scrip out     cash  tokens held")
    for m, a, b, c, d, e, f, g, note in rows:
        print(f"  {m:>5}{a:>10,}{b:>11,}{c:>12,}{d:>11,}{e:>9,}{f:>13,} {note}"
              + (f" (bought back {g:,})" if g else ""))


def main():
    base, need = pay_base(), WATCH + SPARES
    print(f"Pay in the town a year {base:,}; 7% of it {base*.07:,.0f}; 4% {base*.04:,.0f}")
    print(f"One post at the air plant, day and night: {3*365:,} shifts, {WATCH:,}; with spares {need:,}")
    print(f"Left over at 7%: {base*.07-need:,.0f}. Short at 4%: {need-base*.04:,.0f}, {(need-base*.04)/12:,.0f} a month")
    print(f"Rate that just covers it: {need/base:.2%}")
    print(f"Or in work instead of money: {3*365/sum(WORKERS.values()):.1f} shifts a worker a year")

    start = 11
    show("1. Tax cut to 4%, nothing else", run(lambda m: 0))
    show("2. Half the watch paid in tokens from month 11: it buys one month",
         run(lambda m: .5 if m >= start else 0)[start - 2:])
    both = lambda m: 0 if m < start else .5 if m == start else 1
    short = run(both)[-1][0]
    show(f"3. The same, then a loan in month {short} buys the tokens back",
         run(lambda m: both(m) if m < short else 0, loan_month=short)[start - 2:])

    due = 12 * level_payment(LOAN, RATE, TERM)
    print(f"\nThe loan: {level_payment(LOAN, RATE, TERM):,} a month, {due:,} a year")
    left = pay_base(skilled=20)
    print(f"Rate that covers everything afterwards: {(need+due)/base:.2%}; "
          f"if 20 of the 40 skilled have left, {(need+due)/left:.2%}, and without the loan {need/left:.2%}")
    print(f"A technician paid half in tokens worth 60% (G) gets {AIR_TECH*(.5+.5*.6):.0f} a shift, against {SKILLED} elsewhere")

    runs = [21_782, 21_782, 21_782, 10_907, -1_100, -9_100]     # claims 0ce7a2c, seed 2180
    fixed = 24_000
    print("\nThe Juling dig: five people already paid and fed, 30 days a run, full lease 24,000")
    for n in (3, 4, 5, 6):
        print(f"  stop after {n}: {sum(runs[:n])-fixed:,}")

    print("\nMidnights, at 6 microseconds a line and 30 a separate deal")
    lines = 1_000 * 2 * sum(WORKERS.values())
    print(f"  1,000 towns pay and tax {lines:,} lines: {lines*6e-6:.2f} s in one night, {lines*6e-6/7:.2f} s spread over a week")
    print(f"  15,000 routines all due at once, one deal each: {15_000*30e-6:.2f} s")


if __name__ == "__main__":
    main()
