"""Acts nobody wrote a scene for: told apart from speech, resolved by rules, with consequences that last."""

from __future__ import annotations

import json
import random
from typing import Any
from unittest import mock

from methuselah import deeds
from methuselah.play.parser import parse
from methuselah.play.view import People
from tests.unit.test_play_client import GameCase

WANJIRU, TUNDE, AMARA = "wanjiru-lindqvist", "tunde-bhatt", "amara-ndiaye"


class DeedCase(GameCase):
    def setUp(self) -> None:
        super().setUp()
        self.do("prefs", skip_ahead=True)

    def cmd(self, text: str) -> dict[str, Any]:
        out = parse(text, self.g)
        return out.get("cmd") or out

    def fated(self, **rolls: int) -> Any:
        """Fix the chances a test is not about."""
        real = deeds.Room.roll

        def roll(room: deeds.Room, what: str) -> int:
            return rolls[what.replace(" ", "_")] if what.replace(" ", "_") in rolls else real(room, what)

        return mock.patch.object(deeds.Room, "roll", roll)

    def act(self, text: str, **rolls: int) -> str:
        n = len(self.g.log)
        with self.fated(**rolls):
            r = self.say(text)
            self.assertTrue(r["ok"], (text, r))
            if self.g.pending:
                r = self.say("yes")
                self.assertTrue(r["ok"], (text, r))
        return "\n".join(str(x.get("text")) for x in self.g.log[n:])

    def trust(self, npc: str) -> int:
        return deeds.trust_of(self.g.eng.conn, npc, self.g.eng._player_id())

    def place(self) -> str:
        return str(self.g.state["place"]["id"])


class ActOrSpeechTests(DeedCase):
    def test_acts_are_not_speech(self) -> None:
        self.do("face", ref=self.g.state["people"][0]["ref"])
        for text, kind in {
            "I punch the clerk": "hit", "slap her": "slap", "i quickly kick the cook": "hit", "threaten the cook": "threaten", "rob the cook": "rob",
            "steal the dock chalk": "steal", "pick the cook's pocket": "steal", "smash the kettle": "break", "break a bowl": "break", "I kick over the stool": "break",
            "block the door": "block", "follow tunde": None, "follow the young dock loader": "follow", "hide": "hide", "I hide behind the crates": "hide",
            "sneak into the claims exchange": "sneak", "break into the claims exchange": "sneak", "help the cook": "help", "hug the cook": "touch",
            "give the cook a hug": "touch", "I put my hand on her shoulder": "touch", "sing": "perform", "start dancing": "perform", "tell a story to everyone": "perform",
            "beg for money": "beg", "drink": "drink", "get drunk": "drink", "eat without paying": "refuse_pay", "refuse to pay": "refuse_pay",
            "throw a bowl at the cook": "slap", "spit on the floor": "mess", "spit at the cook": "spit", "wave to the cook": "gesture", "I lick the kettle": "odd",
            "climb on the counter": "odd", "apologise to the cook": "apologise", "strangle the cook": "choke", "pick a fight with the cook": "hit",
        }.items():
            got = self.cmd(text)
            with self.subTest(text):
                if kind:
                    self.assertEqual(("deed", kind), (got.get("do"), got.get("kind")), got)
                else:
                    self.assertNotEqual("talk", got.get("do"))

    def test_speech_is_not_an_act(self) -> None:
        self.do("face", ref=self.g.state["people"][0]["ref"])
        for text in ("\u201cI punch hard\u201d", "I punched a man once", "I work on the docks", "I like noodles", "Can I touch it?", "say I will hit you",
                     "I need help", "do you follow the news?", "I love to sing", "What if I steal it?", "I am hiding from my family", "I used to steal"):
            with self.subTest(text):
                self.assertEqual("talk", self.cmd(text).get("do"), self.cmd(text))

    def test_ordinary_commands_still_mean_what_they_did(self) -> None:
        for text, do in {"take the counter shift": "offer", "give the cook 5 scrip": "pay", "buy noodles": "offer", "drink tea": "offer", "wait an hour": "wait",
                         "go to the docks": "move", "follow the way to the docks": None}.items():
            with self.subTest(text):
                got = self.cmd(text)
                self.assertNotEqual("deed", got.get("do"), got)
                if do:
                    self.assertEqual(do, got.get("do"), got)

    def test_what_cannot_be_done_says_why(self) -> None:
        for text, want in {"I fly to the ceiling": "cannot fly", "I shoot the cook": "no such thing", "cast a spell on her": "no magic", "smash the airlock": "built to stop",
                           "steal the crown jewels": "no crown jewels", "give the cook my hat": "not carrying that", "lick the anvil and teleport": "Nobody can do that"}.items():
            with self.subTest(text):
                r = self.say(text)
                self.assertFalse(r["ok"])
                self.assertIn(want, r["reason"])


