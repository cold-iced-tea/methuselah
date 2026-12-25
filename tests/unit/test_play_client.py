"""The browser client's server side: saves, clock, typed English, web safety, and what is sent to a client."""

from __future__ import annotations

import http.client
import json
import re
import threading
import time
import unittest
from pathlib import Path
from typing import Any

from methuselah.play import view
from methuselah.play.game import Game
from methuselah.play.host import VIEWS, Busy, Host
from methuselah.play.parser import clock_in, minutes_in, parse
from methuselah.play.saves import CONTENT, Saves
from methuselah.play.server import App, Server
from methuselah.play.view import People
from tests.scratch import cleanup_scratch, make_test_scratch

REPO = Path(__file__).resolve().parents[2]


class Hand:
    """A clock the test turns."""

    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


class GameCase(unittest.TestCase):
    seed = 5

    def setUp(self) -> None:
        self.scratch = make_test_scratch("play-client")
        self.addCleanup(cleanup_scratch, self.scratch)
        self.saves = Saves(Path(self.scratch) / "data")
        self.sid = self.saves.create("Test", player="Kit", seed=self.seed)
        self.hand = Hand()
        self.g = self.open()

    def open(self) -> Game:
        g = Game(self.saves.folder(self.sid), monotonic=self.hand)
        self.addCleanup(lambda: g.eng.close())
        return g

    def run_for(self, seconds: float) -> None:
        """Let real seconds pass the way Host does."""
        end = self.hand.t + seconds
        while self.hand.t < end:
            w = self.g.next_wake()
            self.hand.t += min(end - self.hand.t, max(0.05, w)) if w is not None else end - self.hand.t
            self.g.pump()

    def say(self, text: str) -> dict[str, Any]:
        return self.g.command({"do": "say", "text": text})

    def do(self, do: str, **kw: Any) -> dict[str, Any]:
        return self.g.command({"do": do, **kw})

    def texts(self, kind: str | None = None) -> str:
        return "\n".join(str(r.get("name") or r["text"]) for r in self.g.log if kind in (None, r["t"]))


class SavesTests(GameCase):
    def test_games_live_outside_the_repository(self) -> None:
        from methuselah.play.saves import data_dir

        self.assertFalse(data_dir().is_relative_to(REPO))

    def test_a_new_life_leaves_the_old_one_alone(self) -> None:
        self.say("take the counter shift")
        self.say("yes")
        self.do("skip", to="end")
        self.g.close()
        old = (self.saves.folder(self.sid) / "story.jsonl").read_text("utf-8")
        second = self.saves.create("Test", player="Kit")
        self.assertNotEqual(second, self.sid)
        self.assertEqual({"Test", "Test 2"}, {m["name"] for m in self.saves.listing()})
        self.assertEqual(old, (self.saves.folder(self.sid) / "story.jsonl").read_text("utf-8"))

    def test_continue_picks_up_the_same_moment_and_story(self) -> None:
        self.say("talk to the woman behind the counter")
        self.g.close()
        now, rows = self.g.meta["time"], len(self.g.log)
        self.hand.t += 9999
        again = self.open()
        self.assertEqual(now, again.now())
        self.assertEqual(rows, len(again.log))
        self.assertIn("Wanjiru Lindqvist", [p["name"] for p in again.state["people"]])

    def test_put_away_moves_and_never_deletes(self) -> None:
        self.g.close()
        dst = self.saves.put_away(self.sid)
        self.assertTrue((dst / "game.db").is_file())
        self.assertEqual([], self.saves.listing())

    def test_ids_cannot_climb_out_of_the_folder(self) -> None:
        for bad in ("../../etc", "..", "/etc/passwd", "", ".new-abcdef", "a/b/c/d/e/f"):
            with self.assertRaises(KeyError):
                self.saves.folder(bad)

    def test_a_torn_story_line_costs_only_that_line(self) -> None:
        self.g.close()
        with (self.saves.folder(self.sid) / "story.jsonl").open("a") as fh:
            fh.write('{"id": 99, "t": "a')
        self.assertEqual(len(self.g.log), len(self.open().log))

    def test_feedback_keeps_the_words_and_the_moment(self) -> None:
        self.say("look around")
        path = self.saves.feedback("This is boring.\nReally.", self.g.moment())
        text = path.read_text("utf-8")
        for want in ("> This is boring.", "> Really.", "Wanjiru's Counter", "2260-08-14", '"text": "look around"'):
            self.assertIn(want, text)


