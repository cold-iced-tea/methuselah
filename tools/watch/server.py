"""Stdlib HTTP server and compact delta protocol for the Ceres live view."""

from __future__ import annotations

import gzip
import json
import mimetypes
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from tools.watch.loader import load_station_class

STATIC_DIR = Path(__file__).resolve().parent / "static"
STATIC_FILES = {
    "index.html": "text/html; charset=utf-8",
    "style.css": "text/css; charset=utf-8",
    "app.js": "application/javascript; charset=utf-8",
}

DEFAULT_START = "2260-08-14T06:50:00Z"
DEFAULT_DOING_CODES = ("work", "sleep", "travel", "leisure", "train", "sick", "away")

# Named speed presets in simulation-minutes per real second.
SPEED_PRESETS: dict[str, float] = {
    "pause": 0.0,
    "paused": 0.0,
    "0": 0.0,
    "realtime": 1.0 / 60.0,
    "real": 1.0 / 60.0,
    "1x": 1.0 / 60.0,
    "hour": 60.0,
    "1h": 60.0,
    "1h/s": 60.0,
    "day": 1440.0,
    "1d": 1440.0,
    "1d/s": 1440.0,
}

MAX_ADVANCE_MINUTES = 525_600  # 1 year safety cap per jump
MAX_DELTA_HISTORY = 64


def parse_speed(raw: str | float | int) -> float:
    """Parse a speed preset name or numeric sim-minutes-per-real-second value."""
    if isinstance(raw, (int, float)):
        val = float(raw)
        if val < 0:
            raise ValueError("speed must be >= 0")
        return min(val, 10_080.0)
    text = str(raw).strip().lower()
    if text in SPEED_PRESETS:
        return SPEED_PRESETS[text]
    if text.endswith("x"):
        text = text[:-1]
    val = float(text)
    if val < 0:
        raise ValueError("speed must be >= 0")
    return min(val, 10_080.0)


@dataclass
class _RevisionDiff:
    rev: int
    people_changed: set[int] = field(default_factory=set)
    places_changed: set[int] = field(default_factory=set)
    employers_changed: set[str] = field(default_factory=set)
    ships_changed: set[str] = field(default_factory=set)
    goods_changed: set[str] = field(default_factory=set)
    totals_changed: bool = False
    cost_changed: bool = False