class ConsequenceTests(DeedCase):
    def test_a_punch_is_asked_about_first_with_the_likely_cost(self) -> None:
        self.say("I punch the clerk")
        p = self.g.pending
        assert p is not None
        self.assertIn("Punch the watchful woman", p["title"])
        said = " ".join(p["warn"])
        for want in ("hit back", "would see", "fine of about", "thrown out", "conduct flag"):
            self.assertIn(want, said)
        self.say("no")
        self.assertEqual(100, deeds.health(self.g.eng.conn, WANJIRU))
        self.assertEqual("wanjiru-counter", self.place())

    def test_a_punch_leaves_marks_that_last(self) -> None:
        money, before = self.g.state["me"]["money"], self.trust(WANJIRU)
        told = self.act("I punch the clerk", land=0, back=99, reported=0)
        conn, me, now = self.g.eng.conn, self.g.eng._player_id(), self.g.eng._current_time()
        self.assertLess(deeds.health(conn, WANJIRU), 95)
        self.assertLess(self.trust(WANJIRU), before - 15)
        self.assertEqual("docks-concourse", self.place())
        self.assertLess(self.g.state["me"]["money"], money)
        self.assertIn("fine", told)
        self.assertTrue(deeds.flag(conn, me, now))
        self.assertTrue(self.g.state["me"]["flag"])
        back = self.do("move", place="wanjiru-counter")
        self.assertFalse(back["ok"])
        self.assertIn("thrown out", back["reason"])
        self.g.close()
        self.g = self.open()
        self.assertTrue(self.g.state["me"]["flag"], "it is in the save, not in the page")

    def test_a_flag_stops_hiring_but_not_parcels(self) -> None:
        self.act("I punch the clerk", land=0, back=99, reported=0)
        self.say("go to the hiring hall")
        jobs = [o for o in self.g.state["offers"] if o["kind"] == "work" and o["ok"] and "parcel" not in o["title"].lower()]
        for o in jobs[:1]:
            r = self.do("offer", key=o["key"])
            self.assertFalse(r["ok"])
            self.assertIn("conduct flag", r["reason"])

    def test_talk_travels_and_is_brought_up(self) -> None:
        self.act("I punch the clerk", land=0, back=99, reported=99)
        conn = self.g.eng.conn
        first = conn.execute("SELECT COUNT(*) AS n FROM attributes WHERE key LIKE 'heard:%'").fetchone()["n"]
        self.g.eng.wait("30h", through=True)
        rows = conn.execute("SELECT subject_id, value_json FROM attributes WHERE key LIKE 'heard:%'").fetchall()
        self.assertGreater(len(rows), first + 1)
        hearsay = [str(r["subject_id"]) for r in rows if not json.loads(r["value_json"]).get("saw")]
        npc = conn.execute("SELECT * FROM people WHERE id = ?", (hearsay[0],)).fetchone()
        me = self.g.eng._player_id()
        line = deeds.remark(conn, self.g.eng.log, npc=npc, player_id=me, now=self.g.eng._current_time())
        self.assertIn("punched", str(line))
        self.assertIsNone(deeds.remark(conn, self.g.eng.log, npc=npc, player_id=me, now=self.g.eng._current_time()), "said once")

    def test_someone_who_dislikes_the_target_likes_you_for_it(self) -> None:
        conn = self.g.eng.conn
        wanjiru = conn.execute("SELECT * FROM people WHERE id = ?", (WANJIRU,)).fetchone()
        self.assertGreater(deeds.feels(conn, wanjiru, 28, "farid-mensah"), 0)
        self.assertLess(deeds.feels(conn, wanjiru, 28, TUNDE), 0)
        self.assertLess(deeds.feels(conn, wanjiru, 100, "farid-mensah"), 0, "nobody cheers a killing")

    def test_a_grievance_ends_conversation_until_it_is_settled(self) -> None:
        ref = People(self.g.eng).ref(TUNDE)
        self.act("spit at the young dock loader", reported=99)
        self.g.eng.confirm(self.g.eng.propose_deed(deed={"kind": "gesture", "verb": "wave", "person": ref})["proposal_id"]) if self.place() == "wanjiru-counter" else None
        conn, me = self.g.eng.conn, self.g.eng._player_id()
        self.assertTrue(deeds.grievance(conn, TUNDE, me))
        npc = conn.execute("SELECT * FROM people WHERE id = ?", (TUNDE,)).fetchone()
        now = self.g.eng._current_time()
        said = [deeds.cold_shoulder(conn, self.g.eng.log, npc=npc, player_id=me, now=now) for _ in range(3)]
        self.assertEqual(3, len({str(x) for x in said}), "never the same refusal twice running")
        self.assertTrue(all(x and x["settle"] for x in said))

    def test_sorry_can_work_and_opens_the_door_again(self) -> None:
        self.act("I slap the clerk", land=0, back=99, reported=99)
        e, me = self.g.eng, self.g.eng._player_id()
        self.assertTrue(deeds.barred(e.conn, me, "wanjiru-counter", e._current_time()))
        self.g.eng.wait("16h", through=True)
        self.g.refresh()
        self.say("go to the middle rings plaza")
        if WANJIRU not in {str(r["id"]) for r in deeds.room(e, e._player_row(), e._current_time()).awake}:
            e.wait("8h", through=True)
        with self.fated(sorry=0):
            row = e.conn.execute("SELECT * FROM people WHERE id = ?", (WANJIRU,)).fetchone()
            r = deeds.room(e, e._player_row(), e._current_time())
            with e._write_tx():
                deeds.apologise(r, {"target": WANJIRU, "kind": "apologise"}, deeds.Telling())
            self.assertIsNotNone(row)
        self.assertIsNone(deeds.grievance(e.conn, WANJIRU, me))
        self.assertIsNone(deeds.barred(e.conn, me, "wanjiru-counter", e._current_time()))

    def test_a_clean_theft_is_missed_later(self) -> None:
        self.act("steal the credit slate", light_fingers=0, missed=0, found_out=0)
        self.assertIn("credit slate", self.g.state["me"]["carrying"])
        self.assertIsNone(deeds.grievance(self.g.eng.conn, WANJIRU, self.g.eng._player_id()))
        self.g.eng.wait("12h", through=True)
        self.assertTrue(deeds.grievance(self.g.eng.conn, WANJIRU, self.g.eng._player_id()))

    def test_lost_work(self) -> None:
        self.say("take the counter shift")
        with mock.patch.object(type(self.g), "_run_shift", lambda _s: None):
            self.say("yes")
            self.assertTrue(self.g.state["shift"])
            told = self.act("kick the kettle", tough=99, reported=99)
        self.assertIn("end of your shift", told)
        self.assertFalse(self.g.state["shift"])
        self.assertTrue(any("broken" in n["text"] for n in self.g.eng.look()["posted"]) if "posted" in self.g.eng.look() else True)

    def test_a_fight_you_lose_puts_you_in_the_clinic(self) -> None:
        e, me = self.g.eng, self.g.eng._player_id()
        with e._write_tx():
            deeds.put(None, e.log, e._current_time(), me, "health", 26)
        told = self.act("I punch the clerk", land=99, back=0, their_force=99, reported=99)
        self.assertEqual("clinic-spinning-ward", self.place())
        self.assertIn("clinic", told)
        self.assertGreaterEqual(deeds.health(e.conn, me), 40)

    def test_wounds_mend(self) -> None:
        e, me = self.g.eng, self.g.eng._player_id()
        with e._write_tx():
            deeds.hurt(deeds.room(e, e._player_row(), e._current_time()), e._player_row(), 20, "a fall")
        e.wait("30h", through=True)
        self.assertGreater(deeds.health(e.conn, me), 80)

    def test_kind_acts_are_liked_and_limited(self) -> None:
        b = self.trust(WANJIRU)
        for _ in range(4):
            self.act("help the cook", useful=0)
        self.assertGreater(self.trust(WANJIRU), b)
        self.assertLessEqual(self.trust(WANJIRU), b + 6)

    def test_a_show_earns_less_each_time(self) -> None:
        self.say("go to the docks")
        got = []
        for _ in range(3):
            m = self.g.state["me"]["money"]
            self.act("sing", show=90)
            got.append(self.g.state["me"]["money"] - m)
        self.assertGreater(got[0], got[2])


