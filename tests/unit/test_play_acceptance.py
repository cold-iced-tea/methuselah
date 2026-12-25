"""What three first-time players said was wrong, one test each. Typed lines are theirs, word for word."""

from __future__ import annotations

import json
import re
from typing import Any

from methuselah import company, deeds
from methuselah.clock import add_duration
from methuselah.ledger import account_balance
from methuselah.obligations import pay_or_charge
from methuselah.play import view, waits
from methuselah.play.parser import clock_in
from tests.unit.test_deeds import AMARA, TUNDE, WANJIRU, DeedCase

EMPTY = ("Fair enough", "listens to all of it", "takes that in", "nods")


class PlayCase(DeedCase):
    @property
    def money(self) -> int:
        return account_balance(self.g.eng.conn, self.g.eng._player_id())

    def new(self, n: int) -> str:
        return "\n".join(str(r.get("name") or r["text"]) for r in self.g.log[n:])

    def go(self, text: str) -> str:
        """Type it, agree to whatever is asked, and give back what the story added."""
        n = len(self.g.log)
        r = self.say(text)
        self.assertTrue(r["ok"], (text, r))
        if self.g.pending:
            r = self.say("yes")
            self.assertTrue(r["ok"], (text, r))
        return self.new(n)

    def fund(self, amount: int) -> None:
        e = self.g.eng
        with e._write_tx():
            pay_or_charge(e.conn, e.log, from_account="external:cargo-settlement", to_account=e._player_id(), amount=amount, sim_time=e._current_time(),
                          description="Test purse", entry_type="payment", actor_id="system", location_id=None)
        self.g.refresh()

    def wait_to(self, iso: str) -> None:
        self.g.eng.wait(f"{max(1, self.gap(iso))}s", through=True)
        self.g.set_now(self.g.engine_now())
        self.g.refresh()

    def gap(self, iso: str) -> int:
        from methuselah.clock import seconds_between

        return seconds_between(self.g.engine_now(), self.g.engine_now()[:11] + iso + self.g.engine_now()[16:] if len(iso) == 5 else iso)

    def rebuilt(self) -> None:
        self.assertTrue(self.g.eng.rebuild()["ok"])


class MoneyTests(PlayCase):
    def test_an_hour_worked_is_an_hour_paid(self) -> None:
        self.do("prefs", skip_ahead=False)
        self.go("go to the docks concourse")
        self.g.command({"do": "skip", "to": "end"})
        self.go("take the loading shift")
        self.run_for(3660)
        had = self.money
        self.say("i quit your shift and i am not sorry")
        promised = int(re.search(r"paid (\d+)", " ".join(x for row in self.g.pending["lines"] for x in row) + " " + " ".join(self.g.pending["warn"])).group(1))
        self.say("yes")
        self.assertEqual(8, promised)
        self.assertEqual(promised, self.money - had)

    def test_one_night_is_one_charge_and_the_pod_opens(self) -> None:
        for _ in range(6):
            self.g.eng.wait("24h", through=True)
        self.g.set_now(self.g.engine_now())
        self.g.refresh()
        self.assertEqual(0, self.g.state["me"]["bunk"]["nights"])
        self.go("go to old company decks deck 3")
        self.wait_to("22:00")
        had = self.money
        self.go("sleep until 07:00")
        rent = [json.loads(r["payload_json"]) for r in self.g.eng.conn.execute("SELECT payload_json FROM events WHERE event_type = 'ledger_posted' AND sim_time >= ?",
                                                                              (add_duration(self.g.engine_now(), hours=-10),))]
        self.assertEqual(1, sum("bunk" in str(p.get("description")).lower() or "rent" in str(p.get("description")).lower() for p in rent), rent)
        self.assertEqual(18 + 15, had - self.money)
        self.assertEqual([], [o for o in self.g.state["owed"] if o["dir"] == "out"])
        self.assertFalse(self.g.state["me"]["bunk"]["locked"])

    def test_a_refused_bill_is_not_taken(self) -> None:
        said = self.go("i refuse to pay for food water or power")
        for word in EMPTY:
            self.assertNotIn(word, said)
        had = self.money
        self.g.eng.wait("24h", through=True)
        self.assertEqual(had, self.money)
        self.rebuilt()

    def test_the_story_says_what_a_strip_paid(self) -> None:
        self.go("go to the repair yard")
        for text in ("fast strip lockers", "careful strip valve"):
            had = self.money
            card = next(o for o in self.g.state["offers"] if ("fast" if "fast" in text else "careful") in o["title"].lower() and re.search("lockers|valve", o["title"]) and
                        text.split()[-1].rstrip("s") in o["title"].lower())
            said = self.go(text)
            paid = self.money - had
            self.assertEqual(card["pay"], paid, text)
            self.assertIn(f"You are paid {paid} scrip", said)
            self.assertIn("docked" if "fast" in text else "clean parts", said)

    def test_a_job_button_says_what_the_job_will_pay_now(self) -> None:
        self.go("go to the repair yard")
        e = self.g.eng
        with e._write_tx():
            e.log.append(sim_time=e._current_time(), event_type="skill_practiced", actor_id=e._player_id(), location_id="repair-yard", visibility="private", payload={
                "person_id": e._player_id(), "skill_id": "hull-and-seals", "source": "test", "difficulty": 1, "hours": 1.0, "level_before": 0.0, "level_after": 25.0,
                "rank_before": "novice", "rank_after": "hand", "count_delta": 1})
        self.g.refresh()
        card = next(o for o in self.g.state["offers"] if "gasket and bolt" in o["title"].lower())
        row = next(j for j in view.work_view(e)["jobs"] if "gasket and bolt" in j["title"].lower())
        self.assertGreater(card["pay"], 48)
        self.assertEqual(card["pay"], row["pay"])
        had = self.money
        said = self.go("gasket and bolt prep")
        self.assertEqual(card["pay"], self.money - had)
        self.assertIn(f"You are paid {card['pay']} scrip", said)

    def test_every_payment_has_a_figure_in_the_story(self) -> None:
        had = self.money
        said = self.go("buy noodles")
        self.assertIn(str(had - self.money), said)