class DeltaTracker:
    """Tracks compact indexed snapshots and per-revision diffs for Station."""

    def __init__(self, station: Any, source: str) -> None:
        self.station = station
        self.source = source
        self.rev = 0
        self._base_rev = 0
        self._history: deque[_RevisionDiff] = deque(maxlen=MAX_DELTA_HISTORY)

        self.doing_codes: list[str] = list(DEFAULT_DOING_CODES)
        self.doing_idx: dict[str, int] = {d: i for i, d in enumerate(self.doing_codes)}
        self.place_ids: list[str] = []
        self.place_idx: dict[str, int] = {}
        self.employer_ids: list[str] = []
        self.employer_idx: dict[str, int] = {}
        self.person_ids: list[str] = []
        self.person_names: list[str] = []

        self._places: list[dict[str, Any]] = []
        self._employers: list[dict[str, Any]] = []
        self._employers_by_id: dict[str, dict[str, Any]] = {}
        self._ships: list[dict[str, Any]] = []
        self._ships_by_id: dict[str, dict[str, Any]] = {}
        self._goods: list[dict[str, Any]] = []
        self._goods_by_id: dict[str, dict[str, Any]] = {}
        self._totals: dict[str, Any] = {}
        self._cost: dict[str, Any] = {}
        self._time: str = ""
        self._seed: int = 0
        self._schema: int = 1
        self._people_state: list[tuple[int, int, str | None, int, int]] = []
        self._last_event_seq: int = 0
        self._events_cache: deque[dict[str, Any]] = deque(maxlen=400)

        self.ingest(force_reset=True)

    def _pull_events(self) -> None:
        new_events = self.station.events_since(self._last_event_seq, limit=200)
        if new_events:
            for ev in new_events:
                self._events_cache.append(ev)
                seq = ev.get("seq", 0)
                if seq > self._last_event_seq:
                    self._last_event_seq = seq

    def _encode_person_tuple(self, p: dict[str, Any]) -> tuple[int, int, str | None, int, int] | None:
        pid_place = p.get("place")
        p_idx = self.place_idx.get(pid_place, -1) if pid_place is not None else -1
        to_id = p.get("to")
        if to_id is not None and to_id not in self.place_idx:
            return None
        to_idx = self.place_idx[to_id] if to_id is not None else -1
        doing = p.get("doing", "sleep")
        if doing not in self.doing_idx:
            self.doing_codes.append(doing)
            self.doing_idx[doing] = len(self.doing_codes) - 1
            return None
        d_idx = self.doing_idx[doing]
        emp_id = p.get("employer")
        if emp_id is not None and emp_id not in self.employer_idx:
            return None
        e_idx = self.employer_idx[emp_id] if emp_id is not None else -1
        return (p_idx, to_idx, p.get("arrives"), d_idx, e_idx)

    def _reset_from_snapshot(self, snap: dict[str, Any]) -> None:
        self._schema = snap.get("schema", 1)
        self._time = snap.get("time", "")
        self._seed = snap.get("seed", 0)
        self._places = [dict(pl) for pl in snap.get("places", [])]
        self.place_ids = [pl["id"] for pl in self._places]
        self.place_idx = {pid: i for i, pid in enumerate(self.place_ids)}

        self._employers = [dict(e) for e in snap.get("employers", [])]
        self.employer_ids = [e["id"] for e in self._employers]
        self.employer_idx = {eid: i for i, eid in enumerate(self.employer_ids)}
        self._employers_by_id = {e["id"]: e for e in self._employers}

        self._ships = [dict(s) for s in snap.get("ships", [])]
        self._ships_by_id = {s["id"]: s for s in self._ships}

        self._goods = [dict(g) for g in snap.get("goods", [])]
        self._goods_by_id = {g["id"]: g for g in self._goods}

        self._totals = dict(snap.get("totals", {}))
        self._cost = dict(snap.get("cost", {}))

        people = snap.get("people", [])
        # Collect any unexpected doing codes before encoding.
        for p in people:
            doing = p.get("doing", "sleep")
            if doing not in self.doing_idx:
                self.doing_codes.append(doing)
                self.doing_idx[doing] = len(self.doing_codes) - 1

        self.person_ids = [p["id"] for p in people]
        self.person_names = [p.get("name", p["id"]) for p in people]
        encoded: list[tuple[int, int, str | None, int, int]] = []
        for p in people:
            p_idx = self.place_idx.get(p.get("place"), -1)
            to_id = p.get("to")
            to_idx = self.place_idx.get(to_id, -1) if to_id is not None else -1
            d_idx = self.doing_idx.get(p.get("doing", "sleep"), 0)
            emp_id = p.get("employer")
            e_idx = self.employer_idx.get(emp_id, -1) if emp_id is not None else -1
            encoded.append((p_idx, to_idx, p.get("arrives"), d_idx, e_idx))
        self._people_state = encoded

        self.rev += 1
        self._base_rev = self.rev
        self._history.clear()

    def ingest(self, force_reset: bool = False) -> None:
        """Read Station.snapshot() and compute a minimal revision diff."""
        snap = self.station.snapshot()
        self._pull_events()

        if force_reset or self.rev == 0:
            self._reset_from_snapshot(snap)
            return

        new_places = snap.get("places", [])
        new_employers = snap.get("employers", [])
        new_people = snap.get("people", [])
        if (
            [pl["id"] for pl in new_places] != self.place_ids
            or [e["id"] for e in new_employers] != self.employer_ids
            or [p["id"] for p in new_people] != self.person_ids
        ):
            self._reset_from_snapshot(snap)
            return

        # Encode people first; if an unknown doing/place/employer appeared, reset cleanly.
        new_encoded: list[tuple[int, int, str | None, int, int]] = []
        people_changed: set[int] = set()
        for idx, p in enumerate(new_people):
            tup = self._encode_person_tuple(p)
            if tup is None:
                self._reset_from_snapshot(snap)
                return
            new_encoded.append(tup)
            if tup != self._people_state[idx]:
                people_changed.add(idx)

        diff = _RevisionDiff(rev=self.rev + 1, people_changed=people_changed)

        for idx, pl in enumerate(new_places):
            old = self._places[idx]
            if pl.get("people") != old.get("people") or pl.get("open") != old.get("open"):
                self._places[idx] = dict(pl)
                diff.places_changed.add(idx)

        for idx, emp in enumerate(new_employers):
            old = self._employers[idx]
            if emp != old:
                copied = dict(emp)
                self._employers[idx] = copied
                self._employers_by_id[emp["id"]] = copied
                diff.employers_changed.add(emp["id"])

        new_ships = snap.get("ships", [])
        if len(new_ships) != len(self._ships) or [s["id"] for s in new_ships] != [s["id"] for s in self._ships]:
            self._ships = [dict(s) for s in new_ships]
            self._ships_by_id = {s["id"]: s for s in self._ships}
            diff.ships_changed.update(self._ships_by_id.keys())
        else:
            for idx, s in enumerate(new_ships):
                if s != self._ships[idx]:
                    copied = dict(s)
                    self._ships[idx] = copied
                    self._ships_by_id[s["id"]] = copied
                    diff.ships_changed.add(s["id"])

        new_goods = snap.get("goods", [])
        if len(new_goods) != len(self._goods) or [g["id"] for g in new_goods] != [g["id"] for g in self._goods]:
            self._goods = [dict(g) for g in new_goods]
            self._goods_by_id = {g["id"]: g for g in self._goods}
            diff.goods_changed.update(self._goods_by_id.keys())
        else:
            for idx, g in enumerate(new_goods):
                if g != self._goods[idx]:
                    copied = dict(g)
                    self._goods[idx] = copied
                    self._goods_by_id[g["id"]] = copied
                    diff.goods_changed.add(g["id"])

        new_totals = snap.get("totals", {})
        if new_totals != self._totals:
            self._totals = dict(new_totals)
            diff.totals_changed = True

        new_cost = snap.get("cost", {})
        if new_cost != self._cost:
            self._cost = dict(new_cost)
            diff.cost_changed = True

        self._people_state = new_encoded
        self._time = snap.get("time", self._time)
        self.rev = diff.rev
        self._history.append(diff)

    def build_snapshot_payload(self, speed: float) -> dict[str, Any]:
        return {
            "rev": self.rev,
            "schema": self._schema,
            "source": self.source,
            "speed": speed,
            "time": self._time,
            "seed": self._seed,
            "doing_codes": self.doing_codes,
            "place_ids": self.place_ids,
            "employer_ids": self.employer_ids,
            "places": self._places,
            "employers": self._employers,
            "ships": self._ships,
            "goods": self._goods,
            "totals": self._totals,
            "cost": self._cost,
            "person_ids": self.person_ids,
            "person_names": self.person_names,
            "people_state": [list(t) for t in self._people_state],
            "events": list(self._events_cache)[-40:],
            "last_event_seq": self._last_event_seq,
        }

    def build_delta_payload(self, since_rev: int, event_seq: int, speed: float) -> dict[str, Any]:
        new_events = [ev for ev in self._events_cache if ev.get("seq", 0) > event_seq]
        if since_rev == self.rev:
            out: dict[str, Any] = {
                "rev": self.rev,
                "unchanged": True,
                "speed": speed,
                "time": self._time,
            }
            if new_events:
                out["events"] = new_events
                out["last_event_seq"] = self._last_event_seq
            return out

        # Check if we can merge exact diffs from history.
        if (
            since_rev < self._base_rev
            or since_rev > self.rev
            or (self._history and since_rev < self._history[0].rev - 1)
            or (not self._history and since_rev != self._base_rev)
        ):
            payload = self.build_snapshot_payload(speed)
            payload["reset"] = True
            return payload

        people_changed: set[int] = set()
        places_changed: set[int] = set()
        employers_changed: set[str] = set()
        ships_changed: set[str] = set()
        goods_changed: set[str] = set()
        totals_changed = False
        cost_changed = False

        for diff in self._history:
            if diff.rev <= since_rev:
                continue
            people_changed.update(diff.people_changed)
            places_changed.update(diff.places_changed)
            employers_changed.update(diff.employers_changed)
            ships_changed.update(diff.ships_changed)
            goods_changed.update(diff.goods_changed)
            totals_changed = totals_changed or diff.totals_changed
            cost_changed = cost_changed or diff.cost_changed

        # If nearly everyone changed after a massive jump, send compact delta anyway
        # (still smaller than full snapshot because names/ids are omitted).
        payload: dict[str, Any] = {
            "rev": self.rev,
            "time": self._time,
            "speed": speed,
            "last_event_seq": self._last_event_seq,
        }
        if people_changed:
            payload["people_delta"] = [
                [idx, *self._people_state[idx]]
                for idx in sorted(people_changed)
            ]
        if places_changed:
            payload["places_delta"] = [
                [idx, self._places[idx].get("people", 0), bool(self._places[idx].get("open", True))]
                for idx in sorted(places_changed)
            ]
        if employers_changed:
            payload["employers_delta"] = [
                self._employers_by_id[eid] for eid in sorted(employers_changed) if eid in self._employers_by_id
            ]
        if ships_changed:
            payload["ships_delta"] = [
                self._ships_by_id[sid] for sid in sorted(ships_changed) if sid in self._ships_by_id
            ]
        if goods_changed:
            payload["goods_delta"] = [
                self._goods_by_id[gid] for gid in sorted(goods_changed) if gid in self._goods_by_id
            ]
        if totals_changed:
            payload["totals"] = self._totals
        if cost_changed:
            payload["cost"] = self._cost
        if new_events:
            payload["events"] = new_events
        return payload


