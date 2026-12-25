"""The drafting bench. Start it with: python3 tools/drafting_bench"""
import argparse
import random
import sys
import textwrap

from game import Game, Over


def say(text=""):
    for line in text.split("\n"):
        print(line if len(line) <= 92 else textwrap.fill(line, 92, subsequent_indent="  " if line.startswith("  ") else ""), flush=True)


def choose(prompt, options, step):
    say("\n" + prompt)
    for i, (_, text) in enumerate(options, 1):
        print(f"  {i} {text}")
    while True:
        try:
            typed = input("> ").strip().lower()
        except EOFError:
            typed = "q"
        if typed == "q":
            raise Over
        if typed.isdigit() and 1 <= int(typed) <= len(options):
            print()
            return options[int(typed) - 1][0]
        price = typed.replace(",", "").replace(" ", "")
        if step[0] == "price" and price.isdigit() and int(price) >= 10_000:
            print()
            return (int(price),)
        print(f"A number from 1 to {len(options)}, or q to stop.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(prog="python3 tools/drafting_bench", description="A small game about making things for people.")
    p.add_argument("--seed", type=int, default=random.randrange(10_000), help="play the same ten years again")
    seed = p.parse_args().seed
    say(f"THE DRAFTING BENCH (seed {seed}). Type a number, or q to stop.\n")
    try:
        Game(seed, choose, say).play()
    except (Over, KeyboardInterrupt):
        sys.exit(0)