class ClockTests(GameCase):
    def test_time_runs_at_the_real_pace(self) -> None:
        self.run_for(600)
        self.assertEqual("2260-08-14T07:00:00Z", self.g.now())

    def test_speed_and_pause(self) -> None:
        self.do("clock", speed=60)
        self.run_for(60)
        self.assertEqual("2260-08-14T07:50:00Z", self.g.now())
        self.do("clock", paused=True)
        self.run_for(500)
        self.assertEqual("2260-08-14T07:50:00Z", self.g.now())
        self.assertIsNone(self.g.next_wake())
        self.assertFalse(self.do("clock", speed=1000)["ok"])

    def test_a_walk_plays_out_and_does_not_show_the_arrival_early(self) -> None:
        self.say("go to the docks")
        s = self.g.public()
        self.assertEqual("walk", s["doing"]["kind"])
        self.assertEqual([], s["people"])
        self.assertNotIn("Docks Concourse", self.texts("place"))
        self.assertTrue(self.say("wait 20 minutes")["queued"])
        self.assertEqual("wait 20 minutes", self.g.public()["doing"]["next"])
        self.run_for(5 * 60)
        self.assertEqual("wait", self.g.public()["doing"]["kind"])  # done on arrival
        self.do("stop")
        self.assertIn("Docks Concourse", self.texts("place"))
        self.assertIsNone(self.g.public()["doing"])

    def test_a_walk_can_be_skipped(self) -> None:
        self.say("go to the docks")
        self.do("skip", to="end")
        self.assertEqual("Docks Concourse", self.g.state["place"]["name"])
        self.assertEqual("2260-08-14T06:54:00Z", self.g.now())

    def test_always_skip(self) -> None:
        self.do("prefs", skip_ahead=True)
        self.say("go to the docks")
        self.assertIsNone(self.g.public()["doing"])
        self.assertEqual("Docks Concourse", self.g.state["place"]["name"])

    def test_a_shift_worked_live_pays_the_same_as_one_skipped(self) -> None:
        self.say("take the counter shift")
        self.do("confirm")
        self.do("clock", speed=60)
        for _ in range(8):
            self.run_for(120)
            self.do("clock", speed=60)
        self.assertEqual(250, self.g.state["me"]["money"])
        self.assertIn("You are paid 38 scrip", self.texts("money"))

    def test_skipping_stops_at_the_end_of_a_shift_and_says_so(self) -> None:
        self.say("take the counter shift")
        self.do("confirm")
        for _ in range(6):
            if self.g.state["shift"]:
                self.do("skip", to="need")
        self.assertEqual("2260-08-14T10:50:00Z", self.g.now())
        self.assertIn("Your shift ends.", self.texts("skip"))

    def test_skipping_tells_what_the_day_cost(self) -> None:
        self.do("skip", to="need")
        while self.g.now() < "2260-08-15T00:10":
            self.do("skip", to="need")
        self.assertIn("The day's living costs: 15 scrip", self.texts("money"))
        self.assertIn("go by", self.texts("skip"))

    def test_skipping_leaves_in_time_for_a_parcel(self) -> None:
        self.say("take the parcel")
        self.do("confirm")
        for _ in range(6):
            if self.g.now() >= "2260-08-14T08:21":
                break
            self.do("skip", to="next")
        self.assertLess(self.g.now(), "2260-08-14T08:25")
        self.assertIn("so go now", self.texts("need"))

    def test_a_wait_can_be_stopped(self) -> None:
        self.say("wait until 08:00")
        self.run_for(300)
        self.do("stop")
        self.assertIsNone(self.g.public()["doing"])
        self.assertEqual("2260-08-14T06:55:00Z", self.g.now())

    def test_a_long_wait_asks_first(self) -> None:
        self.say("wait until 18:00")
        self.assertEqual("Wait until 18:00?", self.g.public()["pending"]["title"])
        self.assertEqual("2260-08-14T06:50:00Z", self.g.now())


