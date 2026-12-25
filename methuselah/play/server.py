"""The local web server: static page, JSON API and an event stream. Standard library only.

    GET  /api/games                          list games
    POST /api/games            {name}        start a new game
    POST /api/games/<id>/open                -> {session}
    POST /api/games/<id>/rename {name}
    POST /api/games/<id>/away                put a game away (moved, never deleted)
    GET  /api/sessions/<sid>                 state and recent story
    GET  /api/sessions/<sid>/view/<name>     map, people, work, money, boards, promises, history
    GET  /api/sessions/<sid>/events          server-sent events: hello, update
    POST /api/sessions/<sid>/command         {do: ...}
    POST /api/sessions/<sid>/feedback        {text}
    POST /api/sessions/<sid>/close

Every /api request needs the X-Methuselah-Token header. The token is new on each run and reaches the
page in the URL fragment, which browsers never send over the network. The server listens on
127.0.0.1 only and refuses any other Host or Origin, so another web page can neither read nor command it.
"""

from __future__ import annotations

import hmac
import json
import queue
import secrets
import socket
import sys
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from methuselah.operations import RefusalError
from methuselah.play.host import VIEWS, Busy, Host
from methuselah.play.saves import Saves

STATIC = Path(__file__).resolve().parent / "static"
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".woff2": "font/woff2", ".txt": "text/plain; charset=utf-8", ".svg": "image/svg+xml"}
MAX_BODY = 64 * 1024
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self'; connect-src 'self'; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


class Fail(Exception):
    def __init__(self, status: int, reason: str) -> None:
        super().__init__(reason)
        self.status = status


class App:
    """Open games by session. One save has one running world, however many clients watch it."""

    def __init__(self, saves: Saves, token: str | None = None) -> None:
        self.saves = saves
        self.token = token or secrets.token_urlsafe(24)
        self.hosts: dict[str, Host] = {}
        self.lock = threading.Lock()

    def open(self, save_id: str) -> str:
        folder = self.saves.folder(save_id)
        with self.lock:
            for h in self.hosts.values():
                if h.folder == folder:
                    return h.sid
            h = Host(folder)
            self.hosts[h.sid] = h
            return h.sid

    def host(self, sid: str) -> Host:
        h = self.hosts.get(sid)
        if h is None:
            raise Fail(404, "This game is not open.")
        return h

    def running(self, save_id: str) -> Host | None:
        return next((h for h in list(self.hosts.values()) if h.folder.name == save_id), None)

    def close(self, sid: str) -> None:
        with self.lock:
            h = self.hosts.pop(sid, None)
        if h:
            h.close()

    def close_all(self) -> None:
        for sid in list(self.hosts):
            self.close(sid)


