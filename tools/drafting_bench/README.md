# The drafting bench

    python3 tools/drafting_bench

A small game, 20 to 40 minutes. Type a number, or `q` to stop. It keeps nothing. `--seed 7` plays the same ten years again.

You run a six-person yard on Ceres with 40,000 scrip and one stock steam thruster. Ten callers come over about ten years. You ask each of them two or three things, answer up to three questions from your own people, and name a price.

- `parts.py`: part prices, **provisional**. Replace the table when `yard` settles, then run the proof.
- `model.py`: the sums. A `G` marks a guess.
- `game.py`: the callers, the yard, the years.
- `prove.py`: every design against every buyer, and whole games played by people who ask and people who do not. `python3 tools/drafting_bench/prove.py`, about ten seconds.

What two beginners said: `docs/playtests/drafting-bench.md`.

## What other packages would need later

Nothing here touches them.

- **yard**: a module design as data (heat, cores, opens or sealed) that turns into a parts list; a core made to boil water, since two heat exchangers stand in for one; core life and breakdown rate by heat.
- **makers**: rivals that copy a design they have seen sell, buy a licence, lease, and have a bad batch.
- **craft**: a count of what somebody has made of each kind, and the width of an honest guess from it. The clarity figures here are craft's; how many sets earn each is a guess.
- **finance** (or wherever prices live): a price for water and plate that a customer's sums can read, and shocks that move them.
- **folk**: a customer who remembers what you sold them, what you told them, and what you did when it broke.
- **society**: word getting round.
- **play**: saying a win or a loss as a reason with figures, from one person. That is what the yearly sums in `model.py` are for.
