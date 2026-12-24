"""Core deterministic simulation engine for the Ceres living station.

Rules enforced:
- Whole-scrip integer money; every transfer goes through `_transfer()` with
  exact conservation: sum(internal cash) == initial_money + money_in - money_out.
- Whole-unit goods; no stock ever goes negative.
- Fixed canonical clock boundaries so advancing in one step or uneven small
  steps executes the exact same ticks and RNG draws.
- Routine shifts/meals/rent update state and aggregates only; notable changes
  emit events.
- Stdlib only; no imports from the campaign engine; no model calls.
"""

from __future__ import annotations

import json
import random
import statistics
import time
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .content import ContentBundle, load_content
from .models import Employer, Good, Loan, Person, Place, Routine, Ship
from .names import generate_age, generate_ambition, generate_name

OFF_STATION = "off-station"
DEFAULT_START = "2260-08-14T00:00:00+00:00"
EVENT_HISTORY_LIMIT = 5000
MAX_CHOICES_PER_PERSON = 12
MINUTES_PER_DAY = 1440

RENT_BY_PLACE = {
    "old-company-decks-3": 18,
    "old-company-decks-1": 16,
    "inner-rings-commons": 14,
    "middle-rings-plaza": 29,
    "outer-rings-terrace": 80,
}

HOUSING_LADDER = (
    "old-company-decks-3",
    "inner-rings-commons",
    "middle-rings-plaza",
    "outer-rings-terrace",
)

# Written resident public job -> employer id mapping
WRITTEN_JOB_EMPLOYER = {
    "adaeze-rao": "occator-refinery",
    "amara-ndiaye": "amara-couriers",
    "captain-oyelaran": "shipping-lines",
    "chidi-okonkwo": "hiring-hall",
    "daria-osei": "shipping-lines",
    "emeka-sorensen": "emeka-bots",
    "farid-mensah": "claims-exchange",
    "harun-taleb": "shipping-lines",
    "helena-kwame": "shipping-lines",
    "ibrahim-soro": "shipping-lines",
    "ines-barrow": "shipping-lines",
    "ishaan-okafor": "ishaan-air-plant",
    "kofi-venkataraman": "ceres-council",
    "mariam-abebe": "shipping-lines",
    "meera-bhatt": "port-office",
    "mirembe-castellanos": "civic-registry",
    "naomi-keller": "claims-exchange",
    "noor-rahman": "shipping-lines",
    "petra-solis": "repair-yard",
    "ravi-deshmukh": "claims-exchange",
    "sanaa-haddad": "salvage-second-thought",
    "sunniva-achebe": "clinic-spinning-ward",
    "teo": "shipping-lines",
    "tomas-vermeer": "port-office",
    "tunde-bhatt": "hiring-hall",
    "wanjiru-lindqvist": "wanjiru-counter",
}

WRITTEN_AMBITIONS = {
    "tunde-bhatt": "save-for-berth",
    "emeka-sorensen": "buy-bot",
    "leocadia-nwosu": "steady-living",
    "dov-amadi": "pay-off-debt",
    "jorgen-maki": "steady-living",
    "sunniva-achebe": "learn-trade",
    "ishaan-okafor": "move-up-ring",
    "ravi-deshmukh": "learn-trade",
    "noor-rahman": "save-for-berth",
    "teo": "save-for-berth",
    "amara-ndiaye": "move-up-ring",
}

SKILL_EMPLOYER = {
    "galley-craft": "wanjiru-counter",
    "cargo-handling": "hiring-hall",
    "zero-g-rigging": "shipping-lines",
    "hull-and-seals": "repair-yard",
    "vacuum-operations": "repair-yard",
    "life-support": "ishaan-air-plant",
    "bot-maintenance": "emeka-bots",
    "spin-ward-care": "clinic-spinning-ward",
    "manifest-and-ledger": "hiring-hall",
    "brokerage-and-escrow": "claims-exchange",
    "civic-records": "civic-registry",
    "courier-craft": "amara-couriers",
    "station-stewardship": "deck-housing",
}

RING_RANK = {
    "old-company-decks-1": 0,
    "old-company-decks-3": 0,
    "inner-rings-commons": 1,
    "middle-rings-plaza": 2,
    "outer-rings-terrace": 3,
}


def _parse_iso(value: str) -> datetime:
    s = value.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _format_iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _clamp(val: int, lo: int, hi: int) -> int:
    if val < lo:
        return lo
    if val > hi:
        return hi
    return val