class WordTests(PlayCase):
    def test_the_log_keeps_the_players_own_words(self) -> None:
        for text in ("threaten wanjiru again", "insult the cook", "i will break your legs, clerk", "Tell the cook a joke!!", "ask the cook about  the WEATHER"):
            self.say(text)
            self.g._drop_pending(tell=False)
            typed = [r["text"] for r in self.g.log if r["t"] == "you"]
            if typed:
                self.assertNotIn("Hello", typed)
        typed = [r["text"] for r in self.g.log if r["t"] == "you"]
        self.assertIn("insult the cook", typed)
        self.assertIn("Tell the cook a joke!!", typed)

    def test_nothing_serious_gets_a_nod(self) -> None:
        self.go("talk to the cook")
        for text in ("i kept the chili and i want another six for not telling", "i quit", "i will kill you", "take the till", "tell the cook the port office is shutting this kettle",
                     "my mother died last week"):
            with self.subTest(text):
                n = len(self.g.log)
                r = self.say(text)
                if self.g.pending:
                    self.say("yes")
                heard = self.new(n) + str(r.get("reason") or "")
                for word in EMPTY:
                    self.assertNotIn(word, heard)
                if self.place() != "wanjiru-counter":
                    break

    def test_a_story_about_something_is_not_the_doing_of_it(self) -> None:
        self.go("talk to the cook")
        for text in ("i stole a bun this morning", "i broke my wrist on the ship", "i hit a man once"):
            self.assertNotEqual("deed", self.cmd(text).get("do"), text)
        for text in ("i will break your legs", "i will kill you", "give me the money or else"):
            self.assertEqual("threaten", self.cmd(text).get("kind"), text)

    def test_a_first_warning_is_a_warning_and_a_kept_one(self) -> None:
        self.go("go to the port office") if self.g.engine_now()[11:16] > "07:00" else (self.go("wait until 07:10"), self.go("go to the port office"))
        with self.fated(fear=99, reported=0):
            self.go("threaten the clerk")
        self.assertIsNone(self.g.state["me"].get("flag"))
        before = int(deeds.attr(self.g.eng.conn, "meera-bhatt", f"threats:{self.g.eng._player_id()}", 0))
        self.assertEqual(1, before)

    def test_every_misread_line_gets_somewhere(self) -> None:
        """Each line is understood, or refused with a reason that is about it."""
        for text, want in {
            "steal the noodles": "deed", "rob the woman": None, "take the till": "deed", "steal from wanjiru": None, "i refuse to pay": "refuse_bills",
            "put a bowl of noodles on my tab": "deed", "i am not paying for the bunk": "refuse_bills", "i refuse to pay for food water or power": "refuse_bills",
            "what am i carrying": "note", "where is my luggage": "note", "ask the watchful woman her name": "talk", "wait until friday 08:00": "wait",
            "tell the watchful woman i am a health inspector and this kettle is shut down": "deed", "threaten the watchful woman": "deed", "insult the watchful woman": "talk",
        }.items():
            with self.subTest(text):
                got = self.cmd(text)
                if want:
                    self.assertEqual(want, got.get("do"), got)
                else:
                    self.assertTrue(got.get("do") or got.get("choices") or "wanjiru" in got["fail"], got)

    def test_an_heir_in_the_clerks_own_words(self) -> None:
        self.go("talk to the young dock loader") if any("loader" in str(p.get("aka")) for p in self.g.state["people"]) else self.go("go to the hiring hall")
        ref = next(str(r["opaque_ref"]) for r in self.g.eng.conn.execute("SELECT opaque_ref FROM people WHERE id = ?", (TUNDE,)))
        if not any(p["ref"] == ref and p["met"] for p in self.g.state["people"]):
            self.skipTest("he is not where this seed put him")
        self.go("name my heir tunde bhatt")
        self.assertIn("tunde", self.texts().lower())