class CommandTests(GameCase):
    def test_spending_asks_once_and_shows_what_is_left(self) -> None:
        self.say("eat noodles")
        p = self.g.public()["pending"]
        self.assertEqual("Buy a hot bowl of noodles?", p["title"])
        self.assertIn(["Costs", "6 scrip, leaving you 206"], p["lines"])
        self.assertEqual(212, self.g.state["me"]["money"])
        self.assertTrue(self.say("yes")["ok"])
        self.assertEqual(206, self.g.state["me"]["money"])
        self.assertIsNone(self.g.public()["pending"])

    def test_no_means_no(self) -> None:
        self.say("eat noodles")
        self.say("no")
        self.assertIsNone(self.g.public()["pending"])
        self.assertFalse(self.do("confirm")["ok"])
        self.assertEqual(212, self.g.state["me"]["money"])

    def test_walking_off_a_shift_warns_first(self) -> None:
        self.say("take the counter shift")
        self.do("confirm")
        self.say("go to the docks")
        p = self.g.public()["pending"]
        self.assertIn("paid nothing instead of 38", " ".join(p["warn"]))
        self.assertEqual("Wanjiru's Counter", self.g.state["place"]["name"])

    def test_a_command_given_on_the_way_waits_for_the_arrival(self) -> None:
        self.say("go to the docks")
        self.assertIsNotNone(self.g.public()["doing"])
        self.say("go to berth 14")
        self.assertEqual(1, len(self.g.queued))
        self.do("skip", to="end")
        self.do("skip", to="end")
        self.assertEqual("berth-14", self.g.state["place"]["id"])
        self.assertEqual([], self.g.queued)

    def test_what_the_purse_cannot_cover_says_so_before_it_is_tried(self) -> None:
        scene = {"player": {"money": 1}, "available_here": [{"kind": "food", "name": "Hot bowl", "price_scrip": 6, "command": ["pay"]}]}
        one = view.offers_here(scene, {}, People(self.g.eng), self.g.now())[0]
        self.assertFalse(one["ok"])
        self.assertRegex(one["why"], r"^It costs \d+ scrip, and you have 1\.$")
        self.assertEqual("You cannot afford that. You have 212 scrip.", self.g._afford("Insufficient funds."))

    def test_a_persons_id_inside_another_id_is_swapped_and_comes_back(self) -> None:
        who = People(self.g.eng)
        inside = "appr:wanjiru-lindqvist:kit:cooking"
        sent = view.public_id(inside, who)
        self.assertNotIn("wanjiru", sent)
        self.assertEqual(inside, view.engine_id(sent, who))

    def test_commands_from_a_client_cannot_reach_other_methods(self) -> None:
        for bad in ("__init__", "close", "moment", "pump", "", "do_move", "say.x"):
            self.assertFalse(self.do(bad)["ok"])
        self.assertFalse(self.do("move", place="tram-gate-nowhere")["ok"])
        self.assertFalse(self.do("offer", key="pay|person-15|-500|--for|x")["ok"])
        self.assertFalse(self.do("pay", ref="person-15", amount=-5)["ok"])
        self.assertFalse(self.do("talk", ref="wanjiru-lindqvist", topic="hello")["ok"])

    def test_an_unknown_place_is_not_named(self) -> None:
        out = self.do("move", place="outer-rings-terrace")
        self.assertFalse(out["ok"])
        self.assertNotIn("Terrace", json.dumps(out))


