"""CLI entry point: python3 -m tools.watch [--seed N] [--residents N] [--fake] [--json] [--load PATH] [--save PATH] [command ...]."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

from tools.watch.fishbowl import DEFAULT_START, Fishbowl
from tools.watch.loader import load_station_class


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python3 -m tools.watch",
        description="Plain-text fishbowl for inspecting Ceres's living station simulation.",
    )
    parser.add_argument("--seed", type=int, default=1, help="Simulation seed (default: 1)")
    parser.add_argument("--residents", type=int, default=500, help="Number of residents (default: 500)")
    parser.add_argument("--fake", action="store_true", help="Force the stand-in station instead of methuselah.society")
    parser.add_argument("--json", action="store_true", help="Emit JSON output for scripts/agents")
    parser.add_argument("--load", metavar="PATH", help="Load station state from PATH instead of creating a new one")
    parser.add_argument("--save", metavar="PATH", help="Save station state to PATH when done")
    parser.add_argument("--start", default=DEFAULT_START, help=f"ISO start time (default: {DEFAULT_START})")
    parser.add_argument("command", nargs=argparse.REMAINDER, help="Optional single command to run and exit")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    station_cls, source = load_station_class(force_fake=args.fake)
    if args.load:
        load_path = Path(args.load)
        if not load_path.is_file():
            print(f"error: save file not found: {load_path}", file=sys.stderr)
            return 1
        station = station_cls.load(load_path)
    else:
        station = station_cls.new(seed=args.seed, residents=args.residents, start=args.start)
    bowl = Fishbowl(station, source=source)

    cmd = list(args.command)
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if cmd:
        rc, output = bowl.execute(cmd, as_json=args.json)
        if output:
            stream = sys.stderr if (rc != 0 and not args.json) else sys.stdout
            print(output, file=stream)
        if args.save and rc == 0:
            station.save(args.save)
        return rc

    if args.json:
        parser.error("--json requires a command")

    try:
        rc = bowl.repl()
    except (KeyboardInterrupt, EOFError):
        print()
        rc = 0
    if args.save:
        station.save(args.save)
    return rc


if __name__ == "__main__":
    sys.exit(main())