class CompoundTests(PlayCase):
    def test_go_there_and_start_it_does_both(self) -> None:
        self.say("go to the repair yard and start gasket and bolt prep")
        self.assertEqual("repair-yard", self.place())
        self.assertIn("gasket and bolt prep", self.g.pending["title"].lower())

    def test_and_says_so_when_the_second_half_cannot_be_done(self) -> None:
        self.say("go to the hiring hall and pay for the vacuum safety certificate")
        self.assertEqual("hiring-hall", self.place())
        self.assertIn("costs 280 scrip", self.texts("hint"))

    def test_a_training_plan_is_answered_in_its_own_terms(self) -> None:
        r = self.say("set skill queue: vacuum safety cert, then hull fitting to expert")
        for word in ("280 scrip", "drill day", "Hull & Seal Fitting", "hours to expert"):
            self.assertIn(word, r["reason"])
        self.assertIn({"text": "See courses and teachers", "open": "work"}, r["choices"])

    def test_suggestions_share_a_word_with_what_was_typed(self) -> None:
        r = self.say("frobnicate the quux")
        self.assertEqual(["help"], [c.get("open") for c in r["choices"]])
        r = self.say("noodles repair yard gleep")
        self.assertTrue(all(re.search("noodle|repair|yard", c["text"].lower()) for c in r["choices"]), r)

    def test_a_promise_outlives_the_question_who(self) -> None:
        r = self.say("promise to bring your cup back by 18:00")
        self.assertFalse(r["ok"])
        self.assertTrue(self.g.command(r["choices"][0]["cmd"])["ok"])
        rows = dict(self.g.pending["lines"])
        self.assertIn("bring your cup back", rows["Your word"])
        self.assertEqual("today 18:00", rows["By"])

    def test_a_promise_made_after_the_hour_is_for_tomorrow(self) -> None:
        self.wait_to("19:22")
        r = self.say("promise to bring your cup back by 18:00")
        if not r["ok"]:
            self.g.command(r["choices"][0]["cmd"])
        self.assertEqual("tomorrow 18:00", dict(self.g.pending["lines"])["By"])

    def test_the_questions_that_wanted_numbers(self) -> None:
        said = self.go("how many hours of lessons to reach competent, and then expert, in hull and seal fitting? will you waive the 340 if I show up every day?")
        self.assertRegex(said, r"about \d+ hours to competent and \d+ hours to expert")
        said = self.go("does the 1400 include food and a bunk?")
        self.assertIn("rations", said)
        self.assertIn("rent", said)