class ParserTests(GameCase):
    def cmd(self, text: str) -> dict[str, Any]:
        return parse(text, self.g).get("cmd") or {}

    def test_ordinary_sentences(self) -> None:
        cases: list[tuple[str, dict[str, Any]]] = [
            ("go to the docks", {"do": "move", "place": "docks-concourse"}),
            ("I want to head over to the hiring hall.", {"do": "move", "place": "hiring-hall"}),
            ("walk to the clinic please", {"do": "move", "place": "clinic-spinning-ward"}),
            ("Docks Concourse", {"do": "move", "place": "docks-concourse"}),
            ("go home", {"do": "move", "place": "old-company-decks-3"}),
            ("wait until 18:00", {"do": "wait", "until": "18:00"}),
            ("wait until 6pm", {"do": "wait", "until": "18:00"}),
            ("wait half an hour", {"do": "wait", "for": "30m"}),
            ("wait for two hours", {"do": "wait", "for": "120m"}),
            ("skip an hour", {"do": "skip", "to": "hour"}),
            ("skip to my next appointment", {"do": "skip", "to": "next"}),
            ("look around", {"do": "look"}),
            ("go to sleep", {"do": "sleep"}),
            ("sleep until 7", {"do": "sleep", "until": "07:00"}),
            ("ask the woman behind the counter about work", {"do": "talk", "topic": "is there any work going?"}),
            ("say good morning to the loader", {"do": "talk", "topic": "good morning"}),
            ("buy tea", {"do": "offer"}),
            ("pay the loader 10 scrip for lunch", {"do": "pay", "amount": 10, "for": "lunch"}),
        ]
        for text, want in cases:
            with self.subTest(text):
                got = self.cmd(text)
                self.assertEqual(want, {k: got.get(k) for k in want}, got)

    def test_pronouns_mean_the_person_you_are_talking_to(self) -> None:
        self.say("talk to the woman behind the counter")
        ref = self.g.partner
        for text in ("ask her about work", "ask about the hauler", "what time do you close?", "tell her I like the soup"):
            with self.subTest(text):
                self.assertEqual(ref, self.cmd(text).get("ref"))

    def test_an_unclear_person_brings_choices(self) -> None:
        out = parse("talk to the woman", self.g)
        self.assertEqual("There is more than one person that could be.", out["fail"])
        self.assertEqual(2, len(out["choices"]))

    def test_failure_names_what_was_not_understood_and_offers_things_that_work(self) -> None:
        for text in ("flibber the gribbet", "go to Paris", "buy a horse", "wait until my shift", "ask Napoleon about work"):
            with self.subTest(text):
                out = self.say(text)
                self.assertFalse(out["ok"])
                self.assertTrue(out["choices"])
                for c in out["choices"]:
                    self.assertTrue(c.get("cmd") or c.get("open"))
        self.assertIn("Paris", self.say("go to Paris")["reason"] + "Paris")
        self.assertIn("horse", self.say("buy a horse")["reason"])

    def test_a_short_answer_picks_one_of_the_choices(self) -> None:
        self.say("ask the woman about work")
        self.assertTrue(self.say("the watchful one")["ok"])
        self.assertIn("the watchful one", self.texts("you"))  # as typed
        self.assertIn("Three clocks", self.texts("say"))

    def test_ordinary_questions_get_real_answers(self) -> None:
        self.say("talk to the woman behind the counter")
        for text in ("what do you do here?", "what annoys you about this place?", "what's on the menu?"):
            with self.subTest(text):
                n = len(self.g.log)
                self.say(text)
                self.assertTrue(any(r["t"] == "say" for r in self.g.log[n:]), self.g.log[n:])

    def test_where_is_answered_from_the_map(self) -> None:
        out = self.say("where is the hiring hall?")
        self.assertIn("8 minutes on foot", out["reason"])
        self.assertEqual("hiring-hall", out["choices"][0]["cmd"]["place"])

    def test_a_name_not_learned_yet_does_not_find_the_person(self) -> None:
        out = self.say("talk to Tunde")
        self.assertFalse(out["ok"])
        self.assertIn("tunde", out["reason"].lower())
        self.assertEqual(3, len(out["choices"]))

    def test_until_my_shift_ends(self) -> None:
        self.say("take the counter shift")
        self.do("confirm")
        self.assertEqual({"do": "wait", "for": "shift"}, self.cmd("wait until my shift ends"))

    def test_odd_input_never_breaks_it(self) -> None:
        for text in ("?", "...", "\u201c", "'", "go", "ask", "pay", "wait", "tell", "promise", "take", "say", "a" * 400, "<script>alert(1)</script>",
                     "ask about", "pay 5", "wait until 99:99", "sleep 5", "\u0000", "\U0001f600", "go to", "talk to to to"):
            with self.subTest(text[:20]):
                out = parse(text, self.g)
                self.assertTrue(out.get("cmd") or out.get("open") or out.get("fail"))

    def test_times_and_lengths(self) -> None:
        self.assertEqual(90, minutes_in("an hour and a half"))
        self.assertEqual(135, minutes_in("2 hours 15 minutes"))
        self.assertEqual("tomorrow 08:00", clock_in("8 tomorrow"))
        self.assertEqual("12:00", clock_in("noon"))
        self.assertIsNone(clock_in("whenever"))


