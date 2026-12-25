"""Run one Game on its own thread and fan its changes out to every connected client.

SQLite connections belong to one thread, so nothing else touches the engine. Requests go in through
`call`, and clients listen through `subscribe`. The world only moves while somebody is connected.
"""

from __future__ import annotations

import os
import queue
import secrets
import threading
import time
import traceback
from concurrent.futures import Future
from pathlib import Path
from typing import Any, Callable

from methuselah.play import view
from methuselah.play.game import Game

GRACE_SECONDS = 15.0  # a reload or a dropped connection does not stop the clock
VIEWS: dict[str, Callable[..., dict[str, Any]]] = {
    "map": view.map_view, "people": view.people_view, "work": view.work_view, "money": view.money_view,
    "boards": view.boards_view, "promises": view.promises_view, "history": view.history_view,
}


class Busy(Exception):
    """Another copy of the client has this game open."""


class Host:
    def __init__(self, folder: Path) -> None:
        self.folder = Path(folder)
        self.sid = secrets.token_urlsafe(12)
        self._in: queue.Queue[tuple[Callable[[Game], Any], Future[Any]] | None] = queue.Queue()
        self._subs: dict[int, queue.Queue[dict[str, Any] | None]] = {}
        self._lock = threading.Lock()
        self._next_sub = 1
        self._alone_since: float | None = time.monotonic()
        self._held = False
        self.rev = 0
        self._last: dict[str, Any] = {}
        self._last_row = 0
        self._lockfile = self._claim()
        ready: Future[None] = Future()
        self.thread = threading.Thread(target=self._run, args=(ready,), daemon=True, name=f"game-{self.folder.name}")
        self.thread.start()
        try:
            ready.result(timeout=60)
        except BaseException:
            self._release()
            raise

    def _claim(self) -> Any:
        fh = open(self.folder / "lock", "a+", encoding="utf-8")  # noqa: SIM115 - held for the life of the game
        try:
            if os.name == "nt":
                import msvcrt

                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            fh.close()
            raise Busy("This game is already open in another window of the client.") from exc
        return fh

    def _release(self) -> None:
        self._lockfile.close()

    # ---------- called from any thread ----------

    def call(self, fn: Callable[[Game], Any], timeout: float = 120) -> Any:
        fut: Future[Any] = Future()
        self._in.put((fn, fut))
        return fut.result(timeout=timeout)

    def command(self, cmd: dict[str, Any]) -> dict[str, Any]:
        def run(game: Game) -> dict[str, Any]:
            after = game.log[-1]["id"] if game.log else 0
            out = game.command(cmd)
            state = self._publish(game)
            return {**out, "state": state, "log": [r for r in game.log if r["id"] > after]}

        return self.call(run)

    def view(self, name: str) -> dict[str, Any]:
        return self.call(lambda game: VIEWS[name](game.eng, game.meta.get("seen")) if name == "people" else VIEWS[name](game.eng))

    def snapshot(self) -> dict[str, Any]:
        return self.call(lambda game: {"state": self._publish(game), "log": game.log[-200:]})

    def subscribe(self) -> tuple[int, queue.Queue[dict[str, Any] | None]]:
        q: queue.Queue[dict[str, Any] | None] = queue.Queue(maxsize=500)

        def add(game: Game) -> int:
            if self._held:
                self._held = False
                game.set_now(game.sim0)
            q.put({"event": "hello", "data": {"state": self._publish(game), "log": game.log[-200:]}})
            with self._lock:
                n = self._next_sub
                self._next_sub += 1
                self._subs[n] = q
                self._alone_since = None
            return n

        return self.call(add), q

    def unsubscribe(self, n: int) -> None:
        with self._lock:
            self._subs.pop(n, None)
            if not self._subs:
                self._alone_since = time.monotonic()
        self._in.put((lambda _g: None, Future()))

    def close(self) -> None:
        self._in.put(None)
        self.thread.join(timeout=20)
        self._release()

    # ---------- the game's thread ----------

    def _hold(self, game: Game) -> bool:
        """Stop the clock when nobody is watching."""
        since = self._alone_since
        if since is None or self._held:
            return self._held
        if time.monotonic() - since >= GRACE_SECONDS:
            game._rebase()
            self._held = True
        return self._held

    def _run(self, ready: Future[None]) -> None:
        try:
            game = Game(self.folder)
        except BaseException as exc:  # handed to the caller
            ready.set_exception(exc)
            return
        self._last_row = game.log[-1]["id"] if game.log else 0
        ready.set_result(None)
        while True:
            held = self._hold(game)
            wake = None if held else game.next_wake()
            if not held and self._alone_since is not None:
                wake = min(wake if wake is not None else GRACE_SECONDS, GRACE_SECONDS)
            try:
                item = self._in.get(timeout=None if wake is None else max(0.02, min(wake, 3600)))
            except queue.Empty:
                if not self._hold(game):
                    try:
                        if game.pump():
                            self._publish(game)
                    except Exception:
                        traceback.print_exc()
                        game.paused = True  # do not spin on a broken step; the player can still save and leave
                        self._publish(game)
                continue
            if item is None:
                game.close()
                with self._lock:
                    for q in self._subs.values():
                        q.put(None)
                return
            fn, fut = item
            try:
                if self._held:
                    game.set_now(game.sim0)
                fut.set_result(fn(game))
            except BaseException as exc:  # handed to the caller
                fut.set_exception(exc)

    def _publish(self, game: Game) -> dict[str, Any]:
        """Send what changed. Nothing is sent when only the clock moved, so silence tells a client nothing."""
        state = game.public()
        rows = [r for r in game.log if r["id"] > self._last_row]
        bare = {k: v for k, v in state.items() if k != "time"}
        changed = bare != self._last
        if changed or rows:
            self.rev += 1
        self._last = bare
        state["rev"] = self.rev
        if rows:
            self._last_row = rows[-1]["id"]
        if changed or rows:
            msg = {"event": "update", "data": {"state": state, "log": rows}}
            with self._lock:
                for n, q in list(self._subs.items()):
                    try:
                        q.put_nowait(msg)
                    except queue.Full:
                        del self._subs[n]
        return state