class Simulation:
    """Deterministic Ceres living-station simulation."""

    def __init__(self, seed: int, start_iso: str, content: ContentBundle | None = None) -> None:
        self.seed = int(seed)
        self.start_dt = _parse_iso(start_iso)
        self.content = content or load_content()
        self.rng = random.Random(self.seed)

        self.sim_minutes = 0
        self.day = 0
        self.cpu_seconds = 0.0
        self._adv_t0: float | None = None
        self.event_seq = 0
        self.total_events = 0
        self.events: deque[dict[str, Any]] = deque(maxlen=EVENT_HISTORY_LIMIT)

        # Accounting (exact whole scrip)
        self.initial_money = 0
        self.money_in = 0
        self.money_out = 0
        self.ledger_by_reason: dict[str, int] = {}
        self.money_in_month = 0
        self.money_out_month = 0

        # World state
        self.places: dict[str, Place] = {}
        self.goods: dict[str, Good] = {}
        self.employers: dict[str, Employer] = {}
        self.people: dict[str, Person] = {}
        self._people_order: list[str] = []
        self.ships: dict[str, Ship] = {}
        self.loans: list[Loan] = []
        self._next_loan_id = 1
        self.defaults_total = 0
        self.loans_issued_total = 0
        self.air_health = 96.0
        self.shortages_month: dict[str, int] = {}
        self.failures_month = 0
        self.defaults_month = 0
        self.loans_month = 0
        self.job_switches_month = 0
        self.hires_month = 0
        self.layoffs_month = 0
        self.illness_month = 0
        self.monthly_history: list[dict[str, Any]] = []
        self.tracked_ids: list[str] = []
        self.tracked_logs: dict[str, list[str]] = {}
        self.scale = 1.0

    # ------------------------------------------------------------------
    # Factory
    # ------------------------------------------------------------------
    @classmethod
    def new(cls, seed: int, residents: int, start: str = DEFAULT_START) -> "Simulation":
        t0 = time.perf_counter()
        content = load_content()
        sim = cls(seed=seed, start_iso=start, content=content)
        sim._build_world(max(29, int(residents)))
        sim.cpu_seconds += time.perf_counter() - t0
        return sim

    def _build_world(self, target_residents: int) -> None:
        self.scale = max(1.0, target_residents / 500.0)
        s = self.scale

        # 1. Places
        for pdef in self.content.places.values():
            self.places[pdef.id] = Place(
                id=pdef.id,
                name=pdef.name,
                ring=pdef.ring,
                kind=pdef.kind,
                open_days=pdef.open_days,
                open_from=pdef.open_from,
                open_to=pdef.open_to,
                rent_per_day=RENT_BY_PLACE.get(pdef.id, 0),
            )

        # 2. Goods (scaled to population)
        self.goods = {
            "water": Good(
                id="water", name="Water & Propellant", unit="t",
                stock=int(6500 * s), price=24, base_price=24,
                target_days=10, import_price=36,
                made_per_day=int(500 * s), used_per_day=int(480 * s),
            ),
            "food": Good(
                id="food", name="Food & Vat Protein", unit="meal",
                stock=int(12000 * s), price=6, base_price=6,
                target_days=12, import_price=9,
                made_per_day=int(900 * s), used_per_day=int(960 * s),
            ),
            "parts": Good(
                id="parts", name="Parts & Spares", unit="unit",
                stock=int(720 * s), price=40, base_price=40,
                target_days=12, import_price=58,
                made_per_day=int(46 * s), used_per_day=int(56 * s),
            ),
            "power": Good(
                id="power", name="Power", unit="MWh",
                stock=int(1500 * s), price=10, base_price=10,
                target_days=3, import_price=28,
                made_per_day=int(420 * s), used_per_day=int(420 * s),
            ),
        }

        # 3. Employers (real Ceres enterprises + infrastructure scaled to population)
        emp_specs = [
            # (id, name, place, kind, skill_id, owner, cash, wage, target_share, min_staff, includes_meal, earth_pct)
            ("occator-refinery", "Occator Ice Refinery", "tram-gate-occator", "refinery",
             "zero-g-rigging", "adaeze-rao", int(48000 * s), 68, 0.14, 10, False, 15),
            ("ceres-power", "Ceres Solar & Fusion Grid", "air-plant-annex", "power",
             "life-support", None, int(24000 * s), 60, 0.06, 5, False, 8),
            ("ceres-vats", "Algae & Vat Cooperative", "inner-rings-commons", "vats",
             "galley-craft", None, int(22000 * s), 44, 0.10, 8, True, 0),
            ("wanjiru-counter", "Wanjiru's Counter", "wanjiru-counter", "food",
             "galley-craft", "wanjiru-lindqvist", int(14000 * s), 38, 0.05, 4, True, 0),
            ("ishaan-air-plant", "Air Plant & Scrubbers", "air-plant-annex", "air",
             "life-support", "ishaan-okafor", int(18000 * s), 56, 0.06, 6, False, 0),
            ("ceres-council", "Ceres Council & Civic Works", "outer-rings-terrace", "council",
             "civic-records", "kofi-venkataraman", int(52000 * s), 78, 0.03, 3, False, 0),
            ("civic-registry", "Civic Registry", "civic-registry", "registry",
             "civic-records", "mirembe-castellanos", int(12000 * s), 60, 0.02, 2, False, 0),
            ("repair-yard", "Solis Repair Yard", "repair-yard", "yard",
             "hull-and-seals", "petra-solis", int(28000 * s), 66, 0.10, 8, False, 0),
            ("port-office", "Port Office & Berths", "port-office", "port",
             "manifest-and-ledger", "meera-bhatt", int(26000 * s), 60, 0.05, 4, False, 0),
            ("hiring-hall", "Okonkwo Hiring & Freight", "hiring-hall", "hiring",
             "cargo-handling", "chidi-okonkwo", int(20000 * s), 38, 0.11, 8, False, 0),
            ("claims-exchange", "Claims Exchange", "claims-exchange", "claims",
             "brokerage-and-escrow", "farid-mensah", int(18000 * s), 68, 0.03, 3, False, 0),
            ("clinic-spinning-ward", "Spinning Ward Clinic", "clinic-spinning-ward", "clinic",
             "spin-ward-care", "sunniva-achebe", int(20000 * s), 60, 0.05, 4, False, 0),
            ("deck-housing", "Old Company Decks", "old-company-decks-3", "housing",
             "station-stewardship", None, int(26000 * s), 36, 0.04, 3, False, 18),
            ("ring-housing", "Ring Housing Trust", "middle-rings-plaza", "housing",
             "station-stewardship", None, int(26000 * s), 44, 0.04, 3, False, 14),
            ("emeka-bots", "Deck 1 Bot Rental Bay", "old-company-decks-1", "bots",
             "bot-maintenance", "emeka-sorensen", int(14000 * s), 56, 0.03, 2, False, 0),
            ("amara-couriers", "Inter-Ring Couriers", "docks-concourse", "courier",
             "courier-craft", "amara-ndiaye", int(10000 * s), 40, 0.03, 2, False, 0),
            ("salvage-second-thought", "Second Thought Salvage", "berths-north", "salvage",
             "vacuum-operations", "sanaa-haddad", int(14000 * s), 52, 0.004, 1, False, 0),
            ("shipping-lines", "Belt Hauler Operations", "berths-north", "shipping",
             "zero-g-rigging", "ibrahim-soro", int(24000 * s), 54, 0.03, 3, False, 0),
            ("ceres-credit", "Ceres Credit Union", "middle-rings-plaza", "credit",
             "manifest-and-ledger", None, int(22000 * s), 52, 0.006, 2, False, 0),
        ]
        for (eid, name, place, kind, skill, owner, cash, wage, share, min_st, meal, earth_pct) in emp_specs:
            target = max(min_st, int(round(target_residents * share)))
            self.employers[eid] = Employer(
                id=eid, name=name, place=place, kind=kind, skill_id=skill,
                owner_id=owner, cash=cash, wage=wage, base_wage=wage,
                target_staff=target, min_staff=min_st, includes_meal=meal,
                earth_owned_pct=earth_pct,
            )

        # 4. Ships from content/ships/*.json
        for sdef in self.content.ships.values():
            dep_dt = _parse_iso(sdef.next_departure)
            dep_min = int((dep_dt - self.start_dt).total_seconds() // 60)
            if dep_min < 60:
                dep_min = 60
            dep_min = ((dep_min + 59) // 60) * 60
            open_pay = sdef.open_berths[0][1] if sdef.open_berths else 0
            open_role = sdef.open_berths[0][0] if sdef.open_berths else None
            open_days = sdef.open_berths[0][2] if sdef.open_berths else sdef.voyage_days
            crew_ids = [pid for _, pid in sdef.crew if pid]
            self.ships[sdef.id] = Ship(
                id=sdef.id,
                name=sdef.name,
                kind=sdef.kind,
                berth=sdef.berth,
                yard=sdef.yard,
                route=sdef.route,
                state="docked",
                cycle_days=sdef.cycle_days,
                voyage_days=sdef.voyage_days,
                dock_stay_days=sdef.dock_stay_days,
                next_depart_min=dep_min,
                state_until_min=dep_min,
                last_depart_min=dep_min - sdef.cycle_days * MINUTES_PER_DAY,
                arrive_min=None,
                crew_ids=crew_ids,
                hired_hand_ids=[],
                open_berth_pay=open_pay,
                open_berth_role=open_role,
                open_berth_days=open_days,
            )

        # 5. The 29 written residents
        skill_ids = tuple(self.content.skills.keys())
        for rdef in self.content.residents:
            emp_id = WRITTEN_JOB_EMPLOYER.get(rdef.id)
            if emp_id and emp_id not in self.employers:
                emp_id = None
            work_place = rdef.job_place
            if emp_id and not work_place:
                work_place = self.employers[emp_id].place
            wf_h = _clamp(rdef.work_from // 60, 0, 22)
            wt_h = _clamp(max(wf_h + 4, rdef.work_to // 60), 1, 23)
            sf_h = _clamp(rdef.sleep_from // 60, 0, 23)
            st_h = _clamp(rdef.sleep_to // 60, 0, 23)
            skills_map = {sid: 520 + self.rng.randint(0, 180) for sid in rdef.skills}
            if emp_id:
                eskill = self.employers[emp_id].skill_id
                if eskill not in skills_map:
                    skills_map[eskill] = 360 + self.rng.randint(0, 120)
            wage = rdef.job_pay if rdef.job_pay > 0 else (self.employers[emp_id].wage if emp_id else 0)
            ambition = WRITTEN_AMBITIONS.get(rdef.id, "steady-living")
            ties = [[to, kind, trust] for to, kind, trust in rdef.relationships]
            p = Person(
                id=rdef.id,
                name=rdef.name,
                age=rdef.age,
                written=True,
                home=rdef.home,
                place=rdef.home,
                to=None,
                depart_min=0,
                arrive_min=None,
                doing="sleep",
                employer=emp_id,
                money=rdef.money,
                deposit=0,
                skills=skills_map,
                ties=ties,
                ambition=ambition,
                health=90 + self.rng.randint(0, 10),
                fed_today=0,
                seeking=(emp_id is None),
                job_title=rdef.job_title,
                wage=wage,
                routine=Routine(
                    days_mask=0b0111111 if rdef.tier == "named" else 0b0011111,
                    work_start_hour=wf_h,
                    work_end_hour=wt_h,
                    sleep_start_hour=sf_h,
                    sleep_end_hour=st_h,
                    work_place=work_place,
                    home_place=rdef.home,
                ),
                bot_payments_left=9 if rdef.id == "emeka-sorensen" else 0,
            )
            self.people[p.id] = p
            self._people_order.append(p.id)
            if emp_id:
                self.employers[emp_id].staff += 1

        # 6. Generated residents up to target_residents
        home_choices = (
            ("old-company-decks-3", 30),
            ("old-company-decks-1", 18),
            ("inner-rings-commons", 26),
            ("middle-rings-plaza", 18),
            ("outer-rings-terrace", 8),
        )
        for idx in range(len(self.content.residents), target_residents):
            pid = f"res-{idx:04d}"
            name = generate_name(self.rng)
            age = generate_age(self.rng)
            ambition = generate_ambition(self.rng)
            roll = self.rng.randrange(100)
            acc = 0
            home = "old-company-decks-3"
            for hid, wt in home_choices:
                acc += wt
                if roll < acc:
                    home = hid
                    break
            if home == "outer-rings-terrace":
                money = self.rng.randint(1800, 6200)
            elif home == "middle-rings-plaza":
                money = self.rng.randint(600, 2200)
            elif home == "inner-rings-commons":
                money = self.rng.randint(250, 1100)
            else:
                money = self.rng.randint(90, 520)

            n_skills = 1 if self.rng.random() < 0.6 else 2
            skills_map = {}
            for _ in range(n_skills):
                sid = self.rng.choice(skill_ids)
                skills_map[sid] = self.rng.randint(180, 620)

            emp_id = None
            wage = 0
            job_title = None
            work_place = None
            if self.rng.random() < 0.90:
                candidates = [e for e in self.employers.values() if e.staff < e.target_staff]
                if candidates:
                    matched = [e for e in candidates if e.skill_id in skills_map]
                    chosen = self.rng.choice(matched if matched else candidates)
                    emp_id = chosen.id
                    wage = chosen.wage
                    job_title = f"{chosen.name} staff"
                    work_place = chosen.place
                    chosen.staff += 1
                    if chosen.skill_id not in skills_map:
                        skills_map[chosen.skill_id] = self.rng.randint(120, 320)

            wf_h = self.rng.choice((6, 7, 8, 9, 13))
            wt_h = wf_h + 8
            sf_h = (wf_h - 9) % 24
            st_h = (wf_h - 1) % 24
            days_mask = 0b0111111 if home in ("old-company-decks-3", "old-company-decks-1") else 0b0011111

            ties = []
            if self._people_order:
                for _ in range(2):
                    other = self.rng.choice(self._people_order)
                    if other != pid:
                        ties.append([other, "neighbor", self.rng.randint(5, 35)])

            p = Person(
                id=pid,
                name=name,
                age=age,
                written=False,
                home=home,
                place=home,
                to=None,
                depart_min=0,
                arrive_min=None,
                doing="sleep",
                employer=emp_id,
                money=money,
                deposit=0,
                skills=skills_map,
                ties=ties,
                ambition=ambition,
                health=82 + self.rng.randint(0, 18),
                fed_today=0,
                seeking=(emp_id is None),
                job_title=job_title,
                wage=wage,
                routine=Routine(
                    days_mask=days_mask,
                    work_start_hour=wf_h,
                    work_end_hour=wt_h,
                    sleep_start_hour=sf_h,
                    sleep_end_hour=st_h,
                    work_place=work_place,
                    home_place=home,
                ),
            )
            self.people[pid] = p
            self._people_order.append(pid)

        for e in self.employers.values():
            if e.staff > e.target_staff:
                e.target_staff = e.staff

        # Seed initial deposits from wealthier residents into Ceres Credit Union
        credit = self.employers["ceres-credit"]
        for p in self.people.values():
            if p.money >= 1000:
                amt = (p.money - 600) // 2
                if amt >= 200:
                    p.money -= amt
                    p.deposit += amt
                    credit.cash += amt

        self.initial_money = self._total_internal_money()
        self._pick_tracked_residents()

        self._emit(
            "opening",
            "docks-concourse",
            [],
            [],
            f"Ceres station opens with {len(self.people)} residents and {self.initial_money:,} scrip in circulation.",
        )

    def _pick_tracked_residents(self) -> None:
        ordered = sorted(self.people.values(), key=lambda p: p.money + p.deposit)
        chosen: list[str] = []
        preferred = ["tunde-bhatt", "leocadia-nwosu", "ishaan-okafor", "emeka-sorensen", "wanjiru-lindqvist"]
        for pid in preferred:
            if pid in self.people and pid not in chosen:
                chosen.append(pid)
        for frac in (0.05, 0.25, 0.5, 0.75, 0.95):
            if len(chosen) >= 5:
                break
            p = ordered[int(frac * (len(ordered) - 1))]
            if p.id not in chosen:
                chosen.append(p.id)
        self.tracked_ids = chosen[:5]
        self.tracked_logs = {pid: [] for pid in self.tracked_ids}

    # ------------------------------------------------------------------
    # Accounting (EXACT whole scrip conservation)
    # ------------------------------------------------------------------
    def _total_internal_money(self) -> int:
        return sum(p.money for p in self.people.values()) + sum(e.cash for e in self.employers.values())

    def _get_balance(self, account: str) -> int:
        if account in self.people:
            return self.people[account].money
        return self.employers[account].cash

    def _add_balance(self, account: str, delta: int) -> None:
        if account in self.people:
            self.people[account].money += delta
        else:
            self.employers[account].cash += delta

    def _transfer(self, payer: str, payee: str, amount: int, reason: str) -> int:
        amt = int(amount)
        if amt <= 0 or payer == payee:
            return 0
        if payer != OFF_STATION:
            avail = self._get_balance(payer)
            if amt > avail:
                amt = avail
            if amt <= 0:
                return 0
            self._add_balance(payer, -amt)
            if payer in self.employers and reason == "payroll":
                self.employers[payer].payroll_today += amt
        else:
            self.money_in += amt
            self.money_in_month += amt

        if payee != OFF_STATION:
            self._add_balance(payee, amt)
            if payee in self.employers and reason not in ("deposit", "loan-repayment", "council-budget"):
                self.employers[payee].revenue_today += amt
        else:
            self.money_out += amt
            self.money_out_month += amt

        self.ledger_by_reason[reason] = self.ledger_by_reason.get(reason, 0) + amt
        return amt

    def _consume_good(self, good_id: str, qty: int) -> int:
        if qty <= 0:
            return 0
        g = self.goods[good_id]
        taken = qty if qty <= g.stock else g.stock
        g.stock -= taken
        g.used_today += taken
        if taken < qty:
            g.shortage_today = True
        return taken

    def _produce_good(self, good_id: str, qty: int) -> int:
        if qty <= 0:
            return 0
        g = self.goods[good_id]
        g.stock += qty
        g.made_today += qty
        return qty

    def check_invariants(self) -> None:
        total = self._total_internal_money()
        expected = self.initial_money + self.money_in - self.money_out
        if total != expected:
            raise AssertionError(f"Money out of balance: internal={total} expected={expected}")
        for p in self.people.values():
            if p.money < 0:
                raise AssertionError(f"Negative person cash: {p.id}={p.money}")
        for e in self.employers.values():
            if e.cash < 0:
                raise AssertionError(f"Negative employer cash: {e.id}={e.cash}")
        for g in self.goods.values():
            if g.stock < 0:
                raise AssertionError(f"Negative stock: {g.id}={g.stock}")

    # ------------------------------------------------------------------
    # Events & Choices
    # ------------------------------------------------------------------
    def _current_iso(self) -> str:
        return _format_iso(self.start_dt + timedelta(minutes=self.sim_minutes))

    def _emit(
        self,
        kind: str,
        place: str,
        people: list[str],
        employers: list[str],
        text: str,
    ) -> None:
        self.event_seq += 1
        self.total_events += 1
        self.events.append({
            "seq": self.event_seq,
            "time": self._current_iso(),
            "kind": kind,
            "place": place,
            "people": people,
            "employers": employers,
            "text": text,
        })

    def _note_choice(self, p: Person, reason: str) -> None:
        p.choices.append([self.day, reason])
        if len(p.choices) > MAX_CHOICES_PER_PERSON:
            del p.choices[0]
        if p.id in self.tracked_logs and len(self.tracked_logs[p.id]) < 24:
            self.tracked_logs[p.id].append(f"Day {self.day}: {reason}")

    # ------------------------------------------------------------------
    # Time Advancement (fixed canonical boundaries -> chunk-independent)
    # ------------------------------------------------------------------
    def advance(self, minutes: int) -> None:
        t0 = time.perf_counter()
        self._adv_t0 = t0
        step = int(minutes)
        if step <= 0:
            self._adv_t0 = None
            return
        target = self.sim_minutes + step
        next_hour = ((self.sim_minutes // 60) + 1) * 60
        while next_hour <= target:
            self.sim_minutes = next_hour
            self._on_hour_boundary(next_hour)
            next_hour += 60
        self.sim_minutes = target
        now = time.perf_counter()
        self.cpu_seconds += now - self._adv_t0
        self._adv_t0 = None

    def _elapsed_cpu_so_far(self) -> float:
        if self._adv_t0 is None:
            return self.cpu_seconds
        return self.cpu_seconds + (time.perf_counter() - self._adv_t0)

    def _on_hour_boundary(self, total_min: int) -> None:
        hour_of_day = (total_min // 60) % 24
        day_num = total_min // MINUTES_PER_DAY
        dow = (self.start_dt.weekday() + day_num) % 7

        self._tick_ships(total_min)

        if hour_of_day == 0 and day_num > self.day:
            self.day = day_num
            self._tick_day(dow)
            if self.day % 30 == 0:
                self._snapshot_month()

        self._tick_people_positions(total_min, hour_of_day, dow)

    def _is_place_open(self, place_id: str, minute_of_day: int, dow: int) -> bool:
        pl = self.places.get(place_id)
        if not pl:
            return True
        if not (pl.open_days & (1 << dow)):
            return False
        return pl.open_from <= minute_of_day < pl.open_to

    def _tick_people_positions(self, total_min: int, hour: int, dow: int) -> None:
        travel = self.content.travel_minutes
        food_price = self.goods["food"].price
        for p in self.people.values():
            if p.to is not None and p.arrive_min is not None and total_min >= p.arrive_min:
                p.place = p.to
                p.to = None
                p.arrive_min = None

            if p.doing == "away":
                continue
            if p.sick_days > 0:
                desired_place = "clinic-spinning-ward" if p.health < 55 else p.home
                desired_doing = "sick"
            elif p.training_days_left > 0:
                emp_id = SKILL_EMPLOYER.get(p.training_skill or "", "hiring-hall")
                desired_place = self.employers[emp_id].place if emp_id in self.employers else "hiring-hall"
                desired_doing = "train"
            else:
                r = p.routine
                s_start, s_end = r.sleep_start_hour, r.sleep_end_hour
                in_sleep = (
                    s_start <= hour < s_end
                    if s_start < s_end
                    else (hour >= s_start or hour < s_end)
                )
                works_today = bool(r.days_mask & (1 << dow)) and p.employer is not None
                in_work = works_today and (r.work_start_hour <= hour < r.work_end_hour)
                if in_sleep:
                    desired_place = r.home_place
                    desired_doing = "sleep"
                elif in_work and r.work_place:
                    desired_place = r.work_place
                    desired_doing = "work"
                elif hour in (12, 18) and p.money >= food_price:
                    desired_place = "wanjiru-counter"
                    desired_doing = "leisure"
                elif p.seeking and 9 <= hour <= 12:
                    desired_place = "hiring-hall"
                    desired_doing = "leisure"
                else:
                    desired_place = r.home_place if hour >= 20 or hour < 7 else "docks-concourse"
                    desired_doing = "leisure"

            if p.to is None and p.place != desired_place:
                dur = travel.get(p.place, {}).get(desired_place, 8)
                p.to = desired_place
                p.depart_min = total_min
                p.arrive_min = total_min + max(1, dur)
                p.doing = "travel"
            elif p.to is None:
                p.doing = desired_doing

    # ------------------------------------------------------------------
    # Ships (permanent crew vs hired open-berth hands)
    # ------------------------------------------------------------------
    def _tick_ships(self, total_min: int) -> None:
        for ship in self.ships.values():
            if ship.state == "docked" and total_min >= ship.next_depart_min:
                self._depart_ship(ship, total_min)
            elif ship.state == "outbound" and total_min >= ship.state_until_min:
                ship.state = "away"
                ship.state_until_min = ship.arrive_min - MINUTES_PER_DAY
            elif ship.state == "away" and total_min >= ship.state_until_min:
                ship.state = "inbound"
                ship.state_until_min = ship.arrive_min
            elif ship.state == "inbound" and total_min >= ship.state_until_min:
                self._arrive_ship(ship, total_min)

    def _depart_ship(self, ship: Ship, total_min: int) -> None:
        # Hire a willing resident (written or generated!) for any open berth
        if ship.open_berth_pay > 0 and not ship.hired_hand_ids:
            candidate = self._find_berth_candidate(ship)
            if candidate:
                if candidate.employer:
                    old_e = self.employers[candidate.employer]
                    old_e.staff = max(0, old_e.staff - 1)
                    candidate.employer = None
                    candidate.wage = 0
                    candidate.job_title = None
                    candidate.routine.work_place = None
                candidate.doing = "away"
                candidate.ship_id = ship.id
                candidate.seeking = False
                candidate.to = None
                candidate.arrive_min = None
                ship.hired_hand_ids.append(candidate.id)
                self._note_choice(
                    candidate,
                    f"Signed onto {ship.name} as {ship.open_berth_role or 'hand'} for {ship.open_berth_pay} scrip on return.",
                )
                self._emit(
                    "ship", ship.berth, [candidate.id], [],
                    f"{candidate.name} signed aboard {ship.name} for a {ship.open_berth_days}-day voyage.",
                )

        # Mark permanent crew away while ship sails
        for cid in ship.crew_ids:
            p = self.people.get(cid)
            if p and p.doing != "away":
                p.doing = "away"
                p.ship_id = ship.id
                p.to = None
                p.arrive_min = None

        # Load export water cargo if refinery has surplus
        water = self.goods["water"]
        reserve = int(water.used_per_day * 6)
        cargo_cap = int(120 * self.scale) if ship.kind == "scheduled" else int(45 * self.scale)
        ship.cargo_water = 0
        if water.stock > reserve:
            qty = min(cargo_cap, water.stock - reserve)
            ship.cargo_water = self._consume_good("water", qty)

        ship.state = "outbound"
        ship.last_depart_min = total_min
        voyage_min = max(3, ship.voyage_days) * MINUTES_PER_DAY
        ship.arrive_min = total_min + voyage_min
        ship.state_until_min = total_min + MINUTES_PER_DAY
        all_crew = ship.crew_ids + ship.hired_hand_ids
        self._emit(
            "ship", ship.berth, all_crew, [],
            f"{ship.name} departed {self.places[ship.berth].name} on a {ship.voyage_days}-day run carrying {ship.cargo_water} t of water.",
        )

    def _find_berth_candidate(self, ship: Ship) -> Person | None:
        best: Person | None = None
        best_score = -1
        for p in self.people.values():
            if p.doing == "away" or p.sick_days > 0 or p.training_days_left > 0:
                continue
            if p.id in ship.crew_ids or p.id in ship.hired_hand_ids:
                continue
            if p.ambition != "save-for-berth" and not p.seeking:
                continue
            score = 0
            if p.ambition == "save-for-berth":
                score += 40
            if p.seeking:
                score += 35
            if p.wage < 45:
                score += 15
            if p.money < 400:
                score += 10
            if score > best_score:
                best_score = score
                best = p
        return best

    def _arrive_ship(self, ship: Ship, total_min: int) -> None:
        ship.state = "docked"
        ship.voyages_done += 1
        ship.next_depart_min = total_min + ship.dock_stay_days * MINUTES_PER_DAY
        ship.state_until_min = ship.next_depart_min
        ship.arrive_min = None

        # Off-station earnings from cargo / salvage / freight contract (Belt contract price)
        water_contract_price = max(self.goods["water"].base_price, self.goods["water"].price)
        if ship.cargo_water > 0:
            water_rev = ship.cargo_water * (water_contract_price + 4)
            self._transfer(OFF_STATION, "occator-refinery", water_rev, "water-export")
            ship.cargo_water = 0

        ship_emp = self.employers["salvage-second-thought" if ship.id == "second-thought" else "shipping-lines"]
        if ship.id == "second-thought":
            salvage_parts = int(16 * self.scale) + self.rng.randint(3, 12)
            self._produce_good("parts", salvage_parts)
            salvage_cash = int(2800 * self.scale) + self.rng.randint(400, 1200)
            self._transfer(OFF_STATION, ship_emp.id, salvage_cash, "salvage")
            if ship_emp.status == "failed" and ship_emp.cash >= ship_emp.wage * 6:
                ship_emp.status = "open"
                ship_emp.loss_days = 0
            msg = f"{ship.name} returned with {salvage_parts} salvaged parts and {salvage_cash} scrip in salvage fees."
        else:
            freight_rev = int(1800 * self.scale) if ship.kind == "scheduled" else int(1500 * self.scale)
            self._transfer(OFF_STATION, ship_emp.id, freight_rev, "freight")
            berth_fee = int(320 * self.scale)
            self._transfer(OFF_STATION, "port-office", berth_fee, "berth-fee")
            msg = f"{ship.name} docked at {self.places[ship.berth].name} after completing its voyage."

        # Return permanent crew to berth
        for cid in ship.crew_ids:
            p = self.people.get(cid)
            if p:
                p.ship_id = None
                p.doing = "leisure"
                p.place = ship.berth

        # Pay and release EVERY hired open-berth hand (written or generated!)
        released_hands = list(ship.hired_hand_ids)
        ship.hired_hand_ids = []
        for cid in released_hands:
            p = self.people.get(cid)
            if not p:
                continue
            p.ship_id = None
            p.doing = "leisure"
            p.place = ship.berth
            p.seeking = True
            paid = self._transfer(ship_emp.id, p.id, ship.open_berth_pay, "voyage-pay")
            if paid < ship.open_berth_pay:
                # Guarantee voyage contract payout shortfall from off-station charter if charter-backed
                rem = ship.open_berth_pay - paid
                if ship.id != "patient-margin":
                    paid += self._transfer(OFF_STATION, p.id, rem, "voyage-pay")
            self._note_choice(
                p,
                f"Returned on {ship.name} and collected {paid} scrip of {ship.open_berth_pay} promised voyage pay.",
            )

        self._emit("ship", ship.berth, ship.crew_ids + released_hands, [ship_emp.id], msg)

    # ------------------------------------------------------------------
    # Daily Economy Tick
    # ------------------------------------------------------------------
    def _tick_day(self, dow: int) -> None:
        for g in self.goods.values():
            g.made_today = 0
            g.used_today = 0
            g.shortage_today = False
        for e in self.employers.values():
            e.revenue_today = 0
            e.payroll_today = 0

        self._run_production_and_trade()
        self._run_council_and_air()
        self._run_residents_day(dow)
        self._run_credit_day()
        self._run_imports()
        self._run_labor_market()
        self._update_prices()

        for gid, g in self.goods.items():
            if g.shortage_today:
                g.shortage_days += 1
                self.shortages_month[gid] = self.shortages_month.get(gid, 0) + 1

        if self.day % 30 == 0:
            self._pay_owner_draws()
            self._pay_earth_dividends()
            self._pay_deposit_interest()

    def _effective_staff(self, eid: str) -> float:
        e = self.employers[eid]
        if e.status == "failed" or e.staff <= 0:
            return 0.0
        return float(e.staff) * (0.75 if e.hours_cut else 1.0)

    def _throttle_factor(self, good_id: str, max_days: float) -> float:
        """Producers dial down output only when warehouses are well above target."""
        g = self.goods[good_id]
        cap = max(1.0, g.used_per_day * max_days)
        ratio = g.stock / cap
        if ratio >= 1.0:
            return 0.10
        if ratio >= 0.85:
            return max(0.30, (1.0 - ratio) / 0.15)
        return 1.0

    def _run_production_and_trade(self) -> None:
        s = self.scale

        # Count residents per housing operator for real per-unit upkeep
        deck_res = 0
        ring_res = 0
        for p in self.people.values():
            if p.home.startswith("old-company"):
                deck_res += 1
            elif p.home in ("inner-rings-commons", "middle-rings-plaza", "outer-rings-terrace"):
                ring_res += 1

        # 1. Power generation (real grid battery buffer up to ~5 days of demand)
        pwr_emp = self.employers["ceres-power"]
        if pwr_emp.status != "failed":
            # Only throttle when battery is well above target (4d); allow dipping low when grid battery is full
            throttle = self._throttle_factor("power", 5.5) if self.goods["power"].price <= self.goods["power"].base_price else 1.0
            st = self._effective_staff("ceres-power") * max(0.15, throttle)
            parts_need = max(1, int(round(st * 0.12)))
            parts_got = self._consume_good("parts", parts_need)
            if parts_got > 0:
                self._transfer(pwr_emp.id, "repair-yard", parts_got * self.goods["parts"].price, "parts-buy")
            ratio = 0.65 + 0.35 * (parts_got / parts_need)
            made_pwr = int(st * 20 * ratio)
            self._produce_good("power", made_pwr)

        # 2. Parts fabrication (Repair Yard — deliberately slightly below total upkeep so salvage & imports matter)
        yard = self.employers["repair-yard"]
        if yard.status != "failed":
            throttle = self._throttle_factor("parts", 18.0) if self.goods["parts"].price <= self.goods["parts"].base_price else 1.0
            st_full = self._effective_staff("repair-yard")
            st = st_full * max(0.3, throttle)
            pwr_need = max(1, int(st * 1.1))
            pwr_got = self._consume_good("power", pwr_need)
            if pwr_got > 0:
                self._transfer(yard.id, "ceres-power", pwr_got * self.goods["power"].price, "power-bill")
            ratio = 0.6 + 0.4 * (pwr_got / pwr_need)
            made_parts = int(round(st * 0.78 * ratio))
            self._produce_good("parts", made_parts)
            # Off-station ship repair work uses full yard crew
            rep_rev = int(st_full * 72)
            self._transfer(OFF_STATION, yard.id, rep_rev, "ship-repair")

        # 3. Water & Propellant (Occator Ice Refinery)
        ref = self.employers["occator-refinery"]
        if ref.status != "failed":
            st_full = self._effective_staff("occator-refinery")
            throttle = self._throttle_factor("water", 18.0) if self.goods["water"].price <= self.goods["water"].base_price else 1.0
            st = st_full * max(0.4, throttle)
            pwr_need = max(1, int(st * 1.7))
            parts_need = max(1, int(round(st * 0.20)))
            pwr_got = self._consume_good("power", pwr_need)
            parts_got = self._consume_good("parts", parts_need)
            if pwr_got > 0:
                self._transfer(ref.id, "ceres-power", pwr_got * self.goods["power"].price, "power-bill")
            if parts_got > 0:
                self._transfer(ref.id, "repair-yard", parts_got * self.goods["parts"].price, "parts-buy")
            ratio = 0.5 + 0.25 * (pwr_got / pwr_need) + 0.25 * (parts_got / parts_need)
            made_water = int(st * 9.8 * ratio)
            self._produce_good("water", made_water)
            # Daily standing off-station Belt propellant/water export: clears surplus above 10-day domestic target
            water = self.goods["water"]
            buffer = int(water.used_per_day * 10.0)
            export_cap = int(520 * s)
            if water.stock > buffer:
                qty = min(export_cap, water.stock - buffer)
                sold = self._consume_good("water", qty)
                if sold > 0:
                    belt_price = max(18, water.base_price - 2 + (1 if (self.day // 30) % 2 == 0 else -1))
                    gross = sold * belt_price
                    self._transfer(OFF_STATION, ref.id, gross, "water-export")
                    self._transfer(ref.id, "ceres-council", int(gross * 0.14), "water-levy")

        # 4. Food production (Algae & Vat Cooperative — covers ~92% of local meals; imports top up the rest)
        vats = self.employers["ceres-vats"]
        if vats.status != "failed":
            throttle = self._throttle_factor("food", 16.0) if self.goods["food"].price <= self.goods["food"].base_price else 1.0
            st = self._effective_staff("ceres-vats") * max(0.3, throttle)
            water_need = max(1, int(st * 1.9))
            pwr_need = max(1, int(st * 1.3))
            parts_need = max(1, int(round(st * 0.08)))
            w_got = self._consume_good("water", water_need)
            p_got = self._consume_good("power", pwr_need)
            sp_got = self._consume_good("parts", parts_need)
            if w_got > 0:
                self._transfer(vats.id, "occator-refinery", w_got * self.goods["water"].price, "water-buy")
            if p_got > 0:
                self._transfer(vats.id, "ceres-power", p_got * self.goods["power"].price, "power-bill")
            if sp_got > 0:
                self._transfer(vats.id, "repair-yard", sp_got * self.goods["parts"].price, "parts-buy")
            ratio = 0.35 + 0.25 * (w_got / water_need) + 0.25 * (p_got / pwr_need) + 0.15 * (sp_got / parts_need)
            made_food = int(st * 17.8 * ratio)
            self._produce_good("food", made_food)

        # 5. Wanjiru's Counter buys power & serves hot dock meals (buys wholesale food stock from vats)
        counter = self.employers["wanjiru-counter"]
        if counter.status != "failed":
            st = self._effective_staff("wanjiru-counter")
            pwr_got = self._consume_good("power", max(1, int(st * 0.55)))
            if pwr_got > 0:
                self._transfer(counter.id, "ceres-power", pwr_got * self.goods["power"].price, "power-bill")

        # 6. Service & off-station revenue sectors
        port = self.employers["port-office"]
        if port.status != "failed":
            st = self._effective_staff("port-office")
            self._transfer(OFF_STATION, port.id, int(st * 76), "berth-fee")

        hiring = self.employers["hiring-hall"]
        if hiring.status != "failed":
            st = self._effective_staff("hiring-hall")
            fee_rev = int(st * 48)
            self._transfer("occator-refinery", hiring.id, int(fee_rev * 0.45), "freight-handling")
            self._transfer(OFF_STATION, hiring.id, int(fee_rev * 0.55), "cargo-handling")

        claims = self.employers["claims-exchange"]
        if claims.status != "failed":
            st = self._effective_staff("claims-exchange")
            self._transfer(OFF_STATION, claims.id, int(st * 88), "claim-filing")

        clinic = self.employers["clinic-spinning-ward"]
        if clinic.status != "failed":
            st = self._effective_staff("clinic-spinning-ward")
            pwr_got = self._consume_good("power", max(1, int(st * 0.85)))
            sp_got = self._consume_good("parts", max(1, int(round(st * 0.08))))
            if pwr_got > 0:
                self._transfer(clinic.id, "ceres-power", pwr_got * self.goods["power"].price, "power-bill")
            if sp_got > 0:
                self._transfer(clinic.id, "repair-yard", sp_got * self.goods["parts"].price, "parts-buy")
            self._transfer(OFF_STATION, clinic.id, int(st * 78), "centrifuge-clinic")

        bots = self.employers["emeka-bots"]
        if bots.status != "failed":
            st = self._effective_staff("emeka-bots")
            sp_got = self._consume_good("parts", max(1, int(round(st * 0.16))))
            if sp_got > 0:
                self._transfer(bots.id, "repair-yard", sp_got * self.goods["parts"].price, "parts-buy")
            rent_rev = int(st * 66)
            self._transfer("occator-refinery", bots.id, rent_rev // 2, "bot-rental")
            self._transfer("hiring-hall", bots.id, rent_rev - rent_rev // 2, "bot-rental")

        # Couriers charge clients proportionally to client revenue (never bleeding a small desk dry)
        couriers = self.employers["amara-couriers"]
        if couriers.status != "failed":
            for client_id in ("port-office", "claims-exchange", "repair-yard", "occator-refinery", "ring-housing"):
                cl = self.employers[client_id]
                if cl.status != "failed" and cl.revenue_today > 200:
                    fee = max(1, int(cl.revenue_today * 0.035))
                    self._transfer(client_id, couriers.id, fee, "courier-fee")

        # Housing upkeep scales realistically with actual resident count
        for hid, res_count in (("deck-housing", deck_res), ("ring-housing", ring_res)):
            h = self.employers[hid]
            if h.status != "failed":
                pwr_need = max(1, res_count // 6)
                parts_need = max(1, res_count // 35) if hid == "ring-housing" else max(1, res_count // 45)
                pwr_got = self._consume_good("power", pwr_need)
                sp_got = self._consume_good("parts", parts_need)
                if pwr_got > 0:
                    self._transfer(h.id, "ceres-power", pwr_got * self.goods["power"].price, "power-bill")
                if sp_got > 0:
                    self._transfer(h.id, "repair-yard", sp_got * self.goods["parts"].price, "parts-buy")

    def _run_council_and_air(self) -> None:
        council = self.employers["ceres-council"]
        # Dock/business dues
        for eid in ("repair-yard", "port-office", "claims-exchange"):
            e = self.employers[eid]
            if e.status != "failed" and e.revenue_today > 0:
                due = max(1, int(e.revenue_today * 0.06))
                self._transfer(eid, council.id, due, "dock-dues")
        # Property & air-right tax on landlords (funds public air!)
        for hid in ("deck-housing", "ring-housing"):
            h = self.employers[hid]
            if h.status != "failed" and h.revenue_today > 0:
                tax = max(1, int(h.revenue_today * 0.22))
                self._transfer(h.id, council.id, tax, "property-tax")

        # Allocate council funds proportionally across Council payroll, Air Plant, and Civic Registry
        air = self.employers["ishaan-air-plant"]
        reg = self.employers["civic-registry"]
        parts_need = max(1, int(2.5 * self.scale))
        pwr_need = max(1, int(12 * self.scale))
        air_need = int(air.target_staff * air.wage * 1.05) + parts_need * self.goods["parts"].price + pwr_need * self.goods["power"].price if air.status != "failed" else 0
        reg_need = int(reg.target_staff * reg.wage * 1.05) if reg.status != "failed" else 0
        own_reserve = int(council.staff * council.wage * 2.0)
        distributable = max(0, council.cash - own_reserve)
        total_need = air_need + reg_need
        if total_need > 0 and distributable > 0:
            scale_alloc = min(1.0, distributable / total_need)
            if air_need > 0:
                self._transfer(council.id, air.id, int(air_need * scale_alloc), "council-budget")
            if reg_need > 0:
                self._transfer(council.id, reg.id, int(reg_need * scale_alloc), "council-budget")

        if air.status != "failed":
            st = self._effective_staff("ishaan-air-plant")
            sp_got = self._consume_good("parts", parts_need)
            p_got = self._consume_good("power", pwr_need)
            if sp_got > 0:
                self._transfer(air.id, "repair-yard", sp_got * self.goods["parts"].price, "parts-buy")
            if p_got > 0:
                self._transfer(air.id, "ceres-power", p_got * self.goods["power"].price, "power-bill")
            staff_ratio = min(1.0, st / max(1, air.target_staff))
            supply_ratio = 0.5 * (sp_got / parts_need) + 0.5 * (p_got / pwr_need)
            eff = 0.5 * staff_ratio + 0.5 * supply_ratio
            if eff >= 0.85:
                self.air_health = min(100.0, self.air_health + 1.2)
            elif eff >= 0.6:
                self.air_health = max(0.0, self.air_health - 0.5)
            else:
                self.air_health = max(0.0, self.air_health - 2.5)
                if self.day % 5 == 0:
                    self._emit(
                        "air", "air-plant-annex", [], [air.id],
                        f"Air scrubber maintenance fell behind, dropping air health to {self.air_health:.0f}%.",
                    )
        else:
            self.air_health = max(0.0, self.air_health - 4.0)

    def _run_residents_day(self, dow: int) -> None:
        food_price = self.goods["food"].price
        power_price = max(1, self.goods["power"].price)
        water_price = max(1, self.goods["water"].price)
        air_penalty = (80.0 - self.air_health) * 0.0008 if self.air_health < 80 else 0.0

        for p in self.people.values():
            p.fed_today = 0

            # Illness recovery or onset
            if p.sick_days > 0:
                p.sick_days -= 1
                if self.employers["clinic-spinning-ward"].status != "failed":
                    paid = self._transfer(p.id, "clinic-spinning-ward", 25, "clinic-fee")
                    p.health = min(100, p.health + (12 if paid > 0 else 5))
                else:
                    p.health = min(100, p.health + 4)
                if p.sick_days == 0:
                    self._note_choice(p, "Recovered from illness and returned to normal routine.")
            elif p.doing != "away":
                risk = 0.0025 + air_penalty
                if p.missed_meals >= 2:
                    risk += 0.015
                if p.home == "old-company-decks-1":
                    risk += 0.0008
                if self.rng.random() < risk:
                    p.sick_days = self.rng.randint(2, 4)
                    p.health = max(20, p.health - 22)
                    self.illness_month += 1
                    self._note_choice(p, f"Fell ill (air health {self.air_health:.0f}%) and took {p.sick_days} days off.")

            # Active training progress
            if p.training_days_left > 0:
                p.training_days_left -= 1
                if p.training_days_left == 0 and p.training_skill:
                    sid = p.training_skill
                    p.skills[sid] = min(1000, p.skills.get(sid, 0) + 180)
                    p.training_skill = None
                    sname = self.content.skills[sid].name if sid in self.content.skills else sid
                    self._note_choice(p, f"Finished apprenticeship in {sname}.")
                    self._emit("skill", p.place, [p.id], [], f"{p.name} completed training in {sname}.")

            # Work & Payroll
            meal_included = False
            if p.employer and p.doing != "away" and p.sick_days == 0 and p.training_days_left == 0:
                e = self.employers[p.employer]
                if e.status != "failed" and (p.routine.days_mask & (1 << dow)):
                    due_pay = int(p.wage * (0.75 if e.hours_cut else 1.0))
                    paid = self._transfer(e.id, p.id, due_pay, "payroll")
                    if paid > 0:
                        meal_included = e.includes_meal
                        cur_sk = p.skills.get(e.skill_id, 0)
                        if cur_sk < 720 and (self.day % 3 == 0):
                            p.skills[e.skill_id] = min(1000, cur_sk + 2)
                        if p.owns_bot:
                            self._transfer("occator-refinery", p.id, 14, "bot-dividend")
                    else:
                        e.loss_days += 1

            if p.employer is None and p.doing != "away":
                p.unemployed_days += 1
            else:
                p.unemployed_days = 0

            # Food (2 meals/day; 1 free if employer includes meal)
            meals_to_buy = 1 if meal_included else 2
            if meal_included:
                if self._consume_good("food", 1) > 0:
                    p.fed_today += 1
            for _ in range(meals_to_buy):
                if p.doing == "away":
                    p.fed_today += 1
                    continue
                if p.money >= food_price:
                    if self._consume_good("food", 1) > 0:
                        if self.rng.random() < 0.34 and self.employers["wanjiru-counter"].status != "failed":
                            # Wanjiru buys ingredients wholesale from the Algae Vats (~65%) and keeps the counter margin
                            self._transfer(p.id, "wanjiru-counter", food_price, "food")
                            wholesale = max(1, (food_price * 65) // 100)
                            self._transfer("wanjiru-counter", "ceres-vats", wholesale, "wholesale-food")
                        else:
                            self._transfer(p.id, "ceres-vats", food_price, "food")
                        p.fed_today += 1
                elif p.deposit >= food_price and self.employers["ceres-credit"].cash >= food_price:
                    self._transfer("ceres-credit", p.id, food_price, "deposit-withdrawal")
                    p.deposit -= food_price
                    if self._consume_good("food", 1) > 0:
                        self._transfer(p.id, "ceres-vats", food_price, "food")
                        p.fed_today += 1
            if p.fed_today == 0 and p.doing != "away":
                p.missed_meals += 1
                p.health = max(10, p.health - 3)
            else:
                p.missed_meals = max(0, p.missed_meals - 1)
                if p.sick_days == 0 and p.health < 100:
                    p.health = min(100, p.health + 1)

            # Rent & Utilities
            if p.doing != "away":
                rent = RENT_BY_PLACE.get(p.home, 0)
                if rent > 0:
                    landlord = "deck-housing" if p.home.startswith("old-company") else "ring-housing"
                    if self.employers[landlord].status != "failed":
                        paid = self._transfer(p.id, landlord, rent, "rent")
                        if paid < rent:
                            rem = rent - paid
                            if p.deposit >= rem and self.employers["ceres-credit"].cash >= rem:
                                self._transfer("ceres-credit", p.id, rem, "deposit-withdrawal")
                                p.deposit -= rem
                                paid += self._transfer(p.id, landlord, rem, "rent")
                        if paid < rent:
                            p.rent_arrears += 1
                            p.credit_score = max(10, p.credit_score - 2)
                            if p.rent_arrears >= 7:
                                self._evict_or_downgrade(p)
                        else:
                            p.rent_arrears = max(0, p.rent_arrears - 1)

                if self.day % 3 == 0:
                    pw = self._consume_good("power", 1)
                    if pw > 0 and p.money >= max(1, power_price // 2):
                        self._transfer(p.id, "ceres-power", max(1, power_price // 2), "power-bill")
                    wt = self._consume_good("water", 1)
                    if wt > 0 and p.money >= max(1, water_price // 4):
                        self._transfer(p.id, "occator-refinery", max(1, water_price // 4), "water-buy")

            if p.doing != "away" and (self.day % 7 == 0):
                self._pursue_ambition(p)

            if p.bot_payments_left > 0 and self.day % 7 == 0 and p.money >= 90:
                if self._transfer(p.id, "emeka-bots", 90, "bot-installment") == 90:
                    p.bot_payments_left -= 1
                    if p.bot_payments_left == 0:
                        p.owns_bot = True
                        self._note_choice(p, "Made the final bot installment and now owns a working shift bot.")
                        self._emit(
                            "ambition", p.place, [p.id], ["emeka-bots"],
                            f"{p.name} finished paying off a personal shift bot.",
                        )

            if self.day % 7 == 3 and p.money > 900:
                cushion = 650 if p.home != "outer-rings-terrace" else 1800
                if p.money > cushion + 200:
                    dep_amt = (p.money - cushion) // 3
                    moved = self._transfer(p.id, "ceres-credit", dep_amt, "deposit")
                    p.deposit += moved

    def _evict_or_downgrade(self, p: Person) -> None:
        cur_rank = RING_RANK.get(p.home, 0)
        if cur_rank > 0:
            new_home = "inner-rings-commons" if cur_rank >= 2 else "old-company-decks-3"
            old_name = self.places[p.home].name
            p.home = new_home
            p.routine.home_place = new_home
            p.rent_arrears = 0
            self._note_choice(p, f"Moved from {old_name} to {self.places[new_home].name} after falling behind on rent.")
            self._emit("housing", new_home, [p.id], [], f"{p.name} moved down to {self.places[new_home].name} due to unpaid rent.")
        else:
            if p.home != "old-company-decks-1":
                p.home = "old-company-decks-1"
                p.routine.home_place = "old-company-decks-1"
                self._note_choice(p, "Lost bunk pod on arrears and shifted to a cheaper Deck 1 cot.")
            p.rent_arrears = 0

    def _pursue_ambition(self, p: Person) -> None:
        if p.ambition == "move-up-ring" and p.employer and p.home in HOUSING_LADDER:
            idx = HOUSING_LADDER.index(p.home)
            if idx < len(HOUSING_LADDER) - 1:
                next_home = HOUSING_LADDER[idx + 1]
                next_rent = RENT_BY_PLACE[next_home]
                if p.wage >= next_rent + 16 and (p.money + p.deposit) >= next_rent * 60:
                    p.home = next_home
                    p.routine.home_place = next_home
                    self._note_choice(p, f"Upgraded housing to {self.places[next_home].name} with steady wages and savings.")
                    self._emit("housing", next_home, [p.id], [], f"{p.name} moved up to {self.places[next_home].name}.")
                    return

        if p.ambition == "learn-trade" and p.training_days_left == 0 and p.sick_days == 0:
            best_sid = None
            best_fee = 10**9
            for sid, sdef in self.content.skills.items():
                if p.skills.get(sid, 0) < 550 and sdef.apprentice_fee < best_fee:
                    if p.money >= sdef.apprentice_fee + 200:
                        best_sid = sid
                        best_fee = sdef.apprentice_fee
            if best_sid:
                master_emp = SKILL_EMPLOYER.get(best_sid, "hiring-hall")
                if self._transfer(p.id, master_emp, best_fee, "training-fee") == best_fee:
                    p.training_skill = best_sid
                    p.training_days_left = 7
                    sname = self.content.skills[best_sid].name
                    self._note_choice(p, f"Paid {best_fee} scrip to apprentice in {sname} for a week.")
                    return

        if p.ambition == "buy-bot" and not p.owns_bot and p.bot_payments_left == 0:
            if p.money >= 500 and self.employers["emeka-bots"].status != "failed":
                p.bot_payments_left = 10
                self._note_choice(p, "Signed a 10-week installment contract for a personal shift bot.")

    # ------------------------------------------------------------------
    # Credit Union (real deposit-backed lending & defaults)
    # ------------------------------------------------------------------
    def _run_credit_day(self) -> None:
        credit = self.employers["ceres-credit"]
        total_deposits = sum(p.deposit for p in self.people.values())

        still_active: list[Loan] = []
        for loan in self.loans:
            if loan.status != "active":
                continue
            borrower = loan.borrower_id
            due = min(loan.daily_payment, loan.remaining)
            paid = self._transfer(borrower, credit.id, due, "loan-repayment")
            if paid >= due:
                loan.remaining -= paid
                loan.missed_days = 0
                if not loan.borrower_is_employer and borrower in self.people:
                    self.people[borrower].credit_score = min(120, self.people[borrower].credit_score + 1)
                if loan.remaining <= 0:
                    loan.status = "repaid"
                    if not loan.borrower_is_employer and borrower in self.people:
                        self._note_choice(self.people[borrower], f"Paid off loan #{loan.id} in full.")
                    continue
            else:
                loan.missed_days += 1
                if not loan.borrower_is_employer and borrower in self.people:
                    self.people[borrower].credit_score = max(0, self.people[borrower].credit_score - 5)
                if loan.missed_days >= 10:
                    loan.status = "defaulted"
                    self.defaults_total += 1
                    self.defaults_month += 1
                    if loan.borrower_is_employer:
                        emp = self.employers[borrower]
                        self._emit(
                            "default", emp.place, [], [emp.id, credit.id],
                            f"{emp.name} defaulted on loan #{loan.id} ({loan.remaining} scrip unpaid).",
                        )
                    else:
                        p = self.people[borrower]
                        self._note_choice(p, f"Defaulted on loan #{loan.id} with {loan.remaining} scrip unpaid.")
                        self._emit(
                            "default", p.place, [p.id], [credit.id],
                            f"{p.name} defaulted on loan #{loan.id} ({loan.remaining} scrip unpaid).",
                        )
                    continue
            still_active.append(loan)
        self.loans = still_active

        if credit.status == "failed":
            return
        reserve_floor = int(total_deposits * 0.15)
        lendable = credit.cash - reserve_floor
        if lendable < 150:
            return

        active_borrowers = {ln.borrower_id for ln in self.loans}
        for e in self.employers.values():
            if e.id == credit.id or e.status == "failed" or e.id in active_borrowers:
                continue
            payroll = e.staff * e.wage
            if payroll > 0 and e.cash < payroll * 2 and lendable >= payroll * 4:
                principal = min(lendable, payroll * 6)
                if self._issue_loan(e.id, True, principal, 220):
                    lendable -= principal
                    active_borrowers.add(e.id)
                    self._emit(
                        "loan", e.place, [], [e.id, credit.id],
                        f"Ceres Credit Union lent {principal} scrip to {e.name} to cover payroll.",
                    )

        issued_today = 0
        for p in self.people.values():
            if issued_today >= 25 or lendable < 220:
                break
            if p.doing == "away" or p.id in active_borrowers or p.credit_score < 55:
                continue
            if p.money < 60 and p.rent_arrears >= 2:
                principal = min(240, lendable)
                if self._issue_loan(p.id, False, principal, 260):
                    lendable -= principal
                    issued_today += 1
                    active_borrowers.add(p.id)
                    self._note_choice(p, f"Borrowed {principal} scrip from Ceres Credit Union to cover living costs.")

    def _issue_loan(self, borrower_id: str, is_emp: bool, principal: int, rate_bps_month: int) -> bool:
        credit = self.employers["ceres-credit"]
        moved = self._transfer(credit.id, borrower_id, principal, "loan-principal")
        if moved <= 0:
            return False
        total_repay = moved + max(10, int(moved * (rate_bps_month / 10000.0) * 3))
        daily = max(5, (total_repay + 59) // 60)
        loan = Loan(
            id=self._next_loan_id,
            borrower_id=borrower_id,
            borrower_is_employer=is_emp,
            principal=moved,
            remaining=total_repay,
            daily_payment=daily,
            rate_bps_month=rate_bps_month,
            opened_day=self.day,
        )
        self._next_loan_id += 1
        self.loans.append(loan)
        self.loans_issued_total += 1
        self.loans_month += 1
        return True

    def _pay_deposit_interest(self) -> None:
        credit = self.employers["ceres-credit"]
        total_deposits = sum(p.deposit for p in self.people.values())
        if total_deposits <= 0 or credit.cash < int(total_deposits * 0.4):
            return
        pool = min(credit.cash // 25, int(total_deposits * 0.01))
        if pool <= 0:
            return
        for p in self.people.values():
            if p.deposit > 0:
                share = (pool * p.deposit) // total_deposits
                if share > 0:
                    self._transfer(credit.id, p.id, share, "deposit-interest")

    # ------------------------------------------------------------------
    # Imports (real off-station trade arbitrage)
    # ------------------------------------------------------------------
    def _run_imports(self) -> None:
        parts = self.goods["parts"]
        target_parts = max(int(100 * self.scale), parts.used_per_day * 11)
        if parts.stock < target_parts:
            importer = self.employers["repair-yard"]
            # Faster arbitrage when local price rises above import cost
            cap_mult = 2.2 if parts.price >= parts.import_price else 1.0
            need = min(target_parts - parts.stock, int(45 * self.scale * cap_mult))
            affordable = importer.cash // max(1, parts.import_price)
            qty = min(need, affordable)
            if qty > 0:
                self._transfer(importer.id, OFF_STATION, qty * parts.import_price, "import-parts")
                self._produce_good("parts", qty)

        food = self.goods["food"]
        target_food = max(int(800 * self.scale), food.used_per_day * 11)
        if food.stock < target_food:
            # Food cooperative buys supplemental off-station food out of food-sales cash
            importer = self.employers["ceres-vats"] if self.employers["ceres-vats"].status != "failed" else self.employers["port-office"]
            cap_mult = 2.5 if food.price >= food.import_price else 1.0
            need = min(target_food - food.stock, int(350 * self.scale * cap_mult))
            affordable = importer.cash // max(1, food.import_price)
            qty = min(need, affordable)
            if qty > 0:
                self._transfer(importer.id, OFF_STATION, qty * food.import_price, "import-food")
                self._produce_good("food", qty)

    def _pay_owner_draws(self) -> None:
        """Private business owners draw a modest share of monthly profit above reserve."""
        for e in self.employers.values():
            if e.status == "failed" or not e.owner_id:
                continue
            if e.kind in ("council", "registry", "air"):
                continue
            owner = self.people.get(e.owner_id)
            if not owner:
                continue
            reserve = max(int(10000 * self.scale), e.staff * e.wage * 30)
            if e.cash > reserve + 1000:
                draw = min(1200, (e.cash - reserve) // 20)
                if draw > 0:
                    paid = self._transfer(e.id, owner.id, draw, "owner-draw")
                    if paid > 0:
                        self._note_choice(owner, f"Drew {paid} scrip in owner profit from {e.name}.")

    def _pay_earth_dividends(self) -> None:
        for e in self.employers.values():
            if e.earth_owned_pct <= 0 or e.status == "failed":
                continue
            reserve = max(int(8000 * self.scale), e.staff * e.wage * 26)
            if e.cash > reserve:
                surplus = e.cash - reserve
                div = (surplus * e.earth_owned_pct) // 100
                if div > 0:
                    self._transfer(e.id, OFF_STATION, div, "earth-dividend")

    # ------------------------------------------------------------------
    # Labor Market: wage moves, hours cut, layoffs, failures, hiring, churn
    # ------------------------------------------------------------------
    def _run_labor_market(self) -> None:
        # 1. Employer financial health, staffing adjustments, wages, layoffs & failures
        for e in self.employers.values():
            if e.status == "failed":
                continue
            est_payroll = max(1, e.staff * e.wage)
            runway_days = e.cash / est_payroll if e.staff > 0 else 999.0
            if e.cash < est_payroll:
                e.loss_days += 1
                e.hours_cut = True
                e.status = "strained"
                if e.staff > e.min_staff and e.loss_days >= 2:
                    self._lay_off_one(e)
                elif e.loss_days >= 12 and e.kind not in ("council",):
                    self._fail_employer(e)
                    continue
            else:
                e.loss_days = max(0, e.loss_days - 1)
                e.hours_cut = runway_days < 8.0
                e.status = "strained" if runway_days < 8.0 else "open"

            # Mild monthly expansion for healthy profitable employers
            if self.day % 30 == 15 and runway_days > 45 and e.staff >= e.target_staff:
                if e.kind in ("refinery", "yard", "vats", "food", "clinic", "port", "hiring"):
                    e.target_staff += 1

            openings = max(0, e.target_staff - e.staff)
            if openings > 0 and runway_days > 24:
                e.unfilled_days += 1
                if e.unfilled_days >= 10:
                    bump = max(2, e.wage // 20)
                    e.wage += bump
                    e.unfilled_days = 0
                    self._emit(
                        "wage", e.place, [], [e.id],
                        f"{e.name} raised daily pay to {e.wage} scrip to fill {openings} open slots.",
                    )
            else:
                e.unfilled_days = 0
                if runway_days < 14 and e.wage > int(e.base_wage * 0.75) and self.day % 14 == 0:
                    e.wage = max(int(e.base_wage * 0.75), e.wage - max(2, e.wage // 25))

        # 2. Natural monthly turnover (resignations for health/ambition/family)
        if self.day % 7 == 2:
            churn_count = 0
            for p in self.people.values():
                if churn_count >= max(2, int(3 * self.scale)):
                    break
                if p.written or not p.employer or p.doing == "away" or p.sick_days > 0:
                    continue
                if self.rng.random() < 0.008 and (p.money + p.deposit) >= 220:
                    old_e = self.employers[p.employer]
                    if old_e.staff > old_e.min_staff:
                        old_e.staff -= 1
                        p.employer = None
                        p.wage = 0
                        p.job_title = None
                        p.seeking = True
                        p.routine.work_place = None
                        self._note_choice(p, f"Left {old_e.name} to look for better terms.")
                        churn_count += 1

        # 3. Job switching FIRST so employed workers can jump to newly opened better-paying roles
        open_emps = [
            e for e in self.employers.values()
            if e.status != "failed" and e.staff < e.target_staff and e.cash > e.wage * 6
        ]
        if open_emps:
            open_emps.sort(key=lambda e: e.wage, reverse=True)
            if self.day % 7 == 5:
                switches = 0
                for p in self.people.values():
                    if switches >= max(10, int(15 * self.scale)):
                        break
                    if not p.employer or p.doing == "away" or p.written:
                        continue
                    cur_e = self.employers[p.employer]
                    best = None
                    for e in open_emps:
                        if e.id == cur_e.id or e.staff >= e.target_staff:
                            continue
                        if e.wage >= int(p.wage * 1.12) and p.skills.get(e.skill_id, 0) >= 220:
                            best = e
                            break
                    if best:
                        cur_e.staff = max(0, cur_e.staff - 1)
                        old_wage = p.wage
                        self._hire(p, best, f"Left {cur_e.name} ({old_wage} scrip) for higher pay at {best.name} ({best.wage} scrip).")
                        self.job_switches_month += 1
                        switches += 1

        # 4. Hiring pool: unemployed seeking workers fill remaining open slots
        if open_emps:
            for p in self.people.values():
                if not p.seeking or p.doing == "away" or p.sick_days > 0 or p.training_days_left > 0:
                    continue
                chosen = None
                for e in open_emps:
                    if e.staff >= e.target_staff:
                        continue
                    if p.skills.get(e.skill_id, 0) >= 200 or e.wage <= 50:
                        chosen = e
                        break
                if chosen is None:
                    avail = [e for e in open_emps if e.staff < e.target_staff]
                    if avail:
                        chosen = avail[-1]
                if chosen and chosen.staff < chosen.target_staff:
                    self._hire(p, chosen, f"Took open shift at {chosen.name} ({chosen.wage} scrip/day).")

    def _hire(self, p: Person, e: Employer, reason: str) -> None:
        p.employer = e.id
        p.wage = e.wage
        p.job_title = f"{e.name} staff"
        p.seeking = False
        p.unemployed_days = 0
        p.routine.work_place = e.place
        e.staff += 1
        self.hires_month += 1
        self._note_choice(p, reason)

    def _lay_off_one(self, e: Employer) -> None:
        victim = None
        for p in self.people.values():
            if p.employer == e.id and not p.written:
                victim = p
                break
        if victim is None:
            return
        victim.employer = None
        victim.wage = 0
        victim.job_title = None
        victim.seeking = True
        victim.routine.work_place = None
        e.staff = max(0, e.staff - 1)
        self.layoffs_month += 1
        self._note_choice(victim, f"Laid off from {e.name} during a cash crunch.")
        self._emit("layoff", e.place, [victim.id], [e.id], f"{e.name} laid off {victim.name} to cut payroll.")

    def _fail_employer(self, e: Employer) -> None:
        e.status = "failed"
        released: list[str] = []
        for p in self.people.values():
            if p.employer == e.id:
                p.employer = None
                p.wage = 0
                p.job_title = None
                p.seeking = True
                p.routine.work_place = None
                released.append(p.id)
                self._note_choice(p, f"Lost job because {e.name} closed.")
        e.staff = 0
        self.failures_month += 1
        self._emit(
            "failure", e.place, released[:10], [e.id],
            f"{e.name} closed after running out of operating cash ({len(released)} staff released).",
        )

    # ------------------------------------------------------------------
    # Dynamic Prices
    # ------------------------------------------------------------------
    def _update_prices(self) -> None:
        for g in self.goods.values():
            g.made_per_day = (g.made_per_day * 6 + g.made_today) // 7
            g.used_per_day = (g.used_per_day * 6 + g.used_today) // 7

            target_stock = max(1, g.used_per_day * g.target_days)
            ratio = g.stock / target_stock

            delta = 0
            if ratio < 0.45:
                delta = max(1, round(g.price * 0.06))
            elif ratio < 0.80:
                if self.day % 2 == 0:
                    delta = max(1, round(g.price * 0.025))
            elif ratio > 1.80:
                delta = -max(1, round(g.price * 0.05))
            elif ratio > 1.35:
                if self.day % 2 == 0:
                    delta = -max(1, round(g.price * 0.025))

            if delta != 0:
                new_price = max(1, g.price + delta)
                if new_price != g.price:
                    if abs(new_price - g.price) >= max(2, g.base_price // 5):
                        self._emit(
                            "price", "docks-concourse", [], [],
                            f"{g.name} moved to {new_price} scrip/{g.unit} (stock {g.stock:,} {g.unit}).",
                        )
                    g.price = new_price

    # ------------------------------------------------------------------
    # Monthly Reporting Snapshot
    # ------------------------------------------------------------------
    def _snapshot_month(self) -> None:
        totals = self._compute_totals()
        prices = {gid: g.price for gid, g in self.goods.items()}
        rec = {
            "month": self.day // 30,
            "day": self.day,
            "population": totals["population"],
            "employed": totals["employed"],
            "seeking": totals["seeking"],
            "median_savings": totals["median_savings"],
            "top_tenth_share": totals["top_tenth_share"],
            "money_on_station": totals["money_on_station"],
            "money_in": self.money_in_month,
            "money_out": self.money_out_month,
            "prices": prices,
            "shortages": dict(self.shortages_month),
            "failures": self.failures_month,
            "loans_issued": self.loans_month,
            "active_loans": totals["loans"],
            "defaults": self.defaults_month,
            "air_health": round(self.air_health, 1),
            "job_switches": self.job_switches_month,
            "hires": self.hires_month,
            "layoffs": self.layoffs_month,
            "illnesses": self.illness_month,
            "cpu_seconds": round(self._elapsed_cpu_so_far(), 3),
        }
        self.monthly_history.append(rec)
        self.money_in_month = 0
        self.money_out_month = 0
        self.shortages_month = {}
        self.failures_month = 0
        self.loans_month = 0
        self.defaults_month = 0
        self.job_switches_month = 0
        self.hires_month = 0
        self.layoffs_month = 0
        self.illness_month = 0

    def _compute_totals(self) -> dict[str, Any]:
        pop = len(self.people)
        employed = 0
        seeking = 0
        wealth = []
        for p in self.people.values():
            if p.employer is not None or p.doing == "away":
                employed += 1
            elif p.seeking:
                seeking += 1
            wealth.append(p.money + p.deposit)
        wealth.sort()
        median_sav = int(statistics.median(wealth)) if wealth else 0
        total_wealth = sum(wealth)
        top_n = max(1, pop // 10)
        top_share = round(sum(wealth[-top_n:]) / total_wealth, 4) if total_wealth > 0 else 0.0
        return {
            "population": pop,
            "employed": employed,
            "seeking": seeking,
            "median_savings": median_sav,
            "top_tenth_share": top_share,
            "money_on_station": self._total_internal_money(),
            "money_in": self.money_in,
            "money_out": self.money_out,
            "loans": len(self.loans),
            "defaults": self.defaults_total,
            "air_health": round(self.air_health, 1),
        }

    # ------------------------------------------------------------------
    # Public Read Views (matching docs/living-station.md exactly)
    # ------------------------------------------------------------------
    def snapshot(self) -> dict[str, Any]:
        now_dt = self.start_dt + timedelta(minutes=self.sim_minutes)
        minute_of_day = self.sim_minutes % MINUTES_PER_DAY
        dow = (self.start_dt.weekday() + (self.sim_minutes // MINUTES_PER_DAY)) % 7

        counts: dict[str, int] = {pid: 0 for pid in self.places}
        people_out: list[dict[str, Any]] = []
        for pid in self._people_order:
            p = self.people[pid]
            if p.to is not None and p.arrive_min is not None and self.sim_minutes >= p.arrive_min:
                cur_place = p.to
                to_place = None
                arr_iso = None
            else:
                cur_place = p.place
                to_place = p.to
                arr_iso = _format_iso(self.start_dt + timedelta(minutes=p.arrive_min)) if p.arrive_min is not None else None
            if p.doing != "away" and cur_place in counts:
                counts[cur_place] += 1
            people_out.append({
                "id": p.id,
                "name": p.name,
                "place": cur_place,
                "to": to_place,
                "arrives": arr_iso,
                "doing": p.doing,
                "employer": p.employer,
            })

        places_out = [
            {
                "id": pl.id,
                "name": pl.name,
                "ring": pl.ring,
                "kind": pl.kind,
                "people": counts.get(pl.id, 0),
                "open": self._is_place_open(pl.id, minute_of_day, dow),
            }
            for pl in self.places.values()
        ]

        employers_out = [
            {
                "id": e.id,
                "name": e.name,
                "place": e.place,
                "staff": e.staff,
                "openings": max(0, e.target_staff - e.staff) if e.status != "failed" else 0,
                "wage": e.wage,
                "cash": e.cash,
                "status": e.status,
            }
            for e in self.employers.values()
        ]

        ships_out = [
            {
                "id": s.id,
                "name": s.name,
                "state": s.state,
                "place": s.berth if s.state == "docked" else "space",
                "departs": _format_iso(self.start_dt + timedelta(minutes=s.next_depart_min if s.state == "docked" else s.last_depart_min)),
                "arrives": _format_iso(self.start_dt + timedelta(minutes=s.arrive_min)) if s.arrive_min is not None else None,
                "crew": list(s.crew_ids) + list(s.hired_hand_ids),
            }
            for s in self.ships.values()
        ]

        goods_out = [
            {
                "id": g.id,
                "name": g.name,
                "stock": g.stock,
                "unit": g.unit,
                "price": g.price,
                "made_per_day": g.made_per_day,
                "used_per_day": g.used_per_day,
            }
            for g in self.goods.values()
        ]

        totals = self._compute_totals()
        return {
            "schema": 1,
            "time": _format_iso(now_dt),
            "seed": self.seed,
            "places": places_out,
            "people": people_out,
            "employers": employers_out,
            "ships": ships_out,
            "goods": goods_out,
            "totals": totals,
            "cost": {
                "sim_minutes": self.sim_minutes,
                "cpu_seconds": round(self.cpu_seconds, 4),
                "events": self.total_events,
                "state_bytes": self.estimate_state_bytes(),
                "model_calls": 0,
            },
        }

    def person(self, person_id: str) -> dict[str, Any] | None:
        p = self.people.get(person_id)
        if p is None:
            return None
        active_loans = [
            {"id": ln.id, "remaining": ln.remaining, "daily_payment": ln.daily_payment, "missed_days": ln.missed_days}
            for ln in self.loans if ln.borrower_id == p.id and ln.status == "active"
        ]
        return {
            "id": p.id,
            "name": p.name,
            "age": p.age,
            "written": p.written,
            "home": p.home,
            "place": p.place,
            "to": p.to,
            "arrives": _format_iso(self.start_dt + timedelta(minutes=p.arrive_min)) if p.arrive_min is not None else None,
            "doing": p.doing,
            "employer": p.employer,
            "job_title": p.job_title,
            "wage": p.wage,
            "money": p.money,
            "deposit": p.deposit,
            "health": p.health,
            "sick_days": p.sick_days,
            "seeking": p.seeking,
            "ambition": p.ambition,
            "skills": dict(p.skills),
            "ties": [{"to": t[0], "kind": t[1], "trust": t[2]} for t in p.ties],
            "owns_bot": p.owns_bot,
            "bot_payments_left": p.bot_payments_left,
            "rent_arrears": p.rent_arrears,
            "credit_score": p.credit_score,
            "loans": active_loans,
            "recent_choices": [{"day": int(c[0]), "reason": str(c[1])} for c in p.choices],
        }

    def events_since(self, seq: int, limit: int = 200) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        cap = max(0, int(limit))
        for ev in self.events:
            if ev["seq"] > seq:
                out.append(ev)
                if len(out) >= cap:
                    break
        return out

    # ------------------------------------------------------------------
    # Serialization (exact lossless round-trip including RNG state)
    # ------------------------------------------------------------------
    def _rng_state_to_json(self) -> list[Any]:
        ver, internal, gauss = self.rng.getstate()
        return [ver, list(internal), gauss]

    @staticmethod
    def _rng_state_from_json(raw: list[Any]) -> tuple[Any, ...]:
        return (raw[0], tuple(raw[1]), raw[2])

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": 1,
            "seed": self.seed,
            "start_iso": _format_iso(self.start_dt),
            "rng_state": self._rng_state_to_json(),
            "sim_minutes": self.sim_minutes,
            "day": self.day,
            "scale": self.scale,
            "cpu_seconds": self.cpu_seconds,
            "event_seq": self.event_seq,
            "total_events": self.total_events,
            "events": list(self.events),
            "initial_money": self.initial_money,
            "money_in": self.money_in,
            "money_out": self.money_out,
            "money_in_month": self.money_in_month,
            "money_out_month": self.money_out_month,
            "ledger_by_reason": self.ledger_by_reason,
            "air_health": self.air_health,
            "next_loan_id": self._next_loan_id,
            "defaults_total": self.defaults_total,
            "loans_issued_total": self.loans_issued_total,
            "shortages_month": self.shortages_month,
            "failures_month": self.failures_month,
            "defaults_month": self.defaults_month,
            "loans_month": self.loans_month,
            "job_switches_month": self.job_switches_month,
            "hires_month": self.hires_month,
            "layoffs_month": self.layoffs_month,
            "illness_month": self.illness_month,
            "monthly_history": self.monthly_history,
            "tracked_ids": self.tracked_ids,
            "tracked_logs": self.tracked_logs,
            "goods": {
                gid: [g.id, g.name, g.unit, g.stock, g.price, g.base_price, g.target_days,
                      g.import_price, g.made_today, g.used_today, g.made_per_day,
                      g.used_per_day, g.shortage_days, g.shortage_today]
                for gid, g in self.goods.items()
            },
            "employers": {
                eid: [e.id, e.name, e.place, e.kind, e.skill_id, e.owner_id, e.cash, e.wage,
                      e.base_wage, e.target_staff, e.min_staff, e.staff, e.status,
                      e.unfilled_days, e.loss_days, e.revenue_today, e.payroll_today,
                      e.hours_cut, e.includes_meal, e.earth_owned_pct]
                for eid, e in self.employers.items()
            },
            "ships": {
                sid: [s.id, s.name, s.kind, s.berth, s.yard, s.route, s.state, s.cycle_days,
                      s.voyage_days, s.dock_stay_days, s.next_depart_min, s.state_until_min,
                      s.last_depart_min, s.arrive_min, s.crew_ids, s.hired_hand_ids,
                      s.open_berth_pay, s.open_berth_role, s.open_berth_days,
                      s.cargo_water, s.voyages_done]
                for sid, s in self.ships.items()
            },
            "loans": [
                [ln.id, ln.borrower_id, ln.borrower_is_employer, ln.principal, ln.remaining,
                 ln.daily_payment, ln.rate_bps_month, ln.opened_day, ln.missed_days, ln.status]
                for ln in self.loans
            ],
            "people": [
                [p.id, p.name, p.age, p.written, p.home, p.place, p.to, p.depart_min,
                 p.arrive_min, p.doing, p.employer, p.money, p.deposit, p.skills, p.ties,
                 p.ambition, p.health, p.fed_today, p.seeking, p.job_title, p.wage,
                 [p.routine.days_mask, p.routine.work_start_hour, p.routine.work_end_hour,
                  p.routine.sleep_start_hour, p.routine.sleep_end_hour,
                  p.routine.work_place, p.routine.home_place,
                  p.routine.auto_buy_meal, p.routine.auto_seek_job, p.routine.auto_train],
                 p.ship_id, p.sick_days, p.missed_meals, p.unemployed_days,
                 p.bot_payments_left, p.owns_bot, p.training_skill, p.training_days_left,
                 p.rent_arrears, p.credit_score, p.choices]
                for p in (self.people[pid] for pid in self._people_order)
            ],
        }

    def estimate_state_bytes(self) -> int:
        return len(json.dumps(self.to_dict(), separators=(",", ":")).encode("utf-8"))

    def save(self, path: str | Path) -> None:
        dest = Path(path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, separators=(",", ":"))

    @classmethod
    def load(cls, path: str | Path) -> "Simulation":
        with Path(path).open("r", encoding="utf-8") as f:
            data = json.load(f)
        content = load_content()
        sim = cls(seed=data["seed"], start_iso=data["start_iso"], content=content)
        sim.rng.setstate(cls._rng_state_from_json(data["rng_state"]))
        sim.sim_minutes = data["sim_minutes"]
        sim.day = data["day"]
        sim.scale = data["scale"]
        sim.cpu_seconds = data["cpu_seconds"]
        sim.event_seq = data["event_seq"]
        sim.total_events = data["total_events"]
        sim.events = deque(data["events"], maxlen=EVENT_HISTORY_LIMIT)
        sim.initial_money = data["initial_money"]
        sim.money_in = data["money_in"]
        sim.money_out = data["money_out"]
        sim.money_in_month = data["money_in_month"]
        sim.money_out_month = data["money_out_month"]
        sim.ledger_by_reason = dict(data["ledger_by_reason"])
        sim.air_health = float(data["air_health"])
        sim._next_loan_id = data["next_loan_id"]
        sim.defaults_total = data["defaults_total"]
        sim.loans_issued_total = data["loans_issued_total"]
        sim.shortages_month = dict(data["shortages_month"])
        sim.failures_month = data["failures_month"]
        sim.defaults_month = data["defaults_month"]
        sim.loans_month = data["loans_month"]
        sim.job_switches_month = data["job_switches_month"]
        sim.hires_month = data["hires_month"]
        sim.layoffs_month = data["layoffs_month"]
        sim.illness_month = data["illness_month"]
        sim.monthly_history = list(data["monthly_history"])
        sim.tracked_ids = list(data["tracked_ids"])
        sim.tracked_logs = {k: list(v) for k, v in data["tracked_logs"].items()}

        for pdef in content.places.values():
            sim.places[pdef.id] = Place(
                id=pdef.id, name=pdef.name, ring=pdef.ring, kind=pdef.kind,
                open_days=pdef.open_days, open_from=pdef.open_from, open_to=pdef.open_to,
                rent_per_day=RENT_BY_PLACE.get(pdef.id, 0),
            )
        sim.goods = {gid: Good(*vals) for gid, vals in data["goods"].items()}
        sim.employers = {eid: Employer(*vals) for eid, vals in data["employers"].items()}
        sim.ships = {sid: Ship(*vals) for sid, vals in data["ships"].items()}
        sim.loans = [Loan(*vals) for vals in data["loans"]]
        sim.people = {}
        sim._people_order = []
        for row in data["people"]:
            rt = row[21]
            routine = Routine(*rt)
            p = Person(
                id=row[0], name=row[1], age=row[2], written=row[3], home=row[4],
                place=row[5], to=row[6], depart_min=row[7], arrive_min=row[8],
                doing=row[9], employer=row[10], money=row[11], deposit=row[12],
                skills=dict(row[13]), ties=[list(t) for t in row[14]],
                ambition=row[15], health=row[16], fed_today=row[17], seeking=row[18],
                job_title=row[19], wage=row[20], routine=routine, ship_id=row[22],
                sick_days=row[23], missed_meals=row[24], unemployed_days=row[25],
                bot_payments_left=row[26], owns_bot=row[27], training_skill=row[28],
                training_days_left=row[29], rent_arrears=row[30], credit_score=row[31],
                choices=[list(c) for c in row[32]],
            )
            sim.people[p.id] = p
            sim._people_order.append(p.id)
        return sim
