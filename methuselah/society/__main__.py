"""CLI entry point: python3 -m methuselah.society run --seed N --residents N --days N [--report FILE]."""

from __future__ import annotations

import argparse
from pathlib import Path

from .audit import format_audit, run_paper_audit
from .engine import MINUTES_PER_DAY, Simulation
from .report import format_report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python3 -m methuselah.society")
    sub = parser.add_subparsers(dest="cmd", required=True)
    run_p = sub.add_parser("run", help="Run Ceres living station simulation")
    run_p.add_argument("--seed", type=int, default=1)
    run_p.add_argument("--residents", type=int, default=500)
    run_p.add_argument("--days", type=int, default=365)
    run_p.add_argument("--report", type=str, default=None)
    run_p.add_argument("--calibration", type=str, default=None)
    aud_p = sub.add_parser("audit", help="Run ordinary-year paper audit from calibration.json")
    aud_p.add_argument("--calibration", type=str, default=None)
    args = parser.parse_args(argv)

    if args.cmd == "audit":
        print(format_audit(run_paper_audit(args.calibration)), end="")
        return 0

    sim = Simulation.new(seed=args.seed, residents=args.residents, calibration=args.calibration)
    sim.advance(args.days * MINUTES_PER_DAY)
    sim.check_invariants()
    text = format_report(sim)
    if args.report:
        out = Path(args.report)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(f"Wrote report to {out}")
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
