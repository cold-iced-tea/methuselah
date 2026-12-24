"""CLI entry point: python3 -m tools.watch [--seed N] [--residents N] [--speed ...] [--fake]."""

from __future__ import annotations

import argparse
import signal
import sys
from typing import Sequence

from tools.watch.server import DEFAULT_START, create_server, parse_speed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python3 -m tools.watch",
        description="Serve a quiet local live view of Ceres for Methuselah.",
    )
    parser.add_argument("--seed", type=int, default=1, help="Simulation seed (default: 1)")
    parser.add_argument("--residents", type=int, default=500, help="Number of residents (default: 500)")
    parser.add_argument(
        "--speed",
        default="hour",
        help="Initial speed: pause, realtime, hour, day, or sim-minutes per second (default: hour)",
    )
    parser.add_argument("--fake", action="store_true", help="Force the stand-in station instead of methuselah.society")
    parser.add_argument("--port", type=int, default=0, help="TCP port on 127.0.0.1 (default: 0 for auto)")
    parser.add_argument("--start", default=DEFAULT_START, help=f"ISO start time (default: {DEFAULT_START})")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        speed = parse_speed(args.speed)
    except ValueError as exc:
        parser.error(str(exc))

    server, controller = create_server(
        seed=args.seed,
        residents=args.residents,
        speed=speed,
        force_fake=args.fake,
        port=args.port,
        start=args.start,
    )
    host, port = server.server_address[:2]
    url = f"http://{host}:{port}/"
    print(f"Ceres watch ({controller.source}, seed={args.seed}, residents={args.residents}): {url}", flush=True)

    controller.start_clock()

    def _shutdown(_signum: int, _frame: object) -> None:
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, _shutdown)
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    finally:
        controller.stop_clock()
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