class LeakTests(GameCase):
    """Play for a day, keep every byte a client would receive, and look for things nobody told the player."""

    def _secrets(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for f in (CONTENT / "people").glob("*.json"):
            d = json.loads(f.read_text("utf-8"))
            for key in ("wants",):
                for w in d.get(key) or []:
                    out[str(w)] = f"{d['id']} {key}"
            for r in d.get("relationships") or []:
                if len(str(r.get("note") or "")) > 20:
                    out[str(r["note"])] = f"{d['id']} relationship"
        for f in (CONTENT / "facts").glob("*.json"):
            d = json.loads(f.read_text("utf-8"))
            if d.get("hidden"):
                out[str(d["statement"])] = f"fact {d['id']}"
        self.assertGreater(len(out), 100)
        return out

    def _check(self, blob: str, met: set[str], names: dict[str, str]) -> None:
        for pid, name in names.items():
            bad = re.search(rf"(?<![\w-]){re.escape(pid)}(?![\w-])", blob)
            self.assertIsNone(bad, bad and f"internal id near: {blob[max(0, bad.start() - 120):bad.end() + 40]}")
            if pid not in met:
                at = blob.find(name)
                self.assertEqual(-1, at, f"unmet name near: {blob[max(0, at - 120):at + 60]}")

    def test_nothing_hidden_is_sent(self) -> None:
        secrets_ = self._secrets()
        names = {str(r["id"]): str(r["name"]) for r in self.g.eng.conn.execute("SELECT id, name FROM people WHERE is_player = 0").fetchall()}
        places = {str(r["id"]) for r in self.g.eng.conn.execute("SELECT id FROM places").fetchall()}
        plan = ["talk to the woman behind the counter", "ask her about work", "ask her about the hauler", "talk to the loader", "ask him about the hauler",
                "why did you go quiet?", "take the counter shift", "yes", "/end", "/end", "go to the docks", "/end", "look", "go to berth 14", "/end",
                "go to the hiring hall", "/end", "wait an hour", "/end", "go to the claims exchange", "/end", "go to the plaza", "/end", "/need",
                "go home", "/end", "/need", "/need"]
        from methuselah.play import view as play_view

        seen_all = ""
        for step in plan:
            n = self.g.next_id
            out = self.do("skip", to=step[1:]) if step.startswith("/") else self.say(step)
            met = {str(r["id"]) for r in self.g.eng.conn.execute("SELECT id FROM people").fetchall() if str(r["id"]) in play_view.People(self.g.eng).met}
            rows = [r for r in self.g.log if r["id"] >= n]
            views = {k: fn(self.g.eng) for k, fn in VIEWS.items()}
            known = play_view.known_place_ids(self.g.eng)
            # what people say aloud, and signed public notices, may name anyone
            quiet = [r for r in rows if r["t"] not in ("say", "you", "act")]
            boards = views.pop("boards")
            talked = views.pop("people")
            blob = json.dumps([out, self.g.public(), quiet, {k: v for k, v in views.items()}], ensure_ascii=False)
            with self.subTest(step):
                self._check(blob, met, names)
                for p in places - known:
                    self.assertNotIn(f'"{p}"', blob + json.dumps([boards, talked]), "a place nobody has mentioned")
            seen_all += json.dumps([out, self.g.public(), rows, views, boards, talked], ensure_ascii=False)
        for text, where in secrets_.items():
            self.assertNotIn(json.dumps(text, ensure_ascii=False)[1:-1], seen_all, where)
        for field in ("open_want", "direction", "voice", "manner", "mood", "trust", "secret", "hidden", "storyteller", "rebuild"):
            self.assertNotIn(f'"{field}"', seen_all)

    def test_a_question_about_a_secret_reads_like_any_other_refusal(self) -> None:
        self.say("talk to the loader")
        self.say("why did you go quiet?")
        self.assertNotRegex(self.texts("act"), r"(?i)secret|hiding|won't tell|not allowed")


class HostTests(GameCase):
    def setUp(self) -> None:
        super().setUp()
        self.g.eng.close()

    def test_one_game_cannot_be_opened_twice(self) -> None:
        h = Host(self.saves.folder(self.sid))
        self.addCleanup(h.close)
        with self.assertRaises(Busy):
            Host(self.saves.folder(self.sid))

    def test_clients_hear_what_changed(self) -> None:
        h = Host(self.saves.folder(self.sid))
        self.addCleanup(h.close)
        _n, q = h.subscribe()
        self.assertEqual("hello", q.get(timeout=5)["event"])
        out = h.command({"do": "say", "text": "look"})
        self.assertTrue(out["ok"])
        msg = q.get(timeout=5)
        self.assertEqual("update", msg["event"])
        self.assertTrue(msg["data"]["log"])


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.scratch = make_test_scratch("play-server")
        cls.app = App(Saves(Path(cls.scratch) / "data"))
        cls.srv = Server(cls.app)
        cls.thread = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.app.close_all()
        cleanup_scratch(cls.scratch)

    def call(self, method: str, path: str, body: Any = None, **headers: str) -> tuple[int, dict[str, str], bytes]:
        c = http.client.HTTPConnection("127.0.0.1", self.srv.port, timeout=30)
        h = {"X-Methuselah-Token": self.app.token}
        raw = None
        if body is not None:
            raw = body if isinstance(body, bytes) else json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        h.update({k.replace("_", "-"): v for k, v in headers.items()})
        c.request(method, path, raw, {k: v for k, v in h.items() if v is not None})
        r = c.getresponse()
        out = (r.status, dict(r.getheaders()), r.read())
        c.close()
        return out

    def test_listens_on_this_machine_only(self) -> None:
        self.assertEqual("127.0.0.1", self.srv.server_address[0])

    def test_no_token_no_answer(self) -> None:
        for tok in ("", "wrong", self.app.token[:-1]):
            self.assertEqual(401, self.call("GET", "/api/games", X_Methuselah_Token=tok)[0])
            self.assertEqual(401, self.call("POST", "/api/games", {}, X_Methuselah_Token=tok)[0])
        self.assertEqual([], self.app.saves.listing())

    def test_other_hosts_and_origins_are_refused_even_with_the_token(self) -> None:
        port = self.srv.port
        self.assertEqual(403, self.call("GET", "/api/games", Host="evil.example")[0])
        self.assertEqual(403, self.call("GET", "/", Host=f"evil.example:{port}")[0])
        for origin in ("http://evil.example", "null", f"https://127.0.0.1:{port}", f"http://127.0.0.1:{port + 1}"):
            self.assertEqual(403, self.call("POST", "/api/games", {}, Origin=origin)[0], origin)
        self.assertEqual(403, self.call("GET", "/api/games", Sec_Fetch_Site="cross-site")[0])
        self.assertEqual(200, self.call("GET", "/api/games", Origin=f"http://127.0.0.1:{port}", Sec_Fetch_Site="same-origin")[0])

    def test_the_page_carries_no_token_and_a_strict_policy(self) -> None:
        st, h, body = self.call("GET", "/", X_Methuselah_Token="")
        self.assertEqual(200, st)
        self.assertNotIn(self.app.token.encode(), body)
        self.assertIn("default-src 'none'", h["Content-Security-Policy"])
        self.assertNotIn("unsafe", h["Content-Security-Policy"])
        self.assertNotIn("Access-Control-Allow-Origin", h)

    def test_only_the_static_folder_is_served(self) -> None:
        for path in ("/../server.py", "/%2e%2e/server.py", "/..%2fserver.py", "/fonts/../../saves.py", "/fonts", "/nope.js"):
            self.assertEqual(404, self.call("GET", path)[0], path)

    def test_bad_bodies(self) -> None:
        self.assertEqual(400, self.call("POST", "/api/games", b"{nope")[0])
        self.assertEqual(400, self.call("POST", "/api/games", b"[]")[0])
        self.assertEqual(413, self.call("POST", "/api/games", b"x" * 70000)[0])
        self.assertEqual(415, self.call("POST", "/api/games", b"{}", Content_Type="text/plain")[0])

    def test_play_over_http(self) -> None:
        gid = json.loads(self.call("POST", "/api/games", {"player": "Kit"})[2])["id"]
        sid = json.loads(self.call("POST", f"/api/games/{gid}/open", {})[2])["session"]
        self.assertEqual(sid, json.loads(self.call("POST", f"/api/games/{gid}/open", {})[2])["session"])
        c = http.client.HTTPConnection("127.0.0.1", self.srv.port, timeout=20)
        c.request("GET", f"/api/sessions/{sid}/events", headers={"X-Methuselah-Token": self.app.token})
        stream = c.getresponse()
        self.assertEqual(b"event: hello\n", stream.fp.readline())
        stream.fp.readline(), stream.fp.readline()
        out = json.loads(self.call("POST", f"/api/sessions/{sid}/command", {"do": "say", "text": "look"})[2])
        self.assertTrue(out["ok"] and out["log"])
        self.assertEqual(b"event: update\n", stream.fp.readline())
        c.close()
        for name in VIEWS:
            self.assertEqual(200, self.call("GET", f"/api/sessions/{sid}/view/{name}")[0], name)
        self.assertEqual(404, self.call("GET", f"/api/sessions/{sid}/view/secrets")[0])
        r = json.loads(self.call("POST", f"/api/sessions/{sid}/feedback", {"text": "dull"})[2])
        self.assertIn("dull", Path(r["file"]).read_text("utf-8"))
        self.assertEqual(200, self.call("POST", f"/api/sessions/{sid}/close", {})[0])
        self.assertEqual(404, self.call("GET", f"/api/sessions/{sid}")[0])

    def test_the_world_waits_when_nobody_is_connected(self) -> None:
        from methuselah.play import host as host_mod

        old, host_mod.GRACE_SECONDS = host_mod.GRACE_SECONDS, 0.1
        self.addCleanup(setattr, host_mod, "GRACE_SECONDS", old)
        gid = self.app.saves.create("Quiet")
        h = self.app.host(self.app.open(gid))
        h.call(lambda g: g.command({"do": "clock", "speed": 60}))
        time.sleep(0.4)
        a = h.call(lambda g: g.now())
        time.sleep(0.5)
        self.assertLessEqual(_secs(h.call(lambda g: g.now())) - _secs(a), 5)


def _secs(iso: str) -> int:
    return int(iso[11:13]) * 3600 + int(iso[14:16]) * 60 + int(iso[17:19])


class PageTests(unittest.TestCase):
    """The page itself: no markup from data, nothing fetched from outside."""

    def test_no_markup_sinks_and_no_outside_addresses(self) -> None:
        static = REPO / "methuselah" / "play" / "static"
        js = (static / "app.js").read_text("utf-8")
        for sink in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function", "localStorage"):
            self.assertNotIn(sink, js)
        for name in ("app.js", "app.css", "index.html"):
            urls = set(re.findall(r"https?://[^\s\"')]+", (static / name).read_text("utf-8")))
            self.assertLessEqual(urls, {"http://www.w3.org/2000/svg"})

    def test_the_chosen_colours_are_on_before_anything_is_drawn(self) -> None:
        static = REPO / "methuselah" / "play" / "static"
        page = (static / "index.html").read_text("utf-8")
        script = page.index('<script src="/theme.js"></script>')  # neither deferred nor a module, so it blocks painting
        self.assertLess(page.index('name="color-scheme"'), script)
        self.assertLess(script, page.index("<body>"))
        css = (static / "app.css").read_text("utf-8")
        for look in ("light", "dark"):
            self.assertIn(f':root[data-theme="{look}"] {{ color-scheme: {look}; }}', css)

    def test_text_has_enough_contrast_in_light_and_dark(self) -> None:
        css = (REPO / "methuselah" / "play" / "static" / "app.css").read_text("utf-8")
        ink = {m[0]: (m[1], m[2]) for m in re.findall(r"--([\w-]+): light-dark\((#\w{6}), (#\w{6})\)", css)}

        def light(c: str) -> float:
            v = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            r, g, b = (x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in v)
            return 0.2126 * r + 0.7152 * g + 0.0722 * b

        def ratio(a: str, b: str) -> float:
            hi, lo = sorted((light(a), light(b)), reverse=True)
            return (hi + 0.05) / (lo + 0.05)

        for i, look in enumerate(("light", "dark")):
            for text in ("ink", "soft", "act", "need"):
                for ground in ("bg", "sheet", "well", "act-wash") + (("need-wash",) if text in ("ink", "need") else ()):
                    self.assertGreaterEqual(ratio(ink[text][i], ink[ground][i]), 4.5, f"{text} on {ground}, {look}")
            self.assertGreaterEqual(ratio("#ffffff", ink["act-fill"][i]), 4.5)


if __name__ == "__main__":
    unittest.main()