class WatchController:
    """Thread-safe owner of Station, clock loop, and delta tracker."""

    def __init__(self, station: Any, source: str, speed: float = 60.0) -> None:
        self.station = station
        self.source = source
        self._lock = threading.Lock()
        self._tracker = DeltaTracker(station, source)
        self._speed = float(speed)
        self._minute_accum = 0.0
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._stats_lock = threading.Lock()
        self.bytes_sent_snapshot = 0
        self.bytes_sent_delta = 0
        self.delta_requests = 0

    @property
    def speed(self) -> float:
        with self._lock:
            return self._speed

    def set_speed(self, speed: float) -> float:
        with self._lock:
            self._speed = float(speed)
            self._minute_accum = 0.0
            return self._speed

    def advance_now(self, minutes: int) -> dict[str, Any]:
        if minutes < 0 or minutes > MAX_ADVANCE_MINUTES:
            raise ValueError(f"minutes must be between 0 and {MAX_ADVANCE_MINUTES}")
        with self._lock:
            if minutes > 0:
                self.station.advance(int(minutes))
                self._tracker.ingest()
            return {"ok": True, "rev": self._tracker.rev, "advanced": int(minutes), "time": self._tracker._time}

    def snapshot_payload(self) -> dict[str, Any]:
        with self._lock:
            return self._tracker.build_snapshot_payload(self._speed)

    def delta_payload(self, since_rev: int, event_seq: int) -> dict[str, Any]:
        with self._lock:
            return self._tracker.build_delta_payload(since_rev, event_seq, self._speed)

    def person_payload(self, person_id: str) -> dict[str, Any] | None:
        with self._lock:
            return self.station.person(person_id)

    def record_bytes(self, kind: str, nbytes: int) -> None:
        with self._stats_lock:
            if kind == "snapshot":
                self.bytes_sent_snapshot += nbytes
            else:
                self.bytes_sent_delta += nbytes
                self.delta_requests += 1

    def start_clock(self) -> None:
        if self._thread is not None:
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._clock_loop, name="ceres-watch-clock", daemon=True)
        self._thread.start()

    def stop_clock(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def _clock_loop(self) -> None:
        last = time.monotonic()
        while not self._stop_event.wait(0.25):
            now = time.monotonic()
            dt = min(1.0, max(0.0, now - last))
            last = now
            with self._lock:
                if self._speed <= 0.0:
                    continue
                self._minute_accum += dt * self._speed
                whole = int(self._minute_accum)
                if whole >= 1:
                    self._minute_accum -= whole
                    self.station.advance(whole)
                    self._tracker.ingest()


class WatchHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, server_address: tuple[str, int], controller: WatchController) -> None:
        self.controller = controller
        super().__init__(server_address, _WatchRequestHandler)


