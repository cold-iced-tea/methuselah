"""Unit tests for the Ceres watch HTTP server, loader, and delta protocol."""

from __future__ import annotations

import gzip
import json
import sys
import threading
import types
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from tools.watch.fake_station import DEFAULT_START, Station
from tools.watch.loader import load_station_class
from tools.watch.server import STATIC_DIR, create_server, parse_speed


def _get(url: str, accept_gzip: bool = False) -> tuple[int, dict[str, str], bytes]:
    headers = {"Accept-Encoding": "gzip"} if accept_gzip else {}
    req = Request(url, headers=headers)
    try:
        with urlopen(req, timeout=5) as resp:
            return resp.status, dict(resp.headers.items()), resp.read()
    except HTTPError as exc:
        return exc.code, dict(exc.headers.items()), exc.read()


def _post_json(url: str, payload: dict) -> tuple[int, dict]:
    body = json.dumps(payload).encode("utf-8")
    req = Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


class TestWatchLoaderAndSpeed(unittest.TestCase):
    def test_loader_uses_fake_when_forced_or_absent(self) -> None:
        cls, source = load_station_class(force_fake=True)
        self.assertIs(cls, Station)
        self.assertEqual(source, "fake")

    def test_loader_uses_real_society_api_when_present(self) -> None:
        class DummyStation:
            pass

        fake_soc = types.ModuleType("methuselah.society")
        fake_api = types.ModuleType("methuselah.society.api")
        fake_api.Station = DummyStation  # type: ignore[attr-defined]
        with patch.dict(sys.modules, {"methuselah.society": fake_soc, "methuselah.society.api": fake_api}):
            cls, source = load_station_class(force_fake=False)
        self.assertIs(cls, DummyStation)
        self.assertEqual(source, "society")

    def test_parse_speed_variants(self) -> None:
        self.assertEqual(parse_speed("pause"), 0.0)
        self.assertAlmostEqual(parse_speed("realtime"), 1.0 / 60.0)
        self.assertEqual(parse_speed("hour"), 60.0)
        self.assertEqual(parse_speed("day"), 1440.0)
        self.assertEqual(parse_speed("120"), 120.0)
        with self.assertRaises(ValueError):
            parse_speed(-5)


class TestWatchServer(unittest.TestCase):
    def setUp(self) -> None:
        self.server, self.controller = create_server(
            seed=12, residents=500, speed=0.0, force_fake=True, port=0
        )
        self.port = self.server.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.controller.stop_clock()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2.0)

    def test_static_assets_and_no_traversal(self) -> None:
        status, headers, body = _get(f"{self.base}/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", headers.get("Content-Type", ""))
        self.assertIn(b"CERES", body)

        status, _, css = _get(f"{self.base}/static/style.css")
        self.assertEqual(status, 200)
        self.assertIn(b"--sand", css)

        status, _, js = _get(f"{self.base}/static/app.js")
        self.assertEqual(status, 200)
        self.assertIn(b"__watchStats", js)

        status, _, _ = _get(f"{self.base}/favicon.ico")
        self.assertEqual(status, 204)

        status, _, _ = _get(f"{self.base}/static/../server.py")
        self.assertEqual(status, 404)

    def test_no_external_urls_in_static_assets(self) -> None:
        for name in ("index.html", "style.css", "app.js"):
            text = (STATIC_DIR / name).read_text(encoding="utf-8")
            self.assertNotIn("http://", text, name)
            self.assertNotIn("https://", text, name)
            self.assertNotIn("//cdn", text, name)

    def test_snapshot_and_delta_efficiency(self) -> None:
        status, hdrs, raw_snap = _get(f"{self.base}/api/snapshot", accept_gzip=True)
        self.assertEqual(status, 200)
        self.assertEqual(hdrs.get("Content-Encoding"), "gzip")
        snap = json.loads(gzip.decompress(raw_snap).decode("utf-8"))
        self.assertEqual(snap["source"], "fake")
        self.assertEqual(len(snap["person_ids"]), 500)
        rev0 = snap["rev"]
        ev0 = snap["last_event_seq"]

        # Unchanged poll is tiny.
        status, _, raw_idle = _get(f"{self.base}/api/delta?since={rev0}&event_seq={ev0}")
        self.assertEqual(status, 200)
        idle = json.loads(raw_idle.decode("utf-8"))
        self.assertTrue(idle["unchanged"])
        self.assertLess(len(raw_idle), 160)

        # Advance 5 minutes: only a fraction of people move, delta << snapshot.
        status, adv = _post_json(f"{self.base}/api/advance", {"minutes": 5})
        self.assertEqual(status, 200)
        self.assertGreater(adv["rev"], rev0)

        status, _, raw_delta = _get(f"{self.base}/api/delta?since={rev0}&event_seq={ev0}", accept_gzip=True)
        self.assertEqual(status, 200)
        delta_bytes = raw_delta
        if _.get("Content-Encoding") == "gzip":
            delta_bytes = gzip.decompress(raw_delta)
        delta = json.loads(delta_bytes.decode("utf-8"))
        self.assertFalse(delta.get("reset", False))
        self.assertNotIn("person_names", delta)
        self.assertLess(len(raw_delta), len(raw_snap))

        # Invalid/stale rev triggers a clean reset snapshot.
        status, _, raw_reset = _get(f"{self.base}/api/delta?since=999999&event_seq=0")
        self.assertEqual(status, 200)
        reset_data = json.loads(raw_reset.decode("utf-8"))
        self.assertTrue(reset_data.get("reset"))
        self.assertEqual(len(reset_data["person_ids"]), 500)

    def test_person_and_controls_endpoints(self) -> None:
        _, _, raw_snap = _get(f"{self.base}/api/snapshot")
        snap = json.loads(raw_snap.decode("utf-8"))
        pid = snap["person_ids"][0]

        status, _, raw_person = _get(f"{self.base}/api/person?id={pid}")
        self.assertEqual(status, 200)
        detail = json.loads(raw_person.decode("utf-8"))
        self.assertEqual(detail["id"], pid)
        self.assertIn("recent_choices", detail)

        status, _, _ = _get(f"{self.base}/api/person?id=does-not-exist")
        self.assertEqual(status, 404)
        status, _, _ = _get(f"{self.base}/api/person")
        self.assertEqual(status, 400)

        status, spd = _post_json(f"{self.base}/api/speed", {"speed": "day"})
        self.assertEqual(status, 200)
        self.assertEqual(spd["speed"], 1440.0)

        status, _ = _post_json(f"{self.base}/api/speed", {"speed": -1})
        self.assertEqual(status, 400)

        status, _ = _post_json(f"{self.base}/api/advance", {"minutes": -10})
        self.assertEqual(status, 400)

    def test_watching_over_http_matches_unwatched_station(self) -> None:
        ref = Station.new(seed=12, residents=500, start=DEFAULT_START)
        ref.advance(1440)
        _post_json(f"{self.base}/api/advance", {"minutes": 1440})
        # Hit every read endpoint multiple times.
        for _ in range(3):
            _get(f"{self.base}/api/snapshot")
            _get(f"{self.base}/api/delta?since=1&event_seq=0")
            _get(f"{self.base}/api/person?id=adaeze-rao")

        s_ref = ref.snapshot()
        s_watch = self.controller.station.snapshot()
        s_ref["cost"].pop("cpu_seconds", None)
        s_watch["cost"].pop("cpu_seconds", None)
        self.assertEqual(s_ref, s_watch)


if __name__ == "__main__":
    unittest.main()