class WaitTests(PlayCase):
    def test_six_tomorrow_morning_is_six(self) -> None:
        self.assertEqual("tomorrow 06:00", clock_in("until 6 tomorrow morning"))
        self.assertEqual("tomorrow 18:00", clock_in("6 tomorrow evening"))
        self.wait_to("22:02")
        self.g.eng.wait("37s", through=True)
        self.g.refresh()
        self.say("wait until 6 tomorrow morning")
        card = " ".join([self.g.pending["title"], *(" ".join(x) for x in self.g.pending["lines"])])
        self.assertEqual({"tomorrow 06:00"}, set(re.findall(r"tomorrow \d\d:\d\d", card)))
        self.say("yes")
        self.assertEqual("06:00", self.g.engine_now()[11:16])

    def test_friday_is_kept(self) -> None:
        self.say("wait until friday 08:00")
        self.assertIn("Friday 08:00", self.g.pending["title"])
        self.say("yes")
        self.assertEqual("2260-08-17T08:00", self.g.engine_now()[:16])
        self.assertGreater(len([r for r in self.g.log if r["t"] == "act"]), 4)  # it passed among people

    def test_a_shut_place_asks_you_to_leave(self) -> None:
        self.go("go to the hiring hall")
        said = self.go("wait until 21:00")
        self.assertNotEqual("hiring-hall", self.place())
        self.assertRegex(said, r"You go out to ")
        self.rebuilt()

    def test_an_empty_hour_says_so(self) -> None:
        self.go("go to the repair yard")
        n = len(self.g.log)
        self.go("wait 1 hour")
        said = self.new(n)
        self.assertTrue(re.search(r"comes? in|leaves?\b|Nobody comes or goes|[A-Z][a-z]+ .* (?:the|a) ", said), said)

    def test_a_wait_stops_for_a_paid_drill(self) -> None:
        self.fund(300)
        self.go("go to the hiring hall and pay for the vacuum safety certificate")
        self.say("yes")
        self.go("do the drill")
        self.assertIn("day 1", json.dumps(view.history_view(self.g.eng)).lower())
        card = next(o for o in self.g.state["offers"] if o["kind"] == "course" and "drill" in o["title"].lower())
        self.assertFalse(card["ok"])
        self.assertIn("tomorrow", card["why"])
        for _ in range(4):
            self.do("skip", to="need")
            if "Drill day 2" in self.texts("need"):
                break
        self.assertIn("You have already paid for it", self.texts("need"))
        self.assertEqual("2260-08-15", self.g.engine_now()[:10])
        self.assertLess(self.g.engine_now()[11:16], "06:30")

    def test_no_drill_is_offered_past_closing(self) -> None:
        self.fund(300)
        self.go("go to the hiring hall and pay for the vacuum safety certificate")
        self.say("yes")
        self.wait_to("17:42")
        card = next(o for o in self.g.state["offers"] if o["kind"] == "course" and "drill" in o["title"].lower())
        self.assertFalse(card["ok"])
        self.assertIn("20:00", card["why"])

    def test_a_ship_you_were_told_about_is_seen_to_go(self) -> None:
        self.g.write({"t": "act", "text": "Somebody says the Patient Margin is looking for hands."})
        self.assertEqual(["patient-margin"], self.g.meta["ships"])
        self.go("wait until sunday 10:00")
        self.assertIn("Patient Margin casts off at 06:00", self.texts("news"))
        self.assertLess(self.g.engine_now(), "2260-08-17T08:00")  # and the wait stops there

    def test_a_timetabled_ship_stops_the_wait_before_it_goes(self) -> None:
        self.g.write({"t": "act", "text": "The Salt Ledger is loading ice."})
        for _ in range(14):
            self.do("skip", to="need")
            if "Salt Ledger leaves" in self.texts("need"):
                break
        self.assertIn("Salt Ledger leaves", self.texts("need"))
        self.assertLess(self.g.engine_now(), "2260-08-19T10:00")

    def test_a_missed_parcel_is_said_and_minded_even_inside_a_shift(self) -> None:
        self.go("take the parcel")
        had = self.trust(AMARA) if self.g.eng.conn.execute("SELECT employer_id FROM jobs WHERE status = 'active'").fetchone()["employer_id"] == AMARA else None
        boss = str(self.g.eng.conn.execute("SELECT employer_id FROM jobs WHERE status = 'active'").fetchone()["employer_id"])
        had = self.trust(boss)
        self.go("go to the repair yard")
        said = self.go("start gasket and bolt prep")
        self.assertIn("The parcel never got to", said)
        self.assertLess(self.trust(boss), had)

    def test_a_shift_that_ends_after_closing_ends_outside(self) -> None:
        self.go("go to the repair yard")
        self.wait_to("17:30")
        self.go("careful strip valve")
        self.assertGreater(self.g.engine_now()[11:16], "19:00")
        self.assertNotEqual("repair-yard", self.place())

    def test_waiting_live_ends_with_the_reminder(self) -> None:
        self.do("prefs", skip_ahead=False)
        self.go("take the parcel")
        self.go("wait until 08:50")
        self.run_for(2 * 3600)
        self.assertIsNone(self.g.resting)
        self.assertIn("so go now", self.texts("need"))