class _WatchRequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        # Stay quiet on stdout/stderr so CLI output stays clean.
        return

    def _accepts_gzip(self) -> bool:
        enc = self.headers.get("Accept-Encoding", "")
        return "gzip" in enc.lower()

    def _send_bytes(self, status: int, content_type: str, body: bytes,
                    cache_control: str = "no-store", record_kind: str | None = None) -> None:
        use_gzip = self._accepts_gzip() and len(body) > 256
        out = gzip.compress(body, compresslevel=4) if use_gzip else body
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", cache_control)
        if use_gzip:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(out)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(out)
        if record_kind:
            self.server.controller.record_bytes(record_kind, len(out))  # type: ignore[attr-defined]

    def _send_json(self, status: int, payload: Any, record_kind: str | None = None) -> None:
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        self._send_bytes(status, "application/json; charset=utf-8", body, record_kind=record_kind)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        ctrl: WatchController = self.server.controller  # type: ignore[attr-defined]

        if path == "/":
            html = (STATIC_DIR / "index.html").read_bytes()
            self._send_bytes(HTTPStatus.OK, STATIC_FILES["index.html"], html)
            return

        if path == "/favicon.ico":
            self.send_response(HTTPStatus.NO_CONTENT)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        if path.startswith("/static/"):
            name = path[len("/static/"):]
            if name in STATIC_FILES:
                data = (STATIC_DIR / name).read_bytes()
                ctype = STATIC_FILES[name] or mimetypes.guess_type(name)[0] or "application/octet-stream"
                self._send_bytes(HTTPStatus.OK, ctype, data, cache_control="no-cache")
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})
            return

        if path == "/api/snapshot":
            self._send_json(HTTPStatus.OK, ctrl.snapshot_payload(), record_kind="snapshot")
            return

        if path == "/api/delta":
            qs = parse_qs(parsed.query)
            try:
                since_rev = int(qs.get("since", ["0"])[0])
                event_seq = int(qs.get("event_seq", ["0"])[0])
            except ValueError:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid since or event_seq"})
                return
            self._send_json(HTTPStatus.OK, ctrl.delta_payload(since_rev, event_seq), record_kind="delta")
            return

        if path == "/api/person":
            qs = parse_qs(parsed.query)
            person_id = qs.get("id", [""])[0]
            if not person_id:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "missing id"})
                return
            data = ctrl.person_payload(person_id)
            if data is None:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "person not found"})
                return
            self._send_json(HTTPStatus.OK, data)
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        ctrl: WatchController = self.server.controller  # type: ignore[attr-defined]

        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid content length"})
            return
        if length < 0 or length > 65_536:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "body too large"})
            return
        raw_body = self.rfile.read(length) if length > 0 else b"{}"
        try:
            body = json.loads(raw_body.decode("utf-8")) if raw_body else {}
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid json"})
            return
        if not isinstance(body, dict):
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "expected json object"})
            return

        if path == "/api/speed":
            if "speed" not in body:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "missing speed"})
                return
            try:
                speed = parse_speed(body["speed"])
            except (TypeError, ValueError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            actual = ctrl.set_speed(speed)
            self._send_json(HTTPStatus.OK, {"ok": True, "speed": actual})
            return

        if path == "/api/advance":
            if "minutes" not in body:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "missing minutes"})
                return
            try:
                minutes = int(body["minutes"])
            except (TypeError, ValueError):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid minutes"})
                return
            try:
                result = ctrl.advance_now(minutes)
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            self._send_json(HTTPStatus.OK, result)
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})


def create_server(
    seed: int = 1,
    residents: int = 500,
    speed: float = 60.0,
    force_fake: bool = False,
    port: int = 0,
    start: str = DEFAULT_START,
    station: Any | None = None,
    source: str | None = None,
) -> tuple[WatchHTTPServer, WatchController]:
    """Build a WatchHTTPServer bound to 127.0.0.1."""
    if station is None:
        station_cls, detected_source = load_station_class(force_fake=force_fake)
        station = station_cls.new(seed=seed, residents=residents, start=start)
        source = detected_source
    controller = WatchController(station=station, source=source or "unknown", speed=speed)
    server = WatchHTTPServer(("127.0.0.1", port), controller)
    return server, controller
