"""python3 -m methuselah.play: start the game server and open the browser."""

from __future__ import annotations

import argparse
import signal
import sys
import threading
import webbrowser
from pathlib import Path

from methuselah.play.saves import Saves
from methuselah.play.server import App, make_server


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m methuselah.play", description="Play Methuselah in your browser.")
    ap.add_argument("--no-browser", action="store_true", help="print the address and do not open a browser")
    ap.add_argument("--port", type=int, default=None, help="use this port (default 8260, or any free one)")
    ap.add_argument("--data", type=Path, default=None, help="keep games in this folder instead of your data folder")
    args = ap.parse_args(argv)
    app = App(Saves(args.data))
    try:
        server = make_server(app, args.port)
    except OSError as exc:
        print(f"Port {args.port} is not free: {exc}", file=sys.stderr)
        return 1
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=server.shutdown, daemon=True).start())
    print(f"Methuselah is running at {server.url}")
    print(f"Your games are kept in {app.saves.root}")
    print("Press Ctrl+C to stop. The game saves itself.", flush=True)
    if not args.no_browser:
        threading.Thread(target=webbrowser.open, args=(server.url,), daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        server.server_close()
        app.close_all()
    return 0


if __name__ == "__main__":
    sys.exit(main())