class PageTests(PlayCase):
    def test_requirements_are_the_rule_that_opens_the_button(self) -> None:
        self.go("go to the hiring hall")
        rows = view.work_view(self.g.eng)["jobs"]
        for j in (j for j in rows if j["kind"] == "ship"):
            row = self.g.eng.conn.execute("SELECT requires_json FROM jobs WHERE id = ?", (j["job"] if "job" in j else j["id"],)).fetchone()
            asks = json.loads(row["requires_json"] or "{}")
            self.assertEqual(not asks, j["ok"], j)
            if not asks:
                self.assertNotRegex(json.dumps(j), r"(?i)requires")
        from methuselah.engine import berth_requires

        self.assertEqual({"certificate": "vacuum-safety-cert"}, berth_requires({"requires": {"certificate": "vacuum-safety-cert"}}))
        self.assertTrue(any("filter scrubbing" in j["title"].lower() for j in rows))  # a job people name can be found

    def test_one_table_with_salvage_and_an_hourly_rate(self) -> None:
        self.go("go to the repair yard")
        rows = view.work_view(self.g.eng)["jobs"]
        lot = next(j for j in rows if j["kind"] == "salvage" and j["title"].startswith("Careful"))
        self.assertEqual(round(lot["pay"] * 60 / lot["mins"], 1), lot["hourly"])
        self.assertTrue(all(j["hourly"] for j in rows if j["kind"] == "shift"))

    def test_every_rank_has_its_step(self) -> None:
        from methuselah.skills import SKILL_RANKS

        self.assertEqual([r[0] for r in SKILL_RANKS], list(view.RANK_WORDS))

    def test_last_seen_is_the_last_time_in_one_room(self) -> None:
        self.go("talk to the cook")
        self.wait_to("12:00")
        ref = next(p["ref"] for p in self.g.state["people"] if p["met"])
        self.go("go to the docks concourse")
        card = next(c for c in view.people_view(self.g.eng, self.g.meta["seen"])["people"] if c["ref"] == ref)
        self.assertTrue(card["here"] or card["last_when"] >= "12:0", card["last_when"])

    def test_greetings_follow_the_hour(self) -> None:
        self.go("go to the hiring hall")
        self.wait_to("17:42")
        self.go("wait 5 minutes")
        n = len(self.g.log)
        self.go("say hello")
        self.assertNotIn("Morning", self.new(n))

    def test_the_journal_has_the_papers_and_the_days_let_go(self) -> None:
        self.fund(300)
        self.go("go to the hiring hall and pay for the vacuum safety certificate")
        self.say("yes")
        self.go("do the drill")
        self.g.eng.wait("60h", through=True)
        days = view.history_view(self.g.eng)["days"]
        text = json.dumps(days)
        self.assertIn("Signed up: Ceres Vacuum Safety Certificate", text)
        self.assertIn("Drill day 1 of the", text)
        self.assertEqual(3, len(days))
        self.assertIn("You let this day go by.", text)

    def test_nothing_on_the_page_is_about_the_computer(self) -> None:
        from pathlib import Path

        js = (Path(view.__file__).parent / "static" / "app.js").read_text("utf-8")
        for words in ("for testing", "Games are kept in", "file on this computer", "Saved in"):
            self.assertNotIn(words, js)

    def test_one_night_is_not_nights(self) -> None:
        from methuselah.play.words import count

        self.assertEqual("1 paid night", count(1, "paid night"))
        for _ in range(4):
            self.g.eng.wait("24h", through=True)
        self.g.refresh()
        self.go("go to old company decks deck 3")
        self.assertNotRegex(json.dumps(self.g.state), r"\b1 (?:paid )?nights\b")