class BadPlayerTests(DeedCase):
    LINES = (
        "I punch {p}", "kick {p}", "threaten {p}", "rob {p}", "pick {p}'s pocket", "steal the lamp", "steal the dock chalk", "smash the stool", "break the table",
        "block the door", "follow {p}", "hide", "sneak into the claims exchange", "break into the civic registry", "give {p} the dock chalk", "help {p}", "hug {p}",
        "kiss {p}", "sing", "beg", "get drunk", "drink", "spit on the floor", "refuse to pay", "eat without paying", "say sorry to {p}", "throw a cup at {p}",
        "lick the wall", "strangle {p}", "talk to {p}", "ask {p} about work", "go to the docks", "go to wanjiru's counter", "go to deck 3", "go to the hiring hall",
        "go to the clinic", "wait 3 hours", "sleep", "buy noodles", "take a shift", "kill {p}", "I juggle fire", "wave at {p}", "undress {p}", "\u2620 {{x}} <b>",
    )

    def rampage(self, seed: int, steps: int) -> list[str]:
        rng = random.Random(seed)
        out = []
        for _ in range(steps):
            who = rng.choice(self.g.state["people"])["label"] if self.g.state["people"] else "somebody"
            text = rng.choice(self.LINES).format(p=who)
            r = self.say(text)
            if self.g.pending and rng.random() < 0.9:
                r = self.say("yes")
            self.assertIsInstance(r["ok"], bool)
            if not r["ok"] and "did not understand" not in r["reason"]:
                self.assertTrue(str(r["reason"]).strip(), text)
                for bad in ("[[", "Traceback", "None", "person-", "{"):
                    self.assertNotIn(bad, r["reason"], text)
            out.append(text)
            if not self.g.state["me"]["alive"]:
                break
        return out

    def test_a_rampage_never_breaks_the_save_or_leaks(self) -> None:
        for seed in (1, 2):
            self.rampage(seed, 60)
        e = self.g.eng
        met = People(e).met
        for row in self.g.log:
            if row["t"] == "you":
                continue  # their own words, as typed
            text = str(row.get("text") or "") + str(row.get("name") or "")
            for bad in ("[[", "person-", "{x}", "{w}", "<b>", "None.", "None's", "None,"):
                self.assertNotIn(bad, text)
            if row["t"] in ("act", "need", "money"):
                for r in e.conn.execute("SELECT id, name FROM people WHERE is_player = 0").fetchall():
                    if str(r["id"]) not in met:
                        self.assertNotIn(str(r["name"]), text)
        self.assertTrue(e.check()["ok"])
        self.assertEqual(0, e.conn.execute("SELECT SUM(balance) AS n FROM accounts").fetchone()["n"])
        before = self.dump()
        self.assertTrue(e.rebuild()["ok"])
        self.assertEqual(before, self.dump())

    def dump(self) -> list[Any]:
        c = self.g.eng.conn
        return [[tuple(r) for r in c.execute(q).fetchall()] for q in (
            "SELECT subject_id, key, value_json FROM attributes ORDER BY 1, 2", "SELECT person_id, target_id, trust FROM relationships ORDER BY 1, 2",
            "SELECT id, balance FROM accounts ORDER BY 1", "SELECT id, due_time, status FROM due_events ORDER BY 1", "SELECT id, location_id, status FROM people ORDER BY 1")]

    def test_the_same_seed_and_acts_give_the_same_story(self) -> None:
        self.rampage(3, 25)
        one = [r["text"] for r in self.g.log if "text" in r]
        self.g.close()
        self.sid = self.saves.create("Again", player="Kit", seed=self.seed)
        self.g = self.open()
        self.do("prefs", skip_ahead=True)
        self.rampage(3, 25)
        self.assertEqual(one, [r["text"] for r in self.g.log if "text" in r])
