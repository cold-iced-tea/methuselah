"""One running game: the engine, its clock, the player's story log, and the commands a client may send.

`Game` is single-threaded and has no networking. `Host` (in host.py) runs it on its own thread.

Time. The save uses the engine's test clock, so it moves only when this class moves it. This class
runs that clock against the real one at 1x (or 10x, 60x, or paused). Talk and small purchases take
their minute or two at once. Anything longer plays out: the engine has already worked out a walk, so
the page shows the walk until the player's clock catches up, and only then the arrival. Shifts and
waits are different: the engine advances with the clock, so the player can stop early.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any, Callable

from methuselah import deeds
from methuselah.clock import add_duration, parse_duration_seconds, parse_sim_time, seconds_between
from methuselah.engine import Engine
from methuselah.operations import RefusalError
from methuselah.play import view, voice
from methuselah.play.view import People, engine_id, safe
from methuselah.play.words import clock, day_clock, minutes, plain, stop, upper_first
from methuselah.queue import next_due_event
from methuselah.time_flow import commitments_at_risk
from methuselah.visibility import known_facts_for_viewer, sanitize_error_for_viewer

SPEEDS = (1, 10, 60)
AT_ONCE_SECONDS = 180  # talk and small acts do not make the player sit and watch a clock
CONFIRM_WAIT_SECONDS = 2 * 3600
IDLE_STEP_SECONDS = 600
SKIP_LIMIT_SECONDS = 24 * 3600
KEEP_LOG = 400


def buying(title: str) -> str:
    """'Hot bowl of noodles' -> 'Buy a hot bowl of noodles'. Titles that already say what you do are kept."""
    if re.match(r"^(?:Rent|Pay|Buy|Replace|Repair|Fix|Get|Have|File|Register)\b", title):
        return title
    low = title[:1].lower() + title[1:]
    many = re.match(r"^\w+s\b", low) or low.split()[-1].endswith("s") and " of " not in low
    return "Buy " + ("" if many else "an " if low[:1] in "aeiou" else "a ") + low


class Refused(Exception):
    """A plain reason the player can read, with things to try instead."""

    def __init__(self, reason: str, choices: list[dict[str, Any]] | None = None) -> None:
        super().__init__(reason)
        self.choices = choices or []


class Game:
    def __init__(self, folder: Path, *, monotonic: Callable[[], float] = time.monotonic) -> None:
        self.folder = Path(folder)
        self.mono = monotonic
        self.eng = Engine(self.folder / "game.db")
        self.meta: dict[str, Any] = json.loads((self.folder / "meta.json").read_text("utf-8"))
        self.prefs: dict[str, Any] = self.meta.setdefault("prefs", {})
        self.log: list[dict[str, Any]] = []
        self._load_log()
        self.next_id = (self.log[-1]["id"] + 1) if self.log else 1
        self.speed = 1
        self.paused = False
        self.sim0 = self.eng._current_time()
        self.mono0 = self.mono()
        self.activity: dict[str, Any] | None = None  # the engine is ahead; the player's clock is catching up
        self.held: list[dict[str, Any]] = []
        self.resting: dict[str, Any] | None = None  # a wait or a sleep the player can stop
        self.gate: str | None = None  # a decision only the player can make
        self.pending: dict[str, Any] | None = None  # waiting for one clear yes
        self.partner: str | None = None
        self.queued: list[dict[str, Any]] = []  # typed or clicked on the way; done on arrival
        self.options: list[dict[str, Any]] = []  # what the last question offered
        self.awaiting: dict[str, Any] | None = None
        self.leads: list[tuple[str, str, str]] = []
        self.asked: set[tuple[str, str]] = set()
        self.reminded: set[str] = set()
        self._closed: set[str] | None = None
        self.recent: list[str] = []
        self.state: dict[str, Any] = {}
        self.refresh()
        if not self.log:
            self._opening()
        self._new_work()

    # ---------- story log ----------

    @property
    def _log_path(self) -> Path:
        return self.folder / "story.jsonl"

    def _load_log(self) -> None:
        if self._log_path.exists():
            for line in self._log_path.read_text("utf-8").splitlines():
                try:
                    self.log.append(json.loads(line))
                except ValueError:
                    continue  # a line cut off by a crash loses that line only
            self.log = self.log[-KEEP_LOG:]

    def write(self, *lines: dict[str, Any], at: str | None = None) -> None:
        """Add lines the player sees. They wait if the player's clock has not reached them yet."""
        for line in lines:
            if not line.get("text") and line.get("t") != "place":
                continue
            row = {"id": 0, "at": at or self.eng._current_time(), **line}
            if self.activity is not None:
                self.held.append(row)
            else:
                self._commit(row)

    def _commit(self, row: dict[str, Any]) -> None:
        row["id"] = self.next_id
        self.next_id += 1
        self.log.append(row)
        with self._log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        if len(self.log) > KEEP_LOG * 2:
            self.log = self.log[-KEEP_LOG:]

    def _opening(self) -> None:
        text = str(self.meta.get("opening") or "")
        paras = [p.strip() for p in text.split("\n\n") if p.strip()]
        paras = [p for p in paras if p.lower() != "what do you do?"]
        head = {"t": "place", "name": self.state["place"]["name"], "text": ""}
        self.write(head)
        for p in paras:
            p = re.sub(r"^\w+, \d+ \w+ \d{4}, \d\d:\d\d\. Docks, Ceres\. ", "", p)
            self.write({"t": "act", "text": p})

    # ---------- time ----------

    def engine_now(self) -> str:
        return self.eng._current_time()

    def now(self) -> str:
        """The time on the player's clock."""
        if self.paused or self.gate:
            return self.sim0
        t = add_duration(self.sim0, seconds=int((self.mono() - self.mono0) * self.speed))
        if self.activity and t > self.activity["until"]:
            return str(self.activity["until"])
        return t

    def set_now(self, iso: str) -> None:
        self.sim0 = iso
        self.mono0 = self.mono()

    def _rebase(self) -> None:
        self.set_now(self.now())

    def next_wake(self) -> float | None:
        """Real seconds until something should happen by itself."""
        if self.paused or self.gate or not self.state.get("me", {}).get("alive", True):
            return None
        now = self.now()
        if self.activity:
            target = self.activity["until"]
        else:
            target = add_duration(self.engine_now(), seconds=IDLE_STEP_SECONDS)
            due = next_due_event(self.eng.conn)
            if due is not None:
                target = min(target, str(due["due_time"]))
            if self.resting:
                target = min(target, self.resting["until"])
            call = self._next_call()
            if call:
                target = min(target, call[0])
        return max(0.0, seconds_between(now, target) / self.speed)

    def pump(self) -> bool:
        """Let the world catch up with the player's clock. True when anything may have changed."""
        if self.paused or self.gate:
            return False
        if self.activity:
            if self.now() >= self.activity["until"]:
                self._finish_activity()
                self.refresh()
                self._run_queued()
                return True
            return False
        now = self.now()
        call = self._next_call()
        moved = False
        if now > self.engine_now():
            self._advance(now, live=True)
            moved = True
        if call and self.engine_now() >= call[0]:
            self._remind(call)
        if self.resting and self.engine_now() >= self.resting["until"]:
            self._end_rest()
        if moved:
            self.refresh()
        return moved

    def _next_call(self) -> tuple[str, dict[str, Any]] | None:
        """The next moment the player should set off for something they agreed to."""
        best: tuple[str, dict[str, Any]] | None = None
        now = self.engine_now()
        for item in self.state.get("due") or []:
            if item["kind"] not in ("meet", "job", "promise") or item["id"] in self.reminded or item["at"] <= now:
                continue
            early = 30 if item["kind"] == "promise" else int(item.get("walk") or 0) + 2
            leave = add_duration(item["at"], minutes=-early)
            if leave <= now and item["at"] > now:
                leave = add_duration(now, seconds=1)
            if best is None or leave < best[0]:
                best = (leave, item)
        return best

    def _remind(self, call: tuple[str, dict[str, Any]]) -> None:
        item = call[1]
        self.reminded.add(item["id"])
        walk = int(item.get("walk") or 0)
        tail = f" It is {minutes(walk)} away, so go now." if walk else ""
        self.write({"t": "need", "text": f"{upper_first(item['text'])}{' at' if item['when'][:1].isdigit() else ','} {item['when']}.{tail}"})
        self._slow()

    def _slow(self) -> None:
        if self.speed > 1:
            self._rebase()
            self.speed = 1

    def _advance(self, target: str, *, live: bool, through: bool = False) -> bool:
        """Run the world to `target`. False when something stopped it first."""
        while self.engine_now() < target:
            start = self.engine_now()
            secs = seconds_between(start, target)
            before = self.eng.log.last_seq()
            res = safe(self.eng, self.eng.wait(f"{secs}s", through=through))
            told = self._what_happened(res, before)
            self.write(*told)
            if res.get("stopped_for_decision"):
                self.gate = plain(People(self.eng).text(res.get("stop_reason") or "Something needs your answer."))
                self.set_now(self.engine_now())
                self.write({"t": "need", "text": self.gate})
                return False
            if res.get("stopped_for_notice"):
                self.set_now(self.engine_now())
                self._slow()
                if not live:
                    return False
                return True
            if self.engine_now() <= start:
                return False
        self.gate = None
        if self.engine_now() > self.now() or not live:
            self.set_now(self.engine_now())
        return True

    def _what_happened(self, res: dict[str, Any], before_seq: int) -> list[dict[str, Any]]:
        """Lines for everything the player would have noticed while time passed."""
        who = People(self.eng)
        out: list[dict[str, Any]] = []
        seen: set[str] = set()
        for n in res.get("notices") or []:
            text = stop(upper_first(who.text(n.get("text"))))
            if text not in seen:
                seen.add(text)
                out.append({"t": "event", "text": text, "at": n.get("time") or self.engine_now()})
        for ch in res.get("world_changes") or []:
            raw = str(ch)
            if raw.startswith(("You noticed", "Job offer expired")):
                body = raw.split("): ", 1)[-1]
                if raw.startswith("Job") or stop(upper_first(who.text(body))) in seen:
                    continue
                raw = body
            raw = re.sub(r"^Notice \([^)]*\): ", "", raw)
            raw = re.sub(r" on (\w+ \d+ \w+), (\d\d:\d\d)\.$", r", \1 at \2.", raw)
            text = stop(upper_first(who.text(raw)))
            if text not in seen:
                seen.add(text)
                out.append({"t": "news", "text": text})
        rows = self.eng.conn.execute(
            "SELECT event_type, sim_time, payload_json FROM events WHERE seq > ? AND actor_id = ?"
            " AND event_type IN ('job_worked', 'job_ended', 'bunk_night_charged') ORDER BY seq",
            (before_seq, who.viewer),
        ).fetchall()
        for r in rows:
            p = safe(self.eng, json.loads(r["payload_json"]))
            if r["event_type"] == "job_worked":
                out.extend({**x, "at": r["sim_time"]} for x in self._shift_done(p, who))
            elif r["event_type"] == "bunk_night_charged":
                left = int(p.get("nights_after") or 0)
                if left <= 1:
                    out.append({"t": "need", "at": r["sim_time"], "text": (
                        "Your paid nights have run out. Your pod is locked until you pay." if left == 0
                        else "You have one paid night left on your bunk.")})
        for c in res.get("living_costs_taken") or []:
            d = str(c.get("description") or "")
            m = re.search(r"\((.+)\)", d)
            what = f" for {m.group(1)}" if m else ""
            what = re.sub(r"rations (\d+)", r"food (\1)", what)
            what = re.sub(r"water/power (\d+)", r"water and power (\1)", what).replace(", ", " and ", 1)
            out.append({"t": "money", "at": c.get("time"), "text": f"The day's living costs: {c['amount']} scrip{what}."})
        out.sort(key=lambda x: str(x.get("at") or self.engine_now()))
        return out

    def _shift_done(self, p: dict[str, Any], who: People) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for ev in p.get("shift_events") or []:
            text = who.text(ev.get("text"), spoken=True)
            if ev.get("noticed"):
                text += " " + who.text(ev["noticed"], spoken=True)
            out.append({"t": "act", "text": stop(text)})
        pay = int(p.get("pay") or 0)
        title = view.eng_job_title(self.eng, p.get("job_id")) or str(p.get("title") or "Work")
        text = f"{title}: done. You are paid {pay} scrip"
        base = int(p.get("base_pay") or pay)
        if pay > base:
            text += f", {pay - base} of it for skill"
        if p.get("meal_included"):
            text += ", and given a hot meal"
        out.append({"t": "money", "text": text + "."})
        sp = p.get("skill_progress")
        if isinstance(sp, dict):
            if sp.get("ranked_up"):
                out.append({"t": "learned", "text": f"{sp.get('skill_name')}: you are now a {sp.get('rank')}."})
            for k in ("better_than_last", "coworker_remark"):
                if sp.get(k):
                    out.append({"t": "act", "text": stop(who.text(sp[k], spoken=True))})
        if isinstance(p.get("reference_granted"), dict):
            out.append({"t": "learned", "text": stop(who.text(p["reference_granted"].get("note") or "You are given a written reference."))})
        return out

    # ---------- things that take a while ----------

    def _finish_activity(self) -> None:
        if not self.activity:
            return
        until = self.activity["until"]
        self.activity = None
        rows, self.held = self.held, []
        for r in rows:
            self._commit(r)
        self.set_now(max(until, self.engine_now()))

    def _end_rest(self, early: bool = False) -> None:
        rest, self.resting = self.resting, None
        if rest is None:
            return
        slept = rest["kind"] == "sleep"
        t = clock(self.engine_now())
        if early:
            self.write({"t": "act", "text": f"You {'get up' if slept else 'stop waiting'} at {t}."})
        else:
            self.write({"t": "act", "text": f"You wake at {t}." if slept else f"It is {t}."})
        self._slow()

    def _skip(self, to: str) -> None:
        if to == "end":
            if self.activity:
                self._finish_activity()
                return
            if self.resting:
                self._run_rest()
                return
            if (self.state.get("shift") or {}).get("here"):
                self._run_shift()
                return
            raise Refused("There is nothing to skip to the end of.")
        if self.activity:
            self._finish_activity()
            self.refresh()
        start = self.engine_now()
        call = self._next_call()
        shift = self.state.get("shift") or {}
        if to == "hour":
            target, reached = add_duration(start, hours=1), "An hour passes."
        elif to == "next":
            items = [d for d in self.state["due"] if d["kind"] in ("meet", "job", "promise") and d["at"] > start]
            if shift.get("ends_at"):
                target, reached = shift["ends_at"], "Your shift ends."
            elif not items:
                raise Refused("Nothing is arranged. Take a job or promise to meet someone, and it will show up under Due.")
            else:
                target = max(add_duration(items[0]["at"], minutes=-int(items[0].get("walk") or 0) - 5), add_duration(start, seconds=1))
                reached = f"Coming up: {items[0]['text']}, {items[0]['when']}."
                self.reminded.add(items[0]["id"])
                call = None
        elif to == "need":
            target = add_duration(start, seconds=SKIP_LIMIT_SECONDS)
            reached = "A whole day passes and nothing needs you."
            if shift.get("ends_at"):
                target, reached = min(target, shift["ends_at"]), "Your shift ends."
            elif self.resting:
                target, reached = min(target, self.resting["until"]), ""
        else:
            raise Refused("I do not know how to skip to that.")
        called = call if call and call[0] < target else None
        if called:
            target = max(called[0], add_duration(start, seconds=1))
        n0 = len(self.log)
        ok = self._advance(target, live=False)
        took = max(1, seconds_between(start, self.engine_now()) // 60)
        summary = f"You let {minutes(took)} go by. It is {clock(self.engine_now())}."
        quiet = len(self.log) == n0
        if ok and called:
            self._remind(called)
        if ok and reached and not called and (to != "hour" or quiet):
            summary += f" {reached}" if to != "hour" else " Nothing here needed you."
        self.write({"t": "skip", "text": summary})
        if self.resting and self.engine_now() >= self.resting["until"]:
            self._end_rest()

    def _run_rest(self) -> None:
        """Skip to the end of a wait. Sleep runs on past small noises; a wait stops for them."""
        rest = self.resting
        assert rest is not None
        for _ in range(40):
            ok = self._advance(rest["until"], live=False)
            if ok or self.gate:
                break
            if rest["kind"] != "sleep":
                self.resting = None
                self.write({"t": "skip", "text": f"You stop waiting at {clock(self.engine_now())}, because something happened."})
                return
        if self.gate:
            self.resting = None
            return
        self._end_rest()

    def _run_shift(self) -> None:
        shift = self.state["shift"]
        before = self.eng.log.last_seq()
        res = safe(self.eng, self.eng.job_work(shift["id"]))
        who = People(self.eng)
        self.set_now(self.engine_now())
        if res.get("paused"):
            told = self._what_happened(res, before)
            for b in res.get("beats") or []:
                told.insert(0, {"t": "act", "text": stop(who.text(b.get("text"), spoken=True))})
            self.write(*told)
            self.write({"t": "skip", "text": f"It is {clock(self.engine_now())}. {minutes(int(res.get('minutes_remaining') or 0))} of your shift left."})
        elif res.get("completed"):
            self.write(*self._what_happened(res, before))
        else:
            self.write({"t": "act", "text": plain(who.text(res.get("summary")))})

    # ---------- state for clients ----------

    def refresh(self) -> None:
        self.state = view.state(self.eng)
        here = {p["ref"] for p in self.state["people"]}
        if self.partner and self.partner not in here:
            self.partner, self.awaiting, self.leads = None, None, []

    def public(self) -> dict[str, Any]:
        """The full state message. While something plays out, the arrival is not revealed."""
        s = dict(self.state)
        running = not (self.paused or self.gate)
        doing = None
        if self.activity:
            before = self.activity["seen"]
            s = {**before, "time": self.now()}
            doing = {k: self.activity[k] for k in ("kind", "label", "from", "until")}
            doing["stop"] = False
            doing["next"] = ", then ".join(str(q.get("text") or q.get("said") or "what you chose") for q in self.queued)
            s["offers"] = []
            if self.activity["kind"] == "walk":
                s["people"], s["posted"], s["ships"] = [], [], []
                s["place"] = {**before["place"], "name": self.activity["label"], "about": "", "crowd": "", "exits": [],
                              "unstaffed": None, "moving": True}
        elif self.resting:
            doing = {**{k: self.resting[k] for k in ("kind", "label", "from", "until")}, "stop": True}
        s["time"] = self.now()
        s["clock"] = {"speed": self.speed, "paused": self.paused, "running": running and s["me"]["alive"],
                      "skip_ahead": bool(self.prefs.get("skip_ahead"))}
        s["doing"] = doing
        s["gate"] = self.gate
        s["pending"] = {k: v for k, v in self.pending.items() if not k.startswith("_")} if self.pending else None
        s["talk"] = self._talk_state() if not self.activity else None
        s["game"] = {"id": self.folder.name, "name": self.meta.get("name")}
        s["hints"] = self._hints(s)
        return s

    def _talk_state(self) -> dict[str, Any] | None:
        if not self.partner:
            return None
        p = next((x for x in self.state["people"] if x["ref"] == self.partner), None)
        if p is None:
            return None
        asks: list[dict[str, str]] = []
        names: set[str] = set()

        def add(label: str, topic: str) -> None:
            if label not in names and (self.partner or "", topic) not in self.asked:
                names.add(label)
                asks.append({"label": label, "topic": topic})

        for label, topic, _act in self.leads:
            add(label, topic)
        n_leads = len(asks)
        for label, topic, _act in voice.ASK_ALWAYS:
            add(label, topic)
        return {"ref": self.partner, "name": p["label"], "asks": asks[:14], "leads": n_leads,
                "question": (self.awaiting or {}).get("question")}

    def _hints(self, s: dict[str, Any]) -> list[dict[str, Any]]:
        """Two or three next steps for a newcomer, each gone once it has been done."""
        done = self.prefs.setdefault("done", [])
        out: list[dict[str, Any]] = []
        if self.activity or self.gate or not s["me"]["alive"]:
            return out
        if "talk" not in done and s["people"]:
            serving = next((p for p in s["people"] if p["doing"]), s["people"][-1])
            out.append({"text": f"Talk to {serving['label'][:1].lower() + serving['label'][1:] if not serving['met'] else serving['label']}",
                        "cmd": {"do": "talk", "ref": serving["ref"], "topic": "hello"}})
        if "job" not in done:
            job = next((o for o in s["offers"] if o["kind"] == "work" and o["ok"]), None)
            if job:
                out.append({"text": f"Earn {job['pay']} scrip: {job['title'][:1].lower() + job['title'][1:]}", "cmd": {"do": "offer", "key": job["key"]}})
        if "move" not in done and s["place"]["exits"]:
            e = s["place"]["exits"][0]
            out.append({"text": f"Walk to {e['name']}, {minutes(e['walk'] or 0)}", "cmd": {"do": "move", "place": e["id"]}})
        return out[:3]

    def _did(self, what: str) -> None:
        done = self.prefs.setdefault("done", [])
        if what not in done:
            done.append(what)
            self.save_meta()

    def save_meta(self) -> None:
        self.meta["time"] = self.engine_now()
        self.meta["place"] = self.state.get("place", {}).get("name")
        self.meta["money"] = self.state.get("me", {}).get("money")
        self.meta["played"] = time.time()
        tmp = self.folder / "meta.json.tmp"
        tmp.write_text(json.dumps(self.meta, ensure_ascii=False, indent=1), "utf-8")
        tmp.replace(self.folder / "meta.json")

    def moment(self) -> dict[str, Any]:
        """What was going on, for a feedback note."""
        log = [f"{clock(r['at'])} " + (f"{r['who']}: " if r.get("who") else "You: " if r["t"] == "you" else "") + str(r.get("name") or r["text"])
               for r in self.log[-12:]]
        return {"game": self.meta.get("name"), "save": self.folder.name, "time": self.now(), "place": self.state["place"]["name"],
                "log": log, "actions": self.recent}

    def close(self) -> None:
        self._finish_activity()
        self.save_meta()
        self.eng.close()

    # ---------- commands ----------

    def command(self, cmd: dict[str, Any]) -> dict[str, Any]:
        """Run one client command. Refusals are normal answers, not errors."""
        do = str(cmd.get("do") or "")
        fn = getattr(self, "do_" + do, None) if do.isidentifier() else None
        if fn is None:
            return {"ok": False, "reason": "I do not know that command."}
        self.recent = (self.recent + [json.dumps({k: v for k, v in cmd.items() if k != "said"}, ensure_ascii=False)[:200]])[-12:]
        free = do in ("clock", "skip", "stop", "prefs", "face")
        try:
            if not free:
                self.pump()
                if self.activity:
                    if do == "cancel":
                        self.queued = []
                        return {"ok": True}
                    self.queued = (self.queued + [dict(cmd)])[-6:]
                    return {"ok": True, "queued": True}
                if not self.state["me"]["alive"]:
                    raise Refused("This life is over. You can still read its history, or start another game.")
                if do not in ("confirm", "cancel", "say"):
                    self._drop_pending()
            before_notes = self._note_ids()
            out = fn(cmd) or {}
            if not free:
                self._learned_since(before_notes)
            self._new_work()
            self.refresh()
            if not self.activity:
                self.save_meta()
                self._run_queued()
            return {"ok": True, **out}
        except Refused as exc:
            self.refresh()
            return {"ok": False, "reason": str(exc), "choices": exc.choices}
        except RefusalError as exc:
            who = People(self.eng)
            msg = sanitize_error_for_viewer(self.eng.conn, who.viewer, str(exc), storyteller=False)
            self.refresh()
            return {"ok": False, "reason": self._afford(plain(who.text(msg))), "choices": []}

    def _afford(self, msg: str) -> str:
        """The engine's bare "Insufficient funds", said with the purse in view."""
        if msg.lower().startswith("insufficient funds"):
            return f"You cannot afford that. You have {self.state['me']['money']} scrip."
        return msg

    def _run_queued(self) -> None:
        """Do what the player asked for on the way, now that they are there."""
        while self.queued and not self.activity and not self.resting:
            cmd = self.queued.pop(0)
            if str(cmd.get("text") or "").strip().lower().rstrip(".!") in ("yes", "no", "ok", "y", "n") and not self.pending:
                continue
            rest, self.queued = self.queued, []  # so the command itself does not run the rest
            out = self.command(cmd)
            self.queued = rest
            if not out["ok"]:
                self.queued = []
                self.write({"t": "hint", "text": str(out["reason"])})

    def _note_ids(self) -> set[str]:
        return {str(k.get("fact")) + str(k.get("belief")) for k in known_facts_for_viewer(self.eng.conn, self.eng._player_id())}

    def _learned_since(self, before: set[str]) -> None:
        who = People(self.eng)
        told = False
        said = " ".join(str(x.get("text")) for x in (self.held or self.log[-8:]))
        for k in known_facts_for_viewer(self.eng.conn, who.viewer):
            if str(k.get("fact")) + str(k.get("belief")) in before:
                continue
            text = stop(upper_first(who.text(view.belief(self.eng, k.get("belief")))))
            if text in said:
                continue
            if str(k.get("source") or "").startswith("told_by") or re.match(r"^[A-Z][\w' -]{2,40} said ", text):
                told = True  # they have just heard it said; the journal has the full line
            else:
                self.write({"t": "learned", "text": text})
        if told:
            self.write({"t": "hint", "text": "Noted in your journal."})

    def _new_work(self) -> None:
        """Say so when a certificate, a skill or a reference opens a job that was closed."""
        now = {str(j["id"]): j for j in safe(self.eng, self.eng.job_list()).get("available") or [] if j.get("qualified", True)}
        every = {str(j["id"]) for j in self.eng.job_list().get("available") or []}
        if self._closed is not None:
            for jid in sorted(self._closed & set(now)):
                self.write({"t": "learned", "text": f"New work is open to you: {view.job_title(now[jid].get('title')).lower()}, {int(now[jid].get('pay') or 0)} scrip."})
        self._closed = every - set(now)

    def _drop_pending(self, *, tell: bool = True) -> None:
        p, self.pending = self.pending, None
        if p and tell:
            self.write({"t": "hint", "text": f"You leave it for now: {p['title'][:1].lower() + p['title'][1:].rstrip('?')}."})
        if p and p.get("_prop"):
            try:
                self.eng.decline(p["_prop"], by_player="changed my mind")
            except RefusalError:
                pass

    def _ask(
        self, title: str, *, yes: str, fn: Callable[[str], None], cost: int = 0, pay: int = 0, mins: int = 0,
        lines: list[list[str]] | None = None, warn: list[str] | None = None, prop: str | None = None,
    ) -> None:
        """Put one question to the player, with everything it will cost."""
        rows: list[list[str]] = []
        money = self.state["me"]["money"]
        if cost:
            rows.append(["Costs", f"{cost} scrip, leaving you {money - cost}"])
        if pay:
            rows.append(["Pays", f"{pay} scrip"])
        if mins:
            end = add_duration(self.engine_now(), minutes=mins)
            rows.append(["Takes", f"{minutes(mins)}, until {day_clock(end, self.engine_now())}"])
        self._drop_pending()
        self.pending = {"title": title, "lines": rows + (lines or []), "warn": warn or [], "yes": yes, "_fn": fn, "_prop": prop}

    def _risks(self, *, move: str | None = None, target: str) -> list[str]:
        who = People(self.eng)
        risks = commitments_at_risk(
            self.eng.conn, who.viewer, sim_time=self.engine_now(), action_kind="move" if move else "wait",
            target_place_id=move, target_time=target,
        )
        out: list[str] = []
        late = {d["id"]: d for d in self.state["due"] if d["kind"] in ("meet", "promise", "job")}
        for r in safe(self.eng, {"r": risks})["r"]:
            text = str(r.get("warning") or "")
            item = late.get(str(r.get("promise_id") or r.get("appointment_id") or r.get("job_id") or ""))
            if item and r.get("kind") != "shift":
                text = f"You would miss this: {item['text']}, {item['when']}."
                if text not in out:
                    out.append(text)
                continue
            if str(r.get("kind")).startswith("course"):
                text = f"You could still do {'a drill' if r['kind'] == 'course_drill' else 'the exam'} for {r.get('course_name')} today."
            if r.get("kind") == "shift" and move:
                left = minutes(int(r.get("minutes_remaining") or 0))
                part = int(r.get("partial_pay_if_leave_now") or 0)
                boss = who.label(r.get("employer")) if who.row(r.get("employer")) else str(r.get("employer") or "your employer")
                text = f"You still have {left} of your shift to work. If you leave now you are paid {part or 'nothing'}" + (
                    f" instead of {r.get('full_pay')}, and {boss} will not be pleased.")
            if text:
                out.append(plain(who.text(text)))
        return out

    # --- moving and waiting ---

    def do_move(self, cmd: dict[str, Any]) -> None:
        dest = str(cmd.get("place") or "")
        known = view.known_place_ids(self.eng)
        here = self.state["place"]["id"]
        if dest not in known:
            raise Refused("You do not know a place by that name.")
        if dest == here:
            raise Refused(f"You are already at {self.state['place']['name']}.")
        if self.state["place"]["aboard"]:
            raise Refused("You are aboard a ship. You can walk again when it docks.")
        line = view.place_line(self.eng, dest, here, self.engine_now())
        if not line["open"]:
            raise Refused(
                f"{line['name']} would be shut when you got there. Its hours: {line['hours'].lower()}."
                + (f" It opens {line['opens']}." if line.get("opens") else "")
            )
        target = add_duration(self.engine_now(), minutes=int(line["walk"] or 0))
        risks = self._risks(move=dest, target=target)
        if risks and not cmd.get("sure"):
            self._ask(f"Leave for {line['name']}?", yes="Leave", fn=lambda _s: self._walk(dest, line), mins=int(line["walk"] or 0), warn=risks)
            return
        self._walk(dest, line)

    def _walk(self, dest: str, line: dict[str, Any]) -> None:
        before = self.engine_now()
        seen = self.public()
        res = safe(self.eng, self.eng.move(dest))
        who = People(self.eng)
        self.resting = None
        self.partner, self.awaiting, self.leads = None, None, []
        self._did("move")
        for left in res.get("shift_left_early") or []:
            pay = int(left.get("partial_pay") or 0)
            self.write({"t": "money" if pay else "act", "text": f"You walk off the shift. You are paid {pay} scrip for the hours you did."
                        if pay else "You walk off the shift. You are paid nothing for it."}, at=before)
        new = view.state(self.eng)
        pl = new["place"]
        first = dest not in self.meta.setdefault("been", [])
        lines: list[dict[str, Any]] = [{"t": "place", "name": pl["name"], "text": ""}]
        if first:
            self.meta["been"].append(dest)
            lines.append({"t": "act", "text": pl["about"]})
        if pl["crowd"]:
            lines.append({"t": "act", "text": pl["crowd"]})
        if new["people"]:
            names = [p["name"] or p["label"][:1].lower() + p["label"][1:] for p in new["people"]]
            tail = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
            lines.append({"t": "act", "text": f"{upper_first(tail)} {'is' if len(names) == 1 else 'are'} here."})
        elif pl.get("unstaffed"):
            lines.append({"t": "act", "text": pl["unstaffed"]})
        if res.get("friend_visit"):
            lines.append({"t": "event", "text": who.text(res["friend_visit"].get("note"))})
        for n in new["posted"]:
            if n["text"] not in self.meta.setdefault("read", []):
                self.meta["read"].append(n["text"])
                lines.append({"t": "event", "text": n["text"]})
        self._play_out(f"Walking to {line['name']}", before, "walk", lines, seen)

    def _play_out(self, label: str, before: str, kind: str, lines: list[dict[str, Any]], seen: dict[str, Any]) -> None:
        """Show `lines` now, or once the player's clock reaches the moment they happen."""
        after = self.engine_now()
        if seconds_between(before, after) > AT_ONCE_SECONDS and not self.prefs.get("skip_ahead"):
            self.set_now(before)
            self.activity = {"kind": kind, "label": label, "from": before, "until": after, "seen": seen}
        else:
            self.set_now(after)
        self.write(*lines)

    def do_wait(self, cmd: dict[str, Any]) -> None:
        spec = str(cmd.get("for") or cmd.get("until") or "").strip()
        now = self.engine_now()
        shift = self.state.get("shift") or {}
        if spec in ("shift", "shift end") and shift.get("ends_at"):
            target = shift["ends_at"]
        else:
            if cmd.get("until") and not spec.lower().startswith(("until", "tomorrow", "tonight")):
                spec = "until " + spec
            try:
                target = add_duration(now, seconds=parse_duration_seconds(spec, now_iso=now))
            except ValueError as exc:
                raise Refused("I need a length or a time, such as 30 minutes or until 18:00.") from exc
        if target <= now:
            raise Refused("That time has already passed.")
        self._rest("wait", target, sure=bool(cmd.get("sure")))

    def do_sleep(self, cmd: dict[str, Any]) -> None:
        bunk = self.state["me"]["bunk"]
        if self.state.get("shift"):
            raise Refused("You are in the middle of a shift.")
        if not bunk["here"] and not self.state["place"]["aboard"]:
            raise Refused(
                f"Your bunk is {bunk['unit']} at {bunk['place']}.",
                [{"text": f"Walk to {bunk['place']}", "cmd": {"do": "move", "place": bunk["place_id"]}}] if bunk["place_id"] else [],
            )
        if bunk["here"] and bunk["locked"]:
            raise Refused("Your pod is locked because no nights are paid. Pay for a night first.")
        now = self.engine_now()
        until = str(cmd.get("until") or "06:30")
        try:
            target = add_duration(now, seconds=parse_duration_seconds(until if until.startswith("tomorrow") else "until " + until, now_iso=now))
        except ValueError as exc:
            raise Refused("I need a time to wake, such as 06:30.") from exc
        self._rest("sleep", target, sure=bool(cmd.get("sure")))

    def _rest(self, kind: str, target: str, *, sure: bool) -> None:
        now = self.engine_now()
        secs = seconds_between(now, target)
        if secs > 90 * 86400:
            raise Refused("That is too long to wait in one go. Try a few weeks at most.")
        end = day_clock(target, now)

        def start(_said: str) -> None:
            t0 = self.engine_now()
            self.resting = {"kind": kind, "label": "Asleep" if kind == "sleep" else "Waiting", "from": t0, "until": target}
            self.write({"t": "act", "text": "You pull the pod shut and sleep." if kind == "sleep" else f"You settle in to wait until {end}."})
            if self.prefs.get("skip_ahead"):
                self._run_rest()

        risks = [] if self.state.get("shift") and kind == "wait" else self._risks(target=target)
        if not sure and (secs > CONFIRM_WAIT_SECONDS or risks):
            verb = "Sleep" if kind == "sleep" else "Wait"
            self._ask(f"{verb} until {end}?", yes=verb, fn=start, mins=secs // 60, warn=risks)
        else:
            start("")

    def do_stop(self, cmd: dict[str, Any]) -> None:
        self.pump()
        if self.resting:
            self._end_rest(early=True)
        elif self.activity:
            raise Refused("You are already on your way.")
        else:
            raise Refused("You are not waiting for anything.")

    def do_let_pass(self, cmd: dict[str, Any]) -> None:
        """Let a decision go by without answering it."""
        if not self.gate:
            raise Refused("Nothing is waiting for your answer.")
        self.write({"t": "act", "text": "You let it go by."})
        self.gate = None
        self._advance(add_duration(self.engine_now(), seconds=60), live=False, through=True)

    def do_clock(self, cmd: dict[str, Any]) -> None:
        self._rebase()
        if "speed" in cmd:
            sp = cmd["speed"]
            if sp not in SPEEDS:
                raise Refused("The clock runs at 1, 10 or 60 times.")
            self.speed, self.paused = int(sp), False
        if "paused" in cmd:
            self.paused = bool(cmd["paused"])
        self.mono0 = self.mono()

    def do_prefs(self, cmd: dict[str, Any]) -> None:
        if "skip_ahead" in cmd:
            self.prefs["skip_ahead"] = bool(cmd["skip_ahead"])
            self.save_meta()
            if self.prefs["skip_ahead"] and (self.activity or self.resting):
                self._skip("end")

    def do_skip(self, cmd: dict[str, Any]) -> None:
        self._drop_pending()
        if self.gate:
            raise Refused("Something needs your answer first.")
        self._rebase()
        if not self.activity:
            self.pump()
            self.refresh()
        before = self._note_ids()
        self._skip(str(cmd.get("to") or "end"))
        self._learned_since(before)

    # --- talking ---

    def _present(self, ref: Any) -> dict[str, Any]:
        p = next((x for x in self.state["people"] if x["ref"] == str(ref or "")), None)
        if p is None:
            who = People(self.eng)
            if who.is_met(ref):
                raise Refused(f"{who.label(ref)} is not here.")
            raise Refused("There is nobody like that here.")
        return p

    def do_face(self, cmd: dict[str, Any]) -> None:
        """Turn to someone, or away. Takes no time and says nothing."""
        ref = cmd.get("ref")
        if not ref:
            self.partner, self.awaiting, self.leads = None, None, []
            return
        if self.activity:
            raise Refused("You are on the move.")
        p = self._present(ref)
        if self.partner != p["ref"]:
            self.partner, self.awaiting, self.leads = p["ref"], None, []

    def do_talk(self, cmd: dict[str, Any]) -> None:
        p = self._present(cmd.get("ref") or self.partner)
        ref = p["ref"]
        topic = " ".join(str(cmd.get("topic") or "").split())[:400]
        act = str(cmd.get("act") or "") or None
        was_met = p["met"]
        if self.partner != ref:
            self.partner, self.awaiting, self.leads = ref, None, []
        if self.awaiting and self.awaiting["ref"] == ref and topic and not cmd.get("chip"):
            ans, self.awaiting = self.awaiting, None
            self.write({"t": "you", "text": topic, "to": p["label"]})
            self.eng.answer_person_question(ref, text=topic[:300], request_id=ans.get("request"))
            who = People(self.eng)
            self.write({"t": "act", "text": f"{upper_first(who.first(ref))} takes that in, and will remember it."})
            self.set_now(self.engine_now())
            return
        self.write({"t": "you", "text": topic or "Hello.", "to": p["label"]})
        res = safe(self.eng, self.eng.talk(ref, topic=voice.heard(topic) if topic and not act else topic or "hello", act=act))
        self.set_now(self.engine_now())
        who = People(self.eng)
        lines = voice.talk_lines(res, who, was_met=was_met, said=topic)
        lines = [x for x in lines if x["t"] != "learned"]
        for x in lines:
            if x.get("place") and x["place"] not in view.known_place_ids(self.eng):
                x.pop("place")
        if voice.heard(topic) == voice.ASK_ALWAYS[0][1]:
            going = [o for o in self.state["offers"] if o["kind"] == "work" and o["ok"]]
            if going:
                lines.append({"t": "hint", "text": "Work you could start here: " + "; ".join(
                    f"{o['title'][:1].lower() + o['title'][1:]}, {o['pay']} scrip" for o in going[:3]) + "."})
        # an unanswered favour is asked once, not after every sentence
        heard_before = {(r.get("ref"), r["text"]) for r in self.log[-80:] if r["t"] == "say"}
        kept = [x for x in lines if x["t"] != "say" or (ref, x["text"]) not in heard_before]
        if any(x["t"] in ("say", "act") for x in kept):
            lines = kept
        self.write(*lines)
        for n in res.get("notices") or []:
            self.write({"t": "event", "text": stop(who.text(n.get("text")))})
        self._did("talk")
        self.asked.add((ref, topic))
        spoken = " ".join(str(x["text"]) for x in lines if x["t"] in ("say", "act"))
        if topic:
            try:
                self.eng.record(with_person=ref, player_said=topic, npc_said=voice.spoken_reply(lines), act=act or "", subject=topic[:100])
            except RefusalError:
                pass  # they left mid-sentence; the talk itself is already recorded
        known = view.known_place_ids(self.eng)
        places = [str(r["name"]) for r in self.eng.conn.execute("SELECT id, name FROM places").fetchall()
                  if str(r["id"]) in known and str(r["id"]) != self.state["place"]["id"]]
        ships = [str(r["name"]) for r in self.eng.conn.execute("SELECT name FROM ships").fetchall()]
        fresh = voice.leads_from(spoken, who, places, ships, ref)
        rather = [voice.LABEL_ASKS[x] + ("ask",) for x in (res.get("direction") or {}).get("rather_talk_about") or [] if x in voice.LABEL_ASKS]
        self.leads = (fresh + self.leads + rather)[:8]
        beat = res.get("refusal_beat") or {}
        rq = res.get("request") or {}
        question = beat.get("question") or (rq.get("ask_player") if rq.get("status") in ("raised", "open") else None)
        self.awaiting = {"ref": ref, "question": str(question), "request": beat.get("request_id") or rq.get("id")} if question else None

    def do_tell(self, cmd: dict[str, Any]) -> None:
        p = self._present(cmd.get("ref") or self.partner)
        note = next((n for n in self.state["notes"] if n["id"] == str(cmd.get("note") or "")), None)
        if note is None:
            raise Refused("You do not know that.")
        prop = self.eng.propose_tell(p["ref"], fact_id=note["id"], reveal_source=bool(cmd.get("source")))
        self._from_prop(prop, title=f"Tell {p['label'][:1].lower() + p['label'][1:] if not p['met'] else p['label']} this?",
                        yes="Tell them", lines=[["You say", note["text"]]], warn=["You cannot take it back once it is said."])

    # --- offers and proposals ---

    def _from_prop(self, prop: dict[str, Any], *, title: str, yes: str, lines: list[list[str]] | None = None,
                   warn: list[str] | None = None, pay: int = 0, label: str | None = None, said: str = "") -> None:
        """Turn an engine proposal into one confirmation, or carry it out if it is free, short and harmless."""
        prop = safe(self.eng, prop)
        pid = str(prop["proposal_id"])
        cost = prop.get("cost") or {}
        mins = int(cost.get("minutes") or 0)
        who = People(self.eng)

        def go(words: str) -> None:
            self._confirm(pid, words, label or title.rstrip("?"))

        if prop.get("free_short_undoable"):
            go("yes")
            return
        notes = list(warn or [])
        if prop.get("notice") and "commits" not in str(prop["notice"]):
            notes.append(plain(who.text(prop["notice"])))
        self._ask(title, yes=yes, fn=go, cost=int(cost.get("money") or 0), pay=pay, mins=mins, lines=lines, warn=notes, prop=pid)

    def _confirm(self, pid: str, words: str, label: str) -> None:
        before, seq = self.engine_now(), self.eng.log.last_seq()
        seen = self.public()
        res = safe(self.eng, self.eng.confirm(pid, by_player=words or "yes"))
        self._result(res.get("result") or {}, label, before, seq, seen)

    def _result(self, r: dict[str, Any], label: str, before: str, seq: int, seen: dict[str, Any]) -> None:
        """Say what a finished action did."""
        who = People(self.eng)
        lines: list[dict[str, Any]] = []
        kind = str(r.get("kind") or "")
        if r.get("job_id") and kind == "shift":
            self._did("job")
            self.refresh()
            sh = self.state.get("shift") or {}
            self.write({"t": "act", "text": f"You start work. The shift ends at {clock(sh.get('ends_at'))}."})
            if self.prefs.get("skip_ahead") and sh.get("here"):
                self._run_shift()
            return
        if r.get("job_id") and kind == "delivery":
            self._did("job")
            self.refresh()
            job = next((j for j in self.state["jobs"] if j["id"] == r["job_id"]), {})
            lines.append({"t": "act", "text": f"The parcel is yours to carry to {job.get('to')}, {minutes(job.get('walk') or 0)} away."
                          + (f" It is due {'at ' if job['due'][:1].isdigit() else ''}{job['due']}." if job.get("due") else "")})
        elif r.get("promise_id") and label.startswith("Promise"):
            lines.append({"t": "act", "text": "You give your word."})
        else:
            for key in ("narration", "description", "says", "text", "outcome", "summary", "reaction"):
                v = r.get(key)
                if isinstance(v, str) and v.strip() and v.strip() not in ("done", "ok", "succeeded"):
                    body, spoken = voice.speech(who.text(v, spoken=True))
                    body = re.sub(rf"^{re.escape(label)}\s*\(\d+\w*\)\.?\s*", "", plain(body))
                    if body.startswith("Learned: "):
                        lines.append({"t": "learned", "text": body[9:]})
                        continue
                    if body and not any(body in x["text"] for x in lines):
                        lines.append({"t": "act", "text": body})
            meal = r.get("meal")
            if isinstance(meal, str) and meal:
                lines.append({"t": "act", "text": plain(who.text(meal))})
        lines.extend(x for x in self._what_happened(r, seq) if x["t"] != "news" or x["text"] not in [y["text"] for y in lines])
        if not lines:
            lines.append({"t": "act", "text": f"Done: {label[:1].lower() + label[1:]}."})
        self._play_out(label, before, "do", lines, seen)

    def do_offer(self, cmd: dict[str, Any]) -> None:
        """Take up something listed in this room."""
        key = str(cmd.get("key") or "")
        o = next((x for x in self.state["offers"] if x["key"] == key), None)
        if o is None:
            raise Refused("That is not on offer here any more.")
        if not o["ok"]:
            raise Refused(o["why"] or "You cannot do that yet.")
        a = key.split("|")
        e = self.eng
        title, pay = o["title"], o["pay"]
        with_p = next((p for p in self.state["people"] if p["ref"] == o.get("with")), None)
        name = (with_p["label"] if with_p["met"] else with_p["label"][:1].lower() + with_p["label"][1:]) if with_p else ""
        if a[0] == "deed":
            self.do_deed({"kind": a[1]})
        elif a[0] == "job":
            self._job_offer(o, a[2])
        elif a[0] == "pay":
            opts = {a[i]: a[i + 1] for i in range(3, len(a) - 1) if a[i].startswith("--")}
            if o["kind"] == "lodging":
                n = max(1, min(30, int(cmd.get("nights") or 1)))
                self._from_prop(e.propose_pay(a[1], o["cost"] * n, reason=f"{n} bunk night" + ("s" if n > 1 else ""), nights=n),
                                title=f"Pay for {n} night" + ("s" if n > 1 else "") + "?", yes=f"Pay {o['cost'] * n} scrip",
                                lines=[["Bunk", f"{self.state['me']['bunk']['unit']}, {self.state['me']['bunk']['nights'] + n} nights paid after this"]])
            else:
                self._from_prop(e.propose_pay(a[1], int(a[2]), reason=opts.get("--for", title)), title=f"{buying(title)}?", yes=f"Pay {o['cost']} scrip", label=("Having" + buying(title)[3:]) if o["kind"] == "food" and buying(title).startswith("Buy") else title)
        elif a[0] == "request":
            self._from_prop(e.propose_request_do(a[2]), title=f"{title}?", yes="Do it", pay=pay, lines=[["For", name]] if name else None)
        elif a[0] == "act":
            self._from_prop(e.propose_act(a[1]), title=f"{title}?", yes="Do it")
        elif a[0] == "attempt":
            self._from_prop(e.propose_attempt(text=a[2], acts=json.loads("|".join(a[4:]))), title=f"{title}?", yes="Do it")
        elif a[0] == "course" and a[1] == "enroll":
            self._from_prop(e.propose_course_enroll(a[2]), title=f"Enrol: {title}?", yes=f"Pay {o['cost']} scrip", lines=[["You get", o["note"]]])
        elif a[0] == "course" and a[1] == "exam":
            self._from_prop(e.propose_course_exam(a[2]), title=f"{title}?", yes="Sit the exam", warn=["You can fail. A retake costs more."])
        elif a[0] == "course":
            self._direct(title, lambda: e.course_drill(a[2]), mins=o["mins"] or 240, yes="Start the drill")
        elif a[0] == "apprentice" and a[1] == "ask":
            self._from_prop(e.propose_apprentice_ask(a[2], a[4], fee=int(a[6]) if len(a) > 6 else None),
                            title=f"Ask {name or 'them'} to teach you?", yes=f"Offer {o['cost']} scrip", lines=[["Trade", title.replace("Apprenticeship in ", "")]])
        elif a[0] == "apprentice":
            self._direct(title, lambda: e.apprentice_train(engine_id(a[2], People(e))), mins=o["mins"] or 180, yes="Start the lesson")
        elif a[0] == "board":
            self._direct(title, lambda: e.claim_board_item(a[2]), cost=o["cost"], yes=f"Pay {o['cost']} scrip" if o["cost"] else "Take it")
        elif a[0] == "salvage":
            self._salvage(o, a, title, pay)
        else:
            raise Refused("That is not something you can do from here.")

    def _job_offer(self, o: dict[str, Any], job_id: str) -> None:
        prop = self.eng.propose_job_take(job_id)
        lines: list[list[str]] = []
        warn: list[str] = []
        if o["kind"] == "ship":
            lines.append(["Away for", minutes(o["mins"] or 0)])
            warn.append("You will be aboard for the whole voyage. You are paid only when the ship comes back.")
        elif o.get("due"):
            lines.append(["Due", o["due"]])
        else:
            if o.get("meal"):
                lines.append(["Also", "a hot meal"])
            warn.append("You can leave early and be paid for whole hours worked." if o.get("partial")
                        else "Leave early and you are paid nothing.")
        prop = safe(self.eng, prop)
        due = o.get("due")
        if due:
            prop = {**prop, "cost": {**(prop.get("cost") or {}), "minutes": 0}}
        if o["kind"] == "ship":
            prop = {**prop, "cost": {**(prop.get("cost") or {}), "minutes": 0}}
        self._from_prop(prop, title=f"{o['title']}?", yes="Take the job", pay=o["pay"], lines=lines, warn=warn, label=o["title"])

    def _direct(self, title: str, run: Callable[[], dict[str, Any]], *, mins: int = 0, cost: int = 0, yes: str = "Do it",
                warn: list[str] | None = None, lines: list[list[str]] | None = None, pay: int = 0) -> None:
        """Confirm an engine command that would act at once."""

        def go(_said: str) -> None:
            before, seq = self.engine_now(), self.eng.log.last_seq()
            seen = self.public()
            res = safe(self.eng, run())
            if res.get("proposal_id") and res.get("status") == "pending":
                self._confirm(str(res["proposal_id"]), "yes", title)
                return
            self._result(res, title, before, seq, seen)

        self._ask(f"{title}?", yes=yes, fn=go, mins=mins, cost=cost, warn=warn, lines=lines, pay=pay)

    def _salvage(self, o: dict[str, Any], a: list[str], title: str, pay: int) -> None:
        e, verb = self.eng, a[1]
        mode = a[a.index("--mode") + 1] if "--mode" in a else "careful"
        if verb in ("filing", "inspect"):
            before, seq, seen = self.engine_now(), e.log.last_seq(), self.public()
            res = safe(e, e.salvage_inspect_filing(a[2]) if verb == "filing" else e.salvage_inspect_compartment(a[2]))
            self._result(res, title, before, seq, seen)
            return
        prop = {
            "strip": lambda: e.propose_salvage_strip(a[2], mode=mode),
            "ticket": lambda: e.propose_salvage_ticket(a[2]),
            "launch": lambda: e.propose_salvage_launch(a[2]),
            "work": lambda: e.propose_salvage_work(a[2], mode=mode),
            "decide": lambda: e.propose_salvage_decide(a[2], a[3]),
            "return": lambda: e.propose_salvage_return(),
        }.get(verb)
        if prop is None:
            raise Refused("That is not something you can do from here.")
        self._from_prop(prop(), title=f"{title}?", yes="Do it", pay=pay, lines=[["Note", o["note"]]] if o["note"] else None)

    def do_confirm(self, cmd: dict[str, Any]) -> None:
        if not self.pending:
            raise Refused("There is nothing to agree to.")
        p, self.pending = self.pending, None
        p["_fn"](str(cmd.get("said") or "yes"))

    def do_cancel(self, cmd: dict[str, Any]) -> None:
        self._drop_pending(tell=False)

    # --- acts nobody wrote a scene for ---

    def sore(self, ref: str) -> bool:
        """Whether this person has something against the player that an apology is for."""
        row = People(self.eng).row(ref)
        return bool(row is not None and deeds.grievance(self.eng.conn, str(row["id"]), self.eng._player_id()))

    def do_deed(self, cmd: dict[str, Any]) -> None:
        kind = str(cmd.get("kind") or "odd")
        ref = str(cmd.get("ref") or "")
        if ref:
            self._present(ref)
        place = str(cmd.get("place") or "")
        if place and place not in view.known_place_ids(self.eng):
            raise Refused("You do not know a place by that name.")
        prop = safe(self.eng, self.eng.propose_deed(deed={
            "kind": kind, "person": ref, "place": place, **{k: str(cmd.get(k) or "") for k in ("verb", "thing", "phrase", "weapon", "said")}}))
        pid = str(prop["proposal_id"])

        def go(_words: str) -> None:
            before, seq, seen = self.engine_now(), self.eng.log.last_seq(), self.public()
            res = safe(self.eng, self.eng.confirm(pid, by_player="yes")).get("result") or {}
            self._after_deed(res, ref, before, seq, seen)

        if prop.get("free_short_undoable"):
            go("yes")
            return
        who = People(self.eng)
        title = upper_first(re.sub(r"^You ", "", who.text(prop["summary"])))
        if kind == "sneak":
            title = f"Sneak into {view.place_name(self.eng, place)}"
        elif kind == "refuse_pay":
            title = "Refuse to pay"
        elif kind == "steal" and ref and not cmd.get("thing"):
            title = f"Pick {who.label(ref)}\u2019s pocket"
        elif kind == "steal":
            title = "Steal the " + re.sub(r"^(?:the|an?|some) ", "", str(cmd.get("thing") or ""))
        self._ask(f"{title}?", yes="Do it", fn=go, mins=int((prop.get("cost") or {}).get("minutes") or 0),
                  warn=[plain(who.text(x)) for x in prop.get("stakes") or []], prop=pid)

    def _after_deed(self, res: dict[str, Any], ref: str, before: str, seq: int, seen: dict[str, Any]) -> None:
        who = People(self.eng)
        lines: list[dict[str, Any]] = []
        for x in res.get("lines") or []:
            text = str(x.get("text") or "")
            if x.get("t") == "said":
                body, spoken = voice.speech(who.text(text, spoken=True))
                lines.append({"t": "say", "ref": x["ref"], "who": upper_first(who.first(x["ref"])), "text": body} if spoken else {"t": "act", "text": stop(body)})
            else:
                lines.append({"t": str(x.get("t") or "act"), "text": stop(upper_first(who.text(text)))})
        moved = res.get("moved")
        if moved:
            self.resting = None
            self.partner, self.awaiting, self.leads = None, None, []
            new = view.state(self.eng)["place"]
            lines += [{"t": "place", "name": new["name"], "text": ""}, {"t": "act", "text": new["crowd"]}]
        elif ref:
            self.partner = ref
            self.awaiting = None
        lines += [x for x in self._what_happened({}, seq) if x["t"] != "news"]
        self._did("deed")
        self._play_out("Doing it", before, "walk" if moved else "do", [x for x in lines if x["text"] or x["t"] == "place"], seen)

    # --- commitments ---

    def do_quit(self, cmd: dict[str, Any]) -> None:
        jid = str(cmd.get("job") or "")
        job = next((j for j in self.state["jobs"] if j["id"] == jid or not jid), None)
        if job is None:
            raise Refused("You have no job to give up.")
        sh = self.state.get("shift") or {}
        warn = []
        if sh.get("id") == job["id"]:
            warn.append(f"You have {minutes(sh['left'])} left. You will be paid {sh['leave_pay'] or 'nothing'} instead of {sh['pay']}.")
        self._direct(f"Give up {job['title'][:1].lower() + job['title'][1:]}", lambda: self.eng.job_quit(job["id"]), yes="Give it up", warn=warn)

    def do_deliver(self, cmd: dict[str, Any]) -> None:
        here = self.state["place"]["id"]
        job = next((j for j in self.state["jobs"] if j["kind"] == "delivery" and j["to_id"] == here), None)
        if job is None:
            raise Refused("You have nothing to deliver here.")
        before, seq, seen = self.engine_now(), self.eng.log.last_seq(), self.public()
        res = safe(self.eng, self.eng.job_work(job["id"]))
        self._result({"summary": f"You hand over the parcel and are paid {int(res.get('pay') or 0)} scrip."}, "Delivery", before, seq, seen)

    def do_promise(self, cmd: dict[str, Any]) -> None:
        p = self._present(cmd.get("ref") or self.partner)
        text = " ".join(str(cmd.get("text") or "").split())[:200]
        if not text:
            raise Refused("Say what you are promising.")
        due = str(cmd.get("due") or "").strip() or None
        prop = self.eng.propose_promise_add(to_person=p["ref"], text=text, due=due)
        self._from_prop(prop, title=f"Promise {p['label'] if p['met'] else p['label'][:1].lower() + p['label'][1:]} this?", yes="Promise",
                        lines=[["Your word", text]] + ([["By", due]] if due else []), warn=["People remember a broken promise."])

    def do_promise_end(self, cmd: dict[str, Any]) -> None:
        pid, how = str(cmd.get("id") or ""), str(cmd.get("as") or "")
        if how not in ("kept", "broken"):
            raise Refused("A promise is either kept or broken.")
        self._direct("Mark this promise kept" if how == "kept" else "Break this promise", lambda: self.eng.resolve_promise(pid, status=how),
                     yes="It is kept" if how == "kept" else "Break it", warn=[] if how == "kept" else ["They will trust you less."])

    def do_sign(self, cmd: dict[str, Any]) -> None:
        cid = str(cmd.get("id") or "")
        c = next((x for x in view.promises_view(self.eng)["contracts"] if x["id"] == cid), None)
        if c is None:
            raise Refused("You have no such contract.")
        self._direct(f"Sign: {c['title']}", lambda: self.eng.contract_sign(cid), yes="Sign",
                     lines=[["Amount", f"{c['amount']} scrip"], ["Terms", c["terms"] or "None written"]], warn=["A signed contract binds you."])

    def do_pay(self, cmd: dict[str, Any]) -> None:
        p = self._present(cmd.get("ref") or self.partner)
        try:
            amount = int(cmd.get("amount") or 0)
        except (TypeError, ValueError):
            amount = 0
        if amount <= 0:
            raise Refused("Say how much, in whole scrip.")
        why = " ".join(str(cmd.get("for") or "a gift").split())[:120]
        prop = self.eng.propose_pay(p["ref"], amount, reason=why)
        self._from_prop(prop, title=f"Give {p['label'] if p['met'] else p['label'][:1].lower() + p['label'][1:]} {amount} scrip?", yes=f"Pay {amount} scrip", lines=[["For", why]])

    def do_heir(self, cmd: dict[str, Any]) -> None:
        who = People(self.eng)
        ref = str(cmd.get("ref") or "")
        if not who.is_met(ref):
            raise Refused("You can only name someone you know.")
        self._from_prop(self.eng.propose_heir_name(ref), title=f"Name {who.label(ref)} as your heir?", yes="Name them",
                        lines=[["Means", "They inherit what you own if you die."]])

    def do_refuse(self, cmd: dict[str, Any]) -> None:
        """Say no to something a person asked of you."""
        rid = str(cmd.get("id") or "")
        before, seq, seen = self.engine_now(), self.eng.log.last_seq(), self.public()
        res = safe(self.eng, self.eng.resolve_request_direct(rid, status="refused"))
        self.awaiting = None
        self._result(res, "Say no", before, seq, seen)

    def do_life(self, cmd: dict[str, Any]) -> None:
        self._from_prop(self.eng.propose_life_choice(str(cmd.get("turn") or ""), str(cmd.get("choice") or "")), title="Step in?", yes="Step in")

    def do_look(self, cmd: dict[str, Any]) -> None:
        pl = self.state["place"]
        lines = [{"t": "place", "name": pl["name"], "text": ""}, {"t": "act", "text": pl["about"]}, {"t": "act", "text": pl["crowd"]}]
        lines += [{"t": "event", "text": n["text"]} for n in self.state["posted"]]
        self.write(*lines)

    # --- typed words ---

    def do_say(self, cmd: dict[str, Any]) -> dict[str, Any] | None:
        from methuselah.play import parser

        text = " ".join(str(cmd.get("text") or "").split())[:400]
        if not text:
            raise Refused("Type what you want to do.")
        options, self.options = self.options, []
        got = parser.pick(text, options) or parser.parse(text, self)
        if got.get("fail"):
            self.options = [c for c in got.get("choices") or [] if c.get("cmd")]
            raise Refused(got["fail"], got.get("choices"))
        if got.get("open"):
            return {"open": got["open"]}
        inner = dict(got["cmd"])
        inner["said"] = text
        if inner["do"] not in ("confirm", "cancel"):
            self._drop_pending()
        fn = getattr(self, "do_" + inner["do"])
        return fn(inner)