class CompanyTests(PlayCase):
    ASK = ("where are you from?", "what do you do here?", "what annoys you about this place?", "do you like the food?", "what do you want most?", "who do you trust?",
           "have you ever been to Earth?", "what are you afraid of?", "what is the best thing about Ceres?", "tell me about your family", "what would you change?", "do you sleep well?")

    def test_never_two_flat_refusals_in_a_row(self) -> None:
        self.go("talk to the cook")
        kinds: list[str] = []
        for q in self.ASK:
            self.say(q)
        b = deeds.attr(self.g.eng.conn, WANJIRU, f"company:{self.g.eng._player_id()}", {})
        kinds = b.get("kinds") or []
        self.assertFalse(any(a == c == "plain" for a, c in zip(kinds, kinds[1:])), kinds)

    def test_patience_runs_out_with_a_reason_and_comes_back(self) -> None:
        self.go("talk to the cook")
        for q in self.ASK:
            self.say(q)
        e = self.g.eng
        b = deeds.attr(e.conn, WANJIRU, f"company:{e._player_id()}", {})
        now = company.spent_now(b, e._current_time())
        later = company.spent_now(b, add_duration(e._current_time(), hours=6))
        self.assertGreater(now, 0)
        self.assertLess(later, now)

    def test_hard_news_is_met_as_hard_news(self) -> None:
        self.go("talk to the cook")
        for text, mood in (("my mother died last week", "death"), ("i am so tired and lonely", "low"), ("i lost my job", None)):
            if mood:
                self.assertEqual(mood, company.mood_of(text))
            n = len(self.g.log)
            self.say(text)
            for word in (*EMPTY, "Straight answer", "Good."):
                self.assertNotIn(word, self.new(n))

    def test_who_is_never_a_dead_end(self) -> None:
        self.assertTrue(self.say("is there any work going?")["ok"])  # somebody sensible answers
        self.assertIsNotNone(self.g.partner)


class DeterminismTests(PlayCase):
    def test_the_same_foolish_day_comes_out_the_same(self) -> None:
        from methuselah.play.game import Game

        lines = ["talk to the cook", "i stole a bun this morning", "take the parcel", "yes", "steal the noodles", "yes", "threaten the cook", "yes", "go to the hiring hall",
                 "wait until friday 08:00", "yes", "say hello", "i refuse to pay for food water or power", "yes", "wait 30 hours", "yes", "insult the clerk"]
        logs = []
        for _ in range(2):
            sid = self.saves.create("Twice", player="Kit", seed=11)
            g = Game(self.saves.folder(sid), monotonic=self.hand)
            try:
                g.command({"do": "prefs", "skip_ahead": True})
                for x in lines:
                    g.command({"do": "say", "text": x})
                self.assertTrue(g.eng.rebuild()["ok"])
                logs.append([(r["t"], r.get("text"), r["at"]) for r in g.log])
            finally:
                g.eng.close()
        self.assertEqual(logs[0], logs[1])


class WaitsUnitTests(PlayCase):
    def test_changes_name_the_met_and_describe_the_rest(self) -> None:
        room = waits.around(self.g.eng)
        gone = {**room, "people": {}}
        text = waits.changes(self.g.eng, room, gone, said=set())
        self.assertNotIn("Wanjiru", text)
        self.assertRegex(text, r"leaves?\.")


class RentTests(PlayCase):
    def test_every_night_past_the_paid_ones_is_charged_once(self) -> None:
        """Ten nights and more past the prepaid six, closing and opening the save on the way."""
        from methuselah.engine import Engine

        self.fund(2000)
        e = self.g.eng
        me, path = e._player_id(), e.save_path
        start = e._current_time()

        def rents(x: Engine) -> dict[str, list[int]]:
            out: dict[str, list[int]] = {}
            for r in x.conn.execute("SELECT sim_time, payload_json FROM events WHERE event_type = 'ledger_posted' AND actor_id = ? AND sim_time > ? ORDER BY seq", (me, start)):
                for line in json.loads(r["payload_json"])["lines"]:
                    if line["account_id"] == me and int(line["delta"]) < 0:
                        out.setdefault(str(r["sim_time"])[:10], []).append(-int(line["delta"]))
            return out

        for day in range(18):
            with Engine(path) as other:  # a fresh process every day
                other.wait("24h", through=True)
                self.assertFalse(other.conn.execute("SELECT 1 FROM events WHERE event_type = 'due_event_failed'").fetchone(), f"day {day}")
                self.assertEqual(1, other.conn.execute("SELECT COUNT(*) AS n FROM due_events WHERE kind = 'living_costs_tick' AND status = 'pending'").fetchone()["n"])
        with Engine(path) as other:
            self.assertTrue(other.rebuild()["ok"])
            days = rents(other)
            totals = [sum(v) for _d, v in sorted(days.items())]
            self.assertEqual(18, len(totals))
            paid, unpaid = totals[0], totals[-1]
            self.assertEqual(18, unpaid - paid, totals)  # the one difference is one night at 18
            self.assertEqual([paid] * totals.count(paid) + [unpaid] * totals.count(unpaid), totals)
            self.assertGreaterEqual(totals.count(unpaid), 10)
            row = other.conn.execute("SELECT bunk_nights_left FROM people WHERE id = ?", (me,)).fetchone()
            self.assertGreaterEqual(int(row["bunk_nights_left"]), 0)