class Handler(BaseHTTPRequestHandler):
    server: Server
    protocol_version = "HTTP/1.1"
    server_version = "Methuselah"
    sys_version = ""

    def log_message(self, format: str, *args: Any) -> None:
        pass

    # ---------- checks ----------

    def _guard(self, api: bool) -> None:
        if self.headers.get("Host", "").lower() not in self.server.names:
            raise Fail(403, "Wrong host.")
        origin = self.headers.get("Origin")
        if origin is not None and origin.lower() not in {f"http://{n}" for n in self.server.names}:
            raise Fail(403, "Wrong origin.")
        site = self.headers.get("Sec-Fetch-Site")
        if api and site not in (None, "same-origin", "none"):
            raise Fail(403, "Wrong origin.")
        if api and not hmac.compare_digest(self.headers.get("X-Methuselah-Token", "").encode(), self.server.app.token.encode()):
            raise Fail(401, "This page belongs to an earlier run. Open the new address shown in the terminal.")

    def _body(self) -> dict[str, Any]:
        if self.headers.get("Transfer-Encoding"):
            raise Fail(411, "Send a length.")
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError as exc:
            raise Fail(400, "Bad length.") from exc
        if n < 0 or n > MAX_BODY:
            self.close_connection = True
            raise Fail(413, "Too long.")
        raw = self.rfile.read(n) if n else b"{}"
        if n and not self.headers.get("Content-Type", "").startswith("application/json"):
            raise Fail(415, "Send JSON.")
        try:
            data = json.loads(raw)
        except ValueError as exc:
            raise Fail(400, "Bad JSON.") from exc
        if not isinstance(data, dict):
            raise Fail(400, "Send a JSON object.")
        return data

    # ---------- replies ----------

    def _headers(self, status: int, ctype: str, length: int | None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        if length is not None:
            self.send_header("Content-Length", str(length))
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cache-Control", "no-store" if not ctype.startswith("font/") else "max-age=604800")
        self.end_headers()

    def _json(self, data: Any, status: int = 200) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self._headers(status, "application/json; charset=utf-8", len(raw))
        if self.command != "HEAD":
            self.wfile.write(raw)

    def _run(self, fn: Any, api: bool) -> None:
        try:
            self._guard(api)
            fn()
        except Fail as exc:
            if self.command == "POST":
                self.close_connection = True
            self._json({"ok": False, "reason": str(exc)}, exc.status)
        except KeyError as exc:
            self._json({"ok": False, "reason": str(exc.args[0]) if exc.args else "Not found."}, 404)
        except Busy as exc:
            self._json({"ok": False, "reason": str(exc)}, 409)
        except RefusalError as exc:
            self._json({"ok": False, "reason": str(exc)}, 400)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception:
            traceback.print_exc(file=sys.stderr)
            self._json({"ok": False, "reason": "Something went wrong in the server. The details are in the terminal."}, 500)

    # ---------- routes ----------

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path.startswith("/api/"):
            self._run(lambda: self._get_api(path.strip("/").split("/")[1:]), True)
        else:
            self._run(lambda: self._static(path), False)

    def do_POST(self) -> None:
        path = urlsplit(self.path).path
        self._run(lambda: self._post_api(path.strip("/").split("/")[1:]), True)

    def _static(self, path: str) -> None:
        name = "index.html" if path in ("/", "") else path.lstrip("/")
        target = (STATIC / name).resolve()
        if not target.is_relative_to(STATIC) or not target.is_file() or target.suffix not in TYPES:
            raise Fail(404, "Not found.")
        raw = target.read_bytes()
        self._headers(200, TYPES[target.suffix], len(raw))
        self.wfile.write(raw)

    def _get_api(self, p: list[str]) -> None:
        app = self.server.app
        if p == ["games"]:
            self._json({"games": app.saves.listing(), "folder": str(app.saves.root)})
        elif len(p) == 2 and p[0] == "sessions":
            self._json(app.host(p[1]).snapshot())
        elif len(p) == 4 and p[0] == "sessions" and p[2] == "view" and p[3] in VIEWS:
            self._json(app.host(p[1]).view(p[3]))
        elif len(p) == 3 and p[0] == "sessions" and p[2] == "events":
            self._events(app.host(p[1]))
        else:
            raise Fail(404, "Not found.")

    def _post_api(self, p: list[str]) -> None:
        app, body = self.server.app, self._body()
        if p == ["games"]:
            self._json({"id": app.saves.create(str(body.get("name") or ""), player=str(body.get("player") or ""))})
        elif len(p) == 3 and p[0] == "games" and p[2] == "open":
            self._json({"session": app.open(p[1])})
        elif len(p) == 3 and p[0] == "games" and p[2] == "rename":
            h = app.running(p[1])
            if h:
                app.close(h.sid)
            app.saves.rename(p[1], str(body.get("name") or ""))
            self._json({"ok": True})
        elif len(p) == 3 and p[0] == "games" and p[2] == "away":
            h = app.running(p[1])
            if h:
                app.close(h.sid)
            app.saves.put_away(p[1])
            self._json({"ok": True})
        elif len(p) == 3 and p[0] == "sessions" and p[2] == "command":
            self._json(app.host(p[1]).command(body))
        elif len(p) == 3 and p[0] == "sessions" and p[2] == "feedback":
            text = str(body.get("text") or "").strip()[:4000]
            if not text:
                raise Fail(400, "Write something first.")
            ctx = app.host(p[1]).call(lambda g: g.moment())
            path = app.saves.feedback(text, ctx)
            self._json({"ok": True, "file": str(path)})
        elif len(p) == 3 and p[0] == "sessions" and p[2] == "close":
            app.close(p[1])
            self._json({"ok": True})
        else:
            raise Fail(404, "Not found.")

    def _events(self, host: Host) -> None:
        n, q = host.subscribe()
        try:
            self._headers(200, "text/event-stream; charset=utf-8", None)
            self.close_connection = True
            while True:
                try:
                    msg = q.get(timeout=10)
                except queue.Empty:
                    self.wfile.write(b": still here\n\n")
                    self.wfile.flush()
                    continue
                if msg is None:
                    return
                data = json.dumps(msg["data"], ensure_ascii=False)
                self.wfile.write(f"event: {msg['event']}\ndata: {data}\n\n".encode())
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass
        finally:
            host.unsubscribe(n)


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, app: App, port: int = 0) -> None:
        super().__init__(("127.0.0.1", port), Handler)
        self.app = app
        self.port = int(self.server_address[1])
        self.names = {f"127.0.0.1:{self.port}", f"localhost:{self.port}"}

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/#{self.app.token}"


def make_server(app: App, port: int | None) -> Server:
    """Use the usual port when it is free, so the address stays familiar."""
    if port is not None:
        return Server(app, port)
    try:
        with socket.create_connection(("127.0.0.1", 8260), timeout=0.2):
            return Server(app, 0)
    except OSError:
        pass
    try:
        return Server(app, 8260)
    except OSError:
        return Server(app, 0)
